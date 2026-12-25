"""游戏生命周期与底层基座总控（底层基座 5/5）。

职责：
1. 一键初始化第一层全部基座（runtime.init()）：
   - 统一时钟驱动（10ms MHGameTickEvent 同时驱动 async_engine 与 core.m05_timer，或回退原生 0.01s 计时器）
   - 挂接游戏生命周期事件（Start / Stop / Exit / Desync）并转发至全局 bus
   - 挂接 ObjectManager 单位/物品引擎自动回收钩子
   - 按需解锁底层引擎上限（移速、视野、OP 上限、BLP 尺寸限制）
2. 提供运行态指标查询 runtime.get_stats()（句柄数、内存、托管对象数、活跃计时器数）。
"""

from __future__ import annotations

from typing import Any, Optional

import core.m05_timer as core_timer
from core.m02_event import Events, bus
from core.m04_object_manager import ObjectManager
from core.m01_platform import (
    cj,
    has_kk,
    has_mh,
    in_war3,
    log_info,
    log_warn,
    mh_call,
    unlock_engine_limits,
)


class GameRuntime:
    """框架底层运行时总控单例。"""

    def __init__(self) -> None:
        self._initialized: bool = False
        self._tick_count: int = 0
        self._in_tick: bool = False
        self._triggers: list[Any] = []
        self._async_engine: Any = None
        self._tick_step_ms: int = 10

    @property
    def initialized(self) -> bool:
        return self._initialized

    @property
    def tick_count(self) -> int:
        return self._tick_count

    def init(
        self,
        *,
        async_engine: Any = None,
        drive_ac_timer_by_tick: bool = True,
        tick_step_ms: int = 10,
        install_object_cleanup: bool = True,
        max_move_speed: Optional[float] = None,
        max_sight: Optional[float] = None,
        op_limit: Optional[int] = None,
        disable_auto_pause: bool = False,
        unlock_blp_limit: bool = False,
    ) -> "GameRuntime":
        """一键初始化第一层底层基座（幂等，重复调用安全跳过）。"""
        if self._initialized:
            return self
        self._initialized = True
        self._async_engine = async_engine
        if async_engine is not None:
            if getattr(async_engine, "_driven_by_runtime", False):
                log_warn("[GameRuntime] async_engine 已被其他时钟接管，跳过重复挂载以防双 Tick！")
                self._async_engine = None
            else:
                setattr(async_engine, "_driven_by_runtime", True)
        self._tick_step_ms = max(1, int(tick_step_ms))

        # 1. 解锁引擎底层常量
        unlock_engine_limits(
            max_move_speed=max_move_speed,
            max_sight=max_sight,
            op_limit=op_limit,
            disable_auto_pause=disable_auto_pause,
            unlock_blp_limit=unlock_blp_limit,
        )

        # 2. 挂接对象自动回收
        if install_object_cleanup:
            ObjectManager.install_auto_cleanup()

        # 3. 统一时钟驱动（魔兽环境优先用 5ms MHGameTickEvent 统一驱动）
        if in_war3() and has_mh("MHGameTickEvent_Register"):
            core_timer.start_timer_driver(use_native_timer=not drive_ac_timer_by_tick)
            t_tick = cj.CreateTrigger()
            cj.TriggerAddAction(t_tick, lambda: self.on_tick(drive_timer=drive_ac_timer_by_tick))
            mh_call("MHGameTickEvent_Register", t_tick)
            self._triggers.append(t_tick)
        else:
            core_timer.start_timer_driver(use_native_timer=in_war3())

        # 4. 挂接游戏生命周期事件
        if in_war3():
            self._register_lifecycle_event("MHGameStartEvent_Register", Events.GAME_START)
            self._register_lifecycle_event("MHGameStopEvent_Register", Events.GAME_STOP)
            self._register_lifecycle_event("MHGameExitEvent_Register", Events.GAME_EXIT)
            self._register_lifecycle_event("MHGameDesyncEvent_Register", Events.GAME_DESYNC)

        log_info(
            f"[GameRuntime] 第一层基座初始化完成 "
            f"(war3={in_war3()}, mh={has_mh()}, kk={has_kk()})"
        )
        bus.emit(Events.GAME_INIT, self)
        return self

    def _register_lifecycle_event(self, mh_reg_name: str, bus_event: str) -> None:
        if not has_mh(mh_reg_name):
            return
        trig = cj.CreateTrigger()

        def _handler() -> None:
            if bus_event == Events.GAME_DESYNC:
                from core.m07_sync import sync

                st = self.get_stats()
                recent = " | ".join(list(sync.recent_trace)[-8:])
                log_warn(
                    f"[GameRuntime] 检测到联机断线/不同步事件 (MHGameDesyncEvent)! "
                    f"clock={st['clock_ms']}ms handles={st.get('engine_handles', -1)} "
                    f"objs={st['managed_objects']} timers={st['active_timers']} | recent_sync=[{recent}]"
                )
            bus.emit(bus_event)

        cj.TriggerAddAction(trig, _handler)
        mh_call(mh_reg_name, trig)
        self._triggers.append(trig)

    def on_tick(self, *, drive_timer: bool = True) -> None:
        """单帧推进入口（防重入；魔兽内由 MHGameTickEvent 10ms 驱动）。"""
        if self._in_tick:
            log_warn("[GameRuntime] 检测到 on_tick 重入调用，已忽略以防双 Tick！")
            return
        self._in_tick = True
        try:
            self._tick_count += 1
            if self._async_engine is not None and hasattr(self._async_engine, "tick"):
                self._async_engine.tick()
            if drive_timer:
                core_timer.tick_ms(self._tick_step_ms)
            bus.emit(Events.GAME_TICK, self._tick_count, self._tick_step_ms)
        finally:
            self._in_tick = False

    def get_stats(self) -> dict[str, Any]:
        """返回当前框架与引擎运行态监控指标。"""
        stats: dict[str, Any] = {
            "initialized": self._initialized,
            "in_war3": in_war3(),
            "has_mh": has_mh(),
            "has_kk": has_kk(),
            "tick_count": self._tick_count,
            "clock_ms": core_timer.clock(),
            "active_timers": core_timer.timer_size(),
            "managed_objects": ObjectManager.count(),
        }
        if in_war3() and has_mh("MHDebug_GetHandleCount"):
            stats["engine_handles"] = mh_call("MHDebug_GetHandleCount", default=-1)
        if in_war3() and has_mh("MHGame_GetMemoryUsage"):
            stats["memory_usage"] = mh_call("MHGame_GetMemoryUsage", default=-1)
        return stats

    def reset_for_test(self) -> None:
        """重置运行态（单元测试与退局通用复位）。"""
        if self._async_engine is not None:
            setattr(self._async_engine, "_driven_by_runtime", False)
        self._initialized = False
        self._tick_count = 0
        self._in_tick = False
        for trigger in tuple(self._triggers):
            try:
                destroy = getattr(cj, "DestroyTrigger", None)
                if destroy is not None:
                    destroy(trigger)
            except Exception:
                pass
        self._triggers.clear()
        self._async_engine = None
        self._tick_step_ms = 10

    def reset(self) -> None:
        """退局级全基座复位（清零时钟轮、对象表与运行态标志）。"""
        self.reset_for_test()
        ObjectManager.reset_all()
        core_timer.reset_for_test()


runtime = GameRuntime()

__all__ = ["GameRuntime", "runtime"]
