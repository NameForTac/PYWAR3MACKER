# -*- coding: utf-8 -*-
"""
qt_ui/ai_terrain_page.py — PY作图小助手「🧠 AI 地形设计器」独立工作台标签页

核心特性：
1. 声明式高层语义画布：基于 0~1 归一化坐标直接拖拽语义分区（基地/高台/森林/湖泊/Boss/神坛/刷怪口）与地标，
   底图实时呈现魔兽 3 真实编译地貌 / 通行热力 / 高度等高线 3 种战略视图。
2. 风格模板与对称引擎：内置 6 大魔兽生态主题、5 种一键对称模式、6 套多类型地图起点模板与一键换种子。
3. A/B 方案对比视图：支持一键克隆变体，左右同屏对比两套 *.terrain.json 的编译预览图与 0~100 质检评分。
4. 人类审批门与一键回滚：所有预览默认在内存沙盒运行不破坏原图；满意后点击「✅ 审批并写入地图」自动备份快照
   并同步刷新 3D 地形编辑器，随时可「↩ 回滚地图」无损还原。
5. 外部 AI 无缝热重载：监听 src/terrain_designs/*.terrain.json 磁盘改动，并支持一键复制完整 AI 协议提示词。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QFileSystemWatcher, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..ai_terrain import (
    BIOME_THEMES,
    BUILTIN_TERRAIN_TEMPLATES,
    CORRIDOR_KIND_META,
    LINING_OPTIONS,
    PRESET_LABELS,
    SYMMETRY_MODES,
    TERRAIN_STYLES,
    WAR3_WEATHER_PRESETS,
    ZONE_ROLE_META,
    CompiledTerrainResult,
    apply_compiled_to_map_dir,
    auto_optimize_terrain_design,
    build_ai_design_prompt,
    compare_compiled_results,
    compile_terrain_design,
    create_terrain_template,
    diff_terrain_designs,
    expand_symmetric_design,
    export_inspection_package,
    export_level_logic_scaffold,
    extract_design_from_map,
    generate_design_from_prompt,
    generate_design_variants,
    has_rollback_snapshot,
    list_rollback_snapshots,
    load_map_base_context,
    load_terrain_design_file,
    make_corridor,
    make_landmark,
    make_zone,
    normalize_terrain_design,
    patch_design_from_instruction,
    render_ab_diff_image,
    render_design_preview_image,
    resolve_terrain_designs_dir,
    rollback_map_snapshot,
    sanitize_design_id,
    save_terrain_design_file,
    synthesize_road_network,
)
from ..config import StudioConfig
from ..core.render_preset_library import export_x64_biome_config
from .terrain_dialogs import BiomeRenderSettingsDialog, V060BiomeRenderControls

_CANVAS_SIZE = 600.0

# One-click Diablo IV biome templates.  The keys match the terrain viewport's
# LookDev contract while the theme keys remain valid Warcraft III terrain
# themes, so an offline compiler can apply them without a GPU or asset pack.
DIABLO4_BIOME_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "scosglen_moss": {
        "label": "索格伦暗苔 / Scosglen",
        "theme": "lordaeron_meadow", "weather_id": "RLhr", "terrain_style": "classic",
        "relief_amplitude": 92.0, "forest_density": 0.48, "fog_density": 0.12,
        "water_reflection": 44.0, "water_absorption": 0.42, "pbr_strength": 78.0,
        "lookdev": {"preset": "scosglen_moss", "hardware_tier": 2},
    },
    "fractured_peaks": {
        "label": "破碎群峰雪原 / Fractured Peaks",
        "theme": "northrend_glacier", "weather_id": "SNhs", "terrain_style": "ridged",
        "relief_amplitude": 188.0, "forest_density": 0.12, "fog_density": 0.20,
        "water_reflection": 54.0, "water_absorption": 0.22, "pbr_strength": 82.0,
        "lookdev": {"preset": "fractured_peaks", "hardware_tier": 3},
    },
    "hawezar_swamp": {
        "label": "哈维泽腐沼 / Hawezar",
        "theme": "sunken_ruins", "weather_id": "RLhr", "terrain_style": "archipelago",
        "relief_amplitude": 54.0, "forest_density": 0.62, "fog_density": 0.26,
        "water_reflection": 88.0, "water_absorption": 0.78, "pbr_strength": 86.0,
        "lookdev": {"preset": "hawezar_swamp", "hardware_tier": 2},
    },
    "dark_cathedral": {
        "label": "暗黑大教堂 / Dark Cathedral",
        "theme": "dungeon_volcano", "weather_id": "FDgh", "terrain_style": "terraced",
        "relief_amplitude": 38.0, "forest_density": 0.0, "fog_density": 0.18,
        "water_reflection": 28.0, "water_absorption": 0.30, "pbr_strength": 92.0,
        "lookdev": {"preset": "dark_cathedral", "hardware_tier": 2},
    },
    "abyss_blood_moon": {
        "label": "深渊血月 / Abyss",
        "theme": "felwood_corruption", "weather_id": "FDgh", "terrain_style": "ridged",
        "relief_amplitude": 116.0, "forest_density": 0.22, "fog_density": 0.16,
        "water_reflection": 48.0, "water_absorption": 0.48, "pbr_strength": 88.0,
        "lookdev": {"preset": "abyss_blood_moon", "hardware_tier": 3},
    },
    "vanilla_2002": {
        "label": "2002 基线 / Vanilla",
        "theme": "lordaeron_meadow", "weather_id": "", "terrain_style": "classic",
        "relief_amplitude": 65.0, "forest_density": 0.16, "fog_density": 0.0,
        "water_reflection": 35.0, "water_absorption": 0.35, "pbr_strength": 0.0,
        "lookdev": {"preset": "vanilla_2002", "hardware_tier": 1},
    },
}

# Stable v2.0 brush catalog for the renderer_x64 workflow.  This catalog is
# intentionally separate from the legacy named presets above.  The integer
# index is the wire-compatible identity used by terrain_gl.py and the x64
# render-preset library, while the brush block remains useful to offline
# terrain compilers that do not load a GPU preview widget.
DIABLO4_V2_BIOME_BRUSH_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "fractured_peaks": {
        "biome_index": 0,
        "label": "破碎群峰雪岩",
        "theme": "northrend_glacier",
        "weather_id": "SNhs",
        "terrain_style": "ridged",
        "relief_amplitude": 188.0,
        "forest_density": 0.12,
        "fog_density": 0.20,
        "water_reflection": 54.0,
        "water_absorption": 0.22,
        "pbr_strength": 82.0,
        "lookdev": {"preset": "fractured_peaks", "biome_index": 0, "hardware_tier": 3},
        "brush": {
            "base_tile": "Nsnw",
            "detail_tile": "Nrck",
            "cliff_tile": "Ncgb",
            "accent": "snow_rock",
            "tags": ["snow", "rock", "ridge"],
        },
    },
    "scosglen_moss": {
        "biome_index": 1,
        "label": "索格伦湿泥暗苔",
        "theme": "lordaeron_meadow",
        "weather_id": "RLhr",
        "terrain_style": "archipelago",
        "relief_amplitude": 92.0,
        "forest_density": 0.48,
        "fog_density": 0.18,
        "water_reflection": 44.0,
        "water_absorption": 0.42,
        "pbr_strength": 78.0,
        "lookdev": {"preset": "scosglen_moss", "biome_index": 1, "hardware_tier": 2},
        "brush": {
            "base_tile": "Lgrs",
            "detail_tile": "Ldrt",
            "cliff_tile": "Lrok",
            "accent": "wet_mud_moss",
            "tags": ["wet", "mud", "moss"],
        },
    },
    "dark_cathedral": {
        "biome_index": 2,
        "label": "暗黑大教堂石砖",
        "theme": "dungeon_volcano",
        "weather_id": "FDgh",
        "terrain_style": "terraced",
        "relief_amplitude": 38.0,
        "forest_density": 0.0,
        "fog_density": 0.14,
        "water_reflection": 28.0,
        "water_absorption": 0.30,
        "pbr_strength": 92.0,
        "lookdev": {"preset": "dark_cathedral", "biome_index": 2, "hardware_tier": 2},
        "brush": {
            "base_tile": "Ydrt",
            "detail_tile": "Ybtl",
            "cliff_tile": "Yrtl",
            "accent": "cathedral_stone",
            "tags": ["stone", "brick", "cathedral"],
        },
    },
    "dry_steppes_scorch": {
        "biome_index": 3,
        "label": "干草原焦土",
        "theme": "barrens_canyon",
        "weather_id": "MEds",
        "terrain_style": "ridged",
        "relief_amplitude": 116.0,
        "forest_density": 0.06,
        "fog_density": 0.08,
        "water_reflection": 18.0,
        "water_absorption": 0.18,
        "pbr_strength": 74.0,
        "lookdev": {"preset": "dry_steppes_scorch", "biome_index": 3, "hardware_tier": 3},
        "brush": {
            "base_tile": "Bdrt",
            "detail_tile": "Bdsd",
            "cliff_tile": "Bcbl",
            "accent": "scorched_earth",
            "tags": ["dry", "scorch", "ruins"],
        },
    },
    "dark_sanctum_py0001": {
        "biome_index": 4,
        "label": "暗黑圣域防线",
        "theme": "felwood_corruption",
        "weather_id": "FDgh",
        "terrain_style": "terraced",
        "relief_amplitude": 72.0,
        "forest_density": 0.18,
        "fog_density": 0.16,
        "water_reflection": 24.0,
        "water_absorption": 0.26,
        "pbr_strength": 88.0,
        "lookdev": {"preset": "dark_sanctum_py0001", "biome_index": 4, "hardware_tier": 3},
        "brush": {
            "base_tile": "Cdrt",
            "detail_tile": "Cave",
            "cliff_tile": "Cvin",
            "accent": "sanctum_fortification",
            "tags": ["sanctum", "fortification", "defense"],
        },
    },
}

# Short aliases are kept for callers that describe these as terrain brushes.
DIABLO4_V2_TERRAIN_BRUSH_TEMPLATES = DIABLO4_V2_BIOME_BRUSH_TEMPLATES
DIABLO4_V2_BIOME_TEMPLATES = DIABLO4_V2_BIOME_BRUSH_TEMPLATES


def _resolve_diablo4_v2_biome_key(biome: Any) -> str:
    if isinstance(biome, bool):
        raise TypeError("biome must be a v2.0 biome key or integer index")
    if isinstance(biome, int):
        for key, spec in DIABLO4_V2_BIOME_BRUSH_TEMPLATES.items():
            if int(spec["biome_index"]) == biome:
                return key
        raise KeyError(biome)
    key = str(biome or "").strip().lower()
    aliases = {
        "fractured_peaks_snow_rock": "fractured_peaks",
        "scosglen_wet_mud_moss": "scosglen_moss",
        "dark_cathedral_stone_brick": "dark_cathedral",
        "dry_steppes": "dry_steppes_scorch",
        "dark_sanctum": "dark_sanctum_py0001",
        "dark_sanctum_fortress": "dark_sanctum_py0001",
    }
    key = aliases.get(key, key)
    if key not in DIABLO4_V2_BIOME_BRUSH_TEMPLATES:
        raise KeyError(biome)
    return key


def export_diablo4_biome_metadata(biome: Any) -> Dict[str, Any]:
    """Return detached, JSON-safe metadata for one Diablo IV v2.0 brush.

    Display labels and brush hints stay in the metadata envelope.  The nested
    ``renderer_x64`` block contains only the numeric fields consumed by the
    x64 renderer and is sourced from the canonical preset library.
    """
    key = _resolve_diablo4_v2_biome_key(biome)
    spec = DIABLO4_V2_BIOME_BRUSH_TEMPLATES[key]
    index = int(spec["biome_index"])
    metadata = {
        "version": "2.0",
        "key": key,
        "biome_key": key,
        "biome_index": index,
        "label": str(spec["label"]),
        "theme": str(spec["theme"]),
        "weather_id": str(spec["weather_id"]),
        "terrain_style": str(spec["terrain_style"]),
        "terrain": {
            field: copy.deepcopy(spec[field])
            for field in (
                "theme", "weather_id", "terrain_style", "relief_amplitude",
                "forest_density", "fog_density", "water_reflection",
                "water_absorption", "pbr_strength",
            )
        },
        "lookdev": copy.deepcopy(spec["lookdev"]),
        "brush": copy.deepcopy(spec["brush"]),
        "renderer_x64": export_x64_biome_config(index),
    }
    # Validate the public payload once so callers can safely persist it with
    # json.dumps(..., allow_nan=False), then return another detached copy.
    json.dumps(metadata, ensure_ascii=False, allow_nan=False)
    return copy.deepcopy(metadata)


def _pil_to_qpixmap(im) -> QPixmap:
    rgba = im.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimg = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()
    return QPixmap.fromImage(qimg)


# ---------------------------------------------------------------------------
# 新建方案弹窗（6 套多类型专业模板）
# ---------------------------------------------------------------------------

class NewTerrainDesignDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("✨ 新建 AI 语义地形方案")
        self.resize(480, 320)

        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.ed_id = QLineEdit("arena_ai_v1")
        self.ed_id.setPlaceholderText("英文字母/数字/下划线，如 moba_v1")
        self.ed_name = QLineEdit("AI 语义地形方案")
        self.cmb_tpl = QComboBox()
        for k, meta in BUILTIN_TERRAIN_TEMPLATES.items():
            self.cmb_tpl.addItem(meta["name"], k)
        self.cmb_theme = QComboBox()
        self.cmb_theme.addItem("（跟随模板默认生态主题）", "")
        for tk, tmeta in BIOME_THEMES.items():
            self.cmb_theme.addItem(tmeta["name"], tk)

        self.lbl_desc = QLabel("")
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setObjectName("Muted")
        self.cmb_tpl.currentIndexChanged.connect(self._sync_desc)
        self._sync_desc()

        form.addRow("方案 ID：", self.ed_id)
        form.addRow("方案名称：", self.ed_name)
        form.addRow("玩法模板：", self.cmb_tpl)
        form.addRow("生态主题：", self.cmb_theme)
        lay.addLayout(form)
        lay.addWidget(self.lbl_desc)
        lay.addStretch(1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _sync_desc(self) -> None:
        k = str(self.cmb_tpl.currentData() or "defense_citadel")
        self.lbl_desc.setText(BUILTIN_TERRAIN_TEMPLATES.get(k, {}).get("desc", ""))

    def get_values(self) -> Tuple[str, str, str, str]:
        did = sanitize_design_id(self.ed_id.text(), "ai_terrain_plan")
        name = self.ed_name.text().strip() or did
        tpl = str(self.cmb_tpl.currentData() or "defense_citadel")
        theme = str(self.cmb_theme.currentData() or "")
        return did, name, tpl, theme


# ---------------------------------------------------------------------------
# 交互式语义画布图元（可拖拽分区 / 地标）
# ---------------------------------------------------------------------------

class _ZoomableTerrainView(QGraphicsView):
    """支持鼠标滚轮缩放 (0.5x~3.5x)、中键拖拽平移、悬停实时坐标 HUD 与右键快速创建菜单的语义画布视图。"""

    def __init__(
        self,
        scene: QGraphicsScene,
        *,
        on_hover_norm: Optional[Callable[[float, float], None]] = None,
        on_context_norm: Optional[Callable[[float, float, Any], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(scene, parent)
        self._zoom = 1.0
        self._panning = False
        self._pan_start = QPointF()
        self._on_hover_norm = on_hover_norm
        self._on_context_norm = on_context_norm
        self.setMouseTracking(True)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)

    def _scene_to_norm(self, view_pos) -> Tuple[float, float]:
        spt = self.mapToScene(int(view_pos.x()), int(view_pos.y()))
        nx = max(0.02, min(0.98, spt.x() / _CANVAS_SIZE))
        ny = max(0.02, min(0.98, 1.0 - spt.y() / _CANVAS_SIZE))
        return round(nx, 4), round(ny, 4)

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.15 if delta > 0 else (1.0 / 1.15)
        nxt = max(0.5, min(3.5, self._zoom * factor))
        actual = nxt / self._zoom
        self._zoom = nxt
        self.scale(actual, actual)
        event.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._pan_start = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._panning:
            dp = event.position() - self._pan_start
            self._pan_start = event.position()
            self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() - dp.x()))
            self.verticalScrollBar().setValue(int(self.verticalScrollBar().value() - dp.y()))
            event.accept()
            return
        if self._on_hover_norm is not None:
            nx, ny = self._scene_to_norm(event.position())
            self._on_hover_norm(nx, ny)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton and self._panning:
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        if self._on_context_norm is not None:
            nx, ny = self._scene_to_norm(event.pos())
            self._on_context_norm(nx, ny, event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def reset_zoom(self) -> None:
        self.resetTransform()
        self._zoom = 1.0


class _PolygonVertexHandle(QGraphicsItem):
    """选中多边形分区时的单个顶点可拖拽柄。"""

    def __init__(
        self,
        zone_id: str,
        pt_index: int,
        nx: float,
        ny: float,
        on_moved: Callable[[str, int, float, float], None],
    ) -> None:
        super().__init__()
        self.zone_id = zone_id
        self.pt_index = pt_index
        self._on_moved = on_moved
        self._suppress = True
        self.setPos(nx * _CANVAS_SIZE, (1.0 - ny) * _CANVAS_SIZE)
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip(f"拖拽调整多边形顶点 #{pt_index + 1}")
        self.setZValue(36.0)
        self._suppress = False

    def boundingRect(self) -> QRectF:
        return QRectF(-7.5, -7.5, 15.0, 15.0)

    def paint(self, painter: QPainter, _option, _widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(QBrush(QColor("#34D399")))
        painter.setPen(QPen(QColor("#0F172A"), 1.6))
        painter.drawEllipse(QPointF(0.0, 0.0), 5.2, 5.2)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if not self._suppress:
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
                pt: QPointF = value
                return QPointF(max(10.0, min(_CANVAS_SIZE - 10.0, pt.x())), max(10.0, min(_CANVAS_SIZE - 10.0, pt.y())))
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
                pt = self.pos()
                self._on_moved(self.zone_id, self.pt_index, round(pt.x() / _CANVAS_SIZE, 4), round(1.0 - pt.y() / _CANVAS_SIZE, 4))
        return super().itemChange(change, value)


class _ZoneResizeHandle(QGraphicsItem):
    """选中分区外缘的可拖拽缩放柄：圆形调 radius，矩形调 w / h。"""

    def __init__(
        self,
        zone: Dict[str, Any],
        on_resized: Callable[[str, float, float], None],
    ) -> None:
        super().__init__()
        self.zone_id = str(zone["id"])
        self.zone = zone
        self._on_resized = on_resized
        self._suppress = True
        cx = float(zone["x"]) * _CANVAS_SIZE
        cy = (1.0 - float(zone["y"])) * _CANVAS_SIZE
        if zone["shape"] == "circle":
            hx = cx + float(zone["radius"]) * _CANVAS_SIZE
            hy = cy
        else:
            hx = cx + float(zone["w"]) * _CANVAS_SIZE * 0.5
            hy = cy + float(zone["h"]) * _CANVAS_SIZE * 0.5
        self.setPos(hx, hy)
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setCursor(Qt.CursorShape.SizeFDiagCursor if zone["shape"] != "circle" else Qt.CursorShape.SizeHorCursor)
        self.setToolTip("拖拽以实时调整分区尺寸")
        self.setZValue(35.0)
        self._suppress = False

    def boundingRect(self) -> QRectF:
        return QRectF(-8.0, -8.0, 16.0, 16.0)

    def paint(self, painter: QPainter, _option, _widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(QBrush(QColor("#FACC15")))
        painter.setPen(QPen(QColor("#0F172A"), 1.8))
        painter.drawRect(QRectF(-5.5, -5.5, 11.0, 11.0))

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if not self._suppress:
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
                pt: QPointF = value
                return QPointF(max(8.0, min(_CANVAS_SIZE - 8.0, pt.x())), max(8.0, min(_CANVAS_SIZE - 8.0, pt.y())))
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
                pt = self.pos()
                cx = float(self.zone["x"]) * _CANVAS_SIZE
                cy = (1.0 - float(self.zone["y"])) * _CANVAS_SIZE
                if self.zone["shape"] == "circle":
                    r = max(0.03, min(0.45, ((pt.x() - cx) ** 2 + (pt.y() - cy) ** 2) ** 0.5 / _CANVAS_SIZE))
                    self._on_resized(self.zone_id, round(r, 4), round(r, 4))
                else:
                    w = max(0.05, min(0.9, abs(pt.x() - cx) * 2.0 / _CANVAS_SIZE))
                    h = max(0.05, min(0.9, abs(pt.y() - cy) * 2.0 / _CANVAS_SIZE))
                    self._on_resized(self.zone_id, round(w, 4), round(h, 4))
        return super().itemChange(change, value)


class _ClickableCorridorItem(QGraphicsPathItem):
    """沿真实蜿蜒折线绘制的可点击通道图元。"""

    def __init__(
        self,
        corridor_id: str,
        path: QPainterPath,
        pen: QPen,
        on_selected: Callable[[str, str], None],
        *,
        tooltip: str = "",
        selectable: bool = True,
    ) -> None:
        super().__init__(path)
        self.corridor_id = corridor_id
        self._on_selected = on_selected
        self._selectable = selectable
        self.setPen(pen)
        self.setZValue(12.0 if selectable else 9.0)
        if tooltip:
            self.setToolTip(tooltip)
        if selectable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def shape(self) -> QPainterPath:
        stroker = QPainterPathStroker()
        stroker.setWidth(max(12.0, self.pen().widthF() + 6.0))
        return stroker.createStroke(self.path())

    def mousePressEvent(self, event) -> None:
        if self._selectable and event.button() == Qt.MouseButton.LeftButton:
            self._on_selected("corridor", self.corridor_id)
            event.accept()
            return
        super().mousePressEvent(event)


class _WaypointHandle(QGraphicsItem):
    """选中通道途经点的可拖拽控制柄。"""

    def __init__(
        self,
        corridor_id: str,
        wp_index: int,
        nx: float,
        ny: float,
        on_moved: Callable[[str, int, float, float], None],
    ) -> None:
        super().__init__()
        self.corridor_id = corridor_id
        self.wp_index = wp_index
        self._on_moved = on_moved
        self._suppress = True
        self.setPos(nx * _CANVAS_SIZE, (1.0 - ny) * _CANVAS_SIZE)
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip(f"拖拽调整途经点 #{wp_index + 1}")
        self.setZValue(34.0)
        self._suppress = False

    def boundingRect(self) -> QRectF:
        return QRectF(-8.0, -8.0, 16.0, 16.0)

    def paint(self, painter: QPainter, _option, _widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(QBrush(QColor("#38BDF8")))
        painter.setPen(QPen(QColor("#FFFFFF"), 1.6))
        poly = QPolygonF([QPointF(0, -6.5), QPointF(6.5, 0), QPointF(0, 6.5), QPointF(-6.5, 0)])
        painter.drawPolygon(poly)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if not self._suppress:
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
                pt: QPointF = value
                return QPointF(max(12.0, min(_CANVAS_SIZE - 12.0, pt.x())), max(12.0, min(_CANVAS_SIZE - 12.0, pt.y())))
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
                pt = self.pos()
                self._on_moved(self.corridor_id, self.wp_index, round(pt.x() / _CANVAS_SIZE, 4), round(1.0 - pt.y() / _CANVAS_SIZE, 4))
        return super().itemChange(change, value)


class _DraggableZoneItem(QGraphicsItem):
    def __init__(
        self,
        zone: Dict[str, Any],
        on_moved: Callable[[str, float, float], None],
        on_selected: Callable[[str, str], None],
        *,
        is_ghost: bool = False,
    ) -> None:
        super().__init__()
        self.zone_id = str(zone["id"])
        self.zone = zone
        self._on_moved = on_moved
        self._on_selected = on_selected
        self._is_ghost = is_ghost
        self._suppress = True

        cx = float(zone["x"]) * _CANVAS_SIZE
        cy = (1.0 - float(zone["y"])) * _CANVAS_SIZE
        self.setPos(cx, cy)

        if not is_ghost:
            locked = bool(zone.get("locked", False))
            flags = QGraphicsItem.GraphicsItemFlag.ItemIsSelectable | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
            if not locked:
                flags |= QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            self.setFlags(flags)
            self.setCursor(Qt.CursorShape.ForbiddenCursor if locked else Qt.CursorShape.OpenHandCursor)
            self.setZValue(20.0)
        else:
            self.setZValue(15.0)
            self.setOpacity(0.55)
        self._suppress = False

    def boundingRect(self) -> QRectF:
        if self.zone["shape"] == "polygon" and isinstance(self.zone.get("points"), list) and len(self.zone["points"]) >= 3:
            cx = float(self.zone["x"]) * _CANVAS_SIZE
            cy = (1.0 - float(self.zone["y"])) * _CANVAS_SIZE
            xs = [float(p[0]) * _CANVAS_SIZE - cx for p in self.zone["points"]]
            ys = [(1.0 - float(p[1])) * _CANVAS_SIZE - cy for p in self.zone["points"]]
            return QRectF(min(xs) - 8, min(ys) - 8, max(xs) - min(xs) + 16, max(ys) - min(ys) + 16)
        if self.zone["shape"] == "circle":
            r = float(self.zone["radius"]) * _CANVAS_SIZE
            return QRectF(-r - 4, -r - 4, r * 2 + 8, r * 2 + 8)
        hw = float(self.zone["w"]) * _CANVAS_SIZE * 0.5
        hh = float(self.zone["h"]) * _CANVAS_SIZE * 0.5
        return QRectF(-hw - 4, -hh - 4, hw * 2 + 8, hh * 2 + 8)

    def paint(self, painter: QPainter, _option, _widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        col = QColor(str(self.zone.get("color") or "#3B82F6"))
        fill = QColor(col)
        fill.setAlpha(46 if not self._is_ghost else 26)
        pen_col = QColor("#FACC15") if self.isSelected() else col
        pen = QPen(pen_col, 2.6 if self.isSelected() else 1.8)
        if self._is_ghost:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setBrush(QBrush(fill))
        painter.setPen(pen)

        if self.zone["shape"] == "polygon" and isinstance(self.zone.get("points"), list) and len(self.zone["points"]) >= 3:
            cx = float(self.zone["x"]) * _CANVAS_SIZE
            cy = (1.0 - float(self.zone["y"])) * _CANVAS_SIZE
            poly = QPolygonF([QPointF(float(p[0]) * _CANVAS_SIZE - cx, (1.0 - float(p[1])) * _CANVAS_SIZE - cy) for p in self.zone["points"]])
            painter.drawPolygon(poly)
        elif self.zone["shape"] == "circle":
            r = float(self.zone["radius"]) * _CANVAS_SIZE
            painter.drawEllipse(QPointF(0.0, 0.0), r, r)
        else:
            hw = float(self.zone["w"]) * _CANVAS_SIZE * 0.5
            hh = float(self.zone["h"]) * _CANVAS_SIZE * 0.5
            painter.drawRoundedRect(QRectF(-hw, -hh, hw * 2, hh * 2), 8.0, 8.0)

        # 中心标签与高度/锁定徽章
        elev = int(self.zone.get("elevation", 0))
        elev_tag = f" L+{elev}" if elev > 0 else (f" L{elev}" if elev < 0 else "")
        lock_tag = "🔒" if (not self._is_ghost and self.zone.get("locked")) else ""
        text = f"{lock_tag}{self.zone.get('name', self.zone_id)}{elev_tag}"
        font = QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold)
        painter.setFont(font)
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(text) + 12
        th = fm.height() + 6
        pill = QRectF(-tw * 0.5, -th * 0.5, tw, th)
        painter.setBrush(QColor(15, 23, 42, 205))
        painter.setPen(QPen(pen_col, 1.0))
        painter.drawRoundedRect(pill, 5.0, 5.0)
        painter.setPen(QColor("#F8FAFC"))
        painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if not self._suppress and not self._is_ghost:
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
                pt: QPointF = value
                x = max(18.0, min(_CANVAS_SIZE - 18.0, pt.x()))
                y = max(18.0, min(_CANVAS_SIZE - 18.0, pt.y()))
                return QPointF(x, y)
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
                pt = self.pos()
                nx = round(pt.x() / _CANVAS_SIZE, 4)
                ny = round(1.0 - pt.y() / _CANVAS_SIZE, 4)
                self._on_moved(self.zone_id, nx, ny)
            if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged and bool(value):
                self._on_selected("zone", self.zone_id)
        return super().itemChange(change, value)


class _DraggableLandmarkItem(QGraphicsItem):
    def __init__(
        self,
        landmark: Dict[str, Any],
        on_moved: Callable[[str, float, float], None],
        on_selected: Callable[[str, str], None],
    ) -> None:
        super().__init__()
        self.lm_id = str(landmark["id"])
        self.lm = landmark
        self._on_moved = on_moved
        self._on_selected = on_selected
        self._suppress = True

        self.setPos(float(landmark["x"]) * _CANVAS_SIZE, (1.0 - float(landmark["y"])) * _CANVAS_SIZE)
        locked = bool(landmark.get("locked", False))
        flags = QGraphicsItem.GraphicsItemFlag.ItemIsSelectable | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        if not locked:
            flags |= QGraphicsItem.GraphicsItemFlag.ItemIsMovable
        self.setFlags(flags)
        self.setCursor(Qt.CursorShape.ForbiddenCursor if locked else Qt.CursorShape.OpenHandCursor)
        self.setZValue(30.0)
        self._suppress = False

    def boundingRect(self) -> QRectF:
        return QRectF(-14.0, -14.0, 28.0, 28.0)

    def paint(self, painter: QPainter, _option, _widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        col = QColor("#FACC15") if self.lm.get("kind") == "spawn_point" else QColor("#38BDF8")
        border = QColor("#FFFFFF") if self.isSelected() else QColor("#0F172A")
        painter.setBrush(QBrush(col))
        painter.setPen(QPen(border, 2.2 if self.isSelected() else 1.5))
        painter.drawEllipse(QPointF(0.0, 0.0), 8.5, 8.5)
        painter.setPen(QColor("#0F172A"))
        painter.setFont(QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold))
        sym = "★" if self.lm.get("kind") == "spawn_point" else "◆"
        painter.drawText(QRectF(-8, -8, 16, 16), Qt.AlignmentFlag.AlignCenter, sym)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if not self._suppress:
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
                pt: QPointF = value
                return QPointF(max(12.0, min(_CANVAS_SIZE - 12.0, pt.x())), max(12.0, min(_CANVAS_SIZE - 12.0, pt.y())))
            if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
                pt = self.pos()
                self._on_moved(self.lm_id, round(pt.x() / _CANVAS_SIZE, 4), round(1.0 - pt.y() / _CANVAS_SIZE, 4))
            if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged and bool(value):
                self._on_selected("landmark", self.lm_id)
        return super().itemChange(change, value)


# ---------------------------------------------------------------------------
# 主工作台页面：QtAITerrainDesignerPage
# ---------------------------------------------------------------------------

class QtAITerrainDesignerPage(QWidget):
    def __init__(
        self,
        get_cfg: Callable[[], StudioConfig],
        on_log: Optional[Callable[..., None]] = None,
        on_applied_to_map: Optional[Callable[[], None]] = None,
        on_open_3d_terrain: Optional[Callable[[], None]] = None,
        on_push_preview_3d: Optional[Callable[[CompiledTerrainResult], bool]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._get_cfg = get_cfg
        self._on_log = on_log
        self._on_applied_to_map = on_applied_to_map
        self._on_open_3d_terrain = on_open_3d_terrain
        self._on_push_preview_3d = on_push_preview_3d
        self._cfg: Optional[StudioConfig] = None

        self._designs_dir: Optional[Path] = None
        self._current_file: Optional[Path] = None
        self._doc: Dict[str, Any] = create_terrain_template("defense_citadel", "arena_ai_v1", "防守圣殿竞技场")
        self._v060_render_config: Dict[str, Any] = {}
        self._dirty: bool = False
        self._rebuilding: bool = False
        self._suppress_watcher: bool = False

        self._undo_stack: List[Dict[str, Any]] = []
        self._redo_stack: List[Dict[str, Any]] = []
        self._selected_kind: str = ""  # "zone" | "corridor" | "landmark"
        self._selected_id: str = ""
        self._preview_mode: str = "terrain"  # "terrain" | "pathing" | "elevation"
        self._last_compiled: Optional[CompiledTerrainResult] = None
        self._compare_compiled: Optional[CompiledTerrainResult] = None
        self._compare_doc: Optional[Dict[str, Any]] = None
        self._variant_results: List[CompiledTerrainResult] = []

        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_external_file_changed)

        self._compile_timer = QTimer(self)
        self._compile_timer.setSingleShot(True)
        self._compile_timer.setInterval(90)
        self._compile_timer.timeout.connect(self.recompile_preview)

        self._build_ui()
        self._sync_all_ui()
        self.recompile_preview()

    def _log(self, level: str, msg: str) -> None:
        if self._on_log is not None:
            try:
                self._on_log(level, msg)
            except Exception:
                pass

    # ── UI 构建 ──────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # 外部 AI 修改热重载横幅
        self.ext_banner = QFrame()
        self.ext_banner.setVisible(False)
        self.ext_banner.setStyleSheet(
            "QFrame { background: rgba(56, 189, 248, 0.16); border: 1px solid #38BDF8; border-radius: 8px; }"
        )
        ebl = QHBoxLayout(self.ext_banner)
        ebl.setContentsMargins(10, 4, 10, 4)
        self.lbl_ext_msg = QLabel("🤖 检测到外部 AI 更新了当前 .terrain.json 方案")
        btn_ext_reload = QPushButton("🔄 载入最新方案")
        btn_ext_reload.clicked.connect(self._reload_current_from_disk)
        btn_ext_ignore = QPushButton("忽略")
        btn_ext_ignore.clicked.connect(lambda: self.ext_banner.setVisible(False))
        ebl.addWidget(self.lbl_ext_msg, 1)
        ebl.addWidget(btn_ext_reload)
        ebl.addWidget(btn_ext_ignore)
        root.addWidget(self.ext_banner)

        # 顶栏工具条
        tb_card = QFrame()
        tb_card.setObjectName("Card")
        tb = QHBoxLayout(tb_card)
        tb.setContentsMargins(10, 6, 10, 6)
        tb.setSpacing(6)

        tb.addWidget(QLabel("方案:"))
        self.file_combo = QComboBox()
        self.file_combo.setMinimumWidth(185)
        self.file_combo.currentIndexChanged.connect(self._on_file_selected)
        tb.addWidget(self.file_combo)

        btn_new = QPushButton("✨ 新建")
        btn_new.setToolTip("从专业多类型模板新建 AI 地形方案")
        btn_new.clicked.connect(self._new_design_dialog)
        tb.addWidget(btn_new)

        btn_extract = QPushButton("📥 读图提取")
        btn_extract.setToolTip("逆向分析当前地图的 war3map.w3e / w3r / 出生点，自动提取为可编辑语义方案")
        btn_extract.clicked.connect(self.extract_from_current_map)
        tb.addWidget(btn_extract)

        btn_clone = QPushButton("📋 克隆对比")
        btn_clone.setToolTip("克隆当前方案为新变体并打开 A/B 对比视图")
        btn_clone.clicked.connect(self.clone_for_ab_compare)
        tb.addWidget(btn_clone)

        self.btn_save = QPushButton("💾 保存")
        self.btn_save.clicked.connect(self.save_now)
        tb.addWidget(self.btn_save)

        btn_undo = QPushButton("↶")
        btn_undo.setFixedWidth(30)
        btn_undo.setToolTip("撤销 (Ctrl+Z)")
        btn_undo.clicked.connect(self.undo)
        tb.addWidget(btn_undo)

        btn_redo = QPushButton("↷")
        btn_redo.setFixedWidth(30)
        btn_redo.setToolTip("重做 (Ctrl+Y)")
        btn_redo.clicked.connect(self.redo)
        tb.addWidget(btn_redo)

        btn_seed = QPushButton("🎲 换种子")
        btn_seed.setToolTip("随机更换地貌噪点与林地种子并即时预览")
        btn_seed.clicked.connect(self.reroll_seed)
        tb.addWidget(btn_seed)

        self.btn_apply = QPushButton("✅ 审批写入地图")
        self.btn_apply.setStyleSheet("background: #059669; color: #FFFFFF; font-weight: 700; padding: 5px 12px;")
        self.btn_apply.setToolTip("将当前预览通过的方案正式写入地图 Lni 目录（自动保存回滚快照）")
        self.btn_apply.clicked.connect(self.approve_and_apply_to_map)
        tb.addWidget(self.btn_apply)

        self.btn_rollback = QPushButton("↩ 回滚")
        self.btn_rollback.setToolTip("恢复到最近一次 AI 地形写入前的地图快照")
        self.btn_rollback.clicked.connect(self.rollback_last_apply)
        tb.addWidget(self.btn_rollback)

        btn_prompt = QPushButton("🤖 AI 提示词")
        btn_prompt.setToolTip("复制完整声明式 .terrain.json 协议与当前方案给外部 AI（Antigravity / Claude / Codex）")
        btn_prompt.clicked.connect(self.copy_ai_prompt)
        tb.addWidget(btn_prompt)

        btn_pack = QPushButton("📸 质检包")
        btn_pack.setToolTip("一键导出地貌/通行/高度/战术流线 4 张高清战略图与质检 JSON")
        btn_pack.clicked.connect(self.export_inspection_pack_ui)
        tb.addWidget(btn_pack)

        btn_py = QPushButton("🐍 导出坐标.py")
        btn_py.setToolTip("导出可直接 import 的 War3Py 关卡坐标脚手架（分区中心/矩形/巡逻路点/出生点）")
        btn_py.clicked.connect(self.export_logic_scaffold_ui)
        tb.addWidget(btn_py)

        if self._on_push_preview_3d is not None:
            btn_3d_push = QPushButton("🚀 3D热预览")
            btn_3d_push.setToolTip("无损将当前编译结果热推到「🗺 地形与单位 (GPU)」3D 视口检视（不修改磁盘，Ctrl+Z 可撤回）")
            btn_3d_push.clicked.connect(self.push_preview_to_3d)
            tb.addWidget(btn_3d_push)
        elif self._on_open_3d_terrain is not None:
            btn_3d = QPushButton("🗺 3D查看")
            btn_3d.setToolTip("跳转到「🗺 地形与单位 (GPU)」3D 视口检视地形")
            btn_3d.clicked.connect(self._on_open_3d_terrain)
            tb.addWidget(btn_3d)

        tb.addStretch(1)
        self.lbl_status = QLabel("就绪")
        self.lbl_status.setObjectName("Muted")
        tb.addWidget(self.lbl_status)
        root.addWidget(tb_card)

        # 一句话语义生成栏（本地毫秒级自然语言 → 声明式地形草案）
        prompt_card = QFrame()
        prompt_card.setObjectName("Card")
        pl = QHBoxLayout(prompt_card)
        pl.setContentsMargins(10, 5, 10, 5)
        pl.setSpacing(6)
        lbl_p = QLabel("✨ 语义速构:")
        lbl_p.setStyleSheet("font-weight: 700; color: #38BDF8;")
        self.ed_prompt = QLineEdit()
        self.ed_prompt.setPlaceholderText("输入描述新建（如：对称雪地MOBA），或输入微调指令（如：换成火山、东北加个Boss、开启暴雪、道路禁造）…")
        self.ed_prompt.returnPressed.connect(self.generate_from_prompt_input)
        btn_gen_p = QPushButton("⚡ 秒生新草案")
        btn_gen_p.setStyleSheet("background: #2563EB; color: #FFFFFF; font-weight: 600; padding: 4px 10px;")
        btn_gen_p.clicked.connect(self.generate_from_prompt_input)
        btn_patch_p = QPushButton("🪄 增量微调")
        btn_patch_p.setStyleSheet("background: #0D9488; color: #FFFFFF; font-weight: 600; padding: 4px 10px;")
        btn_patch_p.setToolTip("在保留当前分区布局的前提下，按自然语言指令增量修改生态/天气/方位加区/加河/连路/规则")
        btn_patch_p.clicked.connect(self.patch_from_prompt_input)
        pl.addWidget(lbl_p)
        pl.addWidget(self.ed_prompt, 1)
        pl.addWidget(btn_gen_p)
        pl.addWidget(btn_patch_p)
        root.addWidget(prompt_card)

        # 三栏主体
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(4)
        root.addWidget(splitter, 1)

        # ── 左栏：全局生态/对称配置 + 语义要素大纲 ──
        left = QFrame()
        left.setObjectName("Card")
        left.setMinimumWidth(245)
        left.setMaximumWidth(330)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(6)

        lbl_g = QLabel("🌍 全局地貌与对称规则")
        lbl_g.setStyleSheet("font-weight: 700; font-size: 13px;")
        ll.addWidget(lbl_g)

        gform = QFormLayout()
        gform.setSpacing(5)
        self.cmb_theme = QComboBox()
        for tk, tm in BIOME_THEMES.items():
            self.cmb_theme.addItem(tm["name"], tk)
        self.cmb_theme.currentIndexChanged.connect(self._on_global_changed)
        gform.addRow("生态主题", self.cmb_theme)

        self.cmb_sym = QComboBox()
        for sk, sl in SYMMETRY_MODES.items():
            self.cmb_sym.addItem(sl, sk)
        self.cmb_sym.currentIndexChanged.connect(self._on_global_changed)
        gform.addRow("对称规则", self.cmb_sym)

        self.cmb_style = QComboBox()
        for stk, stl in TERRAIN_STYLES.items():
            self.cmb_style.addItem(stl, stk)
        self.cmb_style.currentIndexChanged.connect(self._on_global_changed)
        gform.addRow("地质风貌", self.cmb_style)

        self.cmb_weather = QComboBox()
        for wk, wl in WAR3_WEATHER_PRESETS.items():
            self.cmb_weather.addItem(wl, wk)
        self.cmb_weather.currentIndexChanged.connect(self._on_global_changed)
        gform.addRow("天气氛围", self.cmb_weather)

        self.sp_seed = QSpinBox()
        self.sp_seed.setRange(1, 999999)
        self.sp_seed.valueChanged.connect(self._on_global_changed)
        gform.addRow("随机种子", self.sp_seed)

        self.sp_relief = QDoubleSpinBox()
        self.sp_relief.setRange(0.0, 260.0)
        self.sp_relief.setSingleStep(10.0)
        self.sp_relief.valueChanged.connect(self._on_global_changed)
        gform.addRow("自然起伏", self.sp_relief)

        self.sp_forest = QDoubleSpinBox()
        self.sp_forest.setRange(0.0, 0.85)
        self.sp_forest.setSingleStep(0.04)
        self.sp_forest.setDecimals(2)
        self.sp_forest.valueChanged.connect(self._on_global_changed)
        gform.addRow("林地密度", self.sp_forest)
        ll.addLayout(gform)

        self.v060_biome_controls = V060BiomeRenderControls(self._v060_render_config, left)
        self.biome_render_controls = self.v060_biome_controls
        self.v060_biome_controls.configChanged.connect(self._on_v060_render_changed)
        ll.addWidget(self.v060_biome_controls)
        self.btn_v060_render_dialog = QPushButton("打开 v0.6.0 渲染设置")
        self.btn_v060_render_dialog.setToolTip("在独立窗口中调整 GPU 草密度、太阳方向、水体吸收和焦散预设")
        self.btn_v060_render_dialog.clicked.connect(self._open_v060_render_dialog)
        ll.addWidget(self.btn_v060_render_dialog)

        d4_row = QHBoxLayout()
        self.cmb_diablo4_biome = QComboBox()
        for biome_key, biome_spec in DIABLO4_BIOME_TEMPLATES.items():
            self.cmb_diablo4_biome.addItem(str(biome_spec.get("label", biome_key)), biome_key)
        self.btn_diablo4_biome = QPushButton("一键应用")
        self.btn_diablo4_biome.setToolTip("同步地表纹理、地形起伏、雾、水体和 LookDev，并保留 Ctrl+Z 撤销")
        self.btn_diablo4_biome.clicked.connect(lambda: self.apply_diablo4_biome_template())
        d4_row.addWidget(self.cmb_diablo4_biome, 1)
        d4_row.addWidget(self.btn_diablo4_biome)
        ll.addLayout(d4_row)

        d4_v2_row = QHBoxLayout()
        self.cmb_diablo4_v2_biome = QComboBox()
        for biome_key, biome_spec in DIABLO4_V2_BIOME_BRUSH_TEMPLATES.items():
            self.cmb_diablo4_v2_biome.addItem(str(biome_spec["label"]), biome_key)
        self.btn_diablo4_v2_biome = QPushButton("应用 v2.0 刷子")
        self.btn_diablo4_v2_biome.setToolTip("应用五套 Diablo IV v2.0 地形刷子，并保留可导出的 renderer_x64 生物群系元数据")
        self.btn_diablo4_v2_biome.clicked.connect(lambda: self.apply_diablo4_v2_biome_template())
        d4_v2_row.addWidget(self.cmb_diablo4_v2_biome, 1)
        d4_v2_row.addWidget(self.btn_diablo4_v2_biome)
        ll.addLayout(d4_v2_row)

        chk_row1 = QHBoxLayout()
        self.chk_border = QCheckBox("环山边界")
        self.chk_ramps = QCheckBox("自动坡道")
        self.chk_border.stateChanged.connect(self._on_global_changed)
        self.chk_ramps.stateChanged.connect(self._on_global_changed)
        chk_row1.addWidget(self.chk_border)
        chk_row1.addWidget(self.chk_ramps)
        ll.addLayout(chk_row1)

        chk_row2 = QHBoxLayout()
        self.chk_clear_roads = QCheckBox("道路清障")
        self.chk_fix_path = QCheckBox("自动修通行")
        self.chk_clear_roads.stateChanged.connect(self._on_global_changed)
        self.chk_fix_path.stateChanged.connect(self._on_global_changed)
        chk_row2.addWidget(self.chk_clear_roads)
        chk_row2.addWidget(self.chk_fix_path)
        ll.addLayout(chk_row2)

        self.chk_sync_tileset = QCheckBox("同步生态纹理槽（自动补全雪地/熔岩等贴图）")
        self.chk_sync_tileset.stateChanged.connect(self._on_global_changed)
        ll.addWidget(self.chk_sync_tileset)

        self.chk_block_build_roads = QCheckBox("主干道禁止建造（TD/MOBA 防堵路 WPM 0x08）")
        self.chk_block_build_roads.stateChanged.connect(self._on_global_changed)
        ll.addWidget(self.chk_block_build_roads)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        ll.addWidget(sep)

        hdr_out = QHBoxLayout()
        lbl_o = QLabel("📌 语义要素大纲")
        lbl_o.setStyleSheet("font-weight: 700; font-size: 13px;")
        hdr_out.addWidget(lbl_o, 1)
        ll.addLayout(hdr_out)

        add_row = QHBoxLayout()
        add_row.setSpacing(4)
        btn_az = QPushButton("+ 分区")
        btn_az.clicked.connect(self.add_zone)
        btn_ac = QPushButton("+ 通道")
        btn_ac.clicked.connect(self.add_corridor)
        btn_al = QPushButton("+ 地标")
        btn_al.clicked.connect(self.add_landmark)
        btn_mst = QPushButton("🕸 路网")
        btn_mst.setToolTip("基于最小生成树 (MST) + 战略环路一键自动连接全部陆地分区")
        btn_mst.clicked.connect(self.auto_synthesize_roads)
        btn_del = QPushButton("🗑")
        btn_del.setFixedWidth(30)
        btn_del.setToolTip("删除当前选中要素")
        btn_del.clicked.connect(self.delete_selected_element)
        add_row.addWidget(btn_az)
        add_row.addWidget(btn_ac)
        add_row.addWidget(btn_al)
        add_row.addWidget(btn_mst)
        add_row.addWidget(btn_del)
        ll.addLayout(add_row)

        self.outline_tree = QTreeWidget()
        self.outline_tree.setHeaderHidden(True)
        self.outline_tree.itemClicked.connect(self._on_outline_clicked)
        ll.addWidget(self.outline_tree, 1)
        splitter.addWidget(left)

        # ── 中栏：交互式语义规划画布 + A/B 方案对比 ──
        center = QFrame()
        center.setObjectName("Card")
        cl = QVBoxLayout(center)
        cl.setContentsMargins(8, 8, 8, 8)
        cl.setSpacing(6)

        # 图层切换栏
        mode_bar = QHBoxLayout()
        mode_bar.setSpacing(6)
        self._mode_btns: Dict[str, QPushButton] = {}
        for mk, mlbl in (
            ("terrain", "🌍 地貌"),
            ("pathing", "🟢 通行"),
            ("elevation", "⛰ 等高线"),
            ("tactical", "🎯 战术流线"),
        ):
            b = QPushButton(mlbl)
            b.setCheckable(True)
            b.setChecked(mk == "terrain")
            b.clicked.connect(lambda _=False, k=mk: self._set_preview_mode(k))
            mode_bar.addWidget(b)
            self._mode_btns[mk] = b
        self.chk_show_semantic = QCheckBox("语义层")
        self.chk_show_semantic.setChecked(True)
        self.chk_show_semantic.stateChanged.connect(lambda _: self._rebuild_canvas())
        mode_bar.addWidget(self.chk_show_semantic)

        self.chk_snap_grid = QCheckBox("🧲吸附5%")
        self.chk_snap_grid.setToolTip("拖拽分区/地标/路点时按 0.05 步长精准吸附对齐")
        mode_bar.addWidget(self.chk_snap_grid)

        btn_reset_zoom = QPushButton("🔍 100%")
        btn_reset_zoom.setToolTip("重置画布缩放（滚轮缩放 / 中键平移）")
        btn_reset_zoom.clicked.connect(lambda: self.canvas_view.reset_zoom())
        mode_bar.addWidget(btn_reset_zoom)

        mode_bar.addStretch(1)
        self.lbl_score_pill = QLabel("质检评分: --")
        self.lbl_score_pill.setStyleSheet(
            "padding: 3px 10px; border-radius: 10px; background: rgba(16,185,129,0.2); color: #34D399; font-weight: 700;"
        )
        mode_bar.addWidget(self.lbl_score_pill)
        cl.addLayout(mode_bar)

        self.center_tabs = QTabWidget()
        cl.addWidget(self.center_tabs, 1)

        # Tab 1: 语义交互画布（支持滚轮缩放、中键平移、右键速建、拖拽分区/缩放柄/多边形顶点/路点）
        canvas_wrap = QWidget()
        cwl = QVBoxLayout(canvas_wrap)
        cwl.setContentsMargins(0, 0, 0, 0)
        cwl.setSpacing(4)
        self.scene = QGraphicsScene(0, 0, _CANVAS_SIZE, _CANVAS_SIZE, self)
        self.scene.setBackgroundBrush(QBrush(QColor("#0B101B")))
        self.canvas_view = _ZoomableTerrainView(
            self.scene,
            on_hover_norm=self._on_canvas_hover,
            on_context_norm=self._on_canvas_context_menu,
        )
        self.canvas_view.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.canvas_view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.canvas_view.setDragMode(QGraphicsView.DragMode.NoDrag)
        cwl.addWidget(self.canvas_view, 1)

        self.lbl_canvas_hud = QLabel("💡 滚轮缩放 · 中键平移 · 右键画布任意位置快速落区/放出生点 · 拖动金色缩放柄/绿色顶点柄实时变形")
        self.lbl_canvas_hud.setObjectName("Muted")
        self.lbl_canvas_hud.setStyleSheet("font-size: 11px; padding: 2px 6px;")
        cwl.addWidget(self.lbl_canvas_hud)

        legend_lbl = QLabel(
            "图例：<span style='color:#3B82F6'>●基地</span>  "
            "<span style='color:#F97316'>●刷怪</span>  "
            "<span style='color:#8B5CF6'>●高地</span>  "
            "<span style='color:#10B981'>●森林</span>  "
            "<span style='color:#06B6D4'>●湖泊</span>  "
            "<span style='color:#EF4444'>●Boss</span>  "
            "<span style='color:#EC4899'>●神坛</span>  "
            "<span style='color:#FACC15'>■暴雪坡道/缩放柄</span>"
        )
        legend_lbl.setStyleSheet("font-size: 11px; padding: 1px 6px; color: #94A3B8;")
        cwl.addWidget(legend_lbl)
        self.center_tabs.addTab(canvas_wrap, "📐 语义规划画布")

        # Tab 2: A/B 方案并排对比
        ab_w = QWidget()
        ab_l = QVBoxLayout(ab_w)
        ab_top = QHBoxLayout()
        ab_top.addWidget(QLabel("方案 B 对比目标："))
        self.cmb_compare = QComboBox()
        self.cmb_compare.setMinimumWidth(200)
        self.cmb_compare.currentIndexChanged.connect(self._refresh_ab_compare)
        ab_top.addWidget(self.cmb_compare)
        btn_adopt_b = QPushButton("✔ 采用方案 B 替换当前方案")
        btn_adopt_b.clicked.connect(self._adopt_compare_b)
        ab_top.addWidget(btn_adopt_b)
        self.chk_ab_diff = QCheckBox("🔬 差异高亮视图")
        self.chk_ab_diff.stateChanged.connect(lambda _: self._refresh_ab_compare())
        ab_top.addWidget(self.chk_ab_diff)
        ab_top.addStretch(1)
        ab_l.addLayout(ab_top)

        self.lbl_ab_delta = QLabel("选择或克隆对比方案以查看指标增量（Δ评分 / Δ装饰物 / Δ坡道 / 变化格占比）")
        self.lbl_ab_delta.setObjectName("Muted")
        self.lbl_ab_delta.setWordWrap(True)
        ab_l.addWidget(self.lbl_ab_delta)

        ab_split = QHBoxLayout()
        self.lbl_ab_a_img = QLabel("方案 A 预览")
        self.lbl_ab_a_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ab_a_img.setMinimumSize(280, 280)
        self.lbl_ab_a_info = QLabel("")
        self.lbl_ab_a_info.setWordWrap(True)
        box_a = QVBoxLayout()
        box_a.addWidget(QLabel("🅰 当前方案 (A)"))
        box_a.addWidget(self.lbl_ab_a_img, 1)
        box_a.addWidget(self.lbl_ab_a_info)

        self.lbl_ab_b_img = QLabel("请点击顶部「📋 克隆对比」或在上方选择方案 B")
        self.lbl_ab_b_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ab_b_img.setMinimumSize(280, 280)
        self.lbl_ab_b_img.setWordWrap(True)
        self.lbl_ab_b_info = QLabel("")
        self.lbl_ab_b_info.setWordWrap(True)
        box_b = QVBoxLayout()
        box_b.addWidget(QLabel("🅱 对比方案 (B)"))
        box_b.addWidget(self.lbl_ab_b_img, 1)
        box_b.addWidget(self.lbl_ab_b_info)

        ab_split.addLayout(box_a, 1)
        ab_split.addLayout(box_b, 1)
        ab_l.addLayout(ab_split, 1)
        self.center_tabs.addTab(ab_w, "⚖ A/B 方案对比")

        # Tab 3: 批量 4 变体选优工坊（2×2 缩略图 + 择优一键采用）
        var_w = QWidget()
        var_l = QVBoxLayout(var_w)
        var_top = QHBoxLayout()
        btn_gen_vars = QPushButton("🎲 立即生成 4 套精选变体")
        btn_gen_vars.setStyleSheet("background: #7C3AED; color: #FFFFFF; font-weight: 700; padding: 4px 12px;")
        btn_gen_vars.clicked.connect(self.refresh_variant_gallery)
        self.chk_var_style = QCheckBox("混搭 4 种地质风貌")
        self.chk_var_style.setChecked(True)
        self.chk_var_theme = QCheckBox("混搭不同生态主题")
        self.chk_var_theme.setChecked(False)
        var_top.addWidget(btn_gen_vars)
        var_top.addWidget(self.chk_var_style)
        var_top.addWidget(self.chk_var_theme)
        var_top.addStretch(1)
        var_l.addLayout(var_top)

        var_grid = QGridLayout()
        var_grid.setSpacing(8)
        self._variant_cards: List[Tuple[QLabel, QLabel, QPushButton]] = []
        for vi in range(4):
            card = QFrame()
            card.setObjectName("Card")
            cl_v = QVBoxLayout(card)
            cl_v.setContentsMargins(6, 6, 6, 6)
            cl_v.setSpacing(4)
            img_l = QLabel(f"变体 #{vi + 1}\n点击上方按钮生成")
            img_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            img_l.setMinimumSize(210, 210)
            info_l = QLabel("")
            info_l.setWordWrap(True)
            info_l.setStyleSheet("font-size: 11px;")
            btn_use = QPushButton(f"✔ 采用变体 #{vi + 1}")
            btn_use.setEnabled(False)
            btn_use.clicked.connect(lambda _=False, idx=vi: self.adopt_variant(idx))
            cl_v.addWidget(img_l, 1)
            cl_v.addWidget(info_l)
            cl_v.addWidget(btn_use)
            var_grid.addWidget(card, vi // 2, vi % 2)
            self._variant_cards.append((img_l, info_l, btn_use))
        var_l.addLayout(var_grid, 1)
        self.center_tabs.addTab(var_w, "🧪 4 变体选优")

        def _on_center_tab_changed(idx: int) -> None:
            if idx == 1:
                self._refresh_ab_compare()
            elif idx == 2 and not self._variant_results:
                self.refresh_variant_gallery()

        self.center_tabs.currentChanged.connect(_on_center_tab_changed)

        splitter.addWidget(center)

        # ── 右栏：属性检查器 / 质检评分报告 / JSON 源码 ──
        right = QFrame()
        right.setObjectName("Card")
        right.setMinimumWidth(290)
        right.setMaximumWidth(410)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 8, 8, 8)
        self.right_tabs = QTabWidget()
        rl.addWidget(self.right_tabs)

        # Tab 1: 属性检查器
        insp_scroll = QScrollArea()
        insp_scroll.setWidgetResizable(True)
        insp_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._insp_host = QWidget()
        self.insp_layout = QVBoxLayout(self._insp_host)
        self.insp_layout.setContentsMargins(6, 6, 6, 6)
        self.insp_layout.setSpacing(6)
        insp_scroll.setWidget(self._insp_host)
        self.right_tabs.addTab(insp_scroll, "🎛 属性")

        # Tab 2: 质检评分报告
        qa_w = QWidget()
        qa_l = QVBoxLayout(qa_w)
        qa_l.setContentsMargins(6, 6, 6, 6)
        qa_l.setSpacing(8)
        self.lbl_qa_grade = QLabel("S · 100 分")
        self.lbl_qa_grade.setStyleSheet("font-size: 22px; font-weight: 800; color: #34D399;")
        qa_l.addWidget(self.lbl_qa_grade)

        self._qa_bars: Dict[str, Tuple[QProgressBar, int]] = {}
        for k, lbl_s, mx in (
            ("connectivity", "通行连通性", 40),
            ("clearance", "道路净空/防穿模", 25),
            ("richness", "地貌层次丰富度", 20),
            ("layout", "布局与要素完整", 15),
        ):
            row = QHBoxLayout()
            lb = QLabel(f"{lbl_s}")
            lb.setFixedWidth(104)
            bar = QProgressBar()
            bar.setRange(0, mx)
            bar.setFormat(f"%v / {mx}")
            row.addWidget(lb)
            row.addWidget(bar, 1)
            qa_l.addLayout(row)
            self._qa_bars[k] = (bar, mx)

        self.lbl_qa_stats = QLabel("")
        self.lbl_qa_stats.setObjectName("Muted")
        self.lbl_qa_stats.setWordWrap(True)
        qa_l.addWidget(self.lbl_qa_stats)

        btn_autofix = QPushButton("🛠 一键自动优化修复")
        btn_autofix.setToolTip("自动开启自动坡道、道路清障、自动修通行，并补齐缺失的玩家出生点")
        btn_autofix.clicked.connect(self.auto_optimize_design)
        qa_l.addWidget(btn_autofix)

        self.qa_issues_list = QListWidget()
        self.qa_issues_list.itemClicked.connect(self._on_issue_clicked)
        qa_l.addWidget(self.qa_issues_list, 1)
        self.right_tabs.addTab(qa_w, "🧪 质检评分")

        # Tab 3: JSON 协议源码
        json_w = QWidget()
        json_l = QVBoxLayout(json_w)
        json_l.setContentsMargins(6, 6, 6, 6)
        self.json_edit = QPlainTextEdit()
        self.json_edit.setFont(QFont("Consolas", 9))
        json_l.addWidget(self.json_edit, 1)
        btn_apply_json = QPushButton("🔄 应用 JSON 源码并重新编译")
        btn_apply_json.clicked.connect(self.apply_json_editor)
        json_l.addWidget(btn_apply_json)
        self.right_tabs.addTab(json_w, "{ } JSON")

        splitter.addWidget(right)
        splitter.setSizes([260, 650, 340])

    # ── 项目加载与文件管理 ────────────────────────────────────────────────────

    def reload(self, *, force: bool = False) -> None:
        cfg = self._get_cfg()
        self._cfg = cfg
        self.ext_banner.setVisible(False)
        if cfg is None or not cfg.project_path:
            self._designs_dir = None
            self._current_file = None
            self._refresh_file_list()
            self._refresh_rollback_btn()
            self.recompile_preview()
            return
        proj = Path(cfg.project_path)
        self._designs_dir = resolve_terrain_designs_dir(proj)
        self._designs_dir.mkdir(parents=True, exist_ok=True)
        self._refresh_file_list(select_first=force or self._current_file is None)
        self._refresh_rollback_btn()

    def _refresh_file_list(self, *, select_first: bool = False, select_path: Optional[Path] = None) -> None:
        self._rebuilding = True
        try:
            self.file_combo.clear()
            self.cmb_compare.clear()
            self.cmb_compare.addItem("（选择方案 B 进行 A/B 对比）", "")
            files = sorted(self._designs_dir.glob("*.terrain.json")) if (self._designs_dir and self._designs_dir.is_dir()) else []
            for f in files:
                self.file_combo.addItem(f.name, str(f))
                self.cmb_compare.addItem(f.name, str(f))
            if not files:
                self.file_combo.addItem("(内存示例方案 — 点击「保存」落盘)", "")
                self._current_file = None
                self._sync_all_ui()
                self.recompile_preview()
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
            self._rebuilding = False

    def _on_file_selected(self, idx: int) -> None:
        if self._rebuilding or idx < 0:
            return
        raw = str(self.file_combo.itemData(idx) or "")
        if not raw:
            return
        p = Path(raw)
        if p.is_file() and p != self._current_file:
            self._load_file(p)

    def _load_file(self, path: Path) -> None:
        try:
            raw_doc = json.loads(path.read_text(encoding="utf-8"))
            self._doc = load_terrain_design_file(path)
            # The shared terrain schema predates the v2.0 renderer envelope and
            # intentionally strips unknown top-level keys. Reattach the
            # additive Diablo metadata after normalization so round-trips keep
            # the selected brush available to the page and preview bridge.
            if isinstance(raw_doc, dict):
                for key in ("diablo4_biome", "diablo4_biome_index", "diablo4_lookdev", "diablo4_biome_metadata", "diablo4_v2_biome", "render_v060_biome"):
                    if key in raw_doc:
                        self._doc[key] = copy.deepcopy(raw_doc[key])
            self._current_file = path
            self._undo_stack.clear()
            self._redo_stack.clear()
            self._set_dirty(False)
            self.ext_banner.setVisible(False)
            self._rewatch_current()
            self._sync_all_ui()
            self.recompile_preview()
            self.lbl_status.setText(f"已载入 {path.name}")
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", f"无法解析 {path.name}：\n{exc}")

    def _rewatch_current(self) -> None:
        existing = self._watcher.files()
        if existing:
            self._watcher.removePaths(existing)
        if self._current_file is not None and self._current_file.is_file():
            self._watcher.addPath(str(self._current_file))

    def stop_watcher(self) -> None:
        existing = self._watcher.files()
        if existing:
            self._watcher.removePaths(existing)

    def _on_external_file_changed(self, path_str: str) -> None:
        if self._suppress_watcher or not path_str:
            return
        p = Path(path_str)
        if not p.is_file():
            return
        if not self._dirty:
            self._load_file(p)
            self.lbl_status.setText(f"🤖 已自动热重载外部 AI 修改: {p.name}")
        else:
            self.lbl_ext_msg.setText(f"🤖 检测到外部 AI 更新了 {p.name}（本地有未保存修改）")
            self.ext_banner.setVisible(True)
        self._rewatch_current()

    def _reload_current_from_disk(self) -> None:
        if self._current_file is not None and self._current_file.is_file():
            self._load_file(self._current_file)

    def _new_design_dialog(self) -> None:
        dlg = NewTerrainDesignDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        did, name, tpl, theme = dlg.get_values()
        doc = create_terrain_template(tpl, did, name)
        if theme:
            doc["theme"] = theme
        self._push_undo()
        self._doc = doc
        self._current_file = (self._designs_dir / f"{did}.terrain.json") if self._designs_dir else None
        if self._current_file is not None:
            self.save_now()
        else:
            self._set_dirty(True)
            self._sync_all_ui()
            self.recompile_preview()

    def clone_for_ab_compare(self) -> Optional[Path]:
        """克隆当前方案为新变体并自动载入 B 侧用于 A/B 对比。"""
        base_id = sanitize_design_id(self._doc.get("id", "ai_terrain_plan"))
        clone_doc = copy.deepcopy(self._doc)
        clone_doc["id"] = f"{base_id}_alt"
        clone_doc["name"] = f"{self._doc.get('name', base_id)} (对比变体)"
        clone_doc["macro"]["seed"] = int(clone_doc["macro"].get("seed", 2026)) + 101
        self._compare_doc = normalize_terrain_design(clone_doc)

        out_path: Optional[Path] = None
        if self._designs_dir is not None:
            idx = 2
            cand = self._designs_dir / f"{base_id}_v{idx}.terrain.json"
            while cand.exists():
                idx += 1
                cand = self._designs_dir / f"{base_id}_v{idx}.terrain.json"
            clone_doc["id"] = cand.stem.replace(".terrain", "")
            self._compare_doc = save_terrain_design_file(cand, clone_doc)
            out_path = cand
            self._refresh_file_list(select_path=self._current_file)
            for i in range(self.cmb_compare.count()):
                if self.cmb_compare.itemData(i) == str(cand):
                    self.cmb_compare.setCurrentIndex(i)
                    break
        self.center_tabs.setCurrentIndex(1)
        self._refresh_ab_compare()
        self.lbl_status.setText("已生成对比变体并切换至 A/B 对比视图")
        return out_path

    def extract_from_current_map(self) -> Optional[Dict[str, Any]]:
        """逆向分析当前 Lni 地图并提取声明式语义方案。"""
        base_w3e, ex_d, ex_u, ex_r = self._get_base_map_context()
        if base_w3e is None:
            QMessageBox.information(self, "未找到地图底图", "请先在「项目工作台」选择并解包 Lni 地图后再提取语义方案。")
            return None
        cfg = self._get_cfg()
        mname = sanitize_design_id(cfg.map_name if cfg else "extracted_map", "extracted_map")
        doc, notes = extract_design_from_map(
            base_w3e,
            doodads=ex_d,
            units=ex_u,
            regions=ex_r,
            design_id=f"{mname}_extracted",
            name=f"{cfg.map_name if cfg else '现有地图'} (逆向提取)",
        )
        self._push_undo()
        self._doc = doc
        self._selected_kind, self._selected_id = "", ""
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()
        self.lbl_status.setText(f"📥 已从当前地图逆向提取：{'; '.join(notes[:3])}")
        self._log("OK", f"[AI地形设计器] 地图逆向提取完成：{'; '.join(notes)}")
        return doc

    def save_now(self) -> bool:
        if self._designs_dir is None:
            QMessageBox.information(self, "未选择项目", "请先在「项目工作台」选择项目目录后再保存地形方案。")
            return False
        did = sanitize_design_id(self._doc.get("id", "ai_terrain_plan"))
        self._doc["id"] = did
        if self._current_file is None:
            self._current_file = self._designs_dir / f"{did}.terrain.json"
        self._suppress_watcher = True
        try:
            preserved_metadata = {
                key: copy.deepcopy(self._doc[key])
                for key in (
                    "diablo4_biome",
                    "diablo4_biome_index",
                    "diablo4_lookdev",
                    "diablo4_biome_metadata",
                    "diablo4_v2_biome",
                    "render_v060_biome",
                )
                if key in self._doc
            }
            try:
                json.dumps(preserved_metadata, ensure_ascii=False, allow_nan=False)
            except (TypeError, ValueError):
                preserved_metadata = {}
            self._doc = save_terrain_design_file(self._current_file, self._doc)
            if preserved_metadata:
                self._doc.update(copy.deepcopy(preserved_metadata))
                persisted = json.loads(self._current_file.read_text(encoding="utf-8"))
                persisted.update(copy.deepcopy(preserved_metadata))
                self._current_file.write_text(
                    json.dumps(persisted, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8",
                )
        finally:
            QTimer.singleShot(200, lambda: setattr(self, "_suppress_watcher", False))
        self._set_dirty(False)
        self.ext_banner.setVisible(False)
        self._rewatch_current()
        self._refresh_file_list(select_path=self._current_file)
        self.lbl_status.setText(f"已保存 {self._current_file.name}")
        self._log("INFO", f"[AI地形设计器] 已保存方案：{self._current_file.name}")
        return True

    # ── Undo / Redo ──────────────────────────────────────────────────────────

    def _set_dirty(self, dirty: bool) -> None:
        self._dirty = bool(dirty)
        self.btn_save.setText("💾 保存*" if self._dirty else "💾 保存")

    def _push_undo(self) -> None:
        self._undo_stack.append(copy.deepcopy(self._doc))
        if len(self._undo_stack) > 40:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._redo_stack.append(copy.deepcopy(self._doc))
        self._doc = self._undo_stack.pop()
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        self._undo_stack.append(copy.deepcopy(self._doc))
        self._doc = self._redo_stack.pop()
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()

    # ── 全局配置与语义要素增删改 ─────────────────────────────────────────────

    def _on_global_changed(self, *_args) -> None:
        if self._rebuilding:
            return
        self._push_undo()
        self._doc["theme"] = str(self.cmb_theme.currentData() or "lordaeron_meadow")
        self._doc["symmetry"] = str(self.cmb_sym.currentData() or "none")
        m = self._doc["macro"]
        m["seed"] = int(self.sp_seed.value())
        m["terrain_style"] = str(self.cmb_style.currentData() or "classic")
        m["relief_amplitude"] = round(float(self.sp_relief.value()), 1)
        m["ambient_forest_density"] = round(float(self.sp_forest.value()), 3)
        m["edge_mountain_border"] = self.chk_border.isChecked()
        r = self._doc["rules"]
        r["auto_ramps"] = self.chk_ramps.isChecked()
        r["keep_roads_clear"] = self.chk_clear_roads.isChecked()
        r["auto_fix_pathing"] = self.chk_fix_path.isChecked()
        r["sync_theme_tileset"] = self.chk_sync_tileset.isChecked()
        r["block_build_on_roads"] = self.chk_block_build_roads.isChecked()
        self._doc.setdefault("atmosphere", {})["weather_id"] = str(self.cmb_weather.currentData() or "")
        self._set_dirty(True)
        self._schedule_recompile()

    def patch_from_prompt_input(self, instruction_override: Optional[str] = None) -> Tuple[Dict[str, Any], List[str]]:
        """自然语言增量微调：在保留现有布局的前提下叠加修改方案。"""
        text = (self.ed_prompt.text() if instruction_override is None else instruction_override).strip()
        if not text:
            text = "东北加个Boss，开启暴雪，道路禁造"
            self.ed_prompt.setText(text)
        patched, notes = patch_design_from_instruction(self._doc, text)
        self._push_undo()
        self._doc = patched
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()
        self.lbl_status.setText(f"🪄 增量微调：{' | '.join(notes[:3])}")
        self._log("OK", f"[AI地形设计器] 增量微调「{text}」→ {'; '.join(notes)}")
        return patched, notes

    def generate_from_prompt_input(self, prompt_override: Optional[str] = None) -> Dict[str, Any]:
        """根据顶部语义速构栏输入的自然语言描述一键生成完整高分方案。"""
        text = (self.ed_prompt.text() if prompt_override is None else prompt_override).strip()
        if not text:
            text = "对称雪地MOBA，中间河道，四角野区，中央巨石阵高台"
            self.ed_prompt.setText(text)
        doc, notes = generate_design_from_prompt(text)
        self._push_undo()
        self._doc = doc
        self._selected_kind, self._selected_id = "", ""
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()
        summary = " | ".join(notes[:4])
        self.lbl_status.setText(f"✨ 语义速构完成：{summary}")
        self._log("OK", f"[AI地形设计器] 语义速构「{text}」→ {'; '.join(notes)}")
        return doc

    def reroll_seed(self) -> None:
        self.sp_seed.setValue((int(self.sp_seed.value()) * 1103 + 7919) % 999999 + 1)

    def add_zone(self, *, role: str = "arena", x: float = 0.5, y: float = 0.5, name: str = "") -> Dict[str, Any]:
        self._push_undo()
        idx = len(self._doc["zones"]) + 1
        rm = ZONE_ROLE_META.get(role, ZONE_ROLE_META["arena"])
        elev = 1 if role in ("highland", "boss_lair") else (-1 if role == "lake" else (2 if role == "cliff_wall" else 0))
        z = make_zone(name=name or f"{rm['label'].split('/')[0].strip()} {idx}", role=role, x=x, y=y, radius=0.11, elevation=elev)
        self._doc["zones"].append(z)
        self._selected_kind, self._selected_id = "zone", z["id"]
        self._set_dirty(True)
        self._sync_all_ui()
        self._schedule_recompile()
        return z

    def add_corridor(self) -> Dict[str, Any]:
        self._push_undo()
        zones = self._doc.get("zones") or []
        fz = zones[0]["id"] if len(zones) >= 1 else ""
        tz = zones[1]["id"] if len(zones) >= 2 else ""
        c = make_corridor(
            name=f"新通道 {len(self._doc['corridors']) + 1}",
            kind="road",
            from_zone=fz,
            to_zone=tz,
            waypoints=[] if (fz and tz) else [[0.2, 0.5], [0.8, 0.5]],
        )
        self._doc["corridors"].append(c)
        self._selected_kind, self._selected_id = "corridor", c["id"]
        self._set_dirty(True)
        self._sync_all_ui()
        self._schedule_recompile()
        return c

    def add_landmark(self, *, kind: str = "preset", x: float = 0.5, y: float = 0.5, name: str = "") -> Dict[str, Any]:
        self._push_undo()
        lm = make_landmark(
            name=name or ("玩家出生点" if kind == "spawn_point" else f"地标 {len(self._doc['landmarks']) + 1}"),
            kind=kind,
            x=x,
            y=y,
            preset="camp_campfire",
            type_id="sloc" if kind == "spawn_point" else "Hpal",
        )
        self._doc["landmarks"].append(lm)
        self._selected_kind, self._selected_id = "landmark", lm["id"]
        self._set_dirty(True)
        self._sync_all_ui()
        self._schedule_recompile()
        return lm

    def duplicate_selected_element(self) -> None:
        if not self._selected_id:
            return
        self._push_undo()
        if self._selected_kind == "zone":
            src = next((z for z in self._doc["zones"] if z["id"] == self._selected_id), None)
            if src is not None:
                dup = make_zone(**{k: v for k, v in copy.deepcopy(src).items() if k != "id"})
                dup["name"] = f"{src['name']} 副本"
                dup["x"] = round(min(0.95, float(src["x"]) + 0.08), 4)
                dup["y"] = round(min(0.95, float(src["y"]) + 0.06), 4)
                self._doc["zones"].append(dup)
                self._selected_id = dup["id"]
        elif self._selected_kind == "landmark":
            src = next((l for l in self._doc["landmarks"] if l["id"] == self._selected_id), None)
            if src is not None:
                dup = make_landmark(**{k: v for k, v in copy.deepcopy(src).items() if k != "id"})
                dup["name"] = f"{src['name']} 副本"
                dup["x"] = round(min(0.95, float(src["x"]) + 0.06), 4)
                self._doc["landmarks"].append(dup)
                self._selected_id = dup["id"]
        self._set_dirty(True)
        self._sync_all_ui()
        self._schedule_recompile()

    def delete_selected_element(self) -> None:
        if not self._selected_id:
            return
        # 锁定保护：已锁定要素不可误删
        if self._selected_kind == "zone":
            cur = next((z for z in self._doc["zones"] if z["id"] == self._selected_id), None)
            if cur and cur.get("locked"):
                self.lbl_status.setText("🔒 该分区已锁定，请在右侧取消「锁定要素」后再删除")
                return
        elif self._selected_kind == "corridor":
            cur = next((c for c in self._doc["corridors"] if c["id"] == self._selected_id), None)
            if cur and cur.get("locked"):
                self.lbl_status.setText("🔒 该通道已锁定，请先解锁再删除")
                return
        elif self._selected_kind == "landmark":
            cur = next((l for l in self._doc["landmarks"] if l["id"] == self._selected_id), None)
            if cur and cur.get("locked"):
                self.lbl_status.setText("🔒 该地标已锁定，请先解锁再删除")
                return
        self._push_undo()
        if self._selected_kind == "zone":
            self._doc["zones"] = [z for z in self._doc["zones"] if z["id"] != self._selected_id]
        elif self._selected_kind == "corridor":
            self._doc["corridors"] = [c for c in self._doc["corridors"] if c["id"] != self._selected_id]
        elif self._selected_kind == "landmark":
            self._doc["landmarks"] = [l for l in self._doc["landmarks"] if l["id"] != self._selected_id]
        self._selected_kind, self._selected_id = "", ""
        self._set_dirty(True)
        self._sync_all_ui()
        self._schedule_recompile()

    def delete_selected(self) -> None:
        """兼容 War3PyMainWindow 全局 Delete 快捷键。"""
        self.delete_selected_element()

    def auto_synthesize_roads(self) -> List[str]:
        """一键用 Kruskal 最小生成树 + 战略环路自动连通全部陆地分区。"""
        self._push_undo()
        self._doc, notes = synthesize_road_network(self._doc, add_loops=True)
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()
        self.lbl_status.setText(f"🕸 MST 自动路网完成（新增 {len(notes)} 项）")
        self._log("OK", f"[AI地形设计器] 自动路网：{'; '.join(notes[:4])}")
        return notes

    # ── 编译预览、语义画布与质检渲染 ─────────────────────────────────────────

    def _set_preview_mode(self, mode: str) -> None:
        self._preview_mode = mode
        for k, b in self._mode_btns.items():
            b.setChecked(k == mode)
        self._rebuild_canvas()
        if self.center_tabs.currentIndex() == 1:
            self._refresh_ab_compare()

    def _schedule_recompile(self) -> None:
        self._compile_timer.start()

    def _get_base_map_context(self):
        cfg = self._get_cfg()
        lni = Path(cfg.map_lni_dir) if (cfg and cfg.map_lni_dir) else None
        return load_map_base_context(lni)

    def recompile_preview(self) -> CompiledTerrainResult:
        base_w3e, ex_d, ex_u, ex_r = self._get_base_map_context()
        compiled = compile_terrain_design(
            self._doc,
            base_w3e=base_w3e,
            existing_doodads=ex_d,
            existing_units=ex_u,
            existing_regions=ex_r,
        )
        # The shared schema predates the Diablo IV render extension. Preserve
        # the normalized geometry while carrying the render contract forward
        # to the 3D preview callback.
        if isinstance(getattr(compiled, "doc", None), dict):
            for key in (
                "render_v060_biome",
                "diablo4_biome",
                "diablo4_lookdev",
                "diablo4_biome_index",
                "diablo4_biome_metadata",
                "diablo4_v2_biome",
            ):
                if key in self._doc:
                    compiled.doc[key] = copy.deepcopy(self._doc[key])
        self._last_compiled = compiled
        self._rebuild_canvas()
        self._refresh_qa_panel(compiled)
        self._sync_json_editor()
        if self.center_tabs.currentIndex() == 1:
            self._refresh_ab_compare()
        return compiled

    def _rebuild_canvas(self) -> None:
        self.scene.clear()
        if self._last_compiled is not None:
            im = render_design_preview_image(
                self._last_compiled,
                mode=self._preview_mode,
                size=int(_CANVAS_SIZE),
                draw_overlays=not self.chk_show_semantic.isChecked(),
            )
            bg_item = QGraphicsPixmapItem(_pil_to_qpixmap(im))
            bg_item.setZValue(0.0)
            self.scene.addItem(bg_item)

        if not self.chk_show_semantic.isChecked():
            return

        # 绘制对称轴辅助虚线（直观显示 mirror_x / mirror_y / diagonal / quad 对称基准线）
        sym_m = str(self._doc.get("symmetry") or "none")
        if sym_m != "none":
            axis_pen = QPen(QColor(56, 189, 248, 120), 1.4, Qt.PenStyle.DashDotLine)
            half = _CANVAS_SIZE * 0.5
            axis_segs: List[Tuple[float, float, float, float]] = []
            if sym_m in ("mirror_x", "quad"):
                axis_segs.append((half, 0.0, half, _CANVAS_SIZE))
            if sym_m in ("mirror_y", "quad"):
                axis_segs.append((0.0, half, _CANVAS_SIZE, half))
            if sym_m == "diagonal":
                axis_segs.append((0.0, 0.0, _CANVAS_SIZE, _CANVAS_SIZE))
                axis_segs.append((half - 16.0, half, half + 16.0, half))
                axis_segs.append((half, half - 16.0, half, half + 16.0))
            for ax0, ay0, ax1, ay1 in axis_segs:
                al = QGraphicsLineItem(ax0, ay0, ax1, ay1)
                al.setPen(axis_pen)
                al.setZValue(5.0)
                self.scene.addItem(al)

        exp_zones, exp_corridors, _exp_lms = expand_symmetric_design(self._doc)
        zone_map = {z["id"]: z for z in exp_zones}
        orig_zone_ids = {z["id"] for z in self._doc.get("zones", [])}
        orig_corr_ids = {c["id"] for c in self._doc.get("corridors", [])}
        seed_val = int(self._doc.get("macro", {}).get("seed", 2026))
        from ..ai_terrain.compiler import _build_corridor_polyline

        # 绘制语义通道（沿真实蜿蜒曲线 + 支持鼠标直接点选）
        w3e_ref = self._last_compiled.w3e if self._last_compiled is not None else None
        for c_idx, c in enumerate(exp_corridors):
            path = QPainterPath()
            if w3e_ref is not None:
                poly_g = _build_corridor_polyline(w3e_ref, c, zone_map, seed_val + c_idx * 53)
                if len(poly_g) < 2:
                    continue
                gw1 = max(1.0, float(w3e_ref.grid_w - 1))
                gh1 = max(1.0, float(w3e_ref.grid_h - 1))
                pts_px = [((gx / gw1) * _CANVAS_SIZE, (1.0 - gy / gh1) * _CANVAS_SIZE) for gx, gy in poly_g]
            else:
                pts_n: List[Tuple[float, float]] = []
                fz, tz = str(c.get("from_zone") or ""), str(c.get("to_zone") or "")
                if fz in zone_map:
                    pts_n.append((float(zone_map[fz]["x"]), float(zone_map[fz]["y"])))
                for pt in c.get("waypoints") or []:
                    pts_n.append((float(pt[0]), float(pt[1])))
                if tz in zone_map:
                    pts_n.append((float(zone_map[tz]["x"]), float(zone_map[tz]["y"])))
                if len(pts_n) < 2:
                    continue
                pts_px = [(p[0] * _CANVAS_SIZE, (1.0 - p[1]) * _CANVAS_SIZE) for p in pts_n]

            path.moveTo(pts_px[0][0], pts_px[0][1])
            for px_x, px_y in pts_px[1:]:
                path.lineTo(px_x, px_y)

            km = CORRIDOR_KIND_META.get(c["kind"], CORRIDOR_KIND_META["road"])
            is_sel = self._selected_kind == "corridor" and self._selected_id == c["id"]
            is_orig = c["id"] in orig_corr_ids
            pen_col = QColor("#FACC15") if is_sel else QColor(km["color"])
            pen_col.setAlpha(220 if is_orig else 115)
            pen = QPen(pen_col, max(2.8, float(c["width_tiles"]) * 1.15), Qt.PenStyle.SolidLine if is_orig else Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            c_item = _ClickableCorridorItem(
                c["id"],
                path,
                pen,
                self._on_canvas_selected,
                tooltip=f"通道：{c['name']} ({c['kind']} · 宽 {c['width_tiles']}格)",
                selectable=is_orig,
            )
            self.scene.addItem(c_item)

            # 若当前选中此源通道，显示可拖拽途经点柄
            if is_sel and is_orig:
                src_c = next((x for x in self._doc.get("corridors", []) if x["id"] == c["id"]), None)
                if src_c is not None:
                    for wi, wpt in enumerate(src_c.get("waypoints") or []):
                        self.scene.addItem(_WaypointHandle(c["id"], wi, float(wpt[0]), float(wpt[1]), self._on_waypoint_dragged))

        # 绘制对称影子分区
        for ez in exp_zones:
            if ez["id"] not in orig_zone_ids:
                self.scene.addItem(_DraggableZoneItem(ez, self._on_zone_dragged, self._on_canvas_selected, is_ghost=True))

        # 绘制可拖拽源分区 + 选中时显示外缘拖拽缩放柄或多边形顶点拖拽柄
        for z in self._doc.get("zones", []):
            zit = _DraggableZoneItem(z, self._on_zone_dragged, self._on_canvas_selected, is_ghost=False)
            self.scene.addItem(zit)
            if self._selected_kind == "zone" and self._selected_id == z["id"]:
                zit._suppress = True
                zit.setSelected(True)
                zit._suppress = False
                if z["shape"] == "polygon" and isinstance(z.get("points"), list):
                    for pi, ppt in enumerate(z["points"]):
                        if isinstance(ppt, (list, tuple)) and len(ppt) >= 2:
                            self.scene.addItem(_PolygonVertexHandle(z["id"], pi, float(ppt[0]), float(ppt[1]), self._on_polygon_vertex_dragged))
                elif z["shape"] in ("circle", "rect"):
                    self.scene.addItem(_ZoneResizeHandle(z, self._on_zone_resized))

        # 绘制可拖拽地标
        for lm in self._doc.get("landmarks", []):
            lit = _DraggableLandmarkItem(lm, self._on_landmark_dragged, self._on_canvas_selected)
            self.scene.addItem(lit)
            if self._selected_kind == "landmark" and self._selected_id == lm["id"]:
                lit._suppress = True
                lit.setSelected(True)
                lit._suppress = False

    def _snap_val(self, v: float) -> float:
        if hasattr(self, "chk_snap_grid") and self.chk_snap_grid.isChecked():
            return round(max(0.03, min(0.97, round(v / 0.05) * 0.05)), 4)
        return round(v, 4)

    def _on_zone_dragged(self, zid: str, nx: float, ny: float) -> None:
        nx, ny = self._snap_val(nx), self._snap_val(ny)
        for z in self._doc.get("zones", []):
            if z["id"] == zid:
                if z.get("locked"):
                    return
                dx, dy = nx - float(z["x"]), ny - float(z["y"])
                z["x"], z["y"] = nx, ny
                if z.get("shape") == "polygon" and isinstance(z.get("points"), list):
                    z["points"] = [
                        [round(max(0.02, min(0.98, float(p[0]) + dx)), 4), round(max(0.02, min(0.98, float(p[1]) + dy)), 4)]
                        for p in z["points"]
                    ]
                break
        self._set_dirty(True)
        self._schedule_recompile()
        if self._selected_kind == "zone" and self._selected_id == zid:
            self._rebuild_inspector()

    def _on_zone_resized(self, zid: str, val1: float, val2: float) -> None:
        for z in self._doc.get("zones", []):
            if z["id"] == zid:
                if z["shape"] == "circle":
                    z["radius"] = val1
                else:
                    z["w"], z["h"] = val1, val2
                break
        self._set_dirty(True)
        self._schedule_recompile()

    def _on_polygon_vertex_dragged(self, zid: str, pt_idx: int, nx: float, ny: float) -> None:
        for z in self._doc.get("zones", []):
            if z["id"] == zid and isinstance(z.get("points"), list) and 0 <= pt_idx < len(z["points"]):
                z["points"][pt_idx] = [nx, ny]
                z["x"] = round(sum(float(p[0]) for p in z["points"]) / len(z["points"]), 4)
                z["y"] = round(sum(float(p[1]) for p in z["points"]) / len(z["points"]), 4)
                break
        self._set_dirty(True)
        self._schedule_recompile()

    def _on_canvas_hover(self, nx: float, ny: float) -> None:
        if self._last_compiled is None:
            self.lbl_canvas_hud.setText(f"归一化坐标: ({nx:.3f}, {ny:.3f})")
            return
        w3e = self._last_compiled.w3e
        gx = max(0, min(w3e.grid_w - 1, int(round(nx * (w3e.grid_w - 1)))))
        gy = max(0, min(w3e.grid_h - 1, int(round(ny * (w3e.grid_h - 1)))))
        layer = w3e.get_layer(gx, gy)
        tags = []
        if w3e.has_water(gx, gy):
            tags.append("🌊水域")
        if w3e.has_ramp(gx, gy):
            tags.append("🟡斜坡")
        tag_s = (" · " + " ".join(tags)) if tags else ""
        self.lbl_canvas_hud.setText(f"📍 归一化 ({nx:.2f}, {ny:.2f}) · 栅格 ({gx}, {gy}) · 悬崖层 L{layer}{tag_s}")

    def _on_canvas_context_menu(self, nx: float, ny: float, global_pos) -> None:
        menu = QMenu(self)
        add_menu = menu.addMenu(f"➕ 在 ({nx:.2f}, {ny:.2f}) 快速放置")
        for role_k, lbl in (
            ("base", "🏰 主城 / 基地"),
            ("arena", "⚔ 战斗广场"),
            ("highland", "⛰ 高地要塞"),
            ("forest", "🌲 森林野区"),
            ("lake", "🌊 湖泊水域"),
            ("boss_lair", "🐉 Boss 巢穴"),
            ("shrine", "✨ 治愈神坛"),
            ("spawn", "🚩 刷怪入口"),
        ):
            act = add_menu.addAction(lbl)
            act.triggered.connect(lambda _=False, rk=role_k: self.add_zone(role=rk, x=nx, y=ny))
        add_menu.addSeparator()
        act_sp = add_menu.addAction("★ 玩家出生点 (sloc)")
        act_sp.triggered.connect(lambda: self.add_landmark(kind="spawn_point", x=nx, y=ny))
        act_pr = add_menu.addAction("🏕 篝火营地地标")
        act_pr.triggered.connect(lambda: self.add_landmark(kind="preset", x=nx, y=ny))

        if self._selected_id:
            menu.addSeparator()
            if self._selected_kind == "zone":
                # 查找鼠标附近另一个分区以支持 2 键快捷连路
                near_z = None
                best_d = 0.22
                for zc in self._doc.get("zones", []):
                    if zc["id"] == self._selected_id:
                        continue
                    dz = ((float(zc["x"]) - nx) ** 2 + (float(zc["y"]) - ny) ** 2) ** 0.5
                    if dz < best_d:
                        best_d = dz
                        near_z = zc
                if near_z is not None:
                    act_link = menu.addAction(f"🔗 铺大道连接到「{near_z['name']}」")

                    def _do_quick_link() -> None:
                        self._push_undo()
                        self._doc["corridors"].append(
                            make_corridor(
                                name=f"快捷大道 → {near_z['name']}",
                                kind="road",
                                from_zone=self._selected_id,
                                to_zone=near_z["id"],
                                width_tiles=4.2,
                                lining="torches",
                                symmetric=(self._doc.get("symmetry", "none") != "none"),
                            )
                        )
                        self._doc["rules"]["connect_zones"].append([self._selected_id, near_z["id"]])
                        self._set_dirty(True)
                        self._sync_all_ui()
                        self._schedule_recompile()

                    act_link.triggered.connect(_do_quick_link)
            if self._selected_kind in ("zone", "landmark"):
                act_dup = menu.addAction("📋 复制当前选中要素")
                act_dup.triggered.connect(self.duplicate_selected_element)
            act_del = menu.addAction("🗑 删除当前选中要素 (Del)")
            act_del.triggered.connect(self.delete_selected_element)
        menu.exec(global_pos)

    def _on_waypoint_dragged(self, cid: str, wp_idx: int, nx: float, ny: float) -> None:
        nx, ny = self._snap_val(nx), self._snap_val(ny)
        for c in self._doc.get("corridors", []):
            if c["id"] == cid:
                wps = c.get("waypoints") or []
                if 0 <= wp_idx < len(wps):
                    wps[wp_idx] = [nx, ny]
                break
        self._set_dirty(True)
        self._schedule_recompile()

    def _on_landmark_dragged(self, lid: str, nx: float, ny: float) -> None:
        nx, ny = self._snap_val(nx), self._snap_val(ny)
        for lm in self._doc.get("landmarks", []):
            if lm["id"] == lid:
                if lm.get("locked"):
                    return
                lm["x"], lm["y"] = nx, ny
                break
        self._set_dirty(True)
        self._schedule_recompile()
        if self._selected_kind == "landmark" and self._selected_id == lid:
            self._rebuild_inspector()

    def _on_canvas_selected(self, kind: str, eid: str) -> None:
        changed = (self._selected_kind != kind or self._selected_id != eid)
        self._selected_kind, self._selected_id = kind, eid
        self._rebuild_inspector()
        if changed:
            self._rebuild_canvas()

    # ── 左栏大纲 & 右栏属性/质检/JSON 同步 ───────────────────────────────────

    def export_v060_biome_render_config(self) -> Dict[str, float]:
        """导出 v0.6.0 生物群系渲染元数据，所有数值由控件限制在有效范围。"""
        return self.v060_biome_controls.export_v060_biome_render_config()

    def export_v060_terrain_render_config(self) -> Dict[str, Any]:
        """导出包含生物群系、太阳方向和水体参数的完整 v0.6.0 设置。"""
        return self.v060_biome_controls.export_v060_terrain_render_config()

    def export_diablo4_biome_metadata(self, biome: Any = None) -> Dict[str, Any]:
        """Export detached v2.0 brush metadata for the selected biome."""
        selected = biome if biome is not None else self.cmb_diablo4_v2_biome.currentData()
        return export_diablo4_biome_metadata(selected)

    def export_diablo4_v2_biome_metadata(self, biome: Any = None) -> Dict[str, Any]:
        return self.export_diablo4_biome_metadata(biome)

    def apply_diablo4_biome_template(self, biome_key: Optional[str] = None) -> bool:
        """Apply a complete Diablo IV biome template with one undo checkpoint."""
        key = str(biome_key or self.cmb_diablo4_biome.currentData() or "vanilla_2002").strip().lower()
        spec = DIABLO4_BIOME_TEMPLATES.get(key)
        if spec is None:
            return False
        before = copy.deepcopy(self._doc)
        self._push_undo()
        if not self._undo_stack or self._undo_stack[-1] != before:
            return False

        macro = self._doc.setdefault("macro", {})
        atmosphere = self._doc.setdefault("atmosphere", {})
        rules = self._doc.setdefault("rules", {})
        self._doc["theme"] = str(spec["theme"])
        self._doc["diablo4_biome"] = key
        self._doc["diablo4_lookdev"] = copy.deepcopy(spec.get("lookdev", {"preset": key}))
        self._doc.pop("diablo4_biome_index", None)
        self._doc.pop("diablo4_biome_metadata", None)
        self._doc.pop("diablo4_v2_biome", None)
        macro["terrain_style"] = str(spec["terrain_style"])
        macro["relief_amplitude"] = float(spec["relief_amplitude"])
        macro["ambient_forest_density"] = float(spec["forest_density"])
        rules["sync_theme_tileset"] = True
        atmosphere["weather_id"] = str(spec["weather_id"])
        atmosphere["height_fog_density"] = float(spec["fog_density"])

        shadow_defaults = {
            "scosglen_moss": 95.0, "fractured_peaks": 90.0, "hawezar_swamp": 88.0,
            "dark_cathedral": 88.0, "abyss_blood_moon": 92.0, "vanilla_2002": 0.0,
        }
        render_config = copy.deepcopy(self._v060_render_config)
        render_config.update({
            "biome": key,
            "csm_shadow_strength": shadow_defaults.get(key, 72.0),
            "water_reflection": float(spec["water_reflection"]),
            "water_depth_absorption": float(spec["water_absorption"]),
            "volumetric_light": max(0.0, min(100.0, float(spec["fog_density"]) * 100.0)),
            "pbr_strength": float(spec["pbr_strength"]),
            "sun_elevation": 42.0,
            "sun_azimuth": 35.0,
            "height_fog_density": float(spec["fog_density"]),
            "texture_profile": key,
        })
        self._v060_render_config = render_config
        self._doc["render_v060_biome"] = copy.deepcopy(render_config)
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()
        self.lbl_status.setText(f"已应用暗黑4生物群系模板：{spec['label']}")
        self._log("OK", f"[AI terrain designer] Diablo4 biome template applied: {key}")
        return True

    def apply_diablo4_biome(self, biome_key: Optional[str] = None) -> bool:
        return self.apply_diablo4_biome_template(biome_key)

    def apply_diablo4_v2_biome_template(self, biome: Any = None) -> bool:
        """Apply one of the five stable Diablo IV v2.0 terrain brushes."""
        selected = biome if biome is not None else self.cmb_diablo4_v2_biome.currentData()
        try:
            key = _resolve_diablo4_v2_biome_key(selected)
        except (KeyError, TypeError, ValueError):
            return False
        spec = DIABLO4_V2_BIOME_BRUSH_TEMPLATES[key]
        metadata = export_diablo4_biome_metadata(key)
        before = copy.deepcopy(self._doc)
        self._push_undo()
        if not self._undo_stack or self._undo_stack[-1] != before:
            return False

        macro = self._doc.setdefault("macro", {})
        atmosphere = self._doc.setdefault("atmosphere", {})
        rules = self._doc.setdefault("rules", {})
        self._doc["theme"] = str(spec["theme"])
        self._doc["diablo4_biome"] = key
        self._doc["diablo4_biome_index"] = int(metadata["biome_index"])
        self._doc["diablo4_biome_metadata"] = copy.deepcopy(metadata)
        self._doc["diablo4_v2_biome"] = copy.deepcopy(metadata)
        self._doc["diablo4_lookdev"] = copy.deepcopy(spec["lookdev"])
        macro["terrain_style"] = str(spec["terrain_style"])
        macro["relief_amplitude"] = float(spec["relief_amplitude"])
        macro["ambient_forest_density"] = float(spec["forest_density"])
        rules["sync_theme_tileset"] = True
        atmosphere["weather_id"] = str(spec["weather_id"])
        atmosphere["height_fog_density"] = float(spec["fog_density"])

        shadow_defaults = {
            "fractured_peaks": 90.0,
            "scosglen_moss": 95.0,
            "dark_cathedral": 88.0,
            "dry_steppes_scorch": 84.0,
            "dark_sanctum_py0001": 90.0,
        }
        render_config = copy.deepcopy(self._v060_render_config)
        render_config.update({
            "biome": str(spec["theme"]),
            "csm_shadow_strength": shadow_defaults.get(key, 72.0),
            "water_reflection": float(spec["water_reflection"]),
            "water_depth_absorption": float(spec["water_absorption"]),
            "volumetric_light": max(0.0, min(100.0, float(spec["fog_density"]) * 100.0)),
            "pbr_strength": float(spec["pbr_strength"]),
            "sun_elevation": 42.0,
            "sun_azimuth": 35.0,
            "height_fog_density": float(spec["fog_density"]),
            "texture_profile": key,
        })
        self._v060_render_config = render_config
        self._doc["render_v060_biome"] = copy.deepcopy(render_config)
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()
        self.lbl_status.setText(f"已应用 Diablo IV v2.0 地形刷子：{spec['label']}")
        self._log("OK", f"[AI terrain designer] Diablo4 v2.0 biome brush applied: {key}")
        return True

    def apply_diablo4_v2_biome(self, biome: Any = None) -> bool:
        return self.apply_diablo4_v2_biome_template(biome)

    def _on_v060_render_changed(self, config: Dict[str, Any]) -> None:
        if self._rebuilding:
            return
        self._push_undo()
        self._v060_render_config = dict(config)
        self._doc["render_v060_biome"] = copy.deepcopy(self._v060_render_config)
        self._set_dirty(True)

    def _open_v060_render_dialog(self) -> None:
        dialog = BiomeRenderSettingsDialog(self.export_v060_terrain_render_config(), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            config = dialog.export_v060_terrain_render_config()
            self._push_undo()
            self._v060_render_config = dict(config)
            self._doc["render_v060_biome"] = copy.deepcopy(config)
            self.v060_biome_controls.set_config(config)
            self._set_dirty(True)

    def _sync_all_ui(self) -> None:
        self._rebuilding = True
        try:
            idx_t = self.cmb_theme.findData(self._doc.get("theme"))
            if idx_t >= 0:
                self.cmb_theme.setCurrentIndex(idx_t)
            idx_s = self.cmb_sym.findData(self._doc.get("symmetry"))
            if idx_s >= 0:
                self.cmb_sym.setCurrentIndex(idx_s)
            m = self._doc["macro"]
            self.sp_seed.setValue(int(m.get("seed", 2026)))
            idx_st = self.cmb_style.findData(str(m.get("terrain_style") or "classic"))
            if idx_st >= 0:
                self.cmb_style.setCurrentIndex(idx_st)
            self.sp_relief.setValue(float(m.get("relief_amplitude", 65.0)))
            self.sp_forest.setValue(float(m.get("ambient_forest_density", 0.16)))
            self.chk_border.setChecked(bool(m.get("edge_mountain_border", True)))
            r = self._doc["rules"]
            self.chk_ramps.setChecked(bool(r.get("auto_ramps", True)))
            self.chk_clear_roads.setChecked(bool(r.get("keep_roads_clear", True)))
            self.chk_fix_path.setChecked(bool(r.get("auto_fix_pathing", True)))
            self.chk_sync_tileset.setChecked(bool(r.get("sync_theme_tileset", False)))
            self.chk_block_build_roads.setChecked(bool(r.get("block_build_on_roads", False)))
            weather_id = str(self._doc.get("atmosphere", {}).get("weather_id") or "")
            weather_id = {"RLhr": "RAhr", "FDgh": "FDwh"}.get(weather_id, weather_id)
            idx_w = self.cmb_weather.findData(weather_id)
            if idx_w >= 0:
                self.cmb_weather.setCurrentIndex(idx_w)
            render_config = self._doc.get("render_v060_biome", {})
            if isinstance(render_config, dict):
                self._v060_render_config = copy.deepcopy(render_config)
                self.v060_biome_controls.set_config(self._v060_render_config)
            biome_key = str(self._doc.get("diablo4_biome", "vanilla_2002"))
            idx_d4 = self.cmb_diablo4_biome.findData(biome_key)
            if idx_d4 >= 0:
                self.cmb_diablo4_biome.setCurrentIndex(idx_d4)
            v2_meta = self._doc.get("diablo4_v2_biome", self._doc.get("diablo4_biome_metadata", {}))
            v2_key = v2_meta.get("biome_key") if isinstance(v2_meta, dict) else ""
            if not v2_key and biome_key in DIABLO4_V2_BIOME_BRUSH_TEMPLATES:
                v2_key = biome_key
            idx_v2 = self.cmb_diablo4_v2_biome.findData(v2_key)
            if idx_v2 >= 0:
                self.cmb_diablo4_v2_biome.setCurrentIndex(idx_v2)
            self._rebuild_outline()
            self._rebuild_inspector()
        finally:
            self._rebuilding = False

    def _rebuild_outline(self) -> None:
        self.outline_tree.clear()
        g_z = QTreeWidgetItem([f"🗺 语义分区 ({len(self._doc['zones'])})"])
        g_c = QTreeWidgetItem([f"🛤 通道与河道 ({len(self._doc['corridors'])})"])
        g_l = QTreeWidgetItem([f"📍 关键地标 ({len(self._doc['landmarks'])})"])
        for grp in (g_z, g_c, g_l):
            grp.setFlags(grp.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.outline_tree.addTopLevelItem(grp)
            grp.setExpanded(True)
        for z in self._doc["zones"]:
            lk = "🔒 " if z.get("locked") else ""
            it = QTreeWidgetItem([f"{lk}{z['name']}  [{ZONE_ROLE_META.get(z['role'], {}).get('label', z['role'])}]"])
            it.setData(0, Qt.ItemDataRole.UserRole, ("zone", z["id"]))
            g_z.addChild(it)
        for c in self._doc["corridors"]:
            lk = "🔒 " if c.get("locked") else ""
            it = QTreeWidgetItem([f"{lk}{c['name']}  [{c['kind']}]"])
            it.setData(0, Qt.ItemDataRole.UserRole, ("corridor", c["id"]))
            g_c.addChild(it)
        for lm in self._doc["landmarks"]:
            lk = "🔒 " if lm.get("locked") else ""
            it = QTreeWidgetItem([f"{lk}{lm['name']}  [{lm['kind']}]"])
            it.setData(0, Qt.ItemDataRole.UserRole, ("landmark", lm["id"]))
            g_l.addChild(it)

    def _on_outline_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not payload:
            return
        self._selected_kind, self._selected_id = payload
        self._rebuild_inspector()
        self._rebuild_canvas()

    def _clear_inspector(self) -> None:
        while self.insp_layout.count() > 0:
            it = self.insp_layout.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_inspector(self) -> None:
        self._clear_inspector()
        if not self._selected_id:
            lbl = QLabel("在画布或左侧大纲选中任意分区 / 通道 / 地标\n即可编辑其语义角色、高地阶梯、预设群落与连通规则。\n\n提示：直接拖动画布中的彩色区域，即可实时重新编译魔兽地形！")
            lbl.setWordWrap(True)
            lbl.setObjectName("Muted")
            self.insp_layout.addWidget(lbl)
            self.insp_layout.addStretch(1)
            return

        form = QFormLayout()
        form.setSpacing(6)

        if self._selected_kind == "zone":
            z = next((x for x in self._doc["zones"] if x["id"] == self._selected_id), None)
            if z is None:
                return

            def _upd(k: str, v: Any) -> None:
                self._push_undo()
                z[k] = v
                if k == "role":
                    z["color"] = ZONE_ROLE_META.get(v, {}).get("color", z["color"])
                self._set_dirty(True)
                self._rebuild_outline()
                self._schedule_recompile()

            ed_name = QLineEdit(z["name"])
            ed_name.editingFinished.connect(lambda: _upd("name", ed_name.text().strip() or z["id"]))
            form.addRow("名称", ed_name)

            cb_role = QComboBox()
            for rk, rm in ZONE_ROLE_META.items():
                cb_role.addItem(rm["label"], rk)
            cb_role.setCurrentIndex(max(0, cb_role.findData(z["role"])))
            cb_role.currentIndexChanged.connect(lambda _: _upd("role", str(cb_role.currentData())))
            form.addRow("语义角色", cb_role)

            cb_shape = QComboBox()
            cb_shape.addItem("圆形 (circle)", "circle")
            cb_shape.addItem("矩形 (rect)", "rect")
            cb_shape.addItem("多边形 (polygon)", "polygon")
            cb_shape.setCurrentIndex(max(0, cb_shape.findData(z["shape"])))

            def _on_shape_changed(_idx: int) -> None:
                ns = str(cb_shape.currentData())
                if ns == "polygon" and len(z.get("points") or []) < 3:
                    cx, cy, r0 = float(z["x"]), float(z["y"]), float(z["radius"])
                    z["points"] = [
                        [round(max(0.03, min(0.97, cx - r0)), 4), round(max(0.03, min(0.97, cy - r0 * 0.7)), 4)],
                        [round(max(0.03, min(0.97, cx + r0)), 4), round(max(0.03, min(0.97, cy - r0 * 0.7)), 4)],
                        [round(max(0.03, min(0.97, cx + r0 * 0.6)), 4), round(max(0.03, min(0.97, cy + r0)), 4)],
                        [round(max(0.03, min(0.97, cx - r0 * 0.6)), 4), round(max(0.03, min(0.97, cy + r0)), 4)],
                    ]
                _upd("shape", ns)
                self._rebuild_inspector()

            cb_shape.currentIndexChanged.connect(_on_shape_changed)
            form.addRow("形状", cb_shape)

            sp_elev = QSpinBox()
            sp_elev.setRange(-1, 3)
            sp_elev.setValue(int(z["elevation"]))
            sp_elev.valueChanged.connect(lambda v: _upd("elevation", int(v)))
            form.addRow("悬崖高差层", sp_elev)

            sp_hoff = QDoubleSpinBox()
            sp_hoff.setRange(-180.0, 280.0)
            sp_hoff.setSingleStep(15.0)
            sp_hoff.setDecimals(1)
            sp_hoff.setValue(float(z.get("height_offset", 0.0)))
            sp_hoff.valueChanged.connect(lambda v: _upd("height_offset", round(float(v), 1)))
            form.addRow("平滑丘陵偏置", sp_hoff)

            cb_bovr = QComboBox()
            cb_bovr.addItem("（继承全局生态主题）", "")
            for bk, bm in BIOME_THEMES.items():
                cb_bovr.addItem(bm["name"], bk)
            cb_bovr.setCurrentIndex(max(0, cb_bovr.findData(str(z.get("biome_override") or ""))))
            cb_bovr.currentIndexChanged.connect(lambda _: _upd("biome_override", str(cb_bovr.currentData() or "")))
            form.addRow("子生态覆写", cb_bovr)

            if z["shape"] == "circle":
                sp_r = QDoubleSpinBox()
                sp_r.setRange(0.03, 0.45)
                sp_r.setSingleStep(0.02)
                sp_r.setDecimals(2)
                sp_r.setValue(float(z["radius"]))
                sp_r.valueChanged.connect(lambda v: _upd("radius", round(float(v), 4)))
                form.addRow("半径(0~1)", sp_r)
            else:
                sp_w = QDoubleSpinBox()
                sp_w.setRange(0.05, 0.9)
                sp_w.setSingleStep(0.03)
                sp_w.setValue(float(z["w"]))
                sp_w.valueChanged.connect(lambda v: _upd("w", round(float(v), 4)))
                sp_h = QDoubleSpinBox()
                sp_h.setRange(0.05, 0.9)
                sp_h.setSingleStep(0.03)
                sp_h.setValue(float(z["h"]))
                sp_h.valueChanged.connect(lambda v: _upd("h", round(float(v), 4)))
                form.addRow("宽(0~1)", sp_w)
                form.addRow("高(0~1)", sp_h)

            cb_pre = QComboBox()
            for pk, pl in PRESET_LABELS.items():
                cb_pre.addItem(pl, pk)
            cb_pre.setCurrentIndex(max(0, cb_pre.findData(z["preset"])))
            cb_pre.currentIndexChanged.connect(lambda _: _upd("preset", str(cb_pre.currentData())))
            form.addRow("场景预设", cb_pre)

            sp_dens = QDoubleSpinBox()
            sp_dens.setRange(0.0, 1.0)
            sp_dens.setSingleStep(0.05)
            sp_dens.setDecimals(2)
            sp_dens.setValue(float(z["doodad_density"]))
            sp_dens.valueChanged.connect(lambda v: _upd("doodad_density", round(float(v), 3)))
            form.addRow("植被密度", sp_dens)

            chk_reg = QCheckBox("自动生成 war3map.w3r 触发区域")
            chk_reg.setChecked(bool(z.get("create_region", True)))
            chk_reg.stateChanged.connect(lambda st: _upd("create_region", st == Qt.CheckState.Checked.value))
            form.addRow("", chk_reg)

            chk_sym = QCheckBox("参与全局对称镜像")
            chk_sym.setChecked(bool(z.get("symmetric", True)))
            chk_sym.stateChanged.connect(lambda st: _upd("symmetric", st == Qt.CheckState.Checked.value))
            form.addRow("", chk_sym)

            chk_lock = QCheckBox("🔒 锁定分区（防画布误拖/误删）")
            chk_lock.setChecked(bool(z.get("locked", False)))
            chk_lock.stateChanged.connect(lambda st: (_upd("locked", st == Qt.CheckState.Checked.value), self._rebuild_canvas()))
            form.addRow("", chk_lock)

            # 分区单位编队可视化管理器 (zone.units)
            sep_u = QFrame()
            sep_u.setFrameShape(QFrame.Shape.HLine)
            form.addRow(sep_u)
            lbl_u = QLabel(f"⚔ 分区单位编队 ({len(z.get('units') or [])} 组)")
            lbl_u.setStyleSheet("font-weight: 700; color: #38BDF8;")
            form.addRow(lbl_u)

            z_units = z.setdefault("units", [])
            for ui_idx, uspec in enumerate(list(z_units)):
                u_row = QHBoxLayout()
                own_lbl = "中立敌对" if int(uspec.get("owner", 12)) == 12 else ("中立被动" if int(uspec.get("owner", 12)) == 15 else f"P{int(uspec.get('owner', 0)) + 1}")
                u_txt = QLabel(f"{uspec.get('type_id')} ×{uspec.get('count', 1)} [{uspec.get('formation', 'ring')}] · {own_lbl}")
                u_txt.setStyleSheet("font-size: 11px;")
                btn_rm_u = QPushButton("×")
                btn_rm_u.setFixedWidth(24)

                def _rm_u(_=False, idx_rm=ui_idx) -> None:
                    self._push_undo()
                    if 0 <= idx_rm < len(z["units"]):
                        z["units"].pop(idx_rm)
                    self._set_dirty(True)
                    self._rebuild_inspector()
                    self._schedule_recompile()

                btn_rm_u.clicked.connect(_rm_u)
                u_row.addWidget(u_txt, 1)
                u_row.addWidget(btn_rm_u)
                form.addRow("", u_row)

            cb_utype = QComboBox()
            cb_utype.setEditable(True)
            for utid, ulbl in (
                ("hfoo", "hfoo · 人类步兵"),
                ("Hpal", "Hpal · 圣骑士英雄"),
                ("hkni", "hkni · 人类骑士"),
                ("ogru", "ogru · 兽族步兵"),
                ("ngnv", "ngnv · 豺狼人野怪"),
                ("nmgw", "nmgw · 岩石魔像"),
                ("nadr", "nadr · 成年红龙 Boss"),
                ("uabo", "uabo · 亡灵憎恶"),
            ):
                cb_utype.addItem(ulbl, utid)
            form.addRow("刷兵单位", cb_utype)

            add_u_row = QHBoxLayout()
            sp_ucnt = QSpinBox()
            sp_ucnt.setRange(1, 24)
            sp_ucnt.setValue(3)
            cb_uown = QComboBox()
            cb_uown.addItem("中立敌对(12)", 12)
            cb_uown.addItem("玩家1(0)", 0)
            cb_uown.addItem("玩家2(1)", 1)
            cb_uown.addItem("中立被动(15)", 15)
            cb_ufmt = QComboBox()
            for fk, fl in (("ring", "环形"), ("grid", "方阵"), ("line", "纵列"), ("cluster", "簇群")):
                cb_ufmt.addItem(fl, fk)
            add_u_row.addWidget(sp_ucnt)
            add_u_row.addWidget(cb_uown)
            add_u_row.addWidget(cb_ufmt)
            form.addRow("数量/阵型", add_u_row)

            btn_add_u = QPushButton("+ 添加编队到本分区")

            def _do_add_u() -> None:
                raw_t = str(cb_utype.currentData() or cb_utype.currentText()).split("·")[0].strip()[:4]
                if not raw_t:
                    return
                self._push_undo()
                z.setdefault("units", []).append({
                    "type_id": raw_t,
                    "owner": int(cb_uown.currentData() if cb_uown.currentData() is not None else 12),
                    "count": int(sp_ucnt.value()),
                    "formation": str(cb_ufmt.currentData() or "ring"),
                    "radius": 180.0,
                    "angle_deg": 270.0,
                    "name": z["name"],
                })
                self._set_dirty(True)
                self._rebuild_inspector()
                self._schedule_recompile()

            btn_add_u.clicked.connect(_do_add_u)
            form.addRow("", btn_add_u)

        elif self._selected_kind == "corridor":
            c = next((x for x in self._doc["corridors"] if x["id"] == self._selected_id), None)
            if c is None:
                return

            def _updc(k: str, v: Any) -> None:
                self._push_undo()
                c[k] = v
                self._set_dirty(True)
                self._rebuild_outline()
                self._schedule_recompile()

            ed_name = QLineEdit(c["name"])
            ed_name.editingFinished.connect(lambda: _updc("name", ed_name.text().strip() or c["id"]))
            form.addRow("名称", ed_name)

            cb_kind = QComboBox()
            for kk, km in CORRIDOR_KIND_META.items():
                cb_kind.addItem(km["label"], kk)
            cb_kind.setCurrentIndex(max(0, cb_kind.findData(c["kind"])))
            cb_kind.currentIndexChanged.connect(lambda _: _updc("kind", str(cb_kind.currentData())))
            form.addRow("通道类型", cb_kind)

            for lbl_z, fld in (("起点分区", "from_zone"), ("终点分区", "to_zone")):
                cbz = QComboBox()
                cbz.addItem("（自由路径点 waypoints）", "")
                for z in self._doc["zones"]:
                    cbz.addItem(f"{z['name']} ({z['id']})", z["id"])
                cbz.setCurrentIndex(max(0, cbz.findData(c.get(fld, ""))))
                cbz.currentIndexChanged.connect(lambda _i, box=cbz, f=fld: _updc(f, str(box.currentData() or "")))
                form.addRow(lbl_z, cbz)

            sp_w = QDoubleSpinBox()
            sp_w.setRange(1.5, 14.0)
            sp_w.setSingleStep(0.5)
            sp_w.setValue(float(c["width_tiles"]))
            sp_w.valueChanged.connect(lambda v: _updc("width_tiles", round(float(v), 2)))
            form.addRow("宽度(格)", sp_w)

            sp_m = QDoubleSpinBox()
            sp_m.setRange(0.0, 0.18)
            sp_m.setSingleStep(0.01)
            sp_m.setDecimals(2)
            sp_m.setValue(float(c["meander"]))
            sp_m.valueChanged.connect(lambda v: _updc("meander", round(float(v), 3)))
            form.addRow("自然蜿蜒度", sp_m)

            cb_lin = QComboBox()
            for lk, ll in LINING_OPTIONS.items():
                cb_lin.addItem(ll, lk)
            cb_lin.setCurrentIndex(max(0, cb_lin.findData(c["lining"])))
            cb_lin.currentIndexChanged.connect(lambda _: _updc("lining", str(cb_lin.currentData())))
            form.addRow("沿途布景", cb_lin)

            btn_add_wp = QPushButton("+ 插入可拖拽途经点")

            def _add_wp() -> None:
                self._push_undo()
                wps = list(c.get("waypoints") or [])
                if wps:
                    lx, ly = float(wps[-1][0]), float(wps[-1][1])
                    wps.append([round(min(0.95, lx + 0.08), 4), round(min(0.95, ly + 0.06), 4)])
                else:
                    wps.append([0.5, 0.5])
                c["waypoints"] = wps
                self._set_dirty(True)
                self._schedule_recompile()

            btn_add_wp.clicked.connect(_add_wp)
            form.addRow("途经点", btn_add_wp)

            # 实时显示通道魔兽世界距离与英雄行军时长估算（按 300 移速）
            if self._last_compiled is not None:
                from ..ai_terrain.compiler import _build_corridor_polyline
                w3e_r = self._last_compiled.w3e
                zm_r = {zz["id"]: zz for zz in self._last_compiled.expanded_zones}
                poly_r = _build_corridor_polyline(w3e_r, c, zm_r, int(self._doc["macro"].get("seed", 2026)))
                if len(poly_r) >= 2:
                    g_len = sum(((poly_r[i][0] - poly_r[i - 1][0]) ** 2 + (poly_r[i][1] - poly_r[i - 1][1]) ** 2) ** 0.5 for i in range(1, len(poly_r)))
                    w_dist = g_len * 128.0
                    lbl_dist = QLabel(f"≈ {int(round(w_dist))} 码（300 移速约 {w_dist / 300.0:.1f} 秒）")
                    lbl_dist.setObjectName("Muted")
                    form.addRow("行军测距", lbl_dist)

            chk_lock_c = QCheckBox("🔒 锁定通道（防误删）")
            chk_lock_c.setChecked(bool(c.get("locked", False)))
            chk_lock_c.stateChanged.connect(lambda st: _updc("locked", st == Qt.CheckState.Checked.value))
            form.addRow("", chk_lock_c)

        elif self._selected_kind == "landmark":
            lm = next((x for x in self._doc["landmarks"] if x["id"] == self._selected_id), None)
            if lm is None:
                return

            def _updl(k: str, v: Any) -> None:
                self._push_undo()
                lm[k] = v
                self._set_dirty(True)
                self._rebuild_outline()
                self._schedule_recompile()

            ed_name = QLineEdit(lm["name"])
            ed_name.editingFinished.connect(lambda: _updl("name", ed_name.text().strip() or lm["id"]))
            form.addRow("名称", ed_name)

            cb_k = QComboBox()
            cb_k.addItem("玩家出生点 (spawn_point)", "spawn_point")
            cb_k.addItem("场景预设群落 (preset)", "preset")
            cb_k.addItem("单位组 (unit_group)", "unit_group")
            cb_k.setCurrentIndex(max(0, cb_k.findData(lm["kind"])))
            cb_k.currentIndexChanged.connect(lambda _: (_updl("kind", str(cb_k.currentData())), self._rebuild_inspector()))
            form.addRow("类型", cb_k)

            if lm["kind"] == "preset":
                cb_p = QComboBox()
                for pk, pl in PRESET_LABELS.items():
                    if pk != "none":
                        cb_p.addItem(pl, pk)
                cb_p.setCurrentIndex(max(0, cb_p.findData(lm["preset"])))
                cb_p.currentIndexChanged.connect(lambda _: _updl("preset", str(cb_p.currentData())))
                form.addRow("预设群落", cb_p)
            else:
                ed_tid = QLineEdit(str(lm.get("type_id") or "sloc"))
                ed_tid.editingFinished.connect(lambda: _updl("type_id", ed_tid.text().strip()[:4] or "sloc"))
                form.addRow("单位四字码", ed_tid)
                sp_own = QSpinBox()
                sp_own.setRange(0, 15)
                sp_own.setValue(int(lm.get("owner", 0)))
                sp_own.valueChanged.connect(lambda v: _updl("owner", int(v)))
                form.addRow("所属玩家(0=P1)", sp_own)

        box = QWidget()
        box.setLayout(form)
        self.insp_layout.addWidget(box)
        self.insp_layout.addStretch(1)

    def _refresh_qa_panel(self, compiled: CompiledTerrainResult) -> None:
        rep = compiled.report
        col = "#34D399" if rep.score >= 85 else ("#FBBF24" if rep.score >= 65 else "#F87171")
        self.lbl_qa_grade.setText(f"{rep.grade} 级 · {rep.score} / 100")
        self.lbl_qa_grade.setStyleSheet(f"font-size: 22px; font-weight: 800; color: {col};")
        self.lbl_score_pill.setText(f"质检: {rep.grade} ({rep.score}分)")
        self.lbl_score_pill.setStyleSheet(
            f"padding: 3px 10px; border-radius: 10px; background: rgba(15,23,42,0.7); color: {col}; border: 1px solid {col}; font-weight: 700;"
        )
        for k, (bar, _mx) in self._qa_bars.items():
            bar.setValue(int(rep.subscores.get(k, 0)))

        st = rep.stats
        sym_tag = f" · 对称均衡 {st.get('symmetry_balance_pct', 100.0):.0f}%" if self._doc.get("symmetry", "none") != "none" else ""
        self.lbl_qa_stats.setText(
            f"尺寸 {st.get('grid')} · 耗时 {st.get('compile_ms', 0)}ms · 可通行 {int(float(st.get('walkable_ratio', 0.0)) * 100)}% · "
            f"可建造 {int(float(st.get('buildable_ratio', 0.0)) * 100)}%{sym_tag} · "
            f"分区 {st.get('zones')} · 通道 {st.get('corridors')} · 装饰物 {st.get('doodads')} · "
            f"单位 {st.get('units')} · 区域 {st.get('regions')} · 合法坡道 {st.get('ramp_cells')} · "
            f"连通 {st.get('connected_pairs')}/{st.get('total_pairs')}"
        )

        self.qa_issues_list.clear()
        if not rep.issues:
            self.qa_issues_list.addItem(QListWidgetItem("✅ 零缺陷！连通性、道路净空与地貌层次均达到发布标准。"))
        else:
            for iss in rep.issues:
                ic = "❌" if iss.level == "error" else ("⚠" if iss.level == "warning" else "ℹ")
                it = QListWidgetItem(f"{ic} {iss.message}")
                it.setData(Qt.ItemDataRole.UserRole, iss.target_id)
                self.qa_issues_list.addItem(it)

    def _on_issue_clicked(self, item: QListWidgetItem) -> None:
        tid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if tid and any(z["id"] == tid for z in self._doc.get("zones", [])):
            self._selected_kind, self._selected_id = "zone", tid
            self._rebuild_inspector()
            self._rebuild_canvas()

    def auto_optimize_design(self) -> None:
        """调用智能连通修复引擎：自动补全断联道路/浅滩、开启铺坡与清障、补齐出生点与高差层次。"""
        self._push_undo()
        base_w3e, _d, _u, _r = self._get_base_map_context()
        fixed, before_rep, after_rep, actions = auto_optimize_terrain_design(self._doc, base_w3e=base_w3e)
        self._doc = fixed
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()
        act_str = "；".join(actions[:3]) if actions else "当前方案已达最佳状态"
        self.lbl_status.setText(f"🛠 智能修复完成：{before_rep.score}→{after_rep.score}分（{act_str}）")
        self._log("OK", f"[AI地形设计器] 智能修复：{before_rep.score}({before_rep.grade}) → {after_rep.score}({after_rep.grade}) | {act_str}")

    def _sync_json_editor(self) -> None:
        if not self.json_edit.hasFocus():
            self.json_edit.setPlainText(json.dumps(self._doc, ensure_ascii=False, indent=2))

    def apply_json_editor(self) -> bool:
        try:
            raw = json.loads(self.json_edit.toPlainText())
            norm = normalize_terrain_design(raw)
            if isinstance(raw, dict):
                for key in ("diablo4_biome", "diablo4_biome_index", "diablo4_lookdev", "diablo4_biome_metadata", "diablo4_v2_biome", "render_v060_biome"):
                    if key in raw:
                        norm[key] = copy.deepcopy(raw[key])
        except Exception as exc:
            QMessageBox.warning(self, "JSON 语法错误", f"解析声明式地形 JSON 失败：\n{exc}")
            return False
        self._push_undo()
        self._doc = norm
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()
        self.lbl_status.setText("已应用 JSON 修改并重新编译预览")
        return True

    # ── A/B 方案对比视图 ──────────────────────────────────────────────────────

    def _refresh_ab_compare(self) -> None:
        if self._last_compiled is not None:
            im_a = render_design_preview_image(self._last_compiled, mode=self._preview_mode, size=340, draw_overlays=True)
            self.lbl_ab_a_img.setPixmap(_pil_to_qpixmap(im_a))
            ra = self._last_compiled.report
            self.lbl_ab_a_info.setText(
                f"方案 A：{self._doc.get('name')} | 评分 {ra.score} ({ra.grade}) | "
                f"装饰物 {ra.stats.get('doodads')} | 坡道 {ra.stats.get('ramp_cells')} | "
                f"连通 {ra.stats.get('connected_pairs')}/{ra.stats.get('total_pairs')}"
            )

        b_path_str = str(self.cmb_compare.currentData() or "")
        doc_b: Optional[Dict[str, Any]] = None
        if b_path_str and Path(b_path_str).is_file():
            try:
                doc_b = load_terrain_design_file(Path(b_path_str))
            except Exception:
                doc_b = None
        elif self._compare_doc is not None:
            doc_b = self._compare_doc

        if doc_b is None:
            self._compare_compiled = None
            return
        self._compare_doc = doc_b
        base_w3e, ex_d, ex_u, ex_r = self._get_base_map_context()
        comp_b = compile_terrain_design(doc_b, base_w3e=base_w3e, existing_doodads=ex_d, existing_units=ex_u, existing_regions=ex_r)
        self._compare_compiled = comp_b
        im_b = (
            render_ab_diff_image(self._last_compiled, comp_b, size=340)
            if (self._last_compiled is not None and self.chk_ab_diff.isChecked())
            else render_design_preview_image(comp_b, mode=self._preview_mode, size=340, draw_overlays=True)
        )
        self.lbl_ab_b_img.setPixmap(_pil_to_qpixmap(im_b))
        rb = comp_b.report
        self.lbl_ab_b_info.setText(
            f"方案 B：{doc_b.get('name')} | 评分 {rb.score} ({rb.grade}) | "
            f"装饰物 {rb.stats.get('doodads')} | 坡道 {rb.stats.get('ramp_cells')} | "
            f"连通 {rb.stats.get('connected_pairs')}/{rb.stats.get('total_pairs')}"
        )
        if self._last_compiled is not None:
            diff = compare_compiled_results(self._last_compiled, comp_b)
            sem_diff = diff_terrain_designs(self._doc, doc_b)
            self.lbl_ab_delta.setText(
                f"📊 A → B 指标：Δ评分 {diff['delta_score']:+d} · Δ装饰物 {diff['delta_doodads']:+d} · "
                f"Δ坡道 {diff['delta_ramps']:+d} · Δ可通行 {diff['delta_walkable_pct']:+.1f}% · 网格变更 {diff['changed_cells_pct']:.1f}%\n"
                f"🧩 语义变更：{sem_diff['summary']}"
            )

    def _adopt_compare_b(self) -> None:
        if self._compare_doc is None:
            return
        self._push_undo()
        self._doc = copy.deepcopy(self._compare_doc)
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()
        self.center_tabs.setCurrentIndex(0)
        self.lbl_status.setText("已采用方案 B 作为当前编辑方案")

    def refresh_variant_gallery(self) -> List[CompiledTerrainResult]:
        """生成 4 套候选地形变体并渲染至 2×2 选优卡片。"""
        base_w3e, ex_d, ex_u, ex_r = self._get_base_map_context()
        variants = generate_design_variants(
            self._doc,
            count=4,
            vary_style=self.chk_var_style.isChecked(),
            vary_theme=self.chk_var_theme.isChecked(),
            base_w3e=base_w3e,
            existing_doodads=ex_d,
            existing_units=ex_u,
            existing_regions=ex_r,
        )
        self._variant_results = variants
        for i, (img_l, info_l, btn_use) in enumerate(self._variant_cards):
            if i < len(variants):
                v = variants[i]
                im = render_design_preview_image(v, mode=self._preview_mode, size=240, draw_overlays=True)
                img_l.setPixmap(_pil_to_qpixmap(im))
                st = v.report.stats
                tname = BIOME_THEMES.get(v.doc["theme"], {}).get("name", v.doc["theme"]).split("(")[0].strip()
                info_l.setText(
                    f"#{i + 1} · {v.report.grade} {v.report.score}分 · {st.get('terrain_style')} · {tname} · "
                    f"种子 {v.doc['macro']['seed']} · 装饰物 {st.get('doodads')} · 坡道 {st.get('ramp_cells')}"
                )
                btn_use.setEnabled(True)
            else:
                btn_use.setEnabled(False)
        self.lbl_status.setText(f"🧪 已生成 {len(variants)} 套候选变体（按质检评分排序）")
        return variants

    def adopt_variant(self, idx: int) -> bool:
        if not (0 <= idx < len(self._variant_results)):
            return False
        chosen = self._variant_results[idx]
        self._push_undo()
        doc_c = copy.deepcopy(chosen.doc)
        doc_c["name"] = self._doc.get("name", doc_c["name"])
        doc_c["id"] = self._doc.get("id", doc_c["id"])
        self._doc = doc_c
        self._set_dirty(True)
        self._sync_all_ui()
        self.recompile_preview()
        self.center_tabs.setCurrentIndex(0)
        self.lbl_status.setText(f"✔ 已采用候选变体 #{idx + 1}（{chosen.report.grade} {chosen.report.score}分）")
        return True

    # ── 人类审批写入地图 & 一键回滚 & 复制 AI 提示词 ──────────────────────────

    def _refresh_rollback_btn(self) -> None:
        cfg = self._get_cfg()
        lni = Path(cfg.map_lni_dir) if (cfg and cfg.map_lni_dir) else None
        snaps = list_rollback_snapshots(lni)
        self.btn_rollback.setEnabled(bool(snaps))
        self.btn_rollback.setText(f"↩ 回滚 ({len(snaps)})" if snaps else "↩ 回滚")

    def export_inspection_pack_ui(self, out_dir: Optional[Path] = None) -> Optional[Dict[str, str]]:
        """一键导出三视角战略图 + 质检 JSON 报告包。"""
        compiled = self._last_compiled or self.recompile_preview()
        target = out_dir
        if target is None:
            default_dir = (self._designs_dir / "_inspect" / sanitize_design_id(self._doc.get("id", "plan"))) if self._designs_dir else Path.cwd() / "ai_terrain_inspect"
            picked = QFileDialog.getExistingDirectory(self, "选择质检包导出目录", str(default_dir.parent))
            if not picked:
                return None
            target = Path(picked) / sanitize_design_id(self._doc.get("id", "plan"))
        res = export_inspection_package(compiled, target, size=768)
        self.lbl_status.setText(f"📸 已导出 4 视角质检包 → {target.name}")
        self._log("OK", f"[AI地形设计器] 已导出多视角质检包：{target}")
        return res

    def export_logic_scaffold_ui(self, out_py: Optional[Path] = None) -> Optional[Path]:
        """一键导出可供 src/trigger/ 直接 import 的魔兽3 关卡逻辑坐标脚手架 .py。"""
        compiled = self._last_compiled or self.recompile_preview()
        did = sanitize_design_id(self._doc.get("id", "plan"))
        target = out_py
        if target is None:
            cfg = self._get_cfg()
            if cfg and cfg.project_path:
                target = Path(cfg.project_path) / "src" / "trigger" / f"terrain_layout_{did}.py"
            else:
                picked, _ = QFileDialog.getSaveFileName(self, "导出 War3Py 关卡逻辑坐标模块", f"terrain_layout_{did}.py", "Python (*.py)")
                if not picked:
                    return None
                target = Path(picked)
        export_level_logic_scaffold(compiled, target)
        self.lbl_status.setText(f"🐍 已导出关卡坐标脚手架 → {target.name}")
        self._log("OK", f"[AI地形设计器] 已导出 War3Py 关卡坐标脚手架：{target}")
        return target

    def approve_and_apply_to_map(self, *, silent: bool = False) -> bool:
        cfg = self._get_cfg()
        if cfg is None or not cfg.map_lni_dir or not Path(cfg.map_lni_dir).is_dir():
            if not silent:
                QMessageBox.information(
                    self,
                    "未找到地图 Lni 目录",
                    "请先在「项目工作台」选择地图并确保已解包 Lni 目录（dist/maps/<地图名>/）。",
                )
            return False
        compiled = self.recompile_preview()
        lni_dir = Path(cfg.map_lni_dir)
        proj_root = Path(cfg.project_path) if cfg.project_path else None
        apply_compiled_to_map_dir(compiled, lni_dir, project_root=proj_root, backup_for_rollback=True)
        self._refresh_rollback_btn()
        if self._on_applied_to_map is not None:
            try:
                self._on_applied_to_map()
            except Exception:
                pass
        msg = f"✅ 已审批写入地图 ({compiled.report.grade} 级 {compiled.report.score} 分，已存回滚快照)"
        self.lbl_status.setText(msg)
        self._log("OK", f"[AI地形设计器] {msg}")
        return True

    def rollback_last_apply(self, *, silent: bool = False, snapshot_id: str = "") -> bool:
        cfg = self._get_cfg()
        if cfg is None or not cfg.map_lni_dir:
            return False
        lni_dir = Path(cfg.map_lni_dir)
        proj_root = Path(cfg.project_path) if cfg.project_path else None
        chosen_id = snapshot_id
        if not chosen_id and not silent:
            snaps = list_rollback_snapshots(lni_dir)
            if len(snaps) > 1:
                from PySide6.QtWidgets import QInputDialog
                labels = [
                    f"{s['timestamp']}  |  {s['design_name'] or s['snapshot_id']}  ({s['grade']} {s['score']}分)"
                    for s in snaps
                ]
                item, ok_pick = QInputDialog.getItem(self, "选择要恢复的历史地形快照", "可用快照（按时间倒序）：", labels, 0, False)
                if not ok_pick:
                    return False
                chosen_id = snaps[labels.index(item)]["snapshot_id"]
        ok, msg = rollback_map_snapshot(lni_dir, snapshot_id=chosen_id, project_root=proj_root)
        self._refresh_rollback_btn()
        if ok and self._on_applied_to_map is not None:
            try:
                self._on_applied_to_map()
            except Exception:
                pass
        self.lbl_status.setText(msg)
        self._log("OK" if ok else "WARN", f"[AI地形设计器] {msg}")
        if not ok and not silent:
            QMessageBox.information(self, "无法回滚", msg)
        return ok

    def push_preview_to_3d(self) -> bool:
        """无损将当前编译预览热推到 3D GPU 地形视口（支持 Ctrl+Z 撤回）。"""
        if self._on_push_preview_3d is None:
            return False
        compiled = self._last_compiled or self.recompile_preview()
        ok = bool(self._on_push_preview_3d(compiled))
        if ok:
            self._push_diablo4_render_contract_to_viewport()
            self.lbl_status.setText("🚀 已热推至 3D 视口预览（不改盘，Ctrl+Z 可撤回）")
        return ok

    def _push_diablo4_render_contract_to_viewport(self) -> None:
        """Best-effort bridge for hosts that expose a TerrainGLWidget instance."""
        callback = self._on_push_preview_3d
        owner = getattr(callback, "__self__", None)
        candidates = [owner]
        pages = getattr(owner, "_pages", None)
        if isinstance(pages, dict):
            candidates.extend([pages.get("terrain"), pages.get("terrain_page")])
        candidates.extend([getattr(owner, "terrain_page", None), getattr(owner, "gl_view", None)])
        for candidate in candidates:
            view = getattr(candidate, "gl_view", candidate)
            if view is None or not hasattr(view, "apply_diablo4_lookdev_preview"):
                continue
            look = self._doc.get("diablo4_lookdev")
            if not isinstance(look, dict):
                look = {"preset": self._doc.get("diablo4_biome", "vanilla_2002")}
            render = self._doc.get("render_v060_biome", {})
            if isinstance(render, dict):
                look = dict(look)
                look.update({
                    "hardware_tier": render.get("hardware_tier", look.get("hardware_tier", 2)),
                    "sun_azimuth": render.get("sun_azimuth", 35.0),
                    "sun_elevation": render.get("sun_elevation", 42.0),
                })
            try:
                view.apply_diablo4_lookdev_preview(look)
                weather = str(self._doc.get("atmosphere", {}).get("weather_id") or "none")
                weather = {"RLhr": "RAhr", "FDgh": "FDwh"}.get(weather, weather)
                if hasattr(view, "set_weather"):
                    view.set_weather(weather)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
            return

    def copy_ai_prompt(self) -> str:
        gw = self._last_compiled.w3e.grid_w if self._last_compiled else 65
        gh = self._last_compiled.w3e.grid_h if self._last_compiled else 65
        prompt = build_ai_design_prompt(self._doc, target_file=self._current_file, map_grid=(gw, gh))
        QApplication.clipboard().setText(prompt)
        self.lbl_status.setText("🤖 已复制完整 AI 地形设计提示词与 JSON 协议到剪贴板")
        return prompt
