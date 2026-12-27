"""Deterministic MMRFX preset library and safe v0.6.0 parameter helpers.

The preset data is deliberately plain JSON-compatible data.  This keeps the
library usable by the editor, offline exporters, and older Studio callers that
only understand ``layers`` and ``meta``.
"""

from __future__ import annotations

import copy
import json
import math
from typing import Any, Iterable, Mapping, MutableMapping, Optional


VFX_V060_VERSION = "0.6.0"
PRESET_SCHEMA_VERSION = VFX_V060_VERSION
HDR_EMISSIVE_MIN = 1.2
HDR_EMISSIVE_MAX = 2.6
MAX_PARAMETER = 1_000_000.0
MAX_PARTICLES = 1_000_000

# Point-light defaults stay below the same Linear HDR ceiling as emissive
# layers.  Tinted colors preserve hue through bloom instead of producing a
# white starburst at the center of every preset.
_SCHOOL_LIGHT_COLORS = {
    "frost": "#9BDFFFFF",
    "holy": "#FFE9A8FF",
    "celestial": "#BFD8FFFF",
    "fire": "#FF8A3DFF",
    "csm_ember": "#FF7040FF",
    "abyss": "#E15A3CFF",
    "blood": "#E83B55FF",
    "void": "#B48CFFFF",
    "dark_sanctuary": "#A78BDAFF",
    "boss": "#C7A8FFFF",
    "ultimate": "#FFD36AFF",
}

DIABLO4_HERO_CLASSES = (
    "barbarian", "sorcerer", "rogue", "druid", "necromancer", "spiritborn",
    "paladin", "monk", "crusader", "demon_hunter", "blood_knight", "rune_master",
    "witch_doctor", "assassin", "amazon",
)
DIABLO4_BOSS_CALAMITIES = ("ashava_plague", "duriel_rot", "andariel_torment")


def _finite(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


def clamp_finite(value: Any, low: float, high: float, default: float = 0.0) -> float:
    """Return a deterministic finite value inside an inclusive interval."""
    if low > high:
        raise ValueError("low must not exceed high")
    return max(float(low), min(float(high), _finite(value, default)))


def _clamp_active_hdr(value: Any, default: float = 0.0) -> float:
    number = _finite(value, default)
    if number <= 0.0:
        return 0.0
    return max(HDR_EMISSIVE_MIN, min(HDR_EMISSIVE_MAX, number))


def _clamp_for_key(key: str, value: Any) -> Any:
    lower = key.lower()
    if isinstance(value, bool) or value is None:
        return value
    if lower in {"duration", "delay", "start", "end", "radius", "range", "soft_range", "soft_depth_fade_range", "soft_depth_fade", "ground_bounce_height", "life", "size", "width", "width_tail", "rate", "segments", "subdiv", "inner_radius", "outer_radius"}:
        return clamp_finite(value, 0.0, MAX_PARAMETER)
    if lower in {"particle_count", "particles", "max_particles", "burst"}:
        bounded = clamp_finite(value, 0.0, float(MAX_PARTICLES))
        return int(bounded) if isinstance(value, int) and not isinstance(value, bool) else bounded
    if lower in {"spread_deg"}:
        return clamp_finite(value, 0.0, 360.0)
    if lower in {"hdr_intensity", "hdr_emissive_gain", "emissive_gain"}:
        return _clamp_active_hdr(value, HDR_EMISSIVE_MIN)
    if lower in {"dissolve_edge_glow", "edge_glow"}:
        return clamp_finite(value, 0.0, HDR_EMISSIVE_MAX, 0.0)
    if lower in {"dissolve_edge_width"}:
        return clamp_finite(value, 0.0, 0.35)
    if lower in {"distortion_strength", "screen_distortion_strength", "shockwave_strength", "strength"}:
        return clamp_finite(value, 0.0, 4.0)
    if lower in {"point_light_intensity", "light_intensity", "intensity"}:
        return _clamp_active_hdr(value, 0.0)
    if lower in {"bounce_restitution"}:
        return clamp_finite(value, 0.0, 0.95)
    if lower in {"curl_freq"}:
        return clamp_finite(value, 0.0001, 10.0, 0.02)
    if lower in {"curl_strength", "curl_turbulence"}:
        return clamp_finite(value, 0.0, 4096.0)
    if lower in {"gravity", "drag", "vortex", "jitter", "jitter_hz", "uv_scroll"}:
        return clamp_finite(value, -MAX_PARAMETER, MAX_PARAMETER)
    number = _finite(value, 0.0)
    return int(number) if isinstance(value, int) and not isinstance(value, bool) else number


def _sanitize(value: Any, key: str = "") -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return _clamp_for_key(key, value)
    if isinstance(value, Mapping):
        return {str(item_key): _sanitize(item, str(item_key)) for item_key, item in value.items()}
    if isinstance(value, (list, tuple)):
        result = [_sanitize(item, key) for item in value]
        if key.lower() in {"life", "size", "speed", "inner_radius", "outer_radius"} and len(result) >= 2:
            try:
                if float(result[0]) > float(result[1]):
                    result[0], result[1] = result[1], result[0]
            except (TypeError, ValueError, OverflowError):
                pass
        return result
    if isinstance(value, (set, frozenset)):
        items = [_sanitize(item, key) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return str(value)


def clamp_preset_parameters(preset: Mapping[str, Any]) -> dict[str, Any]:
    """Deep-copy and clamp finite v0.6.0 parameters without dropping fields."""
    if not isinstance(preset, Mapping):
        raise TypeError("preset must be a mapping")
    result = _sanitize(preset)
    result.setdefault("version", VFX_V060_VERSION)
    result.setdefault("vfx_version", VFX_V060_VERSION)
    if "duration" in result:
        result["duration"] = clamp_finite(result["duration"], 0.001, MAX_PARAMETER, 1.0)
    if isinstance(result.get("layers"), list):
        for layer in result["layers"]:
            if isinstance(layer, MutableMapping):
                layer.setdefault("hdr_intensity", 1.0)
                layer["hdr_intensity"] = _clamp_active_hdr(layer["hdr_intensity"], HDR_EMISSIVE_MIN)
                if "soft_depth_fade_range" in layer:
                    layer["soft_range"] = layer["soft_depth_fade_range"]
                elif "soft_range" in layer:
                    layer["soft_depth_fade_range"] = layer["soft_range"]
    dark4_limit = HDR_EMISSIVE_MAX

    def clamp_thermal(value: Any, in_light: bool = False) -> None:
        if isinstance(value, MutableMapping):
            for key, child in list(value.items()):
                lower = str(key).lower()
                child_is_light = in_light or lower in {"lights", "light_envelopes", "light_bindings", "dynamic_lights", "dynamic_point_lights", "point_light_burst"}
                if lower in {"hdr_intensity", "hdr_emissive_gain", "emissive_gain"} or (child_is_light and lower in {"intensity", "thermal_intensity"}):
                    if isinstance(child, (int, float)) and not isinstance(child, bool):
                        value[key] = 0.0 if _finite(child, 0.0) <= 0.0 else max(HDR_EMISSIVE_MIN, min(dark4_limit, _finite(child, 0.0)))
                    elif isinstance(child, (list, tuple)):
                        value[key] = [0.0 if _finite(item, 0.0) <= 0.0 else max(HDR_EMISSIVE_MIN, min(dark4_limit, _finite(item, 0.0))) if isinstance(item, (int, float)) and not isinstance(item, bool) else 0.0 for item in child]
                elif lower in {"dissolve_edge_glow", "edge_glow"}:
                    if isinstance(child, (int, float)) and not isinstance(child, bool):
                        value[key] = clamp_finite(child, 0.0, dark4_limit)
                    elif isinstance(child, (list, tuple)):
                        value[key] = [clamp_finite(item, 0.0, dark4_limit) if isinstance(item, (int, float)) and not isinstance(item, bool) else 0.0 for item in child]
                clamp_thermal(value[key], child_is_light)
        elif isinstance(value, list):
            for child in value:
                clamp_thermal(child, in_light)

    clamp_thermal(result)
    for key in ("soft_depth_fade", "distortion_shockwave", "point_light_burst", "screen_distortion"):
        if key in result and not isinstance(result[key], Mapping):
            result[key] = {"enabled": bool(result[key])}
    if isinstance(result.get("soft_depth_fade"), MutableMapping):
        fade = result["soft_depth_fade"]
        fade["near"] = clamp_finite(fade.get("near", 0.0), 0.0, MAX_PARAMETER)
        fade["far"] = max(fade["near"], clamp_finite(fade.get("far", fade.get("range", 0.0)), 0.0, MAX_PARAMETER))
    return result


sanitize_preset = clamp_preset_parameters
normalize_preset = clamp_preset_parameters
clamp_preset = clamp_preset_parameters


def _preset(name: str, school: str, duration: float, *, hdr: float, soft_range: float, distortion: float, light_intensity: float, texture: str) -> dict[str, Any]:
    light_color = _SCHOOL_LIGHT_COLORS.get(school, "#C7D8FFFF")
    light_gain = _clamp_active_hdr(light_intensity, 0.0)
    soft_depth_fade = {"enabled": True, "range": soft_range, "near": 0.0, "far": soft_range}
    distortion_shockwave = {"enabled": distortion > 0.0, "strength": distortion, "radius": soft_range, "duration": min(duration, 1.0)}
    point_light_burst = {"enabled": light_gain > 0.0, "intensity": light_gain, "radius": soft_range, "duration": min(duration, 0.5), "color": light_color, "fullscreen": False}
    screen_distortion = {"enabled": distortion > 0.0, "strength": distortion * 0.5, "duration": min(duration, 1.0)}
    linkage = {"soft_depth_fade": soft_depth_fade, "hdr_emissive_gain": hdr, "distortion_shockwave": distortion_shockwave, "point_light_burst": point_light_burst, "screen_distortion": screen_distortion}
    layer_keyframes = [
        {"time": 0.0, "value": 0.0, "curve": "ease_in", "interpolation": "ease_in"},
        {"time": round(duration * 0.42, 4), "value": 1.0, "curve": "smooth", "interpolation": "smooth"},
        {"time": duration, "value": 0.0, "curve": "ease_out", "interpolation": "ease_out"},
    ]
    light_bindings = [{
        "name": f"{name}_point_light_bind", "type": "point_light", "mode": "world_3d",
        "source": "layers[0]", "target": "lights[0]", "position": [0.0, 0.0, 0.0],
        "keyframes": layer_keyframes,
    }]
    decal_bindings = [{
        "name": f"{name}_ground_decal_bind", "type": "ground_decal", "mode": "ground_projected",
        "source": "layers[0]", "target": "ground_runes[0]", "normal": [0.0, 0.0, 1.0],
        "height_offset": 0.02, "keyframes": layer_keyframes,
    }]
    return {
        "name": name,
        "preset_id": name,
        "version": VFX_V060_VERSION,
        "vfx_version": VFX_V060_VERSION,
        "schema_version": 2,
        "duration": duration,
        "loop": False,
        "textures": [{"path": texture}],
        "layers": [
            {
                "type": "emitter",
                "blend": "additive",
                "render_mode": "billboard",
                "burst": 32,
                "rate": 16.0,
                "duration": duration,
                "life": [0.35, min(2.0, duration)],
                "size": [10.0, 36.0],
                "hdr_intensity": hdr,
                "soft_depth": True,
                "soft_depth_fade_range": soft_range,
                "soft_range": soft_range,
                "texture": texture,
                "emission_delay": 0.0,
                "keyframes": layer_keyframes,
                "particle_area_ratio": 0.12,
            }
        ],
        "soft_depth_fade": soft_depth_fade,
        "hdr_emissive_gain": hdr,
        "distortion_shockwave": distortion_shockwave,
        "point_light_burst": point_light_burst,
        "screen_distortion": screen_distortion,
        "distortions": [{"name": f"{name}_shockwave", **distortion_shockwave}],
        "lights": [{"name": f"{name}_burst", "radius": soft_range, "intensity": light_gain, "color": light_color, "fullscreen": False}],
        "linkage": linkage,
        "light_bindings": light_bindings,
        "dynamic_point_lights": copy.deepcopy(light_bindings),
        "ground_runes": [{"name": f"{name}_ground_rune", "delay": 0.0, "duration": duration, "radius": soft_range, "opacity": [0.0, 0.8, 0.0]}],
        "decal_bindings": decal_bindings,
        "ground_decal_bindings": copy.deepcopy(decal_bindings),
        "hero_linkage": {"classes": list(DIABLO4_HERO_CLASSES), "active_class": None},
        "boss_linkage": {"enabled": False, "calamities": list(DIABLO4_BOSS_CALAMITIES)},
        "meta": {"school": school, "style": "diablo4_dark", "vfx_version": VFX_V060_VERSION, "linear_hdr_safety_min": HDR_EMISSIVE_MIN, "linear_hdr_safety_max": HDR_EMISSIVE_MAX, "hero_classes": list(DIABLO4_HERO_CLASSES), "boss_calamities": list(DIABLO4_BOSS_CALAMITIES)},
        "metadata": {"school": school, "style": "diablo4_dark", "vfx_version": VFX_V060_VERSION, "linkage": linkage, "hero_classes": list(DIABLO4_HERO_CLASSES), "boss_calamities": list(DIABLO4_BOSS_CALAMITIES)},
    }


_PRESETS: dict[str, dict[str, Any]] = {
    "sanctuary_nova_v2": _preset("sanctuary_nova_v2", "holy", 2.6, hdr=4.2, soft_range=40.0, distortion=0.2, light_intensity=4.5, texture="vfx/sanctuary_rune.png"),
    "abyss_meteor_storm_v2": _preset("abyss_meteor_storm_v2", "abyss", 3.2, hdr=4.5, soft_range=80.0, distortion=0.7, light_intensity=5.5, texture="vfx/abyss_meteor.png"),
    "celestial_judgment_beam_v2": _preset("celestial_judgment_beam_v2", "celestial", 2.4, hdr=4.5, soft_range=48.0, distortion=0.35, light_intensity=5.0, texture="vfx/celestial_beam.png"),
    "blood_moon_cleave_v2": _preset("blood_moon_cleave_v2", "blood", 1.35, hdr=4.5, soft_range=32.0, distortion=0.5, light_intensity=4.0, texture="vfx/blood_moon_arc.png"),
    "void_vortex_portal_v2": _preset("void_vortex_portal_v2", "void", 3.0, hdr=3.6, soft_range=64.0, distortion=1.0, light_intensity=4.0, texture="vfx/void_portal.png"),
    "phoenix_rebirth_aura_v2": _preset("phoenix_rebirth_aura_v2", "fire", 3.4, hdr=4.5, soft_range=88.0, distortion=0.25, light_intensity=6.0, texture="vfx/phoenix_flame.png"),
    "frost_nova_v2": _preset("frost_nova_v2", "frost", 2.4, hdr=4.5, soft_range=36.0, distortion=0.45, light_intensity=4.0, texture="vfx/frost_nova.png"),
    "boss_aura_v2": _preset("boss_aura_v2", "boss", 6.0, hdr=4.5, soft_range=99.0, distortion=0.3, light_intensity=4.5, texture="vfx/boss_aura.png"),
    "ultimate_4stage_v2": _preset("ultimate_4stage_v2", "ultimate", 4.0, hdr=4.5, soft_range=72.0, distortion=0.8, light_intensity=6.0, texture="vfx/ultimate_core.png"),
    "ultimate_holy_cataclysm_v060": _preset("ultimate_holy_cataclysm_v060", "holy", 4.8, hdr=4.5, soft_range=96.0, distortion=1.0, light_intensity=8.0, texture="vfx/holy_cataclysm.png"),
    "dark_sanctuary_boss_unseal_v060": _preset("dark_sanctuary_boss_unseal_v060", "dark_sanctuary", 6.5, hdr=4.5, soft_range=180.0, distortion=1.25, light_intensity=8.0, texture="vfx/dark_sanctuary.png"),
    "frost_citadel_blizzard_v060": _preset("frost_citadel_blizzard_v060", "frost", 7.0, hdr=4.5, soft_range=220.0, distortion=0.9, light_intensity=7.0, texture="vfx/frost_citadel.png"),
    "csm_ember_storm_v060": _preset("csm_ember_storm_v060", "csm_ember", 5.5, hdr=4.5, soft_range=140.0, distortion=1.1, light_intensity=8.0, texture="vfx/csm_ember_storm.png"),
    "holy_judgment_pillar_v2": _preset("holy_judgment_pillar_v2", "holy", 3.1, hdr=3.6, soft_range=72.0, distortion=0.45, light_intensity=3.6, texture="vfx/holy_judgment_pillar.png"),
    "shadow_vortex_v2": _preset("shadow_vortex_v2", "void", 3.8, hdr=3.4, soft_range=86.0, distortion=1.2, light_intensity=3.4, texture="vfx/shadow_vortex.png"),
    "chain_lightning_storm_v2": _preset("chain_lightning_storm_v2", "storm", 2.7, hdr=3.6, soft_range=94.0, distortion=0.8, light_intensity=3.6, texture="vfx/chain_lightning_storm.png"),
    "toxic_marsh_fog_v2": _preset("toxic_marsh_fog_v2", "abyss", 5.4, hdr=3.2, soft_range=120.0, distortion=0.35, light_intensity=2.8, texture="vfx/toxic_marsh_fog.png"),
    "frost_crack_decal_v2": _preset("frost_crack_decal_v2", "frost", 4.2, hdr=3.3, soft_range=88.0, distortion=0.55, light_intensity=3.0, texture="vfx/frost_crack_decal.png"),
    "temple_brazier_warmth_v2": _preset("temple_brazier_warmth_v2", "fire", 6.0, hdr=3.0, soft_range=44.0, distortion=0.08, light_intensity=2.6, texture="vfx/temple_brazier.png"),
    "soul_siphon_beam_v2": _preset("soul_siphon_beam_v2", "void", 2.9, hdr=3.6, soft_range=110.0, distortion=0.65, light_intensity=3.6, texture="vfx/soul_siphon_beam.png"),
    "necromancer_bone_spear_v2": _preset("necromancer_bone_spear_v2", "dark_sanctuary", 1.8, hdr=3.2, soft_range=70.0, distortion=0.3, light_intensity=2.8, texture="vfx/necromancer_bone_spear.png"),
    "boss_ashava_plague_v2": _preset("boss_ashava_plague_v2", "boss", 7.2, hdr=3.6, soft_range=180.0, distortion=1.0, light_intensity=3.6, texture="vfx/boss_ashava_plague.png"),
    "boss_duriel_rot_v2": _preset("boss_duriel_rot_v2", "boss", 6.8, hdr=3.5, soft_range=160.0, distortion=0.85, light_intensity=3.4, texture="vfx/boss_duriel_rot.png"),
    "boss_andariel_torment_v2": _preset("boss_andariel_torment_v2", "boss", 7.4, hdr=3.6, soft_range=200.0, distortion=1.15, light_intensity=3.6, texture="vfx/boss_andariel_torment.png"),
}


PRESET_LIBRARY = {name: clamp_preset_parameters(value) for name, value in _PRESETS.items()}
MMRFX_PRESETS = PRESET_LIBRARY
BUILTIN_PRESETS = PRESET_LIBRARY
BUILTIN_MMRFX_PRESETS = PRESET_LIBRARY
PRESETS = PRESET_LIBRARY


def list_presets(prefix: Optional[str] = None) -> list[str]:
    """List preset identifiers in stable lexical order."""
    names = sorted(PRESET_LIBRARY)
    if prefix is None:
        return names
    prefix_text = str(prefix).lower()
    return [name for name in names if name.lower().startswith(prefix_text)]


def query_presets(query: Optional[str] = None, *, school: Optional[str] = None, version: Optional[str] = None) -> list[dict[str, Any]]:
    """Return deterministic deep copies matching optional metadata filters."""
    query_text = str(query).lower() if query is not None else None
    school_text = str(school).lower() if school is not None else None
    version_text = str(version) if version is not None else None
    result: list[dict[str, Any]] = []
    for name in list_presets():
        preset = PRESET_LIBRARY[name]
        meta = preset.get("meta", {})
        if query_text is not None and query_text not in name.lower():
            continue
        if school_text is not None and str(meta.get("school", "")).lower() != school_text:
            continue
        if version_text is not None and str(preset.get("version")) != version_text:
            continue
        result.append(copy.deepcopy(preset))
    return result


def get_preset(name: str, default: Optional[Mapping[str, Any]] = None) -> Optional[dict[str, Any]]:
    """Get a safe deep copy by identifier, optionally falling back to default."""
    key = str(name)
    if key in PRESET_LIBRARY:
        return copy.deepcopy(PRESET_LIBRARY[key])
    return copy.deepcopy(default) if default is not None else None


def has_preset(name: str) -> bool:
    return str(name) in PRESET_LIBRARY


def require_preset(name: str) -> dict[str, Any]:
    preset = get_preset(name)
    if preset is None:
        raise KeyError(f"unknown MMRFX preset: {name}")
    return preset


def iter_presets() -> Iterable[tuple[str, dict[str, Any]]]:
    for name in list_presets():
        yield name, get_preset(name) or {}


get_mmrfx_preset = get_preset
get_vfx_preset = get_preset
list_mmrfx_presets = list_presets
find_presets = query_presets


def serialize_mmrfx_binary(preset: Any) -> bytes:
    """Compatibility wrapper for the engine's bounded binary envelope."""
    from .vfx_engine import serialize_mmrfx_binary as _serialize
    return _serialize(preset)


def parse_mmrfx_binary(payload: bytes | bytearray | memoryview) -> dict[str, Any]:
    """Compatibility wrapper for bounded MMRFX binary parsing."""
    from .vfx_engine import parse_mmrfx_binary as _parse
    return _parse(payload)


write_mmrfx_binary = serialize_mmrfx_binary
read_mmrfx_binary = parse_mmrfx_binary


__all__ = [
    "VFX_V060_VERSION",
    "PRESET_SCHEMA_VERSION",
    "HDR_EMISSIVE_MIN",
    "HDR_EMISSIVE_MAX",
    "MAX_PARAMETER",
    "DIABLO4_HERO_CLASSES",
    "DIABLO4_BOSS_CALAMITIES",
    "clamp_finite",
    "clamp_preset_parameters",
    "sanitize_preset",
    "normalize_preset",
    "clamp_preset",
    "PRESET_LIBRARY",
    "MMRFX_PRESETS",
    "BUILTIN_PRESETS",
    "BUILTIN_MMRFX_PRESETS",
    "PRESETS",
    "list_presets",
    "list_mmrfx_presets",
    "query_presets",
    "find_presets",
    "get_preset",
    "get_mmrfx_preset",
    "get_vfx_preset",
    "has_preset",
    "require_preset",
    "iter_presets",
    "serialize_mmrfx_binary",
    "parse_mmrfx_binary",
    "write_mmrfx_binary",
    "read_mmrfx_binary",
]
