from __future__ import annotations

import ctypes
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "templates" / "project_base" / "utils"))
from advanced_lighting_client import (  # noqa: E402
    DEPTH_APPROX,
    DEPTH_INTZ,
    MAX_HEAT_EMITTERS,
    AdvConfig,
    AdvStats,
    AdvancedLightingClient,
    DayNightState,
    HeatEmitter,
    eval_day_night,
)


class TestM302AdvancedLighting(unittest.TestCase):
    def test_abi_struct_sizes(self) -> None:
        self.assertEqual(ctypes.sizeof(AdvConfig), 52)
        self.assertEqual(ctypes.sizeof(HeatEmitter), 28)
        self.assertEqual(ctypes.sizeof(DayNightState), 60)
        self.assertEqual(ctypes.sizeof(AdvStats), 32)

    def test_day_night_cycle_continuity_and_validation(self) -> None:
        for t in (0.0, 6.0, 12.0, 18.0, 23.9, 24.0, -1e-9):
            s = eval_day_night(t)
            norm = math.sqrt(sum(float(x) * float(x) for x in s.sun_dir))
            self.assertAlmostEqual(norm, 1.0, places=5)
            self.assertGreaterEqual(s.time_of_day, 0.0)
            self.assertLess(s.time_of_day, 24.0)
        self.assertAlmostEqual(eval_day_night(0.0).fog_color[0], eval_day_night(24.0).fog_color[0], places=5)
        self.assertNotEqual(tuple(eval_day_night(6.0).fog_color), tuple(eval_day_night(12.0).fog_color))
        with self.assertRaises(ValueError):
            eval_day_night(float("nan"))

    def test_config_emitters_and_reset_offline_parity(self) -> None:
        c = AdvancedLightingClient(offline=True)
        self.assertFalse(c.is_native)
        self.assertTrue(c.init())
        self.assertEqual(c.probe_depth_tier(0, msaa_active=True), DEPTH_APPROX)
        c.set_force_depth_tier(DEPTH_INTZ)

        valid_cfg = AdvConfig(1, 12.0, 6.0, 1.5, 1, 0.4, 1, 1024, 0.002, 0.7, 1, 18.0, 0.03)
        self.assertTrue(c.set_config(valid_cfg))
        self.assertEqual(c.get_config().shadow_resolution, 1024)

        bad_res = AdvConfig(1, 12.0, 6.0, 1.5, 1, 0.4, 1, 256, 0.002, 0.7, 1, 18.0, 0.03)
        self.assertFalse(c.set_config(bad_res))
        bad_nan = AdvConfig(1, float("nan"), 6.0, 1.5, 1, 0.4, 0, 512, 0.002, 0.7, 1, 18.0, 0.03)
        self.assertFalse(c.set_config(bad_nan))

        self.assertFalse(c.add_heat_emitter(HeatEmitter(0, 0, 0, 10, 0.5, 2, 1)))
        for i in range(1, MAX_HEAT_EMITTERS + 1):
            self.assertTrue(c.add_heat_emitter(HeatEmitter(i, float(i), 0.0, 64.0, 0.5, 2.0, 5.0)))
        self.assertFalse(c.add_heat_emitter(HeatEmitter(MAX_HEAT_EMITTERS + 1, 0, 0, 64, 0.5, 2, 5)))
        self.assertTrue(c.remove_heat_emitter(1))
        self.assertFalse(c.remove_heat_emitter(1))

        st = c.get_stats()
        self.assertEqual(st["heat_emitters"], MAX_HEAT_EMITTERS - 1)
        self.assertEqual(st["shadow_active"], 1)

        c.reset_match()
        self.assertEqual(c.get_stats()["heat_emitters"], 0)
        c.shutdown()

    def test_opengl_tier_zero_fallback_is_resilient(self) -> None:
        c = AdvancedLightingClient(offline=True)
        self.assertTrue(c.init())
        self.assertEqual(c.probe_depth_tier(0, msaa_active=True), DEPTH_APPROX)
        stats = c.get_stats()
        self.assertEqual(stats["active_depth_tier"], DEPTH_APPROX)
        self.assertGreaterEqual(stats["heat_emitters"], 0)
        c.shutdown()

    def test_wave18_hardware_controls_round_trip_when_available(self) -> None:
        c = AdvancedLightingClient(offline=True)
        set_tier = getattr(c, "set_force_hw_tier", None)
        get_tier = getattr(c, "get_force_hw_tier", None)
        if not callable(set_tier) or not callable(get_tier):
            self.skipTest("Wave 18 force_hw_tier controls are not present in this lighting client build")
        set_tier(3)
        self.assertEqual(get_tier(), 3)


if __name__ == "__main__":
    unittest.main()
