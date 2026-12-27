"""Contract tests for the additive renderer_x64 v2.0 biome catalog."""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import unittest


STUDIO_ROOT = Path(__file__).resolve().parents[1]
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))


class V200BiomePresetTests(unittest.TestCase):
    def setUp(self):
        from war3py_studio.core import render_preset_library as presets

        self.presets = presets

    def test_all_five_ids_have_the_requested_labels_and_fields(self):
        expected_labels = {
            0: "破碎群峰雪原",
            1: "索格伦暴雨苔原",
            2: "暗黑大教堂",
            3: "干草原焦土废墟",
            4: "暗黑圣域防线 PY0001",
        }
        expected_fields = set(self.presets.X64_BIOME_CONFIG_FIELDS)

        self.assertEqual(set(self.presets.X64_BIOME_PRESETS), set(expected_labels))
        for biome_id, label in expected_labels.items():
            self.assertEqual(self.presets.X64_BIOME_PRESETS[biome_id]["name"], label)
            exported = self.presets.export_x64_biome_config(biome_id)
            self.assertEqual(set(exported), expected_fields)

    def test_renderer_parameter_ranges_and_finite_values(self):
        for biome_id in range(5):
            config = self.presets.export_x64_biome_config(biome_id)
            self.assertTrue(0.0 <= config["sun_elevation_deg"] <= 90.0)
            self.assertTrue(0.0 <= config["fog_density"] <= 1.0)
            self.assertTrue(0.0 <= config["wetness"] <= 1.0)
            self.assertTrue(1800.0 <= config["brazier_temp_k"] <= 4000.0)
            self.assertTrue(0.1 <= config["agx_exposure"] <= 4.0)
            self.assertTrue(1.2 <= config["bloom_threshold"] <= 4.0)
            self.assertEqual(len(config["ambient_rgb"]), 3)
            for value in config.values():
                if isinstance(value, list):
                    self.assertTrue(all(math.isfinite(float(channel)) for channel in value))
                    self.assertTrue(all(0.0 <= float(channel) <= 1.0 for channel in value))
                else:
                    self.assertTrue(math.isfinite(float(value)))

    def test_json_round_trip_is_lossless_and_exports_are_detached(self):
        for biome_id in range(5):
            exported = self.presets.export_x64_biome_config(biome_id)
            round_tripped = json.loads(json.dumps(exported, allow_nan=False))
            self.assertEqual(round_tripped, exported)

            exported["ambient_rgb"][0] = 1.0
            self.assertNotEqual(
                exported["ambient_rgb"],
                self.presets.X64_BIOME_PRESETS[biome_id]["ambient_rgb"],
            )

    def test_no_neon_green_albedo_palette_leaks_into_x64_configs(self):
        for biome_id in range(5):
            red, green, blue = self.presets.export_x64_biome_config(biome_id)["ambient_rgb"]
            neon_green = green >= 0.8 and red <= 0.2 and blue <= 0.2
            self.assertFalse(neon_green, f"biome {biome_id} has a neon-green ambient/albedo color")
            self.assertLess(max(red, green, blue), 0.8)

    def test_existing_v070_catalog_remains_intact(self):
        expected_names = (
            "scosglen_moss",
            "fractured_peaks",
            "hawezar_swamp",
            "dark_cathedral",
            "blood_moon",
            "vanilla_2002",
        )
        self.assertEqual(self.presets.BIOME_PRESET_NAMES, expected_names)
        for preset_id in expected_names:
            preset = self.presets.BIOME_PRESETS[preset_id]
            self.assertEqual(preset["version"], self.presets.V070_VERSION)
            valid, errors = self.presets.validate_preset(preset)
            self.assertTrue(valid, errors)

    def test_invalid_biome_ids_are_rejected(self):
        with self.assertRaises(TypeError):
            self.presets.export_x64_biome_config(True)
        with self.assertRaises(TypeError):
            self.presets.export_x64_biome_config("0")
        for biome_id in (-1, 5):
            with self.assertRaises(KeyError):
                self.presets.export_x64_biome_config(biome_id)


if __name__ == "__main__":
    unittest.main()
