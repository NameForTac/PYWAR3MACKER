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

    # 阶段 1：初始化底层基座（m01_platform -> m08_game）
    runtime.init(
        async_engine=async_engine if drive_async_engine else None,
        drive_ac_timer_by_tick=True,
        tick_step_ms=5,
        install_object_cleanup=True,
        max_move_speed=max_move_speed,
        max_sight=max_sight,
        op_limit=op_limit,
        disable_auto_pause=disable_auto_pause,
        unlock_blp_limit=unlock_blp_limit,
    )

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


def reset_for_test() -> None:
    """仅供离线单元测试重置引导状态。"""
    global _BOOTSTRAPPED
    _BOOTSTRAPPED = False
