import ctypes
import importlib.util
import math
import unittest
from pathlib import Path

MOD_PATH = Path(__file__).resolve().parents[1] / "tools" / "templates" / "project_base" / "utils" / "modern_fx_client.py"


def _load_mod():
    spec = importlib.util.spec_from_file_location("modern_fx_client_m103", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ModernFxClientTests(unittest.TestCase):
    def test_ctypes_struct_abi_sizes_match_c_header(self):
        mod = _load_mod()
        self.assertEqual(ctypes.sizeof(mod.DecalDesc), 60)
        self.assertEqual(ctypes.sizeof(mod.TextDesc), 32)
        self.assertEqual(ctypes.sizeof(mod.BarDesc), 36)
        self.assertEqual(ctypes.sizeof(mod.ShaderState), 56)

    def test_decal_hud_shader_and_reset_lifecycle(self):
        mod = _load_mod()
        c = mod.ModernFxClient(offline=True)
        self.assertTrue(c.add_decal(id=1, shape=0, x=10.0, y=20.0, radius=300.0, progress=1.5))
        self.assertEqual(c.decals[1]["progress"], 1.0)
        # Anonymous id=0 decals must not overwrite each other (matches C slot behavior)
        self.assertTrue(c.add_decal(id=0, shape=0, radius=100.0))
        self.assertTrue(c.add_decal(id=0, shape=1, radius=150.0))
        self.assertEqual(len(c.decals), 3)
        # Invalid shape / negative radius / NaN rejected
        self.assertFalse(c.add_decal(id=99, shape=9, radius=10.0))
        self.assertFalse(c.add_decal(id=99, shape=0, radius=-1.0))
        self.assertFalse(c.add_decal(id=99, shape=0, x=math.nan))

        self.assertTrue(c.add_floating_text(id=2, x=1.0, y=2.0, z=3.0, value=999.0, style=1, lifetime=1.5))
        self.assertFalse(c.add_floating_text(id=3, lifetime=-1.0))
        self.assertFalse(c.add_floating_text(id=4, style=9, lifetime=1.0))

        self.assertTrue(c.set_unit_bar(unit=42, hp=80.0, max_hp=100.0, shield_white=20.0))
        self.assertFalse(c.set_unit_bar(unit=43, hp=math.nan, max_hp=100.0))
        self.assertTrue(c.set_unit_shader_effect(42, 0, 1.0, 0.2))
        self.assertTrue(c.bind_unit_shader(43, 0x3, [1.5, 0.8], [0.5, 2.0]))
        st = c.get_stats()
        self.assertEqual((st["decals"], st["texts"], st["bars"], st["shaders"]), (3, 1, 1, 2))
        self.assertTrue(c.remove_decal(1))
        self.assertTrue(c.remove_unit_bar(42))
        self.assertTrue(c.remove_unit_shader(42))
        c.reset_match()
        st2 = c.get_stats()
        self.assertEqual(st2["match_resets"], 1)
        self.assertEqual(st2["reset_count"], 0)
        self.assertEqual((st2["decals"], st2["texts"], st2["bars"], st2["shaders"]), (0, 0, 0, 0))

    def test_render_param_clamping_validation_and_singleton(self):
        mod = _load_mod()
        c = mod.get_client(offline=True)
        self.assertIs(mod.get_client(offline=True), c)
        self.assertEqual(c.set_render_param("bloom_intensity", 9.0), 4.0)
        self.assertEqual(c.set_render_param("temperature", -5.0), -1.0)
        self.assertEqual(c.get_render_param("bloom_intensity"), 4.0)
        with self.assertRaises(ValueError):
            c.set_render_param("bloom_intensity", math.nan)
        with self.assertRaises(ValueError):
            c.set_render_param("unknown_key", 1.0)

    def test_linear_hdr_and_hardware_controls_when_available(self):
        mod = _load_mod()
        threshold_range = mod.PARAM_RANGES.get("bloom_threshold")
        if threshold_range is None or "force_hw_tier" not in mod.PARAM_RANGES:
            self.skipTest("Wave 18 HDR hardware controls are not present in this client build")
        self.assertGreaterEqual(float(threshold_range[0]), 1.25)
        self.assertGreaterEqual(float(mod.PARAM_DEFAULTS["bloom_threshold"]), 1.25)

        client = mod.ModernFxClient(offline=True)
        self.assertEqual(client.set_render_param("bloom_threshold", 0.0), float(threshold_range[0]))
        self.assertEqual(client.set_render_param("force_hw_tier", 3), 3.0)
        self.assertEqual(client.get_render_param("force_hw_tier"), 3.0)

        budget_range = mod.PARAM_RANGES.get("vram_budget_mb")
        if budget_range is not None:
            self.assertEqual(client.set_render_param("vram_budget_mb", budget_range[1] + 1.0), float(budget_range[1]))

    def test_offline_telemetry_is_safe_without_native_opengl_backend(self):
        mod = _load_mod()
        telemetry = mod.ModernFxClient(offline=True).get_perf_telemetry()
        self.assertIsInstance(telemetry, dict)
        self.assertEqual(telemetry.get("supported"), 0)
        for key in ("gpu_pass_us_last", "gpu_pass_us_p50", "gpu_pass_us_p95"):
            self.assertGreaterEqual(float(telemetry.get(key, 0.0)), 0.0)


if __name__ == "__main__":
    unittest.main()
