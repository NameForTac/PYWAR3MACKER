"""场景选中单位与装饰物的群组几何变换、对称镜像克隆、对齐分布与编队算法（纯数据操作，零 UI 耦合）。"""

from __future__ import annotations

import copy
import math
import random
from typing import Callable, List, Optional, Tuple

from .store import PlacedDoodad, PlacedUnit, W3eMap

SceneObj = PlacedUnit | PlacedDoodad


def _bounds_center(objs: List[SceneObj]) -> Tuple[float, float]:
    xs = [o.x for o in objs]
    ys = [o.y for o in objs]
    return (min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5


def _snap_z(objs: List[SceneObj], w3e: Optional[W3eMap], sample_z: Callable[[float, float], float]) -> None:
    if w3e is None:
        return
    for o in objs:
        gx, gy = w3e.world_to_grid(o.x, o.y)
        o.z = round(sample_z(gx, gy), 1)


def mirror_in_place(
    objs: List[SceneObj],
    axis: str,
    w3e: Optional[W3eMap],
    sample_z: Callable[[float, float], float],
    keep_z: bool = True,
) -> None:
    """原地镜像翻转：axis='x' 左右镜像（< 变 >），axis='y' 上下镜像，同步镜像朝向角。"""
    if not objs:
        return
    cx, cy = _bounds_center(objs)
    for o in objs:
        if axis == "x":
            o.x = round(2.0 * cx - o.x, 1)
            o.angle_deg = round((180.0 - o.angle_deg) % 360.0, 1)
        else:
            o.y = round(2.0 * cy - o.y, 1)
            o.angle_deg = round((-o.angle_deg) % 360.0, 1)
    if not keep_z:
        _snap_z(objs, w3e, sample_z)


def rotate_group(
    objs: List[SceneObj],
    delta_deg: float,
    w3e: Optional[W3eMap],
    sample_z: Callable[[float, float], float],
    pivot: Optional[Tuple[float, float]] = None,
    keep_z: bool = True,
) -> None:
    """绕质心（或指定原点）整体旋转 delta_deg（逆时针为正），同步旋转自身朝向。"""
    if not objs:
        return
    cx, cy = pivot if pivot is not None else _bounds_center(objs)
    rad = math.radians(delta_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    for o in objs:
        dx, dy = o.x - cx, o.y - cy
        o.x = round(cx + dx * ca - dy * sa, 1)
        o.y = round(cy + dx * sa + dy * ca, 1)
        o.angle_deg = round((o.angle_deg + delta_deg) % 360.0, 1)
    if not keep_z:
        _snap_z(objs, w3e, sample_z)


def scale_group_spacing(
    objs: List[SceneObj],
    factor: float,
    w3e: Optional[W3eMap],
    sample_z: Callable[[float, float], float],
    keep_z: bool = True,
) -> None:
    """按比例聚拢/散开群组间距（保持队形形状与模型尺寸不变）。"""
    if len(objs) < 2:
        return
    cx, cy = _bounds_center(objs)
    for o in objs:
        o.x = round(cx + (o.x - cx) * factor, 1)
        o.y = round(cy + (o.y - cy) * factor, 1)
    if not keep_z:
        _snap_z(objs, w3e, sample_z)


def mirror_clone(
    u_src: List[PlacedUnit],
    d_src: List[PlacedDoodad],
    mode: str,
    next_u_cid: int,
    next_d_cid: int,
    w3e: Optional[W3eMap],
    sample_z: Callable[[float, float], float],
    pivot: Tuple[float, float] = (0.0, 0.0),
    keep_z: bool = True,
) -> Tuple[List[PlacedUnit], List[PlacedDoodad]]:
    """
    对称镜像克隆（支持对战/MOBA 地图快速对称）：
      - 'map_x': 以地图中心 X (或 pivot[0]) 左右镜像克隆 1 份
      - 'map_y': 以地图中心 Y (或 pivot[1]) 上下镜像克隆 1 份
      - 'point180': 以地图中心点 180° 中心对称克隆 1 份
      - 'quad4': 以地图中心四象限对称克隆 3 份（共组成 4 象限完全对称）
    """
    px, py = pivot
    transforms: List[Tuple[int, int, str]] = []
    if mode == "map_x":
        transforms = [(-1, 1, "x")]
    elif mode == "map_y":
        transforms = [(1, -1, "y")]
    elif mode == "point180":
        transforms = [(-1, -1, "rot180")]
    elif mode == "quad4":
        transforms = [(-1, 1, "x"), (1, -1, "y"), (-1, -1, "rot180")]

    new_u: List[PlacedUnit] = []
    new_d: List[PlacedDoodad] = []
    for sx, sy, ang_mode in transforms:
        for u0 in u_src:
            u = copy.deepcopy(u0)
            u.x = round(px + (u.x - px) * sx, 1)
            u.y = round(py + (u.y - py) * sy, 1)
            if ang_mode == "x":
                u.angle_deg = round((180.0 - u.angle_deg) % 360.0, 1)
            elif ang_mode == "y":
                u.angle_deg = round((-u.angle_deg) % 360.0, 1)
            else:
                u.angle_deg = round((u.angle_deg + 180.0) % 360.0, 1)
            u.creation_id = next_u_cid
            next_u_cid += 1
            new_u.append(u)
        for d0 in d_src:
            d = copy.deepcopy(d0)
            d.x = round(px + (d.x - px) * sx, 1)
            d.y = round(py + (d.y - py) * sy, 1)
            if ang_mode == "x":
                d.angle_deg = round((180.0 - d.angle_deg) % 360.0, 1)
            elif ang_mode == "y":
                d.angle_deg = round((-d.angle_deg) % 360.0, 1)
            else:
                d.angle_deg = round((d.angle_deg + 180.0) % 360.0, 1)
            d.creation_id = next_d_cid
            next_d_cid += 1
            new_d.append(d)

    if not keep_z:
        _snap_z(new_u + new_d, w3e, sample_z)
    return new_u, new_d


def align_or_distribute(
    objs: List[SceneObj],
    mode: str,
    w3e: Optional[W3eMap],
    sample_z: Callable[[float, float], float],
    keep_z: bool = True,
) -> None:
    """对齐与等距分布：align_x / align_y / dist_x / dist_y / snap_64 / snap_128。"""
    if not objs:
        return
    if mode == "align_y":
        avg_y = round(sum(o.y for o in objs) / len(objs), 1)
        for o in objs:
            o.y = avg_y
    elif mode == "align_x":
        avg_x = round(sum(o.x for o in objs) / len(objs), 1)
        for o in objs:
            o.x = avg_x
    elif mode == "dist_x" and len(objs) >= 3:
        ordered = sorted(objs, key=lambda o: o.x)
        x0, x1 = ordered[0].x, ordered[-1].x
        step = (x1 - x0) / (len(ordered) - 1)
        for i, o in enumerate(ordered):
            o.x = round(x0 + step * i, 1)
    elif mode == "dist_y" and len(objs) >= 3:
        ordered = sorted(objs, key=lambda o: o.y)
        y0, y1 = ordered[0].y, ordered[-1].y
        step = (y1 - y0) / (len(ordered) - 1)
        for i, o in enumerate(ordered):
            o.y = round(y0 + step * i, 1)
    elif mode in ("snap_64", "snap_128"):
        g = 64.0 if mode == "snap_64" else 128.0
        for o in objs:
            o.x = round(round(o.x / g) * g, 1)
            o.y = round(round(o.y / g) * g, 1)
    if not keep_z:
        _snap_z(objs, w3e, sample_z)


def arrange_formation(
    objs: List[SceneObj],
    mode: str,
    spacing: float,
    w3e: Optional[W3eMap],
    sample_z: Callable[[float, float], float],
    keep_z: bool = True,
) -> None:
    """
    一键编队与朝向调整：
      - 'grid': 按方阵整齐排列
      - 'ring': 围成圆环并面向圆心
      - 'face_in': 保持位置，全部面向群组中心
      - 'face_out': 保持位置，全部背向群组中心
      - 'jitter': 随机微调位置(±36)/朝向/缩放(0.9~1.1)，让阵型变自然
      - 'ground': 重新贴合当前地面高度 Z
    """
    if not objs:
        return
    cx, cy = _bounds_center(objs)
    sp = max(48.0, float(spacing))
    n = len(objs)
    if mode == "grid":
        cols = max(1, int(math.ceil(math.sqrt(n))))
        rows = int(math.ceil(n / cols))
        x0 = cx - (cols - 1) * sp * 0.5
        y0 = cy - (rows - 1) * sp * 0.5
        for i, o in enumerate(objs):
            r, c = divmod(i, cols)
            o.x = round(x0 + c * sp, 1)
            o.y = round(y0 + r * sp, 1)
    elif mode == "ring":
        rad = max(sp * 0.8, (n * sp) / (2.0 * math.pi))
        for i, o in enumerate(objs):
            a = 2.0 * math.pi * i / n
            o.x = round(cx + math.cos(a) * rad, 1)
            o.y = round(cy + math.sin(a) * rad, 1)
            o.angle_deg = round((math.degrees(a) + 180.0) % 360.0, 1)
    elif mode == "face_in":
        for o in objs:
            if math.hypot(cx - o.x, cy - o.y) > 1.0:
                o.angle_deg = round(math.degrees(math.atan2(cy - o.y, cx - o.x)) % 360.0, 1)
    elif mode == "face_out":
        for o in objs:
            if math.hypot(o.x - cx, o.y - cy) > 1.0:
                o.angle_deg = round(math.degrees(math.atan2(o.y - cy, o.x - cx)) % 360.0, 1)
    elif mode == "jitter":
        for o in objs:
            o.x = round(o.x + random.uniform(-36.0, 36.0), 1)
            o.y = round(o.y + random.uniform(-36.0, 36.0), 1)
            o.angle_deg = round(random.uniform(0.0, 360.0), 1)
            f = random.uniform(0.90, 1.12)
            if isinstance(o, PlacedUnit):
                o.scale = round(max(0.3, min(3.5, o.scale * f)), 2)
            else:
                o.scale_x = round(max(0.2, min(4.0, o.scale_x * f)), 2)
                o.scale_y = round(max(0.2, min(4.0, o.scale_y * f)), 2)
                o.scale_z = round(max(0.2, min(4.0, o.scale_z * f)), 2)
    if mode == "ground" or not keep_z:
        _snap_z(objs, w3e, sample_z)
