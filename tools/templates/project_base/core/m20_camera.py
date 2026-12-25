# -*- coding: utf-8 -*-
"""
core/m20_camera.py — 纯本地镜头控制引擎（屏幕震动 / 平滑运镜 / 视距插值 / 边界限制）

零联机异步保证：
- 所有镜头操作仅作用于本地客户端视口，不创建任何 JASS 句柄、不消耗同步随机源、不修改游戏逻辑状态；
- 震动波形使用确定性三角函数 + 指数衰减，不调用同步随机。
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional, Tuple

from core.m01_platform import cj, in_war3
from core.m05_timer import FrameTimer, clock as logic_clock_ms, loop as timer_loop


@dataclass
class _ShakeTask:
    intensity: float
    start_ms: float
    duration_ms: float
    decay: bool
    freq_hz: float
    phase: float


@dataclass
class _PanTask:
    start_x: float
    start_y: float
    target_x: float
    target_y: float
    start_ms: float
    duration_ms: float
    start_dist: Optional[float]
    target_dist: Optional[float]
    start_aoa: Optional[float]
    target_aoa: Optional[float]
    on_finish: Optional[Callable[[], None]]


class CameraController:
    """魔兽 1.27a 本地镜头控制器（震动、平滑插值运镜、边界限制）。"""

    def __init__(self) -> None:
        self._shakes: list[_ShakeTask] = []
        self._pan: Optional[_PanTask] = None
        self._timer: Optional[FrameTimer] = None
        self._bounds: Optional[Tuple[float, float, float, float]] = None
        self._shake_active_native: bool = False
        # 离线模拟状态（便于单测断言）
        self._sim_x: float = 0.0
        self._sim_y: float = 0.0
        self._sim_dist: float = 1650.0
        self._sim_aoa: float = 304.0
        self._last_shake_offset: Tuple[float, float] = (0.0, 0.0)

    @property
    def position(self) -> Tuple[float, float]:
        if in_war3() and cj is not None and hasattr(cj, "GetCameraTargetPositionX"):
            try:
                return float(cj.GetCameraTargetPositionX()), float(cj.GetCameraTargetPositionY())
            except Exception:
                pass
        return (self._sim_x, self._sim_y)

    @property
    def is_shaking(self) -> bool:
        return bool(self._shakes)

    @property
    def is_panning(self) -> bool:
        return self._pan is not None

    @property
    def last_shake_offset(self) -> Tuple[float, float]:
        return self._last_shake_offset

    @staticmethod
    def _now_ms() -> float:
        return float(logic_clock_ms()) if in_war3() else (time.monotonic() * 1000.0)

    def _ensure_timer(self) -> None:
        # 始终对称复用单一定时器（绝不按本地镜头距离在单端条件挂载同步定时器，防 W2-RT09-B2）
        if self._timer is None and (self._shakes or self._pan is not None):
            self._timer = timer_loop(20, self._tick)

    def _stop_timer_if_idle(self) -> None:
        if not self._shakes and self._pan is None and self._timer is not None:
            self._timer.remove()
            self._timer = None

    def set_bounds(self, min_x: float, min_y: float, max_x: float, max_y: float) -> None:
        lo_x, hi_x = (min_x, max_x) if min_x <= max_x else (max_x, min_x)
        lo_y, hi_y = (min_y, max_y) if min_y <= max_y else (max_y, min_y)
        self._bounds = (float(lo_x), float(lo_y), float(hi_x), float(hi_y))
        if in_war3() and cj is not None and hasattr(cj, "SetCameraBounds"):
            try:
                cj.SetCameraBounds(lo_x, lo_y, lo_x, hi_y, hi_x, hi_y, hi_x, lo_y)
            except Exception:
                pass

    def _clamp_pos(self, x: float, y: float) -> Tuple[float, float]:
        if self._bounds is None:
            return x, y
        lo_x, lo_y, hi_x, hi_y = self._bounds
        return max(lo_x, min(hi_x, x)), max(lo_y, min(hi_y, y))

    def shake(
        self,
        intensity: float = 12.0,
        duration_ms: int = 350,
        *,
        source_x: Optional[float] = None,
        source_y: Optional[float] = None,
        max_dist: float = 1800.0,
        decay: bool = True,
        freq_hz: float = 28.0,
    ) -> bool:
        """触发本地屏幕震动（支持按震源距离衰减，纯本地零异步）。"""
        amp = max(0.0, float(intensity))
        dur = max(20, int(duration_ms))
        if amp <= 0.0:
            return False
        if source_x is not None and source_y is not None and max_dist > 1.0:
            cx, cy = self.position
            d = math.hypot(float(source_x) - cx, float(source_y) - cy)
            if d >= max_dist:
                return False
            amp *= max(0.0, 1.0 - d / float(max_dist))
            if amp < 0.5:
                return False

        now = self._now_ms()
        self._shakes.append(
            _ShakeTask(
                intensity=amp,
                start_ms=now,
                duration_ms=float(dur),
                decay=bool(decay),
                freq_hz=max(4.0, float(freq_hz)),
                phase=(len(self._shakes) * 1.618) % (math.tau),
            )
        )
        if in_war3() and cj is not None and hasattr(cj, "CameraSetTargetNoise"):
            try:
                cj.CameraSetTargetNoise(min(60.0, amp), max(4.0, float(freq_hz)))
                self._shake_active_native = True
            except Exception:
                pass
        self._ensure_timer()
        return True

    def stop_shake(self) -> None:
        self._shakes.clear()
        self._last_shake_offset = (0.0, 0.0)
        if self._shake_active_native and in_war3() and cj is not None and hasattr(cj, "CameraSetTargetNoise"):
            try:
                cj.CameraSetTargetNoise(0.0, 0.0)
            except Exception:
                pass
        self._shake_active_native = False
        self._stop_timer_if_idle()

    def smooth_to(
        self,
        target_x: float,
        target_y: float,
        duration_ms: int = 500,
        *,
        distance: Optional[float] = None,
        angle_deg: Optional[float] = None,
        on_finish: Optional[Callable[[], None]] = None,
    ) -> None:
        """平滑三次缓出运镜到目标坐标（可选同步插值视距与俯角，随时可 stop_pan 打断）。"""
        tx, ty = self._clamp_pos(float(target_x), float(target_y))
        sx, sy = self.position
        dur = max(1, int(duration_ms))
        start_dist = self._sim_dist
        start_aoa = self._sim_aoa
        if in_war3() and cj is not None and hasattr(cj, "GetCameraField"):
            try:
                start_dist = float(cj.GetCameraField(0))  # CAMERA_FIELD_TARGET_DISTANCE
                start_aoa = math.degrees(float(cj.GetCameraField(2)))  # CAMERA_FIELD_ANGLE_OF_ATTACK
            except Exception:
                pass
        self._pan = _PanTask(
            start_x=sx,
            start_y=sy,
            target_x=tx,
            target_y=ty,
            start_ms=self._now_ms(),
            duration_ms=float(dur),
            start_dist=start_dist if distance is not None else None,
            target_dist=float(distance) if distance is not None else None,
            start_aoa=start_aoa if angle_deg is not None else None,
            target_aoa=float(angle_deg) if angle_deg is not None else None,
            on_finish=on_finish,
        )
        self._ensure_timer()

    def stop_pan(self) -> None:
        self._pan = None
        self._stop_timer_if_idle()

    def step(self, now_ms: Optional[float] = None) -> None:
        """推进一帧本地镜头插值与震动（实机走确定性逻辑时钟，离线单测可直接传 now_ms 推进）。"""
        now = self._now_ms() if now_ms is None else float(now_ms)

        # 1. 运镜插值
        if self._pan is not None:
            pan = self._pan
            t = max(0.0, min(1.0, (now - pan.start_ms) / pan.duration_ms))
            # Cubic ease-out: 1 - (1 - t)^3
            e = 1.0 - (1.0 - t) ** 3
            nx = pan.start_x + (pan.target_x - pan.start_x) * e
            ny = pan.start_y + (pan.target_y - pan.start_y) * e
            self._sim_x, self._sim_y = nx, ny
            if in_war3() and cj is not None and hasattr(cj, "SetCameraPosition"):
                try:
                    cj.SetCameraPosition(nx, ny)
                    if pan.target_dist is not None and pan.start_dist is not None and hasattr(cj, "SetCameraField"):
                        nd = pan.start_dist + (pan.target_dist - pan.start_dist) * e
                        self._sim_dist = nd
                        cj.SetCameraField(0, nd, 0.0)
                    if pan.target_aoa is not None and pan.start_aoa is not None and hasattr(cj, "SetCameraField"):
                        na = pan.start_aoa + (pan.target_aoa - pan.start_aoa) * e
                        self._sim_aoa = na
                        cj.SetCameraField(2, na, 0.0)
                except Exception:
                    pass
            else:
                if pan.target_dist is not None and pan.start_dist is not None:
                    self._sim_dist = pan.start_dist + (pan.target_dist - pan.start_dist) * e
                if pan.target_aoa is not None and pan.start_aoa is not None:
                    self._sim_aoa = pan.start_aoa + (pan.target_aoa - pan.start_aoa) * e

            if t >= 1.0:
                cb = pan.on_finish
                self._pan = None
                if callable(cb):
                    cb()

        # 2. 震动衰减
        if self._shakes:
            ox, oy = 0.0, 0.0
            alive: list[_ShakeTask] = []
            max_amp = 0.0
            for sh in self._shakes:
                elapsed = now - sh.start_ms
                if elapsed >= sh.duration_ms:
                    continue
                alive.append(sh)
                frac = max(0.0, 1.0 - elapsed / sh.duration_ms) if sh.decay else 1.0
                amp = sh.intensity * frac
                if amp > max_amp:
                    max_amp = amp
                ang = (elapsed / 1000.0) * sh.freq_hz * math.tau + sh.phase
                ox += math.cos(ang) * amp
                oy += math.sin(ang * 1.31) * amp
            self._shakes = alive
            self._last_shake_offset = (ox, oy)
            if not alive:
                self.stop_shake()
            elif in_war3() and cj is not None and hasattr(cj, "CameraSetTargetNoise"):
                try:
                    cj.CameraSetTargetNoise(min(60.0, max_amp), 24.0)
                except Exception:
                    pass

        self._stop_timer_if_idle()

    def _tick(self, _t: Any = None) -> None:
        self.step()

    def reset(self) -> None:
        self.stop_shake()
        self.stop_pan()
        if in_war3() and cj is not None and hasattr(cj, "ResetToGameCamera"):
            try:
                cj.ResetToGameCamera(0.2)
            except Exception:
                pass


camera = CameraController()

__all__ = ["CameraController", "camera"]
