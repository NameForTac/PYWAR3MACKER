# -*- coding: utf-8 -*-
"""
gameplay/heroes/base.py — 6 技能独立英雄基座（D 先天核心 + Q/W/E 基础 + F 战术联动 + R 终极觉醒）

统一将 6 个技能装配至单位的 SkillBook：
- 槽位 4: Q | 槽位 5: W | 槽位 6: E | 槽位 7: R | 槽位 8: D (先天核心被动) | 槽位 9: F (战术联动技)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from combat.c01_attribute import register_attr
from combat.c07_skill import CastContext, SkillBook, SkillInstance, SkillSpec
from combat.c10_inventory import Inventory
from core.m02_event import bus
from core.m13_hero import Hero

for _hero_attr in ("力量", "敏捷", "智力", "攻速", "法术暴击率", "生命恢复", "减伤", "反伤", "技能增强", "护盾"):
    register_attr(_hero_attr, default=20.0 if _hero_attr in ("力量", "敏捷", "智力") else 0.0)

SLOT_MAP: Dict[str, int] = {
    "Q": 4,
    "W": 5,
    "E": 6,
    "R": 7,
    "D": 8,
    "F": 9,
}


@dataclass(frozen=True)
class HeroProfile:
    hero_id: str
    name: str
    title: str
    unit_type: str
    primary_attr: str
    base_hp: float = 1200.0
    base_mp: float = 400.0
    base_atk: float = 85.0
    base_armor: float = 6.0


class HeroController:
    """所有原创独立英雄的统一基类，负责 6 技能注册、事件监听自动回收与大招事件广播。"""

    PROFILE: HeroProfile

    def __init__(self, unit: Any) -> None:
        self.unit: Any = unit
        self._subs: List[Any] = []
        self._timers: List[Any] = []
        self._skills: Dict[str, SkillInstance] = {}
        self._destroyed: bool = False

        setattr(unit, "_hero_controller", self)
        Inventory.of(unit, capacity=6)
        self._apply_base_stats()
        self._register_six_skills()
        self._on_setup()
        self._subs.append(bus.on("core:unit_destroyed", self._on_unit_destroyed))

    def _apply_base_stats(self) -> None:
        p = self.PROFILE
        u = self.unit
        if hasattr(u, "set_proper_name"):
            u.set_proper_name(f"{p.title}·{p.name}")
        u.set("生命上限", p.base_hp)
        u.set("生命", p.base_hp)
        u.set("魔法上限", p.base_mp)
        u.set("魔法", p.base_mp)
        u.set("攻击", p.base_atk)
        u.set("护甲", p.base_armor)

    def build_skills(self) -> Dict[str, SkillSpec]:
        raise NotImplementedError

    def _on_setup(self) -> None:
        pass

    def _register_six_skills(self) -> None:
        book = SkillBook.of(self.unit)
        specs = self.build_skills()
        for key in ("D", "Q", "W", "E", "F", "R"):
            sp = specs.get(key)
            if sp is None:
                continue
            if not sp.hotkey:
                sp.hotkey = key
            if key == "R" and sp.on_cast is not None:
                orig_cast = sp.on_cast

                def _wrapped_ult(ctx: CastContext, _fn: Callable[[CastContext], None] = orig_cast) -> None:
                    tx = ctx.tx if (ctx.tx or ctx.ty) else float(ctx.caster.x)
                    ty = ctx.ty if (ctx.tx or ctx.ty) else float(ctx.caster.y)
                    bus.emit("gameplay:ultimate_cast", ctx.caster, tx, ty)
                    _fn(ctx)

                sp.on_cast = _wrapped_ult
            inst = book.learn(sp, slot=SLOT_MAP[key], level=1)
            self._skills[key] = inst

    def skill(self, key: str) -> Optional[SkillInstance]:
        return self._skills.get(key.upper())

    def listen(self, event_name: str, cb: Callable[..., Any]) -> Any:
        sub = bus.on(event_name, cb)
        self._subs.append(sub)
        return sub

    def track_timer(self, tmr: Any) -> Any:
        self._timers.append(tmr)
        return tmr

    def _on_unit_destroyed(self, destroyed_unit: Any = None, *_args: Any) -> None:
        if destroyed_unit is self.unit:
            self.destroy()

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        for sub in self._subs:
            try:
                sub.remove()
            except Exception:
                pass
        self._subs.clear()
        for t in self._timers:
            try:
                t.remove()
            except Exception:
                pass
        self._timers.clear()


__all__ = ["HeroController", "HeroProfile", "SLOT_MAP"]
