"""原生 JASS 触发器安全封装（移除危险的 __del__ GC 销毁，提供幂等 destroy）。"""

from __future__ import annotations

from typing import Any, Callable

from core.m01_platform import cj, in_war3

from .m03_game_object import GameObject
from .m04_object_manager import ObjectManager


class Trigger(GameObject):
    """触发器类，封装原生触发器操作，请显式调用 destroy() 释放。"""

    def __init__(self) -> None:
        trigger_ref = cj.CreateTrigger()
        super().__init__(trigger_ref)
        self._conditions: list[Any] = []
        self._actions: list[Any] = []
        ObjectManager.register(self)

    def enable(self) -> None:
        if not self.is_destroyed:
            cj.EnableTrigger(self.game_ref)

    def disable(self) -> None:
        if not self.is_destroyed:
            cj.DisableTrigger(self.game_ref)

    def is_enabled(self) -> bool:
        return False if self.is_destroyed else bool(cj.IsTriggerEnabled(self.game_ref))

    def add_condition(self, condition_func: Callable):
        """注册原生条件（Python 框架推荐直接在 action 内判断，减少 conditionfunc 句柄消耗）。"""
        if self.is_destroyed:
            return None
        cond = cj.TriggerAddCondition(self.game_ref, cj.Condition(condition_func))
        self._conditions.append(cond)
        return cond

    def remove_condition(self, condition: Any) -> None:
        if not self.is_destroyed and condition is not None:
            cj.TriggerRemoveCondition(self.game_ref, condition)
            try:
                self._conditions.remove(condition)
            except ValueError:
                pass

    def add_action(self, action_func: Callable):
        if self.is_destroyed:
            return None
        act = cj.TriggerAddAction(self.game_ref, action_func)
        self._actions.append(act)
        return act

    def remove_action(self, action: Any) -> None:
        if not self.is_destroyed and action is not None:
            cj.TriggerRemoveAction(self.game_ref, action)
            try:
                self._actions.remove(action)
            except ValueError:
                pass

    def register_timer_event(self, timeout: float, periodic: bool) -> None:
        if not self.is_destroyed:
            cj.TriggerRegisterTimerEvent(self.game_ref, timeout, periodic)

    def register_unit_event(self, unit: Any, event_id: Any) -> None:
        if not self.is_destroyed:
            u_ref = getattr(unit, "game_ref", unit)
            cj.TriggerRegisterUnitEvent(self.game_ref, u_ref, event_id)

    def _on_destroy(self) -> None:
        cj.DisableTrigger(self.game_ref)
        for cond in self._conditions:
            cj.TriggerRemoveCondition(self.game_ref, cond)
        self._conditions.clear()
        for act in self._actions:
            cj.TriggerRemoveAction(self.game_ref, act)
        self._actions.clear()
        cj.DestroyTrigger(self.game_ref)
