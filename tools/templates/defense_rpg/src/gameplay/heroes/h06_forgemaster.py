# -*- coding: utf-8 -*-
"""
gameplay/heroes/h06_forgemaster.py — 06. 雷霆锻造师 · 穆拉丁（Hmkg）
独有规则：雷霆铁砧——杀怪攒锻造充能，局内永久强化自己/队友装备属性，泰坦巨像霸体顺劈！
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
from core import lightning_pool
from core.m20_camera import camera
from gameplay.heroes.base import HeroController, HeroProfile


class ThunderForgemasterController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h06_forgemaster",
        name="穆拉丁",
        title="雷霆锻造师",
        unit_type="Hmkg",
        primary_attr="力量",
        base_hp=1650.0,
        base_mp=400.0,
        base_atk=94.0,
        base_armor=11.0,
    )

    def _on_setup(self) -> None:
        self.kill_counter: int = 0
        self.forge_charges: int = 1
        self.forge_applied: int = 0
        self.listen("combat:unit_killed", self._on_kill_charge)
        self.listen("combat:damaged", self._on_attack_lightning)

    def _on_kill_charge(self, killer: any, _victim: any = None, *_args: any) -> None:
        if killer is self.unit:
            self.kill_counter += 1
            if self.kill_counter >= 25:
                self.kill_counter = 0
                self.forge_charges += 1

    def _on_attack_lightning(self, ctx: DamageContext) -> None:
        if ctx.source is None or ctx.cancelled or ctx.extra.get("from_h06_fx"):
            return
        if BuffManager.of(ctx.source).has("h06_rune_enchant"):
            dmg = 0.9 * float(ctx.source.get("攻击"))
            for e in units_in_circle(ctx.target.x, ctx.target.y, 400.0, enemy_of=ctx.source.owner)[:3]:
                lightning_pool.acquire_between("CLPB", ctx.source, e, duration_ms=240)
                deal_damage(ctx.source, e, dmg, kind=DamageKind.MAGICAL, extra={"from_h06_fx": True})

    def apply_forge_buff(self, target: any) -> bool:
        if self.forge_charges <= 0 or self.forge_applied >= 12:
            return False
        self.forge_charges -= 1
        self.forge_applied += 1
        atk_add = max(20.0, float(target.get("攻击")) * 0.08)
        target.add_modifier({"攻击": round(atk_add, 1), "护甲": 4.0}, source=f"h06:forge:{self.forge_applied}")
        return True

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_d(ctx: CastContext) -> None:
            self.apply_forge_buff(ctx.target if ctx.target is not None else self.unit)

        def cast_q(ctx: CastContext) -> None:
            cands = units_in_circle(self.unit.x, self.unit.y, 650.0, enemy_of=self.unit.owner)
            dmg = 2.5 * float(self.unit.get("力量"))
            prev = self.unit
            for e in cands[:5]:
                lightning_pool.acquire_between("CLPB", prev, e, duration_ms=300)
                deal_damage(self.unit, e, dmg, kind=DamageKind.MAGICAL)
                StateManager.of(e).add_state(UnitState.STUN, duration_ms=1200, source="h06_hammer")
                prev = e

        def cast_w(ctx: CastContext) -> None:
            dmg = 2.0 * float(self.unit.get("攻击")) + 2.5 * float(self.unit.get("力量"))
            for e in units_in_circle(self.unit.x, self.unit.y, 340.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, e, dmg, kind=DamageKind.PHYSICAL)
                StateManager.of(e).add_state(UnitState.STUN, duration_ms=1500, source="h06_clap")
            camera.shake(10.0, 280)

        def cast_e(ctx: CastContext) -> None:
            tgt = ctx.target if ctx.target is not None else self.unit
            BuffManager.of(tgt).add(
                BuffSpec(buff_id="h06_rune_enchant", name="符文雷霆附魔", duration_ms=15000, modifiers={"攻速": 0.35}),
                source=self.unit,
            )

        def cast_f(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 500.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            ang = math.atan2(ty - self.unit.y, tx - self.unit.x)
            dist = min(650.0, max(120.0, math.hypot(tx - self.unit.x, ty - self.unit.y)))
            mover_manager.dash(
                self.unit, ang, dist, duration_ms=380, priority=MotionPriority.NORMAL, hit_radius=140.0,
                on_hit=lambda _m, e: (
                    deal_damage(self.unit, e, 1.8 * float(self.unit.get("力量")), kind=DamageKind.PHYSICAL),
                    BuffManager.of(e).add(
                        BuffSpec(buff_id="h06_shred", name="雷神破甲", duration_ms=5000, polarity="negative", modifiers={"护甲": -10.0}),
                        source=self.unit,
                    ),
                ),
            )

        def cast_r(ctx: CastContext) -> None:
            StateManager.of(self.unit).add_state(UnitState.UNSTOPPABLE, duration_ms=14000, source="h06_titan")
            BuffManager.of(self.unit).add(
                BuffSpec(buff_id="h06_titan", name="泰坦雷神巨像", duration_ms=14000, modifiers={"护甲": 60.0, "攻击": float(self.unit.get("攻击")) * 0.60}),
                source=self.unit,
            )
            camera.shake(14.0, 400)

        return {
            "D": SkillSpec("h06_d", "雷霆铁砧", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=1000, on_cast=cast_d, desc="每杀25怪获1层锻造，永久+8%装备属性"),
            "Q": SkillSpec("h06_q", "弹射雷霆锤", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.UNIT, cooldown_ms=5000, mana_cost=45.0, cast_range=650.0, on_cast=cast_q),
            "W": SkillSpec("h06_w", "震地雷击", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=7500, mana_cost=55.0, on_cast=cast_w),
            "E": SkillSpec("h06_e", "符文雷霆附魔", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=12000, mana_cost=50.0, on_cast=cast_e),
            "F": SkillSpec("h06_f", "雷神突进", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=8000, mana_cost=40.0, cast_range=650.0, on_cast=cast_f),
            "R": SkillSpec("h06_r", "泰坦雷神巨像", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=25000, mana_cost=120.0, on_cast=cast_r),
        }
