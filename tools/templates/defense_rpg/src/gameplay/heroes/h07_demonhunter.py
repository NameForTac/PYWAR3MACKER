# -*- coding: utf-8 -*-
"""
gameplay/heroes/h07_demonhunter.py — 07. 噬魂猎魔人 · 维拉（Edem）
独有规则：近/远双形态零 CD 切换，每次切态爆发暗影冲击并立即重置 Q 冷却！
"""
from __future__ import annotations

import math
from typing import Dict

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c06_missile import Missile
from combat.c07_skill import CastContext, SkillSpec, TargetType
from combat.c13_mover import MotionPriority, mover_manager
from core.m16_effect_pool import effect_pool
from gameplay.heroes.base import HeroController, HeroProfile


class DemonHunterController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h07_demonhunter",
        name="维拉",
        title="噬魂猎魔人",
        unit_type="Edem",
        primary_attr="敏捷",
        base_hp=1280.0,
        base_mp=380.0,
        base_atk=98.0,
        base_armor=7.0,
    )

    def _on_setup(self) -> None:
        self.stance: str = "melee"  # "melee" | "ranged"
        self._apply_stance_mods()

    def _apply_stance_mods(self) -> None:
        if hasattr(self.unit, "_attr_ctx"):
            self.unit._attr_ctx().remove_modifiers_by_source("h07:stance")
        if self.stance == "melee":
            self.unit.add_modifier({"吸血": 0.30, "减伤": 0.25}, source="h07:stance")
        else:
            self.unit.add_modifier({"物理暴击伤害": 0.25, "物理暴击率": 0.12}, source="h07:stance")

    def toggle_stance(self) -> str:
        self.stance = "ranged" if self.stance == "melee" else "melee"
        self._apply_stance_mods()
        # D 双态暗影共鸣：切态爆发 320 码暗影冲击 + 立即重置 Q 冷却 + 4s 攻速+80%
        dmg = 1.8 * float(self.unit.get("敏捷"))
        for e in units_in_circle(self.unit.x, self.unit.y, 320.0, enemy_of=self.unit.owner):
            deal_damage(self.unit, e, dmg, kind=DamageKind.MAGICAL)
        q_sk = self.skill("Q")
        if q_sk is not None:
            q_sk.reset_cooldown()
        BuffManager.of(self.unit).add(
            BuffSpec(buff_id="h07_resonance", name="双态暗影共鸣", duration_ms=4000, modifiers={"攻速": 0.80}),
            source=self.unit,
        )
        return self.stance

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_q(ctx: CastContext) -> None:
            atk = float(self.unit.get("攻击"))
            if self.stance == "melee":
                for _ in range(2):
                    for e in units_in_circle(self.unit.x, self.unit.y, 300.0, enemy_of=self.unit.owner):
                        deal_damage(self.unit, e, 1.6 * atk, kind=DamageKind.PHYSICAL)
            else:
                tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 500.0
                ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
                base_ang = math.atan2(ty - self.unit.y, tx - self.unit.x)
                for deg in (-20, -10, 0, 10, 20):
                    ang = base_ang + math.radians(deg)
                    Missile.launch_line(
                        self.unit, self.unit.x + math.cos(ang) * 850.0, self.unit.y + math.sin(ang) * 850.0,
                        speed=1200.0, radius=65.0, max_distance=850.0, pierce=0,
                        on_hit=lambda _m, t, _a=atk: deal_damage(self.unit, t, 1.5 * _a, kind=DamageKind.PHYSICAL),
                    )

        def cast_w(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 420.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            if self.stance == "melee":
                mover_manager.leap(
                    self.unit, tx, ty, duration_ms=420, arc_height=200.0, priority=MotionPriority.NORMAL,
                    on_finish=lambda _m: [
                        deal_damage(self.unit, e, 2.0 * float(self.unit.get("攻击")), kind=DamageKind.PHYSICAL)
                        for e in units_in_circle(self.unit.x, self.unit.y, 260.0, enemy_of=self.unit.owner)
                    ],
                )
            else:
                ang = math.atan2(ty - self.unit.y, tx - self.unit.x) + math.pi
                mover_manager.leap(
                    self.unit, self.unit.x + math.cos(ang) * 380.0, self.unit.y + math.sin(ang) * 380.0,
                    duration_ms=360, arc_height=140.0, priority=MotionPriority.NORMAL,
                )
                for e in units_in_circle(self.unit.x, self.unit.y, 280.0, enemy_of=self.unit.owner):
                    deal_damage(self.unit, e, 1.8 * float(self.unit.get("敏捷")), kind=DamageKind.MAGICAL)

        def cast_e(ctx: CastContext) -> None:
            tgt = ctx.target
            if tgt is None:
                cands = units_in_circle(self.unit.x, self.unit.y, 700.0, enemy_of=self.unit.owner)
                tgt = cands[0] if cands else None
            if tgt is not None:
                BuffManager.of(tgt).add(
                    BuffSpec(buff_id="h07_mark", name="暗影猎魔印", duration_ms=10000, polarity="negative", modifiers={"护甲": -15.0}),
                    source=self.unit,
                )

        def cast_f(ctx: CastContext) -> None:
            self.toggle_stance()

        def cast_r(ctx: CastContext) -> None:
            BuffManager.of(self.unit).add(
                BuffSpec(
                    buff_id="h07_awaken", name="恶魔猎手觉醒", duration_ms=12000,
                    modifiers={"吸血": 0.35, "物理暴击率": 0.35, "物理暴击伤害": 0.65, "攻速": 0.80},
                ),
                source=self.unit,
            )
            effect_pool.play_once(r"Abilities\Spells\NightElf\Metamorphosis\MetamorphosisTarget.mdl", self.unit.x, self.unit.y, duration_ms=800)

        return {
            "D": SkillSpec("h07_d", "双态暗影共鸣", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.PASSIVE, desc="切态爆发暗影冲击、重置Q冷却并获4s+80%攻速"),
            "Q": SkillSpec("h07_q", "刃舞/魔弩齐射", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=4500, mana_cost=35.0, on_cast=cast_q),
            "W": SkillSpec("h07_w", "影跃斩/撤步雷阵", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=7000, mana_cost=45.0, on_cast=cast_w),
            "E": SkillSpec("h07_e", "暗影猎魔印", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.UNIT, cooldown_ms=8000, mana_cost=40.0, cast_range=700.0, on_cast=cast_e),
            "F": SkillSpec("h07_f", "武器形态切换", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=800, mana_cost=0.0, on_cast=cast_f),
            "R": SkillSpec("h07_r", "恶魔猎手觉醒", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=24000, mana_cost=110.0, on_cast=cast_r),
        }
