# -*- coding: utf-8 -*-
"""
gameplay/heroes/h02_archmage.py — 02. 星陨大魔导 · 艾瑞达（Hamg）
独有规则：星轨信标——最多共存 6 枚信标，Q/W/E/R 在所有信标处同步共振复制施法！
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c06_missile import Missile
from combat.c07_skill import CastContext, SkillSpec, TargetType
from combat.c12_state import StateManager, UnitState
from combat.c13_mover import MotionPriority, mover_manager
from combat.c14_geometry import telegraph
from core.m05_timer import clock as logic_clock_ms
from core.m16_effect_pool import effect_pool
from core.m18_terrain import terrain
from core.m20_camera import camera
from gameplay.heroes.base import HeroController, HeroProfile


class StarArchmageController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h02_archmage",
        name="艾瑞达",
        title="星陨大魔导",
        unit_type="Hamg",
        primary_attr="智力",
        base_hp=1050.0,
        base_mp=680.0,
        base_atk=70.0,
        base_armor=5.0,
    )

    MAX_BEACONS = 6
    BEACON_TTL_MS = 18000

    def _on_setup(self) -> None:
        # [(x, y, expire_ms)]
        self.beacons: List[Tuple[float, float, int]] = []

    def _prune_beacons(self) -> List[Tuple[float, float, int]]:
        now = logic_clock_ms()
        self.beacons = [(x, y, exp) for (x, y, exp) in self.beacons if exp > now]
        return self.beacons

    def add_beacon(self, x: float, y: float) -> None:
        self._prune_beacons()
        if len(self.beacons) >= self.MAX_BEACONS:
            self.beacons.pop(0)
        self.beacons.append((float(x), float(y), logic_clock_ms() + self.BEACON_TTL_MS))
        effect_pool.play_once(r"Abilities\Spells\Human\Feedback\ArcaneTowerAttack.mdl", x, y, duration_ms=800)

    def build_skills(self) -> Dict[str, SkillSpec]:
        return {
            "D": SkillSpec(
                skill_id="h02_d_beacons",
                name="星轨信标",
                icon=r"ReplaceableTextures\CommandButtons\BTNBrilliance.blp",
                target_type=TargetType.PASSIVE,
                hotkey="D",
                desc_fn=lambda _s: f"放 Q/W/E 留下星轨信标(上限6)，全技能在信标处共振复制。\n当前信标: {len(self._prune_beacons())}/{self.MAX_BEACONS}",
            ),
            "Q": SkillSpec(
                skill_id="h02_q_ray",
                name="星辰穿透射线",
                icon=r"ReplaceableTextures\CommandButtons\BTNBlizzard.blp",
                target_type=TargetType.POINT,
                hotkey="Q",
                mana_cost=35.0,
                cooldown_ms=3500,
                cast_range=900.0,
                desc="发射穿透星光弹幕，场上每枚信标同步向最近敌人齐射 65% 威力星光！",
                on_cast=self._cast_q,
            ),
            "W": SkillSpec(
                skill_id="h02_w_collapse",
                name="引力坍缩",
                icon=r"ReplaceableTextures\CommandButtons\BTNControlMagic.blp",
                target_type=TargetType.AOE,
                hotkey="W",
                mana_cost=60.0,
                cooldown_ms=9000,
                cast_range=750.0,
                aoe_radius=260.0,
                desc="在目标点及所有信标处产生黑洞牵引聚怪并造成魔法伤害。",
                on_cast=self._cast_w,
            ),
            "E": SkillSpec(
                skill_id="h02_e_ring",
                name="奥术星环",
                icon=r"ReplaceableTextures\CommandButtons\BTNFeedback.blp",
                target_type=TargetType.INSTANT,
                hotkey="E",
                mana_cost=45.0,
                cooldown_ms=6000,
                desc="在自身与全部信标周围爆发星环，叠加最多 5 层「星蚀」易伤。",
                on_cast=self._cast_e,
            ),
            "F": SkillSpec(
                skill_id="h02_f_blink",
                name="星界折跃",
                icon=r"ReplaceableTextures\CommandButtons\BTNBlink.blp",
                target_type=TargetType.POINT,
                hotkey="F",
                mana_cost=40.0,
                cooldown_ms=7000,
                cast_range=900.0,
                desc="瞬移至目标点或最近信标，获得护盾并刷新全部信标持续时间。",
                on_cast=self._cast_f,
            ),
            "R": SkillSpec(
                skill_id="h02_r_meteors",
                name="群星陨落",
                icon=r"ReplaceableTextures\CommandButtons\BTNStarfall.blp",
                target_type=TargetType.AOE,
                hotkey="R",
                mana_cost=140.0,
                cooldown_ms=22000,
                cast_range=950.0,
                aoe_radius=320.0,
                desc="引动目标点与全部信标同步降下巨型星陨，多颗重叠全额叠加！",
                on_cast=self._cast_r,
            ),
        }

    def _spell_amp(self) -> float:
        return 1.0 + 0.10 * len(self._prune_beacons())

    def _cast_q(self, ctx: CastContext) -> None:
        u = ctx.caster
        dmg = max(45.0, float(u.get("智力")) * 2.4 * self._spell_amp())
        Missile.launch_line(
            u,
            ctx.tx,
            ctx.ty,
            speed=1050.0,
            radius=75.0,
            max_distance=900.0,
            pierce=0,
            model=r"Abilities\Weapons\FaerieDragonMissile\FaerieDragonMissile.mdl",
            on_hit=lambda _m, e, d=dmg: deal_damage(u, e, d, kind=DamageKind.MAGICAL),
        )
        # 信标共振齐射
        for bx, by, _ in list(self._prune_beacons()):
            cands = units_in_circle(bx, by, 750.0, enemy_of=u.owner)
            if not cands:
                continue
            tgt = cands[0]
            ang = math.degrees(math.atan2(tgt.y - by, tgt.x - bx))
            Missile(
                source=u,
                x=bx,
                y=by,
                speed=1050.0,
                radius=65.0,
                max_distance=750.0,
                angle_deg=ang,
                pierce=0,
                model=r"Abilities\Weapons\FaerieDragonMissile\FaerieDragonMissile.mdl",
                on_hit=lambda _m, e, d=dmg * 0.65: deal_damage(u, e, d, kind=DamageKind.MAGICAL),
            )
        self.add_beacon(ctx.tx, ctx.ty)

    def _cast_w(self, ctx: CastContext) -> None:
        u = ctx.caster
        dmg = max(40.0, float(u.get("智力")) * 1.8 * self._spell_amp())
        points = [(ctx.tx, ctx.ty)] + [(bx, by) for bx, by, _ in self._prune_beacons()]
        for px, py in points:
            for e in units_in_circle(px, py, 260.0, enemy_of=u.owner):
                mover_manager.pull(e, px, py, speed=460.0, duration_ms=300, stop_radius=50.0, priority=MotionPriority.NORMAL, involuntary=True)
                deal_damage(u, e, dmg, kind=DamageKind.MAGICAL)
        self.add_beacon(ctx.tx, ctx.ty)

    def _cast_e(self, ctx: CastContext) -> None:
        u = ctx.caster
        dmg = max(35.0, float(u.get("智力")) * 1.6 * self._spell_amp())
        debuff = BuffSpec("h02_star_vuln", "星蚀易伤", duration_ms=6000, polarity="negative", max_stacks=5, modifiers={"魔法抗性": -0.06})
        points = [(u.x, u.y)] + [(bx, by) for bx, by, _ in self._prune_beacons()]
        for px, py in points:
            for e in units_in_circle(px, py, 240.0, enemy_of=u.owner):
                deal_damage(u, e, dmg, kind=DamageKind.MAGICAL)
                BuffManager.of(e).add(debuff, source=u)
        self.add_beacon(u.x, u.y)

    def _cast_f(self, ctx: CastContext) -> None:
        u = ctx.caster
        sx, sy, _ = terrain.find_safe_point(ctx.tx, ctx.ty, max_radius=240.0)
        u.set_position(sx, sy)
        u.set("护盾", float(u.get("护盾")) + float(u.max_life) * 0.25)
        now = logic_clock_ms()
        self.beacons = [(bx, by, now + self.BEACON_TTL_MS) for bx, by, _ in self._prune_beacons()]

    def _cast_r(self, ctx: CastContext) -> None:
        u = ctx.caster
        dmg = max(120.0, float(u.get("智力")) * 5.5 * self._spell_amp())
        points = [(ctx.tx, ctx.ty)] + [(bx, by) for bx, by, _ in self._prune_beacons()]
        for px, py in points:
            def _drop(_h: Any, x: float = px, y: float = py) -> None:
                if u.is_destroyed:
                    return
                effect_pool.play_once(r"Abilities\Spells\NightElf\Starfall\StarfallTarget.mdl", x, y, duration_ms=700)
                camera.shake(intensity=18.0, duration_ms=240, source_x=x, source_y=y)
                for e in units_in_circle(x, y, 320.0, enemy_of=u.owner):
                    deal_damage(u, e, dmg, kind=DamageKind.MAGICAL)
                    StateManager.of(e).add_state(UnitState.STUN, source="h02_r", duration_ms=1000)

            telegraph.spawn_circle(px, py, 320.0, duration_ms=650, marker_count=6, on_complete=_drop)


__all__ = ["StarArchmageController"]
