# -*- coding: utf-8 -*-
"""
gameplay/wave_spawner.py — 波次刷怪器、圣域水晶基地与停怪系统（M1 最小可玩防守闭环）

特性：
1. UnitPool 高性能刷怪，主战场活怪软上限 120（超限自动延后刷怪队列，稳锁 60 FPS）；
2. 多人血量自动缩放：`1 + 0.55 * (player_count - 1)`；
3. 圣域水晶基地（SanctuaryBase）：支持基地护甲升级、停怪（120s，每局限 3 次）、基地被毁自动判负；
4. 清晰事件广播：`game:wave_start`、`game:wave_clear`、`game:base_damaged`、`game:victory`、`game:defeat`。
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, List, Optional, Tuple

from core.m01_platform import cj, in_war3, log_info, rand_int
from core.m02_event import bus
from core.m05_timer import FrameTimer, loop as timer_loop, wait as timer_wait
from core.m10_player import Player
from core.m12_unit import Unit
from core.m15_unit_pool import unit_pool
from gameplay.boss_ai import BossController, spawn_boss_by_wave, spawn_flame_lord_boss
from gameplay.loot_affix import default_boss_loot_table


@dataclass(frozen=True)
class WaveSpec:
    wave_no: int
    title: str
    unit_type: str
    count: int
    hp: float
    atk: float
    armor: float
    spawn_interval_ms: int = 800
    prep_ms: int = 12000
    gold_bounty: int = 15
    is_boss_wave: bool = False
    boss_hp: float = 0.0
    boss_atk: float = 0.0


DEFAULT_M1_WAVES: Tuple[WaveSpec, ...] = (
    WaveSpec(1, "第 1 波 · 亡灵先遣队", "hfoo", 18, hp=500.0, atk=25.0, armor=2.0, spawn_interval_ms=700, prep_ms=8000, gold_bounty=15),
    WaveSpec(2, "第 2 波 · 暗夜突袭者", "hfoo", 24, hp=1400.0, atk=55.0, armor=4.0, spawn_interval_ms=650, prep_ms=10000, gold_bounty=22),
    WaveSpec(3, "第 3 波 · 腐化重步兵", "hkni", 28, hp=3500.0, atk=120.0, armor=7.0, spawn_interval_ms=600, prep_ms=10000, gold_bounty=35),
    WaveSpec(4, "第 4 波 · 暗影精英潮", "hkni", 34, hp=8500.0, atk=240.0, armor=10.0, spawn_interval_ms=550, prep_ms=12000, gold_bounty=50),
    WaveSpec(
        5,
        "第 5 波 · 【Boss】烈焰领主降临",
        "hfoo",
        20,
        hp=18000.0,
        atk=420.0,
        armor=12.0,
        spawn_interval_ms=600,
        prep_ms=12000,
        gold_bounty=80,
        is_boss_wave=True,
        boss_hp=350_000.0,
        boss_atk=450.0,
    ),
)

DEFAULT_15_WAVES: Tuple[WaveSpec, ...] = DEFAULT_M1_WAVES + (
    WaveSpec(6, "第 6 波 · 堕落骑士团", "hkni", 38, hp=42_000.0, atk=650.0, armor=18.0, spawn_interval_ms=520, prep_ms=12000, gold_bounty=110),
    WaveSpec(7, "第 7 波 · 幽影蜘蛛潮", "ucry", 44, hp=95_000.0, atk=920.0, armor=22.0, spawn_interval_ms=480, prep_ms=12000, gold_bounty=145),
    WaveSpec(8, "第 8 波 · 血月魔导卫", "unec", 48, hp=210_000.0, atk=1350.0, armor=28.0, spawn_interval_ms=460, prep_ms=12000, gold_bounty=190),
    WaveSpec(9, "第 9 波 · 熔岩巨像军团", "ninf", 52, hp=460_000.0, atk=1950.0, armor=36.0, spawn_interval_ms=440, prep_ms=14000, gold_bounty=250),
    WaveSpec(
        10,
        "第 10 波 · 【Boss】深渊魔王降临",
        "ninf",
        30,
        hp=750_000.0,
        atk=2400.0,
        armor=40.0,
        spawn_interval_ms=500,
        prep_ms=15000,
        gold_bounty=350,
        is_boss_wave=True,
        boss_hp=4_500_000.0,
        boss_atk=1800.0,
    ),
    WaveSpec(11, "第 11 波 · 虚空魔免精锐", "hmpr", 58, hp=1_450_000.0, atk=3200.0, armor=48.0, spawn_interval_ms=400, prep_ms=12000, gold_bounty=420),
    WaveSpec(12, "第 12 波 · 暗影狂袭猎手", "edot", 64, hp=3_100_000.0, atk=4400.0, armor=56.0, spawn_interval_ms=380, prep_ms=12000, gold_bounty=520),
    WaveSpec(13, "第 13 波 · 冰霜骨龙集群", "ufro", 68, hp=6_800_000.0, atk=6000.0, armor=68.0, spawn_interval_ms=360, prep_ms=12000, gold_bounty=660),
    WaveSpec(14, "第 14 波 · 末日毁灭近卫", "ndom", 76, hp=14_000_000.0, atk=8200.0, armor=82.0, spawn_interval_ms=340, prep_ms=15000, gold_bounty=850),
    WaveSpec(
        15,
        "第 15 波 · 【终极 Boss】堕落泰坦·萨格拉斯化身",
        "ndom",
        36,
        hp=22_000_000.0,
        atk=9800.0,
        armor=90.0,
        spawn_interval_ms=450,
        prep_ms=18000,
        gold_bounty=1500,
        is_boss_wave=True,
        boss_hp=85_000_000.0,
        boss_atk=6500.0,
    ),
)


class SanctuaryBase:
    """圣域水晶主基地：监控血量、提供升级护甲与停怪(120s/限3次)。"""

    MAX_PAUSES = 3

    def __init__(self, unit: Unit, *, max_hp: float = 20000.0) -> None:
        self.unit: Unit = unit
        self.unit.set("生命上限", float(max_hp))
        self.unit.set("生命", float(max_hp))
        self.unit.set("护甲", 15.0)
        self.upgrade_level: int = 0
        self.pauses_used: int = 0

    @property
    def is_alive(self) -> bool:
        return (not self.unit.is_destroyed) and self.unit.is_alive()

    @property
    def hp_ratio(self) -> float:
        m = max(1.0, float(self.unit.max_life))
        return max(0.0, min(1.0, float(self.unit.life) / m))

    def upgrade(self) -> int:
        self.upgrade_level += 1
        self.unit.add_modifier({"护甲": 8.0, "生命上限": 5000.0}, source=f"base_upg_{self.upgrade_level}")
        self.unit.set("生命", min(self.unit.max_life, self.unit.life + 5000.0))
        return self.upgrade_level


class DefenseWaveManager:
    """1~5 波（可扩展至 15 波）防守刷怪总控。"""

    SOFT_ALIVE_CAP = 120

    def __init__(
        self,
        *,
        base: SanctuaryBase,
        spawn_points: Optional[List[Tuple[float, float]]] = None,
        waves: Tuple[WaveSpec, ...] = DEFAULT_M1_WAVES,
        player_count: int = 1,
        enemy_player_id: int = 12,
    ) -> None:
        self.base: SanctuaryBase = base
        self.spawn_points: List[Tuple[float, float]] = list(spawn_points or [(0.0, 900.0), (-450.0, 820.0), (450.0, 820.0)])
        self.waves: Tuple[WaveSpec, ...] = waves
        self.player_count: int = max(1, int(player_count))
        self.enemy_player_id: int = int(enemy_player_id)

        self.current_wave_idx: int = 0  # 0 表示尚未开始第 1 波
        self.state: str = "idle"  # idle | prep | spawning | fighting | paused | victory | defeat
        self.countdown_ms: int = 0
        self.pause_remaining_ms: int = 0

        self.active_mobs: List[Unit] = []
        self.active_boss: Optional[BossController] = None
        self._pending_spawn: int = 0
        self._spawn_accum_ms: int = 0
        self._tick_timer: Optional[FrameTimer] = None
        self._kill_sub: Any = None
        self._current_spec: Optional[WaveSpec] = None
        self._spatial: Any = None
        self._init_spatial_engine()

    def _init_spatial_engine(self) -> None:
        try:
            from utils.spatial_engine_client import SpatialEngineClient

            self._spatial = SpatialEngineClient()
        except Exception:
            self._spatial = None

    def _sync_mob_spatial(self, unit: Unit) -> None:
        sp = self._spatial
        if sp is None:
            return
        try:
            hid = int(getattr(unit, "handle_id", 0) or 0)
            if hid <= 0:
                return
            sp.upsert_unit(
                hid,
                float(getattr(unit, "x", 0.0)),
                float(getattr(unit, "y", 0.0)),
                radius=32.0,
                team_mask=1 << (int(self.enemy_player_id) & 31),
                flags=1,
            )
        except Exception:
            pass

    def _remove_mob_spatial(self, unit: Unit) -> None:
        sp = self._spatial
        if sp is None:
            return
        try:
            hid = int(getattr(unit, "handle_id", 0) or 0)
            if hid > 0:
                sp.remove_unit(hid)
        except Exception:
            pass

    def query_mobs_in_radius(self, x: float, y: float, radius: float) -> List[Unit]:
        """确定性空间网格范围查询（优先走 C/SSE2 spatial_engine v2，回退线性扫描）。"""
        r = max(0.0, float(radius))
        if self._spatial is not None:
            try:
                hits = self._spatial.query_radius(float(x), float(y), r, team_mask=1 << (int(self.enemy_player_id) & 31))
                by_id = {int(getattr(u, "handle_id", 0) or 0): u for u in self.active_mobs if not u.is_destroyed and u.is_alive()}
                return [by_id[eid] for eid in hits if eid in by_id]
            except Exception:
                pass
        r2 = r * r
        out: List[Unit] = []
        for u in sorted(self.active_mobs, key=lambda m: int(getattr(m, "handle_id", 0) or 0)):
            if u.is_destroyed or not u.is_alive():
                continue
            dx = float(u.x) - float(x)
            dy = float(u.y) - float(y)
            if dx * dx + dy * dy <= r2:
                out.append(u)
        return out

    def export_mob_render_instances(self) -> Any:
        """导出只读 32B 渲染实例视图，供 d3d9_instancing VAT 批量渲染直连。"""
        if self._spatial is None:
            return None
        try:
            return self._spatial.export_render_instances()
        except Exception:
            return None

    @property
    def hp_scale(self) -> float:
        return 1.0 + 0.55 * max(0, self.player_count - 1)

    @property
    def alive_mob_count(self) -> int:
        return sum(1 for u in self.active_mobs if not u.is_destroyed and u.is_alive())

    def start(self) -> None:
        if self._tick_timer is not None:
            return
        if self._spatial is not None:
            try:
                self._spatial.reset()
            except Exception:
                pass
        self._enter_prep(0)
        self._kill_sub = bus.on("combat:unit_killed", self._on_wave_mob_killed)
        self._tick_timer = timer_loop(200, self._on_tick)

    def stop(self) -> None:
        if self._kill_sub is not None:
            self._kill_sub.remove()
            self._kill_sub = None
        if self._tick_timer is not None:
            self._tick_timer.remove()
            self._tick_timer = None
        if self.active_boss is not None:
            self.active_boss.stop()
            self.active_boss = None
        for u in list(self.active_mobs):
            self._remove_mob_spatial(u)
            if not u.is_destroyed:
                unit_pool.release(u)
        self.active_mobs.clear()
        if self._spatial is not None:
            try:
                self._spatial.reset()
            except Exception:
                pass
        self.state = "idle"

    def trigger_pause_wave(self, duration_ms: int = 120_000) -> bool:
        """停怪：延长当前备战倒计时 120 秒（每局最多 3 次）。"""
        if self.base.pauses_used >= self.base.MAX_PAUSES:
            return False
        if self.state not in ("prep", "spawning", "fighting"):
            return False
        self.base.pauses_used += 1
        self.pause_remaining_ms += max(1000, int(duration_ms))
        bus.emit("game:wave_paused", self.pause_remaining_ms, self.base.pauses_used)
        log_info(f"[Wave] 圣域静滞已开启！停怪 {duration_ms // 1000} 秒 ({self.base.pauses_used}/{self.base.MAX_PAUSES})")
        return True

    def _enter_prep(self, wave_idx: int) -> None:
        if wave_idx >= len(self.waves):
            self.state = "victory"
            bus.emit("game:victory", self)
            log_info("[Wave] 全部防守波次已通关！圣域获胜！")
            return
        self.current_wave_idx = wave_idx
        self._current_spec = self.waves[wave_idx]
        self.state = "prep"
        self.countdown_ms = self._current_spec.prep_ms
        bus.emit("game:wave_prep", self._current_spec, self.countdown_ms)

    def _begin_wave(self) -> None:
        spec = self._current_spec
        if spec is None:
            return
        self.state = "spawning"
        self._pending_spawn = spec.count
        self._spawn_accum_ms = spec.spawn_interval_ms
        bus.emit("game:wave_start", spec)
        log_info(f"[Wave] {spec.title} 开始进攻！(数量={spec.count}, 倍率={self.hp_scale:.2f}x)")

        if spec.is_boss_wave:
            bx, by = self.spawn_points[0]
            self.active_boss = spawn_boss_by_wave(
                spec.wave_no,
                bx,
                by,
                hp=spec.boss_hp * self.hp_scale,
                atk=spec.boss_atk,
                owner=self.enemy_player_id,
            )
            self._order_attack_base(self.active_boss.unit)

    def _order_attack_base(self, unit: Unit) -> None:
        if in_war3() and cj is not None and unit.game_ref:
            try:
                cj.IssuePointOrder(unit.game_ref, "attack", float(self.base.unit.x), float(self.base.unit.y))
            except Exception:
                pass

    def _spawn_one_mob(self, spec: WaveSpec) -> Unit:
        pt = self.spawn_points[(spec.count - self._pending_spawn) % len(self.spawn_points)]
        sx = pt[0] + rand_int(-60, 60)
        sy = pt[1] + rand_int(-60, 60)
        u = unit_pool.acquire(self.enemy_player_id, spec.unit_type, sx, sy, 270.0)
        hp = spec.hp * self.hp_scale
        u.set("生命上限", hp)
        u.set("生命", hp)
        u.set("攻击", spec.atk)
        u.set("护甲", spec.armor)
        u._wave_bounty = int(spec.gold_bounty)  # type: ignore[attr-defined]
        u._wave_exp = int(max(35, spec.wave_no * 30))  # type: ignore[attr-defined]
        self._order_attack_base(u)
        self.active_mobs.append(u)
        self._sync_mob_spatial(u)
        return u

    def _on_wave_mob_killed(self, killer: Any, victim: Any = None, *_args: Any) -> None:
        if victim is None or killer is None:
            return
        bounty = int(getattr(victim, "_wave_bounty", 0) or 0)
        exp_val = int(getattr(victim, "_wave_exp", 0) or 0)
        if bounty <= 0 and exp_val <= 0:
            return
        victim._wave_bounty = 0  # type: ignore[attr-defined]
        victim._wave_exp = 0  # type: ignore[attr-defined]
        owner = getattr(killer, "owner", None)
        if owner is not None and 0 <= owner.id < 4:
            if bounty > 0:
                Player(owner.id).gold += bounty
            if exp_val > 0 and hasattr(killer, "add_exp"):
                killer.add_exp(exp_val)

    def _cleanup_dead_mobs(self) -> None:
        alive: List[Unit] = []
        for u in self.active_mobs:
            if u.is_destroyed:
                self._remove_mob_spatial(u)
                continue
            if not u.is_alive():
                self._remove_mob_spatial(u)
                # 精英/小怪极小概率掉随机词缀装，回收进池
                if rand_int(1, 100) <= 6:
                    default_boss_loot_table.drop_at(u.x, u.y, tier=max(1, (self.current_wave_idx + 1) // 3), count=1)
                unit_pool.release(u)
                continue
            self._sync_mob_spatial(u)
            alive.append(u)
        self.active_mobs = alive

    def _on_tick(self, _t: Optional[FrameTimer] = None) -> None:
        if self.state in ("idle", "victory", "defeat"):
            return

        # 1. 检查基地是否被毁
        if not self.base.is_alive:
            self.state = "defeat"
            bus.emit("game:defeat", self)
            log_info("[Wave] 圣域水晶已被摧毁，防守失败！")
            return

        self._cleanup_dead_mobs()
        dt = 200

        # 2. 停怪期间冻结备战倒计时
        if self.pause_remaining_ms > 0:
            self.pause_remaining_ms = max(0, self.pause_remaining_ms - dt)
            return

        # 3. 备战倒计时
        if self.state == "prep":
            self.countdown_ms = max(0, self.countdown_ms - dt)
            if self.countdown_ms <= 0:
                self._begin_wave()
            return

        # 4. 刷怪中（受 SOFT_ALIVE_CAP=120 保护）
        if self.state == "spawning" and self._current_spec is not None:
            self._spawn_accum_ms += dt
            if self._spawn_accum_ms >= self._current_spec.spawn_interval_ms:
                if len(self.active_mobs) < self.SOFT_ALIVE_CAP:
                    self._spawn_accum_ms = 0
                    self._spawn_one_mob(self._current_spec)
                    self._pending_spawn -= 1
                    if self._pending_spawn <= 0:
                        self.state = "fighting"
            return

        # 5. 清场判定
        if self.state == "fighting":
            boss_alive = self.active_boss is not None and self.active_boss.is_alive
            if not self.active_mobs and not boss_alive:
                if self.active_boss is not None:
                    self.active_boss._handle_death()
                    self.active_boss = None
                cleared = self._current_spec
                bus.emit("game:wave_clear", cleared)
                log_info(f"[Wave] {cleared.title if cleared else ''} 清场完成！")
                self._enter_prep(self.current_wave_idx + 1)


__all__ = [
    "DEFAULT_15_WAVES",
    "DEFAULT_M1_WAVES",
    "DefenseWaveManager",
    "SanctuaryBase",
    "WaveSpec",
]
