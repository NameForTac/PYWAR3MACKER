import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from war3py_studio import app_updater
from war3py_studio.config import StudioConfig
from war3py_studio.core import runtime_sdk_manifest
from war3py_studio.qt_ui import main_window, settings_dialog, update_dialog
from war3py_studio.qt_ui.workbench_page import QtWorkbenchPage


def release(blocked=False):
    return NS(ok=True, app_update=NS(ok=True, has_update=True, remote_version="1.7.1",
                                     update_mode="installer"), sdk_has_update=True,
              sdk_update=NS(sdk_version="0.8.1"), sdk_requires_app_upgrade=blocked)


class UpdateUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.cfg = StudioConfig()
        self.summary = dict(ok=True, sdk_version="0.8.0", abi_version=1,
                            engine_dll_sha256="a" * 64, errors=[])
        self.enterContext(patch.object(runtime_sdk_manifest, "read_sdk_summary", return_value=self.summary))

    def wait_for(self, predicate):
        end = time.monotonic() + 4
        while not predicate() and time.monotonic() < end:
            QTest.qWait(10)
        self.assertTrue(predicate())

    def test_engine_stamp_and_errors(self):
        label = QLabel()
        page = NS(lbl_lamp_sdk=label, _set_lamp=QtWorkbenchPage._set_lamp)
        with TemporaryDirectory() as folder:
            cfg = NS(project_dir=folder, runtime_sdk_dir=folder)
            stamp = Path(folder) / "project.toml"
            stamp.write_text('[engine]\nsdk_version = "v0.8.0"\nsdk_sha256 = "' + "A"*64 + '"\n',
                             encoding="utf-8")
            QtWorkbenchPage._refresh_sdk_lamp(page, cfg)
            self.assertEqual(label.text(), "● 引擎库: v0.8.0 (已同步)")
            self.assertIn("#10B981", label.styleSheet())
            self.summary["engine_dll_sha256"] = "b"*64
            QtWorkbenchPage._refresh_sdk_lamp(page, cfg)
            self.assertIn("待同步到项目", label.text())
            self.assertIn("#F59E0B", label.styleSheet())
            self.summary.update(ok=False, errors=["校验摘要不匹配", "文件缺失"])
            QtWorkbenchPage._refresh_sdk_lamp(page, cfg)
            self.assertIn("#EF4444", label.styleSheet())
            self.assertIn("校验摘要不匹配", label.toolTip())
            self.assertIn("文件缺失", label.toolTip())

    def test_silent_check(self):
        win = main_window.War3PyMainWindow(self.cfg)
        self.addCleanup(win.close)
        with patch.object(main_window, "check_release_manifest", return_value=release()) as check, \
                patch.object(win, "open_update_dialog") as opened:
            win._start_silent_update_check()
            check.assert_not_called()
            win._start_silent_update_check(force=True)
            self.wait_for(lambda: "1.7.1" in win._btn_update.text())
            self.assertEqual(check.call_args.kwargs["timeout"], 4)
            win._clear_update_badge()
            check.return_value.app_update = None
            win._start_silent_update_check(force=True)
            self.wait_for(lambda: "0.8.1" in win._btn_update.text())
            win._clear_update_badge()
            check.side_effect = OSError("offline")
            win._start_silent_update_check(force=True)
            self.wait_for(lambda: check.call_count == 3)
            QTest.qWait(30)
            self.assertEqual(win._btn_update.text(), "🔄 检查更新")
            opened.assert_not_called()
            self.assertIsNone(self.app.activeModalWidget())

    def test_settings(self):
        dlg = settings_dialog.QtSettingsDialog(None, self.cfg, Mock())
        self.addCleanup(dlg.close)
        self.assertTrue(dlg.chk_auto_check_updates.isChecked())
        dlg.chk_auto_check_updates.setChecked(False)
        dlg.ed_release_manifest_url.setText(" https://example.invalid/latest.json ")
        dlg.ed_release_mirror_prefixes.setText("https://one.invalid/, ， https://two.invalid/")
        with patch.object(settings_dialog, "save_config") as save:
            dlg._save(False)
            save.assert_called_once_with(self.cfg)
        self.assertFalse(self.cfg.auto_check_updates)
        self.assertEqual(self.cfg.release_manifest_url, "https://example.invalid/latest.json")
        self.assertEqual(self.cfg.release_mirror_prefixes, ["https://one.invalid/", "https://two.invalid/"])

    def test_manifest_guard_and_modes(self):
        dlg = update_dialog.QtUpdateDialog(cfg=self.cfg)
        self.addCleanup(dlg.close)
        self.assertEqual(dlg.channel.currentIndex(), 0)
        address = dlg.url.text()
        with patch.object(update_dialog, "check_release_manifest", return_value=release(True)) as check:
            dlg.check_update()
            self.wait_for(lambda: not dlg._is_busy())
            self.assertIn("需先升级", dlg.sdk_remote.text())
            self.assertIsNone(dlg._pkg)
            self.assertFalse(dlg.apply_button.isEnabled())
            self.assertTrue(dlg.git_apply.isEnabled())
            self.assertIn("Setup.exe", dlg.remote.text())
            check.return_value = release()
            check.return_value.app_update.update_mode = "portable"
            dlg.check_update()
            self.wait_for(lambda: not dlg._is_busy())
            self.assertTrue(dlg.apply_button.isEnabled())
            self.assertIn("Portable.zip", dlg.remote.text())
        dlg.channel.setCurrentIndex(1)
        self.assertEqual(dlg.url.text(), self.cfg.update_repo_url)
        self.assertFalse(dlg.git_apply.isEnabled())
        dlg.channel.setCurrentIndex(0)
        self.assertEqual(dlg.url.text(), address)

    def test_download_progress(self):
        dlg = update_dialog.QtUpdateDialog(cfg=self.cfg)
        self.addCleanup(dlg.close)
        result = release()
        worker = update_dialog._ApplyWorker(None, None, Path("."), release=result,
                                            mirrors=("https://example.invalid/",))
        worker.progress.connect(dlg._progress)
        with patch.object(app_updater, "download_and_apply_release_update", create=True) as download:
            download.side_effect = lambda _, **kw: kw["on_progress"](1048576, 4194304)
            worker.run()
            self.assertIs(download.call_args.args[0], result)
            self.assertEqual(download.call_args.kwargs["mirror_prefixes"], worker.mirrors)
        self.assertEqual(dlg.progress_bar.value(), 25)
        self.assertIn("1.00 MB", dlg.progress_bar.text())

    def test_sdk_progress_without_content_length(self):
        dlg = update_dialog.QtUpdateDialog(cfg=self.cfg)
        self.addCleanup(dlg.close)
        pkg = release().sdk_update
        worker = update_dialog._ApplyWorker(pkg, None, Path("."), mirrors=("https://example.invalid/",))
        worker.progress.connect(dlg._progress)
        with patch.object(app_updater, "download_and_apply_sdk_package") as install:
            install.side_effect = lambda *args, **kw: kw["on_progress"](2097152, None)
            worker.run()
            self.assertIs(install.call_args.args[0], pkg)
            self.assertEqual(install.call_args.kwargs["mirror_prefixes"], worker.mirrors)
        self.assertIn("2.00 MB", dlg.progress_bar.text())
