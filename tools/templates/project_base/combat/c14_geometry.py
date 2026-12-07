# -*- coding: utf-8 -*-
"""
combat/c14_geometry.py — 几何选敌（扇形 Cone / 矩形射线 Line / 环形 Ring）与地面预警引擎（Telegraph）

1. 几何选敌（基于空间网格初筛 + 精确向量投影/夹角过滤，严格确定性排序）：
   - `units_in_cone(x, y, radius, facing_rad, half_angle_rad, ...)`
   - `units_in_line(x1, y1, x2, y2, half_width, ...)`
   - `units_in_ring(x, y, inner_radius, outer_radius, ...)`
2. 地面预警引擎（`TelegraphManager` / `telegraph`）：
   - 支持圆形、直线矩形、扇形 3 种 Boss/技能地面预警，自动生成贴地警示标记并在蓄力结束瞬间同步触发 `on_complete`；
   - 到期或手动取消时自动清理全部视觉特效，零句柄泄漏、零异步。
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Callable, Dict, List, Optional, Tuple

from combat.c05_group import units_in_circle
from core.m05_timer import FrameTimer, wait as timer_wait
from core.m14_effect import Effect

DEFAULT_TELEGRAPH_FX = r"Abilities\Spells\Orc\Bloodlust\BloodlustTarget.mdl"


def _angle_diff(a: float, b: float) -> float:
    """计算两个弧度角之间的最小绝对夹角 [0, pi]。"""
    d = (a - b + math.pi) % math.tau - math.pi
    return abs(d)


def units_in_cone(
    x: float,
    y: float,
    radius: float,
    facing_rad: Optional[float] = None,
    half_angle_rad: Optional[float] = None,
    *,
    facing_deg: Optional[float] = None,
    half_angle_deg: Optional[float] = None,
    enemy_of: Any = None,
    ally_of: Any = None,
    alive_only: bool = True,
    predicate: Optional[Callable[[Any], bool]] = None,
) -> List[Any]:
    """扇形选敌（同时支持弧度 facing_rad/half_angle_rad 与角度 facing_deg/half_angle_deg）。"""
    r = max(0.0, float(radius))
    f_rad = math.radians(float(facing_deg)) if facing_rad is None and facing_deg is not None else float(facing_rad or 0.0)
    ha_raw = math.radians(float(half_angle_deg)) if half_angle_rad is None and half_angle_deg is not None else float(half_angle_rad if half_angle_rad is not None else math.pi / 4.0)
    ha = max(0.0, min(math.pi, ha_raw))
    cands = units_in_circle(x, y, r, enemy_of=enemy_of, ally_of=ally_of, alive_only=alive_only, predicate=predicate)
    out: List[Any] = []
    for u in cands:
        dx = float(u.x) - float(x)
        dy = float(u.y) - float(y)
        if dx * dx + dy * dy <= 1e-6:
            out.append(u)
            continue
        ang = math.atan2(dy, dx)
        if _angle_diff(ang, f_rad) <= ha + 1e-6:
            out.append(u)
    return out


def units_in_line(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    half_width: Optional[float] = None,
    *,
    width: Optional[float] = None,
    enemy_of: Any = None,
    ally_of: Any = None,
    alive_only: bool = True,
    predicate: Optional[Callable[[Any], bool]] = None,
) -> List[Any]:
    """矩形/射线走廊选敌（起点 x1,y1 -> 终点 x2,y2；支持 half_width 或兼容旧参数 width）。"""
    dx = float(x2) - float(x1)
    dy = float(y2) - float(y1)
    length = math.hypot(dx, dy)
    hw = max(0.0, float(width if half_width is None and width is not None else (half_width if half_width is not None else 40.0)))
    if length <= 1e-6:
        return units_in_circle(x1, y1, hw, enemy_of=enemy_of, ally_of=ally_of, alive_only=alive_only, predicate=predicate)

    ux, uy = dx / length, dy / length
    mx, my = (float(x1) + float(x2)) * 0.5, (float(y1) + float(y2)) * 0.5
    bound_r = math.hypot(length * 0.5, hw) + 32.0
    cands = units_in_circle(mx, my, bound_r, enemy_of=enemy_of, ally_of=ally_of, alive_only=alive_only, predicate=predicate)

    out: List[Any] = []
    for u in cands:
        rx = float(u.x) - float(x1)
        ry = float(u.y) - float(y1)
        proj = rx * ux + ry * uy
        if -1e-6 <= proj <= length + 1e-6:
            perp = abs(rx * (-uy) + ry * ux)
            if perp <= hw + 1e-6:
                out.append(u)
    return out


def units_in_ring(
    x: float,
    y: float,
    inner_radius: float,
    outer_radius: float,
    *,
    enemy_of: Any = None,
    ally_of: Any = None,
    alive_only: bool = True,
    predicate: Optional[Callable[[Any], bool]] = None,
) -> List[Any]:
    """环形/甜甜圈选敌（内径 inner_radius <= dist <= 外径 outer_radius）。"""
    r_in = max(0.0, float(inner_radius))
    r_out = max(r_in, float(outer_radius))
    r_in_sq = r_in * r_in
    cands = units_in_circle(x, y, r_out, enemy_of=enemy_of, ally_of=ally_of, alive_only=alive_only, predicate=predicate)
    out: List[Any] = []
    for u in cands:
        dx = float(u.x) - float(x)
        dy = float(u.y) - float(y)
        if dx * dx + dy * dy >= r_in_sq - 1e-6:
            out.append(u)
    return out


@dataclass
class TelegraphHandle:
    telegraph_id: int
    kind: str  # "circle" | "line" | "cone"
    duration_ms: int
    marker_points: List[Tuple[float, float]] = field(default_factory=list)
    effects: List[Any] = field(default_factory=list)
    timer: Optional[FrameTimer] = None
    cancelled: bool = False
    completed: bool = False


class TelegraphManager:
    """地面红圈/矩形/扇形预警管理器（蓄力展示 + 到期同步触发回调 + 自动清理特效）。"""

    def __init__(self) -> None:
        self._next_id: int = 1
        self._active: Dict[int, TelegraphHandle] = {}

    @property
    def active_count(self) -> int:
        return len(self._active)

    def _spawn_markers(
        self,
        kind: str,
        points: List[Tuple[float, float]],
        duration_ms: int,
        *,
        model: str = DEFAULT_TELEGRAPH_FX,
        on_complete: Optional[Callable[[TelegraphHandle], None]] = None,
    ) -> TelegraphHandle:
        tid = self._next_id
        self._next_id += 1
        dur = max(50, int(duration_ms))
        fxs: List[Any] = []
        for px, py in points:
            fx = Effect.play_once(model, float(px), float(py), duration_ms=dur)
            if fx is not None:
                fxs.append(fx)

        handle = TelegraphHandle(
            telegraph_id=tid,
            kind=kind,
            duration_ms=dur,
            marker_points=list(points),
            effects=fxs,
        )
        self._active[tid] = handle

        def _done(_t: Any = None, _h: TelegraphHandle = handle) -> None:
            if _h.cancelled or _h.completed:
                return
            _h.completed = True
            _h.timer = None
            self._active.pop(_h.telegraph_id, None)
            if callable(on_complete):
                on_complete(_h)

        handle.timer = timer_wait(dur, _done)
        return handle

    def spawn_circle(
        self,
        x: float,
        y: float,
        radius: float,
        duration_ms: int = 1200,
        *,
        marker_count: int = 8,
        model: str = DEFAULT_TELEGRAPH_FX,
        on_complete: Optional[Callable[[TelegraphHandle], None]] = None,
    ) -> TelegraphHandle:
        cnt = max(4, min(24, int(marker_count)))
        pts = [(float(x), float(y))]
        for i in range(cnt):
            ang = (math.tau * i) / cnt
            pts.append((float(x) + math.cos(ang) * float(radius), float(y) + math.sin(ang) * float(radius)))
        return self._spawn_markers("circle", pts, duration_ms, model=model, on_complete=on_complete)

    def spawn_line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        half_width: float,
        duration_ms: int = 1000,
        *,
        steps: int = 5,
        model: str = DEFAULT_TELEGRAPH_FX,
        on_complete: Optional[Callable[[TelegraphHandle], None]] = None,
    ) -> TelegraphHandle:
        n = max(2, min(16, int(steps)))
        pts: List[Tuple[float, float]] = []
        for i in range(n):
            t = i / float(n - 1)
            pts.append((float(x1) + (float(x2) - float(x1)) * t, float(y1) + (float(y2) - float(y1)) * t))
        return self._spawn_markers("line", pts, duration_ms, model=model, on_complete=on_complete)

    def spawn_cone(
        self,
        x: float,
        y: float,
        radius: float,
        facing_rad: float,
        half_angle_rad: float,
        duration_ms: int = 1000,
        *,
        arc_points: int = 5,
        model: str = DEFAULT_TELEGRAPH_FX,
        on_complete: Optional[Callable[[TelegraphHandle], None]] = None,
    ) -> TelegraphHandle:
        n = max(3, min(15, int(arc_points)))
        pts: List[Tuple[float, float]] = [(float(x), float(y))]
        for i in range(n):
            frac = (i / float(n - 1)) * 2.0 - 1.0  # -1 .. +1
            ang = float(facing_rad) + frac * float(half_angle_rad)
            pts.append((float(x) + math.cos(ang) * float(radius), float(y) + math.sin(ang) * float(radius)))
        return self._spawn_markers("cone", pts, duration_ms, model=model, on_complete=on_complete)

    def cancel(self, handle_or_id: TelegraphHandle | int) -> bool:
        tid = handle_or_id.telegraph_id if isinstance(handle_or_id, TelegraphHandle) else int(handle_or_id)
        h = self._active.pop(tid, None)
        if h is None:
            return False
        h.cancelled = True
        if h.timer is not None:
            h.timer.remove()
            h.timer = None
        for fx in h.effects:
            if fx is not None and not getattr(fx, "is_destroyed", False):
                try:
                    fx.destroy()
                except Exception:
                    pass
        h.effects.clear()
        return True

    def clear(self) -> None:
        for tid in list(self._active.keys()):
            self.cancel(tid)


telegraph = TelegraphManager()

__all__ = [
    "TelegraphHandle",
    "TelegraphManager",
    "telegraph",
    "units_in_cone",
    "units_in_line",
    "units_in_ring",
]
