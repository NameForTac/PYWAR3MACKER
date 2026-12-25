# -*- coding: utf-8 -*-
"""
战斗内核 07：纯 Python 解离式技能系统（combat.c07_skill）

彻底摆脱魔兽物编通魔（ANcl）/ OrderID 冲突 / 12 格上限：
- `TargetType`    : 瞬发 / 点目标 / AOE 范围 / 单位目标 / 被动 / 开关
- `CastContext`   : 施法上下文（施法者、技能实例、目标单位/坐标、等级）
- `SkillSpec`     : 技能静态定义（图标、热键、射程、前摇/引导、蓝耗、冷却、充能、回调）
- `SkillInstance` : 挂载在具体单位上的运行时技能实例（逻辑时钟 CD、充能恢复、开关态、动态描述）
- `SkillBook`     : 每个单位独立的技能书（支持无限技能 + 0~11 动作栏映射，单位销毁自动清理）
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional

from core.m05_timer import FrameTimer, clock as logic_clock_ms, wait as timer_wait

if TYPE_CHECKING:
    from core.m10_player import Player
    from core.m12_unit import Unit


class TargetType(str, Enum):
    INSTANT = "instant"   # 无目标瞬发
    POINT = "point"       # 点目标（准星）
    AOE = "aoe"           # 范围目标（原生 AOE 选区圈）
    UNIT = "unit"         # 单位目标（准星吸附单位）
    PASSIVE = "passive"   # 被动技能（不可主动点击）
    TOGGLE = "toggle"     # 开关技能（点击切换开/关）


@dataclass
class CastContext:
    caster: Any
    skill: "SkillInstance"
    player: Optional[Any] = None
    target: Optional[Any] = None
    tx: float = 0.0
    ty: float = 0.0

    @property
    def level(self) -> int:
        return self.skill.level


@dataclass
class SkillSpec:
    skill_id: str
    name: str
    icon: str
    target_type: TargetType = TargetType.INSTANT
    hotkey: str = ""
    mana_cost: float = 0.0
    cooldown_ms: int = 0
    cast_range: float = 700.0
    aoe_radius: float = 250.0
    cast_point_ms: int = 0
    channel_ms: int = 0
    channel_tick_ms: int = 250
    max_charges: int = 0
    charge_restore_ms: int = 0
    animation: str = "spell"
    desc: str = ""
    desc_fn: Optional[Callable[["SkillInstance"], str]] = None
    on_cast: Optional[Callable[[CastContext], None]] = None
    on_toggle: Optional[Callable[[CastContext, bool], None]] = None
    on_channel_tick: Optional[Callable[[CastContext], None]] = None
    on_interrupt: Optional[Callable[[CastContext], None]] = None
    on_learn: Optional[Callable[["SkillInstance"], None]] = None
    on_remove: Optional[Callable[["SkillInstance"], None]] = None
    # 可选：兼容旧参数，不再依赖原生技能指示器
    native_indicator_aid: str = ""
    # 目标过滤（'enemy' | 'ally' | 'self' | 'other' | 'all' | 'none'）及可选自定义校验 fn(caster, target) -> bool
    target_filter: str = "enemy"
    target_validator: Optional[Callable[[Any, Any], bool]] = None

    def can_target(self, caster: Any, target: Any) -> bool:
        """判断 target 是否是当前技能的合法作用目标（用于指示器染色、拾取与施法校验）。"""
        if target is None or getattr(target, "is_destroyed", False):
            return False
        if callable(getattr(target, "is_alive", None)) and not target.is_alive():
            return False
        if self.target_validator is not None:
            try:
                return bool(self.target_validator(caster, target))
            except Exception:
                return False
        flt = str(self.target_filter or "enemy").strip().lower()
        if flt == "none":
            return False
        if flt == "all":
            return True
        if flt == "self":
            return target is caster
        if flt == "other":
            return target is not caster
        c_owner = getattr(caster, "owner", None) if caster is not None else None
        t_owner = getattr(target, "owner", None)
        if c_owner is None or t_owner is None:
            return target is not caster
        is_enemy = (
            bool(c_owner.is_enemy(t_owner))
            if callable(getattr(c_owner, "is_enemy", None))
            else (c_owner != t_owner)
        )
        if flt == "enemy":
            return target is not caster and is_enemy
        if flt == "ally":
            return not is_enemy
        return True


class SkillInstance:
    """挂载于具体单位上的运行时技能实例（全部状态仅在同步层变更，零异步风险）。"""

    def __init__(self, unit: Any, spec: SkillSpec, *, level: int = 1) -> None:
        self.unit: Any = unit
        self.spec: SkillSpec = spec
        self.level: int = max(1, int(level))
        self.cd_end_ms: int = 0
        self.toggled_on: bool = False
        self.charges: int = max(0, int(spec.max_charges))
        self._charge_timer: Optional[FrameTimer] = None
        self._destroyed: bool = False

    @property
    def skill_id(self) -> str:
        return self.spec.skill_id

    @property
    def cooldown_remaining_ms(self) -> int:
        if self.cd_end_ms <= 0:
            return 0
        rem = self.cd_end_ms - int(logic_clock_ms())
        return rem if rem > 0 else 0

    @property
    def is_on_cooldown(self) -> bool:
        return self.cooldown_remaining_ms > 0

    def is_ready(self) -> bool:
        if self._destroyed or self.spec.target_type == TargetType.PASSIVE:
            return False
        if self.spec.max_charges > 0:
            return self.charges > 0 and not self.is_on_cooldown
        return not self.is_on_cooldown

    def has_enough_mana(self) -> bool:
        cost = float(self.spec.mana_cost or 0.0)
        if cost <= 0.0:
            return True
        cur_mp = float(getattr(self.unit, "mana", 0.0) or 0.0)
        return cur_mp + 1e-3 >= cost

    def consume_mana(self) -> bool:
        cost = float(self.spec.mana_cost or 0.0)
        if cost <= 0.0:
            return True
        if not self.has_enough_mana():
            return False
        try:
            self.unit.mana = max(0.0, float(self.unit.mana) - cost)
        except Exception:
            pass
        return True

    def start_cooldown(self, override_ms: Optional[int] = None) -> None:
        cd = int(self.spec.cooldown_ms if override_ms is None else override_ms)
        if cd > 0:
            self.cd_end_ms = int(logic_clock_ms()) + cd
        if self.spec.max_charges > 0:
            self.charges = max(0, self.charges - 1)
            self._schedule_charge_restore()

    def reset_cooldown(self) -> None:
        self.cd_end_ms = 0

    def _schedule_charge_restore(self) -> None:
        if self._destroyed or self.spec.max_charges <= 0 or self.charges >= self.spec.max_charges:
            return
        if self._charge_timer is not None or self.spec.charge_restore_ms <= 0:
            return

        def _on_restore(_t: Any = None) -> None:
            self._charge_timer = None
            if self._destroyed:
                return
            self.charges = min(self.spec.max_charges, self.charges + 1)
            if self.charges < self.spec.max_charges:
                self._schedule_charge_restore()

        self._charge_timer = timer_wait(int(self.spec.charge_restore_ms), _on_restore)

    def get_desc(self) -> str:
        if self.spec.desc_fn is not None:
            try:
                return str(self.spec.desc_fn(self))
            except Exception:
                pass
        return str(self.spec.desc or "")

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        if self._charge_timer is not None:
            self._charge_timer.remove()
            self._charge_timer = None
        if self.spec.on_remove is not None:
            try:
                self.spec.on_remove(self)
            except Exception:
                pass


class SkillBook:
    """每个单位独立的纯 Python 技能书（无限技能 + 0~11 槽位映射，零物编依赖）。"""

    _registry: Dict[int, "SkillBook"] = {}

    def __init__(self, unit: Any) -> None:
        self.unit: Any = unit
        self._skills: Dict[str, SkillInstance] = {}
        self._slots: List[Optional[SkillInstance]] = [None] * 12
        self._version: int = 0

    _det_seq: int = 0

    @classmethod
    def _unit_id(cls, unit: Any) -> int:
        get_id = getattr(unit, "get_id", None)
        if callable(get_id):
            uid = int(get_id() or 0)
            if uid:
                return uid
        hid = int(getattr(unit, "handle_id", 0) or 0)
        if hid:
            return hid
        det = int(getattr(unit, "_det_sync_uid", 0) or 0)
        if not det:
            cls._det_seq += 1
            det = -cls._det_seq
            try:
                setattr(unit, "_det_sync_uid", det)
            except Exception:
                pass
        return det

    @classmethod
    def of(cls, unit: Any) -> "SkillBook":
        uid = cls._unit_id(unit)
        book = cls._registry.get(uid)
        if book is None or book.unit is not unit:
            book = cls(unit)
            cls._registry[uid] = book
        return book

    @classmethod
    def peek(cls, unit: Any) -> Optional["SkillBook"]:
        if unit is None:
            return None
        uid = cls._unit_id(unit)
        book = cls._registry.get(uid)
        if book is not None and book.unit is unit:
            return book
        return None

    @classmethod
    def clear_unit(cls, unit: Any) -> None:
        uid = cls._unit_id(unit)
        book = cls._registry.pop(uid, None)
        if book is not None:
            book.clear()

    @classmethod
    def reset_all(cls) -> None:
        for book in list(cls._registry.values()):
            book.clear()
        cls._registry.clear()

    @property
    def version(self) -> int:
        return self._version

    def learn(self, spec: SkillSpec, *, slot: Optional[int] = None, level: int = 1) -> SkillInstance:
        """学习或升级一个纯 Python 技能，并自动绑定到指定槽位（默认放入首个空位）。"""
        existing = self._skills.get(spec.skill_id)
        if existing is not None:
            existing.level = max(1, int(level))
            if slot is not None and 0 <= slot < 12:
                self.bind_slot(slot, existing)
            self._version += 1
            return existing

        inst = SkillInstance(self.unit, spec, level=level)
        self._skills[spec.skill_id] = inst
        if slot is not None and 0 <= slot < 12:
            self._slots[slot] = inst
        else:
            for i in range(12):
                if self._slots[i] is None:
                    self._slots[i] = inst
                    break
        self._version += 1
        if spec.on_learn is not None:
            try:
                spec.on_learn(inst)
            except Exception:
                pass
        return inst

    def bind_slot(self, slot: int, skill: Optional[SkillInstance | str]) -> None:
        if not (0 <= slot < 12):
            return
        if skill is None:
            self._slots[slot] = None
        elif isinstance(skill, str):
            self._slots[slot] = self._skills.get(skill)
        else:
            self._slots[slot] = skill
        self._version += 1

    def forget(self, skill_id: str) -> bool:
        inst = self._skills.pop(skill_id, None)
        if inst is None:
            return False
        for i in range(12):
            if self._slots[i] is inst:
                self._slots[i] = None
        inst.destroy()
        self._version += 1
        return True

    def get(self, skill_id: str) -> Optional[SkillInstance]:
        return self._skills.get(skill_id)

    def get_slot(self, slot: int) -> Optional[SkillInstance]:
        if 0 <= slot < 12:
            return self._slots[slot]
        return None

    def slot_of(self, skill_id: str) -> int:
        for i, inst in enumerate(self._slots):
            if inst is not None and inst.skill_id == skill_id:
                return i
        return -1

    def all_slots(self) -> List[Optional[SkillInstance]]:
        return list(self._slots)

    def all_skills(self) -> List[SkillInstance]:
        return list(self._skills.values())

    def clear(self) -> None:
        for inst in list(self._skills.values()):
            inst.destroy()
        self._skills.clear()
        self._slots = [None] * 12
        self._version += 1
