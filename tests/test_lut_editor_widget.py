import base64
import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from war3py_studio.qt_ui.lut_editor_widget import QtLutEditorWidget


class _Bridge:
    def __init__(self):
        self.calls = []

    def send_command(self, command, params):
        self.calls.append((command, params))


class LutEditorWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.bridge = _Bridge()
        self.widget = QtLutEditorWidget(self.bridge)

    def tearDown(self):
        self.widget.deleteLater()
        self.app.processEvents()

    def test_init_and_exact_size(self):
        self.assertEqual(len(self.widget.current_lut_bytes()), 16384)
        self.assertEqual(self.widget.preset_combo.currentText(), "Identity")
        self.assertTrue(self.widget.fow_guard_check.isChecked())

    def test_preset_switching_and_slider_edit(self):
        identity = self.widget.current_lut_bytes()
        ember = self.widget.apply_preset("EmberDusk")
        self.assertEqual(len(ember), 16384)
        self.assertNotEqual(identity, ember)
        before = self.widget.current_lut_bytes()
        self.widget.sliders["temperature"].setValue(100)
        self.assertNotEqual(before, self.widget.current_lut_bytes())

    def test_cube_load_export_round_trip(self):
        text = "LUT_3D_SIZE 2\n" + "\n".join("{} {} {}".format(v, v, v) for v in (0, 0, 0, 1, 1, 1, 1, 0))
        self.assertTrue(self.widget.load_cube_text(text))
        self.assertEqual(len(self.widget.current_lut_bytes()), 16384)
        exported = self.widget.export_current_cube_text()
        self.assertIn("LUT_3D_SIZE 16", exported)
        other = QtLutEditorWidget()
        self.assertTrue(other.load_cube_text(exported))
        self.assertEqual(other.current_lut_bytes(), self.widget.current_lut_bytes())
        other.deleteLater()

    def test_bridge_push(self):
        pushed = self.widget.push_to_bridge()
        self.assertEqual(self.bridge.calls[0][0], "render.set_custom_lut_rgba")
        self.assertEqual(len(base64.b64decode(self.bridge.calls[0][1]["rgba_b64"])), 16384)
        self.assertEqual(pushed["rgba_b64"], self.bridge.calls[0][1]["rgba_b64"])

    def test_corrupt_and_non_finite_safety(self):
        original = self.widget.current_lut_bytes()
        self.assertFalse(self.widget.load_cube_text("LUT_3D_SIZE nope\nNaN NaN NaN"))
        self.assertEqual(self.widget.current_lut_bytes(), original)
        self.widget._values["exposure"] = math.nan
        self.widget._values["contrast"] = math.inf
        self.assertEqual(len(self.widget.current_lut_bytes()), 16384)


if __name__ == "__main__":
    unittest.main()
