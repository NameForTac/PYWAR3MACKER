# -*- coding: utf-8 -*-
"""
war3py_studio/ai_terrain/schema.py — 面向 AI 协作的声明式魔兽3地形设计协议 (*.terrain.json)

核心设计理念：
1. 归一化语义坐标 (0.0 ~ 1.0)：AI 只需声明「中央高台基地 (0.5, 0.5)」「四角刷怪口」「连接基地与祭坛的主干道」，
   无需手算魔兽世界坐标或 128 单位网格偏移，同一套设计稿无缝适配 64×64 ~ 256×256 任意地图尺寸。
2. 6 大精选魔兽生态主题 (Biome Themes)：自动把语义地貌角色 (base/accent/road/plaza/water/forest/rock)
   智能映射到当前地图真实的 war3map.w3e 纹理槽与原版 1.27a 装饰物四字码。
3. 5 种一键对称规则 (none / mirror_x / mirror_y / diagonal / quad)：MOBA / 防守 / 混战图只需定义单侧语义区。
4. 6 套多类型专业起点模板：防守生存、MOBA 三路对称、RPG 开放大陆、四象限竞技场、S 型塔防走廊、空白画布。
"""
from __future__ import annotations

import copy
import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

TERRAIN_DESIGN_SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# 6 大魔兽生态主题（语义地表角色 + 原版 1.27a 安全装饰物组合）
# ---------------------------------------------------------------------------

BIOME_THEMES: Dict[str, Dict[str, Any]] = {
    "lordaeron_meadow": {
        "name": "洛丹伦翠谷 (Lordaeron)",
        "desc": "经典青草牧野、暖色泥土/石子路、橡树林与古老石柱，适合防守/RPG/常规对抗。",
        "color": "#4ADE80",
        "tileset_char": "L",
        "default_weather": "",
        "preferred_tiles": {
            "base": ("Lgrs", "Lgrd", "Agrs", "Fgrs", "Wgrs"),
            "accent": ("Lgrd", "Ldrg", "Lgrs", "Fgrs"),
            "road": ("Ldrt", "Ldro", "Ybtl", "Lrok", "Fdrt", "Adrt"),
            "plaza": ("Ysqd", "Ybtl", "Lrok", "Ldrt"),
            "cliff_floor": ("Lrok", "Ldro", "Ldrt"),
            "water_bed": ("Ldro", "Ldrt", "Ldrg"),
        },
        "doodads": {
            "tree": ("LTlt", "ATtr", "FTtw"),
            "rock": ("LRrk", "LOcr", "LTrc"),
            "bush": ("LOsh", "AOhs", "LTbr"),
            "torch": ("AObr", "LObr"),
            "pillar": ("LOob", "AOks", "AOgs"),
        },
    },
    "ashenvale_mystic": {
        "name": "灰谷幽林 (Ashenvale)",
        "desc": "深翠密林、林荫石道、林间溪流与暗夜精灵遗迹，适合 RPG 森林与秘境探索。",
        "color": "#10B981",
        "tileset_char": "A",
        "default_weather": "LRaa",
        "preferred_tiles": {
            "base": ("Agrs", "Lgrd", "Lgrs"),
            "accent": ("Lgrd", "Ldrg", "Agrs"),
            "road": ("Adrt", "Ldro", "Ldrt", "Lrok"),
            "plaza": ("Ybtl", "Lrok", "Ysqd"),
            "cliff_floor": ("Lrok", "Adrt", "Ldro"),
            "water_bed": ("Adrt", "Ldro", "Ldrt"),
        },
        "doodads": {
            "tree": ("ATtr", "LTlt"),
            "rock": ("LRrk", "ARrk"),
            "bush": ("AOhs", "AOla", "LOsh"),
            "torch": ("AObr", "LObr"),
            "pillar": ("AOks", "AOgs", "AObo"),
        },
    },
    "northrend_glacier": {
        "name": "诺森德冰原 (Northrend)",
        "desc": "皑皑白雪、冰岩峭壁、寒风松林与冰封神坛，适合高难度生存/冰霜副本。",
        "color": "#38BDF8",
        "tileset_char": "N",
        "default_weather": "SNhs",
        "preferred_tiles": {
            "base": ("Wsnw", "Wgrs", "Lgrs"),
            "accent": ("Wgrs", "Lrok", "Lgrd"),
            "road": ("Lrok", "Ldro", "Ybtl", "Ldrt"),
            "plaza": ("Ybtl", "Ysqd", "Lrok"),
            "cliff_floor": ("Lrok", "Wsnw", "Ldro"),
            "water_bed": ("Lrok", "Ldro", "Ddrt"),
        },
        "doodads": {
            "tree": ("NTtw", "WTst", "LTlt"),
            "rock": ("LRrk", "LTrc"),
            "bush": ("LOsh", "LTbr"),
            "torch": ("AObr", "LObr"),
            "pillar": ("LOob", "AOgs"),
        },
    },
    "barrens_canyon": {
        "name": "贫瘠荒漠峡谷 (Barrens)",
        "desc": "炽热黄沙、风化红土高台与古战场营地，适合竞技场/攻防峡谷图。",
        "color": "#F59E0B",
        "tileset_char": "B",
        "default_weather": "MEds",
        "preferred_tiles": {
            "base": ("Bdsd", "Bdrt", "Fdrt", "Ldrt"),
            "accent": ("Bdrt", "Ldro", "Fdrt"),
            "road": ("Lrok", "Bdrt", "Ldro", "Ldrt"),
            "plaza": ("Ysqd", "Lrok", "Bdsd"),
            "cliff_floor": ("Lrok", "Bdrt", "Ldro"),
            "water_bed": ("Bdrt", "Ldro", "Ldrt"),
        },
        "doodads": {
            "tree": ("BTtw", "LTlt"),
            "rock": ("LRrk", "LOcr"),
            "bush": ("LTbr", "LOlg"),
            "torch": ("LObr", "AObr"),
            "pillar": ("LOob", "AObo"),
        },
    },
    "dungeon_volcano": {
        "name": "熔岩深渊地牢 (Dungeon)",
        "desc": "黑曜石地砖、炽热熔岩裂隙与暗黑献祭高台，适合 Boss 战与暗黑地牢。",
        "color": "#EF4444",
        "tileset_char": "D",
        "default_weather": "FDgh",
        "preferred_tiles": {
            "base": ("Ddrt", "Lrok", "Ldro"),
            "accent": ("Dlav", "Lrok", "Ldro"),
            "road": ("Ybtl", "Lrok", "Ddrt", "Ldrt"),
            "plaza": ("Ybtl", "Ysqd", "Lrok"),
            "cliff_floor": ("Dlav", "Lrok", "Ddrt"),
            "water_bed": ("Dlav", "Ddrt", "Ldro"),
        },
        "doodads": {
            "tree": ("DTsh", "LTlt"),
            "rock": ("LRrk", "LOcr"),
            "bush": ("LOla", "LTbr"),
            "torch": ("AObr", "LObr"),
            "pillar": ("AObo", "LOob", "AOks"),
        },
    },
    "dalaran_citadel": {
        "name": "达拉然城邦要塞 (Dalaran)",
        "desc": "规整方砖广场、大道火炬、城门与花园草坪，适合城战/防守主城/MOBA 基地。",
        "color": "#A78BFA",
        "tileset_char": "Y",
        "default_weather": "",
        "preferred_tiles": {
            "base": ("Lgrs", "Ybtl", "Agrs"),
            "accent": ("Ybtl", "Lgrd", "Ldrg"),
            "road": ("Ysqd", "Ybtl", "Lrok", "Ldrt"),
            "plaza": ("Ysqd", "Ybtl", "Lrok"),
            "cliff_floor": ("Ybtl", "Lrok", "Ldro"),
            "water_bed": ("Ldro", "Ldrt", "Ybtl"),
        },
        "doodads": {
            "tree": ("LTlt", "ATtr"),
            "rock": ("LRrk", "LOcr"),
            "bush": ("LOsh", "AOhs"),
            "torch": ("AObr", "LObr"),
            "pillar": ("LOob", "AOgs", "AOks"),
        },
    },
    "felwood_corruption": {
        "name": "费伍德腐化森林 (Felwood)",
        "desc": "暗绿毒雾丛林、腐化枯木与瘟疫泥沼，适合亡灵战役、暗黑生存与腐化秘境。",
        "color": "#84CC16",
        "tileset_char": "C",
        "default_weather": "FDgh",
        "preferred_tiles": {
            "base": ("Cgrs", "Lgrd", "Agrs", "Lgrs"),
            "accent": ("Clvg", "Cdrt", "Ldrg", "Ldro"),
            "road": ("Cdrt", "Ldro", "Lrok", "Ldrt"),
            "plaza": ("Lrok", "Ybtl", "Cdrt"),
            "cliff_floor": ("Lrok", "Cdrt", "Ddrt"),
            "water_bed": ("Cdrt", "Ldro", "Ldrg"),
        },
        "doodads": {
            "tree": ("CTtr", "DTsh", "FTtw"),
            "rock": ("LRrk", "LOcr"),
            "bush": ("LOla", "LTbr", "AOhs"),
            "torch": ("AObr", "LObr"),
            "pillar": ("AObo", "LOob", "AOks"),
        },
    },
    "sunken_ruins": {
        "name": "沉没遗迹海岛 (Sunken Ruins)",
        "desc": "热带碧海金沙、珊瑚石砖与古娜迦神庙废墟，适合群岛海战、抢滩与海岛 RPG。",
        "color": "#2DD4BF",
        "tileset_char": "Z",
        "default_weather": "RLlr",
        "preferred_tiles": {
            "base": ("Zgrs", "Zsan", "Lgrs", "Bdsd"),
            "accent": ("Zsan", "Zsdr", "Bdsd", "Lgrd"),
            "road": ("Zsdr", "Zsan", "Ysqd", "Ldrt"),
            "plaza": ("Ysqd", "Ybtl", "Lrok", "Zsan"),
            "cliff_floor": ("Lrok", "Zsdr", "Ldro"),
            "water_bed": ("Zsan", "Zsdr", "Ldro"),
        },
        "doodads": {
            "tree": ("ZTtw", "ATtr", "LTlt"),
            "rock": ("LRrk", "LOcr"),
            "bush": ("AOhs", "LOsh"),
            "torch": ("AObr", "LObr"),
            "pillar": ("AOks", "AOgs", "LOob"),
        },
    },
}

SYMMETRY_MODES: Dict[str, str] = {
    "none": "无对称（自由手绘/RPG大地图）",
    "mirror_x": "左右镜像对称 (X 轴镜像)",
    "mirror_y": "上下镜像对称 (Y 轴镜像)",
    "diagonal": "对角中心对称 (MOBA 经典)",
    "quad": "四象限对称 (4 人混战/四路防守)",
}

TERRAIN_STYLES: Dict[str, str] = {
    "classic": "经典魔兽丘陵 (Domain-Warped FBM)",
    "ridged": "险峻脊线山脉 (Ridged Multifractal)",
    "terraced": "阶梯台地风貌 (Terraced Plateau)",
    "archipelago": "群岛水域风貌 (Archipelago Basin)",
}

WAR3_WEATHER_PRESETS: Dict[str, str] = {
    "": "跟随生态主题默认天气",
    "none": "晴朗无天气特效",
    "LRaa": "灰谷圣光微尘 (LRaa)",
    "RLlr": "细雨绵绵 (RLlr)",
    "RLhr": "倾盆大雨 (RLhr)",
    "SNls": "诺森德飘雪 (SNls)",
    "SNhs": "诺森德暴雪 (SNhs)",
    "WOcw": "凛冽寒风 (WOcw)",
    "FDgh": "腐化/深渊重雾 (FDgh)",
    "MEds": "荒漠沙尘微粒 (MEds)",
}

ZONE_ROLE_META: Dict[str, Dict[str, Any]] = {
    "base": {"label": "主城 / 基地", "color": "#3B82F6", "default_terrain": "plaza", "default_density": 0.08},
    "arena": {"label": "战斗广场", "color": "#F59E0B", "default_terrain": "plaza", "default_density": 0.05},
    "highland": {"label": "高地要塞", "color": "#8B5CF6", "default_terrain": "cliff_floor", "default_density": 0.12},
    "forest": {"label": "森林野区", "color": "#10B981", "default_terrain": "accent", "default_density": 0.55},
    "lake": {"label": "湖泊水域", "color": "#06B6D4", "default_terrain": "water", "default_density": 0.08},
    "boss_lair": {"label": "Boss 巢穴", "color": "#EF4444", "default_terrain": "blight", "default_density": 0.15},
    "spawn": {"label": "刷怪入口", "color": "#F97316", "default_terrain": "road", "default_density": 0.05},
    "shrine": {"label": "神坛 / 补给点", "color": "#EC4899", "default_terrain": "plaza", "default_density": 0.10},
    "village": {"label": "营地 / 村落", "color": "#84CC16", "default_terrain": "road", "default_density": 0.18},
    "ruins": {"label": "古老遗迹", "color": "#A855F7", "default_terrain": "cliff_floor", "default_density": 0.22},
    "cliff_wall": {"label": "山体阻隔", "color": "#64748B", "default_terrain": "cliff_floor", "default_density": 0.35},
}

CORRIDOR_KIND_META: Dict[str, Dict[str, Any]] = {
    "road": {"label": "主干道路 (自动铺坡+清障)", "color": "#FBBF24", "default_width": 4.2},
    "river": {"label": "蜿蜒河道 (水面+岸石)", "color": "#0EA5E9", "default_width": 3.8},
    "canyon": {"label": "峡谷通道 (两侧山崖)", "color": "#A855F7", "default_width": 4.5},
    "bridge": {"label": "浅滩 / 过河通道", "color": "#34D399", "default_width": 3.6},
}

PRESET_LABELS: Dict[str, str] = {
    "none": "无预设群落",
    "camp_campfire": "篝火营地 (camp_campfire)",
    "gate_fortress": "要塞城门 (gate_fortress)",
    "ruins_altar": "遗迹祭坛 (ruins_altar)",
    "forest_grove": "林间树丛 (forest_grove)",
    "town_square": "主城广场 (town_square)",
    "boss_throne": "Boss 王座祭坛 (boss_throne)",
    "watchtower_outpost": "前哨营垒 (watchtower_outpost)",
    "crystal_shrine": "灵能神坛 (crystal_shrine)",
    "mine_camp": "矿脉营地 (mine_camp)",
    "graveyard_crypt": "古老墓园 (graveyard_crypt)",
    "ancient_stonehenge": "远古巨石阵 (ancient_stonehenge)",
    "bridge_tollgate": "隘口哨卡 (bridge_tollgate)",
}

LINING_OPTIONS: Dict[str, str] = {
    "none": "无沿途布景",
    "trees": "两侧行道树",
    "torches": "两侧火盆/路灯",
    "pillars": "两侧石柱方尖碑",
    "rocks": "两侧巨石礁岩",
}


def new_design_uid(prefix: str = "z") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:6]}"


def make_zone(
    *,
    zone_id: Optional[str] = None,
    name: str = "新语义分区",
    role: str = "arena",
    shape: str = "circle",
    x: float = 0.5,
    y: float = 0.5,
    radius: float = 0.13,
    w: float = 0.22,
    h: float = 0.22,
    points: Optional[List[List[float]]] = None,
    elevation: int = 0,
    height_offset: float = 0.0,
    terrain_role: str = "",
    cliff_tex: int = 0,
    biome_override: str = "",
    preset: str = "none",
    preset_angle_deg: Optional[float] = None,
    doodad_density: Optional[float] = None,
    create_region: bool = True,
    units: Optional[List[Dict[str, Any]]] = None,
    color: str = "",
    symmetric: bool = True,
    locked: bool = False,
) -> Dict[str, Any]:
    rm = ZONE_ROLE_META.get(role, ZONE_ROLE_META["arena"])
    norm_pts: List[List[float]] = []
    if isinstance(points, list):
        for pt in points:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                norm_pts.append([
                    round(max(0.02, min(0.98, float(pt[0]))), 4),
                    round(max(0.02, min(0.98, float(pt[1]))), 4),
                ])
    norm_units: List[Dict[str, Any]] = []
    if isinstance(units, list):
        for u in units:
            if not isinstance(u, dict):
                continue
            tid = str(u.get("type_id") or "").strip()[:4]
            if not tid:
                continue
            fmt = str(u.get("formation") or "ring")
            if fmt not in ("ring", "grid", "line", "cluster"):
                fmt = "ring"
            norm_units.append({
                "type_id": tid,
                "owner": max(0, min(15, int(u.get("owner", 12)))),
                "count": max(1, min(36, int(u.get("count", 1)))),
                "formation": fmt,
                "radius": round(max(60.0, min(900.0, float(u.get("radius", 180.0)))), 1),
                "angle_deg": round(float(u.get("angle_deg", 270.0)) % 360.0, 1),
                "name": str(u.get("name") or ""),
            })
    b_ovr = str(biome_override or "").strip()
    if b_ovr not in BIOME_THEMES:
        b_ovr = ""
    sh = shape if shape in ("circle", "rect", "polygon") else "circle"
    if sh == "polygon" and len(norm_pts) >= 3:
        cx_p = sum(p[0] for p in norm_pts) / len(norm_pts)
        cy_p = sum(p[1] for p in norm_pts) / len(norm_pts)
    else:
        cx_p, cy_p = float(x), float(y)
    return {
        "id": str(zone_id or new_design_uid("z")),
        "name": str(name or "语义分区"),
        "role": role if role in ZONE_ROLE_META else "arena",
        "shape": sh,
        "x": round(max(0.03, min(0.97, cx_p)), 4),
        "y": round(max(0.03, min(0.97, cy_p)), 4),
        "radius": round(max(0.03, min(0.45, float(radius))), 4),
        "w": round(max(0.05, min(0.9, float(w))), 4),
        "h": round(max(0.05, min(0.9, float(h))), 4),
        "points": norm_pts,
        "elevation": max(-1, min(3, int(elevation))),
        "height_offset": round(max(-180.0, min(280.0, float(height_offset))), 1),
        "terrain_role": str(terrain_role or ""),
        "cliff_tex": max(0, min(1, int(cliff_tex))),
        "biome_override": b_ovr,
        "preset": preset if preset in PRESET_LABELS else "none",
        "preset_angle_deg": (None if preset_angle_deg is None else round(float(preset_angle_deg) % 360.0, 1)),
        "doodad_density": round(
            max(0.0, min(1.0, float(rm["default_density"] if doodad_density is None else doodad_density))), 3
        ),
        "create_region": bool(create_region),
        "units": norm_units,
        "color": str(color or rm["color"]),
        "symmetric": bool(symmetric),
        "locked": bool(locked),
    }


def make_corridor(
    *,
    corridor_id: Optional[str] = None,
    name: str = "主干道路",
    kind: str = "road",
    from_zone: str = "",
    to_zone: str = "",
    waypoints: Optional[List[List[float]]] = None,
    width_tiles: Optional[float] = None,
    meander: float = 0.04,
    lining: str = "none",
    symmetric: bool = True,
    locked: bool = False,
) -> Dict[str, Any]:
    km = CORRIDOR_KIND_META.get(kind, CORRIDOR_KIND_META["road"])
    pts: List[List[float]] = []
    if isinstance(waypoints, list):
        for pt in waypoints:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                pts.append([
                    round(max(0.02, min(0.98, float(pt[0]))), 4),
                    round(max(0.02, min(0.98, float(pt[1]))), 4),
                ])
    return {
        "id": str(corridor_id or new_design_uid("c")),
        "name": str(name or km["label"]),
        "kind": kind if kind in CORRIDOR_KIND_META else "road",
        "from_zone": str(from_zone or "").strip(),
        "to_zone": str(to_zone or "").strip(),
        "waypoints": pts,
        "width_tiles": round(max(1.5, min(14.0, float(km["default_width"] if width_tiles is None else width_tiles))), 2),
        "meander": round(max(0.0, min(0.18, float(meander))), 3),
        "lining": lining if lining in LINING_OPTIONS else "none",
        "symmetric": bool(symmetric),
        "locked": bool(locked),
    }


def make_landmark(
    *,
    landmark_id: Optional[str] = None,
    name: str = "地标点",
    kind: str = "preset",
    x: float = 0.5,
    y: float = 0.5,
    preset: str = "ruins_altar",
    type_id: str = "Hpal",
    owner: int = 0,
    count: int = 1,
    angle_deg: float = 270.0,
    symmetric: bool = True,
    locked: bool = False,
) -> Dict[str, Any]:
    return {
        "id": str(landmark_id or new_design_uid("lm")),
        "name": str(name or "地标"),
        "kind": kind if kind in ("preset", "unit_group", "spawn_point") else "preset",
        "x": round(max(0.03, min(0.97, float(x))), 4),
        "y": round(max(0.03, min(0.97, float(y))), 4),
        "preset": preset if preset in PRESET_LABELS else "camp_campfire",
        "type_id": str(type_id or "Hpal")[:4],
        "owner": max(0, min(15, int(owner))),
        "count": max(1, min(30, int(count))),
        "angle_deg": round(float(angle_deg) % 360.0, 1),
        "symmetric": bool(symmetric),
        "locked": bool(locked),
    }


def sanitize_design_id(raw: str, fallback: str = "ai_terrain_plan") -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in (raw or "").strip())
    cleaned = cleaned.strip("_-")
    return cleaned or fallback


def normalize_terrain_design(doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    raw = copy.deepcopy(doc) if isinstance(doc, dict) else {}
    did = sanitize_design_id(str(raw.get("id") or "ai_terrain_plan"))
    theme = str(raw.get("theme") or "lordaeron_meadow")
    if theme not in BIOME_THEMES:
        theme = "lordaeron_meadow"
    sym = str(raw.get("symmetry") or "none")
    if sym not in SYMMETRY_MODES:
        sym = "none"

    raw_macro = raw.get("macro") if isinstance(raw.get("macro"), dict) else {}
    t_style = str(raw_macro.get("terrain_style") or "classic")
    if t_style not in TERRAIN_STYLES:
        t_style = "classic"
    macro = {
        "seed": int(raw_macro.get("seed", 2026)),
        "base_layer": max(1, min(4, int(raw_macro.get("base_layer", 2)))),
        "relief_amplitude": round(max(0.0, min(280.0, float(raw_macro.get("relief_amplitude", 65.0)))), 1),
        "terrain_style": t_style,
        "edge_mountain_border": bool(raw_macro.get("edge_mountain_border", True)),
        "edge_border_tiles": max(0, min(10, int(raw_macro.get("edge_border_tiles", 3)))),
        "ambient_forest_density": round(max(0.0, min(0.85, float(raw_macro.get("ambient_forest_density", 0.16)))), 3),
    }

    raw_rules = raw.get("rules") if isinstance(raw.get("rules"), dict) else {}
    raw_conns = raw_rules.get("connect_zones")
    norm_conns: List[List[str]] = []
    if isinstance(raw_conns, list):
        for pair in raw_conns:
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                a, b = str(pair[0]).strip(), str(pair[1]).strip()
                if a and b and a != b:
                    norm_conns.append([a, b])
    rules = {
        "auto_ramps": bool(raw_rules.get("auto_ramps", True)),
        "keep_roads_clear": bool(raw_rules.get("keep_roads_clear", True)),
        "auto_fix_pathing": bool(raw_rules.get("auto_fix_pathing", True)),
        "block_build_on_roads": bool(raw_rules.get("block_build_on_roads", False)),
        "min_doodad_spacing": round(max(48.0, min(384.0, float(raw_rules.get("min_doodad_spacing", 112.0)))), 1),
        "clear_existing_doodads": bool(raw_rules.get("clear_existing_doodads", True)),
        "clear_existing_units": bool(raw_rules.get("clear_existing_units", False)),
        "sync_theme_tileset": bool(raw_rules.get("sync_theme_tileset", False)),
        "connect_zones": norm_conns,
    }

    raw_atmo = raw.get("atmosphere") if isinstance(raw.get("atmosphere"), dict) else {}
    w_id = str(raw_atmo.get("weather_id") or "").strip()
    if w_id not in WAR3_WEATHER_PRESETS:
        w_id = ""
    atmosphere = {
        "weather_id": w_id,
        "auto_region_weather": bool(raw_atmo.get("auto_region_weather", True)),
        "ambient_sound": str(raw_atmo.get("ambient_sound") or "").strip(),
    }

    zones: List[Dict[str, Any]] = []
    seen_z: set[str] = set()
    for z in raw.get("zones") or []:
        if not isinstance(z, dict):
            continue
        zid = str(z.get("id") or "").strip() or new_design_uid("z")
        if zid in seen_z:
            zid = new_design_uid("z")
        seen_z.add(zid)
        zones.append(
            make_zone(
                zone_id=zid,
                name=str(z.get("name") or zid),
                role=str(z.get("role") or "arena"),
                shape=str(z.get("shape") or "circle"),
                x=float(z.get("x", 0.5)),
                y=float(z.get("y", 0.5)),
                radius=float(z.get("radius", 0.13)),
                w=float(z.get("w", 0.22)),
                h=float(z.get("h", 0.22)),
                points=z.get("points") if isinstance(z.get("points"), list) else [],
                elevation=int(z.get("elevation", 0)),
                height_offset=float(z.get("height_offset", 0.0)),
                terrain_role=str(z.get("terrain_role") or ""),
                cliff_tex=int(z.get("cliff_tex", 0)),
                biome_override=str(z.get("biome_override") or ""),
                preset=str(z.get("preset") or "none"),
                preset_angle_deg=z.get("preset_angle_deg"),
                doodad_density=z.get("doodad_density"),
                create_region=bool(z.get("create_region", True)),
                units=z.get("units") if isinstance(z.get("units"), list) else [],
                color=str(z.get("color") or ""),
                symmetric=bool(z.get("symmetric", True)),
                locked=bool(z.get("locked", False)),
            )
        )

    corridors: List[Dict[str, Any]] = []
    seen_c: set[str] = set()
    for c in raw.get("corridors") or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or "").strip() or new_design_uid("c")
        if cid in seen_c:
            cid = new_design_uid("c")
        seen_c.add(cid)
        corridors.append(
            make_corridor(
                corridor_id=cid,
                name=str(c.get("name") or cid),
                kind=str(c.get("kind") or "road"),
                from_zone=str(c.get("from_zone") or ""),
                to_zone=str(c.get("to_zone") or ""),
                waypoints=c.get("waypoints") if isinstance(c.get("waypoints"), list) else [],
                width_tiles=c.get("width_tiles"),
                meander=float(c.get("meander", 0.04)),
                lining=str(c.get("lining") or "none"),
                symmetric=bool(c.get("symmetric", True)),
                locked=bool(c.get("locked", False)),
            )
        )

    landmarks: List[Dict[str, Any]] = []
    seen_l: set[str] = set()
    for lm in raw.get("landmarks") or []:
        if not isinstance(lm, dict):
            continue
        lid = str(lm.get("id") or "").strip() or new_design_uid("lm")
        if lid in seen_l:
            lid = new_design_uid("lm")
        seen_l.add(lid)
        landmarks.append(
            make_landmark(
                landmark_id=lid,
                name=str(lm.get("name") or lid),
                kind=str(lm.get("kind") or "preset"),
                x=float(lm.get("x", 0.5)),
                y=float(lm.get("y", 0.5)),
                preset=str(lm.get("preset") or "camp_campfire"),
                type_id=str(lm.get("type_id") or "Hpal"),
                owner=int(lm.get("owner", 0)),
                count=int(lm.get("count", 1)),
                angle_deg=float(lm.get("angle_deg", 270.0)),
                symmetric=bool(lm.get("symmetric", True)),
                locked=bool(lm.get("locked", False)),
            )
        )

    return {
        "schema_version": TERRAIN_DESIGN_SCHEMA_VERSION,
        "id": did,
        "name": str(raw.get("name") or did).strip() or did,
        "description": str(raw.get("description") or ""),
        "theme": theme,
        "symmetry": sym,
        "macro": macro,
        "atmosphere": atmosphere,
        "zones": zones,
        "corridors": corridors,
        "landmarks": landmarks,
        "rules": rules,
    }


def resolve_terrain_designs_dir(project_root: Path) -> Path:
    src_dir = project_root / "src"
    if src_dir.is_dir():
        return src_dir / "terrain_designs"
    return project_root / "terrain_designs"


def load_terrain_design_file(path: Path) -> Dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return normalize_terrain_design(raw)


def save_terrain_design_file(path: Path, doc: Dict[str, Any]) -> Dict[str, Any]:
    norm = normalize_terrain_design(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(norm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return norm


# ---------------------------------------------------------------------------
# 6 套多类型专业声明式地形模板
# ---------------------------------------------------------------------------

BUILTIN_TERRAIN_TEMPLATES: Dict[str, Dict[str, str]] = {
    "defense_citadel": {
        "name": "防守 / 生存圣殿竞技场",
        "desc": "中央高台圣殿基地 + 四向刷怪口 + 主干道自动铺坡 + 东西神坛 + 外围环山密林。",
    },
    "moba_3lane_sym": {
        "name": "MOBA 三路对称峡谷",
        "desc": "对角中心对称双高地基地 + 上中下三路主干道 + 斜向河道神坛 + 双方野区营地。",
    },
    "rpg_world_adventure": {
        "name": "RPG 开放冒险大陆",
        "desc": "南部主城广场 + 中部翡翠森林村落 + 西北冰封遗迹 + 东北熔岩 Boss 巢穴 + 蜿蜒主道与浅滩。",
    },
    "arena_4p_sym": {
        "name": "四象限对称乱斗竞技场",
        "desc": "启用 quad 四象限对称：四角玩家营地 + 中央决战高台祭坛 + 四向坡道 + 环形水渠。",
    },
    "tower_defense_maze": {
        "name": "S 型蜿蜒塔防走廊",
        "desc": "北侧传送门刷怪 → 曲折峡谷主道 → 南侧守护水晶，两侧开阔可造塔高地平台。",
    },
    "archipelago_islands": {
        "name": "群岛海战与浅滩列岛",
        "desc": "沉没遗迹群岛风貌：中央主岛祭坛 + 四周外岛据点 + 多条宽阔过海浅滩连岛通道。",
    },
    "hero_siege_lanes": {
        "name": "英雄攻城三线推塔",
        "desc": "左右镜像对称：南侧守护王城 + 左中右三路进攻兵线 + 东西侧翼神坛与北侧魔军营寨。",
    },
    "dungeon_raid_boss": {
        "name": "多阶段暗黑副本 Raid",
        "desc": "脊线火山地牢：入口营地 → 亡灵墓园大厅 → 灵能宝库 → 阶梯攀升至终极魔龙王座。",
    },
    "rts_melee_2v2": {
        "name": "经典 2v2 对战矿点图",
        "desc": "对角对称标准对战格局：双方高地主基地 + 天然分矿营地 + 中央高台巨石阵争夺点。",
    },
    "blank_semantic": {
        "name": "空白语义画布",
        "desc": "仅包含中央基准广场，适合从零自由添加分区、道路与生态主题。",
    },
}


def create_terrain_template(
    template_key: str,
    design_id: str = "ai_terrain_plan",
    name: str = "AI 地形方案",
) -> Dict[str, Any]:
    if template_key == "defense_citadel":
        return normalize_terrain_design({
            "id": design_id,
            "name": name or "防守圣殿竞技场",
            "description": "中央高台圣殿基地，四路进攻大道自动铺坡衔接，东西双神坛与外围密林。",
            "theme": "lordaeron_meadow",
            "symmetry": "none",
            "macro": {"seed": 2026, "base_layer": 2, "relief_amplitude": 55.0, "edge_mountain_border": True, "edge_border_tiles": 3, "ambient_forest_density": 0.22},
            "zones": [
                make_zone(zone_id="center_citadel", name="中央圣殿基地", role="base", shape="circle", x=0.5, y=0.5, radius=0.14, elevation=1, preset="town_square", doodad_density=0.05),
                make_zone(zone_id="spawn_north", name="北路刷怪口", role="spawn", shape="circle", x=0.5, y=0.86, radius=0.09, elevation=0, preset="gate_fortress", doodad_density=0.05),
                make_zone(zone_id="spawn_south", name="南路刷怪口", role="spawn", shape="circle", x=0.5, y=0.14, radius=0.09, elevation=0, preset="watchtower_outpost", doodad_density=0.06),
                make_zone(zone_id="shrine_west", name="西侧治愈神坛", role="shrine", shape="circle", x=0.17, y=0.5, radius=0.10, elevation=0, preset="crystal_shrine", doodad_density=0.08),
                make_zone(zone_id="boss_east", name="东侧 Boss 祭坛", role="boss_lair", shape="circle", x=0.83, y=0.5, radius=0.11, elevation=1, preset="boss_throne", doodad_density=0.12),
                make_zone(zone_id="forest_nw", name="西北秘境林地", role="forest", shape="circle", x=0.22, y=0.78, radius=0.13, elevation=0, doodad_density=0.52),
                make_zone(zone_id="lake_se", name="东南星光湖", role="lake", shape="circle", x=0.78, y=0.22, radius=0.11, elevation=-1, doodad_density=0.08),
            ],
            "corridors": [
                make_corridor(corridor_id="road_n", name="北伐大道", kind="road", from_zone="center_citadel", to_zone="spawn_north", width_tiles=4.5, meander=0.02, lining="torches"),
                make_corridor(corridor_id="road_s", name="南门大道", kind="road", from_zone="center_citadel", to_zone="spawn_south", width_tiles=4.5, meander=0.02, lining="torches"),
                make_corridor(corridor_id="road_w", name="神坛石径", kind="road", from_zone="center_citadel", to_zone="shrine_west", width_tiles=3.8, meander=0.04, lining="pillars"),
                make_corridor(corridor_id="road_e", name="Boss 挑战道", kind="road", from_zone="center_citadel", to_zone="boss_east", width_tiles=4.2, meander=0.03, lining="torches"),
            ],
            "landmarks": [
                make_landmark(landmark_id="lm_hero", name="圣骑士出生点", kind="spawn_point", x=0.5, y=0.5, type_id="sloc", owner=0),
            ],
            "rules": {
                "auto_ramps": True,
                "keep_roads_clear": True,
                "auto_fix_pathing": True,
                "min_doodad_spacing": 115.0,
                "connect_zones": [
                    ["center_citadel", "spawn_north"],
                    ["center_citadel", "spawn_south"],
                    ["center_citadel", "shrine_west"],
                    ["center_citadel", "boss_east"],
                ],
            },
        })

    if template_key == "moba_3lane_sym":
        return normalize_terrain_design({
            "id": design_id,
            "name": name or "MOBA 三路对称峡谷",
            "description": "对角中心对称经典 MOBA 地形：西南/东北双高地基地、三路兵线通道、中路斜向河道与双野区。",
            "theme": "ashenvale_mystic",
            "symmetry": "diagonal",
            "macro": {"seed": 777, "base_layer": 2, "relief_amplitude": 45.0, "edge_mountain_border": True, "edge_border_tiles": 3, "ambient_forest_density": 0.26},
            "zones": [
                make_zone(zone_id="base_sw", name="己方高地基地", role="base", shape="circle", x=0.16, y=0.16, radius=0.13, elevation=1, preset="gate_fortress", doodad_density=0.04, symmetric=True),
                make_zone(zone_id="mid_arena", name="中路河道决战区", role="arena", shape="circle", x=0.5, y=0.5, radius=0.10, elevation=0, doodad_density=0.03, symmetric=False),
                make_zone(zone_id="jungle_w", name="西侧野区营地", role="forest", shape="circle", x=0.28, y=0.52, radius=0.11, elevation=0, preset="camp_campfire", doodad_density=0.38, symmetric=True),
                make_zone(zone_id="shrine_river", name="河道神符祭坛", role="shrine", shape="circle", x=0.34, y=0.66, radius=0.07, elevation=0, preset="ruins_altar", doodad_density=0.05, symmetric=True),
            ],
            "corridors": [
                make_corridor(corridor_id="lane_mid", name="中路兵线", kind="road", from_zone="base_sw", to_zone="mid_arena", width_tiles=4.4, meander=0.01, lining="pillars", symmetric=True),
                make_corridor(corridor_id="lane_top", name="上路边线", kind="road", waypoints=[[0.16, 0.24], [0.14, 0.84], [0.76, 0.86]], width_tiles=4.2, meander=0.02, lining="trees", symmetric=False),
                make_corridor(corridor_id="lane_bot", name="下路边线", kind="road", waypoints=[[0.24, 0.16], [0.86, 0.14], [0.84, 0.76]], width_tiles=4.2, meander=0.02, lining="trees", symmetric=False),
                make_corridor(corridor_id="river_diag", name="中央斜向河道", kind="river", waypoints=[[0.18, 0.82], [0.5, 0.5], [0.82, 0.18]], width_tiles=3.6, meander=0.04, lining="rocks", symmetric=False),
                make_corridor(corridor_id="mid_ford", name="中路过河浅滩", kind="bridge", waypoints=[[0.42, 0.42], [0.58, 0.58]], width_tiles=5.0, meander=0.0, symmetric=False),
            ],
            "landmarks": [
                make_landmark(landmark_id="lm_spawn_sw", name="阵营出生点", kind="spawn_point", x=0.14, y=0.14, type_id="sloc", owner=0, symmetric=True),
            ],
            "rules": {
                "auto_ramps": True,
                "keep_roads_clear": True,
                "auto_fix_pathing": True,
                "min_doodad_spacing": 110.0,
                "connect_zones": [["base_sw", "mid_arena"], ["base_sw", "base_sw__sym1"]],
            },
        })

    if template_key == "rpg_world_adventure":
        return normalize_terrain_design({
            "id": design_id,
            "name": name or "RPG 开放冒险大陆",
            "description": "多生态大世界：南部主城 → 中央森林村落 → 跨河浅滩 → 西北古遗迹与东北高台 Boss 巢穴。",
            "theme": "dalaran_citadel",
            "symmetry": "none",
            "macro": {"seed": 4096, "base_layer": 2, "relief_amplitude": 85.0, "edge_mountain_border": True, "edge_border_tiles": 3, "ambient_forest_density": 0.24},
            "zones": [
                make_zone(zone_id="south_city", name="王都主城广场", role="base", shape="rect", x=0.5, y=0.16, w=0.28, h=0.18, elevation=1, preset="town_square", doodad_density=0.06),
                make_zone(zone_id="mid_village", name="翠林旅人营地", role="village", shape="circle", x=0.32, y=0.48, radius=0.11, elevation=0, preset="camp_campfire", doodad_density=0.16),
                make_zone(zone_id="east_lake", name="月影大湖", role="lake", shape="circle", x=0.72, y=0.45, radius=0.14, elevation=-1, doodad_density=0.08),
                make_zone(zone_id="nw_ruins", name="远古冰封遗迹", role="ruins", shape="circle", x=0.22, y=0.80, radius=0.12, elevation=1, biome_override="northrend_glacier", preset="ancient_stonehenge", doodad_density=0.20),
                make_zone(zone_id="ne_boss", name="魔龙深渊巢穴", role="boss_lair", shape="circle", x=0.78, y=0.82, radius=0.13, elevation=2, biome_override="dungeon_volcano", preset="boss_throne", doodad_density=0.14),
                make_zone(zone_id="central_woods", name="幽暗古林", role="forest", shape="circle", x=0.50, y=0.64, radius=0.13, elevation=0, preset="forest_grove", doodad_density=0.55),
            ],
            "corridors": [
                make_corridor(corridor_id="r_city_vil", name="王国驿道", kind="road", from_zone="south_city", to_zone="mid_village", width_tiles=4.2, meander=0.06, lining="torches"),
                make_corridor(corridor_id="r_vil_ruins", name="遗迹古道", kind="road", from_zone="mid_village", to_zone="nw_ruins", width_tiles=3.8, meander=0.07, lining="pillars"),
                make_corridor(corridor_id="r_ruins_boss", name="山脊魔龙道", kind="road", from_zone="nw_ruins", to_zone="ne_boss", width_tiles=4.0, meander=0.05, lining="rocks"),
                make_corridor(corridor_id="r_city_boss", name="东岸湖滨道", kind="road", waypoints=[[0.56, 0.24], [0.54, 0.48], [0.74, 0.72]], width_tiles=3.6, meander=0.05, lining="trees"),
            ],
            "landmarks": [
                make_landmark(landmark_id="lm_start", name="冒险者起点", kind="spawn_point", x=0.5, y=0.16, type_id="sloc", owner=0),
            ],
            "rules": {
                "auto_ramps": True,
                "keep_roads_clear": True,
                "auto_fix_pathing": True,
                "min_doodad_spacing": 115.0,
                "connect_zones": [["south_city", "mid_village"], ["mid_village", "nw_ruins"], ["nw_ruins", "ne_boss"]],
            },
        })

    if template_key == "arena_4p_sym":
        return normalize_terrain_design({
            "id": design_id,
            "name": name or "四象限对称乱斗竞技场",
            "description": "四象限完全对称：四角营地通过四路火炬大道汇入中央高台决战祭坛。",
            "theme": "barrens_canyon",
            "symmetry": "quad",
            "macro": {"seed": 1337, "base_layer": 2, "relief_amplitude": 50.0, "edge_mountain_border": True, "edge_border_tiles": 3, "ambient_forest_density": 0.14},
            "zones": [
                make_zone(zone_id="corner_camp", name="玩家角营", role="base", shape="circle", x=0.20, y=0.20, radius=0.11, elevation=0, preset="camp_campfire", doodad_density=0.06, symmetric=True),
                make_zone(zone_id="center_altar", name="中央决战高台", role="highland", shape="circle", x=0.5, y=0.5, radius=0.15, elevation=1, preset="ruins_altar", doodad_density=0.05, symmetric=False),
                make_zone(zone_id="side_oasis", name="边路补给绿洲", role="shrine", shape="circle", x=0.20, y=0.50, radius=0.07, elevation=0, doodad_density=0.12, symmetric=True),
            ],
            "corridors": [
                make_corridor(corridor_id="diag_road", name="决战大道", kind="road", from_zone="corner_camp", to_zone="center_altar", width_tiles=4.2, meander=0.02, lining="torches", symmetric=True),
                make_corridor(corridor_id="side_road", name="边路通道", kind="road", from_zone="corner_camp", to_zone="side_oasis", width_tiles=3.6, meander=0.02, lining="rocks", symmetric=True),
            ],
            "landmarks": [
                make_landmark(landmark_id="lm_p_corner", name="出生点", kind="spawn_point", x=0.19, y=0.19, type_id="sloc", owner=0, symmetric=True),
            ],
            "rules": {
                "auto_ramps": True,
                "keep_roads_clear": True,
                "auto_fix_pathing": True,
                "min_doodad_spacing": 115.0,
                "connect_zones": [["corner_camp", "center_altar"]],
            },
        })

    if template_key == "tower_defense_maze":
        return normalize_terrain_design({
            "id": design_id,
            "name": name or "S 型蜿蜒塔防走廊",
            "description": "北门刷怪沿 S 型低谷走廊行进至南侧水晶，两侧大面积平整高台可供造塔。",
            "theme": "northrend_glacier",
            "symmetry": "none",
            "macro": {"seed": 9527, "base_layer": 2, "relief_amplitude": 25.0, "edge_mountain_border": True, "edge_border_tiles": 2, "ambient_forest_density": 0.12},
            "zones": [
                make_zone(zone_id="td_spawn", name="北侧传送刷怪门", role="spawn", shape="circle", x=0.20, y=0.84, radius=0.09, elevation=0, preset="gate_fortress", doodad_density=0.04),
                make_zone(zone_id="td_crystal", name="南侧守护水晶", role="base", shape="circle", x=0.80, y=0.16, radius=0.11, elevation=0, preset="ruins_altar", doodad_density=0.04),
                make_zone(zone_id="tower_plat_1", name="中北造塔高台", role="highland", shape="rect", x=0.48, y=0.66, w=0.44, h=0.14, elevation=1, doodad_density=0.0),
                make_zone(zone_id="tower_plat_2", name="中南造塔高台", role="highland", shape="rect", x=0.52, y=0.34, w=0.44, h=0.14, elevation=1, doodad_density=0.0),
            ],
            "corridors": [
                make_corridor(
                    corridor_id="td_path",
                    name="S型怪物行军道",
                    kind="road",
                    waypoints=[[0.20, 0.84], [0.82, 0.84], [0.82, 0.50], [0.18, 0.50], [0.18, 0.16], [0.80, 0.16]],
                    width_tiles=4.0,
                    meander=0.0,
                    lining="pillars",
                ),
            ],
            "landmarks": [
                make_landmark(landmark_id="lm_td_p1", name="建造者出生点", kind="spawn_point", x=0.50, y=0.50, type_id="sloc", owner=0),
            ],
            "rules": {
                "auto_ramps": True,
                "keep_roads_clear": True,
                "auto_fix_pathing": True,
                "block_build_on_roads": True,
                "min_doodad_spacing": 120.0,
                "connect_zones": [["td_spawn", "td_crystal"]],
            },
        })

    if template_key == "archipelago_islands":
        return normalize_terrain_design({
            "id": design_id,
            "name": name or "群岛海战与浅滩列岛",
            "description": "热带沉没遗迹群岛：中央主岛古神庙高台，四周外岛通过宽阔浅滩大桥相连。",
            "theme": "sunken_ruins",
            "symmetry": "quad",
            "macro": {"seed": 3141, "base_layer": 2, "relief_amplitude": 45.0, "terrain_style": "archipelago", "edge_mountain_border": False, "edge_border_tiles": 0, "ambient_forest_density": 0.14},
            "zones": [
                make_zone(zone_id="main_island", name="中央遗迹主岛", role="highland", shape="circle", x=0.5, y=0.5, radius=0.16, elevation=1, preset="ancient_stonehenge", doodad_density=0.06, symmetric=False),
                make_zone(zone_id="outer_island", name="外海据点岛", role="base", shape="circle", x=0.20, y=0.20, radius=0.13, elevation=0, preset="watchtower_outpost", doodad_density=0.10, symmetric=True),
            ],
            "corridors": [
                make_corridor(corridor_id="island_ford", name="跨海浅滩桥", kind="bridge", from_zone="outer_island", to_zone="main_island", width_tiles=4.6, meander=0.02, lining="pillars", symmetric=True),
            ],
            "landmarks": [
                make_landmark(landmark_id="lm_island_sp", name="岛屿出生点", kind="spawn_point", x=0.19, y=0.19, type_id="sloc", owner=0, symmetric=True),
            ],
            "rules": {
                "auto_ramps": True,
                "keep_roads_clear": True,
                "auto_fix_pathing": True,
                "min_doodad_spacing": 115.0,
                "connect_zones": [["outer_island", "main_island"]],
            },
        })

    if template_key == "hero_siege_lanes":
        return normalize_terrain_design({
            "id": design_id,
            "name": name or "英雄攻城三线推塔",
            "description": "经典英雄攻城格局：南侧守护王城 + 左右对称三路攻城通道 + 侧翼神坛 + 北侧魔军营垒。",
            "theme": "dalaran_citadel",
            "symmetry": "mirror_x",
            "macro": {"seed": 5200, "base_layer": 2, "relief_amplitude": 42.0, "terrain_style": "classic", "edge_mountain_border": True, "edge_border_tiles": 3, "ambient_forest_density": 0.18},
            "zones": [
                make_zone(zone_id="hs_castle", name="南部守护王城", role="base", shape="rect", x=0.50, y=0.16, w=0.34, h=0.15, elevation=1, preset="town_square", doodad_density=0.04, symmetric=False),
                make_zone(zone_id="hs_mid_gate", name="中路要塞关隘", role="arena", shape="circle", x=0.50, y=0.50, radius=0.11, elevation=0, preset="bridge_tollgate", doodad_density=0.04, symmetric=False),
                make_zone(zone_id="hs_flank_shrine", name="侧翼补给神坛", role="shrine", shape="circle", x=0.20, y=0.48, radius=0.09, elevation=0, preset="crystal_shrine", doodad_density=0.08, symmetric=True),
                make_zone(zone_id="hs_north_camp", name="北路攻城敌营", role="spawn", shape="circle", x=0.22, y=0.84, radius=0.10, elevation=1, preset="gate_fortress", doodad_density=0.06, symmetric=True),
                make_zone(zone_id="hs_boss_top", name="北端魔军总坛", role="boss_lair", shape="circle", x=0.50, y=0.85, radius=0.11, elevation=1, preset="boss_throne", doodad_density=0.08, symmetric=False),
            ],
            "corridors": [
                make_corridor(corridor_id="hs_mid_road", name="中路王者大道", kind="road", from_zone="hs_castle", to_zone="hs_boss_top", width_tiles=4.8, meander=0.0, lining="torches", symmetric=False),
                make_corridor(corridor_id="hs_side_road1", name="侧翼兵线南段", kind="road", from_zone="hs_castle", to_zone="hs_flank_shrine", width_tiles=4.0, meander=0.03, lining="pillars", symmetric=True),
                make_corridor(corridor_id="hs_side_road2", name="侧翼兵线北段", kind="road", from_zone="hs_flank_shrine", to_zone="hs_north_camp", width_tiles=4.0, meander=0.03, lining="torches", symmetric=True),
                make_corridor(corridor_id="hs_top_link", name="北线联防道", kind="road", from_zone="hs_north_camp", to_zone="hs_boss_top", width_tiles=3.8, meander=0.02, lining="rocks", symmetric=True),
            ],
            "landmarks": [
                make_landmark(landmark_id="lm_hs_p1", name="英雄复活点", kind="spawn_point", x=0.45, y=0.16, type_id="sloc", owner=0, symmetric=True),
            ],
            "rules": {
                "auto_ramps": True,
                "keep_roads_clear": True,
                "auto_fix_pathing": True,
                "min_doodad_spacing": 115.0,
                "connect_zones": [["hs_castle", "hs_boss_top"], ["hs_castle", "hs_north_camp"]],
            },
        })

    if template_key == "dungeon_raid_boss":
        return normalize_terrain_design({
            "id": design_id,
            "name": name or "多阶段暗黑副本 Raid",
            "description": "线性多阶段副本：西南集结营地 → 亡灵墓园一区 → 灵能宝库二区 → 东北高台终极魔龙王座。",
            "theme": "dungeon_volcano",
            "symmetry": "none",
            "macro": {"seed": 6666, "base_layer": 2, "relief_amplitude": 95.0, "terrain_style": "ridged", "edge_mountain_border": True, "edge_border_tiles": 4, "ambient_forest_density": 0.14},
            "zones": [
                make_zone(zone_id="raid_entry", name="副本入口集结营", role="base", shape="circle", x=0.18, y=0.18, radius=0.11, elevation=0, preset="camp_campfire", doodad_density=0.05),
                make_zone(zone_id="raid_crypt", name="一阶段·腐化墓园", role="ruins", shape="circle", x=0.30, y=0.66, radius=0.12, elevation=0, terrain_role="blight", preset="graveyard_crypt", doodad_density=0.14),
                make_zone(zone_id="raid_vault", name="二阶段·灵能密室", role="shrine", shape="circle", x=0.64, y=0.34, radius=0.11, elevation=1, preset="crystal_shrine", doodad_density=0.08),
                make_zone(zone_id="raid_throne", name="终阶·魔龙深渊王座", role="boss_lair", shape="circle", x=0.80, y=0.80, radius=0.13, elevation=2, preset="boss_throne", doodad_density=0.10),
            ],
            "corridors": [
                make_corridor(corridor_id="raid_r1", name="墓园长廊", kind="road", from_zone="raid_entry", to_zone="raid_crypt", width_tiles=4.2, meander=0.05, lining="torches"),
                make_corridor(corridor_id="raid_r2", name="密室暗道", kind="road", from_zone="raid_crypt", to_zone="raid_vault", width_tiles=4.0, meander=0.06, lining="pillars"),
                make_corridor(corridor_id="raid_r3", name="登顶龙脊道", kind="road", from_zone="raid_vault", to_zone="raid_throne", width_tiles=4.4, meander=0.04, lining="torches"),
            ],
            "landmarks": [
                make_landmark(landmark_id="lm_raid_p1", name="团队出发点", kind="spawn_point", x=0.18, y=0.18, type_id="sloc", owner=0),
            ],
            "rules": {
                "auto_ramps": True,
                "keep_roads_clear": True,
                "auto_fix_pathing": True,
                "min_doodad_spacing": 115.0,
                "connect_zones": [["raid_entry", "raid_crypt"], ["raid_crypt", "raid_vault"], ["raid_vault", "raid_throne"]],
            },
        })

    if template_key == "rts_melee_2v2":
        return normalize_terrain_design({
            "id": design_id,
            "name": name or "经典 2v2 对战矿点图",
            "description": "对角对称经典对战图：双方高地主矿基地 + 天然分矿营地 + 边路雇佣兵营地 + 中央高台巨石阵酒馆。",
            "theme": "lordaeron_meadow",
            "symmetry": "diagonal",
            "macro": {"seed": 2027, "base_layer": 2, "relief_amplitude": 55.0, "terrain_style": "terraced", "edge_mountain_border": True, "edge_border_tiles": 3, "ambient_forest_density": 0.24},
            "zones": [
                make_zone(zone_id="melee_main", name="高地主基地", role="base", shape="circle", x=0.18, y=0.18, radius=0.12, elevation=1, preset="town_square", doodad_density=0.04, symmetric=True),
                make_zone(zone_id="melee_nat", name="天然分矿点", role="village", shape="circle", x=0.42, y=0.20, radius=0.09, elevation=0, preset="mine_camp", doodad_density=0.08, symmetric=True),
                make_zone(zone_id="melee_creep", name="边路野怪矿点", role="forest", shape="circle", x=0.20, y=0.52, radius=0.10, elevation=0, preset="camp_campfire", doodad_density=0.35, symmetric=True),
                make_zone(zone_id="melee_center", name="中央巨石阵争夺区", role="highland", shape="circle", x=0.50, y=0.50, radius=0.12, elevation=1, preset="ancient_stonehenge", doodad_density=0.06, symmetric=False),
            ],
            "corridors": [
                make_corridor(corridor_id="m_r1", name="分矿连接道", kind="road", from_zone="melee_main", to_zone="melee_nat", width_tiles=4.4, meander=0.02, lining="trees", symmetric=True),
                make_corridor(corridor_id="m_r2", name="中路推进道", kind="road", from_zone="melee_nat", to_zone="melee_center", width_tiles=4.4, meander=0.03, lining="pillars", symmetric=True),
                make_corridor(corridor_id="m_r3", name="野区侧翼道", kind="road", from_zone="melee_main", to_zone="melee_creep", width_tiles=3.8, meander=0.04, lining="trees", symmetric=True),
            ],
            "landmarks": [
                make_landmark(landmark_id="lm_melee_sp", name="主基地出生点", kind="spawn_point", x=0.17, y=0.17, type_id="sloc", owner=0, symmetric=True),
            ],
            "rules": {
                "auto_ramps": True,
                "keep_roads_clear": True,
                "auto_fix_pathing": True,
                "min_doodad_spacing": 115.0,
                "connect_zones": [["melee_main", "melee_center"], ["melee_main", "melee_nat"]],
            },
        })

    # blank_semantic
    return normalize_terrain_design({
        "id": design_id,
        "name": name or "空白语义地形方案",
        "description": "干净起点：仅含中央广场，可自由添加分区、道路与生态主题。",
        "theme": "lordaeron_meadow",
        "symmetry": "none",
        "macro": {"seed": 1001, "base_layer": 2, "relief_amplitude": 40.0, "edge_mountain_border": True, "edge_border_tiles": 2, "ambient_forest_density": 0.10},
        "zones": [
            make_zone(zone_id="center_plaza", name="中央广场", role="base", shape="circle", x=0.5, y=0.5, radius=0.14, elevation=0, doodad_density=0.05),
        ],
        "corridors": [],
        "landmarks": [
            make_landmark(landmark_id="lm_center", name="玩家出生点", kind="spawn_point", x=0.5, y=0.5, type_id="sloc", owner=0),
        ],
        "rules": {
            "auto_ramps": True,
            "keep_roads_clear": True,
            "auto_fix_pathing": True,
            "min_doodad_spacing": 115.0,
            "connect_zones": [],
        },
    })


def build_ai_design_prompt(doc: Dict[str, Any], *, target_file: Optional[Path] = None, map_grid: Tuple[int, int] = (65, 65)) -> str:
    """生成可直接粘贴给外部 AI（Antigravity / Claude / Codex / Cursor）的声明式地形设计提示词与 JSON 协议。"""
    themes_str = " / ".join(f"{k}({v['name']})" for k, v in BIOME_THEMES.items())
    roles_str = " / ".join(f"{k}({v['label']})" for k, v in ZONE_ROLE_META.items())
    sym_str = " / ".join(SYMMETRY_MODES.keys())
    presets_str = " / ".join(k for k in PRESET_LABELS.keys() if k != "none")
    file_hint = str(target_file) if target_file is not None else "src/terrain_designs/<id>.terrain.json"
    return (
        "你现在是魔兽争霸3 专业关卡与地形设计师。请通过编辑声明式地形设计文件来设计地图：\n"
        f"- 目标文件：`{file_hint}`（保存后 PY作图小助手「🧠 AI 地形设计器」会自动热重载并实时渲染预览与质检评分）\n"
        f"- 当前地图尺寸：{map_grid[0] - 1}×{map_grid[1] - 1} 格（协议统一使用 0.0~1.0 归一化坐标，(0.5, 0.5) 为地图中心）\n"
        f"- 可用生态主题 `theme`：{themes_str}\n"
        f"- 可用对称模式 `symmetry`：{sym_str}\n"
        f"- 可用分区角色 `zones[].role`：{roles_str}\n"
        "- 分区高级字段：`shape`(circle/rect/polygon + `points`: [[x,y],...])、`elevation`(-1~3 悬崖层)、`height_offset`(-180~280 无悬崖平滑丘陵)、`biome_override`(子区域独立生态覆写)、`units`([{type_id, owner, count, formation: ring/grid/line/cluster, radius}])\n"
        "- 可用通道类型 `corridors[].kind`：road(主干道，自动铺暴雪6顶点合法斜坡+清障) / river(河道+自然岸线) / canyon(峡谷) / bridge(浅滩过河)\n"
        f"- 可用 12 套精品预设群落 `preset`：{presets_str}\n"
        "- 可用道路两侧布景 `lining`：none / trees / torches / pillars / rocks\n"
        "- 规则开关：`rules.auto_ramps` / `rules.keep_roads_clear` / `rules.auto_fix_pathing` / `rules.sync_theme_tileset` / `rules.connect_zones`\n"
        "- 外部 MCP 工具：`terrain_design_schema` / `terrain_design_from_prompt` / `terrain_design_compile` / `terrain_design_autofix` / `terrain_design_inspect_pack` / `terrain_design_rollback`\n\n"
        "当前设计稿 JSON：\n```json\n"
        + json.dumps(normalize_terrain_design(doc), ensure_ascii=False, indent=2)
        + "\n```\n"
    )
