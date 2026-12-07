# -*- coding: utf-8 -*-
"""
u11_sync_bridge.py — UI 异步操作 → 联机同步桥（防异步/防掉线核心）

设计原理（参考 NZ client/sync.lua + server/sync.lua，并直接复用本内核已实测通过的 core.m07_sync）：
- War3 中所有 Frame 点击、鼠标、键盘事件都是 **本地异步** 的。
- 在回调中绝对不能直接扣金币、发装备、放技能，否则联机必掉线。
- 使用 `Button(..., sync_key="shop:buy_sword", on_sync_click=fn)` 或 `@ui_sync.on("shop:buy_sword")`：
  1. 本地点击按钮 -> `ui_sync.emit_click(sync_key, data)`
  2. 通过 `core.m07_sync.sync.send("ui:action", {"k": key, "d": data})` 广播给所有客户端
  3. 全员同步收到 `MHSyncEvent` -> 触发 `fn(player, button, data)`，安全修改同步游戏状态！
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

from core.m01_platform import log_error, log_warn
from core.m02_event import bus
from core.m07_sync import sync

if TYPE_CHECKING:
    from ui.u07_button import Button

SYNC_CHANNEL_KEY = "ui:action"

SyncClickHandler = Callable[[Any, Optional["Button"], Any], None]


class UISyncBridge:
    """UI 联机同步桥单例"""

    def __init__(self) -> None:
        self._initialized: bool = False
        self._sync_sub: Any = None
        self._buttons: Dict[str, "Button"] = {}
        self._handlers: Dict[str, List[SyncClickHandler]] = {}

    def init(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        self._sync_sub = sync.on(SYNC_CHANNEL_KEY, self._on_sync_received)

    def register_button(
        self,
        sync_key: str,
        button: "Button",
        handler: Optional[SyncClickHandler] = None,
    ) -> None:
        self.init()
        self._buttons[sync_key] = button
        if handler is not None:
            self.on(sync_key, handler)

    def unregister_button(self, sync_key: str, button: Optional["Button"] = None) -> None:
        cur = self._buttons.get(sync_key)
        if cur is None:
            return
        if button is None or cur is button:
            self._buttons.pop(sync_key, None)

    def on(self, sync_key: str, handler: Optional[SyncClickHandler] = None) -> Any:
        """注册某 sync_key 的同步点击处理器（支持函数调用和装饰器两种用法）"""
        self.init()

        def _reg(fn: SyncClickHandler) -> SyncClickHandler:
            bucket = self._handlers.setdefault(sync_key, [])
            if fn not in bucket:
                bucket.append(fn)
            return fn

        if handler is not None:
            return _reg(handler)
        return _reg

    def off(self, sync_key: str, handler: Optional[SyncClickHandler] = None) -> None:
        if handler is None:
            self._handlers.pop(sync_key, None)
        else:
            bucket = self._handlers.get(sync_key)
            if bucket and handler in bucket:
                bucket.remove(handler)

    def emit_click(self, sync_key: str, data: Any = None) -> bool:
        """在本地客户端触发一次同步点击广播"""
        self.init()
        payload = {"k": str(sync_key), "d": data}
        return sync.send(SYNC_CHANNEL_KEY, payload)

    def _on_sync_received(self, player: Any, payload: Any) -> None:
        if not isinstance(payload, dict):
            return
        sync_key = payload.get("k")
        data = payload.get("d")
        if not sync_key:
            return

        btn = self._buttons.get(sync_key)
        if btn is not None and btn.destroyed:
            self._buttons.pop(sync_key, None)
            btn = None

        # 先派发全局拦截事件（与 NZ `player:event_dispatch('ui:...')` 一致）
        if bus.dispatch("ui:sync_click", player=player, key=sync_key, button=btn, data=data):
            return

        handlers = self._handlers.get(sync_key)
        if not handlers:
            log_warn(f"[UI.Sync] 收到未绑定处理器的 UI 同步事件: key={sync_key!r}")
            return

        for fn in list(handlers):
            try:
                fn(player, btn, data)
            except Exception as exc:
                log_error(f"[UI.Sync] UI 同步回调异常 (key={sync_key!r}): {exc}")

    def reset(self) -> None:
        if self._initialized:
            sync.off(SYNC_CHANNEL_KEY, self._on_sync_received)
        self._sync_sub = None
        self._buttons.clear()
        self._handlers.clear()
        self._initialized = False


# 全局 UI 同步桥单例
ui_sync = UISyncBridge()
