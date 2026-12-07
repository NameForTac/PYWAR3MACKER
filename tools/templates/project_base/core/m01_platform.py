"""平台与引擎适配层（底层基座 1/5）。

职责：
1. 统一探测当前运行环境（魔兽引擎 / MHAPI / KKAPI / 离线测试）。
2. 安全调用 KKAPI（本地 YDWE 无 kkapi.dll 时自动平滑降级，仅告警一次，不崩溃）。
3. 联机同步随机数（魔兽内强制走 cj.GetRandomInt / GetRandomReal，杜绝联机不同步）。
4. 底层引擎常量一键解锁（移速上限、视野上限、字节码上限、BLP 尺寸限制）。
5. 统一日志输出（控制台 + 可选 KK 平台日志）。
"""

from __future__ import annotations

import random as _py_random
import traceback
from typing import Any, Callable, Optional, Sequence, TypeVar

try:
    from jass import common as cj
except Exception:  # pragma: no cover - 离线单元测试环境
    cj = None  # type: ignore

try:
    from jass import japi
except Exception:  # pragma: no cover - 离线单元测试环境
    japi = None  # type: ignore

try:
    from jass import ai as jass_ai
except Exception:  # pragma: no cover - 离线单元测试环境
    jass_ai = None  # type: ignore

T = TypeVar("T")

_WARNED_MISSING_APIS: set[str] = set()
_OFFLINE_RNG = _py_random.Random(2026)


def in_war3() -> bool:
    """当前是否运行在魔兽3内置 Python 环境中。"""
    return cj is not None and hasattr(cj, "GetRandomInt")


def has_mh(func_name: str = "MHGame_GetPluginVersion") -> bool:
    """检测 MemoryHack (MHAPI) 是否可用。"""
    return japi is not None and callable(getattr(japi, func_name, None))


def has_kk(func_name: str = "DzGetFPS") -> bool:
    """检测 KKAPI 是否可用（本地 YDWE 默认无 kkapi.dll，KK 平台有）。"""
    return japi is not None and callable(getattr(japi, func_name, None))


def japi_call(
    func_name: str,
    *args: Any,
    default: Any = None,
    warn_once: bool = True,
) -> Any:
    """安全调用 jass.japi 中的 MHAPI 或 KKAPI 函数。

    本地调试若缺少 KKAPI 函数，不会抛出 AttributeError，而是返回 default 并仅告警一次。
    """
    fn = getattr(japi, func_name, None) if japi is not None else None
    if not callable(fn):
        if warn_once and func_name not in _WARNED_MISSING_APIS:
            _WARNED_MISSING_APIS.add(func_name)
            log_warn(f"[PlatformAPI] 接口不可用（已降级返回 {default!r}）: japi.{func_name}")
        return default
    try:
        return fn(*args)
    except Exception:
        log_error(f"[PlatformAPI] 调用 japi.{func_name} 异常:\n{traceback.format_exc()}")
        return default


def kk_call(func_name: str, *args: Any, default: Any = None) -> Any:
    """KKAPI 安全调用语义别名。"""
    return japi_call(func_name, *args, default=default, warn_once=True)


def mh_call(func_name: str, *args: Any, default: Any = None) -> Any:
    """MHAPI 安全调用语义别名。"""
    return japi_call(func_name, *args, default=default, warn_once=True)


# ---------------------------------------------------------------------------
# 联机同步随机数（同步逻辑严禁直接使用 Python random）
# ---------------------------------------------------------------------------

def set_offline_seed(seed: int) -> None:
    """仅用于离线单元测试固定随机序列。"""
    _OFFLINE_RNG.seed(seed)


def rand_int(low: int, high: int) -> int:
    """联机同步随机整数，闭区间 [low, high]。"""
    low_i, high_i = int(low), int(high)
    if low_i >= high_i:
        return low_i
    if in_war3():
        return int(cj.GetRandomInt(low_i, high_i))
    return _OFFLINE_RNG.randint(low_i, high_i)


def rand_float(low: float = 0.0, high: float = 1.0) -> float:
    """联机同步随机实数，区间 [low, high]。"""
    low_f, high_f = float(low), float(high)
    if low_f >= high_f:
        return low_f
    if in_war3():
        return float(cj.GetRandomReal(low_f, high_f))
    return _OFFLINE_RNG.uniform(low_f, high_f)


def rand_chance(probability: float) -> bool:
    """按概率判定是否命中（probability 取值 0.0 ~ 1.0）。"""
    if probability <= 0.0:
        return False
    if probability >= 1.0:
        return True
    return rand_float(0.0, 1.0) < probability


def rand_choice(seq: Sequence[T]) -> T:
    """从非空序列中联机同步随机抽取一个元素。"""
    if not seq:
        raise ValueError("rand_choice 不支持空序列")
    idx = rand_int(0, len(seq) - 1)
    return seq[idx]


def rand_weighted(items: Sequence[T], weights: Sequence[float]) -> T:
    """按权重联机同步随机抽取一个元素。"""
    if not items or len(items) != len(weights):
        raise ValueError("rand_weighted 的 items 与 weights 必须非空且等长")
    total = sum(max(0.0, float(w)) for w in weights)
    if total <= 0.0:
        return rand_choice(items)
    roll = rand_float(0.0, total)
    acc = 0.0
    for item, w in zip(items, weights):
        acc += max(0.0, float(w))
        if roll <= acc:
            return item
    return items[-1]


# ---------------------------------------------------------------------------
# 底层引擎常量解锁
# ---------------------------------------------------------------------------

def unlock_engine_limits(
    *,
    max_move_speed: Optional[float] = None,
    max_sight: Optional[float] = None,
    op_limit: Optional[int] = None,
    disable_auto_pause: bool = False,
    unlock_blp_limit: bool = False,
    unlock_kk_op_limit: bool = False,
) -> dict[str, bool]:
    """按需解锁魔兽引擎底层上限，返回各项是否生效。"""
    applied: dict[str, bool] = {}

    if max_move_speed is not None:
        ok = has_mh("MHConst_SetMaxMoveSpeed")
        if ok:
            mh_call("MHConst_SetMaxMoveSpeed", float(max_move_speed))
        applied["max_move_speed"] = ok

    if max_sight is not None:
        ok = has_mh("MHConst_SetMaxSight")
        if ok:
            mh_call("MHConst_SetMaxSight", float(max_sight))
        applied["max_sight"] = ok

    if op_limit is not None:
        ok = has_mh("MHConst_SetOPLimit")
        if ok:
            mh_call("MHConst_SetOPLimit", int(op_limit))
        applied["op_limit"] = ok

    if disable_auto_pause:
        ok = has_mh("MHGame_DisablePause")
        if ok:
            mh_call("MHGame_DisablePause", True)
        applied["disable_auto_pause"] = ok

    if unlock_blp_limit:
        ok = has_kk("DzUnlockBlpSizeLimit")
        if ok:
            kk_call("DzUnlockBlpSizeLimit", True)
        applied["unlock_blp_limit"] = ok

    if unlock_kk_op_limit:
        ok = has_kk("DzUnlockOpCodeLimit")
        if ok:
            kk_call("DzUnlockOpCodeLimit", True)
        applied["unlock_kk_op_limit"] = ok

    return applied


# ---------------------------------------------------------------------------
# 统一日志（支持 DEBUG / INFO / WARN / ERROR / SILENT 分级，默认 INFO 静默调试刷屏）
# ---------------------------------------------------------------------------

LOG_LEVEL_DEBUG = 10
LOG_LEVEL_INFO = 20
LOG_LEVEL_WARN = 30
LOG_LEVEL_ERROR = 40
LOG_LEVEL_SILENT = 50

_LOG_LEVEL_MAP: Dict[str, int] = {
    "DEBUG": LOG_LEVEL_DEBUG,
    "INFO": LOG_LEVEL_INFO,
    "WARN": LOG_LEVEL_WARN,
    "WARNING": LOG_LEVEL_WARN,
    "ERROR": LOG_LEVEL_ERROR,
    "SILENT": LOG_LEVEL_SILENT,
    "OFF": LOG_LEVEL_SILENT,
}

_LOG_LEVEL: int = LOG_LEVEL_INFO
_LOG_SINK: Optional[Callable[[str, str], None]] = None


def set_log_level(level: int | str) -> int:
    """设置全局日志输出门槛（默认 INFO；传 'DEBUG' 或 LOG_LEVEL_DEBUG 开启详细调试日志）。"""
    global _LOG_LEVEL
    if isinstance(level, str):
        _LOG_LEVEL = _LOG_LEVEL_MAP.get(level.strip().upper(), LOG_LEVEL_INFO)
    else:
        _LOG_LEVEL = int(level)
    return _LOG_LEVEL


def get_log_level() -> int:
    return _LOG_LEVEL


def is_debug_enabled() -> bool:
    return _LOG_LEVEL <= LOG_LEVEL_DEBUG


def set_log_sink(sink: Optional[Callable[[str, str], None]]) -> None:
    """设置自定义日志回调 sink(level, message)。"""
    global _LOG_SINK
    _LOG_SINK = sink


def _emit_log(level: str, msg: str, to_platform: bool = False) -> None:
    lvl_num = _LOG_LEVEL_MAP.get(level, LOG_LEVEL_INFO)
    if lvl_num < _LOG_LEVEL:
        return
    text = f"[{level}] {msg}"
    if _LOG_SINK is not None:
        _LOG_SINK(level, msg)
    else:
        print(text)
    if to_platform and has_kk("DzWriteLog"):
        kk_call("DzWriteLog", text)


def log_debug(msg: str, to_platform: bool = False) -> None:
    _emit_log("DEBUG", msg, to_platform=to_platform)


def log_info(msg: str, to_platform: bool = False) -> None:
    _emit_log("INFO", msg, to_platform=to_platform)


def log_warn(msg: str, to_platform: bool = False) -> None:
    _emit_log("WARN", msg, to_platform=to_platform)


def log_error(msg: str, to_platform: bool = True) -> None:
    _emit_log("ERROR", msg, to_platform=to_platform)
