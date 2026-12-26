"""Runtime-safe VFX parsing, preview, and offline export for Studio v0.6.0.

The engine accepts both the older layer-only preset shape and the v0.6.0
linkage fields used by ``mmrfx_presets``.  Unknown authoring fields are kept so
older tools can round-trip documents without losing data.
"""

from __future__ import annotations

import copy
import json
import math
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


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def _bounded_value(value: Any, low: float, high: float, default: float = 0.0) -> Any:
    bounded = clamp_finite(value, low, high, default)
    return int(bounded) if isinstance(value, int) and not isinstance(value, bool) else bounded


def _safe_value(value: Any, key: str = "") -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        lower = key.lower()
        if lower in {"duration", "delay", "start", "end", "radius", "range", "soft_range", "soft_depth_fade", "soft_depth_fade_range", "ground_bounce_height", "life", "size", "width", "width_tail", "rate", "burst", "segments", "subdiv", "inner_radius", "outer_radius"}:
            return _bounded_value(value, 0.0, MAX_PARAMETER)
        if lower in {"spread_deg"}:
            return _bounded_value(value, 0.0, 360.0)
        if lower in {"hdr_intensity", "hdr_emissive_gain", "emissive_gain", "edge_glow", "dissolve_edge_glow"}:
            return _bounded_value(value, 0.0, HDR_EMISSIVE_MAX, 1.0)
        if lower in {"dissolve_edge_width"}:
            return _bounded_value(value, 0.0, 0.35)
        if lower in {"distortion_strength", "screen_distortion_strength", "shockwave_strength", "strength"}:
            return _bounded_value(value, 0.0, 4.0)
        if lower in {"intensity", "point_light_intensity", "light_intensity"}:
            return _bounded_value(value, 0.0, 8.0)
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
    return str(value)


def _sanitize_layer(layer: Mapping[str, Any]) -> dict[str, Any]:
    result = _safe_value(layer)
    if not isinstance(result, dict):
        return {"type": "emitter", "duration": 0.001}
    result.setdefault("type", "emitter")
    result["delay"] = clamp_finite(result.get("delay", 0.0), 0.0, MAX_PARAMETER)
    result["duration"] = clamp_finite(result.get("duration", 0.001), 0.001, MAX_PARAMETER, 0.001)
    result["hdr_intensity"] = clamp_finite(result.get("hdr_intensity", 1.0), 0.1, HDR_EMISSIVE_MAX, 1.0)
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
        result["hdr_emissive_gain"] = clamp_finite(result["hdr_emissive_gain"], 0.0, HDR_EMISSIVE_MAX, 1.0)
    for key in ("soft_depth_fade", "distortion_shockwave", "point_light_burst", "screen_distortion"):
        if key in result and isinstance(result[key], Mapping):
            result[key] = _safe_value(result[key], key)
    if isinstance(result.get("soft_depth_fade"), Mapping):
        fade = dict(result["soft_depth_fade"])
        fade["enabled"] = bool(fade.get("enabled", True))
        fade["range"] = clamp_finite(fade.get("range", fade.get("far", 40.0)), 0.0, MAX_PARAMETER, 40.0)
        fade["near"] = clamp_finite(fade.get("near", 0.0), 0.0, MAX_PARAMETER)
        fade["far"] = clamp_finite(fade.get("far", fade["range"]), 0.0, MAX_PARAMETER, fade["range"])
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
        burst["intensity"] = clamp_finite(burst.get("intensity", 0.0), 0.0, 8.0)
        burst["radius"] = clamp_finite(burst.get("radius", 0.0), 0.0, MAX_PARAMETER)
        burst["duration"] = clamp_finite(burst.get("duration", 0.5), 0.001, MAX_PARAMETER, 0.5)
        result["point_light_burst"] = burst
    return result


sanitize_vfx_preset = normalize_vfx_preset
clamp_vfx_params = normalize_vfx_preset
parse_vfx_document = normalize_vfx_preset


def parse_vfx_preset(value: Any) -> dict[str, Any]:
    """Parse a mapping, JSON payload, or registered preset identifier."""
    if isinstance(value, Mapping):
        return normalize_vfx_preset(value)
    if isinstance(value, (bytes, bytearray, str)):
        raw = value.decode("utf-8") if isinstance(value, (bytes, bytearray)) else value
        text = str(raw).strip()
        if text.startswith("{"):
            try:
                decoded = json.loads(text)
            except (TypeError, ValueError) as exc:
                raise ValueError("invalid VFX JSON") from exc
            return normalize_vfx_preset(decoded)
        preset = get_preset(text)
        if preset is not None:
            return normalize_vfx_preset(preset)
    raise TypeError("preset must be a mapping, JSON object, or registered identifier")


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
    return {
        "engine_version": VFX_ENGINE_VERSION,
        "vfx_version": doc.get("vfx_version", doc.get("version", VFX_V060_VERSION)),
        "quality": str(quality).lower(),
        "name": str(doc.get("name", doc.get("preset_id", "unnamed"))),
        "duration": doc["duration"],
        "layer_count": len(layers),
        "particle_count": len(doc.get("particles", doc.get("particle_systems", []))) if isinstance(doc.get("particles", doc.get("particle_systems", [])), list) else 0,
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

    def validate(self, value: Any = None) -> VFXValidationResult:
        source = self.current_preset if value is None else value
        if source is None:
            return False, ["no preset is loaded"]
        return validate_vfx_preset(source)


__all__ = [
    "VFX_V060_VERSION",
    "VFX_ENGINE_VERSION",
    "ENGINE_VERSION",
    "MAX_LAYERS",
    "MAX_PARTICLES",
    "MAX_LIGHTS",
    "MAX_DISTORTIONS",
    "normalize_vfx_preset",
    "sanitize_vfx_preset",
    "clamp_vfx_params",
    "parse_vfx_document",
    "parse_vfx_preset",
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
