# -*- coding: utf-8 -*-
"""
war3py_studio/ai_terrain/prompt_gen.py — 一句话中文/英文自然语言 → 声明式魔兽3地形方案 (*.terrain.json)

零外置 API 依赖、毫秒级本地语义解析 + 自动连通性修复：
支持直接输入例如：
- "对称雪地MOBA，中间河道，四角野区，中央高台神坛"
- "熔岩深渊Boss防守图，四周环山，中央圣殿，东侧墓园西侧金矿"
- "4人沙漠对称乱斗竞技场，中间巨石阵高台"
- "RPG灰谷开放冒险大陆，带月影湖和蜿蜒河道"
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Dict, List, Optional, Tuple

from .compiler import auto_optimize_terrain_design, synthesize_road_network
from .schema import (
    BIOME_THEMES,
    WAR3_WEATHER_PRESETS,
    create_terrain_template,
    make_corridor,
    make_zone,
    normalize_terrain_design,
    sanitize_design_id,
)


def _has_any(text: str, keywords: Tuple[str, ...]) -> bool:
    return any(k in text for k in keywords)


def _pick_free_spot(zones: List[Dict[str, Any]], candidates: List[Tuple[float, float]]) -> Tuple[float, float]:
    best_pt = candidates[0]
    best_min_d = -1.0
    for cx, cy in candidates:
        if not zones:
            return (cx, cy)
        min_d = min(math.hypot(cx - float(z["x"]), cy - float(z["y"])) for z in zones)
        if min_d > best_min_d:
            best_min_d = min_d
            best_pt = (cx, cy)
    return best_pt


def generate_design_from_prompt(
    prompt: str,
    *,
    design_id: str = "",
    seed: Optional[int] = None,
    auto_fix: bool = True,
) -> Tuple[Dict[str, Any], List[str]]:
    """根据中文/英文自然语言描述快速生成高分可运行的声明式地形设计稿。"""
    raw_text = (prompt or "").strip()
    low = raw_text.lower()
    notes: List[str] = []

    # 1) 玩法原型识别（10 套专业模板）
    if _has_any(low, ("海岛", "群岛", "列岛", "海战", "岛屿", "island", "archipelago")):
        tpl = "archipelago_islands"
        notes.append("玩法原型：群岛海战与浅滩列岛")
    elif _has_any(low, ("英雄攻城", "攻城", "推塔", "hero siege", "siege")):
        tpl = "hero_siege_lanes"
        notes.append("玩法原型：英雄攻城三线推塔")
    elif _has_any(low, ("副本", "raid", "地牢闯关", "多阶段", "boss战")):
        tpl = "dungeon_raid_boss"
        notes.append("玩法原型：多阶段暗黑副本 Raid")
    elif _has_any(low, ("2v2", "对战", "标准对战", "分矿", "melee", "rts")):
        tpl = "rts_melee_2v2"
        notes.append("玩法原型：经典 2v2 对战矿点图")
    elif _has_any(low, ("moba", "三路", "对推", "dota", "lol", "兵线")):
        tpl = "moba_3lane_sym"
        notes.append("玩法原型：MOBA 三路对称峡谷")
    elif _has_any(low, ("塔防", "td", "迷宫", "s型", "造塔", "tower defense", "maze")):
        tpl = "tower_defense_maze"
        notes.append("玩法原型：S 型蜿蜒塔防走廊")
    elif _has_any(low, ("4人", "四人", "四角", "四象限", "混战", "乱斗", "大逃杀", "4p", "quad", "ffa")):
        tpl = "arena_4p_sym"
        notes.append("玩法原型：四象限对称乱斗竞技场")
    elif _has_any(low, ("rpg", "冒险", "开放世界", "大陆", "主城", "村落", "剧情", "探索", "adventure")):
        tpl = "rpg_world_adventure"
        notes.append("玩法原型：RPG 开放冒险大陆")
    else:
        tpl = "defense_citadel"
        notes.append("玩法原型：防守 / 生存圣殿竞技场")

    h_digest = hashlib.sha256((raw_text or tpl).encode("utf-8")).hexdigest()
    eff_seed = int(seed) if seed is not None else (int(h_digest[:6], 16) % 90000 + 1000)
    did = sanitize_design_id(design_id or f"prompt_{tpl[:8]}_{h_digest[:4]}")
    title = (raw_text[:28] + ("…" if len(raw_text) > 28 else "")) if raw_text else f"AI 草案 ({tpl})"

    doc = create_terrain_template(tpl, design_id=did, name=title)
    doc["description"] = f"由语义提示词自动生成：{raw_text or tpl}"
    doc["macro"]["seed"] = eff_seed

    # 2) 生态主题识别（8 大魔兽主题）
    theme_rules: List[Tuple[str, Tuple[str, ...]]] = [
        ("sunken_ruins", ("沉没遗迹", "热带", "沙滩", "海岛", "碧海", "珊瑚", "sunken", "tropical", "beach")),
        ("felwood_corruption", ("费伍德", "腐化", "瘟疫", "毒雾", "枯木", "felwood", "corrupt", "plague")),
        ("northrend_glacier", ("雪", "冰", "诺森德", "寒", "冬", "冰川", "snow", "ice", "northrend", "glacier")),
        ("dungeon_volcano", ("熔岩", "火山", "地牢", "暗黑", "深渊", "恶魔", "岩浆", "lava", "volcano", "dungeon", "hell")),
        ("barrens_canyon", ("沙漠", "荒漠", "戈壁", "贫瘠", "黄沙", "沙丘", "barrens", "desert", "sand")),
        ("ashenvale_mystic", ("灰谷", "暗夜", "精灵", "秘境", "幽林", "密林", "ashenvale", "mystic", "elf")),
        ("dalaran_citadel", ("达拉然", "城邦", "城堡", "王都", "石砖", "城墙", "dalaran", "citadel", "city")),
        ("lordaeron_meadow", ("洛丹伦", "草原", "绿地", "牧野", "青草", "lordaeron", "meadow", "grass")),
    ]
    for tk, kws in theme_rules:
        if _has_any(low, kws):
            doc["theme"] = tk
            notes.append(f"生态主题：{BIOME_THEMES[tk]['name']}")
            break

    # 3) 对称规则覆盖
    if _has_any(low, ("左右对称", "东西对称", "mirror_x")):
        doc["symmetry"] = "mirror_x"
        notes.append("对称模式：左右镜像 (mirror_x)")
    elif _has_any(low, ("上下对称", "南北对称", "mirror_y")):
        doc["symmetry"] = "mirror_y"
        notes.append("对称模式：上下镜像 (mirror_y)")
    elif _has_any(low, ("对角对称", "中心对称", "diagonal")):
        doc["symmetry"] = "diagonal"
        notes.append("对称模式：对角中心对称 (diagonal)")
    elif _has_any(low, ("四角对称", "四象限对称", "四向对称", "quad")):
        doc["symmetry"] = "quad"
        notes.append("对称模式：四象限对称 (quad)")
    elif _has_any(low, ("不对称", "无对称", "非对称", "asymmetric")):
        doc["symmetry"] = "none"
        notes.append("对称模式：自由无对称 (none)")

    # 4) 地质风貌、地势与森林参数微调
    if _has_any(low, ("脊线", "险峻", "山脊", "ridged")):
        doc["macro"]["terrain_style"] = "ridged"
        notes.append("地质风貌：险峻脊线山脉 (ridged)")
    elif _has_any(low, ("梯田", "台地", "阶梯地势", "terraced")):
        doc["macro"]["terrain_style"] = "terraced"
        notes.append("地质风貌：阶梯台地 (terraced)")
    elif _has_any(low, ("群岛", "海域", "列岛", "archipelago")):
        doc["macro"]["terrain_style"] = "archipelago"
        notes.append("地质风貌：群岛水域 (archipelago)")
    if _has_any(low, ("无环山", "开放边界", "不要山墙", "no border")):
        doc["macro"]["edge_mountain_border"] = False
        notes.append("边界设置：关闭四周环山")
    if _has_any(low, ("平坦", "开阔", "平地", "flat")):
        doc["macro"]["relief_amplitude"] = 25.0
        notes.append("起伏设置：平缓开阔地势")
    elif _has_any(low, ("高山", "峻岭", "起伏大", "丘陵", "山地", "mountain", "hill")):
        doc["macro"]["relief_amplitude"] = 125.0
        doc["macro"]["edge_border_tiles"] = 4
        notes.append("起伏设置：高山峻岭强起伏")
    if _has_any(low, ("茂密", "密林", "大森林", "树海", "dense forest", "jungle")):
        doc["macro"]["ambient_forest_density"] = 0.38
        notes.append("植被密度：茂密森林 (0.38)")
    elif _has_any(low, ("荒凉", "稀疏", "少树", "sparse")):
        doc["macro"]["ambient_forest_density"] = 0.06
        notes.append("植被密度：稀疏荒原 (0.06)")

    # 5) 特色地貌与地标元素增量注入
    zones: List[Dict[str, Any]] = doc["zones"]
    corridors: List[Dict[str, Any]] = doc["corridors"]
    spot_pool = [
        (0.24, 0.24), (0.76, 0.76), (0.24, 0.76), (0.76, 0.24),
        (0.50, 0.24), (0.50, 0.76), (0.22, 0.50), (0.78, 0.50),
    ]

    if _has_any(low, ("河", "溪", "江", "river", "stream")) and not any(c["kind"] == "river" for c in corridors):
        corridors.append(
            make_corridor(
                corridor_id="prompt_river",
                name="语义蜿蜒河道",
                kind="river",
                waypoints=[[0.14, 0.76], [0.50, 0.48], [0.86, 0.24]],
                width_tiles=3.4,
                meander=0.05,
                lining="rocks",
                symmetric=False,
            )
        )
        corridors.append(
            make_corridor(
                corridor_id="prompt_ford",
                name="中央过河浅滩",
                kind="bridge",
                waypoints=[[0.42, 0.42], [0.58, 0.58]],
                width_tiles=4.8,
                meander=0.0,
                symmetric=False,
            )
        )
        notes.append("新增地貌：蜿蜒河道 + 中央过河浅滩")

    if _has_any(low, ("湖", "潭", "池", "绿洲", "lake", "oasis")) and not any(z["role"] == "lake" for z in zones):
        lx, ly = _pick_free_spot(zones, spot_pool)
        zones.append(
            make_zone(
                zone_id="prompt_lake",
                name="秘境灵湖",
                role="lake",
                shape="circle",
                x=lx,
                y=ly,
                radius=0.10,
                elevation=-1,
                symmetric=False,
            )
        )
        notes.append("新增分区：秘境灵湖")

    if _has_any(low, ("巨石阵", "stonehenge")):
        center_z = next((z for z in zones if math.hypot(float(z["x"]) - 0.5, float(z["y"]) - 0.5) < 0.16), None)
        if center_z is not None:
            center_z["preset"] = "ancient_stonehenge"
            center_z["elevation"] = max(1, int(center_z.get("elevation", 0)))
        else:
            zones.append(make_zone(zone_id="prompt_stonehenge", name="远古巨石阵", role="highland", x=0.5, y=0.5, radius=0.12, elevation=1, preset="ancient_stonehenge", symmetric=False))
        notes.append("注入预设：远古巨石阵")

    if _has_any(low, ("墓园", "墓地", "亡灵", "crypt", "graveyard")):
        gx, gy = _pick_free_spot(zones, spot_pool)
        zones.append(make_zone(zone_id="prompt_graveyard", name="古老墓园", role="ruins", x=gx, y=gy, radius=0.10, elevation=0, terrain_role="blight", preset="graveyard_crypt", symmetric=False))
        notes.append("新增分区：古老墓园（枯萎地表+墓园群落）")

    if _has_any(low, ("金矿", "矿洞", "矿脉", "mine")):
        mx, my = _pick_free_spot(zones, spot_pool)
        zones.append(make_zone(zone_id="prompt_mine", name="富饶矿脉营地", role="village", x=mx, y=my, radius=0.09, elevation=0, preset="mine_camp", symmetric=(doc["symmetry"] != "none")))
        notes.append("新增分区：矿脉营地")

    if _has_any(low, ("哨塔", "前哨", "营垒", "outpost", "watchtower")):
        ox, oy = _pick_free_spot(zones, spot_pool)
        zones.append(make_zone(zone_id="prompt_outpost", name="边防前哨营垒", role="highland", x=ox, y=oy, radius=0.09, elevation=1, preset="watchtower_outpost", symmetric=(doc["symmetry"] != "none")))
        notes.append("新增分区：边防前哨营垒")

    if _has_any(low, ("boss", "魔王", "魔龙", "巢穴", "首领")) and not any(z["role"] == "boss_lair" for z in zones):
        bx, by = _pick_free_spot(zones, spot_pool)
        zones.append(
            make_zone(
                zone_id="prompt_boss",
                name="终极 Boss 巢穴",
                role="boss_lair",
                shape="circle",
                x=bx,
                y=by,
                radius=0.11,
                elevation=1,
                preset="boss_throne",
                symmetric=False,
            )
        )
        if zones:
            doc["rules"]["connect_zones"].append([zones[0]["id"], "prompt_boss"])
        notes.append("新增分区：终极 Boss 巢穴（含王座群落与连通校验）")

    doc = normalize_terrain_design(doc)
    if auto_fix:
        doc, _b, after_rep, fix_acts = auto_optimize_terrain_design(doc)
        if fix_acts:
            notes.extend(f"自动调优：{a}" for a in fix_acts)
        notes.append(f"质检通过：{after_rep.score} 分 ({after_rep.grade} 级)")
    return doc, notes


def _parse_direction_xy(text: str, zones: List[Dict[str, Any]]) -> Tuple[float, float]:
    """从中文/英文方位词推断归一化目标坐标 (nx, ny)，无明确方位时智能挑空闲点。"""
    low = text.lower()
    dir_map: List[Tuple[Tuple[str, ...], Tuple[float, float]]] = [
        (("东北", "右上", "northeast", "ne"), (0.78, 0.78)),
        (("西北", "左上", "northwest", "nw"), (0.22, 0.78)),
        (("东南", "右下", "southeast", "se"), (0.78, 0.22)),
        (("西南", "左下", "southwest", "sw"), (0.22, 0.22)),
        (("中央", "中间", "正中", "center", "mid"), (0.50, 0.50)),
        (("东侧", "东边", "右边", "右侧", "east"), (0.80, 0.50)),
        (("西侧", "西边", "左边", "左侧", "west"), (0.20, 0.50)),
        (("北侧", "北边", "上方", "上边", "north"), (0.50, 0.80)),
        (("南侧", "南边", "下方", "下边", "south"), (0.50, 0.20)),
    ]
    for kws, pt in dir_map:
        if any(k in low for k in kws):
            return pt
    return _pick_free_spot(zones, [(0.24, 0.76), (0.76, 0.24), (0.24, 0.24), (0.76, 0.76), (0.50, 0.78), (0.50, 0.22), (0.22, 0.50), (0.78, 0.50)])


def patch_design_from_instruction(
    doc: Dict[str, Any],
    instruction: str,
    *,
    auto_fix: bool = True,
) -> Tuple[Dict[str, Any], List[str]]:
    """自然语言增量微调：在保留现有分区与布局的基础上按指令叠加修改（改生态/改天气/方位添区/加河/连路/禁造）。"""
    out = normalize_terrain_design(doc)
    low = (instruction or "").strip().lower()
    if not low:
        return out, ["指令为空，未作改动。"]
    notes: List[str] = []

    # 1) 生态主题切换
    theme_rules: List[Tuple[str, Tuple[str, ...]]] = [
        ("sunken_ruins", ("沉没遗迹", "热带", "沙滩", "海岛风", "碧海", "sunken")),
        ("felwood_corruption", ("费伍德", "腐化", "瘟疫", "毒雾", "felwood")),
        ("northrend_glacier", ("雪地", "冰原", "诺森德", "冰雪", "snow", "northrend")),
        ("dungeon_volcano", ("熔岩", "火山", "地牢", "深渊", "lava", "volcano")),
        ("barrens_canyon", ("沙漠", "荒漠", "贫瘠", "黄沙", "desert", "barrens")),
        ("ashenvale_mystic", ("灰谷", "暗夜", "幽林", "ashenvale")),
        ("dalaran_citadel", ("达拉然", "城邦", "王都", "dalaran")),
        ("lordaeron_meadow", ("洛丹伦", "草原", "绿地", "lordaeron")),
    ]
    for tk, kws in theme_rules:
        if _has_any(low, kws):
            out["theme"] = tk
            notes.append(f"切换生态主题 → {BIOME_THEMES[tk]['name']}")
            break

    # 2) 天气特效切换
    weather_rules: List[Tuple[str, Tuple[str, ...]]] = [
        ("SNhs", ("暴雪", "大雪", "blizzard")),
        ("SNls", ("飘雪", "小雪")),
        ("RLhr", ("大雨", "暴雨", "heavy rain")),
        ("RLlr", ("细雨", "小雨", "下雨", "rain")),
        ("LRaa", ("圣光", "微尘", "阳光")),
        ("FDgh", ("重雾", "迷雾", "毒雾", "fog")),
        ("MEds", ("沙尘", "风沙", "dust")),
        ("WOcw", ("寒风", "狂风", "wind")),
        ("none", ("无天气", "晴朗", "关闭天气", "clear sky")),
    ]
    for wid, kws in weather_rules:
        if _has_any(low, kws):
            out["atmosphere"]["weather_id"] = wid
            notes.append(f"切换天气氛围 → {WAR3_WEATHER_PRESETS.get(wid, wid)}")
            break

    # 3) 对称模式与地质风貌
    if _has_any(low, ("四象限", "四角对称", "quad")):
        out["symmetry"] = "quad"
        notes.append("切换对称 → 四象限 (quad)")
    elif _has_any(low, ("对角对称", "中心对称", "diagonal")):
        out["symmetry"] = "diagonal"
        notes.append("切换对称 → 对角对称 (diagonal)")
    elif _has_any(low, ("左右对称", "mirror_x")):
        out["symmetry"] = "mirror_x"
        notes.append("切换对称 → 左右镜像 (mirror_x)")
    elif _has_any(low, ("上下对称", "mirror_y")):
        out["symmetry"] = "mirror_y"
        notes.append("切换对称 → 上下镜像 (mirror_y)")
    elif _has_any(low, ("取消对称", "无对称", "关闭对称")):
        out["symmetry"] = "none"
        notes.append("切换对称 → 关闭对称")

    if _has_any(low, ("脊线", "山脊", "ridged")):
        out["macro"]["terrain_style"] = "ridged"
        notes.append("切换地质风貌 → 脊线山脉")
    elif _has_any(low, ("梯田", "台地", "terraced")):
        out["macro"]["terrain_style"] = "terraced"
        notes.append("切换地质风貌 → 阶梯台地")
    elif _has_any(low, ("群岛风", "海域风", "archipelago")):
        out["macro"]["terrain_style"] = "archipelago"
        notes.append("切换地质风貌 → 群岛海域")

    # 4) 规则与起伏调整
    if _has_any(low, ("道路禁造", "路禁止造塔", "禁止在路建造", "block_build")):
        out["rules"]["block_build_on_roads"] = True
        notes.append("开启规则：主干道禁止建造 (WPM 0x08)")
    if _has_any(low, ("取消环山", "去掉环山", "无环山")):
        out["macro"]["edge_mountain_border"] = False
        notes.append("关闭四周环山边界")
    elif _has_any(low, ("开启环山", "加上环山", "四周环山")):
        out["macro"]["edge_mountain_border"] = True
        notes.append("开启四周环山边界")
    if _has_any(low, ("更平坦", "平缓", "降低起伏")):
        out["macro"]["relief_amplitude"] = 25.0
        notes.append("降低自然起伏至 25.0")
    elif _has_any(low, ("提高起伏", "陡峭", "起伏更大")):
        out["macro"]["relief_amplitude"] = 135.0
        notes.append("提高自然起伏至 135.0")

    # 5) 方位增量添加地貌分区或河道
    zones = out["zones"]
    corridors = out["corridors"]
    tx, ty = _parse_direction_xy(low, zones)
    added_zone_id = ""

    if _has_any(low, ("加一条河", "加河", "添河", "增加河道", "add river")):
        corridors.append(
            make_corridor(
                name="新增蜿蜒河道",
                kind="river",
                waypoints=[[0.14, 0.78], [0.50, 0.50], [0.86, 0.22]],
                width_tiles=3.4,
                meander=0.05,
                lining="rocks",
                symmetric=False,
            )
        )
        notes.append("新增蜿蜒河道")

    if _has_any(low, ("加个湖", "加湖", "添湖", "增加湖泊", "add lake")):
        z = make_zone(name="新增秘境湖泊", role="lake", x=tx, y=ty, radius=0.10, elevation=-1, symmetric=False)
        zones.append(z)
        notes.append(f"在 ({tx:.2f}, {ty:.2f}) 新增湖泊")

    if _has_any(low, ("boss", "魔王", "魔龙", "首领")):
        z = make_zone(name="新增 Boss 高台", role="boss_lair", x=tx, y=ty, radius=0.11, elevation=1, preset="boss_throne", symmetric=False)
        zones.append(z)
        added_zone_id = z["id"]
        notes.append(f"在 ({tx:.2f}, {ty:.2f}) 新增 Boss 王座高台")
    elif _has_any(low, ("神坛", "祭坛", "泉水", "shrine")):
        z = make_zone(name="新增灵能神坛", role="shrine", x=tx, y=ty, radius=0.09, elevation=0, preset="crystal_shrine", symmetric=(out["symmetry"] != "none"))
        zones.append(z)
        added_zone_id = z["id"]
        notes.append(f"在 ({tx:.2f}, {ty:.2f}) 新增灵能神坛")
    elif _has_any(low, ("金矿", "矿脉", "矿洞", "mine")):
        z = make_zone(name="新增矿脉营地", role="village", x=tx, y=ty, radius=0.09, elevation=0, preset="mine_camp", symmetric=(out["symmetry"] != "none"))
        zones.append(z)
        added_zone_id = z["id"]
        notes.append(f"在 ({tx:.2f}, {ty:.2f}) 新增矿脉营地")
    elif _has_any(low, ("墓园", "墓地", "亡灵", "crypt")):
        z = make_zone(name="新增古老墓园", role="ruins", x=tx, y=ty, radius=0.10, elevation=0, terrain_role="blight", preset="graveyard_crypt", symmetric=False)
        zones.append(z)
        added_zone_id = z["id"]
        notes.append(f"在 ({tx:.2f}, {ty:.2f}) 新增古老墓园")
    elif _has_any(low, ("森林", "树林", "密林", "野区", "forest")):
        z = make_zone(name="新增翡翠林地", role="forest", x=tx, y=ty, radius=0.12, elevation=0, preset="forest_grove", doodad_density=0.52, symmetric=(out["symmetry"] != "none"))
        zones.append(z)
        added_zone_id = z["id"]
        notes.append(f"在 ({tx:.2f}, {ty:.2f}) 新增翡翠林地")
    elif _has_any(low, ("高台", "要塞", "哨塔", "highland", "outpost")):
        z = make_zone(name="新增高地要塞", role="highland", x=tx, y=ty, radius=0.10, elevation=1, preset="watchtower_outpost", symmetric=(out["symmetry"] != "none"))
        zones.append(z)
        added_zone_id = z["id"]
        notes.append(f"在 ({tx:.2f}, {ty:.2f}) 新增高地要塞")

    if added_zone_id and len(zones) >= 2:
        anchor_id = zones[0]["id"]
        if anchor_id != added_zone_id:
            out["rules"]["connect_zones"].append([anchor_id, added_zone_id])

    if _has_any(low, ("自动连路", "生成路网", "连通所有", "mst", "auto road")):
        out, r_notes = synthesize_road_network(out, add_loops=True)
        notes.extend(r_notes[:3])

    out = normalize_terrain_design(out)
    if auto_fix and notes:
        out, _b, after_rep, fix_acts = auto_optimize_terrain_design(out)
        if fix_acts:
            notes.extend(f"自动补全：{a}" for a in fix_acts[:2])
        notes.append(f"微调后评分：{after_rep.score} 分 ({after_rep.grade} 级)")
    elif not notes:
        notes.append("未识别到具体增量指令（可尝试：换成雪地 / 东北加个Boss / 加一条河 / 开启暴雪 / 道路禁造 / 自动连路）")
    return out, notes
