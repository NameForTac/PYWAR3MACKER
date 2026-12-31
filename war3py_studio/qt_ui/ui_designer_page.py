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
import os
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
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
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
    CONTAINER_TYPES,
    PREFAB_META,
    UI_THEMES,
    WIDGET_TYPE_META,
    abs_to_anchored,
    apply_theme_to_doc,
    audit_layout_geometry,
    compute_all_abs_rects,
    convert_imgui_windows_to_layout_doc,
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
    parse_slice_insets,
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

    def invalidate(self) -> None:
        """清空本地贴图 QPixmap 缓存与底层 War3AssetLoader 资源缓存（外部改图/改模型热重载用）。"""
        self._cache.clear()
        self._loader.invalidate_resource_caches()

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
            norm_k = key.replace("\\", "/")
            for base in (self._project_dir, self._project_dir / "assets", self._project_dir / "src", self._project_dir / "src" / "assets"):
                cand = base / norm_k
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


def _draw_pixmap_9slice(
    painter: QPainter,
    target: QRectF,
    pix: QPixmap,
    *,
    bg_slice: Any = None,
    bg_slice_px: Any = None,
    bg_uv: Any = None,
    alpha: float = 1.0,
) -> None:
    """高保真九宫格（9-Slice）贴图渲染：支持 bg_uv 子图裁切、bg_slice_px / bg_slice 切边与极小目标防倒置。"""
    if pix.isNull() or target.width() <= 0.5 or target.height() <= 0.5:
        return
    pw, ph = float(pix.width()), float(pix.height())
    if isinstance(bg_uv, (list, tuple)) and len(bg_uv) == 4:
        u0, v0, u1, v1 = [max(0.0, min(1.0, float(v))) for v in bg_uv]
        sx0, sy0 = u0 * pw, v0 * ph
        sw, sh = max(1.0, (u1 - u0) * pw), max(1.0, (v1 - v0) * ph)
    else:
        sx0, sy0, sw, sh = 0.0, 0.0, pw, ph

    sl, st, sr, sb = parse_slice_insets(bg_slice, bg_slice_px, sw, sh)
    prev_op = painter.opacity()
    if alpha < 0.999:
        painter.setOpacity(prev_op * max(0.0, min(1.0, float(alpha))))

    if sl <= 0.01 and st <= 0.01 and sr <= 0.01 and sb <= 0.01:
        painter.drawPixmap(target, pix, QRectF(sx0, sy0, sw, sh))
        painter.setOpacity(prev_op)
        return

    # 目标尺寸小于四角切边之和时，等比收缩四角防止翻转重叠
    tw, th = float(target.width()), float(target.height())
    dl, dt, dr, db = sl, st, sr, sb
    if dl + dr > tw and (dl + dr) > 0:
        kx = tw / (dl + dr)
        dl *= kx
        dr *= kx
    if dt + db > th and (dt + db) > 0:
        ky = th / (dt + db)
        dt *= ky
        db *= ky

    tx0, ty0 = float(target.left()), float(target.top())
    src_xs = (sx0, sx0 + sl, sx0 + sw - sr, sx0 + sw)
    src_ys = (sy0, sy0 + st, sy0 + sh - sb, sy0 + sh)
    dst_xs = (tx0, tx0 + dl, tx0 + tw - dr, tx0 + tw)
    dst_ys = (ty0, ty0 + dt, ty0 + th - db, ty0 + th)

    for row in range(3):
        sh_i = src_ys[row + 1] - src_ys[row]
        dh_i = dst_ys[row + 1] - dst_ys[row]
        if sh_i <= 0.01 or dh_i <= 0.01:
            continue
        for col in range(3):
            sw_i = src_xs[col + 1] - src_xs[col]
            dw_i = dst_xs[col + 1] - dst_xs[col]
            if sw_i <= 0.01 or dw_i <= 0.01:
                continue
            painter.drawPixmap(
                QRectF(dst_xs[col], dst_ys[row], dw_i, dh_i),
                pix,
                QRectF(src_xs[col], src_ys[row], sw_i, sh_i),
            )
    painter.setOpacity(prev_op)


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
        is_reference: bool = False,
        ref_label: str = "",
        ref_opacity: float = 0.55,
        effective_visible: bool = True,
    ) -> None:
        super().__init__()
        self.widget_id: str = str(node["id"])
        self.node: Dict[str, Any] = node
        self._tex_cache = tex_cache
        self._grid_snap_fn = grid_snap_fn
        self._smart_snap_fn = smart_snap_fn
        self._preview_data_fn = preview_data_fn
        self._on_panel_delta = on_panel_delta
        self._is_reference: bool = bool(is_reference)
        self._ref_label: str = str(ref_label or "")
        self._ref_opacity: float = max(0.15, min(1.0, float(ref_opacity)))
        self._effective_visible: bool = bool(effective_visible)
        self._w: float = max(8.0, float(abs_rect[2]))
        self._h: float = max(8.0, float(abs_rect[3]))
        self._resize_handle: Optional[str] = None
        self._resize_start_scene: Optional[QPointF] = None
        self._resize_start_rect: Optional[Tuple[float, float, float, float]] = None
        self._drag_moved: bool = False
        self._suppress_pos_cb: bool = False
        self._last_pos = QPointF(abs_rect[0], abs_rect[1])

        self.setPos(abs_rect[0], abs_rect[1])
        if self._is_reference:
            self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.setAcceptHoverEvents(False)
            self.setOpacity(self._ref_opacity)
        else:
            self.setAcceptHoverEvents(True)
        self._apply_flags()

    def _apply_flags(self) -> None:
        vis = bool(self._effective_visible and self.node.get("visible", True))
        if self._is_reference:
            self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
            self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
            self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, False)
            self.setVisible(vis)
            return
        locked = bool(self.node.get("locked", False))
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not locked)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setVisible(vis)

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
        # 留足低倍率反缩放手柄与大字号/不换行文本的溢出脏区，彻底消除画布刷新残留
        m = max(16.0, _HANDLE_SIZE * 2.5)
        extra_t = 0.0
        extra_b = 0.0
        extra_r = 0.0
        if self.node.get("type") == "text":
            props = self.node.get("props") or {}
            fsize = max(8.0, min(120.0, float(props.get("font_size", 17) or 17)))
            if fsize * 1.45 > self._h:
                pad = (fsize * 1.6 - self._h) + 12.0
                extra_t = pad
                extra_b = pad
            if not bool(props.get("wrap", True)):
                txt_len = len(str(props.get("text") or ""))
                extra_r = max(0.0, txt_len * fsize * 1.1 - self._w + 32.0)
        elif self.node.get("type") == "stat_row":
            props = self.node.get("props") or {}
            max_fs = max(
                float(props.get("left_font_size", 15) or 15),
                float(props.get("right_font_size", 15) or 15),
            )
            if max_fs * 1.45 > self._h:
                pad = (max_fs * 1.6 - self._h) + 12.0
                extra_t = pad
                extra_b = pad
        return QRectF(-m, -m - extra_t, self._w + m * 2 + extra_r, self._h + m * 2 + extra_t + extra_b)

    def shape(self) -> QPainterPath:
        # 严格按控件真实矩形命中，绝不把 boundingRect 外扩的 20px 防残影脏区当作点击区域，
        # 彻底杜绝未选中的相邻/子控件在外部 20px 范围内偷走选中手柄的点击！
        path = QPainterPath()
        path.addRect(QRectF(0.0, 0.0, self._w, self._h))
        return path

    def handle_points(self, zoom: float = 1.0) -> Dict[str, Tuple[float, float]]:
        w, h = self._w, self._h
        z = max(0.20, float(zoom or 1.0))
        pts: Dict[str, Tuple[float, float]] = {
            "tl": (0.0, 0.0),
            "tr": (w, 0.0),
            "br": (w, h),
            "bl": (0.0, h),
        }
        # 按屏幕像素尺寸决定是否显示边中点手柄（放大后小控件也能拉四边）
        if w * z >= 24.0:
            pts["t"] = (w / 2.0, 0.0)
            pts["b"] = (w / 2.0, h)
        if h * z >= 20.0:
            pts["l"] = (0.0, h / 2.0)
            pts["r"] = (w, h / 2.0)
        return pts

    def _handle_rects(self, zoom: float = 1.0) -> Dict[str, QRectF]:
        z = max(0.20, float(zoom or 1.0))
        hs = max(4.5, 8.0 / z)
        half = hs / 2.0
        return {k: QRectF(px - half, py - half, hs, hs) for k, (px, py) in self.handle_points(z).items()}

    def hit_handle_at(self, pos: QPointF, zoom: float = 1.0) -> Optional[str]:
        if not self.isSelected() or self.node.get("locked", False) or self._is_reference:
            return None
        z = max(0.20, float(zoom or 1.0))
        # 按屏幕像素反算命中半径（恒定约 19x19 屏幕像素），低缩放下依然一抓就中
        hit_r = max(6.0, 9.5 / z)
        w, h = self._w, self._h
        # 极小控件：鼠标正好点在最中心核心区时优先移动，点到边缘/四角则命中缩放手柄
        if w * z < 28.0 or h * z < 24.0:
            if abs(pos.x() - w * 0.5) < w * 0.25 and abs(pos.y() - h * 0.5) < h * 0.25:
                return None
        best_key: Optional[str] = None
        best_score: Tuple[float, int] = (1e18, 9)
        for k, (px, py) in self.handle_points(z).items():
            dx = abs(pos.x() - px)
            dy = abs(pos.y() - py)
            if dx <= hit_r and dy <= hit_r:
                # 距离最近优先，等距时四角优先于边中点
                is_edge = 1 if len(k) == 1 else 0
                score = (dx * dx + dy * dy, is_edge)
                if score < best_score:
                    best_score = score
                    best_key = k
        return best_key

    def _current_view_zoom(self) -> float:
        sc = self.scene()
        if sc is not None:
            views = sc.views()
            if views:
                return max(0.20, float(getattr(views[0], "_zoom", views[0].transform().m11())))
        return 1.0

    def _hit_handle(self, pos: QPointF) -> Optional[str]:
        return self.hit_handle_at(pos, self._current_view_zoom())

    def begin_handle_resize(self, handle: str, scene_pos: QPointF) -> None:
        self._resize_handle = handle
        self._resize_start_scene = QPointF(scene_pos)
        self._resize_start_rect = (self.pos().x(), self.pos().y(), self._w, self._h)
        self._drag_moved = False

    def update_handle_resize(self, scene_pos: QPointF) -> None:
        if self._resize_handle is None or self._resize_start_scene is None or self._resize_start_rect is None:
            return
        dx = scene_pos.x() - self._resize_start_scene.x()
        dy = scene_pos.y() - self._resize_start_scene.y()
        x0, y0, w0, h0 = self._resize_start_rect
        nx, ny, nw, nh = x0, y0, w0, h0
        step = self._grid_snap_fn()
        min_w, min_h = 16.0, 8.0
        if "l" in self._resize_handle:
            nx = x0 + dx
            if step > 1:
                nx = round(nx / step) * step
            nx = min(nx, x0 + w0 - min_w)
            nw = (x0 + w0) - nx
        elif "r" in self._resize_handle:
            nw = w0 + dx
            if step > 1:
                nw = round(nw / step) * step
            nw = max(min_w, nw)
        if "t" in self._resize_handle:
            ny = y0 + dy
            if step > 1:
                ny = round(ny / step) * step
            ny = min(ny, y0 + h0 - min_h)
            nh = (y0 + h0) - ny
        elif "b" in self._resize_handle:
            nh = h0 + dy
            if step > 1:
                nh = round(nh / step) * step
            nh = max(min_h, nh)
        nw = max(min_w, nw)
        nh = max(min_h, nh)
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

    def end_handle_resize(self) -> None:
        if self._resize_handle is None:
            return
        moved = self._drag_moved
        self._resize_handle = None
        self._resize_start_scene = None
        self._resize_start_rect = None
        self._drag_moved = False
        if moved:
            self.dragFinished.emit(self.widget_id)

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
                self.begin_handle_resize(h, event.scenePos())
                event.accept()
                return
            self._drag_moved = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._resize_handle is not None:
            self.update_handle_resize(event.scenePos())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._resize_handle is not None:
            self.end_handle_resize()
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
                if self._on_panel_delta is not None:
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
                _draw_pixmap_9slice(
                    painter, rect, pix,
                    bg_slice=props.get("bg_slice"),
                    bg_slice_px=props.get("bg_slice_px"),
                    bg_uv=props.get("bg_uv"),
                    alpha=max(0.15, bg_alpha),
                )
            else:
                painter.fillRect(rect, bg_col)
            if not bool(props.get("no_titlebar", True)):
                tb = QRectF(0.0, 0.0, self._w, min(28.0, self._h))
                painter.fillRect(tb, QColor(36, 29, 18, 235))
                painter.setPen(_parse_qcolor("#F2EAD9"))
                painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
                painter.drawText(tb.adjusted(10, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter, self._tpl(str(props.get("title") or self.node.get("name") or "")))
            bsize = float(props.get("border_size", 1.0))
            bcol_s = str(props.get("border_color") or ("" if pix is not None else (props.get("accent_color") or "#D9A844"))).strip()
            if bsize > 0 and bcol_s and bcol_s.upper() != "#00000000":
                bcol = _parse_qcolor(bcol_s, "#D9A844")
                painter.setPen(QPen(bcol, max(1.0, bsize)))
                painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))

        elif wtype == "clip_box":
            bg_alpha = max(0.0, min(1.0, float(props.get("bg_alpha", 0.72))))
            bg_col = _parse_qcolor(str(props.get("bg_color") or "#0E1117"), "#0E1117")
            bg_col.setAlphaF(bg_alpha)
            tex_path = str(props.get("bg_texture") or "")
            pix = self._tex_cache.get_pixmap(tex_path) if tex_path else None
            if pix is not None and not pix.isNull():
                _draw_pixmap_9slice(
                    painter, rect, pix,
                    bg_slice=props.get("bg_slice"),
                    bg_slice_px=props.get("bg_slice_px"),
                    bg_uv=props.get("bg_uv"),
                    alpha=max(0.15, bg_alpha),
                )
            else:
                painter.fillRect(rect, bg_col)
            if bool(props.get("border", True)):
                bcol = _parse_qcolor(str(props.get("border_color") or "#64748B"), "#64748B")
                painter.setPen(QPen(bcol, max(1.0, float(props.get("border_size", 1.0))), Qt.PenStyle.DashLine))
                painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
            if bool(props.get("scroll", True)) and self._w >= 28 and self._h >= 28:
                sb_track = QRectF(self._w - 8.0, 4.0, 5.0, max(8.0, self._h - 8.0))
                painter.fillRect(sb_track, QColor(148, 163, 184, 55))
                sb_thumb = QRectF(self._w - 8.0, 6.0, 5.0, max(14.0, (self._h - 12.0) * 0.38))
                painter.fillRect(sb_thumb, QColor(148, 163, 184, 155))
            tag = QRectF(4.0, 2.0, min(68.0, max(24.0, self._w - 14.0)), 15.0)
            painter.fillRect(tag, QColor(15, 23, 42, 165))
            painter.setPen(QColor("#94A3B8"))
            painter.setFont(QFont("Microsoft YaHei UI", 7))
            painter.drawText(tag, Qt.AlignmentFlag.AlignCenter, "裁切滚动" if props.get("scroll", True) else "裁切容器")

        elif wtype == "header_banner":
            accent = _parse_qcolor(str(props.get("accent") or "#D9A844"), "#D9A844")
            banner_p = str(props.get("bg_texture") or props.get("banner") or "").strip()
            pix = self._tex_cache.get_pixmap(banner_p) if banner_p else None
            if pix is not None and not pix.isNull():
                _draw_pixmap_9slice(
                    painter, rect, pix,
                    bg_slice=props.get("bg_slice"),
                    bg_slice_px=props.get("bg_slice_px"),
                    bg_uv=props.get("bg_uv"),
                )
            else:
                grad = QLinearGradient(0.0, 0.0, self._w, 0.0)
                grad.setColorAt(0.0, _parse_qcolor(str(props.get("bg_left") or "#2B2112EE"), "#2B2112EE"))
                grad.setColorAt(1.0, _parse_qcolor(str(props.get("bg_right") or "#151520DD"), "#151520DD"))
                painter.fillRect(rect, QBrush(grad))
                painter.fillRect(QRectF(0.0, 0.0, 4.0, self._h), accent)
                painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 120), 1.0))
                painter.drawLine(QPointF(0.0, self._h - 1.0), QPointF(self._w, self._h - 1.0))
            left_pad = 12.0
            ic_p = str(props.get("icon") or "").strip()
            ic_pix = self._tex_cache.get_pixmap(ic_p) if ic_p else None
            if ic_pix is not None and not ic_pix.isNull():
                ics = max(14.0, min(self._h - 6.0, 28.0))
                painter.drawPixmap(QRectF(8.0, (self._h - ics) / 2.0, ics, ics), ic_pix, QRectF(0, 0, ic_pix.width(), ic_pix.height()))
                left_pad = 14.0 + ics
            painter.setFont(QFont("Microsoft YaHei UI", 11, QFont.Weight.Bold))
            painter.setPen(QColor("#FFF2CC"))
            painter.drawText(rect.adjusted(left_pad, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._tpl(str(props.get("left") or "")))
            painter.setFont(QFont("Microsoft YaHei UI", 10))
            painter.setPen(QColor("#C8D2E0"))
            painter.drawText(rect.adjusted(10, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self._tpl(str(props.get("right") or "")))

        elif wtype == "text":
            col = _parse_qcolor(str(props.get("color") or "#F2EAD9"), "#F2EAD9")
            fsize = max(8, min(120, int(props.get("font_size", 17) or 17)))
            tfont = QFont("Microsoft YaHei UI")
            tfont.setPixelSize(fsize)
            painter.setFont(tfont)
            painter.setPen(col)
            h_map = {
                "left": Qt.AlignmentFlag.AlignLeft,
                "center": Qt.AlignmentFlag.AlignHCenter,
                "right": Qt.AlignmentFlag.AlignRight,
            }
            valign_key = str(props.get("valign") or "top").lower()
            h_flag = h_map.get(str(props.get("align") or "left").lower(), Qt.AlignmentFlag.AlignLeft)
            wrap_on = bool(props.get("wrap", True))
            txt_raw = str(pdata[bind_key]) if (bind_key and bind_key in pdata) else self._tpl(str(props.get("text") or ""))
            # 去掉末尾误按回车产生的尾随空行，避免垂直居中把可见文字顶到选框最上沿
            txt_draw = txt_raw.rstrip("\r\n")
            pad_x = 2.0 if self._w >= 24.0 else 0.0
            pad_y = 2.0 if self._h >= (fsize + 6.0) else 0.0
            draw_r = rect.adjusted(pad_x, pad_y, -pad_x, -pad_y)
            measure_flags = int(h_flag | (Qt.TextFlag.TextWordWrap if wrap_on else 0))
            tb = painter.boundingRect(QRectF(0.0, 0.0, max(4.0, draw_r.width()), 10000.0), measure_flags, txt_draw or " ")
            if valign_key == "center":
                ty = draw_r.top() + (draw_r.height() - tb.height()) / 2.0
            elif valign_key == "bottom":
                ty = draw_r.bottom() - tb.height()
            else:
                ty = draw_r.top()
            target_r = QRectF(draw_r.left(), ty, draw_r.width(), max(draw_r.height(), tb.height() + 2.0))
            draw_flags = h_flag | Qt.AlignmentFlag.AlignTop
            if wrap_on:
                draw_flags |= Qt.TextFlag.TextWordWrap
            else:
                draw_flags |= Qt.TextFlag.TextDontClip
            painter.drawText(target_r, draw_flags, txt_draw)

        elif wtype == "button":
            if bool(props.get("disabled", False)):
                painter.setOpacity(painter.opacity() * 0.55)
            btn_tex = str(props.get("bg_texture") or "").strip()
            pix = self._tex_cache.get_pixmap(btn_tex) if btn_tex else None
            if pix is not None and not pix.isNull():
                _draw_pixmap_9slice(
                    painter, rect, pix,
                    bg_slice=props.get("bg_slice"),
                    bg_slice_px=props.get("bg_slice_px"),
                    bg_uv=props.get("bg_uv"),
                )
                bcol_s = str(props.get("border_color") or "").strip()
                if bcol_s and bcol_s.upper() != "#00000000":
                    painter.setPen(QPen(_parse_qcolor(bcol_s, "#D9A844"), 1.2))
                    painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
            else:
                bg = _parse_qcolor(str(props.get("color") or "#38527A"), "#38527A")
                painter.fillRect(rect, bg)
                bcol_s = str(props.get("border_color") or "#D9A844D2").strip()
                if bcol_s and bcol_s.upper() != "#00000000":
                    painter.setPen(QPen(_parse_qcolor(bcol_s, "#D9A844"), 1.2))
                    painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
            ic_p = str(props.get("icon") or "").strip()
            ic_pix = self._tex_cache.get_pixmap(ic_p) if ic_p else None
            text_rect = rect
            if ic_pix is not None and not ic_pix.isNull():
                ics = max(14.0, min(self._h - 8.0, 26.0))
                painter.drawPixmap(QRectF(8.0, (self._h - ics) / 2.0, ics, ics), ic_pix, QRectF(0, 0, ic_pix.width(), ic_pix.height()))
                text_rect = rect.adjusted(10.0 + ics, 0, -6.0, 0)
            painter.setPen(_parse_qcolor(str(props.get("text_color") or "#FFF6E0"), "#FFF6E0"))
            painter.setFont(QFont("Microsoft YaHei UI", 11, QFont.Weight.Bold))
            lbl = str(pdata[bind_key]) if (bind_key and bind_key in pdata) else self._tpl(str(props.get("label") or "按钮"))
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, lbl)

        elif wtype == "checkbox":
            if bool(props.get("disabled", False)):
                painter.setOpacity(painter.opacity() * 0.55)
            chk = bool(pdata[bind_key]) if (bind_key and bind_key in pdata) else bool(props.get("checked", True))
            bsz = max(14.0, min(22.0, self._h - 6.0))
            box = QRectF(2.0, (self._h - bsz) / 2.0, bsz, bsz)
            ac = _parse_qcolor(str(props.get("color") or "#D9A844"), "#D9A844")
            painter.fillRect(box, QColor(20, 24, 34, 235))
            painter.setPen(QPen(ac if chk else QColor("#64748B"), 1.6))
            painter.drawRect(box)
            if chk:
                painter.setPen(QPen(ac, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                painter.drawLine(QPointF(box.left() + bsz * 0.22, box.top() + bsz * 0.52), QPointF(box.left() + bsz * 0.44, box.top() + bsz * 0.74))
                painter.drawLine(QPointF(box.left() + bsz * 0.44, box.top() + bsz * 0.74), QPointF(box.left() + bsz * 0.80, box.top() + bsz * 0.26))
            painter.setPen(_parse_qcolor(str(props.get("text_color") or "#F2EAD9"), "#F2EAD9"))
            painter.setFont(QFont("Microsoft YaHei UI", 10))
            painter.drawText(rect.adjusted(bsz + 10.0, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._tpl(str(props.get("label") or "启用选项")))

        elif wtype == "slider":
            if bool(props.get("disabled", False)):
                painter.setOpacity(painter.opacity() * 0.55)
            s_min = float(props.get("min", 0.0) or 0.0)
            s_max = float(props.get("max", 1.0) if props.get("max") is not None else 1.0)
            if s_max <= s_min:
                s_max = s_min + 1.0
            raw_sv = pdata[bind_key] if (bind_key and bind_key in pdata) else props.get("value", s_min)
            try:
                s_val = max(s_min, min(s_max, float(raw_sv)))
            except (TypeError, ValueError):
                s_val = s_min
            ratio = (s_val - s_min) / (s_max - s_min)
            lbl = self._tpl(str(props.get("label") or ""))
            track_w = self._w * 0.68 if lbl else self._w
            track = QRectF(0.0, 2.0, max(24.0, track_w), max(12.0, self._h - 4.0))
            ac = _parse_qcolor(str(props.get("color") or "#D9A844"), "#D9A844")
            painter.fillRect(track, QColor(20, 24, 34, 235))
            painter.fillRect(QRectF(track.left() + 1, track.top() + 1, max(0.0, (track.width() - 2) * ratio), track.height() - 2), QColor(ac.red(), ac.green(), ac.blue(), 110))
            gx = track.left() + 2.0 + max(0.0, track.width() - 14.0) * ratio
            painter.fillRect(QRectF(gx, track.top() + 2.0, 10.0, max(6.0, track.height() - 4.0)), ac)
            painter.setPen(QPen(QColor("#64748B"), 1.0))
            painter.drawRect(track.adjusted(0.5, 0.5, -0.5, -0.5))
            fmt = str(props.get("format") or "%.2f")
            try:
                val_txt = fmt % s_val
            except Exception:
                val_txt = f"{s_val:.2f}"
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
            painter.drawText(track, Qt.AlignmentFlag.AlignCenter, val_txt)
            if lbl:
                painter.setPen(_parse_qcolor(str(props.get("text_color") or "#F2EAD9"), "#F2EAD9"))
                painter.setFont(QFont("Microsoft YaHei UI", 10))
                painter.drawText(QRectF(track.right() + 8.0, 0.0, max(10.0, self._w - track.right() - 8.0), self._h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, lbl)

        elif wtype == "input_text":
            if bool(props.get("disabled", False)):
                painter.setOpacity(painter.opacity() * 0.55)
            lbl = self._tpl(str(props.get("label") or ""))
            box_w = self._w * 0.72 if lbl else self._w
            box = QRectF(0.0, 1.0, max(32.0, box_w), max(16.0, self._h - 2.0))
            painter.fillRect(box, _parse_qcolor(str(props.get("bg_color") or "#141821"), "#141821"))
            painter.setPen(QPen(_parse_qcolor(str(props.get("border_color") or "#64748B"), "#64748B"), 1.2))
            painter.drawRect(box.adjusted(0.5, 0.5, -0.5, -0.5))
            val_s = str(pdata[bind_key]) if (bind_key and bind_key in pdata) else self._tpl(str(props.get("value") or ""))
            hint_s = self._tpl(str(props.get("hint") or "请输入内容..."))
            painter.setFont(QFont("Microsoft YaHei UI", 10))
            if val_s:
                painter.setPen(_parse_qcolor(str(props.get("text_color") or "#F2EAD9"), "#F2EAD9"))
                painter.drawText(box.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, val_s + "│")
            else:
                painter.setPen(QColor("#64748B"))
                painter.drawText(box.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, hint_s)
            if lbl:
                painter.setPen(_parse_qcolor(str(props.get("text_color") or "#F2EAD9"), "#F2EAD9"))
                painter.drawText(QRectF(box.right() + 8.0, 0.0, max(10.0, self._w - box.right() - 8.0), self._h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, lbl)

        elif wtype == "progress":
            raw_v = pdata[bind_key] if (bind_key and bind_key in pdata) else props.get("value", 0.75)
            try:
                val = max(0.0, min(1.0, float(raw_v)))
            except (TypeError, ValueError):
                val = 0.75
            bg_tex = str(props.get("bg_texture") or "").strip()
            bg_pix = self._tex_cache.get_pixmap(bg_tex) if bg_tex else None
            if bg_pix is not None and not bg_pix.isNull():
                _draw_pixmap_9slice(
                    painter, rect, bg_pix,
                    bg_slice=props.get("bg_slice"),
                    bg_slice_px=props.get("bg_slice_px"),
                    bg_uv=props.get("bg_uv"),
                )
            else:
                painter.fillRect(rect, QColor(18, 20, 26, 230))
            fill_w = max(0.0, (self._w - 2.0) * val)
            if fill_w > 0:
                fill_r = QRectF(1.0, 1.0, fill_w, max(1.0, self._h - 2.0))
                fill_tex = str(props.get("fill_texture") or "").strip()
                fill_pix = self._tex_cache.get_pixmap(fill_tex) if fill_tex else None
                if fill_pix is not None and not fill_pix.isNull():
                    painter.save()
                    painter.setClipRect(fill_r)
                    _draw_pixmap_9slice(
                        painter, rect.adjusted(1.0, 1.0, -1.0, -1.0), fill_pix,
                        bg_slice=props.get("bg_slice"),
                        bg_slice_px=props.get("bg_slice_px"),
                    )
                    painter.restore()
                else:
                    painter.fillRect(fill_r, _parse_qcolor(str(props.get("color") or "#28AA55"), "#28AA55"))
            bcol_s = str(props.get("border_color") or ("" if bg_pix is not None else "#9E8248C8")).strip()
            if bcol_s and bcol_s.upper() != "#00000000":
                painter.setPen(QPen(_parse_qcolor(bcol_s, "#9E8248"), 1.0))
                painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
            overlay = self._tpl(str(props.get("overlay") or ""))
            if overlay:
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, overlay)

        elif wtype == "icon_slot":
            # 第 1 层：外底槽贴图（或暗色底）
            slot_bg_p = str(props.get("bg_texture") or "").strip()
            slot_bg_pix = self._tex_cache.get_pixmap(slot_bg_p) if slot_bg_p else None
            if slot_bg_pix is not None and not slot_bg_pix.isNull():
                _draw_pixmap_9slice(
                    painter, rect, slot_bg_pix,
                    bg_slice=props.get("bg_slice"),
                    bg_slice_px=props.get("bg_slice_px"),
                    bg_uv=props.get("bg_uv"),
                )
            else:
                painter.fillRect(rect, QColor(16, 18, 24, 235))
            # 第 2 层：内部图标贴图（支持圆形裁切与双层槽框内缩）
            frame_p = str(props.get("frame_texture") or "").strip()
            frame_pix = self._tex_cache.get_pixmap(frame_p) if frame_p else None
            inset = 4.0 if (slot_bg_pix is not None or frame_pix is not None) else 2.0
            inner_r = rect.adjusted(inset, inset, -inset, -inset)
            icon_p = str(pdata[bind_key]) if (bind_key and bind_key in pdata) else str(props.get("path") or "")
            pix = self._tex_cache.get_pixmap(icon_p) if icon_p else None
            if pix is not None and not pix.isNull():
                if bool(props.get("circle_mask", False)):
                    painter.save()
                    cp = QPainterPath()
                    cp.addEllipse(inner_r)
                    painter.setClipPath(cp)
                    painter.drawPixmap(inner_r, pix, QRectF(0, 0, pix.width(), pix.height()))
                    painter.restore()
                else:
                    painter.drawPixmap(inner_r, pix, QRectF(0, 0, pix.width(), pix.height()))
            else:
                painter.setPen(QColor("#8E9AAF"))
                painter.setFont(QFont("Microsoft YaHei UI", 9))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "图标")
            # 第 3 层：外框装饰贴图（双层槽框）或品质边框色
            if frame_pix is not None and not frame_pix.isNull():
                _draw_pixmap_9slice(
                    painter, rect, frame_pix,
                    bg_slice=props.get("bg_slice"),
                    bg_slice_px=props.get("bg_slice_px"),
                )
            else:
                bcol_s = str(props.get("border_color") or ("" if slot_bg_pix is not None else "#D9A844")).strip()
                if bcol_s and bcol_s.upper() != "#00000000":
                    painter.setPen(QPen(_parse_qcolor(bcol_s, "#D9A844"), 2.0))
                    painter.drawRect(rect.adjusted(1.0, 1.0, -1.0, -1.0))
            gcol_s = str(props.get("glow_border") or "").strip()
            if gcol_s and gcol_s.upper() != "#00000000":
                painter.setPen(QPen(_parse_qcolor(gcol_s, "#FFE066"), 2.5))
                painter.drawRect(rect.adjusted(-1.0, -1.0, 1.0, 1.0))
            hotkey = self._tpl(str(props.get("hotkey") or ""))
            if hotkey:
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
                painter.drawText(rect.adjusted(4, 3, -2, -2), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, hotkey)
            corner = self._tpl(str(props.get("charges") or props.get("corner_text") or ""))
            if corner:
                painter.setPen(QColor("#FFE066"))
                painter.setFont(QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold))
                painter.drawText(rect.adjusted(2, 2, -4, -3), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, corner)

        elif wtype == "image":
            alpha = max(0.0, min(1.0, float(props.get("alpha", 1.0))))
            img_path = str(pdata[bind_key]) if (bind_key and bind_key in pdata) else str(props.get("path") or "")
            pix = self._tex_cache.get_pixmap(img_path)
            if pix is not None and not pix.isNull():
                _draw_pixmap_9slice(
                    painter, rect, pix,
                    bg_slice=props.get("bg_slice"),
                    bg_slice_px=props.get("bg_slice_px"),
                    bg_uv=props.get("bg_uv"),
                    alpha=alpha,
                )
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
                painter.setOpacity(painter.opacity() * 0.55)
                painter.drawPixmap(rect.adjusted(3, 3, -3, -3).toRect(), pix)
                painter.setOpacity(self._ref_opacity if self._is_reference else (0.25 if cond_hidden else 1.0))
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
            lfs = max(6, min(120, int(props.get("left_font_size", 15) or 15)))
            rfs = max(6, min(120, int(props.get("right_font_size", 15) or 15)))
            lfont = QFont("Microsoft YaHei UI")
            lfont.setPixelSize(lfs)
            painter.setFont(lfont)
            painter.setPen(_parse_qcolor(str(props.get("left_color") or "#FFCC44"), "#FFCC44"))
            ltxt = self._tpl(str(props.get("left") or "")).rstrip("\r\n")
            painter.drawText(rect.adjusted(2, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextDontClip, ltxt)

            rfont = QFont("Microsoft YaHei UI")
            rfont.setPixelSize(rfs)
            painter.setFont(rfont)
            painter.setPen(_parse_qcolor(str(props.get("right_color") or "#E6ECF5"), "#E6ECF5"))
            rtxt = (str(pdata[bind_key]) if (bind_key and bind_key in pdata) else self._tpl(str(props.get("right") or ""))).rstrip("\r\n")
            painter.drawText(rect.adjusted(2, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight | Qt.TextFlag.TextDontClip, rtxt)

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
            def_tex = str(props.get("bg_texture") or "").strip()
            n = max(1, len(btns))
            gap = 6.0
            bw = max(16.0, (self._w - gap * (n - 1)) / n)
            painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
            for i, b in enumerate(btns):
                br = QRectF(i * (bw + gap), 0.0, bw, self._h)
                b_tex = str(b.get("bg_texture") or def_tex).strip()
                b_pix = self._tex_cache.get_pixmap(b_tex) if b_tex else None
                if b_pix is not None and not b_pix.isNull():
                    src_s = b if b.get("bg_texture") else props
                    _draw_pixmap_9slice(
                        painter, br, b_pix,
                        bg_slice=src_s.get("bg_slice"),
                        bg_slice_px=src_s.get("bg_slice_px"),
                        bg_uv=src_s.get("bg_uv"),
                    )
                    bc = str(b.get("border_color") or "").strip()
                    if bc and bc.upper() != "#00000000":
                        painter.setPen(QPen(_parse_qcolor(bc, "#D9A844"), 1.0))
                        painter.drawRect(br.adjusted(0.5, 0.5, -0.5, -0.5))
                else:
                    painter.fillRect(br, _parse_qcolor(str(b.get("color") or "#38527A"), "#38527A"))
                    painter.setPen(QPen(QColor(217, 168, 68, 200), 1.0))
                    painter.drawRect(br.adjusted(0.5, 0.5, -0.5, -0.5))
                tr = br
                ic_p = str(b.get("icon") or "").strip()
                ic_pix = self._tex_cache.get_pixmap(ic_p) if ic_p else None
                if ic_pix is not None and not ic_pix.isNull():
                    ics = max(12.0, min(self._h - 8.0, 22.0))
                    painter.drawPixmap(QRectF(br.left() + 6.0, (self._h - ics) / 2.0, ics, ics), ic_pix, QRectF(0, 0, ic_pix.width(), ic_pix.height()))
                    tr = br.adjusted(8.0 + ics, 0, -4.0, 0)
                painter.setPen(_parse_qcolor(str(b.get("text_color") or "#FFF6E0"), "#FFF6E0"))
                painter.drawText(tr, Qt.AlignmentFlag.AlignCenter, self._tpl(str(b.get("label") or f"按钮{i + 1}")))

        elif wtype == "tabs":
            items = props.get("items") or []
            active_i = int(pdata[bind_key]) if (bind_key and bind_key in pdata and isinstance(pdata[bind_key], int)) else int(props.get("active_index", 0) or 0)
            def_bg = str(props.get("bg_texture") or "").strip()
            def_act = str(props.get("active_bg_texture") or "").strip()
            cx = 0.0
            painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
            for i, it in enumerate(items):
                tw = max(48.0, float(it.get("w", 110) or 110))
                tr = QRectF(cx, 0.0, tw, self._h)
                is_act = i == active_i
                t_tex = str((it.get("active_bg_texture") or def_act) if is_act else (it.get("bg_texture") or def_bg)).strip()
                if not t_tex:
                    t_tex = str(it.get("bg_texture") or def_bg).strip()
                t_pix = self._tex_cache.get_pixmap(t_tex) if t_tex else None
                if t_pix is not None and not t_pix.isNull():
                    src_s = it if (it.get("bg_texture") or it.get("active_bg_texture")) else props
                    _draw_pixmap_9slice(
                        painter, tr, t_pix,
                        bg_slice=src_s.get("bg_slice"),
                        bg_slice_px=src_s.get("bg_slice_px"),
                        bg_uv=src_s.get("bg_uv"),
                    )
                else:
                    painter.fillRect(tr, QColor("#4A3B1E") if is_act else QColor("#1D222D"))
                    painter.setPen(QPen(QColor("#F5C242") if is_act else QColor("#475569"), 1.5 if is_act else 1.0))
                    painter.drawRect(tr.adjusted(0.5, 0.5, -0.5, -0.5))
                txt_r = tr
                ic_p = str(it.get("icon") or "").strip()
                ic_pix = self._tex_cache.get_pixmap(ic_p) if ic_p else None
                if ic_pix is not None and not ic_pix.isNull():
                    ics = max(12.0, min(self._h - 8.0, 20.0))
                    painter.drawPixmap(QRectF(tr.left() + 6.0, (self._h - ics) / 2.0, ics, ics), ic_pix, QRectF(0, 0, ic_pix.width(), ic_pix.height()))
                    txt_r = tr.adjusted(8.0 + ics, 0, -4.0, 0)
                painter.setPen(QColor("#FFF2CC") if is_act else QColor("#94A3B8"))
                painter.drawText(txt_r, Qt.AlignmentFlag.AlignCenter, self._tpl(str(it.get("label") or f"页签{i + 1}")))
                cx += tw + 4.0

        elif wtype == "grid":
            cols = max(1, int(props.get("cols", 3) or 3))
            cards = pdata[bind_key] if (bind_key and isinstance(pdata.get(bind_key), list)) else (props.get("cards") or [])
            def_cbg = str(props.get("card_bg_texture") or "").strip()
            def_bbg = str(props.get("btn_bg_texture") or "").strip()
            gap = 8.0
            cw_c = max(40.0, (self._w - gap * (cols - 1)) / cols)
            ch_c = max(48.0, float(props.get("card_h", 116) or 116))
            for idx, c in enumerate(cards):
                if not isinstance(c, dict):
                    continue
                r_i, c_i = divmod(idx, cols)
                cr = QRectF(c_i * (cw_c + gap), r_i * (ch_c + gap), cw_c, ch_c)
                if cr.bottom() > self._h + 24:
                    break
                ac = _parse_qcolor(str(c.get("accent_color") or "#D9A844"), "#D9A844")
                c_tex = str(c.get("bg_texture") or def_cbg).strip()
                c_pix = self._tex_cache.get_pixmap(c_tex) if c_tex else None
                if c_pix is not None and not c_pix.isNull():
                    _draw_pixmap_9slice(
                        painter, cr, c_pix,
                        bg_slice=c.get("bg_slice") if c.get("bg_texture") else props.get("card_bg_slice"),
                        bg_slice_px=c.get("bg_slice_px") if c.get("bg_texture") else props.get("card_bg_slice_px"),
                        bg_uv=c.get("bg_uv"),
                    )
                else:
                    painter.fillRect(cr, QColor(18, 22, 30, 230))
                    painter.fillRect(QRectF(cr.left(), cr.top(), cw_c, 3.0), ac)
                    painter.setPen(QPen(ac, 1.0))
                    painter.drawRect(cr.adjusted(0.5, 0.5, -0.5, -0.5))

                top_off = 8.0
                ban_p = str(c.get("banner") or "").strip()
                ban_pix = self._tex_cache.get_pixmap(ban_p) if ban_p else None
                if ban_pix is not None and not ban_pix.isNull():
                    ban_r = QRectF(cr.left() + 4.0, cr.top() + 4.0, max(12.0, cw_c - 8.0), 22.0)
                    _draw_pixmap_9slice(painter, ban_r, ban_pix)
                    top_off = 6.0

                left_off = 8.0
                ic_p = str(c.get("icon") or "").strip()
                ic_pix = self._tex_cache.get_pixmap(ic_p) if ic_p else None
                if ic_pix is not None and not ic_pix.isNull():
                    ics = min(40.0, max(24.0, ch_c - 44.0))
                    ic_r = QRectF(cr.left() + 8.0, cr.top() + (28.0 if ban_pix else 10.0), ics, ics)
                    painter.drawPixmap(ic_r, ic_pix, QRectF(0, 0, ic_pix.width(), ic_pix.height()))
                    painter.setPen(QPen(ac, 1.2))
                    painter.drawRect(ic_r)
                    left_off = 14.0 + ics

                painter.setPen(_parse_qcolor(str(c.get("title_color") or "#FFE066"), "#FFE066"))
                painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
                painter.drawText(cr.adjusted(left_off, top_off, -8, -8), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, self._tpl(str(c.get("title") or "")))
                sub_s = self._tpl(str(c.get("subtitle") or ""))
                desc_top = top_off + 20.0
                if sub_s:
                    painter.setPen(_parse_qcolor(str(c.get("sub_color") or "#66FFCC"), "#66FFCC"))
                    painter.setFont(QFont("Microsoft YaHei UI", 8))
                    painter.drawText(cr.adjusted(left_off, desc_top, -8, -28), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, sub_s)
                    desc_top += 15.0
                painter.setPen(QColor("#94A3B8"))
                painter.setFont(QFont("Microsoft YaHei UI", 8))
                painter.drawText(cr.adjusted(left_off, desc_top, -8, -30), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, self._tpl(str(c.get("desc") or "")))
                br = QRectF(cr.left() + 8, cr.bottom() - 28, max(24.0, cw_c - 16), 22.0)
                cb_tex = str(c.get("btn_bg_texture") or def_bbg).strip()
                cb_pix = self._tex_cache.get_pixmap(cb_tex) if cb_tex else None
                if cb_pix is not None and not cb_pix.isNull():
                    _draw_pixmap_9slice(painter, br, cb_pix)
                else:
                    painter.fillRect(br, _parse_qcolor(str(c.get("btn_color") or "#2D4A38"), "#2D4A38"))
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold))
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

        # 参考叠层徽标（只读垫底/置顶参考布局）
        if self._is_reference and self._ref_label and wtype in CONTAINER_TYPES and not self.node.get("parent"):
            painter.setOpacity(0.95)
            rb = QRectF(4.0, 4.0, min(self._w - 8.0, 160.0), 18.0)
            painter.fillRect(rb, QColor(14, 116, 144, 210))
            painter.setPen(QColor("#E0F2FE"))
            painter.setFont(QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold))
            painter.drawText(rb.adjusted(4, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, f"参考: {self._ref_label}")
            painter.setPen(QPen(QColor(34, 211, 238, 180), 1.4, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))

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

        # 选中高亮框与缩放手柄统一由 UIDesignerCanvasView.drawForeground 顶层绘制（永不被子控件/上层控件遮挡）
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
        self._pan_start_hval: int = 0
        self._pan_start_vval: int = 0
        self._guide_v: List[Tuple[float, float, float]] = []  # (x, y1, y2)
        self._guide_h: List[Tuple[float, float, float]] = []  # (y, x1, x2)
        self._guide_badges: List[Tuple[float, float, str]] = []  # (x, y, text)
        self._audit_issues: List[Dict[str, Any]] = []
        self._resizing_item: Optional[UIWidgetGraphicsItem] = None
        self._hover_handle: Optional[Tuple[str, str]] = None
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.BoundingRectViewportUpdate)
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

    def set_zoom(self, z: float, *, anchor_viewport_pos: Optional[QPointF] = None) -> None:
        new_z = max(0.20, min(4.0, float(z)))
        if abs(new_z - self._zoom) < 1e-6 and anchor_viewport_pos is not None:
            return
        if anchor_viewport_pos is not None:
            # 精确锁定鼠标光标指向的场景坐标（不调用 resetTransform，彻底消除滚轮缩放 70px 漂移）
            old_scene_pt = self.mapToScene(anchor_viewport_pos.toPoint())
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
            ratio = new_z / max(1e-6, self._zoom)
            self._zoom = new_z
            self.scale(ratio, ratio)
            new_vp_pt = self.mapFromScene(old_scene_pt)
            delta = new_vp_pt - anchor_viewport_pos.toPoint()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() + delta.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() + delta.y()))
        else:
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
            self._zoom = new_z
            self.resetTransform()
            self.scale(self._zoom, self._zoom)
        self.zoomChanged.emit(self._zoom)

    def fit_canvas(self) -> None:
        vw = self.viewport().width()
        vh = self.viewport().height()
        if vw < 120 or vh < 120:
            return
        z = min(vw / (CANVAS_W + 64.0), vh / (CANVAS_H + 64.0))
        self.set_zoom(max(0.20, min(4.0, z)))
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
        # 按住物理滚轮（中键）平移期间忽略误触的滚轮刻度，防止画布突然缩放并把平移基准拉回原位！
        if self._panning:
            event.accept()
            return
        delta = event.angleDelta().y()
        if delta != 0:
            factor = 1.12 if delta > 0 else (1.0 / 1.12)
            self.set_zoom(self._zoom * factor, anchor_viewport_pos=event.position())
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = True
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            if not self._panning:
                self.viewport().unsetCursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def _end_pan(self) -> None:
        self._panning = False
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        if self._space_held:
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.viewport().unsetCursor()

    def _active_resize_target(self) -> Optional[UIWidgetGraphicsItem]:
        sc = self.scene()
        if sc is None:
            return None
        sel = [it for it in sc.selectedItems() if isinstance(it, UIWidgetGraphicsItem) and not it._is_reference]
        if len(sel) == 1 and not sel[0].node.get("locked", False):
            return sel[0]
        return None

    def _hit_selected_handle(self, scene_pos: QPointF) -> Tuple[Optional[UIWidgetGraphicsItem], Optional[str]]:
        target = self._active_resize_target()
        if target is None:
            return None, None
        h = target.hit_handle_at(target.mapFromScene(scene_pos), self._zoom)
        return (target, h) if h is not None else (None, None)

    @staticmethod
    def _cursor_for_handle(h: Optional[str]) -> Optional[Qt.CursorShape]:
        if h in ("tl", "br"):
            return Qt.CursorShape.SizeFDiagCursor
        if h in ("tr", "bl"):
            return Qt.CursorShape.SizeBDiagCursor
        if h in ("t", "b"):
            return Qt.CursorShape.SizeVerCursor
        if h in ("l", "r"):
            return Qt.CursorShape.SizeHorCursor
        return None

    def _end_handle_resize_view(self) -> None:
        if self._resizing_item is not None:
            try:
                self._resizing_item.end_handle_resize()
            except RuntimeError:
                pass
            self._resizing_item = None
            if not self._panning:
                self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            self.viewport().update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton or (self._space_held and event.button() == Qt.MouseButton.LeftButton):
            self.setFocus()
            self._panning = True
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            # 使用 globalPosition 作为拖拽基准，不受视口边界或子控件坐标系抖动影响
            self._pan_start = QPointF(event.globalPosition())
            self._pan_start_hval = int(self.horizontalScrollBar().value())
            self._pan_start_vval = int(self.verticalScrollBar().value())
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        # 顶层优先拦截选中控件的缩放手柄，彻底避免被子控件、上层控件或框选抢走点击
        if event.button() == Qt.MouseButton.LeftButton:
            sp = self.mapToScene(event.position().toPoint())
            target, h = self._hit_selected_handle(sp)
            if target is not None and h is not None:
                self.setFocus()
                self._resizing_item = target
                self._hover_handle = (target.widget_id, h)
                self.setDragMode(QGraphicsView.DragMode.NoDrag)
                target.begin_handle_resize(h, sp)
                cur = self._cursor_for_handle(h)
                if cur is not None:
                    self.viewport().setCursor(cur)
                self.viewport().update()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        sp = self.mapToScene(event.position().toPoint())
        self.cursorMovedScene.emit(sp.x(), sp.y())
        if self._resizing_item is not None:
            if not (event.buttons() & Qt.MouseButton.LeftButton):
                self._end_handle_resize_view()
            else:
                try:
                    self._resizing_item.update_handle_resize(sp)
                except RuntimeError:
                    self._resizing_item = None
                    self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
                self.viewport().update()
                event.accept()
                return
        if self._panning:
            btns = event.buttons()
            still_pan = bool(btns & Qt.MouseButton.MiddleButton) or (
                self._space_held and bool(btns & Qt.MouseButton.LeftButton)
            )
            if not still_pan:
                self._end_pan()
            else:
                d = event.globalPosition() - self._pan_start
                self.horizontalScrollBar().setValue(int(round(self._pan_start_hval - d.x())))
                self.verticalScrollBar().setValue(int(round(self._pan_start_vval - d.y())))
                event.accept()
                return
        elif event.buttons() == Qt.MouseButton.NoButton and not self._space_held:
            target, h = self._hit_selected_handle(sp)
            new_hover = (target.widget_id, h) if (target is not None and h is not None) else None
            if new_hover != self._hover_handle:
                self._hover_handle = new_hover
                cur = self._cursor_for_handle(h)
                if cur is not None:
                    self.viewport().setCursor(cur)
                else:
                    self.viewport().unsetCursor()
                self.viewport().update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._resizing_item is not None and event.button() == Qt.MouseButton.LeftButton:
            self._end_handle_resize_view()
            event.accept()
            return
        if self._panning and event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton):
            self._end_pan()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def focusOutEvent(self, event) -> None:
        self._space_held = False
        if self._resizing_item is not None:
            self._end_handle_resize_view()
        if self._panning:
            self._end_pan()
        super().focusOutEvent(event)

    def contextMenuEvent(self, event) -> None:
        sp = self.mapToScene(event.pos())
        self.contextMenuRequested.emit(sp, event.globalPos())
        event.accept()

    def set_audit_issues(self, issues: List[Dict[str, Any]]) -> None:
        self._audit_issues = list(issues or [])
        self.viewport().update()

    def clear_audit_issues(self) -> None:
        if self._audit_issues:
            self._audit_issues = []
            self.viewport().update()

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        super().drawForeground(painter, rect)
        sc = self.scene()
        sel_items = [
            it for it in (sc.selectedItems() if sc is not None else [])
            if isinstance(it, UIWidgetGraphicsItem) and not it._is_reference
        ]
        if not sel_items and not self._guide_v and not self._guide_h and not self._guide_badges and not self._audit_issues:
            return
        painter.save()
        inv_z = 1.0 / max(0.20, self._zoom)

        # 顶层绘制选中框与 Figma 风格缩放手柄（恒定 8px 屏幕尺寸，悬停高亮，永不被子控件遮挡）
        if sel_items:
            pen_sel = QPen(QColor("#38BDF8"), max(1.0, 1.5 * inv_z), Qt.PenStyle.DashLine)
            for it in sel_items:
                p0 = it.pos()
                srect = QRectF(p0.x(), p0.y(), it._w, it._h)
                painter.setPen(pen_sel)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(srect.adjusted(-0.5 * inv_z, -0.5 * inv_z, 0.5 * inv_z, 0.5 * inv_z))

            if len(sel_items) == 1 and not sel_items[0].node.get("locked", False):
                target = sel_items[0]
                p0 = target.pos()
                vis_hs = 8.0 * inv_z
                half_v = vis_hs * 0.5
                active_h = target._resize_handle or (
                    self._hover_handle[1]
                    if (self._hover_handle is not None and self._hover_handle[0] == target.widget_id)
                    else None
                )
                for hk, (px, py) in target.handle_points(self._zoom).items():
                    cx, cy = p0.x() + px, p0.y() + py
                    is_hot = (hk == active_h)
                    hs_draw = (10.0 * inv_z) if is_hot else vis_hs
                    hd = hs_draw * 0.5
                    if is_hot:
                        painter.setPen(QPen(QColor("#FFFFFF"), max(1.0, 1.5 * inv_z)))
                        painter.setBrush(QBrush(QColor("#0EA5E9")))
                    else:
                        painter.setPen(QPen(QColor("#0284C7"), max(1.0, 1.35 * inv_z)))
                        painter.setBrush(QBrush(QColor("#FFFFFF")))
                    painter.drawRect(QRectF(cx - hd, cy - hd, hs_draw, hs_draw))
        if self._audit_issues:
            kind_lbl = {
                "out_of_bounds": "越界",
                "parent_overflow": "超出父框",
                "overlap": "碰撞重叠",
                "ref_overlap": "挡参考层",
            }
            painter.setFont(QFont("Microsoft YaHei UI", max(8, int(round(9 * inv_z))), QFont.Weight.Bold))
            for iss in self._audit_issues:
                rr = iss.get("rect")
                if not isinstance(rr, (list, tuple)) or len(rr) < 4:
                    continue
                qrect = QRectF(float(rr[0]), float(rr[1]), max(4.0, float(rr[2])), max(4.0, float(rr[3])))
                kind = str(iss.get("kind") or "overlap")
                col = QColor("#EF4444") if kind in ("out_of_bounds", "parent_overflow") else (
                    QColor("#F97316") if kind == "ref_overlap" else QColor("#FB7185")
                )
                painter.fillRect(qrect, QColor(col.red(), col.green(), col.blue(), 46))
                painter.setPen(QPen(col, max(1.6, 2.2 * inv_z), Qt.PenStyle.SolidLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(qrect)
                tag_txt = kind_lbl.get(kind, "警告")
                tw = (len(tag_txt) * 11 + 10) * inv_z
                th = 16 * inv_z
                tr = QRectF(qrect.left(), max(0.0, qrect.top() - th), tw, th)
                painter.fillRect(tr, col)
                painter.setPen(QColor("#FFFFFF"))
                painter.drawText(tr, Qt.AlignmentFlag.AlignCenter, tag_txt)
        if self._guide_v or self._guide_h or self._guide_badges:
            pen = QPen(QColor("#F43F5E"), max(1.0, 1.5 / max(0.25, self._zoom)), Qt.PenStyle.DashLine)
            painter.setPen(pen)
            for gx, y1, y2 in self._guide_v:
                painter.drawLine(QPointF(gx, y1), QPointF(gx, y2))
            for gy, x1, x2 in self._guide_h:
                painter.drawLine(QPointF(x1, gy), QPointF(x2, gy))
            if self._guide_badges:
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
    """将图片归档到项目 assets/ui/（若已在项目 assets/ 或 src/assets/ 内则直接返回相对路径），确保打包与跨机不丢图。"""
    src = Path(src_path)
    if project_root is None:
        return str(src)
    proj_res = Path(project_root).resolve()
    assets_root = proj_res / "assets"
    src_assets_root = proj_res / "src" / "assets"
    try:
        rel_in_assets = src.resolve().relative_to(assets_root)
        return "assets/" + str(rel_in_assets).replace("\\", "/")
    except Exception:
        pass
    try:
        rel_in_src_assets = src.resolve().relative_to(src_assets_root)
        return "src/assets/" + str(rel_in_src_assets).replace("\\", "/")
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
        exts = {".png", ".blp", ".jpg", ".jpeg", ".tga"}
        entries: List[Tuple[str, Path]] = []
        seen_rel: set[str] = set()
        for prefix, folder in (
            ("assets/", self._project_root / "assets"),
            ("src/assets/", self._project_root / "src" / "assets"),
        ):
            if not folder.is_dir():
                continue
            for p in sorted((f for f in folder.rglob("*") if f.is_file() and f.suffix.lower() in exts), key=lambda x: str(x).lower()):
                rel = prefix + str(p.relative_to(folder)).replace("\\", "/")
                if rel not in seen_rel:
                    seen_rel.add(rel)
                    entries.append((rel, p))
        for rel, p in entries[:400]:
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


# ── 支持拖拽管理父子级与 Z 序的层级大纲树 ────────────────────────────────────

class _HierarchyTreeWidget(QTreeWidget):
    """层级大纲树：支持单选/多选拖拽到任意控件内部建立父子级、拖到上/下方调序或拖到空白区升至顶层。"""

    hierarchyDropped = Signal(list, str, str)  # (dragged_ids, target_id, mode: "on"|"above"|"below"|"root")

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def _collect_topmost_selected_ids(self) -> List[str]:
        sel_items = set(self.selectedItems())
        if not sel_items:
            return []
        ordered: List[str] = []

        def _walk(item: QTreeWidgetItem) -> None:
            if item in sel_items:
                wid = str(item.data(0, Qt.ItemDataRole.UserRole) or "")
                if wid:
                    ordered.append(wid)
                return  # 父级已被选中，子级随整棵子树一并移动
            for i in range(item.childCount()):
                _walk(item.child(i))

        for i in range(self.topLevelItemCount()):
            _walk(self.topLevelItem(i))
        return ordered

    def dropEvent(self, event) -> None:
        dragged_ids = self._collect_topmost_selected_ids()
        if not dragged_ids:
            event.ignore()
            return
        pt = event.position().toPoint() if hasattr(event, "position") else event.pos()
        target_item = self.itemAt(pt)
        pos_ind = self.dropIndicatorPosition()
        if target_item is None or pos_ind == QAbstractItemView.DropIndicatorPosition.OnViewport:
            target_id = ""
            mode = "root"
        else:
            target_id = str(target_item.data(0, Qt.ItemDataRole.UserRole) or "")
            if pos_ind == QAbstractItemView.DropIndicatorPosition.OnItem:
                mode = "on"
            elif pos_ind == QAbstractItemView.DropIndicatorPosition.AboveItem:
                mode = "above"
            else:
                mode = "below"
        # 不让 Qt 直接篡改视图节点，交由文档模型统一完成防环、保坐标与重建
        event.ignore()
        self.hierarchyDropped.emit(dragged_ids, target_id, mode)


# ── 主页面：QtUIDesignerPage ───────────────────────────────────────────────

class QtUIDesignerPage(QWidget):
    """PY作图小助手 可视化 UI 设计器主页面。"""

    _live_status_sig = Signal(bool, str)
    _live_ack_sig = Signal(dict)

    def __init__(
        self,
        get_cfg: Optional[Callable[[], StudioConfig]] = None,
        on_log: Optional[Callable[[str, str], None]] = None,
        on_jump_to_blueprint_ui_event: Optional[Callable[[str, str], None]] = None,
        on_saved: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._get_cfg = get_cfg
        self._on_log = on_log
        self._on_jump_to_blueprint_ui_event = on_jump_to_blueprint_ui_event
        self._on_saved = on_saved
        self._cfg: Optional[StudioConfig] = None
        self._layouts_dir: Optional[Path] = None
        self._current_file: Optional[Path] = None
        self._doc: Dict[str, Any] = create_template_doc("blank", "custom_panel", "自定义面板")
        self._dirty: bool = False
        self._undo_stack: List[Dict[str, Any]] = []
        self._redo_stack: List[Dict[str, Any]] = []
        self._last_edit_key = None
        self._last_edit_at = 0.0
        self._clipboard_node: Optional[Dict[str, Any]] = None
        self._clipboard_nodes: List[Dict[str, Any]] = []
        self._items_by_id: Dict[str, UIWidgetGraphicsItem] = {}
        self._selected_id: str = ""
        self._selected_ids: List[str] = []
        self._collapsed_ids: set[str] = set()
        self._rebuilding_ui: bool = False
        self._suppress_watcher: bool = False
        self._drag_undo_pushed: bool = False
        self._drag_snap_cache: Optional[Tuple[str, List[Tuple[float, float, float]], List[Tuple[float, float, float]]]] = None
        self._proj_events_cache: Tuple[float, str, List[Tuple[str, str]]] = (0.0, "", [])
        self._grid_snap_step: int = 8
        self._ref_layout_files: List[Path] = []
        self._ref_docs_cache: List[Dict[str, Any]] = []
        self._ref_opacity: float = 0.55
        self._ref_on_top: bool = False
        self._audit_enabled: bool = False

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
        self._watch_debounce.setInterval(300)
        self._watch_debounce.timeout.connect(self._handle_external_change)

        self._asset_snapshot: Dict[str, Tuple[int, int]] = {}
        self._layout_snapshot: Dict[str, Tuple[int, int]] = {}
        self._asset_poll_timer = QTimer(self)
        self._asset_poll_timer.setInterval(3000)
        self._asset_poll_timer.timeout.connect(self._poll_external_changes)
        self._asset_poll_timer.start()

        self._build_ui()
        self._rebuild_scene_and_tree()

    # ── UI 构建 ──────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        # 外部变更冲突横幅（默认隐藏，暗/浅双主题高对比度）
        self.conflict_bar = QFrame()
        self.conflict_bar.setObjectName("ConflictBar")
        self.conflict_bar.setVisible(False)
        self.conflict_bar.setStyleSheet(
            "QFrame#ConflictBar { background: rgba(245, 158, 11, 0.22); border: 1px solid rgba(245, 158, 11, 0.75); border-radius: 8px; }"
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

        btn_pull_scene = QPushButton("📥 抓局内")
        btn_pull_scene.setToolTip("从运行中的魔兽 (15679) 直接抓回当前 imgui_overlay 全部实时窗口到设计器")
        btn_pull_scene.clicked.connect(self._on_pull_live_scene)
        top_lay.addWidget(btn_pull_scene)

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

        # P2-8: 多布局叠层参考菜单
        self.btn_ref_overlay = QPushButton("📑 叠层参考")
        self.btn_ref_overlay.setToolTip("叠加项目内其他 .ui.json 作为只读参考底图（如垫底主 HUD / Boss 条审计弹窗遮挡）")
        self.ref_overlay_menu = QMenu(self)
        self.ref_overlay_menu.aboutToShow.connect(self._refresh_ref_overlay_menu)
        self.btn_ref_overlay.setMenu(self.ref_overlay_menu)
        top_row2.addWidget(self.btn_ref_overlay)

        # P2-9: 一键碰撞重叠 / 越界红框审计
        self.btn_audit = QPushButton("🔍 碰撞/越界检测")
        self.btn_audit.setCheckable(True)
        self.btn_audit.setToolTip("一键高亮检测画布越界、父容器溢出、同级重叠及与参考叠层的遮挡碰撞")
        self.btn_audit.setStyleSheet(
            "QPushButton { padding: 3px 9px; border-radius: 6px; }"
            "QPushButton:checked { background: #DC2626; color: #FFFFFF; border: 1px solid #B91C1C; font-weight: 600; }"
        )
        self.btn_audit.toggled.connect(self._on_audit_toggled)
        top_row2.addWidget(self.btn_audit)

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
        basic_tab.setObjectName("TransparentHost")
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
        self.prefab_host.setObjectName("TransparentHost")
        self.prefab_vbox = QVBoxLayout(self.prefab_host)
        self.prefab_vbox.setContentsMargins(4, 4, 4, 4)
        self.prefab_vbox.setSpacing(6)
        prefab_scroll.setWidget(self.prefab_host)
        self.toolbox_tabs.addTab(prefab_scroll, "📦 预制控件")
        self._rebuild_prefab_tab()

        left_lay.addWidget(self.toolbox_tabs)

        tree_hdr = QHBoxLayout()
        tlbl = QLabel("📑 层级大纲（上=前 · 可拖拽父子）")
        tlbl.setStyleSheet("font-weight: 700; border: none; background: transparent;")
        tree_hdr.addWidget(tlbl)
        tree_hdr.addStretch(1)
        btn_show_all = QPushButton("👁 全显")
        btn_show_all.setToolTip("一键显示所有已隐藏的控件")
        btn_show_all.setMinimumWidth(0)
        btn_show_all.setStyleSheet("QPushButton { padding: 1px 6px; font-size: 11px; }")
        btn_show_all.clicked.connect(self.show_all_widgets)
        tree_hdr.addWidget(btn_show_all)
        left_lay.addLayout(tree_hdr)

        tree_ops = QHBoxLayout()
        tree_ops.setSpacing(3)
        for lbl, tip, fn in (
            ("显隐", "切换选中控件显示/隐藏 (Ctrl+H)", self.toggle_selected_visibility),
            ("置顶", "置于最前（最高优先级）", lambda: self._move_selected_order(999)),
            ("上移", "前移一层（提高优先级）", lambda: self._move_selected_order(1)),
            ("下移", "后移一层（降低优先级）", lambda: self._move_selected_order(-1)),
            ("置底", "置于最后（最低优先级）", lambda: self._move_selected_order(-999)),
            ("删除", "删除选中控件 (Delete)", self.delete_selected),
        ):
            tb = QPushButton(lbl)
            tb.setToolTip(tip)
            tb.setMinimumWidth(0)
            tb.setStyleSheet("QPushButton { padding: 2px 3px; font-size: 11px; }")
            tb.clicked.connect(fn)
            tree_ops.addWidget(tb, 1)
        left_lay.addLayout(tree_ops)

        self.tree = _HierarchyTreeWidget()
        self.tree.setHeaderLabels(["控件", "显", "类型"])
        self.tree.setColumnWidth(0, 122)
        self.tree.setColumnWidth(1, 28)
        self.tree.itemSelectionChanged.connect(self._on_tree_selection_changed)
        self.tree.itemClicked.connect(self._on_tree_item_clicked)
        self.tree.itemCollapsed.connect(self._on_tree_item_collapsed)
        self.tree.itemExpanded.connect(self._on_tree_item_expanded)
        self.tree.hierarchyDropped.connect(self._on_tree_hierarchy_dropped)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_tree_context_menu)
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
        # 留出充裕的画布四周工作区，确保最小 20% 缩放或适配画布下鼠标中键/空格拖拽平移都有充裕自由空间
        self.scene.setSceneRect(-2800, -2200, CANVAS_W + 5600, CANVAS_H + 4400)
        self.scene.selectionChanged.connect(self._on_scene_selection_changed)
        self.canvas_view = UIDesignerCanvasView(self.scene, self)
        self.canvas_view.centerOn(CANVAS_W / 2.0, CANVAS_H / 2.0)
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
        self.insp_host.setObjectName("TransparentHost")
        self.insp_layout = QVBoxLayout(self.insp_host)
        self.insp_layout.setContentsMargins(8, 8, 10, 10)
        self.insp_layout.setSpacing(6)
        self.insp_layout.addStretch(1)
        insp_scroll.setWidget(self.insp_host)
        right_tabs.addTab(insp_scroll, "🎛 属性")

        # Tab 2: 模拟数据（实时驱动动态变量与显隐条件）
        mock_tab = QWidget()
        mock_tab.setObjectName("TransparentHost")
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
        self.mock_host.setObjectName("TransparentHost")
        self.mock_layout = QVBoxLayout(self.mock_host)
        self.mock_layout.setContentsMargins(2, 2, 2, 2)
        self.mock_layout.setSpacing(6)
        self.mock_layout.addStretch(1)
        mock_scroll.setWidget(self.mock_host)
        mock_outer.addWidget(mock_scroll, 1)
        right_tabs.addTab(mock_tab, "🧪 模拟数据")

        # Tab 3: 源码与数据
        code_tab = QWidget()
        code_tab.setObjectName("TransparentHost")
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
        if self._dirty and not force:
            return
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
            # 刷新画布视口，彻底消除切图/删改/改字号后的残影
            self.scene.update()
            self.canvas_view.viewport().update()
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
            self._last_edit_key = None
            self._redo_stack.clear()
            self._selected_id = ""
            self._selected_ids = []
            self._set_dirty(False)
            self.conflict_bar.setVisible(False)
            self._load_tree_collapse_state()
            self._rebuild_scene_and_tree()
            self._rewatch_files()
            self._schedule_live_push()
        except Exception as exc:
            QMessageBox.warning(self, "加载失败", f"无法解析 {path.name}:\n{exc}")

    def _reload_current_from_disk(self) -> None:
        self.conflict_bar.setVisible(False)
        self._tex_cache.invalidate()
        self._proj_events_cache = (0.0, "", [])
        if self._current_file is not None and self._current_file.is_file():
            self._load_file(self._current_file)
        else:
            self._refresh_file_list(select_first=True)
        self._asset_snapshot, _ = self._scan_ui_assets_and_dirs()
        self._layout_snapshot = self._scan_layout_snapshot()

    def _scan_ui_assets_and_dirs(self) -> Tuple[Dict[str, Tuple[int, int]], List[str]]:
        """扫描项目 assets/、src/assets/ 与地图 resource/ 下的 UI 贴图与模型文件及子目录。"""
        snap: Dict[str, Tuple[int, int]] = {}
        dirs: List[str] = []
        if self._cfg is None or not self._cfg.project_path:
            return snap, dirs
        proj = Path(self._cfg.project_path)
        roots: List[Path] = [proj / "assets", proj / "src" / "assets"]
        map_lni = getattr(self._cfg, "map_lni_dir", None)
        if map_lni:
            roots.append(Path(map_lni) / "resource")
        exts = {".png", ".blp", ".tga", ".jpg", ".jpeg", ".dds", ".mdx", ".mdl"}
        seen: set[str] = set()
        for root in roots:
            if not root.is_dir():
                continue
            stack: List[str] = [str(root)]
            while stack:
                cur_d = stack.pop()
                if cur_d in seen:
                    continue
                seen.add(cur_d)
                if len(dirs) < 256:
                    dirs.append(cur_d)
                try:
                    with os.scandir(cur_d) as it:
                        for ent in it:
                            name = ent.name
                            if name.startswith(".") or name == "__pycache__":
                                continue
                            if ent.is_dir(follow_symlinks=False):
                                stack.append(ent.path)
                            elif ent.is_file(follow_symlinks=False):
                                _, ext = os.path.splitext(name)
                                if ext.lower() in exts:
                                    try:
                                        st = ent.stat(follow_symlinks=False)
                                        snap[ent.path] = (st.st_mtime_ns, st.st_size)
                                    except OSError:
                                        continue
                except OSError:
                    continue
        return snap, dirs

    def _scan_layout_snapshot(self) -> Dict[str, Tuple[int, int]]:
        snap: Dict[str, Tuple[int, int]] = {}
        if self._layouts_dir is None or not self._layouts_dir.is_dir():
            return snap
        try:
            for p in self._layouts_dir.glob("*.ui.json"):
                if p.is_file():
                    try:
                        st = p.stat()
                        snap[str(p)] = (st.st_mtime_ns, st.st_size)
                    except OSError:
                        continue
        except OSError:
            pass
        return snap

    def _rewatch_files(self, asset_dirs: Optional[List[str]] = None) -> None:
        want_dirs: set[str] = set()
        want_files: set[str] = set()
        if self._layouts_dir is not None and self._layouts_dir.is_dir():
            want_dirs.add(str(self._layouts_dir))
        if asset_dirs is None:
            self._asset_snapshot, asset_dirs = self._scan_ui_assets_and_dirs()
        want_dirs.update(asset_dirs)
        if self._current_file is not None and self._current_file.is_file():
            want_files.add(str(self._current_file))

        old_dirs = set(self._watcher.directories())
        rem_dirs = list(old_dirs - want_dirs)
        add_dirs = list(want_dirs - old_dirs)
        if rem_dirs:
            self._watcher.removePaths(rem_dirs)
        if add_dirs:
            self._watcher.addPaths(add_dirs)

        old_files = set(self._watcher.files())
        rem_files = list(old_files - want_files)
        add_files = list(want_files - old_files)
        if rem_files:
            self._watcher.removePaths(rem_files)
        if add_files:
            self._watcher.addPaths(add_files)
        self._layout_snapshot = self._scan_layout_snapshot()

    def _on_external_fs_event(self, _path: str) -> None:
        if self._suppress_watcher:
            return
        self._watch_debounce.start()

    def _poll_external_changes(self) -> None:
        if not self.isVisible() or self._suppress_watcher:
            return
        if self._drag_undo_pushed or QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return
        self._handle_external_change(from_poll=True)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._proj_events_cache = (0.0, "", [])
        if not self._suppress_watcher:
            self._handle_external_change(from_poll=True)
        if not getattr(self, "_did_initial_fit", False):
            self._did_initial_fit = True
            QTimer.singleShot(50, self.canvas_view.fit_canvas)

    def _hot_refresh_ui_assets(self, changed_names: List[str]) -> None:
        """无损热重载 UI 贴图/模型缓存并重绘画布（不丢失未保存布局编辑）。"""
        self._tex_cache.invalidate()
        for it in self.scene.items():
            it.update()
        self.scene.update()
        self.canvas_view.viewport().update()
        if self._live_enabled:
            self._schedule_live_push()
        if self._on_log and changed_names:
            preview = ", ".join(changed_names[:4]) + ("..." if len(changed_names) > 4 else "")
            self._on_log("INFO", f"检测到外部更新了 UI 资源（{preview}），已实时刷新画布贴图。")

    def _handle_external_change(self, from_poll: bool = False) -> bool:
        if self._suppress_watcher:
            return False

        # 1. 先检查外部 UI 图片/模型资源变更（即使布局有未保存改动也安全原地刷新贴图）
        asset_changed = False
        cur_assets, asset_dirs = self._scan_ui_assets_and_dirs()
        if cur_assets != self._asset_snapshot:
            changed_assets = [
                k for k in (set(cur_assets.keys()) | set(self._asset_snapshot.keys()))
                if cur_assets.get(k) != self._asset_snapshot.get(k)
            ]
            self._asset_snapshot = cur_assets
            if changed_assets:
                asset_changed = True
                names = sorted({Path(p).name for p in changed_assets})
                self._hot_refresh_ui_assets(names)

        # 2. 再检查 src/ui_layouts/*.ui.json 外部布局变更
        cur_layouts = self._scan_layout_snapshot()
        layouts_changed = cur_layouts != self._layout_snapshot
        if layouts_changed:
            changed_layouts = [
                k for k in (set(cur_layouts.keys()) | set(self._layout_snapshot.keys()))
                if cur_layouts.get(k) != self._layout_snapshot.get(k)
            ]
            self._layout_snapshot = cur_layouts
            cur_f_str = str(self._current_file) if self._current_file is not None else ""
            ref_resolved = {p.resolve() for p in self._ref_layout_files if p.is_file()}
            ref_hit = any(Path(cp).resolve() in ref_resolved for cp in changed_layouts if Path(cp).is_file())
            if cur_f_str and cur_f_str in changed_layouts and self._current_file is not None and self._current_file.is_file():
                if self._dirty:
                    self.conflict_bar.setVisible(True)
                    if ref_hit:
                        self._rebuild_scene_and_tree()
                    self._rewatch_files(asset_dirs=asset_dirs)
                else:
                    self._load_file(self._current_file)
            else:
                # 仅非当前布局变动（如叠层参考底图更新或新增/删除布局）：无损更新参考底图与文件列表，不覆盖当前未保存编辑
                if ref_hit:
                    self._rebuild_scene_and_tree()
                    if self._on_log:
                        self._on_log("INFO", "检测到叠层参考布局已更新，已实时重绘参考底图。")
                if not self._dirty:
                    self._refresh_file_list(
                        select_path=self._current_file if (self._current_file and self._current_file.is_file()) else None,
                        select_first=(self._current_file is None),
                    )
                else:
                    # 保留未保存编辑，仅静默刷新下拉列表选项
                    self._rebuilding_ui = True
                    try:
                        cur_data = str(self._current_file) if self._current_file else ""
                        self.file_combo.clear()
                        files = sorted(self._layouts_dir.glob("*.ui.json")) if (self._layouts_dir and self._layouts_dir.is_dir()) else []
                        for f in files:
                            self.file_combo.addItem(f.name, str(f))
                        if not files:
                            self.file_combo.addItem("(暂无布局，点击「新建」创建)", "")
                        elif cur_data:
                            for i in range(self.file_combo.count()):
                                if self.file_combo.itemData(i) == cur_data:
                                    self.file_combo.setCurrentIndex(i)
                                    break
                    finally:
                        self._rebuilding_ui = False
                self._rewatch_files(asset_dirs=asset_dirs)
            return True

        if asset_changed:
            self._rewatch_files(asset_dirs=asset_dirs)
            return True

        # 来自文件监听器信号（非轮询）且资源未变时，按传统方式处理当前布局外部变更（兼容同秒同大小覆写）
        if not from_poll:
            if self._current_file is not None and self._current_file.is_file():
                if self._dirty:
                    self.conflict_bar.setVisible(True)
                    self._rewatch_files(asset_dirs=asset_dirs)
                else:
                    self._load_file(self._current_file)
                return True
        return False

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
            if self._on_saved is not None:
                try:
                    self._on_saved()
                except Exception:
                    pass
            return True
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"写入 {self._current_file} 失败:\n{exc}")
            return False
        finally:
            QTimer.singleShot(250, lambda: setattr(self, "_suppress_watcher", False))

    def _set_dirty(self, dirty: bool) -> None:
        self._dirty = bool(dirty)
        self.btn_save.setText("💾 保存*" if self._dirty else "💾 保存")

    def _push_edit_undo(self, wids: List[str], section: str, key: str, value: Any) -> None:
        if isinstance(value, bool):
            self._push_undo()
            return
        edit_key = (id(self._doc), tuple(sorted(wids)), section, key)
        now = time.monotonic()
        if self._last_edit_key != edit_key or now - self._last_edit_at >= 0.5:
            self._push_undo()
        self._last_edit_key = edit_key
        self._last_edit_at = now

    def _push_undo(self) -> None:
        self._last_edit_key = None
        self._undo_stack.append(copy.deepcopy(self._doc))
        if len(self._undo_stack) > 60:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self) -> None:
        self._last_edit_key = None
        if not self._undo_stack:
            return
        self._redo_stack.append(copy.deepcopy(self._doc))
        self._doc = self._undo_stack.pop()
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def redo(self) -> None:
        self._last_edit_key = None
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
        sel_ids = self._get_selected_ids()
        nodes = [copy.deepcopy(n) for n in (self._find_node(wid) for wid in sel_ids) if n is not None]
        if nodes:
            self._clipboard_nodes = nodes
            self._clipboard_node = copy.deepcopy(nodes[0])

    def paste_selected(self) -> None:
        src_nodes = self._clipboard_nodes if self._clipboard_nodes else ([self._clipboard_node] if self._clipboard_node is not None else [])
        if not src_nodes:
            return
        self._push_undo()
        id_map: Dict[str, str] = {}
        pasted: List[Dict[str, Any]] = []
        for orig in src_nodes:
            dup = copy.deepcopy(orig)
            new_id = self._gen_unique_id(dup["type"])
            # 防止同批生成重名
            while new_id in id_map.values():
                new_id = f"{new_id}_c"
            id_map[str(orig.get("id") or "")] = new_id
            dup["id"] = new_id
            dup["name"] = f"{dup.get('name', new_id)} 副本"
            pasted.append(dup)
        for dup in pasted:
            old_p = str(dup.get("parent") or "")
            if old_p in id_map:
                dup["parent"] = id_map[old_p]
            else:
                dup["x"] = round(float(dup.get("x", 0)) + 24.0, 1)
                dup["y"] = round(float(dup.get("y", 0)) + 24.0, 1)
            self._doc["widgets"].append(dup)
        new_ids = [d["id"] for d in pasted]
        self._selected_ids = new_ids
        self._selected_id = new_ids[0] if new_ids else ""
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
            if key == Qt.Key.Key_H:
                self.toggle_selected_visibility()
                event.accept()
                return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.canvas_view.hasFocus():
            self.delete_selected()
            event.accept()
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down) and self._get_selected_ids():
            step = 8.0 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1.0
            dx = -step if key == Qt.Key.Key_Left else (step if key == Qt.Key.Key_Right else 0.0)
            dy = -step if key == Qt.Key.Key_Up else (step if key == Qt.Key.Key_Down else 0.0)
            if self._nudge_nodes(self._get_selected_ids(), dx, dy):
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
        widgets = self._doc.get("widgets", [])
        return compute_all_abs_rects(widgets, CANVAS_W, CANVAS_H)

    def _compute_abs_rect(self, node: Dict[str, Any], panel_rects: Dict[str, Tuple[float, float, float, float]]) -> Tuple[float, float, float, float]:
        pid = str(node.get("parent") or "")
        if pid and pid in panel_rects:
            px, py, pw, ph = panel_rects[pid]
            cx, cy, cw, ch = resolve_abs_rect(node["x"], node["y"], node["w"], node["h"], node.get("anchor", "top_left"), pw, ph)
            return (round(px + cx, 1), round(py + cy, 1), cw, ch)
        return resolve_abs_rect(node["x"], node["y"], node["w"], node["h"], node.get("anchor", "top_left"), CANVAS_W, CANVAS_H)

    def _descendant_ids(self, container_id: str) -> set[str]:
        out: set[str] = set()
        frontier = {container_id}
        widgets = self._doc.get("widgets", [])
        while frontier:
            nxt: set[str] = set()
            for w in widgets:
                if w.get("parent") in frontier and w["id"] not in out and w["id"] != container_id:
                    out.add(w["id"])
                    nxt.add(w["id"])
            frontier = nxt
        return out

    def _add_widget(self, wtype: str) -> None:
        self._push_undo()
        wid = self._gen_unique_id(wtype)
        parent_id = ""
        sel = self._find_node(self._selected_id)
        if sel is not None:
            if wtype != "panel":
                if sel["type"] in CONTAINER_TYPES:
                    parent_id = sel["id"]
                elif sel.get("parent"):
                    parent_id = str(sel["parent"])
            elif sel["type"] in CONTAINER_TYPES and sel["type"] == "clip_box":
                parent_id = sel["id"]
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
        - 选中容器或顶层控件时，整棵子树随之整体调序；
        - 选中容器内子控件时，仅在同父容器的兄弟控件间调整先后顺序。
        """
        if not self._selected_id:
            return
        widgets = self._doc["widgets"]
        node = self._find_node(self._selected_id)
        if node is None:
            return
        valid_ids = {w["id"] for w in widgets}
        pid = str(node.get("parent") or "")
        is_child = bool(pid and pid in valid_ids and pid != node["id"])

        kids_by_p: Dict[str, List[Dict[str, Any]]] = {}
        top_nodes: List[Dict[str, Any]] = []
        for w in widgets:
            wp = str(w.get("parent") or "")
            if wp and wp in valid_ids and wp != w["id"]:
                kids_by_p.setdefault(wp, []).append(w)
            else:
                top_nodes.append(w)

        target_list = kids_by_p.get(pid, []) if is_child else top_nodes
        pos = next((k for k, w in enumerate(target_list) if w["id"] == self._selected_id), -1)
        if pos < 0:
            return
        npos = max(0, min(len(target_list) - 1, pos + delta))
        if npos == pos:
            return
        self._push_undo()
        target_list.insert(npos, target_list.pop(pos))
        rebuilt: List[Dict[str, Any]] = []
        visited: set[str] = set()

        def _emit_sub(n: Dict[str, Any]) -> None:
            nid = n["id"]
            if nid in visited:
                return
            visited.add(nid)
            rebuilt.append(n)
            for ch in kids_by_p.get(nid, []):
                _emit_sub(ch)

        for tn in top_nodes:
            _emit_sub(tn)
        for w in widgets:
            if w["id"] not in visited:
                _emit_sub(w)
        self._doc["widgets"] = rebuilt

        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _get_selected_ids(self) -> List[str]:
        ids = [it.widget_id for it in self.scene.selectedItems() if isinstance(it, UIWidgetGraphicsItem)]
        if ids:
            return ids
        if self._selected_ids:
            valid = [wid for wid in self._selected_ids if self._find_node(wid) is not None]
            if valid:
                return valid
        if self._selected_id and self._find_node(self._selected_id) is not None:
            return [self._selected_id]
        return []

    def _has_selected_ancestor(self, wid: str, sel_set: Optional[set[str]] = None) -> bool:
        s = sel_set if sel_set is not None else set(self._get_selected_ids())
        if not s:
            return False
        seen: set[str] = {wid}
        cur = self._find_node(wid)
        while cur is not None:
            pid = str(cur.get("parent") or "")
            if not pid or pid in seen:
                return False
            if pid in s:
                return True
            seen.add(pid)
            cur = self._find_node(pid)
        return False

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
            widgets = self._doc.get("widgets", [])
            all_rects = compute_all_abs_rects(widgets, CANVAS_W, CANVAS_H)
            valid_ids = {w["id"] for w in widgets}

            # 0. 先绘制多布局参考叠层（只读半透明，垫底 Z < 0 或置顶 Z > 500000）
            self._load_ref_docs()
            for r_idx, rdoc in enumerate(self._ref_docs_cache):
                r_widgets = rdoc.get("widgets", [])
                r_rects = compute_all_abs_rects(r_widgets, CANVAS_W, CANVAS_H)
                r_valid = {w["id"] for w in r_widgets}
                r_kids: Dict[str, List[Dict[str, Any]]] = {}
                r_tops: List[Dict[str, Any]] = []
                for rw in r_widgets:
                    rp = str(rw.get("parent") or "")
                    if rp and rp in r_valid and rp != rw["id"]:
                        r_kids.setdefault(rp, []).append(rw)
                    else:
                        r_tops.append(rw)
                r_base = (500000.0 + r_idx * 5000.0) if self._ref_on_top else (-50000.0 + r_idx * 5000.0)
                r_step = [0]
                r_pdata = rdoc.get("preview_data") or {}
                r_lbl = str(rdoc.get("name") or rdoc.get("id") or "")
                r_seen: set[str] = set()

                def _add_ref_subtree(rn: Dict[str, Any], parent_vis: bool = True) -> None:
                    rid = rn["id"]
                    if rid in r_seen:
                        return
                    r_seen.add(rid)
                    r_step[0] += 1
                    cur_vis = bool(parent_vis and rn.get("visible", True))
                    if rid in r_rects:
                        ritem = UIWidgetGraphicsItem(
                            rn,
                            r_rects[rid],
                            self._tex_cache,
                            grid_snap_fn=lambda: 1,
                            preview_data_fn=lambda d=r_pdata: d,
                            is_reference=True,
                            ref_label=r_lbl,
                            ref_opacity=self._ref_opacity,
                            effective_visible=cur_vis,
                        )
                        ritem.setZValue(r_base + r_step[0])
                        self.scene.addItem(ritem)
                    for rc in r_kids.get(rid, []):
                        _add_ref_subtree(rc, cur_vis)

                for rt in r_tops:
                    _add_ref_subtree(rt, True)

            # 1. 拆分为顶层条目和各级子控件列表（支持任意类型控件无限深度父子嵌套）
            top_nodes: List[Dict[str, Any]] = []
            kids_by_parent: Dict[str, List[Dict[str, Any]]] = {}
            for node in widgets:
                pid = str(node.get("parent") or "")
                if pid and pid in valid_ids and pid != node["id"]:
                    kids_by_parent.setdefault(pid, []).append(node)
                else:
                    top_nodes.append(node)

            # 严格树形分组 DFS Z 序（任意父控件隐藏时，递归级联隐藏其全部后代子控件！）
            seen_z: set[str] = set()
            for layer_idx, node in enumerate(top_nodes):
                base_z = (layer_idx + 1) * 1000.0
                z_step = [0]

                def _add_subtree(cur: Dict[str, Any], parent_vis: bool = True) -> None:
                    cid = cur["id"]
                    if cid in seen_z:
                        return
                    seen_z.add(cid)
                    cur_vis = bool(parent_vis and cur.get("visible", True))
                    it = self._create_graphics_item(cur, all_rects[cid], base_z + z_step[0], effective_visible=cur_vis)
                    z_step[0] += 1
                    self.scene.addItem(it)
                    self._items_by_id[cid] = it
                    for ch in kids_by_parent.get(cid, []):
                        _add_subtree(ch, cur_vis)

                _add_subtree(node, True)

            # 2. 重建层级大纲树（顶部 = 最前/最高优先级，严格保留折叠状态与纵向滚动位置）
            tree_vscroll = self.tree.verticalScrollBar().value()
            self.tree.clear()
            seen_tree: set[str] = set()

            def _build_tree_node(cur: Dict[str, Any], parent_vis: bool = True) -> QTreeWidgetItem:
                cid = cur["id"]
                seen_tree.add(cid)
                cur_vis = bool(parent_vis and cur.get("visible", True))
                ti = self._make_tree_item(cur, parent_visible=parent_vis)
                for ch in reversed(kids_by_parent.get(cid, [])):
                    if ch["id"] not in seen_tree:
                        ti.addChild(_build_tree_node(ch, cur_vis))
                return ti

            def _apply_expand_recursive(ti: QTreeWidgetItem) -> None:
                wid_t = str(ti.data(0, Qt.ItemDataRole.UserRole) or "")
                ti.setExpanded(wid_t not in self._collapsed_ids)
                for idx_c in range(ti.childCount()):
                    _apply_expand_recursive(ti.child(idx_c))

            for node in reversed(top_nodes):
                if node["id"] not in seen_tree:
                    ti = _build_tree_node(node, True)
                    self.tree.addTopLevelItem(ti)
                    _apply_expand_recursive(ti)

            # 恢复多选状态（若外部流程显式改写了 _selected_id 且不在旧 _selected_ids 中，则切换为单选新控件）
            if not self._selected_id:
                self._selected_ids = []
            elif self._selected_id not in self._selected_ids:
                self._selected_ids = [self._selected_id]
            valid_sel = [wid for wid in self._selected_ids if wid in self._items_by_id]
            self._selected_ids = valid_sel
            self._selected_id = valid_sel[0] if valid_sel else ""
            if valid_sel:
                for wid in valid_sel:
                    it_sel = self._items_by_id[wid]
                    if it_sel.isVisible():
                        it_sel.setSelected(True)
                self._select_tree_items_by_ids(valid_sel)
                # 恢复选区后，对未包含已选子孙的折叠节点重新保持折叠态
                sel_ancestors: set[str] = set()
                for swid in valid_sel:
                    cur_n = self._find_node(swid)
                    seen_a: set[str] = {swid}
                    while cur_n is not None:
                        p_a = str(cur_n.get("parent") or "")
                        if not p_a or p_a in seen_a:
                            break
                        sel_ancestors.add(p_a)
                        seen_a.add(p_a)
                        cur_n = self._find_node(p_a)
                def _rekeep_collapsed(ti: QTreeWidgetItem) -> None:
                    wid_t = str(ti.data(0, Qt.ItemDataRole.UserRole) or "")
                    if wid_t in self._collapsed_ids and wid_t not in sel_ancestors:
                        ti.setExpanded(False)
                    for idx_c in range(ti.childCount()):
                        _rekeep_collapsed(ti.child(idx_c))
                for top_i in range(self.tree.topLevelItemCount()):
                    _rekeep_collapsed(self.tree.topLevelItem(top_i))

            self.tree.verticalScrollBar().setValue(tree_vscroll)

            self._rebuild_inspector()
            self._rebuild_mock_data_tab()
            self._update_code_and_json_preview()
            if self._audit_enabled:
                self.run_geometry_audit(show_summary=False)
            # 刷新画布视口，彻底消除切图/删改/改字号后的残影
            self.scene.update()
            self.canvas_view.viewport().update()
        finally:
            self._rebuilding_ui = False

    def _create_graphics_item(
        self,
        node: Dict[str, Any],
        abs_r: Tuple[float, float, float, float],
        z: float,
        *,
        effective_visible: bool = True,
    ) -> UIWidgetGraphicsItem:
        item = UIWidgetGraphicsItem(
            node,
            abs_r,
            self._tex_cache,
            grid_snap_fn=lambda: self._grid_snap_step,
            smart_snap_fn=self._smart_snap_position,
            preview_data_fn=lambda: self._doc.get("preview_data") or {},
            on_panel_delta=self._on_panel_moved_delta,
            effective_visible=effective_visible,
        )
        item.setZValue(z)
        item.geometryChanged.connect(self._on_item_geometry_changed)
        item.dragFinished.connect(self._on_item_drag_finished)
        item.doubleClicked.connect(self._on_item_double_clicked)
        return item

    def _make_tree_item(self, node: Dict[str, Any], *, parent_visible: bool = True) -> QTreeWidgetItem:
        wtype = node.get("type", "text")
        meta = WIDGET_TYPE_META.get(wtype, {"icon": "•", "label": wtype})
        own_vis = bool(node.get("visible", True))
        eff_vis = bool(parent_visible and own_vis)
        vis_mark = "" if own_vis else "[隐] "
        lock_mark = "🔒" if node.get("locked", False) else ""
        eye_txt = "👁" if eff_vis else ("🚫" if not own_vis else "◌")
        ti = QTreeWidgetItem([f"{vis_mark}{lock_mark}{meta['icon']} {node.get('name') or node['id']}", eye_txt, meta["label"]])
        ti.setData(0, Qt.ItemDataRole.UserRole, node["id"])
        ti.setFlags(ti.flags() | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled)
        ti.setTextAlignment(1, Qt.AlignmentFlag.AlignCenter)
        ti.setToolTip(1, "点击切换此控件显示/隐藏" if parent_visible else "父容器已隐藏；点击可切换本控件自身可见标记")
        if not eff_vis:
            dim = QBrush(QColor("#64748B"))
            for c_i in range(3):
                ti.setForeground(c_i, dim)
        return ti

    def toggle_widget_visibility(self, wid: str) -> None:
        node = self._find_node(wid)
        if node is None:
            return
        self._edit_node_field(wid, "visible", not bool(node.get("visible", True)), rebuild_inspector=True)

    def toggle_selected_visibility(self) -> None:
        ids = self._get_selected_ids()
        if not ids:
            return
        nodes = [self._find_node(wid) for wid in ids]
        nodes = [n for n in nodes if n is not None]
        if not nodes:
            return
        # 若选中项中存在可见项则统一隐藏，否则统一显示
        target_vis = not any(bool(n.get("visible", True)) for n in nodes)
        self._push_undo()
        for n in nodes:
            n["visible"] = target_vis
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()
        self.status_hint_lbl.setText(f"已{'显示' if target_vis else '隐藏'} {len(nodes)} 个控件")

    def show_all_widgets(self) -> None:
        hidden = [w for w in self._doc.get("widgets", []) if not bool(w.get("visible", True))]
        if not hidden:
            self.status_hint_lbl.setText("当前全部控件均已显示")
            return
        self._push_undo()
        for w in hidden:
            w["visible"] = True
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()
        self.status_hint_lbl.setText(f"已一键恢复显示 {len(hidden)} 个隐藏控件")

    def _on_tree_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        if self._rebuilding_ui or column != 1:
            return
        wid = str(item.data(0, Qt.ItemDataRole.UserRole) or "")
        if wid:
            self._selected_id = wid
            self.toggle_widget_visibility(wid)

    def _on_tree_context_menu(self, pos: Any) -> None:
        item = self.tree.itemAt(pos)
        menu = QMenu(self)
        if item is not None:
            wid = str(item.data(0, Qt.ItemDataRole.UserRole) or "")
            node = self._find_node(wid)
            if node is not None:
                self._selected_id = wid
                own_vis = bool(node.get("visible", True))
                menu.addAction("🙈 隐藏控件 (Ctrl+H)" if own_vis else "👁 显示控件 (Ctrl+H)", lambda: self.toggle_widget_visibility(wid))
                locked = bool(node.get("locked", False))
                menu.addAction("🔓 解锁" if locked else "🔒 锁定", lambda: self._edit_node_field(wid, "locked", not locked))
                if node.get("parent"):
                    menu.addAction("🔼 移出到顶层画布", lambda: self._reparent_nodes(self._get_selected_ids() or [wid], ""))
                menu.addSeparator()
                menu.addAction("⬆ 置于顶层", lambda: self._move_selected_order(999))
                menu.addAction("↑ 上移一层", lambda: self._move_selected_order(1))
                menu.addAction("↓ 下移一层", lambda: self._move_selected_order(-1))
                menu.addAction("⬇ 置于底层", lambda: self._move_selected_order(-999))
                menu.addSeparator()
                menu.addAction("⧉ 克隆 (Ctrl+D)", self.duplicate_selected)
                menu.addAction("🗑 删除 (Delete)", self.delete_selected)
                menu.addSeparator()
        menu.addAction("👁 全部显示", self.show_all_widgets)
        menu.addAction("📂 全部展开", self._expand_all_tree_items)
        menu.addAction("📁 全部折叠", self._collapse_all_tree_items)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _get_tree_state_file(self) -> Path:
        return self._get_user_prefab_dir().parent / "ui_tree_state.json"

    def _tree_state_key(self) -> str:
        if self._current_file is not None:
            try:
                return str(self._current_file.resolve())
            except Exception:
                return str(self._current_file)
        return f"doc:{self._doc.get('id') or 'untitled'}"

    def _load_tree_collapse_state(self) -> None:
        self._collapsed_ids = set()
        fp = self._get_tree_state_file()
        if not fp.is_file():
            return
        try:
            raw = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                saved = raw.get(self._tree_state_key())
                if isinstance(saved, list):
                    self._collapsed_ids = {str(x) for x in saved if x}
        except Exception:
            pass

    def _save_tree_collapse_state(self) -> None:
        fp = self._get_tree_state_file()
        try:
            fp.parent.mkdir(parents=True, exist_ok=True)
            data: Dict[str, Any] = {}
            if fp.is_file():
                try:
                    loaded = json.loads(fp.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        data = loaded
                except Exception:
                    data = {}
            existing_ids = {str(w.get("id") or "") for w in self._doc.get("widgets", [])}
            cleaned = sorted(wid for wid in self._collapsed_ids if (not existing_ids or wid in existing_ids))
            key = self._tree_state_key()
            if cleaned:
                data[key] = cleaned
            else:
                data.pop(key, None)
            fp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _on_tree_item_collapsed(self, item: QTreeWidgetItem) -> None:
        if self._rebuilding_ui:
            return
        wid = str(item.data(0, Qt.ItemDataRole.UserRole) or "")
        if wid:
            self._collapsed_ids.add(wid)
            self._save_tree_collapse_state()

    def _on_tree_item_expanded(self, item: QTreeWidgetItem) -> None:
        if self._rebuilding_ui:
            return
        wid = str(item.data(0, Qt.ItemDataRole.UserRole) or "")
        if wid:
            self._collapsed_ids.discard(wid)
            self._save_tree_collapse_state()

    def _expand_all_tree_items(self) -> None:
        self._collapsed_ids.clear()
        self._rebuilding_ui = True
        try:
            self.tree.expandAll()
        finally:
            self._rebuilding_ui = False
        self._save_tree_collapse_state()

    def _collapse_all_tree_items(self) -> None:
        all_parents: set[str] = set()
        for w in self._doc.get("widgets", []):
            pid = str(w.get("parent") or "")
            if pid:
                all_parents.add(pid)
        self._collapsed_ids = set(all_parents)
        self._rebuilding_ui = True
        try:
            self.tree.collapseAll()
        finally:
            self._rebuilding_ui = False
        self._save_tree_collapse_state()

    def _select_tree_item_by_id(self, wid: str) -> None:
        self._select_tree_items_by_ids([wid] if wid else [])

    def _select_tree_items_by_ids(self, wids: List[str]) -> None:
        wid_set = {str(w) for w in wids if w}
        self.tree.clearSelection()
        if not wid_set:
            self.tree.setCurrentItem(None)
            return
        first_item: Optional[QTreeWidgetItem] = None

        def _walk(item: QTreeWidgetItem) -> None:
            nonlocal first_item
            if str(item.data(0, Qt.ItemDataRole.UserRole) or "") in wid_set:
                item.setSelected(True)
                if first_item is None:
                    first_item = item
            for i in range(item.childCount()):
                _walk(item.child(i))

        for i in range(self.tree.topLevelItemCount()):
            _walk(self.tree.topLevelItem(i))
        if first_item is not None:
            self.tree.setCurrentItem(first_item)
            for wid_item in self.tree.selectedItems():
                wid_item.setSelected(True)
            # setCurrentItem 会把其余项取消选中，重新勾选全部目标项
            def _reselect(item: QTreeWidgetItem) -> None:
                if str(item.data(0, Qt.ItemDataRole.UserRole) or "") in wid_set:
                    item.setSelected(True)
                for i in range(item.childCount()):
                    _reselect(item.child(i))
            for i in range(self.tree.topLevelItemCount()):
                _reselect(self.tree.topLevelItem(i))

    def _on_tree_hierarchy_dropped(self, dragged_ids: List[str], target_id: str, mode: str) -> bool:
        """响应层级大纲拖拽：支持任意控件间建立父子关系、同级/跨级拖拽重排 Z 序，以及拖出到顶层画布（保屏幕绝对坐标不跳动）。"""
        widgets = self._doc.get("widgets", [])
        by_id = {w["id"]: w for w in widgets}
        drag_list = [wid for wid in dragged_ids if wid in by_id]
        if not drag_list:
            return False

        if mode == "root" or not target_id or target_id not in by_id:
            mode = "root"
            target_id = ""
            new_parent_id = ""
        elif mode == "on":
            new_parent_id = target_id
        else:
            # "above" / "below" 成为 target 的同级兄弟
            new_parent_id = str(by_id[target_id].get("parent") or "")

        # 过滤掉会导致自引用或父子循环的拖拽项（以及目标自身）
        valid_drag: List[str] = []
        for wid in drag_list:
            if wid == target_id and mode in ("on", "above", "below"):
                continue
            if new_parent_id and (new_parent_id == wid or new_parent_id in self._descendant_ids(wid)):
                continue
            valid_drag.append(wid)
        if not valid_drag:
            return False

        drag_set = set(valid_drag)
        # 1. 快照拖拽前每个控件的画布绝对坐标，保证跨父级移动后视觉位置丝毫不偏移
        old_abs_rects = compute_all_abs_rects(widgets, CANVAS_W, CANVAS_H)

        self._push_undo()

        # 2. 更新父级指针
        reparented: List[str] = []
        for wid in valid_drag:
            if str(by_id[wid].get("parent") or "") != new_parent_id:
                by_id[wid]["parent"] = new_parent_id
                reparented.append(wid)

        # 3. 重建树形分组列表，按大纲「上=前」规则精准插入到目标位置
        valid_ids = set(by_id.keys())
        kids_by_p: Dict[str, List[Dict[str, Any]]] = {}
        top_nodes: List[Dict[str, Any]] = []
        for w in widgets:
            if w["id"] in drag_set:
                continue
            wp = str(w.get("parent") or "")
            if wp and wp in valid_ids and wp != w["id"]:
                kids_by_p.setdefault(wp, []).append(w)
            else:
                top_nodes.append(w)

        # 大纲视觉顺序是从上到下，对应 widgets 列表是从后到前，因此保持多选拖拽项在大纲中的相对顺序需 reversed
        drag_nodes_z = [by_id[wid] for wid in reversed(valid_drag)]
        dest_list = kids_by_p.setdefault(new_parent_id, []) if new_parent_id else top_nodes

        if mode in ("on", "root"):
            dest_list.extend(drag_nodes_z)
        else:
            t_idx = next((i for i, w in enumerate(dest_list) if w["id"] == target_id), -1)
            if t_idx < 0:
                dest_list.extend(drag_nodes_z)
            elif mode == "above":
                # 树中位于 target 上方 = Z 序高于 target = 列表中排在 target 之后
                dest_list[t_idx + 1 : t_idx + 1] = drag_nodes_z
            else:
                # 树中位于 target 下方 = Z 序低于 target = 列表中排在 target 之前
                dest_list[t_idx:t_idx] = drag_nodes_z

        rebuilt: List[Dict[str, Any]] = []
        visited: set[str] = set()

        def _emit(n: Dict[str, Any]) -> None:
            nid = n["id"]
            if nid in visited:
                return
            visited.add(nid)
            rebuilt.append(n)
            for ch in kids_by_p.get(nid, []):
                _emit(ch)

        for tn in top_nodes:
            _emit(tn)
        for w in widgets:
            if w["id"] not in visited:
                _emit(w)
        self._doc["widgets"] = rebuilt

        # 4. 为变更了父级的被拖拽根节点换算新父级下的相对坐标（其子孙的相对坐标天然保持不变）
        if reparented:
            new_rects = compute_all_abs_rects(self._doc["widgets"], CANVAS_W, CANVAS_H)
            for wid in reparented:
                ax, ay, rw, rh = old_abs_rects[wid]
                self._apply_abs_rect_to_node(by_id[wid], ax, ay, rw, rh, new_rects)

        self._selected_ids = list(valid_drag)
        self._selected_id = valid_drag[0]
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

        if mode == "on" and target_id in by_id:
            tname = by_id[target_id].get("name") or target_id
            self.status_hint_lbl.setText(f"已将 {len(valid_drag)} 个控件设为 [{tname}] 的子级")
        elif mode == "root":
            self.status_hint_lbl.setText(f"已将 {len(valid_drag)} 个控件移至顶层画布")
        else:
            self.status_hint_lbl.setText(f"已调整 {len(valid_drag)} 个控件的层级顺序")
        return True

    def _on_panel_moved_delta(self, panel_id: str, dx: float, dy: float) -> None:
        """拖动任意带子级的父控件时，递归视觉平移未同时被选中的后代子控件（避免框选父子同拖时 2 倍位移）。"""
        for cid in self._descendant_ids(panel_id):
            it = self._items_by_id.get(cid)
            if it is not None and not it.isSelected():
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
        # 框选父控件 + 子控件一起拖动时，若子控件尺寸未变且祖先也在选中集中，由父控件统一带动整棵子树，避免相对坐标漂移
        if (
            abs(w - float(node.get("w", 0.0))) < 0.01
            and abs(h - float(node.get("h", 0.0))) < 0.01
            and self._has_selected_ancestor(wid)
        ):
            return
        if not self._drag_undo_pushed:
            self._push_undo()
            self._drag_undo_pushed = True
        panel_rects = self._compute_panel_rects()
        self._apply_abs_rect_to_node(node, abs_x, abs_y, w, h, panel_rects)
        # 若缩放/移动了带子级的父控件，实时同步其所有后代控件的视觉坐标
        desc_ids = self._descendant_ids(wid)
        if desc_ids:
            new_all_rects = compute_all_abs_rects(self._doc.get("widgets", []), CANVAS_W, CANVAS_H)
            for cid in desc_ids:
                child = self._find_node(cid)
                cit = self._items_by_id.get(cid)
                if child is not None and cit is not None and cid in new_all_rects:
                    cit.sync_from_node(child, new_all_rects[cid])
        self._set_dirty(True)
        self._schedule_code_preview()
        self._schedule_live_push()

    def _on_item_drag_finished(self, wid: str) -> None:
        changed = self._drag_undo_pushed
        self._drag_undo_pushed = False
        self._drag_snap_cache = None
        self.canvas_view.clear_smart_guides()
        if changed and self._audit_enabled:
            self.run_geometry_audit(show_summary=False)
        self._rebuild_inspector()

    def _on_canvas_zoom_changed(self, z: float) -> None:
        self.zoom_lbl.setText(f"{int(round(z * 100))}%")
        self.ruler_h.update()
        self.ruler_v.update()

    def _on_canvas_cursor_moved(self, sx: float, sy: float) -> None:
        self.ruler_h.set_cursor_scene_val(sx)
        self.ruler_v.set_cursor_scene_val(sy)

    def _smart_snap_position(self, wid: str, nx: float, ny: float, w: float, h: float) -> Tuple[float, float]:
        """Figma 级智能磁吸（多选群体拖拽时仅网格对齐，避免各自吸附破坏相对间距）。"""
        sel_items = [it for it in self.scene.selectedItems() if isinstance(it, UIWidgetGraphicsItem)]
        if len(sel_items) > 1:
            self.canvas_view.clear_smart_guides()
            step = self._grid_snap_step
            if step > 1:
                nx = round(nx / step) * step
                ny = round(ny / step) * step
            return (nx, ny)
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

            cur_desc = self._descendant_ids(wid) if cur_node else set()
            for other in self._doc.get("widgets", []):
                oid = other.get("id")
                o_item = self._items_by_id.get(str(oid or ""))
                if oid == wid or not other.get("visible", True) or (o_item is not None and not o_item.isVisible()):
                    continue
                if oid in cur_desc:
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
            "checkbox": ("label", "编辑复选框文字"),
            "slider": ("label", "编辑滑块标签"),
            "input_text": ("hint", "编辑输入框占位提示"),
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

        # 若克隆了带子级的父控件，递归把其下未被单独选中的全部后代整组克隆
        def _clone_descendants(old_pid: str, new_pid: str) -> None:
            for c in list(widgets):
                if c.get("parent") == old_pid and c["id"] not in selected_set:
                    cdup = copy.deepcopy(c)
                    new_cid = _next_id(c["type"])
                    cdup["id"] = new_cid
                    cdup["parent"] = new_pid
                    new_nodes.append(cdup)
                    _clone_descendants(c["id"], new_cid)

        for old_pid, new_pid in list(id_remap.items()):
            _clone_descendants(old_pid, new_pid)

        widgets.extend(new_nodes)
        self._selected_ids = list(new_sel_ids)
        self._selected_id = new_sel_ids[0] if new_sel_ids else ""
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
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
                own_vis = bool(cur.get("visible", True))
                menu.addAction("🙈 隐藏 (Ctrl+H)" if own_vis else "👁 显示 (Ctrl+H)", self.toggle_selected_visibility)
                locked = bool(cur.get("locked", False))
                menu.addAction("🔓 解锁" if locked else "🔒 锁定", lambda: self._edit_node_field(cur["id"], "locked", not locked))
            menu.addAction("🗑 删除 (Delete)", self.delete_selected)
        else:
            if self._clipboard_node is not None:
                menu.addAction("📌 粘贴 (Ctrl+V)", self.paste_selected)
            menu.addAction("👁 全部显示", self.show_all_widgets)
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
        ids = [it.widget_id for it in items]
        self._selected_ids = ids
        self._selected_id = ids[0] if ids else ""
        self._rebuilding_ui = True
        try:
            self._select_tree_items_by_ids(ids)
            self._rebuild_inspector()
            # 刷新画布视口，彻底消除切图/删改/改字号后的残影
            self.scene.update()
            self.canvas_view.viewport().update()
        finally:
            self._rebuilding_ui = False

    def _on_tree_selection_changed(self) -> None:
        if self._rebuilding_ui:
            return
        ids: List[str] = []
        seen: set[str] = set()
        for ti in self.tree.selectedItems():
            wid = str(ti.data(0, Qt.ItemDataRole.UserRole) or "")
            if wid and wid not in seen:
                seen.add(wid)
                ids.append(wid)
        if not ids:
            cur = self.tree.currentItem()
            wid = str(cur.data(0, Qt.ItemDataRole.UserRole) or "") if cur is not None else ""
            if wid:
                ids = [wid]
        self._selected_ids = ids
        self._selected_id = ids[0] if ids else ""
        self._rebuilding_ui = True
        try:
            self.scene.clearSelection()
            for wid in ids:
                it = self._items_by_id.get(wid)
                if it is not None and it.isVisible():
                    it.setSelected(True)
            self._rebuild_inspector()
            # 刷新画布视口，彻底消除切图/删改/改字号后的残影
            self.scene.update()
            self.canvas_view.viewport().update()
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
        sel_ids = self._get_selected_ids()
        sel_nodes = [n for n in (self._find_node(wid) for wid in sel_ids) if n is not None]
        if not sel_nodes:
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
            tip = QLabel("点击画布中的控件或左侧大纲即可编辑其坐标、锚点、颜色、贴图与事件绑定；框选多个控件可批量修改属性。")
            tip.setObjectName("Muted")
            tip.setWordWrap(True)
            tip.setStyleSheet("font-size: 12px;")
            self.insp_layout.addWidget(tip)
            self.insp_layout.addStretch(1)
            return

        is_multi = len(sel_nodes) > 1
        target_ids = [n["id"] for n in sel_nodes]
        node = sel_nodes[0]
        types_set = {n["type"] for n in sel_nodes}
        same_type = len(types_set) == 1
        wtype = node["type"]
        meta = WIDGET_TYPE_META.get(wtype, {"icon": "•", "label": wtype})

        if is_multi:
            if same_type:
                hdr = QLabel(f"📦 批量编辑 · {len(sel_nodes)} 个{meta['label']}")
            else:
                hdr = QLabel(f"📦 批量编辑 · {len(sel_nodes)} 个混合控件")
            hdr.setStyleSheet("font-weight: 700; font-size: 13px;")
            self.insp_layout.addWidget(hdr)
            if not same_type:
                type_counts: Dict[str, int] = {}
                for sn in sel_nodes:
                    st = sn["type"]
                    type_counts[st] = type_counts.get(st, 0) + 1
                summary = "、".join(
                    f"{WIDGET_TYPE_META.get(k, {'label': k})['label']}×{cnt}"
                    for k, cnt in type_counts.items()
                )
                sub_lbl = QLabel(f"已选：{summary}")
                sub_lbl.setObjectName("Muted")
                sub_lbl.setWordWrap(True)
                sub_lbl.setStyleSheet("font-size: 11px;")
                self.insp_layout.addWidget(sub_lbl)
        else:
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

        def _vals_mixed(vals: List[Any]) -> bool:
            if len(vals) <= 1:
                return False
            first = json.dumps(vals[0], sort_keys=True, ensure_ascii=False) if isinstance(vals[0], (list, dict)) else vals[0]
            for v in vals[1:]:
                cur = json.dumps(v, sort_keys=True, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                if cur != first:
                    return True
            return False

        def _prop_vals(key: str, default: Any = "") -> List[Any]:
            return [(n.get("props") or {}).get(key, default) for n in sel_nodes]

        form = _mk_form()

        # 基础属性（单选可改名称；多选支持批量改父容器、显隐、锁定、锚点、几何与整体偏移）
        if not is_multi:
            name_e = _fit_w(QLineEdit(str(node.get("name") or "")))
            name_e.editingFinished.connect(lambda: self._edit_nodes_field(target_ids, "name", name_e.text()))
            form.addRow("名称:", name_e)

        # 父级控件（任意控件均可作为父级，自动排除所有已选控件及其后代防环）
        parent_cb = _fit_w(QComboBox())
        cur_pids = [str(n.get("parent") or "") for n in sel_nodes]
        pid_mixed = _vals_mixed(cur_pids)
        if pid_mixed:
            parent_cb.addItem("(混合 — 选择以统一归属)", "__MIXED__")
        parent_cb.addItem("(顶层画布)", "")
        forbidden_p: set[str] = set(target_ids)
        for sn in sel_nodes:
            forbidden_p |= self._descendant_ids(sn["id"])
        for w in self._doc.get("widgets", []):
            if w["id"] not in forbidden_p:
                wmeta = WIDGET_TYPE_META.get(w.get("type", ""), {"icon": "•", "label": str(w.get("type") or "")})
                parent_cb.addItem(f"{wmeta['icon']} {wmeta['label']}: {w.get('name') or w['id']}", w["id"])
        if pid_mixed:
            parent_cb.setCurrentIndex(0)
        else:
            parent_cb.setCurrentIndex(max(0, parent_cb.findData(cur_pids[0])))

        def _on_parent_changed(_i: int) -> None:
            val = parent_cb.currentData()
            if val == "__MIXED__":
                return
            self._reparent_nodes(target_ids, str(val or ""))

        parent_cb.currentIndexChanged.connect(_on_parent_changed)
        form.addRow("父容器:", parent_cb)

        vis_row = QHBoxLayout()
        vis_vals = [bool(n.get("visible", True)) for n in sel_nodes]
        chk_vis = QCheckBox("可见")
        if _vals_mixed(vis_vals):
            chk_vis.setTristate(True)
            chk_vis.setCheckState(Qt.CheckState.PartiallyChecked)
        else:
            chk_vis.setChecked(vis_vals[0])

        def _on_vis_clicked(_checked: bool) -> None:
            if chk_vis.isTristate():
                chk_vis.setTristate(False)
                chk_vis.setChecked(True)
                self._edit_nodes_field(target_ids, "visible", True)
            else:
                self._edit_nodes_field(target_ids, "visible", chk_vis.isChecked())

        chk_vis.clicked.connect(_on_vis_clicked)

        lock_vals = [bool(n.get("locked", False)) for n in sel_nodes]
        chk_lock = QCheckBox("锁定")
        if _vals_mixed(lock_vals):
            chk_lock.setTristate(True)
            chk_lock.setCheckState(Qt.CheckState.PartiallyChecked)
        else:
            chk_lock.setChecked(lock_vals[0])

        def _on_lock_clicked(_checked: bool) -> None:
            if chk_lock.isTristate():
                chk_lock.setTristate(False)
                chk_lock.setChecked(True)
                self._edit_nodes_field(target_ids, "locked", True)
            else:
                self._edit_nodes_field(target_ids, "locked", chk_lock.isChecked())

        chk_lock.clicked.connect(_on_lock_clicked)
        vis_row.addWidget(chk_vis)
        vis_row.addWidget(chk_lock)
        vis_row.addStretch(1)
        form.addRow("状态:", vis_row)

        # 9 锚点与坐标
        anchor_cb = _fit_w(QComboBox())
        cur_anchors = [str(n.get("anchor") or "top_left") for n in sel_nodes]
        anchor_mixed = _vals_mixed(cur_anchors)
        if anchor_mixed:
            anchor_cb.addItem("(混合 — 选择统一锚点)", "__MIXED__")
        for a in ANCHOR_PRESETS:
            anchor_cb.addItem(ANCHOR_LABELS[a], a)
        if anchor_mixed:
            anchor_cb.setCurrentIndex(0)
        else:
            anchor_cb.setCurrentIndex(max(0, anchor_cb.findData(cur_anchors[0])))

        def _on_anchor_changed(_i: int) -> None:
            val = anchor_cb.currentData()
            if val == "__MIXED__" or not val:
                return
            self._change_nodes_anchor(target_ids, str(val))

        anchor_cb.currentIndexChanged.connect(_on_anchor_changed)
        form.addRow("锚点:", anchor_cb)

        xy_grid = QGridLayout()
        xy_grid.setSpacing(3)
        for col_i, (fld, lbl) in enumerate((("x", "X"), ("y", "Y"), ("w", "宽"), ("h", "高"))):
            fvals = [round(float(n.get(fld, 0.0)), 1) for n in sel_nodes]
            sp = QDoubleSpinBox()
            sp.setMinimumWidth(0)
            sp.setDecimals(0)
            sp.setRange(-2000.0 if fld in ("x", "y") else 8.0, 4000.0)
            sp.setSingleStep(4.0)
            if is_multi:
                sp.setKeyboardTracking(False)
                if _vals_mixed(fvals):
                    sp.setToolTip(f"当前已选控件的「{lbl}」不一致；修改并回车/点微调后将统一应用到全部已选控件")
            sp.setValue(float(node.get(fld, 0.0)))
            sp.valueChanged.connect(lambda val, f=fld: self._edit_nodes_field(target_ids, f, round(val, 1), rebuild_inspector=False))
            xy_grid.addWidget(QLabel(lbl), col_i // 2, (col_i % 2) * 2)
            xy_grid.addWidget(sp, col_i // 2, (col_i % 2) * 2 + 1)
        form.addRow("几何:", xy_grid)

        if is_multi:
            nudge_row = QHBoxLayout()
            nudge_row.setSpacing(4)
            sp_dx = QDoubleSpinBox()
            sp_dx.setMinimumWidth(0)
            sp_dx.setDecimals(0)
            sp_dx.setRange(-2000.0, 2000.0)
            sp_dx.setSingleStep(4.0)
            sp_dx.setPrefix("ΔX ")
            sp_dy = QDoubleSpinBox()
            sp_dy.setMinimumWidth(0)
            sp_dy.setDecimals(0)
            sp_dy.setRange(-2000.0, 2000.0)
            sp_dy.setSingleStep(4.0)
            sp_dy.setPrefix("ΔY ")
            btn_nudge = QPushButton("应用")
            btn_nudge.setFixedWidth(44)
            btn_nudge.setToolTip("按偏移量整体平移所有已选控件")

            def _do_batch_nudge() -> None:
                dx_v = round(float(sp_dx.value()), 1)
                dy_v = round(float(sp_dy.value()), 1)
                if abs(dx_v) > 1e-6 or abs(dy_v) > 1e-6:
                    self._nudge_nodes(target_ids, dx_v, dy_v)

            btn_nudge.clicked.connect(_do_batch_nudge)
            nudge_row.addWidget(sp_dx, 1)
            nudge_row.addWidget(sp_dy, 1)
            nudge_row.addWidget(btn_nudge)
            form.addRow("整体偏移:", nudge_row)

        self.insp_layout.addLayout(form)

        # 控件专属属性（单选即时预览 / 多选同类型全量批量编辑 / 多选混合类型公共样式批量编辑）
        p_hdr = QLabel("🎨 批量样式与内容" if is_multi else "🎨 样式与内容（打字即时预览）")
        p_hdr.setStyleSheet("font-weight: 700; padding-top: 4px;")
        self.insp_layout.addWidget(p_hdr)

        pform = _mk_form()
        props = node.get("props") or {}

        def _add_str_prop(label: str, key: str, *, multiline: bool = False) -> None:
            vals = [str(v) for v in _prop_vals(key, "")]
            mixed = _vals_mixed(vals)
            init_val = "" if mixed else vals[0]
            if multiline:
                te = QPlainTextEdit(init_val)
                te.setMinimumWidth(0)
                te.setFixedHeight(60)
                if mixed:
                    te.setPlaceholderText("(多个不同值 — 输入后点下方应用)")
                if is_multi:
                    wrap = QVBoxLayout()
                    wrap.setSpacing(3)
                    wrap.addWidget(te)
                    b_ap = QPushButton("应用到全部已选")
                    b_ap.setStyleSheet("QPushButton { padding: 2px 6px; font-size: 11px; }")
                    b_ap.clicked.connect(lambda: self._edit_nodes_prop(target_ids, key, te.toPlainText()))
                    wrap.addWidget(b_ap)
                    pform.addRow(label, wrap)
                else:
                    te.textChanged.connect(lambda: self._edit_nodes_prop(target_ids, key, te.toPlainText()))
                    pform.addRow(label, te)
            else:
                le = _fit_w(QLineEdit(init_val))
                if mixed:
                    le.setPlaceholderText("(多个不同值 — 输入回车统一修改)")
                if is_multi:
                    def _commit_str(e=le, k=key, was_mixed=mixed) -> None:
                        if was_mixed and not e.isModified():
                            return
                        self._edit_nodes_prop(target_ids, k, e.text())
                        e.setModified(False)

                    le.editingFinished.connect(_commit_str)
                else:
                    le.textChanged.connect(lambda txt, k=key: self._edit_nodes_prop(target_ids, k, txt))
                pform.addRow(label, le)

        _QUICK_SWATCHES = ("#FFE066", "#F2EAD9", "#FF5555", "#28AA55", "#38BDF8", "#C084FC", "#FF9922", "#111318")

        def _add_color_prop(label: str, key: str, default_hex: str = "#FFFFFF") -> None:
            wrap = QVBoxLayout()
            wrap.setSpacing(3)
            row = QHBoxLayout()
            row.setSpacing(4)
            cvals = [str(v or default_hex) for v in _prop_vals(key, default_hex)]
            mixed = _vals_mixed(cvals)
            val = cvals[0]
            le = _fit_w(QLineEdit("" if mixed else val))
            if mixed:
                le.setPlaceholderText(f"(混合，如 {val})")
            btn = QPushButton()
            btn.setFixedSize(24, 22)
            btn.setToolTip("打开完整调色板（批量统一改色）" if is_multi else "打开完整调色板")
            btn.setStyleSheet(f"background: {_parse_qcolor(val, default_hex).name()}; border: 1px solid #64748B; border-radius: 4px;")

            def _apply_hex(hx: str, k=key, b=btn, dhex=default_hex) -> None:
                if not hx:
                    return
                b.setStyleSheet(f"background: {_parse_qcolor(hx, dhex).name()}; border: 1px solid #64748B; border-radius: 4px;")
                self._edit_nodes_prop(target_ids, k, hx)

            def _pick(e=le, dhex=default_hex, lbl_s=label) -> None:
                c = QColorDialog.getColor(_parse_qcolor(e.text() or val, dhex), self, f"选择{lbl_s}")
                if c.isValid():
                    hx = c.name().upper()
                    e.setText(hx)
                    e.setModified(False)
                    _apply_hex(hx)

            def _commit_hex(e=le, was_mixed=mixed) -> None:
                if was_mixed and not e.isModified():
                    return
                txt = e.text().strip()
                if txt:
                    _apply_hex(txt)
                    e.setModified(False)

            btn.clicked.connect(_pick)
            le.editingFinished.connect(_commit_hex)
            row.addWidget(le, 1)
            row.addWidget(btn)
            wrap.addLayout(row)

            # 一键 8 色快捷色块条
            sw_row = QHBoxLayout()
            sw_row.setSpacing(3)
            for sw in _QUICK_SWATCHES:
                sb = QPushButton()
                sb.setFixedSize(16, 14)
                sb.setToolTip(f"一键套用 {sw}" + ("（全部已选）" if is_multi else ""))
                sb.setStyleSheet(f"QPushButton {{ background: {sw}; border: 1px solid #64748B; border-radius: 3px; }}")
                sb.clicked.connect(lambda _c=False, hx=sw, e=le: (e.setText(hx), e.setModified(False), _apply_hex(hx)))
                sw_row.addWidget(sb)
            sw_row.addStretch(1)
            wrap.addLayout(sw_row)
            pform.addRow(label, wrap)

        def _add_image_prop(label: str, key: str) -> None:
            row = QHBoxLayout()
            row.setSpacing(4)
            ivals = [str(v or "") for v in _prop_vals(key, "")]
            mixed = _vals_mixed(ivals)
            le = _fit_w(QLineEdit("" if mixed else ivals[0]))
            le.setPlaceholderText("(多个不同贴图 — 选图/输入统一替换)" if mixed else "assets/... 或 MPQ 路径")
            btn = QPushButton("选图")
            btn.setFixedWidth(44)

            def _browse(e=le, k=key) -> None:
                proj_root = Path(self._cfg.project_path) if (self._cfg and self._cfg.project_path) else None
                dlg = _ImagePickerDialog(self._tex_cache, proj_root, e.text().strip() or ivals[0], self)
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                chosen = dlg.selected_path()
                if not chosen:
                    return
                e.setText(chosen)
                e.setModified(False)
                self._edit_nodes_prop(target_ids, k, chosen)

            def _commit_img(e=le, k=key, was_mixed=mixed) -> None:
                if was_mixed and not e.isModified():
                    return
                self._edit_nodes_prop(target_ids, k, e.text().strip())
                e.setModified(False)

            btn.clicked.connect(_browse)
            le.editingFinished.connect(_commit_img)
            row.addWidget(le, 1)
            row.addWidget(btn)
            pform.addRow(label, row)

        def _add_slice_prop(label: str = "九宫格(px):", px_key: str = "bg_slice_px", rel_key: str = "bg_slice") -> None:
            def _fmt_slice(pr: Dict[str, Any]) -> str:
                cpx = pr.get(px_key)
                crel = pr.get(rel_key)
                if isinstance(cpx, (list, tuple)) and len(cpx) >= 4 and any(float(x or 0) > 0 for x in cpx[:4]):
                    return ", ".join(str(int(float(x))) for x in cpx[:4])
                if isinstance(crel, (list, tuple)) and len(crel) >= 4 and any(float(x or 0) > 0 for x in crel[:4]):
                    return ", ".join(f"{float(x):.2f}" for x in crel[:4])
                return ""

            svals = [_fmt_slice(n.get("props") or {}) for n in sel_nodes]
            mixed = _vals_mixed(svals)
            le = _fit_w(QLineEdit("" if mixed else svals[0]))
            le.setPlaceholderText("(混合 — 输入回车统一设置)" if mixed else "左,上,右,下（如 16,16,16,16 或 0.15）")
            le.setToolTip("填 >1 数值按源图像素(bg_slice_px)九宫格切边，填 0~0.5 按比例(bg_slice)切边，留空关闭")

            def _commit_slice(e=le, was_mixed=mixed) -> None:
                if was_mixed and not e.isModified():
                    return
                raw = e.text().strip().replace("，", ",")
                e.setModified(False)
                if not raw:
                    self._edit_nodes_prop(target_ids, px_key, [0, 0, 0, 0], record_undo=True)
                    self._edit_nodes_prop(target_ids, rel_key, [], record_undo=False)
                    return
                parts = [p.strip() for p in raw.split(",") if p.strip()]
                try:
                    nums = [max(0.0, float(p)) for p in parts]
                except ValueError:
                    return
                if len(nums) == 1:
                    nums = [nums[0]] * 4
                elif len(nums) == 2:
                    nums = [nums[0], nums[1], nums[0], nums[1]]
                elif len(nums) < 4:
                    return
                nums = nums[:4]
                if max(nums) <= 0.5:
                    self._edit_nodes_prop(target_ids, rel_key, [round(v, 4) for v in nums], record_undo=True)
                    self._edit_nodes_prop(target_ids, px_key, [0, 0, 0, 0], record_undo=False)
                else:
                    self._edit_nodes_prop(target_ids, px_key, [int(round(v)) for v in nums], record_undo=True)
                    self._edit_nodes_prop(target_ids, rel_key, [], record_undo=False)

            le.editingFinished.connect(_commit_slice)
            pform.addRow(label, le)

        def _add_bool_prop(label: str, key: str, default_val: bool = False) -> None:
            bvals = [bool(v) for v in _prop_vals(key, default_val)]
            cb = QCheckBox(label)
            if _vals_mixed(bvals):
                cb.setTristate(True)
                cb.setCheckState(Qt.CheckState.PartiallyChecked)
            else:
                cb.setChecked(bvals[0])

            def _on_clicked(_c: bool, box=cb, k=key) -> None:
                if box.isTristate():
                    box.setTristate(False)
                    box.setChecked(True)
                    self._edit_nodes_prop(target_ids, k, True)
                else:
                    self._edit_nodes_prop(target_ids, k, box.isChecked())

            cb.clicked.connect(_on_clicked)
            pform.addRow("", cb)

        if not is_multi and wtype in ("icon_slot", "model3d", "image", "button"):
            btn_from_obj = QPushButton("🧩 从本项目物编一键填充（名称 / 图标 / 模型 / 说明）")
            btn_from_obj.setStyleSheet("QPushButton { background: rgba(99, 102, 241, 0.24); border: 1px solid rgba(129, 140, 248, 0.65); font-weight: 600; padding: 5px 6px; border-radius: 6px; }")
            btn_from_obj.clicked.connect(lambda: self._on_fill_from_object_editor(node["id"]))
            self.insp_layout.addWidget(btn_from_obj)

        if same_type and wtype == "panel":
            _add_str_prop("标题:", "title")
            mode_cb = _fit_w(QComboBox())
            mode_cb.addItem("自由定位（单窗口绝对坐标）", "free")
            mode_cb.addItem("流式自动排布", "flow")
            mode_cb.setCurrentIndex(0 if props.get("layout_mode", "free") == "free" else 1)
            mode_cb.currentIndexChanged.connect(lambda _i: self._edit_nodes_prop(target_ids, "layout_mode", str(mode_cb.currentData())))
            pform.addRow("排版:", mode_cb)

            anim_cb = _fit_w(QComboBox())
            for ak, albl in (("", "无动效"), ("pop", "弹入"), ("slide_up", "上滑"), ("fade", "淡入")):
                anim_cb.addItem(albl, ak)
            anim_cb.setCurrentIndex(max(0, anim_cb.findData(str(props.get("anim") or ""))))
            anim_cb.currentIndexChanged.connect(lambda _i: self._edit_nodes_prop(target_ids, "anim", str(anim_cb.currentData() or "")))
            pform.addRow("进场动效:", anim_cb)

            sp_alpha = QDoubleSpinBox()
            sp_alpha.setMinimumWidth(0)
            sp_alpha.setRange(0.0, 1.0)
            sp_alpha.setSingleStep(0.05)
            if is_multi:
                sp_alpha.setKeyboardTracking(False)
            sp_alpha.setValue(float(props.get("bg_alpha", 0.90)))
            sp_alpha.valueChanged.connect(lambda v: self._edit_nodes_prop(target_ids, "bg_alpha", round(v, 2)))
            pform.addRow("透明度:", sp_alpha)

            sp_pulse = QDoubleSpinBox()
            sp_pulse.setMinimumWidth(0)
            sp_pulse.setRange(0.0, 6.0)
            sp_pulse.setSingleStep(0.2)
            if is_multi:
                sp_pulse.setKeyboardTracking(False)
            sp_pulse.setValue(float(props.get("pulse_speed", 0.0) or 0.0))
            sp_pulse.setToolTip("> 0 时开启边框脉冲呼吸动效（如首领/低血量预警 2.2）")
            sp_pulse.valueChanged.connect(lambda v: self._edit_nodes_prop(target_ids, "pulse_speed", round(v, 2)))
            pform.addRow("脉冲频率:", sp_pulse)

            _add_color_prop("背景色:", "bg_color", "#111318")
            _add_color_prop("边框色:", "border_color", "#D9A844")
            _add_color_prop("主题色:", "accent_color", "#D9A844")
            _add_color_prop("发光边:", "glow_border", "#00000000")
            _add_image_prop("背景图:", "bg_texture")
            _add_slice_prop("九宫格(px):")

            for flag_k, flag_lbl in (
                ("no_titlebar", "隐藏标题栏"),
                ("no_inputs", "鼠标穿透（不挡点击）"),
                ("modal_dim", "模态全屏压暗"),
            ):
                _add_bool_prop(flag_lbl, flag_k, False)

        elif same_type and wtype == "clip_box":
            mode_cb = _fit_w(QComboBox())
            mode_cb.addItem("自由定位（绝对坐标）", "free")
            mode_cb.addItem("流式自动排布", "flow")
            mode_cb.setCurrentIndex(0 if props.get("layout_mode", "free") == "free" else 1)
            mode_cb.currentIndexChanged.connect(lambda _i: self._edit_nodes_prop(target_ids, "layout_mode", str(mode_cb.currentData())))
            pform.addRow("排版:", mode_cb)

            sp_alpha = QDoubleSpinBox()
            sp_alpha.setMinimumWidth(0)
            sp_alpha.setRange(0.0, 1.0)
            sp_alpha.setSingleStep(0.05)
            if is_multi:
                sp_alpha.setKeyboardTracking(False)
            sp_alpha.setValue(float(props.get("bg_alpha", 0.72)))
            sp_alpha.valueChanged.connect(lambda v: self._edit_nodes_prop(target_ids, "bg_alpha", round(v, 2)))
            pform.addRow("透明度:", sp_alpha)

            _add_color_prop("背景色:", "bg_color", "#0E1117")
            _add_color_prop("边框色:", "border_color", "#64748B")
            _add_image_prop("背景图:", "bg_texture")
            _add_slice_prop("九宫格(px):")
            for flag_k, flag_lbl in (("scroll", "启用纵向滚动条"), ("border", "显示容器边框")):
                _add_bool_prop(flag_lbl, flag_k, True)

        elif same_type and wtype == "header_banner":
            _add_str_prop("左侧标题:", "left")
            _add_str_prop("右侧副标:", "right")
            _add_color_prop("主题条色:", "accent", "#D9A844")
            _add_image_prop("横幅贴图:", "bg_texture")
            _add_slice_prop("九宫格(px):")
            _add_image_prop("左侧图标:", "icon")

        elif same_type and wtype == "text":
            _add_str_prop("内容:", "text", multiline=True)
            _add_color_prop("颜色:", "color", "#F2EAD9")
            sp_fs = QSpinBox()
            sp_fs.setMinimumWidth(0)
            sp_fs.setRange(6, 120)
            sp_fs.setToolTip("文本像素字号（6~120 px），可直接输入、点上下箭头或点击下方常用字号")
            fs_vals = [max(6, min(120, int(v or 17))) for v in _prop_vals("font_size", 17)]
            sp_fs.setValue(fs_vals[0])

            def _commit_fs(v: Optional[int] = None, box=sp_fs) -> None:
                val = int(box.value() if v is None else v)
                self._edit_nodes_prop(target_ids, "font_size", val)

            sp_fs.valueChanged.connect(lambda v: _commit_fs(int(v)))
            sp_fs.editingFinished.connect(lambda: _commit_fs(None))

            fs_wrap = QVBoxLayout()
            fs_wrap.setSpacing(3)
            fs_wrap.addWidget(sp_fs)
            fs_quick = QHBoxLayout()
            fs_quick.setSpacing(2)
            for qfs in (12, 14, 16, 18, 22, 28, 36):
                fb = QPushButton(str(qfs))
                fb.setMinimumWidth(0)
                fb.setFixedHeight(20)
                fb.setToolTip(f"一键设为 {qfs} px")
                fb.setStyleSheet("QPushButton { padding: 0px 3px; font-size: 10px; }")
                fb.clicked.connect(lambda _c=False, sz=qfs, box=sp_fs: (box.setValue(sz), _commit_fs(sz)))
                fs_quick.addWidget(fb, 1)
            fs_wrap.addLayout(fs_quick)
            pform.addRow("字号(px):", fs_wrap)

            # 水平对齐（左 / 中 / 右）
            h_vals = [str(v or "left").lower() for v in _prop_vals("align", "left")]
            h_mixed = _vals_mixed(h_vals)
            h_cb = _fit_w(QComboBox())
            if h_mixed:
                h_cb.addItem("(混合 — 选择水平对齐)", "__MIXED__")
            for ak, albl in (("left", "⬅ 左对齐"), ("center", "↔ 水平居中"), ("right", "➡ 右对齐")):
                h_cb.addItem(albl, ak)
            h_cb.setCurrentIndex(0 if h_mixed else max(0, h_cb.findData(h_vals[0])))

            def _on_halign(_i: int, cb=h_cb) -> None:
                val = cb.currentData()
                if val and val != "__MIXED__":
                    self._edit_nodes_prop(target_ids, "align", str(val))

            h_cb.currentIndexChanged.connect(_on_halign)
            pform.addRow("水平对齐:", h_cb)

            # 垂直对齐（上 / 中 / 下）
            v_vals = [str(v or "top").lower() for v in _prop_vals("valign", "top")]
            v_mixed = _vals_mixed(v_vals)
            v_cb = _fit_w(QComboBox())
            if v_mixed:
                v_cb.addItem("(混合 — 选择垂直对齐)", "__MIXED__")
            for vk, vlbl in (("top", "⬆ 顶部对齐"), ("center", "↕ 垂直居中"), ("bottom", "⬇ 底部对齐")):
                v_cb.addItem(vlbl, vk)
            v_cb.setCurrentIndex(0 if v_mixed else max(0, v_cb.findData(v_vals[0])))

            def _on_valign(_i: int, cb=v_cb) -> None:
                val = cb.currentData()
                if val and val != "__MIXED__":
                    self._edit_nodes_prop(target_ids, "valign", str(val))

            v_cb.currentIndexChanged.connect(_on_valign)
            pform.addRow("垂直对齐:", v_cb)

            _add_bool_prop("自动换行", "wrap", True)

        elif same_type and wtype == "button":
            _add_str_prop("按钮文字:", "label")
            _add_color_prop("按钮底色:", "color", "#38527A")
            _add_color_prop("文字颜色:", "text_color", "#FFF6E0")
            _add_color_prop("边框颜色:", "border_color", "#00000000")
            _add_image_prop("皮肤贴图:", "bg_texture")
            _add_slice_prop("九宫格(px):")
            _add_image_prop("按钮图标:", "icon")
            _add_bool_prop("禁用状态", "disabled", False)

        elif same_type and wtype == "checkbox":
            _add_str_prop("选项文字:", "label")
            _add_bool_prop("默认勾选", "checked", True)
            _add_color_prop("勾选色:", "color", "#D9A844")
            _add_color_prop("文字颜色:", "text_color", "#F2EAD9")
            _add_bool_prop("禁用状态", "disabled", False)

        elif same_type and wtype == "slider":
            _add_str_prop("滑块标签:", "label")
            for fk, flbl, rng in (("value", "当前值:", (-99999.0, 99999.0)), ("min", "最小值:", (-99999.0, 99999.0)), ("max", "最大值:", (-99999.0, 99999.0))):
                sp = QDoubleSpinBox()
                sp.setMinimumWidth(0)
                sp.setDecimals(2)
                sp.setRange(rng[0], rng[1])
                sp.setSingleStep(0.1)
                if is_multi:
                    sp.setKeyboardTracking(False)
                sp.setValue(float(props.get(fk, 0.5 if fk == "value" else (0.0 if fk == "min" else 1.0))))
                sp.valueChanged.connect(lambda v, k=fk: self._edit_nodes_prop(target_ids, k, round(v, 3)))
                pform.addRow(flbl, sp)
            _add_str_prop("显示格式:", "format")
            _add_color_prop("滑块颜色:", "color", "#D9A844")
            _add_color_prop("文字颜色:", "text_color", "#F2EAD9")
            _add_bool_prop("禁用状态", "disabled", False)

        elif same_type and wtype == "input_text":
            _add_str_prop("右侧标签:", "label")
            _add_str_prop("初始文本:", "value")
            _add_str_prop("占位提示:", "hint")
            sp_ml = QSpinBox()
            sp_ml.setMinimumWidth(0)
            sp_ml.setRange(8, 2048)
            if is_multi:
                sp_ml.setKeyboardTracking(False)
            sp_ml.setValue(int(props.get("max_len", 128) or 128))
            sp_ml.valueChanged.connect(lambda v: self._edit_nodes_prop(target_ids, "max_len", int(v)))
            pform.addRow("最大字数:", sp_ml)
            _add_color_prop("底色:", "bg_color", "#141821")
            _add_color_prop("边框色:", "border_color", "#64748B")
            _add_color_prop("文字色:", "text_color", "#F2EAD9")
            _add_bool_prop("禁用状态", "disabled", False)

        elif same_type and wtype == "progress":
            sp_val = QDoubleSpinBox()
            sp_val.setRange(0.0, 1.0)
            sp_val.setSingleStep(0.05)
            if is_multi:
                sp_val.setKeyboardTracking(False)
            sp_val.setValue(float(props.get("value", 0.75)))
            sp_val.valueChanged.connect(lambda v: self._edit_nodes_prop(target_ids, "value", round(v, 3)))
            pform.addRow("预览进度:", sp_val)
            _add_str_prop("覆盖文字:", "overlay")
            _add_color_prop("填充颜色:", "color", "#28AA55")
            _add_color_prop("残影颜色:", "trail_color", "#FFFFFFCC")
            _add_color_prop("边框颜色:", "border_color", "#00000000")
            _add_image_prop("底框贴图:", "bg_texture")
            _add_image_prop("填充贴图:", "fill_texture")
            _add_slice_prop("九宫格(px):")

        elif same_type and wtype == "icon_slot":
            _add_image_prop("图标路径:", "path")
            _add_image_prop("底槽贴图:", "bg_texture")
            _add_image_prop("外框贴图:", "frame_texture")
            _add_slice_prop("九宫格(px):")
            _add_color_prop("品质边框:", "border_color", "#D9A844")
            _add_color_prop("外发光边:", "glow_border", "#00000000")
            _add_str_prop("左上热键:", "hotkey")
            _add_str_prop("右下角标:", "corner_text")
            _add_bool_prop("圆形头像裁切", "circle_mask", False)

        elif same_type and wtype == "image":
            _add_image_prop("图片路径:", "path")
            _add_slice_prop("九宫格(px):")
            sp_a = QDoubleSpinBox()
            sp_a.setRange(0.0, 1.0)
            sp_a.setSingleStep(0.05)
            if is_multi:
                sp_a.setKeyboardTracking(False)
            sp_a.setValue(float(props.get("alpha", 1.0)))
            sp_a.valueChanged.connect(lambda v: self._edit_nodes_prop(target_ids, "alpha", round(v, 2)))
            pform.addRow("透明度:", sp_a)
            _add_color_prop("可选边框:", "border_color", "#00000000")

        elif same_type and wtype == "model3d":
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
                for sn in sel_nodes:
                    pr = sn.setdefault("props", {})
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
                mvals = [str(v or "") for v in _prop_vals(key_m, "")]
                mmixed = _vals_mixed(mvals)
                mle = _fit_w(QLineEdit("" if mmixed else mvals[0]))
                mle.setPlaceholderText("(多个不同模型)" if mmixed else "模型路径（如 units\\...\\Hero.mdx）")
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
                    le.setModified(False)
                    self._edit_nodes_prop(target_ids, k, chosen)

                def _commit_mdx(le=mle, k=key_m, was_mixed=mmixed) -> None:
                    if was_mixed and not le.isModified():
                        return
                    self._edit_nodes_prop(target_ids, k, le.text().strip())
                    le.setModified(False)

                mbtn.clicked.connect(_browse_mdx)
                mle.editingFinished.connect(_commit_mdx)
                mrow.addWidget(mle, 1)
                mrow.addWidget(mbtn)
                pform.addRow(lbl_m, mrow)

            _add_image_prop("回退图标:", "fallback_icon")

            tc_cb = QComboBox()
            team_names = ["0 红色", "1 蓝色", "2 青色", "3 紫色", "4 黄色", "5 橙色", "6 绿色", "7 粉色", "8 灰色", "9 浅蓝", "10 深绿", "11 棕色"]
            for ti, tlbl in enumerate(team_names):
                tc_cb.addItem(tlbl, ti)
            tc_cb.setCurrentIndex(max(0, min(11, int(props.get("team_color", 0) or 0))))
            tc_cb.currentIndexChanged.connect(lambda _i: self._edit_nodes_prop(target_ids, "team_color", int(tc_cb.currentData() or 0)))
            pform.addRow("队伍染色:", tc_cb)
            _add_color_prop("视口边框:", "border_color", "#D9A844")

        elif same_type and wtype == "stat_row":
            def _add_font_size_prop(label: str, key: str, default_sz: int = 15) -> None:
                sp = QSpinBox()
                sp.setMinimumWidth(0)
                sp.setRange(6, 120)
                fvals = [max(6, min(120, int(v or default_sz))) for v in _prop_vals(key, default_sz)]
                sp.setValue(fvals[0])

                def _commit(v: Optional[int] = None, box=sp, k=key) -> None:
                    val = int(box.value() if v is None else v)
                    self._edit_nodes_prop(target_ids, k, val)

                sp.valueChanged.connect(lambda v: _commit(int(v)))
                sp.editingFinished.connect(lambda: _commit(None))
                wrap_f = QVBoxLayout()
                wrap_f.setSpacing(3)
                wrap_f.addWidget(sp)
                qrow = QHBoxLayout()
                qrow.setSpacing(2)
                for qfs in (12, 14, 16, 18, 22, 28):
                    fb = QPushButton(str(qfs))
                    fb.setMinimumWidth(0)
                    fb.setFixedHeight(20)
                    fb.setToolTip(f"一键设为 {qfs} px")
                    fb.setStyleSheet("QPushButton { padding: 0px 3px; font-size: 10px; }")
                    fb.clicked.connect(lambda _c=False, sz=qfs, box=sp: (box.setValue(sz), _commit(sz)))
                    qrow.addWidget(fb, 1)
                wrap_f.addLayout(qrow)
                pform.addRow(label, wrap_f)

            _add_str_prop("左侧文字:", "left")
            _add_color_prop("左侧颜色:", "left_color", "#FFCC44")
            _add_font_size_prop("左侧字号(px):", "left_font_size", 15)
            _add_str_prop("右侧文字:", "right")
            _add_color_prop("右侧颜色:", "right_color", "#E6ECF5")
            _add_font_size_prop("右侧字号(px):", "right_font_size", 15)

        elif same_type and wtype == "separator":
            _add_color_prop("线条颜色:", "color", "#9E824888")

        elif same_type and wtype == "sparkline":
            _add_str_prop("覆盖标题:", "overlay")
            _add_color_prop("曲线颜色:", "color", "#66EE99")

        elif same_type and wtype == "button_row":
            _add_image_prop("统一底图:", "bg_texture")
            _add_slice_prop("九宫格(px):")
            if not is_multi:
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
                    self._edit_nodes_prop(target_ids, "buttons", parsed)

                te.textChanged.connect(_apply_brow)
                pform.addRow("按钮列表:", te)

        elif same_type and wtype == "tabs":
            _add_image_prop("常态底图:", "bg_texture")
            _add_image_prop("激活底图:", "active_bg_texture")
            _add_slice_prop("九宫格(px):")
            sp_act = QSpinBox()
            sp_act.setMinimumWidth(0)
            sp_act.setRange(0, 20)
            if is_multi:
                sp_act.setKeyboardTracking(False)
            sp_act.setValue(int(props.get("active_index", 0) or 0))
            sp_act.valueChanged.connect(lambda v: self._edit_nodes_prop(target_ids, "active_index", int(v)))
            pform.addRow("激活索引:", sp_act)

            if not is_multi:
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
                    self._edit_nodes_prop(target_ids, "items", parsed)

                te.textChanged.connect(_apply_tabs)
                pform.addRow("页签列表:", te)

        elif same_type and wtype == "grid":
            _add_image_prop("卡底贴图:", "card_bg_texture")
            _add_slice_prop("卡底九宫格:", "card_bg_slice_px", "card_bg_slice")
            _add_image_prop("按钮贴图:", "btn_bg_texture")
            sp_cols = QSpinBox()
            sp_cols.setMinimumWidth(0)
            sp_cols.setRange(1, 8)
            if is_multi:
                sp_cols.setKeyboardTracking(False)
            sp_cols.setValue(int(props.get("cols", 3) or 3))
            sp_cols.valueChanged.connect(lambda v: self._edit_nodes_prop(target_ids, "cols", int(v)))
            pform.addRow("列数:", sp_cols)

            sp_ch = QSpinBox()
            sp_ch.setMinimumWidth(0)
            sp_ch.setRange(48, 360)
            if is_multi:
                sp_ch.setKeyboardTracking(False)
            sp_ch.setValue(int(props.get("card_h", 116) or 116))
            sp_ch.valueChanged.connect(lambda v: self._edit_nodes_prop(target_ids, "card_h", int(v)))
            pform.addRow("卡片高度:", sp_ch)

            if not is_multi:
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
                    self._edit_nodes_prop(target_ids, "cards", parsed)

                te.textChanged.connect(_apply_grid)
                pform.addRow("示例卡片:", te)

        elif same_type and wtype == "minimap":
            _add_image_prop("底图路径:", "path")
            _add_color_prop("边框颜色:", "border_color", "#D9A844")

        elif not same_type:
            # 混合类型多选：自动取各选中类型的公共样式属性交集进行批量修改
            common_keys: Optional[set[str]] = None
            for wt in types_set:
                try:
                    dkeys = set((create_default_widget(wt, "_tmp").get("props") or {}).keys())
                except Exception:
                    dkeys = set()
                common_keys = dkeys if common_keys is None else (common_keys & dkeys)
            common_keys = common_keys or set()
            shown_any = False
            if "bg_texture" in common_keys:
                _add_image_prop("公共底图:", "bg_texture")
                shown_any = True
            if "bg_slice_px" in common_keys or "bg_slice" in common_keys:
                _add_slice_prop("九宫格(px):")
                shown_any = True
            if "bg_color" in common_keys:
                _add_color_prop("背景色:", "bg_color", "#111318")
                shown_any = True
            if "border_color" in common_keys:
                _add_color_prop("边框颜色:", "border_color", "#D9A844")
                shown_any = True
            if "glow_border" in common_keys:
                _add_color_prop("外发光边:", "glow_border", "#00000000")
                shown_any = True
            if "color" in common_keys:
                _add_color_prop("主色:", "color", "#D9A844")
                shown_any = True
            if "text_color" in common_keys:
                _add_color_prop("文字颜色:", "text_color", "#F2EAD9")
                shown_any = True
            if "bg_alpha" in common_keys:
                sp_a = QDoubleSpinBox()
                sp_a.setRange(0.0, 1.0)
                sp_a.setSingleStep(0.05)
                sp_a.setKeyboardTracking(False)
                sp_a.setValue(float(props.get("bg_alpha", 0.9)))
                sp_a.valueChanged.connect(lambda v: self._edit_nodes_prop(target_ids, "bg_alpha", round(v, 2)))
                pform.addRow("透明度:", sp_a)
                shown_any = True
            if "disabled" in common_keys:
                _add_bool_prop("禁用状态", "disabled", False)
                shown_any = True
            if not shown_any:
                mtip = QLabel("当前选中了不同类型控件且无公共外观字段；可修改上方基础属性（父容器/显隐/锁定/锚点/宽高/整体偏移）或下方绑定字段；框选同类型控件可批量修改全部专属样式。")
                mtip.setObjectName("Muted")
                mtip.setWordWrap(True)
                mtip.setStyleSheet("font-size: 11px;")
                pform.addRow(mtip)

        self.insp_layout.addLayout(pform)

        # 精简直观的事件与数据绑定（纯展示控件隐藏无关点击事件区）
        b_hdr = QLabel("🔗 批量事件与动态数据" if is_multi else "🔗 事件与动态数据")
        b_hdr.setStyleSheet("font-weight: 700; padding-top: 4px;")
        self.insp_layout.addWidget(b_hdr)

        bform = _mk_form()
        _clickable_types = ("button", "icon_slot", "model3d", "image", "checkbox", "slider", "input_text")

        if all(n["type"] in _clickable_types for n in sel_nodes):
            amodes = [str(n.get("action_mode") or ("callback" if n.get("action") else "none")) for n in sel_nodes]
            amode_mixed = _vals_mixed(amodes)
            cur_amode = amodes[0]
            mode_cb = _fit_w(QComboBox())
            if amode_mixed:
                mode_cb.addItem("(混合 — 选择统一点击行为)", "__MIXED__")
            for mk, mlbl in ACTION_MODES.items():
                mode_cb.addItem(mlbl, mk)
            mode_cb.setCurrentIndex(0 if amode_mixed else max(0, mode_cb.findData(cur_amode)))

            def _on_amode_changed(_i: int) -> None:
                val = mode_cb.currentData()
                if val == "__MIXED__" or not val:
                    return
                self._edit_nodes_field(target_ids, "action_mode", str(val), rebuild_inspector=True)

            mode_cb.currentIndexChanged.connect(_on_amode_changed)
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
                for sn in sel_nodes:
                    sn["action_mode"] = pmode
                    if pact:
                        sn["action"] = pact
                self._set_dirty(True)
                self._rebuild_scene_and_tree()
                self._schedule_live_push()

            act_preset_cb.currentIndexChanged.connect(_apply_act_preset)
            bform.addRow("快选:", act_preset_cb)

            if not amode_mixed and cur_amode == "toggle_panel":
                tgt_cb = _fit_w(QComboBox())
                for w in self._doc.get("widgets", []):
                    if w["type"] == "panel":
                        tgt_cb.addItem(f"{w.get('name') or w['id']} ({w['id']})", w["id"])
                tidx = tgt_cb.findData(str(node.get("action") or ""))
                if tidx >= 0:
                    tgt_cb.setCurrentIndex(tidx)
                tgt_cb.currentIndexChanged.connect(lambda _i: self._edit_nodes_field(target_ids, "action", str(tgt_cb.currentData() or ""), rebuild_inspector=False))
                bform.addRow("面板:", tgt_cb)
            elif not amode_mixed and cur_amode not in ("none", "close_self"):
                act_vals = [str(n.get("action") or "") for n in sel_nodes]
                act_mixed = _vals_mixed(act_vals)
                act_e = _fit_w(QLineEdit("" if act_mixed else act_vals[0]))
                act_e.setPlaceholderText("(多个不同事件)" if act_mixed else "自定义事件名，如 ui:confirm")

                def _commit_act(e=act_e, was_mixed=act_mixed) -> None:
                    if was_mixed and not e.isModified():
                        return
                    self._edit_nodes_field(target_ids, "action", e.text().strip(), rebuild_inspector=False)
                    e.setModified(False)

                act_e.editingFinished.connect(_commit_act)
                bform.addRow("事件:", act_e)

                if self._on_jump_to_blueprint_ui_event is not None and not act_mixed:
                    btn_bp_bind = QPushButton("🔌 在蓝图中绑定 / 定位此事件")
                    btn_bp_bind.setToolTip("跳转到「🔌 蓝图编辑器」，自动定位或新建监听该 UI 事件的蓝图触发节点")

                    def _jump_bp(_=False, e=act_e, am=cur_amode, wid=node["id"]) -> None:
                        ev = e.text().strip() or f"ui:{wid}"
                        if not e.text().strip():
                            self._edit_nodes_field(target_ids, "action", ev, rebuild_inspector=False)
                        self._on_jump_to_blueprint_ui_event(ev, am)

                    btn_bp_bind.clicked.connect(_jump_bp)
                    bform.addRow("", btn_bp_bind)

            if not amode_mixed and cur_amode == "sync":
                pay_vals = [str(n.get("action_payload") or "") for n in sel_nodes]
                pay_mixed = _vals_mixed(pay_vals)
                pay_e = _fit_w(QLineEdit("" if pay_mixed else pay_vals[0]))
                pay_e.setPlaceholderText("(多个不同参数)" if pay_mixed else '可选 JSON 参数，如 {"id": 1}')

                def _commit_pay(e=pay_e, was_mixed=pay_mixed) -> None:
                    if was_mixed and not e.isModified():
                        return
                    self._edit_nodes_field(target_ids, "action_payload", e.text().strip(), rebuild_inspector=False)
                    e.setModified(False)

                pay_e.editingFinished.connect(_commit_pay)
                bform.addRow("参数:", pay_e)

        # 数据键（可下拉选择常用通用键，也可自由输入）
        bind_vals = [str(n.get("bind_key") or "") for n in sel_nodes]
        bind_mixed = _vals_mixed(bind_vals)
        bind_cb = _fit_w(QComboBox())
        bind_cb.setEditable(True)
        bind_cb.addItem("", "")
        for dk, dlbl in COMMON_DATA_KEYS:
            bind_cb.addItem(f"{dk} — {dlbl}", dk)
        bind_cb.setCurrentText("" if bind_mixed else bind_vals[0])
        if bind_mixed and bind_cb.lineEdit() is not None:
            bind_cb.lineEdit().setPlaceholderText("(多个不同数据键)")

        def _commit_bind(from_pick: bool = False) -> None:
            if not from_pick and bind_mixed and bind_cb.lineEdit() is not None and not bind_cb.lineEdit().isModified():
                return
            raw = bind_cb.currentText().split("—", 1)[0].strip()
            self._edit_nodes_field(target_ids, "bind_key", raw, rebuild_inspector=False)
            if bind_cb.lineEdit() is not None:
                bind_cb.lineEdit().setModified(False)
            self._rebuild_mock_data_tab()

        bind_cb.activated.connect(lambda _i: _commit_bind(True))
        if bind_cb.lineEdit() is not None:
            bind_cb.lineEdit().editingFinished.connect(lambda: _commit_bind(False))
        bform.addRow("数据:", bind_cb)

        # 显隐键（可下拉选择常用布尔键，也可自由输入）
        vis_kvals = [str(n.get("visible_key") or "") for n in sel_nodes]
        vis_kmixed = _vals_mixed(vis_kvals)
        vis_cb = _fit_w(QComboBox())
        vis_cb.setEditable(True)
        vis_cb.addItem("", "")
        for vk, vlbl in COMMON_VISIBLE_KEYS:
            vis_cb.addItem(f"{vk}  —  {vlbl}", vk)
        vis_cb.setCurrentText("" if vis_kmixed else vis_kvals[0])
        if vis_kmixed and vis_cb.lineEdit() is not None:
            vis_cb.lineEdit().setPlaceholderText("(多个不同显隐键)")

        def _commit_vis(from_pick: bool = False) -> None:
            if not from_pick and vis_kmixed and vis_cb.lineEdit() is not None and not vis_cb.lineEdit().isModified():
                return
            raw = vis_cb.currentText().split("—", 1)[0].strip()
            self._edit_nodes_field(target_ids, "visible_key", raw, rebuild_inspector=False)
            if vis_cb.lineEdit() is not None:
                vis_cb.lineEdit().setModified(False)
            self._rebuild_mock_data_tab()

        vis_cb.activated.connect(lambda _i: _commit_vis(True))
        if vis_cb.lineEdit() is not None:
            vis_cb.lineEdit().editingFinished.connect(lambda: _commit_vis(False))
        bform.addRow("显隐键:", vis_cb)

        tip_vals = [str(n.get("tooltip") or "") for n in sel_nodes]
        tip_mixed = _vals_mixed(tip_vals)
        tip_e = QLineEdit("" if tip_mixed else tip_vals[0])
        tip_e.setPlaceholderText("(多个不同提示)" if tip_mixed else "鼠标悬停提示文字（支持 {{变量}}）")

        def _commit_tip(e=tip_e, was_mixed=tip_mixed) -> None:
            if was_mixed and not e.isModified():
                return
            self._edit_nodes_field(target_ids, "tooltip", e.text(), rebuild_inspector=False)
            e.setModified(False)

        tip_e.editingFinished.connect(_commit_tip)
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
        self._edit_nodes_field([wid], key, value, rebuild_inspector=rebuild_inspector)

    def _edit_nodes_field(self, wids: List[str], key: str, value: Any, *, rebuild_inspector: bool = True) -> None:
        nodes = [n for n in (self._find_node(wid) for wid in wids) if n is not None]
        if key in ("x", "y", "w", "h"):
            nodes = [n for n in nodes if not n.get("locked")]
        changed = [n for n in nodes if n.get(key) != value]
        if not changed:
            return
        self._push_edit_undo(wids, "field", key, value)
        has_parent_with_kids = False
        for node in changed:
            node[key] = value
            if self._descendant_ids(node["id"]):
                has_parent_with_kids = True
        self._set_dirty(True)
        if rebuild_inspector or has_parent_with_kids:
            self._rebuild_scene_and_tree()
        else:
            panel_rects = self._compute_panel_rects()
            for node in changed:
                it = self._items_by_id.get(node["id"])
                if it is not None:
                    it.sync_from_node(node, self._compute_abs_rect(node, panel_rects))
            if self._audit_enabled:
                self.run_geometry_audit(show_summary=False)
            self._update_code_and_json_preview()
        self._schedule_live_push()

    def _edit_node_prop(self, wid: str, prop_key: str, value: Any, *, record_undo: bool = True) -> None:
        self._edit_nodes_prop([wid], prop_key, value, record_undo=record_undo)

    def _edit_nodes_prop(self, wids: List[str], prop_key: str, value: Any, *, record_undo: bool = True) -> None:
        nodes = [n for n in (self._find_node(wid) for wid in wids) if n is not None]
        changed = [n for n in nodes if (n.get("props") or {}).get(prop_key) != value]
        if not changed:
            return
        if record_undo:
            self._push_edit_undo(wids, "props", prop_key, value)
        for node in changed:
            props = node.setdefault("props", {})
            props[prop_key] = copy.deepcopy(value)
            it = self._items_by_id.get(node["id"])
            if it is not None:
                if prop_key in ("font_size", "left_font_size", "right_font_size", "text", "left", "right", "wrap", "align", "valign"):
                    it.prepareGeometryChange()
                it.update()
        self.scene.update()
        self.canvas_view.viewport().update()
        self._set_dirty(True)
        self._schedule_code_preview()
        self._schedule_live_push()

    def _change_node_anchor(self, wid: str, new_anchor: str) -> None:
        self._change_nodes_anchor([wid], new_anchor)

    def _change_nodes_anchor(self, wids: List[str], new_anchor: str) -> None:
        nodes = [n for n in (self._find_node(wid) for wid in wids) if n is not None and n.get("anchor") != new_anchor]
        if not nodes:
            return
        self._push_undo()
        panel_rects = self._compute_panel_rects()
        for node in nodes:
            ax, ay, w, h = self._compute_abs_rect(node, panel_rects)
            node["anchor"] = new_anchor
            self._apply_abs_rect_to_node(node, ax, ay, w, h, panel_rects)
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _reparent_node(self, wid: str, new_parent_id: str) -> None:
        self._reparent_nodes([wid], new_parent_id)

    def _reparent_nodes(self, wids: List[str], new_parent_id: str) -> None:
        valid_nodes: List[Dict[str, Any]] = []
        for wid in wids:
            node = self._find_node(wid)
            if node is None or str(node.get("parent") or "") == new_parent_id:
                continue
            if new_parent_id == wid or new_parent_id in self._descendant_ids(wid):
                continue
            valid_nodes.append(node)
        if not valid_nodes:
            return
        self._push_undo()
        old_panel_rects = self._compute_panel_rects()
        saved_abs = {n["id"]: self._compute_abs_rect(n, old_panel_rects) for n in valid_nodes}
        for node in valid_nodes:
            node["parent"] = new_parent_id
        new_panel_rects = self._compute_panel_rects()
        for node in valid_nodes:
            ax, ay, w, h = saved_abs[node["id"]]
            self._apply_abs_rect_to_node(node, ax, ay, w, h, new_panel_rects)
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()

    def _nudge_nodes(self, wids: List[str], dx: float, dy: float) -> bool:
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            return False
        sel_set = set(wids)
        targets = []
        for wid in wids:
            node = self._find_node(wid)
            if node is None or node.get("locked"):
                continue
            if self._has_selected_ancestor(wid, sel_set):
                continue
            targets.append(node)
        if not targets:
            return False
        self._push_undo()
        for node in targets:
            node["x"] = round(float(node.get("x", 0.0)) + dx, 1)
            node["y"] = round(float(node.get("y", 0.0)) + dy, 1)
        self._set_dirty(True)
        self._rebuild_scene_and_tree()
        self._schedule_live_push()
        return True

    # ── P2-8 多布局叠层参考 & P2-9 碰撞/越界红框审计 ───────────────────────

    def _load_ref_docs(self) -> None:
        docs: List[Dict[str, Any]] = []
        valid_files: List[Path] = []
        cur_res = self._current_file.resolve() if (self._current_file and self._current_file.is_file()) else None
        for fp in self._ref_layout_files:
            if not fp.is_file():
                continue
            if cur_res is not None and fp.resolve() == cur_res:
                continue
            try:
                docs.append(load_layout_file(fp))
                valid_files.append(fp)
            except Exception:
                continue
        self._ref_layout_files = valid_files
        self._ref_docs_cache = docs
        n = len(docs)
        self.btn_ref_overlay.setText(f"📑 叠层参考 ({n})" if n else "📑 叠层参考")

    def _refresh_ref_overlay_menu(self) -> None:
        self.ref_overlay_menu.clear()
        cur_res = self._current_file.resolve() if (self._current_file and self._current_file.is_file()) else None
        files = sorted(self._layouts_dir.glob("*.ui.json")) if (self._layouts_dir and self._layouts_dir.is_dir()) else []
        selected_res = {p.resolve() for p in self._ref_layout_files if p.is_file()}
        other_files = [f for f in files if cur_res is None or f.resolve() != cur_res]
        if not other_files:
            empty_act = self.ref_overlay_menu.addAction("(项目内暂无其他 .ui.json 可叠层)")
            empty_act.setEnabled(False)
        else:
            for f in other_files:
                act = self.ref_overlay_menu.addAction(f.name)
                act.setCheckable(True)
                act.setChecked(f.resolve() in selected_res)
                act.toggled.connect(lambda checked, p=f: self._toggle_ref_layout(p, checked))
        self.ref_overlay_menu.addSeparator()
        op_menu = self.ref_overlay_menu.addMenu("参考层透明度")
        for pct in (35, 55, 80):
            oa = op_menu.addAction(f"{pct}%")
            oa.setCheckable(True)
            oa.setChecked(abs(self._ref_opacity - pct / 100.0) < 0.05)
            oa.triggered.connect(lambda _c=False, v=pct / 100.0: self._set_ref_opacity(v))
        act_top = self.ref_overlay_menu.addAction("参考层置于顶层（默认垫底）")
        act_top.setCheckable(True)
        act_top.setChecked(self._ref_on_top)
        act_top.toggled.connect(self._set_ref_on_top)
        if self._ref_layout_files:
            self.ref_overlay_menu.addSeparator()
            self.ref_overlay_menu.addAction("🧹 清除全部参考叠层", self._clear_ref_overlays)

    def _toggle_ref_layout(self, path: Path, enabled: bool) -> None:
        res = path.resolve()
        self._ref_layout_files = [p for p in self._ref_layout_files if p.resolve() != res]
        if enabled:
            self._ref_layout_files.append(path)
        self._rebuild_scene_and_tree()

    def _set_ref_opacity(self, alpha: float) -> None:
        self._ref_opacity = max(0.15, min(1.0, float(alpha)))
        self._rebuild_scene_and_tree()

    def _set_ref_on_top(self, on_top: bool) -> None:
        self._ref_on_top = bool(on_top)
        self._rebuild_scene_and_tree()

    def _clear_ref_overlays(self) -> None:
        self._ref_layout_files.clear()
        self._ref_docs_cache.clear()
        self._rebuild_scene_and_tree()

    def _on_audit_toggled(self, checked: bool) -> None:
        self._audit_enabled = bool(checked)
        if checked:
            self.run_geometry_audit(show_summary=True)
        else:
            self.canvas_view.clear_audit_issues()
            self.status_hint_lbl.setText("已关闭碰撞/越界红框检测")

    def run_geometry_audit(self, *, show_summary: bool = False) -> List[Dict[str, Any]]:
        """执行一键碰撞重叠 / 越界红框检测并刷新画布高亮。"""
        issues = audit_layout_geometry(self._doc, ref_docs=self._ref_docs_cache or None)
        self.canvas_view.set_audit_issues(issues)
        if not issues:
            self.status_hint_lbl.setText("✅ 布局审计通过：无重叠、无越界")
        else:
            n_oob = sum(1 for i in issues if i["kind"] in ("out_of_bounds", "parent_overflow"))
            n_ov = sum(1 for i in issues if i["kind"] == "overlap")
            n_ref = sum(1 for i in issues if i["kind"] == "ref_overlap")
            parts = []
            if n_oob:
                parts.append(f"{n_oob} 处越界")
            if n_ov:
                parts.append(f"{n_ov} 处重叠")
            if n_ref:
                parts.append(f"{n_ref} 处挡参考层")
            self.status_hint_lbl.setText(f"⚠ 审计发现：{' · '.join(parts)}")
            if show_summary:
                self.btn_audit.setToolTip("\n".join(i["message"] for i in issues[:12]))
        return issues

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
        try:
            res = export_ui_bundle_zip(proj, Path(fp), include_views=True)
        except Exception as exc:
            self.status_hint_lbl.setText(f"UI 包导出失败: {exc}")
            if self._on_log:
                self._on_log("WARN", f"UI 包导出失败: {exc}")
            return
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
        ans = QMessageBox.question(
            self,
            "导入安全确认",
            "是否同时导入界面包中的 Python 视图代码（src/gameplay/ui/*.py）？\n"
            "仅在来源完全可信时选择「是」；默认选「否」只安全导入 .ui.json 布局与图片素材。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        try:
            res = import_ui_bundle_zip(
                Path(self._cfg.project_path),
                Path(fp),
                import_views=(ans == QMessageBox.StandardButton.Yes),
            )
        except Exception as exc:
            self.status_hint_lbl.setText(f"UI 包导入失败: {exc}")
            if self._on_log:
                self._on_log("WARN", f"UI 包导入失败: {exc}")
            return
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

    def _on_pull_live_scene(self) -> None:
        self._live_client.pull_live_scene()
        self.status_hint_lbl.setText("正在向运行中的魔兽 (15679) 抓取当前 imgui_overlay 全部实时界面...")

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

    def invalidate_project_events_cache(self) -> None:
        """蓝图保存后清空项目事件扫描缓存，确保下拉立即可见最新蓝图 UI 事件。"""
        self._proj_events_cache = (0.0, "", [])

    def open_layout_by_id(self, layout_id: str) -> bool:
        """由蓝图编辑器跳转调用：按 layout_id 在 UI 设计器中打开对应 .ui.json 文件。"""
        lid = str(layout_id or "").strip()
        if not lid or self._layouts_dir is None or not self._layouts_dir.is_dir():
            return False
        self.reload(force=False)
        target: Optional[Path] = None
        direct = self._layouts_dir / f"{lid}.ui.json"
        if direct.is_file():
            target = direct
        else:
            for p in sorted(self._layouts_dir.glob("*.ui.json")):
                try:
                    d = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(d, dict) and str(d.get("id") or "").strip() == lid:
                        target = p
                        break
                except Exception:
                    continue
        if target is None:
            return False
        for i in range(self.file_combo.count()):
            if self.file_combo.itemData(i) == str(target):
                self.file_combo.setCurrentIndex(i)
                self._load_file(target)
                return True
        self._load_file(target)
        return True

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
        try:
            norm = normalize_layout_doc(self._doc, default_id=str(self._doc.get("id") or "custom_ui"))
            self.json_preview_edit.setPlainText(json.dumps(norm, ensure_ascii=False, indent=2, default=str))
            self.py_snippet_edit.setPlainText(generate_python_view_code(norm, already_normalized=True))
        except (TypeError, ValueError, OverflowError) as exc:
            self.json_preview_edit.setPlainText(f"预览生成失败: {exc}")
            self.py_snippet_edit.clear()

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
        # 传空字符串清除魔兽局内所有 uil_live_* 实时预览层，避免切布局/改 ID 后残留旧窗口
        self._live_client.remove_preview("")

    def _on_live_status(self, ok: bool, msg: str) -> None:
        if ok:
            self.live_status_lbl.setText(f"● {msg}")
            self.live_status_lbl.setStyleSheet("color: #22C55E; font-weight: 600; font-size: 12px;")
        else:
            self.live_status_lbl.setText(f"○ {msg}")
            self.live_status_lbl.setStyleSheet("font-size: 12px;")

    def _on_live_ack(self, obj: Dict[str, Any]) -> None:
        if not isinstance(obj, dict):
            return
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
        elif t == "ui_live_scene":
            wins = obj.get("windows")
            if isinstance(wins, (dict, list)) and len(wins) > 0:
                proj_root = Path(self._cfg.project_path) if (self._cfg and self._cfg.project_path) else None
                cur_id = str(self._doc.get("id") or "live_captured")
                cur_name = str(self._doc.get("name") or "局内抓取界面")
                try:
                    converted = convert_imgui_windows_to_layout_doc(
                        wins,
                        layout_id=cur_id,
                        name=cur_name,
                        project_root=proj_root,
                    )
                except Exception as exc:
                    self.status_hint_lbl.setText(f"局内界面解析失败: {exc}")
                    return
                self._push_undo()
                self._doc = converted
                self._selected_id = ""
                self._set_dirty(True)
                self._rebuild_scene_and_tree()
                self.status_hint_lbl.setText(
                    f"📥 已从魔兽抓回 {len(wins)} 个窗口、{len(self._doc.get('widgets', []))} 个控件（Ctrl+Z 可还原）"
                )
            else:
                self.status_hint_lbl.setText("📥 已连接魔兽，但当前局内 imgui_overlay 暂无活动窗口")
        elif t == "error":
            self.live_status_lbl.setText("▲ 局内报错")
            self.live_status_lbl.setStyleSheet("color: #F87171; font-weight: 600; font-size: 12px;")

    def closeEvent(self, event) -> None:
        for timer in (
            self._live_debounce,
            self._code_preview_debounce,
            self._watch_debounce,
            self._asset_poll_timer,
        ):
            timer.stop()
        self._live_client.stop()
        super().closeEvent(event)
