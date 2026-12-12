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
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .store import OWNER_COLOR_MAP, PlacedUnit, W3eMap

# ════════════════════════════════════════════════════════════════════════════
# 1. 纯 Python MPQ v1 档案读取器（缓存 Hash Table & Block Table）
# ════════════════════════════════════════════════════════════════════════════


from .blp_codec import decode_blp1, encode_blp1
from .mpq_archive import MpqArchive

# ════════════════════════════════════════════════════════════════════════════
# 3. 魔兽3 MDX v800 模型网格解析
# ════════════════════════════════════════════════════════════════════════════

_SKIP_TEX_KEYWORDS = ("gutz", "glow", "ribbon", "scream", "shadow", "cloud", "flare", "beam", "shockwave", "smoke")


@dataclass
class MdxTrack:
    """MDX 关键帧轨道（支持 KGTR/KGRT/KGSC/KGAO 与全局序列 GLBS）。"""

    line_type: int           # 0=DontInterp, 1=Linear, 2=Hermite, 3=Bezier
    global_seq_id: int       # -1 表示普通序列轨道，>=0 表示全局序列索引
    times: np.ndarray        # (K,) int32
    vals: np.ndarray         # (K, D) float32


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
    filter_mode: int = 0     # 0=None, 1=Transparent, 2=Blend
    two_sided: bool = False
    unshaded: bool = False
    bind_verts: Optional[np.ndarray] = None  # (V, 3) float32 绑定姿势顶点
    bind_norms: Optional[np.ndarray] = None  # (V, 3) float32 绑定姿势法线
    indices: Optional[np.ndarray] = None     # (I,) int32 展开索引
    gndx: Optional[np.ndarray] = None        # (V,) int32 每顶点所属矩阵组
    matrix_groups: Optional[List[List[int]]] = None  # 每矩阵组对应的骨骼 obj_id 列表


def _parse_mdx_track(buf: bytes, pos: int, dim: int) -> Tuple[Optional[MdxTrack], int]:
    """解析单个 MDX 关键帧轨道（pos 指向 4 字节 tag 之后的 count 字段）。"""
    if pos + 12 > len(buf):
        return None, len(buf)
    kcnt, ltype, gsid = struct.unpack_from("<IIi", buf, pos)
    pos += 12
    tan_mult = 3 if ltype >= 2 else 1
    stride = 4 + dim * 4 * tan_mult
    if kcnt == 0 or pos + kcnt * stride > len(buf):
        return None, min(len(buf), pos + kcnt * stride)
    times = np.empty(kcnt, dtype=np.int32)
    vals = np.empty((kcnt, dim), dtype=np.float32)
    fmt_val = f"<{dim}f"
    for i in range(kcnt):
        times[i] = struct.unpack_from("<i", buf, pos)[0]
        vals[i] = struct.unpack_from(fmt_val, buf, pos + 4)
        pos += stride
    return MdxTrack(line_type=int(ltype), global_seq_id=int(gsid), times=times, vals=vals), pos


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

    def has_animation(self) -> bool:
        return bool(self.nodes and (self.stand_seq is not None or self.stand_alt_seq is not None))

    def evaluate_pose(
        self,
        time_ms: float,
        alternate: bool = False,
    ) -> List[Tuple[MdxTexturedGeoset, np.ndarray, np.ndarray, float]]:
        """在给定时间（毫秒）求值 Stand 骨骼姿势与 GEOA 可见度，返回可见几何组列表。"""
        seq = (self.stand_alt_seq or self.stand_seq) if alternate else (self.stand_seq or self.stand_alt_seq)
        if seq is None or not self.nodes:
            return [(g, g.verts, g.norms, 1.0) for g in self.geosets]

        dur = max(1, seq.end_ms - seq.start_ms)
        t_ms = float(seq.start_ms) + (float(time_ms) % float(dur))
        g_time = float(time_ms)

        # 1. 按拓扑顺序求值每个骨骼/辅助节点的世界变换矩阵 M_world[obj_id]
        world_mats: Dict[int, np.ndarray] = {}
        for oid in self.node_order:
            nd = self.nodes[oid]
            t_vec = _eval_mdx_track(nd.kgtr, t_ms, seq.start_ms, seq.end_ms, self.global_seqs, g_time, _IDENT_T, False)
            q_vec = _eval_mdx_track(nd.kgrt, t_ms, seq.start_ms, seq.end_ms, self.global_seqs, g_time, _IDENT_Q, True)
            s_vec = _eval_mdx_track(nd.kgsc, t_ms, seq.start_ms, seq.end_ms, self.global_seqs, g_time, _IDENT_S, False)

            rot = _quat_to_rot3(q_vec)
            a_mat = rot * s_vec[None, :]
            piv = nd.pivot
            m_loc = np.eye(4, dtype=np.float32)
            m_loc[:3, :3] = a_mat
            m_loc[:3, 3] = piv + t_vec - a_mat @ piv

            p_mat = world_mats.get(nd.parent_id)
            world_mats[oid] = (p_mat @ m_loc) if p_mat is not None else m_loc

        # 2. 对每个可见几何组执行向量化骨骼蒙皮
        out: List[Tuple[MdxTexturedGeoset, np.ndarray, np.ndarray, float]] = []
        for geo in self.geosets:
            ga = self.geoas.get(geo.geoset_id)
            alpha = 1.0
            if ga is not None:
                def_a = np.array([ga.default_alpha], dtype=np.float32)
                alpha = float(
                    _eval_mdx_track(ga.kgao, t_ms, seq.start_ms, seq.end_ms, self.global_seqs, g_time, def_a, False)[0]
                )
            if alpha < 0.05:
                continue

            if (
                geo.bind_verts is None
                or geo.bind_norms is None
                or geo.indices is None
                or geo.gndx is None
                or not geo.matrix_groups
            ):
                out.append((geo, geo.verts, geo.norms, alpha))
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
            n_p = np.einsum("vij,vj->vi", m_v[:, :3, :3], geo.bind_norms)
            n_len = np.linalg.norm(n_p, axis=1, keepdims=True)
            n_p = n_p / np.maximum(1e-5, n_len)

            out.append(
                (
                    geo,
                    np.ascontiguousarray(v_p[geo.indices], dtype=np.float32),
                    np.ascontiguousarray(n_p[geo.indices], dtype=np.float32),
                    alpha,
                )
            )
        return out


def _parse_mdx_nodes_chunk(chunk: bytes, is_bone: bool, pivts: np.ndarray, nodes_out: Dict[int, MdxNode]) -> None:
    """解析 BONE 或 HELP 块中的所有骨骼/辅助节点及其 KGTR/KGRT/KGSC 关键帧轨道。"""
    p = 0
    total = len(chunk)
    while p + 4 <= total:
        nsz = struct.unpack_from("<I", chunk, p)[0]
        if nsz < 96 or p + nsz > total:
            break
        oid, pid, flags = struct.unpack_from("<IiI", chunk, p + 84)
        piv = pivts[oid].copy() if 0 <= oid < len(pivts) else np.zeros(3, dtype=np.float32)
        kgtr = kgrt = kgsc = None
        tp = p + 96
        tend = p + nsz
        while tp + 16 <= tend:
            ttag = chunk[tp : tp + 4]
            if ttag == b"KGTR":
                kgtr, tp = _parse_mdx_track(chunk, tp + 4, 3)
            elif ttag == b"KGRT":
                kgrt, tp = _parse_mdx_track(chunk, tp + 4, 4)
            elif ttag == b"KGSC":
                kgsc, tp = _parse_mdx_track(chunk, tp + 4, 3)
            else:
                break
        nodes_out[int(oid)] = MdxNode(
            obj_id=int(oid),
            parent_id=int(pid),
            pivot=piv,
            flags=int(flags),
            kgtr=kgtr,
            kgrt=kgrt,
            kgsc=kgsc,
        )
        p += nsz + (8 if is_bone else 0)


def _topo_sort_nodes(nodes: Dict[int, MdxNode]) -> List[int]:
    """对骨骼节点按父子依赖做拓扑排序（确保父节点总在子节点前求值）。"""
    order: List[int] = []
    state: Dict[int, int] = {}  # 0=unvisited, 1=visiting, 2=done

    def _visit(oid: int) -> None:
        st = state.get(oid, 0)
        if st != 0:
            return
        state[oid] = 1
        pid = nodes[oid].parent_id
        if pid in nodes:
            _visit(pid)
        state[oid] = 2
        order.append(oid)

    for oid in nodes:
        _visit(oid)
    return order


def _parse_mdx_textured(
    raw: bytes,
    replaceable_tex: Optional[Dict[int, str]] = None,
) -> Optional[MdxTexturedModel]:
    """完整解析 MDX v800（两遍式 TEXS->MTLS->GEOS、SEQS、GLBS、PIVT、BONE/HELP 骨骼与 GEOA 可见度）。"""
    if len(raw) < 16 or raw[:4] != b"MDLX":
        return None

    # 第一遍：收集所有顶级块（解决 MTLS 在 TEXS 之前导致贴图/队伍色误判的问题）
    chunks: Dict[bytes, bytes] = {}
    off = 4
    total = len(raw)
    while off + 8 <= total:
        tag = raw[off : off + 4]
        sz = struct.unpack_from("<I", raw, off + 4)[0]
        if off + 8 + sz > total:
            break
        chunks[tag] = raw[off + 8 : off + 8 + sz]
        off += 8 + sz

    # 1. TEXS（支持树木/可破坏物 ReplaceableId 31/32/33 等自动替换为 DestructableData.slk 的 texFile）
    texs: List[Tuple[int, str]] = []
    if b"TEXS" in chunks:
        c = chunks[b"TEXS"]
        for i in range(0, len(c) - 267, 268):
            rep_id = int(struct.unpack_from("<I", c, i)[0])
            fname = c[i + 4 : i + 264].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
            if replaceable_tex and rep_id in replaceable_tex:
                fname = replaceable_tex[rep_id]
                rep_id = 0
            texs.append((rep_id, fname))

    # 2. MTLS（在 TEXS 之后解析，准确识别 TeamColor 底层 + 主贴图双层材质与 FilterMode/ShadingFlags）
    mtls: List[Tuple[int, int, bool, bool, bool]] = []  # (tex_id, filter_mode, has_team, two_sided, unshaded)
    if b"MTLS" in chunks:
        c = chunks[b"MTLS"]
        p = 0
        while p + 4 <= len(c):
            msz = struct.unpack_from("<I", c, p)[0]
            if msz <= 4 or p + msz > len(c):
                break
            mc = c[p : p + msz]
            p += msz
            lpos = mc.find(b"LAYS")
            tex_id, fmode, has_team, two_sided, unshaded = 0, 0, False, False, False
            if lpos >= 0 and lpos + 8 <= len(mc):
                lcnt = struct.unpack_from("<I", mc, lpos + 4)[0]
                lp = lpos + 8
                picked = False
                for _ in range(lcnt):
                    if lp + 16 > len(mc):
                        break
                    lsz = struct.unpack_from("<I", mc, lp)[0]
                    if lsz < 16 or lp + lsz > len(mc):
                        break
                    fm, sflags, tid = struct.unpack_from("<III", mc, lp + 4)
                    rep = texs[tid][0] if tid < len(texs) else 0
                    if rep == 1:
                        has_team = True
                    if sflags & 0x10:
                        two_sided = True
                    if sflags & 0x01:
                        unshaded = True
                    if not picked:
                        tex_id, fmode, picked = int(tid), int(fm), True
                    elif (tex_id < len(texs) and texs[tex_id][0] == 1) and rep == 0:
                        # 底层为 TeamColor、顶层为带 Alpha 的主贴图：优先绑定主贴图并保留 has_team=True
                        tex_id, fmode = int(tid), int(fm)
                    lp += lsz
            mtls.append((tex_id, fmode, has_team, two_sided, unshaded))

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
    node_order = _topo_sort_nodes(nodes)

    # 6. GEOA（几何组可见度动画，保留完整 KGAO 轨道按当前 Stand 时间求值）
    geoas: Dict[int, MdxGeosetAnim] = {}
    if b"GEOA" in chunks:
        c = chunks[b"GEOA"]
        p = 0
        while p + 4 <= len(c):
            asz = struct.unpack_from("<I", c, p)[0]
            if asz < 28 or p + asz > len(c):
                break
            ac = c[p : p + asz]
            p += asz
            alpha, _flags, _b, _g, _r, gid = struct.unpack_from("<fIfffI", ac, 4)
            kgao = None
            kpos = ac.find(b"KGAO")
            if kpos >= 0:
                kgao, _ = _parse_mdx_track(ac, kpos + 4, 1)
            geoas[int(gid)] = MdxGeosetAnim(geoset_id=int(gid), default_alpha=float(alpha), kgao=kgao)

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

                tex_id, fmode, has_team, two_sided, unshaded = (
                    mtls[mat_id] if mat_id < len(mtls) else (0, 0, False, False, False)
                )
                rep_id, tname = texs[tex_id] if tex_id < len(texs) else (0, "")
                # 过滤特效光片（Additive/AddAlpha/Modulate）、HeroGlow (ReplaceableId==2) 与血肉/阴影平面
                if fmode >= 3 or rep_id == 2 or any(kw in tname.lower() for kw in _SKIP_TEX_KEYWORDS):
                    continue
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
                        has_team_layer=has_team,
                        geoset_id=gid,
                        filter_mode=fmode,
                        two_sided=two_sided,
                        unshaded=unshaded,
                        bind_verts=verts,
                        bind_norms=norms,
                        indices=idx,
                        gndx=gndx if (gndx is not None and len(gndx) == vc) else None,
                        matrix_groups=matrix_groups if matrix_groups else None,
                    )
                )
            except Exception:
                continue

    if not geos_out:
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
    )

    # 用 Stand 首帧实际可见蒙皮网格计算包围半径与高度（避开尸体/变身未隐藏顶点的干扰）
    posed = mdl.evaluate_pose(0.0, alternate=False)
    v_bounds = [vp for (_g, vp, _np, _a) in posed if len(vp) > 0]
    if v_bounds:
        v_all = np.concatenate(v_bounds, axis=0)
        rad = float(np.percentile(np.hypot(v_all[:, 0], v_all[:, 1]), 92))
        h_max = float(np.percentile(v_all[:, 2], 95))
        mdl.radius = max(24.0, min(180.0, rad))
        mdl.height = max(40.0, min(260.0, h_max))
        # 同时把默认 verts/norms 更新为 Stand 首帧姿势
        for g, vp, nrm_p, _a in posed:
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
    if len(raw) < 16 or raw[:4] != b"MDLX":
        return None

    texs: List[Tuple[int, str]] = []
    mtls: List[Tuple[int, int, bool]] = []  # (tex_id, filter_mode, has_team_layer)
    geos_raw: List[Tuple[np.ndarray, np.ndarray, Optional[np.ndarray], int]] = []

    off = 4
    total = len(raw)
    while off + 8 <= total:
        tag = raw[off : off + 4]
        sz = struct.unpack_from("<I", raw, off + 4)[0]
        chunk = raw[off + 8 : off + 8 + sz]
        off += 8 + sz

        if tag == b"TEXS":
            for i in range(0, len(chunk) - 267, 268):
                rep_id = struct.unpack_from("<I", chunk, i)[0]
                fname = chunk[i + 4 : i + 264].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
                texs.append((rep_id, fname))

        elif tag == b"MTLS":
            p = 0
            while p + 4 <= len(chunk):
                msz = struct.unpack_from("<I", chunk, p)[0]
                if msz <= 4 or p + msz > len(chunk):
                    break
                mc = chunk[p : p + msz]
                p += msz
                lpos = mc.find(b"LAYS")
                tex_id = 0
                fmode = 0
                has_team = False
                if lpos >= 0 and lpos + 8 <= len(mc):
                    lcnt = struct.unpack_from("<I", mc, lpos + 4)[0]
                    lp = lpos + 8
                    picked = False
                    for _ in range(lcnt):
                        if lp + 16 > len(mc):
                            break
                        lsz = struct.unpack_from("<I", mc, lp)[0]
                        if lsz < 16 or lp + lsz > len(mc):
                            break
                        fm, _sflags, tid = struct.unpack_from("<III", mc, lp + 4)
                        if tid < len(texs) and texs[tid][0] == 1:
                            has_team = True
                        if not picked:
                            tex_id, fmode, picked = tid, fm, True
                        elif tex_id < len(texs) and texs[tex_id][0] == 1 and tid < len(texs) and texs[tid][0] == 0:
                            # 第一层是 TeamColor 底图、第二层是带 Alpha 的主贴图：优先用主贴图
                            tex_id, fmode = tid, fm
                        lp += lsz
                mtls.append((tex_id, fmode, has_team))

        elif tag == b"GEOS":
            p = 0
            while p + 4 <= len(chunk):
                gsz = struct.unpack_from("<I", chunk, p)[0]
                if gsz <= 8 or p + gsz > len(chunk):
                    break
                gc = chunk[p : p + gsz]
                p += gsz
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
        tex_id, fmode, has_team = mtls[mat_id] if mat_id < len(mtls) else (0, 0, False)
        rep_id, tname = texs[tex_id] if tex_id < len(texs) else (0, "")
        tl = tname.lower()
        # 过滤特效光片、尸体血肉与阴影平面，避免遮挡主体模型
        if fmode >= 3 or any(kw in tl for kw in _SKIP_TEX_KEYWORDS):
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
        self._slk_terrain: Optional[Dict[str, str]] = None
        self._slk_terrain_catalog: Optional[List[Dict[str, str]]] = None
        self._slk_cliffs: Optional[Dict[str, Dict[str, str]]] = None
        self._slk_water: Optional[Dict[str, Dict[str, object]]] = None
        self._slk_units: Optional[Dict[str, Dict[str, str]]] = None
        self._we_strings: Optional[Dict[str, str]] = None
        self._unit_anim_props: Optional[Dict[str, str]] = None
        self._doodad_catalog: Optional[Dict[str, Dict[str, str]]] = None

    def configure(self, war3_dir: str | Path | None, map_lni_dir: Path | None, project_dir: Path | None) -> None:
        wdir = Path(war3_dir) if war3_dir else None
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
            self._mesh_cache.clear()
            self._tex_model_cache.clear()
            self._blp_cache.clear()
            self._slk_terrain = None
            self._slk_terrain_catalog = None
            self._slk_cliffs = None
            self._slk_water = None
            self._slk_units = None
            self._we_strings = None
            self._unit_anim_props = None
            self._doodad_catalog = None
        if map_lni_dir != self._map_lni_dir or project_dir != self._project_dir:
            self._map_lni_dir = map_lni_dir
            self._project_dir = project_dir
            self._mesh_cache.clear()
            self._tex_model_cache.clear()
            self._blp_cache.clear()
            self._slk_terrain = None
            self._slk_terrain_catalog = None
            self._slk_cliffs = None
            self._slk_water = None
            self._slk_units = None
            self._we_strings = None
            self._unit_anim_props = None
            self._doodad_catalog = None

    def read_asset_bytes(self, rel_path: str) -> Optional[bytes]:
        if not rel_path:
            return None
        norm = rel_path.strip().replace("/", "\\").lstrip("\\")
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
        norm = rel_path.strip().replace("/", "\\").lstrip("\\")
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

    def invalidate_slk_caches(self) -> None:
        """清空所有 SLK 与贴图缓存。"""
        self._slk_cliffs = None
        self._slk_terrain = None
        self._slk_terrain_catalog = None
        self._slk_water = None
        self._slk_units = None
        self._we_strings = None
        self._unit_anim_props = None
        self._doodad_catalog = None
        self._blp_cache.clear()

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
        key = rel_path.strip().lower().replace("/", "\\")
        if not key:
            return None
        if key in self._blp_cache:
            return self._blp_cache[key]
        raw = self.read_asset_bytes(rel_path)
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
                "color_r": row.get("colorR", "255").strip() or "255",
                "color_g": row.get("colorG", "255").strip() or "255",
                "color_b": row.get("colorB", "255").strip() or "255",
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
        norm = model_path.strip().replace("/", "\\")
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
        norm = model_path.strip().replace("/", "\\")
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
