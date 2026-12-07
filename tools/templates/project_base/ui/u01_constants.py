# -*- coding: utf-8 -*-
"""
u01_constants.py — UI 常量定义与 1920×1080 虚拟坐标系转换

设计说明：
- 统一采用 1920×1080 虚拟设计分辨率，左上角为 (0, 0)，右下角为 (1920, 1080)。
- 自动映射到 War3 原生 0.8 × 0.6 归一化屏幕坐标系（左下角为 (0, 0)，右上角为 (0.8, 0.6)）。
- 常量值与 MemoryHack `constant.j` 保持 100% 一致。
"""
from __future__ import annotations

from typing import Tuple

# ---------------------------------------------------------------------------
# 虚拟设计分辨率与 War3 原生坐标系
# ---------------------------------------------------------------------------
DESIGN_WIDTH: float = 1920.0
DESIGN_HEIGHT: float = 1080.0
WAR3_SCREEN_WIDTH: float = 0.8
WAR3_SCREEN_HEIGHT: float = 0.6


# ---------------------------------------------------------------------------
# Frame 锚点（对应 War3 / MemHack ANCHOR 0~8）
# ---------------------------------------------------------------------------
class Anchor:
    TOPLEFT = 0
    TOP = 1
    TOPRIGHT = 2
    LEFT = 3
    CENTER = 4
    RIGHT = 5
    BOTTOMLEFT = 6
    BOTTOM = 7
    BOTTOMRIGHT = 8

    _NAME_MAP = {
        "topleft": TOPLEFT,
        "top": TOP,
        "topright": TOPRIGHT,
        "left": LEFT,
        "center": CENTER,
        "right": RIGHT,
        "bottomleft": BOTTOMLEFT,
        "bottom": BOTTOM,
        "bottomright": BOTTOMRIGHT,
    }

    @classmethod
    def parse(cls, value: int | str) -> int:
        if isinstance(value, int):
            return value
        return cls._NAME_MAP.get(str(value).lower(), cls.TOPLEFT)


# ---------------------------------------------------------------------------
# MHFrame 本地事件 ID（来自 constant.j）
# ---------------------------------------------------------------------------
class FrameEvent:
    MOUSE_ENTER = 0x1D
    MOUSE_LEAVE = 0x1E
    MOUSE_DOWN = 0x1F
    MOUSE_UP = 0x20
    MOUSE_CLICK = 0x21
    MOUSE_DOUBLE_CLICK = 0x22
    MOUSE_SCROLL = 0x23
    TICK = 0x33


# ---------------------------------------------------------------------------
# 文本对齐常量（来自 constant.j）
# ---------------------------------------------------------------------------
class TextAlign:
    # 垂直对齐 (MHFrame_SetTextAlign 第 2 参数)
    VERTEX_TOP = 0x0
    VERTEX_CENTER = 0x1
    VERTEX_BOTTOM = 0x2

    # 水平对齐 (MHFrame_SetTextAlign 第 3 参数)
    HORIZON_LEFT = 0x3
    HORIZON_CENTER = 0x4
    HORIZON_RIGHT = 0x5

    # 9 向便捷映射 -> (vertex_align, horizon_align)
    _PRESETS = {
        "topleft": (VERTEX_TOP, HORIZON_LEFT),
        "top": (VERTEX_TOP, HORIZON_CENTER),
        "topright": (VERTEX_TOP, HORIZON_RIGHT),
        "left": (VERTEX_CENTER, HORIZON_LEFT),
        "center": (VERTEX_CENTER, HORIZON_CENTER),
        "right": (VERTEX_CENTER, HORIZON_RIGHT),
        "bottomleft": (VERTEX_BOTTOM, HORIZON_LEFT),
        "bottom": (VERTEX_BOTTOM, HORIZON_CENTER),
        "bottomright": (VERTEX_BOTTOM, HORIZON_RIGHT),
        0: (VERTEX_TOP, HORIZON_LEFT),
        1: (VERTEX_TOP, HORIZON_CENTER),
        2: (VERTEX_TOP, HORIZON_RIGHT),
        3: (VERTEX_CENTER, HORIZON_LEFT),
        4: (VERTEX_CENTER, HORIZON_CENTER),
        5: (VERTEX_CENTER, HORIZON_RIGHT),
        6: (VERTEX_BOTTOM, HORIZON_LEFT),
        7: (VERTEX_BOTTOM, HORIZON_CENTER),
        8: (VERTEX_BOTTOM, HORIZON_RIGHT),
    }

    @classmethod
    def parse(cls, align: str | int) -> Tuple[int, int]:
        if isinstance(align, str):
            return cls._PRESETS.get(align.lower(), (cls.VERTEX_TOP, cls.HORIZON_LEFT))
        return cls._PRESETS.get(align, (cls.VERTEX_TOP, cls.HORIZON_LEFT))


# ---------------------------------------------------------------------------
# 坐标与尺寸转换函数
# ---------------------------------------------------------------------------
def px_to_war3_pos(x: float, y: float) -> Tuple[float, float]:
    """将 1920×1080 左上角像素坐标转为 War3 0.8×0.6 左下角屏幕坐标"""
    wx = (float(x) / DESIGN_WIDTH) * WAR3_SCREEN_WIDTH
    wy = ((DESIGN_HEIGHT - float(y)) / DESIGN_HEIGHT) * WAR3_SCREEN_HEIGHT
    return wx, wy


def px_to_war3_offset(dx: float, dy: float) -> Tuple[float, float]:
    """将 1920×1080 像素偏移（向右为正、向下为正）转为 War3 相对偏移（向右为正、向上为正）"""
    wx = (float(dx) / DESIGN_WIDTH) * WAR3_SCREEN_WIDTH
    wy = -(float(dy) / DESIGN_HEIGHT) * WAR3_SCREEN_HEIGHT
    return wx, wy


def px_to_war3_size(w: float, h: float) -> Tuple[float, float]:
    """将 1920×1080 像素宽高转为 War3 0.8×0.6 尺寸"""
    ww = (float(w) / DESIGN_WIDTH) * WAR3_SCREEN_WIDTH
    wh = (float(h) / DESIGN_HEIGHT) * WAR3_SCREEN_HEIGHT
    return ww, wh


def war3_to_px_pos(wx: float, wy: float) -> Tuple[float, float]:
    """将 War3 0.8×0.6 左下角屏幕坐标转为 1920×1080 左上角像素坐标"""
    x = (float(wx) / WAR3_SCREEN_WIDTH) * DESIGN_WIDTH
    y = DESIGN_HEIGHT - (float(wy) / WAR3_SCREEN_HEIGHT) * DESIGN_HEIGHT
    return x, y


def war3_to_px_size(ww: float, wh: float) -> Tuple[float, float]:
    """将 War3 0.8×0.6 尺寸转为 1920×1080 像素宽高"""
    w = (float(ww) / WAR3_SCREEN_WIDTH) * DESIGN_WIDTH
    h = (float(wh) / WAR3_SCREEN_HEIGHT) * DESIGN_HEIGHT
    return w, h


def font_px_to_war3(font_size: float) -> float:
    """将设计字号（如 16, 18, 24）转换为 War3 Frame 字体高度"""
    # War3 0.6 高度对应 1080px，16px 约对应 0.011~0.013；采用 0.00072 系数视觉最贴近 1080p
    return max(0.004, float(font_size) * 0.00072)


def pack_argb(alpha: int, red: int, green: int, blue: int) -> int:
    """打包 0xAARRGGBB 整数色值"""
    a = max(0, min(255, int(alpha)))
    r = max(0, min(255, int(red)))
    g = max(0, min(255, int(green)))
    b = max(0, min(255, int(blue)))
    return (a << 24) | (r << 16) | (g << 8) | b


def parse_color(color: int | str | Tuple[int, ...]) -> Tuple[int, int, int, int]:
    """解析颜色为 (a, r, g, b)，支持 0xAARRGGBB、'#RRGGBB'/'#AARRGGBB'、(r,g,b)/(a,r,g,b)"""
    if isinstance(color, int):
        a = (color >> 24) & 0xFF
        r = (color >> 16) & 0xFF
        g = (color >> 8) & 0xFF
        b = color & 0xFF
        if color <= 0xFFFFFF:
            a = 255
        return a, r, g, b
    if isinstance(color, str):
        s = color.strip().lstrip("#")
        if s.startswith("0x") or s.startswith("0X"):
            s = s[2:]
        if len(s) == 6:
            return 255, int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        if len(s) == 8:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), int(s[6:8], 16)
        return 255, 255, 255, 255
    if isinstance(color, (tuple, list)):
        if len(color) == 3:
            return 255, int(color[0]), int(color[1]), int(color[2])
        if len(color) >= 4:
            return int(color[0]), int(color[1]), int(color[2]), int(color[3])
    return 255, 255, 255, 255


def format_big_number(value: float) -> str:
    """支持 64 位千亿级数值自动简写（万 / 亿 / 兆）"""
    v = float(value)
    av = abs(v)
    if av >= 1e12:
        return f"{v / 1e12:.2f}兆"
    if av >= 1e8:
        return f"{v / 1e8:.2f}亿"
    if av >= 1e5:
        return f"{v / 1e4:.1f}万"
    return f"{v:.0f}"
