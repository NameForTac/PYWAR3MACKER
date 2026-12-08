# -*- coding: utf-8 -*-
"""
gameplay/heroes/h01_paladin.py — 01. 破晓圣裁官 · 洛萨（Hpal）
独有规则：圣焰熔炉——受击与护盾全部蓄能进熔炉，R 一键引爆全额蓄能造成纯粹圣光核爆！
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
from combat.c14_geometry import telegraph, units_in_cone, units_in_ring
from core.m05_timer import loop as timer_loop
from core.m16_effect_pool import effect_pool
from core.m20_camera import camera
from gameplay.heroes.base import HeroController, HeroProfile


class DawnPaladinController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h01_paladin",
        name="洛萨",
        title="破晓圣裁官",
        unit_type="Hpal",
        primary_attr="力量",
        base_hp=1600.0,
        base_mp=420.0,
        base_atk=90.0,
        base_armor=10.0,
    )

    def _on_setup(self) -> None:
        self.furnace_energy: float = 0.0
        self.listen("combat:damaged", self._on_damaged_charge)

    @property
    def max_furnace(self) -> float:
        return max(500.0, float(self.unit.max_life) * 5.0)

    def add_furnace(self, amount: float) -> None:
        if amount <= 0.0 or self._destroyed:
            return
        self.furnace_energy = min(self.max_furnace, self.furnace_energy + float(amount))
        # 每蓄满 20% 熔炉，自身攻击 +15%
        stacks = int((self.furnace_energy / self.max_furnace) * 5.0)
        if hasattr(self.unit, "_attr_ctx"):
            self.unit._attr_ctx().remove_modifiers_by_source("h01:furnace")
        if stacks > 0:
            bonus_atk = float(self.unit.get("攻击")) * 0.15 * stacks
            self.unit.add_modifier({"攻击": round(bonus_atk, 1)}, source="h01:furnace")

    def _on_damaged_charge(self, ctx: DamageContext) -> None:
        if ctx.target is self.unit and not ctx.cancelled:
            charge = float(ctx.final_damage) + float(ctx.shield_absorbed) * 2.0
            self.add_furnace(charge)

    def build_skills(self) -> Dict[str, SkillSpec]:
        return {
            "D": SkillSpec(
                skill_id="h01_d_furnace",
                name="圣焰熔炉",
                icon=r"ReplaceableTextures\CommandButtons\BTNDevotion.blp",
                target_type=TargetType.PASSIVE,
                hotkey="D",
                desc_fn=lambda _s: f"受击与护盾蓄能进熔炉，每满 20% 攻击 +15%。\n当前蓄能: {self.furnace_energy:.0f} / {self.max_furnace:.0f}",
            ),
            "Q": SkillSpec(
                skill_id="h01_q_slash",
                name="破晓圣斩",
                icon=r"ReplaceableTextures\CommandButtons\BTNHolyBolt.blp",
                target_type=TargetType.POINT,
                hotkey="Q",
                mana_cost=40.0,
                cooldown_ms=4500,
                cast_range=420.0,
                desc="前方 420 码扇形破甲斩击，每命中 1 敌回复 3% 最大生命护盾并充能熔炉。",
                on_cast=self._cast_q,
            ),
            "W": SkillSpec(
                skill_id="h01_w_bastion",
                name="圣光壁垒",
                icon=r"ReplaceableTextures\CommandButtons\BTNDivineIntervention.blp",
                target_type=TargetType.INSTANT,
                hotkey="W",
                mana_cost=60.0,
                cooldown_ms=10000,
                desc="获得 45% 最大生命护盾、霸体 4 秒与 60% 反伤，护盾吸收伤害双倍充能熔炉。",
                on_cast=self._cast_w,
            ),
            "E": SkillSpec(
                skill_id="h01_e_leap",
                name="圣裁跳砸",
                icon=r"ReplaceableTextures\CommandButtons\BTNStormBolt.blp",
                target_type=TargetType.AOE,
                hotkey="E",
                mana_cost=55.0,
                cooldown_ms=8000,
                cast_range=650.0,
                aoe_radius=280.0,
                desc="3D 抛物线跃入目标点，落地造成范围物理伤害与 1.5s 眩晕。",
                on_cast=self._cast_e,
            ),
            "F": SkillSpec(
                skill_id="h01_f_siphon",
                name="圣焰虹吸",
                icon=r"ReplaceableTextures\CommandButtons\BTNInnerFire.blp",
                target_type=TargetType.INSTANT,
                hotkey="F",
                mana_cost=35.0,
                cooldown_ms=7000,
                desc="消耗 30% 熔炉蓄能转为等额生命回复，并引爆 350 码圣焰灼烧环。",
                on_cast=self._cast_f,
            ),
            "R": SkillSpec(
                skill_id="h01_r_judgment",
                name="熔炉终焉审判",
                icon=r"ReplaceableTextures\CommandButtons\BTNResurrection.blp",
                target_type=TargetType.INSTANT,
                hotkey="R",
                mana_cost=120.0,
                cooldown_ms=24000,
                aoe_radius=520.0,
                desc="蓄力 0.5s 清空全部圣焰熔炉，造成 3.0×蓄能 的纯粹圣光核爆与强震屏！",
                on_cast=self._cast_r,
            ),
        }

    def _cast_q(self, ctx: CastContext) -> None:
        u = ctx.caster
        ang = math.atan2(ctx.ty - u.y, ctx.tx - u.x)
        dmg = float(u.get("攻击")) * 1.8 + float(u.get("力量")) * 2.5
        hits = units_in_cone(u.x, u.y, 420.0, ang, math.radians(40.0), enemy_of=u.owner)
        armor_debuff = BuffSpec("h01_q_break", "圣斩破甲", duration_ms=5000, polarity="negative", modifiers={"护甲": -6.0})
        for e in hits:
            deal_damage(u, e, dmg, kind=DamageKind.PHYSICAL)
            BuffManager.of(e).add(armor_debuff, source=u)
        if hits:
            sh = float(u.max_life) * 0.03 * len(hits)
            u.set("护盾", float(u.get("护盾")) + sh)
            self.add_furnace(sh)

    def _cast_w(self, ctx: CastContext) -> None:
        u = ctx.caster
        sh = float(u.max_life) * 0.45
        u.set("护盾", float(u.get("护盾")) + sh)
        self.add_furnace(sh)
        StateManager.of(u).add_state(UnitState.UNSTOPPABLE, source="h01_w", duration_ms=4000)
        BuffManager.of(u).add(
            BuffSpec("h01_w_reflect", "圣光壁垒", duration_ms=4000, polarity="positive", modifiers={"反伤": 0.60}),
            source=u,
        )

    def _cast_e(self, ctx: CastContext) -> None:
        u = ctx.caster
        dmg = float(u.get("攻击")) * 2.2 + float(u.get("力量")) * 3.0

        def _land(_u, _col) -> None:
            effect_pool.play_once(r"Abilities\Spells\Human\Thunderclap\ThunderClapCaster.mdl", u.x, u.y, duration_ms=600)
            camera.shake(intensity=16.0, duration_ms=260, source_x=u.x, source_y=u.y)
            for e in units_in_circle(u.x, u.y, 280.0, enemy_of=u.owner):
                deal_damage(u, e, dmg, kind=DamageKind.PHYSICAL)
                StateManager.of(e).add_state(UnitState.STUN, source="h01_e", duration_ms=1500)

        mover_manager.leap(u, ctx.tx, ctx.ty, duration_ms=400, arc_height=260.0, priority=MotionPriority.HIGH, on_finish=_land)

    def _cast_f(self, ctx: CastContext) -> None:
        u = ctx.caster
        spend = self.furnace_energy * 0.30
        self.furnace_energy = max(0.0, self.furnace_energy - spend)
        u.set("生命", min(float(u.max_life), float(u.life) + spend))
        ring_dmg = max(40.0, spend * 0.40)
        for e in units_in_ring(u.x, u.y, 0.0, 350.0, enemy_of=u.owner):
            deal_damage(u, e, ring_dmg, kind=DamageKind.MAGICAL)

    def _cast_r(self, ctx: CastContext) -> None:
        u = ctx.caster
        burst = self.furnace_energy
        self.furnace_energy = 0.0
        if hasattr(u, "_attr_ctx"):
            u._attr_ctx().remove_modifiers_by_source("h01:furnace")
        dmg = max(200.0, burst * 3.0 + float(u.get("力量")) * 8.0)

        def _boom(_h) -> None:
            if u.is_destroyed:
                return
            effect_pool.play_once(r"Abilities\Spells\Human\Resurrect\ResurrectTarget.mdl", u.x, u.y, duration_ms=800)
            camera.shake(intensity=24.0, duration_ms=360, source_x=u.x, source_y=u.y)
            for e in units_in_circle(u.x, u.y, 520.0, enemy_of=u.owner):
                deal_damage(u, e, dmg, kind=DamageKind.PURE)

        telegraph.spawn_circle(u.x, u.y, 520.0, duration_ms=500, marker_count=10, on_complete=_boom)


__all__ = ["DawnPaladinController"]
