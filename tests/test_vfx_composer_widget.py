import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from war3py_studio.qt_ui.vfx_composer_widget import QtVfxComposerWidget, VfxCurveCanvas


class VfxComposerWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_widget_creation_and_default_validation(self):
        widget = QtVfxComposerWidget()
        self.assertTrue(widget.validate_current()["valid"])
        self.assertEqual(widget.export_document()["schema_version"], 2)
        self.assertIsInstance(widget.findChild(VfxCurveCanvas), VfxCurveCanvas)
        widget.deleteLater()

    def test_curve_manipulation_is_clamped_to_four_points(self):
        widget = QtVfxComposerWidget()
        widget.set_size_curve([[-2, 4], [0.3, 0.4], [float("nan"), 0.2], [2, -1], [0.8, 0.3]])
        points = widget.export_document()["size_curve"]
        self.assertEqual(len(points), 4)
        self.assertTrue(all(0.0 <= value <= 1.0 for point in points for value in point))
        widget.set_color_stops(["#FF0000", "bad", [0, 1, 0, 0.5]])
        self.assertEqual(len(widget.export_document()["color_stops"]), 4)
        widget.deleteLater()

    def test_track_add_and_remove(self):
        widget = QtVfxComposerWidget()
        before = len(widget.export_document()["layers"])
        added = widget.add_track("Rings")
        self.assertEqual(len(widget.export_document()["layers"]), before + 1)
        self.assertEqual(widget.export_document()["layers"][added]["type"], "ring")
        self.assertTrue(widget.remove_track("Rings", added))
        self.assertEqual(len(widget.export_document()["layers"]), before)
        widget.deleteLater()

    def test_mmrfx_json_round_trip_and_memory_budget(self):
        widget = QtVfxComposerWidget()
        document = widget.export_document()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "roundtrip.mmrfx"
            self.assertTrue(widget.save_mmrfx(path))
            loaded = json.loads(path.read_text(encoding="utf-8"))
            other = QtVfxComposerWidget()
            self.assertTrue(other.load_document(loaded))
            result = other.validate_current()
            self.assertTrue(result["valid"])
            self.assertLessEqual(result["memory_bytes"], result["memory_budget_bytes"])
            other.deleteLater()
        self.assertEqual(document["name"], widget.export_document()["name"])
        widget.deleteLater()

    def test_mock_bridge_spawn(self):
        bridge = Mock()
        widget = QtVfxComposerWidget(bridge=bridge)
        spawned = []
        widget.vfx_spawned.connect(spawned.append)
        payload = widget.spawn_in_live_war3(1, 2, 3)
        bridge.send_command.assert_called_once_with("vfx.spawn_mmrfx_doc", payload)
        self.assertEqual(payload["x"], 1.0)
        self.assertEqual(payload["z"], 3.0)
        self.assertEqual(spawned[0], payload)
        widget.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)
