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

from ..core import render_preset_library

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
        "csm_shadow_strength": 72,
        "pbr_strength": 68,
        "aa_mode": 3,
        "grass_density": 62,
        "volumetric_light": 42,
        "water_reflection": 38,
        "agx_tonemap": True,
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
        "csm_shadow_strength": 88,
        "pbr_strength": 82,
        "aa_mode": 3,
        "grass_density": 25,
        "volumetric_light": 72,
        "water_reflection": 64,
        "agx_tonemap": True,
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
        "csm_shadow_strength": 76,
        "pbr_strength": 74,
        "aa_mode": 2,
        "grass_density": 40,
        "volumetric_light": 48,
        "water_reflection": 86,
        "agx_tonemap": True,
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
        "csm_shadow_strength": 84,
        "pbr_strength": 78,
        "aa_mode": 3,
        "grass_density": 58,
        "volumetric_light": 88,
        "water_reflection": 52,
        "agx_tonemap": True,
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
        "csm_shadow_strength": 35,
        "pbr_strength": 42,
        "aa_mode": 1,
        "grass_density": 20,
        "volumetric_light": 0,
        "water_reflection": 0,
        "agx_tonemap": True,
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
        "csm_shadow_strength": 0,
        "pbr_strength": 0,
        "aa_mode": 0,
        "grass_density": 0,
        "volumetric_light": 0,
        "water_reflection": 0,
        "agx_tonemap": False,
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


def _diablo4_mood(preset_name: str) -> Dict[str, Any]:
    preset = render_preset_library.get_preset(preset_name)
    params = preset["render_params"]
    nextgen = preset["v060_config"]
    tier_name = preset["recommended_gpu_tier"]
    tier_value = render_preset_library.HARDWARE_TIER_VALUES.get(tier_name, -1)
    return {
        "name": f"{preset_name} (Diablo 4)",
        "tone_mapper": "AgX" if nextgen["agx_tonemap"] else "ACES",
        "fxaa": {"enabled": nextgen["aa_mode"] >= 1, "subpixel": params["cas_sharpness"]},
        "sscs": {"enabled": params["ssao_strength"] > 0.0,
                 "strength": min(1.0, params["ssao_strength"]), "sun_angle": 45.0},
        "hbao": {"enabled": params["ssao_strength"] > 0.0,
                 "strength": min(1.0, params["ssao_strength"] * 0.9)},
        "god_rays": {"enabled": nextgen["volumetric_light"] > 0,
                     "intensity": nextgen["volumetric_light"] / 100.0},
        "ssr": {"enabled": nextgen["water_reflection"] > 0,
                "strength": nextgen["water_reflection"] / 100.0},
        "lut": preset_name,
        "cas": params["cas_sharpness"],
        "bloom": "Diablo 4 Reference",
        "volumetric": "AgX Volumetric",
        "lighting_profile": preset["description"],
        "csm_shadow_strength": nextgen["csm_shadow_strength"],
        "pbr_strength": nextgen["pbr_strength"],
        "aa_mode": nextgen["aa_mode"],
        "grass_density": nextgen["grass_density"],
        "volumetric_light": nextgen["volumetric_light"],
        "water_reflection": nextgen["water_reflection"],
        "agx_tonemap": nextgen["agx_tonemap"],
        "force_hw_tier": tier_value,
        "gpu_budget": {"preset": "Off", "target_ms": None, "target_fps": None},
        "passthrough": False,
    }


DIABLO4_MOODS: Dict[str, Dict[str, Any]] = {
    _diablo4_name: _diablo4_mood(_diablo4_name)
    for _diablo4_name in render_preset_library.DIABLO4_PRESET_NAMES
}
_ALL_MOODS = {**MOODS, **DIABLO4_MOODS}
_MOOD_ALIASES.update({mood["name"]: mood_id for mood_id, mood in DIABLO4_MOODS.items()})

_HARDWARE_TIER_OPTIONS = tuple(render_preset_library.HARDWARE_TIERS.items())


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
        for mood_id, mood in _ALL_MOODS.items():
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

        self.csm_shadow_strength_slider = self._slider(0, 100)
        form.addRow("CSM 方向真软阴影强度", self._slider_with_value(self.csm_shadow_strength_slider, "%"))

        self.pbr_strength_slider = self._slider(0, 100)
        form.addRow("Stage 1 PBR 法线/粗糙度材质增强", self._slider_with_value(self.pbr_strength_slider, "%"))

        self.aa_mode_combo = QComboBox()
        self.aa_mode_combo.addItem("0 关闭", 0)
        self.aa_mode_combo.addItem("1 FXAA", 1)
        self.aa_mode_combo.addItem("2 SMAA 1x", 2)
        self.aa_mode_combo.addItem("3 SMAA+TAA", 3)
        form.addRow("抗锯齿模式", self.aa_mode_combo)

        self.grass_density_slider = self._slider(0, 100)
        form.addRow("GPU 3D 风吹草地密度", self._slider_with_value(self.grass_density_slider, "%"))

        self.volumetric_light_slider = self._slider(0, 100)
        form.addRow("体积光丁达尔强度", self._slider_with_value(self.volumetric_light_slider, "%"))

        self.water_reflection_slider = self._slider(0, 100)
        form.addRow("次世代水面 SSR 与焦散", self._slider_with_value(self.water_reflection_slider, "%"))

        self.agx_tonemap_toggle = QCheckBox("AgX 电影色调映射")
        form.addRow(self.agx_tonemap_toggle)

        self.gpu_budget_combo = QComboBox()
        self.gpu_budget_combo.addItems(list(_BUDGETS))
        form.addRow("GPU Budget Target", self.gpu_budget_combo)

        self.force_hw_tier_combo = QComboBox()
        for tier_id, profile in _HARDWARE_TIER_OPTIONS:
            self.force_hw_tier_combo.addItem(profile["label"], profile["value"])
            index = self.force_hw_tier_combo.count() - 1
            self.force_hw_tier_combo.setItemData(index, tier_id, Qt.UserRole + 1)
            self.force_hw_tier_combo.setItemData(index, profile["description"], Qt.ToolTipRole)
        form.addRow("Force Hardware Tier", self.force_hw_tier_combo)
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
        self.csm_shadow_strength = self.csm_shadow_strength_slider
        self.pbr_strength = self.pbr_strength_slider
        self.aa_mode = self.aa_mode_combo
        self.grass_density = self.grass_density_slider
        self.volumetric_light = self.volumetric_light_slider
        self.water_reflection = self.water_reflection_slider
        self.agx_tonemap = self.agx_tonemap_toggle
        self.gpu_budget_target = self.gpu_budget_combo
        self.gpu_budget_selector = self.gpu_budget_combo
        self.force_hw_tier = self.force_hw_tier_combo
        self.force_hw_tier_selector = self.force_hw_tier_combo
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
            self.csm_shadow_strength_slider,
            self.pbr_strength_slider,
            self.aa_mode_combo,
            self.grass_density_slider,
            self.volumetric_light_slider,
            self.water_reflection_slider,
            self.agx_tonemap_toggle,
            self.gpu_budget_combo,
            self.force_hw_tier_combo,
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
        if key not in _ALL_MOODS:
            raise ValueError(f"Unknown lookdev mood: {mood_id}")
        return key

    def apply_mood(self, mood_id: str) -> Dict[str, Any]:
        """Apply a named preset, dispatch it, and return the JSON config."""
        key = self._mood_key(mood_id)
        self._mood_id = key
        self._apply_config(_ALL_MOODS[key], dispatch=False)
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
            self.csm_shadow_strength_slider.setValue(round(_clamp(
                cfg.get("csm_shadow_strength", 0), 0.0, 100.0, "csm_shadow_strength")))
            self.pbr_strength_slider.setValue(round(_clamp(
                cfg.get("pbr_strength", 0), 0.0, 100.0, "pbr_strength")))
            aa_mode = int(round(_clamp(cfg.get("aa_mode", 0), 0.0, 3.0, "aa_mode")))
            aa_index = self.aa_mode_combo.findData(aa_mode)
            self.aa_mode_combo.setCurrentIndex(aa_index if aa_index >= 0 else 0)
            self.grass_density_slider.setValue(round(_clamp(
                cfg.get("grass_density", 0), 0.0, 100.0, "grass_density")))
            self.volumetric_light_slider.setValue(round(_clamp(
                cfg.get("volumetric_light", 0), 0.0, 100.0, "volumetric_light")))
            self.water_reflection_slider.setValue(round(_clamp(
                cfg.get("water_reflection", 0), 0.0, 100.0, "water_reflection")))
            self.agx_tonemap_toggle.setChecked(bool(cfg.get("agx_tonemap", False)))
            budget = (cfg.get("gpu_budget", {}) or {}).get("preset", "Off")
            self.gpu_budget_combo.setCurrentText(budget if budget in _BUDGETS else "Off")
            force_hw_tier = cfg.get("force_hw_tier", -1)
            if isinstance(force_hw_tier, str):
                force_hw_tier = render_preset_library.HARDWARE_TIER_VALUES.get(force_hw_tier, -1)
            try:
                tier_number = _finite(force_hw_tier, "force_hw_tier")
            except (TypeError, ValueError):
                tier_number = -1.0
            if not tier_number.is_integer() or int(tier_number) not in {-1, 0, 1, 2, 3, 4}:
                tier_number = -1.0
            tier_index = self.force_hw_tier_combo.findData(int(tier_number))
            self.force_hw_tier_combo.setCurrentIndex(tier_index if tier_index >= 0 else 0)
            self._mood_id = str(cfg.get("mood_id", self._mood_id)) if cfg.get("mood_id") else self._mood_id
            defaults = _ALL_MOODS.get(self._mood_id, MOODS["reforged_hd"])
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
            "csm_shadow_strength": self.csm_shadow_strength_slider.value(),
            "pbr_strength": self.pbr_strength_slider.value(),
            "aa_mode": int(self.aa_mode_combo.currentData()),
            "grass_density": self.grass_density_slider.value(),
            "volumetric_light": self.volumetric_light_slider.value(),
            "water_reflection": self.water_reflection_slider.value(),
            "agx_tonemap": self.agx_tonemap_toggle.isChecked(),
            "force_hw_tier": int(self.force_hw_tier_combo.currentData()),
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
        for field in ("csm_shadow_strength", "pbr_strength", "grass_density",
                      "volumetric_light", "water_reflection"):
            if field in normalized:
                value = _finite(normalized[field], field)
                if not 0.0 <= value <= 100.0:
                    raise ValueError(f"{field} must be between 0 and 100")
        if "aa_mode" in normalized:
            aa_mode = _finite(normalized["aa_mode"], "aa_mode")
            if not aa_mode.is_integer() or not 0 <= aa_mode <= 3:
                raise ValueError("aa_mode must be an integer from 0 to 3")
        if "agx_tonemap" in normalized and not isinstance(normalized["agx_tonemap"], bool):
            raise TypeError("agx_tonemap must be a boolean")
        if "force_hw_tier" in normalized:
            tier = normalized["force_hw_tier"]
            if isinstance(tier, str):
                if tier not in render_preset_library.HARDWARE_TIER_VALUES:
                    raise ValueError(f"Unknown force_hw_tier: {tier}")
                tier = render_preset_library.HARDWARE_TIER_VALUES[tier]
            if isinstance(tier, bool):
                raise TypeError("force_hw_tier must be an integer tier")
            tier_number = _finite(tier, "force_hw_tier")
            if not tier_number.is_integer() or tier_number not in {-1.0, 0.0, 1.0, 2.0, 3.0, 4.0}:
                raise ValueError("force_hw_tier must be one of -1, 0, 1, 2, 3, or 4")
            normalized["force_hw_tier"] = int(tier_number)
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


__all__ = ["DIABLO4_MOODS", "MOODS", "QtModernLookdevPanel"]
