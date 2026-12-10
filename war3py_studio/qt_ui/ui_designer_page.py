# -*- coding: utf-8 -*-
"""
qt_ui/ui_designer_page.py — PY作图小助手 可视化 UI 设计器（Qt6 QGraphicsView + .ui.json + ImGui 15679 实时联调）

核心特性：
1. 1920×1080 设计画布（与 war3_imgui.dll 坐标系 1:1 对齐），支持缩放、平移、8px 网格吸附、魔兽原生 HUD 安全区参考线。
2. 9 种 ImGui 原生控件所见即所得绘制（面板容器、标题横幅、文本、按钮、进度/血条、图标槽位、左右属性行、分隔线、趋势折线），
   支持 BLP/PNG 真实贴图预览（优先索引项目 assets/，回退魔兽 MPQ）。
3. 8 方向缩放手柄、面板联动拖拽、多选对齐、撤销/重做（Ctrl+Z/Y）、复制/粘贴（Ctrl+C/V）、方向键微调。
4. 9 锚点自动坐标无损换算 + 右侧属性检查器 + 实时 .ui.json / Python 接入代码预览。
5. 15679 端口「⚡ 局内实时联调」：拖拽/改色/改字后 60ms 防抖自动推送至运行中的魔兽 ImGui 引擎，零重启秒看效果。
6. 监听 src/ui_layouts/*.ui.json 外部变更：AI 改完 JSON 后画布自动热刷新（本地有未保存修改时弹冲突横幅防覆盖）。
"""
from __future__ import annotations

import copy
import io
import json
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image
from PySide6.QtCore import (
    QFileSystemWatcher,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsItem,
    QGraphicsObject,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import StudioConfig
from ..object_editor.store import load_map_objects
from ..terrain_editor.mdx_renderer import War3AssetLoader
from ..ui_designer.live_client import UILiveBridgeClient
from ..ui_designer.schema import (
    ACTION_MODES,
    ANCHOR_LABELS,
    ANCHOR_PRESETS,
    BUILTIN_TEMPLATES,
    CANVAS_H,
    CANVAS_W,
    COMMON_ACTION_PRESETS,
    COMMON_DATA_KEYS,
    COMMON_MODEL3D_PRESETS,
    COMMON_VISIBLE_KEYS,
    COMMON_WAR3_ICONS,
    PREFAB_META,
    UI_THEMES,
    WIDGET_TYPE_META,
    abs_to_anchored,
    apply_theme_to_doc,
    create_default_widget,
    create_template_doc,
    delete_user_prefab,
    export_all_views_to_project,
    export_ui_bundle_zip,
    extract_layout_bindings,
    generate_python_view_code,
    import_ui_bundle_zip,
    instantiate_prefab,
    instantiate_user_prefab,
    load_layout_file,
    load_user_prefabs,
    normalize_layout_doc,
    resolve_abs_rect,
    save_layout_file,
    save_user_prefab,
    scan_project_ui_events,
)


def _cn_btn_box() -> QDialogButtonBox:
    """创建已强制汉化为「确定 / 取消」的对话框按钮条。"""
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    ok_b = box.button(QDialogButtonBox.StandardButton.Ok)
    ca_b = box.button(QDialogButtonBox.StandardButton.Cancel)
    if ok_b is not None:
        ok_b.setText("确定")
    if ca_b is not None:
        ca_b.setText("取消")
    return box


def _cn_ask_yes_no(parent: Optional[QWidget], title: str, text: str) -> bool:
    mb = QMessageBox(QMessageBox.Icon.Question, title, text, parent=parent)
    btn_yes = mb.addButton("确定", QMessageBox.ButtonRole.YesRole)
    mb.addButton("取消", QMessageBox.ButtonRole.NoRole)
    mb.exec()
    return mb.clickedButton() is btn_yes


def _cn_input_text(parent: Optional[QWidget], title: str, label: str, text: str = "") -> Tuple[str, bool]:
    dlg = QInputDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setLabelText(label)
    dlg.setTextValue(text)
    dlg.setOkButtonText("确定")
    dlg.setCancelButtonText("取消")
    ok = dlg.exec() == QDialog.DialogCode.Accepted
    return dlg.textValue(), ok


def _parse_qcolor(hex_str: str, fallback: str = "#FFFFFF") -> QColor:
    s = str(hex_str or "").strip()
    if not s:
        s = fallback
    if not s.startswith("#"):
        s = "#" + s
    # 支持 #RRGGBB 或 #RRGGBBAA（Qt QColor 默认 #AARRGGBB，需要转换！）
    raw = s[1:]
    if len(raw) == 8:
        try:
            r = int(raw[0:2], 16)
            g = int(raw[2:4], 16)
            b = int(raw[4:6], 16)
            a = int(raw[6:8], 16)
            return QColor(r, g, b, a)
        except ValueError:
            pass
    c = QColor(s)
    if not c.isValid():
        return QColor(fallback)
    return c


class _UITextureCache:
    """加载并缓存项目 assets/ 与魔兽 MPQ 中的 BLP/PNG/JPG 贴图为 QPixmap。"""

    def __init__(self) -> None:
        self._loader = War3AssetLoader()
        self._project_dir: Optional[Path] = None
        self._cache: Dict[str, Optional[QPixmap]] = {}

    def configure(self, war3_dir: str, project_dir: Optional[Path], map_lni_dir: Optional[Path] = None) -> None:
        self._project_dir = project_dir
        self._loader.configure(war3_dir or None, map_lni_dir, project_dir)
        self._cache.clear()

    def get_pixmap(self, path_str: str) -> Optional[QPixmap]:
        key = str(path_str or "").strip()
        if not key:
            return None
        if key in self._cache:
            return self._cache[key]
        pix = self._load_uncached(key)
        self._cache[key] = pix
        return pix

    def _load_uncached(self, key: str) -> Optional[QPixmap]:
        raw: Optional[bytes] = None
        p = Path(key)
        if p.is_file():
            raw = p.read_bytes()
        elif self._project_dir is not None:
            for base in (self._project_dir, self._project_dir / "assets"):
                cand = base / key.replace("\\", "/")
                if cand.is_file():
                    raw = cand.read_bytes()
                    break
        if raw is None:
            try:
                raw = self._loader.read_asset_bytes(key)
            except Exception:
                raw = None
        if not raw:
            return None
        try:
            img = Image.open(io.BytesIO(raw)).convert("RGBA")
            w, h = img.size
            buf = img.tobytes("raw", "RGBA")
            qimg = QImage(buf, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
            return QPixmap.fromImage(qimg)
        except Exception:
            return None


# ── 画布控件图元（支持 WYSIWYG 绘制 + 8 方向缩放手柄 + 网格吸附） ────────────

_HANDLE_SIZE = 8.0
_HANDLES = ("tl", "t", "tr", "r", "br", "b", "bl", "l")


class UIWidgetGraphicsItem(QGraphicsObject):
    """单个 .ui.json 控件在 1920×1080 画布上的交互图元。"""

    geometryChanged = Signal(str, float, float, float, float)  # widget_id, abs_x, abs_y, w, h
    dragFinished = Signal(str)
    doubleClicked = Signal(str)

    def __init__(
        self,
        node: Dict[str, Any],
        abs_rect: Tuple[float, float, float, float],
        tex_cache: _UITextureCache,
        *,
        grid_snap_fn: Callable[[], int],
        smart_snap_fn: Optional[Callable[[str, float, float, float, float], Tuple[float, float]]] = None,
        preview_data_fn: Optional[Callable[[], Dict[str, Any]]] = None,
        on_panel_delta: Optional[Callable[[str, float, float], None]] = None,
    ) -> None:
        super().__init__()
        self.widget_id: str = str(node["id"])
        self.node: Dict[str, Any] = node
        self._tex_cache = tex_cache
        self._grid_snap_fn = grid_snap_fn
        self._smart_snap_fn = smart_snap_fn
        self._preview_data_fn = preview_data_fn
        self._on_panel_delta = on_panel_delta
        self._w: float = max(8.0, float(abs_rect[2]))
        self._h: float = max(8.0, float(abs_rect[3]))
        self._resize_handle: Optional[str] = None
        self._resize_start_scene: Optional[QPointF] = None
        self._resize_start_rect: Optional[Tuple[float, float, float, float]] = None
        self._drag_moved: bool = False
        self._suppress_pos_cb: bool = False
        self._last_pos = QPointF(abs_rect[0], abs_rect[1])

        self.setPos(abs_rect[0], abs_rect[1])
        self.setAcceptHoverEvents(True)
        self._apply_flags()

    def _apply_flags(self) -> None:
        locked = bool(self.node.get("locked", False))
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not locked)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setVisible(bool(self.node.get("visible", True)))

    def sync_from_node(self, node: Dict[str, Any], abs_rect: Tuple[float, float, float, float]) -> None:
        self.prepareGeometryChange()
        self.node = node
        self._w = max(8.0, float(abs_rect[2]))
        self._h = max(8.0, float(abs_rect[3]))
        self._suppress_pos_cb = True
        self.setPos(abs_rect[0], abs_rect[1])
        self._last_pos = QPointF(abs_rect[0], abs_rect[1])
        self._suppress_pos_cb = False
        self._apply_flags()
        self.update()

    def boundingRect(self) -> QRectF:
        m = _HANDLE_SIZE
        return QRectF(-m, -m, self._w + m * 2, self._h + m * 2)

    def _handle_rects(self) -> Dict[str, QRectF]:
        w, h = self._w, self._h
        hs = _HANDLE_SIZE
        half = hs / 2.0
        pts = {
            "tl": (0.0, 0.0),
            "t": (w / 2.0, 0.0),
            "tr": (w, 0.0),
            "r": (w, h / 2.0),
            "br": (w, h),
            "b": (w / 2.0, h),
            "bl": (0.0, h),
            "l": (0.0, h / 2.0),
        }
        return {k: QRectF(px - half, py - half, hs, hs) for k, (px, py) in pts.items()}

    def _hit_handle(self, pos: QPointF) -> Optional[str]:
        if not self.isSelected() or self.node.get("locked", False):
            return None
        for k, r in self._handle_rects().items():
            if r.adjusted(-3, -3, 3, 3).contains(pos):
                return k
        return None

    def hoverMoveEvent(self, event) -> None:
        h = self._hit_handle(event.pos())
        if h in ("tl", "br"):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif h in ("tr", "bl"):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif h in ("t", "b"):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif h in ("l", "r"):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor if not self.node.get("locked") else Qt.CursorShape.ArrowCursor)
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            h = self._hit_handle(event.pos())
            if h is not None:
                self._resize_handle = h
                self._resize_start_scene = event.scenePos()
                self._resize_start_rect = (self.pos().x(), self.pos().y(), self._w, self._h)
                self._drag_moved = False
                event.accept()
                return
            self._drag_moved = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._resize_handle is not None and self._resize_start_scene is not None and self._resize_start_rect is not None:
            dx = event.scenePos().x() - self._resize_start_scene.x()
            dy = event.scenePos().y() - self._resize_start_scene.y()
            x0, y0, w0, h0 = self._resize_start_rect
            nx, ny, nw, nh = x0, y0, w0, h0
            step = self._grid_snap_fn()
            if "l" in self._resize_handle:
                nx = x0 + dx
                nw = w0 - dx
            if "r" in self._resize_handle:
                nw = w0 + dx
            if "t" in self._resize_handle:
                ny = y0 + dy
                nh = h0 - dy
            if "b" in self._resize_handle:
                nh = h0 + dy
            if step > 1:
                nx = round(nx / step) * step
                ny = round(ny / step) * step
                nw = round(nw / step) * step
                nh = round(nh / step) * step
            nw = max(16.0, nw)
            nh = max(8.0, nh)
            self.prepareGeometryChange()
            self._suppress_pos_cb = True
            self.setPos(nx, ny)
            self._last_pos = QPointF(nx, ny)
            self._suppress_pos_cb = False
            self._w = nw
            self._h = nh
            self._drag_moved = True
            self.update()
            self.geometryChanged.emit(self.widget_id, nx, ny, nw, nh)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._resize_handle is not None:
            self._resize_handle = None
            self._resize_start_scene = None
            self._resize_start_rect = None
            if self._drag_moved:
                self.dragFinished.emit(self.widget_id)
            event.accept()
            return
        super().mouseReleaseEvent(event)
        if self._drag_moved:
            self._drag_moved = False
            self.dragFinished.emit(self.widget_id)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.doubleClicked.emit(self.widget_id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and not self._suppress_pos_cb:
            pt: QPointF = value
            nx, ny = float(pt.x()), float(pt.y())
            if self._smart_snap_fn is not None:
                nx, ny = self._smart_snap_fn(self.widget_id, nx, ny, self._w, self._h)
            else:
                step = self._grid_snap_fn()
                if step > 1:
                    nx = round(nx / step) * step
                    ny = round(ny / step) * step
            return QPointF(nx, ny)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged and not self._suppress_pos_cb:
            pt = self.pos()
            dx = pt.x() - self._last_pos.x()
            dy = pt.y() - self._last_pos.y()
            self._last_pos = QPointF(pt)
            if abs(dx) > 0.01 or abs(dy) > 0.01:
                self._drag_moved = True
                if self.node.get("type") == "panel" and self._on_panel_delta is not None:
                    self._on_panel_delta(self.widget_id, dx, dy)
                self.geometryChanged.emit(self.widget_id, pt.x(), pt.y(), self._w, self._h)
        return super().itemChange(change, value)

    def _tpl(self, text: str) -> str:
        s = str(text or "")
        if "{{" not in s or self._preview_data_fn is None:
            return s
        data = self._preview_data_fn() or {}
        if not data:
            return s
        return re.sub(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}", lambda m: str(data[m.group(1)]) if m.group(1) in data else m.group(0), s)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.0, 0.0, self._w, self._h)
        wtype = str(self.node.get("type") or "text")
        props = self.node.get("props") or {}
        pdata = (self._preview_data_fn() if self._preview_data_fn is not None else None) or {}
        bind_key = str(self.node.get("bind_key") or "").strip()
        vis_key = str(self.node.get("visible_key") or "").strip()
        cond_hidden = bool(vis_key and vis_key in pdata and not pdata[vis_key])
        if cond_hidden:
            painter.setOpacity(0.25)

        if wtype == "panel":
            bg_alpha = max(0.0, min(1.0, float(props.get("bg_alpha", 0.90))))
            bg_col = _parse_qcolor(str(props.get("bg_color") or "#111318"), "#111318")
            bg_col.setAlphaF(bg_alpha)
            tex_path = str(props.get("bg_texture") or "")
            pix = self._tex_cache.get_pixmap(tex_path) if tex_path else None
            if pix is not None and not pix.isNull():
                painter.setOpacity(max(0.15, bg_alpha))
                painter.drawPixmap(rect.toRect(), pix)
                painter.setOpacity(1.0)
            else:
                painter.fillRect(rect, bg_col)
            if not bool(props.get("no_titlebar", True)):
                tb = QRectF(0.0, 0.0, self._w, min(28.0, self._h))
                painter.fillRect(tb, QColor(36, 29, 18, 235))
                painter.setPen(_parse_qcolor("#F2EAD9"))
                painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
                painter.drawText(tb.adjusted(10, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter, str(props.get("title") or self.node.get("name") or ""))
            bsize = float(props.get("border_size", 1.0))
            if bsize > 0:
                bcol = _parse_qcolor(str(props.get("border_color") or props.get("accent_color") or "#D9A844"), "#D9A844")
                painter.setPen(QPen(bcol, max(1.0, bsize)))
                painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))

        elif wtype == "header_banner":
            accent = _parse_qcolor(str(props.get("accent") or "#D9A844"), "#D9A844")
            painter.fillRect(rect, QColor(24, 22, 26, 220))
            painter.fillRect(QRectF(0.0, 0.0, 4.0, self._h), accent)
            painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 120), 1.0))
            painter.drawLine(QPointF(0.0, self._h - 1.0), QPointF(self._w, self._h - 1.0))
            painter.setFont(QFont("Microsoft YaHei UI", 11, QFont.Weight.Bold))
            painter.setPen(QColor("#FFF2CC"))
            painter.drawText(rect.adjusted(12, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._tpl(str(props.get("left") or "")))
            painter.setFont(QFont("Microsoft YaHei UI", 10))
            painter.setPen(QColor("#C8D2E0"))
            painter.drawText(rect.adjusted(10, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self._tpl(str(props.get("right") or "")))

        elif wtype == "text":
            col = _parse_qcolor(str(props.get("color") or "#F2EAD9"), "#F2EAD9")
            fsize = max(8, int(props.get("font_size", 17) or 17))
            painter.setFont(QFont("Microsoft YaHei UI", max(8, int(round(fsize * 0.72)))))
            painter.setPen(col)
            flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            if bool(props.get("wrap", True)):
                flags |= Qt.TextFlag.TextWordWrap
            txt = str(pdata[bind_key]) if (bind_key and bind_key in pdata) else self._tpl(str(props.get("text") or ""))
            painter.drawText(rect.adjusted(2, 2, -2, -2), flags, txt)

        elif wtype == "button":
            bg = _parse_qcolor(str(props.get("color") or "#38527A"), "#38527A")
            painter.fillRect(rect, bg)
            painter.setPen(QPen(QColor(217, 168, 68, 210), 1.2))
            painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
            painter.setPen(_parse_qcolor(str(props.get("text_color") or "#FFF6E0"), "#FFF6E0"))
            painter.setFont(QFont("Microsoft YaHei UI", 11, QFont.Weight.Bold))
            lbl = str(pdata[bind_key]) if (bind_key and bind_key in pdata) else self._tpl(str(props.get("label") or "按钮"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, lbl)

        elif wtype == "progress":
            raw_v = pdata[bind_key] if (bind_key and bind_key in pdata) else props.get("value", 0.75)
            try:
                val = max(0.0, min(1.0, float(raw_v)))
            except (TypeError, ValueError):
                val = 0.75
            painter.fillRect(rect, QColor(18, 20, 26, 230))
            fill_w = max(0.0, (self._w - 2.0) * val)
            if fill_w > 0:
                painter.fillRect(QRectF(1.0, 1.0, fill_w, max(1.0, self._h - 2.0)), _parse_qcolor(str(props.get("color") or "#28AA55"), "#28AA55"))
            painter.setPen(QPen(QColor(158, 130, 72, 200), 1.0))
            painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
            overlay = self._tpl(str(props.get("overlay") or ""))
            if overlay:
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, overlay)

        elif wtype == "icon_slot":
            painter.fillRect(rect, QColor(16, 18, 24, 235))
            pix = self._tex_cache.get_pixmap(str(props.get("path") or ""))
            if pix is not None and not pix.isNull():
                painter.drawPixmap(rect.adjusted(2, 2, -2, -2).toRect(), pix)
            else:
                painter.setPen(QColor("#8E9AAF"))
                painter.setFont(QFont("Microsoft YaHei UI", 9))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "图标")
            bcol = _parse_qcolor(str(props.get("border_color") or "#D9A844"), "#D9A844")
            painter.setPen(QPen(bcol, 2.0))
            painter.drawRect(rect.adjusted(1.0, 1.0, -1.0, -1.0))
            corner = self._tpl(str(props.get("corner_text") or ""))
            if corner:
                painter.setPen(QColor("#FFE066"))
                painter.setFont(QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold))
                painter.drawText(rect.adjusted(2, 2, -4, -3), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, corner)

        elif wtype == "image":
            alpha = max(0.0, min(1.0, float(props.get("alpha", 1.0))))
            img_path = str(pdata[bind_key]) if (bind_key and bind_key in pdata) else str(props.get("path") or "")
            pix = self._tex_cache.get_pixmap(img_path)
            if pix is not None and not pix.isNull():
                painter.setOpacity(alpha)
                painter.drawPixmap(rect.toRect(), pix)
                painter.setOpacity(1.0)
            else:
                painter.fillRect(rect, QColor(24, 30, 42, 180))
                painter.setPen(QColor("#94A3B8"))
                painter.setFont(QFont("Microsoft YaHei UI", 10))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "🖼 图片（点右侧「选图」或直接拖图）")
            bcol_s = str(props.get("border_color") or "").strip()
            if bcol_s and bcol_s.upper() != "#00000000":
                bcol = _parse_qcolor(bcol_s, "#D9A844")
                painter.setPen(QPen(bcol, 1.5))
                painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))

        elif wtype == "model3d":
            painter.fillRect(rect, QColor(14, 18, 28, 235))
            fb = str(props.get("fallback_icon") or "")
            pix = self._tex_cache.get_pixmap(fb) if fb else None
            if pix is not None and not pix.isNull():
                painter.setOpacity(0.55)
                painter.drawPixmap(rect.adjusted(3, 3, -3, -3).toRect(), pix)
                painter.setOpacity(1.0)
            # 3D 视口网格角标与模型名
            painter.fillRect(QRectF(4.0, 4.0, 56.0, 18.0), QColor(14, 165, 233, 210))
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold))
            painter.drawText(QRectF(4.0, 4.0, 56.0, 18.0), Qt.AlignmentFlag.AlignCenter, "3D模型")
            mdl_path = str(pdata[bind_key]) if (bind_key and bind_key in pdata) else str(props.get("path") or "")
            mdl_name = Path(mdl_path.replace("\\", "/")).name if mdl_path else "(未指定模型)"
            painter.fillRect(QRectF(2.0, max(2.0, self._h - 22.0), max(4.0, self._w - 4.0), 20.0), QColor(10, 12, 18, 210))
            painter.setPen(QColor("#E2E8F0"))
            painter.setFont(QFont("Microsoft YaHei UI", 8))
            painter.drawText(QRectF(5.0, max(2.0, self._h - 22.0), max(4.0, self._w - 10.0), 20.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, mdl_name)
            bcol = _parse_qcolor(str(props.get("border_color") or "#D9A844"), "#D9A844")
            painter.setPen(QPen(bcol, 2.0))
            painter.drawRect(rect.adjusted(1.0, 1.0, -1.0, -1.0))

        elif wtype == "stat_row":
            painter.setFont(QFont("Microsoft YaHei UI", 11))
            painter.setPen(_parse_qcolor(str(props.get("left_color") or "#FFCC44"), "#FFCC44"))
            painter.drawText(rect.adjusted(2, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._tpl(str(props.get("left") or "")))
            painter.setPen(_parse_qcolor(str(props.get("right_color") or "#E6ECF5"), "#E6ECF5"))
            rtxt = str(pdata[bind_key]) if (bind_key and bind_key in pdata) else self._tpl(str(props.get("right") or ""))
            painter.drawText(rect.adjusted(2, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, rtxt)

        elif wtype == "separator":
            col = _parse_qcolor(str(props.get("color") or "#9E824888"), "#9E8248")
            painter.setPen(QPen(col, 2.0))
            mid_y = self._h / 2.0
            painter.drawLine(QPointF(0.0, mid_y), QPointF(self._w, mid_y))

        elif wtype == "sparkline":
            painter.fillRect(rect, QColor(16, 18, 24, 210))
            vals = props.get("values") or [20, 40, 30, 55, 48, 70]
            if len(vals) >= 2:
                mn = min(vals)
                mx = max(vals)
                span = max(1e-5, mx - mn)
                poly = QPolygonF()
                for idx, v in enumerate(vals):
                    px = 4.0 + (self._w - 8.0) * (idx / max(1, len(vals) - 1))
                    py = self._h - 5.0 - (self._h - 10.0) * ((v - mn) / span)
                    poly.append(QPointF(px, py))
                painter.setPen(QPen(_parse_qcolor(str(props.get("color") or "#66EE99"), "#66EE99"), 2.0))
                painter.drawPolyline(poly)
            painter.setPen(QPen(QColor(120, 130, 150, 140), 1.0))
            painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
            ov = str(props.get("overlay") or "")
            if ov:
                painter.setPen(QColor("#E6ECF5"))
                painter.setFont(QFont("Microsoft YaHei UI", 9))
                painter.drawText(rect.adjusted(6, 2, -6, -2), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, ov)

        elif wtype == "button_row":
            btns = props.get("buttons") or []
            n = max(1, len(btns))
            gap = 6.0
            bw = max(16.0, (self._w - gap * (n - 1)) / n)
            painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
            for i, b in enumerate(btns):
                br = QRectF(i * (bw + gap), 0.0, bw, self._h)
                painter.fillRect(br, _parse_qcolor(str(b.get("color") or "#38527A"), "#38527A"))
                painter.setPen(QPen(QColor(217, 168, 68, 200), 1.0))
                painter.drawRect(br.adjusted(0.5, 0.5, -0.5, -0.5))
                painter.setPen(QColor("#FFF6E0"))
                painter.drawText(br, Qt.AlignmentFlag.AlignCenter, self._tpl(str(b.get("label") or f"按钮{i + 1}")))

        elif wtype == "tabs":
            items = props.get("items") or []
            active_i = int(props.get("active_index", 0) or 0)
            cx = 0.0
            painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
            for i, it in enumerate(items):
                tw = max(48.0, float(it.get("w", 110) or 110))
                tr = QRectF(cx, 0.0, tw, self._h)
                is_act = i == active_i
                painter.fillRect(tr, QColor("#4A3B1E") if is_act else QColor("#1D222D"))
                painter.setPen(QPen(QColor("#F5C242") if is_act else QColor("#475569"), 1.5 if is_act else 1.0))
                painter.drawRect(tr.adjusted(0.5, 0.5, -0.5, -0.5))
                painter.setPen(QColor("#FFF2CC") if is_act else QColor("#94A3B8"))
                painter.drawText(tr, Qt.AlignmentFlag.AlignCenter, self._tpl(str(it.get("label") or f"页签{i + 1}")))
                cx += tw + 4.0

        elif wtype == "grid":
            cols = max(1, int(props.get("cols", 3) or 3))
            cards = props.get("cards") or []
            gap = 8.0
            cw = max(40.0, (self._w - gap * (cols - 1)) / cols)
            ch = max(48.0, float(props.get("card_h", 116) or 116))
            for idx, c in enumerate(cards):
                r_i, c_i = divmod(idx, cols)
                cr = QRectF(c_i * (cw + gap), r_i * (ch + gap), cw, ch)
                if cr.bottom() > self._h + 24:
                    break
                ac = _parse_qcolor(str(c.get("accent_color") or "#D9A844"), "#D9A844")
                painter.fillRect(cr, QColor(18, 22, 30, 230))
                painter.fillRect(QRectF(cr.left(), cr.top(), cw, 3.0), ac)
                painter.setPen(QPen(ac, 1.0))
                painter.drawRect(cr.adjusted(0.5, 0.5, -0.5, -0.5))
                painter.setPen(QColor("#FFE066"))
                painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
                painter.drawText(cr.adjusted(8, 8, -8, -8), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, self._tpl(str(c.get("title") or "")))
                painter.setPen(QColor("#94A3B8"))
                painter.setFont(QFont("Microsoft YaHei UI", 8))
                painter.drawText(cr.adjusted(8, 28, -8, -28), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, self._tpl(str(c.get("desc") or "")))
                br = QRectF(cr.left() + 8, cr.bottom() - 28, max(24.0, cw - 16), 22.0)
                painter.fillRect(br, QColor("#2D4A38"))
                painter.setPen(QColor("#FFFFFF"))
                painter.drawText(br, Qt.AlignmentFlag.AlignCenter, self._tpl(str(c.get("btn_label") or "选择")))

        elif wtype == "minimap":
            painter.fillRect(rect, QColor(12, 24, 18, 235))
            pix = self._tex_cache.get_pixmap(str(props.get("path") or ""))
            if pix is not None and not pix.isNull():
                painter.drawPixmap(rect.adjusted(2, 2, -2, -2).toRect(), pix)
            else:
                painter.setPen(QPen(QColor(52, 211, 153, 80), 1.0))
                painter.drawLine(QPointF(0, self._h / 2), QPointF(self._w, self._h / 2))
                painter.drawLine(QPointF(self._w / 2, 0), QPointF(self._w / 2, self._h))
                painter.setPen(QColor("#6EE7B7"))
                painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "🗺 雷达小地图")
            bcol = _parse_qcolor(str(props.get("border_color") or "#D9A844"), "#D9A844")
            painter.setPen(QPen(bcol, 2.0))
            painter.drawRect(rect.adjusted(1.0, 1.0, -1.0, -1.0))

        # 条件隐藏提示角标（visible_key 在模拟数据中为 False 时）
        if cond_hidden:
            painter.setOpacity(0.92)
            badge = QRectF(max(0.0, self._w - 64.0), 2.0, 62.0, 16.0)
            painter.fillRect(badge, QColor(220, 38, 38, 210))
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "条件隐藏")

        # 15679 双向联调：局内点击回显绿色高亮脉冲框
        if getattr(self, "_live_flash", False):
            painter.setPen(QPen(QColor("#22C55E"), 3.5))
            painter.setBrush(QBrush(QColor(34, 197, 94, 48)))
            painter.drawRect(rect.adjusted(-2, -2, 2, 2))

        # 选中高亮边框 + 8 方向缩放手柄
        if self.isSelected():
            pen = QPen(QColor("#38BDF8"), 1.8, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect.adjusted(-1, -1, 1, 1))
            if not self.node.get("locked", False):
                painter.setPen(QPen(QColor("#0F172A"), 1.0))
                painter.setBrush(QBrush(QColor("#38BDF8")))
                for hr in self._handle_rects().values():
                    painter.drawRect(hr)

        painter.restore()


# ── 动态像素标尺（随缩放、滚动与鼠标实时联动） ─────────────────────────────

class _CanvasRulerWidget(QWidget):
    def __init__(self, orientation: Qt.Orientation, view: "UIDesignerCanvasView", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ori = orientation
        self._view = view
        self._cursor_val: Optional[float] = None
        if orientation == Qt.Orientation.Horizontal:
            self.setFixedHeight(20)
        else:
            self.setFixedWidth(26)
        self.setStyleSheet("background: #10141D;")

    def set_cursor_scene_val(self, val: Optional[float]) -> None:
        self._cursor_val = val
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#10141D"))
        z = max(0.15, float(self._view._zoom))
        # 根据缩放自适应主刻度间距（保证文字不重叠）
        major = 50
        for cand in (20, 50, 100, 200, 400):
            if cand * z >= 46.0:
                major = cand
                break
        minor = major / 5.0
        p.setFont(QFont("Consolas", 7))

        if self._ori == Qt.Orientation.Horizontal:
            w = self.width()
            h = self.height()
            s0 = self._view.mapToScene(0, 0).x()
            s1 = self._view.mapToScene(w, 0).x()
            start = int(s0 // minor) * minor
            x = start
            while x <= s1 + minor:
                vx = self._view.mapFromScene(QPointF(x, 0.0)).x()
                if -2 <= vx <= w + 2:
                    is_maj = abs(x % major) < 0.5 or abs((x % major) - major) < 0.5
                    p.setPen(QColor("#64748B") if is_maj else QColor("#334155"))
                    p.drawLine(int(vx), h - (10 if is_maj else 5), int(vx), h)
                    if is_maj:
                        p.setPen(QColor("#94A3B8"))
                        p.drawText(int(vx) + 2, 10, str(int(round(x))))
                x += minor
            if self._cursor_val is not None:
                cvx = self._view.mapFromScene(QPointF(self._cursor_val, 0.0)).x()
                p.setPen(QPen(QColor("#38BDF8"), 1.5))
                p.drawLine(int(cvx), 0, int(cvx), h)
            p.setPen(QColor("#334155"))
            p.drawLine(0, h - 1, w, h - 1)
        else:
            w = self.width()
            h = self.height()
            s0 = self._view.mapToScene(0, 0).y()
            s1 = self._view.mapToScene(0, h).y()
            start = int(s0 // minor) * minor
            y = start
            while y <= s1 + minor:
                vy = self._view.mapFromScene(QPointF(0.0, y)).y()
                if -2 <= vy <= h + 2:
                    is_maj = abs(y % major) < 0.5 or abs((y % major) - major) < 0.5
                    p.setPen(QColor("#64748B") if is_maj else QColor("#334155"))
                    p.drawLine(w - (10 if is_maj else 5), int(vy), w, int(vy))
                    if is_maj:
                        p.save()
                        p.translate(10, int(vy) + 12)
                        p.rotate(-90)
                        p.setPen(QColor("#94A3B8"))
                        p.drawText(0, 0, str(int(round(y))))
                        p.restore()
                y += minor
            if self._cursor_val is not None:
                cvy = self._view.mapFromScene(QPointF(0.0, self._cursor_val)).y()
                p.setPen(QPen(QColor("#38BDF8"), 1.5))
                p.drawLine(0, int(cvy), w, int(cvy))
            p.setPen(QColor("#334155"))
            p.drawLine(w - 1, 0, w - 1, h)
        p.end()


# ── 画布视图（支持滚轮缩放、中键/空格平移、智能辅助线、右键菜单与安全区绘制） ──

class UIDesignerCanvasView(QGraphicsView):
    zoomChanged = Signal(float)
    imageDropped = Signal(str, float, float)  # file_path, scene_x, scene_y
    cursorMovedScene = Signal(float, float)
    contextMenuRequested = Signal(QPointF, object)  # scene_pos, global_pos

    _IMG_EXTS = {".png", ".blp", ".jpg", ".jpeg", ".tga"}

    def __init__(self, scene: QGraphicsScene, parent: Optional[QWidget] = None) -> None:
        super().__init__(scene, parent)
        self._zoom: float = 0.55
        self._show_grid: bool = True
        self._show_safe_area: bool = True
        self._aspect_mode: str = "16:9"
        self._panning: bool = False
        self._space_held: bool = False
        self._pan_start = QPointF()
        self._guide_v: List[Tuple[float, float, float]] = []  # (x, y1, y2)
        self._guide_h: List[Tuple[float, float, float]] = []  # (y, x1, x2)
        self._guide_badges: List[Tuple[float, float, str]] = []  # (x, y, text)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setStyleSheet("QGraphicsView { background: #0B0E14; border: 1px solid rgba(148,163,184,0.28); }")
        self.set_zoom(self._zoom)

    def set_smart_guides(
        self,
        v_lines: List[Tuple[float, float, float]],
        h_lines: List[Tuple[float, float, float]],
        badges: Optional[List[Tuple[float, float, str]]] = None,
    ) -> None:
        self._guide_v = v_lines
        self._guide_h = h_lines
        self._guide_badges = badges or []
        self.viewport().update()

    def clear_smart_guides(self) -> None:
        if self._guide_v or self._guide_h or self._guide_badges:
            self._guide_v = []
            self._guide_h = []
            self._guide_badges = []
            self.viewport().update()

    def set_zoom(self, z: float) -> None:
        self._zoom = max(0.20, min(2.0, float(z)))
        self.resetTransform()
        self.scale(self._zoom, self._zoom)
        self.zoomChanged.emit(self._zoom)

    def fit_canvas(self) -> None:
        vw = self.viewport().width()
        vh = self.viewport().height()
        if vw < 120 or vh < 120:
            return
        z = min(vw / (CANVAS_W + 64.0), vh / (CANVAS_H + 64.0))
        self.set_zoom(max(0.20, min(2.0, z)))
        self.centerOn(CANVAS_W / 2.0, CANVAS_H / 2.0)

    def set_grid_visible(self, on: bool) -> None:
        self._show_grid = bool(on)
        self.viewport().update()

    def set_safe_area_visible(self, on: bool) -> None:
        self._show_safe_area = bool(on)
        self.viewport().update()

    def set_aspect_mode(self, mode: str) -> None:
        self._aspect_mode = mode if mode in ("16:9", "4:3", "21:9") else "16:9"
        self.viewport().update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta != 0:
            factor = 1.12 if delta > 0 else (1.0 / 1.12)
            self.set_zoom(self._zoom * factor)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            if not self._panning:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton or (self._space_held and event.button() == Qt.MouseButton.LeftButton):
            self._panning = True
            self._pan_start = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        sp = self.mapToScene(event.position().toPoint())
        self.cursorMovedScene.emit(sp.x(), sp.y())
        if self._panning:
            d = event.position() - self._pan_start
            self._pan_start = event.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - d.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - d.y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._panning and event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton):
            self._panning = False
            self.setCursor(Qt.CursorShape.OpenHandCursor if self._space_held else Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        sp = self.mapToScene(event.pos())
        self.contextMenuRequested.emit(sp, event.globalPos())
        event.accept()

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawForeground(painter, rect)
        if not self._guide_v and not self._guide_h and not self._guide_badges:
            return
        painter.save()
        pen = QPen(QColor("#F43F5E"), max(1.0, 1.5 / max(0.25, self._zoom)), Qt.PenStyle.DashLine)
        painter.setPen(pen)
        for gx, y1, y2 in self._guide_v:
            painter.drawLine(QPointF(gx, y1), QPointF(gx, y2))
        for gy, x1, x2 in self._guide_h:
            painter.drawLine(QPointF(x1, gy), QPointF(x2, gy))
        if self._guide_badges:
            inv_z = 1.0 / max(0.3, self._zoom)
            painter.setFont(QFont("Consolas", max(8, int(round(10 * inv_z))), QFont.Weight.Bold))
            for bx, by, txt in self._guide_badges:
                bw = (len(txt) * 7.5 + 10) * inv_z
                bh = 18 * inv_z
                r = QRectF(bx - bw / 2.0, by - bh / 2.0, bw, bh)
                painter.fillRect(r, QColor("#0EA5E9"))
                painter.setPen(QColor("#FFFFFF"))
                painter.drawText(r, Qt.AlignmentFlag.AlignCenter, txt)
        painter.restore()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            for u in event.mimeData().urls():
                if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in self._IMG_EXTS:
                    event.acceptProposedAction()
                    return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            sp = self.mapToScene(event.position().toPoint())
            dropped = False
            for idx, u in enumerate(event.mimeData().urls()):
                if u.isLocalFile():
                    fp = u.toLocalFile()
                    if Path(fp).suffix.lower() in self._IMG_EXTS:
                        self.imageDropped.emit(fp, round(sp.x() + idx * 24.0, 1), round(sp.y() + idx * 24.0, 1))
                        dropped = True
            if dropped:
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawBackground(painter, rect)
        stage = QRectF(0.0, 0.0, CANVAS_W, CANVAS_H)
        # 舞台暗色底图
        painter.fillRect(stage, QColor("#151A22"))
        if self._show_grid:
            painter.setPen(QPen(QColor(255, 255, 255, 14), 1.0))
            step = 32
            for x in range(step, CANVAS_W, step):
                painter.drawLine(x, 0, x, CANVAS_H)
            for y in range(step, CANVAS_H, step):
                painter.drawLine(0, y, CANVAS_W, y)
            # 中心十字参考线
            painter.setPen(QPen(QColor(56, 189, 248, 45), 1.0, Qt.PenStyle.DashLine))
            painter.drawLine(CANVAS_W // 2, 0, CANVAS_W // 2, CANVAS_H)
            painter.drawLine(0, CANVAS_H // 2, CANVAS_W, CANVAS_H // 2)

        # 魔兽原生/ImGui 主 HUD 安全区参考线（避免误挡顶栏与底部控制台）
        if self._show_safe_area:
            painter.setPen(QPen(QColor(217, 168, 68, 100), 1.5, Qt.PenStyle.DashLine))
            painter.setBrush(QBrush(QColor(217, 168, 68, 16)))
            top_bar = QRectF(220.0, 0.0, 1480.0, 42.0)
            bot_hud = QRectF(264.0, 792.0, 1392.0, 288.0)
            painter.drawRect(top_bar)
            painter.drawRect(bot_hud)
            painter.setPen(QColor(217, 168, 68, 150))
            painter.setFont(QFont("Microsoft YaHei UI", 12))
            painter.drawText(top_bar, Qt.AlignmentFlag.AlignCenter, "魔兽顶栏参考区 (220..1700 × 0..42)")
            painter.drawText(bot_hud, Qt.AlignmentFlag.AlignCenter, "魔兽底部石雕控制台参考区 (264..1656 × 792..1080)")

        # 1920×1080 外边框 + 4:3 / 21:9 多比例自适应参考框
        painter.setPen(QPen(QColor("#64748B"), 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(stage)
        if self._aspect_mode == "4:3":
            # 4:3 居中可视区 (1440×1080)
            r43 = QRectF(240.0, 0.0, 1440.0, float(CANVAS_H))
            painter.fillRect(QRectF(0.0, 0.0, 240.0, float(CANVAS_H)), QColor(0, 0, 0, 110))
            painter.fillRect(QRectF(1680.0, 0.0, 240.0, float(CANVAS_H)), QColor(0, 0, 0, 110))
            painter.setPen(QPen(QColor("#38BDF8"), 2.0, Qt.PenStyle.DashLine))
            painter.drawRect(r43)
            painter.setFont(QFont("Microsoft YaHei UI", 12, QFont.Weight.Bold))
            painter.drawText(QRectF(248.0, 8.0, 280.0, 24.0), Qt.AlignmentFlag.AlignLeft, "4:3 经典比例可视区 (1440×1080)")
        elif self._aspect_mode == "21:9":
            r21 = QRectF(-320.0, 0.0, 2560.0, float(CANVAS_H))
            painter.setPen(QPen(QColor("#A855F7"), 2.0, Qt.PenStyle.DashLine))
            painter.drawRect(r21)
            painter.setFont(QFont("Microsoft YaHei UI", 12, QFont.Weight.Bold))
            painter.drawText(QRectF(-310.0, 8.0, 320.0, 24.0), Qt.AlignmentFlag.AlignLeft, "21:9 带鱼屏扩展视口 (2560×1080)")


def import_image_to_project_assets(src_path: Path, project_root: Optional[Path]) -> str:
    """将图片归档到项目 assets/ui/（若已在项目 assets/ 内则直接返回相对路径），确保打包与跨机不丢图。"""
    src = Path(src_path)
    if project_root is None:
        return str(src)
    proj_res = Path(project_root).resolve()
    assets_root = proj_res / "assets"
    try:
        rel_in_assets = src.resolve().relative_to(assets_root)
        return ("assets/" + str(rel_in_assets).replace("\\", "/"))
    except Exception:
        pass
    ui_dir = assets_root / "ui"
    ui_dir.mkdir(parents=True, exist_ok=True)
    dst = ui_dir / src.name
    if dst.exists():
        # 若已有同名但内容不同的文件，自动递增后缀避免覆盖
        try:
            if dst.stat().st_size != src.stat().st_size or dst.read_bytes() != src.read_bytes():
                stem, suf = src.stem, src.suffix
                n = 1
                while (ui_dir / f"{stem}_{n}{suf}").exists():
                    n += 1
                dst = ui_dir / f"{stem}_{n}{suf}"
        except Exception:
            pass
    if not dst.exists():
        shutil.copy2(src, dst)
    return "assets/ui/" + dst.name


class _ImagePickerDialog(QDialog):
    """可视化贴图选择器：支持项目 assets/ 缩略图、导入外部图片自动归档、魔兽 MPQ 内置图标库。"""

    def __init__(
        self,
        tex_cache: _UITextureCache,
        project_root: Optional[Path],
        current_path: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("选择图片 / 魔兽图标")
        self.resize(680, 500)
        self._tex_cache = tex_cache
        self._project_root = project_root
        self._selected_path = str(current_path or "")

        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        # 搜索与导入栏
        top = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("🔍 搜索文件名或中文图标名（如 金币 / 圣骑士 / bg）...")
        self.search_edit.textChanged.connect(self._apply_filter)
        top.addWidget(self.search_edit, 1)

        btn_import = QPushButton("📥 导入外部图片")
        btn_import.setToolTip("从电脑任意位置选择图片，自动复制到项目 assets/ui/ 并写入相对路径")
        btn_import.clicked.connect(self._on_import_external)
        top.addWidget(btn_import)
        lay.addLayout(top)

        self.tabs = QTabWidget()

        # Tab 1: 项目贴图
        self.proj_list = self._make_icon_list()
        self.proj_list.itemClicked.connect(self._on_item_clicked)
        self.proj_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tabs.addTab(self.proj_list, "📁 项目贴图")

        # Tab 2: 魔兽内置图标
        self.mpq_list = self._make_icon_list()
        self.mpq_list.itemClicked.connect(self._on_item_clicked)
        self.mpq_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tabs.addTab(self.mpq_list, "⚔ 魔兽内置图标")

        lay.addWidget(self.tabs, 1)

        # 底部手动路径与确定按钮
        bot = QHBoxLayout()
        bot.addWidget(QLabel("已选路径:"))
        self.path_edit = QLineEdit(self._selected_path)
        bot.addWidget(self.path_edit, 1)
        lay.addLayout(bot)

        btns = _cn_btn_box()
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self._mpq_populated = False
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self._populate_project_assets()

    def _on_tab_changed(self, idx: int) -> None:
        if idx == 1 and not self._mpq_populated:
            self._mpq_populated = True
            self._populate_mpq_icons()
            if self.search_edit.text().strip():
                self._apply_filter(self.search_edit.text())

    def _make_icon_list(self) -> QListWidget:
        lw = QListWidget()
        lw.setViewMode(QListView.ViewMode.IconMode)
        lw.setIconSize(QSize(56, 56))
        lw.setGridSize(QSize(96, 86))
        lw.setResizeMode(QListView.ResizeMode.Adjust)
        lw.setWordWrap(True)
        lw.setMovement(QListView.Movement.Static)
        lw.setSpacing(6)
        return lw

    def _populate_project_assets(self) -> None:
        self.proj_list.clear()
        if self._project_root is None:
            return
        assets_dir = self._project_root / "assets"
        if not assets_dir.is_dir():
            return
        exts = {".png", ".blp", ".jpg", ".jpeg", ".tga"}
        files = sorted(
            (p for p in assets_dir.rglob("*") if p.is_file() and p.suffix.lower() in exts),
            key=lambda p: str(p).lower(),
        )
        for p in files[:200]:
            rel = "assets/" + str(p.relative_to(assets_dir)).replace("\\", "/")
            pix = self._tex_cache.get_pixmap(rel)
            icon = QIcon(pix.scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)) if (pix and not pix.isNull()) else QIcon()
            it = QListWidgetItem(icon, p.name)
            it.setToolTip(rel)
            it.setData(Qt.ItemDataRole.UserRole, rel)
            self.proj_list.addItem(it)

    def _populate_mpq_icons(self) -> None:
        self.mpq_list.clear()
        for cn_name, mpq_path in COMMON_WAR3_ICONS:
            pix = self._tex_cache.get_pixmap(mpq_path)
            icon = QIcon(pix.scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)) if (pix and not pix.isNull()) else QIcon()
            it = QListWidgetItem(icon, cn_name)
            it.setToolTip(f"{cn_name}\n{mpq_path}")
            it.setData(Qt.ItemDataRole.UserRole, mpq_path)
            self.mpq_list.addItem(it)

    def _apply_filter(self, txt: str) -> None:
        kw = txt.strip().lower()
        for lw in (self.proj_list, self.mpq_list):
            for i in range(lw.count()):
                it = lw.item(i)
                hay = f"{it.text()} {it.data(Qt.ItemDataRole.UserRole) or ''}".lower()
                it.setHidden(bool(kw) and kw not in hay)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        self.path_edit.setText(str(item.data(Qt.ItemDataRole.UserRole) or ""))

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        self.path_edit.setText(str(item.data(Qt.ItemDataRole.UserRole) or ""))
        self.accept()

    def _on_import_external(self) -> None:
        start_dir = str((self._project_root / "assets")) if self._project_root else ""
        fp, _ = QFileDialog.getOpenFileName(self, "导入外部图片到项目 assets/ui/", start_dir, "图片 (*.png *.blp *.jpg *.jpeg *.tga);;全部 (*.*)")
        if not fp:
            return
        rel = import_image_to_project_assets(Path(fp), self._project_root)
        self._tex_cache._cache.pop(rel, None)
        self.path_edit.setText(rel)
        self._populate_project_assets()
        self.tabs.setCurrentIndex(0)

    def selected_path(self) -> str:
        return self.path_edit.text().strip()


class _ObjectPickerDialog(QDialog):
    """物编 ↔ UI 一键打通：从当前地图的 unit/item/ability 物编中选取，自动带出名称、图标 BLP、3D 模型 MDX 与说明。"""

    def __init__(
        self,
        tex_cache: _UITextureCache,
        lni_dir: Optional[Path],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("🧩 从本项目物编选取（自动带出名称 / 图标 / 3D 模型 / 说明）")
        self.resize(620, 460)
        self._tex_cache = tex_cache
        self._lni_dir = lni_dir
        self._result: Optional[Dict[str, str]] = None

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.cat_cb = QComboBox()
        for ck, clbl in (("unit", "单位 / 英雄"), ("item", "物品 / 装备"), ("ability", "技能")):
            self.cat_cb.addItem(clbl, ck)
        self.cat_cb.currentIndexChanged.connect(self._reload_cat)
        self.search_e = QLineEdit()
        self.search_e.setPlaceholderText("🔍 搜索编号或中文名...")
        self.search_e.textChanged.connect(self._filter)
        top.addWidget(self.cat_cb)
        top.addWidget(self.search_e, 1)
        lay.addLayout(top)

        self.lw = QListWidget()
        self.lw.setIconSize(QSize(40, 40))
        self.lw.itemDoubleClicked.connect(self._accept_item)
        lay.addWidget(self.lw, 1)

        btns = _cn_btn_box()
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
        self._reload_cat()

    @staticmethod
    def _unquote(v: Any) -> str:
        s = str(v or "").strip()
        if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
            s = s[1:-1]
        return s.replace('\\"', '"').replace("\\\\", "\\")

    def _reload_cat(self) -> None:
        self.lw.clear()
        if self._lni_dir is None or not self._lni_dir.is_dir():
            self.lw.addItem("(当前项目暂无 LNI 物编目录，请先在物编编辑器保存一次)")
            return
        cat = str(self.cat_cb.currentData() or "unit")
        try:
            entries = load_map_objects(self._lni_dir, cat)
        except Exception:
            entries = []
        for e in entries:
            f = e.fields or {}
            name = self._unquote(f.get("Name") or f.get("name") or e.obj_id)
            icon_p = self._unquote(f.get("Art") or f.get("art") or "")
            mdl_p = self._unquote(f.get("file") or f.get("File") or "")
            tip = self._unquote(f.get("Ubertip") or f.get("Tip") or f.get("Description") or "")
            pix = self._tex_cache.get_pixmap(icon_p) if icon_p else None
            ic = QIcon(pix.scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)) if (pix and not pix.isNull()) else QIcon()
            it = QListWidgetItem(ic, f"[{e.obj_id}] {name}")
            it.setToolTip(f"图标: {icon_p}\n模型: {mdl_p}\n说明: {tip[:120]}")
            it.setData(Qt.ItemDataRole.UserRole, {
                "obj_id": e.obj_id, "name": name, "icon": icon_p, "model": mdl_p, "tooltip": tip,
            })
            self.lw.addItem(it)

    def _filter(self, txt: str) -> None:
        kw = txt.strip().lower()
        for i in range(self.lw.count()):
            it = self.lw.item(i)
            it.setHidden(bool(kw) and kw not in it.text().lower())

    def _accept_item(self, item: QListWidgetItem) -> None:
        d = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(d, dict):
            self._result = d
            self.accept()

    def _on_ok(self) -> None:
        cur = self.lw.currentItem()
        if cur is not None:
            self._accept_item(cur)

    def selected_object(self) -> Optional[Dict[str, str]]:
        return self._result


# ── 新建布局弹窗 ──────────────────────────────────────────────────────────

class _NewLayoutDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("新建界面布局")
        self.resize(400, 200)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.id_edit = QLineEdit("custom_panel")
        self.id_edit.setPlaceholderText("英文/数字/下划线，如 shop_modal")
        self.name_edit = QLineEdit("自定义面板")
        self.tpl_combo = QComboBox()
        for k, lbl in BUILTIN_TEMPLATES.items():
            self.tpl_combo.addItem(lbl, k)
        form.addRow("布局标识（文件名）:", self.id_edit)
        form.addRow("显示名称:", self.name_edit)
        form.addRow("起步模板:", self.tpl_combo)
        lay.addLayout(form)
        btns = _cn_btn_box()
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def get_values(self) -> Tuple[str, str, str]:
        lid = re.sub(r"[^a-zA-Z0-9_\-]", "_", self.id_edit.text().strip()) or "custom_panel"
        name = self.name_edit.text().strip() or lid
        tpl = str(self.tpl_combo.currentData() or "blank")
        return lid, name, tpl


# ── 主页面：QtUIDesignerPage ───────────────────────────────────────────────

class QtUIDesignerPage(QWidget):
    """PY作图小助手 可视化 UI 设计器主页面。"""

    _live_status_sig = Signal(bool, str)
    _live_ack_sig = Signal(dict)

    def __init__(
        self,
        get_cfg: Optional[Callable[[], StudioConfig]] = None,
        on_log: Optional[Callable[[str, str], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._get_cfg = get_cfg
        self._on_log = on_log
        self._cfg: Optional[StudioConfig] = None
        self._layouts_dir: Optional[Path] = None
        self._current_file: Optional[Path] = None
        self._doc: Dict[str, Any] = create_template_doc("blank", "custom_panel", "自定义面板")
        self._dirty: bool = False
        self._undo_stack: List[Dict[str, Any]] = []
        self._redo_stack: List[Dict[str, Any]] = []
        self._clipboard_node: Optional[Dict[str, Any]] = None
        self._items_by_id: Dict[str, UIWidgetGraphicsItem] = {}
        self._selected_id: str = ""
        self._rebuilding_ui: bool = False
        self._suppress_watcher: bool = False
        self._drag_undo_pushed: bool = False
        self._drag_snap_cache: Optional[Tuple[str, List[Tuple[float, float, float]], List[Tuple[float, float, float]]]] = None
        self._proj_events_cache: Tuple[float, str, List[Tuple[str, str]]] = (0.0, "", [])
        self._grid_snap_step: int = 8

        self._tex_cache = _UITextureCache()
        self._live_enabled: bool = False
        self._live_client = UILiveBridgeClient(
            on_status=lambda ok, msg: self._live_status_sig.emit(ok, msg),
            on_ack=lambda obj: self._live_ack_sig.emit(obj),
        )
        self._live_status_sig.connect(self._on_live_status)
        self._live_ack_sig.connect(self._on_live_ack)

        self._live_debounce = QTimer(self)
        self._live_debounce.setSingleShot(True)
        self._live_debounce.setInterval(60)
        self._live_debounce.timeout.connect(self._push_live_now)

        self._code_preview_debounce = QTimer(self)
        self._code_preview_debounce.setSingleShot(True)
        self._code_preview_debounce.setInterval(120)
        self._code_preview_debounce.timeout.connect(self._update_code_and_json_preview)

        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_external_fs_event)
        self._watcher.directoryChanged.connect(self._on_external_fs_event)
        self._watch_debounce = QTimer(self)
        self._watch_debounce.setSingleShot(True)
        self._watch_debounce.setInterval(350)
        self._watch_debounce.timeout.connect(self._handle_external_change)

        self._build_ui()
        self._rebuild_scene_and_tree()

    # ── UI 构建 ──────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        # 外部变更冲突横幅（默认隐藏，暗/浅双主题高对比度）
        self.conflict_bar = QFrame()
        self.conflict_bar.setVisible(False)
        self.conflict_bar.setStyleSheet(
            "QFrame { background: rgba(245, 158, 11, 0.22); border: 1px solid rgba(245, 158, 11, 0.75); border-radius: 8px; }"
        )
        c_lay = QHBoxLayout(self.conflict_bar)
        c_lay.setContentsMargins(10, 4, 10, 4)
        self.conflict_lbl = QLabel("检测到外部（如 AI 助手）修改了当前布局文件，且本地有未保存改动。")
        self.conflict_lbl.setStyleSheet("font-weight: 700; background: transparent;")
        btn_reload_ext = QPushButton("加载磁盘新版")
        btn_reload_ext.clicked.connect(self._reload_current_from_disk)
        btn_keep_local = QPushButton("保留本地版本")
        btn_keep_local.clicked.connect(lambda: self.conflict_bar.setVisible(False))
        c_lay.addWidget(self.conflict_lbl, 1)
        c_lay.addWidget(btn_reload_ext)
        c_lay.addWidget(btn_keep_local)
        root.addWidget(self.conflict_bar)

        # 顶栏工具条（使用全局 Card 样式，自动跟随暗黑/浅色/星光/樱花/抹茶主题）
        top_card = QFrame()
        top_card.setObjectName("Card")
        top_vbox = QVBoxLayout(top_card)
        top_vbox.setContentsMargins(10, 6, 10, 6)
        top_vbox.setSpacing(5)

        # 第一行：文件管理 + 一键换肤 + 15679 局内实时联调
        top_lay = QHBoxLayout()
        top_lay.setSpacing(6)

        top_lay.addWidget(QLabel("布局:"))
        self.file_combo = QComboBox()
        self.file_combo.setMinimumWidth(160)
        self.file_combo.setMaximumWidth(240)
        self.file_combo.currentIndexChanged.connect(self._on_file_selected)
        top_lay.addWidget(self.file_combo)

        btn_new = QPushButton("➕ 新建")
        btn_new.clicked.connect(self._on_new_layout)
        top_lay.addWidget(btn_new)

        self.btn_save = QPushButton("💾 保存")
        self.btn_save.clicked.connect(self.save_now)
        top_lay.addWidget(self.btn_save)

        btn_reload = QPushButton("🔄 刷新")
        btn_reload.setToolTip("从磁盘重新加载 src/ui_layouts/*.ui.json")
        btn_reload.clicked.connect(self._reload_current_from_disk)
        top_lay.addWidget(btn_reload)

        btn_bundle = QPushButton("📦 整套导出")
        btn_bundle.setToolTip("一键打包导出/导入本项目全部界面、素材与视图代码")
        bundle_menu = QMenu(self)
        bundle_menu.addAction("📦 导出整套界面包 (.w3ui.zip)", self._on_export_ui_bundle)
        bundle_menu.addAction("📥 导入整套界面包 (.w3ui.zip)", self._on_import_ui_bundle)
        bundle_menu.addSeparator()
        bundle_menu.addAction("🚀 一键生成全部视图代码 (ui_bundle.py)", self._on_export_all_views)
        btn_bundle.setMenu(bundle_menu)
        top_lay.addWidget(btn_bundle)

        self.theme_cb = QComboBox()
        self.theme_cb.addItem("🎨 一键换肤...", "")
        for tk, tinfo in UI_THEMES.items():
            self.theme_cb.addItem(tinfo["label"], tk)
        self.theme_cb.currentIndexChanged.connect(self._on_apply_theme)
        top_lay.addWidget(self.theme_cb)

        top_lay.addStretch(1)

        # 15679 局内实时联调控制区
        self.btn_live_toggle = QPushButton("⚡ 局内实时联调: 关")
        self.btn_live_toggle.setCheckable(True)
        self.btn_live_toggle.setStyleSheet(
            "QPushButton { padding: 4px 10px; border-radius: 6px; font-weight: 600; }"
            "QPushButton:checked { background: #16A34A; color: #FFFFFF; border: 1px solid #15803D; }"
        )
        self.btn_live_toggle.toggled.connect(self._on_live_toggled)
        top_lay.addWidget(self.btn_live_toggle)

        btn_push_once = QPushButton("推送")
        btn_push_once.setToolTip("向运行中的魔兽 (15679) 推送当前画布")
        btn_push_once.clicked.connect(self._push_live_now)
        top_lay.addWidget(btn_push_once)

        btn_clear_live = QPushButton("清除")
        btn_clear_live.setToolTip("清除魔兽局内的实时预览窗口")
        btn_clear_live.clicked.connect(self._clear_live_preview)
        top_lay.addWidget(btn_clear_live)

        self.live_status_lbl = QLabel("○ 未连接")
        self.live_status_lbl.setObjectName("Muted")
        self.live_status_lbl.setStyleSheet("font-size: 12px; padding-left: 4px;")
        top_lay.addWidget(self.live_status_lbl)
        top_vbox.addLayout(top_lay)

        # 第二行：画布视图控制（吸附、参考区、多比例、缩放）
        top_row2 = QHBoxLayout()
        top_row2.setSpacing(8)
        self.chk_snap = QCheckBox("吸附 8 像素")
        self.chk_snap.setChecked(True)
        self.chk_snap.toggled.connect(lambda on: setattr(self, "_grid_snap_step", 8 if on else 1))
        top_row2.addWidget(self.chk_snap)

        self.chk_safe = QCheckBox("原生界面参考区")
        self.chk_safe.setChecked(True)
        self.chk_safe.toggled.connect(lambda on: self.canvas_view.set_safe_area_visible(on))
        top_row2.addWidget(self.chk_safe)

        self.aspect_cb = QComboBox()
        for am in ("16:9", "4:3", "21:9"):
            self.aspect_cb.addItem(f"比例 {am}", am)
        self.aspect_cb.setToolTip("预览 16:9 / 4:3 / 21:9 不同魔兽窗口比例的可视区域")
        self.aspect_cb.currentIndexChanged.connect(lambda _i: self.canvas_view.set_aspect_mode(str(self.aspect_cb.currentData() or "16:9")))
        top_row2.addWidget(self.aspect_cb)

        btn_fit = QPushButton("🔍 适配画布")
        btn_fit.clicked.connect(lambda: self.canvas_view.fit_canvas())
        top_row2.addWidget(btn_fit)

        self.zoom_lbl = QLabel("55%")
        self.zoom_lbl.setMinimumWidth(38)
        top_row2.addWidget(self.zoom_lbl)
        top_row2.addStretch(1)
        top_vbox.addLayout(top_row2)

        root.addWidget(top_card)

        # 主三栏 Splitter：左（控件库 + 层级树） | 中（1920×1080 画布） | 右（属性检查器 + JSON/代码）
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(5)

        # ── 左栏（自动跟随全局主题 Card 样式） ──
        left_panel = QFrame()
        left_panel.setObjectName("Card")
        left_panel.setMinimumWidth(226)
        left_panel.setMaximumWidth(300)
        left_lay = QVBoxLayout(left_panel)
        left_lay.setContentsMargins(8, 8, 8, 8)
        left_lay.setSpacing(6)

        # 控件库分栏：基础控件（可滚动，15 种控件绝不挤压） vs 预制控件（内置 + 我的预制体）
        self.toolbox_tabs = QTabWidget()
        self.toolbox_tabs.setMaximumHeight(268)

        # Tab 1: 基础控件（含 3D 模型、按钮组、页签、网格、小地图）
        basic_scroll = QScrollArea()
        basic_scroll.setWidgetResizable(True)
        basic_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        basic_scroll.setFrameShape(QFrame.Shape.NoFrame)
        basic_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        basic_tab = QWidget()
        basic_tab.setStyleSheet("background: transparent;")
        tb_grid = QGridLayout(basic_tab)
        tb_grid.setContentsMargins(4, 5, 4, 5)
        tb_grid.setSpacing(4)
        for idx, (wtype, meta) in enumerate(WIDGET_TYPE_META.items()):
            btn = QPushButton(f"{meta['icon']} {meta['label']}")
            btn.setToolTip(meta["desc"])
            btn.setStyleSheet("QPushButton { text-align: left; padding: 4px 5px; font-size: 11px; }")
            btn.clicked.connect(lambda _c=False, wt=wtype: self._add_widget(wt))
            tb_grid.addWidget(btn, idx // 2, idx % 2)
        basic_scroll.setWidget(basic_tab)
        self.toolbox_tabs.addTab(basic_scroll, "🧩 基础控件")

        # Tab 2: 预制组合控件（内置游戏预制件 + 我的预制体）
        prefab_scroll = QScrollArea()
        prefab_scroll.setWidgetResizable(True)
        prefab_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        prefab_scroll.setFrameShape(QFrame.Shape.NoFrame)
        prefab_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.prefab_host = QWidget()
        self.prefab_host.setStyleSheet("background: transparent;")
        self.prefab_vbox = QVBoxLayout(self.prefab_host)
        self.prefab_vbox.setContentsMargins(4, 4, 4, 4)
        self.prefab_vbox.setSpacing(6)
        prefab_scroll.setWidget(self.prefab_host)
        self.toolbox_tabs.addTab(prefab_scroll, "📦 预制控件")
        self._rebuild_prefab_tab()

        left_lay.addWidget(self.toolbox_tabs)

        tree_hdr = QHBoxLayout()
        tlbl = QLabel("📑 层级大纲（上=前）")
        tlbl.setStyleSheet("font-weight: 700; border: none; background: transparent;")
        tree_hdr.addWidget(tlbl)
        tree_hdr.addStretch(1)
        left_lay.addLayout(tree_hdr)

        tree_ops = QHBoxLayout()
        tree_ops.setSpacing(3)
        for lbl, tip, fn in (
            ("置顶", "置于最前（最高优先级）", lambda: self._move_selected_order(999)),
            ("上移", "前移一层（提高优先级）", lambda: self._move_selected_order(1)),
            ("下移", "后移一层（降低优先级）", lambda: self._move_selected_order(-1)),
            ("置底", "置于最后（最低优先级）", lambda: self._move_selected_order(-999)),
            ("删除", "删除选中控件 (Delete)", self.delete_selected),
        ):
            tb = QPushButton(lbl)
            tb.setToolTip(tip)
            tb.setMinimumWidth(0)
            tb.setStyleSheet("QPushButton { padding: 2px 4px; font-size: 11px; }")
            tb.clicked.connect(fn)
            tree_ops.addWidget(tb, 1)
        left_lay.addLayout(tree_ops)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["控件", "类型"])
        self.tree.setColumnWidth(0, 145)
        self.tree.itemSelectionChanged.connect(self._on_tree_selection_changed)
        left_lay.addWidget(self.tree, 1)

        splitter.addWidget(left_panel)

        # ── 中栏：1920×1080 画布 ──
        center_wrap = QWidget()
        c_vlay = QVBoxLayout(center_wrap)
        c_vlay.setContentsMargins(0, 0, 0, 0)
        c_vlay.setSpacing(4)

        # 对齐 / 分布 / 同尺寸辅助条
        align_bar = QHBoxLayout()
        align_bar.setContentsMargins(2, 0, 2, 0)
        align_bar.setSpacing(3)
        for lbl, mode in (
            ("左", "left"),
            ("中", "hcenter"),
            ("右", "right"),
            ("顶", "top"),
            ("垂中", "vcenter"),
            ("底", "bottom"),
        ):
            ab = QPushButton(lbl)
            ab.setToolTip({
                "left": "左对齐", "hcenter": "水平居中", "right": "右对齐",
                "top": "顶对齐", "vcenter": "垂直居中", "bottom": "底对齐",
            }[mode])
            ab.setStyleSheet("QPushButton { font-size: 11px; padding: 2px 6px; }")
            ab.clicked.connect(lambda _c=False, m=mode: self._align_selected(m))
            align_bar.addWidget(ab)

        for lbl, tip, fn in (
            ("⫴ 均分X", "水平等距分布（需多选 ≥3 个控件）", lambda: self.distribute_selected("h")),
            ("⫳ 均分Y", "垂直等距分布（需多选 ≥3 个控件）", lambda: self.distribute_selected("v")),
            ("↔ 同宽", "多选统一宽度", lambda: self.match_selected_size("w")),
            ("↕ 同高", "多选统一高度", lambda: self.match_selected_size("h")),
            ("⧉ 克隆", "快速克隆选中控件 (Ctrl+D)", self.duplicate_selected),
        ):
            db = QPushButton(lbl)
            db.setToolTip(tip)
            db.setStyleSheet("QPushButton { font-size: 11px; padding: 2px 6px; }")
            db.clicked.connect(fn)
            align_bar.addWidget(db)

        align_bar.addStretch(1)
        self.status_hint_lbl = QLabel("双击改字 · 右键菜单")
        self.status_hint_lbl.setObjectName("Muted")
        self.status_hint_lbl.setStyleSheet("font-size: 11px;")
        align_bar.addWidget(self.status_hint_lbl)
        c_vlay.addLayout(align_bar)

        self.scene = QGraphicsScene(self)
        self.scene.setSceneRect(-120, -120, CANVAS_W + 240, CANVAS_H + 240)
        self.scene.selectionChanged.connect(self._on_scene_selection_changed)
        self.canvas_view = UIDesignerCanvasView(self.scene, self)
        self.canvas_view.zoomChanged.connect(self._on_canvas_zoom_changed)
        self.canvas_view.imageDropped.connect(self._on_canvas_image_dropped)
        self.canvas_view.contextMenuRequested.connect(self._on_canvas_context_menu)

        # 顶部 + 左侧动态像素标尺（2×2 网格紧贴画布）
        self.ruler_h = _CanvasRulerWidget(Qt.Orientation.Horizontal, self.canvas_view)
        self.ruler_v = _CanvasRulerWidget(Qt.Orientation.Vertical, self.canvas_view)
        self.canvas_view.horizontalScrollBar().valueChanged.connect(lambda _v: self.ruler_h.update())
        self.canvas_view.verticalScrollBar().valueChanged.connect(lambda _v: self.ruler_v.update())
        self.canvas_view.cursorMovedScene.connect(self._on_canvas_cursor_moved)

        canvas_grid = QGridLayout()
        canvas_grid.setContentsMargins(0, 0, 0, 0)
        canvas_grid.setSpacing(0)
        corner_lbl = QLabel("像素")
        corner_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        corner_lbl.setFixedSize(26, 20)
        corner_lbl.setStyleSheet("background: #10141D; color: #94A3B8; font-size: 8px; border-right: 1px solid #334155; border-bottom: 1px solid #334155;")
        canvas_grid.addWidget(corner_lbl, 0, 0)
        canvas_grid.addWidget(self.ruler_h, 0, 1)
        canvas_grid.addWidget(self.ruler_v, 1, 0)
        canvas_grid.addWidget(self.canvas_view, 1, 1)
        c_vlay.addLayout(canvas_grid, 1)

        splitter.addWidget(center_wrap)

        # ── 右栏：属性检查器 + 模拟数据 + 源码与数据（自动跟随全局主题） ──
        right_card = QFrame()
        right_card.setObjectName("Card")
        right_card.setMinimumWidth(316)
        right_card.setMaximumWidth(420)
        right_card_lay = QVBoxLayout(right_card)
        right_card_lay.setContentsMargins(6, 6, 6, 6)
        right_card_lay.setSpacing(0)

        self.right_tabs = QTabWidget()
        right_tabs = self.right_tabs
        right_tabs.currentChanged.connect(lambda idx: self._update_code_and_json_preview() if idx == 2 else None)

        # Tab 1: 属性检查器（禁用横向滚动，透明底继承全局主题）
        insp_scroll = QScrollArea()
        insp_scroll.setWidgetResizable(True)
        insp_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        insp_scroll.setFrameShape(QFrame.Shape.NoFrame)
        insp_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.insp_host = QWidget()
        self.insp_host.setStyleSheet("background: transparent;")
        self.insp_layout = QVBoxLayout(self.insp_host)
        self.insp_layout.setContentsMargins(8, 8, 10, 10)
        self.insp_layout.setSpacing(6)
        self.insp_layout.addStretch(1)
        insp_scroll.setWidget(self.insp_host)
        right_tabs.addTab(insp_scroll, "🎛 属性")

        # Tab 2: 模拟数据（实时驱动动态变量与显隐条件）
        mock_tab = QWidget()
        mock_tab.setStyleSheet("background: transparent;")
        mock_outer = QVBoxLayout(mock_tab)
        mock_outer.setContentsMargins(8, 8, 8, 8)
        mock_outer.setSpacing(6)
        mock_hdr = QHBoxLayout()
        mlbl = QLabel("🧪 预览模拟数据")
        mlbl.setStyleSheet("font-weight: 700;")
        mock_hdr.addWidget(mlbl)
        mock_hdr.addStretch(1)
        btn_pull_live = QPushButton("📡 抓局内数据")
        btn_pull_live.setToolTip("从运行中的魔兽抓取当前金木与主力英雄真实血蓝数据")
        btn_pull_live.clicked.connect(self._on_pull_game_data)
        mock_hdr.addWidget(btn_pull_live)
        btn_add_var = QPushButton("➕ 变量")
        btn_add_var.clicked.connect(self._on_add_mock_var)
        mock_hdr.addWidget(btn_add_var)
        mock_outer.addLayout(mock_hdr)

        mock_tip = QLabel("修改下方变量值会立即刷新画布与魔兽局内预览（用于测试血条、波次、金木、显隐条件）。")
        mock_tip.setObjectName("Muted")
        mock_tip.setWordWrap(True)
        mock_tip.setStyleSheet("font-size: 11px;")
        mock_outer.addWidget(mock_tip)

        mock_scroll = QScrollArea()
        mock_scroll.setWidgetResizable(True)
        mock_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        mock_scroll.setFrameShape(QFrame.Shape.NoFrame)
        mock_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.mock_host = QWidget()
        self.mock_host.setStyleSheet("background: transparent;")
        self.mock_layout = QVBoxLayout(self.mock_host)
        self.mock_layout.setContentsMargins(2, 2, 2, 2)
        self.mock_layout.setSpacing(6)
        self.mock_layout.addStretch(1)
        mock_scroll.setWidget(self.mock_host)
        mock_outer.addWidget(mock_scroll, 1)
        right_tabs.addTab(mock_tab, "🧪 模拟数据")

        # Tab 3: 源码与数据
        code_tab = QWidget()
        code_tab.setStyleSheet("background: transparent;")
        code_lay = QVBoxLayout(code_tab)
        code_lay.setContentsMargins(8, 8, 8, 8)
        code_lay.setSpacing(6)
        py_hdr = QHBoxLayout()
        py_hdr.addWidget(QLabel("局内接入视图类代码:"))
        py_hdr.addStretch(1)
        btn_gen_view = QPushButton("🚀 生成视图代码")
        btn_gen_view.setToolTip("一键在 src/gameplay/ui/ 生成完整可运行的视图类文件")
        btn_gen_view.clicked.connect(self._on_generate_view_file)
        py_hdr.addWidget(btn_gen_view)
        btn_copy_py = QPushButton("📋 复制")
        btn_copy_py.clicked.connect(self._copy_python_snippet)
        py_hdr.addWidget(btn_copy_py)
        code_lay.addLayout(py_hdr)

        self.py_snippet_edit = QPlainTextEdit()
        self.py_snippet_edit.setReadOnly(True)
        self.py_snippet_edit.setMaximumHeight(170)
        self.py_snippet_edit.setFont(QFont("Consolas", 9))
        code_lay.addWidget(self.py_snippet_edit)

        code_lay.addWidget(QLabel("实时布局数据预览:"))
        self.json_preview_edit = QPlainTextEdit()
        self.json_preview_edit.setReadOnly(True)
        self.json_preview_edit.setFont(QFont("Consolas", 9))
        code_lay.addWidget(self.json_preview_edit, 1)
        right_tabs.addTab(code_tab, "📄 源码与数据")

        right_card_lay.addWidget(right_tabs)
        splitter.addWidget(right_card)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        root.addWidget(splitter, 1)

    # ── 项目加载与文件监听 ────────────────────────────────────────────────

    def reload(self, *, force: bool = False) -> None:
        cfg = self._get_cfg() if self._get_cfg is not None else self._cfg
        self.set_project(cfg)

    def set_project(self, cfg: Optional[StudioConfig]) -> None:
        self._cfg = cfg
        self._proj_events_cache = (0.0, "", [])
        self.conflict_bar.setVisible(False)
        if cfg is None or not cfg.project_path:
            self._layouts_dir = None
            self._current_file = None
            self._refresh_file_list()
            return
        proj = Path(cfg.project_path)
        map_lni = getattr(cfg, "map_lni_dir", None)
        war3_dir = str(getattr(cfg, "war3_dir", "") or "")
        self._tex_cache.configure(war3_dir, proj, map_lni if (map_lni and Path(map_lni).is_dir()) else None)
        self._layouts_dir = proj / "src" / "ui_layouts"
        self._layouts_dir.mkdir(parents=True, exist_ok=True)
        self._refresh_file_list(select_first=True)
        self._rewatch_files()

    def _refresh_file_list(self, *, select_first: bool = False, select_path: Optional[Path] = None) -> None:
        self._rebuilding_ui = True
        try:
            self.file_combo.clear()
            files: List[Path] = []
            if self._layouts_dir is not None and self._layouts_dir.is_dir():
                files = sorted(self._layouts_dir.glob("*.ui.json"))
            for f in files:
                self.file_combo.addItem(f.name, str(f))
            if not files:
                self.file_combo.addItem("(暂无布局，点击「新建」创建)", "")
                self._current_file = None
                self._doc = create_template_doc("blank", "custom_panel", "示例面板")
                self._set_dirty(False)
                self._rebuild_scene_and_tree()
                return
            target = select_path or self._current_file
            idx = 0
            if target is not None:
                for i in range(self.file_combo.count()):
                    if self.file_combo.itemData(i) == str(target):
                        idx = i
                        break
            if select_first or target is not None:
                self.file_combo.setCurrentIndex(idx)
                self._load_file(Path(self.file_combo.itemData(idx)))
        finally:
            self._rebuilding_ui = False

    def _on_file_selected(self, idx: int) -> None:
        if self._rebuilding_ui or idx < 0:
            return
        raw = str(self.file_combo.itemData(idx) or "")
        if not raw:
            return
        p = Path(raw)
        if p.is_file() and p != self._current_file:
            if self._dirty:
                mb = QMessageBox(QMessageBox.Icon.Question, "未保存的改动", "当前布局有未保存修改，切换前是否保存？", parent=self)
                b_yes = mb.addButton("保存并切换", QMessageBox.ButtonRole.YesRole)
                b_no = mb.addButton("不保存", QMessageBox.ButtonRole.NoRole)
                b_ca = mb.addButton("取消", QMessageBox.ButtonRole.RejectRole)
                mb.exec()
                if mb.clickedButton() is b_ca:
                    self._rebuilding_ui = True
                    try:
                        for i in range(self.file_combo.count()):
                            if self.file_combo.itemData(i) == str(self._current_file or ""):
                                self.file_combo.setCurrentIndex(i)
                                break
                    finally:
                        self._rebuilding_ui = False
                    return
                if mb.clickedButton() is b_yes:
                    self.save_now()
            self._load_file(p)

    def _load_file(self, path: Path) -> None:
        try:
            self._doc = load_layout_file(path)
            self._current_file = path
            self._undo_stack.clear()
            self._redo_stack.clear()
            self._selected_id = ""
            self._set_dirty(False)
            self.conflict_bar.setVisible(False)
            self._rebuild_scene_and_tree()
            self._rewatch_files()
            self._schedule_live_push()
        except Exception as exc:
            QMessageBox.warning(self, "加载失败", f"无法解析 {path.name}:\n{exc}")

    def _reload_current_from_disk(self) -> None:
        self.conflict_bar.setVisible(False)
        if self._current_file is not None and self._current_file.is_file():
            self._load_file(self._current_file)
        else:
            self._refresh_file_list(select_first=True)

    def _rewatch_files(self) -> None:
        old_files = self._watcher.files()
        if old_files:
            self._watcher.removePaths(old_files)
        old_dirs = self._watcher.directories()
        if old_dirs:
            self._watcher.removePaths(old_dirs)
        if self._layouts_dir is not None and self._layouts_dir.is_dir():
            self._watcher.addPath(str(self._layouts_dir))
        if self._current_file is not None and self._current_file.is_file():
            self._watcher.addPath(str(self._current_file))

    def _on_external_fs_event(self, _path: str) -> None:
        if self._suppress_watcher:
            return
        self._watch_debounce.start()

    def _handle_external_change(self) -> None:
        if self._suppress_watcher:
            return
        if self._current_file is not None and self._current_file.is_file():
            if self._dirty:
                self.conflict_bar.setVisible(True)
                self._rewatch_files()
            else:
                self._load_file(self._current_file)
        else:
            self._refresh_file_list(select_first=True)

    # ── 新建 / 保存 / 撤销 / 重做 / 复制粘贴 / 删除 ───────────────────────

    def _on_new_layout(self) -> None:
        dlg = _NewLayoutDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        lid, name, tpl = dlg.get_values()
        doc = create_template_doc(tpl, lid, name)
        if self._layouts_dir is not None:
            out_path = self._layouts_dir / f"{lid}.ui.json"
            self._suppress_watcher = True
            try:
                doc = save_layout_file(out_path, doc)
            finally:
                self._suppress_watcher = False
            self._current_file = out_path
            self._doc = doc
            self._set_dirty(False)
            self._refresh_file_list(select_path=out_path)
            self._rewatch_files()
        else:
            self._doc = doc
            self._set_dirty(True)
            self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def save_now(self) -> bool:
        was_new = self._current_file is None
        if self._current_file is None:
            if self._layouts_dir is None:
                QMessageBox.information(self, "未选择项目", "请先在「项目工作台」选择一个项目后再保存。")
                return False
            lid = str(self._doc.get("id") or "custom_panel")
            self._current_file = self._layouts_dir / f"{lid}.ui.json"
        self._suppress_watcher = True
        try:
            self._doc = save_layout_file(self._current_file, self._doc)
            self._set_dirty(False)
            self.conflict_bar.setVisible(False)
            self.status_hint_lbl.setText(f"已保存: {self._current_file.name}")
            if was_new:
                self._rebuilding_ui = True
                try:
                    self.file_combo.clear()
                    files = sorted(self._layouts_dir.glob("*.ui.json")) if (self._layouts_dir and self._layouts_dir.is_dir()) else []
                    for f in files:
                        self.file_combo.addItem(f.name, str(f))
                    for i in range(self.file_combo.count()):
                        if self.file_combo.itemData(i) == str(self._current_file):
                            self.file_combo.setCurrentIndex(i)
                            break
                finally:
                    self._rebuilding_ui = False
            self._rewatch_files()
            self._schedule_live_push()
            return True
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"写入 {self._current_file} 失败:\n{exc}")
            return False
        finally:
            QTimer.singleShot(250, lambda: setattr(self, "_suppress_watcher", False))

    def _set_dirty(self, dirty: bool) -> None:
        self._dirty = bool(dirty)
        self.btn_save.setText("💾 保存*" if self._dirty else "💾 保存")

    def _push_undo(self) -> None:
        self._undo_stack.append(copy.deepcopy(self._doc))
        if len(self._undo_stack) > 60:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._redo_stack.append(copy.deepcopy(self._doc))
        self._doc = self._undo_stack.pop()
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        self._undo_stack.append(copy.deepcopy(self._doc))
        self._doc = self._redo_stack.pop()
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def delete_selected(self) -> None:
        sel_ids = self._get_selected_ids()
        if not sel_ids:
            return
        self._push_undo()
        remove_set = set(sel_ids)
        # 删除面板时一并移除其子控件
        changed = True
        while changed:
            changed = False
            for w in self._doc["widgets"]:
                if w.get("parent") in remove_set and w["id"] not in remove_set:
                    remove_set.add(w["id"])
                    changed = True
        self._doc["widgets"] = [w for w in self._doc["widgets"] if w["id"] not in remove_set]
        self._selected_id = ""
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def copy_selected(self) -> None:
        node = self._find_node(self._selected_id)
        if node is not None:
            self._clipboard_node = copy.deepcopy(node)

    def paste_selected(self) -> None:
        if self._clipboard_node is None:
            return
        self._push_undo()
        dup = copy.deepcopy(self._clipboard_node)
        dup["id"] = self._gen_unique_id(dup["type"])
        dup["name"] = f"{dup.get('name', dup['id'])} 副本"
        dup["x"] = float(dup.get("x", 0)) + 24.0
        dup["y"] = float(dup.get("y", 0)) + 24.0
        self._doc["widgets"].append(dup)
        self._selected_id = dup["id"]
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_C:
                self.copy_selected()
                event.accept()
                return
            if key == Qt.Key.Key_V:
                self.paste_selected()
                event.accept()
                return
            if key == Qt.Key.Key_D:
                self.duplicate_selected()
                event.accept()
                return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.canvas_view.hasFocus():
            self.delete_selected()
            event.accept()
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down) and self._selected_id:
            step = 8.0 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1.0
            dx = -step if key == Qt.Key.Key_Left else (step if key == Qt.Key.Key_Right else 0.0)
            dy = -step if key == Qt.Key.Key_Up else (step if key == Qt.Key.Key_Down else 0.0)
            node = self._find_node(self._selected_id)
            if node is not None and not node.get("locked"):
                self._push_undo()
                node["x"] = round(float(node["x"]) + dx, 1)
                node["y"] = round(float(node["y"]) + dy, 1)
                self._set_dirty(True)
                self._rebuild_scene_and_tree()
                self._schedule_live_push()
                event.accept()
                return
        super().keyPressEvent(event)

    # ── 节点操作与绝对坐标计算 ────────────────────────────────────────────

    def _find_node(self, wid: str) -> Optional[Dict[str, Any]]:
        for w in self._doc.get("widgets", []):
            if w.get("id") == wid:
                return w
        return None

    def _gen_unique_id(self, wtype: str) -> str:
        existing = {w.get("id") for w in self._doc.get("widgets", [])}
        n = 1
        while f"{wtype}_{n}" in existing:
            n += 1
        return f"{wtype}_{n}"

    def _compute_panel_rects(self) -> Dict[str, Tuple[float, float, float, float]]:
        out: Dict[str, Tuple[float, float, float, float]] = {}
        for w in self._doc.get("widgets", []):
            if w.get("type") == "panel":
                out[w["id"]] = resolve_abs_rect(
                    w["x"], w["y"], w["w"], w["h"], w.get("anchor", "top_left"), CANVAS_W, CANVAS_H
                )
        return out

    def _compute_abs_rect(self, node: Dict[str, Any], panel_rects: Dict[str, Tuple[float, float, float, float]]) -> Tuple[float, float, float, float]:
        pid = str(node.get("parent") or "")
        if pid and pid in panel_rects:
            px, py, pw, ph = panel_rects[pid]
            cx, cy, cw, ch = resolve_abs_rect(node["x"], node["y"], node["w"], node["h"], node.get("anchor", "top_left"), pw, ph)
            return (round(px + cx, 1), round(py + cy, 1), cw, ch)
        return resolve_abs_rect(node["x"], node["y"], node["w"], node["h"], node.get("anchor", "top_left"), CANVAS_W, CANVAS_H)

    def _add_widget(self, wtype: str) -> None:
        self._push_undo()
        wid = self._gen_unique_id(wtype)
        parent_id = ""
        if wtype != "panel":
            sel = self._find_node(self._selected_id)
            if sel is not None:
                if sel["type"] == "panel":
                    parent_id = sel["id"]
                elif sel.get("parent"):
                    parent_id = str(sel["parent"])
        if parent_id:
            node = create_default_widget(wtype, wid, x=24, y=48, parent_id=parent_id)
        else:
            dw, dh = WIDGET_TYPE_META[wtype]["default_size"]
            node = create_default_widget(wtype, wid, x=(CANVAS_W - dw) / 2.0, y=(CANVAS_H - dh) / 2.0)
        self._doc["widgets"].append(node)
        self._selected_id = wid
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _move_selected_order(self, delta: int) -> None:
        """
        层级优先级调整（delta > 0 提高优先级/前移置顶，delta < 0 降低优先级/后移置底）：
        - 选中顶层面板或顶层自由控件时：在顶层容器之间调整整组优先级（面板子控件随面板联动）；
        - 选中面板内子控件时：仅在同面板的兄弟控件之间调整先后顺序。
        """
        if not self._selected_id:
            return
        widgets = self._doc["widgets"]
        node = self._find_node(self._selected_id)
        if node is None:
            return
        valid_panels = {w["id"] for w in widgets if w.get("type") == "panel"}
        pid = str(node.get("parent") or "")
        is_child = bool(pid and pid in valid_panels)

        if is_child:
            # 在同一父面板的子控件之间调序
            sib_indices = [i for i, w in enumerate(widgets) if str(w.get("parent") or "") == pid]
            sib_nodes = [widgets[i] for i in sib_indices]
            pos = next((k for k, w in enumerate(sib_nodes) if w["id"] == self._selected_id), -1)
            if pos < 0:
                return
            npos = max(0, min(len(sib_nodes) - 1, pos + delta))
            if npos == pos:
                return
            self._push_undo()
            sib_nodes.insert(npos, sib_nodes.pop(pos))
            for slot_i, new_w in zip(sib_indices, sib_nodes):
                widgets[slot_i] = new_w
        else:
            # 在顶层条目（面板 + 顶层自由控件）之间整体调序，保持每个面板与其子控件的归属关系
            top_nodes = [w for w in widgets if not (w.get("parent") and str(w["parent"]) in valid_panels)]
            kids_by_p: Dict[str, List[Dict[str, Any]]] = {}
            for w in widgets:
                wp = str(w.get("parent") or "")
                if wp and wp in valid_panels:
                    kids_by_p.setdefault(wp, []).append(w)
            pos = next((k for k, w in enumerate(top_nodes) if w["id"] == self._selected_id), -1)
            if pos < 0:
                return
            npos = max(0, min(len(top_nodes) - 1, pos + delta))
            if npos == pos:
                return
            self._push_undo()
            top_nodes.insert(npos, top_nodes.pop(pos))
            rebuilt: List[Dict[str, Any]] = []
            for tn in top_nodes:
                rebuilt.append(tn)
                if tn.get("type") == "panel":
                    rebuilt.extend(kids_by_p.get(tn["id"], []))
            self._doc["widgets"] = rebuilt

        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _get_selected_ids(self) -> List[str]:
        ids = [it.widget_id for it in self.scene.selectedItems() if isinstance(it, UIWidgetGraphicsItem)]
        if not ids and self._selected_id:
            ids = [self._selected_id]
        return ids

    def _align_selected(self, mode: str) -> None:
        ids = self._get_selected_ids()
        if not ids:
            return
        panel_rects = self._compute_panel_rects()
        nodes = [self._find_node(wid) for wid in ids]
        nodes = [n for n in nodes if n is not None and not n.get("locked")]
        if not nodes:
            return
        self._push_undo()
        rects = {n["id"]: self._compute_abs_rect(n, panel_rects) for n in nodes}
        if len(nodes) == 1:
            # 单个控件相对其父容器对齐
            n = nodes[0]
            pid = str(n.get("parent") or "")
            bx, by, bw, bh = panel_rects[pid] if (pid and pid in panel_rects) else (0.0, 0.0, float(CANVAS_W), float(CANVAS_H))
            ax, ay, w, h = rects[n["id"]]
            if mode == "left":
                ax = bx + 12.0
            elif mode == "hcenter":
                ax = bx + (bw - w) / 2.0
            elif mode == "right":
                ax = bx + bw - w - 12.0
            elif mode == "top":
                ay = by + 12.0
            elif mode == "vcenter":
                ay = by + (bh - h) / 2.0
            elif mode == "bottom":
                ay = by + bh - h - 12.0
            self._apply_abs_rect_to_node(n, ax, ay, w, h, panel_rects)
        else:
            ref_min_x = min(r[0] for r in rects.values())
            ref_max_x = max(r[0] + r[2] for r in rects.values())
            ref_cx = (ref_min_x + ref_max_x) / 2.0
            ref_min_y = min(r[1] for r in rects.values())
            ref_max_y = max(r[1] + r[3] for r in rects.values())
            ref_cy = (ref_min_y + ref_max_y) / 2.0
            for n in nodes:
                ax, ay, w, h = rects[n["id"]]
                if mode == "left":
                    ax = ref_min_x
                elif mode == "hcenter":
                    ax = ref_cx - w / 2.0
                elif mode == "right":
                    ax = ref_max_x - w
                elif mode == "top":
                    ay = ref_min_y
                elif mode == "vcenter":
                    ay = ref_cy - h / 2.0
                elif mode == "bottom":
                    ay = ref_max_y - h
                self._apply_abs_rect_to_node(n, ax, ay, w, h, panel_rects)
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _apply_abs_rect_to_node(
        self,
        node: Dict[str, Any],
        abs_x: float,
        abs_y: float,
        w: float,
        h: float,
        panel_rects: Dict[str, Tuple[float, float, float, float]],
    ) -> None:
        pid = str(node.get("parent") or "")
        if pid and pid in panel_rects:
            px, py, pw, ph = panel_rects[pid]
            rx, ry = abs_to_anchored(abs_x - px, abs_y - py, w, h, node.get("anchor", "top_left"), pw, ph)
        else:
            rx, ry = abs_to_anchored(abs_x, abs_y, w, h, node.get("anchor", "top_left"), CANVAS_W, CANVAS_H)
        node["x"] = rx
        node["y"] = ry
        node["w"] = round(max(8.0, w), 1)
        node["h"] = round(max(8.0, h), 1)

    # ── 画布、层级树、属性面板同步 ─────────────────────────────────────────

    def _rebuild_scene_and_tree(self) -> None:
        self._rebuilding_ui = True
        try:
            self.scene.clear()
            self._items_by_id.clear()
            panel_rects = self._compute_panel_rects()
            widgets = self._doc.get("widgets", [])
            valid_panels = {w["id"] for w in widgets if w.get("type") == "panel"}

            # 拆分为顶层条目（面板 + 顶层自由控件）和各面板子控件列表
            top_nodes: List[Dict[str, Any]] = []
            kids_by_panel: Dict[str, List[Dict[str, Any]]] = {}
            for node in widgets:
                pid = str(node.get("parent") or "")
                if pid and pid in valid_panels:
                    kids_by_panel.setdefault(pid, []).append(node)
                else:
                    top_nodes.append(node)

            # 严格树形分组 Z 序：每个顶层面板占一个 1000 级段（面板=base，子控件=base+1..N），
            # 彻底杜绝下层面板的子控件穿透覆盖到上层面板之上！
            for layer_idx, node in enumerate(top_nodes):
                base_z = (layer_idx + 1) * 1000.0
                if node.get("type") == "panel":
                    pid = node["id"]
                    p_item = self._create_graphics_item(node, panel_rects[pid], base_z)
                    self.scene.addItem(p_item)
                    self._items_by_id[pid] = p_item
                    for c_idx, child in enumerate(kids_by_panel.get(pid, [])):
                        c_item = self._create_graphics_item(
                            child, self._compute_abs_rect(child, panel_rects), base_z + c_idx + 1.0
                        )
                        self.scene.addItem(c_item)
                        self._items_by_id[child["id"]] = c_item
                else:
                    item = self._create_graphics_item(node, self._compute_abs_rect(node, panel_rects), base_z)
                    self.scene.addItem(item)
                    self._items_by_id[node["id"]] = item

            # 重建层级大纲树（顶部 = 最前/最高优先级，与 Figma/PS 图层直觉完全一致）
            self.tree.clear()
            for node in reversed(top_nodes):
                ti = self._make_tree_item(node)
                self.tree.addTopLevelItem(ti)
                if node.get("type") == "panel":
                    ti.setExpanded(True)
                    for child in reversed(kids_by_panel.get(node["id"], [])):
                        ti.addChild(self._make_tree_item(child))

            # 恢复选中状态
            if self._selected_id and self._selected_id in self._items_by_id:
                self._items_by_id[self._selected_id].setSelected(True)
                self._select_tree_item_by_id(self._selected_id)
            else:
                self._selected_id = ""

            self._rebuild_inspector()
            self._rebuild_mock_data_tab()
            self._update_code_and_json_preview()
        finally:
            self._rebuilding_ui = False

    def _create_graphics_item(self, node: Dict[str, Any], abs_r: Tuple[float, float, float, float], z: float) -> UIWidgetGraphicsItem:
        item = UIWidgetGraphicsItem(
            node,
            abs_r,
            self._tex_cache,
            grid_snap_fn=lambda: self._grid_snap_step,
            smart_snap_fn=self._smart_snap_position,
            preview_data_fn=lambda: self._doc.get("preview_data") or {},
            on_panel_delta=self._on_panel_moved_delta,
        )
        item.setZValue(z)
        item.geometryChanged.connect(self._on_item_geometry_changed)
        item.dragFinished.connect(self._on_item_drag_finished)
        item.doubleClicked.connect(self._on_item_double_clicked)
        return item

    def _make_tree_item(self, node: Dict[str, Any]) -> QTreeWidgetItem:
        wtype = node.get("type", "text")
        meta = WIDGET_TYPE_META.get(wtype, {"icon": "•", "label": wtype})
        vis_mark = "" if node.get("visible", True) else "[隐] "
        lock_mark = "🔒" if node.get("locked", False) else ""
        ti = QTreeWidgetItem([f"{vis_mark}{lock_mark}{meta['icon']} {node.get('name') or node['id']}", meta["label"]])
        ti.setData(0, Qt.ItemDataRole.UserRole, node["id"])
        return ti

    def _select_tree_item_by_id(self, wid: str) -> None:
        def _walk(item: QTreeWidgetItem) -> bool:
            if item.data(0, Qt.ItemDataRole.UserRole) == wid:
                self.tree.setCurrentItem(item)
                return True
            for i in range(item.childCount()):
                if _walk(item.child(i)):
                    return True
            return False

        for i in range(self.tree.topLevelItemCount()):
            if _walk(self.tree.topLevelItem(i)):
                return

    def _on_panel_moved_delta(self, panel_id: str, dx: float, dy: float) -> None:
        """拖动面板时，同步视觉平移其所有子控件图元（子控件相对坐标不变）。"""
        for node in self._doc.get("widgets", []):
            if node.get("parent") == panel_id:
                it = self._items_by_id.get(node["id"])
                if it is not None:
                    it._suppress_pos_cb = True
                    it.setPos(it.pos().x() + dx, it.pos().y() + dy)
                    it._last_pos = QPointF(it.pos())
                    it._suppress_pos_cb = False

    def _on_item_geometry_changed(self, wid: str, abs_x: float, abs_y: float, w: float, h: float) -> None:
        if self._rebuilding_ui:
            return
        node = self._find_node(wid)
        if node is None:
            return
        if not self._drag_undo_pushed:
            self._push_undo()
            self._drag_undo_pushed = True
        panel_rects = self._compute_panel_rects()
        self._apply_abs_rect_to_node(node, abs_x, abs_y, w, h, panel_rects)
        # 若缩放/移动了面板，实时同步其带锚点（如居中/右下）的子控件视觉坐标
        if node.get("type") == "panel":
            new_panel_rects = self._compute_panel_rects()
            for child in self._doc.get("widgets", []):
                if child.get("parent") == wid:
                    cit = self._items_by_id.get(child["id"])
                    if cit is not None:
                        cit.sync_from_node(child, self._compute_abs_rect(child, new_panel_rects))
        self._set_dirty(True)
        self._schedule_code_preview()
        self._schedule_live_push()

    def _on_item_drag_finished(self, wid: str) -> None:
        self._drag_undo_pushed = False
        self._drag_snap_cache = None
        self.canvas_view.clear_smart_guides()
        self._rebuild_inspector()

    def _on_canvas_zoom_changed(self, z: float) -> None:
        self.zoom_lbl.setText(f"{int(round(z * 100))}%")
        self.ruler_h.update()
        self.ruler_v.update()

    def _on_canvas_cursor_moved(self, sx: float, sy: float) -> None:
        self.ruler_h.set_cursor_scene_val(sx)
        self.ruler_v.set_cursor_scene_val(sy)

    def _smart_snap_position(self, wid: str, nx: float, ny: float, w: float, h: float) -> Tuple[float, float]:
        """Figma 级智能磁吸（拖拽期间缓存候选对齐线，200+ 控件依然 <0.1ms/帧）。"""
        thresh = 6.0
        if self._drag_snap_cache is not None and self._drag_snap_cache[0] == wid:
            _, xs, ys = self._drag_snap_cache
        else:
            panel_rects = self._compute_panel_rects()
            xs = [(0.0, 0.0, CANVAS_H), (CANVAS_W / 2.0, 0.0, CANVAS_H), (float(CANVAS_W), 0.0, CANVAS_H)]
            ys = [(0.0, 0.0, CANVAS_W), (CANVAS_H / 2.0, 0.0, CANVAS_W), (float(CANVAS_H), 0.0, CANVAS_W)]

            cur_node = self._find_node(wid)
            cur_parent = str(cur_node.get("parent") or "") if cur_node else ""
            if cur_parent and cur_parent in panel_rects:
                px, py, pw, ph = panel_rects[cur_parent]
                for gx in (px, px + pw / 2.0, px + pw):
                    xs.append((gx, py, py + ph))
                for gy in (py, py + ph / 2.0, py + ph):
                    ys.append((gy, px, px + pw))

            for other in self._doc.get("widgets", []):
                oid = other.get("id")
                if oid == wid or not other.get("visible", True):
                    continue
                if cur_node and cur_node.get("type") == "panel" and other.get("parent") == wid:
                    continue
                ox, oy, ow, oh = self._compute_abs_rect(other, panel_rects)
                for gx in (ox, ox + ow / 2.0, ox + ow):
                    xs.append((gx, oy, oy + oh))
                for gy in (oy, oy + oh / 2.0, oy + oh):
                    ys.append((gy, ox, ox + ow))
            self._drag_snap_cache = (wid, xs, ys)

        best_dx = thresh + 1.0
        snap_x = nx
        v_guides: List[Tuple[float, float, float]] = []
        for edge_off in (0.0, w / 2.0, w):
            cur_x = nx + edge_off
            for gx, y1, y2 in xs:
                d = abs(cur_x - gx)
                if d <= thresh and d < best_dx:
                    best_dx = d
                    snap_x = gx - edge_off
                    v_guides = [(gx, min(y1, ny), max(y2, ny + h))]

        best_dy = thresh + 1.0
        snap_y = ny
        h_guides: List[Tuple[float, float, float]] = []
        for edge_off in (0.0, h / 2.0, h):
            cur_y = ny + edge_off
            for gy, x1, x2 in ys:
                d = abs(cur_y - gy)
                if d <= thresh and d < best_dy:
                    best_dy = d
                    snap_y = gy - edge_off
                    h_guides = [(gy, min(x1, snap_x), max(x2, snap_x + w))]

        step = self._grid_snap_step
        if not v_guides and step > 1:
            snap_x = round(snap_x / step) * step
        if not h_guides and step > 1:
            snap_y = round(snap_y / step) * step

        badges: List[Tuple[float, float, str]] = []
        if v_guides:
            badges.append((v_guides[0][0], max(14.0, snap_y - 12.0), f"X:{int(round(snap_x))}"))
        if h_guides:
            badges.append((max(36.0, snap_x - 24.0), h_guides[0][0], f"Y:{int(round(snap_y))}"))
        self.canvas_view.set_smart_guides(v_guides, h_guides, badges)
        return (round(snap_x, 1), round(snap_y, 1))

    def _on_item_double_clicked(self, wid: str) -> None:
        """画布双击直接原地改字（文本/按钮/标题横幅/进度条/面板标题），零来回找输入框。"""
        node = self._find_node(wid)
        if node is None or node.get("locked"):
            return
        wtype = node["type"]
        props = node.setdefault("props", {})
        field_map = {
            "text": ("text", "编辑文本内容"),
            "button": ("label", "编辑按钮文字"),
            "panel": ("title", "编辑面板标题"),
            "header_banner": ("left", "编辑横幅标题"),
            "progress": ("overlay", "编辑进度条覆盖文字"),
            "stat_row": ("left", "编辑左侧属性文字"),
        }
        if wtype in field_map:
            pk, title = field_map[wtype]
            txt, ok = _cn_input_text(self, title, f"{title}（支持 {{{{变量}}}}）:", str(props.get(pk, "")))
            if ok:
                self._edit_node_prop(wid, pk, txt)
                self._rebuild_inspector()
        elif wtype in ("image", "icon_slot"):
            proj_root = Path(self._cfg.project_path) if (self._cfg and self._cfg.project_path) else None
            dlg = _ImagePickerDialog(self._tex_cache, proj_root, str(props.get("path", "")), self)
            if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_path():
                self._edit_node_prop(wid, "path", dlg.selected_path())
                self._rebuild_inspector()

    def duplicate_selected(self) -> None:
        """Ctrl+D 快速克隆选中控件（选中面板时自动连带其所有子控件整组克隆）。"""
        ids = self._get_selected_ids()
        if not ids:
            return
        self._push_undo()
        widgets = self._doc["widgets"]
        used_ids = {w["id"] for w in widgets}
        new_nodes: List[Dict[str, Any]] = []
        new_sel_ids: List[str] = []
        id_remap: Dict[str, str] = {}

        def _next_id(base: str) -> str:
            n = 1
            while f"{base}_{n}" in used_ids:
                n += 1
            out = f"{base}_{n}"
            used_ids.add(out)
            return out

        selected_set = set(ids)
        for w in list(widgets):
            if w["id"] not in selected_set:
                continue
            dup = copy.deepcopy(w)
            nid = _next_id(w["type"])
            id_remap[w["id"]] = nid
            dup["id"] = nid
            dup["name"] = f"{w.get('name') or w['id']} 副本"
            dup["x"] = round(float(w.get("x", 0)) + 16.0, 1)
            dup["y"] = round(float(w.get("y", 0)) + 16.0, 1)
            new_nodes.append(dup)
            new_sel_ids.append(nid)

        # 若克隆了面板，自动把该面板下未被单独选中的子控件也整组克隆进新面板
        for old_pid, new_pid in list(id_remap.items()):
            src_p = self._find_node(old_pid)
            if src_p is None or src_p.get("type") != "panel":
                continue
            for c in list(widgets):
                if c.get("parent") == old_pid and c["id"] not in selected_set:
                    cdup = copy.deepcopy(c)
                    cdup["id"] = _next_id(c["type"])
                    cdup["parent"] = new_pid
                    new_nodes.append(cdup)

        widgets.extend(new_nodes)
        self._selected_id = new_sel_ids[0] if new_sel_ids else ""
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        for sid in new_sel_ids:
            if sid in self._items_by_id:
                self._items_by_id[sid].setSelected(True)
        self._schedule_live_push()

    def distribute_selected(self, axis: str) -> None:
        """多选水平 (h) 或垂直 (v) 等距分布（需选中 ≥3 个未锁定控件）。"""
        ids = self._get_selected_ids()
        panel_rects = self._compute_panel_rects()
        nodes = [self._find_node(wid) for wid in ids]
        nodes = [n for n in nodes if n is not None and not n.get("locked")]
        if len(nodes) < 3:
            self.status_hint_lbl.setText("等距分布需要多选至少 3 个控件（框选或 Ctrl+点击）")
            return
        self._push_undo()
        items = [(n, self._compute_abs_rect(n, panel_rects)) for n in nodes]
        if axis == "h":
            items.sort(key=lambda t: t[1][0])
            left = items[0][1][0]
            right = items[-1][1][0] + items[-1][1][2]
            total_w = sum(t[1][2] for t in items)
            gap = (right - left - total_w) / max(1, len(items) - 1)
            cur = left
            for n, (_ax, ay, w, h) in items:
                self._apply_abs_rect_to_node(n, round(cur, 1), ay, w, h, panel_rects)
                cur += w + gap
        else:
            items.sort(key=lambda t: t[1][1])
            top = items[0][1][1]
            bot = items[-1][1][1] + items[-1][1][3]
            total_h = sum(t[1][3] for t in items)
            gap = (bot - top - total_h) / max(1, len(items) - 1)
            cur = top
            for n, (ax, _ay, w, h) in items:
                self._apply_abs_rect_to_node(n, ax, round(cur, 1), w, h, panel_rects)
                cur += h + gap
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def match_selected_size(self, dim: str) -> None:
        """多选统一宽度 (w) 或高度 (h)，以第一个选中控件为基准。"""
        ids = self._get_selected_ids()
        nodes = [self._find_node(wid) for wid in ids]
        nodes = [n for n in nodes if n is not None and not n.get("locked")]
        if len(nodes) < 2:
            self.status_hint_lbl.setText("同宽/同高需要多选至少 2 个控件")
            return
        self._push_undo()
        ref = float(nodes[0][dim])
        for n in nodes[1:]:
            n[dim] = ref
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def group_selected_into_panel(self) -> None:
        """将当前选中的控件一键打组包进一个新建面板容器，并自动换算相对坐标。"""
        ids = self._get_selected_ids()
        panel_rects = self._compute_panel_rects()
        nodes = [self._find_node(wid) for wid in ids]
        nodes = [n for n in nodes if n is not None and n.get("type") != "panel"]
        if not nodes:
            return
        self._push_undo()
        rects = {n["id"]: self._compute_abs_rect(n, panel_rects) for n in nodes}
        pad = 14.0
        min_x = min(r[0] for r in rects.values()) - pad
        min_y = min(r[1] for r in rects.values()) - pad
        max_x = max(r[0] + r[2] for r in rects.values()) + pad
        max_y = max(r[1] + r[3] for r in rects.values()) + pad
        pid = self._gen_unique_id("panel")
        panel = create_default_widget("panel", pid, x=round(min_x, 1), y=round(min_y, 1), w=round(max_x - min_x, 1), h=round(max_y - min_y, 1))
        panel["name"] = f"组合面板 ({pid})"
        self._doc["widgets"].insert(0, panel)
        new_prects = self._compute_panel_rects()
        for n in nodes:
            ax, ay, w, h = rects[n["id"]]
            n["parent"] = pid
            n["anchor"] = "top_left"
            self._apply_abs_rect_to_node(n, ax, ay, w, h, new_prects)
        self._selected_id = pid
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _on_canvas_context_menu(self, scene_pos: QPointF, global_pos: Any) -> None:
        """Figma 风格画布右键菜单：支持克隆、置顶置底、打组到面板、对齐分布、就地添加控件。"""
        hit_items = [it for it in self.scene.items(scene_pos) if isinstance(it, UIWidgetGraphicsItem)]
        if hit_items:
            top_item = hit_items[0]
            if not top_item.isSelected():
                self.scene.clearSelection()
                top_item.setSelected(True)
                self._selected_id = top_item.widget_id

        menu = QMenu(self)
        sel_ids = self._get_selected_ids()
        if sel_ids:
            menu.addAction("⧉ 快速克隆 (Ctrl+D)", self.duplicate_selected)
            menu.addAction("📋 复制 (Ctrl+C)", self.copy_selected)
            if self._clipboard_node is not None:
                menu.addAction("📌 粘贴 (Ctrl+V)", self.paste_selected)
            menu.addSeparator()
            menu.addAction("⬆ 置于顶层", lambda: self._move_selected_order(999))
            menu.addAction("↑ 上移一层", lambda: self._move_selected_order(1))
            menu.addAction("↓ 下移一层", lambda: self._move_selected_order(-1))
            menu.addAction("⬇ 置于底层", lambda: self._move_selected_order(-999))
            menu.addSeparator()
            if any((self._find_node(i) or {}).get("type") != "panel" for i in sel_ids):
                menu.addAction("📦 打组到新面板", self.group_selected_into_panel)
            menu.addAction("⭐ 存为我的预制体", self._on_save_selected_as_prefab)
            align_menu = menu.addMenu("📐 对齐与分布")
            for lbl, m in (("左对齐", "left"), ("水平居中", "hcenter"), ("右对齐", "right"), ("顶对齐", "top"), ("垂直居中", "vcenter"), ("底对齐", "bottom")):
                align_menu.addAction(lbl, lambda mode=m: self._align_selected(mode))
            align_menu.addSeparator()
            align_menu.addAction("水平等距分布", lambda: self.distribute_selected("h"))
            align_menu.addAction("垂直等距分布", lambda: self.distribute_selected("v"))
            align_menu.addAction("统一宽度", lambda: self.match_selected_size("w"))
            align_menu.addAction("统一高度", lambda: self.match_selected_size("h"))
            menu.addSeparator()
            cur = self._find_node(sel_ids[0])
            if cur is not None:
                locked = bool(cur.get("locked", False))
                menu.addAction("🔓 解锁" if locked else "🔒 锁定", lambda: self._edit_node_field(cur["id"], "locked", not locked))
            menu.addAction("🗑 删除 (Delete)", self.delete_selected)
        else:
            if self._clipboard_node is not None:
                menu.addAction("📌 粘贴 (Ctrl+V)", self.paste_selected)
            add_menu = menu.addMenu("➕ 在此处添加基础控件")
            for wt, meta in WIDGET_TYPE_META.items():
                add_menu.addAction(
                    f"{meta['icon']} {meta['label']}",
                    lambda wtype=wt: self._add_widget_at(wtype, scene_pos.x(), scene_pos.y()),
                )
            menu.addSeparator()
            menu.addAction("🔍 适配画布", self.canvas_view.fit_canvas)
        menu.exec(global_pos)

    def _add_widget_at(self, wtype: str, sx: float, sy: float) -> None:
        self._push_undo()
        wid = self._gen_unique_id(wtype)
        dw, dh = WIDGET_TYPE_META[wtype]["default_size"]
        node = create_default_widget(wtype, wid, x=round(sx - dw / 2.0, 1), y=round(sy - dh / 2.0, 1))
        self._doc["widgets"].append(node)
        self._selected_id = wid
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _on_scene_selection_changed(self) -> None:
        if self._rebuilding_ui:
            return
        items = [it for it in self.scene.selectedItems() if isinstance(it, UIWidgetGraphicsItem)]
        self._selected_id = items[0].widget_id if items else ""
        self._rebuilding_ui = True
        try:
            if self._selected_id:
                self._select_tree_item_by_id(self._selected_id)
            else:
                self.tree.clearSelection()
            self._rebuild_inspector()
        finally:
            self._rebuilding_ui = False

    def _on_tree_selection_changed(self) -> None:
        if self._rebuilding_ui:
            return
        cur = self.tree.currentItem()
        wid = str(cur.data(0, Qt.ItemDataRole.UserRole) or "") if cur is not None else ""
        self._selected_id = wid
        self._rebuilding_ui = True
        try:
            self.scene.clearSelection()
            if wid in self._items_by_id:
                self._items_by_id[wid].setSelected(True)
            self._rebuild_inspector()
        finally:
            self._rebuilding_ui = False

    # ── 右侧属性检查器 ────────────────────────────────────────────────────

    def _clear_layout(self, lay) -> None:
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _rebuild_inspector(self) -> None:
        self._clear_layout(self.insp_layout)
        node = self._find_node(self._selected_id)
        if node is None:
            # 未选中控件时显示文档级属性
            hdr = QLabel("📋 画布文档属性")
            hdr.setStyleSheet("font-weight: 700;")
            self.insp_layout.addWidget(hdr)
            form = QFormLayout()
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
            id_e = QLineEdit(str(self._doc.get("id") or ""))
            id_e.setMinimumWidth(0)
            id_e.editingFinished.connect(lambda: self._set_doc_field("id", re.sub(r"[^a-zA-Z0-9_\-]", "_", id_e.text().strip()) or "custom_ui"))
            name_e = QLineEdit(str(self._doc.get("name") or ""))
            name_e.setMinimumWidth(0)
            name_e.editingFinished.connect(lambda: self._set_doc_field("name", name_e.text().strip()))
            desc_e = QLineEdit(str(self._doc.get("description") or ""))
            desc_e.setMinimumWidth(0)
            desc_e.editingFinished.connect(lambda: self._set_doc_field("description", desc_e.text().strip()))
            form.addRow("布局标识:", id_e)
            form.addRow("名称:", name_e)
            form.addRow("说明:", desc_e)
            self.insp_layout.addLayout(form)
            tip = QLabel("点击画布中的控件或左侧大纲即可编辑其坐标、锚点、颜色、贴图与事件绑定。")
            tip.setObjectName("Muted")
            tip.setWordWrap(True)
            tip.setStyleSheet("font-size: 12px;")
            self.insp_layout.addWidget(tip)
            self.insp_layout.addStretch(1)
            return

        wtype = node["type"]
        meta = WIDGET_TYPE_META.get(wtype, {"icon": "•", "label": wtype})
        hdr = QLabel(f"{meta['icon']} {meta['label']}  [{node['id']}]")
        hdr.setStyleSheet("font-weight: 700; font-size: 13px;")
        self.insp_layout.addWidget(hdr)

        def _mk_form() -> QFormLayout:
            f = QFormLayout()
            f.setSpacing(5)
            f.setContentsMargins(0, 0, 0, 0)
            f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
            return f

        def _fit_w(w: QWidget) -> QWidget:
            w.setMinimumWidth(0)
            w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            return w

        form = _mk_form()

        # 基础属性
        name_e = _fit_w(QLineEdit(str(node.get("name") or "")))
        name_e.editingFinished.connect(lambda: self._edit_node_field(node["id"], "name", name_e.text()))
        form.addRow("名称:", name_e)

        if wtype != "panel":
            parent_cb = _fit_w(QComboBox())
            parent_cb.addItem("(顶层画布)", "")
            for w in self._doc.get("widgets", []):
                if w["type"] == "panel":
                    parent_cb.addItem(f"面板: {w.get('name') or w['id']}", w["id"])
            cur_pid = str(node.get("parent") or "")
            pidx = parent_cb.findData(cur_pid)
            parent_cb.setCurrentIndex(max(0, pidx))
            parent_cb.currentIndexChanged.connect(lambda _i: self._reparent_node(node["id"], str(parent_cb.currentData() or "")))
            form.addRow("面板:", parent_cb)

        vis_row = QHBoxLayout()
        chk_vis = QCheckBox("可见")
        chk_vis.setChecked(bool(node.get("visible", True)))
        chk_vis.toggled.connect(lambda on: self._edit_node_field(node["id"], "visible", on))
        chk_lock = QCheckBox("锁定")
        chk_lock.setChecked(bool(node.get("locked", False)))
        chk_lock.toggled.connect(lambda on: self._edit_node_field(node["id"], "locked", on))
        vis_row.addWidget(chk_vis)
        vis_row.addWidget(chk_lock)
        vis_row.addStretch(1)
        form.addRow("状态:", vis_row)

        # 9 锚点与坐标
        anchor_cb = _fit_w(QComboBox())
        for a in ANCHOR_PRESETS:
            anchor_cb.addItem(ANCHOR_LABELS[a], a)
        anchor_cb.setCurrentIndex(max(0, anchor_cb.findData(node.get("anchor", "top_left"))))
        anchor_cb.currentIndexChanged.connect(lambda _i: self._change_node_anchor(node["id"], str(anchor_cb.currentData() or "top_left")))
        form.addRow("锚点:", anchor_cb)

        xy_grid = QGridLayout()
        xy_grid.setSpacing(3)
        for col_i, (fld, lbl) in enumerate((("x", "X"), ("y", "Y"), ("w", "宽"), ("h", "高"))):
            sp = QDoubleSpinBox()
            sp.setMinimumWidth(0)
            sp.setDecimals(0)
            sp.setRange(-2000.0 if fld in ("x", "y") else 8.0, 4000.0)
            sp.setSingleStep(4.0)
            sp.setValue(float(node.get(fld, 0.0)))
            sp.valueChanged.connect(lambda val, f=fld: self._edit_node_field(node["id"], f, round(val, 1), rebuild_inspector=False))
            xy_grid.addWidget(QLabel(lbl), col_i // 2, (col_i % 2) * 2)
            xy_grid.addWidget(sp, col_i // 2, (col_i % 2) * 2 + 1)
        form.addRow("几何:", xy_grid)

        self.insp_layout.addLayout(form)

        # 控件专属属性（即时生效 + 快捷色块 + 零裁切）
        p_hdr = QLabel("🎨 样式与内容（打字即时预览）")
        p_hdr.setStyleSheet("font-weight: 700; padding-top: 4px;")
        self.insp_layout.addWidget(p_hdr)

        pform = _mk_form()
        props = node.get("props") or {}

        def _add_str_prop(label: str, key: str, *, multiline: bool = False) -> None:
            if multiline:
                te = QPlainTextEdit(str(props.get(key, "")))
                te.setMinimumWidth(0)
                te.setFixedHeight(60)
                te.textChanged.connect(lambda: self._edit_node_prop(node["id"], key, te.toPlainText(), record_undo=False))
                pform.addRow(label, te)
            else:
                le = _fit_w(QLineEdit(str(props.get(key, ""))))
                le.textChanged.connect(lambda txt: self._edit_node_prop(node["id"], key, txt, record_undo=False))
                pform.addRow(label, le)

        _QUICK_SWATCHES = ("#FFE066", "#F2EAD9", "#FF5555", "#28AA55", "#38BDF8", "#C084FC", "#FF9922", "#111318")

        def _add_color_prop(label: str, key: str, default_hex: str = "#FFFFFF") -> None:
            wrap = QVBoxLayout()
            wrap.setSpacing(3)
            row = QHBoxLayout()
            row.setSpacing(4)
            val = str(props.get(key) or default_hex)
            le = _fit_w(QLineEdit(val))
            btn = QPushButton()
            btn.setFixedSize(24, 22)
            btn.setToolTip("打开完整调色板")
            btn.setStyleSheet(f"background: {_parse_qcolor(val, default_hex).name()}; border: 1px solid #64748B; border-radius: 4px;")

            def _apply_hex(hx: str) -> None:
                btn.setStyleSheet(f"background: {_parse_qcolor(hx, default_hex).name()}; border: 1px solid #64748B; border-radius: 4px;")
                self._edit_node_prop(node["id"], key, hx)

            def _pick() -> None:
                c = QColorDialog.getColor(_parse_qcolor(le.text(), default_hex), self, f"选择{label}")
                if c.isValid():
                    hx = c.name().upper()
                    le.setText(hx)
                    _apply_hex(hx)

            btn.clicked.connect(_pick)
            le.editingFinished.connect(lambda: _apply_hex(le.text().strip()))
            row.addWidget(le, 1)
            row.addWidget(btn)
            wrap.addLayout(row)

            # 一键 8 色快捷色块条
            sw_row = QHBoxLayout()
            sw_row.setSpacing(3)
            for sw in _QUICK_SWATCHES:
                sb = QPushButton()
                sb.setFixedSize(16, 14)
                sb.setToolTip(f"一键套用 {sw}")
                sb.setStyleSheet(f"QPushButton {{ background: {sw}; border: 1px solid #64748B; border-radius: 3px; }}")
                sb.clicked.connect(lambda _c=False, hx=sw: (le.setText(hx), _apply_hex(hx)))
                sw_row.addWidget(sb)
            sw_row.addStretch(1)
            wrap.addLayout(sw_row)
            pform.addRow(label, wrap)

        def _add_image_prop(label: str, key: str) -> None:
            row = QHBoxLayout()
            row.setSpacing(4)
            le = _fit_w(QLineEdit(str(props.get(key, ""))))
            le.setPlaceholderText("assets/... 或 MPQ 路径")
            btn = QPushButton("选图")
            btn.setFixedWidth(44)

            def _browse() -> None:
                proj_root = Path(self._cfg.project_path) if (self._cfg and self._cfg.project_path) else None
                dlg = _ImagePickerDialog(self._tex_cache, proj_root, le.text().strip(), self)
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                chosen = dlg.selected_path()
                if not chosen:
                    return
                le.setText(chosen)
                self._edit_node_prop(node["id"], key, chosen)

            btn.clicked.connect(_browse)
            le.editingFinished.connect(lambda: self._edit_node_prop(node["id"], key, le.text().strip()))
            row.addWidget(le, 1)
            row.addWidget(btn)
            pform.addRow(label, row)

        if wtype in ("icon_slot", "model3d", "image", "button"):
            btn_from_obj = QPushButton("🧩 从本项目物编一键填充（名称 / 图标 / 模型 / 说明）")
            btn_from_obj.setStyleSheet("QPushButton { background: rgba(99, 102, 241, 0.24); border: 1px solid rgba(129, 140, 248, 0.65); font-weight: 600; padding: 5px 6px; border-radius: 6px; }")
            btn_from_obj.clicked.connect(lambda: self._on_fill_from_object_editor(node["id"]))
            self.insp_layout.addWidget(btn_from_obj)

        if wtype == "panel":
            _add_str_prop("标题:", "title")
            mode_cb = _fit_w(QComboBox())
            mode_cb.addItem("自由定位（所见即所得）", "free")
            mode_cb.addItem("流式自动排布", "flow")
            mode_cb.setCurrentIndex(0 if props.get("layout_mode", "free") == "free" else 1)
            mode_cb.currentIndexChanged.connect(lambda _i: self._edit_node_prop(node["id"], "layout_mode", str(mode_cb.currentData())))
            pform.addRow("排版:", mode_cb)

            anim_cb = _fit_w(QComboBox())
            for ak, albl in (("", "无动效"), ("pop", "弹入"), ("slide_up", "上滑"), ("fade", "淡入")):
                anim_cb.addItem(albl, ak)
            anim_cb.setCurrentIndex(max(0, anim_cb.findData(str(props.get("anim") or ""))))
            anim_cb.currentIndexChanged.connect(lambda _i: self._edit_node_prop(node["id"], "anim", str(anim_cb.currentData() or "")))
            pform.addRow("进场动效:", anim_cb)

            sp_alpha = QDoubleSpinBox()
            sp_alpha.setMinimumWidth(0)
            sp_alpha.setRange(0.0, 1.0)
            sp_alpha.setSingleStep(0.05)
            sp_alpha.setValue(float(props.get("bg_alpha", 0.90)))
            sp_alpha.valueChanged.connect(lambda v: self._edit_node_prop(node["id"], "bg_alpha", round(v, 2)))
            pform.addRow("透明度:", sp_alpha)

            sp_pulse = QDoubleSpinBox()
            sp_pulse.setMinimumWidth(0)
            sp_pulse.setRange(0.0, 6.0)
            sp_pulse.setSingleStep(0.2)
            sp_pulse.setValue(float(props.get("pulse_speed", 0.0) or 0.0))
            sp_pulse.setToolTip("> 0 时开启边框脉冲呼吸动效（如首领/低血量预警 2.2）")
            sp_pulse.valueChanged.connect(lambda v: self._edit_node_prop(node["id"], "pulse_speed", round(v, 2)))
            pform.addRow("脉冲频率:", sp_pulse)

            _add_color_prop("背景色:", "bg_color", "#111318")
            _add_color_prop("边框色:", "border_color", "#D9A844")
            _add_color_prop("主题色:", "accent_color", "#D9A844")
            _add_color_prop("发光边:", "glow_border", "#00000000")
            _add_image_prop("背景图:", "bg_texture")

            for flag_k, flag_lbl in (
                ("no_titlebar", "隐藏标题栏"),
                ("no_inputs", "鼠标穿透（不挡点击）"),
                ("modal_dim", "模态全屏压暗"),
            ):
                cb = QCheckBox(flag_lbl)
                cb.setChecked(bool(props.get(flag_k, False)))
                cb.toggled.connect(lambda on, fk=flag_k: self._edit_node_prop(node["id"], fk, on))
                pform.addRow("", cb)

        elif wtype == "header_banner":
            _add_str_prop("左侧标题:", "left")
            _add_str_prop("右侧副标:", "right")
            _add_color_prop("主题条色:", "accent", "#D9A844")

        elif wtype == "text":
            _add_str_prop("内容:", "text", multiline=True)
            _add_color_prop("颜色:", "color", "#F2EAD9")
            sp_fs = QSpinBox()
            sp_fs.setMinimumWidth(0)
            sp_fs.setRange(10, 48)
            sp_fs.setValue(int(props.get("font_size", 17)))
            sp_fs.valueChanged.connect(lambda v: self._edit_node_prop(node["id"], "font_size", int(v)))
            pform.addRow("字号:", sp_fs)
            cb_wrap = QCheckBox("自动换行")
            cb_wrap.setChecked(bool(props.get("wrap", True)))
            cb_wrap.toggled.connect(lambda on: self._edit_node_prop(node["id"], "wrap", on))
            pform.addRow("", cb_wrap)

        elif wtype == "button":
            _add_str_prop("按钮文字:", "label")
            _add_color_prop("按钮底色:", "color", "#38527A")
            _add_color_prop("文字颜色:", "text_color", "#FFF6E0")

        elif wtype == "progress":
            sp_val = QDoubleSpinBox()
            sp_val.setRange(0.0, 1.0)
            sp_val.setSingleStep(0.05)
            sp_val.setValue(float(props.get("value", 0.75)))
            sp_val.valueChanged.connect(lambda v: self._edit_node_prop(node["id"], "value", round(v, 3)))
            pform.addRow("预览进度:", sp_val)
            _add_str_prop("覆盖文字:", "overlay")
            _add_color_prop("填充颜色:", "color", "#28AA55")
            _add_color_prop("残影颜色:", "trail_color", "#FFFFFFCC")

        elif wtype == "icon_slot":
            _add_image_prop("图标路径:", "path")
            _add_color_prop("品质边框:", "border_color", "#D9A844")
            _add_str_prop("右下角标:", "corner_text")

        elif wtype == "image":
            _add_image_prop("图片路径:", "path")
            sp_a = QDoubleSpinBox()
            sp_a.setRange(0.0, 1.0)
            sp_a.setSingleStep(0.05)
            sp_a.setValue(float(props.get("alpha", 1.0)))
            sp_a.valueChanged.connect(lambda v: self._edit_node_prop(node["id"], "alpha", round(v, 2)))
            pform.addRow("透明度:", sp_a)
            _add_color_prop("可选边框:", "border_color", "#00000000")

        elif wtype == "model3d":
            preset_cb = QComboBox()
            preset_cb.addItem("-- 一键套用经典英雄模型 --", None)
            for lbl, mpath, ppath, ficon in COMMON_MODEL3D_PRESETS:
                preset_cb.addItem(lbl, (mpath, ppath, ficon))

            def _apply_m3d_preset(_i: int) -> None:
                val = preset_cb.currentData()
                if not val:
                    return
                mpath, ppath, ficon = val
                self._push_undo()
                pr = node.setdefault("props", {})
                pr["path"] = mpath
                pr["portrait_path"] = ppath
                pr["fallback_icon"] = ficon
                self._set_dirty(True)
                self._rebuild_scene_and_tree()
                self._schedule_live_push()

            preset_cb.currentIndexChanged.connect(_apply_m3d_preset)
            pform.addRow("英雄预设:", preset_cb)

            # MDX 模型路径（支持文件浏览）
            for lbl_m, key_m in (("主模型:", "path"), ("头像模型:", "portrait_path")):
                mrow = QHBoxLayout()
                mle = _fit_w(QLineEdit(str(props.get(key_m, ""))))
                mle.setPlaceholderText("模型路径（如 units\\...\\Hero.mdx）")
                mbtn = QPushButton("选模型")
                mbtn.setFixedWidth(52)

                def _browse_mdx(_c=False, le=mle, k=key_m) -> None:
                    start_dir = str((Path(self._cfg.project_path) / "assets")) if (self._cfg and self._cfg.project_path) else ""
                    fp, _ = QFileDialog.getOpenFileName(self, "选择 MDX/MDL 模型", start_dir, "魔兽模型 (*.mdx *.mdl);;全部 (*.*)")
                    if not fp:
                        return
                    chosen = fp
                    if self._cfg and self._cfg.project_path:
                        try:
                            rel = Path(fp).resolve().relative_to(Path(self._cfg.project_path).resolve())
                            chosen = str(rel).replace("\\", "/")
                        except Exception:
                            pass
                    le.setText(chosen)
                    self._edit_node_prop(node["id"], k, chosen)

                mbtn.clicked.connect(_browse_mdx)
                mle.editingFinished.connect(lambda le=mle, k=key_m: self._edit_node_prop(node["id"], k, le.text().strip()))
                mrow.addWidget(mle, 1)
                mrow.addWidget(mbtn)
                pform.addRow(lbl_m, mrow)

            _add_image_prop("回退图标:", "fallback_icon")

            tc_cb = QComboBox()
            team_names = ["0 红色", "1 蓝色", "2 青色", "3 紫色", "4 黄色", "5 橙色", "6 绿色", "7 粉色", "8 灰色", "9 浅蓝", "10 深绿", "11 棕色"]
            for ti, tlbl in enumerate(team_names):
                tc_cb.addItem(tlbl, ti)
            tc_cb.setCurrentIndex(max(0, min(11, int(props.get("team_color", 0) or 0))))
            tc_cb.currentIndexChanged.connect(lambda _i: self._edit_node_prop(node["id"], "team_color", int(tc_cb.currentData() or 0)))
            pform.addRow("队伍染色:", tc_cb)
            _add_color_prop("视口边框:", "border_color", "#D9A844")

        elif wtype == "stat_row":
            _add_str_prop("左侧文字:", "left")
            _add_color_prop("左侧颜色:", "left_color", "#FFCC44")
            _add_str_prop("右侧文字:", "right")
            _add_color_prop("右侧颜色:", "right_color", "#E6ECF5")

        elif wtype == "separator":
            _add_color_prop("线条颜色:", "color", "#9E824888")

        elif wtype == "sparkline":
            _add_str_prop("覆盖标题:", "overlay")
            _add_color_prop("曲线颜色:", "color", "#66EE99")

        elif wtype == "button_row":
            btns = props.get("buttons") or []
            lines_txt = "\n".join(
                f"{b.get('label', '')} | {b.get('action', '')} | {b.get('color', '#38527A')}"
                for b in btns if isinstance(b, dict)
            )
            te = QPlainTextEdit(lines_txt)
            te.setMinimumWidth(0)
            te.setFixedHeight(86)
            te.setPlaceholderText("每行一个按钮：文字 | 事件名 | #颜色")

            def _apply_brow() -> None:
                parsed = []
                for idx, ln in enumerate(te.toPlainText().splitlines()):
                    ln = ln.strip()
                    if not ln:
                        continue
                    parts = [p.strip() for p in ln.split("|")]
                    lbl = parts[0] if len(parts) > 0 and parts[0] else f"按钮{idx + 1}"
                    act = parts[1] if len(parts) > 1 and parts[1] else f"{node['id']}:b{idx}"
                    col = parts[2] if len(parts) > 2 and parts[2] else "#38527A"
                    parsed.append({"id": f"{node['id']}_b{idx}", "label": lbl, "action": act, "color": col})
                self._edit_node_prop(node["id"], "buttons", parsed, record_undo=False)

            te.textChanged.connect(_apply_brow)
            pform.addRow("按钮列表:", te)

        elif wtype == "tabs":
            sp_act = QSpinBox()
            sp_act.setMinimumWidth(0)
            sp_act.setRange(0, 20)
            sp_act.setValue(int(props.get("active_index", 0) or 0))
            sp_act.valueChanged.connect(lambda v: self._edit_node_prop(node["id"], "active_index", int(v)))
            pform.addRow("激活索引:", sp_act)

            items = props.get("items") or []
            t_txt = "\n".join(
                f"{it.get('label', '')} | {it.get('action', '')} | {int(it.get('w', 110))}"
                for it in items if isinstance(it, dict)
            )
            te = QPlainTextEdit(t_txt)
            te.setMinimumWidth(0)
            te.setFixedHeight(80)
            te.setPlaceholderText("每行一个页签：标题 | 事件名 | 宽度")

            def _apply_tabs() -> None:
                parsed = []
                for idx, ln in enumerate(te.toPlainText().splitlines()):
                    ln = ln.strip()
                    if not ln:
                        continue
                    parts = [p.strip() for p in ln.split("|")]
                    lbl = parts[0] if parts else f"页签{idx + 1}"
                    act = parts[1] if len(parts) > 1 and parts[1] else f"{node['id']}:tab:{idx}"
                    try:
                        tw = float(parts[2]) if len(parts) > 2 and parts[2] else 110.0
                    except ValueError:
                        tw = 110.0
                    parsed.append({"id": f"{node['id']}_t{idx}", "label": lbl, "action": act, "w": tw})
                self._edit_node_prop(node["id"], "items", parsed, record_undo=False)

            te.textChanged.connect(_apply_tabs)
            pform.addRow("页签列表:", te)

        elif wtype == "grid":
            sp_cols = QSpinBox()
            sp_cols.setMinimumWidth(0)
            sp_cols.setRange(1, 8)
            sp_cols.setValue(int(props.get("cols", 3) or 3))
            sp_cols.valueChanged.connect(lambda v: self._edit_node_prop(node["id"], "cols", int(v)))
            pform.addRow("列数:", sp_cols)

            sp_ch = QSpinBox()
            sp_ch.setMinimumWidth(0)
            sp_ch.setRange(48, 360)
            sp_ch.setValue(int(props.get("card_h", 116) or 116))
            sp_ch.valueChanged.connect(lambda v: self._edit_node_prop(node["id"], "card_h", int(v)))
            pform.addRow("卡片高度:", sp_ch)

            cards = props.get("cards") or []
            c_txt = "\n".join(
                f"{c.get('title', '')} | {c.get('desc', '')} | {c.get('btn_label', '选择')} | {c.get('action', '')}"
                for c in cards if isinstance(c, dict)
            )
            te = QPlainTextEdit(c_txt)
            te.setMinimumWidth(0)
            te.setFixedHeight(90)
            te.setPlaceholderText("每行一卡：标题 | 说明 | 按钮字 | 事件名")

            def _apply_grid() -> None:
                parsed = []
                for idx, ln in enumerate(te.toPlainText().splitlines()):
                    ln = ln.strip()
                    if not ln:
                        continue
                    parts = [p.strip() for p in ln.split("|")]
                    parsed.append({
                        "id": f"{node['id']}_c{idx}",
                        "title": parts[0] if len(parts) > 0 else f"条目 {idx + 1}",
                        "subtitle": "",
                        "desc": parts[1] if len(parts) > 1 else "",
                        "btn_label": parts[2] if len(parts) > 2 and parts[2] else "选择",
                        "action": parts[3] if len(parts) > 3 and parts[3] else f"{node['id']}:pick:{idx}",
                        "accent_color": "#D9A844",
                    })
                self._edit_node_prop(node["id"], "cards", parsed, record_undo=False)

            te.textChanged.connect(_apply_grid)
            pform.addRow("示例卡片:", te)

        elif wtype == "minimap":
            _add_image_prop("底图路径:", "path")
            _add_color_prop("边框颜色:", "border_color", "#D9A844")

        self.insp_layout.addLayout(pform)

        # 精简直观的事件与数据绑定（纯展示控件隐藏无关点击事件区）
        b_hdr = QLabel("🔗 事件与动态数据")
        b_hdr.setStyleSheet("font-weight: 700; padding-top: 4px;")
        self.insp_layout.addWidget(b_hdr)

        bform = _mk_form()

        if wtype in ("button", "icon_slot", "model3d", "image"):
            cur_amode = str(node.get("action_mode") or ("callback" if node.get("action") else "none"))
            mode_cb = _fit_w(QComboBox())
            for mk, mlbl in ACTION_MODES.items():
                mode_cb.addItem(mlbl, mk)
            mode_cb.setCurrentIndex(max(0, mode_cb.findData(cur_amode)))
            mode_cb.currentIndexChanged.connect(lambda _i: self._edit_node_field(node["id"], "action_mode", str(mode_cb.currentData() or "none"), rebuild_inspector=True))
            bform.addRow("点击:", mode_cb)

            # 通用内置动作 + 带 15s 缓存的项目事件扫描（切换控件零磁盘 I/O）
            proj_root = Path(self._cfg.project_path) if (self._cfg and self._cfg.project_path) else None
            proj_events = self._get_cached_project_events(proj_root)
            act_preset_cb = _fit_w(QComboBox())
            act_preset_cb.addItem("-- 选择内置动作或项目事件 --", None)
            for plbl, pmode, pact in COMMON_ACTION_PRESETS:
                act_preset_cb.addItem(f"[内置] {plbl}", (pmode, pact))
            for pev, pm in proj_events:
                act_preset_cb.addItem(f"[项目] {pev}", (pm, pev))

            def _apply_act_preset(_i: int) -> None:
                val = act_preset_cb.currentData()
                if not val:
                    return
                pmode, pact = val
                self._push_undo()
                node["action_mode"] = pmode
                if pact:
                    node["action"] = pact
                self._set_dirty(True)
                self._rebuild_scene_and_tree()
                self._schedule_live_push()

            act_preset_cb.currentIndexChanged.connect(_apply_act_preset)
            bform.addRow("快选:", act_preset_cb)

            if cur_amode == "toggle_panel":
                tgt_cb = _fit_w(QComboBox())
                for w in self._doc.get("widgets", []):
                    if w["type"] == "panel":
                        tgt_cb.addItem(f"{w.get('name') or w['id']} ({w['id']})", w["id"])
                tidx = tgt_cb.findData(str(node.get("action") or ""))
                if tidx >= 0:
                    tgt_cb.setCurrentIndex(tidx)
                tgt_cb.currentIndexChanged.connect(lambda _i: self._edit_node_field(node["id"], "action", str(tgt_cb.currentData() or ""), rebuild_inspector=False))
                bform.addRow("面板:", tgt_cb)
            elif cur_amode not in ("none", "close_self"):
                act_e = _fit_w(QLineEdit(str(node.get("action") or "")))
                act_e.setPlaceholderText("自定义事件名，如 ui:confirm")
                act_e.editingFinished.connect(lambda: self._edit_node_field(node["id"], "action", act_e.text().strip(), rebuild_inspector=False))
                bform.addRow("事件:", act_e)

            if cur_amode == "sync":
                pay_e = _fit_w(QLineEdit(str(node.get("action_payload") or "")))
                pay_e.setPlaceholderText('可选 JSON 参数，如 {"id": 1}')
                pay_e.editingFinished.connect(lambda: self._edit_node_field(node["id"], "action_payload", pay_e.text().strip(), rebuild_inspector=False))
                bform.addRow("参数:", pay_e)

        # 数据键（可下拉选择常用通用键，也可自由输入）
        bind_cb = _fit_w(QComboBox())
        bind_cb.setEditable(True)
        bind_cb.addItem("", "")
        for dk, dlbl in COMMON_DATA_KEYS:
            bind_cb.addItem(f"{dk} — {dlbl}", dk)
        bind_cb.setCurrentText(str(node.get("bind_key") or ""))

        def _commit_bind() -> None:
            raw = bind_cb.currentText().split("—", 1)[0].strip()
            self._edit_node_field(node["id"], "bind_key", raw, rebuild_inspector=False)
            self._rebuild_mock_data_tab()

        bind_cb.activated.connect(lambda _i: _commit_bind())
        if bind_cb.lineEdit() is not None:
            bind_cb.lineEdit().editingFinished.connect(_commit_bind)
        bform.addRow("数据:", bind_cb)

        # 显隐键（可下拉选择常用布尔键，也可自由输入）
        vis_cb = _fit_w(QComboBox())
        vis_cb.setEditable(True)
        vis_cb.addItem("", "")
        for vk, vlbl in COMMON_VISIBLE_KEYS:
            vis_cb.addItem(f"{vk}  —  {vlbl}", vk)
        vis_cb.setCurrentText(str(node.get("visible_key") or ""))

        def _commit_vis() -> None:
            raw = vis_cb.currentText().split("—", 1)[0].strip()
            self._edit_node_field(node["id"], "visible_key", raw, rebuild_inspector=False)
            self._rebuild_mock_data_tab()

        vis_cb.activated.connect(lambda _i: _commit_vis())
        if vis_cb.lineEdit() is not None:
            vis_cb.lineEdit().editingFinished.connect(_commit_vis)
        bform.addRow("显隐键:", vis_cb)

        tip_e = QLineEdit(str(node.get("tooltip") or ""))
        tip_e.setPlaceholderText("鼠标悬停提示文字（支持 {{变量}}）")
        tip_e.editingFinished.connect(lambda: self._edit_node_field(node["id"], "tooltip", tip_e.text(), rebuild_inspector=False))
        bform.addRow("悬停提示:", tip_e)
        self.insp_layout.addLayout(bform)
        self.insp_layout.addStretch(1)

    def _set_doc_field(self, key: str, value: Any) -> None:
        if self._doc.get(key) == value:
            return
        self._push_undo()
        self._doc[key] = value
        self._set_dirty(True)
        self._update_code_and_json_preview()
        self._schedule_live_push()

    def _edit_node_field(self, wid: str, key: str, value: Any, *, rebuild_inspector: bool = True) -> None:
        node = self._find_node(wid)
        if node is None or node.get(key) == value:
            return
        self._push_undo()
        node[key] = value
        self._set_dirty(True)
        if rebuild_inspector:
            self._rebuild_scene_and_tree()
        else:
            panel_rects = self._compute_panel_rects()
            if node["type"] == "panel":
                # 面板坐标或尺寸变了，同步面板及其所有子控件
                self._rebuild_scene_and_tree()
            else:
                it = self._items_by_id.get(wid)
                if it is not None:
                    it.sync_from_node(node, self._compute_abs_rect(node, panel_rects))
                self._update_code_and_json_preview()
        self._schedule_live_push()

    def _edit_node_prop(self, wid: str, prop_key: str, value: Any, *, record_undo: bool = True) -> None:
        node = self._find_node(wid)
        if node is None:
            return
        props = node.setdefault("props", {})
        if props.get(prop_key) == value:
            return
        if record_undo:
            self._push_undo()
        props[prop_key] = value
        self._set_dirty(True)
        it = self._items_by_id.get(wid)
        if it is not None:
            it.update()
        self._schedule_code_preview()
        self._schedule_live_push()

    def _change_node_anchor(self, wid: str, new_anchor: str) -> None:
        node = self._find_node(wid)
        if node is None or node.get("anchor") == new_anchor:
            return
        self._push_undo()
        panel_rects = self._compute_panel_rects()
        ax, ay, w, h = self._compute_abs_rect(node, panel_rects)
        node["anchor"] = new_anchor
        self._apply_abs_rect_to_node(node, ax, ay, w, h, panel_rects)
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _reparent_node(self, wid: str, new_parent_id: str) -> None:
        node = self._find_node(wid)
        if node is None or node.get("parent") == new_parent_id:
            return
        self._push_undo()
        panel_rects = self._compute_panel_rects()
        ax, ay, w, h = self._compute_abs_rect(node, panel_rects)
        node["parent"] = new_parent_id
        self._apply_abs_rect_to_node(node, ax, ay, w, h, panel_rects)
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    # ── 画布拖图自动归档并生成图片控件 ────────────────────────────────────

    def _on_canvas_image_dropped(self, file_path: str, scene_x: float, scene_y: float) -> None:
        src = Path(file_path)
        if not src.is_file():
            return
        proj_root = Path(self._cfg.project_path) if (self._cfg and self._cfg.project_path) else None
        rel_path = import_image_to_project_assets(src, proj_root)
        self._tex_cache._cache.pop(rel_path, None)

        # 读取图片自然尺寸（大图按比例缩放到 <= 480px，避免直接铺满整个 1920×1080）
        iw, ih = 240.0, 160.0
        try:
            with Image.open(src) as im:
                w0, h0 = im.size
                if w0 > 0 and h0 > 0:
                    scale = min(1.0, 480.0 / max(w0, h0))
                    iw = max(32.0, round(w0 * scale, 1))
                    ih = max(32.0, round(h0 * scale, 1))
        except Exception:
            pass

        # 若落点在某个面板内部，自动归属该面板
        panel_rects = self._compute_panel_rects()
        target_panel = ""
        for pid, (px, py, pw, ph) in panel_rects.items():
            if px <= scene_x <= px + pw and py <= scene_y <= py + ph:
                target_panel = pid
                break

        self._push_undo()
        wid = self._gen_unique_id("image")
        ax = round(scene_x - iw / 2.0, 1)
        ay = round(scene_y - ih / 2.0, 1)
        if target_panel:
            px, py, _pw, _ph = panel_rects[target_panel]
            node = create_default_widget("image", wid, x=round(ax - px, 1), y=round(ay - py, 1), w=iw, h=ih, parent_id=target_panel)
        else:
            node = create_default_widget("image", wid, x=ax, y=ay, w=iw, h=ih)
        node["name"] = f"图片 ({src.stem})"
        node["props"]["path"] = rel_path
        self._doc["widgets"].append(node)
        self._selected_id = wid
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self.status_hint_lbl.setText(f"已导入并放置图片: {rel_path}")
        self._schedule_live_push()

    # ── 物编一键填充、一键换肤、自定义预制体库、View 类生成 ────────────────

    def _get_user_prefab_dir(self) -> Path:
        # 优先存放在小助手全局 saver/ui_prefabs/ 以便跨项目复用
        import sys as _sys

        if getattr(_sys, "frozen", False):
            return Path(_sys.executable).resolve().parent / "saver" / "ui_prefabs"
        studio_root = Path(__file__).resolve().parent.parent.parent
        return studio_root / "saver" / "ui_prefabs"

    def _rebuild_prefab_tab(self) -> None:
        self._clear_layout(self.prefab_vbox)

        lbl_sys = QLabel("内置游戏预制件")
        lbl_sys.setObjectName("Muted")
        lbl_sys.setStyleSheet("font-weight: 700; font-size: 11px; border: none; background: transparent;")
        self.prefab_vbox.addWidget(lbl_sys)

        pf_grid = QGridLayout()
        pf_grid.setSpacing(4)
        for idx, (pkey, pmeta) in enumerate(PREFAB_META.items()):
            btn = QPushButton(f"{pmeta['icon']} {pmeta['label']}")
            btn.setToolTip(pmeta["desc"])
            btn.setStyleSheet("QPushButton { text-align: left; padding: 4px 5px; font-size: 11px; }")
            btn.clicked.connect(lambda _c=False, pk=pkey: self._add_prefab(pk))
            pf_grid.addWidget(btn, idx // 2, idx % 2)
        self.prefab_vbox.addLayout(pf_grid)

        user_prefabs = load_user_prefabs(self._get_user_prefab_dir())
        lbl_mine = QLabel(f"⭐ 我的预制体 ({len(user_prefabs)})")
        lbl_mine.setStyleSheet("font-weight: 700; font-size: 11px; color: #F59E0B; padding-top: 4px; border: none; background: transparent;")
        self.prefab_vbox.addWidget(lbl_mine)

        if not user_prefabs:
            hint = QLabel("右键画布控件选「存为我的预制体」即可跨项目复用。")
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            hint.setStyleSheet("font-size: 10px; border: none; background: transparent;")
            self.prefab_vbox.addWidget(hint)
        else:
            ugrid = QGridLayout()
            ugrid.setSpacing(4)
            for idx, (ukey, uinfo) in enumerate(user_prefabs.items()):
                ub = QPushButton(f"⭐ {uinfo['label']}")
                ub.setToolTip("左键插入到画布 · 右键删除此预制体")
                ub.setStyleSheet("QPushButton { text-align: left; padding: 4px 5px; font-size: 11px; background: rgba(245, 158, 11, 0.18); border: 1px solid rgba(245, 158, 11, 0.55); }")
                ub.clicked.connect(lambda _c=False, info=uinfo: self._add_user_prefab(info))
                ub.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                ub.customContextMenuRequested.connect(
                    lambda _pos, k=ukey, lbl=uinfo["label"]: self._on_delete_user_prefab(k, lbl)
                )
                ugrid.addWidget(ub, idx // 2, idx % 2)
            self.prefab_vbox.addLayout(ugrid)
        self.prefab_vbox.addStretch(1)

    def _on_save_selected_as_prefab(self) -> None:
        ids = self._get_selected_ids()
        if not ids:
            return
        name, ok = _cn_input_text(self, "保存为我的预制体", "输入预制体名称（跨项目通用）:")
        if not ok or not name.strip():
            return
        # 收集选中控件及其所有子控件
        keep_set = set(ids)
        changed = True
        while changed:
            changed = False
            for w in self._doc.get("widgets", []):
                if w.get("parent") in keep_set and w["id"] not in keep_set:
                    keep_set.add(w["id"])
                    changed = True
        picked = [copy.deepcopy(w) for w in self._doc.get("widgets", []) if w["id"] in keep_set]
        if not picked:
            return
        save_user_prefab(self._get_user_prefab_dir(), name.strip(), picked, self._doc.get("preview_data"))
        self._rebuild_prefab_tab()
        self.toolbox_tabs.setCurrentIndex(1)
        self.status_hint_lbl.setText(f"已保存自定义预制体: ⭐ {name.strip()}")

    def _add_user_prefab(self, prefab_info: Dict[str, Any]) -> None:
        self._push_undo()
        existing = {w.get("id", "") for w in self._doc.get("widgets", [])}
        new_nodes, sample_data = instantiate_user_prefab(prefab_info, existing, offset_x=24.0, offset_y=24.0)
        if not new_nodes:
            return
        self._doc["widgets"].extend(new_nodes)
        pdata = self._doc.setdefault("preview_data", {})
        for k, v in sample_data.items():
            pdata.setdefault(k, v)
        self._selected_id = new_nodes[0]["id"]
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _on_delete_user_prefab(self, key: str, label: str) -> None:
        if _cn_ask_yes_no(self, "删除自定义预制体", f"确定删除「{label}」吗？"):
            delete_user_prefab(self._get_user_prefab_dir(), key)
            self._rebuild_prefab_tab()

    def _on_apply_theme(self, idx: int) -> None:
        if idx <= 0:
            return
        tk = str(self.theme_cb.itemData(idx) or "")
        if not tk:
            return
        self._push_undo()
        apply_theme_to_doc(self._doc, tk)
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()
        self.status_hint_lbl.setText(f"已套用 UI 主题: {UI_THEMES[tk]['label']}")
        self.theme_cb.blockSignals(True)
        self.theme_cb.setCurrentIndex(0)
        self.theme_cb.blockSignals(False)

    def _on_fill_from_object_editor(self, wid: str) -> None:
        node = self._find_node(wid)
        if node is None:
            return
        lni_dir = getattr(self._cfg, "map_lni_dir", None) if self._cfg else None
        dlg = _ObjectPickerDialog(self._tex_cache, Path(lni_dir) if lni_dir else None, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        obj = dlg.selected_object()
        if not obj:
            return
        self._push_undo()
        wt = node["type"]
        props = node.setdefault("props", {})
        if obj.get("name"):
            node["name"] = obj["name"]
        if obj.get("tooltip"):
            node["tooltip"] = obj["tooltip"]
        if wt == "model3d":
            if obj.get("model"):
                props["path"] = obj["model"]
            if obj.get("icon"):
                props["fallback_icon"] = obj["icon"]
        elif wt in ("icon_slot", "image"):
            if obj.get("icon"):
                props["path"] = obj["icon"]
        elif wt == "button":
            if obj.get("name"):
                props["label"] = obj["name"]
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()
        self.status_hint_lbl.setText(f"已从物编填充 [{obj.get('obj_id')}] {obj.get('name')}")

    def _on_generate_view_file(self) -> None:
        if self._cfg is None or not self._cfg.project_path:
            QMessageBox.information(self, "未选择项目", "请先在「项目工作台」选择项目。")
            return
        norm = normalize_layout_doc(self._doc, default_id=str(self._doc.get("id") or "custom_ui"))
        lid = norm["id"]
        out_dir = Path(self._cfg.project_path) / "src" / "gameplay" / "ui"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{lid}_view.py"
        if out_file.is_file():
            if not _cn_ask_yes_no(self, "覆盖确认", f"{out_file.name} 已存在，是否用最新布局重新生成覆盖？"):
                return
        code = generate_python_view_code(norm)
        out_file.write_text(code, encoding="utf-8")
        self.status_hint_lbl.setText(f"已生成视图代码: src/gameplay/ui/{out_file.name}")
        QMessageBox.information(self, "生成成功", f"已生成完整视图类代码：\n{out_file}\n\n可直接导入并调用 .show()！")

    def _on_export_all_views(self) -> None:
        if self._cfg is None or not self._cfg.project_path:
            QMessageBox.information(self, "未选择项目", "请先在「项目工作台」选择项目。")
            return
        if self._dirty:
            self.save_now()
        res = export_all_views_to_project(Path(self._cfg.project_path))
        self.status_hint_lbl.setText(f"已批量生成 {res['layout_count']} 个视图类与 ui_bundle.py")
        QMessageBox.information(
            self,
            "批量生成完成",
            f"已将本项目全部 {res['layout_count']} 套界面生成至 src/gameplay/ui/：\n"
            + "\n".join(res["files"][:12])
            + "\n\n在代码中直接 `from gameplay.ui.ui_bundle import UIBundleManager` 即可一键管理全部界面！",
        )

    def _on_export_ui_bundle(self) -> None:
        if self._cfg is None or not self._cfg.project_path:
            QMessageBox.information(self, "未选择项目", "请先在「项目工作台」选择项目。")
            return
        if self._dirty:
            self.save_now()
        proj = Path(self._cfg.project_path)
        default_name = f"{proj.name}_ui_bundle.w3ui.zip"
        fp, _ = QFileDialog.getSaveFileName(
            self,
            "导出整套界面包",
            str(proj / default_name),
            "War3Py 界面包 (*.w3ui.zip);;ZIP 压缩包 (*.zip)",
        )
        if not fp:
            return
        res = export_ui_bundle_zip(proj, Path(fp), include_views=True)
        self.status_hint_lbl.setText(f"已导出整套 UI 包: {res['layout_count']} 布局, {res['asset_count']} 素材")
        QMessageBox.information(
            self,
            "导出整套界面包成功",
            f"导出文件：{res['zip_path']}\n\n"
            f"- 界面布局 (.ui.json)：{res['layout_count']} 套\n"
            f"- 关联贴图/模型素材：{res['asset_count']} 个\n"
            f"- 自动生成视图代码：{res['view_count']} 个（含 ui_bundle.py 总控）",
        )

    def _on_import_ui_bundle(self) -> None:
        if self._cfg is None or not self._cfg.project_path:
            QMessageBox.information(self, "未选择项目", "请先在「项目工作台」选择项目。")
            return
        fp, _ = QFileDialog.getOpenFileName(
            self,
            "导入整套界面包",
            str(self._cfg.project_path),
            "War3Py 界面包 (*.w3ui.zip *.zip);;全部文件 (*.*)",
        )
        if not fp:
            return
        res = import_ui_bundle_zip(Path(self._cfg.project_path), Path(fp), import_views=True)
        self._tex_cache._cache.clear()
        self._refresh_file_list(select_first=True)
        self.status_hint_lbl.setText(f"已导入 UI 包: {res['layout_count']} 布局, {res['asset_count']} 素材")
        QMessageBox.information(
            self,
            "导入完成",
            f"已成功导入到当前项目：\n"
            f"- 界面布局：{res['layout_count']} 套\n"
            f"- 素材文件：{res['asset_count']} 个\n"
            f"- 视图代码：{res['view_count']} 个",
        )

    def _on_pull_game_data(self) -> None:
        self._live_client.pull_game_data()
        self.status_hint_lbl.setText("正在向运行中的魔兽 (15679) 请求真实玩家与英雄数据...")

    def _flash_widget_by_action(self, action_ev: str) -> None:
        """15679 双向联调：局内点击某控件时，在设计器画布上闪烁绿色高亮框 800ms。"""
        matched_ids: List[str] = []
        for w in self._doc.get("widgets", []):
            wid = w.get("id", "")
            act = str(w.get("action") or "")
            if act and act == action_ev:
                matched_ids.append(wid)
                continue
            pr = w.get("props") or {}
            for sub_k in ("buttons", "items", "cards"):
                for sub in pr.get(sub_k) or []:
                    if isinstance(sub, dict) and sub.get("action") == action_ev:
                        matched_ids.append(wid)
                        break
        for wid in matched_ids:
            it = self._items_by_id.get(wid)
            if it is not None:
                setattr(it, "_live_flash", True)
                it.update()

                def _clear(target=it) -> None:
                    try:
                        setattr(target, "_live_flash", False)
                        target.update()
                    except RuntimeError:
                        pass

                QTimer.singleShot(800, _clear)

    # ── 预制控件实例化 & 模拟数据实时调试 ──────────────────────────────────

    def _add_prefab(self, prefab_key: str) -> None:
        self._push_undo()
        existing = {w.get("id", "") for w in self._doc.get("widgets", [])}
        new_nodes, sample_data = instantiate_prefab(prefab_key, existing)
        if not new_nodes:
            return
        self._doc["widgets"].extend(new_nodes)
        pdata = self._doc.setdefault("preview_data", {})
        for k, v in sample_data.items():
            pdata.setdefault(k, v)
        self._selected_id = new_nodes[0]["id"]
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _rebuild_mock_data_tab(self) -> None:
        self._clear_layout(self.mock_layout)
        pdata = self._doc.setdefault("preview_data", {})
        bindings = extract_layout_bindings(self._doc)
        all_keys: List[str] = []
        for k in list(pdata.keys()) + bindings["data_keys"] + bindings["visible_keys"]:
            if k not in all_keys:
                all_keys.append(k)

        if not all_keys:
            empty = QLabel("当前布局尚未使用动态变量、数据键或显隐键。\n点击「变量」或从左侧「预制控件」插入组合件即可体验实时数据驱动。")
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            empty.setStyleSheet("font-size: 12px;")
            self.mock_layout.addWidget(empty)
            self.mock_layout.addStretch(1)
            return

        form = QFormLayout()
        form.setSpacing(6)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        vis_set = set(bindings["visible_keys"])
        for key in all_keys:
            val = pdata.get(key, True if key in vis_set else (0.75 if key.endswith("_ratio") else ""))
            if isinstance(val, bool) or key in vis_set:
                cb = QCheckBox("显示" if bool(val) else "隐藏")
                cb.setChecked(bool(val))
                cb.toggled.connect(lambda on, k=key, box=cb: (box.setText("显示" if on else "隐藏"), self._set_mock_value(k, on)))
                form.addRow(f"{key}:", cb)
            elif isinstance(val, float) or key.endswith("_ratio"):
                sp = QDoubleSpinBox()
                sp.setMinimumWidth(0)
                sp.setDecimals(2)
                sp.setRange(0.0, 1.0 if key.endswith("_ratio") else 999999.0)
                sp.setSingleStep(0.05)
                try:
                    sp.setValue(float(val))
                except (TypeError, ValueError):
                    sp.setValue(0.75)
                sp.valueChanged.connect(lambda v, k=key: self._set_mock_value(k, round(v, 3)))
                form.addRow(f"{key}:", sp)
            elif isinstance(val, int):
                sp = QSpinBox()
                sp.setMinimumWidth(0)
                sp.setRange(-9999999, 99999999)
                sp.setValue(int(val))
                sp.valueChanged.connect(lambda v, k=key: self._set_mock_value(k, int(v)))
                form.addRow(f"{key}:", sp)
            else:
                le = QLineEdit(str(val))
                le.setMinimumWidth(0)
                le.textChanged.connect(lambda txt, k=key: self._set_mock_value(k, txt))
                form.addRow(f"{key}:", le)
        self.mock_layout.addLayout(form)
        self.mock_layout.addStretch(1)

    def _set_mock_value(self, key: str, value: Any) -> None:
        pdata = self._doc.setdefault("preview_data", {})
        if pdata.get(key) == value:
            return
        pdata[key] = value
        self._set_dirty(True)
        for it in self._items_by_id.values():
            it.update()
        self._schedule_code_preview()
        self._schedule_live_push()

    def _on_add_mock_var(self) -> None:
        key, ok = _cn_input_text(self, "添加模拟数据变量", "变量名（如 wave / gold / boss_hp_ratio）:")
        key = re.sub(r"[^a-zA-Z0-9_]", "_", key.strip()) if ok else ""
        if not key:
            return
        pdata = self._doc.setdefault("preview_data", {})
        if key not in pdata:
            pdata[key] = 0.75 if key.endswith("_ratio") else (True if key.startswith(("show_", "is_", "has_", "can_")) else "示例值")
            self._set_dirty(True)
            self._rebuild_mock_data_tab()
            self._schedule_live_push()

    # ── JSON & Python 接入代码生成 ────────────────────────────────────────

    def _get_cached_project_events(self, proj_root: Optional[Path]) -> List[Tuple[str, str]]:
        key = str(proj_root) if proj_root else ""
        now = time.monotonic()
        ts, cached_key, items = self._proj_events_cache
        if cached_key == key and (now - ts) < 15.0:
            return items
        res = scan_project_ui_events(proj_root)
        self._proj_events_cache = (now, key, res)
        return res

    def _schedule_code_preview(self) -> None:
        if self.right_tabs.currentIndex() == 2:
            self._code_preview_debounce.start()

    def _update_code_and_json_preview(self) -> None:
        if self.right_tabs.currentIndex() != 2:
            return
        norm = normalize_layout_doc(self._doc, default_id=str(self._doc.get("id") or "custom_ui"))
        self.json_preview_edit.setPlainText(json.dumps(norm, ensure_ascii=False, indent=2))
        self.py_snippet_edit.setPlainText(generate_python_view_code(norm, already_normalized=True))

    def _copy_python_snippet(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self.py_snippet_edit.toPlainText())
            self.status_hint_lbl.setText("已复制 Python 接入代码到剪贴板！")

    # ── 15679 局内实时联调 ────────────────────────────────────────────────

    def _on_live_toggled(self, checked: bool) -> None:
        self._live_enabled = bool(checked)
        self.btn_live_toggle.setText("⚡ 局内实时联调: 开" if checked else "⚡ 局内实时联调: 关")
        if checked:
            self._push_live_now()
        else:
            self._live_debounce.stop()

    def _schedule_live_push(self) -> None:
        if self._live_enabled:
            self._live_debounce.start()

    def _push_live_now(self) -> None:
        norm = normalize_layout_doc(self._doc, default_id=str(self._doc.get("id") or "custom_ui"))
        self._live_client.push_layout(norm["id"], norm)

    def _clear_live_preview(self) -> None:
        lid = str(self._doc.get("id") or "")
        self._live_client.remove_preview(lid)

    def _on_live_status(self, ok: bool, msg: str) -> None:
        if ok:
            self.live_status_lbl.setText(f"● {msg}")
            self.live_status_lbl.setStyleSheet("color: #22C55E; font-weight: 600; font-size: 12px;")
        else:
            self.live_status_lbl.setText(f"○ {msg}")
            self.live_status_lbl.setStyleSheet("font-size: 12px;")

    def _on_live_ack(self, obj: Dict[str, Any]) -> None:
        t = obj.get("type")
        if t == "ui_live_ack":
            self.live_status_lbl.setText(f"● 已同步 ({obj.get('windows', 0)} 窗口)")
            self.live_status_lbl.setStyleSheet("color: #22C55E; font-weight: 600; font-size: 12px;")
        elif t == "ui_live_removed":
            self.live_status_lbl.setText("● 已清除局内预览")
        elif t == "ui_live_event":
            act = str(obj.get("action") or "")
            self.status_hint_lbl.setText(f"⚡ 局内触发点击事件: {act}")
            self._flash_widget_by_action(act)
        elif t == "ui_game_data":
            gdata = obj.get("data")
            if isinstance(gdata, dict) and gdata:
                pdata = self._doc.setdefault("preview_data", {})
                pdata.update(gdata)
                self._rebuild_mock_data_tab()
                for it in self._items_by_id.values():
                    it.update()
                self.status_hint_lbl.setText(f"📡 已抓取局内真实数据 ({len(gdata)} 项)")
            else:
                self.status_hint_lbl.setText("📡 已连接魔兽，但当前局内暂无可读英雄数据")
        elif t == "error":
            self.live_status_lbl.setText("▲ 局内报错")
            self.live_status_lbl.setStyleSheet("color: #F87171; font-weight: 600; font-size: 12px;")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_did_initial_fit", False):
            self._did_initial_fit = True
            QTimer.singleShot(50, self.canvas_view.fit_canvas)

    def closeEvent(self, event) -> None:
        self._live_client.stop()
        super().closeEvent(event)
