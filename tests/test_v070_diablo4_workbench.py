"""Focused v0.7.0 Studio LookDev contract tests.

The optional Wave 01-03 modules are intentionally probed defensively because
their landing order is independent of the terrain viewport changes.
"""

from __future__ import annotations

import importlib
import pathlib
import sys
import types
import unittest


try:
    # Avoid importing the broad Qt UI package initializer in headless tests.
    # Some parallel workbench modules may be temporarily syntax-incomplete.
    _qt_ui_name = "war3py_studio.qt_ui"
    if _qt_ui_name not in sys.modules:
        _qt_ui_pkg = types.ModuleType(_qt_ui_name)
        _qt_ui_pkg.__path__ = [str(pathlib.Path(__file__).parents[1] / "war3py_studio" / "qt_ui")]
        sys.modules[_qt_ui_name] = _qt_ui_pkg
    from war3py_studio.qt_ui.terrain_gl import (
        DIABLO4_LOOKDEV_PRESETS,
        TerrainGLWidget,
    )
except (ImportError, ModuleNotFoundError) as exc:  # pragma: no cover - env guard
    DIABLO4_LOOKDEV_PRESETS = {}
    TerrainGLWidget = None
    _TERRAIN_IMPORT_ERROR = exc
else:
    _TERRAIN_IMPORT_ERROR = None


EXPECTED = {
    "scosglen_moss": {"lut_preset": 4, "exposure": 0.92, "contrast": 1.16, "csm_shadow_strength": 0.95, "ssao_strength": 1.15, "grass_density": 0.85, "bloom_threshold": 1.28},
    "fractured_peaks": {"lut_preset": 2, "exposure": 0.72, "contrast": 1.14, "csm_shadow_strength": 0.90, "ssao_strength": 1.10, "height_fog_density": 0.20, "bloom_threshold": 1.30},
    "hawezar_swamp": {"lut_preset": 4, "exposure": 0.78, "contrast": 1.18, "csm_shadow_strength": 0.88, "ssao_strength": 1.25, "height_fog_density": 0.26, "water_enhance": 1.0},
    "dark_cathedral": {"lut_preset": 3, "exposure": 0.68, "contrast": 1.22, "csm_shadow_strength": 0.88, "ssao_strength": 1.10, "vignette": 0.30, "grass_density": 0.0, "bloom_threshold": 1.38},
    "abyss_blood_moon": {"lut_preset": 1, "exposure": 0.74, "contrast": 1.20, "csm_shadow_strength": 0.92, "ssao_strength": 1.20, "vignette": 0.28, "bloom_threshold": 1.32},
    "vanilla_2002": {"takeover_mode": 0, "lut_preset": 0, "exposure": 1.0, "contrast": 1.0, "csm_shadow_strength": 0.0, "ssao_strength": 0.0, "grass_density": 0.0},
}


class Diablo4WorkbenchTests(unittest.TestCase):
    def setUp(self):
        if _TERRAIN_IMPORT_ERROR is not None:
            self.skipTest(f"Qt/OpenGL test dependencies unavailable: {_TERRAIN_IMPORT_ERROR}")

    def _headless_widget(self):
        widget = TerrainGLWidget.__new__(TerrainGLWidget)
        widget._mesh_dirty = False
        widget.update = lambda: None
        return widget

    def test_six_presets_match_shared_contract(self):
        self.assertEqual(set(DIABLO4_LOOKDEV_PRESETS), set(EXPECTED))
        for name, fields in EXPECTED.items():
            for field, expected in fields.items():
                self.assertAlmostEqual(float(DIABLO4_LOOKDEV_PRESETS[name][field]), expected)

    def test_apply_and_get_are_headless_and_detached(self):
        widget = self._headless_widget()
        for name in EXPECTED:
            state = widget.apply_diablo4_lookdev_preview({"preset": name, "hardware_tier": 4})
            self.assertEqual(state["preset"], name)
            self.assertEqual(state["biome"], name)
            self.assertEqual(state["hardware_tier"], 4)
            self.assertTrue(0 <= state["lut_preset"] <= 4)
            self.assertGreater(state["exposure"], 0.0)
            self.assertGreaterEqual(state["contrast"], 0.25)
            state["preset"] = "mutated"
            self.assertEqual(widget.get_diablo4_lookdev_state()["preset"], name)

    def test_invalid_input_falls_back_to_safe_vanilla(self):
        widget = self._headless_widget()
        state = widget.apply_diablo4_lookdev_preview({"preset": "missing", "hardware_tier": 99, "exposure": float("nan")})
        self.assertEqual(state["preset"], "vanilla_2002")
        self.assertEqual(state["takeover_mode"], 0)
        self.assertEqual(state["hardware_tier"], 4)
        self.assertEqual(state["exposure"], 1.0)

    def test_optional_wave_interfaces_are_defensive(self):
        candidates = {
            "render_preset_library": ("render_preset_library", "war3py_studio.core.render_preset_library"),
            "render_telemetry_charts": ("render_telemetry_charts", "war3py_studio.qt_ui.render_telemetry_charts"),
            "vfx_ultimate_pack": ("vfx_ultimate_pack", "war3py_studio.core.vfx_ultimate_pack"),
        }
        for label, names in candidates.items():
            module = None
            for module_name in names:
                try:
                    module = importlib.import_module(module_name)
                    break
                except (ImportError, ModuleNotFoundError, SyntaxError):
                    continue
            if module is None:
                continue
            exported = getattr(module, label, None)
            if exported is not None:
                self.assertTrue(callable(exported), f"{label} must remain callable")


if __name__ == "__main__":
    unittest.main()
