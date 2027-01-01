# -*- coding: utf-8 -*-
"""
combat/c21_l2_combat_kernel.py — 纯确定性 Layer 3 L2 战斗全接管内核（引擎无关开放模板）

架构红线（100% 引擎无关、确定性 10ms 单时钟）：
1. 零 `cj` / 零 `in_war3` / 零 `kk_call` / 零 `mh_call` / 零私有路径；
2. 全部外部交互严格经由 `core.m25_engine_ports` 五大标准解耦端口
   （`ISpatialPort` / `IUnitShellPort` / `IAnimVisualPort` / `ISyncTransportPort` / `IFeedbackUIPort`）
   及可选 `core.m23_animator.Animator` 完成；
3. 支持在 64 位纯 Python 无头环境下以 `HeadlessSimAdapter` 1000x 跑通多千帧双机位级确定性对拍，
   同时无缝切换 `War3MmrAdapter`（standalone_127a）与 `War3KkAdapter`（kk_platform 零 PE 合规包）。

核心能力：
1. **10ms 自研普攻控制器**：独立 `attack_cd_ms`（微秒整数余数结转防飘移，RELEASE 帧起算）+
   5 阶段 `IDLE -> CHASE -> WINDUP(攻速缩放, 下限20ms) -> RELEASE(近战OBB/扇形, 远程CCD弹道) -> BACKSWING(CANCELABLE)`；
   Edge-to-Edge 射程 + `150` 码脱手宽容度 + 连段 `combo_index` + `reset_attack_cd`；
2. **150ms 确定性单槽位 Input Buffer + 5 标签技能并发矩阵**：
   `cast_while_moving` / `cancel_attack_windup` / `reset_attack_cd` / `can_cast_while_cc` /
   `anchor_mode("CASTER_LOCAL" | "WORLD_POINT")` —— 原生支持 Q 闪 / R 闪与位移优先级仲裁
   （`FORCED > KNOCKUP/KNOCKBACK > HERO_DASH > SOFT_PULL`）；
3. **三态确定性索敌与 10 帧均摊仇恨表**：
   英雄 A 地板 `<= 300` 码最近敌方（同距按 `entity_id` 升序）+ 空闲反击 + `H` 原地反击 + `S` 清目标；
   小怪/Boss 仇恨权重（`嘲讽 > 呼救200ms > 累计伤害 > 距离权重 > 基地保底`）+ `118%` 滞回防跳舞 +
   `entity_id % 10 == tick % 10` 10 帧均摊；迷雾/隐身脱锁；
4. **9 步原子伤害与死亡管线**：
   门禁 -> 确定性暴击(含 PRD) -> 穿透与平滑护甲 `100/(100+eff)` -> 乘区增减伤 -> 多层护盾 ->
   逻辑扣血与免死 -> 吸血与延迟反伤入队(`is_reflect=True` 零递归) -> 死亡清算(10s 助攻账本 + 0ms 小怪回池 + 原地消融) ->
   100ms 回复器 + 节流血量同步 + Dirty 属性延迟重算；
5. **位级确定性状态哈希 `compute_state_hash()`**。
"""
from __future__ import annotations

import hashlib
import math
import struct
import sys
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Any, Callable, Dict, Iterable, List, Literal, Optional, Sequence, Tuple

from core.m23_animator import (
    BLEND_CANCEL_COMBO,
    BLEND_ENTER_ACTION,
    BLEND_RETURN_IDLE,
)
from core.m25_engine_ports import (
    CombatInputPacket,
    EnginePortBundle,
    FLAG_BUFFERABLE,
    FLAG_FORCE_CANCEL,
    InputOp,
    MoveCoalescer,
    decode_sync_packet,
    encode_combat_packet_b64,
    resolve_player_slot as _ports_resolve_player_slot,
)

# =============================================================================
# 1. 全局确定性常量与枚举
# =============================================================================

L2_TICK_MS: int = 10
L2_CMD_SYNC_KEY: str = "l2:cmd"

INPUT_BUFFER_WINDOW_TICKS: int = 15       # 150ms 确定性单槽预输入窗口
ATTACK_MIN_WINDUP_MS: int = 20            # 普攻最小前摇 20ms (2 Tick)
ATTACK_LEASH_GRACE: float = 150.0         # 普攻前摇脱手宽容距离 (+150 码)
AMOVE_CLICK_RADIUS: float = 300.0         # 英雄 A 地板点击点 300 码优先索敌半径
THREAT_HYSTERESIS_RATIO: float = 1.18     # 115%~120% 滞回阈值防目标抖动
CALL_FOR_HELP_WINDOW_TICKS: int = 20      # 200ms 呼救仇恨窗口
ASSIST_WINDOW_TICKS: int = 1000           # 10s 击杀助攻账本窗口
REGEN_INTERVAL_TICKS: int = 10            # 100ms 回复周期
THREAT_AMORTIZE_MOD: int = 10             # 10 帧均摊仇恨重算模数
MIN_TENACITY_DURATION_MS: int = 300       # 韧性缩减保底 300ms
DEFAULT_ACQUIRE_RANGE: float = 600.0      # 默认警戒索敌半径

AnchorMode = Literal["CASTER_LOCAL", "WORLD_POINT"]
SkillDelivery = Literal["INSTANT", "OBB", "CONE", "CIRCLE", "PROJECTILE", "DASH", "BLINK", "SELF_BUFF"]
ShieldKind = Literal["physical", "magic", "omni"]

_HARD_CC = frozenset({"stun", "knockup", "suppress"})
_MOVE_BLOCK_CC = frozenset({"stun", "root", "knockup", "suppress"})
_CAST_BLOCK_CC = frozenset({"stun", "silence", "knockup", "suppress"})
_ATTACK_BLOCK_CC = frozenset({"stun", "disarm", "knockup", "suppress"})
_TENACITY_EXEMPT_CC = frozenset({"knockup", "suppress"})
_CLEANSEABLE_CC = frozenset({"stun", "silence", "disarm", "root", "blind", "knockup"})


class AttackPhase(str, Enum):
    IDLE = "IDLE"
    CHASE = "CHASE"
    WINDUP = "WINDUP"
    RELEASE = "RELEASE"
    BACKSWING = "BACKSWING"


class CastPhase(str, Enum):
    NONE = "NONE"
    WINDUP = "WINDUP"
    RELEASE = "RELEASE"
    BACKSWING = "BACKSWING"


class DamageKind(str, Enum):
    PHYSICAL = "physical"
    MAGIC = "magic"
    TRUE = "true"


class DisplacementPriority(IntEnum):
    SOFT_PULL = 10
    HERO_DASH = 20
    KNOCKBACK = 30
    KNOCKUP = 30
    FORCED = 40


# =============================================================================
# 2. 确定性伪随机数生成器（纯整数 Xorshift32 + 可选 PRD 暴击）
# =============================================================================

class DeterministicPRNG:
    """跨平台位级一致的纯 32 位整数 Xorshift32 确定性 PRNG。"""

    __slots__ = ("state",)

    def __init__(self, seed: int = 0x20270101) -> None:
        s = int(seed) & 0xFFFFFFFF
        self.state: int = s if s != 0 else 0x9E3779B9

    def next_u32(self) -> int:
        x = self.state & 0xFFFFFFFF
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= (x >> 17) & 0xFFFFFFFF
        x ^= (x << 5) & 0xFFFFFFFF
        self.state = x if x != 0 else 0x9E3779B9
        return self.state

    def next_float(self) -> float:
        return self.next_u32() / 4294967296.0

    def roll_chance(self, prob: float) -> bool:
        p = float(prob)
        if p <= 0.0:
            return False
        if p >= 1.0:
            return True
        return self.next_float() < p

    def roll_crit_prd(self, prob: float, miss_streak: int) -> Tuple[bool, int]:
        """确定性伪随机分布（PRD）暴击检定：连续未暴击逐步提高触发率。"""
        p = float(prob)
        if p <= 0.0:
            return (False, 0)
        if p >= 1.0:
            return (True, 0)
        # 确定性单调 C 值近似（零浮点库差异风险）
        c_val = max(0.01, min(p, p * p * 0.55 + p * 0.25))
        eff_p = min(1.0, (max(0, int(miss_streak)) + 1) * c_val)
        if self.next_float() < eff_p:
            return (True, 0)
        return (False, max(0, int(miss_streak)) + 1)


# =============================================================================
# 3. 核心数据结构（护盾 / 技能 / 预输入 / 位移 / 伤害 / 弹道 / 单位状态）
# =============================================================================

@dataclass(slots=True)
class ShieldLayer:
    """多层护盾条目（按类型盾 -> 最快过期全能盾 -> 永久盾顺序消耗）。"""

    shield_id: int
    amount: float
    kind: ShieldKind = "omni"
    expire_tick: int = -1  # -1 表示永久护盾


@dataclass(slots=True)
class DisplacementTask:
    """强制位移/英雄冲锋仲裁任务。"""

    priority: DisplacementPriority
    source_id: int
    vx_per_tick: float
    vy_per_tick: float
    remaining_ticks: int
    peak_height: float = 0.0
    total_ticks: int = 1
    elapsed_ticks: int = 0
    is_knockup: bool = False


@dataclass(slots=True)
class InputBufferSlot:
    """150ms 确定性单槽位预输入缓冲。"""

    packet: CombatInputPacket
    sender_slot: int
    expire_tick: int


@dataclass(slots=True)
class L2SkillSpec:
    """L2 技能声明（含 5 标签并发矩阵与 Q 闪 / R 闪锚点语义）。"""

    skill_id: str
    slot: int = 0
    cooldown_ms: int = 1000
    mana_cost: float = 0.0
    cast_range: float = 500.0
    startup_ms: int = 200
    backswing_ms: int = 150
    hitstop_ms: int = 0

    # 5 标签并发矩阵
    cast_while_moving: bool = False
    cancel_attack_windup: bool = True
    reset_attack_cd: bool = False
    can_cast_while_cc: bool = False
    anchor_mode: AnchorMode = "WORLD_POINT"

    # 允许在前摇期间并行瞬发（用于闪现实现 Q 闪 / R 闪，不打断当前施法）
    instant_during_windup: bool = False

    # 生效形态与效果参数
    delivery: SkillDelivery = "INSTANT"
    damage: float = 0.0
    damage_kind: DamageKind = DamageKind.MAGIC
    radius: float = 150.0
    half_len: float = 200.0
    half_wid: float = 75.0
    half_angle_rad: float = 0.65
    proj_speed: float = 2000.0
    proj_radius: float = 40.0
    proj_max_dist: float = 1200.0
    proj_pierce: bool = False
    dash_distance: float = 0.0
    dash_speed: float = 1200.0

    # 控制/解控/护盾/免死附加效果
    cleanse_cc: bool = False
    apply_cc: Optional[str] = None
    apply_cc_ms: int = 0
    apply_knockback_dist: float = 0.0
    apply_knockback_ms: int = 200
    displacement_priority: DisplacementPriority = DisplacementPriority.KNOCKBACK
    shield_amount: float = 0.0
    shield_kind: ShieldKind = "omni"
    shield_duration_ms: int = 3000
    death_immune_ms: int = 0
    anim_name: str = "spell"
    anim_idx: int = -1
    on_release: Optional[Callable[["L2CombatKernel", "L2UnitState", "_ActiveSkillCast"], None]] = None


@dataclass(slots=True)
class _ActiveSkillCast:
    spec: L2SkillSpec
    phase: CastPhase
    elapsed_ms: int
    startup_ms: int
    backswing_ms: int
    target_x: float
    target_y: float
    target_id: int
    origin_x: float
    origin_y: float
    yaw_rad: float
    released: bool = False


@dataclass(slots=True)
class DamageRequest:
    """9 步原子伤害管线输入请求。"""

    source_id: int
    target_id: int
    raw_amount: float
    kind: DamageKind = DamageKind.PHYSICAL
    is_attack: bool = False
    can_crit: bool = False
    use_prd_crit: bool = True
    is_reflect: bool = False
    true_forced: bool = False
    hitstop_ms: int = 0
    skill_id: str = ""


@dataclass(slots=True)
class DamageResult:
    """9 步原子伤害管线结构化结算结果。"""

    source_id: int
    target_id: int
    raw_amount: float
    mitigated_amount: float
    shield_absorbed: float
    hp_lost: float
    is_crit: bool = False
    blocked_reason: str = ""
    death_prevented: bool = False
    killed: bool = False
    lifesteal_healed: float = 0.0


@dataclass(frozen=True, slots=True)
class KillRecord:
    """10 秒击杀与助攻账本记录。"""

    tick: int
    victim_id: int
    killer_id: int
    assist_ids: Tuple[int, ...]


@dataclass(slots=True)
class L2Projectile:
    """确定性 CCD 弹道元数据。"""

    proj_id: int
    owner_id: int
    team_id: int
    x: float
    y: float
    prev_x: float
    prev_y: float
    vx: float
    vy: float
    radius: float
    damage: float
    damage_kind: DamageKind
    is_attack: bool
    can_crit: bool
    pierce: bool
    max_dist: float
    traveled: float = 0.0
    hitstop_ms: int = 0
    apply_cc: Optional[str] = None
    apply_cc_ms: int = 0
    hit_entities: set[int] = field(default_factory=set)
    alive: bool = True


@dataclass
class L2UnitState:
    """L2 纯确定性逻辑单位实体状态。"""

    entity_id: int
    owner_slot: int
    team_id: int
    unit_type: str = "hero"
    is_hero: bool = True
    is_poolable: bool = False
    alive: bool = True
    in_pool: bool = False

    # 空间坐标（权威逻辑值）
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw_deg: float = 0.0
    radius: float = 32.0

    # 基础属性
    base_max_hp: float = 1000.0
    base_hp_regen: float = 5.0
    base_max_mana: float = 500.0
    base_mana_regen: float = 3.0
    base_attack_damage: float = 80.0
    base_attack_speed: float = 1.0
    base_attack_range: float = 150.0
    base_move_speed: float = 340.0
    base_armor: float = 20.0
    base_magic_resist: float = 20.0
    base_crit_chance: float = 0.0
    base_crit_mult: float = 1.75
    base_lifesteal: float = 0.0
    base_tenacity: float = 0.0
    base_reflect_pct: float = 0.0
    base_armor_pen_flat: float = 0.0
    base_armor_pen_pct: float = 0.0
    base_magic_pen_flat: float = 0.0
    base_magic_pen_pct: float = 0.0
    base_damage_amp: float = 0.0
    base_damage_reduction: float = 0.0
    true_sight_radius: float = 0.0

    # Dirty 延迟重算词条与缓存终值
    bonus_stats: Dict[str, float] = field(default_factory=dict)
    stats_dirty: bool = True
    max_hp: float = 1000.0
    hp_regen: float = 5.0
    max_mana: float = 500.0
    mana_regen: float = 3.0
    attack_damage: float = 80.0
    attack_speed: float = 1.0
    attack_range: float = 150.0
    move_speed: float = 340.0
    armor: float = 20.0
    magic_resist: float = 20.0
    crit_chance: float = 0.0
    crit_mult: float = 1.75
    lifesteal: float = 0.0
    tenacity: float = 0.0
    reflect_pct: float = 0.0
    armor_pen_flat: float = 0.0
    armor_pen_pct: float = 0.0
    magic_pen_flat: float = 0.0
    magic_pen_pct: float = 0.0
    damage_amp: float = 0.0
    damage_reduction: float = 0.0

    # 当前战斗资源池
    hp: float = 1000.0
    mana: float = 500.0
    shields: List[ShieldLayer] = field(default_factory=list)
    death_immune_until_tick: int = -1
    crit_miss_streak: int = 0

    # 普攻参数与状态机
    base_windup_ms: int = 220
    base_backswing_ms: int = 380
    combo_max: int = 3
    combo_index: int = 0
    is_ranged: bool = False
    proj_speed: float = 1800.0
    proj_radius: float = 32.0
    melee_cleave_half_angle: float = 0.0  # >0 时近战附带扇形顺劈
    attack_hitstop_ms: int = 40

    attack_phase: AttackPhase = AttackPhase.IDLE
    attack_target_id: int = 0
    attack_phase_elapsed_ms: int = 0
    attack_windup_ms: int = 220
    attack_backswing_ms: int = 380
    attack_cd_ms: int = 0
    attack_cd_frac_us: int = 0

    # 移动与指令态
    move_target: Optional[Tuple[float, float]] = None
    amove_point: Optional[Tuple[float, float]] = None
    hold_position: bool = False
    auto_retaliate: bool = True
    acquire_range: float = DEFAULT_ACQUIRE_RANGE
    last_seen_target_pos: Optional[Tuple[float, float]] = None

    # 技能槽、冷却、活跃施法与 150ms 预输入槽
    skills: Dict[int, L2SkillSpec] = field(default_factory=dict)
    skill_cd_until_tick: Dict[int, int] = field(default_factory=dict)
    active_cast: Optional[_ActiveSkillCast] = None
    input_buffer: Optional[InputBufferSlot] = None

    # 控场、位移、顿帧
    cc_sources: Dict[str, Dict[str, int]] = field(default_factory=dict)
    move_disabled: bool = False
    displacement: Optional[DisplacementTask] = None
    hitstop_ticks: int = 0

    # 10 帧均摊仇恨表（小怪/Boss）
    threat_table: Dict[int, float] = field(default_factory=dict)
    taunt_target_id: int = 0
    taunt_until_tick: int = -1
    cfh_target_id: int = 0
    cfh_until_tick: int = -1
    current_threat_target_id: int = 0
    base_fallback_pos: Optional[Tuple[float, float]] = None

    # 10s 助攻伤害账本
    recent_damagers: Dict[int, int] = field(default_factory=dict)

    # 可选挂载的 m23 动画机（10ms 协同）
    animator: Optional[Any] = None

    def mark_stats_dirty(self) -> None:
        self.stats_dirty = True

    def recompute_stats_if_dirty(self) -> bool:
        if not self.stats_dirty:
            return False
        b = self.bonus_stats
        old_max_hp = self.max_hp
        self.max_hp = max(1.0, self.base_max_hp + b.get("max_hp", 0.0))
        self.hp_regen = max(0.0, self.base_hp_regen + b.get("hp_regen", 0.0))
        self.max_mana = max(0.0, self.base_max_mana + b.get("max_mana", 0.0))
        self.mana_regen = max(0.0, self.base_mana_regen + b.get("mana_regen", 0.0))
        self.attack_damage = max(0.0, self.base_attack_damage + b.get("attack_damage", 0.0))
        self.attack_speed = max(0.1, min(10.0, self.base_attack_speed + b.get("attack_speed", 0.0)))
        self.attack_range = max(32.0, self.base_attack_range + b.get("attack_range", 0.0))
        self.move_speed = max(0.0, self.base_move_speed + b.get("move_speed", 0.0))
        self.armor = self.base_armor + b.get("armor", 0.0)
        self.magic_resist = self.base_magic_resist + b.get("magic_resist", 0.0)
        self.crit_chance = max(0.0, min(1.0, self.base_crit_chance + b.get("crit_chance", 0.0)))
        self.crit_mult = max(1.0, self.base_crit_mult + b.get("crit_mult", 0.0))
        self.lifesteal = max(0.0, min(1.0, self.base_lifesteal + b.get("lifesteal", 0.0)))
        self.tenacity = max(0.0, min(0.90, self.base_tenacity + b.get("tenacity", 0.0)))
        self.reflect_pct = max(0.0, min(2.0, self.base_reflect_pct + b.get("reflect_pct", 0.0)))
        self.armor_pen_flat = max(0.0, self.base_armor_pen_flat + b.get("armor_pen_flat", 0.0))
        self.armor_pen_pct = max(0.0, min(1.0, self.base_armor_pen_pct + b.get("armor_pen_pct", 0.0)))
        self.magic_pen_flat = max(0.0, self.base_magic_pen_flat + b.get("magic_pen_flat", 0.0))
        self.magic_pen_pct = max(0.0, min(1.0, self.base_magic_pen_pct + b.get("magic_pen_pct", 0.0)))
        self.damage_amp = self.base_damage_amp + b.get("damage_amp", 0.0)
        self.damage_reduction = max(-1.0, min(0.95, self.base_damage_reduction + b.get("damage_reduction", 0.0)))
        if old_max_hp > 0.0 and self.hp > self.max_hp:
            self.hp = self.max_hp
        if self.mana > self.max_mana:
            self.mana = self.max_mana
        self.stats_dirty = False
        return True

    def total_shield(self) -> float:
        return sum(max(0.0, s.amount) for s in self.shields)

    def has_cc(self, state: str) -> bool:
        return bool(self.cc_sources.get(state))

    def is_move_blocked(self) -> bool:
        return any(self.has_cc(s) for s in _MOVE_BLOCK_CC)

    def is_cast_blocked(self, *, can_cast_while_cc: bool = False) -> bool:
        if self.has_cc("suppress"):
            return True
        if any(self.has_cc(s) for s in _CAST_BLOCK_CC):
            return not can_cast_while_cc
        return False

    def is_attack_blocked(self) -> bool:
        return any(self.has_cc(s) for s in _ATTACK_BLOCK_CC)

    def is_hard_cc(self) -> bool:
        return any(self.has_cc(s) for s in _HARD_CC)

    def is_in_cancelable_window(self) -> bool:
        if self.active_cast is not None:
            return self.active_cast.phase == CastPhase.BACKSWING
        return self.attack_phase in (AttackPhase.IDLE, AttackPhase.CHASE, AttackPhase.BACKSWING)


# =============================================================================
# 4. L2 纯确定性战斗内核（L2CombatKernel）
# =============================================================================

def _resolve_port_bundle(ports_or_adapter: Any) -> EnginePortBundle:
    if isinstance(ports_or_adapter, EnginePortBundle):
        return ports_or_adapter
    as_bundle = getattr(ports_or_adapter, "as_bundle", None)
    if callable(as_bundle):
        return as_bundle()
    return EnginePortBundle(
        spatial=ports_or_adapter.spatial,
        shell=ports_or_adapter.shell,
        anim=ports_or_adapter.anim,
        sync=ports_or_adapter.sync,
        feedback=ports_or_adapter.feedback,
    )


def _resolve_player_slot(
    sender: Any,
    *,
    player_slot_resolver: Optional[Callable[[Any], Optional[int]]] = None,
    ports: Any = None,
) -> int:
    """将任意同步 sender（0..15 槽位 / Player 对象 / 原生 JASS player 句柄如 0x100001）规范化为 0..15 槽位。

    保持 Layer 3 零顶层引擎导入；解析失败一律返回 -1，绝不把 1048577 等原生句柄直接透传为玩家槽位。
    """
    if sender is None or isinstance(sender, bool):
        return -1

    for attr in ("index", "id"):
        val = getattr(sender, attr, None)
        if val is not None and not callable(val) and isinstance(val, int) and not isinstance(val, bool):
            if 0 <= val < 16:
                return int(val)

    if isinstance(sender, int):
        if 0 <= sender < 16:
            return int(sender)

    if callable(player_slot_resolver):
        try:
            resolved = player_slot_resolver(sender)
            if isinstance(resolved, int) and not isinstance(resolved, bool) and 0 <= resolved < 16:
                return int(resolved)
        except Exception:
            pass

    if ports is not None:
        for carrier in (ports, getattr(ports, "sync", None), getattr(ports, "shell", None)):
            if carrier is None:
                continue
            fn = getattr(carrier, "resolve_player_slot", None)
            if callable(fn):
                try:
                    resolved = fn(sender)
                    if isinstance(resolved, int) and not isinstance(resolved, bool) and 0 <= resolved < 16:
                        return int(resolved)
                except Exception:
                    pass

    try:
        resolved = _ports_resolve_player_slot(sender, default=-1)
        if isinstance(resolved, int) and not isinstance(resolved, bool) and 0 <= resolved < 16:
            return int(resolved)
    except Exception:
        pass

    jass_common = sys.modules.get("jass.common")
    if jass_common is not None:
        get_pid = getattr(jass_common, "GetPlayerId", None)
        if callable(get_pid):
            try:
                pid = get_pid(sender)
                if isinstance(pid, int) and not isinstance(pid, bool) and 0 <= pid < 16:
                    return int(pid)
            except Exception:
                pass

    return -1


resolve_player_slot = _resolve_player_slot


def _quantize(v: float) -> int:
    if not math.isfinite(v):
        return 0
    return int(round(v * 1000.0))


def _enemy_team_mask(team_id: int) -> int:
    if 0 <= team_id < 32:
        return (0xFFFFFFFF ^ (1 << team_id)) & 0xFFFFFFFF
    return 0xFFFFFFFF


class L2CombatKernel:
    """100% 引擎无关的纯确定性 10ms 战斗全接管内核。"""

    def __init__(
        self,
        ports: Any,
        *,
        seed: int = 0x20270101,
        sync_key: str = L2_CMD_SYNC_KEY,
        coalesce_window_ms: int = 20,
        player_slot_resolver: Optional[Callable[[Any], Optional[int]]] = None,
    ) -> None:
        self.ports: EnginePortBundle = _resolve_port_bundle(ports)
        self.prng: DeterministicPRNG = DeterministicPRNG(seed)
        self.sync_key: str = str(sync_key)
        self.sim_tick: int = 0
        self.sim_time_ms: int = 0

        self.units: Dict[int, L2UnitState] = {}
        self.projectiles: Dict[int, L2Projectile] = {}
        self.kill_ledger: List[KillRecord] = []
        self.damage_log: List[DamageResult] = []
        self.dissolve_events: List[Tuple[int, int, float, float]] = []  # (tick, entity_id, x, y)
        self.skill_release_log: List[Tuple[int, int, str, float, float]] = []

        self._next_shield_id: int = 1
        self._next_proj_id: int = 1
        self._deferred_damage_queue: List[DamageRequest] = []
        self._pending_inputs: List[Tuple[int, CombatInputPacket]] = []
        self._coalescers: Dict[int, MoveCoalescer] = {}
        self._coalesce_window_ms: int = max(0, int(coalesce_window_ms))
        self._player_slot_resolver: Optional[Callable[[Any], Optional[int]]] = player_slot_resolver

        # 订阅统一同步端口（所有客户端在确定性 Tick 边界收到同序指令包）
        self.ports.sync.register(self.sync_key, self._on_sync_packet)

    def set_player_slot_resolver(self, resolver: Optional[Callable[[Any], Optional[int]]]) -> None:
        """注入可选玩家槽位解析器（用于将原生玩家句柄如 0x100001 映射为 0..15）。"""
        self._player_slot_resolver = resolver

    def _resolve_sender_slot(self, sender: Any) -> int:
        return _resolve_player_slot(
            sender,
            player_slot_resolver=self._player_slot_resolver,
            ports=self.ports,
        )

    # ------------------------------------------------------------------
    # 单位生命周期与对象池
    # ------------------------------------------------------------------

    def spawn_unit(
        self,
        *,
        owner_slot: int,
        team_id: int,
        x: float,
        y: float,
        yaw_deg: float = 0.0,
        unit_type: str = "hero",
        is_hero: bool = True,
        is_poolable: bool = False,
        radius: float = 32.0,
        **stat_kwargs: Any,
    ) -> L2UnitState:
        """经由 IUnitShellPort 创建单位壳并注册进确定性内核与空间网格。"""
        eid = int(self.ports.shell.create_unit(unit_type, int(owner_slot), float(x), float(y), float(yaw_deg)))
        z = float(self.ports.spatial.get_terrain_z(float(x), float(y)))
        u = L2UnitState(
            entity_id=eid,
            owner_slot=int(owner_slot),
            team_id=int(team_id),
            unit_type=str(unit_type),
            is_hero=bool(is_hero),
            is_poolable=bool(is_poolable),
            x=float(x),
            y=float(y),
            z=z,
            yaw_deg=float(yaw_deg),
            radius=float(radius),
        )
        for k, v in stat_kwargs.items():
            if hasattr(u, k):
                setattr(u, k, v)
        u.stats_dirty = True
        u.recompute_stats_if_dirty()
        if "hp" not in stat_kwargs:
            u.hp = u.max_hp
        if "mana" not in stat_kwargs:
            u.mana = u.max_mana
        self.units[eid] = u
        self._sync_spatial_entity(u)
        self.ports.shell.set_move_speed(eid, u.move_speed)
        self.ports.shell.sync_life_throttled(eid, u.hp, u.max_hp, self.sim_time_ms)
        return u

    def attach_animator(self, entity_id: int, animator: Any) -> bool:
        """为单位挂载 `core.m23_animator.Animator`，实现 10ms 同步步进与顿帧联锁。"""
        u = self.units.get(int(entity_id))
        if u is None:
            return False
        u.animator = animator
        bind_fn = getattr(animator, "bind_visual_port", None)
        if callable(bind_fn):
            bind_fn(self.ports.anim, entity_id=u.entity_id)
        return True

    def register_skill(self, entity_id: int, spec: L2SkillSpec) -> bool:
        u = self.units.get(int(entity_id))
        if u is None:
            return False
        u.skills[int(spec.slot)] = spec
        return True

    def set_stat_bonus(self, entity_id: int, stat_name: str, bonus_value: float) -> bool:
        u = self.units.get(int(entity_id))
        if u is None:
            return False
        u.bonus_stats[str(stat_name)] = float(bonus_value)
        u.mark_stats_dirty()
        return True

    def add_shield(
        self,
        entity_id: int,
        amount: float,
        *,
        kind: ShieldKind = "omni",
        duration_ms: int = 3000,
    ) -> int:
        u = self.units.get(int(entity_id))
        if u is None or not u.alive or amount <= 0.0:
            return 0
        sid = self._next_shield_id
        self._next_shield_id += 1
        exp = -1 if int(duration_ms) <= 0 else self.sim_tick + max(1, (int(duration_ms) + L2_TICK_MS - 1) // L2_TICK_MS)
        u.shields.append(ShieldLayer(shield_id=sid, amount=float(amount), kind=kind, expire_tick=exp))
        return sid

    def apply_cc(
        self,
        entity_id: int,
        state: str,
        duration_ms: int,
        *,
        source: str = "cc",
        force: bool = False,
    ) -> bool:
        """施加确定性控制状态（支持霸体拦截、多源最大剩余时长与保底 300ms 韧性，绝不调用 PauseUnit）。"""
        u = self.units.get(int(entity_id))
        if u is None or not u.alive or u.in_pool:
            return False
        key = str(state).strip().lower()
        src = str(source or "cc")
        if not force and key in ("stun", "root", "silence", "disarm", "knockup") and u.has_cc("unstoppable"):
            return False

        u.recompute_stats_if_dirty()
        raw_ms = int(duration_ms)
        if raw_ms > 0:
            if key not in _TENACITY_EXEMPT_CC and u.tenacity > 0.0:
                reduced = int(round(raw_ms * (1.0 - u.tenacity)))
                eff_ms = max(min(raw_ms, MIN_TENACITY_DURATION_MS), reduced)
            else:
                eff_ms = raw_ms
            ticks = max(1, (eff_ms + L2_TICK_MS - 1) // L2_TICK_MS)
            new_exp = self.sim_tick + ticks
        else:
            new_exp = -1

        bucket = u.cc_sources.setdefault(key, {})
        prev_exp = bucket.get(src)
        if prev_exp == -1:
            pass
        elif new_exp == -1 or prev_exp is None or new_exp > prev_exp:
            bucket[src] = new_exp

        self._sync_unit_cc_side_effects(u, newly_added_cc=key)
        return True

    def cleanse_cc(self, entity_id: int) -> List[str]:
        """解除常规控制（不解除压制 SUPPRESS）。"""
        u = self.units.get(int(entity_id))
        if u is None:
            return []
        cleared: List[str] = []
        for key in sorted(list(u.cc_sources.keys())):
            if key in _CLEANSEABLE_CC:
                u.cc_sources.pop(key, None)
                cleared.append(key)
        if cleared:
            self._sync_unit_cc_side_effects(u, newly_added_cc=None)
        return cleared

    def apply_displacement(
        self,
        entity_id: int,
        *,
        dx: float,
        dy: float,
        duration_ms: int,
        priority: DisplacementPriority,
        source_id: int = 0,
        peak_height: float = 0.0,
        is_knockup: bool = False,
    ) -> bool:
        """强制位移/冲锋仲裁：FORCED > KNOCKUP/KNOCKBACK > HERO_DASH > SOFT_PULL。"""
        u = self.units.get(int(entity_id))
        if u is None or not u.alive or u.in_pool:
            return False
        if priority < DisplacementPriority.FORCED and priority != DisplacementPriority.HERO_DASH and u.has_cc("unstoppable"):
            return False
        if u.displacement is not None and int(priority) < int(u.displacement.priority):
            return False

        ticks = max(1, (int(duration_ms) + L2_TICK_MS - 1) // L2_TICK_MS)
        u.displacement = DisplacementTask(
            priority=priority,
            source_id=int(source_id),
            vx_per_tick=float(dx) / float(ticks),
            vy_per_tick=float(dy) / float(ticks),
            remaining_ticks=ticks,
            peak_height=float(peak_height),
            total_ticks=ticks,
            elapsed_ticks=0,
            is_knockup=bool(is_knockup),
        )
        if is_knockup:
            self.apply_cc(u.entity_id, "knockup", duration_ms, source=f"knockup:{source_id}", force=(priority == DisplacementPriority.FORCED))
        return True

    def apply_taunt(self, victim_id: int, taunter_id: int, duration_ms: int) -> bool:
        u = self.units.get(int(victim_id))
        if u is None or not u.alive or u.in_pool:
            return False
        ticks = max(1, (int(duration_ms) + L2_TICK_MS - 1) // L2_TICK_MS)
        u.taunt_target_id = int(taunter_id)
        u.taunt_until_tick = self.sim_tick + ticks
        u.current_threat_target_id = int(taunter_id)
        u.attack_target_id = int(taunter_id)
        return True

    def trigger_hitstop(self, entity_id: int, duration_ms: int) -> None:
        """触发单位顿帧冻结（同步冻结战斗计时、m23 动画机与 IAnimVisualPort）。"""
        u = self.units.get(int(entity_id))
        if u is None or not u.alive or u.in_pool:
            return
        dur = max(0, int(duration_ms))
        if dur <= 0:
            return
        ticks = max(1, (dur + L2_TICK_MS - 1) // L2_TICK_MS)
        was_frozen = u.hitstop_ticks > 0
        if ticks > u.hitstop_ticks:
            u.hitstop_ticks = ticks
        if u.animator is not None and not getattr(u.animator, "is_destroyed", True):
            u.animator.hitstop(ticks * L2_TICK_MS, time_scale=0.0)
        elif not was_frozen:
            self.ports.anim.set_hitstop(u.entity_id, True)
            self.ports.anim.set_speed(u.entity_id, 0.0)

    def reset_attack_cd(self, entity_id: int) -> bool:
        """重置普攻冷却与后摇（供普攻重置技能调用）。"""
        u = self.units.get(int(entity_id))
        if u is None or not u.alive:
            return False
        u.attack_cd_ms = 0
        u.attack_cd_frac_us = 0
        if u.attack_phase == AttackPhase.BACKSWING:
            u.attack_phase = AttackPhase.IDLE
            u.attack_phase_elapsed_ms = 0
            self._set_unit_anim_idle(u, blend_sec=BLEND_CANCEL_COMBO)
        return True

    # ------------------------------------------------------------------
    # 同步指令输入与 20ms 移动合并
    # ------------------------------------------------------------------

    def _send_packet_with_slot(self, pkt: CombatInputPacket, *, sender_slot: int, priority: int) -> bool:
        try:
            return bool(self.ports.sync.send_packet(self.sync_key, pkt, priority=priority, sender_slot=int(sender_slot)))  # type: ignore[call-arg]
        except TypeError:
            return bool(self.ports.sync.send_packet(self.sync_key, pkt, priority=priority))

    def send_local_input(
        self,
        sender_slot: int,
        pkt: CombatInputPacket,
        *,
        priority: int = 0,
        use_coalescer: bool = True,
    ) -> bool:
        """本地操控输入入口：支持 20ms 移动合并与 12B/Base64 零截断同步发送。"""
        if use_coalescer and self._coalesce_window_ms > 0:
            coal = self._coalescers.get(int(sender_slot))
            if coal is None:
                coal = MoveCoalescer(window_ms=self._coalesce_window_ms)
                self._coalescers[int(sender_slot)] = coal
            ready = coal.submit(pkt, self.sim_time_ms)
            sent_any = False
            for out_pkt in ready:
                if self._send_packet_with_slot(out_pkt, sender_slot=sender_slot, priority=priority):
                    sent_any = True
            return sent_any
        return self._send_packet_with_slot(pkt, sender_slot=sender_slot, priority=priority)

    def poll_local_coalescers(self) -> int:
        """窗口到期时冲刷暂存 MOVE 指令。"""
        sent = 0
        for slot in sorted(self._coalescers.keys()):
            ready = self._coalescers[slot].poll(self.sim_time_ms)
            for out_pkt in ready:
                if self._send_packet_with_slot(out_pkt, sender_slot=slot, priority=0):
                    sent += 1
        return sent

    def flush_local_coalescers(self) -> int:
        """无条件立即冲刷全部玩家的移动合并缓存。"""
        sent = 0
        for slot in sorted(self._coalescers.keys()):
            ready = self._coalescers[slot].flush()
            for out_pkt in ready:
                if self._send_packet_with_slot(out_pkt, sender_slot=slot, priority=0):
                    sent += 1
        return sent

    def enqueue_synced_input(self, sender_slot: Any, pkt: CombatInputPacket) -> bool:
        """直接向确定性内核投递已同步指令包（支持 0..15 槽位、Player 对象与原生玩家句柄解析）。"""
        slot = self._resolve_sender_slot(sender_slot)
        if slot < 0:
            return False
        self._pending_inputs.append((slot, pkt))
        return True

    def _on_sync_packet(self, sender: Any, payload: Any) -> None:
        sender_slot = self._resolve_sender_slot(sender)
        if sender_slot < 0:
            return
        try:
            pkt = decode_sync_packet(payload)
        except Exception:
            pkt = None
        if pkt is not None:
            self._pending_inputs.append((sender_slot, pkt))

    # ------------------------------------------------------------------
    # 主 10ms 确定性步进循环（step_tick）
    # ------------------------------------------------------------------

    def step_tick(self, dt_ms: int = L2_TICK_MS) -> None:
        """推进恰好 1 个确定性 10ms 逻辑 Tick（所有遍历严格按 entity_id 升序）。"""
        step = max(1, int(dt_ms))
        begin_tick = getattr(self.ports.spatial, "begin_tick", None)
        if callable(begin_tick):
            begin_tick()
        self.sim_tick += 1
        self.sim_time_ms += step

        # 0. 刷新同步传输队列并处理本帧到达的全部指令
        self.ports.sync.flush()
        if self._pending_inputs:
            batch = self._pending_inputs
            self._pending_inputs = []
            for sender_slot, pkt in batch:
                self._dispatch_input_packet(sender_slot, pkt)

        ordered_ids = sorted(self.units.keys())
        frozen_this_tick: set[int] = set()

        # 1. Dirty 属性延迟重算 + 护盾/CC 到期清理 + 顿帧递减（N*10ms 精确冻结 N 帧）
        for eid in ordered_ids:
            u = self.units[eid]
            if not u.alive or u.in_pool:
                continue
            u.recompute_stats_if_dirty()
            self._tick_unit_shields(u)
            self._tick_unit_cc(u)
            if u.hitstop_ticks > 0:
                frozen_this_tick.add(eid)
            self._tick_unit_hitstop_and_animator(u, step)

        # 2. 尝试消费 150ms 确定性单槽位预输入缓冲
        for eid in ordered_ids:
            u = self.units[eid]
            if not u.alive or u.in_pool or eid in frozen_this_tick:
                continue
            self._try_consume_input_buffer(u)

        # 3. 推进位移仲裁、主动移动、技能状态机、普攻状态机与 10 帧均摊仇恨
        for eid in ordered_ids:
            u = self.units[eid]
            if not u.alive or u.in_pool:
                continue
            # 攻击冷却在后台持续走表（即使处于移动/非顿帧阶段，RELEASE 后独立倒计时）
            if eid not in frozen_this_tick and u.attack_cd_ms > 0:
                u.attack_cd_ms = max(0, u.attack_cd_ms - step)
            if eid in frozen_this_tick:
                continue

            if not u.is_hero and (eid % THREAT_AMORTIZE_MOD) == (self.sim_tick % THREAT_AMORTIZE_MOD):
                self._update_creep_threat_target(u)

            self._tick_displacement(u)
            self._tick_skill_cast(u, step)
            self._tick_auto_attack(u, step)
            self._tick_movement(u, step)

        # 4. 推进确定性 CCD 弹道并按 (t_hit_q16, entity_id, proj_id) 升序结算命中
        self._tick_projectiles(step)

        # 5. 结算延迟反伤队列（is_reflect=True 杜绝递归）
        self._drain_deferred_damage()

        # 6. 100ms 生命/魔法回复器与节流生命同步
        if (self.sim_tick % REGEN_INTERVAL_TICKS) == 0:
            for eid in ordered_ids:
                u = self.units[eid]
                if not u.alive or u.in_pool:
                    continue
                if u.hp < u.max_hp and u.hp_regen > 0.0:
                    u.hp = min(u.max_hp, u.hp + u.hp_regen * 0.1)
                if u.mana < u.max_mana and u.mana_regen > 0.0:
                    u.mana = min(u.max_mana, u.mana + u.mana_regen * 0.1)
                self.ports.shell.sync_life_throttled(eid, u.hp, u.max_hp, self.sim_time_ms)
                self.ports.feedback.submit_overhead_bar(
                    eid, u.hp, u.max_hp, u.total_shield(), u.mana, u.max_mana
                )

    def run_ticks(self, count: int, dt_ms: int = L2_TICK_MS) -> None:
        for _ in range(max(0, int(count))):
            self.step_tick(dt_ms)

    # ------------------------------------------------------------------
    # 指令派发与 150ms Input Buffer
    # ------------------------------------------------------------------

    def _resolve_command_targets(self, sender_slot: int, pkt: CombatInputPacket) -> List[L2UnitState]:
        # 优先按 unit_mask 选出属于 sender_slot 的存活英雄/受控单位（按 entity_id 升序映射位）
        owned = [
            u for _, u in sorted(self.units.items())
            if u.alive and not u.in_pool and u.owner_slot == sender_slot
        ]
        if not owned:
            return []
        mask = int(pkt.unit_mask)
        if mask <= 0:
            return [owned[0]]
        selected: List[L2UnitState] = []
        for idx, u in enumerate(owned):
            if idx < 16 and (mask & (1 << idx)):
                selected.append(u)
        return selected or [owned[0]]

    def _dispatch_input_packet(self, sender_slot: int, pkt: CombatInputPacket) -> None:
        targets = self._resolve_command_targets(sender_slot, pkt)
        for u in targets:
            if not self._execute_input_now(u, sender_slot, pkt):
                # 无法立即执行时，写入 150ms 确定性单槽位预输入缓冲（如处于前摇或硬控末尾）
                if pkt.op in (
                    InputOp.CAST_POINT,
                    InputOp.CAST_UNIT,
                    InputOp.CAST_SELF,
                    InputOp.ATTACK_UNIT,
                    InputOp.ATTACK_POINT,
                    InputOp.MOVE,
                ) or (pkt.flags & FLAG_BUFFERABLE):
                    u.input_buffer = InputBufferSlot(
                        packet=pkt,
                        sender_slot=sender_slot,
                        expire_tick=self.sim_tick + INPUT_BUFFER_WINDOW_TICKS,
                    )

    def _try_consume_input_buffer(self, u: L2UnitState) -> None:
        buf = u.input_buffer
        if buf is None:
            return
        if self.sim_tick > buf.expire_tick:
            u.input_buffer = None
            return
        if self._execute_input_now(u, buf.sender_slot, buf.packet):
            u.input_buffer = None

    def _execute_input_now(self, u: L2UnitState, sender_slot: int, pkt: CombatInputPacket) -> bool:
        _ = sender_slot
        op = pkt.op
        tx = float(pkt.target_x)
        ty = float(pkt.target_y)
        force_cancel = bool(pkt.flags & FLAG_FORCE_CANCEL)

        # 1. STOP / CANCEL：清目标并打断当前前摇/后摇
        if op in (InputOp.STOP, InputOp.CANCEL):
            u.move_target = None
            u.amove_point = None
            u.hold_position = False
            u.attack_target_id = 0
            u.last_seen_target_pos = None
            u.input_buffer = None
            self._cancel_attack_state(u, blend_sec=BLEND_CANCEL_COMBO)
            if u.active_cast is not None:
                self._cancel_skill_cast(u, interrupted=True)
            self.ports.shell.issue_stop(u.entity_id)
            return True

        # 2. HOLD：原地停止并开启原地反击（不追击）
        if op == InputOp.HOLD:
            u.move_target = None
            u.amove_point = None
            u.hold_position = True
            u.last_seen_target_pos = None
            if u.attack_phase == AttackPhase.CHASE:
                u.attack_phase = AttackPhase.IDLE
                u.attack_target_id = 0
            self.ports.shell.issue_stop(u.entity_id)
            return True

        # 3. 技能释放（CAST_POINT / CAST_UNIT / CAST_SELF）
        if op in (InputOp.CAST_POINT, InputOp.CAST_UNIT, InputOp.CAST_SELF):
            return self._try_start_skill(u, pkt)

        # 4. 移动指令（MOVE / SMART 空地）
        if op == InputOp.MOVE or (op == InputOp.SMART and pkt.target_idx == 0):
            if u.is_move_blocked():
                return False
            # 不可移动施法前摇锁定中不允许移动取消（待入缓冲等待后摇窗）
            if u.active_cast is not None:
                if u.active_cast.phase == CastPhase.WINDUP and not u.active_cast.spec.cast_while_moving and not force_cancel:
                    return False
                if u.active_cast.phase == CastPhase.BACKSWING:
                    self._cancel_skill_cast(u, interrupted=False, blend_sec=BLEND_CANCEL_COMBO)
            # 普攻：前摇期禁止普通右键误取消（可传 FLAG_FORCE_CANCEL 强制取消），后摇期瞬间走 A 取消！
            if u.attack_phase == AttackPhase.WINDUP:
                if force_cancel:
                    self._cancel_attack_state(u, blend_sec=BLEND_CANCEL_COMBO)
                else:
                    return False
            elif u.attack_phase == AttackPhase.BACKSWING:
                self._cancel_attack_state(u, blend_sec=BLEND_CANCEL_COMBO)

            u.hold_position = False
            u.amove_point = None
            u.attack_target_id = 0
            u.last_seen_target_pos = None
            u.move_target = (tx, ty)
            self.ports.shell.issue_move(u.entity_id, tx, ty)
            self.ports.feedback.play_click_ripple(tx, ty, "move")
            return True

        # 5. 普攻点目标（ATTACK_UNIT 或 SMART 指向敌方）
        if op == InputOp.ATTACK_UNIT or (op == InputOp.SMART and pkt.target_idx > 0):
            if u.is_attack_blocked():
                return False
            tgt = self.units.get(int(pkt.target_idx))
            if tgt is None or not tgt.alive or tgt.in_pool or tgt.team_id == u.team_id:
                return False
            if not self._is_visible_to(tgt, u):
                return False
            if u.active_cast is not None and u.active_cast.phase == CastPhase.WINDUP and not force_cancel:
                return False
            if u.active_cast is not None and u.active_cast.phase == CastPhase.BACKSWING:
                self._cancel_skill_cast(u, interrupted=False, blend_sec=BLEND_CANCEL_COMBO)

            u.hold_position = False
            u.amove_point = None
            u.move_target = None
            u.attack_target_id = tgt.entity_id
            u.last_seen_target_pos = (tgt.x, tgt.y)
            if u.attack_phase == AttackPhase.BACKSWING and u.attack_cd_ms <= 0:
                self._cancel_attack_state(u, blend_sec=BLEND_CANCEL_COMBO)
            return True

        # 6. A 地板（ATTACK_POINT）：优先锁距点击点 <= 300 码最近可见敌方，同距按 entity_id 升序
        if op == InputOp.ATTACK_POINT:
            if u.is_attack_blocked():
                return False
            if u.active_cast is not None and u.active_cast.phase == CastPhase.WINDUP and not force_cancel:
                return False
            if u.active_cast is not None and u.active_cast.phase == CastPhase.BACKSWING:
                self._cancel_skill_cast(u, interrupted=False, blend_sec=BLEND_CANCEL_COMBO)
            if u.attack_phase == AttackPhase.BACKSWING and u.attack_cd_ms <= 0:
                self._cancel_attack_state(u, blend_sec=BLEND_CANCEL_COMBO)

            u.hold_position = False
            best_near_click = self._find_nearest_visible_enemy(u, tx, ty, AMOVE_CLICK_RADIUS)
            if best_near_click is not None:
                u.amove_point = None
                u.move_target = None
                u.attack_target_id = best_near_click.entity_id
                u.last_seen_target_pos = (best_near_click.x, best_near_click.y)
            else:
                u.amove_point = (tx, ty)
                u.move_target = (tx, ty)
                u.attack_target_id = 0
                u.last_seen_target_pos = None
                self.ports.shell.issue_move(u.entity_id, tx, ty)
            self.ports.feedback.play_click_ripple(tx, ty, "attack")
            return True

        return False

    # ------------------------------------------------------------------
    # 技能系统 + 5 标签并发矩阵 + Q 闪 / R 闪锚点机制
    # ------------------------------------------------------------------

    def _try_start_skill(self, u: L2UnitState, pkt: CombatInputPacket) -> bool:
        spec = u.skills.get(int(pkt.slot_or_cmd))
        if spec is None:
            return False
        if u.is_cast_blocked(can_cast_while_cc=spec.can_cast_while_cc):
            return False
        cd_until = u.skill_cd_until_tick.get(spec.slot, 0)
        if self.sim_tick < cd_until:
            return False
        if u.mana < spec.mana_cost:
            return False

        # 特例：前摇期间允许并行瞬发（如闪现 Q 闪 / R 闪），绝不打断正在前摇的主技能！
        if u.active_cast is not None:
            if spec.instant_during_windup and u.active_cast.phase == CastPhase.WINDUP:
                return self._execute_instant_parallel_skill(u, spec, pkt)
            if u.active_cast.phase == CastPhase.WINDUP:
                return False
            # 处于后摇 CANCELABLE 窗口时允许连招抢占
            self._cancel_skill_cast(u, interrupted=False, blend_sec=BLEND_CANCEL_COMBO)

        # 普攻并发判定
        if u.attack_phase == AttackPhase.WINDUP:
            if not spec.cancel_attack_windup:
                return False
            self._cancel_attack_state(u, blend_sec=BLEND_CANCEL_COMBO)
        elif u.attack_phase == AttackPhase.BACKSWING:
            self._cancel_attack_state(u, blend_sec=BLEND_CANCEL_COMBO)

        # 扣蓝进 CD
        u.mana = max(0.0, u.mana - spec.mana_cost)
        cd_ticks = max(0, (int(spec.cooldown_ms) + L2_TICK_MS - 1) // L2_TICK_MS)
        u.skill_cd_until_tick[spec.slot] = self.sim_tick + cd_ticks

        if spec.cleanse_cc:
            self.cleanse_cc(u.entity_id)
        if spec.reset_attack_cd:
            self.reset_attack_cd(u.entity_id)

        tx, ty, tid = self._resolve_skill_aim(u, spec, pkt)
        yaw_rad = math.atan2(ty - u.y, tx - u.x) if (abs(tx - u.x) > 1e-4 or abs(ty - u.y) > 1e-4) else math.radians(u.yaw_deg)
        u.yaw_deg = math.degrees(yaw_rad)

        if not spec.cast_while_moving:
            u.move_target = None
            self.ports.shell.issue_stop(u.entity_id)

        cast = _ActiveSkillCast(
            spec=spec,
            phase=CastPhase.WINDUP if spec.startup_ms > 0 else CastPhase.RELEASE,
            elapsed_ms=0,
            startup_ms=max(0, int(spec.startup_ms)),
            backswing_ms=max(0, int(spec.backswing_ms)),
            target_x=tx,
            target_y=ty,
            target_id=tid,
            origin_x=u.x,
            origin_y=u.y,
            yaw_rad=yaw_rad,
        )
        u.active_cast = cast

        lock_mode = "managed" if spec.cast_while_moving else "soft"
        if not spec.cast_while_moving:
            self.ports.shell.set_disable_move(u.entity_id, True)
        self._play_unit_anim(
            u,
            clip_name=spec.anim_name,
            anim_idx=spec.anim_idx,
            duration_ms=max(L2_TICK_MS, cast.startup_ms + cast.backswing_ms),
            speed=1.0,
            blend_sec=BLEND_ENTER_ACTION,
            lock_mode=lock_mode,
            cancel_after=(cast.startup_ms / float(max(1, cast.startup_ms + cast.backswing_ms))),
        )

        if cast.startup_ms == 0:
            self._release_skill_cast(u, cast)
            if cast.backswing_ms == 0:
                self._finish_skill_cast(u)
        return True

    def _execute_instant_parallel_skill(self, u: L2UnitState, spec: L2SkillSpec, pkt: CombatInputPacket) -> bool:
        """前摇期并行瞬发技能（Q 闪 / R 闪核心）：瞬移后保留主技能前摇并联动 CASTER_LOCAL 锚点。"""
        u.mana = max(0.0, u.mana - spec.mana_cost)
        cd_ticks = max(0, (int(spec.cooldown_ms) + L2_TICK_MS - 1) // L2_TICK_MS)
        u.skill_cd_until_tick[spec.slot] = self.sim_tick + cd_ticks
        if spec.cleanse_cc:
            self.cleanse_cc(u.entity_id)
        if spec.reset_attack_cd:
            self.reset_attack_cd(u.entity_id)

        tx, ty, _ = self._resolve_skill_aim(u, spec, pkt)
        if spec.delivery == "BLINK" or spec.dash_distance > 0.0:
            dx = tx - u.x
            dy = ty - u.y
            dist = math.hypot(dx, dy)
            max_d = spec.dash_distance if spec.dash_distance > 0.0 else spec.cast_range
            if dist > max_d and dist > 1e-6:
                scale = max_d / dist
                dx *= scale
                dy *= scale
            res = self.ports.spatial.sweep_move(u.entity_id, u.x, u.y, dx, dy, u.radius)
            u.x, u.y = float(res[0]), float(res[1])
            u.z = float(self.ports.spatial.get_terrain_z(u.x, u.y))
            self.ports.shell.set_xy(u.entity_id, u.x, u.y)
            self._sync_spatial_entity(u)
            self.skill_release_log.append((self.sim_tick, u.entity_id, spec.skill_id, u.x, u.y))
        return True

    def _resolve_skill_aim(self, u: L2UnitState, spec: L2SkillSpec, pkt: CombatInputPacket) -> Tuple[float, float, int]:
        if pkt.op == InputOp.CAST_SELF:
            return (u.x, u.y, u.entity_id)
        if pkt.op == InputOp.CAST_UNIT and pkt.target_idx > 0:
            tgt = self.units.get(int(pkt.target_idx))
            if tgt is not None and tgt.alive and not tgt.in_pool:
                return (tgt.x, tgt.y, tgt.entity_id)
        return (float(pkt.target_x), float(pkt.target_y), int(pkt.target_idx))

    def _tick_skill_cast(self, u: L2UnitState, dt_ms: int) -> None:
        cast = u.active_cast
        if cast is None:
            return
        if u.is_cast_blocked(can_cast_while_cc=cast.spec.can_cast_while_cc):
            self._cancel_skill_cast(u, interrupted=True)
            return

        cast.elapsed_ms += dt_ms
        if cast.phase == CastPhase.WINDUP:
            if cast.elapsed_ms >= cast.startup_ms:
                self._release_skill_cast(u, cast)
                if cast.backswing_ms <= 0:
                    self._finish_skill_cast(u)
        elif cast.phase == CastPhase.BACKSWING:
            if cast.elapsed_ms >= cast.startup_ms + cast.backswing_ms:
                self._finish_skill_cast(u)

    def _release_skill_cast(self, u: L2UnitState, cast: _ActiveSkillCast) -> None:
        if cast.released:
            return
        cast.released = True
        cast.phase = CastPhase.BACKSWING
        spec = cast.spec

        # 进入 CANCELABLE 后摇取消窗：立即降级为 managed，立解禁移动
        if not u.is_move_blocked():
            self.ports.shell.set_disable_move(u.entity_id, False)
        if u.animator is not None and not getattr(u.animator, "is_destroyed", True):
            u.animator.enter_cancelable_window()

        # Q 闪 / R 闪锚点判定：CASTER_LOCAL 随施法者新位置走，WORLD_POINT 锚定原释放点
        if spec.anchor_mode == "CASTER_LOCAL":
            ox, oy = u.x, u.y
            yaw = cast.yaw_rad
            eff_tx = ox + math.cos(yaw) * spec.half_len
            eff_ty = oy + math.sin(yaw) * spec.half_len
        else:
            ox, oy = cast.origin_x, cast.origin_y
            yaw = cast.yaw_rad
            eff_tx, eff_ty = cast.target_x, cast.target_y

        self.skill_release_log.append((self.sim_tick, u.entity_id, spec.skill_id, ox, oy))

        if spec.shield_amount > 0.0:
            self.add_shield(u.entity_id, spec.shield_amount, kind=spec.shield_kind, duration_ms=spec.shield_duration_ms)
        if spec.death_immune_ms > 0:
            ticks = max(1, (spec.death_immune_ms + L2_TICK_MS - 1) // L2_TICK_MS)
            u.death_immune_until_tick = max(u.death_immune_until_tick, self.sim_tick + ticks)

        enemy_mask = _enemy_team_mask(u.team_id)
        hit_ids: List[int] = []

        if spec.delivery == "BLINK":
            dx = eff_tx - u.x
            dy = eff_ty - u.y
            dist = math.hypot(dx, dy)
            max_d = spec.dash_distance if spec.dash_distance > 0.0 else spec.cast_range
            if dist > max_d and dist > 1e-6:
                dx *= max_d / dist
                dy *= max_d / dist
            res = self.ports.spatial.sweep_move(u.entity_id, u.x, u.y, dx, dy, u.radius)
            u.x, u.y = float(res[0]), float(res[1])
            u.z = float(self.ports.spatial.get_terrain_z(u.x, u.y))
            self.ports.shell.set_xy(u.entity_id, u.x, u.y)
            self._sync_spatial_entity(u)
        elif spec.delivery == "DASH":
            dist = spec.dash_distance if spec.dash_distance > 0.0 else spec.cast_range
            dx = math.cos(yaw) * dist
            dy = math.sin(yaw) * dist
            dur_ms = max(L2_TICK_MS, int(round((dist / max(1.0, spec.dash_speed)) * 1000.0)))
            self.apply_displacement(
                u.entity_id,
                dx=dx,
                dy=dy,
                duration_ms=dur_ms,
                priority=DisplacementPriority.HERO_DASH,
                source_id=u.entity_id,
            )
        elif spec.delivery == "OBB":
            cx = ox + math.cos(yaw) * spec.half_len
            cy = oy + math.sin(yaw) * spec.half_len
            hit_ids = list(self.ports.spatial.query_obb(cx, cy, spec.half_len, spec.half_wid, yaw, enemy_mask))
        elif spec.delivery == "CONE":
            hit_ids = list(self.ports.spatial.query_cone(ox, oy, spec.radius, yaw, spec.half_angle_rad, enemy_mask))
        elif spec.delivery == "CIRCLE":
            cx, cy = (ox, oy) if spec.anchor_mode == "CASTER_LOCAL" else (eff_tx, eff_ty)
            hit_ids = list(self.ports.spatial.query_circle(cx, cy, spec.radius, enemy_mask))
        elif spec.delivery == "PROJECTILE":
            self._spawn_projectile(
                owner=u,
                x=ox,
                y=oy,
                yaw_rad=yaw,
                speed=spec.proj_speed,
                radius=spec.proj_radius,
                max_dist=spec.proj_max_dist,
                damage=spec.damage,
                damage_kind=spec.damage_kind,
                is_attack=False,
                can_crit=False,
                pierce=spec.proj_pierce,
                hitstop_ms=spec.hitstop_ms,
                apply_cc=spec.apply_cc,
                apply_cc_ms=spec.apply_cc_ms,
            )
        elif spec.delivery == "INSTANT" and cast.target_id > 0:
            hit_ids = [cast.target_id]

        hit_any = False
        for tid in hit_ids:
            tgt = self.units.get(tid)
            if tgt is None or not tgt.alive or tgt.in_pool or tgt.team_id == u.team_id:
                continue
            hit_any = True
            if spec.damage > 0.0:
                self.apply_damage(
                    DamageRequest(
                        source_id=u.entity_id,
                        target_id=tgt.entity_id,
                        raw_amount=spec.damage,
                        kind=spec.damage_kind,
                        is_attack=False,
                        can_crit=False,
                        hitstop_ms=spec.hitstop_ms,
                        skill_id=spec.skill_id,
                    )
                )
            if spec.apply_cc and spec.apply_cc_ms > 0 and tgt.alive:
                self.apply_cc(tgt.entity_id, spec.apply_cc, spec.apply_cc_ms, source=f"skill:{spec.skill_id}")
            if spec.apply_knockback_dist > 0.0 and tgt.alive:
                kdx = tgt.x - ox
                kdy = tgt.y - oy
                kdist = math.hypot(kdx, kdy)
                if kdist > 1e-6:
                    kx = (kdx / kdist) * spec.apply_knockback_dist
                    ky = (kdy / kdist) * spec.apply_knockback_dist
                else:
                    kx = math.cos(yaw) * spec.apply_knockback_dist
                    ky = math.sin(yaw) * spec.apply_knockback_dist
                self.apply_displacement(
                    tgt.entity_id,
                    dx=kx,
                    dy=ky,
                    duration_ms=spec.apply_knockback_ms,
                    priority=spec.displacement_priority,
                    source_id=u.entity_id,
                    is_knockup=(spec.apply_cc == "knockup"),
                )

        if hit_any and spec.hitstop_ms > 0:
            self.trigger_hitstop(u.entity_id, spec.hitstop_ms)

        if spec.on_release is not None:
            spec.on_release(self, u, cast)

    def _finish_skill_cast(self, u: L2UnitState) -> None:
        u.active_cast = None
        if not u.is_move_blocked():
            self.ports.shell.set_disable_move(u.entity_id, False)
        self._set_unit_anim_idle(u, blend_sec=BLEND_RETURN_IDLE)

    def _cancel_skill_cast(
        self,
        u: L2UnitState,
        *,
        interrupted: bool,
        blend_sec: float = BLEND_ENTER_ACTION,
    ) -> None:
        _ = interrupted
        u.active_cast = None
        if not u.is_move_blocked():
            self.ports.shell.set_disable_move(u.entity_id, False)
        self._set_unit_anim_idle(u, blend_sec=blend_sec)

    # ------------------------------------------------------------------
    # 10ms 自研普攻控制器（5 阶段 + 攻速余数结转 + 150 码脱手宽容度）
    # ------------------------------------------------------------------

    def _edge_attack_range(self, attacker: L2UnitState, target: L2UnitState) -> float:
        return attacker.attack_range + attacker.radius + target.radius

    def _tick_auto_attack(self, u: L2UnitState, dt_ms: int) -> None:
        # 活跃技能前摇期间不并发普攻
        if u.active_cast is not None and u.active_cast.phase == CastPhase.WINDUP:
            return
        if u.is_attack_blocked():
            if u.attack_phase in (AttackPhase.WINDUP, AttackPhase.BACKSWING):
                self._cancel_attack_state(u, blend_sec=BLEND_ENTER_ACTION)
            return

        # 若无目标，检查 A 地板警戒 / 空闲反击 / H 原地反击
        if u.attack_target_id == 0:
            if u.amove_point is not None:
                found = self._find_nearest_visible_enemy(u, u.x, u.y, u.acquire_range)
                if found is not None:
                    u.attack_target_id = found.entity_id
                    u.last_seen_target_pos = (found.x, found.y)
            elif u.hold_position:
                found = self._find_nearest_visible_enemy(u, u.x, u.y, u.attack_range + u.radius + 64.0)
                if found is not None and math.hypot(found.x - u.x, found.y - u.y) <= self._edge_attack_range(u, found):
                    u.attack_target_id = found.entity_id
                    u.last_seen_target_pos = (found.x, found.y)
            elif u.auto_retaliate and u.move_target is None and u.is_hero:
                found = self._find_nearest_visible_enemy(u, u.x, u.y, u.acquire_range)
                if found is not None:
                    u.attack_target_id = found.entity_id
                    u.last_seen_target_pos = (found.x, found.y)

        # 正在播放后摇（允许走 A 取消，或等冷却归零衔接下一刀）
        if u.attack_phase == AttackPhase.BACKSWING:
            u.attack_phase_elapsed_ms += dt_ms
            if u.attack_phase_elapsed_ms >= u.attack_backswing_ms:
                u.attack_phase = AttackPhase.IDLE
                u.attack_phase_elapsed_ms = 0
                self._set_unit_anim_idle(u, blend_sec=BLEND_RETURN_IDLE)
            elif u.attack_cd_ms > 0:
                return

        tgt = self.units.get(u.attack_target_id) if u.attack_target_id > 0 else None

        # 目标消失/死亡/进雾处理
        if tgt is None or not tgt.alive or tgt.in_pool:
            if u.attack_target_id != 0:
                u.attack_target_id = 0
                if u.attack_phase == AttackPhase.WINDUP:
                    self._cancel_attack_state(u, blend_sec=BLEND_ENTER_ACTION)
                elif u.attack_phase == AttackPhase.CHASE:
                    u.attack_phase = AttackPhase.IDLE
                if u.amove_point is not None:
                    u.move_target = u.amove_point
            return

        if not self._is_visible_to(tgt, u):
            # 目标入雾/隐身：取消前摇脱锁，并移向最后可见点（不透视追击）
            if u.attack_phase == AttackPhase.WINDUP:
                self._cancel_attack_state(u, blend_sec=BLEND_ENTER_ACTION)
            u.attack_target_id = 0
            u.attack_phase = AttackPhase.IDLE
            if u.last_seen_target_pos is not None and not u.hold_position:
                u.move_target = u.last_seen_target_pos
                self.ports.shell.issue_move(u.entity_id, u.last_seen_target_pos[0], u.last_seen_target_pos[1])
            u.last_seen_target_pos = None
            return

        u.last_seen_target_pos = (tgt.x, tgt.y)
        dist = math.hypot(tgt.x - u.x, tgt.y - u.y)
        edge_range = self._edge_attack_range(u, tgt)

        # WINDUP 阶段推进
        if u.attack_phase == AttackPhase.WINDUP:
            if dist > edge_range + ATTACK_LEASH_GRACE:
                self._cancel_attack_state(u, blend_sec=BLEND_ENTER_ACTION)
                u.attack_phase = AttackPhase.CHASE if not u.hold_position else AttackPhase.IDLE
                return
            u.yaw_deg = math.degrees(math.atan2(tgt.y - u.y, tgt.x - u.x))
            u.attack_phase_elapsed_ms += dt_ms
            if u.attack_phase_elapsed_ms >= u.attack_windup_ms:
                self._release_auto_attack(u, tgt)
            return

        # 尚未进入前摇：检查射程与冷却
        if dist <= edge_range:
            u.move_target = None
            if u.attack_cd_ms <= 0:
                self._begin_attack_windup(u, tgt)
            else:
                u.attack_phase = AttackPhase.IDLE
        else:
            if u.hold_position:
                u.attack_target_id = 0
                u.attack_phase = AttackPhase.IDLE
            elif not u.is_move_blocked():
                u.attack_phase = AttackPhase.CHASE
                u.move_target = (tgt.x, tgt.y)

    def _begin_attack_windup(self, u: L2UnitState, tgt: L2UnitState) -> None:
        spd = max(0.1, u.attack_speed)
        windup_ms = max(ATTACK_MIN_WINDUP_MS, int(round(u.base_windup_ms / spd)))
        backswing_ms = max(L2_TICK_MS, int(round(u.base_backswing_ms / spd)))
        u.attack_windup_ms = windup_ms
        u.attack_backswing_ms = backswing_ms
        u.attack_phase = AttackPhase.WINDUP
        u.attack_phase_elapsed_ms = 0
        u.yaw_deg = math.degrees(math.atan2(tgt.y - u.y, tgt.x - u.x))
        u.move_target = None
        self.ports.shell.issue_stop(u.entity_id)
        self.ports.shell.set_disable_move(u.entity_id, True)
        self._play_unit_anim(
            u,
            clip_name="attack",
            anim_idx=u.combo_index,
            duration_ms=windup_ms + backswing_ms,
            speed=spd,
            blend_sec=BLEND_ENTER_ACTION,
            lock_mode="soft",
            cancel_after=windup_ms / float(max(1, windup_ms + backswing_ms)),
        )

    def _release_auto_attack(self, u: L2UnitState, tgt: L2UnitState) -> None:
        # 独立攻击冷却在 RELEASE 帧起算（整数微秒余数结转，万帧零累积误差）
        period_us = int(round(1_000_000.0 / max(0.1, u.attack_speed)))
        total_us = period_us + u.attack_cd_frac_us
        u.attack_cd_ms = total_us // 1000
        u.attack_cd_frac_us = total_us % 1000

        # 进入 CANCELABLE 后摇取消窗：立即降级为 managed，允许右键秒走 A
        u.attack_phase = AttackPhase.BACKSWING
        u.attack_phase_elapsed_ms = 0
        if not u.is_move_blocked():
            self.ports.shell.set_disable_move(u.entity_id, False)
        if u.animator is not None and not getattr(u.animator, "is_destroyed", True):
            u.animator.enter_cancelable_window()

        yaw_rad = math.atan2(tgt.y - u.y, tgt.x - u.x)
        if u.is_ranged:
            self._spawn_projectile(
                owner=u,
                x=u.x,
                y=u.y,
                yaw_rad=yaw_rad,
                speed=u.proj_speed,
                radius=u.proj_radius,
                max_dist=max(u.attack_range + 400.0, 1000.0),
                damage=u.attack_damage,
                damage_kind=DamageKind.PHYSICAL,
                is_attack=True,
                can_crit=True,
                pierce=False,
                hitstop_ms=0,
            )
        else:
            hit_targets: List[int] = [tgt.entity_id]
            if u.melee_cleave_half_angle > 0.0:
                extra = self.ports.spatial.query_cone(
                    u.x,
                    u.y,
                    u.attack_range + u.radius,
                    yaw_rad,
                    u.melee_cleave_half_angle,
                    _enemy_team_mask(u.team_id),
                )
                for eid in extra:
                    if eid not in hit_targets:
                        hit_targets.append(eid)
            hit_any = False
            for tid in hit_targets:
                res = self.apply_damage(
                    DamageRequest(
                        source_id=u.entity_id,
                        target_id=tid,
                        raw_amount=u.attack_damage,
                        kind=DamageKind.PHYSICAL,
                        is_attack=True,
                        can_crit=True,
                        hitstop_ms=u.attack_hitstop_ms,
                    )
                )
                if res.hp_lost > 0.0 or res.shield_absorbed > 0.0:
                    hit_any = True
            if hit_any and u.attack_hitstop_ms > 0:
                self.trigger_hitstop(u.entity_id, u.attack_hitstop_ms)

        u.combo_index = (u.combo_index + 1) % max(1, u.combo_max)

    def _cancel_attack_state(self, u: L2UnitState, *, blend_sec: float = BLEND_CANCEL_COMBO) -> None:
        if u.attack_phase in (AttackPhase.WINDUP, AttackPhase.BACKSWING):
            u.attack_phase = AttackPhase.IDLE
            u.attack_phase_elapsed_ms = 0
            if not u.is_move_blocked():
                self.ports.shell.set_disable_move(u.entity_id, False)
            self._set_unit_anim_idle(u, blend_sec=blend_sec)

    # ------------------------------------------------------------------
    # 移动步进与位移仲裁
    # ------------------------------------------------------------------

    def _tick_displacement(self, u: L2UnitState) -> None:
        task = u.displacement
        if task is None:
            return
        res = self.ports.spatial.sweep_move(u.entity_id, u.x, u.y, task.vx_per_tick, task.vy_per_tick, u.radius)
        u.x, u.y = float(res[0]), float(res[1])
        task.elapsed_ticks += 1
        task.remaining_ticks -= 1
        if task.peak_height > 0.0 and task.total_ticks > 0:
            t_norm = min(1.0, task.elapsed_ticks / float(task.total_ticks))
            h = 4.0 * task.peak_height * t_norm * (1.0 - t_norm)
            self.ports.shell.set_fly_height(u.entity_id, h, 0.0)
            u.z = float(self.ports.spatial.get_terrain_z(u.x, u.y)) + h
        else:
            u.z = float(self.ports.spatial.get_terrain_z(u.x, u.y))
        self.ports.shell.set_xy(u.entity_id, u.x, u.y)
        self._sync_spatial_entity(u)
        if task.remaining_ticks <= 0 or bool(res[2]):
            if task.peak_height > 0.0:
                self.ports.shell.set_fly_height(u.entity_id, 0.0, 0.0)
            u.displacement = None

    def _tick_movement(self, u: L2UnitState, dt_ms: int) -> None:
        if u.displacement is not None or u.move_target is None or u.is_move_blocked():
            return
        if u.attack_phase == AttackPhase.WINDUP:
            return
        if u.active_cast is not None and u.active_cast.phase == CastPhase.WINDUP and not u.active_cast.spec.cast_while_moving:
            return
        if u.move_speed <= 0.0:
            return

        tx, ty = u.move_target
        dx = tx - u.x
        dy = ty - u.y
        dist = math.hypot(dx, dy)
        step_dist = u.move_speed * (float(dt_ms) / 1000.0)
        if dist <= 1e-4 or dist <= step_dist:
            mx, my = dx, dy
            arrived = True
        else:
            scale = step_dist / dist
            mx, my = dx * scale, dy * scale
            arrived = False

        if dist > 1e-4:
            u.yaw_deg = math.degrees(math.atan2(dy, dx))

        res = self.ports.spatial.sweep_move(u.entity_id, u.x, u.y, mx, my, u.radius)
        u.x, u.y = float(res[0]), float(res[1])
        u.z = float(self.ports.spatial.get_terrain_z(u.x, u.y))
        self.ports.shell.set_xy(u.entity_id, u.x, u.y)
        self._sync_spatial_entity(u)

        if arrived or bool(res[2]):
            u.move_target = None
            if u.amove_point is not None and math.hypot(u.x - u.amove_point[0], u.y - u.amove_point[1]) <= 16.0:
                u.amove_point = None

    # ------------------------------------------------------------------
    # 10 帧均摊仇恨表与迷雾可见性
    # ------------------------------------------------------------------

    def _is_visible_to(self, target: L2UnitState, viewer: L2UnitState) -> bool:
        if not target.alive or target.in_pool:
            return False
        if target.has_cc("untargetable"):
            return False
        viewer_mask = 1 << (viewer.team_id & 31)
        if target.has_cc("invisible"):
            if viewer.true_sight_radius > 0.0 and math.hypot(target.x - viewer.x, target.y - viewer.y) <= viewer.true_sight_radius:
                return True
            return bool(self.ports.shell.is_visible_to(target.entity_id, viewer_mask))
        return bool(self.ports.shell.is_visible_to(target.entity_id, viewer_mask))

    def _find_nearest_visible_enemy(
        self,
        viewer: L2UnitState,
        cx: float,
        cy: float,
        radius: float,
    ) -> Optional[L2UnitState]:
        enemy_mask = _enemy_team_mask(viewer.team_id)
        candidates = self.ports.spatial.query_circle(cx, cy, radius, enemy_mask)
        best: Optional[L2UnitState] = None
        best_key: Tuple[float, int] = (float("inf"), 0)
        for eid in candidates:
            u = self.units.get(eid)
            if u is None or not u.alive or u.in_pool or u.team_id == viewer.team_id:
                continue
            if not self._is_visible_to(u, viewer):
                continue
            dx = u.x - cx
            dy = u.y - cy
            d2 = dx * dx + dy * dy
            key = (d2, eid)
            if key < best_key:
                best_key = key
                best = u
        return best

    def _record_threat_and_cfh(self, attacker: L2UnitState, victim: L2UnitState, dmg: float) -> None:
        if attacker.team_id == victim.team_id or dmg <= 0.0:
            return
        if not victim.is_hero and victim.alive and not victim.in_pool:
            victim.threat_table[attacker.entity_id] = victim.threat_table.get(attacker.entity_id, 0.0) + dmg
            # 呼救（200ms 窗口）：通知附近同阵营非英雄友军协助
            allies = self.ports.spatial.query_circle(victim.x, victim.y, 400.0, 1 << victim.team_id)
            for aid in allies:
                ally = self.units.get(aid)
                if ally is None or ally.entity_id == victim.entity_id or ally.is_hero or not ally.alive or ally.in_pool:
                    continue
                if ally.team_id == victim.team_id:
                    ally.cfh_target_id = attacker.entity_id
                    ally.cfh_until_tick = self.sim_tick + CALL_FOR_HELP_WINDOW_TICKS

    def _update_creep_threat_target(self, u: L2UnitState) -> None:
        """小怪/Boss 10 帧均摊仇恨权重评估（嘲讽 > 呼救200ms > 累计伤害 > 距离权重 > 基地保底 + 118% 滞回）。"""
        # 1. 嘲讽最高优先级
        if u.taunt_target_id > 0 and self.sim_tick <= u.taunt_until_tick:
            taunter = self.units.get(u.taunt_target_id)
            if taunter is not None and self._is_visible_to(taunter, u):
                u.current_threat_target_id = taunter.entity_id
                u.attack_target_id = taunter.entity_id
                return
            u.taunt_target_id = 0

        # 2. 呼救 200ms 次高优先级
        if u.cfh_target_id > 0 and self.sim_tick <= u.cfh_until_tick:
            cfh = self.units.get(u.cfh_target_id)
            if cfh is not None and self._is_visible_to(cfh, u):
                u.current_threat_target_id = cfh.entity_id
                u.attack_target_id = cfh.entity_id
                return
            u.cfh_target_id = 0

        # 3. 累计伤害 + 距离权重打分（118% 滞回阈值防目标抖动）
        enemy_mask = _enemy_team_mask(u.team_id)
        nearby = self.ports.spatial.query_circle(u.x, u.y, u.acquire_range, enemy_mask)
        candidate_ids = sorted(set(nearby) | set(u.threat_table.keys()))

        scores: Dict[int, float] = {}
        for eid in candidate_ids:
            cand = self.units.get(eid)
            if cand is None or cand.team_id == u.team_id or not self._is_visible_to(cand, u):
                u.threat_table.pop(eid, None)
                continue
            dist = math.hypot(cand.x - u.x, cand.y - u.y)
            dmg_score = u.threat_table.get(eid, 0.0)
            dist_score = max(0.0, (u.acquire_range - dist) * 0.25)
            scores[eid] = dmg_score + dist_score

        if not scores:
            u.current_threat_target_id = 0
            u.attack_target_id = 0
            if u.base_fallback_pos is not None:
                u.move_target = u.base_fallback_pos
            return

        # 严格确定性选最大分（同分按 entity_id 升序）
        best_id = min(scores.keys(), key=lambda eid: (-scores[eid], eid))
        best_score = scores[best_id]
        cur_id = u.current_threat_target_id
        if cur_id in scores and cur_id != best_id:
            if best_score < scores[cur_id] * THREAT_HYSTERESIS_RATIO:
                best_id = cur_id

        u.current_threat_target_id = best_id
        u.attack_target_id = best_id

    # ------------------------------------------------------------------
    # 确定性 CCD 弹道
    # ------------------------------------------------------------------

    def _spawn_projectile(
        self,
        *,
        owner: L2UnitState,
        x: float,
        y: float,
        yaw_rad: float,
        speed: float,
        radius: float,
        max_dist: float,
        damage: float,
        damage_kind: DamageKind,
        is_attack: bool,
        can_crit: bool,
        pierce: bool,
        hitstop_ms: int = 0,
        apply_cc: Optional[str] = None,
        apply_cc_ms: int = 0,
    ) -> L2Projectile:
        vx = math.cos(yaw_rad) * float(speed)
        vy = math.sin(yaw_rad) * float(speed)
        spawn_fn = getattr(self.ports.spatial, "spawn_projectile", None)
        if callable(spawn_fn):
            pid = int(
                spawn_fn(
                    owner_id=owner.entity_id,
                    x=float(x),
                    y=float(y),
                    vx=vx,
                    vy=vy,
                    radius=float(radius),
                    team_mask=_enemy_team_mask(owner.team_id),
                    max_range=float(max_dist),
                    pierce=(999 if pierce else 0),
                )
            )
            if pid >= self._next_proj_id:
                self._next_proj_id = pid + 1
        else:
            pid = self._next_proj_id
            self._next_proj_id += 1

        proj = L2Projectile(
            proj_id=pid,
            owner_id=owner.entity_id,
            team_id=owner.team_id,
            x=float(x),
            y=float(y),
            prev_x=float(x),
            prev_y=float(y),
            vx=vx,
            vy=vy,
            radius=float(radius),
            damage=float(damage),
            damage_kind=damage_kind,
            is_attack=bool(is_attack),
            can_crit=bool(can_crit),
            pierce=bool(pierce),
            max_dist=float(max_dist),
            hitstop_ms=int(hitstop_ms),
            apply_cc=apply_cc,
            apply_cc_ms=int(apply_cc_ms),
        )
        self.projectiles[pid] = proj
        return proj

    def _tick_projectiles(self, dt_ms: int) -> None:
        if not self.projectiles:
            return
        hits = self.ports.spatial.step_projectiles_ccd(dt_ms)
        # 严格按 (t_hit_q16, entity_id, proj_id) 升序结算，保证多端位级一致
        ordered_hits = sorted(hits, key=lambda h: (int(h.t_hit_q16), int(h.entity_id), int(h.proj_id)))
        for h in ordered_hits:
            proj = self.projectiles.get(int(h.proj_id))
            if proj is None or not proj.alive:
                continue
            tid = int(h.entity_id)
            if tid == proj.owner_id or tid in proj.hit_entities:
                continue
            tgt = self.units.get(tid)
            if tgt is None or not tgt.alive or tgt.in_pool or tgt.team_id == proj.team_id:
                continue
            proj.hit_entities.add(tid)
            self.apply_damage(
                DamageRequest(
                    source_id=proj.owner_id,
                    target_id=tid,
                    raw_amount=proj.damage,
                    kind=proj.damage_kind,
                    is_attack=proj.is_attack,
                    can_crit=proj.can_crit,
                    hitstop_ms=proj.hitstop_ms,
                )
            )
            if proj.apply_cc and proj.apply_cc_ms > 0 and tgt.alive:
                self.apply_cc(tid, proj.apply_cc, proj.apply_cc_ms, source=f"proj:{proj.proj_id}")
            if not proj.pierce:
                proj.alive = False
                self._remove_spatial_projectile(proj.proj_id)

        dt_s = float(dt_ms) / 1000.0
        for pid in sorted(list(self.projectiles.keys())):
            proj = self.projectiles[pid]
            if not proj.alive:
                self.projectiles.pop(pid, None)
                continue
            proj.prev_x, proj.prev_y = proj.x, proj.y
            step_x = proj.vx * dt_s
            step_y = proj.vy * dt_s
            proj.x += step_x
            proj.y += step_y
            proj.traveled += math.hypot(step_x, step_y)
            if proj.traveled >= proj.max_dist:
                proj.alive = False
                self._remove_spatial_projectile(pid)
                self.projectiles.pop(pid, None)

    # ------------------------------------------------------------------
    # 9 步原子伤害与死亡管线
    # ------------------------------------------------------------------

    def apply_damage(self, req: DamageRequest) -> DamageResult:
        """执行 9 步原子伤害管线：门禁 -> 暴击 -> 穿透护甲 -> 乘区 -> 多层护盾 -> 扣血免死 -> 吸血反伤 -> 死亡清算 -> 血量同步。"""
        tgt = self.units.get(req.target_id)
        src = self.units.get(req.source_id)
        res = DamageResult(
            source_id=req.source_id,
            target_id=req.target_id,
            raw_amount=max(0.0, float(req.raw_amount)),
            mitigated_amount=0.0,
            shield_absorbed=0.0,
            hp_lost=0.0,
        )

        # ① 门禁：存活 / 回池 / 无敌 / 魔免 / 致盲
        if tgt is None or not tgt.alive or tgt.in_pool:
            res.blocked_reason = "dead_or_pooled"
            return res
        if res.raw_amount <= 0.0:
            res.blocked_reason = "zero_damage"
            return res
        if not req.true_forced and tgt.has_cc("invulnerable"):
            res.blocked_reason = "invulnerable"
            return res
        if req.kind == DamageKind.MAGIC and not req.true_forced and tgt.has_cc("spell_immune"):
            res.blocked_reason = "spell_immune"
            return res
        if req.is_attack and src is not None and src.has_cc("blind"):
            res.blocked_reason = "blind_miss"
            return res

        tgt.recompute_stats_if_dirty()
        if src is not None:
            src.recompute_stats_if_dirty()

        dmg = res.raw_amount

        # ② 确定性暴击（注入确定性 PRNG + 可选 PRD）
        if req.can_crit and src is not None and src.crit_chance > 0.0:
            if req.use_prd_crit:
                is_crit, new_streak = self.prng.roll_crit_prd(src.crit_chance, src.crit_miss_streak)
                src.crit_miss_streak = new_streak
            else:
                is_crit = self.prng.roll_chance(src.crit_chance)
            if is_crit:
                res.is_crit = True
                dmg *= src.crit_mult

        # ③ 穿透与平滑护甲/魔抗减伤 100 / (100 + eff_resist)
        if req.kind == DamageKind.PHYSICAL:
            pct_pen = src.armor_pen_pct if src is not None else 0.0
            flat_pen = src.armor_pen_flat if src is not None else 0.0
            eff_res = max(-50.0, tgt.armor * (1.0 - pct_pen) - flat_pen)
            mult = (100.0 / (100.0 + eff_res)) if eff_res >= 0.0 else (2.0 - 100.0 / (100.0 - eff_res))
            dmg *= mult
        elif req.kind == DamageKind.MAGIC:
            pct_pen = src.magic_pen_pct if src is not None else 0.0
            flat_pen = src.magic_pen_flat if src is not None else 0.0
            eff_res = max(-50.0, tgt.magic_resist * (1.0 - pct_pen) - flat_pen)
            mult = (100.0 / (100.0 + eff_res)) if eff_res >= 0.0 else (2.0 - 100.0 / (100.0 - eff_res))
            dmg *= mult

        # ④ 乘区增减伤
        amp = src.damage_amp if src is not None else 0.0
        dmg = max(0.0, dmg * (1.0 + amp) * max(0.0, 1.0 - tgt.damage_reduction))
        res.mitigated_amount = dmg

        # ⑤ 多层护盾消耗（对应属性盾 -> 最快过期全能盾 -> 永久盾）
        remaining = dmg
        if remaining > 0.0 and tgt.shields:
            def _shield_order(s: ShieldLayer) -> Tuple[int, int, int]:
                # 0: 匹配属性盾(非永久->永久), 1: 全能限时盾, 2: 全能永久盾, 3: 不匹配跳过
                if s.kind == req.kind.value:
                    grp = 0
                elif s.kind == "omni":
                    grp = 1 if s.expire_tick >= 0 else 2
                else:
                    grp = 3
                exp_key = s.expire_tick if s.expire_tick >= 0 else 0x7FFFFFFF
                return (grp, exp_key, s.shield_id)

            for s in sorted(tgt.shields, key=_shield_order):
                if remaining <= 0.0:
                    break
                if s.kind != "omni" and s.kind != req.kind.value:
                    continue
                if s.amount <= 0.0:
                    continue
                take = min(s.amount, remaining)
                s.amount -= take
                remaining -= take
                res.shield_absorbed += take
            tgt.shields = [s for s in tgt.shields if s.amount > 1e-6]

        # ⑥ 逻辑扣血与免死拦截
        if remaining > 0.0:
            new_hp = tgt.hp - remaining
            if new_hp <= 0.0 and self.sim_tick <= tgt.death_immune_until_tick and not req.true_forced:
                res.hp_lost = max(0.0, tgt.hp - 1.0)
                tgt.hp = 1.0
                res.death_prevented = True
            else:
                res.hp_lost = min(tgt.hp, remaining)
                tgt.hp = max(0.0, new_hp)

        # 记录助攻账本与仇恨
        if src is not None and (res.hp_lost > 0.0 or res.shield_absorbed > 0.0):
            tgt.recent_damagers[src.entity_id] = self.sim_tick
            self._record_threat_and_cfh(src, tgt, res.hp_lost + res.shield_absorbed)

        # ⑦ 吸血与延迟反伤入队（is_reflect=True 杜绝无限递归）
        if src is not None and src.alive and not src.in_pool:
            if req.is_attack and res.hp_lost > 0.0 and src.lifesteal > 0.0:
                heal = res.hp_lost * src.lifesteal
                before = src.hp
                src.hp = min(src.max_hp, src.hp + heal)
                res.lifesteal_healed = src.hp - before
            if not req.is_reflect and tgt.reflect_pct > 0.0 and res.mitigated_amount > 0.0 and src.entity_id != tgt.entity_id:
                self._deferred_damage_queue.append(
                    DamageRequest(
                        source_id=tgt.entity_id,
                        target_id=src.entity_id,
                        raw_amount=res.mitigated_amount * tgt.reflect_pct,
                        kind=DamageKind.MAGIC,
                        is_attack=False,
                        can_crit=False,
                        is_reflect=True,
                    )
                )

        # ⑧ 死亡清算（10s 击杀助攻账本 + 当帧剔除网格/仇恨/锁表 + 0ms 小怪回池）
        if tgt.hp <= 0.0 and tgt.alive:
            res.killed = True
            self._settle_unit_death(tgt, killer_id=req.source_id)
        else:
            # ⑨ 节流生命同步
            self.ports.shell.sync_life_throttled(tgt.entity_id, tgt.hp, tgt.max_hp, self.sim_time_ms)

        self.damage_log.append(res)
        return res

    def flush_deferred_damage(self) -> int:
        """显式冲刷当前待结算延迟反伤队列（返回结算条数）。"""
        count = len(self._deferred_damage_queue)
        self._drain_deferred_damage()
        return count

    def _drain_deferred_damage(self) -> None:
        if not self._deferred_damage_queue:
            return
        pending = self._deferred_damage_queue
        self._deferred_damage_queue = []
        for req in pending:
            self.apply_damage(req)

    def _settle_unit_death(self, victim: L2UnitState, *, killer_id: int) -> None:
        victim.alive = False
        victim.hp = 0.0
        victim.active_cast = None
        victim.attack_phase = AttackPhase.IDLE
        victim.attack_target_id = 0
        victim.move_target = None
        victim.displacement = None
        victim.input_buffer = None
        victim.cc_sources.clear()
        victim.shields.clear()
        victim.hitstop_ticks = 0

        # 10 秒助攻账本（按 entity_id 升序）
        cutoff = self.sim_tick - ASSIST_WINDOW_TICKS
        assists = tuple(
            sorted(
                aid for aid, hit_tick in victim.recent_damagers.items()
                if aid != killer_id and hit_tick >= cutoff
            )
        )
        self.kill_ledger.append(
            KillRecord(tick=self.sim_tick, victim_id=victim.entity_id, killer_id=int(killer_id), assist_ids=assists)
        )

        # 当帧剔除空间网格、所有仇恨表与锁表
        self._remove_spatial_entity(victim.entity_id)
        for other in self.units.values():
            other.threat_table.pop(victim.entity_id, None)
            if other.current_threat_target_id == victim.entity_id:
                other.current_threat_target_id = 0
            if other.taunt_target_id == victim.entity_id:
                other.taunt_target_id = 0
            if other.cfh_target_id == victim.entity_id:
                other.cfh_target_id = 0
            if other.attack_target_id == victim.entity_id:
                other.attack_target_id = 0
                if other.attack_phase == AttackPhase.WINDUP:
                    self._cancel_attack_state(other, blend_sec=BLEND_ENTER_ACTION)

        # 小怪/可复用池单位：0ms 即刻回池 + 原地视觉消融事件
        if victim.is_poolable:
            victim.in_pool = True
            self.dissolve_events.append((self.sim_tick, victim.entity_id, victim.x, victim.y))
            if victim.animator is not None and not getattr(victim.animator, "is_destroyed", True):
                victim.animator.reset_for_pool(entity_id=victim.entity_id)
            self.ports.anim.clear_unit_visual_state(victim.entity_id)
            self.ports.shell.recycle_unit(victim.entity_id)
            self.ports.feedback.show_floating_text(victim.x, victim.y, "dissolve", "death_dissolve")
        else:
            self.ports.shell.sync_life_throttled(victim.entity_id, 0.0, victim.max_hp, self.sim_time_ms)
            self.ports.anim.play_anim(victim.entity_id, "death", -1, 1.0, BLEND_ENTER_ACTION, "managed")

    # ------------------------------------------------------------------
    # 辅助：CC / 护盾 / 动画机 / 空间同步
    # ------------------------------------------------------------------

    def _tick_unit_shields(self, u: L2UnitState) -> None:
        if not u.shields:
            return
        u.shields = [s for s in u.shields if s.amount > 1e-6 and (s.expire_tick < 0 or self.sim_tick < s.expire_tick)]

    def _tick_unit_cc(self, u: L2UnitState) -> None:
        if not u.cc_sources:
            return
        changed = False
        for key in list(u.cc_sources.keys()):
            bucket = u.cc_sources[key]
            for src in list(bucket.keys()):
                exp = bucket[src]
                if exp >= 0 and self.sim_tick >= exp:
                    bucket.pop(src, None)
                    changed = True
            if not bucket:
                u.cc_sources.pop(key, None)
                changed = True
        if changed:
            self._sync_unit_cc_side_effects(u, newly_added_cc=None)

    def _sync_unit_cc_side_effects(self, u: L2UnitState, *, newly_added_cc: Optional[str]) -> None:
        should_disable = u.is_move_blocked()
        if should_disable != u.move_disabled:
            u.move_disabled = should_disable
            self.ports.shell.set_disable_move(u.entity_id, should_disable)
            if should_disable:
                self.ports.shell.issue_stop(u.entity_id)

        if newly_added_cc in _HARD_CC or newly_added_cc == "silence":
            if u.attack_phase == AttackPhase.WINDUP:
                self._cancel_attack_state(u, blend_sec=BLEND_ENTER_ACTION)
            if u.active_cast is not None and not u.active_cast.spec.can_cast_while_cc:
                self._cancel_skill_cast(u, interrupted=True)

        if u.animator is not None and not getattr(u.animator, "is_destroyed", True):
            u.animator.set_bool("is_stunned", u.is_hard_cc())
            u.animator.update(0)

    def _tick_unit_hitstop_and_animator(self, u: L2UnitState, dt_ms: int) -> None:
        if u.hitstop_ticks > 0:
            u.hitstop_ticks -= 1
            if u.animator is not None and not getattr(u.animator, "is_destroyed", True):
                u.animator.update(dt_ms)
            elif u.hitstop_ticks == 0:
                self.ports.anim.set_hitstop(u.entity_id, False)
                self.ports.anim.set_speed(u.entity_id, 1.0)
        else:
            if u.animator is not None and not getattr(u.animator, "is_destroyed", True):
                u.animator.update(dt_ms)

    def _play_unit_anim(
        self,
        u: L2UnitState,
        *,
        clip_name: str,
        anim_idx: int,
        duration_ms: int,
        speed: float,
        blend_sec: float,
        lock_mode: str,
        cancel_after: float,
    ) -> None:
        if u.animator is not None and not getattr(u.animator, "is_destroyed", True):
            from core.m23_animator import AnimClip

            u.animator.play_oneshot(
                AnimClip(
                    name=clip_name,
                    index=(anim_idx if anim_idx >= 0 else None),
                    duration_ms=max(L2_TICK_MS, int(duration_ms)),
                    loop=False,
                    speed=float(speed),
                    blend_time=float(blend_sec),
                ),
                priority=30,
                cancel_after=max(0.0, min(1.0, float(cancel_after))),
                lock_mode=lock_mode,  # type: ignore[arg-type]
                force=True,
            )
        else:
            self.ports.anim.play_anim(u.entity_id, clip_name, anim_idx, float(speed), float(blend_sec), lock_mode)

    def _set_unit_anim_idle(self, u: L2UnitState, *, blend_sec: float = BLEND_RETURN_IDLE) -> None:
        if u.animator is not None and not getattr(u.animator, "is_destroyed", True):
            u.animator.return_to_base(force=True, blend_time=blend_sec)
        else:
            self.ports.anim.return_to_base(u.entity_id, True, float(blend_sec))

    def _sync_spatial_entity(self, u: L2UnitState) -> None:
        upsert = getattr(self.ports.spatial, "upsert_entity", None)
        if callable(upsert):
            upsert(
                u.entity_id,
                u.x,
                u.y,
                z=u.z,
                radius=u.radius,
                team_mask=(1 << (u.team_id & 31)),
                yaw_deg=u.yaw_deg,
                unit_type=u.unit_type,
                owner_slot=u.owner_slot,
            )

    def _remove_spatial_entity(self, entity_id: int) -> None:
        rem = getattr(self.ports.spatial, "remove_entity", None)
        if callable(rem):
            rem(int(entity_id))

    def _remove_spatial_projectile(self, proj_id: int) -> None:
        rem = getattr(self.ports.spatial, "remove_projectile", None)
        if callable(rem):
            rem(int(proj_id))

    # ------------------------------------------------------------------
    # 位级确定性状态哈希（用于双机多千帧对拍与 50 帧 Desync 哨兵）
    # ------------------------------------------------------------------

    def compute_state_hash(self) -> str:
        """对全量战斗权威状态计算确定性 SHA-256 摘要（零浮点格式噪声、零遍历顺序依赖）。"""
        h = hashlib.sha256()
        h.update(struct.pack("<QQI", self.sim_tick, self.sim_time_ms, self.prng.state & 0xFFFFFFFF))

        for eid in sorted(self.units.keys()):
            u = self.units[eid]
            h.update(
                struct.pack(
                    "<iBBqqqqqqqqiihhH",
                    u.entity_id,
                    1 if u.alive else 0,
                    1 if u.in_pool else 0,
                    _quantize(u.x),
                    _quantize(u.y),
                    _quantize(u.z),
                    _quantize(u.yaw_deg),
                    _quantize(u.hp),
                    _quantize(u.max_hp),
                    _quantize(u.mana),
                    _quantize(u.total_shield()),
                    u.attack_cd_ms,
                    u.attack_cd_frac_us,
                    u.combo_index,
                    u.hitstop_ticks,
                    len(u.cc_sources),
                )
            )
            h.update(u.attack_phase.value.encode("ascii"))
            h.update(struct.pack("<ii", u.attack_target_id, u.current_threat_target_id))
            if u.active_cast is not None:
                c = u.active_cast
                h.update(
                    struct.pack(
                        "<Biqq",
                        1,
                        c.elapsed_ms,
                        _quantize(c.origin_x),
                        _quantize(c.origin_y),
                    )
                )
                h.update(c.spec.skill_id.encode("utf-8"))
                h.update(c.phase.value.encode("ascii"))
            else:
                h.update(b"\x00")
            if u.input_buffer is not None:
                h.update(struct.pack("<Bi", 1, u.input_buffer.expire_tick))
                h.update(encode_combat_packet_b64(u.input_buffer.packet).encode("ascii"))
            else:
                h.update(b"\x00")
            for cck in sorted(u.cc_sources.keys()):
                h.update(cck.encode("ascii"))
                for src_k in sorted(u.cc_sources[cck].keys()):
                    h.update(src_k.encode("utf-8"))
                    h.update(struct.pack("<i", u.cc_sources[cck][src_k]))

        for pid in sorted(self.projectiles.keys()):
            p = self.projectiles[pid]
            h.update(
                struct.pack(
                    "<iBqqqq",
                    p.proj_id,
                    1 if p.alive else 0,
                    _quantize(p.x),
                    _quantize(p.y),
                    _quantize(p.traveled),
                    _quantize(p.damage),
                )
            )

        h.update(struct.pack("<I", len(self.kill_ledger)))
        for kr in self.kill_ledger:
            h.update(struct.pack("<iiiI", kr.tick, kr.victim_id, kr.killer_id, len(kr.assist_ids)))
            for aid in kr.assist_ids:
                h.update(struct.pack("<i", aid))

        return h.hexdigest()


__all__ = [
    "AMOVE_CLICK_RADIUS",
    "ASSIST_WINDOW_TICKS",
    "ATTACK_LEASH_GRACE",
    "ATTACK_MIN_WINDUP_MS",
    "AnchorMode",
    "AttackPhase",
    "CALL_FOR_HELP_WINDOW_TICKS",
    "CastPhase",
    "DEFAULT_ACQUIRE_RANGE",
    "DamageKind",
    "DamageRequest",
    "DamageResult",
    "DeterministicPRNG",
    "DisplacementPriority",
    "DisplacementTask",
    "INPUT_BUFFER_WINDOW_TICKS",
    "InputBufferSlot",
    "KillRecord",
    "L2CombatKernel",
    "L2Projectile",
    "L2SkillSpec",
    "L2UnitState",
    "L2_CMD_SYNC_KEY",
    "L2_TICK_MS",
    "MIN_TENACITY_DURATION_MS",
    "REGEN_INTERVAL_TICKS",
    "ShieldKind",
    "ShieldLayer",
    "SkillDelivery",
    "THREAT_AMORTIZE_MOD",
    "THREAT_HYSTERESIS_RATIO",
    "_resolve_player_slot",
    "resolve_player_slot",
]
