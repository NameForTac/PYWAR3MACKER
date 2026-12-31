"""Qt6 原生地形与单位编辑器页面（搭载 GPU OpenGL 3D 视口 + 全部 WE 工具 + 600ms 实时自动同步）。"""

from __future__ import annotations

import copy
import json
import math
import os
import random
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QFileSystemWatcher, QSignalBlocker, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QColor, QIcon, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QSlider,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..config import StudioConfig
from ..terrain_editor.grass_patch_store import (
    GrassPatchStore, KIND_DEFAULT_COLORS, PRESETS, VEG_KINDS, brush_radius,
)
from ..object_editor.store import load_base_templates, load_map_objects, unquote_lni_value
from ..terrain_editor.ai_bridge import DEFAULT_TERRAIN_AI_PORT, TerrainAIBridgeServer
from ..terrain_editor.ai_ops import (
    _sample_ground_z as _ai_sample_ground_z,
    apply_terrain_ai_ops,
    audit_pathing,
    inspect_scene,
    render_topdown_map_png,
)
from ..terrain_editor.mdx_renderer import War3AssetLoader
from ..terrain_editor.shadow_baker import bake_war3_shadow_map, save_shd
from ..terrain_editor.scene_transforms import (
    align_or_distribute as _tr_align_dist,
    arrange_formation as _tr_formation,
    mirror_clone as _tr_mirror_clone,
    mirror_in_place as _tr_mirror,
    rotate_group as _tr_rotate,
    scale_group_spacing as _tr_scale_spacing,
)
from ..terrain_editor.terrain_clipboard import (
    TerrainPatch,
    copy_terrain_patch,
    magic_wand_select_vertices,
    paste_terrain_patch,
    polygon_select_vertices,
    rect_select_vertices,
    transform_terrain_patch,
)
from ..terrain_editor.store import (
    BUILTIN_QUICK_DOODADS,
    BUILTIN_QUICK_UNITS,
    UNIT_OWNER_OPTIONS,
    MapRegion,
    PlacedDoodad,
    PlacedUnit,
    W3eMap,
    export_placed_units_json,
    export_regions_json,
    export_scene_groups_json,
    load_doodads_doo,
    load_units_doo,
    load_w3e,
    load_w3r,
    save_doodads_doo,
    save_units_doo,
    save_w3e,
    save_w3r,
    sync_war3map_j_units,
    tile_label_and_rgb,
)
from .terrain_dialogs import (
    CLIFF_QUICK_PRESETS as _CLIFF_QUICK_PRESETS,
    FULL_TILESET_THEMES as _FULL_TILESET_THEMES,
    GROUND_QUICK_PRESETS as _GROUND_QUICK_PRESETS,
    TerrainAIBridgeDialog as _TerrainAIBridgeDialog,
    TexturePresetDialog as _TexturePresetDialog,
)
from .terrain_gl import TerrainGLWidget, _TILE_CODE_TO_BLP
from .terrain_texture_ops import TerrainTextureOpsMixin


class _SceneTreeWidget(QTreeWidget):
    """支持鼠标拖拽对象到文件夹的轻量场景大纲树。"""

    def __init__(self, on_drop_move: Callable[[str, int, Optional[str]], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._on_drop_move = on_drop_move
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QTreeWidget.DragDropMode.InternalMove)

    def dropEvent(self, event) -> None:
        src = self.currentItem()
        if src is None:
            event.ignore()
            return
        meta = src.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(meta, tuple) or len(meta) != 2 or meta[0] not in ("unit", "doodad"):
            event.ignore()
            return
        dst = self.itemAt(event.position().toPoint())
        target_folder: Optional[str] = None
        if dst is not None:
            dmeta = dst.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(dmeta, tuple) and len(dmeta) == 2:
                if dmeta[0] == "folder":
                    target_folder = str(dmeta[1])
                elif dst.parent() is not None:
                    pmeta = dst.parent().data(0, Qt.ItemDataRole.UserRole)
                    if isinstance(pmeta, tuple) and pmeta[0] == "folder":
                        target_folder = str(pmeta[1])
        event.accept()
        self._on_drop_move(str(meta[0]), int(meta[1]), target_folder)


class QtTerrainEditorPage(QWidget, TerrainTextureOpsMixin):
    sig_ai_request = Signal(str, object, object)

    def __init__(
        self,
        get_cfg: Callable[[], StudioConfig],
        on_log: Optional[Callable[[str, str], None]] = None,
        on_request_lni: Optional[Callable[[], None]] = None,
        on_saved: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
        *, bridge=None, asset_loader=None,
    ) -> None:
        if isinstance(on_saved, QWidget) and parent is None:
            parent, on_saved = on_saved, None
        super().__init__(parent)
        self.get_cfg = get_cfg
        self.on_log = on_log or (lambda level, message: None)
        self.on_saved = on_saved
        self.bridge = bridge
        self._grass = GrassPatchStore()
        self._grass_count = None
        self._grass_mode = "涂抹"
        self._grass_density = self._grass_height = 1.0
        self._grass_kind = 0
        self._grass_ground_blend = self._grass_jitter = .35
        self._grass_preset = "形态默认色"
        self._live_preview = None
        self._re_doc = self._re_snapshot = self._re_root = None
        self._engine_scene = False
        self.on_request_lni = on_request_lni

        self._ai_bridge_port: int = DEFAULT_TERRAIN_AI_PORT
        self._ai_bridge = TerrainAIBridgeServer(self._dispatch_ai_request, port=self._ai_bridge_port)
        self._ai_history: List[str] = []
        self.sig_ai_request.connect(self._on_ai_request_main)

        self._w3e: Optional[W3eMap] = None
        self._units: List[PlacedUnit] = []
        self._doodads: List[PlacedDoodad] = []
        self._next_unit_cid = 1
        self._next_doodad_cid = 1
        self._regions: List[MapRegion] = []
        self._unit_catalog: List[Tuple[str, str, bool]] = []
        self._unit_name_map: Dict[str, str] = {}
        self._unit_meta_map: Dict[str, Dict[str, str]] = {}
        self._doodad_catalog: List[Tuple[str, str, str]] = []  # (id, label, kind)
        self._doodad_name_map: Dict[str, str] = {}
        self._doodad_meta_map: Dict[str, Dict[str, str]] = {}
        self._asset_loader = asset_loader if asset_loader is not None else War3AssetLoader()

        self._selected_unit_idx: Optional[int] = None
        self._selected_doodad_idx: Optional[int] = None
        self._selected_unit_idxs: set[int] = set()
        self._selected_doodad_idxs: set[int] = set()
        self._selected_region_idx: Optional[int] = None
        self._dragging_unit = False
        self._dragging_doodad = False
        self._drag_moved = False
        self._drag_undo_pushed = False
        self._drag_last_world: Optional[Tuple[float, float]] = None
        self._clipboard_scene: Tuple[List[PlacedUnit], List[PlacedDoodad]] = ([], [])
        self._keep_height_on_copy: bool = True
        self._dirty = False
        self._dirty_parts: set[str] = set()

        # 场景对象文件夹与整理状态（持久化于 <project>/.war3py_scene_folders.json）
        self._scene_folders: List[str] = []
        self._scene_item_folder: Dict[str, str] = {}  # "unit:<cid>" | "doodad:<cid>" -> folder_name
        self._hidden_folders: set[str] = set()
        self._expanded_full_folders: set[str] = set()
        self._scene_group_mode: str = "folder"        # "folder" | "type" | "player"
        self._scene_type_filter: str = "all"          # "all" | "unit" | "doodad"
        self._scene_search_timer = QTimer(self)
        self._scene_search_timer.setSingleShot(True)
        self._scene_search_timer.setInterval(160)
        self._scene_search_timer.timeout.connect(self._refresh_unit_tree)

        # 装饰物摆放默认配置
        self._place_did = "LTlt"
        self._place_dvar = "0"
        self._place_dang = "270"
        self._place_dsc = "1.0"
        self._place_d_rand = False
        self._doodad_place_mode = "single"  # "single" | "brush" | "line" | "ring" | "grid" | "erase"
        self._doodad_spacing = 160.0
        self._doodad_drag_start: Optional[Tuple[float, float]] = None
        self._doodad_drag_cur: Optional[Tuple[float, float]] = None

        # 工具与笔刷状态
        self._tool = "tex"
        self._d4_slice = 0
        self._d4_brush_mode = "replace"
        self._d4_feather = 0.55
        self._brush_radius = 2
        self._brush_shape = "circle"        # "circle" | "square" | "diamond" | "soft" | "spray"
        self._brush_strength = 0.75         # 0.25 | 0.50 | 0.75 | 1.00
        self._tex_brush_mode = "brush"      # "brush" | "line" | "fill"
        self._terrain_line_start: Optional[Tuple[float, float]] = None
        self._terrain_line_cur: Optional[Tuple[float, float]] = None
        self._last_ramp_reason: str = ""
        self._hud_hint_timer = QTimer(self)
        self._hud_hint_timer.setSingleShot(True)
        self._hud_hint_timer.setInterval(2600)
        self._hud_hint_timer.timeout.connect(lambda: self.gl_view.set_placement_overlay())
        self._show_grid = 0                 # 0 | 512 | 128 | 64 | 32
        self._snap_units = 0                # 0 | 32 | 64 | 128 | 512
        self._show_pathing = "off"          # "off" | "basic" | "buildable" | "wpm_fine"

        self._tex_idx = 4
        self._cliff_mode = "raise"
        self._cliff_target = 3
        self._cliff_tex_idx = 0
        self._height_mode = "raise"
        self._water_mode = "shallow"
        self._flag_mode = "ramp_on"
        self._pathing_brush_flag: int = 0x0A  # 0x0A=禁走+禁建, 0x0E=全阻挡, 0x08=禁建, 0x04=禁飞, 0x02=禁走, 0x00=强通, -1=还原默认

        # 地形魔棒 / 框选复制粘贴状态
        self._tcopy_select_mode: str = "rect"  # "rect" | "wand" | "lasso"
        self._tcopy_wand_mode: str = "tex_and_layer"  # "tex_and_layer" | "tex" | "layer" | "height"
        self._tcopy_height_tol: int = 128
        self._tcopy_selected_verts: set[Tuple[int, int]] = set()
        self._tcopy_drag_start: Optional[Tuple[float, float]] = None
        self._tcopy_drag_cur: Optional[Tuple[float, float]] = None
        self._tcopy_lasso_pts: List[Tuple[float, float]] = []
        self._tcopy_lasso_dragged: bool = False
        self._tcopy_lasso_press_mods = Qt.KeyboardModifier.NoModifier
        self._tcopy_raw_patch: Optional[TerrainPatch] = None
        self._tcopy_patch: Optional[TerrainPatch] = None
        self._tcopy_paste_mode: bool = False
        self._tcopy_rot_steps: int = 0
        self._tcopy_flip_x: bool = False
        self._tcopy_flip_y: bool = False
        self._tcopy_layers: Dict[str, bool] = {
            "height": True,
            "cliff": True,
            "tex": True,
            "water": True,
            "flags": True,
            "wpm": True,
            "units": False,
            "doodads": False,
        }

        self._last_stroke_grid: Optional[Tuple[float, float]] = None
        self._stroke_base_layers: Optional[bytearray] = None
        self._plateau_target_h: Optional[int] = None
        self._region_drag_start: Optional[Tuple[float, float]] = None
        self._region_drag_cur: Optional[Tuple[float, float]] = None
        self._stroke_pushed = False

        self._undo_stack: List[Tuple] = []
        self._redo_stack: List[Tuple] = []

        # 900ms 实时自动同步防抖计时器（避免连续画笔停顿间频繁落盘）
        self._autosync_timer = QTimer(self)
        self._autosync_timer.setSingleShot(True)
        self._autosync_timer.setInterval(900)
        self._autosync_timer.timeout.connect(self._do_autosync)

        # 外部地形/地图文件修改监听（防改地图大小或外部工具写入后界面仍显示旧缓存）
        self._disk_snapshot: Dict[str, Tuple[int, int]] = {}
        self._asset_snapshot: Dict[str, Tuple[int, int]] = {}
        self._asset_poll_tick: int = 0
        self._external_conflict: bool = False
        self._fs_watcher = QFileSystemWatcher(self)
        self._fs_watcher.fileChanged.connect(self._on_fs_event)
        self._fs_watcher.directoryChanged.connect(self._on_fs_event)

        self._ext_debounce_timer = QTimer(self)
        self._ext_debounce_timer.setSingleShot(True)
        self._ext_debounce_timer.setInterval(350)
        self._ext_debounce_timer.timeout.connect(self._check_external_changes)

        self._ext_poll_timer = QTimer(self)
        self._ext_poll_timer.setInterval(1500)
        self._ext_poll_timer.timeout.connect(self._poll_external_changes)
        self._ext_poll_timer.start()

        self._build_ui()

        # 快捷键（对齐 WE 并增强提效）
        QShortcut(QKeySequence("G"), self).activated.connect(self._cycle_grid_level)
        QShortcut(QKeySequence("S"), self).activated.connect(self._cycle_snap_units)
        QShortcut(QKeySequence("P"), self).activated.connect(self._toggle_pathing)
        QShortcut(QKeySequence("Space"), self).activated.connect(lambda: self._set_tool("select_unit"))
        QShortcut(QKeySequence("Ctrl+Z"), self).activated.connect(self.undo)
        QShortcut(QKeySequence("Ctrl+Y"), self).activated.connect(self.redo)
        QShortcut(QKeySequence("Ctrl+C"), self).activated.connect(self.copy_selected)
        QShortcut(QKeySequence("Ctrl+V"), self).activated.connect(self.paste_selected)
        QShortcut(QKeySequence("Ctrl+PgUp"), self).activated.connect(lambda: self._nudge_selected_z(16.0))
        QShortcut(QKeySequence("Ctrl+PgDown"), self).activated.connect(lambda: self._nudge_selected_z(-16.0))
        QShortcut(QKeySequence("Delete"), self).activated.connect(self.delete_selected)
        for num_i, tkey in enumerate(("tex", "cliff", "height", "water", "flags", "region", "place_unit", "place_doodad", "select_unit"), 1):
            QShortcut(QKeySequence(str(num_i)), self).activated.connect(lambda k=tkey: self._set_tool(k))
        QShortcut(QKeySequence("0"), self).activated.connect(lambda: self._set_tool("terrain_copy"))
        QShortcut(QKeySequence("R"), self).activated.connect(self._on_shortcut_rotate_terrain_patch)
        QShortcut(QKeySequence("Return"), self).activated.connect(self._on_shortcut_finish_lasso)
        QShortcut(QKeySequence("Enter"), self).activated.connect(self._on_shortcut_finish_lasso)
        QShortcut(QKeySequence("Backspace"), self).activated.connect(self._on_shortcut_undo_lasso_point)
        QShortcut(QKeySequence("Escape"), self).activated.connect(self._on_shortcut_escape)

    def shutdown(self) -> None:
        for timer in (self._ext_poll_timer, self._autosync_timer, self._ext_debounce_timer,
                      self._scene_search_timer, self._hud_hint_timer):
            timer.stop()
        paths = self._fs_watcher.files() + self._fs_watcher.directories()
        if paths:
            self._fs_watcher.removePaths(paths)
        self.stop_ai_bridge()
        if self._live_preview is not None:
            self._live_preview.close()

    def closeEvent(self, event) -> None:
        self.shutdown()
        super().closeEvent(event)

    def _reset_creation_ids(self) -> None:
        self._next_unit_cid = max((u.creation_id for u in self._units), default=0) + 1
        self._next_doodad_cid = max((d.creation_id for d in self._doodads), default=0) + 1

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(4)

        def _vsep() -> QFrame:
            sep = QFrame()
            sep.setFrameShape(QFrame.Shape.VLine)
            sep.setStyleSheet("color: rgba(148, 163, 184, 0.28);")
            sep.setFixedSize(2, 18)
            return sep

        def _hsep() -> QFrame:
            sep = QFrame()
            sep.setFrameShape(QFrame.Shape.HLine)
            sep.setStyleSheet("color: rgba(148, 163, 184, 0.25); margin: 2px 4px;")
            return sep

        # ── 1. 顶部紧凑双行工具头（上排：撤销/笔刷/叠加/镜头/保存；下排：光照/天气/U1~U5 场景/画质/实机/烘焙/AI联动，彻底杜绝截断） ──
        bar_card = QFrame()
        bar_card.setObjectName("Card")
        bar_card.setFixedHeight(70)
        bar_card.setStyleSheet(
            "QComboBox { padding: 2px 4px; min-height: 22px; font-size: 11px; }"
        )
        bar_v = QVBoxLayout(bar_card)
        bar_v.setContentsMargins(6, 4, 6, 4)
        bar_v.setSpacing(4)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(3)
        bar_v.addLayout(top)

        btn_undo = QPushButton("↶")
        btn_undo.setFixedSize(28, 26)
        btn_undo.setStyleSheet("QPushButton { padding: 0px; font-size: 14px; }")
        btn_undo.setToolTip("撤销 (Ctrl+Z)")
        btn_undo.clicked.connect(self.undo)
        btn_redo = QPushButton("↷")
        btn_redo.setFixedSize(28, 26)
        btn_redo.setStyleSheet("QPushButton { padding: 0px; font-size: 14px; }")
        btn_redo.setToolTip("重做 (Ctrl+Y)")
        btn_redo.clicked.connect(self.redo)
        top.addWidget(btn_undo)
        top.addWidget(btn_redo)
        top.addWidget(_vsep())

        # 中间自适应横向滚动条带：窗口缩窄时支持鼠标滚轮横向滚动，彻底杜绝任意尺寸下控件挤压重叠
        class _HScrollStrip(QScrollArea):
            def wheelEvent(self, event) -> None:
                delta = event.angleDelta().y() or event.angleDelta().x()
                if delta:
                    sb = self.horizontalScrollBar()
                    sb.setValue(sb.value() - int(delta * 0.5))
                    event.accept()
                    return
                super().wheelEvent(event)

        mid_scroll = _HScrollStrip()
        mid_scroll.setFrameShape(QFrame.Shape.NoFrame)
        mid_scroll.setWidgetResizable(True)
        mid_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        mid_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        mid_scroll.setFixedHeight(28)
        mid_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
            "QScrollBar:horizontal { height: 4px; background: transparent; margin: 0px; }"
            "QScrollBar::handle:horizontal { background: rgba(148, 163, 184, 0.45); border-radius: 2px; min-width: 24px; }"
            "QScrollBar::handle:horizontal:hover { background: rgba(167, 139, 250, 0.75); }"
            "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }"
        )
        mid_host = QWidget()
        mid_lay = QHBoxLayout(mid_host)
        mid_lay.setContentsMargins(0, 1, 2, 1)
        mid_lay.setSpacing(2)

        # Blender Top Tool Settings Header：固定宽度占位防抖动（非笔刷工具时自动置灰）
        self._brush_bar = QWidget()
        self._brush_bar.setFixedWidth(216)
        bb_r1 = QHBoxLayout(self._brush_bar)
        bb_r1.setContentsMargins(0, 0, 0, 0)
        bb_r1.setSpacing(2)
        lbl_r = QLabel("半径")
        lbl_r.setObjectName("Muted")
        lbl_r.setFixedWidth(28)
        bb_r1.addWidget(lbl_r)
        self.cmb_radius = QComboBox()
        self.cmb_radius.addItems(["1", "2", "3", "4", "6", "8", "12"])
        self.cmb_radius.setCurrentText("2")
        self.cmb_radius.setFixedWidth(44)
        self.cmb_radius.currentTextChanged.connect(self._on_radius_changed)
        bb_r1.addWidget(self.cmb_radius)
        self.cmb_shape = QComboBox()
        for skey, slbl in (
            ("circle", "⚪ 圆形"),
            ("square", "⬜ 方形"),
            ("diamond", "🔷 菱形"),
            ("soft", "🫧 柔边"),
            ("spray", "✨ 喷枪"),
        ):
            self.cmb_shape.addItem(slbl, skey)
        self.cmb_shape.setFixedWidth(72)
        self.cmb_shape.currentIndexChanged.connect(self._on_brush_shape_changed)
        bb_r1.addWidget(self.cmb_shape)
        self.cmb_strength = QComboBox()
        for sval, slbl in ((0.25, "25%"), (0.50, "50%"), (0.75, "75%"), (1.0, "100%")):
            self.cmb_strength.addItem(slbl, sval)
        self.cmb_strength.setCurrentIndex(2)
        self.cmb_strength.setFixedWidth(60)
        self.cmb_strength.setToolTip("笔刷强度 / 柔边与喷枪密度")
        self.cmb_strength.currentIndexChanged.connect(self._on_brush_strength_changed)
        bb_r1.addWidget(self.cmb_strength)
        bb_r1.addWidget(_vsep())
        mid_lay.addWidget(self._brush_bar)
        self.chk_d4_glb = QCheckBox("实验高模(.glb)")
        self.chk_d4_glb.setStyleSheet("QCheckBox { font-size: 11px; spacing: 2px; }")
        self.chk_d4_glb.hide()
        self.chk_d4_glb.clicked.connect(self._toggle_d4_glb)
        mid_lay.addWidget(self.chk_d4_glb)

        # 视口叠加与着色区（网格与吸附顺序/名称严格 1:1 对齐）
        self.cmb_grid = QComboBox()
        for glvl, glbl in (
            (0, "🌐 网格:关"),
            (32, "🌐 32微格"),
            (64, "🌐 64建筑"),
            (128, "🌐 128地形"),
            (512, "🌐 512大区"),
        ):
            self.cmb_grid.addItem(glbl, glvl)
        self.cmb_grid.setFixedWidth(88)
        self.cmb_grid.setToolTip("切换地形网格细分精度 (快捷键 G 循环：关 / 32微格 / 64建筑 / 128地形 / 512大区)")
        self.cmb_grid.currentIndexChanged.connect(self._on_grid_level_changed)
        mid_lay.addWidget(self.cmb_grid)

        self.cmb_snap = QComboBox()
        for su, slbl in (
            (0, "🧲 吸附:关"),
            (32, "🧲 32微格"),
            (64, "🧲 64建筑"),
            (128, "🧲 128地形"),
            (512, "🧲 512大区"),
        ):
            self.cmb_snap.addItem(slbl, su)
        self.cmb_snap.setFixedWidth(88)
        self.cmb_snap.setToolTip("网格吸附模式 (快捷键 S 循环：关 / 32微格 / 64建筑 / 128地形 / 512大区)")
        self.cmb_snap.currentIndexChanged.connect(self._on_snap_units_changed)
        mid_lay.addWidget(self.cmb_snap)

        self.cmb_pathing = QComboBox()
        _pathing_entries = (
            ("off", "⊘ 通行:关", "关闭通行与地形分析叠加层"),
            (None, "── 常用通行 ──", ""),
            ("basic", "🟩 综合通行", "红=不可通行 · 黄=不可建造 · 蓝=水域（日常作图推荐）"),
            ("wpm_fine", "🔲 32微格通行", "显示魔兽真实 32×32 寻路微格 (WPM)，刷阻挡/通行时推荐"),
            ("buildable", "🏗 可建造区", "7 类可建分析：细分可建 / 仅行走 / 禁建 / 水域等地表属性"),
            (None, "── 专项检测 ──", ""),
            ("walk_only", "🚶 地面行走", "仅高亮地面单位不可行走的阻挡区域"),
            ("fly_only", "✈ 空中飞行", "仅高亮空中单位禁飞区与空气墙"),
            ("water_nav", "⛵ 水域两栖", "检测浅水 / 深水 / 海岸与两栖通行状态"),
            ("slope_heat", "⛰ 坡度高地", "地形坡度与悬崖高地热力图"),
            ("blight_bound", "🟣 荒芜边界", "高亮亡灵荒芜地与地图边界区域"),
        )
        _pmodel = self.cmb_pathing.model()
        for pkey, plbl, ptip in _pathing_entries:
            self.cmb_pathing.addItem(plbl, pkey)
            _pidx = self.cmb_pathing.count() - 1
            if pkey is None:
                if hasattr(_pmodel, "item"):
                    _pitem = _pmodel.item(_pidx)
                    if _pitem is not None:
                        _pitem.setFlags(Qt.ItemFlag.NoItemFlags)
                        _pitem.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            elif ptip:
                self.cmb_pathing.setItemData(_pidx, ptip, Qt.ItemDataRole.ToolTipRole)
        self.cmb_pathing.setMaxVisibleItems(len(_pathing_entries) + 1)
        self.cmb_pathing.setFixedWidth(102)
        self.cmb_pathing.view().setMinimumWidth(176)
        self.cmb_pathing.setToolTip(
            "切换通行与地形分析视图 (快捷键 P 循环)\n"
            "常用通行：综合通行 / 32微格通行 / 可建造区\n"
            "专项检测：地面行走 / 空中飞行 / 水域两栖 / 坡度高地 / 荒芜边界"
        )
        self.cmb_pathing.currentIndexChanged.connect(self._on_pathing_mode_changed)
        mid_lay.addWidget(self.cmb_pathing)

        btn_zm = QPushButton("－")
        btn_zm.setFixedSize(24, 26)
        btn_zm.setStyleSheet("QPushButton { padding: 0px; font-weight: 700; }")
        btn_zm.setToolTip("拉远镜头")
        btn_zm.clicked.connect(lambda: self._zoom_step(-1))
        btn_we = QPushButton("🎯 视角")
        btn_we.setFixedSize(50, 26)
        btn_we.setStyleSheet("QPushButton { padding: 2px 2px; font-size: 11px; }")
        btn_we.setToolTip("重置为魔兽 WE 默认视角")
        btn_we.clicked.connect(lambda: self.gl_view.reset_camera())
        btn_zp = QPushButton("＋")
        btn_zp.setFixedSize(24, 26)
        btn_zp.setStyleSheet("QPushButton { padding: 0px; font-weight: 700; }")
        btn_zp.setToolTip("拉近镜头")
        btn_zp.clicked.connect(lambda: self._zoom_step(1))
        mid_lay.addWidget(btn_zm)
        mid_lay.addWidget(btn_we)
        mid_lay.addWidget(btn_zp)
        mid_lay.addStretch(1)
        mid_scroll.setWidget(mid_host)
        top.addWidget(mid_scroll, 1)

        top.addWidget(_vsep())
        self.chk_autosync = QCheckBox("⚡自动")
        self.chk_autosync.setFixedWidth(66)
        self.chk_autosync.setStyleSheet("QCheckBox { font-size: 11px; spacing: 2px; }")
        self.chk_autosync.setChecked(True)
        self.chk_autosync.setToolTip("900ms 实时自动同步至地图文件")
        top.addWidget(self.chk_autosync)

        btn_reload = QPushButton("🔄")
        btn_reload.setFixedSize(28, 26)
        btn_reload.setStyleSheet("QPushButton { padding: 0px; }")
        btn_reload.setToolTip("重新加载地图地形与单位")
        btn_reload.clicked.connect(lambda: self.reload(force=True))
        btn_save = QPushButton("💾 保存")
        btn_save.setFixedSize(56, 26)
        btn_save.setProperty("accent", "green")
        btn_save.setStyleSheet("QPushButton { padding: 2px 3px; font-size: 11px; }")
        btn_save.clicked.connect(lambda: self.save_all(silent=False))
        self.lbl_dirty = QLabel("已同步")
        self.lbl_dirty.setFixedWidth(54)
        self.lbl_dirty.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_dirty.setStyleSheet("color:#10B981; font-weight:700; font-size: 11px;")

        top.addWidget(btn_reload)
        top.addWidget(btn_save)
        top.addWidget(self.lbl_dirty)

        # 第二排：昼夜光照 / 天气 / U1~U5 场景预设 / 画质 / 实机 / 烘焙阴影 / AI联动
        top2 = QHBoxLayout()
        top2.setContentsMargins(0, 0, 0, 0)
        top2.setSpacing(4)
        bar_v.addLayout(top2)

        self.cmb_light = QComboBox()
        for key, lbl in (
            ("noon", "☀ 正午"),
            ("dawn", "🌅 清晨"),
            ("dusk", "🌇 黄昏"),
            ("night", "🌙 夜晚"),
            ("dungeon", "🕯 地下城"),
        ):
            self.cmb_light.addItem(lbl, key)
        self.cmb_light.setFixedWidth(86)
        self.cmb_light.setToolTip("切换魔兽3 DNC 昼夜光照时段（同步远景雾效）")
        self.cmb_light.currentIndexChanged.connect(
            lambda _i: self.gl_view.set_lighting_preset(str(self.cmb_light.currentData() or "noon"))
        )
        top2.addWidget(self.cmb_light)

        self.cmb_weather = QComboBox()
        for key, lbl in (
            ("none", "🌤 无天气"),
            ("RAlr", "🌦 小雨"),
            ("RAhr", "🌧 大雨"),
            ("SNls", "❄ 小雪"),
            ("SNhs", "🌨 大雪"),
            ("WOlw", "🍃 轻风"),
            ("LRaa", "✨ 日光"),
            ("FDwh", "🌫 白雾"),
            ("FDbl", "🌫 蓝雾"),
        ):
            self.cmb_weather.addItem(lbl, key)
        self.cmb_weather.setFixedWidth(86)
        self.cmb_weather.setToolTip("实时预览魔兽3 原版天气效果（TerrainArt\\Weather.slk）")
        self.cmb_weather.currentIndexChanged.connect(
            lambda _i: self.gl_view.set_weather(str(self.cmb_weather.currentData() or "none"))
        )
        top2.addWidget(self.cmb_weather)
        top2.addWidget(_vsep())
        self._build_render_controls(top2)
        top2.addWidget(_vsep())
        self.btn_bake_shadow = QPushButton("☀ 烘焙阴影")
        self.btn_bake_shadow.setFixedSize(82, 26)
        self.btn_bake_shadow.setStyleSheet("QPushButton { padding: 2px 4px; font-size: 11px; }")
        self.btn_bake_shadow.setToolTip("按当前光照方向烘焙地形与物件阴影，立即写入 war3map.shd")
        self.btn_bake_shadow.clicked.connect(self._bake_shadow_map)
        top2.addWidget(self.btn_bake_shadow)
        top2.addWidget(_vsep())
        self.btn_ai_bridge = QPushButton("🤖 AI联动")
        self.btn_ai_bridge.setFixedSize(74, 26)
        self.btn_ai_bridge.setStyleSheet("QPushButton { padding: 2px 4px; font-size: 11px; }")
        self.btn_ai_bridge.setToolTip(
            "开启/配置地形编辑器外部 AI 联动桥接（默认 127.0.0.1:15680 + MCP Server，与 15679 魔兽调试端口完全独立）"
        )
        self.btn_ai_bridge.clicked.connect(self._open_ai_bridge_dialog)
        top2.addWidget(self.btn_ai_bridge)
        top2.addStretch(1)
        root.addWidget(bar_card)

        # ── 无 Lni 警告条 ────────────────────────────────────────────────────
        self.warn_bar = QFrame()
        self.warn_bar.setObjectName("Card")
        wl = QHBoxLayout(self.warn_bar)
        wl.setContentsMargins(10, 6, 10, 6)
        wl.addWidget(QLabel("当前地图缺少地形文件（dist/maps/<图名>/map/war3map.w3e），请先选择项目或执行「解包地图 (JSON)」。"))
        wl.addStretch(1)
        if self.on_request_lni:
            b_lni = QPushButton("一键解包地图 (JSON)")
            b_lni.setProperty("accent", "amber")
            b_lni.clicked.connect(self.on_request_lni)
            wl.addWidget(b_lni)
        self.warn_bar.hide()
        root.addWidget(self.warn_bar)

        # ── 外部地形/地图文件修改冲突提示条 ──────────────────────────────────
        self.ext_change_bar = QFrame()
        self.ext_change_bar.setObjectName("Card")
        self.ext_change_bar.setStyleSheet("QFrame#Card { border: 1px solid #F59E0B; }")
        el = QHBoxLayout(self.ext_change_bar)
        el.setContentsMargins(10, 6, 10, 6)
        self.lbl_ext_change = QLabel("⚠ 检测到磁盘上的地形/地图文件已被外部修改（如地图尺寸变更），但当前有未同步的本地编辑。")
        self.lbl_ext_change.setStyleSheet("color:#F59E0B; font-weight:700;")
        el.addWidget(self.lbl_ext_change, 1)
        b_ext_reload = QPushButton("🔄 重新加载磁盘版本")
        b_ext_reload.setProperty("accent", "amber")
        b_ext_reload.clicked.connect(self._on_accept_external_reload)
        b_ext_ignore = QPushButton("忽略")
        b_ext_ignore.clicked.connect(self._on_ignore_external_change)
        el.addWidget(b_ext_reload)
        el.addWidget(b_ext_ignore)
        self.ext_change_bar.hide()
        root.addWidget(self.ext_change_bar)

        # ── 2. Blender 主工作区：左侧 T-Panel | 中间全幅 3D 视口 | 右侧 Outliner+Properties 上下分栏 ──
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(4)
        root.addLayout(body, 1)

        # 2a. 左侧 Blender T-Panel 竖排工具栏（按 地形 / 摆放 / 选择 三组分隔）
        tool_rail = QFrame()
        tool_rail.setObjectName("Card")
        tool_rail.setFixedWidth(54)
        trl = QVBoxLayout(tool_rail)
        trl.setContentsMargins(4, 6, 4, 6)
        trl.setSpacing(3)
        self._tool_btns: Dict[str, QPushButton] = {}
        tool_groups = [
            [
                ("tex", "🖌\n纹理", "地表纹理绘制 (快捷键 1)"),
                ("d4_splat", "D4\n地貌", "D4 地貌笔刷"),
                ("grass", "🌿\n草地", "手工刷制 3D 互动草地 (d4_grass_patches.json) + 实时热推"),
                ("cliff", "⛰\n悬崖", "悬崖抬升/降低/平齐 (快捷键 2)"),
                ("height", "📈\n起伏", "地形高度隆起/凹陷/平滑/坡道/梯田 (快捷键 3)"),
                ("water", "💧\n水面", "浅水/深水/清除水面 (快捷键 4)"),
                ("flags", "🛣\n坡道", "悬崖斜坡/荒芜/边界 (快捷键 5)"),
                ("pathing", "🚧\n通行", "直接绘制魔兽原生 32×32 通行路径 (war3map.wpm)"),
                ("terrain_copy", "🪄\n复贴", "地形魔棒/框选复制粘贴，支持旋转镜像 (快捷键 0)"),
            ],
            [
                ("region", "📐\n区域", "矩形区域框选与编辑 (快捷键 6)"),
                ("place_unit", "🧍\n单位", "摆放单位，带 3D 虚影 (快捷键 7)"),
                ("place_doodad", "🌲\n装饰", "摆放装饰物，支持单点/撒点/沿线/环形/矩阵/擦除 (快捷键 8)"),
            ],
            [
                ("select_unit", "👆\n选择", "框选/拖拽/镜像/旋转/编队变换 (快捷键 Space / 9)"),
            ],
        ]
        rail_btn_css = (
            "QPushButton { padding: 2px 1px; font-size: 10px; border-radius: 6px; border: 1px solid transparent; }"
            "QPushButton:hover { background-color: rgba(148, 163, 184, 38); }"
            "QPushButton:checked { background-color: rgba(59, 130, 246, 210); color: #FFFFFF; "
            "border-left: 3px solid #93C5FD; font-weight: 700; }"
        )
        for gi, grp in enumerate(tool_groups):
            if gi > 0:
                trl.addWidget(_hsep())
            for k, lbl, tip in grp:
                b = QPushButton(lbl)
                b.setCheckable(True)
                b.setProperty("toggle", "true")
                b.setChecked(k == self._tool)
                b.setFixedHeight(40)
                b.setToolTip(tip)
                b.setStyleSheet(rail_btn_css)
                b.clicked.connect(lambda _=False, key=k: self._set_tool(key))
                trl.addWidget(b)
                self._tool_btns[k] = b
        self._tool_btns["d4_splat"].hide()
        trl.addStretch(1)
        body.addWidget(tool_rail)

        # 2b. 中右水平分栏：最大化 3D 视口 + 右侧 Blender 上下分栏 Dock
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(4)
        body.addWidget(splitter, 1)

        left_card = QFrame()
        left_card.setObjectName("Card")
        ll = QVBoxLayout(left_card)
        ll.setContentsMargins(3, 3, 3, 3)
        ll.setSpacing(2)

        self.gl_view = TerrainGLWidget()
        self.gl_view._asset_loader = self._asset_loader
        self.gl_view.sig_left_down.connect(self._on_left_down)
        self.gl_view.sig_left_drag.connect(self._on_left_drag)
        self.gl_view.sig_left_up.connect(self._on_left_up)
        self.gl_view.sig_hover.connect(self._on_hover)
        self.gl_view.sig_select_hit.connect(self._on_select_hit)
        self.gl_view.sig_select_doodad.connect(self._on_select_doodad)
        self.gl_view.sig_box_select.connect(self._on_box_select)
        self.gl_view.sig_eyedropper.connect(self._on_eyedropper)
        self.gl_view.sig_wheel_modifier.connect(self._on_wheel_modifier)
        ll.addWidget(self.gl_view, 1)

        self.lbl_cursor = QLabel("3D 视口: 左键绘制 | 右键平移 | Ctrl+右键旋转 | Alt+左键吸管 | Space 选择 | Ctrl+PgUp/Dn 调高")
        self.lbl_cursor.setObjectName("Muted")
        self.lbl_cursor.setFixedHeight(20)
        self.lbl_cursor.setStyleSheet("font-size: 11px; padding: 0px 6px;")
        ll.addWidget(self.lbl_cursor)
        splitter.addWidget(left_card)

        # 2c. 右侧 Blender 上下分栏：上 = Outliner（场景大纲） | 下 = Properties（工具属性 / 物体变换 标签页）
        right_splitter = QSplitter(Qt.Orientation.Vertical)
        right_splitter.setHandleWidth(4)
        right_splitter.setMinimumWidth(315)

        # 上半区：Blender Outliner（场景大纲）
        outliner_card = QFrame()
        outliner_card.setObjectName("Card")
        ol = QVBoxLayout(outliner_card)
        ol.setContentsMargins(8, 6, 8, 6)
        ol.setSpacing(5)

        uh = QHBoxLayout()
        uh.setSpacing(3)
        self.lbl_unit_cnt = QLabel("🗂 场景大纲 (0)")
        self.lbl_unit_cnt.setObjectName("SectionTitle")
        b_new_f = QPushButton("📁+")
        b_new_f.setFixedSize(30, 24)
        b_new_f.setStyleSheet("QPushButton { padding: 0px; }")
        b_new_f.setToolTip("新建分类文件夹")
        b_new_f.clicked.connect(self._on_new_scene_folder)
        b_mov_f = QPushButton("📂→")
        b_mov_f.setFixedSize(30, 24)
        b_mov_f.setStyleSheet("QPushButton { padding: 0px; }")
        b_mov_f.setToolTip("将当前选中对象移入指定文件夹")
        b_mov_f.clicked.connect(self._on_move_selected_to_folder)
        b_org = QPushButton("🧹")
        b_org.setFixedSize(26, 24)
        b_org.setStyleSheet("QPushButton { padding: 0px; }")
        b_org.setToolTip("一键按类型自动归类到文件夹 / 清理空文件夹")
        b_org.clicked.connect(self._on_auto_organize_folders)
        b_del_u = QPushButton("🗑")
        b_del_u.setFixedSize(26, 24)
        b_del_u.setStyleSheet("QPushButton { padding: 0px; }")
        b_del_u.setProperty("accent", "red")
        b_del_u.setToolTip("删除选中单位/装饰物/文件夹 (Delete)")
        b_del_u.clicked.connect(self.delete_selected)
        uh.addWidget(self.lbl_unit_cnt)
        uh.addStretch(1)
        uh.addWidget(b_new_f)
        uh.addWidget(b_mov_f)
        uh.addWidget(b_org)
        uh.addWidget(b_del_u)
        ol.addLayout(uh)

        flt_row = QHBoxLayout()
        flt_row.setSpacing(4)
        self.ed_scene_search = QLineEdit()
        self.ed_scene_search.setPlaceholderText("🔍 搜索对象/文件夹...")
        self.ed_scene_search.textChanged.connect(lambda _s: self._scene_search_timer.start())
        self.cmb_scene_filter = QComboBox()
        self.cmb_scene_filter.addItem("全部", "all")
        self.cmb_scene_filter.addItem("单位", "unit")
        self.cmb_scene_filter.addItem("装饰", "doodad")
        self.cmb_scene_filter.setFixedWidth(58)
        self.cmb_scene_filter.currentIndexChanged.connect(
            lambda _i: (setattr(self, "_scene_type_filter", str(self.cmb_scene_filter.currentData() or "all")), self._refresh_unit_tree())
        )
        self.cmb_scene_group = QComboBox()
        self.cmb_scene_group.addItem("📁 文件夹", "folder")
        self.cmb_scene_group.addItem("🏷 按类型", "type")
        self.cmb_scene_group.addItem("🚩 按玩家", "player")
        self.cmb_scene_group.setFixedWidth(92)
        self.cmb_scene_group.currentIndexChanged.connect(
            lambda _i: (setattr(self, "_scene_group_mode", str(self.cmb_scene_group.currentData() or "folder")), self._refresh_unit_tree())
        )
        flt_row.addWidget(self.ed_scene_search, 1)
        flt_row.addWidget(self.cmb_scene_filter)
        flt_row.addWidget(self.cmb_scene_group)
        ol.addLayout(flt_row)

        self.unit_tree = _SceneTreeWidget(self._on_tree_drop_to_folder)
        self.unit_tree.setHeaderLabels(["对象", "归属", "坐标"])
        self.unit_tree.setRootIsDecorated(True)
        self.unit_tree.setIndentation(14)
        self.unit_tree.setAlternatingRowColors(True)
        self.unit_tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.unit_tree.setStyleSheet("QTreeWidget {background:#fff; alternate-background-color:#f1f5fa; color:#17243a;}")
        header = self.unit_tree.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(32)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.unit_tree.setColumnWidth(1, 36)
        self.unit_tree.setColumnWidth(2, 60)
        self.unit_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.unit_tree.customContextMenuRequested.connect(self._on_scene_tree_menu)
        self.unit_tree.currentItemChanged.connect(self._on_unit_tree_select)
        self.unit_tree.itemDoubleClicked.connect(self._on_scene_tree_double_click)
        ol.addWidget(self.unit_tree, 1)
        right_splitter.addWidget(outliner_card)

        # 下半区：Blender Properties（独立标签页：🛠 工具属性 | 📐 物体变换）
        props_card = QFrame()
        props_card.setObjectName("Card")
        pl = QVBoxLayout(props_card)
        pl.setContentsMargins(6, 6, 6, 6)
        pl.setSpacing(4)

        self.props_tabs = QTabWidget()
        self.props_tabs.setDocumentMode(True)
        self.props_tabs.setStyleSheet(
            "QTabBar::tab { padding: 5px 12px; font-size: 11px; font-weight: 700; "
            "border-radius: 5px; margin-right: 4px; }"
            "QTabBar::tab:selected { background-color: rgba(59, 130, 246, 200); color: #FFFFFF; }"
        )

        # Tab 0: 工具属性（内置滚动区，绝不挤压大纲）
        tool_scroll = QScrollArea()
        tool_scroll.setWidgetResizable(True)
        tool_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.tool_opt_box = QWidget()
        self.tool_opt_lay = QVBoxLayout(self.tool_opt_box)
        self.tool_opt_lay.setContentsMargins(2, 4, 4, 12)
        self.tool_opt_box.setObjectName("TerrainTools")
        self.tool_opt_box.setStyleSheet("#TerrainTools {background:#f8fafc;}")
        self.tool_opt_lay.setSpacing(5)
        tool_scroll.setWidget(self.tool_opt_box)
        self.props_tabs.addTab(tool_scroll, "🛠 工具属性")

        # Tab 1: 物体变换（Blender Object Transform Panel）
        tr_tab = QWidget()
        tl = QVBoxLayout(tr_tab)
        tl.setContentsMargins(4, 6, 4, 4)
        tl.setSpacing(8)

        tr_lbl = QLabel("选中对象位置 / 朝向 / 缩放")
        tr_lbl.setObjectName("SectionTitle")
        tl.addWidget(tr_lbl)

        uform = QFormLayout()
        uform.setSpacing(6)
        xy_row = QHBoxLayout()
        xy_row.setSpacing(4)
        self.ed_ux = QLineEdit()
        self.ed_uy = QLineEdit()
        self.ed_uz = QLineEdit()
        xy_row.addWidget(QLabel("X:"))
        xy_row.addWidget(self.ed_ux)
        xy_row.addWidget(QLabel("Y:"))
        xy_row.addWidget(self.ed_uy)
        xy_row.addWidget(QLabel("Z:"))
        xy_row.addWidget(self.ed_uz)
        uform.addRow("位置:", xy_row)

        as_row = QHBoxLayout()
        as_row.setSpacing(4)
        self.ed_uang = QLineEdit("270")
        self.ed_usc = QLineEdit("1.0")
        as_row.addWidget(QLabel("朝向°:"))
        as_row.addWidget(self.ed_uang)
        as_row.addWidget(QLabel("缩放:"))
        as_row.addWidget(self.ed_usc)
        uform.addRow("姿态:", as_row)

        ow_row = QHBoxLayout()
        ow_row.setSpacing(4)
        self.cmb_uowner = QComboBox()
        self.cmb_uowner.addItems([o[1] for o in UNIT_OWNER_OPTIONS])
        b_apply_u = QPushButton("✓ 应用")
        b_apply_u.setProperty("accent", "primary")
        b_apply_u.clicked.connect(self._apply_selected_unit_edit)
        ow_row.addWidget(self.cmb_uowner, 1)
        ow_row.addWidget(b_apply_u)
        uform.addRow("所属:", ow_row)
        tl.addLayout(uform)

        # 快捷变换一行直达
        qtr_row = QHBoxLayout()
        qtr_row.setSpacing(4)
        for qtxt, qcb in (
            ("↔ 镜像", lambda: self._apply_selection_transform("mirror_x")),
            ("⟲ 90°", lambda: self._apply_selection_transform("rot_90")),
            ("⛰ 贴地", lambda: self._apply_selection_transform("ground")),
            ("▲ +16", lambda: self._nudge_selected_z(16.0)),
            ("▼ -16", lambda: self._nudge_selected_z(-16.0)),
        ):
            qb = QPushButton(qtxt)
            qb.setStyleSheet("QPushButton { padding: 3px 4px; font-size: 11px; }")
            qb.clicked.connect(qcb)
            qtr_row.addWidget(qb, 1)
        tl.addLayout(qtr_row)
        tl.addStretch(1)
        self.props_tabs.addTab(tr_tab, "📐 物体变换")

        pl.addWidget(self.props_tabs, 1)
        right_splitter.addWidget(props_card)
        right_splitter.setSizes([310, 440])

        splitter.addWidget(right_splitter)
        splitter.setSizes([960, 340])

        # 单位摆放默认配置
        self._place_uid = "hfoo"
        self._place_owner = UNIT_OWNER_OPTIONS[0][1]
        self._place_ang = "270"
        self._place_sc = "1.0"

        self._rebuild_tool_options()

    # ── 工具切换与右侧动态选项 ───────────────────────────────────────────────
    def _set_tool(self, tool: str) -> None:
        if self._tool == "grass" and self._stroke_pushed:
            self._on_left_up()
        self._tool = tool
        self._doodad_drag_start = None
        self._doodad_drag_cur = None
        self._terrain_line_start = None
        self._terrain_line_cur = None
        self._tcopy_drag_start = None
        self._tcopy_drag_cur = None
        self._tcopy_lasso_pts.clear()
        self._tcopy_lasso_dragged = False
        if tool != "terrain_copy":
            self._tcopy_paste_mode = False
            self.gl_view.set_terrain_paste_preview(active=False)
            self.gl_view.set_terrain_selection(verts=set(), drag_rect=None)
            self.gl_view.set_terrain_lasso(pts=[], active=False)
        else:
            self._sync_terrain_copy_overlay()
        self.gl_view.set_placement_overlay()
        for k, b in self._tool_btns.items():
            b.setChecked(k == tool)
        self._update_brush_bar_visibility()
        if tool == "pathing" and self._show_pathing == "off" and hasattr(self, "cmb_pathing"):
            idx_wpm = self.cmb_pathing.findData("wpm_fine")
            if idx_wpm >= 0:
                self.cmb_pathing.setCurrentIndex(idx_wpm)
        self._sync_gl_tool_state()
        self._rebuild_tool_options()
        if hasattr(self, "props_tabs"):
            self.props_tabs.setCurrentIndex(0)

    def _update_brush_bar_visibility(self) -> None:
        if hasattr(self, "_brush_bar"):
            active = self._tool in ("tex", "d4_splat", "grass", "cliff", "height", "water", "flags", "pathing") or (
                self._tool == "place_doodad" and self._doodad_place_mode in ("brush", "erase")
            )
            # 保持固定占位防工具栏横向抖动，非笔刷工具时置灰禁用
            self._brush_bar.setEnabled(active)
            self.cmb_shape.setEnabled(self._tool not in ("d4_splat", "grass"))

    def _set_doodad_place_mode(self, mode: str) -> None:
        self._doodad_place_mode = mode or "single"
        self._doodad_drag_start = None
        self._doodad_drag_cur = None
        self.gl_view.set_placement_overlay()
        self.gl_view.set_doodad_place_mode(self._doodad_place_mode)
        self._update_brush_bar_visibility()
        self._sync_gl_tool_state()

    def _sync_gl_tool_state(self) -> None:
        self.gl_view.set_doodad_place_mode(self._doodad_place_mode)
        self.gl_view.set_tool_state(
            self._tool, self._brush_radius, self._brush_shape, self._show_grid, self._show_pathing
        )
        self._sync_place_preview()

    def _sync_place_preview(self) -> None:
        uid = (self._place_uid or "").strip()[:4] or "hfoo"
        owner = self._owner_label_to_id(self._place_owner)
        try:
            ang = float(self._place_ang)
        except ValueError:
            ang = 270.0
        try:
            sc = max(0.3, min(3.5, float(self._place_sc)))
        except ValueError:
            sc = 1.0
        self.gl_view.set_place_unit_preview(uid, owner, ang, sc)

        did = (self._place_did or "").strip()[:4] or "LTlt"
        try:
            dvar = max(0, int(self._place_dvar))
        except ValueError:
            dvar = 0
        try:
            dang = float(self._place_dang)
        except ValueError:
            dang = 270.0
        try:
            dsc = max(0.2, min(4.0, float(self._place_dsc)))
        except ValueError:
            dsc = 1.0
        self.gl_view.set_place_doodad_preview(did, dvar, dang, dsc)

    def _on_radius_changed(self, txt: str) -> None:
        try:
            self._brush_radius = max(1, int(txt))
        except ValueError:
            self._brush_radius = 2
        self._sync_gl_tool_state()

    def _on_brush_shape_changed(self) -> None:
        self._brush_shape = str(self.cmb_shape.currentData() or "circle")
        self._sync_gl_tool_state()

    def _on_brush_strength_changed(self) -> None:
        try:
            self._brush_strength = float(self.cmb_strength.currentData() or 0.75)
        except (TypeError, ValueError):
            self._brush_strength = 0.75

    def _on_grid_level_changed(self) -> None:
        self._show_grid = int(self.cmb_grid.currentData() or 0)
        self._sync_gl_tool_state()

    def _cycle_grid_level(self) -> None:
        nxt = (self.cmb_grid.currentIndex() + 1) % self.cmb_grid.count()
        self.cmb_grid.setCurrentIndex(nxt)

    def _on_snap_units_changed(self) -> None:
        self._snap_units = int(self.cmb_snap.currentData() or 0)
        self.gl_view.set_snap_units(self._snap_units)

    def _cycle_snap_units(self) -> None:
        nxt = (self.cmb_snap.currentIndex() + 1) % self.cmb_snap.count()
        self.cmb_snap.setCurrentIndex(nxt)

    def _on_pathing_mode_changed(self) -> None:
        pkey = self.cmb_pathing.currentData()
        if not pkey:
            return
        self._show_pathing = str(pkey)
        self._sync_gl_tool_state()

    def _toggle_pathing(self) -> None:
        cnt = self.cmb_pathing.count()
        if cnt <= 0:
            return
        cur = self.cmb_pathing.currentIndex()
        for step in range(1, cnt + 1):
            nxt = (cur + step) % cnt
            if self.cmb_pathing.itemData(nxt):
                self.cmb_pathing.setCurrentIndex(nxt)
                return

    def _zoom_step(self, delta: int) -> None:
        self.gl_view.cam.zoom_step(delta)
        self.gl_view.update()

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

    def _toggle_d4_glb(self, checked):
        store = self.gl_view._d4_glb_overrides
        if store is not None:
            store.set_enabled(checked)
            self._sync_glb_checkbox()
            self.gl_view.update()
            self._set_dirty(True, parts={"d4_glb"})
            self._schedule_autosync()

    def _sync_glb_checkbox(self):
        store = self.gl_view._d4_glb_overrides
        self.chk_d4_glb.setVisible(store is not None)
        if store is not None:
            self.chk_d4_glb.setChecked(store.enabled)
            count = len(store.overrides) if store.enabled else 0
            self.chk_d4_glb.setText(f"实验高模(.glb: {count})")
            self.chk_d4_glb.setToolTip("\n".join(e.name_zh or e.match for e in store.overrides))

    def _build_render_controls(self, layout):
        self.cmb_re_scene = QComboBox()
        self.cmb_re_scene.addItem("🎬 默认地图光", "")
        self.cmb_re_scene.setMinimumWidth(164)
        self.cmb_re_scene.setMaximumWidth(220)
        self.cmb_re_scene.setFixedHeight(26)
        self.cmb_re_scene.view().setMinimumWidth(200)
        self.cmb_re_scene.currentIndexChanged.connect(self._select_re_scene)
        layout.addWidget(self.cmb_re_scene)
        self.btn_render_fx = QPushButton("✨ 画质")
        self.btn_live_game = QPushButton("🔗 实机")
        for widget, width in ((self.btn_render_fx, 70), (self.btn_live_game, 70)):
            widget.setFixedSize(width, 26)
            widget.setStyleSheet("QPushButton { padding: 2px 4px; font-size: 11px; }")
            layout.addWidget(widget)

        menu = QMenu(self.btn_render_fx)
        self.btn_render_fx.setMenu(menu)
        self._fx_actions = {}
        for key, label in (("shadow_map", "实时太阳阴影 (Shadow Map)"), ("bloom", "HDR Bloom 辉光"),
                           ("pom", "地面视差凹凸 (POM)"), ("mdx_lit", "MDX 统一光照与火光 (PBR)")):
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(True)
            action.triggered.connect(self._apply_render_fx)
            self._fx_actions[key] = action
        menu.addSeparator()
        self._tone_group = QActionGroup(menu)
        for key, label in (("agx", "AgX (2026)"), ("aces", "ACES")):
            action = menu.addAction("色调映射：" + label)
            action.setCheckable(True)
            action.setData(key)
            self._tone_group.addAction(action)
            action.setChecked(key == "agx")
            action.triggered.connect(self._apply_render_fx)
        menu.addSeparator()
        self._split_action = menu.addAction("2002 ↔ 2026 分屏对比")
        self._split_action.setCheckable(True)
        self._split_action.triggered.connect(self._apply_split)
        menu.addAction("分屏滑块重置 50%").triggered.connect(self._apply_split)
        menu.aboutToShow.connect(self._sync_render_menu)

        live = QMenu(self.btn_live_game)
        self.btn_live_game.setMenu(live)
        self.btn_live_game.setEnabled(self.bridge is not None)
        toggle = live.addAction("连接魔兽 15679")
        push = live.addAction("推送当前场景到实机")
        preview = live.addAction("打开 DX11 实机对照预览窗")

        def update_live():
            connected = bool(self.bridge and self.bridge.connected)
            toggle.setText(("断开" if connected else "连接") + "魔兽 15679")
            push.setEnabled(connected and self._re_doc is not None)
            preview.setEnabled(connected)

        live.aboutToShow.connect(update_live)
        toggle.triggered.connect(self._toggle_live)
        push.triggered.connect(self._push_live)
        preview.triggered.connect(self._open_live_preview)

    def _sync_render_menu(self):
        if not hasattr(self.gl_view, "get_realtime_render_status"):
            return
        status = self.gl_view.get_realtime_render_status()
        if not isinstance(status, dict):
            return
        for key, action in self._fx_actions.items():
            if key in status:
                action.setChecked(bool(status[key]))
        for action in self._tone_group.actions():
            if action.data() == str(status.get("tone_mapper")).lower():
                action.setChecked(True)
        if "split_compare" in status:
            self._split_action.setChecked(bool(status["split_compare"]))

    def _apply_render_fx(self):
        if hasattr(self.gl_view, "set_realtime_render_options"):
            options = {key: action.isChecked() for key, action in self._fx_actions.items()}
            self.gl_view.set_realtime_render_options(**options, hdr_post=True,
                                                     tone_mapper=self._tone_group.checkedAction().data())

    def _apply_split(self):
        if hasattr(self.gl_view, "set_diablo4_split_compare"):
            self.gl_view.set_diablo4_split_compare(self._split_action.isChecked(), 0.5)

    def _toggle_live(self):
        if self.bridge.connected:
            self.bridge.close()
        else:
            self.bridge.connect_async()
            self.on_log("INFO", "正在连接魔兽 15679，请在实机菜单查看连接状态。")

    def _push_live(self):
        if self._re_doc is None or not self.bridge.connected:
            return
        ok = self.bridge.send_re_scene_apply(self._re_doc.data, base_dir=str(self.get_cfg().project_path))
        self.on_log("OK" if ok else "WARN", "场景已提交至 15679" if ok else "场景发送失败，请检查实机连接")

    def _open_live_preview(self):
        from .studio_viewport_core import Dx11LivePreviewHost

        if self._live_preview is None:
            dialog = QDialog(self, Qt.WindowType.Tool)
            dialog.setAttribute(Qt.WA_DeleteOnClose)
            dialog.setWindowTitle("DX11 实机视角 · 15679")
            dialog.resize(500, 340)
            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(0, 0, 0, 0)
            host = Dx11LivePreviewHost(lambda: self.bridge, parent=dialog)
            layout.addWidget(host)
            host.auto.setChecked(True)
            dialog.finished.connect(self._live_preview_closed)
            self._live_preview = dialog
            dialog.show()
            host.request()
        self._live_preview.raise_()
        self._live_preview.activateWindow()

    def _live_preview_closed(self):
        self._live_preview = None

    def _reload_re_scenes(self):
        cfg = self.get_cfg()
        root = cfg.project_path.resolve() if cfg.project_dir else None
        combo = self.cmb_re_scene
        same = root == self._re_root
        if not same:
            self._engine_selection = None
        previous = combo.currentData() if same else None
        self._re_root = root
        paths = {}
        if root:
            bases = [root / "assets", root / "resource"]
            if cfg.map_name:
                bases.append(cfg.map_lni_dir / "resource")
            for base in bases:
                for path in sorted((base / "scenes").glob("*.scene.json")):
                    paths.setdefault(path.name.removesuffix(".scene.json"), path.resolve())
        with QSignalBlocker(combo):
            combo.clear()
            combo.addItem("🎬 默认地图光", "")
            for name, path in paths.items():
                combo.addItem(name, str(path))
                combo.setItemData(combo.count() - 1, str(path), Qt.ItemDataRole.ToolTipRole)
            if same and self._engine_scene:
                self.sync_re_scene(self._re_doc, self._re_snapshot)
                return
            index = combo.findData(previous) if previous is not None else -1
            if index < 0:
                index = 0
            combo.setCurrentIndex(index)
        self._select_re_scene(index)

    def _select_re_scene(self, index):
        from ..core.render_scene_doc import RenderSceneDocument

        combo = self.cmb_re_scene
        path = combo.itemData(index)
        selection = getattr(self, "_engine_selection", None)
        if selection and path == selection[0]:
            self.sync_re_scene(*selection[1:])
            return
        try:
            doc = RenderSceneDocument.from_file(Path(path)) if path else None
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.on_log("WARN", f"场景读取失败，已恢复默认地图光：{exc}")
            with QSignalBlocker(combo):
                combo.setCurrentIndex(0)
            doc = None
        self._engine_scene = False
        snapshot = doc.build_gizmo_snapshot() if doc and not hasattr(self.gl_view, "apply_re_scene_document") else None
        self._apply_scene(doc, combo.currentText() if doc else "", snapshot)

    def sync_re_scene(self, doc, snapshot):
        path = str(Path(doc.file_path).resolve()) if doc.file_path else ""
        if not path and isinstance(snapshot, dict) and snapshot.get("scene_name") == "":
            self._engine_selection = None
            self._engine_scene = False
            with QSignalBlocker(self.cmb_re_scene):
                self.cmb_re_scene.setCurrentIndex(0)
            self._apply_scene(None, "", snapshot)
            return
        name = Path(path).name.removesuffix(".scene.json") if path else str(doc.data.get("name") or "渲染引擎 · 未保存")
        combo = self.cmb_re_scene
        with QSignalBlocker(combo):
            unsaved = combo.findData(":engine:")
            if path and unsaved >= 0:
                combo.removeItem(unsaved)
            index = combo.findText(name) if path else unsaved
            if index < 0:
                combo.addItem(name, path or ":engine:")
                index = combo.count() - 1
            combo.setItemText(index, name)
            combo.setCurrentIndex(index)
        self._engine_selection = (combo.currentData(), doc, snapshot)
        self._engine_scene = True
        self._apply_scene(doc, name, snapshot)

    def _apply_scene(self, doc, name, snapshot):
        self._re_doc, self._re_snapshot = doc, snapshot
        self.cmb_re_scene.setToolTip(name or "默认地图光")
        if hasattr(self.gl_view, "apply_re_scene_document"):
            if isinstance(snapshot, dict):
                merged = dict(snapshot)
                if doc is not None:
                    data = doc.to_dict() if hasattr(doc, "to_dict") else getattr(doc, "data", doc)
                    if isinstance(data, dict):
                        merged.setdefault("terrain_layers", data.get("terrain_layers", []))
                merged["scene_name"] = name or merged.get("scene_name", "")
                self.gl_view.apply_re_scene_document(merged, scene_name=name)
            else:
                self.gl_view.apply_re_scene_document(doc, scene_name=name)
        elif hasattr(self.gl_view, "set_re_scene_gizmos"):
            self.gl_view.set_re_scene_gizmos(snapshot)

    def _sync_d4_tool(self):
        self._sync_glb_checkbox()
        bundle = self.gl_view._d4_splat_bundle
        self._tool_btns["d4_splat"].setVisible(bundle is not None)
        cfg = self.get_cfg()
        if bundle is None and cfg.project_dir and cfg.map_name:
            for base in (cfg.project_path / "assets", cfg.map_lni_dir / "resource"):
                manifest = base / "d4_pbr" / "d4_biomes.json"
                if manifest.is_file():
                    self.on_log("WARN", f"地貌资源未能加载，请检查 {manifest} 格式和配套贴图。仍可使用普通纹理。")
                    break
        if self._tool == "d4_splat":
            self._set_tool("d4_splat" if bundle else "tex")

    def _smooth_d4_boundaries(self):
        bundle = self.gl_view._d4_splat_bundle
        if bundle is None:
            return
        before = bundle.splat.copy()
        if bundle.smooth_all_transitions():
            self._push_undo(include_terrain=False, include_units=False, include_regions=False,
                            include_doodads=False, splat=before)
            self._set_dirty(True, parts={"d4_splat"})
            self.gl_view.refresh_d4_splat_gl()
            self._schedule_autosync()

    def _push_grass(self):
        if self._w3e is None or self._grass.path is None:
            return
        try:
            send = getattr(self.bridge, "send", None)
            if callable(send) and getattr(self.bridge, "connected", False):
                send({"type": "re_exec_json", "cmd": self._grass.to_re_exec_cmd()})
        except Exception as exc:
            self.on_log("WARN", f"草地热推失败 {exc}")

    def _refresh_grass(self):
        self.gl_view.set_grass_patches(self._grass.patches)
        if self._grass_count is not None:
            self._grass_count.setText(f"草块 {len(self._grass.patches)} / 2048")

    def _grass_changed(self, before=None):
        if before is not None:
            self._push_undo(include_terrain=False, include_units=False, include_regions=False,
                            include_doodads=False, grass=before)
        self._refresh_grass()
        self._set_dirty(True, parts={"grass"})

    def _clear_grass(self):
        if self._w3e is None:
            return
        before = self._grass.snapshot()
        if self._grass.clear():
            self._grass_changed(before)
            self._schedule_autosync()
        self._push_grass()

    def _grass_options(self, lay):
        def choice(attr, items):
            combo = QComboBox()
            combo.addItems(list(items))
            combo.setCurrentText(getattr(self, attr))
            combo.currentTextChanged.connect(lambda text: setattr(self, attr, text))
            lay.addWidget(combo)

        def slider(attr, title, low, high, scale=10):
            label = QLabel()
            control = QSlider(Qt.Orientation.Horizontal)
            control.setObjectName(attr)
            control.setRange(low, high)
            control.setValue(round(getattr(self, attr) * scale))

            def changed(value):
                setattr(self, attr, value / scale)
                label.setText(f"{title}  {value / scale:.2f}")

            changed(control.value())
            control.valueChanged.connect(changed)
            lay.addWidget(label)
            lay.addWidget(control)

        choice("_grass_mode", ("涂抹", "擦除"))
        lay.addWidget(QLabel("植被形态"))
        kinds = QComboBox()
        kinds.setObjectName("_grass_kind")
        kinds.addItems(list(VEG_KINDS.values()))
        kinds.setCurrentIndex(self._grass_kind)
        kinds.currentIndexChanged.connect(lambda index: setattr(self, "_grass_kind", index))
        lay.addWidget(kinds)
        slider("_grass_density", "密度", 2, 30)
        slider("_grass_height", "高度", 5, 20)
        choice("_grass_preset", ("形态默认色", *PRESETS))
        slider("_grass_ground_blend", "底色融合 (0.0~1.0)", 0, 100, 100)
        slider("_grass_jitter", "边缘打散 (0.0~1.0)", 0, 100, 100)
        self._grass_count = QLabel()
        lay.addWidget(self._grass_count)
        self._refresh_grass()
        for title, callback in (("⚡ 推送到魔兽实机", self._push_grass), ("🗑 清空全部草地", self._clear_grass)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            lay.addWidget(button)
        lay.addStretch()

    def _rebuild_tool_options(self) -> None:
        self._grass_count = None
        self._clear_layout(self.tool_opt_lay)
        lay = self.tool_opt_lay

        if self._tool == "grass":
            self._grass_options(lay)
            return
        if self._tool == "d4_splat":
            bundle = self.gl_view._d4_splat_bundle
            if bundle is None:
                return
            lay.addWidget(QLabel("D4 地貌笔刷"))
            selector = QComboBox()
            for entry in bundle.biomes:
                if entry.slice not in bundle.cliff_slices.values():
                    selector.addItem(f"{entry.slice:02d} {entry.name_zh}", entry.slice)
            selector.setCurrentIndex(max(0, selector.findData(self._d4_slice)))
            selector.setEnabled(selector.count() > 0)
            self._d4_slice = selector.currentData()
            selector.currentIndexChanged.connect(lambda _: setattr(self, "_d4_slice", selector.currentData()))
            lay.addWidget(selector)
            mode = QComboBox()
            for label, key in (("主地貌覆盖", "replace"), ("拼接羽化", "blend"), ("湿润水洼", "wetness")):
                mode.addItem(label, key)
            mode.setCurrentIndex(mode.findData(self._d4_brush_mode))

            def change_mode():
                self._d4_brush_mode = mode.currentData()
                selector.setEnabled(selector.count() > 0 and self._d4_brush_mode == "replace")

            change_mode()
            mode.currentIndexChanged.connect(change_mode)
            lay.addWidget(mode)
            feather = QSlider(Qt.Orientation.Horizontal)
            feather.setRange(5, 100)
            feather.setValue(round(self._d4_feather * 100))
            caption = QLabel()

            def update_feather(value):
                self._d4_feather = value / 100.0
                caption.setText(f"羽化强度 {value}%")

            update_feather(feather.value())
            feather.valueChanged.connect(update_feather)
            lay.addWidget(caption)
            lay.addWidget(feather)
            lay.addWidget(QLabel("水洼模式下按住 Shift 可涂干"))
            smooth = QPushButton("平滑拼接边界")
            smooth.setToolTip("柔化全图地貌交界，保留湿润度，可撤销")
            smooth.clicked.connect(self._smooth_d4_boundaries)
            lay.addWidget(smooth)
        elif self._tool == "tex":
            th = QHBoxLayout()
            lbl = QLabel("地表纹理")
            lbl.setObjectName("SectionTitle")
            b_add_t = QPushButton("＋")
            b_add_t.setFixedWidth(28)
            b_add_t.setStyleSheet("QPushButton { padding: 0px; font-weight: 700; }")
            b_add_t.setToolTip("新增原版地表纹理槽（最多 16 槽）")
            b_add_t.clicked.connect(self._on_add_tile_slot)
            b_del_t = QPushButton("－")
            b_del_t.setFixedWidth(28)
            b_del_t.setStyleSheet("QPushButton { padding: 0px; font-weight: 700; }")
            b_del_t.setToolTip("移除当前选中的地表纹理槽（自动重映射全图索引，至少保留 1 槽）")
            b_del_t.clicked.connect(self._on_remove_tile_slot)
            b_pick_t = QPushButton("🖼 替换")
            b_pick_t.setToolTip("打开快捷预设或选择本地图片替换当前槽位的魔兽原版纹理路径")
            b_pick_t.clicked.connect(self._on_replace_tile_from_project)
            b_rst_t = QPushButton("↺")
            b_rst_t.setFixedWidth(28)
            b_rst_t.setStyleSheet("QPushButton { padding: 0px; }")
            b_rst_t.setToolTip("还原当前选中纹理槽为魔兽原版默认纹理")
            b_rst_t.clicked.connect(self._on_restore_tile_original)
            th.addWidget(lbl)
            th.addStretch(1)
            th.addWidget(b_add_t)
            th.addWidget(b_del_t)
            th.addWidget(b_pick_t)
            th.addWidget(b_rst_t)
            lay.addLayout(th)

            # 地表绘制模式：自由涂抹 / 直线铺路 / 区域油漆桶填充
            tm_row = QHBoxLayout()
            tm_row.setSpacing(4)
            for mval, mlbl in (("brush", "🖌 涂抹"), ("line", "🛣 直线路"), ("fill", "🪣 填充")):
                btn_m = QPushButton(mlbl)
                btn_m.setCheckable(True)
                btn_m.setChecked(self._tex_brush_mode == mval)
                btn_m.setStyleSheet(
                    "QPushButton { padding: 3px 6px; font-size: 11px; }"
                    "QPushButton:checked { background-color: rgba(59,130,246,210); color: #fff; font-weight: 700; }"
                )
                btn_m.clicked.connect(lambda _=False, v=mval: (setattr(self, "_tex_brush_mode", v), self._rebuild_tool_options()))
                tm_row.addWidget(btn_m, 1)
            lay.addLayout(tm_row)

            tiles = self._w3e.ground_tiles if self._w3e else ["Ldrt", "Ldro", "Ldrg", "Lrok", "Lgrs", "Lgrd"]
            if self._tex_idx >= len(tiles):
                self._tex_idx = 0

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setMaximumHeight(210)
            inner = QWidget()
            il = QVBoxLayout(inner)
            il.setContentsMargins(0, 0, 4, 8)
            inner.setObjectName("TerrainTiles")
            inner.setStyleSheet("#TerrainTiles {background:#fff;}")
            il.setSpacing(4)

            for idx, code in enumerate(tiles):
                t_lbl, rgb = self._tile_display_label(code, idx)
                is_cur = (idx == self._tex_idx)
                is_custom = self._is_tile_replaced(code)
                mark = "✓  " if is_cur else "    "
                cust_tag = " [已替换]" if is_custom else ""
                blp_rel = self._resolve_tile_blp_rel(code) or ""
                btn = QPushButton(f"{mark}{t_lbl}{cust_tag}")
                if blp_rel:
                    btn.setToolTip(f"魔兽原版路径: {blp_rel}")
                btn.setIcon(self._make_tile_icon(code, rgb))
                btn.setIconSize(QSize(22, 22))
                if is_cur:
                    btn.setStyleSheet(
                        "text-align:left; padding:5px 8px; font-weight:700; "
                        "background-color: rgba(59, 130, 246, 215); color: #FFFFFF; "
                        "border: 2px solid #93C5FD; border-radius: 7px;"
                    )
                else:
                    btn.setStyleSheet("text-align:left; padding:5px 8px; border-radius: 7px;")
                btn.clicked.connect(lambda _=False, i=idx: self._select_tex_idx(i))
                il.addWidget(btn)

            il.addStretch(1)
            scroll.setWidget(inner)
            lay.addWidget(scroll)

        elif self._tool == "cliff":
            lbl = QLabel("悬崖层级工具（支持单笔拖动 ±1）")
            lbl.setObjectName("SectionTitle")
            lay.addWidget(lbl)
            for val, txt in (("raise", "抬高一层 (+1)"), ("lower", "降低一层 (-1)"), ("set", "拉平到指定层")):
                rb = QRadioButton(txt)
                rb.setChecked(self._cliff_mode == val)
                rb.toggled.connect(lambda chk, v=val: setattr(self, "_cliff_mode", v) if chk else None)
                lay.addWidget(rb)
            r_row = QHBoxLayout()
            r_row.addWidget(QLabel("目标层高 (平地=2):"))
            cmb = QComboBox()
            cmb.addItems([str(i) for i in range(15)])
            cmb.setCurrentText(str(self._cliff_target))
            cmb.currentTextChanged.connect(lambda s: setattr(self, "_cliff_target", int(s)))
            r_row.addWidget(cmb)
            lay.addLayout(r_row)

            # 悬崖类型与悬崖纹理管理（支持 CliffTypes.slk 加槽/减槽、原版路径 ReplaceableTextures\Cliff\... 替换与还原）
            ch = QHBoxLayout()
            clbl = QLabel("悬崖类型")
            clbl.setObjectName("SectionTitle")
            b_add_c = QPushButton("＋")
            b_add_c.setFixedWidth(28)
            b_add_c.setStyleSheet("QPushButton { padding: 0px; font-weight: 700; }")
            b_add_c.setToolTip("从魔兽原版 CliffTypes.slk 新增悬崖类型槽")
            b_add_c.clicked.connect(self._on_add_cliff_slot)
            b_del_c = QPushButton("－")
            b_del_c.setFixedWidth(28)
            b_del_c.setStyleSheet("QPushButton { padding: 0px; font-weight: 700; }")
            b_del_c.setToolTip("移除当前选中的悬崖类型槽（自动重映射全图索引，至少保留 1 槽）")
            b_del_c.clicked.connect(self._on_remove_cliff_slot)
            b_rep_c = QPushButton("🖼 替换")
            b_rep_c.setToolTip("打开快捷预设或选择本地图片替换当前悬崖的魔兽原版纹理路径")
            b_rep_c.clicked.connect(self._on_replace_cliff_from_project)
            b_rst_c = QPushButton("↺")
            b_rst_c.setFixedWidth(28)
            b_rst_c.setStyleSheet("QPushButton { padding: 0px; }")
            b_rst_c.setToolTip("还原当前悬崖为魔兽原版默认纹理")
            b_rst_c.clicked.connect(self._on_restore_cliff_original)
            ch.addWidget(clbl)
            ch.addStretch(1)
            ch.addWidget(b_add_c)
            ch.addWidget(b_del_c)
            ch.addWidget(b_rep_c)
            ch.addWidget(b_rst_c)
            lay.addLayout(ch)

            ctiles = self._w3e.cliff_tiles if (self._w3e and self._w3e.cliff_tiles) else ["CLdi", "CLgr"]
            if self._cliff_tex_idx >= len(ctiles):
                self._cliff_tex_idx = 0

            cscroll = QScrollArea()
            cscroll.setWidgetResizable(True)
            cscroll.setMaximumHeight(135)
            cinner = QWidget()
            cil = QVBoxLayout(cinner)
            cil.setContentsMargins(0, 0, 4, 0)
            cil.setSpacing(4)
            for ci, cid in enumerate(ctiles):
                is_cur = (ci == self._cliff_tex_idx)
                is_rep = self._is_cliff_replaced(cid)
                mark = "✓  " if is_cur else "    "
                rep_tag = " [已替换]" if is_rep else ""
                cn = self._cliff_display_name(cid)
                blp_rel = self._resolve_cliff_blp_rel(cid) or ""
                btn = QPushButton(f"{mark}{cn} ({cid}){rep_tag}")
                if blp_rel:
                    btn.setToolTip(f"魔兽原版路径: {blp_rel}")
                btn.setIcon(self._make_cliff_icon(cid))
                btn.setIconSize(QSize(22, 22))
                if is_cur:
                    btn.setStyleSheet(
                        "text-align:left; padding:5px 8px; font-weight:700; "
                        "background-color: rgba(59, 130, 246, 215); color: #FFFFFF; "
                        "border: 2px solid #93C5FD; border-radius: 7px;"
                    )
                else:
                    btn.setStyleSheet("text-align:left; padding:5px 8px; border-radius: 7px;")
                btn.clicked.connect(lambda _=False, i=ci: self._select_cliff_idx(i))
                cil.addWidget(btn)
            cil.addStretch(1)
            cscroll.setWidget(cinner)
            lay.addWidget(cscroll)

            # ── 悬崖边缘去草 & 切换方正城墙（100% 遵循魔兽 1.27a 原生机制：改 w3e 悬崖 ID + 覆写边缘地表 BLP） ──
            cur_cid = ctiles[self._cliff_tex_idx] if ctiles else "CLdi"
            c_slk_map = self._asset_loader.get_cliff_slk() if self._asset_loader is not None else {}
            cur_info = c_slk_map.get(cur_cid, {})
            cur_gt = cur_info.get("ground_tile", "") or "Ldrt"
            cur_mdir = cur_info.get("model_dir", "Cliffs") or "Cliffs"

            slk_box = QFrame()
            slk_box.setObjectName("SubCard")
            sbl = QVBoxLayout(slk_box)
            sbl.setContentsMargins(7, 6, 7, 6)
            sbl.setSpacing(4)
            slk_hdr = QLabel(f"🧱 悬崖去草与城墙切换 ({cur_cid} · {cur_mdir})")
            slk_hdr.setStyleSheet("font-weight: 700; font-size: 11px; border: none; background: transparent;")
            sbl.addWidget(slk_hdr)

            # 1) 切换真实 w3e 悬崖 ID（War3 1.27a 唯一真正决定 Cliffs/CityCliffs 模型的机制）
            r_cid = QHBoxLayout()
            r_cid.setSpacing(4)
            l_cid = QLabel("悬崖类型:")
            l_cid.setObjectName("Muted")
            l_cid.setStyleSheet("font-size: 11px; border: none; background: transparent;")
            l_cid.setFixedWidth(56)
            self._cmb_cliff_target_id = QComboBox()
            self._cmb_cliff_target_id.setToolTip(
                "直接切换 war3map.w3e 的原版悬崖 ID（War3 1.27a 仅以此决定方正城墙 CityCliffs 或自然岩壁 Cliffs）"
            )
            cliff_id_choices = (
                ("CDsq", "🏰 地牢黑石方墙 (CDsq · 紫砖边)"),
                ("CXsq", "🏰 达拉然方砖城墙 (CXsq · 紫石边)"),
                ("CYsq", "🏰 城邦大理石城墙 (CYsq · 灰砖边)"),
                ("CGsq", "🏰 地下城灰石城墙 (CGsq · 灰砖边)"),
                ("CKdt", "🏰 黑色城堡方墙 (CKdt · 黑砖边)"),
                ("CIrb", "🏰 冰冠符文方墙 (CIrb · 符文砖边)"),
                ("CZlb", "🏰 沉没遗迹方墙 (CZlb · 遗迹砖边)"),
                ("CLdi", "🪨 洛丹伦泥土岩壁 (CLdi · 无草)"),
                ("CLgr", "🪨 洛丹伦草地岩壁 (CLgr · 绿草边)"),
            )
            for tcid, tlbl in cliff_id_choices:
                self._cmb_cliff_target_id.addItem(tlbl, tcid)
            idx_cid = self._cmb_cliff_target_id.findData(cur_cid)
            if idx_cid >= 0:
                self._cmb_cliff_target_id.setCurrentIndex(idx_cid)
            b_sw_cid = QPushButton("切换ID")
            b_sw_cid.setFixedWidth(52)
            b_sw_cid.setStyleSheet("QPushButton { padding: 3px 4px; font-size: 11px; }")
            b_sw_cid.clicked.connect(self._on_switch_cliff_slot_id)
            r_cid.addWidget(l_cid)
            r_cid.addWidget(self._cmb_cliff_target_id, 1)
            r_cid.addWidget(b_sw_cid)
            sbl.addLayout(r_cid)

            # 2) 覆写当前悬崖绑定 groundTile 的原版 BLP（游戏 100% 同步生效，彻底消除边缘绿草/秋草）
            r_gt = QHBoxLayout()
            r_gt.setSpacing(4)
            l_gt = QLabel("边缘贴图:")
            l_gt.setObjectName("Muted")
            l_gt.setStyleSheet("font-size: 11px; border: none; background: transparent;")
            l_gt.setFixedWidth(56)
            self._cmb_cliff_gt = QComboBox()
            self._cmb_cliff_gt.setToolTip(
                f"直接把当前悬崖绑定边缘地表 [{cur_gt}] 的原版 BLP 贴图替换为目标地表，魔兽 1.27a 游戏内 100% 生效去草"
            )
            gt_seen = set()
            base_gt = (self._w3e.ground_tiles[0] if (self._w3e and self._w3e.ground_tiles) else "Ldrt")
            gt_candidates: List[Tuple[str, str]] = [
                (base_gt, f"★ 与主底图一致 ({base_gt} · 彻底去草)"),
            ]
            if self._w3e and self._w3e.ground_tiles:
                for gcode in self._w3e.ground_tiles:
                    gt_candidates.append((gcode, f"{tile_label_and_rgb(gcode, 0)[0]} ({gcode})"))
            for gcode, glbl in (
                ("Dsqd", "地牢方砖 (Dsqd)"),
                ("Xsqd", "达拉然方砖 (Xsqd)"),
                ("Ysqd", "城邦方砖 (Ysqd)"),
                ("Kdkt", "黑曜石方砖 (Kdkt)"),
                ("Gsqd", "地下城方砖 (Gsqd)"),
                ("Ldrt", "洛丹伦泥土 (Ldrt)"),
            ):
                gt_candidates.append((gcode, glbl))
            for gcode, glbl in gt_candidates:
                if gcode in gt_seen:
                    continue
                gt_seen.add(gcode)
                self._cmb_cliff_gt.addItem(glbl, gcode)
            r_gt.addWidget(l_gt)
            r_gt.addWidget(self._cmb_cliff_gt, 1)
            sbl.addLayout(r_gt)

            r_act = QHBoxLayout()
            r_act.setSpacing(4)
            b_apply_slk = QPushButton(f"✨ 替换 [{cur_gt}] 边缘去草")
            b_apply_slk.setProperty("accent", "green")
            b_apply_slk.setStyleSheet("QPushButton { padding: 3px 6px; font-size: 11px; }")
            b_apply_slk.clicked.connect(self._on_replace_cliff_edge_ground_blp)
            b_rst_slk = QPushButton("↺ 还原边缘")
            b_rst_slk.setStyleSheet("QPushButton { padding: 3px 6px; font-size: 11px; }")
            b_rst_slk.setToolTip(f"删除对边缘地表 [{cur_gt}] 的自定义 BLP 覆写，恢复魔兽原版")
            b_rst_slk.clicked.connect(self._on_restore_cliff_edge_ground_blp)
            r_act.addWidget(b_apply_slk, 1)
            r_act.addWidget(b_rst_slk)
            sbl.addLayout(r_act)
            lay.addWidget(slk_box)

        elif self._tool == "height":
            lbl = QLabel("地形起伏高度工具")
            lbl.setObjectName("SectionTitle")
            lay.addWidget(lbl)
            for val, txt in (
                ("raise", "抬高地面 (山丘)"),
                ("lower", "降低地面 (洼地)"),
                ("smooth", "平滑过渡"),
                ("flat", "高原拉平 (对齐落笔高度)"),
                ("noise", "随机噪音起伏"),
                ("slope", "📐 线性坡道 (拖拽起点→终点)"),
                ("terrace", "🪜 梯田阶梯 (按台阶对齐)"),
            ):
                rb = QRadioButton(txt)
                rb.setChecked(self._height_mode == val)
                rb.toggled.connect(lambda chk, v=val: setattr(self, "_height_mode", v) if chk else None)
                lay.addWidget(rb)

        elif self._tool == "water":
            lbl = QLabel("水面绘制工具（自动同步通行图）")
            lbl.setObjectName("SectionTitle")
            lay.addWidget(lbl)
            for val, txt in (("shallow", "浅水（可行走、不可建）"), ("deep", "深水（不可通行）"), ("clear", "清除水面")):
                rb = QRadioButton(txt)
                rb.setChecked(self._water_mode == val)
                rb.toggled.connect(lambda chk, v=val: setattr(self, "_water_mode", v) if chk else None)
                lay.addWidget(rb)

        elif self._tool == "flags":
            lbl = QLabel("坡道 / 荒芜 / 边界工具")
            lbl.setObjectName("SectionTitle")
            lay.addWidget(lbl)
            for val, txt in (
                ("ramp_on", "🛣 铺设斜坡（打通悬崖通行）"),
                ("ramp_off", "🧹 清除斜坡"),
                ("blight_on", "🟣 铺设荒芜之地"),
                ("blight_off", "🌿 清除荒芜之地"),
                ("boundary_on", "⬛ 绘制边界黑幕"),
                ("boundary_off", "⬜ 清除边界黑幕"),
            ):
                rb = QRadioButton(txt)
                rb.setChecked(self._flag_mode == val)
                rb.toggled.connect(lambda chk, v=val: setattr(self, "_flag_mode", v) if chk else None)
                lay.addWidget(rb)

        elif self._tool == "pathing":
            lbl = QLabel("🚧 魔兽原生通行路径画笔 (32×32 WPM)")
            lbl.setObjectName("SectionTitle")
            lay.addWidget(lbl)
            hint_p = QLabel("直接写入 war3map.wpm，零装饰物开销；半径 1=32 单位微格，4=128 地形格")
            hint_p.setObjectName("Muted")
            hint_p.setWordWrap(True)
            lay.addWidget(hint_p)
            for fval, txt in (
                (0x0A, "🚫 禁走+禁建 (0x0A 地面空气墙)"),
                (0x0E, "🧱 全阻挡 (0x0E 禁走+禁飞+禁建)"),
                (0x08, "🚧 仅禁建造 (0x08 塔防/禁建带)"),
                (0x04, "✈ 仅禁飞行 (0x04 防空空气墙)"),
                (0x02, "🚶 仅禁行走 (0x02 可建不可走)"),
                (0x00, "✅ 强制完全可通行 (0x00)"),
                (-1, "🧹 还原地形默认 (清除手刷)"),
            ):
                rb = QRadioButton(txt)
                rb.setChecked(self._pathing_brush_flag == fval)
                rb.toggled.connect(lambda chk, v=fval: setattr(self, "_pathing_brush_flag", v) if chk else None)
                lay.addWidget(rb)
            b_clr_p = QPushButton("🧹 清空全图手刷通行")
            b_clr_p.setToolTip("清空全图手刷通行（恢复地形自动计算）")
            b_clr_p.setProperty("accent", "red")
            b_clr_p.clicked.connect(self._on_clear_all_custom_pathing)
            lay.addWidget(b_clr_p)

        elif self._tool == "terrain_copy":
            lbl = QLabel("🪄 地形魔棒 / 框选复制粘贴")
            lbl.setObjectName("SectionTitle")
            lay.addWidget(lbl)

            hint_tc = QLabel(
                "支持矩形框选、魔棒泛洪、钢笔套索（选起点自由画线松手自动闭合，或逐点画折线点回起点/按 Enter 闭合）；Shift 加选 / Ctrl 减选。"
            )
            hint_tc.setObjectName("Muted")
            hint_tc.setWordWrap(True)
            lay.addWidget(hint_tc)

            # 1. 选区方式
            mode_row = QHBoxLayout()
            mode_row.setSpacing(4)
            for mk, mlbl in (("rect", "⬜ 框选"), ("wand", "🪄 魔棒"), ("lasso", "✒ 钢笔套索")):
                rb = QRadioButton(mlbl)
                rb.setChecked(self._tcopy_select_mode == mk and not self._tcopy_paste_mode)
                rb.clicked.connect(lambda _=False, v=mk: self._set_tcopy_select_mode(v))
                mode_row.addWidget(rb)
            lay.addLayout(mode_row)

            # 钢笔路径控制条（仅在钢笔模式或存在未闭合锚点时显示）
            if self._tcopy_select_mode == "lasso" or self._tcopy_lasso_pts:
                lasso_row = QHBoxLayout()
                lasso_row.setSpacing(4)
                b_close = QPushButton(f"✅ 闭合选区 ({len(self._tcopy_lasso_pts)}点)")
                b_close.setToolTip("闭合当前钢笔路径并选中内部地形 (Enter)")
                b_close.setEnabled(len(self._tcopy_lasso_pts) >= 3)
                b_close.clicked.connect(self._finish_terrain_lasso)
                b_back = QPushButton("↩ 退一点")
                b_back.setToolTip("撤销上一个钢笔锚点 (Backspace)")
                b_back.setEnabled(len(self._tcopy_lasso_pts) > 0)
                b_back.clicked.connect(self._on_shortcut_undo_lasso_point)
                lasso_row.addWidget(b_close, 1)
                lasso_row.addWidget(b_back)
                lay.addLayout(lasso_row)

            # 2. 魔棒匹配规则 + 高度容差
            wand_row = QHBoxLayout()
            wand_row.setSpacing(4)
            wand_row.addWidget(QLabel("魔棒规则:"))
            cmb_wand = QComboBox()
            for wk, wlbl in (
                ("tex_and_layer", "贴图 + 悬崖层高 (推荐)"),
                ("tex", "仅相同地表贴图"),
                ("layer", "仅相同悬崖层高"),
                ("height", "相近地形高度"),
            ):
                cmb_wand.addItem(wlbl, wk)
            widx = cmb_wand.findData(self._tcopy_wand_mode)
            if widx >= 0:
                cmb_wand.setCurrentIndex(widx)
            cmb_wand.currentIndexChanged.connect(
                lambda _=0, c=cmb_wand: setattr(self, "_tcopy_wand_mode", str(c.currentData() or "tex_and_layer"))
            )
            wand_row.addWidget(cmb_wand, 1)
            lay.addLayout(wand_row)

            tol_row = QHBoxLayout()
            tol_row.setSpacing(4)
            tol_row.addWidget(QLabel("高度容差:"))
            cmb_tol = QComboBox()
            for tv in (32, 64, 128, 256, 512):
                cmb_tol.addItem(f"±{tv} (约 {tv // 4} 高度)", tv)
            tidx = cmb_tol.findData(self._tcopy_height_tol)
            if tidx >= 0:
                cmb_tol.setCurrentIndex(tidx)
            cmb_tol.currentIndexChanged.connect(
                lambda _=0, c=cmb_tol: setattr(self, "_tcopy_height_tol", int(c.currentData() or 128))
            )
            tol_row.addWidget(cmb_tol, 1)
            lay.addLayout(tol_row)

            # 3. 选区与剪贴板状态
            sel_cnt = len(self._tcopy_selected_verts)
            clip_txt = (
                f"剪贴板: {self._tcopy_patch.width}×{self._tcopy_patch.height} ({self._tcopy_patch.vertex_count} 点)"
                if self._tcopy_patch is not None
                else "剪贴板: 空"
            )
            status_lbl = QLabel(f"当前已选: {sel_cnt} 格点  |  {clip_txt}")
            status_lbl.setStyleSheet("color:#38BDF8; font-weight:700;" if sel_cnt or self._tcopy_patch else "")
            status_lbl.setWordWrap(True)
            lay.addWidget(status_lbl)

            # 4. 核心操作按钮
            act_row = QHBoxLayout()
            act_row.setSpacing(4)
            b_copy = QPushButton("📋 复制选区")
            b_copy.setToolTip("复制当前地形选区并自动进入粘贴预览模式 (Ctrl+C)")
            b_copy.setProperty("accent", "primary")
            b_copy.setEnabled(sel_cnt > 0)
            b_copy.clicked.connect(self._copy_terrain_selection)
            b_paste = QPushButton("📌 粘贴中..." if self._tcopy_paste_mode else "📌 进入粘贴")
            b_paste.setCheckable(True)
            b_paste.setChecked(self._tcopy_paste_mode)
            b_paste.setEnabled(self._tcopy_patch is not None)
            b_paste.setToolTip("开启后左键点击地图目标位置即可粘贴，可连续粘贴 (Ctrl+V / Esc 退出)")
            b_paste.clicked.connect(self._toggle_terrain_paste_mode)
            b_clr = QPushButton("🧹 清空")
            b_clr.setToolTip("清空当前选区并退出粘贴模式 (Esc)")
            b_clr.clicked.connect(self._clear_terrain_selection)
            act_row.addWidget(b_copy, 1)
            act_row.addWidget(b_paste, 1)
            act_row.addWidget(b_clr)
            lay.addLayout(act_row)

            # 5. 旋转与镜像变换（对称图神器）
            xf_lbl = QLabel(
                f"粘贴变换（旋转 {self._tcopy_rot_steps * 90}°"
                f"{' · 水平镜像' if self._tcopy_flip_x else ''}"
                f"{' · 垂直镜像' if self._tcopy_flip_y else ''}）："
            )
            xf_lbl.setObjectName("Muted")
            lay.addWidget(xf_lbl)
            xf_row = QHBoxLayout()
            xf_row.setSpacing(4)
            b_rot = QPushButton("↻ 旋转90°")
            b_rot.setToolTip("顺时针旋转 90° (快捷键 R)")
            b_rot.setEnabled(self._tcopy_raw_patch is not None)
            b_rot.clicked.connect(self._rotate_terrain_patch_cw)
            b_fx = QPushButton("⇄ 水平镜像")
            b_fx.setEnabled(self._tcopy_raw_patch is not None)
            b_fx.clicked.connect(self._flip_terrain_patch_x)
            b_fy = QPushButton("⇅ 垂直镜像")
            b_fy.setEnabled(self._tcopy_raw_patch is not None)
            b_fy.clicked.connect(self._flip_terrain_patch_y)
            b_rst = QPushButton("↺")
            b_rst.setToolTip("重置旋转与镜像")
            b_rst.setFixedWidth(28)
            b_rst.setEnabled(self._tcopy_raw_patch is not None)
            b_rst.clicked.connect(self._reset_terrain_patch_transform)
            xf_row.addWidget(b_rot, 1)
            xf_row.addWidget(b_fx, 1)
            xf_row.addWidget(b_fy, 1)
            xf_row.addWidget(b_rst)
            lay.addLayout(xf_row)

            # 6. 粘贴图层过滤
            ly_lbl = QLabel("复制/粘贴包含内容：")
            ly_lbl.setObjectName("Muted")
            lay.addWidget(ly_lbl)
            ly_grid = QGridLayout()
            ly_grid.setSpacing(4)
            layer_items = [
                ("height", "高度起伏"),
                ("cliff", "悬崖层高"),
                ("tex", "地表贴图"),
                ("water", "水面"),
                ("flags", "坡道/荒芜/边界"),
                ("wpm", "WPM 通行"),
                ("units", "区域内单位"),
                ("doodads", "区域内装饰物"),
            ]
            for idx_l, (lk, ltxt) in enumerate(layer_items):
                cb = QCheckBox(ltxt)
                cb.setChecked(bool(self._tcopy_layers.get(lk, True)))
                cb.toggled.connect(lambda chk, key=lk: self._tcopy_layers.__setitem__(key, bool(chk)))
                ly_grid.addWidget(cb, idx_l // 2, idx_l % 2)
            lay.addLayout(ly_grid)

        elif self._tool == "region":
            rh = QHBoxLayout()
            lbl = QLabel(f"区域矩形 ({len(self._regions)}) · 拖拽拉框")
            lbl.setObjectName("SectionTitle")
            b_del = QPushButton("🗑 删除")
            b_del.setProperty("accent", "red")
            b_del.clicked.connect(self._delete_selected_region)
            rh.addWidget(lbl)
            rh.addStretch(1)
            rh.addWidget(b_del)
            lay.addLayout(rh)

            self._reg_list = QListWidget()
            self._reg_list.setMaximumHeight(130)
            for i, r in enumerate(self._regions):
                self._reg_list.addItem(f"#{i + 1} {r.name} ({r.left:.0f},{r.bottom:.0f})~({r.right:.0f},{r.top:.0f})")
            if self._selected_region_idx is not None and 0 <= self._selected_region_idx < len(self._regions):
                self._reg_list.setCurrentRow(self._selected_region_idx)
            self._reg_list.currentRowChanged.connect(self._on_pick_region)
            lay.addWidget(self._reg_list)

            rr = QHBoxLayout()
            self._ed_reg_name = QLineEdit(
                self._regions[self._selected_region_idx].name
                if (self._selected_region_idx is not None and 0 <= self._selected_region_idx < len(self._regions))
                else ""
            )
            b_rn = QPushButton("重命名")
            b_rn.setProperty("accent", "primary")
            b_rn.clicked.connect(self._rename_selected_region)
            rr.addWidget(self._ed_reg_name, 1)
            rr.addWidget(b_rn)
            lay.addLayout(rr)

        elif self._tool == "place_doodad":
            dh = QHBoxLayout()
            lbl = QLabel("摆放装饰物 / 树木 / 可破坏物")
            lbl.setObjectName("SectionTitle")
            b_ref_d = QPushButton("刷新")
            b_ref_d.clicked.connect(self.refresh_doodad_catalog)
            dh.addWidget(lbl)
            dh.addStretch(1)
            dh.addWidget(b_ref_d)
            lay.addLayout(dh)

            self._ed_dcat_filter = QLineEdit()
            self._ed_dcat_filter.setPlaceholderText("筛选装饰物 ID / 名称（如 树、岩、箱、火把...）")
            self._ed_dcat_filter.textChanged.connect(self._fill_doodad_catalog_list)
            lay.addWidget(self._ed_dcat_filter)

            self._dcat_list = QListWidget()
            self._dcat_list.setMaximumHeight(130)
            self._dcat_list.itemClicked.connect(self._on_pick_catalog_doodad)
            lay.addWidget(self._dcat_list)
            self._fill_doodad_catalog_list()

            dr1 = QHBoxLayout()
            self._ed_pdid = QLineEdit(self._place_did)
            self._ed_pdid.setFixedWidth(56)
            self._ed_pdid.textChanged.connect(lambda s: (setattr(self, "_place_did", s), self._sync_place_preview()))
            self._ed_pdvar = QLineEdit(self._place_dvar)
            self._ed_pdvar.setFixedWidth(44)
            self._ed_pdvar.textChanged.connect(lambda s: (setattr(self, "_place_dvar", s), self._sync_place_preview()))
            dr1.addWidget(QLabel("ID:"))
            dr1.addWidget(self._ed_pdid)
            dr1.addWidget(QLabel("变体:"))
            dr1.addWidget(self._ed_pdvar)
            dr1.addStretch(1)
            lay.addLayout(dr1)

            dr2 = QHBoxLayout()
            self._ed_pdang = QLineEdit(self._place_dang)
            self._ed_pdang.textChanged.connect(lambda s: (setattr(self, "_place_dang", s), self._sync_place_preview()))
            self._ed_pdsc = QLineEdit(self._place_dsc)
            self._ed_pdsc.textChanged.connect(lambda s: (setattr(self, "_place_dsc", s), self._sync_place_preview()))
            dr2.addWidget(QLabel("朝向°:"))
            dr2.addWidget(self._ed_pdang)
            dr2.addWidget(QLabel("缩放:"))
            dr2.addWidget(self._ed_pdsc)
            lay.addLayout(dr2)

            chk_drand = QCheckBox("🎲 随机变体 / 朝向 / 缩放 (0.85~1.15)")
            chk_drand.setChecked(self._place_d_rand)
            chk_drand.toggled.connect(lambda v: setattr(self, "_place_d_rand", bool(v)))
            lay.addWidget(chk_drand)

            dm_row = QHBoxLayout()
            dm_row.setSpacing(4)
            dm_row.addWidget(QLabel("模式:"))
            cmb_dmode = QComboBox()
            for mk, ml in (
                ("single", "📍 单点精放"),
                ("brush", "🌲 森林撒点刷"),
                ("line", "📏 沿线排布"),
                ("ring", "⭕ 环形阵列"),
                ("grid", "▦ 矩阵网格"),
                ("erase", "🧹 橡皮擦"),
            ):
                cmb_dmode.addItem(ml, mk)
            cur_mi = max(0, cmb_dmode.findData(self._doodad_place_mode))
            cmb_dmode.setCurrentIndex(cur_mi)
            cmb_dmode.currentIndexChanged.connect(
                lambda _i, c=cmb_dmode: self._set_doodad_place_mode(str(c.currentData() or "single"))
            )
            dm_row.addWidget(cmb_dmode, 1)
            dm_row.addWidget(QLabel("间距:"))
            cmb_dsp = QComboBox()
            for sp in (80, 128, 160, 200, 256, 320):
                cmb_dsp.addItem(str(sp), float(sp))
            cur_si = max(0, cmb_dsp.findData(float(self._doodad_spacing)))
            cmb_dsp.setCurrentIndex(cur_si)
            cmb_dsp.setFixedWidth(68)
            cmb_dsp.setToolTip("撒点防重叠间距 / 沿线、环形、矩阵排布间距（世界单位）")
            cmb_dsp.currentIndexChanged.connect(
                lambda _i, c=cmb_dsp: setattr(self, "_doodad_spacing", float(c.currentData() or 160.0))
            )
            dm_row.addWidget(cmb_dsp)
            lay.addLayout(dm_row)

        elif self._tool == "select_unit":
            sel_u = len(self._selected_unit_idxs)
            sel_d = len(self._selected_doodad_idxs)
            lbl = QLabel(f"✨ 群组高级变换（已选 {sel_u} 单 / {sel_d} 饰）")
            lbl.setObjectName("SectionTitle")
            lay.addWidget(lbl)

            hint = QLabel("提示：空地框选多对象 / Ctrl+PgUp·PgDn 升降 Z 高度")
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            lay.addWidget(hint)

            chk_keep_z = QCheckBox("⛰ 复制 / 移动 / 变换保持原 Z 高度")
            chk_keep_z.setChecked(self._keep_height_on_copy)
            chk_keep_z.setToolTip("勾选后，Ctrl+C/V 复制、拖拽移动、镜像与对称克隆均保留物体原有高度 Z（不强制重置到地面）")
            chk_keep_z.toggled.connect(lambda v: setattr(self, "_keep_height_on_copy", bool(v)))
            lay.addWidget(chk_keep_z)

            grid = QGridLayout()
            grid.setSpacing(4)
            btn_css = "QPushButton { padding: 4px 5px; font-size: 11px; }"

            def _mk(txt: str, tip: str, cb) -> QPushButton:
                b = QPushButton(txt)
                b.setToolTip(tip)
                b.setStyleSheet(btn_css)
                b.clicked.connect(cb)
                return b

            # Row 0: 镜像翻转与对称克隆
            grid.addWidget(_mk("↔ 水平镜像", "以群组中心左右翻转（< 变 >，同步镜像朝向）", lambda: self._apply_selection_transform("mirror_x")), 0, 0)
            grid.addWidget(_mk("↕ 垂直镜像", "以群组中心上下翻转（同步镜像朝向）", lambda: self._apply_selection_transform("mirror_y")), 0, 1)
            b_clone = _mk("🪞 对称克隆 ▾", "以地图中心对称克隆（对战/MOBA 地图神器）", self._popup_mirror_clone_menu)
            grid.addWidget(b_clone, 0, 2)

            # Row 1: 整体旋转
            grid.addWidget(_mk("⟲ 左转90°", "绕群组质心逆时针旋转 90°（同步转朝向）", lambda: self._apply_selection_transform("rot_90")), 1, 0)
            grid.addWidget(_mk("⟳ 右转90°", "绕群组质心顺时针旋转 90°（同步转朝向）", lambda: self._apply_selection_transform("rot_-90")), 1, 1)
            grid.addWidget(_mk("↻ 旋转角度", "绕群组质心旋转自定义角度（如 45° / 180°）", lambda: self._apply_selection_transform("rot_custom")), 1, 2)

            # Row 2: 间距缩放与对齐分布
            grid.addWidget(_mk("⤡ 聚拢0.8×", "保持队形不变，将群组间距缩小为 0.8 倍", lambda: self._apply_selection_transform("scale_0.8")), 2, 0)
            grid.addWidget(_mk("⤢ 散开1.25×", "保持队形不变，将群组间距扩大为 1.25 倍", lambda: self._apply_selection_transform("scale_1.25")), 2, 1)
            b_align = _mk("📏 对齐分布 ▾", "水平/垂直对齐、等距分布、吸附 64/128 格点", self._popup_align_menu)
            grid.addWidget(b_align, 2, 2)

            # Row 3: 编队与朝向
            grid.addWidget(_mk("▦ 排成方阵", "将选中对象整齐排列成矩形军阵", lambda: self._apply_selection_transform("form_grid")), 3, 0)
            grid.addWidget(_mk("⭕ 围成圆环", "将选中对象均匀围成一圈并面向圆心", lambda: self._apply_selection_transform("form_ring")), 3, 1)
            b_face = _mk("🧭 朝向微调 ▾", "面向/背向中心、随机自然抖动、重新贴地", self._popup_orient_menu)
            grid.addWidget(b_face, 3, 2)

            # Row 4: 批量属性操作
            grid.addWidget(_mk("🏷 批量换ID", "一键替换选中单位或装饰物的类型 ID", lambda: self._apply_selection_transform("batch_replace_id")), 4, 0)
            grid.addWidget(_mk("🚩 批量换玩家", "一键修改选中单位的所属玩家/中立阵营", lambda: self._apply_selection_transform("batch_owner")), 4, 1)
            grid.addWidget(_mk("📋 复制选区", "复制选中对象 (Ctrl+C)，按 Ctrl+V 粘贴到鼠标处", self.copy_selected), 4, 2)

            # Row 5: 批量缩放 / 批量朝向 / 批量设高度
            grid.addWidget(_mk("🔍 批量缩放 ▾", "批量放大/缩小/统一设置模型缩放或随机缩放", self._popup_batch_scale_menu), 5, 0)
            grid.addWidget(_mk("🧭 批量朝向", "一键将选中对象统一设为指定朝向角度", lambda: self._apply_selection_transform("batch_angle")), 5, 1)
            grid.addWidget(_mk("⛰ 批量设Z", "一键将选中对象统一设为指定 Z 高度", lambda: self._apply_selection_transform("batch_z")), 5, 2)

            lay.addLayout(grid)

        elif self._tool == "place_unit":
            uh = QHBoxLayout()
            lbl = QLabel("摆放单位（跟随物编收纳）")
            lbl.setObjectName("SectionTitle")
            b_ref = QPushButton("刷新物编")
            b_ref.clicked.connect(self.sync_object_catalogs)
            uh.addWidget(lbl)
            uh.addStretch(1)
            uh.addWidget(b_ref)
            lay.addLayout(uh)

            self._ed_ucat_filter = QLineEdit()
            self._ed_ucat_filter.setPlaceholderText("筛选单位 ID、名称或文件夹...")
            self._ed_ucat_filter.textChanged.connect(self._fill_unit_catalog_list)
            lay.addWidget(self._ed_ucat_filter)

            self._ucat_tree = QTreeWidget()
            self._ucat_tree.setHeaderHidden(True)
            self._ucat_tree.setIndentation(14)
            self._ucat_tree.setRootIsDecorated(True)
            self._ucat_tree.setMinimumHeight(140)
            self._ucat_tree.setMaximumHeight(220)
            self._ucat_tree.itemClicked.connect(self._on_pick_catalog_unit)
            lay.addWidget(self._ucat_tree)
            self._fill_unit_catalog_list()

            r1 = QHBoxLayout()
            self._ed_puid = QLineEdit(self._place_uid)
            self._ed_puid.setFixedWidth(56)
            self._ed_puid.textChanged.connect(lambda s: (setattr(self, "_place_uid", s), self._sync_place_preview()))
            self._cmb_powner = QComboBox()
            self._cmb_powner.addItems([o[1] for o in UNIT_OWNER_OPTIONS])
            self._cmb_powner.setCurrentText(self._place_owner)
            self._cmb_powner.currentTextChanged.connect(lambda s: (setattr(self, "_place_owner", s), self._sync_place_preview()))
            r1.addWidget(QLabel("ID:"))
            r1.addWidget(self._ed_puid)
            r1.addWidget(self._cmb_powner, 1)
            lay.addLayout(r1)

            r2 = QHBoxLayout()
            self._ed_pang = QLineEdit(self._place_ang)
            self._ed_pang.textChanged.connect(lambda s: (setattr(self, "_place_ang", s), self._sync_place_preview()))
            self._ed_psc = QLineEdit(self._place_sc)
            self._ed_psc.textChanged.connect(lambda s: (setattr(self, "_place_sc", s), self._sync_place_preview()))
            r2.addWidget(QLabel("朝向°:"))
            r2.addWidget(self._ed_pang)
            r2.addWidget(QLabel("缩放:"))
            r2.addWidget(self._ed_psc)
            lay.addLayout(r2)

        lay.addStretch(1)

    def _select_tex_idx(self, idx: int) -> None:
        self._tex_idx = idx
        self._rebuild_tool_options()



    def _load_object_unit_folders(self) -> Tuple[List[str], Dict[str, str]]:
        """读取物编编辑器保存的 .war3py_object_folders.json 中当前地图单位分类的文件夹收纳结构。"""
        cfg = self.get_cfg()
        if not cfg.project_dir:
            return [], {}
        fp = cfg.project_path / ".war3py_object_folders.json"
        if not fp.is_file():
            return [], {}
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return [], {}
            mkey = cfg.map_name or "_default"
            m_dict = data.get(mkey) or data.get("_default") or {}
            if not isinstance(m_dict, dict):
                return [], {}
            u_dict = m_dict.get("unit") or {}
            if not isinstance(u_dict, dict):
                return [], {}
            folders = [str(f) for f in (u_dict.get("folders") or []) if str(f).strip()]
            assign = {str(k): str(v) for k, v in (u_dict.get("assign") or {}).items()}
            return folders, assign
        except Exception:
            return [], {}

    def _fill_unit_catalog_list(self) -> None:
        if not hasattr(self, "_ucat_tree"):
            return
        q = self._ed_ucat_filter.text().strip().lower() if hasattr(self, "_ed_ucat_filter") else ""
        # 记住用户当前展开的文件夹状态
        expanded_folders: set[str] = set()
        had_items = self._ucat_tree.topLevelItemCount() > 0
        for idx in range(self._ucat_tree.topLevelItemCount()):
            top = self._ucat_tree.topLevelItem(idx)
            if top is not None and top.isExpanded():
                meta = top.data(0, Qt.ItemDataRole.UserRole)
                if isinstance(meta, tuple) and meta[0] == "folder":
                    expanded_folders.add(str(meta[1]))

        self._ucat_tree.clear()
        folders, assign = self._load_object_unit_folders()

        custom_entries = [(uid, uname) for uid, uname, is_c in self._unit_catalog if is_c]
        builtin_entries = [(uid, uname) for uid, uname, is_c in self._unit_catalog if not is_c]

        folder_items: Dict[str, QTreeWidgetItem] = {}
        folder_counts: Dict[str, int] = {fn: 0 for fn in folders}
        for fn in folders:
            fit = QTreeWidgetItem([f"📁 {fn}"])
            fit.setData(0, Qt.ItemDataRole.UserRole, ("folder", fn))
            fnt = fit.font(0)
            fnt.setBold(True)
            fit.setFont(0, fnt)
            fit.setForeground(0, QColor("#FBBF24"))
            self._ucat_tree.addTopLevelItem(fit)
            folder_items[fn] = fit

        ungrouped_custom: List[Tuple[str, str]] = []
        for uid, uname in custom_entries:
            fn = assign.get(uid)
            in_fld = bool(fn and fn in folder_items)
            if q and (q not in uid.lower()) and (q not in uname.lower()) and (not in_fld or q not in str(fn).lower()):
                continue
            if in_fld and fn is not None:
                it = QTreeWidgetItem([f"★ [{uid}] {uname}"])
                it.setData(0, Qt.ItemDataRole.UserRole, ("unit", uid))
                folder_items[fn].addChild(it)
                folder_counts[fn] += 1
            else:
                ungrouped_custom.append((uid, uname))

        # 刷新每个文件夹计数；搜索时隐藏空文件夹，默认若自定义单位较多则折叠以便快速浏览分组
        default_expand = bool(q) or (len(custom_entries) <= 12)
        for fn, fit in list(folder_items.items()):
            cnt = folder_counts[fn]
            if q and cnt == 0:
                idx_rm = self._ucat_tree.indexOfTopLevelItem(fit)
                if idx_rm >= 0:
                    self._ucat_tree.takeTopLevelItem(idx_rm)
                continue
            fit.setText(0, f"📁 {fn} ({cnt})")
            if q:
                fit.setExpanded(True)
            elif had_items:
                fit.setExpanded(fn in expanded_folders)
            else:
                fit.setExpanded(default_expand)

        for uid, uname in ungrouped_custom:
            it = QTreeWidgetItem([f"★ [{uid}] {uname}"])
            it.setData(0, Qt.ItemDataRole.UserRole, ("unit", uid))
            self._ucat_tree.addTopLevelItem(it)

        # 原版常用单位收拢在单独折叠分组中，不干扰自定义物编分组
        matched_builtin = [
            (uid, uname) for uid, uname in builtin_entries
            if (not q) or (q in uid.lower()) or (q in uname.lower()) or (q in "原版常用单位")
        ]
        if matched_builtin:
            bf_key = "__builtin__"
            bf = QTreeWidgetItem([f"📁 原版常用单位 ({len(matched_builtin)})"])
            bf.setData(0, Qt.ItemDataRole.UserRole, ("folder", bf_key))
            fnt = bf.font(0)
            fnt.setBold(True)
            bf.setFont(0, fnt)
            bf.setForeground(0, QColor("#94A3B8"))
            self._ucat_tree.addTopLevelItem(bf)
            for uid, uname in matched_builtin:
                it = QTreeWidgetItem([f"[{uid}] {uname}"])
                it.setData(0, Qt.ItemDataRole.UserRole, ("unit", uid))
                bf.addChild(it)
            if q:
                bf.setExpanded(True)
            elif had_items:
                bf.setExpanded(bf_key in expanded_folders)
            else:
                bf.setExpanded(not custom_entries)

    def _on_pick_catalog_unit(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        meta = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(meta, tuple) and meta[0] == "folder":
            item.setExpanded(not item.isExpanded())
            return
        uid = meta[1] if (isinstance(meta, tuple) and meta[0] == "unit") else (meta if isinstance(meta, str) else "")
        if uid:
            self._place_uid = uid
            if hasattr(self, "_ed_puid"):
                self._ed_puid.setText(uid)
            if self._tool != "place_unit":
                self._set_tool("place_unit")
            self._sync_place_preview()

    # ── 数据加载与物编元信息同步 ─────────────────────────────────────────────
    def refresh_unit_catalog(self) -> None:
        cfg = self.get_cfg()
        catalog: List[Tuple[str, str, bool]] = []
        name_map: Dict[str, str] = {}
        meta_map: Dict[str, Dict[str, str]] = {}
        seen: set[str] = set()

        base_units = load_base_templates(cfg.tools_path, "unit")
        mpq_units = self._asset_loader.get_unit_slk() if self._asset_loader is not None else {}

        if cfg.project_dir and cfg.map_name and ((cfg.map_lni_dir / "objects").is_dir() or (cfg.map_lni_dir / "table").is_dir()):
            for e in load_map_objects(cfg.map_lni_dir, "unit"):
                pid = e.parent_id or e.obj_id
                pb = base_units.get(pid, {})
                ms = mpq_units.get(pid, {})
                dname = e.display_name(base_units)
                if dname == e.obj_id and ms.get("name"):
                    dname = ms["name"]
                catalog.append((e.obj_id, dname, True))
                name_map[e.obj_id] = dname
                def _ef(key: str) -> str:
                    raw_val = e.fields.get(key)
                    return unquote_lni_value(str(raw_val)) if raw_val is not None else ""

                meta_map[e.obj_id] = {
                    **ms,
                    "file": _ef("file") or (pb.get("file") or ms.get("file") or "").strip('"'),
                    "art": _ef("Art") or _ef("art") or (pb.get("art") or ms.get("art") or "").strip('"'),
                    "model_scale": _ef("modelScale") or str(pb.get("modelscale") or ms.get("model_scale") or "1.0"),
                    "parent_id": pid,
                    "anim_props": (_ef("animProps") or (pb.get("animprops") or ms.get("anim_props") or "").strip('"')).lower(),
                    "move_height": _ef("moveHeight") or str(ms.get("move_height") or "0"),
                    "path_tex": _ef("pathTex") or (ms.get("path_tex") or "").strip('"'),
                }
                for field, key in (
                    ("red", "red"), ("green", "green"), ("blue", "blue"),
                    ("maxPitch", "max_pitch"), ("maxRoll", "max_roll"),
                    ("unitShadow", "unit_shadow"), ("buildingShadow", "building_shadow"),
                    ("shadowW", "shadow_w"), ("shadowH", "shadow_h"),
                    ("shadowX", "shadow_x"), ("shadowY", "shadow_y"),
                    ("shadowOnWater", "shadow_on_water"), ("isbldg", "is_bldg"),
                    ("collision", "collision"),
                ):
                    if field in e.fields:
                        meta_map[e.obj_id][key] = _ef(field)
                seen.add(e.obj_id)

        for uid, uname in BUILTIN_QUICK_UNITS:
            if uid not in seen:
                catalog.append((uid, uname, False))
                name_map[uid] = uname
                seen.add(uid)

        # 以真实 MPQ SLK（836 条）与预置模板双向校对补全，确保模型路径、缩放、飞行高度与通行贴图 100% 准确
        all_base_ids = list(base_units.keys()) + [u for u in mpq_units.keys() if u not in base_units]
        for uid in all_base_ids:
            bmap = base_units.get(uid, {})
            ms = mpq_units.get(uid, {})
            if uid not in name_map:
                name_map[uid] = bmap.get("name") or ms.get("name") or uid
            if uid not in meta_map:
                meta_map[uid] = {
                    **ms,
                    "file": (bmap.get("file") or ms.get("file") or "").strip('"'),
                    "art": (bmap.get("art") or ms.get("art") or "").strip('"'),
                    "model_scale": str(bmap.get("modelscale") or ms.get("model_scale") or "1.0"),
                    "parent_id": uid,
                    "anim_props": (bmap.get("animprops") or ms.get("anim_props") or "").strip('"').lower(),
                    "move_height": str(ms.get("move_height") or "0"),
                    "path_tex": (ms.get("path_tex") or "").strip('"'),
                }

        self._unit_catalog = catalog
        self._unit_name_map = name_map
        self._unit_meta_map = meta_map
        if hasattr(self, "gl_view"):
            self.gl_view._unit_name_map = name_map
            self.gl_view._unit_meta_map = meta_map
            self.gl_view._invalidate_obj_wpm_overlay()
        if self._tool in ("place_unit", "select_unit"):
            self._fill_unit_catalog_list()

    def refresh_doodad_catalog(self) -> None:
        slk = dict(self._asset_loader.get_doodad_catalog())
        cat: List[Tuple[str, str, str]] = []
        nmap: Dict[str, str] = {}
        seen: set[str] = set()

        # 优先合并地图 table/doodad.ini 与 table/destructable.ini 中的自定义装饰物/可破坏物
        cfg = self.get_cfg()
        if cfg.project_dir and cfg.map_name and ((cfg.map_lni_dir / "objects").is_dir() or (cfg.map_lni_dir / "table").is_dir()):
            for kind_key in ("doodad", "destructable"):
                for e in load_map_objects(cfg.map_lni_dir, kind_key):
                    pid = e.parent_id or e.obj_id
                    base_info = dict(slk.get(pid, {}))
                    def _df(key: str) -> str:
                        raw_val = e.fields.get(key)
                        return unquote_lni_value(str(raw_val)) if raw_val is not None else ""

                    nm = _df("Name") or _df("name") or base_info.get("name") or e.obj_id
                    merged = dict(base_info)
                    merged["name"] = nm
                    merged["kind"] = kind_key
                    if e.fields.get("file"):
                        merged["file"] = _df("file")
                    if e.fields.get("defScale"):
                        merged["def_scale"] = _df("defScale")
                    if e.fields.get("pathTex"):
                        merged["path_tex"] = _df("pathTex")
                    for field, key in (("maxPitch", "max_pitch"), ("maxRoll", "max_roll"),
                                       ("walkable", "walkable"), ("shadow", "shadow")):
                        if field in e.fields:
                            merged[key] = _df(field)
                    if kind_key == "destructable":
                        for channel in "RGB":
                            key = "color" + channel
                            if key in e.fields:
                                merged["color_" + channel.lower()] = _df(key)
                        merged["vert_colors"] = ",".join(merged.get("color_" + c, "255") for c in "rgb")
                    elif any(field.startswith("vert") for field in e.fields):
                        colors = (merged.get("vert_colors") or "255,255,255").split(";")
                        for i in range(10):
                            channels = colors[min(i, len(colors)-1)].split(",")
                            if len(channels) != 3:
                                channels = ["255"] * 3
                            for j, channel in enumerate("RGB"):
                                key = f"vert{channel}{i+1:02d}"
                                if key in e.fields:
                                    channels[j] = _df(key)
                            if i == len(colors):
                                colors.append(",".join(channels))
                            else:
                                colors[i] = ",".join(channels)
                        merged["vert_colors"] = ";".join(colors)
                    if e.fields.get("numVar"):
                        merged["num_var"] = _df("numVar")
                    if e.fields.get("texID"):
                        merged["tex_id"] = _df("texID")
                    if e.fields.get("texFile"):
                        tf = _df("texFile")
                        merged["tex_file"] = f"{tf}.blp" if (tf and not tf.lower().endswith(".blp")) else tf
                    slk[e.obj_id] = merged
                    if e.obj_id not in seen:
                        cat.append((e.obj_id, f"★ {nm}", kind_key))
                        nmap[e.obj_id] = nm
                        seen.add(e.obj_id)

        for did, label, kind in BUILTIN_QUICK_DOODADS:
            if did not in seen:
                cat.append((did, label, kind))
                nmap[did] = label
                seen.add(did)
        for did, info in slk.items():
            if did not in seen:
                nm = info.get("name") or did
                cat.append((did, nm, info.get("kind", "doodad")))
                nmap[did] = nm
                seen.add(did)
        self._doodad_catalog = cat
        self._doodad_name_map = nmap
        self._doodad_meta_map = slk
        if hasattr(self, "gl_view"):
            self.gl_view.set_doodads(self._doodads, slk, reset_pose_cache=True)
        if self._tool == "place_doodad":
            self._fill_doodad_catalog_list()

    def sync_object_catalogs(self) -> None:
        """实时同步最新物编（单位/装饰物/可破坏物）到地形编辑器目录、大纲名称与 3D 模型渲染。"""
        self.refresh_unit_catalog()
        self.refresh_doodad_catalog()
        for u in self._units:
            if u.type_id in self._unit_name_map:
                u.name_hint = self._unit_name_map[u.type_id]
        self._refresh_unit_tree()
        if hasattr(self, "gl_view"):
            self.gl_view.update()
        self._disk_snapshot = self._compute_disk_snapshot()
        self._asset_snapshot, _adirs = self._scan_external_assets()
        self._sync_file_watcher(asset_dirs=_adirs)

    def _fill_doodad_catalog_list(self) -> None:
        if not hasattr(self, "_dcat_list"):
            return
        q = self._ed_dcat_filter.text().strip().lower() if hasattr(self, "_ed_dcat_filter") else ""
        self._dcat_list.clear()
        shown = 0
        for did, dname, kind in self._doodad_catalog:
            if q and q not in did.lower() and q not in dname.lower():
                continue
            icon_s = "🌲" if kind == "destructable" else "🪨"
            it = QListWidgetItem(f"{icon_s} [{did}] {dname}")
            it.setData(Qt.ItemDataRole.UserRole, did)
            self._dcat_list.addItem(it)
            shown += 1
            if not q and shown >= 80:
                break

    def _on_pick_catalog_doodad(self, item: QListWidgetItem) -> None:
        did = item.data(Qt.ItemDataRole.UserRole)
        if did:
            self._place_did = did
            if hasattr(self, "_ed_pdid"):
                self._ed_pdid.setText(did)
            self._sync_place_preview()

    def _watched_terrain_files(self) -> List[Path]:
        cfg = self.get_cfg()
        files: List[Path] = []
        if cfg.project_dir:
            files.append(cfg.project_path / ".war3py_scene_folders.json")
            files.append(cfg.project_path / ".war3py_object_folders.json")
        if cfg.project_dir and cfg.map_name:
            map_dir = cfg.map_lni_dir / "map"
            for base in (cfg.project_path / "assets", cfg.map_lni_dir / "resource"):
                files.extend(base / "d4_pbr" / name for name in (
                    "d4_biomes.json", "d4_world_splat.png", "d4_glb_overrides.json", "d4_grass_patches.json"))
            for fname in (
                "war3map.w3e",
                "war3map.w3i",
                "war3map.wpm",
                "war3map.shd",
                "war3mapUnits.doo",
                "war3map.doo",
                "war3map.w3r",
            ):
                files.append(map_dir / fname)
            # 同时监听物编目录，物编改名/换模型/调缩放后地形页即时生效
            for cat_k, ini_n in (("unit", "unit.ini"), ("doodad", "doodad.ini"), ("destructable", "destructable.ini")):
                files.append(cfg.map_lni_dir / "objects" / f"{cat_k}.json")
                files.append(cfg.map_lni_dir / "table" / ini_n)
        return files

    def _scan_external_assets(self) -> Tuple[Dict[str, Tuple[int, int]], List[str]]:
        """高速扫描项目 assets/、src/assets/ 与地图 resource/ 下的全部模型与贴图资源及子目录。"""
        cfg = self.get_cfg()
        snap: Dict[str, Tuple[int, int]] = {}
        dirs: List[str] = []
        if not (cfg.project_dir and cfg.map_name):
            return snap, dirs
        asset_exts = {".mdx", ".mdl", ".blp", ".tga", ".png", ".jpg", ".jpeg", ".dds", ".glb"}
        roots = [
            cfg.project_path / "assets",
            cfg.project_path / "src" / "assets",
            cfg.map_lni_dir / "resource",
        ]
        seen_dirs: set[str] = set()
        for root in roots:
            if not root.is_dir():
                continue
            stack: List[str] = [str(root)]
            while stack:
                cur_d = stack.pop()
                if cur_d in seen_dirs:
                    continue
                seen_dirs.add(cur_d)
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
                                if ext.lower() in asset_exts:
                                    try:
                                        st = ent.stat(follow_symlinks=False)
                                        snap[ent.path] = (st.st_mtime_ns, st.st_size)
                                    except OSError:
                                        continue
                except OSError:
                    continue
        return snap, dirs

    def _compute_disk_snapshot(self) -> Dict[str, Tuple[int, int]]:
        snap: Dict[str, Tuple[int, int]] = {}
        for p in self._watched_terrain_files():
            try:
                if p.is_file():
                    st = p.stat()
                    snap[str(p)] = (st.st_mtime_ns, st.st_size)
            except OSError:
                continue
        return snap

    def _sync_file_watcher(self, asset_dirs: Optional[List[str]] = None) -> None:
        cfg = self.get_cfg()
        want_dirs: set[str] = set()
        want_files: set[str] = set()
        if cfg.project_dir and cfg.project_path.is_dir():
            want_dirs.add(str(cfg.project_path))
        if cfg.project_dir and cfg.map_name:
            for d in (
                cfg.project_path / "assets",
                cfg.project_path / "src" / "assets",
                cfg.map_lni_dir,
                cfg.map_lni_dir / "map",
                cfg.map_lni_dir / "objects",
                cfg.map_lni_dir / "table",
                cfg.map_lni_dir / "resource",
            ):
                if d.is_dir():
                    want_dirs.add(str(d))
            if asset_dirs is None:
                _, asset_dirs = self._scan_external_assets()
            want_dirs.update(asset_dirs)
        for p in self._watched_terrain_files():
            if p.is_file():
                want_files.add(str(p))

        # 增量 diff 更新 OS 目录/文件监听句柄，避免每次文件变动重建全部句柄
        old_dirs = set(self._fs_watcher.directories())
        rem_dirs = list(old_dirs - want_dirs)
        add_dirs = list(want_dirs - old_dirs)
        if rem_dirs:
            self._fs_watcher.removePaths(rem_dirs)
        if add_dirs:
            self._fs_watcher.addPaths(add_dirs)

        old_files = set(self._fs_watcher.files())
        rem_files = list(old_files - want_files)
        add_files = list(want_files - old_files)
        if rem_files:
            self._fs_watcher.removePaths(rem_files)
        if add_files:
            self._fs_watcher.addPaths(add_files)

    def _on_fs_event(self, _path: str) -> None:
        self._ext_debounce_timer.start()

    def _poll_external_changes(self) -> None:
        if not self.isVisible():
            return
        # 鼠标正在画笔拖拽或旋转视角时跳过磁盘轮询，确保 3D 交互零微卡顿
        if self._stroke_pushed or QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return
        self._asset_poll_tick = (self._asset_poll_tick + 1) % 4
        # QFileSystemWatcher 已实时捕获目录事件，全目录美术资产轮询兜底每 6 秒（4*1.5s）执行一次即可
        self._check_external_changes(scan_assets=(self._asset_poll_tick == 0))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._check_external_changes(scan_assets=True)

    def _check_external_changes(self, scan_assets: bool = True) -> bool:
        """检测磁盘地形/地图文件与外部模型/贴图资源（.mdx/.mdl/.blp/.tga/.png 等）是否被外部修改。"""
        cfg = self.get_cfg()
        if not (cfg.project_dir and cfg.map_name):
            return False

        # 1. 先检测模型/贴图等美术资源变更：无损原地热刷新 GPU 缓存，不重置镜头也不影响未保存地形编辑
        asset_changed = False
        asset_dirs: Optional[List[str]] = None
        if scan_assets:
            cur_assets, asset_dirs = self._scan_external_assets()
            if cur_assets != self._asset_snapshot:
                changed_assets = [
                    k for k in (set(cur_assets.keys()) | set(self._asset_snapshot.keys()))
                    if cur_assets.get(k) != self._asset_snapshot.get(k)
                ]
                self._asset_snapshot = cur_assets
                asset_changed = bool(changed_assets)
                if asset_changed:
                    if any("d4_pbr" in Path(p).parts and p.lower().endswith(".dds") for p in changed_assets):
                        self.gl_view._release_d4_textures()
                    include_terrain_tex = any(
                        any(tag in p.lower() for tag in ("terrainart", "cliff", "water"))
                        for p in changed_assets
                    )
                    self._asset_loader.invalidate_resource_caches()
                    self.gl_view.invalidate_asset_caches(include_terrain_tex=include_terrain_tex)
                    names = sorted({Path(p).name for p in changed_assets})
                    preview = ", ".join(names[:4]) + ("..." if len(names) > 4 else "")
                    self.on_log("INFO", f"检测到外部更新了模型/贴图资源（{preview}），已实时热重载 3D 视口。")

        current = self._compute_disk_snapshot()
        if current == self._disk_snapshot:
            if asset_changed:
                self._sync_file_watcher(asset_dirs=asset_dirs)
            return asset_changed

        changed_paths = [
            k for k in (set(current.keys()) | set(self._disk_snapshot.keys()))
            if current.get(k) != self._disk_snapshot.get(k)
        ]
        self._sync_file_watcher(asset_dirs=asset_dirs)

        obj_catalog_names = {
            "unit.json", "doodad.json", "destructable.json",
            "unit.ini", "doodad.ini", "destructable.ini",
            ".war3py_object_folders.json",
        }
        changed_names = {Path(p).name for p in changed_paths}
        if changed_names and changed_names.issubset(obj_catalog_names):
            # 仅物编变更：无损即时同步单位/装饰物目录、大纲名与 3D 模型（即使地形有未保存编辑也安全）
            self.sync_object_catalogs()
            preview = ", ".join(sorted(changed_names)[:4])
            self.on_log("INFO", f"检测到物编已更新（{preview}），已实时同步至地形与单位目录。")
            return True

        if not self._dirty:
            scene_only_names = {"war3mapUnits.doo", "war3map.doo", "war3map.w3r", ".war3py_scene_folders.json"}
            if self._w3e is not None and changed_names and changed_names.issubset(scene_only_names):
                self._reload_scene_objects_only()
            else:
                self.reload(force=True, preserve_camera=True)
            names = sorted(changed_names)
            preview = ", ".join(names[:4]) + ("..." if len(names) > 4 else "")
            self.on_log("INFO", f"检测到外部修改了地形/单位文件（{preview}），已自动实时刷新。")
            return True

        self._external_conflict = True
        self._disk_snapshot = current
        self.ext_change_bar.show()
        self._set_dirty(True)
        self.on_log("WARN", "检测到磁盘地形/地图文件已被外部修改，但本地有未同步编辑，请选择重新加载或谨慎保存。")
        return True

    def _on_accept_external_reload(self) -> None:
        self.reload(force=True)
        self.on_log("OK", "已放弃本地未保存地形修改，并从磁盘重新加载最新地形。")

    def _on_ignore_external_change(self) -> None:
        self.ext_change_bar.hide()

    def _reload_scene_objects_only(self) -> None:
        """轻量热重载单位/装饰物/区域/场景分组（保留当前 3D 镜头位置与地形 GPU 纹理，零闪烁）。"""
        cfg = self.get_cfg()
        lni_dir = cfg.map_lni_dir
        self._units = load_units_doo(lni_dir / "map" / "war3mapUnits.doo")
        self._doodads = load_doodads_doo(lni_dir / "map" / "war3map.doo")
        self._reset_creation_ids()
        self._regions = load_w3r(lni_dir / "map" / "war3map.w3r")
        self._load_scene_folders()
        self._selected_unit_idx = None
        self._selected_doodad_idx = None
        self._selected_region_idx = None
        self._selected_unit_idxs.clear()
        self._selected_doodad_idxs.clear()
        self.gl_view._units = self._units
        self.gl_view._regions = self._regions
        self.gl_view._sync_anim_timer()
        self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
        self.gl_view.set_selection(None, None, doodad_idx=None, unit_idxs=set(), doodad_idxs=set())
        self.gl_view._minimap_dirty = True
        self.gl_view.update()
        self._refresh_unit_tree()
        self._sync_selected_unit_fields()
        self._disk_snapshot = self._compute_disk_snapshot()
        self._asset_snapshot, _adirs = self._scan_external_assets()
        self._sync_file_watcher(asset_dirs=_adirs)

    def reload(self, force: bool = False, preserve_camera: bool = False) -> None:
        if self._dirty and not force:
            return
        old_size = (self._w3e.grid_w, self._w3e.grid_h, self._w3e.center_x, self._w3e.center_y) if self._w3e is not None else None
        self._external_conflict = False
        self.ext_change_bar.hide()
        cfg = self.get_cfg()
        lni_dir = cfg.map_lni_dir
        w3e_path = lni_dir / "map" / "war3map.w3e"
        if self._tool == "grass":
            self._stroke_pushed = False
            self._last_stroke_grid = None
        self._grass = GrassPatchStore()
        self._refresh_grass()
        if not (cfg.project_dir and cfg.map_name and w3e_path.is_file()):
            self.warn_bar.show()
            self._w3e = None
            self._units = []
            self._doodads = []
            self._reset_creation_ids()
            self._regions = []
            self.gl_view.set_scene(None, [], [], {}, {}, self._asset_loader)
            self._reload_re_scenes()
            self._sync_d4_tool()
            self.gl_view.set_doodads([], {})
            self._refresh_unit_tree()
            self._set_dirty(False)
            self._disk_snapshot = self._compute_disk_snapshot()
            self._asset_snapshot, _adirs = self._scan_external_assets()
            self._sync_file_watcher(asset_dirs=_adirs)
            return

        self.warn_bar.hide()
        try:
            self._w3e = load_w3e(w3e_path)
        except Exception as exc:
            self.on_log("ERROR", f"读取 war3map.w3e 失败: {exc}")
            self._reload_re_scenes()
            self._w3e = None
            self.gl_view.set_scene(None, [], [], {}, {}, self._asset_loader)
            self.gl_view.set_doodads([], {})
            return

        try:
            self._grass = GrassPatchStore.discover_and_load(cfg.project_path, lni_dir)
        except (OSError, ValueError, RecursionError) as exc:
            self.on_log("ERROR", f"读取草地失败，已暂停草地编辑 {exc}")
        self._refresh_grass()
        if self._w3e.ground_tiles:
            self._tex_idx = min(max(0, self._tex_idx), len(self._w3e.ground_tiles) - 1)
        else:
            self._tex_idx = 0
        if self._w3e.cliff_tiles:
            self._cliff_tex_idx = min(max(0, self._cliff_tex_idx), len(self._w3e.cliff_tiles) - 1)
        else:
            self._cliff_tex_idx = 0

        self._units = load_units_doo(lni_dir / "map" / "war3mapUnits.doo")
        self._doodads = load_doodads_doo(lni_dir / "map" / "war3map.doo")
        self._reset_creation_ids()
        self._regions = load_w3r(lni_dir / "map" / "war3map.w3r")
        self._asset_loader.configure(cfg.war3_dir, lni_dir, cfg.project_path)
        self._asset_loader.invalidate_resource_caches()
        self.gl_view._custom_tex_overrides.clear()
        self._load_scene_folders()
        self._selected_unit_idx = None
        self._selected_doodad_idx = None
        self._selected_region_idx = None
        self._selected_unit_idxs.clear()
        self._selected_doodad_idxs.clear()
        self._tcopy_selected_verts.clear()
        self._undo_stack.clear()
        self._redo_stack.clear()
        self.refresh_unit_catalog()
        self.refresh_doodad_catalog()
        self._rebuild_tool_options()
        self._refresh_unit_tree()
        self._set_dirty(False)
        self.gl_view.set_scene(
            self._w3e, self._units, self._regions, self._unit_name_map, self._unit_meta_map, self._asset_loader
        )
        self._sync_d4_tool()
        self.gl_view.set_doodads(self._doodads, self._doodad_meta_map, reset_pose_cache=True)
        self.gl_view._remove_generated_wpm_overrides()
        data = self.gl_view._load_w3i_data(self._w3e)
        weather = data.global_weather.decode("ascii", "ignore") if data else ""
        index = self.cmb_weather.findData(weather) if len(weather) == 4 else -1
        if index < 0:
            index = self.cmb_weather.findData("none")
        previous = self.cmb_weather.blockSignals(True)
        try:
            self.cmb_weather.setCurrentIndex(index)
        finally:
            self.cmb_weather.blockSignals(previous)
        self.gl_view.set_weather(str(self.cmb_weather.currentData() or "none"))
        self._reload_re_scenes()
        new_size = (self._w3e.grid_w, self._w3e.grid_h, self._w3e.center_x, self._w3e.center_y)
        if not (preserve_camera and old_size == new_size):
            self.gl_view.reset_camera()
        else:
            self.gl_view.update()
        self._disk_snapshot = self._compute_disk_snapshot()
        self._asset_snapshot, _adirs = self._scan_external_assets()
        self._sync_file_watcher(asset_dirs=_adirs)

    # ── 画笔绘制 + 插值 + 单位与区域交互 ─────────────────────────────────────
    def _apply_terrain_brush(self, gx_f: float, gy_f: float) -> bool:
        if self._w3e is None:
            return False
        if self._tool == "grass":
            wx, wy = self._w3e.grid_to_world(gx_f, gy_f)
            radius = brush_radius(self._brush_radius)
            if self._grass_mode == "擦除":
                return self._grass.erase(wx, wy, radius)
            return self._grass.paint(wx, wy, radius, self._grass_density, self._grass_height,
                                     PRESETS.get(self._grass_preset, KIND_DEFAULT_COLORS[self._grass_kind]),
                                     kind=self._grass_kind, ground_blend=self._grass_ground_blend,
                                     jitter=self._grass_jitter)
        if self._tool == "d4_splat":
            bundle = self.gl_view._d4_splat_bundle
            if bundle is None or (self._d4_brush_mode == "replace" and self._d4_slice is None):
                return False
            wx, wy = self._w3e.grid_to_world(gx_f, gy_f)
            strength = self._brush_strength
            if self._d4_brush_mode == "wetness" and QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
                strength = -strength
            return bundle.paint_biome(wx, wy, self._brush_radius * 128.0, self._d4_slice,
                                      strength, mode=self._d4_brush_mode, feather=self._d4_feather)
        if self._tool == "tex":
            if not self._w3e.ground_tiles:
                return False
            self._tex_idx = min(max(0, self._tex_idx), len(self._w3e.ground_tiles) - 1)
        elif self._tool == "cliff":
            if not self._w3e.cliff_tiles:
                return False
            self._cliff_tex_idx = min(max(0, self._cliff_tex_idx), len(self._w3e.cliff_tiles) - 1)
        cx, cy = int(round(gx_f)), int(round(gy_f))
        rad = max(1, self._brush_radius)
        rad_eff = max(0.75, rad - 0.5) if rad > 1 else 0.75
        r2 = rad_eff * rad_eff
        sq_half = rad - 1
        shape = self._brush_shape
        strength = max(0.1, min(1.0, float(self._brush_strength)))
        changed = False
        orig_h = None
        if self._tool == "height" and self._height_mode == "smooth":
            # Include a one-cell halo for the 3x3 smoothing kernel.
            x0, x1 = max(0, cx - rad - 1), min(self._w3e.grid_w, cx + rad + 2)
            y0, y1 = max(0, cy - rad - 1), min(self._w3e.grid_h, cy + rad + 2)
            orig_h = [
                self._w3e.ground_heights[y * self._w3e.grid_w + x0:y * self._w3e.grid_w + x1]
                for y in range(y0, y1)
            ]

        for dy in range(-rad, rad + 1):
            for dx in range(-rad, rad + 1):
                if shape == "square":
                    if abs(dx) > sq_half or abs(dy) > sq_half:
                        continue
                    falloff = 1.0
                elif shape == "diamond":
                    if abs(dx) + abs(dy) > rad_eff:
                        continue
                    falloff = 1.0
                else:
                    d2 = dx * dx + dy * dy
                    if d2 > r2:
                        continue
                    if shape == "soft":
                        dist = math.sqrt(d2)
                        falloff = 0.5 * (1.0 + math.cos(math.pi * min(1.0, dist / max(0.75, rad_eff))))
                    elif shape == "spray":
                        if random.random() > (0.36 * strength):
                            continue
                        falloff = 1.0
                    else:
                        falloff = 1.0

                gx, gy = cx + dx, cy + dy
                if not self._w3e.in_bounds(gx, gy):
                    continue
                i = self._w3e.idx(gx, gy)
                if self._tool == "tex":
                    if shape == "soft" and falloff < 0.85 and random.random() > falloff * strength:
                        continue
                    if self._w3e.get_tex(gx, gy) != self._tex_idx:
                        self._w3e.set_tex(gx, gy, self._tex_idx)
                        changed = True
                elif self._tool == "cliff":
                    cur_l = self._w3e.get_layer(gx, gy)
                    base_l = (self._stroke_base_layers[i] & 0x0F) if self._stroke_base_layers is not None else cur_l
                    if self._cliff_mode == "raise":
                        new_l = min(14, base_l + 1)
                    elif self._cliff_mode == "lower":
                        new_l = max(0, base_l - 1)
                    else:
                        new_l = max(0, min(14, self._cliff_target))
                    if new_l != cur_l:
                        self._w3e.set_layer(gx, gy, new_l, cliff_tex=self._cliff_tex_idx)
                        changed = True
                elif self._tool == "height":
                    w_eff = falloff * strength
                    if self._height_mode == "raise":
                        delta = max(1, int(round(140 * w_eff)))
                        self._w3e.ground_heights[i] = min(0x3FFF, self._w3e.ground_heights[i] + delta)
                        changed = True
                    elif self._height_mode == "lower":
                        delta = max(1, int(round(140 * w_eff)))
                        self._w3e.ground_heights[i] = max(0x0400, self._w3e.ground_heights[i] - delta)
                        changed = True
                    elif self._height_mode == "flat":
                        th = self._plateau_target_h if self._plateau_target_h is not None else 0x2000
                        cur_h = self._w3e.ground_heights[i]
                        nh = int(round(cur_h + (th - cur_h) * min(1.0, falloff))) if shape == "soft" else th
                        if nh != cur_h:
                            self._w3e.ground_heights[i] = nh
                            changed = True
                    elif self._height_mode == "noise":
                        amp = max(8, int(round(115 * w_eff)))
                        nh = max(0x0400, min(0x3FFF, self._w3e.ground_heights[i] + random.randint(-amp, amp)))
                        if nh != self._w3e.ground_heights[i]:
                            self._w3e.ground_heights[i] = nh
                            changed = True
                    elif self._height_mode == "terrace":
                        step_h = 192
                        cur_h = self._w3e.ground_heights[i]
                        tgt_h = max(0x0400, min(0x3FFF, int(round(cur_h / step_h)) * step_h))
                        nh = int(round(cur_h + (tgt_h - cur_h) * min(1.0, w_eff)))
                        if nh != cur_h:
                            self._w3e.ground_heights[i] = nh
                            changed = True
                    elif self._height_mode == "smooth" and orig_h is not None:
                        vals = [
                            orig_h[ny - y0][nx - x0]
                            for ny in (gy - 1, gy, gy + 1)
                            for nx in (gx - 1, gx, gx + 1)
                            if self._w3e.in_bounds(nx, ny)
                        ]
                        avg = int(sum(vals) / len(vals))
                        cur_h = self._w3e.ground_heights[i]
                        nh = int(round(cur_h + (avg - cur_h) * min(1.0, w_eff)))
                        if nh != cur_h:
                            self._w3e.ground_heights[i] = nh
                            changed = True
                elif self._tool == "water":
                    self._w3e.set_water(gx, gy, self._water_mode)
                    changed = True
                elif self._tool == "flags":
                    fm = self._flag_mode
                    if fm == "ramp_on":
                        # 对齐暴雪魔兽3 原版 W3E 斜坡规则：对合法 1 层无水悬崖写入 2 格深 6 顶点 L* L* (L+1)*（圆角自动修直）
                        for cy_c in (gy - 1, gy):
                            for cx_c in (gx - 1, gx):
                                fp, reason = self._w3e.try_carve_ramp_cell(cx_c, cy_c, cliff_tex=self._cliff_tex_idx)
                                if fp is not None:
                                    for rx, ry in fp:
                                        if not self._w3e.has_ramp(rx, ry):
                                            self._w3e.set_ramp(rx, ry, True)
                                            changed = True
                                elif reason and reason != "flat":
                                    self._last_ramp_reason = reason
                    elif fm == "ramp_off" and self._w3e.has_ramp(gx, gy):
                        self._w3e.set_ramp(gx, gy, False); changed = True
                    elif fm == "blight_on" and not self._w3e.has_blight(gx, gy):
                        self._w3e.set_blight(gx, gy, True); changed = True
                    elif fm == "blight_off" and self._w3e.has_blight(gx, gy):
                        self._w3e.set_blight(gx, gy, False); changed = True
                    elif fm == "boundary_on" and not self._w3e.has_boundary(gx, gy):
                        self._w3e.set_boundary(gx, gy, True); changed = True
                    elif fm == "boundary_off" and self._w3e.has_boundary(gx, gy):
                        self._w3e.set_boundary(gx, gy, False); changed = True

        if changed and self._tool in ("cliff", "water"):
            # 对齐魔兽3 WE 悬崖/水面画笔约束：传播平滑局部层高，确保相邻顶点层差 <= 2，杜绝产生跨 3+ 层撕裂
            w, h = self._w3e.grid_w, self._w3e.grid_h
            margin = rad + 6
            x0, x1 = max(0, cx - margin), min(w - 1, cx + margin)
            y0, y1 = max(0, cy - margin), min(h - 1, cy + margin)
            ct_use = self._cliff_tex_idx if self._tool == "cliff" else 0
            for _ in range(4):
                adj_changed = False
                for py in range(y0, y1 + 1):
                    for px in range(x0, x1 + 1):
                        lv = self._w3e.get_layer(px, py)
                        for ny in range(max(0, py - 1), min(h, py + 2)):
                            for nx in range(max(0, px - 1), min(w, px + 2)):
                                if nx == px and ny == py:
                                    continue
                                nlv = self._w3e.get_layer(nx, ny)
                                if lv - nlv > 2:
                                    self._w3e.set_layer(nx, ny, lv - 2, cliff_tex=ct_use)
                                    adj_changed = True
                                elif nlv - lv > 2:
                                    self._w3e.set_layer(px, py, nlv - 2, cliff_tex=ct_use)
                                    lv = nlv - 2
                                    adj_changed = True
                if not adj_changed:
                    break

        if changed and self._tool in ("cliff", "water", "flags"):
            self._w3e.sanitize_ramps()
        return changed

    def _on_clear_all_custom_pathing(self) -> None:
        if self._w3e is None:
            return
        self._push_undo()
        self._w3e.clear_all_wpm_overrides()
        self._set_dirty(True)
        self.gl_view.mark_terrain_dirty()
        self._schedule_autosync()
        self.on_log("OK", "已清空全图手刷通行路径，恢复地形自动通行计算。")

    def _apply_pathing_brush(self, gx_f: float, gy_f: float) -> bool:
        """按 32×32 WPM 子格精度涂抹魔兽原生通行位掩码（floor 精准对齐鼠标正下方子格）。"""
        if self._w3e is None:
            return False
        pcx = int(math.floor(gx_f * 4.0))
        pcy = int(math.floor(gy_f * 4.0))
        rad = max(1, self._brush_radius)
        if rad == 1:
            return self._w3e.set_wpm_override(pcx, pcy, self._pathing_brush_flag)
        rad_eff = rad - 0.35
        r2 = rad_eff * rad_eff
        sq_half = rad - 1
        shape = self._brush_shape
        flag = self._pathing_brush_flag
        changed = False
        for dy in range(-rad, rad + 1):
            for dx in range(-rad, rad + 1):
                if shape == "square":
                    if abs(dx) > sq_half or abs(dy) > sq_half:
                        continue
                elif shape == "diamond":
                    if abs(dx) + abs(dy) > rad_eff:
                        continue
                else:
                    if dx * dx + dy * dy > r2:
                        continue
                if self._w3e.set_wpm_override(pcx + dx, pcy + dy, flag):
                    changed = True
        return changed

    def _apply_stroke_segment(self, g0: Tuple[float, float], g1: Tuple[float, float]) -> bool:
        dx, dy = g1[0] - g0[0], g1[1] - g0[1]
        step_div = 0.2 if self._tool == "pathing" else 0.5
        steps = max(1, int(math.ceil(math.hypot(dx, dy) / step_div)))
        any_ch = False
        fn = self._apply_pathing_brush if self._tool == "pathing" else self._apply_terrain_brush
        for s in range(1, steps + 1):
            t = s / steps
            if fn(g0[0] + dx * t, g0[1] + dy * t):
                any_ch = True
        return any_ch

    def _flood_fill_tex(self, gx_f: float, gy_f: float) -> bool:
        if self._w3e is None:
            return False
        sx, sy = int(round(gx_f)), int(round(gy_f))
        if not self._w3e.in_bounds(sx, sy):
            return False
        src_tex = self._w3e.get_tex(sx, sy)
        if src_tex == self._tex_idx:
            return False
        stack = [(sx, sy)]
        visited = {(sx, sy)}
        filled = 0
        max_cells = 16384
        while stack and filled < max_cells:
            x, y = stack.pop()
            self._w3e.set_tex(x, y, self._tex_idx)
            filled += 1
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if (nx, ny) not in visited and self._w3e.in_bounds(nx, ny) and self._w3e.get_tex(nx, ny) == src_tex:
                    visited.add((nx, ny))
                    stack.append((nx, ny))
        if filled > 0:
            self.on_log("OK", f"区域填充已替换 {filled} 格地表纹理。")
        return filled > 0

    def _apply_height_slope_line(self, g0: Tuple[float, float], g1: Tuple[float, float]) -> bool:
        """从起点拖到终点，在笔刷带宽内平滑线性插值拉出坡道/河床。"""
        if self._w3e is None:
            return False
        x0, y0 = int(round(g0[0])), int(round(g0[1]))
        x1, y1 = int(round(g1[0])), int(round(g1[1]))
        if not (self._w3e.in_bounds(x0, y0) and self._w3e.in_bounds(x1, y1)):
            return False
        h0 = self._w3e.ground_heights[self._w3e.idx(x0, y0)]
        h1 = self._w3e.ground_heights[self._w3e.idx(x1, y1)]
        dx, dy = g1[0] - g0[0], g1[1] - g0[1]
        seg_len2 = dx * dx + dy * dy
        if seg_len2 < 0.25:
            return False
        rad = max(1.0, float(self._brush_radius))
        min_x = max(0, int(math.floor(min(g0[0], g1[0]) - rad)))
        max_x = min(self._w3e.grid_w - 1, int(math.ceil(max(g0[0], g1[0]) + rad)))
        min_y = max(0, int(math.floor(min(g0[1], g1[1]) - rad)))
        max_y = min(self._w3e.grid_h - 1, int(math.ceil(max(g0[1], g1[1]) + rad)))
        changed = False
        for py in range(min_y, max_y + 1):
            for px in range(min_x, max_x + 1):
                t = ((px - g0[0]) * dx + (py - g0[1]) * dy) / seg_len2
                if t < -0.05 or t > 1.05:
                    continue
                tc = max(0.0, min(1.0, t))
                proj_x = g0[0] + dx * tc
                proj_y = g0[1] + dy * tc
                dist = math.hypot(px - proj_x, py - proj_y)
                if dist > rad:
                    continue
                w = 0.5 * (1.0 + math.cos(math.pi * dist / rad)) if self._brush_shape == "soft" else 1.0
                tgt_h = h0 + (h1 - h0) * tc
                idx = self._w3e.idx(px, py)
                cur_h = self._w3e.ground_heights[idx]
                nh = max(0x0400, min(0x3FFF, int(round(cur_h + (tgt_h - cur_h) * w))))
                if nh != cur_h:
                    self._w3e.ground_heights[idx] = nh
                    changed = True
        return changed

    def _make_placed_doodad(self, wx: float, wy: float, override_ang: Optional[float] = None) -> Optional[PlacedDoodad]:
        if self._w3e is None:
            return None
        did = self._place_did.strip()[:4]
        if len(did) != 4:
            return None
        gx, gy = self._w3e.world_to_grid(wx, wy)
        if not (0.0 <= gx <= self._w3e.grid_w - 1 and 0.0 <= gy <= self._w3e.grid_h - 1):
            return None
        wz = self.gl_view.sample_ground_z(gx, gy)
        try:
            dvar = max(0, int(self._place_dvar))
        except ValueError:
            dvar = 0
        try:
            dang = (float(override_ang) if override_ang is not None else float(self._place_dang)) % 360.0
        except ValueError:
            dang = 270.0
        try:
            dsc = max(0.2, min(4.0, float(self._place_dsc)))
        except ValueError:
            dsc = 1.0
        if self._place_d_rand:
            try:
                max_v = max(1, int(self._doodad_meta_map.get(did, {}).get("num_var", "1")))
            except ValueError:
                max_v = 1
            dvar = random.randint(0, max_v - 1)
            if override_ang is None:
                dang = round(random.uniform(0.0, 360.0), 1)
            dsc = round(dsc * random.uniform(0.85, 1.15), 2)
        next_cid = self._next_doodad_cid
        self._next_doodad_cid += 1
        return PlacedDoodad(
            type_id=did, variation=dvar, x=round(wx, 1), y=round(wy, 1), z=round(wz, 1),
            angle_deg=round(dang, 1), scale_x=round(dsc, 2), scale_y=round(dsc, 2), scale_z=round(dsc, 2),
            creation_id=next_cid,
        )

    def _compute_doodad_pattern(
        self, mode: str, g0: Tuple[float, float], g1: Tuple[float, float]
    ) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float, Optional[float]]], bool, str]:
        """计算沿线 / 环形 / 矩阵排布的引导线与目标落点列表 (wx, wy, override_ang)。"""
        if self._w3e is None:
            return [], [], False, ""
        w0x, w0y = self._w3e.grid_to_world(*g0)
        w1x, w1y = self._w3e.grid_to_world(*g1)
        sp = max(48.0, float(self._doodad_spacing))
        pts: List[Tuple[float, float, Optional[float]]] = []
        if mode == "line":
            dx, dy = w1x - w0x, w1y - w0y
            dist = math.hypot(dx, dy)
            ang = math.degrees(math.atan2(dy, dx)) % 360.0 if dist > 1.0 else None
            cnt = max(1, min(120, int(dist // sp) + 1))
            for i in range(cnt):
                t = (i / (cnt - 1)) if cnt > 1 else 0.0
                pts.append((w0x + dx * t, w0y + dy * t, ang))
            guide = [(w0x + dx * (k / 16.0), w0y + dy * (k / 16.0)) for k in range(17)]
            return guide, pts, False, f"📏 沿线排布: {len(pts)} 个 (间距 {sp:.0f})"
        if mode == "ring":
            r = math.hypot(w1x - w0x, w1y - w0y)
            if r < 24.0:
                return [(w0x, w0y)], [(w0x, w0y, None)], False, "⭕ 环形阵列: 拖动半径"
            cnt = max(4, min(120, int(round((2.0 * math.pi * r) / sp))))
            for i in range(cnt):
                a = 2.0 * math.pi * i / cnt
                px, py = w0x + math.cos(a) * r, w0y + math.sin(a) * r
                ang = (math.degrees(a) + 180.0) % 360.0  # 面向圆心
                pts.append((px, py, ang))
            guide = [(w0x + math.cos(2.0 * math.pi * k / 48) * r, w0y + math.sin(2.0 * math.pi * k / 48) * r) for k in range(48)]
            return guide, pts, True, f"⭕ 环形阵列: {len(pts)} 个 (半径 {r:.0f})"
        if mode == "grid":
            x0, x1 = min(w0x, w1x), max(w0x, w1x)
            y0, y1 = min(w0y, w1y), max(w0y, w1y)
            cols = max(1, min(20, int((x1 - x0) // sp) + 1))
            rows = max(1, min(20, int((y1 - y0) // sp) + 1))
            for ry in range(rows):
                for rx in range(cols):
                    if len(pts) >= 200:
                        break
                    pts.append((x0 + rx * sp, y0 + ry * sp, None))
            guide = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            return guide, pts, True, f"▦ 矩阵网格: {cols}×{rows} = {len(pts)} 个"
        return [], [], False, ""

    def _scatter_doodads_at(self, gx: float, gy: float) -> bool:
        """森林撒点刷：在笔刷半径内随机撒放装饰物，使用局部邻域预过滤避免全图遍历卡顿。"""
        if self._w3e is None:
            return False
        cx, cy = self._w3e.grid_to_world(gx, gy)
        rad_w = max(80.0, float(self._brush_radius) * 128.0)
        min_d = max(48.0, float(self._doodad_spacing))
        min_d2 = min_d * min_d
        bound = rad_w + min_d
        bx0, bx1 = cx - bound, cx + bound
        by0, by1 = cy - bound, cy + bound
        nearby: List[Tuple[float, float]] = [
            (d.x, d.y) for d in self._doodads if bx0 <= d.x <= bx1 and by0 <= d.y <= by1
        ]
        attempts = max(2, int(round(self._brush_radius * 2.5 * self._brush_strength)))
        added = False
        for _ in range(attempts):
            a = random.uniform(0.0, 2.0 * math.pi)
            r = rad_w * math.sqrt(random.random())
            wx, wy = cx + math.cos(a) * r, cy + math.sin(a) * r
            if any((nx - wx) ** 2 + (ny - wy) ** 2 < min_d2 for nx, ny in nearby):
                continue
            nd = self._make_placed_doodad(wx, wy)
            if nd is not None:
                self._doodads.append(nd)
                nearby.append((wx, wy))
                added = True
        return added

    def _erase_doodads_at(self, gx: float, gy: float) -> bool:
        """装饰物橡皮擦：清除笔刷半径内的所有装饰物。"""
        if self._w3e is None or not self._doodads:
            return False
        cx, cy = self._w3e.grid_to_world(gx, gy)
        r2 = (max(80.0, float(self._brush_radius) * 128.0)) ** 2
        kept = [d for d in self._doodads if (d.x - cx) ** 2 + (d.y - cy) ** 2 > r2]
        if len(kept) == len(self._doodads):
            return False
        self._doodads = kept
        self._selected_doodad_idx = None
        self._selected_doodad_idxs.clear()
        return True

    def _on_select_hit(self, idx: int) -> None:
        if idx >= 0:
            if idx not in self._selected_unit_idxs:
                self._selected_unit_idxs = {idx}
                self._selected_doodad_idxs.clear()
            self._selected_unit_idx = idx
            self._selected_doodad_idx = None
            self._dragging_unit = True
            self._dragging_doodad = False
            self._drag_moved = False
            self._drag_undo_pushed = False
            self._drag_last_world = None
        else:
            self._selected_unit_idx = None
            self._selected_doodad_idx = None
            self._selected_unit_idxs.clear()
            self._selected_doodad_idxs.clear()
            self._dragging_unit = False
            self._dragging_doodad = False
            self._drag_moved = False
            self._drag_undo_pushed = False
            self._drag_last_world = None
        self._sync_selected_unit_fields()
        self.gl_view.set_selection(
            self._selected_unit_idx, self._selected_region_idx,
            doodad_idx=self._selected_doodad_idx,
            unit_idxs=self._selected_unit_idxs, doodad_idxs=self._selected_doodad_idxs,
        )

    def _on_select_doodad(self, idx: int) -> None:
        if idx >= 0:
            if idx not in self._selected_doodad_idxs:
                self._selected_doodad_idxs = {idx}
                self._selected_unit_idxs.clear()
            self._selected_doodad_idx = idx
            self._selected_unit_idx = None
            self._dragging_doodad = True
            self._dragging_unit = False
            self._drag_moved = False
            self._drag_undo_pushed = False
            self._drag_last_world = None
        else:
            self._selected_doodad_idx = None
            self._selected_doodad_idxs.clear()
            self._dragging_doodad = False
            self._drag_moved = False
            self._drag_undo_pushed = False
            self._drag_last_world = None
        self._sync_selected_unit_fields()
        self.gl_view.set_selection(
            self._selected_unit_idx, self._selected_region_idx,
            doodad_idx=self._selected_doodad_idx,
            unit_idxs=self._selected_unit_idxs, doodad_idxs=self._selected_doodad_idxs,
        )

    def _on_box_select(self, u_idxs: List[int], d_idxs: List[int]) -> None:
        self._selected_unit_idxs = set(u_idxs)
        self._selected_doodad_idxs = set(d_idxs)
        self._selected_unit_idx = u_idxs[0] if u_idxs else None
        self._selected_doodad_idx = d_idxs[0] if (not u_idxs and d_idxs) else None
        self._sync_selected_unit_fields()
        self.gl_view.set_selection(
            self._selected_unit_idx, self._selected_region_idx,
            doodad_idx=self._selected_doodad_idx,
            unit_idxs=self._selected_unit_idxs, doodad_idxs=self._selected_doodad_idxs,
        )
        total = len(u_idxs) + len(d_idxs)
        if total > 0:
            self.on_log("INFO", f"已框选 {len(u_idxs)} 个单位、{len(d_idxs)} 个装饰物（支持拖拽平移 / Ctrl+C 复制 / Delete 批量删除 / 移入文件夹）。")

    def _on_eyedropper(self, gx_f: float, gy_f: float, hit_u: int, hit_d: int) -> None:
        """Alt+左键 吸管工具：吸取点击处的单位/装饰物/地表纹理/悬崖层高。"""
        if hit_u >= 0 and hit_u < len(self._units):
            u = self._units[hit_u]
            self._place_uid = u.type_id
            self._place_owner = self._owner_id_to_label(u.player)
            self._place_ang = f"{u.angle_deg:.0f}"
            self._place_sc = f"{u.scale:.2f}"
            self._set_tool("place_unit")
            self.on_log("OK", f"吸管已吸取单位 [{u.type_id}]，切换为摆放模式。")
            return
        if hit_d >= 0 and hit_d < len(self._doodads):
            d = self._doodads[hit_d]
            self._place_did = d.type_id
            self._place_dvar = str(d.variation)
            self._place_dang = f"{d.angle_deg:.0f}"
            self._place_dsc = f"{d.scale_x:.2f}"
            self._set_tool("place_doodad")
            self.on_log("OK", f"吸管已吸取装饰物 [{d.type_id}]（变体 {d.variation}），切换为摆放模式。")
            return
        if self._w3e is None:
            return
        gx, gy = int(round(gx_f)), int(round(gy_f))
        if not self._w3e.in_bounds(gx, gy):
            return
        if self._tool == "cliff":
            self._cliff_target = self._w3e.get_layer(gx, gy)
            self._rebuild_tool_options()
            self.on_log("OK", f"吸管已吸取悬崖目标层高: {self._cliff_target}")
        else:
            ti = self._w3e.get_tex(gx, gy)
            if 0 <= ti < len(self._w3e.ground_tiles):
                self._tex_idx = ti
                if self._tool != "tex":
                    self._set_tool("tex")
                else:
                    self._rebuild_tool_options()
                self.on_log("OK", f"吸管已吸取地表纹理: {self._w3e.ground_tiles[ti]}")

    def _on_wheel_modifier(self, mod: str, step: int) -> None:
        """滚轮修饰手势：Alt+滚轮调笔刷半径 | Shift+滚轮转虚影朝向 | Ctrl+滚轮调虚影缩放。"""
        if mod == "alt":
            opts = [1, 2, 3, 4, 6, 8, 12]
            cur = min(range(len(opts)), key=lambda i: abs(opts[i] - self._brush_radius))
            nxt = max(0, min(len(opts) - 1, cur + step))
            self._brush_radius = opts[nxt]
            if hasattr(self, "cmb_radius"):
                self.cmb_radius.setCurrentText(str(self._brush_radius))
            self._sync_gl_tool_state()
        elif mod == "shift":
            if self._tool == "place_doodad":
                try:
                    ang = (float(self._place_dang) + step * 15.0) % 360.0
                except ValueError:
                    ang = 270.0
                self._place_dang = f"{ang:.0f}"
                if hasattr(self, "_ed_pdang"):
                    self._ed_pdang.setText(self._place_dang)
                self._sync_place_preview()
            elif self._tool == "place_unit":
                try:
                    ang = (float(self._place_ang) + step * 15.0) % 360.0
                except ValueError:
                    ang = 270.0
                self._place_ang = f"{ang:.0f}"
                if hasattr(self, "_ed_pang"):
                    self._ed_pang.setText(self._place_ang)
                self._sync_place_preview()
        elif mod == "ctrl":
            if self._tool == "place_doodad":
                try:
                    sc = max(0.2, min(4.0, float(self._place_dsc) + step * 0.1))
                except ValueError:
                    sc = 1.0
                self._place_dsc = f"{sc:.2f}"
                if hasattr(self, "_ed_pdsc"):
                    self._ed_pdsc.setText(self._place_dsc)
                self._sync_place_preview()
            elif self._tool == "place_unit":
                try:
                    sc = max(0.3, min(3.5, float(self._place_sc) + step * 0.1))
                except ValueError:
                    sc = 1.0
                self._place_sc = f"{sc:.2f}"
                if hasattr(self, "_ed_psc"):
                    self._ed_psc.setText(self._place_sc)
                self._sync_place_preview()

    def copy_selected(self) -> None:
        if self._tool == "terrain_copy":
            self._copy_terrain_selection()
            return
        u_list = [copy.deepcopy(self._units[i]) for i in sorted(self._selected_unit_idxs) if 0 <= i < len(self._units)]
        d_list = [copy.deepcopy(self._doodads[i]) for i in sorted(self._selected_doodad_idxs) if 0 <= i < len(self._doodads)]
        if not u_list and not d_list:
            return
        self._clipboard_scene = (u_list, d_list)
        self.on_log("OK", f"已复制 {len(u_list)} 个单位、{len(d_list)} 个装饰物（按 Ctrl+V 粘贴到鼠标位置）。")

    def paste_selected(self) -> None:
        if self._w3e is None:
            return
        if self._tool == "terrain_copy":
            if self._tcopy_patch is None:
                self.on_log("WARN", "地形剪贴板为空，请先框选或魔棒点选地形后按 Ctrl+C 复制。")
                return
            if not self._tcopy_paste_mode:
                self._tcopy_paste_mode = True
                self._sync_terrain_copy_overlay()
                self._rebuild_tool_options()
                self.on_log("INFO", "已进入地形粘贴预览模式：在目标位置左键点击粘贴，按 R 旋转 90°，Esc 退出。")
            elif self.gl_view._hover_grid is not None:
                self._paste_terrain_at(*self.gl_view._hover_grid)
            return
        u_src, d_src = self._clipboard_scene
        if not u_src and not d_src:
            return
        all_xy = [(u.x, u.y) for u in u_src] + [(d.x, d.y) for d in d_src]
        cx = sum(p[0] for p in all_xy) / len(all_xy)
        cy = sum(p[1] for p in all_xy) / len(all_xy)
        if self.gl_view._hover_grid is not None:
            tx, ty = self._w3e.grid_to_world(*self.gl_view._hover_grid)
        else:
            tx, ty = cx + 128.0, cy - 128.0
        dx, dy = tx - cx, ty - cy

        self._push_undo(include_terrain=False, include_regions=False)
        new_u_idxs: List[int] = []
        new_d_idxs: List[int] = []
        for u0 in u_src:
            u = copy.deepcopy(u0)
            u.x = round(u.x + dx, 1)
            u.y = round(u.y + dy, 1)
            if not self._keep_height_on_copy:
                gx, gy = self._w3e.world_to_grid(u.x, u.y)
                u.z = round(self.gl_view.sample_ground_z(gx, gy), 1)
            u.creation_id = self._next_unit_cid
            self._next_unit_cid += 1
            self._units.append(u)
            new_u_idxs.append(len(self._units) - 1)
        for d0 in d_src:
            d = copy.deepcopy(d0)
            d.x = round(d.x + dx, 1)
            d.y = round(d.y + dy, 1)
            if not self._keep_height_on_copy:
                gx, gy = self._w3e.world_to_grid(d.x, d.y)
                d.z = round(self.gl_view.sample_ground_z(gx, gy), 1)
            d.creation_id = self._next_doodad_cid
            self._next_doodad_cid += 1
            self._doodads.append(d)
            new_d_idxs.append(len(self._doodads) - 1)

        self._selected_unit_idxs = set(new_u_idxs)
        self._selected_doodad_idxs = set(new_d_idxs)
        self._selected_unit_idx = new_u_idxs[0] if new_u_idxs else None
        self._selected_doodad_idx = new_d_idxs[0] if (not new_u_idxs and new_d_idxs) else None
        self._set_dirty(True)
        self._refresh_unit_tree()
        self._sync_selected_unit_fields()
        self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
        self.gl_view.set_selection(
            self._selected_unit_idx, self._selected_region_idx,
            doodad_idx=self._selected_doodad_idx,
            unit_idxs=self._selected_unit_idxs, doodad_idxs=self._selected_doodad_idxs,
        )
        self._schedule_autosync()
        self.on_log("OK", f"已粘贴 {len(new_u_idxs)} 个单位、{len(new_d_idxs)} 个装饰物。")

    # ── 地形魔棒 / 框选复制粘贴辅助逻辑 ─────────────────────────────────────
    def _set_tcopy_select_mode(self, mode: str) -> None:
        self._tcopy_select_mode = mode
        self._tcopy_paste_mode = False
        if mode != "lasso":
            self._tcopy_lasso_pts.clear()
            self._tcopy_lasso_dragged = False
        self._sync_terrain_copy_overlay()
        self._rebuild_tool_options()

    def _sync_terrain_copy_overlay(self) -> None:
        drag_rect = (
            (self._tcopy_drag_start, self._tcopy_drag_cur)
            if (self._tcopy_drag_start is not None and self._tcopy_drag_cur is not None)
            else None
        )
        self.gl_view.set_terrain_selection(verts=self._tcopy_selected_verts, drag_rect=drag_rect)
        self.gl_view.set_terrain_lasso(
            pts=self._tcopy_lasso_pts,
            active=(self._tool == "terrain_copy" and self._tcopy_select_mode == "lasso" and not self._tcopy_paste_mode),
        )
        if self._tcopy_paste_mode and self._tcopy_patch is not None:
            self.gl_view.set_terrain_paste_preview(
                offsets=list(self._tcopy_patch.vertices.keys()),
                size=(self._tcopy_patch.width, self._tcopy_patch.height),
                active=True,
            )
        else:
            self.gl_view.set_terrain_paste_preview(active=False)

    def _finish_terrain_lasso(self, mods=None) -> None:
        if self._w3e is None or len(self._tcopy_lasso_pts) < 3:
            return
        picked = polygon_select_vertices(self._w3e, self._tcopy_lasso_pts)
        eff_mods = mods if mods is not None else self._tcopy_lasso_press_mods
        if bool(eff_mods & Qt.KeyboardModifier.ShiftModifier):
            self._tcopy_selected_verts |= picked
        elif bool(eff_mods & Qt.KeyboardModifier.ControlModifier):
            self._tcopy_selected_verts -= picked
        else:
            self._tcopy_selected_verts = picked
        self._tcopy_lasso_pts.clear()
        self._tcopy_lasso_dragged = False
        self._sync_terrain_copy_overlay()
        self._rebuild_tool_options()
        self.on_log("INFO", f"钢笔套索已闭合，选中 {len(self._tcopy_selected_verts)} 个地形格点（按 Ctrl+C 复制）。")

    def _on_shortcut_finish_lasso(self) -> None:
        if self._tool == "terrain_copy" and len(self._tcopy_lasso_pts) >= 3:
            self._finish_terrain_lasso(QApplication.keyboardModifiers())

    def _on_shortcut_undo_lasso_point(self) -> None:
        if self._tool == "terrain_copy" and self._tcopy_lasso_pts:
            self._tcopy_lasso_pts.pop()
            self._sync_terrain_copy_overlay()
            self._rebuild_tool_options()

    def _rebuild_transformed_patch(self) -> None:
        if self._tcopy_raw_patch is None:
            self._tcopy_patch = None
        else:
            self._tcopy_patch = transform_terrain_patch(
                self._tcopy_raw_patch,
                rotate_cw_steps=self._tcopy_rot_steps,
                flip_x=self._tcopy_flip_x,
                flip_y=self._tcopy_flip_y,
            )
        self._sync_terrain_copy_overlay()
        if self._tool == "terrain_copy":
            self._rebuild_tool_options()

    def _copy_terrain_selection(self) -> None:
        if self._w3e is None or not self._tcopy_selected_verts:
            self.on_log("WARN", "当前未选中任何地形格点，请先框选或魔棒点选地形。")
            return
        patch = copy_terrain_patch(
            self._w3e,
            self._tcopy_selected_verts,
            units=self._units,
            doodads=self._doodads,
            include_units=bool(self._tcopy_layers.get("units", False)),
            include_doodads=bool(self._tcopy_layers.get("doodads", False)),
        )
        if patch is None:
            return
        self._tcopy_raw_patch = patch
        self._tcopy_rot_steps = 0
        self._tcopy_flip_x = False
        self._tcopy_flip_y = False
        self._tcopy_patch = patch
        self._tcopy_paste_mode = True
        self._sync_terrain_copy_overlay()
        self._rebuild_tool_options()
        extra = []
        if patch.units:
            extra.append(f"{len(patch.units)} 个单位")
        if patch.doodads:
            extra.append(f"{len(patch.doodads)} 个装饰物")
        extra_s = f"（含 {'、'.join(extra)}）" if extra else ""
        self.on_log(
            "OK",
            f"已复制地形选区 {patch.width}×{patch.height}（{patch.vertex_count} 格点）{extra_s}；"
            "已进入粘贴预览模式，左键点击地图目标位置即可粘贴（R 旋转 90°，Esc 退出）。",
        )

    def _toggle_terrain_paste_mode(self) -> None:
        if self._tcopy_patch is None:
            self._tcopy_paste_mode = False
        else:
            self._tcopy_paste_mode = not self._tcopy_paste_mode
        self._sync_terrain_copy_overlay()
        self._rebuild_tool_options()

    def _clear_terrain_selection(self) -> None:
        self._tcopy_selected_verts.clear()
        self._tcopy_drag_start = None
        self._tcopy_drag_cur = None
        self._tcopy_lasso_pts.clear()
        self._tcopy_lasso_dragged = False
        self._tcopy_paste_mode = False
        self._sync_terrain_copy_overlay()
        if self._tool == "terrain_copy":
            self._rebuild_tool_options()

    def _rotate_terrain_patch_cw(self) -> None:
        if self._tcopy_raw_patch is None:
            return
        self._tcopy_rot_steps = (self._tcopy_rot_steps + 1) % 4
        self._rebuild_transformed_patch()

    def _flip_terrain_patch_x(self) -> None:
        if self._tcopy_raw_patch is None:
            return
        self._tcopy_flip_x = not self._tcopy_flip_x
        self._rebuild_transformed_patch()

    def _flip_terrain_patch_y(self) -> None:
        if self._tcopy_raw_patch is None:
            return
        self._tcopy_flip_y = not self._tcopy_flip_y
        self._rebuild_transformed_patch()

    def _reset_terrain_patch_transform(self) -> None:
        if self._tcopy_raw_patch is None:
            return
        self._tcopy_rot_steps = 0
        self._tcopy_flip_x = False
        self._tcopy_flip_y = False
        self._rebuild_transformed_patch()

    def _on_shortcut_rotate_terrain_patch(self) -> None:
        if self._tool == "terrain_copy" and self._tcopy_raw_patch is not None:
            self._rotate_terrain_patch_cw()

    def _on_shortcut_escape(self) -> None:
        if self._tool == "terrain_copy":
            if self._tcopy_lasso_pts:
                self._tcopy_lasso_pts.clear()
                self._tcopy_lasso_dragged = False
                self._sync_terrain_copy_overlay()
                self._rebuild_tool_options()
            elif self._tcopy_paste_mode:
                self._tcopy_paste_mode = False
                self._sync_terrain_copy_overlay()
                self._rebuild_tool_options()
            elif self._tcopy_selected_verts:
                self._clear_terrain_selection()

    def _paste_terrain_at(self, gx: float, gy: float) -> None:
        if self._w3e is None or self._tcopy_patch is None:
            return
        self._push_undo()
        ly = self._tcopy_layers
        mod_v, mod_u, mod_d = paste_terrain_patch(
            self._w3e,
            self._tcopy_patch,
            gx,
            gy,
            paste_height=bool(ly.get("height", True)),
            paste_cliff=bool(ly.get("cliff", True)),
            paste_tex=bool(ly.get("tex", True)),
            paste_water=bool(ly.get("water", True)),
            paste_flags=bool(ly.get("flags", True)),
            paste_wpm=bool(ly.get("wpm", True)),
            units_dst=self._units,
            doodads_dst=self._doodads,
            paste_units=bool(ly.get("units", False)),
            paste_doodads=bool(ly.get("doodads", False)),
        )
        if mod_v > 0 or mod_u > 0 or mod_d > 0:
            self._set_dirty(True)
            self.gl_view.mark_terrain_dirty()
            if mod_u > 0 or mod_d > 0:
                self._refresh_unit_tree()
                self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
            self._schedule_autosync()
            self.on_log("OK", f"已粘贴地形：{mod_v} 格点" + (f"、{mod_u} 单位" if mod_u else "") + (f"、{mod_d} 装饰物" if mod_d else "") + "。")

    def _on_left_down(self, gx: float, gy: float) -> None:
        if self._w3e is None:
            return
        if self._tool in ("d4_splat", "grass"):
            self._last_stroke_grid = None
            self._on_left_drag(gx, gy)
            return
        if self._tool == "terrain_copy":
            if self._tcopy_paste_mode and self._tcopy_patch is not None:
                self._paste_terrain_at(gx, gy)
                return
            mods = QApplication.keyboardModifiers()
            add_mode = bool(mods & Qt.KeyboardModifier.ShiftModifier)
            sub_mode = bool(mods & Qt.KeyboardModifier.ControlModifier)
            if self._tcopy_select_mode == "wand":
                picked = magic_wand_select_vertices(
                    self._w3e,
                    gx,
                    gy,
                    mode=self._tcopy_wand_mode,
                    height_tolerance=self._tcopy_height_tol,
                )
                if add_mode:
                    self._tcopy_selected_verts |= picked
                elif sub_mode:
                    self._tcopy_selected_verts -= picked
                else:
                    self._tcopy_selected_verts = picked
                self._sync_terrain_copy_overlay()
                self._rebuild_tool_options()
                self.on_log("INFO", f"魔棒已选中 {len(self._tcopy_selected_verts)} 个地形格点（按 Ctrl+C 复制）。")
                return
            if self._tcopy_select_mode == "lasso":
                gxc = max(0.0, min(self._w3e.grid_w - 1.0, gx))
                gyc = max(0.0, min(self._w3e.grid_h - 1.0, gy))
                # 若已有 >= 3 个锚点且点回起点附近，直接闭合
                if len(self._tcopy_lasso_pts) >= 3 and math.hypot(gxc - self._tcopy_lasso_pts[0][0], gyc - self._tcopy_lasso_pts[0][1]) <= 1.25:
                    self._finish_terrain_lasso(mods)
                    return
                if not self._tcopy_lasso_pts:
                    self._tcopy_lasso_press_mods = mods
                self._tcopy_lasso_pts.append((gxc, gyc))
                self._tcopy_lasso_dragged = False
                self._sync_terrain_copy_overlay()
                self._rebuild_tool_options()
                return
            # 矩形框选起点
            gxc = max(0.0, min(self._w3e.grid_w - 1.0, gx))
            gyc = max(0.0, min(self._w3e.grid_h - 1.0, gy))
            self._tcopy_drag_start = (gxc, gyc)
            self._tcopy_drag_cur = (gxc, gyc)
            self._sync_terrain_copy_overlay()
            return
        if self._tool == "pathing":
            self._push_undo(include_units=False, include_regions=False, include_doodads=False)
            self._stroke_pushed = True
            self._last_stroke_grid = (gx, gy)
            if self._apply_pathing_brush(gx, gy):
                self._set_dirty(True, parts={"wpm"})
                self.gl_view.mark_terrain_dirty(rebuild_minimap=False, mesh_dirty=False, doodads_dirty=False)
            return
        if self._tool in ("tex", "cliff", "height", "water", "flags"):
            if self._tool == "tex" and self._tex_brush_mode == "fill":
                self._push_undo(include_units=False, include_regions=False, include_doodads=False)
                if self._flood_fill_tex(gx, gy):
                    self._set_dirty(True, parts={"terrain"})
                    self.gl_view.mark_terrain_dirty(rebuild_minimap=True, doodads_dirty=False)
                    self._schedule_autosync()
                return
            if (self._tool == "tex" and self._tex_brush_mode == "line") or (
                self._tool == "height" and self._height_mode == "slope"
            ):
                gxc = max(0.0, min(self._w3e.grid_w - 1.0, gx))
                gyc = max(0.0, min(self._w3e.grid_h - 1.0, gy))
                self._terrain_line_start = (gxc, gyc)
                self._terrain_line_cur = (gxc, gyc)
                w0 = self._w3e.grid_to_world(gxc, gyc)
                lbl = "🛣 直线铺路: 拖动到终点" if self._tool == "tex" else "📐 线性坡道: 拖动到终点"
                self.gl_view.set_placement_overlay(guide=[w0, w0], label=lbl)
                return
            self._push_undo(include_units=False, include_regions=False, include_doodads=False)
            self._stroke_pushed = True
            self._last_stroke_grid = (gx, gy)
            self._stroke_base_layers = bytearray(self._w3e.cliff_and_layers) if self._tool == "cliff" else None
            if self._tool == "height" and self._height_mode == "flat":
                cx, cy = int(round(gx)), int(round(gy))
                self._plateau_target_h = self._w3e.ground_heights[self._w3e.idx(cx, cy)] if self._w3e.in_bounds(cx, cy) else 0x2000
            else:
                self._plateau_target_h = None
            self._last_ramp_reason = ""
            if self._apply_terrain_brush(gx, gy):
                self._set_dirty(True, parts={"terrain", "wpm"})
                z_changed = self._tool in ("cliff", "height") or (self._tool == "flags" and self._flag_mode in ("ramp_on", "ramp_off"))
                self.gl_view.mark_terrain_dirty(rebuild_minimap=False, doodads_dirty=z_changed)
                if self._tool == "flags" and self._flag_mode == "ramp_on":
                    self.gl_view.set_placement_overlay(label="✅ 已铺设魔兽3 标准 2 格斜坡")
                    self._hud_hint_timer.start()
            elif self._tool == "flags" and self._flag_mode == "ramp_on":
                r = self._last_ramp_reason
                if r.startswith("steep:"):
                    diff = r.split(":", 1)[1]
                    msg = f"⚠ 此处落差 {diff} 层：魔兽斜坡仅支持 1 层悬崖（请先降为 1 层阶梯）"
                elif r == "water":
                    msg = "⚠ 水面区域无法铺设斜坡"
                elif r == "narrow":
                    msg = "⚠ 低地侧需留至少 1 格平地才可铺设 2 格斜坡"
                else:
                    msg = "⚠ 请在 1 层无水悬崖边缘上刷斜坡（平地无法铺设）"
                self.gl_view.set_placement_overlay(label=msg)
                self._hud_hint_timer.start()
                self.on_log("INFO", msg)
        elif self._tool == "region":
            gxc = max(0.0, min(self._w3e.grid_w - 1.0, gx))
            gyc = max(0.0, min(self._w3e.grid_h - 1.0, gy))
            self._region_drag_start = (gxc, gyc)
            self._region_drag_cur = (gxc, gyc)
            self.gl_view.set_selection(self._selected_unit_idx, self._selected_region_idx, (self._region_drag_start, self._region_drag_cur))
        elif self._tool == "place_unit":
            if not (0 <= gx <= self._w3e.grid_w - 1 and 0 <= gy <= self._w3e.grid_h - 1):
                return
            uid = self._place_uid.strip()[:4]
            if len(uid) != 4:
                QMessageBox.warning(self, "单位 ID 无效", "请输入合法的 4 字符单位 ID（如 hfoo、Hpal、e000）。")
                return
            wx, wy = self._w3e.grid_to_world(gx, gy)
            wz = self.gl_view.sample_ground_z(gx, gy)
            try:
                ang = float(self._place_ang) % 360.0
            except ValueError:
                ang = 270.0
            try:
                sc = max(0.1, float(self._place_sc))
            except ValueError:
                sc = 1.0
            owner = self._owner_label_to_id(self._place_owner)
            next_cid = self._next_unit_cid
            self._next_unit_cid += 1
            self._push_undo(include_terrain=False, include_regions=False, include_doodads=False)
            self._units.append(
                PlacedUnit(
                    type_id=uid, x=round(wx, 1), y=round(wy, 1), z=round(wz, 1),
                    angle_deg=round(ang, 1), scale=round(sc, 2), player=owner,
                    creation_id=next_cid, name_hint=self._unit_name_map.get(uid, uid),
                )
            )
            self._selected_unit_idx = len(self._units) - 1
            self._selected_unit_idxs = {self._selected_unit_idx}
            self._selected_doodad_idx = None
            self._selected_doodad_idxs.clear()
            self._set_dirty(True, parts={"units"})
            self._refresh_unit_tree()
            self._sync_selected_unit_fields()
            self.gl_view._units = self._units
            self.gl_view.set_selection(
                self._selected_unit_idx, self._selected_region_idx,
                doodad_idx=None, unit_idxs=self._selected_unit_idxs, doodad_idxs=set(),
            )
            self._schedule_autosync()
        elif self._tool == "place_doodad":
            if not (0 <= gx <= self._w3e.grid_w - 1 and 0 <= gy <= self._w3e.grid_h - 1):
                return
            mode = self._doodad_place_mode
            if mode == "erase":
                self._push_undo(include_terrain=False, include_units=False, include_regions=False)
                self._stroke_pushed = True
                if self._erase_doodads_at(gx, gy):
                    self._set_dirty(True, parts={"doodads"})
                    self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
                return
            did = self._place_did.strip()[:4]
            if len(did) != 4:
                QMessageBox.warning(self, "装饰物 ID 无效", "请输入合法的 4 字符装饰物/可破坏物 ID（如 LTlt、LRrk、LOtz）。")
                return
            if mode == "brush":
                self._push_undo(include_terrain=False, include_units=False, include_regions=False)
                self._stroke_pushed = True
                if self._scatter_doodads_at(gx, gy):
                    self._set_dirty(True, parts={"doodads"})
                    self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
                return
            if mode in ("line", "ring", "grid"):
                self._doodad_drag_start = (gx, gy)
                self._doodad_drag_cur = (gx, gy)
                guide, pts, closed, lbl = self._compute_doodad_pattern(mode, (gx, gy), (gx, gy))
                self.gl_view.set_placement_overlay(guide=guide, points=[(p[0], p[1]) for p in pts], closed=closed, label=lbl)
                return
            # 单点精放
            wx, wy = self._w3e.grid_to_world(gx, gy)
            nd = self._make_placed_doodad(wx, wy)
            if nd is None:
                return
            if self._place_d_rand:
                self._place_dvar = str(nd.variation)
                self._sync_place_preview()
            self._push_undo(include_terrain=False, include_units=False, include_regions=False)
            self._doodads.append(nd)
            self._selected_doodad_idx = len(self._doodads) - 1
            self._selected_doodad_idxs = {self._selected_doodad_idx}
            self._selected_unit_idx = None
            self._selected_unit_idxs.clear()
            self._set_dirty(True, parts={"doodads"})
            self._refresh_unit_tree()
            self._sync_selected_unit_fields()
            self.gl_view.mark_doodad_indices_dirty([self._selected_doodad_idx])
            self.gl_view.set_selection(None, self._selected_region_idx, doodad_idx=self._selected_doodad_idx)
            self._schedule_autosync()

    def _on_left_drag(self, gx: float, gy: float) -> None:
        if self._w3e is None:
            return
        if self._tool == "grass":
            if self._grass.path is None or not (0 <= gx <= self._w3e.grid_w - 1 and 0 <= gy <= self._w3e.grid_h - 1):
                self._last_stroke_grid = None
                return
            before = None if self._stroke_pushed else self._grass.snapshot()
            if self._apply_stroke_segment(self._last_stroke_grid or (gx, gy), (gx, gy)):
                self._grass_changed(before)
                self._stroke_pushed = True
            self._last_stroke_grid = (gx, gy)
            return
        if self._tool == "d4_splat":
            bundle = self.gl_view._d4_splat_bundle
            if bundle is None:
                return
            before = None if self._stroke_pushed else bundle.splat.copy()
            changed = self._apply_stroke_segment(self._last_stroke_grid or (gx, gy), (gx, gy))
            self._last_stroke_grid = (gx, gy)
            if changed:
                if before is not None:
                    self._push_undo(include_terrain=False, include_units=False, include_regions=False,
                                    include_doodads=False, splat=before)
                    self._stroke_pushed = True
                self._set_dirty(True, parts={"d4_splat"})
                self.gl_view.refresh_d4_splat_gl()
            return
        if self._tool == "terrain_copy" and self._tcopy_drag_start is not None:
            gxc = max(0.0, min(self._w3e.grid_w - 1.0, gx))
            gyc = max(0.0, min(self._w3e.grid_h - 1.0, gy))
            self._tcopy_drag_cur = (gxc, gyc)
            self._sync_terrain_copy_overlay()
            return
        if self._tool == "terrain_copy" and self._tcopy_select_mode == "lasso" and self._tcopy_lasso_pts and not self._tcopy_paste_mode:
            gxc = max(0.0, min(self._w3e.grid_w - 1.0, gx))
            gyc = max(0.0, min(self._w3e.grid_h - 1.0, gy))
            lx, ly = self._tcopy_lasso_pts[-1]
            if math.hypot(gxc - lx, gyc - ly) >= 0.35:
                self._tcopy_lasso_dragged = True
                self._tcopy_lasso_pts.append((gxc, gyc))
                self._sync_terrain_copy_overlay()
            return
        if self._terrain_line_start is not None:
            gxc = max(0.0, min(self._w3e.grid_w - 1.0, gx))
            gyc = max(0.0, min(self._w3e.grid_h - 1.0, gy))
            self._terrain_line_cur = (gxc, gyc)
            w0 = self._w3e.grid_to_world(*self._terrain_line_start)
            w1 = self._w3e.grid_to_world(gxc, gyc)
            guide = [(w0[0] + (w1[0] - w0[0]) * (k / 16.0), w0[1] + (w1[1] - w0[1]) * (k / 16.0)) for k in range(17)]
            dist_g = math.hypot(gxc - self._terrain_line_start[0], gyc - self._terrain_line_start[1])
            lbl = f"🛣 直线铺路: {dist_g:.1f} 格" if self._tool == "tex" else f"📐 线性坡道: {dist_g:.1f} 格"
            self.gl_view.set_placement_overlay(guide=guide, label=lbl)
            return
        if self._tool == "place_doodad":
            if self._doodad_place_mode == "brush":
                if self._scatter_doodads_at(gx, gy):
                    self._set_dirty(True)
                    self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
                return
            if self._doodad_place_mode == "erase":
                if self._erase_doodads_at(gx, gy):
                    self._set_dirty(True)
                    self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
                return
            if self._doodad_drag_start is not None:
                gxc = max(0.0, min(self._w3e.grid_w - 1.0, gx))
                gyc = max(0.0, min(self._w3e.grid_h - 1.0, gy))
                self._doodad_drag_cur = (gxc, gyc)
                guide, pts, closed, lbl = self._compute_doodad_pattern(self._doodad_place_mode, self._doodad_drag_start, (gxc, gyc))
                self.gl_view.set_placement_overlay(guide=guide, points=[(p[0], p[1]) for p in pts], closed=closed, label=lbl)
                return
        if self._tool in ("tex", "cliff", "height", "water", "flags", "pathing"):
            if self._last_stroke_grid:
                ch = self._apply_stroke_segment(self._last_stroke_grid, (gx, gy))
            else:
                ch = self._apply_pathing_brush(gx, gy) if self._tool == "pathing" else self._apply_terrain_brush(gx, gy)
            self._last_stroke_grid = (gx, gy)
            if ch:
                if self._tool == "pathing":
                    self._set_dirty(True, parts={"wpm"})
                    self.gl_view.mark_terrain_dirty(rebuild_minimap=False, mesh_dirty=False, doodads_dirty=False)
                else:
                    self._set_dirty(True, parts={"terrain", "wpm"})
                    self.gl_view.mark_terrain_dirty(rebuild_minimap=False, doodads_dirty=False)
        elif self._tool == "region" and self._region_drag_start is not None:
            self._region_drag_cur = (max(0.0, min(self._w3e.grid_w - 1.0, gx)), max(0.0, min(self._w3e.grid_h - 1.0, gy)))
            self.gl_view.set_selection(self._selected_unit_idx, self._selected_region_idx, (self._region_drag_start, self._region_drag_cur))
        elif self._tool == "select_unit" and (self._dragging_unit or self._dragging_doodad):
            gxc = max(0.0, min(self._w3e.grid_w - 1.0, gx))
            gyc = max(0.0, min(self._w3e.grid_h - 1.0, gy))
            wx, wy = self._w3e.grid_to_world(gxc, gyc)
            if self._drag_last_world is None:
                self._drag_last_world = (wx, wy)
                return
            dx = wx - self._drag_last_world[0]
            dy = wy - self._drag_last_world[1]
            if abs(dx) < 1e-3 and abs(dy) < 1e-3:
                return
            self._drag_last_world = (wx, wy)
            u_idxs = self._selected_unit_idxs or ({self._selected_unit_idx} if self._selected_unit_idx is not None else set())
            d_idxs = self._selected_doodad_idxs or ({self._selected_doodad_idx} if self._selected_doodad_idx is not None else set())
            # 仅在首次产生实际拖动位移时才压撤销栈并临时移出被拖拽装饰物所在分块（纯点击选中零开销）
            if not self._drag_undo_pushed:
                self._push_undo(
                    include_terrain=False,
                    include_regions=False,
                    include_units=bool(u_idxs),
                    include_doodads=bool(d_idxs),
                )
                self._drag_undo_pushed = True
                if d_idxs:
                    self.gl_view.set_dragging_doodads(set(d_idxs))
            self._drag_moved = True
            for ui in u_idxs:
                if 0 <= ui < len(self._units):
                    u = self._units[ui]
                    u.x = round(u.x + dx, 1)
                    u.y = round(u.y + dy, 1)
                    if not self._keep_height_on_copy:
                        ugx, ugy = self._w3e.world_to_grid(u.x, u.y)
                        u.z = round(self.gl_view.sample_ground_z(ugx, ugy), 1)
            for di in d_idxs:
                if 0 <= di < len(self._doodads):
                    d = self._doodads[di]
                    d.x = round(d.x + dx, 1)
                    d.y = round(d.y + dy, 1)
                    if not self._keep_height_on_copy:
                        dgx, dgy = self._w3e.world_to_grid(d.x, d.y)
                        d.z = round(self.gl_view.sample_ground_z(dgx, dgy), 1)
            dirty_p = set()
            if u_idxs:
                dirty_p.add("units")
            if d_idxs:
                dirty_p.add("doodads")
            self._set_dirty(True, parts=dirty_p or {"units", "doodads"})
            self._sync_selected_unit_fields()
            self.gl_view.update()

    def _on_left_up(self) -> None:
        need_sync = False
        if self._tcopy_drag_start is not None and self._tcopy_drag_cur is not None and self._w3e is not None:
            g0, g1 = self._tcopy_drag_start, self._tcopy_drag_cur
            self._tcopy_drag_start = self._tcopy_drag_cur = None
            picked = rect_select_vertices(self._w3e, g0[0], g0[1], g1[0], g1[1])
            mods = QApplication.keyboardModifiers()
            if bool(mods & Qt.KeyboardModifier.ShiftModifier):
                self._tcopy_selected_verts |= picked
            elif bool(mods & Qt.KeyboardModifier.ControlModifier):
                self._tcopy_selected_verts -= picked
            else:
                self._tcopy_selected_verts = picked
            self._sync_terrain_copy_overlay()
            self._rebuild_tool_options()
            self.on_log("INFO", f"已框选 {len(self._tcopy_selected_verts)} 个地形格点（按 Ctrl+C 复制）。")
        if self._tool == "terrain_copy" and self._tcopy_select_mode == "lasso" and self._tcopy_lasso_dragged:
            # 自由手绘套索松手自动首尾闭合
            self._tcopy_lasso_dragged = False
            if len(self._tcopy_lasso_pts) >= 3:
                self._finish_terrain_lasso(QApplication.keyboardModifiers() or self._tcopy_lasso_press_mods)
        if self._terrain_line_start is not None and self._terrain_line_cur is not None and self._w3e is not None:
            g0, g1 = self._terrain_line_start, self._terrain_line_cur
            self._terrain_line_start = self._terrain_line_cur = None
            self.gl_view.set_placement_overlay()
            self._push_undo()
            ch = False
            if self._tool == "tex":
                ch = self._apply_terrain_brush(*g0)
                if self._apply_stroke_segment(g0, g1):
                    ch = True
            elif self._tool == "height" and self._height_mode == "slope":
                ch = self._apply_height_slope_line(g0, g1)
            if ch:
                self._set_dirty(True)
                self.gl_view.mark_terrain_dirty(rebuild_minimap=False)
                need_sync = True

        if self._doodad_drag_start is not None and self._doodad_drag_cur is not None and self._w3e is not None:
            g0, g1 = self._doodad_drag_start, self._doodad_drag_cur
            self._doodad_drag_start = self._doodad_drag_cur = None
            self.gl_view.set_placement_overlay()
            _guide, pts, _closed, _lbl = self._compute_doodad_pattern(self._doodad_place_mode, g0, g1)
            if pts:
                self._push_undo()
                new_idxs: List[int] = []
                for wx, wy, oang in pts:
                    nd = self._make_placed_doodad(wx, wy, override_ang=oang)
                    if nd is not None:
                        self._doodads.append(nd)
                        new_idxs.append(len(self._doodads) - 1)
                if new_idxs:
                    self._selected_doodad_idxs = set(new_idxs)
                    self._selected_doodad_idx = new_idxs[-1]
                    self._selected_unit_idx = None
                    self._selected_unit_idxs.clear()
                    self._set_dirty(True)
                    self._refresh_unit_tree()
                    self._sync_selected_unit_fields()
                    self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
                    self.gl_view.set_selection(
                        None, self._selected_region_idx,
                        doodad_idx=self._selected_doodad_idx, doodad_idxs=self._selected_doodad_idxs,
                    )
                    need_sync = True
                    self.on_log("OK", f"已批量摆放 {len(new_idxs)} 个装饰物。")

        if self._region_drag_start is not None and self._region_drag_cur is not None and self._w3e is not None:
            (g0x, g0y), (g1x, g1y) = self._region_drag_start, self._region_drag_cur
            self._region_drag_start = self._region_drag_cur = None
            if abs(g1x - g0x) >= 0.5 and abs(g1y - g0y) >= 0.5:
                w0x, w0y = self._w3e.grid_to_world(min(g0x, g1x), min(g0y, g1y))
                w1x, w1y = self._w3e.grid_to_world(max(g0x, g1x), max(g0y, g1y))
                next_id = max((r.region_id for r in self._regions), default=-1) + 1
                pal = [(128, 128, 255), (56, 189, 248), (52, 211, 153), (251, 191, 36), (244, 114, 182)]
                self._push_undo()
                self._regions.append(
                    MapRegion(f"Region_{next_id:03d}", round(w0x, 1), round(w0y, 1), round(w1x, 1), round(w1y, 1), next_id, color_rgb=pal[next_id % len(pal)])
                )
                self._selected_region_idx = len(self._regions) - 1
                self._set_dirty(True)
                self._rebuild_tool_options()
                need_sync = True
            self.gl_view.set_selection(self._selected_unit_idx, self._selected_region_idx, None)

        if self._dragging_unit or self._dragging_doodad:
            was_dood = self._dragging_doodad
            moved = self._drag_moved
            d_idxs = set(self._selected_doodad_idxs) or ({self._selected_doodad_idx} if self._selected_doodad_idx is not None else set())
            self._dragging_unit = False
            self._dragging_doodad = False
            self._drag_moved = False
            self._drag_undo_pushed = False
            self._drag_last_world = None
            if moved:
                if was_dood:
                    self.gl_view.set_dragging_doodads(None)
                    self.gl_view.mark_doodad_indices_dirty(d_idxs)
                    self.gl_view.update()
                self._refresh_unit_tree()
                need_sync = True
        if self._stroke_pushed:
            self._stroke_pushed = False
            if self._tool == "grass":
                self._push_grass()
            if self._tool in ("tex", "cliff", "height", "water", "flags"):
                self.gl_view._minimap_dirty = True
            if self._tool in ("cliff", "height") or (self._tool == "flags" and self._flag_mode in ("ramp_on", "ramp_off")):
                self.gl_view.mark_doodads_dirty()
            self.gl_view.update()
            if self._tool == "place_doodad":
                self._refresh_unit_tree()
                self._sync_selected_unit_fields()
            need_sync = True
        self._last_stroke_grid = None
        self._stroke_base_layers = None
        self._plateau_target_h = None
        if need_sync and self._dirty:
            self._schedule_autosync()

    def _on_hover(self, gx_f: float, gy_f: float) -> None:
        if self._w3e is None:
            return
        gx, gy = int(round(gx_f)), int(round(gy_f))
        if self._w3e.in_bounds(gx, gy):
            wx, wy = self._w3e.grid_to_world(gx_f, gy_f)
            wz = self.gl_view.sample_ground_z(gx_f, gy_f)
            layer = self._w3e.get_layer(gx, gy)
            ti = self._w3e.get_tex(gx, gy)
            tcode = self._w3e.ground_tiles[ti] if ti < len(self._w3e.ground_tiles) else "?"
            tags = [t for cond, t in ((self._w3e.has_water(gx, gy), "水面"), (self._w3e.has_ramp(gx, gy), "斜坡"), (self._w3e.has_blight(gx, gy), "荒芜"), (self._w3e.has_boundary(gx, gy), "边界")) if cond]
            extra = (" | " + "/".join(tags)) if tags else ""
            self.lbl_cursor.setText(f"WE坐标: ({wx:.0f}, {wy:.0f}, Z={wz:.0f})   网格: ({gx}, {gy})   层高: {layer}   纹理: {tcode}{extra}")

    # ── 单位 & 区域管理 ──────────────────────────────────────────────────────
    def _owner_label_to_id(self, lbl: str) -> int:
        for pid, text, _c in UNIT_OWNER_OPTIONS:
            if text == lbl:
                return pid
        return 0

    def _owner_id_to_label(self, pid: int) -> str:
        for p, text, _c in UNIT_OWNER_OPTIONS:
            if p == pid:
                return text
        return UNIT_OWNER_OPTIONS[0][1]

    # ── 场景文件夹持久化 & 分类整理大纲（单位 + 装饰物） ─────────────────────
    def _scene_folders_file(self) -> Optional[Path]:
        cfg = self.get_cfg()
        if not cfg.project_dir:
            return None
        return cfg.project_path / ".war3py_scene_folders.json"

    def _load_scene_folders(self) -> None:
        fp = self._scene_folders_file()
        self._scene_folders = []
        self._scene_item_folder = {}
        self._hidden_folders = set()
        if fp and fp.is_file():
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                self._scene_folders = [str(x) for x in data.get("folders", []) if str(x).strip()]
                self._scene_item_folder = {
                    str(k): str(v) for k, v in data.get("items", {}).items() if str(k).strip() and str(v).strip()
                }
                self._hidden_folders = {str(x) for x in data.get("hidden", []) if str(x).strip()}
            except Exception as exc:
                self.on_log("WARN", f"读取场景大纲分组失败 ({fp.name}): {exc}")
        self._sync_hidden_scene_keys()

    def _save_scene_folders(self) -> None:
        fp = self._scene_folders_file()
        if not fp:
            return
        try:
            payload = {
                "folders": self._scene_folders,
                "items": self._scene_item_folder,
                "hidden": sorted(self._hidden_folders),
            }
            fp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            st = fp.stat()
            self._disk_snapshot[str(fp)] = (st.st_mtime_ns, st.st_size)
            if str(fp) not in self._fs_watcher.files():
                self._fs_watcher.addPath(str(fp))
        except Exception as exc:
            self.on_log("WARN", f"保存场景大纲分组失败 ({fp.name}): {exc}")

    def _sync_hidden_scene_keys(self) -> None:
        if not self._hidden_folders:
            self.gl_view.set_hidden_scene_keys(set())
            return
        hkeys = {k for k, f in self._scene_item_folder.items() if f in self._hidden_folders}
        self.gl_view.set_hidden_scene_keys(hkeys)

    def _on_tree_drop_to_folder(self, kind: str, idx: int, target_folder: Optional[str]) -> None:
        if kind == "unit" and 0 <= idx < len(self._units):
            ikey = self._scene_item_key("unit", self._units[idx].creation_id, idx)
        elif kind == "doodad" and 0 <= idx < len(self._doodads):
            ikey = self._scene_item_key("doodad", self._doodads[idx].creation_id, idx)
        else:
            return
        if target_folder:
            if target_folder not in self._scene_folders:
                self._scene_folders.append(target_folder)
            self._scene_item_folder[ikey] = target_folder
        else:
            self._scene_item_folder.pop(ikey, None)
        self._save_scene_folders()
        self._sync_hidden_scene_keys()
        self._refresh_unit_tree()

    @staticmethod
    def _scene_item_key(kind: str, cid: int, fallback_idx: int) -> str:
        return f"{kind}:{cid if cid > 0 else fallback_idx + 1}"

    def _on_new_scene_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "新建分类文件夹", "输入文件夹名称（如：Boss区、装饰树林、玩家出生点）：")
        if not ok:
            return
        fname = name.strip()
        if not fname:
            return
        if fname not in self._scene_folders:
            self._scene_folders.append(fname)
            self._save_scene_folders()
        self._scene_group_mode = "folder"
        if hasattr(self, "cmb_scene_group"):
            self.cmb_scene_group.setCurrentIndex(0)
        self._refresh_unit_tree()

    def _get_selected_scene_ref(self) -> Optional[Tuple[str, int, str]]:
        if self._selected_unit_idx is not None and 0 <= self._selected_unit_idx < len(self._units):
            u = self._units[self._selected_unit_idx]
            return ("unit", self._selected_unit_idx, self._scene_item_key("unit", u.creation_id, self._selected_unit_idx))
        if self._selected_doodad_idx is not None and 0 <= self._selected_doodad_idx < len(self._doodads):
            d = self._doodads[self._selected_doodad_idx]
            return ("doodad", self._selected_doodad_idx, self._scene_item_key("doodad", d.creation_id, self._selected_doodad_idx))
        return None

    def _on_move_selected_to_folder(self) -> None:
        ikeys: List[str] = []
        for ui in sorted(self._selected_unit_idxs):
            if 0 <= ui < len(self._units):
                ikeys.append(self._scene_item_key("unit", self._units[ui].creation_id, ui))
        for di in sorted(self._selected_doodad_idxs):
            if 0 <= di < len(self._doodads):
                ikeys.append(self._scene_item_key("doodad", self._doodads[di].creation_id, di))
        if not ikeys:
            ref = self._get_selected_scene_ref()
            if ref is not None:
                ikeys.append(ref[2])
        if not ikeys:
            QMessageBox.information(self, "提示", "请先选中一个或多个单位/装饰物。")
            return
        choices = ["（移出文件夹 / 未分类）"] + list(self._scene_folders) + ["＋ 新建文件夹..."]
        picked, ok = QInputDialog.getItem(self, f"移入文件夹（共 {len(ikeys)} 项）", "选择目标分类文件夹：", choices, 0, False)
        if not ok or not picked:
            return
        if picked == "（移出文件夹 / 未分类）":
            for ik in ikeys:
                self._scene_item_folder.pop(ik, None)
        elif picked == "＋ 新建文件夹...":
            name, ok2 = QInputDialog.getText(self, "新建文件夹", "输入新文件夹名称：")
            if not ok2 or not name.strip():
                return
            fname = name.strip()
            if fname not in self._scene_folders:
                self._scene_folders.append(fname)
            for ik in ikeys:
                self._scene_item_folder[ik] = fname
        else:
            for ik in ikeys:
                self._scene_item_folder[ik] = picked
        self._save_scene_folders()
        self._sync_hidden_scene_keys()
        self._refresh_unit_tree()

    def _on_auto_organize_folders(self) -> None:
        menu = QMenu(self)
        act_type = menu.addAction("🏷 按对象类型自动归类到文件夹")
        act_player = menu.addAction("🚩 按玩家阵营自动归类单位")
        act_clean = menu.addAction("🧹 清理空文件夹")
        act_clear = menu.addAction("↺ 清空全部文件夹归类")
        chosen = menu.exec(self.mapToGlobal(self.rect().center()))
        if chosen is None:
            return
        if chosen == act_type:
            for idx, u in enumerate(self._units):
                ikey = self._scene_item_key("unit", u.creation_id, idx)
                fname = "出生点" if u.type_id == "sloc" else f"单位·{self._unit_name_map.get(u.type_id, u.type_id)}"
                if fname not in self._scene_folders:
                    self._scene_folders.append(fname)
                self._scene_item_folder[ikey] = fname
            for idx, d in enumerate(self._doodads):
                ikey = self._scene_item_key("doodad", d.creation_id, idx)
                fname = f"装饰·{self._doodad_name_map.get(d.type_id, d.type_id)}"
                if fname not in self._scene_folders:
                    self._scene_folders.append(fname)
                self._scene_item_folder[ikey] = fname
            self._scene_group_mode = "folder"
            if hasattr(self, "cmb_scene_group"):
                self.cmb_scene_group.setCurrentIndex(0)
            self._save_scene_folders()
            self._refresh_unit_tree()
            self.on_log("OK", "已按对象类型自动归类到文件夹。")
        elif chosen == act_player:
            for idx, u in enumerate(self._units):
                ikey = self._scene_item_key("unit", u.creation_id, idx)
                fname = f"玩家 P{u.player + 1}" if u.player < 12 else f"中立阵营 ({u.player})"
                if fname not in self._scene_folders:
                    self._scene_folders.append(fname)
                self._scene_item_folder[ikey] = fname
            self._scene_group_mode = "folder"
            if hasattr(self, "cmb_scene_group"):
                self.cmb_scene_group.setCurrentIndex(0)
            self._save_scene_folders()
            self._refresh_unit_tree()
            self.on_log("OK", "已按玩家阵营自动归类单位。")
        elif chosen == act_clean:
            used = set(self._scene_item_folder.values())
            before = len(self._scene_folders)
            self._scene_folders = [f for f in self._scene_folders if f in used]
            self._save_scene_folders()
            self._refresh_unit_tree()
            self.on_log("OK", f"已清理 {before - len(self._scene_folders)} 个空文件夹。")
        elif chosen == act_clear:
            self._scene_folders.clear()
            self._scene_item_folder.clear()
            self._save_scene_folders()
            self._refresh_unit_tree()
            self.on_log("OK", "已清空全部场景文件夹归类。")

    def _on_scene_tree_double_click(self, item: QTreeWidgetItem, _col: int) -> None:
        meta = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(meta, tuple) or len(meta) != 2:
            return
        kind, val = meta
        if kind == "folder_expand_all":
            self._expanded_full_folders.add(str(val))
            self._refresh_unit_tree()
            return
        if kind == "unit" and 0 <= val < len(self._units):
            u = self._units[val]
            self.gl_view.cam.target_x = u.x
            self.gl_view.cam.target_y = u.y
            self.gl_view.update()
        elif kind == "doodad" and 0 <= val < len(self._doodads):
            d = self._doodads[val]
            self.gl_view.cam.target_x = d.x
            self.gl_view.cam.target_y = d.y
            self.gl_view.update()

    @staticmethod
    def _copy_scene_text(text: str) -> bool:
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return False
        clipboard.setText(text)
        return True

    def _on_scene_tree_menu(self, pos) -> None:
        it = self.unit_tree.itemAt(pos)
        menu = QMenu(self)
        if it is not None:
            meta = it.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(meta, tuple) and len(meta) == 2:
                kind, val = meta
                if kind == "folder":
                    is_hid = val in self._hidden_folders
                    act_sel_f = menu.addAction("✅ 选中此文件夹内全部对象（用于镜像/旋转/拖拽）")
                    act_vis = menu.addAction("👁 显示此文件夹内对象" if is_hid else "🚫 隐藏此文件夹内对象")
                    act_py = menu.addAction("📋 复制文件夹 Python 坐标列表")
                    menu.addSeparator()
                    act_rn = menu.addAction("✏ 重命名文件夹")
                    act_del = menu.addAction("🗑 删除文件夹（保留内部对象）")
                    chosen = menu.exec(self.unit_tree.viewport().mapToGlobal(pos))
                    if chosen == act_sel_f:
                        self._select_folder_items(val)
                    elif chosen == act_vis:
                        if is_hid:
                            self._hidden_folders.discard(val)
                        else:
                            self._hidden_folders.add(val)
                        self._save_scene_folders()
                        self._sync_hidden_scene_keys()
                        self._refresh_unit_tree()
                    elif chosen == act_py:
                        pts: List[str] = []
                        for ui, u in enumerate(self._units):
                            if self._scene_item_folder.get(self._scene_item_key("unit", u.creation_id, ui)) == val:
                                pts.append(f"({u.x:.1f}, {u.y:.1f})  # {u.type_id}")
                        for di, d in enumerate(self._doodads):
                            if self._scene_item_folder.get(self._scene_item_key("doodad", d.creation_id, di)) == val:
                                pts.append(f"({d.x:.1f}, {d.y:.1f})  # {d.type_id}")
                        code = f"# 文件夹: {val}\nPOINTS = [\n    " + ",\n    ".join(pts) + "\n]"
                        self._copy_scene_text(code)
                        self.on_log("OK", f"已复制文件夹 [{val}] 的 {len(pts)} 个 Python 坐标到剪贴板。")
                    elif chosen == act_rn:
                        nn, ok = QInputDialog.getText(self, "重命名文件夹", "新名称：", text=val)
                        if ok and nn.strip() and nn.strip() != val:
                            new_f = nn.strip()
                            self._scene_folders = [new_f if f == val else f for f in self._scene_folders]
                            if val in self._hidden_folders:
                                self._hidden_folders.discard(val)
                                self._hidden_folders.add(new_f)
                            for k, v in list(self._scene_item_folder.items()):
                                if v == val:
                                    self._scene_item_folder[k] = new_f
                            self._save_scene_folders()
                            self._sync_hidden_scene_keys()
                            self._refresh_unit_tree()
                    elif chosen == act_del:
                        self._scene_folders = [f for f in self._scene_folders if f != val]
                        self._hidden_folders.discard(val)
                        for k, v in list(self._scene_item_folder.items()):
                            if v == val:
                                self._scene_item_folder.pop(k, None)
                        self._save_scene_folders()
                        self._sync_hidden_scene_keys()
                        self._refresh_unit_tree()
                    return
                elif kind in ("unit", "doodad"):
                    act_cam = menu.addAction("🎯 镜头定位到此对象")
                    act_py = menu.addAction("📋 复制 Python 坐标")
                    act_mov = menu.addAction("📂 移入文件夹...")
                    act_del = menu.addAction("🗑 删除此对象")
                    chosen = menu.exec(self.unit_tree.viewport().mapToGlobal(pos))
                    if chosen == act_cam:
                        self._on_scene_tree_double_click(it, 0)
                    elif chosen == act_py:
                        if kind == "unit" and 0 <= val < len(self._units):
                            u = self._units[val]
                            self._copy_scene_text(f"({u.x:.1f}, {u.y:.1f})  # {u.type_id}")
                            self.on_log("OK", f"已复制单位 [{u.type_id}] 坐标 ({u.x:.1f}, {u.y:.1f})。")
                        elif kind == "doodad" and 0 <= val < len(self._doodads):
                            d = self._doodads[val]
                            self._copy_scene_text(f"({d.x:.1f}, {d.y:.1f})  # {d.type_id}")
                            self.on_log("OK", f"已复制装饰物 [{d.type_id}] 坐标 ({d.x:.1f}, {d.y:.1f})。")
                    elif chosen == act_mov:
                        self._on_move_selected_to_folder()
                    elif chosen == act_del:
                        self.delete_selected()
                    return
        act_new = menu.addAction("📁+ 新建分类文件夹")
        chosen = menu.exec(self.unit_tree.viewport().mapToGlobal(pos))
        if chosen == act_new:
            self._on_new_scene_folder()

    def _select_folder_items(self, folder_name: str) -> None:
        """选中指定文件夹内的全部单位与装饰物，并切换到选择工具以便执行群组变换。"""
        u_idxs = [
            ui for ui, u in enumerate(self._units)
            if self._scene_item_folder.get(self._scene_item_key("unit", u.creation_id, ui)) == folder_name
        ]
        d_idxs = [
            di for di, d in enumerate(self._doodads)
            if self._scene_item_folder.get(self._scene_item_key("doodad", d.creation_id, di)) == folder_name
        ]
        self._selected_unit_idxs = set(u_idxs)
        self._selected_doodad_idxs = set(d_idxs)
        self._selected_unit_idx = u_idxs[0] if u_idxs else None
        self._selected_doodad_idx = d_idxs[0] if (not u_idxs and d_idxs) else None
        if self._tool != "select_unit":
            self._set_tool("select_unit")
        else:
            self._rebuild_tool_options()
        self._sync_selected_unit_fields()
        self.gl_view.set_selection(
            self._selected_unit_idx, self._selected_region_idx,
            doodad_idx=self._selected_doodad_idx,
            unit_idxs=self._selected_unit_idxs, doodad_idxs=self._selected_doodad_idxs,
        )
        self.on_log("OK", f"已选中文件夹 [{folder_name}] 内的 {len(u_idxs)} 个单位、{len(d_idxs)} 个装饰物。")

    def _popup_mirror_clone_menu(self) -> None:
        menu = QMenu(self)
        a1 = menu.addAction("↔ 地图中心左右镜像克隆 (2P对称)")
        a2 = menu.addAction("↕ 地图中心上下镜像克隆 (2P对称)")
        a3 = menu.addAction("🔄 地图中心 180° 旋转对称克隆 (MOBA斜角对称)")
        a4 = menu.addAction("❖ 地图中心四象限对称克隆 (4P对称)")
        chosen = menu.exec(self.mapToGlobal(self.rect().center()))
        if chosen == a1:
            self._apply_selection_transform("clone_map_x")
        elif chosen == a2:
            self._apply_selection_transform("clone_map_y")
        elif chosen == a3:
            self._apply_selection_transform("clone_point180")
        elif chosen == a4:
            self._apply_selection_transform("clone_quad4")

    def _popup_align_menu(self) -> None:
        menu = QMenu(self)
        a1 = menu.addAction("━ 水平对齐（统一 Y 坐标）")
        a2 = menu.addAction("┃ 垂直对齐（统一 X 坐标）")
        a3 = menu.addAction("⫴ 水平等距分布（≥3个对象）")
        a4 = menu.addAction("☰ 垂直等距分布（≥3个对象）")
        menu.addSeparator()
        a5 = menu.addAction("🧲 吸附到 64 网格点")
        a6 = menu.addAction("🧲 吸附到 128 标准地形格点")
        chosen = menu.exec(self.mapToGlobal(self.rect().center()))
        if chosen == a1:
            self._apply_selection_transform("align_y")
        elif chosen == a2:
            self._apply_selection_transform("align_x")
        elif chosen == a3:
            self._apply_selection_transform("dist_x")
        elif chosen == a4:
            self._apply_selection_transform("dist_y")
        elif chosen == a5:
            self._apply_selection_transform("snap_64")
        elif chosen == a6:
            self._apply_selection_transform("snap_128")

    def _popup_batch_scale_menu(self) -> None:
        menu = QMenu(self)
        a1 = menu.addAction("➖ 模型整体缩小 (×0.8)")
        a2 = menu.addAction("➕ 模型整体放大 (×1.25)")
        menu.addSeparator()
        a3 = menu.addAction("⚖ 统一设为指定缩放...")
        a4 = menu.addAction("✖ 按自定义倍率缩放...")
        a5 = menu.addAction("🎲 随机模型缩放 (0.85~1.15×)")
        chosen = menu.exec(self.mapToGlobal(self.rect().center()))
        if chosen == a1:
            self._apply_selection_transform("bscale_mul_0.8")
        elif chosen == a2:
            self._apply_selection_transform("bscale_mul_1.25")
        elif chosen == a3:
            self._apply_selection_transform("bscale_set")
        elif chosen == a4:
            self._apply_selection_transform("bscale_mul_custom")
        elif chosen == a5:
            self._apply_selection_transform("bscale_rand")

    def _popup_orient_menu(self) -> None:
        menu = QMenu(self)
        a1 = menu.addAction("🎯 全部面向群组中心")
        a2 = menu.addAction("💥 全部背向群组中心")
        a3 = menu.addAction("🎲 随机自然微调（微偏移+随机朝向+缩放）")
        a4 = menu.addAction("⛰ 全部重新贴合当前地面高度 Z")
        chosen = menu.exec(self.mapToGlobal(self.rect().center()))
        if chosen == a1:
            self._apply_selection_transform("face_in")
        elif chosen == a2:
            self._apply_selection_transform("face_out")
        elif chosen == a3:
            self._apply_selection_transform("jitter")
        elif chosen == a4:
            self._apply_selection_transform("ground")

    def _apply_selection_transform(self, action: str) -> None:
        """对当前选中的所有单位与装饰物执行几何变换、对称克隆、编队或批量属性修改（全部支持 Ctrl+Z 撤销）。"""
        if self._w3e is None:
            return
        u_idxs = sorted(i for i in self._selected_unit_idxs if 0 <= i < len(self._units))
        d_idxs = sorted(i for i in self._selected_doodad_idxs if 0 <= i < len(self._doodads))
        if not u_idxs and self._selected_unit_idx is not None and 0 <= self._selected_unit_idx < len(self._units):
            u_idxs = [self._selected_unit_idx]
        if not d_idxs and self._selected_doodad_idx is not None and 0 <= self._selected_doodad_idx < len(self._doodads):
            d_idxs = [self._selected_doodad_idx]
        objs = [self._units[i] for i in u_idxs] + [self._doodads[i] for i in d_idxs]
        if not objs:
            self.gl_view.set_placement_overlay(label="⚠ 请先点选或框选至少 1 个单位/装饰物")
            self._hud_hint_timer.start()
            return

        sample_z = self.gl_view.sample_ground_z
        keep_z = self._keep_height_on_copy
        map_cx, map_cy = self._w3e.grid_to_world((self._w3e.grid_w - 1) * 0.5, (self._w3e.grid_h - 1) * 0.5)
        desc = ""

        if action == "rot_custom":
            deg, ok = QInputDialog.getDouble(self, "自定义整体旋转", "输入绕群组中心旋转的角度（逆时针为正，如 45 / -45 / 180）：", 45.0, -360.0, 360.0, 1)
            if not ok or abs(deg) < 1e-4:
                return
            self._push_undo(include_terrain=False, include_regions=False)
            _tr_rotate(objs, deg, self._w3e, sample_z, keep_z=keep_z)
            desc = f"已整体旋转 {deg:.1f}°（{len(objs)} 个对象）"
        elif action == "batch_replace_id":
            default_id = objs[0].type_id
            new_id, ok = QInputDialog.getText(self, "批量替换类型 ID", f"将选中的 {len(objs)} 个对象替换为新 4 位 ID（如 hfoo / LTlt / WTtw）：", text=default_id)
            new_id = (new_id or "").strip()[:4]
            if not ok or len(new_id) != 4:
                return
            self._push_undo(include_terrain=False, include_regions=False)
            for ui in u_idxs:
                self._units[ui].type_id = new_id
                self._units[ui].name_hint = self._unit_name_map.get(new_id, new_id)
            for di in d_idxs:
                self._doodads[di].type_id = new_id
            desc = f"已批量替换 {len(objs)} 个对象为 [{new_id}]"
        elif action == "batch_owner":
            if not u_idxs:
                QMessageBox.information(self, "提示", "当前选区中没有单位（装饰物无所属玩家）。")
                return
            opts = [o[1] for o in UNIT_OWNER_OPTIONS]
            picked, ok = QInputDialog.getItem(self, "批量修改单位所属玩家", f"为选中的 {len(u_idxs)} 个单位指定新归属：", opts, 0, False)
            if not ok or not picked:
                return
            pid = self._owner_label_to_id(picked)
            self._push_undo(include_terrain=False, include_regions=False)
            for ui in u_idxs:
                self._units[ui].player = pid
            desc = f"已将 {len(u_idxs)} 个单位归属改为 {picked}"
        elif action == "bscale_set":
            val, ok = QInputDialog.getDouble(self, "批量统一缩放", f"将选中的 {len(objs)} 个对象统一设为缩放倍率（0.2~4.0）：", 1.0, 0.2, 4.0, 2)
            if not ok:
                return
            self._push_undo(include_terrain=False, include_regions=False)
            for o in objs:
                if isinstance(o, PlacedUnit):
                    o.scale = round(max(0.2, min(4.0, val)), 2)
                else:
                    o.scale_x = o.scale_y = o.scale_z = round(max(0.2, min(4.0, val)), 2)
            desc = f"已将 {len(objs)} 个对象缩放统一设为 {val:.2f}"
        elif action in ("bscale_mul_0.8", "bscale_mul_1.25", "bscale_mul_custom", "bscale_rand"):
            if action == "bscale_mul_custom":
                fac, ok = QInputDialog.getDouble(self, "按倍率批量缩放", f"在各自当前大小基础上乘以倍率（如 0.7 / 1.5）：", 1.2, 0.1, 5.0, 2)
                if not ok:
                    return
            elif action == "bscale_mul_0.8":
                fac = 0.8
            elif action == "bscale_mul_1.25":
                fac = 1.25
            else:
                fac = 0.0
            self._push_undo(include_terrain=False, include_regions=False)
            for o in objs:
                f = random.uniform(0.85, 1.15) if action == "bscale_rand" else fac
                if isinstance(o, PlacedUnit):
                    o.scale = round(max(0.2, min(4.0, o.scale * f)), 2)
                else:
                    o.scale_x = round(max(0.2, min(4.0, o.scale_x * f)), 2)
                    o.scale_y = round(max(0.2, min(4.0, o.scale_y * f)), 2)
                    o.scale_z = round(max(0.2, min(4.0, o.scale_z * f)), 2)
            desc = f"已随机缩放 {len(objs)} 个对象" if action == "bscale_rand" else f"已将 {len(objs)} 个对象等比缩放 ×{fac:.2f}"
        elif action == "batch_angle":
            deg, ok = QInputDialog.getDouble(self, "批量统一朝向", f"将选中的 {len(objs)} 个对象朝向统一设为（0~360°）：", 270.0, -360.0, 360.0, 1)
            if not ok:
                return
            self._push_undo(include_terrain=False, include_regions=False)
            ang = round(deg % 360.0, 1)
            for o in objs:
                o.angle_deg = ang
            desc = f"已将 {len(objs)} 个对象朝向统一设为 {ang:.1f}°"
        elif action == "batch_z":
            cur_z = objs[0].z
            nz, ok = QInputDialog.getDouble(self, "批量设置高度 Z", f"将选中的 {len(objs)} 个对象高度 Z 统一设为：", cur_z, -2000.0, 5000.0, 1)
            if not ok:
                return
            self._push_undo(include_terrain=False, include_regions=False)
            for o in objs:
                o.z = round(nz, 1)
            desc = f"已将 {len(objs)} 个对象高度 Z 统一设为 {nz:.1f}"
        elif action.startswith("clone_"):
            cmode = action[len("clone_"):]
            self._push_undo(include_terrain=False, include_regions=False)
            new_u, new_d = _tr_mirror_clone(
                [self._units[i] for i in u_idxs],
                [self._doodads[i] for i in d_idxs],
                cmode, self._next_unit_cid, self._next_doodad_cid, self._w3e, sample_z,
                pivot=(map_cx, map_cy), keep_z=keep_z,
            )
            u_start, d_start = len(self._units), len(self._doodads)
            self._units.extend(new_u)
            self._doodads.extend(new_d)
            self._next_unit_cid += len(new_u)
            self._next_doodad_cid += len(new_d)
            self._selected_unit_idxs = set(range(u_start, len(self._units)))
            self._selected_doodad_idxs = set(range(d_start, len(self._doodads)))
            self._selected_unit_idx = u_start if new_u else None
            self._selected_doodad_idx = d_start if (not new_u and new_d) else None
            desc = f"已对称克隆新增 {len(new_u)} 个单位、{len(new_d)} 个装饰物"
        else:
            self._push_undo(include_terrain=False, include_regions=False)
            if action == "mirror_x":
                _tr_mirror(objs, "x", self._w3e, sample_z, keep_z=keep_z)
                desc = f"已水平镜像翻转 {len(objs)} 个对象"
            elif action == "mirror_y":
                _tr_mirror(objs, "y", self._w3e, sample_z, keep_z=keep_z)
                desc = f"已垂直镜像翻转 {len(objs)} 个对象"
            elif action == "rot_90":
                _tr_rotate(objs, 90.0, self._w3e, sample_z, keep_z=keep_z)
                desc = f"已整体左转 90°（{len(objs)} 个对象）"
            elif action == "rot_-90":
                _tr_rotate(objs, -90.0, self._w3e, sample_z, keep_z=keep_z)
                desc = f"已整体右转 90°（{len(objs)} 个对象）"
            elif action == "scale_0.8":
                _tr_scale_spacing(objs, 0.8, self._w3e, sample_z, keep_z=keep_z)
                desc = f"已聚拢队形间距 0.8×（{len(objs)} 个对象）"
            elif action == "scale_1.25":
                _tr_scale_spacing(objs, 1.25, self._w3e, sample_z, keep_z=keep_z)
                desc = f"已散开队形间距 1.25×（{len(objs)} 个对象）"
            elif action in ("align_x", "align_y", "dist_x", "dist_y", "snap_64", "snap_128"):
                _tr_align_dist(objs, action, self._w3e, sample_z, keep_z=keep_z)
                desc = f"已执行对齐/分布（{len(objs)} 个对象）"
            elif action in ("form_grid", "form_ring"):
                fmode = "grid" if action == "form_grid" else "ring"
                _tr_formation(objs, fmode, self._doodad_spacing, self._w3e, sample_z, keep_z=keep_z)
                desc = f"已重排为{'方阵' if fmode == 'grid' else '圆环'}（{len(objs)} 个对象）"
            elif action in ("face_in", "face_out", "jitter", "ground"):
                _tr_formation(objs, action, self._doodad_spacing, self._w3e, sample_z, keep_z=keep_z)
                desc = f"已更新朝向/贴地微调（{len(objs)} 个对象）"
            else:
                return

        self._set_dirty(True)
        self._refresh_unit_tree()
        self._sync_selected_unit_fields()
        if self._tool == "select_unit":
            self._rebuild_tool_options()
        self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
        self.gl_view.set_selection(
            self._selected_unit_idx, self._selected_region_idx,
            doodad_idx=self._selected_doodad_idx,
            unit_idxs=self._selected_unit_idxs, doodad_idxs=self._selected_doodad_idxs,
        )
        self.gl_view.set_placement_overlay(label=f"✅ {desc}")
        self._hud_hint_timer.start()
        self._schedule_autosync()
        self.on_log("OK", desc)

    def _refresh_unit_tree(self) -> None:
        # 保留用户当前已展开的文件夹/分组节点状态，避免刷新后折叠回初始状态
        prev_expanded: set[str] = set()
        for ti in range(self.unit_tree.topLevelItemCount()):
            top_it = self.unit_tree.topLevelItem(ti)
            if top_it is not None and top_it.isExpanded():
                tmeta = top_it.data(0, Qt.ItemDataRole.UserRole)
                if isinstance(tmeta, tuple) and len(tmeta) == 2 and tmeta[0] in ("folder", "group"):
                    prev_expanded.add(str(tmeta[1]))

        self.unit_tree.setUpdatesEnabled(False)
        self.unit_tree.blockSignals(True)
        try:
            self.unit_tree.clear()
            q = self.ed_scene_search.text().strip().lower() if hasattr(self, "ed_scene_search") else ""
            flt = self._scene_type_filter
            mode = self._scene_group_mode

            entries: List[Tuple[str, int, str, str, str, str, str]] = []
            # 统计每个文件夹/分组的真实总数（即使子项折叠也显示精确数量）
            group_total_counts: Dict[str, int] = {}
            group_shown_counts: Dict[str, int] = {}
            group_omitted_counts: Dict[str, int] = {}

            if flt in ("all", "unit"):
                for idx, u in enumerate(self._units):
                    disp = f"★ P{u.player + 1} 出生点" if u.type_id == "sloc" else f"🧍 {u.type_id} {self._unit_name_map.get(u.type_id, u.type_id)}"
                    p_str = f"P{u.player + 1}" if u.player < 12 else f"中立{u.player}"
                    ikey = self._scene_item_key("unit", u.creation_id, idx)
                    if mode == "type":
                        gkey = "出生点" if u.type_id == "sloc" else f"单位·{self._unit_name_map.get(u.type_id, u.type_id)}"
                    elif mode == "player":
                        gkey = p_str
                    else:
                        gkey = self._scene_item_folder.get(ikey, "")
                    if q and (q not in disp.lower()) and (q not in p_str.lower()) and (q not in gkey.lower()):
                        continue
                    if gkey:
                        group_total_counts[gkey] = group_total_counts.get(gkey, 0) + 1
                        group_shown_counts[gkey] = group_shown_counts.get(gkey, 0) + 1
                    entries.append(("unit", idx, disp, p_str, f"{u.x:.0f},{u.y:.0f}", gkey, ikey))

            omitted_doodads = 0
            # 单文件夹默认最多建 60 个子项、全局默认最多建 400 个装饰物项（搜索时上限 500），彻底消除上万装饰物建树卡顿
            per_folder_cap = 60
            root_doodad_limit = 300 if not q else 500
            total_doodad_limit = 600 if not q else 500
            root_doodad_added = 0
            total_doodad_added = 0
            if flt in ("all", "doodad"):
                sel_d = self._selected_doodad_idx
                full_exp = self._expanded_full_folders
                dname_map = self._doodad_name_map
                item_folder = self._scene_item_folder
                for idx, d in enumerate(self._doodads):
                    dname = dname_map.get(d.type_id, d.type_id)
                    ikey = f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}"
                    if mode == "type":
                        gkey = f"装饰·{dname}"
                    elif mode == "player":
                        gkey = "装饰物"
                    else:
                        gkey = item_folder.get(ikey, "")
                    if q:
                        if (q not in d.type_id.lower()) and (q not in dname.lower()) and (q not in gkey.lower()):
                            continue
                    if gkey:
                        group_total_counts[gkey] = group_total_counts.get(gkey, 0) + 1
                    is_selected_item = (idx == sel_d)
                    if gkey:
                        in_full = (mode == "folder" and gkey in full_exp)
                        cur_g = group_shown_counts.get(gkey, 0)
                        if not is_selected_item and not in_full:
                            if q:
                                if total_doodad_added >= total_doodad_limit:
                                    group_omitted_counts[gkey] = group_omitted_counts.get(gkey, 0) + 1
                                    continue
                            else:
                                if cur_g >= per_folder_cap or total_doodad_added >= total_doodad_limit:
                                    group_omitted_counts[gkey] = group_omitted_counts.get(gkey, 0) + 1
                                    continue
                        group_shown_counts[gkey] = cur_g + 1
                    else:
                        if not is_selected_item and (root_doodad_added >= root_doodad_limit or total_doodad_added >= total_doodad_limit):
                            omitted_doodads += 1
                            continue
                        root_doodad_added += 1
                    disp = f"🌲 {d.type_id} {dname}"
                    entries.append(("doodad", idx, disp, "装饰", f"{d.x:.0f},{d.y:.0f}", gkey, ikey))
                    total_doodad_added += 1

            folder_nodes: Dict[str, QTreeWidgetItem] = {}
            if mode == "folder":
                for fname in self._scene_folders:
                    if q and q not in fname.lower() and fname not in group_total_counts:
                        continue
                    fnode = QTreeWidgetItem([f"📁 {fname}", "", ""])
                    fnode.setData(0, Qt.ItemDataRole.UserRole, ("folder", fname))
                    self.unit_tree.addTopLevelItem(fnode)
                    folder_nodes[fname] = fnode

            for kind, idx, disp, owner_col, coord_col, gkey, _ikey in entries:
                it = QTreeWidgetItem([disp, owner_col, coord_col])
                it.setData(0, Qt.ItemDataRole.UserRole, (kind, idx))
                if gkey:
                    parent = folder_nodes.get(gkey)
                    if parent is None:
                        prefix = "📁" if mode == "folder" else ("🏷" if mode == "type" else "🚩")
                        parent = QTreeWidgetItem([f"{prefix} {gkey}", "", ""])
                        parent.setData(0, Qt.ItemDataRole.UserRole, ("folder" if mode == "folder" else "group", gkey))
                        self.unit_tree.addTopLevelItem(parent)
                        folder_nodes[gkey] = parent
                    parent.addChild(it)
                else:
                    self.unit_tree.addTopLevelItem(it)

            if omitted_doodads > 0:
                hint_it = QTreeWidgetItem([f"⋯ 其余 {omitted_doodads} 个装饰物已折叠防卡顿（输入关键词可搜全部）", "", ""])
                hint_it.setFlags(Qt.ItemFlag.NoItemFlags)
                self.unit_tree.addTopLevelItem(hint_it)

            for gname, fnode in folder_nodes.items():
                omitted_g = group_omitted_counts.get(gname, 0)
                if omitted_g > 0:
                    if mode == "folder":
                        more_txt = f"⋯ 其余 {omitted_g} 个已折叠防卡顿（双击展开本文件夹 / 搜索全部）"
                        more_it = QTreeWidgetItem([more_txt, "", ""])
                        more_it.setData(0, Qt.ItemDataRole.UserRole, ("folder_expand_all", gname))
                    else:
                        more_it = QTreeWidgetItem([f"⋯ 其余 {omitted_g} 个已折叠防卡顿（输入关键词可搜全部）", "", ""])
                        more_it.setFlags(Qt.ItemFlag.NoItemFlags)
                    fnode.addChild(more_it)
                cnt = group_total_counts.get(gname, fnode.childCount())
                if mode == "folder":
                    prefix = "🚫" if gname in self._hidden_folders else "📁"
                else:
                    prefix = "🏷" if mode == "type" else "🚩"
                fnode.setText(0, f"{prefix} {gname} ({cnt})")
                fnode.setToolTip(0, f"{gname} ({cnt})")
                fnode.setFirstColumnSpanned(True)
                should_exp = (gname in prev_expanded) or bool(q) or (cnt <= 20 and len(folder_nodes) <= 12)
                fnode.setExpanded(should_exp)
        finally:
            self.unit_tree.blockSignals(False)
            self.unit_tree.setUpdatesEnabled(True)
        self.lbl_unit_cnt.setText(f"场景对象 ({len(self._units)}单/{len(self._doodads)}饰)")

    def _on_unit_tree_select(self, cur: Optional[QTreeWidgetItem], _prev) -> None:
        meta = cur.data(0, Qt.ItemDataRole.UserRole) if cur else None
        if isinstance(meta, tuple) and len(meta) == 2:
            kind, val = meta
            if kind == "unit":
                self._selected_unit_idx = int(val)
                self._selected_unit_idxs = {int(val)}
                self._selected_doodad_idx = None
                self._selected_doodad_idxs.clear()
            elif kind == "doodad":
                self._selected_doodad_idx = int(val)
                self._selected_doodad_idxs = {int(val)}
                self._selected_unit_idx = None
                self._selected_unit_idxs.clear()
            else:
                self._selected_unit_idx = None
                self._selected_doodad_idx = None
                self._selected_unit_idxs.clear()
                self._selected_doodad_idxs.clear()
        else:
            self._selected_unit_idx = None
            self._selected_doodad_idx = None
            self._selected_unit_idxs.clear()
            self._selected_doodad_idxs.clear()
        self._sync_selected_unit_fields()
        self.gl_view.set_selection(
            self._selected_unit_idx, self._selected_region_idx,
            doodad_idx=self._selected_doodad_idx,
            unit_idxs=self._selected_unit_idxs, doodad_idxs=self._selected_doodad_idxs,
        )

    def _nudge_selected_z(self, dz: float) -> None:
        """WE 风格快捷键 Ctrl+PgUp / Ctrl+PgDown：批量抬升/降低选中单位与装饰物的高度 Z。"""
        u_idxs = sorted(i for i in self._selected_unit_idxs if 0 <= i < len(self._units))
        d_idxs = sorted(i for i in self._selected_doodad_idxs if 0 <= i < len(self._doodads))
        if not u_idxs and self._selected_unit_idx is not None and 0 <= self._selected_unit_idx < len(self._units):
            u_idxs = [self._selected_unit_idx]
        if not d_idxs and self._selected_doodad_idx is not None and 0 <= self._selected_doodad_idx < len(self._doodads):
            d_idxs = [self._selected_doodad_idx]
        if not u_idxs and not d_idxs:
            return
        self._push_undo(
            include_terrain=False,
            include_regions=False,
            include_units=bool(u_idxs),
            include_doodads=bool(d_idxs),
        )
        for ui in u_idxs:
            self._units[ui].z = round(self._units[ui].z + dz, 1)
        for di in d_idxs:
            self._doodads[di].z = round(self._doodads[di].z + dz, 1)
        dirty_p = set()
        if u_idxs:
            dirty_p.add("units")
        if d_idxs:
            dirty_p.add("doodads")
        self._set_dirty(True, parts=dirty_p)
        self._sync_selected_unit_fields()
        if d_idxs:
            self.gl_view.mark_doodad_indices_dirty(d_idxs)
        self.gl_view.update()
        self.gl_view.set_placement_overlay(label=f"⛰ 已调整 {len(u_idxs) + len(d_idxs)} 个对象高度 ({dz:+.0f})")
        self._hud_hint_timer.start()
        self._schedule_autosync()

    def _sync_selected_unit_fields(self) -> None:
        if self._selected_unit_idx is not None and 0 <= self._selected_unit_idx < len(self._units):
            u = self._units[self._selected_unit_idx]
            self.ed_ux.setText(f"{u.x:.1f}")
            self.ed_uy.setText(f"{u.y:.1f}")
            self.ed_uz.setText(f"{u.z:.1f}")
            self.ed_uang.setText(f"{u.angle_deg:.1f}")
            self.ed_usc.setText(f"{u.scale:.2f}")
            self.cmb_uowner.setEnabled(True)
            self.cmb_uowner.setCurrentText(self._owner_id_to_label(u.player))
            return
        if self._selected_doodad_idx is not None and 0 <= self._selected_doodad_idx < len(self._doodads):
            d = self._doodads[self._selected_doodad_idx]
            self.ed_ux.setText(f"{d.x:.1f}")
            self.ed_uy.setText(f"{d.y:.1f}")
            self.ed_uz.setText(f"{d.z:.1f}")
            self.ed_uang.setText(f"{d.angle_deg:.1f}")
            self.ed_usc.setText(f"{d.scale_x:.2f}")
            self.cmb_uowner.setEnabled(False)
            return
        self.ed_ux.clear()
        self.ed_uy.clear()
        self.ed_uz.clear()
        self.cmb_uowner.setEnabled(True)

    def _apply_selected_unit_edit(self) -> None:
        if self._selected_unit_idx is not None and 0 <= self._selected_unit_idx < len(self._units):
            self._push_undo(include_terrain=False, include_regions=False, include_doodads=False)
            u = self._units[self._selected_unit_idx]
            try:
                u.x = float(self.ed_ux.text().strip())
                u.y = float(self.ed_uy.text().strip())
                z_txt = self.ed_uz.text().strip()
                if z_txt:
                    u.z = round(float(z_txt), 1)
                elif self._w3e is not None:
                    gx, gy = self._w3e.world_to_grid(u.x, u.y)
                    u.z = round(self.gl_view.sample_ground_z(gx, gy), 1)
                u.angle_deg = float(self.ed_uang.text().strip()) % 360.0
                u.scale = max(0.1, float(self.ed_usc.text().strip()))
            except ValueError:
                QMessageBox.warning(self, "数值无效", "坐标、高度、朝向与缩放必须为有效数字。")
                return
            u.player = self._owner_label_to_id(self.cmb_uowner.currentText())
            self._set_dirty(True, parts={"units"})
            self._refresh_unit_tree()
            self.gl_view.update()
            self._schedule_autosync()
            return
        if self._selected_doodad_idx is not None and 0 <= self._selected_doodad_idx < len(self._doodads):
            self._push_undo(include_terrain=False, include_regions=False, include_units=False)
            d = self._doodads[self._selected_doodad_idx]
            try:
                d.x = float(self.ed_ux.text().strip())
                d.y = float(self.ed_uy.text().strip())
                z_txt = self.ed_uz.text().strip()
                if z_txt:
                    d.z = round(float(z_txt), 1)
                elif self._w3e is not None:
                    gx, gy = self._w3e.world_to_grid(d.x, d.y)
                    d.z = round(self.gl_view.sample_ground_z(gx, gy), 1)
                d.angle_deg = float(self.ed_uang.text().strip()) % 360.0
                sc = max(0.1, float(self.ed_usc.text().strip()))
                d.scale_x = d.scale_y = d.scale_z = sc
            except ValueError:
                QMessageBox.warning(self, "数值无效", "坐标、高度、朝向与缩放必须为有效数字。")
                return
            self._set_dirty(True, parts={"doodads"})
            self._refresh_unit_tree()
            self.gl_view.mark_doodad_indices_dirty([self._selected_doodad_idx])
            self.gl_view.update()
            self._schedule_autosync()

    def _on_pick_region(self, row: int) -> None:
        if 0 <= row < len(self._regions):
            self._selected_region_idx = row
            if hasattr(self, "_ed_reg_name"):
                self._ed_reg_name.setText(self._regions[row].name)
            self.gl_view.set_selection(self._selected_unit_idx, self._selected_region_idx)

    def _rename_selected_region(self) -> None:
        if self._selected_region_idx is None or not (0 <= self._selected_region_idx < len(self._regions)):
            return
        nn = self._ed_reg_name.text().strip()
        if not nn:
            return
        self._push_undo()
        self._regions[self._selected_region_idx].name = nn
        self._set_dirty(True)
        self._rebuild_tool_options()
        self.gl_view.update()
        self._schedule_autosync()

    def _delete_selected_region(self) -> None:
        if self._selected_region_idx is None or not (0 <= self._selected_region_idx < len(self._regions)):
            return
        self._push_undo()
        self._regions.pop(self._selected_region_idx)
        self._selected_region_idx = None
        self._set_dirty(True)
        self._rebuild_tool_options()
        self.gl_view.set_selection(self._selected_unit_idx, None)
        self._schedule_autosync()

    def delete_selected(self) -> None:
        if self._tool == "region" and self._selected_region_idx is not None:
            self._delete_selected_region()
            return
        u_del = sorted((i for i in self._selected_unit_idxs if 0 <= i < len(self._units)), reverse=True)
        d_del = sorted((i for i in self._selected_doodad_idxs if 0 <= i < len(self._doodads)), reverse=True)
        if not u_del and self._selected_unit_idx is not None and 0 <= self._selected_unit_idx < len(self._units):
            u_del = [self._selected_unit_idx]
        if not d_del and self._selected_doodad_idx is not None and 0 <= self._selected_doodad_idx < len(self._doodads):
            d_del = [self._selected_doodad_idx]
        if u_del or d_del:
            self._push_undo(
                include_terrain=False,
                include_regions=False,
                include_units=bool(u_del),
                include_doodads=bool(d_del),
            )
            for ui in u_del:
                self._units.pop(ui)
            for di in d_del:
                self._doodads.pop(di)
            self._selected_unit_idx = None
            self._selected_doodad_idx = None
            self._selected_unit_idxs.clear()
            self._selected_doodad_idxs.clear()
            dirty_p = set()
            if u_del:
                dirty_p.add("units")
            if d_del:
                dirty_p.add("doodads")
            self._set_dirty(True, parts=dirty_p)
            self._refresh_unit_tree()
            self._sync_selected_unit_fields()
            if d_del:
                self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
            self.gl_view.set_selection(None, self._selected_region_idx, doodad_idx=None, unit_idxs=set(), doodad_idxs=set())
            self._schedule_autosync()
            return
        # 若选中的是文件夹，删除该文件夹（保留其内部对象）
        cur = self.unit_tree.currentItem()
        if cur is not None:
            meta = cur.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(meta, tuple) and meta[0] == "folder":
                fname = meta[1]
                self._scene_folders = [f for f in self._scene_folders if f != fname]
                for k, v in list(self._scene_item_folder.items()):
                    if v == fname:
                        self._scene_item_folder.pop(k, None)
                self._save_scene_folders()
                self._refresh_unit_tree()

    # ── 撤销 / 重做 / 实时同步 / 保存 ────────────────────────────────────────
    @staticmethod
    def _clone_units(units: List[PlacedUnit]) -> List[PlacedUnit]:
        return [
            PlacedUnit(
                u.type_id, u.x, u.y, u.z, u.angle_deg, u.scale, u.player,
                u.creation_id, u.variation, u.name_hint,
            )
            for u in units
        ]

    @staticmethod
    def _clone_regions(regions: List[MapRegion]) -> List[MapRegion]:
        return [
            MapRegion(r.name, r.left, r.bottom, r.right, r.top, r.region_id, r.weather_id, r.ambient_sound, r.color_rgb)
            for r in regions
        ]

    @staticmethod
    def _clone_doodads(doodads: List[PlacedDoodad]) -> List[PlacedDoodad]:
        return [
            PlacedDoodad(
                d.type_id, d.variation, d.x, d.y, d.z, d.angle_deg,
                d.scale_x, d.scale_y, d.scale_z, d.flags, d.life, d.creation_id,
            )
            for d in doodads
        ]

    def _push_undo(
        self,
        *,
        include_terrain: bool = True,
        include_units: bool = True,
        include_regions: bool = True,
        include_doodads: bool = True,
        splat=None,
        grass=None,
    ) -> None:
        if self._w3e is None:
            return
        entry = (
            self._w3e.snapshot() if include_terrain else None,
            self._clone_units(self._units) if include_units else None,
            self._clone_regions(self._regions) if include_regions else None,
            self._clone_doodads(self._doodads) if include_doodads else None,
        )
        if splat is not None:
            entry += (splat,)
        if grass is not None:
            entry = ("grass", grass)
        self._undo_stack.append(entry)
        if len(self._undo_stack) > 30:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def _apply_history_entry(self, entry: Tuple, target_opposite_stack: List) -> None:
        assert self._w3e is not None
        if len(entry) == 2 and entry[0] == "grass":
            target_opposite_stack.append(("grass", self._grass.snapshot()))
            self._grass.restore(entry[1])
            self._grass_changed()
            self._push_grass()
            self._schedule_autosync()
            return
        if len(entry) == 5:
            bundle = self.gl_view._d4_splat_bundle
            if bundle is not None and bundle.splat.shape == entry[4].shape:
                target_opposite_stack.append((None, None, None, None, bundle.splat))
                bundle.splat = entry[4]
                bundle.dirty = True
                self.gl_view.refresh_d4_splat_gl()
                self._set_dirty(True, parts={"d4_splat"})
                self._schedule_autosync()
            return
        snap, units, regions, doodads = entry
        opp_entry = (
            self._w3e.snapshot() if snap is not None else None,
            self._clone_units(self._units) if units is not None else None,
            self._clone_regions(self._regions) if regions is not None else None,
            self._clone_doodads(self._doodads) if doodads is not None else None,
        )
        target_opposite_stack.append(opp_entry)
        dirty_p: set[str] = set()
        if snap is not None:
            self._w3e.restore(snap)
            dirty_p.update(("terrain", "wpm"))
        if units is not None:
            self._units[:] = units
            dirty_p.add("units")
        if regions is not None:
            self._regions[:] = regions
            dirty_p.add("regions")
        if doodads is not None:
            self._doodads[:] = doodads
            dirty_p.add("doodads")
        self._selected_unit_idx = self._selected_doodad_idx = self._selected_region_idx = None
        self._selected_unit_idxs.clear()
        self._selected_doodad_idxs.clear()
        self.gl_view.set_dragging_doodads(None)
        self._set_dirty(True, parts=dirty_p or None)
        if units is not None or doodads is not None:
            self._reset_creation_ids()
            self._refresh_unit_tree()
        if doodads is not None:
            self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
        if self._tool == "region" and regions is not None:
            self._rebuild_tool_options()
        if snap is not None:
            self.gl_view.mark_terrain_dirty(rebuild_minimap=True, doodads_dirty=(doodads is None))
        else:
            self.gl_view.set_selection(None, None, doodad_idx=None, unit_idxs=set(), doodad_idxs=set())
        self._schedule_autosync()

    def undo(self) -> None:
        if self._w3e is None or not self._undo_stack:
            return
        self._apply_history_entry(self._undo_stack.pop(), self._redo_stack)

    def redo(self) -> None:
        if self._w3e is None or not self._redo_stack:
            return
        self._apply_history_entry(self._redo_stack.pop(), self._undo_stack)

    def _set_dirty(self, dirty: bool, synced_text: str = "已同步", parts: Optional[set[str]] = None) -> None:
        self._dirty = dirty
        if dirty:
            changed = parts or {"terrain", "wpm", "units", "doodads", "regions", "folders"}
            self._dirty_parts.update(changed)
            if changed & {"doodads", "units"}:
                self._dirty_parts.add("wpm")
                self.gl_view._invalidate_obj_wpm_overlay()
            if "regions" in changed:
                self.gl_view._sync_anim_timer()
        else:
            self._dirty_parts.clear()
        if dirty and self._external_conflict:
            self.lbl_dirty.setText("⚠ 外部已改")
            self.lbl_dirty.setStyleSheet("color:#EF4444; font-weight:700; font-size: 11px;")
        elif dirty:
            self.lbl_dirty.setText("● 待同步")
            self.lbl_dirty.setStyleSheet("color:#F59E0B; font-weight:700; font-size: 11px;")
        else:
            self.lbl_dirty.setText(synced_text)
            self.lbl_dirty.setStyleSheet("color:#10B981; font-weight:700; font-size: 11px;")

    def _schedule_autosync(self) -> None:
        if self.chk_autosync.isChecked() and self._w3e is not None:
            self._autosync_timer.start()

    def _do_autosync(self) -> None:
        if not self.chk_autosync.isChecked() or not self._dirty or self._w3e is None:
            return
        if self._stroke_pushed or self._dragging_unit or self._dragging_doodad or self._region_drag_start is not None:
            self._autosync_timer.start()
            return
        try:
            self.save_all(silent=True)
        except Exception as exc:
            self.on_log("WARN", f"实时同步失败: {exc}")

    def _bake_shadow_map(self) -> None:
        if self._w3e is None:
            self.on_log("WARN", "请先加载地图地形。")
            return
        started = time.perf_counter()
        lni_dir = self.get_cfg().map_lni_dir
        view = self.gl_view
        bounds: Dict[Tuple[str, int], Optional[Tuple[float, float]]] = {}

        def model_bounds(did: str, variation: int) -> Optional[Tuple[float, float]]:
            key = (did, variation)
            if key not in bounds:
                cached = view._doodad_rest_pose_cache.get(key)
                mdl = cached[0] if cached else view._get_doodad_textured_model(did, variation)
                bounds[key] = (mdl.radius, mdl.height) if mdl else None
            return bounds[key]

        try:
            sun = view._current_lighting_params()[3]
            shd_bytes = bake_war3_shadow_map(
                self._w3e, self._doodads, self._doodad_meta_map,
                sun_dir=(sun[0], sun[1], sun[2]), model_bounds_fn=model_bounds,
                units=self._units, unit_meta_map=self._unit_meta_map,
            )
            # Don't acknowledge unrelated external edits when refreshing the snapshot.
            if self._external_conflict or self._compute_disk_snapshot() != self._disk_snapshot:
                self.on_log("WARN", "地图已被外部修改，请先同步外部修改后再烘焙阴影。")
                return
            save_shd(lni_dir / "map" / "war3map.shd", shd_bytes)
            view.set_shadow_bytes(shd_bytes)
            self._disk_snapshot = self._compute_disk_snapshot()
            coverage = 100.0 * shd_bytes.count(255) / max(1, len(shd_bytes))
            elapsed = (time.perf_counter() - started) * 1000
            self.on_log("OK", f"已烘焙 war3map.shd，耗时 {elapsed:.0f} ms，阴影覆盖率 {coverage:.1f}%")
        except Exception as exc:
            self.on_log("ERROR", f"烘焙阴影失败：{exc}")

    def save_all(self, silent: bool = False) -> bool:
        if self._w3e is None:
            if not silent:
                QMessageBox.warning(self, "无法保存", "当前地图尚未加载地形文件，请先执行「解包地图 (JSON)」。")
            return False
        cfg = self.get_cfg()
        disk_changed = self._compute_disk_snapshot() != self._disk_snapshot
        if not self._dirty and disk_changed:
            self.reload(force=True)
            self.on_log("INFO", "检测到磁盘地形/地图文件已被外部更新且本地无未保存修改，已自动从磁盘刷新（未覆盖磁盘）。")
            return False
        if self._dirty and (disk_changed or self._external_conflict):
            if silent:
                self._external_conflict = True
                self._disk_snapshot = self._compute_disk_snapshot()
                self.ext_change_bar.show()
                self._set_dirty(True)
                self.on_log("WARN", "检测到磁盘地形已被外部修改，已暂停自动同步以防覆盖；请确认是否重新加载磁盘版本。")
                return False
            ans = QMessageBox.question(
                self,
                "检测到外部修改",
                "磁盘上的地形/地图文件已被外部修改（如地图尺寸变更）。\n确定要用当前未保存的本地编辑覆盖磁盘吗？\n（选择「否」取消保存，可点击「🔄」加载磁盘最新版本）",
            )
            if ans != QMessageBox.StandardButton.Yes:
                if disk_changed:
                    self._external_conflict = True
                    self._disk_snapshot = self._compute_disk_snapshot()
                    self.ext_change_bar.show()
                    self._set_dirty(True)
                return False
        lni_dir = cfg.map_lni_dir
        # 静默自动同步仅按脏模块增量写盘，避免改 1 个点就同步重写数万装饰物与 3MB JSON 并扫描全资源目录
        parts = set(self._dirty_parts) if (silent and self._dirty_parts) else {"terrain", "wpm", "units", "doodads", "regions", "folders"}
        if parts & {"units", "doodads"}:
            parts.add("wpm")
        if self._grass.dirty:
            try:
                self._grass.save()
            except OSError as exc:
                self.on_log("ERROR", f"保存草地失败 {exc}")
                return False
        bundle = self.gl_view._d4_splat_bundle
        if bundle is not None and bundle.dirty:
            bundle.save()
        overrides = self.gl_view._d4_glb_overrides
        if overrides is not None and overrides.dirty:
            overrides.save()
        if "terrain" in parts:
            block_ov, walk_clr = self.gl_view._get_obj_wpm_overlay()
            save_w3e(lni_dir / "map" / "war3map.w3e", self._w3e, also_update_wpm=True,
                     extra_path_overlay=block_ov, walkable_clear_mask=walk_clr)
        elif "wpm" in parts:
            block_ov, walk_clr = self.gl_view._get_obj_wpm_overlay()
            wpm_p = lni_dir / "map" / "war3map.wpm"
            wpm_p.parent.mkdir(parents=True, exist_ok=True)
            wpm_p.write_bytes(self._w3e.build_wpm_bytes(
                extra_path_overlay=block_ov, walkable_clear_mask=walk_clr
            ))

        j_ok = False
        json_path = cfg.project_path / "src" / "data" / "placed_units.json"
        if "units" in parts:
            save_units_doo(lni_dir / "map" / "war3mapUnits.doo", self._units)
            j_ok = sync_war3map_j_units(lni_dir, self._units)
            json_path = export_placed_units_json(cfg.project_path, cfg.map_name, self._units, self._unit_name_map)
        if "doodads" in parts:
            doo_path = lni_dir / "map" / "war3map.doo"
            if self._doodads or doo_path.is_file():
                save_doodads_doo(doo_path, self._doodads)
        if "regions" in parts:
            w3r_path = lni_dir / "map" / "war3map.w3r"
            if self._regions or w3r_path.is_file():
                save_w3r(w3r_path, self._regions)
            if self._regions or (cfg.project_path / "src" / "data" / "regions.json").is_file():
                export_regions_json(cfg.project_path, cfg.map_name, self._regions)
        if (self._scene_folders or self._scene_item_folder) and ({"folders", "units", "doodads"} & parts):
            export_scene_groups_json(
                cfg.project_path,
                cfg.map_name,
                self._scene_folders,
                self._scene_item_folder,
                self._units,
                self._doodads,
                self._unit_name_map,
                self._doodad_name_map,
            )

        self._external_conflict = False
        self.ext_change_bar.hide()
        self._disk_snapshot = self._compute_disk_snapshot()
        if not silent:
            self._asset_snapshot, _adirs = self._scan_external_assets()
            self._sync_file_watcher(asset_dirs=_adirs)
        self._set_dirty(False, synced_text="✓ 已实时同步" if silent else "已同步")
        if self.on_saved:
            self.on_saved()
        if not silent:
            u_cnt = sum(1 for u in self._units if u.type_id != "sloc")
            self.on_log(
                "OK",
                f"已保存地形 (w3e+wpm)、{len(self._doodads)} 个装饰物 (war3map.doo)、{len(self._regions)} 个区域 (w3r) 与 {u_cnt} 个单位 (war3mapUnits.doo"
                + (" + war3map.j" if j_ok else "")
                + f" + {json_path.name})！",
            )
        return True

    # ════════════════════════════════════════════════════════════════════════
    # 外部 AI 联动桥接（127.0.0.1:15680 实时主线程派发 + 3D/俯视视觉验收）
    # ════════════════════════════════════════════════════════════════════════

    def _ai_conflict_ports(self) -> Dict[int, str]:
        cfg = self.get_cfg()
        conflicts: Dict[int, str] = {5678: "VS Code Python debugpy 调试端口"}
        dbg_port = int(getattr(cfg, "debug_bridge_port", 15679) or 15679)
        conflicts[dbg_port] = "魔兽局内联调 / UI 实时桥接端口 (studio_bridge)"
        return conflicts

    def start_ai_bridge(self, port: Optional[int] = None) -> Tuple[bool, str]:
        target_port = self._ai_bridge_port if port is None else int(port)
        if target_port != 0:
            reason = self._ai_conflict_ports().get(target_port)
            if reason:
                return False, f"端口 {target_port} 与「{reason}」冲突，请改用其他端口（推荐 15680）"
        ok, msg = self._ai_bridge.start(port=target_port)
        if ok:
            self._ai_bridge_port = self._ai_bridge.port
            self.on_log("OK", f"地形编辑器 {msg}")
        else:
            self.on_log("WARN", f"地形编辑器 AI 联动启动失败：{msg}")
        self._update_ai_bridge_btn()
        return ok, msg

    def stop_ai_bridge(self) -> None:
        was_running = self._ai_bridge.is_running
        self._ai_bridge.stop()
        if was_running:
            self.on_log("INFO", "已停止地形编辑器外部 AI 联动服务。")
        self._update_ai_bridge_btn()

    def _update_ai_bridge_btn(self) -> None:
        if not hasattr(self, "btn_ai_bridge"):
            return
        if self._ai_bridge.is_running:
            self.btn_ai_bridge.setText(f"🤖 AI:{self._ai_bridge.port}")
            self.btn_ai_bridge.setProperty("accent", "green")
        else:
            self.btn_ai_bridge.setText("🤖 AI联动")
            self.btn_ai_bridge.setProperty("accent", "")
        self.btn_ai_bridge.style().unpolish(self.btn_ai_bridge)
        self.btn_ai_bridge.style().polish(self.btn_ai_bridge)

    def _open_ai_bridge_dialog(self) -> None:
        dlg = _TerrainAIBridgeDialog(
            is_running_fn=lambda: self._ai_bridge.is_running,
            get_port_fn=lambda: self._ai_bridge.port if self._ai_bridge.is_running else self._ai_bridge_port,
            get_conflict_ports_fn=self._ai_conflict_ports,
            get_project_info_fn=lambda: (self.get_cfg().project_dir, self.get_cfg().map_name),
            get_history_fn=lambda: list(self._ai_history),
            on_start=self.start_ai_bridge,
            on_stop=self.stop_ai_bridge,
            on_undo=self.undo,
            parent=self,
        )
        dlg.exec()
        self._update_ai_bridge_btn()

    def _dispatch_ai_request(self, action: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """由 HTTP 后台线程调用，通过 Qt 信号同步派发至主线程执行，保证线程安全。"""
        if threading.current_thread() is threading.main_thread():
            return self._execute_ai_action_on_main(action, payload)
        box: Dict[str, Any] = {"event": threading.Event(), "result": None}
        self.sig_ai_request.emit(action, payload, box)
        if not box["event"].wait(timeout=120.0):
            return {"ok": False, "error": f"主线程执行 AI 动作 {action} 超时（120s）"}
        res = box.get("result")
        return res if isinstance(res, dict) else {"ok": False, "error": "主线程未返回有效结果"}

    def _on_ai_request_main(self, action: str, payload: object, box: object) -> None:
        try:
            res = self._execute_ai_action_on_main(action, payload if isinstance(payload, dict) else {})
        except Exception as exc:
            res = {"ok": False, "error": str(exc)}
        if isinstance(box, dict):
            box["result"] = res
            ev = box.get("event")
            if isinstance(ev, threading.Event):
                ev.set()

    def _record_ai_history(self, entry: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self._ai_history.append(f"[{ts}] {entry}")
        if len(self._ai_history) > 80:
            del self._ai_history[:-80]

    def _search_live_catalog(self, kind: str, q: str, limit: int = 50) -> Dict[str, Any]:
        ql = (q or "").strip().lower()
        lim = max(1, min(200, int(limit or 50)))
        k = (kind or "doodad").strip().lower()
        items: List[Dict[str, Any]] = []

        if k == "tile":
            if self._w3e is not None:
                for idx, code in enumerate(self._w3e.ground_tiles):
                    lbl, rgb = tile_label_and_rgb(code, idx)
                    if ql and ql not in code.lower() and ql not in lbl.lower():
                        continue
                    items.append({"index": idx, "code": code, "label": lbl, "rgb": list(rgb)})
            return {"ok": True, "mode": "live_gui", "kind": "tile", "total": len(items), "items": items[:lim]}

        if k in ("doodad", "destructable", "all_doodad", "all"):
            for did, lbl, dk in self._doodad_catalog:
                if k == "destructable" and dk != "destructable":
                    continue
                if ql and ql not in did.lower() and ql not in lbl.lower():
                    continue
                items.append({"id": did, "name": lbl, "kind": dk})
                if len(items) >= lim:
                    break
        if k in ("unit", "all") and len(items) < lim:
            for uid, lbl, is_custom in self._unit_catalog:
                if ql and ql not in uid.lower() and ql not in lbl.lower():
                    continue
                items.append({"id": uid, "name": lbl, "kind": "unit", "custom": bool(is_custom)})
                if len(items) >= lim:
                    break
        return {"ok": True, "mode": "live_gui", "kind": k, "total": len(items), "items": items[:lim]}

    def _safe_snapshot_path(self, candidate: Path) -> Optional[Path]:
        roots = [Path(tempfile.gettempdir()).resolve()]
        cfg = self.get_cfg()
        if cfg.project_dir:
            roots.append(cfg.project_path.resolve())
        try:
            resolved = candidate.resolve()
        except (OSError, RuntimeError, ValueError):
            return None
        if any(resolved == root or root in resolved.parents for root in roots):
            return resolved
        return None

    def _execute_ai_action_on_main(self, action: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        cfg = self.get_cfg()
        if action == "health":
            return {
                "ok": True,
                "mode": "live_gui",
                "version": __version__,
                "port": self._ai_bridge.port,
                "project_dir": cfg.project_dir,
                "map_name": cfg.map_name,
                "loaded": self._w3e is not None,
                "undo_depth": len(self._undo_stack),
                "redo_depth": len(self._redo_stack),
                "doodad_count": len(self._doodads),
                "unit_count": len(self._units),
                "region_count": len(self._regions),
                "recent_ai_ops": self._ai_history[-10:],
            }

        if action == "catalog":
            return self._search_live_catalog(
                str(payload.get("kind", "doodad")),
                str(payload.get("q", "")),
                int(payload.get("limit", 50) or 50),
            )

        if self._w3e is None:
            return {"ok": False, "mode": "live_gui", "error": "当前地形编辑器尚未加载地图，请先在工作台打开并解包地图。"}

        if action == "scene":
            grid_n = int(payload.get("grid", 16) or 16)
            data = inspect_scene(
                self._w3e,
                self._units,
                self._doodads,
                self._regions,
                self._unit_name_map,
                self._doodad_name_map,
                coarse_grid=grid_n,
            )
            data["ok"] = True
            data["mode"] = "live_gui"
            data["camera"] = {
                "x": round(self.gl_view.cam.target_x, 1),
                "y": round(self.gl_view.cam.target_y, 1),
                "z": round(self.gl_view.cam.target_z, 1),
                "distance": round(self.gl_view.cam.distance, 1),
                "yaw_deg": round(self.gl_view.cam.yaw_deg, 1),
                "pitch_deg": round(self.gl_view.cam.pitch_deg, 1),
            }
            return data

        if action == "audit":
            data = audit_pathing(self._w3e, self._units, self._doodads, self._regions)
            data["ok"] = True
            data["mode"] = "live_gui"
            return data

        if action == "camera":
            cam = self.gl_view.cam
            if payload.get("x") is not None:
                cam.target_x = float(payload["x"])
            if payload.get("y") is not None:
                cam.target_y = float(payload["y"])
            if payload.get("z") is not None:
                cam.target_z = float(payload["z"])
            elif payload.get("x") is not None or payload.get("y") is not None:
                gx, gy = self._w3e.world_to_grid(cam.target_x, cam.target_y)
                cam.target_z = float(_ai_sample_ground_z(self._w3e, gx, gy))
            if payload.get("distance") is not None:
                cam.distance = max(420.0, min(8500.0, float(payload["distance"])))
            if payload.get("yaw_deg") is not None:
                cam.yaw_deg = float(payload["yaw_deg"]) % 360.0
            if payload.get("pitch_deg") is not None:
                cam.pitch_deg = max(20.0, min(88.5, float(payload["pitch_deg"])))
            self.gl_view.update()
            return {
                "ok": True,
                "mode": "live_gui",
                "camera": {
                    "x": round(cam.target_x, 1),
                    "y": round(cam.target_y, 1),
                    "z": round(cam.target_z, 1),
                    "distance": round(cam.distance, 1),
                    "yaw_deg": round(cam.yaw_deg, 1),
                    "pitch_deg": round(cam.pitch_deg, 1),
                },
            }

        if action == "snapshot":
            mode = str(payload.get("mode") or "both").lower()
            p_ov = str(payload.get("pathing_overlay") or "off").lower()
            out_raw = str(payload.get("out_path") or "").strip()
            stamp = int(time.time() * 1000)
            out_res: Dict[str, Any] = {"ok": True, "mode": "live_gui", "files": {}}
            temp_root = Path(tempfile.gettempdir()).resolve()

            def _snapshot_path(tag: str) -> Optional[Path]:
                if out_raw:
                    base = Path(out_raw)
                    if not base.is_absolute():
                        base = temp_root / base
                    candidate = base if mode == tag else base.with_name(f"{base.stem}_{tag}{base.suffix or '.png'}")
                else:
                    candidate = temp_root / f"war3py_terrain_{tag}_{stamp}.png"
                return self._safe_snapshot_path(candidate)

            if mode in ("topdown", "both"):
                td_path = _snapshot_path("topdown")
                if td_path is None:
                    return {"ok": False, "mode": "live_gui", "error": "快照路径必须位于临时目录或当前项目目录内"}
                td_path.parent.mkdir(parents=True, exist_ok=True)
                render_topdown_map_png(
                    self._w3e,
                    self._units,
                    self._doodads,
                    self._regions,
                    td_path,
                    show_pathing=(p_ov not in ("", "off", "0", "false")),
                )
                out_res["topdown_path"] = str(td_path)
                out_res["files"]["topdown"] = str(td_path)

            if mode in ("3d", "both"):
                v3_path = _snapshot_path("3d")
                if v3_path is None:
                    return {"ok": False, "mode": "live_gui", "error": "快照路径必须位于临时目录或当前项目目录内"}
                v3_path.parent.mkdir(parents=True, exist_ok=True)
                old_pathing = self._show_pathing
                changed_pathing = False
                try:
                    if p_ov and p_ov != old_pathing:
                        self.gl_view.set_tool_state(self._tool, self._brush_radius, self._brush_shape, self._show_grid, p_ov)
                        changed_pathing = True
                    img = None
                    if self.gl_view.isValid():
                        self.gl_view.repaint()
                        img = self.gl_view.grabFramebuffer()
                    if img is None or img.isNull():
                        pm = self.gl_view.grab()
                        if not pm.isNull():
                            img = pm.toImage()
                    if img is not None and not img.isNull() and img.save(str(v3_path), "PNG"):
                        out_res["viewport_3d_path"] = str(v3_path)
                        out_res["files"]["3d"] = str(v3_path)
                    else:
                        out_res["viewport_3d_note"] = "3D 视口当前未处于可见 OpenGL 上下文，已跳过 3D 帧缓冲截屏。"
                finally:
                    if changed_pathing:
                        self.gl_view.set_tool_state(self._tool, self._brush_radius, self._brush_shape, self._show_grid, old_pathing)
            return out_res

        if action == "ops":
            ops = payload.get("ops")
            if not isinstance(ops, list) or not ops:
                return {"ok": False, "mode": "live_gui", "error": "ops 必须为非空操作列表"}
            label = str(payload.get("label") or f"AI 批量地形操作 ({len(ops)} 步)")
            auto_save = bool(payload.get("auto_save", True))

            self._push_undo()
            rep = apply_terrain_ai_ops(
                self._w3e,
                self._units,
                self._doodads,
                self._regions,
                ops,
                unit_name_map=self._unit_name_map,
                doodad_meta_map=self._doodad_meta_map,
            )
            dirty = rep.get("dirty") or {}
            if dirty.get("doodads") or dirty.get("terrain"):
                self.gl_view.set_doodads(self._doodads, self._doodad_meta_map)
            if dirty.get("terrain"):
                self.gl_view.mark_terrain_dirty(rebuild_minimap=True)
            else:
                self.gl_view.update()
            if dirty.get("units") or dirty.get("doodads") or dirty.get("regions"):
                self._refresh_unit_tree()
            if self._tool == "region" and dirty.get("regions"):
                self._rebuild_tool_options()
            self._set_dirty(True)

            saved = False
            if auto_save:
                saved = self.save_all(silent=True)
            else:
                self._schedule_autosync()

            self.gl_view.set_placement_overlay(label=f"🤖 AI 已执行: {label} (Ctrl+Z 可撤销)")
            self._hud_hint_timer.start()
            self._record_ai_history(f"{label} -> {rep.get('applied_count', 0)}/{len(ops)} 步成功")
            self.on_log("OK", f"[AI联动] {label}（{rep.get('applied_count', 0)}/{len(ops)} 步成功，Ctrl+Z 可一键撤销）")
            rep["mode"] = "live_gui"
            rep["label"] = label
            rep["saved"] = saved
            rep["undo_depth"] = len(self._undo_stack)
            return rep

        if action == "undo":
            had = bool(self._undo_stack)
            if had:
                self.undo()
                self._record_ai_history("撤销上一步地形操作")
            return {"ok": True, "mode": "live_gui", "undone": had, "undo_depth": len(self._undo_stack)}

        if action == "redo":
            had = bool(self._redo_stack)
            if had:
                self.redo()
                self._record_ai_history("重做地形操作")
            return {"ok": True, "mode": "live_gui", "redone": had, "redo_depth": len(self._redo_stack)}

        if action == "save":
            saved = self.save_all(silent=True)
            return {"ok": bool(saved), "mode": "live_gui", "saved": bool(saved)}

        return {"ok": False, "mode": "live_gui", "error": f"未知 AI 动作: {action}"}

    def apply_ai_terrain_preview(self, compiled: Any) -> bool:
        """从「🧠 AI 地形设计器」无损热推编译结果到 3D 地形视口（不改盘，支持 Ctrl+Z 一键撤销）。"""
        if compiled is None or getattr(compiled, "w3e", None) is None:
            return False
        if self._w3e is not None:
            self._push_undo()
        self._w3e = copy.deepcopy(compiled.w3e)
        self._doodads = copy.deepcopy(list(compiled.doodads))
        self._units = copy.deepcopy(list(compiled.units))
        self._reset_creation_ids()
        self._regions = copy.deepcopy(list(compiled.regions))
        self.gl_view.set_scene(
            self._w3e, self._units, self._regions, self._unit_name_map, self._unit_meta_map, self._asset_loader,
            preserve_splat=True,
        )
        self._sync_d4_tool()
        self.gl_view.set_doodads(self._doodads, self._doodad_meta_map, reset_pose_cache=True)
        self.gl_view.mark_terrain_dirty(rebuild_minimap=True)
        self._refresh_unit_tree()
        self._set_dirty(True)
        self.gl_view.set_placement_overlay(label="🧠 已热推 AI 地形预览（不改盘，Ctrl+Z 可撤回 / Ctrl+S 保存）")
        self._hud_hint_timer.start()
        self.on_log("OK", f"[AI地形设计器] 已无损热推 3D 预览：{compiled.doc.get('name', '')} ({compiled.report.grade} {compiled.report.score}分)")
        return True
