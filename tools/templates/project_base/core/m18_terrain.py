# -*- coding: utf-8 -*-
"""
核心层 18：区域、地形通行查询与安全位移防卡墙（core.m18_terrain）

提供实战地图刚需的空间基础设施：
1. `Rect`           : 轴对齐矩形（包含判定、边界钳制、同步安全随机点、相交检测）
2. `Region`         : 复合区域（多矩形 + 圆形组合），支持确定性进出区域事件轮询（零 JASS Trigger 泄漏）
3. `TerrainManager` : 地形可通行/可飞行/可建造/水面/悬崖高度/地面 Z 查询（内置魔兽 `IsTerrainPathable` 语义反转修正）
4. 安全位移工具     : `raycast_walkable`、`find_safe_point`、`move_unit_safe`、`knockback_unit`
   - 击退、冲锋、闪现自动防出界、防穿不可通行地形、防跨悬崖卡墙。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from core.m01_platform import in_war3, rand_float
from core.m02_event import bus
from core.m04_object_manager import ObjectManager
from core.m05_timer import FrameTimer, loop as timer_loop
from core.m12_unit import Unit

# War3 pathingtype 常量（与 war3/common_jass.py 对齐）
PATHING_WALKABILITY = 1
PATHING_FLYABILITY = 2
PATHING_BUILDABILITY = 3
PATHING_FLOATABILITY = 6


# ---------------------------------------------------------------------------
# 1. Rect 轴对齐矩形
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Rect:
    """不可变轴对齐矩形区域。"""

    min_x: float
    min_y: float
    max_x: float
    max_y: float

    def __post_init__(self) -> None:
        if self.min_x > self.max_x:
            lo_x, hi_x = float(self.max_x), float(self.min_x)
            object.__setattr__(self, "min_x", lo_x)
            object.__setattr__(self, "max_x", hi_x)
        if self.min_y > self.max_y:
            lo_y, hi_y = float(self.max_y), float(self.min_y)
            object.__setattr__(self, "min_y", lo_y)
            object.__setattr__(self, "max_y", hi_y)

    @property
    def width(self) -> float:
        return self.max_x - self.min_x

    @property
    def height(self) -> float:
        return self.max_y - self.min_y

    @property
    def center(self) -> Tuple[float, float]:
        return ((self.min_x + self.max_x) * 0.5, (self.min_y + self.max_y) * 0.5)

    def contains(self, x: float, y: float, *, margin: float = 0.0) -> bool:
        return (
            (self.min_x + margin) <= x <= (self.max_x - margin)
            and (self.min_y + margin) <= y <= (self.max_y - margin)
        )

    def clamp(self, x: float, y: float, *, margin: float = 0.0) -> Tuple[float, float]:
        lo_x = min(self.min_x + margin, self.max_x - margin)
        hi_x = max(self.min_x + margin, self.max_x - margin)
        lo_y = min(self.min_y + margin, self.max_y - margin)
        hi_y = max(self.min_y + margin, self.max_y - margin)
        return (max(lo_x, min(hi_x, float(x))), max(lo_y, min(hi_y, float(y))))

    def random_point(self, *, margin: float = 0.0) -> Tuple[float, float]:
        """使用同步安全随机数在矩形内采样一点。"""
        lo_x = min(self.min_x + margin, self.max_x - margin)
        hi_x = max(self.min_x + margin, self.max_x - margin)
        lo_y = min(self.min_y + margin, self.max_y - margin)
        hi_y = max(self.min_y + margin, self.max_y - margin)
        return (rand_float(lo_x, hi_x), rand_float(lo_y, hi_y))

    def expand(self, margin: float) -> "Rect":
        return Rect(
            self.min_x - margin,
            self.min_y - margin,
            self.max_x + margin,
            self.max_y + margin,
        )

    def intersects(self, other: "Rect") -> bool:
        return not (
            self.max_x < other.min_x
            or self.min_x > other.max_x
            or self.max_y < other.min_y
            or self.min_y > other.max_y
        )


# ---------------------------------------------------------------------------
# 2. Region 复合区域与确定性进出事件
# ---------------------------------------------------------------------------

class Region:
    """支持多矩形与圆形叠加的区域对象，内置确定性进出事件追踪。"""

    def __init__(self, name: str = "") -> None:
        self.name: str = str(name)
        self._rects: List[Rect] = []
        self._circles: List[Tuple[float, float, float]] = []  # (cx, cy, r_sq)
        # 保序追踪当前在区域内的单位（hid -> Unit），绝不使用无序 set 广播事件
        self._inside: Dict[int, Any] = {}
        self._enter_cbs: List[Callable[[Any], None]] = []
        self._leave_cbs: List[Callable[[Any], None]] = []
        self._watch_timer: Optional[FrameTimer] = None

    def add_rect(self, rect: Rect) -> "Region":
        self._rects.append(rect)
        return self

    def add_circle(self, cx: float, cy: float, radius: float) -> "Region":
        r = max(0.0, float(radius))
        self._circles.append((float(cx), float(cy), r * r))
        return self

    def contains(self, x: float, y: float) -> bool:
        for r in self._rects:
            if r.contains(x, y):
                return True
        for cx, cy, r_sq in self._circles:
            dx = x - cx
            dy = y - cy
            if dx * dx + dy * dy <= r_sq:
                return True
        return False

    def contains_unit(self, unit: Any) -> bool:
        if unit is None or getattr(unit, "is_destroyed", False):
            return False
        if callable(getattr(unit, "is_alive", None)) and not unit.is_alive():
            return False
        return self.contains(float(unit.x), float(unit.y))

    def on_enter(self, cb: Callable[[Any], None]) -> Callable[[], None]:
        self._enter_cbs.append(cb)
        return lambda: self._enter_cbs.remove(cb) if cb in self._enter_cbs else None

    def on_leave(self, cb: Callable[[Any], None]) -> Callable[[], None]:
        self._leave_cbs.append(cb)
        return lambda: self._leave_cbs.remove(cb) if cb in self._leave_cbs else None

    def units_inside(self) -> List[Any]:
        return list(self._inside.values())

    def poll(self, units: Optional[Iterable[Any]] = None) -> Tuple[List[Any], List[Any]]:
        """对候选单位执行一次确定性进出判定，返回 `(entered, left)`。"""
        if units is None:
            units = ObjectManager.all_of(Unit)

        now_inside: Dict[int, Any] = {}
        for u in units:
            if u is None or getattr(u, "is_destroyed", False):
                continue
            if callable(getattr(u, "is_alive", None)) and not u.is_alive():
                continue
            if self.contains(float(u.x), float(u.y)):
                hid = int(getattr(u, "handle_id", id(u)))
                now_inside[hid] = u

        entered: List[Any] = []
        left: List[Any] = []

        for hid, u in list(self._inside.items()):
            if hid not in now_inside:
                del self._inside[hid]
                left.append(u)

        for hid, u in now_inside.items():
            if hid not in self._inside:
                self._inside[hid] = u
                entered.append(u)

        for u in left:
            for cb in list(self._leave_cbs):
                cb(u)
            bus.emit("region:leave", self, u)

        for u in entered:
            for cb in list(self._enter_cbs):
                cb(u)
            bus.emit("region:enter", self, u)

        return entered, left

    def start_watch(
        self,
        interval_ms: int = 100,
        *,
        unit_filter: Optional[Callable[[Any], bool]] = None,
    ) -> "Region":
        """启动定时轮询（走逻辑时钟，联机 100% 确定性）。"""
        self.stop_watch()

        def _tick(_t: FrameTimer) -> None:
            all_u = ObjectManager.all_of(Unit)
            candidates = [u for u in all_u if unit_filter(u)] if unit_filter else all_u
            self.poll(candidates)

        self._watch_timer = timer_loop(max(20, int(interval_ms)), _tick)
        return self

    def stop_watch(self) -> None:
        if self._watch_timer is not None:
            self._watch_timer.remove()
            self._watch_timer = None

    def destroy(self) -> None:
        self.stop_watch()
        self._inside.clear()
        self._enter_cbs.clear()
        self._leave_cbs.clear()


# ---------------------------------------------------------------------------
# 3. TerrainManager 地形查询与安全位移
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StaticHeightGrid:
    """从左下角开始按行存储世界高度，沿每格左下至右上的对角线分面。"""

    width: int
    height: int
    origin_x: float
    origin_y: float
    step: float
    heights: Sequence[float]

    def __post_init__(self) -> None:
        if self.width < 1 or self.height < 1 or len(self.heights) != self.width * self.height:
            raise ValueError("静态地形网格尺寸无效")
        if self.step <= 0 or not all(map(math.isfinite, (self.step, self.origin_x, self.origin_y))):
            raise ValueError("静态地形网格原点或步长无效")

    def sample(self, x: float, y: float) -> float:
        gx = max(0.0, min((x - self.origin_x) / self.step, self.width - 1))
        gy = max(0.0, min((y - self.origin_y) / self.step, self.height - 1))
        col, row = int(gx), int(gy)
        u, v = gx - col, gy - row
        i = row * self.width + col
        right = 1 if col + 1 < self.width else 0
        up = self.width if row + 1 < self.height else 0
        z00 = self.heights[i]
        z11 = self.heights[i + right + up]
        if u >= v:
            return (1 - u) * z00 + (u - v) * self.heights[i + right] + v * z11
        return (1 - v) * z00 + (v - u) * self.heights[i + up] + u * z11


class TerrainManager:
    """地形通行、悬崖高度与防卡墙安全位移管理器。"""

    def __init__(self) -> None:
        self._bounds: Optional[Rect] = None
        self._default_bounds: Rect = Rect(-4096.0, -4096.0, 4096.0, 4096.0)
        # 离线或自定义网格覆盖钩子：(x, y, pathing_type) -> bool (True 表示可通行)
        self._pathing_checker: Optional[Callable[[float, float, int], bool]] = None
        self._cliff_checker: Optional[Callable[[float, float], int]] = None
        self._z_checker: Optional[Callable[[float, float], float]] = None
        self._static_z_checker: Optional[Callable[[float, float], float]] = None
        self._static_grid: Optional[StaticHeightGrid] = None
        self._grid_loaded = False
        self._z_functions: Dict[bool, List[Callable[[float, float], float]]] = {}
        self._probe_loc: Any = None
        self._inited: bool = False

    def init(self) -> None:
        """开局第 0 帧对称初始化地图边界与探测点句柄，杜绝任意客户端在本地路径懒创建句柄引起异步。"""
        self.load_static_height_grid()
        if self._inited:
            return
        self._inited = True
        if in_war3():
            try:
                from war3 import common_jass as cj  # type: ignore

                wb = cj.GetWorldBounds()
                if wb:
                    self._bounds = Rect(
                        float(cj.GetRectMinX(wb)),
                        float(cj.GetRectMinY(wb)),
                        float(cj.GetRectMaxX(wb)),
                        float(cj.GetRectMaxY(wb)),
                    )
                if self._probe_loc is None:
                    self._probe_loc = cj.Location(0.0, 0.0)
            except Exception:
                pass

    def set_bounds(self, rect: Rect) -> None:
        self._bounds = rect

    def get_bounds(self) -> Rect:
        if self._bounds is not None:
            return self._bounds
        return self._default_bounds

    def set_pathing_checker(self, checker: Optional[Callable[[float, float, int], bool]]) -> None:
        """注入自定义通行判定 `(x, y, pathing_type) -> bool`（True=可通行），用于离线测试或动态障碍。"""
        self._pathing_checker = checker

    def set_cliff_checker(self, checker: Optional[Callable[[float, float], int]]) -> None:
        self._cliff_checker = checker

    def set_z_checker(self, checker: Optional[Callable[[float, float], float]]) -> None:
        self._z_checker = checker

    def set_static_z_checker(self, checker: Optional[Callable[[float, float], float]]) -> None:
        self._static_z_checker = checker

    def set_static_height_grid(self, grid: Optional[StaticHeightGrid]) -> None:
        """注入网格，传入 None 恢复自动加载。"""
        self._static_grid = grid
        self._grid_loaded = grid is not None

    def load_static_height_grid(self) -> Optional[StaticHeightGrid]:
        if not self._grid_loaded:
            self._grid_loaded = True
            try:
                from data.static_terrain_height import load_height_grid

                self._static_grid = StaticHeightGrid(*load_height_grid())
            except Exception:
                # 兼容未导出高度表或数据损坏的旧项目。
                self._static_grid = None
        return self._static_grid

    def reset_checkers(self) -> None:
        self._pathing_checker = None
        self._cliff_checker = None
        self._z_checker = None
        self._static_z_checker = None
        self.set_static_height_grid(None)
        self._z_functions.clear()
        self._bounds = None

    def is_in_bounds(self, x: float, y: float, *, margin: float = 32.0) -> bool:
        return self.get_bounds().contains(float(x), float(y), margin=margin)

    def _check_pathing(self, x: float, y: float, ptype: int) -> bool:
        if not self.is_in_bounds(x, y, margin=16.0):
            return False
        if self._pathing_checker is not None:
            return bool(self._pathing_checker(float(x), float(y), ptype))
        if in_war3():
            try:
                from war3 import common_jass as cj  # type: ignore

                # 注意：War3 原生 IsTerrainPathable 返回 True 表示“不可通行”！
                return not bool(cj.IsTerrainPathable(float(x), float(y), cj.ConvertPathingType(ptype)))
            except Exception:
                return True
        return True

    def is_walkable(self, x: float, y: float) -> bool:
        return self._check_pathing(x, y, PATHING_WALKABILITY)

    def is_flyable(self, x: float, y: float) -> bool:
        return self._check_pathing(x, y, PATHING_FLYABILITY)

    def is_buildable(self, x: float, y: float) -> bool:
        return self._check_pathing(x, y, PATHING_BUILDABILITY)

    def is_water(self, x: float, y: float) -> bool:
        return self._check_pathing(x, y, PATHING_FLOATABILITY) and not self._check_pathing(x, y, PATHING_WALKABILITY)

    def get_cliff_level(self, x: float, y: float) -> int:
        if self._cliff_checker is not None:
            return int(self._cliff_checker(float(x), float(y)))
        if in_war3():
            try:
                from war3 import common_jass as cj  # type: ignore

                return int(cj.GetTerrainCliffLevel(float(x), float(y)))
            except Exception:
                return 0
        return 0

    def _runtime_z_functions(self, static: bool) -> List[Callable[[float, float], float]]:
        if not in_war3():
            return []
        if static in self._z_functions:
            return self._z_functions[static]

        # 不同运行环境可能只提供其中一套绑定，缺失或初始化失败时继续回退。
        try:
            from war3 import japi
        except Exception:
            try:
                from jass import japi
            except Exception:
                japi = None
        try:
            from war3 import common_jass as cj
        except Exception:
            cj = None

        names = ("MMR_GetStaticTerrainZ",) if static else (
            "MHGame_GetAxisZ", "DzGetTerrainZ", "MMR_GetTerrainZ",
        )
        functions = []
        for module in (japi, cj):
            for name in names:
                try:
                    fn = getattr(module, name, None)
                except Exception:
                    continue
                if callable(fn):
                    functions.append(fn)
        self._z_functions[static] = functions
        return functions

    def _runtime_z(self, x: float, y: float, *, static: bool) -> Optional[float]:
        for fn in self._runtime_z_functions(static):
            try:
                return float(fn(x, y))
            except Exception:
                continue
        return None

    def has_static_terrain_z(self) -> bool:
        return (
            self._static_z_checker is not None or self._z_checker is not None
            or self.load_static_height_grid() is not None or bool(self._runtime_z_functions(True))
        )

    def get_static_terrain_z(self, x: float, y: float, *, allow_dynamic_fallback: bool = False) -> float:
        x, y = float(x), float(y)
        if self._static_z_checker is not None:
            return float(self._static_z_checker(x, y))
        if self._z_checker is not None:
            return float(self._z_checker(x, y))
        grid = self.load_static_height_grid()
        if grid is not None:
            return grid.sample(x, y)
        z = self._runtime_z(x, y, static=True)
        if z is not None:
            return z
        if allow_dynamic_fallback:
            return self.get_terrain_z(x, y)
        # 联机零异步保护（W2-RT09-B3）：缺失静态高度表时默认不静默回退动态 GetLocationZ
        return 0.0

    def get_ground_z(self, x: float, y: float, *, allow_dynamic_fallback: bool = False) -> float:
        """获取地面高度，优先使用确定性静态地形（联机默认不回退动态 GetLocationZ）。"""
        return self.get_static_terrain_z(x, y, allow_dynamic_fallback=allow_dynamic_fallback)

    def get_terrain_z(self, x: float, y: float) -> float:
        x, y = float(x), float(y)
        if self._z_checker is not None:
            return float(self._z_checker(x, y))
        z = self._runtime_z(x, y, static=False)
        if z is not None:
            return z
        if in_war3() and self._probe_loc is not None:
            try:
                from war3 import common_jass as cj  # type: ignore

                cj.MoveLocation(self._probe_loc, x, y)
                return float(cj.GetLocationZ(self._probe_loc))
            except Exception:
                return 0.0
        return 0.0

    def _point_passable(self, x: float, y: float, *, flying: bool = False) -> bool:
        return self.is_flyable(x, y) if flying else self.is_walkable(x, y)

    def raycast_walkable(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        *,
        step: float = 32.0,
        check_cliff: bool = True,
        max_cliff_diff: int = 0,
        flying: bool = False,
    ) -> Tuple[float, float, bool]:
        """沿线段 `(x0, y0) -> (x1, y1)` 步进检测地形通行与悬崖落差。

        返回 `(safe_x, safe_y, hit_obstacle)`：
        - 畅通无阻时返回 `(x1, y1, False)`；
        - 遇到不可通行地形、地图边界或超限悬崖时停在最后一个安全点并返回 `(last_x, last_y, True)`。
        """
        dx = float(x1) - float(x0)
        dy = float(y1) - float(y0)
        dist = math.hypot(dx, dy)
        if dist <= 1e-6:
            ok = self._point_passable(x1, y1, flying=flying)
            return (float(x1), float(y1), not ok)

        step_len = max(8.0, float(step))
        steps = max(1, int(math.ceil(dist / step_len)))
        last_x, last_y = float(x0), float(y0)
        last_cliff = self.get_cliff_level(last_x, last_y) if (check_cliff and not flying) else 0

        for i in range(1, steps + 1):
            t = i / steps
            nx = x0 + dx * t
            ny = y0 + dy * t
            if not self._point_passable(nx, ny, flying=flying):
                return (last_x, last_y, True)
            if check_cliff and not flying:
                cur_cliff = self.get_cliff_level(nx, ny)
                if abs(cur_cliff - last_cliff) > max_cliff_diff:
                    return (last_x, last_y, True)
                last_cliff = cur_cliff
            last_x, last_y = nx, ny

        return (last_x, last_y, False)

    def find_safe_point(
        self,
        x: float,
        y: float,
        *,
        max_radius: float = 256.0,
        step: float = 32.0,
        flying: bool = False,
    ) -> Tuple[float, float, bool]:
        """以 `(x, y)` 为中心按同心圆向外搜索最近的可通行点，返回 `(safe_x, safe_y, found)`。"""
        cx, cy = self.get_bounds().clamp(x, y, margin=32.0)
        if self._point_passable(cx, cy, flying=flying):
            return (cx, cy, True)

        r_step = max(16.0, float(step))
        r = r_step
        while r <= max_radius + 1e-6:
            samples = max(8, int(round((2.0 * math.pi * r) / r_step)))
            for k in range(samples):
                ang = (2.0 * math.pi * k) / samples
                px = cx + math.cos(ang) * r
                py = cy + math.sin(ang) * r
                if self._point_passable(px, py, flying=flying):
                    return (px, py, True)
            r += r_step

        return (cx, cy, False)

    def move_unit_safe(
        self,
        unit: Any,
        tx: float,
        ty: float,
        *,
        step: float = 32.0,
        check_cliff: bool = True,
        max_cliff_diff: int = 0,
        flying: bool = False,
    ) -> Tuple[float, float, bool]:
        """防卡墙安全移动单位到目标点，返回 `(actual_x, actual_y, hit_obstacle)`。"""
        if unit is None or getattr(unit, "is_destroyed", False):
            return (float(tx), float(ty), True)
        sx, sy, hit = self.raycast_walkable(
            float(unit.x),
            float(unit.y),
            float(tx),
            float(ty),
            step=step,
            check_cliff=check_cliff,
            max_cliff_diff=max_cliff_diff,
            flying=flying,
        )
        unit.set_position(sx, sy)
        return (sx, sy, hit)

    def knockback_unit(
        self,
        unit: Any,
        angle_rad: float,
        distance: float,
        duration_ms: int = 0,
        *,
        step_ms: int = 30,
        check_cliff: bool = True,
        max_cliff_diff: int = 0,
        flying: bool = False,
        on_collide: Optional[Callable[[Any, float, float], None]] = None,
        on_finish: Optional[Callable[[Any, bool], None]] = None,
    ) -> Optional[FrameTimer]:
        """击退/冲锋位移：支持瞬移（duration_ms <= 0）与平滑帧步进，撞墙自动中止并回调。"""
        if unit is None or getattr(unit, "is_destroyed", False) or distance == 0.0:
            return None

        cos_a = math.cos(angle_rad)
        sin_a = math.sin(angle_rad)

        if duration_ms <= 0:
            tx = float(unit.x) + cos_a * float(distance)
            ty = float(unit.y) + sin_a * float(distance)
            sx, sy, hit = self.move_unit_safe(
                unit, tx, ty, check_cliff=check_cliff, max_cliff_diff=max_cliff_diff, flying=flying
            )
            if hit and on_collide is not None:
                on_collide(unit, sx, sy)
            if on_finish is not None:
                on_finish(unit, hit)
            return None

        interval = max(10, int(step_ms))
        total_ticks = max(1, int(round(duration_ms / interval)))
        per_tick = float(distance) / total_ticks
        state = {"tick": 0}

        def _step(t: FrameTimer) -> None:
            if getattr(unit, "is_destroyed", False) or (
                callable(getattr(unit, "is_alive", None)) and not unit.is_alive()
            ):
                t.remove()
                if on_finish is not None:
                    on_finish(unit, False)
                return
            state["tick"] += 1
            tx = float(unit.x) + cos_a * per_tick
            ty = float(unit.y) + sin_a * per_tick
            sx, sy, hit = self.move_unit_safe(
                unit, tx, ty, check_cliff=check_cliff, max_cliff_diff=max_cliff_diff, flying=flying
            )
            if hit:
                t.remove()
                if on_collide is not None:
                    on_collide(unit, sx, sy)
                if on_finish is not None:
                    on_finish(unit, True)
                return
            if state["tick"] >= total_ticks:
                t.remove()
                if on_finish is not None:
                    on_finish(unit, False)

        return timer_loop(interval, _step)


terrain = TerrainManager()

__all__ = [
    "PATHING_BUILDABILITY",
    "PATHING_FLOATABILITY",
    "PATHING_FLYABILITY",
    "PATHING_WALKABILITY",
    "Rect",
    "Region",
    "StaticHeightGrid",
    "TerrainManager",
    "terrain",
]
