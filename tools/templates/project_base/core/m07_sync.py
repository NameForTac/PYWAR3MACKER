"""异步数据同步通道（底层基座 4/5，已加固防刷限流与长度校验）。

基于 MHAPI 的 MHSyncEvent 实现：
- 发送端（本地异步逻辑，如 UI 点击、按键）：sync.send("ui_buy", {"item_id": "I001"})
- 接收端（全员同步逻辑）：@sync.on("ui_buy") def on_buy(player_handle, payload): ...
- 安全加固（全员确定性，绝不引发异步）：
  1. 载荷大小上限（默认 4096 字节），拒绝超大恶意包；
  2. 基于游戏逻辑毫秒时钟 core.m05_timer.clock() 的滑动窗口限流（全员同步丢弃刷屏包）；
  3. 严格白名单路由（默认仅派发已注册的 key）。
"""

from __future__ import annotations

import json
import traceback
from collections import deque
from typing import Any, Callable, Optional

from core.m01_platform import cj, has_mh, in_war3, log_error, log_warn, mh_call
from core.m02_event import Events, bus
from core.m03_game_object import resolve_handle_id
from core.m05_timer import clock as game_clock_ms


class SyncChannel:
    """按 key 路由的异步->同步消息通道（带确定性防刷与长度保护）。"""

    def __init__(
        self,
        *,
        max_payload_bytes: int = 4096,
        rate_limit_window_ms: int = 1000,
        rate_limit_max_calls: int = 20,
        strict_registered_keys: bool = True,
    ) -> None:
        self._handlers: dict[str, list[Callable[[Any, Any], None]]] = {}
        self._registered_keys: set[str] = set()
        self._triggers: dict[str, Any] = {}
        self._rate_buckets: dict[tuple[int, str], deque[int]] = {}
        self.recent_trace: deque[str] = deque(maxlen=16)
        self.offline_loopback: bool = True

        self.max_payload_bytes: int = max_payload_bytes
        self.rate_limit_window_ms: int = rate_limit_window_ms
        self.rate_limit_max_calls: int = rate_limit_max_calls
        self.strict_registered_keys: bool = strict_registered_keys

    def _ensure_key_registered(self, key: str) -> None:
        if key in self._registered_keys:
            return
        self._registered_keys.add(key)
        if not in_war3() or not has_mh("MHSyncEvent_Register"):
            return

        trig = cj.CreateTrigger()

        def _on_sync() -> None:
            sender = mh_call("MHEvent_GetPlayer")
            recv_key = mh_call("MHSyncEvent_GetKey", default=key)
            raw_data = mh_call("MHSyncEvent_GetData", default="")
            self.dispatch_raw(sender, recv_key, raw_data)

        cj.TriggerAddAction(trig, _on_sync)
        mh_call("MHSyncEvent_Register", trig, key)
        self._triggers[key] = trig

    def on(self, key: str, callback: Optional[Callable[[Any, Any], None]] = None):
        """注册同步数据处理器 callback(player_handle, data)，支持装饰器写法。

        注意：所有 @sync.on(key) 必须在开局前对称注册，禁止在局部玩家分支中动态注册新 key。
        """
        def _bind(fn: Callable[[Any, Any], None]):
            self._handlers.setdefault(key, []).append(fn)
            self._ensure_key_registered(key)
            return fn

        if callback is not None:
            return _bind(callback)
        return _bind

    def off(self, key: str, callback: Callable[[Any, Any], None]) -> None:
        """移除指定 key 的同步回调。"""
        lst = self._handlers.get(key)
        if not lst:
            return
        try:
            lst.remove(callback)
        except ValueError:
            pass

    def _check_rate_limit(self, sender_player: Any, key: str) -> bool:
        """基于游戏逻辑时钟的确定性滑动窗口限流（全员结果一致，绝不异步）。"""
        if self.rate_limit_max_calls <= 0 or self.rate_limit_window_ms <= 0:
            return True
        sender_id = resolve_handle_id(sender_player)
        now = game_clock_ms()
        bucket = self._rate_buckets.setdefault((sender_id, key), deque())
        cutoff = now - self.rate_limit_window_ms
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.rate_limit_max_calls:
            return False
        bucket.append(now)
        return True

    def send(self, key: str, payload: Any, *, local_player: Any = None) -> bool:
        """发送同步数据（自动 JSON 序列化；超长包在发送端直接拦截）。"""
        if isinstance(payload, str):
            raw = payload
        else:
            raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

        if self.max_payload_bytes > 0 and len(raw.encode("utf-8")) > self.max_payload_bytes:
            log_warn(f"[Sync] 拒绝发送超长载荷: key='{key}', bytes={len(raw.encode('utf-8'))}")
            return False

        self.recent_trace.append(f"SEND@{game_clock_ms()}ms key={key} len={len(raw)} data={raw[:60]}")
        if in_war3() and has_mh("MHSyncEvent_Sync"):
            res = mh_call("MHSyncEvent_Sync", key, raw)
            if res is False or (isinstance(res, int) and res < 0):
                log_error(f"[Sync] 底层同步发送失败: key='{key}', rc={res!r}")
                return False
            return True
        if self.offline_loopback:
            return self.dispatch_raw(local_player, key, raw)
        return False

    def dispatch_raw(self, sender_player: Any, key: str, raw_data: str) -> bool:
        """校验长度/白名单/限流后，解析载荷并分发给处理器及全局事件总线。"""
        if self.strict_registered_keys and key not in self._registered_keys:
            log_warn(f"[Sync] 忽略未注册同步键: '{key}'")
            return False

        if not isinstance(raw_data, str):
            return False

        if self.max_payload_bytes > 0 and len(raw_data.encode("utf-8")) > self.max_payload_bytes:
            log_warn(f"[Sync] 丢弃超长同步包: key='{key}'")
            return False

        if not self._check_rate_limit(sender_player, key):
            log_warn(f"[Sync] 触发同步限流，已丢弃刷屏包: key='{key}'")
            return False

        decoded: Any = raw_data
        if raw_data and raw_data[0] in ("{", "[", '"', "-", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "t", "f", "n"):
            try:
                decoded = json.loads(raw_data)
            except Exception:
                decoded = raw_data

        self.recent_trace.append(
            f"RECV@{game_clock_ms()}ms p={resolve_handle_id(sender_player)} key={key} data={raw_data[:60]}"
        )
        bus.emit(Events.SYNC_DATA, sender_player, key, decoded)
        for fn in tuple(self._handlers.get(key, ())):
            try:
                fn(sender_player, decoded)
            except Exception:
                log_error(f"[Sync] 处理同步键 '{key}' 回调异常:\n{traceback.format_exc()}")
        return True

    def clear(self) -> None:
        """清空所有同步处理器与限流窗口（用于测试重置）。"""
        self._handlers.clear()
        self._registered_keys.clear()
        self._triggers.clear()
        self._rate_buckets.clear()


sync = SyncChannel()

__all__ = ["SyncChannel", "sync"]
