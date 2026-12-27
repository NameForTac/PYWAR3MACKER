"""Modern next-generation look-development controls for War3PyStudio.

The panel deliberately keeps its configuration as JSON-safe primitives.  This
makes it suitable for the in-process bridge as well as for headless tests and
saved project presets.
"""

from __future__ import annotations

import json
import math
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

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

# The renderer has shipped several compatible versions of HARDWARE_TIERS.  The
# UI keeps a stable five-step preview contract and enriches it with the details
# artists need when comparing a map on a low-end machine.
_HARDWARE_SIMULATION_PROFILES: Dict[int, Dict[str, Any]] = {
    4: {"label": "Tier 4 · Cinematic", "vram_budget_mib": 80,
        "passes": ("SSCS", "HBAO", "SSR", "Volumetric", "PBR", "SMAA+TAA"),
        "low_end_fallback": False, "opengl2_fallback": False},
    3: {"label": "Tier 3 · High", "vram_budget_mib": 48,
        "passes": ("SSCS", "HBAO", "SSR", "PBR", "SMAA"),
        "low_end_fallback": False, "opengl2_fallback": False},
    2: {"label": "Tier 2 · Balanced", "vram_budget_mib": 24,
        "passes": ("HBAO", "SSR", "PBR", "FXAA"),
        "low_end_fallback": False, "opengl2_fallback": False},
    1: {"label": "Tier 1 · Low-end", "vram_budget_mib": 8,
        "passes": ("FXAA", "HBAO"),
        "low_end_fallback": True, "opengl2_fallback": False},
    0: {"label": "Tier 0 · OpenGL2 safe", "vram_budget_mib": 0,
        "passes": (), "low_end_fallback": True, "opengl2_fallback": True},
}
_HARDWARE_SIMULATION_OPTIONS = (("auto", -1), ("tier4", 4), ("tier3", 3),
                                ("tier2", 2), ("tier1", 1), ("tier0", 0))
_HARDWARE_SIMULATION_VALUE_BY_ID = dict(_HARDWARE_SIMULATION_OPTIONS)

# renderer_x64 v2.0 has an additive Mode 3 contract.  Keep these definitions
# local to the LookDev UI so the legacy v0.7/v0.8 D3D9 catalog remains intact.
X64_TAKEOVER_MODES = {
    0: "PASSTHROUGH",
    1: "ENHANCED_OVERLAY",
    2: "FULL_SCENE",
    3: "FULL_WORLD_BYPASS",
}
X64_MODE_3 = 3
X64_BIOME_CONFIG_FIELDS = tuple(getattr(
    render_preset_library,
    "X64_BIOME_CONFIG_FIELDS",
    ("sun_elevation_deg", "fog_density", "wetness", "ambient_rgb",
     "brazier_temp_k", "agx_exposure", "bloom_threshold"),
))
X64_BIOME_PRESETS = getattr(render_preset_library, "X64_BIOME_PRESETS", {})
X64_HARDWARE_QUALITY_OPTIONS = tuple((f"Tier {tier}", tier) for tier in range(5))
X64_CANONICAL_BIOME_IDS = tuple(getattr(
    render_preset_library,
    "X64_CANONICAL_BIOME_IDS",
    ("scosglen_moss", "fractured_peaks", "hawezar_swamp", "dark_cathedral", "blood_moon", "vanilla_2002"),
))
X64_CANONICAL_TO_ID = dict(getattr(
    render_preset_library,
    "X64_CANONICAL_TO_ID",
    {"fractured_peaks": 0, "scosglen_moss": 1, "dark_cathedral": 2,
     "hawezar_swamp": 3, "blood_moon": 4},
))


def _x64_biome_config(biome_id: int) -> Dict[str, Any]:
    """Return a detached x64 biome config, with a safe fallback for old cores."""
    exporter = getattr(render_preset_library, "export_x64_biome_config", None)
    if callable(exporter):
        result = exporter(biome_id)
        if isinstance(result, Mapping):
            return deepcopy(dict(result))
    source = X64_BIOME_PRESETS.get(biome_id, {}) if isinstance(X64_BIOME_PRESETS, Mapping) else {}
    if not isinstance(source, Mapping):
        source = {}
    return {
        "sun_elevation_deg": float(source.get("sun_elevation_deg", 35.0)),
        "fog_density": float(source.get("fog_density", 0.02)),
        "wetness": float(source.get("wetness", 0.25)),
        "ambient_rgb": deepcopy(source.get("ambient_rgb", [0.18, 0.22, 0.30])),
        "brazier_temp_k": float(source.get("brazier_temp_k", 2600.0)),
        "agx_exposure": float(source.get("agx_exposure", 0.72)),
        "bloom_threshold": float(source.get("bloom_threshold", 1.30)),
    }


def _x64_mode3_config(biome_id: int) -> Dict[str, Any]:
    """Return the canonical physical values used by the Mode 3 contract."""
    exporter = getattr(render_preset_library, "export_x64_renderer_config", None)
    if callable(exporter):
        result = exporter(biome_id, takeover_mode=X64_MODE_3)
        if isinstance(result, Mapping):
            return {
                field: deepcopy(result[field])
                for field in X64_BIOME_CONFIG_FIELDS
                if field in result
            }
    return _x64_biome_config(biome_id)


def _x64_hardware_tier_name(tier: int) -> str:
    profiles = getattr(render_preset_library, "HARDWARE_TIERS", {})
    if isinstance(profiles, Mapping):
        for name, profile in profiles.items():
            if isinstance(profile, Mapping) and profile.get("value") == tier:
                return str(name)
    return f"tier{tier}"


def _resolve_biome_alias(preset_id: Any) -> Any:
    """Resolve both mapping-style and legacy tuple-style biome aliases."""
    aliases = getattr(render_preset_library, "BIOME_PRESET_ALIASES", {})
    if not isinstance(preset_id, str):
        return preset_id
    if isinstance(aliases, Mapping):
        return aliases.get(preset_id, preset_id)
    if isinstance(aliases, (tuple, list, set)) and preset_id in aliases:
        # The legacy catalog exposes the sole alias as ``abyss_blood_moon``.
        # Keep the canonical v0.7 identifier on all new payloads.
        return "blood_moon" if "blood_moon" in BIOME_MOODS else preset_id
    return preset_id


def _export_library_map_config(preset_id: str, tier: Optional[int]) -> Dict[str, Any]:
    """Call W22's exporter across its old and new signatures defensively."""
    exporter = getattr(render_preset_library, "export_map_render_config", None)
    if not callable(exporter):
        return {"preset_id": preset_id, "force_hw_tier": tier if tier is not None else -1}
    attempts = [(preset_id, tier)] if tier is not None else []
    attempts.append((preset_id,))
    for args in attempts:
        try:
            result = exporter(*args)
        except Exception:
            continue
        if isinstance(result, Mapping):
            return deepcopy(dict(result))
    keyword_attempts = [{"preset_id": preset_id}]
    if tier is not None:
        keyword_attempts = [
            {"preset_id": preset_id, "hw_tier": tier},
            {"preset_id": preset_id, "force_hw_tier": tier},
            {"preset_id": preset_id},
        ]
    for kwargs in keyword_attempts:
        try:
            result = exporter(**kwargs)
        except Exception:
            continue
        if isinstance(result, Mapping):
            return deepcopy(dict(result))
    return {"preset_id": preset_id, "force_hw_tier": tier if tier is not None else -1}


def _diablo4_mood(preset_name: str) -> Dict[str, Any]:
    preset = render_preset_library.get_preset(preset_name)
    params = preset["render_params"]
    nextgen = preset["v060_config"]
    tier_name = preset["recommended_gpu_tier"]
    tier_values = getattr(render_preset_library, "HARDWARE_TIER_VALUES", {})
    tier_value = tier_values.get(tier_name, -1) if isinstance(tier_values, Mapping) else -1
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


def _safe_finite(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


def _biome_mood(preset_id: str) -> Dict[str, Any]:
    config = _export_library_map_config(preset_id, None)
    source_presets = getattr(render_preset_library, "BIOME_PRESETS", {})
    source = source_presets.get(preset_id, {}) if isinstance(source_presets, Mapping) else {}
    biome_config = source.get("biome_config", {}) if isinstance(source, Mapping) else {}
    if not isinstance(biome_config, Mapping):
        biome_config = {}
    csm_strength = _safe_finite(config.get("csm_shadow_strength", 0.0), 0.0)
    ssao_strength = _safe_finite(config.get("ssao_strength", 0.0), 0.0)
    fog_density = _safe_finite(config.get("height_fog_density", 0.0), 0.0)
    water_enhance = _safe_finite(config.get("water_enhance", biome_config.get("water_enhance", 0.0)), 0.0)
    return {
        "name": f"{preset_id} (Diablo 4 biome)",
        "tone_mapper": "ACES" if preset_id == "vanilla_2002" else "AgX",
        "fxaa": {"enabled": preset_id != "vanilla_2002", "subpixel": 0.65},
        "sscs": {"enabled": csm_strength > 0.0,
                 "strength": min(1.0, csm_strength), "sun_angle": 35.0},
        "hbao": {"enabled": ssao_strength > 0.0,
                 "strength": min(1.0, ssao_strength)},
        "god_rays": {"enabled": fog_density > 0.0,
                      "intensity": min(1.0, fog_density)},
        "ssr": {"enabled": preset_id == "hawezar_swamp",
                "strength": min(1.0, water_enhance)},
        "lut": f"Diablo4_{preset_id}", "cas": 0.0,
        "bloom": "Diablo 4 Biome", "volumetric": "Biome Fog",
        "lighting_profile": preset_id,
        "csm_shadow_strength": round(csm_strength * 100),
        "pbr_strength": 0 if preset_id == "vanilla_2002" else 80,
        "aa_mode": 0 if preset_id == "vanilla_2002" else 3,
        "grass_density": round(_safe_finite(config.get("grass_density", 0.0), 0.0) * 100),
        "volumetric_light": round(fog_density * 100),
        "water_reflection": 100 if preset_id == "hawezar_swamp" else 0,
        "agx_tonemap": preset_id != "vanilla_2002",
        "force_hw_tier": config.get("force_hw_tier", -1),
        "gpu_budget": {"preset": "Off", "target_ms": None, "target_fps": None},
        "passthrough": preset_id == "vanilla_2002",
    }


BIOME_MOODS: Dict[str, Dict[str, Any]] = {
    preset_id: _biome_mood(preset_id)
    for preset_id in render_preset_library.BIOME_PRESET_NAMES
}
_ALL_MOODS = {**MOODS, **DIABLO4_MOODS, **BIOME_MOODS}
_MOOD_ALIASES.update({mood["name"]: mood_id for mood_id, mood in DIABLO4_MOODS.items()})
_MOOD_ALIASES.update({mood["name"]: mood_id for mood_id, mood in BIOME_MOODS.items()})

_HARDWARE_TIER_OPTIONS = tuple(getattr(render_preset_library, "HARDWARE_TIERS", {}).items())


def _finite(value: Any, name: str) -> float:
    """Return a finite float, rejecting NaN and infinity explicitly."""
    if isinstance(value, bool):
        raise ValueError(f"{name} must be numeric")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _clamp(value: Any, low: float, high: float, name: str) -> float:
    return max(low, min(high, _finite(value, name)))


def _hardware_profile(tier: Any) -> Dict[str, Any]:
    """Return a JSON-safe hardware preview profile for a tier value."""
    if isinstance(tier, bool):
        number = -1
    else:
        try:
            numeric_tier = float(tier)
            number = int(numeric_tier) if math.isfinite(numeric_tier) and numeric_tier.is_integer() else -1
        except (TypeError, ValueError, OverflowError):
            number = -1
    if number in _HARDWARE_SIMULATION_PROFILES:
        return deepcopy(_HARDWARE_SIMULATION_PROFILES[number]) | {"value": number}
    return {
        "label": "Auto / renderer default", "vram_budget_mib": None,
        "passes": (), "low_end_fallback": False, "opengl2_fallback": False,
        "value": -1,
    }


class QtModernLookdevPanel(QWidget):
    """Modern LookDev Studio panel with preset cards and live render controls."""

    config_applied = Signal(dict)
    split_compare_changed = Signal(float)
    map_render_config_exported = Signal(dict)
    x64_lookdev_preset_exported = Signal(dict)
    redline_warning_changed = Signal(list)

    def __init__(self, bridge: Any = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self._mood_id = "reforged_hd"
        self._lookdev_meta: Dict[str, Any] = {}
        self._last_map_render_config: Dict[str, Any] = {}
        self._last_map_render_path: Optional[str] = None
        self._last_x64_preset_path: Optional[str] = None
        self._map_directory: Optional[Path] = None
        self._x64_biome_id = 0
        self._x64_ambient_rgb: List[float] = []
        self._x64_agx_exposure = 0.72
        self._x64_bloom_threshold = 1.30
        self._redline_warnings: List[str] = []
        self._building = True
        self._live_apply_timer = QTimer(self)
        self._live_apply_timer.setSingleShot(True)
        self._live_apply_timer.setInterval(40)
        self._live_apply_timer.timeout.connect(self._apply_current)
        self._build_ui()
        self._set_x64_config(_x64_mode3_config(self._x64_biome_id))
        self._building = False
        self._apply_config(MOODS[self._mood_id], dispatch=False)

    def closeEvent(self, event) -> None:
        """Stop deferred live-apply work before the panel is destroyed."""
        try:
            self._live_apply_timer.stop()
        except (AttributeError, RuntimeError):
            pass
        try:
            super().closeEvent(event)
        except (AttributeError, RuntimeError):
            if event is not None:
                event.accept()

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

        biome_box = QGroupBox("Diablo 4 Biome Quick Switch")
        biome_layout = QVBoxLayout(biome_box)
        self.biome_cards: Dict[str, QPushButton] = {}
        for row_ids in (render_preset_library.BIOME_PRESET_NAMES[:3],
                        render_preset_library.BIOME_PRESET_NAMES[3:]):
            card_row = QHBoxLayout()
            for preset_id in row_ids:
                card = QPushButton(BIOME_MOODS[preset_id]["name"])
                card.setCheckable(True)
                card.setProperty("moodCard", "true")
                card.setProperty("biome_id", preset_id)
                card.clicked.connect(lambda _checked=False, pid=preset_id: self.apply_biome_preset(pid))
                self.biome_cards[preset_id] = card
                card_row.addWidget(card)
            biome_layout.addLayout(card_row)
        biome_row = QHBoxLayout()
        self.biome_preset_combo = QComboBox()
        for preset_id in render_preset_library.BIOME_PRESET_NAMES:
            self.biome_preset_combo.addItem(BIOME_MOODS[preset_id]["name"], preset_id)
        biome_row.addWidget(self.biome_preset_combo, 1)
        biome_apply_button = QPushButton("Apply Biome")
        biome_apply_button.clicked.connect(self._apply_selected_biome)
        biome_row.addWidget(biome_apply_button)
        biome_export_button = QPushButton("Export Map Render Config")
        biome_export_button.clicked.connect(self._export_selected_map_config)
        biome_row.addWidget(biome_export_button)
        biome_layout.addLayout(biome_row)
        content_layout.addWidget(biome_box)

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
        self.exposure_slider = self._slider(-400, 400)
        form.addRow("Diablo 4 Exposure EV", self._slider_with_value(self.exposure_slider, "EV", scale=100.0))

        self.grass_saturation_slider = self._slider(0, 200)
        form.addRow("Grass Saturation", self._slider_with_value(self.grass_saturation_slider, "%"))
        form.addRow("次世代水面 SSR 与焦散", self._slider_with_value(self.water_reflection_slider, "%"))

        self.agx_tonemap_toggle = QCheckBox("AgX 电影色调映射")
        form.addRow(self.agx_tonemap_toggle)

        self.gpu_budget_combo = QComboBox()
        self.gpu_budget_combo.addItems(list(_BUDGETS))
        form.addRow("GPU Budget Target", self.gpu_budget_combo)

        self.force_hw_tier_combo = QComboBox()
        for tier_id, tier_value in _HARDWARE_SIMULATION_OPTIONS:
            profile = _hardware_profile(tier_value)
            label = profile["label"]
            if profile["vram_budget_mib"] is not None:
                label = f'{label} · {profile["vram_budget_mib"]} MiB'
            self.force_hw_tier_combo.addItem(label, tier_value)
            index = self.force_hw_tier_combo.count() - 1
            self.force_hw_tier_combo.setItemData(index, tier_id, Qt.UserRole + 1)
            passes = ", ".join(profile["passes"]) or "none"
            fallback = "OpenGL2/low-end fallback" if profile["opengl2_fallback"] else "full renderer path"
            self.force_hw_tier_combo.setItemData(index, f"Passes: {passes}; {fallback}", Qt.ToolTipRole)
        form.addRow("Force Hardware Tier", self.force_hw_tier_combo)
        self.hardware_tier_info_label = QLabel()
        self.hardware_tier_info_label.setWordWrap(True)
        form.addRow("Hardware Preview", self.hardware_tier_info_label)
        self.hardware_passes_label = QLabel()
        self.hardware_passes_label.setWordWrap(True)
        form.addRow("Enabled Passes", self.hardware_passes_label)
        self.hardware_fallback_label = QLabel()
        self.hardware_fallback_label.setWordWrap(True)
        form.addRow("Fallback", self.hardware_fallback_label)
        content_layout.addWidget(controls_box)

        x64_box = QGroupBox("v2.0 64-bit Mode 3 LookDev")
        x64_form = QFormLayout(x64_box)
        self.takeover_mode_combo = QComboBox()
        for mode_value, mode_name in X64_TAKEOVER_MODES.items():
            self.takeover_mode_combo.addItem(mode_name, mode_value)
        self.takeover_mode_combo.setCurrentIndex(
            self.takeover_mode_combo.findData(X64_MODE_3)
        )
        x64_form.addRow("Renderer Mode", self.takeover_mode_combo)
        self.full_world_bypass_toggle = QCheckBox("Enable FULL_WORLD_BYPASS")
        self.full_world_bypass_toggle.setChecked(True)
        x64_form.addRow(self.full_world_bypass_toggle)

        self.x64_biome_combo = QComboBox()
        for biome_id, biome in sorted(
            X64_BIOME_PRESETS.items() if isinstance(X64_BIOME_PRESETS, Mapping) else ()
        ):
            canonical_id = next(
                (key for key, value in X64_CANONICAL_TO_ID.items() if value == int(biome_id)),
                "",
            )
            label = canonical_id or (
                biome.get("name", f"Biome {biome_id}")
                if isinstance(biome, Mapping) else f"Biome {biome_id}"
            )
            self.x64_biome_combo.addItem(str(label), int(biome_id))
        if self.x64_biome_combo.count() == 0:
            for biome_id in range(5):
                self.x64_biome_combo.addItem(f"Biome {biome_id}", biome_id)
        x64_form.addRow("x64 Biome", self.x64_biome_combo)

        self.sun_elevation_slider = self._slider(300, 450)
        x64_form.addRow(
            "Sun Elevation",
            self._slider_with_value(self.sun_elevation_slider, "degrees", scale=10.0),
        )

        self.froxel_fog_density_slider = self._slider(0, 1000)
        x64_form.addRow(
            "Froxel Volumetric Fog Density",
            self._slider_with_value(self.froxel_fog_density_slider, "density", scale=1000.0),
        )

        self.terrain_wetness_slider = self._slider(0, 100)
        x64_form.addRow(
            "Terrain Wetness",
            self._slider_with_value(self.terrain_wetness_slider, "%"),
        )

        self.brazier_temp_k_slider = self._slider(2200, 3200)
        x64_form.addRow(
            "Brazier Color Temperature",
            self._slider_with_value(self.brazier_temp_k_slider, "K", scale=1.0),
        )

        self.x64_hardware_quality_combo = QComboBox()
        for label, tier in X64_HARDWARE_QUALITY_OPTIONS:
            self.x64_hardware_quality_combo.addItem(label, tier)
        self.x64_hardware_quality_combo.setCurrentIndex(
            self.x64_hardware_quality_combo.findData(4)
        )
        x64_form.addRow("x64 Hardware Quality", self.x64_hardware_quality_combo)

        self.x64_hardware_quality_label = QLabel()
        self.x64_hardware_quality_label.setWordWrap(True)
        x64_form.addRow("Quality Preview", self.x64_hardware_quality_label)

        self.export_x64_preset_button = QPushButton("Export x64_lookdev_preset.json")
        self.export_x64_preset_button.setProperty("accent", "primary")
        self.export_x64_preset_button.clicked.connect(self._export_x64_lookdev_preset)
        x64_form.addRow(self.export_x64_preset_button)
        content_layout.addWidget(x64_box)

        redline_box = QGroupBox("Diablo 4 Art Red Lines")
        redline_layout = QVBoxLayout(redline_box)
        self.redline_warning_label = QLabel("No active warnings")
        self.redline_warning_label.setWordWrap(True)
        redline_layout.addWidget(self.redline_warning_label)
        content_layout.addWidget(redline_box)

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
        self.exposure = self.exposure_slider
        self.grass_saturation = self.grass_saturation_slider
        self.agx_tonemap = self.agx_tonemap_toggle
        self.gpu_budget_target = self.gpu_budget_combo
        self.gpu_budget_selector = self.gpu_budget_combo
        self.force_hw_tier = self.force_hw_tier_combo
        self.force_hw_tier_selector = self.force_hw_tier_combo
        self.split_slider = self.split_compare_slider
        self.split_compare_wipe = self.split_compare_slider
        self.mood_cards = self.mood_buttons
        self.diablo4_biome_cards = self.biome_cards
        self.diablo4_biome_combo = self.biome_preset_combo
        self.biome_preset_selector = self.biome_preset_combo
        self.hw_tier_preview_selector = self.force_hw_tier_combo
        self.map_render_config_button = biome_export_button
        self.export_map_config_button = biome_export_button
        self.x64_mode_combo = self.takeover_mode_combo
        self.mode_combo = self.takeover_mode_combo
        self.takeover_mode = self.takeover_mode_combo
        self.mode3_toggle = self.full_world_bypass_toggle
        self.x64_biome_selector = self.x64_biome_combo
        self.sun_elevation = self.sun_elevation_slider
        self.sun_elevation_deg = self.sun_elevation_slider
        self.x64_sun_elevation_slider = self.sun_elevation_slider
        self.fog_density_slider = self.froxel_fog_density_slider
        self.froxel_fog_slider = self.froxel_fog_density_slider
        self.froxel_volumetric_fog_density_slider = self.froxel_fog_density_slider
        self.fog_density = self.froxel_fog_density_slider
        self.terrain_wetness = self.terrain_wetness_slider
        self.wetness_slider = self.terrain_wetness_slider
        self.wetness = self.terrain_wetness_slider
        self.brazier_temp_slider = self.brazier_temp_k_slider
        self.brazier_color_temperature_slider = self.brazier_temp_k_slider
        self.brazier_temp_k = self.brazier_temp_k_slider
        self.brazier_color_temperature = self.brazier_temp_k_slider
        self.quality_tier_combo = self.x64_hardware_quality_combo
        self.hardware_quality_combo = self.x64_hardware_quality_combo
        self.hardware_quality_selector = self.x64_hardware_quality_combo
        self.x64_quality_tier_combo = self.x64_hardware_quality_combo
        self.x64_export_button = self.export_x64_preset_button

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
            self.exposure_slider,
            self.grass_saturation_slider,
            self.agx_tonemap_toggle,
            self.gpu_budget_combo,
        ):
            if isinstance(widget, QComboBox):
                widget.currentTextChanged.connect(self._on_live_control_changed)
            elif isinstance(widget, QCheckBox):
                widget.stateChanged.connect(self._on_live_control_changed)
            else:
                widget.valueChanged.connect(self._on_live_control_changed)
        for widget in (
            self.takeover_mode_combo,
            self.full_world_bypass_toggle,
            self.x64_biome_combo,
            self.sun_elevation_slider,
            self.froxel_fog_density_slider,
            self.terrain_wetness_slider,
            self.brazier_temp_k_slider,
            self.x64_hardware_quality_combo,
        ):
            if isinstance(widget, QComboBox):
                widget.currentTextChanged.connect(self._on_x64_control_changed)
            elif isinstance(widget, QCheckBox):
                widget.stateChanged.connect(self._on_x64_control_changed)
            else:
                widget.valueChanged.connect(self._on_x64_control_changed)
        self.force_hw_tier_combo.currentIndexChanged.connect(self._on_hardware_tier_changed)
        self.takeover_mode_combo.currentIndexChanged.connect(self._sync_full_world_bypass_toggle)
        self.full_world_bypass_toggle.stateChanged.connect(self._on_full_world_bypass_toggled)
        self.x64_biome_combo.currentIndexChanged.connect(self._on_x64_biome_changed)
        self._update_hardware_preview()
        self._update_x64_hardware_preview()
        self._update_redline_warnings()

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
            self._update_hardware_preview()
            self._update_x64_hardware_preview()
            self._update_redline_warnings()
            self._live_apply_timer.start()

    def _on_x64_control_changed(self, *_args: Any) -> None:
        """Apply x64-only controls without mutating legacy LookDev state."""
        if self._building:
            return
        self._update_x64_hardware_preview()
        try:
            payload = self._x64_lookdev_payload(self._x64_biome_id)
        except (TypeError, ValueError, KeyError):
            return
        self._dispatch("render.apply_x64_lookdev", payload)

    def hardware_tier_details(self, tier: Optional[Any] = None) -> Dict[str, Any]:
        """Return the active VRAM cap, passes, and fallback state."""
        value = self.force_hw_tier_combo.currentData() if tier is None else tier
        profile = _hardware_profile(value)
        profile["passes"] = list(profile.get("passes", ()))
        profile["vram_budget_mib"] = profile.get("vram_budget_mib")
        return profile

    def _on_hardware_tier_changed(self, *_args: Any) -> None:
        if self._building:
            return
        self._lookdev_meta["passthrough"] = False
        self._update_hardware_preview()
        self._update_redline_warnings()
        self._live_apply_timer.start()

    def _current_x64_config(self) -> Dict[str, Any]:
        """Read the additive renderer_x64 controls as JSON-safe primitives."""
        base = _x64_biome_config(self._x64_biome_id)
        ambient = self._x64_ambient_rgb or base.get("ambient_rgb", [0.18, 0.22, 0.30])
        return {
            "sun_elevation_deg": self.sun_elevation_slider.value() / 10.0,
            "fog_density": self.froxel_fog_density_slider.value() / 1000.0,
            "wetness": self.terrain_wetness_slider.value() / 100.0,
            "ambient_rgb": [float(channel) for channel in ambient],
            "brazier_temp_k": float(self.brazier_temp_k_slider.value()),
            "agx_exposure": float(self._x64_agx_exposure),
            "bloom_threshold": float(self._x64_bloom_threshold),
        }

    def _set_x64_config(self, cfg: Mapping[str, Any]) -> None:
        """Apply x64 values to widgets, clamping only at the UI boundary."""
        self.sun_elevation_slider.setValue(round(_clamp(
            cfg.get("sun_elevation_deg", 35.0), 30.0, 45.0, "sun_elevation_deg") * 10.0))
        self.froxel_fog_density_slider.setValue(round(_clamp(
            cfg.get("fog_density", cfg.get("froxel_fog_density", 0.02)),
            0.0, 1.0, "fog_density") * 1000.0))
        self.terrain_wetness_slider.setValue(round(_clamp(
            cfg.get("wetness", cfg.get("terrain_wetness", 0.25)),
            0.0, 1.0, "wetness") * 100.0))
        self.brazier_temp_k_slider.setValue(round(_clamp(
            cfg.get("brazier_temp_k", cfg.get("brazier_color_temperature", 2600.0)),
            2200.0, 3200.0, "brazier_temp_k")))
        ambient = cfg.get("ambient_rgb", self._x64_ambient_rgb or [0.18, 0.22, 0.30])
        if isinstance(ambient, (list, tuple)) and len(ambient) == 3:
            self._x64_ambient_rgb = [
                _clamp(channel, 0.0, 1.0, f"ambient_rgb[{index}]")
                for index, channel in enumerate(ambient)
            ]
        self._x64_agx_exposure = _clamp(
            cfg.get("agx_exposure", self._x64_agx_exposure), 0.1, 4.0, "agx_exposure")
        self._x64_bloom_threshold = _clamp(
            cfg.get("bloom_threshold", self._x64_bloom_threshold),
            1.25, 4.0, "bloom_threshold")

    def _on_x64_biome_changed(self, index: int) -> None:
        if self._building or index < 0:
            return
        value = self.x64_biome_combo.itemData(index)
        if isinstance(value, bool) or not isinstance(value, int):
            return
        if value not in X64_BIOME_PRESETS:
            return
        self._x64_biome_id = value
        self._set_x64_config(_x64_mode3_config(value))
        self._update_x64_hardware_preview()
        self._on_x64_control_changed()

    def _update_x64_hardware_preview(self) -> None:
        if not hasattr(self, "x64_hardware_quality_label"):
            return
        tier = self.x64_hardware_quality_combo.currentData()
        if isinstance(tier, bool) or not isinstance(tier, int) or tier not in range(5):
            tier = 4
        profile = _hardware_profile(tier)
        self.x64_hardware_quality_label.setText(
            f"{profile['label']} · {profile['vram_budget_mib']} MiB VRAM cap"
        )

    def set_takeover_mode(self, mode: Any, *, dispatch: bool = False) -> int:
        """Select a renderer takeover mode, including v2.0 Mode 3."""
        if isinstance(mode, bool):
            raise TypeError("takeover_mode must be an integer mode")
        try:
            value = int(_finite(mode, "takeover_mode"))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("takeover_mode must be an integer from 0 to 3") from exc
        if float(mode) != value or value not in X64_TAKEOVER_MODES:
            raise ValueError("takeover_mode must be an integer from 0 to 3")
        index = self.takeover_mode_combo.findData(value)
        if index < 0:
            raise ValueError(f"Unknown takeover_mode: {value}")
        self.takeover_mode_combo.blockSignals(True)
        try:
            self.takeover_mode_combo.setCurrentIndex(index)
        finally:
            self.takeover_mode_combo.blockSignals(False)
        if hasattr(self, "full_world_bypass_toggle"):
            self.full_world_bypass_toggle.blockSignals(True)
            try:
                self.full_world_bypass_toggle.setChecked(value == X64_MODE_3)
            finally:
                self.full_world_bypass_toggle.blockSignals(False)
        if dispatch and not self._building:
            self._apply_current()
        return value

    def _on_full_world_bypass_toggled(self, state: int) -> None:
        if self._building:
            return
        self.set_takeover_mode(X64_MODE_3 if bool(state) else 2)
        self._on_x64_control_changed()

    def _sync_full_world_bypass_toggle(self, index: int) -> None:
        if self._building or index < 0:
            return
        value = self.takeover_mode_combo.itemData(index)
        if isinstance(value, int) and not isinstance(value, bool):
            self.full_world_bypass_toggle.blockSignals(True)
            try:
                self.full_world_bypass_toggle.setChecked(value == X64_MODE_3)
            finally:
                self.full_world_bypass_toggle.blockSignals(False)

    def _update_hardware_preview(self) -> None:
        if not hasattr(self, "hardware_tier_info_label"):
            return
        details = self.hardware_tier_details()
        budget = details["vram_budget_mib"]
        self.hardware_tier_info_label.setText(
            "Auto" if budget is None else f"{details['label']} · VRAM cap {budget} MiB"
        )
        passes = details["passes"]
        self.hardware_passes_label.setText(", ".join(passes) if passes else "None (passthrough)")
        if details["opengl2_fallback"]:
            status = "Enabled · low-end and OpenGL 2 fallback"
        elif details["low_end_fallback"]:
            status = "Enabled · low-end fallback"
        else:
            status = "Disabled · full pass set"
        self.hardware_fallback_label.setText(status)

    def evaluate_redline_warnings(self, config: Optional[Mapping[str, Any]] = None) -> List[str]:
        """Return immediate Diablo 4 art-direction warnings for the current values."""
        cfg = dict(config) if isinstance(config, Mapping) else self.export_config()
        def number(name: str, default: float = 0.0) -> float:
            try:
                return _finite(cfg.get(name, default), name)
            except (TypeError, ValueError):
                return default
        warnings: List[str] = []
        exposure = number("exposure")
        grass_saturation = number("grass_saturation", 1.0)
        grass_density = number("grass_density")
        if exposure > 1.5:
            warnings.append("Exposure is too high. Lower EV to protect the Diablo 4 dark range.")
        if exposure > 1.0 and (number("pbr_strength") >= 85 or number("volumetric_light") >= 90):
            warnings.append("Highlight clipping risk. Reduce exposure, PBR, or volumetric light.")
        if grass_saturation > 1.10 and grass_density >= 45:
            warnings.append("Grass saturation is too high for the Diablo 4 art direction.")
        if number("water_reflection") >= 95:
            warnings.append("Water reflection is near full scale and may clip bright highlights.")
        changed = warnings != self._redline_warnings
        self._redline_warnings = warnings
        if hasattr(self, "redline_warning_label"):
            self.redline_warning_label.setText("\n".join(warnings) if warnings else "No active warnings")
            self.redline_warning_label.setStyleSheet(
                "color: #ff6b6b; font-weight: 600;" if warnings else "color: #8bd5a8;"
            )
        if changed:
            self.redline_warning_changed.emit(list(warnings))
        return list(warnings)

    def _update_redline_warnings(self) -> None:
        if hasattr(self, "redline_warning_label"):
            self.evaluate_redline_warnings()

    def _apply_current(self) -> None:
        config = self.export_config()
        self._dispatch("render.apply_nextgen_lookdev", config)
        if self._map_directory is not None:
            self.export_map_render_config(map_directory=self._map_directory)
        self.config_applied.emit(deepcopy(config))

    def _dispatch(self, command: str, payload: Dict[str, Any]) -> None:
        sender = getattr(self.bridge, "send_command", None)
        if callable(sender):
            try:
                connected = getattr(self.bridge, "connected", True)
                if callable(connected):
                    connected = connected()
                if not bool(connected):
                    return
                sender(command, deepcopy(payload))
            except TypeError:
                try:
                    sender({"type": command, **deepcopy(payload)})
                except Exception:
                    return
            except Exception:
                # A disconnected bridge must never make the offscreen panel fail.
                return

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
        for card in getattr(self, "biome_cards", {}).values():
            card.setChecked(False)
        self._apply_config(_ALL_MOODS[key], dispatch=False)
        if key not in BIOME_MOODS:
            self.set_takeover_mode(0)
            self._set_x64_config({
                "sun_elevation_deg": 35.0, "fog_density": 0.0, "wetness": 0.0,
                "ambient_rgb": [0.14, 0.14, 0.14], "brazier_temp_k": 2600.0,
                "agx_exposure": 1.0, "bloom_threshold": render_preset_library.BLOOM_THRESHOLD_MIN,
            })
        config = self.export_config()
        self._dispatch("render.apply_nextgen_lookdev", config)
        self.config_applied.emit(deepcopy(config))
        return config

    def apply_biome_preset(self, preset_id: str, *, dispatch: bool = True) -> Dict[str, Any]:
        """Apply one of the v0.7.0 biome moods without opening a dialog."""
        preset_id = _resolve_biome_alias(preset_id)
        if preset_id not in BIOME_MOODS:
            raise KeyError(preset_id)
        if self.biome_preset_combo is not None:
            index = self.biome_preset_combo.findData(preset_id)
            if index >= 0:
                self.biome_preset_combo.blockSignals(True)
                try:
                    self.biome_preset_combo.setCurrentIndex(index)
                finally:
                    self.biome_preset_combo.blockSignals(False)
        for card_id, card in getattr(self, "biome_cards", {}).items():
            card.setChecked(card_id == preset_id)
        self._mood_id = preset_id
        self._apply_config(BIOME_MOODS[preset_id], dispatch=False)
        if preset_id == "vanilla_2002":
            self.set_takeover_mode(0)
            self._set_x64_config({
                "sun_elevation_deg": 35.0, "fog_density": 0.0, "wetness": 0.0,
                "ambient_rgb": [0.14, 0.14, 0.14], "brazier_temp_k": 2600.0,
                "agx_exposure": 1.0, "bloom_threshold": render_preset_library.BLOOM_THRESHOLD_MIN,
            })
        else:
            self.set_takeover_mode(X64_MODE_3)
            mapped_id = X64_CANONICAL_TO_ID.get(preset_id)
            if mapped_id is not None:
                self._x64_biome_id = mapped_id
                self._set_x64_config(_x64_mode3_config(mapped_id))
        result = self.export_config()
        if dispatch:
            self._dispatch("render.apply_nextgen_lookdev", result)
        self.config_applied.emit(deepcopy(result))
        return result

    def _apply_selected_biome(self) -> Dict[str, Any]:
        preset_id = self.biome_preset_combo.currentData()
        if not isinstance(preset_id, str) or not preset_id:
            return self.export_config()
        return self.apply_biome_preset(preset_id)

    def export_map_render_config(self, preset_id: Optional[str] = None,
                                 hw_tier: Optional[Any] = None,
                                 map_directory: Optional[Any] = None) -> Dict[str, Any]:
        """Export, optionally persist, and hot-push a JSON-safe map config."""
        selected = preset_id if isinstance(preset_id, str) and preset_id else self.biome_preset_combo.currentData()
        selected = _resolve_biome_alias(selected)
        if not isinstance(selected, str) or selected not in BIOME_MOODS:
            selected = next(iter(BIOME_MOODS), "vanilla_2002")
        tier = self.force_hw_tier_combo.currentData() if hw_tier is None else hw_tier
        if isinstance(tier, str):
            tier_values = getattr(render_preset_library, "HARDWARE_TIER_VALUES", {})
            library_value = tier_values.get(tier, tier) if isinstance(tier_values, Mapping) else tier
            tier = _HARDWARE_SIMULATION_VALUE_BY_ID.get(tier, library_value)
        try:
            tier_value = _finite(tier, "force_hw_tier")
            tier_number = int(tier_value) if tier_value.is_integer() else -1
        except (TypeError, ValueError):
            tier_number = -1
        if tier_number not in {-1, 0, 1, 2, 3, 4}:
            tier_number = -1
        config = _export_library_map_config(selected, tier_number)
        config.setdefault("preset_id", selected)
        config["force_hw_tier"] = tier_number
        config["hardware_preview"] = self.hardware_tier_details(tier_number)
        config["studio_lookdev"] = self.export_config()
        self._last_map_render_config = deepcopy(config)
        self.map_render_config_exported.emit(deepcopy(config))
        self._dispatch("render.apply_map_render_config", config)
        if map_directory is not None:
            try:
                directory = Path(str(map_directory)).expanduser()
                self._map_directory = directory
                directory.mkdir(parents=True, exist_ok=True)
                path = directory / "studio_map_render_config.json"
                path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                self._last_map_render_path = str(path)
                self._dispatch("render.map_render_config_exported", {
                    "path": str(path), "config": deepcopy(config),
                })
            except (OSError, TypeError, ValueError):
                self._last_map_render_path = None
        return config

    def set_map_directory(self, directory: Optional[Any]) -> Optional[str]:
        """Set or clear the directory used by subsequent live parameter pushes."""
        if directory is None or str(directory).strip() == "":
            self._map_directory = None
            return None
        self._map_directory = Path(str(directory)).expanduser()
        return str(self._map_directory)

    def export_map_render_config_to_directory(self, directory: Any,
                                              preset_id: Optional[str] = None,
                                              hw_tier: Optional[Any] = None) -> Dict[str, Any]:
        """Compatibility convenience wrapper for map-directory export."""
        return self.export_map_render_config(preset_id, hw_tier, map_directory=directory)

    def _export_selected_map_config(self) -> Dict[str, Any]:
        return self.export_map_render_config()

    def apply_x64_biome_preset(self, biome_id: int, *, dispatch: bool = True) -> Dict[str, Any]:
        """Apply one of the five renderer_x64 v2.0 biome presets."""
        if isinstance(biome_id, bool) or not isinstance(biome_id, int):
            raise TypeError("x64 biome_id must be an integer in the range 0..4")
        if biome_id not in range(5):
            raise KeyError(biome_id)
        # Use the core exporter when available so invalid or incomplete catalog
        # records fail at the same boundary as headless x64 callers.
        config = _x64_mode3_config(biome_id)
        self._building = True
        try:
            self._x64_biome_id = biome_id
            index = self.x64_biome_combo.findData(biome_id)
            if index >= 0:
                self.x64_biome_combo.setCurrentIndex(index)
            self.takeover_mode_combo.setCurrentIndex(
                self.takeover_mode_combo.findData(X64_MODE_3)
            )
            self._set_x64_config(config)
        finally:
            self._building = False
        result = self.export_config()
        if dispatch:
            self._dispatch("render.apply_x64_lookdev", self._x64_lookdev_payload(biome_id))
        self.config_applied.emit(deepcopy(result))
        return result

    def _x64_lookdev_payload(self, biome_id: Optional[int] = None) -> Dict[str, Any]:
        selected = self._x64_biome_id if biome_id is None else biome_id
        if isinstance(selected, bool) or not isinstance(selected, int):
            raise TypeError("x64 biome_id must be an integer in the range 0..4")
        if selected not in range(5):
            raise ValueError("x64 biome_id must be in the range 0..4")
        mode_data = self.takeover_mode_combo.currentData()
        mode = int(mode_data) if isinstance(mode_data, int) and not isinstance(mode_data, bool) else X64_MODE_3
        quality_data = self.x64_hardware_quality_combo.currentData()
        quality = int(quality_data) if isinstance(quality_data, int) and not isinstance(quality_data, bool) else 4
        values = self._current_x64_config()
        canonical_id = next(
            (key for key, value in X64_CANONICAL_TO_ID.items() if value == selected),
            "vanilla_2002",
        )
        payload = {
            "schema_version": 1,
            "renderer_version": "2.0",
            "takeover_mode": mode,
            "takeover_mode_name": X64_TAKEOVER_MODES[mode],
            "mode": mode,
            "x64_mode": mode,
            "mode_name": X64_TAKEOVER_MODES[mode],
            "render_mode": X64_TAKEOVER_MODES[mode],
            "mode3": mode == X64_MODE_3,
            "biome_id": selected,
            "x64_biome_id": selected,
            "canonical_preset_id": canonical_id,
            "force_hw_tier": quality,
            "x64_hardware_quality": quality,
            "hardware_quality_tier": quality,
            "quality_tier": quality,
            "hardware_tier": _x64_hardware_tier_name(quality),
            **values,
            "sun_elevation": values["sun_elevation_deg"],
            "froxel_fog_density": values["fog_density"],
            "froxel_volumetric_fog_density": values["fog_density"],
            "terrain_wetness": values["wetness"],
            "brazier_color_temperature": values["brazier_temp_k"],
            "brazier_color_temperature_k": values["brazier_temp_k"],
            # renderer_x64's native reader accepts these aliases directly.
            "sun_angle_deg": values["sun_elevation_deg"],
            "ambient_color": deepcopy(values["ambient_rgb"]),
            "sun_color": [1.0, 0.96, 0.90],
            "lut_strength": 0.0 if mode == 0 else 1.0,
        }
        payload["x64_config"] = deepcopy(values)
        # Keep the file consumable by the x64 bridge and reject NaN/Inf before
        # dispatching or writing it to disk.
        json.dumps(payload, ensure_ascii=False, allow_nan=False)
        return payload

    def export_x64_lookdev_preset(
        self,
        directory: Optional[Any] = None,
        *,
        biome_id: Optional[int] = None,
        path: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Write the renderer_x64 v2.0 Mode 3 preset and return its payload."""
        if biome_id is not None:
            if isinstance(biome_id, bool) or not isinstance(biome_id, int):
                raise TypeError("x64 biome_id must be an integer in the range 0..4")
            if biome_id not in range(5):
                raise ValueError("x64 biome_id must be in the range 0..4")
            self.apply_x64_biome_preset(biome_id, dispatch=False)
        payload = self._x64_lookdev_payload(self._x64_biome_id)
        if path is None:
            destination = Path(str(directory)).expanduser() if directory is not None else (
                self._map_directory or Path.cwd()
            )
            if destination.suffix.lower() == ".json":
                path = destination
            else:
                path = destination / "x64_lookdev_preset.json"
        else:
            path = Path(str(path)).expanduser()
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        self._last_x64_preset_path = str(output_path)
        self.x64_lookdev_preset_exported.emit(deepcopy(payload))
        self._dispatch("render.apply_x64_lookdev", payload)
        self._dispatch("render.x64_lookdev_preset_exported", {
            "path": str(output_path),
            "config": deepcopy(payload),
        })
        return payload

    def export_x64_lookdev_preset_to_directory(
        self, directory: Any, biome_id: Optional[int] = None
    ) -> Dict[str, Any]:
        return self.export_x64_lookdev_preset(directory, biome_id=biome_id)

    def _export_x64_lookdev_preset(self) -> Dict[str, Any]:
        return self.export_x64_lookdev_preset()

    export_x64_preset = export_x64_lookdev_preset
    export_x64_lookdev_config = export_x64_lookdev_preset
    export_x64_preset_to_directory = export_x64_lookdev_preset_to_directory
    apply_x64_preset = apply_x64_biome_preset

    def _set_slider01(self, slider: QSlider, value: Any, name: str) -> None:
        slider.setValue(round(_clamp(value, 0.0, 1.0, name) * 100))

    def _set_angle(self, value: Any) -> None:
        self.sscs_angle_slider.setValue(round(_clamp(value, 0.0, 90.0, "sun_angle") * 10))

    def _apply_config(self, cfg: Mapping[str, Any], dispatch: bool = False) -> None:
        self._building = True
        try:
            self.tone_mapper_combo.setCurrentText(str(cfg.get("tone_mapper", "ACES")))
            def section(name: str) -> Mapping[str, Any]:
                value = cfg.get(name, {})
                return value if isinstance(value, Mapping) else {}

            fxaa = section("fxaa")
            sscs = section("sscs")
            hbao = section("hbao")
            rays = section("god_rays")
            ssr = section("ssr")
            nested_x64 = cfg.get("x64_lookdev", cfg.get("x64_config"))
            x64_cfg = nested_x64 if isinstance(nested_x64, Mapping) else {}

            def x64_value(name: str, *aliases: str, default: Any = None) -> Any:
                for source in (cfg, x64_cfg):
                    for key in (name, *aliases):
                        if key in source:
                            return source[key]
                return default

            x64_keys = {
                "takeover_mode", "mode", "x64_mode", "x64_biome_id", "biome_id", "canonical_preset_id",
                "sun_elevation_deg", "sun_elevation", "fog_density",
                "froxel_fog_density", "froxel_volumetric_fog_density", "wetness", "terrain_wetness",
                "brazier_temp_k", "brazier_color_temperature", "brazier_color_temperature_k", "ambient_rgb",
                "agx_exposure", "x64_hardware_quality",
                "hardware_quality_tier", "quality_tier",
            }
            if x64_keys.intersection(cfg) or x64_cfg:
                mode_value = x64_value("takeover_mode", "mode", "x64_mode", default=X64_MODE_3)
                self.set_takeover_mode(mode_value)
                biome_value = x64_value(
                    "x64_biome_id", "biome_id", default=self._x64_biome_id)
                if biome_value is None:
                    canonical_value = x64_value("canonical_preset_id")
                    if isinstance(canonical_value, str):
                        biome_value = X64_CANONICAL_TO_ID.get(canonical_value)
                if isinstance(biome_value, int) and not isinstance(biome_value, bool) and biome_value in range(5):
                    self._x64_biome_id = biome_value
                    biome_index = self.x64_biome_combo.findData(biome_value)
                    if biome_index >= 0:
                        self.x64_biome_combo.setCurrentIndex(biome_index)
                self._set_x64_config({
                    "sun_elevation_deg": x64_value(
                        "sun_elevation_deg", "sun_elevation", default=self.sun_elevation_slider.value() / 10.0),
                    "fog_density": x64_value(
                        "fog_density", "froxel_fog_density", "froxel_volumetric_fog_density",
                        default=self.froxel_fog_density_slider.value() / 1000.0),
                    "wetness": x64_value(
                        "wetness", "terrain_wetness", default=self.terrain_wetness_slider.value() / 100.0),
                    "brazier_temp_k": x64_value(
                        "brazier_temp_k", "brazier_color_temperature", "brazier_color_temperature_k",
                        default=self.brazier_temp_k_slider.value()),
                    "ambient_rgb": x64_value("ambient_rgb", default=self._x64_ambient_rgb),
                    "agx_exposure": x64_value("agx_exposure", default=self._x64_agx_exposure),
                    "bloom_threshold": x64_value("bloom_threshold", default=self._x64_bloom_threshold),
                })
                quality_value = x64_value(
                    "x64_hardware_quality", "hardware_quality_tier", "quality_tier", default=4)
                if isinstance(quality_value, int) and not isinstance(quality_value, bool) and quality_value in range(5):
                    quality_index = self.x64_hardware_quality_combo.findData(quality_value)
                    if quality_index >= 0:
                        self.x64_hardware_quality_combo.setCurrentIndex(quality_index)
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
            self.exposure_slider.setValue(round(_clamp(
                cfg.get("exposure", 0.0), -4.0, 4.0, "exposure") * 100))
            self.grass_saturation_slider.setValue(round(_clamp(
                cfg.get("grass_saturation", 1.0), 0.0, 2.0, "grass_saturation") * 100))
            self.agx_tonemap_toggle.setChecked(bool(cfg.get("agx_tonemap", False)))
            budget_cfg = cfg.get("gpu_budget", {})
            budget = budget_cfg.get("preset", "Off") if isinstance(budget_cfg, Mapping) else "Off"
            self.gpu_budget_combo.setCurrentText(budget if budget in _BUDGETS else "Off")
            force_hw_tier = cfg.get("force_hw_tier", -1)
            if isinstance(force_hw_tier, str):
                tier_values = getattr(render_preset_library, "HARDWARE_TIER_VALUES", {})
                library_value = tier_values.get(force_hw_tier, force_hw_tier) if isinstance(tier_values, Mapping) else force_hw_tier
                force_hw_tier = _HARDWARE_SIMULATION_VALUE_BY_ID.get(force_hw_tier, library_value)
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
            if any(bool(section(name).get("enabled", False)) for name in ("fxaa", "sscs", "hbao", "god_rays", "ssr")):
                self._lookdev_meta["passthrough"] = False
            if "split_compare" in cfg:
                self._set_split_value(cfg["split_compare"], dispatch=False)
        finally:
            self._building = False
        self._update_hardware_preview()
        self._update_x64_hardware_preview()
        self._update_redline_warnings()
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
        budget = _BUDGETS.get(budget_name, _BUDGETS["Off"])
        aa_data = self.aa_mode_combo.currentData()
        tier_data = self.force_hw_tier_combo.currentData()
        mode_data = self.takeover_mode_combo.currentData()
        x64_quality_data = self.x64_hardware_quality_combo.currentData()
        aa_mode = int(aa_data) if isinstance(aa_data, int) and not isinstance(aa_data, bool) else 0
        force_hw_tier = int(tier_data) if isinstance(tier_data, int) and not isinstance(tier_data, bool) else -1
        takeover_mode = int(mode_data) if isinstance(mode_data, int) and not isinstance(mode_data, bool) else X64_MODE_3
        x64_quality = (
            int(x64_quality_data)
            if isinstance(x64_quality_data, int) and not isinstance(x64_quality_data, bool)
            else 4
        )
        x64_config = self._current_x64_config()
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
            "aa_mode": aa_mode,
            "grass_density": self.grass_density_slider.value(),
            "volumetric_light": self.volumetric_light_slider.value(),
            "water_reflection": self.water_reflection_slider.value(),
            "exposure": self.exposure_slider.value() / 100.0,
            "grass_saturation": self.grass_saturation_slider.value() / 100.0,
            "agx_tonemap": self.agx_tonemap_toggle.isChecked(),
            "force_hw_tier": force_hw_tier,
            "hardware_preview": self.hardware_tier_details(),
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
            "redline_warnings": list(self._redline_warnings),
            # Additive renderer_x64 v2.0 Mode 3 fields.  Legacy D3D9 fields
            # above retain their original names and ranges.
            "takeover_mode": takeover_mode,
            "takeover_mode_name": X64_TAKEOVER_MODES[takeover_mode],
            "mode": takeover_mode,
            "x64_mode": takeover_mode,
            "mode_name": X64_TAKEOVER_MODES[takeover_mode],
            "render_mode": X64_TAKEOVER_MODES[takeover_mode],
            "mode3": takeover_mode == X64_MODE_3,
            "x64_biome_id": int(self._x64_biome_id),
            "sun_elevation_deg": x64_config["sun_elevation_deg"],
            "sun_elevation": x64_config["sun_elevation_deg"],
            "fog_density": x64_config["fog_density"],
            "froxel_fog_density": x64_config["fog_density"],
            "froxel_volumetric_fog_density": x64_config["fog_density"],
            "wetness": x64_config["wetness"],
            "terrain_wetness": x64_config["wetness"],
            "brazier_temp_k": x64_config["brazier_temp_k"],
            "brazier_color_temperature": x64_config["brazier_temp_k"],
            "brazier_color_temperature_k": x64_config["brazier_temp_k"],
            "ambient_rgb": deepcopy(x64_config["ambient_rgb"]),
            "agx_exposure": x64_config["agx_exposure"],
            "bloom_threshold": x64_config["bloom_threshold"],
            "x64_hardware_quality": x64_quality,
            "hardware_quality_tier": x64_quality,
            "quality_tier": x64_quality,
            "x64_lookdev": {
                "takeover_mode": takeover_mode,
                "takeover_mode_name": X64_TAKEOVER_MODES[takeover_mode],
                "biome_id": int(self._x64_biome_id),
                "hardware_quality_tier": x64_quality,
                "quality_tier": x64_quality,
                **deepcopy(x64_config),
            },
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
                if isinstance(normalized[field], bool):
                    raise TypeError(f"{field} must be numeric")
                value = _finite(normalized[field], field)
                if not 0.0 <= value <= 100.0:
                    raise ValueError(f"{field} must be between 0 and 100")
        for field, low, high in (("exposure", -4.0, 4.0), ("grass_saturation", 0.0, 2.0)):
            if field in normalized:
                if isinstance(normalized[field], bool):
                    raise TypeError(f"{field} must be numeric")
                value = _finite(normalized[field], field)
                if not low <= value <= high:
                    raise ValueError(f"{field} must be between {low} and {high}")
        if "aa_mode" in normalized:
            aa_mode = _finite(normalized["aa_mode"], "aa_mode")
            if not aa_mode.is_integer() or not 0 <= aa_mode <= 3:
                raise ValueError("aa_mode must be an integer from 0 to 3")
        if "agx_tonemap" in normalized and not isinstance(normalized["agx_tonemap"], bool):
            raise TypeError("agx_tonemap must be a boolean")
        if "force_hw_tier" in normalized:
            tier = normalized["force_hw_tier"]
            if isinstance(tier, str):
                tier_values = getattr(render_preset_library, "HARDWARE_TIER_VALUES", {})
                library_value = tier_values.get(tier, tier) if isinstance(tier_values, Mapping) else tier
                tier = _HARDWARE_SIMULATION_VALUE_BY_ID.get(tier, library_value)
                if isinstance(tier, str):
                    raise ValueError(f"Unknown force_hw_tier: {tier}")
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
        x64_nested = normalized.get("x64_lookdev", normalized.get("x64_config", {}))
        if x64_nested is None:
            x64_nested = {}
        if not isinstance(x64_nested, Mapping):
            raise TypeError("x64_lookdev must be a mapping")

        def x64_lookup(name: str, *aliases: str) -> Any:
            for key in (name, *aliases):
                if key in normalized:
                    return normalized[key]
            for key in (name, *aliases):
                if key in x64_nested:
                    return x64_nested[key]
            return None

        if any(key in normalized for key in ("takeover_mode", "mode", "x64_mode")) or x64_nested:
            mode_value = x64_lookup("takeover_mode", "mode", "x64_mode")
            if mode_value is not None:
                if isinstance(mode_value, bool):
                    raise TypeError("takeover_mode must be an integer mode")
                mode_number = _finite(mode_value, "takeover_mode")
                if not mode_number.is_integer() or int(mode_number) not in X64_TAKEOVER_MODES:
                    raise ValueError("takeover_mode must be an integer from 0 to 3")
                normalized["takeover_mode"] = int(mode_number)
        biome_value = x64_lookup("x64_biome_id", "biome_id")
        if biome_value is not None:
            if isinstance(biome_value, bool) or not isinstance(biome_value, int):
                raise TypeError("x64 biome_id must be an integer in the range 0..4")
            if biome_value not in range(5):
                raise ValueError("x64 biome_id must be in the range 0..4")
            normalized["x64_biome_id"] = int(biome_value)
        for name, aliases, low, high in (
            ("sun_elevation_deg", ("sun_elevation",), 30.0, 45.0),
            ("fog_density", ("froxel_fog_density", "froxel_volumetric_fog_density"), 0.0, 1.0),
            ("wetness", ("terrain_wetness",), 0.0, 1.0),
            ("brazier_temp_k", ("brazier_color_temperature", "brazier_color_temperature_k"), 2200.0, 3200.0),
            ("agx_exposure", (), 0.1, 4.0),
            ("bloom_threshold", (), 1.25, 4.0),
        ):
            value = x64_lookup(name, *aliases)
            if value is None:
                continue
            if isinstance(value, bool):
                raise TypeError(f"{name} must be numeric")
            number = _finite(value, name)
            if not low <= number <= high:
                raise ValueError(f"{name} must be between {low} and {high}")
        ambient = x64_lookup("ambient_rgb")
        if ambient is not None:
            if not isinstance(ambient, (list, tuple)) or len(ambient) != 3:
                raise ValueError("ambient_rgb must contain exactly three channels")
            for index, channel in enumerate(ambient):
                channel_value = _finite(channel, f"ambient_rgb[{index}]")
                if not 0.0 <= channel_value <= 1.0:
                    raise ValueError(f"ambient_rgb[{index}] must be between 0 and 1")
        quality_value = x64_lookup("x64_hardware_quality", "hardware_quality_tier", "quality_tier")
        if quality_value is not None:
            if isinstance(quality_value, bool):
                raise TypeError("x64_hardware_quality must be an integer tier")
            quality_number = _finite(quality_value, "x64_hardware_quality")
            if not quality_number.is_integer() or int(quality_number) not in range(5):
                raise ValueError("x64_hardware_quality must be one of 0, 1, 2, 3, or 4")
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


__all__ = [
    "BIOME_MOODS", "DIABLO4_MOODS", "MOODS", "QtModernLookdevPanel",
    "X64_BIOME_CONFIG_FIELDS", "X64_BIOME_PRESETS", "X64_MODE_3",
    "X64_TAKEOVER_MODES", "X64_HARDWARE_QUALITY_OPTIONS",
    "X64_CANONICAL_BIOME_IDS", "X64_CANONICAL_TO_ID",
]
