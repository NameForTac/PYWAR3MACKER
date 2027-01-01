# -*- coding: utf-8 -*-
"""
combat/c12_state.py — 单位控制状态（CC）与通用标签（Tag）引擎（F8 无 PauseUnit 升级版）

设计要点（零异步、引用计数防误解、完全废除 STUN -> PauseUnit）：
1. 内置标准控制状态 `UnitState`（眩晕/沉默/缴械/定身/击飞/压制/致盲/无敌/魔免/霸体/隐身/不可选中）；
2. 每个状态按 `source` 独立引用计数，并维护精确到期时钟：叠加多个控场源时，先结束的控制源
   绝不误解后结束的控制，且 `remaining_ms(state)` 始终返回各活跃来源的最大剩余时长；
3. 支持韧性（Tenacity）缩减控制时长：常规控制按 `max(300ms, duration * (1 - tenacity))` 保底
   （若原始时长低于 300ms 则不拉长），击飞（KNOCKUP）与压制（SUPPRESS）免疫韧性缩减；
4. F8 关键修复：彻底废除 `STUN -> PauseUnit`！禁移动统一经由可插拔回调 / `IUnitShellPort` /
   后端 `set_unit_move_disabled` 执行，同时通知中断活跃普攻与施法，并同步动画机受控态；
   放行标有 `can_cast_while_cc=True` 的解控技，以及硬控末尾 `150ms` 确定性预输入窗口；
5. 提供纯只读 `StateManager.get_readonly(unit)` 供 UI/Tooltip 查询，零副作用。
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple, Union

from core.m01_backend import get_backend
from core.m01_platform import cj, in_war3, japi_call
from core.m02_event import bus
from core.m05_timer import FrameTimer, clock as game_clock_ms, wait as timer_wait


class UnitState(str, Enum):
    STUN = "stun"                   # 眩晕：禁移动/禁施法/禁攻击（通过禁移动+打断实现，绝不暂停单位）
    SILENCE = "silence"             # 沉默：禁施法
    DISARM = "disarm"               # 缴械：禁普攻
    ROOT = "root"                   # 定身：禁移动（可施法/攻击）
    KNOCKUP = "knockup"             # 击飞：强控，不受韧性缩减
    SUPPRESS = "suppress"           # 压制：最高级强控，不受韧性缩减，常规解控不可解除
    BLIND = "blind"                 # 致盲：普攻落空
    INVULNERABLE = "invulnerable"   # 无敌：免疫一切非强制伤害
    SPELL_IMMUNE = "spell_immune"   # 魔免：免疫法术伤害
    UNSTOPPABLE = "unstoppable"     # 霸体：免疫强制位移与常规控制（除 force=True）
    INVISIBLE = "invisible"         # 隐身：不可被常规索敌
    UNTARGETABLE = "untargetable"   # 不可选中：技能/弹道不可指向


StateLike = Union[UnitState, str]
DisableMoveFn = Callable[[Any, bool], None]
InterruptFn = Callable[[Any, str], None]
TenacityProviderFn = Callable[[Any], float]

HARD_CC_STATES: FrozenSet[str] = frozenset(
    {UnitState.STUN.value, UnitState.KNOCKUP.value, UnitState.SUPPRESS.value}
)
MOVE_BLOCKING_STATES: FrozenSet[str] = frozenset(
    {UnitState.STUN.value, UnitState.ROOT.value, UnitState.KNOCKUP.value, UnitState.SUPPRESS.value}
)
CAST_BLOCKING_STATES: FrozenSet[str] = frozenset(
    {UnitState.STUN.value, UnitState.SILENCE.value, UnitState.KNOCKUP.value, UnitState.SUPPRESS.value}
)
ATTACK_BLOCKING_STATES: FrozenSet[str] = frozenset(
    {UnitState.STUN.value, UnitState.DISARM.value, UnitState.KNOCKUP.value, UnitState.SUPPRESS.value}
)
UNSTOPPABLE_BLOCKED_STATES: FrozenSet[str] = frozenset(
    {
        UnitState.STUN.value,
        UnitState.ROOT.value,
        UnitState.SILENCE.value,
        UnitState.DISARM.value,
        UnitState.KNOCKUP.value,
    }
)
TENACITY_AFFECTED_STATES: FrozenSet[str] = frozenset(
    {
        UnitState.STUN.value,
        UnitState.ROOT.value,
        UnitState.SILENCE.value,
        UnitState.DISARM.value,
        UnitState.BLIND.value,
    }
)
TENACITY_EXEMPT_STATES: FrozenSet[str] = frozenset(
    {UnitState.KNOCKUP.value, UnitState.SUPPRESS.value}
)
CLEANSEABLE_CC_STATES: FrozenSet[str] = frozenset(
    {
        UnitState.STUN.value,
        UnitState.SILENCE.value,
        UnitState.DISARM.value,
        UnitState.ROOT.value,
        UnitState.BLIND.value,
        UnitState.KNOCKUP.value,
    }
)

MIN_TENACITY_DURATION_MS: int = 300
DEFAULT_PRE_INPUT_WINDOW_MS: int = 150

# 全局可选插拔端口与回调（保持零引擎强耦合）
_DEFAULT_SHELL_PORT: Any = None
_DEFAULT_DISABLE_MOVE_HANDLER: Optional[DisableMoveFn] = None
_DEFAULT_INTERRUPT_HANDLER: Optional[InterruptFn] = None


def set_default_shell_port(port: Any) -> None:
    """设置全局默认单位壳端口（需兼容 `IUnitShellPort.set_disable_move`）。"""
    global _DEFAULT_SHELL_PORT
    _DEFAULT_SHELL_PORT = port


def set_default_disable_move_handler(fn: Optional[DisableMoveFn]) -> None:
    """设置全局默认禁移动回调 `fn(unit, disabled)`。"""
    global _DEFAULT_DISABLE_MOVE_HANDLER
    _DEFAULT_DISABLE_MOVE_HANDLER = fn


def set_default_interrupt_handler(fn: Optional[InterruptFn]) -> None:
    """设置全局默认受控打断回调 `fn(unit, state_key)`。"""
    global _DEFAULT_INTERRUPT_HANDLER
    _DEFAULT_INTERRUPT_HANDLER = fn


def reset_state_hooks_for_test() -> None:
    """重置全局可插拔状态钩子（供单元测试清理）。"""
    global _DEFAULT_SHELL_PORT, _DEFAULT_DISABLE_MOVE_HANDLER, _DEFAULT_INTERRUPT_HANDLER
    _DEFAULT_SHELL_PORT = None
    _DEFAULT_DISABLE_MOVE_HANDLER = None
    _DEFAULT_INTERRUPT_HANDLER = None


def _norm_state(state: StateLike) -> str:
    if isinstance(state, UnitState):
        return state.value
    return str(state).strip().lower()


def _resolve_entity_id(unit: Any) -> int:
    for attr in ("entity_id", "handle_id"):
        val = getattr(unit, attr, None)
        if isinstance(val, int) and val != 0:
            return val
    return id(unit)


def apply_tenacity_duration(state: StateLike, duration_ms: int, tenacity: float) -> int:
    """按韧性折算控制时长：保底 300ms（不拉长原始短控），击飞与压制不受韧性缩减。"""
    raw = int(duration_ms)
    if raw <= 0:
        return 0
    key = _norm_state(state)
    if key in TENACITY_EXEMPT_STATES or key not in TENACITY_AFFECTED_STATES:
        return raw
    t = max(0.0, min(0.95, float(tenacity)))
    if t <= 0.0:
        return raw
    reduced = int(round(raw * (1.0 - t)))
    floor_ms = min(raw, MIN_TENACITY_DURATION_MS)
    return max(floor_ms, reduced)


class StateManager:
    """挂载在单位上的引用计数控制状态与标签管理器。"""

    def __init__(
        self,
        unit: Any,
        *,
        shell_port: Any = None,
        disable_move_handler: Optional[DisableMoveFn] = None,
        interrupt_handler: Optional[InterruptFn] = None,
        tenacity_provider: Optional[TenacityProviderFn] = None,
    ) -> None:
        self.unit = unit
        self._shell_port: Any = shell_port
        self._disable_move_handler: Optional[DisableMoveFn] = disable_move_handler
        self._interrupt_handler: Optional[InterruptFn] = interrupt_handler
        self._tenacity_provider: Optional[TenacityProviderFn] = tenacity_provider

        # state_key -> {source_key: ref_count}
        self._states: Dict[str, Dict[str, int]] = {}
        # (state_key, source_key) -> FrameTimer
        self._timers: Dict[Tuple[str, str], FrameTimer] = {}
        # (state_key, source_key) -> expire_clock_ms (-1 表示永久)
        self._expires_at: Dict[Tuple[str, str], int] = {}
        # tag -> {source_key: ref_count}
        self._tags: Dict[str, Dict[str, int]] = {}

        self._move_disabled_active: bool = False
        self._anim_stunned_active: bool = False
        self._destroy_sub = bus.on("unit:destroy", self._on_unit_destroy) if unit is not None else None

    @classmethod
    def of(cls, unit: Any) -> "StateManager":
        mgr = getattr(unit, "_state_mgr", None)
        if mgr is None:
            mgr = cls(unit)
            setattr(unit, "_state_mgr", mgr)
        return mgr

    @classmethod
    def get_readonly(cls, unit: Any) -> Optional["StateManager"]:
        if unit is None:
            return None
        return getattr(unit, "_state_mgr", None)

    def set_shell_port(self, port: Any) -> None:
        self._shell_port = port

    def set_disable_move_handler(self, fn: Optional[DisableMoveFn]) -> None:
        self._disable_move_handler = fn

    def set_interrupt_handler(self, fn: Optional[InterruptFn]) -> None:
        self._interrupt_handler = fn

    def set_tenacity_provider(self, fn: Optional[TenacityProviderFn]) -> None:
        self._tenacity_provider = fn

    def _on_unit_destroy(self, destroyed_unit: Any = None, *_args: Any) -> None:
        if destroyed_unit is not None and destroyed_unit is not self.unit:
            return
        self.clear()
        if self._destroy_sub is not None and hasattr(self._destroy_sub, "remove"):
            self._destroy_sub.remove()
            self._destroy_sub = None

    def _resolve_tenacity(self, override: Optional[float]) -> float:
        if override is not None:
            return max(0.0, min(0.95, float(override)))
        if self._tenacity_provider is not None:
            try:
                return max(0.0, min(0.95, float(self._tenacity_provider(self.unit))))
            except Exception:
                return 0.0
        if self.unit is None:
            return 0.0
        direct = getattr(self.unit, "tenacity", None)
        if isinstance(direct, (int, float)):
            return max(0.0, min(0.95, float(direct)))
        getter = getattr(self.unit, "get", None)
        if callable(getter):
            for attr_key in ("tenacity", "韧性"):
                try:
                    val = getter(attr_key)
                    if isinstance(val, (int, float)) and float(val) > 0.0:
                        return max(0.0, min(0.95, float(val)))
                except Exception:
                    pass
        return 0.0

    # ------------------------------------------------------------------
    # 控制状态 API（引用计数 + 最大剩余时长 + 韧性 + 可插拔禁移动）
    # ------------------------------------------------------------------

    def add_state(
        self,
        state: StateLike,
        *,
        source: str = "default",
        duration_ms: int = 0,
        force: bool = False,
        tenacity: Optional[float] = None,
        apply_tenacity: bool = True,
    ) -> bool:
        """施加控制状态；霸体默认免疫常规控制（除非 force=True）；同源重复施加取最大剩余时长。"""
        key = _norm_state(state)
        src = str(source or "default")
        if (
            not force
            and key in UNSTOPPABLE_BLOCKED_STATES
            and self.has_state(UnitState.UNSTOPPABLE)
        ):
            bus.emit("state:blocked", self.unit, key, src)
            return False

        bucket = self._states.setdefault(key, {})
        was_active = bool(bucket)
        bucket[src] = bucket.get(src, 0) + 1

        raw_dur = int(duration_ms)
        tkey = (key, src)
        now = game_clock_ms()

        if raw_dur > 0:
            eff_dur = (
                apply_tenacity_duration(key, raw_dur, self._resolve_tenacity(tenacity))
                if apply_tenacity
                else raw_dur
            )
            prev_exp = self._expires_at.get(tkey)
            if prev_exp == -1:
                # 同一来源已挂永久态，不降级为限时态
                eff_dur = 0
            else:
                new_exp = now + eff_dur
                if prev_exp is not None and prev_exp > new_exp:
                    eff_dur = max(1, prev_exp - now)
                    new_exp = prev_exp
                self._expires_at[tkey] = new_exp
                old_timer = self._timers.pop(tkey, None)
                if old_timer is not None:
                    old_timer.remove()

                def _expire(_t: Any = None, _k: str = key, _s: str = src) -> None:
                    self._timers.pop((_k, _s), None)
                    self._expires_at.pop((_k, _s), None)
                    self.remove_state(_k, source=_s, remove_all_from_source=True)

                self._timers[tkey] = timer_wait(eff_dur, _expire)
        else:
            old_timer = self._timers.pop(tkey, None)
            if old_timer is not None:
                old_timer.remove()
            self._expires_at[tkey] = -1

        if not was_active:
            self._apply_native_state(key, True)
            self._sync_move_lock()
            self._sync_animator_state()
            if key in CAST_BLOCKING_STATES or key in HARD_CC_STATES:
                self._notify_interrupt(key)
            bus.emit("state:added", self.unit, key, src)
        return True

    def remove_state(
        self,
        state: StateLike,
        *,
        source: str = "default",
        remove_all_from_source: bool = False,
    ) -> bool:
        key = _norm_state(state)
        src = str(source or "default")
        bucket = self._states.get(key)
        if not bucket or src not in bucket:
            return False
        if remove_all_from_source or bucket[src] <= 1:
            bucket.pop(src, None)
            old_timer = self._timers.pop((key, src), None)
            if old_timer is not None:
                old_timer.remove()
            self._expires_at.pop((key, src), None)
        else:
            bucket[src] -= 1

        if not bucket:
            self._states.pop(key, None)
            self._apply_native_state(key, False)
            self._sync_move_lock()
            self._sync_animator_state()
            bus.emit("state:removed", self.unit, key, src)
        return True

    def remove_by_source(self, source: str) -> None:
        """移除来自同一 source 的全部状态与标签（供 Buff 结束/驱散调用）。"""
        src = str(source or "default")
        for key in list(self._states.keys()):
            if src in self._states.get(key, {}):
                self.remove_state(key, source=src, remove_all_from_source=True)
        for tag in list(self._tags.keys()):
            if src in self._tags.get(tag, {}):
                self.remove_tag(tag, source=src, remove_all_from_source=True)

    def cleanse_cc(self, *, include_suppress: bool = False) -> List[str]:
        """解控：移除单位身上所有可净化控制状态，返回实际清除的状态键列表。"""
        targets = CLEANSEABLE_CC_STATES | ({UnitState.SUPPRESS.value} if include_suppress else frozenset())
        cleared: List[str] = []
        for key in list(self._states.keys()):
            if key not in targets:
                continue
            for src in list(self._states.get(key, {}).keys()):
                self.remove_state(key, source=src, remove_all_from_source=True)
            cleared.append(key)
        return cleared

    def has_state(self, state: StateLike) -> bool:
        return bool(self._states.get(_norm_state(state)))

    def active_states(self) -> FrozenSet[str]:
        return frozenset(k for k, v in self._states.items() if v)

    def remaining_ms(self, state: StateLike) -> int:
        """返回指定控制状态在所有活跃来源中的最大剩余毫秒数；永久返回 -1，未激活返回 0。"""
        key = _norm_state(state)
        bucket = self._states.get(key)
        if not bucket:
            return 0
        now = game_clock_ms()
        max_rem = 0
        for src in bucket:
            exp = self._expires_at.get((key, src), -1)
            if exp == -1:
                return -1
            timer = self._timers.get((key, src))
            rem = timer.get_remaining() if timer is not None else max(0, exp - now)
            if rem > max_rem:
                max_rem = rem
        return max_rem

    # ------------------------------------------------------------------
    # 便捷语义判定（含解控技放行与 150ms 预输入窗口）
    # ------------------------------------------------------------------

    def can_move(self) -> bool:
        return not any(self.has_state(st) for st in MOVE_BLOCKING_STATES)

    def can_cast(self, *, can_cast_while_cc: bool = False, skill: Any = None) -> bool:
        allow_cc = bool(can_cast_while_cc)
        allow_suppress = False
        if skill is not None:
            spec = getattr(skill, "spec", skill)
            allow_cc = allow_cc or bool(getattr(spec, "can_cast_while_cc", False))
            allow_suppress = bool(getattr(spec, "can_cleanse_suppress", False))
        if self.has_state(UnitState.SUPPRESS):
            return allow_cc and allow_suppress
        if any(self.has_state(st) for st in CAST_BLOCKING_STATES):
            return allow_cc
        return True

    def can_buffer_input(self, window_ms: int = DEFAULT_PRE_INPUT_WINDOW_MS) -> bool:
        """判断当前是否允许写入确定性预输入槽位（自由态或硬控剩余 <= window_ms）。"""
        if self.can_cast():
            return True
        max_rem = 0
        for st in CAST_BLOCKING_STATES:
            if not self.has_state(st):
                continue
            rem = self.remaining_ms(st)
            if rem < 0:
                return False
            if rem > max_rem:
                max_rem = rem
        return 0 < max_rem <= max(0, int(window_ms))

    def can_attack(self) -> bool:
        return not any(self.has_state(st) for st in ATTACK_BLOCKING_STATES)

    def is_stunned(self) -> bool:
        return any(self.has_state(st) for st in HARD_CC_STATES)

    def is_invulnerable(self) -> bool:
        return self.has_state(UnitState.INVULNERABLE)

    def is_spell_immune(self) -> bool:
        return self.has_state(UnitState.SPELL_IMMUNE)

    def is_unstoppable(self) -> bool:
        return self.has_state(UnitState.UNSTOPPABLE)

    def is_untargetable(self) -> bool:
        return self.has_state(UnitState.UNTARGETABLE)

    def is_blind(self) -> bool:
        return self.has_state(UnitState.BLIND)

    # ------------------------------------------------------------------
    # 通用标签 API（如 "boss", "flying", "undead_elite"）
    # ------------------------------------------------------------------

    def add_tag(self, tag: str, *, source: str = "default") -> None:
        t = str(tag).strip()
        if not t:
            return
        src = str(source or "default")
        bucket = self._tags.setdefault(t, {})
        bucket[src] = bucket.get(src, 0) + 1

    def remove_tag(self, tag: str, *, source: str = "default", remove_all_from_source: bool = False) -> None:
        t = str(tag).strip()
        src = str(source or "default")
        bucket = self._tags.get(t)
        if not bucket or src not in bucket:
            return
        if remove_all_from_source or bucket[src] <= 1:
            bucket.pop(src, None)
        else:
            bucket[src] -= 1
        if not bucket:
            self._tags.pop(t, None)

    def has_tag(self, tag: str) -> bool:
        return bool(self._tags.get(str(tag).strip()))

    def all_tags(self) -> FrozenSet[str]:
        return frozenset(k for k, v in self._tags.items() if v)

    def clear(self) -> None:
        for t in list(self._timers.values()):
            t.remove()
        self._timers.clear()
        self._expires_at.clear()
        for key in list(self._states.keys()):
            self._apply_native_state(key, False)
        self._states.clear()
        self._tags.clear()
        self._sync_move_lock()
        self._sync_animator_state()

    # ------------------------------------------------------------------
    # 底层协同：禁移动（零 PauseUnit）、打断施法与动画同步
    # ------------------------------------------------------------------

    def _sync_move_lock(self) -> None:
        should_disable = not self.can_move()
        if should_disable == self._move_disabled_active:
            return
        self._move_disabled_active = should_disable
        self._apply_disable_move(should_disable)

    def _apply_disable_move(self, disabled: bool) -> None:
        if self.unit is None or getattr(self.unit, "is_destroyed", False):
            return
        handler = self._disable_move_handler or _DEFAULT_DISABLE_MOVE_HANDLER
        if handler is not None:
            try:
                handler(self.unit, bool(disabled))
            except Exception:
                pass
            return

        port = self._shell_port or _DEFAULT_SHELL_PORT
        if port is not None and callable(getattr(port, "set_disable_move", None)):
            eid = _resolve_entity_id(self.unit)
            try:
                port.set_disable_move(eid, bool(disabled))
                if disabled and callable(getattr(port, "issue_stop", None)):
                    port.issue_stop(eid)
            except Exception:
                pass
            return

        gref = getattr(self.unit, "game_ref", None)
        if not gref:
            return
        try:
            if in_war3():
                japi_call("MMR_UnitDisableMove", gref, bool(disabled), default=None)
            backend = get_backend()
            backend.set_unit_move_disabled(gref, bool(disabled))
            if disabled:
                backend.issue_unit_stop(gref)
        except Exception:
            pass

    def _notify_interrupt(self, state_key: str) -> None:
        if self.unit is None or getattr(self.unit, "is_destroyed", False):
            return
        handler = self._interrupt_handler or _DEFAULT_INTERRUPT_HANDLER
        if handler is not None:
            try:
                handler(self.unit, state_key)
            except Exception:
                pass
        try:
            from combat.c08_caster import skill_caster

            skill_caster.interrupt(self.unit)
        except Exception:
            pass
        bus.emit("state:interrupt", self.unit, state_key)

    def _sync_animator_state(self) -> None:
        if self.unit is None:
            return
        should_stun = self.is_stunned()
        if should_stun == self._anim_stunned_active:
            return
        self._anim_stunned_active = should_stun
        anim = getattr(self.unit, "animator", None)
        if anim is not None and not getattr(anim, "is_destroyed", True):
            anim.set_bool("is_stunned", should_stun)
            anim.update(0)

    def _apply_native_state(self, state_key: str, active: bool) -> None:
        if self.unit is None or getattr(self.unit, "is_destroyed", False):
            return
        gref = getattr(self.unit, "game_ref", None)
        if not gref:
            return
        try:
            if state_key == UnitState.INVULNERABLE.value:
                get_backend().set_unit_invulnerable(gref, bool(active))
            elif (
                state_key == UnitState.INVISIBLE.value
                and in_war3()
                and cj is not None
                and hasattr(cj, "SetUnitVertexColor")
            ):
                cj.SetUnitVertexColor(gref, 255, 255, 255, 110 if active else 255)
        except Exception:
            pass


def unit_can_cast(unit: Any, *, can_cast_while_cc: bool = False, skill: Any = None) -> bool:
    mgr = StateManager.get_readonly(unit)
    return True if mgr is None else mgr.can_cast(can_cast_while_cc=can_cast_while_cc, skill=skill)


def unit_can_move(unit: Any) -> bool:
    mgr = StateManager.get_readonly(unit)
    return True if mgr is None else mgr.can_move()


def unit_can_attack(unit: Any) -> bool:
    mgr = StateManager.get_readonly(unit)
    return True if mgr is None else mgr.can_attack()


def unit_has_state(unit: Any, state: StateLike) -> bool:
    mgr = StateManager.get_readonly(unit)
    return False if mgr is None else mgr.has_state(state)


def unit_has_tag(unit: Any, tag: str) -> bool:
    mgr = StateManager.get_readonly(unit)
    return False if mgr is None else mgr.has_tag(tag)


__all__ = [
    "ATTACK_BLOCKING_STATES",
    "CAST_BLOCKING_STATES",
    "CLEANSEABLE_CC_STATES",
    "DEFAULT_PRE_INPUT_WINDOW_MS",
    "HARD_CC_STATES",
    "MIN_TENACITY_DURATION_MS",
    "MOVE_BLOCKING_STATES",
    "StateManager",
    "TENACITY_AFFECTED_STATES",
    "TENACITY_EXEMPT_STATES",
    "UNSTOPPABLE_BLOCKED_STATES",
    "UnitState",
    "apply_tenacity_duration",
    "reset_state_hooks_for_test",
    "set_default_disable_move_handler",
    "set_default_interrupt_handler",
    "set_default_shell_port",
    "unit_can_attack",
    "unit_can_cast",
    "unit_can_move",
    "unit_has_state",
    "unit_has_tag",
]
