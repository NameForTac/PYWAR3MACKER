from __future__ import annotations

import hashlib
import importlib.resources
import importlib.util
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from war3py_studio.core.mmr_importer import MmrMpakFinder, export_pycapsule_table
from war3py_studio.core.mpak_builder import (
    HEADER,
    TOC,
    build_mpak,
    build_mpak_from_mapping,
    parse_mpak,
    validate_mpak_path,
)
from war3py_studio.runner import _build_release_war3map_py


class P2MpakTests(unittest.TestCase):
    def test_mpak_layout_import_traversable_resources_and_determinism(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("VALUE = 7\n", encoding="utf-8")
            (root / "pkg" / "child.py").write_text("ANSWER = 42\n", encoding="utf-8")
            (root / "ui_layouts").mkdir()
            (root / "ui_layouts" / "hud.ui.json").write_text('{"id":"hud"}', encoding="utf-8")

            blob1 = build_mpak(root, optimize=1, compress=True, include_source=False)
            blob2 = build_mpak(root, optimize=1, compress=True, include_source=False)
            self.assertEqual(blob1, blob2)

            # Verify [Header][Payload][TOC] layout matches C mmr_mpak & Rust w3pack
            magic, ver, flags, count, toc_off, toc_sz = HEADER.unpack_from(blob1)
            self.assertEqual((magic, ver, flags), (b"MPAK", 1, 0))
            self.assertEqual(toc_off + toc_sz, len(blob1))
            self.assertGreater(toc_off, HEADER.size)

            entries = parse_mpak(blob1)
            self.assertIn("pkg/child.pyc", entries)
            self.assertNotIn("pkg/child.py", entries)
            self.assertIn("ui_layouts/hud.ui.json", entries)

            finder = MmrMpakFinder(blob1)
            sys.meta_path.insert(0, finder)
            try:
                import pkg.child  # type: ignore

                self.assertEqual(pkg.child.ANSWER, 42)
                # Resource-only package without __init__.py must work via TraversableResources
                hud_txt = importlib.resources.files("ui_layouts").joinpath("hud.ui.json").read_text(encoding="utf-8")
                self.assertEqual(hud_txt, '{"id":"hud"}')
            finally:
                finder.uninstall()
                for name in list(sys.modules):
                    if name == "pkg" or name.startswith("pkg.") or name == "ui_layouts":
                        sys.modules.pop(name, None)

    def test_mpak_cython_pyd_content_addressed_atomic_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "src"
            cache = Path(td) / "cache"
            (root / "fastmath").mkdir(parents=True)
            fake_pyd = b"MZ" + b"\x90" * 64 + b"CYTHON_EXT_DEMO"
            (root / "fastmath" / "kernel.pyd").write_bytes(fake_pyd)

            blob = build_mpak(root)
            entries = parse_mpak(blob)
            sha8 = hashlib.sha256(fake_pyd).hexdigest()[:8]
            expected_key = f"pyd_{sha8}/kernel.pyd"
            self.assertIn(expected_key, entries)
            self.assertIn(expected_key + ".meta.json", entries)

            finder = MmrMpakFinder(blob, pyd_cache_dir=cache)
            # Parent namespace package of a pure-.pyd package must resolve cleanly!
            pkg_spec = finder.find_spec("fastmath")
            self.assertIsNotNone(pkg_spec)
            assert pkg_spec is not None
            self.assertTrue(pkg_spec.submodule_search_locations is not None)

            extracted1 = finder.resolve_pyd_path("fastmath.kernel")
            self.assertIsNotNone(extracted1)
            assert extracted1 is not None
            self.assertEqual(extracted1.read_bytes(), fake_pyd)
            # Second extraction reuses immutable content-addressed file (dual-instance safe)
            extracted2 = finder.resolve_pyd_path("fastmath.kernel")
            self.assertEqual(extracted1, extracted2)
            spec = finder.find_spec("fastmath.kernel")
            self.assertIsNotNone(spec)
            assert spec is not None
            self.assertEqual(spec.origin, str(extracted1))

    def test_mpak_cross_language_rust_w3pack_byte_identical(self) -> None:
        import subprocess

        w3pack_exe = Path(__file__).resolve().parents[2] / "w3pack" / "target" / "release" / "w3pack.exe"
        if not w3pack_exe.is_file():
            self.skipTest("w3pack.exe release binary not present")
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src"
            (src / "ui_layouts").mkdir(parents=True)
            (src / "a.txt").write_bytes(b"hello_world_" * 50)
            (src / "ui_layouts" / "hud.ui.json").write_bytes(b'{"ok":true}')
            py_mpak = Path(td) / "py.mpak"
            rs_mpak = Path(td) / "rs.mpak"
            build_mpak(src, output=py_mpak, compress=False, compile_py=False)
            subprocess.run(
                [str(w3pack_exe), "pack-mpak", "--src", str(src), "--output", str(rs_mpak), "--no-compress"],
                check=True,
                capture_output=True,
            )
            self.assertEqual(py_mpak.read_bytes(), rs_mpak.read_bytes())
            ins = subprocess.run(
                [str(w3pack_exe), "inspect-mpak", "--input", str(py_mpak)],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("MPAK v1: 2 entries", ins.stdout)
            self.assertEqual(parse_mpak(rs_mpak.read_bytes())["ui_layouts/hud.ui.json"], b'{"ok":true}')

    def test_mpak_rejects_traversal_duplicates_bad_crc_and_truncation(self) -> None:
        for bad in ("../x", "/abs", "a\\b", "a//b", "a/./b", "a/\x01b", ""):
            with self.assertRaises(ValueError):
                validate_mpak_path(bad)

        valid = build_mpak_from_mapping({"a.txt": b"hello"}, compress=False)
        # Truncated
        with self.assertRaises(ValueError):
            parse_mpak(valid[:-1])
        # Corrupt payload byte -> CRC mismatch
        corrupted = bytearray(valid)
        corrupted[HEADER.size] ^= 0xFF
        with self.assertRaises(ValueError):
            parse_mpak(bytes(corrupted))
        # Bad flags
        bad_flags = bytearray(valid)
        bad_flags[8] = 1
        with self.assertRaises(ValueError):
            parse_mpak(bytes(bad_flags))
        # Malformed traversal path embedded directly in TOC
        path_b = b"../x"
        payload = b"x"
        toc = TOC.pack(len(path_b), 0, 0, HEADER.size, 1, 1, zlib.crc32(payload) & 0xFFFFFFFF) + path_b
        evil = HEADER.pack(b"MPAK", 1, 0, 1, HEADER.size + len(payload), len(toc)) + payload + toc
        with self.assertRaises(ValueError):
            parse_mpak(evil)

    def test_pycapsule_table_and_zero_pakcrate_release_entry(self) -> None:
        table = export_pycapsule_table({"mmr_spatial_step": 0x12345678})
        self.assertIn("mmr_spatial_step", table)
        with self.assertRaises(ValueError):
            export_pycapsule_table({"null_ptr": 0})

        rel = _build_release_war3map_py("DemoMap", "1.0.001", has_src_assets=True)
        self.assertIn("scripts.mpak", rel)
        self.assertNotIn("_pakcrate", rel)
        self.assertNotIn("scripts.dll", rel)


if __name__ == "__main__":
    unittest.main()
