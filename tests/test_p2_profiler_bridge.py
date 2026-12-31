import json
import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from war3py_studio.core.bridge_client import StudioBridgeClient
from war3py_studio.qt_ui.live_console_dialog import QtLiveConsoleDialog
from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel


PASSES = dict(zip(
    "shadow forward_cull terrain doodads decals units water vfx froxel gtao bloom tonemap_smaa imgui".split(),
    range(100, 1400, 100),
))
DX11 = dict(
    live_fps=60, frame_ms_avg=16.6, world_vram_bytes=128 << 20, vram_budget_mb=256,
    va_used_mb=1200, va_avail_mb=649, va_largest_low_mb=192, va_guard_level=0,
    gpu_timer_valid=True, gpu_total_us=9500, gpu_pass_us=PASSES,
    bc_tex_count=42, bc_vram_bytes=8 << 20, bc_vram_saved_bytes=24 << 20,
    va_trim_events=3, live_shm_active=True, live_shm_seq=91, live_shm_fps=30,
    units_visible=21, active_particles=45, forward_light_count=7,
)
MESSAGE = {"type": "re_stats", "stats": {"dx11": DX11}}
FIELDS = dict(
    fps=60, frame_ms=16.6, vram_mb=128, vram_budget_mb=256, va_mb=1200,
    va_avail_mb=649, va_largest_low_mb=192, va_guard_level=0,
    gpu_timer_valid=True, gpu_total_us=9500, pass_timings_us=PASSES, gpu_pass_us=PASSES,
    bc_tex_count=42, bc_vram_mb=8, bc_vram_saved_mb=24, va_trim_events=3,
    live_shm_active=True, live_shm_seq=91, live_shm_fps=30, units_rendered=21,
    active_particles=45, forward_light_count=7, lights_active=7,
)
DEFAULTS = dict(csm_active=False, csm_casters=0, pbr_stage1_ready=False,
                aa_mode=0, grass_instances=0)


class ProfilerBridgeTests(unittest.TestCase):
    def setUp(self):
        self.client = StudioBridgeClient()
        self.addCleanup(self.client.close)

    def test_offline_and_all_fields(self):
        offline = self.client.fetch_v060_telemetry()
        self.assertEqual(offline, DEFAULTS)
        for key in DEFAULTS:
            self.assertIs(type(offline[key]), type(DEFAULTS[key]))
        fields = dict(FIELDS, draw_calls=14, triangles=1234, depth_decal_count=10,
                      gpu_particle_count=5, froxel_active=True, forward_plus_active=False,
                      cs50_supported=True, resolution="1920x1080")
        for key in ("telemetry", "v060_telemetry", "data"):
            self.client._dispatch_msg({key: json.dumps(fields)})
            self.assertEqual(self.client.fetch_v060_telemetry(), DEFAULTS | fields)

    def test_dx11_updates_and_alias_replacement(self):
        self.client._dispatch_msg({"data": {"csm_active": True, "triangles": 98}})
        self.client._dispatch_msg(MESSAGE)
        self.assertEqual(self.client.get_re_stats(), MESSAGE["stats"])
        self.assertEqual(self.client.fetch_v060_telemetry(),
                         dict(DEFAULTS | FIELDS, csm_active=True, triangles=98))
        self.client._dispatch_msg({"type": "telemetry", "pass_timings_us": {"shadow": 80}})
        self.assertEqual(self.client.fetch_v060_telemetry()["pass_timings_us"], {"shadow": 80})

    def test_reject_invalid(self):
        parse = self.client._parse_v060_telemetry
        for bad in (float("nan"), float("inf"), 1e300, 10**500, -1, True, "3", [], None):
            self.assertEqual(parse(dict(fps=bad, draw_calls=bad, gpu_pass_us={"shadow": bad})),
                             dict(DEFAULTS, pass_timings_us={}, gpu_pass_us={}))
        self.assertEqual(parse(dict(resolution="a"*33, va_guard_level=4,
                                    live_shm_active=1, gpu_timer_valid="true")), DEFAULTS)
        passes = parse({"gpu_pass_us": {str(i): i for i in range(50)}})["pass_timings_us"]
        self.assertEqual(len(passes), 32)
        self.assertTrue(all(type(v) is float for v in passes.values()))


class ProfilerPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.panel = QtRenderProfilerPanel()
        self.addCleanup(self.panel.close)

    def test_console_and_grab(self):
        panel = self.panel
        self.assertFalse(panel.grab().isNull())
        dialog = SimpleNamespace(_closing=False, profiler_panel=panel)
        for kind in ("telemetry", "v060_telemetry"):
            QtLiveConsoleDialog._handle_msg(dialog, {"type": kind, kind: {"fps": 30}})
        QtLiveConsoleDialog._handle_msg(dialog, MESSAGE)
        self.assertEqual(len(panel.history), 3)
        self.assertEqual(panel.history[-1], FIELDS)
        self.assertIn("9.500 ms", panel.cards["passes"].text())
        for name in PASSES:
            self.assertIn(name, panel.cards["passes"].text())
        for text in ("42", "24.0 MiB", "256.0 MiB"):
            self.assertIn(text, panel.cards["vram_mb"].text())
        self.assertIn("#91", panel.cards["shm"].text())
        chart = panel.telemetry_charts
        self.assertEqual(chart.latest_summary()["pass_timings_us"], PASSES)
        flame = chart.pass_flame_summary(FIELDS)
        self.assertEqual(flame["total_us"], 9500)
        self.assertEqual([s["key"] for s in flame["segments"]], list(reversed(PASSES)))
        self.assertEqual(len({s["color"] for s in flame["segments"]}), 13)
        self.assertAlmostEqual(sum(s["pct"] for s in flame["segments"]), 100)
        self.assertFalse(panel.grab().isNull())
        self.assertFalse(chart.grab().isNull())
        self.assertEqual(len(chart._flame_hits), 13)
        self.assertIn("imgui", chart._flame_hits[0][1])

    def test_guard_thresholds_and_extremes(self):
        for level, label in enumerate(("NORMAL", "WARN", "HIGH", "CRITICAL")):
            for avail, low in ((650, 192), (649, 192), (650, 191)):
                self.panel.update_telemetry(dict(va_mb=512, va_guard_level=level,
                                                 va_avail_mb=avail, va_largest_low_mb=low))
                card = self.panel.cards["va"]
                self.assertIn(label, card.text())
                warning = level >= 1 or avail < 650 or low < 192
                self.assertEqual(bool(card.styleSheet()), warning)
                self.assertEqual(bool(self.panel.performance_diagnostics()["alerts"]), warning)
        for value in (0, 10**500, float("nan"), float("inf"), 1e300):
            self.panel.update_telemetry(dict(gpu_pass_us=dict.fromkeys(PASSES, value),
                                             frame_ms=value, va_guard_level=value))
            self.assertFalse(self.panel.grab().isNull())
