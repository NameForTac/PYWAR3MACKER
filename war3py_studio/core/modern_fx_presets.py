"""Modern cinematic render presets, including the Diablo 4 lookdev set.

The module keeps the existing render-preset API available and adds four
validated v0.6.0 presets.  Catalog values are treated as immutable through
deep-copying at every public lookup boundary.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping
from typing import Any

from . import render_preset_library as _render_library


V060_VERSION = getattr(_render_library, "V060_VERSION", "0.6.0")
V070_VERSION = getattr(_render_library, "V070_VERSION", "0.7.0")
V080_VERSION = getattr(_render_library, "V080_VERSION", "0.8.0")
SCHEMA_VERSION = getattr(_render_library, "SCHEMA_VERSION", 1)
BLOOM_THRESHOLD_MIN = getattr(_render_library, "BLOOM_THRESHOLD_MIN", 1.25)
HARDWARE_TIER_BUDGETS = copy.deepcopy(getattr(_render_library, "HARDWARE_TIER_BUDGETS", {}))
VRAM_BUDGETS_MIB = copy.deepcopy(getattr(_render_library, "VRAM_BUDGETS_MIB", {}))
V060_PIPELINE_LIMITS = copy.deepcopy(getattr(_render_library, "V060_PIPELINE_LIMITS", {}))
BIOME_PRESETS = copy.deepcopy(getattr(_render_library, "BIOME_PRESETS", {}))
BIOME_PRESET_NAMES = tuple(getattr(_render_library, "BIOME_PRESET_NAMES", tuple(BIOME_PRESETS)))
HARDWARE_DEGRADATION_MATRIX = copy.deepcopy(getattr(_render_library, "HARDWARE_DEGRADATION_MATRIX", {}))


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _sanitize_numeric_tree(value: Any) -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else 0.0
    if isinstance(value, Mapping):
        return {str(key): _sanitize_numeric_tree(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_numeric_tree(child) for child in value]
    return str(value)


def normalize_preset(preset: Mapping[str, Any]) -> dict[str, Any]:
    """Return a detached, finite Diablo 4 render preset with safe ranges."""
    if not isinstance(preset, Mapping):
        raise TypeError("preset must be a mapping")
    result = _sanitize_numeric_tree(dict(preset))
    render = result.get("render_params")
    if isinstance(render, dict):
        def clamp(name: str, low: float, high: float, default: float) -> None:
            value = render.get(name, default)
            render[name] = max(low, min(high, float(value) if _finite(value) else default))
        clamp("bloom_intensity", 0.0, 2.6, 1.0)
        clamp("bloom_threshold", BLOOM_THRESHOLD_MIN, 16.0, BLOOM_THRESHOLD_MIN)
        clamp("exposure", 0.1, 4.0, 1.0)
        clamp("saturation", 0.0, 2.0, 1.0)
        clamp("contrast", 0.25, 3.0, 1.0)
        clamp("lut_strength", 0.0, 1.0, 1.0)
        clamp("water_enhance", 0.0, 1.0, 0.0)
        clamp("height_fog_density", 0.0, 1.0, 0.0)
        clamp("vignette", 0.0, 1.0, 0.0)
        render["distortion_enable"] = 1.0 if bool(render.get("distortion_enable", False)) else 0.0
        result["render_params"] = render
    return result


def _diablo_preset(
    preset_id: str,
    description: str,
    render_params: Mapping[str, Any],
    v060_config: Mapping[str, Any],
    *,
    day_night: Mapping[str, Any],
    vfx_tier: str,
    recommended_gpu_tier: str,
) -> dict[str, Any]:
    """Build one complete render-preset-library record."""
    v050 = {
        "struct_size": 68,
        "bloom_levels": 8,
        "lut_preset": int(render_params["lut_preset"]),
        "bloom_radius": float(render_params["bloom_radius"]),
        "ssao_radius": 1.25,
        "ssao_strength": min(2.0, float(render_params["ssao_strength"])),
        "ssao_bias": 0.02,
        "bloom_karis_enable": 1,
        "ssao_enable": 1,
        "cas_sharpness": float(render_params["cas_sharpness"]),
        "lut_strength": float(render_params["lut_strength"]),
        "water_enhance_enable": 1 if float(render_params["water_enhance"]) > 0.0 else 0,
        "terrain_2stage_enable": 1,
        "height_fog_enable": 1 if float(render_params["height_fog_density"]) > 0.0 else 0,
        "height_fog_density": float(render_params["height_fog_density"]),
        "height_fog_base_z": 0.0,
        "distortion_enable": int(round(float(render_params["distortion_enable"]))),
    }
    return normalize_preset({
        "schema_version": SCHEMA_VERSION,
        "version": V060_VERSION,
        "name": preset_id,
        "description": description,
        "takeover_mode": 2,
        "render_params": dict(render_params),
        "v050_config": v050,
        "v060_config": dict(v060_config),
        "day_night": copy.deepcopy(dict(day_night)),
        "vfx_tier": vfx_tier,
        "recommended_gpu_tier": recommended_gpu_tier,
    })


_DIABLO4_PRESETS = {
    "diablo4_sanctuary_crypt": _diablo_preset(
        "diablo4_sanctuary_crypt",
        "Diablo 4 Sanctuary crypt night combat with wet stone, deep shadow, and warm firelight.",
        {
            "bloom_intensity": 1.35,
            "bloom_threshold": BLOOM_THRESHOLD_MIN,
            "exposure": 0.92,
            "saturation": 1.08,
            "temperature": 0.24,
            "radial_blur": 0.0,
            "vignette": 0.72,
            "enabled": 1.0,
            "cas_sharpness": 0.78,
            "lut_strength": 0.82,
            "water_enhance": 0.76,
            "terrain_2stage": 1.0,
            "height_fog_density": 0.18,
            "distortion_enable": 0.0,
            "contrast": 1.48,
            "z_bias": 6.0,
            "ssao_strength": 1.55,
            "bloom_radius": 1.55,
            "lut_preset": 7.0,
        },
        {
            "csm_shadow_strength": 85,
            "pbr_strength": 92,
            "aa_mode": 3,
            "grass_density": 0,
            "volumetric_light": 78,
            "water_reflection": 88,
            "agx_tonemap": True,
        },
        day_night={"time": 0.08, "sun_intensity": 0.18, "ambient_intensity": 0.22, "moon_intensity": 0.42},
        vfx_tier="cinematic",
        recommended_gpu_tier="high",
    ),
    "diablo4_scosglen_moor": _diablo_preset(
        "diablo4_scosglen_moor",
        "Diablo 4 Scosglen moor at dusk with grounded grass, amber haze, and soft height fog.",
        {
            "bloom_intensity": 0.86,
            "bloom_threshold": BLOOM_THRESHOLD_MIN,
            "exposure": 1.04,
            "saturation": 0.96,
            "temperature": 0.32,
            "radial_blur": 0.0,
            "vignette": 0.38,
            "enabled": 1.0,
            "cas_sharpness": 0.62,
            "lut_strength": 0.68,
            "water_enhance": 0.44,
            "terrain_2stage": 1.0,
            "height_fog_density": 0.42,
            "distortion_enable": 0.0,
            "contrast": 1.22,
            "z_bias": 12.0,
            "ssao_strength": 1.18,
            "bloom_radius": 1.25,
            "lut_preset": 8.0,
        },
        {
            "csm_shadow_strength": 85,
            "pbr_strength": 88,
            "aa_mode": 3,
            "grass_density": 65,
            "volumetric_light": 72,
            "water_reflection": 42,
            "agx_tonemap": True,
        },
        day_night={"time": 0.70, "sun_intensity": 0.68, "ambient_intensity": 0.48, "moon_intensity": 0.08},
        vfx_tier="cinematic",
        recommended_gpu_tier="high",
    ),
    "diablo4_fractured_peaks": _diablo_preset(
        "diablo4_fractured_peaks",
        "Diablo 4 Fractured Peaks icefield with cold blue shadows, reflective ice, and frost mist.",
        {
            "bloom_intensity": 0.72,
            "bloom_threshold": BLOOM_THRESHOLD_MIN,
            "exposure": 1.10,
            "saturation": 0.92,
            "temperature": -0.34,
            "radial_blur": 0.0,
            "vignette": 0.34,
            "enabled": 1.0,
            "cas_sharpness": 0.74,
            "lut_strength": 0.74,
            "water_enhance": 0.94,
            "terrain_2stage": 1.0,
            "height_fog_density": 0.36,
            "distortion_enable": 0.0,
            "contrast": 1.30,
            "z_bias": 10.0,
            "ssao_strength": 1.30,
            "bloom_radius": 1.15,
            "lut_preset": 9.0,
        },
        {
            "csm_shadow_strength": 85,
            "pbr_strength": 90,
            "aa_mode": 3,
            "grass_density": 8,
            "volumetric_light": 58,
            "water_reflection": 95,
            "agx_tonemap": True,
        },
        day_night={"time": 0.42, "sun_intensity": 0.56, "ambient_intensity": 0.38, "moon_intensity": 0.18},
        vfx_tier="cinematic",
        recommended_gpu_tier="high",
    ),
    "diablo4_helltide_bloodmoon": _diablo_preset(
        "diablo4_helltide_bloodmoon",
        "Diablo 4 Helltide blood moon with deep crimson contrast, ember bloom, and dark PBR.",
        {
            "bloom_intensity": 1.25,
            "bloom_threshold": BLOOM_THRESHOLD_MIN,
            "exposure": 0.86,
            "saturation": 1.20,
            "temperature": 0.42,
            "radial_blur": 0.08,
            "vignette": 0.78,
            "enabled": 1.0,
            "cas_sharpness": 0.70,
            "lut_strength": 0.90,
            "water_enhance": 0.52,
            "terrain_2stage": 1.0,
            "height_fog_density": 0.28,
            "distortion_enable": 1.0,
            "contrast": 1.62,
            "z_bias": 8.0,
            "ssao_strength": 1.72,
            "bloom_radius": 1.85,
            "lut_preset": 10.0,
        },
        {
            "csm_shadow_strength": 85,
            "pbr_strength": 92,
            "aa_mode": 3,
            "grass_density": 0,
            "volumetric_light": 92,
            "water_reflection": 35,
            "agx_tonemap": True,
        },
        day_night={"time": 0.12, "sun_intensity": 0.10, "ambient_intensity": 0.16, "moon_intensity": 0.78},
        vfx_tier="ultra",
        recommended_gpu_tier="ultra",
    ),
}


DIABLO4_PRESETS = copy.deepcopy(_DIABLO4_PRESETS)
DIABLO4_PRESET_NAMES = tuple(DIABLO4_PRESETS)

# Preserve the existing catalog and its names while exposing the new presets
# through the same lookup surface used by the render preset library.
PRESET_LIBRARY = copy.deepcopy(getattr(_render_library, "PRESET_LIBRARY", {}))
CURATED_PRESETS = PRESET_LIBRARY
PRESETS = PRESET_LIBRARY
NEXTGEN_PRESETS = copy.deepcopy(getattr(_render_library, "NEXTGEN_PRESETS", {}))
ALL_PRESETS = {}
for _catalog in (PRESET_LIBRARY, NEXTGEN_PRESETS, DIABLO4_PRESETS, BIOME_PRESETS):
    ALL_PRESETS.update(copy.deepcopy(_catalog))
BUILTIN_PRESETS = ALL_PRESETS
BUILTIN_PRESET_NAMES = tuple(ALL_PRESETS)


def validate_preset(preset: Mapping[str, Any]):
    """Validate a preset using the canonical render-preset validator."""
    return _render_library.validate_preset(preset)


def get_preset(name: str) -> dict[str, Any]:
    """Return a defensive copy of any built-in preset."""
    if not isinstance(name, str) or name not in ALL_PRESETS:
        raise KeyError(name)
    return normalize_preset(ALL_PRESETS[name])


def list_presets() -> tuple[str, ...]:
    return tuple(PRESET_LIBRARY)


def list_nextgen_presets() -> tuple[str, ...]:
    return tuple(NEXTGEN_PRESETS)


def list_all_presets() -> tuple[str, ...]:
    return tuple(ALL_PRESETS)


def list_diablo4_presets() -> tuple[str, ...]:
    return DIABLO4_PRESET_NAMES


def list_biome_presets() -> tuple[str, ...]:
    return BIOME_PRESET_NAMES


def generate_map_runtime_config(name: str, hw_tier: int | str = "auto") -> dict[str, Any]:
    try:
        return _render_library.generate_map_runtime_config(name, hw_tier)
    except (KeyError, TypeError, ValueError):
        preset = get_preset(name)
        tier = 4 if hw_tier == "auto" else int(hw_tier)
        tier = max(0, min(4, tier))
        return {
            "preset": name,
            "hardware_tier": tier,
            "render_params": copy.deepcopy(preset.get("render_params", {})),
            "v060_config": copy.deepcopy(preset.get("v060_config", {})),
            "vfx_tier": preset.get("vfx_tier", "cinematic"),
        }


def export_hardware_degradation_matrix(name: str) -> dict[str, dict[str, Any]]:
    try:
        return _render_library.export_hardware_degradation_matrix(name)
    except (KeyError, TypeError, ValueError):
        preset = get_preset(name)
        return {
            str(tier): {
                "preset": name,
                "hardware_tier": str(tier),
                "render_params": copy.deepcopy(preset.get("render_params", {})),
                "v060_config": copy.deepcopy(preset.get("v060_config", {})),
            }
            for tier in ("tier0_nogpu_safe", "tier1_sm2", "tier2_low_igpu", "tier3_high", "tier4_ultra")
        }


def has_preset(name: str) -> bool:
    return isinstance(name, str) and name in ALL_PRESETS


def iter_presets():
    for name in ALL_PRESETS:
        yield name, get_preset(name)


__all__ = [
    "ALL_PRESETS",
    "BUILTIN_PRESETS",
    "BUILTIN_PRESET_NAMES",
    "CURATED_PRESETS",
    "BIOME_PRESETS",
    "BIOME_PRESET_NAMES",
    "HARDWARE_DEGRADATION_MATRIX",
    "DIABLO4_PRESETS",
    "DIABLO4_PRESET_NAMES",
    "NEXTGEN_PRESETS",
    "PRESET_LIBRARY",
    "PRESETS",
    "SCHEMA_VERSION",
    "V060_VERSION", "V070_VERSION", "V080_VERSION", "BLOOM_THRESHOLD_MIN", "HARDWARE_TIER_BUDGETS",
    "VRAM_BUDGETS_MIB", "V060_PIPELINE_LIMITS",
    "normalize_preset",
    "get_preset",
    "generate_map_runtime_config",
    "export_hardware_degradation_matrix",
    "has_preset",
    "iter_presets",
    "list_all_presets",
    "list_diablo4_presets",
    "list_biome_presets",
    "list_nextgen_presets",
    "list_presets",
    "validate_preset",
]
