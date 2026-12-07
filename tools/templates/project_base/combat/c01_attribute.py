"""统一属性系统（combat.c01_attribute）。

整合原 core/attribute.py + attribute_common.py + unit_attribute.py，并增强：
- 严格保序（不使用无序 set 遍历做引擎写回，保证多人联机 100% 确定性）
- 支持按来源批量卸载修饰器（remove_modifiers_by_source，脱装备/清 Buff 一行搞定）
- 支持 register_attr(name, spec) 动态扩展玩法自定义属性（吸血、穿透、冷却缩减等）
- 魔兽内走 cj/MHAPI，离线单元测试平滑运行无报错。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Optional, TYPE_CHECKING

from core.m01_backend import get_backend

if TYPE_CHECKING:
    from core.m12_unit import Unit

AttrName = str
ModifierValues = dict[str, float]


@dataclass
class AttrValue:
    base: float = 0.0
    percent: float = 0.0


@dataclass(frozen=True)
class AttrModifier:
    modifier_id: str
    values: ModifierValues
    source: Optional[str] = None


def split_attr_name(name: str) -> tuple[str, bool]:
    if not isinstance(name, str):
        raise TypeError("属性名必须是字符串")
    if name.endswith("%"):
        return name[:-1], True
    return name, False


def calc_final(base_value: float, percent_value: float) -> float:
    return base_value * (1.0 + percent_value / 100.0)


@dataclass(frozen=True)
class AttrSpec:
    """属性规格定义。"""

    getter: Optional[Callable[["Unit"], float]] = None
    setter: Optional[Callable[["Unit", float], None]] = None
    on_add: Optional[Callable[["Unit", float, float], tuple[float, float]]] = None
    on_get: Optional[Callable[["Unit", float], float]] = None
    on_set: Optional[Callable[["Unit"], Optional[Callable[[], None]]]] = None


# ---------------------------------------------------------------------------
# 引擎血蓝条固定 10000 百分比同步 + 其余属性委托 EngineBackend
# ---------------------------------------------------------------------------

ENGINE_BAR_MAX = 10000.0


def _sync_life_bar(unit: "Unit", cur_life: Optional[float] = None) -> None:
    """按真实生命百分比同步魔兽底层血条（固定上限 10000，当前血量恒定 >= 1.0 绝不真死）。"""
    if unit.is_destroyed:
        return
    max_hp = unit.get_real("生命上限")
    hp = unit.get_real("生命") if cur_life is None else float(cur_life)
    ratio = max(0.0, min(1.0, hp / max_hp)) if max_hp > 0.0 else 0.0
    bar_hp = max(1.0, ENGINE_BAR_MAX * ratio)
    get_backend().set_unit_life(unit.game_ref, bar_hp)


def _sync_mana_bar(unit: "Unit", cur_mana: Optional[float] = None) -> None:
    """按真实魔法百分比同步魔兽底层蓝条（有蓝量时固定上限 10000）。"""
    if unit.is_destroyed:
        return
    max_mp = unit.get_real("魔法上限")
    if max_mp <= 0.0:
        return
    mp = unit.get_real("魔法") if cur_mana is None else float(cur_mana)
    ratio = max(0.0, min(1.0, mp / max_mp))
    backend = get_backend()
    if backend.get_unit_max_mana(unit.game_ref) != ENGINE_BAR_MAX:
        backend.set_unit_max_mana(unit.game_ref, ENGINE_BAR_MAX)
    backend.set_unit_mana(unit.game_ref, ENGINE_BAR_MAX * ratio)


def _get_attack(unit: "Unit") -> float:
    return get_backend().get_unit_attack(unit.game_ref)


def _set_attack(unit: "Unit", attack: float) -> None:
    get_backend().set_unit_attack(unit.game_ref, attack)


def _get_life(unit: "Unit") -> float:
    return float(getattr(unit, "_init_max_life", 100.0))


def _set_life(unit: "Unit", life: float) -> None:
    _sync_life_bar(unit, life)


def _get_max_life(unit: "Unit") -> float:
    return float(getattr(unit, "_init_max_life", 100.0))


def _set_max_life(unit: "Unit", max_life: float) -> None:
    # 底层最大生命始终锁死 10000，只需按新比例同步当前血条
    _sync_life_bar(unit)


def _get_mana(unit: "Unit") -> float:
    return float(getattr(unit, "_init_max_mana", 0.0))


def _set_mana(unit: "Unit", mana: float) -> None:
    _sync_mana_bar(unit, mana)


def _get_max_mana(unit: "Unit") -> float:
    return float(getattr(unit, "_init_max_mana", 0.0))


def _set_max_mana(unit: "Unit", max_mana: float) -> None:
    _sync_mana_bar(unit)


def _get_defence(unit: "Unit") -> float:
    return get_backend().get_unit_armor(unit.game_ref)


def _set_defence(unit: "Unit", defence: float) -> None:
    get_backend().set_unit_armor(unit.game_ref, defence)


def _on_get_life(unit: "Unit", life: float) -> float:
    if life < 0.0:
        return 0.0
    max_life = unit.get_readonly("生命上限")
    return max_life if life > max_life else life


def _on_get_mana(unit: "Unit", mana: float) -> float:
    if mana < 0.0:
        return 0.0
    max_mana = unit.get_readonly("魔法上限")
    return max_mana if mana > max_mana else mana


def _on_set_max_life(unit: "Unit"):
    max_life = unit.get_real("生命上限")
    current_life = unit.get_real("生命")
    rate = current_life / max_life if max_life > 0 else 1.0

    def _apply() -> None:
        unit.set("生命", unit.get_real("生命上限") * rate)

    return _apply


def _on_set_max_mana(unit: "Unit"):
    max_mana = unit.get_real("魔法上限")
    current_mana = unit.get_real("魔法")
    rate = current_mana / max_mana if max_mana > 0 else 1.0

    def _apply() -> None:
        unit.set("魔法", unit.get_real("魔法上限") * rate)

    return _apply


def _get_move_speed(unit: "Unit") -> float:
    from core.m01_platform import cj, in_war3

    if in_war3() and getattr(unit, "game_ref", None) and hasattr(cj, "GetUnitDefaultMoveSpeed"):
        try:
            return float(cj.GetUnitDefaultMoveSpeed(unit.game_ref) or 270.0)
        except Exception:
            pass
    return 270.0


def _set_move_speed(unit: "Unit", speed: float) -> None:
    if unit.is_destroyed:
        return
    from core.m01_platform import cj, in_war3

    if in_war3() and getattr(unit, "game_ref", None) and hasattr(cj, "SetUnitMoveSpeed"):
        try:
            cj.SetUnitMoveSpeed(unit.game_ref, max(0.0, float(speed)))
        except Exception:
            pass


ATTR_SPECS: dict[str, AttrSpec] = {
    "生命": AttrSpec(getter=_get_life, setter=_set_life, on_get=_on_get_life),
    "生命上限": AttrSpec(getter=_get_max_life, setter=_set_max_life, on_set=_on_set_max_life),
    "魔法": AttrSpec(getter=_get_mana, setter=_set_mana, on_get=_on_get_mana),
    "魔法上限": AttrSpec(getter=_get_max_mana, setter=_set_max_mana, on_set=_on_set_max_mana),
    "攻击": AttrSpec(getter=_get_attack, setter=_set_attack),
    "护甲": AttrSpec(getter=_get_defence, setter=_set_defence),
    "移速": AttrSpec(getter=_get_move_speed, setter=_set_move_speed),
    "物理暴击率": AttrSpec(getter=lambda _u: 0.05),
    "魔法暴击率": AttrSpec(getter=lambda _u: 0.05),
    "物理暴击伤害": AttrSpec(getter=lambda _u: 0.5),
    "魔法暴击伤害": AttrSpec(getter=lambda _u: 0.5),
    "物理伤害加成": AttrSpec(getter=lambda _u: 0.0),
    "魔法伤害加成": AttrSpec(getter=lambda _u: 0.0),
    "物理抗性": AttrSpec(getter=lambda _u: 0.0),
    "魔法抗性": AttrSpec(getter=lambda _u: 0.0),
    "吸血": AttrSpec(getter=lambda _u: 0.0),
    "反伤": AttrSpec(getter=lambda _u: 0.0),
    "护盾": AttrSpec(getter=lambda _u: 0.0),
    "护甲穿透": AttrSpec(getter=lambda _u: 0.0),
    "冷却缩减": AttrSpec(getter=lambda _u: 0.0),
}


def register_attr(name: str, spec: Optional[AttrSpec] = None, default: float = 0.0) -> None:
    """动态注册自定义属性（可在玩法模块初始化阶段扩展任意 RPG 词条）。"""
    if spec is None:
        spec = AttrSpec(getter=lambda _u, d=default: d)
    ATTR_SPECS[name] = spec


class UnitAttributes:
    """挂载在 Unit 实例上的属性管理器。"""

    def __init__(self, unit: Any) -> None:
        self.unit = unit
        if getattr(unit, "_attributes", None) is None:
            unit._attributes = {}
        if getattr(unit, "_attr_modifiers", None) is None:
            unit._attr_modifiers = {}
        if getattr(unit, "_attr_modifier_seq", None) is None:
            unit._attr_modifier_seq = 0
        if getattr(unit, "_attr_dirty", None) is None:
            unit._attr_dirty = set()
        if getattr(unit, "_attr_effective_cache", None) is None:
            unit._attr_effective_cache = {}

    @property
    def raw(self) -> dict[str, float]:
        return self.unit._attributes

    @property
    def modifiers(self) -> dict[str, AttrModifier]:
        return self.unit._attr_modifiers

    @property
    def dirty(self) -> set[str]:
        return self.unit._attr_dirty

    @property
    def effective_cache(self) -> dict[str, AttrValue]:
        return self.unit._attr_effective_cache

    def _validate_name(self, base_name: str) -> None:
        if base_name not in ATTR_SPECS:
            raise ValueError(f"未注册的属性名: {base_name}")

    def _ensure_entry(self, base_name: str) -> AttrValue:
        self._validate_name(base_name)
        key_pct = f"{base_name}%"
        if base_name not in self.raw:
            spec = ATTR_SPECS[base_name]
            self.raw[base_name] = float(spec.getter(self.unit)) if spec.getter else 0.0
            self.raw[key_pct] = 0.0
        return AttrValue(self.raw[base_name], self.raw[key_pct])

    def _save_entry(self, base_name: str, value: AttrValue) -> None:
        self.raw[base_name] = value.base
        self.raw[f"{base_name}%"] = value.percent

    def _mark_dirty(self, *base_names: str) -> None:
        for base_name in base_names:
            self.dirty.add(base_name)
            self.effective_cache.pop(base_name, None)

    def _collect_modifier_delta(self, base_name: str) -> AttrValue:
        delta = AttrValue()
        for modifier in self.modifiers.values():
            for name, value in modifier.values.items():
                mod_base, is_pct = split_attr_name(name)
                if mod_base != base_name:
                    continue
                if is_pct:
                    delta.percent += value
                else:
                    delta.base += value
        return delta

    def _effective_entry(self, base_name: str, entry: AttrValue) -> AttrValue:
        cached = self.effective_cache.get(base_name)
        if base_name not in self.dirty and cached is not None:
            return cached
        delta = self._collect_modifier_delta(base_name)
        effective = AttrValue(entry.base + delta.base, entry.percent + delta.percent)
        self.effective_cache[base_name] = effective
        self.dirty.discard(base_name)
        return effective

    def _effective_value(self, base_name: str, entry: AttrValue) -> float:
        effective = self._effective_entry(base_name, entry)
        return calc_final(effective.base, effective.percent)

    def _sync_attr_to_engine(self, base_name: str, entry: AttrValue, spec: AttrSpec, after_set) -> None:
        if spec.setter:
            spec.setter(self.unit, self._effective_value(base_name, entry))
        if after_set:
            after_set()

    def _apply_to_engine(self, base_name: str) -> None:
        entry = self._ensure_entry(base_name)
        spec = ATTR_SPECS[base_name]
        after_set = spec.on_set(self.unit) if spec.on_set else None
        self._sync_attr_to_engine(base_name, entry, spec, after_set)

    def _ordered_affected_names(self, values: ModifierValues) -> list[str]:
        """按插入顺序去重提取受影响的基础属性名（避免 set 无序遍历导致异步）。"""
        seen: dict[str, None] = {}
        for name in values.keys():
            base_name, _ = split_attr_name(name)
            self._validate_name(base_name)
            seen[base_name] = None
        return list(seen.keys())

    def add(self, name: str, value: float) -> None:
        base_name, is_pct = split_attr_name(name)
        entry = self._ensure_entry(base_name)
        spec = ATTR_SPECS[base_name]

        add_base = 0.0 if is_pct else float(value)
        add_pct = float(value) if is_pct else 0.0

        after_set = spec.on_set(self.unit) if spec.on_set else None
        if spec.on_add:
            add_base, add_pct = spec.on_add(self.unit, add_base, add_pct)

        entry.base += add_base
        entry.percent += add_pct
        self._save_entry(base_name, entry)
        self._mark_dirty(base_name)
        self._sync_attr_to_engine(base_name, entry, spec, after_set)

    def set(self, name: str, value: float) -> None:
        base_name, is_pct = split_attr_name(name)
        if is_pct:
            raise ValueError(f"set 不支持直接设置百分比属性: {name}")
        entry = self._ensure_entry(base_name)
        spec = ATTR_SPECS[base_name]
        after_set = spec.on_set(self.unit) if spec.on_set else None

        entry.base = float(value)
        entry.percent = 0.0
        self._save_entry(base_name, entry)
        self._mark_dirty(base_name)
        self._sync_attr_to_engine(base_name, entry, spec, after_set)

    def get_readonly(self, name: str) -> float:
        """纯只读属性查询（绝不懒写入 raw / dirty / effective_cache，专供本地 UI 与悬停读取，严防联机异步）。"""
        base_name, is_percent = split_attr_name(name)
        self._validate_name(base_name)
        key_pct = f"{base_name}%"
        if base_name in self.raw:
            base_val = self.raw[base_name]
            pct_val = self.raw.get(key_pct, 0.0)
        else:
            spec = ATTR_SPECS[base_name]
            base_val = float(spec.getter(self.unit)) if spec.getter else 0.0
            pct_val = 0.0
        delta = self._collect_modifier_delta(base_name)
        eff_base = base_val + delta.base
        eff_pct = pct_val + delta.percent
        if is_percent:
            return eff_pct
        val = calc_final(eff_base, eff_pct)
        spec = ATTR_SPECS[base_name]
        if spec.on_get:
            val = float(spec.on_get(self.unit, val))
        return val

    def get(self, name: str, real: bool = False) -> float:
        base_name, is_pct = split_attr_name(name)
        entry = self._ensure_entry(base_name)
        spec = ATTR_SPECS[base_name]

        if is_pct:
            return self._effective_entry(base_name, entry).percent

        val = self._effective_value(base_name, entry)
        if not real and spec.on_get:
            return float(spec.on_get(self.unit, val))
        return val

    def add_modifier(
        self,
        values: ModifierValues,
        source: Optional[str] = None,
        modifier_id: Optional[str] = None,
    ) -> str:
        if not values:
            raise ValueError("修饰器属性字典不能为空")
        affected = self._ordered_affected_names(values)

        if modifier_id is None:
            self.unit._attr_modifier_seq += 1
            modifier_id = f"mod_{self.unit._attr_modifier_seq}"
        elif modifier_id in self.modifiers:
            self.remove_modifier(modifier_id)

        self.modifiers[modifier_id] = AttrModifier(
            modifier_id=modifier_id,
            values=dict(values),
            source=source,
        )
        self._mark_dirty(*affected)
        for base_name in affected:
            self._apply_to_engine(base_name)
        return modifier_id

    def remove_modifier(self, modifier_id: str) -> bool:
        modifier = self.modifiers.pop(modifier_id, None)
        if modifier is None:
            return False
        affected = self._ordered_affected_names(modifier.values)
        self._mark_dirty(*affected)
        for base_name in affected:
            self._apply_to_engine(base_name)
        return True

    def remove_modifiers_by_source(self, source: str) -> int:
        """按来源标签批量移除所有修饰器（如卸下某件装备或驱散某个 Buff）。"""
        ids = [mid for mid, mod in self.modifiers.items() if mod.source == source]
        for mid in ids:
            self.remove_modifier(mid)
        return len(ids)


__all__ = [
    "ATTR_SPECS",
    "AttrModifier",
    "AttrSpec",
    "AttrValue",
    "UnitAttributes",
    "calc_final",
    "register_attr",
    "split_attr_name",
]
