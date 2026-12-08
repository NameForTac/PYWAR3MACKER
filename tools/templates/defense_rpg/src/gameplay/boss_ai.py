# -*- coding: utf-8 -*-
"""
gameplay/boss_ai.py — 多阶段 Boss 行为机（红圈/直线/扇形预警 + 霸体转阶段 + 牵引 + 弹幕 + 震屏 + 必掉词缀神装）

M1 首发 Boss：第 5 波【烈焰领主 · 拉格纳】
- P1 (100% ~ 50% 血量)：每 5.5s 施放红圈陨石预警，每 9s 施放直线烈焰波预警；
- 转阶段 (血量 <= 50%)：挂 5s 霸体(UNSTOPPABLE) + 局部强震屏 + 黑洞吸人(Mover.pull) + 1.5s 巨型红圈引爆；
- P2 (50% ~ 0% 血量)：技能节奏加快 30%，并追加 8 向穿透烈焰弹幕(Missile.launch_line)；
- 击杀：触发 `game:boss_killed` 事件，自动通过 `default_boss_loot_table` 掉落 2 件紫/橙词缀神装光柱！
"""
from __future__ import annotations

import math
from typing import Any, Callable, Optional

from combat.c03_damage import DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c06_missile import Missile
from combat.c12_state import StateManager, UnitState
from combat.c13_mover import MotionPriority, mover_manager
from combat.c14_geometry import telegraph, units_in_cone, units_in_line
from core.m01_platform import log_info, rand_float
from core.m02_event import bus
from core.m05_timer import FrameTimer, loop as timer_loop
from core.m12_unit import Unit
from core.m15_unit_pool import unit_pool
from core.m16_effect_pool import effect_pool
from core.m20_camera import camera
from gameplay.loot_affix import LootTable, default_boss_loot_table


class BossController:
    """多阶段 Boss AI 控制器（纯帧轮盘驱动，100% 联机确定性，死亡自动停表零泄漏）。"""

    def __init__(
        self,
        unit: Unit,
        *,
        name: str = "烈焰领主 · 拉格纳",
        tier: int = 1,
        loot_table: Optional[LootTable] = None,
        loot_count: int = 2,
        tick_ms: int = 500,
        archetype: str = "flame_lord",
        max_phases: int = 2,
        on_phase_change: Optional[Callable[["BossController", int], None]] = None,
    ) -> None:
        self.unit: Unit = unit
        self.name: str = str(name)
        self.tier: int = max(1, int(tier))
        self.loot_table: LootTable = loot_table or default_boss_loot_table
        self.loot_count: int = max(1, int(loot_count))
        self.tick_ms: int = max(100, int(tick_ms))
        self.archetype: str = str(archetype)
        self.max_phases: int = max(2, int(max_phases))
        self.on_phase_change = on_phase_change

        self.phase: int = 1
        self._elapsed_ms: int = 0
        self._meteor_cd_ms: int = 2000
        self._line_cd_ms: int = 4500
        self._volley_cd_ms: int = 3500
        self._stopped: bool = False
        self._death_handled: bool = False
        self._timer: Optional[FrameTimer] = None

        self._start()

    def _start(self) -> None:
        self._timer = timer_loop(self.tick_ms, self._on_tick)
        bus.emit("game:boss_spawn", self)
        log_info(f"[BossAI] {self.name} 降临战场 (HP={self.unit.max_life:.0f})")

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        if self._timer is not None:
            self._timer.remove()
            self._timer = None

    @property
    def is_alive(self) -> bool:
        return (not self._stopped) and (not self.unit.is_destroyed) and self.unit.is_alive()

    @property
    def hp_ratio(self) -> float:
        m = max(1.0, float(getattr(self.unit, "max_life", 1.0)))
        return max(0.0, min(1.0, float(getattr(self.unit, "life", 0.0)) / m))

    def _find_nearest_enemy_hero_or_unit(self, radius: float = 1100.0) -> Optional[Unit]:
        enemies = units_in_circle(self.unit.x, self.unit.y, radius, enemy_of=self.unit.owner)
        if not enemies:
            return None
        bx, by = self.unit.x, self.unit.y
        enemies.sort(key=lambda u: (u.x - bx) ** 2 + (u.y - by) ** 2)
        return enemies[0]

    def _trigger_phase_2(self) -> None:
        if self.phase >= 2:
            return
        self.phase = 2
        # 霸体 5 秒 + 震屏 + 周围吸人 + 1.5s 巨型红圈毁灭爆破
        StateManager.of(self.unit).add_state(UnitState.UNSTOPPABLE, source="boss_phase2", duration_ms=5000)
        camera.shake(intensity=22.0, duration_ms=450, source_x=self.unit.x, source_y=self.unit.y)
        bx, by = self.unit.x, self.unit.y
        for e in units_in_circle(bx, by, 560.0, enemy_of=self.unit.owner):
            mover_manager.pull(e, bx, by, speed=420.0, duration_ms=450, stop_radius=120.0, priority=MotionPriority.HIGH, involuntary=True)

        base_dmg = max(120.0, float(self.unit.get("攻击")) * 3.2)

        def _detonate(_h: Any) -> None:
            if not self.is_alive:
                return
            effect_pool.play_once(r"Abilities\Spells\Other\Incinerate\FireLordDeathExplode.mdl", self.unit.x, self.unit.y, duration_ms=700)
            camera.shake(intensity=26.0, duration_ms=350, source_x=self.unit.x, source_y=self.unit.y)
            for hit_u in units_in_circle(self.unit.x, self.unit.y, 360.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, hit_u, base_dmg, kind=DamageKind.MAGICAL)

        telegraph.spawn_circle(bx, by, 360.0, duration_ms=1500, marker_count=10, on_complete=_detonate)
        bus.emit("game:boss_phase", self, 2)
        if callable(self.on_phase_change):
            self.on_phase_change(self, 2)
        log_info(f"[BossAI] {self.name} 进入第二阶段（霸体狂暴 + 黑洞红圈引爆）！")

    def _cast_meteor(self, target: Unit) -> None:
        tx, ty = target.x, target.y
        dmg = max(80.0, float(self.unit.get("攻击")) * 2.2)

        def _hit(_h: Any) -> None:
            if not self.is_alive:
                return
            effect_pool.play_once(r"Abilities\Spells\Other\Doom\DoomDeath.mdl", tx, ty, duration_ms=600)
            camera.shake(intensity=14.0, duration_ms=220, source_x=tx, source_y=ty)
            for u in units_in_circle(tx, ty, 220.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, u, dmg, kind=DamageKind.MAGICAL)

        telegraph.spawn_circle(tx, ty, 220.0, duration_ms=1100, marker_count=8, on_complete=_hit)

    def _cast_fire_line(self, target: Unit) -> None:
        sx, sy = self.unit.x, self.unit.y
        ang = math.atan2(target.y - sy, target.x - sx)
        ex, ey = sx + math.cos(ang) * 780.0, sy + math.sin(ang) * 780.0
        dmg = max(90.0, float(self.unit.get("攻击")) * 2.5)

        def _hit(_h: Any) -> None:
            if not self.is_alive:
                return
            for u in units_in_line(sx, sy, ex, ey, 110.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, u, dmg, kind=DamageKind.MAGICAL)

        telegraph.spawn_line(sx, sy, ex, ey, 110.0, duration_ms=1000, steps=6, on_complete=_hit)

    def _trigger_phase_3(self) -> None:
        if self.phase >= 3:
            return
        self.phase = 3
        StateManager.of(self.unit).add_state(UnitState.UNSTOPPABLE, source="boss_phase3", duration_ms=8000)
        camera.shake(intensity=30.0, duration_ms=600, source_x=self.unit.x, source_y=self.unit.y)
        # 堕落泰坦三阶段：召唤 4 名深渊卫队 + 12 向灭世弹幕
        for k in range(4):
            ang = (math.tau * k) / 4.0
            gx, gy = self.unit.x + math.cos(ang) * 260.0, self.unit.y + math.sin(ang) * 260.0
            guard = unit_pool.acquire(self.unit.owner.id, "ninf", gx, gy, 270.0)
            guard.set("生命上限", max(2000.0, float(self.unit.max_life) * 0.04))
            guard.set("生命", guard.max_life)
            guard.set("攻击", float(self.unit.get("攻击")) * 0.6)
        self._cast_p2_fire_volley(count=12)
        bus.emit("game:boss_phase", self, 3)
        if callable(self.on_phase_change):
            self.on_phase_change(self, 3)
        log_info(f"[BossAI] {self.name} 进入终极第三阶段（霸体灭世 + 深渊卫队召唤）！")

    def _cast_cone_cleave(self, target: Unit) -> None:
        sx, sy = self.unit.x, self.unit.y
        ang = math.atan2(target.y - sy, target.x - sx)
        dmg = max(110.0, float(self.unit.get("攻击")) * 2.8)

        def _hit(_h: Any) -> None:
            if not self.is_alive:
                return
            camera.shake(intensity=16.0, duration_ms=260, source_x=sx, source_y=sy)
            for u in units_in_cone(sx, sy, 460.0, ang, math.radians(85.0), enemy_of=self.unit.owner):
                deal_damage(self.unit, u, dmg, kind=DamageKind.PHYSICAL)

        telegraph.spawn_cone(sx, sy, 460.0, ang, math.radians(85.0), duration_ms=1000, on_complete=_hit)

    def _cast_titan_leap(self, target: Unit) -> None:
        tx, ty = target.x, target.y
        dmg = max(150.0, float(self.unit.get("攻击")) * 3.4)

        def _land(_m: Any) -> None:
            if not self.is_alive:
                return
            camera.shake(intensity=24.0, duration_ms=360, source_x=self.unit.x, source_y=self.unit.y)
            effect_pool.play_once(r"Abilities\Spells\Other\Doom\DoomDeath.mdl", self.unit.x, self.unit.y, duration_ms=700)
            for u in units_in_circle(self.unit.x, self.unit.y, 340.0, enemy_of=self.unit.owner):
                deal_damage(self.unit, u, dmg, kind=DamageKind.PHYSICAL)
                StateManager.of(u).add_state(UnitState.STUN, duration_ms=1200, source="titan_leap")

        mover_manager.leap(self.unit, tx, ty, duration_ms=650, arc_height=280.0, priority=MotionPriority.HIGH, on_finish=_land)

    def _cast_p2_fire_volley(self, count: int = 8) -> None:
        dmg = max(55.0, float(self.unit.get("攻击")) * 1.4)
        for k in range(count):
            ang = (math.tau * k) / float(count)
            Missile.launch_line(
                self.unit,
                self.unit.x + math.cos(ang) * 800.0,
                self.unit.y + math.sin(ang) * 800.0,
                speed=720.0,
                radius=65.0,
                max_distance=800.0,
                pierce=0,
                model=r"Abilities\Weapons\PhoenixMissile\Phoenix_Missile.mdl",
                on_hit=lambda _m, u, d=dmg: deal_damage(self.unit, u, d, kind=DamageKind.MAGICAL),
            )

    def _on_tick(self, _t: Optional[FrameTimer] = None) -> None:
        if self._stopped:
            return
        if self.unit.is_destroyed or not self.unit.is_alive():
            self._handle_death()
            return

        dt = self.tick_ms
        self._elapsed_ms += dt

        p2_threshold = 0.65 if self.max_phases >= 3 else 0.50
        if self.phase == 1 and self.hp_ratio <= p2_threshold:
            self._trigger_phase_2()
        elif self.max_phases >= 3 and self.phase == 2 and self.hp_ratio <= 0.30:
            self._trigger_phase_3()

        cd_scale = 0.55 if self.phase >= 3 else (0.70 if self.phase >= 2 else 1.0)
        self._meteor_cd_ms -= dt
        self._line_cd_ms -= dt
        if self.phase >= 2:
            self._volley_cd_ms -= dt

        tgt = self._find_nearest_enemy_hero_or_unit()
        if tgt is None:
            return

        if self._meteor_cd_ms <= 0:
            self._meteor_cd_ms = int(5500 * cd_scale)
            if self.archetype == "abyss_lord":
                self._cast_cone_cleave(tgt)
            elif self.archetype == "fallen_titan" and self.phase >= 2:
                self._cast_titan_leap(tgt)
            else:
                self._cast_meteor(tgt)
        elif self._line_cd_ms <= 0:
            self._line_cd_ms = int(9000 * cd_scale)
            if self.archetype == "abyss_lord":
                ang = math.atan2(tgt.y - self.unit.y, tgt.x - self.unit.x)
                dist = min(720.0, max(160.0, math.hypot(tgt.x - self.unit.x, tgt.y - self.unit.y)))
                mover_manager.dash(self.unit, ang, dist, duration_ms=450, hit_radius=120.0, priority=MotionPriority.HIGH)
            else:
                self._cast_fire_line(tgt)
        elif self.phase >= 2 and self._volley_cd_ms <= 0:
            self._volley_cd_ms = int(6500 * cd_scale)
            self._cast_p2_fire_volley(count=12 if self.phase >= 3 else 8)

    def _handle_death(self) -> None:
        if self._death_handled:
            return
        self._death_handled = True
        self.stop()
        dropped = self.loot_table.drop_at(self.unit.x, self.unit.y, tier=self.tier, count=self.loot_count)
        bus.emit("game:boss_killed", self, dropped)
        log_info(f"[BossAI] {self.name} 已被斩杀！掉落 {len(dropped)} 件词缀神装光柱")


def spawn_flame_lord_boss(
    x: float,
    y: float,
    *,
    hp: float = 350_000.0,
    atk: float = 450.0,
    armor: float = 18.0,
    tier: int = 1,
    owner: int = 12,
) -> BossController:
    """生成第 5 波多阶段 Boss【烈焰领主 · 拉格纳】并挂载 BossController。"""
    u = Unit.create(owner, "Nfir", float(x), float(y), 270.0)
    u.set("生命上限", float(hp))
    u.set("生命", float(hp))
    u.set("攻击", float(atk))
    u.set("护甲", float(armor))
    return BossController(u, name="烈焰领主 · 拉格纳", tier=tier, loot_count=2, archetype="flame_lord", max_phases=2)


def spawn_abyss_lord_boss(
    x: float,
    y: float,
    *,
    hp: float = 4_500_000.0,
    atk: float = 1800.0,
    armor: float = 45.0,
    tier: int = 2,
    owner: int = 12,
) -> BossController:
    """生成第 10 波多阶段 Boss【深渊魔王 · 玛诺洛斯】（扇形劈砍 + 冲锋 + 黑洞引爆）。"""
    u = Unit.create(owner, "Nplh", float(x), float(y), 270.0)
    u.set("生命上限", float(hp))
    u.set("生命", float(hp))
    u.set("攻击", float(atk))
    u.set("护甲", float(armor))
    return BossController(u, name="深渊魔王 · 玛诺洛斯", tier=tier, loot_count=3, archetype="abyss_lord", max_phases=2)


def spawn_fallen_titan_boss(
    x: float,
    y: float,
    *,
    hp: float = 85_000_000.0,
    atk: float = 6500.0,
    armor: float = 95.0,
    tier: int = 3,
    owner: int = 12,
) -> BossController:
    """生成第 15 波三阶段终极 Boss【堕落泰坦 · 萨格拉斯化身】（3D 跳砸 + 全屏弹幕 + 三阶段召唤卫队）。"""
    u = Unit.create(owner, "Ndoom", float(x), float(y), 270.0)
    u.set("生命上限", float(hp))
    u.set("生命", float(hp))
    u.set("攻击", float(atk))
    u.set("护甲", float(armor))
    return BossController(u, name="堕落泰坦 · 萨格拉斯化身", tier=tier, loot_count=4, archetype="fallen_titan", max_phases=3)


def spawn_boss_by_wave(
    wave_no: int,
    x: float,
    y: float,
    *,
    hp: float,
    atk: float,
    owner: int = 12,
) -> BossController:
    """按波次自动派发第 5 / 10 / 15 波专属多阶段 Boss。"""
    if wave_no >= 15:
        return spawn_fallen_titan_boss(x, y, hp=hp, atk=atk, tier=3, owner=owner)
    if wave_no >= 10:
        return spawn_abyss_lord_boss(x, y, hp=hp, atk=atk, tier=2, owner=owner)
    return spawn_flame_lord_boss(x, y, hp=hp, atk=atk, tier=1, owner=owner)


__all__ = [
    "BossController",
    "spawn_abyss_lord_boss",
    "spawn_boss_by_wave",
    "spawn_fallen_titan_boss",
    "spawn_flame_lord_boss",
]
