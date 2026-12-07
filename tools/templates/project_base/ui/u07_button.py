# -*- coding: utf-8 -*-
"""
u07_button.py — 交互按钮 Button

组合结构：
- 底层 `Panel` 承接背景贴图与四态切换（normal / hover / active / disabled）
- 中层可选 `Text` 承接居中按钮标签文字
- 顶层 `GLUETEXTBUTTON` 承接鼠标事件（click / enter / leave / down / up / double_click / wheel）
- 可选冷却遮罩 `start_cd(duration_ms)`（基于 `core.m05_timer`，平滑缩减高度）
- 可选联机同步 `sync_key` + `on_sync_click`：本地点击后自动经 `u11_sync_bridge` 广播，
  在同步上下文安全回调 `on_sync_click(player, button, sync_data)`，彻底防联机异步。
"""
from __future__ import annotations

from typing import Any, Callable, Optional, Tuple

from core.m05_timer import FrameTimer, loop as timer_loop
from ui.u01_constants import Anchor, FrameEvent
from ui.u02_fdf import DEFAULT_BUTTON_TEX, DEFAULT_DARK_TEX
from ui.u04_widget import Widget
from ui.u05_panel import Panel, Texture
from ui.u06_text import Text


class Button(Panel):
    """多功能交互按钮"""

    def __init__(
        self,
        parent: Optional[Widget] = None,
        x: float = 0.0,
        y: float = 0.0,
        w: float = 120.0,
        h: float = 40.0,
        *,
        text: str = "",
        font_size: float = 16.0,
        text_color: Optional[int | str | Tuple[int, ...]] = None,
        normal_image: str = DEFAULT_BUTTON_TEX,
        hover_image: str = "",
        active_image: str = "",
        disabled_image: str = "",
        hover_scale: float = 1.0,
        on_click: Optional[Callable[["Button"], None]] = None,
        on_enter: Optional[Callable[["Button"], None]] = None,
        on_leave: Optional[Callable[["Button"], None]] = None,
        sync_key: Optional[str] = None,
        sync_data: Any = None,
        on_sync_click: Optional[Callable[..., None]] = None,
        name: Optional[str] = None,
        visible: bool = True,
        alpha: float = 1.0,
        level: int = 1,
        enabled: bool = True,
        anchor: int | str = Anchor.TOPLEFT,
        template: Optional[str] = None,
    ) -> None:
        self.normal_image: str = str(normal_image or "")
        self.hover_image: str = str(hover_image or "")
        self.active_image: str = str(active_image or "")
        self.disabled_image: str = str(disabled_image or "")
        self.hover_scale: float = float(hover_scale)
        self.sync_key: Optional[str] = sync_key
        self.sync_data: Any = sync_data
        self._on_sync_click = on_sync_click

        self._is_hovered: bool = False
        self._is_pressed: bool = False
        self._hover_scaled: bool = False
        self._base_rect: Tuple[float, float, float, float] = (float(x), float(y), float(w), float(h))
        self._cd_overlay: Optional[Texture] = None
        self._cd_text: Optional[Text] = None
        self._cd_timer: Optional[FrameTimer] = None
        self._cd_remaining_ms: int = 0
        self._cd_total_ms: int = 0

        # 底层 Panel 承接背景贴图与布局，直接由 u12_pointer 全局指针驱动交互（零 C++ 按钮回调，彻底不崩图）
        super().__init__(
            parent=parent,
            x=x,
            y=y,
            w=w,
            h=h,
            image=self.normal_image,
            name=name,
            visible=visible,
            alpha=alpha,
            level=level,
            interactive=True,
            block_pointer=True,
            anchor=anchor,
            template=template,
        )
        self._enabled = bool(enabled)

        # 文字标签（自动鼠标穿透）
        self._label: Optional[Text] = None
        if text:
            self._ensure_label(text, font_size, text_color)

        # 直接在自身挂载四态与同步点击响应（由 u12_pointer 统一分发）
        super().on("enter", self._handle_enter)
        super().on("leave", self._handle_leave)
        super().on("down", self._handle_down)
        super().on("up", self._handle_up)
        super().on("click", self._handle_click)

        if not self._enabled:
            self.set_enabled(False)

        if on_click is not None:
            self.on("click", on_click)
        if on_enter is not None:
            self.on("enter", on_enter)
        if on_leave is not None:
            self.on("leave", on_leave)

        if self.sync_key:
            self.bind_sync(self.sync_key, on_sync_click, data=self.sync_data)

    # ------------------------------------------------------------------
    # 事件与交互属性（纯 Python 指针驱动，完全兼容旧属性名 hit_frame_id）
    # ------------------------------------------------------------------
    @property
    def hit_frame_id(self) -> int:
        return self._frame_id

    @property
    def is_hovered(self) -> bool:
        return self._is_hovered

    @property
    def is_pressed(self) -> bool:
        return self._is_pressed

    @property
    def is_on_cooldown(self) -> bool:
        return self._cd_remaining_ms > 0

    def on(self, event: str | int, callback: Callable[["Button"], None]) -> "Button":
        is_hover_ev = event in (FrameEvent.MOUSE_ENTER, FrameEvent.MOUSE_LEAVE, "mouse_enter", "mouse_leave", "enter", "leave")

        def _wrapped(_w: Widget) -> None:
            if self._destroyed:
                return
            if not is_hover_ev and not self._enabled:
                return
            callback(self)

        super().on(event, _wrapped)
        return self

    def set_tooltip(
        self,
        text: str | Callable[["Widget"], str],
        *,
        title: str | Callable[["Widget"], str] = "",
        icon: str = "",
        width: float = 340.0,
        follow_mouse: bool = True,
        refresh_ms: int = 0,
    ) -> "Button":
        super().set_tooltip(
            text,
            title=title,
            icon=icon,
            width=width,
            follow_mouse=follow_mouse,
            refresh_ms=refresh_ms,
        )
        return self

    def set_size(self, w: float, h: float) -> "Button":
        super().set_size(w, h)
        if self._label is not None and not self._label.destroyed:
            self._label.set_size(w, h)
        return self

    def set_enabled(self, enabled: bool) -> "Button":
        self._enabled = bool(enabled)
        self._refresh_visual()
        return self

    def _ensure_label(
        self,
        text: str = "",
        font_size: float = 16.0,
        color: Optional[int | str | Tuple[int, ...]] = None,
    ) -> Text:
        if self._label is None or self._label.destroyed:
            self._label = Text(
                parent=self,
                text=text,
                x=0,
                y=0,
                w=self._w,
                h=self._h,
                font_size=font_size,
                align="center",
                color=color,
                level=self._level + 1,
            )
        return self._label

    def set_text(self, text: str) -> "Button":
        lbl = self._ensure_label(text)
        lbl.set_text(text)
        return self

    @property
    def text(self) -> str:
        return self._label.text if self._label is not None else ""

    # ------------------------------------------------------------------
    # 四态视觉与悬停缩放动画
    # ------------------------------------------------------------------
    def _refresh_visual(self) -> None:
        if self._destroyed:
            return
        if not self._enabled and self.disabled_image:
            self.set_image(self.disabled_image)
        elif self._is_pressed and self.active_image:
            self.set_image(self.active_image)
        elif self._is_hovered and self.hover_image:
            self.set_image(self.hover_image)
        elif self.normal_image:
            self.set_image(self.normal_image)

    def _apply_hover_scale(self, hovered: bool) -> None:
        if self.hover_scale == 1.0 or self._destroyed:
            return
        if hovered and not self._hover_scaled:
            self._base_rect = (self._x, self._y, self._w, self._h)
            bx, by, bw, bh = self._base_rect
            nw, nh = bw * self.hover_scale, bh * self.hover_scale
            self._scale = self.hover_scale
            self._hover_scaled = True
            super().set_pos(bx - (nw - bw) * 0.5, by - (nh - bh) * 0.5)
            self.set_size(nw, nh)
        elif not hovered and self._hover_scaled:
            bx, by, bw, bh = self._base_rect
            self._scale = 1.0
            self._hover_scaled = False
            super().set_pos(bx, by)
            self.set_size(bw, bh)

    def _handle_enter(self, _hit: Widget) -> None:
        if not self._enabled:
            return
        self._is_hovered = True
        self._apply_hover_scale(True)
        self._refresh_visual()

    def _handle_leave(self, _hit: Widget) -> None:
        self._is_hovered = False
        self._is_pressed = False
        self._apply_hover_scale(False)
        self._refresh_visual()

    def _handle_down(self, _hit: Widget) -> None:
        if not self._enabled:
            return
        self._is_pressed = True
        self._refresh_visual()

    def _handle_up(self, _hit: Widget) -> None:
        self._is_pressed = False
        self._refresh_visual()

    def _handle_click(self, _hit: Widget) -> None:
        if not self._enabled or self._destroyed:
            return
        if self.sync_key:
            from ui.u11_sync_bridge import ui_sync

            ui_sync.emit_click(self.sync_key, self.sync_data)

    # ------------------------------------------------------------------
    # 联机同步绑定（本地点击 -> MHSyncEvent 广播 -> 全体玩家同步执行）
    # ------------------------------------------------------------------
    def bind_sync(
        self,
        sync_key: str,
        handler: Optional[Callable[..., None]] = None,
        *,
        data: Any = None,
    ) -> "Button":
        from ui.u11_sync_bridge import ui_sync

        self.sync_key = str(sync_key)
        if data is not None:
            self.sync_data = data
        self._on_sync_click = handler
        ui_sync.register_button(self.sync_key, self, handler)
        return self

    # ------------------------------------------------------------------
    # 冷却遮罩动画（单位：毫秒）
    # ------------------------------------------------------------------
    def start_cd(
        self,
        duration_ms: int,
        *,
        remaining_ms: Optional[int] = None,
        overlay_image: str = DEFAULT_DARK_TEX,
        on_finish: Optional[Callable[["Button"], None]] = None,
    ) -> "Button":
        self.clear_cd()
        total = max(1, int(duration_ms))
        rem = total if remaining_ms is None else max(0, int(remaining_ms))
        if rem <= 0:
            return self

        self._cd_total_ms = total
        self._cd_remaining_ms = rem
        self.set_scale(1.0)
        self.set_enabled(False)

        init_ratio = max(0.0, min(1.0, rem / total))
        init_h = max(1.0, self._h * init_ratio)

        if self._cd_overlay is None or self._cd_overlay.destroyed:
            self._cd_overlay = Texture(
                parent=self,
                image=overlay_image,
                x=0.0,
                y=self._h - init_h,
                w=self._w,
                h=init_h,
                alpha=0.65,
                level=self._level + 1,
            )
        else:
            self._cd_overlay.set_image(overlay_image)
            self._cd_overlay.set_pos(0.0, self._h - init_h)
            self._cd_overlay.set_size(self._w, init_h)
            self._cd_overlay.show()

        def _fmt_cd(ms: int) -> str:
            s = ms / 1000.0
            return f"{int(s + 0.999)}" if s >= 10.0 else f"{s:.1f}"

        if self._cd_text is None or self._cd_text.destroyed:
            self._cd_text = Text(
                parent=self,
                text=_fmt_cd(rem),
                x=0.0,
                y=max(0.0, (self._h - 24.0) * 0.5),
                w=self._w,
                h=24.0,
                font_size=16.0,
                align="center",
                color="#FFE066",
                level=self._level + 2,
            )
        else:
            self._cd_text.set_text(_fmt_cd(rem)).show()

        step_ms = 50

        def _tick(_t: Any = None) -> None:
            if self._destroyed:
                self.clear_cd()
                return
            self._cd_remaining_ms -= step_ms
            if self._cd_remaining_ms <= 0:
                self.clear_cd()
                if on_finish is not None:
                    on_finish(self)
                return
            ratio = self._cd_remaining_ms / self._cd_total_ms
            h = max(1.0, self._h * ratio)
            if self._cd_overlay is not None and not self._cd_overlay.destroyed:
                self._cd_overlay.set_pos(0.0, self._h - h)
                self._cd_overlay.set_size(self._w, h)
            if self._cd_text is not None and not self._cd_text.destroyed:
                self._cd_text.set_text(_fmt_cd(self._cd_remaining_ms))

        self._cd_timer = timer_loop(step_ms, _tick)
        return self

    def clear_cd(self) -> "Button":
        if self._cd_timer is not None:
            self._cd_timer.remove()
            self._cd_timer = None
        self._cd_remaining_ms = 0
        self._cd_total_ms = 0
        if self._cd_overlay is not None and not self._cd_overlay.destroyed:
            self._cd_overlay.hide()
        if self._cd_text is not None and not self._cd_text.destroyed:
            self._cd_text.hide()
        if not self._destroyed:
            self.set_enabled(True)
        return self

    def destroy(self) -> None:
        if self._cd_timer is not None:
            self._cd_timer.remove()
            self._cd_timer = None
        if self.sync_key:
            try:
                from ui.u11_sync_bridge import ui_sync

                ui_sync.unregister_button(self.sync_key, self)
            except Exception:
                pass
        super().destroy()
