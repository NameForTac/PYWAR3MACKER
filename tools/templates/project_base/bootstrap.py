"""项目统一启动引导器（按 6 阶段单向载入顺序启动）。

用法（在 war3map.py 或测试入口中调用）::

    import bootstrap
    bootstrap.start()
"""

from __future__ import annotations

from typing import Optional

from async_engine import engine as async_engine
from core.m01_platform import in_war3, log_info
from core.m02_event import Events, bus
from core.m08_game import runtime

_BOOTSTRAPPED: bool = False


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


def reset_runtime() -> None:
    """退局级全框架幂等复位：优雅停服 15679 桥、清空 UI/对象/定时器/事件与引导锁。"""
    global _BOOTSTRAPPED
    import sys

    # 1. 优雅关闭 15679 实时调试桥（若已加载）
    sb = sys.modules.get("utils.studio_bridge")
    if sb is not None and hasattr(sb, "shutdown"):
        try:
            sb.shutdown()
        except Exception:
            pass

    # 2. 清理 ImGui 覆盖层与布局缓存（若已加载）
    ib = sys.modules.get("ui.u14_imgui_bridge")
    if ib is not None and hasattr(ib, "imgui_overlay"):
        try:
            ib.imgui_overlay.shutdown()
        except Exception:
            pass
    ll = sys.modules.get("ui.u16_layout_loader")
    if ll is not None:
        for attr in ("_ACTIVE_VIEWS", "_WINDOW_BINDINGS", "_LIVE_PREVIEW_WINS"):
            obj = getattr(ll, attr, None)
            if hasattr(obj, "clear"):
                obj.clear()
    u3 = sys.modules.get("ui.u03_backend")
    if u3 is not None:
        for attr in ("_kept_handlers", "_callbacks", "_event_triggers", "_registered_pairs"):
            obj = getattr(u3, attr, None)
            if hasattr(obj, "clear"):
                obj.clear()
    ui_mod = sys.modules.get("ui")
    if ui_mod is not None and hasattr(ui_mod, "Widget"):
        all_w = getattr(ui_mod.Widget, "_all_widgets", None)
        if hasattr(all_w, "clear"):
            all_w.clear()

    # 3. 复位核心基座、事件总线与异步引擎
    try:
        runtime.reset()
    except Exception:
        runtime.reset_for_test()
    if hasattr(bus, "clear"):
        try:
            bus.clear()
        except Exception:
            pass
    if hasattr(async_engine, "shutdown"):
        try:
            async_engine.shutdown()
        except Exception:
            pass
    elif hasattr(async_engine, "stop"):
        try:
            async_engine.stop()
        except Exception:
            pass
    _BOOTSTRAPPED = False


def reset_for_test() -> None:
    """仅供离线单元测试重置引导状态。"""
    global _BOOTSTRAPPED
    _BOOTSTRAPPED = False
