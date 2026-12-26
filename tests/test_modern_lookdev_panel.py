import json
import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from war3py_studio.qt_ui.modern_lookdev_panel import MOODS, QtModernLookdevPanel


class Bridge:
    def __init__(self):
        self.calls = []

    def send_command(self, command, payload):
        self.calls.append((command, payload))


class ModernLookdevPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.bridge = Bridge()
        self.panel = QtModernLookdevPanel(self.bridge)

    def tearDown(self):
        self.panel.deleteLater()
        self.app.processEvents()

    def test_all_six_moods_dispatch_json_safe_configs(self):
        self.assertEqual(len(MOODS), 6)
        for mood_id in MOODS:
            config = self.panel.apply_mood(mood_id)
            json.dumps(config, ensure_ascii=False, allow_nan=False)
            self.assertEqual(config["mood_id"], mood_id)
        self.assertEqual(self.bridge.calls[-1][0], "render.apply_nextgen_lookdev")

    def test_split_clamps_and_rejects_non_finite_values(self):
        self.assertEqual(self.panel.set_split_compare(-2), 0.0)
        self.assertEqual(self.panel.set_split_compare(2), 1.0)
        with self.assertRaises(ValueError):
            self.panel.set_split_compare(math.nan)
        with self.assertRaises(ValueError):
            self.panel.set_split_compare(math.inf)
        self.assertEqual(self.bridge.calls[-1], ("render.set_split_compare", {"x": 1.0}))

    def test_config_json_round_trip(self):
        original = self.panel.apply_mood("frost_citadel")
        encoded = json.dumps(original, ensure_ascii=False, allow_nan=False)
        restored = self.panel.load_config(json.loads(encoded))
        self.assertEqual(restored, original)
        self.assertEqual(self.bridge.calls[-1][0], "render.apply_nextgen_lookdev")


if __name__ == "__main__":
    unittest.main(verbosity=2)
