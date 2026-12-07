# -*- coding: utf-8 -*-
"""
u08_progress.py — 进度条控件 Progress

组成：
- 底层背景板（Panel）
- 前景填充条（Texture，随比例平滑改变宽度）
- 可选居中文本（Text，默认显示 `cur / max (pct%)`）
"""
from __future__ import annotations

from typing import Callable, Optional, Tuple

from ui.u01_constants import Anchor, parse_color
from ui.u02_fdf import (
    DEFAULT_BAR_BLUE,
    DEFAULT_BAR_GREEN,
    DEFAULT_BAR_RED,
    DEFAULT_BAR_TEX,
    DEFAULT_BAR_YELLOW,
    DEFAULT_DARK_TEX,
)
from ui.u04_widget import Widget
from ui.u05_panel import Panel, Texture
from ui.u06_text import Text


def _pick_bar_texture(bar_image: str, bar_color: Optional[int | str | Tuple[int, ...]]) -> str:
    """当未显式指定自定义贴图且传了 bar_color 时，自动映射到 War3 原生彩色 TeamColor 贴图"""
    if bar_image != DEFAULT_BAR_TEX or bar_color is None:
        return bar_image
    _, r, g, b = parse_color(bar_color)
    if r >= g and r >= b:
        if g > 140:
            return DEFAULT_BAR_YELLOW
        return DEFAULT_BAR_RED
    if b >= r and b >= g:
        return DEFAULT_BAR_BLUE
    return DEFAULT_BAR_GREEN


class Progress(Panel):
    """通用血条 / 蓝条 / 经验条 / 读条控件"""

    def __init__(
        self,
        parent: Optional[Widget] = None,
        x: float = 0.0,
        y: float = 0.0,
        w: float = 240.0,
        h: float = 24.0,
        *,
        bg_image: str = DEFAULT_DARK_TEX,
        bar_image: str = DEFAULT_BAR_TEX,
        bar_color: Optional[int | str | Tuple[int, ...]] = None,
        padding: float = 2.0,
        show_text: bool = True,
        font_size: float = 14.0,
        text_format: Optional[Callable[[float, float, float], str]] = None,
        value: float = 100.0,
        max_value: float = 100.0,
        name: Optional[str] = None,
        visible: bool = True,
        alpha: float = 1.0,
        level: int = 1,
        anchor: int | str = Anchor.TOPLEFT,
    ) -> None:
        self._padding: float = float(padding)
        self._show_text: bool = bool(show_text)
        self._text_format = text_format
        self._value: float = 0.0
        self._max_value: float = max(0.0001, float(max_value))
        self._ratio: float = 0.0

        super().__init__(
            parent=parent,
            x=x,
            y=y,
            w=w,
            h=h,
            image=bg_image,
            name=name,
            visible=visible,
            alpha=alpha,
            level=level,
            anchor=anchor,
        )

        inner_w = max(1.0, self._w - self._padding * 2)
        inner_h = max(1.0, self._h - self._padding * 2)

        resolved_bar_img = _pick_bar_texture(bar_image, bar_color)
        self._bar = Texture(
            parent=self,
            image=resolved_bar_img,
            x=self._padding,
            y=self._padding,
            w=inner_w,
            h=inner_h,
            level=level + 1,
        )

        self._text: Optional[Text] = None
        if self._show_text:
            self._text = Text(
                parent=self,
                text="",
                x=0,
                y=0,
                w=self._w,
                h=self._h,
                font_size=font_size,
                align="center",
                level=level + 2,
            )

        self.set_value(value, max_value)

    @property
    def value(self) -> float:
        return self._value

    @property
    def max_value(self) -> float:
        return self._max_value

    @property
    def ratio(self) -> float:
        return self._ratio

    def set_bar_color(self, color: int | str | Tuple[int, ...]) -> "Progress":
        self._bar.set_color(color)
        return self

    def set_bar_image(self, image: str) -> "Progress":
        self._bar.set_image(image)
        return self

    def set_ratio(self, ratio: float, *, label: Optional[str] = None) -> "Progress":
        r = max(0.0, min(1.0, float(ratio)))
        self._ratio = r
        inner_max_w = max(1.0, self._w - self._padding * 2)
        inner_h = max(1.0, self._h - self._padding * 2)
        if r <= 0.0001:
            self._bar.hide()
        else:
            self._bar.show()
            self._bar.set_size(max(1.0, inner_max_w * r), inner_h)
        if self._text is not None and label is not None:
            self._text.set_text(label)
        return self

    def set_value(self, value: float, max_value: Optional[float] = None) -> "Progress":
        if max_value is not None:
            self._max_value = float(max_value)
        self._value = float(value)
        ratio = 0.0 if self._max_value <= 0 else (self._value / self._max_value)
        clamped = max(0.0, min(1.0, ratio))
        label: Optional[str] = None
        if self._text is not None:
            if self._text_format is not None:
                label = self._text_format(self._value, self._max_value, clamped * 100.0)
            else:
                label = f"{self._value:.0f} / {self._max_value:.0f} ({clamped * 100.0:.0f}%)"
        return self.set_ratio(clamped, label=label)
