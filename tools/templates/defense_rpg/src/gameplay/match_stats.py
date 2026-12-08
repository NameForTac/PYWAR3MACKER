# -*- coding: utf-8 -*-
"""
gameplay/match_stats.py — 局内实时战绩统计（伤害/DPS/承受/击杀/Boss斩杀/构筑评分 S~C）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

from combat.c03_damage import DamageContext
from core import bus
from core.m05_timer import clock as logic_clock_ms


@dataclass
class PlayerMatchStats:
    player_id: int
    hero_name: str = "未选择"
    damage_dealt: float = 0.0
    damage_taken: float = 0.0
    kills: int = 0
    boss_kills: int = 0
    talents_picked: int = 0
    relics_devoured: int = 0

    def dps(self, elapsed_sec: float) -> float:
        return self.damage_dealt / max(1.0, elapsed_sec)

    def build_grade(self) -> str:
        score = (
            self.kills * 2.0
            + self.boss_kills * 250.0
            + self.talents_picked * 60.0
            + self.relics_devoured * 80.0
            + (self.damage_dealt / 10000.0)
        )
        if score >= 900.0:
            return "S+"
        if score >= 550.0:
            return "S"
        if score >= 300.0:
            return "A"
        if score >= 120.0:
            return "B"
        return "C"


class MatchStatsTracker:
    """订阅全局战斗事件，无侵入记录 1~4 名玩家的完整战绩数据。"""

    def __init__(self) -> None:
        self._stats: Dict[int, PlayerMatchStats] = {}
        self._start_ms: int = logic_clock_ms()
        self._inited: bool = False

    def init(self) -> None:
        if self._inited:
            return
        self._inited = True
        self._start_ms = logic_clock_ms()
        bus.on("combat:damaged", self._on_damaged)
        bus.on("combat:unit_killed", self._on_killed)
        bus.on("game:boss_killed", self._on_boss_killed)
        bus.on("gameplay:talent_picked", self._on_talent_picked)

    def reset(self) -> None:
        self._stats.clear()
        self._start_ms = logic_clock_ms()

    def register_player(self, player_id: int, hero_name: str) -> PlayerMatchStats:
        st = self._stats.get(player_id)
        if st is None:
            st = PlayerMatchStats(player_id=player_id, hero_name=hero_name)
            self._stats[player_id] = st
        else:
            st.hero_name = hero_name
        return st

    def get(self, player_id: int) -> PlayerMatchStats:
        st = self._stats.get(player_id)
        if st is None:
            st = PlayerMatchStats(player_id=player_id)
            self._stats[player_id] = st
        return st

    def elapsed_seconds(self) -> float:
        return max(1.0, (logic_clock_ms() - self._start_ms) / 1000.0)

    def all_rows(self) -> List[PlayerMatchStats]:
        return sorted(self._stats.values(), key=lambda s: s.damage_dealt, reverse=True)

    def _on_damaged(self, ctx: DamageContext) -> None:
        if ctx.cancelled or ctx.final_damage <= 0.0:
            return
        if ctx.source is not None and 0 <= ctx.source.owner.id < 4:
            self.get(ctx.source.owner.id).damage_dealt += float(ctx.final_damage)
        if ctx.target is not None and 0 <= ctx.target.owner.id < 4:
            self.get(ctx.target.owner.id).damage_taken += float(ctx.final_damage)

    def _on_killed(self, killer: Any, _victim: Any = None, *_args: Any) -> None:
        if killer is not None and 0 <= killer.owner.id < 4:
            self.get(killer.owner.id).kills += 1

    def _on_boss_killed(self, _boss: Any, *_args: Any) -> None:
        for st in self._stats.values():
            st.boss_kills += 1

    def _on_talent_picked(self, hero: Any, _card: Any = None) -> None:
        if hero is not None and 0 <= hero.owner.id < 4:
            self.get(hero.owner.id).talents_picked += 1


match_stats_tracker = MatchStatsTracker()

__all__ = ["MatchStatsTracker", "PlayerMatchStats", "match_stats_tracker"]
