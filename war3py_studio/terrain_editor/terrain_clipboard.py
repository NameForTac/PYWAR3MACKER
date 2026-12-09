"""魔兽3 地形选区（矩形框选 / 魔棒泛洪）与区域复制/旋转/镜像/粘贴引擎。"""

from __future__ import annotations

import copy
from collections import deque
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .store import PlacedDoodad, PlacedUnit, W3eMap


@dataclass
class TerrainPatch:
    """地形剪贴板数据块（相对坐标 0..width-1, 0..height-1）。"""

    width: int
    height: int
    origin_gx: int
    origin_gy: int
    # (dx, dy) -> (ground_height, water_raw, flags_and_tex, detail, cliff_and_layer)
    vertices: Dict[Tuple[int, int], Tuple[int, int, int, int, int]] = field(default_factory=dict)
    # 32x32 WPM 手刷覆盖位：(pdx, pdy) -> flag (0..254)
    wpm_cells: Dict[Tuple[int, int], int] = field(default_factory=dict)
    # 相对于选区中心的世界偏移单位/装饰物
    units: List[PlacedUnit] = field(default_factory=list)
    doodads: List[PlacedDoodad] = field(default_factory=list)

    @property
    def vertex_count(self) -> int:
        return len(self.vertices)


def rect_select_vertices(
    w3e: W3eMap,
    gx0: float,
    gy0: float,
    gx1: float,
    gy1: float,
) -> Set[Tuple[int, int]]:
    """根据起止网格坐标框选矩形内的所有 W3E 顶点。"""
    x0 = max(0, min(w3e.grid_w - 1, int(round(min(gx0, gx1)))))
    x1 = max(0, min(w3e.grid_w - 1, int(round(max(gx0, gx1)))))
    y0 = max(0, min(w3e.grid_h - 1, int(round(min(gy0, gy1)))))
    y1 = max(0, min(w3e.grid_h - 1, int(round(max(gy0, gy1)))))
    out: Set[Tuple[int, int]] = set()
    for gy in range(y0, y1 + 1):
        for gx in range(x0, x1 + 1):
            out.add((gx, gy))
    return out


def _point_on_segment(px: float, py: float, x1: float, y1: float, x2: float, y2: float, eps: float = 0.25) -> bool:
    dx = x2 - x1
    dy = y2 - y1
    seg_len2 = dx * dx + dy * dy
    if seg_len2 <= 1e-9:
        return (px - x1) ** 2 + (py - y1) ** 2 <= eps * eps
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / seg_len2))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return (px - proj_x) ** 2 + (py - proj_y) ** 2 <= eps * eps


def polygon_select_vertices(
    w3e: W3eMap,
    polygon_grid_pts: Sequence[Tuple[float, float]],
) -> Set[Tuple[int, int]]:
    """钢笔 / 自由套索闭合选区：选中闭合多边形内部（含边界）的所有 W3E 顶点。"""
    pts = [(float(p[0]), float(p[1])) for p in polygon_grid_pts]
    n = len(pts)
    if n == 0:
        return set()
    if n == 1:
        gx, gy = int(round(pts[0][0])), int(round(pts[0][1]))
        return {(gx, gy)} if w3e.in_bounds(gx, gy) else set()
    if n == 2:
        return rect_select_vertices(w3e, pts[0][0], pts[0][1], pts[1][0], pts[1][1])

    min_x = max(0, min(w3e.grid_w - 1, int(min(p[0] for p in pts)) - 1))
    max_x = max(0, min(w3e.grid_w - 1, int(max(p[0] for p in pts)) + 1))
    min_y = max(0, min(w3e.grid_h - 1, int(min(p[1] for p in pts)) - 1))
    max_y = max(0, min(w3e.grid_h - 1, int(max(p[1] for p in pts)) + 1))

    edges = [(pts[i][0], pts[i][1], pts[(i + 1) % n][0], pts[(i + 1) % n][1]) for i in range(n)]
    out: Set[Tuple[int, int]] = set()
    for gy in range(min_y, max_y + 1):
        py = float(gy)
        for gx in range(min_x, max_x + 1):
            px = float(gx)
            inside = False
            on_edge = False
            for x1, y1, x2, y2 in edges:
                if _point_on_segment(px, py, x1, y1, x2, y2):
                    on_edge = True
                    break
                if (y1 > py) != (y2 > py):
                    x_inter = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
                    if px < x_inter:
                        inside = not inside
            if on_edge or inside:
                out.add((gx, gy))
    return out


def magic_wand_select_vertices(
    w3e: W3eMap,
    start_gx: float,
    start_gy: float,
    *,
    mode: str = "tex_and_layer",
    height_tolerance: int = 128,
    max_vertices: int = 65536,
) -> Set[Tuple[int, int]]:
    """魔棒泛洪选取：从点击顶点出发，按四邻域选中相连的同类地形顶点。

    mode:
        - "tex_and_layer": 同地表纹理 + 同悬崖层高 + 同水面状态（默认）
        - "tex": 同地表纹理
        - "layer": 同悬崖层高
        - "height": 地面高度与起始点差值 <= height_tolerance
    """
    sx = int(round(start_gx))
    sy = int(round(start_gy))
    if not w3e.in_bounds(sx, sy):
        return set()

    s_idx = w3e.idx(sx, sy)
    s_tex = w3e.flags_and_texs[s_idx] & 0x0F
    s_water = bool(w3e.flags_and_texs[s_idx] & 0x40)
    s_layer = w3e.cliff_and_layers[s_idx] & 0x0F
    s_h = w3e.ground_heights[s_idx]
    tol = max(0, int(height_tolerance))

    def _matches(gx: int, gy: int) -> bool:
        i = w3e.idx(gx, gy)
        if mode == "tex":
            return (w3e.flags_and_texs[i] & 0x0F) == s_tex
        if mode == "layer":
            return (w3e.cliff_and_layers[i] & 0x0F) == s_layer
        if mode == "height":
            return abs(w3e.ground_heights[i] - s_h) <= tol
        # 默认 tex_and_layer
        return (
            (w3e.flags_and_texs[i] & 0x0F) == s_tex
            and (w3e.cliff_and_layers[i] & 0x0F) == s_layer
            and bool(w3e.flags_and_texs[i] & 0x40) == s_water
        )

    visited: Set[Tuple[int, int]] = {(sx, sy)}
    q: deque[Tuple[int, int]] = deque([(sx, sy)])
    gw, gh = w3e.grid_w, w3e.grid_h
    while q and len(visited) < max_vertices:
        cx, cy = q.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < gw and 0 <= ny < gh and (nx, ny) not in visited:
                if _matches(nx, ny):
                    visited.add((nx, ny))
                    q.append((nx, ny))
                    if len(visited) >= max_vertices:
                        break
    return visited


def copy_terrain_patch(
    w3e: W3eMap,
    selected_verts: Iterable[Tuple[int, int]],
    *,
    units: Optional[Sequence[PlacedUnit]] = None,
    doodads: Optional[Sequence[PlacedDoodad]] = None,
    include_units: bool = False,
    include_doodads: bool = False,
) -> Optional[TerrainPatch]:
    """从 W3eMap 中提取选中顶点的完整地形数据（及可选单位/装饰物）到 TerrainPatch。"""
    valid = [(gx, gy) for gx, gy in selected_verts if w3e.in_bounds(gx, gy)]
    if not valid:
        return None

    min_x = min(p[0] for p in valid)
    max_x = max(p[0] for p in valid)
    min_y = min(p[1] for p in valid)
    max_y = max(p[1] for p in valid)
    pw = max_x - min_x + 1
    ph = max_y - min_y + 1
    vset = set(valid)

    verts_data: Dict[Tuple[int, int], Tuple[int, int, int, int, int]] = {}
    for gx, gy in valid:
        i = w3e.idx(gx, gy)
        verts_data[(gx - min_x, gy - min_y)] = (
            w3e.ground_heights[i],
            w3e.water_raws[i],
            w3e.flags_and_texs[i],
            w3e.details[i],
            w3e.cliff_and_layers[i],
        )

    # 提取选区内的 32x32 WPM 手刷覆盖位
    wpm_cells: Dict[Tuple[int, int], int] = {}
    if w3e.wpm_override is not None and len(w3e.wpm_override) == w3e.wpm_w * w3e.wpm_h:
        ov = w3e.wpm_override
        wpm_w, wpm_h = w3e.wpm_w, w3e.wpm_h
        for gx, gy in valid:
            if gx >= w3e.grid_w - 1 or gy >= w3e.grid_h - 1:
                continue
            # 单元格 (gx, gy) 归属于选区（左下顶点在选区内）
            base_px = gx * 4
            base_py = gy * 4
            rel_bx = (gx - min_x) * 4
            rel_by = (gy - min_y) * 4
            for sub_y in range(4):
                py = base_py + sub_y
                if not (0 <= py < wpm_h):
                    continue
                for sub_x in range(4):
                    px = base_px + sub_x
                    if not (0 <= px < wpm_w):
                        continue
                    val = ov[py * wpm_w + px]
                    if val != 0xFF:
                        wpm_cells[(rel_bx + sub_x, rel_by + sub_y)] = val

    # 计算选区几何中心世界坐标，用于归一化区域内单位与装饰物的相对位置
    cx_g = (min_x + max_x) * 0.5
    cy_g = (min_y + max_y) * 0.5
    cx_w, cy_w = w3e.grid_to_world(cx_g, cy_g)

    copied_units: List[PlacedUnit] = []
    if include_units and units:
        for u in units:
            ugx, ugy = w3e.world_to_grid(u.x, u.y)
            if (int(round(ugx)), int(round(ugy))) in vset:
                uc = copy.deepcopy(u)
                uc.x = u.x - cx_w
                uc.y = u.y - cy_w
                copied_units.append(uc)

    copied_doodads: List[PlacedDoodad] = []
    if include_doodads and doodads:
        for d in doodads:
            dgx, dgy = w3e.world_to_grid(d.x, d.y)
            if (int(round(dgx)), int(round(dgy))) in vset:
                dc = copy.deepcopy(d)
                dc.x = d.x - cx_w
                dc.y = d.y - cy_w
                copied_doodads.append(dc)

    return TerrainPatch(
        width=pw,
        height=ph,
        origin_gx=min_x,
        origin_gy=min_y,
        vertices=verts_data,
        wpm_cells=wpm_cells,
        units=copied_units,
        doodads=copied_doodads,
    )


def transform_terrain_patch(
    patch: TerrainPatch,
    *,
    rotate_cw_steps: int = 0,
    flip_x: bool = False,
    flip_y: bool = False,
) -> TerrainPatch:
    """对地形剪贴板执行水平/垂直镜像与 90° 顺时针旋转（返回新对象，不修改原剪贴板）。"""
    rot = int(rotate_cw_steps) % 4
    w, h = patch.width, patch.height

    def _xform_xy(x: int, y: int, max_w: int, max_h: int) -> Tuple[int, int]:
        nx, ny = x, y
        if flip_x:
            nx = (max_w - 1) - nx
        if flip_y:
            ny = (max_h - 1) - ny
        cw, ch = max_w, max_h
        for _ in range(rot):
            # 在标准数学坐标系（X向右、Y向上）中，顺时针 90°: (x, y) -> (y, cw - 1 - x)
            nx, ny = ny, (cw - 1) - nx
            cw, ch = ch, cw
        return nx, ny

    def _xform_world_offset(dx: float, dy: float, ang_deg: float) -> Tuple[float, float, float]:
        nx, ny, na = dx, dy, ang_deg
        if flip_x:
            nx = -nx
            na = (180.0 - na) % 360.0
        if flip_y:
            ny = -ny
            na = (-na) % 360.0
        for _ in range(rot):
            nx, ny = ny, -nx
            na = (na - 90.0) % 360.0
        return nx, ny, na

    new_w, new_h = (h, w) if (rot % 2 == 1) else (w, h)
    new_verts: Dict[Tuple[int, int], Tuple[int, int, int, int, int]] = {}
    for (vx, vy), data in patch.vertices.items():
        nx, ny = _xform_xy(vx, vy, w, h)
        new_verts[(nx, ny)] = data

    new_wpm: Dict[Tuple[int, int], int] = {}
    if patch.wpm_cells:
        pw_m, ph_m = max(1, (w - 1) * 4), max(1, (h - 1) * 4)
        for (px, py), val in patch.wpm_cells.items():
            if 0 <= px < pw_m and 0 <= py < ph_m:
                npx, npy = _xform_xy(px, py, pw_m, ph_m)
                new_wpm[(npx, npy)] = val

    new_units: List[PlacedUnit] = []
    for u in patch.units:
        uc = copy.deepcopy(u)
        uc.x, uc.y, uc.angle_deg = _xform_world_offset(u.x, u.y, u.angle_deg)
        new_units.append(uc)

    new_doodads: List[PlacedDoodad] = []
    for d in patch.doodads:
        dc = copy.deepcopy(d)
        dc.x, dc.y, dc.angle_deg = _xform_world_offset(d.x, d.y, d.angle_deg)
        new_doodads.append(dc)

    return TerrainPatch(
        width=new_w,
        height=new_h,
        origin_gx=patch.origin_gx,
        origin_gy=patch.origin_gy,
        vertices=new_verts,
        wpm_cells=new_wpm,
        units=new_units,
        doodads=new_doodads,
    )


def paste_terrain_patch(
    w3e: W3eMap,
    patch: TerrainPatch,
    target_center_gx: float,
    target_center_gy: float,
    *,
    paste_height: bool = True,
    paste_cliff: bool = True,
    paste_tex: bool = True,
    paste_water: bool = True,
    paste_flags: bool = True,
    paste_wpm: bool = True,
    units_dst: Optional[List[PlacedUnit]] = None,
    doodads_dst: Optional[List[PlacedDoodad]] = None,
    paste_units: bool = False,
    paste_doodads: bool = False,
) -> Tuple[int, int, int]:
    """将 TerrainPatch 粘贴到目标中心点，返回 (修改顶点数, 粘贴单位数, 粘贴装饰物数)。"""
    base_gx = int(round(target_center_gx - (patch.width - 1) * 0.5))
    base_gy = int(round(target_center_gy - (patch.height - 1) * 0.5))

    mod_verts = 0
    for (dx, dy), (gh, wr, ft, dt, cl) in patch.vertices.items():
        gx = base_gx + dx
        gy = base_gy + dy
        if not w3e.in_bounds(gx, gy):
            continue
        i = w3e.idx(gx, gy)
        if paste_height:
            w3e.ground_heights[i] = gh
        if paste_cliff:
            w3e.cliff_and_layers[i] = cl
        cur_ft = w3e.flags_and_texs[i]
        if paste_tex:
            cur_ft = (cur_ft & 0xF0) | (ft & 0x0F)
            w3e.details[i] = (w3e.details[i] & 0xE0) | (dt & 0x1F)
        if paste_water:
            w3e.water_raws[i] = wr
            cur_ft = (cur_ft & ~0x40) | (ft & 0x40)
        if paste_flags:
            cur_ft = (cur_ft & ~0xB0) | (ft & 0xB0)
        w3e.flags_and_texs[i] = cur_ft
        if paste_cliff:
            w3e.details[i] = (w3e.details[i] & 0x1F) | (dt & 0xE0)
        mod_verts += 1

    if paste_wpm and patch.wpm_cells:
        base_px = base_gx * 4
        base_py = base_gy * 4
        for (pdx, pdy), flag in patch.wpm_cells.items():
            w3e.set_wpm_override(base_px + pdx, base_py + pdy, flag)

    # 对齐到整数粘贴中心的世界坐标
    dst_cx_g = base_gx + (patch.width - 1) * 0.5
    dst_cy_g = base_gy + (patch.height - 1) * 0.5
    dst_cx_w, dst_cy_w = w3e.grid_to_world(dst_cx_g, dst_cy_g)

    pasted_u = 0
    if paste_units and units_dst is not None and patch.units:
        next_cid = max((u.creation_id for u in units_dst), default=0) + 1
        for u0 in patch.units:
            u = copy.deepcopy(u0)
            u.x = round(dst_cx_w + u0.x, 1)
            u.y = round(dst_cy_w + u0.y, 1)
            u.creation_id = next_cid
            next_cid += 1
            units_dst.append(u)
            pasted_u += 1

    pasted_d = 0
    if paste_doodads and doodads_dst is not None and patch.doodads:
        next_cid = max((d.creation_id for d in doodads_dst), default=0) + 1
        for d0 in patch.doodads:
            d = copy.deepcopy(d0)
            d.x = round(dst_cx_w + d0.x, 1)
            d.y = round(dst_cy_w + d0.y, 1)
            d.creation_id = next_cid
            next_cid += 1
            doodads_dst.append(d)
            pasted_d += 1

    return mod_verts, pasted_u, pasted_d
