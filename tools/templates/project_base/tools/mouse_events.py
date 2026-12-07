# -*- coding: utf-8 -*-
"""
tools/mouse_events.py — Tools 组全局鼠标事件中心（MouseEventHub / mouse_events）

供 UI、局内业务（技能瞄准、镜头拖拽、框选）与自定义触发脚本统一订阅本地鼠标事件：
- 事件名：`"move"` / `"left_down"` / `"left_up"` / `"left_click"` / `"right_down"` / `"right_up"` / `"right_click"` / `"window_inactive"`
- 事件载荷 `MouseEvent` 包含 `(event, x, y, target, on_ui)`：
  - `x, y`：1920×1080 虚拟像素坐标；
  - `target`：命中的最顶层可交互 UI 控件（无则为 `None`）；
  - `on_ui`：坐标是否命中任意可见交互控件或阻断穿透 UI（用于防止穿透到 3D 战场）。
- 仅在 Windows 前台且未最小化时触发点击事件；最小化/切屏时派发 `"window_inactive"`。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.m01_platform import log_error


@dataclass(frozen=True)
class MouseEvent:
    name: str
    x: float
    y: float
    target: Any = None
    on_ui: bool = False


@dataclass
class _MouseSub:
    sub_id: int
    event: str
    callback: Callable[[MouseEvent], Any]
    priority: int = 0
    only_world: bool = False
    consume: bool = False


class MouseEventHub:
    """Tools 组全局鼠标事件总线与实时状态查询器。"""

    def __init__(self) -> None:
        self._next_id: int = 1
        self._subs: Dict[int, _MouseSub] = {}
        self._pos: Tuple[float, float] = (0.0, 0.0)
        self._left_down: bool = False
        self._right_down: bool = False
        self._on_ui: bool = False
        self._hovered_target: Any = None

    @property
    def pos(self) -> Tuple[float, float]:
        return self._pos

    @property
    def left_down(self) -> bool:
        return self._left_down

    @property
    def right_down(self) -> bool:
        return self._right_down

    @property
    def is_on_ui(self) -> bool:
        return self._on_ui

    @property
    def hovered_target(self) -> Any:
        return self._hovered_target

    def on(
        self,
        event: str,
        callback: Callable[[MouseEvent], Any],
        *,
        priority: int = 0,
        only_world: bool = False,
        consume: bool = False,
    ) -> int:
        """
        订阅全局鼠标事件：
        - `only_world=True`：仅当光标未命中任何 UI（`not ev.on_ui`）时才触发；
        - `consume=True`（或回调返回 `True`）：阻止继续向更低优先级监听器传播。
        """
        ev_name = str(event or "").strip().lower()
        if not ev_name:
            raise ValueError("鼠标事件名不能为空")
        sid = self._next_id
        self._next_id += 1
        self._subs[sid] = _MouseSub(
            sub_id=sid,
            event=ev_name,
            callback=callback,
            priority=int(priority),
            only_world=bool(only_world),
            consume=bool(consume),
        )
        return sid

    def off(self, sub_id: int) -> None:
        self._subs.pop(int(sub_id), None)

    def clear(self) -> None:
        self._subs.clear()
        self._next_id = 1
        self._pos = (0.0, 0.0)
        self._left_down = False
        self._right_down = False
        self._on_ui = False
        self._hovered_target = None

    def emit(
        self,
        event: str,
        *,
        x: float,
        y: float,
        target: Any = None,
        on_ui: bool = False,
    ) -> bool:
        ev_name = str(event or "").strip().lower()
        self._pos = (float(x), float(y))
        self._on_ui = bool(on_ui)
        self._hovered_target = target
        if ev_name == "left_down":
            self._left_down = True
        elif ev_name == "left_up":
            self._left_down = False
        elif ev_name == "right_down":
            self._right_down = True
        elif ev_name == "right_up":
            self._right_down = False
        elif ev_name == "window_inactive":
            self._left_down = False
            self._right_down = False
            self._hovered_target = None

        matched: List[_MouseSub] = [s for s in self._subs.values() if s.event == ev_name]
        if not matched:
            return False
        matched.sort(key=lambda s: (s.priority, -s.sub_id), reverse=True)

        payload = MouseEvent(name=ev_name, x=float(x), y=float(y), target=target, on_ui=bool(on_ui))
        handled = False
        for sub in matched:
            if sub.only_world and payload.on_ui:
                continue
            try:
                res = sub.callback(payload)
            except Exception as exc:
                log_error(f"[Tools.MouseEvents] 事件 '{ev_name}' 回调异常: {exc}")
                res = False
            handled = True
            if sub.consume or res is True:
                break
        return handled


# Tools 组全局鼠标事件单例
mouse_events = MouseEventHub()
