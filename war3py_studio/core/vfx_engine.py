"""Runtime-safe VFX parsing, preview, and offline export for Studio v0.6.0.

The engine accepts both the older layer-only preset shape and the v0.6.0
linkage fields used by ``mmrfx_presets``.  Unknown authoring fields are kept so
older tools can round-trip documents without losing data.
"""

from __future__ import annotations

import copy
import json
import math
import struct
import zlib
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from .mmrfx_presets import (
    HDR_EMISSIVE_MAX,
    MAX_PARAMETER,
    VFX_V060_VERSION,
    clamp_finite,
    get_preset,
)


VFX_ENGINE_VERSION = VFX_V060_VERSION
ENGINE_VERSION = VFX_ENGINE_VERSION
MAX_LAYERS = 4096
MAX_PARTICLES = 1_000_000
MAX_LIGHTS = 256
MAX_DISTORTIONS = 256
MAX_KEYFRAMES = 256
LINEAR_HDR_SAFETY_MIN = 1.2
LINEAR_HDR_SAFETY_MAX = 2.6
X64_VFX_INTENSITY_MAX = LINEAR_HDR_SAFETY_MAX
THERMAL_PARTICLE_AREA_MAX = 0.35
MMRFX_BINARY_MAGIC = b"MMRFXV2\0"
MMRFX_BINARY_HEADER = struct.Struct("<8sII")
MMRFX_BINARY_MAX_PAYLOAD = 4 * 1024 * 1024
_KEYFRAME_CURVES = {"step", "constant", "linear", "smooth", "bezier", "cubic", "ease_in", "ease_out", "ease_in_out"}
_THERMAL_BLEND_MODES = {"additive", "alpha", "multiply", "premultiplied", "alpha_additive"}
_THERMAL_BRIGHTNESS_KEYS = {
    "brightness", "thermal_brightness", "thermal_core_brightness", "emissive_brightness", "luminance", "radiance",
    "hdr_intensity", "hdr_emissive_gain", "emissive_gain", "intensity",
    "emission", "emission_intensity",
}
_THERMAL_AREA_KEYS = {"particle_area_ratio", "particle_area_fraction", "area_ratio", "coverage_ratio", "screen_area_ratio", "particle_screen_area"}
_PARTICLE_COUNT_KEYS = ("particle_count", "particles", "max_particles", "burst")


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def _clamp_hdr_scalar(value: Any, *, default: float = 0.0, floor: bool = True) -> float:
    """Clamp an emissive scalar to the compute_vfx.hlsl linear-HDR window.

    Zero remains a valid disabled/fade value.  Any active positive value is
    kept inside the thermal-core interval so a malformed asset cannot create a
    white bar or an opaque plastic-looking column.
    """
    number = _number(value, default)
    if number <= 0.0:
        return 0.0
    low = LINEAR_HDR_SAFETY_MIN if floor else 0.0
    return max(low, min(LINEAR_HDR_SAFETY_MAX, number))


def _bounded_value(value: Any, low: float, high: float, default: float = 0.0) -> Any:
    bounded = clamp_finite(value, low, high, default)
    return int(bounded) if isinstance(value, int) and not isinstance(value, bool) else bounded


def _safe_value(value: Any, key: str = "") -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        lower = key.lower()
        if lower in {"duration", "delay", "start", "end", "radius", "range", "soft_range", "soft_depth_fade", "soft_depth_fade_range", "ground_bounce_height", "life", "size", "width", "width_tail", "rate", "segments", "subdiv", "inner_radius", "outer_radius"}:
            return _bounded_value(value, 0.0, MAX_PARAMETER)
        if lower in {"particle_count", "particles", "max_particles", "burst"}:
            return _bounded_value(value, 0.0, MAX_PARTICLES)
        if lower in {"spread_deg"}:
            return _bounded_value(value, 0.0, 360.0)
        if lower in {"hdr_intensity", "hdr_emissive_gain", "emissive_gain"}:
            return _clamp_hdr_scalar(value, default=LINEAR_HDR_SAFETY_MIN)
        if lower in {"edge_glow", "dissolve_edge_glow"}:
            return _bounded_value(value, 0.0, HDR_EMISSIVE_MAX, 0.0)
        if lower in {"dissolve_edge_width"}:
            return _bounded_value(value, 0.0, 0.35)
        if lower in {"distortion_strength", "screen_distortion_strength", "shockwave_strength", "strength"}:
            return _bounded_value(value, 0.0, 4.0)
        if lower in {"intensity", "point_light_intensity", "light_intensity"}:
            return _clamp_hdr_scalar(value, default=0.0)
        if lower in {"bounce_restitution"}:
            return _bounded_value(value, 0.0, 0.95)
        if lower in {"curl_freq"}:
            return _bounded_value(value, 0.0001, 10.0, 0.02)
        if lower in {"curl_strength", "curl_turbulence"}:
            return _bounded_value(value, 0.0, 4096.0)
        if lower in {"gravity", "drag", "vortex", "jitter", "jitter_hz", "uv_scroll"}:
            return _bounded_value(value, -MAX_PARAMETER, MAX_PARAMETER)
        number = _number(value, 0.0)
        return int(number) if isinstance(value, int) and not isinstance(value, bool) else number
    if isinstance(value, Mapping):
        return {str(item_key): _safe_value(item, str(item_key)) for item_key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe_value(item, key) for item in value]
    if isinstance(value, (set, frozenset)):
        items = [_safe_value(item, key) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return str(value)


def _sanitize_layer(layer: Mapping[str, Any]) -> dict[str, Any]:
    result = _safe_value(layer)
    if not isinstance(result, dict):
        return {"type": "emitter", "duration": 0.001}
    result.setdefault("type", "emitter")
    result["delay"] = clamp_finite(result.get("delay", 0.0), 0.0, MAX_PARAMETER)
    result["duration"] = clamp_finite(result.get("duration", 0.001), 0.001, MAX_PARAMETER, 0.001)
    result["hdr_intensity"] = _clamp_hdr_scalar(result.get("hdr_intensity", LINEAR_HDR_SAFETY_MIN), default=LINEAR_HDR_SAFETY_MIN)
    if result.get("type") == "emitter":
        soft_range = result.get("soft_depth_fade_range", result.get("soft_range", result.get("soft_depth_fade", 40.0)))
        if isinstance(soft_range, Mapping):
            soft_range = soft_range.get("range", soft_range.get("far", 40.0))
        soft_range = clamp_finite(soft_range, 0.0, MAX_PARAMETER, 40.0)
        result["soft_depth"] = bool(result.get("soft_depth", True))
        result["soft_range"] = soft_range
        result["soft_depth_fade_range"] = soft_range
        result["soft_depth_fade"] = soft_range
        result["dissolve_edge_width"] = clamp_finite(result.get("dissolve_edge_width", 0.0), 0.0, 0.35)
        edge_glow = clamp_finite(result.get("dissolve_edge_glow", result.get("edge_glow", 0.0)), 0.0, HDR_EMISSIVE_MAX)
        result["dissolve_edge_glow"] = edge_glow
        result["edge_glow"] = edge_glow
        result["curl_strength"] = clamp_finite(result.get("curl_strength", result.get("curl_turbulence", 0.0)), 0.0, 4096.0)
        result["curl_turbulence"] = result["curl_strength"]
        result["curl_freq"] = clamp_finite(result.get("curl_freq", 0.02), 0.0001, 10.0, 0.02)
        result["bounce_restitution"] = clamp_finite(result.get("bounce_restitution", 0.0), 0.0, 0.95)
        result["bounce_enable"] = bool(result.get("bounce_enable", result.get("ground_bounce", False)))
        result["ground_bounce"] = result["bounce_enable"]
        result["ground_bounce_height"] = clamp_finite(result.get("ground_bounce_height", 0.0), 0.0, MAX_PARAMETER)
    elif result.get("type") == "ring":
        result["distortion_strength"] = clamp_finite(result.get("distortion_strength", 0.0), 0.0, 4.0)
    return result


def _sanitize_collection(value: Any, limit: int) -> list[Any]:
    if not isinstance(value, (list, tuple)):
        return []
    result: list[Any] = []
    for item in list(value)[:limit]:
        result.append(_safe_value(item))
    return result


def _normalize_keyframe_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _normalize_keyframe_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_keyframe_value(item) for item in value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return _number(value, 0.0)
    return value


def normalize_keyframes(keyframes: Any, *, duration: Optional[float] = None) -> list[dict[str, Any]]:
    """Normalize v2 keyframes into a deterministic time/curve/value list.

    Keyframes are sorted, capped, and clamped to the document duration.  Both
    ``curve`` and the older ``interpolation`` spelling are accepted so editor
    exports can round-trip without special cases.
    """
    if isinstance(keyframes, Mapping):
        entries = [{"time": time, "value": value} for time, value in keyframes.items()]
    elif isinstance(keyframes, (list, tuple)):
        entries = list(keyframes)
    else:
        return []
    limit = _number(duration, MAX_PARAMETER) if duration is not None else MAX_PARAMETER
    limit = max(0.0, min(MAX_PARAMETER, limit))
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(entries[:MAX_KEYFRAMES]):
        if isinstance(item, Mapping):
            time = _number(item.get("time", item.get("t", item.get("at", index))), float(index))
            value = item.get("value", item.get("v", item.get("output", 0.0)))
            curve = str(item.get("curve", item.get("interpolation", "linear"))).lower()
            if curve not in _KEYFRAME_CURVES:
                curve = "linear"
            point = {str(key): _normalize_keyframe_value(child) for key, child in item.items()}
            point["time"] = max(0.0, min(limit, time))
            point["value"] = _normalize_keyframe_value(value)
            point["curve"] = curve
            point["interpolation"] = curve
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            point = {"time": max(0.0, min(limit, _number(item[0], float(index)))), "value": _normalize_keyframe_value(item[1]), "curve": "linear", "interpolation": "linear"}
        else:
            point = {"time": max(0.0, min(limit, float(index))), "value": _normalize_keyframe_value(item), "curve": "linear", "interpolation": "linear"}
        normalized.append(point)
    normalized.sort(key=lambda point: (float(point["time"]), str(point.get("curve", "linear"))))
    return normalized


def _interpolate_keyframe_value(left: Any, right: Any, alpha: float) -> Any:
    alpha = max(0.0, min(1.0, float(alpha)))
    if isinstance(left, (int, float)) and isinstance(right, (int, float)) and not isinstance(left, bool) and not isinstance(right, bool):
        return float(left) + (float(right) - float(left)) * alpha
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)) and len(left) == len(right):
        return [_interpolate_keyframe_value(a, b, alpha) for a, b in zip(left, right)]
    return right if alpha >= 1.0 else left


def evaluate_keyframes(keyframes: Any, time: float, *, default: Any = 0.0) -> Any:
    """Evaluate normalized or authored keyframes with deterministic curves."""
    points = normalize_keyframes(keyframes)
    if not points:
        return default
    point_time = _number(time, 0.0)
    if point_time <= float(points[0]["time"]):
        return copy.deepcopy(points[0].get("value", default))
    if point_time >= float(points[-1]["time"]):
        return copy.deepcopy(points[-1].get("value", default))
    for left, right in zip(points, points[1:]):
        start = float(left["time"])
        end = float(right["time"])
        if start <= point_time <= end:
            alpha = 1.0 if end <= start else (point_time - start) / (end - start)
            curve = str(left.get("curve", left.get("interpolation", "linear"))).lower()
            if curve in {"step", "constant"}:
                alpha = 0.0
            elif curve in {"smooth", "bezier", "cubic"}:
                alpha = alpha * alpha * (3.0 - 2.0 * alpha)
            elif curve == "ease_in":
                alpha = alpha * alpha
            elif curve == "ease_out":
                alpha = 1.0 - (1.0 - alpha) * (1.0 - alpha)
            elif curve == "ease_in_out":
                alpha = alpha * alpha * (3.0 - 2.0 * alpha) if alpha < 0.5 else 1.0 - ((1.0 - alpha) * (1.0 - alpha) * 2.0)
            return _interpolate_keyframe_value(left.get("value", default), right.get("value", default), alpha)
    return copy.deepcopy(points[-1].get("value", default))


def _normalize_bindings(value: Any, *, binding_type: str) -> list[dict[str, Any]]:
    if not isinstance(value, (list, tuple)):
        return []
    result: list[dict[str, Any]] = []
    for item in list(value)[:MAX_LIGHTS if binding_type == "point_light" else MAX_LAYERS]:
        if not isinstance(item, Mapping):
            continue
        binding = _safe_value(item)
        if not isinstance(binding, dict):
            continue
        binding.setdefault("type", binding_type)
        binding.setdefault("mode", "world_3d" if binding_type == "point_light" else "ground_decal")
        if binding_type == "point_light":
            position = binding.get("position", [0.0, 0.0, 0.0])
            binding["position"] = [clamp_finite(value, -MAX_PARAMETER, MAX_PARAMETER) for value in (list(position)[:3] if isinstance(position, (list, tuple)) else [0.0, 0.0, 0.0])]
            binding["position"] += [0.0] * (3 - len(binding["position"]))
        if "keyframes" in binding:
            binding["keyframes"] = normalize_keyframes(binding["keyframes"])
        result.append(binding)
    return result


def bind_dynamic_point_lights(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Attach normalized world-space 3D point-light bindings to a VFX document."""
    if not isinstance(spec, Mapping):
        raise TypeError("spec must be an object")
    result = copy.deepcopy(dict(spec))
    source_keys = ("light_bindings", "dynamic_point_lights", "dynamic_lights")
    if not any(key in result for key in source_keys):
        return result
    authored = result.get("light_bindings", result.get("dynamic_point_lights", result.get("dynamic_lights", [])))
    bindings = _normalize_bindings(authored, binding_type="point_light")
    result["light_bindings"] = bindings
    result["dynamic_point_lights"] = copy.deepcopy(bindings)
    return result


def bind_ground_decals(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Attach normalized terrain-anchored decal bindings to a VFX document."""
    if not isinstance(spec, Mapping):
        raise TypeError("spec must be an object")
    result = copy.deepcopy(dict(spec))
    source_keys = ("decal_bindings", "ground_decal_bindings", "rune_decals", "ground_runes")
    if not any(key in result for key in source_keys):
        return result
    authored = result.get("decal_bindings", result.get("ground_decal_bindings", result.get("rune_decals", result.get("ground_runes", []))))
    bindings = _normalize_bindings(authored, binding_type="ground_decal")
    result["decal_bindings"] = bindings
    result["ground_decal_bindings"] = copy.deepcopy(bindings)
    return result


def normalize_vfx_timeline(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize timeline/keyframe, light-binding, and decal-binding authoring data."""
    if not isinstance(spec, Mapping):
        raise TypeError("spec must be an object")
    result = copy.deepcopy(dict(spec))
    duration = max(0.0, min(MAX_PARAMETER, _number(result.get("duration", 1.0), 1.0)))
    for timeline_key in ("timeline", "phases"):
        if isinstance(result.get(timeline_key), (list, tuple)):
            entries: list[dict[str, Any]] = []
            for index, item in enumerate(result[timeline_key][:MAX_KEYFRAMES]):
                if not isinstance(item, Mapping):
                    continue
                entry = _safe_value(item)
                start = clamp_finite(entry.get("start", entry.get("time", index)), 0.0, duration)
                entry["start"] = start
                entry["time"] = start
                remaining = max(0.0, duration - start)
                entry["duration"] = clamp_finite(entry.get("duration", 0.0), 0.0, remaining)
                if "end" in entry:
                    entry["end"] = max(start, min(duration, _number(entry.get("end"), start)))
                    entry["duration"] = min(entry["duration"], max(0.0, entry["end"] - start))
                curve = str(entry.get("curve", entry.get("interpolation", "linear"))).lower()
                entry["curve"] = curve if curve in _KEYFRAME_CURVES else "linear"
                entry["interpolation"] = entry["curve"]
                entries.append(entry)
            result[timeline_key] = entries
    if isinstance(result.get("meta"), dict) and isinstance(result.get("phases"), list):
        result["meta"]["phases"] = copy.deepcopy(result["phases"])
    for layer in result.get("layers", []):
        if isinstance(layer, dict):
            layer["delay"] = clamp_finite(layer.get("delay", layer.get("emission_delay", 0.0)), 0.0, MAX_PARAMETER)
            layer["emission_delay"] = layer["delay"]
            if "keyframes" in layer:
                layer["keyframes"] = normalize_keyframes(layer["keyframes"], duration=duration)
            for key in ("position_keyframes", "size_keyframes", "color_keyframes", "intensity_keyframes"):
                if key in layer:
                    layer[key] = normalize_keyframes(layer[key], duration=duration)
    result = bind_dynamic_point_lights(result)
    result = bind_ground_decals(result)
    return result


def _iter_linear_hdr_fields(value: Any, path: str = ""):
    if isinstance(value, Mapping):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            key_name = str(key).lower()
            if key_name in {"hdr_intensity", "hdr_emissive_gain", "emissive_gain", "intensity", "emission", "emission_intensity"}:
                if isinstance(child, (int, float)) and not isinstance(child, bool):
                    yield child_path, float(child)
                elif isinstance(child, (list, tuple)):
                    for index, item in enumerate(child):
                        if isinstance(item, (int, float)) and not isinstance(item, bool):
                            yield f"{child_path}[{index}]", float(item)
            yield from _iter_linear_hdr_fields(child, child_path)
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            yield from _iter_linear_hdr_fields(child, f"{path}[{index}]")


def validate_linear_hdr_vfx(spec: Any) -> dict[str, Any]:
    """Return structured linear-HDR safety diagnostics for an MMRFX document."""
    warnings: list[dict[str, Any]] = []
    if not isinstance(spec, Mapping):
        return {"safe": False, "valid": False, "warnings": [{"code": "invalid_spec", "message": "spec must be an object"}], "issues": ["spec must be an object"]}
    for path, value in _iter_linear_hdr_fields(spec):
        if not math.isfinite(value):
            warnings.append({"code": "non_finite", "path": path, "value": repr(value), "message": "value must be finite"})
        elif value > LINEAR_HDR_SAFETY_MAX:
            warnings.append({"code": "hdr_intensity_exceeded", "path": path, "value": value, "limit": LINEAR_HDR_SAFETY_MAX, "message": "linear HDR intensity exceeds safety limit"})
        elif value < 0.0:
            warnings.append({"code": "negative_emission", "path": path, "value": value, "message": "emission cannot be negative"})
        elif 0.0 < value < LINEAR_HDR_SAFETY_MIN:
            warnings.append({"code": "hdr_intensity_below_floor", "path": path, "value": value, "limit": LINEAR_HDR_SAFETY_MIN, "message": "active linear HDR intensity is below the thermal-core floor"})
    def walk(value: Any, path: str = ""):
        if isinstance(value, Mapping):
            for key, child in value.items():
                child_path = f"{path}.{key}" if path else str(key)
                key_name = str(key).lower()
                if key_name in {"radius", "inner_radius", "outer_radius"} and isinstance(child, (int, float)) and not isinstance(child, bool) and (not math.isfinite(float(child)) or float(child) < 0.0):
                    warnings.append({"code": "invalid_radius", "path": child_path, "value": child, "message": "radius must be finite and non-negative"})
                if key_name in {"particle_count", "particles", "max_particles", "burst"} and isinstance(child, (int, float)) and not isinstance(child, bool) and (not math.isfinite(float(child)) or float(child) < 0.0 or float(child) > MAX_PARTICLES):
                    warnings.append({"code": "particle_count_exceeded", "path": child_path, "value": child, "limit": MAX_PARTICLES, "message": "particle count is outside safety bounds"})
                if key_name in {"color", "colors", "emission_color", "color_core", "color_glow"}:
                    candidates = child if isinstance(child, (list, tuple)) else [child]
                    if any(isinstance(item, str) and item.strip().upper() == "#FFFFFFFF" for item in candidates):
                        warnings.append({"code": "full_white_emission", "path": child_path, "message": "full-white emission may overexpose"})
                walk(child, child_path)
        elif isinstance(value, (list, tuple)):
            for index, child in enumerate(value):
                walk(child, f"{path}[{index}]")
    walk(spec)
    return {"safe": not warnings, "valid": not warnings, "warnings": warnings, "issues": [item["message"] for item in warnings], "limit": LINEAR_HDR_SAFETY_MAX}


def clamp_linear_hdr_safety(spec: Any) -> dict[str, Any]:
    """Deep-copy and safely clamp linear-HDR fields and unsafe geometry counts."""
    result = copy.deepcopy(spec)
    if not isinstance(result, Mapping):
        raise TypeError("spec must be an object")
    def walk(value: Any):
        if isinstance(value, dict):
            for key, child in list(value.items()):
                name = str(key).lower()
                if name in {"hdr_intensity", "hdr_emissive_gain", "emissive_gain", "intensity", "emission", "emission_intensity"} and isinstance(child, (int, float)) and not isinstance(child, bool):
                    value[key] = _clamp_hdr_scalar(child, default=0.0)
                elif name in {"radius", "inner_radius", "outer_radius"} and isinstance(child, (int, float)) and not isinstance(child, bool):
                    value[key] = max(0.0, _number(child, 0.0))
                elif name in {"particle_count", "particles", "max_particles", "burst"} and isinstance(child, (int, float)) and not isinstance(child, bool):
                    value[key] = max(0, min(MAX_PARTICLES, int(max(0.0, _number(child, 0.0)))))
                elif name in {"particle_count", "particles", "max_particles", "burst"} and isinstance(child, (list, tuple)):
                    value[key] = [max(0, min(MAX_PARTICLES, int(max(0.0, _number(item, 0.0))))) if isinstance(item, (int, float)) and not isinstance(item, bool) else 0 for item in child]
                elif name in {"hdr_intensity", "hdr_emissive_gain", "emissive_gain", "intensity", "emission", "emission_intensity"} and isinstance(child, (list, tuple)):
                    value[key] = [_clamp_hdr_scalar(item, default=0.0) if isinstance(item, (int, float)) and not isinstance(item, bool) else 0.0 for item in child]
                elif name in {"color", "colors", "emission_color", "color_core", "color_glow"}:
                    if isinstance(child, str) and child.strip().upper() == "#FFFFFFFF":
                        value[key] = "#E8D8C0FF"
                    elif isinstance(child, (list, tuple)):
                        value[key] = ["#E8D8C0FF" if isinstance(item, str) and item.strip().upper() == "#FFFFFFFF" else item for item in child]
                walk(value[key])
        elif isinstance(value, (list, tuple)):
            for child in value:
                walk(child)
    walk(result)
    return dict(result)


def validate_hdr_thermal_core(
    spec: Any,
    *,
    auto_clamp: bool = False,
    max_brightness: float = LINEAR_HDR_SAFETY_MAX,
    max_particle_area_ratio: float = THERMAL_PARTICLE_AREA_MAX,
) -> dict[str, Any]:
    """Validate the linear-HDR thermal core of an MMRFX document.

    The validator covers finite emissive brightness, legal blend modes, and
    particle screen-area coverage.  ``auto_clamp=True`` returns a detached
    ``clamped_spec`` that is safe to feed back into the editor or exporter.
    """
    if not isinstance(spec, Mapping):
        return {"safe": False, "valid": False, "warnings": [{"code": "invalid_spec", "message": "spec must be an object"}], "issues": ["spec must be an object"], "clamped": False}
    brightness_limit = max(LINEAR_HDR_SAFETY_MIN, min(LINEAR_HDR_SAFETY_MAX, _number(max_brightness, LINEAR_HDR_SAFETY_MAX)))
    area_limit = max(0.0, min(1.0, _number(max_particle_area_ratio, THERMAL_PARTICLE_AREA_MAX)))
    warnings: list[dict[str, Any]] = []

    def walk(value: Any, path: str = "", parent: Optional[Mapping[str, Any]] = None) -> None:
        if isinstance(value, Mapping):
            for key, child in value.items():
                child_path = f"{path}.{key}" if path else str(key)
                name = str(key).lower()
                if name in _THERMAL_BRIGHTNESS_KEYS:
                    candidates = child if isinstance(child, (list, tuple)) else (child,)
                    for candidate in candidates:
                        if isinstance(candidate, (int, float)) and not isinstance(candidate, bool):
                            number = _number(candidate, math.inf)
                            if not math.isfinite(number) or number < 0.0 or (0.0 < number < LINEAR_HDR_SAFETY_MIN) or number > brightness_limit:
                                warnings.append({"code": "thermal_brightness_exceeded", "path": child_path, "value": candidate, "limit": brightness_limit, "message": "thermal-core brightness must be finite and within the linear HDR limit"})
                if name in _THERMAL_AREA_KEYS:
                    candidates = child if isinstance(child, (list, tuple)) else (child,)
                    for candidate in candidates:
                        if isinstance(candidate, (int, float)) and not isinstance(candidate, bool):
                            number = _number(candidate, math.inf)
                            if not math.isfinite(number) or number < 0.0 or number > area_limit:
                                warnings.append({"code": "particle_area_ratio_exceeded", "path": child_path, "value": candidate, "limit": area_limit, "message": "particle screen-area coverage exceeds the thermal-core limit"})
                if name in {"blend", "blend_mode", "thermal_blend_mode"} and (not isinstance(child, str) or child.lower() not in _THERMAL_BLEND_MODES):
                    warnings.append({"code": "unsafe_blend_mode", "path": child_path, "value": child, "message": "thermal-core blend mode is unsupported"})
                if name in _PARTICLE_COUNT_KEYS:
                    candidates = child if isinstance(child, (list, tuple)) else (child,)
                    for candidate in candidates:
                        if isinstance(candidate, (int, float)) and not isinstance(candidate, bool) and (not math.isfinite(float(candidate)) or float(candidate) < 0.0 or float(candidate) > MAX_PARTICLES):
                            warnings.append({"code": "particle_count_exceeded", "path": child_path, "value": candidate, "limit": MAX_PARTICLES, "message": "particle count is outside safety bounds"})
                walk(child, child_path, value)
        elif isinstance(value, (list, tuple)):
            for index, child in enumerate(value):
                walk(child, f"{path}[{index}]", parent)

    walk(spec)
    # If a layer exposes enough geometry to derive coverage, validate that too.
    for index, layer in enumerate(spec.get("layers", [])) if isinstance(spec.get("layers"), (list, tuple)) else ():
        if not isinstance(layer, Mapping):
            continue
        if not any(str(key).lower() in {"blend", "blend_mode", "thermal_blend_mode"} for key in layer):
            warnings.append({"code": "missing_blend_mode", "path": f"layers[{index}]", "message": "thermal-core layer must declare a blend mode"})
        if any(str(key).lower() in _THERMAL_AREA_KEYS for key in layer):
            continue
        count = layer.get("particle_count", layer.get("burst"))
        size = layer.get("size")
        if isinstance(count, (int, float)) and not isinstance(count, bool) and isinstance(size, (list, tuple)) and len(size) >= 2:
            width = max(0.0, _number(size[0], 0.0))
            height = max(0.0, _number(size[1], width))
            count_value = _number(count, math.inf)
            if not math.isfinite(count_value) or count_value < 0.0 or count_value > MAX_PARTICLES:
                warnings.append({"code": "particle_count_exceeded", "path": f"layers[{index}].{('particle_count' if 'particle_count' in layer else 'burst')}", "value": count, "limit": MAX_PARTICLES, "message": "particle count is outside safety bounds"})
                continue
            derived = min(1.0, count_value * width * height / 1_000_000.0)
            if derived > area_limit:
                warnings.append({"code": "particle_area_ratio_exceeded", "path": f"layers[{index}]", "value": derived, "limit": area_limit, "message": "derived particle screen-area coverage exceeds the thermal-core limit"})
    result: dict[str, Any] = {
        "safe": not warnings,
        "valid": not warnings,
        "warnings": warnings,
        "issues": [item["message"] for item in warnings],
        "limit": brightness_limit,
        "particle_area_limit": area_limit,
        "clamped": False,
    }
    if auto_clamp:
        clamped = copy.deepcopy(dict(spec))

        def clamp_walk(value: Any) -> None:
            if isinstance(value, dict):
                for key, child in list(value.items()):
                    name = str(key).lower()
                    if name in _THERMAL_BRIGHTNESS_KEYS and isinstance(child, (int, float)) and not isinstance(child, bool):
                        number = _number(child, 0.0)
                        value[key] = 0.0 if number <= 0.0 else max(LINEAR_HDR_SAFETY_MIN, min(brightness_limit, number))
                    elif name in _THERMAL_BRIGHTNESS_KEYS and isinstance(child, (list, tuple)):
                        value[key] = [0.0 if _number(item, 0.0) <= 0.0 else max(LINEAR_HDR_SAFETY_MIN, min(brightness_limit, _number(item, 0.0))) if isinstance(item, (int, float)) and not isinstance(item, bool) else 0.0 for item in child]
                    elif name in _THERMAL_AREA_KEYS and isinstance(child, (int, float)) and not isinstance(child, bool):
                        value[key] = max(0.0, min(area_limit, _number(child, 0.0)))
                    elif name in _THERMAL_AREA_KEYS and isinstance(child, (list, tuple)):
                        value[key] = [max(0.0, min(area_limit, _number(item, 0.0))) if isinstance(item, (int, float)) and not isinstance(item, bool) else 0.0 for item in child]
                    elif name in {"blend", "blend_mode", "thermal_blend_mode"} and (not isinstance(child, str) or child.lower() not in _THERMAL_BLEND_MODES):
                        value[key] = "premultiplied"
                    clamp_walk(value[key])
            elif isinstance(value, (list, tuple)):
                for child in value:
                    clamp_walk(child)

        clamp_walk(clamped)
        layers = clamped.get("layers", [])
        if isinstance(layers, list):
            for layer in layers:
                if not isinstance(layer, dict):
                    continue
                blend_keys = {str(key).lower() for key in layer}
                if not blend_keys.intersection({"blend", "blend_mode", "thermal_blend_mode"}):
                    layer["blend"] = "premultiplied"
                count_key = next(
                    (key for key in _PARTICLE_COUNT_KEYS
                     if isinstance(layer.get(key), (int, float)) and not isinstance(layer.get(key), bool)),
                    None,
                )
                size = layer.get("size")
                if count_key is not None:
                    count_value = _number(layer[count_key], 0.0)
                    layer[count_key] = max(0, min(MAX_PARTICLES, int(max(0.0, count_value)))) if math.isfinite(count_value) else 0
                if count_key is not None and isinstance(size, (list, tuple)) and len(size) >= 2:
                    width = max(0.0, _number(size[0], 0.0))
                    height = max(0.0, _number(size[1], width))
                    area_per_particle = width * height / 1_000_000.0
                    count_value = float(layer[count_key])
                    if area_per_particle > 0.0 and count_value * area_per_particle > area_limit:
                        safe_count = int(area_limit / area_per_particle)
                        layer[count_key] = max(0, min(MAX_PARTICLES, safe_count))
        result["clamped_spec"] = clamped
        result["clamped"] = True
        result["clamped_validation"] = validate_hdr_thermal_core(clamped, max_brightness=brightness_limit, max_particle_area_ratio=area_limit)
    return result


def clamp_hdr_thermal_core(spec: Any) -> dict[str, Any]:
    """Return a detached document with thermal-core hazards clamped."""
    result = validate_hdr_thermal_core(spec, auto_clamp=True)
    if "clamped_spec" not in result:
        raise TypeError("spec must be an object")
    return result["clamped_spec"]


def normalize_vfx_preset(preset: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize a preset while preserving old fields and clamping unsafe data."""
    if not isinstance(preset, Mapping):
        raise TypeError("preset must be a mapping")
    result = _safe_value(preset)
    if not isinstance(result, dict):
        raise TypeError("preset must be a mapping")
    layers_value = result.get("layers", result.get("particle_layers", result.get("particles", [])))
    layers = [_sanitize_layer(item) for item in list(layers_value)[:MAX_LAYERS] if isinstance(item, Mapping)] if isinstance(layers_value, (list, tuple)) else []
    result["layers"] = layers
    result["duration"] = clamp_finite(result.get("duration", max((layer["duration"] for layer in layers), default=1.0)), 0.001, MAX_PARAMETER, 1.0)
    result.setdefault("version", result.get("vfx_version", VFX_V060_VERSION))
    result.setdefault("vfx_version", result.get("version", VFX_V060_VERSION))
    if "schema_version" not in result and result.get("vfx_version") == VFX_V060_VERSION:
        result["schema_version"] = 2

    for key in ("particles", "particle_systems", "sub_emitters"):
        if key in result:
            result[key] = _sanitize_collection(result[key], MAX_PARTICLES if key != "sub_emitters" else MAX_LAYERS)
    for key in ("lights", "point_lights", "dynamic_lights"):
        if key in result:
            result[key] = _sanitize_collection(result[key], MAX_LIGHTS)
    for key in ("distortions", "screen_distortions", "shockwaves"):
        if key in result:
            result[key] = _sanitize_collection(result[key], MAX_DISTORTIONS)

    if "hdr_emissive_gain" in result:
        result["hdr_emissive_gain"] = _clamp_hdr_scalar(result["hdr_emissive_gain"], default=LINEAR_HDR_SAFETY_MIN)
    for key in ("soft_depth_fade", "distortion_shockwave", "point_light_burst", "screen_distortion"):
        if key in result and isinstance(result[key], Mapping):
            result[key] = _safe_value(result[key], key)
    if isinstance(result.get("soft_depth_fade"), Mapping):
        fade = dict(result["soft_depth_fade"])
        fade["enabled"] = bool(fade.get("enabled", True))
        fade["range"] = clamp_finite(fade.get("range", fade.get("far", 40.0)), 0.0, MAX_PARAMETER, 40.0)
        fade["near"] = clamp_finite(fade.get("near", 0.0), 0.0, MAX_PARAMETER)
        fade["far"] = clamp_finite(fade.get("far", fade["range"]), 0.0, MAX_PARAMETER, fade["range"])
        fade["far"] = max(fade["near"], fade["far"])
        result["soft_depth_fade"] = fade
    for key in ("distortion_shockwave", "screen_distortion"):
        if isinstance(result.get(key), Mapping):
            effect = dict(result[key])
            effect["enabled"] = bool(effect.get("enabled", True))
            effect["strength"] = clamp_finite(effect.get("strength", 0.0), 0.0, 4.0)
            effect["radius"] = clamp_finite(effect.get("radius", 0.0), 0.0, MAX_PARAMETER)
            effect["duration"] = clamp_finite(effect.get("duration", result["duration"]), 0.001, MAX_PARAMETER, result["duration"])
            result[key] = effect
    if isinstance(result.get("point_light_burst"), Mapping):
        burst = dict(result["point_light_burst"])
        burst["enabled"] = bool(burst.get("enabled", True))
        burst["intensity"] = _clamp_hdr_scalar(burst.get("intensity", 0.0), default=0.0)
        burst["radius"] = clamp_finite(burst.get("radius", 0.0), 0.0, MAX_PARAMETER)
        burst["duration"] = clamp_finite(burst.get("duration", 0.5), 0.001, MAX_PARAMETER, 0.5)
        result["point_light_burst"] = burst
    if (
        "timeline" in result or "phases" in result or "light_bindings" in result
        or "dynamic_point_lights" in result or "decal_bindings" in result
        or "ground_decal_bindings" in result or any(
            isinstance(layer, Mapping)
            and any(key in layer for key in ("keyframes", "position_keyframes", "size_keyframes", "color_keyframes", "intensity_keyframes"))
            for layer in layers
        )
    ):
        result = normalize_vfx_timeline(result)
    return result


sanitize_vfx_preset = normalize_vfx_preset
clamp_vfx_params = normalize_vfx_preset
parse_vfx_document = normalize_vfx_preset


def parse_vfx_preset(value: Any) -> dict[str, Any]:
    """Parse a mapping, JSON payload, or registered preset identifier."""
    if isinstance(value, Mapping):
        return normalize_vfx_preset(value)
    if isinstance(value, (bytes, bytearray, str)):
        if isinstance(value, (bytes, bytearray)) and bytes(value).startswith(MMRFX_BINARY_MAGIC):
            return parse_mmrfx_binary(value)
        raw = value.decode("utf-8") if isinstance(value, (bytes, bytearray)) else value
        text = str(raw).strip()
        if text.startswith("{"):
            def reject_constant(value: str) -> Any:
                raise ValueError(f"non-finite JSON constant: {value}")
            try:
                decoded = json.loads(text, parse_constant=reject_constant)
            except (TypeError, ValueError) as exc:
                raise ValueError("invalid VFX JSON") from exc
            return normalize_vfx_preset(decoded)
        preset = get_preset(text)
        if preset is not None:
            return normalize_vfx_preset(preset)
    raise TypeError("preset must be a mapping, JSON object, or registered identifier")


def serialize_mmrfx_binary(preset: Any) -> bytes:
    """Serialize a v2 document with a bounded, checksummed binary envelope.

    The payload remains canonical UTF-8 JSON so older tools can recover it,
    while the fixed header makes truncation, oversized lengths, and corruption
    detectable before any allocation or JSON parsing occurs.
    """
    document = parse_vfx_preset(preset)
    validation = validate_vfx_preset(document)
    if not validation.ok:
        raise ValueError("invalid MMRFX preset: " + "; ".join(validation.errors))
    try:
        payload = json.dumps(document, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"unable to serialize MMRFX preset: {exc}") from exc
    if len(payload) > MMRFX_BINARY_MAX_PAYLOAD:
        raise ValueError("MMRFX binary payload exceeds 4 MiB")
    checksum = zlib.crc32(payload) & 0xFFFFFFFF
    return MMRFX_BINARY_HEADER.pack(MMRFX_BINARY_MAGIC, len(payload), checksum) + payload


def parse_mmrfx_binary(payload: bytes | bytearray | memoryview) -> dict[str, Any]:
    """Read the bounded MMRFX v2 envelope and return a normalized document."""
    if not isinstance(payload, (bytes, bytearray, memoryview)):
        raise TypeError("MMRFX binary payload must be bytes-like")
    raw = bytes(payload)
    header_size = MMRFX_BINARY_HEADER.size
    if len(raw) < header_size:
        raise ValueError("truncated MMRFX binary header")
    magic, payload_size, checksum = MMRFX_BINARY_HEADER.unpack_from(raw, 0)
    if magic != MMRFX_BINARY_MAGIC:
        raise ValueError("invalid MMRFX binary magic")
    if payload_size > MMRFX_BINARY_MAX_PAYLOAD:
        raise ValueError("MMRFX binary payload exceeds 4 MiB")
    expected_size = header_size + payload_size
    if len(raw) != expected_size:
        raise ValueError("MMRFX binary length does not match its header")
    body = raw[header_size:]
    if (zlib.crc32(body) & 0xFFFFFFFF) != checksum:
        raise ValueError("MMRFX binary checksum mismatch")
    def reject_constant(value: str) -> Any:
        raise ValueError(f"non-finite JSON constant: {value}")
    try:
        decoded = json.loads(body.decode("utf-8"), parse_constant=reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"invalid MMRFX binary JSON payload: {exc}") from exc
    if not isinstance(decoded, Mapping):
        raise ValueError("MMRFX binary payload must contain an object")
    document = normalize_vfx_preset(decoded)
    validation = validate_vfx_preset(document)
    if not validation.ok:
        raise ValueError("invalid MMRFX binary document: " + "; ".join(validation.errors))
    return document


write_mmrfx_binary = serialize_mmrfx_binary
read_mmrfx_binary = parse_mmrfx_binary
export_mmrfx_binary = serialize_mmrfx_binary
import_mmrfx_binary = parse_mmrfx_binary


_X64_VFX_KIND_BITS = {
    "particle": 1 << 0,
    "beam": 1 << 1,
    "decal": 1 << 2,
    "trail": 1 << 3,
    "explosion": 1 << 4,
    "impact": 1 << 5,
    "ambient": 1 << 6,
    "custom": 1 << 7,
}
_X64_ARCHETYPE_FLAGS = {
    "firebreath": 0,
    "fire_breath": 0,
    "meteor": 1,
    "chainlightning": 2,
    "chain_lightning": 2,
    "stormarc": 3,
    "storm_arc": 3,
    "frostnova": 4,
    "frost_nova": 4,
    "icetornado": 5,
    "ice_tornado": 5,
    "bloodslash": 6,
    "blood_slash": 6,
    "shadowvortex": 7,
    "shadow_vortex": 7,
    "brazierfire": 8,
    "brazier_fire": 8,
    "holysanctuary": 9,
    "holy_sanctuary": 9,
}


def _x64_finite(value: Any, default: float, *, label: str = "value") -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be a finite number") from exc
    if not math.isfinite(number):
        raise ValueError(f"{label} must be a finite number")
    return number


def _x64_clamp(value: Any, low: float, high: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        number = default
    if not math.isfinite(number):
        number = default
    return max(low, min(high, number))


def _x64_vec3(value: Any, *, label: str, default: tuple[float, float, float] | None = None) -> tuple[float, float, float]:
    if isinstance(value, Mapping):
        values = (value.get("x"), value.get("y"), value.get("z"))
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        if len(value) < 3:
            raise ValueError(f"{label} must contain three components")
        values = (value[0], value[1], value[2])
    else:
        raise TypeError(f"{label} must be a three-component sequence or object")
    try:
        result = tuple(_x64_finite(component, 0.0, label=f"{label}[{index}]") for index, component in enumerate(values))
    except ValueError:
        if default is None:
            raise
        return default
    if default is not None and result == (0.0, 0.0, 0.0):
        return default
    return result  # type: ignore[return-value]


def _x64_u32(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number & 0xFFFFFFFF


def _x64_fnv1a(value: str) -> int:
    """Match the x64 renderer's FNV-1a hash over an ASCII-folded asset name."""
    lowered = "".join(chr(ord(char) + 32) if "A" <= char <= "Z" else char for char in value)
    result = 2166136261
    for byte in lowered.encode("utf-8"):
        result ^= byte
        result = (result * 16777619) & 0xFFFFFFFF
    return result


def _x64_color_rgba(value: Any, default: int = 0xFFFFFFFF) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value & 0xFFFFFFFF
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("#"):
            text = text[1:]
        if len(text) in {3, 4}:
            text = "".join(character * 2 for character in text)
        if len(text) == 6:
            text += "FF"
        if len(text) == 8:
            try:
                red, green, blue, alpha = (int(text[index:index + 2], 16) for index in range(0, 8, 2))
            except ValueError:
                return default
            return red | (green << 8) | (blue << 16) | (alpha << 24)
        return default
    if isinstance(value, Mapping):
        value = (value.get("r", 1.0), value.get("g", 1.0), value.get("b", 1.0), value.get("a", 1.0))
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)) and len(value) >= 3:
        if isinstance(value[0], str):
            return _x64_color_rgba(value[0], default)
        channels_source = value[:4]
        normalized_float = all(isinstance(channel, float) and 0.0 <= channel <= 1.0 for channel in channels_source)
        channels: list[int] = []
        for index, channel in enumerate(channels_source):
            number = _x64_clamp(channel, 0.0, 255.0, 1.0)
            if normalized_float:
                number *= 255.0
            channels.append(int(round(number)))
        if len(channels) == 3:
            channels.append(255)
        return channels[0] | (channels[1] << 8) | (channels[2] << 16) | (channels[3] << 24)
    return default


def _x64_event_metadata(document: Mapping[str, Any]) -> Mapping[str, Any]:
    for key in ("x64_event", "vfx_event", "event"):
        value = document.get(key)
        if isinstance(value, Mapping):
            return value
    meta = document.get("meta")
    if isinstance(meta, Mapping):
        for key in ("x64_event", "vfx_event", "event"):
            value = meta.get(key)
            if isinstance(value, Mapping):
                return value
    return {}


def _x64_resolve_preset(value: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(value, Mapping):
        document = normalize_vfx_preset(value)
        name = str(document.get("name", document.get("preset_id", value.get("name", value.get("preset_id", "unnamed_vfx")))))
        return name, document
    if isinstance(value, str):
        text = value.strip()
        try:
            from .vfx_ultimate_pack import get_vfx_blueprint
            document = get_vfx_blueprint(text)
        except (ImportError, KeyError, TypeError):
            document = parse_vfx_preset(text)
        return str(document.get("name", document.get("preset_id", text))), document
    if isinstance(value, (bytes, bytearray)):
        document = parse_vfx_preset(value)
        return str(document.get("name", document.get("preset_id", "unnamed_vfx"))), document
    raise TypeError("preset_name must be a preset identifier or mapping")


def _x64_kind(document: Mapping[str, Any], metadata: Mapping[str, Any]) -> int:
    raw = metadata.get("kind", document.get("kind"))
    if isinstance(raw, str):
        try:
            return int(raw, 0) & 0xFFFFFFFF
        except ValueError:
            result = 0
            for token in raw.replace("|", ",").replace("+", ",").split(","):
                result |= _X64_VFX_KIND_BITS.get(token.strip().lower(), 0)
            if result:
                return result
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(float(raw)):
        return int(raw) & 0xFFFFFFFF
    result = 0
    for layer in document.get("layers", []):
        if not isinstance(layer, Mapping):
            continue
        kind = str(layer.get("type", "")).lower()
        result |= {"emitter": _X64_VFX_KIND_BITS["particle"], "ribbon": _X64_VFX_KIND_BITS["trail"], "beam": _X64_VFX_KIND_BITS["beam"], "ring": _X64_VFX_KIND_BITS["impact"]}.get(kind, 0)
    if document.get("distortions") or document.get("screen_distortions") or document.get("shockwaves"):
        result |= _X64_VFX_KIND_BITS["explosion"]
    if document.get("ground_runes") or document.get("rune_decals") or document.get("decal_bindings"):
        result |= _X64_VFX_KIND_BITS["decal"]
    return result or _X64_VFX_KIND_BITS["custom"]


def _x64_max_component(value: Any) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
        return max(0.0, float(value))
    if isinstance(value, Mapping):
        return max((_x64_max_component(item) for item in value.values()), default=0.0)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return max((_x64_max_component(item) for item in value), default=0.0)
    return 0.0


def _x64_radius(document: Mapping[str, Any], metadata: Mapping[str, Any]) -> float:
    explicit = metadata.get("radius", document.get("radius"))
    if explicit is not None:
        return _x64_clamp(_x64_max_component(explicit), 0.25, 512.0, 2.0)
    candidates: list[float] = []
    for collection_name in ("layers", "lights", "light_envelopes", "dynamic_lights"):
        collection = document.get(collection_name, [])
        if not isinstance(collection, (list, tuple)):
            continue
        for item in collection:
            if not isinstance(item, Mapping):
                continue
            for key in ("outer_radius", "radius", "size", "width"):
                if key in item:
                    candidates.append(_x64_max_component(item[key]))
    return _x64_clamp(max(candidates, default=2.0), 0.25, 512.0, 2.0)


def _x64_color(document: Mapping[str, Any], metadata: Mapping[str, Any]) -> int:
    for key in ("color_rgba", "color"):
        if key in metadata:
            return _x64_color_rgba(metadata[key])
    for key in ("color_rgba", "color", "colors", "emission_color"):
        if key in document:
            return _x64_color_rgba(document[key])
    for layer in document.get("layers", []):
        if not isinstance(layer, Mapping):
            continue
        for key in ("color_core", "color_head", "color", "colors", "color_glow"):
            if key in layer:
                return _x64_color_rgba(layer[key])
    return 0xFFFFFFFF


def export_to_x64_vfx_event(
    preset_name: Any,
    pos: Sequence[float] | Mapping[str, Any],
    direction: Sequence[float] | Mapping[str, Any] = (0.0, 0.0, 1.0),
) -> dict[str, Any]:
    """Export an MMRFX v2 preset to the packed MmrVfxEvent field contract."""
    name, document = _x64_resolve_preset(preset_name)
    metadata = _x64_event_metadata(document)
    position = _x64_vec3(pos, label="pos")
    facing = _x64_vec3(direction, label="direction", default=(0.0, 0.0, 1.0))
    explicit_intensity = metadata.get("intensity", document.get("intensity"))
    if explicit_intensity is None:
        values = [value for _path, value in _iter_linear_hdr_fields(document) if math.isfinite(value)]
        explicit_intensity = max(values, default=1.0)
    duration = metadata.get("duration_sec", document.get("duration", 1.0))
    archetype = metadata.get("archetype", document.get("archetype"))
    flags = metadata.get("flags", document.get("flags"))
    if flags is None and archetype is not None:
        flags = _X64_ARCHETYPE_FLAGS.get(str(archetype).lower().replace("-", "_"), 0)
    intensity_source = explicit_intensity
    if isinstance(explicit_intensity, (Mapping, list, tuple)):
        intensity_source = _x64_max_component(explicit_intensity)
    return {
        "event_id": _x64_u32(metadata.get("event_id", document.get("event_id", 0))),
        "kind": _x64_kind(document, metadata),
        "asset_hash": _x64_u32(metadata.get("asset_hash", document.get("asset_hash", _x64_fnv1a(name)))),
        "flags": _x64_u32(flags),
        "x": position[0],
        "y": position[1],
        "z": position[2],
        "dir_x": facing[0],
        "dir_y": facing[1],
        "dir_z": facing[2],
        "radius": _x64_radius(document, metadata),
        "intensity": _x64_clamp(intensity_source, 0.0, X64_VFX_INTENSITY_MAX, 1.0),
        "duration_sec": _x64_clamp(duration, 0.05, 30.0, 1.0),
        "color_rgba": _x64_color(document, metadata),
        "reserved0": _x64_u32(metadata.get("reserved0", document.get("reserved0", 0))),
        "reserved1": _x64_u32(metadata.get("reserved1", document.get("reserved1", 0))),
    }


export_mmr_vfx_event = export_to_x64_vfx_event


@dataclass
class VFXValidationResult:
    ok: bool
    errors: list[str]

    def __bool__(self) -> bool:
        return self.ok

    def __iter__(self):
        yield self.ok
        yield self.errors

    def __getitem__(self, index: int):
        return (self.ok, self.errors)[index]


def validate_vfx_preset(preset: Any) -> VFXValidationResult:
    errors: list[str] = []
    try:
        doc = parse_vfx_preset(preset)
    except (TypeError, ValueError) as exc:
        return VFXValidationResult(False, [str(exc)])
    try:
        json.dumps(doc, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        errors.append(str(exc))
    for index, layer in enumerate(doc.get("layers", [])):
        if not isinstance(layer, Mapping):
            errors.append(f"layers[{index}] must be an object")
        elif layer.get("type") not in {"emitter", "ribbon", "beam", "ring"}:
            errors.append(f"layers[{index}] has unsupported type")
    return VFXValidationResult(not errors, errors)


def export_offline_json(preset: Any, *, indent: Optional[int] = 2) -> bytes:
    """Serialize a normalized preset for deterministic offline consumption."""
    doc = parse_vfx_preset(preset)
    ok, errors = validate_vfx_preset(doc)
    if not ok:
        raise ValueError("invalid VFX preset: " + "; ".join(errors))
    if indent is not None and (not isinstance(indent, int) or isinstance(indent, bool) or indent < 0):
        raise ValueError("indent must be a non-negative integer or None")
    return (json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=indent, sort_keys=True) + "\n").encode("utf-8")


def export_offline(preset: Any, *, indent: Optional[int] = 2) -> bytes:
    return export_offline_json(preset, indent=indent)


export_vfx_offline = export_offline
serialize_vfx_preset = export_offline_json


def preview_vfx_preset(preset: Any, *, quality: str = "high") -> dict[str, Any]:
    """Build a renderer-neutral preview summary without touching the filesystem."""
    doc = parse_vfx_preset(preset)
    layers = doc.get("layers", [])
    lights = doc.get("lights", doc.get("point_lights", doc.get("dynamic_lights", [])))
    distortions = doc.get("distortions", doc.get("screen_distortions", doc.get("shockwaves", [])))
    hdr_values = [_number(layer.get("hdr_intensity"), 1.0) for layer in layers if isinstance(layer, Mapping)]
    if "hdr_emissive_gain" in doc:
        hdr_values.append(_number(doc["hdr_emissive_gain"], 1.0))
    particle_sources = doc.get("particles", doc.get("particle_systems"))
    if isinstance(particle_sources, list):
        particle_count = len(particle_sources)
    else:
        particle_count = sum(
            int(max(0.0, _number(layer.get("particle_count", layer.get("burst", 0.0)), 0.0)))
            for layer in layers
            if isinstance(layer, Mapping)
        )
    return {
        "engine_version": VFX_ENGINE_VERSION,
        "vfx_version": doc.get("vfx_version", doc.get("version", VFX_V060_VERSION)),
        "quality": str(quality).lower(),
        "name": str(doc.get("name", doc.get("preset_id", "unnamed"))),
        "duration": doc["duration"],
        "layer_count": len(layers),
        "particle_count": particle_count,
        "light_count": len(lights) if isinstance(lights, list) else 0,
        "distortion_count": len(distortions) if isinstance(distortions, list) else 0,
        "hdr_peak": max(hdr_values, default=1.0),
        "soft_depth_enabled": bool(doc.get("soft_depth_fade", {}).get("enabled", False)) if isinstance(doc.get("soft_depth_fade"), Mapping) else any(bool(layer.get("soft_depth")) for layer in layers if isinstance(layer, Mapping)),
        "preset": doc,
    }


preview_vfx = preview_vfx_preset


@dataclass
class VFXEngine:
    """Small stateful facade used by Studio preview and export callers."""

    quality: str = "high"
    current_preset: Optional[dict[str, Any]] = None

    def parse(self, value: Any) -> dict[str, Any]:
        return parse_vfx_preset(value)

    def normalize(self, value: Any) -> dict[str, Any]:
        return parse_vfx_preset(value)

    def load_preset(self, value: Any) -> dict[str, Any]:
        self.current_preset = self.parse(value)
        return copy.deepcopy(self.current_preset)

    def preview(self, value: Any = None, *, quality: Optional[str] = None) -> dict[str, Any]:
        source = self.current_preset if value is None else value
        if source is None:
            raise ValueError("no preset is loaded")
        return preview_vfx_preset(source, quality=quality or self.quality)

    def render_preview(self, value: Any = None, *, quality: Optional[str] = None) -> dict[str, Any]:
        return self.preview(value, quality=quality)

    def export_offline(self, value: Any = None, *, indent: Optional[int] = 2) -> bytes:
        source = self.current_preset if value is None else value
        if source is None:
            raise ValueError("no preset is loaded")
        return export_offline_json(source, indent=indent)

    def export(self, value: Any = None, *, indent: Optional[int] = 2) -> bytes:
        return self.export_offline(value, indent=indent)

    def export_binary(self, value: Any = None) -> bytes:
        source = self.current_preset if value is None else value
        if source is None:
            raise ValueError("no preset is loaded")
        return serialize_mmrfx_binary(source)

    def validate(self, value: Any = None) -> VFXValidationResult:
        source = self.current_preset if value is None else value
        if source is None:
            return VFXValidationResult(False, ["no preset is loaded"])
        return validate_vfx_preset(source)


__all__ = [
    "VFX_V060_VERSION",
    "VFX_ENGINE_VERSION",
    "ENGINE_VERSION",
    "MAX_LAYERS",
    "MAX_PARTICLES",
    "MAX_LIGHTS",
    "MAX_DISTORTIONS",
    "MAX_KEYFRAMES",
    "LINEAR_HDR_SAFETY_MIN",
    "LINEAR_HDR_SAFETY_MAX",
    "X64_VFX_INTENSITY_MAX",
    "THERMAL_PARTICLE_AREA_MAX",
    "MMRFX_BINARY_MAGIC",
    "MMRFX_BINARY_HEADER",
    "MMRFX_BINARY_MAX_PAYLOAD",
    "normalize_keyframes",
    "evaluate_keyframes",
    "normalize_vfx_timeline",
    "bind_dynamic_point_lights",
    "bind_ground_decals",
    "validate_linear_hdr_vfx",
    "clamp_linear_hdr_safety",
    "validate_hdr_thermal_core",
    "clamp_hdr_thermal_core",
    "normalize_vfx_preset",
    "sanitize_vfx_preset",
    "clamp_vfx_params",
    "parse_vfx_document",
    "parse_vfx_preset",
    "serialize_mmrfx_binary",
    "parse_mmrfx_binary",
    "write_mmrfx_binary",
    "read_mmrfx_binary",
    "export_mmrfx_binary",
    "import_mmrfx_binary",
    "export_to_x64_vfx_event",
    "export_mmr_vfx_event",
    "validate_vfx_preset",
    "VFXValidationResult",
    "export_offline_json",
    "export_offline",
    "export_vfx_offline",
    "serialize_vfx_preset",
    "preview_vfx_preset",
    "preview_vfx",
    "VFXEngine",
]
