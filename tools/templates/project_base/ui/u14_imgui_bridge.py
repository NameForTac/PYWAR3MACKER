# -*- coding: utf-8 -*-
"""
ui/u14_imgui_bridge.py — 32 位 Dear ImGui (DX9 + OpenGL2) 原生 DLL 桥接层（通用引擎框架层）

特性：
1. 纯通用引擎层（零游戏业务耦合），优先定位常驻 `mmr_engine.dll`，兼容回退 `war3_imgui.dll`；
2. 32 位魔兽实机环境自动挂载 DX9 / OpenGL 双后端 + Win32 `WndProc` 源头输入拦截（0 穿透、0 丢选区）；
3. 离线 64 位 Python 单测环境自动静默降级，不报错、不影响现有单测；
4. 双缓冲声明式场景提交（`set_window` / `remove_window` / `set_overlay_bars`）+ 20ms 事件轮询回传，绝不在渲染线程回调 Python（零 GIL 死锁风险）。
"""
from __future__ import annotations

import array as _array
import ctypes
from enum import IntEnum
import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from core.m01_platform import cj, in_war3, log_debug, log_warn
except ImportError:
    from core.m01_platform import cj, in_war3, log_info, log_warn

    def log_debug(message: str) -> None:
        log_info(message)
from core.m05_timer import FrameTimer, loop as timer_loop
from core.m22_native_dll import find_native_dll, load_first_native_dll

try:
    from core.m22_native_dll import load_native_dll, load_resident_engine_dll
except ImportError:
    def _unwrap_native_result(result: Any) -> Any:
        return result[0] if isinstance(result, tuple) else result

    def load_native_dll(name: str, *, calling_convention: str = "stdcall", force: bool = False) -> Any:
        return _unwrap_native_result(
            load_first_native_dll((name,), calling_convention=calling_convention, force=force)
        )

    def load_resident_engine_dll(*, calling_convention: str = "stdcall", force: bool = False) -> Any:
        return _unwrap_native_result(
            load_first_native_dll(("mmr_engine.dll",), calling_convention=calling_convention, force=force)
        )

ActionHandler = Callable[[str], None]


class ImGuiLayer(IntEnum):
    """Dear ImGui 声明式窗口严格数值渲染层级（由低到高；C++ 端逐帧强制按此序渲染与阻断）。"""

    HUD = 10      # 底部/顶部常驻 HUD、血条、小地图、技能栏、快捷指令条（点击绝不遮挡上层弹窗）
    PANEL = 20    # 非模态常规面板、悬浮角标、辅助抽屉
    POPUP = 30    # 可 ESC 关闭的功能弹窗（圣域工坊、祭坛、传送殿等）
    MODAL = 40    # 强模态决策弹窗（选难度、选英雄、天赋三选一、战绩结算）
    SYSTEM = 50   # 系统级置顶菜单（F9 任务指南、F10 系统设置、F12 消息记录）
    TOOLTIP = 60  # 全局悬浮提示框（永不抢焦点，始终位于系统菜单之上）
    TOAST = 70    # 全局最高层通知/警示吐司


class WorldBarBin(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("id", ctypes.c_uint32),
        ("wx", ctypes.c_float),
        ("wy", ctypes.c_float),
        ("wz", ctypes.c_float),
        ("ratio", ctypes.c_float),
        ("mp_ratio", ctypes.c_float),
        ("color_u32", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
    ]


class MinimapDotBin(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("nx", ctypes.c_float),
        ("ny", ctypes.c_float),
        ("radius", ctypes.c_float),
        ("color_u32", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
    ]


class TrackedUnitBin(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("handle_id", ctypes.c_uint32),
        ("color_u32", ctypes.c_uint32),
        ("z_offset", ctypes.c_float),
        ("flags", ctypes.c_uint32),
    ]


class WorldPt3Bin(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("x", ctypes.c_float),
        ("y", ctypes.c_float),
        ("z", ctypes.c_float),
        ("has_z", ctypes.c_uint32),
    ]


class WorldCustomCmdBin(ctypes.Structure):
    _pack_ = 4
    _fields_ = [
        ("type", ctypes.c_uint8),
        ("flags", ctypes.c_uint8),
        ("segments", ctypes.c_uint16),
        ("x0", ctypes.c_float),
        ("y0", ctypes.c_float),
        ("z0", ctypes.c_float),
        ("x1", ctypes.c_float),
        ("y1", ctypes.c_float),
        ("z1", ctypes.c_float),
        ("radius", ctypes.c_float),
        ("inner_radius", ctypes.c_float),
        ("angle_deg", ctypes.c_float),
        ("param_deg", ctypes.c_float),
        ("thickness", ctypes.c_float),
        ("z_offset", ctypes.c_float),
        ("dash_len", ctypes.c_float),
        ("gap_len", ctypes.c_float),
        ("rotate_speed", ctypes.c_float),
        ("font_size", ctypes.c_float),
        ("fill_col", ctypes.c_uint32),
        ("stroke_col", ctypes.c_uint32),
        ("bg_col", ctypes.c_uint32),
        ("pt_offset", ctypes.c_uint32),
        ("pt_count", ctypes.c_uint16),
        ("str_len", ctypes.c_uint16),
        ("str_offset", ctypes.c_uint32),
    ]


_CUSTOM_TYPE_MAP: Dict[str, int] = {
    "line": 1,
    "polyline": 2,
    "polygon": 3,
    "circle": 4,
    "ring": 5,
    "arc": 6,
    "cone": 7,
    "rect": 8,
    "quad_image": 9,
    "image": 9,
    "text": 10,
}


_ABGR_CACHE: Dict[str, int] = {}

DEFAULT_SCROLLBAR_COLORS: Dict[str, str] = {
    "scrollbar_bg": "#120E0BD8",
    "scrollbar_grab": "#8A6D38E6",
    "scrollbar_grab_hover": "#B8914AF2",
    "scrollbar_grab_active": "#D9AE5CFF",
}


def estimate_cjk_pill_width(
    text: str,
    *,
    font_size: float = 17.0,
    pad_x: float = 32.0,
    min_width: float = 0.0,
) -> int:
    """估算含 CJK/ASCII 文本的标题胶囊（如 left_guide_header_pill）安全像素宽度，杜绝 720p~1440p 裁切。"""
    fs = max(10.0, float(font_size or 17.0))
    px = 0.0
    for ch in str(text or ""):
        o = ord(ch)
        if o > 0x7F:
            px += fs * 1.12
        elif ch.isupper():
            px += fs * 0.66
        else:
            px += fs * 0.56
    return int(round(max(float(min_width or 0.0), px + max(16.0, float(pad_x)))))


def hex_to_abgr_u32(hex_color: str, fallback: int = 0xFF3333EE) -> int:
    cached = _ABGR_CACHE.get(hex_color)
    if cached is not None:
        return cached
    if len(hex_color) < 7 or hex_color[0] != "#":
        return fallback
    try:
        r = int(hex_color[1:3], 16)
        g = int(hex_color[3:5], 16)
        b = int(hex_color[5:7], 16)
        a = int(hex_color[7:9], 16) if len(hex_color) >= 9 else 255
        val = (a << 24) | (b << 16) | (g << 8) | r
        _ABGR_CACHE[hex_color] = val
        return val
    except Exception:
        return fallback


class ImGuiOverlayBridge:
    """常驻或外置 w3ui_* 引擎的 Python 权威桥接单例。"""

    def __init__(self) -> None:
        self._dll: Any = None
        self._inited: bool = False
        self._backend_mask: int = 0  # 1=DX9, 2=OpenGL, 3=Both
        self._windows: Dict[str, Dict[str, Any]] = {}
        self._raw_windows: Dict[str, Dict[str, Any]] = {}
        self._window_json_cache: Dict[str, bytes] = {}
        self._overlay_bars: List[Dict[str, Any]] = []
        self._world_bars: List[Dict[str, Any]] = []
        self._cursor: Dict[str, Any] = {"enabled": True, "state": "normal", "size": 34.0}
        self._dirty: bool = False
        self._dirty_win_ids: set[str] = set()
        self._removed_win_ids: set[str] = set()
        self._cursor_dirty: bool = True
        self._full_dirty: bool = False
        self._handlers: List[Tuple[str, ActionHandler]] = []
        self._poll_timer: Optional[FrameTimer] = None
        self._event_buf = ctypes.create_string_buffer(512)
        self._stats_buf = ctypes.create_string_buffer(4096)
        self._world_bar_buf = (WorldBarBin * 256)()
        self._tracked_unit_buf = (TrackedUnitBin * 512)()
        self._mm_dot_buf = (MinimapDotBin * 512)()
        self._hp_float_buf = (ctypes.c_float * 4096)()
        self._custom_cmd_buf = (WorldCustomCmdBin * 256)()
        self._custom_pt_buf = (WorldPt3Bin * 4096)()
        self._has_native_unit_reader: bool = False
        self._has_custom_bin_api: bool = False
        self._modal_select_blocked: bool = False
        self._world_click_capture_sources: Dict[str, int] = {}
        self._world_click_capture_mask: int = 0
        self._world_click_captured: bool = False
        self._chat_open_sent: bool = False
        self._blocked_hotkeys_vks: Optional[Tuple[int, ...]] = None
        self._space_focus_enabled: bool = True
        self._modal_win_ids: set[str] = set()
        self._cached_get_ui_backend: Any = None
        self._cached_layout_binding: Any = None
        self._last_hp_bounds: Optional[Tuple[float, float, float, float, int]] = None

    @property
    def is_loaded(self) -> bool:
        return self._dll is not None and self._inited

    @property
    def is_resident_engine(self) -> bool:
        return self.is_loaded and (
            bool(getattr(self, "_is_resident_engine", False))
            or hasattr(self._dll, "mmr_engine_get_abi_version")
        )

    @property
    def has_native_unit_reader(self) -> bool:
        return self.is_loaded and self._has_native_unit_reader

    @property
    def wants_mouse(self) -> bool:
        if not self.is_loaded:
            return False
        if self.has_modal:
            return True
        try:
            return bool(self._dll.w3ui_wants_mouse())
        except Exception:
            return False

    def _update_modal_tracking(self, key: str, data: Optional[Dict[str, Any]]) -> None:
        if data is not None and bool(data.get("visible", True)) and bool(data.get("modal_dim", False)):
            self._modal_win_ids.add(key)
        else:
            self._modal_win_ids.discard(key)

    @property
    def has_modal(self) -> bool:
        return bool(self._modal_win_ids)

    def _sync_modal_select_lock(self) -> None:
        want = self.is_loaded and self.has_modal
        if want == self._modal_select_blocked:
            return
        self._modal_select_blocked = want
        if in_war3() and cj is not None:
            try:
                # 模态弹窗期间已由 war3_imgui.dll HookedWndProc 100% 吞掉鼠键，切勿调用 EnableSelect(False) 导致关闭商店后丢失选区
                if hasattr(cj, "EnableDragSelect"):
                    cj.EnableDragSelect(not want, not want)
            except Exception:
                pass

    @property
    def is_ready(self) -> bool:
        if not self.is_loaded:
            return False
        try:
            return bool(self._dll.w3ui_is_ready())
        except Exception:
            return False

    @property
    def backend_name(self) -> str:
        if not self.is_loaded:
            return "none"
        try:
            code = int(self._dll.w3ui_get_backend())
            return {1: "DX9", 2: "OpenGL2"}.get(code, f"hooked({self._backend_mask})")
        except Exception:
            return "unknown"

    @staticmethod
    def find_dll_path() -> Optional[Path]:
        return find_native_dll("mmr_engine.dll") or find_native_dll("war3_imgui.dll")

    def init(self, *, force: bool = False) -> bool:
        if self._inited and (self._dll is not None or not force):
            return self._dll is not None
        self._inited = True

        self._is_resident_engine = False
        dll, dll_path = load_first_native_dll(
            ("mmr_engine.dll", "war3_imgui.dll"),
            calling_convention="stdcall",
            force=force,
            required_exports=("w3ui_init",),
        )
        if dll is None:
            return False
        self._is_resident_engine = bool(hasattr(dll, "mmr_engine_get_abi_version"))
        dll_label = "mmr_engine.dll (resident)" if self._is_resident_engine else (
            dll_path.name if dll_path is not None else "war3_imgui.dll"
        )

        try:
            dll.w3ui_init.argtypes = []
            dll.w3ui_init.restype = ctypes.c_int
            dll.w3ui_shutdown.argtypes = []
            dll.w3ui_shutdown.restype = None
            dll.w3ui_is_ready.argtypes = []
            dll.w3ui_is_ready.restype = ctypes.c_int
            dll.w3ui_get_backend.argtypes = []
            dll.w3ui_get_backend.restype = ctypes.c_int
            dll.w3ui_wants_mouse.argtypes = []
            dll.w3ui_wants_mouse.restype = ctypes.c_int
            dll.w3ui_submit_scene.argtypes = [ctypes.c_char_p]
            dll.w3ui_submit_scene.restype = ctypes.c_int
            dll.w3ui_poll_event.argtypes = [ctypes.c_char_p, ctypes.c_int]
            dll.w3ui_poll_event.restype = ctypes.c_int
            dll.w3ui_set_input_rects.argtypes = [ctypes.POINTER(ctypes.c_float), ctypes.c_int]
            dll.w3ui_set_input_rects.restype = ctypes.c_int
            if hasattr(dll, "w3ui_clear_textures"):
                dll.w3ui_clear_textures.argtypes = []
                dll.w3ui_clear_textures.restype = None
            if hasattr(dll, "w3ui_preload_textures"):
                dll.w3ui_preload_textures.argtypes = [ctypes.c_char_p]
                dll.w3ui_preload_textures.restype = ctypes.c_int
            if hasattr(dll, "w3ui_get_perf_stats"):
                dll.w3ui_get_perf_stats.argtypes = [ctypes.c_char_p, ctypes.c_int]
                dll.w3ui_get_perf_stats.restype = ctypes.c_int
            if hasattr(dll, "w3ui_decode_image_test"):
                dll.w3ui_decode_image_test.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
                dll.w3ui_decode_image_test.restype = ctypes.c_int
            if hasattr(dll, "w3ui_submit_world_bars"):
                dll.w3ui_submit_world_bars.argtypes = [ctypes.POINTER(WorldBarBin), ctypes.c_int]
                dll.w3ui_submit_world_bars.restype = ctypes.c_int
            if hasattr(dll, "w3ui_has_native_unit_reader"):
                dll.w3ui_has_native_unit_reader.argtypes = []
                dll.w3ui_has_native_unit_reader.restype = ctypes.c_int
            if hasattr(dll, "w3ui_set_tracked_units"):
                dll.w3ui_set_tracked_units.argtypes = [ctypes.POINTER(TrackedUnitBin), ctypes.c_int]
                dll.w3ui_set_tracked_units.restype = ctypes.c_int
            if hasattr(dll, "w3ui_submit_minimap_dots"):
                dll.w3ui_submit_minimap_dots.argtypes = [ctypes.POINTER(MinimapDotBin), ctypes.c_int]
                dll.w3ui_submit_minimap_dots.restype = ctypes.c_int
            if hasattr(dll, "w3ui_upsert_window"):
                dll.w3ui_upsert_window.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
                dll.w3ui_upsert_window.restype = ctypes.c_int
            if hasattr(dll, "w3ui_remove_window"):
                dll.w3ui_remove_window.argtypes = [ctypes.c_char_p]
                dll.w3ui_remove_window.restype = ctypes.c_int
            if hasattr(dll, "w3ui_set_cursor_json"):
                dll.w3ui_set_cursor_json.argtypes = [ctypes.c_char_p]
                dll.w3ui_set_cursor_json.restype = ctypes.c_int
            if hasattr(dll, "w3ui_set_cursor_pack_json"):
                dll.w3ui_set_cursor_pack_json.argtypes = [ctypes.c_char_p]
                dll.w3ui_set_cursor_pack_json.restype = ctypes.c_int
            if hasattr(dll, "w3ui_spawn_floating_text"):
                dll.w3ui_spawn_floating_text.argtypes = [
                    ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_char_p, ctypes.c_uint32, ctypes.c_float, ctypes.c_int,
                ]
                dll.w3ui_spawn_floating_text.restype = ctypes.c_int
            if hasattr(dll, "w3ui_spawn_floating_text_ex"):
                dll.w3ui_spawn_floating_text_ex.argtypes = [
                    ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_char_p, ctypes.c_uint32, ctypes.c_float, ctypes.c_int,
                    ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_float, ctypes.c_uint32,
                ]
                dll.w3ui_spawn_floating_text_ex.restype = ctypes.c_int
            if hasattr(dll, "w3ui_set_floating_text_style"):
                dll.w3ui_set_floating_text_style.argtypes = [
                    ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_float, ctypes.c_float,
                    ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                ]
                dll.w3ui_set_floating_text_style.restype = None
            if hasattr(dll, "w3ui_clear_floating_texts"):
                dll.w3ui_clear_floating_texts.argtypes = []
                dll.w3ui_clear_floating_texts.restype = None
            if hasattr(dll, "w3ui_trigger_shake"):
                dll.w3ui_trigger_shake.argtypes = [ctypes.c_char_p, ctypes.c_float, ctypes.c_float]
                dll.w3ui_trigger_shake.restype = ctypes.c_int
            if hasattr(dll, "w3ui_spawn_ui_particles"):
                dll.w3ui_spawn_ui_particles.argtypes = [
                    ctypes.c_float, ctypes.c_float, ctypes.c_int,
                    ctypes.c_uint32, ctypes.c_float, ctypes.c_float, ctypes.c_int,
                ]
                dll.w3ui_spawn_ui_particles.restype = ctypes.c_int
            if hasattr(dll, "w3ui_set_style_rounding"):
                dll.w3ui_set_style_rounding.argtypes = [ctypes.c_float, ctypes.c_float]
                dll.w3ui_set_style_rounding.restype = None
            if hasattr(dll, "w3ui_set_theme_json"):
                dll.w3ui_set_theme_json.argtypes = [ctypes.c_char_p]
                dll.w3ui_set_theme_json.restype = ctypes.c_int
            if hasattr(dll, "w3ui_set_font"):
                dll.w3ui_set_font.argtypes = [ctypes.c_char_p, ctypes.c_float]
                dll.w3ui_set_font.restype = ctypes.c_int
            if hasattr(dll, "w3ui_register_world_label"):
                dll.w3ui_register_world_label.argtypes = [
                    ctypes.c_uint32, ctypes.c_char_p, ctypes.c_char_p,
                    ctypes.c_uint32, ctypes.c_uint32,
                ]
                dll.w3ui_register_world_label.restype = None
            if hasattr(dll, "w3ui_upsert_world_pin"):
                dll.w3ui_upsert_world_pin.argtypes = [
                    ctypes.c_uint32, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint32,
                ]
                dll.w3ui_upsert_world_pin.restype = None
            if hasattr(dll, "w3ui_upsert_world_pin_ex"):
                dll.w3ui_upsert_world_pin_ex.argtypes = [
                    ctypes.c_uint32, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_float,
                ]
                dll.w3ui_upsert_world_pin_ex.restype = None
            if hasattr(dll, "w3ui_set_world_pin_style"):
                dll.w3ui_set_world_pin_style.argtypes = [
                    ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                    ctypes.c_int, ctypes.c_int, ctypes.c_char_p,
                ]
                dll.w3ui_set_world_pin_style.restype = None
            if hasattr(dll, "w3ui_remove_world_pin"):
                dll.w3ui_remove_world_pin.argtypes = [ctypes.c_uint32]
                dll.w3ui_remove_world_pin.restype = None
            if hasattr(dll, "w3ui_clear_world_pins"):
                dll.w3ui_clear_world_pins.argtypes = []
                dll.w3ui_clear_world_pins.restype = None
            if hasattr(dll, "w3ui_set_world_bar_style"):
                dll.w3ui_set_world_bar_style.argtypes = [
                    ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_float, ctypes.c_float, ctypes.c_uint32,
                ]
                dll.w3ui_set_world_bar_style.restype = None
            if hasattr(dll, "w3ui_set_world_bar_tiers_json"):
                dll.w3ui_set_world_bar_tiers_json.argtypes = [ctypes.c_char_p]
                dll.w3ui_set_world_bar_tiers_json.restype = ctypes.c_int
            if hasattr(dll, "w3ui_screen_flash"):
                dll.w3ui_screen_flash.argtypes = [ctypes.c_uint32, ctypes.c_float, ctypes.c_int]
                dll.w3ui_screen_flash.restype = ctypes.c_int
            if hasattr(dll, "w3ui_set_minimap_camera"):
                dll.w3ui_set_minimap_camera.argtypes = [
                    ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                ]
                dll.w3ui_set_minimap_camera.restype = None
            if hasattr(dll, "w3ui_set_world_indicator_slot"):
                dll.w3ui_set_world_indicator_slot.argtypes = [
                    ctypes.c_int, ctypes.c_int,
                    ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_float, ctypes.c_float,
                    ctypes.c_uint32,
                ]
                dll.w3ui_set_world_indicator_slot.restype = None
            if hasattr(dll, "w3ui_clear_world_indicator_slot"):
                dll.w3ui_clear_world_indicator_slot.argtypes = [ctypes.c_int]
                dll.w3ui_clear_world_indicator_slot.restype = None
            if hasattr(dll, "w3ui_set_world_indicator"):
                dll.w3ui_set_world_indicator.argtypes = [
                    ctypes.c_int,
                    ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_float, ctypes.c_float,
                    ctypes.c_uint32,
                ]
                dll.w3ui_set_world_indicator.restype = None
            if hasattr(dll, "w3ui_clear_world_indicator"):
                dll.w3ui_clear_world_indicator.argtypes = []
                dll.w3ui_clear_world_indicator.restype = None
            if hasattr(dll, "w3ui_set_world_height_patch"):
                dll.w3ui_set_world_height_patch.argtypes = [
                    ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_int, ctypes.c_int,
                    ctypes.POINTER(ctypes.c_float),
                ]
                dll.w3ui_set_world_height_patch.restype = ctypes.c_int
            if hasattr(dll, "w3ui_clear_world_height_patch"):
                dll.w3ui_clear_world_height_patch.argtypes = []
                dll.w3ui_clear_world_height_patch.restype = None
            if hasattr(dll, "w3ui_set_world_custom_draw_slot"):
                dll.w3ui_set_world_custom_draw_slot.argtypes = [ctypes.c_int, ctypes.c_char_p]
                dll.w3ui_set_world_custom_draw_slot.restype = ctypes.c_int
            if hasattr(dll, "w3ui_set_world_custom_bin_slot"):
                dll.w3ui_set_world_custom_bin_slot.argtypes = [
                    ctypes.c_int,
                    ctypes.POINTER(WorldCustomCmdBin), ctypes.c_int,
                    ctypes.POINTER(WorldPt3Bin), ctypes.c_int,
                    ctypes.c_char_p, ctypes.c_int,
                ]
                dll.w3ui_set_world_custom_bin_slot.restype = ctypes.c_int
                self._has_custom_bin_api = True
            if hasattr(dll, "w3ui_clear_world_custom_draw_slot"):
                dll.w3ui_clear_world_custom_draw_slot.argtypes = [ctypes.c_int]
                dll.w3ui_clear_world_custom_draw_slot.restype = None
            if hasattr(dll, "w3ui_set_world_wheel_capture"):
                dll.w3ui_set_world_wheel_capture.argtypes = [ctypes.c_int]
                dll.w3ui_set_world_wheel_capture.restype = None
            if hasattr(dll, "w3ui_set_world_click_capture"):
                dll.w3ui_set_world_click_capture.argtypes = [ctypes.c_int]
                dll.w3ui_set_world_click_capture.restype = None
            if hasattr(dll, "w3ui_set_chat_open"):
                dll.w3ui_set_chat_open.argtypes = [ctypes.c_int]
                dll.w3ui_set_chat_open.restype = None
            if hasattr(dll, "w3ui_set_blocked_hotkeys"):
                dll.w3ui_set_blocked_hotkeys.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.c_int]
                dll.w3ui_set_blocked_hotkeys.restype = ctypes.c_int
            if hasattr(dll, "w3ui_set_space_focus_enabled"):
                dll.w3ui_set_space_focus_enabled.argtypes = [ctypes.c_int]
                dll.w3ui_set_space_focus_enabled.restype = None
            # Wave 2 内置 F11 性能/内存遥测浮层（__cdecl mmr_w3ui_set_perf_hud_visible @247，切勿在 WinDLL __stdcall 句柄上调用）
            if self._is_resident_engine:
                try:
                    cdecl_eng = load_resident_engine_dll(calling_convention="cdecl", force=force)
                    self._cdecl_engine_dll = cdecl_eng
                    if cdecl_eng is not None and hasattr(cdecl_eng, "mmr_w3ui_set_perf_hud_visible"):
                        fn_hud = cdecl_eng.mmr_w3ui_set_perf_hud_visible
                        if hasattr(fn_hud, "argtypes"):
                            fn_hud.argtypes = [ctypes.c_int]
                            fn_hud.restype = ctypes.c_int
                        # 默认关闭内置 F11 遥测浮层（按需热键/API 可开），避免干扰正式画质与视觉验收
                        fn_hud(0)
                except Exception:
                    pass

            mask = int(dll.w3ui_init())
            if mask <= 0:
                log_warn("[ImGuiBridge] 未检测到 DX9/OpenGL 渲染器，自动降级使用原生 DzUI")
                return False

            self._dll = dll
            self._backend_mask = mask
            if self._world_click_capture_mask and hasattr(dll, "w3ui_set_world_click_capture"):
                try:
                    dll.w3ui_set_world_click_capture(self._world_click_mask_to_dll_mode(self._world_click_capture_mask))
                except Exception:
                    pass
            if self._chat_open_sent and hasattr(dll, "w3ui_set_chat_open"):
                try:
                    dll.w3ui_set_chat_open(1)
                except Exception:
                    pass
            if self._blocked_hotkeys_vks is not None and hasattr(dll, "w3ui_set_blocked_hotkeys"):
                try:
                    n_hk = len(self._blocked_hotkeys_vks)
                    if n_hk > 0:
                        arr_hk = (ctypes.c_uint8 * n_hk)(*self._blocked_hotkeys_vks)
                        dll.w3ui_set_blocked_hotkeys(arr_hk, n_hk)
                    else:
                        dll.w3ui_set_blocked_hotkeys(None, 0)
                except Exception:
                    pass
            if hasattr(dll, "w3ui_set_space_focus_enabled"):
                try:
                    dll.w3ui_set_space_focus_enabled(1 if self._space_focus_enabled else 0)
                except Exception:
                    pass
            self._has_native_unit_reader = bool(
                hasattr(dll, "w3ui_has_native_unit_reader") and int(dll.w3ui_has_native_unit_reader()) != 0
            )
            self._poll_timer = timer_loop(20, self._on_poll_tick)
            try:
                from core.m19_feedback import floating_text as _ft

                _ft.set_renderer(self.spawn_floating_text, clear_cb=self.clear_floating_texts)
            except Exception:
                pass
            log_debug(
                f"[ImGuiBridge] {dll_label} 加载成功 (mask={mask}, native_unit_reader={self._has_native_unit_reader})"
            )
            # 第 0 毫秒提前幂等隐藏魔兽原生控制台与上下黑边，根治进图第一帧闪一下原生石雕
            try:
                from ui.u03_backend import get_ui_backend

                get_ui_backend().hide_native_ui(keep_minimap=False)
            except Exception:
                pass
            # 自动加载外置光标资源包并在后台线程异步预热 HUD 核心贴图（主线程 0 阻塞）
            _env_assets = os.environ.get("WAR3PY_ASSETS_DIR", "").strip()
            assets_root = Path(_env_assets) if _env_assets else (Path(__file__).resolve().parent.parent / "assets")
            default_pack = assets_root / "cursors" / "cursors.json"
            if default_pack.is_file():
                self.load_cursor_pack(default_pack)
            preload_paths: List[str] = [
                r"UI\Feedback\Resources\ResourceGold.blp",
                r"UI\Feedback\Resources\ResourceLumber.blp",
                r"UI\Feedback\Resources\ResourceSupply.blp",
            ]
            try:
                from ui.u17_ui_assets import collect_preload_textures

                preload_paths.extend(collect_preload_textures())
            except Exception:
                pass
            for rel in (
                ("cursors", "cursor_normal.png"),
                ("cursors", "cursor_hover.png"),
                ("cursors", "cursor_attack.png"),
                ("cursors", "cursor_target.png"),
            ):
                cand = assets_root.joinpath(*rel)
                if cand.is_file():
                    preload_paths.append(str(cand))
            if preload_paths:
                self.preload_textures(preload_paths)
            try:
                from core.m05_timer import wait as timer_wait

                def _diag_1500ms(_t: Any = None) -> None:
                    if not self.is_loaded:
                        return
                    st = self.get_perf_stats()
                    if not st or int(st.get("backend", 0)) == 0 or int(st.get("vtx_count", 0)) == 0:
                        log_warn(f"[ImGuiBridge] 1.5s 渲染诊断: {st}")

                timer_wait(1500, _diag_1500ms)
            except Exception:
                pass
            if self._windows or self._overlay_bars or self._world_bars:
                self._full_dirty = True
                self._dirty = True
            return True
        except Exception as exc:
            log_warn(f"[ImGuiBridge] 加载 war3_imgui.dll 失败（已降级 DzUI）: {exc}")
            self._dll = None
            return False

    def shutdown(self) -> None:
        try:
            from core.m19_feedback import floating_text as _ft

            _ft.set_renderer(None)
        except Exception:
            pass
        if self._poll_timer is not None:
            self._poll_timer.remove()
            self._poll_timer = None
        if self._dll is not None:
            try:
                if self.is_resident_engine:
                    cdll = self._get_resident_cdecl_dll()
                    if cdll is not None and hasattr(cdll, "mmr_w3ui_reset_match_state"):
                        cdll.mmr_w3ui_reset_match_state()
                    elif hasattr(self._dll, "w3ui_reset_match_state"):
                        self._dll.w3ui_reset_match_state()
                    else:
                        if hasattr(self._dll, "w3ui_remove_window"):
                            for wid in list(self._windows.keys()):
                                self._dll.w3ui_remove_window(str(wid).encode("utf-8"))
                        if hasattr(self._dll, "w3ui_clear_textures"):
                            self._dll.w3ui_clear_textures()
                        for clr_name in (
                            "w3ui_clear_world_pins",
                            "w3ui_clear_world_indicator",
                            "w3ui_clear_floating_texts",
                            "w3ui_clear_world_height_patch",
                        ):
                            clr_fn = getattr(self._dll, clr_name, None)
                            if clr_fn is not None:
                                try:
                                    clr_fn()
                                except Exception:
                                    pass
                        for cap_name in (
                            "w3ui_set_world_click_capture",
                            "w3ui_set_world_wheel_capture",
                            "w3ui_set_chat_open",
                        ):
                            cap_fn = getattr(self._dll, cap_name, None)
                            if cap_fn is not None:
                                try:
                                    cap_fn(0)
                                except Exception:
                                    pass
                else:
                    self._dll.w3ui_shutdown()
            except Exception:
                pass
            self._dll = None
        self._cdecl_engine_dll = None
        self._resident_cdecl_dll = None
        self._inited = False
        self._is_resident_engine = False
        self._backend_mask = 0
        self._has_native_unit_reader = False
        self._has_custom_bin_api = False
        self._telemetry_hud_mode = 0
        self._windows.clear()
        self._raw_windows.clear()
        self._window_json_cache.clear()
        self._overlay_bars.clear()
        self._world_bars.clear()
        self._dirty_win_ids.clear()
        self._removed_win_ids.clear()
        self._dirty = False
        self._full_dirty = False
        self._cursor_dirty = True
        self._cursor = {"enabled": True, "state": "normal", "size": 34.0}
        self._world_click_capture_sources.clear()
        self._world_click_capture_mask = 0
        self._world_click_captured = False
        self._chat_open_sent = False
        self._blocked_hotkeys_vks = None
        self._space_focus_enabled = True
        self._modal_win_ids.clear()
        self._last_minimap_cam_sig = None
        self._last_hp_bounds = None
        self._cached_get_ui_backend = None
        self._cached_layout_binding = None
        self._sync_modal_select_lock()
        self._handlers.clear()

    def on_action(self, prefix: str, handler: ActionHandler) -> None:
        self._handlers.append((str(prefix), handler))

    def off_action(self, handler: ActionHandler) -> None:
        self._handlers = [(p, h) for p, h in self._handlers if h is not handler]

    def set_window(self, win_id: str, spec: Dict[str, Any]) -> None:
        key = str(win_id)
        raw = dict(spec)
        raw["id"] = key
        if "layer" in raw and raw["layer"] is not None:
            raw["layer"] = int(raw["layer"])
        if key in self._windows and self._raw_windows.get(key) == raw:
            return
        self._raw_windows[key] = raw
        lb = self._cached_layout_binding
        if lb is None:
            try:
                from ui.u18_layout_binding import ui_layout_binding as lb

                self._cached_layout_binding = lb
            except Exception:
                lb = None

        data = lb.apply_to_window(key, raw) if lb is not None else raw
        if self._windows.get(key) == data:
            return
        self._windows[key] = data
        self._update_modal_tracking(key, data)
        self._dirty_win_ids.add(key)
        self._removed_win_ids.discard(key)
        self._dirty = True
        self._sync_modal_select_lock()

    def reapply_layouts(self) -> int:
        """重新将 `src/ui_layouts/*.ui.json`（含 15679 实时联调覆写）应用到全部当前激活窗口。"""
        lb = self._cached_layout_binding
        if lb is None:
            try:
                from ui.u18_layout_binding import ui_layout_binding as lb

                self._cached_layout_binding = lb
            except Exception:
                return 0

        changed = 0
        for key, raw in list(self._raw_windows.items()):
            data = lb.apply_to_window(key, raw)
            if self._windows.get(key) != data:
                self._windows[key] = data
                self._update_modal_tracking(key, data)
                self._dirty_win_ids.add(key)
                self._removed_win_ids.discard(key)
                changed += 1
        if changed:
            self._dirty = True
            self._sync_modal_select_lock()
        return changed

    def remove_window(self, win_id: str) -> None:
        key = str(win_id)
        self._raw_windows.pop(key, None)
        if key in self._windows:
            self._windows.pop(key, None)
            self._modal_win_ids.discard(key)
            self._window_json_cache.pop(key, None)
            self._dirty_win_ids.discard(key)
            self._removed_win_ids.add(key)
            self._dirty = True
            self._sync_modal_select_lock()

    def set_overlay_bars(self, bars: List[Dict[str, Any]]) -> None:
        if self._overlay_bars == bars:
            return
        self._overlay_bars = bars
        self._full_dirty = True
        self._dirty = True

    def set_world_bars(self, bars: List[Dict[str, Any]]) -> None:
        if self._world_bars == bars:
            return
        self._world_bars = bars
        packed: List[Tuple[int, float, float, float, float, float, int, int]] = []
        for b in bars[:256]:
            try:
                packed.append(
                    (
                        int(b.get("id", b.get("unit", 0))),
                        float(b.get("x", b.get("wx", 0.0))),
                        float(b.get("y", b.get("wy", 0.0))),
                        float(b.get("z", b.get("wz", 0.0))),
                        float(b.get("ratio", b.get("hp_ratio", 0.0))),
                        float(b.get("mp_ratio", 0.0)),
                        int(b.get("color_u32", 0xFFFFFFFF)),
                        int(b.get("flags", 0)),
                    )
                )
            except (TypeError, ValueError, OverflowError):
                continue
        self.submit_world_bars_bin(packed)
        self._full_dirty = True
        self._dirty = True

    def spawn_floating_text(
        self,
        wx: float,
        wy: float,
        wz: float,
        text: str,
        *,
        color: str = "#FFE066",
        duration: float = 1.0,
        crit: bool = False,
        flags: Optional[int] = None,
        scale: float = 0.0,
        vx: Optional[float] = None,
        vy: Optional[float] = None,
        vz: Optional[float] = None,
        gravity: float = -1.0,
        glow_color: str = "",
    ) -> bool:
        """在 C++ DX9 层生成 60FPS 3D 物理抛物线战斗飘字（支持单条覆写字号、初速度、重力与专属发光色）。"""
        if not self.is_loaded or not text:
            return False
        try:
            f_val = int(flags) if flags is not None else (1 if crit else 0)
            has_custom_vel = (vx is not None) or (vy is not None) or (vz is not None)
            if has_custom_vel:
                f_val |= 4
            if hasattr(self._dll, "w3ui_spawn_floating_text_ex"):
                glow_u32 = hex_to_abgr_u32(glow_color) if glow_color else 0
                return bool(
                    self._dll.w3ui_spawn_floating_text_ex(
                        float(wx), float(wy), float(wz),
                        str(text).encode("utf-8"),
                        hex_to_abgr_u32(color),
                        float(duration),
                        f_val,
                        float(scale),
                        float(vx or 0.0),
                        float(vy or 0.0),
                        float(vz or 0.0),
                        float(gravity),
                        glow_u32,
                    )
                )
            if hasattr(self._dll, "w3ui_spawn_floating_text"):
                return bool(
                    self._dll.w3ui_spawn_floating_text(
                        float(wx), float(wy), float(wz),
                        str(text).encode("utf-8"),
                        hex_to_abgr_u32(color),
                        float(duration),
                        f_val,
                    )
                )
            return False
        except Exception:
            return False

    def set_floating_text_style(
        self,
        *,
        scale_normal: float = 0.96,
        scale_crit: float = 1.32,
        scale_minor: float = 0.78,
        outline_px: float = 1.30,
        crit_outline_px: float = 1.80,
        gravity: float = 95.0,
        rise_speed: float = 140.0,
        spread_scale: float = 1.0,
        fade_start: float = 0.68,
        max_active: int = 160,
        crowd_threshold: int = 60,
        crit_glow_color: str = "#FF6E145F",
    ) -> None:
        """全局定制 3D 飘字样式、物理抛物线参数与拥堵降级策略（全图通用，无需重编 DLL）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_set_floating_text_style"):
            return
        try:
            self._dll.w3ui_set_floating_text_style(
                float(scale_normal), float(scale_crit), float(scale_minor),
                float(outline_px), float(crit_outline_px),
                float(gravity), float(rise_speed), float(spread_scale), float(fade_start),
                int(max_active), int(crowd_threshold),
                hex_to_abgr_u32(crit_glow_color) if crit_glow_color else 0,
            )
        except Exception:
            pass

    def clear_floating_texts(self) -> None:
        """立即清空 C++ 层当前所有在屏 3D 飘字（切场景/重开局用）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_clear_floating_texts"):
            return
        try:
            self._dll.w3ui_clear_floating_texts()
        except Exception:
            pass

    def trigger_shake(self, win_id: str, amplitude_px: float = 8.0, duration: float = 0.25) -> bool:
        """触发指定窗口的受击高频阻尼震动动画（Shake）。"""
        if not self.is_loaded or not win_id or not hasattr(self._dll, "w3ui_trigger_shake"):
            return False
        try:
            return bool(self._dll.w3ui_trigger_shake(str(win_id).encode("utf-8"), float(amplitude_px), float(duration)))
        except Exception:
            return False

    def spawn_ui_particles(
        self,
        x: float,
        y: float,
        *,
        count: int = 24,
        color: str = "#FFD044",
        speed: float = 190.0,
        duration: float = 0.95,
        style: int = 0,
    ) -> int:
        """在 1920×1080 屏幕空间生成 60FPS 2D 界面粒子（style: 0=径向火星爆发, 1=上升余烬, 2=光环冲击+火星）。"""
        if not self.is_loaded or count <= 0 or not hasattr(self._dll, "w3ui_spawn_ui_particles"):
            return 0
        try:
            return int(
                self._dll.w3ui_spawn_ui_particles(
                    float(x), float(y), int(count),
                    hex_to_abgr_u32(color), float(speed), float(duration), int(style),
                )
            )
        except Exception:
            return 0

    def submit_tracked_units_bin(self, units: List[Tuple[int, int, float, int]]) -> int:
        """Python 管规则（10Hz 注册白名单句柄/阵营色/高度/标志），DLL 每帧 60FPS 原生直读坐标与血蓝（支持 512 单位）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_set_tracked_units"):
            return 0
        n = min(len(units), 512)
        buf = self._tracked_unit_buf
        for i in range(n):
            hid, col_u32, z_off, flags = units[i]
            item = buf[i]
            item.handle_id = int(hid) & 0xFFFFFFFF
            item.color_u32 = int(col_u32) & 0xFFFFFFFF
            item.z_offset = float(z_off)
            item.flags = int(flags) & 0xFFFFFFFF
        return int(self._dll.w3ui_set_tracked_units(buf if n > 0 else None, n))

    def submit_world_bars_bin(self, bars: List[Tuple[int, float, float, float, float, float, int, int]]) -> int:
        """二进制直传 3D 头顶血蓝条（0 JSON 序列化，0 堆分配，< 2 微秒）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_submit_world_bars"):
            return 0
        n = min(len(bars), 256)
        buf = self._world_bar_buf
        for i in range(n):
            uid, wx, wy, wz, hr, mr, col_u32, flags = bars[i]
            item = buf[i]
            item.id = uid & 0xFFFFFFFF
            item.wx = wx
            item.wy = wy
            item.wz = wz
            item.ratio = hr
            item.mp_ratio = mr
            item.color_u32 = col_u32
            item.flags = flags
        return int(self._dll.w3ui_submit_world_bars(buf if n > 0 else None, n))

    def submit_minimap_dots_bin(self, dots: List[Tuple[float, float, float, int, int]]) -> int:
        """二进制直传小地图敌我点位（0 JSON 序列化，0 堆分配，< 1 微秒）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_submit_minimap_dots"):
            return 0
        n = min(len(dots), 512)
        buf = self._mm_dot_buf
        for i in range(n):
            nx, ny, radius, col_u32, flags = dots[i]
            item = buf[i]
            item.nx = nx
            item.ny = ny
            item.radius = radius
            item.color_u32 = col_u32
            item.flags = flags
        return int(self._dll.w3ui_submit_minimap_dots(buf if n > 0 else None, n))

    def load_cursor_pack(self, pack_or_path: Any) -> int:
        """加载外置光标资源包（传入 cursors.json 路径或状态字典），自动解析相对路径为绝对路径。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_set_cursor_pack_json"):
            return 0
        try:
            src_root = Path(__file__).resolve().parent.parent
            if isinstance(pack_or_path, (str, Path)):
                p = Path(pack_or_path)
                if not p.is_absolute():
                    p = src_root / p
                if not p.is_file():
                    return 0
                raw_dict = json.loads(p.read_text(encoding="utf-8"))
                base_dir = src_root
            elif isinstance(pack_or_path, dict):
                raw_dict = pack_or_path
                base_dir = src_root
            else:
                return 0
            resolved: Dict[str, Any] = {}
            for k, v in raw_dict.items():
                if not isinstance(v, dict):
                    continue
                item = dict(v)
                ic = str(item.get("icon", "") or "")
                if ic and not ic.lower().endswith(".blp"):
                    cand = Path(ic)
                    if not cand.is_absolute():
                        cand = base_dir / cand
                    if cand.is_file():
                        item["icon"] = str(cand)
                resolved[str(k)] = item
            payload = json.dumps(resolved, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            n = int(self._dll.w3ui_set_cursor_pack_json(payload))
            if n > 0:
                log_debug(f"[ImGuiBridge] 已加载外置光标资源包 ({n} 种状态)")
            return n
        except Exception as exc:
            log_warn(f"[ImGuiBridge] 加载外置光标资源包失败: {exc}")
            return 0

    def set_cursor(
        self,
        state: str = "normal",
        *,
        icon: str = "",
        carry_icon: str = "",
        size: float = 34.0,
        hot_x: float = 0.0,
        hot_y: float = 0.0,
        spin_speed: float = 0.0,
        tint: str = "#FFFFFFFF",
        enabled: bool = True,
    ) -> None:
        """设置全局原生 60FPS 光标状态与自定义 BLP/PNG 贴图（normal/hover/target/attack/carry/disabled）。"""
        cfg: Dict[str, Any] = {
            "enabled": bool(enabled),
            "state": str(state),
            "size": float(size),
            "hot_x": float(hot_x),
            "hot_y": float(hot_y),
            "spin_speed": float(spin_speed),
            "tint": str(tint),
        }
        if icon:
            cfg["icon"] = str(icon)
        if carry_icon:
            cfg["carry_icon"] = str(carry_icon)
        if cfg != self._cursor:
            self._cursor = cfg
            self._cursor_dirty = True
            self._dirty = True

    def set_input_guard_rects(self, rects_xywh: List[Tuple[float, float, float, float]]) -> int:
        """向 C++ WndProc 注册额外防穿透矩形（如底部 DzUI 物品栏/技能栏），彻底杜绝点击穿透。"""
        if not self.is_loaded:
            return 0
        n = len(rects_xywh)
        if n <= 0:
            return int(self._dll.w3ui_set_input_rects(None, 0))
        arr = (ctypes.c_float * (n * 4))()
        for i, (x, y, w, h) in enumerate(rects_xywh):
            arr[i * 4 + 0] = float(x)
            arr[i * 4 + 1] = float(y)
            arr[i * 4 + 2] = float(w)
            arr[i * 4 + 3] = float(h)
        return int(self._dll.w3ui_set_input_rects(arr, n))

    def set_style_rounding(self, win_rounding: float = 0.0, frame_rounding: float = 0.0) -> None:
        """动态调整全局窗口与控件圆角半径（0.0 = 锐利直角）。"""
        if self.is_loaded and hasattr(self._dll, "w3ui_set_style_rounding"):
            try:
                self._dll.w3ui_set_style_rounding(float(win_rounding), float(frame_rounding))
            except Exception:
                pass

    def _get_resident_cdecl_dll(self) -> Optional[Any]:
        if not self.is_resident_engine:
            return None
        cached = getattr(self, "_resident_cdecl_dll", None)
        if cached is not None:
            return cached
        cached = getattr(self, "_cdecl_engine_dll", None)
        if cached is not None:
            self._resident_cdecl_dll = cached
            return cached
        try:
            cached = load_resident_engine_dll(calling_convention="cdecl")
            self._cdecl_engine_dll = cached
            self._resident_cdecl_dll = cached
            return cached
        except Exception:
            return None

    def set_telemetry_overlay(self, enabled: bool) -> bool:
        """按需开关常驻 mmr_engine.dll 内置性能/内存遥测浮层（严格通过 cdecl 句柄调用 @247 mmr_w3ui_set_perf_hud_visible）。"""
        cdecl_eng = getattr(self, "_cdecl_engine_dll", None)
        if cdecl_eng is None:
            try:
                cdecl_eng = load_resident_engine_dll(calling_convention="cdecl")
                self._cdecl_engine_dll = cdecl_eng
            except Exception:
                cdecl_eng = None
        if cdecl_eng is None:
            return False
        for sym in ("mmr_w3ui_set_perf_hud_visible", "mmr_w3ui_set_telemetry_hud"):
            fn = getattr(cdecl_eng, sym, None)
            if fn is None:
                continue
            try:
                if hasattr(fn, "argtypes"):
                    try:
                        fn.argtypes = [ctypes.c_int]
                        fn.restype = ctypes.c_int
                    except Exception:
                        pass
                fn(1 if enabled else 0)
                return True
            except Exception:
                return False
        return False

    # Compatibility aliases retained for existing Studio callers.
    def set_telemetry_hud(self, mode: int) -> bool:
        m = max(0, min(2, int(mode)))
        self._telemetry_hud_mode = m
        cdecl_eng = self._get_resident_cdecl_dll()
        if cdecl_eng is not None:
            for sym in ("mmr_w3ui_set_perf_hud_visible", "mmr_w3ui_set_telemetry_hud"):
                fn = getattr(cdecl_eng, sym, None)
                if fn is None:
                    continue
                try:
                    fn.argtypes = [ctypes.c_int]
                    fn.restype = ctypes.c_int
                    return bool(fn(m))
                except Exception:
                    return False
        return True

    def get_telemetry_hud(self) -> int:
        cdecl_eng = self._get_resident_cdecl_dll()
        if cdecl_eng is not None:
            for sym in ("mmr_w3ui_get_perf_hud_visible", "mmr_w3ui_get_telemetry_hud"):
                fn = getattr(cdecl_eng, sym, None)
                if fn is None:
                    continue
                try:
                    fn.argtypes = []
                    fn.restype = ctypes.c_int
                    return int(fn())
                except Exception:
                    pass
        return int(getattr(self, "_telemetry_hud_mode", 0))

    def set_telemetry_hotkey(self, vk_code: int, mod_mask: int = 0) -> bool:
        cdecl_eng = getattr(self, "_cdecl_engine_dll", None)
        if cdecl_eng is None:
            try:
                cdecl_eng = load_resident_engine_dll(calling_convention="cdecl")
                self._cdecl_engine_dll = cdecl_eng
            except Exception:
                cdecl_eng = None
        if cdecl_eng is not None:
            fn = getattr(cdecl_eng, "mmr_w3ui_set_perf_hud_hotkey", None)
            if fn is not None:
                try:
                    fn.argtypes = [ctypes.c_uint32]
                    fn.restype = ctypes.c_int
                    return bool(fn(int(vk_code) & 0xFFFFFFFF))
                except Exception:
                    return False
            fn = getattr(cdecl_eng, "mmr_w3ui_set_telemetry_hotkey", None)
            if fn is not None:
                try:
                    fn.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
                    fn.restype = ctypes.c_int
                    return bool(fn(int(vk_code) & 0xFFFFFFFF, int(mod_mask) & 0xFFFFFFFF))
                except Exception:
                    return False
        return True

    set_perf_hud_visible = set_telemetry_hud
    get_perf_hud_visible = get_telemetry_hud
    set_perf_hud_hotkey = set_telemetry_hotkey

    def get_hidpi_stats(self) -> Dict[str, Any]:
        cdecl_eng = self._get_resident_cdecl_dll()
        fn = getattr(cdecl_eng, "mmr_w3ui_get_hidpi_stats", None) if cdecl_eng is not None else None
        if fn is not None:
            try:
                scale = ctypes.c_float(1.0)
                font_px = ctypes.c_float(18.0)
                vp_w = ctypes.c_uint32(1920)
                vp_h = ctypes.c_uint32(1080)
                rebuilds = ctypes.c_uint32(0)
                fn(
                    ctypes.byref(scale), ctypes.byref(font_px), ctypes.byref(vp_w),
                    ctypes.byref(vp_h), ctypes.byref(rebuilds),
                )
                return {
                    "dpi_scale": round(float(scale.value), 3),
                    "font_px": round(float(font_px.value), 1),
                    "vp_w": int(vp_w.value),
                    "vp_h": int(vp_h.value),
                    "font_rebuilds": int(rebuilds.value),
                }
            except Exception:
                pass
        return {"dpi_scale": 1.0, "font_px": 18.0, "vp_w": 1920, "vp_h": 1080, "font_rebuilds": 0}

    def set_theme(self, theme: Dict[str, Any]) -> bool:
        """通用主题热切换：支持 window_rounding/frame_rounding/border/padding/spacing/colors 全量动态配置（自动补齐暗金滚动条对比度）。"""
        if not self.is_loaded or not isinstance(theme, dict) or not hasattr(self._dll, "w3ui_set_theme_json"):
            return False
        try:
            payload = dict(theme)
            cols = dict(payload.get("colors") or {}) if isinstance(payload.get("colors"), dict) else {}
            for k, v in DEFAULT_SCROLLBAR_COLORS.items():
                cols.setdefault(k, v)
            for k, v in cols.items():
                payload.setdefault(k, v)
            payload["colors"] = cols
            raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            return bool(self._dll.w3ui_set_theme_json(raw))
        except Exception:
            return False

    def set_font(self, font_path: str = "", base_size: float = 17.0) -> bool:
        """热切换 TTF/TTC 字体文件与基准字号（空路径回退系统默认中文字体）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_set_font"):
            return False
        try:
            return bool(self._dll.w3ui_set_font(str(font_path or "").encode("utf-8"), float(base_size)))
        except Exception:
            return False

    def upsert_world_pin(
        self,
        pin_id: int,
        wx: float,
        wy: float,
        wz: float,
        text: str,
        *,
        bg_texture: str = "",
        icon_texture: str = "",
        action: str = "",
        text_color: str = "#E8CF96",
        border_color: str = "#C5A56AD2",
        scale: float = 0.0,
    ) -> bool:
        """创建或更新 3D 世界坐标高清底板铭牌（支持自定义底板图、小图标、点击回调与防重叠）。"""
        if not self.is_loaded:
            return False
        try:
            if hasattr(self._dll, "w3ui_upsert_world_pin_ex"):
                self._dll.w3ui_upsert_world_pin_ex(
                    int(pin_id) & 0xFFFFFFFF,
                    float(wx), float(wy), float(wz),
                    str(text or "").encode("utf-8"),
                    str(bg_texture or "").encode("utf-8"),
                    str(icon_texture or "").encode("utf-8"),
                    str(action or "").encode("utf-8"),
                    hex_to_abgr_u32(text_color),
                    hex_to_abgr_u32(border_color),
                    float(scale),
                )
                return True
            if hasattr(self._dll, "w3ui_upsert_world_pin"):
                self._dll.w3ui_upsert_world_pin(
                    int(pin_id) & 0xFFFFFFFF,
                    float(wx), float(wy), float(wz),
                    str(text or "").encode("utf-8"),
                    str(bg_texture or "").encode("utf-8"),
                    hex_to_abgr_u32(text_color),
                    hex_to_abgr_u32(border_color),
                )
                return True
            return False
        except Exception:
            return False

    def set_world_pin_style(
        self,
        *,
        font_scale: float = 0.86,
        pad_x: float = 10.0,
        pad_y: float = 3.5,
        rounding: float = 4.0,
        top_accent_h: float = 2.0,
        bg_color: str = "#101319E4",
        hover_bg_color: str = "#1C222EF2",
        hover_border_color: str = "#F0DAA0FF",
        anti_overlap: bool = True,
        max_overlap_layers: int = 6,
        default_bg_texture: str = "",
    ) -> None:
        """全局定制 3D 世界铭牌样式、防重叠策略与默认底板贴图（全图通用，无需重编 DLL）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_set_world_pin_style"):
            return
        try:
            self._dll.w3ui_set_world_pin_style(
                float(font_scale), float(pad_x), float(pad_y), float(rounding), float(top_accent_h),
                hex_to_abgr_u32(bg_color),
                hex_to_abgr_u32(hover_bg_color),
                hex_to_abgr_u32(hover_border_color),
                1 if anti_overlap else 0,
                int(max_overlap_layers),
                str(default_bg_texture or "").encode("utf-8"),
            )
        except Exception:
            pass

    def remove_world_pin(self, pin_id: int) -> None:
        if not self.is_loaded or not hasattr(self._dll, "w3ui_remove_world_pin"):
            return
        try:
            self._dll.w3ui_remove_world_pin(int(pin_id) & 0xFFFFFFFF)
        except Exception:
            pass

    def clear_world_pins(self) -> None:
        if not self.is_loaded or not hasattr(self._dll, "w3ui_clear_world_pins"):
            return
        try:
            self._dll.w3ui_clear_world_pins()
        except Exception:
            pass

    def register_world_label(
        self,
        label_id: int,
        text: str,
        *,
        bg_texture: str = "",
        text_color: str = "#E8CF96",
        border_color: str = "#C5A56AC8",
    ) -> None:
        """注册/更新通用 3D 投影铭牌（支持自定义底板图片路径，零 DLL 硬编码）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_register_world_label"):
            return
        try:
            self._dll.w3ui_register_world_label(
                int(label_id) & 0xFFFFFFFF,
                str(text or "").encode("utf-8"),
                str(bg_texture or "").encode("utf-8"),
                hex_to_abgr_u32(text_color),
                hex_to_abgr_u32(border_color),
            )
        except Exception:
            pass

    def set_world_bar_style(
        self,
        *,
        hero_w: float = 94.0,
        hero_h: float = 8.0,
        unit_w: float = 72.0,
        unit_h: float = 6.0,
        mp_h: float = 3.0,
        trail_speed: float = 5.0,
        hero_border_color: str = "#E1B94BD2",
    ) -> None:
        """配置 3D 头顶血条尺寸、蓝条厚度、白残影衰减速度与英雄金框颜色。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_set_world_bar_style"):
            return
        try:
            self._dll.w3ui_set_world_bar_style(
                float(hero_w), float(hero_h), float(unit_w), float(unit_h),
                float(mp_h), float(trail_speed), hex_to_abgr_u32(hero_border_color),
            )
        except Exception:
            pass

    def set_world_bar_tiers(self, tiers: Dict[int, Dict[str, Any]]) -> int:
        """以纯 JSON 配置下发各档 3D 头顶血条样式（宽高、边框、刻度线、低血告警阈值、悬停盒等）。"""
        if not self.is_loaded or not tiers or not hasattr(self._dll, "w3ui_set_world_bar_tiers_json"):
            return 0
        try:
            payload = {str(int(k)): v for k, v in tiers.items() if isinstance(v, dict)}
            raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            return int(self._dll.w3ui_set_world_bar_tiers_json(raw))
        except Exception:
            return 0

    def screen_flash(self, color: str = "#FF303088", duration: float = 0.45, mode: int = 1) -> bool:
        """触发全屏闪光（mode=0）或四边暗角预警呼吸（mode=1）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_screen_flash"):
            return False
        try:
            return bool(self._dll.w3ui_screen_flash(hex_to_abgr_u32(color), float(duration), int(mode)))
        except Exception:
            return False

    def set_minimap_camera(self, nx: float, ny: float, nw: float, nh: float) -> None:
        """更新小地图白色镜头视口框（归一化 0..1 中心坐标与宽高，nw<=0 隐藏）。"""
        if self.is_loaded and hasattr(self._dll, "w3ui_set_minimap_camera"):
            sig = (round(float(nx), 4), round(float(ny), 4), round(float(nw), 4), round(float(nh), 4))
            if getattr(self, "_last_minimap_cam_sig", None) == sig:
                return
            self._last_minimap_cam_sig = sig
            try:
                self._dll.w3ui_set_minimap_camera(float(nx), float(ny), float(nw), float(nh))
            except Exception:
                pass

    def set_world_wheel_capture(self, enabled: bool) -> None:
        """开关 3D 战场鼠标滚轮拦截（开启时滚轮仅上报 sys:cam_wheel 调视角高低，不透传给魔兽原生镜头）。"""
        if self.is_loaded and hasattr(self._dll, "w3ui_set_world_wheel_capture"):
            try:
                self._dll.w3ui_set_world_wheel_capture(1 if enabled else 0)
            except Exception:
                pass

    @staticmethod
    def _world_click_mask_to_dll_mode(mask: int) -> int:
        m = int(mask) & 3
        if m == 3:
            return 1  # 兼容旧布尔语义：左+右双键
        if m == 1:
            return 2  # 仅拦截左键
        if m == 2:
            return 3  # 仅拦截右键
        return 0

    @property
    def is_world_click_captured(self) -> bool:
        return self._world_click_captured

    @property
    def world_click_capture_mask(self) -> int:
        """当前 3D 战场点击拦截位掩码（0=关闭, 1=仅左键, 2=仅右键, 3=左+右键）。"""
        return self._world_click_capture_mask

    def set_world_click_capture(
        self,
        enabled: bool,
        *,
        source: str = "default",
        buttons: str = "both",
    ) -> None:
        """源头开关 3D 战场左/右键原生消息拦截（支持按 source 与 left/right/both 独立持有，避免左键确认指令后误吞首次右键）。"""
        key = str(source or "default")
        if enabled:
            b = str(buttons or "both").strip().lower()
            src_mask = 1 if b == "left" else (2 if b == "right" else 3)
            self._world_click_capture_sources[key] = src_mask
        else:
            self._world_click_capture_sources.pop(key, None)
        combined = 0
        for m in self._world_click_capture_sources.values():
            combined |= int(m) & 3
        if combined == self._world_click_capture_mask:
            return
        self._world_click_capture_mask = combined
        self._world_click_captured = combined != 0
        if self.is_loaded and hasattr(self._dll, "w3ui_set_world_click_capture"):
            try:
                self._dll.w3ui_set_world_click_capture(self._world_click_mask_to_dll_mode(combined))
            except Exception:
                pass

    @staticmethod
    def _key_to_vk(key: Any) -> int:
        if isinstance(key, int):
            return key if 1 <= key <= 255 else 0
        s = str(key or "").strip().upper()
        if not s:
            return 0
        if len(s) == 1:
            code = ord(s)
            if (0x30 <= code <= 0x39) or (0x41 <= code <= 0x5A):
                return code
        named = {
            "TAB": 0x09, "ENTER": 0x0D, "RETURN": 0x0D, "ESC": 0x1B, "ESCAPE": 0x1B,
            "SPACE": 0x20, "BACKSPACE": 0x08, "DELETE": 0x2E, "DEL": 0x2E,
            "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75,
            "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
        }
        return named.get(s, 0)

    def set_blocked_hotkeys(self, keys: Optional[List[Any]] = None) -> int:
        """动态配置 C++ WndProc 拦截透传给 Game.dll 的指令/技能热键表（None 恢复魔兽默认 14 键，[] 关闭全部热键拦截）。"""
        if keys is None:
            self._blocked_hotkeys_vks = None
            if self.is_loaded and hasattr(self._dll, "w3ui_set_blocked_hotkeys"):
                try:
                    return int(self._dll.w3ui_set_blocked_hotkeys(None, -1))
                except Exception:
                    return 0
            return 14
        vks: List[int] = []
        seen: set[int] = set()
        for k in keys:
            vk = self._key_to_vk(k)
            if 1 <= vk <= 255 and vk not in seen:
                seen.add(vk)
                vks.append(vk)
        tup = tuple(vks)
        if tup == self._blocked_hotkeys_vks and self.is_loaded:
            return len(tup)
        self._blocked_hotkeys_vks = tup
        if self.is_loaded and hasattr(self._dll, "w3ui_set_blocked_hotkeys"):
            try:
                if tup:
                    arr = (ctypes.c_uint8 * len(tup))(*tup)
                    return int(self._dll.w3ui_set_blocked_hotkeys(arr, len(tup)))
                return int(self._dll.w3ui_set_blocked_hotkeys(None, 0))
            except Exception:
                return 0
        return len(tup)

    def set_space_focus_enabled(self, enabled: bool) -> None:
        """动态开关 C++ WndProc 空格键聚焦英雄事件上报（sys:space_focus）。"""
        flag = bool(enabled)
        if flag == self._space_focus_enabled and self.is_loaded:
            return
        self._space_focus_enabled = flag
        if self.is_loaded and hasattr(self._dll, "w3ui_set_space_focus_enabled"):
            try:
                self._dll.w3ui_set_space_focus_enabled(1 if flag else 0)
            except Exception:
                pass

    def set_chat_open(self, is_open: bool) -> None:
        """同步魔兽原生聊天框开关态到 C++ WndProc（保证聊天打字永不被指令热键拦截）。"""
        flag = bool(is_open)
        if flag == self._chat_open_sent:
            return
        self._chat_open_sent = flag
        if self.is_loaded and hasattr(self._dll, "w3ui_set_chat_open"):
            try:
                self._dll.w3ui_set_chat_open(1 if flag else 0)
            except Exception:
                pass

    def clear_textures(self) -> None:
        """主动释放 C++ LRU 纹理缓存（切换大场景或内存回收时调用）。"""
        if self.is_loaded and hasattr(self._dll, "w3ui_clear_textures"):
            try:
                self._dll.w3ui_clear_textures()
            except Exception:
                pass

    def get_perf_stats(self) -> Dict[str, Any]:
        """获取实时渲染耗时、JSON 解析耗时、进程内存、纹理显存与顶点数遥测快照。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_get_perf_stats"):
            return {}
        try:
            n = int(self._dll.w3ui_get_perf_stats(self._stats_buf, len(self._stats_buf)))
            if n > 0:
                return json.loads(self._stats_buf.value.decode("utf-8", errors="ignore"))
        except Exception:
            pass
        return {}

    def decode_image_test(self, path: str) -> Tuple[int, int, int]:
        """测试 BLP1/BLP2/PNG/JPG 或魔兽 MPQ 路径解码，返回 (width, height, rgba_bytes)。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_decode_image_test"):
            return (0, 0, 0)
        w = ctypes.c_int(0)
        h = ctypes.c_int(0)
        sz = int(self._dll.w3ui_decode_image_test(path.encode("utf-8"), ctypes.byref(w), ctypes.byref(h)))
        return (w.value, h.value, sz)

    def build_scene_json(self) -> str:
        payload = {
            "windows": list(self._windows.values()),
            "overlay_bars": self._overlay_bars,
            "world_bars": self._world_bars,
            "cursor": self._cursor,
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    def set_world_indicator(
        self,
        kind: str | int,
        *,
        slot: int = 0,
        ox: float = 0.0,
        oy: float = 0.0,
        oz: float = 0.0,
        tx: float = 0.0,
        ty: float = 0.0,
        tz: float = 0.0,
        radius: float = 250.0,
        param: float = 0.0,
        color: str = "#66FFAA",
    ) -> bool:
        """在魔兽 3D 战场地面直接绘制 60FPS 原生指示器（slot: 0=技能, 1=掉落物, 2=建造网格, 3..15=预警; kind: circle/ring/line/cone/box）。"""
        if not self.is_loaded:
            return False
        kind_map = {"off": 0, "circle": 1, "aoe": 1, "ring": 2, "line": 3, "cone": 4, "box": 5}
        k = kind_map.get(str(kind).lower(), 0) if isinstance(kind, str) else int(kind)
        if k <= 0:
            self.clear_world_indicator(slot=slot)
            return True
        try:
            col_u32 = hex_to_abgr_u32(color, fallback=0xFFAAFF66)
            if hasattr(self._dll, "w3ui_set_world_indicator_slot"):
                self._dll.w3ui_set_world_indicator_slot(
                    int(slot), int(k),
                    float(ox), float(oy), float(oz),
                    float(tx), float(ty), float(tz),
                    float(radius), float(param),
                    col_u32,
                )
                return True
            if int(slot) == 0 and hasattr(self._dll, "w3ui_set_world_indicator"):
                self._dll.w3ui_set_world_indicator(
                    int(k),
                    float(ox), float(oy), float(oz),
                    float(tx), float(ty), float(tz),
                    float(radius), float(param),
                    col_u32,
                )
                return True
            return False
        except Exception:
            return False

    def clear_world_indicator(self, slot: int = 0) -> None:
        """隐藏指定槽位的 3D 战场地面指示器（同时清空该槽位的自定义绘制图元）。"""
        if not self.is_loaded:
            return
        try:
            if hasattr(self._dll, "w3ui_clear_world_indicator_slot"):
                self._dll.w3ui_clear_world_indicator_slot(int(slot))
            elif int(slot) == 0 and hasattr(self._dll, "w3ui_clear_world_indicator"):
                self._dll.w3ui_clear_world_indicator()
        except Exception:
            pass

    def set_world_height_patch(
        self,
        min_x: float,
        min_y: float,
        step: float,
        cols: int,
        rows: int,
        heights: Any,
    ) -> int:
        """向 C++ 3D 指示器上传规则地形高度场（支持 float32 array 零拷贝指针直传，避免列表拆包分配）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_set_world_height_patch"):
            return 0
        c, r = int(cols), int(rows)
        n = c * r
        if c < 2 or r < 2 or n <= 0 or len(heights) < n:
            return 0
        try:
            if isinstance(heights, _array.array) and heights.typecode == "f":
                ptr = ctypes.cast(heights.buffer_info()[0], ctypes.POINTER(ctypes.c_float))
                return int(self._dll.w3ui_set_world_height_patch(
                    float(min_x), float(min_y), float(step), c, r, ptr
                ))
            if n <= len(self._hp_float_buf):
                buf = self._hp_float_buf
            else:
                buf = (ctypes.c_float * n)()
            for i in range(n):
                buf[i] = float(heights[i])
            return int(self._dll.w3ui_set_world_height_patch(
                float(min_x), float(min_y), float(step), c, r, buf
            ))
        except Exception:
            return 0

    def clear_world_height_patch(self) -> None:
        """清空 C++ 地形高度场缓存。"""
        self._last_hp_bounds = None
        if not self.is_loaded or not hasattr(self._dll, "w3ui_clear_world_height_patch"):
            return
        try:
            self._dll.w3ui_clear_world_height_patch()
        except Exception:
            pass

    def sync_world_height_patch(
        self,
        min_x: float,
        min_y: float,
        max_x: float,
        max_y: float,
        *,
        step: float = 64.0,
        pad: float = 256.0,
        force: bool = False,
    ) -> bool:
        """按需同步覆盖目标世界矩形的地形高度块（若上次上传的高度块已完整覆盖且缓存版本未变则 O(1) 跳过）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_set_world_height_patch"):
            return False
        x0, x1 = min(float(min_x), float(max_x)), max(float(min_x), float(max_x))
        y0, y1 = min(float(min_y), float(max_y)), max(float(min_y), float(max_y))
        try:
            from core.m18_terrain import terrain

            ver = int(getattr(terrain, "height_cache_version", 0))
            last = self._last_hp_bounds
            if (
                not force
                and last is not None
                and last[4] == ver
                and x0 >= last[0]
                and y0 >= last[1]
                and x1 <= last[2]
                and y1 <= last[3]
            ):
                return True
            span = max(x1 - x0, y1 - y0, 256.0)
            use_pad = max(float(pad), span * 0.35)
            ox, oy, act_step, cols, rows, heights = terrain.sample_height_patch(
                x0, y0, x1, y1, step=float(step), pad=use_pad, max_dim=37
            )
            uploaded = self.set_world_height_patch(ox, oy, act_step, cols, rows, heights)
            if uploaded > 0:
                self._last_hp_bounds = (
                    ox,
                    oy,
                    ox + (cols - 1) * act_step,
                    oy + (rows - 1) * act_step,
                    ver,
                )
                return True
        except Exception:
            pass
        return False

    def set_world_custom_draw(self, commands: Any, *, slot: int = 0) -> int:
        """向指定槽位提交自定义 3D 世界地面绘制图元（实机自动走零 JSON POD 二进制快通道，降级走 JSON）。"""
        if not self.is_loaded:
            return 0
        cmds = getattr(commands, "commands", commands)
        if not cmds:
            self.clear_world_custom_draw(slot=slot)
            return 0
        use_bin = self._has_custom_bin_api or ("w3ui_set_world_custom_bin_slot" in type(self._dll).__dict__)
        if use_bin:
            return self._submit_world_custom_bin(cmds, int(slot))
        if not hasattr(self._dll, "w3ui_set_world_custom_draw_slot"):
            return 0
        try:
            raw = json.dumps(list(cmds), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            return int(self._dll.w3ui_set_world_custom_draw_slot(int(slot), raw))
        except Exception:
            return 0

    def _submit_world_custom_bin(self, cmds: Any, slot: int) -> int:
        """零 JSON、零临时堆分配打包自定义 3D 图元到预分配 ctypes POD 缓冲并直传 C++。"""
        cmd_buf = self._custom_cmd_buf
        pt_buf = self._custom_pt_buf
        c_idx = 0
        p_idx = 0
        str_chunks: List[bytes] = []
        str_off = 0
        type_map = _CUSTOM_TYPE_MAP
        col_fn = hex_to_abgr_u32
        try:
            for item in cmds:
                if c_idx >= 256:
                    break
                if not isinstance(item, dict):
                    continue
                tcode = type_map.get(item.get("type", ""), 0)
                if not tcode:
                    continue
                dst = cmd_buf[c_idx]
                dst.type = tcode
                fl = 0
                if item.get("closed"):
                    fl |= 1
                if item.get("pulse"):
                    fl |= 2
                if item.get("centered"):
                    fl |= 4
                if item.get("arrow"):
                    fl |= 8
                if item.get("flow") or item.get("sweep"):
                    fl |= 16
                if item.get("explicit_z"):
                    fl |= 32
                dst.flags = fl
                seg = int(item.get("segments", 0) or 0)
                dst.segments = 0 if seg < 0 else (255 if seg > 255 else seg)

                x0 = float(item.get("x", item.get("x0", 0.0)))
                y0 = float(item.get("y", item.get("y0", 0.0)))
                z0 = float(item.get("z", item.get("z0", 0.0)))
                dst.x0 = x0
                dst.y0 = y0
                dst.z0 = z0
                dst.x1 = float(item.get("x1", 0.0))
                dst.y1 = float(item.get("y1", 0.0))
                dst.z1 = float(item.get("z1", z0))

                if tcode == 8:  # rect
                    dst.radius = float(item.get("length", 200.0))
                    dst.inner_radius = float(item.get("width", 80.0))
                elif tcode == 9:  # quad_image
                    w = float(item.get("width", item.get("size", 256.0)))
                    dst.radius = w
                    dst.inner_radius = float(item.get("height", w))
                else:
                    dst.radius = float(item.get("radius", item.get("outer_radius", item.get("length", item.get("width", 0.0)))))
                    dst.inner_radius = float(item.get("inner_radius", item.get("width", item.get("height", 0.0))))

                dst.angle_deg = float(item.get("angle_deg", item.get("dir_deg", item.get("start_deg", 0.0))))
                dst.param_deg = float(item.get("half_angle_deg", item.get("end_deg", 30.0)))
                dst.thickness = float(item.get("thickness", 2.5))
                dst.z_offset = float(item.get("z_offset", 18.0))
                dst.dash_len = float(item.get("dash_len", 0.0))
                dst.gap_len = float(item.get("gap_len", 0.0))
                dst.rotate_speed = float(item.get("rotate_speed", 0.0))
                dst.font_size = float(item.get("font_size", 15.0))

                fc = item.get("fill_color")
                dst.fill_col = int(fc) & 0xFFFFFFFF if isinstance(fc, int) else (col_fn(fc, 0) if fc else 0)
                def_sc = 0xFFFFFFFF if tcode == 9 else 0xFF66FFAA
                sc = item.get("stroke_color")
                if sc is None:
                    sc = item.get("color")
                if sc is None:
                    sc = item.get("tint")
                dst.stroke_col = int(sc) & 0xFFFFFFFF if isinstance(sc, int) else (col_fn(sc, def_sc) if sc else def_sc)
                bc = item.get("bg_color")
                dst.bg_col = int(bc) & 0xFFFFFFFF if isinstance(bc, int) else (col_fn(bc, 0) if bc else 0)

                pts = item.get("points")
                if pts:
                    dst.pt_offset = p_idx
                    cnt = 0
                    for p in pts:
                        if cnt >= 128 or p_idx >= 4096:
                            break
                        lp = len(p)
                        if lp >= 2:
                            pd = pt_buf[p_idx]
                            pd.x = float(p[0])
                            pd.y = float(p[1])
                            if lp >= 3:
                                pd.z = float(p[2])
                                pd.has_z = 1
                            else:
                                pd.z = z0
                                pd.has_z = 0
                            p_idx += 1
                            cnt += 1
                    dst.pt_count = cnt
                else:
                    dst.pt_offset = 0
                    dst.pt_count = 0

                sval = item.get("text") or item.get("texture") or item.get("image") or ""
                if sval:
                    sb = str(sval).encode("utf-8")[:4096]
                    if str_off + len(sb) + 1 <= 32768:
                        dst.str_offset = str_off
                        dst.str_len = len(sb)
                        str_chunks.append(sb)
                        str_chunks.append(b"\x00")
                        str_off += len(sb) + 1
                    else:
                        dst.str_offset = 0
                        dst.str_len = 0
                else:
                    dst.str_offset = 0
                    dst.str_len = 0
                c_idx += 1

            blob = b"".join(str_chunks) if str_chunks else b""
            return int(self._dll.w3ui_set_world_custom_bin_slot(
                slot,
                cmd_buf,
                c_idx,
                pt_buf if p_idx > 0 else None,
                p_idx,
                blob if blob else None,
                len(blob),
            ))
        except Exception:
            return 0

    def clear_world_custom_draw(self, slot: int = 0) -> None:
        """清空指定槽位的自定义 3D 世界地面绘制图元（不影响该槽位内置指示器）。"""
        if not self.is_loaded or not hasattr(self._dll, "w3ui_clear_world_custom_draw_slot"):
            return
        try:
            self._dll.w3ui_clear_world_custom_draw_slot(int(slot))
        except Exception:
            pass

    def preload_textures(self, paths: List[str]) -> int:
        """将常用 UI 贴图路径投递至 C++ 后台解码线程预热（主线程 0 阻塞，避免首帧弹出闪白/卡顿）。"""
        if not self.is_loaded or not paths or not hasattr(self._dll, "w3ui_preload_textures"):
            return 0
        try:
            raw = json.dumps([str(p) for p in paths if p], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            return int(self._dll.w3ui_preload_textures(raw))
        except Exception:
            return 0

    def flush(self) -> bool:
        if not self._dirty:
            return False
        self._dirty = False
        self._sync_modal_select_lock()
        if not self.is_loaded:
            self._dirty_win_ids.clear()
            self._removed_win_ids.clear()
            self._cursor_dirty = False
            self._full_dirty = False
            return False
        try:
            # 优先走按窗口增量更新（只序列化与编译本帧变脏的窗口，0 未变窗口开销）
            if not self._full_dirty and hasattr(self._dll, "w3ui_upsert_window") and hasattr(self._dll, "w3ui_remove_window"):
                for wid in list(self._removed_win_ids):
                    self._window_json_cache.pop(wid, None)
                    self._dll.w3ui_remove_window(wid.encode("utf-8"))
                self._removed_win_ids.clear()
                for wid in list(self._dirty_win_ids):
                    spec = self._windows.get(wid)
                    if spec is not None:
                        raw_w = json.dumps(spec, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                        if self._window_json_cache.get(wid) != raw_w:
                            self._window_json_cache[wid] = raw_w
                            self._dll.w3ui_upsert_window(wid.encode("utf-8"), raw_w)
                self._dirty_win_ids.clear()
                if self._cursor_dirty and hasattr(self._dll, "w3ui_set_cursor_json"):
                    raw_c = json.dumps(self._cursor, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                    self._dll.w3ui_set_cursor_json(raw_c)
                    self._cursor_dirty = False
                return True

            self._full_dirty = False
            self._dirty_win_ids.clear()
            self._removed_win_ids.clear()
            self._window_json_cache.clear()
            self._cursor_dirty = False
            raw = self.build_scene_json().encode("utf-8")
            return bool(self._dll.w3ui_submit_scene(raw))
        except Exception:
            return False

    def dispatch_event(self, event_str: str) -> None:
        for prefix, fn in list(self._handlers):
            if not prefix or event_str.startswith(prefix):
                try:
                    fn(event_str)
                except Exception:
                    pass

    def _on_poll_tick(self, _t: Any = None) -> None:
        if not self.is_loaded:
            return
        try:
            get_be = self._cached_get_ui_backend
            if get_be is None:
                from ui.u03_backend import get_ui_backend as get_be

                self._cached_get_ui_backend = get_be
            be = get_be()
            is_chat = getattr(be, "is_chat_open", None)
            if callable(is_chat):
                self.set_chat_open(bool(is_chat()))
        except Exception:
            pass
        try:
            lb = self._cached_layout_binding
            if lb is None:
                from ui.u18_layout_binding import ui_layout_binding as lb

                self._cached_layout_binding = lb
            if lb.poll_hot_reload():
                self.reapply_layouts()
        except Exception:
            pass
        if self._dirty:
            self.flush()
        poll_fn = self._dll.w3ui_poll_event
        ev_buf = self._event_buf
        ev_cap = len(ev_buf)
        for _ in range(16):
            n = int(poll_fn(ev_buf, ev_cap))
            if n <= 0:
                break
            ev = ev_buf.value.decode("utf-8", errors="ignore")
            if ev:
                self.dispatch_event(ev)


imgui_overlay = ImGuiOverlayBridge()

__all__ = [
    "ImGuiLayer", "ImGuiOverlayBridge", "imgui_overlay", "WorldBarBin", "MinimapDotBin",
    "TrackedUnitBin", "WorldPt3Bin", "WorldCustomCmdBin", "estimate_cjk_pill_width",
    "hex_to_abgr_u32", "DEFAULT_SCROLLBAR_COLORS",
]
