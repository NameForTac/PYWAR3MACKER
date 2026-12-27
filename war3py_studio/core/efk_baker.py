"""Offline Effekseer (.efk/.efkefc) to MMRFX v2 baker.

The module intentionally uses only the Python standard library.  Effekseer
versions in the wild have several binary layouts, so the reader is deliberately
conservative: it validates the container, extracts embedded JSON when present,
and preserves useful UTF-8 metadata without attempting to execute or decode
unknown binary records.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import math
import os
import re
import stat
import struct
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

MAX_ASSET_BYTES = 4 * 1024 * 1024
MAX_EMBED_TEXTURE_BYTES = 256 * 1024
MAX_EMBED_TEXTURE_COUNT = 32
MAX_EMBED_TEXTURE_TOTAL_BYTES = 2 * 1024 * 1024
MAX_JSON_DEPTH = 16
MAX_LAYER_COUNT = 12
MAX_ARRAY_ELEMENTS = 64
MAX_EFKE_CHUNKS = 64
SCHEMA_VERSION = 2
VFX_V2_VERSION = "0.6.0"
VFX_V2_HDR_MAX = 4.5

_MAX_EMBED_BASE64_CHARS = ((MAX_EMBED_TEXTURE_BYTES + 2) // 3) * 4


class EFKError(ValueError):
    """Raised when an Effekseer asset is malformed or unsafe."""


def _finite(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def _clamp(value: Any, low: float, high: float, default: float = 0.0) -> float:
    return max(low, min(high, _finite(value, default)))


def _sanitize_json_value(value: Any) -> Any:
    """Recursively replace non-finite values so baked JSON is deterministic."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        number = _finite(value, 0.0)
        return int(number) if isinstance(value, int) and not isinstance(value, bool) else number
    if isinstance(value, Mapping):
        return {str(key): _sanitize_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(item) for item in value]
    return str(value)


def _as_vec(value: Any, length: int = 3, default: float = 0.0) -> list[float]:
    if not isinstance(value, (list, tuple)):
        return [default] * length
    return [_finite(value[i], default) if i < len(value) else default for i in range(length)]


def _safe_texture_path(path: str) -> str:
    """Validate and normalize an asset-relative texture reference."""
    if not isinstance(path, str):
        raise EFKError("texture path must be a string")
    raw = path.replace("\\", "/").strip()
    if not raw or "\x00" in raw or any(ord(char) < 0x20 for char in raw) or raw.startswith("/") or raw.startswith("//"):
        raise EFKError("absolute or empty texture path")
    if re.match(r"^[A-Za-z]:", raw) or ":" in raw:
        raise EFKError("drive-qualified or device texture path")
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if not parts:
        raise EFKError("empty texture path")
    if ".." in raw:
        raise EFKError("texture path traversal")
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update({f"COM{i}" for i in range(1, 10)})
    reserved.update({f"LPT{i}" for i in range(1, 10)})
    if any(part.split(".", 1)[0].rstrip(" .").upper() in reserved for part in parts):
        raise EFKError("reserved device texture path")
    return "/".join(parts)


def _reject_unsafe_filesystem_path(path: str | os.PathLike[str]) -> Path:
    """Reject UNC/device paths before touching the filesystem."""
    try:
        raw = os.fsdecode(os.fspath(path))
    except (TypeError, ValueError) as exc:
        raise EFKError("invalid asset path") from exc
    if not raw or raw.startswith(("\\\\", "//")):
        raise EFKError("UNC or empty asset path")
    if re.match(r"^(?:\\\\[.?]\\|//[.?]/)", raw):
        raise EFKError("device asset path")
    return Path(raw)


def _read_regular_file(path: str | os.PathLike[str], *, allowed_root: str | os.PathLike[str] | None = None) -> bytes:
    source = _reject_unsafe_filesystem_path(path)
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update({f"COM{i}" for i in range(1, 10)})
    reserved.update({f"LPT{i}" for i in range(1, 10)})
    if source.name.split(".", 1)[0].rstrip(" .").upper() in reserved:
        raise EFKError("device asset path")
    if source.is_symlink():
        raise EFKError("symbolic-link asset path is not allowed")
    try:
        source_resolved = source.resolve(strict=True)
    except OSError as exc:
        raise EFKError(f"unable to resolve asset: {exc}") from exc
    if allowed_root is not None:
        root = _reject_unsafe_filesystem_path(allowed_root)
        try:
            root_resolved = root.resolve(strict=True)
            source_resolved.relative_to(root_resolved)
        except (OSError, ValueError) as exc:
            raise EFKError("asset path is outside allowed_root") from exc
    try:
        with source_resolved.open("rb") as handle:
            metadata = os.fstat(handle.fileno())
            if not stat.S_ISREG(metadata.st_mode):
                raise EFKError("asset path is not a regular file")
            blob = handle.read(MAX_ASSET_BYTES + 1)
    except EFKError:
        raise
    except OSError as exc:
        raise EFKError(f"unable to read asset: {exc}") from exc
    if len(blob) > MAX_ASSET_BYTES:
        raise EFKError("asset exceeds 4 MiB hard limit")
    return blob


def _decode_embedded_texture(encoded: Any) -> bytes:
    if not isinstance(encoded, str):
        raise EFKError("embedded texture data must be a string")
    payload = encoded
    if payload.startswith("data:"):
        marker = payload.find(",")
        if marker < 0 or marker > 64 or not payload[:marker].lower().endswith(";base64"):
            raise EFKError("invalid embedded texture data URI")
        payload = payload[marker + 1:]
    if len(payload) > _MAX_EMBED_BASE64_CHARS:
        raise EFKError("embedded texture Base64 exceeds preflight limit")
    try:
        decoded = base64.b64decode(payload, validate=True)
    except (ValueError, TypeError, binascii.Error) as exc:
        raise EFKError("invalid embedded texture Base64") from exc
    if not decoded or len(decoded) > MAX_EMBED_TEXTURE_BYTES:
        raise EFKError("embedded texture exceeds small-texture limit")
    return decoded


def _validate_json_limits(value: Any, depth: int = 0, parent_key: str = "") -> None:
    if depth > MAX_JSON_DEPTH:
        raise EFKError("JSON nesting exceeds 16 levels")
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_text = str(key).lower()
            if key_text in {"layers", "nodes"} and isinstance(item, list) and len(item) > MAX_LAYER_COUNT:
                raise EFKError("layer count exceeds 12")
            if key_text in {"points", "f_curves", "fcurve", "curves"} and isinstance(item, list) and len(item) > MAX_ARRAY_ELEMENTS:
                raise EFKError("curve or point array exceeds 64 elements")
            _validate_json_limits(item, depth + 1, key_text)
    elif isinstance(value, list):
        if len(value) > MAX_ARRAY_ELEMENTS and parent_key not in {"layers", "nodes"}:
            raise EFKError("JSON array exceeds 64 elements")
        if parent_key in {"points", "f_curves", "fcurve", "curves"} and len(value) > MAX_ARRAY_ELEMENTS:
            raise EFKError("curve or point array exceeds 64 elements")
        for item in value:
            _validate_json_limits(item, depth + 1, parent_key)


def _load_json_bytes(raw: bytes) -> Any:
    if len(raw) > MAX_ASSET_BYTES:
        raise EFKError("JSON exceeds 4 MiB hard limit")
    try:
        value = json.loads(raw.decode("utf-8"), parse_constant=lambda _token: 0.0)
        _validate_json_limits(value)
        return value
    except EFKError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise EFKError("invalid JSON recipe") from exc


def _validate_embedded_texture_fields(recipe: Mapping[str, Any]) -> None:
    embedded = recipe.get("embedded_textures")
    if embedded is None:
        return
    entries: list[tuple[Any, Any]] = []
    if isinstance(embedded, Mapping):
        entries = list(embedded.items())
    elif isinstance(embedded, list):
        for item in embedded:
            if not isinstance(item, Mapping):
                raise EFKError("embedded_textures entries must be objects")
            tag = item.get("tag", item.get("name"))
            data = item.get("data", item.get("base64"))
            entries.append((tag, data))
    else:
        raise EFKError("embedded_textures must be an object or array")
    if len(entries) > MAX_EMBED_TEXTURE_COUNT:
        raise EFKError("embedded texture count exceeds 32")
    total = 0
    for tag, encoded in entries:
        _safe_texture_path(tag)
        total += len(_decode_embedded_texture(encoded))
        if total > MAX_EMBED_TEXTURE_TOTAL_BYTES:
            raise EFKError("embedded texture total exceeds 2 MiB")


def _validate_texture_list_field(recipe: Mapping[str, Any]) -> None:
    textures = recipe.get("textures")
    if textures is None:
        return
    if not isinstance(textures, list):
        raise EFKError("textures must be an array")
    if len(textures) > MAX_EMBED_TEXTURE_COUNT:
        raise EFKError("texture count exceeds 32")
    total = 0
    for item in textures:
        if isinstance(item, Mapping):
            path = item.get("path", item.get("file", item.get("uri", item.get("tag", item.get("name")))))
            _safe_texture_path(path)
            if "data_base64" in item:
                total += len(_decode_embedded_texture(item["data_base64"]))
        elif isinstance(item, str):
            _safe_texture_path(item)
        else:
            raise EFKError("texture entries must be strings or objects")
        if total > MAX_EMBED_TEXTURE_TOTAL_BYTES:
            raise EFKError("embedded texture total exceeds 2 MiB")


def _walk_texture_refs(value: Any, found: set[str]) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_text = str(key).lower()
            texture_key = key_text in {
                "file", "path", "uri", "texture", "texture_path", "dissolve_texture",
                "image", "image_path", "resource", "resource_path",
            }
            if isinstance(item, str) and texture_key:
                if not item and key_text in {"texture", "dissolve_texture"}:
                    continue
                found.add(_safe_texture_path(item))
            else:
                _walk_texture_refs(item, found)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _walk_texture_refs(item, found)
    if len(found) > MAX_EMBED_TEXTURE_COUNT:
        raise EFKError("texture count exceeds 32")


def extract_texture_references(recipe: Any) -> list[str]:
    """Return sorted, validated texture paths from a JSON recipe."""
    found: set[str] = set()
    _walk_texture_refs(recipe, found)
    return sorted(found)


def sample_fcurve(keys: Any, samples: int = 8) -> list[float]:
    """Sample a linear F-Curve represented by ``[[time, value], ...]``.

    A scalar list is accepted as a convenience and is returned after finite
    number sanitization.  Sampling is deterministic and includes both ends.
    """
    if not isinstance(keys, (list, tuple)) or not keys:
        return []
    if len(keys) > MAX_ARRAY_ELEMENTS:
        raise EFKError("curve array exceeds 64 elements")
    if all(isinstance(item, (int, float)) for item in keys):
        return [_finite(item) for item in keys]
    points: list[tuple[float, float]] = []
    for item in keys:
        if isinstance(item, Mapping):
            t, v = item.get("time", item.get("t", 0.0)), item.get("value", item.get("v", 0.0))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            t, v = item[0], item[1]
        else:
            continue
        points.append((_finite(t), _finite(v)))
    if not points:
        return []
    points.sort(key=lambda pair: pair[0])
    if isinstance(samples, bool) or not isinstance(samples, (int, float)):
        raise EFKError("curve sample count must be numeric")
    try:
        sample_float = float(samples)
        sample_count = int(samples)
    except (TypeError, ValueError, OverflowError) as exc:
        raise EFKError("curve sample count must be finite") from exc
    if not math.isfinite(sample_float):
        raise EFKError("curve sample count must be finite")
    count = max(2, min(MAX_ARRAY_ELEMENTS, sample_count))
    start, end = points[0][0], points[-1][0]
    if end <= start:
        return [points[0][1]] * count
    result: list[float] = []
    cursor = 0
    for index in range(count):
        fraction = index / (count - 1)
        span = end - start
        t = start + span * fraction if math.isfinite(span) else start * (1.0 - fraction) + end * fraction
        while cursor + 1 < len(points) and points[cursor + 1][0] < t:
            cursor += 1
        left = points[cursor]
        right = points[min(cursor + 1, len(points) - 1)]
        if right[0] <= left[0]:
            result.append(left[1])
        else:
            time_span = right[0] - left[0]
            alpha = (t - left[0]) / time_span if math.isfinite(time_span) else fraction
            value_span = right[1] - left[1]
            if math.isfinite(value_span):
                result.append(left[1] + value_span * alpha)
            else:
                result.append(left[1] if alpha < 0.5 else right[1])
    return result


def _find_json(blob: bytes) -> Any | None:
    """Find the first complete UTF-8 JSON object/array in a binary blob."""
    starts = sorted(pos for pos in (blob.find(b"{"), blob.find(b"[")) if pos >= 0)
    decoder = json.JSONDecoder(parse_constant=lambda _token: 0.0)
    for start in starts:
        try:
            text = blob[start:].decode("utf-8", "ignore")
            value, _ = decoder.raw_decode(text)
            _validate_json_limits(value)
            return value
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError, EFKError):
            continue
    return None


def _parse_chunks(blob: bytes) -> tuple[bytes, list[tuple[str, bytes]]]:
    if len(blob) < 8 or blob[:4] != b"EFKE":
        raise EFKError("missing EFKE magic")
    chunks: list[tuple[str, bytes]] = []
    offset = 8
    while offset < len(blob):
        if len(blob) - offset < 8:
            raise EFKError("truncated EFKE chunk header")
        tag = blob[offset:offset + 4].decode("ascii", "replace")
        size = struct.unpack_from("<I", blob, offset + 4)[0]
        offset += 8
        if size > len(blob) - offset:
            raise EFKError("EFKE chunk exceeds container")
        if len(chunks) >= MAX_EFKE_CHUNKS:
            raise EFKError("EFKE chunk count exceeds 64")
        chunks.append((tag, blob[offset:offset + size]))
        offset += size
    bin_chunks = [payload for tag, payload in chunks if tag == "BIN_"]
    if not bin_chunks:
        raise EFKError("EFKE container missing BIN_ chunk")
    if any(not payload for payload in bin_chunks):
        raise EFKError("EFKE container contains an empty BIN_ chunk")
    bin_payload = b"".join(bin_chunks)
    return bin_payload, chunks


def _parse_efk(blob: bytes) -> dict[str, Any]:
    if len(blob) <= 8 or blob[:4] != b"SKFE":
        raise EFKError("missing SKFE magic")
    recipe = _find_json(blob)
    if recipe is None:
        # Keep the binary asset usable as a minimal emitter when no metadata is
        # present.  Unknown binary records are intentionally not guessed.
        recipe = {"name": "efk_asset", "duration": 1.0, "layers": [{"type": "emitter", "burst": 1}]}
    if isinstance(recipe, list):
        recipe = {"name": "efk_asset", "layers": recipe}
    if not isinstance(recipe, dict):
        raise EFKError("SKFE JSON recipe must be an object")
    return recipe


def _parse_efkefc(blob: bytes) -> dict[str, Any]:
    bin_payload, chunks = _parse_chunks(blob)
    recipe = _find_json(bin_payload)
    if recipe is None:
        recipe = {"name": "efkefc_asset", "duration": 1.0, "layers": [{"type": "emitter", "burst": 1}]}
    if isinstance(recipe, list):
        recipe = {"name": "efkefc_asset", "layers": recipe}
    if not isinstance(recipe, dict):
        raise EFKError("EFKE JSON recipe must be an object")
    recipe.setdefault("chunks", [tag for tag, _ in chunks])
    return recipe


def _layer_type(layer: Mapping[str, Any]) -> str:
    value = str(layer.get("type", layer.get("node_type", layer.get("class", "emitter")))).lower()
    if value in ("sprite", "particle", "emitter", "billboard"):
        return "emitter"
    if value in ("ribbon", "track", "trail"):
        return "ribbon"
    if value in ("ring", "3d_ring", "circle"):
        return "ring"
    if value in ("beam", "lightning"):
        return "beam"
    return "emitter"


def _convert_layer(source: Mapping[str, Any], *, hdr_max: float = 12.0) -> dict[str, Any]:
    kind = _layer_type(source)
    common = {
        "type": kind,
        "blend": str(source.get("blend", source.get("blend_mode", "additive"))).lower(),
        "delay": max(0.0, _finite(source.get("delay", 0.0))),
        "duration": max(0.001, _finite(source.get("duration", source.get("life", 1.0)), 1.0)),
    }
    if kind == "ribbon":
        result = {
            **common,
            "mode": str(source.get("mode", "projectile")),
            "life": max(0.001, _finite(source.get("life", 0.4), 0.4)),
            "width": max(0.0, _finite(source.get("width", 8.0), 8.0)),
            "width_tail": max(0.0, _finite(source.get("width_tail", source.get("width", 4.0)), 4.0)),
            "uv_scroll": _finite(source.get("uv_scroll", source.get("uv_scroll_speed", 0.0))),
            "hdr_intensity": _clamp(source.get("hdr_intensity", 1.0), 0.1, hdr_max, 1.0),
            "subdiv": int(_clamp(source.get("subdiv", source.get("subdiv_steps", 3)), 1, 4, 3)),
            "offset": _as_vec(source.get("offset")),
            "color_head": source.get("color_head", "#FFFFFFFF"),
            "color_tail": source.get("color_tail", "#FFFFFF00"),
        }
        _copy_optional_fields(result, source, ("texture", "dissolve_texture", "dissolve_edge_color", "dissolve_edge_glow", "uv_scroll_u", "uv_scroll_v", "soft_depth", "soft_depth_fade_range", "ground_bounce", "bounce_enable", "bounce_restitution", "curl_strength", "curl_freq"))
        return result
    if kind == "ring":
        uv_value = source.get("uv_scroll", [0.0, 0.0])
        uv_scroll = [_finite(uv_value), 0.0] if isinstance(uv_value, (int, float)) else _as_vec(uv_value, 2)
        result = {
            **common,
            "inner_radius": _as_vec(source.get("inner_radius", [0.0, 0.0]), 2),
            "outer_radius": _as_vec(source.get("outer_radius", source.get("size", [8.0, 32.0])), 2),
            "segments": int(_clamp(source.get("segments", 32), 12, 64, 32)),
            "uv_scroll": uv_scroll,
            "hdr_intensity": _clamp(source.get("hdr_intensity", 1.0), 0.1, hdr_max, 1.0),
            "distortion_strength": max(0.0, _finite(source.get("distortion_strength", 0.0))),
            "dissolve_edge_width": _clamp(source.get("dissolve_edge_width", 0.0), 0.0, 0.35),
            "polar_uv": bool(source.get("polar_uv", source.get("polar_enable", False))),
            "offset": _as_vec(source.get("offset")),
            "colors": source.get("colors", ["#FFFFFFFF", "#FFFFFF00"]),
        }
        _copy_optional_fields(result, source, ("texture", "dissolve_texture", "dissolve_edge_color", "dissolve_edge_glow", "normal", "camera_facing", "flags", "wrap_repeat", "wrap_mode", "soft_depth", "soft_depth_fade_range", "ground_bounce", "bounce_enable", "bounce_restitution", "curl_strength", "curl_freq"))
        return result
    if kind == "beam":
        result = {
            **common,
            "mode": str(source.get("mode", "lightning")),
            "width": max(0.0, _finite(source.get("width", 8.0), 8.0)),
            "jitter": max(0.0, _finite(source.get("jitter", source.get("jitter_amp", 0.0)))),
            "jitter_hz": max(0.0, _finite(source.get("jitter_hz", 0.0))),
            "uv_scroll": _finite(source.get("uv_scroll", 0.0)),
            "hdr_intensity": _clamp(source.get("hdr_intensity", 1.0), 0.1, hdr_max, 1.0),
            "segments": int(_clamp(source.get("segments", 8), 4, 32, 8)),
            "branches": int(_clamp(source.get("branches", source.get("branch_count", 0)), 0, 4)),
            "offset": _as_vec(source.get("offset")),
            "end_offset": _as_vec(source.get("end_offset", [100.0, 0.0, 0.0])),
            "color_core": source.get("color_core", "#FFFFFFFF"),
            "color_glow": source.get("color_glow", "#68C4FFAA"),
        }
        _copy_optional_fields(result, source, ("points", "curve_bend", "taper_end", "ghost_fade_sec", "impact_spark_count", "light", "texture", "dissolve_texture", "dissolve_edge_color", "dissolve_edge_glow", "soft_depth", "soft_depth_fade_range", "ground_bounce", "bounce_enable", "bounce_restitution", "curl_strength", "curl_freq"))
        return result
    result = {
        **common,
        "render_mode": str(source.get("render_mode", "billboard")),
        "burst": max(0, int(_finite(source.get("burst", source.get("initial_burst", 1)), 1))),
        "rate": max(0.0, _finite(source.get("rate", source.get("emit_rate", 0.0)))),
        "spread_deg": _clamp(source.get("spread_deg", 180.0), 0.0, 180.0, 180.0),
        "speed": _as_vec(source.get("speed", [0.0, 0.0]), 2),
        "life": _as_vec(source.get("life", [0.3, 0.8]), 2),
        "size": _as_vec(source.get("size", [8.0, 8.0]), 2),
        "gravity": _finite(source.get("gravity", 0.0)),
        "drag": max(0.0, _finite(source.get("drag", 0.0))),
        "vortex": _finite(source.get("vortex", 0.0)),
        "hdr_intensity": _clamp(source.get("hdr_intensity", 1.0), 0.1, hdr_max, 1.0),
        "soft_range": max(0.0, _finite(source.get("soft_range", source.get("soft_depth_fade_range", 40.0)), 40.0)),
        "soft_depth": bool(source.get("soft_depth", True)),
        "dissolve_edge_width": _clamp(source.get("dissolve_edge_width", 0.0), 0.0, 0.35),
        "distortion_strength": max(0.0, _finite(source.get("distortion_strength", 0.0))),
        "light": source.get("light", {"enable": False}),
        "offset": _as_vec(source.get("offset")),
        "dir": _as_vec(source.get("dir", [0.0, 0.0, 1.0])),
        "colors": source.get("colors", ["#FFFFFFFF", "#FFFFFF00"]),
    }
    result["soft_depth_fade_range"] = result["soft_range"]
    result["dissolve_edge_glow"] = _clamp(source.get("dissolve_edge_glow", source.get("edge_glow", 0.0)), 0.0, hdr_max)
    result["edge_glow"] = result["dissolve_edge_glow"]
    result["ground_bounce"] = bool(source.get("ground_bounce", source.get("bounce_enable", False)))
    result["ground_bounce_height"] = _clamp(source.get("ground_bounce_height", 0.0), 0.0, 1_000_000.0)
    if "curl_strength" in source or "curl_turbulence" in source:
        result["curl_strength"] = _clamp(source.get("curl_strength", source.get("curl_turbulence")), 0.0, 4096.0, 0.0)
        result["curl_turbulence"] = result["curl_strength"]
    if "curl_freq" in source:
        result["curl_freq"] = _clamp(source.get("curl_freq"), 0.0001, 10.0, 0.02)
    if "bounce_enable" in source or "bounce_restitution" in source:
        restitution = _clamp(source.get("bounce_restitution", 0.5), 0.0, 0.95, 0.5)
        result["bounce_restitution"] = restitution
        result["bounce_enable"] = bool(source.get("bounce_enable", restitution > 0.0))
    for field in (
        "texture", "dissolve_texture", "sub_emitter_tag", "sub_trigger", "sub_trigger_flags",
        "emit_shape", "shape_radius", "shape_inner_radius", "stretch_scale", "attractor_pos",
        "attractor_strength", "rot_speed", "flipbook", "dissolve_edge_color", "polar_uv",
        "polar_enable", "wrap_repeat", "wrap_mode", "uv_scroll_u", "uv_scroll_v", "ground_bounce_height",
    ):
        if field in source:
            result[field] = _sanitize_json_value(source[field])
    return result


def _copy_optional_fields(result: dict[str, Any], source: Mapping[str, Any], fields: Sequence[str]) -> None:
    for field in fields:
        if field in source:
            result[field] = source[field]


def _normalize_recipe(recipe: Mapping[str, Any], *, embed_textures: Mapping[str, bytes] | None = None) -> dict[str, Any]:
    _validate_json_limits(recipe)
    _validate_embedded_texture_fields(recipe)
    _validate_texture_list_field(recipe)
    layers_source = recipe.get("layers", recipe.get("nodes", []))
    if not isinstance(layers_source, list):
        raise EFKError("recipe layers must be an array")
    vfx_v2 = str(recipe.get("vfx_version", recipe.get("version", ""))).startswith(VFX_V2_VERSION)
    hdr_max = VFX_V2_HDR_MAX if vfx_v2 else 12.0
    baked_layers: list[dict[str, Any]] = []
    for source in layers_source:
        if not isinstance(source, Mapping):
            continue
        baked = _convert_layer(source, hdr_max=hdr_max)
        baked["source"] = _sanitize_json_value(source)
        curves = source.get("f_curves", source.get("fcurve"))
        if isinstance(curves, Mapping):
            baked["fcurve_samples"] = {str(key): sample_fcurve(value) for key, value in curves.items()}
        elif curves is not None:
            baked["fcurve_samples"] = {"value": sample_fcurve(curves)}
        baked_layers.append(baked)
    result = {
        "schema_version": SCHEMA_VERSION,
        "name": str(recipe.get("name", "efk_asset")),
        "duration": max(0.001, _finite(recipe.get("duration", 1.0), 1.0)),
        "loop": bool(recipe.get("loop", False)),
        "layers": baked_layers,
    }
    if vfx_v2:
        result["vfx_version"] = VFX_V2_VERSION
    result["textures"] = [{"path": path} for path in extract_texture_references(recipe)]
    embedded = recipe.get("embedded_textures")
    embedded_entries: list[tuple[Any, Any]] = []
    if isinstance(embedded, Mapping):
        embedded_entries = list(embedded.items())
    elif isinstance(embedded, list):
        embedded_entries = [
            (item.get("tag", item.get("name")), item.get("data", item.get("base64")))
            for item in embedded if isinstance(item, Mapping)
        ]
    for tag, encoded in embedded_entries:
        normalized = _safe_texture_path(tag)
        decoded = _decode_embedded_texture(encoded)
        existing = next((item for item in result["textures"] if item["path"] == normalized), None)
        if existing is None:
            existing = {"path": normalized}
            result["textures"].append(existing)
        existing["data_base64"] = base64.b64encode(decoded).decode("ascii")
    if len(result["textures"]) > MAX_EMBED_TEXTURE_COUNT:
        raise EFKError("texture count exceeds 32")
    if embed_textures:
        if not isinstance(embed_textures, Mapping):
            raise EFKError("embed_textures must be a mapping")
        if len(embed_textures) > MAX_EMBED_TEXTURE_COUNT:
            raise EFKError("embedded texture count exceeds 32")
        by_path: dict[str, bytes] = {}
        total = 0
        for key, value in embed_textures.items():
            normalized = _safe_texture_path(key)
            if not isinstance(value, (bytes, bytearray, memoryview)):
                raise EFKError("embedded texture must be bytes")
            if not value or len(value) > MAX_EMBED_TEXTURE_BYTES:
                raise EFKError("embedded texture exceeds small-texture limit")
            total += len(value)
            if total > MAX_EMBED_TEXTURE_TOTAL_BYTES:
                raise EFKError("embedded texture total exceeds 2 MiB")
            by_path[normalized] = bytes(value)
        for item in result["textures"]:
            data = by_path.get(item["path"])
            if data is None:
                continue
            item["data_base64"] = base64.b64encode(data).decode("ascii")
    return result


def bake_efk_bytes_to_mmrfx(data: bytes | bytearray | memoryview | str, *, embed_textures: Mapping[str, bytes] | None = None) -> dict[str, Any]:
    """Parse an Effekseer/JSON asset and return a canonical MMRFX v2 object."""
    if isinstance(data, str):
        if len(data) > MAX_ASSET_BYTES:
            raise EFKError("asset exceeds 4 MiB hard limit")
        try:
            blob = data.encode("utf-8")
        except UnicodeError as exc:
            raise EFKError("asset text is not valid UTF-8") from exc
    else:
        try:
            if len(data) > MAX_ASSET_BYTES:
                raise EFKError("asset exceeds 4 MiB hard limit")
        except TypeError as exc:
            raise EFKError("asset must be bytes or text") from exc
        try:
            blob = bytes(data)
        except (TypeError, ValueError, OverflowError) as exc:
            raise EFKError("asset must be bytes or text") from exc
    if len(blob) > MAX_ASSET_BYTES:
        raise EFKError("asset exceeds 4 MiB hard limit")
    stripped = blob.lstrip()
    if stripped.startswith((b"{", b"[")):
        recipe = _load_json_bytes(stripped)
        if isinstance(recipe, list):
            recipe = {"layers": recipe}
        if not isinstance(recipe, dict):
            raise EFKError("JSON recipe must be an object")
    elif blob.startswith(b"SKFE"):
        recipe = _parse_efk(blob)
    elif blob.startswith(b"EFKE"):
        recipe = _parse_efkefc(blob)
    else:
        raise EFKError("unsupported asset magic")
    return _normalize_recipe(recipe, embed_textures=embed_textures)


def bake_efk_file(path: str | os.PathLike[str], output_path: str | os.PathLike[str] | None = None, *, embed_textures: Mapping[str, bytes] | None = None, allowed_root: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Bake one file, refusing files larger than the format hard limit."""
    blob = _read_regular_file(path, allowed_root=allowed_root)
    result = bake_efk_bytes_to_mmrfx(blob, embed_textures=embed_textures)
    if output_path is not None:
        Path(output_path).write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def _collect_nonfinite(value: Any, path: str, errors: list[str]) -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        try:
            finite = math.isfinite(float(value))
        except (TypeError, ValueError, OverflowError):
            finite = False
        if not finite:
            errors.append(f"{path} must be finite")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            _collect_nonfinite(item, f"{path}.{key}", errors)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _collect_nonfinite(item, f"{path}[{index}]", errors)


def validate_mmrfx_v2(asset: Mapping[str, Any] | str | bytes | os.PathLike[str]) -> list[str]:
    """Return validation errors.  An empty list means the asset is valid."""
    try:
        if isinstance(asset, Mapping):
            value = dict(asset)
            _validate_json_limits(value)
            _validate_embedded_texture_fields(value)
            _validate_texture_list_field(value)
        elif isinstance(asset, (str, os.PathLike)):
            if isinstance(asset, os.PathLike):
                candidate = _reject_unsafe_filesystem_path(asset)
                if candidate.is_file():
                    value = _load_json_bytes(_read_regular_file(candidate))
                else:
                    return ["invalid JSON: asset path does not exist"]
            else:
                if len(asset) > MAX_ASSET_BYTES:
                    raise EFKError("JSON exceeds 4 MiB hard limit")
                candidate = _reject_unsafe_filesystem_path(asset)
                if candidate.is_file():
                    value = _load_json_bytes(_read_regular_file(candidate))
                else:
                    value = _load_json_bytes(asset.encode("utf-8"))
        else:
            try:
                if len(asset) > MAX_ASSET_BYTES:
                    raise EFKError("JSON exceeds 4 MiB hard limit")
            except TypeError as exc:
                raise EFKError("asset must be JSON text or bytes") from exc
            raw = bytes(asset)
            value = _load_json_bytes(raw)
    except (OSError, UnicodeError, ValueError, TypeError, EFKError) as exc:
        return [f"invalid JSON: {exc}"]
    if not isinstance(value, Mapping):
        return ["invalid JSON: top-level value must be an object"]
    errors: list[str] = []
    try:
        _collect_nonfinite(value, "$", errors)
    except (RecursionError, TypeError, ValueError, OverflowError) as exc:
        return [f"invalid JSON: {exc}"]
    if value.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version must be 2")
    if not isinstance(value.get("name"), str) or not value["name"]:
        errors.append("name must be a non-empty string")
    duration = _finite(value.get("duration"), -1.0)
    if duration <= 0.0:
        errors.append("duration must be positive")
    layers = value.get("layers")
    if not isinstance(layers, list) or not layers:
        errors.append("layers must be a non-empty array")
        layers = []
    elif len(layers) > MAX_LAYER_COUNT:
        errors.append("layer count exceeds 12")
    vfx_v2 = str(value.get("vfx_version", "")).startswith(VFX_V2_VERSION)
    hdr_max = VFX_V2_HDR_MAX if vfx_v2 else 12.0
    for index, layer in enumerate(layers):
        if not isinstance(layer, Mapping):
            errors.append(f"layers[{index}] must be an object")
            continue
        kind = layer.get("type")
        if kind not in {"emitter", "ribbon", "ring", "beam"}:
            errors.append(f"layers[{index}] has unsupported type")
        for field in ("delay", "duration"):
            if _finite(layer.get(field), -1.0) < 0:
                errors.append(f"layers[{index}].{field} out of range")
        hdr = _finite(layer.get("hdr_intensity", 1.0), -1.0)
        if hdr < 0.1 or hdr > hdr_max:
            errors.append(f"layers[{index}].hdr_intensity out of range")
        soft_range = _finite(layer.get("soft_range", layer.get("soft_depth_fade_range", 0.0)), -1.0)
        if soft_range < 0.0:
            errors.append(f"layers[{index}].soft_range out of range")
        edge_glow = _finite(layer.get("dissolve_edge_glow", layer.get("edge_glow", 0.0)), -1.0)
        if edge_glow < 0.0 or edge_glow > hdr_max:
            errors.append(f"layers[{index}].dissolve_edge_glow out of range")
        if "curl_strength" in layer and (_finite(layer.get("curl_strength"), -1.0) < 0.0 or _finite(layer.get("curl_strength"), 0.0) > 4096.0):
            errors.append(f"layers[{index}].curl_strength out of range")
        if "curl_freq" in layer and (_finite(layer.get("curl_freq"), -1.0) < 0.0001 or _finite(layer.get("curl_freq"), 0.0) > 10.0):
            errors.append(f"layers[{index}].curl_freq out of range")
        if "bounce_restitution" in layer:
            restitution = _finite(layer.get("bounce_restitution"), -1.0)
            if restitution < 0.0 or restitution > 0.95:
                errors.append(f"layers[{index}].bounce_restitution out of range")
        if kind == "ring":
            segments = int(_finite(layer.get("segments"), 0))
            if segments < 12 or segments > 64:
                errors.append(f"layers[{index}].segments out of range")
            edge = _finite(layer.get("dissolve_edge_width"), 0.0)
            if edge < 0 or edge > 0.35:
                errors.append(f"layers[{index}].dissolve_edge_width out of range")
    textures = value.get("textures", [])
    if not isinstance(textures, list):
        errors.append("textures must be an array")
    else:
        if len(textures) > MAX_EMBED_TEXTURE_COUNT:
            errors.append("textures count exceeds 32")
        embedded_total = 0
        for index, item in enumerate(textures):
            try:
                path = item.get("path", item.get("file", item.get("uri"))) if isinstance(item, Mapping) else item
                _safe_texture_path(path)
                if isinstance(item, Mapping) and "data_base64" in item:
                    decoded = _decode_embedded_texture(item["data_base64"])
                    embedded_total += len(decoded)
                    if embedded_total > MAX_EMBED_TEXTURE_TOTAL_BYTES:
                        raise EFKError("embedded texture total exceeds 2 MiB")
            except EFKError as exc:
                errors.append(f"textures[{index}]: {exc}")
            except (TypeError, ValueError, binascii.Error):
                errors.append(f"textures[{index}]: invalid Base64 texture data")
    return errors


def _composer_builder(name: str, **kwargs: Any) -> dict[str, Any]:
    try:
        from . import mmrfx_composer
    except ImportError:
        import mmrfx_composer  # type: ignore
    builder = getattr(mmrfx_composer, name)
    return builder(**kwargs)


def build_ultimate_4stage_template(name: str = "ultimate_4stage_v2", **kwargs: Any) -> dict[str, Any]:
    """Proxy the v0.6.0 composer preset for baker-side integrations."""
    return _composer_builder("build_ultimate_4stage_template", name=name, **kwargs)


def build_boss_aura_template(name: str = "boss_aura_v2", **kwargs: Any) -> dict[str, Any]:
    return _composer_builder("build_boss_aura_template", name=name, **kwargs)


def build_frost_nova_template(name: str = "frost_nova_v2", **kwargs: Any) -> dict[str, Any]:
    return _composer_builder("build_frost_nova_template", name=name, **kwargs)


def build_test_efk_bytes(recipe: Mapping[str, Any] | None = None) -> bytes:
    """Build a deterministic minimal SKFE package for tests and fuzz seeds."""
    payload = json.dumps(recipe or {"name": "synthetic", "duration": 0.5, "layers": [{"type": "Sprite", "burst": 2}]}, separators=(",", ":")).encode("utf-8")
    return b"SKFE" + struct.pack("<I", 1) + payload


def build_test_efkefc_bytes(recipe: Mapping[str, Any] | None = None, *, include_extra_chunk: bool = True) -> bytes:
    """Build a deterministic EFKE container with a BIN_ chunk."""
    payload = json.dumps(recipe or {"name": "synthetic_container", "layers": [{"type": "Ring", "segments": 24}]}, separators=(",", ":")).encode("utf-8")
    result = bytearray(b"EFKE" + struct.pack("<I", 1))
    result += b"BIN_" + struct.pack("<I", len(payload)) + payload
    if include_extra_chunk:
        result += b"META" + struct.pack("<I", 4) + b"v2\0\0"
    return bytes(result)


make_minimal_efk = build_test_efk_bytes
make_minimal_efkefc = build_test_efkefc_bytes


def _main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline Effekseer to MMRFX v2 baker")
    parser.add_argument("input", help=".efk, .efkefc, or JSON recipe")
    parser.add_argument("-o", "--output", help="output .mmrfx file, defaults to stdout")
    parser.add_argument("--allowed-root", help="restrict input to this directory")
    parser.add_argument("--validate", action="store_true", help="validate output schema")
    args = parser.parse_args(argv)
    try:
        result = bake_efk_file(args.input, allowed_root=args.allowed_root)
        errors = validate_mmrfx_v2(result)
        if errors:
            raise EFKError("; ".join(errors))
        text = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
        else:
            print(text, end="")
        if args.validate:
            print("valid")
        return 0
    except (OSError, EFKError) as exc:
        parser.error(str(exc))
        return 2


if __name__ == "__main__":
    raise SystemExit(_main())
