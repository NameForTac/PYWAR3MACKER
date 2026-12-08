# -*- coding: utf-8 -*-
"""
u04_widget.py — UI 控件基类 Widget

能力概览：
- 1920×1080 虚拟像素坐标系（相对父控件左上角定位；无父控件时相对屏幕左上角定位）
- 父子控件树管理（递归销毁、绝对屏幕矩形计算）
- 显隐 / 透明度 / 层级 / 缩放 / 启用状态 / 延迟自动销毁
- 单位头顶绑定 `bind_unit(unit)`（直接调用引擎 C++ 层 `MHFrame_BindToUnit`，零每帧计算开销）
- 悬浮提示 `set_tooltip(...)`
- 本地异步事件监听 `on("click" | "enter" | "leave" | "down" | "up" | "double_click" | "wheel", fn)`
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from core.m01_platform import log_error
from core.m05_timer import FrameTimer, wait as timer_wait
from ui.u01_constants import (
    Anchor,
    FrameEvent,
    px_to_war3_offset,
    px_to_war3_pos,
    px_to_war3_size,
)
from ui.u02_fdf import fdf
from ui.u03_backend import UIBackend, get_ui_backend

_EVENT_NAME_TO_ID: Dict[str, int] = {
    "enter": FrameEvent.MOUSE_ENTER,
    "mouse_enter": FrameEvent.MOUSE_ENTER,
    "leave": FrameEvent.MOUSE_LEAVE,
    "mouse_leave": FrameEvent.MOUSE_LEAVE,
    "down": FrameEvent.MOUSE_DOWN,
    "mouse_down": FrameEvent.MOUSE_DOWN,
    "up": FrameEvent.MOUSE_UP,
    "mouse_up": FrameEvent.MOUSE_UP,
    "click": FrameEvent.MOUSE_CLICK,
    "mouse_click": FrameEvent.MOUSE_CLICK,
    "double_click": FrameEvent.MOUSE_DOUBLE_CLICK,
    "wheel": FrameEvent.MOUSE_SCROLL,
    "scroll": FrameEvent.MOUSE_SCROLL,
}

_uid_counter: int = 0


def _next_uid() -> int:
    global _uid_counter
    _uid_counter += 1
    return _uid_counter


class UILayer:
    """
    全局 5 级父容器（严格按从底到顶的创建时间顺序挂在 GameUI 下）：
    WORLD(-1) < HUD(0) < WINDOW(0) < MODAL(0) < OVERLAY(0)
    遵循 War3 1.27a 铁律：优先级仅 -1 与 0 有效，同级严格按创建时间先后渲染（越早创建越在下面）。
    """

    WORLD = "world"
    HUD = "hud"
    WINDOW = "window"
    MODAL = "modal"
    OVERLAY = "overlay"

    _ORDER = (
        (WORLD, -1),
        (HUD, 0),
        (WINDOW, 0),
        (MODAL, 0),
        (OVERLAY, 0),
    )
    _roots: Dict[str, int] = {}

    @classmethod
    def ensure_initialized(cls) -> None:
        if cls._roots:
            return
        backend = get_ui_backend()
        gui = backend.get_game_ui()
        tpl = fdf.resolve_template("py_panel")
        for name, prio in cls._ORDER:
            fid = backend.create_frame("BACKDROP", f"py_ui_layer_{name}", gui, tpl, prio, 0)
            if fid:
                backend.set_all_points(fid, gui)
                backend.set_alpha(fid, 0)
                backend.set_layer_style(fid, 0x2)
                cls._roots[name] = fid

    @classmethod
    def resolve_parent_fid(cls, layer: Optional[str], level: int) -> int:
        cls.ensure_initialized()
        if layer and layer in cls._roots:
            return cls._roots[layer]
        # 未显式指定 layer 时，按 level 自动映射到对应父容器
        if level >= 80 or level == 9:
            key = cls.OVERLAY
        elif level >= 50 or level == 6:
            key = cls.MODAL
        elif level >= 20 or level == 4:
            key = cls.WINDOW
        elif level >= 1:
            key = cls.HUD
        else:
            key = cls.WORLD
        return cls._roots.get(key, get_ui_backend().get_game_ui())

    @classmethod
    def reset(cls) -> None:
        backend = get_ui_backend()
        for fid in list(cls._roots.values()):
            try:
                backend.destroy_frame(fid)
            except Exception:
                pass
        cls._roots.clear()


class Widget:
    """所有 UI 控件的基类"""

    _FRAME_TYPE: str = "BACKDROP"
    _FDF_TEMPLATE: str = "py_panel"

    # 全局存活控件注册表（frame_id -> Widget）
    _all_widgets: Dict[int, "Widget"] = {}
    _hit_cache_ver: int = 0

    def __init__(
        self,
        parent: Optional["Widget"] = None,
        x: float = 0.0,
        y: float = 0.0,
        w: float = 100.0,
        h: float = 100.0,
        *,
        name: Optional[str] = None,
        visible: bool = True,
        alpha: float = 1.0,
        level: int = 0,
        layer: Optional[str] = None,
        scale: float = 1.0,
        enabled: bool = True,
        interactive: bool = False,
        block_pointer: bool = False,
        anchor: int | str = Anchor.TOPLEFT,
        template: Optional[str] = None,
        frame_type: Optional[str] = None,
        _auto_create: bool = True,
    ) -> None:
        self._uid: int = _next_uid()
        self.name: str = name or f"py_ui_{self._uid}"
        self.parent: Optional[Widget] = parent
        self.children: List[Widget] = []

        self._x: float = float(x)
        self._y: float = float(y)
        self._w: float = float(w)
        self._h: float = float(h)
        self._visible: bool = bool(visible)
        self._alpha: float = max(0.0, min(1.0, float(alpha)))
        self._level: int = int(level)
        self._layer: Optional[str] = layer
        self._scale: float = float(scale)
        self._enabled: bool = bool(enabled)
        self.interactive: bool = bool(interactive)
        self.block_pointer: bool = bool(block_pointer)
        self._anchor: int = Anchor.parse(anchor)

        self._frame_type: str = frame_type or self._FRAME_TYPE
        self._template_name: str = template if template is not None else self._FDF_TEMPLATE

        self._frame_id: int = 0
        self._destroyed: bool = False
        self._bound_unit: Any = None
        self._lifetime_timer: Optional[FrameTimer] = None
        self._listeners: Dict[int, List[Callable[..., None]]] = {}
        self._named_listeners: Dict[str, List[Callable[..., None]]] = {}
        self._tooltip_cfg: Optional[Dict[str, Any]] = None
        self._tooltip_hooked: bool = False
        self._follow_cfg: Optional[Dict[str, Any]] = None

        if _auto_create:
            self._create_native()

    # ------------------------------------------------------------------
    # 属性访问
    # ------------------------------------------------------------------
    @property
    def backend(self) -> UIBackend:
        return get_ui_backend()

    @property
    def frame_id(self) -> int:
        return self._frame_id

    @property
    def destroyed(self) -> bool:
        return self._destroyed

    @property
    def x(self) -> float:
        return self._x

    @property
    def y(self) -> float:
        return self._y

    @property
    def w(self) -> float:
        return self._w

    @property
    def h(self) -> float:
        return self._h

    @property
    def visible(self) -> bool:
        return self._visible

    @property
    def alpha(self) -> float:
        return self._alpha

    @property
    def level(self) -> int:
        return self._level

    @property
    def scale(self) -> float:
        return self._scale

    @property
    def enabled(self) -> bool:
        return self._enabled

    # ------------------------------------------------------------------
    # 原生 Frame 创建与属性同步
    # ------------------------------------------------------------------
    def _create_native(self) -> None:
        if self.parent is not None:
            parent_fid = self.parent.frame_id
        else:
            parent_fid = UILayer.resolve_parent_fid(self._layer, self._level)
        tpl = fdf.resolve_template(self._template_name) if self._template_name else ""
        self._frame_id = self.backend.create_frame(
            self._frame_type,
            self.name,
            parent_fid,
            tpl,
            self._level,
            0,
        )
        if self._frame_id:
            Widget._all_widgets[self._frame_id] = self
            Widget._hit_cache_ver += 1
        if self.parent is not None and self not in self.parent.children:
            self.parent.children.append(self)

        self._apply_layout()
        self.backend.set_alpha(self._frame_id, int(round(self._alpha * 255)))
        if self._scale != 1.0:
            self.backend.set_scale(self._frame_id, self._scale)
        if not self._enabled:
            self.backend.set_enabled(self._frame_id, False)
        if not self._visible:
            self.backend.set_visible(self._frame_id, False)

    def _apply_layout(self) -> None:
        if not self._frame_id or self._destroyed:
            return
        ww, wh = px_to_war3_size(self._w, self._h)
        self.backend.set_size(self._frame_id, ww, wh)
        # 已通过 bind_unit 锚定在 3D 单位头顶的控件只改尺寸，绝不覆写为屏幕绝对锚点
        if self._bound_unit is not None:
            return
        self.backend.clear_points(self._frame_id)
        if self.parent is not None and self.parent.frame_id:
            dx, dy = px_to_war3_offset(self._x, self._y)
            self.backend.set_rel_point(
                self._frame_id,
                self._anchor,
                self.parent.frame_id,
                self._anchor,
                dx,
                dy,
            )
        else:
            wx, wy = px_to_war3_pos(self._x, self._y)
            self.backend.set_abs_point(self._frame_id, self._anchor, wx, wy)

    # ------------------------------------------------------------------
    # 布局与外观 API（均支持链式调用）
    # ------------------------------------------------------------------
    def set_pos(self, x: float, y: float) -> "Widget":
        self._x = float(x)
        self._y = float(y)
        self._apply_layout()
        return self

    def set_size(self, w: float, h: float) -> "Widget":
        self._w = float(w)
        self._h = float(h)
        self._apply_layout()
        return self

    def set_scale(self, scale: float) -> "Widget":
        self._scale = max(0.01, float(scale))
        if self._frame_id and not self._destroyed:
            self.backend.set_scale(self._frame_id, self._scale)
        return self

    def set_alpha(self, alpha: float) -> "Widget":
        """alpha 支持 0.0~1.0（若传入 > 1.0 则自动按 0~255 换算）"""
        v = float(alpha)
        if v > 1.0:
            v = v / 255.0
        clamped = max(0.0, min(1.0, v))
        if abs(clamped - self._alpha) < 1e-4:
            return self
        self._alpha = clamped
        if self._frame_id and not self._destroyed:
            self.backend.set_alpha(self._frame_id, int(round(self._alpha * 255)))
        return self

    def set_level(self, level: int) -> "Widget":
        lvl = int(level)
        if lvl == self._level:
            return self
        self._level = lvl
        Widget._hit_cache_ver += 1
        if self._frame_id and not self._destroyed:
            self.backend.set_priority(self._frame_id, self._level)
        return self

    def set_clip(self, enable: bool) -> "Widget":
        if self._frame_id and not self._destroyed:
            self.backend.set_clip(self._frame_id, bool(enable))
        return self

    def show(self) -> "Widget":
        if self._visible:
            return self
        self._visible = True
        if self._frame_id and not self._destroyed:
            self.backend.set_visible(self._frame_id, True)
        return self

    def hide(self) -> "Widget":
        if not self._visible:
            return self
        self._visible = False
        if self._frame_id and not self._destroyed:
            self.backend.set_visible(self._frame_id, False)
        return self

    def set_visible(self, visible: bool) -> "Widget":
        return self.show() if visible else self.hide()

    def toggle(self) -> "Widget":
        return self.hide() if self._visible else self.show()

    def set_enabled(self, enabled: bool) -> "Widget":
        self._enabled = bool(enabled)
        if self._frame_id and not self._destroyed:
            self.backend.set_enabled(self._frame_id, self._enabled)
        return self

    def set_lifetime(self, delay_ms: int) -> "Widget":
        """设置延迟自动销毁（毫秒）"""
        if self._lifetime_timer is not None:
            self._lifetime_timer.remove()
            self._lifetime_timer = None
        if delay_ms > 0:
            self._lifetime_timer = timer_wait(int(delay_ms), lambda _t=None: self.destroy())
        return self

    # ------------------------------------------------------------------
    # 绝对坐标与命中检测
    # ------------------------------------------------------------------
    def get_abs_pos(self) -> Tuple[float, float]:
        ax, ay = self._x, self._y
        p = self.parent
        while p is not None:
            ax += p._x
            ay += p._y
            p = p.parent
        return ax, ay

    def get_abs_rect(self) -> Tuple[float, float, float, float]:
        ax, ay = self.get_abs_pos()
        return ax, ay, self._w, self._h

    def effective_level(self) -> int:
        """计算有效渲染/命中层级（取自身与祖先最大层级，确保高优先级弹窗内按钮优先命中）"""
        lv = self._level
        p = self.parent
        while p is not None:
            if p._level > lv:
                lv = p._level
            p = p.parent
        return lv

    def contains_point(self, px: float, py: float) -> bool:
        ax, ay, aw, ah = self.get_abs_rect()
        return ax <= px <= ax + aw and ay <= py <= ay + ah

    def is_actually_visible(self) -> bool:
        if self._destroyed or not self._visible:
            return False
        p = self.parent
        while p is not None:
            if p._destroyed or not p._visible:
                return False
            p = p.parent
        return True

    # ------------------------------------------------------------------
    # 单位头顶绑定
    # ------------------------------------------------------------------
    def bind_unit(self, unit_obj: Any) -> bool:
        """将控件绑定到单位头顶（支持 core.Unit 对象或原生 unit 句柄）"""
        if not self._frame_id or self._destroyed:
            return False
        handle = getattr(unit_obj, "game_ref", getattr(unit_obj, "handle", unit_obj))
        ok = self.backend.bind_to_unit(self._frame_id, handle)
        if ok:
            self._bound_unit = unit_obj
        return ok

    def unbind_unit(self) -> bool:
        self._bound_unit = None
        if not self._frame_id or self._destroyed:
            return False
        return self.backend.unbind_frame(self._frame_id)

    # ------------------------------------------------------------------
    # 跟随鼠标（悬浮 HUD / 拖拽影子 / 鼠标提示通用能力）
    # ------------------------------------------------------------------
    def follow_mouse(
        self,
        enable: bool = True,
        *,
        offset_x: float = 16.0,
        offset_y: float = 16.0,
        center: bool = False,
        clamp_screen: bool = True,
        margin: float = 8.0,
        on_move: Optional[Callable[["Widget", float, float], None]] = None,
    ) -> "Widget":
        """开启/关闭控件实时跟随鼠标（自动鼠标穿透，防止挡住底层交互）"""
        from ui.u12_pointer import pointer

        if enable:
            self.interactive = False
            self.block_pointer = False
            if self._frame_id and not self._destroyed:
                self.backend.set_layer_style(self._frame_id, 0x2)
            self._follow_cfg = {
                "offset_x": float(offset_x),
                "offset_y": float(offset_y),
                "center": bool(center),
                "clamp_screen": bool(clamp_screen),
                "margin": float(margin),
                "on_move": on_move,
            }
            pointer.add_follower(self)
        else:
            self._follow_cfg = None
            pointer.remove_follower(self)
        return self

    # ------------------------------------------------------------------
    # 悬浮提示（Tooltip）
    # ------------------------------------------------------------------
    def set_tooltip(
        self,
        text: str | Callable[["Widget"], str],
        *,
        title: str | Callable[["Widget"], str] = "",
        icon: str = "",
        width: float = 340.0,
        follow_mouse: bool = True,
        refresh_ms: int = 0,
    ) -> "Widget":
        """绑定悬停提示：支持静态文本与动态回调；若当前正悬停在本控件上会立即实时刷新已打开的 Tooltip。"""
        has_dynamic = callable(text) or callable(title)
        resolved_refresh_ms = int(refresh_ms) if refresh_ms > 0 else (100 if has_dynamic else 0)
        self._tooltip_cfg = {
            "text": text,
            "title": title,
            "icon": str(icon),
            "width": float(width),
            "follow_mouse": bool(follow_mouse),
            "refresh_ms": resolved_refresh_ms,
        }
        if not self._tooltip_hooked:
            self._tooltip_hooked = True
            self.on("enter", self._on_tooltip_enter)
            self.on("leave", self._on_tooltip_leave)
        # 若鼠标正悬停在本控件上，立即同步刷新正在显示的 Tooltip 内容
        from ui.u10_tooltip import tooltip

        if tooltip.visible and tooltip.owner is self:
            t_text, t_title, t_icon = self._eval_tooltip_content()
            tooltip.update_text(t_text, title=t_title, icon=t_icon)
        return self

    def clear_tooltip(self) -> "Widget":
        self._tooltip_cfg = None
        from ui.u10_tooltip import tooltip

        tooltip.hide_if_owner(self)
        return self

    def _eval_tooltip_content(self) -> tuple[str, str, str]:
        cfg = self._tooltip_cfg or {}
        raw_text = cfg.get("text", "")
        raw_title = cfg.get("title", "")
        t_text = str(raw_text(self)) if callable(raw_text) else str(raw_text)
        t_title = str(raw_title(self)) if callable(raw_title) else str(raw_title)
        t_icon = str(cfg.get("icon", ""))
        return t_text, t_title, t_icon

    def _on_tooltip_enter(self, _widget: "Widget") -> None:
        if not self._tooltip_cfg or self._destroyed:
            return
        from ui.u10_tooltip import tooltip

        t_text, t_title, t_icon = self._eval_tooltip_content()
        rms = int(self._tooltip_cfg.get("refresh_ms", 0))
        tooltip.show_for(
            self,
            text=t_text,
            title=t_title,
            icon=t_icon,
            width=self._tooltip_cfg["width"],
            follow_mouse=self._tooltip_cfg.get("follow_mouse", True),
            refresh_fn=self._eval_tooltip_content if rms > 0 else None,
            refresh_ms=rms,
        )

    def _on_tooltip_leave(self, _widget: "Widget") -> None:
        from ui.u10_tooltip import tooltip

        tooltip.hide_if_owner(self)

    # ------------------------------------------------------------------
    # 本地异步事件监听（实机由 u12_pointer 全局指针统一路由，零 C++ 回调）
    # ------------------------------------------------------------------
    def on(self, event: str | int, callback: Callable[["Widget"], None]) -> "Widget":
        """监听本地事件（'click'/'right_click'/'hold_move'/'enter'/'leave'/'down'/'up'/'double_click'/'wheel'）"""
        self.interactive = True
        if isinstance(event, str) and event.lower() in ("right_click", "hold_move"):
            key = event.lower()
            bucket_n = self._named_listeners.setdefault(key, [])
            if callback not in bucket_n:
                bucket_n.append(callback)
            return self
        ev_id = event if isinstance(event, int) else _EVENT_NAME_TO_ID.get(str(event).lower())
        if ev_id is None:
            raise ValueError(f"未知的 UI 事件名: {event!r}")
        bucket = self._listeners.get(ev_id)
        if bucket is None:
            bucket = []
            self._listeners[ev_id] = bucket
            # 仅在 Mock 离线后端注册以便兼容 simulate_event 测试；War3 实机由 u12_pointer 纯 Python 驱动
            if self.backend.is_mock and self._frame_id and not self._destroyed:
                self.backend.register_event(self._frame_id, ev_id, self._dispatch_native_event)
        if callback not in bucket:
            bucket.append(callback)
        return self

    def off(self, event: str | int, callback: Optional[Callable[..., None]] = None) -> "Widget":
        if isinstance(event, str) and event.lower() in ("right_click", "hold_move"):
            key = event.lower()
            if callback is None:
                self._named_listeners.pop(key, None)
            else:
                b = self._named_listeners.get(key)
                if b and callback in b:
                    b.remove(callback)
            return self
        ev_id = event if isinstance(event, int) else _EVENT_NAME_TO_ID.get(str(event).lower())
        if ev_id is None:
            return self
        if callback is None:
            self._listeners.pop(ev_id, None)
        else:
            bucket = self._listeners.get(ev_id)
            if bucket and callback in bucket:
                bucket.remove(callback)
        return self

    def _emit_pointer_event(self, event_id: int) -> None:
        self._dispatch_native_event(self._frame_id, event_id)

    def _emit_named_event(self, name: str) -> None:
        if self._destroyed:
            return
        bucket = self._named_listeners.get(name)
        if not bucket:
            return
        for cb in list(bucket):
            try:
                cb(self)
            except Exception as exc:
                log_error(f"[UI.Widget] 控件 {self.name} 事件 {name} 回调异常: {exc}")

    def _dispatch_native_event(self, _frame_id: int, event_id: int) -> None:
        if self._destroyed:
            return
        bucket = self._listeners.get(event_id)
        if not bucket:
            return
        for cb in list(bucket):
            try:
                cb(self)
            except Exception as exc:
                log_error(f"[UI.Widget] 控件 {self.name} 事件 {event_id} 回调异常: {exc}")

    # ------------------------------------------------------------------
    # 生命周期销毁（幂等，自动递归销毁子控件）
    # ------------------------------------------------------------------
    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True

        if self._lifetime_timer is not None:
            self._lifetime_timer.remove()
            self._lifetime_timer = None

        # 先隐藏可能关联的 Tooltip
        if self._tooltip_hooked:
            try:
                from ui.u10_tooltip import tooltip

                tooltip.hide_if_owner(self)
            except Exception:
                pass

        # 递归销毁子控件（快照遍历）
        for child in list(self.children):
            child.destroy()
        self.children.clear()

        if self.parent is not None:
            try:
                self.parent.children.remove(self)
            except ValueError:
                pass
            self.parent = None

        if self._bound_unit is not None:
            self.backend.unbind_frame(self._frame_id)
            self._bound_unit = None

        try:
            from ui.u12_pointer import pointer

            pointer.notify_widget_destroyed(self)
        except Exception:
            pass

        try:
            from tools.keyboard_events import keyboard

            keyboard.notify_widget_destroyed(self)
        except Exception:
            pass

        self._listeners.clear()
        self._named_listeners.clear()

        if self._frame_id:
            Widget._all_widgets.pop(self._frame_id, None)
            Widget._hit_cache_ver += 1
            self.backend.destroy_frame(self._frame_id)
            self._frame_id = 0

    @classmethod
    def get_by_frame_id(cls, frame_id: int) -> Optional["Widget"]:
        return cls._all_widgets.get(frame_id)

    @classmethod
    def alive_count(cls) -> int:
        return len(cls._all_widgets)

    @classmethod
    def destroy_all(cls) -> None:
        """销毁全部顶层控件（用于测试清理或重置场景）"""
        roots = [w for w in list(cls._all_widgets.values()) if w.parent is None]
        for w in roots:
            w.destroy()
        # 兜底清理孤立节点
        for w in list(cls._all_widgets.values()):
            w.destroy()
        UILayer.reset()

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} name={self.name!r} fid={self._frame_id} rect=({self._x:.0f},{self._y:.0f},{self._w:.0f}x{self._h:.0f})>"
