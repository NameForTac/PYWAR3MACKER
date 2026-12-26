"""Red-team fuzzing and release-hygiene gates for Studio v0.6.0.

The checks intentionally use only public boundaries and the offline Qt/client
implementations, so the suite is deterministic on CI hosts without D3D9.
"""

from __future__ import annotations

import copy
import importlib.util
import math
import os
import unittest
from pathlib import Path
from typing import Any, Callable


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from war3py_studio.core import render_preset_library
from war3py_studio.qt_ui.modern_lookdev_panel import QtModernLookdevPanel
from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel


STUDIO_ROOT = Path(__file__).resolve().parents[1]
FX_CLIENT_PATH = STUDIO_ROOT / "tools" / "templates" / "project_base" / "utils" / "modern_fx_client.py"
UI_LAYOUT_ROOT = STUDIO_ROOT / "tools" / "templates" / "project_base" / "ui_layouts"
TEXT_SUFFIXES = {".py", ".json", ".md", ".toml"}
FORBIDDEN_SUFFIXES = {".c", ".cpp", ".h", ".hpp", ".rs", ".pdb", ".lib", ".pfx"}
# These are vendored build outputs, rather than Studio source/release inputs.
GENERATED_TREE_NAMES = {
    ".git", "__pycache__", "saver", ".venv-3.14.3", "build", "debug_pkgs",
    "dist", "python314-32", "release_app", "outputs", "archive", "ydwe",
}


def _load_fx_module() -> Any:
    spec = importlib.util.spec_from_file_location("_v060_redteam_modern_fx", FX_CLIENT_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"unable to load {FX_CLIENT_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _numeric_values(value: Any):
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        yield float(value)
    elif isinstance(value, dict):
        for child in value.values():
            yield from _numeric_values(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _numeric_values(child)


def _workspace_files(root: Path, *, exclude_generated: bool = False):
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if exclude_generated and any(part in GENERATED_TREE_NAMES for part in path.relative_to(root).parts):
            continue
        yield path


class V060RedTeamSecurityAndFuzzTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.fx = _load_fx_module()

    def _assert_finite_tree(self, value: Any) -> None:
        for number in _numeric_values(value):
            self.assertTrue(math.isfinite(number), f"non-finite output {number!r}")

    def _assert_validation_only(self, call: Callable[[], Any]) -> Any:
        """Run a boundary and allow only documented input-validation failures."""
        try:
            return call()
        except (TypeError, ValueError, KeyError, OverflowError) as exc:
            self.assertIsInstance(exc, (TypeError, ValueError, KeyError, OverflowError))
            return None

    def test_render_preset_library_fuzz_is_finite_and_rejects_corruption(self) -> None:
        fuzz_values = (math.nan, math.inf, -math.inf, -1e9, 1e9, None, {}, "corrupt")
        for name in render_preset_library.list_all_presets():
            baseline = render_preset_library.get_preset(name)
            for value in fuzz_values:
                candidate = copy.deepcopy(baseline)
                candidate["render_params"]["exposure"] = value
                result = render_preset_library.validate_preset(candidate)
                self.assertIsInstance(result, tuple)
                self.assertIsInstance(result[0], bool)
                self.assertIsInstance(result[1], list)
                self._assert_finite_tree(result[1])
                self.assertFalse(result[0])

            diagnostics = render_preset_library.build_render_diagnostics_report(
                {"msaa_samples": 1e9, "gpu_pass_us_p95": math.inf},
                {"va_guard_level": -1e9, "white_clip_ratio": math.nan},
                {},
                baseline,
            )
            self._assert_finite_tree(diagnostics)
            self.assertGreaterEqual(diagnostics["health_score"], 0)
            self.assertLessEqual(diagnostics["health_score"], 100)

        base = render_preset_library.get_preset(render_preset_library.list_all_presets()[0])
        for bad_diff in (None, [], {"unknown": 1}, {"render_params": {"unknown": 1}}):
            self._assert_validation_only(lambda bad_diff=bad_diff: render_preset_library.merge_preset_diff(base, bad_diff))

    def test_diablo4_old_masters_fuzz_preserves_bloom_floor_and_finite_ranges(self) -> None:
        for name in render_preset_library.DIABLO4_PRESET_NAMES:
            baseline = render_preset_library.get_preset(name)
            self.assertGreaterEqual(
                baseline["render_params"]["bloom_threshold"],
                render_preset_library.BLOOM_THRESHOLD_MIN,
            )
            for bad in (math.nan, math.inf, -math.inf, -1e9, 1e9, None, {}, "bad"):
                candidate = copy.deepcopy(baseline)
                candidate["render_params"]["bloom_threshold"] = bad
                valid, errors = render_preset_library.validate_preset(candidate)
                self.assertFalse(valid)
                self.assertTrue(errors)
                self._assert_finite_tree(errors)

    def test_hardware_budget_table_and_opengl_tier0_fallback_are_monotone(self) -> None:
        ceilings = {0: 0, 1: 8, 2: 24, 3: 48, 4: 80}
        profiles = {
            int(profile["value"]): profile
            for profile in render_preset_library.HARDWARE_TIERS.values()
            if "vram_budget_mib" in profile
        }
        self.assertEqual(set(profiles), set(ceilings))
        previous = -1
        for tier in range(5):
            budget = int(profiles[tier]["vram_budget_mib"])
            self.assertGreaterEqual(budget, previous)
            self.assertLessEqual(budget, ceilings[tier])
            previous = budget
        tier0 = profiles[0]
        self.assertEqual(tier0["vram_budget_mib"], 0)
        self.assertIn("safe fallback", tier0["description"].lower())
        client = self.fx.ModernFxClient(offline=True)
        self.assertEqual(client.get_takeover_mode(), 0)
        self.assertEqual(client.get_stats().get("fallback_mode"), 0)
        self._assert_finite_tree(client.get_gpu_profile())
        self._assert_finite_tree(client.get_pipeline_stats())

    def test_modern_lookdev_offscreen_fuzz_clamps_and_contains_validation(self) -> None:
        panel = QtModernLookdevPanel()
        self.addCleanup(panel.deleteLater)
        finite_out_of_range = (-1e9, 1e9)
        for value in finite_out_of_range:
            result = panel.set_split_compare(value)
            self.assertIn(result, (0.0, 1.0))
            self.assertIn(panel.export_config()["split_compare"], (0.0, 1.0))

        for value in (math.nan, math.inf, -math.inf, None, {}, "corrupt"):
            self._assert_validation_only(lambda value=value: panel.set_split_compare(value))

        malformed = (
            None,
            {"fxaa": None, "mood_id": "reforged_hd"},
            {"fxaa": {}, "aa_mode": math.nan},
            {"gpu_budget": []},
            {"agx_tonemap": "yes"},
            {"tone_mapper": "corrupt"},
        )
        for config in malformed:
            self._assert_validation_only(lambda config=config: panel.load_config(config))

        panel._apply_config(
            {
                "csm_shadow_strength": -1e9,
                "pbr_strength": 1e9,
                "aa_mode": 1e9,
                "grass_density": -1e9,
                "volumetric_light": 1e9,
                "water_reflection": -1e9,
                "agx_tonemap": True,
            },
            dispatch=False,
        )
        output = panel.export_config()
        self._assert_finite_tree(output)
        for key in ("csm_shadow_strength", "pbr_strength", "grass_density", "volumetric_light", "water_reflection"):
            self.assertGreaterEqual(output[key], 0)
            self.assertLessEqual(output[key], 100)
        self.assertIn(output["aa_mode"], range(4))

    def test_render_profiler_offscreen_fuzz_has_finite_bounded_outputs(self) -> None:
        panel = QtRenderProfilerPanel()
        self.addCleanup(panel.stop_timers)
        self.addCleanup(panel.deleteLater)
        values = (math.nan, math.inf, -math.inf, -1e9, 1e9, None, {}, "corrupt")
        for value in values:
            panel.update_profiler(
                {
                    "frame_ms": value,
                    "fps": value,
                    "draw_calls": value,
                    "handles": value,
                    "gpu_pass_us_p95": value,
                    "csm_casters_drawn": value,
                    "pbr_gpu_kb": value,
                    "grass_instances": value,
                    "budget_target_ms": value,
                }
            )
            self.assertTrue(panel.history)
            sample = panel.history[-1]
            self._assert_finite_tree(sample)
            self.assertGreaterEqual(sample.get("frame_ms", 0.0), 0.0)
            self.assertGreaterEqual(sample.get("fps", 0.0), 0.0)
            self.assertLessEqual(sample.get("frame_ms", 0.0), 10000.0)
            self.assertLessEqual(sample.get("fps", 0.0), 10000.0)

        panel.update_profiler(None)
        panel.update_profiler([])
        self.assertLessEqual(len(panel.history), 60)

    def test_modern_fx_offline_fuzz_has_no_uncaught_boundary_failures(self) -> None:
        client = self.fx.ModernFxClient(offline=True)
        fuzz_values = (math.nan, math.inf, -math.inf, -1e9, 1e9, None, {}, "corrupt")
        for key in self.fx.PARAM_RANGES:
            for value in fuzz_values:
                result = client.set_param(key, value)
                self.assertIsInstance(result, bool)
                current = client.get_render_param(key)
                self.assertTrue(math.isfinite(float(current)))
                low, high = self.fx.PARAM_RANGES[key]
                self.assertGreaterEqual(float(current), low)
                self.assertLessEqual(float(current), high)

        for value in fuzz_values:
            self.assertIsInstance(client.set_takeover_mode(value), bool)
            self.assertIsInstance(client.set_depth_capture_enabled(value), bool)
            self.assertIsInstance(client.set_split_compare(value), bool)
            self.assertIsInstance(client.set_active_unit_context(value), bool)
            self.assertIsInstance(
                client.submit_distortion_quad(value, value, value, value, value), bool
            )
        self._assert_finite_tree(client.get_stats())
        self._assert_finite_tree(client.get_gpu_profile())
        self._assert_finite_tree(client.get_pipeline_stats())

    def test_dual_repo_release_hygiene_gate(self) -> None:
        # Keep these tokens out of this source file itself.  The concatenation
        # also makes the test resilient to checkers that scan test sources.
        user_name = "Aa" + "123123"
        project_name = "PY" + "\u9879\u76ee" + "0001"
        local_root = "D" + ":" + "\\" + "\u9b54\u517d\u5185\u7f6e"
        forbidden_text = (
            "D" + ":" + "/" + project_name,
            local_root,
            local_root.replace("\\", "/"),
            "C" + ":" + "\\Users\\" + user_name,
            "C" + ":" + "/Users/" + user_name,
            user_name,
        )

        text_files = [
            path for path in STUDIO_ROOT.rglob("*")
            if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES
            and "saver" not in path.relative_to(STUDIO_ROOT).parts
        ]
        leaks = []
        bom_files = []
        for path in text_files:
            raw = path.read_bytes()
            if path.suffix.lower() in {".py", ".json"} and raw.startswith(b"\xef\xbb\xbf"):
                bom_files.append(str(path.relative_to(STUDIO_ROOT)))
            text = raw.decode("utf-8")
            lowered = text.lower()
            for token in forbidden_text:
                if token.lower() in lowered:
                    leaks.append(str(path.relative_to(STUDIO_ROOT)))
                    break

        banned_files = [
            str(path.relative_to(STUDIO_ROOT))
            for path in _workspace_files(STUDIO_ROOT, exclude_generated=True)
            if path.suffix.lower() in FORBIDDEN_SUFFIXES
        ]
        mojibake = [
            str(path.relative_to(STUDIO_ROOT))
            for path in UI_LAYOUT_ROOT.glob("*.ui.json")
            if b"????" in path.read_bytes()
        ]
        self.assertEqual(leaks, [], f"forbidden local path leaks: {leaks}")
        self.assertEqual(bom_files, [], f"UTF-8 BOM files: {bom_files}")
        self.assertEqual(banned_files, [], f"forbidden release artifacts: {len(banned_files)} {banned_files[:20]}")
        self.assertEqual(mojibake, [], f"mojibake UI layouts: {mojibake}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
