# -*- coding: utf-8 -*-
"""
core/m21_diagnostics.py — 联机一致性探针（Desync Checksum）与帧耗时剖析器（Tick Profiler）

1. DesyncProbe (`desync_probe`):
   - 按固定逻辑周期对关键同步状态（逻辑时钟、存活托管单位数、英雄量化坐标/血蓝、同步随机种子状态）计算确定性 FNV-1a 32 位哈希；
   - 通过同步通道 `diag:chk` 广播本端哈希，实时比对同一时钟帧下各端哈希；
   - 一旦检测到任意客户端分叉，立即输出带时间戳与分项哈希（`units / heroes / rng`）的精确告警并触发 `diag:desync_detected` 事件。
2. TickProfiler (`profiler`):
   - 轻量级耗时统计器（上下文管理器 `profiler.measure(name)` + 装饰器 + 统计榜单 `format_report()`），
     便于局内 `-prof` 一眼定位掉帧热点。
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import time
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from core.m01_platform import log_error, log_info, log_warn
from core.m02_event import bus
from core.m03_game_object import resolve_handle_id
from core.m04_object_manager import ObjectManager
from core.m05_timer import FrameTimer, clock as logic_clock_ms, loop as timer_loop
from core.m07_sync import sync

DESYNC_SYNC_KEY = "diag:chk"


def _fnv1a_32(parts: List[int]) -> int:
    h = 0x811C9DC5
    for v in parts:
        x = int(v) & 0xFFFFFFFF
        h ^= x
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


class DesyncProbe:
    """联机状态一致性校验探针（轻量 Hash 比对，定位分叉时间与子系统）。"""

    def __init__(self) -> None:
        self._inited: bool = False
        self._running: bool = False
        self._timer: Optional[FrameTimer] = None
        self._buckets: Dict[int, Dict[int, Dict[str, int]]] = {}  # clock_ms -> player_id -> hashes
        self._desync_events: List[Dict[str, Any]] = []
        self._max_buckets: int = 16

    def init(self) -> None:
        if self._inited:
            return
        self._inited = True
        sync.on(DESYNC_SYNC_KEY, self._on_sync_checksum)

    def compute_snapshot(self) -> Dict[str, int]:
        """计算当前帧的确定性同步状态分项哈希（零副作用、零句柄分配）。"""
        _prof_t0 = time.perf_counter() if profiler.enabled else 0.0
        try:
            from core.m01_platform import _OFFLINE_RNG  # noqa: PLC2701
            from core.m12_unit import Unit
            from core.m13_hero import Hero

            t_ms = int(logic_clock_ms())
            unit_parts: List[int] = []
            hero_parts: List[int] = []

            units = [u for u in ObjectManager.all_of(Unit) if not getattr(u, "is_destroyed", False) and not getattr(u, "_in_pool", False)]
            units.sort(key=lambda u: int(getattr(u, "handle_id", 0)))
            unit_parts.append(len(units))
            for u in units:
                hid = int(getattr(u, "handle_id", 0))
                alive = 1 if (callable(getattr(u, "is_alive", None)) and u.is_alive()) else 0
                unit_parts.append(hid)
                unit_parts.append(alive)
                if isinstance(u, Hero):
                    hero_parts.extend(
                        [
                            hid,
                            int(round(float(getattr(u, "x", 0.0)))),
                            int(round(float(getattr(u, "y", 0.0)))),
                            int(round(float(getattr(u, "life", 0.0)))),
                            int(round(float(getattr(u, "mana", 0.0)))),
                        ]
                    )

            # 读取同步 RNG 当前内部状态指纹（绝不推进随机序列！）
            rng_state = _OFFLINE_RNG.getstate()
            rng_words = rng_state[1] if isinstance(rng_state, tuple) and len(rng_state) > 1 else ()
            rng_hash = _fnv1a_32([int(rng_words[0]) if rng_words else 0, int(rng_words[-1]) if rng_words else 0])

            u_hash = _fnv1a_32(unit_parts)
            h_hash = _fnv1a_32(hero_parts)
            total = _fnv1a_32([t_ms, u_hash, h_hash, rng_hash])
            return {"t": t_ms, "all": total, "u": u_hash, "h": h_hash, "r": rng_hash, "n": len(units)}
        finally:
            if _prof_t0:
                profiler.record("desync.snapshot", (time.perf_counter() - _prof_t0) * 1000.0)

    def start(self, interval_ms: int = 5000) -> None:
        self.init()
        if self._running:
            return
        self._running = True
        self._timer = timer_loop(max(500, int(interval_ms)), self._on_probe_tick)

    def stop(self) -> None:
        self._running = False
        if self._timer is not None:
            self._timer.remove()
            self._timer = None

    def probe_now(self, *, local_player: Any = None) -> Dict[str, int]:
        self.init()
        snap = self.compute_snapshot()
        sync.send(DESYNC_SYNC_KEY, snap, local_player=local_player)
        return snap

    def _on_probe_tick(self, _t: Any = None) -> None:
        self.probe_now()

    def _on_sync_checksum(self, sender: Any, payload: Any) -> None:
        if not isinstance(payload, dict) or "t" not in payload or "all" not in payload:
            return
        t_ms = int(payload["t"])
        pid = int(resolve_handle_id(sender))
        bucket = self._buckets.setdefault(t_ms, {})
        bucket[pid] = {
            "all": int(payload["all"]),
            "u": int(payload.get("u", 0)),
            "h": int(payload.get("h", 0)),
            "r": int(payload.get("r", 0)),
            "n": int(payload.get("n", 0)),
        }
        # 清理旧时间桶
        if len(self._buckets) > self._max_buckets:
            for old_t in sorted(self._buckets.keys())[:-self._max_buckets]:
                self._buckets.pop(old_t, None)

        # 比对同时间桶内所有已到达客户端的哈希
        if len(bucket) >= 2:
            all_vals = {entry["all"] for entry in bucket.values()}
            if len(all_vals) > 1:
                diff_parts = []
                for field, label in (("u", "单位表"), ("h", "英雄状态"), ("r", "同步随机")):
                    if len({entry[field] for entry in bucket.values()}) > 1:
                        diff_parts.append(label)
                report = {
                    "clock_ms": t_ms,
                    "diff_subsystems": diff_parts or ["综合哈希"],
                    "players": dict(bucket),
                }
                self._desync_events.append(report)
                log_error(
                    f"[DesyncProbe] 检测到联机分叉! t={t_ms}ms 分叉子系统={report['diff_subsystems']} "
                    f"详情={bucket}"
                )
                bus.emit("diag:desync_detected", report)

    @property
    def desync_events(self) -> List[Dict[str, Any]]:
        return list(self._desync_events)

    def clear(self) -> None:
        self._buckets.clear()
        self._desync_events.clear()


@dataclass
class _ProfStat:
    name: str
    count: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0

    @property
    def avg_ms(self) -> float:
        return (self.total_ms / self.count) if self.count > 0 else 0.0


class TickProfiler:
    """轻量性能剖析器（记录热点回调调用次数、平均耗时与峰值耗时）。"""

    def __init__(self) -> None:
        self._enabled: bool = True
        self._stats: Dict[str, _ProfStat] = {}

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)

    def record(self, name: str, elapsed_ms: float) -> None:
        if not self._enabled:
            return
        st = self._stats.get(name)
        if st is None:
            st = _ProfStat(name=name)
            self._stats[name] = st
        dt = max(0.0, float(elapsed_ms))
        st.count += 1
        st.total_ms += dt
        if dt > st.max_ms:
            st.max_ms = dt

    @contextmanager
    def measure(self, name: str) -> Iterator[None]:
        if not self._enabled:
            yield
            return
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.record(name, (time.perf_counter() - t0) * 1000.0)

    def wrap(self, name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
        def _wrapped(*args: Any, **kwargs: Any) -> Any:
            with self.measure(name):
                return fn(*args, **kwargs)

        return _wrapped

    def top(self, limit: int = 10, *, sort_by: str = "total") -> List[_ProfStat]:
        items = list(self._stats.values())
        if sort_by == "max":
            items.sort(key=lambda s: s.max_ms, reverse=True)
        elif sort_by == "avg":
            items.sort(key=lambda s: s.avg_ms, reverse=True)
        else:
            items.sort(key=lambda s: s.total_ms, reverse=True)
        return items[: max(1, int(limit))]

    def format_report(self, top_n: int = 8) -> str:
        rows = self.top(top_n)
        if not rows:
            return "[Profiler] 暂无采样数据"
        lines = ["|cffffcc00========== 性能剖析 Top 热点 ==========|r"]
        for s in rows:
            lines.append(
                f"  {s.name}: 次数={s.count} | 总计={s.total_ms:.2f}ms | 均值={s.avg_ms:.3f}ms | 峰值={s.max_ms:.3f}ms"
            )
        return "\n".join(lines)

    def reset(self) -> None:
        self._stats.clear()


desync_probe = DesyncProbe()
profiler = TickProfiler()

__all__ = ["DESYNC_SYNC_KEY", "DesyncProbe", "TickProfiler", "desync_probe", "profiler"]
