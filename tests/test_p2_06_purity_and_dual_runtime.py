"""P2-06 Stage 1 Purity Grand Finale & Dual-Runtime regression tests."""

from __future__ import annotations

import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from war3py_studio.blank_map import generate_blank_python_map
from war3py_studio.config import StudioConfig
from war3py_studio.core.mpak_builder import parse_mpak
from war3py_studio.core.runtime_sdk_manifest import has_capability, validate_runtime_sdk_manifest
from war3py_studio.project_meta import ProjectMeta, load_project_meta, save_project_meta
from war3py_studio.runner import (
    _build_release_war3map_lua,
    _ensure_imp_entries,
    _migrate_jass_boot_call,
    _prune_imp_entries,
    _sync_jass_runtime_entry,
    pack_release_mpak,
    verify_pakcrate,
)


STUDIO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = STUDIO_ROOT / "tools"


def _parse_war3map_imp(raw: bytes) -> list[tuple[int, str]]:
    ver, cnt = struct.unpack_from("<II", raw, 0)
    assert ver == 1, f"unexpected war3map.imp version {ver}"
    pos = 8
    items: list[tuple[int, str]] = []
    for _ in range(cnt):
        flag = raw[pos]
        pos += 1
        end = raw.index(0, pos)
        name = raw[pos:end].decode("utf-8")
        pos = end + 1
        items.append((flag, name))
    assert pos == len(raw), "trailing bytes in war3map.imp"
    return items


class TestP206PurityAndDualRuntime(unittest.TestCase):
    def test_zero_legacy_blackbox_and_lgpl_files_in_tools(self) -> None:
        forbidden_names = {"tiara.ai", "tiara.blp", "_pakcrate.pyd", "pakcrate-runner.exe", "packer_deps.dll"}
        found: list[str] = []
        if TOOLS_DIR.is_dir():
            for fp in TOOLS_DIR.rglob("*"):
                if fp.is_file() and fp.name.lower() in forbidden_names:
                    found.append(str(fp.relative_to(TOOLS_DIR)))
        self.assertEqual(found, [], f"Legacy blackbox/LGPL files still present: {found}")
        self.assertFalse((TOOLS_DIR / "pakcrate").exists(), "tools/pakcrate directory must be deleted")

    def test_project_meta_dual_runtime_validation_and_roundtrip(self) -> None:
        for rt in ("python314", "lua551"):
            meta = ProjectMeta(real_name="DualRT", script_runtime=rt)
            self.assertEqual(meta.script_runtime, rt)
            with tempfile.TemporaryDirectory() as td:
                save_project_meta(Path(td), meta)
                loaded = load_project_meta(Path(td))
                self.assertEqual(loaded.script_runtime, rt)
        with self.assertRaises(ValueError):
            ProjectMeta(real_name="BadRT", script_runtime="ruby")

        # Malformed/uppercase script_runtime in project.toml must NOT discard other metadata
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "project.toml").write_text(
                '[map]\nreal_name = "PreserveMe"\nversion = "2.3.456"\nscript_runtime = " LUA551 "\n',
                encoding="utf-8",
            )
            loaded = load_project_meta(p)
            self.assertEqual(loaded.real_name, "PreserveMe")
            self.assertEqual(loaded.version, "2.3.456")
            self.assertEqual(loaded.script_runtime, "lua551")

            (p / "project.toml").write_text(
                '[map]\nreal_name = "PreserveFallback"\nversion = "2.3.999"\nscript_runtime = "unknown_rt"\n',
                encoding="utf-8",
            )
            loaded2 = load_project_meta(p)
            self.assertEqual(loaded2.real_name, "PreserveFallback")
            self.assertEqual(loaded2.script_runtime, "python314")

    def test_blank_map_hostless_boot_python_and_lua(self) -> None:
        runtime_dir = TOOLS_DIR / "templates" / "runtime"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            py_lni = generate_blank_python_map(
                root / "py_map",
                "py_map",
                root / "proj_py",
                runtime_dir,
                script_runtime="python314",
            )
            j_py = (py_lni / "map" / "war3map.j").read_text(encoding="utf-8")
            self.assertIn('StartCampaignAI(Player(PLAYER_NEUTRAL_AGGRESSIVE), "callback")', j_py)
            self.assertNotIn("tiara.ai", j_py)
            self.assertTrue((py_lni / "map" / "callback").is_file())
            self.assertTrue((py_lni / "map" / "war3map.py").is_file())
            self.assertFalse((py_lni / "map" / "mmr_boot.tga").exists())
            if (TOOLS_DIR / "runtime_sdk" / "bin" / "mmr_boot.tga").is_file():
                self.assertTrue((py_lni / "resource" / "mmr_boot.tga").is_file())
            self.assertFalse((py_lni / "map" / "tiara.ai").exists())
            self.assertFalse((py_lni / "map" / "_pakcrate.pyd").exists())
            imp_py = (py_lni / "table" / "imp.ini").read_text(encoding="utf-8")
            self.assertIn('"callback"', imp_py)
            self.assertNotIn("tiara", imp_py.lower())
            self.assertNotIn("_pakcrate", imp_py.lower())

            lua_lni = generate_blank_python_map(
                root / "lua_map",
                "lua_map",
                root / "proj_lua",
                runtime_dir,
                script_runtime="lua551",
            )
            j_lua = (lua_lni / "map" / "war3map.j").read_text(encoding="utf-8")
            self.assertIn('StartCampaignAI(Player(PLAYER_NEUTRAL_AGGRESSIVE), "callback")', j_lua)
            self.assertNotIn("tiara.ai", j_lua)
            self.assertNotIn("MHPython_RunScript", (lua_lni / "trigger" / "code.j").read_text(encoding="utf-8"))
            self.assertTrue((lua_lni / "map" / "callback").is_file())
            self.assertTrue((lua_lni / "map" / "war3map.lua").is_file())
            self.assertFalse((lua_lni / "map" / "war3map.py").exists())
            imp_lua = (lua_lni / "table" / "imp.ini").read_text(encoding="utf-8")
            self.assertIn('"war3map.lua"', imp_lua)
            self.assertNotIn("tiara", imp_lua.lower())

    def test_defense_rpg_template_purity(self) -> None:
        map_dir = TOOLS_DIR / "templates" / "defense_rpg" / "map_lni" / "map"
        war3map_j = (map_dir / "war3map.j").read_text(encoding="utf-8")
        self.assertIn('StartCampaignAI(Player(PLAYER_NEUTRAL_AGGRESSIVE), "callback")', war3map_j)
        self.assertNotIn("tiara.ai", war3map_j)
        self.assertFalse((map_dir / "tiara.ai").exists())
        self.assertFalse((map_dir / "tiara.blp").exists())
        self.assertFalse((map_dir / "_pakcrate.pyd").exists())

        imp_entries = _parse_war3map_imp((map_dir / "war3map.imp").read_bytes())
        names = [n for _, n in imp_entries]
        self.assertIn("callback", names)
        self.assertIn("mmr_boot.tga", names)
        self.assertIn("war3map.py", names)
        for bad in ("tiara.ai", "tiara.blp", "_pakcrate.pyd"):
            self.assertNotIn(bad, names)

    def test_zero_lgpl_verify_and_lua551_mpak_excludes_py_and_allows_root_lua(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Legacy-root layout containing both .lua and .py files
            (root / "main.lua").write_text("local M = {}\nfunction M.main() return 7 end\nreturn M\n", encoding="utf-8")
            (root / "secret_py.py").write_text("SECRET = 123\n", encoding="utf-8")
            cfg = StudioConfig(project_dir=str(root), tools_dir=str(TOOLS_DIR), map_name="demo")
            self.assertEqual(verify_pakcrate(cfg, on_log=lambda *_: None), 0)

            # Invalid explicit WAR3PY_RUNTIME_SDK_DIR must fail honestly (no silent fallback)
            with mock.patch.dict(os.environ, {"WAR3PY_RUNTIME_SDK_DIR": str(root / "nonexistent_sdk")}):
                self.assertEqual(verify_pakcrate(cfg, on_log=lambda *_: None), 1)

            out_dir = root / "out"
            ok, scripts_mpak, res_mpak = pack_release_mpak(
                cfg, out_dir=out_dir, src_root=root, on_log=lambda *_: None, script_runtime="lua551"
            )
            self.assertTrue(ok)
            self.assertIsNotNone(scripts_mpak)
            self.assertIsNone(res_mpak)
            assert scripts_mpak is not None
            parsed = parse_mpak(scripts_mpak.read_bytes(), verify_crc=True)
            self.assertIn("main.lua", parsed)
            self.assertFalse(any(k.endswith(".py") or k.endswith(".pyc") for k in parsed))

            lua_entry = _build_release_war3map_lua('demo\n"x"', "1.0.0", "abcd1234")
            self.assertIn('MAP_NAME = "demo\\n\\"x\\""', lua_entry)

    def test_jass_migration_bidirectional_switch_and_imp_helpers(self) -> None:
        # Regex migration handles compressed whitespace and Player(12)
        src1 = 'call StartCampaignAI(Player(12),"tiara.ai")\n'
        mig1, n1 = _migrate_jass_boot_call(src1)
        self.assertEqual(n1, 1)
        self.assertIn('StartCampaignAI(Player(PLAYER_NEUTRAL_AGGRESSIVE), "callback")', mig1)

        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            wj = p / "war3map.j"
            wj.write_text(
                'call StartCampaignAI(Player(PLAYER_NEUTRAL_AGGRESSIVE), "callback")\n'
                'call MHDebug_EnableConsole(true)\n'
                'call MHPython_RunScript("war3map.py")\n',
                encoding="utf-8",
            )
            self.assertTrue(_sync_jass_runtime_entry(wj, "lua551"))
            t_lua = wj.read_text(encoding="utf-8")
            self.assertNotIn("MHPython_RunScript", t_lua)
            self.assertIn("MHDebug_EnableConsole(false)", t_lua)

            self.assertTrue(_sync_jass_runtime_entry(wj, "python314"))
            t_py = wj.read_text(encoding="utf-8")
            self.assertIn('call MHPython_RunScript("war3map.py")', t_py)

            # imp.ini single-line table, missing trailing comma, war3mapImported prefix, case-insensitivity
            imp = p / "imp.ini"
            imp.write_text('import = {"war3mapImported\\\\tiara.ai" , "Tiara.BLP", "keep.blp"}\n', encoding="utf-8")
            self.assertTrue(_prune_imp_entries(imp, ["tiara.ai", "tiara.blp"]))
            self.assertTrue(_ensure_imp_entries(imp, ["KEEP.BLP", "callback", "mmr_boot.tga"]))
            imp_out = imp.read_text(encoding="utf-8")
            self.assertNotIn("tiara", imp_out.lower())
            self.assertIn('"keep.blp",', imp_out)
            self.assertIn('"callback",', imp_out)
            self.assertIn('"mmr_boot.tga",', imp_out)
            self.assertEqual(imp_out.lower().count("keep.blp"), 1)

    def test_runtime_sdk_manifest_hostless_and_dual_runtime(self) -> None:
        manifest_path = TOOLS_DIR / "runtime_sdk" / "abi_manifest.json"
        has_local_bins = (TOOLS_DIR / "runtime_sdk" / "bin" / "mmr_boot.tga").is_file()
        report = validate_runtime_sdk_manifest(
            manifest_path,
            require_binaries=has_local_bins,
            verify_hashes=True,
        )
        self.assertTrue(report.ok, f"manifest validation failed: {report.errors}")
        assert report.manifest is not None
        self.assertTrue(has_capability(report.manifest, "hostless_boot"))
        self.assertTrue(has_capability(report.manifest, "dual_runtime"))
        artifact_paths = {a.path for a in report.manifest.artifacts}
        self.assertIn("bin/mmr_engine.dll", artifact_paths)
        self.assertIn("bin/mmr_boot.tga", artifact_paths)
        self.assertIn("bin/callback", artifact_paths)
        if has_local_bins:
            # Verify massive payload shrink vs legacy 25.1 MB tiara.blp (>21 MB reduction; v0.5.0 Next-Gen 352-export signed DLL ~4.05 MiB)
            boot_size = (TOOLS_DIR / "runtime_sdk" / "bin" / "mmr_boot.tga").stat().st_size
            self.assertLess(boot_size, 5 * 1024 * 1024)
            cb_text = (TOOLS_DIR / "runtime_sdk" / "bin" / "callback").read_text(encoding="ascii", errors="strict")
            self.assertIn("$5F726D6D", cb_text)  # "mmr_"
            self.assertIn("$746F6F62", cb_text)  # "boot"
            self.assertIn("$6167742E", cb_text)  # ".tga"
            self.assertNotIn("$686E6577", cb_text)  # legacy "wenh" removed


if __name__ == "__main__":
    unittest.main()
