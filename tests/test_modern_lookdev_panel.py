import json
import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from war3py_studio.core import render_preset_library
from war3py_studio.qt_ui.modern_lookdev_panel import DIABLO4_MOODS, MOODS, QtModernLookdevPanel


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

    def test_diablo4_presets_have_five_tier_bounds_and_hdr_bloom_floor(self):
        self.assertEqual(set(DIABLO4_MOODS), set(render_preset_library.DIABLO4_PRESET_NAMES))
        self.assertEqual(
            {profile["value"] for profile in render_preset_library.HARDWARE_TIERS.values()},
            {-1, 0, 1, 2, 3, 4},
        )
        self.assertEqual(
            {profile["value"] for profile in render_preset_library.HARDWARE_TIERS.values()
             if profile["value"] >= 0},
            set(range(5)),
        )
        tier_values = {
            self.panel.force_hw_tier_combo.itemData(index)
            for index in range(self.panel.force_hw_tier_combo.count())
        }
        self.assertEqual(tier_values, {-1, 0, 1, 2, 3, 4})
        for preset_name in render_preset_library.DIABLO4_PRESET_NAMES:
            preset = render_preset_library.get_preset(preset_name)
            self.assertGreaterEqual(preset["render_params"]["bloom_threshold"], 1.25)
            config = self.panel.apply_mood(preset_name)
            self.assertIn(config["force_hw_tier"], {-1, 0, 1, 2, 3, 4})
            self.assertTrue(config["agx_tonemap"])
            json.dumps(config, ensure_ascii=False, allow_nan=False)

    def test_v060_parameters_round_trip_without_nan_or_inf(self):
        original = self.panel.apply_mood("Diablo4_SanctuaryCrypt")
        original.update({
            "csm_shadow_strength": 100,
            "pbr_strength": 0,
            "aa_mode": 3,
            "grass_density": 100,
            "volumetric_light": 1,
            "water_reflection": 99,
            "agx_tonemap": True,
            "force_hw_tier": 0,
            "split_compare": 0.37,
        })
        encoded = json.dumps(original, ensure_ascii=False, allow_nan=False)
        restored = self.panel.load_config(json.loads(encoded))
        json.dumps(restored, ensure_ascii=False, allow_nan=False)
        for field in (
            "csm_shadow_strength", "pbr_strength", "aa_mode", "grass_density",
            "volumetric_light", "water_reflection", "force_hw_tier", "split_compare",
        ):
            self.assertEqual(restored[field], original[field])
            self.assertTrue(math.isfinite(float(restored[field])))
        self.assertTrue(restored["agx_tonemap"])
        with self.assertRaises(ValueError):
            self.panel.load_config({"mood_id": "Diablo4_SanctuaryCrypt", "force_hw_tier": 5})
        with self.assertRaises(TypeError):
            self.panel.load_config({"mood_id": "Diablo4_SanctuaryCrypt", "force_hw_tier": True})
        with self.assertRaises(ValueError):
            self.panel.load_config({"mood_id": "Diablo4_SanctuaryCrypt", "aa_mode": 4})
        with self.assertRaises(ValueError):
            self.panel.load_config({"mood_id": "Diablo4_SanctuaryCrypt", "pbr_strength": math.inf})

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
