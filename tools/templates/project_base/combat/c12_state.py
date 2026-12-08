# -*- coding: utf-8 -*-
"""
combat/c12_state.py — 单位控制状态（CC）与通用标签（Tag）引擎

设计亮点（零异步、引用计数防误解）：
1. 内置标准控制状态 `UnitState`（眩晕/沉默/缴械/定身/无敌/魔免/霸体/隐身/不可选中）；
2. 每个状态按 `source` 独立引用计数：叠加多个眩晕源（如 2s 晕 + 1s 晕）时，先结束的控制源绝不误解后结束的控制；
3. 支持 `duration_ms` 自动到期、主动移除与按状态/来源批量清除；
4. 同步接通 War3 原生控制效果（`STUN -> PauseUnit`、`INVULNERABLE -> SetUnitInvulnerable`、`INVISIBLE` 透明表现），
   并无缝接入 `BuffSpec`、`DamagePipeline`、`SkillCaster`、`CommandExecutor`、`MoverManager`；
5. 提供纯只读 `StateManager.get_readonly(unit)` 供 UI/Tooltip 查询，零副作用。
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Dict, FrozenSet, Iterable, Optional, Set, Tuple, Union

from core.m01_platform import cj, in_war3
from core.m02_event import bus
from core.m05_timer import FrameTimer, wait as timer_wait


class UnitState(str, Enum):
    STUN = "stun"                   # 眩晕：禁移动/禁施法/禁攻击
    SILENCE = "silence"             # 沉默：禁施法
    DISARM = "disarm"               # 缴械：禁普攻
    ROOT = "root"                   # 定身：禁移动（可施法/攻击）
    INVULNERABLE = "invulnerable"   # 无敌：免疫一切非强制伤害
    SPELL_IMMUNE = "spell_immune"   # 魔免：免疫法术伤害
    UNSTOPPABLE = "unstoppable"     # 霸体：免疫强制位移与控制（除 FORCED 级）
    INVISIBLE = "invisible"         # 隐身：不可被常规索敌
    UNTARGETABLE = "untargetable"   # 不可选中：技能/弹道不可指向


StateLike = Union[UnitState, str]


def _norm_state(state: StateLike) -> str:
    if isinstance(state, UnitState):
        return state.value
    return str(state).strip().lower()


class StateManager:
    """挂载在单位上的引用计数控制状态与标签管理器。"""

    def __init__(self, unit: Any) -> None:
        self.unit = unit
        # state_key -> {source_key: ref_count}
        self._states: Dict[str, Dict[str, int]] = {}
        # (state_key, source_key) -> FrameTimer
        self._timers: Dict[Tuple[str, str], FrameTimer] = {}
        # tag -> {source_key: ref_count}
        self._tags: Dict[str, Dict[str, int]] = {}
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

    def _on_unit_destroy(self, destroyed_unit: Any = None, *_args: Any) -> None:
        if destroyed_unit is not None and destroyed_unit is not self.unit:
            return
        self.clear()
        if self._destroy_sub is not None and hasattr(self._destroy_sub, "remove"):
            self._destroy_sub.remove()
            self._destroy_sub = None

    # ------------------------------------------------------------------
    # 控制状态 API（引用计数 + 自动过期 + War3 同步表现）
    # ------------------------------------------------------------------

    def add_state(
        self,
        state: StateLike,
        *,
        source: str = "default",
        duration_ms: int = 0,
        force: bool = False,
    ) -> bool:
        """施加控制状态；霸体（UNSTOPPABLE）默认免疫 STUN/ROOT/SILENCE/DISARM（除非 force=True）。"""
        key = _norm_state(state)
        src = str(source or "default")
        if (
            not force
            and key in (UnitState.STUN.value, UnitState.ROOT.value, UnitState.SILENCE.value, UnitState.DISARM.value)
            and self.has_state(UnitState.UNSTOPPABLE)
        ):
            bus.emit("state:blocked", self.unit, key, src)
            return False

        bucket = self._states.setdefault(key, {})
        was_active = bool(bucket)
        bucket[src] = bucket.get(src, 0) + 1

        tkey = (key, src)
        old_timer = self._timers.pop(tkey, None)
        if old_timer is not None:
            old_timer.remove()
        if int(duration_ms) > 0:
            def _expire(_t: Any = None, _k: str = key, _s: str = src) -> None:
                self._timers.pop((_k, _s), None)
                self.remove_state(_k, source=_s, remove_all_from_source=True)

            self._timers[tkey] = timer_wait(int(duration_ms), _expire)

        if not was_active:
            self._apply_native_state(key, True)
            self._sync_animator_state(key, True)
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
        else:
            bucket[src] -= 1

        if not bucket:
            self._states.pop(key, None)
            self._apply_native_state(key, False)
            self._sync_animator_state(key, False)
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

    def has_state(self, state: StateLike) -> bool:
        return bool(self._states.get(_norm_state(state)))

    def active_states(self) -> FrozenSet[str]:
        return frozenset(k for k, v in self._states.items() if v)

    # ------------------------------------------------------------------
    # 便捷语义判定（供战斗各子系统直接查询）
    # ------------------------------------------------------------------

    def can_move(self) -> bool:
        return not (self.has_state(UnitState.STUN) or self.has_state(UnitState.ROOT))

    def can_cast(self) -> bool:
        return not (self.has_state(UnitState.STUN) or self.has_state(UnitState.SILENCE))

    def can_attack(self) -> bool:
        return not (self.has_state(UnitState.STUN) or self.has_state(UnitState.DISARM))

    def is_invulnerable(self) -> bool:
        return self.has_state(UnitState.INVULNERABLE)

    def is_spell_immune(self) -> bool:
        return self.has_state(UnitState.SPELL_IMMUNE)

    def is_unstoppable(self) -> bool:
        return self.has_state(UnitState.UNSTOPPABLE)

    def is_untargetable(self) -> bool:
        return self.has_state(UnitState.UNTARGETABLE)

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
        for key in list(self._states.keys()):
            self._apply_native_state(key, False)
            self._sync_animator_state(key, False)
        self._states.clear()
        self._tags.clear()

    def _sync_animator_state(self, state_key: str, active: bool) -> None:
        if state_key != UnitState.STUN.value or self.unit is None:
            return
        anim = getattr(self.unit, "animator", None)
        if anim is not None and not getattr(anim, "is_destroyed", True):
            anim.set_bool("is_stunned", bool(active))
            anim.update(0)

    def _apply_native_state(self, state_key: str, active: bool) -> None:
        if not in_war3() or cj is None or self.unit is None:
            return
        if getattr(self.unit, "is_destroyed", False):
            return
        gref = getattr(self.unit, "game_ref", None)
        if not gref:
            return
        try:
            if state_key == UnitState.STUN.value and hasattr(cj, "PauseUnit"):
                cj.PauseUnit(gref, bool(active))
            elif state_key == UnitState.INVULNERABLE.value and hasattr(cj, "SetUnitInvulnerable"):
                cj.SetUnitInvulnerable(gref, bool(active))
            elif state_key == UnitState.INVISIBLE.value and hasattr(cj, "SetUnitVertexColor"):
                cj.SetUnitVertexColor(gref, 255, 255, 255, 110 if active else 255)
        except Exception:
            pass


def unit_can_cast(unit: Any) -> bool:
    mgr = StateManager.get_readonly(unit)
    return True if mgr is None else mgr.can_cast()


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
    "StateManager",
    "UnitState",
    "unit_can_attack",
    "unit_can_cast",
    "unit_can_move",
    "unit_has_state",
    "unit_has_tag",
]
