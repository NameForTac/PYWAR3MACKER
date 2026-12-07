"""游戏对象基类（底层基座 3/5）。

职责：
- 统一包装魔兽原生句柄（handle）与缓存 handleId，防止句柄销毁后无法注销。
- 提供对象级事件快捷方法（on / once / emit / dispatch）。
- 提供幂等 destroy()，销毁时自动清理对象绑定的全部事件订阅与计时器。
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from core.m02_event import (
    Subscription,
    event_dispatch,
    event_notify,
    event_off_all,
    event_on,
    event_once,
)
from core.m01_platform import cj, in_war3


def resolve_handle_id(game_ref: Any) -> int:
    """将魔兽句柄安全解析为整数 handleId（离线测试兼容直接传 int 或普通对象）。"""
    if game_ref is None:
        return 0
    if isinstance(game_ref, int):
        return game_ref
    if in_war3() and hasattr(cj, "GetHandleId"):
        return int(cj.GetHandleId(game_ref))
    return id(game_ref)


class GameObject:
    """所有魔兽托管对象（Unit / Item / Trigger / Timer / Effect 等）的统一基类。"""

    def __init__(self, game_ref: Any) -> None:
        self.game_ref: Any = game_ref
        self._handle_id: int = resolve_handle_id(game_ref)
        self._destroyed: bool = False
        self.events: dict[str, list[Subscription]] = {}

    @property
    def handle_id(self) -> int:
        return self._handle_id

    @property
    def is_destroyed(self) -> bool:
        return self._destroyed

    def get_id(self) -> int:
        """获取对象的唯一 ID（句柄 ID）。"""
        return self._handle_id

    # --- 对象级事件快捷方法 ---

    def on(
        self,
        name: str,
        callback: Callable,
        *,
        priority: int = 0,
        once: bool = False,
    ) -> Subscription:
        return event_on(self, name, callback, priority=priority, once=once)

    def once(
        self,
        name: str,
        callback: Callable,
        *,
        priority: int = 0,
    ) -> Subscription:
        return event_once(self, name, callback, priority=priority)

    def emit(self, name: str, *args: Any, **kwargs: Any) -> None:
        event_notify(self, name, *args, **kwargs)

    def dispatch(self, name: str, *args: Any, **kwargs: Any) -> Any:
        return event_dispatch(self, name, *args, **kwargs)

    # --- 生命周期清理 ---

    def _cleanup_attachments(self) -> None:
        """清理挂载在当前对象上的所有事件监听与绑定计时器。"""
        event_off_all(self)
        timers = getattr(self, "_timers", None)
        if timers:
            for t in tuple(timers):
                if hasattr(t, "remove"):
                    t.remove()
            timers.clear()

    def _on_destroy(self) -> None:
        """子类覆写此钩子以执行引擎句柄释放（如 DestroyTimer / DestroyTrigger）。"""
        pass

    def destroy(self) -> None:
        """幂等销毁：清理事件与计时器、执行子类释放逻辑并从 ObjectManager 注销。"""
        if self._destroyed:
            return
        self._destroyed = True
        try:
            self._cleanup_attachments()
            self._on_destroy()
        finally:
            from core.m04_object_manager import ObjectManager

            ObjectManager.unregister(self)

    def __repr__(self) -> str:
        state = "destroyed" if self._destroyed else "alive"
        return f"<{self.__class__.__name__} id={self._handle_id} {state}>"
