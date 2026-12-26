import importlib.util
import json
import os
import sys
import types
import unittest
from pathlib import Path


STUDIO_ROOT = Path(__file__).resolve().parent.parent
BRIDGE_PATH = STUDIO_ROOT / "tools" / "templates" / "project_base" / "utils" / "studio_bridge.py"
PANEL_PATH = STUDIO_ROOT / "war3py_studio" / "qt_ui" / "render_profiler_panel.py"
CHARTS_PATH = STUDIO_ROOT / "war3py_studio" / "qt_ui" / "render_telemetry_charts.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _install_qt_stubs():
    if "PySide6" in sys.modules:
        return
    try:
        import PySide6  # noqa: F401
        return
    except ImportError:
        pass

    class Signal:
        def __init__(self, *_args, **_kwargs):
            pass

        def connect(self, *_args, **_kwargs):
            pass

        def emit(self, *_args, **_kwargs):
            pass

    class Qt:
        class Orientation:
            Horizontal = 1

        class PenStyle:
            DashLine = 1

        PlainText = 0

    class Base:
        def __init__(self, *_args, **_kwargs):
            self._value = 0

        def __getattr__(self, _name):
            return lambda *_args, **_kwargs: None

    class Timer(Base):
        timeout = Signal()

        def isActive(self):
            return False

    class QApplication(Base):
        _instance = None

        def __init__(self, *_args, **_kwargs):
            super().__init__(*_args, **_kwargs)
            QApplication._instance = self

        @classmethod
        def instance(cls):
            return cls._instance

    class TabWidget(Base):
        def __init__(self, *_args, **_kwargs):
            super().__init__(*_args, **_kwargs)
            self._tabs = []
            self.currentChanged = Signal()

        def addTab(self, widget, title):
            self._tabs.append((widget, title))
            return len(self._tabs) - 1

        def count(self):
            return len(self._tabs)

        def tabText(self, index):
            return self._tabs[index][1]

        def indexOf(self, widget):
            for index, (candidate, _title) in enumerate(self._tabs):
                if candidate is widget:
                    return index
            return -1

    qtcore = types.ModuleType("PySide6.QtCore")
    qtcore.QTimer = Timer
    qtcore.Signal = Signal
    qtcore.Qt = Qt
    qtcore.QRectF = Base
    qtgui = types.ModuleType("PySide6.QtGui")
    qtgui.QColor = Base
    qtgui.QFont = Base
    qtgui.QPainter = type("QPainter", (Base,), {"RenderHint": type("RenderHint", (), {"Antialiasing": 1})})
    qtgui.QPen = Base
    qtwidgets = types.ModuleType("PySide6.QtWidgets")
    qtwidgets.QApplication = QApplication
    for name in ("QComboBox", "QCheckBox", "QFormLayout", "QGroupBox", "QHBoxLayout", "QLabel", "QPushButton", "QSlider", "QVBoxLayout", "QWidget"):
        setattr(qtwidgets, name, Base)
    qtwidgets.QTabWidget = TabWidget
    package = types.ModuleType("PySide6")
    package.QtCore = qtcore
    package.QtGui = qtgui
    package.QtWidgets = qtwidgets
    sys.modules.update({"PySide6": package, "PySide6.QtCore": qtcore, "PySide6.QtGui": qtgui, "PySide6.QtWidgets": qtwidgets})


def _make_panel(panel_module, bridge=None):
    """Construct through QWidget.__init__ so PySide6 owns the object safely."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    panel = panel_module.QtRenderProfilerPanel(bridge=bridge)
    return app, panel


class RenderBridgeV170Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bridge = _load(BRIDGE_PATH, "_v170_studio_bridge")
        _install_qt_stubs()
        cls.charts = _load(CHARTS_PATH, "_v170_render_telemetry_charts")
        cls.panel = _load(PANEL_PATH, "_v170_render_panel")

    def setUp(self):
        self.messages = []
        self.bridge._broadcast = self.messages.append
        self.bridge._render_params.clear()
        self.bridge._render_control_state.clear()

    def test_new_commands_are_bounded_and_acknowledged(self):
        self.bridge._handle_takeover_mode_set({"mode": 2, "split_compare_x": 9.0, "intz_depth_capture": True})
        self.assertEqual(self.messages[-1]["type"], "takeover_mode_ack")
        self.assertEqual(self.messages[-1]["split_compare_x"], 1.0)

        self.bridge._handle_v050_render_config_set({"config": {"bloom_levels": 99, "ssao_strength": 99.0, "lut_preset": 99, "distortion_enable": True}})
        config = self.messages[-1]["config"]
        self.assertEqual(config["bloom_levels"], 4)
        self.assertEqual(config["ssao_strength"], 2.0)
        self.assertEqual(config["lut_preset"], 5)

        self.bridge._handle_day_night_set({"enabled": True, "time_of_day": 99.0, "fog_density": -1.0})
        self.assertEqual(self.messages[-1]["time_of_day"], 24.0)
        self.assertEqual(self.messages[-1]["fog_density"], 0.0)

        self.bridge._handle_vfx_test_trigger({"preset": "meteor_burst_v2"})
        self.assertEqual(self.messages[-1]["type"], "vfx_test_ack")
        self.bridge._handle_vfx_test_trigger({"preset": "../../bad"})
        self.assertEqual(self.messages[-1]["type"], "error")

    def test_render_param_finite_and_capacity_guards_remain(self):
        self.bridge._handle_render_param_set({"key": "bad_nan", "value": float("nan")})
        self.assertNotIn("bad_nan", self.bridge._render_params)
        for index in range(self.bridge.MAX_RENDER_PARAMS + 5):
            self.bridge._handle_render_param_set({"key": f"p{index}", "value": 1.0})
        self.assertLessEqual(len(self.bridge._render_params), self.bridge.MAX_RENDER_PARAMS)

    def test_force_hw_tier_bridge_round_trip(self):
        self.bridge.register_render_param_handler(lambda _key, _value: None)
        self.addCleanup(self.bridge.register_render_param_handler, None)
        self.bridge._handle_render_param_set({"key": "force_hw_tier", "value": 3})
        self.assertEqual(self.bridge._render_params.get("force_hw_tier"), 3.0)
        self.assertEqual(self.messages[-1]["type"], "render_param_ack")
        self.assertEqual(self.messages[-1]["key"], "force_hw_tier")
        self.assertEqual(self.messages[-1]["value"], 3.0)

    def test_poll_dispatches_new_command_without_reentry(self):
        self.bridge._cmd_queue.put_nowait({"type": "takeover_mode_set", "mode": 1})
        self.bridge.poll(max_per_tick=1)
        self.assertEqual(self.bridge._render_control_state["takeover"]["mode"], 1)

    def test_preset_json_round_trip_and_malformed_input(self):
        _app, panel = _make_panel(self.panel)
        self.addCleanup(panel.deleteLater)
        panel.values = dict(panel.DEFAULTS)
        panel.advanced_values = dict(panel.V050_DEFAULTS)
        panel.takeover_mode = 2
        panel.split_compare_x = 0.5
        panel.intz_depth_capture = True
        panel.day_night_enabled = True
        panel.day_night_time = 18.5
        panel.day_night_fog_density = 0.25
        panel.bridge = None

        path = STUDIO_ROOT / ".v170_render_round_trip.json"
        try:
            self.assertTrue(panel.save_render_preset_json(str(path)))
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["version"], "1.7.0")
            self.assertTrue(panel.load_render_preset_json(str(path)))
            self.assertEqual(panel.takeover_mode, 2)
            self.assertEqual(panel.day_night_time, 18.5)
            path.write_text("{not-json", encoding="utf-8")
            self.assertFalse(panel.load_render_preset_json(str(path)))

            path.write_text(json.dumps({"base": {"exposure": "nan"}, "v050": {}, "takeover": {}, "day_night": {}}), encoding="utf-8")
            before = panel.export_render_preset_dict()
            self.assertFalse(panel.load_render_preset_json(str(path)))
            self.assertEqual(panel.export_render_preset_dict(), before)
        finally:
            path.unlink(missing_ok=True)

    def test_panel_serializes_specialized_commands(self):
        sent = []

        class FakeBridge:
            def send_command(self, payload):
                sent.append(payload)

        _app, panel = _make_panel(self.panel, FakeBridge())
        self.addCleanup(panel.deleteLater)
        panel.takeover_mode = 0
        panel.split_compare_x = 0.5
        panel.intz_depth_capture = False
        panel.advanced_values = dict(panel.V050_DEFAULTS)
        panel.day_night_enabled = True
        panel.day_night_time = 12.0
        panel.day_night_fog_density = 0.18
        self.assertTrue(panel.trigger_vfx_test("clear_all"))
        panel._advanced_changed("ssao_strength", 1.5)
        self.assertEqual(sent[-1]["type"], "v050_render_config_set")
        self.assertEqual(sent[-1]["config"]["ssao_strength"], 1.5)

    def test_telemetry_charts_ingest_rolling_summary_and_nan_resilience(self):
        chart = self.charts.QtRenderTelemetryCharts()
        self.addCleanup(chart.deleteLater)
        chart.push_sample({
            "gpu_pass_us_p50": float("nan"),
            "gpu_pass_us_p95": float("inf"),
            "active_particles": -10,
            "depth_capture_active": True,
            "hdr_format": "A16B16G16R16F",
            "state_guard_reduction_pct": 37.5,
            "va_guard_level": 3,
        })
        summary = chart.latest_summary()
        self.assertEqual(chart.sample_count(), 1)
        self.assertEqual(summary["gpu_pass_us_p50"], 0.0)
        self.assertEqual(summary["gpu_pass_us_p95"], 0.0)
        self.assertEqual(summary["active_particles"], 0.0)
        self.assertTrue(summary["hdr_fp16"])
        self.assertTrue(summary["depth_capture_active"])
        self.assertEqual(summary["va_guard_level"], 3)
        chart.push_sample({"vram_budget_mb": 24.0, "vram_mb": 12.0, "force_hw_tier": 2})
        budget_summary = chart.latest_summary()
        self.assertEqual(budget_summary["vram_mb"], 12.0)
        self.assertGreaterEqual(budget_summary["vram_mb"], 0.0)
        for index in range(130):
            chart.push_sample({"gpu_pass_us_p50": index, "gpu_pass_us_p95": index + 1})
        self.assertEqual(chart.sample_count(), 120)
        chart.clear()
        self.assertEqual(chart.sample_count(), 0)

    def test_panel_integrates_telemetry_tab_and_feeds_chart(self):
        _app, panel = _make_panel(self.panel)
        self.addCleanup(panel.deleteLater)
        self.assertIsNotNone(panel.telemetry_charts)
        self.assertIn("Telemetry / Overview", [panel.tabs.tabText(i) for i in range(panel.tabs.count())])
        self.assertIn("3D LUT 工坊", [panel.tabs.tabText(i) for i in range(panel.tabs.count())])
        self.assertIn("VFX 编排器", [panel.tabs.tabText(i) for i in range(panel.tabs.count())])
        panel.update_profiler({"gpu_pass_us_p50": 120.0, "gpu_pass_us_p95": 240.0, "vfx_active_count": 12})
        self.assertEqual(panel.telemetry_charts.sample_count(), 1)
        self.assertEqual(panel.telemetry_charts.latest_summary()["active_particles"], 12.0)


if __name__ == "__main__":
    unittest.main()
