import json
import math
import unittest
from unittest.mock import patch
from pathlib import Path

from war3py_studio.core.render_preset_library import (
    PARAM_RANGES,
    PRESET_LIBRARY,
    build_render_diagnostics_report,
    load_user_preset,
    merge_preset_diff,
    save_user_preset,
    validate_preset,
)


class RenderPresetLibraryTests(unittest.TestCase):
    def test_all_eight_curated_presets_are_complete_and_valid(self) -> None:
        self.assertEqual(len(PRESET_LIBRARY), 8)
        for name, preset in PRESET_LIBRARY.items():
            self.assertEqual(name, preset["name"])
            valid, errors = validate_preset(preset)
            self.assertTrue(valid, f"{name}: {errors}")
            self.assertEqual(set(preset["render_params"]), set(PARAM_RANGES))
            self.assertEqual(preset["v050_config"]["struct_size"], 68)
            for key, (low, high) in PARAM_RANGES.items():
                value = preset["render_params"][key]
                self.assertTrue(math.isfinite(value))
                self.assertGreaterEqual(value, low)
                self.assertLessEqual(value, high)

    def test_validation_rejects_nan_inf_and_out_of_range_values(self) -> None:
        for field, bad in (("exposure", float("nan")), ("bloom_intensity", float("inf")), ("contrast", -1.0)):
            preset = json.loads(json.dumps(PRESET_LIBRARY["ClassicHD"]))
            preset["render_params"][field] = bad
            valid, errors = validate_preset(preset)
            self.assertFalse(valid)
            self.assertTrue(any(field in error for error in errors))

        preset = json.loads(json.dumps(PRESET_LIBRARY["ClassicHD"]))
        preset["v050_config"]["ssao_strength"] = float("inf")
        valid, errors = validate_preset(preset)
        self.assertFalse(valid)
        self.assertTrue(any("ssao_strength" in error for error in errors))

    def test_validation_rejects_missing_and_unknown_parameter_keys(self) -> None:
        preset = json.loads(json.dumps(PRESET_LIBRARY["ClassicHD"]))
        del preset["render_params"]["temperature"]
        preset["render_params"]["unknown"] = 0.0
        valid, errors = validate_preset(preset)
        self.assertFalse(valid)
        self.assertTrue(any("temperature" in error for error in errors))
        self.assertTrue(any("unknown" in error for error in errors))

    def test_custom_save_load_round_trip_and_schema_version(self) -> None:
        preset = json.loads(json.dumps(PRESET_LIBRARY["EmeraldForest"]))
        preset["name"] = "UserForest"
        captured = {}
        with patch.object(Path, "mkdir"), patch.object(Path, "write_text", side_effect=lambda payload, encoding=None: captured.update(payload=payload)), patch.object(Path, "replace"), patch.object(Path, "exists", return_value=False):
            path = save_user_preset(preset, Path("virtual-presets"))
            self.assertEqual(path.name, "UserForest.json")
            with patch.object(Path, "read_text", return_value=captured["payload"]):
                loaded = load_user_preset("UserForest", Path("virtual-presets"))
            self.assertEqual(loaded, preset)
            self.assertEqual(loaded["schema_version"], 1)

    def test_path_traversal_is_rejected(self) -> None:
        preset = json.loads(json.dumps(PRESET_LIBRARY["ClassicHD"]))
        directory = Path("virtual-presets")
        with self.assertRaises(ValueError):
            save_user_preset(preset, directory, "../escape")
        with self.assertRaises(ValueError):
            load_user_preset("../escape", directory)

    def test_merge_preset_diff_is_deep_and_non_mutating(self) -> None:
        base = PRESET_LIBRARY["ClassicHD"]
        diff = {"render_params": {"exposure": 1.25, "temperature": -0.2}, "description": "custom"}
        merged = merge_preset_diff(base, diff)
        self.assertEqual(merged["render_params"]["exposure"], 1.25)
        self.assertEqual(merged["render_params"]["temperature"], -0.2)
        self.assertEqual(base["render_params"]["exposure"], 1.05)
        self.assertEqual(merged["name"], base["name"])
        with self.assertRaises(ValueError):
            merge_preset_diff(base, {"render_params": {"not_a_param": 1.0}})

    def test_diagnostics_detect_expected_warnings(self) -> None:
        preset = json.loads(json.dumps(PRESET_LIBRARY["ArcaneNight"]))
        preset["render_params"].update({"exposure": 3.5, "bloom_intensity": 2.5, "bloom_threshold": 0.4})
        report = build_render_diagnostics_report(
            {"backbuffer_msaa": 4, "selected_depth_format": "INTZ"},
            {"gpu_pass_us_p95": 9500},
            {"va_guard_pressure": "L3", "white_clip_ratio": 0.08},
            preset,
        )
        self.assertLess(report["health_score"], 100)
        warnings = "\n".join(report["warnings"])
        self.assertIn("MSAA", warnings)
        self.assertIn("INTZ", warnings)
        self.assertIn("VA-Guard", warnings)
        self.assertIn("GPU pass", warnings)
        self.assertIn("Clipped white", warnings)
        self.assertIn("健康评分", report["summary_markdown"])

    def test_diagnostics_healthy_report(self) -> None:
        report = build_render_diagnostics_report({}, {}, {}, PRESET_LIBRARY["VanillaPassthrough"])
        self.assertEqual(report["health_score"], 100)
        self.assertEqual(report["warnings"], [])
        self.assertIn("未发现", report["summary_markdown"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
