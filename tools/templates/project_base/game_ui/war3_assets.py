# -*- coding: utf-8 -*-
"""
game_ui/war3_assets.py — 魔兽争霸 III 局内人族控制台内置贴图资源与默认视觉映射
"""
from __future__ import annotations

from typing import Dict

DEFAULT_EMPTY_SLOT_ICON = r"UI\Widgets\Console\Human\human-inventory-slotfiller.blp"
DEFAULT_BUFF_ICON = r"ReplaceableTextures\CommandButtons\BTNDevotion.blp"
DEFAULT_HERO_ICON = r"ReplaceableTextures\CommandButtons\BTNHeroPaladin.blp"
DEFAULT_HERO_MODEL = r"units\human\HeroPaladin\HeroPaladin.mdx"
DEFAULT_HERO_PORTRAIT_MODEL = r"units\human\HeroPaladin\HeroPaladin_Portrait.mdx"
DEFAULT_UNIT_ICON = r"ReplaceableTextures\CommandButtons\BTNFootman.blp"
DEFAULT_UNIT_MODEL = r"units\human\Footman\Footman.mdx"

# 离线单元测试兜底映射（魔兽内优先通过 MHSlk_GetStr 动态读取任意物编单位的真实图标与模型路径）
BUILTIN_UNIT_VISUALS: Dict[str, tuple[str, str]] = {
    "Hpal": (r"ReplaceableTextures\CommandButtons\BTNHeroPaladin.blp", r"units\human\HeroPaladin\HeroPaladin.mdx"),
    "Hamg": (r"ReplaceableTextures\CommandButtons\BTNHeroArchMage.blp", r"units\human\HeroArchMage\HeroArchMage.mdx"),
    "Hmkg": (r"ReplaceableTextures\CommandButtons\BTNHeroMountainKing.blp", r"units\human\HeroMountainKing\HeroMountainKing.mdx"),
    "Hblm": (r"ReplaceableTextures\CommandButtons\BTNHeroBloodElfPrince.blp", r"units\human\HeroBloodElf\HeroBloodElf.mdx"),
    "hfoo": (r"ReplaceableTextures\CommandButtons\BTNFootman.blp", r"units\human\Footman\Footman.mdx"),
    "hkni": (r"ReplaceableTextures\CommandButtons\BTNKnight.blp", r"units\human\Knight\Knight.mdx"),
    "hrif": (r"ReplaceableTextures\CommandButtons\BTNRifleman.blp", r"units\human\Rifleman\Rifleman.mdx"),
    "hpea": (r"ReplaceableTextures\CommandButtons\BTNPeasant.blp", r"units\human\Peasant\Peasant.mdx"),
    "Obla": (r"ReplaceableTextures\CommandButtons\BTNHeroBlademaster.blp", r"units\orc\HeroBladeMaster\HeroBladeMaster.mdx"),
    "Ofar": (r"ReplaceableTextures\CommandButtons\BTNHeroFarseer.blp", r"units\orc\HeroFarSeer\HeroFarSeer.mdx"),
    "Otch": (r"ReplaceableTextures\CommandButtons\BTNHeroTaurenChieftain.blp", r"units\orc\HeroTaurenChieftain\HeroTaurenChieftain.mdx"),
    "Oshd": (r"ReplaceableTextures\CommandButtons\BTNShadowHunter.blp", r"units\orc\HeroShadowHunter\HeroShadowHunter.mdx"),
    "ogru": (r"ReplaceableTextures\CommandButtons\BTNGrunt.blp", r"units\orc\Grunt\Grunt.mdx"),
    "Udea": (r"ReplaceableTextures\CommandButtons\BTNHeroDeathKnight.blp", r"units\undead\HeroDeathKnight\HeroDeathKnight.mdx"),
    "Ulic": (r"ReplaceableTextures\CommandButtons\BTNHeroLich.blp", r"units\undead\HeroLich\HeroLich.mdx"),
    "Udre": (r"ReplaceableTextures\CommandButtons\BTNHeroDreadLord.blp", r"units\undead\HeroDreadLord\HeroDreadLord.mdx"),
    "Ucrl": (r"ReplaceableTextures\CommandButtons\BTNHeroCryptLord.blp", r"units\undead\HeroCryptLord\HeroCryptLord.mdx"),
    "ugho": (r"ReplaceableTextures\CommandButtons\BTNGhoul.blp", r"units\undead\Ghoul\Ghoul.mdx"),
    "Edem": (r"ReplaceableTextures\CommandButtons\BTNHeroDemonHunter.blp", r"units\nightelf\HeroDemonHunter\HeroDemonHunter.mdx"),
    "Ekee": (r"ReplaceableTextures\CommandButtons\BTNKeeperOfTheGrove.blp", r"units\nightelf\HeroKeeperoftheGrove\HeroKeeperoftheGrove.mdx"),
    "Emoo": (r"ReplaceableTextures\CommandButtons\BTNPriestessOfTheMoon.blp", r"units\nightelf\HeroMoonPriestess\HeroMoonPriestess.mdx"),
    "Ewar": (r"ReplaceableTextures\CommandButtons\BTNHeroWarden.blp", r"units\nightelf\HeroWarden\HeroWarden.mdx"),
}

WAR3_BOX_BG = r"UI\Widgets\EscMenu\Human\human-options-menu-background.blp"
WAR3_FRAME_BG = r"UI\Widgets\ToolTips\Human\human-tooltip-background.blp"
WAR3_BLACK_BG = r"Textures\Black32.blp"
WAR3_WHITE_TEX = r"Textures\White.blp"
WAR3_OOM_BLUE_TEX = r"ui\_py_oom_blue.tga"
WAR3_READONLY_GRAY_TEX = r"ui\_py_gray_mask.tga"
WAR3_CURSOR_MODEL = r"UI\Cursor\HumanCursor.mdx"
WAR3_GOLD_GLOW_TEX = r"ReplaceableTextures\TeamColor\TeamColor04.blp"
WAR3_MINIMAP_TERRAIN = "war3mapMap.blp"
WAR3_MINIMAP_HERO_ICON = r"UI\MiniMap\minimap-hero.blp"
WAR3_MINIMAP_PING_RING = r"ReplaceableTextures\Selection\SelectionCircleMed.blp"
WAR3_GOLD_ICON = r"UI\Feedback\Resources\ResourceGold.blp"
WAR3_LUMBER_ICON = r"UI\Feedback\Resources\ResourceLumber.blp"
WAR3_SUPPLY_ICON = r"UI\Feedback\Resources\ResourceSupply.blp"

# 魔兽 1.27a 人族原生控制台贴图素材（全部为游戏内置 MPQ 资源，零外部依赖）
WAR3_CONSOLE_TILE_01 = r"UI\Console\Human\HumanUITile01.blp"
WAR3_CONSOLE_TILE_02 = r"UI\Console\Human\HumanUITile02.blp"
WAR3_CONSOLE_TILE_03 = r"UI\Console\Human\HumanUITile03.blp"
WAR3_CONSOLE_TILE_04 = r"UI\Console\Human\HumanUITile04.blp"
WAR3_INVENTORY_COVER = r"UI\Console\Human\HumanUITile-InventoryCover.blp"
WAR3_TIME_ARCH = r"UI\Console\Human\HumanUITile-TimeIndicatorFrame.blp"
WAR3_TOP_BTN_UP = r"UI\Widgets\Console\Human\human-console-button-up.blp"
WAR3_TOP_BTN_DOWN = r"UI\Widgets\Console\Human\human-console-button-down.blp"
WAR3_TOP_BTN_DISABLED_BG = r"UI\Widgets\EscMenu\Human\human-options-button-background-disabled.blp"
WAR3_TOP_BTN_HIGHLIGHT = r"UI\Widgets\EscMenu\Human\human-options-button-highlight.blp"
WAR3_XP_FILL = r"UI\Feedback\XPBar\human-bigbar-fill.blp"
WAR3_XP_BORDER = r"UI\Feedback\XPBar\human-xpbar-border.blp"
WAR3_INFOCARD_ATK = r"UI\Widgets\Console\Human\infocard-attack-melee.blp"
WAR3_INFOCARD_ARMOR = r"UI\Widgets\Console\Human\infocard-armor-hero.blp"
WAR3_INFOCARD_ATTR = r"UI\Widgets\Console\Human\infocard-heroattributes-str.blp"
WAR3_INFOCARD_ATTR_AGI = r"UI\Widgets\Console\Human\infocard-heroattributes-agi.blp"
WAR3_INFOCARD_ATTR_INT = r"UI\Widgets\Console\Human\infocard-heroattributes-int.blp"
WAR3_FORMATION_ON = r"UI\Widgets\Console\Human\human-formation-on.blp"
WAR3_FORMATION_OFF = r"UI\Widgets\Console\Human\human-formation-off.blp"
WAR3_MM_ALLY_OFF = r"UI\Widgets\Console\Human\human-minimap-ally-inactive.blp"
WAR3_MM_ALLY_ACTIVE = r"UI\Widgets\Console\Human\human-minimap-ally-active.blp"
WAR3_MM_ALLY_ON = r"UI\Widgets\Console\Human\human-minimap-ally-active.blp"
WAR3_MM_TERRAIN_ON = r"UI\Widgets\Console\Human\human-minimap-terrain-active.blp"
WAR3_MM_TERRAIN_OFF = r"UI\Widgets\Console\Human\human-minimap-terrain-inactive.blp"
WAR3_MM_CREEP_ON = r"UI\Widgets\Console\Human\human-minimap-creep-active.blp"
WAR3_MM_CREEP_OFF = r"UI\Widgets\Console\Human\human-minimap-creep-inactive.blp"
WAR3_MINIMAP_BTNS = (
    (r"UI\Widgets\Console\Human\human-minimap-ping-active.blp", "信号标记 (点击后再左键点小地图)"),
    (WAR3_MM_ALLY_OFF, "切换友军颜色模式 (Alt+A)"),
    (WAR3_MM_TERRAIN_ON, "切换小地图地形 (Alt+T)"),
    (WAR3_MM_CREEP_ON, "切换野怪营地图标 (Alt+C)"),
    (WAR3_FORMATION_ON, "阵型移动开关 (Alt+F)"),
)

DEFAULT_HOTKEYS = ("Q", "W", "E", "R", "A", "S", "D", "F", "Z", "X", "C", "V")


def to_disabled_icon(icon_path: str) -> str:
    """将魔兽 BTN*.blp 图标路径自动转为内置置灰版 CommandButtonsDisabled\\DISBTN*.blp"""
    p = str(icon_path or "")
    if not p:
        return p
    norm = p.replace("/", "\\")
    low = norm.lower()
    if "commandbuttonsdisabled\\disbtn" in low:
        return norm
    marker = "commandbuttons\\btn"
    idx = low.find(marker)
    if idx >= 0:
        return norm[:idx] + "CommandButtonsDisabled\\DISBTN" + norm[idx + len(marker):]
    return norm
