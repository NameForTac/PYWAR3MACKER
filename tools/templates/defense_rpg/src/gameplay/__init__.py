# -*- coding: utf-8 -*-
"""gameplay — 《暗黑圣域防线》完整玩法层统一导出（M1 + M2 + M3）。"""
from __future__ import annotations

from gameplay.boss_ai import (
    BossController,
    spawn_abyss_lord_boss,
    spawn_boss_by_wave,
    spawn_fallen_titan_boss,
    spawn_flame_lord_boss,
)
from gameplay.heroes import (
    HERO_ORDERED_IDS,
    HERO_REGISTRY,
    HeroController,
    HeroProfile,
    SLOT_MAP,
    spawn_hero_by_id,
)
from gameplay.loot_affix import (
    HeroEquipmentSystem,
    LootTable,
    corrupt_equipment,
    create_resonance_core,
    default_boss_loot_table,
    equip_flower_runtime,
    extract_affix_from_item,
    roll_equipment,
    transfer_affix_to_item,
)
from gameplay.match_session import GameMatchSession
from gameplay.match_stats import MatchStatsTracker, PlayerMatchStats, match_stats_tracker
from gameplay.rooms import RoomArenaManager, room_arena_manager
from gameplay.shop_craft import (
    BASIC_UPGRADE_OFFERS,
    EXCLUSIVE_WEAPONS,
    ShopCraftManager,
    ShopOffer,
    grant_exclusive_weapon,
    shop_craft_manager,
)
from gameplay.talent_draft import (
    HeroTalentState,
    TALENT_POOL,
    TalentCard,
    TalentDraftManager,
    talent_draft_manager,
)
from gameplay.ui import (
    ImGuiHeroSelectView,
    ImGuiMatchInfoHUD,
    ImGuiQuickActionBar,
    ImGuiSettlementView,
    ImGuiShopCraftView,
    ImGuiTalentDraftView,
)
from gameplay.wave_spawner import DEFAULT_15_WAVES, DEFAULT_M1_WAVES, DefenseWaveManager, SanctuaryBase, WaveSpec

__all__ = [
    "BASIC_UPGRADE_OFFERS",
    "BossController",
    "DEFAULT_15_WAVES",
    "DEFAULT_M1_WAVES",
    "DefenseWaveManager",
    "EXCLUSIVE_WEAPONS",
    "GameMatchSession",
    "HERO_ORDERED_IDS",
    "HERO_REGISTRY",
    "HeroController",
    "HeroEquipmentSystem",
    "HeroProfile",
    "HeroTalentState",
    "ImGuiHeroSelectView",
    "ImGuiMatchInfoHUD",
    "ImGuiQuickActionBar",
    "ImGuiSettlementView",
    "ImGuiShopCraftView",
    "ImGuiTalentDraftView",
    "LootTable",
    "MatchStatsTracker",
    "PlayerMatchStats",
    "RoomArenaManager",
    "SLOT_MAP",
    "SanctuaryBase",
    "ShopCraftManager",
    "ShopOffer",
    "TALENT_POOL",
    "TalentCard",
    "TalentDraftManager",
    "WaveSpec",
    "corrupt_equipment",
    "create_resonance_core",
    "default_boss_loot_table",
    "equip_flower_runtime",
    "extract_affix_from_item",
    "grant_exclusive_weapon",
    "match_stats_tracker",
    "roll_equipment",
    "room_arena_manager",
    "shop_craft_manager",
    "spawn_abyss_lord_boss",
    "spawn_boss_by_wave",
    "spawn_fallen_titan_boss",
    "spawn_flame_lord_boss",
    "spawn_hero_by_id",
    "talent_draft_manager",
    "transfer_affix_to_item",
]
