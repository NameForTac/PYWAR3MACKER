# -*- coding: utf-8 -*-
"""
gameplay/heroes/h08_necromancer.py — 08. 蚀骨死灵王 · 纳克萨（Ulic）
独有规则：天灾唤灵（上限 18 只骷髅大军）+ 按最大生命百分比的连锁尸爆 + 冰霜骨龙！
"""
from __future__ import annotations

import math
from typing import Dict, List, Tuple

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c07_skill import CastContext, SkillSpec, TargetType
from core import Unit, terrain, unit_pool
from core.m16_effect_pool import effect_pool
from gameplay.heroes.base import HeroController, HeroProfile


class NecromancerController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h08_necromancer",
        name="纳克萨",
        title="蚀骨死灵王",
        unit_type="Ulic",
        primary_attr="智力",
        base_hp=1180.0,
        base_mp=620.0,
        base_atk=76.0,
        base_armor=5.0,
    )

    MAX_SKELETONS = 18

    def _on_setup(self) -> None:
        self.skeletons: List[Unit] = []
        self.corpses: List[Tuple[float, float, float]] = []  # (x, y, max_hp)
        self.listen("combat:unit_killed", self._on_nearby_death)

    def _spawn_skeleton(self, x: float, y: float, utype: str = "uske") -> Unit:
        self.skeletons = [u for u in self.skeletons if not getattr(u, "is_destroyed", False) and u.is_alive()]
        if len(self.skeletons) >= self.MAX_SKELETONS:
            old = self.skeletons.pop(0)
            unit_pool.release(old)
        sk = unit_pool.acquire(self.unit.owner.id, utype, x, y, 0.0)
        sk.set("攻击", max(35.0, float(self.unit.get("攻击")) * 0.45 + float(self.unit.get("智力")) * 0.6))
        sk.set("物理暴击率", float(self.unit.get("物理暴击率")))
        self.skeletons.append(sk)
        return sk

    def _on_nearby_death(self, _killer: any, victim: any = None, *_args: any) -> None:
        if self._destroyed or victim is None or victim.owner.id == self.unit.owner.id:
            return
        if math.hypot(victim.x - self.unit.x, victim.y - self.unit.y) <= 750.0:
            self.corpses.append((float(victim.x), float(victim.y), float(victim.max_life)))
            if len(self.corpses) > 24:
                self.corpses.pop(0)
            self._spawn_skeleton(victim.x, victim.y)

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_q(ctx: CastContext) -> None:
            tgt = ctx.target
            if tgt is None:
                cands = units_in_circle(self.unit.x, self.unit.y, 750.0, enemy_of=self.unit.owner)
                tgt = cands[0] if cands else None
            if tgt is None:
                return
            deal_damage(self.unit, tgt, 2.8 * float(self.unit.get("智力")), kind=DamageKind.MAGICAL)
            if not tgt.is_alive():
                self._spawn_skeleton(tgt.x, tgt.y, "uskm")
                self._spawn_skeleton(tgt.x + 30.0, tgt.y, "uskm")

        def cast_w(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            detonated = 0
            remaining = []
            intel = float(self.unit.get("智力"))
            for cx, cy, mhp in self.corpses:
                if detonated < 6 and math.hypot(cx - tx, cy - ty) <= 360.0:
                    detonated += 1
                    effect_pool.play_once(r"Objects\Spawnmodels\Undead\UndeadLargeDeathExplode\UndeadLargeDeathExplode.mdl", cx, cy, duration_ms=500)
                    dmg = min(50000.0, mhp * 0.18) + 2.0 * intel
                    for e in units_in_circle(cx, cy, 260.0, enemy_of=self.unit.owner):
                        deal_damage(self.unit, e, dmg, kind=DamageKind.MAGICAL)
                else:
                    remaining.append((cx, cy, mhp))
            self.corpses = remaining

        def cast_e(ctx: CastContext) -> None:
            sac = 0
            while self.skeletons and sac < 3:
                sk = self.skeletons.pop(0)
                if not getattr(sk, "is_destroyed", False):
                    unit_pool.release(sk)
                    sac += 1
            if sac > 0:
                shield = float(self.unit.max_life) * 0.18 * sac
                BuffManager.of(self.unit).add(
                    BuffSpec(buff_id="h08_soul_shield", name="灵魂献祭护盾", duration_ms=6000, modifiers={"护盾": shield, "攻速": 0.50}),
                    source=self.unit,
                )

        def cast_f(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 350.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            for sk in list(self.skeletons):
                if not getattr(sk, "is_destroyed", False) and sk.is_alive():
                    terrain.move_unit_safe(sk, tx, ty, check_cliff=False)

        def cast_r(ctx: CastContext) -> None:
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 240.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            dragon = self._spawn_skeleton(tx, ty, "ufro")
            dragon.set("攻击", max(300.0, float(self.unit.get("智力")) * 3.0))
            dragon.set("生命上限", max(3000.0, float(self.unit.max_life) * 2.5))
            dragon.set("生命", dragon.max_life)
            for sk in self.skeletons:
                BuffManager.of(sk).add(
                    BuffSpec(buff_id="h08_scourge_frenzy", name="天灾狂暴", duration_ms=12000, modifiers={"攻速": 1.0, "吸血": 0.40}),
                    source=self.unit,
                )

        return {
            "D": SkillSpec("h08_d", "天灾唤灵", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.PASSIVE, desc="750码敌人死亡自动拉起骷髅(上限18只)并留尸爆点"),
            "Q": SkillSpec("h08_q", "死亡缠绕", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.UNIT, cooldown_ms=3500, mana_cost=35.0, cast_range=750.0, on_cast=cast_q),
            "W": SkillSpec("h08_w", "连锁尸爆", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.AOE, cooldown_ms=5000, mana_cost=50.0, aoe_radius=360.0, on_cast=cast_w),
            "E": SkillSpec("h08_e", "灵魂献祭", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=10000, mana_cost=0.0, on_cast=cast_e),
            "F": SkillSpec("h08_f", "亡灵军团集结", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=9000, mana_cost=40.0, cast_range=900.0, on_cast=cast_f),
            "R": SkillSpec("h08_r", "冰霜骨龙天灾", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=26000, mana_cost=140.0, cast_range=700.0, on_cast=cast_r),
        }

    def destroy(self) -> None:
        for sk in list(self.skeletons):
            if not getattr(sk, "is_destroyed", False):
                unit_pool.release(sk)
        self.skeletons.clear()
        super().destroy()
