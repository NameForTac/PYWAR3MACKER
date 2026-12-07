# -*- coding: utf-8 -*-
"""
u06_text.py — 文本控件 Text

支持：
- 1920×1080 像素字号自动换算为 War3 字体高度
- 9 向对齐（topleft / top / topright / left / center / right / bottomleft / bottom / bottomright）
- 颜色设置（0xAARRGGBB、'#RRGGBB'、(r,g,b) 或直接在文本里写 War3 `|cAARRGGBB...|r`）
- 默认使用忽略鼠标穿透模板（不挡底层按钮点击）
"""
from __future__ import annotations

from typing import Optional, Tuple

from ui.u01_constants import Anchor, TextAlign, font_px_to_war3, parse_color
from ui.u02_fdf import DEFAULT_FONT
from ui.u04_widget import Widget


class Text(Widget):
    """原生文本控件（TEXT）"""

    _FRAME_TYPE = "TEXT"
    _FDF_TEMPLATE = "py_text"

    def __init__(
        self,
        parent: Optional[Widget] = None,
        text: str = "",
        x: float = 0.0,
        y: float = 0.0,
        w: float = 200.0,
        h: float = 32.0,
        *,
        font_size: float = 16.0,
        font_path: str = DEFAULT_FONT,
        align: str | int = "topleft",
        color: Optional[int | str | Tuple[int, ...]] = None,
        name: Optional[str] = None,
        visible: bool = True,
        alpha: float = 1.0,
        level: int = 1,
        scale: float = 1.0,
        anchor: int | str = Anchor.TOPLEFT,
        template: Optional[str] = None,
    ) -> None:
        self._text: str = str(text)
        self._font_size: float = float(font_size)
        self._font_path: str = str(font_path)
        self._align: str | int = align
        self._color: Optional[Tuple[int, int, int, int]] = parse_color(color) if color is not None else None

        super().__init__(
            parent=parent,
            x=x,
            y=y,
            w=w,
            h=h,
            name=name,
            visible=visible,
            alpha=alpha,
            level=level,
            scale=scale,
            anchor=anchor,
            template=template,
        )

        self.set_font(self._font_path, self._font_size)
        self.set_align(self._align)
        # C++ 引擎层强制忽略鼠标事件，防止文字层遮挡底层按钮点击（LAYER_STYLE_IGNORE_TRACK_EVENT = 0x2）
        self.backend.set_layer_style(self._frame_id, 0x2)
        if self._color is not None:
            a, r, g, b = self._color
            self.backend.set_color(self._frame_id, a, r, g, b)
        self.set_text(self._text)

    @property
    def text(self) -> str:
        return self._text

    @property
    def font_size(self) -> float:
        return self._font_size

    def set_text(self, text: str) -> "Text":
        new_text = str(text)
        self._text = new_text
        if getattr(self, "_rendered_text", None) == new_text:
            return self
        if self._frame_id and not self._destroyed:
            self._rendered_text = new_text
            self.backend.set_text(self._frame_id, self._text)
        return self

    def set_font(self, font_path: str, font_size: float, flag: int = 0) -> "Text":
        self._font_path = str(font_path)
        self._font_size = float(font_size)
        if self._frame_id and not self._destroyed:
            self.backend.set_font(self._frame_id, self._font_path, font_px_to_war3(self._font_size), flag)
        return self

    def set_font_size(self, font_size: float) -> "Text":
        self._font_size = float(font_size)
        if self._frame_id and not self._destroyed:
            self.backend.set_font_height(self._frame_id, font_px_to_war3(self._font_size))
        return self

    def set_align(self, align: str | int) -> "Text":
        self._align = align
        v_align, h_align = TextAlign.parse(align)
        if self._frame_id and not self._destroyed:
            self.backend.set_text_align(self._frame_id, v_align, h_align)
        return self

    def set_color(self, color: int | str | Tuple[int, ...]) -> "Text":
        a, r, g, b = parse_color(color)
        self._color = (a, r, g, b)
        if self._frame_id and not self._destroyed:
            self.backend.set_color(self._frame_id, a, r, g, b)
        return self
