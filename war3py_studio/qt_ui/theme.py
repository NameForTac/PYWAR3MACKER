"""Qt6 主题配色、原生 GPU 壁纸背景容器与统一样式表（QSS）。

告别 Tkinter 双层透明窗口（WS_EX_LAYERED）导致的全局 DWM 重绘卡顿：
直接在单窗口 BackdropWidget.paintEvent 中以硬件加速绘制壁纸，
子控件使用原生 RGBA 半透明 QSS 卡片，兼顾高颜值与 60-120 FPS 丝滑响应。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Optional, Tuple

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QWidget

from ..config import StudioConfig, get_app_base_dir

# 5 套 Apple macOS 配色方案（与原版保持完全一致的键名）
QT_THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "name": "午夜深邃 (Dark)",
        "is_dark": "1",
        "bg_window": "#12151E",
        "bg_card": "rgba(24, 28, 40, 206)",
        "bg_card_solid": "#181C28",
        "bg_sidebar": "rgba(18, 22, 32, 222)",
        "bg_input": "rgba(15, 19, 29, 225)",
        "bg_hover": "rgba(59, 130, 246, 52)",
        "border": "rgba(148, 163, 184, 52)",
        "fg_text": "#F1F5F9",
        "fg_muted": "#94A3B8",
        "accent": "#3B82F6",
        "accent_hover": "#60A5FA",
        "green": "#10B981",
        "amber": "#F59E0B",
        "red": "#EF4444",
        "purple": "#8B5CF6",
        "btn_sec": "rgba(51, 65, 85, 205)",
        "btn_sec_hover": "rgba(71, 85, 105, 230)",
    },
    "blue": {
        "name": "晴空冰蓝 (Blue)",
        "is_dark": "0",
        "bg_window": "#EBF2FB",
        "bg_card": "rgba(255, 255, 255, 208)",
        "bg_card_solid": "#FFFFFF",
        "bg_sidebar": "rgba(239, 246, 255, 224)",
        "bg_input": "rgba(248, 250, 252, 235)",
        "bg_hover": "rgba(37, 99, 235, 32)",
        "border": "rgba(148, 163, 184, 90)",
        "fg_text": "#0F172A",
        "fg_muted": "#475569",
        "accent": "#2563EB",
        "accent_hover": "#3B82F6",
        "green": "#059669",
        "amber": "#D97706",
        "red": "#DC2626",
        "purple": "#7C3AED",
        "btn_sec": "rgba(226, 232, 240, 220)",
        "btn_sec_hover": "rgba(203, 213, 225, 240)",
    },
    "sakura": {
        "name": "樱花初雪 (Sakura)",
        "is_dark": "0",
        "bg_window": "#FDF2F8",
        "bg_card": "rgba(255, 255, 255, 208)",
        "bg_card_solid": "#FFFFFF",
        "bg_sidebar": "rgba(253, 242, 248, 224)",
        "bg_input": "rgba(255, 247, 251, 235)",
        "bg_hover": "rgba(236, 72, 153, 32)",
        "border": "rgba(244, 114, 182, 85)",
        "fg_text": "#1F1221",
        "fg_muted": "#6B4F6D",
        "accent": "#DB2777",
        "accent_hover": "#EC4899",
        "green": "#059669",
        "amber": "#D97706",
        "red": "#DC2626",
        "purple": "#9333EA",
        "btn_sec": "rgba(252, 231, 243, 225)",
        "btn_sec_hover": "rgba(249, 168, 212, 180)",
    },
    "matcha": {
        "name": "抹茶清风 (Matcha)",
        "is_dark": "0",
        "bg_window": "#F0FDF4",
        "bg_card": "rgba(255, 255, 255, 208)",
        "bg_card_solid": "#FFFFFF",
        "bg_sidebar": "rgba(240, 253, 244, 224)",
        "bg_input": "rgba(247, 254, 250, 235)",
        "bg_hover": "rgba(16, 185, 129, 32)",
        "border": "rgba(52, 211, 153, 85)",
        "fg_text": "#0C1F17",
        "fg_muted": "#4B685B",
        "accent": "#059669",
        "accent_hover": "#10B981",
        "green": "#16A34A",
        "amber": "#D97706",
        "red": "#DC2626",
        "purple": "#7C3AED",
        "btn_sec": "rgba(209, 250, 229, 225)",
        "btn_sec_hover": "rgba(167, 243, 208, 235)",
    },
    "starlight": {
        "name": "星光紫韵 (Starlight)",
        "is_dark": "1",
        "bg_window": "#151226",
        "bg_card": "rgba(30, 25, 52, 206)",
        "bg_card_solid": "#1E1934",
        "bg_sidebar": "rgba(22, 18, 40, 224)",
        "bg_input": "rgba(19, 15, 34, 228)",
        "bg_hover": "rgba(139, 92, 246, 56)",
        "border": "rgba(167, 139, 250, 58)",
        "fg_text": "#F5F3FF",
        "fg_muted": "#A5A1C2",
        "accent": "#8B5CF6",
        "accent_hover": "#A78BFA",
        "green": "#10B981",
        "amber": "#F59E0B",
        "red": "#F43F5E",
        "purple": "#C084FC",
        "btn_sec": "rgba(55, 48, 92, 210)",
        "btn_sec_hover": "rgba(76, 66, 124, 235)",
    },
}


def get_log_colors(palette_key: str = "dark") -> Dict[str, str]:
    """根据当前主题明暗自动返回高对比度（WCAG AA+）日志与终端文字色表。"""
    theme = QT_THEMES.get(palette_key or "dark", QT_THEMES["dark"])
    is_dark = theme.get("is_dark", "1") == "1"
    if is_dark:
        return {
            "OK": "#34D399",
            "INFO": "#CBD5E1",
            "OUT": "#E2E8F0",
            "WARN": "#FBBF24",
            "ERROR": "#F87171",
            "CMD": "#60A5FA",
            "stdout": "#E2E8F0",
            "stderr": "#F87171",
            "cmd": "#60A5FA",
            "sys": "#34D399",
            "default": "#E2E8F0",
        }
    return {
        "OK": "#047857",
        "INFO": "#334155",
        "OUT": "#0F172A",
        "WARN": "#B45309",
        "ERROR": "#B91C1C",
        "CMD": "#1D4ED8",
        "stdout": "#0F172A",
        "stderr": "#B91C1C",
        "cmd": "#1D4ED8",
        "sys": "#047857",
        "default": "#0F172A",
    }


def resolve_asset_file(filename: str) -> Optional[Path]:
    """在打包目录、_MEIPASS 与源码目录中定位静态资源（图标、壁纸）。"""
    candidates = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(getattr(sys, "_MEIPASS")) / filename)
    base = get_app_base_dir()
    candidates.append(base / filename)
    candidates.append(Path(__file__).resolve().parent.parent.parent / filename)
    for p in candidates:
        if p.is_file():
            return p
    return None


def get_app_qicon() -> QIcon:
    for name in ("app.ico", "app_icon.png"):
        p = resolve_asset_file(name)
        if p is not None:
            ic = QIcon(str(p))
            if not ic.isNull():
                return ic
    return QIcon()


def get_theme(key: str) -> Dict[str, str]:
    return QT_THEMES.get(key, QT_THEMES["dark"])


def build_qpalette(theme_key: str) -> QPalette:
    """构建与当前主题明暗严格一致的 Qt6 全局 QPalette，彻底隔离 Windows 深色/浅色系统调色板串色。"""
    t = get_theme(theme_key)
    pal = QPalette()
    c_win = QColor(t["bg_window"])
    c_base = QColor(t["bg_card_solid"])
    c_alt = QColor("#22283A") if t["is_dark"] == "1" else QColor("#F1F5F9")
    c_text = QColor(t["fg_text"])
    c_muted = QColor(t["fg_muted"])
    c_accent = QColor(t["accent"])
    c_white = QColor("#FFFFFF")

    pal.setColor(QPalette.ColorRole.Window, c_win)
    pal.setColor(QPalette.ColorRole.WindowText, c_text)
    pal.setColor(QPalette.ColorRole.Base, c_base)
    pal.setColor(QPalette.ColorRole.AlternateBase, c_alt)
    pal.setColor(QPalette.ColorRole.ToolTipBase, c_base)
    pal.setColor(QPalette.ColorRole.ToolTipText, c_text)
    pal.setColor(QPalette.ColorRole.Text, c_text)
    pal.setColor(QPalette.ColorRole.Button, c_alt)
    pal.setColor(QPalette.ColorRole.ButtonText, c_text)
    pal.setColor(QPalette.ColorRole.BrightText, c_white)
    pal.setColor(QPalette.ColorRole.Highlight, c_accent)
    pal.setColor(QPalette.ColorRole.HighlightedText, c_white)
    pal.setColor(QPalette.ColorRole.Link, c_accent)
    pal.setColor(QPalette.ColorRole.PlaceholderText, c_muted)
    return pal


def is_palette_dark(palette: QPalette) -> bool:
    return palette.window().color().lightness() < 128


def get_workbench_paint_palette(palette: QPalette) -> Dict[str, QColor]:
    """Canvas colors are independent of the wallpaper behind translucent cards."""
    dark = is_palette_dark(palette)
    pairs = {
        "bg": ("#101622", "#F4F7FB"), "grid": ("#212C3D", "#D8E2EE"),
        "text": ("#E4EBF9", "#172033"), "muted": ("#ADC0DA", "#475569"),
        "row": ("#151C2B", "#FFFFFF"), "line": ("#202C43", "#E4EDFA"),
        "cyan": ("#51D6E7", "#006B77"), "blue": ("#9AB9FF", "#184DA0"),
        "gold": ("#FFE68B", "#765600"), "orange": ("#FFBA55", "#994400"),
        "pink": ("#FF75B5", "#A31557"), "red": ("#FF6686", "#AD2141"),
        "purple": ("#BEA6FF", "#643AA0"), "green": ("#62E4BE", "#006744"),
        "comment": ("#94B69E", "#187128"), "string": ("#EAB890", "#A31515"),
        "directive": ("#EF99EF", "#822497"), "keyword": ("#79B9FF", "#0000AA"),
        "semantic": ("#57DFCE", "#006666"), "number": ("#FAD779", "#075F46"),
    }
    colors = {key: QColor(pair[0 if dark else 1]) for key, pair in pairs.items()}
    colors["accent"] = palette.highlight().color()
    return colors


def set_save_state(widget: QWidget, state: str) -> None:
    if widget.property("saveState") != state:
        widget.setProperty("saveState", state)
        style = widget.style()
        style.unpolish(widget)
        style.polish(widget)
        widget.update()


def build_qss(theme_key: str, bg_opacity: float = 0.32, show_bg: bool = True) -> str:
    """生成整套原生 Qt6 QSS 样式表。"""
    t = get_theme(theme_key)
    is_dark = t["is_dark"] == "1"
    # 根据壁纸透明度计算通透毛玻璃不透明度（保留猫娘壁纸清晰透出，同时文字高对比度可读）
    if show_bg:
        card_alpha = int(max(96, min(185, 168 - bg_opacity * 110)))
        side_alpha = int(max(120, min(200, 188 - bg_opacity * 95)))
        inp_alpha = int(max(88, min(175, 152 - bg_opacity * 105)))
    else:
        card_alpha = 246
        side_alpha = 250
        inp_alpha = 242

    if is_dark:
        card_bg = f"rgba(20, 24, 36, {card_alpha})" if theme_key == "dark" else f"rgba(26, 21, 46, {card_alpha})"
        side_bg = f"rgba(14, 18, 28, {side_alpha})" if theme_key == "dark" else f"rgba(18, 14, 34, {side_alpha})"
        inp_bg = f"rgba(11, 15, 24, {inp_alpha})"
        row_alt = "rgba(255, 255, 255, 14)"
        hdr_bg = f"rgba(26, 32, 48, {min(230, card_alpha + 45)})"
        glass_border = "rgba(255, 255, 255, 36)"
    else:
        card_bg = f"rgba(255, 255, 255, {card_alpha})"
        side_bg = f"rgba(244, 248, 255, {side_alpha})"
        inp_bg = f"rgba(255, 255, 255, {inp_alpha})"
        row_alt = "rgba(15, 23, 42, 10)"
        hdr_bg = f"rgba(241, 245, 249, {min(235, card_alpha + 40)})"
        glass_border = "rgba(255, 255, 255, 140)"

    def scoped(selectors: str) -> str:
        return ", ".join(f"#{root} {selector}" for root in
                         ("RenderWorkbench", "timeline", "vfxComposer", "shaderEditor")
                         for selector in selectors.split())

    return f"""
    QMainWindow, QDialog {{
        background-color: {t["bg_window"]};
        color: {t["fg_text"]};
        font-family: "Consolas", "Cascadia Mono", "Microsoft YaHei UI", monospace;
        font-size: 13px;
    }}
    QWidget {{
        color: {t["fg_text"]};
        font-family: "Consolas", "Cascadia Mono", "Microsoft YaHei UI", monospace;
    }}
    QFrame#Card, QWidget#Card {{
        background-color: {card_bg};
        border: 1px solid {glass_border};
        border-radius: 11px;
    }}
    QFrame#SubCard {{
        background-color: {row_alt};
        border: 1px solid {t["border"]};
        border-radius: 7px;
    }}
    QWidget#TransparentHost {{
        background: transparent;
    }}
    QFrame#Sidebar {{
        background-color: {side_bg};
        border-right: 1px solid {glass_border};
    }}
    QLabel {{
        background: transparent;
        color: {t["fg_text"]};
    }}
    QLabel#Muted, QLabel[role="muted"] {{
        color: {t["fg_muted"]};
        font-size: 12px;
    }}
    QLabel[role="runtime-hint"] {{
        color: {t["amber"]};
        background-color: rgba(245, 158, 11, 28);
        border: 1px solid {t["amber"]};
        border-radius: 5px;
        padding: 2px 6px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#SectionTitle {{
        font-size: 13px;
        font-weight: 700;
        color: {t["fg_text"]};
    }}
    QPushButton {{
        background-color: {t["btn_sec"]};
        color: {t["fg_text"]};
        border: 1px solid {t["border"]};
        border-radius: 7px;
        padding: 5px 11px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        background-color: {t["btn_sec_hover"]};
        border-color: {t["accent"]};
    }}
    QPushButton:pressed {{
        background-color: {t["accent"]};
        color: #FFFFFF;
    }}
    QPushButton:disabled {{
        opacity: 0.45;
    }}
    QPushButton[accent="primary"], QPushButton:checked[toggle="true"] {{
        background-color: {t["accent"]};
        color: #FFFFFF;
        border-color: {t["accent"]};
    }}
    QPushButton[accent="primary"]:hover {{
        background-color: {t["accent_hover"]};
    }}
    QPushButton[accent="green"] {{
        background-color: {t["green"]};
        color: #FFFFFF;
        border-color: {t["green"]};
    }}
    QPushButton[accent="amber"] {{
        background-color: {t["amber"]};
        color: #FFFFFF;
        border-color: {t["amber"]};
    }}
    QPushButton[accent="red"] {{
        background-color: {t["red"]};
        color: #FFFFFF;
        border-color: {t["red"]};
    }}
    QPushButton[accent="purple"] {{
        background-color: {t["purple"]};
        color: #FFFFFF;
        border-color: {t["purple"]};
    }}
    QPushButton#NavBtn {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 8px;
        text-align: left;
        padding: 9px 12px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton#NavBtn:hover {{
        background-color: {t["bg_hover"]};
    }}
    QPushButton#NavBtn:checked {{
        background-color: {t["accent"]};
        color: #FFFFFF;
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
        background-color: {inp_bg};
        color: {t["fg_text"]};
        border: 1px solid {t["border"]};
        border-radius: 6px;
        padding: 4px 8px;
        selection-background-color: {t["accent"]};
        selection-color: #FFFFFF;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{
        border-color: {t["accent"]};
    }}
    QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
        background-color: {t["btn_sec"]};
        border-left: 1px solid {t["border"]};
        width: 16px;
    }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
        background-color: {t["accent"]};
    }}
    QTreeWidget, QTableWidget, QListWidget {{
        background-color: {inp_bg};
        alternate-background-color: {row_alt};
        color: {t["fg_text"]};
        border: 1px solid {glass_border};
        border-radius: 7px;
        gridline-color: {t["border"]};
        outline: none;
    }}
    QScrollArea::viewport, QTreeWidget::viewport, QTableWidget::viewport, QListWidget::viewport {{
        background: transparent;
    }}
    QComboBoxPrivateContainer {{
        background-color: {t["bg_card_solid"]};
        color: {t["fg_text"]};
        border: 1px solid {t["border"]};
    }}
    QComboBox QAbstractItemView, QComboBox QListView {{
        background-color: {t["bg_card_solid"]};
        color: {t["fg_text"]};
        border: 1px solid {t["border"]};
        selection-background-color: {t["accent"]};
        selection-color: #FFFFFF;
        outline: none;
    }}
    QComboBox QAbstractItemView::viewport, QComboBox QListView::viewport {{
        background-color: {t["bg_card_solid"]};
    }}
    QTreeWidget::item:selected, QTableWidget::item:selected, QListWidget::item:selected {{
        background-color: {t["accent"]};
        color: #FFFFFF;
    }}
    QHeaderView::section {{
        background-color: {hdr_bg};
        color: {t["fg_text"]};
        padding: 5px 8px;
        border: none;
        border-right: 1px solid {t["border"]};
        border-bottom: 1px solid {t["border"]};
        font-weight: 600;
    }}
    QTabWidget::pane {{
        border: 1px solid {t["border"]};
        border-radius: 8px;
        background-color: {card_bg};
    }}
    QTabBar::tab {{
        background-color: {t["btn_sec"]};
        color: {t["fg_text"]};
        padding: 6px 14px;
        margin-right: 3px;
        border-top-left-radius: 7px;
        border-top-right-radius: 7px;
    }}
    QTabBar::tab:selected {{
        background-color: {t["accent"]};
        color: #FFFFFF;
        font-weight: 700;
    }}
    QScrollArea {{
        background: transparent;
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: rgba(148, 163, 184, 120);
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {t["accent"]};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        height: 0px;
        width: 0px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 8px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: rgba(148, 163, 184, 120);
        border-radius: 4px;
        min-width: 28px;
    }}
    QCheckBox, QRadioButton {{
        spacing: 7px;
        background: transparent;
        padding: 2px 0px;
    }}
    QRadioButton::indicator {{
        width: 15px;
        height: 15px;
        border-radius: 8px;
        border: 2px solid {t["fg_muted"]};
        background-color: {inp_bg};
    }}
    QRadioButton::indicator:hover {{
        border-color: {t["accent_hover"]};
    }}
    QRadioButton::indicator:checked {{
        border: 2px solid {t["accent"]};
        background-color: {t["accent"]};
    }}
    QCheckBox::indicator {{
        width: 15px;
        height: 15px;
        border-radius: 4px;
        border: 2px solid {t["fg_muted"]};
        background-color: {inp_bg};
    }}
    QCheckBox::indicator:checked {{
        border: 2px solid {t["accent"]};
        background-color: {t["accent"]};
    }}
    QSplitter::handle {{
        background: transparent;
    }}
    QMenu {{
        background-color: {t["bg_card_solid"]};
        color: {t["fg_text"]};
        border: 1px solid {t["border"]};
        border-radius: 8px;
        padding: 5px 4px;
    }}
    QMenu::item {{
        background-color: transparent;
        color: {t["fg_text"]};
        padding: 6px 24px 6px 14px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{
        background-color: {t["accent"]};
        color: #FFFFFF;
    }}
    QMenu::item:disabled {{
        color: {t["fg_muted"]};
    }}
    QMenu::separator {{
        height: 1px;
        background: {t["border"]};
        margin: 4px 8px;
    }}
    QMenuBar {{
        background-color: {t["bg_card_solid"]};
        color: {t["fg_text"]};
    }}
    QMenuBar::item:selected {{
        background-color: {t["accent"]};
        color: #FFFFFF;
    }}
    QToolTip {{
        background-color: {t["bg_card_solid"]};
        color: {t["fg_text"]};
        border: 1px solid {t["accent"]};
        border-radius: 6px;
        padding: 5px 8px;
        font-size: 12px;
    }}
    QMessageBox, QInputDialog {{
        background-color: {t["bg_window"]};
        color: {t["fg_text"]};
    }}
    QGroupBox {{
        color: {t["fg_text"]};
        border: 1px solid {t["border"]};
        border-radius: 8px;
        margin-top: 10px;
        padding-top: 12px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 10px;
        padding: 0 5px;
        color: {t["fg_text"]};
    }}
    QTreeWidget::item:hover, QTableWidget::item:hover, QListWidget::item:hover {{
        background-color: {t["bg_hover"]};
        color: {t["fg_text"]};
    }}
    QComboBox QAbstractItemView::item, QComboBox QListView::item {{
        background-color: {t["bg_card_solid"]};
        color: {t["fg_text"]};
        padding: 4px 8px;
    }}
    QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover,
    QComboBox QListView::item:selected, QComboBox QListView::item:hover {{
        background-color: {t["accent"]};
        color: #FFFFFF;
    }}
    QComboBox QAbstractItemView::item:disabled, QComboBox QListView::item:disabled,
    QComboBox QAbstractItemView::item:disabled:hover, QComboBox QListView::item:disabled:hover {{
        background-color: {t["bg_card_solid"]};
        color: {t["fg_muted"]};
        padding: 3px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QPushButton::menu-indicator {{
        subcontrol-position: right center;
        subcontrol-origin: padding;
        right: 8px;
    }}
    #RenderWorkbench, #timeline, #fxHost, #fxScroll, #fxScroll > QWidget,
    #vfxComposer, #shaderEditor, #InspectorContent {{
        background: transparent; border: none; color: {t["fg_text"]};
    }}
    #RenderWorkbench #Panel, #timeline QFrame[bar="true"], #timeline #timelineStatus,
    #timeline QFrame[panel="true"], #vfxComposer QFrame[panel="true"],
    #dx11Host, #worldHost, #viewportCanvas, #vfxComposer #dxFrame {{
        background: {t["bg_card"]}; color: {t["fg_text"]};
        border: 1px solid {t["border"]}; border-radius: 7px;
    }}
    #RenderWorkbench #Title, #timeline QLabel[role="title"], #vfxComposer #SectionTitle {{
        color: {t["fg_text"]}; font-weight: bold; padding: 4px;
    }}
    #vfxComposer #SectionTitle, #timeline QLabel[role="badge"],
    #vfxComposer QLabel[badge="true"], #vfxComposer #timeReadout {{
        background: {t["bg_sidebar"]}; border-radius: 5px; padding: 5px;
    }}
    #timeline #Muted {{ color: {t["fg_muted"]}; }}
    QLabel[saveState] {{
        color: {t["fg_text"]}; background: {t["bg_hover"]};
        border: 1px solid {t["accent"]}; border-radius: 9px; padding: 4px 9px;
    }}
    QLabel[saveState="dirty"] {{ border-color: {t["amber"]}; }}
    QLabel[saveState="saved"] {{ border-color: {t["green"]}; }}
    {scoped("QTreeWidget QListWidget QTableWidget QLineEdit QAbstractSpinBox QComboBox QPlainTextEdit")} {{
        background: {t["bg_input"]}; color: {t["fg_text"]};
        border: 1px solid {t["border"]}; border-radius: 5px; padding: 4px;
        selection-background-color: {t["bg_hover"]}; selection-color: {t["fg_text"]};
    }}
    {scoped("QPushButton QTabBar::tab")} {{
        background: {t["btn_sec"]}; color: {t["fg_text"]}; padding: 5px 8px;
        border: 1px solid {t["border"]}; border-radius: 5px;
    }}
    {scoped("QPushButton:hover QTabBar::tab:hover")} {{
        background: {t["btn_sec_hover"]}; border-color: {t["accent_hover"]};
    }}
    #RenderWorkbench #AddNode, #timeline QPushButton[primary="true"],
    {scoped("QPushButton:checked QTabBar::tab:selected QTreeWidget::item:selected QListWidget::item:selected QTableWidget::item:selected")} {{
        background: {t["bg_hover"]}; color: {t["fg_text"]}; border: 1px solid {t["accent"]};
    }}
    {scoped("QPushButton:disabled")} {{ color: {t["fg_muted"]}; }}
    {scoped("QSlider::groove:horizontal")} {{ height: 5px; background: {t["border"]}; }}
    {scoped("QSlider::handle:horizontal")} {{
        background: {t["accent"]}; width: 14px; margin: -5px 0; border-radius: 7px;
    }}
    #shaderEditor #hlslCode, #RenderWorkbench #hlslCode {{
        background: {t["bg_card_solid"]}; color: {t["fg_text"]};
    }}
    #vfxPreview {{
        background: #0B0E17; color: #E4EBF9; border: 1px solid {t["border"]};
    }}
    """


class BackdropContainer(QWidget):
    """单窗口硬件加速壁纸容器：在 paintEvent 中直接绘制按比例裁剪的高清壁纸，零多窗开销。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._show_bg = True
        self._opacity = 0.32
        self._theme_key = "dark"
        self._page_key = "workbench"
        self._custom_paths: Dict[str, str] = {}
        self._raw_cache: Dict[str, QPixmap] = {}
        self._scaled_cache: Optional[Tuple[str, int, int, QPixmap]] = None

    def configure(self, cfg: StudioConfig, page_key: Optional[str] = None) -> None:
        self._show_bg = bool(cfg.show_catgirl_bg)
        self._opacity = max(0.05, min(0.85, float(cfg.catgirl_opacity)))
        self._theme_key = cfg.theme_palette or "dark"
        self._custom_paths = {
            "workbench": cfg.custom_bg_workbench or "",
            "objects": cfg.custom_bg_objects or "",
            "terrain": cfg.custom_bg_terrain or "",
        }
        if page_key is not None:
            self._page_key = page_key
        self._scaled_cache = None
        self.update()

    def set_page(self, page_key: str) -> None:
        if page_key != self._page_key:
            self._page_key = page_key
            self._scaled_cache = None
            self.update()

    def _resolve_pixmap_path(self) -> Optional[Path]:
        custom = self._custom_paths.get(self._page_key, "").strip()
        if custom and Path(custom).is_file():
            return Path(custom)
        default_map = {
            "workbench": "bg_catgirl.png",
            "objects": "bg_catgirl_objects.png",
            "terrain": "bg_catgirl_terrain.png",
            "render_engine": "bg_catgirl_terrain.png",
        }
        p = resolve_asset_file(default_map.get(self._page_key, "bg_catgirl.png"))
        if p is None:
            p = resolve_asset_file("bg_catgirl.png")
        return p

    def _get_scaled(self, w: int, h: int) -> Optional[QPixmap]:
        if w <= 0 or h <= 0:
            return None
        p = self._resolve_pixmap_path()
        if p is None:
            return None
        key = str(p)
        if self._scaled_cache and self._scaled_cache[:3] == (key, w, h):
            return self._scaled_cache[3]
        raw = self._raw_cache.get(key)
        if raw is None:
            raw = QPixmap(key)
            if raw.isNull():
                return None
            self._raw_cache[key] = raw
        scaled = raw.scaled(QSize(w, h), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        # 居中裁剪到精确窗口尺寸
        x = max(0, (scaled.width() - w) // 2)
        y = max(0, (scaled.height() - h) // 2)
        cropped = scaled.copy(x, y, w, h)
        self._scaled_cache = (key, w, h, cropped)
        return cropped

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        t = get_theme(self._theme_key)
        painter.fillRect(self.rect(), QColor(t["bg_window"]))
        if self._show_bg:
            pm = self._get_scaled(self.width(), self.height())
            if pm is not None:
                painter.setOpacity(min(1.0, 0.45 + self._opacity * 1.35))
                painter.drawPixmap(0, 0, pm)
        painter.end()
