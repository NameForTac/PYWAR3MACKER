# -*- coding: utf-8 -*-
"""
gameplay/heroes/h10_earthshaker.py — 10. 大地撼动者 · 凯恩（Otch）
独有规则：裂地晶脉 + 500% 巨力图腾 + 怪越多伤害平方级爆炸的大地共鸣核爆！
"""
from __future__ import annotations

import math
from typing import Dict, List, Tuple

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c07_skill import CastContext, SkillSpec, TargetType
from combat.c12_state import StateManager, UnitState
from combat.c13_mover import MotionPriority, mover_manager
from combat.c14_geometry import units_in_line
from core.m16_effect_pool import effect_pool
from core.m20_camera import camera
from gameplay.heroes.base import HeroController, HeroProfile


class EarthShakerController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h10_earthshaker",
        name="凯恩",
        title="大地撼动者",
        unit_type="Otch",
        primary_attr="力量",
        base_hp=1700.0,
        base_mp=420.0,
        base_atk=96.0,
        base_armor=10.0,
    )

    def _on_setup(self) -> None:
        self.veins: List[Tuple[float, float]] = []

    def _lay_vein(self, x: float, y: float) -> None:
        self.veins.append((float(x), float(y)))
        if len(self.veins) > 6:
            self.veins.pop(0)
        effect_pool.play_once(r"Abilities\Spells\Orc\WarStomp\WarStompCaster.mdl", x, y, duration_ms=800)

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_q(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 600.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            self._lay_vein(self.unit.x, self.unit.y)
            dmg = 2.4 * float(self.unit.get("力量"))
            for e in units_in_line(self.unit.x, self.unit.y, tx, ty, 160.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, e, dmg, kind=DamageKind.PHYSICAL)
                StateManager.of(e).add_state(UnitState.STUN, duration_ms=1500, source="h10_fissure")

        def cast_w(ctx: CastContext) -> None:
            self._lay_vein(self.unit.x, self.unit.y)
            dmg = 5.0 * float(self.unit.get("攻击"))
            cands = units_in_circle(self.unit.x, self.unit.y, 240.0, enemy_of=self.unit.owner)
            if cands:
                deal_damage(self.unit, cands[0], dmg, kind=DamageKind.PHYSICAL)
            for e in cands:
                StateManager.of(e).add_state(UnitState.STUN, duration_ms=1000, source="h10_totem")

        def cast_e(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 600.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            ang = math.atan2(ty - self.unit.y, tx - self.unit.x)
            dist = min(750.0, max(120.0, math.hypot(tx - self.unit.x, ty - self.unit.y)))
            StateManager.of(self.unit).add_state(UnitState.UNSTOPPABLE, duration_ms=1800, source="h10_charge")
            mover_manager.dash(
                self.unit, ang, dist, duration_ms=420, priority=MotionPriority.NORMAL, hit_radius=160.0,
                on_hit=lambda _m, e: StateManager.of(e).add_state(UnitState.STUN, duration_ms=1500, source="h10_charge_hit"),
            )

        def cast_f(ctx: CastContext) -> None:
            self._lay_vein(self.unit.x, self.unit.y)
            cnt = len(units_in_circle(self.unit.x, self.unit.y, 450.0, enemy_of=self.unit.owner))
            pct = min(1.0, 0.20 + 0.03 * cnt)
            BuffManager.of(self.unit).add(
                BuffSpec(buff_id="h10_earth_shield", name="大地护盾", duration_ms=8000, modifiers={"护盾": float(self.unit.max_life) * pct}),
                source=self.unit,
            )

        def cast_r(ctx: CastContext) -> None:
            enemies = units_in_circle(self.unit.x, self.unit.y, 600.0, enemy_of=self.unit.owner)
            str_v = float(self.unit.get("力量"))
            base_dmg = 4.0 * str_v
            echo_dmg = 1.2 * str_v * len(enemies)
            total = base_dmg + echo_dmg
            for e in enemies:
                deal_damage(self.unit, e, total, kind=DamageKind.PHYSICAL)
            self.veins.clear()
            camera.shake(22.0, 600)

        return {
            "D": SkillSpec("h10_d", "裂地晶脉", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.PASSIVE, desc="施放Q/W/F铺设裂地晶脉，减速并增伤"),
            "Q": SkillSpec("h10_q", "裂地冲击波", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=6000, mana_cost=50.0, cast_range=850.0, on_cast=cast_q),
            "W": SkillSpec("h10_w", "巨力图腾", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=5000, mana_cost=35.0, on_cast=cast_w),
            "E": SkillSpec("h10_e", "蛮牛冲撞", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=9000, mana_cost=50.0, cast_range=750.0, on_cast=cast_e),
            "F": SkillSpec("h10_f", "大地护盾", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=11000, mana_cost=45.0, on_cast=cast_f),
            "R": SkillSpec("h10_r", "大地共鸣核爆", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=24000, mana_cost=130.0, on_cast=cast_r),
        }
