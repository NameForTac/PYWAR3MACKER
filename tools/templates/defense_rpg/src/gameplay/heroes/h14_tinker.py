# -*- coding: utf-8 -*-
"""
gameplay/heroes/h14_tinker.py — 14. 机械领主 · 格鲁布（Ntin）
独有规则：炮台矩阵——最多共存 6 座炮台，100% 继承主角 6 格神装的攻击/暴击/暴伤/穿透词缀！
"""
from __future__ import annotations

import math
from typing import Any, Dict, List

from combat.c03_damage import DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c06_missile import Missile
from combat.c07_skill import CastContext, SkillSpec, TargetType
from combat.c13_mover import MotionPriority, mover_manager
from combat.c14_geometry import units_in_line
from core.m05_timer import clock as logic_clock_ms, loop as timer_loop
from core.m12_unit import Unit
from core.m15_unit_pool import unit_pool
from core.m17_lightning import lightning_pool
from gameplay.heroes.base import HeroController, HeroProfile


class MechLordController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h14_tinker",
        name="格鲁布",
        title="机械领主",
        unit_type="Ntin",
        primary_attr="智力",
        base_hp=1150.0,
        base_mp=550.0,
        base_atk=80.0,
        base_armor=6.0,
    )

    MAX_TURRETS = 6

    def _on_setup(self) -> None:
        # [(unit, expire_ms)]
        self.turrets: List[tuple[Unit, int]] = []
        self._laser_until_ms: int = 0
        self._overload_until_ms: int = 0
        self.track_timer(timer_loop(400, self._turret_fire_tick))

    def _prune_turrets(self) -> List[tuple[Unit, int]]:
        now = logic_clock_ms()
        alive: List[tuple[Unit, int]] = []
        for tu, exp in self.turrets:
            if tu.is_destroyed or not tu.is_alive() or exp <= now:
                if not tu.is_destroyed:
                    unit_pool.release(tu)
                continue
            alive.append((tu, exp))
        self.turrets = alive
        return alive

    def _sync_turret_stats(self, tu: Unit) -> None:
        # 100% 继承主角神装核心输出词缀
        for attr in ("攻击", "物理暴击率", "物理暴击伤害", "护甲穿透", "吸血"):
            tu.set(attr, float(self.unit.get(attr)))

    def _turret_fire_tick(self, _t: Any = None) -> None:
        if self._destroyed or self.unit.is_destroyed:
            return
        now = logic_clock_ms()
        laser_on = now < self._laser_until_ms
        overload_on = now < self._overload_until_ms
        shots = 3 if overload_on else 1
        for tu, _ in list(self._prune_turrets()):
            self._sync_turret_stats(tu)
            cands = units_in_circle(tu.x, tu.y, 650.0, enemy_of=self.unit.owner)
            if not cands:
                continue
            tgt = cands[0]
            dmg = max(25.0, float(tu.get("攻击")) * (1.2 if laser_on else 0.9))
            for _ in range(shots):
                if laser_on:
                    lightning_pool.acquire_between("CLPB", tu, tgt, duration_ms=200)
                    for e in units_in_line(tu.x, tu.y, tgt.x, tgt.y, 85.0, enemy_of=self.unit.owner):
                        deal_damage(tu, e, dmg, kind=DamageKind.PHYSICAL)
                else:
                    deal_damage(tu, tgt, dmg, kind=DamageKind.PHYSICAL)
                    if overload_on:
                        for sp in units_in_circle(tgt.x, tgt.y, 180.0, enemy_of=self.unit.owner):
                            if sp is not tgt:
                                deal_damage(tu, sp, dmg * 0.6, kind=DamageKind.MAGICAL)

    def build_skills(self) -> Dict[str, SkillSpec]:
        return {
            "D": SkillSpec(
                skill_id="h14_d_matrix",
                name="共享核心矩阵",
                icon=r"ReplaceableTextures\CommandButtons\BTNFactory.blp",
                target_type=TargetType.PASSIVE,
                hotkey="D",
                desc_fn=lambda _s: f"最多部署 6 座炮台，100% 继承主角攻击/暴击/暴伤/穿透/吸血。\n活跃炮台: {len(self._prune_turrets())}/{self.MAX_TURRETS}",
            ),
            "Q": SkillSpec(
                skill_id="h14_q_turret",
                name="部署自动炮台",
                icon=r"ReplaceableTextures\CommandButtons\BTNPocketFactory.blp",
                target_type=TargetType.POINT,
                hotkey="Q",
                mana_cost=45.0,
                cooldown_ms=5000,
                cast_range=500.0,
                desc="部署 1 座持续 45s 的自动机枪炮台，继承主角全部输出词缀。",
                on_cast=self._cast_q,
            ),
            "W": SkillSpec(
                skill_id="h14_w_missiles",
                name="蜂群追踪导弹",
                icon=r"ReplaceableTextures\CommandButtons\BTNClusterRockets.blp",
                target_type=TargetType.INSTANT,
                hotkey="W",
                mana_cost=60.0,
                cooldown_ms=8000,
                desc="主角发射 6 枚 + 每座炮台发射 2 枚追踪导弹（满阵 18 枚）！",
                on_cast=self._cast_w,
            ),
            "E": SkillSpec(
                skill_id="h14_e_laser",
                name="穿透激光改造",
                icon=r"ReplaceableTextures\CommandButtons\BTNEngineeringUpgrade.blp",
                target_type=TargetType.INSTANT,
                hotkey="E",
                mana_cost=55.0,
                cooldown_ms=10000,
                desc="全部炮台升级为 10 秒穿透激光模式并回满血量。",
                on_cast=self._cast_e,
            ),
            "F": SkillSpec(
                skill_id="h14_f_jet",
                name="火箭推进器",
                icon=r"ReplaceableTextures\CommandButtons\BTNFlakCannons.blp",
                target_type=TargetType.POINT,
                hotkey="F",
                mana_cost=40.0,
                cooldown_ms=8000,
                cast_range=700.0,
                desc="火箭背包高速直线位移并沿途灼烧路径敌人。",
                on_cast=self._cast_f,
            ),
            "R": SkillSpec(
                skill_id="h14_r_overload",
                name="矩阵极限超载",
                icon=r"ReplaceableTextures\CommandButtons\BTNRoboGoblin.blp",
                target_type=TargetType.INSTANT,
                hotkey="R",
                mana_cost=120.0,
                cooldown_ms=24000,
                desc="全部炮台进入 10 秒 3 倍射速超载并附带 180 码范围爆炸！",
                on_cast=self._cast_r,
            ),
        }

    def _cast_q(self, ctx: CastContext) -> None:
        self._prune_turrets()
        if len(self.turrets) >= self.MAX_TURRETS:
            old_u, _ = self.turrets.pop(0)
            if not old_u.is_destroyed:
                unit_pool.release(old_u)
        tu = unit_pool.acquire(self.unit.owner, "hrif", ctx.tx, ctx.ty, 270.0)
        tu.set("生命上限", max(600.0, float(self.unit.max_life) * 0.5))
        tu.set("生命", float(tu.max_life))
        self._sync_turret_stats(tu)
        self.turrets.append((tu, logic_clock_ms() + 45000))

    def _cast_w(self, ctx: CastContext) -> None:
        u = ctx.caster
        dmg = max(45.0, float(u.get("攻击")) * 1.3)
        sources = [(u, 6)] + [(tu, 2) for tu, _ in self._prune_turrets()]
        for src_u, cnt in sources:
            cands = units_in_circle(src_u.x, src_u.y, 800.0, enemy_of=u.owner)
            if not cands:
                continue
            for i in range(cnt):
                tgt = cands[i % len(cands)]
                Missile.launch_homing(
                    src_u,
                    tgt,
                    speed=950.0,
                    model=r"Abilities\Weapons\Mortar\MortarMissile.mdl",
                    on_hit=lambda _m, e, d=dmg, s=src_u: deal_damage(s, e, d, kind=DamageKind.MAGICAL),
                )

    def _cast_e(self, _ctx: CastContext) -> None:
        self._laser_until_ms = logic_clock_ms() + 10000
        for tu, _ in self._prune_turrets():
            tu.set("生命", float(tu.max_life))

    def _cast_f(self, ctx: CastContext) -> None:
        u = ctx.caster
        ang = math.atan2(ctx.ty - u.y, ctx.tx - u.x)
        dmg = max(40.0, float(u.get("攻击")) * 1.5)
        mover_manager.dash(
            u,
            ang,
            560.0,
            duration_ms=260,
            priority=MotionPriority.HIGH,
            hit_radius=130.0,
            on_hit=lambda _c, e: deal_damage(u, e, dmg, kind=DamageKind.MAGICAL),
        )

    def _cast_r(self, _ctx: CastContext) -> None:
        self._overload_until_ms = logic_clock_ms() + 10000

    def destroy(self) -> None:
        for tu, _ in list(self.turrets):
            if not tu.is_destroyed:
                unit_pool.release(tu)
        self.turrets.clear()
        super().destroy()


__all__ = ["MechLordController"]
