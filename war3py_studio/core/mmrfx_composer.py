"""Parametric composer and validator for MMRFX v2 JSON assets.

The canonical render data remains the same ``layers`` array emitted by
``efk_baker``.  The composer also preserves optional authoring collections for
distortions, sub-emitters, lights, and metadata so tools can round-trip those
tracks without introducing absolute paths or non-JSON values.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Union


MMRFX_SCHEMA_VERSION = 2
MMRFX_MAX_ASSET_BYTES = 4 * 1024 * 1024

_BLEND_MODES = {"additive", "alpha", "multiply", "premultiplied", "alpha_additive"}
_RENDER_MODES = {"billboard", "stretched", "mesh_quad", "mesh"}
_TRACK_TYPES = ("emitter", "ribbon", "beam", "ring")
_NON_NEGATIVE_PARTS = ("duration", "delay", "radius", "size", "width", "life")
_TEXTURE_KEYS = {"path", "file", "uri", "texture", "texture_path", "dissolve_texture"}
VFX_V2_VERSION = "0.6.0"
VFX_V2_HDR_MAX = 4.5


def _finite_number(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


def _clamp_number(value: Any, low: float, high: float, default: float = 0.0) -> float:
    return max(low, min(high, _finite_number(value, default)))


def _sanitize_json_value(value: Any) -> Any:
    """Return JSON-safe data with non-finite numbers replaced deterministically."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        number = _finite_number(value, 0.0)
        return int(number) if isinstance(value, int) and not isinstance(value, bool) else number
    if isinstance(value, Mapping):
        return {str(key): _sanitize_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(item) for item in value]
    return str(value)


def _sanitize_vfx_v2_layer(layer: Mapping[str, Any]) -> dict[str, Any]:
    """Sanitize one v0.6.0 layer while preserving its authored fields."""
    result = _sanitize_json_value(layer)
    kind = result.get("type") if isinstance(result, dict) else None
    if not isinstance(result, dict):
        return {"type": "emitter"}
    result["delay"] = _clamp_number(result.get("delay", 0.0), 0.0, 1_000_000.0)
    result["duration"] = _clamp_number(result.get("duration", 0.001), 0.001, 1_000_000.0, 0.001)
    result["hdr_intensity"] = _clamp_number(result.get("hdr_intensity", 1.0), 0.1, VFX_V2_HDR_MAX, 1.0)
    if kind == "emitter":
        result["soft_range"] = _clamp_number(result.get("soft_range", result.get("soft_depth_fade_range", 40.0)), 0.0, 1_000_000.0, 40.0)
        result["soft_depth_fade_range"] = result["soft_range"]
        result["soft_depth_fade"] = result["soft_range"]
        result["soft_depth"] = bool(result.get("soft_depth", True))
        result["dissolve_edge_width"] = _clamp_number(result.get("dissolve_edge_width", 0.0), 0.0, 0.35)
        result["dissolve_edge_glow"] = _clamp_number(result.get("dissolve_edge_glow", result.get("edge_glow", 0.0)), 0.0, VFX_V2_HDR_MAX)
        result["edge_glow"] = result["dissolve_edge_glow"]
        result["curl_strength"] = _clamp_number(result.get("curl_strength", result.get("curl_turbulence", 0.0)), 0.0, 4096.0)
        result["curl_turbulence"] = result["curl_strength"]
        result["curl_freq"] = _clamp_number(result.get("curl_freq", 0.02), 0.0001, 10.0, 0.02)
        result["bounce_restitution"] = _clamp_number(result.get("bounce_restitution", 0.0), 0.0, 0.95)
        result["bounce_enable"] = bool(result.get("bounce_enable", result.get("ground_bounce", False)))
        result["ground_bounce"] = result["bounce_enable"]
        result["ground_bounce_height"] = _clamp_number(result.get("ground_bounce_height", 0.0), 0.0, 1_000_000.0)
    return result


def _sanitize_vfx_v2_doc(doc: Mapping[str, Any]) -> dict[str, Any]:
    result = _sanitize_json_value(doc)
    result["vfx_version"] = VFX_V2_VERSION
    result["layers"] = [_sanitize_vfx_v2_layer(layer) for layer in result.get("layers", []) if isinstance(layer, Mapping)]
    result["duration"] = _clamp_number(result.get("duration", 1.0), 0.001, 1_000_000.0, 1.0)
    return result


@dataclass
class ValidationResult:
    ok: bool
    errors: List[str]
    warnings: List[str]
    estimated_bytes: int
    track_counts: Dict[str, int]


def _copy_track(item: Mapping[str, Any], kind: str, duration: float) -> dict[str, Any]:
    result = dict(item)
    result["type"] = kind
    result.setdefault("blend", "additive")
    result.setdefault("delay", 0.0)
    result.setdefault("duration", max(0.0, float(duration)))
    if kind == "emitter":
        result.setdefault("render_mode", "billboard")
        result.setdefault("burst", 1)
        result.setdefault("rate", 0.0)
        result.setdefault("spread_deg", 180.0)
        result.setdefault("speed", [0.0, 0.0])
        result.setdefault("life", [0.3, 0.8])
        result.setdefault("size", [8.0, 8.0])
        result.setdefault("gravity", 0.0)
        result.setdefault("drag", 0.0)
        result.setdefault("hdr_intensity", 1.0)
        result.setdefault("offset", [0.0, 0.0, 0.0])
        result.setdefault("dir", [0.0, 0.0, 1.0])
        result.setdefault("colors", ["#FFFFFFFF", "#FFFFFF00"])
    elif kind == "ribbon":
        result.setdefault("mode", "projectile")
        result.setdefault("life", 0.4)
        result.setdefault("width", 8.0)
        result.setdefault("width_tail", 4.0)
        result.setdefault("uv_scroll", 0.0)
        result.setdefault("hdr_intensity", 1.0)
        result.setdefault("subdiv", 3)
        result.setdefault("offset", [0.0, 0.0, 0.0])
        result.setdefault("color_head", "#FFFFFFFF")
        result.setdefault("color_tail", "#FFFFFF00")
    elif kind == "beam":
        result.setdefault("mode", "lightning")
        result.setdefault("width", 8.0)
        result.setdefault("jitter", 0.0)
        result.setdefault("jitter_hz", 0.0)
        result.setdefault("uv_scroll", 0.0)
        result.setdefault("hdr_intensity", 1.0)
        result.setdefault("segments", 8)
        result.setdefault("branches", 0)
        result.setdefault("offset", [0.0, 0.0, 0.0])
        result.setdefault("end_offset", [100.0, 0.0, 0.0])
        result.setdefault("color_core", "#FFFFFFFF")
        result.setdefault("color_glow", "#68C4FFAA")
    elif kind == "ring":
        result.setdefault("inner_radius", [0.0, 0.0])
        result.setdefault("outer_radius", [8.0, 32.0])
        result.setdefault("segments", 32)
        result.setdefault("uv_scroll", [0.0, 0.0])
        result.setdefault("hdr_intensity", 1.0)
        result.setdefault("distortion_strength", 0.0)
        result.setdefault("dissolve_edge_width", 0.0)
        result.setdefault("polar_uv", False)
        result.setdefault("offset", [0.0, 0.0, 0.0])
        result.setdefault("colors", ["#FFFFFFFF", "#FFFFFF00"])
    return result


def build_mmrfx_v2_doc(
    name: str,
    *,
    duration: float = 2.0,
    emitters: Sequence[dict] = (),
    ribbons: Sequence[dict] = (),
    beams: Sequence[dict] = (),
    rings: Sequence[dict] = (),
    distortions: Sequence[dict] = (),
    sub_emitters: Sequence[dict] = (),
    lights: Sequence[dict] = (),
    meta: Optional[dict] = None,
) -> Dict[str, Any]:
    """Build a canonical MMRFX v2 document from typed track collections."""
    layers: list[dict[str, Any]] = []
    for kind, tracks in (("emitter", emitters), ("ribbon", ribbons), ("beam", beams), ("ring", rings)):
        for item in tracks:
            if not isinstance(item, Mapping):
                raise TypeError(f"{kind} tracks must be mappings")
            layers.append(_copy_track(item, kind, duration))

    doc: dict[str, Any] = {
        "schema_version": MMRFX_SCHEMA_VERSION,
        "name": str(name),
        "duration": duration,
        "loop": False,
        "textures": [],
        "layers": layers,
    }
    if distortions:
        doc["distortions"] = [dict(item) for item in distortions]
    if sub_emitters:
        doc["sub_emitters"] = [dict(item) for item in sub_emitters]
    if lights:
        doc["lights"] = [dict(item) for item in lights]
    if meta is not None:
        doc["meta"] = dict(meta)

    # Keep texture references in the canonical top-level collection.  Explicit
    # metadata is not interpreted as a filesystem path.
    textures: list[dict[str, str]] = []
    seen: set[str] = set()
    for value in layers + list(doc.get("distortions", [])):
        if not isinstance(value, Mapping):
            continue
        for key in _TEXTURE_KEYS:
            candidate = value.get(key)
            if isinstance(candidate, str):
                if candidate not in seen:
                    seen.add(candidate)
                    textures.append({"path": candidate})
    doc["textures"] = textures
    return doc


def _walk_numbers(value: Any, path: str, errors: list[str]) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        try:
            finite = math.isfinite(float(value))
        except (OverflowError, ValueError):
            finite = False
        if not finite:
            errors.append(f"{path} must be finite")
    if isinstance(value, Mapping):
        for key, item in value.items():
            _walk_numbers(item, f"{path}.{key}", errors)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _walk_numbers(item, f"{path}[{index}]", errors)


def _walk_constraints(value: Any, path: str, errors: list[str]) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_text = str(key)
            lower = key_text.lower()
            item_path = f"{path}.{key_text}"
            if lower in _NON_NEGATIVE_PARTS:
                for number in _numeric_values(item):
                    if number < 0:
                        errors.append(f"{item_path} must be non-negative")
                        break
            if "bezier" in lower or "control_point" in lower or "controlpoints" in lower:
                if isinstance(item, (list, tuple)) and len(item) > 16:
                    errors.append(f"{item_path} exceeds 16 Bezier control points")
            if lower in {"blend", "blend_mode"} and isinstance(item, str) and item.lower() not in _BLEND_MODES:
                errors.append(f"{item_path} has invalid blend mode")
            if lower in {"render", "render_mode"} and isinstance(item, str) and item.lower() not in _RENDER_MODES:
                errors.append(f"{item_path} has invalid render mode")
            _walk_constraints(item, item_path, errors)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _walk_constraints(item, f"{path}[{index}]", errors)


def _numeric_values(value: Any) -> list[float]:
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [float(value)]
    if isinstance(value, (list, tuple)):
        result: list[float] = []
        for item in value:
            result.extend(_numeric_values(item))
        return result
    return []


def _reference_names(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        for key in ("name", "id", "tag", "ref", "target"):
            candidate = value.get(key)
            if isinstance(candidate, str):
                return [candidate]
        return []
    if isinstance(value, (list, tuple)):
        result: list[str] = []
        for item in value:
            result.extend(_reference_names(item))
        return result
    return []


def _validate_sub_emitter_graph(doc: Mapping[str, Any], errors: list[str]) -> None:
    entries = doc.get("sub_emitters", [])
    if entries is None:
        return
    if not isinstance(entries, list):
        errors.append("sub_emitters must be an array")
        return
    graph: dict[str, list[str]] = {}

    def register(entry: Mapping[str, Any], location: str) -> None:
        name = entry.get("name", entry.get("id", entry.get("tag")))
        if not isinstance(name, str) or not name:
            errors.append(f"{location} needs a name")
            return
        refs: list[str] = []
        for key in ("sub_emitter", "sub_emitters", "children", "emitters", "ref", "target"):
            if key in entry:
                refs.extend(_reference_names(entry[key]))
                nested = entry[key]
                if isinstance(nested, Mapping):
                    register(nested, f"{location}.{key}")
                elif isinstance(nested, list):
                    for nested_index, nested_item in enumerate(nested):
                        if isinstance(nested_item, Mapping):
                            register(nested_item, f"{location}.{key}[{nested_index}]")
        if name in graph:
            errors.append(f"{location} duplicates sub_emitter name {name}")
        graph[name] = refs

    for index, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            errors.append(f"sub_emitters[{index}] must be an object")
            continue
        register(entry, f"sub_emitters[{index}]")
    visiting: set[str] = set()
    memo: dict[str, int] = {}

    def visit(node: str) -> int:
        if node in visiting:
            errors.append("sub_emitters contains a cycle")
            return 0
        if node in memo:
            return memo[node]
        visiting.add(node)
        deepest = 0
        for child in graph.get(node, []):
            if child in graph:
                deepest = max(deepest, 1 + visit(child))
        visiting.remove(node)
        memo[node] = deepest
        if deepest > 2:
            errors.append("sub_emitters depth exceeds 2")
        return deepest

    for node in graph:
        visit(node)


def _validate_texture_paths(doc: Mapping[str, Any], errors: list[str]) -> None:
    textures = doc.get("textures", [])
    if not isinstance(textures, list):
        errors.append("textures must be an array")
        return
    for index, item in enumerate(textures):
        path = item.get("path") if isinstance(item, Mapping) else item
        if not isinstance(path, str) or not path or "\x00" in path:
            errors.append(f"textures[{index}] must have a relative path")
            continue
        normalized = path.replace("\\", "/")
        if normalized.startswith(("/", "//")) or re.match(r"^[A-Za-z]:", normalized) or ".." in normalized.split("/"):
            errors.append(f"textures[{index}] must not contain an absolute or traversing path")

    def walk(value: Any, path: str) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                key_text = str(key).lower()
                item_path = f"{path}.{key}"
                if key_text in _TEXTURE_KEYS and isinstance(item, str) and item:
                    normalized = item.replace("\\", "/")
                    if normalized.startswith(("/", "//")) or re.match(r"^[A-Za-z]:", normalized) or ".." in normalized.split("/"):
                        errors.append(f"{item_path} must not contain an absolute or traversing path")
                walk(item, item_path)
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]")

    walk(doc, "$")


def estimate_mmrfx_memory_bytes(doc: Mapping[str, Any]) -> int:
    """Return the compact UTF-8 JSON size used for the hard asset limit."""
    try:
        raw = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, OverflowError):
        return 0
    return len(raw)


def validate_mmrfx_v2_doc(doc: Mapping[str, Any]) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []
    counts = {"emitter": 0, "ribbon": 0, "beam": 0, "ring": 0, "distortion": 0, "sub_emitter": 0, "light": 0}
    if not isinstance(doc, Mapping):
        return ValidationResult(False, ["document must be an object"], warnings, 0, counts)

    _walk_numbers(doc, "$", errors)
    _walk_constraints(doc, "$", errors)
    try:
        json.dumps(doc, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, OverflowError):
        errors.append("document contains a non-JSON value")
    if doc.get("schema_version") != MMRFX_SCHEMA_VERSION:
        errors.append("schema_version must be 2")
    if not isinstance(doc.get("name"), str) or not doc.get("name"):
        errors.append("name must be a non-empty string")
    duration = doc.get("duration")
    try:
        duration_valid = isinstance(duration, (int, float)) and not isinstance(duration, bool) and math.isfinite(float(duration)) and float(duration) >= 0
    except (OverflowError, ValueError):
        duration_valid = False
    if not duration_valid:
        errors.append("duration must be a non-negative number")
    layers = doc.get("layers")
    if not isinstance(layers, list) or not layers:
        errors.append("layers must be a non-empty array")
        layers = []
    for index, layer in enumerate(layers):
        if not isinstance(layer, Mapping):
            errors.append(f"layers[{index}] must be an object")
            continue
        kind = layer.get("type")
        if kind not in _TRACK_TYPES:
            errors.append(f"layers[{index}] has unsupported type")
        elif kind in counts:
            counts[kind] += 1
    for key, count_key in (("distortions", "distortion"), ("sub_emitters", "sub_emitter"), ("lights", "light")):
        value = doc.get(key, [])
        if value is not None and not isinstance(value, list):
            errors.append(f"{key} must be an array")
        elif isinstance(value, list):
            counts[count_key] = len(value)
    _validate_texture_paths(doc, errors)
    _validate_sub_emitter_graph(doc, errors)
    estimated = estimate_mmrfx_memory_bytes(doc)
    if estimated > MMRFX_MAX_ASSET_BYTES:
        errors.append("serialized asset exceeds 4 MiB")
    return ValidationResult(not errors, errors, warnings, estimated, counts)


def serialize_mmrfx_v2(doc: Mapping[str, Any], *, indent: int = 2) -> bytes:
    """Serialize a valid document, raising ``ValueError`` for invalid input."""
    result = validate_mmrfx_v2_doc(doc)
    if not result.ok:
        raise ValueError("invalid MMRFX v2 document: " + "; ".join(result.errors))
    if not isinstance(indent, int) or isinstance(indent, bool) or indent < 0:
        raise ValueError("indent must be a non-negative integer")
    try:
        raw = json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=indent, sort_keys=True).encode("utf-8") + b"\n"
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"unable to serialize MMRFX v2 document: {exc}") from exc
    if len(raw) > MMRFX_MAX_ASSET_BYTES:
        compact = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True).encode("utf-8") + b"\n"
        if len(compact) > MMRFX_MAX_ASSET_BYTES:
            raise ValueError("serialized asset exceeds 4 MiB")
        raw = compact
    return raw


def _recipe(name: str, *, duration: float, textures: Sequence[str], emitters: Sequence[dict] = (), ribbons: Sequence[dict] = (), beams: Sequence[dict] = (), rings: Sequence[dict] = (), distortions: Sequence[dict] = (), sub_emitters: Sequence[dict] = (), lights: Sequence[dict] = (), meta: Optional[dict] = None) -> dict[str, Any]:
    doc = build_mmrfx_v2_doc(name, duration=duration, emitters=emitters, ribbons=ribbons, beams=beams, rings=rings, distortions=distortions, sub_emitters=sub_emitters, lights=lights, meta=meta)
    doc["textures"] = [{"path": path} for path in textures]
    return doc


def _sanctuary_nova_v2() -> dict[str, Any]:
    return _recipe("sanctuary_nova_v2", duration=2.6, textures=("vfx/sanctuary_rune.png", "vfx/holy_spark.png"), rings=({"delay": 0.0, "duration": 1.0, "inner_radius": [12.0, 170.0], "outer_radius": [28.0, 210.0], "segments": 64, "uv_scroll": [0.8, -1.2], "hdr_intensity": 4.2, "polar_uv": True, "colors": ["#FFF5C8FF", "#6B35C000"]},), emitters=({"delay": 0.05, "duration": 1.8, "render_mode": "billboard", "burst": 52, "rate": 18.0, "speed": [18.0, 86.0], "life": [0.7, 1.7], "size": [12.0, 34.0], "gravity": 8.0, "vortex": 18.0, "hdr_intensity": 3.8, "colors": ["#FFF8D8FF", "#B78BFFFF", "#26104B00"]},), lights=({"name": "sanctuary_flash", "radius": 180.0, "intensity": 4.5, "color": "#FFE9A8FF"},), meta={"school": "holy", "hero_ultimate": True})


def _abyss_meteor_storm_v2() -> dict[str, Any]:
    return _recipe("abyss_meteor_storm_v2", duration=3.2, textures=("vfx/abyss_meteor.png", "vfx/ember_noise.png"), emitters=({"delay": 0.0, "duration": 0.7, "render_mode": "stretched", "burst": 28, "speed": [300.0, 600.0], "life": [0.45, 0.9], "size": [46.0, 11.0], "gravity": -360.0, "drag": 0.4, "hdr_intensity": 6.0, "offset": [0.0, 0.0, 420.0], "dir": [0.0, 0.0, -1.0], "colors": ["#FFF3C8FF", "#C82E16DD", "#16020800"]}, {"delay": 0.7, "duration": 2.2, "blend": "alpha", "burst": 34, "rate": 14.0, "speed": [6.0, 24.0], "life": [1.0, 2.4], "size": [72.0, 180.0], "hdr_intensity": 0.65, "soft_range": 80.0, "colors": ["#47232FC0", "#09060D00"]}), rings=({"delay": 0.72, "duration": 0.8, "inner_radius": [8.0, 100.0], "outer_radius": [22.0, 160.0], "segments": 48, "distortion_strength": 0.7, "hdr_intensity": 4.4, "polar_uv": True, "colors": ["#FFB347FF", "#2B071000"]},), lights=({"name": "abyss_impact", "radius": 220.0, "intensity": 5.5, "color": "#FF6A32FF"},), meta={"school": "abyss", "hero_ultimate": True})


def _celestial_judgment_beam_v2() -> dict[str, Any]:
    return _recipe("celestial_judgment_beam_v2", duration=2.4, textures=("vfx/celestial_beam.png", "vfx/star_glint.png"), beams=({"delay": 0.15, "duration": 1.5, "mode": "energy", "width": 18.0, "jitter": 3.0, "jitter_hz": 4.0, "segments": 12, "hdr_intensity": 7.0, "offset": [0.0, 0.0, 240.0], "end_offset": [0.0, 0.0, -120.0], "color_core": "#FFFFFFFF", "color_glow": "#B4C8FFFF", "bezier_control_points": [[0, 240, 0], [0, 80, 0], [0, -40, 0]]},), emitters=({"delay": 0.0, "duration": 0.5, "burst": 1, "speed": [0.0, 0.0], "life": [0.45, 0.45], "size": [2.0, 2.0], "hdr_intensity": 6.2, "colors": ["#FFFFFFFF", "#B4C8FF00"]},), meta={"school": "celestial", "hero_ultimate": True})


def _blood_moon_cleave_v2() -> dict[str, Any]:
    return _recipe("blood_moon_cleave_v2", duration=1.35, textures=("vfx/blood_moon_arc.png", "vfx/red_spark.png"), ribbons=({"delay": 0.0, "duration": 0.58, "mode": "blade_arc", "life": 0.45, "width": 58.0, "width_tail": 4.0, "uv_scroll": 6.0, "hdr_intensity": 7.4, "subdiv": 4, "offset": [0.0, 0.0, 48.0], "color_head": "#FFF0D0FF", "color_tail": "#C21F3900"},), emitters=({"delay": 0.04, "duration": 0.6, "render_mode": "stretched", "burst": 38, "speed": [120.0, 340.0], "life": [0.2, 0.55], "size": [18.0, 4.0], "gravity": -90.0, "hdr_intensity": 5.1, "colors": ["#FFE4C7FF", "#D52A46A0", "#25030B00"]},), rings=({"delay": 0.1, "duration": 0.45, "inner_radius": [8.0, 38.0], "outer_radius": [16.0, 64.0], "segments": 40, "hdr_intensity": 3.8, "colors": ["#FFB0A8FF", "#37061000"]},), meta={"school": "blood", "hero_ultimate": True})


def _void_vortex_portal_v2() -> dict[str, Any]:
    return _recipe("void_vortex_portal_v2", duration=3.0, textures=("vfx/void_portal.png", "vfx/void_noise.png"), rings=({"delay": 0.0, "duration": 2.8, "inner_radius": [18.0, 70.0], "outer_radius": [92.0, 168.0], "segments": 64, "uv_scroll": [-1.4, 1.8], "hdr_intensity": 3.6, "distortion_strength": 1.0, "polar_uv": True, "colors": ["#B48CFFFF", "#10062200"]},), emitters=({"delay": 0.0, "duration": 2.7, "burst": 60, "rate": 22.0, "speed": [8.0, 44.0], "life": [0.8, 2.2], "size": [10.0, 34.0], "vortex": -42.0, "drag": 0.6, "hdr_intensity": 2.8, "colors": ["#D5B8FFFF", "#5D2A9C80", "#07030E00"]},), distortions=({"name": "void_ripple", "strength": 0.42, "duration": 2.6, "radius": 150.0},), sub_emitters=({"name": "void_sparks", "children": []},), meta={"school": "void", "hero_ultimate": True})


def _phoenix_rebirth_aura_v2() -> dict[str, Any]:
    return _recipe("phoenix_rebirth_aura_v2", duration=3.4, textures=("vfx/phoenix_flame.png", "vfx/ember_glow.png"), emitters=({"delay": 0.0, "duration": 2.7, "burst": 74, "rate": 26.0, "speed": [20.0, 100.0], "life": [0.65, 1.8], "size": [14.0, 44.0], "gravity": -26.0, "drag": 0.35, "vortex": 24.0, "hdr_intensity": 5.3, "offset": [0.0, 0.0, 20.0], "colors": ["#FFF5B8FF", "#FF7C24E0", "#C52A1780", "#21040A00"]}, {"delay": 1.0, "duration": 2.1, "blend": "alpha", "burst": 32, "rate": 10.0, "speed": [4.0, 20.0], "life": [1.0, 2.2], "size": [80.0, 180.0], "hdr_intensity": 0.6, "soft_range": 88.0, "colors": ["#FFB24B55", "#4A151500"]}), rings=({"delay": 0.0, "duration": 1.2, "inner_radius": [10.0, 190.0], "outer_radius": [26.0, 236.0], "segments": 56, "uv_scroll": [1.2, -0.8], "hdr_intensity": 4.8, "polar_uv": True, "colors": ["#FFD56FFF", "#6B170000"]},), lights=({"name": "phoenix_core", "radius": 240.0, "intensity": 6.0, "color": "#FF9A3DFF"},), meta={"school": "fire", "hero_ultimate": True})


def build_ultimate_4stage_template(
    name: str = "ultimate_4stage_v2",
    *,
    duration: float = 4.0,
    stages: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build a deterministic four-stage v0.6.0 ultimate choreography asset."""
    total = _clamp_number(duration, 0.001, 1_000_000.0, 4.0)
    default_stages = (
        {"name": "charge", "start": 0.0, "duration": total * 0.2, "intensity": 1.0},
        {"name": "cast", "start": total * 0.2, "duration": total * 0.25, "intensity": 2.5},
        {"name": "impact", "start": total * 0.45, "duration": total * 0.2, "intensity": 4.5},
        {"name": "afterglow", "start": total * 0.65, "duration": total * 0.35, "intensity": 1.5},
    )
    authored = list(stages) if stages is not None else list(default_stages)
    sanitized_stages: list[dict[str, Any]] = []
    for index in range(4):
        stage = authored[index] if index < len(authored) and isinstance(authored[index], Mapping) else default_stages[index]
        value = _sanitize_json_value(stage)
        value["name"] = str(value.get("name", default_stages[index]["name"]))
        value["start"] = _clamp_number(value.get("start", default_stages[index]["start"]), 0.0, total, default_stages[index]["start"])
        value["duration"] = _clamp_number(value.get("duration", default_stages[index]["duration"]), 0.001, total, default_stages[index]["duration"])
        value["intensity"] = _clamp_number(value.get("intensity", 1.0), 0.0, VFX_V2_HDR_MAX, 1.0)
        sanitized_stages.append(value)
    doc = _recipe(
        str(name),
        duration=total,
        textures=("vfx/ultimate_core.png", "vfx/ultimate_dissolve.png", "vfx/ultimate_noise.png"),
        emitters=(
            {"delay": 0.0, "duration": total * 0.5, "burst": 48, "rate": 24.0, "hdr_intensity": 3.0, "soft_depth": True, "soft_depth_fade_range": 48.0, "curl_strength": 18.0, "curl_freq": 0.8, "ground_bounce": True, "bounce_restitution": 0.45, "texture": "vfx/ultimate_core.png", "dissolve_texture": "vfx/ultimate_dissolve.png", "dissolve_edge_width": 0.18, "dissolve_edge_glow": 4.5},
            {"delay": total * 0.45, "duration": total * 0.25, "burst": 64, "rate": 0.0, "hdr_intensity": 4.5, "soft_depth": True, "soft_depth_fade_range": 72.0, "curl_strength": 32.0, "curl_freq": 1.2, "ground_bounce": True, "bounce_restitution": 0.6, "texture": "vfx/ultimate_noise.png", "dissolve_texture": "vfx/ultimate_dissolve.png", "dissolve_edge_width": 0.24, "dissolve_edge_glow": 4.5},
        ),
        rings=({"delay": total * 0.45, "duration": total * 0.25, "segments": 48, "hdr_intensity": 4.5, "dissolve_texture": "vfx/ultimate_dissolve.png", "dissolve_edge_width": 0.2, "dissolve_edge_glow": 4.5},),
        meta={"vfx_version": VFX_V2_VERSION, "template": "ultimate_4stage"},
    )
    doc["vfx_version"] = VFX_V2_VERSION
    doc["stages"] = sanitized_stages
    doc["choreography"] = {"stages": sanitized_stages}
    return _sanitize_vfx_v2_doc(doc)


def build_boss_aura_template(
    name: str = "boss_aura_v2",
    *,
    duration: float = 6.0,
    radius: float = 220.0,
) -> Dict[str, Any]:
    """Build a looping-safe boss aura with soft depth, curl, dissolve, and bounce."""
    total = _clamp_number(duration, 0.001, 1_000_000.0, 6.0)
    aura_radius = _clamp_number(radius, 0.0, 1_000_000.0, 220.0)
    doc = _recipe(
        str(name),
        duration=total,
        textures=("vfx/boss_aura.png", "vfx/boss_dissolve.png"),
        emitters=({"duration": total, "burst": 96, "rate": 36.0, "size": [24.0, 96.0], "hdr_intensity": 4.5, "soft_depth": True, "soft_depth_fade_range": aura_radius * 0.45, "curl_strength": 42.0, "curl_freq": 0.55, "ground_bounce": True, "bounce_restitution": 0.35, "texture": "vfx/boss_aura.png", "dissolve_texture": "vfx/boss_dissolve.png", "dissolve_edge_width": 0.2, "dissolve_edge_glow": 4.5},),
        rings=({"duration": total, "inner_radius": [aura_radius * 0.55, aura_radius * 0.8], "outer_radius": [aura_radius * 0.7, aura_radius], "segments": 64, "hdr_intensity": 4.5, "dissolve_texture": "vfx/boss_dissolve.png", "dissolve_edge_width": 0.18, "dissolve_edge_glow": 4.5},),
        lights=({"name": "boss_aura_core", "radius": aura_radius, "intensity": 4.5, "color": "#B48CFFFF"},),
        meta={"vfx_version": VFX_V2_VERSION, "template": "boss_aura"},
    )
    doc["vfx_version"] = VFX_V2_VERSION
    return _sanitize_vfx_v2_doc(doc)


def build_frost_nova_template(
    name: str = "frost_nova_v2",
    *,
    duration: float = 2.4,
    radius: float = 180.0,
) -> Dict[str, Any]:
    """Build a frost nova preset using the v0.6.0 dissolve and ground response."""
    total = _clamp_number(duration, 0.001, 1_000_000.0, 2.4)
    nova_radius = _clamp_number(radius, 0.0, 1_000_000.0, 180.0)
    doc = _recipe(
        str(name),
        duration=total,
        textures=("vfx/frost_nova.png", "vfx/frost_dissolve.png"),
        emitters=({"duration": total * 0.8, "burst": 72, "rate": 18.0, "speed": [28.0, 120.0], "size": [10.0, 44.0], "hdr_intensity": 4.5, "soft_depth": True, "soft_depth_fade_range": 36.0, "curl_strength": 12.0, "curl_freq": 1.0, "ground_bounce": True, "bounce_restitution": 0.25, "texture": "vfx/frost_nova.png", "dissolve_texture": "vfx/frost_dissolve.png", "dissolve_edge_width": 0.16, "dissolve_edge_glow": 4.5, "dissolve_edge_color": "#BDE9FFFF"},),
        rings=({"duration": total * 0.7, "inner_radius": [0.0, nova_radius * 0.8], "outer_radius": [12.0, nova_radius], "segments": 64, "hdr_intensity": 4.5, "dissolve_texture": "vfx/frost_dissolve.png", "dissolve_edge_width": 0.22, "dissolve_edge_glow": 4.5, "colors": ["#D8F6FFFF", "#4B9DD000"]},),
        meta={"vfx_version": VFX_V2_VERSION, "template": "frost_nova"},
    )
    doc["vfx_version"] = VFX_V2_VERSION
    return _sanitize_vfx_v2_doc(doc)


BUILTIN_ULTIMATE_V2_RECIPES: Dict[str, Callable[[], Dict[str, Any]]] = {
    "sanctuary_nova_v2": _sanctuary_nova_v2,
    "abyss_meteor_storm_v2": _abyss_meteor_storm_v2,
    "celestial_judgment_beam_v2": _celestial_judgment_beam_v2,
    "blood_moon_cleave_v2": _blood_moon_cleave_v2,
    "void_vortex_portal_v2": _void_vortex_portal_v2,
    "phoenix_rebirth_aura_v2": _phoenix_rebirth_aura_v2,
}


def write_builtin_ultimate_assets(out_dir: Union[str, Path]) -> List[Path]:
    """Write all six built-in recipes and return their paths in recipe order."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for name, recipe in BUILTIN_ULTIMATE_V2_RECIPES.items():
        doc = recipe()
        result = validate_mmrfx_v2_doc(doc)
        if not result.ok or result.warnings:
            details = result.errors + result.warnings
            raise ValueError(f"built-in recipe {name} is invalid: {'; '.join(details)}")
        path = root / f"{name}.mmrfx"
        path.write_bytes(serialize_mmrfx_v2(doc))
        paths.append(path)
    return paths


__all__ = [
    "MMRFX_SCHEMA_VERSION",
    "MMRFX_MAX_ASSET_BYTES",
    "VFX_V2_VERSION",
    "VFX_V2_HDR_MAX",
    "ValidationResult",
    "build_mmrfx_v2_doc",
    "validate_mmrfx_v2_doc",
    "estimate_mmrfx_memory_bytes",
    "serialize_mmrfx_v2",
    "BUILTIN_ULTIMATE_V2_RECIPES",
    "write_builtin_ultimate_assets",
    "build_ultimate_4stage_template",
    "build_boss_aura_template",
    "build_frost_nova_template",
]
