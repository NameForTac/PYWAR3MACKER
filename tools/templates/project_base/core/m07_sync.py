# -*- coding: utf-8 -*-
"""双平台异步数据同步通道（底层基座 4/5，支持原生 0x6B 与 KK DzSyncDataImmediately）。

设计要点：
1. 确定性双后端路由（按优先级自动探测）：
   - `Mmr0x6BSyncAdapter`（standalone_127a / 自研引擎）：
     探测 `MMR_SyncSendBytes`/`MMR_SyncData` + `MMR_RegisterSyncEvent` + `MMR_GetSyncKey`
     + `MMR_GetSyncData` + `MMR_GetEventPlayer`，支持 `priority`（0 HIGH / 1 NORMAL / 2 LOW），
     大载荷由底层 0x6B 分片重组，硬上限 65535 字节。
   - `KkDzSyncAdapter`（kk_platform 零 PE 合规包 / 无自研同步接口时）：
     优先调用 `DzSyncDataImmediately`（免原版防洪水桶扣费），缺失时回退 `DzSyncData`；
     接收挂载 `DzTriggerRegisterSyncData` + `DzGetTriggerSyncData` + `DzGetTriggerSyncPlayer`；
     强制硬约束单包 UTF-8 字节长度 `<= 976` 字节，超长在发送端显式拒绝并返回 `False`。
2. 联机 Fail-Closed 安全护栏：
   - 处于 War3 实机环境且未探测到任何真实同步后端时，严禁静默跌入 `offline_loopback`，
     直接返回 `False` 并记录错误日志，杜绝联机 Desync；
   - 仅在离线无头测试（`not in_war3()`）或显式开启且确认为单人局时允许回环。
3. 确定性防刷与长度校验：
   - 全员基于游戏逻辑毫秒时钟 `core.m05_timer.clock()` 的滑动窗口限流；
   - 严格注册键白名单路由（默认仅派发已注册 key）；
   - `send_bytes` 走安全 ASCII Base64 帧封装，零 `\\0` 截断、跨双平台 100% 字节无损往返。
"""

from __future__ import annotations

import base64
import json
import traceback
from collections import deque
from typing import Any, Callable, Optional, Union

import core.m01_platform as _m01_platform
from core.m01_platform import cj, in_war3, japi_call, log_error, log_warn
from core.m02_event import Events, bus
from core.m03_game_object import resolve_handle_id
from core.m05_timer import clock as game_clock_ms


def _default_has_mmr(func_name: str = "MMR_SyncData") -> bool:
    fn = getattr(_m01_platform, "has_mmr", None) or getattr(_m01_platform, "has_mh", None)
    if callable(fn):
        return bool(fn(func_name))
    jmmr = getattr(_m01_platform, "jmmr", None)
    if jmmr is not None and callable(getattr(jmmr, func_name, None)):
        return True
    japi_mod = getattr(_m01_platform, "japi", None)
    return japi_mod is not None and callable(getattr(japi_mod, func_name, None))


def _default_has_mh(func_name: str = "MMR_SyncData") -> bool:
    fn = getattr(_m01_platform, "has_mh", None) or getattr(_m01_platform, "has_mmr", None)
    if callable(fn):
        return bool(fn(func_name))
    return _default_has_mmr(func_name)


def _default_has_kk(func_name: str = "DzSyncData") -> bool:
    fn = getattr(_m01_platform, "has_kk", None)
    if callable(fn):
        return bool(fn(func_name))
    japi_mod = getattr(_m01_platform, "japi", None)
    if japi_mod is not None and callable(getattr(japi_mod, func_name, None)):
        return True
    fn_mmr = getattr(_m01_platform, "has_mmr", None)
    return bool(fn_mmr(func_name)) if callable(fn_mmr) else False


def _default_mmr_call(func_name: str, *args: Any, default: Any = None) -> Any:
    fn = getattr(_m01_platform, "mmr_call", None) or getattr(_m01_platform, "mh_call", None)
    if callable(fn):
        return fn(func_name, *args, default=default)
    return japi_call(func_name, *args, default=default)


def _default_mh_call(func_name: str, *args: Any, default: Any = None) -> Any:
    fn = getattr(_m01_platform, "mh_call", None) or getattr(_m01_platform, "mmr_call", None)
    if callable(fn):
        return fn(func_name, *args, default=default)
    return japi_call(func_name, *args, default=default)


def _default_kk_call(func_name: str, *args: Any, default: Any = None) -> Any:
    fn = getattr(_m01_platform, "kk_call", None)
    if callable(fn):
        return fn(func_name, *args, default=default)
    return japi_call(func_name, *args, default=default)


has_mmr = _default_has_mmr
has_mh = _default_has_mh
has_kk = _default_has_kk
mmr_call = _default_mmr_call
mh_call = _default_mh_call
kk_call = _default_kk_call


def _has_mmr_api(func_name: str) -> bool:
    if has_mmr is not _default_has_mmr:
        return bool(has_mmr(func_name))
    return bool(has_mh(func_name))


def _call_mmr_api(func_name: str, *args: Any) -> Any:
    caller = mmr_call if mmr_call is not _default_mmr_call else mh_call
    return _invoke_japi(caller, func_name, *args)

SYNC_PRIO_HIGH = 0
SYNC_PRIO_NORMAL = 1
SYNC_PRIO_LOW = 2

MMR_0X6B_MAX_PAYLOAD_BYTES = 65535
KK_DZ_MAX_PAYLOAD_BYTES = 976

_B64_WIRE_PREFIX = "__b64__:"
_UNSUPPORTED = object()


def _clamp_priority(priority: int) -> int:
    try:
        p = int(priority)
    except (TypeError, ValueError):
        return SYNC_PRIO_NORMAL
    if p < SYNC_PRIO_HIGH:
        return SYNC_PRIO_HIGH
    if p > SYNC_PRIO_LOW:
        return SYNC_PRIO_LOW
    return p


def _invoke_japi(caller: Callable[..., Any], func_name: str, *args: Any) -> Any:
    """安全调用平台桥接函数，缺失时返回 `_UNSUPPORTED` 哨兵。"""
    try:
        return caller(func_name, *args, default=_UNSUPPORTED)
    except TypeError as exc:
        if "default" in str(exc):
            return caller(func_name, *args)
        raise


def _destroy_trigger_safe(trig: Any) -> None:
    if trig is None or cj is None:
        return
    destroy_fn = getattr(cj, "DestroyTrigger", None) or getattr(cj, "DisableTrigger", None)
    if callable(destroy_fn):
        try:
            destroy_fn(trig)
        except Exception:
            pass


def _is_send_failure(result: Any) -> bool:
    if result is False:
        return True
    if isinstance(result, int) and not isinstance(result, bool) and result < 0:
        return True
    return False


def resolve_sync_player_slot(sender_player: Any, *, default: Optional[int] = None) -> Optional[int]:
    """将同步回调中的 sender（Player 对象 / 0..15 槽位 / War3 原生 JASS player 句柄如 0x100001）规范化为 0..15 槽位。"""
    if sender_player is None or isinstance(sender_player, bool):
        return default
    for attr in ("index", "id"):
        val = getattr(sender_player, attr, None)
        if val is not None and not callable(val) and isinstance(val, int) and not isinstance(val, bool):
            if 0 <= val < 16:
                return int(val)
    if isinstance(sender_player, int):
        if 0 <= sender_player < 16:
            return int(sender_player)
    for cj_obj in (cj, getattr(_m01_platform, "cj", None)):
        if cj_obj is None:
            continue
        get_pid = getattr(cj_obj, "GetPlayerId", None)
        if callable(get_pid):
            try:
                pid = get_pid(sender_player)
                if isinstance(pid, int) and not isinstance(pid, bool) and 0 <= pid < 16:
                    return int(pid)
            except Exception:
                pass
    return default


def _detect_war3_human_player_count() -> Optional[int]:
    """在 War3 实机环境中统计在线人类玩家数；接口不可用时返回 None（按不安全联机处理）。"""
    if not in_war3() or cj is None:
        return None
    fn_player = getattr(cj, "Player", None)
    fn_slot = getattr(cj, "GetPlayerSlotState", None)
    fn_ctrl = getattr(cj, "GetPlayerController", None)
    if not (callable(fn_player) and callable(fn_slot) and callable(fn_ctrl)):
        return None
    playing_val = getattr(cj, "PLAYER_SLOT_STATE_PLAYING", None)
    if playing_val is None and callable(getattr(cj, "ConvertPlayerSlotState", None)):
        try:
            playing_val = cj.ConvertPlayerSlotState(1)
        except Exception:
            playing_val = 1
    if playing_val is None:
        playing_val = 1

    user_val = getattr(cj, "MAP_CONTROL_USER", None)
    if user_val is None and callable(getattr(cj, "ConvertMapControl", None)):
        try:
            user_val = cj.ConvertMapControl(0)
        except Exception:
            user_val = 0
    if user_val is None:
        user_val = 0

    count = 0
    try:
        for slot in range(12):
            p = fn_player(slot)
            if p is None:
                continue
            if fn_slot(p) == playing_val and fn_ctrl(p) == user_val:
                count += 1
        return count
    except Exception:
        return None


class Mmr0x6BSyncAdapter:
    """自研引擎原生 War3 1.27a 0x6B 同步后端（standalone_127a / mmr_engine.dll）。"""

    name: str = "mmr_0x6b"
    max_payload_bytes: int = MMR_0X6B_MAX_PAYLOAD_BYTES

    def __init__(self) -> None:
        self._probe_rejected: bool = False

    def reset_probe(self) -> None:
        self._probe_rejected = False

    def is_available(self) -> bool:
        if self._probe_rejected or not in_war3():
            return False
        has_tx = _has_mmr_api("MMR_SyncSendBytes") or _has_mmr_api("MMR_SyncData")
        has_rx = (
            _has_mmr_api("MMR_RegisterSyncEvent")
            and _has_mmr_api("MMR_GetSyncData")
            and _has_mmr_api("MMR_GetEventPlayer")
        )
        return bool(has_tx and has_rx)

    def register_key(
        self,
        key: str,
        on_dispatch: Callable[[Any, str, Any], bool],
    ) -> Any:
        if not self.is_available() or cj is None:
            return None
        trig = cj.CreateTrigger()

        def _on_mmr_sync() -> None:
            sender = _call_mmr_api("MMR_GetEventPlayer")
            if sender is _UNSUPPORTED:
                sender = None
            recv_key = _call_mmr_api("MMR_GetSyncKey")
            if recv_key is _UNSUPPORTED or not recv_key:
                recv_key = key
            raw_data = _call_mmr_api("MMR_GetSyncData")
            if raw_data is _UNSUPPORTED:
                raw_data = ""
            on_dispatch(sender, str(recv_key), raw_data)

        cj.TriggerAddAction(trig, _on_mmr_sync)
        rc = _call_mmr_api("MMR_RegisterSyncEvent", trig, key)
        if rc is _UNSUPPORTED:
            _destroy_trigger_safe(trig)
            self._probe_rejected = True
            return None
        if _is_send_failure(rc):
            _destroy_trigger_safe(trig)
            log_error(f"[Sync][MMR-0x6B] 注册同步事件失败: key='{key}', rc={rc!r}")
            return None
        return trig

    def send_text(
        self,
        key: str,
        raw_text: str,
        priority: int = SYNC_PRIO_NORMAL,
        *,
        prefer_bytes_api: bool = True,
    ) -> Any:
        byte_len = len(raw_text.encode("utf-8"))
        if byte_len > self.max_payload_bytes:
            log_warn(
                f"[Sync][MMR-0x6B] 拒绝发送超长载荷（硬上限 {self.max_payload_bytes}B）: "
                f"key='{key}', bytes={byte_len}"
            )
            return False

        prio = _clamp_priority(priority)
        api_order = (
            ("MMR_SyncSendBytes", "MMR_SyncData")
            if prefer_bytes_api
            else ("MMR_SyncData", "MMR_SyncSendBytes")
        )
        for api_name in api_order:
            if not _has_mmr_api(api_name):
                continue
            res = _call_mmr_api(api_name, key, raw_text, prio)
            if res is _UNSUPPORTED:
                continue
            if _is_send_failure(res):
                log_error(f"[Sync][MMR-0x6B] 底层发送失败({api_name}): key='{key}', prio={prio}, rc={res!r}")
                return False
            return True
        self._probe_rejected = True
        return _UNSUPPORTED

    def flush(self) -> int:
        if not self.is_available() or not _has_mmr_api("MMR_SyncFlush"):
            return 0
        res = _call_mmr_api("MMR_SyncFlush")
        if res is _UNSUPPORTED or res is None:
            return 0
        try:
            return max(0, int(res))
        except (TypeError, ValueError):
            return 0


class KkDzSyncAdapter:
    """KK 平台零 PE 合规同步后端（优先 DzSyncDataImmediately，硬上限 976B UTF-8）。"""

    max_payload_bytes: int = KK_DZ_MAX_PAYLOAD_BYTES

    def __init__(self) -> None:
        self._probe_rejected: bool = False

    def reset_probe(self) -> None:
        self._probe_rejected = False

    @property
    def uses_immediate(self) -> bool:
        return bool(in_war3() and has_kk("DzSyncDataImmediately"))

    @property
    def name(self) -> str:
        return "kk_dz_immediate" if self.uses_immediate else "kk_dz"

    def is_available(self) -> bool:
        if self._probe_rejected or not in_war3():
            return False
        has_tx = has_kk("DzSyncDataImmediately") or has_kk("DzSyncData")
        has_rx = (
            has_kk("DzTriggerRegisterSyncData")
            and has_kk("DzGetTriggerSyncData")
            and has_kk("DzGetTriggerSyncPlayer")
        )
        return bool(has_tx and has_rx)

    def register_key(
        self,
        key: str,
        on_dispatch: Callable[[Any, str, Any], bool],
    ) -> Any:
        if not self.is_available() or cj is None:
            return None
        dz_trig = cj.CreateTrigger()

        def _on_dz_sync() -> None:
            sender = _invoke_japi(kk_call, "DzGetTriggerSyncPlayer")
            if sender is _UNSUPPORTED:
                sender = None
            raw_data = _invoke_japi(kk_call, "DzGetTriggerSyncData")
            if raw_data is _UNSUPPORTED:
                raw_data = ""
            on_dispatch(sender, key, raw_data)

        cj.TriggerAddAction(dz_trig, _on_dz_sync)
        rc = _invoke_japi(kk_call, "DzTriggerRegisterSyncData", dz_trig, key, False)
        if rc is _UNSUPPORTED:
            _destroy_trigger_safe(dz_trig)
            self._probe_rejected = True
            return None
        return dz_trig

    def send_text(
        self,
        key: str,
        raw_text: str,
        priority: int = SYNC_PRIO_NORMAL,
    ) -> Any:
        _ = priority
        byte_len = len(raw_text.encode("utf-8"))
        if byte_len > self.max_payload_bytes:
            log_warn(
                f"[Sync][KK-Dz] 拒绝发送超长载荷（单包 UTF-8 硬上限 {self.max_payload_bytes}B）: "
                f"key='{key}', bytes={byte_len}"
            )
            return False

        for api_name in ("DzSyncDataImmediately", "DzSyncData"):
            if not has_kk(api_name):
                continue
            res = _invoke_japi(kk_call, api_name, key, raw_text)
            if res is _UNSUPPORTED:
                continue
            if _is_send_failure(res):
                log_error(f"[Sync][KK-Dz] 底层发送失败({api_name}): key='{key}', rc={res!r}")
                return False
            return True
        self._probe_rejected = True
        return _UNSUPPORTED

    def flush(self) -> int:
        return 0


class SyncChannel:
    """按 key 路由的异步->同步消息通道（双平台后端 + 联机 Fail-Closed + 确定性防刷）。"""

    def __init__(
        self,
        *,
        max_payload_bytes: int = 4096,
        rate_limit_window_ms: int = 1000,
        rate_limit_max_calls: int = 20,
        strict_registered_keys: bool = True,
        allow_singleplayer_loopback: bool = False,
    ) -> None:
        self._handlers: dict[str, list[Callable[[Any, Any], None]]] = {}
        self._registered_keys: set[str] = set()
        self._mmr_triggers: dict[str, Any] = {}
        self._dz_triggers: dict[str, Any] = {}
        self._triggers: dict[str, Any] = {}
        self._rate_buckets: dict[tuple[int, str], deque[int]] = {}
        self.recent_trace: deque[str] = deque(maxlen=16)

        self.offline_loopback: bool = True
        self.allow_singleplayer_loopback: bool = bool(allow_singleplayer_loopback)

        self.max_payload_bytes: int = max_payload_bytes
        self.rate_limit_window_ms: int = rate_limit_window_ms
        self.rate_limit_max_calls: int = rate_limit_max_calls
        self.strict_registered_keys: bool = strict_registered_keys

        self._mmr_adapter = Mmr0x6BSyncAdapter()
        self._kk_adapter = KkDzSyncAdapter()

        self._default_config = (
            self.max_payload_bytes,
            self.rate_limit_window_ms,
            self.rate_limit_max_calls,
            self.strict_registered_keys,
            self.allow_singleplayer_loopback,
        )

    def _can_use_loopback_in_war3(self) -> bool:
        """在 War3 实机中仅当显式授权且确认为单人局时允许回环，多人或未知人数一律 Fail-Closed。"""
        if not self.offline_loopback or not self.allow_singleplayer_loopback:
            return False
        human_count = _detect_war3_human_player_count()
        return human_count == 1

    @property
    def transport_name(self) -> str:
        """返回当前激活的同步传输后端名称。"""
        if in_war3():
            if self._mmr_adapter.is_available():
                return self._mmr_adapter.name
            if self._kk_adapter.is_available():
                return self._kk_adapter.name
            if self._can_use_loopback_in_war3():
                return "offline_loopback"
            return "none"
        return "offline_loopback" if self.offline_loopback else "none"

    def _ensure_key_registered(self, key: str) -> None:
        if key in self._registered_keys:
            return
        self._registered_keys.add(key)
        if not in_war3():
            return

        # 1. 优先挂载自研引擎原生 0x6B 接收器（standalone_127a / mmr_engine.dll）
        if self._mmr_adapter.is_available():
            trig = self._mmr_adapter.register_key(key, self.dispatch_raw)
            if trig is not None:
                self._mmr_triggers[key] = trig
                return

        # 2. 次优挂载 KK 平台 DzTriggerRegisterSyncData 接收器（kk_platform 零 PE 合规包）
        if self._kk_adapter.is_available():
            dz_trig = self._kk_adapter.register_key(key, self.dispatch_raw)
            if dz_trig is not None:
                self._dz_triggers[key] = dz_trig
                return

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
        if bucket and now < bucket[-1]:
            bucket.clear()
        cutoff = now - self.rate_limit_window_ms
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.rate_limit_max_calls:
            return False
        bucket.append(now)
        return True

    def _send_wire(
        self,
        key: str,
        raw: str,
        *,
        priority: int = SYNC_PRIO_NORMAL,
        local_player: Any = None,
        prefer_bytes_api: bool = False,
    ) -> bool:
        byte_len = len(raw.encode("utf-8"))
        if self.max_payload_bytes > 0 and byte_len > self.max_payload_bytes:
            log_warn(f"[Sync] 拒绝发送超长载荷: key='{key}', bytes={byte_len}, limit={self.max_payload_bytes}")
            return False
        if byte_len > MMR_0X6B_MAX_PAYLOAD_BYTES:
            log_warn(
                f"[Sync] 拒绝发送超长载荷（全局硬上限 {MMR_0X6B_MAX_PAYLOAD_BYTES}B）: "
                f"key='{key}', bytes={byte_len}"
            )
            return False

        prio = _clamp_priority(priority)
        self.recent_trace.append(f"SEND@{game_clock_ms()}ms p={prio} key={key} len={byte_len} data={raw[:60]}")

        if in_war3():
            if self._mmr_adapter.is_available():
                res = self._mmr_adapter.send_text(
                    key, raw, priority=prio, prefer_bytes_api=prefer_bytes_api
                )
                if res is not _UNSUPPORTED:
                    return bool(res)

            if self._kk_adapter.is_available():
                res = self._kk_adapter.send_text(key, raw, priority=prio)
                if res is not _UNSUPPORTED:
                    return bool(res)

            if self._can_use_loopback_in_war3():
                return self.dispatch_raw(local_player, key, raw)

            human_count = _detect_war3_human_player_count()
            log_error(
                f"[Sync] Fail-Closed: War3 环境缺少可用同步后端（players={human_count}），"
                f"拒绝跌入 offline_loopback 以防联机不同步: key='{key}'"
            )
            return False

        if self.offline_loopback:
            return self.dispatch_raw(local_player, key, raw)
        return False

    def send(
        self,
        key: str,
        payload: Any,
        *,
        local_player: Any = None,
        priority: int = SYNC_PRIO_NORMAL,
    ) -> bool:
        """发送同步数据（自动 JSON 序列化；支持 bytes 直转安全 Base64 帧）。"""
        if isinstance(payload, (bytes, bytearray, memoryview)):
            return self.send_bytes(key, bytes(payload), priority=priority, local_player=local_player)
        if self.strict_registered_keys and key not in self._registered_keys:
            log_warn(f"[Sync] unregistered sync key rejected: {key!r}")
            return False
        if isinstance(payload, str):
            raw = payload
        else:
            try:
                raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
            except (TypeError, ValueError, OverflowError):
                log_warn(f"[Sync] unserializable payload rejected: key={key!r}")
                return False
        return self._send_wire(
            key,
            raw,
            priority=priority,
            local_player=local_player,
            prefer_bytes_api=False,
        )

    def send_bytes(
        self,
        key: str,
        raw_bytes: Union[bytes, bytearray, memoryview],
        priority: int = SYNC_PRIO_HIGH,
        *,
        local_player: Any = None,
    ) -> bool:
        """发送任意原始字节载荷（零 \\0 截断，经安全 ASCII Base64 帧跨双平台无损投递）。"""
        if self.strict_registered_keys and key not in self._registered_keys:
            log_warn(f"[Sync] unregistered sync key rejected: {key!r}")
            return False
        if not isinstance(raw_bytes, (bytes, bytearray, memoryview)):
            log_warn(f"[Sync] send_bytes requires bytes-like payload: key={key!r}")
            return False
        encoded = _B64_WIRE_PREFIX + base64.b64encode(bytes(raw_bytes)).decode("ascii")
        return self._send_wire(
            key,
            encoded,
            priority=priority,
            local_player=local_player,
            prefer_bytes_api=True,
        )

    def send_high(self, key: str, payload: Any, *, local_player: Any = None) -> bool:
        """以最高优先级（prio=0 HIGH）发送战斗/操控同步载荷。"""
        if isinstance(payload, (bytes, bytearray, memoryview)):
            return self.send_bytes(key, bytes(payload), priority=SYNC_PRIO_HIGH, local_player=local_player)
        return self.send(key, payload, local_player=local_player, priority=SYNC_PRIO_HIGH)

    def flush(self) -> int:
        """冲刷底层同步队列（0x6B 后端下调用 MMR_SyncFlush，其余后端返回 0）。"""
        if in_war3() and self._mmr_adapter.is_available():
            return self._mmr_adapter.flush()
        return 0

    def dispatch_raw(self, sender_player: Any, key: str, raw_data: Union[str, bytes, bytearray, memoryview]) -> bool:
        """校验长度/白名单/限流后，解析载荷并分发给处理器及全局事件总线。"""
        if self.strict_registered_keys and key not in self._registered_keys:
            log_warn(f"[Sync] unregistered sync key ignored: {key!r}")
            return False

        decoded: Any
        trace_preview: str
        if isinstance(raw_data, (bytes, bytearray, memoryview)):
            raw_b = bytes(raw_data)
            byte_len = len(raw_b)
            if (self.max_payload_bytes > 0 and byte_len > self.max_payload_bytes) or byte_len > MMR_0X6B_MAX_PAYLOAD_BYTES:
                log_warn(f"[Sync] 丢弃超长同步包: key='{key}', bytes={byte_len}")
                return False
            if not self._check_rate_limit(sender_player, key):
                log_warn(f"[Sync] 触发同步限流，已丢弃刷屏包: key='{key}'")
                return False
            prefix_b = _B64_WIRE_PREFIX.encode("ascii")
            if raw_b.startswith(prefix_b):
                try:
                    decoded = base64.b64decode(raw_b[len(prefix_b):], validate=True)
                except Exception:
                    decoded = raw_b
            else:
                decoded = raw_b
            trace_preview = f"<bytes:{len(raw_b)}>"
        elif isinstance(raw_data, str):
            byte_len = len(raw_data.encode("utf-8"))
            if (self.max_payload_bytes > 0 and byte_len > self.max_payload_bytes) or byte_len > MMR_0X6B_MAX_PAYLOAD_BYTES:
                log_warn(f"[Sync] 丢弃超长同步包: key='{key}', bytes={byte_len}")
                return False
            if not self._check_rate_limit(sender_player, key):
                log_warn(f"[Sync] 触发同步限流，已丢弃刷屏包: key='{key}'")
                return False
            if raw_data.startswith(_B64_WIRE_PREFIX):
                try:
                    decoded = base64.b64decode(raw_data[len(_B64_WIRE_PREFIX):].encode("ascii"), validate=True)
                except Exception:
                    decoded = raw_data
            else:
                decoded = raw_data
                if raw_data and raw_data[0] in (
                    "{", "[", '"', "-", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "t", "f", "n"
                ):
                    try:
                        decoded = json.loads(raw_data)
                    except Exception:
                        decoded = raw_data
            trace_preview = raw_data[:60]
        else:
            return False

        self.recent_trace.append(
            f"RECV@{game_clock_ms()}ms p={resolve_handle_id(sender_player)} key={key} data={trace_preview}"
        )
        bus.emit(Events.SYNC_DATA, sender_player, key, decoded)
        for fn in tuple(self._handlers.get(key, ())):
            try:
                fn(sender_player, decoded)
            except Exception:
                log_error(f"[Sync] 处理同步键 '{key}' 回调异常:\n{traceback.format_exc()}")
        return True

    def reset_rate_limit(self) -> None:
        """仅清空限流滑动窗口（保留已注册同步处理器，供跨局复位使用）。"""
        self._rate_buckets.clear()

    def clear(self) -> None:
        """清空所有同步处理器、底层触发器与限流窗口（用于测试重置）。"""
        for trig in (
            *tuple(self._mmr_triggers.values()),
            *tuple(self._dz_triggers.values()),
            *tuple(self._triggers.values()),
        ):
            _destroy_trigger_safe(trig)
        self._handlers.clear()
        self._registered_keys.clear()
        self._mmr_triggers.clear()
        self._dz_triggers.clear()
        self._triggers.clear()
        self._rate_buckets.clear()
        self.recent_trace.clear()
        self._mmr_adapter.reset_probe()
        self._kk_adapter.reset_probe()
        self.offline_loopback = True
        (
            self.max_payload_bytes,
            self.rate_limit_window_ms,
            self.rate_limit_max_calls,
            self.strict_registered_keys,
            self.allow_singleplayer_loopback,
        ) = self._default_config

    def reset_for_test(self) -> None:
        self.clear()


sync = SyncChannel()

__all__ = [
    "KK_DZ_MAX_PAYLOAD_BYTES",
    "KkDzSyncAdapter",
    "MMR_0X6B_MAX_PAYLOAD_BYTES",
    "Mmr0x6BSyncAdapter",
    "SYNC_PRIO_HIGH",
    "SYNC_PRIO_LOW",
    "SYNC_PRIO_NORMAL",
    "SyncChannel",
    "resolve_sync_player_slot",
    "sync",
]
