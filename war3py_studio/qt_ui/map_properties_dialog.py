"""Qt6 地图属性设置弹窗（基本信息/版本号、载入画面、选项与迷雾环境、12 玩家与队伍配置）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..config import StudioConfig, save_config
from ..core import render_preset_library
from ..map_resize import (
    MAX_MAP_SIZE,
    MIN_MAP_SIZE,
    SIZE_STEP,
    STANDARD_MAP_SIZES,
    MapSizeInfo,
    compute_camera_bounds,
    read_map_size_info,
    resize_map_lni,
)
from ..project_meta import (
    CAMPAIGN_LOADING_SCREENS,
    CONTROLLER_LABELS,
    FOG_STYLE_LABELS,
    GAME_DATA_SET_LABELS,
    LIGHTING_PRESETS,
    PlayerSlot,
    ProjectMeta,
    RACE_LABELS,
    SOUND_ENV_PRESETS,
    TeamSlot,
    WAR3_PLAYER_COLORS,
    WEATHER_PRESETS,
    apply_meta_to_lni,
    load_project_meta,
    save_project_meta,
)


_RENDER_PRESET_KEY = "render_preset_default"
_VISUAL_QA_CAPTURE_KEY = "visual_qa_auto_capture"
_VISUAL_QA_RESOLUTION_KEY = "visual_qa_resolution"
_VISUAL_QA_RESOLUTIONS = ("1600x900", "1920x1080")
_V060_PRESET_LABELS = {
    "v060_dark_sanctuary_nextgen": "暗黑圣域（DarkSanctuary）",
    "v060_golden_hour_nextgen": "黄金时刻（GoldenHour）",
    "v060_frost_citadel_nextgen": "冰霜城塞（FrostCitadel）",
}


def _render_preset_entries() -> List[Tuple[str, str]]:
    """从内置目录同步 v0.6.0 预设，目录变化时 UI 自动跟随。"""
    entries: List[Tuple[str, str]] = [("Neutral", "中性（Neutral）")]
    available = list(dict.fromkeys(render_preset_library.list_all_presets()))
    preferred = (
        "v060_dark_sanctuary_nextgen",
        "v060_golden_hour_nextgen",
        "v060_frost_citadel_nextgen",
    )
    names = [name for name in preferred if name in available]
    names.extend(
        name
        for name in available
        if name.startswith(("v060_", "v20_", "pbr_", "pbr-")) and name not in names
    )
    for name in names:
        if name.startswith("v060_"):
            suffix = name.removeprefix("v060_").removesuffix("_nextgen")
            label = _V060_PRESET_LABELS.get(name, f"{suffix.replace('_', ' ').title()}（{suffix.replace('_', '')}）")
        else:
            suffix = name.removeprefix("v20_").removeprefix("pbr_").removeprefix("pbr-")
            label = f"v2.0 PBR · {suffix.replace('_', ' ').title()}"
        entries.append((name, label))
    return entries


def _extra_value(extra: dict[str, Any], key: str, *aliases: str) -> Any:
    for candidate in (key, *aliases):
        if candidate in extra:
            return extra[candidate]
    return None


def _store_extra_value(extra: dict[str, Any], key: str, value: Any, *aliases: str) -> None:
    extra[key] = value
    for alias in aliases:
        if alias in extra:
            extra[alias] = value


def _normalise_render_settings(extra: dict[str, Any]) -> Tuple[str, bool, str]:
    available = {key for key, _label in _render_preset_entries()}
    preset = str(_extra_value(extra, _RENDER_PRESET_KEY, "default_render_preset", "render_preset") or "Neutral")
    if preset not in available:
        preset = "Neutral"
    raw_capture = _extra_value(extra, _VISUAL_QA_CAPTURE_KEY, "live_visual_qa_auto_capture", "visual_qa_enabled")
    if isinstance(raw_capture, str):
        capture = raw_capture.strip().lower() in {"1", "true", "yes", "on"}
    else:
        capture = bool(raw_capture) if raw_capture is not None else False
    resolution = str(_extra_value(extra, _VISUAL_QA_RESOLUTION_KEY, "live_visual_qa_resolution") or "1600x900")
    if resolution not in _VISUAL_QA_RESOLUTIONS:
        resolution = "1600x900"
    return preset, capture, resolution


def _rgba_spin_row(rgba: Tuple[int, int, int, int]) -> Tuple[QWidget, Tuple[QSpinBox, QSpinBox, QSpinBox, QSpinBox]]:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    spins: List[QSpinBox] = []
    for label, val in zip(("R", "G", "B", "A"), rgba):
        lay.addWidget(QLabel(label))
        sp = QSpinBox()
        sp.setRange(0, 255)
        sp.setValue(int(val))
        sp.setMaximumWidth(64)
        lay.addWidget(sp)
        spins.append(sp)
    lay.addStretch(1)
    return w, (spins[0], spins[1], spins[2], spins[3])


def _load_terrain_preview_pixmap(lni_dir: Path) -> Optional[QPixmap]:
    """从当前 Lni 的 war3map.w3e + war3map.shd 实时渲染真实地形俯视图 QPixmap。"""
    w3e_path = lni_dir / "map" / "war3map.w3e"
    if not w3e_path.is_file():
        return None
    try:
        from ..minimap_gen import _render_rgb_grid

        shd_path = lni_dir / "map" / "war3map.shd"
        gw, gh, rgb = _render_rgb_grid(w3e_path, shd_path if shd_path.is_file() else None)
        img = QImage(bytes(rgb), gw, gh, gw * 3, QImage.Format.Format_RGB888).copy()
        return QPixmap.fromImage(img)
    except Exception:
        return None


class MapResizePreviewWidget(QWidget):
    """实时地图扩充 / 裁剪与镜头范围渲染预览画布。"""

    def __init__(self, terrain_pm: Optional[QPixmap], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._terrain_pm = terrain_pm
        self._old_w = 64
        self._old_h = 64
        self._add_l = 0
        self._add_r = 0
        self._add_b = 0
        self._add_t = 0
        self._cam_comp = (6, 6, 4, 8)
        self._valid = True
        self.setMinimumSize(280, 220)

    def set_preview_state(
        self,
        old_w: int,
        old_h: int,
        add_l: int,
        add_r: int,
        add_b: int,
        add_t: int,
        cam_comp: Tuple[int, int, int, int],
        is_valid: bool,
    ) -> None:
        self._old_w = max(1, int(old_w))
        self._old_h = max(1, int(old_h))
        self._add_l = int(add_l)
        self._add_r = int(add_r)
        self._add_b = int(add_b)
        self._add_t = int(add_t)
        self._cam_comp = cam_comp
        self._valid = bool(is_valid)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = self.rect().adjusted(1, 1, -1, -1)
        p.setBrush(QColor("#0F172A"))
        p.setPen(QPen(QColor("#334155"), 1.0))
        p.drawRoundedRect(rect, 8, 8)

        # 顶部图例条
        legend_h = 24
        ly = rect.top() + 5
        lx = rect.left() + 10
        f = p.font()
        f.setPointSize(8)
        p.setFont(f)
        for col, txt in (
            ("#4ADE80", "新增扩充"),
            ("#F87171", "裁剪移除"),
            ("#38BDF8", "新地图边界"),
            ("#FACC15", "镜头范围"),
        ):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(col))
            p.drawRoundedRect(lx, ly + 3, 9, 9, 2, 2)
            p.setPen(QColor("#CBD5E1"))
            p.drawText(lx + 13, ly, 66, 15, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, txt)
            lx += 76

        # 计算联合包围盒（以原图左下角为 (0, 0)，魔兽 Y 轴向上）
        new_x0 = -self._add_l
        new_x1 = self._old_w + self._add_r
        new_y0 = -self._add_b
        new_y1 = self._old_h + self._add_t

        u_x0 = min(0, new_x0)
        u_x1 = max(self._old_w, new_x1)
        u_y0 = min(0, new_y0)
        u_y1 = max(self._old_h, new_y1)
        u_w = max(1.0, float(u_x1 - u_x0))
        u_h = max(1.0, float(u_y1 - u_y0))

        pad = 16
        area_x = rect.left() + pad
        area_y = rect.top() + legend_h + 6
        area_w = max(20.0, float(rect.width() - pad * 2))
        area_h = max(20.0, float(rect.height() - legend_h - pad - 8))

        scale = min(area_w / u_w, area_h / u_h)
        draw_w = u_w * scale
        draw_h = u_h * scale
        ox = area_x + (area_w - draw_w) * 0.5
        oy = area_y + (area_h - draw_h) * 0.5

        def _to_screen(mx: float, my: float) -> Tuple[float, float]:
            sx = ox + (mx - u_x0) * scale
            sy = oy + (u_y1 - my) * scale
            return sx, sy

        def _rect_m(x0: float, y0: float, x1: float, y1: float) -> QRectF:
            sx0, sy_top = _to_screen(min(x0, x1), max(y0, y1))
            sx1, sy_bot = _to_screen(max(x0, x1), min(y0, y1))
            return QRectF(sx0, sy_top, max(0.0, sx1 - sx0), max(0.0, sy_bot - sy_top))

        old_rect = _rect_m(0, 0, self._old_w, self._old_h)
        new_valid_rect = new_x1 > new_x0 and new_y1 > new_y0
        new_rect = _rect_m(new_x0, new_y0, new_x1, new_y1) if new_valid_rect else QRectF()

        # 1. 新增扩充底色（翠绿半透明 + 网格）
        if new_valid_rect:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(34, 197, 94, 62))
            p.drawRect(new_rect)
            p.setBrush(QBrush(QColor(74, 222, 128, 70), Qt.BrushStyle.CrossPattern))
            p.drawRect(new_rect)

        # 2. 绘制现有地图真实地形渲染图
        if self._terrain_pm is not None and not self._terrain_pm.isNull():
            p.drawPixmap(old_rect, self._terrain_pm, QRectF(self._terrain_pm.rect()))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#3F6212"))
            p.drawRect(old_rect)

        # 3. 标注被裁剪移除的区域（红色斜线遮罩）
        if new_valid_rect:
            crop_brush = QBrush(QColor(239, 68, 68, 130), Qt.BrushStyle.BDiagPattern)
            crop_fill = QColor(239, 68, 68, 75)
            p.setPen(Qt.PenStyle.NoPen)
            if self._add_l < 0:
                cr = _rect_m(0, 0, min(self._old_w, new_x0), self._old_h)
                p.fillRect(cr, crop_fill)
                p.fillRect(cr, crop_brush)
            if self._add_r < 0:
                cr = _rect_m(max(0, new_x1), 0, self._old_w, self._old_h)
                p.fillRect(cr, crop_fill)
                p.fillRect(cr, crop_brush)
            if self._add_b < 0:
                cr = _rect_m(0, 0, self._old_w, min(self._old_h, new_y0))
                p.fillRect(cr, crop_fill)
                p.fillRect(cr, crop_brush)
            if self._add_t < 0:
                cr = _rect_m(0, max(0, new_y1), self._old_w, self._old_h)
                p.fillRect(cr, crop_fill)
                p.fillRect(cr, crop_brush)

        # 4. 原图柔和边框
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(226, 232, 240, 140), 1.0, Qt.PenStyle.DotLine))
        p.drawRect(old_rect)

        # 5. 新地图边界 + 镜头范围虚线框
        if new_valid_rect:
            border_pen = (
                QPen(QColor("#38BDF8"), 2.0, Qt.PenStyle.SolidLine)
                if self._valid
                else QPen(QColor("#F87171"), 2.0, Qt.PenStyle.DashLine)
            )
            p.setPen(border_pen)
            p.drawRect(new_rect)

            cl, cr_m, cb, ct = self._cam_comp
            cam_x0 = new_x0 + cl
            cam_x1 = new_x1 - cr_m
            cam_y0 = new_y0 + cb
            cam_y1 = new_y1 - ct
            if cam_x1 > cam_x0 and cam_y1 > cam_y0:
                cam_rect = _rect_m(cam_x0, cam_y0, cam_x1, cam_y1)
                p.setPen(QPen(QColor("#FACC15"), 1.5, Qt.PenStyle.DashLine))
                p.drawRect(cam_rect)

        p.end()


class MapPropertiesDialog(QDialog):
    """完整地图属性弹窗：保存时同步写入 project.toml、二进制 map/war3map.w3i 与 map/war3map.j。"""

    def __init__(
        self,
        cfg: StudioConfig,
        on_log: Callable[[str, str], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.on_log = on_log
        self.setWindowTitle(f"🗺 地图属性设置 — {cfg.map_name or '未选择地图'}")
        self.resize(860, 640)

        self._meta = load_project_meta(cfg.project_path, cfg.map_lni_dir, default_name=cfg.map_name or "War3Py Map")
        self._size_info: MapSizeInfo | None = None
        self._syncing_size_ui = False
        self.map_resized = False
        try:
            self._size_info = read_map_size_info(cfg.map_lni_dir)
        except Exception:
            self._size_info = None

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_basic_tab(), "📝 基本信息与版本")
        self.tabs.addTab(self._build_size_tab(), "📐 地图大小与镜头")
        self.tabs.addTab(self._build_loading_tab(), "🖼 载入画面")
        self.tabs.addTab(self._build_env_tab(), "🌦 选项与迷雾环境")
        self.tabs.addTab(self._build_players_teams_tab(), "🚩 玩家与队伍")
        root.addWidget(self.tabs, 1)

        btn_row = QHBoxLayout()
        tip = QLabel("保存后自动写入 project.toml、二进制 map/war3map.w3i 与 map/war3map.j")
        tip.setProperty("role", "muted")
        btn_row.addWidget(tip, 1)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("💾 保存并同步到地图")
        btn_save.setProperty("accent", "primary")
        btn_save.setMinimumHeight(34)
        btn_save.clicked.connect(self._on_save)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        root.addLayout(btn_row)

    # ── Tab 1: 基本信息与版本 ────────────────────────────────────────────────
    def _build_basic_tab(self) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self.ed_real_name = QLineEdit(self._meta.real_name)
        self.ed_version = QLineEdit(self._meta.version)
        self.chk_auto_bump = QCheckBox("每次「打包发布地图」成功后自动递增小版本号")
        self.chk_auto_bump.setChecked(self._meta.auto_bump_version)
        self.ed_author = QLineEdit(self._meta.author)
        self.ed_players = QLineEdit(self._meta.players)
        self.ed_desc = QTextEdit()
        self.ed_desc.setPlainText(self._meta.description)
        self.ed_desc.setMinimumHeight(140)

        form.addRow("地图名称:", self.ed_real_name)
        form.addRow("当前版本号:", self.ed_version)
        form.addRow("", self.chk_auto_bump)
        form.addRow("作者:", self.ed_author)
        form.addRow("推荐玩家:", self.ed_players)
        form.addRow("地图简介:", self.ed_desc)
        return tab

    # ── Tab 2: 地图大小与镜头范围 ────────────────────────────────────────────
    def _build_size_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        info = self._size_info
        if info is None:
            warn = QLabel(
                "未在当前项目的 Lni 目录中找到 map/war3map.w3e。\n"
                "请先在项目工作台执行「解包地图 (转 Lni)」或创建地图后，再来调整地图大小。"
            )
            warn.setWordWrap(True)
            lay.addWidget(warn)
            lay.addStretch(1)
            scroll.setWidget(inner)
            return scroll

        # 1. 当前状态概览
        gb_cur = QGroupBox("当前地图尺寸")
        cf = QFormLayout(gb_cur)
        min_wx = info.center_x
        max_wx = info.center_x + info.width * 128.0
        min_wy = info.center_y
        max_wy = info.center_y + info.height * 128.0
        self.lbl_cur_size = QLabel(
            f"<b>{info.width} × {info.height}</b> 格（可玩区 {info.playable_width} × {info.playable_height} 格）"
        )
        self.lbl_cur_world = QLabel(f"X: [{min_wx:.0f}, {max_wx:.0f}]   Y: [{min_wy:.0f}, {max_wy:.0f}]")
        self.lbl_cur_world.setProperty("role", "muted")
        cf.addRow("当前大小:", self.lbl_cur_size)
        cf.addRow("世界坐标范围:", self.lbl_cur_world)
        lay.addWidget(gb_cur)

        # 2. 快捷目标尺寸
        gb_quick = QGroupBox("快捷设置目标尺寸（自动计算四边扩充/裁剪）")
        qg = QGridLayout(gb_quick)
        qg.setHorizontalSpacing(10)
        qg.setVerticalSpacing(8)

        self.cmb_target_w = QComboBox()
        self.cmb_target_h = QComboBox()
        sizes = list(STANDARD_MAP_SIZES)
        if info.width not in sizes:
            sizes.append(info.width)
        if info.height not in sizes:
            sizes.append(info.height)
        sizes = sorted(set(sizes))
        for s in sizes:
            self.cmb_target_w.addItem(f"{s} 格", s)
            self.cmb_target_h.addItem(f"{s} 格", s)
        self.cmb_target_w.setCurrentIndex(max(0, self.cmb_target_w.findData(info.width)))
        self.cmb_target_h.setCurrentIndex(max(0, self.cmb_target_h.findData(info.height)))

        self.cmb_resize_anchor = QComboBox()
        self.cmb_resize_anchor.addItem("居中对称扩充（推荐，保持地图中心不变）", "center")
        self.cmb_resize_anchor.addItem("向东 / 向北扩展（保持左下角不变）", "ne")
        self.cmb_resize_anchor.addItem("向东 / 向南扩展（保持左上角不变）", "se")
        self.cmb_resize_anchor.addItem("向西 / 向北扩展（保持右下角不变）", "nw")
        self.cmb_resize_anchor.addItem("向西 / 向南扩展（保持右上角不变）", "sw")

        btn_reset_size = QPushButton("重置为当前尺寸")
        btn_reset_size.clicked.connect(self._reset_map_size_inputs)

        qg.addWidget(QLabel("目标宽度:"), 0, 0)
        qg.addWidget(self.cmb_target_w, 0, 1)
        qg.addWidget(QLabel("目标高度:"), 0, 2)
        qg.addWidget(self.cmb_target_h, 0, 3)
        qg.addWidget(QLabel("扩充方向:"), 1, 0)
        qg.addWidget(self.cmb_resize_anchor, 1, 1, 1, 2)
        qg.addWidget(btn_reset_size, 1, 3)
        lay.addWidget(gb_quick)

        # 3. 四边独立增减（正数扩充，负数裁剪） + 实时地形渲染预览图
        gb_edges = QGroupBox("四边独立微调与实时地形预览（直接输入数字：正数扩充，负数裁剪；总宽高须为 32 的倍数）")
        eg = QGridLayout(gb_edges)
        eg.setHorizontalSpacing(10)
        eg.setVerticalSpacing(8)

        def _make_edge_spin() -> QSpinBox:
            sp = QSpinBox()
            sp.setRange(-448, 448)
            sp.setSingleStep(16)
            sp.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            sp.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sp.setFixedWidth(74)
            sp.setSuffix(" 格")
            sp.setValue(0)
            return sp

        self.sp_add_top = _make_edge_spin()
        self.sp_add_bottom = _make_edge_spin()
        self.sp_add_left = _make_edge_spin()
        self.sp_add_right = _make_edge_spin()

        self.size_preview_canvas = MapResizePreviewWidget(_load_terrain_preview_pixmap(self.cfg.map_lni_dir))
        self.lbl_size_preview = QLabel()
        self.lbl_size_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_size_preview.setWordWrap(True)

        top_box = QHBoxLayout()
        top_box.addStretch(1)
        top_box.addWidget(QLabel("北边 (上):"))
        top_box.addWidget(self.sp_add_top)
        top_box.addStretch(1)

        bot_box = QHBoxLayout()
        bot_box.addStretch(1)
        bot_box.addWidget(QLabel("南边 (下):"))
        bot_box.addWidget(self.sp_add_bottom)
        bot_box.addStretch(1)

        left_box = QVBoxLayout()
        left_box.addStretch(1)
        left_lbl = QLabel("西边 (左)")
        left_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_box.addWidget(left_lbl)
        left_box.addWidget(self.sp_add_left, 0, Qt.AlignmentFlag.AlignCenter)
        left_box.addStretch(1)

        right_box = QVBoxLayout()
        right_box.addStretch(1)
        right_lbl = QLabel("东边 (右)")
        right_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right_box.addWidget(right_lbl)
        right_box.addWidget(self.sp_add_right, 0, Qt.AlignmentFlag.AlignCenter)
        right_box.addStretch(1)

        eg.addLayout(top_box, 0, 1)
        eg.addLayout(left_box, 1, 0)
        eg.addWidget(self.size_preview_canvas, 1, 1)
        eg.addLayout(right_box, 1, 2)
        eg.addLayout(bot_box, 2, 1)
        eg.addWidget(self.lbl_size_preview, 3, 0, 1, 3)
        eg.setColumnStretch(1, 1)
        lay.addWidget(gb_edges)

        # 4. 镜头边界边距与小地图选项
        gb_cam = QGroupBox("镜头不可见边距 (Camera Complements) 与小地图")
        cam_lay = QVBoxLayout(gb_cam)
        cam_row = QHBoxLayout()
        cl, cr, cb, ct = info.camera_complements
        self.sp_cam_l = QSpinBox()
        self.sp_cam_r = QSpinBox()
        self.sp_cam_b = QSpinBox()
        self.sp_cam_t = QSpinBox()
        for lbl_txt, sp, val in (
            ("左边距:", self.sp_cam_l, cl),
            ("右边距:", self.sp_cam_r, cr),
            ("下边距:", self.sp_cam_b, cb),
            ("上边距:", self.sp_cam_t, ct),
        ):
            sp.setRange(0, 64)
            sp.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            sp.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sp.setFixedWidth(58)
            sp.setValue(int(val))
            sp.setSuffix(" 格")
            cam_row.addWidget(QLabel(lbl_txt))
            cam_row.addWidget(sp)
        cam_row.addStretch(1)
        cam_lay.addLayout(cam_row)

        self.lbl_cam_preview = QLabel()
        self.lbl_cam_preview.setProperty("role", "muted")
        self.lbl_cam_preview.setWordWrap(True)
        cam_lay.addWidget(self.lbl_cam_preview)

        self.chk_regen_minimap = QCheckBox("调整地图尺寸后自动重绘小地图 (resource/war3mapMap.blp)")
        self.chk_regen_minimap.setChecked(True)
        cam_lay.addWidget(self.chk_regen_minimap)
        lay.addWidget(gb_cam)

        lay.addStretch(1)

        # 绑定联动信号
        self.cmb_target_w.currentIndexChanged.connect(self._on_quick_size_changed)
        self.cmb_target_h.currentIndexChanged.connect(self._on_quick_size_changed)
        self.cmb_resize_anchor.currentIndexChanged.connect(self._on_quick_size_changed)
        for sp in (
            self.sp_add_left,
            self.sp_add_right,
            self.sp_add_bottom,
            self.sp_add_top,
            self.sp_cam_l,
            self.sp_cam_r,
            self.sp_cam_b,
            self.sp_cam_t,
        ):
            sp.valueChanged.connect(self._update_size_preview)

        self._update_size_preview()
        scroll.setWidget(inner)
        return scroll

    def _reset_map_size_inputs(self) -> None:
        info = self._size_info
        if info is None:
            return
        self._syncing_size_ui = True
        try:
            self.cmb_target_w.setCurrentIndex(max(0, self.cmb_target_w.findData(info.width)))
            self.cmb_target_h.setCurrentIndex(max(0, self.cmb_target_h.findData(info.height)))
            self.sp_add_left.setValue(0)
            self.sp_add_right.setValue(0)
            self.sp_add_bottom.setValue(0)
            self.sp_add_top.setValue(0)
            cl, cr, cb, ct = info.camera_complements
            self.sp_cam_l.setValue(cl)
            self.sp_cam_r.setValue(cr)
            self.sp_cam_b.setValue(cb)
            self.sp_cam_t.setValue(ct)
        finally:
            self._syncing_size_ui = False
        self._update_size_preview()

    def _on_quick_size_changed(self) -> None:
        if self._syncing_size_ui or self._size_info is None:
            return
        info = self._size_info
        tw = int(self.cmb_target_w.currentData() or info.width)
        th = int(self.cmb_target_h.currentData() or info.height)
        dw = tw - info.width
        dh = th - info.height
        anchor = str(self.cmb_resize_anchor.currentData() or "center")

        if anchor == "center":
            add_l = dw // 2
            add_r = dw - add_l
            add_b = dh // 2
            add_t = dh - add_b
        elif anchor == "ne":
            add_l, add_r, add_b, add_t = 0, dw, 0, dh
        elif anchor == "se":
            add_l, add_r, add_b, add_t = 0, dw, dh, 0
        elif anchor == "nw":
            add_l, add_r, add_b, add_t = dw, 0, 0, dh
        else:  # sw
            add_l, add_r, add_b, add_t = dw, 0, dh, 0

        self._syncing_size_ui = True
        try:
            self.sp_add_left.setValue(add_l)
            self.sp_add_right.setValue(add_r)
            self.sp_add_bottom.setValue(add_b)
            self.sp_add_top.setValue(add_t)
        finally:
            self._syncing_size_ui = False
        self._update_size_preview()

    def _get_pending_size_changes(self) -> Tuple[int, int, int, int, Tuple[int, int, int, int], bool, bool]:
        """返回 (add_l, add_r, add_b, add_t, cam_comp, grid_changed, cam_changed)。"""
        info = self._size_info
        if info is None or not hasattr(self, "sp_add_left"):
            return 0, 0, 0, 0, (6, 6, 4, 8), False, False
        al = int(self.sp_add_left.value())
        ar = int(self.sp_add_right.value())
        ab = int(self.sp_add_bottom.value())
        at = int(self.sp_add_top.value())
        comp = (
            int(self.sp_cam_l.value()),
            int(self.sp_cam_r.value()),
            int(self.sp_cam_b.value()),
            int(self.sp_cam_t.value()),
        )
        grid_changed = any((al, ar, ab, at))
        cam_changed = comp != info.camera_complements
        return al, ar, ab, at, comp, grid_changed, cam_changed

    def _update_size_preview(self) -> None:
        info = self._size_info
        if info is None or not hasattr(self, "lbl_size_preview"):
            return
        al, ar, ab, at, comp, grid_changed, cam_changed = self._get_pending_size_changes()
        new_w = info.width + al + ar
        new_h = info.height + ab + at

        valid_w = MIN_MAP_SIZE <= new_w <= MAX_MAP_SIZE and (new_w % SIZE_STEP == 0)
        valid_h = MIN_MAP_SIZE <= new_h <= MAX_MAP_SIZE and (new_h % SIZE_STEP == 0)
        is_valid = valid_w and valid_h

        if hasattr(self, "size_preview_canvas"):
            self.size_preview_canvas.set_preview_state(
                info.width, info.height, al, ar, ab, at, comp, is_valid
            )

        if not is_valid:
            self.lbl_size_preview.setText(
                f"<span style='color:#ff6b6b;'><b>目标：{new_w} × {new_h}（不合法）</b><br>"
                f"宽高须在 {MIN_MAP_SIZE}~{MAX_MAP_SIZE} 之间且为 {SIZE_STEP} 的倍数</span>"
            )
            self.lbl_cam_preview.setText("请调整四边偏移，使新宽高为 32 的倍数。")
            return

        new_cx = info.center_x - al * 128.0
        new_cy = info.center_y - ab * 128.0
        bounds, eff_comp, pw, ph = compute_camera_bounds(new_cx, new_cy, new_w, new_h, comp)

        has_crop = any(v < 0 for v in (al, ar, ab, at))
        if not grid_changed and not cam_changed:
            status_html = f"<b>保持 {new_w} × {new_h} 格</b><br><span style='color:#8e95a3;'>未修改地图尺寸</span>"
        elif has_crop:
            status_html = (
                f"<b>{info.width}×{info.height} → {new_w}×{new_h} 格</b><br>"
                "<span style='color:#f59f00;'>⚠ 包含裁剪边，超出范围的旧地形将被移除；保留区世界坐标不变</span>"
            )
        else:
            status_html = (
                f"<b>{info.width}×{info.height} → {new_w}×{new_h} 格</b><br>"
                "<span style='color:#51cf66;'>✓ 合法扩充，已有地形与单位世界坐标保持不变</span>"
            )
        self.lbl_size_preview.setText(status_html)
        self.lbl_cam_preview.setText(
            f"调整后可玩区：{pw} × {ph} 格 | "
            f"镜头范围 X: [{bounds[0]:.0f}, {bounds[2]:.0f}]  Y: [{bounds[1]:.0f}, {bounds[3]:.0f}]"
            f"（有效边距 L/R/B/T = {eff_comp[0]}/{eff_comp[1]}/{eff_comp[2]}/{eff_comp[3]}）"
        )

    # ── Tab 2: 载入画面 ─────────────────────────────────────────────────────
    def _build_loading_tab(self) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self.cmb_load_mode = QComboBox()
        self.cmb_load_mode.addItem("默认载入图", "default")
        self.cmb_load_mode.addItem("战役内置载入图", "campaign")
        self.cmb_load_mode.addItem("自定义导入载入图 (.mdx)", "custom")
        idx = self.cmb_load_mode.findData(self._meta.loading_mode)
        self.cmb_load_mode.setCurrentIndex(max(0, idx))

        self.cmb_campaign_ls = QComboBox()
        for cid, clbl in CAMPAIGN_LOADING_SCREENS:
            self.cmb_campaign_ls.addItem(f"{cid}: {clbl}", cid)
        cidx = self.cmb_campaign_ls.findData(self._meta.loading_index)
        if cidx >= 0:
            self.cmb_campaign_ls.setCurrentIndex(cidx)

        self.ed_load_path = QLineEdit(self._meta.loading_path)
        self.ed_load_path.setPlaceholderText(r"例如：LoadingScreen.mdx")
        self.ed_load_title = QLineEdit(self._meta.loading_title)
        self.ed_load_subtitle = QLineEdit(self._meta.loading_subtitle)
        self.ed_load_text = QTextEdit()
        self.ed_load_text.setPlainText(self._meta.loading_text)
        self.ed_load_text.setMinimumHeight(120)

        form.addRow("载入画面模式:", self.cmb_load_mode)
        form.addRow("战役预设序号:", self.cmb_campaign_ls)
        form.addRow("自定义模型路径:", self.ed_load_path)
        form.addRow("载入标题:", self.ed_load_title)
        form.addRow("载入子标题:", self.ed_load_subtitle)
        form.addRow("载入说明文本:", self.ed_load_text)
        return tab

    # ── Tab 3: 选项与迷雾环境 ───────────────────────────────────────────────
    def _build_env_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        # 选项组
        gb_opt = QGroupBox("地图常用选项")
        og = QGridLayout(gb_opt)
        self.cmb_game_data = QComboBox()
        for k, v in GAME_DATA_SET_LABELS.items():
            self.cmb_game_data.addItem(v, k)
        gidx = self.cmb_game_data.findData(self._meta.game_data_set)
        if gidx >= 0:
            self.cmb_game_data.setCurrentIndex(gidx)
        og.addWidget(QLabel("游戏数据设置:"), 0, 0)
        og.addWidget(self.cmb_game_data, 0, 1)

        self.chk_custom_forces = QCheckBox("使用自定义势力 (队伍)")
        self.chk_custom_forces.setChecked(self._meta.custom_forces)
        self.chk_fixed_players = QCheckBox("固定玩家设置")
        self.chk_fixed_players.setChecked(self._meta.fixed_player_settings)
        self.chk_hide_minimap = QCheckBox("预览画面隐藏小地图")
        self.chk_hide_minimap.setChecked(self._meta.hide_minimap)
        self.chk_masked_vis = QCheckBox("迷雾区域部分可见")
        self.chk_masked_vis.setChecked(self._meta.masked_areas_partially_visible)
        self.chk_wave_cliff = QCheckBox("悬崖岸边显示水波")
        self.chk_wave_cliff.setChecked(self._meta.show_water_waves_cliff)
        self.chk_wave_roll = QCheckBox("起伏岸边显示水波")
        self.chk_wave_roll.setChecked(self._meta.show_water_waves_rolling)
        self.chk_item_cls = QCheckBox("使用物品分类系统")
        self.chk_item_cls.setChecked(self._meta.use_item_classification)

        og.addWidget(self.chk_custom_forces, 1, 0)
        og.addWidget(self.chk_fixed_players, 1, 1)
        og.addWidget(self.chk_hide_minimap, 2, 0)
        og.addWidget(self.chk_masked_vis, 2, 1)
        og.addWidget(self.chk_wave_cliff, 3, 0)
        og.addWidget(self.chk_wave_roll, 3, 1)
        og.addWidget(self.chk_item_cls, 4, 0)
        lay.addWidget(gb_opt)

        # 迷雾组
        gb_fog = QGroupBox("地形迷雾")
        ff = QFormLayout(gb_fog)
        self.chk_use_fog = QCheckBox("启用地形迷雾")
        self.chk_use_fog.setChecked(self._meta.use_terrain_fog)
        self.cmb_fog_style = QComboBox()
        for k, v in FOG_STYLE_LABELS.items():
            self.cmb_fog_style.addItem(v, k)
        fidx = self.cmb_fog_style.findData(self._meta.fog_style)
        if fidx >= 0:
            self.cmb_fog_style.setCurrentIndex(fidx)
        self.sp_fog_start = QDoubleSpinBox()
        self.sp_fog_start.setRange(0.0, 50000.0)
        self.sp_fog_start.setValue(self._meta.fog_z_start)
        self.sp_fog_end = QDoubleSpinBox()
        self.sp_fog_end.setRange(0.0, 50000.0)
        self.sp_fog_end.setValue(self._meta.fog_z_end)
        self.sp_fog_density = QDoubleSpinBox()
        self.sp_fog_density.setRange(0.0, 10.0)
        self.sp_fog_density.setSingleStep(0.05)
        self.sp_fog_density.setValue(self._meta.fog_density)
        fog_color_w, self.sp_fog_rgba = _rgba_spin_row(self._meta.fog_color)

        ff.addRow("", self.chk_use_fog)
        ff.addRow("迷雾曲线:", self.cmb_fog_style)
        ff.addRow("Z 轴起点:", self.sp_fog_start)
        ff.addRow("Z 轴终点:", self.sp_fog_end)
        ff.addRow("密度:", self.sp_fog_density)
        ff.addRow("迷雾颜色:", fog_color_w)
        lay.addWidget(gb_fog)

        # 环境组
        gb_env = QGroupBox("气候、光照与水色")
        ef = QFormLayout(gb_env)
        self.chk_weather = QCheckBox("启用全局天气")
        self.chk_weather.setChecked(self._meta.use_global_weather)
        self.cmb_weather = QComboBox()
        for code, lbl in WEATHER_PRESETS:
            self.cmb_weather.addItem(f"{lbl} ({code})", code)
        widx = self.cmb_weather.findData(self._meta.global_weather)
        if widx >= 0:
            self.cmb_weather.setCurrentIndex(widx)

        self.chk_sound = QCheckBox("自定义音效环境")
        self.chk_sound.setChecked(self._meta.use_custom_sound_env)
        self.cmb_sound = QComboBox()
        self.cmb_sound.setEditable(True)
        for s in SOUND_ENV_PRESETS:
            self.cmb_sound.addItem(s)
        if self._meta.sound_env:
            self.cmb_sound.setCurrentText(self._meta.sound_env)

        self.chk_light = QCheckBox("自定义光照环境")
        self.chk_light.setChecked(self._meta.use_custom_light_env)
        self.cmb_light = QComboBox()
        for code, lbl in LIGHTING_PRESETS:
            self.cmb_light.addItem(f"{lbl} ({code})", code)
        lidx = self.cmb_light.findData(self._meta.light_env)
        if lidx >= 0:
            self.cmb_light.setCurrentIndex(lidx)

        self.chk_water = QCheckBox("自定义水面染色")
        self.chk_water.setChecked(self._meta.use_water_color)
        water_color_w, self.sp_water_rgba = _rgba_spin_row(self._meta.water_color)

        ef.addRow(self.chk_weather, self.cmb_weather)
        ef.addRow(self.chk_sound, self.cmb_sound)
        ef.addRow(self.chk_light, self.cmb_light)
        ef.addRow(self.chk_water, water_color_w)
        lay.addWidget(gb_env)

        # v0.6.0 次世代渲染与实时视觉质检
        gb_render = QGroupBox("v0.6.0 次世代渲染与实时视觉质检")
        rf = QFormLayout(gb_render)
        extra = dict(self.cfg.extra_settings or {})
        preset, capture, resolution = _normalise_render_settings(extra)
        self.cmb_render_preset = QComboBox()
        for key, label in _render_preset_entries():
            self.cmb_render_preset.addItem(label, key)
        preset_idx = self.cmb_render_preset.findData(preset)
        self.cmb_render_preset.setCurrentIndex(max(0, preset_idx))

        self.chk_visual_qa_capture = QCheckBox("启用实时视觉质检自动截图")
        self.chk_visual_qa_capture.setChecked(capture)
        self.cmb_visual_qa_resolution = QComboBox()
        self.cmb_visual_qa_resolution.addItem("1600 × 900", "1600x900")
        self.cmb_visual_qa_resolution.addItem("1920 × 1080", "1920x1080")
        resolution_idx = self.cmb_visual_qa_resolution.findData(resolution)
        self.cmb_visual_qa_resolution.setCurrentIndex(max(0, resolution_idx))
        rf.addRow("默认渲染预设:", self.cmb_render_preset)
        rf.addRow("自动截图:", self.chk_visual_qa_capture)
        rf.addRow("质检分辨率:", self.cmb_visual_qa_resolution)
        lay.addWidget(gb_render)
        lay.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    # ── Tab 4: 12 玩家与队伍 ────────────────────────────────────────────────
    def _build_players_teams_tab(self) -> QWidget:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        lay.addWidget(QLabel("玩家槽位（玩家 1 ~ 12，控制者设为「没有」则不启用该槽位）："))
        self.tbl_players = QTableWidget(12, 5)
        self.tbl_players.setHorizontalHeaderLabels(["槽位", "玩家名称", "控制者", "种族", "固定出生点"])
        self.tbl_players.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_players.verticalHeader().setVisible(False)

        slot_map = {p.slot: p for p in self._meta.player_slots}
        self._player_widgets: List[Tuple[QLineEdit, QComboBox, QComboBox, QCheckBox]] = []
        for i in range(12):
            ps = slot_map.get(i, PlayerSlot(slot=i, controller=0))
            it_slot = QTableWidgetItem(f"玩家 {i + 1}")
            it_slot.setFlags(Qt.ItemFlag.ItemIsEnabled)
            it_slot.setForeground(QColor(WAR3_PLAYER_COLORS[i]))
            self.tbl_players.setItem(i, 0, it_slot)

            ed_nm = QLineEdit(ps.name or f"玩家 {i + 1}")
            cmb_ctrl = QComboBox()
            for k, v in CONTROLLER_LABELS.items():
                cmb_ctrl.addItem(v, k)
            ci = cmb_ctrl.findData(ps.controller)
            if ci >= 0:
                cmb_ctrl.setCurrentIndex(ci)

            cmb_race = QComboBox()
            for k, v in RACE_LABELS.items():
                cmb_race.addItem(v, k)
            ri = cmb_race.findData(ps.race)
            if ri >= 0:
                cmb_race.setCurrentIndex(ri)

            chk_fix = QCheckBox()
            chk_fix.setChecked(ps.fixed_start)
            fix_w = QWidget()
            fl = QHBoxLayout(fix_w)
            fl.setContentsMargins(0, 0, 0, 0)
            fl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            fl.addWidget(chk_fix)

            self.tbl_players.setCellWidget(i, 1, ed_nm)
            self.tbl_players.setCellWidget(i, 2, cmb_ctrl)
            self.tbl_players.setCellWidget(i, 3, cmb_race)
            self.tbl_players.setCellWidget(i, 4, fix_w)
            self._player_widgets.append((ed_nm, cmb_ctrl, cmb_race, chk_fix))
        lay.addWidget(self.tbl_players, 3)

        # 队伍表
        t_head = QHBoxLayout()
        t_head.addWidget(QLabel("队伍 / 势力设置（成员填 1~12 逗号分隔，如 1,2,3）："), 1)
        b_add_team = QPushButton("＋ 添加队伍")
        b_add_team.clicked.connect(self._add_team_row)
        b_del_team = QPushButton("🗑 删除选中队伍")
        b_del_team.clicked.connect(self._del_team_row)
        t_head.addWidget(b_add_team)
        t_head.addWidget(b_del_team)
        lay.addLayout(t_head)

        self.tbl_teams = QTableWidget(0, 7)
        self.tbl_teams.setHorizontalHeaderLabels(
            ["队伍名称", "玩家编号", "结盟", "结盟胜利", "共享视野", "共享控制", "高级控制"]
        )
        self.tbl_teams.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_teams.verticalHeader().setVisible(False)
        for team in self._meta.team_slots or [TeamSlot(name="队伍 1", players=[1])]:
            self._append_team_row(team)
        lay.addWidget(self.tbl_teams, 2)
        return tab

    def _append_team_row(self, team: TeamSlot) -> None:
        r = self.tbl_teams.rowCount()
        self.tbl_teams.insertRow(r)
        self.tbl_teams.setItem(r, 0, QTableWidgetItem(team.name or f"队伍 {r + 1}"))
        self.tbl_teams.setItem(r, 1, QTableWidgetItem(",".join(str(p) for p in team.players)))
        for col, flag_val in enumerate(
            (team.allied, team.allied_victory, team.share_vision, team.share_unit_control, team.share_adv_control),
            start=2,
        ):
            chk = QCheckBox()
            chk.setChecked(bool(flag_val))
            cw = QWidget()
            cl = QHBoxLayout(cw)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cl.addWidget(chk)
            self.tbl_teams.setCellWidget(r, col, cw)

    def _add_team_row(self) -> None:
        self._append_team_row(TeamSlot(name=f"队伍 {self.tbl_teams.rowCount() + 1}", players=[]))

    def _del_team_row(self) -> None:
        r = self.tbl_teams.currentRow()
        if r >= 0 and self.tbl_teams.rowCount() > 1:
            self.tbl_teams.removeRow(r)

    # ── 保存逻辑 ─────────────────────────────────────────────────────────────
    def _collect_meta(self) -> ProjectMeta:
        slot_old = {p.slot: p for p in self._meta.player_slots}
        players: List[PlayerSlot] = []
        for i, (ed_nm, cmb_ctrl, cmb_race, chk_fix) in enumerate(self._player_widgets):
            old = slot_old.get(i)
            players.append(
                PlayerSlot(
                    slot=i,
                    name=ed_nm.text().strip() or f"玩家 {i + 1}",
                    controller=int(cmb_ctrl.currentData() or 0),
                    race=int(cmb_race.currentData() or 0),
                    fixed_start=chk_fix.isChecked(),
                    start_x=old.start_x if old else 0.0,
                    start_y=old.start_y if old else 0.0,
                )
            )

        teams: List[TeamSlot] = []
        for r in range(self.tbl_teams.rowCount()):
            nm = (self.tbl_teams.item(r, 0).text() if self.tbl_teams.item(r, 0) else f"队伍 {r + 1}").strip()
            raw_p = (self.tbl_teams.item(r, 1).text() if self.tbl_teams.item(r, 1) else "").strip()
            plist: List[int] = []
            for tok in raw_p.replace("，", ",").split(","):
                tok = tok.strip()
                if tok.isdigit() and 1 <= int(tok) <= 12:
                    plist.append(int(tok))

            def _chk(col: int) -> bool:
                cw = self.tbl_teams.cellWidget(r, col)
                cb = cw.findChild(QCheckBox) if cw else None
                return bool(cb and cb.isChecked())

            teams.append(
                TeamSlot(
                    name=nm or f"队伍 {r + 1}",
                    players=plist,
                    allied=_chk(2),
                    allied_victory=_chk(3),
                    share_vision=_chk(4),
                    share_unit_control=_chk(5),
                    share_adv_control=_chk(6),
                )
            )

        return ProjectMeta(
            real_name=self.ed_real_name.text().strip() or self.cfg.map_name or "War3Py Map",
            version=self.ed_version.text().strip() or "1.0.000",
            auto_bump_version=self.chk_auto_bump.isChecked(),
            author=self.ed_author.text().strip() or "War3Py Studio",
            players=self.ed_players.text().strip() or "1-4",
            description=self.ed_desc.toPlainText().strip(),
            loading_mode=str(self.cmb_load_mode.currentData() or "default"),
            loading_index=int(self.cmb_campaign_ls.currentData() if self.cmb_campaign_ls.currentData() is not None else -1),
            loading_title=self.ed_load_title.text().strip(),
            loading_subtitle=self.ed_load_subtitle.text().strip(),
            loading_text=self.ed_load_text.toPlainText().strip(),
            loading_path=self.ed_load_path.text().strip(),
            custom_forces=self.chk_custom_forces.isChecked(),
            fixed_player_settings=self.chk_fixed_players.isChecked(),
            hide_minimap=self.chk_hide_minimap.isChecked(),
            masked_areas_partially_visible=self.chk_masked_vis.isChecked(),
            show_water_waves_cliff=self.chk_wave_cliff.isChecked(),
            show_water_waves_rolling=self.chk_wave_roll.isChecked(),
            use_item_classification=self.chk_item_cls.isChecked(),
            game_data_set=int(self.cmb_game_data.currentData() if self.cmb_game_data.currentData() is not None else 2),
            use_terrain_fog=self.chk_use_fog.isChecked(),
            fog_style=int(self.cmb_fog_style.currentData() or 0),
            fog_z_start=float(self.sp_fog_start.value()),
            fog_z_end=float(self.sp_fog_end.value()),
            fog_density=float(self.sp_fog_density.value()),
            fog_color=tuple(sp.value() for sp in self.sp_fog_rgba),  # type: ignore[arg-type]
            use_global_weather=self.chk_weather.isChecked(),
            global_weather=str(self.cmb_weather.currentData() or "RAhr"),
            use_custom_sound_env=self.chk_sound.isChecked(),
            sound_env=self.cmb_sound.currentText().strip(),
            use_custom_light_env=self.chk_light.isChecked(),
            light_env=str(self.cmb_light.currentData() or "L"),
            use_water_color=self.chk_water.isChecked(),
            water_color=tuple(sp.value() for sp in self.sp_water_rgba),  # type: ignore[arg-type]
            player_slots=players,
            team_slots=teams,
            use_custom_skin=self._meta.use_custom_skin,
            custom_skin=dict(self._meta.custom_skin),
        )

    def _on_save(self) -> None:
        if not self.cfg.project_dir:
            QMessageBox.warning(self, "未选择项目", "请先选择一个地图项目目录。")
            return

        # 若用户修改了地图大小或镜头边距，先校验合法性
        al, ar, ab, at, comp, grid_changed, cam_changed = self._get_pending_size_changes()
        if self._size_info is not None and (grid_changed or cam_changed):
            new_w = self._size_info.width + al + ar
            new_h = self._size_info.height + ab + at
            if not (MIN_MAP_SIZE <= new_w <= MAX_MAP_SIZE and new_w % SIZE_STEP == 0) or not (
                MIN_MAP_SIZE <= new_h <= MAX_MAP_SIZE and new_h % SIZE_STEP == 0
            ):
                QMessageBox.warning(
                    self,
                    "地图尺寸不合法",
                    f"目标尺寸 {new_w} × {new_h} 不符合魔兽争霸3规范：\n"
                    f"宽度与高度均必须在 {MIN_MAP_SIZE}~{MAX_MAP_SIZE} 之间，且为 {SIZE_STEP} 的倍数。",
                )
                self.tabs.setCurrentIndex(1)
                return
            if any(v < 0 for v in (al, ar, ab, at)):
                ret = QMessageBox.question(
                    self,
                    "确认裁剪地图",
                    f"当前设置包含负数边（西:{al}, 东:{ar}, 南:{ab}, 北:{at}），\n"
                    f"将把地图从 {self._size_info.width}×{self._size_info.height} 调整为 {new_w}×{new_h}，\n"
                    "被裁剪区域外的地形数据将被永久移除。是否继续？",
                )
                if ret != QMessageBox.StandardButton.Yes:
                    return

        meta = self._collect_meta()
        save_project_meta(self.cfg.project_path, meta)
        extra = dict(self.cfg.extra_settings or {})
        _store_extra_value(
            extra,
            _RENDER_PRESET_KEY,
            str(self.cmb_render_preset.currentData() or "Neutral"),
            "default_render_preset",
            "render_preset",
        )
        _store_extra_value(
            extra,
            _VISUAL_QA_CAPTURE_KEY,
            bool(self.chk_visual_qa_capture.isChecked()),
            "live_visual_qa_auto_capture",
            "visual_qa_enabled",
        )
        _store_extra_value(
            extra,
            _VISUAL_QA_RESOLUTION_KEY,
            str(self.cmb_visual_qa_resolution.currentData() or "1600x900"),
            "live_visual_qa_resolution",
        )
        self.cfg.extra_settings = extra
        save_config(self.cfg)
        msg = apply_meta_to_lni(meta, self.cfg.map_lni_dir, include_version=False)
        self.on_log("OK", f"已保存 project.toml；{msg}")

        if self._size_info is not None and (grid_changed or cam_changed):
            try:
                _new_info, resize_msg = resize_map_lni(
                    self.cfg.map_lni_dir,
                    add_left=al,
                    add_right=ar,
                    add_bottom=ab,
                    add_top=at,
                    camera_complements=comp,
                    regenerate_minimap=bool(self.chk_regen_minimap.isChecked()),
                )
                self.map_resized = True
                self.on_log("OK", resize_msg)
            except Exception as exc:
                QMessageBox.critical(self, "调整地图尺寸失败", f"调整地图大小时出错：\n{exc}")
                return

        self.accept()
