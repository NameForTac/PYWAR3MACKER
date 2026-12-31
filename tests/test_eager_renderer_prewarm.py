import os
import threading
import time
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from war3py_studio.config import StudioConfig
from war3py_studio.qt_ui import main_window, studio_viewport_core as viewport
from war3py_studio.qt_ui.scene_editor_page import QtRenderEnginePage


class RendererPrewarmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        project = TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.cfg = StudioConfig(project_dir=project.name)

    def show_widget(self, widget):
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.close)
        widget.show()
        QTest.qWait(40)
        return widget

    def test_default_world(self):
        log = Mock()
        page = self.show_widget(QtRenderEnginePage(lambda: self.cfg, log))
        self.assertEqual(page.view_modes.checkedId(), 1)
        self.assertTrue(page.world_3d.isVisible())
        self.assertTrue(page.reset_3d.isVisible())
        self.assertTrue(page.canvas.isHidden())
        self.assertIn("离屏", page.world_3d._message.text())
        self.assertFalse(any(c.args[0] == "ERROR" for c in log.call_args_list))

    def test_missing_world(self):
        log = Mock()
        host = viewport.StudioWorld3DPreviewHost(lambda: self.cfg, on_log=log)
        self.addCleanup(host.deleteLater)
        with patch.object(viewport, "_headless", return_value=False):
            self.assertFalse(host.ensure_loaded())
            self.assertIn("war3map.w3e", host._message.text())
            self.cfg.project_dir = ""
            self.assertFalse(host.ensure_loaded())
            self.assertIn("选择项目", host._message.text())
        log.assert_not_called()

    def test_force_prewarm(self):
        workers = []
        with patch.object(main_window, "load_base_templates",
                          side_effect=lambda *_: workers.append(threading.current_thread())) as load:
            win = self.show_widget(main_window.War3PyMainWindow(self.cfg))
            load.assert_not_called()
            self.assertIn("按需", win._lbl_renderer_status.text())
            self.assertEqual(set(win._pages), {"workbench"})
            focus = self.app.focusWidget()
            win._start_eager_renderer_prewarm(force=True)
            deadline = time.monotonic() + 5
            while "预热中" in win._lbl_renderer_status.text() and time.monotonic() < deadline:
                QTest.qWait(10)
            load.assert_called_once_with(self.cfg.tools_path, "unit")
            self.assertTrue(workers[0].daemon)
            self.assertIn("就绪", win._lbl_renderer_status.text(), win._lbl_renderer_status.toolTip())
            self.assertTrue({"terrain", "render_engine"} <= win._pages.keys())
            self.assertIs(win._pages["render_engine"].world_3d._loader, win._shared_asset_loader)
            self.assertEqual(win._active_page, "workbench")
            self.assertIs(win.stack.currentWidget(), win.workbench)
            self.assertIs(self.app.focusWidget(), focus)

    def test_stale_and_closed_callbacks(self):
        win = self.show_widget(main_window.War3PyMainWindow(self.cfg))
        gen = win._prewarm_gen
        win._assets_warmed.emit(gen, object(), "")
        win._on_project_changed()
        self.assertGreater(win._prewarm_gen, gen)
        QTest.qWait(50)
        self.assertIsNone(win._shared_asset_loader)
        with patch.object(win, "_ensure_page") as ensure:
            win._prepare_viewports(win._prewarm_gen, object(), "")
            ensure.assert_called_once_with("terrain")
            win.close()
            self.assertTrue(win._closing)
            win._start_eager_renderer_prewarm(force=True)
            QTest.qWait(60)
            ensure.assert_called_once_with("terrain")

    def test_dx11_timer(self):
        host = viewport.Dx11LivePreviewHost(lambda: None)
        self.assertFalse(host._timer.isActive())
        self.show_widget(host)
        self.assertTrue(host._timer.isActive())
        host.hide()
        self.assertFalse(host._timer.isActive())
        host.show()
        self.assertTrue(host._timer.isActive())
        host.shutdown()
        self.assertFalse(host._timer.isActive())
