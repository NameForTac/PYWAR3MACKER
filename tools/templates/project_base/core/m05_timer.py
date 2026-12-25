"""统一计时器模块（帧轮盘计时器 + 原生 JASS 计时器，无 ac 依赖）。

推荐用法：
- 常规延迟/循环/限次：使用帧轮盘 `wait / loop / timer / uwait / uloop / utimer`（毫秒单位，零原生句柄消耗）。
- 仅在需要魔兽原生 TimerDialog 显示时使用 `NativeTimer`（别名 `Timer`）。
"""

from __future__ import annotations

import math
import traceback
from dataclasses import dataclass
from typing import Any, Callable, Optional

from core.m03_game_object import GameObject
from core.m04_object_manager import ObjectManager
from core.m01_platform import cj

# =============================================================================
# 1. 帧轮盘计时器（由 core.m08_game.runtime 统一 5ms Tick 或原生 10ms 计时器驱动）
# =============================================================================

_cur_frame = 0
_max_frame = 0
_cur_index = 0
_free_queue: list[list[Optional["FrameTimer"]]] = []
_timer_slots: dict[int, list[Optional["FrameTimer"]]] = {}
_jtimer: Any = None
_driver_started: bool = False


def _alloc_queue() -> list[Optional["FrameTimer"]]:
    if _free_queue:
        return _free_queue.pop()
    return []


def _normalize_timeout(timeout: Any) -> int:
    try:
        value = int(math.floor(float(timeout)))
    except (TypeError, ValueError):
        value = 1
    return max(value, 1)


def _m_timeout(t: "FrameTimer", timeout: int) -> None:
    ti = _cur_frame + timeout
    q = _timer_slots.get(ti)
    if q is None:
        q = _alloc_queue()
        _timer_slots[ti] = q
    t.timeout_frame = ti
    q.append(t)


def _m_wakeup(t: "FrameTimer") -> None:
    if t.removed:
        return
    try:
        t.on_timer(t)
    except Exception:
        from core.m01_platform import log_error

        log_error(f"[Timer] 计时器回调异常:\n{traceback.format_exc()}")
    if t.removed or t.pause_remaining is not None:
        return
    if t.timeout is not None:
        _m_timeout(t, t.timeout)
    else:
        t.removed = True


def _on_tick() -> None:
    global _cur_index
    q = _timer_slots.get(_cur_frame)
    if q is None:
        _cur_index = 0
        return

    for i in range(_cur_index, len(q)):
        callback = q[i]
        _cur_index = i + 1
        q[i] = None
        if callback:
            _m_wakeup(callback)

    _cur_index = 0
    _timer_slots.pop(_cur_frame, None)
    q.clear()
    _free_queue.append(q)


def tick_ms(delta_ms: int = 10) -> None:
    """推进帧轮盘 delta_ms 毫秒。"""
    global _cur_frame, _max_frame
    delta = max(1, int(delta_ms))
    if _cur_index != 0:
        _cur_frame -= 1
    _max_frame += delta
    while _cur_frame < _max_frame:
        _cur_frame += 1
        _on_tick()


def _tick_callback() -> None:
    tick_ms(10)


def start_timer_driver(use_native_timer: bool = True) -> bool:
    """启动帧轮盘底层驱动（幂等）。"""
    global _jtimer, _driver_started
    if _driver_started:
        return True
    _driver_started = True
    if use_native_timer and cj is not None and hasattr(cj, "CreateTimer"):
        _jtimer = cj.CreateTimer()
        cj.TimerStart(_jtimer, 0.01, True, _tick_callback)
        return True
    return False


def reset_for_test() -> None:
    """重置帧轮盘状态（仅供单元测试使用）。"""
    global _cur_frame, _max_frame, _cur_index, _driver_started, _jtimer
    if _jtimer is not None and cj is not None:
        try:
            destroy = getattr(cj, "DestroyTimer", None)
            if destroy is not None:
                destroy(_jtimer)
        except Exception:
            pass
    _jtimer = None
    _cur_frame = 0
    _max_frame = 0
    _cur_index = 0
    _timer_slots.clear()
    _free_queue.clear()
    _driver_started = False


def clock() -> int:
    """当前逻辑时钟（毫秒）。"""
    return _cur_frame


def timer_size() -> int:
    """当前活跃计时器数量。"""
    return sum(1 for ts in _timer_slots.values() for t in ts if t and not t.removed)


@dataclass
class FrameTimer:
    """帧轮盘计时器实例。"""

    on_timer: Callable[["FrameTimer"], None]
    timeout: Optional[int] = None
    timeout_frame: int = 0
    pause_remaining: Optional[int] = None
    removed: bool = False

    def remove(self) -> None:
        self.removed = True

    def get_remaining(self) -> int:
        if self.removed:
            return 0
        if self.pause_remaining is not None:
            return self.pause_remaining
        if self.timeout_frame == _cur_frame:
            return self.timeout or 0
        return max(0, self.timeout_frame - _cur_frame)

    def pause(self) -> None:
        if self.removed or self.pause_remaining is not None:
            return
        self.pause_remaining = self.get_remaining()
        q = _timer_slots.get(self.timeout_frame)
        if q is None:
            return
        for i in range(len(q) - 1, -1, -1):
            if q[i] is self:
                q[i] = None
                return

    def resume(self) -> None:
        if not self.removed and self.pause_remaining is not None:
            _m_timeout(self, max(1, self.pause_remaining))
            self.pause_remaining = None

    def set_next(self, timeout: float) -> None:
        if self.removed:
            return
        self.timeout = _normalize_timeout(timeout)
        q = _timer_slots.get(self.timeout_frame)
        if q is not None:
            for i in range(len(q) - 1, -1, -1):
                if q[i] is self:
                    q[i] = None
                    break
        _m_timeout(self, self.timeout)

    def execute(self, timeout: Optional[float] = None) -> None:
        if self.removed:
            return
        if timeout is not None:
            self.timeout = _normalize_timeout(timeout)
        q = _timer_slots.get(self.timeout_frame)
        if q is not None:
            for i in range(len(q) - 1, -1, -1):
                if q[i] is self:
                    q[i] = None
                    break
        _m_wakeup(self)


def wait(timeout: Any, on_timer: Optional[Callable[[FrameTimer], None]] = None):
    """一次计时器（单位：毫秒）。支持直接调用或装饰器。"""
    def _make(fn: Callable[[FrameTimer], None]) -> FrameTimer:
        t = FrameTimer(on_timer=fn)
        _m_timeout(t, _normalize_timeout(timeout))
        return t

    return _make(on_timer) if on_timer is not None else _make


def loop(timeout: Any, on_timer: Optional[Callable[[FrameTimer], None]] = None):
    """循环计时器（单位：毫秒）。支持直接调用或装饰器。"""
    def _make(fn: Callable[[FrameTimer], None]) -> FrameTimer:
        period = _normalize_timeout(timeout)
        t = FrameTimer(on_timer=fn, timeout=period)
        _m_timeout(t, period)
        return t

    return _make(on_timer) if on_timer is not None else _make


def timer(timeout: Any, count: int, on_timer: Optional[Callable[[FrameTimer], None]] = None):
    """限次循环计时器（单位：毫秒）。count=0 表示无限循环。"""
    def _make(fn: Callable[[FrameTimer], None]) -> FrameTimer:
        if count == 0:
            return loop(timeout, fn)
        remain = count

        def _on_timer(t: FrameTimer) -> None:
            nonlocal remain
            fn(t)
            remain -= 1
            if remain <= 0:
                t.remove()

        return loop(timeout, _on_timer)

    return _make(on_timer) if on_timer is not None else _make


def _utimer_initialize(u: Any) -> None:
    if not hasattr(u, "_timers") or getattr(u, "_timers") is None:
        u._timers = []
    timers = u._timers
    if len(timers) > 0:
        return

    def _cleanup(_: FrameTimer) -> None:
        timers_local = u._timers
        for i in range(len(timers_local) - 1, 0, -1):
            if timers_local[i].removed:
                timers_local[i] = timers_local[-1]
                timers_local.pop()
        if len(timers_local) == 1:
            timers_local[0].remove()
            timers_local.pop()

    timers.append(loop(10000, _cleanup))


def uwait(u: Any, timeout: float, on_timer: Callable[[FrameTimer], None]) -> FrameTimer:
    """绑定到对象 u 的一次计时器（对象销毁时自动清理）。"""
    _utimer_initialize(u)
    t = wait(timeout, on_timer)
    u._timers.append(t)
    return t


def uloop(u: Any, timeout: float, on_timer: Callable[[FrameTimer], None]) -> FrameTimer:
    """绑定到对象 u 的循环计时器（对象销毁时自动清理）。"""
    _utimer_initialize(u)
    t = loop(timeout, on_timer)
    u._timers.append(t)
    return t


def utimer(u: Any, timeout: float, count: int, on_timer: Callable[[FrameTimer], None]) -> FrameTimer:
    """绑定到对象 u 的限次计时器（对象销毁时自动清理）。"""
    _utimer_initialize(u)
    t = timer(timeout, count, on_timer)
    u._timers.append(t)
    return t


def clear_object_timers(u: Any) -> None:
    """立即移除绑定在对象 u 上的所有计时器。"""
    timers = getattr(u, "_timers", None)
    if not timers:
        return
    for t in tuple(timers):
        if hasattr(t, "remove"):
            t.remove()
    timers.clear()


# =============================================================================
# 2. 原生 JASS 计时器安全封装（仅在需要 TimerDialog 等原生交互时使用）
# =============================================================================

class NativeTimer(GameObject):
    """原生 JASS 计时器封装，请显式调用 destroy() 或配合 with 语句释放。"""

    def __init__(self) -> None:
        timer_ref = cj.CreateTimer()
        super().__init__(timer_ref)
        ObjectManager.register(self)

    def start(self, timeout: float, periodic: bool, callback: Callable) -> None:
        if not self.is_destroyed:
            cj.TimerStart(self.game_ref, timeout, periodic, callback)

    def pause(self) -> None:
        if not self.is_destroyed:
            cj.PauseTimer(self.game_ref)

    def resume(self) -> None:
        if not self.is_destroyed:
            cj.ResumeTimer(self.game_ref)

    def _on_destroy(self) -> None:
        cj.PauseTimer(self.game_ref)
        cj.DestroyTimer(self.game_ref)

    def get_elapsed(self) -> float:
        return 0.0 if self.is_destroyed else cj.TimerGetElapsed(self.game_ref)

    def get_remaining(self) -> float:
        return 0.0 if self.is_destroyed else cj.TimerGetRemaining(self.game_ref)

    def get_timeout(self) -> float:
        return 0.0 if self.is_destroyed else cj.TimerGetTimeout(self.game_ref)

    def __enter__(self) -> "NativeTimer":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.destroy()


Timer = NativeTimer

__all__ = [
    "FrameTimer",
    "NativeTimer",
    "Timer",
    "clear_object_timers",
    "clock",
    "loop",
    "reset_for_test",
    "start_timer_driver",
    "tick_ms",
    "timer",
    "timer_size",
    "uloop",
    "utimer",
    "uwait",
    "wait",
]
