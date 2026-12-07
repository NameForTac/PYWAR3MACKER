# -*- coding: utf-8 -*-
"""
u15_keyboard.py — 兼容转发层（键盘事件已提升至顶层 `tools` 组：`tools.keyboard_events`）
"""
from __future__ import annotations

from tools.keyboard_events import (
    KeyboardEventHub,
    KeyboardManager,
    keyboard,
    keyboard_events,
)
from tools.win32_input import KEY_NAME_TO_VK, resolve_vk

__all__ = [
    "KEY_NAME_TO_VK",
    "resolve_vk",
    "KeyboardEventHub",
    "KeyboardManager",
    "keyboard_events",
    "keyboard",
]
