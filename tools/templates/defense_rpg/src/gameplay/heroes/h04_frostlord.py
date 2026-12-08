# -*- coding: utf-8 -*-
"""
gameplay/heroes/h04_frostlord.py — 04. 霜狱领主 · 亡霜（Udea）
独有规则：霜之哀伤吸魂永久叠全属性 + 深度冻结 + 碎冰二次连锁爆破！
"""
from __future__ import annotations

import math
from typing import Dict

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageContext, DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c07_skill import CastContext, SkillSpec, TargetType
from combat.c12_state import StateManager, UnitState
from combat.c13_mover import MotionPriority, mover_manager
from core.m05_timer import loop as timer_loop
from core.m16_effect_pool import effect_pool
from gameplay.heroes.base import HeroController, HeroProfile


class FrostLordController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h04_frostlord",
        name="亡霜",
        title="霜狱领主",
        unit_type="Udea",
        primary_attr="智力",
        base_hp=1450.0,
        base_mp=520.0,
        base_atk=86.0,
        base_armor=9.0,
    )

    def _on_setup(self) -> None:
        self.frost_souls: int = 0
        self.listen("combat:unit_killed", self._on_nearby_kill)
        self.listen("combat:damaged", self._on_ice_armor_hit)

    def _on_nearby_kill(self, _killer: any, victim: any = None, *_args: any) -> None:
        if self._destroyed or victim is None or victim is self.unit:
            return
        if victim.owner.id == self.unit.owner.id:
            return
        if math.hypot(victim.x - self.unit.x, victim.y - self.unit.y) <= 700.0:
            self.frost_souls += 1
            if hasattr(self.unit, "_attr_ctx"):
                self.unit._attr_ctx().remove_modifiers_by_source("h04:souls")
            self.unit.add_modifier(
                {
                    "力量": 3.0 * self.frost_souls,
                    "敏捷": 3.0 * self.frost_souls,
                    "智力": 3.0 * self.frost_souls,
                    "技能增强": min(2.0, 0.002 * self.frost_souls),
                },
                source="h04:souls",
            )

    def _on_ice_armor_hit(self, ctx: DamageContext) -> None:
        if ctx.target is self.unit and ctx.source is not None and BuffManager.of(self.unit).has("h04_ice_armor"):
            StateManager.of(ctx.source).add_state(UnitState.ROOT, duration_ms=1500, source="h04_ice_reflect")

    def _freeze_target(self, target: any, duration_ms: int = 3000) -> None:
        StateManager.of(target).add_state(UnitState.ROOT, duration_ms=duration_ms, source="h04_freeze")
        BuffManager.of(target).add(
            BuffSpec(buff_id="h04_frozen", name="深度冻结", duration_ms=duration_ms, polarity="negative", modifiers={"护甲": -8.0}),
            source=self.unit,
        )

    def _shatter_at(self, tx: float, ty: float, radius: float = 380.0, mult: float = 1.0) -> int:
        frozen_list = [e for e in units_in_circle(tx, ty, radius, enemy_of=self.unit.owner) if BuffManager.of(e).has("h04_frozen")]
        intel = float(self.unit.get("智力"))
        dmg = max(50.0, 3.2 * intel * mult)
        for fz in frozen_list:
            effect_pool.play_once(r"Abilities\Spells\Undead\FrostNova\FrostNovaTarget.mdl", fz.x, fz.y, duration_ms=500)
            for splash in units_in_circle(fz.x, fz.y, 220.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, splash, dmg, kind=DamageKind.MAGICAL)
        return len(frozen_list)

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_q(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 220.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            effect_pool.play_once(r"Abilities\Spells\Undead\FrostNova\FrostNovaTarget.mdl", tx, ty, duration_ms=700)
            dmg = 2.2 * float(self.unit.get("智力")) + 1.5 * float(self.unit.get("力量"))
            for e in units_in_circle(tx, ty, 300.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, e, dmg, kind=DamageKind.MAGICAL)
                self._freeze_target(e, 3000)

        def cast_w(ctx: CastContext) -> None:
            tgt = ctx.target if ctx.target is not None else self.unit
            shield = max(250.0, float(tgt.max_life) * 0.30)
            BuffManager.of(tgt).add(
                BuffSpec(buff_id="h04_ice_armor", name="寒冰魔甲", duration_ms=12000, modifiers={"护盾": shield, "护甲": 35.0}),
                source=self.unit,
            )

        def cast_e(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 200.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            self._shatter_at(tx, ty, 380.0, 1.0)

        def cast_f(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 480.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            ang = math.atan2(ty - self.unit.y, tx - self.unit.x)
            dist = min(650.0, max(120.0, math.hypot(tx - self.unit.x, ty - self.unit.y)))
            mover_manager.dash(
                self.unit, ang, dist, duration_ms=360, priority=MotionPriority.NORMAL, hit_radius=150.0,
                on_hit=lambda _m, e: self._freeze_target(e, 1800),
            )

        def cast_r(ctx: CastContext) -> None:
            ticks = [0]

            def _blizzard_tick(t: any) -> None:
                ticks[0] += 1
                if self._destroyed or not self.unit.is_alive() or ticks[0] > 8:
                    t.remove()
                    return
                dmg = 1.8 * float(self.unit.get("智力"))
                for e in units_in_circle(self.unit.x, self.unit.y, 600.0, enemy_of=self.unit.owner):
                    deal_damage(self.unit, e, dmg, kind=DamageKind.MAGICAL)
                    self._freeze_target(e, 2000)
                if ticks[0] % 2 == 0:
                    self._shatter_at(self.unit.x, self.unit.y, 600.0, 0.70)

            self.track_timer(timer_loop(1000, _blizzard_tick))

        return {
            "D": SkillSpec("h04_d", "霜之哀伤", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.PASSIVE, desc="700码每死1怪吸1霜魂，永久+3全属性"),
            "Q": SkillSpec("h04_q", "霜冻新星", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.AOE, cooldown_ms=5000, mana_cost=45.0, aoe_radius=300.0, on_cast=cast_q),
            "W": SkillSpec("h04_w", "寒冰魔甲", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=10000, mana_cost=50.0, on_cast=cast_w),
            "E": SkillSpec("h04_e", "碎冰处决", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.AOE, cooldown_ms=6500, mana_cost=55.0, aoe_radius=380.0, on_cast=cast_e),
            "F": SkillSpec("h04_f", "霜径滑行", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=8000, mana_cost=35.0, cast_range=650.0, on_cast=cast_f),
            "R": SkillSpec("h04_r", "永冬降临", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=24000, mana_cost=140.0, on_cast=cast_r),
        }
