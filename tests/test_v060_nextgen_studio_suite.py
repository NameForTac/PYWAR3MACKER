"""Studio v0.6.0 next-generation regression coverage.

The suite intentionally exercises public module contracts under Qt's offscreen
platform so it can run in CI without a display server.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import sys
import unittest
from pathlib import Path
from typing import Any


os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication

from war3py_studio.core.render_preset_library import (
    BLOOM_THRESHOLD_MIN,
    DIABLO4_PRESET_NAMES,
    HARDWARE_TIERS,
    NEXTGEN_PRESETS,
    PARAM_RANGES,
    V060_CONFIG_FIELDS,
    V060_VERSION,
    VRAM_BUDGETS_MIB,
    get_preset,
    list_all_presets,
    list_nextgen_presets,
    validate_preset,
)
from war3py_studio.qt_ui.modern_lookdev_panel import QtModernLookdevPanel
from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel
from war3py_studio.qt_ui.render_telemetry_charts import QtRenderTelemetryCharts


STUDIO_ROOT = Path(__file__).resolve().parents[1]
MODERN_FX_CLIENT_PATH = (
    STUDIO_ROOT / "tools" / "templates" / "project_base" / "utils" / "modern_fx_client.py"
)
F10_MENU_PATH = (
    STUDIO_ROOT / "tools" / "templates" / "project_base" / "ui_layouts" / "10_sys_f10_menu.ui.json"
)


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _Bridge:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def send_command(self, command: str, payload: dict[str, Any]) -> None:
        self.calls.append((command, payload))


class V060NextGenStudioSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _process_events(self) -> None:
        self.app.processEvents()

    def test_render_preset_library_nextgen_catalog_and_finite_bounds(self) -> None:
        expected_names = tuple(NEXTGEN_PRESETS)
        self.assertEqual(len(expected_names), 3)
        self.assertEqual(list_nextgen_presets(), expected_names)
        self.assertEqual(list_all_presets()[-3:], expected_names)

        for name in expected_names:
            preset = get_preset(name)
            self.assertEqual(preset["version"], V060_VERSION)
            self.assertEqual(set(preset["v060_config"]), set(V060_CONFIG_FIELDS))
            valid, errors = validate_preset(preset)
            self.assertTrue(valid, f"{name}: {errors}")

            for key, value in preset["v060_config"].items():
                if key == "agx_tonemap":
                    self.assertIsInstance(value, bool)
                else:
                    self.assertTrue(math.isfinite(float(value)), f"{name}.{key}")
                    low, high = (0, 3) if key == "aa_mode" else (0, 100)
                    self.assertGreaterEqual(value, low, f"{name}.{key}")
                    self.assertLessEqual(value, high, f"{name}.{key}")

            # The lookup must be defensive, so mutating it cannot corrupt the catalog.
            preset["v060_config"]["csm_shadow_strength"] = -1
            self.assertGreaterEqual(
                NEXTGEN_PRESETS[name]["v060_config"]["csm_shadow_strength"], 0
            )
            invalid = get_preset(name)
            invalid["v060_config"]["water_reflection"] = math.nan
            valid, errors = validate_preset(invalid)
            self.assertFalse(valid)
            self.assertTrue(any("water_reflection" in error for error in errors))

    def test_diablo4_old_masters_presets_keep_restrained_bloom_and_safe_numbers(self) -> None:
        """Old Masters references must remain physically bounded as tuning evolves."""
        self.assertTrue(DIABLO4_PRESET_NAMES)
        for name in DIABLO4_PRESET_NAMES:
            preset = get_preset(name)
            valid, errors = validate_preset(preset)
            self.assertTrue(valid, f"{name}: {errors}")
            params = preset["render_params"]
            threshold = float(params["bloom_threshold"])
            self.assertTrue(math.isfinite(threshold))
            self.assertGreaterEqual(threshold, BLOOM_THRESHOLD_MIN)
            for field, (low, high) in PARAM_RANGES.items():
                value = float(params[field])
                self.assertTrue(math.isfinite(value), f"{name}.{field}")
                self.assertGreaterEqual(value, low, f"{name}.{field}")
                self.assertLessEqual(value, high, f"{name}.{field}")
            for section_name in ("v050_config", "v060_config", "day_night"):
                section = preset[section_name]
                for key, value in section.items():
                    if isinstance(value, bool) or isinstance(value, str):
                        continue
                    numeric = float(value)
                    self.assertTrue(math.isfinite(numeric), f"{name}.{section_name}.{key}")

    def test_v060_hardware_budgets_and_opengl_tier0_safe_fallback_contract(self) -> None:
        expected_ceiling = {0: 0, 1: 8, 2: 24, 3: 48, 4: 80}
        by_value = {int(profile["value"]): profile for profile in HARDWARE_TIERS.values()
                    if "vram_budget_mib" in profile}
        self.assertEqual(set(by_value), set(expected_ceiling))
        for tier, ceiling in expected_ceiling.items():
            budget = int(by_value[tier]["vram_budget_mib"])
            if tier == 0:
                self.assertEqual(budget, 0)
            else:
                self.assertLessEqual(budget, ceiling)
            self.assertEqual(VRAM_BUDGETS_MIB[next(name for name, p in HARDWARE_TIERS.items()
                                                  if int(p["value"]) == tier)], budget)

        tier0 = by_value[0]
        self.assertEqual(tier0["value"], 0)
        self.assertEqual(tier0["vram_budget_mib"], 0)
        self.assertIn("safe fallback", tier0["description"].lower())
        fx = _load_module(MODERN_FX_CLIENT_PATH, "_v060_tier0_fallback_client")
        client = fx.ModernFxClient(offline=True)
        self.assertEqual(client.get_takeover_mode(), 0)
        self.assertEqual(client.get_stats()["fallback_mode"], 0)
        self.assertTrue(all(math.isfinite(float(v)) for v in client.get_pipeline_stats().values()
                            if isinstance(v, (int, float))))

    def test_modern_lookdev_offscreen_controls_round_trip_and_clamp(self) -> None:
        bridge = _Bridge()
        panel = QtModernLookdevPanel(bridge)
        self.addCleanup(panel.deleteLater)

        control_values = {
            "csm_shadow_strength": 37,
            "pbr_strength": 63,
            "aa_mode": 2,
            "grass_density": 41,
            "volumetric_light": 79,
            "water_reflection": 55,
            "agx_tonemap": True,
        }
        panel.load_config({"mood_id": "frost_citadel", **control_values})
        exported = panel.export_config()
        for key, value in control_values.items():
            self.assertEqual(exported[key], value)
        json.dumps(exported, ensure_ascii=False, allow_nan=False)

        # _apply_config is the widget-facing normalization boundary. It clamps
        # numeric controls before they reach the Qt widgets.
        panel._apply_config(
            {
                "csm_shadow_strength": -10,
                "pbr_strength": 101,
                "aa_mode": 99,
                "grass_density": -4,
                "volumetric_light": 1000,
                "water_reflection": -1,
                "agx_tonemap": 1,
            },
            dispatch=False,
        )
        clamped = panel.export_config()
        self.assertEqual(clamped["csm_shadow_strength"], 0)
        self.assertEqual(clamped["pbr_strength"], 100)
        self.assertEqual(clamped["aa_mode"], 3)
        self.assertEqual(clamped["grass_density"], 0)
        self.assertEqual(clamped["volumetric_light"], 100)
        self.assertEqual(clamped["water_reflection"], 0)
        self.assertTrue(clamped["agx_tonemap"])
        self.assertTrue(bridge.calls)

        restored = panel.load_config({"mood_id": "frost_citadel", **control_values})
        self.assertEqual(
            {key: restored[key] for key in control_values},
            control_values,
        )
        with self.assertRaises(ValueError):
            panel.load_config({"csm_shadow_strength": math.nan})
        with self.assertRaises(ValueError):
            panel.load_config({"aa_mode": 4})

    def test_profiler_and_telemetry_ingest_v060_budget_and_aa_modes(self) -> None:
        chart = QtRenderTelemetryCharts()
        panel = QtRenderProfilerPanel()
        self.addCleanup(chart.deleteLater)
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.stop_timers)

        for mode in ("Off", "FXAA", "SMAA 1x", "SMAA+TAA"):
            sample = {
                "frame_ms": 3.25,
                "fps": 165.0,
                "csm_active": True,
                "csm_casters": 128,
                "csm_casters_drawn": 128,
                "csm_shadow_res": 2048,
                "pbr_stage1_ready": True,
                "pbr_cache_hits": 64,
                "pbr_synthesized_total": 4,
                "pbr_gpu_kb": 512.0,
                "aa_mode": mode,
                "taa_history_valid": True,
                "grass_instances": 12000,
                "grass_draw_calls": 48,
                "budget_target_ms": 3.5,
                "budget_resolution": "1600x900",
            }
            chart.push_sample(sample)
            summary = chart.latest_summary()
            self.assertEqual(summary["aa_mode"], mode)
            self.assertEqual(summary["csm_casters_drawn"], 128)
            self.assertEqual(summary["pbr_cache_hits"], 64)
            self.assertTrue(summary["taa_history_valid"])
            self.assertEqual(summary["grass_instances"], 12000)
            self.assertEqual(summary["budget_target_ms"], 3.5)
            self.assertTrue(summary["budget_within_target"])
            self.assertTrue(all(math.isfinite(float(v)) for v in summary.values() if isinstance(v, (int, float))))

            panel.update_profiler(sample)
            self.assertEqual(panel.history[-1]["aa_mode"], mode)
            self.assertTrue(panel.history[-1]["budget_within_target"])
            self.assertIn(mode, panel.metrics.text())

        self.assertEqual(chart.sample_count(), 4)
        self.assertEqual(len(panel.history), 4)
        self._process_events()

    def test_modern_fx_client_all_v060_params_clamp_and_reject_non_finite(self) -> None:
        fx = _load_module(MODERN_FX_CLIENT_PATH, "_v060_modern_fx_client")
        client = fx.MockModernFxClient()
        v060_params = (
            "csm_shadow_strength",
            "pbr_strength",
            "aa_mode",
            "aa_strength",
            "shadow_quality",
            "grass_density",
            "volumetric_light",
            "water_reflection",
            "agx_tonemap",
        )
        self.assertEqual(set(v060_params), set(fx.PARAM_RANGES) & set(v060_params))
        for key in v060_params:
            low, high = fx.PARAM_RANGES[key]
            self.assertEqual(client.set_render_param(key, low - 10), low)
            self.assertEqual(client.get_render_param(key), low)
            self.assertEqual(client.set_render_param(key, high + 10), high)
            self.assertEqual(client.get_render_param(key), high)
            for bad in (math.nan, math.inf, -math.inf):
                with self.assertRaises(ValueError, msg=f"{key} accepted {bad}"):
                    client.set_render_param(key, bad)
            with self.assertRaises(ValueError):
                client.set_render_param(key, True)

    def test_f10_template_is_valid_utf8_json_without_bom_or_question_placeholders(self) -> None:
        raw = F10_MENU_PATH.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        text = raw.decode("utf-8")
        self.assertNotIn("????", text)
        document = json.loads(text)
        self.assertIsInstance(document, dict)
        self.assertEqual(document.get("id"), "10_sys_f10_menu")


if __name__ == "__main__":
    unittest.main(verbosity=2)
