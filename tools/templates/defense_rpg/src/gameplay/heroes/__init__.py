# -*- coding: utf-8 -*-
"""
gameplay/heroes/__init__.py — 15 位原创独立机制英雄（全员 6 技能 = 90 技能）统一注册表与工厂
"""
from __future__ import annotations

from typing import Dict, List, Type

from core.m13_hero import Hero
from gameplay.heroes.base import SLOT_MAP, HeroController, HeroProfile
from gameplay.heroes.h01_paladin import DawnPaladinController
from gameplay.heroes.h02_archmage import StarArchmageController
from gameplay.heroes.h03_blademaster import CrimsonBlademasterController
from gameplay.heroes.h04_frostlord import FrostLordController
from gameplay.heroes.h05_alchemist import AbyssAlchemistController
from gameplay.heroes.h06_forgemaster import ThunderForgemasterController
from gameplay.heroes.h07_demonhunter import DemonHunterController
from gameplay.heroes.h08_necromancer import NecromancerController
from gameplay.heroes.h09_windranger import WindRangerController
from gameplay.heroes.h10_earthshaker import EarthShakerController
from gameplay.heroes.h11_shadowassassin import ShadowAssassinController
from gameplay.heroes.h12_pyromancer import PyromancerController
from gameplay.heroes.h13_starwarden import StarWardenController
from gameplay.heroes.h14_tinker import MechLordController
from gameplay.heroes.h15_pitlord import PitLordController

HERO_REGISTRY: Dict[str, Type[HeroController]] = {
    "h01_paladin": DawnPaladinController,
    "h02_archmage": StarArchmageController,
    "h03_blademaster": CrimsonBlademasterController,
    "h04_frostlord": FrostLordController,
    "h05_alchemist": AbyssAlchemistController,
    "h06_forgemaster": ThunderForgemasterController,
    "h07_demonhunter": DemonHunterController,
    "h08_necromancer": NecromancerController,
    "h09_windranger": WindRangerController,
    "h10_earthshaker": EarthShakerController,
    "h11_shadowassassin": ShadowAssassinController,
    "h12_pyromancer": PyromancerController,
    "h13_starwarden": StarWardenController,
    "h14_tinker": MechLordController,
    "h15_pitlord": PitLordController,
}

HERO_ORDERED_IDS: List[str] = list(HERO_REGISTRY.keys())


def spawn_hero_by_id(hero_id: str, player_id: int, x: float, y: float, facing: float = 270.0) -> HeroController:
    """根据英雄 ID 创建魔兽英雄单位并装配完整 6 技能控制器（已由 Unit.__init__ 自动绑定共享 hybrid 状态机）。"""
    cls = HERO_REGISTRY.get(hero_id)
    if cls is None:
        raise KeyError(f"未知英雄 ID: {hero_id}，可选: {HERO_ORDERED_IDS}")
    unit = Hero.create(player_id, cls.PROFILE.unit_type, x, y, facing)
    return cls(unit)


__all__ = [
    "AbyssAlchemistController",
    "CrimsonBlademasterController",
    "DawnPaladinController",
    "DemonHunterController",
    "EarthShakerController",
    "FrostLordController",
    "HERO_ORDERED_IDS",
    "HERO_REGISTRY",
    "HeroController",
    "HeroProfile",
    "MechLordController",
    "NecromancerController",
    "PitLordController",
    "PyromancerController",
    "SLOT_MAP",
    "ShadowAssassinController",
    "StarArchmageController",
    "StarWardenController",
    "ThunderForgemasterController",
    "WindRangerController",
    "spawn_hero_by_id",
]
