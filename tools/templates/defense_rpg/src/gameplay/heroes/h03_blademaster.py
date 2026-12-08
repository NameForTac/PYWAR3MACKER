# -*- coding: utf-8 -*-
"""
gameplay/heroes/h03_blademaster.py — 03. 猩红剑圣 · 血刃（Obla）
独有规则：血契连斩——暴击叠血怒、杀敌减 CD，Q 血影穿梭路径击杀或暴击>=3次立即重置 CD！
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


class CrimsonBlademasterController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h03_blademaster",
        name="血刃",
        title="猩红剑圣",
        unit_type="Obla",
        primary_attr="敏捷",
        base_hp=1250.0,
        base_mp=360.0,
        base_atk=115.0,
        base_armor=7.0,
    )

    def _on_setup(self) -> None:
        self.fury_stacks: int = 0
        self.listen("combat:damaged", self._on_crit_gain_fury)
        self.listen("combat:unit_killed", self._on_kill_reduce_cd)

    def _add_fury(self, delta: int = 1) -> None:
        self.fury_stacks = min(20, self.fury_stacks + max(1, int(delta)))
        if hasattr(self.unit, "_attr_ctx"):
            self.unit._attr_ctx().remove_modifiers_by_source("h03:fury")
        self.unit.add_modifier({"吸血": round(0.015 * self.fury_stacks, 3)}, source="h03:fury")

    def _on_crit_gain_fury(self, ctx: DamageContext) -> None:
        if ctx.source is self.unit and ctx.is_critical and not ctx.cancelled:
            self._add_fury(1)

    def _on_kill_reduce_cd(self, killer, _victim=None, *_args) -> None:
        if killer is not self.unit:
            return
        for k in ("Q", "W", "E"):
            inst = self.skill(k)
            if inst is not None and hasattr(inst, "reduce_cooldown"):
                inst.reduce_cooldown(1500)

    def build_skills(self) -> Dict[str, SkillSpec]:
        return {
            "D": SkillSpec(
                skill_id="h03_d_fury",
                name="血契渴望",
                icon=r"ReplaceableTextures\CommandButtons\BTNCriticalStrike.blp",
                target_type=TargetType.PASSIVE,
                hotkey="D",
                desc_fn=lambda _s: f"暴击叠血怒(20层加吸血与攻速)，击杀减少 Q/W/E 冷却 1.5s。\n当前血怒: {self.fury_stacks}/20",
            ),
            "Q": SkillSpec(
                skill_id="h03_q_dash",
                name="血影突刺",
                icon=r"ReplaceableTextures\CommandButtons\BTNWindWalkOn.blp",
                target_type=TargetType.POINT,
                hotkey="Q",
                mana_cost=30.0,
                cooldown_ms=5000,
                cast_range=600.0,
                desc="高速直线穿梭斩，路径击杀或暴击 >=3 次立即重置冷却！",
                on_cast=self._cast_q,
            ),
            "W": SkillSpec(
                skill_id="h03_w_storm",
                name="血刃风暴",
                icon=r"ReplaceableTextures\CommandButtons\BTNWhirlwind.blp",
                target_type=TargetType.INSTANT,
                hotkey="W",
                mana_cost=65.0,
                cooldown_ms=11000,
                desc="霸体旋转 3.5s，高频切割 280 码敌人（可暴击/吸血）。",
                on_cast=self._cast_w,
            ),
            "E": SkillSpec(
                skill_id="h03_e_bleed",
                name="饮血裂伤",
                icon=r"ReplaceableTextures\CommandButtons\BTNVampiricAura.blp",
                target_type=TargetType.UNIT,
                hotkey="E",
                mana_cost=35.0,
                cooldown_ms=6000,
                cast_range=400.0,
                desc="施加高额流血 DOT 并使其承受物理伤害提升。",
                on_cast=self._cast_e,
            ),
            "F": SkillSpec(
                skill_id="h03_f_pact",
                name="血契爆发",
                icon=r"ReplaceableTextures\CommandButtons\BTNBerserkForTrolls.blp",
                target_type=TargetType.INSTANT,
                hotkey="F",
                mana_cost=0.0,
                cooldown_ms=14000,
                desc="消耗 15% 当前生命叠满 20 层血怒，5s 内 +40% 暴击率与 +60% 暴伤。",
                on_cast=self._cast_f,
            ),
            "R": SkillSpec(
                skill_id="h03_r_omnislash",
                name="猩红十二斩",
                icon=r"ReplaceableTextures\CommandButtons\BTNMirrorImage.blp",
                target_type=TargetType.AOE,
                hotkey="R",
                mana_cost=100.0,
                cooldown_ms=20000,
                cast_range=550.0,
                aoe_radius=420.0,
                desc="极速穿梭斩击 12 次，完整继承暴击、吸血与装备词缀！",
                on_cast=self._cast_r,
            ),
        }

    def _cast_q(self, ctx: CastContext) -> None:
        u = ctx.caster
        ang = math.atan2(ctx.ty - u.y, ctx.tx - u.x)
        dmg = float(u.get("攻击")) * 2.0
        state = {"crits": 0, "kills": 0}

        def _hit(_caster, target) -> None:
            dctx = deal_damage(u, target, dmg, kind=DamageKind.PHYSICAL)
            if dctx.is_critical:
                state["crits"] += 1
            if not target.is_alive():
                state["kills"] += 1

        def _done(_u, _col) -> None:
            if state["kills"] >= 1 or state["crits"] >= 3:
                q_inst = self.skill("Q")
                if q_inst is not None and hasattr(q_inst, "reset_cooldown"):
                    q_inst.reset_cooldown()

        mover_manager.dash(u, ang, 520.0, duration_ms=240, priority=MotionPriority.HIGH, hit_radius=120.0, on_hit=_hit, on_finish=_done)

    def _cast_w(self, ctx: CastContext) -> None:
        u = ctx.caster
        StateManager.of(u).add_state(UnitState.UNSTOPPABLE, source="h03_w", duration_ms=3500)
        ticks = {"left": 14}

        def _spin(t) -> None:
            if self._destroyed or u.is_destroyed or not u.is_alive() or ticks["left"] <= 0:
                t.remove()
                return
            ticks["left"] -= 1
            dmg = float(u.get("攻击")) * 0.75
            for e in units_in_circle(u.x, u.y, 280.0, enemy_of=u.owner):
                deal_damage(u, e, dmg, kind=DamageKind.PHYSICAL)

        self.track_timer(timer_loop(250, _spin))

    def _cast_e(self, ctx: CastContext) -> None:
        u = ctx.caster
        tgt = ctx.target
        if tgt is None or tgt.is_destroyed:
            return
        dot = max(25.0, float(u.get("敏捷")) * 0.8)
        BuffManager.of(tgt).add(
            BuffSpec(
                "h03_bleed",
                "猩红裂伤",
                duration_ms=8000,
                polarity="negative",
                max_stacks=10,
                interval_ms=1000,
                modifiers={"物理抗性": -0.10},
                on_tick=lambda b, d=dot: deal_damage(u, b.target, d, kind=DamageKind.PHYSICAL),
            ),
            source=u,
        )

    def _cast_f(self, ctx: CastContext) -> None:
        u = ctx.caster
        u.set("生命", max(1.0, float(u.life) * 0.85))
        self._add_fury(20)
        BuffManager.of(u).add(
            BuffSpec("h03_pact", "血契爆发", duration_ms=5000, polarity="positive", modifiers={"物理暴击率": 0.40, "物理暴击伤害": 0.60}),
            source=u,
        )

    def _cast_r(self, ctx: CastContext) -> None:
        u = ctx.caster
        cx, cy = ctx.tx, ctx.ty
        slashes = {"left": 12}

        def _slash(t) -> None:
            if self._destroyed or u.is_destroyed or not u.is_alive() or slashes["left"] <= 0:
                t.remove()
                return
            slashes["left"] -= 1
            cands = units_in_circle(cx, cy, 420.0, enemy_of=u.owner)
            if not cands:
                return
            tgt = cands[slashes["left"] % len(cands)]
            effect_pool.play_once(r"Objects\Spawnmodels\Orc\Orcblood\BattrollBlood.mdl", tgt.x, tgt.y, duration_ms=300)
            deal_damage(u, tgt, float(u.get("攻击")) * 1.6, kind=DamageKind.PHYSICAL)

        self.track_timer(timer_loop(120, _slash))


__all__ = ["CrimsonBlademasterController"]
