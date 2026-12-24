import hashlib
import json
import subprocess
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import war3py_studio.app_updater as updater
from war3py_studio.app_updater import (
    SdkPackageSpec,
    check_app_update,
    check_sdk_package_update,
    download_and_apply_sdk_package,
    launch_self_update_script,
)


def make_package(
    root: Path,
    *,
    sdk_version: str = "2.0.0",
    abi: int = 1,
    minimum: int = 1,
    extra_entries: dict[str, bytes] | None = None,
    name: str = "sdk.zip",
    include_manifest: bool = True,
) -> Path:
    payload = root / (name + "_payload")
    payload.mkdir(exist_ok=True)
    binary = payload / "bin" / "mmr_engine.dll"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_bytes(b"new-sdk")
    manifest = {
        "schema_version": 1,
        "sdk_version": sdk_version,
        "abi_version": abi,
        "min_studio_abi": minimum,
        "generated_at_utc": "2026-12-24T00:00:00Z",
        "artifacts": [
            {
                "path": "bin/mmr_engine.dll",
                "sha256": hashlib.sha256(b"new-sdk").hexdigest(),
                "size_bytes": 7,
            }
        ],
    }
    if include_manifest:
        (payload / "abi_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    archive = root / name
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(payload.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(payload).as_posix())
        for rel, data in (extra_entries or {}).items():
            z.writestr(rel, data)
    return archive


class TransactionalUpdaterTests(unittest.TestCase):
    def test_http_manifest_download_500_and_redirect_to_ftp_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            archive = make_package(root, sdk_version="2.0.0")
            good_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
            body = json.dumps(
                {
                    "sdk_version": "2.0.0",
                    "abi_version": 1,
                    "min_studio_abi": 1,
                    "archive_url": "sdk.zip",
                    "archive_sha256": good_sha,
                }
            ).encode()
            bad_file_manifest = json.dumps(
                {
                    "sdk_version": "2.0.0",
                    "abi_version": 1,
                    "min_studio_abi": 1,
                    "archive_url": "file:////attacker/share/sdk.zip",
                    "archive_sha256": good_sha,
                }
            ).encode()

            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    if self.path.endswith("/500.zip"):
                        self.send_response(500)
                        self.end_headers()
                        return
                    if self.path.endswith("/redirect_ftp"):
                        self.send_response(302)
                        self.send_header("Location", "ftp://example.invalid/sdk.zip")
                        self.end_headers()
                        return
                    if self.path.endswith("/unc_manifest.json"):
                        self.send_response(200)
                        self.send_header("Content-Length", str(len(bad_file_manifest)))
                        self.end_headers()
                        self.wfile.write(bad_file_manifest)
                        return
                    data = archive.read_bytes() if self.path.endswith("sdk.zip") else body
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

                def log_message(self, *_):
                    pass

            server = HTTPServer(("127.0.0.1", 0), Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                base = f"http://127.0.0.1:{server.server_port}/"
                pkg = check_sdk_package_update(base + "index.json")
                target = root / "sdk"
                (target / "bin").mkdir(parents=True)
                (target / "bin" / "keep.dll").write_bytes(b"keep-old")

                # 1. HTTP 500 during archive download must leave existing installation intact
                bad_pkg = SdkPackageSpec("2.0.0", 1, 1, base + "500.zip", good_sha, "", base + "index.json")
                with self.assertRaises(Exception):
                    download_and_apply_sdk_package(bad_pkg, target)
                self.assertEqual((target / "bin" / "keep.dll").read_bytes(), b"keep-old")

                # 2. HTTP 302 redirect to ftp:// must be blocked
                with self.assertRaisesRegex(ValueError, "disallowed URL scheme"):
                    check_sdk_package_update(base + "redirect_ftp")

                # 3. Remote HTTP manifest pointing to file:////attacker/share UNC must be rejected
                with self.assertRaisesRegex(ValueError, "non-HTTP archive URL"):
                    check_sdk_package_update(base + "unc_manifest.json")

                # 4. Successful HTTP upgrade swaps cleanly and removes backup
                download_and_apply_sdk_package(pkg, target)
                self.assertEqual((target / "bin" / "mmr_engine.dll").read_bytes(), b"new-sdk")
                self.assertEqual([p.name for p in root.iterdir() if p.name.startswith("_sdk_backup_")], [])
            finally:
                server.shutdown()
                server.server_close()

    def test_abi_zip_slip_windows_suffix_bypass_and_symlink_with_valid_sha(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # ABI incompatibility gate
            archive = make_package(root, abi=1, minimum=99, name="abi_bad.zip")
            index = root / "index.json"
            index.write_text(
                json.dumps(
                    {
                        "sdk_version": "2.0.0",
                        "abi_version": 1,
                        "min_studio_abi": 99,
                        "archive_url": archive.name,
                        "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "ABI incompatible"):
                check_sdk_package_update(str(index))  # Also exercises raw Windows drive path D:\...

            # Zip Slip variants (POSIX, backslash, drive-relative) with valid manifest + valid SHA-256
            for idx, slip_name in enumerate(("../escape.bin", r"..\escape.bin", "C:escape.dll")):
                slip_zip = make_package(root, extra_entries={slip_name: b"evil"}, name=f"slip_{idx}.zip")
                pkg = SdkPackageSpec("2.0.0", 1, 1, slip_zip.as_uri(), hashlib.sha256(slip_zip.read_bytes()).hexdigest())
                with self.assertRaisesRegex(ValueError, "Zip Slip"):
                    download_and_apply_sdk_package(pkg, root / "sdk_slip")
                self.assertFalse((root / "escape.bin").exists())

            # Forbidden suffix & Windows normalization bypasses (trailing dot, space, NTFS ADS) with valid SHA-256!
            for idx, (bad_entry, pattern) in enumerate(
                [
                    ("bin/leak.pdb", "forbidden SDK artifact"),
                    ("bin/leak.pdb.", "unsafe Windows path segment"),
                    ("bin/leak.pdb ", "unsafe Windows path segment"),
                    ("bin/leak.pdb:$DATA", "Zip Slip"),
                    ("bin/undeclared.dll", "undeclared file"),
                ]
            ):
                bad_zip = make_package(root, extra_entries={bad_entry: b"secret"}, name=f"forbid_{idx}.zip")
                pkg = SdkPackageSpec("2.0.0", 1, 1, bad_zip.as_uri(), hashlib.sha256(bad_zip.read_bytes()).hexdigest())
                with self.assertRaisesRegex(ValueError, pattern):
                    download_and_apply_sdk_package(pkg, root / "sdk_forbid")

            # Unix symlink AND Windows reparse point (0x0400) with valid manifest + valid SHA-256
            for idx, attr in enumerate((0o120777 << 16, 0x0400)):
                sym_zip = make_package(root, name=f"sym_{idx}.zip")
                with zipfile.ZipFile(sym_zip, "a") as z:
                    zi = zipfile.ZipInfo("bin/link.dll")
                    zi.external_attr = attr
                    z.writestr(zi, "target")
                pkg = SdkPackageSpec("2.0.0", 1, 1, sym_zip.as_uri(), hashlib.sha256(sym_zip.read_bytes()).hexdigest())
                with self.assertRaisesRegex(ValueError, "symlink entry rejected"):
                    download_and_apply_sdk_package(pkg, root / "sdk_sym")

    def test_zip_bomb_entry_count_and_size_caps(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            big_zip = make_package(root, extra_entries={"stubs/big.pyi": b"A" * 4096}, name="bomb.zip")
            pkg = SdkPackageSpec("2.0.0", 1, 1, big_zip.as_uri(), hashlib.sha256(big_zip.read_bytes()).hexdigest())
            with patch.object(updater, "_MAX_ARCHIVE_BYTES", 1024):
                with self.assertRaisesRegex(ValueError, "exceeds size limit"):
                    download_and_apply_sdk_package(pkg, root / "sdk_bomb")
            with patch.object(updater, "_MAX_ZIP_ENTRIES", 1):
                with self.assertRaisesRegex(ValueError, "max entry count"):
                    download_and_apply_sdk_package(pkg, root / "sdk_entries")

    def test_bad_sha_and_git_arg_injection_and_unsupported_scheme(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            archive = make_package(root, name="sha.zip")
            pkg = SdkPackageSpec("2.0.0", 1, 1, archive.as_uri(), "0" * 64)
            with self.assertRaisesRegex(ValueError, "archive SHA-256 mismatch"):
                download_and_apply_sdk_package(pkg, root / "sdk")
            with self.assertRaisesRegex(ValueError, "unsupported update URL scheme"):
                check_sdk_package_update("ftp://example.invalid/sdk_packages.json")
            for unc in ("file:///%2fattacker/share/sdk.zip", r"\/attacker/share/sdk.zip", r"/\attacker/share/sdk.zip"):
                with self.assertRaisesRegex(ValueError, "UNC"):
                    check_sdk_package_update(unc)
            res0 = check_app_update(r"\\attacker\share\repo", "main")
            self.assertFalse(res0.ok)
            self.assertIn("UNC", res0.error)
            res1 = check_app_update("--upload-pack=calc.exe", "main")
            self.assertFalse(res1.ok)
            self.assertIn("must not start with '-'", res1.error)
            res2 = check_app_update("https://github.com/example/repo.git", "--evil-branch")
            self.assertFalse(res2.ok)
            self.assertIn("invalid Git branch", res2.error)

    def test_real_post_swap_validation_failure_rolls_back_atomically(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            archive = make_package(root, name="rb.zip")
            index = root / "sdk_packages.json"
            index.write_text(
                json.dumps(
                    {
                        "sdk_version": "2.0.0",
                        "abi_version": 1,
                        "min_studio_abi": 1,
                        "archive_url": archive.name,
                        "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                    }
                ),
                encoding="utf-8",
            )
            pkg = check_sdk_package_update(index.as_uri())
            target = root / "runtime_sdk"
            (target / "bin").mkdir(parents=True)
            (target / "abi_manifest.json").write_text("old", encoding="utf-8")
            (target / "bin" / "old.dll").write_bytes(b"old")

            real_validate = updater.validate_runtime_sdk_manifest
            calls = {"n": 0}

            def fail_on_second(path, **kwargs):
                calls["n"] += 1
                if calls["n"] == 2:
                    return type("R", (), {"ok": False, "errors": ["simulated post-swap tamper"], "manifest": None})()
                return real_validate(path, **kwargs)

            with patch.object(updater, "validate_runtime_sdk_manifest", side_effect=fail_on_second):
                with self.assertRaisesRegex(ValueError, "post-swap SDK validation failed"):
                    download_and_apply_sdk_package(pkg, target)

            self.assertEqual((target / "abi_manifest.json").read_text(encoding="utf-8"), "old")
            self.assertEqual((target / "bin" / "old.dll").read_bytes(), b"old")
            self.assertEqual([p.name for p in root.iterdir() if p.name.startswith("_sdk_backup_")], [])
            self.assertEqual([p.name for p in root.iterdir() if p.name.startswith("_sdk_failed_")], [])

    def test_self_update_script_real_execution_and_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            app = root / "app_dir"
            staging = app / "_update_staging"
            app.mkdir()
            staging.mkdir()
            (app / "keep.txt").write_text("old-v1", encoding="utf-8")
            (staging / "keep.txt").write_text("new-v2", encoding="utf-8")
            with patch("war3py_studio.app_updater.subprocess.Popen"):
                ps1 = launch_self_update_script(staging, app_dir=app, wait_pid=0)
            text = ps1.read_text(encoding="utf-8-sig")
            self.assertNotIn("SilentlyContinue", text)
            self.assertIn("$backupComplete", text)
            self.assertIn("$swapStarted", text)
            # Execute the real generated PowerShell script on our temp directory
            res = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)],
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual((app / "keep.txt").read_text(encoding="utf-8"), "new-v2")
            self.assertFalse(staging.exists())
            self.assertEqual([p.name for p in root.iterdir() if p.name.startswith("_war3py_update_backup_")], [])

    def test_qt_dialog_offscreen_invalidation_and_busy_close_guard(self):
        try:
            from PySide6.QtWidgets import QApplication
            from war3py_studio.qt_ui.update_dialog import QtUpdateDialog
        except ImportError:
            self.skipTest("PySide6 unavailable")
        app = QApplication.instance() or QApplication([])
        dlg = QtUpdateDialog()
        self.assertEqual(dlg.windowTitle(), "检查更新")
        # Editing URL or channel invalidates cached spec and disables apply button
        dlg._pkg = SdkPackageSpec("2.0.0", 1, 1, "https://example.invalid/a.zip", "0" * 64)
        dlg.apply_button.setEnabled(True)
        dlg.url.setText("https://example.invalid/other.json")
        self.assertIsNone(dlg._pkg)
        self.assertFalse(dlg.apply_button.isEnabled())
        # Esc / reject() must be blocked while background worker is busy
        dlg._busy = True
        dlg.reject()
        self.assertIn("仍在执行", dlg.log_view.toPlainText())
        dlg._busy = False
        dlg.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
