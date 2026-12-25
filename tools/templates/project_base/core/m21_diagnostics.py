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

            # 读取同步 RNG 当前内部状态指纹（绝不推进随机序列！实机叠加 mmr_sync_diag 原生哈希防假绿）
            rng_state = _OFFLINE_RNG.getstate()
            rng_words = rng_state[1] if isinstance(rng_state, tuple) and len(rng_state) > 1 else ()
            rng_parts = [int(rng_words[0]) if rng_words else 0, int(rng_words[-1]) if rng_words else 0]
            try:
                from utils.sync_diag_client import SyncDiagClient

                if getattr(self, "_native_sync_diag", None) is None:
                    self._native_sync_diag = SyncDiagClient()
                sd = self._native_sync_diag
                if sd is not None and sd.is_native:
                    st = sd.get_stats()
                    lh = int(st.get("last_combined_hash64", 0) or 0)
                    rng_parts.extend([lh & 0xFFFFFFFF, (lh >> 32) & 0xFFFFFFFF])
            except Exception:
                pass
            rng_hash = _fnv1a_32(rng_parts)

            u_hash = _fnv1a_32(unit_parts)
            h_hash = _fnv1a_32(hero_parts)
            total = _fnv1a_32([t_ms, u_hash, h_hash, rng_hash])
            return {"t": t_ms, "all": total, "u": u_hash, "h": h_hash, "r": rng_hash, "n": len(units)}
        finally:
            if _prof_t0:
                profiler.record("desync.snapshot", (time.perf_counter() - _prof_t0) * 1000.0)

    def start(self, interval_ms: int = 1000) -> None:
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


class EngineHealthMonitor:
    """引擎健康体检器：采集内存/显存/对象/定时器/事件/句柄指标、健康评级与一键深度释放。"""

    def __init__(self) -> None:
        self._baseline_priv_mb: Optional[float] = None
        self._last_cleanup_summary: str = ""
        self._cleanup_count: int = 0

    @staticmethod
    def _read_process_mem_mb() -> Tuple[float, float]:
        """读取当前进程 (private_mb, working_set_mb)，离线/实机通用。"""
        try:
            import ctypes
            from ctypes import wintypes

            class _PMC_EX(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                    ("PrivateUsage", ctypes.c_size_t),
                ]

            pmc = _PMC_EX()
            pmc.cb = ctypes.sizeof(_PMC_EX)
            psapi = ctypes.WinDLL("psapi.dll")
            k32 = ctypes.WinDLL("kernel32.dll")
            k32.GetCurrentProcess.argtypes = []
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            hproc = k32.GetCurrentProcess()
            if psapi.GetProcessMemoryInfo(hproc, ctypes.byref(pmc), pmc.cb):
                return (pmc.PrivateUsage / (1024.0 * 1024.0), pmc.WorkingSetSize / (1024.0 * 1024.0))
        except Exception:
            pass
        return (0.0, 0.0)

    def collect(self) -> Dict[str, Any]:
        """采集完整健康体检快照（零副作用、低开销）。"""
        import gc

        st: Dict[str, Any] = {}
        backend_name = "Offline"
        try:
            from ui.u14_imgui_bridge import imgui_overlay

            if imgui_overlay.is_loaded:
                st = imgui_overlay.get_perf_stats() or {}
                backend_name = imgui_overlay.backend_name
        except Exception:
            pass

        priv_mb = float(st.get("private_kb", 0) or 0) / 1024.0
        ws_mb = float(st.get("working_set_kb", 0) or 0) / 1024.0
        if priv_mb <= 0.0:
            priv_mb, ws_mb = self._read_process_mem_mb()
        if self._baseline_priv_mb is None and priv_mb > 0.0:
            self._baseline_priv_mb = priv_mb
        delta_mb = (priv_mb - self._baseline_priv_mb) if (self._baseline_priv_mb is not None and priv_mb > 0.0) else 0.0

        # 托管对象 / 定时器 / 事件总线 / DzFrame / War3 句柄统计
        obj_total = 0
        unit_alive = 0
        try:
            from core.m12_unit import Unit

            obj_total = len(getattr(ObjectManager, "_instances", {}))
            unit_alive = sum(
                1 for u in ObjectManager.all_of(Unit)
                if not getattr(u, "is_destroyed", False) and not getattr(u, "_in_pool", False)
            )
        except Exception:
            pass

        timer_count = 0
        try:
            from core import m05_timer

            timer_count = int(m05_timer.timer_size())
        except Exception:
            pass

        bus_subs = 0
        try:
            listeners = getattr(bus, "events", None)
            if isinstance(listeners, dict):
                bus_subs = sum(len(v) for v in listeners.values())
        except Exception:
            pass

        dz_widgets = 0
        try:
            from ui.u04_widget import Widget

            dz_widgets = int(Widget.alive_count())
        except Exception:
            pass

        w3_handle_max = 0
        try:
            from core.m01_platform import in_war3, japi

            if in_war3() and japi is not None and callable(getattr(japi, "MHDebug_GetHandleMaxCount", None)):
                w3_handle_max = int(japi.MHDebug_GetHandleMaxCount() or 0)
        except Exception:
            pass

        tex_hits = int(st.get("tex_hits", 0) or 0)
        tex_misses = int(st.get("tex_misses", 0) or 0)
        hit_rate = (tex_hits * 100.0 / max(1, tex_hits + tex_misses)) if (tex_hits + tex_misses) > 0 else 100.0
        tex_vram_mb = float(st.get("tex_vram_kb", 0) or 0) / 1024.0
        mdx_vram_mb = float(st.get("mdx_vram_kb", 0) or 0) / 1024.0
        gc_gen = gc.get_count()
        fps = float(st.get("fps", 0.0) or 0.0)
        render_us = float(st.get("render_us", 0.0) or 0.0)

        # 综合健康评级与异常提示
        warnings: List[str] = []
        score = 100
        if priv_mb >= 1200.0:
            warnings.append(f"进程私有内存过高({priv_mb:.0f}MB)")
            score -= 35
        elif priv_mb >= 800.0:
            warnings.append(f"进程私有内存偏高({priv_mb:.0f}MB)")
            score -= 15
        if delta_mb >= 200.0:
            warnings.append(f"内存较基线持续上涨(+{delta_mb:.0f}MB)")
            score -= 20
        if tex_vram_mb >= 48.0:
            warnings.append(f"纹理显存接近上限({tex_vram_mb:.1f}/64MB)")
            score -= 10
        if dz_widgets > 0 and backend_name in ("DX9", "OpenGL2"):
            warnings.append(f"残留旧DzFrame控件({dz_widgets}个)")
            score -= 10
        if timer_count > 120:
            warnings.append(f"活跃定时器偏多({timer_count}个)")
            score -= 15
        if fps > 1.0 and fps < 30.0:
            warnings.append(f"帧率偏低({fps:.0f}FPS)")
            score -= 15

        score = max(0, min(100, score))
        if score >= 85:
            grade, grade_color = "优秀", "#44EE88"
        elif score >= 60:
            grade, grade_color = "注意", "#FFCC33"
        else:
            grade, grade_color = "预警", "#FF5555"

        return {
            "score": score,
            "grade": grade,
            "grade_color": grade_color,
            "warnings": warnings,
            "backend": backend_name,
            "fps": fps,
            "render_us": render_us,
            "parse_us": float(st.get("parse_us", 0.0) or 0.0),
            "private_mb": round(priv_mb, 2),
            "working_set_mb": round(ws_mb, 2),
            "delta_mb": round(delta_mb, 2),
            "tex_count": int(st.get("tex_count", 0) or 0),
            "tex_vram_mb": round(tex_vram_mb, 2),
            "tex_hit_rate": round(hit_rate, 1),
            "tex_errors": int(st.get("tex_errors", 0) or 0),
            "tex_in_flight": int(st.get("tex_in_flight", 0) or 0),
            "mdx_models": int(st.get("mdx_models", 0) or 0),
            "mdx_slots": int(st.get("mdx_slots", 0) or 0),
            "mdx_vram_mb": round(mdx_vram_mb, 2),
            "vtx_count": int(st.get("vtx_count", 0) or 0),
            "window_count": int(st.get("window_count", 0) or 0),
            "anim_count": int(st.get("anim_count", 0) or 0),
            "obj_total": obj_total,
            "unit_alive": unit_alive,
            "timer_count": timer_count,
            "bus_subs": bus_subs,
            "dz_widgets": dz_widgets,
            "w3_handle_max": w3_handle_max,
            "gc_counts": gc_gen,
            "last_cleanup": self._last_cleanup_summary,
            "cleanup_count": self._cleanup_count,
        }

    def run_cleanup(self, *, clear_gpu: bool = True, trim_working_set: bool = True) -> Dict[str, Any]:
        """执行一键深度清理：释放 GPU 纹理/MDX 缓存 + Python 全代 GC + 收缩物理工作集。"""
        import gc

        before_priv, before_ws = self._read_process_mem_mb()
        if clear_gpu:
            try:
                from ui.u14_imgui_bridge import imgui_overlay

                if imgui_overlay.is_loaded:
                    imgui_overlay.clear_textures()
            except Exception:
                pass
        collected = int(gc.collect())
        if trim_working_set:
            try:
                import ctypes

                k32 = ctypes.WinDLL("kernel32.dll")
                k32.SetProcessWorkingSetSize(k32.GetCurrentProcess(), ctypes.c_size_t(-1), ctypes.c_size_t(-1))
            except Exception:
                pass
        after_priv, after_ws = self._read_process_mem_mb()
        freed_ws = max(0.0, before_ws - after_ws)
        freed_priv = max(0.0, before_priv - after_priv)
        self._cleanup_count += 1
        self._last_cleanup_summary = f"GC回收 {collected} 对象 | 释放工作集 {freed_ws:.1f}MB (私有 -{freed_priv:.1f}MB)"
        log_info(f"[HealthCheck] 一键释放完成: {self._last_cleanup_summary}")
        return {
            "gc_collected": collected,
            "before_priv_mb": round(before_priv, 2),
            "after_priv_mb": round(after_priv, 2),
            "before_ws_mb": round(before_ws, 2),
            "after_ws_mb": round(after_ws, 2),
            "freed_ws_mb": round(freed_ws, 2),
            "summary": self._last_cleanup_summary,
        }

    def format_report(self) -> str:
        r = self.collect()
        lines = [
            f"========== 引擎健康体检报告 [{r['grade']} {r['score']}分] ==========",
            f"  后端: {r['backend']} | FPS: {r['fps']:.0f} | 渲染: {r['render_us']:.0f}us | 解析: {r['parse_us']:.0f}us",
            f"  内存: 私有 {r['private_mb']:.1f}MB (基线 {r['delta_mb']:+.1f}MB) | 工作集 {r['working_set_mb']:.1f}MB",
            f"  显存: 纹理 {r['tex_count']}/256 ({r['tex_vram_mb']:.2f}MB, 命中 {r['tex_hit_rate']:.1f}%, 队列 {r['tex_in_flight']}) | 3D MDX {r['mdx_models']}/24 模型 · {r['mdx_slots']}/4 RT ({r['mdx_vram_mb']:.2f}MB)",
            f"  对象: 托管 {r['obj_total']} (活体单位 {r['unit_alive']}) | 定时器 {r['timer_count']} | 事件订阅 {r['bus_subs']} | DzFrame {r['dz_widgets']} | War3句柄峰值 {r['w3_handle_max']}",
            f"  Python GC 分代: {r['gc_counts']}",
        ]
        if r["warnings"]:
            lines.append("  [告警] " + " ; ".join(r["warnings"]))
        if r["last_cleanup"]:
            lines.append("  [最近释放] " + r["last_cleanup"])
        return "\n".join(lines)


desync_probe = DesyncProbe()
profiler = TickProfiler()
health_monitor = EngineHealthMonitor()

__all__ = [
    "DESYNC_SYNC_KEY",
    "DesyncProbe",
    "EngineHealthMonitor",
    "TickProfiler",
    "desync_probe",
    "health_monitor",
    "profiler",
]
