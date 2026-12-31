import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from war3py_studio.core.mmr_importer import MmrMpakFinder, MmrMpakTraversable
from war3py_studio.core.mpak_builder import build_mpak_from_mapping, parse_mpak, validate_mpak_path
from war3py_studio.core.runtime_sdk_manifest import validate_runtime_sdk_manifest


class MpakSafetyTests(unittest.TestCase):
    def test_rejects_traversal_reserved_names_and_sorts_deterministically(self):
        for unsafe in ("../escape", "a/../../escape", "/absolute", "CON.txt", "dir/NUL", "name. "):
            with self.subTest(path=unsafe):
                with self.assertRaises(ValueError):
                    validate_mpak_path(unsafe)

        files = {"z.txt": b"z", "a.txt": b"a", "é.txt": b"accent"}
        first = build_mpak_from_mapping(files, compress=False)
        second = build_mpak_from_mapping(dict(reversed(list(files.items()))), compress=False)
        self.assertEqual(first, second)
        parsed = parse_mpak(first)
        self.assertEqual(list(parsed), sorted(files, key=lambda item: item.encode("utf-8")))

    def test_parser_rejects_unsorted_toc(self):
        # The builder emits the canonical order. Swapping the two TOC records
        # leaves payloads valid but violates the deterministic archive contract.
        archive = build_mpak_from_mapping({"a": b"a", "b": b"b"}, compress=False)
        toc_offset = int.from_bytes(archive[16:20], "little")
        toc = bytearray(archive[toc_offset:])
        first_len = int.from_bytes(toc[0:2], "little")
        first_size = 20 + first_len
        second_len = int.from_bytes(toc[first_size : first_size + 2], "little")
        second_size = 20 + second_len
        swapped = archive[:toc_offset] + toc[first_size : first_size + second_size] + toc[:first_size]
        with self.assertRaises(ValueError):
            parse_mpak(swapped)


class MmrSafetyTests(unittest.TestCase):
    def test_traversable_rejects_escape_and_uses_utf8_order(self):
        root = MmrMpakTraversable({"z": b"z", "é": b"e", "a": b"a"})
        self.assertEqual([item.name for item in root.iterdir()], ["a", "z", "é"])
        with self.assertRaises(ValueError):
            root.joinpath("../escape")
        with self.assertRaises(ValueError):
            root.joinpath("C:\\escape")

    def test_pyd_metadata_hash_is_verified(self):
        payload = b"pyd payload"
        digest = hashlib.sha256(payload).hexdigest()
        target = f"pyd_{digest[:8]}/renderer.pyd"
        meta = json.dumps(
            {"module": "renderer", "sha256": digest, "source": "renderer.pyd", "target": target},
            separators=(",", ":"),
        ).encode()
        archive = build_mpak_from_mapping({target: payload, target + ".meta.json": meta}, compress=False)
        finder = MmrMpakFinder(archive)
        self.assertEqual(finder._pyd_index["renderer"], target)

        bad = build_mpak_from_mapping(
            {target: b"corrupted", target + ".meta.json": meta}, compress=False
        )
        self.assertNotIn("renderer", MmrMpakFinder(bad)._pyd_index)


class RuntimeSdkManifestV1Tests(unittest.TestCase):
    def _write_manifest(self, root: Path):
        names = [
            "bin/mmr_engine.dll",
            "bin/mmr_boot.tga",
            "bin/callback",
            "bin/mmr_shader_cook.exe",
            "sdk/python/mmr_render.py",
            "sdk/lua/mmr_render.lua",
        ]
        artifacts = []
        for index, name in enumerate(names):
            data = f"artifact-{index}".encode()
            path = root / Path(*name.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            artifacts.append(
                {
                    "path": name,
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "size_bytes": len(data),
                }
            )
        manifest_path = root / "abi_manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "sdk_version": "0.8.0",
                    "abi_version": 1,
                    "min_studio_abi": 1,
                    "engine_arch": "x86",
                    "u3d_abi_version": 2,
                    "artifacts": artifacts,
                }
            ),
            encoding="utf-8",
        )
        return manifest_path

    def test_complete_v1_u5_package_and_corruption_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = self._write_manifest(root)
            report = validate_runtime_sdk_manifest(manifest, require_binaries=True, verify_hashes=True)
            self.assertTrue(report.ok, report.errors)

            (root / "bin" / "mmr_engine.dll").write_bytes(b"damaged")
            damaged = validate_runtime_sdk_manifest(manifest, require_binaries=True, verify_hashes=True)
            self.assertFalse(damaged.ok)
            self.assertTrue(any("sha256 mismatch" in error and "expected" in error for error in damaged.errors))


if __name__ == "__main__":
    unittest.main()
