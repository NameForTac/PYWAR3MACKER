"""Release channel tests. All payloads are temporary fixtures."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zipfile

from war3py_studio import app_updater as up, config

ORIGIN = "https://github.com/example/releases/latest.json"
MIRRORS = ["https://one.example///", "https://two.example"]
HASH = "b" * 64


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(up, "get_app_base_dir", return_value=self.root))
        self.index = {
            "schema_version": 1,
            "app": {
                "version": "2.0",
                "installer": {"file": "Setup.exe", "sha256": HASH, "urls": [ORIGIN + "/Setup.exe"]},
                "portable": {"file": "portable.zip", "sha256": HASH, "urls": [ORIGIN + "/portable.zip"]},
            },
            "sdk": {"sdk_version": "3.0", "abi_version": 2, "min_studio_abi": 1,
                    "sha256": HASH, "urls": [ORIGIN + "/sdk.zip", "https://cdn.example/sdk.zip"]},
        }

    def check(self, **kwargs):
        with patch.object(up, "_read_url_limited", return_value=json.dumps(self.index).encode()):
            return up.check_release_manifest(ORIGIN, current_app_version="1.9", **kwargs)

    def test_mirrors(self):
        local = ["file:///test", "http://127.0.0.1/a", "https://github.com.evil.example/a"]
        bad = ["http://bad", "https://a b/", "https://x\n/", "https://", "https://x@bad"]
        self.assertEqual(up.expand_mirror_urls([ORIGIN, ORIGIN, *local], MIRRORS + bad),
                         ["https://one.example/" + ORIGIN, "https://two.example/" + ORIGIN, ORIGIN, *local])
        for host in ("objects.githubusercontent.com", "raw.githubusercontent.com"):
            url = f"https://{host}/x"
            self.assertEqual(len(up.expand_mirror_urls([url], MIRRORS)), 3)

    def test_manifest_failover(self):
        err = urllib.error.HTTPError(ORIGIN, 500, "failed", {}, None)
        with patch.object(up, "_read_url_limited", side_effect=[err, json.dumps(self.index).encode()]) as read:
            res = up.check_release_manifest(ORIGIN, current_app_version="1", mirror_prefixes=MIRRORS)
        self.assertTrue(res.ok, res.error)
        self.assertEqual(read.call_count, 2)
        self.assertEqual(res.used_url, "https://two.example/" + ORIGIN)

    def test_dispatch_and_gate(self):
        res = self.check(current_sdk_version="2")
        self.assertTrue(res.ok, res.error)
        self.assertEqual(res.app_update.update_mode, "portable_zip")
        self.assertTrue(res.sdk_has_update)
        self.assertEqual(len(res.sdk_update.archive_urls), 2)
        (self.root / ".installed").touch()
        self.index["sdk"]["min_studio_abi"] = 2
        res = self.check()
        self.assertTrue(res.ok, res.error)
        self.assertEqual(res.app_update.update_mode, "installer")
        self.assertTrue(res.app_update.has_update)
        self.assertTrue(res.sdk_requires_app_upgrade)
        self.assertFalse(res.sdk_has_update)
        self.assertEqual(res.sdk_update.sdk_version, "3.0")

    def test_equal_and_downgrade(self):
        self.index["app"]["version"] = "1.9.0"
        self.index["sdk"] = {"available": False}
        self.assertFalse(self.check().app_update.has_update)
        self.index["app"]["version"] = "1.8"
        self.assertIn("downgrade", self.check().error)

    def test_hash_and_protocol_validation(self):
        for node in (self.index["sdk"], self.index["app"]["portable"]):
            node["sha256"] = "x" * 64
            self.assertFalse(self.check().ok)
            node["sha256"] = HASH
        opener = up._build_safe_opener({"https"})
        handler = next(h for h in opener.handlers if isinstance(h, urllib.request.HTTPRedirectHandler))
        for url in ("http://example.org/a", "file:///local"):
            self.index["sdk"]["urls"] = [url]
            self.assertFalse(self.check().ok)
            with self.assertRaises(ValueError):
                handler.redirect_request(urllib.request.Request(ORIGIN), None, 302, "", {}, url)

    def test_download_progress_and_hash(self):
        asset = self.root / "fixture"
        asset.write_bytes(b"1" * 150000)
        req = up.UpdateCheckResult(ok=True, update_mode="installer", download_sha256=HASH,
                                   download_urls=[(self.root / "missing").as_uri(), asset.as_uri()])
        events = []
        with patch.object(up, "launch_installer_update") as launch:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                up.download_and_apply_release_update(req)
            launch.assert_not_called()
            req.download_sha256 = up.sha256_file(asset)
            up.download_and_apply_release_update(req, on_progress=lambda *args: events.append(args))
            launch.assert_called_once()
            self.assertFalse(launch.call_args.args[0].exists())
        self.assertGreater(len(events), 1)
        self.assertEqual(events[-1], (150000, 150000))

    def test_unknown_http_length(self):
        response = io.BytesIO(b"payload")
        response.headers = {}
        response.geturl = lambda: ORIGIN
        events = []
        with patch.object(up, "_build_safe_opener") as opener:
            opener.return_value.open.return_value = response
            up._stream_url_to_file(ORIGIN, self.root / "out", 20, on_progress=lambda *a: events.append(a))
        self.assertEqual(events, [(7, 0)])

    def portable(self, entry):
        source = self.root / "test.zip"
        with zipfile.ZipFile(source, "w") as z:
            z.writestr("bundle/PY作图小助手.exe", "fixture")
            z.writestr(entry, "excluded")
        return up.UpdateCheckResult(ok=True, update_mode="portable_zip", download_urls=[source.as_uri()],
                                    download_sha256=up.sha256_file(source))

    def test_portable_preserves_saver(self):
        with patch.object(up, "launch_self_update_script") as launch:
            up.download_and_apply_release_update(self.portable("bundle/SaVer/workspaces.toml"))
            stage = launch.call_args.args[0]
            self.addCleanup(shutil.rmtree, stage)
            self.assertEqual([item.name for item in stage.iterdir()], ["PY作图小助手.exe"])

    def test_zip_rejections(self):
        link = zipfile.ZipInfo("bundle/link")
        link.external_attr = 0o120777 << 16
        junction = zipfile.ZipInfo("bundle/junction")
        junction.external_attr = 0x400
        with patch.object(up, "launch_self_update_script") as launch:
            for entry in ("../escape", "bundle/C:/bad", "bundle/CON.txt", link, junction):
                with self.subTest(entry=entry), self.assertRaises(ValueError):
                    up.download_and_apply_release_update(self.portable(entry))
            launch.assert_not_called()

    def test_sdk_failover_and_progress(self):
        file = self.root / "fixture"
        file.write_bytes(b"data")
        pkg = up.SdkPackageSpec("2", 1, 1, file.as_uri(), hashlib.sha256(b"data").hexdigest(),
                                archive_urls=((self.root / "missing").as_uri(), file.as_uri()))
        events = []
        with patch.object(up, "_extract_sdk_zip_safe", side_effect=RuntimeError("reached extraction")):
            with self.assertRaisesRegex(RuntimeError, "reached extraction"):
                up.download_and_apply_sdk_package(pkg, self.root / "target", 1, 30,
                                                  on_progress=lambda *args: events.append(args))
        self.assertEqual(events, [(4, 4)])

    def test_config(self):
        path = self.root / "workspaces.toml"
        path.write_text('map_name = "legacy"', encoding="utf8")
        with patch.object(config.StudioConfig, "default", side_effect=config.StudioConfig), \
                patch.object(config, "resolve_bundled_tools_dir", return_value=self.root / "absent"), \
                patch.object(config, "detect_war3_dir", return_value=""), \
                patch.object(config, "detect_kkwe_dir", return_value=""):
            cfg = config.load_config(path)
            self.assertTrue(cfg.auto_check_updates)
            self.assertEqual(cfg.map_name, "legacy")
            self.assertEqual(cfg.release_mirror_prefixes, ["https://ghfast.top/", "https://gh-proxy.com/"])
            cfg.release_manifest_url = ORIGIN
            cfg.auto_check_updates = False
            for mirrors in (MIRRORS, []):
                cfg.release_mirror_prefixes = mirrors
                config.save_config(cfg, path)
                loaded = config.load_config(path)
                self.assertEqual(loaded.release_manifest_url, ORIGIN)
                self.assertEqual(loaded.release_mirror_prefixes, mirrors)
                self.assertFalse(loaded.auto_check_updates)

    @unittest.skipUnless(os.name == "nt", "requires Windows PowerShell")
    def test_generated_index_roundtrip(self):
        script = Path(__file__).resolve().parents[1] / "build_installer.ps1"
        (self.root / "abi.json").write_text(json.dumps(dict(
            sdk_version="3.0", abi_version=2, min_studio_abi=1)))
        (self.root / "pkg.json").write_text(json.dumps(dict(
            sdk_version="3.0", archive_sha256=HASH, archive_size_bytes=42, archive_url="sdk-test.zip")))
        for name in ("installer.txt", "portable.txt"):
            (self.root / name).write_text("fixture")
        # Load only the three pure release helpers, never execute the build entry point.
        cmd = r"""
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$t=$null; $e=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($env:TEST_SCRIPT,[ref]$t,[ref]$e)
foreach ($node in $ast.EndBlock.Statements) {
    if ($node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
        $node.Name -in @('Get-ReleaseHash','Get-ReleaseAsset','Write-ReleaseIndex')) {
        . ([scriptblock]::Create($node.Extent.Text))
    }
}
$version='2.0'
$info=[pscustomobject]@{changelog='test'}
$utf8=New-Object System.Text.UTF8Encoding($false)
$work=$env:TEST_ROOT
Set-Location -LiteralPath $work
Write-ReleaseIndex installer.txt portable.txt with-sdk.json "$work\abi.json" "$work\pkg.json"
Write-ReleaseIndex installer.txt missing.txt app-only.json "$work\abi.json" "$work\missing.json"
"""
        proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
                              env=dict(os.environ, TEST_SCRIPT=str(script), TEST_ROOT=str(self.root)),
                              cwd=self.root, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        path = self.root / "with-sdk.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["sdk"]["size_bytes"], 42)
        self.assertEqual(data["sdk"]["urls"], [
            "https://github.com/NameForTac/PYWAR3MACKER/releases/download/v2.0/sdk-test.zip"])
        result = up.check_release_manifest(path.as_uri(), current_app_version="1")
        self.assertTrue(result.ok, result.error)
        self.assertTrue(result.sdk_has_update)
        self.assertEqual(result.app_update.update_mode, "portable_zip")
        self.assertEqual(result.app_update.download_sha256, up.sha256_file(self.root / "portable.txt"))
        result = up.check_release_manifest((self.root / "app-only.json").as_uri(), current_app_version="1")
        self.assertTrue(result.ok, result.error)
        self.assertIsNone(result.sdk_update)
        self.assertEqual(result.app_update.update_mode, "installer")

    @unittest.skipUnless(os.name == "nt", "requires Windows PowerShell")
    def test_build_ast(self):
        script = Path(__file__).resolve().parents[1] / "build_installer.ps1"
        cmd = ("$t=$null; $e=$null; [void][System.Management.Automation.Language.Parser]::"
               "ParseFile($env:TEST_SCRIPT,[ref]$t,[ref]$e); if ($e.Count) { $e; exit 1 }")
        proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
                              env=dict(os.environ, TEST_SCRIPT=str(script)), capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

