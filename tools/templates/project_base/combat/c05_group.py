"""战斗内核 05：空间选敌与 256x256 空间哈希网格（combat.c05_group）。

性能优化与解耦：
- 纯 Python 空间哈希网格 SpatialGrid（默认格宽 256，按逻辑时钟每 20ms 最多重建一次快照）：
  * 绝不因同帧创建/销毁 Effect 而触发重建；
  * 重建时一次性缓存存活状态、坐标与所属玩家引用，同帧内上百枚并发弹道零跨引擎调用！
- 严格按 handle_id 升序返回（100% 联机确定性）。
"""

from __future__ import annotations

import math
import time
from typing import Any, Callable, Optional

from core.m01_backend import get_backend
from core.m01_platform import cj, in_war3
from core.m04_object_manager import ObjectManager
from core.m05_timer import clock as game_clock_ms
from core.m10_player import Player
from core.m12_unit import Unit
from core.m21_diagnostics import profiler

UnitFilter = Callable[[Unit], bool]
_SHARED_GROUP: Any = None


class SpatialGrid:
    """按逻辑帧节流缓存的 2D 空间哈希网格（cell_size=256）。"""

    def __init__(self, cell_size: float = 256.0, refresh_interval_ms: int = 20) -> None:
        self.cell_size = float(cell_size)
        self._inv_cell = 1.0 / self.cell_size
        self.refresh_interval_ms = max(1, int(refresh_interval_ms))
        self._last_clock: int = -999999
        self._last_unit_count: int = -1
        # cell -> list[(unit, x, y, alive, owner_ref)]
        self._cells: dict[tuple[int, int], list[tuple[Unit, float, float, bool, Any]]] = {}
        self._enemy_cache: dict[tuple[Any, Any], bool] = {}

    def invalidate(self) -> None:
        self._last_clock = -999999
        self._last_unit_count = -1
        self._cells.clear()
        self._enemy_cache.clear()

    def _rebuild_if_needed(self) -> None:
        now = game_clock_ms()
        # 仅在逻辑时间推进达到节流间隔，或首次/单位总数变化时重建（不受 Effect/Item 影响）
        unit_count = ObjectManager.count(Unit)
        if (now - self._last_clock) < self.refresh_interval_ms and unit_count == self._last_unit_count:
            return
        self._last_clock = now
        self._last_unit_count = unit_count
        _prof_t0 = time.perf_counter() if profiler.enabled else 0.0
        self._cells.clear()
        self._enemy_cache.clear()

        inv = self._inv_cell
        cells = self._cells
        backend = get_backend()
        for u in ObjectManager.all_of(Unit):
            if getattr(u, "_in_pool", False):
                continue
            ref = u.game_ref
            ux, uy = backend.get_unit_pos(ref)
            alive = u.is_alive()
            owner_ref = u.player if u.player is not None else backend.get_unit_owner_ref(ref)
            key = (int(math.floor(ux * inv)), int(math.floor(uy * inv)))
            bucket = cells.get(key)
            entry = (u, ux, uy, alive, owner_ref)
            if bucket is None:
                cells[key] = [entry]
            else:
                bucket.append(entry)
        if _prof_t0:
            profiler.record("spatial.rebuild", (time.perf_counter() - _prof_t0) * 1000.0)

    def _is_enemy_cached(self, owner_ref: Any, enemy_ref: Any) -> bool:
        k = (owner_ref, enemy_ref)
        res = self._enemy_cache.get(k)
        if res is None:
            res = get_backend().is_player_enemy(owner_ref, enemy_ref)
            self._enemy_cache[k] = res
        return res

    def query_circle(
        self,
        x: float,
        y: float,
        radius: float,
        *,
        alive_only: bool = True,
        enemy_of_ref: Any = None,
        ally_of_ref: Any = None,
        exclude: Optional[Unit] = None,
        predicate: Optional[UnitFilter] = None,
    ) -> list[Unit]:
        self._rebuild_if_needed()
        r = max(0.0, float(radius))
        r2 = r * r
        inv = self._inv_cell
        min_cx = int(math.floor((x - r) * inv))
        max_cx = int(math.floor((x + r) * inv))
        min_cy = int(math.floor((y - r) * inv))
        max_cy = int(math.floor((y + r) * inv))

        cells = self._cells
        backend = get_backend()
        out: list[Unit] = []
        for cx in range(min_cx, max_cx + 1):
            for cy in range(min_cy, max_cy + 1):
                bucket = cells.get((cx, cy))
                if not bucket:
                    continue
                for u, ux, uy, alive, owner_ref in bucket:
                    if u.is_destroyed:
                        continue
                    if alive_only and not alive:
                        continue
                    if exclude is not None and u is exclude:
                        continue
                    dx = ux - x
                    dy = uy - y
                    if dx * dx + dy * dy > r2 + 1e-6:
                        continue
                    if enemy_of_ref is not None and not self._is_enemy_cached(owner_ref, enemy_of_ref):
                        continue
                    if ally_of_ref is not None and not backend.is_player_ally(owner_ref, ally_of_ref):
                        continue
                    if predicate is not None and not predicate(u):
                        continue
                    out.append(u)
        out.sort(key=lambda u: int(getattr(u, "handle_id", 0) or 0))
        return out


spatial_grid = SpatialGrid(cell_size=256.0, refresh_interval_ms=40)


def _get_shared_group() -> Any:
    global _SHARED_GROUP
    if _SHARED_GROUP is None and in_war3():
        _SHARED_GROUP = cj.CreateGroup()
    return _SHARED_GROUP


def _angle_diff_deg(a: float, b: float) -> float:
    diff = (a - b + 180.0) % 360.0 - 180.0
    return abs(diff)


class _LocalReadonlySpatialCache:
    """仅供本地 UI / 指针悬停 / 指示器使用的只读空间哈希网格（严禁与同步 spatial_grid 共享任何状态）。"""

    __slots__ = ("cell_size", "_cells", "_last_mono", "_last_count", "_last_epoch")

    def __init__(self, cell_size: float = 256.0) -> None:
        self.cell_size: float = float(cell_size)
        self._cells: dict[tuple[int, int], list[tuple[Unit, float, float]]] = {}
        self._last_mono: float = -1.0
        self._last_count: int = -1
        self._last_epoch: int = -1

    def _ensure_fresh(self) -> None:
        now = time.monotonic()
        u_cnt = ObjectManager.count(Unit)
        pos_epoch = getattr(Unit, "_pos_epoch", 0)
        if (
            self._last_mono >= 0.0
            and u_cnt == self._last_count
            and pos_epoch == self._last_epoch
            and (now - self._last_mono) < 0.04
        ):
            return
        self._last_mono = now
        self._last_count = u_cnt
        self._last_epoch = pos_epoch
        cells: dict[tuple[int, int], list[tuple[Unit, float, float]]] = {}
        inv_cell = 1.0 / self.cell_size
        backend = get_backend()
        for u in ObjectManager.all_of(Unit):
            if u._destroyed or getattr(u, "_in_pool", False):
                continue
            ux, uy = backend.get_unit_pos(u.game_ref)
            key = (int(math.floor(ux * inv_cell)), int(math.floor(uy * inv_cell)))
            bucket = cells.get(key)
            if bucket is None:
                cells[key] = [(u, ux, uy)]
            else:
                bucket.append((u, ux, uy))
        self._cells = cells

    def query_circle(
        self,
        x: float,
        y: float,
        radius: float,
        *,
        alive_only: bool = True,
        exclude: Optional[Unit] = None,
        sort_result: bool = True,
    ) -> list[Unit]:
        self._ensure_fresh()
        r = max(0.0, float(radius))
        r2 = r * r + 1e-6
        fx, fy = float(x), float(y)
        inv_cell = 1.0 / self.cell_size
        min_cx = int(math.floor((fx - r) * inv_cell))
        max_cx = int(math.floor((fx + r) * inv_cell))
        min_cy = int(math.floor((fy - r) * inv_cell))
        max_cy = int(math.floor((fy + r) * inv_cell))

        out: list[Unit] = []
        cells = self._cells
        for cx in range(min_cx, max_cx + 1):
            for cy in range(min_cy, max_cy + 1):
                bucket = cells.get((cx, cy))
                if not bucket:
                    continue
                for u, ux, uy in bucket:
                    if u._destroyed or getattr(u, "_in_pool", False):
                        continue
                    if exclude is not None and u is exclude:
                        continue
                    if alive_only and not u.is_alive():
                        continue
                    dx = ux - fx
                    dy = uy - fy
                    if dx * dx + dy * dy <= r2:
                        out.append(u)
        if sort_result and len(out) > 1:
            out.sort(key=lambda unit: unit.handle_id)
        return out


_local_readonly_grid = _LocalReadonlySpatialCache(cell_size=256.0)


def query_units_in_circle_readonly(
    x: float,
    y: float,
    radius: float,
    *,
    alive_only: bool = True,
    exclude: Optional[Unit] = None,
    sort_result: bool = True,
) -> list[Unit]:
    """纯只读、零副作用的本地空间圆形查询（走独立 40ms 本地网格，绝不碰全局同步 spatial_grid）。"""
    return _local_readonly_grid.query_circle(
        x,
        y,
        radius,
        alive_only=alive_only,
        exclude=exclude,
        sort_result=sort_result,
    )


def units_in_circle(
    x: float,
    y: float,
    radius: float,
    *,
    alive_only: bool = True,
    enemy_of: Optional[Player | int] = None,
    ally_of: Optional[Player | int] = None,
    exclude: Optional[Unit] = None,
    predicate: Optional[UnitFilter] = None,
    use_spatial_grid: bool = True,
) -> list[Unit]:
    """选取以 (x, y) 为圆心、半径 radius 内的符合条件单位（默认走空间网格 O(1) 查格）。"""
    enemy_ref = Player(enemy_of).game_ref if enemy_of is not None else None
    ally_ref = Player(ally_of).game_ref if ally_of is not None else None

    if use_spatial_grid or not in_war3():
        result = spatial_grid.query_circle(
            x,
            y,
            radius,
            alive_only=alive_only,
            enemy_of_ref=enemy_ref,
            ally_of_ref=ally_ref,
            exclude=exclude,
            predicate=predicate,
        )
    else:
        r = max(0.0, float(radius))
        g = _get_shared_group()
        cj.GroupClear(g)
        cj.GroupEnumUnitsInRange(g, float(x), float(y), r, 0)
        result = []
        while True:
            u_ref = cj.FirstOfGroup(g)
            if not u_ref:
                break
            cj.GroupRemoveUnit(g, u_ref)
            u = Unit.from_ref(u_ref)
            if u is None or u.is_destroyed or getattr(u, "_in_pool", False):
                continue
            if exclude is not None and u is exclude:
                continue
            if alive_only and not u.is_alive():
                continue
            if enemy_of is not None and not u.owner.is_enemy(enemy_of):
                continue
            if ally_of is not None and not u.owner.is_ally(ally_of):
                continue
            if predicate is not None and not predicate(u):
                continue
            result.append(u)

    result.sort(key=lambda u: u.handle_id)
    return result


def units_in_cone(
    x: float,
    y: float,
    radius: float,
    facing_deg: float,
    half_angle_deg: float,
    *,
    alive_only: bool = True,
    enemy_of: Optional[Player | int] = None,
    ally_of: Optional[Player | int] = None,
    exclude: Optional[Unit] = None,
    predicate: Optional[UnitFilter] = None,
    use_spatial_grid: bool = True,
) -> list[Unit]:
    """扇形选敌。"""
    base = units_in_circle(
        x, y, radius,
        alive_only=alive_only, enemy_of=enemy_of, ally_of=ally_of,
        exclude=exclude, predicate=predicate, use_spatial_grid=use_spatial_grid,
    )
    out: list[Unit] = []
    for u in base:
        dx, dy = u.x - x, u.y - y
        if dx == 0.0 and dy == 0.0:
            out.append(u)
            continue
        ang = math.degrees(math.atan2(dy, dx))
        if _angle_diff_deg(ang, facing_deg) <= half_angle_deg + 1e-6:
            out.append(u)
    return out


def units_in_line(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    width: float,
    *,
    alive_only: bool = True,
    enemy_of: Optional[Player | int] = None,
    ally_of: Optional[Player | int] = None,
    exclude: Optional[Unit] = None,
    predicate: Optional[UnitFilter] = None,
    use_spatial_grid: bool = True,
) -> list[Unit]:
    """直线矩形选敌。"""
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length <= 1e-6:
        return units_in_circle(
            x1, y1, width * 0.5,
            alive_only=alive_only, enemy_of=enemy_of, ally_of=ally_of,
            exclude=exclude, predicate=predicate, use_spatial_grid=use_spatial_grid,
        )

    cx, cy = (x1 + x2) * 0.5, (y1 + y2) * 0.5
    half_w = max(0.0, float(width) * 0.5)
    search_r = math.hypot(length * 0.5, half_w) + 64.0
    ux, uy = dx / length, dy / length

    base = units_in_circle(
        cx, cy, search_r,
        alive_only=alive_only, enemy_of=enemy_of, ally_of=ally_of,
        exclude=exclude, predicate=predicate, use_spatial_grid=use_spatial_grid,
    )
    out: list[Unit] = []
    for u in base:
        rx, ry = u.x - x1, u.y - y1
        proj = rx * ux + ry * uy
        if -1e-6 <= proj <= length + 1e-6:
            perp = abs(rx * (-uy) + ry * ux)
            if perp <= half_w + 1e-6:
                out.append(u)
    return out


def nearest_unit(x: float, y: float, units: list[Unit]) -> Optional[Unit]:
    if not units:
        return None
    return min(units, key=lambda u: ((u.x - x) ** 2 + (u.y - y) ** 2, u.handle_id))


def lowest_hp_unit(units: list[Unit]) -> Optional[Unit]:
    if not units:
        return None
    return min(units, key=lambda u: (u.life, u.handle_id))


__all__ = [
    "SpatialGrid",
    "lowest_hp_unit",
    "nearest_unit",
    "spatial_grid",
    "query_units_in_circle_readonly",
    "units_in_circle",
    "units_in_cone",
    "units_in_line",
]
