# -*- coding: utf-8 -*-
"""
ui/u14_imgui_bridge.py — 32 位 Dear ImGui (DX9 + OpenGL2) 原生 DLL 桥接层（通用引擎框架层）

特性：
1. 纯通用引擎层（零游戏业务耦合），优先定位统一引擎 `mmr_engine.dll`（兼容回退 `war3_imgui.dll`）；
2. 32 位魔兽实机环境自动挂载 DX9 / OpenGL 双后端 + Win32 `WndProc` 源头输入拦截（0 穿透、0 丢选区）；
3. 离线 64 位 Python 单测环境自动静默降级，不报错、不影响现有单测；
4. 双缓冲声明式场景提交（`set_window` / `remove_window` / `set_overlay_bars`）+ 20ms 事件轮询回传，绝不在渲染线程回调 Python（零 GIL 死锁风险）。
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.m01_platform import cj, in_war3, log_info, log_warn
from core.m05_timer import FrameTimer, loop as timer_loop
from core.m22_native_dll import find_native_dll, load_first_native_dll

ActionHandler = Callable[[str], None]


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


_ABGR_CACHE: Dict[str, int] = {}

DEFAULT_SCROLLBAR_COLORS: Dict[str, str] = {
    "scrollbar_bg": "#0E1016D4",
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
            px += fs * 1.10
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
    """mmr_engine.dll (w3ui_*) 的 Python 权威桥接单例。"""

    def __init__(self) -> None:
        self._dll: Any = None
        self._inited: bool = False
        self._backend_mask: int = 0  # 1=DX9, 2=OpenGL, 3=Both
        self._windows: Dict[str, Dict[str, Any]] = {}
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
        self._world_bar_buf = (WorldBarBin * 256)()
        self._tracked_unit_buf = (TrackedUnitBin * 512)()
        self._mm_dot_buf = (MinimapDotBin * 512)()
        self._has_native_unit_reader: bool = False
        self._modal_select_blocked: bool = False

    @property
    def is_loaded(self) -> bool:
        return self._dll is not None and self._inited

    @property
    def is_resident_engine(self) -> bool:
        return self.is_loaded and hasattr(self._dll, "mmr_engine_get_abi_version")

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

    @property
    def has_modal(self) -> bool:
        return any(
            bool(w.get("visible", True)) and bool(w.get("modal_dim", False) or w.get("modal", False))
            for w in self._windows.values()
        )

    def _sync_modal_select_lock(self) -> None:
        want = self.is_loaded and self.has_modal
        if want == self._modal_select_blocked:
            return
        self._modal_select_blocked = want
        if in_war3() and cj is not None:
            try:
                # 模态弹窗期间已由常驻 mmr_engine.dll (mmr_w3ui) HookedWndProc 100% 吞掉鼠键，切勿调用 EnableSelect(False) 导致关闭商店后丢失选区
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

        dll, dll_path = load_first_native_dll(
            ("mmr_engine.dll", "war3_imgui.dll"),
            calling_convention="stdcall",
            force=force,
            required_exports=("w3ui_init",),
        )
        if dll is None or dll_path is None:
            if force:
                self._inited = False
            return False

        try:
            required = ("w3ui_shutdown", "w3ui_is_ready", "w3ui_get_backend", "w3ui_wants_mouse", "w3ui_submit_scene", "w3ui_poll_event", "w3ui_set_input_rects")
            if any(not hasattr(dll, name) for name in required):
                self._inited = False
                return False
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
            if hasattr(dll, "w3ui_set_world_bar_style"):
                dll.w3ui_set_world_bar_style.argtypes = [
                    ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                    ctypes.c_float, ctypes.c_float, ctypes.c_uint32,
                ]
                dll.w3ui_set_world_bar_style.restype = None
            if hasattr(dll, "w3ui_screen_flash"):
                dll.w3ui_screen_flash.argtypes = [ctypes.c_uint32, ctypes.c_float, ctypes.c_int]
                dll.w3ui_screen_flash.restype = ctypes.c_int
            if hasattr(dll, "w3ui_set_minimap_camera"):
                dll.w3ui_set_minimap_camera.argtypes = [
                    ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float,
                ]
                dll.w3ui_set_minimap_camera.restype = None

            mask = int(dll.w3ui_init())
            if mask <= 0:
                log_warn("[ImGuiBridge] 未检测到 DX9/OpenGL 渲染器，自动降级使用原生 DzUI")
                return False

            self._dll = dll
            self._backend_mask = mask
            self._has_native_unit_reader = bool(
                hasattr(dll, "w3ui_has_native_unit_reader") and int(dll.w3ui_has_native_unit_reader()) != 0
            )
            self._poll_timer = timer_loop(20, self._on_poll_tick)
            engine_kind = "resident mmr_engine.dll" if self.is_resident_engine else dll_path.name
            log_info(
                f"[ImGuiBridge] {engine_kind} 加载成功 (mask={mask}, native_unit_reader={self._has_native_unit_reader}, 路径={dll_path.name})"
            )
            # 第 0 毫秒提前隐藏魔兽原生控制台与上下黑边，根治进图第一帧闪一下原生石雕
            try:
                from core.m01_platform import japi
                from ui.u03_backend import get_ui_backend

                if japi is not None:
                    if callable(getattr(japi, "DzFrameEditBlackBorders", None)):
                        japi.DzFrameEditBlackBorders(0.0, 0.0)
                    if callable(getattr(japi, "DzFrameHideInterface", None)):
                        japi.DzFrameHideInterface()
                get_ui_backend().hide_native_command_bar()
            except Exception:
                pass
            # 自动加载外置光标资源包 assets/cursors/cursors.json（发布版优先读取 WAR3PY_ASSETS_DIR）
            _env_assets = os.environ.get("WAR3PY_ASSETS_DIR", "").strip()
            default_pack = (
                (Path(_env_assets) / "cursors" / "cursors.json")
                if _env_assets
                else (Path(__file__).resolve().parent.parent / "assets" / "cursors" / "cursors.json")
            )
            if default_pack.is_file():
                self.load_cursor_pack(default_pack)
            try:
                from core.m05_timer import wait as timer_wait

                def _diag_1500ms(_t: Any = None) -> None:
                    if not self.is_loaded:
                        return
                    st = self.get_perf_stats()
                    if not st or int(st.get("backend", self._backend_mask)) == 0 or int(st.get("vtx_count", 0)) == 0:
                        log_warn(f"[ImGuiBridge] 1.5s 渲染诊断: {st}")

                timer_wait(1500, _diag_1500ms)
            except Exception:
                pass
            return True
        except Exception as exc:
            log_warn(f"[ImGuiBridge] 加载 {dll_path.name if dll_path else 'mmr_engine.dll'} 失败（已降级 DzUI）: {exc}")
            self._dll = None
            return False

    def shutdown(self) -> None:
        if self._poll_timer is not None:
            self._poll_timer.remove()
            self._poll_timer = None
        if self._modal_select_blocked and in_war3() and cj is not None:
            try:
                if hasattr(cj, "EnableDragSelect"):
                    cj.EnableDragSelect(True, True)
            except Exception:
                pass
        if self._dll is not None:
            try:
                # W2-ABI-B1: 常驻 mmr_engine.dll（含 mmr_engine_get_abi_version）跨局严禁拆毁 D3D9 钩子：
                # 1) Wave 2 v0.4.0 走 @246 __cdecl mmr_w3ui_reset_match_state
                # 2) 若测试/自定义桩提供 w3ui_reset_match_state 则调用
                # 3) 旧版 v0.3.0 常驻引擎退化为逐窗 w3ui_remove_window + w3ui_clear_textures，永不调 w3ui_shutdown
                if hasattr(self._dll, "mmr_engine_get_abi_version"):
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
                else:
                    self._dll.w3ui_shutdown()
            except Exception:
                pass
            self._dll = None
        self._inited = False
        self._backend_mask = 0
        self._has_native_unit_reader = False
        self._modal_select_blocked = False
        self._dirty = False
        self._cursor_dirty = True
        self._full_dirty = False
        self._cursor = {"enabled": True, "state": "normal", "size": 34.0}
        self._windows.clear()
        self._overlay_bars.clear()
        self._world_bars.clear()
        self._dirty_win_ids.clear()
        self._removed_win_ids.clear()
        self._handlers.clear()

    def on_action(self, prefix: str, handler: ActionHandler) -> None:
        self._handlers.append((str(prefix), handler))

    def off_action(self, handler: ActionHandler) -> None:
        self._handlers = [(p, h) for p, h in self._handlers if h is not handler]

    def set_window(self, win_id: str, spec: Dict[str, Any]) -> None:
        key = str(win_id)
        data = dict(spec)
        data["id"] = key
        if self._windows.get(key) == data:
            return
        self._windows[key] = data
        self._dirty_win_ids.add(key)
        self._removed_win_ids.discard(key)
        self._dirty = True
        self._sync_modal_select_lock()

    def remove_window(self, win_id: str) -> None:
        key = str(win_id)
        if key in self._windows:
            self._windows.pop(key, None)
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
        packed = []
        for b in bars[:256]:
            try:
                packed.append((int(b.get("id", b.get("unit", 0))), float(b.get("x", b.get("wx", 0.0))), float(b.get("y", b.get("wy", 0.0))), float(b.get("z", b.get("wz", 0.0))), float(b.get("ratio", b.get("hp_ratio", 0.0))), float(b.get("mp_ratio", 0.0)), int(b.get("color_u32", 0xFFFFFFFF)), int(b.get("flags", 0))))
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
    ) -> bool:
        """在 C++ DX9 层生成 60FPS 3D 物理抛物线战斗飘字（突破魔兽 100 个 TextTag 上限）。"""
        if not self.is_loaded or not text or not hasattr(self._dll, "w3ui_spawn_floating_text"):
            return False
        try:
            return bool(
                self._dll.w3ui_spawn_floating_text(
                    float(wx), float(wy), float(wz),
                    str(text).encode("utf-8"),
                    hex_to_abgr_u32(color),
                    float(duration),
                    1 if crit else 0,
                )
            )
        except Exception:
            return False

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
                log_info(f"[ImGuiBridge] 已加载外置光标资源包 ({n} 种状态)")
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

    def set_theme(self, theme: Dict[str, Any]) -> bool:
        """通用主题热切换：兼容顶层与 colors 嵌套色表，自动补齐高对比度暗金滚动条配色。"""
        if not self.is_loaded or not isinstance(theme, dict) or not hasattr(self._dll, "w3ui_set_theme_json"):
            return False
        try:
            merged = dict(theme)
            colors = dict(merged.get("colors") or {}) if isinstance(merged.get("colors"), dict) else {}
            for k, v in DEFAULT_SCROLLBAR_COLORS.items():
                colors.setdefault(k, v)
            merged["colors"] = colors
            # 同步展平颜色键至根级，确保兼容只读根级颜色键的 mmr_w3ui v0.3.0 与读 colors 嵌套的 v0.4.0
            for ck, cv in colors.items():
                merged.setdefault(ck, cv)
            raw = json.dumps(merged, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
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
            try:
                self._dll.w3ui_set_minimap_camera(float(nx), float(ny), float(nw), float(nh))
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
            buf = ctypes.create_string_buffer(1024)
            n = int(self._dll.w3ui_get_perf_stats(buf, len(buf)))
            if n > 0:
                return json.loads(buf.value.decode("utf-8", errors="ignore"))
        except Exception:
            pass
        return {}

    def _get_resident_cdecl_dll(self) -> Optional[Any]:
        if not self.is_resident_engine:
            return None
        cached = getattr(self, "_resident_cdecl_dll", None)
        if cached is not None:
            return cached
        try:
            from core.m22_native_dll import load_resident_engine_dll

            dll = load_resident_engine_dll(calling_convention="cdecl")
            self._resident_cdecl_dll = dll
            return dll
        except Exception:
            return None

    def set_telemetry_hud(self, mode: int) -> bool:
        """Wave 2 内置 Render-Only 遥测浮层开关（0=OFF, 1=COMPACT/ON, 2=DETAILED，@247 mmr_w3ui_set_perf_hud_visible）。"""
        m = max(0, min(2, int(mode)))
        self._telemetry_hud_mode = m
        cdll = self._get_resident_cdecl_dll()
        if cdll is not None:
            for sym in ("mmr_w3ui_set_perf_hud_visible", "mmr_w3ui_set_telemetry_hud"):
                if hasattr(cdll, sym):
                    try:
                        fn = getattr(cdll, sym)
                        fn.argtypes = [ctypes.c_int]
                        fn.restype = ctypes.c_int
                        return bool(fn(m))
                    except Exception:
                        return False
        return True

    def get_telemetry_hud(self) -> int:
        cdll = self._get_resident_cdecl_dll()
        if cdll is not None:
            for sym in ("mmr_w3ui_get_perf_hud_visible", "mmr_w3ui_get_telemetry_hud"):
                if hasattr(cdll, sym):
                    try:
                        fn = getattr(cdll, sym)
                        fn.argtypes = []
                        fn.restype = ctypes.c_int
                        return int(fn())
                    except Exception:
                        pass
        return int(getattr(self, "_telemetry_hud_mode", 0))

    def set_telemetry_hotkey(self, vk_code: int, mod_mask: int = 0) -> bool:
        cdll = self._get_resident_cdecl_dll()
        if cdll is not None:
            if hasattr(cdll, "mmr_w3ui_set_perf_hud_hotkey"):
                try:
                    fn = cdll.mmr_w3ui_set_perf_hud_hotkey
                    fn.argtypes = [ctypes.c_uint32]
                    fn.restype = ctypes.c_int
                    return bool(fn(int(vk_code) & 0xFFFFFFFF))
                except Exception:
                    return False
            if hasattr(cdll, "mmr_w3ui_set_telemetry_hotkey"):
                try:
                    fn = cdll.mmr_w3ui_set_telemetry_hotkey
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
        cdll = self._get_resident_cdecl_dll()
        if cdll is not None and hasattr(cdll, "mmr_w3ui_get_hidpi_stats"):
            try:
                fn = cdll.mmr_w3ui_get_hidpi_stats
                fn.argtypes = [
                    ctypes.POINTER(ctypes.c_float),
                    ctypes.POINTER(ctypes.c_float),
                    ctypes.POINTER(ctypes.c_uint32),
                    ctypes.POINTER(ctypes.c_uint32),
                    ctypes.POINTER(ctypes.c_uint32),
                ]
                fn.restype = None
                scale = ctypes.c_float(1.0)
                fpx = ctypes.c_float(18.0)
                vpw = ctypes.c_uint32(1920)
                vph = ctypes.c_uint32(1080)
                reb = ctypes.c_uint32(0)
                fn(ctypes.byref(scale), ctypes.byref(fpx), ctypes.byref(vpw), ctypes.byref(vph), ctypes.byref(reb))
                return {
                    "dpi_scale": round(float(scale.value), 3),
                    "font_px": round(float(fpx.value), 1),
                    "vp_w": int(vpw.value),
                    "vp_h": int(vph.value),
                    "font_rebuilds": int(reb.value),
                }
            except Exception:
                pass
        return {"dpi_scale": 1.0, "font_px": 18.0, "vp_w": 1920, "vp_h": 1080, "font_rebuilds": 0}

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
                    self._dll.w3ui_remove_window(wid.encode("utf-8"))
                self._removed_win_ids.clear()
                for wid in list(self._dirty_win_ids):
                    spec = self._windows.get(wid)
                    if spec is not None:
                        raw_w = json.dumps(spec, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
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
        if self._dirty:
            self.flush()
        for _ in range(16):
            n = int(self._dll.w3ui_poll_event(self._event_buf, len(self._event_buf)))
            if n <= 0:
                break
            ev = self._event_buf.value.decode("utf-8", errors="ignore")
            if ev:
                self.dispatch_event(ev)


imgui_overlay = ImGuiOverlayBridge()

__all__ = ["DEFAULT_SCROLLBAR_COLORS", "ImGuiOverlayBridge", "estimate_cjk_pill_width", "hex_to_abgr_u32", "imgui_overlay"]
