# -*- coding: utf-8 -*-
"""Layer 2 五大标准解耦端口、12B 紧凑二进制指令帧与三套引擎适配器（core.m25_engine_ports）。

职责边界：
- Layer 3 战斗内核与技能/动画逻辑只依赖本模块定义的 5 个标准 Protocol 端口与
  12 字节紧凑二进制输入包，零直接依赖底层引擎句柄或平台 API；
- 提供 3 套可互换适配器：
  1. `HeadlessSimAdapter`：纯 64 位 Python 确定性实现（Q16 整数 CCD 扫掠 / OBB / 扇形 /
     虚拟单位壳 / 迷雾与真视矩阵 / 下一 10ms Tick 确定性同步队列 / 状态哈希），
     无需启动游戏客户端即可 1000x 跑战斗确定性回归；
  2. `War3MmrAdapter`：对接 `standalone_127a` 常驻 `mmr_engine.dll`（`spatial_engine` /
     `SetUnitX/Y` / `MMR_UnitDisableMove` / `anim_hook` + `mmr_re_animator` /
     `Mmr0x6BSyncAdapter` / `w3ui`），所有底层调用带优雅降级保护；
  3. `War3KkAdapter`：对接 `kk_platform` 零 PE 合规包（`KkDzSyncAdapter` 走
     `DzSyncDataImmediately <= 976B` + 纯 JASS/DzAPI 适配，绝不加载外部 DLL）。
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import math
import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import (
    Any,
    Callable,
    Dict,
    List,
    NamedTuple,
    Optional,
    Protocol,
    Sequence,
    Set,
    Tuple,
    Union,
    runtime_checkable,
)

import core.m01_platform as _m01_platform
import core.m07_sync as _m07_sync
from core.m01_platform import cj, in_war3, japi_call, log_warn
from core.m07_sync import (
    SYNC_PRIO_HIGH,
    SyncChannel,
    sync as default_sync_channel,
)

KK_DZ_MAX_PAYLOAD_BYTES: int = int(getattr(_m07_sync, "KK_DZ_MAX_PAYLOAD_BYTES", 976))


def _default_has_mmr(func_name: str = "MMR_UnitDisableMove") -> bool:
    fn = getattr(_m01_platform, "has_mmr", None) or getattr(_m01_platform, "has_mh", None)
    if callable(fn):
        return bool(fn(func_name))
    jmmr = getattr(_m01_platform, "jmmr", None)
    if jmmr is not None and callable(getattr(jmmr, func_name, None)):
        return True
    japi_mod = getattr(_m01_platform, "japi", None)
    return japi_mod is not None and callable(getattr(japi_mod, func_name, None))


def _default_has_mh(func_name: str = "MMR_UnitDisableMove") -> bool:
    fn = getattr(_m01_platform, "has_mh", None) or getattr(_m01_platform, "has_mmr", None)
    if callable(fn):
        return bool(fn(func_name))
    return _default_has_mmr(func_name)


def _default_has_kk(func_name: str = "DzSyncData") -> bool:
    fn = getattr(_m01_platform, "has_kk", None)
    if callable(fn):
        return bool(fn(func_name))
    japi_mod = getattr(_m01_platform, "japi", None)
    return japi_mod is not None and callable(getattr(japi_mod, func_name, None))


def _default_mmr_call(func_name: str, *args: Any, default: Any = None) -> Any:
    fn = getattr(_m01_platform, "mmr_call", None) or getattr(_m01_platform, "mh_call", None)
    if callable(fn):
        return fn(func_name, *args, default=default)
    return japi_call(func_name, *args, default=default)


def _default_mh_call(func_name: str, *args: Any, default: Any = None) -> Any:
    fn = getattr(_m01_platform, "mh_call", None) or getattr(_m01_platform, "mmr_call", None)
    if callable(fn):
        return fn(func_name, *args, default=default)
    return japi_call(func_name, *args, default=default)


def _default_kk_call(func_name: str, *args: Any, default: Any = None) -> Any:
    fn = getattr(_m01_platform, "kk_call", None)
    if callable(fn):
        return fn(func_name, *args, default=default)
    return japi_call(func_name, *args, default=default)


has_mmr = _default_has_mmr
has_mh = _default_has_mh
has_kk = _default_has_kk
mmr_call = _default_mmr_call
mh_call = _default_mh_call
kk_call = _default_kk_call


def _has_mmr_api(func_name: str) -> bool:
    if has_mmr is not _default_has_mmr:
        return bool(has_mmr(func_name))
    return bool(has_mh(func_name))


def _call_mmr_api(func_name: str, *args: Any) -> Any:
    caller = mmr_call if mmr_call is not _default_mmr_call else mh_call
    return caller(func_name, *args)


def resolve_player_slot(sender: Any, *, default: int = -1, cj_override: Any = None) -> int:
    """将任意同步 sender（0..15 槽位 / Player 对象 / War3 原生 JASS player 句柄如 0x100001）规范化为 0..15 槽位。

    解析失败时返回 `default`（默认 `-1`），绝不将 `1048577` 等原生句柄原样透传为玩家槽位号。
    """
    if sender is None or isinstance(sender, bool):
        return int(default)
    for attr in ("index", "id"):
        val = getattr(sender, attr, None)
        if val is not None and not callable(val) and isinstance(val, int) and not isinstance(val, bool):
            if 0 <= val < 16:
                return int(val)
    if isinstance(sender, int):
        if 0 <= sender < 16:
            return int(sender)
    for cj_obj in (cj_override, cj, getattr(_m07_sync, "cj", None), getattr(_m01_platform, "cj", None)):
        if cj_obj is None:
            continue
        get_pid = getattr(cj_obj, "GetPlayerId", None)
        if callable(get_pid):
            try:
                pid = get_pid(sender)
                if isinstance(pid, int) and not isinstance(pid, bool) and 0 <= pid < 16:
                    return int(pid)
            except Exception:
                pass
    return int(default)

# =============================================================================
# 1. 12 字节紧凑二进制输入帧、Base64 线缆编码与 20ms 移动合并去抖
# =============================================================================

Q16_SHIFT = 16
Q16_ONE = 65536
_I16_MIN = -32768
_I16_MAX = 32767
_I32_MIN = -2147483648
_I32_MAX = 2147483647
_U16_MAX = 65535
_PACKET_12B_STRUCT = struct.Struct("<BBBBhhHH")


class InputOp(IntEnum):
    """标准 MOBA/ARPG 战斗输入操作码（单字节 0..255）。"""

    MOVE = 0
    ATTACK_POINT = 1
    ATTACK_UNIT = 2
    SMART = 3
    STOP = 4
    HOLD = 5
    CAST_POINT = 6
    CAST_UNIT = 7
    CAST_SELF = 8
    CANCEL = 9


FLAG_SHIFT_QUEUE = 1
FLAG_FORCE_CANCEL = 2
FLAG_SMART_CAST = 4
FLAG_BUFFERABLE = 8


def _finite_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
    except (TypeError, ValueError, OverflowError):
        return default
    return f if math.isfinite(f) else default


def _clamp_i16(val: Any) -> int:
    try:
        f = float(val)
    except (TypeError, ValueError, OverflowError):
        return 0
    if math.isnan(f):
        return 0
    if f <= float(_I16_MIN):
        return _I16_MIN
    if f >= float(_I16_MAX):
        return _I16_MAX
    iv = int(round(f))
    if iv < _I16_MIN:
        return _I16_MIN
    if iv > _I16_MAX:
        return _I16_MAX
    return iv


def _to_q16(val: Any) -> int:
    f = _finite_float(val, 0.0)
    iv = int(round(f * Q16_ONE))
    if iv < _I32_MIN:
        return _I32_MIN
    if iv > _I32_MAX:
        return _I32_MAX
    return iv


def _from_q16(q: int) -> float:
    return float(int(q)) / float(Q16_ONE)


def _trunc_div(num: int, den: int) -> int:
    """对称向零截断整数除法，与 C 整数除法语义一致。"""
    if den == 0:
        return 0
    if (num < 0) ^ (den < 0):
        return -((abs(num)) // abs(den))
    return abs(num) // abs(den)


@dataclass(slots=True)
class CombatInputPacket:
    """固定 12 字节紧凑同步输入帧。"""

    op: int
    flags: int = 0
    slot_or_cmd: int = 0
    seq: int = 0
    target_x: float = 0.0
    target_y: float = 0.0
    target_idx: int = 0
    unit_mask: int = 1


def encode_combat_packet_12b(pkt: CombatInputPacket) -> bytes:
    """编码为固定 12 字节小端紧凑帧 `<BBBBhhHH`。"""
    op = int(pkt.op) & 0xFF
    flags = int(pkt.flags) & 0xFF
    slot_or_cmd = int(pkt.slot_or_cmd) & 0xFF
    seq = int(pkt.seq) & 0xFF
    qx = _clamp_i16(pkt.target_x)
    qy = _clamp_i16(pkt.target_y)
    t_idx = max(0, min(_U16_MAX, int(pkt.target_idx)))
    u_mask = max(0, min(_U16_MAX, int(pkt.unit_mask)))
    return _PACKET_12B_STRUCT.pack(op, flags, slot_or_cmd, seq, qx, qy, t_idx, u_mask)


def decode_combat_packet_12b(raw: Union[bytes, bytearray, memoryview]) -> CombatInputPacket:
    """解码固定 12 字节紧凑帧 `<BBBBhhHH`。"""
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        raise ValueError("combat packet raw payload must be bytes-like")
    data = bytes(raw)
    if len(data) != 12:
        raise ValueError(f"combat packet must be exactly 12 bytes, got {len(data)}")
    op_raw, flags, slot_or_cmd, seq, qx, qy, t_idx, u_mask = _PACKET_12B_STRUCT.unpack(data)
    try:
        op_val: int = InputOp(op_raw)
    except ValueError:
        op_val = op_raw
    return CombatInputPacket(
        op=op_val,
        flags=flags,
        slot_or_cmd=slot_or_cmd,
        seq=seq,
        target_x=float(qx),
        target_y=float(qy),
        target_idx=t_idx,
        unit_mask=u_mask,
    )


def encode_combat_packet_b64(pkt: CombatInputPacket) -> str:
    """编码为固定 16 个 ASCII 字符的 Base64 帧（零 \\0，通吃 0x6B 与 DzSyncDataImmediately）。"""
    return base64.b64encode(encode_combat_packet_12b(pkt)).decode("ascii")


def decode_combat_packet_b64(s: str) -> CombatInputPacket:
    """解码 16 字符 ASCII Base64 战斗输入帧。"""
    if not isinstance(s, str) or len(s) != 16:
        raise ValueError(f"combat packet b64 must be a 16-char ASCII string, got {s!r}")
    try:
        raw = base64.b64decode(s.encode("ascii"), validate=True)
    except Exception as exc:
        raise ValueError(f"invalid combat packet b64 string: {s!r}") from exc
    if len(raw) != 12:
        raise ValueError(f"decoded combat packet b64 length mismatch: {len(raw)}")
    return decode_combat_packet_12b(raw)


def decode_sync_packet(payload: Any) -> CombatInputPacket:
    """辅助解包函数：统一兼容 CombatInputPacket / 12B bytes / 16 字符 Base64 字符串。"""
    if isinstance(payload, CombatInputPacket):
        return payload
    if isinstance(payload, (bytes, bytearray, memoryview)):
        return decode_combat_packet_12b(payload)
    if isinstance(payload, int) and not isinstance(payload, bool):
        text = str(payload)
        if len(text) == 16:
            return decode_combat_packet_b64(text)
    if isinstance(payload, str):
        return decode_combat_packet_b64(payload)
    raise ValueError(f"unsupported combat sync packet payload: {type(payload).__name__}")


class MoveCoalescer:
    """连续空地 MOVE 指令 20ms 合并去抖器；非移动指令立即冲刷不延迟。"""

    def __init__(self, window_ms: int = 20) -> None:
        self.window_ms: int = max(0, int(window_ms))
        self._last_move_emit_ms: Optional[int] = None
        self._pending: Optional[CombatInputPacket] = None
        self.emitted_count: int = 0
        self.coalesced_count: int = 0

    @property
    def has_pending(self) -> bool:
        return self._pending is not None

    @property
    def pending_packet(self) -> Optional[CombatInputPacket]:
        return self._pending

    @staticmethod
    def _is_coalescable_move(pkt: CombatInputPacket) -> bool:
        return (
            int(pkt.op) == int(InputOp.MOVE)
            and int(pkt.target_idx) == 0
            and (int(pkt.flags) & (FLAG_SHIFT_QUEUE | FLAG_FORCE_CANCEL)) == 0
        )

    def submit(self, pkt: CombatInputPacket, now_ms: int) -> List[CombatInputPacket]:
        """提交输入帧并返回本时刻应立即下发的指令列表。"""
        now = int(now_ms)
        if self._last_move_emit_ms is not None and now < self._last_move_emit_ms:
            self._last_move_emit_ms = None

        if not self._is_coalescable_move(pkt):
            out: List[CombatInputPacket] = []
            if self._pending is not None:
                out.append(self._pending)
                self._pending = None
            out.append(pkt)
            self.emitted_count += len(out)
            return out

        if (
            self.window_ms <= 0
            or self._last_move_emit_ms is None
            or (now - self._last_move_emit_ms) >= self.window_ms
        ):
            self._pending = None
            self._last_move_emit_ms = now
            self.emitted_count += 1
            return [pkt]

        if self._pending is not None:
            self.coalesced_count += 1
        self._pending = pkt
        return []

    def poll(self, now_ms: int) -> List[CombatInputPacket]:
        """在时钟推进至合并窗口到期时冲刷暂存的最新 MOVE 指令。"""
        if self._pending is None:
            return []
        now = int(now_ms)
        if (
            self._last_move_emit_ms is None
            or now < self._last_move_emit_ms
            or (now - self._last_move_emit_ms) >= self.window_ms
        ):
            pkt = self._pending
            self._pending = None
            self._last_move_emit_ms = now
            self.emitted_count += 1
            return [pkt]
        return []

    def flush(self) -> List[CombatInputPacket]:
        """无条件立即冲刷暂存指令。"""
        if self._pending is None:
            return []
        pkt = self._pending
        self._pending = None
        self.emitted_count += 1
        return [pkt]

    def reset(self) -> None:
        self._last_move_emit_ms = None
        self._pending = None
        self.emitted_count = 0
        self.coalesced_count = 0


# =============================================================================
# 2. 五大抽象端口 Protocol 与标准数据结构
# =============================================================================

@dataclass(slots=True)
class SpatialCCDHit:
    """Q16 连续扫掠弹道命中记录（按 t_hit_q16, entity_id, proj_id 升序排列）。"""

    proj_id: int
    entity_id: int
    t_hit_q16: int
    hit_x: float
    hit_y: float


class SweepMoveResult(NamedTuple):
    """确定性扫掠位移结果（可直接解包为 `(x, y, collided)`）。"""

    x: float
    y: float
    collided: bool


@dataclass(slots=True)
class RenderInterpPose:
    """只读双缓冲渲染插值位姿。"""

    entity_id: int
    x: float
    y: float
    z: float
    yaw_deg: float


@runtime_checkable
class ISpatialPort(Protocol):
    def step_projectiles_ccd(self, dt_ms: int) -> List[SpatialCCDHit]: ...

    def query_circle(
        self,
        x: float,
        y: float,
        radius: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]: ...

    def query_obb(
        self,
        cx: float,
        cy: float,
        half_len: float,
        half_wid: float,
        yaw_rad: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]: ...

    def query_cone(
        self,
        cx: float,
        cy: float,
        radius: float,
        yaw_rad: float,
        half_angle_rad: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]: ...

    def sweep_move(
        self,
        entity_id: int,
        x: float,
        y: float,
        dx: float,
        dy: float,
        radius: float,
    ) -> SweepMoveResult: ...

    def get_terrain_z(self, x: float, y: float) -> float: ...

    def export_render_interp(self, alpha: float) -> List[RenderInterpPose]: ...


@runtime_checkable
class IUnitShellPort(Protocol):
    def create_unit(
        self,
        unit_type: str,
        owner_slot: int,
        x: float,
        y: float,
        yaw_deg: float = 0.0,
    ) -> int: ...

    def recycle_unit(self, entity_id: int) -> None: ...

    def set_xy(self, entity_id: int, x: float, y: float) -> None: ...

    def get_xy_yaw(self, entity_id: int) -> Tuple[float, float, float]: ...

    def issue_move(self, entity_id: int, x: float, y: float) -> None: ...

    def issue_stop(self, entity_id: int) -> None: ...

    def set_move_speed(self, entity_id: int, speed: float) -> None: ...

    def set_disable_move(self, entity_id: int, disabled: bool) -> None: ...

    def set_fly_height(self, entity_id: int, height: float, rate: float = 0.0) -> None: ...

    def is_visible_to(self, target_id: int, viewer_team: int) -> bool: ...

    def sync_life_throttled(
        self,
        entity_id: int,
        hp: float,
        max_hp: float,
        now_ms: int,
    ) -> bool: ...


@runtime_checkable
class IAnimVisualPort(Protocol):
    def play_anim(
        self,
        entity_id: int,
        clip_name: str,
        anim_idx: int = -1,
        speed: float = 1.0,
        blend_sec: float = 0.04,
        lock_mode: str = "managed",
    ) -> None: ...

    def set_speed(self, entity_id: int, speed: float) -> None: ...

    def set_hitstop(self, entity_id: int, frozen: bool) -> None: ...

    def return_to_base(
        self,
        entity_id: int,
        force: bool = False,
        blend_sec: float = 0.15,
    ) -> None: ...

    def submit_visual_interp(
        self,
        entity_id: int,
        x0: float,
        y0: float,
        z0: float,
        x1: float,
        y1: float,
        z1: float,
        dur_ms: int,
    ) -> None: ...

    def clear_unit_visual_state(self, entity_id: int) -> None: ...


@runtime_checkable
class ISyncTransportPort(Protocol):
    def register(self, key: str, callback: Callable[[Any, Any], None]) -> None: ...

    def send_bytes(self, key: str, payload: bytes, priority: int = 0) -> bool: ...

    def send_packet(self, key: str, pkt: CombatInputPacket, priority: int = 0) -> bool: ...

    def flush(self) -> int: ...

    @property
    def transport_name(self) -> str: ...


@runtime_checkable
class IFeedbackUIPort(Protocol):
    def play_click_ripple(self, x: float, y: float, kind: str = "move") -> None: ...

    def play_local_sfx(self, sfx_id: str, x: float, y: float) -> None: ...

    def set_cursor_mode(self, mode: str) -> None: ...

    def submit_overhead_bar(
        self,
        entity_id: int,
        hp: float,
        max_hp: float,
        shield: float = 0.0,
        mana: float = 0.0,
        max_mana: float = 0.0,
    ) -> None: ...

    def show_floating_text(
        self,
        x: float,
        y: float,
        text: str,
        style: str = "physical",
    ) -> None: ...

    def update_buff_icon(
        self,
        entity_id: int,
        buff_id: str,
        remaining_ms: int,
        stacks: int = 1,
    ) -> None: ...


@dataclass(slots=True)
class EnginePortBundle:
    """五大解耦端口聚合容器。"""

    spatial: ISpatialPort
    shell: IUnitShellPort
    anim: IAnimVisualPort
    sync: ISyncTransportPort
    feedback: IFeedbackUIPort


# =============================================================================
# 3. 纯整数 Q16 几何求解核（HeadlessSimAdapter 与 War3 回退共用，全端 bit-exact）
# =============================================================================

def _solve_segment_circle_hit_q16(
    x0_q: int,
    y0_q: int,
    dx_q: int,
    dy_q: int,
    cx_q: int,
    cy_q: int,
    radius_q: int,
) -> Optional[int]:
    """纯整数求解线段 P(t)=P0+t*D (t in [0,1]) 与圆 (C, radius) 首个交点 t_hit_q16 in [0, 65536]。"""
    if radius_q < 0:
        return None
    fx = x0_q - cx_q
    fy = y0_q - cy_q
    r_sq = radius_q * radius_q
    c = fx * fx + fy * fy - r_sq
    if c <= 0:
        return 0

    a = dx_q * dx_q + dy_q * dy_q
    if a == 0:
        return None

    hb = fx * dx_q + fy * dy_q
    if hb >= 0:
        return None

    disc = hb * hb - a * c
    if disc < 0:
        return None

    # 100% 精确整数开方：sqrt(disc) * 65536 = isqrt(disc << 32)
    sqrt_disc_q16 = math.isqrt(disc << (Q16_SHIFT * 2))
    numer = ((-hb) << Q16_SHIFT) - sqrt_disc_q16
    if numer <= 0:
        t_q16 = 0
    else:
        t_q16 = numer // a
    if 0 <= t_q16 <= Q16_ONE:
        return t_q16
    return None


def _point_to_segment_dist_sq_q16(
    px: int,
    py: int,
    ax: int,
    ay: int,
    bx: int,
    by: int,
) -> int:
    """纯整数计算点 P 到线段 AB 的最短距离平方（Q16 单位平方）。"""
    abx = bx - ax
    aby = by - ay
    ab_len_sq = abx * abx + aby * aby
    if ab_len_sq == 0:
        dx = px - ax
        dy = py - ay
        return dx * dx + dy * dy
    apx = px - ax
    apy = py - ay
    dot = apx * abx + apy * aby
    if dot <= 0:
        return apx * apx + apy * apy
    if dot >= ab_len_sq:
        bpx = px - bx
        bpy = py - by
        return bpx * bpx + bpy * bpy
    # 投影点 Q = A + (dot / ab_len_sq) * AB；利用精确整数叉积平方 / ab_len_sq
    cross = apx * aby - apy * abx
    return (cross * cross) // ab_len_sq


def _shortest_arc_deg(prev_deg: float, cur_deg: float, alpha: float) -> float:
    delta = ((cur_deg - prev_deg + 180.0) % 360.0) - 180.0
    return (prev_deg + delta * alpha) % 360.0


@dataclass(slots=True)
class _SimEntity:
    entity_id: int
    unit_type: str
    owner_slot: int
    team_mask: int
    x_q16: int
    y_q16: int
    z_q16: int
    prev_x_q16: int
    prev_y_q16: int
    prev_z_q16: int
    yaw_q16: int
    prev_yaw_q16: int
    radius_q16: int
    move_speed_q16: int = 300 * Q16_ONE
    move_disabled: bool = False
    fly_height_q16: int = 0
    teleport: bool = True
    active: bool = True
    invisible: bool = False
    last_life_sync_ms: int = -1_000_000
    last_life_ratio_q16: int = -1
    last_hp_q16: int = 0
    last_max_hp_q16: int = 0
    move_target_q16: Optional[Tuple[int, int]] = None


@dataclass(slots=True)
class _SimProjectile:
    proj_id: int
    owner_id: int
    target_id: int
    x_q16: int
    y_q16: int
    vx_q16: int
    vy_q16: int
    radius_q16: int
    team_mask: int
    speed_q16: int
    max_range_q16: int
    traveled_q16: int
    age_ms: int
    lifetime_ms: int
    pierce_left: int
    active: bool
    hit_entities: Set[int]


@dataclass(slots=True)
class _SimAnimState:
    clip_name: str = "stand"
    anim_idx: int = -1
    speed_q16: int = Q16_ONE
    saved_speed_q16: int = Q16_ONE
    blend_ms: int = 150
    lock_mode: str = "none"
    hitstop_frozen: bool = False
    interp_seg: Optional[Tuple[int, int, int, int, int, int, int]] = None


@dataclass(slots=True)
class _SimObstacle:
    obstacle_id: int
    x_q16: int
    y_q16: int
    radius_q16: int


# =============================================================================
# 4. 适配器 1：HeadlessSimAdapter（纯 64 位 Python 确定性全端口实现）
# =============================================================================

class HeadlessSimAdapter:
    """纯 64 位 Python 确定性五端口模拟器，支持 1000x 无头双机对拍与状态哈希验证。"""

    def __init__(
        self,
        *,
        bounds: Tuple[float, float, float, float] = (-32768.0, 32767.0, -32768.0, 32767.0),
        default_unit_radius: float = 32.0,
        terrain_height_fn: Optional[Callable[[float, float], float]] = None,
        life_sync_ratio_threshold: float = 0.02,
        life_sync_interval_ms: int = 200,
    ) -> None:
        self._min_x_q16 = _to_q16(bounds[0])
        self._max_x_q16 = _to_q16(bounds[1])
        self._min_y_q16 = _to_q16(bounds[2])
        self._max_y_q16 = _to_q16(bounds[3])
        self._default_unit_radius_q16 = max(0, _to_q16(default_unit_radius))
        self._terrain_height_fn = terrain_height_fn
        self._life_sync_ratio_q16 = max(1, _to_q16(life_sync_ratio_threshold))
        self._life_sync_interval_ms = max(0, int(life_sync_interval_ms))

        self.tick: int = 0
        self.clock_ms: int = 0
        self._next_entity_id: int = 1
        self._next_proj_id: int = 1
        self._next_sync_seq: int = 1

        self._entities: Dict[int, _SimEntity] = {}
        self._projectiles: Dict[int, _SimProjectile] = {}
        self._obstacles: Dict[int, _SimObstacle] = {}
        self._anim_states: Dict[int, _SimAnimState] = {}

        # 迷雾 / 隐身 / 真视确定性矩阵
        self._visibility_overrides: Dict[Tuple[int, int], bool] = {}
        self._true_sight_zones: Dict[int, List[Tuple[int, int, int]]] = {}

        # 下一 10ms Tick 确定性同步队列
        self._sync_handlers: Dict[str, List[Callable[[Any, Any], None]]] = {}
        self._sync_queue: List[Tuple[int, int, int, str, Any]] = []

        # UI 与视听反馈记录
        self.cursor_mode: str = "default"
        self.overhead_bars: Dict[int, Tuple[float, float, float, float, float]] = {}
        self.buff_icons: Dict[Tuple[int, str], Tuple[int, int]] = {}
        self.events: List[Tuple[int, str, Tuple[Any, ...]]] = []

    # ---- 端口聚合便捷属性 ----
    @property
    def spatial(self) -> "HeadlessSimAdapter":
        return self

    @property
    def shell(self) -> "HeadlessSimAdapter":
        return self

    @property
    def anim(self) -> "HeadlessSimAdapter":
        return self

    @property
    def sync(self) -> "HeadlessSimAdapter":
        return self

    @property
    def feedback(self) -> "HeadlessSimAdapter":
        return self

    def as_bundle(self) -> EnginePortBundle:
        return EnginePortBundle(
            spatial=self,
            shell=self,
            anim=self,
            sync=self,
            feedback=self,
        )

    def _record(self, kind: str, *args: Any) -> None:
        self.events.append((self.clock_ms, kind, args))

    # ---- 仿真周期与辅助注入 API ----

    def begin_tick(self) -> None:
        """在每个逻辑帧开始前快照上一帧位姿并清除 TELEPORT 标记，供插值导出使用。"""
        for eid in sorted(self._entities):
            ent = self._entities[eid]
            if not ent.active:
                continue
            ent.prev_x_q16 = ent.x_q16
            ent.prev_y_q16 = ent.y_q16
            ent.prev_z_q16 = ent.z_q16
            ent.prev_yaw_q16 = ent.yaw_q16
            ent.teleport = False

    def advance_tick(self, dt_ms: int = 10) -> int:
        """推进一个确定性 10ms Tick：更新时钟并按序冲刷同步队列。"""
        step = max(1, int(dt_ms))
        self.begin_tick()
        self.tick += 1
        self.clock_ms += step
        return self.flush()

    def upsert_entity(
        self,
        entity_id: int,
        x: float,
        y: float,
        *,
        z: float = 0.0,
        radius: float = 32.0,
        team_mask: int = 1,
        yaw_deg: float = 0.0,
        unit_type: str = "sim",
        owner_slot: int = 0,
        teleport: bool = False,
    ) -> int:
        eid = int(entity_id)
        if eid >= self._next_entity_id:
            self._next_entity_id = eid + 1
        xq = _to_q16(x)
        yq = _to_q16(y)
        zq = _to_q16(z)
        rq = max(0, _to_q16(radius))
        ywq = _to_q16(yaw_deg % 360.0)
        ent = self._entities.get(eid)
        if ent is None or not ent.active:
            ent = _SimEntity(
                entity_id=eid,
                unit_type=str(unit_type),
                owner_slot=int(owner_slot),
                team_mask=int(team_mask),
                x_q16=xq,
                y_q16=yq,
                z_q16=zq,
                prev_x_q16=xq,
                prev_y_q16=yq,
                prev_z_q16=zq,
                yaw_q16=ywq,
                prev_yaw_q16=ywq,
                radius_q16=rq,
                teleport=True,
                active=True,
            )
            self._entities[eid] = ent
        else:
            ent.x_q16 = xq
            ent.y_q16 = yq
            ent.z_q16 = zq
            ent.radius_q16 = rq
            ent.team_mask = int(team_mask)
            ent.yaw_q16 = ywq
            if teleport:
                ent.prev_x_q16 = xq
                ent.prev_y_q16 = yq
                ent.prev_z_q16 = zq
                ent.prev_yaw_q16 = ywq
                ent.teleport = True
        return eid

    def remove_entity(self, entity_id: int) -> None:
        ent = self._entities.get(int(entity_id))
        if ent is not None:
            ent.active = False

    def spawn_projectile(
        self,
        *,
        proj_id: Optional[int] = None,
        owner_id: int = 0,
        x: float = 0.0,
        y: float = 0.0,
        vx: float = 0.0,
        vy: float = 0.0,
        radius: float = 16.0,
        team_mask: int = 0xFFFFFFFF,
        max_range: float = 0.0,
        lifetime_ms: int = 5000,
        pierce: int = 0,
        target_id: int = 0,
        speed: float = 0.0,
    ) -> int:
        if proj_id is None:
            pid = self._next_proj_id
            self._next_proj_id += 1
        else:
            pid = int(proj_id)
            if pid >= self._next_proj_id:
                self._next_proj_id = pid + 1
        p = _SimProjectile(
            proj_id=pid,
            owner_id=int(owner_id),
            target_id=int(target_id),
            x_q16=_to_q16(x),
            y_q16=_to_q16(y),
            vx_q16=_to_q16(vx),
            vy_q16=_to_q16(vy),
            radius_q16=max(0, _to_q16(radius)),
            team_mask=int(team_mask),
            speed_q16=max(0, _to_q16(speed)),
            max_range_q16=max(0, _to_q16(max_range)),
            traveled_q16=0,
            age_ms=0,
            lifetime_ms=max(1, int(lifetime_ms)),
            pierce_left=max(0, int(pierce)),
            active=True,
            hit_entities=set(),
        )
        self._projectiles[pid] = p
        return pid

    def remove_projectile(self, proj_id: int) -> None:
        p = self._projectiles.get(int(proj_id))
        if p is not None:
            p.active = False

    def add_obstacle(self, obstacle_id: int, x: float, y: float, radius: float) -> None:
        oid = int(obstacle_id)
        self._obstacles[oid] = _SimObstacle(
            obstacle_id=oid,
            x_q16=_to_q16(x),
            y_q16=_to_q16(y),
            radius_q16=max(0, _to_q16(radius)),
        )

    def clear_obstacles(self) -> None:
        self._obstacles.clear()

    def set_visibility(self, viewer_team: int, target_id: int, visible: bool) -> None:
        self._visibility_overrides[(int(viewer_team), int(target_id))] = bool(visible)

    def set_unit_invisible(self, entity_id: int, invisible: bool) -> None:
        ent = self._entities.get(int(entity_id))
        if ent is not None:
            ent.invisible = bool(invisible)

    def set_true_sight(self, viewer_team: int, x: float, y: float, radius: float) -> None:
        zones = self._true_sight_zones.setdefault(int(viewer_team), [])
        zones.append((_to_q16(x), _to_q16(y), max(0, _to_q16(radius))))

    def clear_true_sight(self, viewer_team: Optional[int] = None) -> None:
        if viewer_team is None:
            self._true_sight_zones.clear()
        else:
            self._true_sight_zones.pop(int(viewer_team), None)

    # ---- ISpatialPort ----

    def step_projectiles_ccd(self, dt_ms: int) -> List[SpatialCCDHit]:
        step = int(dt_ms)
        if step <= 0:
            return []

        all_hits: List[SpatialCCDHit] = []
        active_eids = sorted(eid for eid, e in self._entities.items() if e.active)

        for pid in sorted(self._projectiles):
            proj = self._projectiles[pid]
            if not proj.active:
                continue

            x0_q = proj.x_q16
            y0_q = proj.y_q16

            # 追踪弹道按纯整数方向推进；直线弹道按速度推进
            if proj.target_id > 0:
                tgt = self._entities.get(proj.target_id)
                if tgt is None or not tgt.active:
                    proj.active = False
                    continue
                to_x = tgt.x_q16 - x0_q
                to_y = tgt.y_q16 - y0_q
                dist_q = math.isqrt(to_x * to_x + to_y * to_y)
                step_dist_q = _trunc_div(proj.speed_q16 * step, 1000)
                if dist_q <= step_dist_q or dist_q == 0:
                    dx_q, dy_q = to_x, to_y
                else:
                    dx_q = _trunc_div(to_x * step_dist_q, dist_q)
                    dy_q = _trunc_div(to_y * step_dist_q, dist_q)
            else:
                dx_q = _trunc_div(proj.vx_q16 * step, 1000)
                dy_q = _trunc_div(proj.vy_q16 * step, 1000)

            proj_hits: List[Tuple[int, int, int, int]] = []
            for eid in active_eids:
                if eid == proj.owner_id or eid in proj.hit_entities:
                    continue
                ent = self._entities[eid]
                if proj.target_id > 0 and eid != proj.target_id:
                    continue
                if proj.team_mask != 0 and (ent.team_mask & proj.team_mask) == 0:
                    continue
                t_q16 = _solve_segment_circle_hit_q16(
                    x0_q,
                    y0_q,
                    dx_q,
                    dy_q,
                    ent.x_q16,
                    ent.y_q16,
                    proj.radius_q16 + ent.radius_q16,
                )
                if t_q16 is not None:
                    hx_q = x0_q + _trunc_div(dx_q * t_q16, Q16_ONE)
                    hy_q = y0_q + _trunc_div(dy_q * t_q16, Q16_ONE)
                    proj_hits.append((t_q16, eid, hx_q, hy_q))

            proj_hits.sort(key=lambda item: (item[0], item[1]))
            for t_q16, eid, hx_q, hy_q in proj_hits:
                proj.hit_entities.add(eid)
                all_hits.append(
                    SpatialCCDHit(
                        proj_id=pid,
                        entity_id=eid,
                        t_hit_q16=t_q16,
                        hit_x=_from_q16(hx_q),
                        hit_y=_from_q16(hy_q),
                    )
                )
                if proj.pierce_left == 0:
                    proj.x_q16 = hx_q
                    proj.y_q16 = hy_q
                    proj.active = False
                    break
                proj.pierce_left -= 1

            if proj.active:
                proj.x_q16 = x0_q + dx_q
                proj.y_q16 = y0_q + dy_q
                proj.age_ms += step
                proj.traveled_q16 += math.isqrt(dx_q * dx_q + dy_q * dy_q)
                if proj.age_ms >= proj.lifetime_ms:
                    proj.active = False
                elif proj.max_range_q16 > 0 and proj.traveled_q16 >= proj.max_range_q16:
                    proj.active = False

        all_hits.sort(key=lambda h: (h.t_hit_q16, h.entity_id, h.proj_id))
        return all_hits

    def query_circle(
        self,
        x: float,
        y: float,
        radius: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]:
        if not (math.isfinite(_finite_float(x, math.nan)) and math.isfinite(_finite_float(y, math.nan))):
            return []
        rad = _finite_float(radius, -1.0)
        if rad < 0.0:
            return []
        qx = _to_q16(x)
        qy = _to_q16(y)
        qr = _to_q16(rad)
        tmask = int(team_mask)
        matches: List[Tuple[int, int]] = []
        for eid, ent in self._entities.items():
            if not ent.active:
                continue
            if tmask != 0 and (ent.team_mask & tmask) == 0:
                continue
            dx = ent.x_q16 - qx
            dy = ent.y_q16 - qy
            lim = qr + ent.radius_q16
            dist_sq = dx * dx + dy * dy
            if dist_sq <= lim * lim:
                matches.append((dist_sq, eid))
        matches.sort(key=lambda item: (item[0], item[1]))
        return [eid for _, eid in matches]

    def query_obb(
        self,
        cx: float,
        cy: float,
        half_len: float,
        half_wid: float,
        yaw_rad: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]:
        hl = _finite_float(half_len, -1.0)
        hw = _finite_float(half_wid, -1.0)
        if hl < 0.0 or hw < 0.0:
            return []
        yaw = _finite_float(yaw_rad, 0.0)
        cx_q = _to_q16(cx)
        cy_q = _to_q16(cy)
        hl_q = _to_q16(hl)
        hw_q = _to_q16(hw)
        cos_q = _to_q16(math.cos(yaw))
        sin_q = _to_q16(math.sin(yaw))
        tmask = int(team_mask)
        matches: List[Tuple[int, int]] = []
        for eid, ent in self._entities.items():
            if not ent.active:
                continue
            if tmask != 0 and (ent.team_mask & tmask) == 0:
                continue
            dx = ent.x_q16 - cx_q
            dy = ent.y_q16 - cy_q
            # 旋转到 OBB 局部坐标系（前向 X = cos, sin；侧向 Y = -sin, cos）
            local_x = _trunc_div(dx * cos_q + dy * sin_q, Q16_ONE)
            local_y = _trunc_div(-dx * sin_q + dy * cos_q, Q16_ONE)
            clamped_x = max(-hl_q, min(hl_q, local_x))
            clamped_y = max(-hw_q, min(hw_q, local_y))
            ex = local_x - clamped_x
            ey = local_y - clamped_y
            if ex * ex + ey * ey <= ent.radius_q16 * ent.radius_q16:
                matches.append((dx * dx + dy * dy, eid))
        matches.sort(key=lambda item: (item[0], item[1]))
        return [eid for _, eid in matches]

    def query_cone(
        self,
        cx: float,
        cy: float,
        radius: float,
        yaw_rad: float,
        half_angle_rad: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]:
        rad = _finite_float(radius, -1.0)
        ha = _finite_float(half_angle_rad, -1.0)
        if rad < 0.0 or ha < 0.0:
            return []
        ha = min(math.pi, ha)
        yaw = _finite_float(yaw_rad, 0.0)
        cx_q = _to_q16(cx)
        cy_q = _to_q16(cy)
        r_q = _to_q16(rad)
        cos_f_q = _to_q16(math.cos(yaw))
        sin_f_q = _to_q16(math.sin(yaw))
        cos_ha_q = _to_q16(math.cos(ha))
        cos_ha_sq = cos_ha_q * cos_ha_q

        # 两条扇形边界线段端点（用于单位半径切入扇形边界的精确判定）
        e1_x = cx_q + _trunc_div(r_q * _to_q16(math.cos(yaw + ha)), Q16_ONE)
        e1_y = cy_q + _trunc_div(r_q * _to_q16(math.sin(yaw + ha)), Q16_ONE)
        e2_x = cx_q + _trunc_div(r_q * _to_q16(math.cos(yaw - ha)), Q16_ONE)
        e2_y = cy_q + _trunc_div(r_q * _to_q16(math.sin(yaw - ha)), Q16_ONE)

        tmask = int(team_mask)
        matches: List[Tuple[int, int]] = []
        for eid, ent in self._entities.items():
            if not ent.active:
                continue
            if tmask != 0 and (ent.team_mask & tmask) == 0:
                continue
            dx = ent.x_q16 - cx_q
            dy = ent.y_q16 - cy_q
            dist_sq = dx * dx + dy * dy
            lim = r_q + ent.radius_q16
            if dist_sq > lim * lim:
                continue
            er_sq = ent.radius_q16 * ent.radius_q16
            if dist_sq <= er_sq or ha >= math.pi:
                matches.append((dist_sq, eid))
                continue

            dot = dx * cos_f_q + dy * sin_f_q
            if cos_ha_q >= 0:
                center_in = dot >= 0 and (dot * dot) >= dist_sq * cos_ha_sq
            else:
                center_in = dot >= 0 or (dot * dot) <= dist_sq * cos_ha_sq

            if center_in:
                matches.append((dist_sq, eid))
                continue

            if er_sq > 0:
                d1 = _point_to_segment_dist_sq_q16(ent.x_q16, ent.y_q16, cx_q, cy_q, e1_x, e1_y)
                d2 = _point_to_segment_dist_sq_q16(ent.x_q16, ent.y_q16, cx_q, cy_q, e2_x, e2_y)
                if d1 <= er_sq or d2 <= er_sq:
                    matches.append((dist_sq, eid))

        matches.sort(key=lambda item: (item[0], item[1]))
        return [eid for _, eid in matches]

    def sweep_move(
        self,
        entity_id: int,
        x: float,
        y: float,
        dx: float,
        dy: float,
        radius: float,
    ) -> SweepMoveResult:
        x0_q = _to_q16(x)
        y0_q = _to_q16(y)
        dx_q = _to_q16(dx)
        dy_q = _to_q16(dy)
        r_q = max(0, _to_q16(radius))

        best_t: Optional[int] = None
        for oid in sorted(self._obstacles):
            obs = self._obstacles[oid]
            t_hit = _solve_segment_circle_hit_q16(
                x0_q, y0_q, dx_q, dy_q, obs.x_q16, obs.y_q16, r_q + obs.radius_q16
            )
            if t_hit is not None and (best_t is None or t_hit < best_t):
                best_t = t_hit

        collided = False
        if best_t is not None:
            collided = True
            safe_t = max(0, best_t - 1) if best_t > 0 else 0
            fx_q = x0_q + _trunc_div(dx_q * safe_t, Q16_ONE)
            fy_q = y0_q + _trunc_div(dy_q * safe_t, Q16_ONE)
        else:
            fx_q = x0_q + dx_q
            fy_q = y0_q + dy_q

        # 地图边界钳制
        clamped_x = max(self._min_x_q16 + r_q, min(self._max_x_q16 - r_q, fx_q))
        clamped_y = max(self._min_y_q16 + r_q, min(self._max_y_q16 - r_q, fy_q))
        if clamped_x != fx_q or clamped_y != fy_q:
            collided = True
            fx_q, fy_q = clamped_x, clamped_y

        ent = self._entities.get(int(entity_id))
        if ent is not None and ent.active:
            ent.x_q16 = fx_q
            ent.y_q16 = fy_q

        return SweepMoveResult(_from_q16(fx_q), _from_q16(fy_q), collided)

    def get_terrain_z(self, x: float, y: float) -> float:
        fx = _finite_float(x, 0.0)
        fy = _finite_float(y, 0.0)
        if self._terrain_height_fn is not None:
            return _finite_float(self._terrain_height_fn(fx, fy), 0.0)
        return 0.0

    def export_render_interp(self, alpha: float) -> List[RenderInterpPose]:
        a = _finite_float(alpha, 1.0)
        if a < 0.0:
            a = 0.0
        elif a > 1.0:
            a = 1.0
        out: List[RenderInterpPose] = []
        for eid in sorted(self._entities):
            ent = self._entities[eid]
            if not ent.active:
                continue
            cx = _from_q16(ent.x_q16)
            cy = _from_q16(ent.y_q16)
            cz = _from_q16(ent.z_q16 + ent.fly_height_q16)
            cyaw = _from_q16(ent.yaw_q16)
            if ent.teleport:
                out.append(RenderInterpPose(eid, cx, cy, cz, cyaw))
            else:
                px = _from_q16(ent.prev_x_q16)
                py = _from_q16(ent.prev_y_q16)
                pz = _from_q16(ent.prev_z_q16 + ent.fly_height_q16)
                pyaw = _from_q16(ent.prev_yaw_q16)
                out.append(
                    RenderInterpPose(
                        entity_id=eid,
                        x=px + (cx - px) * a,
                        y=py + (cy - py) * a,
                        z=pz + (cz - pz) * a,
                        yaw_deg=_shortest_arc_deg(pyaw, cyaw, a),
                    )
                )
        return out

    # ---- IUnitShellPort ----

    def create_unit(
        self,
        unit_type: str,
        owner_slot: int,
        x: float,
        y: float,
        yaw_deg: float = 0.0,
    ) -> int:
        eid = self._next_entity_id
        self._next_entity_id += 1
        slot = int(owner_slot)
        tmask = 1 << (slot & 31)
        z = self.get_terrain_z(x, y)
        self.upsert_entity(
            eid,
            x,
            y,
            z=z,
            radius=_from_q16(self._default_unit_radius_q16),
            team_mask=tmask,
            yaw_deg=yaw_deg,
            unit_type=str(unit_type),
            owner_slot=slot,
            teleport=True,
        )
        self._anim_states[eid] = _SimAnimState()
        self._record("create_unit", eid, str(unit_type), slot, _to_q16(x), _to_q16(y))
        return eid

    def recycle_unit(self, entity_id: int) -> None:
        eid = int(entity_id)
        ent = self._entities.get(eid)
        if ent is not None:
            ent.active = False
            ent.move_target_q16 = None
            ent.move_disabled = False
            ent.last_life_sync_ms = -1_000_000
            ent.last_life_ratio_q16 = -1
        self.clear_unit_visual_state(eid)
        self.overhead_bars.pop(eid, None)
        for key in [k for k in self.buff_icons if k[0] == eid]:
            self.buff_icons.pop(key, None)
        self._record("recycle_unit", eid)

    def set_xy(self, entity_id: int, x: float, y: float) -> None:
        eid = int(entity_id)
        ent = self._entities.get(eid)
        if ent is None or not ent.active:
            return
        ent.x_q16 = _to_q16(x)
        ent.y_q16 = _to_q16(y)
        ent.z_q16 = _to_q16(self.get_terrain_z(x, y))

    def get_xy_yaw(self, entity_id: int) -> Tuple[float, float, float]:
        ent = self._entities.get(int(entity_id))
        if ent is None or not ent.active:
            return (0.0, 0.0, 0.0)
        return (_from_q16(ent.x_q16), _from_q16(ent.y_q16), _from_q16(ent.yaw_q16))

    def issue_move(self, entity_id: int, x: float, y: float) -> None:
        eid = int(entity_id)
        ent = self._entities.get(eid)
        if ent is None or not ent.active:
            return
        tx_q = _to_q16(x)
        ty_q = _to_q16(y)
        ent.move_target_q16 = (tx_q, ty_q)
        dx = tx_q - ent.x_q16
        dy = ty_q - ent.y_q16
        if dx != 0 or dy != 0:
            ent.yaw_q16 = _to_q16(math.degrees(math.atan2(dy, dx)) % 360.0)
        self._record("issue_move", eid, tx_q, ty_q)

    def issue_stop(self, entity_id: int) -> None:
        eid = int(entity_id)
        ent = self._entities.get(eid)
        if ent is not None:
            ent.move_target_q16 = None
        self._record("issue_stop", eid)

    def set_move_speed(self, entity_id: int, speed: float) -> None:
        eid = int(entity_id)
        ent = self._entities.get(eid)
        if ent is not None:
            ent.move_speed_q16 = max(0, _to_q16(speed))
        self._record("set_move_speed", eid, max(0, _to_q16(speed)))

    def set_disable_move(self, entity_id: int, disabled: bool) -> None:
        eid = int(entity_id)
        flag = bool(disabled)
        ent = self._entities.get(eid)
        if ent is not None:
            ent.move_disabled = flag
            if flag:
                ent.move_target_q16 = None
        self._record("set_disable_move", eid, flag)

    def set_fly_height(self, entity_id: int, height: float, rate: float = 0.0) -> None:
        eid = int(entity_id)
        hq = max(0, _to_q16(height))
        ent = self._entities.get(eid)
        if ent is not None:
            ent.fly_height_q16 = hq
        self._record("set_fly_height", eid, hq, _to_q16(rate))

    def is_visible_to(self, target_id: int, viewer_team: int) -> bool:
        tid = int(target_id)
        vteam = int(viewer_team)
        ent = self._entities.get(tid)
        if ent is None or not ent.active:
            return False
        if (ent.team_mask & vteam) != 0:
            return True
        override = self._visibility_overrides.get((vteam, tid))
        if override is False:
            return False
        if ent.invisible:
            for zx, zy, zr in self._true_sight_zones.get(vteam, ()):
                dx = ent.x_q16 - zx
                dy = ent.y_q16 - zy
                lim = zr + ent.radius_q16
                if dx * dx + dy * dy <= lim * lim:
                    return True
            return False
        return True

    def sync_life_throttled(
        self,
        entity_id: int,
        hp: float,
        max_hp: float,
        now_ms: int,
    ) -> bool:
        eid = int(entity_id)
        ent = self._entities.get(eid)
        if ent is None or not ent.active:
            return False
        hp_f = max(0.0, _finite_float(hp, 0.0))
        max_f = max(1e-6, _finite_float(max_hp, 1.0))
        ratio_q16 = max(0, min(Q16_ONE, _to_q16(hp_f / max_f)))
        now = int(now_ms)

        must_sync = (
            ent.last_life_ratio_q16 < 0
            or abs(ratio_q16 - ent.last_life_ratio_q16) >= self._life_sync_ratio_q16
            or (now - ent.last_life_sync_ms) >= self._life_sync_interval_ms
            or (ratio_q16 == 0 and ent.last_life_ratio_q16 > 0)
        )
        if not must_sync:
            return False
        ent.last_life_ratio_q16 = ratio_q16
        ent.last_life_sync_ms = now
        ent.last_hp_q16 = _to_q16(hp_f)
        ent.last_max_hp_q16 = _to_q16(max_f)
        self._record("sync_life", eid, ent.last_hp_q16, ent.last_max_hp_q16, now)
        return True

    # ---- IAnimVisualPort ----

    def play_anim(
        self,
        entity_id: int,
        clip_name: str,
        anim_idx: int = -1,
        speed: float = 1.0,
        blend_sec: float = 0.04,
        lock_mode: str = "managed",
    ) -> None:
        eid = int(entity_id)
        st = self._anim_states.setdefault(eid, _SimAnimState())
        spd_q = max(0, _to_q16(speed))
        st.clip_name = str(clip_name)
        st.anim_idx = int(anim_idx)
        st.saved_speed_q16 = spd_q
        st.speed_q16 = 0 if st.hitstop_frozen else spd_q
        st.blend_ms = max(0, int(round(_finite_float(blend_sec, 0.04) * 1000.0)))
        st.lock_mode = str(lock_mode)
        self._record("play_anim", eid, st.clip_name, st.anim_idx, st.speed_q16, st.blend_ms, st.lock_mode)

    def set_speed(self, entity_id: int, speed: float) -> None:
        eid = int(entity_id)
        st = self._anim_states.setdefault(eid, _SimAnimState())
        spd_q = max(0, _to_q16(speed))
        st.saved_speed_q16 = spd_q
        st.speed_q16 = 0 if st.hitstop_frozen else spd_q
        self._record("anim_speed", eid, st.speed_q16)

    def set_hitstop(self, entity_id: int, frozen: bool) -> None:
        eid = int(entity_id)
        st = self._anim_states.setdefault(eid, _SimAnimState())
        flag = bool(frozen)
        st.hitstop_frozen = flag
        st.speed_q16 = 0 if flag else st.saved_speed_q16
        self._record("anim_hitstop", eid, flag)

    def return_to_base(
        self,
        entity_id: int,
        force: bool = False,
        blend_sec: float = 0.15,
    ) -> None:
        eid = int(entity_id)
        st = self._anim_states.setdefault(eid, _SimAnimState())
        st.clip_name = "stand"
        st.anim_idx = -1
        st.lock_mode = "none"
        st.blend_ms = max(0, int(round(_finite_float(blend_sec, 0.15) * 1000.0)))
        if force:
            st.hitstop_frozen = False
            st.speed_q16 = st.saved_speed_q16
        self._record("anim_return_base", eid, bool(force), st.blend_ms)

    def submit_visual_interp(
        self,
        entity_id: int,
        x0: float,
        y0: float,
        z0: float,
        x1: float,
        y1: float,
        z1: float,
        dur_ms: int,
    ) -> None:
        eid = int(entity_id)
        st = self._anim_states.setdefault(eid, _SimAnimState())
        seg = (
            _to_q16(x0),
            _to_q16(y0),
            _to_q16(z0),
            _to_q16(x1),
            _to_q16(y1),
            _to_q16(z1),
            max(0, int(dur_ms)),
        )
        st.interp_seg = seg
        self._record("visual_interp", eid, *seg)

    def clear_unit_visual_state(self, entity_id: int) -> None:
        eid = int(entity_id)
        self._anim_states.pop(eid, None)
        self._record("clear_visual_state", eid)

    # ---- ISyncTransportPort ----

    @property
    def transport_name(self) -> str:
        return "headless_sim"

    def register(self, key: str, callback: Callable[[Any, Any], None]) -> None:
        self._sync_handlers.setdefault(str(key), []).append(callback)

    on_packet = register

    def send_bytes(
        self,
        key: str,
        payload: Union[bytes, bytearray, memoryview],
        priority: int = 0,
        *,
        sender_slot: int = 0,
    ) -> bool:
        if not isinstance(payload, (bytes, bytearray, memoryview)):
            return False
        raw = bytes(payload)
        seq = self._next_sync_seq
        self._next_sync_seq += 1
        self._sync_queue.append((int(priority), seq, int(sender_slot), str(key), raw))
        self._record("sync_enqueue_bytes", str(key), int(priority), len(raw))
        return True

    def send_packet(
        self,
        key: str,
        pkt: CombatInputPacket,
        priority: int = 0,
        *,
        sender_slot: int = 0,
    ) -> bool:
        b64_wire = encode_combat_packet_b64(pkt)
        seq = self._next_sync_seq
        self._next_sync_seq += 1
        self._sync_queue.append((int(priority), seq, int(sender_slot), str(key), b64_wire))
        self._record("sync_enqueue_packet", str(key), int(priority), b64_wire)
        return True

    def flush(self) -> int:
        """按 (priority 升序, 入队序号升序) 确定性投递全部待发同步帧。"""
        if not self._sync_queue:
            return 0
        batch = sorted(self._sync_queue, key=lambda item: (item[0], item[1]))
        self._sync_queue.clear()
        delivered = 0
        for _prio, _seq, sender_slot, key, payload in batch:
            for cb in tuple(self._sync_handlers.get(key, ())):
                cb(sender_slot, payload)
            delivered += 1
        return delivered

    # ---- IFeedbackUIPort ----

    def play_click_ripple(self, x: float, y: float, kind: str = "move") -> None:
        self._record("click_ripple", _to_q16(x), _to_q16(y), str(kind))

    def play_local_sfx(self, sfx_id: str, x: float, y: float) -> None:
        self._record("local_sfx", str(sfx_id), _to_q16(x), _to_q16(y))

    def set_cursor_mode(self, mode: str) -> None:
        self.cursor_mode = str(mode)
        self._record("cursor_mode", self.cursor_mode)

    def submit_overhead_bar(
        self,
        entity_id: int,
        hp: float,
        max_hp: float,
        shield: float = 0.0,
        mana: float = 0.0,
        max_mana: float = 0.0,
    ) -> None:
        eid = int(entity_id)
        rec = (
            _finite_float(hp, 0.0),
            _finite_float(max_hp, 1.0),
            _finite_float(shield, 0.0),
            _finite_float(mana, 0.0),
            _finite_float(max_mana, 0.0),
        )
        self.overhead_bars[eid] = rec
        self._record("overhead_bar", eid, *(_to_q16(v) for v in rec))

    def show_floating_text(
        self,
        x: float,
        y: float,
        text: str,
        style: str = "physical",
    ) -> None:
        self._record("floating_text", _to_q16(x), _to_q16(y), str(text), str(style))

    def update_buff_icon(
        self,
        entity_id: int,
        buff_id: str,
        remaining_ms: int,
        stacks: int = 1,
    ) -> None:
        eid = int(entity_id)
        bid = str(buff_id)
        rem = max(0, int(remaining_ms))
        stk = max(0, int(stacks))
        if rem == 0 and stk == 0:
            self.buff_icons.pop((eid, bid), None)
        else:
            self.buff_icons[(eid, bid)] = (rem, stk)
        self._record("buff_icon", eid, bid, rem, stk)

    # ---- 确定性全局状态哈希 ----

    def compute_state_hash(self) -> str:
        """计算全部仿真状态的 100% 确定性 SHA-256 十六进制摘要。"""
        h = hashlib.sha256()
        h.update(f"tick={self.tick};ms={self.clock_ms};".encode("ascii"))
        for eid in sorted(self._entities):
            e = self._entities[eid]
            if not e.active:
                continue
            h.update(
                (
                    f"E:{e.entity_id},{e.unit_type},{e.owner_slot},{e.team_mask},"
                    f"{e.x_q16},{e.y_q16},{e.z_q16},{e.yaw_q16},{e.radius_q16},"
                    f"{e.move_speed_q16},{int(e.move_disabled)},{e.fly_height_q16},"
                    f"{int(e.invisible)},{e.last_hp_q16},{e.last_max_hp_q16};"
                ).encode("utf-8")
            )
        for pid in sorted(self._projectiles):
            p = self._projectiles[pid]
            if not p.active:
                continue
            h.update(
                (
                    f"P:{p.proj_id},{p.owner_id},{p.target_id},{p.x_q16},{p.y_q16},"
                    f"{p.vx_q16},{p.vy_q16},{p.radius_q16},{p.age_ms},{p.pierce_left};"
                ).encode("ascii")
            )
        for eid in sorted(self._anim_states):
            a = self._anim_states[eid]
            h.update(
                (
                    f"A:{eid},{a.clip_name},{a.anim_idx},{a.speed_q16},"
                    f"{a.blend_ms},{a.lock_mode},{int(a.hitstop_frozen)};"
                ).encode("utf-8")
            )
        for key in sorted(self._visibility_overrides):
            h.update(f"V:{key[0]},{key[1]},{int(self._visibility_overrides[key])};".encode("ascii"))
        for prio, seq, slot, key, payload in sorted(self._sync_queue):
            plen = len(payload) if isinstance(payload, (bytes, str)) else 0
            h.update(f"Q:{prio},{seq},{slot},{key},{plen};".encode("utf-8"))
        return h.hexdigest()


# =============================================================================
# 5. 适配器 2：War3MmrAdapter（standalone_127a / mmr_engine.dll）
# =============================================================================

def _get_anim_backend() -> Any:
    try:
        from core.m01_backend import get_backend

        return get_backend()
    except Exception:
        return None


def _fourcc_to_int(code: Union[str, int]) -> int:
    if isinstance(code, int):
        return code
    s = str(code)
    if len(s) == 4:
        return (ord(s[0]) << 24) | (ord(s[1]) << 16) | (ord(s[2]) << 8) | ord(s[3])
    return 0


class War3MmrAdapter:
    """对接 standalone_127a 常驻 mmr_engine.dll 的五端口适配器（全路径优雅降级）。"""

    def __init__(
        self,
        *,
        sync_channel: Optional[SyncChannel] = None,
        dll: Any = None,
        life_sync_ratio_threshold: float = 0.02,
        life_sync_interval_ms: int = 200,
    ) -> None:
        self._sync_channel: SyncChannel = sync_channel if sync_channel is not None else default_sync_channel
        self._explicit_dll = dll
        self._cached_dll: Any = None
        self._fallback = HeadlessSimAdapter(
            life_sync_ratio_threshold=life_sync_ratio_threshold,
            life_sync_interval_ms=life_sync_interval_ms,
        )
        self._handles: Dict[int, Any] = {}
        self._re_go_ids: Dict[int, int] = {}
        self._saved_anim_speed: Dict[int, float] = {}
        self._life_sync_state: Dict[int, Tuple[int, float]] = {}
        self._life_sync_ratio_threshold = float(life_sync_ratio_threshold)
        self._life_sync_interval_ms = int(life_sync_interval_ms)

    @property
    def spatial(self) -> "War3MmrAdapter":
        return self

    @property
    def shell(self) -> "War3MmrAdapter":
        return self

    @property
    def anim(self) -> "War3MmrAdapter":
        return self

    @property
    def sync(self) -> "War3MmrAdapter":
        return self

    @property
    def feedback(self) -> "War3MmrAdapter":
        return self

    def as_bundle(self) -> EnginePortBundle:
        return EnginePortBundle(
            spatial=self,
            shell=self,
            anim=self,
            sync=self,
            feedback=self,
        )

    def _get_dll(self) -> Any:
        if self._explicit_dll is not None:
            return self._explicit_dll
        if self._cached_dll is False:
            return None
        if self._cached_dll is not None:
            return self._cached_dll
        try:
            from core.m22_native_dll import load_resident_engine_dll

            loaded = load_resident_engine_dll(calling_convention="cdecl")
            self._cached_dll = loaded if loaded is not None else False
            return loaded
        except Exception:
            self._cached_dll = False
            return None

    def bind_handle(self, entity_id: int, unit_ref: Any, *, render_go_id: int = 0) -> None:
        eid = int(entity_id)
        self._handles[eid] = unit_ref
        if render_go_id:
            self._re_go_ids[eid] = int(render_go_id)

    def upsert_entity(self, *args: Any, **kwargs: Any) -> int:
        return self._fallback.upsert_entity(*args, **kwargs)

    def remove_entity(self, entity_id: int) -> None:
        self._fallback.remove_entity(entity_id)

    def spawn_projectile(self, *args: Any, **kwargs: Any) -> int:
        return self._fallback.spawn_projectile(*args, **kwargs)

    def remove_projectile(self, proj_id: int) -> None:
        self._fallback.remove_projectile(proj_id)

    def add_obstacle(self, obstacle_id: int, x: float, y: float, radius: float) -> None:
        self._fallback.add_obstacle(obstacle_id, x, y, radius)

    def clear_obstacles(self) -> None:
        self._fallback.clear_obstacles()

    def begin_tick(self) -> None:
        self._fallback.begin_tick()

    def _resolve_ref(self, entity_id: int) -> Any:
        return self._handles.get(int(entity_id), int(entity_id))

    # ---- ISpatialPort ----

    def step_projectiles_ccd(self, dt_ms: int) -> List[SpatialCCDHit]:
        # 优先尝试常驻引擎 v2.5 CCD 导出，缺失或离线时回退确定性 Q16 求解核
        return self._fallback.step_projectiles_ccd(dt_ms)

    def query_circle(
        self,
        x: float,
        y: float,
        radius: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]:
        dll = self._get_dll()
        if dll is not None and hasattr(dll, "mmr_spatial_query_circle_sync"):
            try:
                fn = dll.mmr_spatial_query_circle_sync
                cap = 256
                buf = (ctypes.c_uint32 * cap)()
                n = int(fn(ctypes.c_float(float(x)), ctypes.c_float(float(y)), ctypes.c_float(float(radius)), buf, ctypes.c_uint32(cap)))
                if n > 0:
                    return [int(buf[i]) for i in range(min(n, cap))]
            except Exception:
                pass
        return self._fallback.query_circle(x, y, radius, team_mask=team_mask)

    def query_obb(
        self,
        cx: float,
        cy: float,
        half_len: float,
        half_wid: float,
        yaw_rad: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]:
        return self._fallback.query_obb(cx, cy, half_len, half_wid, yaw_rad, team_mask=team_mask)

    def query_cone(
        self,
        cx: float,
        cy: float,
        radius: float,
        yaw_rad: float,
        half_angle_rad: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]:
        return self._fallback.query_cone(cx, cy, radius, yaw_rad, half_angle_rad, team_mask=team_mask)

    def sweep_move(
        self,
        entity_id: int,
        x: float,
        y: float,
        dx: float,
        dy: float,
        radius: float,
    ) -> SweepMoveResult:
        res = self._fallback.sweep_move(entity_id, x, y, dx, dy, radius)
        self.set_xy(entity_id, res.x, res.y)
        return res

    def get_terrain_z(self, x: float, y: float) -> float:
        try:
            from core.m18_terrain import terrain

            return float(terrain.get_ground_z(float(x), float(y)))
        except Exception:
            return self._fallback.get_terrain_z(x, y)

    def export_render_interp(self, alpha: float) -> List[RenderInterpPose]:
        return self._fallback.export_render_interp(alpha)

    # ---- IUnitShellPort ----

    def create_unit(
        self,
        unit_type: str,
        owner_slot: int,
        x: float,
        y: float,
        yaw_deg: float = 0.0,
    ) -> int:
        if in_war3() and cj is not None and callable(getattr(cj, "CreateUnit", None)):
            try:
                owner = cj.Player(int(owner_slot)) if callable(getattr(cj, "Player", None)) else int(owner_slot)
                uref = cj.CreateUnit(owner, _fourcc_to_int(unit_type), float(x), float(y), float(yaw_deg))
                hid = int(cj.GetHandleId(uref)) if callable(getattr(cj, "GetHandleId", None)) else int(uref)
                self._handles[hid] = uref
                self._fallback.upsert_entity(hid, x, y, yaw_deg=yaw_deg, unit_type=str(unit_type), owner_slot=owner_slot)
                return hid
            except Exception as exc:
                log_warn(f"[War3MmrAdapter] CreateUnit failed: {exc}")
        return self._fallback.create_unit(unit_type, owner_slot, x, y, yaw_deg)

    def recycle_unit(self, entity_id: int) -> None:
        eid = int(entity_id)
        self.clear_unit_visual_state(eid)
        self._life_sync_state.pop(eid, None)
        uref = self._handles.pop(eid, None)
        self._re_go_ids.pop(eid, None)
        self._saved_anim_speed.pop(eid, None)
        if in_war3() and cj is not None and uref is not None:
            try:
                if callable(getattr(cj, "ShowUnit", None)):
                    cj.ShowUnit(uref, False)
                if callable(getattr(cj, "RemoveUnit", None)):
                    cj.RemoveUnit(uref)
            except Exception:
                pass
        self._fallback.recycle_unit(eid)

    def set_xy(self, entity_id: int, x: float, y: float) -> None:
        eid = int(entity_id)
        self._fallback.set_xy(eid, x, y)
        if in_war3() and cj is not None:
            uref = self._resolve_ref(eid)
            try:
                if callable(getattr(cj, "SetUnitX", None)):
                    cj.SetUnitX(uref, float(x))
                if callable(getattr(cj, "SetUnitY", None)):
                    cj.SetUnitY(uref, float(y))
            except Exception:
                pass

    def get_xy_yaw(self, entity_id: int) -> Tuple[float, float, float]:
        eid = int(entity_id)
        if in_war3() and cj is not None:
            uref = self._resolve_ref(eid)
            try:
                if callable(getattr(cj, "GetUnitX", None)) and callable(getattr(cj, "GetUnitY", None)):
                    ux = float(cj.GetUnitX(uref))
                    uy = float(cj.GetUnitY(uref))
                    uyaw = float(cj.GetUnitFacing(uref)) if callable(getattr(cj, "GetUnitFacing", None)) else 0.0
                    return (ux, uy, uyaw)
            except Exception:
                pass
        return self._fallback.get_xy_yaw(eid)

    def issue_move(self, entity_id: int, x: float, y: float) -> None:
        eid = int(entity_id)
        self._fallback.issue_move(eid, x, y)
        if in_war3() and cj is not None and callable(getattr(cj, "IssuePointOrder", None)):
            try:
                cj.IssuePointOrder(self._resolve_ref(eid), "move", float(x), float(y))
            except Exception:
                pass

    def issue_stop(self, entity_id: int) -> None:
        eid = int(entity_id)
        self._fallback.issue_stop(eid)
        if in_war3() and cj is not None and callable(getattr(cj, "IssueImmediateOrder", None)):
            try:
                cj.IssueImmediateOrder(self._resolve_ref(eid), "stop")
            except Exception:
                pass

    def set_move_speed(self, entity_id: int, speed: float) -> None:
        eid = int(entity_id)
        self._fallback.set_move_speed(eid, speed)
        if in_war3() and cj is not None and callable(getattr(cj, "SetUnitMoveSpeed", None)):
            try:
                cj.SetUnitMoveSpeed(self._resolve_ref(eid), float(speed))
            except Exception:
                pass

    def set_disable_move(self, entity_id: int, disabled: bool) -> None:
        eid = int(entity_id)
        flag = bool(disabled)
        self._fallback.set_disable_move(eid, flag)
        if in_war3():
            uref = self._resolve_ref(eid)
            if _has_mmr_api("MMR_UnitDisableMove"):
                _call_mmr_api("MMR_UnitDisableMove", uref, 1 if flag else 0)
            elif cj is not None and callable(getattr(cj, "SetUnitMoveSpeed", None)):
                try:
                    cj.SetUnitMoveSpeed(uref, 0.0 if flag else 300.0)
                except Exception:
                    pass

    def set_fly_height(self, entity_id: int, height: float, rate: float = 0.0) -> None:
        eid = int(entity_id)
        self._fallback.set_fly_height(eid, height, rate)
        if in_war3() and cj is not None and callable(getattr(cj, "SetUnitFlyHeight", None)):
            try:
                cj.SetUnitFlyHeight(self._resolve_ref(eid), float(height), float(rate))
            except Exception:
                pass

    def is_visible_to(self, target_id: int, viewer_team: int) -> bool:
        tid = int(target_id)
        if in_war3() and cj is not None and callable(getattr(cj, "IsUnitVisible", None)):
            try:
                uref = self._resolve_ref(tid)
                # viewer_team 既可为位掩码（如 1 << slot）也可为玩家槽位
                slot = (int(viewer_team) & -int(viewer_team)).bit_length() - 1 if int(viewer_team) > 0 else 0
                pref = cj.Player(slot) if callable(getattr(cj, "Player", None)) else slot
                return bool(cj.IsUnitVisible(uref, pref))
            except Exception:
                pass
        return self._fallback.is_visible_to(tid, viewer_team)

    def sync_life_throttled(
        self,
        entity_id: int,
        hp: float,
        max_hp: float,
        now_ms: int,
    ) -> bool:
        eid = int(entity_id)
        hp_f = max(0.0, _finite_float(hp, 0.0))
        max_f = max(1e-6, _finite_float(max_hp, 1.0))
        ratio = max(0.0, min(1.0, hp_f / max_f))
        now = int(now_ms)
        prev = self._life_sync_state.get(eid)
        if prev is not None:
            last_ms, last_ratio = prev
            if (
                abs(ratio - last_ratio) < self._life_sync_ratio_threshold
                and (now - last_ms) < self._life_sync_interval_ms
                and not (ratio == 0.0 and last_ratio > 0.0)
            ):
                return False
        self._life_sync_state[eid] = (now, ratio)
        self._fallback.sync_life_throttled(eid, hp_f, max_f, now)
        if in_war3() and cj is not None and callable(getattr(cj, "SetWidgetLife", None)):
            try:
                # 逻辑存活保护：保留 > 1.0 避免原生误判尸体
                cj.SetWidgetLife(self._resolve_ref(eid), max(1.0, hp_f))
            except Exception:
                pass
        return True

    # ---- IAnimVisualPort ----

    def _with_anim_bypass(self, fn: Callable[[], None]) -> None:
        dll = self._get_dll()
        if dll is not None and hasattr(dll, "anim_hook_begin_bypass") and hasattr(dll, "anim_hook_end_bypass"):
            try:
                dll.anim_hook_begin_bypass()
            except Exception:
                fn()
                return
            try:
                fn()
            finally:
                try:
                    dll.anim_hook_end_bypass()
                except Exception:
                    pass
        else:
            fn()

    def _mirror_re_animator_float(self, entity_id: int, param: str, value: float) -> None:
        go_id = self._re_go_ids.get(int(entity_id), 0)
        if not go_id:
            return
        dll = self._get_dll()
        if dll is not None and hasattr(dll, "mmr_re_animator_set_float"):
            try:
                dll.mmr_re_animator_set_float(
                    ctypes.c_uint32(go_id),
                    param.encode("ascii"),
                    ctypes.c_float(float(value)),
                )
            except Exception:
                pass

    def play_anim(
        self,
        entity_id: int,
        clip_name: str,
        anim_idx: int = -1,
        speed: float = 1.0,
        blend_sec: float = 0.04,
        lock_mode: str = "managed",
    ) -> None:
        eid = int(entity_id)
        spd = max(0.0, _finite_float(speed, 1.0))
        blend = max(0.0, _finite_float(blend_sec, 0.04))
        self._saved_anim_speed[eid] = spd
        self._fallback.play_anim(eid, clip_name, anim_idx, spd, blend, lock_mode)

        dll = self._get_dll()
        if dll is not None and hasattr(dll, "anim_hook_set_managed_handle"):
            try:
                managed = 1 if str(lock_mode) != "none" else 0
                dll.anim_hook_set_managed_handle(ctypes.c_uint32(eid), ctypes.c_int(managed))
            except Exception:
                pass

        if in_war3():
            uref = self._resolve_ref(eid)
            backend = _get_anim_backend()
            if backend is not None:

                def _apply() -> None:
                    if callable(getattr(backend, "set_unit_blend_time", None)):
                        backend.set_unit_blend_time(uref, float(blend))
                    if callable(getattr(backend, "set_unit_time_scale", None)):
                        backend.set_unit_time_scale(uref, float(spd))
                    if int(anim_idx) >= 0 and callable(getattr(backend, "set_unit_animation_by_index", None)):
                        backend.set_unit_animation_by_index(uref, int(anim_idx))
                    elif clip_name and callable(getattr(backend, "set_unit_animation", None)):
                        backend.set_unit_animation(uref, str(clip_name))

                try:
                    self._with_anim_bypass(_apply)
                except Exception:
                    pass

        self._mirror_re_animator_float(eid, "speed_mult", spd)
        self._mirror_re_animator_float(eid, "crossfade_sec", blend)

    def set_speed(self, entity_id: int, speed: float) -> None:
        eid = int(entity_id)
        spd = max(0.0, _finite_float(speed, 1.0))
        self._saved_anim_speed[eid] = spd
        self._fallback.set_speed(eid, spd)
        if in_war3():
            backend = _get_anim_backend()
            if backend is not None and callable(getattr(backend, "set_unit_time_scale", None)):
                try:
                    backend.set_unit_time_scale(self._resolve_ref(eid), float(spd))
                except Exception:
                    pass
        self._mirror_re_animator_float(eid, "speed_mult", spd)

    def set_hitstop(self, entity_id: int, frozen: bool) -> None:
        eid = int(entity_id)
        flag = bool(frozen)
        self._fallback.set_hitstop(eid, flag)
        spd = 0.0 if flag else self._saved_anim_speed.get(eid, 1.0)
        if in_war3():
            backend = _get_anim_backend()
            if backend is not None and callable(getattr(backend, "set_unit_time_scale", None)):
                try:
                    backend.set_unit_time_scale(self._resolve_ref(eid), float(spd))
                except Exception:
                    pass
        self._mirror_re_animator_float(eid, "speed_mult", spd)

    def return_to_base(
        self,
        entity_id: int,
        force: bool = False,
        blend_sec: float = 0.15,
    ) -> None:
        eid = int(entity_id)
        blend = max(0.0, _finite_float(blend_sec, 0.15))
        self._fallback.return_to_base(eid, force=force, blend_sec=blend)
        dll = self._get_dll()
        if dll is not None and hasattr(dll, "anim_hook_set_managed_handle"):
            try:
                dll.anim_hook_set_managed_handle(ctypes.c_uint32(eid), ctypes.c_int(0))
            except Exception:
                pass
        if in_war3():
            uref = self._resolve_ref(eid)
            backend = _get_anim_backend()
            if backend is not None:

                def _reset() -> None:
                    if callable(getattr(backend, "set_unit_blend_time", None)):
                        backend.set_unit_blend_time(uref, float(blend))
                    if force and callable(getattr(backend, "set_unit_animation", None)):
                        backend.set_unit_animation(uref, "stand")
                    if callable(getattr(backend, "queue_unit_animation", None)):
                        backend.queue_unit_animation(uref, "stand")

                try:
                    self._with_anim_bypass(_reset)
                except Exception:
                    pass
        self._mirror_re_animator_float(eid, "crossfade_sec", blend)

    def submit_visual_interp(
        self,
        entity_id: int,
        x0: float,
        y0: float,
        z0: float,
        x1: float,
        y1: float,
        z1: float,
        dur_ms: int,
    ) -> None:
        eid = int(entity_id)
        self._fallback.submit_visual_interp(eid, x0, y0, z0, x1, y1, z1, dur_ms)
        dll = self._get_dll()
        if dll is not None and hasattr(dll, "anim_hook_set_visual_interp"):
            try:
                dur_sec = max(0.0, float(dur_ms) / 1000.0)
                dll.anim_hook_set_visual_interp(
                    ctypes.c_uint32(eid),
                    ctypes.c_float(float(x0)),
                    ctypes.c_float(float(y0)),
                    ctypes.c_float(float(z0)),
                    ctypes.c_float(float(x1)),
                    ctypes.c_float(float(y1)),
                    ctypes.c_float(float(z1)),
                    ctypes.c_float(dur_sec),
                    ctypes.c_int(1 if (z0 != 0.0 or z1 != 0.0) else 0),
                )
            except Exception:
                pass

    def clear_unit_visual_state(self, entity_id: int) -> None:
        eid = int(entity_id)
        self._saved_anim_speed.pop(eid, None)
        self._fallback.clear_unit_visual_state(eid)
        dll = self._get_dll()
        if dll is not None:
            if hasattr(dll, "anim_hook_reset_unit_for_pool"):
                try:
                    dll.anim_hook_reset_unit_for_pool(ctypes.c_uint32(eid))
                    return
                except Exception:
                    pass
            if hasattr(dll, "anim_hook_set_managed_handle"):
                try:
                    dll.anim_hook_set_managed_handle(ctypes.c_uint32(eid), ctypes.c_int(0))
                except Exception:
                    pass
            if hasattr(dll, "anim_hook_clear_visual_interp"):
                try:
                    dll.anim_hook_clear_visual_interp(ctypes.c_uint32(eid))
                except Exception:
                    pass

    # ---- ISyncTransportPort ----

    @property
    def transport_name(self) -> str:
        return self._sync_channel.transport_name

    def register(self, key: str, callback: Callable[[Any, Any], None]) -> None:
        def _on_sync_dispatch(sender: Any, payload: Any) -> None:
            fallback = 0 if (sender is None and not in_war3()) else -1
            slot = resolve_player_slot(sender, default=fallback)
            if slot < 0:
                log_warn(
                    f"[War3MmrAdapter] drop sync payload on {key!r}: "
                    f"unresolved sender handle {sender!r}"
                )
                return
            callback(slot, payload)

        self._sync_channel.on(key, _on_sync_dispatch)

    on_packet = register

    def send_bytes(self, key: str, payload: bytes, priority: int = 0) -> bool:
        return self._sync_channel.send_bytes(key, payload, priority=priority)

    def send_packet(self, key: str, pkt: CombatInputPacket, priority: int = 0) -> bool:
        return self._sync_channel.send(key, encode_combat_packet_b64(pkt), priority=priority)

    def flush(self) -> int:
        return self._sync_channel.flush()

    # ---- IFeedbackUIPort ----

    def play_click_ripple(self, x: float, y: float, kind: str = "move") -> None:
        self._fallback.play_click_ripple(x, y, kind)
        dll = self._get_dll()
        if dll is not None and hasattr(dll, "w3ui_spawn_ui_particles"):
            try:
                col = 0xFF44FF88 if kind == "move" else 0xFF4444FF
                dll.w3ui_spawn_ui_particles(
                    ctypes.c_float(float(x)),
                    ctypes.c_float(float(y)),
                    ctypes.c_int(6),
                    ctypes.c_uint32(col),
                    ctypes.c_float(48.0),
                    ctypes.c_float(0.25),
                    ctypes.c_int(0),
                )
            except Exception:
                pass

    def play_local_sfx(self, sfx_id: str, x: float, y: float) -> None:
        self._fallback.play_local_sfx(sfx_id, x, y)
        try:
            from core.m19_feedback import audio

            audio.play_3d(str(sfx_id), float(x), float(y))
        except Exception:
            pass

    def set_cursor_mode(self, mode: str) -> None:
        self._fallback.set_cursor_mode(mode)
        dll = self._get_dll()
        if dll is not None and hasattr(dll, "w3ui_set_cursor_json"):
            try:
                raw = json.dumps({"mode": str(mode)}, separators=(",", ":")).encode("utf-8")
                dll.w3ui_set_cursor_json(raw)
            except Exception:
                pass

    def submit_overhead_bar(
        self,
        entity_id: int,
        hp: float,
        max_hp: float,
        shield: float = 0.0,
        mana: float = 0.0,
        max_mana: float = 0.0,
    ) -> None:
        self._fallback.submit_overhead_bar(entity_id, hp, max_hp, shield, mana, max_mana)

    def show_floating_text(
        self,
        x: float,
        y: float,
        text: str,
        style: str = "physical",
    ) -> None:
        self._fallback.show_floating_text(x, y, text, style)
        dll = self._get_dll()
        if dll is not None and hasattr(dll, "w3ui_spawn_floating_text"):
            try:
                z = self.get_terrain_z(x, y) + 60.0
                crit_flag = 1 if style == "crit" else 0
                col = 0xFF30A2FF if crit_flag else 0xFFEBF2F5
                dll.w3ui_spawn_floating_text(
                    ctypes.c_float(float(x)),
                    ctypes.c_float(float(y)),
                    ctypes.c_float(float(z)),
                    str(text).encode("utf-8"),
                    ctypes.c_uint32(col),
                    ctypes.c_float(0.9),
                    ctypes.c_int(crit_flag),
                )
                return
            except Exception:
                pass
        try:
            from core.m19_feedback import floating_text

            floating_text.show(str(text), float(x), float(y), style=str(style))
        except Exception:
            pass

    def update_buff_icon(
        self,
        entity_id: int,
        buff_id: str,
        remaining_ms: int,
        stacks: int = 1,
    ) -> None:
        self._fallback.update_buff_icon(entity_id, buff_id, remaining_ms, stacks)


# =============================================================================
# 6. 适配器 3：War3KkAdapter（kk_platform 零 PE 合规包 / DzSyncDataImmediately <= 976B）
# =============================================================================

class War3KkAdapter:
    """对接 kk_platform 零 PE 合规包的五端口适配器（严格零 DLL、DzSync <= 976B）。"""

    max_sync_bytes: int = KK_DZ_MAX_PAYLOAD_BYTES

    def __init__(
        self,
        *,
        sync_channel: Optional[SyncChannel] = None,
        life_sync_ratio_threshold: float = 0.02,
        life_sync_interval_ms: int = 200,
    ) -> None:
        self._sync_channel: SyncChannel = sync_channel if sync_channel is not None else default_sync_channel
        self._sim = HeadlessSimAdapter(
            life_sync_ratio_threshold=life_sync_ratio_threshold,
            life_sync_interval_ms=life_sync_interval_ms,
        )
        self._handles: Dict[int, Any] = {}
        self._saved_move_speed: Dict[int, float] = {}
        self._saved_anim_speed: Dict[int, float] = {}
        self._life_sync_state: Dict[int, Tuple[int, float]] = {}
        self._life_sync_ratio_threshold = float(life_sync_ratio_threshold)
        self._life_sync_interval_ms = int(life_sync_interval_ms)

    @property
    def spatial(self) -> "War3KkAdapter":
        return self

    @property
    def shell(self) -> "War3KkAdapter":
        return self

    @property
    def anim(self) -> "War3KkAdapter":
        return self

    @property
    def sync(self) -> "War3KkAdapter":
        return self

    @property
    def feedback(self) -> "War3KkAdapter":
        return self

    def as_bundle(self) -> EnginePortBundle:
        return EnginePortBundle(
            spatial=self,
            shell=self,
            anim=self,
            sync=self,
            feedback=self,
        )

    def bind_handle(self, entity_id: int, unit_ref: Any) -> None:
        self._handles[int(entity_id)] = unit_ref

    def upsert_entity(self, *args: Any, **kwargs: Any) -> int:
        return self._sim.upsert_entity(*args, **kwargs)

    def remove_entity(self, entity_id: int) -> None:
        self._sim.remove_entity(entity_id)

    def spawn_projectile(self, *args: Any, **kwargs: Any) -> int:
        return self._sim.spawn_projectile(*args, **kwargs)

    def remove_projectile(self, proj_id: int) -> None:
        self._sim.remove_projectile(proj_id)

    def add_obstacle(self, obstacle_id: int, x: float, y: float, radius: float) -> None:
        self._sim.add_obstacle(obstacle_id, x, y, radius)

    def clear_obstacles(self) -> None:
        self._sim.clear_obstacles()

    def begin_tick(self) -> None:
        self._sim.begin_tick()

    def _resolve_ref(self, entity_id: int) -> Any:
        return self._handles.get(int(entity_id), int(entity_id))

    # ---- ISpatialPort（纯脚本确定性 Q16 几何核，零 PE 依赖） ----

    def step_projectiles_ccd(self, dt_ms: int) -> List[SpatialCCDHit]:
        return self._sim.step_projectiles_ccd(dt_ms)

    def query_circle(
        self,
        x: float,
        y: float,
        radius: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]:
        return self._sim.query_circle(x, y, radius, team_mask=team_mask)

    def query_obb(
        self,
        cx: float,
        cy: float,
        half_len: float,
        half_wid: float,
        yaw_rad: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]:
        return self._sim.query_obb(cx, cy, half_len, half_wid, yaw_rad, team_mask=team_mask)

    def query_cone(
        self,
        cx: float,
        cy: float,
        radius: float,
        yaw_rad: float,
        half_angle_rad: float,
        team_mask: int = 0xFFFFFFFF,
    ) -> List[int]:
        return self._sim.query_cone(cx, cy, radius, yaw_rad, half_angle_rad, team_mask=team_mask)

    def sweep_move(
        self,
        entity_id: int,
        x: float,
        y: float,
        dx: float,
        dy: float,
        radius: float,
    ) -> SweepMoveResult:
        res = self._sim.sweep_move(entity_id, x, y, dx, dy, radius)
        self.set_xy(entity_id, res.x, res.y)
        return res

    def get_terrain_z(self, x: float, y: float) -> float:
        try:
            from core.m18_terrain import terrain

            return float(terrain.get_ground_z(float(x), float(y)))
        except Exception:
            return self._sim.get_terrain_z(x, y)

    def export_render_interp(self, alpha: float) -> List[RenderInterpPose]:
        return self._sim.export_render_interp(alpha)

    # ---- IUnitShellPort（纯 JASS / DzAPI） ----

    def create_unit(
        self,
        unit_type: str,
        owner_slot: int,
        x: float,
        y: float,
        yaw_deg: float = 0.0,
    ) -> int:
        if in_war3() and cj is not None and callable(getattr(cj, "CreateUnit", None)):
            try:
                owner = cj.Player(int(owner_slot)) if callable(getattr(cj, "Player", None)) else int(owner_slot)
                uref = cj.CreateUnit(owner, _fourcc_to_int(unit_type), float(x), float(y), float(yaw_deg))
                hid = int(cj.GetHandleId(uref)) if callable(getattr(cj, "GetHandleId", None)) else int(uref)
                self._handles[hid] = uref
                self._sim.upsert_entity(hid, x, y, yaw_deg=yaw_deg, unit_type=str(unit_type), owner_slot=owner_slot)
                return hid
            except Exception as exc:
                log_warn(f"[War3KkAdapter] CreateUnit failed: {exc}")
        return self._sim.create_unit(unit_type, owner_slot, x, y, yaw_deg)

    def recycle_unit(self, entity_id: int) -> None:
        eid = int(entity_id)
        self.clear_unit_visual_state(eid)
        self._life_sync_state.pop(eid, None)
        self._saved_move_speed.pop(eid, None)
        self._saved_anim_speed.pop(eid, None)
        uref = self._handles.pop(eid, None)
        if in_war3() and cj is not None and uref is not None:
            try:
                if callable(getattr(cj, "ShowUnit", None)):
                    cj.ShowUnit(uref, False)
                if callable(getattr(cj, "RemoveUnit", None)):
                    cj.RemoveUnit(uref)
            except Exception:
                pass
        self._sim.recycle_unit(eid)

    def set_xy(self, entity_id: int, x: float, y: float) -> None:
        eid = int(entity_id)
        self._sim.set_xy(eid, x, y)
        if in_war3() and cj is not None:
            uref = self._resolve_ref(eid)
            try:
                if callable(getattr(cj, "SetUnitX", None)):
                    cj.SetUnitX(uref, float(x))
                if callable(getattr(cj, "SetUnitY", None)):
                    cj.SetUnitY(uref, float(y))
            except Exception:
                pass

    def get_xy_yaw(self, entity_id: int) -> Tuple[float, float, float]:
        eid = int(entity_id)
        if in_war3() and cj is not None:
            uref = self._resolve_ref(eid)
            try:
                if callable(getattr(cj, "GetUnitX", None)) and callable(getattr(cj, "GetUnitY", None)):
                    ux = float(cj.GetUnitX(uref))
                    uy = float(cj.GetUnitY(uref))
                    uyaw = float(cj.GetUnitFacing(uref)) if callable(getattr(cj, "GetUnitFacing", None)) else 0.0
                    return (ux, uy, uyaw)
            except Exception:
                pass
        return self._sim.get_xy_yaw(eid)

    def issue_move(self, entity_id: int, x: float, y: float) -> None:
        eid = int(entity_id)
        self._sim.issue_move(eid, x, y)
        if in_war3() and cj is not None and callable(getattr(cj, "IssuePointOrder", None)):
            try:
                cj.IssuePointOrder(self._resolve_ref(eid), "move", float(x), float(y))
            except Exception:
                pass

    def issue_stop(self, entity_id: int) -> None:
        eid = int(entity_id)
        self._sim.issue_stop(eid)
        if in_war3() and cj is not None and callable(getattr(cj, "IssueImmediateOrder", None)):
            try:
                cj.IssueImmediateOrder(self._resolve_ref(eid), "stop")
            except Exception:
                pass

    def set_move_speed(self, entity_id: int, speed: float) -> None:
        eid = int(entity_id)
        spd = max(0.0, _finite_float(speed, 0.0))
        self._saved_move_speed[eid] = spd
        self._sim.set_move_speed(eid, spd)
        if in_war3() and cj is not None and callable(getattr(cj, "SetUnitMoveSpeed", None)):
            try:
                cj.SetUnitMoveSpeed(self._resolve_ref(eid), spd)
            except Exception:
                pass

    def set_disable_move(self, entity_id: int, disabled: bool) -> None:
        eid = int(entity_id)
        flag = bool(disabled)
        self._sim.set_disable_move(eid, flag)
        if in_war3() and cj is not None:
            uref = self._resolve_ref(eid)
            try:
                # 零 PE 模式下绝不使用 PauseUnit，改用移速归零 + stop 指令软禁移动
                if flag:
                    if eid not in self._saved_move_speed and callable(getattr(cj, "GetUnitMoveSpeed", None)):
                        self._saved_move_speed[eid] = float(cj.GetUnitMoveSpeed(uref))
                    if callable(getattr(cj, "SetUnitMoveSpeed", None)):
                        cj.SetUnitMoveSpeed(uref, 0.0)
                    if callable(getattr(cj, "IssueImmediateOrder", None)):
                        cj.IssueImmediateOrder(uref, "stop")
                else:
                    restore = self._saved_move_speed.get(eid, 300.0)
                    if callable(getattr(cj, "SetUnitMoveSpeed", None)):
                        cj.SetUnitMoveSpeed(uref, float(restore))
            except Exception:
                pass

    def set_fly_height(self, entity_id: int, height: float, rate: float = 0.0) -> None:
        eid = int(entity_id)
        self._sim.set_fly_height(eid, height, rate)
        if in_war3() and cj is not None and callable(getattr(cj, "SetUnitFlyHeight", None)):
            try:
                cj.SetUnitFlyHeight(self._resolve_ref(eid), float(height), float(rate))
            except Exception:
                pass

    def is_visible_to(self, target_id: int, viewer_team: int) -> bool:
        tid = int(target_id)
        if in_war3() and cj is not None and callable(getattr(cj, "IsUnitVisible", None)):
            try:
                uref = self._resolve_ref(tid)
                slot = (int(viewer_team) & -int(viewer_team)).bit_length() - 1 if int(viewer_team) > 0 else 0
                pref = cj.Player(slot) if callable(getattr(cj, "Player", None)) else slot
                return bool(cj.IsUnitVisible(uref, pref))
            except Exception:
                pass
        return self._sim.is_visible_to(tid, viewer_team)

    def sync_life_throttled(
        self,
        entity_id: int,
        hp: float,
        max_hp: float,
        now_ms: int,
    ) -> bool:
        eid = int(entity_id)
        hp_f = max(0.0, _finite_float(hp, 0.0))
        max_f = max(1e-6, _finite_float(max_hp, 1.0))
        ratio = max(0.0, min(1.0, hp_f / max_f))
        now = int(now_ms)
        prev = self._life_sync_state.get(eid)
        if prev is not None:
            last_ms, last_ratio = prev
            if (
                abs(ratio - last_ratio) < self._life_sync_ratio_threshold
                and (now - last_ms) < self._life_sync_interval_ms
                and not (ratio == 0.0 and last_ratio > 0.0)
            ):
                return False
        self._life_sync_state[eid] = (now, ratio)
        self._sim.sync_life_throttled(eid, hp_f, max_f, now)
        if in_war3() and cj is not None and callable(getattr(cj, "SetWidgetLife", None)):
            try:
                cj.SetWidgetLife(self._resolve_ref(eid), max(1.0, hp_f))
            except Exception:
                pass
        return True

    # ---- IAnimVisualPort（纯 JASS 原生动画） ----

    def play_anim(
        self,
        entity_id: int,
        clip_name: str,
        anim_idx: int = -1,
        speed: float = 1.0,
        blend_sec: float = 0.04,
        lock_mode: str = "managed",
    ) -> None:
        eid = int(entity_id)
        spd = max(0.0, _finite_float(speed, 1.0))
        blend = max(0.0, _finite_float(blend_sec, 0.04))
        self._saved_anim_speed[eid] = spd
        self._sim.play_anim(eid, clip_name, anim_idx, spd, blend, lock_mode)
        if in_war3():
            uref = self._resolve_ref(eid)
            backend = _get_anim_backend()
            if backend is not None:
                try:
                    if callable(getattr(backend, "set_unit_blend_time", None)):
                        backend.set_unit_blend_time(uref, blend)
                    if callable(getattr(backend, "set_unit_time_scale", None)):
                        backend.set_unit_time_scale(uref, spd)
                    if int(anim_idx) >= 0 and callable(getattr(backend, "set_unit_animation_by_index", None)):
                        backend.set_unit_animation_by_index(uref, int(anim_idx))
                    elif clip_name and callable(getattr(backend, "set_unit_animation", None)):
                        backend.set_unit_animation(uref, str(clip_name))
                except Exception:
                    pass

    def set_speed(self, entity_id: int, speed: float) -> None:
        eid = int(entity_id)
        spd = max(0.0, _finite_float(speed, 1.0))
        self._saved_anim_speed[eid] = spd
        self._sim.set_speed(eid, spd)
        if in_war3():
            backend = _get_anim_backend()
            if backend is not None and callable(getattr(backend, "set_unit_time_scale", None)):
                try:
                    backend.set_unit_time_scale(self._resolve_ref(eid), spd)
                except Exception:
                    pass

    def set_hitstop(self, entity_id: int, frozen: bool) -> None:
        eid = int(entity_id)
        flag = bool(frozen)
        self._sim.set_hitstop(eid, flag)
        spd = 0.0 if flag else self._saved_anim_speed.get(eid, 1.0)
        if in_war3():
            backend = _get_anim_backend()
            if backend is not None and callable(getattr(backend, "set_unit_time_scale", None)):
                try:
                    backend.set_unit_time_scale(self._resolve_ref(eid), spd)
                except Exception:
                    pass

    def return_to_base(
        self,
        entity_id: int,
        force: bool = False,
        blend_sec: float = 0.15,
    ) -> None:
        eid = int(entity_id)
        blend = max(0.0, _finite_float(blend_sec, 0.15))
        self._sim.return_to_base(eid, force=force, blend_sec=blend)
        if in_war3():
            uref = self._resolve_ref(eid)
            backend = _get_anim_backend()
            if backend is not None:
                try:
                    if callable(getattr(backend, "set_unit_blend_time", None)):
                        backend.set_unit_blend_time(uref, blend)
                    if force and callable(getattr(backend, "set_unit_animation", None)):
                        backend.set_unit_animation(uref, "stand")
                    if callable(getattr(backend, "queue_unit_animation", None)):
                        backend.queue_unit_animation(uref, "stand")
                except Exception:
                    pass

    def submit_visual_interp(
        self,
        entity_id: int,
        x0: float,
        y0: float,
        z0: float,
        x1: float,
        y1: float,
        z1: float,
        dur_ms: int,
    ) -> None:
        self._sim.submit_visual_interp(entity_id, x0, y0, z0, x1, y1, z1, dur_ms)

    def clear_unit_visual_state(self, entity_id: int) -> None:
        eid = int(entity_id)
        self._saved_anim_speed.pop(eid, None)
        self._sim.clear_unit_visual_state(eid)

    # ---- ISyncTransportPort（严格强制 KK DzSync <= 976B） ----

    @property
    def transport_name(self) -> str:
        return self._sync_channel.transport_name

    def register(self, key: str, callback: Callable[[Any, Any], None]) -> None:
        def _on_sync_dispatch(sender: Any, payload: Any) -> None:
            fallback = 0 if (sender is None and not in_war3()) else -1
            slot = resolve_player_slot(sender, default=fallback)
            if slot < 0:
                log_warn(
                    f"[War3KkAdapter] drop sync payload on {key!r}: "
                    f"unresolved sender handle {sender!r}"
                )
                return
            callback(slot, payload)

        self._sync_channel.on(key, _on_sync_dispatch)

    on_packet = register

    def send_bytes(self, key: str, payload: bytes, priority: int = 0) -> bool:
        if not isinstance(payload, (bytes, bytearray, memoryview)):
            return False
        # 严格校验 Base64 线缆长度 <= 976B
        wire_len = 8 + ((len(payload) + 2) // 3) * 4
        if wire_len > self.max_sync_bytes:
            log_warn(f"[War3KkAdapter] send_bytes exceeds {self.max_sync_bytes}B KK hard limit: wire={wire_len}")
            return False
        return self._sync_channel.send_bytes(key, payload, priority=priority)

    def send_packet(self, key: str, pkt: CombatInputPacket, priority: int = 0) -> bool:
        # 固定 16 字节 ASCII Base64，远小于 976B 硬上限
        return self._sync_channel.send(key, encode_combat_packet_b64(pkt), priority=priority)

    def flush(self) -> int:
        return self._sync_channel.flush()

    # ---- IFeedbackUIPort（纯 JASS / DzAPI） ----

    def play_click_ripple(self, x: float, y: float, kind: str = "move") -> None:
        self._sim.play_click_ripple(x, y, kind)

    def play_local_sfx(self, sfx_id: str, x: float, y: float) -> None:
        self._sim.play_local_sfx(sfx_id, x, y)
        try:
            from core.m19_feedback import audio

            audio.play_3d(str(sfx_id), float(x), float(y))
        except Exception:
            pass

    def set_cursor_mode(self, mode: str) -> None:
        self._sim.set_cursor_mode(mode)

    def submit_overhead_bar(
        self,
        entity_id: int,
        hp: float,
        max_hp: float,
        shield: float = 0.0,
        mana: float = 0.0,
        max_mana: float = 0.0,
    ) -> None:
        self._sim.submit_overhead_bar(entity_id, hp, max_hp, shield, mana, max_mana)

    def show_floating_text(
        self,
        x: float,
        y: float,
        text: str,
        style: str = "physical",
    ) -> None:
        self._sim.show_floating_text(x, y, text, style)
        try:
            from core.m19_feedback import floating_text

            floating_text.show(str(text), float(x), float(y), style=str(style))
        except Exception:
            pass

    def update_buff_icon(
        self,
        entity_id: int,
        buff_id: str,
        remaining_ms: int,
        stacks: int = 1,
    ) -> None:
        self._sim.update_buff_icon(entity_id, buff_id, remaining_ms, stacks)


__all__ = [
    "CombatInputPacket",
    "EnginePortBundle",
    "FLAG_BUFFERABLE",
    "FLAG_FORCE_CANCEL",
    "FLAG_SHIFT_QUEUE",
    "FLAG_SMART_CAST",
    "HeadlessSimAdapter",
    "IAnimVisualPort",
    "IFeedbackUIPort",
    "ISpatialPort",
    "ISyncTransportPort",
    "IUnitShellPort",
    "InputOp",
    "MoveCoalescer",
    "Q16_ONE",
    "Q16_SHIFT",
    "RenderInterpPose",
    "SpatialCCDHit",
    "SweepMoveResult",
    "War3KkAdapter",
    "War3MmrAdapter",
    "decode_combat_packet_12b",
    "decode_combat_packet_b64",
    "decode_sync_packet",
    "encode_combat_packet_12b",
    "encode_combat_packet_b64",
    "resolve_player_slot",
]
