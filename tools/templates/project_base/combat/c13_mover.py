# -*- coding: utf-8 -*-
"""
combat/c13_mover.py — 通用 3D 运动/位移引擎（冲锋 Dash / 抛物线跳跃 Leap / 环绕 Orbit / 牵引 Pull）

设计原则（单计时器驱动、零泄漏、零异步）：
1. 全局所有活跃位移任务由 1 个共享 20ms 逻辑计时器推进（空队列自动停表，与 Missile 同款高性能）；
2. 内置位移优先级（`MotionPriority`: LOW < NORMAL < HIGH < FORCED）：
   - 高优先级位移自动打断低优先级位移并触发 `on_interrupt`；
   - 霸体单位（`UnitState.UNSTOPPABLE`）自动免疫非 `FORCED` 级被动强制位移（`involuntary=True`）；
3. 全程经由 `terrain.move_unit_safe` 做地形/悬崖/边界防卡墙拦截；
4. 抛物线跳跃自动处理 Z 轴弧线高度 `Z(t) = 4 * arc_height * t * (1 - t)`（War3 下自动加/删 `Amrf` 乌鸦形态解锁飞行高度，落地归 0）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
import math
import time
from typing import Any, Callable, Dict, Optional, Set, Tuple, Union

from combat.c05_group import units_in_circle
from combat.c12_state import UnitState, unit_has_state
from core.m01_platform import cj, in_war3
from core.m05_timer import FrameTimer, loop as timer_loop
from core.m18_terrain import terrain
from core.m21_diagnostics import profiler

_AMRF_RAW = 0x416D7266  # 'Amrf' 乌鸦形态，用于解锁地面单位的 SetUnitFlyHeight


class MotionPriority(IntEnum):
    LOW = 10
    NORMAL = 20
    HIGH = 30
    FORCED = 40


def _ensure_fly_height_capable(unit: Any) -> None:
    if not in_war3() or cj is None or unit is None or getattr(unit, "game_ref", None) is None:
        return
    if getattr(unit, "_fly_height_unlocked", False):
        return
    gref = unit.game_ref
    try:
        if hasattr(cj, "UnitAddAbility") and hasattr(cj, "UnitRemoveAbility"):
            cj.UnitAddAbility(gref, _AMRF_RAW)
            cj.UnitRemoveAbility(gref, _AMRF_RAW)
        setattr(unit, "_fly_height_unlocked", True)
    except Exception:
        pass


def _set_unit_fly_height(unit: Any, z: float) -> None:
    setattr(unit, "_mover_z", max(0.0, float(z)))
    if not in_war3() or cj is None or unit is None or getattr(unit, "game_ref", None) is None:
        return
    try:
        if hasattr(cj, "SetUnitFlyHeight"):
            cj.SetUnitFlyHeight(unit.game_ref, max(0.0, float(z)), 0.0)
    except Exception:
        pass


@dataclass
class MoverTask:
    unit: Any
    kind: str  # "dash" | "leap" | "orbit" | "pull"
    duration_ms: float
    priority: MotionPriority = MotionPriority.NORMAL
    involuntary: bool = False
    check_pathing: bool = True
    check_cliff: bool = True
    elapsed_ms: float = 0.0
    # dash / leap
    start_x: float = 0.0
    start_y: float = 0.0
    target_x: float = 0.0
    target_y: float = 0.0
    arc_height: float = 0.0
    # dash collision
    hit_radius: float = 0.0
    hit_enemy_only: bool = True
    hit_ids: Set[int] = field(default_factory=set)
    on_hit: Optional[Callable[[Any, Any], None]] = None
    # orbit
    center_obj: Any = None
    center_x: float = 0.0
    center_y: float = 0.0
    orbit_radius: float = 0.0
    angular_speed: float = 0.0  # rad / sec
    angle_rad: float = 0.0
    # pull
    pull_speed: float = 0.0  # units / sec
    stop_radius: float = 48.0
    # callbacks
    on_collide: Optional[Callable[[Any, float, float], None]] = None
    on_finish: Optional[Callable[[Any, bool], None]] = None
    on_interrupt: Optional[Callable[[Any], None]] = None


class MoverManager:
    """单计时器驱动的通用 3D 位移引擎（冲锋 / 抛物线跳跃 / 环绕 / 牵引）。"""

    def __init__(self, tick_ms: int = 20) -> None:
        self._tick_ms: int = max(10, int(tick_ms))
        self._tasks: Dict[int, MoverTask] = {}
        self._timer: Optional[FrameTimer] = None

    @property
    def active_count(self) -> int:
        return len(self._tasks)

    @classmethod
    def _unit_key(cls, unit: Any) -> int:
        hid = int(getattr(unit, "handle_id", 0) or 0)
        if hid:
            return hid
        det = int(getattr(unit, "_det_sync_uid", 0) or 0)
        if not det:
            cls._det_uid_seq = getattr(cls, "_det_uid_seq", 0) + 1
            det = -cls._det_uid_seq
            try:
                setattr(unit, "_det_sync_uid", det)
            except Exception:
                pass
        return det

    def is_moving(self, unit: Any) -> bool:
        if unit is None:
            return False
        return self._unit_key(unit) in self._tasks

    def _ensure_timer(self) -> None:
        if self._timer is None and self._tasks:
            self._timer = timer_loop(self._tick_ms, self._on_tick)

    def _stop_timer_if_empty(self) -> None:
        if not self._tasks and self._timer is not None:
            self._timer.remove()
            self._timer = None

    def _enqueue(self, task: MoverTask) -> Optional[MoverTask]:
        u = task.unit
        if u is None or getattr(u, "is_destroyed", False):
            return None
        if callable(getattr(u, "is_alive", None)) and not u.is_alive():
            return None
        # 霸体免疫非 FORCED 级被动位移
        if task.involuntary and task.priority < MotionPriority.FORCED and unit_has_state(u, UnitState.UNSTOPPABLE):
            return None

        uid = self._unit_key(u)
        existing = self._tasks.get(uid)
        if existing is not None:
            if task.priority < existing.priority:
                return None
            self.cancel(u, interrupted=True)

        if task.arc_height > 0.0:
            _ensure_fly_height_capable(u)

        self._tasks[uid] = task
        self._ensure_timer()
        return task

    def dash(
        self,
        unit: Any,
        angle_rad: float,
        distance: float,
        duration_ms: int = 280,
        *,
        priority: MotionPriority = MotionPriority.NORMAL,
        involuntary: bool = False,
        check_pathing: bool = True,
        check_cliff: bool = True,
        hit_radius: float = 0.0,
        hit_enemy_only: bool = True,
        on_hit: Optional[Callable[[Any, Any], None]] = None,
        on_collide: Optional[Callable[[Any, float, float], None]] = None,
        on_finish: Optional[Callable[[Any, bool], None]] = None,
        on_interrupt: Optional[Callable[[Any], None]] = None,
    ) -> Optional[MoverTask]:
        """直线冲锋（可选沿途碰撞回调 on_hit(caster, target)，每目标只命中一次）。"""
        sx, sy = float(unit.x), float(unit.y)
        tx = sx + math.cos(float(angle_rad)) * float(distance)
        ty = sy + math.sin(float(angle_rad)) * float(distance)
        return self._enqueue(
            MoverTask(
                unit=unit,
                kind="dash",
                duration_ms=float(max(self._tick_ms, int(duration_ms))),
                priority=priority,
                involuntary=involuntary,
                check_pathing=check_pathing,
                check_cliff=check_cliff,
                start_x=sx,
                start_y=sy,
                target_x=tx,
                target_y=ty,
                hit_radius=max(0.0, float(hit_radius)),
                hit_enemy_only=bool(hit_enemy_only),
                on_hit=on_hit,
                on_collide=on_collide,
                on_finish=on_finish,
                on_interrupt=on_interrupt,
            )
        )

    def leap(
        self,
        unit: Any,
        target_x: float,
        target_y: float,
        duration_ms: int = 450,
        arc_height: float = 240.0,
        *,
        priority: MotionPriority = MotionPriority.HIGH,
        involuntary: bool = False,
        check_cliff: bool = False,
        on_finish: Optional[Callable[[Any, bool], None]] = None,
        on_interrupt: Optional[Callable[[Any], None]] = None,
    ) -> Optional[MoverTask]:
        """抛物线 3D 跳跃（空中忽略地面障碍，落地自动 find_safe_point 安全落点并归零高度）。"""
        sx, sy = float(unit.x), float(unit.y)
        lx, ly, _ = terrain.find_safe_point(float(target_x), float(target_y), max_radius=320.0)
        return self._enqueue(
            MoverTask(
                unit=unit,
                kind="leap",
                duration_ms=float(max(self._tick_ms, int(duration_ms))),
                priority=priority,
                involuntary=involuntary,
                check_pathing=False,
                check_cliff=check_cliff,
                start_x=sx,
                start_y=sy,
                target_x=lx,
                target_y=ly,
                arc_height=max(0.0, float(arc_height)),
                on_finish=on_finish,
                on_interrupt=on_interrupt,
            )
        )

    def orbit(
        self,
        unit: Any,
        center: Union[Any, Tuple[float, float]],
        radius: float,
        angular_speed: float = 3.14159,
        duration_ms: int = 1200,
        *,
        start_angle: Optional[float] = None,
        priority: MotionPriority = MotionPriority.NORMAL,
        involuntary: bool = False,
        on_finish: Optional[Callable[[Any, bool], None]] = None,
        on_interrupt: Optional[Callable[[Any], None]] = None,
    ) -> Optional[MoverTask]:
        """围绕固定点或移动单位做圆周环绕运动。"""
        if isinstance(center, tuple):
            c_obj = None
            cx, cy = float(center[0]), float(center[1])
        else:
            c_obj = center
            cx, cy = float(center.x), float(center.y)
        ang = math.atan2(float(unit.y) - cy, float(unit.x) - cx) if start_angle is None else float(start_angle)
        return self._enqueue(
            MoverTask(
                unit=unit,
                kind="orbit",
                duration_ms=float(max(self._tick_ms, int(duration_ms))),
                priority=priority,
                involuntary=involuntary,
                check_pathing=False,
                check_cliff=False,
                center_obj=c_obj,
                center_x=cx,
                center_y=cy,
                orbit_radius=max(10.0, float(radius)),
                angular_speed=float(angular_speed),
                angle_rad=ang,
                on_finish=on_finish,
                on_interrupt=on_interrupt,
            )
        )

    def pull(
        self,
        unit: Any,
        center_x: float,
        center_y: float,
        speed: float = 420.0,
        duration_ms: int = 500,
        *,
        stop_radius: float = 48.0,
        priority: MotionPriority = MotionPriority.NORMAL,
        involuntary: bool = True,
        check_pathing: bool = True,
        check_cliff: bool = True,
        on_finish: Optional[Callable[[Any, bool], None]] = None,
        on_interrupt: Optional[Callable[[Any], None]] = None,
    ) -> Optional[MoverTask]:
        """黑洞/牵引吸聚（防卡墙，到达 stop_radius 或超时结束）。"""
        return self._enqueue(
            MoverTask(
                unit=unit,
                kind="pull",
                duration_ms=float(max(self._tick_ms, int(duration_ms))),
                priority=priority,
                involuntary=involuntary,
                check_pathing=check_pathing,
                check_cliff=check_cliff,
                center_x=float(center_x),
                center_y=float(center_y),
                pull_speed=max(10.0, float(speed)),
                stop_radius=max(8.0, float(stop_radius)),
                on_finish=on_finish,
                on_interrupt=on_interrupt,
            )
        )

    def cancel(self, unit: Any, *, interrupted: bool = False) -> bool:
        if unit is None:
            return False
        uid = self._unit_key(unit)
        task = self._tasks.pop(uid, None)
        if task is None:
            return False
        if task.arc_height > 0.0:
            _set_unit_fly_height(unit, 0.0)
        if interrupted and callable(task.on_interrupt):
            task.on_interrupt(unit)
        self._stop_timer_if_empty()
        return True

    def clear(self) -> None:
        for task in list(self._tasks.values()):
            if task.arc_height > 0.0 and not getattr(task.unit, "is_destroyed", False):
                _set_unit_fly_height(task.unit, 0.0)
        self._tasks.clear()
        self._stop_timer_if_empty()

    def step(self, dt_ms: Optional[float] = None) -> None:
        """推进所有活跃位移 1 个逻辑步长（离线单测可直接调用 step）。"""
        if not self._tasks:
            self._stop_timer_if_empty()
            return
        _prof_t0 = time.perf_counter() if profiler.enabled else 0.0
        try:
            self._step_tasks(dt_ms)
        finally:
            if _prof_t0:
                profiler.record("mover.step", (time.perf_counter() - _prof_t0) * 1000.0)

    def _step_tasks(self, dt_ms: Optional[float] = None) -> None:
        dt = float(self._tick_ms if dt_ms is None else dt_ms)
        dt_s = dt / 1000.0
        for uid in list(self._tasks.keys()):
            task = self._tasks.get(uid)
            if task is None:
                continue
            u = task.unit
            if u is None or getattr(u, "is_destroyed", False) or (callable(getattr(u, "is_alive", None)) and not u.is_alive()):
                self._tasks.pop(uid, None)
                continue

            task.elapsed_ms += dt
            t = min(1.0, task.elapsed_ms / task.duration_ms)
            collided = False
            finished = t >= 1.0

            if task.kind == "dash":
                nx = task.start_x + (task.target_x - task.start_x) * t
                ny = task.start_y + (task.target_y - task.start_y) * t
                fx, fy, blocked = terrain.move_unit_safe(
                    u, nx, ny, check_cliff=task.check_cliff, flying=not task.check_pathing
                )
                if task.hit_radius > 0.0 and callable(task.on_hit):
                    owner = getattr(u, "owner", None)
                    cands = units_in_circle(fx, fy, task.hit_radius, enemy_of=owner if task.hit_enemy_only else None)
                    for target in cands:
                        if target is u:
                            continue
                        thid = self._unit_key(target)
                        if thid in task.hit_ids:
                            continue
                        task.hit_ids.add(thid)
                        task.on_hit(u, target)
                if blocked:
                    collided = True
                    finished = True
                    if callable(task.on_collide):
                        task.on_collide(u, fx, fy)

            elif task.kind == "leap":
                nx = task.start_x + (task.target_x - task.start_x) * t
                ny = task.start_y + (task.target_y - task.start_y) * t
                nz = 4.0 * task.arc_height * t * (1.0 - t)
                terrain.move_unit_safe(u, nx, ny, check_cliff=False, flying=True)
                _set_unit_fly_height(u, 0.0 if finished else nz)

            elif task.kind == "orbit":
                if task.center_obj is not None:
                    if getattr(task.center_obj, "is_destroyed", False):
                        finished = True
                    else:
                        task.center_x = float(task.center_obj.x)
                        task.center_y = float(task.center_obj.y)
                if not finished:
                    task.angle_rad += task.angular_speed * dt_s
                    nx = task.center_x + math.cos(task.angle_rad) * task.orbit_radius
                    ny = task.center_y + math.sin(task.angle_rad) * task.orbit_radius
                    terrain.move_unit_safe(u, nx, ny, check_cliff=False, flying=True)

            elif task.kind == "pull":
                dx = task.center_x - float(u.x)
                dy = task.center_y - float(u.y)
                dist = math.hypot(dx, dy)
                if dist <= task.stop_radius:
                    finished = True
                else:
                    step_d = min(dist - task.stop_radius, task.pull_speed * dt_s)
                    nx = float(u.x) + (dx / dist) * step_d
                    ny = float(u.y) + (dy / dist) * step_d
                    _, _, blocked = terrain.move_unit_safe(
                        u, nx, ny, check_cliff=task.check_cliff, flying=not task.check_pathing
                    )
                    if blocked:
                        collided = True

            if finished:
                self._tasks.pop(uid, None)
                if task.arc_height > 0.0:
                    _set_unit_fly_height(u, 0.0)
                if callable(task.on_finish):
                    task.on_finish(u, collided)

        self._stop_timer_if_empty()

    def _on_tick(self, _t: Any = None) -> None:
        self.step()


mover_manager = MoverManager()

__all__ = ["MotionPriority", "MoverManager", "MoverTask", "mover_manager"]
