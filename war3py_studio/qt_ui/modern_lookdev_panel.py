"""Modern next-generation look-development controls for War3PyStudio.

The panel deliberately keeps its configuration as JSON-safe primitives.  This
makes it suitable for the in-process bridge as well as for headless tests and
saved project presets.
"""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, Dict, Mapping, Optional

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

try:
    from .theme import get_theme
except ImportError:  # pragma: no cover - useful when the module is run directly
    get_theme = None  # type: ignore[assignment]


MOODS: Dict[str, Dict[str, Any]] = {
    "reforged_hd": {
        "name": "次时代重制 (Reforged HD)",
        "tone_mapper": "AgX Punchy",
        "fxaa": {"enabled": True, "subpixel": 0.75},
        "sscs": {"enabled": True, "strength": 0.80, "sun_angle": 45.0},
        "hbao": {"enabled": True, "strength": 0.75},
        "god_rays": {"enabled": False, "intensity": 0.40},
        "ssr": {"enabled": False, "strength": 0.35},
        "lut": "ClassicHD",
        "cas": 0.45,
        "bloom": "Neutral",
        "volumetric": "Subtle",
        "lighting_profile": "Sun Shadows",
        "gpu_budget": {"preset": "Off", "target_ms": None, "target_fps": None},
        "passthrough": False,
    },
    "diablo_iv_gothic": {
        "name": "暗黑圣域 (Diablo IV Gothic)",
        "tone_mapper": "AgX",
        "fxaa": {"enabled": True, "subpixel": 0.65},
        "sscs": {"enabled": True, "strength": 0.95, "sun_angle": 35.0},
        "hbao": {"enabled": True, "strength": 0.95},
        "god_rays": {"enabled": True, "intensity": 0.55},
        "ssr": {"enabled": True, "strength": 0.55},
        "lut": "DarkEpic",
        "cas": 0.55,
        "bloom": "Warm Gold Torch",
        "volumetric": "Volumetric Dusk",
        "lighting_profile": "Strong SSCS/HBAO",
        "gpu_budget": {"preset": "Off", "target_ms": None, "target_fps": None},
        "passthrough": False,
    },
    "frost_citadel": {
        "name": "凛冬冰城 (Frost Citadel)",
        "tone_mapper": "AgX",
        "fxaa": {"enabled": True, "subpixel": 0.60},
        "sscs": {"enabled": True, "strength": 0.65, "sun_angle": 55.0},
        "hbao": {"enabled": True, "strength": 0.70},
        "god_rays": {"enabled": False, "intensity": 0.35},
        "ssr": {"enabled": True, "strength": 0.90},
        "lut": "FrostWinter",
        "cas": 0.50,
        "bloom": "Cool Rim",
        "volumetric": "Soft Volumetric Fog",
        "lighting_profile": "Cool Rim",
        "gpu_budget": {"preset": "Off", "target_ms": None, "target_fps": None},
        "passthrough": False,
    },
    "golden_hour": {
        "name": "烈焰黄昏 (Golden Hour)",
        "tone_mapper": "AgX Punchy",
        "fxaa": {"enabled": True, "subpixel": 0.70},
        "sscs": {"enabled": True, "strength": 0.85, "sun_angle": 25.0},
        "hbao": {"enabled": True, "strength": 0.80},
        "god_rays": {"enabled": True, "intensity": 0.95},
        "ssr": {"enabled": True, "strength": 0.45},
        "lut": "EmberDusk",
        "cas": 0.55,
        "bloom": "Warm Key / Cool Shadow Split",
        "volumetric": "Strong Volumetric Sun Shafts",
        "lighting_profile": "Warm Key / Cool Shadow Split",
        "gpu_budget": {"preset": "Off", "target_ms": None, "target_fps": None},
        "passthrough": False,
    },
    "esports_144fps": {
        "name": "极速竞技 (144 FPS Esports)",
        "tone_mapper": "AgX",
        "fxaa": {"enabled": True, "subpixel": 0.45},
        "sscs": {"enabled": False, "strength": 0.35, "sun_angle": 45.0},
        "hbao": {"enabled": False, "strength": 0.35},
        "god_rays": {"enabled": False, "intensity": 0.20},
        "ssr": {"enabled": False, "strength": 0.25},
        "lut": "Neutral",
        "cas": 0.85,
        "bloom": "Off",
        "volumetric": "Off",
        "lighting_profile": "Lightweight",
        "gpu_budget": {"preset": "144 FPS (1.5ms)", "target_ms": 1.5, "target_fps": 144},
        "passthrough": False,
    },
    "vanilla_mode_0": {
        "name": "2002 原版基线 (Vanilla Mode 0)",
        "tone_mapper": "ACES",
        "fxaa": {"enabled": False, "subpixel": 0.00},
        "sscs": {"enabled": False, "strength": 0.00, "sun_angle": 45.0},
        "hbao": {"enabled": False, "strength": 0.00},
        "god_rays": {"enabled": False, "intensity": 0.00},
        "ssr": {"enabled": False, "strength": 0.00},
        "lut": "Vanilla",
        "cas": 0.00,
        "bloom": "Off",
        "volumetric": "Off",
        "lighting_profile": "Passthrough",
        "gpu_budget": {"preset": "Off", "target_ms": None, "target_fps": None},
        "passthrough": True,
    },
}

_MOOD_ALIASES = {
    mood["name"]: mood_id for mood_id, mood in MOODS.items()
}
_MOOD_ALIASES.update({
    "reforged": "reforged_hd",
    "diablo": "diablo_iv_gothic",
    "frost": "frost_citadel",
    "golden": "golden_hour",
    "esports": "esports_144fps",
    "vanilla": "vanilla_mode_0",
})

_BUDGETS = {
    "Off": {"target_ms": None, "target_fps": None},
    "60 FPS (4ms)": {"target_ms": 4.0, "target_fps": 60},
    "120 FPS (2ms)": {"target_ms": 2.0, "target_fps": 120},
    "144 FPS (1.5ms)": {"target_ms": 1.5, "target_fps": 144},
}


def _finite(value: Any, name: str) -> float:
    """Return a finite float, rejecting NaN and infinity explicitly."""
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _clamp(value: Any, low: float, high: float, name: str) -> float:
    return max(low, min(high, _finite(value, name)))


class QtModernLookdevPanel(QWidget):
    """Modern LookDev Studio panel with preset cards and live render controls."""

    config_applied = Signal(dict)
    split_compare_changed = Signal(float)

    def __init__(self, bridge: Any = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self._mood_id = "reforged_hd"
        self._lookdev_meta: Dict[str, Any] = {}
        self._building = True
        self._live_apply_timer = QTimer(self)
        self._live_apply_timer.setSingleShot(True)
        self._live_apply_timer.setInterval(40)
        self._live_apply_timer.timeout.connect(self._apply_current)
        self._build_ui()
        self._building = False
        self._apply_config(MOODS[self._mood_id], dispatch=False)

    def _build_ui(self) -> None:
        theme = get_theme("dark") if get_theme is not None else {}
        accent = theme.get("accent", "#3B82F6")
        self.setObjectName("ModernLookdevPanel")
        self.setStyleSheet(
            "QGroupBox { font-weight: 600; margin-top: 8px; padding-top: 10px; }"
            "QPushButton[moodCard=\"true\"] { text-align: left; padding: 9px; }"
            f"QPushButton[accent=\"primary\"] {{ background: {accent}; color: white; }}"
        )

        outer = QVBoxLayout(self)
        title = QLabel("Modern LookDev Studio")
        title.setObjectName("SectionTitle")
        outer.addWidget(title)
        subtitle = QLabel("One-click visual moods with live next-generation rendering controls")
        subtitle.setObjectName("Muted")
        outer.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        moods_box = QGroupBox("Modern Visual Mood Presets")
        moods_layout = QVBoxLayout(moods_box)
        self.mood_buttons: Dict[str, QPushButton] = {}
        for mood_id, mood in MOODS.items():
            button = QPushButton(mood["name"])
            button.setCheckable(True)
            button.setProperty("moodCard", "true")
            button.setProperty("mood_id", mood_id)
            button.clicked.connect(lambda _checked=False, mid=mood_id: self.apply_mood(mid))
            self.mood_buttons[mood_id] = button
            moods_layout.addWidget(button)
        content_layout.addWidget(moods_box)

        controls_box = QGroupBox("Live Render Controls")
        form = QFormLayout(controls_box)
        self.tone_mapper_combo = QComboBox()
        self.tone_mapper_combo.addItems(["ACES", "AgX", "AgX Punchy"])
        form.addRow("Tone Mapper", self.tone_mapper_combo)

        self.fxaa_toggle = QCheckBox("FXAA 3.11")
        self.fxaa_subpixel_slider = self._slider(0, 100)
        form.addRow(self.fxaa_toggle, self._slider_with_value(self.fxaa_subpixel_slider, "subpixel"))

        self.sscs_toggle = QCheckBox("SSCS Sun Contact Shadows")
        self.sscs_strength_slider = self._slider(0, 100)
        self.sscs_angle_slider = self._slider(0, 900)
        form.addRow(self.sscs_toggle, self._slider_with_value(self.sscs_strength_slider, "strength"))
        form.addRow("SSCS Sun Angle", self._slider_with_value(self.sscs_angle_slider, "degrees", scale=10.0))

        self.hbao_toggle = QCheckBox("HBAO")
        self.hbao_strength_slider = self._slider(0, 100)
        form.addRow(self.hbao_toggle, self._slider_with_value(self.hbao_strength_slider, "strength"))

        self.god_rays_toggle = QCheckBox("Volumetric Sun God-Rays")
        self.god_rays_intensity_slider = self._slider(0, 100)
        form.addRow(self.god_rays_toggle, self._slider_with_value(self.god_rays_intensity_slider, "intensity"))

        self.ssr_toggle = QCheckBox("SSR Water Reflections")
        self.ssr_strength_slider = self._slider(0, 100)
        form.addRow(self.ssr_toggle, self._slider_with_value(self.ssr_strength_slider, "strength"))

        self.gpu_budget_combo = QComboBox()
        self.gpu_budget_combo.addItems(list(_BUDGETS))
        form.addRow("GPU Budget Target", self.gpu_budget_combo)
        content_layout.addWidget(controls_box)

        compare_box = QGroupBox("Live Split-Compare Wipe")
        compare_layout = QHBoxLayout(compare_box)
        self.split_compare_slider = self._slider(0, 100)
        self.split_compare_slider.setValue(50)
        self.split_compare_value = QLabel("50%")
        compare_layout.addWidget(QLabel("Vanilla"))
        compare_layout.addWidget(self.split_compare_slider, 1)
        compare_layout.addWidget(QLabel("Next-gen"))
        compare_layout.addWidget(self.split_compare_value)
        self.split_compare_slider.valueChanged.connect(self._on_split_slider)
        content_layout.addWidget(compare_box)

        actions = QHBoxLayout()
        apply_button = QPushButton("Apply Current LookDev")
        apply_button.setProperty("accent", "primary")
        apply_button.clicked.connect(self._apply_current)
        actions.addStretch(1)
        actions.addWidget(apply_button)
        content_layout.addLayout(actions)
        content_layout.addStretch(1)

        # Backwards-friendly aliases used by integrations and tests.
        self.tone_mapper = self.tone_mapper_combo
        self.fxaa_enabled = self.fxaa_toggle
        self.fxaa_checkbox = self.fxaa_toggle
        self.fxaa_subpixel = self.fxaa_subpixel_slider
        self.sscs_enabled = self.sscs_toggle
        self.sscs_checkbox = self.sscs_toggle
        self.sscs_strength = self.sscs_strength_slider
        self.sscs_sun_angle = self.sscs_angle_slider
        self.hbao_enabled = self.hbao_toggle
        self.hbao_checkbox = self.hbao_toggle
        self.hbao_strength = self.hbao_strength_slider
        self.god_rays_enabled = self.god_rays_toggle
        self.god_rays_checkbox = self.god_rays_toggle
        self.god_rays_intensity = self.god_rays_intensity_slider
        self.ssr_enabled = self.ssr_toggle
        self.ssr_checkbox = self.ssr_toggle
        self.ssr_strength = self.ssr_strength_slider
        self.gpu_budget_target = self.gpu_budget_combo
        self.gpu_budget_selector = self.gpu_budget_combo
        self.split_slider = self.split_compare_slider
        self.split_compare_wipe = self.split_compare_slider
        self.mood_cards = self.mood_buttons

        for widget in (
            self.tone_mapper_combo,
            self.fxaa_toggle,
            self.fxaa_subpixel_slider,
            self.sscs_toggle,
            self.sscs_strength_slider,
            self.sscs_angle_slider,
            self.hbao_toggle,
            self.hbao_strength_slider,
            self.god_rays_toggle,
            self.god_rays_intensity_slider,
            self.ssr_toggle,
            self.ssr_strength_slider,
            self.gpu_budget_combo,
        ):
            if isinstance(widget, QComboBox):
                widget.currentTextChanged.connect(self._on_live_control_changed)
            elif isinstance(widget, QCheckBox):
                widget.stateChanged.connect(self._on_live_control_changed)
            else:
                widget.valueChanged.connect(self._on_live_control_changed)

    @staticmethod
    def _slider(low: int, high: int) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        return slider

    @staticmethod
    def _slider_with_value(slider: QSlider, suffix: str, scale: float = 100.0) -> QWidget:
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        value = QLabel(f"0 {suffix}")
        slider.valueChanged.connect(lambda value_int: value.setText(f"{value_int / scale:g} {suffix}"))
        row.addWidget(slider, 1)
        row.addWidget(value)
        return host

    def _on_split_slider(self, value: int) -> None:
        self.set_split_compare(value / 100.0)

    def _on_live_control_changed(self, *_args: Any) -> None:
        if not self._building:
            self._lookdev_meta["passthrough"] = False
            self._live_apply_timer.start()

    def _apply_current(self) -> None:
        config = self.export_config()
        self._dispatch("render.apply_nextgen_lookdev", config)
        self.config_applied.emit(deepcopy(config))

    def _dispatch(self, command: str, payload: Dict[str, Any]) -> None:
        sender = getattr(self.bridge, "send_command", None)
        if callable(sender):
            try:
                if hasattr(self.bridge, "connected") and not bool(getattr(self.bridge, "connected")):
                    return
                sender(command, deepcopy(payload))
            except TypeError:
                sender({"type": command, **deepcopy(payload)})

    @staticmethod
    def _mood_key(mood_id: str) -> str:
        try:
            key = _MOOD_ALIASES.get(mood_id, mood_id)
        except TypeError as exc:
            raise ValueError(f"Unknown lookdev mood: {mood_id}") from exc
        if key not in MOODS:
            raise ValueError(f"Unknown lookdev mood: {mood_id}")
        return key

    def apply_mood(self, mood_id: str) -> Dict[str, Any]:
        """Apply a named preset, dispatch it, and return the JSON config."""
        key = self._mood_key(mood_id)
        self._mood_id = key
        self._apply_config(MOODS[key], dispatch=False)
        config = self.export_config()
        self._dispatch("render.apply_nextgen_lookdev", config)
        self.config_applied.emit(deepcopy(config))
        return config

    def _set_slider01(self, slider: QSlider, value: Any, name: str) -> None:
        slider.setValue(round(_clamp(value, 0.0, 1.0, name) * 100))

    def _set_angle(self, value: Any) -> None:
        self.sscs_angle_slider.setValue(round(_clamp(value, 0.0, 90.0, "sun_angle") * 10))

    def _apply_config(self, cfg: Mapping[str, Any], dispatch: bool = False) -> None:
        self._building = True
        try:
            self.tone_mapper_combo.setCurrentText(str(cfg.get("tone_mapper", "ACES")))
            fxaa = cfg.get("fxaa", {}) or {}
            sscs = cfg.get("sscs", {}) or {}
            hbao = cfg.get("hbao", {}) or {}
            rays = cfg.get("god_rays", {}) or {}
            ssr = cfg.get("ssr", {}) or {}
            self.fxaa_toggle.setChecked(bool(fxaa.get("enabled", False)))
            self._set_slider01(self.fxaa_subpixel_slider, fxaa.get("subpixel", 0.0), "fxaa.subpixel")
            self.sscs_toggle.setChecked(bool(sscs.get("enabled", False)))
            self._set_slider01(self.sscs_strength_slider, sscs.get("strength", 0.0), "sscs.strength")
            self._set_angle(sscs.get("sun_angle", 45.0))
            self.hbao_toggle.setChecked(bool(hbao.get("enabled", False)))
            self._set_slider01(self.hbao_strength_slider, hbao.get("strength", 0.0), "hbao.strength")
            self.god_rays_toggle.setChecked(bool(rays.get("enabled", False)))
            self._set_slider01(self.god_rays_intensity_slider, rays.get("intensity", 0.0), "god_rays.intensity")
            self.ssr_toggle.setChecked(bool(ssr.get("enabled", False)))
            self._set_slider01(self.ssr_strength_slider, ssr.get("strength", 0.0), "ssr.strength")
            budget = (cfg.get("gpu_budget", {}) or {}).get("preset", "Off")
            self.gpu_budget_combo.setCurrentText(budget if budget in _BUDGETS else "Off")
            self._mood_id = str(cfg.get("mood_id", self._mood_id)) if cfg.get("mood_id") else self._mood_id
            defaults = MOODS.get(self._mood_id, MOODS["reforged_hd"])
            for field, fallback in (("lut", "Neutral"), ("cas", 0.0), ("bloom", "Neutral"),
                                    ("volumetric", "Off"), ("lighting_profile", "Neutral"),
                                    ("passthrough", False)):
                self._lookdev_meta[field] = deepcopy(cfg.get(field, defaults.get(field, fallback)))
            for key, button in self.mood_buttons.items():
                button.setChecked(key == self._mood_id)
            if any(bool((cfg.get(section) or {}).get("enabled", False)) for section in ("fxaa", "sscs", "hbao", "god_rays", "ssr")):
                self._lookdev_meta["passthrough"] = False
            if "split_compare" in cfg:
                self._set_split_value(cfg["split_compare"], dispatch=False)
        finally:
            self._building = False
        if dispatch:
            self._apply_current()

    def _set_split_value(self, x: Any, dispatch: bool = True) -> float:
        value = max(0.0, min(1.0, _finite(x, "split_compare")))
        self.split_compare_slider.blockSignals(True)
        try:
            self.split_compare_slider.setValue(round(value * 100))
        finally:
            self.split_compare_slider.blockSignals(False)
        value = self.split_compare_slider.value() / 100.0
        self.split_compare_value.setText(f"{value * 100:g}%")
        if not self._building:
            self.split_compare_changed.emit(value)
        if dispatch and not self._building:
            self._dispatch("render.set_split_compare", {"x": value})
        return value

    def set_split_compare(self, x: float) -> float:
        """Set the wipe position, clamped to 0..1, and dispatch it to the bridge."""
        return self._set_split_value(x, dispatch=True)

    def export_config(self) -> Dict[str, Any]:
        budget_name = self.gpu_budget_combo.currentText()
        budget = _BUDGETS[budget_name]
        return {
            "mood_id": self._mood_id,
            "tone_mapper": self.tone_mapper_combo.currentText(),
            "fxaa": {
                "enabled": self.fxaa_toggle.isChecked(),
                "subpixel": self.fxaa_subpixel_slider.value() / 100.0,
            },
            "sscs": {
                "enabled": self.sscs_toggle.isChecked(),
                "strength": self.sscs_strength_slider.value() / 100.0,
                "sun_angle": self.sscs_angle_slider.value() / 10.0,
            },
            "hbao": {
                "enabled": self.hbao_toggle.isChecked(),
                "strength": self.hbao_strength_slider.value() / 100.0,
            },
            "god_rays": {
                "enabled": self.god_rays_toggle.isChecked(),
                "intensity": self.god_rays_intensity_slider.value() / 100.0,
            },
            "ssr": {
                "enabled": self.ssr_toggle.isChecked(),
                "strength": self.ssr_strength_slider.value() / 100.0,
            },
            "lut": self._lookdev_meta.get("lut", "Neutral"),
            "cas": self._lookdev_meta.get("cas", 0.0),
            "bloom": self._lookdev_meta.get("bloom", "Neutral"),
            "volumetric": self._lookdev_meta.get("volumetric", "Off"),
            "lighting_profile": self._lookdev_meta.get("lighting_profile", "Neutral"),
            "gpu_budget": {
                "preset": budget_name,
                "target_ms": budget["target_ms"],
                "target_fps": budget["target_fps"],
            },
            "passthrough": bool(self._lookdev_meta.get("passthrough", False)),
            "split_compare": self.split_compare_slider.value() / 100.0,
        }

    def load_config(self, cfg: Dict[str, Any]) -> Dict[str, Any]:
        """Load a previously exported config and return its normalized form."""
        if not isinstance(cfg, Mapping):
            raise TypeError("cfg must be a mapping")
        normalized = deepcopy(dict(cfg))
        mood_id = normalized.get("mood_id", self._mood_id)
        normalized["mood_id"] = self._mood_key(str(mood_id))
        tone_mapper = str(normalized.get("tone_mapper", self.tone_mapper_combo.currentText()))
        if tone_mapper not in {"ACES", "AgX", "AgX Punchy"}:
            raise ValueError(f"Unknown tone mapper: {tone_mapper}")
        # Reject invalid numbers before touching any widgets.
        for section, field in (("fxaa", "subpixel"), ("sscs", "strength"), ("hbao", "strength"),
                               ("god_rays", "intensity"), ("ssr", "strength")):
            if section in normalized and normalized[section] is not None and not isinstance(normalized[section], Mapping):
                raise TypeError(f"{section} must be a mapping")
            if field in (normalized.get(section) or {}):
                _finite((normalized.get(section) or {})[field], f"{section}.{field}")
        if "sscs" in normalized and "sun_angle" in (normalized.get("sscs") or {}):
            _finite((normalized.get("sscs") or {})["sun_angle"], "sscs.sun_angle")
        if "split_compare" in normalized:
            _finite(normalized["split_compare"], "split_compare")
        if "cas" in normalized:
            _finite(normalized["cas"], "cas")
        budget_cfg = normalized.get("gpu_budget") or {}
        if not isinstance(budget_cfg, Mapping):
            raise TypeError("gpu_budget must be a mapping")
        if "target_ms" in budget_cfg and budget_cfg["target_ms"] is not None:
            _finite(budget_cfg["target_ms"], "gpu_budget.target_ms")
        if "target_fps" in budget_cfg and budget_cfg["target_fps"] is not None:
            _finite(budget_cfg["target_fps"], "gpu_budget.target_fps")
        self._apply_config(normalized, dispatch=False)
        result = self.export_config()
        self._dispatch("render.apply_nextgen_lookdev", result)
        self.config_applied.emit(deepcopy(result))
        return result


__all__ = ["MOODS", "QtModernLookdevPanel"]
