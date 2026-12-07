"""战斗内核 06：自定义弹道系统（combat.c06_missile）。

特性：
- 由 core.m05_timer 帧轮盘驱动（默认 20ms 一帧，100% 联机确定性，随暂停自然冻结）。
- 支持两种弹道模式：
  * 直线/抛物线弹道（指定目标点或方向角度、最大射程、穿透数）
  * 追踪弹道（锁定目标 Unit，目标死亡可继续飞往最后坐标或自动销毁）
- 自动挂载 Effect 表现并同步更新位置/高度/朝向，结束时自动销毁特效与计时器。
- 穿透记录使用保序 dict[int, None]，同一目标不会重复触发命中。
"""

from __future__ import annotations

import math
import time
from typing import Any, Callable, Optional

from combat.c05_group import units_in_circle
from core.m05_timer import FrameTimer, loop
from core.m12_unit import Unit
from core.m14_effect import Effect
from core.m16_effect_pool import effect_pool
from core.m21_diagnostics import profiler


class Missile:
    """自定义物理/魔法弹道实例。"""

    def __init__(
        self,
        *,
        source: Unit,
        x: float,
        y: float,
        z: float = 50.0,
        speed: float = 1000.0,
        radius: float = 80.0,
        max_distance: float = 1200.0,
        angle_deg: float = 0.0,
        target_unit: Optional[Unit] = None,
        arc_height: float = 0.0,
        pierce: int = 1,  # 1=命中首个目标销毁，0=无限穿透，N=最多命中 N 个目标
        model: str = "",
        scale: float = 1.0,
        use_effect_pool: bool = True,
        tick_ms: int = 20,
        on_hit: Optional[Callable[["Missile", Unit], Optional[bool]]] = None,
        on_finish: Optional[Callable[["Missile"], None]] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> None:
        self.source = source
        self.start_x = float(x)
        self.start_y = float(y)
        self.x = float(x)
        self.y = float(y)
        self.base_z = float(z)
        self.z = float(z)
        self.speed = max(1.0, float(speed))
        self.radius = max(1.0, float(radius))
        self.max_distance = max(1.0, float(max_distance))
        self.angle_deg = float(angle_deg)
        self.target_unit = target_unit
        self.arc_height = float(arc_height)
        self.pierce = int(pierce)
        self.tick_ms = max(5, int(tick_ms))
        self.on_hit = on_hit
        self.on_finish = on_finish
        self.extra: dict[str, Any] = dict(extra) if extra else {}

        self.traveled: float = 0.0
        self.hit_ids: dict[int, None] = {}
        self.finished: bool = False
        self._step_dist: float = self.speed * (self.tick_ms / 1000.0)
        _rad = math.radians(self.angle_deg)
        self._step_dx: float = math.cos(_rad) * self._step_dist
        self._step_dy: float = math.sin(_rad) * self._step_dist
        self._last_effect_yaw: float = self.angle_deg

        self._use_effect_pool: bool = bool(use_effect_pool)
        self._effect: Optional[Effect] = None
        if model:
            if self._use_effect_pool:
                self._effect = effect_pool.acquire(model, self.x, self.y, z=self.z, scale=scale, force=True)
            else:
                self._effect = Effect.create(model, self.x, self.y, z=self.z, scale=scale)
            if self._effect is not None and not self._effect.is_destroyed:
                self._effect.set_rotation(yaw=self.angle_deg)
        self._timer: Optional[FrameTimer] = None
        Missile._register_active(self)

    _active_by_tick: dict[int, list["Missile"]] = {}
    _tick_timers: dict[int, FrameTimer] = {}

    @classmethod
    def _register_active(cls, m: "Missile") -> None:
        tms = m.tick_ms
        bucket = cls._active_by_tick.get(tms)
        if bucket is None:
            bucket = []
            cls._active_by_tick[tms] = bucket
        bucket.append(m)
        if tms not in cls._tick_timers:
            cls._tick_timers[tms] = loop(tms, lambda _t, k=tms: cls._step_bucket(k))

    @classmethod
    def _unregister_active(cls, m: "Missile") -> None:
        tms = m.tick_ms
        bucket = cls._active_by_tick.get(tms)
        if bucket is not None:
            try:
                bucket.remove(m)
            except ValueError:
                pass
            if not bucket:
                cls._active_by_tick.pop(tms, None)
                tmr = cls._tick_timers.pop(tms, None)
                if tmr is not None:
                    tmr.remove()

    @classmethod
    def _step_bucket(cls, tms: int) -> None:
        bucket = cls._active_by_tick.get(tms)
        if not bucket:
            tmr = cls._tick_timers.pop(tms, None)
            if tmr is not None:
                tmr.remove()
            return
        _prof_t0 = time.perf_counter() if profiler.enabled else 0.0
        try:
            # 快照遍历：按发射顺序确定性步进，允许回调中销毁/新增弹道
            for m in list(bucket):
                if not m.finished:
                    m._step()
            # 步进后若已全部结束，立即释放共享计时器实现零泄漏
            cur = cls._active_by_tick.get(tms)
            if not cur:
                cls._active_by_tick.pop(tms, None)
                tmr = cls._tick_timers.pop(tms, None)
                if tmr is not None:
                    tmr.remove()
        finally:
            if _prof_t0:
                profiler.record("missile.step_bucket", (time.perf_counter() - _prof_t0) * 1000.0)

    @classmethod
    def launch_line(
        cls,
        source: Unit,
        target_x: float,
        target_y: float,
        *,
        speed: float = 1000.0,
        radius: float = 80.0,
        max_distance: Optional[float] = None,
        pierce: int = 1,
        model: str = "",
        on_hit: Optional[Callable[["Missile", Unit], Optional[bool]]] = None,
        on_finish: Optional[Callable[["Missile"], None]] = None,
        **kwargs: Any,
    ) -> "Missile":
        """从 source 位置朝 (target_x, target_y) 发射直线弹道。"""
        sx, sy = source.get_position()
        dx, dy = target_x - sx, target_y - sy
        dist = math.hypot(dx, dy)
        angle = math.degrees(math.atan2(dy, dx)) if dist > 1e-6 else source.get_facing()
        return cls(
            source=source,
            x=sx,
            y=sy,
            speed=speed,
            radius=radius,
            max_distance=dist if max_distance is None else max_distance,
            angle_deg=angle,
            pierce=pierce,
            model=model,
            on_hit=on_hit,
            on_finish=on_finish,
            **kwargs,
        )

    @classmethod
    def launch_homing(
        cls,
        source: Unit,
        target: Unit,
        *,
        speed: float = 900.0,
        hit_radius: float = 48.0,
        arc_height: float = 0.0,
        model: str = "",
        on_hit: Optional[Callable[["Missile", Unit], Optional[bool]]] = None,
        on_finish: Optional[Callable[["Missile"], None]] = None,
        **kwargs: Any,
    ) -> "Missile":
        """从 source 发射追踪目标单位的弹道。"""
        sx, sy = source.get_position()
        tx, ty = target.get_position()
        dist = max(1.0, math.hypot(tx - sx, ty - sy))
        angle = math.degrees(math.atan2(ty - sy, tx - sx))
        return cls(
            source=source,
            x=sx,
            y=sy,
            speed=speed,
            radius=hit_radius,
            max_distance=max(dist * 3.0, 2000.0),
            angle_deg=angle,
            target_unit=target,
            arc_height=arc_height,
            pierce=1,
            model=model,
            on_hit=on_hit,
            on_finish=on_finish,
            **kwargs,
        )

    def _step(self) -> None:
        if self.finished:
            return

        step_dist = self._step_dist

        # 追踪模式
        if self.target_unit is not None:
            if self.target_unit.is_destroyed:
                self.destroy()
                return
            tx, ty = self.target_unit.get_position()
            dx, dy = tx - self.x, ty - self.y
            rem = math.hypot(dx, dy)
            if rem <= max(self.radius, step_dist):
                self.x, self.y = tx, ty
                self._sync_effect(update_yaw=True)
                if self.on_hit is not None:
                    self.on_hit(self, self.target_unit)
                self.destroy()
                return
            self.angle_deg = math.degrees(math.atan2(dy, dx))
            self.x += (dx / rem) * step_dist
            self.y += (dy / rem) * step_dist
            self.traveled += step_dist
            self._update_arc_z()
            self._sync_effect(update_yaw=True)
            if self.traveled >= self.max_distance:
                self.destroy()
            return

        # 直线/穿透模式（复用发射时预计算的步进向量，飞行中免重复算三角函数与朝向）
        self.x += self._step_dx
        self.y += self._step_dy
        self.traveled += step_dist
        self._update_arc_z()
        self._sync_effect(update_yaw=False)

        hits = units_in_circle(
            self.x,
            self.y,
            self.radius,
            alive_only=True,
            enemy_of=self.source.owner,
            exclude=self.source,
        )
        for u in hits:
            if u.handle_id in self.hit_ids:
                continue
            self.hit_ids[u.handle_id] = None
            stop = False
            if self.on_hit is not None:
                res = self.on_hit(self, u)
                if res is True:
                    stop = True
            if stop or (self.pierce > 0 and len(self.hit_ids) >= self.pierce):
                self.destroy()
                return

        if self.traveled >= self.max_distance:
            self.destroy()

    def _update_arc_z(self) -> None:
        if self.arc_height <= 0.0:
            self.z = self.base_z
            return
        t = min(1.0, self.traveled / self.max_distance)
        self.z = self.base_z + 4.0 * self.arc_height * t * (1.0 - t)

    def _sync_effect(self, *, update_yaw: bool = False) -> None:
        if self._effect is not None and not self._effect.is_destroyed:
            self._effect.set_position(self.x, self.y, self.z)
            if update_yaw and abs(self.angle_deg - self._last_effect_yaw) > 0.5:
                self._last_effect_yaw = self.angle_deg
                self._effect.set_rotation(yaw=self.angle_deg)

    def destroy(self) -> None:
        if self.finished:
            return
        self.finished = True
        Missile._unregister_active(self)
        if self._timer is not None:
            self._timer.remove()
            self._timer = None
        if self._effect is not None:
            if self._use_effect_pool:
                effect_pool.release(self._effect)
            else:
                self._effect.destroy()
            self._effect = None
        if self.on_finish is not None:
            self.on_finish(self)


__all__ = ["Missile"]
