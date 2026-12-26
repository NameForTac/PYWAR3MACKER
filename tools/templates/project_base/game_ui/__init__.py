# -*- coding: utf-8 -*-
"""
src/game_ui — 魔兽争霸 III 局内业务 UI 层（基于 src/tools 与 src/ui 构建，与底层框架严格单向解耦）

模块划分：
- war3_assets.py       : 魔兽人族控制台内置贴图资源常量与图标工具
- hud_models.py        : 技能槽/物品槽配置数据类与地图原生单位只读代理
- cast_controller.py   : 纯本地异步瞄准控制器与魔兽原生技能指示器桥接
- hud_portrait_info.py : 3D 头像/拱门遮罩、中央信息卡动态提示与左上角英雄栏交互
- hud_minimap.py       : 自研雷达小地图、信号波纹、右侧 5 按钮与实时视口框
- hud_action_bar.py    : 顶部菜单栏、12 格技能栏（SkillBook 联动）与 6 格物品栏
- war3_hud.py          : CustomWar3HUD 主局内控制台装配、选区轮询与主刷新循环
"""
from __future__ import annotations

from game_ui.build_controller import (
    BUILD_CANCEL_SYNC_KEY,
    BUILD_SYNC_KEY,
    BuildController,
    BuildingOption,
    ConstructionSite,
    PendingBuildOrder,
    build_grid_cell_centers,
    snap_to_build_grid,
)
from game_ui.cast_controller import CastController
from game_ui.hud_action_bar import HUDActionBarMixin
from game_ui.hud_minimap import HUDMinimapMixin
from game_ui.hud_models import ItemSlotConfig, SkillSlotConfig, War3UnitProxy
from game_ui.hud_overhead_bars import UnitOverheadBarManager
from game_ui.hud_portrait_info import HUDPortraitInfoMixin
from game_ui.imgui_system_menus import (
    ImGuiSystemMenusMixin,
    register_graphics_applier,
    register_help_rows,
    register_quest_guide,
)
from game_ui.target_indicator import TargetIndicator
from game_ui.war3_assets import BUILTIN_UNIT_VISUALS, DEFAULT_HOTKEYS, to_disabled_icon
from game_ui.war3_hud import CustomWar3HUD, hide_war3_native_ui
from ui.u01_constants import format_big_number

__all__ = [
    "BUILD_CANCEL_SYNC_KEY",
    "BUILD_SYNC_KEY",
    "BuildController",
    "BuildingOption",
    "ConstructionSite",
    "PendingBuildOrder",
    "build_grid_cell_centers",
    "snap_to_build_grid",
    "CastController",
    "TargetIndicator",
    "CustomWar3HUD",
    "UnitOverheadBarManager",
    "HUDPortraitInfoMixin",
    "HUDMinimapMixin",
    "HUDActionBarMixin",
    "ImGuiSystemMenusMixin",
    "register_graphics_applier",
    "register_help_rows",
    "register_quest_guide",
    "SkillSlotConfig",
    "ItemSlotConfig",
    "War3UnitProxy",
    "hide_war3_native_ui",
    "format_big_number",
    "BUILTIN_UNIT_VISUALS",
    "DEFAULT_HOTKEYS",
    "to_disabled_icon",
]
