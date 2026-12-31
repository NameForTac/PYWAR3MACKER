"""Windows 安装路径、更新交接与发布脚本契约。"""
import codecs
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from war3py_studio import app_updater as updater, config

ROOT = Path(__file__).resolve().parents[1]


class WindowsInstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.local = self.base / "local"
        self.data = self.local / "War3PyStudio"
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.local), WAR3PY_RUNTIME_SDK_DIR=""))
        self.enterContext(patch.object(config, "get_app_base_dir", return_value=self.base))
        self.enterContext(patch.object(updater, "get_app_base_dir", return_value=self.base))

    def test_modes(self):
        self.assertFalse(config.is_installed_mode())
        self.assertEqual(config.get_config_file_path(), self.base / "saver/workspaces.toml")
        (self.base / ".installed").touch()
        self.assertTrue(config.is_installed_mode())
        self.assertEqual(config.get_user_data_dir(), self.base / "saver")
        (self.base / ".use_appdata").touch()
        self.assertEqual(config.get_user_data_dir(), self.data / "saver")

    def test_permissions_and_sdk_override(self):
        cfg = config.StudioConfig(tools_dir=str(self.base / "tools"))
        sdk = self.base / "tools/runtime_sdk"
        sdk.mkdir(parents=True)
        self.assertEqual(config.get_writable_runtime_sdk_dir(cfg), sdk)
        with patch.object(Path, "open", side_effect=PermissionError):
            self.assertTrue(config.is_installed_mode())
            self.assertEqual(config.get_user_data_dir(), self.data / "saver")
            self.assertEqual(config.get_writable_runtime_sdk_dir(sdk), self.data / "runtime_sdk")
            missing = self.base / "invalid"
            os.environ["WAR3PY_RUNTIME_SDK_DIR"] = str(missing)
            self.assertEqual(cfg.runtime_sdk_dir, missing)
            self.assertEqual(config.get_writable_runtime_sdk_dir(cfg), missing)

    def test_sdk_preference(self):
        cfg = config.StudioConfig(tools_dir=str(self.base / "tools"))
        sdk = self.base / "tools/runtime_sdk"
        user = self.data / "runtime_sdk"
        for folder in (sdk, user):
            folder.mkdir(parents=True)
            (folder / "abi_manifest.json").write_text("{}", encoding="utf8")
        base = Mock(sdk_version="1.9.0", abi_version=2)
        candidate = Mock(sdk_version="1.10.0", min_studio_abi=2)
        from war3py_studio.core import runtime_sdk_manifest as manifests
        with patch.object(manifests, "load_runtime_sdk_manifest", side_effect=[base, candidate] * 3), \
                patch.object(manifests, "validate_runtime_sdk_manifest") as validate:
            validate.return_value.ok = True
            self.assertEqual(cfg.runtime_sdk_dir, user)
            validate.return_value.ok = False
            self.assertEqual(cfg.runtime_sdk_dir, sdk)
            candidate.sdk_version = "1.8.0"
            validate.return_value.ok = True
            self.assertEqual(cfg.runtime_sdk_dir, sdk)

    def test_open_targets(self):
        maps = self.base / "dist/maps"
        maps.mkdir(parents=True)
        for file in (maps / "地图.w3x", self.base / "project.toml", self.base / "地图.w3x"):
            file.touch()
            self.assertEqual(config.resolve_open_target(file), (self.base, "地图"))
        self.assertEqual(config.resolve_open_target(self.base), (self.base, "地图"))
        other = self.base / "other.toml"
        other.touch()
        for invalid in (other, self.base / "missing.w3x", r"\\host\share\a.w3x", "//host/share"):
            self.assertIsNone(config.resolve_open_target(invalid))

    def test_entry_point(self):
        import main
        project = self.base / "工程"
        maps = project / "dist/maps"
        maps.mkdir(parents=True)
        file = maps / "例子.w3x"
        file.touch()
        cfg = config.StudioConfig()
        with patch.object(config, "load_config", return_value=cfg), \
                patch.object(main, "launch_qt_gui", return_value=0) as gui, \
                patch.object(main, "run_cli", return_value=7) as cli:
            self.assertEqual(main.main([str(file)]), 0)
            self.assertEqual(cfg.recent_projects, [str(project)])
            self.assertEqual(cfg.workspace_maps[str(project)], "例子")
            for arg in ("check", "sync-sdk", "release", "install-sdk", "--help", "--version"):
                self.assertEqual(main.main([arg]), 7)
                cli.assert_called_with([arg])
            gui.assert_called_once()

    def test_reject_unverified(self):
        file = self.base / "Setup.exe"
        file.write_text("fixture")
        digest = updater.sha256_file(file)
        file.write_text("tampered")
        with patch.object(subprocess, "Popen") as launch:
            for invalid in ("", "0" * 63, "z" * 64, digest):
                with self.assertRaises(ValueError):
                    updater.launch_installer_update(file, invalid)
            with self.assertRaises(ValueError):
                updater.launch_installer_update(Path(r"\\host\share\Setup.exe"), digest)
            launch.assert_not_called()

    def check_repo(self, cache):
        (cache / ".git").mkdir(exist_ok=True)
        with patch.object(updater, "_get_update_cache_dir", return_value=cache), \
                patch.object(updater, "_run_git", return_value=(0, "", "")), \
                patch.object(updater.shutil, "which", return_value="git"):
            return updater.check_app_update("https://example.org/repo.git")

    def test_select_by_hash_and_reject_staged_tampering(self):
        cache = self.base / "repo"
        cache.mkdir()
        (cache / "War3PyStudio_old_Setup.exe").write_text("old")
        file = cache / "War3PyStudio_new_Setup.exe"
        file.write_text("new")
        (cache / "version.json").write_text(json.dumps(dict(
            version="99.0", installer_sha256=updater.sha256_file(file))))
        result = self.check_repo(cache)
        self.assertEqual(result.installer_file, file)
        staged = updater.stage_app_update(result)
        (staged / "Setup.exe").write_text("altered")
        with patch.object(subprocess, "Popen") as launch, self.assertRaises(ValueError):
            updater.launch_self_update_script(staged)
        launch.assert_not_called()
        self.assertFalse(staged.exists())

    def test_missing_setup_keeps_portable_flow(self):
        cache = self.base / "repo"
        cache.mkdir()
        exe = cache / "PY作图小助手.exe"
        exe.write_text("portable")
        (cache / "version.json").write_text(json.dumps(dict(
            version="99.0", installer_file="War3PyStudio_v99_Setup.exe",
            exe_sha256=updater.sha256_file(exe))))
        (self.base / ".installed").touch()
        result = self.check_repo(cache)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.update_mode, "portable")
        self.assertEqual(result.exe_file, exe)
        self.assertTrue(result.sha256_verified)

    def test_installed_update(self):
        cache = self.base / "repo"
        cache.mkdir()
        file = cache / "War3PyStudio_v99.0_Setup.exe"
        file.write_text("fixture")
        digest = updater.sha256_file(file)
        (cache / "version.json").write_text(json.dumps(dict(
            version="99.0", installer_file=file.name, installer_sha256=digest)))
        (self.base / ".installed").touch()
        result = self.check_repo(cache)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.update_mode, "installer")
        with patch.object(updater, "directory_writable", return_value=False):
            staged = updater.stage_app_update(result)
        self.assertEqual(staged.parent, self.data / "_update_staging")
        with patch.object(tempfile, "gettempdir", return_value=str(self.base)), \
                patch.object(subprocess, "Popen") as launch:
            script = updater.launch_self_update_script(staged, wait_pid=1234)
            launch.assert_called_once()
            code = script.read_text(encoding="utf-8-sig")
            for token in ("1234", "WaitForExit", digest, "Get-FileHash", "Remove-Item",
                          "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-"):
                self.assertIn(token, code)
            self.assertEqual(updater.sha256_file(script.parent / "Setup.exe"), digest)
        self.parse_powershell(script)

    def test_readonly_portable_staging(self):
        source = self.base / "source"
        source.mkdir()
        result = updater.UpdateCheckResult(ok=True, source_root=source)
        with patch.object(updater, "directory_writable", return_value=False):
            self.assertEqual(updater.stage_app_update(result), self.data / "_update_staging")

    def parse_powershell(self, file):
        if os.name != "nt":
            self.skipTest("Windows PowerShell required")
        cmd = ("$tokens=$null; $errors=$null; "
               "[void][System.Management.Automation.Language.Parser]::ParseFile("
               "$env:SCRIPT_UNDER_TEST,[ref]$tokens,[ref]$errors); "
               "if ($errors.Count) { $errors | Out-String | Write-Output; exit 1 }")
        proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
                              env=dict(os.environ, SCRIPT_UNDER_TEST=str(file)), capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_build_ast(self):
        self.parse_powershell(ROOT / "build_installer.ps1")

    def test_inno_contract(self):
        raw = (ROOT / "installer/War3PyStudio.iss").read_bytes()
        self.assertTrue(raw.startswith(codecs.BOM_UTF8))
        text = raw.decode("utf-8-sig")
        for section in ("Setup", "Languages", "Messages", "CustomMessages", "Tasks",
                        "Files", "Registry", "Run", "Code"):
            self.assertIn(f"[{section}]", text)
        for token in ('MessagesFile: "compiler:Default.isl"', r'Excludes: "saver\*,saver"',
                      "PrivilegesRequired=lowest", "skipifsilent", "MB_DEFBUTTON2", ".installed"):
            self.assertIn(token, text)
        self.assertEqual(text.count('""%1"""'), 2)
        self.assertNotIn("ChineseSimplified.isl", text)

