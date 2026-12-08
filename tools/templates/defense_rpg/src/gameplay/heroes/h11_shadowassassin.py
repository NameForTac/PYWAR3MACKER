# -*- coding: utf-8 -*-
"""
gameplay/heroes/h11_shadowassassin.py — 11. 暗影刺客 · 影月（Ewrd）
独有规则：最多 4 个暗影残像同步模仿本体全部飞镖齐射与五影合击处决！
"""
from __future__ import annotations

import math
from typing import Dict, List, Tuple

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageContext, DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c06_missile import Missile
from combat.c07_skill import CastContext, SkillSpec, TargetType
from combat.c12_state import StateManager, UnitState
from core import terrain
from core.m16_effect_pool import effect_pool
from core.m20_camera import camera
from gameplay.heroes.base import HeroController, HeroProfile


class ShadowAssassinController(HeroController):
    PROFILE = HeroProfile(
        hero_id="h11_shadowassassin",
        name="影月",
        title="暗影刺客",
        unit_type="Ewrd",
        primary_attr="敏捷",
        base_hp=1120.0,
        base_mp=380.0,
        base_atk=102.0,
        base_armor=6.0,
    )

    MAX_SHADOWS = 4

    def _on_setup(self) -> None:
        self.shadows: List[Tuple[float, float]] = []
        self._crit_cnt: int = 0
        self.listen("combat:damaged", self._on_crit_shadow)

    def _spawn_shadow(self, x: float, y: float) -> None:
        self.shadows.append((float(x), float(y)))
        if len(self.shadows) > self.MAX_SHADOWS:
            self.shadows.pop(0)
        effect_pool.play_once(r"Abilities\Spells\NightElf\Blink\BlinkCaster.mdl", x, y, duration_ms=600)

    def _on_crit_shadow(self, ctx: DamageContext) -> None:
        if ctx.source is self.unit and ctx.is_critical:
            self._crit_cnt += 1
            if self._crit_cnt >= 5:
                self._crit_cnt = 0
                self._spawn_shadow(self.unit.x, self.unit.y)

    def build_skills(self) -> Dict[str, SkillSpec]:
        def cast_q(ctx: CastContext) -> None:
            atk = float(self.unit.get("攻击"))
            origins = [(self.unit.x, self.unit.y, 1.0)] + [(sx, sy, 0.70) for sx, sy in self.shadows]
            for ox, oy, mult in origins:
                for i in range(8):
                    ang = (2.0 * math.pi * i) / 8.0
                    Missile.launch_line(
                        self.unit, ox + math.cos(ang) * 550.0, oy + math.sin(ang) * 550.0,
                        speed=1250.0, radius=60.0, max_distance=550.0, pierce=0,
                        on_hit=lambda _m, e, _d=1.4 * atk * mult: deal_damage(self.unit, e, _d, kind=DamageKind.PHYSICAL),
                    )

        def cast_w(ctx: CastContext) -> None:
            self._spawn_shadow(self.unit.x, self.unit.y)
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x + 420.0
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            terrain.move_unit_safe(self.unit, tx, ty, check_cliff=False)
            BuffManager.of(self.unit).add(
                BuffSpec(buff_id="h11_shadow_crit", name="影袭必暴", duration_ms=3000, modifiers={"物理暴击率": 1.0, "攻速": 0.80}),
                source=self.unit,
            )

        def cast_e(ctx: CastContext) -> None:
            BuffManager.of(self.unit).add(
                BuffSpec(buff_id="h11_veil", name="暗影帷幕", duration_ms=6000, modifiers={"物理暴击率": 0.35, "减伤": 0.45}),
                source=self.unit,
            )

        def cast_f(ctx: CastContext) -> None:
            if not self.shadows:
                return
            tx = ctx.tx if (ctx.tx or ctx.ty) else self.unit.x
            ty = ctx.ty if (ctx.tx or ctx.ty) else self.unit.y
            best_i = min(range(len(self.shadows)), key=lambda i: math.hypot(self.shadows[i][0] - tx, self.shadows[i][1] - ty))
            sx, sy = self.shadows[best_i]
            old_x, old_y = self.unit.x, self.unit.y
            self.shadows[best_i] = (old_x, old_y)
            terrain.move_unit_safe(self.unit, sx, sy, check_cliff=False)
            dmg = 2.0 * float(self.unit.get("敏捷"))
            for px, py in ((old_x, old_y), (sx, sy)):
                for e in units_in_circle(px, py, 220.0, enemy_of=self.unit.owner):
                    deal_damage(self.unit, e, dmg, kind=DamageKind.PHYSICAL)
                    StateManager.of(e).add_state(UnitState.STUN, duration_ms=1200, source="h11_swap")

        def cast_r(ctx: CastContext) -> None:
            tgt = ctx.target
            if tgt is None:
                cands = units_in_circle(self.unit.x, self.unit.y, 700.0, enemy_of=self.unit.owner)
                tgt = cands[0] if cands else None
            if tgt is None:
                return
            hits = 1 + len(self.shadows)
            dmg = 3.2 * float(self.unit.get("攻击"))
            for _ in range(max(5, hits)):
                if tgt.is_alive():
                    deal_damage(self.unit, tgt, dmg * 1.5, kind=DamageKind.PHYSICAL)
            camera.shake(16.0, 420)

        return {
            "D": SkillSpec("h11_d", "暗影残像", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.PASSIVE, desc="位移或5次暴击留残像(上限4)，同步齐射与合击"),
            "Q": SkillSpec("h11_q", "影刃齐射", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=4500, mana_cost=35.0, on_cast=cast_q),
            "W": SkillSpec("h11_w", "影袭闪现", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=5000, mana_cost=30.0, cast_range=700.0, on_cast=cast_w),
            "E": SkillSpec("h11_e", "暗影帷幕", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.INSTANT, cooldown_ms=12000, mana_cost=40.0, on_cast=cast_e),
            "F": SkillSpec("h11_f", "移形换影", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.POINT, cooldown_ms=6000, mana_cost=20.0, cast_range=1000.0, on_cast=cast_f),
            "R": SkillSpec("h11_r", "绝影五连决", icon=r"ReplaceableTextures\CommandButtons\BTNStarWand.blp", target_type=TargetType.UNIT, cooldown_ms=20000, mana_cost=110.0, cast_range=700.0, on_cast=cast_r),
        }
