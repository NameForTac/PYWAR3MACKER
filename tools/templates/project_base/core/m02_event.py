"""统一事件系统与全局事件总线（模块名驱动，无 ac 依赖）。

特性：
- 同时支持对象级事件（event_on / event_once / event_dispatch / event_notify / event_off_all）
  与全局事件总线（bus.on / bus.once / bus.emit / bus.dispatch / bus.off_all）。
- 支持 priority（数值越大越先执行，同优先级 FIFO）。
- 支持 once（触发一次后自动注销）。
- 快照遍历安全（回调内增删订阅不越界、不漏触发）。
- 单回调异常隔离（打印堆栈但不中断后续订阅者）。
"""

from __future__ import annotations

import traceback
from dataclasses import dataclass
from typing import Any, Callable, Optional


@dataclass
class Subscription:
    _event_list: list["Subscription"] | None
    callback: Callable | None
    priority: int = 0
    once: bool = False
    enable_flag: bool = True
    removed: bool = False

    def disable(self) -> None:
        """暂停当前订阅的响应。"""
        self.enable_flag = False

    def enable(self) -> None:
        """恢复当前订阅的响应。"""
        self.enable_flag = True

    def is_enable(self) -> bool:
        """当前订阅是否处于启用状态。"""
        return self.enable_flag

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        if self.removed or self.callback is None or not self.enable_flag:
            return None
        cb = self.callback
        if self.once:
            self.remove()
        return cb(*args, **kwargs)

    def remove(self) -> None:
        """从事件列表中移除当前订阅，并断开内部引用。"""
        if self.removed:
            return
        self.removed = True
        event_list = self._event_list
        self._event_list = None
        self.callback = None
        if event_list is None:
            return
        try:
            event_list.remove(self)
        except ValueError:
            pass


_MAX_EVENT_DEPTH = 32
_event_depth = 0


def _get_events(obj: Any, create: bool = False) -> dict[str, list[Subscription]] | None:
    events = getattr(obj, "events", None)
    if events is None and create:
        events = {}
        setattr(obj, "events", events)
    return events


def event_dispatch(obj: Any, name: str, *args: Any, **kwargs: Any) -> Any:
    """按优先级分发事件，遇到首个非 None 返回值即短路返回（带递归熔断保护）。"""
    global _event_depth
    if _event_depth >= _MAX_EVENT_DEPTH:
        from core.m01_platform import log_warn

        log_warn(f"[Event] 事件 '{name}' 触发递归熔断（深度 >= {_MAX_EVENT_DEPTH}），已中止派发")
        return None

    events = _get_events(obj, create=False)
    if not events:
        return None

    subs = events.get(name)
    if not subs:
        return None

    _event_depth += 1
    try:
        for sub in tuple(subs):
            if sub.removed or not sub.enable_flag:
                continue
            try:
                result = sub(*args, **kwargs)
            except Exception:
                from core.m01_platform import log_error

                log_error(f"[Event] 事件 '{name}' 回调异常:\n{traceback.format_exc()}")
                continue
            if result is not None:
                return result
        return None
    finally:
        _event_depth -= 1


def event_notify(obj: Any, name: str, *args: Any, **kwargs: Any) -> None:
    """按优先级广播事件给所有启用的订阅者（不短路，带递归熔断保护）。"""
    global _event_depth
    if _event_depth >= _MAX_EVENT_DEPTH:
        from core.m01_platform import log_warn

        log_warn(f"[Event] 事件 '{name}' 触发递归熔断（深度 >= {_MAX_EVENT_DEPTH}），已中止广播")
        return

    events = _get_events(obj, create=False)
    if not events:
        return

    subs = events.get(name)
    if not subs:
        return

    _event_depth += 1
    try:
        for sub in tuple(subs):
            if sub.removed or not sub.enable_flag:
                continue
            try:
                sub(*args, **kwargs)
            except Exception:
                from core.m01_platform import log_error

                log_error(f"[Event] 事件 '{name}' 回调异常:\n{traceback.format_exc()}")
    finally:
        _event_depth -= 1


def event_on(
    obj: Any,
    name: str,
    callback: Callable,
    *,
    priority: int = 0,
    once: bool = False,
) -> Subscription:
    """注册事件订阅（priority 越大越先触发）。"""
    events = _get_events(obj, create=True)
    assert events is not None
    subs = events.setdefault(name, [])
    sub = Subscription(subs, callback, priority=priority, once=once)

    insert_at = len(subs)
    for idx, existing in enumerate(subs):
        if priority > existing.priority:
            insert_at = idx
            break
    subs.insert(insert_at, sub)
    return sub


def event_once(obj: Any, name: str, callback: Callable, *, priority: int = 0) -> Subscription:
    """注册一次性事件订阅，触发后自动注销。"""
    return event_on(obj, name, callback, priority=priority, once=True)


def event_off_all(obj: Any, name: Optional[str] = None) -> int:
    """移除对象上的指定事件或全部事件订阅，返回移除数量。"""
    events = _get_events(obj, create=False)
    if not events:
        return 0

    removed_count = 0
    if name is not None:
        subs = events.pop(name, [])
        for sub in tuple(subs):
            sub.remove()
            removed_count += 1
        return removed_count

    for key in list(events.keys()):
        subs = events.pop(key, [])
        for sub in tuple(subs):
            sub.remove()
            removed_count += 1
    return removed_count


def event_register(obj: Any, name: str, *, priority: int = 0, once: bool = False):
    """装饰器方式注册事件订阅。"""
    def binder(callback: Callable) -> Subscription:
        return event_on(obj, name, callback, priority=priority, once=once)

    return binder


class Events:
    """框架标准事件名称常量（避免手写字符串拼错）。"""

    # 游戏生命周期
    GAME_INIT = "game:init"
    GAME_START = "game:start"
    GAME_TICK = "game:tick"
    GAME_STOP = "game:stop"
    GAME_EXIT = "game:exit"
    GAME_DESYNC = "game:desync"

    # 对象生命周期（MHAPI 驱动）
    UNIT_CREATE = "unit:create"
    UNIT_REMOVE = "unit:remove"
    ITEM_REMOVE = "item:remove"

    # 玩家与同步
    PLAYER_GOLD_CHANGE = "player:gold_change"
    PLAYER_LUMBER_CHANGE = "player:lumber_change"
    SYNC_DATA = "sync:data"

    # 热重载
    HOT_RELOAD = "system:hot_reload"


class EventBus:
    """全局事件总线。"""

    def __init__(self) -> None:
        self.events: dict[str, list[Subscription]] = {}

    def on(
        self,
        name: str,
        callback: Optional[Callable] = None,
        *,
        priority: int = 0,
        once: bool = False,
    ):
        """注册事件监听，支持直接调用或装饰器两种写法。"""
        if callback is not None:
            return event_on(self, name, callback, priority=priority, once=once)

        def _decorator(fn: Callable) -> Subscription:
            return event_on(self, name, fn, priority=priority, once=once)

        return _decorator

    def once(
        self,
        name: str,
        callback: Optional[Callable] = None,
        *,
        priority: int = 0,
    ):
        """注册一次性事件监听。"""
        if callback is not None:
            return event_once(self, name, callback, priority=priority)

        def _decorator(fn: Callable) -> Subscription:
            return event_once(self, name, fn, priority=priority)

        return _decorator

    def emit(self, name: str, *args: Any, **kwargs: Any) -> None:
        """广播事件（不短路）。"""
        event_notify(self, name, *args, **kwargs)

    def dispatch(self, name: str, *args: Any, **kwargs: Any) -> Any:
        """分发事件（遇到首个非 None 返回值短路返回）。"""
        return event_dispatch(self, name, *args, **kwargs)

    def off_all(self, name: Optional[str] = None) -> int:
        """移除指定事件或全部事件监听。"""
        return event_off_all(self, name)

    def clear(self) -> None:
        """Remove every subscription from the bus."""
        self.off_all()


bus = EventBus()

__all__ = [
    "Events",
    "EventBus",
    "Subscription",
    "bus",
    "event_dispatch",
    "event_notify",
    "event_off_all",
    "event_on",
    "event_once",
    "event_register",
]
