from __future__ import annotations

import math
import json
import importlib
import importlib.util
from collections import deque
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import QTimer, Signal, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QCheckBox,
    QFormLayout,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


def _load_telemetry_charts_class():
    try:
        from .render_telemetry_charts import QtRenderTelemetryCharts
        return QtRenderTelemetryCharts
    except ImportError:
        pass
    try:
        from render_telemetry_charts import QtRenderTelemetryCharts
        return QtRenderTelemetryCharts
    except ImportError:
        pass
    try:
        path = Path(__file__).with_name("render_telemetry_charts.py")
        spec = importlib.util.spec_from_file_location("_render_telemetry_charts", path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return getattr(module, "QtRenderTelemetryCharts", None)
    except (ImportError, OSError, AttributeError, TypeError):
        return None


QtRenderTelemetryCharts = _load_telemetry_charts_class()


class _LookdevBridgeAdapter:
    """Normalize optional-widget command dispatch across bridge signatures."""

    def __init__(self, panel: "QtRenderProfilerPanel") -> None:
        self._panel = panel

    def send_command(self, command: Any, payload: Optional[Dict[str, Any]] = None) -> bool:
        if isinstance(command, dict) and payload is None:
            payload = dict(command)
            command = payload.pop("type", "")
        return self._panel._send_named_command(str(command), payload or {})


class QtRenderProfilerPanel(QWidget):
    telemetry = Signal(dict)
    lookdev_config_applied = Signal(dict)
    lookdev_split_compare_changed = Signal(float)
    bridge_status = Signal(str)
    _INT32_MIN = -2147483647
    _INT32_MAX = 2147483647
    DEFAULTS = {
        "bloom_intensity": 0.65,
        "bloom_threshold": 0.80,
        "exposure": 1.0,
        "contrast": 1.0,
        "saturation": 1.0,
        "temperature": 0.0,
        "vignette": 0.15,
        "radial_blur": 0.0,
    }
    PRESETS = {
        "\u6807\u51c6": DEFAULTS,
        "\u6697\u9ed1\u53f2\u8bd7": {**DEFAULTS, "exposure": 0.75, "contrast": 1.15, "saturation": 0.80, "vignette": 0.35},
        "\u9713\u8679\u9ad8\u5bf9\u6bd4": {**DEFAULTS, "bloom_intensity": 1.60, "contrast": 1.40, "saturation": 1.35},
    }
    # Slider integer ranges (scaled x100 for 0.01 precision; aligned with modern_fx_client.PARAM_RANGES)
    _RANGES = {
        "bloom_intensity": (0, 400),
        "bloom_threshold": (0, 400),
        "exposure": (10, 400),
        "contrast": (20, 300),
        "saturation": (0, 300),
        "temperature": (-100, 100),
        "vignette": (0, 100),
        "radial_blur": (0, 100),
    }
    V050_DEFAULTS = {
        "bloom_levels": 4,
        "bloom_radius": 1.15,
        "bloom_karis_enable": True,
        "ssao_enable": True,
        "ssao_strength": 0.65,
        "ssao_radius": 36.0,
        "ssao_bias": 0.002,
        "cas_sharpness": 0.35,
        "lut_preset": 0,
        "lut_strength": 0.55,
        "water_enhance_enable": True,
        "terrain_2stage_enable": True,
        "height_fog_enable": True,
        "height_fog_base_z": 0.0,
        "height_fog_density": 0.18,
        "distortion_enable": True,
    }
    HEIGHT_FOG_BASE_Z_RANGE = (-100000.0, 100000.0)
    LUT_PRESETS = ("鍏抽棴", "鏆楅粦鍙茶瘲", "鍑涘啲鍐伴湝", "鐑堢劙榛勬槒", "缁忓吀楂樻竻")
    VFX_PRESETS = (
        "meteor_burst_v2",
        "chain_storm_v2",
        "frost_nova_ring_v2",
        "blade_distortion_v2",
        "sacred_polar_circle_v2",
        "toxic_sorted_mist_v2",
    )
    V060_AA_MODES = ("Off", "FXAA", "SMAA 1x", "SMAA+TAA")
    V060_BUDGET_TARGET_MS = 3.5
    V060_BUDGET_RESOLUTION = "1600脳900"
    V060_TELEMETRY_KEYS = (
        "csm_casters_drawn",
        "csm_shadow_res",
        "pbr_cache_hits",
        "pbr_synthesized_total",
        "pbr_gpu_kb",
        "aa_mode",
        "taa_history_valid",
        "grass_instances",
        "grass_draw_calls",
        "budget_target_ms",
        "budget_resolution",
    )
    V2_PASS_TIMING_KEYS = (
        "csm_shadow", "terrain_gbuffer", "doodad_gbuffer", "skinned_units",
        "water_decal_gbuffer", "gtao_sscs", "clustered_lighting", "froxel_fog",
        "water_refraction_ssr", "forward_vfx", "post_process", "imgui_hud",
    )
    X64_PASS_TIMING_KEYS = V2_PASS_TIMING_KEYS + ("total_frame",)
    FPS_BUDGETS = {"900p": 144.0, "1080p": 90.0, "1440p": 75.0, "4K": 60.0}
    _REPORT_METRIC_KEYS = frozenset({
        "frame_ms", "fps", "gpu_pass_us_p50", "gpu_pass_us_p95", "gpu_pass_us_p99",
        "pass_timings_us", "pass_timings", "gpu_pass_timings", "vram_mb", "gpu_memory_mb",
        "resolution", "render_resolution", "budget_resolution", "trim_evictions_delta",
        "evict_managed_count", "rt_peak_mb", "render_target_peak_mb", "vram_peak_mb",
        "gpu_pass_us", "vram_bytes", "gbuffer_4mrt_active", "bypass_mode", "csm_casters",
        "units_rendered", "lights_active", "quality_tier", "pipeline_version", "renderer_arch",
    })

    @classmethod
    def _finite_float(cls, value: Any, default: float = 0.0, *, lo: float = -1e9, hi: float = 1e9) -> float:
        try:
            safe_default = float(default)
        except (TypeError, ValueError, OverflowError):
            safe_default = 0.0
        if not math.isfinite(safe_default):
            safe_default = 0.0
        try:
            lo = max(float(lo), float(cls._INT32_MIN))
        except (TypeError, ValueError, OverflowError):
            lo = float(cls._INT32_MIN)
        try:
            hi = min(float(hi), float(cls._INT32_MAX))
        except (TypeError, ValueError, OverflowError):
            hi = float(cls._INT32_MAX)
        safe_default = max(lo, min(hi, safe_default))
        if isinstance(value, bool):
            return safe_default
        try:
            numeric = float(value)
        except (TypeError, ValueError, OverflowError):
            return safe_default
        if not math.isfinite(numeric):
            return safe_default
        return max(lo, min(hi, numeric))

    @classmethod
    def _int32(cls, value: Any, default: int = 0, *, lo: int = _INT32_MIN, hi: int = _INT32_MAX) -> int:
        numeric = cls._finite_float(value, default, lo=lo, hi=hi)
        return max(cls._INT32_MIN, min(cls._INT32_MAX, int(numeric)))

    @staticmethod
    def _finite_telemetry_number(value: Any, default: float = 0.0, *, lo: float = 0.0, hi: float = 9.0e18) -> float:
        """Sanitize telemetry numerics without applying the UI int32 slider bound."""
        if isinstance(value, bool):
            return default
        try:
            numeric = float(value)
            safe_default = float(default)
            lower = float(lo)
            upper = float(hi)
        except (TypeError, ValueError, OverflowError):
            return default
        if not math.isfinite(safe_default):
            safe_default = 0.0
        if not math.isfinite(lower):
            lower = 0.0
        if not math.isfinite(upper) or upper < lower:
            upper = 9.0e18
        safe_default = max(lower, min(upper, safe_default))
        if not math.isfinite(numeric):
            return safe_default
        return max(lower, min(upper, numeric))

    @classmethod
    def _slider_value(cls, value: Any, lo: int, hi: int) -> int:
        return max(lo, min(hi, cls._int32(value, lo, lo=lo, hi=hi)))

    @classmethod
    def _v060_aa_mode(cls, value: Any) -> str:
        mode = str(value).strip() if value is not None else "Off"
        return mode if mode in cls.V060_AA_MODES else "Off"

    @classmethod
    def _v060_resolution(cls, value: Any) -> str:
        raw = str(value).strip() if value is not None else cls.V060_BUDGET_RESOLUTION
        raw = raw.replace("\u8113", "x").replace("\ufffd", "x").replace("×", "x")
        parts = raw.lower().replace("×", "x").split("x")
        if len(parts) == 2 and all(part.isdigit() for part in parts):
            width, height = (int(part) for part in parts)
            if 1 <= width <= 16384 and 1 <= height <= 16384:
                return f"{width}×{height}"
        return cls.V060_BUDGET_RESOLUTION

    @staticmethod
    def _telemetry_bool(value: Any) -> bool:
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on", "active", "enabled"}
        if isinstance(value, (int, float)):
            try:
                return math.isfinite(float(value)) and value != 0
            except (TypeError, ValueError, OverflowError):
                return False
        return bool(value)

    def __init__(self, bridge: Any = None, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self.telemetry_charts = QtRenderTelemetryCharts(self) if QtRenderTelemetryCharts is not None else None
        self._optional_tab_hosts: Dict[str, QWidget] = {}
        self._optional_tab_widgets: Dict[str, QWidget] = {}
        self.history = deque(maxlen=60)
        self.sliders: Dict[str, QSlider] = {}
        self.values: Dict[str, float] = dict(self.DEFAULTS)
        self._pending: Dict[str, float] = {}
        self.advanced_values: Dict[str, Any] = dict(self.V050_DEFAULTS)
        self.advanced_sliders: Dict[str, QSlider] = {}
        self.takeover_mode = 0
        self.split_compare_x = 0.5
        self.intz_depth_capture = False
        self.day_night_enabled = True
        self.day_night_time = 12.0
        self.day_night_fog_density = 0.18
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._flush_params)

        root = QVBoxLayout(self)
        group = QGroupBox("瀹炴椂鐢昏川璋冨弬 (15679 鑺傛祦鎺ㄩ€?")
        form = QFormLayout(group)
        for key, (lo, hi) in self._RANGES.items():
            s = QSlider()
            s.setOrientation(Qt.Orientation.Horizontal)
            s.setRange(lo, hi)
            s.setValue(self._slider_value(round(self._finite_float(self.DEFAULTS.get(key, 1.0), 1.0, lo=-1e6, hi=1e6) * 100.0), lo, hi))
            s.valueChanged.connect(lambda v, k=key: self._changed(k, v))
            self.sliders[key] = s
            form.addRow(QLabel(key), s)

        row = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.addItems(list(self.PRESETS.keys()))
        self.preset.currentTextChanged.connect(self.apply_preset)
        reset = QPushButton("閲嶇疆榛樿")
        reset.clicked.connect(lambda: self.apply_preset("\u6807\u51c6", force_send=True))
        row.addWidget(self.preset)
        row.addWidget(reset)

        root.addWidget(group)
        root.addLayout(row)
        tabs = QTabWidget()
        self.tabs = tabs
        overview_tab = QWidget()
        overview_layout = QVBoxLayout(overview_tab)
        if self.telemetry_charts is not None:
            overview_layout.addWidget(self.telemetry_charts)
        else:
            overview_layout.addWidget(QLabel("Render telemetry charts unavailable"))
        tabs.addTab(overview_tab, "Telemetry / Overview")
        pipeline_tab = QWidget()
        pipeline_layout = QVBoxLayout(pipeline_tab)
        takeover_group = QGroupBox("Pipeline and split controls")
        takeover_form = QFormLayout(takeover_group)
        self.takeover_combo = QComboBox()
        self.takeover_combo.addItems(("Mode 0 鍘熺増", "Mode 1 澧炲己", "Mode 2 Plan B HDR"))
        self.takeover_combo.currentIndexChanged.connect(self._takeover_changed)
        takeover_form.addRow(QLabel("鎺ョ妯″紡"), self.takeover_combo)
        self.split_slider = QSlider(Qt.Orientation.Horizontal)
        self.split_slider.setRange(0, 100)
        self.split_slider.setValue(50)
        self.split_slider.valueChanged.connect(self._split_changed)
        takeover_form.addRow(QLabel("50/50 鍒嗗睆浣嶇疆"), self.split_slider)
        self.intz_check = QCheckBox("Enable INTZ scene depth")
        self.intz_check.toggled.connect(self._intz_changed)
        takeover_form.addRow(self.intz_check)
        pipeline_layout.addWidget(takeover_group)

        v050_group = QGroupBox("Plan B v0.5.0 next-generation lighting")
        v050_form = QFormLayout(v050_group)
        self._add_advanced_slider(v050_form, "bloom_levels", "Dual-Kawase Bloom 绾ф暟", 1, 4, 1.0)
        self._add_advanced_slider(v050_form, "bloom_radius", "Bloom radius", 25, 300, 100.0)
        self._add_advanced_slider(v050_form, "ssao_strength", "SSAO strength", 0, 200, 100.0)
        self._add_advanced_slider(v050_form, "cas_sharpness", "FidelityFX CAS sharpness", 0, 100, 100.0)
        self.lut_combo = QComboBox()
        self.lut_combo.addItems(self.LUT_PRESETS)
        self.lut_combo.currentIndexChanged.connect(lambda i: self._advanced_changed("lut_preset", i))
        v050_form.addRow(QLabel("3D LUT preset"), self.lut_combo)
        self._add_advanced_slider(v050_form, "lut_strength", "LUT strength", 0, 100, 100.0)
        for key, label in (("bloom_karis_enable", "Karis bloom"), ("ssao_enable", "SSAO depth"), ("water_enhance_enable", "Water enhance"), ("terrain_2stage_enable", "Two-stage terrain"), ("height_fog_enable", "Height fog"), ("distortion_enable", "Distortion")):
            checkbox = QCheckBox(label)
            checkbox.setChecked(bool(self.advanced_values[key]))
            checkbox.toggled.connect(lambda value, k=key: self._advanced_changed(k, value))
            setattr(self, f"{key}_check", checkbox)
            v050_form.addRow(checkbox)
        pipeline_layout.addWidget(v050_group)

        day_group = QGroupBox("24h day and night")
        day_form = QFormLayout(day_group)
        self.day_enabled_check = QCheckBox("Enable day/night and fog")
        self.day_enabled_check.setChecked(True)
        self.day_enabled_check.toggled.connect(self._day_night_changed)
        day_form.addRow(self.day_enabled_check)
        self.day_time_slider = QSlider(Qt.Orientation.Horizontal)
        self.day_time_slider.setRange(0, 2400)
        self.day_time_slider.setValue(1200)
        self.day_time_slider.valueChanged.connect(self._day_night_changed)
        day_form.addRow(QLabel("鏃堕棿 (灏忔椂)"), self.day_time_slider)
        self.day_fog_slider = QSlider(Qt.Orientation.Horizontal)
        self.day_fog_slider.setRange(0, 100)
        self.day_fog_slider.setValue(18)
        self.day_fog_slider.valueChanged.connect(self._day_night_changed)
        day_form.addRow(QLabel("Fog density"), self.day_fog_slider)
        pipeline_layout.addWidget(day_group)
        pipeline_layout.addStretch(1)
        tabs.addTab(pipeline_tab, "Plan B v0.5.0")

        vfx_tab = QWidget()
        vfx_layout = QVBoxLayout(vfx_tab)
        vfx_group = QGroupBox("VFX v2 quick tests")
        vfx_form = QFormLayout(vfx_group)
        for preset_name in self.VFX_PRESETS:
            button = QPushButton(preset_name)
            button.clicked.connect(lambda _checked=False, p=preset_name: self.trigger_vfx_test(p))
            vfx_form.addRow(button)
        clear_button = QPushButton("涓€閿竻绌?VFX")
        clear_button.clicked.connect(lambda: self.trigger_vfx_test("clear_all"))
        vfx_form.addRow(clear_button)
        vfx_layout.addWidget(vfx_group)
        vfx_layout.addStretch(1)
        tabs.addTab(vfx_tab, "VFX v2")
        self._add_optional_tabs(tabs)
        tabs.currentChanged.connect(self._ensure_optional_tab)
        root.addWidget(tabs)
        self.metrics = QLabel("Profiler waiting for data")
        self.metrics.setTextFormat(Qt.PlainText)
        self.metrics.setMinimumHeight(152)
        self._last_va_severity: int | None = None
        root.addWidget(self.metrics)
        audit_row = QHBoxLayout()
        import_button = QPushButton("Import telemetry report")
        import_button.clicked.connect(self._choose_telemetry_import)
        export_json_button = QPushButton("Export audit JSON")
        export_json_button.clicked.connect(self._choose_audit_json_export)
        export_markdown_button = QPushButton("Export audit Markdown")
        export_markdown_button.clicked.connect(self._choose_audit_markdown_export)
        audit_row.addWidget(import_button)
        audit_row.addWidget(export_json_button)
        audit_row.addWidget(export_markdown_button)
        root.addLayout(audit_row)

    def _add_advanced_slider(self, form: QFormLayout, key: str, label: str, lo: int, hi: int, scale: float) -> None:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(lo, hi)
        safe_scale = self._finite_float(scale, 1.0, lo=1e-6, hi=1e6)
        value = self._finite_float(self.advanced_values.get(key, lo / safe_scale), lo / safe_scale, lo=-1e9, hi=1e9)
        slider.setValue(self._slider_value(round(value * safe_scale), lo, hi))
        slider.valueChanged.connect(lambda raw, k=key, s=safe_scale: self._advanced_changed(k, self._finite_float(raw, 0.0) / s))
        self.advanced_sliders[key] = slider
        form.addRow(QLabel(label), slider)

    def _add_optional_tabs(self, tabs: QTabWidget) -> None:
        for key, title in (("lut_editor", "3D LUT 工坊"), ("vfx_composer", "VFX 编排器")):
            host = QWidget()
            layout = QVBoxLayout(host)
            layout.addWidget(QLabel("Select this tab to load the optional editor."))
            self._optional_tab_hosts[key] = host
            tabs.addTab(host, title)
        modern_host = QWidget()
        modern_layout = QVBoxLayout(modern_host)
        modern_layout.addWidget(QLabel("Select this tab to load the next-generation LookDev tools."))
        self._optional_tab_hosts["modern_lookdev"] = modern_host
        tabs.addTab(modern_host, "Next-gen LookDev")

    def _construct_optional_widget(self, widget_type: Any, host: QWidget, bridge: Any = None) -> Optional[QWidget]:
        active_bridge = self.bridge if bridge is None else bridge
        attempts = (
            ((active_bridge, host), {}),
            ((), {"bridge": active_bridge, "parent": host}),
            ((active_bridge,), {}),
            ((host,), {}),
            ((), {"parent": host}),
            ((), {}),
        )
        for args, kwargs in attempts:
            try:
                widget = widget_type(*args, **kwargs)
            except TypeError:
                continue
            except Exception:
                return None
            if isinstance(widget, QWidget):
                return widget
        return None

    def _ensure_optional_tab(self, index: int) -> None:
        if not hasattr(self, "tabs"):
            return
        for key, module_name, class_name in (
            ("lut_editor", "lut_editor_widget", "QtLutEditorWidget"),
            ("vfx_composer", "vfx_composer_widget", "QtVfxComposerWidget"),
            ("modern_lookdev", "modern_lookdev_panel", "QtModernLookdevPanel"),
        ):
            host = self._optional_tab_hosts.get(key)
            if host is None or self.tabs.indexOf(host) != index or key in self._optional_tab_widgets:
                continue
            module = None
            try:
                if __package__:
                    module = importlib.import_module(f".{module_name}", __package__)
                else:
                    module = importlib.import_module(module_name)
            except ImportError:
                try:
                    module = importlib.import_module(module_name)
                except ImportError:
                    module = None
            if module is None:
                return
            widget_type = getattr(module, class_name, None)
            active_bridge = _LookdevBridgeAdapter(self)
            widget = self._construct_optional_widget(widget_type, host, bridge=active_bridge) if widget_type is not None else None
            if widget is None:
                return
            layout = host.layout()
            if layout is not None:
                while layout.count():
                    item = layout.takeAt(0)
                    old = item.widget()
                    if old is not None:
                        old.deleteLater()
                layout.addWidget(widget)
                if key == "modern_lookdev":
                    layout.addWidget(self._build_lookdev_tools())
            self._optional_tab_widgets[key] = widget
            if key == "modern_lookdev":
                widget.config_applied.connect(self._on_lookdev_config_applied)
                widget.split_compare_changed.connect(self._on_lookdev_split_compare_changed)

    def _build_lookdev_tools(self) -> QWidget:
        tools = QGroupBox("PBR 鐑樼剻涓庡奖闄㈢骇澶ф嫑 VFX")
        layout = QVBoxLayout(tools)
        self.pbr_bake_button = QPushButton("Bake PBR material")
        self.pbr_bake_button.clicked.connect(self.bake_pbr_texture)
        layout.addWidget(self.pbr_bake_button)
        row = QHBoxLayout()
        self.ultimate_vfx_combo = QComboBox()
        names = self._ultimate_vfx_names()
        self.ultimate_vfx_combo.addItems(names)
        self.vfx_preview_button = QPushButton("Preview VFX")
        self.vfx_preview_button.clicked.connect(lambda: self.preview_vfx_pack(self.ultimate_vfx_combo.currentText()))
        self.vfx_export_button = QPushButton("瀵煎嚭澶ф嫑 JSON")
        self.vfx_export_button.clicked.connect(lambda: self.export_vfx_pack(self.ultimate_vfx_combo.currentText()))
        row.addWidget(self.ultimate_vfx_combo, 1)
        row.addWidget(self.vfx_preview_button)
        row.addWidget(self.vfx_export_button)
        layout.addLayout(row)
        self.lookdev_status = QLabel("LookDev 宸ュ叿灏辩华")
        self.lookdev_status.setWordWrap(True)
        layout.addWidget(self.lookdev_status)
        return tools

    @staticmethod
    def _ultimate_vfx_names() -> list[str]:
        try:
            from ..core.vfx_ultimate_pack import list_vfx_blueprints
        except ImportError:
            try:
                from war3py_studio.core.vfx_ultimate_pack import list_vfx_blueprints
            except ImportError:
                return []
        try:
            return [str(name) for name in list_vfx_blueprints()]
        except Exception:
            return []

    def _send_named_command(self, command: str, payload: Dict[str, Any]) -> bool:
        """Send a named command while supporting one- and two-argument bridges."""
        if not self.bridge or not isinstance(payload, dict):
            return False
        if hasattr(self.bridge, "connected") and not bool(getattr(self.bridge, "connected")):
            self.bridge_status.emit("War3 bridge connected")
            return False
        for name in ("send_command", "send_json", "send"):
            fn = getattr(self.bridge, name, None)
            if not callable(fn):
                continue
            try:
                if name == "send_command":
                    try:
                        fn(command, dict(payload))
                    except TypeError:
                        fn({"type": command, **dict(payload)})
                else:
                    fn({"type": command, **dict(payload)})
                return True
            except Exception:
                continue
        return False

    def _on_lookdev_config_applied(self, config: Dict[str, Any]) -> None:
        self.lookdev_config_applied.emit(dict(config))

    def _on_lookdev_split_compare_changed(self, value: float) -> None:
        self.split_compare_x = self._finite_float(value, self.split_compare_x, lo=0.0, hi=1.0)
        self.lookdev_split_compare_changed.emit(self.split_compare_x)

    def bake_pbr_texture(
        self,
        rgba: Optional[bytes] = None,
        width: int = 1,
        height: int = 1,
        config: Any = None,
    ) -> Any:
        """Bake a diffuse RGBA buffer and announce the result to the live bridge."""
        try:
            from ..core.pbr_texture_baker import PbrBakeConfig, bake_pbr_from_rgba
        except ImportError:
            from war3py_studio.core.pbr_texture_baker import PbrBakeConfig, bake_pbr_from_rgba
        if rgba is None:
            rgba = bytes((128, 128, 128, 255)) * (int(width) * int(height))
        bake_config = config if config is not None else PbrBakeConfig()
        result = bake_pbr_from_rgba(rgba, int(width), int(height), bake_config)
        self.last_pbr_bake_result = result
        self._send_named_command("render.pbr_bake_completed", {
            "width": result.width,
            "height": result.height,
            "mean_roughness": result.mean_roughness,
            "mean_ao": result.mean_ao,
        })
        if hasattr(self, "lookdev_status"):
            self.lookdev_status.setText(f"PBR 鐑樼剻瀹屾垚 {result.width}x{result.height}")
        return result

    bake_pbr = bake_pbr_texture

    def preview_vfx_pack(self, name: str) -> Dict[str, Any]:
        try:
            from ..core.vfx_ultimate_pack import get_vfx_blueprint
        except ImportError:
            from war3py_studio.core.vfx_ultimate_pack import get_vfx_blueprint
        blueprint = get_vfx_blueprint(str(name))
        self.last_vfx_preview = blueprint
        self._send_named_command("vfx.ultimate_preview", {"name": str(name), "blueprint": blueprint})
        if hasattr(self, "lookdev_status"):
            self.lookdev_status.setText(f"宸查瑙?{name}")
        return blueprint

    def export_vfx_pack(self, name: str, destination: Optional[str] = None) -> str:
        try:
            from ..core.vfx_ultimate_pack import export_vfx_blueprint_json, get_vfx_blueprint
        except ImportError:
            from war3py_studio.core.vfx_ultimate_pack import export_vfx_blueprint_json, get_vfx_blueprint
        blueprint = get_vfx_blueprint(str(name))
        payload = export_vfx_blueprint_json(blueprint)
        if destination:
            Path(destination).write_text(payload, encoding="utf-8", newline="\n")
        self.last_vfx_export = payload
        self._send_named_command("vfx.ultimate_export", {"name": str(name), "json": payload})
        if hasattr(self, "lookdev_status"):
            self.lookdev_status.setText(f"宸插鍑?{name}")
        return payload

    export_vfx_ultimate = export_vfx_pack

    def _send_command(self, payload: Dict[str, Any]) -> bool:
        if not self.bridge or not isinstance(payload, dict):
            return False
        for name in ("send_command", "send_json", "send"):
            fn = getattr(self.bridge, name, None)
            if not callable(fn):
                continue
            try:
                fn(payload)
                return True
            except TypeError:
                try:
                    fn(payload.get("type", ""), payload)
                    return True
                except Exception:
                    continue
            except Exception:
                continue
        return False

    def _takeover_changed(self, mode: int) -> None:
        self.takeover_mode = self._slider_value(mode, 0, 2)
        self._send_command({
            "type": "takeover_mode_set",
            "mode": self.takeover_mode,
            "split_compare_x": self.split_compare_x,
            "intz_depth_capture": bool(self.intz_depth_capture),
        })

    def _split_changed(self, raw: int) -> None:
        self.split_compare_x = self._finite_float(self._int32(raw), 0.0, lo=0.0, hi=100.0) / 100.0
        self._takeover_changed(self.takeover_mode)

    def _intz_changed(self, enabled: bool) -> None:
        self.intz_depth_capture = bool(enabled)
        self._takeover_changed(self.takeover_mode)

    def _advanced_changed(self, key: str, value: Any) -> None:
        if key in {"bloom_levels", "lut_preset"}:
            value = self._int32(value)
        elif key.endswith("_enable"):
            value = bool(value)
        else:
            value = self._finite_float(value, 0.0)
        self.advanced_values[key] = value
        self._send_command({"type": "v050_render_config_set", "config": self._v050_payload()})

    def _v050_payload(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {}
        for key, default in self.V050_DEFAULTS.items():
            raw = self.advanced_values.get(key, default)
            if isinstance(default, bool):
                payload[key] = bool(raw)
            elif key in {"bloom_levels", "lut_preset"}:
                payload[key] = self._int32(raw, int(default), lo=1 if key == "bloom_levels" else 0, hi=4 if key == "bloom_levels" else len(self.LUT_PRESETS) - 1)
            else:
                ranges = {
                    "bloom_radius": (0.25, 3.0), "ssao_strength": (0.0, 2.0), "ssao_radius": (4.0, 160.0),
                    "ssao_bias": (0.0001, 0.05), "cas_sharpness": (0.0, 1.0), "lut_strength": (0.0, 1.0),
                    "height_fog_base_z": QtRenderProfilerPanel.HEIGHT_FOG_BASE_Z_RANGE, "height_fog_density": (0.0, 1.0),
                }
                lo, hi = ranges.get(key, (-1e9, 1e9))
                payload[key] = self._finite_float(raw, float(default), lo=lo, hi=hi)
        payload["struct_size"] = self._int32(68, lo=0, hi=self._INT32_MAX)
        return payload

    def _day_night_changed(self, *_args: Any) -> None:
        if hasattr(self, "day_enabled_check"):
            self.day_night_enabled = bool(self.day_enabled_check.isChecked())
        if hasattr(self, "day_time_slider"):
            self.day_night_time = self._finite_float(self._int32(self.day_time_slider.value()), 0.0, lo=0.0, hi=2400.0) / 100.0
        if hasattr(self, "day_fog_slider"):
            self.day_night_fog_density = self._finite_float(self._int32(self.day_fog_slider.value()), 0.0, lo=0.0, hi=100.0) / 100.0
        self._send_command({
            "type": "day_night_set",
            "enabled": self.day_night_enabled,
            "time_of_day": self.day_night_time,
            "fog_density": self.day_night_fog_density,
        })

    def trigger_vfx_test(self, preset: str) -> bool:
        if preset != "clear_all" and preset not in self.VFX_PRESETS:
            return False
        return self._send_command({"type": "vfx_test_trigger", "preset": str(preset)})

    def export_render_preset_dict(self) -> Dict[str, Any]:
        result = {
            "version": "1.7.0",
            "base": dict(self.values),
            "v050": dict(self._v050_payload()),
            "takeover": {
                "mode": int(self.takeover_mode),
                "split_compare_x": float(self.split_compare_x),
                "intz_depth_capture": bool(self.intz_depth_capture),
            },
            "day_night": {
                "enabled": bool(self.day_night_enabled),
                "time_of_day": float(self.day_night_time),
                "fog_density": float(self.day_night_fog_density),
            },
        }
        modern = self._optional_tab_widgets.get("modern_lookdev")
        if modern is not None and hasattr(modern, "export_config"):
            result["modern_lookdev"] = modern.export_config()
        return result

    def save_render_preset_json(self, path: str) -> bool:
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(self.export_render_preset_dict(), handle, ensure_ascii=False, allow_nan=False, indent=2)
            return True
        except (OSError, TypeError, ValueError):
            return False

    @staticmethod
    def _sanitize_loaded_preset(data: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(data, dict):
            return None
        base = data.get("base")
        v050 = data.get("v050")
        takeover = data.get("takeover")
        day = data.get("day_night")
        if not all(isinstance(item, dict) for item in (base, v050, takeover, day)):
            return None
        modern = data.get("modern_lookdev")
        if modern is not None and not isinstance(modern, dict):
            return None
        clean_base: Dict[str, float] = {}
        for key, (lo, hi) in QtRenderProfilerPanel._RANGES.items():
            raw = base.get(key, QtRenderProfilerPanel.DEFAULTS[key])
            if isinstance(raw, bool):
                return None
            try:
                numeric = float(raw)
            except (TypeError, ValueError, OverflowError):
                return None
            if not math.isfinite(numeric):
                return None
            value = QtRenderProfilerPanel._finite_float(numeric, float(QtRenderProfilerPanel.DEFAULTS[key]), lo=lo / 100.0, hi=hi / 100.0)
            clean_base[key] = value
        clean_v050 = dict(QtRenderProfilerPanel.V050_DEFAULTS)
        for key, default in clean_v050.items():
            if key not in v050:
                continue
            raw = v050[key]
            if isinstance(default, bool):
                if not isinstance(raw, bool):
                    return None
                clean_v050[key] = raw
            elif key in {"bloom_levels", "lut_preset"}:
                if isinstance(raw, bool) or not isinstance(raw, int):
                    return None
                clean_v050[key] = QtRenderProfilerPanel._int32(raw, int(default), lo=1 if key == "bloom_levels" else 0, hi=4 if key == "bloom_levels" else len(QtRenderProfilerPanel.LUT_PRESETS) - 1)
            else:
                try:
                    numeric = float(raw)
                except (TypeError, ValueError, OverflowError):
                    return None
                if not math.isfinite(numeric):
                    return None
                ranges = {
                    "bloom_radius": (0.25, 3.0), "ssao_strength": (0.0, 2.0), "ssao_radius": (4.0, 160.0),
                    "ssao_bias": (0.0001, 0.05), "cas_sharpness": (0.0, 1.0), "lut_strength": (0.0, 1.0),
                    "height_fog_base_z": QtRenderProfilerPanel.HEIGHT_FOG_BASE_Z_RANGE, "height_fog_density": (0.0, 1.0),
                }
                lo, hi = ranges.get(key, (-1e9, 1e9))
                clean_v050[key] = QtRenderProfilerPanel._finite_float(numeric, float(default), lo=lo, hi=hi)
        mode = takeover.get("mode")
        if isinstance(mode, bool) or not isinstance(mode, int) or mode not in (0, 1, 2):
            return None
        split = takeover.get("split_compare_x", 0.5)
        if isinstance(split, bool):
            return None
        try:
            split = float(split)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(split):
            return None
        split = QtRenderProfilerPanel._finite_float(split, 0.5, lo=0.0, hi=1.0)
        intz = takeover.get("intz_depth_capture", False)
        if not isinstance(intz, bool):
            return None
        enabled = day.get("enabled", True)
        if not isinstance(enabled, bool):
            return None
        try:
            tod = float(day.get("time_of_day", 12.0))
            fog = float(day.get("fog_density", 0.18))
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(tod) or not math.isfinite(fog):
            return None
        tod = QtRenderProfilerPanel._finite_float(tod, 12.0, lo=0.0, hi=24.0)
        fog = QtRenderProfilerPanel._finite_float(fog, 0.18, lo=0.0, hi=1.0)
        result = {
            "base": clean_base, "v050": clean_v050,
            "takeover": {"mode": mode, "split_compare_x": max(0.0, min(1.0, split)), "intz_depth_capture": intz},
            "day_night": {"enabled": enabled, "time_of_day": max(0.0, min(24.0, tod)), "fog_density": max(0.0, min(1.0, fog))},
        }
        if modern is not None:
            result["modern_lookdev"] = modern
        return result

    def load_render_preset_json(self, path: str) -> bool:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return False
        clean = self._sanitize_loaded_preset(data)
        if clean is None:
            return False
        modern = self._optional_tab_widgets.get("modern_lookdev")
        if modern is not None and "modern_lookdev" in clean and hasattr(modern, "load_config"):
            try:
                modern.load_config(clean["modern_lookdev"])
            except (TypeError, ValueError, KeyError):
                return False
        self.values = dict(clean["base"])
        self.advanced_values = dict(clean["v050"])
        self.takeover_mode = clean["takeover"]["mode"]
        self.split_compare_x = clean["takeover"]["split_compare_x"]
        self.intz_depth_capture = clean["takeover"]["intz_depth_capture"]
        self.day_night_enabled = clean["day_night"]["enabled"]
        self.day_night_time = clean["day_night"]["time_of_day"]
        self.day_night_fog_density = clean["day_night"]["fog_density"]
        sliders = getattr(self, "sliders", None)
        if not isinstance(sliders, dict):
            sliders = {}
        for key, value in self.values.items():
            slider = sliders.get(key)
            if slider is not None:
                slider.blockSignals(True)
                lo, hi = self._RANGES.get(key, (self._INT32_MIN, self._INT32_MAX))
                slider.setValue(self._slider_value(round(self._finite_float(value, 0.0) * 100.0), lo, hi))
                slider.blockSignals(False)
        advanced_sliders = getattr(self, "advanced_sliders", None)
        if not isinstance(advanced_sliders, dict):
            advanced_sliders = {}
        for key, slider in advanced_sliders.items():
            scale = 1.0 if key == "bloom_levels" else 100.0
            slider.blockSignals(True)
            lo = slider.minimum() if hasattr(slider, "minimum") else self._INT32_MIN
            hi = slider.maximum() if hasattr(slider, "maximum") else self._INT32_MAX
            slider.setValue(self._slider_value(round(self._finite_float(self.advanced_values[key], 0.0) * scale), lo, hi))
            slider.blockSignals(False)
        lut_combo = getattr(self, "lut_combo", None)
        if not hasattr(lut_combo, "blockSignals"):
            lut_combo = None
        if lut_combo is not None:
            lut_combo.blockSignals(True)
            lut_combo.setCurrentIndex(int(self.advanced_values.get("lut_preset", 0)))
            lut_combo.blockSignals(False)
        for key in ("bloom_karis_enable", "ssao_enable", "water_enhance_enable", "terrain_2stage_enable", "height_fog_enable", "distortion_enable"):
            checkbox = getattr(self, f"{key}_check", None)
            if not hasattr(checkbox, "blockSignals"):
                checkbox = None
            if checkbox is not None:
                checkbox.blockSignals(True)
                checkbox.setChecked(bool(self.advanced_values.get(key)))
                checkbox.blockSignals(False)
        takeover_combo = getattr(self, "takeover_combo", None)
        if not hasattr(takeover_combo, "blockSignals"):
            takeover_combo = None
        if takeover_combo is not None:
            takeover_combo.blockSignals(True)
            takeover_combo.setCurrentIndex(int(self.takeover_mode))
            takeover_combo.blockSignals(False)
        split_slider = getattr(self, "split_slider", None)
        if not hasattr(split_slider, "blockSignals"):
            split_slider = None
        if split_slider is not None:
            split_slider.blockSignals(True)
            split_slider.setValue(self._slider_value(round(self._finite_float(self.split_compare_x, 0.5, lo=0.0, hi=1.0) * 100.0), 0, 100))
            split_slider.blockSignals(False)
        intz_check = getattr(self, "intz_check", None)
        if not hasattr(intz_check, "blockSignals"):
            intz_check = None
        if intz_check is not None:
            intz_check.blockSignals(True)
            intz_check.setChecked(bool(self.intz_depth_capture))
            intz_check.blockSignals(False)
        day_enabled_check = getattr(self, "day_enabled_check", None)
        if not hasattr(day_enabled_check, "blockSignals"):
            day_enabled_check = None
        if day_enabled_check is not None:
            day_enabled_check.blockSignals(True)
            day_enabled_check.setChecked(bool(self.day_night_enabled))
            day_enabled_check.blockSignals(False)
        day_time_slider = getattr(self, "day_time_slider", None)
        if not hasattr(day_time_slider, "blockSignals"):
            day_time_slider = None
        if day_time_slider is not None:
            day_time_slider.blockSignals(True)
            day_time_slider.setValue(self._slider_value(round(self._finite_float(self.day_night_time, 12.0, lo=0.0, hi=24.0) * 100.0), 0, 2400))
            day_time_slider.blockSignals(False)
        day_fog_slider = getattr(self, "day_fog_slider", None)
        if not hasattr(day_fog_slider, "blockSignals"):
            day_fog_slider = None
        if day_fog_slider is not None:
            day_fog_slider.blockSignals(True)
            day_fog_slider.setValue(self._slider_value(round(self._finite_float(self.day_night_fog_density, 0.18, lo=0.0, hi=1.0) * 100.0), 0, 100))
            day_fog_slider.blockSignals(False)
        self._timer.stop()
        self._pending.update(self.values)
        self._flush_params()
        self._send_command({"type": "takeover_mode_set", **clean["takeover"]})
        self._send_command({"type": "v050_render_config_set", "config": self._v050_payload()})
        self._send_command({"type": "day_night_set", **clean["day_night"]})
        return True

    def stop_timers(self) -> None:
        self._timer.stop()
        self._pending.clear()

    def _changed(self, key: str, raw: int) -> None:
        lo, hi = self._RANGES.get(key, (self._INT32_MIN, self._INT32_MAX))
        value = round(self._finite_float(self._slider_value(raw, lo, hi), 0.0, lo=float(lo), hi=float(hi)) / 100.0, 4)
        self.values[key] = value
        self._pending[key] = value
        # True 40ms throttle (25Hz continuous live streaming while dragging)
        if not self._timer.isActive():
            self._timer.start()

    def _flush_params(self) -> None:
        pending, self._pending = self._pending, {}
        if not pending:
            return
        if self.bridge and hasattr(self.bridge, "send_render_params_batch"):
            self.bridge.send_render_params_batch(pending)
        elif self.bridge and hasattr(self.bridge, "send_render_param"):
            for key, value in pending.items():
                self.bridge.send_render_param(key, value)

    def apply_preset(self, name: str, *, force_send: bool = False) -> None:
        preset = self.PRESETS.get(name, self.DEFAULTS)
        if self.preset.currentText() != name and name in self.PRESETS:
            self.preset.blockSignals(True)
            self.preset.setCurrentText(name)
            self.preset.blockSignals(False)
        for key, value in preset.items():
            if key in self.sliders:
                lo, hi = self._RANGES.get(key, (self._INT32_MIN, self._INT32_MAX))
                target = self._slider_value(round(self._finite_float(value, 0.0) * 100.0), lo, hi)
                if self.sliders[key].value() != target:
                    self.sliders[key].setValue(target)
                elif force_send:
                    self._changed(key, target)

    @staticmethod
    def _num(sample: Dict[str, Any], key: str, default: float = 0.0, *, lo: float = 0.0, hi: float = 1e9) -> float:
        return QtRenderProfilerPanel._finite_float(sample.get(key, default), default, lo=lo, hi=hi)

    @classmethod
    def _extract_nested_pass_timings(cls, value: Any, depth: int = 0) -> Any:
        if depth > 8 or value is None:
            return None
        if isinstance(value, str):
            try:
                parsed = json.loads(value[:65536])
            except (TypeError, ValueError, json.JSONDecodeError):
                return None
            return cls._extract_nested_pass_timings(parsed, depth + 1)
        if isinstance(value, dict):
            for key in ("pass_timings_us", "pass_timings", "gpu_pass_timings", "gpu_pass_us"):
                if key in value:
                    candidate = value[key]
                    if isinstance(candidate, (dict, list, tuple, str)) and candidate:
                        return candidate
            legacy_keys = getattr(QtRenderTelemetryCharts, "PASS_TIMING_KEYS", ("stage1", "csm", "grass", "ssao", "ssr", "volumetric", "vfx", "bloom", "resolve", "aa"))
            v2_keys = getattr(QtRenderTelemetryCharts, "X64_PASS_TIMING_KEYS", cls.X64_PASS_TIMING_KEYS)
            pass_keys = tuple(legacy_keys) + tuple(v2_keys)
            if any(key in value for key in pass_keys):
                return {key: value[key] for key in pass_keys if key in value}
            canonical_v2 = getattr(QtRenderTelemetryCharts, "_canonical_v2_pass_key", None)
            if callable(canonical_v2):
                direct_v2 = {key: child for key, child in value.items() if canonical_v2(key) is not None}
                if direct_v2:
                    return direct_v2
            for child in value.values():
                found = cls._extract_nested_pass_timings(child, depth + 1)
                if found is not None:
                    return found
        elif isinstance(value, (list, tuple)):
            for child in value:
                found = cls._extract_nested_pass_timings(child, depth + 1)
                if found is not None:
                    return found
        return None

    @classmethod
    def _flatten_telemetry_sample(cls, sample: Dict[str, Any]) -> Dict[str, Any]:
        result = dict(sample)
        for key in ("telemetry", "metrics", "snapshot", "data", "render"):
            child = sample.get(key)
            if isinstance(child, dict):
                for child_key, child_value in child.items():
                    result.setdefault(child_key, child_value)
        nested_timings = cls._extract_nested_pass_timings(sample)
        if nested_timings is not None and "pass_timings_us" not in result:
            result["pass_timings_us"] = nested_timings
        return result

    @classmethod
    def _iter_report_samples(cls, payload: Any, inherited_resolution: Any = None, depth: int = 0):
        if depth > 8:
            return
        if isinstance(payload, list):
            for item in payload:
                yield from cls._iter_report_samples(item, inherited_resolution, depth + 1)
            return
        if not isinstance(payload, dict):
            return
        sample = cls._flatten_telemetry_sample(payload)
        container_keys = {"samples", "frames", "matrix", "resolutions", "reports", "history"}
        has_direct_metric = any(key in payload for key in cls._REPORT_METRIC_KEYS)
        has_flat_metric = any(key in sample for key in cls._REPORT_METRIC_KEYS)
        has_metric = has_direct_metric or (has_flat_metric and not any(key in payload for key in container_keys))
        resolution = sample.get("resolution", sample.get("render_resolution", sample.get("budget_resolution", inherited_resolution)))
        if resolution is None:
            for key in payload:
                if QtRenderTelemetryCharts is not None and QtRenderTelemetryCharts.resolution_label(key) != "unknown":
                    resolution = key
                    break
        if has_metric:
            if resolution is not None:
                sample.setdefault("resolution", resolution)
            yield sample
        for key, value in payload.items():
            if isinstance(value, (dict, list)) and key not in {"telemetry", "metrics", "snapshot", "data", "render"}:
                child_resolution = key if QtRenderTelemetryCharts is not None and QtRenderTelemetryCharts.resolution_label(key) != "unknown" else resolution
                yield from cls._iter_report_samples(value, child_resolution, depth + 1)

    @staticmethod
    def _load_report_source(source: Any) -> Any:
        if isinstance(source, dict) or isinstance(source, list):
            return source
        if isinstance(source, Path):
            source = str(source)
        if isinstance(source, str):
            try:
                path = Path(source)
                if path.exists() and path.is_file():
                    with path.open("r", encoding="utf-8") as handle:
                        return json.load(handle)
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                path = None
            try:
                return json.loads(source)
            except (TypeError, ValueError, json.JSONDecodeError):
                return None
        return None

    def import_telemetry_report(self, source: Any) -> int:
        """Import a report path, JSON string, dict, list, or live snapshot."""
        payload = self._load_report_source(source)
        if payload is None:
            return 0
        samples = list(self._iter_report_samples(payload))
        if not samples and isinstance(payload, dict):
            samples = [self._flatten_telemetry_sample(payload)]
        for sample in samples:
            self.update_profiler(sample)
        self._last_import_source = str(source)[:260]
        return len(samples)

    load_telemetry_report = import_telemetry_report
    import_telemetry_snapshot = import_telemetry_report
    import_live_qa_report = import_telemetry_report
    import_modern_graphics_showcase_report = import_telemetry_report
    import_res_matrix_summary = import_telemetry_report

    def performance_diagnostics(self, sample: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        row = self._flatten_telemetry_sample(sample) if isinstance(sample, dict) else (dict(self.history[-1]) if self.history else {})
        scalar_gpu_us = self._finite_float(row.get("gpu_pass_us", -1.0), -1.0, lo=0.0, hi=10000000.0)
        raw_pass_timings = row.get("pass_timings_us") or self._extract_nested_pass_timings(row)
        if QtRenderTelemetryCharts is not None and raw_pass_timings is not None:
            timing_schema = QtRenderTelemetryCharts.V2_PASS_SCHEMA if QtRenderTelemetryCharts.is_x64_telemetry(row) else QtRenderTelemetryCharts.LEGACY_PASS_SCHEMA
            normalized_pass_timings = QtRenderTelemetryCharts.normalize_pass_timings(raw_pass_timings, timing_schema)
            if scalar_gpu_us < 0.0:
                scalar_gpu_us = self._finite_telemetry_number(normalized_pass_timings.get("total_frame", 0.0), 0.0, hi=10000000.0)
        p50 = self._num(row, "gpu_pass_us_p50", scalar_gpu_us if scalar_gpu_us >= 0.0 else 0.0, hi=10000000.0)
        p95 = self._num(row, "gpu_pass_us_p95", scalar_gpu_us if scalar_gpu_us >= 0.0 else 0.0, hi=10000000.0)
        p99 = self._num(row, "gpu_pass_us_p99", scalar_gpu_us if scalar_gpu_us >= 0.0 else 0.0, hi=10000000.0)
        evictions = self._num(row, "trim_evictions_delta", hi=10000000.0) + self._num(row, "evict_managed_count", hi=10000000.0)
        alerts = []
        if p50 > 3500.0:
            alerts.append("P50 over 3.5 ms budget")
        if p95 > 6500.0:
            alerts.append("P95 over 6.5 ms budget")
        if p99 > 10000.0:
            alerts.append("P99 frame-time spike")
        if evictions > 0.0:
            alerts.append("LRU eviction detected")
        resolution_value = row.get("resolution", row.get("render_resolution", row.get("budget_resolution")))
        if resolution_value is None and "width" in row and "height" in row:
            resolution_value = f"{row.get('width')}x{row.get('height')}"
        resolution = str(resolution_value or "")
        res_label = QtRenderTelemetryCharts.resolution_label(resolution) if QtRenderTelemetryCharts is not None else resolution
        rt_peak = max(self._num(row, key, hi=65536.0) for key in ("rt_peak_mb", "render_target_peak_mb", "vram_peak_mb"))
        vram_used = self._num(row, "vram_mb", hi=65536.0)
        if "vram_mb" not in row:
            for key in ("gpu_memory_mb", "vram_used_mb"):
                if key in row:
                    vram_used = self._num(row, key, hi=65536.0)
                    break
            else:
                vram_used = self._finite_telemetry_number(row.get("vram_bytes", 0.0)) / (1024.0 * 1024.0)
        vram_budget_raw = row.get("vram_budget_mb", row.get("vram_budget_mib"))
        is_x64 = QtRenderTelemetryCharts.is_x64_telemetry(row) if QtRenderTelemetryCharts is not None else False
        if is_x64 and vram_budget_raw is None:
            vram_budget_raw = QtRenderTelemetryCharts.X64_DEFAULT_VRAM_BUDGET_MB
        vram_tier = row.get("active_hw_tier", row.get("quality_tier", row.get("force_hw_tier", row.get("hw_tier", 0))))
        if QtRenderTelemetryCharts is not None:
            vram_info = QtRenderTelemetryCharts.vram_budget_summary(vram_used, vram_tier, vram_budget_raw)
            vram_dashboard = QtRenderTelemetryCharts.vram_budget_dashboard(vram_used, vram_tier, vram_budget_raw)
            vram_redlines = [item["label"] for item in vram_dashboard["redlines"] if item["over"]]
        else:
            vram_info = {"vram_budget_mb": 0.0, "vram_over_budget": False, "vram_alert_level": 0}
            vram_redlines = []
        if vram_redlines:
            alerts.append("VRAM redlines exceeded: " + ", ".join(vram_redlines))
        vram_budget = float(vram_info["vram_budget_mb"])
        if res_label == "1080p" and rt_peak > 0.0 and (rt_peak >= 1024.0 or (vram_budget > 0.0 and rt_peak >= vram_budget * 0.8)):
            alerts.append("1080p RT peak warning")
        frame_ms = self._num(row, "frame_ms", hi=10000.0)
        fps = self._num(row, "fps", hi=10000.0)
        if fps <= 0.0 and frame_ms > 0.0:
            fps = 1000.0 / frame_ms
        fps_budget = self.FPS_BUDGETS.get(res_label, 0.0)
        if fps_budget > 0.0 and fps > 0.0 and fps < fps_budget:
            if res_label == "1080p":
                alerts.append("1080p FPS below 90 budget")
            elif res_label == "4K":
                alerts.append("4K FPS below 60 budget")
            else:
                alerts.append(f"{res_label} FPS below {fps_budget:g} budget")
        timings = row.get("pass_timings_us", {})
        top_pass = None
        if QtRenderTelemetryCharts is not None:
            if not timings:
                timings = row
            flame = QtRenderTelemetryCharts.pass_flame_summary(timings)
            top_pass = flame.get("top_pass")
        severity = 2 if any(any(token in alert for token in ("P95", "LRU", "900p", "1080p", "1440p", "4K")) for alert in alerts) or vram_info["vram_over_budget"] else (1 if alerts else 0)
        return {"severity": severity, "alerts": alerts, "top_pass": top_pass, "sample_count": len(self.history),
                "gpu_pass_us_p50": p50, "gpu_pass_us_p95": p95, "gpu_pass_us_p99": p99, "resolution": res_label,
                "fps": fps,
                "fps_budget_900p": self.FPS_BUDGETS["900p"], "fps_budget_1080p": self.FPS_BUDGETS["1080p"],
                "fps_budget_1440p": self.FPS_BUDGETS["1440p"], "fps_budget_4k": self.FPS_BUDGETS["4K"],
                "fps_budget_900p_ok": fps >= self.FPS_BUDGETS["900p"] if fps > 0.0 else False,
                "fps_budget_1080p_ok": fps >= self.FPS_BUDGETS["1080p"] if fps > 0.0 else False,
                "fps_budget_1440p_ok": fps >= self.FPS_BUDGETS["1440p"] if fps > 0.0 else False,
                "fps_budget_4k_ok": fps >= self.FPS_BUDGETS["4K"] if fps > 0.0 else False,
                "budget_900p_ok": fps >= self.FPS_BUDGETS["900p"] if fps > 0.0 else False,
                "budget_1080p_ok": fps >= self.FPS_BUDGETS["1080p"] if fps > 0.0 else False,
                "budget_1440p_ok": fps >= self.FPS_BUDGETS["1440p"] if fps > 0.0 else False,
                "budget_4k_ok": fps >= self.FPS_BUDGETS["4K"] if fps > 0.0 else False,
                "resolution_budget_alerts": {
                    label: bool(fps > 0.0 and fps < budget)
                    for label, budget in self.FPS_BUDGETS.items()
                },
                "fps_budget_health": {
                    "900p": fps >= self.FPS_BUDGETS["900p"] if fps > 0.0 else False,
                    "1080p": fps >= self.FPS_BUDGETS["1080p"] if fps > 0.0 else False,
                    "1440p": fps >= self.FPS_BUDGETS["1440p"] if fps > 0.0 else False,
                    "4K": fps >= self.FPS_BUDGETS["4K"] if fps > 0.0 else False,
                },
                "frame_budget_ms": 1000.0 / fps_budget if fps_budget > 0.0 else 0.0,
                "frame_budget_ok": frame_ms > 0.0 and fps_budget > 0.0 and frame_ms <= 1000.0 / fps_budget,
                "vram_mb": vram_used, "vram_budget_mb": vram_budget, "is_x64": is_x64,
                "vram_over_budget": bool(vram_info["vram_over_budget"]),
                "vram_alert_level": int(vram_info["vram_alert_level"]), "vram_redlines": vram_redlines}

    def build_performance_audit(self) -> Dict[str, Any]:
        diagnostics = self.performance_diagnostics()
        samples = list(self.history)
        resolution_metrics = QtRenderTelemetryCharts.resolution_metrics(samples) if QtRenderTelemetryCharts is not None else {}
        return {"schema": "studio.render_performance_audit.v1", "sample_count": len(samples),
                "diagnostics": diagnostics, "resolution_metrics": resolution_metrics,
                "latest": dict(samples[-1]) if samples else {}, "samples": samples}

    def export_performance_audit(self, path: str, fmt: Optional[str] = None) -> bool:
        target = Path(path)
        format_name = (fmt or target.suffix.lstrip(".") or "json").lower()
        audit = self.build_performance_audit()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if format_name in {"md", "markdown"}:
                diagnostics = audit["diagnostics"]
                lines = ["# Render Performance Audit", "", f"- Samples: {audit['sample_count']}", f"- Severity: {diagnostics['severity']}",
                         f"- Top pass: {diagnostics.get('top_pass') or 'none'}", "", "## Alerts"]
                lines.extend(f"- {alert}" for alert in diagnostics["alerts"] or ["No active alerts"])
                lines.extend(["", "## Resolution metrics", "", "| Resolution | P50 ms | P95 ms | P99 ms | FPS samples |", "|---|---:|---:|---:|---:|"])
                for label, metrics in audit["resolution_metrics"].items():
                    lines.append(f"| {label} | {metrics['p50_ms']:.3f} | {metrics['p95_ms']:.3f} | {metrics['p99_ms']:.3f} | {len(metrics['fps'])} |")
                target.write_text("\n".join(lines) + "\n", encoding="utf-8")
            else:
                target.write_text(json.dumps(audit, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
            return True
        except (OSError, TypeError, ValueError):
            return False

    def save_performance_audit_json(self, path: str) -> bool:
        return self.export_performance_audit(path, "json")

    def save_performance_audit_markdown(self, path: str) -> bool:
        return self.export_performance_audit(path, "markdown")

    def _choose_telemetry_import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import telemetry report", "", "JSON files (*.json);;All files (*)")
        if path:
            self.import_telemetry_report(path)

    def _choose_audit_json_export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export performance audit", "render_performance_audit.json", "JSON files (*.json)")
        if path:
            self.export_performance_audit(path, "json")

    def _choose_audit_markdown_export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export performance audit", "render_performance_audit.md", "Markdown files (*.md)")
        if path:
            self.export_performance_audit(path, "markdown")

    def update_profiler(self, sample: Dict[str, Any]) -> None:
        if not isinstance(sample, dict):
            return
        sample = self._flatten_telemetry_sample(sample)
        is_x64 = QtRenderTelemetryCharts.is_x64_telemetry(sample) if QtRenderTelemetryCharts is not None else False
        if self.telemetry_charts is not None:
            self.telemetry_charts.push_sample(sample)
        va = self._num(sample, "va_mb", hi=65536.0)
        vram = self._num(sample, "vram_mb", hi=65536.0)
        if "vram_mb" not in sample:
            for key in ("gpu_memory_mb", "vram_used_mb"):
                if key in sample:
                    vram = self._num(sample, key, hi=65536.0)
                    break
            else:
                vram = self._finite_telemetry_number(sample.get("vram_bytes", 0.0)) / (1024.0 * 1024.0)
        frame_ms = self._num(sample, "frame_ms", hi=10000.0)
        fps = self._num(sample, "fps", hi=10000.0)
        scalar_gpu_us = self._finite_float(sample.get("gpu_pass_us", -1.0), -1.0, lo=0.0, hi=1e7)
        if is_x64 and frame_ms <= 0.0 and scalar_gpu_us >= 0.0:
            frame_ms = scalar_gpu_us / 1000.0
        if is_x64 and fps <= 0.0 and frame_ms > 0.0:
            fps = 1000.0 / frame_ms
        draw_calls = int(self._num(sample, "draw_calls", hi=1000000.0))
        handles = int(self._num(sample, "handles", hi=10000000.0))
        audio_voices = int(self._num(sample, "audio_voices", hi=4096.0))
        fpu_drifts = int(self._num(sample, "fpu_drift_count", hi=10000000.0))
        render_mut = int(self._num(sample, "render_mutation_violations", hi=10000000.0))
        va_level = int(self._num(sample, "va_guard_level", hi=3.0))
        low_2gb_free_mb = self._num(sample, "low_2gb_free_mb", hi=65536.0)
        largest_low_free_mb = self._num(sample, "largest_low_free_mb", hi=65536.0)
        va_vault_active_mb = self._num(sample, "va_vault_active_mb", hi=65536.0)
        arena_high2gb = int(self._num(sample, "arena_high2gb_count", hi=10000000.0))
        arena_active_mb = self._num(sample, "arena_active_mb", hi=65536.0)
        arena_peak_mb = self._num(sample, "arena_peak_mb", hi=65536.0)
        trim_exec = int(self._num(sample, "trim_exec_count", hi=10000000.0))
        gpu_p50 = self._num(sample, "gpu_pass_us_p50", scalar_gpu_us if scalar_gpu_us >= 0.0 else 0.0, hi=10000000.0)
        gpu_p95 = self._num(sample, "gpu_pass_us_p95", scalar_gpu_us if scalar_gpu_us >= 0.0 else 0.0, hi=10000000.0)
        gpu_p99 = self._num(sample, "gpu_pass_us_p99", scalar_gpu_us if scalar_gpu_us >= 0.0 else 0.0, hi=10000000.0)
        evict_cnt = int(self._num(sample, "evict_managed_count", hi=10000000.0))
        trim_evictions_delta = int(self._num(sample, "trim_evictions_delta", hi=10000000.0))
        spatial_units = int(self._num(sample, "spatial_units", hi=10000000.0))
        stream_bgm_kb = self._num(sample, "stream_bgm_kb", hi=1048576.0)
        replaced_draws = int(self._num(sample, "replaced_shader_draws", hi=10000000.0))
        short_circuited = int(self._num(sample, "short_circuited_draws", hi=10000000.0))
        split_compare_x = self._num(sample, "split_compare_x", hi=1.0)
        ssao_strength = self._num(sample, "ssao_strength", hi=2.0)
        bloom_levels = int(self._num(sample, "bloom_levels", hi=4.0))
        vfx_active_count = int(self._num(sample, "vfx_active_count", hi=1000000.0))
        auto_point_lights = int(self._num(sample, "auto_point_lights", hi=64.0))
        v060_present = any(key in sample for key in self.V060_TELEMETRY_KEYS + ("taa_history_valid", "budget_within_target"))
        csm_casters_drawn = int(self._num(sample, "csm_casters_drawn", hi=10000000.0))
        csm_shadow_res = int(self._num(sample, "csm_shadow_res", hi=65536.0))
        pbr_cache_hits = int(self._num(sample, "pbr_cache_hits", hi=100000000.0))
        pbr_synthesized_total = int(self._num(sample, "pbr_synthesized_total", hi=100000000.0))
        pbr_gpu_kb = self._num(sample, "pbr_gpu_kb", hi=1048576.0)
        aa_mode = self._v060_aa_mode(sample.get("aa_mode", "Off"))
        taa_history_valid = self._telemetry_bool(sample.get("taa_history_valid", False))
        grass_instances = int(self._num(sample, "grass_instances", hi=100000000.0))
        grass_draw_calls = int(self._num(sample, "grass_draw_calls", hi=10000000.0))
        budget_target_ms = self._num(sample, "budget_target_ms", self.V060_BUDGET_TARGET_MS, hi=1000.0)
        if budget_target_ms <= 0.0:
            budget_target_ms = self.V060_BUDGET_TARGET_MS
        budget_resolution = self._v060_resolution(sample.get("budget_resolution", self.V060_BUDGET_RESOLUTION))
        budget_within_target = frame_ms > 0.0 and frame_ms <= budget_target_ms
        budget_headroom_fps_60 = max(0.0, fps - 60.0)
        budget_headroom_fps_144 = max(0.0, fps - 144.0)
        inferred_depth_real = str(sample.get("depth_format", "")).upper() == "INTZ"
        if sample.get("pass_timings_us"):
            raw_pass_timings = sample.get("pass_timings_us")
        else:
            raw_pass_timings = self._extract_nested_pass_timings(sample)
        if raw_pass_timings is None:
            raw_pass_timings = {}
        if isinstance(raw_pass_timings, str):
            try:
                raw_pass_timings = json.loads(raw_pass_timings[:65536])
            except (TypeError, ValueError, json.JSONDecodeError):
                raw_pass_timings = {}
        if QtRenderTelemetryCharts is not None:
            pass_timings = QtRenderTelemetryCharts.normalize_pass_timings(
                raw_pass_timings if raw_pass_timings else sample,
                QtRenderTelemetryCharts.V2_PASS_SCHEMA if is_x64 else QtRenderTelemetryCharts.LEGACY_PASS_SCHEMA,
            )
            pass_keys = tuple(pass_timings)
        else:
            pass_keys = self.X64_PASS_TIMING_KEYS if is_x64 else ("stage1", "csm", "grass", "ssao", "ssr", "volumetric", "vfx", "bloom", "resolve", "aa")
            pass_timings = {key: self._finite_float(raw_pass_timings.get(key, 0.0), 0.0, lo=0.0, hi=1e7) for key in pass_keys} if isinstance(raw_pass_timings, dict) else {key: 0.0 for key in pass_keys}
        aggregate_gpu_us = scalar_gpu_us if scalar_gpu_us >= 0.0 else self._finite_telemetry_number(pass_timings.get("total_frame", 0.0), 0.0, hi=10000000.0)
        if is_x64 and frame_ms <= 0.0 and aggregate_gpu_us > 0.0:
            frame_ms = aggregate_gpu_us / 1000.0
            if fps <= 0.0:
                fps = 1000.0 / frame_ms
        gpu_p50 = self._num(sample, "gpu_pass_us_p50", aggregate_gpu_us, hi=10000000.0)
        gpu_p95 = self._num(sample, "gpu_pass_us_p95", aggregate_gpu_us, hi=10000000.0)
        gpu_p99 = self._num(sample, "gpu_pass_us_p99", aggregate_gpu_us, hi=10000000.0)
        active_hw_tier = int(self._num(sample, "active_hw_tier", sample.get("quality_tier", sample.get("force_hw_tier", 0)), hi=4.0))
        vram_budget_raw = sample.get("vram_budget_mb", sample.get("vram_budget_mib"))
        if is_x64 and vram_budget_raw is None and QtRenderTelemetryCharts is not None:
            vram_budget_raw = QtRenderTelemetryCharts.X64_DEFAULT_VRAM_BUDGET_MB
        if QtRenderTelemetryCharts is not None:
            vram_info = QtRenderTelemetryCharts.vram_budget_summary(vram, active_hw_tier, vram_budget_raw)
            vram_dashboard = QtRenderTelemetryCharts.vram_budget_dashboard(vram, active_hw_tier, vram_budget_raw)
            vram_redlines = [item["label"] for item in vram_dashboard["redlines"] if item["over"]]
        else:
            vram_info = {"vram_budget_mb": 0.0, "vram_over_budget": False, "vram_alert_level": 0}
            vram_redlines = []
        vram_budget_mb = float(vram_info["vram_budget_mb"])
        p50_alert, p95_alert, eviction_alert = gpu_p50 > 3500.0, gpu_p95 > 6500.0, trim_evictions_delta > 0
        resolution_value = sample.get("resolution", sample.get("render_resolution", sample.get("budget_resolution")))
        if resolution_value is None and "width" in sample and "height" in sample:
            resolution_value = f"{sample.get('width')}x{sample.get('height')}"
        resolution = QtRenderTelemetryCharts.resolution_label(resolution_value or "") if QtRenderTelemetryCharts is not None else str(resolution_value or "")
        cleaned: Dict[str, Any] = {
            "va_mb": va,
            "vram_mb": vram,
            "draw_calls": draw_calls,
            "frame_ms": frame_ms,
            "fps": fps,
            "handles": handles,
            "audio_voices": audio_voices,
            "pass_timings_us": pass_timings,
            "pass_timing_keys": list(pass_keys),
            "pass_schema": QtRenderTelemetryCharts.V2_PASS_SCHEMA if is_x64 and QtRenderTelemetryCharts is not None else (QtRenderTelemetryCharts.LEGACY_PASS_SCHEMA if QtRenderTelemetryCharts is not None else ("x64_v2" if is_x64 else "d3d9_10")),
            "is_x64": is_x64,
            "active_hw_tier": active_hw_tier,
            "vram_budget_mb": vram_budget_mb,
            "vram_over_budget": bool(vram_info["vram_over_budget"]),
            "vram_alert_level": int(vram_info["vram_alert_level"]),
            "vram_redlines": vram_redlines,
            "trim_evictions_delta": trim_evictions_delta,
        }
        if is_x64 or any(key in sample for key in ("gbuffer_4mrt_active", "bypass_mode", "csm_casters", "units_rendered", "lights_active")):
            x64_csm = int(self._num(sample, "csm_casters", self._num(sample, "csm_casters_drawn", 0.0, hi=10000000.0), hi=10000000.0))
            units_rendered = int(self._num(sample, "units_rendered", hi=10000000.0))
            lights_active = int(self._num(sample, "lights_active", hi=10000000.0))
            bypass_mode = int(self._num(sample, "bypass_mode", hi=3.0))
            fps_1080p_ok = fps >= 90.0
            fps_4k_ok = fps >= 60.0
            cleaned.update({
                "vram_bytes": int(self._finite_telemetry_number(sample.get("vram_bytes", 0), 0.0)),
                "gpu_pass_us_p50": gpu_p50,
                "gpu_pass_us_p95": gpu_p95,
                "gpu_pass_us_p99": gpu_p99,
                "gbuffer_4mrt_active": self._telemetry_bool(sample.get("gbuffer_4mrt_active", False)),
                "bypass_mode": bypass_mode,
                "bypass_mode_label": f"Mode {bypass_mode}",
                "csm_casters": x64_csm,
                "csm_casters_drawn": x64_csm,
                "units_rendered": units_rendered,
                "lights_active": lights_active,
                "quality_tier": active_hw_tier,
                "fps_budget_1080p": 90.0,
                "fps_budget_900p": self.FPS_BUDGETS["900p"],
                "fps_budget_1440p": self.FPS_BUDGETS["1440p"],
                "fps_budget_4k": 60.0,
                "fps_budget_900p_ok": fps >= self.FPS_BUDGETS["900p"] if fps > 0.0 else False,
                "fps_budget_1080p_ok": fps_1080p_ok,
                "fps_budget_1440p_ok": fps >= self.FPS_BUDGETS["1440p"] if fps > 0.0 else False,
                "fps_budget_4k_ok": fps_4k_ok,
                "fps_900p_ok": fps >= self.FPS_BUDGETS["900p"] if fps > 0.0 else False,
                "fps_1080p_ok": fps_1080p_ok,
                "fps_1440p_ok": fps >= self.FPS_BUDGETS["1440p"] if fps > 0.0 else False,
                "fps_4k_ok": fps_4k_ok,
                "budget_900p_ok": fps >= self.FPS_BUDGETS["900p"] if fps > 0.0 else False,
                "budget_1080p_ok": fps_1080p_ok,
                "budget_1440p_ok": fps >= self.FPS_BUDGETS["1440p"] if fps > 0.0 else False,
                "budget_4k_ok": fps_4k_ok,
                "budget_health_900p": "PASS" if fps >= self.FPS_BUDGETS["900p"] else "FAIL",
                "budget_health_1080p": "PASS" if fps_1080p_ok else "FAIL",
                "budget_health_1440p": "PASS" if fps >= self.FPS_BUDGETS["1440p"] else "FAIL",
                "budget_health_4k": "PASS" if fps_4k_ok else "FAIL",
                "fps_budget_health": {
                    "900p": fps >= self.FPS_BUDGETS["900p"] if fps > 0.0 else False,
                    "1080p": fps_1080p_ok,
                    "1440p": fps >= self.FPS_BUDGETS["1440p"] if fps > 0.0 else False,
                    "4K": fps_4k_ok,
                },
            })
        if "gpu_pass_us_p99" in sample:
            cleaned["gpu_pass_us_p99"] = gpu_p99
        if "resolution" in sample or "render_resolution" in sample or "budget_resolution" in sample or ("width" in sample and "height" in sample):
            cleaned["resolution"] = resolution
        for key in ("rt_peak_mb", "render_target_peak_mb", "vram_peak_mb"):
            if key in sample:
                cleaned[key] = self._num(sample, key, hi=65536.0)
        opt_vals = {
            "fpu_drift_count": fpu_drifts,
            "render_mutation_violations": render_mut,
            "va_guard_level": va_level,
            "low_2gb_free_mb": low_2gb_free_mb,
            "largest_low_free_mb": largest_low_free_mb,
            "va_vault_active_mb": va_vault_active_mb,
            "arena_high2gb_count": arena_high2gb,
            "arena_active_mb": arena_active_mb,
            "arena_peak_mb": arena_peak_mb,
            "trim_exec_count": trim_exec,
            "gpu_pass_us_p50": gpu_p50,
            "gpu_pass_us_p95": gpu_p95,
            "evict_managed_count": evict_cnt,
            "spatial_units": spatial_units,
            "stream_bgm_kb": stream_bgm_kb,
            "replaced_shader_draws": replaced_draws,
            "short_circuited_draws": short_circuited,
            "split_compare_x": split_compare_x,
            "ssao_strength": ssao_strength,
            "bloom_levels": bloom_levels,
            "vfx_active_count": vfx_active_count,
            "auto_point_lights": auto_point_lights,
        }
        for k, val in opt_vals.items():
            if k in sample:
                cleaned[k] = val
        if v060_present:
            cleaned.update({
                "csm_casters_drawn": csm_casters_drawn,
                "csm_shadow_res": csm_shadow_res,
                "pbr_cache_hits": pbr_cache_hits,
                "pbr_synthesized_total": pbr_synthesized_total,
                "pbr_gpu_kb": pbr_gpu_kb,
                "aa_mode": aa_mode,
                "taa_history_valid": taa_history_valid,
                "grass_instances": grass_instances,
                "grass_draw_calls": grass_draw_calls,
                "budget_target_ms": budget_target_ms,
                "budget_resolution": budget_resolution,
                "budget_within_target": budget_within_target,
                "budget_headroom_fps": budget_headroom_fps_144,
                "budget_headroom_fps_60": budget_headroom_fps_60,
                "budget_headroom_fps_144": budget_headroom_fps_144,
            })
        for bkey in ("is_laa", "arena_installed", "hdr_rt_active", "depth_real", "distortion_active"):
            if bkey in sample:
                cleaned[bkey] = self._telemetry_bool(sample[bkey])
        if "depth_real" not in cleaned and inferred_depth_real:
            cleaned["depth_real"] = True
        # 64-bit sync checksum MUST stay lossless hex string (never coerced via IEEE-754 float)
        raw_chk = sample.get("sync_checksum_hex")
        if raw_chk is None and "sync_checksum" in sample:
            raw_i = sample.get("sync_checksum")
            if isinstance(raw_i, int) and not isinstance(raw_i, bool):
                raw_chk = f"0x{raw_i & 0xFFFFFFFFFFFFFFFF:016X}"
            elif isinstance(raw_i, str) and raw_i.strip():
                raw_chk = raw_i.strip()
        if raw_chk is not None:
            cleaned["sync_checksum_hex"] = str(raw_chk)[:24]
        for str_key in ("gpu_vendor", "depth_format", "takeover_mode", "va_guard_level_name"):
            if str_key in sample and sample[str_key] is not None:
                cleaned[str_key] = str(sample[str_key])[:32]
        self.history.append(cleaned)
        self.telemetry.emit(cleaned)
        va_limit = 1.0e9 if is_x64 else (1536.0 if (cleaned.get("is_laa") is False) else 3072.0)
        low_2gb_crit = "low_2gb_free_mb" in cleaned and low_2gb_free_mb < 128.0
        severity = 2 if ((not is_x64 and va > va_limit) or render_mut > 0 or va_level >= 2 or low_2gb_crit or p95_alert or eviction_alert or vram_info["vram_over_budget"]) else (1 if va_level == 1 or p50_alert or vram_redlines else 0)
        if self._last_va_severity != severity:
            self._last_va_severity = severity
            color = "#F87171" if severity == 2 else ("#FBBF24" if severity == 1 else "#E2E8F0")
            self.metrics.setStyleSheet(f"color: {color}")
        line1 = (
            f"VA {va:.1f} MB | VRAM {vram:.1f} MB | DrawCall {draw_calls} "
            f"| {frame_ms:.2f} ms / {fps:.1f} FPS | Handles {handles} "
            f"| Audio {audio_voices}"
        )
        timing_alert = " [P50 alert]" if p50_alert else ""
        timing_alert += " [P95 alert]" if p95_alert else ""
        gpu_parts = []
        if "gpu_vendor" in cleaned:
            gpu_parts.append(f"GPU {cleaned['gpu_vendor']}")
        if "depth_format" in cleaned:
            gpu_parts.append(f"Depth {cleaned['depth_format']}")
        if "takeover_mode" in cleaned:
            gpu_parts.append(f"Takeover {cleaned['takeover_mode']}")
        if "gpu_pass_us_p50" in cleaned or "gpu_pass_us_p95" in cleaned:
            gpu_parts.append(f"GPU帧时 P50/P95 {gpu_p50:.0f}/{gpu_p95:.0f}us{timing_alert}")
        if pass_timings:
            top_passes = sorted(
                ((key, value) for key, value in pass_timings.items() if key != "total_frame"),
                key=lambda item: item[1],
                reverse=True,
            )[:3]
            gpu_parts.append("Pass " + ", ".join(f"{key}:{value:.0f}us" for key, value in top_passes))
        if is_x64:
            gbuffer_tag = "ON" if cleaned.get("gbuffer_4mrt_active") else "OFF"
            gpu_parts.append(
                f"x64 GBuffer4MRT {gbuffer_tag} | Bypass {cleaned.get('bypass_mode_label', 'Mode 0')} | "
                f"CSM {cleaned.get('csm_casters', 0)} | Units {cleaned.get('units_rendered', 0)} | Lights {cleaned.get('lights_active', 0)} | "
                f"1080p≥90 {'PASS' if cleaned.get('fps_budget_1080p_ok') else 'FAIL'} | 4K≥60 {'PASS' if cleaned.get('fps_budget_4k_ok') else 'FAIL'}"
            )
            gpu_parts.append(
                f"Budget 900p>=144 {'PASS' if cleaned.get('fps_budget_900p_ok') else 'FAIL'} | "
                f"1440p>=75 {'PASS' if cleaned.get('fps_budget_1440p_ok') else 'FAIL'}"
            )
        gpu_parts.append(f"HW-Tier T{active_hw_tier}")
        if "replaced_shader_draws" in cleaned or "short_circuited_draws" in cleaned or "hdr_rt_active" in cleaned:
            hdr_tag = "HDR" if cleaned.get("hdr_rt_active") else "LDR"
            gpu_parts.append(f"PlanB({hdr_tag}) 替换{replaced_draws}/短路{short_circuited}")
        if "evict_managed_count" in cleaned:
            gpu_parts.append(f"Evict {evict_cnt}")
        if "spatial_units" in cleaned:
            gpu_parts.append(f"Spatial {spatial_units}u")
        if "fpu_drift_count" in cleaned or "render_mutation_violations" in cleaned:
            gpu_parts.append(f"FPU漂移 {fpu_drifts} | 渲染越界 {render_mut}")
        if "sync_checksum_hex" in cleaned:
            gpu_parts.append(f"Sync {cleaned['sync_checksum_hex']}")
        if "depth_real" in cleaned or "ssao_strength" in cleaned:
            depth_tag = "REAL" if cleaned.get("depth_real") else "APPROX"
            gpu_parts.append(f"v0.5 Depth {depth_tag} | SSAO {ssao_strength:.2f} | Bloom4 {bloom_levels}")
        if "distortion_active" in cleaned or "vfx_active_count" in cleaned or "auto_point_lights" in cleaned:
            distortion_tag = "ON" if cleaned.get("distortion_active") else "OFF"
            gpu_parts.append(f"Distortion {distortion_tag} | VFX {vfx_active_count} | AutoLight {auto_point_lights}")
        if v060_present:
            budget_tag = "达标" if budget_within_target else "超预算"
            gpu_parts.append(
                f"v0.6.0 CSM阴影 {csm_casters_drawn}/{csm_shadow_res} | "
                f"PBR缓存 {pbr_cache_hits}/{pbr_synthesized_total} | "
                f"抗锯齿 {aa_mode} | 草地实例 {grass_instances}/{grass_draw_calls}"
            )
            gpu_parts.append(
                f"预算 {budget_target_ms:.1f} ms @ {budget_resolution}：{budget_tag}，"
                f"60–144 FPS余量 {budget_headroom_fps_60:.1f}/{budget_headroom_fps_144:.1f}"
            )

        mem_parts = []
        if "va_guard_level" in cleaned or "va_guard_level_name" in cleaned:
            lvl_lbl = cleaned.get("va_guard_level_name") or ("NORMAL", "WARN", "HIGH", "CRITICAL")[max(0, min(3, va_level))]
            laa_tag = f" LAA={'ON' if cleaned['is_laa'] else 'OFF'}" if "is_laa" in cleaned else ""
            mem_parts.append(f"VA-Guard L{va_level}({lvl_lbl}){laa_tag}")
        if "low_2gb_free_mb" in cleaned:
            blk = f" (最大块 {largest_low_free_mb:.0f}MB)" if "largest_low_free_mb" in cleaned else ""
            mem_parts.append(f"低2GB空闲 {low_2gb_free_mb:.0f}MB{blk}")
        if "va_vault_active_mb" in cleaned:
            mem_parts.append(f"VaVault {va_vault_active_mb:.1f}MB")
        if "arena_high2gb_count" in cleaned or "arena_active_mb" in cleaned:
            pk = f"/{arena_peak_mb:.1f}MB" if "arena_peak_mb" in cleaned else "MB"
            mem_parts.append(f"高2GB Arena {arena_high2gb} ({arena_active_mb:.1f}{pk})")
        if "stream_bgm_kb" in cleaned:
            mem_parts.append(f"流BGM {stream_bgm_kb:.0f}KB")
        if "trim_exec_count" in cleaned:
            mem_parts.append(f"Trim {trim_exec}")

        lines = [line1]
        if gpu_parts:
            lines.append(" | ".join(gpu_parts))
        if mem_parts:
            lines.append(" | ".join(mem_parts))
        diagnostics = self.performance_diagnostics(cleaned)
        if diagnostics["alerts"]:
            lines.append("Advice: " + " | ".join(diagnostics["alerts"]))
        self.metrics.setText("\n".join(lines))
