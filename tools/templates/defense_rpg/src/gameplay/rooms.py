# -*- coding: utf-8 -*-
"""
gameplay/rooms.py — 1~4 号独立练功房 + 三大挑战秘境（套装秘境 / 词缀矿洞 / 专属试炼房）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from core import Player, Unit, bus, log_info, terrain, unit_pool
from core.m01_platform import rand_float
from core.m05_timer import FrameTimer, loop as timer_loop
from gameplay.loot_affix import default_boss_loot_table
from gameplay.shop_craft import grant_exclusive_weapon
from gameplay.talent_draft import talent_draft_manager

# 练功房坐标（西侧隔离区，1~4 号房）
TRAINING_ROOM_COORDS: Dict[int, Tuple[float, float]] = {
    0: (-2400.0, 900.0),
    1: (-2400.0, 300.0),
    2: (-2400.0, -300.0),
    3: (-2400.0, -900.0),
}

# 三大挑战秘境坐标（东侧隔离区）
CHALLENGE_ROOM_COORDS: Dict[str, Tuple[float, float]] = {
    "set_dungeon": (2400.0, 700.0),
    "affix_mine": (2400.0, 0.0),
    "exclusive_trial": (2400.0, -700.0),
}

HOME_POINT: Tuple[float, float] = (0.0, -480.0)


@dataclass
class TrainingRoomState:
    player_id: int
    mode: str = "gold"  # "gold" | "exp" | "lumber"
    tier: int = 1
    active: bool = False
    mobs: List[Unit] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.mobs is None:
            self.mobs = []


class RoomArenaManager:
    """管理 1~4 号玩家独立练功房（单房上限 28 怪）与三大挑战秘境。"""

    MAX_MOBS_PER_TRAINING_ROOM = 28

    def __init__(self, enemy_player_id: int = 12) -> None:
        self.enemy_player_id = enemy_player_id
        self.training_rooms: Dict[int, TrainingRoomState] = {
            pid: TrainingRoomState(player_id=pid) for pid in range(4)
        }
        self._challenge_bosses: Dict[int, Tuple[str, int, str, Unit]] = {}  # id(boss_u) -> (room_kind, tier, hero_id, hero_u)
        self._trial_cleared: Dict[int, bool] = {}  # player_id -> cleared
        self._timer: Optional[FrameTimer] = None
        self._inited = False

    def init(self) -> None:
        if self._inited:
            return
        self._inited = True
        bus.on("combat:unit_killed", self._on_unit_killed)
        self._timer = timer_loop(1500, self._on_tick)

    def stop(self) -> None:
        if self._timer is not None:
            self._timer.remove()
            self._timer = None
        for room in self.training_rooms.values():
            room.active = False
            for u in list(room.mobs):
                if not getattr(u, "is_destroyed", False):
                    unit_pool.release(u)
            room.mobs.clear()
        self._challenge_bosses.clear()

    # ---- 练功房 ----
    def enter_training_room(self, hero: Unit, *, mode: str = "gold", tier: int = 1) -> Tuple[float, float]:
        pid = hero.owner.id % 4
        room = self.training_rooms[pid]
        room.mode = mode if mode in ("gold", "exp", "lumber") else "gold"
        room.tier = max(1, min(3, int(tier)))
        room.active = True
        cx, cy = TRAINING_ROOM_COORDS[pid]
        terrain.move_unit_safe(hero, cx - 220.0, cy, check_cliff=False)
        self._refill_training_room(room)
        log_info(f"[Room] 玩家{pid} 进入 {pid + 1} 号练功房 (模式={room.mode}, 阶={room.tier})")
        return cx, cy

    def switch_training_mode(self, player_id: int, mode: str, tier: int = 1) -> None:
        room = self.training_rooms[player_id % 4]
        room.mode = mode if mode in ("gold", "exp", "lumber") else "gold"
        room.tier = max(1, min(3, int(tier)))

    def return_home(self, hero: Unit) -> Tuple[float, float]:
        pid = hero.owner.id % 4
        room = self.training_rooms[pid]
        room.active = False
        terrain.move_unit_safe(hero, HOME_POINT[0], HOME_POINT[1], check_cliff=False)
        return HOME_POINT

    def _refill_training_room(self, room: TrainingRoomState) -> None:
        room.mobs = [u for u in room.mobs if not getattr(u, "is_destroyed", False) and u.is_alive()]
        need = self.MAX_MOBS_PER_TRAINING_ROOM - len(room.mobs)
        if need <= 0:
            return
        cx, cy = TRAINING_ROOM_COORDS[room.player_id]
        type_map = {"gold": "hfoo", "exp": "ugho", "lumber": "ngsp"}
        utype = type_map.get(room.mode, "hfoo")
        hp = 450.0 * (3.5 ** (room.tier - 1))
        atk = 22.0 * (2.5 ** (room.tier - 1))
        batch = min(need, 8)
        for _ in range(batch):
            ox = cx + rand_float(-260.0, 260.0)
            oy = cy + rand_float(-220.0, 220.0)
            u = unit_pool.acquire(self.enemy_player_id, utype, ox, oy, 180.0)
            u.set("生命上限", hp)
            u.set("生命", hp)
            u.set("攻击", atk)
            u._training_meta = (room.player_id, room.mode, room.tier)  # type: ignore[attr-defined]
            room.mobs.append(u)

    def _on_tick(self, _t: Any = None) -> None:
        for room in self.training_rooms.values():
            if room.active:
                self._refill_training_room(room)

    # ---- 三大挑战秘境 ----
    def enter_challenge(self, hero: Unit, room_kind: str, *, tier: int = 1, hero_id: str = "h01_paladin") -> Optional[Unit]:
        """传送英雄进入指定挑战房并刷出挑战 Boss（set_dungeon / affix_mine / exclusive_trial）。"""
        if room_kind not in CHALLENGE_ROOM_COORDS:
            return None
        cx, cy = CHALLENGE_ROOM_COORDS[room_kind]
        terrain.move_unit_safe(hero, cx - 260.0, cy, check_cliff=False)

        tier = max(1, min(3, int(tier)))
        type_map = {"set_dungeon": "ninf", "affix_mine": "ngst", "exclusive_trial": "Nfir"}
        hp_map = {"set_dungeon": 18000.0 * (3.0 ** (tier - 1)), "affix_mine": 12000.0 * (2.5 ** (tier - 1)), "exclusive_trial": 45000.0}
        boss = Unit.create(self.enemy_player_id, type_map[room_kind], cx + 180.0, cy, 180.0)
        hp = hp_map[room_kind]
        boss.set("生命上限", hp)
        boss.set("生命", hp)
        boss.set("攻击", 260.0 * tier)
        boss.set("护甲", 18.0 * tier)
        self._challenge_bosses[id(boss)] = (room_kind, tier, hero_id, hero)
        log_info(f"[Room] {getattr(hero, 'name', '英雄')} 进入挑战秘境 [{room_kind}] (阶={tier})")
        return boss

    def _on_unit_killed(self, killer: Any, victim: Any = None, *_args: Any) -> None:
        if victim is None:
            return
        # 1. 练功房小怪资源产出
        meta = getattr(victim, "_training_meta", None)
        if meta is not None:
            pid, mode, tier = meta
            p = Player(pid)
            if mode == "gold":
                p.gold += 35 * tier
            elif mode == "lumber":
                p.lumber += max(1, tier)
            else:
                p.gold += 15 * tier
                if killer is not None and hasattr(killer, "add_exp"):
                    killer.add_exp(120 * tier)
            return

        # 2. 挑战秘境 Boss 击杀结算
        cinfo = self._challenge_bosses.pop(id(victim), None)
        if cinfo is None:
            return
        room_kind, tier, hero_id, hero = cinfo
        p = hero.owner
        if room_kind == "set_dungeon":
            default_boss_loot_table.drop_at(victim.x, victim.y, tier=tier, count=2)
            p.gold += 1500 * tier
            log_info(f"[Room] 套装秘境(阶{tier})通关！掉落 2 件套装词缀装备")
        elif room_kind == "affix_mine":
            p.lumber += 12 * tier
            p.gold += 1000 * tier
            log_info(f"[Room] 词缀矿洞(阶{tier})通关！获得木材 +{12 * tier}")
        elif room_kind == "exclusive_trial":
            grant_exclusive_weapon(hero, hero_id)
            if not self._trial_cleared.get(hero.owner.id, False):
                self._trial_cleared[hero.owner.id] = True
                talent_draft_manager.offer_draft(hero, min_rarity=3, reason="专属试炼通关")
            log_info(f"[Room] 专属试炼通关！解锁 [{hero_id}] 专属橙武与紫/橙进化")


room_arena_manager = RoomArenaManager()

__all__ = [
    "CHALLENGE_ROOM_COORDS",
    "HOME_POINT",
    "RoomArenaManager",
    "TRAINING_ROOM_COORDS",
    "TrainingRoomState",
    "room_arena_manager",
]
