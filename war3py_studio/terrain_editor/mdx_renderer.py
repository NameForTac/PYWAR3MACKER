"""魔兽3 MPQ 资源读取、BLP1 贴图解码与 3D MDX 单位模型软件光栅渲染器。

零外部 DLL 依赖（兼容 64 位 Python 与 PyInstaller 单文件打包），优先读取
地图 resource/ 与项目 assets/ 中的自定义模型贴图，其次回退到魔兽客户端 MPQ。
"""

from __future__ import annotations

import bz2
import io
import math
import struct
import zlib
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .store import OWNER_COLOR_MAP, PlacedUnit, W3eMap

# ════════════════════════════════════════════════════════════════════════════
# 1. 纯 Python MPQ v1 档案读取器（缓存 Hash Table & Block Table）
# ════════════════════════════════════════════════════════════════════════════


from .blp_codec import decode_blp1 as _decode_blp1, encode_blp1
from .mpq_archive import MpqArchive


def decode_blp1(data: bytes) -> Optional[Image.Image]:
    """Read the separate first-mip alpha plane of paletted BLP1 textures."""
    if not data or len(data) < 156 or data[:4] != b"BLP1":
        return _decode_blp1(data)
    compression, bits, width, height = struct.unpack_from("<4I", data, 4)
    if compression != 1 or bits not in (1, 4, 8):
        # Includes zero-bit textures, which have no separate alpha plane.
        return _decode_blp1(data)
    offset = struct.unpack_from("<I", data, 28)[0]
    size = struct.unpack_from("<I", data, 92)[0]
    count = width * height
    packed = (count * bits + 7) // 8
    if (not count or count > 4096 * 4096 or offset < 156 + 1024
            or size < count + packed or offset + size > len(data)):
        return _decode_blp1(data)
    palette = np.frombuffer(data, np.uint8, 1024, 156).reshape(256, 4)
    indices = np.frombuffer(data, np.uint8, count, offset)
    rgba = np.empty((count, 4), np.uint8)
    rgba[:, :3] = palette[indices, 2::-1]
    alpha = np.frombuffer(data, np.uint8, packed, offset + count)
    if bits == 1:
        alpha = np.unpackbits(alpha, bitorder="little", count=count) * 255
    elif bits == 4:
        alpha = np.column_stack((alpha & 15, alpha >> 4)).ravel()[:count] * 17
    rgba[:, 3] = alpha
    return Image.fromarray(rgba.reshape(height, width, 4))

# ════════════════════════════════════════════════════════════════════════════
# 3. 魔兽3 MDX v800 模型网格解析
# ════════════════════════════════════════════════════════════════════════════

_SKIP_TEX_KEYWORDS = ("gutz", "ribbon", "scream", "shadow", "cloud", "flare", "beam", "shockwave", "smoke")


@dataclass
class MdxTrack:
    """MDX 关键帧轨道（支持 KGTR/KGRT/KGSC/KGAO 与全局序列 GLBS）。"""

    line_type: int           # 0=DontInterp, 1=Linear, 2=Hermite, 3=Bezier
    global_seq_id: int       # -1 表示普通序列轨道，>=0 表示全局序列索引
    times: np.ndarray        # (K,) int32
    vals: np.ndarray         # (K, D) float32, or uint32 for KMTF


@dataclass
class MdxNode:
    """MDX 骨骼/辅助节点（BONE / HELP）。"""

    obj_id: int
    parent_id: int
    pivot: np.ndarray        # (3,) float32
    flags: int
    kgtr: Optional[MdxTrack] = None
    kgrt: Optional[MdxTrack] = None
    kgsc: Optional[MdxTrack] = None
    name: str = ""
    kind: str = "bone"


@dataclass
class MdxAttachment:
    name: str
    obj_id: int
    parent_id: int
    flags: int
    pivot: np.ndarray
    attachment_id: int
    path: str


@dataclass
class MdxSequence:
    """MDX 动作序列（SEQS）。"""

    name: str
    start_ms: int
    end_ms: int
    non_looping: bool = False


@dataclass
class MdxGeosetAnim:
    """MDX 几何组可见度动画（GEOA）。"""

    geoset_id: int
    default_alpha: float
    kgao: Optional[MdxTrack] = None
    default_color: Tuple[float, float, float] = (1.0, 1.0, 1.0)
    kgac: Optional[MdxTrack] = None


@dataclass
class MdxMaterialLayer:
    tex_path: str
    replaceable_id: int = 0
    filter_mode: int = 0  # Opaque, Transparent, Blend, Additive, AddAlpha, Modulate, Modulate2x
    shading_flags: int = 0
    alpha: float = 1.0
    kmta: Optional[MdxTrack] = None
    tvertex_anim_id: int = -1
    kmtf: Optional[MdxTrack] = None
    texture_id: int = 0
    coord_id: int = 0


@dataclass
class MdxTexAnim:
    ktat: Optional[MdxTrack] = None
    ktar: Optional[MdxTrack] = None
    ktas: Optional[MdxTrack] = None


@dataclass
class MdxLight:
    node_id: int
    light_type: int
    atten_start: float
    atten_end: float
    color_rgb: Tuple[float, float, float]
    intensity: float
    amb_color_rgb: Tuple[float, float, float]
    amb_intensity: float
    klai: Optional[MdxTrack] = None
    klac: Optional[MdxTrack] = None
    klbi: Optional[MdxTrack] = None
    klbc: Optional[MdxTrack] = None
    klav: Optional[MdxTrack] = None


@dataclass
class MdxParticleEmitter2:
    node_id: int
    speed: float
    variation: float
    latitude: float
    gravity: float
    lifespan: float
    emission_rate: float
    length: float
    width: float
    filter_mode: int
    rows: int
    cols: int
    tex_path: str
    replaceable_id: int
    segment_colors: Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]
    segment_alphas: Tuple[float, float, float]
    segment_scales: Tuple[float, float, float]
    kp2e: Optional[MdxTrack] = None
    kp2v: Optional[MdxTrack] = None


@dataclass
class MdxRibbonEmitter:
    node_id: int
    height_above: float
    height_below: float
    alpha: float
    color_rgb: Tuple[float, float, float]
    lifespan: float
    tex_path: str
    filter_mode: int


@dataclass
class MdxTexturedGeoset:
    """用于 OpenGL GPU 真实 UV 贴图与骨骼蒙皮渲染的单个 MDX 几何组。"""

    verts: np.ndarray        # (I, 3) float32 展开三角形顶点（默认 Stand 首帧姿势）
    norms: np.ndarray        # (I, 3) float32 展开顶点法线
    uvs: np.ndarray          # (I, 2) float32 展开贴图 UV
    tex_path: str            # BLP 贴图路径（空字符串表示纯队伍色）
    is_team_color: bool      # 是否为纯队伍色层
    has_team_layer: bool = False  # 材质底层是否含 TeamColor（Alpha 透明区域透出队伍色）
    geoset_id: int = 0
    filter_mode: int = 0
    two_sided: bool = False
    unshaded: bool = False
    bind_verts: Optional[np.ndarray] = None  # (V, 3) float32 绑定姿势顶点
    bind_norms: Optional[np.ndarray] = None  # (V, 3) float32 绑定姿势法线
    indices: Optional[np.ndarray] = None     # (I,) int32 展开索引
    gndx: Optional[np.ndarray] = None        # (V,) int32 每顶点所属矩阵组
    matrix_groups: Optional[List[List[int]]] = None  # 每矩阵组对应的骨骼 obj_id 列表
    is_team_glow: bool = False
    no_depth_test: bool = False
    no_depth_set: bool = False
    layers: List[MdxMaterialLayer] = field(default_factory=list)

    _faces: Optional[np.ndarray] = field(default=None, init=False, repr=False, compare=False)

    def triangle_faces(self, count):
        if self._faces is None or len(self._faces) != count // 3:
            self._faces = np.arange(count // 3 * 3, dtype=np.int32).reshape(-1, 3)
            self._faces.setflags(write=False)
        return self._faces


def _parse_mdx_track(buf: bytes, pos: int, dim: int) -> Tuple[Optional[MdxTrack], int]:
    """解析单个 MDX 关键帧轨道（pos 指向 4 字节 tag 之后的 count 字段）。"""
    if pos + 12 > len(buf):
        return None, len(buf)
    is_texture = buf[pos - 4 : pos] == b"KMTF"
    kcnt, ltype, gsid = struct.unpack_from("<IIi", buf, pos)
    pos += 12
    tan_mult = 3 if ltype >= 2 else 1
    stride = 4 + dim * 4 * tan_mult
    if kcnt == 0 or pos + kcnt * stride > len(buf):
        return None, min(len(buf), pos + kcnt * stride)
    times = np.empty(kcnt, dtype=np.int32)
    vals = np.empty((kcnt, dim), dtype=np.uint32 if is_texture else np.float32)
    fmt_val = f"<{dim}I" if is_texture else f"<{dim}f"
    for i in range(kcnt):
        times[i] = struct.unpack_from("<i", buf, pos)[0]
        vals[i] = struct.unpack_from(fmt_val, buf, pos + 4)
        pos += stride
    return MdxTrack(line_type=int(ltype), global_seq_id=int(gsid), times=times, vals=vals), pos


def _sized_blocks(buf: bytes, pos: int = 0, count: Optional[int] = None) -> Iterator[bytes]:
    """Yield complete inclusive-size blocks, bounded by the enclosing record."""
    while pos + 4 <= len(buf) and (count is None or count > 0):
        size = struct.unpack_from("<I", buf, pos)[0]
        if size < 4 or pos + size > len(buf):
            break
        yield buf[pos : pos + size]
        pos += size
        if count is not None:
            count -= 1


def _tracks(block: bytes, pos: int, dimensions: Dict[bytes, int]) -> Dict[bytes, MdxTrack]:
    result = {}
    while pos + 16 <= len(block):
        tag = bytes(block[pos : pos + 4])
        if tag not in dimensions:
            break
        track, pos = _parse_mdx_track(block, pos + 4, dimensions[tag])
        if track is not None:
            result[tag] = track
    return result


def _parse_materials(chunk: bytes, texs: List[Tuple[int, str]]) -> List[List[MdxMaterialLayer]]:
    materials = []
    for material in _sized_blocks(chunk):
        layers: List[MdxMaterialLayer] = []
        materials.append(layers)
        pos = material.find(b"LAYS")
        if pos < 0 or pos + 8 > len(material):
            continue
        count = struct.unpack_from("<I", material, pos + 4)[0]
        for layer in _sized_blocks(material, pos + 8, count):
            if len(layer) < 28:
                continue
            mode, flags, tid, anim, coord, alpha = struct.unpack_from("<IIIiIf", layer, 4)
            rep, path = texs[tid] if tid < len(texs) else (0, "")
            tracks = _tracks(layer, 28, {b"KMTA": 1, b"KMTF": 1})
            layers.append(MdxMaterialLayer(
                path, rep, mode, flags, alpha, tracks.get(b"KMTA"), anim,
                tracks.get(b"KMTF"), tid, coord,
            ))
    return materials


def _primary_layer(layers: List[MdxMaterialLayer], texs: List[Tuple[int, str]]) -> MdxMaterialLayer:
    if not layers:
        rep, path = texs[0] if texs else (0, "")
        return MdxMaterialLayer(path, rep)
    # A diffuse texture over a TeamColor base remains the legacy primary.
    if layers[0].replaceable_id == 1:
        return next((layer for layer in layers if layer.replaceable_id == 0), layers[0])
    return layers[0]


def _skip_plane(layer: MdxMaterialLayer) -> bool:
    if layer.replaceable_id == 2:
        return False
    path = layer.tex_path.lower()
    # A generic "blood" substring also matches BloodElf and BloodMage skins.
    stem = path.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return (
        any(kw in path for kw in _SKIP_TEX_KEYWORDS)
        or "splat" in stem or "guts" in stem
        or stem.rstrip("0123456789_-").endswith("blood")
    )


def _eval_mdx_track(
    track: Optional[MdxTrack],
    t_ms: float,
    seq_start: int,
    seq_end: int,
    global_seqs: Sequence[int],
    global_time_ms: float,
    default_val: np.ndarray,
    is_quat: bool = False,
) -> np.ndarray:
    """在指定动作区间 [seq_start, seq_end] 或全局序列内插值求值关键帧轨道。"""
    if track is None or len(track.times) == 0:
        return default_val

    times = track.times
    vals = track.vals
    if 0 <= track.global_seq_id < len(global_seqs) and global_seqs[track.global_seq_id] > 0:
        dur = float(global_seqs[track.global_seq_id])
        t_eval = global_time_ms % dur
        i0, i1 = 0, len(times)
    else:
        # 仅采样落在当前动作序列 [seq_start, seq_end] 内的关键帧
        i0 = int(np.searchsorted(times, seq_start, side="left"))
        i1 = int(np.searchsorted(times, seq_end, side="right"))
        if i0 >= i1:
            # Keep the sequence's static value (GEOA.default_alpha for KGAO).
            # A terminal Birth/Death key belongs only to that sequence.
            return default_val
        t_eval = t_ms

    if t_eval <= times[i0]:
        return vals[i0]
    if t_eval >= times[i1 - 1]:
        return vals[i1 - 1]

    idx = int(np.searchsorted(times[i0:i1], t_eval, side="right")) + i0
    k0 = max(i0, idx - 1)
    k1 = min(i1 - 1, idx)
    if k0 == k1 or track.line_type == 0:
        return vals[k0]

    dt = float(times[k1] - times[k0])
    if dt <= 1e-5:
        return vals[k0]
    u = (t_eval - float(times[k0])) / dt
    v0 = vals[k0]
    v1 = vals[k1]
    if not is_quat:
        return v0 * (1.0 - u) + v1 * u

    # 四元数球面线性插值（SLERP，自动取最短弧）
    dot = float(v0[0] * v1[0] + v0[1] * v1[1] + v0[2] * v1[2] + v0[3] * v1[3])
    if dot < 0.0:
        v1 = -v1
        dot = -dot
    if dot > 0.9995:
        q = v0 * (1.0 - u) + v1 * u
        n = float(np.linalg.norm(q))
        return q / n if n > 1e-6 else default_val
    theta_0 = math.acos(min(1.0, max(-1.0, dot)))
    sin_0 = math.sin(theta_0)
    if abs(sin_0) < 1e-6:
        return v0
    s0 = math.sin((1.0 - u) * theta_0) / sin_0
    s1 = math.sin(u * theta_0) / sin_0
    return v0 * s0 + v1 * s1


def _quat_to_rot3(q: np.ndarray) -> np.ndarray:
    x, y, z, w = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n > 1e-6:
        inv = 1.0 / n
        x *= inv; y *= inv; z *= inv; w *= inv
    else:
        return np.eye(3, dtype=np.float32)
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return np.array(
        [
            [1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy)],
            [2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx)],
            [2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy)],
        ],
        dtype=np.float32,
    )


_IDENT_T = np.array([0.0, 0.0, 0.0], dtype=np.float32)
_IDENT_Q = np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float32)
_IDENT_S = np.array([1.0, 1.0, 1.0], dtype=np.float32)
_IDENT_M4 = np.eye(4, dtype=np.float32)


def _pick_stand_sequence(seqs: Sequence[MdxSequence], alternate: bool = False) -> Optional[MdxSequence]:
    """按魔兽3 WE 规则选取默认 Stand（或 Stand Alternate）动作序列。"""
    if not seqs:
        return None
    if alternate:
        for s in seqs:
            nl = s.name.strip().lower()
            if nl.startswith("stand") and "alternate" in nl and not any(
                k in nl for k in ("victory", "work", "channel", "ready", "defend", "cinematic", "morph", "swim", "gold", "lumber", "flesh")
            ):
                return s
        for s in seqs:
            nl = s.name.strip().lower()
            if "stand" in nl and "alternate" in nl:
                return s
    # 标准 Stand：优先精确 "stand" / "stand - 1" / "stand 1"
    exclude = ("alternate", "victory", "work", "channel", "ready", "defend", "cinematic", "upgrade", "morph", "swim", "gold", "lumber", "flesh", "corpse", "hit")
    for s in seqs:
        nl = s.name.strip().lower()
        if nl == "stand":
            return s
    for s in seqs:
        nl = s.name.strip().lower()
        if nl.startswith("stand") and not any(k in nl for k in exclude):
            return s
    for s in seqs:
        if "stand" in s.name.strip().lower():
            return s
    return seqs[0]


_TrackTime = Tuple[float, int, int, Sequence[int], float]


def _billboard(world: np.ndarray, node: MdxNode, camera: np.ndarray) -> None:
    """Face the camera in world space, keeping the transformed pivot and axis lengths."""
    axes = world[:3, :3]
    scales = np.linalg.norm(axes, axis=0)
    basis = camera.copy()
    lengths = np.linalg.norm(basis, axis=0)
    if not np.all(np.isfinite(lengths)) or np.any(lengths < 1e-6):
        return
    basis /= lengths
    locks = [axis for axis in range(3) if node.flags & (0x10 << axis)]
    if len(locks) > 1:
        return  # Two fixed axes leave no rotational freedom.
    if locks:
        fixed = locks[0]
        if scales[fixed] < 1e-6:
            return
        basis[:, fixed] = axes[:, fixed] / scales[fixed]
        # Prefer camera-facing X, or camera right if X itself is locked.
        target = 0 if fixed else 1
        other = 3 - fixed - target
        for i, j in ((target, other), (other, target)):
            cross = np.cross(basis[:, fixed], basis[:, i])
            length = np.linalg.norm(cross)
            if length > 1e-6:
                sign = 1 if (fixed + 1) % 3 == i else -1
                basis[:, j] = sign * cross / length
                basis[:, i] = sign * np.cross(basis[:, j], basis[:, fixed])
                break
        else:
            return
    new_axes = basis * scales
    world[:3, 3] += (axes - new_axes) @ node.pivot
    axes[:] = new_axes


def _world_matrices(
    nodes: Dict[int, MdxNode], order: List[int], timing: _TrackTime,
    camera: Optional[np.ndarray] = None,
) -> Dict[int, np.ndarray]:
    world: Dict[int, np.ndarray] = {}
    for oid in order:
        node = nodes[oid]
        translation = _eval_mdx_track(node.kgtr, *timing, _IDENT_T)
        rotation = _eval_mdx_track(node.kgrt, *timing, _IDENT_Q, True)
        scale = _eval_mdx_track(node.kgsc, *timing, _IDENT_S)
        axes = _quat_to_rot3(rotation) * scale
        matrix = _IDENT_M4.copy()
        matrix[:3, :3] = axes
        matrix[:3, 3] = node.pivot + translation - axes @ node.pivot
        if node.parent_id in world:
            matrix = world[node.parent_id] @ matrix
        if camera is not None and node.flags & 0x78:
            _billboard(matrix, node, camera)
        world[oid] = matrix
    return world


@dataclass
class MdxTexturedModel:
    geosets: List[MdxTexturedGeoset]
    radius: float
    height: float
    sequences: List[MdxSequence] = None  # type: ignore[assignment]
    global_seqs: List[int] = None        # type: ignore[assignment]
    nodes: Dict[int, MdxNode] = None     # type: ignore[assignment]
    node_order: List[int] = None         # type: ignore[assignment]
    geoas: Dict[int, MdxGeosetAnim] = None  # type: ignore[assignment]
    stand_seq: Optional[MdxSequence] = None
    stand_alt_seq: Optional[MdxSequence] = None
    tex_anims: List[MdxTexAnim] = field(default_factory=list)
    lights: List[MdxLight] = field(default_factory=list)
    emitters2: List[MdxParticleEmitter2] = field(default_factory=list)
    ribbons: List[MdxRibbonEmitter] = field(default_factory=list)
    attachments: Tuple[MdxAttachment, ...] = ()

    def __post_init__(self) -> None:
        if self.sequences is None:
            self.sequences = []
        if self.global_seqs is None:
            self.global_seqs = []
        if self.nodes is None:
            self.nodes = {}
        if self.node_order is None:
            self.node_order = []
        if self.geoas is None:
            self.geoas = {}
        for attachment in self.attachments:
            node = self.nodes.setdefault(attachment.obj_id, MdxNode(
                attachment.obj_id, attachment.parent_id, attachment.pivot, attachment.flags))
            node.name, node.kind = attachment.name, "attachment"
        if self.attachments:
            self.node_order = _topo_sort_nodes(self.nodes)

    def list_sequences(self) -> list[dict]:
        return [dict(index=i, name=s.name, start_ms=s.start_ms, end_ms=s.end_ms,
                     duration_ms=max(1, s.end_ms - s.start_ms)) for i, s in enumerate(self.sequences)]

    def list_sockets(self) -> list[dict]:
        return [entry.copy() for entry in self._sockets]

    @cached_property
    def _sockets(self):
        result = []
        names = set()
        for node in sorted(self.nodes.values(), key=lambda n: n.kind != "attachment"):
            if node.kind not in ("attachment", "bone", "helper"):
                continue
            name = (node.name or "").strip() or f"{node.kind} {node.obj_id}"
            if name in names:
                name += f" #{node.obj_id}"
            names.add(name)
            result.append(dict(name=name, obj_id=node.obj_id, parent_id=node.parent_id,
                               kind=node.kind, pivot=tuple(map(float, node.pivot))))
        for i, (name, z) in enumerate((("Origin", 0.), ("Chest", .6), ("Head", .9), ("Overhead", 1.1)), 1):
            if name not in names:
                result.append(dict(name=name, obj_id=-i, parent_id=-1, kind="synthetic",
                                   pivot=(0., 0., z * self.height)))
        return result

    def evaluate_sequence_pose(self, seq_index: int = 0, time_ms: float = 0.0, *,
                               cam_right=(1, 0, 0), cam_up=(0, 0, 1), cam_fwd=(0, -1, 0)) -> dict:
        if not math.isfinite(time_ms):
            raise ValueError("Non-finite frame time")
        seq = self.sequences[seq_index] if self.sequences else MdxSequence("", 0, 1)
        duration = max(1, seq.end_ms - seq.start_ms)
        elapsed = min(float(duration), max(0., time_ms))
        frame = seq.start_ms + elapsed
        timing = (frame, seq.start_ms, seq.start_ms + duration, self.global_seqs, elapsed)
        positions = []
        entries, world = self._pose_at(timing, cam_fwd, cam_right, cam_up, positions)
        geosets, lows, highs = [], [], []
        for (geo, verts, norms, alpha, _), points in zip(entries, positions):
            if len(points):
                lows.append(points.min(axis=0))
                highs.append(points.max(axis=0))
            faces = geo.triangle_faces(len(verts))
            geosets.append(dict(verts=verts, norms=norms, uvs=geo.uvs, faces=faces,
                                texture_path=geo.tex_path, alpha=alpha, filter_mode=geo.filter_mode,
                                is_team_glow=geo.is_team_glow, is_team_color=geo.is_team_color))
        bones, sockets = {}, {}
        for socket in self._sockets:
            oid, name, kind = socket["obj_id"], socket["name"], socket["kind"]
            matrix = world.get(oid, _IDENT_M4)
            pos = tuple(map(float, matrix[:3, :3] @ socket["pivot"] + matrix[:3, 3]))
            axis = matrix[:3, 0]
            length = np.linalg.norm(axis)
            forward = tuple(map(float, axis / length)) if length > 1e-8 else (1., 0., 0.)
            if kind == "synthetic" and name in sockets:
                continue
            sockets[name] = dict(pos=pos, forward=forward, obj_id=oid, kind=kind)
            # War3 model names commonly append " Ref" to the editor's socket names.
            if kind == "attachment" and name.lower().endswith(" ref"):
                sockets.setdefault(name[:-4].strip().title(), sockets[name].copy())
            if kind != "synthetic":
                bones[oid] = dict(name=name, parent_id=socket["parent_id"], pos=pos, kind=kind)
        segments = [(bones[b["parent_id"]]["pos"], b["pos"]) for b in bones.values()
                    if b["parent_id"] in bones]
        if not lows:
            lows = highs = [b["pos"] for b in bones.values()] or [(0., 0., 0.)]
        bounds = (tuple(map(float, np.min(lows, axis=0))), tuple(map(float, np.max(highs, axis=0))))
        return dict(seq_name=seq.name, time_ms=elapsed, global_ms=frame, duration_ms=duration,
                    norm_p=elapsed / duration, geosets=geosets, bones=bones,
                    bone_segments=segments, sockets=sockets, bounds=bounds)

    def has_animation(self) -> bool:
        return bool(
            (self.nodes and (self.stand_seq or self.stand_alt_seq or self.global_seqs))
            or self.tex_anims
            or any(a.kgao or a.kgac for a in self.geoas.values())
            or any(layer.kmta or layer.kmtf for g in self.geosets for layer in g.layers)
        )

    def _timing(self, time_ms: float, alternate: bool) -> _TrackTime:
        seq = (self.stand_alt_seq or self.stand_seq) if alternate else (self.stand_seq or self.stand_alt_seq)
        if seq is None:
            seq = _pick_stand_sequence(self.sequences, alternate)
        if seq is None:
            return time_ms, 0, 0x7FFFFFFF, self.global_seqs, time_ms
        t = seq.start_ms + time_ms % max(1, seq.end_ms - seq.start_ms)
        return t, seq.start_ms, seq.end_ms, self.global_seqs, time_ms

    def evaluate_uv(
        self, base_uvs: np.ndarray, tvertex_anim_id: int, time_ms: float, alternate: bool = False,
    ) -> np.ndarray:
        if not 0 <= tvertex_anim_id < len(self.tex_anims):
            return base_uvs
        anim = self.tex_anims[tvertex_anim_id]
        if not (anim.ktat or anim.ktar or anim.ktas):
            return base_uvs
        timing = self._timing(time_ms, alternate)
        translation = _eval_mdx_track(anim.ktat, *timing, _IDENT_T)
        rotation = _eval_mdx_track(anim.ktar, *timing, _IDENT_Q, True)
        scale = _eval_mdx_track(anim.ktas, *timing, _IDENT_S)
        centered = (np.asarray(base_uvs, dtype=np.float32) - 0.5) * scale[:2]
        transformed = centered @ _quat_to_rot3(rotation)[:2, :2].T
        return np.ascontiguousarray(transformed + 0.5 + translation[:2], dtype=np.float32)

    def evaluate_pose(
        self,
        time_ms: float,
        alternate: bool = False,
    ) -> List[Tuple[MdxTexturedGeoset, np.ndarray, np.ndarray, float]]:
        """在给定时间（毫秒）求值 Stand 骨骼姿势与 GEOA 可见度，返回可见几何组列表。"""
        if not self.nodes or (self.stand_seq is None and self.stand_alt_seq is None):
            return [(g, g.verts, g.norms, 1.0) for g in self.geosets]
        entries, _ = self.evaluate_pose_ex(time_ms, alternate)
        return [(g, verts, norms, alpha) for g, verts, norms, alpha, _ in entries]

    def evaluate_pose_ex(
        self, time_ms: float, alternate: bool = False, cam_forward=None, cam_right=None, cam_up=None,
    ) -> Tuple[
        List[Tuple[MdxTexturedGeoset, np.ndarray, np.ndarray, float, Tuple[float, float, float]]],
        Dict[int, np.ndarray],
    ]:
        """Evaluate skinned geometry, GEOA opacity/RGB and all world transforms."""
        return self._pose_at(self._timing(time_ms, alternate), cam_forward, cam_right, cam_up)

    def _pose_at(self, timing, cam_forward, cam_right, cam_up, positions=None):
        camera = None
        if cam_forward is not None and cam_right is not None and cam_up is not None:
            camera = np.column_stack((-np.asarray(cam_forward), cam_right, cam_up)).astype(np.float32)
        world_mats = _world_matrices(self.nodes, self.node_order or _topo_sort_nodes(self.nodes), timing, camera)
        out = []
        for geo in self.geosets:
            ga = self.geoas.get(geo.geoset_id)
            alpha = 1.0
            tint = (1.0, 1.0, 1.0)
            if ga is not None:
                def_a = np.array([ga.default_alpha], dtype=np.float32)
                alpha = float(_eval_mdx_track(ga.kgao, *timing, def_a)[0])
                tint = ga.default_color
                if ga.kgac is not None:
                    b, g, r = _eval_mdx_track(ga.kgac, *timing, np.array(tint[::-1], dtype=np.float32))
                    tint = (float(r), float(g), float(b))
            if alpha < 0.05:
                continue

            if (
                geo.bind_verts is None
                or geo.bind_norms is None
                or geo.indices is None
                or geo.gndx is None
                or not geo.matrix_groups
            ):
                if positions is not None:
                    positions.append(geo.bind_verts if geo.bind_verts is not None else geo.verts)
                out.append((geo, geo.verts, geo.norms, alpha, tint))
                continue

            ng = len(geo.matrix_groups)
            grp_mats = np.empty((ng, 4, 4), dtype=np.float32)
            for gi, bones in enumerate(geo.matrix_groups):
                if not bones:
                    grp_mats[gi] = _IDENT_M4
                elif len(bones) == 1:
                    grp_mats[gi] = world_mats.get(bones[0], _IDENT_M4)
                else:
                    acc = np.zeros((4, 4), dtype=np.float32)
                    for b in bones:
                        acc += world_mats.get(b, _IDENT_M4)
                    grp_mats[gi] = acc * (1.0 / len(bones))

            g_idx = np.clip(geo.gndx, 0, ng - 1)
            m_v = grp_mats[g_idx]  # (V, 4, 4)
            v_p = np.einsum("vij,vj->vi", m_v[:, :3, :3], geo.bind_verts) + m_v[:, :3, 3]
            if positions is not None:
                positions.append(v_p)
            n_p = np.einsum("vij,vj->vi", m_v[:, :3, :3], geo.bind_norms)
            n_len = np.linalg.norm(n_p, axis=1, keepdims=True)
            n_p = n_p / np.maximum(1e-5, n_len)

            out.append(
                (
                    geo,
                    np.ascontiguousarray(v_p[geo.indices], dtype=np.float32),
                    np.ascontiguousarray(n_p[geo.indices], dtype=np.float32),
                    alpha,
                    tint,
                )
            )
        return out, world_mats


def _parse_node(block: bytes, pivts: np.ndarray) -> MdxNode:
    oid, parent, flags = struct.unpack_from("<IiI", block, 84)
    pivot = pivts[oid].copy() if oid < len(pivts) else _IDENT_T.copy()
    tracks = _tracks(block, 96, {b"KGTR": 3, b"KGRT": 4, b"KGSC": 3})
    name = block[4:84].split(b"\0", 1)[0].decode("utf-8", "replace").strip()
    return MdxNode(oid, parent, pivot, flags, tracks.get(b"KGTR"), tracks.get(b"KGRT"),
                   tracks.get(b"KGSC"), name, "embedded")


def _parse_mdx_nodes_chunk(chunk: bytes, is_bone: bool, pivts: np.ndarray, nodes_out: Dict[int, MdxNode]) -> None:
    pos = 0
    while pos + 4 <= len(chunk):
        size = struct.unpack_from("<I", chunk, pos)[0]
        if size < 96 or pos + size > len(chunk):
            break
        node = _parse_node(chunk[pos : pos + size], pivts)
        node.kind = "bone" if is_bone else "helper"
        nodes_out[node.obj_id] = node
        pos += size + (8 if is_bone else 0)


def _topo_sort_nodes(nodes: Dict[int, MdxNode]) -> List[int]:
    """Parent-first ordering without recursion, even for long or cyclic chains."""
    order: List[int] = []
    seen = set()
    for oid in nodes:
        chain = []
        while oid in nodes and oid not in seen:
            chain.append(oid)
            seen.add(oid)
            oid = nodes[oid].parent_id
        order.extend(reversed(chain))
    return order


def _embedded_nodes(
    chunk: bytes, fixed_size: int, pivts: np.ndarray, nodes: Dict[int, MdxNode],
) -> Iterator[Tuple[int, bytes]]:
    for record in _sized_blocks(chunk):
        if len(record) < 8:
            continue
        size = struct.unpack_from("<I", record, 4)[0]
        if size < 96 or 4 + size + fixed_size > len(record):
            continue
        node = _parse_node(record[4 : 4 + size], pivts)
        nodes[node.obj_id] = node
        yield node.obj_id, record[4 + size :]


def _parse_lights(chunk: bytes, pivts: np.ndarray, nodes: Dict[int, MdxNode]) -> List[MdxLight]:
    lights = []
    dims = {b"KLAS": 1, b"KLAE": 1, b"KLAI": 1, b"KLAC": 3, b"KLBI": 1, b"KLBC": 3, b"KLAV": 1}
    for oid, data in _embedded_nodes(chunk, 44, pivts, nodes):
        kind, start, end, b, g, r, intensity, ab, ag, ar, ambient = struct.unpack_from("<I10f", data)
        tracks = _tracks(data, 44, dims)
        lights.append(MdxLight(
            oid, kind, start, end, (r, g, b), intensity, (ar, ag, ab), ambient,
            tracks.get(b"KLAI"), tracks.get(b"KLAC"), tracks.get(b"KLBI"),
            tracks.get(b"KLBC"), tracks.get(b"KLAV"),
        ))
    return lights


def _parse_emitters2(
    chunk: bytes, pivts: np.ndarray, nodes: Dict[int, MdxNode], texs: List[Tuple[int, str]],
) -> List[MdxParticleEmitter2]:
    emitters = []
    dims = {tag: 1 for tag in (b"KP2S", b"KP2R", b"KP2L", b"KP2G", b"KP2E", b"KP2N", b"KP2W", b"KP2V")}
    for oid, data in _embedded_nodes(chunk, 171, pivts, nodes):
        speed, var, lat, gravity, life, rate, length, width, mode, rows, cols = struct.unpack_from("<8f3I", data)
        # Head/tail mode, tail length and time precede the three RGB segments (MDX v800 PRE2 is RGB, unlike LITE/RIBB).
        colors = tuple(struct.unpack_from("<3f", data, i) for i in (56, 68, 80))
        # The three alpha bytes have no padding. Four UV interval triples follow the scales.
        alphas = tuple(a / 255.0 for a in data[92:95])
        scales = struct.unpack_from("<3f", data, 95)
        tid, _, _, rep = struct.unpack_from("<4I", data, 155)
        tex_rep, path = texs[tid] if tid < len(texs) else (0, "")
        tracks = _tracks(data, 171, dims)
        emitters.append(MdxParticleEmitter2(
            oid, speed, var, lat, gravity, life, rate, length, width, mode, rows, cols,
            path, rep or tex_rep, colors, alphas, scales, tracks.get(b"KP2E"), tracks.get(b"KP2V"),
        ))
    return emitters


def _parse_ribbons(
    chunk: bytes, pivts: np.ndarray, nodes: Dict[int, MdxNode],
    materials: List[List[MdxMaterialLayer]], texs: List[Tuple[int, str]],
) -> List[MdxRibbonEmitter]:
    ribbons = []
    for oid, data in _embedded_nodes(chunk, 52, pivts, nodes):
        above, below, alpha, b, g, r, life = struct.unpack_from("<7f", data)
        mid = struct.unpack_from("<I", data, 44)[0]
        layers = materials[mid] if mid < len(materials) else []
        layer = _primary_layer(layers, texs if layers else [])
        ribbons.append(MdxRibbonEmitter(oid, above, below, alpha, (r, g, b), life, layer.tex_path, layer.filter_mode))
    return ribbons


def _mdx_chunks(raw: bytes) -> Dict[bytes, bytes]:
    chunks: Dict[bytes, bytes] = {}
    if raw[:4] != b"MDLX":
        return chunks
    pos = 4
    while pos + 8 <= len(raw):
        tag, size = struct.unpack_from("<4sI", raw, pos)
        pos += 8
        if pos + size > len(raw):
            break
        chunks[tag] = raw[pos : pos + size]
        pos += size
    return chunks


def _mdx_textures(
    chunks: Dict[bytes, bytes], replaceable_tex: Optional[Dict[int, str]] = None,
) -> List[Tuple[int, str]]:
    # 1. TEXS（支持树木/可破坏物 ReplaceableId 31/32/33 等自动替换为 DestructableData.slk 的 texFile）
    texs: List[Tuple[int, str]] = []
    if b"TEXS" in chunks:
        c = chunks[b"TEXS"]
        for i in range(0, len(c) - 267, 268):
            rep_id = int(struct.unpack_from("<I", c, i)[0])
            fname = c[i + 4 : i + 264].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
            if replaceable_tex and rep_id in replaceable_tex:
                fname = replaceable_tex[rep_id]
                if rep_id != 2:
                    rep_id = 0
            texs.append((rep_id, fname))

    return texs


def _parse_skeleton(chunks: Dict[bytes, bytes], attachments: Optional[List[MdxAttachment]] = None) -> Tuple[
    List[MdxSequence], List[int], Dict[int, MdxNode], np.ndarray,
]:
    # 3. GLBS（全局序列时长）
    global_seqs: List[int] = []
    if b"GLBS" in chunks:
        c = chunks[b"GLBS"]
        n_g = len(c) // 4
        if n_g > 0:
            global_seqs = list(struct.unpack_from(f"<{n_g}I", c, 0))

    # 4. SEQS（动作序列）
    sequences: List[MdxSequence] = []
    if b"SEQS" in chunks:
        c = chunks[b"SEQS"]
        for i in range(0, len(c) - 131, 132):
            name = c[i : i + 80].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
            t0, t1, _mspd, sflags = struct.unpack_from("<IIfI", c, i + 80)
            sequences.append(MdxSequence(name=name, start_ms=int(t0), end_ms=int(t1), non_looping=bool(sflags & 1)))

    # 5. PIVT + BONE + HELP（骨骼层级）
    pivts = np.zeros((0, 3), dtype=np.float32)
    if b"PIVT" in chunks:
        c = chunks[b"PIVT"]
        npiv = len(c) // 12
        if npiv > 0:
            pivts = np.frombuffer(c, dtype="<f4", count=npiv * 3).reshape(npiv, 3).copy()
    nodes: Dict[int, MdxNode] = {}
    if b"BONE" in chunks:
        _parse_mdx_nodes_chunk(chunks[b"BONE"], True, pivts, nodes)
    if b"HELP" in chunks:
        _parse_mdx_nodes_chunk(chunks[b"HELP"], False, pivts, nodes)
    for oid, body in _embedded_nodes(chunks.get(b"ATCH", b""), 264, pivts, nodes):
        node = nodes[oid]
        node.kind = "attachment"
        if attachments is not None:
            path = body[:260].split(b"\0", 1)[0].decode("utf-8", "replace")
            attachments.append(MdxAttachment(node.name, oid, node.parent_id, node.flags,
                                             node.pivot.copy(), struct.unpack_from("<I", body, 260)[0], path))
    return sequences, global_seqs, nodes, pivts


def parse_mdx_lights(raw: bytes) -> Tuple[List[MdxSequence], List[int], Dict[int, MdxNode], List[int], List[MdxLight]]:
    """Read a lighting rig independently of meshes or materials."""
    chunks = _mdx_chunks(raw)
    sequences, global_seqs, nodes, pivts = _parse_skeleton(chunks)
    lights = _parse_lights(chunks.get(b"LITE", b""), pivts, nodes)
    # A light may be parented to another embedded object.
    for tag, size in ((b"PRE2", 171), (b"RIBB", 52)):
        for _ in _embedded_nodes(chunks.get(tag, b""), size, pivts, nodes):
            pass
    return sequences, global_seqs, nodes, _topo_sort_nodes(nodes), lights


def evaluate_dnc_light(raw: bytes, time_01: float) -> Optional[Dict[str, Tuple[float, ...]]]:
    """Sample the DNC cycle. sun_dir points toward the light along its world +Z axis (War3 LITE emits along -Z)."""
    sequences, globals_ms, nodes, order, lights = parse_mdx_lights(raw)
    sources = [light for light in lights if light.light_type in (1, 2)]
    if not sources:
        return None
    seq = next((s for s in sequences if s.end_ms > s.start_ms), None)
    start, end = (seq.start_ms, seq.end_ms) if seq else (0, max(globals_ms, default=0))
    if end <= start:
        tracks = [node.kgrt for node in nodes.values()]
        for light in sources:
            tracks.extend((light.klac, light.klai, light.klbc, light.klbi, light.klav))
        end = max((int(tr.times[-1]) for tr in tracks if tr is not None), default=1)
    phase = time_01 % 1.0 if math.isfinite(time_01) else 0.0
    elapsed = phase * max(1, end - start)
    timing = (start + elapsed, start, end, globals_ms, elapsed)

    def scalar(track: Optional[MdxTrack], default: float) -> float:
        value = float(_eval_mdx_track(track, *timing, np.array([default]))[0])
        return max(0.0, value) if math.isfinite(value) else 0.0

    def rgb(track: Optional[MdxTrack], default: Tuple[float, float, float]) -> np.ndarray:
        bgr = _eval_mdx_track(track, *timing, np.array(default[::-1]))
        return np.clip(np.nan_to_num(bgr[::-1].astype(float)), 0.0, 1.0)

    ambient = np.zeros(3)
    diffuse = np.zeros(3)
    direction = np.array([0.0, 0.0, 1.0])
    strongest = -1.0
    with np.errstate(invalid="ignore", over="ignore"):
        world = _world_matrices(nodes, order, timing)
        for light in sources:
            visibility = min(1.0, scalar(light.klav, 1.0))
            if not visibility:
                continue
            power = scalar(light.klai, light.intensity) * visibility
            color = rgb(light.klac, light.color_rgb) * power
            amb_power = scalar(light.klbi, light.amb_intensity) * visibility
            ambient += rgb(light.klbc, light.amb_color_rgb) * amb_power
            if light.light_type == 2:
                ambient += color
                continue
            diffuse += color
            axis = world[light.node_id][:3, 2].astype(float)
            length = np.linalg.norm(axis)
            if power > strongest and math.isfinite(length) and length > 1e-6:
                direction = axis / length
                if direction[2] < 0.0:
                    direction = -direction
                strongest = power

    def rgba(values: np.ndarray, floor: float) -> Tuple[float, ...]:
        return (*map(float, np.clip(values, floor, 1.0)), 1.0)

    return {
        "amb": rgba(ambient, 0.08),
        "diff": rgba(diffuse, 0.05),
        "sun_dir": (*map(float, direction), 0.0),
    }



def _parse_mdx_textured(
    raw: bytes,
    replaceable_tex: Optional[Dict[int, str]] = None,
) -> Optional[MdxTexturedModel]:
    """Parse MDX v800 in dependency order, independent of top-level chunk order."""
    chunks = _mdx_chunks(raw)
    texs = _mdx_textures(chunks, replaceable_tex)
    mtls = _parse_materials(chunks.get(b"MTLS", b""), texs)
    attachments: List[MdxAttachment] = []
    sequences, global_seqs, nodes, pivts = _parse_skeleton(chunks, attachments)
    lights = _parse_lights(chunks.get(b"LITE", b""), pivts, nodes)
    emitters2 = _parse_emitters2(chunks.get(b"PRE2", b""), pivts, nodes, texs)
    ribbons = _parse_ribbons(chunks.get(b"RIBB", b""), pivts, nodes, mtls, texs)
    node_order = _topo_sort_nodes(nodes)

    tex_anims = []
    for block in _sized_blocks(chunks.get(b"TXAN", b"")):
        tracks = _tracks(block, 4, {b"KTAT": 3, b"KTAR": 4, b"KTAS": 3})
        tex_anims.append(MdxTexAnim(tracks.get(b"KTAT"), tracks.get(b"KTAR"), tracks.get(b"KTAS")))

    geoas: Dict[int, MdxGeosetAnim] = {}
    for block in _sized_blocks(chunks.get(b"GEOA", b"")):
        if len(block) < 28:
            continue
        alpha, flags, b, g, r, gid = struct.unpack_from("<fIfffI", block, 4)
        color = (r, g, b)
        if not all(math.isfinite(v) for v in color) or not (flags & 3 or any(color)):
            color = (1.0, 1.0, 1.0)
        tracks = _tracks(block, 28, {b"KGAO": 1, b"KGAC": 3})
        geoas[gid] = MdxGeosetAnim(gid, alpha, tracks.get(b"KGAO"), color, tracks.get(b"KGAC"))

    # 7. GEOS（解析完整顶点、法线、UV 与 GNDX/MTGC/MATS 骨骼蒙皮绑定）
    geos_out: List[MdxTexturedGeoset] = []
    if b"GEOS" in chunks:
        c = chunks[b"GEOS"]
        p = 0
        gid_counter = 0
        while p + 4 <= len(c):
            gsz = struct.unpack_from("<I", c, p)[0]
            if gsz <= 8 or p + gsz > len(c):
                break
            gc = c[p : p + gsz]
            p += gsz
            gid = gid_counter
            gid_counter += 1
            try:
                pos = 4
                if gc[pos : pos + 4] != b"VRTX":
                    continue
                vc = struct.unpack_from("<I", gc, pos + 4)[0]
                verts = np.frombuffer(gc, dtype="<f4", count=vc * 3, offset=pos + 8).reshape(vc, 3).copy()
                pos += 8 + vc * 12
                norms = None
                if gc[pos : pos + 4] == b"NRMS":
                    nc = struct.unpack_from("<I", gc, pos + 4)[0]
                    norms = np.frombuffer(gc, dtype="<f4", count=nc * 3, offset=pos + 8).reshape(nc, 3).copy()
                    pos += 8 + nc * 12
                if gc[pos : pos + 4] == b"PTYP":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0] * 4
                if gc[pos : pos + 4] == b"PCNT":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0] * 4
                if gc[pos : pos + 4] != b"PVTX":
                    continue
                ic = struct.unpack_from("<I", gc, pos + 4)[0]
                idx = np.frombuffer(gc, dtype="<u2", count=ic, offset=pos + 8).astype(np.int32)
                pos += 8 + ic * 2
                gndx = None
                if gc[pos : pos + 4] == b"GNDX":
                    gnc = struct.unpack_from("<I", gc, pos + 4)[0]
                    gndx = np.frombuffer(gc, dtype=np.uint8, count=gnc, offset=pos + 8).astype(np.int32)
                    pos += 8 + gnc
                mtgc: List[int] = []
                if gc[pos : pos + 4] == b"MTGC":
                    mgc = struct.unpack_from("<I", gc, pos + 4)[0]
                    if mgc > 0:
                        mtgc = list(struct.unpack_from(f"<{mgc}I", gc, pos + 8))
                    pos += 8 + mgc * 4
                mats_flat: List[int] = []
                if gc[pos : pos + 4] == b"MATS":
                    msc = struct.unpack_from("<I", gc, pos + 4)[0]
                    if msc > 0:
                        mats_flat = list(struct.unpack_from(f"<{msc}I", gc, pos + 8))
                    pos += 8 + msc * 4
                matrix_groups: List[List[int]] = []
                m_off = 0
                for cnt in mtgc:
                    matrix_groups.append(mats_flat[m_off : m_off + cnt])
                    m_off += cnt

                mat_id = struct.unpack_from("<I", gc, pos)[0]
                pos += 12 + 28
                ext_cnt = struct.unpack_from("<I", gc, pos)[0]
                pos += 4 + ext_cnt * 28
                uvs = None
                if pos + 8 <= len(gc) and gc[pos : pos + 4] == b"UVAS":
                    pos += 8
                    if pos + 8 <= len(gc) and gc[pos : pos + 4] == b"UVBS":
                        uc = struct.unpack_from("<I", gc, pos + 4)[0]
                        uvs = np.frombuffer(gc, dtype="<f4", count=uc * 2, offset=pos + 8).reshape(uc, 2).copy()

                layers = mtls[mat_id] if mat_id < len(mtls) else []
                primary = _primary_layer(layers, texs)
                rep_id, tname = primary.replaceable_id, primary.tex_path
                if _skip_plane(primary):
                    continue
                flags = 0
                for layer in layers:
                    flags |= layer.shading_flags
                glow = rep_id == 2 or any(layer.replaceable_id == 2 for layer in layers)
                fmode = primary.filter_mode
                if glow and fmode not in (2, 3, 4):
                    fmode = 3
                if norms is None or len(norms) != vc:
                    norms = np.tile(np.array([0.0, 0.0, 1.0], dtype=np.float32), (vc, 1))
                if uvs is None or len(uvs) != vc:
                    uvs = np.zeros((vc, 2), dtype=np.float32)

                geos_out.append(
                    MdxTexturedGeoset(
                        verts=np.ascontiguousarray(verts[idx], dtype=np.float32),
                        norms=np.ascontiguousarray(norms[idx], dtype=np.float32),
                        uvs=np.ascontiguousarray(uvs[idx], dtype=np.float32),
                        tex_path="" if rep_id == 1 else tname,
                        is_team_color=(rep_id == 1),
                        has_team_layer=any(layer.replaceable_id == 1 for layer in layers),
                        geoset_id=gid,
                        filter_mode=fmode,
                        two_sided=bool(flags & 0x10),
                        unshaded=bool(flags & 0x01),
                        no_depth_test=bool(flags & 0x40),
                        no_depth_set=bool(flags & 0x80),
                        is_team_glow=glow,
                        layers=list(layers),
                        bind_verts=verts,
                        bind_norms=norms,
                        indices=idx,
                        gndx=gndx if (gndx is not None and len(gndx) == vc) else None,
                        matrix_groups=matrix_groups if matrix_groups else None,
                    )
                )
            except Exception:
                continue

    if not (geos_out or lights or emitters2 or ribbons or attachments):
        return None

    stand_seq = _pick_stand_sequence(sequences, alternate=False)
    stand_alt_seq = _pick_stand_sequence(sequences, alternate=True)
    mdl = MdxTexturedModel(
        geosets=geos_out,
        radius=40.0,
        height=80.0,
        sequences=sequences,
        global_seqs=global_seqs,
        nodes=nodes,
        node_order=node_order,
        geoas=geoas,
        stand_seq=stand_seq,
        stand_alt_seq=stand_alt_seq,
        tex_anims=tex_anims,
        lights=lights,
        emitters2=emitters2,
        ribbons=ribbons,
        attachments=tuple(attachments),
    )

    # 用 Stand 首帧实际可见蒙皮网格计算包围半径与高度（避开尸体/变身未隐藏顶点的干扰）
    positions = []
    if mdl.nodes and (mdl.stand_seq is not None or mdl.stand_alt_seq is not None):
        posed, _ = mdl._pose_at(mdl._timing(0., False), None, None, None, positions)
    else:
        posed = []
        positions = [g.bind_verts if g.bind_verts is not None else g.verts for g in mdl.geosets]
    v_bounds = [vp for vp in positions if len(vp)]
    if v_bounds:
        v_all = np.concatenate(v_bounds, axis=0)
        rad = float(np.percentile(np.hypot(v_all[:, 0], v_all[:, 1]), 92))
        h_max = float(np.percentile(v_all[:, 2], 95))
        mdl.radius = max(24.0, min(180.0, rad))
        mdl.height = max(40.0, min(260.0, h_max))
        # 同时把默认 verts/norms 更新为 Stand 首帧姿势
        for g, vp, nrm_p, _a, _tint in posed:
            g.verts = vp
            g.norms = nrm_p
    return mdl


@dataclass
class MdxMesh:
    """预处理后的轻量 3D 网格（已预采样贴图底色并分离队伍色掩码）。"""

    verts: np.ndarray        # (V, 3) float32
    tris: np.ndarray         # (T, 3) int32
    tri_norms: np.ndarray    # (T, 3) float32 单位面法线
    tri_rgb: np.ndarray      # (T, 3) float32 [0..255]
    tri_team: np.ndarray     # (T,) bool 是否应用队伍色
    radius: float            # XY 包围半径（用于投影裁剪与阴影）
    height: float            # Z 高度


def _parse_mdx_bytes(raw: bytes, load_tex_fn) -> Optional[MdxMesh]:
    chunks = _mdx_chunks(raw)
    texs = _mdx_textures(chunks)
    mtls = _parse_materials(chunks.get(b"MTLS", b""), texs)
    geos_raw: List[Tuple[np.ndarray, np.ndarray, Optional[np.ndarray], int]] = []

    for gc in _sized_blocks(chunks.get(b"GEOS", b"")):
        try:
            pos = 4
            if gc[pos : pos + 4] != b"VRTX":
                continue
            vc = struct.unpack_from("<I", gc, pos + 4)[0]
            verts = np.frombuffer(gc, dtype="<f4", count=vc * 3, offset=pos + 8).reshape(vc, 3).copy()
            pos += 8 + vc * 12

            if gc[pos : pos + 4] == b"NRMS":
                nc = struct.unpack_from("<I", gc, pos + 4)[0]
                pos += 8 + nc * 12
            if gc[pos : pos + 4] == b"PTYP":
                pc = struct.unpack_from("<I", gc, pos + 4)[0]
                pos += 8 + pc * 4
            if gc[pos : pos + 4] == b"PCNT":
                pcc = struct.unpack_from("<I", gc, pos + 4)[0]
                pos += 8 + pcc * 4
            if gc[pos : pos + 4] != b"PVTX":
                continue
            ic = struct.unpack_from("<I", gc, pos + 4)[0]
            tris = np.frombuffer(gc, dtype="<u2", count=ic, offset=pos + 8).reshape(-1, 3).astype(np.int32)
            pos += 8 + ic * 2
            if gc[pos : pos + 4] == b"GNDX":
                gnc = struct.unpack_from("<I", gc, pos + 4)[0]
                pos += 8 + gnc
            if gc[pos : pos + 4] == b"MTGC":
                mgc = struct.unpack_from("<I", gc, pos + 4)[0]
                pos += 8 + mgc * 4
            if gc[pos : pos + 4] == b"MATS":
                msc = struct.unpack_from("<I", gc, pos + 4)[0]
                pos += 8 + msc * 4
            mat_id = struct.unpack_from("<I", gc, pos)[0]
            pos += 12 + 28  # mat_id, sel_grp, sel_flags + bounds
            ext_cnt = struct.unpack_from("<I", gc, pos)[0]
            pos += 4 + ext_cnt * 28
            uvs = None
            if pos + 8 <= len(gc) and gc[pos : pos + 4] == b"UVAS":
                pos += 8
                if pos + 8 <= len(gc) and gc[pos : pos + 4] == b"UVBS":
                    uc = struct.unpack_from("<I", gc, pos + 4)[0]
                    uvs = np.frombuffer(gc, dtype="<f4", count=uc * 2, offset=pos + 8).reshape(uc, 2).copy()
            geos_raw.append((verts, tris, uvs, mat_id))
        except Exception:
            continue

    if not geos_raw:
        return None

    # 缓存该模型用到的 BLP 贴图数组
    tex_arr_cache: Dict[str, Optional[np.ndarray]] = {}

    def _get_tex_arr(fname: str) -> Optional[np.ndarray]:
        if fname in tex_arr_cache:
            return tex_arr_cache[fname]
        img = load_tex_fn(fname)
        arr = np.array(img.convert("RGB"), dtype=np.float32) if img is not None else None
        tex_arr_cache[fname] = arr
        return arr

    all_verts: List[np.ndarray] = []
    all_tris: List[np.ndarray] = []
    all_rgb: List[np.ndarray] = []
    all_team: List[np.ndarray] = []
    v_offset = 0

    for verts, tris, uvs, mat_id in geos_raw:
        if len(verts) == 0 or len(tris) == 0:
            continue
        layer = _primary_layer(mtls[mat_id] if mat_id < len(mtls) else [], texs)
        rep_id, tname = layer.replaceable_id, layer.tex_path
        if _skip_plane(layer):
            continue

        nt = len(tris)
        is_team = (rep_id == 1)
        if is_team:
            rgb = np.full((nt, 3), 210.0, dtype=np.float32)
            team_mask = np.ones(nt, dtype=bool)
        else:
            t_arr = _get_tex_arr(tname) if tname else None
            if t_arr is not None and uvs is not None and len(uvs) == len(verts):
                th, tw, _ = t_arr.shape
                uv_c = (uvs[tris[:, 0]] + uvs[tris[:, 1]] + uvs[tris[:, 2]]) * (1.0 / 3.0)
                tx = np.clip((uv_c[:, 0] % 1.0) * (tw - 1), 0, tw - 1).astype(np.int32)
                ty = np.clip((uv_c[:, 1] % 1.0) * (th - 1), 0, th - 1).astype(np.int32)
                rgb = t_arr[ty, tx]
            else:
                rgb = np.full((nt, 3), 175.0, dtype=np.float32)
            team_mask = np.zeros(nt, dtype=bool)

        all_verts.append(verts)
        all_tris.append(tris + v_offset)
        all_rgb.append(rgb)
        all_team.append(team_mask)
        v_offset += len(verts)

    if not all_verts:
        return None

    v_cat = np.concatenate(all_verts, axis=0)
    t_cat = np.concatenate(all_tris, axis=0)
    rgb_cat = np.concatenate(all_rgb, axis=0)
    team_cat = np.concatenate(all_team, axis=0)

    # 预计算单位面法线
    p0 = v_cat[t_cat[:, 0]]
    p1 = v_cat[t_cat[:, 1]]
    p2 = v_cat[t_cat[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    fn_len = np.linalg.norm(fn, axis=1, keepdims=True)
    fn = fn / np.maximum(1e-6, fn_len)

    rad = float(np.percentile(np.hypot(v_cat[:, 0], v_cat[:, 1]), 92)) if len(v_cat) else 36.0
    h_max = float(np.percentile(v_cat[:, 2], 95)) if len(v_cat) else 80.0
    return MdxMesh(
        verts=v_cat,
        tris=t_cat,
        tri_norms=fn.astype(np.float32),
        tri_rgb=rgb_cat,
        tri_team=team_cat,
        radius=max(24.0, min(180.0, rad)),
        height=max(40.0, min(260.0, h_max)),
    )


# ════════════════════════════════════════════════════════════════════════════
# 4. 魔兽资源加载器（本地 resource/assets + 客户端 MPQ 缓存）
# ════════════════════════════════════════════════════════════════════════════


class War3AssetLoader:
    def __init__(self) -> None:
        self._war3_dir: Optional[Path] = None
        self._map_lni_dir: Optional[Path] = None
        self._project_dir: Optional[Path] = None
        self._mpqs: List[MpqArchive] = []
        self._mesh_cache: Dict[str, Optional[MdxMesh]] = {}
        self._tex_model_cache: Dict[str, Optional[MdxTexturedModel]] = {}
        self._blp_cache: Dict[str, Optional[Image.Image]] = {}
        self._dnc_cache: Dict[str, Optional[bytes]] = {}
        self._path_tex_cache: Dict[str, Optional[np.ndarray]] = {}
        self._slk_weather: Optional[Dict[str, Dict[str, object]]] = None
        self._slk_terrain: Optional[Dict[str, str]] = None
        self._slk_terrain_catalog: Optional[List[Dict[str, str]]] = None
        self._slk_cliffs: Optional[Dict[str, Dict[str, str]]] = None
        self._slk_water: Optional[Dict[str, Dict[str, object]]] = None
        self._slk_units: Optional[Dict[str, Dict[str, str]]] = None
        self._we_strings: Optional[Dict[str, str]] = None
        self._unit_anim_props: Optional[Dict[str, str]] = None
        self._doodad_catalog: Optional[Dict[str, Dict[str, str]]] = None

    def configure(self, war3_dir: str | Path | None, map_lni_dir: str | Path | None, project_dir: str | Path | None) -> None:
        wdir = Path(war3_dir) if war3_dir else None
        map_lni_dir = Path(map_lni_dir) if map_lni_dir else None
        project_dir = Path(project_dir) if project_dir else None
        if wdir != self._war3_dir:
            self._war3_dir = wdir
            self._mpqs = []
            if wdir and wdir.is_dir():
                for name in ("War3Patch.mpq", "War3x.mpq", "War3xLocal.mpq", "war3.mpq"):
                    p = wdir / name
                    if p.is_file():
                        arc = MpqArchive(p)
                        if arc._valid:
                            self._mpqs.append(arc)
            self.invalidate_resource_caches()
            self.invalidate_slk_caches()
        if map_lni_dir != self._map_lni_dir or project_dir != self._project_dir:
            self._map_lni_dir = map_lni_dir
            self._project_dir = project_dir
            self.invalidate_resource_caches()
            self.invalidate_slk_caches()

    @staticmethod
    def _normalize_asset_path(rel_path: str) -> str:
        norm = (rel_path or "").strip().replace("/", "\\")
        while "\\\\" in norm:
            norm = norm.replace("\\\\", "\\")
        return norm.lstrip("\\")

    def read_asset_bytes(self, rel_path: str) -> Optional[bytes]:
        if not rel_path:
            return None
        norm = self._normalize_asset_path(rel_path)
        if not norm:
            return None
        # 1. 优先索引项目美术源目录 assets/ 与 src/assets/，其次查地图内 resource/ 与 map/
        for base in (
            self._project_dir / "assets" if self._project_dir else None,
            self._project_dir / "src" / "assets" if self._project_dir else None,
            self._map_lni_dir / "resource" if self._map_lni_dir else None,
            self._map_lni_dir / "map" if self._map_lni_dir else None,
        ):
            if base and base.is_dir():
                cand = base / Path(norm.replace("\\", "/"))
                if cand.is_file():
                    try:
                        return cand.read_bytes()
                    except Exception:
                        pass
        # 2. 回退到魔兽客户端 MPQ
        for arc in self._mpqs:
            data = arc.read_file(norm)
            if data is not None:
                return data
        return None

    def read_mpq_only_bytes(self, rel_path: str) -> Optional[bytes]:
        """仅从魔兽客户端 MPQ 读取（用于 War3 1.27a 不允许地图内覆写的全局引擎表，如 TerrainArt\\*.slk）。"""
        if not rel_path:
            return None
        norm = self._normalize_asset_path(rel_path)
        if not norm:
            return None
        for arc in self._mpqs:
            data = arc.read_file(norm)
            if data is not None:
                return data
        return None

    def _parse_slk_rows(self, rel_path: str, *, mpq_only: bool = False) -> List[Dict[str, str]]:
        raw = self.read_mpq_only_bytes(rel_path) if mpq_only else self.read_asset_bytes(rel_path)
        if not raw:
            return []
        rows: Dict[int, Dict[int, str]] = {}
        cur_y = 0
        for ln in raw.decode("latin1", errors="ignore").splitlines():
            if not ln.startswith("C;"):
                continue
            x = None
            val = None
            for part in ln[2:].split(";"):
                if part.startswith("Y"):
                    try:
                        cur_y = int(part[1:])
                    except ValueError:
                        pass
                elif part.startswith("X"):
                    try:
                        x = int(part[1:])
                    except ValueError:
                        pass
                elif part.startswith("K"):
                    val = part[1:].strip().strip('"')
            if x is not None and val is not None:
                rows.setdefault(cur_y, {})[x] = val
        hdr = rows.get(1, {})
        out: List[Dict[str, str]] = []
        for y in sorted(rows):
            if y <= 1:
                continue
            r = rows[y]
            out.append({hdr.get(k, str(k)): v for k, v in r.items()})
        return out

    def unit_model_paths(self) -> Dict[str, str]:
        return {row["unitUIID"].strip(): row["file"].strip()
                for row in self._parse_slk_rows(r"Units\UnitUI.slk")
                if row.get("unitUIID") and row.get("file")}

    def get_terrain_slk(self) -> Dict[str, str]:
        """解析 TerrainArt\\Terrain.slk -> {tileID: 'dir\\file.blp'}（支持全部 100+ 原版地表）。"""
        if self._slk_terrain is not None:
            return self._slk_terrain
        res: Dict[str, str] = {}
        for row in self._parse_slk_rows(r"TerrainArt\Terrain.slk", mpq_only=True):
            tid = row.get("tileID", "").strip()
            d = row.get("dir", "").strip()
            f = row.get("file", "").strip()
            if tid and d and f:
                res[tid] = f"{d}\\{f}.blp"
        self._slk_terrain = res
        return res

    _TILESET_DIR_CN: Dict[str, Tuple[str, str]] = {
        "LordaeronSummer": ("L", "洛丹伦·夏季"),
        "LordaeronFall": ("F", "洛丹伦·秋季"),
        "LordaeronWinter": ("W", "洛丹伦·冬季"),
        "Barrens": ("B", "贫瘠之地"),
        "Ashenvale": ("A", "灰谷"),
        "Felwood": ("C", "费伍德森林"),
        "Northrend": ("N", "诺森德"),
        "Cityscape": ("Y", "城邦"),
        "Village": ("V", "村庄"),
        "VillageFall": ("Q", "村庄·秋季"),
        "Dalaran": ("X", "达拉然"),
        "DalaranRuins": ("J", "达拉然废墟"),
        "Dungeon": ("D", "地下城"),
        "Dungeon2": ("G", "地下城2"),
        "Icecrown": ("I", "冰冠冰川"),
        "Outland": ("O", "外域"),
        "BlackCitadel": ("K", "黑暗城堡"),
        "Ruins": ("Z", "沉没废墟"),
    }

    def get_terrain_tile_catalog(self) -> List[Dict[str, str]]:
        """返回可供地图添加的 141 种原版地表目录（已过滤 36 个内部悬崖专用格，附带官方中文名与图块集分类）。"""
        if self._slk_terrain_catalog is not None:
            return self._slk_terrain_catalog
        we = self.get_we_strings()
        out: List[Dict[str, str]] = []
        for row in self._parse_slk_rows(r"TerrainArt\Terrain.slk", mpq_only=True):
            tid = row.get("tileID", "").strip()
            d = row.get("dir", "").strip()
            f = row.get("file", "").strip()
            if not (tid and d and f):
                continue
            # 过滤 36 个内部悬崖专用格（cAc1 / cLc2 等，WE 不允许作为普通地表槽添加）
            cliff_set = row.get("cliffSet", "-1").strip()
            if cliff_set not in ("-1", "") or tid.startswith("c"):
                continue
            we_key = row.get("name", "").strip()
            cn_name = we.get(we_key, "").strip() or row.get("comment", "").strip() or tid
            ts_dir = d.replace("/", "\\").split("\\")[-1]
            ts_char, ts_cn = self._TILESET_DIR_CN.get(ts_dir, (tid[:1].upper(), ts_dir))
            out.append(
                {
                    "id": tid,
                    "name": cn_name,
                    "tileset_char": ts_char,
                    "tileset_dir": ts_dir,
                    "tileset_cn": ts_cn,
                    "blp": f"{d}\\{f}.blp",
                }
            )
        self._slk_terrain_catalog = out
        return out

    def get_cliff_slk(self) -> Dict[str, Dict[str, str]]:
        """解析 TerrainArt\\CliffTypes.slk -> {cliffID: {tex, model_dir, ramp_dir, ground_tile, upper_tile, cliff_class}}。"""
        if self._slk_cliffs is not None:
            return self._slk_cliffs
        res: Dict[str, Dict[str, str]] = {}
        for row in self._parse_slk_rows(r"TerrainArt\CliffTypes.slk", mpq_only=True):
            cid = row.get("cliffID", "").strip()
            td = row.get("texDir", "").strip()
            tf = row.get("texFile", "").strip()
            md = row.get("cliffModelDir", "Cliffs").strip() or "Cliffs"
            rd = row.get("rampModelDir", "CliffTrans").strip() or ("CityCliffTrans" if md == "CityCliffs" else "CliffTrans")
            gt = row.get("groundTile", "").strip()
            ut = row.get("upperTile", "_").strip()
            cc = row.get("cliffClass", "").strip()
            if cid:
                res[cid] = {
                    "tex": f"{td}\\{tf}.blp" if (td and tf) else r"ReplaceableTextures\Cliff\Cliff0.blp",
                    "model_dir": md,
                    "ramp_dir": rd,
                    "ground_tile": gt,
                    "upper_tile": ut,
                    "cliff_class": cc,
                }
        self._slk_cliffs = res
        return res

    def invalidate_resource_caches(self) -> None:
        """清空贴图与模型缓存（保留 MPQ 句柄与原版 SLK 基表，用于重载地图内 resource/ 自定义资源）。"""
        self._mesh_cache.clear()
        self._tex_model_cache.clear()
        self._blp_cache.clear()
        self._dnc_cache.clear()
        self._path_tex_cache.clear()

    def invalidate_slk_caches(self) -> None:
        """清空所有 SLK 与贴图缓存。"""
        self._slk_cliffs = None
        self._slk_terrain = None
        self._slk_terrain_catalog = None
        self._slk_water = None
        self._slk_weather = None
        self._slk_units = None
        self._we_strings = None
        self._unit_anim_props = None
        self._doodad_catalog = None
        self._blp_cache.clear()

    def get_weather_slk(self) -> Dict[str, Dict[str, object]]:
        """Read weather effects with normalized RGB and alpha at each life stage."""
        if self._slk_weather is not None:
            return self._slk_weather
        result: Dict[str, Dict[str, object]] = {}
        for source in self._parse_slk_rows(r"TerrainArt\Weather.slk"):
            row = {k.lower(): v.strip() for k, v in source.items()}
            effect = row.get("effectid", "")
            if not effect:
                continue

            def number(*keys: str, default: float = 0.0) -> float:
                for key in keys:
                    try:
                        value = float(row[key])
                    except (KeyError, ValueError):
                        continue
                    if math.isfinite(value):
                        return value
                return default

            directory = row.get("texdir", "").rstrip("\\/")
            name = row.get("texfile", "")
            if name and not name.lower().endswith(".blp"):
                name += ".blp"
            entry: Dict[str, object] = {
                "tex_path": f"{directory}\\{name}" if directory and name else name,
                "alpha_mode": int(number("alphamode")),
                "height": number("height"),
                "angx": number("angx"),
                "angy": number("angy"),
                "particles": int(number("particles")),
                "veloc": number("veloc"),
                "lifespan": number("lifespan"),
            }
            for stage in ("start", "mid", "end"):
                rgba = []
                for channel in ("red", "green", "blue", "alpha"):
                    value = number(stage + channel[0], channel[0] + stage, channel + stage,
                                   stage + channel, default=255.0)
                    rgba.append(min(255.0, max(0.0, value)) / 255.0)
                entry[f"color_{stage}"] = tuple(rgba[:3])
                entry[f"alpha_{stage}"] = rgba[3]
                entry[f"scale_{stage}"] = number("scale" + stage, stage + "scale", default=1.0)
            result[effect] = entry
        self._slk_weather = result
        return result

    def load_dnc_lighting(
        self, light_env: str, is_unit: bool, time_01: float,
    ) -> Optional[Dict[str, Tuple[float, ...]]]:
        code = (light_env or "").strip().upper()
        name = {
            "A": "Ashenvale", "B": "Ashenvale", "Q": "Ashenvale", "G": "Ashenvale",
            "X": "Dalaran", "O": "Dalaran", "D": "Dungeon", "N": "Felwood", "U": "Underground",
        }.get(code, "Lordaeron")
        for environment in dict.fromkeys((name, "Lordaeron")):
            base = f"DNC{environment}"
            stem = base + ("Unit" if is_unit else "Terrain")
            path = rf"Environment\DNC\{base}\{stem}\{stem}.mdx"
            if path not in self._dnc_cache:
                self._dnc_cache[path] = self.read_asset_bytes(path)
            raw = self._dnc_cache[path]
            if raw:
                lighting = evaluate_dnc_light(raw, time_01)
                if lighting is not None:
                    return lighting
        return None

    def load_path_tex_grid(self, path_tex: str) -> Optional[np.ndarray]:
        """WPM flags in map order, with row zero at the southern edge."""
        path = self._normalize_asset_path(path_tex or "")
        key = path.lower()
        if key in ("", "_", "-", "none"):
            return None
        if key in self._path_tex_cache:
            return self._path_tex_cache[key]
        grid = None
        candidates = [path] if Path(path).suffix else [path, path + ".tga", path + ".blp"]
        for candidate in candidates:
            data = self.read_asset_bytes(candidate)
            if not data:
                continue
            try:
                image = decode_blp1(data) if data.startswith(b"BLP1") else Image.open(io.BytesIO(data))
                if image is None:
                    continue
                with image:
                    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
            except (OSError, ValueError, Image.DecompressionBombError):
                continue
            red, green, blue = np.moveaxis(rgb >> 7, -1, 0)
            flags = (red << 1) | (green << 2) | (blue << 3)
            grid = np.ascontiguousarray(flags[::-1, :], dtype=np.uint8)
            break
        self._path_tex_cache[key] = grid
        return grid


    def get_water_slk(self) -> Dict[str, Dict[str, object]]:
        """解析 TerrainArt\\Water.slk -> {tileset_char: {height_off, tex_file, num_tex, cells, smin, smax, dmax}}。"""
        if self._slk_water is not None:
            return self._slk_water
        res: Dict[str, Dict[str, object]] = {}
        for row in self._parse_slk_rows(r"TerrainArt\Water.slk", mpq_only=True):
            wid = row.get("waterID", "").strip()
            if not wid.endswith("Sha") or len(wid) < 4:
                continue
            ts = wid[0].upper()
            try:
                h_off = float(row.get("height", "-0.7")) * 128.0
            except ValueError:
                h_off = -89.6
            try:
                cells = max(1.0, float(row.get("cells", "2")))
            except ValueError:
                cells = 2.0
            try:
                num_tex = max(1, int(float(row.get("numTex", "45"))))
            except ValueError:
                num_tex = 45
            def _f(key: str, default: float) -> float:
                try:
                    return float(row.get(key, default)) / 255.0
                except ValueError:
                    return default / 255.0
            res[ts] = {
                "height_off": h_off,
                "tex_file": row.get("texFile", r"ReplaceableTextures\Water\Water").strip() or r"ReplaceableTextures\Water\Water",
                "num_tex": num_tex,
                "cells": cells,
                "smin": (_f("Smin_R", 255), _f("Smin_G", 255), _f("Smin_B", 255), _f("Smin_A", 10)),
                "smax": (_f("Smax_R", 117), _f("Smax_G", 117), _f("Smax_B", 200), _f("Smax_A", 175)),
                "dmax": (_f("Dmax_R", 96), _f("Dmax_G", 96), _f("Dmax_B", 192), _f("Dmax_A", 245)),
            }
        self._slk_water = res
        return res

    def get_unit_anim_props(self) -> Dict[str, str]:
        """解析 MPQ 中 Units\\*UnitFunc.txt 的 Animprops 字段（如 edcm -> 'alternateex' 熊形态）。"""
        if self._unit_anim_props is not None:
            return self._unit_anim_props
        res: Dict[str, str] = {}
        func_files = (
            r"Units\HumanUnitFunc.txt",
            r"Units\OrcUnitFunc.txt",
            r"Units\NightElfUnitFunc.txt",
            r"Units\UndeadUnitFunc.txt",
            r"Units\NeutralUnitFunc.txt",
            r"Units\CampaignUnitFunc.txt",
        )
        for rel in func_files:
            raw = self.read_asset_bytes(rel)
            if not raw:
                continue
            cur_id = ""
            for ln in raw.decode("utf-8", errors="ignore").splitlines():
                s = ln.strip()
                if not s or s.startswith("//"):
                    continue
                if s.startswith("[") and s.endswith("]"):
                    cur_id = s[1:-1].strip()
                elif cur_id and s.lower().startswith("animprops="):
                    val = s.split("=", 1)[1].strip().lower()
                    if val:
                        res[cur_id] = val
        self._unit_anim_props = res
        return res

    def load_blp(self, rel_path: str) -> Optional[Image.Image]:
        norm = self._normalize_asset_path(rel_path)
        key = norm.lower()
        if not key:
            return None
        if key in self._blp_cache:
            return self._blp_cache[key]
        raw = self.read_asset_bytes(norm)
        if not raw and norm.lower().startswith("war3mapimported\\"):
            # Some unpacked projects store imported textures at the asset root.
            relative = norm.split("\\", 1)[1]
            if relative and "\\" not in relative and ":" not in relative and relative not in (".", ".."):
                raw = self.read_asset_bytes(relative)
        img = decode_blp1(raw) if raw else None
        self._blp_cache[key] = img
        return img

    def get_we_strings(self) -> Dict[str, str]:
        """解析魔兽 MPQ 的 UI\\WorldEditStrings.txt 与 UI\\WorldEditGameStrings.txt（含中文 WESTRING_DOOD_* / WESTRING_DEST_* 词条）。"""
        if self._we_strings is not None:
            return self._we_strings
        res: Dict[str, str] = {}
        for rel in (r"UI\WorldEditStrings.txt", r"UI\WorldEditGameStrings.txt"):
            raw = self.read_asset_bytes(rel)
            if not raw:
                continue
            for ln in raw.decode("utf-8", errors="ignore").splitlines():
                s = ln.strip()
                if not s or s.startswith("//") or s.startswith("[") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"')
                if k and v:
                    res[k] = v
        self._we_strings = res
        return res

    def get_unit_slk(self) -> Dict[str, Dict[str, str]]:
        """基于魔兽真实 MPQ 合并解析 UnitUI.slk / UnitData.slk / UnitBalance.slk 与 *UnitStrings.txt / *UnitFunc.txt（全部 836 单位）。"""
        if self._slk_units is not None:
            return self._slk_units

        def shadow_name(value: str) -> str:
            value = value.strip()
            return "" if value.lower() in ("_", "-", "none") else value

        res: Dict[str, Dict[str, str]] = {}
        for row in self._parse_slk_rows(r"Units\UnitUI.slk"):
            uid = row.get("unitUIID", "").strip()
            if not uid:
                continue
            res[uid] = {
                "file": row.get("file", "").strip(),
                "name": row.get("name", "").strip() or uid,
                "model_scale": row.get("modelScale", "1.0").strip() or "1.0",
                "sel_scale": row.get("scale", "1.0").strip() or "1.0",
                "red": row.get("red", "255").strip() or "255",
                "green": row.get("green", "255").strip() or "255",
                "blue": row.get("blue", "255").strip() or "255",
                "unit_shadow": shadow_name(row.get("unitShadow", "")),
                "building_shadow": shadow_name(row.get("buildingShadow", "")),
                "shadow_w": row.get("shadowW", "0").strip() or "0",
                "shadow_h": row.get("shadowH", "0").strip() or "0",
                "shadow_x": row.get("shadowX", "0").strip() or "0",
                "shadow_y": row.get("shadowY", "0").strip() or "0",
                "shadow_on_water": row.get("shadowOnWater", "0").strip() or "0",
                "max_pitch": row.get("maxPitch", "0").strip() or "0",
                "max_roll": row.get("maxRoll", "0").strip() or "0",
                "move_height": "0",
                "move_type": "",
                "path_tex": "",
                "race": "",
                "collision": "32",
                "is_bldg": "0",
                "art": "",
                "anim_props": "",
            }
        for row in self._parse_slk_rows(r"Units\UnitData.slk"):
            uid = row.get("unitID", "").strip()
            if not uid or uid not in res:
                continue
            d = res[uid]
            pt = row.get("pathTex", "").strip()
            d["path_tex"] = "" if pt in ("_", "-", "none") else pt
            d["move_height"] = row.get("moveHeight", "0").strip() or "0"
            d["move_type"] = row.get("movetp", "").strip()
            d["race"] = row.get("race", "").strip()
        for row in self._parse_slk_rows(r"Units\UnitBalance.slk"):
            uid = row.get("unitBalanceID", "").strip()
            if not uid or uid not in res:
                continue
            d = res[uid]
            d["collision"] = row.get("collision", "32").strip() or "32"
            d["is_bldg"] = row.get("isbldg", "0").strip() or "0"

        for rel in (
            r"Units\HumanUnitStrings.txt",
            r"Units\OrcUnitStrings.txt",
            r"Units\NightElfUnitStrings.txt",
            r"Units\UndeadUnitStrings.txt",
            r"Units\NeutralUnitStrings.txt",
            r"Units\CampaignUnitStrings.txt",
        ):
            raw = self.read_asset_bytes(rel)
            if not raw:
                continue
            cur_id = ""
            for ln in raw.decode("utf-8", errors="ignore").splitlines():
                s = ln.strip()
                if not s or s.startswith("//"):
                    continue
                if s.startswith("[") and s.endswith("]"):
                    cur_id = s[1:-1].strip()
                elif cur_id in res and s.lower().startswith("name="):
                    v = s.split("=", 1)[1].strip().strip('"')
                    if v:
                        res[cur_id]["name"] = v

        for rel in (
            r"Units\HumanUnitFunc.txt",
            r"Units\OrcUnitFunc.txt",
            r"Units\NightElfUnitFunc.txt",
            r"Units\UndeadUnitFunc.txt",
            r"Units\NeutralUnitFunc.txt",
            r"Units\CampaignUnitFunc.txt",
        ):
            raw = self.read_asset_bytes(rel)
            if not raw:
                continue
            cur_id = ""
            for ln in raw.decode("utf-8", errors="ignore").splitlines():
                s = ln.strip()
                if not s or s.startswith("//"):
                    continue
                if s.startswith("[") and s.endswith("]"):
                    cur_id = s[1:-1].strip()
                elif cur_id in res:
                    low = s.lower()
                    if low.startswith("art="):
                        v = s.split("=", 1)[1].strip().strip('"').split(",")[0].strip()
                        if v:
                            res[cur_id]["art"] = v
                    elif low.startswith("animprops="):
                        v = s.split("=", 1)[1].strip().lower()
                        if v:
                            res[cur_id]["anim_props"] = v
        self._slk_units = res
        return res

    def get_doodad_catalog(self) -> Dict[str, Dict[str, str]]:
        """合并解析 Doodads\\Doodads.slk（469）与 Units\\DestructableData.slk（247），并接入 WorldEditStrings 中文译名与完整通行/缩放/朝向字段。"""
        if self._doodad_catalog is not None:
            return self._doodad_catalog
        we_str = self.get_we_strings()
        we_str_lower = {k.lower(): v for k, v in we_str.items()}
        res: Dict[str, Dict[str, str]] = {}

        def _clean(val: str) -> str:
            v = (val or "").strip()
            return "" if v in ("_", "-", "none") else v

        def _tr_we(raw_key: str) -> str:
            rk = (raw_key or "").strip()
            if not rk:
                return ""
            return we_str.get(rk) or we_str_lower.get(rk.lower(), "")

        for row in self._parse_slk_rows(r"Doodads\Doodads.slk"):
            did = row.get("doodID", "").strip()
            fpath = row.get("file", "").strip()
            if not did or not fpath:
                continue
            raw_name = row.get("Name", "").strip()
            cn_name = _tr_we(raw_name)
            fallback = (row.get("comment") or raw_name or did).strip()
            name = cn_name or fallback
            res[did] = {
                "file": fpath,
                "name": name,
                "num_var": row.get("numVar", "1").strip() or "1",
                "def_scale": row.get("defScale", "1.0").strip() or "1.0",
                "max_pitch": row.get("maxPitch", "0"),
                "max_roll": row.get("maxRoll", "0"),
                "shadow": row.get("shadow", "1"),
                "vert_colors": ";".join(
                    ",".join(row.get(f"vert{c}{i:02d}", "255").strip() or "255" for c in "RGB")
                    for i in range(1, 11)
                ),
                "min_scale": row.get("minScale", "0.8").strip() or "0.8",
                "max_scale": row.get("maxScale", "1.2").strip() or "1.2",
                "fixed_rot": row.get("fixedRot", "-1").strip() or "-1",
                "path_tex": _clean(row.get("pathTex", "")),
                "walkable": row.get("walkable", "0").strip() or "0",
                "floats": row.get("floats", "0").strip() or "0",
                "category": row.get("category", "").strip(),
                "tilesets": row.get("tilesets", "").strip(),
                "color_r": row.get("vertR01", "255").strip() or "255",
                "color_g": row.get("vertG01", "255").strip() or "255",
                "color_b": row.get("vertB01", "255").strip() or "255",
                "tex_id": "",
                "tex_file": "",
                "kind": "doodad",
            }
        for row in self._parse_slk_rows(r"Units\DestructableData.slk"):
            did = row.get("DestructableID", "").strip()
            fpath = row.get("file", "").strip()
            if not did or not fpath:
                continue
            raw_name = row.get("Name", "").strip()
            cn_name = _tr_we(raw_name)
            fallback = (row.get("comment") or raw_name or did).strip()
            name = cn_name or fallback
            raw_suf = _clean(row.get("EditorSuffix", ""))
            cn_suf = _tr_we(raw_suf) if raw_suf else ""
            if cn_suf and cn_suf not in name:
                name = f"{name} {cn_suf}"
            tid = _clean(row.get("texID", ""))
            tfile = _clean(row.get("texFile", ""))
            min_s = row.get("minScale", "0.8").strip() or "0.8"
            max_s = row.get("maxScale", "1.2").strip() or "1.2"
            cr, cg, cb = (row.get("color" + c, "255").strip() or "255" for c in "RGB")
            res[did] = {
                "file": fpath,
                "name": name,
                "num_var": row.get("numVar", "1").strip() or "1",
                "def_scale": "1.0",
                "min_scale": min_s,
                "max_scale": max_s,
                "fixed_rot": row.get("fixedRot", "-1").strip() or "-1",
                "path_tex": _clean(row.get("pathTex", "")),
                "walkable": row.get("walkable", "0").strip() or "0",
                "floats": "0",
                "category": row.get("category", "").strip(),
                "tilesets": row.get("tilesets", "").strip(),
                "color_r": cr,
                "color_g": cg,
                "color_b": cb,
                "max_pitch": row.get("maxPitch", "0"),
                "max_roll": row.get("maxRoll", "0"),
                "shadow": row.get("shadow", "1"),
                "radius": row.get("radius", "0"),
                "vert_colors": f"{cr},{cg},{cb}",
                "tex_id": tid,
                "tex_file": f"{tfile}.blp" if (tfile and not tfile.lower().endswith(".blp")) else tfile,
                "kind": "destructable",
            }
        self._doodad_catalog = res
        return res

    def load_mdx_textured(
        self,
        model_path: str,
        variation: int = -1,
        replaceable_tex: Optional[Dict[int, str]] = None,
    ) -> Optional[MdxTexturedModel]:
        if not model_path:
            return None
        norm = self._normalize_asset_path(model_path)
        if not norm:
            return None
        if norm.lower().endswith(".mdl"):
            norm = norm[:-4]
        elif norm.lower().endswith(".mdx"):
            norm = norm[:-4]
        rep_sig = "|".join(f"{k}={v.lower()}" for k, v in sorted((replaceable_tex or {}).items()))
        key = f"{norm.lower()}|v={variation}|{rep_sig}"
        if key in self._tex_model_cache:
            return self._tex_model_cache[key]

        cands: List[str] = []
        if variation >= 0:
            cands.append(f"{norm}{variation}.mdx")
            if variation != 0:
                cands.append(f"{norm}0.mdx")
        cands.append(f"{norm}.mdx")
        if variation < 0:
            cands.append(f"{norm}0.mdx")

        raw = None
        for cand in cands:
            raw = self.read_asset_bytes(cand)
            if raw:
                break
        mdl = _parse_mdx_textured(raw, replaceable_tex=replaceable_tex) if raw else None
        self._tex_model_cache[key] = mdl
        return mdl

    def load_mdx(self, model_path: str) -> Optional[MdxMesh]:
        if not model_path:
            return None
        norm = self._normalize_asset_path(model_path)
        if not norm:
            return None
        if norm.lower().endswith(".mdl"):
            norm = norm[:-4] + ".mdx"
        elif not norm.lower().endswith(".mdx"):
            norm = norm + ".mdx"
        key = norm.lower()
        if key in self._mesh_cache:
            return self._mesh_cache[key]
        raw = self.read_asset_bytes(norm)
        mesh = _parse_mdx_bytes(raw, self.load_blp) if raw else None
        self._mesh_cache[key] = mesh
        return mesh


# ════════════════════════════════════════════════════════════════════════════
# 5. 将所有可见单位的真实 3D MDX 模型直接渲染到 3D 地形帧图像上
# ════════════════════════════════════════════════════════════════════════════


def _hex_to_rgb(h: str) -> Tuple[int, int, int]:
    s = h.lstrip("#")
    if len(s) == 6:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    return (245, 158, 11)


def render_units_onto_3d_image(
    img: Image.Image,
    w3e: W3eMap,
    cam,
    r3d,
    units: Sequence[PlacedUnit],
    unit_meta_map: Dict[str, Dict[str, str]],
    asset_loader: War3AssetLoader,
    selected_unit_idx: Optional[int] = None,
    interactive: bool = False,
) -> None:
    """将单位的真实 3D MDX 网格与地面阴影直接光栅化到 3D 地形帧 PIL Image 上。"""
    if not units:
        return
    cw, ch = img.size
    draw = ImageDraw.Draw(img, "RGBA")

    # 预计算相机矩阵（与 WECamera.basis() 返回顺序 eye, forward, right, up 保持一致）
    eye, forward, right, up = cam.basis()
    fov_scale = (ch * 0.5) / math.tan(math.radians(cam.fov_y_deg * 0.5))
    cx_h = cw * 0.5
    cy_h = ch * 0.5
    light_dir = np.array([-0.45, 0.35, 0.82], dtype=np.float32)
    light_dir /= np.linalg.norm(light_dir)

    # 先按相机深度由远到近排序单位
    visible: List[Tuple[float, int, PlacedUnit, float]] = []
    for idx, u in enumerate(units):
        if u.type_id == "sloc":
            continue
        gx, gy = w3e.world_to_grid(u.x, u.y)
        gz = r3d.sample_ground_z(w3e, gx, gy)
        proj = r3d.project_world(cam, u.x, u.y, gz + 24.0, cw, ch)
        if proj is None:
            continue
        sx, sy, depth = proj
        if -140 <= sx <= cw + 140 and -140 <= sy <= ch + 140:
            visible.append((depth, idx, u, gz))
    visible.sort(key=lambda t: -t[0])

    for depth, idx, u, gz in visible:
        meta = unit_meta_map.get(u.type_id, {})
        model_path = meta.get("file", "")
        base_mscale = 1.0
        try:
            base_mscale = max(0.35, min(3.0, float(meta.get("model_scale", "1.0") or 1.0)))
        except ValueError:
            base_mscale = 1.0
        sc = max(0.3, min(3.5, float(u.scale or 1.0))) * base_mscale
        owner_rgb = _hex_to_rgb(OWNER_COLOR_MAP.get(u.player, "#F59E0B"))
        is_sel = idx == selected_unit_idx

        mesh = asset_loader.load_mdx(model_path) if model_path else None
        if mesh is None:
            # 无 MPQ 或找不到模型时，绘制立体阴影 + 团队色立体底座兜底
            p0 = r3d.project_world(cam, u.x, u.y, gz + 18.0, cw, ch)
            if p0 is None:
                continue
            sx, sy, d0 = p0
            r = max(6, min(18, int(round(16000.0 / max(400.0, d0) * sc))))
            draw.ellipse((sx - r - 2, sy + int(r * 0.2), sx + r + 2, sy + int(r * 1.1)), fill=(8, 12, 22, 150))
            if is_sel:
                draw.ellipse((sx - r - 5, sy - r - 5, sx + r + 5, sy + r + 5), outline=(250, 204, 21, 255), width=2)
            draw.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(*owner_rgb, 240), outline=(255, 255, 255, 255), width=2)
            continue

        # 1. 地面投影阴影椭圆 + 选中光环
        p_ground = r3d.project_world(cam, u.x, u.y, gz + 2.0, cw, ch)
        if p_ground is not None:
            gsx, gsy, gd = p_ground
            sr_x = max(6.0, min(68.0, (mesh.radius * sc * 0.95) * fov_scale / max(200.0, gd)))
            sr_y = sr_x * 0.55
            draw.ellipse((gsx - sr_x, gsy - sr_y, gsx + sr_x, gsy + sr_y), fill=(6, 10, 18, 125))
            if is_sel:
                draw.ellipse(
                    (gsx - sr_x * 1.25, gsy - sr_y * 1.25, gsx + sr_x * 1.25, gsy + sr_y * 1.25),
                    outline=(52, 211, 153, 255),
                    width=2,
                )

        # 2. 世界变换（缩放 + 绕 Z 轴朝向旋转 + 平移到地表）
        # War3 MDX 模型默认朝向 +X（0°），直接按 u.angle_deg 旋转
        rad = math.radians(float(u.angle_deg))
        ca, sa = math.cos(rad), math.sin(rad)

        vx = mesh.verts[:, 0] * sc
        vy = mesh.verts[:, 1] * sc
        vz = mesh.verts[:, 2] * sc
        wx = vx * ca - vy * sa + u.x
        wy = vx * sa + vy * ca + u.y
        wz = vz + gz

        # 相机空间变换
        dx = wx - eye[0]
        dy = wy - eye[1]
        dz = wz - eye[2]
        cam_z = dx * forward[0] + dy * forward[1] + dz * forward[2]
        if float(cam_z.max()) <= 40.0:
            continue
        inv_z = fov_scale / np.maximum(40.0, cam_z)
        cam_x = (dx * right[0] + dy * right[1] + dz * right[2]) * inv_z + cx_h
        cam_y = cy_h - (dx * up[0] + dy * up[1] + dz * up[2]) * inv_z

        tris = mesh.tris
        norms = mesh.tri_norms
        rgb_base = mesh.tri_rgb
        team_mask = mesh.tri_team

        i0, i1, i2 = tris[:, 0], tris[:, 1], tris[:, 2]
        # 裁剪相机后方三角形
        valid = (cam_z[i0] > 40.0) & (cam_z[i1] > 40.0) & (cam_z[i2] > 40.0)
        if not np.any(valid):
            continue
        x0, y0 = cam_x[i0], cam_y[i0]
        x1, y1 = cam_x[i1], cam_y[i1]
        x2, y2 = cam_x[i2], cam_y[i2]

        # 屏幕空间面积剔除（过小或退化面直接跳过；交互拖动期放宽面积阈值提速且不产生破洞）
        area2 = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        min_area = 2.0 if interactive else 0.35
        vis_idx = np.flatnonzero(valid & (np.abs(area2) > min_area))
        if len(vis_idx) == 0:
            continue

        # 旋转后的面法线做双面 Lambert 光照（对齐 WE 偏亮通透光照）
        nx = norms[vis_idx, 0] * ca - norms[vis_idx, 1] * sa
        ny = norms[vis_idx, 0] * sa + norms[vis_idx, 1] * ca
        nz = norms[vis_idx, 2]
        ndotl = np.abs(nx * light_dir[0] + ny * light_dir[1] + nz * light_dir[2])
        shade = 0.58 + 0.56 * ndotl

        # 计算每个可见三角形颜色（队伍色区域自动混入所属玩家色）
        cols = rgb_base[vis_idx].copy()
        tm = team_mask[vis_idx]
        if np.any(tm):
            cols[tm, 0] = owner_rgb[0]
            cols[tm, 1] = owner_rgb[1]
            cols[tm, 2] = owner_rgb[2]
        cols = np.clip(cols * shade[:, None], 0, 255).astype(np.uint8)

        # 按三角形中心深度由远到近排序（画家算法）
        tri_depth = (cam_z[i0[vis_idx]] + cam_z[i1[vis_idx]] + cam_z[i2[vis_idx]]) * (1.0 / 3.0)
        order = np.argsort(-tri_depth)

        sx0 = x0[vis_idx]
        sy0 = y0[vis_idx]
        sx1 = x1[vis_idx]
        sy1 = y1[vis_idx]
        sx2 = x2[vis_idx]
        sy2 = y2[vis_idx]

        for k in order:
            r_c, g_c, b_c = int(cols[k, 0]), int(cols[k, 1]), int(cols[k, 2])
            draw.polygon(
                ((float(sx0[k]), float(sy0[k])), (float(sx1[k]), float(sy1[k])), (float(sx2[k]), float(sy2[k]))),
                fill=(r_c, g_c, b_c, 255),
            )
