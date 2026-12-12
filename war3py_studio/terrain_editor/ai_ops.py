"""地形编辑器 AI 统一指令内核（无界面纯数据引擎 + 通行连通性审计 + 高清俯视战略图渲染）。

设计目标：
- 同时服务于「127.0.0.1:15680 实时联动桥接（GUI 在线热执行 + 1 键 Ctrl+Z 撤销）」与「离线 CLI / MCP 直接改盘」；
- 覆盖 4 大领域共 19 类原子指令：
  1. 地形与环境生成：sculpt_height / paint_texture / paint_cliff / carve_ramp / paint_water / paint_blight_or_boundary / generate_macro_terrain
  2. 装饰物与场景布置：place_doodads / scatter_doodads / place_doodads_along_path / place_scene_preset / clear_doodads / mirror_scene
  3. 单位与区域布局：place_units / clear_units / upsert_regions / delete_regions
  4. 通行与视觉审计：inspect_scene / audit_pathing / render_topdown_map_png / paint_wpm_pathing / auto_fix_pathing
"""

from __future__ import annotations

import math
import random
from collections import Counter, deque
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .scene_transforms import (
    arrange_formation as _tr_formation,
    mirror_clone as _tr_mirror_clone,
)
from .store import (
    MapRegion,
    PlacedDoodad,
    PlacedUnit,
    W3eMap,
    tile_label_and_rgb,
)

# WPM 通行标志常用别名映射（与 War3 1.27a war3map.wpm 位定义一致）
WPM_FLAG_ALIASES: Dict[str, int] = {
    "clear": 0x00,
    "walkable": 0x00,
    "none": 0x00,
    "block_walk": 0x02,
    "unwalkable": 0x02,
    "block_fly": 0x04,
    "unflyable": 0x04,
    "block_build": 0x08,
    "unbuildable": 0x08,
    "block_walk_build": 0x0A,
    "block_all": 0x0E,
    "solid": 0x0E,
}

# 内置场景预设：(rel_x, rel_y, type_id, angle_deg, scale, variation)
SCENE_PRESETS: Dict[str, List[Tuple[float, float, str, float, float, int]]] = {
    "camp_campfire": [
        (0.0, 0.0, "LObr", 0.0, 1.15, 0),
        (-150.0, 110.0, "LOtr", 35.0, 1.0, 0),
        (165.0, 95.0, "LOtr", 145.0, 1.0, 1),
        (-95.0, -110.0, "LOla", 25.0, 1.0, 0),
        (105.0, -95.0, "LOlg", 110.0, 1.0, 0),
        (45.0, 140.0, "LTcr", 15.0, 1.0, 0),
        (-45.0, 145.0, "LTbr", 70.0, 1.0, 0),
    ],
    "gate_fortress": [
        (0.0, 0.0, "ATg1", 270.0, 1.0, 0),
        (-240.0, -40.0, "LOob", 0.0, 1.1, 0),
        (240.0, -40.0, "LOob", 0.0, 1.1, 0),
        (-210.0, 90.0, "AObr", 0.0, 1.1, 0),
        (210.0, 90.0, "AObr", 0.0, 1.1, 0),
        (-330.0, 0.0, "LRrk", 15.0, 1.25, 0),
        (330.0, 0.0, "LRrk", 195.0, 1.25, 1),
    ],
    "ruins_altar": [
        (0.0, 0.0, "AObo", 0.0, 1.2, 0),
        (-180.0, 0.0, "AOks", 0.0, 1.0, 0),
        (180.0, 0.0, "AOks", 180.0, 1.0, 0),
        (0.0, 180.0, "AOgs", 270.0, 1.0, 0),
        (-130.0, -130.0, "LRrk", 40.0, 1.0, 0),
        (130.0, -130.0, "LRrk", 130.0, 1.0, 1),
        (0.0, -160.0, "AObr", 0.0, 1.0, 0),
    ],
    "forest_grove": [
        (-160.0, 120.0, "LTlt", 20.0, 1.1, 0),
        (150.0, 140.0, "LTlt", 140.0, 1.15, 1),
        (-180.0, -110.0, "LTlt", 260.0, 1.0, 2),
        (170.0, -120.0, "LTlt", 75.0, 1.05, 3),
        (0.0, 190.0, "LTlt", 310.0, 1.2, 4),
        (-45.0, 20.0, "LRrk", 45.0, 0.95, 0),
        (65.0, -35.0, "AOhs", 110.0, 1.0, 0),
        (15.0, -85.0, "AOla", 30.0, 0.95, 0),
    ],
}


def _sample_ground_z(w3e: W3eMap, gx: float, gy: float) -> float:
    ix0 = max(0, min(w3e.grid_w - 1, int(math.floor(gx))))
    iy0 = max(0, min(w3e.grid_h - 1, int(math.floor(gy))))
    ix1 = min(w3e.grid_w - 1, ix0 + 1)
    iy1 = min(w3e.grid_h - 1, iy0 + 1)
    fx = max(0.0, min(1.0, gx - ix0))
    fy = max(0.0, min(1.0, gy - iy0))

    def _vz(x: int, y: int) -> float:
        i = w3e.idx(x, y)
        h = (w3e.ground_heights[i] - 8192) / 4.0
        layer = w3e.get_layer(x, y)
        return h + (layer - 2) * 128.0

    z00 = _vz(ix0, iy0)
    z10 = _vz(ix1, iy0)
    z01 = _vz(ix0, iy1)
    z11 = _vz(ix1, iy1)
    return (z00 * (1.0 - fx) + z10 * fx) * (1.0 - fy) + (z01 * (1.0 - fx) + z11 * fx) * fy


def _pt_to_grid(w3e: W3eMap, op: Dict[str, Any], prefix: str = "") -> Tuple[float, float]:
    gk_x = f"{prefix}gx"
    gk_y = f"{prefix}gy"
    if gk_x in op and gk_y in op:
        return float(op[gk_x]), float(op[gk_y])
    wx = float(op.get(f"{prefix}x", 0.0))
    wy = float(op.get(f"{prefix}y", 0.0))
    return w3e.world_to_grid(wx, wy)


def _pt_to_world(w3e: W3eMap, op: Dict[str, Any], prefix: str = "") -> Tuple[float, float]:
    wk_x = f"{prefix}x"
    wk_y = f"{prefix}y"
    if wk_x in op and wk_y in op:
        return float(op[wk_x]), float(op[wk_y])
    gx = float(op.get(f"{prefix}gx", w3e.grid_w / 2.0))
    gy = float(op.get(f"{prefix}gy", w3e.grid_h / 2.0))
    return w3e.grid_to_world(gx, gy)


def _radius_tiles(op: Dict[str, Any], default_tiles: float = 4.0) -> float:
    if "radius_tiles" in op:
        return max(0.5, float(op["radius_tiles"]))
    if "radius" in op:
        r = float(op["radius"])
        # 约定：> 48 视为世界单位（128 = 1 格），<= 48 视为格数（若显式传入 world_units 则按世界单位）
        if bool(op.get("world_units", False)) or r > 48.0:
            return max(0.5, r / 128.0)
        return max(0.5, r)
    return default_tiles


def _dist_point_to_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx, vy = bx - ax, by - ay
    l2 = vx * vx + vy * vy
    if l2 <= 1e-9:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / l2))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _iter_shape_cells(
    w3e: W3eMap,
    op: Dict[str, Any],
    *,
    default_radius: float = 4.0,
) -> List[Tuple[int, int, float]]:
    """根据 circle / rect / polyline / border 返回受影响格点列表 `(gx, gy, weight 0..1)`。"""
    shape = str(op.get("shape") or ("polyline" if op.get("points") else ("rect" if ("min_x" in op or "min_gx" in op) else "circle"))).lower()
    falloff = str(op.get("falloff") or "smooth").lower()

    def _w_from_norm(d_norm: float) -> float:
        if d_norm >= 1.0:
            return 0.0
        if falloff == "flat":
            return 1.0
        if falloff == "linear":
            return max(0.0, 1.0 - d_norm)
        # smoothstep cosine
        return 0.5 * (1.0 + math.cos(math.pi * d_norm))

    out: List[Tuple[int, int, float]] = []
    if shape == "rect":
        if "min_gx" in op and "max_gx" in op:
            gx0, gy0 = float(op["min_gx"]), float(op["min_gy"])
            gx1, gy1 = float(op["max_gx"]), float(op["max_gy"])
        else:
            gx0, gy0 = w3e.world_to_grid(float(op.get("min_x", 0.0)), float(op.get("min_y", 0.0)))
            gx1, gy1 = w3e.world_to_grid(float(op.get("max_x", 0.0)), float(op.get("max_y", 0.0)))
        ix0, ix1 = max(0, int(math.floor(min(gx0, gx1)))), min(w3e.grid_w - 1, int(math.ceil(max(gx0, gx1))))
        iy0, iy1 = max(0, int(math.floor(min(gy0, gy1)))), min(w3e.grid_h - 1, int(math.ceil(max(gy0, gy1))))
        feather = max(0.0, float(op.get("feather_tiles", 0.0)))
        for gy in range(iy0, iy1 + 1):
            for gx in range(ix0, ix1 + 1):
                if feather > 0.0:
                    edge_d = min(gx - ix0, ix1 - gx, gy - iy0, iy1 - gy)
                    wt = min(1.0, (edge_d + 0.5) / feather)
                else:
                    wt = 1.0
                out.append((gx, gy, wt))
        return out

    if shape == "border":
        thick = max(1, int(round(float(op.get("thickness_tiles", op.get("thickness", 4))))))
        for gy in range(w3e.grid_h):
            for gx in range(w3e.grid_w):
                edge_d = min(gx, w3e.grid_w - 1 - gx, gy, w3e.grid_h - 1 - gy)
                if edge_d < thick:
                    wt = _w_from_norm(edge_d / max(1.0, float(thick))) if falloff != "flat" else 1.0
                    out.append((gx, gy, max(0.05, wt)))
        return out

    if shape == "polyline":
        raw_pts = op.get("points") or []
        gpts: List[Tuple[float, float]] = []
        for pt in raw_pts:
            if isinstance(pt, dict):
                gpts.append(_pt_to_grid(w3e, pt))
            elif isinstance(pt, (list, tuple)) and len(pt) >= 2:
                px, py = float(pt[0]), float(pt[1])
                if bool(op.get("grid_coords", False)):
                    gpts.append((px, py))
                else:
                    gpts.append(w3e.world_to_grid(px, py))
        if not gpts:
            return out
        rad = _radius_tiles(op, default_tiles=default_radius)
        xs = [p[0] for p in gpts]
        ys = [p[1] for p in gpts]
        ix0 = max(0, int(math.floor(min(xs) - rad - 1)))
        ix1 = min(w3e.grid_w - 1, int(math.ceil(max(xs) + rad + 1)))
        iy0 = max(0, int(math.floor(min(ys) - rad - 1)))
        iy1 = min(w3e.grid_h - 1, int(math.ceil(max(ys) + rad + 1)))
        segs = [(gpts[i], gpts[i + 1]) for i in range(len(gpts) - 1)] if len(gpts) >= 2 else [(gpts[0], gpts[0])]
        for gy in range(iy0, iy1 + 1):
            for gx in range(ix0, ix1 + 1):
                md = min(_dist_point_to_segment(gx, gy, a[0], a[1], b[0], b[1]) for a, b in segs)
                if md <= rad:
                    wt = _w_from_norm(md / max(1e-6, rad))
                    if wt > 0.0:
                        out.append((gx, gy, wt))
        return out

    # 默认 circle
    cgx, cgy = _pt_to_grid(w3e, op)
    rad = _radius_tiles(op, default_tiles=default_radius)
    ix0 = max(0, int(math.floor(cgx - rad - 1)))
    ix1 = min(w3e.grid_w - 1, int(math.ceil(cgx + rad + 1)))
    iy0 = max(0, int(math.floor(cgy - rad - 1)))
    iy1 = min(w3e.grid_h - 1, int(math.ceil(cgy + rad + 1)))
    for gy in range(iy0, iy1 + 1):
        for gx in range(ix0, ix1 + 1):
            d = math.hypot(gx - cgx, gy - cgy)
            if d <= rad:
                wt = _w_from_norm(d / max(1e-6, rad))
                if wt > 0.0:
                    out.append((gx, gy, wt))
    return out


def _resolve_tile_index(w3e: W3eMap, tile_spec: Any) -> int:
    if isinstance(tile_spec, int):
        return max(0, min(len(w3e.ground_tiles) - 1, tile_spec))
    s = str(tile_spec or "").strip()
    if s.isdigit():
        return max(0, min(len(w3e.ground_tiles) - 1, int(s)))
    sl = s.lower()
    for i, code in enumerate(w3e.ground_tiles):
        lbl, _ = tile_label_and_rgb(code, i)
        if code.lower() == sl or sl in lbl.lower():
            return i
    return 0


def _parse_wpm_flag(val: Any) -> int:
    if isinstance(val, int):
        return val & 0xFF
    s = str(val or "block_all").strip().lower()
    if s in WPM_FLAG_ALIASES:
        return WPM_FLAG_ALIASES[s]
    try:
        return int(s, 0) & 0xFF
    except ValueError:
        return 0x0E


# ════════════════════════════════════════════════════════════════════════════
# 1. 地图结构化摘要与通行连通性审计
# ════════════════════════════════════════════════════════════════════════════

def inspect_scene(
    w3e: W3eMap,
    units: Sequence[PlacedUnit],
    doodads: Sequence[PlacedDoodad],
    regions: Sequence[MapRegion],
    unit_names: Optional[Dict[str, str]] = None,
    doodad_names: Optional[Dict[str, str]] = None,
    coarse_grid: int = 16,
) -> Dict[str, Any]:
    """返回供外部 AI 全面理解当前地图布局的结构化 JSON 摘要。"""
    uname = unit_names or {}
    dname = doodad_names or {}
    gw, gh = w3e.grid_w, w3e.grid_h
    min_x, min_y = w3e.grid_to_world(0, 0)
    max_x, max_y = w3e.grid_to_world(gw - 1, gh - 1)

    hs = np.array([(h - 8192) / 4.0 for h in w3e.ground_heights], dtype=np.float32)
    layers = np.array([c & 0x0F for c in w3e.cliff_and_layers], dtype=np.int32)
    layer_dist = {str(int(k)): int(v) for k, v in sorted(Counter(layers.tolist()).items())}
    water_cnt = sum(1 for i in range(len(w3e.flags_and_texs)) if bool(w3e.flags_and_texs[i] & 0x40))
    blight_cnt = sum(1 for i in range(len(w3e.flags_and_texs)) if bool(w3e.flags_and_texs[i] & 0x20))
    bound_cnt = sum(1 for i in range(len(w3e.flags_and_texs)) if bool(w3e.flags_and_texs[i] & 0x80))

    wpm = w3e.build_wpm_grid(apply_override=True)
    wpm_total = max(1, len(wpm))
    walkable_pct = round(100.0 * sum(1 for b in wpm if not (b & 0x02)) / wpm_total, 1)
    buildable_pct = round(100.0 * sum(1 for b in wpm if not (b & 0x08)) / wpm_total, 1)

    tiles_info = []
    tex_counts = Counter(f & 0x0F for f in w3e.flags_and_texs)
    for i, code in enumerate(w3e.ground_tiles):
        lbl, rgb = tile_label_and_rgb(code, i)
        tiles_info.append({
            "index": i,
            "code": code,
            "label": lbl,
            "rgb": list(rgb),
            "vertex_count": int(tex_counts.get(i, 0)),
        })

    # 单位摘要（含出生点与玩家统计）
    spawns = [
        {"player": u.player, "x": round(u.x, 1), "y": round(u.y, 1)}
        for u in units if u.type_id == "sloc"
    ]
    unit_type_counts = Counter(u.type_id for u in units if u.type_id != "sloc")
    unit_samples = [
        {
            "index": i,
            "type_id": u.type_id,
            "name": uname.get(u.type_id, u.name_hint or u.type_id),
            "player": u.player,
            "x": round(u.x, 1),
            "y": round(u.y, 1),
            "z": round(u.z, 1),
            "angle_deg": round(u.angle_deg, 1),
            "scale": round(u.scale, 2),
        }
        for i, u in enumerate(units[:80])
    ]

    doodad_type_counts = Counter(d.type_id for d in doodads)
    doodad_summary = [
        {"type_id": tid, "name": dname.get(tid, tid), "count": cnt}
        for tid, cnt in doodad_type_counts.most_common(30)
    ]

    region_list = [
        {
            "name": r.name,
            "region_id": r.region_id,
            "left": round(r.left, 1),
            "bottom": round(r.bottom, 1),
            "right": round(r.right, 1),
            "top": round(r.top, 1),
            "center_x": round((r.left + r.right) * 0.5, 1),
            "center_y": round((r.bottom + r.top) * 0.5, 1),
        }
        for r in regions
    ]

    # 粗粒度空间字符网格（行从北到南，方便纯文本 AI 直观“看到”高山/水域/陆地格局）
    ascii_map: List[str] = []
    if coarse_grid and coarse_grid >= 4:
        cg = max(4, min(48, int(coarse_grid)))
        for row in range(cg - 1, -1, -1):
            gy = int(round(row * (gh - 1) / max(1, cg - 1)))
            chars = []
            for col in range(cg):
                gx = int(round(col * (gw - 1) / max(1, cg - 1)))
                i = w3e.idx(gx, gy)
                if w3e.has_boundary(gx, gy):
                    chars.append("#")
                elif w3e.has_water(gx, gy):
                    chars.append("~")
                elif w3e.has_ramp(gx, gy):
                    chars.append("/")
                else:
                    ly = w3e.get_layer(gx, gy)
                    if ly >= 4:
                        chars.append("^")
                    elif ly == 3:
                        chars.append("+")
                    elif ly <= 1:
                        chars.append("v")
                    else:
                        chars.append(".")
            ascii_map.append("".join(chars))

    return {
        "map_size": {
            "grid_w": gw,
            "grid_h": gh,
            "playable_cells": f"{gw - 1}x{gh - 1}",
            "tileset": w3e.tileset.decode("ascii", errors="ignore"),
            "world_bounds": {
                "min_x": round(min_x, 1),
                "max_x": round(max_x, 1),
                "min_y": round(min_y, 1),
                "max_y": round(max_y, 1),
            },
        },
        "ground_tiles": tiles_info,
        "cliff_tiles": list(w3e.cliff_tiles),
        "terrain_stats": {
            "height_min": round(float(hs.min()), 1) if len(hs) else 0.0,
            "height_max": round(float(hs.max()), 1) if len(hs) else 0.0,
            "height_avg": round(float(hs.mean()), 1) if len(hs) else 0.0,
            "cliff_layer_distribution": layer_dist,
            "water_vertices": water_cnt,
            "blight_vertices": blight_cnt,
            "boundary_vertices": bound_cnt,
            "walkable_pct": walkable_pct,
            "buildable_pct": buildable_pct,
        },
        "counts": {
            "units": len(units),
            "spawn_points": len(spawns),
            "doodads": len(doodads),
            "regions": len(regions),
        },
        "spawn_points": spawns,
        "unit_types_top20": [
            {"type_id": tid, "name": uname.get(tid, tid), "count": cnt}
            for tid, cnt in unit_type_counts.most_common(20)
        ],
        "unit_samples": unit_samples,
        "doodad_types_top30": doodad_summary,
        "regions": region_list,
        "coarse_ascii_map_legend": ".=平地 +=高地 ^=高山 v=低谷 ~=水域 /=斜坡 #=边界 (上北下南)",
        "coarse_ascii_map": ascii_map,
    }


def audit_pathing(
    w3e: W3eMap,
    units: Sequence[PlacedUnit],
    doodads: Sequence[PlacedDoodad],
    regions: Sequence[MapRegion],
) -> Dict[str, Any]:
    """通行连通性、孤岛与卡死单位审计（基于真实 WPM 32 微格 + 128 格聚合 BFS）。"""
    wpm = w3e.build_wpm_grid(apply_override=True)
    pw, ph = w3e.wpm_w, w3e.wpm_h
    cw, ch = max(1, w3e.grid_w - 1), max(1, w3e.grid_h - 1)

    # 聚合到 128 格连通图（一格内至少 25% 微格可行走即视为通畅）
    walk_cell = np.zeros((ch, cw), dtype=np.bool_)
    wpm_arr = np.frombuffer(wpm, dtype=np.uint8).reshape(ph, pw)
    walk_sub = (wpm_arr & 0x02) == 0
    for cy in range(ch):
        sy0, sy1 = cy * 4, min(ph, (cy + 1) * 4)
        for cx in range(cw):
            sx0, sx1 = cx * 4, min(pw, (cx + 1) * 4)
            if int(walk_sub[sy0:sy1, sx0:sx1].sum()) >= 4:
                walk_cell[cy, cx] = True

    comp_id = np.full((ch, cw), -1, dtype=np.int32)
    comp_sizes: List[int] = []
    cid = 0
    for sy in range(ch):
        for sx in range(cw):
            if not walk_cell[sy, sx] or comp_id[sy, sx] >= 0:
                continue
            q = deque([(sx, sy)])
            comp_id[sy, sx] = cid
            cnt = 0
            while q:
                x, y = q.popleft()
                cnt += 1
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < cw and 0 <= ny < ch and walk_cell[ny, nx] and comp_id[ny, nx] < 0:
                        comp_id[ny, nx] = cid
                        q.append((nx, ny))
            comp_sizes.append(cnt)
            cid += 1

    def _cell_of_world(wx: float, wy: float) -> Tuple[int, int]:
        gx, gy = w3e.world_to_grid(wx, wy)
        return max(0, min(cw - 1, int(gx))), max(0, min(ch - 1, int(gy)))

    stuck_units: List[Dict[str, Any]] = []
    spawn_comps: List[Dict[str, Any]] = []
    for idx, u in enumerate(units):
        cx, cy = _cell_of_world(u.x, u.y)
        comp = int(comp_id[cy, cx])
        if u.type_id == "sloc":
            spawn_comps.append({"player": u.player, "x": round(u.x, 1), "y": round(u.y, 1), "island_id": comp})
        if comp < 0:
            stuck_units.append({
                "index": idx,
                "type_id": u.type_id,
                "player": u.player,
                "x": round(u.x, 1),
                "y": round(u.y, 1),
                "reason": "位于不可行走区域（阻挡/深水/悬崖/边界）",
            })

    spawn_islands = {s["island_id"] for s in spawn_comps if s["island_id"] >= 0}
    spawns_connected = (len(spawn_islands) <= 1) and all(s["island_id"] >= 0 for s in spawn_comps)

    region_audit: List[Dict[str, Any]] = []
    for r in regions:
        cx, cy = _cell_of_world((r.left + r.right) * 0.5, (r.bottom + r.top) * 0.5)
        region_audit.append({
            "name": r.name,
            "island_id": int(comp_id[cy, cx]),
            "walkable_center": bool(comp_id[cy, cx] >= 0),
        })

    # 统计连通岛屿（忽略极小 1~2 格噪点）
    significant_islands = [
        {"island_id": i, "walkable_cells": sz}
        for i, sz in enumerate(comp_sizes) if sz >= 4
    ]
    significant_islands.sort(key=lambda d: -d["walkable_cells"])

    return {
        "total_walkable_cells": int(walk_cell.sum()),
        "total_cells": cw * ch,
        "walkable_ratio_pct": round(100.0 * float(walk_cell.sum()) / max(1, cw * ch), 1),
        "island_count": len(significant_islands),
        "islands_top10": significant_islands[:10],
        "spawns_all_connected": spawns_connected,
        "spawn_points": spawn_comps,
        "stuck_units_count": len(stuck_units),
        "stuck_units_sample": stuck_units[:30],
        "regions": region_audit,
        "doodads_total": len(doodads),
    }


def render_topdown_map_png(
    w3e: W3eMap,
    units: Sequence[PlacedUnit],
    doodads: Sequence[PlacedDoodad],
    regions: Sequence[MapRegion],
    out_path: Path,
    *,
    show_pathing: bool = False,
    show_grid: bool = True,
    show_regions: bool = True,
    size: int = 768,
) -> Path:
    """渲染带坐标网格、地表颜色、水域/悬崖、单位/装饰物/区域与可选通行叠加的高清俯视战略图 PNG。"""
    gw, gh = w3e.grid_w, w3e.grid_h
    rgb = np.zeros((gh, gw, 3), dtype=np.uint8)
    tile_rgbs = [tile_label_and_rgb(code, i)[1] for i, code in enumerate(w3e.ground_tiles)] or [(110, 140, 80)]

    for gy in range(gh):
        row_y = gh - 1 - gy  # 图像上北下南
        for gx in range(gw):
            i = w3e.idx(gx, gy)
            if w3e.has_boundary(gx, gy):
                rgb[row_y, gx] = (20, 22, 28)
                continue
            if w3e.has_water(gx, gy):
                rgb[row_y, gx] = (34, 96, 178)
                continue
            tidx = w3e.get_tex(gx, gy) % len(tile_rgbs)
            r0, g0, b0 = tile_rgbs[tidx]
            ly = w3e.get_layer(gx, gy)
            h_shade = max(0.62, min(1.38, 1.0 + (ly - 2) * 0.14 + (w3e.ground_heights[i] - 8192) / 3600.0))
            if w3e.has_blight(gx, gy):
                r0, g0, b0 = int(r0 * 0.72 + 45), int(g0 * 0.58 + 20), int(b0 * 0.72 + 55)
            rgb[row_y, gx] = (
                max(0, min(255, int(r0 * h_shade))),
                max(0, min(255, int(g0 * h_shade))),
                max(0, min(255, int(b0 * h_shade))),
            )

    img = Image.fromarray(rgb, mode="RGB").resize((size, size), Image.Resampling.BILINEAR)
    draw = ImageDraw.Draw(img, "RGBA")

    if show_pathing:
        wpm = w3e.build_wpm_grid(apply_override=True)
        pw, ph = w3e.wpm_w, w3e.wpm_h
        ov = np.zeros((ph, pw, 4), dtype=np.uint8)
        arr = np.frombuffer(wpm, dtype=np.uint8).reshape(ph, pw)
        # 翻转 Y 轴对齐上北下南
        arr_f = arr[::-1, :]
        unwalk = (arr_f & 0x02) != 0
        unbuild = (~unwalk) & ((arr_f & 0x08) != 0)
        ov[unwalk] = (239, 68, 68, 130)
        ov[unbuild] = (250, 204, 21, 90)
        ov_img = Image.fromarray(ov, mode="RGBA").resize((size, size), Image.Resampling.NEAREST)
        img = Image.alpha_composite(img.convert("RGBA"), ov_img).convert("RGB")
        draw = ImageDraw.Draw(img, "RGBA")

    min_x, min_y = w3e.grid_to_world(0, 0)
    max_x, max_y = w3e.grid_to_world(gw - 1, gh - 1)
    span_x = max(1.0, max_x - min_x)
    span_y = max(1.0, max_y - min_y)

    def _w2px(wx: float, wy: float) -> Tuple[float, float]:
        px = (wx - min_x) / span_x * (size - 1)
        py = (1.0 - (wy - min_y) / span_y) * (size - 1)
        return px, py

    if show_grid:
        for k in range(1, 8):
            pos = int(size * k / 8)
            draw.line([(pos, 0), (pos, size)], fill=(255, 255, 255, 42), width=1)
            draw.line([(0, pos), (size, pos)], fill=(255, 255, 255, 42), width=1)

    if show_regions:
        for r in regions:
            x0, y1 = _w2px(r.left, r.bottom)
            x1, y0 = _w2px(r.right, r.top)
            cr, cg, cb = r.color_rgb
            draw.rectangle([x0, y0, x1, y1], fill=(cr, cg, cb, 45), outline=(cr, cg, cb, 215), width=2)
            draw.text((x0 + 4, y0 + 2), r.name, fill=(255, 255, 255, 235))

    # 绘制装饰物点（抽样保护防止超大图过密）
    d_step = max(1, len(doodads) // 6000)
    for d in doodads[::d_step]:
        px, py = _w2px(d.x, d.y)
        draw.rectangle([px - 1, py - 1, px + 1, py + 1], fill=(34, 197, 94, 195))

    # 绘制单位与出生点
    for u in units:
        px, py = _w2px(u.x, u.y)
        if u.type_id == "sloc":
            draw.ellipse([px - 7, py - 7, px + 7, py + 7], fill=(250, 204, 21, 235), outline=(0, 0, 0, 255), width=2)
            draw.text((px + 8, py - 6), f"P{u.player + 1}", fill=(255, 255, 200, 255))
        else:
            draw.ellipse([px - 3, py - 3, px + 3, py + 3], fill=(56, 189, 248, 230), outline=(15, 23, 42, 220), width=1)

    # 角落标出世界坐标范围，方便多模态 AI 精准换算坐标
    draw.rectangle([4, 4, 265, 24], fill=(15, 23, 42, 190))
    draw.text((10, 8), f"X:[{min_x:.0f}, {max_x:.0f}] Y:[{min_y:.0f}, {max_y:.0f}] ({gw-1}x{gh-1})", fill=(241, 245, 249, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


# ════════════════════════════════════════════════════════════════════════════
# 2. 19 类统一地形 AI 批量操作执行器
# ════════════════════════════════════════════════════════════════════════════

def apply_terrain_ai_ops(
    w3e: W3eMap,
    units: List[PlacedUnit],
    doodads: List[PlacedDoodad],
    regions: List[MapRegion],
    ops: Sequence[Dict[str, Any]],
    *,
    unit_name_map: Optional[Dict[str, str]] = None,
    doodad_meta_map: Optional[Dict[str, Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """按顺序执行一组结构化地形 AI 操作，返回每个子操作的执行摘要与脏标记。"""
    uname = unit_name_map or {}
    dmeta = doodad_meta_map or {}
    terrain_dirty = False
    doodads_dirty = False
    units_dirty = False
    regions_dirty = False
    results: List[Dict[str, Any]] = []

    def _next_unit_cid() -> int:
        return max((u.creation_id for u in units), default=0) + 1

    def _next_dood_cid() -> int:
        return max((d.creation_id for d in doodads), default=0) + 1

    def _sample_z_cb(gx: float, gy: float) -> float:
        return _sample_ground_z(w3e, gx, gy)

    for step_idx, op in enumerate(ops):
        if not isinstance(op, dict):
            results.append({"step": step_idx, "ok": False, "error": "操作项必须是 JSON 对象"})
            continue
        otype = str(op.get("op") or op.get("type") or "").strip().lower()
        try:
            if otype == "sculpt_height":
                mode = str(op.get("mode") or "raise").lower()
                cells = _iter_shape_cells(w3e, op, default_radius=5.0)
                if not cells:
                    results.append({"step": step_idx, "op": otype, "ok": True, "modified_vertices": 0})
                    continue
                if mode == "smooth":
                    iters = max(1, min(10, int(op.get("iterations", 2))))
                    strength = max(0.05, min(1.0, float(op.get("strength", 0.65))))
                    for _ in range(iters):
                        src = list(w3e.ground_heights)
                        for gx, gy, wt in cells:
                            acc = 0.0
                            cnt = 0
                            for dy in (-1, 0, 1):
                                for dx in (-1, 0, 1):
                                    nx, ny = gx + dx, gy + dy
                                    if w3e.in_bounds(nx, ny):
                                        acc += src[w3e.idx(nx, ny)]
                                        cnt += 1
                            if cnt > 0:
                                idx = w3e.idx(gx, gy)
                                avg = acc / cnt
                                w3e.ground_heights[idx] = max(0, min(16383, int(round(src[idx] + (avg - src[idx]) * strength * wt))))
                elif mode == "flatten":
                    if "target_z" in op:
                        tz_raw = int(round(float(op["target_z"]) * 4.0 + 8192.0))
                    else:
                        cgx, cgy = _pt_to_grid(w3e, op)
                        tz_raw = w3e.ground_heights[w3e.idx(max(0, min(w3e.grid_w - 1, int(round(cgx)))), max(0, min(w3e.grid_h - 1, int(round(cgy)))))]
                    strength = max(0.05, min(1.0, float(op.get("strength", 1.0))))
                    for gx, gy, wt in cells:
                        idx = w3e.idx(gx, gy)
                        cur = w3e.ground_heights[idx]
                        w3e.ground_heights[idx] = max(0, min(16383, int(round(cur + (tz_raw - cur) * strength * wt))))
                elif mode == "noise":
                    rng = random.Random(int(op.get("seed", 42)))
                    amp = float(op.get("amplitude", op.get("delta", 90.0))) * 4.0
                    for gx, gy, wt in cells:
                        idx = w3e.idx(gx, gy)
                        # 多频平滑波形叠加微随机，生成自然山地起伏
                        wave = (
                            math.sin(gx * 0.37 + 0.5) * math.cos(gy * 0.31 - 0.3)
                            + 0.5 * math.sin((gx + gy) * 0.63)
                            + rng.uniform(-0.25, 0.25)
                        ) / 1.75
                        w3e.ground_heights[idx] = max(0, min(16383, int(round(w3e.ground_heights[idx] + wave * amp * wt))))
                else:
                    delta_z = float(op.get("delta", 120.0))
                    if mode == "lower":
                        delta_z = -abs(delta_z)
                    delta_raw = delta_z * 4.0
                    for gx, gy, wt in cells:
                        idx = w3e.idx(gx, gy)
                        w3e.ground_heights[idx] = max(0, min(16383, int(round(w3e.ground_heights[idx] + delta_raw * wt))))
                terrain_dirty = True
                results.append({"step": step_idx, "op": otype, "mode": mode, "ok": True, "modified_vertices": len(cells)})

            elif otype == "paint_texture":
                tidx = _resolve_tile_index(w3e, op.get("tile", op.get("tile_index", 0)))
                cells = _iter_shape_cells(w3e, op, default_radius=4.0)
                feather = max(0.0, min(1.0, float(op.get("feather", 0.25))))
                rng = random.Random(int(op.get("seed", 101)))
                mod = 0
                for gx, gy, wt in cells:
                    if feather > 0.0 and wt < feather and rng.random() > (wt / feather):
                        continue
                    w3e.set_tex(gx, gy, tidx, variation=rng.randint(0, 15))
                    mod += 1
                terrain_dirty = True
                results.append({"step": step_idx, "op": otype, "tile": w3e.ground_tiles[tidx], "ok": True, "modified_vertices": mod})

            elif otype == "paint_cliff":
                cells = _iter_shape_cells(w3e, op, default_radius=4.0)
                cliff_tex = op.get("cliff_tex")
                ctex_i = int(cliff_tex) if cliff_tex is not None else None
                has_abs = "layer" in op
                abs_layer = int(op.get("layer", 2))
                delta_l = int(op.get("delta", 1))
                for gx, gy, wt in cells:
                    if wt < 0.25:
                        continue
                    cur = w3e.get_layer(gx, gy)
                    nl = abs_layer if has_abs else (cur + delta_l)
                    w3e.set_layer(gx, gy, max(0, min(14, nl)), cliff_tex=ctex_i)
                w3e.sanitize_cliffs()
                terrain_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "modified_vertices": len(cells)})

            elif otype == "carve_ramp":
                cells = _iter_shape_cells(w3e, op, default_radius=2.0)
                ctex = int(op.get("cliff_tex", 0))
                carved = 0
                for gx, gy, _wt in cells:
                    fp, _msg = w3e.try_carve_ramp_cell(gx, gy, cliff_tex=ctex)
                    if fp:
                        carved += 1
                w3e.sanitize_ramps()
                terrain_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "carved_cells": carved})

            elif otype == "paint_water":
                wmode = str(op.get("mode") or "shallow").lower()
                if wmode not in ("shallow", "deep", "none"):
                    wmode = "shallow"
                cells = _iter_shape_cells(w3e, op, default_radius=4.0)
                for gx, gy, wt in cells:
                    if wt < 0.2:
                        continue
                    w3e.set_water(gx, gy, wmode)
                w3e.sanitize_cliffs()
                terrain_dirty = True
                results.append({"step": step_idx, "op": otype, "mode": wmode, "ok": True, "modified_vertices": len(cells)})

            elif otype == "paint_blight_or_boundary":
                cells = _iter_shape_cells(w3e, op, default_radius=4.0)
                mod = 0
                for gx, gy, wt in cells:
                    if wt < 0.2:
                        continue
                    if "blight" in op:
                        w3e.set_blight(gx, gy, bool(op["blight"]))
                        mod += 1
                    if "boundary" in op:
                        w3e.set_boundary(gx, gy, bool(op["boundary"]))
                        mod += 1
                terrain_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "modified_vertices": mod})

            elif otype == "generate_macro_terrain":
                preset = str(op.get("preset") or "river_valley").lower()
                seed = int(op.get("seed", 2026))
                rng = random.Random(seed)
                gw, gh = w3e.grid_w, w3e.grid_h
                cx_g, cy_g = (gw - 1) * 0.5, (gh - 1) * 0.5
                # 重置平坦基准
                for gy in range(gh):
                    for gx in range(gw):
                        i = w3e.idx(gx, gy)
                        w3e.ground_heights[i] = 8192
                        w3e.set_layer(gx, gy, 2)
                        w3e.set_water(gx, gy, "none")
                        w3e.set_boundary(gx, gy, False)
                        w3e.set_tex(gx, gy, 0, variation=rng.randint(0, 15))
                if preset in ("mountain_ring", "arena_symmetric"):
                    thick = max(3, int(min(gw, gh) * 0.10))
                    grass_idx = _resolve_tile_index(w3e, op.get("inner_tile", 1 if len(w3e.ground_tiles) > 1 else 0))
                    rock_idx = _resolve_tile_index(w3e, op.get("outer_tile", 0))
                    for gy in range(gh):
                        for gx in range(gw):
                            ed = min(gx, gw - 1 - gx, gy, gh - 1 - gy)
                            if ed < thick:
                                w3e.set_layer(gx, gy, 3 if ed >= thick // 2 else 4)
                                w3e.set_tex(gx, gy, rock_idx, variation=rng.randint(0, 15))
                            else:
                                w3e.set_tex(gx, gy, grass_idx, variation=rng.randint(0, 15))
                                if preset == "arena_symmetric":
                                    dist = math.hypot(gx - cx_g, gy - cy_g)
                                    if dist < min(gw, gh) * 0.14:
                                        w3e.set_tex(gx, gy, rock_idx, variation=rng.randint(0, 15))
                                        w3e.ground_heights[w3e.idx(gx, gy)] = 8192 + 240
                elif preset == "river_valley":
                    w_half = max(2.0, min(gw, gh) * 0.06)
                    for gy in range(gh):
                        for gx in range(gw):
                            # 对角蜿蜒河道
                            diag_d = abs((gx - cx_g) + (gy - cy_g) + math.sin(gx * 0.18) * 4.0) / math.sqrt(2.0)
                            if diag_d < w_half:
                                w3e.set_water(gx, gy, "shallow" if diag_d > w_half * 0.55 else "deep")
                            else:
                                # 河岸两侧缓坡丘陵
                                h_add = min(420.0, max(0.0, (diag_d - w_half) * 14.0))
                                h_wave = math.sin(gx * 0.25) * math.cos(gy * 0.25) * 140.0
                                w3e.ground_heights[w3e.idx(gx, gy)] = max(0, min(16383, int(8192 + h_add + h_wave)))
                                if len(w3e.ground_tiles) > 1 and diag_d > w_half + 2.0:
                                    w3e.set_tex(gx, gy, 1, variation=rng.randint(0, 15))
                elif preset == "islands":
                    r_main = min(gw, gh) * 0.26
                    for gy in range(gh):
                        for gx in range(gw):
                            d_c = math.hypot(gx - cx_g, gy - cy_g) + math.sin(gx * 0.3) * 2.5 + math.cos(gy * 0.3) * 2.5
                            if d_c > r_main * 1.15:
                                w3e.set_water(gx, gy, "deep" if d_c > r_main * 1.35 else "shallow")
                            else:
                                w3e.ground_heights[w3e.idx(gx, gy)] = int(8192 + max(0.0, (r_main - d_c) * 18.0))
                                if len(w3e.ground_tiles) > 1:
                                    w3e.set_tex(gx, gy, 1, variation=rng.randint(0, 15))
                elif preset == "four_corners_melee":
                    # 经典 4 角对战对称高地 + 中央开阔地
                    corner_r = min(gw, gh) * 0.22
                    corners = [(corner_r * 0.65, corner_r * 0.65), (gw - 1 - corner_r * 0.65, corner_r * 0.65),
                               (corner_r * 0.65, gh - 1 - corner_r * 0.65), (gw - 1 - corner_r * 0.65, gh - 1 - corner_r * 0.65)]
                    for gy in range(gh):
                        for gx in range(gw):
                            if any(math.hypot(gx - qx, gy - qy) < corner_r for qx, qy in corners):
                                w3e.set_layer(gx, gy, 3)
                            elif len(w3e.ground_tiles) > 1:
                                w3e.set_tex(gx, gy, 1, variation=rng.randint(0, 15))
                w3e.sanitize_cliffs()
                terrain_dirty = True
                results.append({"step": step_idx, "op": otype, "preset": preset, "ok": True})

            elif otype == "place_doodads":
                items = op.get("items") or []
                cid = _next_dood_cid()
                added = 0
                for it in items:
                    did = str(it.get("type_id") or it.get("id") or "LTlt")[:4]
                    wx, wy = _pt_to_world(w3e, it)
                    gx, gy = w3e.world_to_grid(wx, wy)
                    wz = float(it["z"]) if "z" in it else round(_sample_ground_z(w3e, gx, gy), 1)
                    sc = float(it.get("scale", 1.0))
                    doodads.append(
                        PlacedDoodad(
                            type_id=did,
                            variation=max(0, int(it.get("variation", 0))),
                            x=round(wx, 1),
                            y=round(wy, 1),
                            z=round(wz, 1),
                            angle_deg=round(float(it.get("angle_deg", 0.0)) % 360.0, 1),
                            scale_x=round(float(it.get("scale_x", sc)), 2),
                            scale_y=round(float(it.get("scale_y", sc)), 2),
                            scale_z=round(float(it.get("scale_z", sc)), 2),
                            creation_id=cid,
                        )
                    )
                    cid += 1
                    added += 1
                if added:
                    doodads_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "added": added})

            elif otype == "scatter_doodads":
                type_ids = op.get("type_ids") or [op.get("type_id") or "LTlt"]
                type_ids = [str(t)[:4] for t in type_ids if str(t).strip()]
                count = max(1, min(2000, int(op.get("count", 40))))
                min_sp = max(32.0, float(op.get("min_spacing", 130.0)))
                min_sp2 = min_sp * min_sp
                avoid_water = bool(op.get("avoid_water", True))
                avoid_cliff = bool(op.get("avoid_cliff", True))
                only_walkable = bool(op.get("only_walkable", False))
                sc_min = float(op.get("scale_min", 0.85))
                sc_max = float(op.get("scale_max", 1.2))
                rng = random.Random(int(op.get("seed", 42 + step_idx)))

                wpm_arr = np.frombuffer(w3e.build_wpm_grid(apply_override=True), dtype=np.uint8).reshape(w3e.wpm_h, w3e.wpm_w) if only_walkable else None

                shape = str(op.get("shape") or ("rect" if ("min_x" in op or "min_gx" in op) else "circle")).lower()
                inner_r = float(op.get("inner_radius", 0.0))
                if shape == "rect":
                    x0, y0 = _pt_to_world(w3e, op, "min_") if ("min_x" in op or "min_gx" in op) else w3e.grid_to_world(0, 0)
                    x1, y1 = _pt_to_world(w3e, op, "max_") if ("max_x" in op or "max_gx" in op) else w3e.grid_to_world(w3e.grid_w - 1, w3e.grid_h - 1)
                    bx0, bx1, by0, by1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
                else:
                    cx, cy = _pt_to_world(w3e, op)
                    rad_w = _radius_tiles(op, default_tiles=8.0) * 128.0
                    bx0, bx1, by0, by1 = cx - rad_w, cx + rad_w, cy - rad_w, cy + rad_w

                nearby = [(d.x, d.y) for d in doodads if (bx0 - min_sp) <= d.x <= (bx1 + min_sp) and (by0 - min_sp) <= d.y <= (by1 + min_sp)]
                cid = _next_dood_cid()
                added = 0
                max_attempts = count * 12
                for _ in range(max_attempts):
                    if added >= count:
                        break
                    if shape == "rect":
                        wx = rng.uniform(bx0, bx1)
                        wy = rng.uniform(by0, by1)
                    else:
                        a = rng.uniform(0.0, 2.0 * math.pi)
                        r2_lo = inner_r * inner_r
                        r2_hi = rad_w * rad_w
                        r = math.sqrt(rng.uniform(r2_lo, max(r2_lo + 1.0, r2_hi)))
                        wx, wy = cx + math.cos(a) * r, cy + math.sin(a) * r
                    gx, gy = w3e.world_to_grid(wx, wy)
                    ix, iy = int(round(gx)), int(round(gy))
                    if not w3e.in_bounds(ix, iy) or w3e.has_boundary(ix, iy):
                        continue
                    if avoid_water and w3e.has_water(ix, iy):
                        continue
                    if avoid_cliff:
                        l0 = w3e.get_layer(ix, iy)
                        if any(w3e.in_bounds(ix + dx, iy + dy) and w3e.get_layer(ix + dx, iy + dy) != l0 for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                            continue
                    if wpm_arr is not None:
                        px = max(0, min(w3e.wpm_w - 1, int(gx * 4)))
                        py = max(0, min(w3e.wpm_h - 1, int(gy * 4)))
                        if wpm_arr[py, px] & 0x02:
                            continue
                    if any((nx - wx) ** 2 + (ny - wy) ** 2 < min_sp2 for nx, ny in nearby):
                        continue
                    did = rng.choice(type_ids)
                    num_var = max(1, int(float(dmeta.get(did, {}).get("num_var", 1) or 1)))
                    sc = round(rng.uniform(sc_min, sc_max), 2)
                    wz = round(_sample_ground_z(w3e, gx, gy), 1)
                    doodads.append(
                        PlacedDoodad(
                            type_id=did,
                            variation=rng.randint(0, max(0, num_var - 1)),
                            x=round(wx, 1),
                            y=round(wy, 1),
                            z=wz,
                            angle_deg=round(rng.uniform(0.0, 360.0), 1) if bool(op.get("random_angle", True)) else 270.0,
                            scale_x=sc, scale_y=sc, scale_z=sc,
                            creation_id=cid,
                        )
                    )
                    nearby.append((wx, wy))
                    cid += 1
                    added += 1
                if added:
                    doodads_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "added": added})

            elif otype == "place_doodads_along_path":
                raw_pts = op.get("points") or []
                wpts: List[Tuple[float, float]] = []
                for pt in raw_pts:
                    if isinstance(pt, dict):
                        wpts.append(_pt_to_world(w3e, pt))
                    elif isinstance(pt, (list, tuple)) and len(pt) >= 2:
                        wpts.append((float(pt[0]), float(pt[1])))
                did = str(op.get("type_id") or "LTlt")[:4]
                spacing = max(48.0, float(op.get("spacing", 220.0)))
                side_offset = float(op.get("side_offset", 0.0))
                both_sides = bool(op.get("both_sides", False))
                sc = float(op.get("scale", 1.0))
                rng = random.Random(int(op.get("seed", 77 + step_idx)))
                cid = _next_dood_cid()
                added = 0
                for i in range(len(wpts) - 1):
                    x0, y0 = wpts[i]
                    x1, y1 = wpts[i + 1]
                    seg_len = math.hypot(x1 - x0, y1 - y0)
                    if seg_len < 1.0:
                        continue
                    ux, uy = (x1 - x0) / seg_len, (y1 - y0) / seg_len
                    nx, ny = -uy, ux
                    ang_base = math.degrees(math.atan2(uy, ux)) % 360.0
                    steps_n = max(1, int(seg_len // spacing))
                    sides = (-1.0, 1.0) if (both_sides and abs(side_offset) > 1.0) else (1.0,)
                    for s_i in range(steps_n + 1):
                        t = s_i / max(1, steps_n)
                        bx, by = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                        for sgn in sides:
                            wx = bx + nx * side_offset * sgn
                            wy = by + ny * side_offset * sgn
                            gx, gy = w3e.world_to_grid(wx, wy)
                            if not w3e.in_bounds(int(round(gx)), int(round(gy))):
                                continue
                            doodads.append(
                                PlacedDoodad(
                                    type_id=did,
                                    variation=rng.randint(0, max(0, int(float(dmeta.get(did, {}).get("num_var", 1) or 1)) - 1)),
                                    x=round(wx, 1),
                                    y=round(wy, 1),
                                    z=round(_sample_ground_z(w3e, gx, gy), 1),
                                    angle_deg=round(rng.uniform(0.0, 360.0), 1) if bool(op.get("random_angle", False)) else round(ang_base, 1),
                                    scale_x=sc, scale_y=sc, scale_z=sc,
                                    creation_id=cid,
                                )
                            )
                            cid += 1
                            added += 1
                if added:
                    doodads_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "added": added})

            elif otype == "place_scene_preset":
                pname = str(op.get("preset") or "camp_campfire").lower()
                tpl = SCENE_PRESETS.get(pname)
                if not tpl:
                    results.append({"step": step_idx, "op": otype, "ok": False, "error": f"未知预设: {pname}，可选: {list(SCENE_PRESETS.keys())}"})
                    continue
                cx, cy = _pt_to_world(w3e, op)
                rot = math.radians(float(op.get("angle_deg", 0.0)))
                ca, sa = math.cos(rot), math.sin(rot)
                g_sc = max(0.3, min(3.0, float(op.get("scale", 1.0))))
                cid = _next_dood_cid()
                for rx, ry, did, ang, sc, var in tpl:
                    wx = cx + (rx * ca - ry * sa) * g_sc
                    wy = cy + (rx * sa + ry * ca) * g_sc
                    gx, gy = w3e.world_to_grid(wx, wy)
                    doodads.append(
                        PlacedDoodad(
                            type_id=did,
                            variation=var,
                            x=round(wx, 1),
                            y=round(wy, 1),
                            z=round(_sample_ground_z(w3e, gx, gy), 1),
                            angle_deg=round((ang + math.degrees(rot)) % 360.0, 1),
                            scale_x=round(sc * g_sc, 2),
                            scale_y=round(sc * g_sc, 2),
                            scale_z=round(sc * g_sc, 2),
                            creation_id=cid,
                        )
                    )
                    cid += 1
                doodads_dirty = True
                results.append({"step": step_idx, "op": otype, "preset": pname, "ok": True, "added": len(tpl)})

            elif otype == "clear_doodads":
                filter_ids = {str(x)[:4] for x in (op.get("type_ids") or [])}
                before = len(doodads)
                if bool(op.get("all", False)):
                    doodads[:] = [d for d in doodads if (filter_ids and d.type_id not in filter_ids)]
                elif "min_x" in op or "min_gx" in op:
                    x0, y0 = _pt_to_world(w3e, op, "min_")
                    x1, y1 = _pt_to_world(w3e, op, "max_")
                    rx0, rx1, ry0, ry1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
                    doodads[:] = [
                        d for d in doodads
                        if not (rx0 <= d.x <= rx1 and ry0 <= d.y <= ry1 and (not filter_ids or d.type_id in filter_ids))
                    ]
                else:
                    cx, cy = _pt_to_world(w3e, op)
                    r2 = (_radius_tiles(op, default_tiles=4.0) * 128.0) ** 2
                    doodads[:] = [
                        d for d in doodads
                        if not (((d.x - cx) ** 2 + (d.y - cy) ** 2 <= r2) and (not filter_ids or d.type_id in filter_ids))
                    ]
                removed = before - len(doodads)
                if removed:
                    doodads_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "removed": removed})

            elif otype == "mirror_scene":
                mode = str(op.get("mode") or "rot_180").lower()
                include_terrain = bool(op.get("include_terrain", False))
                include_units = bool(op.get("include_units", True))
                include_doodads = bool(op.get("include_doodads", True))
                min_x, min_y = w3e.grid_to_world(0, 0)
                max_x, max_y = w3e.grid_to_world(w3e.grid_w - 1, w3e.grid_h - 1)
                pivot = ((min_x + max_x) * 0.5, (min_y + max_y) * 0.5)

                if include_terrain:
                    gw, gh = w3e.grid_w, w3e.grid_h
                    for gy in range(gh):
                        for gx in range(gw):
                            if mode == "mirror_x" and gx >= gw // 2:
                                continue
                            if mode == "mirror_y" and gy >= gh // 2:
                                continue
                            if mode == "rot_180" and (gy > gh // 2 or (gy == gh // 2 and gx >= gw // 2)):
                                continue
                            if mode == "quad" and (gx >= gw // 2 or gy >= gh // 2):
                                continue
                            src_i = w3e.idx(gx, gy)
                            targets = []
                            if mode in ("mirror_x", "quad"):
                                targets.append((gw - 1 - gx, gy))
                            if mode in ("mirror_y", "quad"):
                                targets.append((gx, gh - 1 - gy))
                            if mode in ("rot_180", "quad"):
                                targets.append((gw - 1 - gx, gh - 1 - gy))
                            for tx, ty in targets:
                                ti = w3e.idx(tx, ty)
                                w3e.ground_heights[ti] = w3e.ground_heights[src_i]
                                w3e.water_raws[ti] = w3e.water_raws[src_i]
                                w3e.flags_and_texs[ti] = w3e.flags_and_texs[src_i]
                                w3e.details[ti] = w3e.details[src_i]
                                w3e.cliff_and_layers[ti] = w3e.cliff_and_layers[src_i]
                    w3e.sanitize_cliffs()
                    terrain_dirty = True

                src_u = list(units) if include_units else []
                src_d = list(doodads) if include_doodads else []
                cmode_map = {"mirror_x": "x", "mirror_y": "y", "rot_180": "180", "quad": "quad"}
                new_u, new_d = _tr_mirror_clone(
                    src_u, src_d, cmode_map.get(mode, "180"),
                    _next_unit_cid(), _next_dood_cid(), w3e, _sample_z_cb, pivot=pivot,
                )
                if new_u:
                    units.extend(new_u)
                    units_dirty = True
                if new_d:
                    doodads.extend(new_d)
                    doodads_dirty = True
                results.append({"step": step_idx, "op": otype, "mode": mode, "ok": True, "cloned_units": len(new_u), "cloned_doodads": len(new_d)})

            elif otype == "place_units":
                cid = _next_unit_cid()
                added = 0
                if op.get("formation"):
                    # 按阵型批量摆单位（grid / ring / line）
                    fmode = str(op.get("formation")).lower()
                    uid = str(op.get("type_id") or "hfoo")[:4]
                    cnt = max(1, min(200, int(op.get("count", 6))))
                    player = max(0, min(15, int(op.get("player", 0))))
                    spacing = max(48.0, float(op.get("spacing", 128.0)))
                    cx, cy = _pt_to_world(w3e, op)
                    ang = float(op.get("angle_deg", 270.0))
                    sc = float(op.get("scale", 1.0))
                    created: List[PlacedUnit] = []
                    for _ in range(cnt):
                        u = PlacedUnit(
                            type_id=uid, x=cx, y=cy, z=0.0,
                            angle_deg=ang, scale=sc, player=player,
                            creation_id=cid, name_hint=uname.get(uid, uid),
                        )
                        created.append(u)
                        cid += 1
                    if fmode in ("grid", "ring"):
                        _tr_formation(created, fmode, spacing, w3e, _sample_z_cb)
                    else:
                        half = (cnt - 1) * 0.5
                        for k_i, u in enumerate(created):
                            u.x = round(cx + (k_i - half) * spacing, 1)
                            u.y = round(cy, 1)
                            gx, gy = w3e.world_to_grid(u.x, u.y)
                            u.z = round(_sample_ground_z(w3e, gx, gy), 1)
                    units.extend(created)
                    added = len(created)
                else:
                    for it in (op.get("items") or []):
                        uid = str(it.get("type_id") or it.get("id") or "hfoo")[:4]
                        wx, wy = _pt_to_world(w3e, it)
                        gx, gy = w3e.world_to_grid(wx, wy)
                        wz = float(it["z"]) if "z" in it else round(_sample_ground_z(w3e, gx, gy), 1)
                        units.append(
                            PlacedUnit(
                                type_id=uid,
                                x=round(wx, 1),
                                y=round(wy, 1),
                                z=round(wz, 1),
                                angle_deg=round(float(it.get("angle_deg", 270.0)) % 360.0, 1),
                                scale=round(float(it.get("scale", 1.0)), 2),
                                player=max(0, min(15, int(it.get("player", 0)))),
                                creation_id=cid,
                                name_hint=uname.get(uid, uid),
                            )
                        )
                        cid += 1
                        added += 1
                if added:
                    units_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "added": added})

            elif otype == "clear_units":
                filter_ids = {str(x)[:4] for x in (op.get("type_ids") or [])}
                filter_players = {int(p) for p in (op.get("players") or [])}
                keep_spawns = bool(op.get("keep_spawns", True))
                before = len(units)

                def _match_u(u: PlacedUnit) -> bool:
                    if keep_spawns and u.type_id == "sloc":
                        return False
                    if filter_ids and u.type_id not in filter_ids:
                        return False
                    if filter_players and u.player not in filter_players:
                        return False
                    return True

                if bool(op.get("all", False)):
                    units[:] = [u for u in units if not _match_u(u)]
                elif "min_x" in op or "min_gx" in op:
                    x0, y0 = _pt_to_world(w3e, op, "min_")
                    x1, y1 = _pt_to_world(w3e, op, "max_")
                    rx0, rx1, ry0, ry1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
                    units[:] = [u for u in units if not (rx0 <= u.x <= rx1 and ry0 <= u.y <= ry1 and _match_u(u))]
                else:
                    cx, cy = _pt_to_world(w3e, op)
                    r2 = (_radius_tiles(op, default_tiles=4.0) * 128.0) ** 2
                    units[:] = [u for u in units if not (((u.x - cx) ** 2 + (u.y - cy) ** 2 <= r2) and _match_u(u))]
                removed = before - len(units)
                if removed:
                    units_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "removed": removed})

            elif otype == "upsert_regions":
                items = op.get("items") or ([op] if "name" in op else [])
                by_name = {r.name: r for r in regions}
                next_rid = max((r.region_id for r in regions), default=-1) + 1
                pal = [(128, 128, 255), (56, 189, 248), (52, 211, 153), (251, 191, 36), (244, 114, 182)]
                upserted = 0
                for it in items:
                    rname = str(it.get("name") or f"Region_{next_rid:03d}").strip()
                    if "left" in it and "right" in it:
                        x0, y0, x1, y1 = float(it["left"]), float(it.get("bottom", 0.0)), float(it["right"]), float(it.get("top", 0.0))
                    elif "min_x" in it and "max_x" in it:
                        x0, y0, x1, y1 = float(it["min_x"]), float(it["min_y"]), float(it["max_x"]), float(it["max_y"])
                    else:
                        cx, cy = _pt_to_world(w3e, it)
                        hw = float(it.get("width", 512.0)) * 0.5
                        hh = float(it.get("height", 512.0)) * 0.5
                        x0, y0, x1, y1 = cx - hw, cy - hh, cx + hw, cy + hh
                    rx0, rx1, ry0, ry1 = round(min(x0, x1), 1), round(max(x0, x1), 1), round(min(y0, y1), 1), round(max(y0, y1), 1)
                    col = it.get("color_rgb")
                    col_t = None
                    if isinstance(col, (list, tuple)) and len(col) == 3:
                        col_t = (int(col[0]), int(col[1]), int(col[2]))
                    elif isinstance(it.get("color"), str) and len(it["color"].lstrip("#")) == 6:
                        hx = it["color"].lstrip("#")
                        col_t = (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))
                    if rname in by_name:
                        r = by_name[rname]
                        r.left, r.bottom, r.right, r.top = rx0, ry0, rx1, ry1
                        if col_t:
                            r.color_rgb = col_t
                    else:
                        nr = MapRegion(
                            name=rname, left=rx0, bottom=ry0, right=rx1, top=ry1,
                            region_id=next_rid,
                            weather_id=str(it.get("weather_id", "")),
                            ambient_sound=str(it.get("ambient_sound", "")),
                            color_rgb=col_t or pal[next_rid % len(pal)],
                        )
                        regions.append(nr)
                        by_name[rname] = nr
                        next_rid += 1
                    upserted += 1
                if upserted:
                    regions_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "upserted": upserted})

            elif otype == "delete_regions":
                names = set(str(n) for n in (op.get("names") or []))
                before = len(regions)
                if bool(op.get("all", False)):
                    regions.clear()
                else:
                    regions[:] = [r for r in regions if r.name not in names]
                removed = before - len(regions)
                if removed:
                    regions_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "removed": removed})

            elif otype == "paint_wpm_pathing":
                flag = _parse_wpm_flag(op.get("flag", op.get("mode", "block_all")))
                cells = _iter_shape_cells(w3e, op, default_radius=2.0)
                wpm_mod = 0
                for gx, gy, wt in cells:
                    if wt < 0.15:
                        continue
                    for sy in range(4):
                        for sx in range(4):
                            if w3e.set_wpm_override(gx * 4 + sx, gy * 4 + sy, flag):
                                wpm_mod += 1
                terrain_dirty = True
                results.append({"step": step_idx, "op": otype, "flag": hex(flag), "ok": True, "modified_wpm_cells": wpm_mod})

            elif otype == "auto_fix_pathing":
                # 清除出生点/单位脚下卡死的 WPM 阻挡，并可选打通两个坐标或全部出生点之间的通道
                fixed_cells = 0
                fix_rad = max(1, int(op.get("radius_wpm", 4)))
                points_to_clear: List[Tuple[float, float]] = [(u.x, u.y) for u in units]
                for wx, wy in points_to_clear:
                    gx, gy = w3e.world_to_grid(wx, wy)
                    px0, py0 = int(round(gx * 4)), int(round(gy * 4))
                    for dy in range(-fix_rad, fix_rad + 1):
                        for dx in range(-fix_rad, fix_rad + 1):
                            if dx * dx + dy * dy <= fix_rad * fix_rad:
                                if w3e.set_wpm_override(px0 + dx, py0 + dy, 0x00):
                                    fixed_cells += 1
                if bool(op.get("connect_spawns", False)):
                    spawns = [(u.x, u.y) for u in units if u.type_id == "sloc"]
                    for i in range(len(spawns) - 1):
                        x0, y0 = spawns[i]
                        x1, y1 = spawns[i + 1]
                        steps = max(8, int(math.hypot(x1 - x0, y1 - y0) / 64.0))
                        for k_i in range(steps + 1):
                            t = k_i / steps
                            gx, gy = w3e.world_to_grid(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
                            px0, py0 = int(round(gx * 4)), int(round(gy * 4))
                            for dy in range(-2, 3):
                                for dx in range(-2, 3):
                                    if w3e.set_wpm_override(px0 + dx, py0 + dy, 0x00):
                                        fixed_cells += 1
                terrain_dirty = True
                results.append({"step": step_idx, "op": otype, "ok": True, "cleared_wpm_cells": fixed_cells})

            else:
                results.append({"step": step_idx, "op": otype, "ok": False, "error": f"未知地形指令: {otype}"})
        except Exception as exc:
            results.append({"step": step_idx, "op": otype, "ok": False, "error": str(exc)})

    return {
        "ok": all(r.get("ok", False) for r in results),
        "applied_count": len(results),
        "dirty": {
            "terrain": terrain_dirty,
            "doodads": doodads_dirty,
            "units": units_dirty,
            "regions": regions_dirty,
        },
        "results": results,
    }
