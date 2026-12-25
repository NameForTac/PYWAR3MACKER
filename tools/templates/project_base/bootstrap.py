"""项目统一启动引导器（按 6 阶段单向载入顺序启动）。

用法（在 war3map.py 或测试入口中调用）::

    import bootstrap
    bootstrap.start()
"""

from __future__ import annotations

from typing import Optional
import sys

from async_engine import engine as async_engine
from core.m01_platform import in_war3, log_info
from core.m02_event import Events, bus
from core.m08_game import runtime

_BOOTSTRAPPED: bool = False
_RESETTING: bool = False


def start(
    *,
    drive_async_engine: bool = True,
    max_move_speed: Optional[float] = 1000.0,
    max_sight: Optional[float] = None,
    op_limit: Optional[int] = None,
    disable_auto_pause: bool = True,
    unlock_blp_limit: bool = True,
) -> None:
    """按严格阶段顺序初始化全框架（幂等）。

    注意：若 war3map.py 已自行驱动 async_engine.tick()，请传 drive_async_engine=False 防止双 Tick。
    """
    global _BOOTSTRAPPED
    if _BOOTSTRAPPED:
        return
    _BOOTSTRAPPED = True

    # 阶段 0：启动协程引擎（仅当由 bootstrap 托管时）
    if drive_async_engine and not async_engine.running:
        async_engine.start()

    # 阶段 1：初始化底层基座（m01_platform -> m08_game），并在魔兽实机前置挂载 mmr_engine ImGui 覆盖层
    runtime.init(
        async_engine=async_engine if drive_async_engine else None,
        drive_ac_timer_by_tick=True,
        tick_step_ms=10,
        install_object_cleanup=True,
        max_move_speed=max_move_speed,
        max_sight=max_sight,
        op_limit=op_limit,
        disable_auto_pause=disable_auto_pause,
        unlock_blp_limit=unlock_blp_limit,
    )
    if in_war3():
        try:
            from ui.u14_imgui_bridge import imgui_overlay

            imgui_overlay.init()
        except Exception:
            pass

    # 阶段 2：预热静态配表数据
    import data

    for tbl in getattr(data, "TABLE_NAMES", ()):
        try:
            data.load_table(tbl)
        except Exception:
            pass

    # 阶段 3 & 4：魔兽环境下加载引擎内核、战斗内核、UI 框架与触发/玩法模块
    if in_war3():
        import core  # noqa: F401
        import combat  # noqa: F401
        import ui

        ui.init_ui()
        import trigger  # noqa: F401

    log_info("[Bootstrap] 全阶段引导完成，等待开局事件...")
    if not in_war3():
        bus.emit(Events.GAME_START)
    try:
        from utils import studio_bridge

        def _default_profiler() -> dict:
            out: dict = {}
            # 1. 优先尝试 Wave 2 单次无锁统一遥测导出 mmr_engine_get_telemetry_json（向后兼容 v0.3.0 回退）
            try:
                import ctypes
                import json as _json
                from core.m22_native_dll import load_resident_engine_dll

                eng = load_resident_engine_dll(calling_convention="cdecl")
                if eng is not None and hasattr(eng, "mmr_engine_get_telemetry_json"):
                    fn = eng.mmr_engine_get_telemetry_json
                    fn.argtypes = [ctypes.c_char_p, ctypes.c_int]
                    fn.restype = ctypes.c_int
                    buf = ctypes.create_string_buffer(2048)
                    n = int(fn(buf, len(buf)))
                    if 0 < n < len(buf):
                        parsed = _json.loads(buf.value.decode("utf-8"))
                        if isinstance(parsed, dict):
                            out.update(parsed)
            except Exception:
                pass

            # 2. ModernFX / D3D9 GPU 画像与帧时遥测（修正：不再将 decal_vertices 误作 draw_calls）
            try:
                fx = __import__("utils.modern_fx_client", fromlist=["get_client"])
                cli = fx.get_client()
                fs = cli.get_stats() or {}
                out.setdefault("draw_calls", int(fs.get("draw_calls", fs.get("frame_draw_calls", fs.get("decals", 0))) or 0))
                gp = cli.get_gpu_profile() or {}
                if gp:
                    out.setdefault("gpu_vendor", str(gp.get("vendor_name") or gp.get("vendor") or ""))
                    out.setdefault("depth_format", str(gp.get("selected_depth_format") or ""))
                    out.setdefault("takeover_mode", str(gp.get("takeover_mode_name") or gp.get("takeover_mode", "")))
                    out.setdefault("evict_managed_count", int(gp.get("evict_managed_count", 0) or 0))
                    if "gpu_pass_us_p50" in gp:
                        out.setdefault("gpu_pass_us_p50", float(gp.get("gpu_pass_us_p50", 0.0) or 0.0))
                    if "gpu_pass_us_p95" in gp:
                        out.setdefault("gpu_pass_us_p95", float(gp.get("gpu_pass_us_p95", 0.0) or 0.0))
            except Exception:
                pass

            # 3. 音频声部与流式 BGM 遥测
            try:
                aud_mod = __import__("utils.audio_client", fromlist=["AudioClient"])
                ac = aud_mod.AudioClient()
                ad = ac.get_diag() or {}
                out.setdefault("audio_voices", int(ad.get("active_voices", 0) or 0))
                if "streaming_bgm_resident_bytes" in ad:
                    out.setdefault("stream_bgm_kb", round(float(ad.get("streaming_bgm_resident_bytes", 0) or 0) / 1024.0, 1))
            except Exception:
                out.setdefault("audio_voices", 0)

            # 4. VA-Guard & High-2GB Python Arena 内存遥测
            try:
                va_mod = __import__("utils.va_guard_client", fromlist=["get_va_guard_client"])
                vc = va_mod.get_va_guard_client()
                vs = vc.get_stats() or {}
                pm = vc.get_py_mem_stats() or {}
                out.setdefault("va_guard_level", int(vs.get("pressure_level", 0) or 0))
                out.setdefault("va_guard_level_name", str(vs.get("level_name") or "NORMAL"))
                out.setdefault("is_laa", bool(vs.get("is_laa", False)))
                out.setdefault("low_2gb_free_mb", round(float(vs.get("low_2gb_free_bytes", 0) or 0) / (1024.0 * 1024.0), 1))
                out.setdefault("largest_low_free_mb", round(float(vs.get("largest_low_free_bytes", 0) or 0) / (1024.0 * 1024.0), 1))
                if "vault_active_bytes" in vs:
                    out.setdefault("va_vault_active_mb", round(float(vs.get("vault_active_bytes", 0) or 0) / (1024.0 * 1024.0), 2))
                out.setdefault("arena_installed", bool(pm.get("arena_installed", 0)))
                out.setdefault("arena_high2gb_count", int(pm.get("arena_high2gb_count", 0) or 0))
                out.setdefault("arena_active_mb", round(float(pm.get("arena_active_bytes", 0) or 0) / (1024.0 * 1024.0), 2))
                out.setdefault("arena_peak_mb", round(float(pm.get("arena_peak_bytes", 0) or 0) / (1024.0 * 1024.0), 2))
                out.setdefault("trim_exec_count", int(pm.get("trim_exec_count", 0) or 0))
            except Exception:
                pass

            # 5. SyncDiag FPU/渲染越界/无损 64-bit 校验和遥测
            try:
                sd_mod = __import__("utils.sync_diag_client", fromlist=["SyncDiagClient"])
                sd = sd_mod.SyncDiagClient()
                sx = sd.get_stats_ex() or {}
                out.setdefault("fpu_drift_count", int(sx.get("fpu_drift_count", 0) or 0))
                out.setdefault("render_mutation_violations", int(sx.get("render_mutation_violations", 0) or 0))
                lh = int(sx.get("last_combined_hash64", 0) or 0)
                if lh:
                    out.setdefault("sync_checksum_hex", f"0x{lh & 0xFFFFFFFFFFFFFFFF:016X}")
            except Exception:
                pass

            # 6. ImGui 覆盖层性能统计
            ib = sys.modules.get("ui.u14_imgui_bridge")
            if ib is not None and hasattr(getattr(ib, "imgui_overlay", None), "get_perf_stats"):
                try:
                    perf = getattr(ib, "imgui_overlay").get_perf_stats() or {}
                    if isinstance(perf, dict):
                        out.update({k: v for k, v in perf.items() if k not in out})
                except Exception:
                    pass
            return out

        studio_bridge.register_profiler_provider(_default_profiler)
    except Exception:
        pass


def reset_runtime() -> None:
    """退局级全框架幂等复位（防重入且每步异常隔离）：优雅停服 15679 桥、清空 UI/对象/定时器/事件与引导锁。"""
    global _BOOTSTRAPPED, _RESETTING
    import sys

    if _RESETTING:
        return
    _RESETTING = True
    try:
        # 1. 优雅关闭 15679 实时调试桥（若已加载）
        sb = sys.modules.get("utils.studio_bridge")
        if sb is not None and hasattr(sb, "shutdown"):
            try:
                sb.shutdown()
            except Exception:
                pass

        # 2. 清理 ImGui 覆盖层、布局缓存、UI 后端实例回调与 DzUI 图层根容器（若已加载）
        ib = sys.modules.get("ui.u14_imgui_bridge")
        if ib is not None and hasattr(ib, "imgui_overlay"):
            try:
                ib.imgui_overlay.shutdown()
            except Exception:
                pass
        ll = sys.modules.get("ui.u16_layout_loader")
        if ll is not None:
            for attr in ("_ACTIVE_VIEWS", "_WINDOW_BINDINGS", "_LIVE_PREVIEW_WINS"):
                try:
                    obj = getattr(ll, attr, None)
                    if hasattr(obj, "clear"):
                        obj.clear()
                except Exception:
                    pass
            try:
                if hasattr(ll, "_LIVE_ECHO_HOOKED"):
                    ll._LIVE_ECHO_HOOKED = False
            except Exception:
                pass
        u3 = sys.modules.get("ui.u03_backend")
        if u3 is not None:
            backend_inst = getattr(u3, "_ui_backend", None)
            for target in (backend_inst, u3):
                if target is None:
                    continue
                for attr in ("_kept_handlers", "_callbacks", "callbacks", "_event_triggers", "_registered_pairs"):
                    try:
                        obj = getattr(target, attr, None)
                        if hasattr(obj, "clear"):
                            obj.clear()
                    except Exception:
                        pass
        u4 = sys.modules.get("ui.u04_widget")
        if u4 is not None:
            ui_layer = getattr(u4, "UILayer", None)
            if ui_layer is not None and hasattr(ui_layer, "reset"):
                try:
                    ui_layer.reset()
                except Exception:
                    pass
        ui_mod = sys.modules.get("ui")
        if ui_mod is not None:
            ui_layer = getattr(ui_mod, "UILayer", None)
            if ui_layer is not None and hasattr(ui_layer, "reset"):
                try:
                    ui_layer.reset()
                except Exception:
                    pass
            if hasattr(ui_mod, "Widget"):
                try:
                    all_w = getattr(ui_mod.Widget, "_all_widgets", None)
                    if hasattr(all_w, "clear"):
                        all_w.clear()
                except Exception:
                    pass

        # 3. 复位核心基座、事件总线与异步引擎（分步隔离确保不中断）
        try:
            runtime.reset()
        except Exception:
            try:
                runtime.reset_for_test()
            except Exception:
                pass
            try:
                import core.m05_timer as _m05_timer

                _m05_timer.reset_for_test()
            except Exception:
                pass
        if hasattr(bus, "clear"):
            try:
                bus.clear()
            except Exception:
                pass
        for mod_name, attrs in (
            ("core.m07_sync", ("sync",)),
            ("core.m23_animator", ("animator_manager",)),
            ("core.m21_diagnostics", ("desync_probe", "profiler", "health_monitor", "gc_scheduler")),
            ("utils.modern_fx_client", ("_DEFAULT_CLIENT",)),
            ("utils.audio_client", ("_DEFAULT_AUDIO",)),
            ("utils.crowd_instancing_client", ("_DEFAULT_CROWD",)),
            ("utils.vfx_system_client", ("_DEFAULT_VFX",)),
        ):
            mod = sys.modules.get(mod_name)
            if mod is None:
                continue
            for attr in attrs:
                try:
                    obj = getattr(mod, attr, None)
                    if obj is None:
                        continue
                    stop_fn = getattr(obj, "stop", None)
                    if callable(stop_fn):
                        stop_fn()
                    fn = (
                        getattr(obj, "reset_match", None)
                        or getattr(obj, "reset", None)
                        or getattr(obj, "clear", None)
                    )
                    if callable(fn):
                        fn()
                except Exception:
                    pass
        if hasattr(async_engine, "reset"):
            try:
                async_engine.reset()
            except Exception:
                pass
        elif hasattr(async_engine, "shutdown"):
            try:
                async_engine.shutdown()
            except Exception:
                pass
        elif hasattr(async_engine, "stop"):
            try:
                async_engine.stop()
            except Exception:
                pass
    finally:
        _BOOTSTRAPPED = False
        _RESETTING = False


def reset_for_test() -> None:
    """仅供离线单元测试重置引导状态。"""
    global _BOOTSTRAPPED
    _BOOTSTRAPPED = False
