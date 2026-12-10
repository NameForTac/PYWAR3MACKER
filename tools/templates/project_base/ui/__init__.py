# -*- coding: utf-8 -*-
"""
src/ui — 纯底层 UI 框架层（War3 1.27a MHAPI + KKAPI，与局内游戏业务 UI `src/game_ui/` 严格分离）

框架模块清单：
- u01_constants.py   : 锚点/事件/对齐常量 + 1920×1080 ↔ War3 0.8×0.6 坐标换算 + 大数值简写
- u02_fdf.py         : 动态 FDF 模板注册、释放与 TOC 加载（零外部贴图依赖，失败自动降级）
- u03_backend.py     : UIBackend / War3UIBackend / MockUIBackend 硬件抽象层
- u04_widget.py      : 控件基类 Widget（父子树、布局、显隐、单位头顶绑定、Tooltip、事件）
- u05_panel.py       : 容器面板 Panel（含声明式 Panel.build）与贴图 Texture（含序列帧动画）
- u06_text.py        : 文本控件 Text
- u07_button.py      : 交互按钮 Button（四态贴图、悬停微缩放、CD 遮罩、联机同步点击）
- u08_progress.py    : 进度条 Progress
- u09_model_edit.py  : 3D 模型 Model 与输入框 Edit
- u10_tooltip.py     : 全局悬浮提示框 TooltipManager (tooltip)
- u11_sync_bridge.py : UI 异步→联机同步桥 UISyncBridge (ui_sync)
- u12_pointer.py     : 全局指针与悬停路由 PointerManager (pointer)
- u14_mdx_camera.py  : 通用 MDX 二进制相机/包围盒运行时解析器（Storm.dll VFS）
"""
from __future__ import annotations

from ui.u01_constants import (
    Anchor,
    DESIGN_HEIGHT,
    DESIGN_WIDTH,
    FrameEvent,
    TextAlign,
    WAR3_SCREEN_HEIGHT,
    WAR3_SCREEN_WIDTH,
    font_px_to_war3,
    format_big_number,
    pack_argb,
    parse_color,
    px_to_war3_offset,
    px_to_war3_pos,
    px_to_war3_size,
    war3_to_px_pos,
    war3_to_px_size,
)
from ui.u02_fdf import FDFManager, fdf
from ui.u03_backend import MockUIBackend, UIBackend, War3UIBackend, get_ui_backend, set_ui_backend
from ui.u04_widget import UILayer, Widget
from ui.u05_panel import Panel, Texture
from ui.u06_text import Text
from ui.u07_button import Button
from ui.u08_progress import Progress
from ui.u09_model_edit import Edit, Model
from ui.u10_tooltip import TooltipManager, tooltip
from ui.u11_sync_bridge import UISyncBridge, ui_sync
from tools import (
    KEY_NAME_TO_VK,
    KeyboardEventHub,
    KeyboardManager,
    keyboard,
    keyboard_events,
    mouse_events,
    resolve_vk,
)
from ui.u12_pointer import PointerManager, pointer
from ui.u14_imgui_bridge import ImGuiOverlayBridge, imgui_overlay
from ui.u14_mdx_camera import MdxCameraInfo, ResolvedPortrait, parse_mdx_camera, resolve_unit_portrait
from ui.u16_layout_loader import (
    ImGuiLayoutView,
    UILayoutSuite,
    apply_layout_override,
    apply_live_preview,
    bind_window_layout,
    compile_layout_windows,
    load_all_ui_layouts,
    load_ui_layout,
    remove_live_preview,
    unbind_window_layout,
)
from tools.keyboard_events import set_ui_hooks as _set_kb_ui_hooks

# 向 tools 层注入 UI 后端与控件树查询回调，保持严格单向依赖（tools 不反向 import ui）
_set_kb_ui_hooks(get_backend=get_ui_backend, get_all_widgets=lambda: Widget._all_widgets.values())


def hide_war3_native_ui(*, keep_minimap: bool = False) -> None:
    """一键隐藏魔兽全部原生 UI"""
    get_ui_backend().hide_native_ui(keep_minimap=keep_minimap)


def init_ui(*, load_fdf: bool = True, release_root: str | None = None, enable_imgui: bool = True) -> bool:
    """初始化 UI 子系统（优先加载 ImGui 原生渲染器，跳过旧版 FDF 与 DzUI 层创建）"""
    ui_sync.init()
    pointer.start()
    keyboard.start()
    if enable_imgui and imgui_overlay.init():
        return True
    ok = fdf.load_all(release_root=release_root) if load_fdf else True
    UILayer.ensure_initialized()
    return ok


__all__ = [
    # 初始化
    "init_ui",
    "ImGuiOverlayBridge",
    "imgui_overlay",
    "ImGuiLayoutView",
    "UILayoutSuite",
    "load_all_ui_layouts",
    "load_ui_layout",
    "bind_window_layout",
    "unbind_window_layout",
    "apply_layout_override",
    "apply_live_preview",
    "remove_live_preview",
    "compile_layout_windows",
    # 常量与坐标
    "Anchor",
    "FrameEvent",
    "TextAlign",
    "DESIGN_WIDTH",
    "DESIGN_HEIGHT",
    "WAR3_SCREEN_WIDTH",
    "WAR3_SCREEN_HEIGHT",
    "px_to_war3_pos",
    "px_to_war3_offset",
    "px_to_war3_size",
    "war3_to_px_pos",
    "war3_to_px_size",
    "font_px_to_war3",
    "pack_argb",
    "parse_color",
    # FDF 与后端
    "FDFManager",
    "fdf",
    "UIBackend",
    "War3UIBackend",
    "MockUIBackend",
    "get_ui_backend",
    "set_ui_backend",
    # 控件
    "UILayer",
    "Widget",
    "Panel",
    "Texture",
    "Text",
    "Button",
    "Progress",
    "Model",
    "Edit",
    # 全局单例
    "TooltipManager",
    "tooltip",
    "UISyncBridge",
    "ui_sync",
    "PointerManager",
    "pointer",
    "KeyboardManager",
    "keyboard",
    "KEY_NAME_TO_VK",
    "resolve_vk",
    "MdxCameraInfo",
    "ResolvedPortrait",
    "parse_mdx_camera",
    "resolve_unit_portrait",
    "format_big_number",
    "hide_war3_native_ui",
]
