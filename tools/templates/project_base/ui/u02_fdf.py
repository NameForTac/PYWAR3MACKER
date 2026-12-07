# -*- coding: utf-8 -*-
"""
u02_fdf.py — 动态 FDF 模板释放与 TOC 加载管理器

特性：
- 内置一套零外部资源依赖的标准 FDF 模板（使用 War3 原生自带贴图与字体，空地图也能直接跑）。
- 支持运行期通过 `fdf.register(name, block)` 动态追加自定义 FDF 模板。
- 支持释放 `.fdf` + `.toc` 文件并调用 `ui_backend.load_toc(...)` 加载。
- 如果运行环境不允许写文件或加载 TOC 失败，自动降级为 `base_frame=""`（MHFrame_CreateEx 原生无模板模式），保证绝不报错。
"""
from __future__ import annotations

import atexit
import os
import struct
from typing import Dict, List, Optional

from core.m01_platform import log_info, log_warn
from core.m02_event import Events, bus

# 魔兽原生透明/通用背景贴图（1.27a 内置，无需导入任何外部资源）
DEFAULT_PANEL_TEX = "UI\\Widgets\\ToolTips\\Human\\human-tooltip-background.blp"
DEFAULT_TOOLTIP_BG = "UI\\Widgets\\ToolTips\\Human\\human-tooltip-background.blp"
DEFAULT_TOOLTIP_BORDER = "UI\\Widgets\\ToolTips\\Human\\human-tooltip-border.blp"
DEFAULT_BUTTON_TEX = "UI\\Widgets\\Console\\Human\\CommandButton\\human-activebutton.blp"
DEFAULT_BAR_TEX = "ReplaceableTextures\\TeamColor\\TeamColor06.blp"
DEFAULT_BAR_RED = "ReplaceableTextures\\TeamColor\\TeamColor00.blp"
DEFAULT_BAR_BLUE = "ReplaceableTextures\\TeamColor\\TeamColor01.blp"
DEFAULT_BAR_GREEN = "ReplaceableTextures\\TeamColor\\TeamColor06.blp"
DEFAULT_BAR_YELLOW = "ReplaceableTextures\\TeamColor\\TeamColor04.blp"
DEFAULT_DARK_TEX = "UI\\Widgets\\EscMenu\\Human\\human-options-menu-background.blp"
DEFAULT_OOM_BLUE_TEX = "ui\\_py_oom_blue.tga"
DEFAULT_GRAY_MASK_TEX = "ui\\_py_gray_mask.tga"
DEFAULT_FONT = ""


# 魔兽争霸 III 12 玩家标准 RGB 队伍色（0=红..11=棕）
WAR3_TEAM_RGB: tuple[tuple[int, int, int], ...] = (
    (255, 3, 3),     # 00 红
    (0, 66, 255),    # 01 蓝
    (28, 230, 185),  # 02 青
    (84, 0, 129),    # 03 紫
    (255, 252, 1),   # 04 黄
    (254, 138, 14),  # 05 橙
    (32, 192, 0),    # 06 绿
    (229, 91, 176),  # 07 粉
    (149, 150, 151), # 08 灰
    (126, 191, 241), # 09 浅蓝
    (16, 98, 70),    # 10 深绿
    (78, 42, 4),     # 11 棕
)


def _write_hero_diamond_tga(file_path: str, r: int, g: int, b: int, size: int = 16) -> None:
    """写出 16×16 魔兽原版风格带白边+队色填充的菱形英雄小地图图标（32-bit BGRA TGA）。"""
    header = struct.pack(
        "<BBBHHBHHHHBB",
        0, 0, 2,
        0, 0, 0,
        0, 0,
        size, size,
        32, 8,
    )
    half = (size - 1) * 0.5
    buf = bytearray()
    for y in range(size):
        for x in range(size):
            d = abs(x - half) + abs(y - half)
            if d <= half - 1.5:
                buf.extend((b, g, r, 255))
            elif d <= half:
                buf.extend((255, 255, 255, 245))
            elif d <= half + 0.9:
                buf.extend((255, 255, 255, 90))
            else:
                buf.extend((0, 0, 0, 0))
    with open(file_path, "wb") as f:
        f.write(header)
        f.write(buf)


def _write_crosshair_tga(file_path: str, r: int, g: int, b: int, size: int = 32) -> None:
    """写出 32×32 魔兽原版风格黑边十字准星圆环图标（32-bit BGRA TGA，支持透明混合）。"""
    header = struct.pack(
        "<BBBHHBHHHHBB",
        0, 0, 2,
        0, 0, 0,
        0, 0,
        size, size,
        32, 8,
    )
    half = (size - 1) * 0.5
    buf = bytearray()
    for y in range(size):
        dy = y - half
        ady = abs(dy)
        for x in range(size):
            dx = x - half
            adx = abs(dx)
            dist = (dx * dx + dy * dy) ** 0.5
            # 圆环 + 4 向十字刻度 + 中心点（带 1px 黑色描边，清晰醒目）
            in_ring = 8.2 <= dist <= 11.0
            in_ring_border = (7.0 <= dist < 8.2) or (11.0 < dist <= 12.2)
            in_tick = (
                (adx <= 1.2 and 7.0 <= ady <= 14.2)
                or (ady <= 1.2 and 7.0 <= adx <= 14.2)
                or (adx <= 1.4 and ady <= 1.4)
            )
            in_tick_border = (
                (adx <= 2.3 and 6.0 <= ady <= 15.2)
                or (ady <= 2.3 and 6.0 <= adx <= 15.2)
                or (adx <= 2.4 and ady <= 2.4)
            )
            if in_tick or in_ring:
                buf.extend((b, g, r, 255))
            elif in_tick_border or in_ring_border:
                buf.extend((0, 0, 0, 225))
            else:
                buf.extend((0, 0, 0, 0))
    with open(file_path, "wb") as f:
        f.write(header)
        f.write(buf)


def _write_solid_tga(file_path: str, r: int, g: int, b: int, a: int, size: int = 8) -> None:
    """写出极简 32-bit BGRA 无压缩 TGA 贴图（魔兽 1.27a 原生支持真实 Alpha 通道半透明混合）。"""
    header = struct.pack(
        "<BBBHHBHHHHBB",
        0,          # id length
        0,          # color map type
        2,          # image type: uncompressed true-color
        0, 0, 0,    # color map spec
        0, 0,       # x, y origin
        size, size, # width, height
        32,         # 32-bit BGRA
        8,          # 8-bit alpha channel
    )
    pixel = bytes((int(b) & 0xFF, int(g) & 0xFF, int(r) & 0xFF, int(a) & 0xFF))
    data = header + pixel * (size * size)
    with open(file_path, "wb") as f:
        f.write(data)

# 标准内置 FDF 模板块
BUILTIN_FDF_TEMPLATES: Dict[str, str] = {
    "py_panel": (
        'Frame "BACKDROP" "py_panel" {\n'
        '    BackdropBlendAll,\n'
        f'    BackdropBackground "{DEFAULT_PANEL_TEX}",\n'
        '}\n'
    ),
    "py_tooltip_bg": (
        'Frame "BACKDROP" "py_tooltip_bg" {\n'
        '    BackdropBlendAll,\n'
        '    BackdropTileBackground,\n'
        f'    BackdropBackground "{DEFAULT_TOOLTIP_BG}",\n'
        '    BackdropCornerFlags "UL|UR|BL|BR|T|L|B|R",\n'
        '    BackdropCornerSize 0.01,\n'
        '    BackdropBackgroundInsets 0.002 0.002 0.002 0.002,\n'
        f'    BackdropEdgeFile "{DEFAULT_TOOLTIP_BORDER}",\n'
        '}\n'
    ),
    "py_top_btn": (
        'Frame "BACKDROP" "py_top_btn" {\n'
        '    BackdropBlendAll,\n'
        '    BackdropTileBackground,\n'
        '    BackdropBackground "UI\\Widgets\\EscMenu\\Human\\human-options-menu-background.blp",\n'
        '    BackdropCornerFlags "UL|UR|BL|BR|T|L|B|R",\n'
        '    BackdropCornerSize 0.009,\n'
        '    BackdropBackgroundInsets 0.002 0.002 0.002 0.002,\n'
        '    BackdropEdgeFile "UI\\Widgets\\EscMenu\\Human\\human-options-button-border-up.blp",\n'
        '}\n'
    ),
    "py_button": (
        'Frame "GLUETEXTBUTTON" "py_button" {\n'
        '    ControlStyle "AUTOTRACK",\n'
        '}\n'
    ),
    "py_text": (
        'Frame "TEXT" "py_text" {\n'
        '    LayerStyle "IGNORETRACKEVENTS",\n'
        '    FrameFont "MasterFont", 0.012, "",\n'
        '}\n'
    ),
    "py_model": (
        'Frame "SPRITE" "py_model" {\n'
        '    LayerStyle "IGNORETRACKEVENTS",\n'
        '}\n'
    ),
    "py_edit": (
        'Frame "EDITBOX" "py_edit" {\n'
        '    EditTextFrame "py_edit_text",\n'
        '    Frame "TEXT" "py_edit_text" {\n'
        '        LayerStyle "IGNORETRACKEVENTS",\n'
        '        FrameFont "MasterFont", 0.012, "",\n'
        '    }\n'
        '}\n'
    ),
}

_FDF_HEADER = (
    'IncludeFile "UI\\FrameDef\\Glue\\StandardTemplates.fdf",\n'
    'IncludeFile "UI\\FrameDef\\Glue\\BattleNetTemplates.fdf",\n\n'
)


class FDFManager:
    """动态 FDF 模板管理器"""

    def __init__(self, rel_dir: str = "ui", base_name: str = "_py_ui_templates") -> None:
        self._rel_dir = rel_dir
        self._base_name = base_name
        self._templates: Dict[str, str] = dict(BUILTIN_FDF_TEMPLATES)
        self._loaded_names: set[str] = set()
        self._toc_loaded: bool = False
        self._available: bool = False
        self._release_root: Optional[str] = None
        self._created_files: List[str] = []
        self._created_dir: Optional[str] = None
        self._cleanup_hooked: bool = False

    def _ensure_cleanup_hooks(self) -> None:
        if self._cleanup_hooked:
            return
        self._cleanup_hooked = True
        bus.on(Events.GAME_STOP, lambda *a, **kw: self.cleanup_files())
        bus.on(Events.GAME_EXIT, lambda *a, **kw: self.cleanup_files())
        atexit.register(self.cleanup_files)

    def cleanup_files(self) -> int:
        """安全删除由本框架释放的临时 .fdf / .toc 文件；若 ui 目录因此为空也一并移除。"""
        removed = 0
        for path in list(self._created_files):
            try:
                if os.path.isfile(path):
                    os.remove(path)
                    removed += 1
            except Exception:
                pass
        self._created_files.clear()

        if self._created_dir:
            try:
                if os.path.isdir(self._created_dir) and not os.listdir(self._created_dir):
                    os.rmdir(self._created_dir)
            except Exception:
                pass
            self._created_dir = None
        return removed

    @property
    def is_available(self) -> bool:
        """最近一次 FDF 释放并加载 TOC 是否成功"""
        return self._available

    def register(self, name: str, fdf_block: str, *, auto_reload: bool = False) -> None:
        """注册或覆盖一个自定义 FDF 模板块"""
        self._templates[name] = fdf_block.rstrip() + "\n"
        self._loaded_names.discard(name)
        if auto_reload and self._toc_loaded:
            self.load_all()

    def has_template(self, name: str) -> bool:
        return self._available and name in self._loaded_names

    def resolve_template(self, name: str) -> str:
        """如果模板已成功加载则返回模板名，否则安全回退空字符串（使用原生无模板创建）"""
        return name if self.has_template(name) else ""

    def build_fdf_content(self, names: Optional[List[str]] = None) -> str:
        """拼接完整 FDF 文本"""
        keys = names if names is not None else list(self._templates.keys())
        parts = [_FDF_HEADER]
        for k in keys:
            blk = self._templates.get(k)
            if blk:
                parts.append(blk)
                parts.append("\n")
        return "".join(parts)

    def load_all(self, *, release_root: Optional[str] = None) -> bool:
        """
        将已注册的 FDF 模板释放到本地 `.fdf` / `.toc` 并通知 UI 后端加载。
        - 在 Mock 后端下不写磁盘，直接标记可用以便离线单测。
        - 在 War3 实机下写到 `<cwd>/ui/_py_ui_templates.fdf` 与 `.toc`，并调用 `MHFrame_LoadTOC`。
        """
        from ui.u03_backend import get_ui_backend

        backend = get_ui_backend()
        self._toc_loaded = True

        # Mock 离线模式直接模拟加载成功，不污染工作区磁盘
        if backend.is_mock:
            ok = backend.load_toc(f"{self._rel_dir}\\{self._base_name}.toc")
            self._available = bool(ok)
            if self._available:
                self._loaded_names = set(self._templates.keys())
            return self._available

        root = release_root or self._release_root or os.getcwd()
        self._release_root = root
        out_dir = os.path.join(root, self._rel_dir)
        fdf_rel = f"{self._rel_dir}\\{self._base_name}.fdf"
        toc_rel = f"{self._rel_dir}\\{self._base_name}.toc"
        fdf_abs = os.path.join(out_dir, f"{self._base_name}.fdf")
        toc_abs = os.path.join(out_dir, f"{self._base_name}.toc")

        oom_tga_abs = os.path.join(out_dir, "_py_oom_blue.tga")
        gray_tga_abs = os.path.join(out_dir, "_py_gray_mask.tga")
        mm_white_abs = os.path.join(out_dir, "_py_mm_white.tga")
        mm_hero_white_abs = os.path.join(out_dir, "_py_mm_hero_white.tga")
        cur_ally_abs = os.path.join(out_dir, "_py_cursor_ally.tga")
        cur_enemy_abs = os.path.join(out_dir, "_py_cursor_enemy.tga")
        cur_neutral_abs = os.path.join(out_dir, "_py_cursor_neutral.tga")
        hero_tgas: list[str] = []

        try:
            os.makedirs(out_dir, exist_ok=True)
            _write_solid_tga(oom_tga_abs, 25, 85, 225, 120)
            _write_solid_tga(gray_tga_abs, 30, 30, 35, 140)
            _write_solid_tga(mm_white_abs, 255, 255, 255, 255)
            _write_hero_diamond_tga(mm_hero_white_abs, 245, 248, 255)
            _write_crosshair_tga(cur_ally_abs, 70, 245, 110)
            _write_crosshair_tga(cur_enemy_abs, 255, 65, 65)
            _write_crosshair_tga(cur_neutral_abs, 255, 215, 65)
            for ci, (cr, cg, cb) in enumerate(WAR3_TEAM_RGB):
                hp = os.path.join(out_dir, f"_py_mm_hero_{ci:02d}.tga")
                _write_hero_diamond_tga(hp, cr, cg, cb)
                hero_tgas.append(hp)
            with open(fdf_abs, "w", encoding="utf-8") as f:
                f.write(self.build_fdf_content())
            with open(toc_abs, "w", encoding="utf-8") as f:
                f.write(f"{fdf_rel}\r\n")
            self._created_dir = out_dir
            self._created_files = [
                fdf_abs,
                toc_abs,
                oom_tga_abs,
                gray_tga_abs,
                mm_white_abs,
                mm_hero_white_abs,
                cur_ally_abs,
                cur_enemy_abs,
                cur_neutral_abs,
                *hero_tgas,
            ]
            self._ensure_cleanup_hooks()
            ok = backend.load_toc(toc_rel)
            self._available = bool(ok)
            if self._available:
                self._loaded_names = set(self._templates.keys())
                log_info(f"[UI.FDF] 已释放并加载 FDF 模板 ({len(self._loaded_names)} 个): {toc_rel}")
            else:
                # 加载失败时立刻清理无用临时文件
                self.cleanup_files()
                log_warn(f"[UI.FDF] 加载 TOC 返回失败，已清理临时文件并降级为无模板模式: {toc_rel}")
            return self._available
        except Exception as exc:
            self._available = False
            self.cleanup_files()
            log_warn(f"[UI.FDF] 释放 FDF 失败，自动降级为无模板模式: {exc}")
            return False

    def reset(self) -> None:
        """测试重置状态"""
        self.cleanup_files()
        self._loaded_names.clear()
        self._toc_loaded = False
        self._available = False
        self._cleanup_hooked = False


# 全局 FDF 管理器单例
fdf = FDFManager()
