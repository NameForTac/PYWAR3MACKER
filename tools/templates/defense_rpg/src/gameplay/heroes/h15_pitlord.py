# -*- coding: utf-8 -*-
"""
gameplay/heroes/h15_pitlord.py — 15. 末日魔将 · 玛诺洛斯（Nplh）
独有规则：深渊吞噬——击杀永久增加生命与顺劈半径(180→480码)，黑洞吸怪一刀半屏清屏！
"""
from __future__ import annotations

from typing import Dict

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageContext, DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c07_skill import CastContext, SkillSpec, TargetType
from combat.c12_state import StateManager, UnitState
from combat.c13_mover import mover_manager
from combat.c14_geometry import telegraph
from core.m20_camera import camera
from gameplay.heroes.base import HeroController, HeroProfile


class PitLordController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h15_pitlord",
        name="玛诺洛斯",
        title="末日魔将",
        unit_type="Nplh",
        primary_attr="力量",
        base_hp=1850.0,
        base_mp=420.0,
        base_atk=104.0,
        base_armor=11.0,
    )

    def _on_setup(self) -> None:
        self.devour_kills: int = 0
        self.cleave_radius: float = 180.0
        self.listen("combat:unit_killed", self._on_devour_kill)
        self.listen("combat:damaged", self._on_cleave_hit)

    def _on_devour_kill(self, killer: any, _victim: any = None, *_args: any) -> None:
        if killer is self.unit:
            self.devour_kills += 1
            self.cleave_radius = min(480.0, 180.0 + self.devour_kills * 2.5)
            hp_bonus = round(self.PROFILE.base_hp * 0.0015 * self.devour_kills, 1)
            if hasattr(self.unit, "_attr_ctx"):
                self.unit._attr_ctx().remove_modifiers_by_source("h15:devour")
            if hp_bonus > 0.0:
                self.unit.add_modifier({"生命上限": hp_bonus}, source="h15:devour")

    def _on_cleave_hit(self, ctx: DamageContext) -> None:
        if ctx.source is not self.unit or ctx.cancelled or ctx.extra.get("from_h15_cleave"):
            return
        if ctx.kind == DamageKind.PHYSICAL:
            cleave_dmg = float(ctx.final_damage) * 0.65
            for e in units_in_circle(self.unit.x, self.unit.y, self.cleave_radius, enemy_of=self.unit.owner):
                if e is not ctx.target:
                    deal_damage(self.unit, e, cleave_dmg, kind=DamageKind.PHYSICAL, can_crit=False, extra={"from_h15_cleave": True})

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_q(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 280.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            telegraph.spawn_circle(tx, ty, 380.0, duration_ms=500)
            dmg = 1.8 * float(self.unit.get("力量")) * 4.0
            for e in units_in_circle(tx, ty, 380.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, e, dmg, kind=DamageKind.MAGICAL)
                BuffManager.of(e).add(
                    BuffSpec(buff_id="h15_fire_shred", name="末日破甲", duration_ms=5000, polarity="negative", modifiers={"护甲": -25.0}),
                    source=self.unit,
                )

        def cast_w(ctx: CastContext) -> None:
            dmg = 2.5 * float(self.unit.get("攻击"))
            for e in units_in_circle(self.unit.x, self.unit.y, 480.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, e, dmg, kind=DamageKind.PHYSICAL)
                BuffManager.of(e).add(
                    BuffSpec(buff_id="h15_howl", name="深渊恐嚎", duration_ms=6000, polarity="negative", modifiers={"攻击": -float(e.get("攻击")) * 0.45}),
                    source=self.unit,
                )
            camera.shake(10.0, 260)

        def cast_e(ctx: CastContext) -> None:
            BuffManager.of(self.unit).add(
                BuffSpec(buff_id="h15_abyss_armor", name="深渊魔甲", duration_ms=8000, modifiers={"减伤": 0.40, "反伤": 0.80}),
                source=self.unit,
            )

        def cast_f(ctx: CastContext) -> None:
            for e in units_in_circle(self.unit.x, self.unit.y, 600.0, enemy_of=self.unit.owner):
                mover_manager.pull(e, self.unit.x, self.unit.y, speed=820.0, duration_ms=360)
                StateManager.of(e).add_state(UnitState.STUN, duration_ms=1200, source="h15_pull")

        def cast_r(ctx: CastContext) -> None:
            StateManager.of(self.unit).add_state(UnitState.UNSTOPPABLE, duration_ms=16000, source="h15_demon")
            BuffManager.of(self.unit).add(
                BuffSpec(buff_id="h15_demon_lord", name="末日魔神降临", duration_ms=16000, modifiers={"攻击": float(self.unit.get("攻击")) * 0.80}),
                source=self.unit,
            )
            camera.shake(18.0, 480)

        return {
            "D": SkillSpec("h15_d", "深渊吞噬", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.PASSIVE, desc="每杀1怪永久增生命并扩大顺劈半径(180→480码)"),
            "Q": SkillSpec("h15_q", "末日火雨", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.AOE, cooldown_ms=7000, mana_cost=55.0, aoe_radius=380.0, on_cast=cast_q),
            "W": SkillSpec("h15_w", "深渊恐嚎", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=9000, mana_cost=45.0, on_cast=cast_w),
            "E": SkillSpec("h15_e", "深渊魔甲", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=11000, mana_cost=50.0, on_cast=cast_e),
            "F": SkillSpec("h15_f", "深渊黑洞吞噬", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=10000, mana_cost=60.0, on_cast=cast_f),
            "R": SkillSpec("h15_r", "末日魔神降临", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=26000, mana_cost=140.0, on_cast=cast_r),
        }
