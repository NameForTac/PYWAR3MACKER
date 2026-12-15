# -*- coding: utf-8 -*-
"""
war3py_studio/ai_terrain/compiler.py — 声明式 AI 地形编译器、连通性质检评分器、多图层战略预览与安全回滚引擎

将高层语义 `*.terrain.json` 编译为完整魔兽 3 1.27a 数据：
- W3eMap（高度、悬崖层、自动斜坡 Ramp、水面、地表纹理、枯萎、WPM 通行覆盖）
- PlacedDoodad 列表（防穿模泊松圆盘间距 + 道路/基地净空 + 沿途布景 + 预设群落）
- PlacedUnit 列表（出生点与单位组）
- MapRegion 列表（自动同步语义分区为 war3map.w3r 触发区域）
"""
from __future__ import annotations

import copy
import datetime
import io
import json
import math
import random
import shutil
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
from PIL import Image, ImageDraw

from ..terrain_editor.ai_ops import SCENE_PRESETS

# 扩展魔兽 1.27a 精品场景群落预设：(rel_x, rel_y, type_id, angle_deg, scale, variation)
EXTRA_SCENE_PRESETS: Dict[str, List[Tuple[float, float, str, float, float, int]]] = {
    "town_square": [
        (0.0, 0.0, "AOgs", 270.0, 1.25, 0),
        (-220.0, 220.0, "AObr", 0.0, 1.1, 0),
        (220.0, 220.0, "AObr", 0.0, 1.1, 0),
        (-220.0, -220.0, "AObr", 0.0, 1.1, 0),
        (220.0, -220.0, "AObr", 0.0, 1.1, 0),
        (-260.0, 0.0, "LOob", 0.0, 1.05, 0),
        (260.0, 0.0, "LOob", 180.0, 1.05, 0),
        (0.0, 260.0, "AOks", 270.0, 1.0, 0),
    ],
    "boss_throne": [
        (0.0, 40.0, "AObo", 270.0, 1.45, 0),
        (-240.0, 120.0, "LOob", 315.0, 1.25, 0),
        (240.0, 120.0, "LOob", 225.0, 1.25, 0),
        (-280.0, -90.0, "AObr", 0.0, 1.2, 0),
        (280.0, -90.0, "AObr", 0.0, 1.2, 0),
        (-160.0, -210.0, "AObr", 0.0, 1.1, 0),
        (160.0, -210.0, "AObr", 0.0, 1.1, 0),
        (-340.0, 180.0, "LRrk", 20.0, 1.35, 0),
        (340.0, 180.0, "LRrk", 160.0, 1.35, 1),
        (0.0, 280.0, "LRrk", 90.0, 1.4, 2),
    ],
    "watchtower_outpost": [
        (-150.0, 110.0, "LObr", 0.0, 1.1, 0),
        (150.0, 110.0, "LObr", 0.0, 1.1, 0),
        (-210.0, -40.0, "LTcr", 15.0, 1.05, 0),
        (-140.0, -80.0, "LTbr", 80.0, 1.0, 0),
        (200.0, -50.0, "LTcr", 145.0, 1.05, 1),
        (140.0, -95.0, "LOlg", 40.0, 1.0, 0),
        (-270.0, 40.0, "LRrk", 25.0, 1.15, 0),
        (270.0, 40.0, "LRrk", 195.0, 1.15, 1),
    ],
    "crystal_shrine": [
        (0.0, 0.0, "AOgs", 270.0, 1.3, 0),
        (-170.0, 170.0, "AOks", 315.0, 1.05, 0),
        (170.0, 170.0, "AOks", 225.0, 1.05, 0),
        (-170.0, -170.0, "AOks", 45.0, 1.05, 0),
        (170.0, -170.0, "AOks", 135.0, 1.05, 0),
        (0.0, -210.0, "AObr", 0.0, 1.05, 0),
        (0.0, 210.0, "AObr", 0.0, 1.05, 0),
    ],
    "mine_camp": [
        (0.0, 160.0, "LRrk", 40.0, 1.45, 0),
        (-140.0, 130.0, "LRrk", 120.0, 1.25, 1),
        (150.0, 120.0, "LRrk", 210.0, 1.3, 2),
        (-90.0, -40.0, "LTcr", 20.0, 1.05, 0),
        (85.0, -60.0, "LTbr", 110.0, 1.05, 0),
        (0.0, -120.0, "LObr", 0.0, 1.1, 0),
        (-180.0, -100.0, "LOlg", 65.0, 1.0, 0),
    ],
    "graveyard_crypt": [
        (0.0, 0.0, "AObo", 270.0, 1.2, 0),
        (-180.0, 90.0, "LOob", 0.0, 0.95, 0),
        (180.0, 90.0, "LOob", 0.0, 0.95, 0),
        (-180.0, -90.0, "LOob", 0.0, 0.95, 0),
        (180.0, -90.0, "LOob", 0.0, 0.95, 0),
        (-250.0, 0.0, "DTsh", 40.0, 1.1, 0),
        (250.0, 0.0, "DTsh", 210.0, 1.1, 1),
        (0.0, -190.0, "LObr", 0.0, 1.0, 0),
    ],
    "ancient_stonehenge": [
        (0.0, 0.0, "AObr", 0.0, 1.25, 0),
        (220.0, 0.0, "LOob", 180.0, 1.15, 0),
        (-220.0, 0.0, "LOob", 0.0, 1.15, 0),
        (0.0, 220.0, "LOob", 270.0, 1.15, 0),
        (0.0, -220.0, "LOob", 90.0, 1.15, 0),
        (156.0, 156.0, "AOks", 225.0, 1.05, 0),
        (-156.0, 156.0, "AOks", 315.0, 1.05, 0),
        (156.0, -156.0, "AOks", 135.0, 1.05, 0),
        (-156.0, -156.0, "AOks", 45.0, 1.05, 0),
    ],
    "bridge_tollgate": [
        (-220.0, 0.0, "LOob", 0.0, 1.15, 0),
        (220.0, 0.0, "LOob", 180.0, 1.15, 0),
        (-200.0, 120.0, "AObr", 0.0, 1.1, 0),
        (200.0, 120.0, "AObr", 0.0, 1.1, 0),
        (-200.0, -120.0, "LTcr", 20.0, 1.0, 0),
        (200.0, -120.0, "LTbr", 150.0, 1.0, 0),
    ],
}
ALL_SCENE_PRESETS: Dict[str, List[Tuple[float, float, str, float, float, int]]] = {
    **SCENE_PRESETS,
    **EXTRA_SCENE_PRESETS,
}
from ..terrain_editor.store import (
    MapRegion,
    PlacedDoodad,
    PlacedUnit,
    W3eMap,
    export_placed_units_json,
    export_regions_json,
    load_doodads_doo,
    load_units_doo,
    load_w3e,
    load_w3r,
    save_doodads_doo,
    save_units_doo,
    save_w3e,
    save_w3r,
    sync_war3map_j_units,
    tile_label_and_rgb,
)
from .schema import (
    BIOME_THEMES,
    ZONE_ROLE_META,
    make_corridor,
    make_landmark,
    make_zone,
    normalize_terrain_design,
    sanitize_design_id,
)


@dataclass
class QualityIssue:
    level: str  # "error" | "warning" | "info"
    message: str
    target_id: str = ""


@dataclass
class TerrainQualityReport:
    score: int
    grade: str
    subscores: Dict[str, int]
    issues: List[QualityIssue] = field(default_factory=list)
    stats: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "score": self.score,
            "grade": self.grade,
            "subscores": dict(self.subscores),
            "issues": [{"level": i.level, "message": i.message, "target_id": i.target_id} for i in self.issues],
            "stats": dict(self.stats),
        }


@dataclass
class CompiledTerrainResult:
    doc: Dict[str, Any]
    w3e: W3eMap
    doodads: List[PlacedDoodad]
    units: List[PlacedUnit]
    regions: List[MapRegion]
    report: TerrainQualityReport
    expanded_zones: List[Dict[str, Any]]
    expanded_corridors: List[Dict[str, Any]]


# ---------------------------------------------------------------------------
# 工具函数：确定性噪声、对称展开、空白底图构造与纹理槽映射
# ---------------------------------------------------------------------------

def create_blank_w3e(grid_cells: int = 64, theme_key: str = "lordaeron_meadow") -> W3eMap:
    """在项目尚未解包 Lni 地图时，构造标准内存 War3 1.27a W3eMap 供即时预览与离线测试。"""
    cells = max(32, min(256, int(grid_cells)))
    gw = cells + 1
    gh = cells + 1
    n = gw * gh
    theme = BIOME_THEMES.get(theme_key, BIOME_THEMES["lordaeron_meadow"])
    tileset_b = str(theme.get("tileset_char") or "L").encode("ascii", errors="ignore")[:1] or b"L"
    # 精选 6 张地表纹理覆盖本生态全部角色
    pref = theme["preferred_tiles"]
    ground_tiles: List[str] = []
    for role_k in ("base", "accent", "road", "plaza", "cliff_floor", "water_bed"):
        for code in pref.get(role_k, ()):
            if code not in ground_tiles:
                ground_tiles.append(code)
                break
    for fallback in ("Lgrs", "Ldrt", "Ldro", "Lrok", "Lgrd", "Ysqd"):
        if len(ground_tiles) >= 6:
            break
        if fallback not in ground_tiles:
            ground_tiles.append(fallback)
    half_w = cells * 128.0 * 0.5
    return W3eMap(
        version=11,
        tileset=tileset_b,
        custom_tileset=1,
        ground_tiles=ground_tiles[:16],
        cliff_tiles=["CLdi", "CLgr"],
        grid_w=gw,
        grid_h=gh,
        center_x=-half_w,
        center_y=-half_w,
        ground_heights=[8192] * n,
        water_raws=[8192] * n,
        flags_and_texs=[0] * n,
        details=[0] * n,
        cliff_and_layers=[(0 << 4) | 2] * n,
    )


def _hash2d(ix: int, iy: int, seed: int) -> float:
    h = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFF) / 65535.0


def _value_noise(x: float, y: float, seed: int) -> float:
    x0 = math.floor(x)
    y0 = math.floor(y)
    fx = x - x0
    fy = y - y0
    sx = fx * fx * (3.0 - 2.0 * fx)
    sy = fy * fy * (3.0 - 2.0 * fy)
    v00 = _hash2d(x0, y0, seed)
    v10 = _hash2d(x0 + 1, y0, seed)
    v01 = _hash2d(x0, y0 + 1, seed)
    v11 = _hash2d(x0 + 1, y0 + 1, seed)
    return (v00 * (1.0 - sx) + v10 * sx) * (1.0 - sy) + (v01 * (1.0 - sx) + v11 * sx) * sy


def _fbm(x: float, y: float, seed: int, octaves: int = 3) -> float:
    val = 0.0
    amp = 0.5
    freq = 1.0
    norm = 0.0
    for oc in range(octaves):
        val += amp * _value_noise(x * freq, y * freq, seed + oc * 97)
        norm += amp
        amp *= 0.5
        freq *= 2.0
    return val / max(1e-6, norm)


def _hash2d_np(ix: np.ndarray, iy: np.ndarray, seed: int) -> np.ndarray:
    """矢量化 2D 确定性哈希，与 _hash2d 同构，返回 [0, 1] float32 数组。"""
    ux = ix.astype(np.uint64)
    uy = iy.astype(np.uint64)
    us = np.uint64(seed & 0xFFFFFFFF)
    h = (ux * np.uint64(374761393) + uy * np.uint64(668265263) + us * np.uint64(1442695041)) & np.uint64(0xFFFFFFFF)
    h = ((h ^ (h >> np.uint64(13))) * np.uint64(1274126177)) & np.uint64(0xFFFFFFFF)
    h = (h ^ (h >> np.uint64(16))) & np.uint64(0xFFFF)
    return h.astype(np.float32) * (1.0 / 65535.0)


def _value_noise_np(x: np.ndarray, y: np.ndarray, seed: int) -> np.ndarray:
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx = (x - x0).astype(np.float32)
    fy = (y - y0).astype(np.float32)
    sx = fx * fx * (3.0 - 2.0 * fx)
    sy = fy * fy * (3.0 - 2.0 * fy)
    v00 = _hash2d_np(x0, y0, seed)
    v10 = _hash2d_np(x0 + 1, y0, seed)
    v01 = _hash2d_np(x0, y0 + 1, seed)
    v11 = _hash2d_np(x0 + 1, y0 + 1, seed)
    return (v00 * (1.0 - sx) + v10 * sx) * (1.0 - sy) + (v01 * (1.0 - sx) + v11 * sx) * sy


def _fbm_np(x: np.ndarray, y: np.ndarray, seed: int, octaves: int = 3) -> np.ndarray:
    val = np.zeros_like(x, dtype=np.float32)
    amp = 0.5
    freq = 1.0
    norm = 0.0
    for oc in range(octaves):
        val += amp * _value_noise_np(x * freq, y * freq, seed + oc * 97)
        norm += amp
        amp *= 0.5
        freq *= 2.0
    return val / max(1e-6, norm)


def _ridged_fbm_np(x: np.ndarray, y: np.ndarray, seed: int, octaves: int = 3) -> np.ndarray:
    """脊线多频噪声 (Ridged Multifractal)：生成具有棱角与山脊线的自然山体。"""
    val = np.zeros_like(x, dtype=np.float32)
    amp = 0.5
    freq = 1.0
    norm = 0.0
    for oc in range(octaves):
        n = _value_noise_np(x * freq, y * freq, seed + oc * 137)
        ridge = 1.0 - np.abs(n * 2.0 - 1.0)
        val += amp * (ridge * ridge)
        norm += amp
        amp *= 0.5
        freq *= 2.05
    return val / max(1e-6, norm)


def _domain_warped_fbm_np(x: np.ndarray, y: np.ndarray, seed: int, warp_strength: float = 0.85) -> np.ndarray:
    """域扭曲 FBM（Domain Warping）：模拟真实风蚀与冲积丘陵的流动感。"""
    wx = (_fbm_np(x + 3.1, y + 1.7, seed + 311, 2) - 0.5) * warp_strength
    wy = (_fbm_np(x + 7.4, y + 5.2, seed + 619, 2) - 0.5) * warp_strength
    return _fbm_np(x + wx, y + wy, seed, 3)


def _symmetry_transforms(sym: str) -> List[Tuple[str, Any]]:
    if sym == "mirror_x":
        return [("", lambda x, y: (x, y)), ("__sym1", lambda x, y: (1.0 - x, y))]
    if sym == "mirror_y":
        return [("", lambda x, y: (x, y)), ("__sym1", lambda x, y: (x, 1.0 - y))]
    if sym == "diagonal":
        return [("", lambda x, y: (x, y)), ("__sym1", lambda x, y: (1.0 - x, 1.0 - y))]
    if sym == "quad":
        return [
            ("", lambda x, y: (x, y)),
            ("__sym1", lambda x, y: (1.0 - x, y)),
            ("__sym2", lambda x, y: (x, 1.0 - y)),
            ("__sym3", lambda x, y: (1.0 - x, 1.0 - y)),
        ]
    return [("", lambda x, y: (x, y))]


def _mirror_angle(angle_deg: float, sym: str, idx_s: int) -> float:
    """根据对称规则与分身序号准确反射魔兽3角度（0°=+X, 90°=+Y, 180°=-X, 270°=-Y）。"""
    a = float(angle_deg) % 360.0
    if idx_s == 0 or sym == "none":
        return round(a, 1)
    if sym == "mirror_x":
        return round((180.0 - a) % 360.0, 1)
    if sym == "mirror_y":
        return round((360.0 - a) % 360.0, 1)
    if sym == "diagonal":
        return round((a + 180.0) % 360.0, 1)
    if sym == "quad":
        if idx_s == 1:
            return round((180.0 - a) % 360.0, 1)
        if idx_s == 2:
            return round((360.0 - a) % 360.0, 1)
        return round((a + 180.0) % 360.0, 1)
    return round(a, 1)


def expand_symmetric_design(doc: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """按文档 symmetry 规则将分区、通道与地标自动展开为完整实体清单。"""
    sym = str(doc.get("symmetry") or "none")
    xforms = _symmetry_transforms(sym)

    zones_out: List[Dict[str, Any]] = []
    for z in doc.get("zones") or []:
        use_xf = xforms if (z.get("symmetric", True) and len(xforms) > 1) else xforms[:1]
        seen_pts: List[Tuple[float, float]] = []
        for idx_s, (suf, fn) in enumerate(use_xf):
            nx, ny = fn(float(z["x"]), float(z["y"]))
            if idx_s > 0 and any(math.hypot(nx - px, ny - py) < 0.03 for px, py in seen_pts):
                continue
            seen_pts.append((nx, ny))
            zc = copy.deepcopy(z)
            zc["id"] = f"{z['id']}{suf}"
            zc["name"] = z["name"] if not suf else f"{z['name']} ({idx_s + 1})"
            zc["x"], zc["y"] = round(nx, 4), round(ny, 4)
            if zc.get("preset_angle_deg") is not None:
                zc["preset_angle_deg"] = _mirror_angle(float(zc["preset_angle_deg"]), sym, idx_s)
            if isinstance(zc.get("units"), list):
                for us in zc["units"]:
                    if isinstance(us, dict) and "angle_deg" in us:
                        us["angle_deg"] = _mirror_angle(float(us["angle_deg"]), sym, idx_s)
            if zc.get("shape") == "polygon" and isinstance(zc.get("points"), list):
                zc["points"] = [
                    [round(fn(float(p[0]), float(p[1]))[0], 4), round(fn(float(p[0]), float(p[1]))[1], 4)]
                    for p in zc["points"]
                    if isinstance(p, (list, tuple)) and len(p) >= 2
                ]
            zc["_sym_index"] = idx_s
            zones_out.append(zc)

    zone_by_id = {z["id"]: z for z in zones_out}

    corridors_out: List[Dict[str, Any]] = []
    for c in doc.get("corridors") or []:
        use_xf = xforms if (c.get("symmetric", True) and len(xforms) > 1) else xforms[:1]
        for idx_s, (suf, fn) in enumerate(use_xf):
            cc = copy.deepcopy(c)
            cc["id"] = f"{c['id']}{suf}"
            cc["name"] = c["name"] if not suf else f"{c['name']} ({idx_s + 1})"
            fz = str(c.get("from_zone") or "").strip()
            tz = str(c.get("to_zone") or "").strip()
            if fz:
                cc["from_zone"] = f"{fz}{suf}" if f"{fz}{suf}" in zone_by_id else fz
            if tz:
                cc["to_zone"] = f"{tz}{suf}" if f"{tz}{suf}" in zone_by_id else tz
            pts = []
            for pt in c.get("waypoints") or []:
                nx, ny = fn(float(pt[0]), float(pt[1]))
                pts.append([round(nx, 4), round(ny, 4)])
            cc["waypoints"] = pts
            corridors_out.append(cc)

    landmarks_out: List[Dict[str, Any]] = []
    for lm in doc.get("landmarks") or []:
        use_xf = xforms if (lm.get("symmetric", True) and len(xforms) > 1) else xforms[:1]
        seen_pts_l: List[Tuple[float, float]] = []
        for idx_s, (suf, fn) in enumerate(use_xf):
            nx, ny = fn(float(lm["x"]), float(lm["y"]))
            if idx_s > 0 and any(math.hypot(nx - px, ny - py) < 0.03 for px, py in seen_pts_l):
                continue
            seen_pts_l.append((nx, ny))
            lc = copy.deepcopy(lm)
            lc["id"] = f"{lm['id']}{suf}"
            lc["name"] = lm["name"] if not suf else f"{lm['name']} ({idx_s + 1})"
            lc["x"], lc["y"] = round(nx, 4), round(ny, 4)
            lc["angle_deg"] = _mirror_angle(float(lc.get("angle_deg", 270.0)), sym, idx_s)
            if lc.get("kind") == "spawn_point" and int(lm.get("owner", 0)) == 0:
                lc["owner"] = min(11, idx_s)
            landmarks_out.append(lc)

    return zones_out, corridors_out, landmarks_out


def _sync_theme_tileset_into_w3e(w3e: W3eMap, theme_key: str) -> None:
    """当规则开启 sync_theme_tileset 时，将生态主题缺失的关键地表纹理补齐到 w3e.ground_tiles（上限 16 槽）。"""
    theme = BIOME_THEMES.get(theme_key, BIOME_THEMES["lordaeron_meadow"])
    tiles = list(w3e.ground_tiles)
    pref = theme.get("preferred_tiles") or {}
    changed = False
    for role_k in ("base", "accent", "road", "plaza", "cliff_floor", "water_bed"):
        cands = pref.get(role_k, ())
        if not cands:
            continue
        if any(c in tiles for c in cands):
            continue
        if len(tiles) < 16:
            tiles.append(cands[0])
            changed = True
    if changed:
        w3e.ground_tiles = tiles
        w3e.custom_tileset = 1


def _resolve_theme_tiles(w3e: W3eMap, theme_key: str) -> Dict[str, int]:
    """将生态主题的语义地表角色智能匹配到当前 w3e.ground_tiles 真实索引槽。"""
    theme = BIOME_THEMES.get(theme_key, BIOME_THEMES["lordaeron_meadow"])
    tiles = list(w3e.ground_tiles) or ["Ldrt"]
    n_tiles = len(tiles)
    code_to_idx = {c: i for i, c in enumerate(tiles)}
    low_to_idx = {c.lower(): i for i, c in enumerate(tiles)}

    def _pick(role: str, fallback_idx: int) -> int:
        for cand in theme["preferred_tiles"].get(role, ()):
            if cand in code_to_idx:
                return code_to_idx[cand]
            if cand.lower() in low_to_idx:
                return low_to_idx[cand.lower()]
        # 末位按后缀语义模糊匹配（grs/drt/rok/snw/sqd/btl/lav）
        suffix_hints = {
            "base": ("grs", "snw", "dsd", "drt"),
            "accent": ("grd", "drg", "grs", "lav"),
            "road": ("drt", "dro", "btl", "sqd", "rok"),
            "plaza": ("sqd", "btl", "rok", "drt"),
            "cliff_floor": ("rok", "dro", "drt"),
            "water_bed": ("dro", "drt", "drg"),
        }.get(role, ())
        for suf in suffix_hints:
            for i, c in enumerate(tiles):
                if c.lower().endswith(suf):
                    return i
        return fallback_idx % n_tiles

    return {
        "base": _pick("base", 0),
        "accent": _pick("accent", min(1, n_tiles - 1)),
        "road": _pick("road", min(2, n_tiles - 1)),
        "plaza": _pick("plaza", min(3, n_tiles - 1)),
        "cliff_floor": _pick("cliff_floor", min(4, n_tiles - 1)),
        "water_bed": _pick("water_bed", min(1, n_tiles - 1)),
    }


def _norm_to_grid(w3e: W3eMap, nx: float, ny: float) -> Tuple[float, float]:
    return (
        max(1.0, min(w3e.grid_w - 2.0, nx * (w3e.grid_w - 1))),
        max(1.0, min(w3e.grid_h - 2.0, ny * (w3e.grid_h - 1))),
    )


def _sample_z(w3e: W3eMap, gx: float, gy: float) -> float:
    ix = max(0, min(w3e.grid_w - 1, int(round(gx))))
    iy = max(0, min(w3e.grid_h - 1, int(round(gy))))
    i = w3e.idx(ix, iy)
    return (w3e.ground_heights[i] - 8192) / 4.0 + (w3e.get_layer(ix, iy) - 2) * 128.0


def _point_in_poly_and_edge_dist(px: float, py: float, poly: Sequence[Tuple[float, float]]) -> Tuple[bool, float]:
    """射线法判定点是否在多边形内，并返回到最近边的欧氏距离。"""
    n = len(poly)
    inside = False
    min_d = 1e9
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) if abs(yj - yi) > 1e-9 else 1e-9) + xi):
            inside = not inside
        vx, vy = xj - xi, yj - yi
        l2 = vx * vx + vy * vy
        t = 0.0 if l2 < 1e-9 else max(0.0, min(1.0, ((px - xi) * vx + (py - yi) * vy) / l2))
        dx, dy = px - (xi + t * vx), py - (yi + t * vy)
        d = math.hypot(dx, dy)
        if d < min_d:
            min_d = d
        j = i
    return inside, min_d


def _zone_unit_offsets(count: int, formation: str, radius: float) -> List[Tuple[float, float]]:
    if count <= 1:
        return [(0.0, 0.0)]
    if formation == "line":
        step = max(84.0, (radius * 2.0) / max(1, count - 1))
        start = -step * (count - 1) * 0.5
        return [(start + i * step, 0.0) for i in range(count)]
    if formation == "grid":
        cols = max(1, int(math.ceil(math.sqrt(count))))
        rows = max(1, int(math.ceil(count / cols)))
        step = max(84.0, min(140.0, radius * 1.4 / max(1, cols - 1)))
        pts: List[Tuple[float, float]] = []
        for i in range(count):
            r, c = divmod(i, cols)
            pts.append(((c - (cols - 1) * 0.5) * step, (r - (rows - 1) * 0.5) * step))
        return pts
    if formation == "cluster":
        pts_c: List[Tuple[float, float]] = [(0.0, 0.0)]
        rem = count - 1
        for i in range(rem):
            ring = 1 + i // 6
            ang = (i % 6) * (math.tau / min(6, rem)) + ring * 0.4
            dist = radius * 0.48 * ring
            pts_c.append((math.cos(ang) * dist, math.sin(ang) * dist))
        return pts_c
    # ring (default)
    return [(math.cos(i * math.tau / count) * radius, math.sin(i * math.tau / count) * radius) for i in range(count)]


def _build_corridor_polyline(
    w3e: W3eMap,
    corridor: Dict[str, Any],
    zone_map: Dict[str, Dict[str, Any]],
    seed: int,
) -> List[Tuple[float, float]]:
    """将通道端点/途径点展开为平滑蜿蜒的栅格折线 [(gx, gy), ...]。"""
    raw_pts: List[Tuple[float, float]] = []
    fz = str(corridor.get("from_zone") or "").strip()
    tz = str(corridor.get("to_zone") or "").strip()
    if fz in zone_map:
        raw_pts.append((float(zone_map[fz]["x"]), float(zone_map[fz]["y"])))
    for pt in corridor.get("waypoints") or []:
        raw_pts.append((float(pt[0]), float(pt[1])))
    if tz in zone_map:
        raw_pts.append((float(zone_map[tz]["x"]), float(zone_map[tz]["y"])))
    if len(raw_pts) < 2:
        return []

    meander = float(corridor.get("meander", 0.04))
    out: List[Tuple[float, float]] = []
    for seg_i in range(len(raw_pts) - 1):
        ax, ay = _norm_to_grid(w3e, raw_pts[seg_i][0], raw_pts[seg_i][1])
        bx, by = _norm_to_grid(w3e, raw_pts[seg_i + 1][0], raw_pts[seg_i + 1][1])
        dist = math.hypot(bx - ax, by - ay)
        steps = max(8, int(dist * 2.0))
        dx, dy = (bx - ax) / max(1e-5, dist), (by - ay) / max(1e-5, dist)
        px, py = -dy, dx
        amp = meander * dist
        phase = _hash2d(seg_i * 17, int(ax + by), seed) * math.tau
        for k in range(steps + 1):
            if seg_i > 0 and k == 0:
                continue
            t = k / steps
            envelope = math.sin(t * math.pi)
            wave = math.sin(t * math.pi * 2.0 + phase) * amp * envelope
            gx = max(1.0, min(w3e.grid_w - 2.0, ax + (bx - ax) * t + px * wave))
            gy = max(1.0, min(w3e.grid_h - 2.0, ay + (by - ay) * t + py * wave))
            out.append((gx, gy))
    return out


# ---------------------------------------------------------------------------
# 核心编译器：compile_terrain_design
# ---------------------------------------------------------------------------

def compile_terrain_design(
    doc: Dict[str, Any],
    base_w3e: Optional[W3eMap] = None,
    *,
    existing_doodads: Optional[Sequence[PlacedDoodad]] = None,
    existing_units: Optional[Sequence[PlacedUnit]] = None,
    existing_regions: Optional[Sequence[MapRegion]] = None,
    default_grid_cells: int = 64,
) -> CompiledTerrainResult:
    """将声明式 *.terrain.json 编译为完整魔兽3地形与场景对象，并运行连通性质检与评分。"""
    t_start = time.perf_counter()
    norm = normalize_terrain_design(doc)
    theme_key = norm["theme"]
    theme = BIOME_THEMES[theme_key]
    macro = norm["macro"]
    rules = norm["rules"]
    seed = int(macro["seed"])
    rng = random.Random(seed)

    w3e = copy.deepcopy(base_w3e) if base_w3e is not None else create_blank_w3e(default_grid_cells, theme_key)
    gw, gh = w3e.grid_w, w3e.grid_h
    w3e.clear_all_wpm_overrides()
    w3e.ensure_wpm_override()

    doodads: List[PlacedDoodad] = [] if rules["clear_existing_doodads"] else copy.deepcopy(list(existing_doodads or []))
    units: List[PlacedUnit] = [] if rules["clear_existing_units"] else copy.deepcopy(list(existing_units or []))
    regions: List[MapRegion] = copy.deepcopy(list(existing_regions or []))

    if rules.get("sync_theme_tileset"):
        _sync_theme_tileset_into_w3e(w3e, theme_key)
    tile_idx = _resolve_theme_tiles(w3e, theme_key)
    base_layer = int(macro["base_layer"])
    relief_amp = float(macro["relief_amplitude"])

    # 掩码表（栅格级）
    road_mask = bytearray(gw * gh)
    clear_mask = bytearray(gw * gh)
    water_mask = bytearray(gw * gh)
    ramp_cells = 0

    # ── 阶段 1：宏观基底地形（Domain-Warped / Ridged / Terraced / Archipelago + 对称噪声折叠 + 陡坡岩面涂装 + 四周环山）──
    border_t = int(macro["edge_border_tiles"]) if macro["edge_mountain_border"] else 0
    terrain_style = str(macro.get("terrain_style") or "classic")
    sym_mode = str(norm.get("symmetry") or "none")
    gy_arr, gx_arr = np.mgrid[0:gh, 0:gw].astype(np.float32)

    # 在对称模式下对采样坐标进行数学镜像折叠，保证竞技对抗地图的天然山川与海盆完全公平对称
    if sym_mode == "mirror_x":
        gx_eff = np.minimum(gx_arr, (gw - 1) - gx_arr)
        gy_eff = gy_arr
    elif sym_mode == "mirror_y":
        gx_eff = gx_arr
        gy_eff = np.minimum(gy_arr, (gh - 1) - gy_arr)
    elif sym_mode == "quad":
        gx_eff = np.minimum(gx_arr, (gw - 1) - gx_arr)
        gy_eff = np.minimum(gy_arr, (gh - 1) - gy_arr)
    else:
        gx_eff, gy_eff = gx_arr, gy_arr

    sx_n = gx_eff / 11.0
    sy_n = gy_eff / 11.0

    def _apply_diag_sym(arr: np.ndarray) -> np.ndarray:
        return 0.5 * (arr + arr[::-1, ::-1]) if sym_mode == "diagonal" else arr

    if terrain_style == "ridged":
        n_raw = _apply_diag_sym(_ridged_fbm_np(sx_n, sy_n, seed, 3))
        n_h = (n_raw - 0.45) * 1.25
    elif terrain_style == "terraced":
        n_raw = _apply_diag_sym(_domain_warped_fbm_np(sx_n, sy_n, seed, 0.7))
        # 柔化阶梯台地量化（4 级平缓阶梯）
        steps = 4.0
        q = np.floor(n_raw * steps) / steps
        rem = (n_raw * steps) - np.floor(n_raw * steps)
        smooth_rem = np.clip((rem - 0.72) / 0.28, 0.0, 1.0)
        n_h = (q + smooth_rem / steps) - 0.5
    elif terrain_style == "archipelago":
        n_raw = _apply_diag_sym(_domain_warped_fbm_np(gx_eff / 13.0, gy_eff / 13.0, seed, 1.05))
        n_h = (n_raw - 0.5) * 0.9
    else:
        n_raw = _apply_diag_sym(_domain_warped_fbm_np(sx_n, sy_n, seed, 0.85))
        n_h = n_raw - 0.5

    n_t = _apply_diag_sym(_domain_warped_fbm_np(gx_eff / 8.0, gy_eff / 8.0, seed + 503, 0.6))
    layer_grid = np.full((gh, gw), base_layer, dtype=np.int16)
    tex_grid = np.where(n_t > 0.56, tile_idx["accent"], tile_idx["base"]).astype(np.uint8)
    h_delta_grid = n_h * float(relief_amp)
    flags_hi = np.zeros((gh, gw), dtype=np.uint8)
    water_raw_grid = np.full((gh, gw), 8192, dtype=np.int32)

    # 群岛风貌：低洼盆地自动注水形成自然海湾与水道（保留中心区干燥）
    if terrain_style == "archipelago":
        cx_dist = np.hypot((gx_arr / max(1.0, gw - 1)) - 0.5, (gy_arr / max(1.0, gh - 1)) - 0.5)
        sea_mask = (n_raw < 0.36) & (cx_dist > 0.16)
        layer_grid = np.where(sea_mask, max(1, base_layer - 1), layer_grid)
        tex_grid = np.where(sea_mask, tile_idx["water_bed"], tex_grid)
        h_delta_grid = np.where(sea_mask, -58.0, h_delta_grid)
        flags_hi = np.where(sea_mask, np.uint8(0x40), flags_hi)
        water_raw_grid = np.where(sea_mask, 8192 + (base_layer - 2) * 512 - 96, water_raw_grid)

    # 陡坡自动岩面涂装（根据高度梯度自动在坡度较大处混合 cliff_floor / accent）
    if float(relief_amp) >= 40.0:
        hp = np.pad(h_delta_grid, 1, mode="edge")
        slope = np.hypot(hp[1:-1, 2:] - hp[1:-1, :-2], hp[2:, 1:-1] - hp[:-2, 1:-1])
        steep_rock = (slope > 22.0) & (flags_hi == 0)
        tex_grid = np.where(steep_rock, tile_idx["cliff_floor"], tex_grid)

    if border_t > 0:
        edge_d = np.minimum(np.minimum(gx_arr, gy_arr), np.minimum((gw - 1) - gx_arr, (gh - 1) - gy_arr))
        wobble = (_ridged_fbm_np(gx_arr / 5.5, gy_arr / 5.5, seed + 991, 2) - 0.45) * 2.1
        border_mask = (edge_d + wobble) < float(border_t)
        layer_grid = np.where(border_mask, min(6, base_layer + 2), layer_grid)
        tex_grid = np.where(border_mask, tile_idx["cliff_floor"], tex_grid)
        h_delta_grid = np.where(border_mask, h_delta_grid + 52.0, h_delta_grid)
        flags_hi = np.where(border_mask, np.uint8(0x00), flags_hi)

    gh_int = np.clip(np.rint(8192.0 + h_delta_grid * 4.0), 0, 16383).astype(np.int32)
    var_hash = (_hash2d_np(gx_arr.astype(np.int64), gy_arr.astype(np.int64), seed + 131) * 15.99).astype(np.uint8)
    cvar_hash = (_hash2d_np(gx_arr.astype(np.int64), gy_arr.astype(np.int64), seed + 277) * 2.99).astype(np.uint8)
    w3e.ground_heights[:] = gh_int.ravel().tolist()
    w3e.water_raws[:] = water_raw_grid.ravel().tolist()
    w3e.flags_and_texs[:] = (flags_hi | (tex_grid & 0x0F)).ravel().tolist()
    w3e.details[:] = ((cvar_hash << 5) | (var_hash & 0x1F)).ravel().tolist()
    w3e.cliff_and_layers[:] = (layer_grid & 0x0F).astype(np.uint8).ravel().tolist()
    if terrain_style == "archipelago":
        sea_flat = (flags_hi != 0).ravel()
        for i_s in np.flatnonzero(sea_flat):
            water_mask[int(i_s)] = 1

    zones, corridors, landmarks = expand_symmetric_design(norm)
    zone_map = {z["id"]: z for z in zones}

    # ── 阶段 2：语义分区（Zones）雕刻高度、悬崖、水域、纹理与触发区域 ──
    reg_by_name = {r.name: r for r in regions}
    next_rid = max((r.region_id for r in regions), default=-1) + 1
    protected_roles = {"base", "arena", "spawn", "shrine", "village"}

    for z_idx, z in enumerate(zones):
        zgx, zgy = _norm_to_grid(w3e, float(z["x"]), float(z["y"]))
        role = z["role"]
        rm = ZONE_ROLE_META.get(role, ZONE_ROLE_META["arena"])
        t_role = str(z.get("terrain_role") or rm["default_terrain"])
        elev = int(z["elevation"])
        h_offset = float(z.get("height_offset", 0.0))
        c_tex = int(z.get("cliff_tex", 0))
        if role == "lake" and elev >= 0:
            elev = -1
        elif role == "cliff_wall" and elev <= 0:
            elev = 2

        shape = z["shape"]
        z_theme_key = str(z.get("biome_override") or "") or theme_key
        z_tile_idx = _resolve_theme_tiles(w3e, z_theme_key) if z_theme_key != theme_key else tile_idx
        rad_g = max(2.0, float(z["radius"]) * (gw - 1))
        hw_g = max(2.0, float(z["w"]) * (gw - 1) * 0.5)
        hh_g = max(2.0, float(z["h"]) * (gh - 1) * 0.5)
        poly_g: List[Tuple[float, float]] = []
        poly_radius_est = rad_g
        if shape == "polygon" and isinstance(z.get("points"), list) and len(z["points"]) >= 3:
            poly_g = [_norm_to_grid(w3e, float(p[0]), float(p[1])) for p in z["points"]]
            xs_p = [p[0] for p in poly_g]
            ys_p = [p[1] for p in poly_g]
            bx0 = max(1, int(math.floor(min(xs_p) - 3)))
            bx1 = min(gw - 2, int(math.ceil(max(xs_p) + 3)))
            by0 = max(1, int(math.floor(min(ys_p) - 3)))
            by1 = min(gh - 2, int(math.ceil(max(ys_p) + 3)))
            poly_radius_est = max(2.5, math.hypot(max(xs_p) - min(xs_p), max(ys_p) - min(ys_p)) * 0.35)
        else:
            if shape == "polygon":
                shape = "circle"
            bx0 = max(1, int(math.floor(zgx - (rad_g if shape == "circle" else hw_g) - 3)))
            bx1 = min(gw - 2, int(math.ceil(zgx + (rad_g if shape == "circle" else hw_g) + 3)))
            by0 = max(1, int(math.floor(zgy - (rad_g if shape == "circle" else hh_g) - 3)))
            by1 = min(gh - 2, int(math.ceil(zgy + (rad_g if shape == "circle" else hh_g) + 3)))

        target_layer = max(1, min(6, base_layer + elev))
        for gy in range(by0, by1 + 1):
            for gx in range(bx0, bx1 + 1):
                wob = (_fbm(gx / 6.0, gy / 6.0, seed + z_idx * 31, 2) - 0.5) * 0.18
                if shape == "circle":
                    d_norm = math.hypot(gx - zgx, gy - zgy) / max(1.0, rad_g) + wob
                elif shape == "polygon":
                    inside_p, edge_d = _point_in_poly_and_edge_dist(float(gx), float(gy), poly_g)
                    signed_n = (-edge_d if inside_p else edge_d) / max(2.0, poly_radius_est)
                    d_norm = 1.0 + signed_n + wob * 0.55
                else:
                    d_norm = max(abs(gx - zgx) / max(1.0, hw_g), abs(gy - zgy) / max(1.0, hh_g)) + wob
                idx = w3e.idx(gx, gy)
                # 湖泊外缘 1.0~1.22 自动铺设自然沙滩/泥岸过渡环
                if (t_role == "water" or role == "lake") and 1.0 < d_norm <= 1.22:
                    if not water_mask[idx] and _hash2d(gx, gy, seed + 701) < (1.22 - d_norm) / 0.22:
                        w3e.set_tex(gx, gy, z_tile_idx["water_bed"])
                    continue
                if d_norm > 1.0:
                    continue
                w3e.set_layer(gx, gy, target_layer, cliff_tex=c_tex)
                if t_role == "water" or role == "lake":
                    w3e.flags_and_texs[idx] |= 0x40  # water flag
                    w3e.water_raws[idx] = 8192 + (base_layer - 2) * 512 - 96
                    depth_k = max(0.35, min(1.0, 1.0 - d_norm * 0.65))
                    w3e.ground_heights[idx] = max(0, int(round(8192 - 280 * depth_k)))
                    w3e.set_tex(gx, gy, z_tile_idx["water_bed"])
                    water_mask[idx] = 1
                elif t_role == "blight":
                    w3e.flags_and_texs[idx] &= ~0x40
                    water_mask[idx] = 0
                    w3e.flags_and_texs[idx] |= 0x20  # blight flag
                    w3e.set_tex(gx, gy, z_tile_idx["cliff_floor"])
                else:
                    # 陆地分区自动回填群岛盆地水面，确保基地/广场/森林干燥
                    w3e.flags_and_texs[idx] &= ~0x40
                    water_mask[idx] = 0
                    # 边缘羽化噪点混合，避免硬直纹理切割
                    edge_feather = d_norm > 0.86 and _hash2d(gx, gy, seed + z_idx * 73) > (1.0 - d_norm) / 0.14
                    if not edge_feather:
                        w3e.set_tex(gx, gy, z_tile_idx.get(t_role, z_tile_idx["plaza"]))
                    # 平整基地/广场/高台中心高度，并支持无悬崖平滑丘陵/洼地 height_offset
                    blend = max(0.0, min(1.0, 1.0 - d_norm))
                    smooth_b = blend * blend * (3.0 - 2.0 * blend)
                    if role in ("base", "arena", "highland", "shrine", "spawn", "boss_lair"):
                        cur_h = w3e.ground_heights[idx]
                        target_h = 8192 + h_offset * 4.0
                        w3e.ground_heights[idx] = max(0, min(16383, int(round(cur_h * (1.0 - smooth_b * 0.85) + target_h * (smooth_b * 0.85)))))
                    elif abs(h_offset) > 1.0:
                        w3e.ground_heights[idx] = max(0, min(16383, int(round(w3e.ground_heights[idx] + h_offset * 4.0 * smooth_b))))
                if role in protected_roles and d_norm < 0.82:
                    clear_mask[idx] = 1
                elif role == "boss_lair" and d_norm < 0.72:
                    clear_mask[idx] = 1

        # 自动生成对应 war3map.w3r 触发区域
        if z.get("create_region", True):
            wx, wy = w3e.grid_to_world(zgx, zgy)
            if shape == "circle":
                r_w = rad_g * 128.0 * 0.88
                x0, y0, x1, y1 = wx - r_w, wy - r_w, wx + r_w, wy + r_w
            elif shape == "polygon" and poly_g:
                wpts = [w3e.grid_to_world(px, py) for px, py in poly_g]
                x0 = min(p[0] for p in wpts)
                x1 = max(p[0] for p in wpts)
                y0 = min(p[1] for p in wpts)
                y1 = max(p[1] for p in wpts)
            else:
                x0, y0, x1, y1 = wx - hw_g * 128.0, wy - hh_g * 128.0, wx + hw_g * 128.0, wy + hh_g * 128.0
            hx = str(z.get("color") or "#3B82F6").lstrip("#")
            col_rgb = (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)) if len(hx) == 6 else (59, 130, 246)
            rname = z["name"]
            atmo = norm.get("atmosphere") or {}
            atmo_w = str(atmo.get("weather_id") or "")
            z_b_key = str(z.get("biome_override") or "") or theme_key
            if atmo_w == "none":
                eff_weather = ""
            elif atmo_w:
                eff_weather = atmo_w
            elif bool(atmo.get("auto_region_weather", True)):
                eff_weather = str(BIOME_THEMES.get(z_b_key, theme).get("default_weather") or "")
            else:
                eff_weather = ""
            eff_sound = str(atmo.get("ambient_sound") or "")
            if rname in reg_by_name:
                rg = reg_by_name[rname]
                rg.left, rg.bottom, rg.right, rg.top = round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)
                rg.color_rgb = col_rgb
                rg.weather_id = eff_weather
                if eff_sound:
                    rg.ambient_sound = eff_sound
            else:
                rg = MapRegion(
                    name=rname,
                    left=round(x0, 1),
                    bottom=round(y0, 1),
                    right=round(x1, 1),
                    top=round(y1, 1),
                    region_id=next_rid,
                    weather_id=eff_weather,
                    ambient_sound=eff_sound,
                    color_rgb=col_rgb,
                )
                regions.append(rg)
                reg_by_name[rname] = rg
                next_rid += 1

    # ── 阶段 3：语义通道（Corridors）——先河道/峡谷，再道路/浅滩，并自动雕刻悬崖坡道 Ramp ──
    corridor_polylines: Dict[str, List[Tuple[float, float]]] = {}
    ordered_corridors = sorted(
        corridors,
        key=lambda c: 0 if c["kind"] in ("river", "canyon") else 1,
    )
    for c_idx, c in enumerate(ordered_corridors):
        poly = _build_corridor_polyline(w3e, c, zone_map, seed + c_idx * 53)
        corridor_polylines[c["id"]] = poly
        if len(poly) < 2:
            continue
        kind = c["kind"]
        half_w = max(1.0, float(c["width_tiles"]) * 0.5)
        scan_r = int(math.ceil(half_w + 2.5))

        for gx_f, gy_f in poly:
            ix0 = max(1, int(math.floor(gx_f - scan_r)))
            ix1 = min(gw - 2, int(math.ceil(gx_f + scan_r)))
            iy0 = max(1, int(math.floor(gy_f - scan_r)))
            iy1 = min(gh - 2, int(math.ceil(gy_f + scan_r)))
            for gy in range(iy0, iy1 + 1):
                for gx in range(ix0, ix1 + 1):
                    d = math.hypot(gx - gx_f, gy - gy_f)
                    idx = w3e.idx(gx, gy)
                    if kind == "river":
                        if d <= half_w:
                            w3e.set_layer(gx, gy, max(1, base_layer - 1))
                            w3e.flags_and_texs[idx] |= 0x40
                            w3e.water_raws[idx] = 8192 + (base_layer - 2) * 512 - 96
                            depth_k = max(0.4, 1.0 - (d / max(0.5, half_w)) * 0.55)
                            w3e.ground_heights[idx] = max(0, int(round(8192 - 250 * depth_k)))
                            w3e.set_tex(gx, gy, tile_idx["water_bed"])
                            water_mask[idx] = 1
                        elif d <= half_w + 1.55 and not water_mask[idx] and not road_mask[idx]:
                            # 河谷两岸自然下倾侵蚀坡面 + 河滩贴图过渡
                            bank_t = max(0.0, min(1.0, (half_w + 1.55 - d) / 1.55))
                            w3e.ground_heights[idx] = max(0, int(round(w3e.ground_heights[idx] - 72.0 * bank_t)))
                            if _hash2d(gx, gy, seed + 887) < 0.68:
                                w3e.set_tex(gx, gy, tile_idx["water_bed"])
                    elif kind == "canyon":
                        if d <= half_w:
                            w3e.set_layer(gx, gy, base_layer)
                            w3e.set_tex(gx, gy, tile_idx["road"])
                            w3e.flags_and_texs[idx] &= ~0x40
                            water_mask[idx] = 0
                            road_mask[idx] = 1
                        elif half_w < d <= half_w + 2.0 and not road_mask[idx]:
                            w3e.set_layer(gx, gy, min(6, base_layer + 2))
                            w3e.set_tex(gx, gy, tile_idx["cliff_floor"])
                    else:  # road / bridge
                        if d <= half_w:
                            road_mask[idx] = 1
                            clear_mask[idx] = 1
                            if kind == "bridge" or water_mask[idx]:
                                # 浅滩过河：抬回基准层并清除水体阻挡
                                w3e.set_layer(gx, gy, base_layer)
                                w3e.flags_and_texs[idx] &= ~0x40
                                water_mask[idx] = 0
                            # 道路外缘轻微羽化，呈现自然踏出路感
                            if d <= half_w * 0.82 or _hash2d(gx, gy, seed + 613) < 0.72:
                                w3e.set_tex(gx, gy, tile_idx["road"])
                            # 路基微平整
                            w3e.ground_heights[idx] = int(round(w3e.ground_heights[idx] * 0.35 + 8192 * 0.65))
                        elif d <= half_w + 1.0:
                            clear_mask[idx] = 1

    # 悬崖层差预消毒：避免跨 3+ 层透底悬空桥洞
    w3e.sanitize_cliffs()

    # 自动坡道雕刻：先对道路上跨越 ≥2 层的陡崖逐级阶梯过渡，再按暴雪 1.27a 真实 6 顶点 `L* L* (L+1)*` 足迹铺设合法斜坡
    if rules["auto_ramps"]:
        # 迭代柔化道路上的 2+ 层崖壁为连续 1 层阶梯
        for _pass in range(4):
            changed_step = False
            for gy in range(1, gh - 1):
                for gx in range(1, gw - 1):
                    idx = w3e.idx(gx, gy)
                    if not road_mask[idx]:
                        continue
                    l0 = w3e.get_layer(gx, gy)
                    max_nb = l0
                    for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        nb_l = w3e.get_layer(gx + ox, gy + oy)
                        if nb_l > max_nb:
                            max_nb = nb_l
                    if max_nb - l0 >= 2:
                        w3e.set_layer(gx, gy, max_nb - 1)
                        changed_step = True
            if not changed_step:
                break

        # 沿道路悬崖单元格逐格调用 W3eMap.try_carve_ramp_cell 雕刻合法暴雪 2 格深 6 顶点斜坡
        ramp_vertices: Set[Tuple[int, int]] = set()
        for cy in range(1, gh - 2):
            for cx in range(1, gw - 2):
                # 单元格 4 角中至少 1 角属于道路
                if not (
                    road_mask[w3e.idx(cx, cy)]
                    or road_mask[w3e.idx(cx + 1, cy)]
                    or road_mask[w3e.idx(cx, cy + 1)]
                    or road_mask[w3e.idx(cx + 1, cy + 1)]
                ):
                    continue
                ls = (
                    w3e.get_layer(cx, cy),
                    w3e.get_layer(cx + 1, cy),
                    w3e.get_layer(cx, cy + 1),
                    w3e.get_layer(cx + 1, cy + 1),
                )
                if max(ls) - min(ls) != 1:
                    continue
                fp, _reason = w3e.try_carve_ramp_cell(cx, cy, cliff_tex=0)
                if fp:
                    for rx, ry in fp:
                        ramp_vertices.add((rx, ry))

        for rx, ry in ramp_vertices:
            w3e.set_ramp(rx, ry, True)
            # 平滑斜坡顶点微高度，避免斜坡接缝尖刺
            r_idx = w3e.idx(rx, ry)
            w3e.ground_heights[r_idx] = int(round(w3e.ground_heights[r_idx] * 0.25 + 8192 * 0.75))

        w3e.sanitize_cliffs()
        w3e.sanitize_ramps()
        ramp_cells = sum(1 for b in w3e.flags_and_texs if b & 0x10)

    # ── 阶段 4：防穿模空间哈希布景（预设群落 + 沿途布景 + 分区/环境林地） ──
    min_spacing = float(rules["min_doodad_spacing"])
    cell_sz = max(64.0, min_spacing)
    spatial_hash: Dict[Tuple[int, int], List[Tuple[float, float]]] = {}
    for d_ex in doodads:
        k = (int(math.floor(d_ex.x / cell_sz)), int(math.floor(d_ex.y / cell_sz)))
        spatial_hash.setdefault(k, []).append((d_ex.x, d_ex.y))

    next_d_id = max((d.creation_id for d in doodads), default=0) + 1

    def _try_add_doodad(
        wx: float,
        wy: float,
        type_id: str,
        *,
        angle_deg: Optional[float] = None,
        scale: float = 1.0,
        variation: int = 0,
        respect_road: bool = True,
        respect_clear: bool = True,
        respect_water: bool = True,
        respect_cliff: bool = True,
        spacing_mult: float = 1.0,
    ) -> bool:
        nonlocal next_d_id
        gx_f, gy_f = w3e.world_to_grid(wx, wy)
        gx, gy = int(round(gx_f)), int(round(gy_f))
        if not (1 <= gx < gw - 1 and 1 <= gy < gh - 1):
            return False
        idx = w3e.idx(gx, gy)
        if w3e.flags_and_texs[idx] & 0x10:
            return False  # 永远不在斜坡上放装饰物
        if respect_road and rules["keep_roads_clear"] and road_mask[idx]:
            return False
        if respect_clear and clear_mask[idx]:
            return False
        if respect_water and water_mask[idx]:
            return False
        if respect_cliff:
            l0 = w3e.get_layer(gx, gy)
            if (
                w3e.get_layer(gx - 1, gy) != l0
                or w3e.get_layer(gx + 1, gy) != l0
                or w3e.get_layer(gx, gy - 1) != l0
                or w3e.get_layer(gx, gy + 1) != l0
            ):
                return False  # 避免树木浮空在悬崖垂直切面

        req_d = min_spacing * spacing_mult
        req_d2 = req_d * req_d
        cx, cy = int(math.floor(wx / cell_sz)), int(math.floor(wy / cell_sz))
        for oy in (-1, 0, 1):
            for ox in (-1, 0, 1):
                for ex, ey in spatial_hash.get((cx + ox, cy + oy), ()):
                    if (wx - ex) ** 2 + (wy - ey) ** 2 < req_d2:
                        return False

        wz = _sample_z(w3e, gx_f, gy_f)
        ang_d = rng.uniform(0.0, 360.0) if angle_deg is None else float(angle_deg)
        doodads.append(
            PlacedDoodad(
                type_id=str(type_id)[:4],
                variation=int(variation),
                x=round(wx, 1),
                y=round(wy, 1),
                z=round(wz, 1),
                angle_deg=round(ang_d % 360.0, 1),
                scale_x=round(scale, 3),
                scale_y=round(scale, 3),
                scale_z=round(scale, 3),
                flags=2,
                life=100,
                creation_id=next_d_id,
            )
        )
        next_d_id += 1
        spatial_hash.setdefault((cx, cy), []).append((wx, wy))
        return True

    def _scatter_organic_clump(
        cwx: float,
        cwy: float,
        pal: Dict[str, Tuple[str, ...]],
        *,
        core_trees: int = 3,
        edge_props: int = 2,
        respect_clear: bool = True,
    ) -> None:
        """在指定中心生成自然层次树丛（核心高大乔木 + 外圈灌木/岩石）。"""
        trees = pal.get("tree") or doodad_pal["tree"]
        under = (pal.get("bush") or ()) + (pal.get("rock") or ())
        if not under:
            under = doodad_pal["bush"] + doodad_pal["rock"]
        for ti in range(core_trees):
            ang = rng.uniform(0.0, math.tau)
            dist = rng.uniform(0.0, min_spacing * 1.45) if ti > 0 else rng.uniform(0.0, min_spacing * 0.4)
            _try_add_doodad(
                cwx + math.cos(ang) * dist,
                cwy + math.sin(ang) * dist,
                rng.choice(trees),
                scale=rng.uniform(0.98, 1.28),
                variation=rng.randint(0, 4),
                respect_road=True,
                respect_clear=respect_clear,
                respect_water=True,
                respect_cliff=True,
                spacing_mult=0.92,
            )
        for _ in range(edge_props):
            ang = rng.uniform(0.0, math.tau)
            dist = rng.uniform(min_spacing * 0.9, min_spacing * 2.2)
            _try_add_doodad(
                cwx + math.cos(ang) * dist,
                cwy + math.sin(ang) * dist,
                rng.choice(under),
                scale=rng.uniform(0.76, 1.06),
                variation=rng.randint(0, 3),
                respect_road=True,
                respect_clear=respect_clear,
                respect_water=True,
                respect_cliff=True,
                spacing_mult=0.72,
            )

    def _place_preset_cluster(wx: float, wy: float, preset_name: str, angle_deg: float = 0.0) -> None:
        items = ALL_SCENE_PRESETS.get(preset_name)
        if not items:
            return
        rad = math.radians(angle_deg)
        ca, sa = math.cos(rad), math.sin(rad)
        for rx, ry, tid, a_deg, sc, var in items:
            px = wx + rx * ca - ry * sa
            py = wy + rx * sa + ry * ca
            _try_add_doodad(
                px, py, tid,
                angle_deg=(a_deg + angle_deg) % 360.0,
                scale=sc,
                variation=var,
                respect_road=True,
                respect_clear=False,
                respect_water=True,
                spacing_mult=0.55,
            )

    # 4a) 通道两侧布景（lining: trees / torches / pillars / rocks）
    doodad_pal = theme["doodads"]
    for c in ordered_corridors:
        lining = str(c.get("lining") or "none")
        if lining == "none":
            continue
        poly = corridor_polylines.get(c["id"]) or []
        if len(poly) < 3:
            continue
        tid_pool = {
            "trees": doodad_pal["tree"],
            "torches": doodad_pal["torch"],
            "pillars": doodad_pal["pillar"],
            "rocks": doodad_pal["rock"],
        }.get(lining, doodad_pal["rock"])
        step_cells = 4 if lining in ("torches", "pillars") else 3
        offset_g = float(c["width_tiles"]) * 0.5 + 1.35
        accum = 0.0
        for i in range(1, len(poly)):
            x0, y0 = poly[i - 1]
            x1, y1 = poly[i]
            seg = math.hypot(x1 - x0, y1 - y0)
            accum += seg
            if accum < step_cells or seg < 1e-4:
                continue
            accum = 0.0
            nx, ny = -(y1 - y0) / seg, (x1 - x0) / seg
            for side in (-1.0, 1.0):
                px_g = x1 + nx * offset_g * side
                py_g = y1 + ny * offset_g * side
                wx, wy = w3e.grid_to_world(px_g, py_g)
                # 火盆与石柱自动整齐面朝道路中心线，树木/礁岩保持自然微随机朝向
                inward_ang = (math.degrees(math.atan2(-ny * side, -nx * side))) % 360.0
                prop_ang = inward_ang if lining in ("torches", "pillars") else None
                _try_add_doodad(
                    wx, wy, rng.choice(tid_pool),
                    angle_deg=prop_ang,
                    scale=rng.uniform(0.92, 1.15),
                    variation=rng.randint(0, 3),
                    respect_road=True,
                    respect_clear=False,
                    respect_water=True,
                    spacing_mult=0.85,
                )

    # 4b) 分区预设群落与分区生态植被（支持 biome_override + 有机林地丛落）
    for z in zones:
        zgx, zgy = _norm_to_grid(w3e, float(z["x"]), float(z["y"]))
        zwx, zwy = w3e.grid_to_world(zgx, zgy)
        z_theme_key = str(z.get("biome_override") or "") or theme_key
        z_pal = BIOME_THEMES.get(z_theme_key, theme)["doodads"]
        if z.get("preset") and z["preset"] != "none":
            if z.get("preset_angle_deg") is not None:
                p_ang = float(z["preset_angle_deg"])
            else:
                # 城门/王座/哨卡未显式指定角度时，自动朝向地图中心以自然迎合主干道
                dx_c = 0.5 - float(z["x"])
                dy_c = 0.5 - float(z["y"])
                p_ang = (math.degrees(math.atan2(dy_c, dx_c)) - 270.0) % 360.0 if math.hypot(dx_c, dy_c) > 0.08 else 0.0
            _place_preset_cluster(zwx, zwy, str(z["preset"]), angle_deg=p_ang)

        dens = float(z.get("doodad_density", 0.0))
        if dens > 0.01:
            rad_w = float(z["radius"]) * (gw - 1) * 128.0 if z["shape"] == "circle" else max(float(z["w"]), float(z["h"])) * (gw - 1) * 64.0
            area_tiles = math.pi * (rad_w / 128.0) ** 2
            if z["role"] == "forest":
                clumps = min(38, max(3, int(area_tiles * dens * 0.19)))
                for _ in range(clumps):
                    ang = rng.uniform(0.0, math.tau)
                    r = rad_w * math.sqrt(rng.uniform(0.04, 0.96))
                    _scatter_organic_clump(
                        zwx + math.cos(ang) * r,
                        zwy + math.sin(ang) * r,
                        z_pal,
                        core_trees=rng.randint(2, 4),
                        edge_props=rng.randint(1, 3),
                        respect_clear=True,
                    )
            else:
                attempts = min(120, int(area_tiles * dens * 0.65))
                pool = z_pal["rock"] + z_pal["bush"]
                for _ in range(attempts):
                    ang = rng.uniform(0.0, math.tau)
                    r = rad_w * math.sqrt(rng.uniform(0.18, 1.0))
                    _try_add_doodad(
                        zwx + math.cos(ang) * r,
                        zwy + math.sin(ang) * r,
                        rng.choice(pool),
                        scale=rng.uniform(0.82, 1.18),
                        variation=rng.randint(0, 4),
                        respect_road=True,
                        respect_clear=True,
                        respect_water=True,
                        respect_cliff=True,
                    )

    # 4c) 宏观背景自然有机丛林 + 水岸/崖底礁岩点缀（自动避让道路、斜坡与核心功能区）
    amb_dens = float(macro.get("ambient_forest_density", 0.16))
    if amb_dens > 0.01:
        total_cells = (gw - 2) * (gh - 2)
        clump_attempts = min(130, max(6, int(total_cells * amb_dens * 0.045)))
        for _ in range(clump_attempts):
            gx_f = rng.uniform(2.5, gw - 3.5)
            gy_f = rng.uniform(2.5, gh - 3.5)
            # 噪声聚集引导：使野外森林形成自然斑块而非均匀散点
            if _fbm(gx_f / 9.0, gy_f / 9.0, seed + 1409, 2) < 0.42:
                continue
            wx, wy = w3e.grid_to_world(gx_f, gy_f)
            _scatter_organic_clump(
                wx, wy, doodad_pal,
                core_trees=rng.randint(2, 4),
                edge_props=rng.randint(1, 2),
                respect_clear=True,
            )

    # 4d) 水岸礁岩灌木与山脚巨石自然过渡
    shore_candidates: List[Tuple[int, int]] = []
    for gy in range(2, gh - 2):
        for gx in range(2, gw - 2):
            idx = w3e.idx(gx, gy)
            if water_mask[idx] or road_mask[idx] or clear_mask[idx]:
                continue
            if (
                water_mask[w3e.idx(gx - 1, gy)]
                or water_mask[w3e.idx(gx + 1, gy)]
                or water_mask[w3e.idx(gx, gy - 1)]
                or water_mask[w3e.idx(gx, gy + 1)]
            ):
                shore_candidates.append((gx, gy))
    if shore_candidates:
        rng.shuffle(shore_candidates)
        shore_pool = doodad_pal["rock"] + doodad_pal["bush"]
        for gx, gy in shore_candidates[: min(48, max(6, len(shore_candidates) // 4))]:
            wx, wy = w3e.grid_to_world(gx + rng.uniform(-0.25, 0.25), gy + rng.uniform(-0.25, 0.25))
            _try_add_doodad(
                wx, wy, rng.choice(shore_pool),
                scale=rng.uniform(0.75, 1.12),
                variation=rng.randint(0, 3),
                respect_road=True,
                respect_clear=True,
                respect_water=True,
                respect_cliff=False,
                spacing_mult=0.85,
            )

    # ── 阶段 5：分区单位编队刷兵 (zone.units) + 地标（预设 / 出生点 / 单位组） ──
    next_u_id = max((u.creation_id for u in units), default=0) + 1
    for z in zones:
        z_units = z.get("units") or []
        if not z_units:
            continue
        zgx, zgy = _norm_to_grid(w3e, float(z["x"]), float(z["y"]))
        zwx, zwy = w3e.grid_to_world(zgx, zgy)
        sym_idx = int(z.get("_sym_index", 0))
        for uspec in z_units:
            tid = str(uspec.get("type_id") or "")[:4]
            if not tid:
                continue
            cnt = max(1, int(uspec.get("count", 1)))
            base_owner = int(uspec.get("owner", 12))
            # 玩家槽位(0..11)在对称展开时顺延阵营，中立敌对/中立被动(12..15)保持不变
            owner = min(11, base_owner + sym_idx) if (base_owner < 12 and sym_idx > 0) else base_owner
            fmt = str(uspec.get("formation") or "ring")
            rad_u = float(uspec.get("radius", 180.0))
            ang_d = float(uspec.get("angle_deg", 270.0)) % 360.0
            for ox, oy in _zone_unit_offsets(cnt, fmt, rad_u):
                ux, uy = zwx + ox, zwy + oy
                ugx, ugy = w3e.world_to_grid(ux, uy)
                units.append(
                    PlacedUnit(
                        type_id=tid,
                        player=owner,
                        x=round(ux, 1),
                        y=round(uy, 1),
                        z=round(_sample_z(w3e, ugx, ugy), 1),
                        angle_deg=round(ang_d, 1),
                        creation_id=next_u_id,
                        name_hint=str(uspec.get("name") or z.get("name") or ""),
                    )
                )
                next_u_id += 1

    for lm in landmarks:
        lgx, lgy = _norm_to_grid(w3e, float(lm["x"]), float(lm["y"]))
        lwx, lwy = w3e.grid_to_world(lgx, lgy)
        if lm["kind"] == "preset":
            _place_preset_cluster(lwx, lwy, str(lm["preset"]), float(lm.get("angle_deg", 0.0)))
        else:
            cnt = 1 if lm["kind"] == "spawn_point" else max(1, int(lm.get("count", 1)))
            tid = "sloc" if lm["kind"] == "spawn_point" else str(lm.get("type_id") or "Hpal")[:4]
            owner = int(lm.get("owner", 0))
            ang_d = float(lm.get("angle_deg", 270.0)) % 360.0
            for ui in range(cnt):
                ox = 0.0 if cnt == 1 else math.cos(ui * math.tau / cnt) * 140.0
                oy = 0.0 if cnt == 1 else math.sin(ui * math.tau / cnt) * 140.0
                units.append(
                    PlacedUnit(
                        type_id=tid,
                        player=owner,
                        x=round(lwx + ox, 1),
                        y=round(lwy + oy, 1),
                        z=round(_sample_z(w3e, lgx, lgy), 1),
                        angle_deg=round(ang_d, 1),
                        creation_id=next_u_id,
                        name_hint=str(lm.get("name") or ""),
                    )
                )
                next_u_id += 1

    # ── 阶段 6：自动通行清理（清除道路/坡道/单位脚下 WPM 阻挡；若启用 block_build_on_roads 则给主干道设 0x08 禁造可走）──
    road_block_build_cells = 0
    block_build_roads = bool(rules.get("block_build_on_roads", False))
    if rules["auto_fix_pathing"] or block_build_roads:
        road_wpm_flag = 0x08 if block_build_roads else 0x00
        for gy in range(1, gh - 1):
            for gx in range(1, gw - 1):
                if road_mask[w3e.idx(gx, gy)]:
                    if block_build_roads:
                        road_block_build_cells += 1
                    for sy in range(4):
                        for sx in range(4):
                            w3e.set_wpm_override(gx * 4 + sx, gy * 4 + sy, road_wpm_flag)
        if rules["auto_fix_pathing"]:
            for u in units:
                ugx, ugy = w3e.world_to_grid(u.x, u.y)
                px0, py0 = int(round(ugx * 4)), int(round(ugy * 4))
                for dy in range(-3, 4):
                    for dx in range(-3, 4):
                        w3e.set_wpm_override(px0 + dx, py0 + dy, 0x00)

    # ── 阶段 7：连通性质检与 0~100 质量评分 ──
    report = evaluate_terrain_quality(
        norm, w3e, doodads, units, regions, zones, corridors,
        road_mask=road_mask, water_mask=water_mask, ramp_cells=ramp_cells,
    )
    report.stats["road_block_build_cells"] = road_block_build_cells
    report.stats["compile_ms"] = round((time.perf_counter() - t_start) * 1000.0, 1)

    return CompiledTerrainResult(
        doc=norm,
        w3e=w3e,
        doodads=doodads,
        units=units,
        regions=regions,
        report=report,
        expanded_zones=zones,
        expanded_corridors=corridors,
    )


def _bfs_shortest_path(
    w3e: W3eMap,
    water_mask: bytearray,
    road_mask: bytearray,
    start_g: Tuple[int, int],
    goal_g: Tuple[int, int],
) -> List[Tuple[int, int]]:
    """基于魔兽通行规则（非深水 + 非未铺坡陡崖）的栅格 BFS 最短可行路径回溯。"""
    gw, gh = w3e.grid_w, w3e.grid_h
    sx, sy = max(1, min(gw - 2, start_g[0])), max(1, min(gh - 2, start_g[1]))
    tx, ty = max(1, min(gw - 2, goal_g[0])), max(1, min(gh - 2, goal_g[1]))
    if (sx, sy) == (tx, ty):
        return [(sx, sy)]

    visited = bytearray(gw * gh)
    parent: Dict[Tuple[int, int], Tuple[int, int]] = {}
    q: deque[Tuple[int, int]] = deque([(sx, sy)])
    visited[w3e.idx(sx, sy)] = 1
    hit: Optional[Tuple[int, int]] = None
    while q:
        cx, cy = q.popleft()
        if abs(cx - tx) <= 2 and abs(cy - ty) <= 2:
            hit = (cx, cy)
            break
        c_idx = w3e.idx(cx, cy)
        c_layer = w3e.get_layer(cx, cy)
        c_ramp = bool(w3e.flags_and_texs[c_idx] & 0x10)
        for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = cx + ox, cy + oy
            if not (1 <= nx < gw - 1 and 1 <= ny < gh - 1):
                continue
            n_idx = w3e.idx(nx, ny)
            if visited[n_idx] or water_mask[n_idx]:
                continue
            n_layer = w3e.get_layer(nx, ny)
            n_ramp = bool(w3e.flags_and_texs[n_idx] & 0x10)
            diff = abs(n_layer - c_layer)
            if diff >= 2:
                continue
            if diff == 1 and not (c_ramp or n_ramp or road_mask[n_idx]):
                continue
            visited[n_idx] = 1
            parent[(nx, ny)] = (cx, cy)
            q.append((nx, ny))
    if hit is None:
        return []
    path: List[Tuple[int, int]] = [hit]
    cur = hit
    while cur in parent:
        cur = parent[cur]
        path.append(cur)
    path.reverse()
    return path


def _bfs_connected(w3e: W3eMap, water_mask: bytearray, road_mask: bytearray, start_g: Tuple[int, int], goal_g: Tuple[int, int]) -> bool:
    """基于魔兽通行规则（非深水 + 非未铺坡陡崖）的栅格 BFS 连通性校验。"""
    return bool(_bfs_shortest_path(w3e, water_mask, road_mask, start_g, goal_g))


def evaluate_terrain_quality(
    doc: Dict[str, Any],
    w3e: W3eMap,
    doodads: Sequence[PlacedDoodad],
    units: Sequence[PlacedUnit],
    regions: Sequence[MapRegion],
    zones: Sequence[Dict[str, Any]],
    corridors: Sequence[Dict[str, Any]],
    *,
    road_mask: bytearray,
    water_mask: bytearray,
    ramp_cells: int,
) -> TerrainQualityReport:
    """对编译后的魔兽地形进行 4 维度自动质检（连通性 40 + 净空防穿模 25 + 地貌层次 20 + 布局完整度 15）。"""
    issues: List[QualityIssue] = []
    zone_map = {z["id"]: z for z in zones}

    # 1) 连通性评分（40 分）
    pairs: List[Tuple[str, str]] = []
    for a, b in doc.get("rules", {}).get("connect_zones") or []:
        if a in zone_map and b in zone_map:
            pairs.append((a, b))
    if not pairs:
        for c in corridors:
            if c["kind"] in ("road", "bridge") and c.get("from_zone") in zone_map and c.get("to_zone") in zone_map:
                pairs.append((c["from_zone"], c["to_zone"]))
    connected_cnt = 0
    disconnected_pairs: List[List[str]] = []
    for a, b in pairs:
        ga = _norm_to_grid(w3e, float(zone_map[a]["x"]), float(zone_map[a]["y"]))
        gb = _norm_to_grid(w3e, float(zone_map[b]["x"]), float(zone_map[b]["y"]))
        ok = _bfs_connected(w3e, water_mask, road_mask, (int(round(ga[0])), int(round(ga[1]))), (int(round(gb[0])), int(round(gb[1]))))
        if ok:
            connected_cnt += 1
        else:
            disconnected_pairs.append([a, b])
            issues.append(
                QualityIssue(
                    level="error",
                    target_id=a,
                    message=f"连通性断裂：分区「{zone_map[a]['name']}」与「{zone_map[b]['name']}」之间被悬崖或深水阻隔，请添加道路/浅滩或点击智能修复。",
                )
            )
    if pairs:
        sc_conn = int(round(40.0 * connected_cnt / len(pairs)))
    else:
        sc_conn = 34 if zones else 20
        if len(zones) >= 2:
            issues.append(QualityIssue(level="info", message="未配置 rules.connect_zones 或区到区道路，建议添加以启用自动连通性校验。"))

    # 2) 道路净空与防穿模评分（25 分）
    road_blocked = 0
    for d in doodads:
        gx, gy = w3e.world_to_grid(d.x, d.y)
        ix, iy = int(round(gx)), int(round(gy))
        if 0 <= ix < w3e.grid_w and 0 <= iy < w3e.grid_h and road_mask[w3e.idx(ix, iy)]:
            road_blocked += 1
    if road_blocked == 0:
        sc_clear = 25
    else:
        sc_clear = max(8, 25 - road_blocked * 3)
        issues.append(QualityIssue(level="warning", message=f"检测到 {road_blocked} 个装饰物落在主干道区域，建议开启「道路自动清障」。"))

    # 2b) 单位/出生点安全落地审计 & 通道瓶颈宽度审计
    unsafe_units = 0
    for u in units:
        ugx, ugy = w3e.world_to_grid(u.x, u.y)
        ix, iy = int(round(ugx)), int(round(ugy))
        if 1 <= ix < w3e.grid_w - 1 and 1 <= iy < w3e.grid_h - 1:
            uidx = w3e.idx(ix, iy)
            if water_mask[uidx]:
                unsafe_units += 1
    if unsafe_units > 0:
        sc_clear = max(6, sc_clear - unsafe_units * 4)
        issues.append(QualityIssue(level="warning", message=f"检测到 {unsafe_units} 个单位/出生点位于深水区域，请调整坐标或添加陆地分区。"))

    narrow_corridors = [c["name"] for c in corridors if c["kind"] in ("road", "bridge") and float(c.get("width_tiles", 4.0)) < 2.5]
    if narrow_corridors:
        sc_clear = max(6, sc_clear - 3)
        issues.append(QualityIssue(level="warning", message=f"以下主干通道宽度 < 2.5 格（魔兽大型单位易卡位）：{', '.join(narrow_corridors[:3])}。"))

    # 3) 地貌层次丰富度（20 分）+ 可通行空间占比审计
    cl_np = np.asarray(w3e.cliff_and_layers, dtype=np.uint8).reshape(w3e.grid_h, w3e.grid_w)
    ft_np = np.asarray(w3e.flags_and_texs, dtype=np.uint8).reshape(w3e.grid_h, w3e.grid_w)
    lv_np = (cl_np & 0x0F).astype(np.int16)
    used_layers = set(int(v) for v in np.unique(lv_np))
    used_tex = set(int(v) for v in np.unique(ft_np & 0x0F))
    water_cells = int(sum(water_mask))
    road_cells = int(sum(road_mask))
    l_pad = np.pad(lv_np, 1, mode="edge")
    cliff_block = (
        (np.abs(l_pad[1:-1, :-2] - lv_np) >= 1)
        | (np.abs(l_pad[1:-1, 2:] - lv_np) >= 1)
        | (np.abs(l_pad[:-2, 1:-1] - lv_np) >= 1)
        | (np.abs(l_pad[2:, 1:-1] - lv_np) >= 1)
    ) & ((ft_np & 0x10) == 0)
    unwalkable = ((ft_np & 0x40) != 0) | cliff_block
    walkable_map = ~unwalkable
    walkable_ratio = round(float(np.mean(walkable_map)), 3)
    # 估算魔兽3 可建造平地占比（非水、非悬崖、非斜坡、非枯萎，若开启道路禁造则排除道路）
    road_np = np.frombuffer(road_mask, dtype=np.uint8).reshape(w3e.grid_h, w3e.grid_w) != 0
    is_ramp_np = (ft_np & 0x10) != 0
    is_blight_np = (ft_np & 0x20) != 0
    buildable_map = walkable_map & (~is_ramp_np) & (~is_blight_np)
    if bool(doc.get("rules", {}).get("block_build_on_roads", False)):
        buildable_map = buildable_map & (~road_np)
    buildable_ratio = round(float(np.mean(buildable_map)), 3)
    water_ratio = round(float(water_cells) / max(1, w3e.grid_w * w3e.grid_h), 3)
    if walkable_ratio < 0.28:
        issues.append(QualityIssue(level="warning", message=f"可通行地面占比偏低 ({int(walkable_ratio * 100)}%)，建议缩减水域/山体或加宽道路。"))

    # 对称公平性审计（对称模式下检查阵营半区/四象限可通行面积均衡度）
    sym_mode = str(doc.get("symmetry") or "none")
    symmetry_balance_pct = 100.0
    if sym_mode != "none":
        mh, mw = walkable_map.shape[0] // 2, walkable_map.shape[1] // 2
        if sym_mode == "mirror_x":
            vals = [float(np.mean(walkable_map[:, :mw])), float(np.mean(walkable_map[:, mw:]))]
        elif sym_mode == "mirror_y":
            vals = [float(np.mean(walkable_map[:mh, :])), float(np.mean(walkable_map[mh:, :]))]
        elif sym_mode == "diagonal":
            vals = [float(np.mean(walkable_map[:mh, :mw])), float(np.mean(walkable_map[mh:, mw:]))]
        else:  # quad
            vals = [
                float(np.mean(walkable_map[:mh, :mw])),
                float(np.mean(walkable_map[:mh, mw:])),
                float(np.mean(walkable_map[mh:, :mw])),
                float(np.mean(walkable_map[mh:, mw:])),
            ]
        hi_v = max(vals) if vals else 1.0
        lo_v = min(vals) if vals else 1.0
        symmetry_balance_pct = round((lo_v / max(1e-5, hi_v)) * 100.0, 1)
        if symmetry_balance_pct < 86.0:
            issues.append(
                QualityIssue(
                    level="warning",
                    message=f"对称公平度偏低 ({symmetry_balance_pct:.1f}%)：各阵营区域可通行空间不均，请检查非对称水域或山体。",
                )
            )
    sc_rich = 8
    if len(used_layers) >= 2:
        sc_rich += 5
    if len(used_tex) >= 3:
        sc_rich += 4
    if len(doodads) >= 20:
        sc_rich += 3
    sc_rich = min(20, sc_rich)
    if len(used_layers) < 2:
        issues.append(QualityIssue(level="info", message="地形完全平坦（仅 1 个悬崖高度层），可给基地或 Boss 区设置 elevation=1 增强高低差层次感。"))

    # 4) 布局与玩法要素完整度（15 分）
    sc_layout = 5
    if len(zones) >= 2:
        sc_layout += 4
    if any(u.type_id == "sloc" for u in units):
        sc_layout += 3
    else:
        issues.append(QualityIssue(level="warning", message="缺少玩家出生点 (spawn_point)，建议添加至少 1 个出生点地标。"))
    if len(regions) >= 1:
        sc_layout += 3
    sc_layout = min(15, sc_layout)

    total = max(0, min(100, sc_conn + sc_clear + sc_rich + sc_layout))
    grade = "S" if total >= 92 else ("A" if total >= 82 else ("B" if total >= 70 else ("C" if total >= 55 else "D")))

    return TerrainQualityReport(
        score=total,
        grade=grade,
        subscores={
            "connectivity": sc_conn,
            "clearance": sc_clear,
            "richness": sc_rich,
            "layout": sc_layout,
        },
        issues=issues,
        stats={
            "grid": f"{w3e.grid_w - 1}x{w3e.grid_h - 1}",
            "zones": len(zones),
            "corridors": len(corridors),
            "doodads": len(doodads),
            "units": len(units),
            "regions": len(regions),
            "ramp_cells": ramp_cells,
            "water_cells": water_cells,
            "road_cells": road_cells,
            "connected_pairs": connected_cnt,
            "total_pairs": len(pairs),
            "disconnected_pairs": disconnected_pairs,
            "walkable_ratio": walkable_ratio,
            "buildable_ratio": buildable_ratio,
            "water_ratio": water_ratio,
            "unsafe_units": unsafe_units,
            "narrow_corridors": len(narrow_corridors),
            "symmetry_balance_pct": symmetry_balance_pct,
            "terrain_style": str(doc.get("macro", {}).get("terrain_style") or "classic"),
            "used_layers": len(used_layers),
            "used_textures": len(used_tex),
        },
    )


def auto_optimize_terrain_design(
    doc: Dict[str, Any],
    base_w3e: Optional[W3eMap] = None,
    *,
    default_grid_cells: int = 64,
) -> Tuple[Dict[str, Any], TerrainQualityReport, TerrainQualityReport, List[str]]:
    """智能一键修复地形方案：自动补全断联道路/浅滩、开启自动铺坡与道路清障、补齐出生点与高低差层次。"""
    fixed = normalize_terrain_design(doc)
    before = compile_terrain_design(fixed, base_w3e=base_w3e, default_grid_cells=default_grid_cells)
    actions: List[str] = []

    rules = fixed["rules"]
    if not rules.get("auto_ramps"):
        rules["auto_ramps"] = True
        actions.append("开启道路悬崖自动铺坡 (auto_ramps=True)")
    if not rules.get("keep_roads_clear"):
        rules["keep_roads_clear"] = True
        actions.append("开启主干道装饰物自动清障 (keep_roads_clear=True)")
    if not rules.get("auto_fix_pathing"):
        rules["auto_fix_pathing"] = True
        actions.append("开启 WPM 通行自动清理 (auto_fix_pathing=True)")

    # 若存在断联分区对，自动插入宽道路/过河浅滩连接它们
    disc_pairs = list(before.report.stats.get("disconnected_pairs") or [])
    if disc_pairs:
        exp_map = {z["id"]: z for z in before.expanded_zones}
        existing_pairs = {
            (str(c.get("from_zone") or ""), str(c.get("to_zone") or ""))
            for c in fixed["corridors"]
        }
        for a, b in disc_pairs:
            if a not in exp_map or b not in exp_map:
                continue
            za, zb = exp_map[a], exp_map[b]
            same_base = ("__sym" not in a) and ("__sym" not in b)
            if same_base and (a, b) not in existing_pairs and (b, a) not in existing_pairs:
                fixed["corridors"].append(
                    make_corridor(
                        name=f"自动修复大道 ({za['name']}→{zb['name']})",
                        kind="road",
                        from_zone=a,
                        to_zone=b,
                        width_tiles=4.6,
                        meander=0.02,
                        lining="torches",
                        symmetric=False,
                    )
                )
                existing_pairs.add((a, b))
                actions.append(f"新增自动连通道路：{za['name']} → {zb['name']}")
            else:
                # 跨越对称克隆或已有道路但被水域/陡崖截断：直接铺设带坐标点位的宽浅滩直连路
                fixed["corridors"].append(
                    make_corridor(
                        name=f"跨区浅滩通道 ({za['name']}→{zb['name']})",
                        kind="bridge",
                        waypoints=[[float(za["x"]), float(za["y"])], [float(zb["x"]), float(zb["y"])]],
                        width_tiles=4.8,
                        meander=0.0,
                        lining="none",
                        symmetric=False,
                    )
                )
                actions.append(f"新增跨区过河直连浅滩：{za['name']} → {zb['name']}")

    # 若缺少出生点，自动在主基地或中心补齐
    if not any(lm.get("kind") == "spawn_point" for lm in fixed["landmarks"]):
        anchor = next((z for z in fixed["zones"] if z.get("role") == "base"), None) or (fixed["zones"][0] if fixed["zones"] else None)
        sx = float(anchor["x"]) if anchor else 0.5
        sy = float(anchor["y"]) if anchor else 0.5
        fixed["landmarks"].append(
            make_landmark(name="自动出生点", kind="spawn_point", x=sx, y=sy, type_id="sloc", owner=0, symmetric=(fixed["symmetry"] != "none"))
        )
        actions.append("自动补齐玩家出生点 (sloc)")

    # 若整图完全平坦且无地形起伏，适度给基地或 Boss 区增加 1 层高地层次
    if int(before.report.stats.get("used_layers", 1)) < 2 and fixed["zones"]:
        cand = next((z for z in fixed["zones"] if z.get("role") in ("base", "boss_lair", "highland")), None)
        if cand is not None and int(cand.get("elevation", 0)) == 0:
            cand["elevation"] = 1
            actions.append(f"为「{cand['name']}」提升 1 层高台增强高低差层次")

    fixed = normalize_terrain_design(fixed)
    after = compile_terrain_design(fixed, base_w3e=base_w3e, default_grid_cells=default_grid_cells)
    return fixed, before.report, after.report, actions


def synthesize_road_network(
    doc: Dict[str, Any],
    *,
    add_loops: bool = True,
    replace_existing_roads: bool = False,
    width_tiles: float = 4.2,
    lining: str = "torches",
) -> Tuple[Dict[str, Any], List[str]]:
    """基于 Kruskal 最小生成树 (MST) + 战略迂回环路，为全部陆地语义分区一键合成自然连通道路网。"""
    out = normalize_terrain_design(doc)
    playable = [z for z in out["zones"] if z.get("role") not in ("lake", "cliff_wall")]
    if len(playable) < 2:
        return out, ["可连通陆地分区少于 2 个，无需生成路网。"]

    if replace_existing_roads:
        out["corridors"] = [c for c in out["corridors"] if c.get("kind") not in ("road", "bridge")]

    existing_edges: Set[Tuple[str, str]] = set()
    for c in out["corridors"]:
        if c.get("kind") in ("road", "bridge"):
            fz, tz = str(c.get("from_zone") or ""), str(c.get("to_zone") or "")
            if fz and tz:
                existing_edges.add((min(fz, tz), max(fz, tz)))

    # 构造全连接边集并按距离升序运行 Kruskal MST
    n = len(playable)
    edges: List[Tuple[float, int, int]] = []
    for i in range(n):
        for j in range(i + 1, n):
            d = math.hypot(float(playable[i]["x"]) - float(playable[j]["x"]), float(playable[i]["y"]) - float(playable[j]["y"]))
            edges.append((d, i, j))
    edges.sort(key=lambda e: e[0])

    parent = list(range(n))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    mst_edges: List[Tuple[int, int]] = []
    extra_candidates: List[Tuple[int, int]] = []
    for _d, i, j in edges:
        ri, rj = _find(i), _find(j)
        if ri != rj:
            parent[ri] = rj
            mst_edges.append((i, j))
        else:
            extra_candidates.append((i, j))

    chosen_edges = list(mst_edges)
    if add_loops and n >= 4:
        max_loops = min(2, max(1, n // 3))
        chosen_edges.extend(extra_candidates[:max_loops])

    notes: List[str] = []
    conn_set = {(min(p[0], p[1]), max(p[0], p[1])) for p in out["rules"]["connect_zones"]}
    sym_enabled = out["symmetry"] != "none"

    for idx_e, (i, j) in enumerate(chosen_edges):
        za, zb = playable[i], playable[j]
        key = (min(za["id"], zb["id"]), max(za["id"], zb["id"]))
        if key not in existing_edges:
            is_loop = idx_e >= len(mst_edges)
            out["corridors"].append(
                make_corridor(
                    name=f"{'环线旁道' if is_loop else '主干路网'} ({za['name']}→{zb['name']})",
                    kind="road",
                    from_zone=za["id"],
                    to_zone=zb["id"],
                    width_tiles=round(width_tiles - (0.5 if is_loop else 0.0), 2),
                    meander=0.05 if is_loop else 0.03,
                    lining=lining if not is_loop else "trees",
                    symmetric=sym_enabled and bool(za.get("symmetric", True) or zb.get("symmetric", True)),
                )
            )
            existing_edges.add(key)
            notes.append(f"新增{'战略环线' if is_loop else 'MST主干'}：{za['name']} ↔ {zb['name']}")
        if idx_e < len(mst_edges) and key not in conn_set:
            out["rules"]["connect_zones"].append([za["id"], zb["id"]])
            conn_set.add(key)

    out["rules"]["auto_ramps"] = True
    out["rules"]["keep_roads_clear"] = True
    out["rules"]["auto_fix_pathing"] = True
    if not notes:
        notes.append("所有分区已存在完整路网连接，已同步补全连通校验规则。")
    return normalize_terrain_design(out), notes


def generate_design_variants(
    doc: Dict[str, Any],
    *,
    count: int = 4,
    vary_style: bool = True,
    vary_theme: bool = False,
    base_w3e: Optional[W3eMap] = None,
    existing_doodads: Optional[Sequence[PlacedDoodad]] = None,
    existing_units: Optional[Sequence[PlacedUnit]] = None,
    existing_regions: Optional[Sequence[MapRegion]] = None,
    default_grid_cells: int = 64,
) -> List[CompiledTerrainResult]:
    """批量生成 N 套不同种子/地质风格/生态主题的候选变体，并按质检总分从高到低排序返回。"""
    base = normalize_terrain_design(doc)
    n = max(1, min(8, int(count)))
    styles = ["classic", "ridged", "terraced", "archipelago"]
    themes = list(BIOME_THEMES.keys())
    base_seed = int(base["macro"].get("seed", 2026))
    cur_theme_idx = themes.index(base["theme"]) if base["theme"] in themes else 0
    cur_style = str(base["macro"].get("terrain_style") or "classic")
    cur_style_idx = styles.index(cur_style) if cur_style in styles else 0

    results: List[CompiledTerrainResult] = []
    for i in range(n):
        cand = copy.deepcopy(base)
        cand["macro"]["seed"] = (base_seed + i * 733 + (131 if i > 0 else 0)) % 999999 + 1
        if vary_style:
            cand["macro"]["terrain_style"] = styles[(cur_style_idx + i) % len(styles)]
        if vary_theme:
            cand["theme"] = themes[(cur_theme_idx + i) % len(themes)]
        cand["name"] = f"{base['name']} · 变体 #{i + 1}"
        comp = compile_terrain_design(
            cand,
            base_w3e=base_w3e,
            existing_doodads=existing_doodads,
            existing_units=existing_units,
            existing_regions=existing_regions,
            default_grid_cells=default_grid_cells,
        )
        results.append(comp)

    results.sort(
        key=lambda r: (
            r.report.score,
            r.report.stats.get("connected_pairs", 0),
            r.report.stats.get("ramp_cells", 0),
            r.report.stats.get("doodads", 0),
        ),
        reverse=True,
    )
    return results


def extract_design_from_map(
    w3e: W3eMap,
    *,
    doodads: Sequence[PlacedDoodad] = (),
    units: Sequence[PlacedUnit] = (),
    regions: Sequence[MapRegion] = (),
    design_id: str = "extracted_map",
    name: str = "从现有地图提取的语义方案",
    auto_roads: bool = True,
) -> Tuple[Dict[str, Any], List[str]]:
    """逆向分析现有魔兽3地图（w3e / doo / Units.doo / w3r），自动提取高层声明式 *.terrain.json 方案。"""
    gw, gh = w3e.grid_w, w3e.grid_h
    notes: List[str] = []

    # 1) 推断最匹配的生态主题
    tiles_set = {c.lower() for c in (w3e.ground_tiles or [])}
    ts_char = (w3e.tileset.decode("ascii", errors="ignore") if isinstance(w3e.tileset, (bytes, bytearray)) else str(w3e.tileset or "L"))[:1].upper()
    best_theme = "lordaeron_meadow"
    best_score = -1
    for tk, tm in BIOME_THEMES.items():
        sc = 3 if str(tm.get("tileset_char", "")).upper() == ts_char else 0
        for cands in (tm.get("preferred_tiles") or {}).values():
            if any(c.lower() in tiles_set for c in cands):
                sc += 2
        if sc > best_score:
            best_score = sc
            best_theme = tk
    notes.append(f"推断生态主题：{BIOME_THEMES[best_theme]['name']}")

    # 2) 推断宏观基准层、地势起伏、环山边界与林地密度
    cl_np = (np.asarray(w3e.cliff_and_layers, dtype=np.uint8).reshape(gh, gw) & 0x0F).astype(np.int16)
    ft_np = np.asarray(w3e.flags_and_texs, dtype=np.uint8).reshape(gh, gw)
    gh_np = (np.asarray(w3e.ground_heights, dtype=np.float32).reshape(gh, gw) - 8192.0) * 0.25
    water_np = (ft_np & 0x40) != 0

    inner_l = cl_np[2:-2, 2:-2] if (gh > 6 and gw > 6) else cl_np
    vals, counts = np.unique(inner_l, return_counts=True)
    base_layer = max(1, min(4, int(vals[int(np.argmax(counts))]))) if len(vals) else 2
    relief_amp = round(max(15.0, min(220.0, float(np.std(gh_np)) * 2.6)), 1)
    border_vals = np.concatenate([cl_np[0, :], cl_np[-1, :], cl_np[:, 0], cl_np[:, -1]])
    has_border = bool(float(np.mean(border_vals > base_layer)) > 0.55)
    amb_dens = round(max(0.04, min(0.55, len(doodads) / max(1.0, (gw * gh) * 0.14))), 3)

    # 3) 从现有 war3map.w3r 提取语义分区
    zones: List[Dict[str, Any]] = []
    gw1, gh1 = max(1.0, float(gw - 1)), max(1.0, float(gh - 1))

    def _infer_role(rname: str, elev: int, w_frac: float) -> str:
        low = rname.lower()
        if w_frac > 0.45 or any(k in low for k in ("lake", "water", "河", "湖", "海", "水")):
            return "lake"
        if any(k in low for k in ("boss", "龙", "魔", "巢", "首领", "lair")):
            return "boss_lair"
        if any(k in low for k in ("spawn", "刷怪", "出怪", "入口", "gate")):
            return "spawn"
        if any(k in low for k in ("base", "主城", "基地", "城", "home", "citadel")):
            return "base"
        if any(k in low for k in ("shrine", "神坛", "祭坛", "泉", "altar")):
            return "shrine"
        if any(k in low for k in ("forest", "wood", "林", "野区", "jungle")):
            return "forest"
        if any(k in low for k in ("village", "camp", "村", "营地")):
            return "village"
        if any(k in low for k in ("ruin", "遗迹", "废墟")):
            return "ruins"
        if elev >= 1:
            return "highland"
        return "arena"

    if regions:
        for r_idx, rg in enumerate(regions[:16]):
            g0x, g0y = w3e.world_to_grid(rg.left, rg.bottom)
            g1x, g1y = w3e.world_to_grid(rg.right, rg.top)
            ix0, ix1 = max(0, min(gw - 1, int(min(g0x, g1x)))), max(0, min(gw - 1, int(max(g0x, g1x))))
            iy0, iy1 = max(0, min(gh - 1, int(min(g0y, g1y)))), max(0, min(gh - 1, int(max(g0y, g1y))))
            sub_l = cl_np[iy0 : iy1 + 1, ix0 : ix1 + 1]
            sub_w = water_np[iy0 : iy1 + 1, ix0 : ix1 + 1]
            elev = max(-1, min(3, int(round(float(np.median(sub_l)) - base_layer)))) if sub_l.size else 0
            w_frac = float(np.mean(sub_w)) if sub_w.size else 0.0
            nx = ((ix0 + ix1) * 0.5) / gw1
            ny = ((iy0 + iy1) * 0.5) / gh1
            nw = max(0.06, min(0.6, (ix1 - ix0 + 1) / gw1))
            nh = max(0.06, min(0.6, (iy1 - iy0 + 1) / gh1))
            role = _infer_role(rg.name, elev, w_frac)
            zones.append(
                make_zone(
                    zone_id=sanitize_design_id(f"reg_{r_idx + 1}_{rg.name}", f"reg_{r_idx + 1}"),
                    name=rg.name or f"区域 {r_idx + 1}",
                    role=role,
                    shape="rect",
                    x=nx,
                    y=ny,
                    w=nw,
                    h=nh,
                    elevation=elev,
                    create_region=True,
                    symmetric=False,
                )
            )
        notes.append(f"从 war3map.w3r 提取 {len(zones)} 个语义分区")

    # 若原图无区域或区域过少，自动扫描水体连通块与内部高地平台
    if len(zones) < 2:
        def _extract_blobs(mask: np.ndarray, role_name: str, elev_val: int, label_prefix: str, limit: int = 3) -> None:
            vis = np.zeros_like(mask, dtype=bool)
            found: List[Tuple[int, float, float, float]] = []
            for gy in range(3, gh - 3):
                for gx in range(3, gw - 3):
                    if not mask[gy, gx] or vis[gy, gx]:
                        continue
                    q = deque([(gx, gy)])
                    vis[gy, gx] = True
                    pts_b: List[Tuple[int, int]] = []
                    while q:
                        cx, cy = q.popleft()
                        pts_b.append((cx, cy))
                        for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                            nx2, ny2 = cx + ox, cy + oy
                            if 3 <= nx2 < gw - 3 and 3 <= ny2 < gh - 3 and mask[ny2, nx2] and not vis[ny2, nx2]:
                                vis[ny2, nx2] = True
                                q.append((nx2, ny2))
                    if len(pts_b) >= 14:
                        mx = sum(p[0] for p in pts_b) / len(pts_b) / gw1
                        my = sum(p[1] for p in pts_b) / len(pts_b) / gh1
                        rad = max(0.06, min(0.24, math.sqrt(len(pts_b) / math.pi) / gw1))
                        found.append((len(pts_b), mx, my, rad))
            found.sort(key=lambda t: t[0], reverse=True)
            for bi, (_cnt, mx, my, rad) in enumerate(found[:limit]):
                zones.append(
                    make_zone(
                        zone_id=f"auto_{role_name}_{bi + 1}",
                        name=f"{label_prefix} {bi + 1}",
                        role=role_name,
                        shape="circle",
                        x=mx,
                        y=my,
                        radius=rad,
                        elevation=elev_val,
                        symmetric=False,
                    )
                )

        _extract_blobs(water_np, "lake", -1, "天然水域", limit=2)
        _extract_blobs((cl_np > base_layer) & (~water_np), "highland", 1, "高地平台", limit=3)
        if not zones:
            zones.append(make_zone(zone_id="extracted_center", name="地图中心广场", role="base", x=0.5, y=0.5, radius=0.14, elevation=0, symmetric=False))
        notes.append(f"自动地形聚类识别出 {len(zones)} 个地貌分区")

    # 4) 提取出生点 (sloc) 为地标
    landmarks: List[Dict[str, Any]] = []
    for u_idx, u in enumerate(units):
        if u.type_id == "sloc":
            ugx, ugy = w3e.world_to_grid(u.x, u.y)
            landmarks.append(
                make_landmark(
                    landmark_id=f"sloc_p{u.player}_{u_idx + 1}",
                    name=f"玩家 {u.player + 1} 出生点",
                    kind="spawn_point",
                    x=ugx / gw1,
                    y=ugy / gh1,
                    type_id="sloc",
                    owner=u.player,
                    symmetric=False,
                )
            )
    if not landmarks:
        z0 = zones[0]
        landmarks.append(make_landmark(landmark_id="sloc_default", name="玩家出生点", kind="spawn_point", x=float(z0["x"]), y=float(z0["y"]), owner=0, symmetric=False))
    else:
        notes.append(f"提取 {len(landmarks)} 个玩家出生点 (sloc)")

    doc = normalize_terrain_design({
        "id": sanitize_design_id(design_id, "extracted_map"),
        "name": name,
        "description": f"由现有魔兽地图 ({gw - 1}×{gh - 1}) 逆向提取生成的声明式地形方案。",
        "theme": best_theme,
        "symmetry": "none",
        "macro": {
            "seed": 2026,
            "base_layer": base_layer,
            "relief_amplitude": relief_amp,
            "terrain_style": "classic",
            "edge_mountain_border": has_border,
            "edge_border_tiles": 3 if has_border else 0,
            "ambient_forest_density": amb_dens,
        },
        "zones": zones,
        "corridors": [],
        "landmarks": landmarks,
        "rules": {
            "auto_ramps": True,
            "keep_roads_clear": True,
            "auto_fix_pathing": True,
            "connect_zones": [],
        },
    })
    if auto_roads and len([z for z in doc["zones"] if z["role"] not in ("lake", "cliff_wall")]) >= 2:
        doc, r_notes = synthesize_road_network(doc, add_loops=False)
        notes.extend(r_notes[:3])
    return doc, notes


def diff_terrain_designs(doc_a: Dict[str, Any], doc_b: Dict[str, Any]) -> Dict[str, Any]:
    """对比两份声明式 *.terrain.json 设计稿的结构化语义差异。"""
    na = normalize_terrain_design(doc_a)
    nb = normalize_terrain_design(doc_b)
    global_changes: List[str] = []
    for k, lbl in (("theme", "生态主题"), ("symmetry", "对称模式")):
        if na.get(k) != nb.get(k):
            global_changes.append(f"{lbl}: {na.get(k)} → {nb.get(k)}")
    for mk, lbl in (("terrain_style", "地质风貌"), ("seed", "随机种子"), ("relief_amplitude", "自然起伏"), ("ambient_forest_density", "林地密度"), ("edge_mountain_border", "环山边界")):
        if na["macro"].get(mk) != nb["macro"].get(mk):
            global_changes.append(f"{lbl}: {na['macro'].get(mk)} → {nb['macro'].get(mk)}")
    if na.get("atmosphere", {}).get("weather_id") != nb.get("atmosphere", {}).get("weather_id"):
        global_changes.append(f"天气特效: {na['atmosphere'].get('weather_id') or '默认'} → {nb['atmosphere'].get('weather_id') or '默认'}")
    for rk, lbl in (("auto_ramps", "自动坡道"), ("block_build_on_roads", "道路禁造"), ("sync_theme_tileset", "同步生态纹理")):
        if na["rules"].get(rk) != nb["rules"].get(rk):
            global_changes.append(f"{lbl}: {na['rules'].get(rk)} → {nb['rules'].get(rk)}")

    def _diff_list(la: List[Dict[str, Any]], lb: List[Dict[str, Any]]) -> Tuple[List[str], List[str], List[str]]:
        ma = {str(x["id"]): x for x in la}
        mb = {str(x["id"]): x for x in lb}
        added = [f"{mb[k].get('name', k)} ({k})" for k in mb if k not in ma]
        removed = [f"{ma[k].get('name', k)} ({k})" for k in ma if k not in mb]
        modified = [f"{mb[k].get('name', k)} ({k})" for k in mb if k in ma and ma[k] != mb[k]]
        return added, removed, modified

    za, zr, zm = _diff_list(na["zones"], nb["zones"])
    ca, cr, cm = _diff_list(na["corridors"], nb["corridors"])
    la, lr, lm = _diff_list(na["landmarks"], nb["landmarks"])
    parts: List[str] = []
    if global_changes:
        parts.append(f"全局 {len(global_changes)} 项")
    if za or zr or zm:
        parts.append(f"分区 +{len(za)}/-{len(zr)}/~{len(zm)}")
    if ca or cr or cm:
        parts.append(f"通道 +{len(ca)}/-{len(cr)}/~{len(cm)}")
    if la or lr or lm:
        parts.append(f"地标 +{len(la)}/-{len(lr)}/~{len(lm)}")
    summary = " · ".join(parts) if parts else "两套方案结构完全一致"
    return {
        "global_changes": global_changes,
        "zones_added": za,
        "zones_removed": zr,
        "zones_modified": zm,
        "corridors_added": ca,
        "corridors_removed": cr,
        "corridors_modified": cm,
        "landmarks_added": la,
        "landmarks_removed": lr,
        "landmarks_modified": lm,
        "summary": summary,
    }


def export_level_logic_scaffold(
    compiled: CompiledTerrainResult,
    out_py_path: Optional[Path] = None,
) -> str:
    """将编译后的地形分区、巡逻路点与出生点导出为可直接 import 的 War3Py 关卡逻辑坐标脚手架 (.py)。"""
    w3e = compiled.w3e
    doc = compiled.doc
    gw, gh = w3e.grid_w, w3e.grid_h
    min_x, min_y = w3e.grid_to_world(0, 0)
    max_x, max_y = w3e.grid_to_world(gw - 1, gh - 1)

    zone_map = {z["id"]: z for z in compiled.expanded_zones}
    zones_py: Dict[str, Dict[str, Any]] = {}
    zones_by_role: Dict[str, List[str]] = {}
    for z in compiled.expanded_zones:
        zgx, zgy = _norm_to_grid(w3e, float(z["x"]), float(z["y"]))
        wx, wy = w3e.grid_to_world(zgx, zgy)
        wz = _sample_z(w3e, zgx, zgy)
        rad_w = round(float(z["radius"]) * (gw - 1) * 128.0, 1)
        hw_w = round(float(z["w"]) * (gw - 1) * 64.0, 1) if z["shape"] == "rect" else rad_w
        hh_w = round(float(z["h"]) * (gh - 1) * 64.0, 1) if z["shape"] == "rect" else rad_w
        zones_py[z["id"]] = {
            "name": z["name"],
            "role": z["role"],
            "x": round(wx, 1),
            "y": round(wy, 1),
            "z": round(wz, 1),
            "radius": rad_w,
            "rect": (round(wx - hw_w, 1), round(wy - hh_w, 1), round(wx + hw_w, 1), round(wy + hh_w, 1)),
            "elevation": int(z["elevation"]),
            "region_name": z["name"],
        }
        zones_by_role.setdefault(z["role"], []).append(z["id"])

    seed = int(doc.get("macro", {}).get("seed", 2026))
    corridor_paths: Dict[str, List[Tuple[float, float]]] = {}
    for c_idx, c in enumerate(compiled.expanded_corridors):
        poly = _build_corridor_polyline(w3e, c, zone_map, seed + c_idx * 53)
        if len(poly) < 2:
            continue
        # 按 ~4 格间隔抽稀为清晰的魔兽刷兵巡逻/进攻路点
        sampled: List[Tuple[float, float]] = []
        last_pt = poly[0]
        w0 = w3e.grid_to_world(last_pt[0], last_pt[1])
        sampled.append((round(w0[0], 1), round(w0[1], 1)))
        acc = 0.0
        for pt in poly[1:-1]:
            acc += math.hypot(pt[0] - last_pt[0], pt[1] - last_pt[1])
            last_pt = pt
            if acc >= 4.0:
                wp = w3e.grid_to_world(pt[0], pt[1])
                sampled.append((round(wp[0], 1), round(wp[1], 1)))
                acc = 0.0
        wend = w3e.grid_to_world(poly[-1][0], poly[-1][1])
        sampled.append((round(wend[0], 1), round(wend[1], 1)))
        corridor_paths[c["id"]] = sampled

    spawn_pts = [
        {"player": int(u.player), "x": round(u.x, 1), "y": round(u.y, 1), "z": round(u.z, 1), "name": u.name_hint or f"P{u.player + 1}"}
        for u in compiled.units
        if u.type_id == "sloc"
    ]

    meta_dict = {
        "design_id": doc["id"],
        "name": doc["name"],
        "theme": doc["theme"],
        "symmetry": doc["symmetry"],
        "grid_cells": (gw - 1, gh - 1),
        "world_bounds": (round(min_x, 1), round(min_y, 1), round(max_x, 1), round(max_y, 1)),
        "quality_score": compiled.report.score,
        "quality_grade": compiled.report.grade,
    }

    lines = [
        "# -*- coding: utf-8 -*-",
        f'"""由 PY作图小助手「🧠 AI 地形设计器」自动生成的魔兽3 关卡逻辑坐标数据 ({doc["id"]})。',
        "",
        "可直接 import 到 src/trigger/ 业务逻辑中用于刷怪路径、Boss 刷新点、神坛触发区与英雄出生定位。",
        '"""',
        "from __future__ import annotations",
        "",
        "from typing import Any, Dict, List, Tuple",
        "",
        f"MAP_META: Dict[str, Any] = {meta_dict!r}",
        "",
        f"ZONES: Dict[str, Dict[str, Any]] = {zones_py!r}",
        "",
        f"ZONES_BY_ROLE: Dict[str, List[str]] = {zones_by_role!r}",
        "",
        f"CORRIDOR_PATHS: Dict[str, List[Tuple[float, float]]] = {corridor_paths!r}",
        "",
        f"SPAWN_POINTS: List[Dict[str, Any]] = {spawn_pts!r}",
        "",
        "",
        "def get_zone_center(zone_id: str) -> Tuple[float, float]:",
        "    z = ZONES[zone_id]",
        "    return (float(z['x']), float(z['y']))",
        "",
        "",
        "def get_zones_by_role(role: str) -> List[Dict[str, Any]]:",
        "    return [ZONES[zid] for zid in ZONES_BY_ROLE.get(role, ()) if zid in ZONES]",
        "",
        "",
        "def get_corridor_waypoints(corridor_id: str) -> List[Tuple[float, float]]:",
        "    return list(CORRIDOR_PATHS.get(corridor_id, ()))",
        "",
    ]
    code = "\n".join(lines)
    if out_py_path is not None:
        out_py_path.parent.mkdir(parents=True, exist_ok=True)
        out_py_path.write_text(code, encoding="utf-8")
    return code


# ---------------------------------------------------------------------------
# 多图层高清战略预览渲染（地貌 / 通行热力 / 高度等高线）
# ---------------------------------------------------------------------------

def render_design_preview_image(
    compiled: CompiledTerrainResult,
    *,
    mode: str = "terrain",  # "terrain" | "pathing" | "elevation" | "tactical"
    size: int = 512,
    draw_overlays: bool = True,
) -> Image.Image:
    """将编译后的地形结果以 NumPy 矢量化渲染为高质量 PIL Image（支持地貌阴影、通行热力、高度等高线与战术寻路流线 4 种视角）。"""
    w3e = compiled.w3e
    gw, gh = w3e.grid_w, w3e.grid_h

    gh_arr = np.asarray(w3e.ground_heights, dtype=np.float32).reshape(gh, gw)
    ft_arr = np.asarray(w3e.flags_and_texs, dtype=np.uint8).reshape(gh, gw)
    cl_arr = np.asarray(w3e.cliff_and_layers, dtype=np.uint8).reshape(gh, gw)
    layer_arr = (cl_arr & 0x0F).astype(np.int16)
    tex_arr = (ft_arr & 0x0F).astype(np.int32)
    is_water = (ft_arr & 0x40) != 0
    is_blight = (ft_arr & 0x20) != 0
    is_ramp = (ft_arr & 0x10) != 0

    z_arr = (gh_arr - 8192.0) * 0.25 + (layer_arr.astype(np.float32) - 2.0) * 128.0
    z_pad = np.pad(z_arr, 1, mode="edge")
    z_l = z_pad[1:-1, :-2]
    z_r = z_pad[1:-1, 2:]
    z_d = z_pad[:-2, 1:-1]
    z_u = z_pad[2:, 1:-1]
    shade = np.clip(1.0 + ((z_l - z_r) + (z_d - z_u)) / 360.0, 0.65, 1.28)

    l_pad = np.pad(layer_arr, 1, mode="edge")
    l_l = l_pad[1:-1, :-2]
    l_r = l_pad[1:-1, 2:]
    l_d = l_pad[:-2, 1:-1]
    l_u = l_pad[2:, 1:-1]

    if mode == "elevation":
        min_z = float(z_arr.min())
        max_z = float(z_arr.max())
        span = max(1.0, max_z - min_z)
        t = np.clip((z_arr - min_z) / span, 0.0, 1.0)
        r = np.empty((gh, gw), dtype=np.float32)
        g = np.empty((gh, gw), dtype=np.float32)
        b = np.empty((gh, gw), dtype=np.float32)
        m1 = t < 0.35
        m2 = (~m1) & (t < 0.70)
        m3 = t >= 0.70
        k1 = t[m1] / 0.35
        r[m1], g[m1], b[m1] = 34.0 + 30.0 * k1, 125.0 + 65.0 * k1, 75.0 + 20.0 * k1
        k2 = (t[m2] - 0.35) / 0.35
        r[m2], g[m2], b[m2] = 64.0 + 170.0 * k2, 190.0 - 20.0 * k2, 95.0 - 55.0 * k2
        k3 = (t[m3] - 0.70) / 0.30
        r[m3], g[m3], b[m3] = 234.0 + 18.0 * k3, 170.0 + 72.0 * k3, 40.0 + 195.0 * k3
        # 等高线微暗条纹增强高差读数
        contour = (np.abs(((z_arr - min_z) % 64.0) - 32.0) > 29.0) & (~is_water)
        r = np.where(contour, r * 0.86, r)
        g = np.where(contour, g * 0.86, g)
        b = np.where(contour, b * 0.86, b)
        r = np.where(is_water, 30.0, r)
        g = np.where(is_water, 120.0, g)
        b = np.where(is_water, 210.0, b)
        rgb = np.stack([r, g, b], axis=-1)
    elif mode == "pathing":
        cliff_block = (
            (np.abs(l_l - layer_arr) >= 1)
            | (np.abs(l_r - layer_arr) >= 1)
            | (np.abs(l_d - layer_arr) >= 1)
            | (np.abs(l_u - layer_arr) >= 1)
        ) & (~is_ramp)
        blocked = is_water | cliff_block
        rgb = np.empty((gh, gw, 3), dtype=np.float32)
        rgb[:] = (46.0, 178.0, 114.0)
        rgb[blocked] = (220.0, 56.0, 68.0)
        rgb[is_ramp] = (250.0, 204.0, 21.0)
    else:
        tile_rgbs = np.asarray(
            [tile_label_and_rgb(c, i)[1] for i, c in enumerate(w3e.ground_tiles or ["Ldrt"])],
            dtype=np.float32,
        )
        rgb = tile_rgbs[tex_arr % len(tile_rgbs)].copy()
        rgb[is_water] = (38.0, 134.0, 198.0)
        rgb[is_blight & (~is_water)] = (96.0, 78.0, 112.0)
        ramp_only = is_ramp & (~is_water) & (~is_blight)
        if np.any(ramp_only):
            rgb[ramp_only] = rgb[ramp_only] * 0.8 + np.array([46.0, 42.0, 24.0], dtype=np.float32)
        cliff_edge = (
            (l_l < layer_arr) | (l_r < layer_arr) | (l_d < layer_arr) | (l_u < layer_arr)
        ) & (~is_ramp)
        shade_eff = np.where(cliff_edge, shade * 0.62, shade)
        rgb = rgb * shade_eff[..., None]
        if mode == "tactical":
            # 战术流线底图：适度压暗常规地表，高亮悬崖轮廓与金色坡道以突出真实寻路流线
            rgb = rgb * 0.56
            rgb[cliff_edge] = (148.0, 163.0, 184.0)
            rgb[is_ramp] = (250.0, 204.0, 21.0)
            rgb[is_water] = (14.0, 74.0, 118.0)

    rgb_u8 = np.clip(rgb, 0.0, 255.0).astype(np.uint8)[::-1, :, :]  # 北在上
    img = Image.fromarray(rgb_u8, mode="RGB")

    out = img.resize((size, size), Image.Resampling.BILINEAR)
    if mode == "tactical":
        # 叠加真实 BFS 最短可行寻路流线（青色霓虹路径 + 方向箭头；断联对标红色虚线叉）
        draw_t = ImageDraw.Draw(out, "RGBA")
        sx_t = size / max(1.0, gw - 1)
        sy_t = size / max(1.0, gh - 1)
        w_mask = bytearray((ft_arr & 0x40).ravel().astype(np.bool_).tolist())
        r_mask = bytearray(gw * gh)
        zone_map_t = {z["id"]: z for z in compiled.expanded_zones}
        pairs_t: List[Tuple[str, str]] = []
        for a, b in compiled.doc.get("rules", {}).get("connect_zones") or []:
            if a in zone_map_t and b in zone_map_t:
                pairs_t.append((a, b))
        if not pairs_t:
            for c in compiled.expanded_corridors:
                if c["kind"] in ("road", "bridge") and c.get("from_zone") in zone_map_t and c.get("to_zone") in zone_map_t:
                    pairs_t.append((c["from_zone"], c["to_zone"]))
        for a, b in pairs_t:
            ga = _norm_to_grid(w3e, float(zone_map_t[a]["x"]), float(zone_map_t[a]["y"]))
            gb = _norm_to_grid(w3e, float(zone_map_t[b]["x"]), float(zone_map_t[b]["y"]))
            path_g = _bfs_shortest_path(w3e, w_mask, r_mask, (int(round(ga[0])), int(round(ga[1]))), (int(round(gb[0])), int(round(gb[1]))))
            if len(path_g) >= 2:
                pts_px = [(gx * sx_t, size - gy * sy_t) for gx, gy in path_g]
                draw_t.line(pts_px, fill=(34, 211, 238, 225), width=max(2, int(size / 140)))
                # 路径中点菱形战术流标
                mid = pts_px[len(pts_px) // 2]
                draw_t.ellipse((mid[0] - 4, mid[1] - 4, mid[0] + 4, mid[1] + 4), fill=(250, 204, 21, 240))
            else:
                pa = (ga[0] * sx_t, size - ga[1] * sy_t)
                pb = (gb[0] * sx_t, size - gb[1] * sy_t)
                draw_t.line([pa, pb], fill=(239, 68, 68, 220), width=3)
                mx_p, my_p = (pa[0] + pb[0]) * 0.5, (pa[1] + pb[1]) * 0.5
                draw_t.line([(mx_p - 7, my_p - 7), (mx_p + 7, my_p + 7)], fill=(255, 255, 255, 250), width=3)
                draw_t.line([(mx_p - 7, my_p + 7), (mx_p + 7, my_p - 7)], fill=(255, 255, 255, 250), width=3)
    if draw_overlays:
        draw = ImageDraw.Draw(out, "RGBA")
        sx = size / max(1.0, gw - 1)
        sy = size / max(1.0, gh - 1)

        def _w2px(wx: float, wy: float) -> Tuple[float, float]:
            gx_f, gy_f = w3e.world_to_grid(wx, wy)
            return gx_f * sx, size - gy_f * sy

        # 装饰物微点
        for d in compiled.doodads:
            x, y = _w2px(d.x, d.y)
            col = (24, 92, 42, 210) if d.type_id.endswith(("lt", "tr", "tw", "st")) else (196, 180, 148, 210)
            draw.ellipse((x - 2.2, y - 2.2, x + 2.2, y + 2.2), fill=col)

        # 出生点与单位
        for u in compiled.units:
            x, y = _w2px(u.x, u.y)
            col = (250, 204, 21, 245) if u.type_id == "sloc" else (59, 130, 246, 240)
            draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=col, outline=(15, 23, 42, 255), width=2)

        # 语义分区轮廓（支持 circle / rect / polygon）
        for z in compiled.expanded_zones:
            cx = float(z["x"]) * size
            cy = (1.0 - float(z["y"])) * size
            hx = str(z.get("color") or "#38BDF8").lstrip("#")
            rgb = (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)) if len(hx) == 6 else (56, 189, 248)
            if z["shape"] == "polygon" and isinstance(z.get("points"), list) and len(z["points"]) >= 3:
                poly_px = [(float(p[0]) * size, (1.0 - float(p[1])) * size) for p in z["points"]]
                draw.polygon(poly_px, outline=(*rgb, 220))
            elif z["shape"] == "circle":
                r = float(z["radius"]) * size
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(*rgb, 210), width=2)
            else:
                hw = float(z["w"]) * size * 0.5
                hh = float(z["h"]) * size * 0.5
                draw.rectangle((cx - hw, cy - hh, cx + hw, cy + hh), outline=(*rgb, 210), width=2)

    return out


def render_design_preview_png_bytes(
    compiled: CompiledTerrainResult,
    *,
    mode: str = "terrain",
    size: int = 512,
    draw_overlays: bool = True,
) -> bytes:
    im = render_design_preview_image(compiled, mode=mode, size=size, draw_overlays=draw_overlays)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def compare_compiled_results(comp_a: CompiledTerrainResult, comp_b: CompiledTerrainResult) -> Dict[str, Any]:
    """计算两套编译地形方案 A 与 B 的核心指标差值（B - A）及栅格变化率。"""
    sa, sb = comp_a.report.stats, comp_b.report.stats
    wa, wb = comp_a.w3e, comp_b.w3e
    changed_pct = 0.0
    if wa.grid_w == wb.grid_w and wa.grid_h == wb.grid_h:
        la = np.asarray(wa.cliff_and_layers, dtype=np.uint8) & 0x0F
        lb = np.asarray(wb.cliff_and_layers, dtype=np.uint8) & 0x0F
        ta = np.asarray(wa.flags_and_texs, dtype=np.uint8)
        tb = np.asarray(wb.flags_and_texs, dtype=np.uint8)
        changed = (la != lb) | (ta != tb)
        changed_pct = round(float(np.mean(changed)) * 100.0, 1)
    return {
        "delta_score": int(comp_b.report.score) - int(comp_a.report.score),
        "delta_doodads": int(sb.get("doodads", 0)) - int(sa.get("doodads", 0)),
        "delta_units": int(sb.get("units", 0)) - int(sa.get("units", 0)),
        "delta_ramps": int(sb.get("ramp_cells", 0)) - int(sa.get("ramp_cells", 0)),
        "delta_walkable_pct": round((float(sb.get("walkable_ratio", 0.0)) - float(sa.get("walkable_ratio", 0.0))) * 100.0, 1),
        "changed_cells_pct": changed_pct,
    }


def render_ab_diff_image(comp_a: CompiledTerrainResult, comp_b: CompiledTerrainResult, *, size: int = 340) -> Image.Image:
    """渲染方案 A 与 B 的地形差异热力图（高程/悬崖变化高亮品红，水体变化青色，地表纹理变化琥珀色）。"""
    wa, wb = comp_a.w3e, comp_b.w3e
    if wa.grid_w != wb.grid_w or wa.grid_h != wb.grid_h:
        return render_design_preview_image(comp_b, mode="terrain", size=size, draw_overlays=False)
    gw, gh = wa.grid_w, wa.grid_h
    base_im = render_design_preview_image(comp_b, mode="terrain", size=gw, draw_overlays=False)
    rgb = np.asarray(base_im, dtype=np.float32) * 0.45  # 暗化底图以凸显差异

    la = (np.asarray(wa.cliff_and_layers, dtype=np.uint8).reshape(gh, gw) & 0x0F)[::-1, :]
    lb = (np.asarray(wb.cliff_and_layers, dtype=np.uint8).reshape(gh, gw) & 0x0F)[::-1, :]
    fta = np.asarray(wa.flags_and_texs, dtype=np.uint8).reshape(gh, gw)[::-1, :]
    ftb = np.asarray(wb.flags_and_texs, dtype=np.uint8).reshape(gh, gw)[::-1, :]

    tex_diff = (fta & 0x0F) != (ftb & 0x0F)
    water_diff = ((fta & 0x40) != (ftb & 0x40))
    cliff_diff = (la != lb)
    ramp_diff = ((fta & 0x10) != (ftb & 0x10))

    rgb[tex_diff] = (245.0, 158.0, 11.0)    # 琥珀：纹理变更
    rgb[water_diff] = (6.0, 182.0, 212.0)   # 青色：水体变更
    rgb[cliff_diff] = (236.0, 72.0, 153.0)  # 品红：悬崖层级变更
    rgb[ramp_diff] = (250.0, 204.0, 21.0)   # 亮黄：斜坡变更

    out = Image.fromarray(np.clip(rgb, 0.0, 255.0).astype(np.uint8), mode="RGB")
    return out.resize((size, size), Image.Resampling.NEAREST)


def export_inspection_package(
    compiled: CompiledTerrainResult,
    out_dir: Path,
    *,
    size: int = 768,
) -> Dict[str, str]:
    """一键导出多视角视觉质检包（地貌/通行/高度 PNG + 评分 JSON + 语义设计稿），供人工审阅或外部多模态 AI 验收。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    p_terrain = out_dir / "01_terrain.png"
    p_pathing = out_dir / "02_pathing.png"
    p_elev = out_dir / "03_elevation.png"
    p_tactical = out_dir / "04_tactical.png"
    p_report = out_dir / "quality_report.json"
    p_doc = out_dir / "design.terrain.json"

    render_design_preview_image(compiled, mode="terrain", size=size, draw_overlays=True).save(p_terrain, format="PNG")
    render_design_preview_image(compiled, mode="pathing", size=size, draw_overlays=True).save(p_pathing, format="PNG")
    render_design_preview_image(compiled, mode="elevation", size=size, draw_overlays=True).save(p_elev, format="PNG")
    render_design_preview_image(compiled, mode="tactical", size=size, draw_overlays=True).save(p_tactical, format="PNG")
    p_report.write_text(json.dumps(compiled.report.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    p_doc.write_text(json.dumps(compiled.doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "out_dir": str(out_dir),
        "terrain_png": str(p_terrain),
        "pathing_png": str(p_pathing),
        "elevation_png": str(p_elev),
        "tactical_png": str(p_tactical),
        "report_json": str(p_report),
        "design_json": str(p_doc),
    }


# ---------------------------------------------------------------------------
# 安全审批写入真实地图 Lni 目录 + 多版本历史快照回滚
# ---------------------------------------------------------------------------

_ROLLBACK_FILES = ("war3map.w3e", "war3map.wpm", "war3map.doo", "war3mapUnits.doo", "war3map.w3r")
_MAX_HISTORY_SNAPSHOTS = 12


def _rollback_dir(map_lni_dir: Path) -> Path:
    return map_lni_dir / ".ai_terrain_rollback"


def _rollback_history_dir(map_lni_dir: Path) -> Path:
    return _rollback_dir(map_lni_dir) / "history"


def has_rollback_snapshot(map_lni_dir: Optional[Path]) -> bool:
    if map_lni_dir is None:
        return False
    rb = _rollback_dir(map_lni_dir)
    if rb.is_dir() and (rb / "war3map.w3e").is_file():
        return True
    hist = _rollback_history_dir(map_lni_dir)
    return hist.is_dir() and any((p / "war3map.w3e").is_file() for p in hist.iterdir() if p.is_dir())


def list_rollback_snapshots(map_lni_dir: Optional[Path]) -> List[Dict[str, Any]]:
    """列出地图 Lni 目录下所有可用历史回滚快照（按时间倒序）。"""
    if map_lni_dir is None:
        return []
    out: List[Dict[str, Any]] = []
    hist = _rollback_history_dir(map_lni_dir)
    if hist.is_dir():
        for d in sorted(hist.iterdir(), key=lambda p: p.name, reverse=True):
            if not d.is_dir() or not (d / "war3map.w3e").is_file():
                continue
            meta_p = d / "meta.json"
            meta: Dict[str, Any] = {}
            if meta_p.is_file():
                try:
                    meta = json.loads(meta_p.read_text(encoding="utf-8"))
                except Exception:
                    meta = {}
            out.append({
                "snapshot_id": d.name,
                "timestamp": str(meta.get("timestamp") or d.name),
                "design_id": str(meta.get("design_id") or ""),
                "design_name": str(meta.get("design_name") or ""),
                "score": int(meta.get("score", 0)),
                "grade": str(meta.get("grade") or ""),
                "path": str(d),
            })
    rb = _rollback_dir(map_lni_dir)
    if not out and rb.is_dir() and (rb / "war3map.w3e").is_file():
        out.append({
            "snapshot_id": "latest",
            "timestamp": "最近一次写入前",
            "design_id": "",
            "design_name": "默认快照",
            "score": 0,
            "grade": "",
            "path": str(rb),
        })
    return out


def apply_compiled_to_map_dir(
    compiled: CompiledTerrainResult,
    map_lni_dir: Path,
    *,
    project_root: Optional[Path] = None,
    backup_for_rollback: bool = True,
) -> Dict[str, Any]:
    """将审批通过的 AI 地形编译结果安全写入 Lni 地图目录（写入前自动保存最新与历史时间戳快照供回滚）。"""
    map_dir = map_lni_dir / "map"
    map_dir.mkdir(parents=True, exist_ok=True)
    snap_id = ""

    if backup_for_rollback:
        rb = _rollback_dir(map_lni_dir)
        rb.mkdir(parents=True, exist_ok=True)
        for fn in _ROLLBACK_FILES:
            src = map_dir / fn
            dst = rb / fn
            if src.is_file():
                shutil.copy2(src, dst)
            elif dst.is_file():
                dst.unlink()

        if (map_dir / "war3map.w3e").is_file():
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
            did = str(compiled.doc.get("id") or "terrain")
            snap_id = f"{ts}_{did}"
            hist_dir = _rollback_history_dir(map_lni_dir)
            snap_dir = hist_dir / snap_id
            snap_dir.mkdir(parents=True, exist_ok=True)
            for fn in _ROLLBACK_FILES:
                src = map_dir / fn
                if src.is_file():
                    shutil.copy2(src, snap_dir / fn)
            meta = {
                "snapshot_id": snap_id,
                "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "design_id": did,
                "design_name": str(compiled.doc.get("name") or did),
                "score": compiled.report.score,
                "grade": compiled.report.grade,
            }
            (snap_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            # 清理超出上限的旧快照
            all_snaps = sorted((p for p in hist_dir.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)
            for stale in all_snaps[_MAX_HISTORY_SNAPSHOTS:]:
                shutil.rmtree(stale, ignore_errors=True)

    save_w3e(map_dir / "war3map.w3e", compiled.w3e)
    save_doodads_doo(map_dir / "war3map.doo", compiled.doodads)
    save_units_doo(map_dir / "war3mapUnits.doo", compiled.units)
    save_w3r(map_dir / "war3map.w3r", compiled.regions)
    try:
        sync_war3map_j_units(map_lni_dir, compiled.units)
    except Exception:
        pass
    if project_root is not None:
        try:
            export_placed_units_json(project_root, map_lni_dir.name, compiled.units)
            export_regions_json(project_root, map_lni_dir.name, compiled.regions)
        except Exception:
            pass

    return {
        "ok": True,
        "map_dir": str(map_dir),
        "rollback_saved": backup_for_rollback,
        "snapshot_id": snap_id,
        "report": compiled.report.to_dict(),
    }


def rollback_map_snapshot(
    map_lni_dir: Path,
    *,
    snapshot_id: str = "",
    project_root: Optional[Path] = None,
) -> Tuple[bool, str]:
    """将地图 Lni 文件原子恢复到指定历史快照（空字符串表示最近一次写入前快照）。"""
    rb = _rollback_dir(map_lni_dir)
    if snapshot_id and snapshot_id != "latest":
        cand = _rollback_history_dir(map_lni_dir) / snapshot_id
        if cand.is_dir() and (cand / "war3map.w3e").is_file():
            rb = cand
    map_dir = map_lni_dir / "map"
    if not rb.is_dir() or not (rb / "war3map.w3e").is_file():
        return False, "未找到可回滚的历史地形快照。"
    restored = 0
    for fn in _ROLLBACK_FILES:
        src = rb / fn
        dst = map_dir / fn
        if src.is_file():
            shutil.copy2(src, dst)
            restored += 1
    if project_root is not None:
        try:
            units = load_units_doo(map_dir / "war3mapUnits.doo") if (map_dir / "war3mapUnits.doo").is_file() else []
            regions = load_w3r(map_dir / "war3map.w3r") if (map_dir / "war3map.w3r").is_file() else []
            export_placed_units_json(project_root, map_lni_dir.name, units)
            export_regions_json(project_root, map_lni_dir.name, regions)
        except Exception:
            pass
    tag = f"（快照 {snapshot_id}）" if snapshot_id else ""
    return True, f"已回滚恢复 {restored} 个地图核心文件{tag}（w3e / wpm / doo / w3r）。"


def load_map_base_context(map_lni_dir: Optional[Path]) -> Tuple[Optional[W3eMap], List[PlacedDoodad], List[PlacedUnit], List[MapRegion]]:
    """从 Lni 地图目录读取现有底图与对象，供编译与预览复用。"""
    if map_lni_dir is None:
        return None, [], [], []
    map_dir = map_lni_dir / "map"
    w3e_path = map_dir / "war3map.w3e"
    if not w3e_path.is_file():
        return None, [], [], []
    w3e = load_w3e(w3e_path)
    doodads = load_doodads_doo(map_dir / "war3map.doo") if (map_dir / "war3map.doo").is_file() else []
    units = load_units_doo(map_dir / "war3mapUnits.doo") if (map_dir / "war3mapUnits.doo").is_file() else []
    regions = load_w3r(map_dir / "war3map.w3r") if (map_dir / "war3map.w3r").is_file() else []
    return w3e, doodads, units, regions
