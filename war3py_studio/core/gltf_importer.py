"""M3-01: Dependency-free glTF 2.0 (.glb) skeletal/material inspector and Studio project importer."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
import re
import struct
from typing import Any, Dict, List, Tuple, Union
from urllib.parse import unquote

MAX_BYTES = 64 * 1024 * 1024
MAX_OBJECTS = 4096
MAX_VERTICES = 1_000_000
MAX_INDICES = 6_000_000
MAX_ANIM_KEYFRAMES = 500_000
MAX_ANIM_SEC = 100_000.0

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


def _chunks(data: bytes) -> Tuple[Dict[str, Any], bytes]:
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
        doc = json.loads(js_str)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"invalid GLB JSON: {exc}") from exc
    if not isinstance(doc, dict):
        raise ValueError("GLB JSON root must be an object")
    asset = doc.get("asset")
    if not isinstance(asset, dict) or asset.get("version") != "2.0":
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
    if isinstance(name_or_path, (bytes, bytearray)):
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
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"GLB path is not a regular file: {p}")
    with p.open("rb") as fp:
        data = fp.read(MAX_BYTES + 1)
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
        if isinstance(data_or_path, (bytes, bytearray)):
            raw = bytes(data_or_path)
        else:
            raw = _read_bounded_file(data_or_path)
        # Reuse the strict structural validator before reading material bindings.
        inspect_glb_bytes(raw)
        doc, _blob = _chunks(raw)

    if not isinstance(doc, dict):
        raise ValueError("glTF document must be an object")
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
        metallic_factor = _finite_clamped(pbr.get("metallicFactor", 1.0), 1.0, 0.0, 1.0)
        roughness_factor = _finite_clamped(pbr.get("roughnessFactor", 1.0), 1.0, 0.0, 1.0)
        normal_scale = _finite_clamped(
            normal.get("scale", 1.0) if isinstance(normal, dict) else 1.0,
            1.0,
            0.0,
            4.0,
        )

        descriptors.append({
            "index": material_index,
            "name": name,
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


def inspect_glb_bytes(data: bytes) -> GlbModelSummary:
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

            idx_i = prim.get("indices")
            if idx_i is not None:
                if not _is_strict_int(idx_i) or idx_i < 0 or idx_i >= len(accessors):
                    raise ValueError("primitive indices accessor out of range")
                iacc = accessors[idx_i]
                ictype = iacc.get("componentType")
                if iacc.get("type") != "SCALAR" or not _is_strict_int(ictype) or ictype not in _INDEX_FMT:
                    raise ValueError("indices accessor must be unsigned integer SCALAR")
                icount = _req_nonneg_int(iacc.get("count", 0), "indices.count")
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


def inspect_glb_file(path: Union[os.PathLike[str], str]) -> GlbModelSummary:
    return inspect_glb_bytes(_read_bounded_file(path))


def import_glb_to_project(
    data_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    project: Union[os.PathLike[str], str],
) -> Dict[str, Any]:
    if isinstance(data_or_path, (bytes, bytearray)):
        data = bytes(data_or_path)
    else:
        data = _read_bounded_file(data_or_path)
    summary = inspect_glb_bytes(data)
    stem = _safe_stem(data_or_path)
    out_dir = (Path(project) / "assets" / "models").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    glb_path = (out_dir / f"{stem}.glb").resolve()
    meta_path = (out_dir / f"{stem}.glb.meta.json").resolve()
    if glb_path.parent != out_dir or meta_path.parent != out_dir:
        raise ValueError("unsafe output path")
    glb_path.write_bytes(data)
    manifest = {
        "source": glb_path.name,
        "summary": asdict(summary),
        "pbr_materials": extract_pbr_material_descriptors(data),
    }
    meta_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return manifest
