from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Optional, Any

from jass import common as cj


_cur_frame = 0
_max_frame = 0
_cur_index = 0
_free_queue: list[list[Optional["Timer"]]] = []
_timer: dict[int, list[Optional["Timer"]]] = {}


def _alloc_queue() -> list[Optional["Timer"]]:
	if _free_queue:
		return _free_queue.pop()
	return []


def _normalize_timeout(timeout: Any) -> int:
	try:
		value = int(math.floor(float(timeout)))
	except (TypeError, ValueError):
		value = 1
	return max(value, 1)


def _m_timeout(t: "Timer", timeout: int) -> None:
	global _timer
	ti = _cur_frame + timeout
	q = _timer.get(ti)
	if q is None:
		q = _alloc_queue()
		_timer[ti] = q
	t.timeout_frame = ti
	q.append(t)


def _m_wakeup(t: "Timer") -> None:
	if t.removed:
		return
	t.on_timer(t)
	if t.removed or t.pause_remaining is not None:
		return
	if t.timeout is not None:
		_m_timeout(t, t.timeout)
	else:
		t.removed = True


def _on_tick() -> None:
	global _cur_index
	q = _timer.get(_cur_frame)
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
	_timer.pop(_cur_frame, None)
	q.clear()
	_free_queue.append(q)


def _tick_callback() -> None:
	global _cur_frame, _max_frame
	delta = 10
	if _cur_index != 0:
		_cur_frame -= 1
	_max_frame += delta
	while _cur_frame < _max_frame:
		_cur_frame += 1
		_on_tick()


def clock() -> int:
	return _cur_frame


def timer_size() -> int:
	return sum(len(ts) for ts in _timer.values())


@dataclass
class Timer:
	on_timer: Callable[["Timer"], None]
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
		return self.timeout_frame - _cur_frame

	def pause(self) -> None:
		self.pause_remaining = self.get_remaining()
		ti = self.timeout_frame
		q = _timer.get(ti)
		if q is None:
			return
		for i in range(len(q) - 1, -1, -1):
			if q[i] is self:
				q[i] = False
				return

	def resume(self) -> None:
		if self.pause_remaining is not None:
			_m_timeout(self, self.pause_remaining)
			self.pause_remaining = None

	def set_next(self, timeout: float) -> None:
		self.timeout = _normalize_timeout(timeout)

		ti = self.timeout_frame
		q = _timer.get(ti)
		if q is not None:
			for i in range(len(q) - 1, -1, -1):
				if q[i] is self:
					q[i] = False
					break

		_m_timeout(self, self.timeout)

	def execute(self, timeout: float = None) -> None:
		if timeout is not None:
			self.timeout = _normalize_timeout(timeout)

		ti = self.timeout_frame
		q = _timer.get(ti)
		if q is not None:
			for i in range(len(q) - 1, -1, -1):
				if q[i] is self:
					q[i] = False
					break

		_m_wakeup(self)


def wait(timeout: Any, on_timer: Optional[Callable[["Timer"], None]] = None):
	"""一次计时器。

	直接调用::

		wait(100, callback)  # 返回 Timer

	装饰器::

		@wait(100)
		def my_handler(t: Timer): ...
		# my_handler 即 Timer 实例，可调用 my_handler.remove() 等
	"""
	def _make(fn: Callable[["Timer"], None]) -> "Timer":
		t = Timer(on_timer=fn)
		_m_timeout(t, _normalize_timeout(timeout))
		return t

	if on_timer is not None:
		return _make(on_timer)
	return _make


def loop(timeout: Any, on_timer: Optional[Callable[["Timer"], None]] = None):
	"""循环计时器。

	直接调用::

		loop(200, callback)  # 返回 Timer

	装饰器::

		@loop(200)
		def my_tick(t: Timer): ...
		# my_tick 即 Timer 实例，可调用 my_tick.pause() 等
	"""
	def _make(fn: Callable[["Timer"], None]) -> "Timer":
		period = _normalize_timeout(timeout)
		t = Timer(on_timer=fn, timeout=period)
		_m_timeout(t, t.timeout)
		return t

	if on_timer is not None:
		return _make(on_timer)
	return _make


def timer(timeout: Any, count: int, on_timer: Optional[Callable[["Timer"], None]] = None):
	"""限次循环计时器。count=0 表示无限循环。

	直接调用::

		timer(150, 5, callback)  # 返回 Timer

	装饰器::

		@timer(150, 5)
		def my_tick(t: Timer): ...
		# my_tick 即 Timer 实例
	"""
	def _make(fn: Callable[["Timer"], None]) -> "Timer":
		if count == 0:
			return loop(timeout, fn)
		remain = count

		def _on_timer(t: "Timer") -> None:
			nonlocal remain
			fn(t)
			remain -= 1
			if remain <= 0:
				t.remove()

		return loop(timeout, _on_timer)

	if on_timer is not None:
		return _make(on_timer)
	return _make


def _utimer_initialize(u: Any) -> None:
	if not hasattr(u, "_timers") or getattr(u, "_timers") is None:
		u._timers = []
	timers = u._timers
	if len(timers) > 0:
		return

	def _cleanup(_: Timer) -> None:
		timers_local = u._timers
		for i in range(len(timers_local) - 1, 0, -1):
			if timers_local[i].removed:
				timers_local[i] = timers_local[-1]
				timers_local.pop()
		if len(timers_local) == 1:
			timers_local[0].remove()
			timers_local.pop()

	timers.append(loop(10000, _cleanup))


def uwait(u: Any, timeout: float, on_timer: Callable[[Timer], None]) -> Timer:
	_utimer_initialize(u)
	t = wait(timeout, on_timer)
	u._timers.append(t)
	return t


def uloop(u: Any, timeout: float, on_timer: Callable[[Timer], None]) -> Timer:
	_utimer_initialize(u)
	t = loop(timeout, on_timer)
	u._timers.append(t)
	return t


def utimer(u: Any, timeout: float, count: int, on_timer: Callable[[Timer], None]) -> Timer:
	_utimer_initialize(u)
	t = timer(timeout, count, on_timer)
	u._timers.append(t)
	return t


_jtimer = cj.CreateTimer()
cj.TimerStart(_jtimer, 0.01, True, _tick_callback)

