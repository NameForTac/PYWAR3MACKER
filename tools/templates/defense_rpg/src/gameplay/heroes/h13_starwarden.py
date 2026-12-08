# -*- coding: utf-8 -*-
"""
gameplay/heroes/h13_starwarden.py — 13. 星界游侠 · 泰兰德（Emoo）
独有规则：朔月/满月双相循环 + 随攻速加速的 4 把环绕月刃 + 满月必暴星陨领域！
"""
from __future__ import annotations

import math
from typing import Dict

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c06_missile import Missile
from combat.c07_skill import CastContext, SkillSpec, TargetType
from combat.c12_state import StateManager, UnitState
from combat.c13_mover import MotionPriority, mover_manager
from core.m05_timer import loop as timer_loop
from core.m16_effect_pool import effect_pool
from gameplay.heroes.base import HeroController, HeroProfile


class StarWardenController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h13_starwarden",
        name="泰兰德",
        title="星界游侠",
        unit_type="Emoo",
        primary_attr="敏捷",
        base_hp=1240.0,
        base_mp=480.0,
        base_atk=90.0,
        base_armor=7.0,
    )

    def _on_setup(self) -> None:
        self.moon_phase: str = "new"  # "new"(朔月) | "full"(满月)
        self._cast_count: int = 0
        self._apply_phase()

    def _apply_phase(self) -> None:
        if hasattr(self.unit, "_attr_ctx"):
            self.unit._attr_ctx().remove_modifiers_by_source("h13:moon_phase")
        if self.moon_phase == "new":
            self.unit.add_modifier({"攻速": 0.60}, source="h13:moon_phase")
        else:
            self.unit.add_modifier({"物理暴击率": 0.40, "法术暴击率": 0.40}, source="h13:moon_phase")

    def toggle_moon_phase(self) -> str:
        self.moon_phase = "full" if self.moon_phase == "new" else "new"
        self._apply_phase()
        return self.moon_phase

    def _tick_phase(self) -> None:
        self._cast_count += 1
        if self._cast_count >= 3:
            self._cast_count = 0
            self.toggle_moon_phase()

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_q(ctx: CastContext) -> None:
            self._tick_phase()
            ticks = [0]

            def _glaive_spin(t: any) -> None:
                ticks[0] += 1
                if self._destroyed or not self.unit.is_alive() or ticks[0] > 16:
                    t.remove()
                    return
                dmg = 1.2 * float(self.unit.get("攻击"))
                for e in units_in_circle(self.unit.x, self.unit.y, 260.0, enemy_of=self.unit.owner):
                    deal_damage(self.unit, e, dmg, kind=DamageKind.PHYSICAL)

            self.track_timer(timer_loop(500, _glaive_spin))

        def cast_w(ctx: CastContext) -> None:
            self._tick_phase()
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 900.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            dist = max(200.0, math.hypot(tx - self.unit.x, ty - self.unit.y))
            mult = min(4.5, 1.5 + (dist / 1200.0) * 3.0)
            dmg = mult * float(self.unit.get("攻击"))
            Missile.launch_line(
                self.unit, tx, ty, speed=1100.0, radius=85.0, max_distance=1200.0, pierce=0,
                on_hit=lambda _m, e, _d=dmg: (
                    deal_damage(self.unit, e, _d, kind=DamageKind.PHYSICAL),
                    StateManager.of(e).add_state(UnitState.STUN, duration_ms=2500, source="h13_arrow"),
                ),
            )

        def cast_e(ctx: CastContext) -> None:
            self._tick_phase()
            BuffManager.of(self.unit).add(
                BuffSpec(
                    buff_id="h13_star_bless", name="星辰祝福", duration_ms=8000,
                    modifiers={"护盾": float(self.unit.max_life) * 0.25, "攻速": 0.50, "移速": 90.0},
                ),
                source=self.unit,
            )

        def cast_f(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 420.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            self.toggle_moon_phase()
            mover_manager.leap(self.unit, tx, ty, duration_ms=360, arc_height=180.0, priority=MotionPriority.NORMAL)
            for e in units_in_circle(self.unit.x, self.unit.y, 550.0, enemy_of=self.unit.owner)[:3]:
                deal_damage(self.unit, e, 2.4 * float(self.unit.get("攻击")), kind=DamageKind.PHYSICAL)

        def cast_r(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            force_c = self.moon_phase == "full"
            dmg = (2.8 * float(self.unit.get("攻击")) + 2.5 * float(self.unit.get("智力"))) * (1.8 if force_c else 1.0)
            effect_pool.play_once(r"Abilities\Spells\NightElf\Starfall\StarfallCaster.mdl", tx, ty, duration_ms=1000)
            for e in units_in_circle(tx, ty, 550.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, e, dmg, kind=DamageKind.MAGICAL)

        return {
            "D": SkillSpec("h13_d", "月相循环", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.PASSIVE, desc="每3次施法切换朔月(+60%攻速)/满月(+40%暴击)"),
            "Q": SkillSpec("h13_q", "环绕月刃", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=9000, mana_cost=50.0, on_cast=cast_q),
            "W": SkillSpec("h13_w", "月神穿星箭", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=6000, mana_cost=45.0, cast_range=1200.0, on_cast=cast_w),
            "E": SkillSpec("h13_e", "星辰祝福", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=12000, mana_cost=55.0, on_cast=cast_e),
            "F": SkillSpec("h13_f", "月光跃步", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=7000, mana_cost=30.0, cast_range=600.0, on_cast=cast_f),
            "R": SkillSpec("h13_r", "月华星陨领域", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.AOE, cooldown_ms=24000, mana_cost=130.0, aoe_radius=550.0, on_cast=cast_r),
        }
