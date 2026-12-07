# -*- coding: utf-8 -*-
"""
src/tools — 全局基础输入与系统工具组（Tools 组）

将底层 Windows 键鼠状态查询与全局键盘/鼠标事件提升为独立顶层工具组，
供 `ui`、`game_ui`、`trigger` 及地图业务逻辑统一调用：
- `win32_input`      : Windows 前台/最小化检测、客户区边界校验与 `GetAsyncKeyState` 物理键鼠读取
- `mouse_events`     : 全局鼠标事件总线（move / left_down / left_up / left_click / right_down / right_up / right_click / window_inactive）
- `keyboard_events`  : 全局键盘事件总线（Win32 前台校验 + 聊天/输入框焦点保护 + 上层模态 UI 遮挡）
"""
from __future__ import annotations

from tools.keyboard_events import (
    KeyboardEventHub,
    KeyboardManager,
    keyboard,
    keyboard_events,
)
from tools.mouse_events import MouseEvent, MouseEventHub, mouse_events
from tools.win32_input import (
    KEY_NAME_TO_VK,
    VK_ESC,
    VK_LBUTTON,
    VK_MBUTTON,
    VK_RBUTTON,
    Win32Input,
    resolve_vk,
    win32_input,
)


def start_input_tools(interval_ms: int = 10) -> None:
    """启动 Tools 组输入事件轮询。"""
    keyboard_events.start(interval_ms=interval_ms)


def reset_input_tools() -> None:
    """重置 Tools 组键盘与鼠标事件状态（常用于单元测试或热重载清理）。"""
    keyboard_events.reset()
    mouse_events.clear()


__all__ = [
    "Win32Input",
    "win32_input",
    "KEY_NAME_TO_VK",
    "VK_LBUTTON",
    "VK_RBUTTON",
    "VK_MBUTTON",
    "VK_ESC",
    "resolve_vk",
    "MouseEvent",
    "MouseEventHub",
    "mouse_events",
    "KeyboardEventHub",
    "KeyboardManager",
    "keyboard_events",
    "keyboard",
    "start_input_tools",
    "reset_input_tools",
]
