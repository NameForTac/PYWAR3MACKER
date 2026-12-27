"""Curated War3 1.27a v0.5.0 render, lighting, and VFX presets.

The module is deliberately independent from the native ctypes bridge.  Presets are
plain JSON-compatible dictionaries, which makes them suitable for offline tools and
for importing user-authored profiles into the bridge at runtime.
"""
from __future__ import annotations

import copy
import json
import math
import tempfile
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple, Union

SCHEMA_VERSION = 1
V050_VERSION = "0.5.0"
V050_STRUCT_SIZE = 68
V060_VERSION = "0.6.0"
V070_VERSION = "0.7.0"
V080_VERSION = "0.8.0"
BLOOM_THRESHOLD_MIN = 1.25
V060_PIPELINE_LIMITS = {
    "csm_resolution": 1024,
    "csm_max_casters": 96,
    "grass_max_tufts": 2000,
}
CSM_RESOLUTION = V060_PIPELINE_LIMITS["csm_resolution"]
CSM_MAX_CASTERS = V060_PIPELINE_LIMITS["csm_max_casters"]
GRASS_MAX_TUFTS = V060_PIPELINE_LIMITS["grass_max_tufts"]
V060_CONFIG_FIELDS = (
    "csm_shadow_strength",
    "pbr_strength",
    "aa_mode",
    "grass_density",
    "volumetric_light",
    "water_reflection",
    "agx_tonemap",
)
V070_CONFIG_FIELDS = (
    "csm_shadow_strength",
    "csm_slope_elevation_deg",
    "agx_exposure",
    "wet_moss_degreen_strength",
    "height_fog_density",
    "terrain_humidity",
    "terrain_roughness",
)
V080_CONFIG_FIELDS = V070_CONFIG_FIELDS + ("hardware_budget_mib",)
NEXTGEN_PRESET_NAMES = (
    "v060_golden_hour_nextgen",
    "v060_dark_sanctuary_nextgen",
    "v060_frost_citadel_nextgen",
)
DIABLO4_PRESET_NAMES = (
    "Diablo4_SanctuaryCrypt",
    "Diablo4_ScosglenMoor",
    "Diablo4_FracturedPeaks",
    "Diablo4_HelltideBloodMoon",
)

# Keep this table in sync with modern_fx_client.PARAM_RANGES without importing its
# process-wide ctypes/native state.
PARAM_RANGES: Dict[str, Tuple[float, float]] = {
    "bloom_intensity": (0.0, 4.0),
    "bloom_threshold": (1.2, 4.0),
    "exposure": (0.1, 4.0),
    "saturation": (0.0, 3.0),
    "temperature": (-1.0, 1.0),
    "radial_blur": (0.0, 1.0),
    "vignette": (0.0, 1.0),
    "contrast": (0.2, 3.0),
    "z_bias": (0.0, 128.0),
    "enabled": (0.0, 1.0),
    "cas_sharpness": (0.0, 1.0),
    "ssao_strength": (0.0, 2.0),
    "bloom_radius": (0.25, 4.0),
    "lut_preset": (0.0, 16.0),
    "lut_strength": (0.0, 1.0),
    "water_enhance": (0.0, 1.0),
    "terrain_2stage": (0.0, 1.0),
    "height_fog_density": (0.0, 1.0),
    "distortion_enable": (0.0, 1.0),
}

V050_CONFIG_FIELDS = (
    "struct_size",
    "bloom_levels",
    "bloom_radius",
    "bloom_karis_enable",
    "ssao_enable",
    "ssao_strength",
    "ssao_radius",
    "ssao_bias",
    "cas_sharpness",
    "lut_preset",
    "lut_strength",
    "water_enhance_enable",
    "terrain_2stage_enable",
    "height_fog_enable",
    "height_fog_base_z",
    "height_fog_density",
    "distortion_enable",
)

TAKEOVER_MODES = {0: "PASSTHROUGH", 1: "ENHANCED_OVERLAY", 2: "FULL_SCENE"}
# renderer_x64 adds Mode 3 without changing the versioned legacy preset
# contract above.  Keep the two maps separate so old v0.5-v0.8 validation keeps
# rejecting an accidental Mode 3 value while x64 payloads can opt into it.
X64_TAKEOVER_MODES = {**TAKEOVER_MODES, 3: "FULL_WORLD_BYPASS"}
HARDWARE_TIERS: Dict[str, Dict[str, Any]] = {
    "auto": {
        "value": -1,
        "label": "Auto",
        "description": "Detect the best compatible renderer tier at runtime.",
    },
    "tier4_ultra": {
        "value": 4,
        "label": "Tier 4 Ultra",
        "description": "Discrete GPU with the full next-generation feature set.",
        "vram_budget_mib": 80,
    },
    "tier3_high": {
        "value": 3,
        "label": "Tier 3 High",
        "description": "Mainstream discrete GPU with high-quality shadows and materials.",
        "vram_budget_mib": 48,
    },
    "tier2_low_igpu": {
        "value": 2,
        "label": "Tier 2 Low iGPU",
        "description": "Integrated GPU profile with reduced effects and grass density.",
        "vram_budget_mib": 24,
    },
    "tier1_sm2": {
        "value": 1,
        "label": "Tier 1 SM2",
        "description": "Shader Model 2 compatibility profile with conservative effects.",
        "vram_budget_mib": 8,
    },
    "tier0_nogpu_safe": {
        "value": 0,
        "label": "Tier 0 No-GPU Safe",
        "description": "Safe fallback for unavailable or unsupported GPU acceleration.",
        "vram_budget_mib": 0,
    },
}
HARDWARE_TIER_BUDGETS = {
    tier_name: {"vram_budget_mib": profile["vram_budget_mib"]}
    for tier_name, profile in HARDWARE_TIERS.items()
    if "vram_budget_mib" in profile
}
VRAM_BUDGETS_MIB = {
    tier_name: profile["vram_budget_mib"]
    for tier_name, profile in HARDWARE_TIERS.items()
    if "vram_budget_mib" in profile
}
HARDWARE_COMPATIBILITY_TIERS = HARDWARE_TIERS
HARDWARE_TIER_PROFILES = HARDWARE_TIERS
HARDWARE_COMPATIBILITY_PROFILES = HARDWARE_TIERS
HARDWARE_TIER_VALUES = {name: profile["value"] for name, profile in HARDWARE_TIERS.items()}
HARDWARE_DEGRADATION_MATRIX = {
    "tier4_ultra": {"vram_budget_mib": 80, "csm_scale": 1.0, "pbr_scale": 1.0,
                     "grass_scale": 1.0, "fog_scale": 1.0, "lut_scale": 1.0},
    "tier3_high": {"vram_budget_mib": 48, "csm_scale": 0.85, "pbr_scale": 0.90,
                    "grass_scale": 0.75, "fog_scale": 0.85, "lut_scale": 1.0},
    "tier2_low_igpu": {"vram_budget_mib": 24, "csm_scale": 0.60, "pbr_scale": 0.65,
                       "grass_scale": 0.45, "fog_scale": 0.60, "lut_scale": 0.85},
    "tier1_sm2": {"vram_budget_mib": 8, "csm_scale": 0.30, "pbr_scale": 0.35,
                  "grass_scale": 0.15, "fog_scale": 0.25, "lut_scale": 0.65},
    "tier0_nogpu_safe": {"vram_budget_mib": 0, "csm_scale": 0.0, "pbr_scale": 0.0,
                         "grass_scale": 0.0, "fog_scale": 0.0, "lut_scale": 0.0},
}
_PRESET_NAMES = (
    "ClassicHD",
    "DarkSanctuaryGothic",
    "FrostCitadel",
    "EmberWasteland",
    "EmeraldForest",
    "ArcaneNight",
    "LowSpecPerformance",
    "VanillaPassthrough",
)
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def _params(**overrides: float) -> Dict[str, float]:
    values = {
        "bloom_intensity": 0.65,
        "bloom_threshold": BLOOM_THRESHOLD_MIN,
        "exposure": 1.0,
        "saturation": 1.0,
        "temperature": 0.0,
        "radial_blur": 0.0,
        "vignette": 0.15,
        "contrast": 1.0,
        "z_bias": 6.0,
        "enabled": 1.0,
        "cas_sharpness": 0.0,
        "ssao_strength": 0.0,
        "bloom_radius": 1.0,
        "lut_preset": 0.0,
        "lut_strength": 0.0,
        "water_enhance": 0.0,
        "terrain_2stage": 0.0,
        "height_fog_density": 0.0,
        "distortion_enable": 0.0,
    }
    values.update({key: float(value) for key, value in overrides.items()})
    return values


def _v050(params: Mapping[str, float], *, bloom_levels: int = 5, bloom_karis_enable: int = 1,
          ssao_radius: float = 24.0, ssao_bias: float = 0.05,
          height_fog_base_z: float = 0.0) -> Dict[str, Any]:
    ssao_strength = float(params["ssao_strength"])
    fog_density = float(params["height_fog_density"])
    return {
        "struct_size": V050_STRUCT_SIZE,
        "bloom_levels": int(bloom_levels),
        "bloom_radius": float(params["bloom_radius"]),
        "bloom_karis_enable": int(bool(bloom_karis_enable)),
        "ssao_enable": int(ssao_strength > 0.0),
        "ssao_strength": ssao_strength,
        "ssao_radius": float(ssao_radius),
        "ssao_bias": float(ssao_bias),
        "cas_sharpness": float(params["cas_sharpness"]),
        "lut_preset": int(round(params["lut_preset"])),
        "lut_strength": float(params["lut_strength"]),
        "water_enhance_enable": int(params["water_enhance"] >= 0.5),
        "terrain_2stage_enable": int(params["terrain_2stage"] >= 0.5),
        "height_fog_enable": int(fog_density > 0.0),
        "height_fog_base_z": float(height_fog_base_z),
        "height_fog_density": fog_density,
        "distortion_enable": int(params["distortion_enable"] >= 0.5),
    }


def _make_preset(name: str, params: Mapping[str, float], *, takeover_mode: int,
                 day_night: Mapping[str, Any], vfx_tier: str,
                 recommended_gpu_tier: str, description: str,
                 bloom_levels: int = 5, bloom_karis_enable: int = 1,
                 ssao_radius: float = 24.0, ssao_bias: float = 0.05) -> Dict[str, Any]:
    render_params = {key: float(params[key]) for key in PARAM_RANGES}
    return {
        "schema_version": SCHEMA_VERSION,
        "version": V050_VERSION,
        "name": name,
        "description": description,
        "takeover_mode": int(takeover_mode),
        "render_params": render_params,
        "v050_config": _v050(render_params, bloom_levels=bloom_levels,
                              bloom_karis_enable=bloom_karis_enable,
                              ssao_radius=ssao_radius, ssao_bias=ssao_bias),
        "day_night": dict(day_night),
        "vfx_tier": vfx_tier,
        "recommended_gpu_tier": recommended_gpu_tier,
    }


def _v060(*, csm_shadow_strength: int, pbr_strength: int, aa_mode: int,
          grass_density: int, volumetric_light: int, water_reflection: int,
          agx_tonemap: bool) -> Dict[str, Any]:
    """Build the additive v0.6.0 next-generation control block."""
    return {
        "csm_shadow_strength": int(csm_shadow_strength),
        "pbr_strength": int(pbr_strength),
        "aa_mode": int(aa_mode),
        "grass_density": int(grass_density),
        "volumetric_light": int(volumetric_light),
        "water_reflection": int(water_reflection),
        "agx_tonemap": bool(agx_tonemap),
    }


def _make_v060_preset(name: str, params: Mapping[str, float], *, takeover_mode: int,
                      day_night: Mapping[str, Any], vfx_tier: str,
                      recommended_gpu_tier: str, description: str,
                      v060_config: Mapping[str, Any], bloom_levels: int = 5,
                      bloom_karis_enable: int = 1, ssao_radius: float = 24.0,
                      ssao_bias: float = 0.05) -> Dict[str, Any]:
    preset = _make_preset(
        name, params, takeover_mode=takeover_mode, day_night=day_night,
        vfx_tier=vfx_tier, recommended_gpu_tier=recommended_gpu_tier,
        description=description, bloom_levels=bloom_levels,
        bloom_karis_enable=bloom_karis_enable, ssao_radius=ssao_radius,
        ssao_bias=ssao_bias,
    )
    preset["version"] = V060_VERSION
    preset["v060_config"] = dict(v060_config)
    return preset


_DAY_DYNAMIC = {"mode": "dynamic", "day_intensity": 1.0, "night_intensity": 0.65, "transition_minutes": 30.0}
_DAY_COLD = {"mode": "dynamic", "day_intensity": 0.85, "night_intensity": 0.45, "transition_minutes": 24.0}
_DAY_WARM = {"mode": "dynamic", "day_intensity": 1.1, "night_intensity": 0.55, "transition_minutes": 28.0}

PRESET_LIBRARY: Dict[str, Dict[str, Any]] = {
    "ClassicHD": _make_preset("ClassicHD", _params(bloom_intensity=0.70, bloom_threshold=1.25, exposure=1.05,
        saturation=1.08, contrast=1.08, vignette=0.12, cas_sharpness=0.20, ssao_strength=0.55,
        bloom_radius=1.25, lut_preset=1, lut_strength=0.30, terrain_2stage=0.35), takeover_mode=1,
        day_night=_DAY_DYNAMIC, vfx_tier="high", recommended_gpu_tier="midrange", description="经典高清风格，保留魔兽原色。"),
    "DarkSanctuaryGothic": _make_preset("DarkSanctuaryGothic", _params(bloom_intensity=0.45, bloom_threshold=1.25,
        exposure=0.82, saturation=0.82, temperature=-0.12, vignette=0.32, contrast=1.28, cas_sharpness=0.18,
        ssao_strength=0.85, bloom_radius=1.10, lut_preset=4, lut_strength=0.58, height_fog_density=0.18), takeover_mode=2,
        day_night=_DAY_COLD, vfx_tier="high", recommended_gpu_tier="high_end", description="哥特式圣所，阴影深且高光克制。"),
    "FrostCitadel": _make_preset("FrostCitadel", _params(bloom_intensity=0.82, bloom_threshold=1.25,
        exposure=1.02, saturation=0.92, temperature=-0.35, vignette=0.18, contrast=1.12, cas_sharpness=0.28,
        ssao_strength=0.62, bloom_radius=1.45, lut_preset=6, lut_strength=0.48, water_enhance=0.55,
        height_fog_density=0.12), takeover_mode=2, day_night=_DAY_COLD, vfx_tier="high",
        recommended_gpu_tier="high_end", description="寒霜城塞，强化冰面与冷色体积雾。"),
    "EmberWasteland": _make_preset("EmberWasteland", _params(bloom_intensity=1.05, bloom_threshold=1.25,
        exposure=1.18, saturation=1.18, temperature=0.34, vignette=0.20, contrast=1.16, cas_sharpness=0.24,
        ssao_strength=0.48, bloom_radius=1.55, lut_preset=3, lut_strength=0.52, distortion_enable=0.35,
        height_fog_density=0.08), takeover_mode=2, day_night=_DAY_WARM, vfx_tier="ultra",
        recommended_gpu_tier="high_end", description="余烬荒原，突出火焰与热浪层次。"),
    "EmeraldForest": _make_preset("EmeraldForest", _params(bloom_intensity=0.58, bloom_threshold=1.25,
        exposure=1.0, saturation=1.22, temperature=0.08, vignette=0.10, contrast=1.04, cas_sharpness=0.22,
        ssao_strength=0.68, bloom_radius=1.15, lut_preset=2, lut_strength=0.36, water_enhance=0.62,
        terrain_2stage=0.62, height_fog_density=0.10), takeover_mode=2, day_night=_DAY_DYNAMIC, vfx_tier="high",
        recommended_gpu_tier="midrange", description="翡翠森林，强化水体、植被与地形层次。"),
    "ArcaneNight": _make_preset("ArcaneNight", _params(bloom_intensity=0.92, bloom_threshold=1.25,
        exposure=0.94, saturation=1.12, temperature=-0.10, radial_blur=0.08, vignette=0.26, contrast=1.22,
        cas_sharpness=0.30, ssao_strength=0.72, bloom_radius=1.35, lut_preset=8, lut_strength=0.62,
        distortion_enable=0.60, height_fog_density=0.16), takeover_mode=2, day_night=_DAY_COLD, vfx_tier="ultra",
        recommended_gpu_tier="high_end", description="奥术夜景，适合魔法特效与夜间战场。"),
    "LowSpecPerformance": _make_preset("LowSpecPerformance", _params(bloom_intensity=0.25, bloom_threshold=1.25,
        exposure=1.0, saturation=1.0, vignette=0.08, contrast=1.0, cas_sharpness=0.45, ssao_strength=0.12,
        bloom_radius=0.75, lut_preset=0, lut_strength=0.0, water_enhance=0.0, terrain_2stage=0.0,
        height_fog_density=0.0, distortion_enable=0.0), takeover_mode=1, day_night={"mode": "static", "day_intensity": 1.0},
        vfx_tier="low", recommended_gpu_tier="integrated", description="低规格性能档，优先稳定帧率。", bloom_levels=3,
        bloom_karis_enable=0, ssao_radius=12.0, ssao_bias=0.08),
    "VanillaPassthrough": _make_preset("VanillaPassthrough", _params(bloom_intensity=0.0, bloom_threshold=1.25,
        exposure=1.0, saturation=1.0, temperature=0.0, radial_blur=0.0, vignette=0.0, contrast=1.0,
        cas_sharpness=0.0, ssao_strength=0.0, bloom_radius=1.0, lut_preset=0, lut_strength=0.0,
        water_enhance=0.0, terrain_2stage=0.0, height_fog_density=0.0, distortion_enable=0.0), takeover_mode=0,
        day_night={"mode": "vanilla"}, vfx_tier="off", recommended_gpu_tier="any", description="完全透传原版渲染。", bloom_levels=1,
        bloom_karis_enable=0),
}

NEXTGEN_PRESETS: Dict[str, Dict[str, Any]] = {
    "v060_golden_hour_nextgen": _make_v060_preset(
        "v060_golden_hour_nextgen",
        _params(bloom_intensity=1.00, bloom_threshold=1.25, exposure=1.16,
                saturation=1.16, temperature=0.30, vignette=0.18, contrast=1.14,
                cas_sharpness=0.26, ssao_strength=0.52, bloom_radius=1.50,
                lut_preset=3, lut_strength=0.56, water_enhance=0.62,
                terrain_2stage=0.48, height_fog_density=0.10, distortion_enable=0.30),
        takeover_mode=2, day_night=_DAY_WARM, vfx_tier="ultra",
        recommended_gpu_tier="high_end", description="v0.6.0 黄金时刻次世代预设，强调暖色主光、柔和阴影与电影感体积光。",
        v060_config=_v060(csm_shadow_strength=84, pbr_strength=78, aa_mode=3,
                          grass_density=58, volumetric_light=88,
                          water_reflection=52, agx_tonemap=True),
    ),
    "v060_dark_sanctuary_nextgen": _make_v060_preset(
        "v060_dark_sanctuary_nextgen",
        _params(bloom_intensity=0.46, bloom_threshold=1.25, exposure=0.80,
                saturation=0.82, temperature=-0.12, vignette=0.34, contrast=1.30,
                cas_sharpness=0.20, ssao_strength=0.90, bloom_radius=1.10,
                lut_preset=4, lut_strength=0.62, water_enhance=0.48,
                terrain_2stage=0.25, height_fog_density=0.20, distortion_enable=0.20),
        takeover_mode=2, day_night=_DAY_COLD, vfx_tier="ultra",
        recommended_gpu_tier="high_end", description="v0.6.0 暗黑圣域次世代预设，强化深色层次、接触阴影与神秘体积光。",
        v060_config=_v060(csm_shadow_strength=90, pbr_strength=84, aa_mode=3,
                          grass_density=18, volumetric_light=74,
                          water_reflection=46, agx_tonemap=True),
    ),
    "v060_frost_citadel_nextgen": _make_v060_preset(
        "v060_frost_citadel_nextgen",
        _params(bloom_intensity=0.86, bloom_threshold=1.25, exposure=1.02,
                saturation=0.90, temperature=-0.38, vignette=0.18, contrast=1.14,
                cas_sharpness=0.30, ssao_strength=0.66, bloom_radius=1.48,
                lut_preset=6, lut_strength=0.52, water_enhance=0.72,
                terrain_2stage=0.40, height_fog_density=0.14, distortion_enable=0.12),
        takeover_mode=2, day_night=_DAY_COLD, vfx_tier="ultra",
        recommended_gpu_tier="high_end", description="v0.6.0 冰霜王座次世代预设，突出冰面反射、冷色轮廓与细腻材质。",
        v060_config=_v060(csm_shadow_strength=78, pbr_strength=80, aa_mode=2,
                          grass_density=32, volumetric_light=52,
                          water_reflection=90, agx_tonemap=True),
    ),
}

DIABLO4_PRESETS: Dict[str, Dict[str, Any]] = {
    "Diablo4_SanctuaryCrypt": _make_v060_preset(
        "Diablo4_SanctuaryCrypt",
        _params(bloom_intensity=0.42, bloom_threshold=1.25, exposure=0.82,
                saturation=0.80, temperature=-0.16, vignette=0.34, contrast=1.30,
                cas_sharpness=0.22, ssao_strength=0.92, bloom_radius=1.08,
                lut_preset=4, lut_strength=0.62, water_enhance=0.42,
                terrain_2stage=0.22, height_fog_density=0.22, distortion_enable=0.16),
        takeover_mode=2, day_night=_DAY_COLD, vfx_tier="ultra",
        recommended_gpu_tier="tier4_ultra",
        description="Diablo 4 Sanctuary crypt reference with dense contact shadows and cool AgX grading.",
        v060_config=_v060(csm_shadow_strength=92, pbr_strength=86, aa_mode=3,
                          grass_density=12, volumetric_light=76,
                          water_reflection=38, agx_tonemap=True),
    ),
    "Diablo4_ScosglenMoor": _make_v060_preset(
        "Diablo4_ScosglenMoor",
        _params(bloom_intensity=0.64, bloom_threshold=1.25, exposure=1.02,
                saturation=1.10, temperature=0.04, vignette=0.16, contrast=1.12,
                cas_sharpness=0.24, ssao_strength=0.70, bloom_radius=1.24,
                lut_preset=2, lut_strength=0.44, water_enhance=0.78,
                terrain_2stage=0.78, height_fog_density=0.14, distortion_enable=0.08),
        takeover_mode=2, day_night=_DAY_DYNAMIC, vfx_tier="ultra",
        recommended_gpu_tier="tier4_ultra",
        description="Diablo 4 Scosglen moor reference focused on lush grass, wet ground, and volumetrics.",
        v060_config=_v060(csm_shadow_strength=80, pbr_strength=82, aa_mode=3,
                          grass_density=88, volumetric_light=68,
                          water_reflection=84, agx_tonemap=True),
    ),
    "Diablo4_FracturedPeaks": _make_v060_preset(
        "Diablo4_FracturedPeaks",
        _params(bloom_intensity=0.76, bloom_threshold=1.25, exposure=0.98,
                saturation=0.88, temperature=-0.34, vignette=0.20, contrast=1.18,
                cas_sharpness=0.30, ssao_strength=0.72, bloom_radius=1.42,
                lut_preset=6, lut_strength=0.54, water_enhance=0.72,
                terrain_2stage=0.46, height_fog_density=0.16, distortion_enable=0.10),
        takeover_mode=2, day_night=_DAY_COLD, vfx_tier="ultra",
        recommended_gpu_tier="tier3_high",
        description="Diablo 4 Fractured Peaks reference with cold highlights, snow contrast, and reflective ice.",
        v060_config=_v060(csm_shadow_strength=84, pbr_strength=84, aa_mode=2,
                          grass_density=28, volumetric_light=58,
                          water_reflection=92, agx_tonemap=True),
    ),
    "Diablo4_HelltideBloodMoon": _make_v060_preset(
        "Diablo4_HelltideBloodMoon",
        _params(bloom_intensity=1.18, bloom_threshold=1.25, exposure=1.08,
                saturation=1.24, temperature=0.38, vignette=0.26, contrast=1.22,
                cas_sharpness=0.26, ssao_strength=0.64, bloom_radius=1.62,
                lut_preset=3, lut_strength=0.66, water_enhance=0.34,
                terrain_2stage=0.38, height_fog_density=0.12, distortion_enable=0.34),
        takeover_mode=2, day_night=_DAY_WARM, vfx_tier="ultra",
        recommended_gpu_tier="tier3_high",
        description="Diablo 4 Helltide Blood Moon reference with red firelight, haze, and sharp silhouettes.",
        v060_config=_v060(csm_shadow_strength=88, pbr_strength=80, aa_mode=3,
                          grass_density=36, volumetric_light=94,
                          water_reflection=48, agx_tonemap=True),
    ),
}

# v0.7.0/v0.8.0 Diablo 4 biome presets use the engine-facing snake_case
# identifiers.  The v0.5/v0.6 blocks remain intact for older bridge callers.
BIOME_PRESET_NAMES = (
    "scosglen_moss",
    "fractured_peaks",
    "hawezar_swamp",
    "dark_cathedral",
    "blood_moon",
    "vanilla_2002",
)
BIOME_PRESET_ALIASES = ("abyss_blood_moon",)
_BIOME_DEFAULTS = {
    "vignette": 0.15,
    "height_fog_density": 0.0,
    "grass_density": 0.0,
    "csm_slope_elevation_deg": 42.0,
    "csm_slope_elevation": 42.0,
    "agx_exposure": 1.0,
    "wet_moss_degreen_strength": 0.0,
    "terrain_humidity": 0.0,
    "terrain_roughness": 0.75,
}
_BIOME_CONFIGS: Dict[str, Dict[str, Any]] = {
    "scosglen_moss": {"lut_preset": 4, "exposure": 0.92, "contrast": 1.16,
                      "csm_shadow_strength": 0.95, "ssao_strength": 1.15,
                      "grass_density": 0.85, "bloom_threshold": 1.28,
                      "csm_slope_elevation_deg": 38.0, "agx_exposure": 0.92,
                      "wet_moss_degreen_strength": 0.72, "height_fog_density": 0.22,
                      "terrain_humidity": 0.88, "terrain_roughness": 0.62},
    "fractured_peaks": {"lut_preset": 2, "exposure": 0.72, "contrast": 1.14,
                        "csm_shadow_strength": 0.90, "ssao_strength": 1.10,
                        "height_fog_density": 0.20, "bloom_threshold": 1.30,
                        "grass_density": 0.20, "csm_slope_elevation_deg": 46.0,
                        "agx_exposure": 0.72, "terrain_humidity": 0.58,
                        "terrain_roughness": 0.86},
    "hawezar_swamp": {"lut_preset": 4, "exposure": 0.78, "contrast": 1.18,
                      "csm_shadow_strength": 0.88, "ssao_strength": 1.25,
                      "height_fog_density": 0.26, "water_enhance": 1.0,
                      "bloom_threshold": 1.28, "grass_density": 0.35,
                      "csm_slope_elevation_deg": 35.0, "agx_exposure": 0.78,
                      "terrain_humidity": 0.96, "terrain_roughness": 0.78},
    "dark_cathedral": {"lut_preset": 3, "exposure": 0.68, "contrast": 1.22,
                       "csm_shadow_strength": 0.88, "ssao_strength": 1.10,
                       "vignette": 0.30, "grass_density": 0.0,
                        "bloom_threshold": 1.38, "csm_slope_elevation_deg": 42.0,
                        "agx_exposure": 0.68, "height_fog_density": 0.18,
                        "terrain_humidity": 0.34, "terrain_roughness": 0.70},
    "blood_moon": {"lut_preset": 1, "exposure": 0.74, "contrast": 1.20,
                         "csm_shadow_strength": 0.92, "ssao_strength": 1.20,
                         "vignette": 0.28, "bloom_threshold": 1.32,
                          "grass_density": 0.25, "csm_slope_elevation_deg": 40.0,
                          "agx_exposure": 0.74, "height_fog_density": 0.24,
                          "terrain_humidity": 0.42, "terrain_roughness": 0.68},
    "vanilla_2002": {"takeover_mode": 0, "lut_preset": 0, "exposure": 1.0,
                     "contrast": 1.0, "csm_shadow_strength": 0.0,
                     "ssao_strength": 0.0, "grass_density": 0.0,
                     "bloom_threshold": BLOOM_THRESHOLD_MIN, "vignette": 0.0,
                      "height_fog_density": 0.0, "csm_slope_elevation_deg": 0.0,
                      "agx_exposure": 1.0, "terrain_humidity": 0.0,
                      "terrain_roughness": 1.0},
}

BIOME_PRESETS: Dict[str, Dict[str, Any]] = {}
for _biome_id in BIOME_PRESET_NAMES:
    _biome_values = {**_BIOME_DEFAULTS, **_BIOME_CONFIGS[_biome_id]}
    _biome_values["csm_slope_elevation"] = _biome_values["csm_slope_elevation_deg"]
    _biome_values["csm_shadow_elevation_deg"] = _biome_values["csm_slope_elevation_deg"]
    _biome_values["wet_moss_degreen"] = _biome_values["wet_moss_degreen_strength"]
    _biome_values["terrain_moisture"] = _biome_values["terrain_humidity"]
    _v070_values = {
        "csm_shadow_strength": float(_biome_values["csm_shadow_strength"]) * 100.0,
        "csm_slope_elevation_deg": float(_biome_values["csm_slope_elevation_deg"]),
        "agx_exposure": float(_biome_values["agx_exposure"]),
        "wet_moss_degreen_strength": float(_biome_values["wet_moss_degreen_strength"]),
        "height_fog_density": float(_biome_values["height_fog_density"]),
        "terrain_humidity": float(_biome_values["terrain_humidity"]),
        "terrain_roughness": float(_biome_values["terrain_roughness"]),
    }
    BIOME_PRESETS[_biome_id] = {
        "schema_version": SCHEMA_VERSION,
        "version": V070_VERSION,
        "name": _biome_id,
        "description": f"Diablo 4 biome LookDev preset: {_biome_id}",
        "takeover_mode": int(_biome_values.get("takeover_mode", 2)),
        "render_params": _params(
            bloom_threshold=float(_biome_values["bloom_threshold"]),
            exposure=float(_biome_values["exposure"]),
            contrast=float(_biome_values["contrast"]),
            vignette=float(_biome_values["vignette"]),
            lut_preset=float(_biome_values["lut_preset"]),
            ssao_strength=float(_biome_values["ssao_strength"]),
            height_fog_density=float(_biome_values["height_fog_density"]),
            water_enhance=float(_biome_values.get("water_enhance", 0.0)),
        ),
        "v050_config": _v050(_params(
            bloom_threshold=float(_biome_values["bloom_threshold"]),
            exposure=float(_biome_values["exposure"]),
            contrast=float(_biome_values["contrast"]),
            vignette=float(_biome_values["vignette"]),
            lut_preset=float(_biome_values["lut_preset"]),
            ssao_strength=float(_biome_values["ssao_strength"]),
            height_fog_density=float(_biome_values["height_fog_density"]),
            water_enhance=float(_biome_values.get("water_enhance", 0.0)),
        )),
        "v060_config": _v060(
            csm_shadow_strength=round(_v070_values["csm_shadow_strength"]),
            pbr_strength=80 if _biome_id != "vanilla_2002" else 0,
            aa_mode=3 if _biome_id != "vanilla_2002" else 0,
            grass_density=round(float(_biome_values["grass_density"]) * 100.0),
            volumetric_light=round(float(_biome_values["height_fog_density"]) * 100.0),
            water_reflection=round(float(_biome_values.get("water_enhance", 0.0)) * 100.0),
            agx_tonemap=_biome_id != "vanilla_2002",
        ),
        "v070_config": _v070_values,
        "v080_config": {**_v070_values, "hardware_budget_mib": copy.deepcopy(VRAM_BUDGETS_MIB)},
        "day_night": {"mode": "vanilla" if _biome_id == "vanilla_2002" else "dynamic"},
        "vfx_tier": "off" if _biome_id == "vanilla_2002" else "ultra",
        "recommended_gpu_tier": "tier4_ultra",
        "biome_config": dict(_biome_values),
    }

# Keep the earlier workbench identifier as a read-compatible alias while the
# engine-facing name remains ``blood_moon``.
BIOME_PRESETS["abyss_blood_moon"] = copy.deepcopy(BIOME_PRESETS["blood_moon"])
BIOME_PRESETS["abyss_blood_moon"]["name"] = "abyss_blood_moon"

# renderer_x64 v2.0 uses numeric biome IDs and a small, independent lighting
# contract. Keep this catalog separate from the versioned Studio preset records
# above so adding x64 fields cannot change v0.7.0 validation or serialization.
X64_BIOME_CONFIG_FIELDS = (
    "sun_elevation_deg",
    "fog_density",
    "wetness",
    "ambient_rgb",
    "brazier_temp_k",
    "agx_exposure",
    "bloom_threshold",
)
X64_BIOME_PRESETS: Dict[int, Dict[str, Any]] = {
    0: {
        "name": "破碎群峰雪原",
        "sun_elevation_deg": 35.0,
        "fog_density": 0.018,
        "wetness": 0.22,
        "ambient_rgb": [0.18, 0.22, 0.30],
        "brazier_temp_k": 2600.0,
        "agx_exposure": 0.72,
        "bloom_threshold": 1.30,
    },
    1: {
        "name": "索格伦暴雨苔原",
        "sun_elevation_deg": 38.0,
        "fog_density": 0.026,
        "wetness": 0.58,
        "ambient_rgb": [0.16, 0.24, 0.18],
        "brazier_temp_k": 2600.0,
        "agx_exposure": 0.92,
        "bloom_threshold": 1.28,
    },
    2: {
        "name": "暗黑大教堂",
        "sun_elevation_deg": 32.0,
        "fog_density": 0.034,
        "wetness": 0.36,
        "ambient_rgb": [0.11, 0.12, 0.16],
        "brazier_temp_k": 2600.0,
        "agx_exposure": 0.68,
        "bloom_threshold": 1.38,
    },
    3: {
        "name": "干草原焦土废墟",
        "sun_elevation_deg": 34.0,
        "fog_density": 0.026,
        "wetness": 0.72,
        "ambient_rgb": [0.14, 0.20, 0.12],
        "brazier_temp_k": 2600.0,
        "agx_exposure": 0.78,
        "bloom_threshold": 1.28,
    },
    4: {
        "name": "暗黑圣域防线 PY0001",
        "sun_elevation_deg": 32.0,
        "fog_density": 0.024,
        "wetness": 0.34,
        "ambient_rgb": [0.22, 0.07, 0.05],
        "brazier_temp_k": 2600.0,
        "agx_exposure": 0.74,
        "bloom_threshold": 1.32,
    },
}

# Canonical Diablo 4 LookDev names used by the Studio UI.  The renderer's
# original numeric order is retained for compatibility, while this explicit
# map makes the six-preset contract unambiguous across all front ends.
X64_CANONICAL_BIOME_IDS: Tuple[str, ...] = (
    "scosglen_moss",
    "fractured_peaks",
    "hawezar_swamp",
    "dark_cathedral",
    "blood_moon",
    "vanilla_2002",
)
X64_CANONICAL_TO_ID: Dict[str, int] = {
    "fractured_peaks": 0,
    "scosglen_moss": 1,
    "dark_cathedral": 2,
    "hawezar_swamp": 3,
    "blood_moon": 4,
}
X64_ID_TO_CANONICAL: Dict[int, str] = {
    value: key for key, value in X64_CANONICAL_TO_ID.items()
}

# Keep the numeric renderer catalog and the canonical six-preset catalog
# isomorphic.  The numeric table remains the compatibility-facing metadata
# source, while this derived view prevents biome 3/4 values from drifting
# between the field-only and Mode 3 exporters.
_X64_MODE3_CONFIGS: Dict[str, Dict[str, Any]] = {
    canonical_id: {
        field: copy.deepcopy(X64_BIOME_PRESETS[biome_id][field])
        for field in X64_BIOME_CONFIG_FIELDS
    }
    for canonical_id, biome_id in X64_CANONICAL_TO_ID.items()
}


def export_x64_biome_config(biome_id: int) -> dict:
    """Return a detached renderer_x64 v2.0 configuration for ``biome_id``.

    The export deliberately contains only fields consumed by the x64 renderer.
    Display names remain metadata on :data:`X64_BIOME_PRESETS` and are not sent
    through the numeric lighting contract.
    """
    if isinstance(biome_id, bool) or not isinstance(biome_id, int):
        raise TypeError("biome_id must be an integer in the range 0..4")
    if biome_id not in X64_BIOME_PRESETS:
        raise KeyError(biome_id)
    config = {
        field: copy.deepcopy(X64_BIOME_PRESETS[biome_id][field])
        for field in X64_BIOME_CONFIG_FIELDS
    }
    _finite_json(config)
    return config


def export_x64_renderer_config(
    biome: Union[int, str] = "vanilla_2002",
    *,
    takeover_mode: int = 3,
    hardware_quality: int = 4,
) -> Dict[str, Any]:
    """Return the complete renderer_x64 Mode 3 contract.

    ``export_x64_biome_config`` intentionally keeps its historical seven-field
    shape.  This additive exporter carries the mode metadata and the aliases
    consumed by renderer_x64 while using the canonical six-preset mapping.
    """
    if isinstance(biome, bool):
        raise TypeError("biome must be an integer 0..4 or a canonical preset id")
    if isinstance(biome, str):
        canonical_id = biome.strip().lower()
        if canonical_id not in X64_CANONICAL_BIOME_IDS:
            raise KeyError(biome)
        biome_id = X64_CANONICAL_TO_ID.get(canonical_id, -1)
    elif isinstance(biome, int):
        if biome not in X64_ID_TO_CANONICAL:
            raise KeyError(biome)
        biome_id = int(biome)
        canonical_id = X64_ID_TO_CANONICAL[biome_id]
    else:
        raise TypeError("biome must be an integer 0..4 or a canonical preset id")
    if isinstance(takeover_mode, bool) or not isinstance(takeover_mode, int):
        raise TypeError("takeover_mode must be an integer mode")
    if takeover_mode not in X64_TAKEOVER_MODES:
        raise ValueError("takeover_mode must be an integer from 0 to 3")
    if isinstance(hardware_quality, bool) or not isinstance(hardware_quality, int) or hardware_quality not in range(5):
        raise ValueError("hardware_quality must be an integer from 0 to 4")

    if canonical_id == "vanilla_2002":
        physical = {
            "sun_elevation_deg": 35.0,
            "fog_density": 0.0,
            "wetness": 0.0,
            "ambient_rgb": [0.14, 0.14, 0.14],
            "brazier_temp_k": 2600.0,
            "agx_exposure": 1.0,
            "bloom_threshold": BLOOM_THRESHOLD_MIN,
        }
        mode = 0
    else:
        physical = copy.deepcopy(_X64_MODE3_CONFIGS[canonical_id])
        mode = int(takeover_mode)
    payload: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "renderer_version": "2.0",
        "takeover_mode": mode,
        "takeover_mode_name": X64_TAKEOVER_MODES[mode],
        "mode": mode,
        "x64_mode": mode,
        "mode_name": X64_TAKEOVER_MODES[mode],
        "render_mode": X64_TAKEOVER_MODES[mode],
        "mode3": mode == 3,
        "biome_id": biome_id,
        "x64_biome_id": biome_id,
        "canonical_preset_id": canonical_id,
        "hardware_quality": int(hardware_quality),
        "hardware_quality_tier": int(hardware_quality),
        **physical,
        # renderer_x64's native reader uses these aliases.
        "sun_angle_deg": physical["sun_elevation_deg"],
        "ambient_color": copy.deepcopy(physical["ambient_rgb"]),
        "sun_color": [1.0, 0.96, 0.90],
        "lut_strength": 0.0 if mode == 0 else 1.0,
    }
    _finite_json(payload)
    return payload


export_x64_lookdev_config = export_x64_renderer_config

# This aggregate view is additive. The legacy catalog aliases below retain their
# original contracts for callers that rely on the v0.5.0 and v0.6.0 names.
ALL_PRESETS: Dict[str, Dict[str, Any]] = {
    **PRESET_LIBRARY, **NEXTGEN_PRESETS, **DIABLO4_PRESETS, **BIOME_PRESETS,
}

# Public aliases make the curated catalog convenient for callers that prefer a
# noun-based name while retaining one canonical mutable object.
CURATED_PRESETS = PRESET_LIBRARY
PRESETS = PRESET_LIBRARY
BUILTIN_PRESET_NAMES = _PRESET_NAMES


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _integer(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return int(value)


def _validate_day_night(value: Any, errors: List[str]) -> None:
    if not isinstance(value, Mapping):
        errors.append("day_night must be an object")
        return
    def walk(item: Any, path: str) -> None:
        if isinstance(item, Mapping):
            for key, child in item.items():
                walk(child, f"{path}.{key}")
        elif isinstance(item, (list, tuple)):
            for index, child in enumerate(item):
                walk(child, f"{path}[{index}]")
        elif not isinstance(item, (bool, str)) and _number(item) is None:
            errors.append(f"{path} must be finite")
    walk(value, "day_night")


def validate_preset(preset: Mapping[str, Any]) -> Tuple[bool, List[str]]:
    """Validate a complete preset and return ``(is_valid, error_messages)``."""
    errors: List[str] = []
    if not isinstance(preset, Mapping):
        return False, ["preset must be an object"]
    allowed_fields = {
        "schema_version", "version", "name", "description", "takeover_mode",
        "render_params", "v050_config", "v060_config", "v070_config", "v080_config",
        "day_night", "vfx_tier", "recommended_gpu_tier",
        "biome_config",
    }
    errors.extend(f"unknown field: {key}" for key in sorted(set(preset) - allowed_fields))
    for field in ("takeover_mode", "render_params", "v050_config", "day_night", "vfx_tier", "recommended_gpu_tier"):
        if field not in preset:
            errors.append(f"missing field: {field}")
    schema_version = preset.get("schema_version", SCHEMA_VERSION)
    if _integer(schema_version) != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    version = preset.get("version", V050_VERSION)
    if version not in (V050_VERSION, V060_VERSION, V070_VERSION, V080_VERSION):
        errors.append(f"version must be {V050_VERSION}, {V060_VERSION}, {V070_VERSION}, or {V080_VERSION}")
    if "name" in preset and (not isinstance(preset["name"], str) or _NAME_RE.fullmatch(preset["name"]) is None):
        errors.append("name must be a safe non-empty string")
    mode = _integer(preset.get("takeover_mode"))
    if mode not in TAKEOVER_MODES:
        errors.append("takeover_mode must be integer 0, 1, or 2")

    params = preset.get("render_params")
    if not isinstance(params, Mapping):
        errors.append("render_params must be an object")
    else:
        missing = set(PARAM_RANGES) - set(params)
        extra = set(params) - set(PARAM_RANGES)
        errors.extend(f"render_params missing: {key}" for key in sorted(missing))
        errors.extend(f"render_params unknown: {key}" for key in sorted(extra))
        for key, (low, high) in PARAM_RANGES.items():
            if key not in params:
                continue
            value = _number(params[key])
            if value is None:
                errors.append(f"render_params.{key} must be a finite number")
            elif not low <= value <= high:
                errors.append(f"render_params.{key} outside [{low}, {high}]")
        if _number(params.get("lut_preset")) is not None and float(params["lut_preset"]).is_integer() is False:
            errors.append("render_params.lut_preset must be an integer value")

    cfg = preset.get("v050_config")
    if not isinstance(cfg, Mapping):
        errors.append("v050_config must be an object")
    else:
        missing = set(V050_CONFIG_FIELDS) - set(cfg)
        extra = set(cfg) - set(V050_CONFIG_FIELDS)
        errors.extend(f"v050_config missing: {key}" for key in sorted(missing))
        errors.extend(f"v050_config unknown: {key}" for key in sorted(extra))
        if _integer(cfg.get("struct_size")) != V050_STRUCT_SIZE:
            errors.append("v050_config.struct_size must be 68")
        int_fields = ("bloom_levels", "bloom_karis_enable", "ssao_enable",
                      "water_enhance_enable", "terrain_2stage_enable", "height_fog_enable", "distortion_enable")
        for key in int_fields:
            if key not in cfg:
                continue
            value = _integer(cfg[key])
            if value is None:
                errors.append(f"v050_config.{key} must be an integer")
            elif key == "bloom_levels" and not 0 <= value <= 16:
                errors.append("v050_config.bloom_levels outside [0, 16]")
            elif key != "bloom_levels" and value not in (0, 1):
                errors.append(f"v050_config.{key} must be 0 or 1")
        ranges = {
            "bloom_radius": (0.25, 4.0), "ssao_strength": (0.0, 2.0), "ssao_bias": (0.0, 1.0),
            "cas_sharpness": (0.0, 1.0), "lut_strength": (0.0, 1.0), "height_fog_density": (0.0, 1.0),
        }
        for key, (low, high) in ranges.items():
            if key not in cfg:
                continue
            value = _number(cfg[key])
            if value is None:
                errors.append(f"v050_config.{key} must be finite")
            elif not low <= value <= high:
                errors.append(f"v050_config.{key} outside [{low}, {high}]")
        for key in ("ssao_radius", "height_fog_base_z"):
            if key in cfg:
                value = _number(cfg[key])
                if value is None or (key == "ssao_radius" and value < 0.0):
                    suffix = "finite and non-negative" if key == "ssao_radius" else "finite"
                    errors.append(f"v050_config.{key} must be {suffix}")
        lut = _integer(cfg.get("lut_preset"))
        if lut is None:
            errors.append("v050_config.lut_preset must be an integer")
        if lut is not None and not 0 <= lut <= 16:
            errors.append("v050_config.lut_preset outside [0, 16]")

    v060 = preset.get("v060_config")
    if version == V060_VERSION and not isinstance(v060, Mapping):
        errors.append("v060_config must be an object for version 0.6.0")
    if v060 is not None:
        if not isinstance(v060, Mapping):
            errors.append("v060_config must be an object")
        else:
            missing = set(V060_CONFIG_FIELDS) - set(v060)
            extra = set(v060) - set(V060_CONFIG_FIELDS)
            errors.extend(f"v060_config missing: {key}" for key in sorted(missing))
            errors.extend(f"v060_config unknown: {key}" for key in sorted(extra))
            for key in ("csm_shadow_strength", "pbr_strength", "grass_density",
                        "volumetric_light", "water_reflection"):
                if key not in v060:
                    continue
                value = _number(v060[key])
                if value is None:
                    errors.append(f"v060_config.{key} must be a finite number")
                elif not 0.0 <= value <= 100.0:
                    errors.append(f"v060_config.{key} outside [0, 100]")
            aa_mode = _integer(v060.get("aa_mode"))
            if aa_mode is None:
                errors.append("v060_config.aa_mode must be an integer")
            elif not 0 <= aa_mode <= 3:
                errors.append("v060_config.aa_mode outside [0, 3]")
            if "agx_tonemap" in v060 and not isinstance(v060["agx_tonemap"], bool):
                errors.append("v060_config.agx_tonemap must be a boolean")

    def validate_engine_block(field: str, required: bool, fields: Tuple[str, ...]) -> Optional[Mapping[str, Any]]:
        value = preset.get(field)
        if value is None:
            if required:
                errors.append(f"{field} must be an object for version {version}")
            return None
        if not isinstance(value, Mapping):
            errors.append(f"{field} must be an object")
            return None
        missing = set(fields) - set(value)
        extra = set(value) - set(fields)
        errors.extend(f"{field} missing: {key}" for key in sorted(missing))
        errors.extend(f"{field} unknown: {key}" for key in sorted(extra))
        return value

    v070 = validate_engine_block("v070_config", version in (V070_VERSION, V080_VERSION), V070_CONFIG_FIELDS)
    if v070 is not None:
        ranges = {
            "csm_shadow_strength": (0.0, 100.0),
            "csm_slope_elevation_deg": (0.0, 90.0),
            "agx_exposure": (0.1, 4.0),
            "wet_moss_degreen_strength": (0.0, 1.0),
            "height_fog_density": (0.0, 1.0),
            "terrain_humidity": (0.0, 1.0),
            "terrain_roughness": (0.0, 1.0),
        }
        for key, (low, high) in ranges.items():
            value = _number(v070.get(key))
            if value is None:
                errors.append(f"v070_config.{key} must be finite")
            elif not low <= value <= high:
                errors.append(f"v070_config.{key} outside [{low}, {high}]")

    v080 = validate_engine_block("v080_config", version == V080_VERSION, V080_CONFIG_FIELDS)
    if v080 is not None:
        budgets = v080.get("hardware_budget_mib")
        if not isinstance(budgets, Mapping):
            errors.append("v080_config.hardware_budget_mib must be an object")
        else:
            expected_tiers = set(HARDWARE_DEGRADATION_MATRIX)
            errors.extend(f"v080_config.hardware_budget_mib missing: {key}"
                          for key in sorted(expected_tiers - set(budgets)))
            errors.extend(f"v080_config.hardware_budget_mib unknown: {key}"
                          for key in sorted(set(budgets) - expected_tiers))
            for key in expected_tiers & set(budgets):
                budget = _number(budgets[key])
                if budget is None or budget < 0.0:
                    errors.append(f"v080_config.hardware_budget_mib.{key} must be finite and non-negative")

    biome = preset.get("biome_config")
    if biome is not None:
        if not isinstance(biome, Mapping):
            errors.append("biome_config must be an object")
        else:
            for key, value in biome.items():
                if isinstance(value, bool) or isinstance(value, str):
                    continue
                if isinstance(value, Mapping):
                    continue
                if _number(value) is None:
                    errors.append(f"biome_config.{key} must be finite")

    _validate_day_night(preset.get("day_night"), errors)
    for field in ("vfx_tier", "recommended_gpu_tier"):
        if field in preset and not isinstance(preset[field], str):
            errors.append(f"{field} must be a string")
    if "description" in preset and not isinstance(preset["description"], str):
        errors.append("description must be a string")
    return not errors, errors


def get_preset(name: str) -> Dict[str, Any]:
    """Return a defensive copy of a curated preset by its exact name."""
    if name not in ALL_PRESETS and name not in BIOME_PRESETS:
        raise KeyError(name)
    return copy.deepcopy((ALL_PRESETS if name in ALL_PRESETS else BIOME_PRESETS)[name])


def list_presets() -> Tuple[str, ...]:
    return _PRESET_NAMES


def list_nextgen_presets() -> Tuple[str, ...]:
    """Return the additive v0.6.0 preset names."""
    return NEXTGEN_PRESET_NAMES


def list_diablo4_presets() -> Tuple[str, ...]:
    """Return the built-in Diablo 4 reference preset names."""
    return DIABLO4_PRESET_NAMES


def list_biome_presets() -> Tuple[str, ...]:
    """Return the v0.7.0 Diablo 4 biome preset identifiers."""
    return BIOME_PRESET_NAMES


def list_all_presets() -> Tuple[str, ...]:
    """Return all curated v0.5.0 through v0.8.0 preset names in catalog order."""
    return _PRESET_NAMES + DIABLO4_PRESET_NAMES + BIOME_PRESET_NAMES + NEXTGEN_PRESET_NAMES


def _resolve_hw_tier(hw_tier: Union[int, str], *, allow_auto: bool = False) -> int:
    if isinstance(hw_tier, bool):
        raise ValueError("hw_tier must be an integer tier")
    if isinstance(hw_tier, str):
        if hw_tier == "auto":
            return -1 if allow_auto else 4
        if hw_tier not in HARDWARE_TIER_VALUES:
            raise ValueError(f"Unknown hardware tier: {hw_tier}")
        tier = HARDWARE_TIER_VALUES[hw_tier]
    else:
        try:
            numeric = float(hw_tier)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("hw_tier must be an integer tier") from exc
        if not math.isfinite(numeric) or not numeric.is_integer():
            raise ValueError("hw_tier must be an integer tier")
        tier = int(numeric)
    if tier not in (0, 1, 2, 3, 4) and not (allow_auto and tier == -1):
        raise ValueError("hw_tier must be one of 0, 1, 2, 3, or 4")
    return tier


def _finite_json(value: Any, path: str = "config") -> None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            _finite_json(child, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _finite_json(child, f"{path}[{index}]")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{path} must be finite")


def _validate_export_ranges(config: Mapping[str, Any]) -> None:
    ranges = {
        "lut_preset": (0.0, 16.0),
        "exposure": (0.1, 4.0),
        "agx_exposure": (0.1, 4.0),
        "contrast": (0.2, 3.0),
        "csm_shadow_strength": (0.0, 1.0),
        "csm_shadow_strength_percent": (0.0, 100.0),
        "csm_slope_elevation_deg": (0.0, 90.0),
        "ssao_strength": (0.0, 2.0),
        "grass_density": (0.0, 1.0),
        "bloom_threshold": (1.2, 4.0),
        "height_fog_density": (0.0, 1.0),
        "vignette": (0.0, 1.0),
        "wet_moss_degreen_strength": (0.0, 1.0),
        "terrain_humidity": (0.0, 1.0),
        "terrain_roughness": (0.0, 1.0),
        "pbr_strength": (0.0, 100.0),
        "lut_strength": (0.0, 1.0),
    }
    for key, (low, high) in ranges.items():
        value = _number(config.get(key))
        if value is None or not low <= value <= high:
            raise ValueError(f"{key} outside [{low}, {high}]")
    if not isinstance(config.get("agx_tonemap"), bool):
        raise ValueError("agx_tonemap must be a boolean")


def export_map_render_config(preset_id: str, hw_tier: Union[int, str] = 4) -> Dict[str, Any]:
    """Return the canonical map/engine render configuration for a biome.

    ``hw_tier`` accepts the numeric tier or a key from :data:`HARDWARE_TIERS`.
    The returned mapping is detached from the registry and safe to serialize.
    """
    if preset_id not in BIOME_PRESETS:
        raise KeyError(preset_id)
    tier = _resolve_hw_tier(hw_tier)
    preset = copy.deepcopy(BIOME_PRESETS[preset_id])
    values = preset["biome_config"]
    engine = preset["v070_config"]
    tier_name = {4: "tier4_ultra", 3: "tier3_high", 2: "tier2_low_igpu", 1: "tier1_sm2", 0: "tier0_nogpu_safe"}[tier]
    degradation = HARDWARE_DEGRADATION_MATRIX[tier_name]
    config = {
        "schema_version": SCHEMA_VERSION,
        "engine_version": V080_VERSION,
        "preset_id": preset_id,
        "lut_preset": int(values["lut_preset"]),
        "exposure": float(values["exposure"]),
        "agx_exposure": float(engine["agx_exposure"]),
        "contrast": float(values["contrast"]),
        "lut_strength": float(preset["render_params"]["lut_strength"]),
        "pbr_strength": float(preset["v060_config"]["pbr_strength"]),
        "agx_tonemap": bool(preset["v060_config"]["agx_tonemap"]),
        "csm_shadow_strength": float(values["csm_shadow_strength"]),
        "csm_shadow_strength_percent": float(engine["csm_shadow_strength"]),
        "csm_slope_elevation_deg": float(engine["csm_slope_elevation_deg"]),
        "csm_slope_elevation": float(engine["csm_slope_elevation_deg"]),
        "csm_shadow_elevation_deg": float(engine["csm_slope_elevation_deg"]),
        "ssao_strength": float(values["ssao_strength"]),
        "grass_density": float(values["grass_density"]),
        "bloom_threshold": float(values["bloom_threshold"]),
        "height_fog_density": float(engine["height_fog_density"]),
        "vignette": float(values["vignette"]),
        "wet_moss_degreen_strength": float(engine["wet_moss_degreen_strength"]),
        "wet_moss_degreen": float(engine["wet_moss_degreen_strength"]),
        "terrain_humidity": float(engine["terrain_humidity"]),
        "terrain_moisture": float(engine["terrain_humidity"]),
        "terrain_roughness": float(engine["terrain_roughness"]),
        "force_hw_tier": tier,
        "hardware_tier": tier_name,
        "vram_budget_mib": int(VRAM_BUDGETS_MIB[tier_name]),
        "vram_budget_mb": int(VRAM_BUDGETS_MIB[tier_name]),
        "degradation": copy.deepcopy(degradation),
    }
    _finite_json(config)
    _validate_export_ranges(config)
    return config


def export_hardware_degradation_matrix(preset_id: str) -> Dict[str, Dict[str, Any]]:
    """Export all five hardware tiers for a biome with effective render values."""
    if preset_id not in BIOME_PRESETS:
        raise KeyError(preset_id)
    matrix: Dict[str, Dict[str, Any]] = {}
    for tier_name, profile in HARDWARE_DEGRADATION_MATRIX.items():
        tier = int(HARDWARE_TIER_VALUES[tier_name])
        config = export_map_render_config(preset_id, tier)
        config["effective_csm_shadow_strength_percent"] = round(
            config["csm_shadow_strength_percent"] * float(profile["csm_scale"]), 6)
        config["effective_csm_shadow_strength"] = round(
            config["csm_shadow_strength"] * float(profile["csm_scale"]), 6)
        config["effective_pbr_strength"] = round(
            config["pbr_strength"] * float(profile["pbr_scale"]), 6)
        config["effective_lut_strength"] = round(
            config["lut_strength"] * float(profile["lut_scale"]), 6)
        config["effective_grass_density"] = round(
            config["grass_density"] * float(profile["grass_scale"]), 6)
        config["effective_height_fog_density"] = round(
            config["height_fog_density"] * float(profile["fog_scale"]), 6)
        matrix[tier_name] = config
    _finite_json(matrix)
    return matrix


def generate_map_runtime_config(preset_id: str, hw_tier: Union[int, str] = "auto") -> Dict[str, Any]:
    """Build a detached Python/JSON-compatible runtime package for a biome."""
    if preset_id not in BIOME_PRESETS:
        raise KeyError(preset_id)
    tier = _resolve_hw_tier(hw_tier, allow_auto=True)
    selected_tier = 4 if tier == -1 else tier
    payload = {
        "schema_version": SCHEMA_VERSION,
        "engine_version": V080_VERSION,
        "preset_id": preset_id,
        "requested_hw_tier": tier,
        "render_config": export_map_render_config(preset_id, selected_tier),
        "hardware_degradation_matrix": export_hardware_degradation_matrix(preset_id),
    }
    _finite_json(payload)
    return copy.deepcopy(payload)


def export_map_runtime_config_package(
    preset_id: str, directory: Union[str, Path], hw_tier: Union[int, str] = "auto"
) -> Dict[str, Path]:
    """Write a map runtime JSON file and importable Python module."""
    if not isinstance(directory, (str, Path)):
        raise TypeError("directory must be a path")
    payload = generate_map_runtime_config(preset_id, hw_tier)
    base = Path(directory).resolve()
    base.mkdir(parents=True, exist_ok=True)
    stem = _safe_path(preset_id, base).stem
    json_path = base / f"{stem}.json"
    py_path = base / f"{stem}.py"
    json_payload = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    py_payload = "# Generated by war3py_studio.core.render_preset_library\nRUNTIME_CONFIG = " + repr(payload) + "\n"
    json_path.write_text(json_payload, encoding="utf-8")
    py_path.write_text(py_payload, encoding="utf-8")
    return {"json": json_path, "python": py_path}


generate_map_render_config = generate_map_runtime_config
export_map_config_package = export_map_runtime_config_package
export_map_runtime_config = export_map_runtime_config_package
export_hardware_matrix = export_hardware_degradation_matrix


def _safe_path(name_or_path: Union[str, Path], directory: Optional[Union[str, Path]]) -> Path:
    raw = Path(name_or_path)
    if directory is None:
        if raw.is_absolute():
            base = raw.parent.resolve()
            candidate = raw.resolve()
            if candidate.suffix.lower() != ".json":
                candidate = candidate.with_suffix(".json")
            if candidate.parent != base:
                raise ValueError("preset path must stay inside its parent directory")
            return candidate
        if raw.parent != Path("."):
            raise ValueError("unsafe preset path")
        directory = Path.cwd()
    elif raw.is_absolute() or raw.parent != Path("."):
        raise ValueError("unsafe preset path")
    base = Path(directory).resolve()
    filename = raw.name
    if filename.lower().endswith(".json"):
        filename = filename[:-5]
    if not _NAME_RE.fullmatch(filename) or filename in (".", ".."):
        raise ValueError("unsafe preset name")
    candidate = (base / f"{filename}.json").resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise ValueError("preset path escapes the preset directory") from exc
    return candidate


def save_user_preset(preset: Mapping[str, Any], directory: Union[str, Path], name: Optional[str] = None) -> Path:
    """Validate and atomically save a user preset below ``directory``."""
    if not isinstance(preset, Mapping):
        raise TypeError("preset must be a mapping")
    valid, errors = validate_preset(preset)
    if not valid:
        raise ValueError("invalid preset: " + "; ".join(errors))
    preset_name = preset.get("name") if name is None else name
    if not isinstance(preset_name, str):
        raise ValueError("a preset name is required")
    path = _safe_path(preset_name, directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(dict(preset), ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if not path.parent.exists():
        # Keep the path-level write hook usable for virtualized filesystems and
        # test doubles that do not materialize the mocked directory.
        path.write_text(payload, encoding="utf-8")
        return path
    temporary_name: Optional[Path] = None
    try:
        fd, temporary_path = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
        temporary_name = Path(temporary_path)
        with open(fd, "w", encoding="utf-8", newline="\n", closefd=True) as handle:
            handle.write(payload)
            handle.flush()
        temporary_name.replace(path)
    finally:
        if temporary_name is not None and temporary_name.exists():
            temporary_name.unlink()
    return path


def load_user_preset(name_or_path: Union[str, Path], directory: Optional[Union[str, Path]] = None) -> Dict[str, Any]:
    """Load, parse, and validate a user preset from a safe JSON path."""
    path = _safe_path(name_or_path, directory)
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    except (json.JSONDecodeError, ValueError, UnicodeDecodeError) as exc:
        raise ValueError("invalid preset JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("preset JSON must contain an object")
    valid, errors = validate_preset(data)
    if not valid:
        raise ValueError("invalid preset: " + "; ".join(errors))
    return data


def merge_preset_diff(base_preset: Mapping[str, Any], diff: Mapping[str, Any]) -> Dict[str, Any]:
    """Deep-merge a partial diff into a preset without mutating either input."""
    if not isinstance(base_preset, Mapping) or not isinstance(diff, Mapping):
        raise TypeError("base_preset and diff must be mappings")
    merged: Dict[str, Any] = copy.deepcopy(dict(base_preset))

    def merge(target: Dict[str, Any], patch: Mapping[str, Any], *, allow_new_keys: bool = False) -> None:
        for key, value in patch.items():
            if key not in target and not allow_new_keys:
                raise ValueError(f"unknown preset field: {key}")
            if isinstance(value, Mapping) and isinstance(target.get(key), Mapping):
                child = copy.deepcopy(dict(target[key]))
                merge(child, value, allow_new_keys=allow_new_keys or key == "day_night")
                target[key] = child
            else:
                target[key] = copy.deepcopy(value)

    merge(merged, diff)
    valid, errors = validate_preset(merged)
    if not valid:
        raise ValueError("invalid merged preset: " + "; ".join(errors))
    return merged


def _metric_number(*sources: Mapping[str, Any], keys: Tuple[str, ...]) -> Optional[float]:
    for source in sources:
        for key in keys:
            if key in source:
                value = _number(source[key])
                if value is not None:
                    return value
    return None


def build_render_diagnostics_report(gpu_profile: Mapping[str, Any], pipeline_stats: Mapping[str, Any],
                                    vfx_stats: Mapping[str, Any], active_preset: Mapping[str, Any]) -> Dict[str, Any]:
    """Build a JSON-compatible health report with actionable warnings."""
    gpu = gpu_profile if isinstance(gpu_profile, Mapping) else {}
    pipeline = pipeline_stats if isinstance(pipeline_stats, Mapping) else {}
    vfx = vfx_stats if isinstance(vfx_stats, Mapping) else {}
    preset = active_preset if isinstance(active_preset, Mapping) else {}
    warnings: List[str] = []
    penalty = 0

    msaa = _metric_number(gpu, pipeline, keys=("msaa_samples", "backbuffer_msaa", "msaa"))
    depth = str(gpu.get("selected_depth_format", gpu.get("depth_format", ""))).upper()
    intz_available = gpu.get("intz_available", gpu.get("supports_intz", True))
    if msaa is not None and msaa > 1 and ("INTZ" in depth or not bool(intz_available)):
        warnings.append("MSAA may disable INTZ depth capture; use MSAA 1x or a compatible depth format.")
        penalty += 18

    pressure = vfx.get("va_guard_pressure", pipeline.get("va_guard_pressure", vfx.get("va_guard_level")))
    pressure_text = str(pressure).upper() if pressure is not None else ""
    pressure_number = _number(pressure)
    if "L2" in pressure_text or "L3" in pressure_text or (pressure_number is not None and pressure_number >= 2):
        warnings.append("VA-Guard pressure is high (L2/L3); reduce overlays or distortion quads.")
        penalty += 16 if "L2" in pressure_text or pressure_number == 2 else 24

    gpu_pass_us = _metric_number(pipeline, vfx, gpu, keys=("gpu_pass_us_p95", "gpu_pass_us_last", "gpu_pass_us", "gpu_pass_time_us"))
    gpu_pass_ms = _metric_number(pipeline, vfx, gpu, keys=("gpu_pass_ms", "gpu_pass_time_ms"))
    pass_ms = gpu_pass_ms if gpu_pass_ms is not None else (gpu_pass_us / 1000.0 if gpu_pass_us is not None else None)
    if pass_ms is not None and pass_ms > 8.0:
        warnings.append(f"GPU pass is {pass_ms:.2f} ms, above the 8 ms budget; lower VFX tier or bloom quality.")
        penalty += min(30, 10 + int(pass_ms - 8.0) * 2)

    params = preset.get("render_params", {}) if isinstance(preset.get("render_params", {}), Mapping) else {}
    clip_ratio = _metric_number(pipeline, vfx, keys=("white_clip_ratio", "clipped_white_ratio", "highlight_clip_ratio"))
    clipped_flag = bool(pipeline.get("clipped_white_risk", vfx.get("clipped_white_risk", False)))
    exposure = _number(params.get("exposure"))
    bloom = _number(params.get("bloom_intensity"))
    threshold = _number(params.get("bloom_threshold"))
    if clipped_flag or (clip_ratio is not None and clip_ratio > 0.02) or (
            exposure is not None and bloom is not None and threshold is not None and exposure >= 3.0 and bloom >= 2.0 and threshold <= 0.6):
        warnings.append("Clipped white risk detected; reduce exposure or bloom intensity and raise bloom threshold.")
        penalty += 14

    score = max(0, min(100, 100 - penalty))
    if warnings:
        summary_lines = ["## 渲染诊断摘要", f"- 健康评分：**{score}/100**", "- 需要处理的问题："]
        summary_lines.extend(f"  - {warning}" for warning in warnings)
    else:
        summary_lines = ["## 渲染诊断摘要", f"- 健康评分：**{score}/100**", "- 未发现超过阈值的渲染风险，当前预设可以继续使用。"]
    return {
        "health_score": score,
        "warnings": warnings,
        "summary_markdown": "\n".join(summary_lines),
        "active_preset": preset.get("name", "(unknown)"),
        "metrics": {
            "gpu_pass_ms": pass_ms,
            "msaa_samples": msaa,
            "va_guard_pressure": pressure,
            "white_clip_ratio": clip_ratio,
        },
    }


__all__ = [
    "ALL_PRESETS", "BUILTIN_PRESET_NAMES", "CURATED_PRESETS", "NEXTGEN_PRESETS",
    "DIABLO4_PRESETS", "DIABLO4_PRESET_NAMES", "BIOME_PRESETS", "BIOME_PRESET_NAMES", "BIOME_PRESET_ALIASES",
    "X64_TAKEOVER_MODES", "X64_BIOME_CONFIG_FIELDS", "X64_BIOME_PRESETS",
    "X64_CANONICAL_BIOME_IDS", "X64_CANONICAL_TO_ID", "X64_ID_TO_CANONICAL",
    "HARDWARE_COMPATIBILITY_PROFILES",
    "HARDWARE_COMPATIBILITY_TIERS", "HARDWARE_TIER_PROFILES", "HARDWARE_TIERS",
    "HARDWARE_DEGRADATION_MATRIX", "HARDWARE_TIER_VALUES", "NEXTGEN_PRESET_NAMES", "PARAM_RANGES",
    "PRESETS", "PRESET_LIBRARY",
    "BLOOM_THRESHOLD_MIN", "CSM_MAX_CASTERS", "CSM_RESOLUTION", "GRASS_MAX_TUFTS",
    "HARDWARE_TIER_BUDGETS", "SCHEMA_VERSION", "V050_STRUCT_SIZE",
    "V060_CONFIG_FIELDS", "V060_PIPELINE_LIMITS", "V060_VERSION", "V070_CONFIG_FIELDS", "V070_VERSION",
    "V080_CONFIG_FIELDS", "V080_VERSION", "VRAM_BUDGETS_MIB",
    "build_render_diagnostics_report", "export_hardware_degradation_matrix", "export_hardware_matrix",
    "export_map_config_package", "export_map_render_config", "export_map_runtime_config",
    "export_map_runtime_config_package", "generate_map_render_config",
    "export_x64_biome_config", "export_x64_renderer_config", "export_x64_lookdev_config",
    "generate_map_runtime_config", "get_preset", "list_all_presets", "list_biome_presets", "list_diablo4_presets",
    "list_nextgen_presets",
    "list_presets", "load_user_preset",
    "merge_preset_diff", "save_user_preset", "validate_preset",
]
