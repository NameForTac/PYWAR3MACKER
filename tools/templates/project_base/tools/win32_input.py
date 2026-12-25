# -*- coding: utf-8 -*-
"""
tools/win32_input.py — Windows Win32 底层键鼠与魔兽窗口状态工具

职责：
1. 统一绑定 Windows `user32.dll` 与 `kernel32.dll`（32/64 位类型安全）；
2. 提供魔兽前台活动与最小化检测：`is_window_active()`（前台进程匹配 + 未最小化 + 可见）；
3. 提供鼠标客户区边界检测：`is_cursor_in_window()`（防止点击标题栏或副屏误触）；
4. 提供零冲突按键状态读取：`is_key_down(vk)`（基于 `GetAsyncKeyState(vk) & 0x8000`）；
5. 提供常用虚拟键码常量与 `resolve_vk()` 键名解析器。
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import time
from typing import Any, Dict

from core.m01_platform import log_warn

VK_LBUTTON = 0x01
VK_RBUTTON = 0x02
VK_MBUTTON = 0x04
VK_ESC = 0x1B

KEY_NAME_TO_VK: Dict[str, int] = {
    "LBUTTON": VK_LBUTTON,
    "RBUTTON": VK_RBUTTON,
    "MBUTTON": VK_MBUTTON,
    "BACKSPACE": 0x08,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "SHIFT": 0x10,
    "CTRL": 0x11,
    "CONTROL": 0x11,
    "ALT": 0x12,
    "ESC": VK_ESC,
    "ESCAPE": VK_ESC,
    "SPACE": 0x20,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "DELETE": 0x2E,
    "DEL": 0x2E,
    # 0-9
    **{str(i): 0x30 + i for i in range(10)},
    # A-Z
    **{chr(c): c for c in range(0x41, 0x5B)},
    # Numpad 0-9
    **{f"NUM{i}": 0x60 + i for i in range(10)},
    # F1-F12
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
}


def resolve_vk(key: int | str) -> int:
    """将键名（如 'Q', 'ESC', 'F1', 'NUM7'）或整数 VK 码统一解析为 Windows VK 码；未知返回 0。"""
    if isinstance(key, int):
        return int(key) if key > 0 else 0
    s = str(key or "").strip().upper()
    if not s:
        return 0
    return int(KEY_NAME_TO_VK.get(s, 0))


class Win32Input:
    """Windows user32/kernel32 进程前台、最小化与物理键鼠状态查询工具。"""

    def __init__(self) -> None:
        self._ready: bool = False
        self._user32: Any = None
        self._cur_pid: int = 0
        self._cache_hwnd_ts: float = 0.0
        self._cache_hwnd: int = 0
        self._cache_cursor_ts: float = 0.0
        self._cache_cursor_in: bool = True
        self._init_win32()

    @property
    def available(self) -> bool:
        return self._ready and self._user32 is not None

    def _init_win32(self) -> None:
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

            kernel32.GetCurrentProcessId.argtypes = []
            kernel32.GetCurrentProcessId.restype = wintypes.DWORD
            self._cur_pid = int(kernel32.GetCurrentProcessId())

            user32.GetForegroundWindow.argtypes = []
            user32.GetForegroundWindow.restype = wintypes.HWND

            user32.IsIconic.argtypes = [wintypes.HWND]
            user32.IsIconic.restype = wintypes.BOOL

            user32.IsWindowVisible.argtypes = [wintypes.HWND]
            user32.IsWindowVisible.restype = wintypes.BOOL

            user32.IsWindowEnabled.argtypes = [wintypes.HWND]
            user32.IsWindowEnabled.restype = wintypes.BOOL

            user32.GetClassNameW.argtypes = [wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
            user32.GetClassNameW.restype = ctypes.c_int

            user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            user32.GetWindowThreadProcessId.restype = wintypes.DWORD

            user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
            user32.GetAsyncKeyState.restype = ctypes.c_short

            user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
            user32.GetCursorPos.restype = wintypes.BOOL

            user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
            user32.ScreenToClient.restype = wintypes.BOOL

            user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            user32.GetClientRect.restype = wintypes.BOOL

            self._user32 = user32
            self._ready = self._cur_pid != 0
        except Exception as exc:
            log_warn(f"[Tools.Win32Input] Win32 输入初始化失败: {exc}")
            self._user32 = None
            self._ready = False

    def get_active_hwnd(self) -> int:
        """若当前前台窗口属于本进程（魔兽）且未最小化、可见，则返回其 HWND，否则返回 0（带 20ms 缓存避免每帧高频系统调用）。"""
        if not self.available:
            return 0
        now = time.perf_counter()
        if now - self._cache_hwnd_ts < 0.020:
            return self._cache_hwnd
        self._cache_hwnd_ts = now
        try:
            fg = self._user32.GetForegroundWindow()
            if not fg:
                self._cache_hwnd = 0
                return 0
            if self._user32.IsIconic(fg):
                self._cache_hwnd = 0
                return 0
            if not self._user32.IsWindowVisible(fg):
                self._cache_hwnd = 0
                return 0
            if not self._user32.IsWindowEnabled(fg):
                self._cache_hwnd = 0
                return 0
            fg_pid = wintypes.DWORD(0)
            self._user32.GetWindowThreadProcessId(fg, ctypes.byref(fg_pid))
            if int(fg_pid.value) != self._cur_pid:
                self._cache_hwnd = 0
                return 0
            cls_buf = ctypes.create_unicode_buffer(64)
            if self._user32.GetClassNameW(fg, cls_buf, 64) > 0:
                if cls_buf.value != "Warcraft III":
                    self._cache_hwnd = 0
                    return 0
            self._cache_hwnd = int(fg)
            return self._cache_hwnd
        except Exception:
            self._cache_hwnd = 0
            return 0

    def is_window_active(self) -> bool:
        """当前魔兽窗口是否处于前台且未最小化。"""
        if self.available:
            return self.get_active_hwnd() != 0
        return True

    def is_cursor_in_window(self) -> bool:
        """当前 Windows 光标是否位于活动魔兽窗口客户区内（带 16ms 缓存）。"""
        if not self.available:
            return True
        now = time.perf_counter()
        if now - self._cache_cursor_ts < 0.016:
            return self._cache_cursor_in
        self._cache_cursor_ts = now
        hwnd = self.get_active_hwnd()
        if not hwnd:
            self._cache_cursor_in = False
            return False
        try:
            pt = wintypes.POINT()
            rc = wintypes.RECT()
            if not self._user32.GetCursorPos(ctypes.byref(pt)):
                self._cache_cursor_in = False
                return False
            if not self._user32.ScreenToClient(hwnd, ctypes.byref(pt)):
                self._cache_cursor_in = False
                return False
            if not self._user32.GetClientRect(hwnd, ctypes.byref(rc)):
                self._cache_cursor_in = False
                return False
            self._cache_cursor_in = 0 <= pt.x < rc.right and 0 <= pt.y < rc.bottom
            return self._cache_cursor_in
        except Exception:
            self._cache_cursor_in = False
            return False

    def is_key_down(self, key: int | str, *, check_cursor_for_mouse: bool = True) -> bool:
        """
        读取物理键鼠按下状态：
        1. 先校验魔兽窗口未最小化且处于前台；
        2. 鼠标键额外校验光标落在魔兽客户区内；
        3. 通过 Windows `GetAsyncKeyState(vk) & 0x8000` 读取。
        """
        vk = resolve_vk(key)
        if not vk or not self.available:
            return False
        if not self.is_window_active():
            return False
        if check_cursor_for_mouse and vk in (VK_LBUTTON, VK_RBUTTON, VK_MBUTTON):
            if not self.is_cursor_in_window():
                return False
        try:
            return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)
        except Exception:
            return False


# 全局 Win32 输入工具单例
win32_input = Win32Input()
