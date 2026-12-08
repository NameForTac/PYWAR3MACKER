# -*- coding: utf-8 -*-
"""
gameplay/heroes/h12_pyromancer.py — 12. 炙炎召唤师 · 凯尔（Hblm）
独有规则：无上限焚世余烬叠层 + 群体传染 + 炎爆按层数核爆 + 不朽凤凰涅槃！
"""
from __future__ import annotations

from typing import Dict

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c07_skill import CastContext, SkillSpec, TargetType
from combat.c14_geometry import telegraph
from core import Unit, terrain, unit_pool
from core.m16_effect_pool import effect_pool
from gameplay.heroes.base import HeroController, HeroProfile


class PyromancerController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h12_pyromancer",
        name="凯尔",
        title="炙炎召唤师",
        unit_type="Hblm",
        primary_attr="智力",
        base_hp=1160.0,
        base_mp=600.0,
        base_atk=78.0,
        base_armor=5.0,
    )

    def _on_setup(self) -> None:
        self.ember_stacks: Dict[int, int] = {}

    def add_ember(self, target: any, stacks: int = 1) -> int:
        tid = id(target)
        cur = self.ember_stacks.get(tid, 0) + max(1, stacks)
        self.ember_stacks[tid] = cur
        BuffManager.of(target).add(
            BuffSpec(
                buff_id="h12_ember", name="焚世余烬", duration_ms=8000, polarity="negative",
                max_stacks=999, interval_ms=1000,
                on_tick=lambda b, _s=cur: deal_damage(self.unit, b.target, 0.25 * float(self.unit.get("智力")) * _s, kind=DamageKind.MAGICAL, can_crit=False),
            ),
            source=self.unit,
        )
        return cur

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_q(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 260.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            telegraph.spawn_circle(tx, ty, 340.0, duration_ms=400)
            dmg = 1.6 * float(self.unit.get("智力")) * 3.0
            for e in units_in_circle(tx, ty, 340.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, e, dmg, kind=DamageKind.MAGICAL)
                self.add_ember(e, 3)

        def cast_w(ctx: CastContext) -> None:
            tgt = ctx.target
            if tgt is None:
                cands = units_in_circle(self.unit.x, self.unit.y, 850.0, enemy_of=self.unit.owner)
                tgt = cands[0] if cands else None
            if tgt is None:
                return
            st = self.ember_stacks.get(id(tgt), 0)
            dmg = 3.0 * float(self.unit.get("智力")) * (1.0 + 0.12 * st)
            deal_damage(self.unit, tgt, dmg, kind=DamageKind.MAGICAL)
            self.add_ember(tgt, 2)

        def cast_e(ctx: CastContext) -> None:
            tgt = ctx.target
            if tgt is None:
                cands = units_in_circle(self.unit.x, self.unit.y, 750.0, enemy_of=self.unit.owner)
                tgt = cands[0] if cands else None
            if tgt is None:
                return
            st = max(1, self.ember_stacks.get(id(tgt), 0))
            for e in units_in_circle(tgt.x, tgt.y, 480.0, enemy_of=self.unit.owner):
                if e is not tgt:
                    self.add_ember(e, st)

        def cast_f(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 480.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            terrain.move_unit_safe(self.unit, tx, ty, check_cliff=False)
            for e in units_in_circle(tx, ty, 260.0, enemy_of=self.unit.owner):
                self.add_ember(e, 2)

        def cast_r(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 220.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            phx = unit_pool.acquire(self.unit.owner.id, "hphx", tx, ty, 0.0)
            phx.set("攻击", max(200.0, float(self.unit.get("智力")) * 2.5))
            effect_pool.play_once(r"Abilities\Spells\Other\Doom\DoomDeath.mdl", tx, ty, duration_ms=900)
            for e in units_in_circle(tx, ty, 460.0, enemy_of=self.unit.owner):
                st = self.ember_stacks.get(id(e), 0)
                deal_damage(self.unit, e, (2.5 + 0.5 * st) * float(self.unit.get("智力")), kind=DamageKind.MAGICAL)

        return {
            "D": SkillSpec("h12_d", "焚世余烬", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.PASSIVE, desc="所有火焰伤害无上限叠加焚世余烬灼烧"),
            "Q": SkillSpec("h12_q", "烈焰风暴", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.AOE, cooldown_ms=6000, mana_cost=55.0, aoe_radius=340.0, on_cast=cast_q),
            "W": SkillSpec("h12_w", "焚世炎爆", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.UNIT, cooldown_ms=6500, mana_cost=50.0, cast_range=850.0, on_cast=cast_w),
            "E": SkillSpec("h12_e", "火海蔓延", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.UNIT, cooldown_ms=8000, mana_cost=45.0, cast_range=750.0, on_cast=cast_e),
            "F": SkillSpec("h12_f", "烈焰闪现", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=8000, mana_cost=35.0, cast_range=700.0, on_cast=cast_f),
            "R": SkillSpec("h12_r", "不朽凤凰涅槃", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=28000, mana_cost=150.0, cast_range=650.0, on_cast=cast_r),
        }
