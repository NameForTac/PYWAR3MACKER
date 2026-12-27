"""M3-01: Dependency-free glTF 2.0 (.glb) skeletal/material inspector and Studio project importer."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
import re
import struct
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union
from urllib.parse import unquote

MAX_BYTES = 64 * 1024 * 1024
MAX_OBJECTS = 4096
MAX_VERTICES = 1_000_000
MAX_INDICES = 6_000_000
MAX_BONES = 512
MAX_ANIM_KEYFRAMES = 500_000
MAX_ANIM_SEC = 100_000.0
GLTF_VERSION = "2.0"
GLTF_UP_AXIS = "Y"
GLTF_COORDINATE_SYSTEM = "right_handed_y_up"
PBR_PHYSICAL_MIN = 0.04
PBR_PHYSICAL_MAX = 1.0

_WIN_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}

_INDEX_FMT: Dict[int, Tuple[int, str]] = {
    5121: (1, "<B"),
    5123: (2, "<H"),
    5125: (4, "<I"),
}


def _is_strict_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_bytes_like(value: Any) -> bool:
    return isinstance(value, (bytes, bytearray, memoryview))


def _req_nonneg_int(v: Any, label: str) -> int:
    if not _is_strict_int(v) or v < 0:
        raise ValueError(f"invalid non-negative integer for {label}")
    return v


@dataclass
class GlbModelSummary:
    meshes: int = 0
    vertices: int = 0
    triangles: int = 0
    bones: int = 0
    skins: int = 0
    animations: List[Dict[str, Any]] = field(default_factory=list)
    materials: int = 0
    embedded_textures: int = 0
    texture_mime_types: List[str] = field(default_factory=list)
    bounds_min: List[float] = field(default_factory=lambda: [math.inf, math.inf, math.inf])
    bounds_max: List[float] = field(default_factory=lambda: [-math.inf, -math.inf, -math.inf])
    warnings: List[str] = field(default_factory=list)
    up_axis: str = GLTF_UP_AXIS
    coordinate_system: str = GLTF_COORDINATE_SYSTEM


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant rejected: {value}")


def _chunks(data: bytes) -> Tuple[Dict[str, Any], bytes]:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ValueError("GLB data must be bytes-like")
    if len(data) > MAX_BYTES or len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("invalid GLB header")
    version, total = struct.unpack_from("<II", data, 4)
    if version != 2 or total != len(data) or (total % 4) != 0:
        raise ValueError("invalid GLB version, length, or 4-byte alignment")

    pos = 12
    js_str: str | None = None
    bin_chunk: bytes | None = None
    chunk_idx = 0
    while pos < total:
        if pos + 8 > total:
            raise ValueError("truncated GLB chunk header")
        n, kind = struct.unpack_from("<II", data, pos)
        pos += 8
        if (n % 4) != 0 or n > total - pos:
            raise ValueError("GLB chunk length unaligned or out of bounds")
        payload = data[pos : pos + n]
        pos += n
        if chunk_idx == 0 and kind != 0x4E4F534A:
            raise ValueError("first GLB chunk must be JSON")
        if kind == 0x4E4F534A:
            if js_str is not None:
                raise ValueError("duplicate GLB JSON chunk")
            try:
                js_str = payload.rstrip(b" \t\r\n\0").decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("invalid UTF-8 in GLB JSON chunk") from exc
        elif kind == 0x004E4942:
            if bin_chunk is not None:
                raise ValueError("duplicate GLB BIN chunk")
            bin_chunk = payload
        chunk_idx += 1

    if pos != total or js_str is None:
        raise ValueError("missing GLB JSON chunk")
    try:
        doc = json.loads(js_str, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"invalid GLB JSON: {exc}") from exc
    if not isinstance(doc, dict):
        raise ValueError("GLB JSON root must be an object")
    asset = doc.get("asset")
    if not isinstance(asset, dict) or asset.get("version") != GLTF_VERSION:
        raise ValueError("invalid glTF 2.0 asset version")
    return doc, (bin_chunk if bin_chunk is not None else b"")


def _reject_unsafe_uri(uri: Any) -> None:
    if not isinstance(uri, str) or not uri:
        raise ValueError("invalid empty or non-string URI")
    if uri != uri.strip():
        raise ValueError("URI with leading/trailing whitespace rejected")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in uri):
        raise ValueError("URI with control/NUL character rejected")
    cur = uri
    for _ in range(4):
        dec = unquote(cur)
        if dec == cur:
            break
        cur = dec
    if cur != unquote(cur):
        raise ValueError("overly percent-encoded URI rejected")
    if cur != cur.strip():
        raise ValueError("decoded URI with leading/trailing whitespace rejected")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cur):
        raise ValueError("decoded URI contains control/NUL character")
    if cur.startswith(("/", "\\")) or ":" in cur or os.path.isabs(cur):
        raise ValueError(f"unsafe absolute/scheme URI rejected: {uri}")
    parts = [seg for seg in re.split(r"[/\\]+", cur) if seg]
    for seg in parts:
        seg_clean = seg.strip(" .")
        if seg in (".", "..") or seg_clean in ("", ".", ".."):
            raise ValueError(f"URI path traversal rejected: {uri}")
        base = seg.split(".", 1)[0].strip(" .").upper()
        if base in _WIN_RESERVED:
            raise ValueError(f"URI reserved Windows device name rejected: {uri}")


def _safe_stem(name_or_path: Union[bytes, bytearray, os.PathLike[str], str]) -> str:
    if _is_bytes_like(name_or_path):
        return "model"
    raw_stem = Path(name_or_path).stem
    clean = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_stem).strip("_")
    clean = clean[:64] or "model"
    if clean.upper() in _WIN_RESERVED:
        clean = f"model_{clean}"
    return clean[:64]


def _view_slice(
    doc: Dict[str, Any],
    blob: bytes,
    acc: Dict[str, Any],
    elem_size: int,
    count: int,
) -> Tuple[bytes, int]:
    if not isinstance(acc, dict):
        raise ValueError("accessor must be an object")
    if acc.get("sparse") is not None:
        raise ValueError("sparse accessors are not supported")
    vi = acc.get("bufferView")
    views = doc.get("bufferViews", [])
    if not _is_strict_int(vi) or vi < 0 or vi >= len(views):
        raise ValueError("accessor bufferView missing or out of range")
    v = views[vi]
    if not isinstance(v, dict):
        raise ValueError("bufferView must be an object")
    buf_idx = v.get("buffer", 0)
    if not _is_strict_int(buf_idx) or buf_idx != 0:
        raise ValueError("bufferView must reference GLB binary buffer 0")
    off = _req_nonneg_int(v.get("byteOffset", 0), "bufferView.byteOffset")
    length = _req_nonneg_int(v.get("byteLength", 0), "bufferView.byteLength")
    ao = _req_nonneg_int(acc.get("byteOffset", 0), "accessor.byteOffset")
    stride_raw = v.get("byteStride", 0)
    if stride_raw is None:
        stride_raw = 0
    stride = _req_nonneg_int(stride_raw, "bufferView.byteStride")
    if stride != 0 and stride < elem_size:
        raise ValueError("bufferView.byteStride smaller than element size")
    if ao > length or off + length > len(blob):
        raise ValueError("accessor bufferView bounds exceeded")
    eff_stride = stride if stride != 0 else elem_size
    if count > 0:
        needed = (count - 1) * eff_stride + elem_size
        if needed > length - ao:
            raise ValueError("accessor range exceeds bufferView")
    return memoryview(blob)[off + ao : off + length], eff_stride


def _read_bounded_file(path: Union[os.PathLike[str], str]) -> bytes:
    try:
        p = Path(path)
    except (TypeError, ValueError) as exc:
        raise ValueError("GLB path must be path-like") from exc
    try:
        if not p.is_file():
            raise ValueError(f"GLB path is not a regular file: {p}")
        with p.open("rb") as fp:
            data = fp.read(MAX_BYTES + 1)
    except OSError as exc:
        raise ValueError(f"unable to read GLB file: {p}") from exc
    if len(data) > MAX_BYTES:
        raise ValueError("GLB file exceeds 64 MiB limit")
    return data


def _finite_clamped(value: Any, default: float, low: float, high: float) -> float:
    """Return a finite, bounded JSON number without leaking NaN/Inf."""
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number):
        return default
    return max(low, min(high, number))


def _finite_color(value: Any, default: List[float], channels: int) -> List[float]:
    if not isinstance(value, list) or len(value) < channels:
        return list(default)
    return [
        _finite_clamped(value[idx], default[idx], 0.0, 1.0)
        for idx in range(channels)
    ]


def _safe_texture_binding(
    binding: Any,
    texture_count: int,
    *,
    default_texcoord: int = 0,
) -> Tuple[Union[int, None], int]:
    if not isinstance(binding, dict):
        return None, default_texcoord
    texture_index = binding.get("index")
    if not _is_strict_int(texture_index) or texture_index < 0 or texture_index >= texture_count:
        texture_index = None
    texcoord = binding.get("texCoord", default_texcoord)
    if not _is_strict_int(texcoord) or texcoord < 0 or texcoord > 7:
        texcoord = default_texcoord
    return texture_index, texcoord


def extract_pbr_material_descriptors(
    data_or_path: Union[bytes, bytearray, os.PathLike[str], str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Extract bounded, renderer-friendly PBR bindings from a glTF 2.0 GLB.

    Every material has all four slots. Missing optional textures are represented by
    ``texture_index=None`` and retain safe glTF defaults, so callers do not need a
    second fallback path for older assets.
    """
    if isinstance(data_or_path, dict):
        doc = data_or_path
    else:
        if _is_bytes_like(data_or_path):
            raw = bytes(data_or_path)
        else:
            raw = _read_bounded_file(data_or_path)
        # Reuse the strict structural validator before reading material bindings.
        inspect_glb_bytes(raw)
        doc, _blob = _chunks(raw)

    if not isinstance(doc, dict):
        raise ValueError("glTF document must be an object")
    if "asset" in doc:
        asset = doc.get("asset")
        if not isinstance(asset, dict) or asset.get("version") != GLTF_VERSION:
            raise ValueError("glTF asset version must be 2.0")
    materials = doc.get("materials", [])
    textures = doc.get("textures", [])
    if not isinstance(materials, list) or len(materials) > MAX_OBJECTS:
        raise ValueError("glTF materials section invalid or exceeds safety cap")
    if not isinstance(textures, list) or len(textures) > MAX_OBJECTS:
        raise ValueError("glTF textures section invalid or exceeds safety cap")

    descriptors: List[Dict[str, Any]] = []
    for material_index, material in enumerate(materials):
        if not isinstance(material, dict):
            raise ValueError(f"glTF materials[{material_index}] must be an object")
        pbr = material.get("pbrMetallicRoughness")
        if not isinstance(pbr, dict):
            pbr = {}

        name = material.get("name", f"Material_{material_index}")
        if not isinstance(name, str):
            name = f"Material_{material_index}"
        name = name[:128]

        albedo_index, albedo_uv = _safe_texture_binding(
            pbr.get("baseColorTexture"), len(textures)
        )
        normal = material.get("normalTexture")
        normal_index, normal_uv = _safe_texture_binding(normal, len(textures))
        mr_index, mr_uv = _safe_texture_binding(
            pbr.get("metallicRoughnessTexture"), len(textures)
        )
        emissive = material.get("emissiveTexture")
        emissive_index, emissive_uv = _safe_texture_binding(emissive, len(textures))

        base_factor = _finite_color(
            pbr.get("baseColorFactor"), [1.0, 1.0, 1.0, 1.0], 4
        )
        emissive_factor = _finite_color(
            material.get("emissiveFactor"), [0.0, 0.0, 0.0], 3
        )
        metallic_factor = _finite_clamped(
            pbr.get("metallicFactor", 1.0), 1.0, 0.0, PBR_PHYSICAL_MAX
        )
        roughness_factor = _finite_clamped(
            pbr.get("roughnessFactor", 1.0), 1.0, 0.0, PBR_PHYSICAL_MAX
        )
        normal_scale = _finite_clamped(
            normal.get("scale", 1.0) if isinstance(normal, dict) else 1.0,
            1.0,
            0.0,
            4.0,
        )

        descriptors.append({
            "index": material_index,
            "name": name,
            "up_axis": GLTF_UP_AXIS,
            "coordinate_system": GLTF_COORDINATE_SYSTEM,
            "albedo": {
                "texture_index": albedo_index,
                "texcoord": albedo_uv,
                "factor": base_factor,
            },
            "normal": {
                "texture_index": normal_index,
                "texcoord": normal_uv,
                "scale": normal_scale,
            },
            "metallic_roughness": {
                "texture_index": mr_index,
                "texcoord": mr_uv,
                "metallic_factor": metallic_factor,
                "roughness_factor": roughness_factor,
            },
            "emissive": {
                "texture_index": emissive_index,
                "texcoord": emissive_uv,
                "factor": emissive_factor,
            },
        })
    return descriptors


def _inspect_glb_bytes_impl(data: bytes) -> GlbModelSummary:
    doc, blob = _chunks(data)
    for key in (
        "meshes", "nodes", "materials", "images", "animations",
        "accessors", "bufferViews", "buffers", "skins", "textures",
    ):
        items = doc.get(key, [])
        if not isinstance(items, list) or len(items) > MAX_OBJECTS:
            raise ValueError(f"glTF section '{key}' invalid or exceeds safety cap")
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                raise ValueError(f"glTF {key}[{idx}] must be an object")

    buffers = doc.get("buffers", [])
    if len(buffers) > 1:
        raise ValueError("GLB must contain at most 1 embedded binary buffer")
    for b in buffers:
        if "uri" in b and b["uri"] is not None:
            _reject_unsafe_uri(b["uri"])
            raise ValueError("external buffer URI rejected in self-contained GLB")
        blen = _req_nonneg_int(b.get("byteLength", 0), "buffer.byteLength")
        if blen > len(blob):
            raise ValueError("buffer.byteLength exceeds GLB BIN chunk")

    summary = GlbModelSummary()
    meshes = doc.get("meshes", [])
    accessors = doc.get("accessors", [])
    views = doc.get("bufferViews", [])
    summary.meshes = len(meshes)
    bone_total = 0
    for s in doc.get("skins", []):
        if isinstance(s, dict):
            joints = s.get("joints", [])
            if not isinstance(joints, list):
                raise ValueError("skin.joints must be a list")
            bone_total += len(joints)
            if bone_total > MAX_BONES:
                raise ValueError("bone budget exceeded")
    summary.bones = bone_total
    summary.skins = len(doc.get("skins", []))
    summary.materials = len(doc.get("materials", []))

    total_prims = 0
    total_indices = 0
    for mesh in meshes:
        prims = mesh.get("primitives", [])
        if not isinstance(prims, list):
            raise ValueError("mesh.primitives must be a list")
        for prim in prims:
            total_prims += 1
            if total_prims > MAX_OBJECTS or not isinstance(prim, dict):
                raise ValueError("mesh primitive invalid or count exceeds safety cap")
            targets = prim.get("targets", [])
            if targets is not None and not isinstance(targets, list):
                raise ValueError("primitive.targets must be a list")
            attrs = prim.get("attributes")
            mode = prim.get("mode", 4)
            if mode != 4:
                raise ValueError("only TRIANGLES primitive mode (4) is supported")
            if not isinstance(attrs, dict):
                raise ValueError("primitive.attributes must be an object")
            pos_idx = attrs.get("POSITION")
            if not _is_strict_int(pos_idx) or pos_idx < 0 or pos_idx >= len(accessors):
                raise ValueError("primitive POSITION accessor missing or out of range")
            acc = accessors[pos_idx]
            if acc.get("type") != "VEC3" or acc.get("componentType") != 5126:
                raise ValueError("POSITION accessor must be FLOAT VEC3")
            count = _req_nonneg_int(acc.get("count", 0), "POSITION.count")
            if summary.vertices + count > MAX_VERTICES:
                raise ValueError("vertex budget exceeded")
            summary.vertices += count
            raw, stride = _view_slice(doc, blob, acc, 12, count)
            for i in range(count):
                p = struct.unpack_from("<3f", raw, i * stride)
                if not all(math.isfinite(x) for x in p):
                    raise ValueError("non-finite POSITION coordinate")
                for k in range(3):
                    summary.bounds_min[k] = min(summary.bounds_min[k], p[k])
                    summary.bounds_max[k] = max(summary.bounds_max[k], p[k])

            for attribute_name, expected_type in (
                ("NORMAL", "VEC3"),
                ("TEXCOORD_0", "VEC2"),
                ("JOINTS_0", "VEC4"),
                ("WEIGHTS_0", "VEC4"),
            ):
                if attribute_name not in attrs:
                    continue
                attribute_index = attrs.get(attribute_name)
                if not _is_strict_int(attribute_index) or attribute_index < 0 or attribute_index >= len(accessors):
                    raise ValueError(f"primitive {attribute_name} accessor out of range")
                attribute_values = _extract_accessor_values(
                    doc, blob, attribute_index, expected_type=expected_type, max_count=count,
                )
                if len(attribute_values) != count:
                    raise ValueError(f"primitive {attribute_name} count must match POSITION.count")

            idx_i = prim.get("indices")
            if idx_i is not None:
                if not _is_strict_int(idx_i) or idx_i < 0 or idx_i >= len(accessors):
                    raise ValueError("primitive indices accessor out of range")
                iacc = accessors[idx_i]
                ictype = iacc.get("componentType")
                if iacc.get("type") != "SCALAR" or not _is_strict_int(ictype) or ictype not in _INDEX_FMT:
                    raise ValueError("indices accessor must be unsigned integer SCALAR")
                icount = _req_nonneg_int(iacc.get("count", 0), "indices.count")
                if icount % 3:
                    raise ValueError("indices.count must be a multiple of three")
                if total_indices + icount > MAX_INDICES:
                    raise ValueError("index budget exceeded")
                total_indices += icount
                elem_sz, fmt = _INDEX_FMT[iacc["componentType"]]
                iraw, istride = _view_slice(doc, blob, iacc, elem_sz, icount)
                for ii in range(icount):
                    v_idx = struct.unpack_from(fmt, iraw, ii * istride)[0]
                    if v_idx >= count:
                        raise ValueError("mesh index out of vertex bounds")
                summary.triangles += icount // 3
            else:
                summary.triangles += count // 3

    total_samplers = 0
    total_keyframes = 0
    for anim in doc.get("animations", []):
        samplers = anim.get("samplers", [])
        if not isinstance(samplers, list):
            raise ValueError("animation.samplers must be a list")
        channels = anim.get("channels", [])
        if not isinstance(channels, list):
            raise ValueError("animation.channels must be a list")
        for channel in channels:
            if not isinstance(channel, dict):
                raise ValueError("animation channel must be an object")
        max_sec = 0.0
        for s in samplers:
            total_samplers += 1
            if total_samplers > MAX_OBJECTS or not isinstance(s, dict):
                raise ValueError("animation sampler invalid or count exceeds safety cap")
            inp = s.get("input")
            if not _is_strict_int(inp) or inp < 0 or inp >= len(accessors):
                raise ValueError("animation sampler input accessor out of range")
            acc = accessors[inp]
            if acc.get("type") != "SCALAR" or acc.get("componentType") != 5126:
                raise ValueError("animation input accessor must be FLOAT SCALAR")
            cnt = _req_nonneg_int(acc.get("count", 0), "animation.input.count")
            if cnt == 0 or total_keyframes + cnt > MAX_ANIM_KEYFRAMES:
                raise ValueError("animation keyframe count invalid or exceeds budget")
            total_keyframes += cnt
            raw, stride = _view_slice(doc, blob, acc, 4, cnt)
            prev_t = -1.0
            for k in range(cnt):
                val = struct.unpack_from("<f", raw, k * stride)[0]
                if not math.isfinite(val) or val < 0.0 or val > MAX_ANIM_SEC:
                    raise ValueError("invalid animation timestamp")
                if k > 0 and val <= prev_t:
                    raise ValueError("animation timestamps must be strictly increasing")
                prev_t = val
                if val > max_sec:
                    max_sec = val
            out = s.get("output")
            if not _is_strict_int(out) or out < 0 or out >= len(accessors):
                raise ValueError("animation sampler output accessor out of range")
            if not _extract_accessor_values(doc, blob, out, max_count=MAX_ANIM_KEYFRAMES * 3):
                raise ValueError("animation output accessor must not be empty")
        aname = anim.get("name", "")
        if not isinstance(aname, str):
            raise ValueError("animation name must be a string")
        summary.animations.append({
            "name": aname[:128],
            "duration_ms": int(round(max_sec * 1000.0)),
        })

    for image in doc.get("images", []):
        if "uri" in image and image["uri"] is not None:
            _reject_unsafe_uri(image["uri"])
            raise ValueError("external image URI rejected in self-contained GLB")
        bv_i = image.get("bufferView")
        if not _is_strict_int(bv_i) or bv_i < 0 or bv_i >= len(views):
            raise ValueError("image bufferView missing or out of range")
        v = views[bv_i]
        buf_idx = v.get("buffer", 0)
        if not _is_strict_int(buf_idx) or buf_idx != 0:
            raise ValueError("image bufferView must reference GLB binary buffer 0")
        off = _req_nonneg_int(v.get("byteOffset", 0), "image.byteOffset")
        length = _req_nonneg_int(v.get("byteLength", 0), "image.byteLength")
        if length <= 0 or off + length > len(blob):
            raise ValueError("embedded image bounds exceeded")
        summary.embedded_textures += 1
        mime = image.get("mimeType", "application/octet-stream")
        summary.texture_mime_types.append(str(mime)[:128])

    if not all(math.isfinite(x) for x in summary.bounds_min):
        summary.bounds_min = [0.0, 0.0, 0.0]
        summary.bounds_max = [0.0, 0.0, 0.0]
    return summary


def inspect_glb_bytes(data: bytes) -> GlbModelSummary:
    """Inspect a GLB and normalize malformed-input failures to ``ValueError``.

    Public callers receive a stable validation error for truncated or malformed
    payloads instead of implementation-specific ``struct``/container exceptions.
    """
    try:
        return _inspect_glb_bytes_impl(data)
    except ValueError:
        raise
    except (AttributeError, TypeError, KeyError, IndexError, OverflowError, UnicodeError, struct.error, RecursionError) as exc:
        raise ValueError(f"invalid GLB structure: {exc}") from exc


def inspect_glb_file(path: Union[os.PathLike[str], str]) -> GlbModelSummary:
    return inspect_glb_bytes(_read_bounded_file(path))


# ---------------------------------------------------------------------------
# Production-side geometry helpers.  These are deliberately additive so the
# original inspector/importer API remains unchanged for existing callers.
# ---------------------------------------------------------------------------

_COMPONENT_INFO: Dict[int, Tuple[str, int, bool]] = {
    5120: ("b", 1, True),  # BYTE
    5121: ("B", 1, False),  # UNSIGNED_BYTE
    5122: ("h", 2, True),  # SHORT
    5123: ("H", 2, False),  # UNSIGNED_SHORT
    5125: ("I", 4, False),  # UNSIGNED_INT
    5126: ("f", 4, True),  # FLOAT
}
_TYPE_COMPONENTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _load_glb_parts(
    data_or_path: Union[bytes, bytearray, os.PathLike[str], str],
) -> Tuple[bytes, Dict[str, Any], bytes]:
    if _is_bytes_like(data_or_path):
        raw = bytes(data_or_path)
    else:
        raw = _read_bounded_file(data_or_path)
    # Keep every new entry point on the same strict validation path.
    inspect_glb_bytes(raw)
    doc, blob = _chunks(raw)
    return raw, doc, blob


def _extract_accessor_values(
    doc: Dict[str, Any],
    blob: bytes,
    accessor_index: int,
    *,
    expected_type: Optional[str] = None,
    max_count: int = MAX_VERTICES,
) -> List[Tuple[float, ...]]:
    accessors = doc.get("accessors", [])
    if not _is_strict_int(accessor_index) or accessor_index < 0 or accessor_index >= len(accessors):
        raise ValueError("accessor index out of range")
    acc = accessors[accessor_index]
    if not isinstance(acc, dict):
        raise ValueError("accessor must be an object")
    kind = acc.get("type")
    if expected_type is not None and kind != expected_type:
        raise ValueError(f"accessor type must be {expected_type}")
    components = _TYPE_COMPONENTS.get(kind)
    component_type = acc.get("componentType")
    if not _is_strict_int(component_type):
        raise ValueError("unsupported accessor componentType")
    info = _COMPONENT_INFO.get(component_type)
    count = acc.get("count", 0)
    if components is None or info is None or not _is_strict_int(count) or count < 0 or count > max_count:
        raise ValueError("unsupported or out-of-bounds accessor")
    fmt_char, component_size, _ = info
    elem_size = component_size * components
    raw, stride = _view_slice(doc, blob, acc, elem_size, count)
    normalized = bool(acc.get("normalized", False)) and component_type != 5126
    result: List[Tuple[float, ...]] = []
    max_raw = {
        5120: (127.0, -128.0), 5121: (255.0, 0.0),
        5122: (32767.0, -32768.0), 5123: (65535.0, 0.0),
    }.get(component_type)
    for row in range(count):
        values = struct.unpack_from("<" + fmt_char * components, raw, row * stride)
        out: List[float] = []
        for value in values:
            number = float(value)
            if normalized and max_raw is not None:
                high, low = max_raw
                number = number / high if number >= 0.0 else number / -low
                number = max(-1.0, min(1.0, number))
            if not math.isfinite(number):
                raise ValueError("non-finite accessor value")
            out.append(number)
        result.append(tuple(out))
    return result


def _primitive_values(doc: Dict[str, Any], blob: bytes, primitive: Dict[str, Any]) -> Dict[str, Any]:
    attrs = primitive.get("attributes")
    if not isinstance(attrs, dict):
        raise ValueError("primitive.attributes must be an object")
    pos_index = attrs.get("POSITION")
    positions = _extract_accessor_values(doc, blob, pos_index, expected_type="VEC3")
    normals = None
    if "NORMAL" in attrs:
        normals = _extract_accessor_values(doc, blob, attrs["NORMAL"], expected_type="VEC3", max_count=len(positions))
        if len(normals) != len(positions):
            normals = None
    uvs = None
    if "TEXCOORD_0" in attrs:
        uvs = _extract_accessor_values(doc, blob, attrs["TEXCOORD_0"], expected_type="VEC2", max_count=len(positions))
        if len(uvs) != len(positions):
            uvs = None
    joints = None
    if "JOINTS_0" in attrs:
        joints = _extract_accessor_values(doc, blob, attrs["JOINTS_0"], expected_type="VEC4", max_count=len(positions))
    weights = None
    if "WEIGHTS_0" in attrs:
        weights = _extract_accessor_values(doc, blob, attrs["WEIGHTS_0"], expected_type="VEC4", max_count=len(positions))
    index_accessor = primitive.get("indices")
    if index_accessor is None:
        indices = list(range(len(positions)))
    else:
        values = _extract_accessor_values(doc, blob, index_accessor, expected_type="SCALAR", max_count=MAX_INDICES)
        indices = [int(row[0]) for row in values]
    if len(indices) % 3:
        indices = indices[: len(indices) - (len(indices) % 3)]
    return {
        "positions": [tuple(float(v) for v in row) for row in positions],
        "normals": [tuple(float(v) for v in row) for row in normals] if normals is not None else None,
        "uvs": [tuple(float(v) for v in row) for row in uvs] if uvs is not None else None,
        "joints": [tuple(float(v) for v in row) for row in joints] if joints is not None else None,
        "weights": [tuple(float(v) for v in row) for row in weights] if weights is not None else None,
        "indices": indices,
        "material_index": primitive.get("material") if _is_strict_int(primitive.get("material")) else None,
    }


def extract_mesh_primitives(
    data_or_path: Union[bytes, bytearray, os.PathLike[str], str],
) -> List[Dict[str, Any]]:
    """Extract validated mesh primitives into small, renderer-independent arrays."""
    _raw, doc, blob = _load_glb_parts(data_or_path)
    result: List[Dict[str, Any]] = []
    for mesh_index, mesh in enumerate(doc.get("meshes", [])):
        for primitive_index, primitive in enumerate(mesh.get("primitives", [])):
            values = _primitive_values(doc, blob, primitive)
            points = values["positions"]
            if points:
                values["bounds_min"] = [min(p[k] for p in points) for k in range(3)]
                values["bounds_max"] = [max(p[k] for p in points) for k in range(3)]
            else:
                values["bounds_min"] = [0.0, 0.0, 0.0]
                values["bounds_max"] = [0.0, 0.0, 0.0]
            values["mesh_index"] = mesh_index
            values["primitive_index"] = primitive_index
            result.append(values)
    return result


def _normalize3(value: Sequence[float]) -> Tuple[float, float, float]:
    length = math.sqrt(sum(float(v) * float(v) for v in value[:3]))
    if not math.isfinite(length) or length <= 1.0e-12:
        return (0.0, 0.0, 1.0)
    return (float(value[0]) / length, float(value[1]) / length, float(value[2]) / length)


def _filter_valid_triangle_indices(
    positions: Sequence[Sequence[float]], indices: Sequence[int],
) -> List[int]:
    valid: List[int] = []
    for offset in range(0, len(indices) - 2, 3):
        tri = (indices[offset], indices[offset + 1], indices[offset + 2])
        if any(not isinstance(index, int) or index < 0 or index >= len(positions) for index in tri):
            continue
        if len(set(tri)) < 3:
            continue
        a, b, c = (positions[index] for index in tri)
        cross = (
            (b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
            (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
            (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]),
        )
        area_sq = sum(value * value for value in cross)
        if not math.isfinite(area_sq) or area_sq <= 1.0e-20:
            continue
        valid.extend(tri)
    return valid


def _cluster_lod(primitive: Dict[str, Any], ratio: float) -> Dict[str, Any]:
    positions = primitive["positions"]
    indices = primitive["indices"]
    if ratio >= 0.999999 or len(positions) <= 4 or len(indices) <= 6:
        out = {key: value for key, value in primitive.items() if key not in {"mesh_index", "primitive_index", "bounds_min", "bounds_max"}}
        out_indices = _filter_valid_triangle_indices(positions, indices)
        out["positions"] = list(positions) if out_indices else []
        out["indices"] = out_indices
        for key in ("normals", "uvs", "joints", "weights"):
            if out.get(key) is not None:
                out[key] = list(out[key]) if out_indices else []
        return out
    mins = [min(p[k] for p in positions) for k in range(3)]
    maxs = [max(p[k] for p in positions) for k in range(3)]
    target = max(4, min(len(positions), int(round(len(positions) * math.sqrt(ratio)))))
    resolution = max(2, min(256, int(round(target ** (1.0 / 3.0) * 2.0))))
    spans = [maxs[k] - mins[k] for k in range(3)]
    normals = primitive.get("normals")
    uvs = primitive.get("uvs")
    joints = primitive.get("joints")
    weights = primitive.get("weights")
    buckets: Dict[Tuple[Any, ...], List[int]] = {}
    for idx, point in enumerate(positions):
        cell: List[int] = []
        for k in range(3):
            t = 0.5 if spans[k] <= 1.0e-12 else (point[k] - mins[k]) / spans[k]
            cell.append(max(0, min(resolution - 1, int(t * resolution))))
        # Keep material/UV/normal seams intact while allowing same-chart points
        # to collapse. Quantization is deterministic and bounded.
        seam: Tuple[Any, ...] = ()
        if uvs is not None and idx < len(uvs):
            seam += tuple(int(round(max(-16.0, min(16.0, value)) * 8.0)) for value in uvs[idx])
        if normals is not None and idx < len(normals):
            seam += tuple(int(round(max(-1.0, min(1.0, value)) * 8.0)) for value in normals[idx])
        buckets.setdefault(tuple(cell) + seam, []).append(idx)

    remap: Dict[int, int] = {}
    out_positions: List[Tuple[float, float, float]] = []
    out_normals: Optional[List[Tuple[float, float, float]]] = [] if normals is not None else None
    out_uvs: Optional[List[Tuple[float, float]]] = [] if uvs is not None else None
    out_joints: Optional[List[Tuple[float, ...]]] = [] if joints is not None else None
    out_weights: Optional[List[Tuple[float, ...]]] = [] if weights is not None else None
    for members in buckets.values():
        new_index = len(out_positions)
        for old in members:
            remap[old] = new_index
        count = float(len(members))
        out_positions.append(tuple(sum(positions[old][k] for old in members) / count for k in range(3)))
        if out_normals is not None:
            out_normals.append(_normalize3(tuple(sum(normals[old][k] for old in members) / count for k in range(3))))
        if out_uvs is not None:
            out_uvs.append(tuple(sum(uvs[old][k] for old in members) / count for k in range(2)))
        if out_joints is not None:
            # Preserve the dominant source weights.  This avoids inventing joint
            # indices and keeps the skinning contract valid after clustering.
            source = max(members, key=lambda old: sum(weights[old]) if weights is not None else 0.0)
            out_joints.append(tuple(joints[source]))
        if out_weights is not None:
            source = max(members, key=lambda old: sum(weights[old]))
            total = sum(max(0.0, w) for w in weights[source])
            out_weights.append(tuple(max(0.0, w) / total for w in weights[source]) if total > 1.0e-12 else tuple(0.0 for _ in weights[source]))
    remapped_indices: List[int] = []
    for offset in range(0, len(indices) - 2, 3):
        remapped_indices.extend(tuple(remap.get(indices[offset + k], -1) for k in range(3)))
    out_indices = _filter_valid_triangle_indices(out_positions, remapped_indices)
    if not out_indices:
        out_positions = []
        out_normals = [] if out_normals is not None else None
        out_uvs = [] if out_uvs is not None else None
        out_joints = [] if out_joints is not None else None
        out_weights = [] if out_weights is not None else None
    return {
        "positions": out_positions,
        "normals": out_normals,
        "uvs": out_uvs,
        "joints": out_joints,
        "weights": out_weights,
        "indices": out_indices,
        "material_index": primitive.get("material_index"),
    }


def generate_mesh_lods(
    data_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    *,
    ratios: Sequence[float] = (1.0, 0.5, 0.25),
    max_lods: int = 4,
    include_geometry: bool = True,
) -> Dict[str, Any]:
    """Generate deterministic LOD0/LOD1/LOD2 geometry by seam-aware clustering."""
    _raw, _doc, _blob = _load_glb_parts(data_or_path)
    primitives = extract_mesh_primitives(data_or_path)
    try:
        lod_limit = max(1, min(8, int(max_lods)))
    except (TypeError, ValueError, OverflowError):
        lod_limit = 4
    clean_ratios: List[float] = []
    for raw_ratio in list(ratios)[:lod_limit]:
        try:
            value = float(raw_ratio)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(value):
            clean_ratios.append(max(0.05, min(1.0, value)))
    if not clean_ratios:
        clean_ratios = [1.0]
    clean_ratios = sorted(set(clean_ratios), reverse=True)[:lod_limit]
    source_vertices = sum(len(p["positions"]) for p in primitives)
    source_triangles = sum(len(p["indices"]) // 3 for p in primitives)
    lods: List[Dict[str, Any]] = []
    for level, ratio in enumerate(clean_ratios):
        generated = [_cluster_lod(p, ratio) for p in primitives]
        vertex_count = sum(len(p["positions"]) for p in generated)
        triangle_count = sum(len(p["indices"]) // 3 for p in generated)
        bounds_points = [point for p in generated for point in p["positions"]]
        bounds_min = [min(point[k] for point in bounds_points) for k in range(3)] if bounds_points else [0.0] * 3
        bounds_max = [max(point[k] for point in bounds_points) for k in range(3)] if bounds_points else [0.0] * 3
        entry: Dict[str, Any] = {
            "level": level,
            "target_ratio": ratio,
            "vertices": vertex_count,
            "triangles": triangle_count,
            "reduction_ratio": (float(triangle_count) / source_triangles) if source_triangles else 1.0,
            "bounds_min": bounds_min,
            "bounds_max": bounds_max,
            "warnings": ["skin weights are reduced using dominant-source influence"] if any(p.get("weights") is not None for p in primitives) and level else [],
        }
        if include_geometry:
            entry["primitives"] = generated
        lods.append(entry)
    return {
        "version": 1,
        "gltf_version": GLTF_VERSION,
        "up_axis": GLTF_UP_AXIS,
        "coordinate_system": GLTF_COORDINATE_SYSTEM,
        "source_vertices": source_vertices,
        "source_triangles": source_triangles,
        "lods": lods,
    }


def _safe_fps(value: Any, default: float = 30.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        number = default
    return max(1.0, min(120.0, number)) if math.isfinite(number) else default


def bake_vat_data(
    data_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    *,
    animation_index: int = 0,
    fps: float = 30.0,
    max_frames: int = 256,
    max_vertices: int = 65536,
    static_identity_pose: bool = True,
) -> Dict[str, Any]:
    """Bake a bounded frame-major VAT position atlas in normalized float space.

    Static assets take the identity-pose fast path.  For animated assets we
    sample translation channels when available, while retaining bind-pose
    vertices for unsupported skin/morph channels and recording a warning.
    """
    _raw, doc, blob = _load_glb_parts(data_or_path)
    primitives = extract_mesh_primitives(data_or_path)
    vertices: List[Tuple[float, float, float]] = [point for p in primitives for point in p["positions"]]
    if not vertices:
        raise ValueError("VAT requires at least one vertex")
    try:
        vertex_cap = max(1, min(MAX_VERTICES, int(max_vertices)))
    except (TypeError, ValueError, OverflowError):
        vertex_cap = 65536
    if len(vertices) > vertex_cap:
        raise ValueError("VAT vertex budget exceeded")
    safe_fps = _safe_fps(fps)
    try:
        frame_cap = max(1, min(1024, int(max_frames)))
    except (TypeError, ValueError, OverflowError):
        frame_cap = 256
    animations = doc.get("animations", [])
    warnings: List[str] = []
    duration = 0.0
    clip_name = "static_identity_pose"
    if animations:
        if not _is_strict_int(animation_index) or animation_index < 0 or animation_index >= len(animations):
            raise ValueError("animation_index out of range")
        animation = animations[animation_index]
        clip_name = str(animation.get("name") or f"clip_{animation_index}")[:128]
        for sampler in animation.get("samplers", []):
            if isinstance(sampler, dict) and _is_strict_int(sampler.get("input")):
                times = _extract_accessor_values(doc, blob, sampler["input"], expected_type="SCALAR", max_count=MAX_ANIM_KEYFRAMES)
                if times:
                    duration = max(duration, float(times[-1][0]))
        frame_count = max(1, min(frame_cap, int(math.floor(duration * safe_fps + 0.5)) + 1))
    else:
        frame_count = 1
        if not static_identity_pose:
            warnings.append("asset has no animations, emitted bind pose")
    if len(vertices) * frame_count > 4_194_304:
        frame_count = max(1, 4_194_304 // len(vertices))
        warnings.append("frame count reduced to VAT texel budget")

    # Build a single translation-channel lookup. Full joint skinning remains in
    # the engine path, while this deterministic fallback is safe and useful for
    # static statues and simple transform clips.
    translations: Dict[int, Tuple[List[float], List[Tuple[float, ...]]]] = {}
    if animations:
        channels = animations[animation_index].get("channels", [])
        if not isinstance(channels, list):
            raise ValueError("animation.channels must be a list")
        for channel in channels:
            if not isinstance(channel, dict):
                continue
            target = channel.get("target", {})
            sampler_index = channel.get("sampler")
            if not isinstance(target, dict) or target.get("path") != "translation" or not _is_strict_int(sampler_index):
                continue
            sampler_list = animations[animation_index].get("samplers", [])
            if sampler_index < 0 or sampler_index >= len(sampler_list):
                continue
            sampler = sampler_list[sampler_index]
            if not isinstance(sampler, dict) or not _is_strict_int(sampler.get("input")) or not _is_strict_int(sampler.get("output")):
                continue
            try:
                times = [row[0] for row in _extract_accessor_values(doc, blob, sampler["input"], expected_type="SCALAR", max_count=MAX_ANIM_KEYFRAMES)]
                values = _extract_accessor_values(doc, blob, sampler["output"], expected_type="VEC3", max_count=MAX_ANIM_KEYFRAMES)
            except (IndexError, ValueError):
                continue
            if not times or len(values) != len(times):
                continue
            node_index = target.get("node")
            if _is_strict_int(node_index):
                translations[node_index] = (times, values)
        if not translations:
            warnings.append("animation contains no supported translation channels, bind pose replicated")

    rows: List[List[Tuple[float, float, float]]] = []
    for frame in range(frame_count):
        t = min(duration, frame / safe_fps)
        offset = (0.0, 0.0, 0.0)
        if translations:
            times, values = next(iter(translations.values()))
            if times:
                if t <= times[0]:
                    offset = tuple(values[0])
                elif t >= times[-1]:
                    offset = tuple(values[-1])
                else:
                    for idx in range(1, len(times)):
                        if t <= times[idx]:
                            alpha = (t - times[idx - 1]) / max(1.0e-12, times[idx] - times[idx - 1])
                            offset = tuple(values[idx - 1][k] * (1.0 - alpha) + values[idx][k] * alpha for k in range(3))
                            break
        rows.append([(point[0] + offset[0], point[1] + offset[1], point[2] + offset[2]) for point in vertices])
    all_points = [point for row in rows for point in row]
    bounds_min = [min(point[k] for point in all_points) for k in range(3)]
    bounds_max = [max(point[k] for point in all_points) for k in range(3)]
    spans = [bounds_max[k] - bounds_min[k] for k in range(3)]
    if not all(math.isfinite(value) for value in spans):
        raise ValueError("VAT bounds span is non-finite")
    positions_norm: List[List[Tuple[float, float, float]]] = []
    for row in rows:
        normalized_row: List[Tuple[float, float, float]] = []
        for point in row:
            values: List[float] = []
            for k in range(3):
                if spans[k] <= 1.0e-12:
                    value = 0.0
                else:
                    numerator = point[k] - bounds_min[k]
                    if not math.isfinite(numerator):
                        raise ValueError("VAT position normalization overflow")
                    value = numerator / spans[k]
                if not math.isfinite(value):
                    raise ValueError("VAT position normalization produced non-finite output")
                values.append(value)
            normalized_row.append(tuple(values))
        positions_norm.append(normalized_row)
    return {
        "version": 1,
        "up_axis": GLTF_UP_AXIS,
        "coordinate_system": GLTF_COORDINATE_SYSTEM,
        "clip_name": clip_name,
        "mode": "transform_translation" if translations else "static_identity_pose",
        "animation_types": ["translation"] if translations else [],
        "skinning_evaluated": False,
        "morph_targets": sum(
            len(primitive.get("targets", []))
            for mesh in doc.get("meshes", [])
            if isinstance(mesh, dict)
            for primitive in mesh.get("primitives", [])
            if isinstance(primitive, dict) and isinstance(primitive.get("targets", []), list)
        ),
        "animation_index": animation_index if animations else None,
        "fps": safe_fps,
        "duration_ms": int(round(duration * 1000.0)),
        "frame_count": frame_count,
        "vertex_count": len(vertices),
        "texture_width": len(vertices),
        "texture_height": frame_count,
        "pixel_format": "R32G32B32_FLOAT",
        "layout": {"row_order": "frame-major", "texels_per_vertex": 1, "static_identity_pose": not bool(animations)},
        "bounds_min": bounds_min,
        "bounds_max": bounds_max,
        "positions_norm": positions_norm,
        "warnings": warnings,
    }


def build_vat_export_manifest(
    data_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    *,
    source_name: str = "model",
    instance_count: int = 1,
    fps: float = 30.0,
    max_frames: int = 256,
) -> Dict[str, Any]:
    """Return the shared d3d9_instancing-compatible VAT manifest."""
    _raw, doc, _blob = _load_glb_parts(data_or_path)
    summary = inspect_glb_bytes(_raw)
    try:
        instances = max(1, min(1_000_000, int(instance_count)))
    except (TypeError, ValueError, OverflowError):
        instances = 1
    vat = bake_vat_data(_raw, fps=fps, max_frames=max_frames, max_vertices=summary.vertices)
    high_poly = summary.vertices > 65535 or summary.triangles > 21845
    return {
        "version": 1,
        "up_axis": GLTF_UP_AXIS,
        "coordinate_system": GLTF_COORDINATE_SYSTEM,
        "source": _safe_stem(source_name),
        "geometry": {
            "mesh_count": len(doc.get("meshes", [])),
            "primitive_count": sum(len(m.get("primitives", [])) for m in doc.get("meshes", []) if isinstance(m, dict)),
            "vertex_count": summary.vertices,
            "triangle_count": summary.triangles,
            "bounds_min": list(summary.bounds_min),
            "bounds_max": list(summary.bounds_max),
        },
        "pbr_materials": extract_pbr_material_descriptors(_raw),
        "vat": {
            "supported": True,
            "high_poly": high_poly,
            "strategy": "vat" if high_poly else "skinned",
            "instance_count": instances,
            "vertex_count": summary.vertices,
            "triangle_count": summary.triangles,
            "fps": vat["fps"],
            "frame_count": vat["frame_count"],
            "texture_width": vat["texture_width"],
            "texture_height": vat["texture_height"],
            "pixel_format": vat["pixel_format"],
            "layout": vat["layout"],
            "clips": [{"name": vat["clip_name"], "duration_ms": vat["duration_ms"], "frame_count": vat["frame_count"], "start_frame": 0}],
        },
        "instancing": {"enabled": high_poly, "mode": "vat" if high_poly else "standard", "instance_count": instances},
    }


def generate_asset_qc_report(
    data_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    *,
    max_triangles: int = 50_000,
    max_bones: int = 72,
    max_materials: int = 32,
    max_textures: int = 32,
) -> Dict[str, Any]:
    """Run bounded import-time quality checks and return repair suggestions."""
    raw, doc, blob = _load_glb_parts(data_or_path)
    summary = inspect_glb_bytes(raw)
    checks: List[Dict[str, Any]] = []
    warnings: List[str] = []
    errors: List[str] = []
    def add_check(identifier: str, passed: bool, severity: str, message: str, value: Any, limit: Any = None) -> None:
        checks.append({"id": identifier, "passed": bool(passed), "severity": severity, "message": message, "value": value, "limit": limit})
        if not passed and severity == "fail":
            errors.append(message)
        elif not passed:
            warnings.append(message)
    add_check("triangle_budget", summary.triangles <= max(1, int(max_triangles)), "fail", "triangle budget exceeded", summary.triangles, max_triangles)
    add_check("bone_limit", summary.bones <= max(0, int(max_bones)), "fail", "bone count exceeds War3 runtime limit", summary.bones, max_bones)
    add_check("material_budget", summary.materials <= max(0, int(max_materials)), "warn", "material count exceeds recommended budget", summary.materials, max_materials)
    add_check("texture_budget", summary.embedded_textures <= max(0, int(max_textures)), "warn", "embedded texture count exceeds recommended budget", summary.embedded_textures, max_textures)
    degenerate = 0
    missing_uv = 0
    missing_normal = 0
    for mesh in doc.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            values = _primitive_values(doc, blob, primitive)
            attrs = primitive.get("attributes", {})
            missing_uv += int("TEXCOORD_0" not in attrs)
            missing_normal += int("NORMAL" not in attrs)
            pts, inds = values["positions"], values["indices"]
            for i in range(0, len(inds) - 2, 3):
                a, b, c = (pts[inds[i]], pts[inds[i + 1]], pts[inds[i + 2]])
                cross = ((b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
                         (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
                         (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
                if sum(v * v for v in cross) <= 1.0e-20:
                    degenerate += 1
    add_check("degenerate_triangles", degenerate == 0, "warn", "degenerate triangles detected, consider weld/cleanup", degenerate, 0)
    add_check("uv_attributes", missing_uv == 0, "warn", "one or more primitives have no TEXCOORD_0", missing_uv, 0)
    add_check("normal_attributes", missing_normal == 0, "warn", "one or more primitives have no NORMAL", missing_normal, 0)
    extents = [summary.bounds_max[k] - summary.bounds_min[k] for k in range(3)]
    max_extent = max(extents) if extents else 0.0
    add_check("finite_bounds", all(math.isfinite(v) for v in summary.bounds_min + summary.bounds_max) and math.isfinite(max_extent), "fail", "bounds contain NaN or infinity", summary.bounds_min + summary.bounds_max)
    if max_extent > 10000.0 or (summary.vertices and max_extent < 1.0e-4):
        warnings.append("scene scale is outside the recommended War3 range, consider applying unit normalization")
    texture_bytes = 0
    for image in doc.get("images", []):
        view_index = image.get("bufferView")
        if _is_strict_int(view_index) and 0 <= view_index < len(doc.get("bufferViews", [])):
            texture_bytes += int(doc["bufferViews"][view_index].get("byteLength", 0))
    passed = not errors
    return {
        "version": 1,
        "gltf_version": GLTF_VERSION,
        "up_axis": GLTF_UP_AXIS,
        "coordinate_system": GLTF_COORDINATE_SYSTEM,
        "passed": passed,
        "status": "fail" if errors else ("warn" if warnings else "pass"),
        "checks": checks,
        "metrics": {"vertices": summary.vertices, "triangles": summary.triangles, "bones": summary.bones, "skins": summary.skins, "materials": summary.materials, "embedded_textures": summary.embedded_textures, "degenerate_triangles": degenerate, "texture_bytes_estimate": texture_bytes, "max_extent": max_extent},
        "warnings": warnings,
        "errors": errors,
        "repair_suggestions": (["reduce mesh density or enable generated LODs"] if summary.triangles > max_triangles else []) + (["merge or remove bones above 72"] if summary.bones > max_bones else []) + (["recompute normals and UVs"] if (missing_uv or missing_normal) else []) + (["remove zero-area triangles"] if degenerate else []),
    }


def _x64_glb_layout_checks(data: bytes) -> Dict[str, bool]:
    """Return inexpensive GLB container checks used by the x64 report."""
    checks = {
        "gltf_header": len(data) >= 12 and data[:4] == b"glTF",
        "version_2": False,
        "declared_length": False,
        "file_alignment": len(data) % 4 == 0,
        "chunk_alignment": False,
        "chunk_bounds": False,
        "json_chunk_first": False,
    }
    if not checks["gltf_header"] or len(data) < 12:
        return checks
    try:
        version, declared_length = struct.unpack_from("<II", data, 4)
    except struct.error:
        return checks
    checks["version_2"] = version == 2
    checks["declared_length"] = declared_length == len(data)
    if not checks["declared_length"]:
        return checks
    pos = 12
    first = True
    all_aligned = True
    all_bounded = True
    first_json = False
    while pos < declared_length:
        if pos + 8 > declared_length:
            all_bounded = False
            break
        chunk_length, chunk_type = struct.unpack_from("<II", data, pos)
        pos += 8
        if chunk_length % 4:
            all_aligned = False
        if chunk_length > declared_length - pos:
            all_bounded = False
            break
        if first:
            first_json = chunk_type == 0x4E4F534A
            first = False
        pos += chunk_length
    checks["chunk_alignment"] = all_aligned and pos == declared_length
    checks["chunk_bounds"] = all_bounded and pos == declared_length
    checks["json_chunk_first"] = first_json
    return checks


def validate_for_x64_renderer(
    glb_path: Union[os.PathLike[str], str],
    *,
    max_bones: int = 72,
    grounding_offset: Optional[float] = None,
    grounding_tolerance: float = 1.0e-4,
) -> Dict[str, Any]:
    """Validate a GLB against the renderer_x64 vertex and grounding contract.

    Container failures are returned as a report so import UIs can display all
    actionable errors without having to catch a parser exception.  A valid GLB
    still has to provide normals, tangents, UVs, and normalized skin weights
    whenever skinning attributes are present.
    """
    path_text = str(glb_path)
    checks: List[Dict[str, Any]] = []
    check_map: Dict[str, Dict[str, Any]] = {}
    warnings: List[str] = []
    errors: List[str] = []

    def add_check(identifier: str, passed: bool, severity: str, message: str, value: Any = None) -> None:
        item = {
            "id": identifier,
            "passed": bool(passed),
            "severity": severity,
            "message": message,
            "value": value,
        }
        checks.append(item)
        check_map[identifier] = item
        if not passed:
            if severity == "fail":
                errors.append(message)
            else:
                warnings.append(message)

    try:
        raw = _read_bounded_file(glb_path)
    except (OSError, TypeError, ValueError) as exc:
        message = f"unable to read GLB: {exc}"
        add_check("readable", False, "fail", message)
        return {
            "version": 2,
            "valid": False,
            "passed": False,
            "status": "fail",
            "path": path_text,
            "checks": checks,
            "check_map": check_map,
            "metrics": {},
            "summary": None,
            "grounding_offset": None,
            "grounding": None,
            "warnings": warnings,
            "errors": errors,
            "repair_suggestions": ["export a self-contained glTF 2.0 binary (.glb)"],
        }

    layout = _x64_glb_layout_checks(raw)
    add_check("gltf_header", layout["gltf_header"], "fail", "GLB magic header is missing", layout["gltf_header"])
    add_check("version_2", layout["version_2"], "fail", "GLB container version must be 2", layout["version_2"])
    add_check("declared_length", layout["declared_length"], "fail", "GLB declared length does not match the file", layout["declared_length"])
    add_check("file_alignment", layout["file_alignment"], "fail", "GLB file length is not 4-byte aligned", layout["file_alignment"])
    add_check("chunk_alignment", layout["chunk_alignment"], "fail", "GLB chunk lengths are not 4-byte aligned", layout["chunk_alignment"])
    add_check("chunk_bounds", layout["chunk_bounds"], "fail", "GLB chunk bounds are invalid", layout["chunk_bounds"])
    add_check("json_chunk_first", layout["json_chunk_first"], "fail", "the first GLB chunk must be JSON", layout["json_chunk_first"])
    if errors:
        return {
            "version": 2,
            "valid": False,
            "passed": False,
            "status": "fail",
            "path": path_text,
            "checks": checks,
            "check_map": check_map,
            "metrics": {"bytes": len(raw)},
            "summary": None,
            "grounding_offset": None,
            "grounding": None,
            "warnings": warnings,
            "errors": errors,
            "repair_suggestions": ["repair GLB header and 4-byte chunk padding"],
        }

    try:
        summary = inspect_glb_bytes(raw)
        doc, blob = _chunks(raw)
    except (AttributeError, ValueError, TypeError, KeyError, IndexError, OverflowError, struct.error, RecursionError) as exc:
        add_check("gltf_document", False, "fail", f"invalid glTF 2.0 document: {exc}")
        return {
            "version": 2,
            "valid": False,
            "passed": False,
            "status": "fail",
            "path": path_text,
            "checks": checks,
            "check_map": check_map,
            "metrics": {"bytes": len(raw)},
            "summary": None,
            "grounding_offset": None,
            "grounding": None,
            "warnings": warnings,
            "errors": errors,
            "repair_suggestions": ["export a valid glTF 2.0 asset with an embedded BIN chunk"],
        }

    add_check("asset_version", doc.get("asset", {}).get("version") == "2.0", "fail", "glTF asset version must be 2.0", doc.get("asset", {}).get("version"))
    primitive_count = 0
    missing_normals = 0
    missing_tangents = 0
    missing_uvs = 0
    weight_sets = 0
    invalid_weight_vertices = 0
    primitive_errors = 0
    for mesh in doc.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            primitive_count += 1
            attrs = primitive.get("attributes", {})
            position_index = attrs.get("POSITION") if isinstance(attrs, dict) else None
            try:
                position_count = int(doc["accessors"][position_index].get("count", 0))
            except (IndexError, KeyError, TypeError, ValueError):
                position_count = 0

            def attribute_available(name: str, expected_type: str) -> bool:
                index = attrs.get(name) if isinstance(attrs, dict) else None
                if not _is_strict_int(index):
                    return False
                try:
                    values = _extract_accessor_values(
                        doc, blob, index, expected_type=expected_type, max_count=position_count,
                    )
                except (IndexError, KeyError, TypeError, ValueError, struct.error):
                    return False
                return len(values) == position_count

            if not attribute_available("NORMAL", "VEC3"):
                missing_normals += 1
            if not attribute_available("TANGENT", "VEC4"):
                missing_tangents += 1
            if not attribute_available("TEXCOORD_0", "VEC2"):
                missing_uvs += 1

            joint_index = attrs.get("JOINTS_0") if isinstance(attrs, dict) else None
            weight_index = attrs.get("WEIGHTS_0") if isinstance(attrs, dict) else None
            if (joint_index is None) != (weight_index is None):
                primitive_errors += 1
                invalid_weight_vertices += max(1, position_count)
            elif joint_index is not None and weight_index is not None:
                weight_sets += 1
                try:
                    joints = _extract_accessor_values(doc, blob, joint_index, expected_type="VEC4", max_count=position_count)
                    weights = _extract_accessor_values(doc, blob, weight_index, expected_type="VEC4", max_count=position_count)
                    if len(joints) != position_count or len(weights) != position_count:
                        raise ValueError("skinning accessor count does not match POSITION")
                    for values in weights:
                        total = sum(values)
                        if (not all(math.isfinite(value) and -1.0e-6 <= value <= 1.0 + 1.0e-6 for value in values)
                                or not math.isfinite(total) or abs(total - 1.0) > 5.0e-3):
                            invalid_weight_vertices += 1
                except (IndexError, KeyError, TypeError, ValueError, struct.error):
                    invalid_weight_vertices += max(1, position_count)

    add_check("normal_attributes", missing_normals == 0, "fail", "one or more primitives have no valid NORMAL attribute", missing_normals)
    add_check("tangent_attributes", missing_tangents == 0, "fail", "one or more primitives have no valid TANGENT attribute", missing_tangents)
    add_check("uv_attributes", missing_uvs == 0, "fail", "one or more primitives have no valid TEXCOORD_0 attribute", missing_uvs)
    add_check("geometry_presence", primitive_count > 0 and summary.vertices > 0, "fail", "GLB must contain at least one non-empty mesh primitive", primitive_count)
    add_check("skin_weights_normalized", invalid_weight_vertices == 0, "fail", "skinning weights must be finite, non-negative, and sum to one", invalid_weight_vertices)
    try:
        bone_limit = max(0, int(max_bones))
    except (TypeError, ValueError, OverflowError):
        bone_limit = 72
    add_check("bone_limit", summary.bones <= bone_limit, "fail", "bone count exceeds renderer_x64 limit", summary.bones)

    # glTF 2.0 is right-handed with +Y up.  Keep source coordinates intact and
    # ground against the source Y axis instead of treating Z as vertical.
    source_min_y = float(summary.bounds_min[1]) if summary.bounds_min else 0.0
    source_min_z = float(summary.bounds_min[2]) if summary.bounds_min else 0.0
    tolerance: Optional[float] = None
    try:
        tolerance = float(grounding_tolerance)
        if not math.isfinite(tolerance) or tolerance < 0.0:
            raise ValueError
        requested_offset = -source_min_y if grounding_offset is None else float(grounding_offset)
        if not math.isfinite(requested_offset):
            raise ValueError
        grounded_min_y = source_min_y + requested_offset
        grounded = abs(grounded_min_y) <= tolerance
    except (TypeError, ValueError, OverflowError):
        tolerance = None
        requested_offset = None
        grounded_min_y = None
        grounded = False
    add_check("grounding_offset", grounded, "fail", "grounding offset must place the model base on glTF +Y=0", requested_offset)
    if primitive_errors:
        add_check("skinning_attributes", False, "fail", "JOINTS_0 and WEIGHTS_0 must be supplied together", primitive_errors)

    metrics = {
        "bytes": len(raw),
        "meshes": summary.meshes,
        "primitives": primitive_count,
        "vertices": summary.vertices,
        "triangles": summary.triangles,
        "bones": summary.bones,
        "weight_sets": weight_sets,
        "invalid_weight_vertices": invalid_weight_vertices,
        "missing_normals": missing_normals,
        "missing_tangents": missing_tangents,
        "missing_uvs": missing_uvs,
        "bounds_min": list(summary.bounds_min),
        "bounds_max": list(summary.bounds_max),
        "grounded_min_y": grounded_min_y,
        "grounded_min_z": grounded_min_y,
    }
    passed = not errors
    return {
        "version": 2,
        "valid": passed,
        "passed": passed,
        "status": "fail" if errors else ("warn" if warnings else "pass"),
        "path": path_text,
        "checks": checks,
        "check_map": check_map,
        "metrics": metrics,
        "summary": asdict(summary),
        "grounding_offset": requested_offset,
        "grounding": {
            "source_up_axis": GLTF_UP_AXIS,
            "source_min_y": source_min_y,
            "source_min_z": source_min_z,
            "offset": requested_offset,
            "grounded_min_y": grounded_min_y,
            "grounded_min_z": grounded_min_y,
            "tolerance": tolerance,
        },
        "warnings": warnings,
        "errors": errors,
        "repair_suggestions": (
            (["add NORMAL, TANGENT, and TEXCOORD_0 vertex attributes"] if missing_normals or missing_tangents or missing_uvs else [])
            + (["normalize each JOINTS_0/WEIGHTS_0 influence tuple"] if invalid_weight_vertices else [])
            + (["apply the reported grounding_offset before registration"] if not grounded else [])
        ),
    }


def register_glb_in_override_json(
    override_json_path: Union[os.PathLike[str], str],
    rawcode: str,
    glb_rel_path: str,
    category: str = "units",
    *,
    asset_root: Optional[Union[os.PathLike[str], str]] = None,
    merge: bool = True,
    **fields: Any,
) -> Dict[str, Any]:
    """Register a GLB in the v2 override document using atomic persistence.

    ``path`` is the Studio bridge spelling.  ``glb_path`` is emitted as an
    additive alias for the native renderer registry, whose v2 loader uses that
    name.  Existing tuning fields are retained when ``merge`` is true.
    """
    from .renderer_x64_bridge import AssetOverrideModel

    destination = Path(override_json_path)
    if not isinstance(glb_rel_path, str) or not glb_rel_path.strip() or "\x00" in glb_rel_path:
        raise ValueError("glb_rel_path must be a non-empty string without NUL bytes")
    root = Path(asset_root) if asset_root is not None else destination.parent
    if category not in AssetOverrideModel.CATEGORIES:
        raise ValueError(f"unknown override category: {category}")
    if destination.is_file():
        model = AssetOverrideModel(destination, asset_root=root)
        try:
            model.load()
        except ValueError:
            # The native x64 registry historically used ``glb_path`` while
            # the Studio bridge required ``path``.  Normalize that legacy
            # spelling in memory before handing the document to the bridge's
            # validator, preserving the original alias on save.
            with destination.open("r", encoding="utf-8") as handle:
                legacy_document = json.load(handle)
            if not isinstance(legacy_document, dict):
                raise
            for legacy_category in ("units", "doodads", "terrain_tiles"):
                entries = legacy_document.get(legacy_category)
                if not isinstance(entries, dict):
                    continue
                for legacy_entry in entries.values():
                    if isinstance(legacy_entry, dict) and "path" not in legacy_entry and isinstance(legacy_entry.get("glb_path"), str):
                        legacy_entry["path"] = legacy_entry["glb_path"]
            model = AssetOverrideModel(destination, asset_root=root, data=legacy_document)
    else:
        model = AssetOverrideModel(destination, asset_root=root)

    existing = model.data.setdefault(category, {}).get(rawcode, {})
    entry: Dict[str, Any] = dict(existing) if merge and isinstance(existing, dict) else {}
    nested_fields = fields.pop("override", None)
    entry_fields = fields.pop("entry", None)
    if nested_fields is not None and entry_fields is not None:
        raise TypeError("pass only one of override or entry")
    if nested_fields is None:
        nested_fields = entry_fields
    if nested_fields is not None:
        if not isinstance(nested_fields, dict):
            raise TypeError("override or entry must be a mapping")
        entry.update(nested_fields)
    entry.update(fields)
    entry["path"] = glb_rel_path
    entry["glb_path"] = glb_rel_path
    clean = model.set_override(category, rawcode, entry)
    clean["glb_path"] = clean["path"]
    model.data[category][rawcode] = clean
    saved = model.save()
    return {
        "version": 2,
        "category": category,
        "rawcode": rawcode,
        "entry": dict(clean),
        "glb_rel_path": clean["path"],
        "path": saved,
        "override_json": saved,
    }


# Short additive aliases used by tooling integrations.
generate_lods = generate_mesh_lods
build_vat_manifest = build_vat_export_manifest
quality_check_asset = generate_asset_qc_report
bake_vat_animation = bake_vat_data


def import_glb_to_project(
    data_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    project: Union[os.PathLike[str], str],
    *,
    generate_lods: bool = False,
    include_vat: bool = False,
    include_qc: bool = False,
) -> Dict[str, Any]:
    if _is_bytes_like(data_or_path):
        data = bytes(data_or_path)
    else:
        data = _read_bounded_file(data_or_path)
    summary = inspect_glb_bytes(data)
    stem = _safe_stem(data_or_path)
    project_root = Path(project).resolve()
    out_dir = (project_root / "assets" / "models").resolve()
    if not out_dir.is_relative_to(project_root):
        raise ValueError("unsafe output path escapes project directory")
    out_dir.mkdir(parents=True, exist_ok=True)
    glb_path = (out_dir / f"{stem}.glb").resolve()
    meta_path = (out_dir / f"{stem}.glb.meta.json").resolve()
    if glb_path.parent != out_dir or meta_path.parent != out_dir:
        raise ValueError("unsafe output path")
    glb_path.write_bytes(data)
    manifest = {
        "source": glb_path.name,
        "gltf_version": GLTF_VERSION,
        "up_axis": GLTF_UP_AXIS,
        "coordinate_system": GLTF_COORDINATE_SYSTEM,
        "summary": asdict(summary),
        "pbr_materials": extract_pbr_material_descriptors(data),
    }
    if generate_lods:
        lod_manifest = generate_mesh_lods(data)
        lod_path = out_dir / f"{stem}.lods.json"
        lod_path.write_text(json.dumps(lod_manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        manifest["lods"] = {"file": lod_path.name, "levels": [{key: value for key, value in level.items() if key != "primitives"} for level in lod_manifest["lods"]]}
    if include_vat:
        vat_manifest = build_vat_export_manifest(data, source_name=stem)
        vat_bake = bake_vat_data(data)
        vat_manifest["bake"] = vat_bake
        vat_path = out_dir / f"{stem}.vat.json"
        vat_path.write_text(json.dumps(vat_manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        manifest["vat_manifest"] = {"file": vat_path.name, "layout": vat_manifest["vat"]}
    if include_qc:
        qc_report = generate_asset_qc_report(data)
        qc_path = out_dir / f"{stem}.qc.json"
        qc_path.write_text(json.dumps(qc_report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        manifest["qc_report"] = qc_report
    meta_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return manifest


__all__ = [
    "GlbModelSummary",
    "GLTF_COORDINATE_SYSTEM",
    "GLTF_UP_AXIS",
    "GLTF_VERSION",
    "MAX_ANIM_KEYFRAMES",
    "MAX_ANIM_SEC",
    "MAX_BONES",
    "MAX_BYTES",
    "MAX_INDICES",
    "MAX_OBJECTS",
    "MAX_VERTICES",
    "PBR_PHYSICAL_MAX",
    "PBR_PHYSICAL_MIN",
    "bake_vat_data",
    "bake_vat_animation",
    "build_vat_export_manifest",
    "build_vat_manifest",
    "extract_mesh_primitives",
    "extract_pbr_material_descriptors",
    "generate_asset_qc_report",
    "generate_lods",
    "generate_mesh_lods",
    "import_glb_to_project",
    "inspect_glb_bytes",
    "inspect_glb_file",
    "quality_check_asset",
    "register_glb_in_override_json",
    "validate_for_x64_renderer",
]
