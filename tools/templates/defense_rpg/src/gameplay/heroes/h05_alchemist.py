# -*- coding: utf-8 -*-
"""
gameplay/heroes/h05_alchemist.py — 05. 深渊炼金师 · 炼狱药匠（Nalc）
独有规则：黄金战力——持有金币直接转高额攻击，点金秒怪/爆装，变身化学巨魔双倍掉宝！
"""
from __future__ import annotations

from typing import Dict

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c07_skill import CastContext, SkillSpec, TargetType
from combat.c12_state import StateManager, UnitState
from core import Player
from core.m05_timer import loop as timer_loop
from core.m16_effect_pool import effect_pool
from gameplay.heroes.base import HeroController, HeroProfile
from gameplay.loot_affix import default_boss_loot_table


class AbyssAlchemistController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h05_alchemist",
        name="炼狱药匠",
        title="深渊炼金师",
        unit_type="Nalc",
        primary_attr="力量",
        base_hp=1500.0,
        base_mp=420.0,
        base_atk=92.0,
        base_armor=8.0,
    )

    def _on_setup(self) -> None:
        self.gold_power_bonus: float = 0.0
        self.listen("combat:unit_killed", self._on_kill_gold)
        self.track_timer(timer_loop(1000, self._sync_gold_power))

    def _sync_gold_power(self, _t: any = None) -> None:
        if self._destroyed or not self.unit.is_alive():
            return
        gold = Player(self.unit.owner.id).gold
        ratio = min(2.40, (gold // 10000) * 0.12)
        bonus = round(self.PROFILE.base_atk * ratio + (gold // 1000) * 4.0, 1)
        if abs(bonus - self.gold_power_bonus) >= 1.0:
            self.gold_power_bonus = bonus
            if hasattr(self.unit, "_attr_ctx"):
                self.unit._attr_ctx().remove_modifiers_by_source("h05:gold_power")
            if bonus > 0.0:
                self.unit.add_modifier({"攻击": bonus}, source="h05:gold_power")

    def _on_kill_gold(self, killer: any, _victim: any = None, *_args: any) -> None:
        if killer is self.unit:
            bonus = 20 if BuffManager.of(self.unit).has("h05_ogre_form") else 10
            Player(self.unit.owner.id).gold += bonus

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_q(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 240.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            ticks = [0]

            def _acid_tick(t: any) -> None:
                ticks[0] += 1
                if self._destroyed or ticks[0] > 8:
                    t.remove()
                    return
                dmg = 1.2 * float(self.unit.get("攻击"))
                for e in units_in_circle(tx, ty, 360.0, enemy_of=self.unit.owner):
                    deal_damage(self.unit, e, dmg, kind=DamageKind.MAGICAL)
                    BuffManager.of(e).add(
                        BuffSpec(buff_id="h05_acid_melt", name="强酸融甲", duration_ms=2000, polarity="negative", modifiers={"护甲": -35.0}),
                        source=self.unit,
                    )

            _acid_tick(self.track_timer(timer_loop(1000, _acid_tick)))

        def cast_w(ctx: CastContext) -> None:
            p = Player(self.unit.owner.id)
            if p.gold >= 200:
                p.gold -= 200
            tgt = ctx.target if ctx.target is not None else self.unit
            BuffManager.of(tgt).add(
                BuffSpec(
                    buff_id="h05_gold_overload", name="黄金超载剂", duration_ms=18000,
                    modifiers={"攻速": 1.20, "移速": 110.0, "物理暴击伤害": 0.80},
                ),
                source=self.unit,
            )

        def cast_e(ctx: CastContext) -> None:
            tgt = ctx.target
            if tgt is None:
                cands = units_in_circle(self.unit.x, self.unit.y, 550.0, enemy_of=self.unit.owner)
                tgt = cands[0] if cands else None
            if tgt is None:
                return
            p = Player(self.unit.owner.id)
            if float(tgt.max_life) <= 5000.0:
                deal_damage(self.unit, tgt, float(tgt.max_life) * 2.0, kind=DamageKind.PURE)
                p.gold += 300
            else:
                deal_damage(self.unit, tgt, 4.5 * float(self.unit.get("攻击")), kind=DamageKind.PURE)
                p.gold += 500
                default_boss_loot_table.drop_at(tgt.x, tgt.y, tier=1, count=1)

        def cast_f(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 300.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            effect_pool.play_once(r"Abilities\Spells\Other\Incinerate\FireLordDeathExplode.mdl", tx, ty, duration_ms=600)
            dmg = 2.4 * float(self.unit.get("力量"))
            for e in units_in_circle(tx, ty, 260.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, e, dmg, kind=DamageKind.MAGICAL)
                StateManager.of(e).add_state(UnitState.STUN, duration_ms=1800, source="h05_flask")

        def cast_r(ctx: CastContext) -> None:
            hp_add = float(self.unit.max_life) * 0.80
            BuffManager.of(self.unit).add(
                BuffSpec(
                    buff_id="h05_ogre_form", name="贤者巨魔形态", duration_ms=15000,
                    modifiers={"生命上限": hp_add, "生命恢复": float(self.unit.max_life) * 0.08, "攻击": float(self.unit.get("攻击")) * 0.45},
                ),
                source=self.unit,
            )

        return {
            "D": SkillSpec("h05_d", "黄金战力", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.PASSIVE, desc="每1万金币+12%攻击(上限+240%)，击杀额外得金"),
            "Q": SkillSpec("h05_q", "强酸毒雾", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.AOE, cooldown_ms=7000, mana_cost=50.0, aoe_radius=360.0, on_cast=cast_q),
            "W": SkillSpec("h05_w", "黄金超载剂", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=14000, mana_cost=40.0, on_cast=cast_w),
            "E": SkillSpec("h05_e", "炼金点金手", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.UNIT, cooldown_ms=12000, mana_cost=45.0, cast_range=550.0, on_cast=cast_e),
            "F": SkillSpec("h05_f", "不稳定爆裂瓶", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.AOE, cooldown_ms=8000, mana_cost=40.0, aoe_radius=260.0, on_cast=cast_f),
            "R": SkillSpec("h05_r", "贤者巨魔形态", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=26000, mana_cost=100.0, on_cast=cast_r),
        }
