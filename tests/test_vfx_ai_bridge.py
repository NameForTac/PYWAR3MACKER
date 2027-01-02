import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QFileSystemWatcher, QPoint, QRect, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea

from war3py_studio.qt_ui import unit_timeline_workbench as timeline
from war3py_studio.qt_ui.theme import build_qss
from war3py_studio.qt_ui.vfx_composer_widget import QtVfxComposerWidget


class VfxBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.assets = self.root / "assets"
        self.folder = self.assets / "vfx"
        self.folder.mkdir(parents=True)
        self.path = self.folder / "d4_boss_titan_slam.mmrfx"
        self.fx = QtVfxComposerWidget(asset_dir=self.assets)
        self.addCleanup(self.fx.deleteLater)
        self.addCleanup(self.fx.close)
        self.data = self.fx.export_document()
        self.data.update(tag="slam", name="烈焰冲击")
        self.write_fx()

    def write_fx(self, name=None, atomic=False):
        if name:
            self.data["name"] = name
        target = self.path.with_suffix(".tmp") if atomic else self.path
        target.write_text(json.dumps(self.data), encoding="utf-8")
        if atomic:
            for attempt in range(8):
                try:
                    os.replace(target, self.path)
                    break
                except PermissionError:
                    if attempt == 7:
                        raise
                    QTest.qWait(25)

    def wait_for(self, predicate):
        end = time.monotonic() + 4
        while not predicate() and time.monotonic() < end:
            QTest.qWait(25)
        self.assertTrue(predicate())

    def test_index_and_theme(self):
        combo = self.fx.template_combo
        self.wait_for(lambda: combo.findData(str(self.path)) >= 0)
        index = combo.findText("项目特效 / " + self.path.stem)
        self.assertGreater(index, 0)
        combo.setCurrentIndex(index)
        self.fx._load_selected_template()
        self.assertEqual(self.fx.current_path, self.path)
        self.fx.add_track()
        before = self.fx.export_document()
        (self.folder / "aaa.mmrfx").write_text("{}", encoding="utf-8")
        self.wait_for(lambda: combo.findText("项目特效 / aaa") >= 0)
        self.assertLess(combo.findText("项目特效 / aaa"), combo.currentIndex())
        self.assertEqual(self.fx.export_document(), before)
        self.assertTrue(self.fx.auto_watch_cb.isChecked())
        for widget in (self.fx.auto_watch_cb, self.fx.copy_ai_prompt_btn):
            self.assertEqual(widget.styleSheet(), "")

    def test_replace_partial_and_save(self):
        self.assertTrue(self.fx.load_mmrfx_file(self.path))
        loaded = Mock()
        self.fx.document_loaded.connect(loaded)
        with patch.object(self.fx, "_connected", return_value=True), patch.object(self.fx, "hot_reload") as push:
            self.write_fx("原子替换", atomic=True)
            self.wait_for(lambda: loaded.call_count == 1)
            self.assertIn("外部已更新", self.fx.live_status.text())
            self.assertEqual(self.fx.export_document()["name"], "原子替换")
            push.assert_called_once()
        self.path.write_text('{"name":', encoding="utf-8")
        QTest.qWait(500)
        self.assertEqual(self.fx.export_document()["name"], "原子替换")
        self.write_fx("再次修改")
        self.wait_for(lambda: loaded.call_count == 2)
        self.assertTrue(self.fx.save_mmrfx(self.path))
        QTest.qWait(550)
        self.assertEqual(loaded.call_count, 2)
        self.fx.auto_watch_cb.setChecked(False)
        self.write_fx("暂不重载")
        QTest.qWait(400)
        self.assertEqual(loaded.call_count, 2)
        self.fx.auto_watch_cb.setChecked(True)
        self.wait_for(lambda: loaded.call_count == 3)
        self.fx._schedule_check()
        self.assertTrue(self.fx._watch_timer.isActive())
        self.fx.close()
        self.assertFalse(self.fx._watch_timer.isActive())
        self.assertFalse(self.fx._watcher.files() or self.fx._watcher.directories())

    def test_transient_lock(self):
        self.assertTrue(self.fx.load_mmrfx_file(self.path))
        load = self.fx.load_mmrfx_file
        attempts = []

        def locked_once(path):
            attempts.append(path)
            if len(attempts) == 1:
                raise PermissionError("sharing violation")
            return load(path)

        with patch.object(self.fx, "load_mmrfx_file", side_effect=locked_once):
            self.write_fx("解锁后刷新")
            self.wait_for(lambda: self.fx.export_document()["name"] == "解锁后刷新")
        self.assertEqual(len(attempts), 2)

    def test_clipboard(self):
        self.assertTrue(self.fx.load_mmrfx_file(self.path))
        self.fx.set_unit_context("B001", "烈焰领主 · 拉格纳", "Attack 1", 350.5)
        text = self.fx.build_ai_context_prompt()
        for value in (self.root, self.folder, self.path, "B001", "烈焰领主", "Attack 1", "350.5",
                      "tag=slam", "烈焰冲击", "duration=", "图层总数", "HDR", "Valid", "安全",
                      "15679", "未连接", "tsubunova", "mmrfx_author", "mmrfx_render_sheet",
                      "mmrfx_verify_runtime", "mmrfx_install_project", "mmrfx_live_push", "mmrfx_capture_dx11"):
            self.assertIn(str(value), text)
        self.assertTrue(text.endswith("【我的修改需求】：..."))
        self.fx.copy_ai_prompt_btn.click()
        self.assertEqual(self.app.clipboard().text(), text)
        self.assertIn("已复制 AI 上下文", self.fx.live_status.text())

    def make_page(self):
        unit = dict(unit_code="B001", name="烈焰领主", category="boss", model_path="", scale=1.,
                    timeline_path="", marker_count=0, attack_mode_count=0)
        cfg = SimpleNamespace(project_dir=str(self.root), war3_dir=str(self.root))
        with patch.object(timeline, "scan_map_units_catalog", return_value=[unit]):
            page = timeline.QtUnitTimelineWorkbenchPage(lambda: cfg, asset_loader=Mock(),
                                                        bridge=Mock(connected=False))
        self.addCleanup(page.deleteLater)
        self.addCleanup(page.shutdown)
        self.assertIsNotNone(page.doc, page.status.text())
        return page

    def test_close_releases_watchers_and_timers(self):
        page = self.make_page()
        self.assertTrue(page.save_code("B001"))
        page.workspace(1)
        page.open_fx(self.path)
        page.show()
        QTest.qWait(50)
        page._queue_timeline()
        page.composer._schedule_check()
        page.composer.play()
        self.assertTrue(page._timeline_timer.isActive())
        self.assertTrue(page.composer._watch_timer.isActive())
        for watcher in (page._timeline_watch, page.composer._watcher):
            self.assertTrue(watcher.files())
            self.assertTrue(watcher.directories())

        def assert_released():
            self.assertEqual([t for t in page.findChildren(QTimer) if t.isActive()], [])
            for watcher in page.findChildren(QFileSystemWatcher):
                self.assertEqual(watcher.files(), [])
                self.assertEqual(watcher.directories(), [])

        self.assertTrue(page.close())
        assert_released()
        page.close()
        page.shutdown()
        QTest.qWait(300)
        assert_released()

    def test_composer_fits_workbench(self):
        page = self.make_page()
        page.resize(1440, 860)
        page.show()
        page.workspace(1)
        fx = page.composer
        scroll = page.findChild(QScrollArea, "fxScroll")
        viewport = scroll.viewport()
        footer = (fx.validation_badge, fx.hdr_safety_badge, fx.safety_clamp_button, fx.memory_badge)
        tools = (fx.load_button, fx.nova_button, fx.import_button, fx.workshop_button,
                 fx.auto_hot_reload, fx.auto_watch_cb, fx.copy_ai_prompt_btn)
        for theme in ("dark", "blue", "sakura", "matcha", "starlight"):
            page.setStyleSheet(build_qss(theme))
            for width, height in ((1440, 860), (1280, 760)):
                with self.subTest(theme=theme, width=width, height=height):
                    page.resize(width, height)
                    QTest.qWait(60)
                    self.assertEqual((page.width(), page.height()), (width, height))
                    for widget in (*footer, *tools, fx.template_combo):
                        self.assertTrue(widget.isVisible())
                        rect = QRect(widget.mapTo(viewport, QPoint()), widget.size())
                        self.assertTrue(viewport.rect().contains(rect),
                                        f"{widget} {rect} outside {viewport.rect()}")
                    for widget in tools:
                        self.assertGreaterEqual(widget.width(), widget.minimumSizeHint().width(), widget.text())
                    self.assertEqual(scroll.verticalScrollBar().maximum(), 0)
                    self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)

    def test_edit_and_seek(self):
        page = self.make_page()
        page.selected = "fx"
        with patch.object(page, "markers", return_value=[dict(id="fx", vfx_path=self.path.name)]):
            page.edit_vfx()
        self.assertEqual(page.fx_path, self.path, page.status.text())
        page.seek(217)
        prompt = page.composer.build_ai_context_prompt()
        for value in ("B001", "烈焰领主", page.sequence, "217"):
            self.assertIn(value, prompt)
        self.write_fx("时间轴外部更新", atomic=True)
        self.wait_for(lambda: page.composer.export_document()["name"] == "时间轴外部更新")
        self.assertEqual(page.fx_path, self.path)

    def test_timeline_clean_and_dirty(self):
        page = self.make_page()
        self.assertTrue(page.save_code("B001"), page.status.text())
        path = page.timeline_path("B001")
        original = page.doc
        QTest.qWait(450)
        self.assertIs(page.doc, original)
        remote = timeline.UnitTimelineDocument.from_file(path)
        remote.add_marker("Attack 1", timeline.TIMELINE_TRACKS[0], 100, norm_p=0.1)
        remote.save(path)
        self.wait_for(lambda: len(page.doc.markers) == 1)
        self.assertFalse(page.dirty_codes())
        page.doc.add_marker("Attack 1", timeline.TIMELINE_TRACKS[0], 300, norm_p=0.3)
        before = page.doc.to_dict()
        remote.add_marker("Attack 1", timeline.TIMELINE_TRACKS[0], 500, norm_p=0.5)
        remote.save(path)
        self.wait_for(lambda: "未保存" in page.status.text())
        self.assertEqual(page.doc.to_dict(), before)
