import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from war3py_studio.cli import build_parser
from war3py_studio.config import StudioConfig
from war3py_studio.qt_ui.blueprint_page import _event_pos
from war3py_studio.qt_ui.live_console_dialog import QtLiveConsoleDialog
from war3py_studio.qt_ui.main_window import War3PyMainWindow
from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel
from war3py_studio.qt_ui.update_dialog import QtUpdateDialog
from war3py_studio.qt_ui.workbench_page import QtWorkbenchPage


class AuditQtUiRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_cli_m3_commands_parse(self):
        parser = build_parser()
        self.assertEqual(parser.parse_args(["import-gltf", "model.glb"]).command, "import-gltf")
        self.assertEqual(parser.parse_args(["desync-diff", "host.json", "client.json"]).command, "desync-diff")

    def test_profiler_panel_batch_flush_and_dark_text_behavior(self):
        sent = []

        class _Bridge:
            def send_render_params_batch(self, params):
                sent.append(dict(params))
                return True

        panel = QtRenderProfilerPanel(bridge=_Bridge())
        try:
            # Empty flush must not transmit empty batch.
            panel._flush_params()
            self.assertEqual(sent, [])
            panel._changed("bloom_intensity", 75)
            panel._flush_params()
            self.assertEqual(sent, [{"bloom_intensity": 0.75}])
            panel.update_profiler({"fps": 60.0, "frame_ms": 16.6, "draw_calls": 100})
            self.assertNotIn("#222", panel.metrics.styleSheet())
        finally:
            panel.stop_timers()
            panel.deleteLater()
            self.app.processEvents()

    def test_wa_delete_on_close_live_console_reopen_does_not_crash(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = StudioConfig(project_dir=str(td))
            wb = QtWorkbenchPage(get_cfg=lambda: cfg, on_project_changed=lambda: None)
            try:
                wb.open_live_console()
                self.assertIsNotNone(wb._live_console)
                wb._live_console.close()
                self.app.processEvents()
                # Re-opening after WA_DeleteOnClose must not raise RuntimeError.
                wb.open_live_console()
                self.assertIsNotNone(wb._live_console)
                wb._live_console.close()
                self.app.processEvents()
            finally:
                wb.deleteLater()
                self.app.processEvents()

    def test_wa_delete_on_close_update_dialog_reopen_safe(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = StudioConfig(project_dir=str(td))
            dlg = QtUpdateDialog(None, cfg)
            cleared = []
            dlg.destroyed.connect(lambda *_a: cleared.append(True))
            dlg.show()
            dlg.close()
            self.app.processEvents()
            self.assertEqual(cleared, [True])

    def test_main_window_m3_actions_and_workbench_signals(self):
        self.assertTrue(hasattr(QtWorkbenchPage, "_project_changed_sig"))
        self.assertIn("open_desync_diff", War3PyMainWindow.__dict__)
        self.assertIn("import_gltf", War3PyMainWindow.__dict__)

    def test_blueprint_qt6_position_helper(self):
        class Event:
            class Position:
                def toPoint(self):
                    return QPoint(4, 5)

            def position(self):
                return self.Position()

        point = _event_pos(Event())
        self.assertEqual((point.x(), point.y()), (4, 5))


if __name__ == "__main__":
    unittest.main()
