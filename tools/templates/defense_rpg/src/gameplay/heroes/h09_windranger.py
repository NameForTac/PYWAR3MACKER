# -*- coding: utf-8 -*-
"""
gameplay/heroes/h09_windranger.py — 09. 苍穹猎手 · 风行者（Nbrn）
独有规则：风神律动——移速上限 1000，超额移速实时转暴击伤害与最多 9 支分裂箭！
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
from combat.c14_geometry import units_in_line
from core.m05_timer import loop as timer_loop
from gameplay.heroes.base import HeroController, HeroProfile


class WindRangerController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h09_windranger",
        name="风行者",
        title="苍穹猎手",
        unit_type="Nbrn",
        primary_attr="敏捷",
        base_hp=1150.0,
        base_mp=420.0,
        base_atk=92.0,
        base_armor=6.0,
    )

    def _on_setup(self) -> None:
        self.split_arrow_count: int = 1
        self.unit.set("移速", 420.0)
        self.track_timer(timer_loop(500, self._sync_wind_rhythm))
        self._sync_wind_rhythm()

    def _sync_wind_rhythm(self, _t: any = None) -> None:
        if self._destroyed or not self.unit.is_alive():
            return
        ms = min(1000.0, float(self.unit.get("移速")))
        steps = max(0, int((ms - 320.0) // 50.0))
        self.split_arrow_count = min(9, 1 + steps)
        crit_dmg = round(steps * 0.18, 2)
        if hasattr(self.unit, "_attr_ctx"):
            self.unit._attr_ctx().remove_modifiers_by_source("h09:wind_rhythm")
        if crit_dmg > 0.0:
            self.unit.add_modifier({"物理暴击伤害": crit_dmg}, source="h09:wind_rhythm")

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_q(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 800.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            dmg = 2.6 * float(self.unit.get("攻击")) + 2.0 * float(self.unit.get("移速"))
            for e in units_in_line(self.unit.x, self.unit.y, tx, ty, 140.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, e, dmg, kind=DamageKind.PHYSICAL)

        def cast_w(ctx: CastContext) -> None:
            BuffManager.of(self.unit).add(
                BuffSpec(buff_id="h09_windwalk", name="风之步", duration_ms=6000, modifiers={"移速": 550.0}),
                source=self.unit,
            )
            self._sync_wind_rhythm()

        def cast_e(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 300.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            for e in units_in_circle(tx, ty, 320.0, enemy_of=self.unit.owner):
                mover_manager.pull(e, tx, ty, speed=620.0, duration_ms=350)
                StateManager.of(e).add_state(UnitState.SILENCE, duration_ms=3000, source="h09_vortex")

        def cast_f(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x - 450.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            mover_manager.leap(self.unit, tx, ty, duration_ms=360, arc_height=180.0, priority=MotionPriority.NORMAL)
            BuffManager.of(self.unit).add(
                BuffSpec(buff_id="h09_leap_crit", name="疾风蓄势", duration_ms=2000, modifiers={"物理暴击率": 1.0, "移速": 300.0}),
                source=self.unit,
            )

        def cast_r(ctx: CastContext) -> None:
            ticks = [0]

            def _volley(t: any) -> None:
                ticks[0] += 1
                if self._destroyed or not self.unit.is_alive() or ticks[0] > 15:
                    t.remove()
                    return
                atk = float(self.unit.get("攻击"))
                count = max(5, self.split_arrow_count)
                for i in range(count):
                    ang = (2.0 * math.pi * i) / count
                    Missile.launch_line(
                        self.unit, self.unit.x + math.cos(ang) * 700.0, self.unit.y + math.sin(ang) * 700.0,
                        speed=1300.0, radius=65.0, max_distance=700.0, pierce=0,
                        on_hit=lambda _m, e, _a=atk: deal_damage(self.unit, e, 1.3 * _a, kind=DamageKind.PHYSICAL),
                    )

            self.track_timer(timer_loop(400, _volley))

        return {
            "D": SkillSpec("h09_d", "风神律动", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.PASSIVE, desc="移速>320每50点+18%暴伤与+1分裂箭(最高9箭)"),
            "Q": SkillSpec("h09_q", "苍穹贯风箭", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=5500, mana_cost=45.0, cast_range=1100.0, on_cast=cast_q),
            "W": SkillSpec("h09_w", "风之步", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=10000, mana_cost=40.0, on_cast=cast_w),
            "E": SkillSpec("h09_e", "风缚漩涡", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.AOE, cooldown_ms=9000, mana_cost=55.0, aoe_radius=320.0, on_cast=cast_e),
            "F": SkillSpec("h09_f", "疾风后跃", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=6500, mana_cost=30.0, cast_range=500.0, on_cast=cast_f),
            "R": SkillSpec("h09_r", "万箭穿云阵", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=22000, mana_cost=120.0, on_cast=cast_r),
        }
