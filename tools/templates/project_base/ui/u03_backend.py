# -*- coding: utf-8 -*-
"""
u03_backend.py — UI 硬件抽象层（UIBackend / War3UIBackend / MockUIBackend）

设计原则：
- 与 `core/m01_backend.py` 保持一致：`War3UIBackend` 是全 `src/ui/` 中唯一直接调用 `japi`/`cj` 的类。
- 所有控件类（Widget/Panel/Button/Text/Texture/Progress/Model/Edit/Tooltip）均只面向 `UIBackend` 抽象编程。
- Frame 事件使用全局共享 Trigger 路由（解决 MHFrameEvent_Register 不可注销且同帧同事件只能注册一次的引擎特性），
  销毁控件时仅从 Python 路由表注销，零句柄泄漏。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.m01_platform import in_war3, has_mh, log_error, log_warn
from tools.win32_input import win32_input
from ui.u01_constants import (
    Anchor,
    DESIGN_HEIGHT,
    DESIGN_WIDTH,
    FrameEvent,
    WAR3_SCREEN_HEIGHT,
    WAR3_SCREEN_WIDTH,
)

FrameEventCallback = Callable[[int, int], None]  # (frame_id, event_id)


class UIBackend(ABC):
    """UI 引擎后端抽象接口"""

    is_mock: bool = False

    # --- 根句柄与 TOC ---
    @abstractmethod
    def get_game_ui(self) -> int: ...

    @abstractmethod
    def load_toc(self, toc_path: str) -> bool: ...

    # --- Frame 生命周期 ---
    @abstractmethod
    def create_frame(
        self,
        type_name: str,
        name: str,
        parent: int,
        template: str = "",
        priority: int = 0,
        ctx_id: int = 0,
    ) -> int: ...

    @abstractmethod
    def destroy_frame(self, frame: int) -> None: ...

    # --- 显隐与交互 ---
    @abstractmethod
    def set_visible(self, frame: int, visible: bool) -> None: ...

    @abstractmethod
    def is_visible(self, frame: int) -> bool: ...

    @abstractmethod
    def set_enabled(self, frame: int, enabled: bool) -> None: ...

    @abstractmethod
    def set_alpha(self, frame: int, alpha_255: int) -> None: ...

    @abstractmethod
    def set_priority(self, frame: int, priority: int) -> None: ...

    @abstractmethod
    def set_layer_style(self, frame: int, style: int) -> None: ...

    @abstractmethod
    def set_scale(self, frame: int, scale: float) -> None: ...

    # --- 定位与尺寸（War3 0.8x0.6 坐标系） ---
    @abstractmethod
    def clear_points(self, frame: int) -> None: ...

    @abstractmethod
    def set_abs_point(self, frame: int, point: int, wx: float, wy: float) -> None: ...

    @abstractmethod
    def set_rel_point(
        self, frame: int, point: int, rel_frame: int, rel_point: int, dx: float, dy: float
    ) -> None: ...

    @abstractmethod
    def set_all_points(self, frame: int, rel_frame: int) -> None: ...

    @abstractmethod
    def set_size(self, frame: int, ww: float, wh: float) -> None: ...

    # --- 外观与贴图 ---
    @abstractmethod
    def set_texture(self, frame: int, path: str, tile: bool = False) -> None: ...

    @abstractmethod
    def set_color(self, frame: int, a: int, r: int, g: int, b: int) -> None: ...

    # --- 文本与输入框 ---
    @abstractmethod
    def set_text(self, frame: int, text: str) -> None: ...

    @abstractmethod
    def get_text(self, frame: int) -> str: ...

    @abstractmethod
    def set_font(self, frame: int, font_path: str, height: float, flag: int = 0) -> None: ...

    @abstractmethod
    def set_font_height(self, frame: int, height: float) -> None: ...

    @abstractmethod
    def set_text_align(self, frame: int, vertex_align: int, horizon_align: int) -> None: ...

    @abstractmethod
    def set_text_limit(self, frame: int, max_len: int) -> None: ...

    @abstractmethod
    def set_focus(self, frame: int, focused: bool) -> None: ...

    def set_clip(self, frame: int, enable: bool) -> None:
        """开启或关闭控件裁剪（超出父容器矩形范围的子控件内容将被裁掉）"""
        return None

    # --- 3D 立体空间模型 (DzFrameAddModel / SPRITE) ---
    @abstractmethod
    def create_model_frame(self, name: str, parent: int, priority: int = 0) -> int: ...

    @abstractmethod
    def set_model(self, frame: int, path: str, team_color: int = 0, flag: int = 0) -> None: ...

    @abstractmethod
    def set_model_camera(
        self,
        frame: int,
        src: Tuple[float, float, float],
        target: Tuple[float, float, float],
    ) -> None: ...

    @abstractmethod
    def set_model_position(self, frame: int, x: float, y: float, z: float) -> None: ...

    @abstractmethod
    def add_model_effect(self, frame: int, attach_point: str, effect_path: str) -> int: ...

    @abstractmethod
    def set_sprite_scale(self, frame: int, sx: float, sy: float, sz: float) -> None: ...

    @abstractmethod
    def set_sprite_rotation(self, frame: int, roll: float, pitch: float, yaw: float) -> None: ...

    @abstractmethod
    def set_sprite_animation(self, frame: int, anim: str, attach: str = "") -> None: ...

    @abstractmethod
    def set_sprite_progress(self, frame: int, progress: float) -> None: ...

    @abstractmethod
    def set_sprite_color(self, frame: int, argb: int) -> None: ...

    # --- 单位绑定 / 世界投影 / 鼠标 ---
    @abstractmethod
    def bind_to_unit(self, frame: int, unit_handle: Any) -> bool: ...

    @abstractmethod
    def unbind_frame(self, frame: int) -> bool: ...

    @abstractmethod
    def world_to_screen(self, x: float, y: float, z: float) -> Tuple[float, float, float]: ...

    @abstractmethod
    def get_cursor_pos_war3(self) -> Tuple[float, float]: ...

    @abstractmethod
    def get_cursor_pos_px(self) -> Optional[Tuple[float, float]]: ...

    @abstractmethod
    def is_key_down(self, vk: int) -> bool: ...

    def is_window_active(self) -> bool:
        """当前魔兽窗口是否处于前台且未最小化（最小化或切屏时返回 False，屏蔽所有键鼠输入）"""
        return True

    def is_cursor_in_window(self) -> bool:
        """当前 Windows 鼠标光标是否位于魔兽客户区内"""
        return self.is_window_active()

    def is_chat_open(self) -> bool:
        """当前魔兽原生聊天输入框是否处于打开状态（打开时应屏蔽技能/全局快捷键）"""
        return False

    @abstractmethod
    def get_cursor_unit(self) -> Any: ...

    def get_mouse_world_pos(self) -> Tuple[float, float]:
        """获取鼠标当前指向的 3D 世界地形坐标 `(wx, wy)`（纯只读）。"""
        return (0.0, 0.0)

    # --- 原生魔兽 UI 接管与隐藏 ---
    @abstractmethod
    def hide_native_ui(self, *, keep_minimap: bool = False) -> None: ...

    @abstractmethod
    def hide_native_unit_tip(self) -> None: ...

    def hide_native_command_bar(self) -> None:
        """彻底隐藏并禁用魔兽原生 12 格指令栏（CommandBar 与全部 CommandBarButton，消除 A/S/H/M/P 残留）"""
        return None

    @abstractmethod
    def place_native_minimap(self, wx: float, wy: float, ww: float, wh: float) -> bool: ...

    @abstractmethod
    def bring_to_front(self, frame: int, priority: int = 999) -> None: ...

    # --- 事件路由 ---
    @abstractmethod
    def register_event(self, frame: int, event_id: int, callback: FrameEventCallback) -> None: ...

    @abstractmethod
    def unregister_all_events(self, frame: int) -> None: ...


# ===========================================================================
# War3 1.27a 实机后端（KKAPI DzFrame* 优先 + MHAPI 安全兜底，防崩图实现）
# ===========================================================================
_FRAME_EVENT_TO_DZ: Dict[int, int] = {
    FrameEvent.MOUSE_CLICK: 1,
    FrameEvent.MOUSE_ENTER: 2,
    FrameEvent.MOUSE_LEAVE: 3,
    FrameEvent.MOUSE_UP: 4,
    FrameEvent.MOUSE_DOWN: 5,
    FrameEvent.MOUSE_SCROLL: 6,
    FrameEvent.MOUSE_DOUBLE_CLICK: 12,
}

# 将 (TEXT_VERTEX_ALIGN_*, TEXT_HORIZON_ALIGN_*) 转为 DzFrameSetTextAlignment 位掩码
_DZ_V_ALIGN = {0: 0, 1: 2, 2: 4}       # TOP=0, MIDDLE=2, BOTTOM=4
_DZ_H_ALIGN = {3: 8, 4: 16, 5: 32}     # LEFT=8, CENTER=16, RIGHT=32


class War3UIBackend(UIBackend):
    """
    基于 KKAPI (DzFrame* / DzCreateFrameByTagName / DzFrameSetScriptByCode) 为主、
    MHAPI (MHFrame_*) 为辅的实机防崩图 UI 后端。
    """

    is_mock = False

    def __init__(self) -> None:
        from core.m01_platform import cj, has_kk, japi

        self._cj = cj
        self._japi = japi
        self._use_dz: bool = bool(has_kk("DzCreateFrameByTagName") and has_kk("DzGetGameUI"))
        # 强引用保活所有注册给 C++ 的回调闭包，防止 Python GC 回收引发闪退
        self._kept_handlers: Dict[Tuple[int, int], Callable[[], None]] = {}
        self._callbacks: Dict[Tuple[int, int], FrameEventCallback] = {}
        # MHAPI 兜底 Trigger 缓存（仅在无 KKAPI 时使用；开局对称预热 1..16 避免单端打开面板懒调 CreateTrigger 偏移全局句柄池）
        self._event_triggers: Dict[int, Any] = {}
        self._registered_pairs: set[Tuple[int, int]] = set()
        self._sprite_frames: set[int] = set()
        self._unit_tip_jail: int = 0
        self._unit_tip_jailed: bool = False
        if (not self._use_dz) and self._cj is not None and self._has("MHFrameEvent_Register"):
            for _ev_id in range(1, 17):
                self._ensure_mh_event_trigger(_ev_id)

    def _ensure_mh_event_trigger(self, event_id: int) -> Any:
        trig = self._event_triggers.get(event_id)
        if trig is not None or self._cj is None:
            return trig
        trig = self._cj.CreateTrigger()

        def _mh_cb(ev_id: int = int(event_id)) -> None:
            try:
                fid = int(self._japi.MHEvent_GetFrame() or 0)
                cb = self._callbacks.get((fid, ev_id))
                if cb is not None:
                    cb(fid, ev_id)
            except Exception as exc:
                log_error(f"[UI.Event] MHFrame 回调异常 (ev={ev_id}): {exc}")

        self._cj.TriggerAddAction(trig, _mh_cb)
        self._event_triggers[event_id] = trig
        return trig

    def _has(self, name: str) -> bool:
        return self._japi is not None and callable(getattr(self._japi, name, None))

    def get_game_ui(self) -> int:
        try:
            if self._use_dz:
                return int(self._japi.DzGetGameUI() or 0)
            if self._has("MHUI_GetGameUI"):
                return int(self._japi.MHUI_GetGameUI() or 0)
        except Exception:
            pass
        return 0

    def load_toc(self, toc_path: str) -> bool:
        try:
            if self._use_dz and self._has("DzLoadToc"):
                self._japi.DzLoadToc(toc_path)
                return True
            if self._has("MHFrame_LoadTOC"):
                self._japi.MHFrame_LoadTOC(toc_path)
                return True
        except Exception as exc:
            log_warn(f"[UI.Backend] load_toc 异常: {exc}")
        return False

    def create_frame(
        self,
        type_name: str,
        name: str,
        parent: int,
        template: str = "",
        priority: int = 0,
        ctx_id: int = 0,
    ) -> int:
        p = parent if parent else self.get_game_ui()
        if not p:
            return 0
        try:
            if self._use_dz:
                fid = int(
                    self._japi.DzCreateFrameByTagName(
                        str(type_name), str(name), int(p), str(template or ""), int(ctx_id)
                    )
                    or 0
                )
                if not fid and template:
                    fid = int(
                        self._japi.DzCreateFrameByTagName(str(type_name), str(name), int(p), "", int(ctx_id)) or 0
                    )
                if fid and priority and self._has("DzFrameSetPriority"):
                    self._japi.DzFrameSetPriority(fid, int(priority))
                return fid

            fid = int(
                self._japi.MHFrame_CreateEx(
                    str(type_name), str(name), str(template or ""), int(p), int(priority), int(ctx_id)
                )
                or 0
            )
            if not fid and template:
                fid = int(
                    self._japi.MHFrame_CreateEx(str(type_name), str(name), "", int(p), int(priority), int(ctx_id))
                    or 0
                )
            return fid
        except Exception as exc:
            log_error(f"[UI.Backend] create_frame({type_name}, {name}) 失败: {exc}")
            return 0

    def destroy_frame(self, frame: int) -> None:
        if not frame:
            return
        self._sprite_frames.discard(int(frame))
        self.unregister_all_events(frame)
        try:
            if self._use_dz and self._has("DzDestroyFrame"):
                self._japi.DzDestroyFrame(int(frame))
            elif self._has("MHFrame_Destroy"):
                self._japi.MHFrame_Destroy(int(frame))
        except Exception as exc:
            log_warn(f"[UI.Backend] destroy_frame({frame}) 异常: {exc}")

    def set_visible(self, frame: int, visible: bool) -> None:
        if not frame:
            return
        try:
            if self._use_dz and self._has("DzFrameShow"):
                self._japi.DzFrameShow(int(frame), bool(visible))
            elif self._has("MHFrame_Hide"):
                self._japi.MHFrame_Hide(int(frame), not bool(visible))
        except Exception:
            pass

    def is_visible(self, frame: int) -> bool:
        if not frame:
            return False
        try:
            if self._use_dz and self._has("DzFrameIsVisible"):
                return bool(self._japi.DzFrameIsVisible(int(frame)))
            if self._has("MHFrame_IsHidden"):
                return not bool(self._japi.MHFrame_IsHidden(int(frame)))
        except Exception:
            pass
        return False

    def set_enabled(self, frame: int, enabled: bool) -> None:
        if not frame:
            return
        try:
            if self._use_dz and self._has("DzFrameSetEnable"):
                self._japi.DzFrameSetEnable(int(frame), bool(enabled))
            elif self._has("MHFrame_Disable"):
                self._japi.MHFrame_Disable(int(frame), not bool(enabled))
        except Exception:
            pass

    def set_alpha(self, frame: int, alpha_255: int) -> None:
        if not frame:
            return
        a = max(0, min(255, int(alpha_255)))
        try:
            if self._use_dz and self._has("DzFrameSetAlpha"):
                self._japi.DzFrameSetAlpha(int(frame), a)
            elif self._has("MHFrame_SetAlpha"):
                self._japi.MHFrame_SetAlpha(int(frame), a)
        except Exception:
            pass

    def set_priority(self, frame: int, priority: int) -> None:
        if not frame:
            return
        # War3 1.27a 优先级有效值为 -1（沉底）与 0（按创建时间先后排序）
        p = max(-1, min(127, int(priority)))
        try:
            if self._use_dz and self._has("DzFrameSetPriority"):
                self._japi.DzFrameSetPriority(int(frame), p)
            elif self._has("MHFrame_SetPriority"):
                self._japi.MHFrame_SetPriority(int(frame), p)
        except Exception:
            pass

    def set_layer_style(self, frame: int, style: int) -> None:
        """安全设置鼠标穿透（仅使用 KKAPI DzFrameSetIgnoreTrackEvents，避免 MHFrame_SetLayerStyle 越界闪退）"""
        if not frame:
            return
        try:
            if self._has("DzFrameSetIgnoreTrackEvents"):
                self._japi.DzFrameSetIgnoreTrackEvents(int(frame), bool(style & 0x2))
        except Exception:
            pass

    def set_scale(self, frame: int, scale: float) -> None:
        if not frame:
            return
        try:
            if self._use_dz and self._has("DzFrameSetScale"):
                self._japi.DzFrameSetScale(int(frame), float(scale))
            elif self._has("MHFrame_SetScale"):
                self._japi.MHFrame_SetScale(int(frame), float(scale))
        except Exception:
            pass

    def clear_points(self, frame: int) -> None:
        if not frame:
            return
        try:
            if self._use_dz and self._has("DzFrameClearAllPoints"):
                self._japi.DzFrameClearAllPoints(int(frame))
            elif self._has("MHFrame_ClearAllPoints"):
                self._japi.MHFrame_ClearAllPoints(int(frame))
        except Exception:
            pass

    def set_abs_point(self, frame: int, point: int, wx: float, wy: float) -> None:
        if not frame:
            return
        try:
            if self._use_dz and self._has("DzFrameSetAbsolutePoint"):
                self._japi.DzFrameSetAbsolutePoint(int(frame), int(point), float(wx), float(wy))
            elif self._has("MHFrame_SetAbsolutePoint"):
                self._japi.MHFrame_SetAbsolutePoint(int(frame), int(point), float(wx), float(wy))
        except Exception:
            pass

    def set_rel_point(
        self, frame: int, point: int, rel_frame: int, rel_point: int, dx: float, dy: float
    ) -> None:
        if not frame or not rel_frame:
            return
        try:
            if self._use_dz and self._has("DzFrameSetPoint"):
                self._japi.DzFrameSetPoint(
                    int(frame), int(point), int(rel_frame), int(rel_point), float(dx), float(dy)
                )
            elif self._has("MHFrame_SetRelativePoint"):
                self._japi.MHFrame_SetRelativePoint(
                    int(frame), int(point), int(rel_frame), int(rel_point), float(dx), float(dy)
                )
        except Exception:
            pass

    def set_all_points(self, frame: int, rel_frame: int) -> None:
        if not frame or not rel_frame:
            return
        try:
            if self._use_dz and self._has("DzFrameSetAllPoints"):
                self._japi.DzFrameSetAllPoints(int(frame), int(rel_frame))
            elif self._has("MHFrame_SetAllPoints"):
                self._japi.MHFrame_SetAllPoints(int(frame), int(rel_frame))
        except Exception:
            pass

    def set_size(self, frame: int, ww: float, wh: float) -> None:
        if not frame:
            return
        w = max(0.0001, float(ww))
        h = max(0.0001, float(wh))
        try:
            if self._use_dz and self._has("DzFrameSetSize"):
                self._japi.DzFrameSetSize(int(frame), w, h)
            elif self._has("MHFrame_SetSize"):
                self._japi.MHFrame_SetSize(int(frame), w, h)
        except Exception:
            pass

    def set_clip(self, frame: int, enable: bool) -> None:
        if not frame:
            return
        try:
            if enable and self._has("DzFrameEnableClipRect"):
                self._japi.DzFrameEnableClipRect(True)
            if self._has("DzFrameSetClip"):
                self._japi.DzFrameSetClip(int(frame), bool(enable))
        except Exception:
            pass

    def set_texture(self, frame: int, path: str, tile: bool = False) -> None:
        if not frame or not path:
            return
        try:
            if self._use_dz and self._has("DzFrameSetTexture"):
                self._japi.DzFrameSetTexture(int(frame), str(path), 1 if tile else 0)
            elif self._has("MHFrame_SetTexture"):
                self._japi.MHFrame_SetTexture(int(frame), str(path), bool(tile))
        except Exception:
            pass

    def set_color(self, frame: int, a: int, r: int, g: int, b: int) -> None:
        if not frame:
            return
        argb = ((int(a) & 0xFF) << 24) | ((int(r) & 0xFF) << 16) | ((int(g) & 0xFF) << 8) | (int(b) & 0xFF)
        try:
            if self._use_dz and self._has("DzFrameSetTextColor"):
                self._japi.DzFrameSetTextColor(int(frame), argb)
            elif self._has("MHFrame_SetColorEx"):
                self._japi.MHFrame_SetColorEx(int(frame), int(a), int(r), int(g), int(b))
        except Exception:
            pass

    def set_text(self, frame: int, text: str) -> None:
        if not frame:
            return
        try:
            if self._use_dz and self._has("DzFrameSetText"):
                self._japi.DzFrameSetText(int(frame), str(text))
            elif self._has("MHFrame_SetText"):
                self._japi.MHFrame_SetText(int(frame), str(text))
        except Exception:
            pass

    def get_text(self, frame: int) -> str:
        if not frame:
            return ""
        try:
            if self._use_dz and self._has("DzFrameGetText"):
                return str(self._japi.DzFrameGetText(int(frame)) or "")
            if self._has("MHFrame_GetText"):
                return str(self._japi.MHFrame_GetText(int(frame)) or "")
        except Exception:
            pass
        return ""

    def set_font(self, frame: int, font_path: str, height: float, flag: int = 0) -> None:
        if not frame:
            return
        try:
            if self._use_dz and self._has("DzFrameSetFont"):
                # KKAPI 模式下严禁混调 MHFrame_SetFontHeight（与 DzFrame 句柄不兼容会触发 MemHack 崩图）
                # 未指定外部字体时默认使用魔兽 1.27a 中文内置字体 Fonts\dfst-m3u.ttf
                fp = str(font_path) if font_path else r"Fonts\dfst-m3u.ttf"
                self._japi.DzFrameSetFont(int(frame), fp, float(height), int(flag))
                return
            if font_path and self._has("MHFrame_SetFont"):
                self._japi.MHFrame_SetFont(int(frame), str(font_path), float(height), int(flag))
            elif self._has("MHFrame_SetFontHeight"):
                self._japi.MHFrame_SetFontHeight(int(frame), float(height))
        except Exception:
            pass

    def set_font_height(self, frame: int, height: float) -> None:
        self.set_font(frame, "", height, 0)

    def set_text_align(self, frame: int, vertex_align: int, horizon_align: int) -> None:
        if not frame:
            return
        try:
            if self._use_dz and self._has("DzFrameSetTextAlignment"):
                mask = _DZ_V_ALIGN.get(int(vertex_align), 0) | _DZ_H_ALIGN.get(int(horizon_align), 8)
                self._japi.DzFrameSetTextAlignment(int(frame), mask)
            elif self._has("MHFrame_SetTextAlign"):
                self._japi.MHFrame_SetTextAlign(int(frame), int(vertex_align), int(horizon_align))
        except Exception:
            pass

    def set_text_limit(self, frame: int, max_len: int) -> None:
        if not frame:
            return
        try:
            if self._use_dz and self._has("DzFrameSetTextSizeLimit"):
                self._japi.DzFrameSetTextSizeLimit(int(frame), int(max_len))
            elif self._has("MHFrame_SetTextLimit"):
                self._japi.MHFrame_SetTextLimit(int(frame), int(max_len))
        except Exception:
            pass

    def set_focus(self, frame: int, focused: bool) -> None:
        if not frame:
            return
        try:
            if self._has("DzFrameSetEditBoxActive"):
                self._japi.DzFrameSetEditBoxActive(int(frame), bool(focused))
            elif self._has("DzFrameSetFocus"):
                self._japi.DzFrameSetFocus(int(frame), bool(focused))
        except Exception:
            pass

    def create_model_frame(self, name: str, parent: int, priority: int = 0, *, use_sprite: bool = False) -> int:
        """创建 3D 模型帧：use_sprite=True 时创建原生 SPRITE（自动使用 *_Portrait.mdx 内置头像相机），否则优先 DzFrameAddModel"""
        p = parent if parent else self.get_game_ui()
        if not p:
            return 0
        if use_sprite:
            fid = self.create_frame("SPRITE", name, p, "", priority, 0)
            if fid:
                self._sprite_frames.add(int(fid))
            return fid
        try:
            if self._has("DzFrameAddModel"):
                fid = int(self._japi.DzFrameAddModel(int(p)) or 0)
                if fid:
                    if priority and self._has("DzFrameSetPriority"):
                        self._japi.DzFrameSetPriority(fid, int(priority))
                    if self._has("DzFrameSetModelEnableWideScreen"):
                        self._japi.DzFrameSetModelEnableWideScreen(fid, True)
                    return fid
        except Exception as exc:
            log_warn(f"[UI.Backend] DzFrameAddModel 失败，回退 SPRITE: {exc}")
        fid = self.create_frame("SPRITE", name, p, "", priority, 0)
        if fid:
            self._sprite_frames.add(int(fid))
        return fid

    def set_model(self, frame: int, path: str, team_color: int = 0, flag: int = 0) -> None:
        if not frame or not path:
            return
        try:
            if int(frame) in self._sprite_frames:
                if self._use_dz and self._has("DzFrameSetModel"):
                    self._japi.DzFrameSetModel(int(frame), str(path), 0, int(flag))
                elif self._has("MHFrame_SetModel"):
                    self._japi.MHFrame_SetModel(int(frame), str(path), 0, int(flag))
                return
            if self._has("DzFrameSetModel2"):
                self._japi.DzFrameSetModel2(int(frame), str(path), int(team_color))
            elif self._use_dz and self._has("DzFrameSetModel"):
                self._japi.DzFrameSetModel(int(frame), str(path), int(team_color), int(flag))
            elif self._has("MHFrame_SetModel"):
                self._japi.MHFrame_SetModel(int(frame), str(path), int(team_color), int(flag))
        except Exception:
            pass

    def set_model_camera(
        self,
        frame: int,
        src: Tuple[float, float, float],
        target: Tuple[float, float, float],
    ) -> None:
        if not frame:
            return
        try:
            if self._has("DzFrameSetModelCameraSource"):
                self._japi.DzFrameSetModelCameraSource(int(frame), float(src[0]), float(src[1]), float(src[2]))
            if self._has("DzFrameSetModelCameraTarget"):
                self._japi.DzFrameSetModelCameraTarget(
                    int(frame), float(target[0]), float(target[1]), float(target[2])
                )
        except Exception:
            pass

    def set_model_position(self, frame: int, x: float, y: float, z: float) -> None:
        if not frame:
            return
        try:
            if self._has("DzFrameSetModelPosition"):
                self._japi.DzFrameSetModelPosition(int(frame), float(x), float(y), float(z))
            elif self._has("MHFrame_SetSpritePosition"):
                self._japi.MHFrame_SetSpritePosition(int(frame), float(x), float(y), float(z))
        except Exception:
            pass

    def add_model_effect(self, frame: int, attach_point: str, effect_path: str) -> int:
        if not frame or not effect_path:
            return 0
        try:
            if self._has("DzFrameAddModelEffect"):
                return int(self._japi.DzFrameAddModelEffect(int(frame), str(attach_point), str(effect_path)) or 0)
        except Exception:
            pass
        return 0

    def set_sprite_scale(self, frame: int, sx: float, sy: float, sz: float) -> None:
        if not frame:
            return
        try:
            if abs(float(sx) - float(sy)) < 1e-4 and abs(float(sx) - float(sz)) < 1e-4 and self._has("DzFrameSetModelSize"):
                self._japi.DzFrameSetModelSize(int(frame), float(sx))
            elif self._has("DzFrameSetModelScale"):
                if self._has("DzFrameSetModelMatReset"):
                    self._japi.DzFrameSetModelMatReset(int(frame))
                self._japi.DzFrameSetModelScale(int(frame), float(sx), float(sy), float(sz))
            elif self._has("DzFrameSetModelSize"):
                self._japi.DzFrameSetModelSize(int(frame), float(sx))
            elif self._has("MHFrame_SetSpriteScale"):
                self._japi.MHFrame_SetSpriteScale(int(frame), float(sx))
        except Exception:
            pass

    def set_sprite_rotation(self, frame: int, roll: float, pitch: float, yaw: float) -> None:
        if not frame:
            return
        try:
            if self._has("DzFrameSetModelMatReset"):
                self._japi.DzFrameSetModelMatReset(int(frame))
            if self._has("DzFrameSetModelRotateZ"):
                if roll:
                    self._japi.DzFrameSetModelRotateX(int(frame), float(roll))
                if pitch:
                    self._japi.DzFrameSetModelRotateY(int(frame), float(pitch))
                if yaw:
                    self._japi.DzFrameSetModelRotateZ(int(frame), float(yaw))
            elif self._has("MHFrame_SetSpriteYaw"):
                self._japi.MHFrame_SetSpriteYaw(int(frame), float(yaw))
        except Exception:
            pass

    def set_sprite_animation(self, frame: int, anim: str, attach: str = "") -> None:
        if not frame:
            return
        try:
            if self._has("DzFrameSetModelAnimation"):
                self._japi.DzFrameSetModelAnimation(int(frame), str(anim))
            elif self._has("MHFrame_SetSpriteAnimation"):
                self._japi.MHFrame_SetSpriteAnimation(int(frame), str(anim), str(attach))
        except Exception:
            pass

    def set_sprite_progress(self, frame: int, progress: float) -> None:
        if not frame:
            return
        try:
            if self._has("DzFrameSetAnimateOffset"):
                self._japi.DzFrameSetAnimateOffset(int(frame), float(progress))
            elif self._has("MHFrame_SetSpriteAnimationProgress"):
                self._japi.MHFrame_SetSpriteAnimationProgress(int(frame), float(progress))
        except Exception:
            pass

    def set_sprite_color(self, frame: int, argb: int) -> None:
        if not frame:
            return
        try:
            if self._has("DzFrameSetModelColor"):
                self._japi.DzFrameSetModelColor(int(frame), int(argb))
            elif self._has("MHFrame_SetSpriteColor"):
                self._japi.MHFrame_SetSpriteColor(int(frame), float(argb))
        except Exception:
            pass

    def bind_to_unit(self, frame: int, unit_handle: Any) -> bool:
        if not frame or unit_handle is None:
            return False
        try:
            # 绑定单位头顶前先清空旧屏幕绝对锚点，防止 DzFrameBindWidget 与旧锚点冲突拉伸成全屏黑块
            self.clear_points(int(frame))
            if self._has("DzFrameBindWidget"):
                self._japi.DzFrameBindWidget(
                    int(frame), unit_handle, 0.0, 0.0, 120.0, 0.0, 0.0, False, True, False
                )
                return True
            if self._has("MHFrame_BindToUnit"):
                return bool(self._japi.MHFrame_BindToUnit(int(frame), unit_handle))
        except Exception as exc:
            log_warn(f"[UI.Backend] bind_to_unit 异常: {exc}")
        return False

    def unbind_frame(self, frame: int) -> bool:
        if not frame:
            return False
        try:
            if self._has("DzFrameUnBind"):
                self._japi.DzFrameUnBind(int(frame))
                return True
            if self._has("MHFrame_UnbindFrame"):
                return bool(self._japi.MHFrame_UnbindFrame(int(frame)))
        except Exception:
            pass
        return False

    def world_to_screen(self, x: float, y: float, z: float) -> Tuple[float, float, float]:
        try:
            sx = float(self._japi.MHMsg_WorldToScreenX(x, y, z))
            sy = float(self._japi.MHMsg_WorldToScreenY(x, y, z))
            sc = float(self._japi.MHMsg_WorldToScreenScale(x, y, z))
            return sx, sy, sc
        except Exception:
            return 0.0, 0.0, 0.0

    def get_cursor_pos_war3(self) -> Tuple[float, float]:
        try:
            return float(self._japi.MHMsg_GetCursorX()), float(self._japi.MHMsg_GetCursorY())
        except Exception:
            return 0.0, 0.0

    def get_cursor_pos_px(self) -> Optional[Tuple[float, float]]:
        """
        优先读取与 DzFrameSetAbsolutePoint 同源的 War3 0.8×0.6 屏幕坐标（MHMsg_GetCursorX/Y），
        保证渲染坐标与鼠标命中坐标严格互逆、0 像素宽屏偏移。
        """
        try:
            if self._has("MHMsg_GetCursorX") and self._has("MHMsg_GetCursorY"):
                wx = float(self._japi.MHMsg_GetCursorX())
                wy = float(self._japi.MHMsg_GetCursorY())
                return (wx / WAR3_SCREEN_WIDTH) * DESIGN_WIDTH, DESIGN_HEIGHT - (wy / WAR3_SCREEN_HEIGHT) * DESIGN_HEIGHT
            if self._has("DzGetMouseXRelative") and self._has("DzGetClientWidth"):
                cw = float(self._japi.DzGetClientWidth() or 0)
                ch = float(self._japi.DzGetClientHeight() or 0)
                if cw > 1.0 and ch > 1.0:
                    mx = float(self._japi.DzGetMouseXRelative())
                    my = float(self._japi.DzGetMouseYRelative())
                    # 4:3 居中区扣除宽屏左右扩展区，与 0.8×0.6 对齐
                    w43 = ch * (4.0 / 3.0)
                    margin_x = (cw - w43) * 0.5
                    if w43 > 1.0:
                        return ((mx - margin_x) / w43) * DESIGN_WIDTH, (my / ch) * DESIGN_HEIGHT
                    return (mx / cw) * DESIGN_WIDTH, (my / ch) * DESIGN_HEIGHT
        except Exception:
            pass
        return None

    def is_window_active(self) -> bool:
        """委托给 Tools 组 Win32Input 判断魔兽窗口是否未最小化且处于前台活动状态"""
        return win32_input.is_window_active()

    def is_cursor_in_window(self) -> bool:
        """委托给 Tools 组 Win32Input 判断光标是否落在活动魔兽客户区内"""
        return win32_input.is_cursor_in_window()

    def is_chat_open(self) -> bool:
        try:
            if self._has("DzIsChatBoxOpen"):
                return bool(self._japi.DzIsChatBoxOpen())
        except Exception:
            pass
        return False

    def is_key_down(self, vk: int) -> bool:
        """
        委托给 Tools 组 Win32Input 读取物理键鼠状态（内置最小化/前台与客户区边界校验）；
        仅当 Win32 不可用时回退到 MHMsg_IsKeyDown / DzIsKeyDown。
        """
        if not self.is_window_active():
            return False
        vki = int(vk)
        if win32_input.available:
            return win32_input.is_key_down(vki, check_cursor_for_mouse=True)
        try:
            if self._has("MHMsg_IsKeyDown"):
                return bool(self._japi.MHMsg_IsKeyDown(vki))
            if self._has("DzIsKeyDown"):
                return bool(self._japi.DzIsKeyDown(vki))
        except Exception:
            pass
        return False

    def get_mouse_world_pos(self) -> Tuple[float, float]:
        """读取鼠标当前指向的 3D 地形坐标（DzGetMouseTerrainX/Y 优先，回退 MHMsg_GetMouseX/Y）。"""
        try:
            if self._has("DzGetMouseTerrainX") and self._has("DzGetMouseTerrainY"):
                wx = float(self._japi.DzGetMouseTerrainX() or 0.0)
                wy = float(self._japi.DzGetMouseTerrainY() or 0.0)
                if wx != 0.0 or wy != 0.0:
                    return (wx, wy)
            if self._has("MHMsg_GetMouseX") and self._has("MHMsg_GetMouseY"):
                return (
                    float(self._japi.MHMsg_GetMouseX() or 0.0),
                    float(self._japi.MHMsg_GetMouseY() or 0.0),
                )
        except Exception:
            pass
        return (0.0, 0.0)

    def set_cursor_unit_fallback_resolver(self, resolver: Optional[Callable[[float, float], Any]]) -> None:
        """注入纯只读的 3D 世界坐标→单位兜底解析器（由上层 game_ui 注册，保持 ui/ 零 combat 依赖）。"""
        self._cursor_unit_fallback = resolver

    def get_cursor_unit(self) -> Any:
        try:
            if self._has("DzGetUnitUnderMouse"):
                u = self._japi.DzGetUnitUnderMouse()
                if u:
                    return u
            if self._has("MHMsg_GetCursorUnit"):
                u = self._japi.MHMsg_GetCursorUnit()
                if u:
                    return u
            # 兜底：通过上层注入的纯只读空间解析器查询（不反向依赖 combat 层，绝不污染全局同步 spatial_grid）
            resolver = getattr(self, "_cursor_unit_fallback", None)
            if callable(resolver) and self._has("MHMsg_GetMouseX") and self._has("MHMsg_GetMouseY"):
                mx = float(self._japi.MHMsg_GetMouseX())
                my = float(self._japi.MHMsg_GetMouseY())
                return resolver(mx, my)
        except Exception:
            pass
        return None

    def hide_native_ui(self, *, keep_minimap: bool = False) -> None:
        """
        隐藏魔兽原生 UI 与上下黑边：
        - keep_minimap=False: 直接 DzFrameHideInterface() 一刀切全藏；
        - keep_minimap=True : 不调 DzFrameHideInterface()（避免把原生小地图父级藏死），
          改用 War3UiChange.lua 做法：去黑边 + 清 ConsoleUI/资源文字/经验条/时钟球 + 隐藏技能/物品/头像/菜单；
        - 全程严格不触碰 ChatMessage / UnitMessage / TopMessage（防止 CSimpleMessageFrameLine 崩溃）。
        """
        try:
            if self._has("DzFrameEditBlackBorders"):
                self._japi.DzFrameEditBlackBorders(0.0, 0.0)
            if not keep_minimap and self._has("DzFrameHideInterface"):
                self._japi.DzFrameHideInterface()
        except Exception as exc:
            log_warn(f"[UI.Backend] hide_native_ui 异常: {exc}")

        def _hide_ctrl(fid: Any) -> None:
            if not fid:
                return
            f = int(fid)
            self.clear_points(f)
            self.set_visible(f, False)

        # 隐藏顶部中央魔兽原生昼夜时钟球 (TimeOfDayIndicator) 与原生单位悬停提示框 (UnitTip)
        if self._has("MHUI_GetTimeIndicator"):
            try:
                _hide_ctrl(self._japi.MHUI_GetTimeIndicator())
            except Exception:
                pass
        self.hide_native_unit_tip()
        if self._has("DzFrameFindByName"):
            try:
                _hide_ctrl(self._japi.DzFrameFindByName("TimeOfDayIndicator", 0))
            except Exception:
                pass

        # 彻底隐藏并移出屏幕：魔兽原生提示框 (DzFrameGetTooltip)，防止与自研 Tooltip 重叠双弹窗
        for getter in ("DzFrameGetTooltip", "MHUI_GetTooltip"):
            if self._has(getter):
                try:
                    tf = int(getattr(self._japi, getter)() or 0)
                    if tf:
                        self.clear_points(tf)
                        if self._has("DzFrameSetAbsolutePoint"):
                            self._japi.DzFrameSetAbsolutePoint(tf, 0, -2.0, -2.0)
                        self.set_visible(tf, False)
                except Exception:
                    pass

        # 无论 keep_minimap 是否开启，均强制移出并禁用魔兽原生 12 格指令栏（彻底消除 A/S/H/M 残留）
        self.hide_native_command_bar()

        if not keep_minimap:
            if self._has("DzFrameGetMinimap"):
                try:
                    _hide_ctrl(self._japi.DzFrameGetMinimap())
                except Exception:
                    pass
            return

        # keep_minimap=True：精准清除原生控制台与各类控件，完整保留原生小地图渲染
        if self._has("MHUI_GetConsoleUI"):
            try:
                cui = int(self._japi.MHUI_GetConsoleUI() or 0)
                if cui:
                    self.clear_points(cui)
            except Exception:
                pass

        for simple_name in (
            "ConsoleUI",
            "SimpleHeroLevelBar",
            "SimpleClassValue",
            "ResourceBarGoldText",
            "ResourceBarLumberText",
            "ResourceBarSupplyText",
            "ResourceBarUpkeepText",
        ):
            for finder in ("DzSimpleFrameFindByName", "DzSimpleFontStringFindByName", "MHFrame_GetByName"):
                if self._has(finder):
                    try:
                        fid = int(getattr(self._japi, finder)(simple_name, 0) or 0)
                        if fid:
                            self.clear_points(fid)
                            break
                    except Exception:
                        pass

        for g in (
            "DzFrameGetPortrait",
            "DzFrameGetTooltip",
            "DzFrameGetPeonBar",
            "MHUI_GetHeroBar",
            "MHUI_GetInventoryTexture",
            "MHUI_GetInventoryCover",
            "MHUI_GetInventoryText",
            "MHUI_GetBuffBar",
            "MHUI_GetBuffBarText",
            "MHUI_GetUpperButtonBar",
            "MHUI_GetCommandBar",
        ):
            if self._has(g):
                try:
                    _hide_ctrl(getattr(self._japi, g)())
                except Exception:
                    pass

        # 隐藏底部控制台石雕贴图 (0..3) 与顶部资源栏图标 (金币/木材/人口鸡腿 0..3)
        if self._has("MHUI_GetConsoleTexture"):
            for i in range(4):
                try:
                    _hide_ctrl(self._japi.MHUI_GetConsoleTexture(i))
                except Exception:
                    pass
        if self._has("MHUI_GetResourceBarTexture"):
            for i in range(4):
                try:
                    _hide_ctrl(self._japi.MHUI_GetResourceBarTexture(i))
                except Exception:
                    pass

        # 顶部 4 个菜单按钮必须从 3 倒序到 0 解除链式锚点
        if self._has("DzFrameGetUpperButtonBarButton"):
            for i in range(3, -1, -1):
                try:
                    _hide_ctrl(self._japi.DzFrameGetUpperButtonBarButton(i))
                except Exception:
                    pass
        if self._has("DzFrameGetMinimapButton"):
            for i in range(4, -1, -1):
                try:
                    _hide_ctrl(self._japi.DzFrameGetMinimapButton(i))
                except Exception:
                    pass
        for i in range(6, -1, -1):
            for hg in ("DzFrameGetHeroBarButton", "DzFrameGetHeroHPBar", "DzFrameGetHeroManaBar"):
                if self._has(hg):
                    try:
                        _hide_ctrl(getattr(self._japi, hg)(i))
                    except Exception:
                        pass
        if self._has("DzFrameGetItemBarButton"):
            for i in range(5, -1, -1):
                try:
                    _hide_ctrl(self._japi.DzFrameGetItemBarButton(i))
                except Exception:
                    pass
        if self._has("DzFrameGetCommandBarButton"):
            for r in range(3):
                for c in range(4):
                    try:
                        _hide_ctrl(self._japi.DzFrameGetCommandBarButton(r, c))
                    except Exception:
                        pass

    def hide_native_command_bar(self) -> None:
        """
        强制移出并禁用魔兽原生 CommandBar 与 12 格 CommandBarButton(r, c)，
        防止恢复 ConsoleUI 或切换选中单位时 A/S/H/M/P 原生按钮重新浮现或拦截点击。
        """
        def _banish(fid: Any) -> None:
            if not fid:
                return
            f = int(fid)
            self.clear_points(f)
            self.set_size(f, 0.0001, 0.0001)
            self.set_abs_point(f, 0, -2.0, -2.0)
            self.set_alpha(f, 0)
            self.set_enabled(f, False)
            self.set_visible(f, False)

        if self._has("MHUI_GetCommandBar"):
            try:
                _banish(self._japi.MHUI_GetCommandBar())
            except Exception:
                pass
        if self._has("DzFrameGetCommandBarButton"):
            for r in range(3):
                for c in range(4):
                    try:
                        _banish(self._japi.DzFrameGetCommandBarButton(r, c))
                    except Exception:
                        pass

    def hide_native_unit_tip(self) -> None:
        """
        从 C++ 源头全局关闭魔兽原生单位/物品预选金框与预选血条（0 帧闪烁）：
        仅使用 KKAPI 的 DzDisableUnitPreselectUi / DzDisableItemPreselectUi，
        不调用 EnablePreSelect(True, False) 以保留鼠标指向单位检测。
        """
        if self._unit_tip_jailed:
            return
        self._unit_tip_jailed = True
        try:
            if self._has("DzDisableUnitPreselectUi"):
                self._japi.DzDisableUnitPreselectUi()
            if self._has("DzDisableItemPreselectUi"):
                self._japi.DzDisableItemPreselectUi()
        except Exception as exc:
            log_warn(f"[UI.Backend] hide_native_unit_tip 异常: {exc}")

    def place_native_minimap(self, wx: float, wy: float, ww: float, wh: float) -> bool:
        """将魔兽原生小地图用 TOPLEFT(0) + BOTTOMRIGHT(8) 双点精准定位并确保不透明可见"""
        mm = 0
        try:
            if self._has("DzFrameGetMinimap"):
                mm = int(self._japi.DzFrameGetMinimap() or 0)
            if not mm and self._has("MHUI_GetMiniMap"):
                mm = int(self._japi.MHUI_GetMiniMap() or 0)
            if not mm:
                return False
            self.clear_points(mm)
            self.set_size(mm, ww, wh)
            self.set_abs_point(mm, Anchor.TOPLEFT, wx, wy)
            self.set_abs_point(mm, Anchor.BOTTOMRIGHT, wx + ww, wy - wh)
            self.set_alpha(mm, 255)
            self.set_visible(mm, True)
            return True
        except Exception as exc:
            log_warn(f"[UI.Backend] place_native_minimap 异常: {exc}")
            return False

    def bring_to_front(self, frame: int, priority: int = 0) -> None:
        """设置安全优先级（支持 -1 / 0）"""
        if not frame:
            return
        self.set_priority(int(frame), max(-1, min(127, int(priority))))

    def register_event(self, frame: int, event_id: int, callback: FrameEventCallback) -> None:
        if not frame:
            return
        pair = (int(frame), int(event_id))
        self._callbacks[pair] = callback

        # 优先使用 KKAPI DzFrameSetScriptByCode（官方成熟方案，无需 Trigger，零闪退）
        if self._use_dz and self._has("DzFrameSetScriptByCode"):
            dz_ev = _FRAME_EVENT_TO_DZ.get(int(event_id))
            if dz_ev is None or pair in self._kept_handlers:
                return

            def _dz_cb(fid: int = int(frame), ev_id: int = int(event_id)) -> None:
                try:
                    cb = self._callbacks.get((fid, ev_id))
                    if cb is not None:
                        cb(fid, ev_id)
                except Exception as exc:
                    log_error(f"[UI.Event] DzFrame 回调异常 (fid={fid}, ev={ev_id}): {exc}")

            self._kept_handlers[pair] = _dz_cb
            try:
                self._japi.DzFrameSetScriptByCode(int(frame), dz_ev, _dz_cb, False)
            except Exception as exc:
                log_warn(f"[UI.Event] DzFrameSetScriptByCode 失败 (fid={frame}, dz_ev={dz_ev}): {exc}")
            return

        # 无 KKAPI 时回退 MHFrameEvent_Register（复用初始化阶段对称预热的 Trigger，防单端懒调 CreateTrigger 异步）
        if pair not in self._registered_pairs and self._has("MHFrameEvent_Register"):
            trig = self._ensure_mh_event_trigger(int(event_id))
            if trig is not None:
                self._japi.MHFrameEvent_Register(trig, int(frame), int(event_id))
                self._registered_pairs.add(pair)

    def unregister_all_events(self, frame: int) -> None:
        if not frame:
            return
        fid = int(frame)
        stale = [k for k in self._callbacks if k[0] == fid]
        for k in stale:
            self._callbacks.pop(k, None)
            self._kept_handlers.pop(k, None)
            self._registered_pairs.discard(k)


# ===========================================================================
# 离线内存 Mock 后端（供单元测试 & 离线预览）
# ===========================================================================
class MockFrameRecord:
    __slots__ = (
        "id",
        "type_name",
        "name",
        "parent",
        "template",
        "priority",
        "visible",
        "enabled",
        "alpha",
        "scale",
        "point",
        "abs_x",
        "abs_y",
        "rel_frame",
        "rel_point",
        "rel_dx",
        "rel_dy",
        "ww",
        "wh",
        "texture",
        "tile",
        "color",
        "text",
        "font_path",
        "font_height",
        "align",
        "text_limit",
        "focused",
        "model",
        "sprite_scale",
        "sprite_rot",
        "sprite_anim",
        "sprite_progress",
        "sprite_color",
        "bound_unit",
        "destroyed",
    )

    def __init__(self, fid: int, type_name: str, name: str, parent: int, template: str, priority: int) -> None:
        self.id = fid
        self.type_name = type_name
        self.name = name
        self.parent = parent
        self.template = template
        self.priority = priority
        self.visible = True
        self.enabled = True
        self.alpha = 255
        self.scale = 1.0
        self.point = Anchor.TOPLEFT
        self.abs_x = 0.0
        self.abs_y = WAR3_SCREEN_HEIGHT
        self.rel_frame = 0
        self.rel_point = Anchor.TOPLEFT
        self.rel_dx = 0.0
        self.rel_dy = 0.0
        self.ww = 0.0
        self.wh = 0.0
        self.texture = ""
        self.tile = False
        self.color = (255, 255, 255, 255)
        self.text = ""
        self.font_path = ""
        self.font_height = 0.012
        self.align = (0, 3)
        self.text_limit = 0
        self.focused = False
        self.model = ""
        self.sprite_scale = (1.0, 1.0, 1.0)
        self.sprite_rot = (0.0, 0.0, 0.0)
        self.sprite_anim = ""
        self.sprite_progress = 0.0
        self.sprite_color = 0xFFFFFFFF
        self.bound_unit: Any = None
        self.destroyed = False


class MockUIBackend(UIBackend):
    """完整内存态 UI 后端，支持断言检查与模拟点击/悬停事件"""

    is_mock = True

    def __init__(self) -> None:
        self._next_id = 100
        self.game_ui_id = 1
        self.loaded_tocs: List[str] = []
        self.frames: Dict[int, MockFrameRecord] = {}
        self.callbacks: Dict[Tuple[int, int], FrameEventCallback] = {}
        self.cursor_war3: Tuple[float, float] = (0.4, 0.3)
        self.native_ui_hidden: bool = False
        self.minimap_rect: Optional[Tuple[float, float, float, float]] = None
        self.window_active: bool = True
        self.chat_open: bool = False
        self.keys_down: Dict[int, bool] = {}

    def reset(self) -> None:
        self._next_id = 100
        self.loaded_tocs.clear()
        self.frames.clear()
        self.callbacks.clear()
        self.cursor_war3 = (0.4, 0.3)
        self.native_ui_hidden = False
        self.minimap_rect = None
        self.window_active = True
        self.chat_open = False
        self.keys_down.clear()

    def get_game_ui(self) -> int:
        return self.game_ui_id

    def load_toc(self, toc_path: str) -> bool:
        self.loaded_tocs.append(toc_path)
        return True

    def create_frame(
        self,
        type_name: str,
        name: str,
        parent: int,
        template: str = "",
        priority: int = 0,
        ctx_id: int = 0,
    ) -> int:
        fid = self._next_id
        self._next_id += 1
        p = parent if parent else self.game_ui_id
        self.frames[fid] = MockFrameRecord(fid, type_name, name, p, template, priority)
        return fid

    def destroy_frame(self, frame: int) -> None:
        rec = self.frames.pop(frame, None)
        if rec is not None:
            rec.destroyed = True
        self.unregister_all_events(frame)

    def _rec(self, frame: int) -> Optional[MockFrameRecord]:
        return self.frames.get(frame)

    def set_visible(self, frame: int, visible: bool) -> None:
        r = self._rec(frame)
        if r:
            r.visible = bool(visible)

    def is_visible(self, frame: int) -> bool:
        r = self._rec(frame)
        return bool(r and r.visible)

    def set_enabled(self, frame: int, enabled: bool) -> None:
        r = self._rec(frame)
        if r:
            r.enabled = bool(enabled)

    def set_alpha(self, frame: int, alpha_255: int) -> None:
        r = self._rec(frame)
        if r:
            r.alpha = max(0, min(255, int(alpha_255)))

    def set_priority(self, frame: int, priority: int) -> None:
        r = self._rec(frame)
        if r:
            r.priority = int(priority)

    def set_layer_style(self, frame: int, style: int) -> None:
        pass

    def set_scale(self, frame: int, scale: float) -> None:
        r = self._rec(frame)
        if r:
            r.scale = float(scale)

    def clear_points(self, frame: int) -> None:
        r = self._rec(frame)
        if r:
            r.rel_frame = 0

    def set_abs_point(self, frame: int, point: int, wx: float, wy: float) -> None:
        r = self._rec(frame)
        if r:
            r.point = int(point)
            r.abs_x = float(wx)
            r.abs_y = float(wy)
            r.rel_frame = 0

    def set_rel_point(
        self, frame: int, point: int, rel_frame: int, rel_point: int, dx: float, dy: float
    ) -> None:
        r = self._rec(frame)
        if r:
            r.point = int(point)
            r.rel_frame = int(rel_frame)
            r.rel_point = int(rel_point)
            r.rel_dx = float(dx)
            r.rel_dy = float(dy)

    def set_all_points(self, frame: int, rel_frame: int) -> None:
        r = self._rec(frame)
        if r:
            r.rel_frame = int(rel_frame)
            r.rel_dx = 0.0
            r.rel_dy = 0.0

    def set_size(self, frame: int, ww: float, wh: float) -> None:
        r = self._rec(frame)
        if r:
            r.ww = float(ww)
            r.wh = float(wh)

    def set_texture(self, frame: int, path: str, tile: bool = False) -> None:
        r = self._rec(frame)
        if r:
            r.texture = str(path)
            r.tile = bool(tile)

    def set_color(self, frame: int, a: int, r: int, g: int, b: int) -> None:
        rec = self._rec(frame)
        if rec:
            rec.color = (int(a), int(r), int(g), int(b))

    def set_text(self, frame: int, text: str) -> None:
        r = self._rec(frame)
        if r:
            r.text = str(text)

    def get_text(self, frame: int) -> str:
        r = self._rec(frame)
        return r.text if r else ""

    def set_font(self, frame: int, font_path: str, height: float, flag: int = 0) -> None:
        r = self._rec(frame)
        if r:
            r.font_path = str(font_path)
            r.font_height = float(height)

    def set_font_height(self, frame: int, height: float) -> None:
        r = self._rec(frame)
        if r:
            r.font_height = float(height)

    def set_text_align(self, frame: int, vertex_align: int, horizon_align: int) -> None:
        r = self._rec(frame)
        if r:
            r.align = (int(vertex_align), int(horizon_align))

    def set_text_limit(self, frame: int, max_len: int) -> None:
        r = self._rec(frame)
        if r:
            r.text_limit = int(max_len)

    def set_focus(self, frame: int, focused: bool) -> None:
        r = self._rec(frame)
        if r:
            r.focused = bool(focused)

    def create_model_frame(self, name: str, parent: int, priority: int = 0) -> int:
        return self.create_frame("MODEL3D", name, parent, "", priority, 0)

    def set_model(self, frame: int, path: str, team_color: int = 0, flag: int = 0) -> None:
        r = self._rec(frame)
        if r:
            r.model = str(path)

    def set_model_camera(
        self,
        frame: int,
        src: Tuple[float, float, float],
        target: Tuple[float, float, float],
    ) -> None:
        pass

    def set_model_position(self, frame: int, x: float, y: float, z: float) -> None:
        pass

    def add_model_effect(self, frame: int, attach_point: str, effect_path: str) -> int:
        return 1 if frame and effect_path else 0

    def set_sprite_scale(self, frame: int, sx: float, sy: float, sz: float) -> None:
        r = self._rec(frame)
        if r:
            r.sprite_scale = (float(sx), float(sy), float(sz))

    def set_sprite_rotation(self, frame: int, roll: float, pitch: float, yaw: float) -> None:
        r = self._rec(frame)
        if r:
            r.sprite_rot = (float(roll), float(pitch), float(yaw))

    def set_sprite_animation(self, frame: int, anim: str, attach: str = "") -> None:
        r = self._rec(frame)
        if r:
            r.sprite_anim = str(anim)

    def set_sprite_progress(self, frame: int, progress: float) -> None:
        r = self._rec(frame)
        if r:
            r.sprite_progress = float(progress)

    def set_sprite_color(self, frame: int, argb: int) -> None:
        r = self._rec(frame)
        if r:
            r.sprite_color = int(argb)

    def bind_to_unit(self, frame: int, unit_handle: Any) -> bool:
        r = self._rec(frame)
        if r is None:
            return False
        r.bound_unit = unit_handle
        return True

    def unbind_frame(self, frame: int) -> bool:
        r = self._rec(frame)
        if r is None:
            return False
        r.bound_unit = None
        return True

    def world_to_screen(self, x: float, y: float, z: float) -> Tuple[float, float, float]:
        # 离线简化投影：中心点 (0,0) -> (0.4, 0.3)
        return 0.4 + x * 0.0001, 0.3 + y * 0.0001, 1.0

    def get_cursor_pos_war3(self) -> Tuple[float, float]:
        return self.cursor_war3

    def get_cursor_pos_px(self) -> Optional[Tuple[float, float]]:
        return None

    def is_window_active(self) -> bool:
        return bool(self.window_active)

    def is_cursor_in_window(self) -> bool:
        return bool(self.window_active)

    def is_chat_open(self) -> bool:
        return bool(self.chat_open)

    def is_key_down(self, vk: int) -> bool:
        if not self.window_active:
            return False
        return bool(self.keys_down.get(int(vk), False))

    def get_cursor_unit(self) -> Any:
        return None

    def get_mouse_world_pos(self) -> Tuple[float, float]:
        return getattr(self, "mouse_world_pos", (0.0, 0.0))

    def hide_native_ui(self, *, keep_minimap: bool = False) -> None:
        self.native_ui_hidden = True

    def hide_native_unit_tip(self) -> None:
        pass

    def place_native_minimap(self, wx: float, wy: float, ww: float, wh: float) -> bool:
        self.minimap_rect = (wx, wy, ww, wh)
        return True

    def bring_to_front(self, frame: int, priority: int = 999) -> None:
        r = self._rec(frame)
        if r:
            r.priority = int(priority)

    def register_event(self, frame: int, event_id: int, callback: FrameEventCallback) -> None:
        self.callbacks[(frame, event_id)] = callback

    def unregister_all_events(self, frame: int) -> None:
        stale = [k for k in self.callbacks if k[0] == frame]
        for k in stale:
            self.callbacks.pop(k, None)

    # --- 离线测试辅助 ---
    def simulate_event(self, frame: int, event_id: int) -> bool:
        cb = self.callbacks.get((frame, event_id))
        if cb is None:
            return False
        cb(frame, event_id)
        return True


# ---------------------------------------------------------------------------
# 全局 UI 后端单例管理
# ---------------------------------------------------------------------------
_ui_backend: Optional[UIBackend] = None


def get_ui_backend() -> UIBackend:
    global _ui_backend
    if _ui_backend is None:
        if in_war3() and has_mh():
            _ui_backend = War3UIBackend()
        else:
            _ui_backend = MockUIBackend()
    return _ui_backend


def set_ui_backend(backend: UIBackend) -> None:
    global _ui_backend
    _ui_backend = backend
