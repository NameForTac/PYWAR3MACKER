# -*- coding: utf-8 -*-
"""
u10_tooltip.py — 全局悬浮提示框 Tooltip（增强防闪烁版）

修复与升级：
1. 默认开启 `follow_mouse=True`：丝滑跟随鼠标右下方移动，接近屏幕右/下边缘自动智能翻转到左/上方；
   也支持 `follow_mouse=False` 锚定在宿主控件旁。
2. 强制鼠标穿透（`interactive=False`, `block_pointer=False` + C++ 层 `IgnoreTrackEvents`），
   彻底杜绝「鼠标进入按钮 -> Tooltip 盖住鼠标 -> 触发 leave -> 隐藏 -> 再次 enter」的闪烁死循环！
3. 精准高度估算：先剥离 War3 颜色控制符（`|cAARRGGBB` / `|r`），按中英文字符实际宽度折行，
   不再出现文字溢框或多余黑底。
4. 支持 `update_text(...)` 在悬停期间实时刷新提示内容（如冷却倒计时）。
"""
from __future__ import annotations

import re
from typing import Any, Callable, Optional

from core.m05_timer import FrameTimer, loop as timer_loop
from ui.u01_constants import DESIGN_HEIGHT, DESIGN_WIDTH
from ui.u02_fdf import DEFAULT_TOOLTIP_BG
from ui.u04_widget import UILayer, Widget
from ui.u05_panel import Panel, Texture
from ui.u06_text import Text

_WAR3_COLOR_RE = re.compile(r"\|c[0-9a-fA-F]{8}|\|r", re.IGNORECASE)


def _strip_war3_tags(text: str) -> str:
    return _WAR3_COLOR_RE.sub("", str(text))


def _estimate_text_height(text: str, max_width: float, font_size: float = 15.0) -> float:
    """按中英文字符实际宽度估算多行正文像素高度（已剔除 War3 颜色代码）"""
    clean = _strip_war3_tags(text)
    if not clean:
        return 24.0
    line_h = font_size * 1.48
    max_units = max(8.0, float(max_width) / max(8.0, float(font_size)))
    total_lines = 0
    for para in clean.split("\n"):
        if not para:
            total_lines += 1
            continue
        units = 0.0
        lines = 1
        for ch in para:
            w = 0.56 if ord(ch) < 128 else 1.02
            if units + w > max_units and units > 0:
                lines += 1
                units = w
            else:
                units += w
        total_lines += lines
    return max(26.0, total_lines * line_h + 10.0)


class TooltipManager:
    """全局悬浮提示框管理器"""

    def __init__(self) -> None:
        self._root: Optional[Panel] = None
        self._icon: Optional[Texture] = None
        self._title: Optional[Text] = None
        self._body: Optional[Text] = None
        self._owner: Optional[Widget] = None
        self._last_width: float = 340.0
        self._created_uid: int = 0
        self._refresh_timer: Optional[FrameTimer] = None
        self._last_render_key: Optional[tuple[str, str, str, float]] = None

    def _ensure_ui(self) -> Panel:
        # 若有新控件在 Tooltip 之后创建，自动重建 Tooltip 确保在 War3 渲染链表最末尾（永远置顶）
        from ui import u04_widget

        if self._root is not None and not self._root.destroyed:
            if u04_widget._uid_counter <= self._created_uid:
                return self._root
            self._root.follow_mouse(False)
            self._root.destroy()
            self._root = None

        self._root = Panel(
            parent=None,
            x=0,
            y=0,
            w=340,
            h=120,
            image="",
            template="py_tooltip_bg",
            alpha=0.98,
            level=9,
            layer=UILayer.OVERLAY,
            visible=False,
            interactive=False,
            block_pointer=False,
            name="py_ui_tooltip_root",
        )
        self._root.backend.set_layer_style(self._root.frame_id, 0x2)
        self._icon = Texture(
            parent=self._root,
            image="",
            x=14,
            y=14,
            w=44,
            h=44,
            level=10,
            visible=False,
            interactive=False,
            block_pointer=False,
            name="py_ui_tooltip_icon",
        )
        self._icon.backend.set_layer_style(self._icon.frame_id, 0x2)
        self._title = Text(
            parent=self._root,
            text="",
            x=14,
            y=14,
            w=310,
            h=30,
            font_size=17,
            align="left",
            color="#FFD700",
            level=10,
            name="py_ui_tooltip_title",
        )
        self._body = Text(
            parent=self._root,
            text="",
            x=14,
            y=48,
            w=310,
            h=64,
            font_size=15,
            align="topleft",
            color="#FFFFFF",
            level=10,
            name="py_ui_tooltip_body",
        )
        self._created_uid = u04_widget._uid_counter
        return self._root

    @property
    def visible(self) -> bool:
        return bool(self._root is not None and not self._root.destroyed and self._root.visible)

    @property
    def owner(self) -> Optional[Widget]:
        return self._owner

    def _layout_content(self, *, text: str, title: str, icon: str, width: float) -> float:
        pad = 14.0
        has_icon = bool(icon)
        has_title = bool(title)
        body_w = max(120.0, float(width) - pad * 2)
        body_h = _estimate_text_height(text, body_w, font_size=15.0)

        header_h = 0.0
        if has_icon and self._icon is not None:
            self._icon.set_image(icon).set_pos(pad, pad).show()
            header_h = max(header_h, 46.0)
        elif self._icon is not None:
            self._icon.hide()

        if has_title and self._title is not None:
            tx = pad + (54.0 if has_icon else 0.0)
            tw = max(80.0, width - tx - pad)
            th = 44.0 if has_icon else 28.0
            self._title.set_pos(tx, pad).set_size(tw, th).set_text(title).show()
            header_h = max(header_h, th)
        elif self._title is not None:
            self._title.hide()

        body_y = pad + (header_h + 8.0 if header_h > 0 else 0.0)
        total_h = body_y + body_h + pad

        if self._body is not None:
            self._body.set_pos(pad, body_y).set_size(body_w, body_h).set_text(text)

        return total_h

    def _stop_refresh_timer(self) -> None:
        if self._refresh_timer is not None:
            self._refresh_timer.remove()
            self._refresh_timer = None

    def show_for(
        self,
        owner: Widget,
        *,
        text: str,
        title: str = "",
        icon: str = "",
        width: float = 340.0,
        margin: float = 12.0,
        follow_mouse: bool = True,
        refresh_fn: Optional[Callable[[], tuple[str, str, str]]] = None,
        refresh_ms: int = 0,
    ) -> None:
        self._stop_refresh_timer()
        root = self._ensure_ui()
        self._owner = owner
        self._last_width = float(width)

        total_h = self._layout_content(text=text, title=title, icon=icon, width=width)
        self._last_render_key = (str(text), str(title), str(icon), self._last_width)
        root.set_size(width, total_h)
        root.backend.bring_to_front(root.frame_id, priority=9)

        if refresh_fn is not None and refresh_ms > 0:
            def _tick_refresh(_t: Any = None) -> None:
                if not self.visible or self._owner is not owner or getattr(owner, "destroyed", False):
                    self.hide()
                    return
                try:
                    new_text, new_title, new_icon = refresh_fn()
                    self.update_text(new_text, title=new_title, icon=new_icon)
                except Exception:
                    pass

            self._refresh_timer = timer_loop(max(30, int(refresh_ms)), _tick_refresh)

        if follow_mouse:
            root.show()
            root.follow_mouse(True, offset_x=18.0, offset_y=18.0, clamp_screen=True, margin=margin)
            return

        root.follow_mouse(False)
        # 锚定模式：默认在控件右侧，超出右边界则放到左侧；垂直超出则向上钳位
        ox, oy, ow, oh = owner.get_abs_rect()
        px = ox + ow + margin
        if px + width > DESIGN_WIDTH - margin:
            px = max(margin, ox - width - margin)
        py = oy
        if py + total_h > DESIGN_HEIGHT - margin:
            py = max(margin, DESIGN_HEIGHT - total_h - margin)

        root.set_pos(px, py).show()

    def show_custom(
        self,
        owner_token: Any,
        *,
        text: str,
        title: str = "",
        icon: str = "",
        width: float = 280.0,
        margin: float = 12.0,
    ) -> None:
        """显示不绑定 UI Widget 的跟随鼠标提示（如鼠标悬停在游戏世界单位/物品上）"""
        self._stop_refresh_timer()
        root = self._ensure_ui()
        self._owner = owner_token
        self._last_width = float(width)
        total_h = self._layout_content(text=text, title=title, icon=icon, width=width)
        self._last_render_key = (str(text), str(title), str(icon), self._last_width)
        root.set_size(width, total_h)
        root.backend.bring_to_front(root.frame_id, priority=0)
        root.show()
        root.follow_mouse(True, offset_x=20.0, offset_y=20.0, clamp_screen=True, margin=margin)

    def update_text(self, text: str, *, title: Optional[str] = None, icon: Optional[str] = None) -> None:
        """在 Tooltip 显示期间动态更新文案并重新适配高度（内容未变化时自动跳过，零闪烁）"""
        if not self.visible or self._root is None or self._body is None:
            return
        cur_title = title if title is not None else (self._title.text if self._title and self._title.visible else "")
        cur_icon = icon if icon is not None else (self._icon.image if self._icon and self._icon.visible else "")
        key = (str(text), str(cur_title), str(cur_icon), self._last_width)
        if key == self._last_render_key:
            return
        self._last_render_key = key
        total_h = self._layout_content(text=text, title=cur_title, icon=cur_icon, width=self._last_width)
        self._root.set_size(self._last_width, total_h)

    def hide(self) -> None:
        self._stop_refresh_timer()
        self._owner = None
        self._last_render_key = None
        if self._root is not None and not self._root.destroyed:
            self._root.follow_mouse(False)
            self._root.hide()

    def hide_if_owner(self, owner: Widget) -> None:
        if self._owner is owner:
            self.hide()

    def reset(self) -> None:
        self._stop_refresh_timer()
        if self._root is not None and not self._root.destroyed:
            self._root.follow_mouse(False)
            self._root.destroy()
        self._root = None
        self._icon = None
        self._title = None
        self._body = None
        self._owner = None
        self._last_render_key = None


# 全局 Tooltip 单例
tooltip = TooltipManager()
