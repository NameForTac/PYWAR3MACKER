"""End-to-end tests for the unified 32-bit mmr_engine (U1~U5) SDK 4-hop update pipeline."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from war3py_studio.app_updater import install_local_sdk_package
from war3py_studio.checker import run_env_check
from war3py_studio.config import StudioConfig, resolve_bundled_tools_dir
from war3py_studio.core.runtime_sdk_manifest import read_sdk_summary, validate_runtime_sdk_manifest
from war3py_studio.project_meta import load_project_meta
from war3py_studio.runner import sync_project_engine_sdk

STUDIO_ROOT = Path(__file__).resolve().parents[1]
REAL_SDK_DIR = STUDIO_ROOT / "tools" / "runtime_sdk"
RELEASE_INDEX = STUDIO_ROOT.parent / "outputs" / "sdk_releases" / "sdk_packages.json"
_SDK_VER = json.loads((REAL_SDK_DIR / "abi_manifest.json").read_text(encoding="utf-8")).get("sdk_version", "0.9.0")
RELEASE_ZIP = STUDIO_ROOT.parent / "outputs" / "sdk_releases" / f"runtime_sdk_v{_SDK_VER}.zip"


class UnifiedSdkUpdateE2ETests(unittest.TestCase):
    def test_single_tools_dir_and_no_ydwe_required(self) -> None:
        tools_dir = resolve_bundled_tools_dir()
        self.assertEqual(tools_dir.resolve(), (STUDIO_ROOT / "tools").resolve())
        self.assertFalse((tools_dir / "ydwe").exists())
        self.assertFalse((tools_dir / "runtime_sdk" / "x64_renderer").exists())
        self.assertTrue((tools_dir / "runtime_sdk" / "bin" / "mmr_engine.dll").is_file())
        self.assertTrue((tools_dir / "runtime_sdk" / "bin" / "mmr_shader_cook.exe").is_file())
        self.assertTrue((tools_dir / "runtime_sdk" / "sdk" / "python" / "mmr_render.py").is_file())

    def test_real_6_artifact_manifest_and_summary(self) -> None:
        manifest_path = REAL_SDK_DIR / "abi_manifest.json"
        report = validate_runtime_sdk_manifest(manifest_path, require_binaries=True, verify_hashes=True)
        self.assertTrue(report.ok, report.errors)
        summary = read_sdk_summary(REAL_SDK_DIR)
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["engine_arch"], "x86")
        self.assertGreaterEqual(summary["artifact_count"], 6)
        self.assertEqual(len(summary["engine_dll_sha256"]), 64)

    def test_offline_zip_and_index_atomic_install_and_downgrade_guard(self) -> None:
        if not RELEASE_ZIP.is_file() or not RELEASE_INDEX.is_file():
            self.skipTest("SDK release artifacts not built yet")
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "runtime_sdk"
            manifest = install_local_sdk_package(RELEASE_ZIP, target, expected_abi=1)
            self.assertEqual(manifest.sdk_version, _SDK_VER)
            self.assertTrue((target / "bin" / "mmr_engine.dll").is_file())
            self.assertTrue((target / "bin" / "mmr_shader_cook.exe").is_file())
            self.assertTrue((target / "sdk" / "python" / "mmr_render.py").is_file())
            self.assertTrue((target / "sdk" / "lua" / "mmr_render.lua").is_file())

            # Same-version reinstall via sdk_packages.json index succeeds cleanly
            manifest2 = install_local_sdk_package(RELEASE_INDEX, target, expected_abi=1, current_sdk_version=_SDK_VER)
            self.assertEqual(manifest2.sdk_version, _SDK_VER)

            # Strict downgrade must be rejected without corrupting target
            with self.assertRaises(ValueError):
                install_local_sdk_package(RELEASE_ZIP, target, expected_abi=1, current_sdk_version="9.9.9")
            self.assertTrue(validate_runtime_sdk_manifest(target / "abi_manifest.json", require_binaries=True, verify_hashes=True).ok)

    def test_project_sync_and_env_check_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "demo_map"
            (proj / "src").mkdir(parents=True)
            (proj / "dist" / "maps" / "demo_map" / "map").mkdir(parents=True)
            (proj / "dist" / "maps" / "demo_map" / "resource").mkdir(parents=True)
            (proj / "dist" / "maps" / "demo_map" / "table").mkdir(parents=True)
            (proj / "dist" / "maps" / "demo_map" / "table" / "imp.ini").write_text("import = {}\n", encoding="utf-8")

            cfg = StudioConfig(
                project_dir=str(proj),
                tools_dir=str(STUDIO_ROOT / "tools"),
                map_name="demo_map",
                python32_dir=str(STUDIO_ROOT / "tools" / "python314-32"),
            )

            # Before sync: env check warns that project engine SDK is unsynced, and NEVER demands YDWE
            pre_items = run_env_check(cfg)
            self.assertFalse(any("YDWE" in it.title for it in pre_items))
            self.assertTrue(any(it.level == "WARN" and "未同步" in it.title for it in pre_items))

            # Run 1-click project engine SDK sync
            res = sync_project_engine_sdk(cfg, on_log=lambda *_: None)
            self.assertTrue(res["ok"], res)
            self.assertTrue((proj / "src" / "stubs" / "mmr_engine.pyi").is_file())
            self.assertTrue((proj / "src" / "sdk" / "mmr_render.py").is_file())
            self.assertTrue((proj / "dist" / "maps" / "demo_map" / "map" / "callback").is_file())
            self.assertTrue((proj / "dist" / "maps" / "demo_map" / "resource" / "mmr_boot.tga").is_file())

            # project.toml records engine SDK version & SHA-256 stamp
            meta = load_project_meta(proj)
            self.assertEqual(meta.engine_sdk_version, res["sdk_version"])
            self.assertEqual(meta.engine_sdk_sha256, res["engine_dll_sha256"])

            # After sync: env check has ZERO engine-unsynced warning
            post_items = run_env_check(cfg)
            self.assertFalse(any("未同步" in it.title for it in post_items))


if __name__ == "__main__":
    unittest.main()
