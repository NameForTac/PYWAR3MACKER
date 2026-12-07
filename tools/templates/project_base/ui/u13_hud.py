# -*- coding: utf-8 -*-
"""
u13_hud.py — 向后兼容重导出层（局内游戏 UI 已整体迁入 `src/game_ui/`，与 `src/ui/` 纯框架层解耦）

新代码请直接导入：
    from game_ui import CustomWar3HUD, SkillSlotConfig, ItemSlotConfig, hide_war3_native_ui
"""
from __future__ import annotations

from game_ui.hud_models import ItemSlotConfig, SkillSlotConfig, War3UnitProxy as _War3UnitProxy
from game_ui.war3_assets import (
    BUILTIN_UNIT_VISUALS,
    DEFAULT_BUFF_ICON,
    DEFAULT_EMPTY_SLOT_ICON,
    DEFAULT_HERO_ICON,
    DEFAULT_HERO_MODEL,
    DEFAULT_HERO_PORTRAIT_MODEL,
    DEFAULT_HOTKEYS,
    DEFAULT_UNIT_ICON,
    DEFAULT_UNIT_MODEL,
    WAR3_BLACK_BG,
    WAR3_BOX_BG,
    WAR3_CONSOLE_TILE_01,
    WAR3_CONSOLE_TILE_02,
    WAR3_CONSOLE_TILE_03,
    WAR3_CONSOLE_TILE_04,
    WAR3_FRAME_BG,
    WAR3_GOLD_GLOW_TEX,
    WAR3_GOLD_ICON,
    WAR3_INFOCARD_ARMOR,
    WAR3_INFOCARD_ATK,
    WAR3_INFOCARD_ATTR,
    WAR3_INFOCARD_ATTR_AGI,
    WAR3_INFOCARD_ATTR_INT,
    WAR3_LUMBER_ICON,
    WAR3_MINIMAP_BTNS,
    WAR3_SUPPLY_ICON,
    WAR3_TIME_ARCH,
    WAR3_TOP_BTN_DISABLED_BG,
    WAR3_TOP_BTN_DOWN,
    WAR3_TOP_BTN_HIGHLIGHT,
    WAR3_TOP_BTN_UP,
    WAR3_WHITE_TEX,
    WAR3_XP_BORDER,
    WAR3_XP_FILL,
    to_disabled_icon as _to_disabled_icon,
)
from game_ui.war3_hud import CustomWar3HUD, hide_war3_native_ui
from ui.u01_constants import format_big_number

__all__ = [
    "CustomWar3HUD",
    "SkillSlotConfig",
    "ItemSlotConfig",
    "hide_war3_native_ui",
    "format_big_number",
    "BUILTIN_UNIT_VISUALS",
    "DEFAULT_HOTKEYS",
]
