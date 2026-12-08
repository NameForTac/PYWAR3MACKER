# -*- coding: utf-8 -*-
"""
game_ui/hud_models.py — 局内 HUD 业务数据结构与地图原生单位只读代理
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Optional

from core.m10_player import Player

if TYPE_CHECKING:
    from game_ui.war3_hud import CustomWar3HUD


@dataclass
class SkillSlotConfig:
    skill_id: str
    name: str
    icon: str
    hotkey: str = ""
    mana_cost: float = 0.0
    cooldown_ms: int = 0
    desc: str = ""
    on_cast: Optional[Callable[[Any, Any, "SkillSlotConfig"], None]] = None


@dataclass
class ItemSlotConfig:
    item_id: str
    name: str
    icon: str
    charges: int = 1
    cooldown_ms: int = 0
    desc: str = ""
    on_use: Optional[Callable[[Any, Any, "ItemSlotConfig"], None]] = None
    on_right_click: Optional[Callable[["CustomWar3HUD", int, "ItemSlotConfig"], None]] = None


class War3UnitProxy:
    """轻量只读代理：用于未通过 Python Unit.create 创建的地图原生单位/野怪/建筑句柄"""

    __slots__ = ("game_ref", "is_destroyed")

    def __init__(self, handle: Any) -> None:
        self.game_ref = handle
        self.is_destroyed = False

    @property
    def type_id(self) -> int:
        try:
            from core.m01_platform import cj

            return int(cj.GetUnitTypeId(self.game_ref) or 0)
        except Exception:
            return 0

    @property
    def name(self) -> str:
        try:
            from core.m01_platform import cj

            return str(cj.GetUnitName(self.game_ref) or "单位")
        except Exception:
            return "单位"

    @property
    def proper_name(self) -> Optional[str]:
        if not self.is_hero_unit():
            return None
        try:
            from core.m01_platform import cj

            pn = cj.GetHeroProperName(self.game_ref)
            return str(pn) if pn else None
        except Exception:
            return None

    @property
    def owner(self) -> Optional[Player]:
        try:
            from core.m01_platform import cj

            p = cj.GetOwningPlayer(self.game_ref)
            pid = int(cj.GetPlayerId(p))
            return Player.get(pid)
        except Exception:
            return None

    @property
    def life(self) -> float:
        try:
            from core.m01_platform import cj

            return float(cj.GetWidgetLife(self.game_ref) or 0.0)
        except Exception:
            return 0.0

    @property
    def max_life(self) -> float:
        try:
            from core.m01_platform import cj

            return float(cj.GetUnitState(self.game_ref, cj.UNIT_STATE_MAX_LIFE) or 1.0)
        except Exception:
            return 1.0

    @property
    def mana(self) -> float:
        try:
            from core.m01_platform import cj

            return float(cj.GetUnitState(self.game_ref, cj.UNIT_STATE_MANA) or 0.0)
        except Exception:
            return 0.0

    @property
    def max_mana(self) -> float:
        try:
            from core.m01_platform import cj

            return float(cj.GetUnitState(self.game_ref, cj.UNIT_STATE_MAX_MANA) or 0.0)
        except Exception:
            return 0.0

    def is_alive(self) -> bool:
        return self.life > 0.405

    def is_hero_unit(self) -> bool:
        try:
            from core.m01_platform import cj

            return bool(cj.IsUnitType(self.game_ref, cj.UNIT_TYPE_HERO))
        except Exception:
            return False

    @property
    def is_hero(self) -> bool:
        return self.is_hero_unit()

    @property
    def x(self) -> float:
        try:
            from core.m01_platform import cj

            return float(cj.GetUnitX(self.game_ref) or 0.0)
        except Exception:
            return 0.0

    @property
    def y(self) -> float:
        try:
            from core.m01_platform import cj

            return float(cj.GetUnitY(self.game_ref) or 0.0)
        except Exception:
            return 0.0

    @property
    def level(self) -> int:
        return self.get_level() if self.is_hero_unit() else 1

    @property
    def xp(self) -> int:
        return self.get_experience() if self.is_hero_unit() else 0

    def get_level(self) -> int:
        try:
            from core.m01_platform import cj

            return int(cj.GetHeroLevel(self.game_ref) or 1)
        except Exception:
            return 1

    def get_experience(self) -> int:
        try:
            from core.m01_platform import cj

            return int(cj.GetHeroXP(self.game_ref) or 0)
        except Exception:
            return 0

    def get_strength(self, include_bonuses: bool = True) -> int:
        try:
            from core.m01_platform import cj

            return int(cj.GetHeroStr(self.game_ref, bool(include_bonuses)) or 0)
        except Exception:
            return 0

    def get_agility(self, include_bonuses: bool = True) -> int:
        try:
            from core.m01_platform import cj

            return int(cj.GetHeroAgi(self.game_ref, bool(include_bonuses)) or 0)
        except Exception:
            return 0

    def get_intelligence(self, include_bonuses: bool = True) -> int:
        try:
            from core.m01_platform import cj

            return int(cj.GetHeroInt(self.game_ref, bool(include_bonuses)) or 0)
        except Exception:
            return 0
