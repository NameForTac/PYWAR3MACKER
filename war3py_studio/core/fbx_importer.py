"""Wave 3B: 100% MIT pure-Python stdlib FBX (Binary v7.1-v7.7 + ASCII) -> glTF 2.0 (.glb) converter & VAT preflight.

Zero external native dependencies, zero GPL/LGPL, zero Autodesk SDK licensing risk.
Outputs self-contained glTF 2.0 binary (.glb) validated by both `gltf_importer.inspect_glb_bytes()`
and 32-bit `mmr_engine.dll` (`mmr_mdx_parse_memory` / `mmr_mdx_eval_pose_blend` / `mmr_engine_bake_glb_vat_archetype`).
"""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union
import zlib

from . import gltf_importer

extract_pbr_material_descriptors = gltf_importer.extract_pbr_material_descriptors

FBX_BINARY_MAGIC = b"Kaydara FBX Binary  \x00\x1a\x00"
FBX_TICK_PER_SEC = 46_186_158_000.0

# Hard security / DoS bounds
MAX_FBX_BYTES = 64 * 1024 * 1024
MAX_DECOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_FBX_NODES = 120_000
MAX_FBX_DEPTH = 64
MAX_VERTICES = gltf_importer.MAX_VERTICES
MAX_INDICES = gltf_importer.MAX_INDICES
MAX_BONES = 512
RENDERER_X64_MAX_JOINTS = 128
RENDERER_X64_MAX_UV_CHANNELS = 4
MAX_ANIM_KEYFRAMES = gltf_importer.MAX_ANIM_KEYFRAMES
MAX_EMBEDDED_IMAGES = 128
MAX_SINGLE_IMAGE_BYTES = 16 * 1024 * 1024

_WIN_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}

_REPARSE_POINT_ATTR = 0x0400  # Windows FILE_ATTRIBUTE_REPARSE_POINT (symlink / NTFS junction)


@dataclass
class FbxNode:
    name: str
    props: List[Any] = field(default_factory=list)
    children: List["FbxNode"] = field(default_factory=list)

    def find_first(self, name: str) -> Optional["FbxNode"]:
        for ch in self.children:
            if ch.name == name:
                return ch
        return None

    def find_all(self, name: str) -> List["FbxNode"]:
        return [ch for ch in self.children if ch.name == name]


@dataclass
class FbxConversionReport:
    fbx_format: str = "binary"
    fbx_version: int = 0
    meshes: int = 0
    primitives: int = 0
    vertices: int = 0
    triangles: int = 0
    bones: int = 0
    skins: int = 0
    materials: int = 0
    embedded_textures: int = 0
    animations: List[Dict[str, Any]] = field(default_factory=list)
    coord_normalization: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


@dataclass
class FbxQcReport:
    passed: bool = False
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Path & Security Guards (no UNC, no '..', no symlinks/NTFS junctions, no reserved device names)
# ---------------------------------------------------------------------------

def _is_reparse_point(p: Path) -> bool:
    try:
        if p.is_symlink():
            return True
        st = os.lstat(p)
        attrs = getattr(st, "st_file_attributes", 0)
        return bool(attrs & _REPARSE_POINT_ATTR)
    except OSError:
        return False


def validate_safe_fs_path(path: Union[os.PathLike[str], str], *, must_exist: bool = False) -> Path:
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("empty file path rejected")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw):
        raise ValueError("control character in path rejected")
    if raw.startswith(("\\\\", "//")):
        raise ValueError(f"UNC or device path rejected: {raw!r}")
    norm_parts = re.split(r"[/\\]+", raw)
    for idx, seg in enumerate(norm_parts):
        if not seg:
            continue
        if idx == 0 and len(seg) == 2 and seg[1] == ":" and seg[0].isalpha():
            continue
        if seg == ".." or seg.strip(" .") == "..":
            raise ValueError(f"path traversal ('..') rejected: {raw!r}")
        base = seg.split(".", 1)[0].strip(" .").upper()
        if base in _WIN_RESERVED:
            raise ValueError(f"Windows reserved device name rejected: {raw!r}")

    p = Path(raw)
    # Check existing components along the path for symlinks or NTFS junctions
    cur = p
    checked = 0
    while checked < 64:
        checked += 1
        if cur.exists() or cur.is_symlink():
            if _is_reparse_point(cur):
                raise ValueError(f"symlink or NTFS junction rejected: {cur}")
        parent = cur.parent
        if parent == cur:
            break
        cur = parent

    if must_exist and not p.is_file():
        raise ValueError(f"FBX file does not exist or is not a regular file: {p}")
    return p


def _read_bounded_fbx_file(path: Union[os.PathLike[str], str]) -> bytes:
    p = validate_safe_fs_path(path, must_exist=True)
    with p.open("rb") as fp:
        data = fp.read(MAX_FBX_BYTES + 1)
    if len(data) > MAX_FBX_BYTES:
        raise ValueError(f"FBX file exceeds {MAX_FBX_BYTES // (1024 * 1024)} MiB hard limit")
    if not data:
        raise ValueError("FBX file is empty")
    return data


# ---------------------------------------------------------------------------
# Kaydara FBX Binary Parser (v7.1-v7.7, 32-bit & 64-bit headers, bounded zlib)
# ---------------------------------------------------------------------------

_ARRAY_ITEM_INFO: Dict[str, Tuple[int, str]] = {
    "f": (4, "f"),
    "d": (8, "d"),
    "l": (8, "q"),
    "i": (4, "i"),
    "b": (1, "?"),
    "c": (1, "B"),
}


class _BinaryFbxParser:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.n = len(data)
        self.version = 0
        self.is_64 = False
        self.decompressed_total = 0
        self.node_count = 0

    def parse(self) -> Tuple[int, List[FbxNode]]:
        if self.n < 27 or self.data[:23] != FBX_BINARY_MAGIC:
            raise ValueError("invalid FBX binary magic")
        self.version = struct.unpack_from("<I", self.data, 23)[0]
        if self.version < 7000 or self.version > 9999:
            raise ValueError(f"unsupported FBX binary version: {self.version}")
        self.is_64 = self.version >= 7500
        pos = 27
        roots: List[FbxNode] = []
        while pos < self.n:
            node, pos = self._read_node(pos, 0, self.n)
            if node is None:
                break
            roots.append(node)
        if pos != self.n:
            raise ValueError("trailing bytes after FBX root sentinel")
        return self.version, roots

    def _decompress_bounded(self, raw_comp: bytes, expected_len: int) -> bytes:
        if expected_len < 0 or expected_len > MAX_DECOMPRESSED_BYTES:
            raise ValueError("FBX compressed array uncompressed size exceeds safety cap")
        if self.decompressed_total + expected_len > MAX_DECOMPRESSED_BYTES:
            raise ValueError("cumulative FBX decompression budget (128 MiB) exceeded")
        dobj = zlib.decompressobj()
        try:
            out = dobj.decompress(raw_comp, expected_len + 1)
            if len(out) <= expected_len:
                out += dobj.flush(expected_len + 1 - len(out))
        except zlib.error as exc:
            raise ValueError(f"corrupt zlib stream in FBX array: {exc}") from exc
        if len(out) != expected_len or dobj.unconsumed_tail:
            raise ValueError(f"FBX zlib array size mismatch or bomb detected (expected {expected_len}, got {len(out)})")
        self.decompressed_total += len(out)
        return out

    def _read_prop(self, pos: int, limit: int) -> Tuple[Any, int]:
        if pos >= limit:
            raise ValueError("truncated FBX property type")
        tc = chr(self.data[pos])
        pos += 1
        if tc == "Y":
            if pos + 2 > limit:
                raise ValueError("truncated FBX int16")
            return struct.unpack_from("<h", self.data, pos)[0], pos + 2
        if tc == "C":
            if pos + 1 > limit:
                raise ValueError("truncated FBX bool")
            return bool(self.data[pos] & 1), pos + 1
        if tc == "I":
            if pos + 4 > limit:
                raise ValueError("truncated FBX int32")
            return struct.unpack_from("<i", self.data, pos)[0], pos + 4
        if tc == "F":
            if pos + 4 > limit:
                raise ValueError("truncated FBX float32")
            return struct.unpack_from("<f", self.data, pos)[0], pos + 4
        if tc == "D":
            if pos + 8 > limit:
                raise ValueError("truncated FBX float64")
            return struct.unpack_from("<d", self.data, pos)[0], pos + 8
        if tc == "L":
            if pos + 8 > limit:
                raise ValueError("truncated FBX int64")
            return struct.unpack_from("<q", self.data, pos)[0], pos + 8
        if tc in ("S", "R"):
            if pos + 4 > limit:
                raise ValueError("truncated FBX string/raw length")
            slen = struct.unpack_from("<I", self.data, pos)[0]
            pos += 4
            if slen > limit - pos:
                raise ValueError("FBX string/raw payload exceeds record boundary")
            raw = self.data[pos : pos + slen]
            pos += slen
            if tc == "R":
                return raw, pos
            return raw.decode("utf-8", errors="replace"), pos
        if tc in _ARRAY_ITEM_INFO:
            if pos + 12 > limit:
                raise ValueError("truncated FBX array header")
            arr_len, encoding, comp_len = struct.unpack_from("<III", self.data, pos)
            pos += 12
            elem_size, fmt_ch = _ARRAY_ITEM_INFO[tc]
            if arr_len > MAX_DECOMPRESSED_BYTES // elem_size:
                raise ValueError("FBX array length exceeds safety cap")
            if comp_len > limit - pos:
                raise ValueError("FBX array compressed payload exceeds record boundary")
            raw_slice = self.data[pos : pos + comp_len]
            pos += comp_len
            expected_bytes = arr_len * elem_size
            if encoding == 0:
                if comp_len != expected_bytes:
                    raise ValueError("FBX raw array byte length mismatch")
                buf = raw_slice
            elif encoding == 1:
                buf = self._decompress_bounded(raw_slice, expected_bytes)
            else:
                raise ValueError(f"unsupported FBX array encoding: {encoding}")
            if arr_len == 0:
                return [], pos
            return list(struct.unpack(f"<{arr_len}{fmt_ch}", buf)), pos
        raise ValueError(f"unknown FBX binary property type: {tc!r}")

    def _read_node(self, pos: int, depth: int, parent_end: int) -> Tuple[Optional[FbxNode], int]:
        if depth > MAX_FBX_DEPTH:
            raise ValueError("FBX node nesting exceeds safety depth")
        hdr_size = 25 if self.is_64 else 13
        if pos + hdr_size > parent_end:
            raise ValueError("truncated FBX node header")
        if self.is_64:
            end_offset, num_props, prop_list_len, name_len = struct.unpack_from("<QQQB", self.data, pos)
        else:
            end_offset, num_props, prop_list_len, name_len = struct.unpack_from("<IIIB", self.data, pos)
        pos += hdr_size
        if end_offset == 0 and num_props == 0 and prop_list_len == 0 and name_len == 0:
            return None, pos
        if end_offset <= pos - hdr_size or end_offset > parent_end:
            raise ValueError(f"invalid FBX node end_offset={end_offset} (parent_end={parent_end})")
        if pos + name_len > end_offset:
            raise ValueError("FBX node name exceeds record boundary")
        name = self.data[pos : pos + name_len].decode("utf-8", errors="replace")
        pos += name_len
        if prop_list_len > end_offset - pos:
            raise ValueError("FBX property list exceeds record boundary")
        prop_end = pos + prop_list_len

        self.node_count += 1
        if self.node_count > MAX_FBX_NODES:
            raise ValueError("FBX node count exceeds safety cap")

        props: List[Any] = []
        for _ in range(num_props):
            val, pos = self._read_prop(pos, prop_end)
            props.append(val)
        pos = prop_end

        children: List[FbxNode] = []
        if pos < end_offset:
            sentinel_size = 25 if self.is_64 else 13
            while pos < end_offset:
                if end_offset - pos == sentinel_size and self.data[pos:end_offset] == b"\x00" * sentinel_size:
                    pos = end_offset
                    break
                child, pos = self._read_node(pos, depth + 1, end_offset)
                if child is None:
                    break
                children.append(child)
        return FbxNode(name=name, props=props, children=children), end_offset


# ---------------------------------------------------------------------------
# ASCII FBX Fallback Parser
# ---------------------------------------------------------------------------

_ASCII_TOK_RE = re.compile(
    r"""
    (?P<WS>[ \t\r\n]+)
    |(?P<COMMENT>;[^\r\n]*)
    |(?P<STRING>"(?:[^"\\]|\\.)*")
    |(?P<LBRACE>\{)
    |(?P<RBRACE>\})
    |(?P<COLON>:)
    |(?P<COMMA>,)
    |(?P<STAR>\*[0-9]+)
    |(?P<NUM>[-+]?(?:[0-9]+\.[0-9]*|\.[0-9]+|[0-9]+)(?:[eE][-+]?[0-9]+)?)
    |(?P<IDENT>[A-Za-z_][A-Za-z0-9_.\-|]*)
    """,
    re.VERBOSE,
)


class _AsciiFbxParser:
    def __init__(self, text: str) -> None:
        self.tokens: List[Tuple[str, str]] = []
        pos = 0
        n = len(text)
        while pos < n:
            m = _ASCII_TOK_RE.match(text, pos)
            if not m:
                raise ValueError(f"unexpected character in ASCII FBX near offset {pos}: {text[pos:pos+16]!r}")
            kind = m.lastgroup or ""
            pos = m.end()
            if kind in ("WS", "COMMENT"):
                continue
            self.tokens.append((kind, m.group(0)))
        self.i = 0
        self.count = len(self.tokens)
        self.node_count = 0

    def _peek(self) -> Optional[Tuple[str, str]]:
        return self.tokens[self.i] if self.i < self.count else None

    def _next(self) -> Tuple[str, str]:
        tok = self.tokens[self.i]
        self.i += 1
        return tok

    def parse(self) -> List[FbxNode]:
        roots: List[FbxNode] = []
        while self.i < self.count:
            roots.append(self._parse_node(0))
        return roots

    def _parse_value(self) -> Any:
        kind, val = self._next()
        if kind == "STRING":
            return val[1:-1]
        if kind == "NUM":
            if "." in val or "e" in val or "E" in val:
                return float(val)
            return int(val)
        if kind == "STAR":
            return int(val[1:])
        if kind == "IDENT":
            if val == "T":
                return True
            if val == "F":
                return False
            return val
        raise ValueError(f"unexpected token in ASCII FBX property: {kind}={val!r}")

    def _parse_node(self, depth: int) -> FbxNode:
        if depth > MAX_FBX_DEPTH:
            raise ValueError("ASCII FBX nesting exceeds safety depth")
        kind, name = self._next()
        if kind != "IDENT":
            raise ValueError(f"expected ASCII FBX node name, got {kind}={name!r}")
        colon = self._peek()
        if not colon or colon[0] != "COLON":
            raise ValueError(f"expected ':' after ASCII FBX node {name!r}")
        self._next()

        self.node_count += 1
        if self.node_count > MAX_FBX_NODES:
            raise ValueError("ASCII FBX node count exceeds safety cap")

        props: List[Any] = []
        while self.i < self.count:
            pk = self._peek()
            assert pk is not None
            if pk[0] in ("LBRACE", "RBRACE"):
                break
            if pk[0] == "IDENT" and self.i + 1 < self.count and self.tokens[self.i + 1][0] == "COLON":
                break
            props.append(self._parse_value())
            pk2 = self._peek()
            if pk2 and pk2[0] == "COMMA":
                self._next()
            else:
                break

        children: List[FbxNode] = []
        pk = self._peek()
        if pk and pk[0] == "LBRACE":
            self._next()
            while self.i < self.count:
                pk_in = self._peek()
                assert pk_in is not None
                if pk_in[0] == "RBRACE":
                    self._next()
                    break
                children.append(self._parse_node(depth + 1))

        # Collapse ASCII array pattern `NodeName: *N { a: v0, v1, ... }` into Binary-equivalent `[v0, v1, ...]`
        if len(props) == 1 and isinstance(props[0], int) and len(children) == 1 and children[0].name == "a":
            return FbxNode(name=name, props=[children[0].props], children=[])
        return FbxNode(name=name, props=props, children=children)


def parse_fbx_bytes(data: bytes) -> Tuple[str, int, List[FbxNode]]:
    if len(data) > MAX_FBX_BYTES:
        raise ValueError("FBX payload exceeds 64 MiB hard limit")
    if len(data) >= 23 and data[:23] == FBX_BINARY_MAGIC:
        ver, roots = _BinaryFbxParser(data).parse()
        return "binary", ver, roots
    # ASCII FBX fallback
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        try:
            text = data.decode("latin-1")
        except UnicodeDecodeError as exc:
            raise ValueError("unrecognized FBX data (neither Kaydara Binary nor valid ASCII)") from exc
    if "FBXHeaderExtension" not in text and "Objects:" not in text:
        raise ValueError("unrecognized FBX data (missing Kaydara Binary magic and ASCII FBX markers)")
    roots = _AsciiFbxParser(text).parse()
    ver = 0
    for r in roots:
        if r.name == "FBXHeaderExtension":
            vn = r.find_first("FBXVersion")
            if vn and vn.props and isinstance(vn.props[0], int):
                ver = int(vn.props[0])
    return "ascii", ver, roots


# ---------------------------------------------------------------------------
# 3D Math Helpers (Quaternion, Euler XYZ..ZYX, 4x4 Column-Major Matrices)
# ---------------------------------------------------------------------------

def _mat4_identity() -> List[float]:
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_mul(a: Sequence[float], b: Sequence[float]) -> List[float]:
    """Multiply two 4x4 column-major matrices: out = a @ b."""
    out = [0.0] * 16
    for col in range(4):
        b0, b1, b2, b3 = b[col * 4], b[col * 4 + 1], b[col * 4 + 2], b[col * 4 + 3]
        out[col * 4 + 0] = a[0] * b0 + a[4] * b1 + a[8] * b2 + a[12] * b3
        out[col * 4 + 1] = a[1] * b0 + a[5] * b1 + a[9] * b2 + a[13] * b3
        out[col * 4 + 2] = a[2] * b0 + a[6] * b1 + a[10] * b2 + a[14] * b3
        out[col * 4 + 3] = a[3] * b0 + a[7] * b1 + a[11] * b2 + a[15] * b3
    return out


def _mat4_inv(m: Sequence[float]) -> Optional[List[float]]:
    """Invert a 4x4 column-major matrix via Gauss-Jordan elimination."""
    # Build row-major 4x8 augmented matrix from column-major input
    aug = [
        [float(m[r + 4 * c]) for c in range(4)] + [1.0 if r == c else 0.0 for c in range(4)]
        for r in range(4)
    ]
    for col in range(4):
        piv = max(range(col, 4), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-12:
            return None
        if piv != col:
            aug[col], aug[piv] = aug[piv], aug[col]
        div = aug[col][col]
        for k in range(8):
            aug[col][k] /= div
        for r in range(4):
            if r != col:
                f = aug[r][col]
                if f != 0.0:
                    for k in range(8):
                        aug[r][k] -= f * aug[col][k]
    inv = [0.0] * 16
    for c in range(4):
        for r in range(4):
            val = aug[r][4 + c]
            if not math.isfinite(val):
                return None
            inv[c * 4 + r] = val
    return inv


def _quat_normalize(q: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    x, y, z, w = q
    mag = math.sqrt(x * x + y * y + z * z + w * w)
    if mag < 1e-12 or not math.isfinite(mag):
        return (0.0, 0.0, 0.0, 1.0)
    return (x / mag, y / mag, z / mag, w / mag)


def _quat_mul(
    a: Tuple[float, float, float, float],
    b: Tuple[float, float, float, float],
) -> Tuple[float, float, float, float]:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return _quat_normalize((
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ))


def _euler_deg_to_quat(rx: float, ry: float, rz: float, order: int = 0) -> Tuple[float, float, float, float]:
    """Convert FBX Euler angles in degrees to unit quaternion (x, y, z, w).

    FBX RotationOrder: 0=XYZ, 1=XZY, 2=YZX, 3=YXZ, 4=ZXY, 5=ZYX (extrinsic/intrinsic: R = R_last * ... * R_first).
    """
    hx, hy, hz = math.radians(rx) * 0.5, math.radians(ry) * 0.5, math.radians(rz) * 0.5
    qx = (math.sin(hx), 0.0, 0.0, math.cos(hx))
    qy = (0.0, math.sin(hy), 0.0, math.cos(hy))
    qz = (0.0, 0.0, math.sin(hz), math.cos(hz))
    orders = {
        0: (qz, qy, qx),  # XYZ => Rz * Ry * Rx
        1: (qy, qz, qx),  # XZY
        2: (qx, qz, qy),  # YZX
        3: (qz, qx, qy),  # YXZ
        4: (qy, qx, qz),  # ZXY
        5: (qx, qy, qz),  # ZYX
    }
    a, b, c = orders.get(int(order), (qz, qy, qx))
    return _quat_mul(_quat_mul(a, b), c)


def _trs_to_mat4(
    t: Tuple[float, float, float],
    q: Tuple[float, float, float, float],
    s: Tuple[float, float, float],
) -> List[float]:
    qx, qy, qz, qw = _quat_normalize(q)
    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz
    sx, sy, sz = s
    return [
        (1.0 - 2.0 * (yy + zz)) * sx, (2.0 * (xy + wz)) * sx, (2.0 * (xz - wy)) * sx, 0.0,
        (2.0 * (xy - wz)) * sy, (1.0 - 2.0 * (xx + zz)) * sy, (2.0 * (yz + wx)) * sy, 0.0,
        (2.0 * (xz + wy)) * sz, (2.0 * (yz - wx)) * sz, (1.0 - 2.0 * (xx + yy)) * sz, 0.0,
        t[0], t[1], t[2], 1.0,
    ]


def _vec3_norm(v: Tuple[float, float, float]) -> Tuple[float, float, float]:
    x, y, z = v
    if not (_is_finite_f32(x) and _is_finite_f32(y) and _is_finite_f32(z)):
        return (0.0, 1.0, 0.0)
    d = math.sqrt(x * x + y * y + z * z)
    if d < 1e-12 or not math.isfinite(d):
        return (0.0, 1.0, 0.0)
    return (x / d, y / d, z / d)


_F32_MAX = 3.4e38


def _is_finite_f32(v: Any) -> bool:
    if isinstance(v, bool):
        return False
    try:
        fv = float(v)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(fv) and abs(fv) <= _F32_MAX


def _f32_quantize(v: float) -> float:
    return struct.unpack("<f", struct.pack("<f", v))[0]


# ---------------------------------------------------------------------------
# FBX Scene Extraction & glTF 2.0 GLB Serialization
# ---------------------------------------------------------------------------

def _clean_fbx_name(raw: Any, fallback: str) -> str:
    if not isinstance(raw, str) or not raw:
        return fallback
    # Binary FBX encodes "Name\x00\x01ClassName"; ASCII uses "ClassName::Name"
    if "\x00\x01" in raw:
        name = raw.split("\x00\x01", 1)[0]
    elif "::" in raw:
        name = raw.split("::", 1)[1]
    else:
        name = raw
    name = name.strip("\x00 \t\r\n")
    return name[:128] or fallback


def _extract_properties70(node: FbxNode) -> Dict[str, List[Any]]:
    out: Dict[str, List[Any]] = {}
    p70 = node.find_first("Properties70") or node.find_first("Properties60")
    if p70 is None:
        return out
    for ch in p70.children:
        if ch.name == "P" and len(ch.props) >= 5 and isinstance(ch.props[0], str):
            out[ch.props[0]] = ch.props[4:]
    return out


def _prop_vec3(props: Dict[str, List[Any]], key: str, default: Tuple[float, float, float]) -> Tuple[float, float, float]:
    vals = props.get(key)
    if vals and len(vals) >= 3:
        try:
            a, b, c = float(vals[0]), float(vals[1]), float(vals[2])
            if _is_finite_f32(a) and _is_finite_f32(b) and _is_finite_f32(c):
                return (a, b, c)
        except (TypeError, ValueError):
            pass
    return default


def _prop_float(props: Dict[str, List[Any]], key: str, default: float) -> float:
    vals = props.get(key)
    if vals:
        try:
            v = float(vals[0])
            if _is_finite_f32(v):
                return v
        except (TypeError, ValueError):
            pass
    return default


def _prop_int(props: Dict[str, List[Any]], key: str, default: int) -> int:
    vals = props.get(key)
    if vals:
        try:
            return int(vals[0])
        except (TypeError, ValueError):
            pass
    return default


def _get_array_prop(node: Optional[FbxNode]) -> List[Any]:
    if node is None or not node.props:
        return []
    first = node.props[0]
    if isinstance(first, list):
        return first
    return list(node.props)


def _detect_image_mime(raw: bytes) -> Optional[str]:
    if len(raw) < 8:
        return None
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:4] == b"RIFF" and len(raw) >= 12 and raw[8:12] == b"WEBP":
        return "image/webp"
    # Minimal TGA header check (image type 2/3/10/11)
    if len(raw) >= 18 and raw[2] in (2, 3, 10, 11) and raw[16] in (8, 16, 24, 32):
        return "image/x-tga"
    return None


def _resolve_scale_factor(scale_mode: str, unit_scale_factor: float) -> Tuple[float, str]:
    s = str(scale_mode or "auto").strip().lower()
    if s == "auto":
        # FBX default UnitScaleFactor is 1.0 (= 1 cm). Convert cm -> m (0.01) so glTF uses standard meters.
        usf = unit_scale_factor if (math.isfinite(unit_scale_factor) and unit_scale_factor > 0.0) else 1.0
        return usf * 0.01, f"auto(cm->m, UnitScaleFactor={usf:g})"
    if s == "wc3":
        usf = unit_scale_factor if (math.isfinite(unit_scale_factor) and unit_scale_factor > 0.0) else 1.0
        return usf, f"wc3(UnitScaleFactor={usf:g})"
    try:
        val = float(s)
    except ValueError as exc:
        raise ValueError(f"invalid scale option {scale_mode!r}; expected 'auto', 'wc3', or positive float") from exc
    if not math.isfinite(val) or val <= 0.0 or val > 10000.0:
        raise ValueError(f"invalid numeric scale factor: {val}")
    return val, f"explicit({val:g})"


def _eval_curve(times: List[float], values: List[float], t: float, default: float) -> float:
    n = len(times)
    if n == 0:
        return default
    if n == 1 or t <= times[0]:
        return values[0]
    if t >= times[-1]:
        return values[-1]
    # Binary search
    lo, hi = 0, n - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if times[mid] <= t:
            lo = mid
        else:
            hi = mid
    dt = times[hi] - times[lo]
    if dt <= 1e-12:
        return values[lo]
    alpha = (t - times[lo]) / dt
    return values[lo] + (values[hi] - values[lo]) * alpha


class _GlbBinBuilder:
    def __init__(self) -> None:
        self.buf = bytearray()
        self.buffer_views: List[Dict[str, Any]] = []
        self.accessors: List[Dict[str, Any]] = []

    def _align4(self) -> None:
        rem = len(self.buf) & 3
        if rem:
            self.buf.extend(b"\x00" * (4 - rem))

    def add_raw_view(self, payload: bytes, *, target: Optional[int] = None) -> int:
        self._align4()
        off = len(self.buf)
        self.buf.extend(payload)
        bv: Dict[str, Any] = {"buffer": 0, "byteOffset": off, "byteLength": len(payload)}
        if target is not None:
            bv["target"] = target
        idx = len(self.buffer_views)
        self.buffer_views.append(bv)
        return idx

    def add_accessor(
        self,
        payload: bytes,
        *,
        component_type: int,
        count: int,
        acc_type: str,
        target: Optional[int] = None,
        min_vals: Optional[List[float]] = None,
        max_vals: Optional[List[float]] = None,
    ) -> int:
        bv_idx = self.add_raw_view(payload, target=target)
        acc: Dict[str, Any] = {
            "bufferView": bv_idx,
            "byteOffset": 0,
            "componentType": component_type,
            "count": count,
            "type": acc_type,
        }
        if min_vals is not None:
            acc["min"] = min_vals
        if max_vals is not None:
            acc["max"] = max_vals
        idx = len(self.accessors)
        self.accessors.append(acc)
        return idx

    def finalize_bin(self) -> bytes:
        self._align4()
        return bytes(self.buf)


def convert_fbx_bytes_to_glb(
    data: bytes,
    *,
    scale: str = "auto",
    source_name: str = "model",
) -> Tuple[bytes, FbxConversionReport]:
    """Convert raw FBX Binary/ASCII bytes into validated glTF 2.0 `.glb` bytes + report."""
    fmt, version, roots = parse_fbx_bytes(data)
    report = FbxConversionReport(fbx_format=fmt, fbx_version=version)

    # 1. GlobalSettings: UpAxis & UnitScaleFactor
    up_axis = 1
    up_sign = 1
    unit_scale_factor = 1.0
    for r in roots:
        if r.name == "GlobalSettings":
            gp = _extract_properties70(r)
            up_axis = _prop_int(gp, "UpAxis", 1)
            up_sign = _prop_int(gp, "UpAxisSign", 1)
            unit_scale_factor = _prop_float(gp, "UnitScaleFactor", 1.0)
            break

    pos_scale, scale_desc = _resolve_scale_factor(scale, unit_scale_factor)
    # Axis basis rotation quaternion applied on synthetic root wrapper if UpAxis != Y (1)
    axis_rot_q: Optional[Tuple[float, float, float, float]] = None
    if up_axis == 2:
        # Z-up -> Y-up: rotate -90 deg around X (or +90 if UpAxisSign < 0)
        axis_rot_q = _euler_deg_to_quat(-90.0 if up_sign >= 0 else 90.0, 0.0, 0.0, 0)
    elif up_axis == 0:
        axis_rot_q = _euler_deg_to_quat(0.0, 0.0, 90.0 if up_sign >= 0 else -90.0, 0)
    elif up_axis == 1 and up_sign < 0:
        axis_rot_q = _euler_deg_to_quat(180.0, 0.0, 0.0, 0)

    report.coord_normalization = {
        "up_axis": up_axis,
        "up_axis_sign": up_sign,
        "unit_scale_factor": unit_scale_factor,
        "applied_scale": pos_scale,
        "scale_mode": scale_desc,
        "axis_converted_to_yup": axis_rot_q is not None,
    }

    # 2. Index Objects and Connections
    objects_by_id: Dict[int, FbxNode] = {}
    models: Dict[int, Dict[str, Any]] = {}
    geometries: Dict[int, FbxNode] = {}
    deformers: Dict[int, FbxNode] = {}
    materials_fbx: Dict[int, FbxNode] = {}
    textures_fbx: Dict[int, FbxNode] = {}
    videos_fbx: Dict[int, FbxNode] = {}
    anim_stacks: Dict[int, FbxNode] = {}
    anim_layers: Dict[int, FbxNode] = {}
    anim_curve_nodes: Dict[int, FbxNode] = {}
    anim_curves: Dict[int, FbxNode] = {}

    ascii_name_to_id: Dict[str, int] = {}
    next_synth_id = 1_000_000

    def _obj_id(node: FbxNode) -> int:
        nonlocal next_synth_id
        if node.props and isinstance(node.props[0], int) and not isinstance(node.props[0], bool):
            return int(node.props[0])
        key = f"{node.name}:{node.props[0] if node.props else next_synth_id}"
        if key not in ascii_name_to_id:
            ascii_name_to_id[key] = next_synth_id
            next_synth_id += 1
        return ascii_name_to_id[key]

    def _obj_name_sub(node: FbxNode, fallback: str) -> Tuple[str, str]:
        if node.props and isinstance(node.props[0], int):
            nm = _clean_fbx_name(node.props[1] if len(node.props) > 1 else "", fallback)
            sub = str(node.props[2]) if len(node.props) > 2 else ""
        else:
            nm = _clean_fbx_name(node.props[0] if node.props else "", fallback)
            sub = str(node.props[1]) if len(node.props) > 1 else ""
        return nm, sub

    for r in roots:
        if r.name != "Objects":
            continue
        for ch in r.children:
            oid = _obj_id(ch)
            objects_by_id[oid] = ch
            if ch.name == "Model":
                nm, sub = _obj_name_sub(ch, f"Node_{oid}")
                p70 = _extract_properties70(ch)
                lcl_t = _prop_vec3(p70, "Lcl Translation", (0.0, 0.0, 0.0))
                lcl_r = _prop_vec3(p70, "Lcl Rotation", (0.0, 0.0, 0.0))
                lcl_s = _prop_vec3(p70, "Lcl Scaling", (1.0, 1.0, 1.0))
                pre_r = _prop_vec3(p70, "PreRotation", (0.0, 0.0, 0.0))
                rot_order = _prop_int(p70, "RotationOrder", 0)
                scaled_t = (lcl_t[0] * pos_scale, lcl_t[1] * pos_scale, lcl_t[2] * pos_scale)
                if not all(_is_finite_f32(x) for x in scaled_t):
                    raise ValueError(f"scaled translation out of float32 range on model {nm}")
                models[oid] = {
                    "id": oid,
                    "name": nm,
                    "subtype": sub,
                    "t": scaled_t,
                    "lcl_t_raw": lcl_t,
                    "lcl_r_raw": lcl_r,
                    "lcl_s_raw": lcl_s,
                    "pre_r_raw": pre_r,
                    "rot_order": rot_order,
                    "q": _quat_mul(
                        _euler_deg_to_quat(pre_r[0], pre_r[1], pre_r[2], 0),
                        _euler_deg_to_quat(lcl_r[0], lcl_r[1], lcl_r[2], rot_order),
                    ),
                    "s": lcl_s,
                    "parent_id": 0,
                    "children_ids": [],
                    "geometry_id": None,
                    "material_ids": [],
                }
            elif ch.name == "Geometry":
                geometries[oid] = ch
            elif ch.name == "Deformer":
                deformers[oid] = ch
            elif ch.name == "Material":
                materials_fbx[oid] = ch
            elif ch.name == "Texture":
                textures_fbx[oid] = ch
            elif ch.name == "Video":
                videos_fbx[oid] = ch
            elif ch.name == "AnimationStack":
                anim_stacks[oid] = ch
            elif ch.name == "AnimationLayer":
                anim_layers[oid] = ch
            elif ch.name == "AnimationCurveNode":
                anim_curve_nodes[oid] = ch
            elif ch.name == "AnimationCurve":
                anim_curves[oid] = ch

    # Parse Connections
    oo_parents: Dict[int, List[int]] = {}
    oo_children: Dict[int, List[int]] = {}
    op_links: List[Tuple[int, int, str]] = []  # (src_id, dst_id, prop_name)

    def _resolve_conn_id(val: Any) -> int:
        if isinstance(val, int) and not isinstance(val, bool):
            return int(val)
        if isinstance(val, str):
            if val in ("Model::Scene", "Scene"):
                return 0
            for prefix in ("Model", "Geometry", "Deformer", "Material", "Texture", "Video",
                           "AnimationStack", "AnimationLayer", "AnimationCurveNode", "AnimationCurve"):
                k = f"{prefix}:{val}"
                if k in ascii_name_to_id:
                    return ascii_name_to_id[k]
        return 0

    for r in roots:
        if r.name != "Connections":
            continue
        for ch in r.children:
            if ch.name not in ("C", "Connect") or len(ch.props) < 3:
                continue
            ctype = str(ch.props[0])
            src = _resolve_conn_id(ch.props[1])
            dst = _resolve_conn_id(ch.props[2])
            if ctype == "OO":
                oo_parents.setdefault(src, []).append(dst)
                oo_children.setdefault(dst, []).append(src)
            elif ctype == "OP" and len(ch.props) >= 4:
                op_links.append((src, dst, str(ch.props[3])))

    # Wire Model hierarchy, Geometry & Material links
    for src, dsts in oo_parents.items():
        for dst in dsts:
            if src in models and dst in models and src != dst:
                if models[src]["parent_id"] == 0:
                    models[src]["parent_id"] = dst
                    models[dst]["children_ids"].append(src)
            elif src in geometries and dst in models:
                models[dst]["geometry_id"] = src
            elif src in materials_fbx and dst in models:
                if src not in models[dst]["material_ids"]:
                    models[dst]["material_ids"].append(src)

    # Break any accidental cycle in model parent links
    for mid in list(models.keys()):
        seen_m = {mid}
        cur = models[mid]["parent_id"]
        while cur and cur in models:
            if cur in seen_m:
                models[mid]["parent_id"] = 0
                if mid in models[cur]["children_ids"]:
                    models[cur]["children_ids"].remove(mid)
                report.warnings.append(f"broken cyclic parent link on model {models[mid]['name']}")
                break
            seen_m.add(cur)
            cur = models[cur]["parent_id"]

    # If geometries exist without an attached Model (minimal FBX), create a synthetic mesh model
    attached_geoms = {m["geometry_id"] for m in models.values() if m["geometry_id"] is not None}
    for gid, gnode in geometries.items():
        if gid not in attached_geoms:
            synth_id = next_synth_id
            next_synth_id += 1
            nm, _ = _obj_name_sub(gnode, f"Mesh_{gid}")
            models[synth_id] = {
                "id": synth_id,
                "name": nm,
                "subtype": "Mesh",
                "t": (0.0, 0.0, 0.0),
                "lcl_t_raw": (0.0, 0.0, 0.0),
                "lcl_r_raw": (0.0, 0.0, 0.0),
                "lcl_s_raw": (1.0, 1.0, 1.0),
                "pre_r_raw": (0.0, 0.0, 0.0),
                "rot_order": 0,
                "q": (0.0, 0.0, 0.0, 1.0),
                "s": (1.0, 1.0, 1.0),
                "parent_id": 0,
                "children_ids": [],
                "geometry_id": gid,
                "material_ids": list(materials_fbx.keys()),
            }

    if not geometries:
        raise ValueError("FBX file contains no Geometry meshes")

    # Compute world bind matrices for all models (in scaled glTF space)
    world_mats: Dict[int, List[float]] = {}

    def _compute_world_mat(mid: int, stack: int = 0) -> List[float]:
        if mid in world_mats:
            return world_mats[mid]
        if stack > MAX_FBX_DEPTH or mid not in models:
            return _mat4_identity()
        m = models[mid]
        local_m = _trs_to_mat4(m["t"], m["q"], m["s"])
        pid = m["parent_id"]
        w = _mat4_mul(_compute_world_mat(pid, stack + 1), local_m) if (pid and pid in models) else local_m
        world_mats[mid] = w
        return w

    for mid in models:
        _compute_world_mat(mid)

    # 3. Assign glTF node indices (deterministic order)
    ordered_model_ids = sorted(models.keys())
    model_to_gltf_node: Dict[int, int] = {mid: idx for idx, mid in enumerate(ordered_model_ids)}

    bin_builder = _GlbBinBuilder()
    gltf_images: List[Dict[str, Any]] = []
    gltf_textures: List[Dict[str, Any]] = []
    gltf_materials: List[Dict[str, Any]] = []
    gltf_meshes: List[Dict[str, Any]] = []
    gltf_skins: List[Dict[str, Any]] = []
    gltf_animations: List[Dict[str, Any]] = []

    # 4. Embedded Videos -> glTF images & textures -> materials
    video_to_image_idx: Dict[int, int] = {}
    for vid in sorted(videos_fbx.keys()):
        if len(gltf_images) >= MAX_EMBEDDED_IMAGES:
            report.warnings.append("embedded image count capped at 128")
            break
        vnode = videos_fbx[vid]
        cnode = vnode.find_first("Content")
        if cnode is None or not cnode.props:
            continue
        raw_img = cnode.props[0]
        if not isinstance(raw_img, (bytes, bytearray)) or len(raw_img) == 0:
            continue
        if len(raw_img) > MAX_SINGLE_IMAGE_BYTES:
            report.warnings.append(f"skipped oversized embedded texture ({len(raw_img)} bytes)")
            continue
        mime = _detect_image_mime(bytes(raw_img))
        if mime is None:
            report.warnings.append("skipped embedded video with unsupported image format")
            continue
        bv_idx = bin_builder.add_raw_view(bytes(raw_img), target=None)
        img_idx = len(gltf_images)
        gltf_images.append({"bufferView": bv_idx, "mimeType": mime})
        video_to_image_idx[vid] = img_idx

    tex_to_gltf_tex: Dict[int, int] = {}
    for tid in sorted(textures_fbx.keys()):
        # Texture <- Video via OO
        linked_vid = None
        for ch_id in oo_children.get(tid, []):
            if ch_id in video_to_image_idx:
                linked_vid = ch_id
                break
        if linked_vid is not None:
            gt_idx = len(gltf_textures)
            gltf_textures.append({"source": video_to_image_idx[linked_vid]})
            tex_to_gltf_tex[tid] = gt_idx

    mat_to_gltf_mat: Dict[int, int] = {}

    def _first_material_float(props: Dict[str, List[Any]], names: Sequence[str], default: float) -> float:
        for prop_name in names:
            if prop_name in props:
                value = _prop_float(props, prop_name, default)
                if _is_finite_f32(value):
                    return value
        return default

    def _first_material_vec3(
        props: Dict[str, List[Any]], names: Sequence[str], default: Tuple[float, float, float]
    ) -> Tuple[float, float, float]:
        for prop_name in names:
            if prop_name in props:
                value = _prop_vec3(props, prop_name, default)
                if all(_is_finite_f32(component) for component in value):
                    return value
        return default

    def _find_material_texture(mat_id: int, names: Sequence[str]) -> Optional[int]:
        for src, dst, prop_nm in op_links:
            if dst == mat_id and src in tex_to_gltf_tex:
                prop_lower = prop_nm.lower()
                if any(token in prop_lower for token in names):
                    return tex_to_gltf_tex[src]
        return None

    for mat_id in sorted(materials_fbx.keys()):
        mnode = materials_fbx[mat_id]
        mname, _ = _obj_name_sub(mnode, f"Material_{mat_id}")
        mp = _extract_properties70(mnode)
        dc = _first_material_vec3(mp, ("DiffuseColor", "BaseColor", "Albedo"), (0.8, 0.8, 0.8))
        alpha = max(0.0, min(1.0, 1.0 - _prop_float(mp, "TransparencyFactor", 0.0)))
        if "Opacity" in mp:
            alpha = max(0.0, min(1.0, _prop_float(mp, "Opacity", alpha)))
        metallic = max(0.0, min(1.0, _first_material_float(mp, ("Metallic", "Metalness", "MetallicFactor"), 0.0)))
        roughness = max(0.0, min(1.0, _first_material_float(mp, ("Roughness", "RoughnessFactor"), 0.8)))
        emissive = _first_material_vec3(mp, ("EmissiveColor", "EmissionColor", "Emissive"), (0.0, 0.0, 0.0))
        pbr: Dict[str, Any] = {
            "baseColorFactor": [
                max(0.0, min(1.0, dc[0])),
                max(0.0, min(1.0, dc[1])),
                max(0.0, min(1.0, dc[2])),
                alpha,
            ],
            "metallicFactor": metallic,
            "roughnessFactor": roughness,
        }
        # Bind each optional texture through its FBX OP property. Missing slots stay absent.
        tex_idx = _find_material_texture(mat_id, ("diffuse", "basecolor", "albedo"))
        if tex_idx is None:
            for ch_id in oo_children.get(mat_id, []):
                if ch_id in tex_to_gltf_tex:
                    tex_idx = tex_to_gltf_tex[ch_id]
                    break
        if tex_idx is not None:
            pbr["baseColorTexture"] = {"index": tex_idx}
        mat_def: Dict[str, Any] = {"name": mname, "pbrMetallicRoughness": pbr}
        normal_idx = _find_material_texture(mat_id, ("normal", "bump"))
        if normal_idx is not None:
            mat_def["normalTexture"] = {"index": normal_idx, "scale": 1.0}
        metallic_roughness_idx = _find_material_texture(
            mat_id, ("metallicroughness", "metallic_roughness", "metallic", "metalness", "roughness")
        )
        if metallic_roughness_idx is not None:
            pbr["metallicRoughnessTexture"] = {"index": metallic_roughness_idx}
        emissive_has_color = any(
            prop_name in mp for prop_name in ("EmissiveColor", "EmissionColor", "Emissive")
        )
        if emissive_has_color or any(abs(component) > 1e-12 for component in emissive):
            mat_def["emissiveFactor"] = [max(0.0, min(1.0, component)) for component in emissive]
        emissive_idx = _find_material_texture(mat_id, ("emissive", "emission"))
        if emissive_idx is not None:
            mat_def["emissiveTexture"] = {"index": emissive_idx}
            if not emissive_has_color:
                mat_def["emissiveFactor"] = [1.0, 1.0, 1.0]
        if alpha < 0.999:
            mat_def["alphaMode"] = "BLEND"
        mat_to_gltf_mat[mat_id] = len(gltf_materials)
        gltf_materials.append(mat_def)

    # 5. Parse Skin Deformers per Geometry
    # Geometry <- Skin (Deformer subtype "Skin") <- Cluster (Deformer subtype "Cluster") <- Bone Model
    geom_skins: Dict[int, Dict[str, Any]] = {}
    for gid in geometries:
        skin_ids = [
            cid for cid in oo_children.get(gid, [])
            if cid in deformers and _obj_name_sub(deformers[cid], "")[1].lower() == "skin"
        ]
        if not skin_ids:
            continue
        skin_id = skin_ids[0]
        cluster_ids = [
            cid for cid in oo_children.get(skin_id, [])
            if cid in deformers and _obj_name_sub(deformers[cid], "")[1].lower() == "cluster"
        ]
        joints_model_ids: List[int] = []
        joint_ibms: List[List[float]] = []
        cp_influences: Dict[int, List[Tuple[int, float]]] = {}

        for cid in sorted(cluster_ids):
            if len(joints_model_ids) >= MAX_BONES:
                raise ValueError(f"skin joint count exceeds safety cap of {MAX_BONES}")
            cnode = deformers[cid]
            bone_ids = [bid for bid in oo_children.get(cid, []) if bid in models]
            if not bone_ids:
                continue
            bone_mid = bone_ids[0]
            j_idx = len(joints_model_ids)
            joints_model_ids.append(bone_mid)

            # Compute IBM from FBX TransformLink & Transform (scaled translation column, strict float32 finite guard)
            tl_raw = _get_array_prop(cnode.find_first("TransformLink"))
            tr_raw = _get_array_prop(cnode.find_first("Transform"))
            ibm: Optional[List[float]] = None
            if len(tl_raw) == 16:
                tl = [float(x) for x in tl_raw]
                tl[12] *= pos_scale
                tl[13] *= pos_scale
                tl[14] *= pos_scale
                if all(_is_finite_f32(x) for x in tl):
                    inv_tl = _mat4_inv(tl)
                    if inv_tl is not None and all(_is_finite_f32(x) for x in inv_tl):
                        if len(tr_raw) == 16:
                            tr = [float(x) for x in tr_raw]
                            tr[12] *= pos_scale
                            tr[13] *= pos_scale
                            tr[14] *= pos_scale
                            if all(_is_finite_f32(x) for x in tr):
                                cand = _mat4_mul(inv_tl, tr)
                                if all(_is_finite_f32(x) for x in cand):
                                    ibm = cand
                                else:
                                    report.warnings.append(f"non-finite IBM product on cluster {cid}; fell back to bind inverse")
                            else:
                                report.warnings.append(f"non-finite Cluster.Transform on cluster {cid}; fell back to bind inverse")
                        else:
                            ibm = inv_tl
                else:
                    report.warnings.append(f"non-finite Cluster.TransformLink on cluster {cid}; fell back to bind inverse")
            if ibm is None:
                wb_inv = _mat4_inv(world_mats.get(bone_mid, _mat4_identity()))
                if wb_inv is not None and all(_is_finite_f32(x) for x in wb_inv):
                    ibm = wb_inv
                else:
                    ibm = _mat4_identity()
            joint_ibms.append(ibm)

            idx_arr = _get_array_prop(cnode.find_first("Indexes"))
            wgt_arr = _get_array_prop(cnode.find_first("Weights"))
            n_w = min(len(idx_arr), len(wgt_arr))
            for k in range(n_w):
                cp = int(idx_arr[k])
                w = float(wgt_arr[k])
                if cp >= 0 and math.isfinite(w) and w > 1e-7:
                    cp_influences.setdefault(cp, []).append((j_idx, w))

        if joints_model_ids:
            geom_skins[gid] = {
                "joints_model_ids": joints_model_ids,
                "ibms": joint_ibms,
                "cp_influences": cp_influences,
            }

    # 6. Build Meshes & Primitives
    total_verts = 0
    total_indices = 0
    model_to_gltf_mesh: Dict[int, int] = {}
    model_to_gltf_skin: Dict[int, int] = {}

    for mid in ordered_model_ids:
        m = models[mid]
        gid = m["geometry_id"]
        if gid is None or gid not in geometries:
            continue
        gnode = geometries[gid]
        raw_verts = _get_array_prop(gnode.find_first("Vertices"))
        raw_pvi = _get_array_prop(gnode.find_first("PolygonVertexIndex"))
        if len(raw_verts) < 9 or (len(raw_verts) % 3) != 0 or not raw_pvi:
            report.warnings.append(f"skipped empty/malformed mesh {m['name']}")
            continue

        num_cp = len(raw_verts) // 3
        if num_cp > MAX_VERTICES:
            raise ValueError("control-point vertex budget exceeded during FBX triangulation")
        if len(raw_pvi) > MAX_INDICES:
            raise ValueError("polygon index budget exceeded during FBX triangulation")
        cps: List[Tuple[float, float, float]] = []
        for i in range(num_cp):
            vx = float(raw_verts[i * 3]) * pos_scale
            vy = float(raw_verts[i * 3 + 1]) * pos_scale
            vz = float(raw_verts[i * 3 + 2]) * pos_scale
            if not (_is_finite_f32(vx) and _is_finite_f32(vy) and _is_finite_f32(vz)):
                raise ValueError(f"non-finite or out-of-range float32 vertex coordinate in mesh {m['name']}")
            cps.append((vx, vy, vz))

        # Parse Normal layer
        norm_layer = gnode.find_first("LayerElementNormal")
        norm_vals: List[float] = []
        norm_idx: List[int] = []
        norm_map = ""
        norm_ref = "Direct"
        if norm_layer is not None:
            norm_vals = [float(x) for x in _get_array_prop(norm_layer.find_first("Normals"))]
            norm_idx = [int(x) for x in _get_array_prop(norm_layer.find_first("NormalsIndex"))]
            mn = norm_layer.find_first("MappingInformationType")
            rn = norm_layer.find_first("ReferenceInformationType")
            norm_map = str(mn.props[0]) if (mn and mn.props) else "ByPolygonVertex"
            norm_ref = str(rn.props[0]) if (rn and rn.props) else "Direct"

        # Parse UV layer
        uv_layer = gnode.find_first("LayerElementUV")
        uv_vals: List[float] = []
        uv_idx: List[int] = []
        uv_map = ""
        uv_ref = "Direct"
        if uv_layer is not None:
            uv_vals = [float(x) for x in _get_array_prop(uv_layer.find_first("UV"))]
            uv_idx = [int(x) for x in _get_array_prop(uv_layer.find_first("UVIndex"))]
            mn = uv_layer.find_first("MappingInformationType")
            rn = uv_layer.find_first("ReferenceInformationType")
            uv_map = str(mn.props[0]) if (mn and mn.props) else "ByPolygonVertex"
            uv_ref = str(rn.props[0]) if (rn and rn.props) else "Direct"

        # Parse Material layer
        mat_layer = gnode.find_first("LayerElementMaterial")
        mat_indices: List[int] = []
        mat_map = "AllSame"
        if mat_layer is not None:
            mat_indices = [int(x) for x in _get_array_prop(mat_layer.find_first("Materials"))]
            mn = mat_layer.find_first("MappingInformationType")
            mat_map = str(mn.props[0]) if (mn and mn.props) else "AllSame"

        def _sample_vec3(
            vals: List[float], idxs: List[int], mapping: str, ref: str,
            cp_i: int, pv_i: int, poly_i: int,
        ) -> Optional[Tuple[float, float, float]]:
            if not vals:
                return None
            if mapping in ("ByVertice", "ByControlPoint"):
                k = cp_i
            elif mapping == "ByPolygonVertex":
                k = pv_i
            elif mapping == "ByPolygon":
                k = poly_i
            elif mapping == "AllSame":
                k = 0
            else:
                k = pv_i
            if ref == "IndexToDirect" and idxs:
                if k < 0 or k >= len(idxs):
                    return None
                k = idxs[k]
            base = k * 3
            if base < 0 or base + 2 >= len(vals):
                return None
            return _vec3_norm((vals[base], vals[base + 1], vals[base + 2]))

        def _sample_uv(
            vals: List[float], idxs: List[int], mapping: str, ref: str,
            cp_i: int, pv_i: int, poly_i: int,
        ) -> Tuple[float, float]:
            if not vals:
                return (0.0, 0.0)
            if mapping in ("ByVertice", "ByControlPoint"):
                k = cp_i
            elif mapping == "ByPolygonVertex":
                k = pv_i
            elif mapping == "ByPolygon":
                k = poly_i
            elif mapping == "AllSame":
                k = 0
            else:
                k = pv_i
            if ref == "IndexToDirect" and idxs:
                if k < 0 or k >= len(idxs):
                    return (0.0, 0.0)
                k = idxs[k]
            base = k * 2
            if base < 0 or base + 1 >= len(vals):
                return (0.0, 0.0)
            u, v = vals[base], vals[base + 1]
            if not (_is_finite_f32(u) and _is_finite_f32(v) and _is_finite_f32(1.0 - v)):
                return (0.0, 0.0)
            return (u, 1.0 - v)  # Flip V for glTF 2.0 top-left convention

        # Group fan-triangulated triangles by material slot
        # Each bucket holds: list of (pos, norm, uv, cp_idx)
        mat_buckets: Dict[int, List[Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float], int]]] = {}
        poly_corners: List[Tuple[int, int]] = []  # (cp_idx, poly_vert_idx)
        poly_idx = 0

        for pv_i, raw_i in enumerate(raw_pvi):
            iv = int(raw_i)
            is_end = iv < 0
            cp_i = (~iv) if is_end else iv
            if cp_i < 0 or cp_i >= num_cp:
                raise ValueError(f"PolygonVertexIndex {cp_i} out of bounds [0, {num_cp})")
            poly_corners.append((cp_i, pv_i))
            if is_end:
                if len(poly_corners) >= 3:
                    mslot = 0
                    if mat_indices:
                        if mat_map == "ByPolygon" and poly_idx < len(mat_indices):
                            mslot = max(0, mat_indices[poly_idx])
                        else:
                            mslot = max(0, mat_indices[0])
                    bucket = mat_buckets.setdefault(mslot, [])
                    c0_cp, c0_pv = poly_corners[0]
                    for k in range(1, len(poly_corners) - 1):
                        c1_cp, c1_pv = poly_corners[k]
                        c2_cp, c2_pv = poly_corners[k + 1]
                        p0, p1, p2 = cps[c0_cp], cps[c1_cp], cps[c2_cp]
                        if len({c0_cp, c1_cp, c2_cp}) < 3:
                            continue
                        # Compute flat face normal fallback
                        e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
                        e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
                        cross = (
                            e1[1] * e2[2] - e1[2] * e2[1],
                            e1[2] * e2[0] - e1[0] * e2[2],
                            e1[0] * e2[1] - e1[1] * e2[0],
                        )
                        area_sq = sum(value * value for value in cross)
                        if not math.isfinite(area_sq) or area_sq <= 1.0e-20:
                            continue
                        fnorm = _vec3_norm(cross)
                        for c_cp, c_pv, cp_pos in ((c0_cp, c0_pv, p0), (c1_cp, c1_pv, p1), (c2_cp, c2_pv, p2)):
                            nrm = _sample_vec3(norm_vals, norm_idx, norm_map, norm_ref, c_cp, c_pv, poly_idx) or fnorm
                            uv = _sample_uv(uv_vals, uv_idx, uv_map, uv_ref, c_cp, c_pv, poly_idx)
                            bucket.append((cp_pos, nrm, uv, c_cp))
                poly_corners.clear()
                poly_idx += 1

        if poly_corners:
            raise ValueError(f"unterminated FBX polygon in mesh {m['name']}")
        if not mat_buckets:
            continue

        skin_info = geom_skins.get(gid)
        primitives: List[Dict[str, Any]] = []

        for mslot in sorted(mat_buckets.keys()):
            corners = mat_buckets[mslot]
            if not corners:
                continue
            # Deduplicate identical vertices per primitive while keeping exact indices
            vert_map: Dict[Tuple[Any, ...], int] = {}
            pos_list: List[Tuple[float, float, float]] = []
            nrm_list: List[Tuple[float, float, float]] = []
            uv_list: List[Tuple[float, float]] = []
            cp_list: List[int] = []
            idx_list: List[int] = []

            for pos, nrm, uv, cp_i in corners:
                key = (cp_i, round(nrm[0], 5), round(nrm[1], 5), round(nrm[2], 5), round(uv[0], 6), round(uv[1], 6))
                vi = vert_map.get(key)
                if vi is None:
                    vi = len(pos_list)
                    vert_map[key] = vi
                    pos_list.append(pos)
                    nrm_list.append(nrm)
                    uv_list.append(uv)
                    cp_list.append(cp_i)
                idx_list.append(vi)

            vcount = len(pos_list)
            icount = len(idx_list)
            if total_verts + vcount > MAX_VERTICES:
                raise ValueError("vertex budget exceeded during FBX triangulation")
            if total_indices + icount > MAX_INDICES:
                raise ValueError("index budget exceeded during FBX triangulation")
            total_verts += vcount
            total_indices += icount

            bmin = [min(p[k] for p in pos_list) for k in range(3)]
            bmax = [max(p[k] for p in pos_list) for k in range(3)]

            pos_bytes = bytearray(vcount * 12)
            nrm_bytes = bytearray(vcount * 12)
            uv_bytes = bytearray(vcount * 8)
            for i in range(vcount):
                struct.pack_into("<3f", pos_bytes, i * 12, *pos_list[i])
                struct.pack_into("<3f", nrm_bytes, i * 12, *nrm_list[i])
                struct.pack_into("<2f", uv_bytes, i * 8, *uv_list[i])

            attrs: Dict[str, int] = {
                "POSITION": bin_builder.add_accessor(
                    bytes(pos_bytes), component_type=5126, count=vcount, acc_type="VEC3",
                    target=34962, min_vals=bmin, max_vals=bmax,
                ),
                "NORMAL": bin_builder.add_accessor(
                    bytes(nrm_bytes), component_type=5126, count=vcount, acc_type="VEC3", target=34962,
                ),
                "TEXCOORD_0": bin_builder.add_accessor(
                    bytes(uv_bytes), component_type=5126, count=vcount, acc_type="VEC2", target=34962,
                ),
            }

            if skin_info is not None:
                cp_infl = skin_info["cp_influences"]
                j_bytes = bytearray(vcount * 8)   # VEC4 UNSIGNED_SHORT
                w_bytes = bytearray(vcount * 16)  # VEC4 FLOAT
                for i, cp_i in enumerate(cp_list):
                    raw_infl = cp_infl.get(cp_i)
                    if not raw_infl:
                        struct.pack_into("<4H", j_bytes, i * 8, 0, 0, 0, 0)
                        struct.pack_into("<4f", w_bytes, i * 16, 1.0, 0.0, 0.0, 0.0)
                    else:
                        # Merge duplicate bone weights on same control point, pick Top-4 and normalize to 1.0
                        merged: Dict[int, float] = {}
                        for j_i, w_v in raw_infl:
                            merged[j_i] = merged.get(j_i, 0.0) + w_v
                        top4 = sorted(merged.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
                        wsum = sum(w for _, w in top4)
                        if wsum <= 1e-12:
                            top4 = [(0, 1.0)]
                            wsum = 1.0
                        js = [0, 0, 0, 0]
                        ws = [0.0, 0.0, 0.0, 0.0]
                        for k, (j_i, w_v) in enumerate(top4):
                            js[k] = j_i
                            ws[k] = w_v / wsum
                        struct.pack_into("<4H", j_bytes, i * 8, *js)
                        struct.pack_into("<4f", w_bytes, i * 16, *ws)
                attrs["JOINTS_0"] = bin_builder.add_accessor(
                    bytes(j_bytes), component_type=5123, count=vcount, acc_type="VEC4", target=34962,
                )
                attrs["WEIGHTS_0"] = bin_builder.add_accessor(
                    bytes(w_bytes), component_type=5126, count=vcount, acc_type="VEC4", target=34962,
                )

            if vcount <= 65535:
                idx_bytes = struct.pack(f"<{icount}H", *idx_list)
                idx_acc = bin_builder.add_accessor(
                    idx_bytes, component_type=5123, count=icount, acc_type="SCALAR", target=34963,
                )
            else:
                idx_bytes = struct.pack(f"<{icount}I", *idx_list)
                idx_acc = bin_builder.add_accessor(
                    idx_bytes, component_type=5125, count=icount, acc_type="SCALAR", target=34963,
                )

            prim: Dict[str, Any] = {"attributes": attrs, "indices": idx_acc, "mode": 4}
            if m["material_ids"] and mslot < len(m["material_ids"]):
                fbx_mat_id = m["material_ids"][mslot]
                if fbx_mat_id in mat_to_gltf_mat:
                    prim["material"] = mat_to_gltf_mat[fbx_mat_id]
            elif gltf_materials and mslot < len(gltf_materials):
                prim["material"] = mslot
            primitives.append(prim)

        if not primitives:
            continue
        mesh_idx = len(gltf_meshes)
        gltf_meshes.append({"name": m["name"], "primitives": primitives})
        model_to_gltf_mesh[mid] = mesh_idx
        report.primitives += len(primitives)

        if skin_info is not None:
            joints_gltf = [model_to_gltf_node[bmid] for bmid in skin_info["joints_model_ids"]]
            ibm_bytes = bytearray(len(joints_gltf) * 64)
            for ji, mat in enumerate(skin_info["ibms"]):
                if not all(_is_finite_f32(x) for x in mat):
                    raise ValueError("non-finite or out-of-range float32 inverseBindMatrix")
                struct.pack_into("<16f", ibm_bytes, ji * 64, *mat)
            ibm_acc = bin_builder.add_accessor(
                bytes(ibm_bytes), component_type=5126, count=len(joints_gltf), acc_type="MAT4", target=None,
            )
            skin_idx = len(gltf_skins)
            gltf_skins.append({
                "name": f"{m['name']}_Skin",
                "joints": joints_gltf,
                "inverseBindMatrices": ibm_acc,
            })
            model_to_gltf_skin[mid] = skin_idx

    if not gltf_meshes:
        raise ValueError("no valid triangulated meshes extracted from FBX")

    # 7. Extract Animations (AnimationStack -> AnimationLayer -> AnimationCurveNode -> AnimationCurve)
    # Build OP lookup: curve -> curve_node ("d|X"/"d|Y"/"d|Z"), curve_node -> model ("Lcl Translation"/"Lcl Rotation"/"Lcl Scaling")
    cnode_axes: Dict[int, Dict[str, Tuple[List[float], List[float]]]] = {}
    for src, dst, prop_nm in op_links:
        if src in anim_curves and dst in anim_curve_nodes:
            cobj = anim_curves[src]
            kt = _get_array_prop(cobj.find_first("KeyTime"))
            kv = _get_array_prop(cobj.find_first("KeyValueFloat"))
            n_k = min(len(kt), len(kv))
            if n_k > 0:
                pairs: List[Tuple[float, float]] = []
                valid_curve = True
                for i in range(n_k):
                    try:
                        tv = float(int(kt[i])) / FBX_TICK_PER_SEC
                        vv = float(kv[i])
                    except (TypeError, ValueError, OverflowError):
                        valid_curve = False
                        break
                    if not (math.isfinite(tv) and _is_finite_f32(vv)):
                        valid_curve = False
                        break
                    pairs.append((tv, vv))
                if valid_curve and pairs:
                    pairs.sort(key=lambda item: item[0])
                    ts_sorted: List[float] = []
                    vs_sorted: List[float] = []
                    for tv, vv in pairs:
                        if ts_sorted and tv == ts_sorted[-1]:
                            vs_sorted[-1] = vv
                        else:
                            ts_sorted.append(tv)
                            vs_sorted.append(vv)
                    axis_key = prop_nm.split("|")[-1].upper()
                    cnode_axes.setdefault(dst, {})[axis_key] = (ts_sorted, vs_sorted)

    cnode_target: Dict[int, Tuple[int, str]] = {}  # cnode_id -> (model_id, prop_name)
    for src, dst, prop_nm in op_links:
        if src in anim_curve_nodes and dst in models:
            cnode_target[src] = (dst, prop_nm)

    total_anim_kf = 0
    for stack_id in sorted(anim_stacks.keys()):
        snode = anim_stacks[stack_id]
        sname, _ = _obj_name_sub(snode, f"Anim_{stack_id}")
        layer_ids = [lid for lid in oo_children.get(stack_id, []) if lid in anim_layers]
        # Gather curve nodes from all layers in this stack
        cn_ids: List[int] = []
        for lid in layer_ids:
            for cid in oo_children.get(lid, []):
                if cid in anim_curve_nodes and cid not in cn_ids:
                    cn_ids.append(cid)
        if not cn_ids:
            continue

        # Group by (model_id, path) -> list of axis maps
        tracks: Dict[Tuple[int, str], Dict[str, Tuple[List[float], List[float]]]] = {}
        min_time = math.inf
        for cid in cn_ids:
            tgt = cnode_target.get(cid)
            axes = cnode_axes.get(cid)
            if not tgt or not axes:
                continue
            mid, prop_nm = tgt
            low = prop_nm.lower()
            if "translation" in low:
                path = "translation"
            elif "rotation" in low:
                path = "rotation"
            elif "scaling" in low or "scale" in low:
                path = "scale"
            else:
                continue
            tracks.setdefault((mid, path), {}).update(axes)
            for ts, _vs in axes.values():
                if ts:
                    min_time = min(min_time, ts[0])

        if not tracks or not math.isfinite(min_time):
            continue
        time_shift = -min_time if min_time < 0.0 else 0.0

        samplers: List[Dict[str, Any]] = []
        channels: List[Dict[str, Any]] = []
        max_sec = 0.0

        for (mid, path), axes in sorted(tracks.items()):
            # Collect sorted timestamps deduplicated AFTER float32 quantization so packed <f values are strictly increasing
            raw_ts: List[float] = []
            for ts, _vs in axes.values():
                raw_ts.extend(ts)
            raw_ts.sort()
            uniq_ts: List[float] = []
            for tv in raw_ts:
                shifted = max(0.0, tv + time_shift)
                if not math.isfinite(shifted) or shifted > gltf_importer.MAX_ANIM_SEC:
                    raise ValueError(f"animation timestamp out of range [0, {gltf_importer.MAX_ANIM_SEC}]: {shifted}")
                f32_t = _f32_quantize(shifted)
                if f32_t < 0.0 or f32_t > gltf_importer.MAX_ANIM_SEC:
                    raise ValueError(f"quantized float32 animation timestamp out of range: {f32_t}")
                if not uniq_ts or f32_t > uniq_ts[-1]:
                    uniq_ts.append(f32_t)
            if not uniq_ts:
                continue
            if total_anim_kf + len(uniq_ts) > MAX_ANIM_KEYFRAMES:
                raise ValueError("animation keyframe budget exceeded")
            total_anim_kf += len(uniq_ts)
            max_sec = max(max_sec, uniq_ts[-1])

            m = models[mid]
            tx_curve = axes.get("X", ([], []))
            ty_curve = axes.get("Y", ([], []))
            tz_curve = axes.get("Z", ([], []))

            in_bytes = struct.pack(f"<{len(uniq_ts)}f", *uniq_ts)
            in_acc = bin_builder.add_accessor(
                in_bytes,
                component_type=5126,
                count=len(uniq_ts),
                acc_type="SCALAR",
                target=None,
                min_vals=[uniq_ts[0]],
                max_vals=[uniq_ts[-1]],
            )

            if path == "translation":
                dx, dy, dz = m["lcl_t_raw"]
                out_bytes = bytearray(len(uniq_ts) * 12)
                for i, t_s in enumerate(uniq_ts):
                    raw_t = t_s - time_shift
                    vx = _eval_curve(tx_curve[0], tx_curve[1], raw_t, dx) * pos_scale
                    vy = _eval_curve(ty_curve[0], ty_curve[1], raw_t, dy) * pos_scale
                    vz = _eval_curve(tz_curve[0], tz_curve[1], raw_t, dz) * pos_scale
                    if not (_is_finite_f32(vx) and _is_finite_f32(vy) and _is_finite_f32(vz)):
                        raise ValueError("non-finite or out-of-range float32 animation translation")
                    struct.pack_into("<3f", out_bytes, i * 12, vx, vy, vz)
                out_acc = bin_builder.add_accessor(
                    bytes(out_bytes), component_type=5126, count=len(uniq_ts), acc_type="VEC3", target=None,
                )
            elif path == "scale":
                dx, dy, dz = m["lcl_s_raw"]
                out_bytes = bytearray(len(uniq_ts) * 12)
                for i, t_s in enumerate(uniq_ts):
                    raw_t = t_s - time_shift
                    vx = _eval_curve(tx_curve[0], tx_curve[1], raw_t, dx)
                    vy = _eval_curve(ty_curve[0], ty_curve[1], raw_t, dy)
                    vz = _eval_curve(tz_curve[0], tz_curve[1], raw_t, dz)
                    if not (_is_finite_f32(vx) and _is_finite_f32(vy) and _is_finite_f32(vz)):
                        raise ValueError("non-finite or out-of-range float32 animation scale")
                    struct.pack_into("<3f", out_bytes, i * 12, vx, vy, vz)
                out_acc = bin_builder.add_accessor(
                    bytes(out_bytes), component_type=5126, count=len(uniq_ts), acc_type="VEC3", target=None,
                )
            else:
                dx, dy, dz = m["lcl_r_raw"]
                pre_q = _euler_deg_to_quat(*m["pre_r_raw"], 0)
                rot_order = m["rot_order"]
                out_bytes = bytearray(len(uniq_ts) * 16)
                prev_q: Optional[Tuple[float, float, float, float]] = None
                for i, t_s in enumerate(uniq_ts):
                    raw_t = t_s - time_shift
                    rx = _eval_curve(tx_curve[0], tx_curve[1], raw_t, dx)
                    ry = _eval_curve(ty_curve[0], ty_curve[1], raw_t, dy)
                    rz = _eval_curve(tz_curve[0], tz_curve[1], raw_t, dz)
                    q = _quat_mul(pre_q, _euler_deg_to_quat(rx, ry, rz, rot_order))
                    if prev_q is not None:
                        dot = prev_q[0] * q[0] + prev_q[1] * q[1] + prev_q[2] * q[2] + prev_q[3] * q[3]
                        if dot < 0.0:
                            q = (-q[0], -q[1], -q[2], -q[3])
                    prev_q = q
                    struct.pack_into("<4f", out_bytes, i * 16, *q)
                out_acc = bin_builder.add_accessor(
                    bytes(out_bytes), component_type=5126, count=len(uniq_ts), acc_type="VEC4", target=None,
                )

            samp_idx = len(samplers)
            samplers.append({"input": in_acc, "output": out_acc, "interpolation": "LINEAR"})
            channels.append({
                "sampler": samp_idx,
                "target": {"node": model_to_gltf_node[mid], "path": path},
            })

        if channels:
            gltf_animations.append({"name": sname, "samplers": samplers, "channels": channels})
            report.animations.append({
                "name": sname,
                "duration_ms": int(round(max_sec * 1000.0)),
                "channels": len(channels),
            })

    # 8. Build glTF Nodes & Scene Root (applying axis conversion wrapper if Z-up/X-up)
    gltf_nodes: List[Dict[str, Any]] = []
    root_node_indices: List[int] = []
    for mid in ordered_model_ids:
        m = models[mid]
        gnode_dict: Dict[str, Any] = {
            "name": m["name"],
            "translation": [float(x) for x in m["t"]],
            "rotation": [float(x) for x in m["q"]],
            "scale": [float(x) for x in m["s"]],
        }
        if m["children_ids"]:
            gnode_dict["children"] = [model_to_gltf_node[cid] for cid in m["children_ids"]]
        if mid in model_to_gltf_mesh:
            gnode_dict["mesh"] = model_to_gltf_mesh[mid]
        if mid in model_to_gltf_skin:
            gnode_dict["skin"] = model_to_gltf_skin[mid]
        gltf_nodes.append(gnode_dict)
        if m["parent_id"] == 0:
            root_node_indices.append(model_to_gltf_node[mid])

    if axis_rot_q is not None and root_node_indices:
        wrapper_idx = len(gltf_nodes)
        gltf_nodes.append({
            "name": f"{source_name}_AxisNormRoot",
            "rotation": [float(x) for x in axis_rot_q],
            "children": root_node_indices,
        })
        scene_roots = [wrapper_idx]
    else:
        scene_roots = root_node_indices

    bin_payload = bin_builder.finalize_bin()
    doc: Dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "War3PyStudio-FBX-Importer/1.0"},
        "scene": 0,
        "scenes": [{"name": source_name, "nodes": scene_roots}],
        "nodes": gltf_nodes,
        "meshes": gltf_meshes,
        "buffers": [{"byteLength": len(bin_payload)}],
        "bufferViews": bin_builder.buffer_views,
        "accessors": bin_builder.accessors,
    }
    if gltf_materials:
        doc["materials"] = gltf_materials
    if gltf_textures:
        doc["textures"] = gltf_textures
    if gltf_images:
        doc["images"] = gltf_images
    if gltf_skins:
        doc["skins"] = gltf_skins
    if gltf_animations:
        doc["animations"] = gltf_animations

    js_bytes = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    js_pad = (4 - (len(js_bytes) & 3)) & 3
    js_chunk = js_bytes + (b" " * js_pad)

    total_len = 12 + 8 + len(js_chunk) + (8 + len(bin_payload) if bin_payload else 0)
    out = bytearray()
    out.extend(struct.pack("<4sII", b"glTF", 2, total_len))
    out.extend(struct.pack("<II", len(js_chunk), 0x4E4F534A))
    out.extend(js_chunk)
    if bin_payload:
        out.extend(struct.pack("<II", len(bin_payload), 0x004E4942))
        out.extend(bin_payload)
    glb_bytes = bytes(out)

    # Mandatory self-validation via Studio's gltf_importer.inspect_glb_bytes()
    glb_summary = gltf_importer.inspect_glb_bytes(glb_bytes)
    report.meshes = glb_summary.meshes
    report.vertices = glb_summary.vertices
    report.triangles = glb_summary.triangles
    report.bones = glb_summary.bones
    report.skins = glb_summary.skins
    report.materials = glb_summary.materials
    report.embedded_textures = glb_summary.embedded_textures
    if not report.animations and glb_summary.animations:
        report.animations = list(glb_summary.animations)
    return glb_bytes, report


def build_vat_export_manifest(
    glb_bytes_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    *,
    source_name: str = "model",
    instance_count: int = 1,
    vat_fps: float = 30.0,
    include_animation_package: bool = False,
) -> Dict[str, Any]:
    """Build bounded PBR and high-poly instancing metadata for a converted GLB."""
    if isinstance(glb_bytes_or_path, (bytes, bytearray)):
        glb_bytes = bytes(glb_bytes_or_path)
    else:
        glb_bytes = gltf_importer._read_bounded_file(glb_bytes_or_path)
    summary = gltf_importer.inspect_glb_bytes(glb_bytes)
    doc, _blob = gltf_importer._chunks(glb_bytes)

    try:
        requested_instances = int(instance_count)
    except (TypeError, ValueError, OverflowError):
        requested_instances = 1
    requested_instances = max(1, min(1_000_000, requested_instances))
    try:
        safe_source = gltf_importer._safe_stem(source_name)
    except (TypeError, ValueError, OSError):
        safe_source = "model"

    primitive_count = 0
    mesh_count = 0
    for mesh in doc.get("meshes", []):
        if not isinstance(mesh, dict):
            continue
        mesh_count += 1
        primitives = mesh.get("primitives", [])
        if isinstance(primitives, list):
            primitive_count += min(len(primitives), MAX_FBX_NODES - primitive_count)

    # 16-bit index pressure is a useful deterministic high-poly signal for VAT.
    high_poly = summary.vertices > 65535 or summary.triangles > 21845
    pbr_materials = gltf_importer.extract_pbr_material_descriptors(glb_bytes)
    bounds_min = [float(value) if math.isfinite(float(value)) else 0.0 for value in summary.bounds_min]
    bounds_max = [float(value) if math.isfinite(float(value)) else 0.0 for value in summary.bounds_max]
    result = {
        "version": 1,
        "source": safe_source,
        "geometry": {
            "mesh_count": min(mesh_count, MAX_FBX_NODES),
            "primitive_count": min(primitive_count, MAX_FBX_NODES),
            "vertex_count": min(summary.vertices, MAX_VERTICES),
            "triangle_count": min(summary.triangles, MAX_INDICES // 3),
            "bounds_min": bounds_min,
            "bounds_max": bounds_max,
        },
        "pbr_materials": pbr_materials,
        "vat": {
            "supported": True,
            "high_poly": high_poly,
            "strategy": "vat" if high_poly else "skinned",
            "instance_count": requested_instances,
            "vertex_count": min(summary.vertices, MAX_VERTICES),
            "triangle_count": min(summary.triangles, MAX_INDICES // 3),
        },
        "instancing": {
            "enabled": high_poly,
            "mode": "vat" if high_poly else "standard",
            "instance_count": requested_instances,
        },
    }
    try:
        vat_data = gltf_importer.bake_vat_data(glb_bytes, fps=vat_fps)
        result["vat"].update({
            "fps": vat_data["fps"],
            "frame_count": vat_data["frame_count"],
            "texture_width": vat_data["texture_width"],
            "texture_height": vat_data["texture_height"],
            "pixel_format": vat_data["pixel_format"],
            "layout": vat_data["layout"],
            "clips": [{"name": vat_data["clip_name"], "duration_ms": vat_data["duration_ms"], "frame_count": vat_data["frame_count"], "start_frame": 0}],
        })
        if include_animation_package:
            result["vat_animations"] = build_vat_animation_package(glb_bytes, source_name=source_name, fps=vat_fps)
    except (ValueError, TypeError, OverflowError) as exc:
        # Preserve the historical manifest contract.  Runtime VAT support is
        # still true for the converted asset, while the pure-Python bake path
        # reports its own capability separately.
        result["vat"]["bake_supported"] = False
        result["vat"]["warning"] = str(exc)[:240]
    return result


def build_x64_override_recommendation(mesh_info: Any) -> Dict[str, Any]:
    """Validate mesh metadata against the ``renderer_x64`` override contract.

    ``mesh_info`` may be a :class:`GlbModelSummary`-like object, a conversion
    report, a VAT manifest, a GLB validation result, or a plain
    mapping.  The function deliberately returns a report instead of raising so
    import UIs can display every actionable failure at once.
    """
    checks: List[Dict[str, Any]] = []
    check_map: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    warnings: List[str] = []
    missing = object()

    def to_mapping(value: Any) -> Dict[str, Any]:
        if isinstance(value, Mapping):
            return dict(value)
        try:
            converted = asdict(value)
            if isinstance(converted, dict):
                return converted
        except (TypeError, ValueError):
            pass
        result: Dict[str, Any] = {}
        for name in (
            "vertices", "vertex_count", "triangles", "triangle_count", "bones",
            "joints", "joint_count", "bounds_min", "bounds_max", "uvs",
            "has_uvs", "weights", "weights_normalized", "invalid_weight_vertices",
        ):
            try:
                if hasattr(value, name):
                    result[name] = getattr(value, name)
            except (AttributeError, RuntimeError):
                pass
        return result

    root = to_mapping(mesh_info)
    sources: List[Dict[str, Any]] = [root]
    for nested_name in ("metrics", "geometry", "summary", "fbx_report", "qc_report"):
        nested = root.get(nested_name, missing)
        if nested is not missing:
            nested_map = to_mapping(nested)
            if nested_map:
                sources.append(nested_map)

    def find(*names: str) -> Any:
        for source in sources:
            for name in names:
                if name in source and source[name] is not None:
                    return source[name]
        return missing

    def finite_number(value: Any) -> Optional[float]:
        if isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    def finite_count(value: Any) -> Optional[int]:
        number = finite_number(value)
        if number is None or number < 0.0 or not number.is_integer():
            return None
        return int(number)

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

    raw_vertices = find("vertex_count", "vertices", "verts")
    vertex_count = 0 if raw_vertices is missing else finite_count(raw_vertices)
    if vertex_count is None:
        vertex_count = 0
    add_check(
        "vertex_budget",
        0 < vertex_count <= MAX_VERTICES,
        "fail",
        f"vertex count must be in the range 1..{MAX_VERTICES}",
        vertex_count,
    )

    raw_triangles = find("triangle_count", "triangles", "face_count", "faces")
    triangle_count: Optional[int]
    if raw_triangles is missing:
        triangle_count = 0
        add_check("triangle_budget", True, "warn", "triangle count was not supplied", triangle_count)
    else:
        triangle_count = finite_count(raw_triangles)
        triangle_value_valid = triangle_count is not None
        if triangle_count is None:
            triangle_count = 0
        add_check(
            "triangle_budget",
            triangle_value_valid and triangle_count <= MAX_INDICES // 3,
            "fail",
            f"triangle count exceeds the renderer_x64 budget of {MAX_INDICES // 3}",
            triangle_count,
        )

    raw_joints = find("joint_count", "joints", "bone_count", "bones", "skin_joints")
    joint_count = 0 if raw_joints is missing else finite_count(raw_joints)
    joint_value_valid = raw_joints is missing or joint_count is not None
    if joint_count is None:
        joint_count = 0
    add_check(
        "joint_budget",
        joint_value_valid and joint_count <= RENDERER_X64_MAX_JOINTS,
        "fail",
        f"joint count exceeds renderer_x64 limit of {RENDERER_X64_MAX_JOINTS}",
        joint_count,
    )

    # UV presence and channel/count budgets are kept separate so a report can
    # distinguish a missing TEXCOORD_0 from an oversized UV payload.
    raw_uvs = find("uvs", "texcoords", "texcoord_0", "uv_coordinates", "uv_data")
    raw_has_uvs = find("has_uvs", "has_uv", "uv_present", "uvs_present")
    raw_missing_uvs = find("missing_uvs",)
    missing_uv_count = finite_count(raw_missing_uvs) if raw_missing_uvs is not missing else None
    if missing_uv_count is not None:
        has_uvs = missing_uv_count == 0
    elif raw_has_uvs is not missing and isinstance(raw_has_uvs, bool):
        has_uvs = raw_has_uvs
    elif raw_uvs is missing:
        has_uvs = False
    elif isinstance(raw_uvs, bool):
        has_uvs = raw_uvs
    elif isinstance(raw_uvs, Mapping):
        has_uvs = bool(raw_uvs)
    else:
        try:
            has_uvs = len(raw_uvs) > 0
        except TypeError:
            has_uvs = True
    add_check(
        "uv_attributes",
        has_uvs,
        "fail",
        "renderer_x64 requires a valid TEXCOORD_0 UV channel",
        has_uvs,
    )

    raw_uv_count = find("uv_count", "texcoord_count")
    if raw_uv_count is missing:
        if raw_uvs is not missing and not isinstance(raw_uvs, (str, bytes, Mapping, bool)):
            try:
                uv_count = len(raw_uvs)
            except TypeError:
                uv_count = 0
        else:
            uv_count = 0
    else:
        uv_count = finite_count(raw_uv_count)
        uv_count_value_valid = uv_count is not None
        if uv_count is None:
            uv_count = 0
    raw_uv_channels = find("uv_channels", "uv_sets", "texcoord_sets")
    if raw_uv_channels is missing:
        uv_channels = 1 if has_uvs else 0
    elif isinstance(raw_uv_channels, (list, tuple, set)):
        uv_channels = len(raw_uv_channels)
    else:
        uv_channels = finite_count(raw_uv_channels)
        if uv_channels is None:
            uv_channels = 0
    if raw_uv_count is missing:
        uv_count_value_valid = True
    uv_budget_ok = (
        has_uvs
        and uv_count_value_valid
        and uv_count <= MAX_VERTICES
        and 0 < uv_channels <= RENDERER_X64_MAX_UV_CHANNELS
    )
    add_check(
        "uv_budget",
        uv_budget_ok,
        "fail",
        f"UV payload must have 1..{RENDERER_X64_MAX_UV_CHANNELS} channels and no more than {MAX_VERTICES} entries",
        {"count": uv_count, "channels": uv_channels},
    )

    # If actual UV coordinates are present, reject NaN/Inf values without
    # imposing a texture-space range. Mirrored or tiled UVs are valid inputs.
    uv_values_valid = True
    if raw_uvs is not missing and not isinstance(raw_uvs, (str, bytes, bool, Mapping)):
        try:
            uv_rows = raw_uvs if isinstance(raw_uvs, (list, tuple)) else list(raw_uvs)
        except TypeError:
            uv_rows = []
        if len(uv_rows) > MAX_VERTICES:
            uv_values_valid = False
        for row in uv_rows[:MAX_VERTICES]:
            values = row.values() if isinstance(row, Mapping) else row
            if isinstance(values, (str, bytes)) or not hasattr(values, "__iter__"):
                values = (values,)
            try:
                if not all(finite_number(value) is not None for value in values):
                    uv_values_valid = False
            except TypeError:
                uv_values_valid = False
    add_check("uv_values", uv_values_valid, "fail", "UV coordinates must be finite", uv_values_valid)

    raw_weights = find("weights", "skin_weights", "weight_values", "influences")
    raw_normalized = find("weights_normalized", "normalized_weights", "weights_are_normalized")
    raw_invalid_weights = find("invalid_weight_vertices", "invalid_weights")
    invalid_weight_vertices = 0 if raw_invalid_weights is missing else finite_count(raw_invalid_weights)
    if invalid_weight_vertices is None:
        invalid_weight_vertices = 1
    weights_normalized: Optional[bool]
    if raw_normalized is not missing and isinstance(raw_normalized, bool):
        weights_normalized = raw_normalized
    elif raw_weights is missing:
        weights_normalized = joint_count == 0
    else:
        if isinstance(raw_weights, Mapping):
            raw_weights = raw_weights.get("values", raw_weights.get("weights", list(raw_weights.values())))
        if isinstance(raw_weights, (str, bytes)):
            rows: List[Any] = []
        else:
            try:
                rows = list(raw_weights)
            except TypeError:
                rows = [raw_weights]
        if rows and all(finite_number(value) is not None for value in rows):
            rows = [rows]
        weights_normalized = True
        if not rows:
            weights_normalized = False
        for row in rows:
            if isinstance(row, Mapping):
                row = row.values()
            try:
                values = [finite_number(value) for value in row]
            except (TypeError, ValueError):
                values = []
            if not values or any(value is None or value < -1.0e-6 or value > 1.0 + 1.0e-6 for value in values):
                weights_normalized = False
                continue
            total = sum(value for value in values if value is not None)
            if not math.isfinite(total) or abs(total - 1.0) > 5.0e-3:
                weights_normalized = False
    if invalid_weight_vertices:
        weights_normalized = False
    add_check(
        "skin_weights_normalized",
        bool(weights_normalized),
        "fail" if joint_count > 0 or raw_weights is not missing or raw_normalized is not missing else "warn",
        "skinning weights must be finite, non-negative, and sum to one",
        {"normalized": bool(weights_normalized), "invalid_vertices": invalid_weight_vertices},
    )

    # Accept either explicit min/max vectors or a compact bbox/aabb value.
    raw_bounds_min = find("bounds_min", "bbox_min", "aabb_min")
    raw_bounds_max = find("bounds_max", "bbox_max", "aabb_max")
    raw_bbox = find("bbox", "aabb", "bounding_box")
    if (raw_bounds_min is missing or raw_bounds_max is missing) and raw_bbox is not missing:
        bbox_map = raw_bbox if isinstance(raw_bbox, Mapping) else {}
        if bbox_map:
            raw_bounds_min = bbox_map.get("min", bbox_map.get("bounds_min", raw_bounds_min))
            raw_bounds_max = bbox_map.get("max", bbox_map.get("bounds_max", raw_bounds_max))
        else:
            try:
                bbox_values = list(raw_bbox)
            except TypeError:
                bbox_values = []
            if len(bbox_values) == 2:
                raw_bounds_min, raw_bounds_max = bbox_values
            elif len(bbox_values) == 6:
                raw_bounds_min, raw_bounds_max = bbox_values[:3], bbox_values[3:]

    def vector3(value: Any) -> Optional[List[float]]:
        if isinstance(value, Mapping):
            value = [value.get("x"), value.get("y"), value.get("z")]
        try:
            values = list(value)
        except (TypeError, ValueError):
            return None
        if len(values) != 3:
            return None
        result = [finite_number(item) for item in values]
        return [float(item) for item in result] if all(item is not None for item in result) else None

    bounds_min = vector3(raw_bounds_min) if raw_bounds_min is not missing else None
    bounds_max = vector3(raw_bounds_max) if raw_bounds_max is not missing else None
    bounds_valid = (
        bounds_min is not None
        and bounds_max is not None
        and all(bounds_min[index] <= bounds_max[index] for index in range(3))
    )
    safe_bounds_min = bounds_min if bounds_min is not None else [0.0, 0.0, 0.0]
    safe_bounds_max = bounds_max if bounds_max is not None else [0.0, 0.0, 0.0]
    add_check(
        "bounds_valid",
        bounds_valid,
        "fail",
        "bounding box must contain three finite min/max values in ascending order",
        {"min": safe_bounds_min, "max": safe_bounds_max},
    )

    up_axis = find("up_axis", "upAxis")
    axis_name = str(up_axis).strip().lower() if up_axis is not missing else "z"
    ground_axis = 1 if axis_name in ("y", "y_up", "y-up") else 2
    source_min = float(safe_bounds_min[ground_axis])
    tolerance_raw = find("grounding_tolerance", "ground_tolerance")
    tolerance = finite_number(tolerance_raw) if tolerance_raw is not missing else 1.0e-4
    if tolerance is None or tolerance < 0.0:
        tolerance = 1.0e-4
    raw_offset = find("grounding_offset", "z_offset", "grounded_offset")
    offset = -source_min if raw_offset is missing else finite_number(raw_offset)
    if offset is None:
        offset = 0.0
    grounded_min = source_min + offset
    grounded = bounds_valid and abs(grounded_min) <= tolerance
    add_check(
        "grounding_offset",
        grounded,
        "fail",
        "grounding offset must place the model base on z=0",
        offset,
    )

    raw_scale = find("scale", "import_scale", "model_scale")
    scale = finite_number(raw_scale) if raw_scale is not missing else 1.0
    if scale is None:
        scale = 1.0
    scale = max(0.01, min(100.0, scale))
    raw_roughness = find("roughness")
    roughness = finite_number(raw_roughness) if raw_roughness is not missing else 0.75
    if roughness is None:
        roughness = 0.75
    raw_metallic = find("metallic")
    metallic = finite_number(raw_metallic) if raw_metallic is not missing else 0.0
    if metallic is None:
        metallic = 0.0
    recommended_override = {
        "renderer": "renderer_x64",
        "scale": scale,
        "z_offset": float(offset),
        "grounding_offset": float(offset),
        "shadow_cast": True,
        "roughness": max(0.04, min(1.0, roughness)),
        "metallic": max(0.0, min(1.0, metallic)),
    }
    metrics = {
        "vertex_count": vertex_count,
        "vertices": vertex_count,
        "triangle_count": triangle_count,
        "joint_count": joint_count,
        "bones": joint_count,
        "max_joints": RENDERER_X64_MAX_JOINTS,
        "has_uvs": has_uvs,
        "uv_count": uv_count,
        "uv_channels": uv_channels,
        "weights_normalized": bool(weights_normalized),
        "invalid_weight_vertices": invalid_weight_vertices,
        "bounds_min": list(safe_bounds_min),
        "bounds_max": list(safe_bounds_max),
        "grounded": grounded,
        "grounded_min_z": grounded_min,
        "grounding_offset": float(offset),
    }
    passed = not errors
    report = {
        "version": 2,
        "renderer": "renderer_x64",
        "valid": passed,
        "passed": passed,
        "status": "fail" if errors else ("warn" if warnings else "pass"),
        "checks": checks,
        "check_map": check_map,
        "metrics": metrics,
        "recommended_override": recommended_override,
        "override": copy.deepcopy(recommended_override),
        "grounded": grounded,
        "recommended_z_offset": float(offset),
        "grounding": {
            "source_min_z": source_min,
            "offset": float(offset),
            "grounded_min_z": grounded_min,
            "tolerance": tolerance,
        },
        "warnings": warnings,
        "errors": errors,
    }
    json.dumps(report, allow_nan=False)
    return report


def build_glb_lod_variants(
    glb_bytes_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    *,
    ratios: Sequence[float] = (1.0, 0.5, 0.25),
    min_triangles: int = 1,
) -> List[Dict[str, Any]]:
    """Generate validated LOD metadata/geometry for an FBX-produced GLB."""
    lod_manifest = gltf_importer.generate_mesh_lods(glb_bytes_or_path, ratios=ratios)
    variants: List[Dict[str, Any]] = []
    for entry in lod_manifest["lods"]:
        if entry["triangles"] < max(1, int(min_triangles)):
            continue
        variants.append({
            "level": entry["level"],
            "ratio": entry["target_ratio"],
            "vertices": entry["vertices"],
            "triangles": entry["triangles"],
            "reduction_ratio": entry["reduction_ratio"],
            "bounds_min": entry["bounds_min"],
            "bounds_max": entry["bounds_max"],
            "primitives": entry.get("primitives", []),
            "validated": True,
        })
    return variants


def build_vat_animation_package(
    glb_bytes_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    *,
    source_name: str = "model",
    fps: float = 30.0,
    max_frames: int = 240,
    max_tex_width: int = 2048,
    include_data: bool = False,
) -> Dict[str, Any]:
    """Package static and animated clips using the shared frame-major VAT layout."""
    raw = bytes(glb_bytes_or_path) if isinstance(glb_bytes_or_path, (bytes, bytearray)) else gltf_importer._read_bounded_file(glb_bytes_or_path)
    doc, _blob = gltf_importer._chunks(raw)
    summary = gltf_importer.inspect_glb_bytes(raw)
    safe_width = max(64, min(4096, int(max_tex_width)))
    clips: List[Dict[str, Any]] = []
    animations = doc.get("animations", [])
    if not animations:
        animations = [None]
    frame_cursor = 0
    for index, animation in enumerate(animations):
        data = gltf_importer.bake_vat_data(raw, animation_index=index, fps=fps, max_frames=max_frames)
        width = min(safe_width, max(1, data["texture_width"]))
        rows_per_frame = (data["texture_width"] + width - 1) // width
        frame_count = data["frame_count"]
        clip_entry = {
            "name": data["clip_name"] if animation is not None else "static_identity_pose",
            "duration_ms": data["duration_ms"],
            "frame_count": frame_count,
            "start_frame": frame_cursor,
            "fps": data["fps"],
            "texture_width": width,
            "rows_per_frame": rows_per_frame,
            "warnings": data["warnings"],
        }
        if include_data:
            clip_entry["bake"] = data
        clips.append(clip_entry)
        frame_cursor += frame_count * rows_per_frame
    return {
        "version": 1,
        "source": gltf_importer._safe_stem(source_name),
        "vat_bake_ready": summary.vertices <= MAX_VERTICES and summary.bones <= 72 and len(doc.get("meshes", [])) <= 64,
        "pixel_format": "R32G32B32_FLOAT",
        "atlas": {"texture_width": safe_width, "texture_height": max(1, frame_cursor), "rows_per_frame": max((clip["rows_per_frame"] for clip in clips), default=1), "row_order": "frame-major"},
        "clips": clips,
        "geometry": {"vertex_count": summary.vertices, "triangle_count": summary.triangles},
    }


def evaluate_glb_qc(
    glb_bytes_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    *,
    fbx_report: Optional[FbxConversionReport] = None,
    vat_check: Optional[Dict[str, Any]] = None,
) -> FbxQcReport:
    """Adapt the shared glTF QC report to FBX conversion terminology."""
    try:
        raw = bytes(glb_bytes_or_path) if isinstance(glb_bytes_or_path, (bytes, bytearray)) else gltf_importer._read_bounded_file(glb_bytes_or_path)
        summary = gltf_importer.inspect_glb_bytes(raw)
        doc, _blob = gltf_importer._chunks(raw)
        shared = gltf_importer.generate_asset_qc_report(raw, max_bones=72)
        attrs = [p.get("attributes", {}) for m in doc.get("meshes", []) for p in m.get("primitives", [])]
        has_uvs = bool(attrs) and all("TEXCOORD_0" in a for a in attrs)
        has_normals = bool(attrs) and all("NORMAL" in a for a in attrs)
        vat_compatible = summary.bones <= 72 and len(doc.get("meshes", [])) <= 64
        if vat_check is not None and vat_check.get("available") and not (vat_check.get("parsed") and vat_check.get("vat_bake_ok")):
            vat_compatible = False
        errors = list(shared.get("errors", []))
        warnings = list(shared.get("warnings", []))
        if not has_uvs:
            warnings.append("one or more primitives lack TEXCOORD_0")
        if not has_normals:
            warnings.append("one or more primitives lack NORMAL")
        if not vat_compatible:
            warnings.append("asset exceeds VAT runtime compatibility limits")
        return FbxQcReport(
            passed=not errors,
            errors=errors,
            warnings=warnings,
            metrics={"vertices": summary.vertices, "triangles": summary.triangles, "sub_meshes": len(doc.get("meshes", [])), "bones": summary.bones, "skins": summary.skins, "animations": len(summary.animations), "u32_index_required": summary.vertices > 65535, "has_uvs": has_uvs, "has_normals": has_normals, "vat_compatible": vat_compatible},
        )
    except (ValueError, TypeError, OSError) as exc:
        return FbxQcReport(passed=False, errors=[str(exc)[:300]], metrics={})


# ---------------------------------------------------------------------------
# Optional 32-bit mmr_engine.dll VAT & Skeletal Preflight Validator
# ---------------------------------------------------------------------------

_VAT_CHECK_SCRIPT = r"""
import ctypes, json, sys
from pathlib import Path

dll_path, glb_path = sys.argv[1], sys.argv[2]
glb = Path(glb_path).read_bytes()
dll = ctypes.CDLL(dll_path)

dll.mmr_engine_init.argtypes = []
dll.mmr_engine_init.restype = ctypes.c_int32
dll.mmr_engine_shutdown.argtypes = []
dll.mmr_engine_shutdown.restype = None

dll.mmr_mdx_parse_memory.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p)]
dll.mmr_mdx_parse_memory.restype = ctypes.c_int32
dll.mmr_mdx_destroy.argtypes = [ctypes.c_void_p]
dll.mmr_mdx_destroy.restype = None
dll.mmr_mdx_get_mesh_geometry.argtypes = [
    ctypes.c_void_p, ctypes.c_uint32,
    ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
    ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
]
dll.mmr_mdx_get_mesh_geometry.restype = ctypes.c_int32
dll.mmr_mdx_eval_pose_blend.argtypes = [
    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_float,
    ctypes.c_uint32, ctypes.c_float, ctypes.c_float,
    ctypes.POINTER(ctypes.c_float), ctypes.c_uint32,
]
dll.mmr_mdx_eval_pose_blend.restype = ctypes.c_uint32
dll.mmr_engine_bake_glb_vat_archetype.argtypes = [
    ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_float, ctypes.c_uint32,
]
dll.mmr_engine_bake_glb_vat_archetype.restype = ctypes.c_int32

res = {"available": True, "parsed": False, "vert_count": 0, "index_count": 0, "pose_bones": 0, "vat_bake_ok": False, "error": ""}
dll.mmr_engine_init()
try:
    buf = (ctypes.c_ubyte * len(glb)).from_buffer_copy(glb)
    model = ctypes.c_void_p(0)
    ok_parse = int(dll.mmr_mdx_parse_memory(ctypes.cast(buf, ctypes.c_void_p), len(glb), ctypes.byref(model)))
    if ok_parse and model.value:
        res["parsed"] = True
        total_v = 0
        total_i = 0
        sub_n = 0
        for mi in range(64):
            vc = ctypes.c_uint32(0)
            ic = ctypes.c_uint32(0)
            if not int(dll.mmr_mdx_get_mesh_geometry(model, mi, None, 0, ctypes.byref(vc), None, 0, ctypes.byref(ic))):
                break
            if vc.value == 0 and ic.value == 0:
                break
            total_v += int(vc.value)
            total_i += int(ic.value)
            sub_n += 1
        res["sub_meshes"] = sub_n
        res["vert_count"] = total_v
        res["index_count"] = total_i
        mats = (ctypes.c_float * (128 * 16))()
        res["pose_bones"] = int(dll.mmr_mdx_eval_pose_blend(model, 0, 0.0, 0, 100.0, 0.5, mats, 128))
        dll.mmr_mdx_destroy(model)
        res["vat_bake_ok"] = bool(dll.mmr_engine_bake_glb_vat_archetype(9001, ctypes.cast(buf, ctypes.c_void_p), len(glb), 0, 0, 30.0, 30))
    else:
        res["error"] = "mmr_mdx_parse_memory returned 0"
finally:
    dll.mmr_engine_shutdown()
print(json.dumps(res, ensure_ascii=False))
"""


def _locate_32bit_runtime(tools_dir: Optional[Union[os.PathLike[str], str]] = None) -> Tuple[Optional[Path], Optional[Path]]:
    candidates: List[Path] = []
    if tools_dir:
        candidates.append(Path(tools_dir))
    # Package root -> tools/
    pkg_root = Path(__file__).resolve().parents[2]
    candidates.append(pkg_root / "tools")
    if getattr(sys, "frozen", False):
        candidates.insert(0, Path(sys.executable).resolve().parent / "tools")
    for td in candidates:
        py32 = td / "python314-32" / "python.exe"
        dll = td / "runtime_sdk" / "bin" / "mmr_engine.dll"
        if py32.is_file() and dll.is_file():
            return py32, dll
    return None, None


def run_vat_bake_preflight(
    glb_bytes: bytes,
    *,
    tools_dir: Optional[Union[os.PathLike[str], str]] = None,
    timeout_sec: float = 20.0,
) -> Dict[str, Any]:
    """Optionally validate converted GLB bytes against real 32-bit `mmr_engine.dll` (parse + pose blend + VAT bake)."""
    py32, dll = _locate_32bit_runtime(tools_dir)
    if py32 is None or dll is None:
        return {
            "available": False,
            "parsed": False,
            "vert_count": 0,
            "index_count": 0,
            "pose_bones": 0,
            "vat_bake_ok": False,
            "error": "32-bit python314-32 or mmr_engine.dll not found",
        }
    with tempfile.TemporaryDirectory() as td:
        glb_tmp = Path(td) / "preflight.glb"
        glb_tmp.write_bytes(glb_bytes)
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = "0"
        try:
            proc = subprocess.run(
                [str(py32), "-s", "-S", "-B", "-c", _VAT_CHECK_SCRIPT, str(dll), str(glb_tmp)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=timeout_sec,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "available": True,
                "parsed": False,
                "vert_count": 0,
                "index_count": 0,
                "pose_bones": 0,
                "vat_bake_ok": False,
                "error": f"preflight timed out after {timeout_sec}s",
            }
        if proc.returncode != 0:
            return {
                "available": True,
                "parsed": False,
                "vert_count": 0,
                "index_count": 0,
                "pose_bones": 0,
                "vat_bake_ok": False,
                "error": (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:300],
            }
        for line in reversed(proc.stdout.splitlines()):
            s = line.strip()
            if s.startswith("{") and s.endswith("}"):
                try:
                    return json.loads(s)
                except json.JSONDecodeError:
                    pass
        return {
            "available": True,
            "parsed": False,
            "vert_count": 0,
            "index_count": 0,
            "pose_bones": 0,
            "vat_bake_ok": False,
            "error": "no JSON output from 32-bit mmr_engine.dll preflight",
        }


# ---------------------------------------------------------------------------
# High-Level File Conversion & Studio Project Importer
# ---------------------------------------------------------------------------

def convert_fbx_file_to_glb(
    fbx_path: Union[os.PathLike[str], str],
    out_glb_path: Union[os.PathLike[str], str],
    *,
    scale: str = "auto",
    bake_vat_check: bool = False,
    tools_dir: Optional[Union[os.PathLike[str], str]] = None,
    generate_lods: bool = False,
    lod_ratios: Sequence[float] = (1.0, 0.5, 0.25),
    include_vat: bool = False,
    include_qc: bool = False,
) -> Dict[str, Any]:
    src = validate_safe_fs_path(fbx_path, must_exist=True)
    dst = validate_safe_fs_path(out_glb_path, must_exist=False)
    if dst.suffix.lower() != ".glb":
        raise ValueError(f"output path must end with .glb: {dst}")
    raw = _read_bounded_fbx_file(src)
    stem = gltf_importer._safe_stem(src)
    glb_bytes, report = convert_fbx_bytes_to_glb(raw, scale=scale, source_name=stem)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(glb_bytes)
    glb_summary = gltf_importer.inspect_glb_bytes(glb_bytes)
    result: Dict[str, Any] = {
        "source": dst.name,
        "source_fbx": src.name,
        "output_glb": str(dst.resolve()),
        "glb_bytes": len(glb_bytes),
        "summary": asdict(glb_summary),
        "fbx_report": asdict(report),
        "vat_manifest": build_vat_export_manifest(glb_bytes, source_name=stem),
    }
    if bake_vat_check:
        result["vat_check"] = run_vat_bake_preflight(glb_bytes, tools_dir=tools_dir)
    if generate_lods:
        result["lods"] = build_glb_lod_variants(glb_bytes, ratios=lod_ratios)
    if include_vat:
        result["vat_animations"] = build_vat_animation_package(glb_bytes, source_name=stem, include_data=True)
    if include_qc:
        result["qc_report"] = asdict(evaluate_glb_qc(glb_bytes, fbx_report=report, vat_check=result.get("vat_check")))
    return result


def import_fbx_to_project(
    fbx_path: Union[os.PathLike[str], str],
    project: Union[os.PathLike[str], str],
    *,
    scale: str = "auto",
    bake_vat_check: bool = False,
    tools_dir: Optional[Union[os.PathLike[str], str]] = None,
    generate_lods: bool = False,
    lod_ratios: Sequence[float] = (1.0, 0.5, 0.25),
    include_vat: bool = False,
    include_qc: bool = False,
) -> Dict[str, Any]:
    src = validate_safe_fs_path(fbx_path, must_exist=True)
    proj = validate_safe_fs_path(project, must_exist=False)
    raw = _read_bounded_fbx_file(src)
    stem = gltf_importer._safe_stem(src)

    # Validate EVERY intermediate directory and target path BEFORE resolving (blocks proj/assets/models NTFS Junctions)
    assets_raw = validate_safe_fs_path(proj / "assets", must_exist=False)
    models_raw = validate_safe_fs_path(assets_raw / "models", must_exist=False)
    glb_raw = validate_safe_fs_path(models_raw / f"{stem}.glb", must_exist=False)
    meta_raw = validate_safe_fs_path(models_raw / f"{stem}.glb.meta.json", must_exist=False)

    glb_bytes, report = convert_fbx_bytes_to_glb(raw, scale=scale, source_name=stem)

    models_raw.mkdir(parents=True, exist_ok=True)
    validate_safe_fs_path(models_raw, must_exist=False)
    proj_res = proj.resolve()
    out_dir = models_raw.resolve()
    glb_path = glb_raw.resolve()
    meta_path = meta_raw.resolve()
    if not out_dir.is_relative_to(proj_res) or glb_path.parent != out_dir or meta_path.parent != out_dir:
        raise ValueError("unsafe output path escapes project directory")
    glb_path.write_bytes(glb_bytes)

    glb_summary = gltf_importer.inspect_glb_bytes(glb_bytes)
    manifest: Dict[str, Any] = {
        "source": glb_path.name,
        "source_fbx": src.name,
        "converted_from": "fbx",
        "glb_bytes": len(glb_bytes),
        "summary": asdict(glb_summary),
        "fbx_report": asdict(report),
        "vat_manifest": build_vat_export_manifest(glb_bytes, source_name=stem),
    }
    if bake_vat_check:
        manifest["vat_check"] = run_vat_bake_preflight(glb_bytes, tools_dir=tools_dir)
    if generate_lods:
        manifest["lods"] = build_glb_lod_variants(glb_bytes, ratios=lod_ratios)
    if include_vat:
        manifest["vat_animations"] = build_vat_animation_package(glb_bytes, source_name=stem, include_data=True)
    if include_qc:
        manifest["qc_report"] = asdict(evaluate_glb_qc(glb_bytes, fbx_report=report, vat_check=manifest.get("vat_check")))
    meta_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    return manifest


def generate_mesh_lods(
    glb_bytes_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    *,
    ratios: Sequence[float] = (1.0, 0.5, 0.25),
    max_lods: int = 4,
) -> Dict[str, Any]:
    """FBX-facing alias for the shared seam-aware GLB LOD generator."""
    return gltf_importer.generate_mesh_lods(glb_bytes_or_path, ratios=ratios, max_lods=max_lods)


def generate_asset_qc_report(
    glb_bytes_or_path: Union[bytes, bytearray, os.PathLike[str], str],
    *,
    max_triangles: int = 50_000,
    max_bones: int = 72,
) -> Dict[str, Any]:
    """Return the shared JSON QC report for a converted FBX GLB."""
    return gltf_importer.generate_asset_qc_report(glb_bytes_or_path, max_triangles=max_triangles, max_bones=max_bones)


bake_vat_data = gltf_importer.bake_vat_data
bake_vat_animation_package = build_vat_animation_package


__all__ = [
    "FBX_BINARY_MAGIC",
    "FBX_TICK_PER_SEC",
    "FbxConversionReport",
    "FbxQcReport",
    "FbxNode",
    "MAX_DECOMPRESSED_BYTES",
    "MAX_FBX_BYTES",
    "RENDERER_X64_MAX_JOINTS",
    "RENDERER_X64_MAX_UV_CHANNELS",
    "convert_fbx_bytes_to_glb",
    "convert_fbx_file_to_glb",
    "build_vat_export_manifest",
    "build_x64_override_recommendation",
    "build_glb_lod_variants",
    "build_vat_animation_package",
    "bake_vat_animation_package",
    "bake_vat_data",
    "extract_pbr_material_descriptors",
    "import_fbx_to_project",
    "parse_fbx_bytes",
    "run_vat_bake_preflight",
    "evaluate_glb_qc",
    "generate_asset_qc_report",
    "generate_mesh_lods",
    "validate_safe_fs_path",
]
