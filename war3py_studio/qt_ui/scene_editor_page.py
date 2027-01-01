"""Render scene workbench. The document owns serialization and history."""
import base64
import json
import math
from copy import copy, deepcopy
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QTimer, QPointF, QRectF, QSignalBlocker
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QIntValidator
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QSplitter, QTabWidget,
    QPlainTextEdit, QTreeWidget, QTreeWidgetItem, QScrollArea, QFrame, QLabel,
    QPushButton, QLineEdit, QComboBox, QCheckBox, QSpinBox, QDoubleSpinBox,
    QSlider, QMenu, QFileDialog, QColorDialog, QMessageBox, QInputDialog,
    QSizePolicy, QApplication, QToolButton, QGroupBox, QButtonGroup,
)
from war3py_studio.core.bridge_client import StudioBridgeClient, clean_indicator_preview, clean_unit_fx
from war3py_studio.core.render_scene_doc import (
    P5_FIELDS, P6_FIELDS, VOLUME_FIELDS, VOLUME_SWITCHES, clean_volume_profile, volume_value,
    INDICATOR_SHAPES, TELEGRAPH_SHAPES, INDICATOR_STYLES, TELEGRAPH_STYLES,
    UNIT_SHADER_FX_MODES, WEATHER_MODES, _defaults, asset_directories)
from .shader_material_editor import ShaderMaterialEditorWidget, properties, field
from .asset_pbr_browser_widget import AssetPbrBrowserWidget, ENVIRONMENT, PBR
from .studio_viewport_core import StudioWorld3DPreviewHost
from .cinematic_sequencer_widget import CinematicDocument, CinematicSequencerWidget, frame
from .theme import get_workbench_paint_palette, set_save_state


P4_FIELDS = {
    **ENVIRONMENT, "footprint_decals": ("足迹贴花", False),
    "reverb_preset": ("混响预设", 0), "reverb_wet": ("混响湿度", 0.),
}

VOLUME_LABELS = {
    "cloud_shadow_strength": "云影强度", "cloud_shadow_scale": "云影缩放",
    "cloud_shadow_speed": "云影速度", "ssgi_strength": "SSGI 间接光强度",
    "water_caustics_strength": "浅水焦散强度", "water_ripple_strength": "水面涟漪强度",
    "distortion_strength": "屏幕扭曲强度",
    "render_scale": "渲染比例",
    "fsr_enabled": "FSR 1.0 超分",
    "temperature": "色温（冷 → 暖）", "tone_mapper": "色调映射",
    "lut_preset": "LUT 预设", "lut_strength": "LUT 强度",
    "cas_sharpness": "CAS 锐化强度", "radial_blur": "径向模糊",
    "csm_shadow_strength": "实时太阳阴影强度", "aa_mode": "抗锯齿模式",
    "volumetric_fog_strength": "体积雾强度",
    "volumetric_fog_density": "体积雾密度",
    "volumetric_fog_anisotropy": "体积雾各向异性",
    "volumetric_fog_height_falloff": "体积雾高度衰减",
    "volumetric_fog_scatter_gain": "体积雾散射增益",
    "forward_plus_enabled": "Forward+ 光照",
    "depth_decals_enabled": "深度贴花",
    "froxel_fog_enabled": "Froxel 体积雾",
    "gpu_particles_enabled": "GPU 粒子",
    "grass_enabled": "GPU 互动草地", "grass_density": "草地密度",
    "grass_wind_strength": "草地风力", "grass_blade_height": "草叶高度",
    "ssr_enabled": "水面 / 湿砖 SSR 倒影", "ssr_strength": "SSR 强度",
}
VOLUME_CHOICES = {
    "tone_mapper": ("D4 PBR Neutral", "AgX", "ACES"),
    "lut_preset": ("关闭", "暗黑圣域", "血月", "寒霜裂隙", "经典暖调"),
    "aa_mode": ("关闭", "仅 CAS", "SMAA 1x", "SMAA 1x + CAS"),
}


def button(title, action=None):
    widget = QPushButton(title)
    if action:
        widget.clicked.connect(lambda: action())
    return widget


def row(*widgets):
    layout = QHBoxLayout()
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(5)
    for widget in widgets:
        layout.addWidget(widget)
    return layout


def panel():
    widget = QFrame()
    widget.setObjectName("Panel")
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(6)
    return widget, layout


def combo(items=(), editable=False):
    widget = QComboBox()
    widget.setEditable(editable)
    widget.setMinimumContentsLength(3)
    widget.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    widget.addItems([str(i) for i in items])
    return widget


def xy(point):
    return QPointF(float(point[0]), -float(point[1]))


class SceneGizmoCanvas(QWidget):
    picked = Signal(str, str)
    moved = Signal(str, str, float, float, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = {}
        self.zoom = .45
        self.origin = QPointF()
        self.drag = self.pan = None
        self.setMinimumSize(180, 160)

    def set_state(self, state):
        self.state = state
        self.update()

    def nodes(self):
        for group in ("volumes", "game_objects", "lights"):
            for node in self.state.get(group, ()):
                if group == "volumes" and str(node.get("shape")).lower() == "global":
                    continue
                if group == "lights" and str(node.get("type","point")).lower() not in ("point","spot"):
                    continue
                pos = node.get("center", node.get("position", node.get("pos")))
                try:
                    p = xy(pos)
                    if math.isfinite(p.x()) and math.isfinite(p.y()):
                        yield group, node, p
                except (IndexError, KeyError, ValueError, TypeError, OverflowError):
                    continue

    def screen(self, point):
        return (point-self.origin)*self.zoom + QPointF(self.rect().center())

    def extent(self, node):
        try:
            pad = float(node.get("blend_distance", 0))
            r = float(node.get("radius", node.get("range", 0)))
            half = node.get("half_extents") if str(node.get("shape")).lower() == "box" else None
            x, y = half[:2] if half else (r, r)
            return tuple(min(1e9, max(0, float(n))) for n in (x, y, pad))
        except (TypeError, ValueError, OverflowError):
            return 0, 0, 0

    def fit(self, selected=False):
        bounds = QRectF()
        for _, node, point in self.nodes():
            if selected and not node.get("selected"):
                continue
            x, y, pad = self.extent(node)
            x, y = max(32, x+pad), max(32, y+pad)
            bounds |= QRectF(point.x()-x, point.y()-y, 2*x, 2*y)
        if not bounds.isEmpty():
            self.origin = bounds.center()
            if not selected:
                self.zoom = max(.00001, min(8, .8*self.width()/bounds.width(), .8*self.height()/bounds.height()))
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        colors = get_workbench_paint_palette(self.palette())
        p.fillRect(self.rect(), colors["bg"])
        zero = self.screen(QPointF())
        step = 2**math.ceil(math.log2(45/self.zoom))
        spacing = step*self.zoom
        p.setPen(colors["grid"])
        for x in range(int(self.width()/spacing)+1):
            u = round(zero.x()%spacing + x*spacing)
            p.drawLine(u, 0, u, self.height())
        for y in range(int(self.height()/spacing)+1):
            v = round(zero.y()%spacing + y*spacing)
            p.drawLine(0, v, self.width(), v)
        p.setPen(colors["red"])
        p.drawLine(QPointF(0,zero.y()), QPointF(self.width(),zero.y()))
        p.setPen(colors["green"])
        p.drawLine(QPointF(zero.x(),0), QPointF(zero.x(),self.height()))
        p.setRenderHint(QPainter.Antialiasing)
        for group, node, point in self.nodes():
            c = self.screen(point)
            selected = node.get("selected")
            kind = {"volumes": "cyan", "game_objects": "blue", "lights": "gold"}[group]
            color = colors["orange" if selected else kind]
            p.setOpacity(1 if node.get("enabled", True) and node.get("active", True) else .35)
            x, y, pad = self.extent(node)
            for margin in dict.fromkeys((pad, 0)):
                w, h = (x+margin)*self.zoom, (y+margin)*self.zoom
                p.setPen(QPen(color, 2 if selected else 1, Qt.DashLine if margin else Qt.SolidLine))
                fill = QColor(color)
                fill.setAlpha(9 if margin else 23)
                p.setBrush(fill)
                if str(node.get("shape")).lower() == "box":
                    p.drawRect(QRectF(c.x()-w, c.y()-h, 2*w, 2*h))
                elif w:
                    p.drawEllipse(c, w, h)
            p.setBrush(color)
            if group == "lights":
                p.drawEllipse(c, 4, 4)
            else:
                p.drawPolygon(QPolygonF([c+QPointF(dx,dy) for dx,dy in [(0,-7),(7,0),(0,7),(-7,0)]]))
            if group != "lights" and node.get("id"):
                p.drawText(c+QPointF(11,-8), str(node.get("name") or node.get("id","")))
        p.setOpacity(1)
        p.setPen(colors["muted"])
        p.drawText(12, 22, f"TOP   XY    /    GRID  {step:g}    /    {self.zoom:.2f}×")
        p.drawText(12, self.height()-12, "左键拖动节点   ·   中键 / 右键平移   ·   滚轮缩放")

    def wheelEvent(self, event):
        delta = event.position()-QPointF(self.rect().center())
        before = delta/self.zoom
        self.zoom = min(32, max(.00001, self.zoom*1.2**max(-8,min(8,event.angleDelta().y()/120))))
        self.origin += before-delta/self.zoom
        self.update()

    def mousePressEvent(self, event):
        if event.button() in (Qt.MiddleButton, Qt.RightButton):
            self.pan = event.position()
        elif event.button() == Qt.LeftButton:
            best = 14
            self.drag = None
            for group, node, point in self.nodes():
                delta = self.screen(point)-event.position()
                distance = math.hypot(delta.x(), delta.y())
                if distance <= best:
                    best = distance
                    section = "game_objects" if group == "lights" else group
                    self.drag = (section, str(node.get("object_id") or node.get("id")), point, event.position())
            if self.drag:
                self.first = True
                self.picked.emit(*self.drag[:2])

    def mouseMoveEvent(self, event):
        if self.pan is not None:
            self.origin -= (event.position()-self.pan)/self.zoom
            self.pan = event.position()
            self.update()
        elif self.drag:
            section, key, pos, start = self.drag
            point = pos + (event.position()-start)/self.zoom
            self.moved.emit(section, key, point.x(), -point.y(), self.first)
            self.first = False

    def mouseReleaseEvent(self, event):
        self.drag = self.pan = None


GROUPS = {
    "volumes":"🌐  Volumes", "game_objects":"💡  GameObjects & Lights",
    "render_features":"✨  RenderFeatures", "materials":"🎨  Materials",
    "shaders":"⚡  Shaders", "cameras":"📷  Cameras", "render_textures":"▣  Render Textures",
    "terrain_layers":"🏔  Terrain Layers", "meshes":"◇  Meshes", "textures":"▧  Textures",
}


SECTION_HELP = {
    "volumes": "设置环境效果及其生效范围。",
    "game_objects": "放置场景物体、灯光和粒子，调整它们的层级与位置。",
    "render_features": "配置渲染效果及其执行顺序。",
    "materials": "为材质选择着色器并调整参数。",
    "shaders": "关联着色器文件，在 HLSL 编辑器中编辑和编译。",
    "cameras": "设置相机位置、观察方向和视野。",
    "render_textures": "定义用于接收渲染结果的纹理。",
    "terrain_layers": "设置地形图层及其材质。",
    "meshes": "管理场景物体使用的网格模型。",
    "textures": "关联材质使用的纹理资源。",
}


def scene_folder(root):
    source = root / "assets" / "scenes"
    legacy = root / "resource" / "scenes"
    return source if source.is_dir() or not legacy.is_dir() else legacy


class QtRenderEnginePage(QWidget):
    open_terrain = Signal()

    def __init__(self, get_cfg, on_log=None, on_gizmos_changed=None, parent=None, *, bridge=None, asset_loader=None):
        super().__init__(parent)
        from war3py_studio.core.render_scene_doc import (
            RenderSceneDocument, ShaderCookService, MmrsReflection, ShaderCookResult,
            parse_mmrs02_file, scan_project_assets, SECTION_KEYS, BUILTIN_SHADERS,
            BUILTIN_PRIMITIVES, BUILTIN_SHADER_PROPERTIES, BUILTIN_HLSL_TEMPLATES,
            BLEND_MODES, CULL_MODES, Z_TESTS, INJECTION_POINTS, FEATURE_MODES,
            VOLUME_SHAPES, LIGHT_TYPES, PARTICLE_SHAPES)
        self.Document = RenderSceneDocument
        self.parse_ref = parse_mmrs02_file
        self.scan = scan_project_assets
        self.sections = [s for s in GROUPS if s in SECTION_KEYS]
        self.builtin = BUILTIN_SHADER_PROPERTIES
        self.shaders = BUILTIN_SHADERS
        self.primitives = BUILTIN_PRIMITIVES
        self.enums = dict(blend=BLEND_MODES, blend_mode=BLEND_MODES, cull=CULL_MODES, cull_mode=CULL_MODES,
                          z_test=Z_TESTS, ztest=Z_TESTS, injection=INJECTION_POINTS, injection_point=INJECTION_POINTS,
                          mode=FEATURE_MODES, shape=VOLUME_SHAPES, type=LIGHT_TYPES, particle_shape=PARTICLE_SHAPES,
                          format=("rgba8", "rgba16f", "r11g11b10f"))
        self.enums["weather_mode"] = WEATHER_MODES
        self.cfg, self.log, self.notify = get_cfg, on_log or (lambda *_: None), on_gizmos_changed
        self.client = self.doc = self.ide = None
        self.bridge = bridge
        self.connected = False
        self._listener = None
        self.selected_section = ""
        self.selection = ("", "")
        self.pending = {}
        self.refs = {}
        self.texture_paths = []
        self.debounce = QTimer(self, singleShot=True, interval=50)
        self.debounce.timeout.connect(self.flush)
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self.poll)
        self.setObjectName("RenderWorkbench")
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6,6,6,6)
        top, bar = panel()
        layout.addWidget(top)
        self.files = combo()
        self.files.activated.connect(self.load_file)
        self.dirty = QLabel()
        self.dirty.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self.new = button("新建场景")
        menu = QMenu(self.new)
        for label, preset in zip(("空场景","暗黑 PBR","二次元 Cel","仙侠水墨"),
                                 ("empty","dark_gothic","anime_cel","xianxia_jade")):
            menu.addAction(label, lambda checked=False,k=preset: self.new_scene(k))
        self.new.setMenu(menu)
        self.back = button("撤销", self.undo)
        self.forward = button("重做", self.redo)
        header = row(QLabel("SCENE"), self.files, self.dirty, self.new, button("保存 (Ctrl+S)", self.save_scene),
                     self.back, self.forward, button("校验", self.validate))
        header.setStretch(1, 1)
        header.insertSpacing(2, 6)
        header.addWidget(button("刷新资产", self.refresh_assets))
        header.addWidget(button("⚡ 烘焙 BC7 贴图", self.bake_textures))
        bar.addLayout(header)
        self.host = QLineEdit("127.0.0.1")
        self.host.setFixedWidth(96)
        self.port = QLineEdit("15679")
        self.port.setValidator(QIntValidator(1,65535,self))
        self.port.setFixedWidth(53)
        self.connect_btn = button("连接魔兽", self.toggle_link)
        self.status = QLabel("● 离线")
        self.auto = QCheckBox("自动热同步 (50ms)")
        self.auto.setChecked(True)
        self.auto.toggled.connect(self.cancel_pending)
        self.stats = QLabel()
        self.stats.setWordWrap(True)
        self.stats.setObjectName("Title")
        live = row(self.host,self.port,self.connect_btn,self.status,self.auto,
                   button("推送全场景", self.push), button("卸载预览",self.unload),self.stats)
        live.setStretch(7,1)
        self.camera_sync = button("📷 相机同步 (Studio ↔ 魔兽)")
        self.camera_sync.setCheckable(True)
        self.camera_sync.toggled.connect(self.sync_camera)
        live.addWidget(self.camera_sync)
        bar.addLayout(live)
        self.show_stats({})
        split = QSplitter()
        split.setChildrenCollapsible(False)
        layout.addWidget(split,1)
        left, tree_layout = panel()
        split.addWidget(left)
        title = QLabel("HIERARCHY    /    场景层级")
        title.setObjectName("Title")
        tree_layout.addWidget(title)
        self.search = QLineEdit(placeholderText="搜索名称或 ID…")
        self.search.textChanged.connect(self.filter)
        tree_layout.addWidget(self.search)
        self.tree = QTreeWidget(headerHidden=True)
        self.tree.setIndentation(13)
        self.tree.currentItemChanged.connect(self.tree_changed)
        tree_layout.addWidget(self.tree,1)
        add = button("+ 添加节点")
        menu = QMenu(add)
        for section in self.sections:
            menu.addAction(GROUPS[section].replace("&", "&&"), lambda checked=False,s=section: self.mutate("add_item",s))
        add.setMenu(menu)
        tree_layout.addLayout(row(add, button("复制",self.duplicate), button("删除",self.delete_selected)))
        tree_layout.addWidget(button("◉  切换显隐", self.toggle_visible))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.context)
        self.tabs = QTabWidget()
        self.tabs.setMinimumWidth(250)
        self.tabs.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
        split.addWidget(self.tabs)
        viewport, view = panel()
        viewport.setAttribute(Qt.WA_StyledBackground, True)
        self.world_3d = StudioWorld3DPreviewHost(
            self.cfg, asset_loader=asset_loader, on_log=lambda msg: self.log("ERROR", msg))
        self._world_ready = False
        self.view_modes = QButtonGroup(self)
        modes = row()
        modes.setSpacing(2)
        for index, title in enumerate(("2D 俯视 Gizmo", "3D 实时场景", "AB 分屏")):
            choice = button(title)
            choice.setCheckable(True)
            self.view_modes.addButton(choice, index)
            modes.addWidget(choice)
        self.view_modes.button(1).setChecked(True)
        self.view_modes.idClicked.connect(self._set_view_mode)
        self.reset_3d = button("重置 3D 视角", self.world_3d.reset_camera)
        modes.addWidget(self.reset_3d)
        view.addLayout(modes)
        self.reset_3d.show()
        self.canvas = SceneGizmoCanvas()
        self.canvas.picked.connect(self.select)
        self.canvas.moved.connect(self.move_node)
        self.view_split = QSplitter(Qt.Horizontal)
        self.view_split.setChildrenCollapsible(False)
        self.view_split.addWidget(self.canvas)
        self.view_split.addWidget(self.world_3d)
        self.view_split.setSizes([500, 500])
        self.canvas.hide()
        self.world_3d.show()
        view.addWidget(self.view_split, 1)
        view.addLayout(row(button("定位选中",lambda:self.canvas.fit(True)),
                           button("适配全部",self.canvas.fit),button("同步到 3D 地形",self.sync)))
        self.tabs.addTab(viewport,"🎯 场景 Gizmo")
        source, code = panel()
        self.json = QPlainTextEdit()
        code.addWidget(self.json,1)
        code.addLayout(row(button("校验",self.check_json),button("格式化",self.format_json),
                           button("应用回文档",self.apply_json)))
        self.tabs.addTab(source,"📄 Scene JSON")
        self._json_tab = source
        self._ground_preview = self._unit_fx_preview = None
        self.sequencer = CinematicSequencerWidget(
            bridge=lambda: self.client if self.connected else None, camera_sampler=self.sample_camera)
        self.tabs.addTab(self.sequencer, "🎬 过场运镜 Sequencer")
        self._effects_tab()
        self.asset_browser = AssetPbrBrowserWidget()
        self.tabs.addTab(self.asset_browser, "资产与 PBR 工坊")
        self.asset_browser.asset_selected.connect(self._asset_selected)
        self.asset_browser.p4_config_pushed.connect(self._push_workshop)
        self.tabs.currentChanged.connect(self.tab_changed)
        right, inspector = panel()
        split.addWidget(right)
        self.heading = QLabel("INSPECTOR")
        self.heading.setObjectName("Title")
        self.heading.setWordWrap(True)
        inspector.addWidget(self.heading)
        self.scroll = QScrollArea(widgetResizable=True)
        inspector.addWidget(self.scroll)
        split.setSizes([260,780,360])
        split.setStretchFactor(1,1)
        self.link_state.connect(self.state_changed, Qt.QueuedConnection)
        self.reload(True)

    def _effects_tab(self):
        from .vfx_workbench_page import VfxWorkbenchToolbar
        scroll = QScrollArea(widgetResizable=True)
        content, layout = panel()
        layout.addWidget(VfxWorkbenchToolbar(lambda: getattr(self.cfg(), "project_dir", self.root)))
        scroll.setWidget(content)
        self.tabs.addTab(scroll, "⚔ 指示器 / 预警 / 单位特效")

        def section(title):
            box = QGroupBox(title)
            layout.addWidget(box)
            form = QFormLayout(box)
            form.setRowWrapPolicy(QFormLayout.WrapLongRows)
            return form

        def number(value, low, high, step=.05, suffix=""):
            spin = self.number(value)
            spin.setRange(low, high)
            spin.setSingleStep(step)
            spin.setSuffix(suffix)
            spin.setMinimumWidth(108)
            return spin

        theme = section("地面叠加主题 · Ground Overlay Theme")
        self._theme_fields = dict(indicator_style=combo(INDICATOR_STYLES),
                                  telegraph_style=combo(TELEGRAPH_STYLES),
                                  indicator_opacity=number(.9, 0, 1),
                                  telegraph_opacity=number(.95, 0, 1),
                                  ring_glow_scale=number(1, 0, 4))
        for key, widget in self._theme_fields.items():
            theme.addRow(key.replace("_", " ").title(), widget)
            signal = widget.currentTextChanged if isinstance(widget, QComboBox) else widget.valueChanged
            signal.connect(lambda value, k=key: self._edit_theme(k, value))
        theme.addRow(button("应用主题到实机", lambda: self.send("ground_theme_update", self.doc.get_ground_theme())))

        ground = section("技能指示器与 Boss 预警测试台 · 10 形态 + 多角度扇形")
        self._mode = combo(("indicator", "telegraph"))
        self._shape = combo(INDICATOR_SHAPES)
        ground.addRow("模式 / 形态", row(self._mode, self._shape))
        self._angle = QSpinBox(minimum=10, maximum=360, value=90, suffix="°")
        slider = QSlider(Qt.Horizontal)
        slider.setRange(10, 360)
        slider.setValue(self._angle.value())
        slider.valueChanged.connect(self._angle.setValue)
        self._angle.valueChanged.connect(slider.setValue)
        ground.addRow("扇形张角", row(slider, self._angle))
        self._radius = number(512, 16, 4096, 16)
        self._width = number(128, 16, 2048, 16)
        self._direction = number(0, 0, 360, 5, "°")
        self._charge = number(100, 0, 100, 1, "%")
        self._center = [number(v, -1e9, 1e9, 16) for v in (0, -9344)]
        ground.addRow("半径 / 宽度", row(self._radius, self._width))
        ground.addRow("方向 / 蓄力", row(self._direction, self._charge))
        ground.addRow("中心 X / Y", row(*self._center))
        self._ground_color = self._color_button([1., .38, .08, .9], self._preview_ground)
        self._sync_ground = QCheckBox("3D 视口同步预览")
        ground.addRow(self._ground_color, self._sync_ground)
        ground.addRow(row(button("▶ 实机推送预览", self._push_ground),
                          button("✕ 清除预览", self.clear_ground_preview)))
        self._mode.currentTextChanged.connect(self._change_mode)
        self._shape.currentTextChanged.connect(self._preview_ground)
        self._sync_ground.toggled.connect(self._preview_ground)
        for spin in (self._angle, self._radius, self._width, self._direction, self._charge, *self._center):
            spin.valueChanged.connect(self._preview_ground)

        unit = section("单位 6 态 PBR 材质特效调试器")
        self._effect = combo(UNIT_SHADER_FX_MODES)
        self._target = combo(("hero", "selected"))
        self._intensity = number(1, 0, 2)
        self._duration = number(1, .2, 15, .1, " s")
        self._dissolve = number(0, 0, 1)
        self._fx_color = self._color_button([1., .85, .5, 1.], self._preview_fx)
        unit.addRow("特效 / 目标", row(self._effect, self._target))
        unit.addRow("强度 / 持续时间", row(self._intensity, self._duration))
        unit.addRow("溶解进度", self._dissolve)
        unit.addRow("特效色", self._fx_color)
        unit.addRow(row(button("▶ 实机触发单位特效", lambda: self.send("unit_shader_fx", self._fx_values())),
                        button("✕ 清除特效", self.clear_unit_fx_preview)))
        unit.addRow("P5 · 沿用指示器中心", row(
            button("飘字测试", self._test_floating_text),
            button("冲击波扭曲", lambda: self.send("spawn_distortion_wave", *self._test_position())),
            button("清除 P5 战斗表现", self._clear_p5)))
        for widget in (self._effect, self._target):
            widget.currentTextChanged.connect(self._preview_fx)
        for spin in (self._intensity, self._duration, self._dissolve):
            spin.valueChanged.connect(self._preview_fx)
        layout.addStretch()

    def _color_button(self, initial, update):
        picker = button("RGBA")

        def paint(color):
            picker.setProperty("rgba", list(color.getRgbF()))
            picker.setText("RGBA  " + color.name(QColor.HexArgb))
            picker.setStyleSheet(f"border-left: 22px solid {color.name()};")

        def choose():
            color = QColorDialog.getColor(QColor.fromRgbF(*picker.property("rgba")), self,
                                          "RGBA", QColorDialog.ShowAlphaChannel)
            if color.isValid():
                paint(color)
                update()

        paint(QColor.fromRgbF(*initial))
        picker.clicked.connect(choose)
        return picker

    def _edit_theme(self, key, value):
        self.doc.set_ground_theme({key: value})
        self._sync_theme()
        self.changed()

    def _sync_theme(self):
        theme = self.doc.get_ground_theme()
        for key, widget in self._theme_fields.items():
            with QSignalBlocker(widget):
                if isinstance(widget, QComboBox):
                    widget.setCurrentText(theme[key])
                else:
                    widget.setValue(theme[key])
        if self._ground_preview:
            self._ground_preview["style"] = theme[self._ground_preview["mode"] + "_style"]

    def _change_mode(self, mode):
        previous = self._shape.currentText()
        with QSignalBlocker(self._shape):
            self._shape.clear()
            self._shape.addItems(INDICATOR_SHAPES if mode == "indicator" else TELEGRAPH_SHAPES)
            self._shape.setCurrentText(previous)
        self._preview_ground()

    def _ground_values(self):
        mode = self._mode.currentText()
        return dict(enabled=True, mode=mode, shape=self._shape.currentText(),
                    center=[s.value() for s in self._center], dir_deg=self._direction.value(),
                    radius=self._radius.value(), width=self._width.value(), angle_deg=self._angle.value(),
                    progress=self._charge.value() / 100, color=self._ground_color.property("rgba"),
                    style=self.doc.get_ground_theme()[mode + "_style"])

    def _preview_ground(self):
        if self._sync_ground.isChecked():
            self.set_ground_preview(push=False)
        elif self._ground_preview:
            self.clear_ground_preview(push=False)

    def _push_ground(self):
        self.send("indicator_preview", self._ground_values())

    def set_ground_preview(self, preview=None, *, push=True, **fields):
        values = self._ground_values()
        changes = {**({} if preview is None else preview), **fields}
        if changes.get("mode", values["mode"]) != values["mode"]:
            values.update(shape="ring", style=self.doc.get_ground_theme().get(str(changes["mode"]) + "_style"))
        clean = clean_indicator_preview({**values, **changes})
        self._ground_preview = clean if clean["enabled"] else None
        with QSignalBlocker(self._sync_ground):
            self._sync_ground.setChecked(clean["enabled"])
        self.changed()
        if push and self.connected:
            self.send("indicator_preview", clean)

    def clear_ground_preview(self, *, push=True):
        self.set_ground_preview(self._ground_preview, enabled=False, push=push)

    def _fx_values(self):
        return dict(effect=self._effect.currentText(), target=self._target.currentText(),
                    intensity=self._intensity.value(), duration=self._duration.value(),
                    dissolve_progress=self._dissolve.value(), color=self._fx_color.property("rgba"))

    def _preview_fx(self):
        self.set_unit_fx_preview(push=False)

    def set_unit_fx_preview(self, fx=None, *, push=True, **fields):
        clean = clean_unit_fx({**self._fx_values(), **({} if fx is None else fx), **fields})
        if clean["intensity"] > 2 or not .2 <= clean["duration"] <= 15:
            raise ValueError("Unit preview outside inspector range")
        self._unit_fx_preview = clean if clean["effect"] != "none" else None
        self.changed()
        if push and self.connected:
            self.send("unit_shader_fx", clean)

    def clear_unit_fx_preview(self):
        target = (self._unit_fx_preview or self._fx_values())["target"]
        with QSignalBlocker(self._effect):
            self._effect.setCurrentText("none")
        self.set_unit_fx_preview(effect="none", target=target)

    def warn(self, message):
        self.log("ERROR", str(message))
        QMessageBox.warning(self, "Render Engine", str(message))

    def bake_textures(self):
        from .workbench_page import show_bc_bake
        show_bc_bake(self, getattr(self.cfg(), "project_dir", self.root))

    def sample_camera(self):
        keys = ("eye", "target", "up", "fov_y_deg")
        for source in (self.world_3d, getattr(self.world_3d, "gl_view", None)):
            if source is None:
                continue
            for name in ("camera_state", "get_camera_state", "camera_snapshot", "camera", None):
                camera = getattr(source, name, None) if name else source
                if callable(camera):
                    camera = camera()
                if camera is None:
                    continue
                values = {}
                for key in keys:
                    v = camera.get(key) if isinstance(camera, dict) else getattr(camera, key, None)
                    if callable(v):
                        v = v()
                    if v is None:
                        continue
                    if hasattr(v, "toList"):
                        v = v.toList()
                    elif hasattr(v, "tolist"):
                        v = v.tolist()
                    elif all(callable(getattr(v, axis, None)) for axis in "xyz"):
                        v = [v.x(), v.y(), v.z()]
                    values[key] = v
                if {"eye", "target"} <= values.keys():
                    data = frame(values)
                    if math.dist(data["eye"], data["target"]) < 1e-8 or not any(data["up"]):
                        raise ValueError("相机方向无效")
                    return {k: data[k] for k in keys}
        raise ValueError("3D 视口未提供相机数据")

    def sync_camera(self, active):
        try:
            if not self.connected:
                if active:
                    raise ValueError("请先连接魔兽")
                return
            params = self.sample_camera() if active else {}
            if not self.client.send_camera_sync(active=active, **params):
                raise RuntimeError("相机同步失败")
        except Exception as exc:
            if active and self.connected:
                try:
                    self.client.send_camera_sync(active=False)
                except Exception as error:
                    self.log("ERROR", str(error))
            with QSignalBlocker(self.camera_sync):
                self.camera_sync.setChecked(False)
            self.status.setText(str(exc))

    def reload(self, force=False):
        cfg = self.cfg()
        root = Path(cfg.project_path or ".").resolve()
        if self.doc and not force and root == self.root:
            self.refresh_files()
            return
        if self.doc and not self.confirm_leave():
            return
        self.shutdown()
        self.root = root
        if self.sequencer.project_dir != root:
            self.sequencer.project_dir = root
            self.sequencer.reset(CinematicDocument())
        self.texture_paths.clear()
        if self.ide:
            self.tabs.removeTab(1)
            self.ide.deleteLater()
        self.ide = ShaderMaterialEditorWidget(cfg.tools_path, root)
        self.asset_browser.set_project_dir(root if cfg.project_path else None,
                                           lazy=self.tabs.currentWidget() is not self.asset_browser)
        self.ide.pbr_pushed.connect(self._push_workshop)
        self.ide.bc7_requested.connect(self._bake_assets)
        self.ide.sig_log.connect(self.log)
        self.ide.sig_shader_cooked.connect(self.cooked)
        self.tabs.insertTab(1,self.ide,"⚡ HLSL IDE && AOT")
        self.doc = self.Document.from_preset("empty")
        self.saved_json = self.doc.to_json_str()
        self.refresh_files()
        names = [self.files.itemText(i).casefold() for i in range(self.files.count())]
        if "default.scene.json" in names:
            index = names.index("default.scene.json")
        else:
            index = next((i for i, name in enumerate(names)
                          if "sanctuary" in name or "live_default" in name), -1)
        if index >= 0:
            self.load_file(index, initial=True)
        else:
            self.reset_doc(self.doc)
        if self._matches_bridge():
            self._attach_shared()

        if self.view_modes.checkedId() != 0:
            self._load_world()

    def _set_view_mode(self, mode):
        self.canvas.setVisible(mode != 1)
        self.world_3d.setVisible(mode != 0)
        self.reset_3d.setVisible(mode != 0)
        if mode != 0:
            self._load_world()

    def _load_world(self):
        self._world_ready = self.world_3d.ensure_loaded()
        if self._world_ready:
            self._apply_world(self.get_gizmo_snapshot())

    def _apply_world(self, snapshot):
        doc = self.doc
        name = snapshot["scene_name"]
        if not doc.file_path and not snapshot.get("volumes"):
            name = ""
            snapshot = dict(snapshot, scene_name="")
            if doc.data.get("name"):
                doc = copy(doc)
                doc.data = dict(doc.data, name="")
        self.world_3d.apply_scene(doc, snapshot, scene_name=name)

    def refresh_assets(self):
        self.refresh_files()
        try:
            assets = self.scan(getattr(self.cfg(), "map_lni_dir", None), self.root)
            self.texture_paths = [str(path) for path in assets.get("textures", ())]
            self.inspect_item()
        except Exception as exc:
            self.warn(exc)

    def refresh_files(self):
        self.folder = scene_folder(self.root)
        self.files.clear()
        paths = {p.resolve() for folder in asset_directories("scenes", self.root)
                 for p in folder.glob("*.scene.json") if p.is_file()}
        active = Path(self.doc.file_path).resolve() if self.doc and self.doc.file_path else None
        if active:
            paths.add(active)
        for path in sorted(paths):
            self.files.addItem(path.name, str(path))
            self.files.setItemData(self.files.count()-1, str(path), Qt.ToolTipRole)
        self.files.setCurrentIndex(self.files.findData(str(active)) if active else -1)
        self.files.setPlaceholderText("未保存场景")

    def confirm_leave(self):
        if self.ide and not self.ide.confirm_leave():
            return False
        return self.confirm_scene()

    def is_dirty(self):
        return self.doc is not None and self.doc.to_json_str() != self.saved_json

    def confirm_scene(self):
        if self.ide.thread_job:
            self.warn("等待当前编译完成后再切换场景")
            return False
        if self.json.document().isModified():
            if QMessageBox.question(self,"Scene JSON","放弃未应用的 JSON 修改？") != QMessageBox.Yes:
                return False
        if not self.doc or not self.is_dirty():
            return True
        choice = QMessageBox.question(self,"场景","保存修改？",QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel)
        return choice == QMessageBox.Discard or (choice == QMessageBox.Save and self.save_scene())

    def load_file(self, index, initial=False):
        path = self.files.itemData(index)
        if not path:
            return
        if not initial and not self.confirm_scene():
            self.refresh_files()
            return
        try:
            doc = self.Document.from_file(Path(path))
        except Exception as exc:
            self.warn(exc)
            self.refresh_files()
            if not initial:
                return
            doc = self.doc
        self.reset_doc(doc)

    def new_scene(self, key):
        if self.confirm_scene():
            self.reset_doc(self.Document.from_preset(key))

    def load_scene_file(self, path):
        self.reset_doc(self.Document.from_file(path))
        return True

    def select_item(self, section, key):
        self.select(section, key)

    def reset_doc(self, doc):
        self._ground_preview = self._unit_fx_preview = None
        with QSignalBlocker(self._sync_ground), QSignalBlocker(self._effect):
            self._sync_ground.setChecked(False)
            self._effect.setCurrentText("none")
        self.cancel_pending()
        self.doc = doc
        self.saved_json = doc.to_json_str() if doc.file_path else self.Document.from_preset('empty').to_json_str()
        self.refs.clear()
        self.selection = ("","")
        self.selected_section = ""
        self.json.setPlainText(doc.to_json_str())
        self.refresh_files()
        self.refresh()
        self.canvas.fit()

    def save_scene(self):
        if self.doc is None:
            return False
        path = self.doc.file_path
        if not path:
            path = QFileDialog.getSaveFileName(self,"保存场景",str(self.folder/"New.scene.json"),
                                               "Scene (*.scene.json)")[0]
            if not path:
                return False
            if not path.endswith(".scene.json"):
                path += ".scene.json"
        try:
            Path(path).parent.mkdir(parents=True,exist_ok=True)
            self.doc.save(Path(path))
            self.saved_json = self.doc.to_json_str()
            self.refresh_files()
            self.changed()
            return True
        except Exception as exc:
            self.warn(exc)
            return False

    def validate(self, doc=None):
        problems = (doc or self.doc).validate()
        QMessageBox.information(self,"场景校验","\n".join(problems) or "校验通过")

    def _bake_assets(self):
        self.tabs.setCurrentWidget(self.asset_browser)
        self.asset_browser.bake()

    def _asset_selected(self, asset):
        section = {".glb": "meshes", ".mmrs": "shaders"}.get(asset["extension"])
        if asset["category"] == "贴图":
            section = "textures"
        if section:
            for item in self.doc.list_items(section):
                path = item.get("glb" if section == "meshes" else "path")
                if path and self.root / str(path) == Path(asset["path"]):
                    self.select(section, item["id"])
                    break

    def _test_position(self):
        return self._center[0].value(), self._center[1].value(), 80.

    def _test_floating_text(self):
        x, y, z = self._test_position()
        self.send("spawn_floating_texts", [dict(text="-128", x=x, y=y, z=z)])

    def _clear_p5(self):
        for operation in ("clear_floating_texts", "clear_distortions", "clear_unit_visual_fx"):
            self.send(operation)

    def _push_workshop(self, values):
        section, key = self.selection
        item = self.current()
        config = clean_volume_profile({k: v for k, v in values.items() if k in P4_FIELDS or k in P5_FIELDS})
        if item and section == "volumes" and config:
            self.edit(("profile",), {**item.get("profile", {}), **config})
            self.inspect_item()
        elif item and section == "materials":
            floats = dict(item.get("floats", {}))
            for name in PBR:
                if name in values:
                    floats[name] = values[name]
            self.edit(("floats",), floats)
            self.inspect_item()
            if self.connected:
                self.send("material_update", key, floats=floats)
        elif not config:
            self.status.setText("请先选择材质")
            return
        if self.connected and config:
            for op, keys in (("set_p4_config", P4_FIELDS), ("set_p5_config", P5_FIELDS)):
                fields = {k: bool(config[k]) if k in VOLUME_SWITCHES else config[k]
                          for k in keys if k in config}
                if fields:
                    if hasattr(self.client, "send_re_" + op):
                        self.send(op, **fields)
                    else:
                        self.send("exec_json", {"op": op, **fields})
        elif not self.connected:
            self.status.setText("实机未连接")

    def tab_changed(self, index):
        if self.tabs.widget(index) is self._json_tab and self.doc and not self.json.document().isModified():
            self.json.setPlainText(self.doc.to_json_str())

    def parsed(self):
        doc = self.Document.from_preset("empty")
        try:
            ok, error = doc.load_json_str(self.json.toPlainText())
            if not ok:
                raise ValueError(error)
            json.dumps(doc.data, allow_nan=False)
            for section in self.sections:
                ids = [item["id"] for item in doc.list_items(section)]
                if any(not isinstance(i,str) or not i for i in ids) or len(set(ids)) != len(ids):
                    raise ValueError(f"{section} 含空 ID 或重复 ID")
            doc.build_gizmo_snapshot()
        except Exception as exc:
            self.warn(exc)
            return None
        return doc

    def check_json(self):
        doc = self.parsed()
        if doc:
            self.validate(doc)

    def format_json(self):
        doc = self.parsed()
        if doc:
            self.json.setPlainText(doc.to_json_str())
            self.json.document().setModified(True)

    def apply_json(self):
        doc = self.parsed()
        if doc:
            problems = doc.validate()
            if problems and QMessageBox.question(self, "校验提示", "\n".join(problems)+"\n仍要应用？") != QMessageBox.Yes:
                return
            self.doc.push_undo()
            self.doc.data = doc.data
            self.json.setPlainText(self.doc.to_json_str())
            self.refresh(True)

    def get_gizmo_snapshot(self):
        snap = deepcopy(self.doc.build_gizmo_snapshot(*self.selection))
        snap["game_objects"] = list(snap.get("game_objects",snap.get("objects",[])))
        object_ids = {o.get("id") for o in snap["game_objects"]}
        for light in snap.get("lights", ()):
            if light.get("id") not in object_ids:
                snap["game_objects"].append({k:light[k] for k in ("id","pos","position","active") if k in light})
        for group in ("volumes","game_objects","lights"):
            for item in snap.get(group,()):
                section = "game_objects" if group == "lights" else group
                key = item.get("object_id",item.get("id"))
                obj = self.doc.find_item(section,key) or {}
                item["selected"] = (section,key) == self.selection
                item["name"] = obj.get("name") or key
                if group == "volumes":
                    bounds = obj.get("bounds",{})
                    item["blend_distance"] = bounds.get("blend_distance",obj.get("blend_distance",0))
                    size = item.get("size", [512]*3)
                    if isinstance(size,list) and all(isinstance(v,(float,int)) for v in size):
                        item["half_extents"] = bounds.get("half_extents",[v*.5 for v in size])
                if group == "lights":
                    item["active"] = obj.get("active",True)
        snap["ground_preview"] = deepcopy(self._ground_preview)
        snap["unit_fx_preview"] = deepcopy(self._unit_fx_preview)
        if self.doc.file_path:
            snap["scene_name"] = Path(self.doc.file_path).name.removesuffix(".scene.json")
        elif snap.get("volumes"):
            snap["scene_name"] = str(self.doc.data.get("name") or "渲染引擎 · 未保存")
        else:
            snap.pop("name", None)
            snap["scene_name"] = ""
        return snap

    def sync(self):
        self.changed()
        self.open_terrain.emit()

    def changed(self):
        if self.is_dirty():
            label, state = "● 有未保存修改", "dirty"
        elif self.doc.file_path:
            label, state = "✓ 已保存", "saved"
        else:
            label, state = "未保存新场景", "new"
        if self.dirty.text() != label:
            self.dirty.setText(label)
            set_save_state(self.dirty, state)
        self.back.setEnabled(self.doc.can_undo())
        self.forward.setEnabled(self.doc.can_redo())
        snapshot = self.get_gizmo_snapshot()
        self.canvas.set_state(snapshot)
        if self._world_ready:
            self._apply_world(snapshot)
        if self.notify:
            self.notify(snapshot)
        self.tab_changed(self.tabs.currentIndex())

    def current(self):
        return self.doc.find_item(*self.selection) if self.selection[0] else None

    def refresh(self, push=False):
        self._sync_theme()
        with QSignalBlocker(self.tree):
            self.tree.clear()
            self.nodes = {}
            self.section_nodes = {}
            for section in self.sections:
                items = self.doc.list_items(section)
                root = QTreeWidgetItem(self.tree, [f"{GROUPS[section]} ({len(items)})"])
                root.setData(0, Qt.UserRole, (section, ""))
                self.section_nodes[section] = root
                root.setExpanded(True)
                parents = {}
                for item in items:
                    key = item.get("id", "")
                    if not key:
                        continue
                    node = QTreeWidgetItem(root,[self.node_label(item)])
                    node.setData(0,Qt.UserRole,(section,key))
                    node.setToolTip(0,key)
                    self.nodes[section,key] = node
                    if section == "game_objects":
                        parents[key] = item.get("parent","")
                for key, parent in parents.items():
                    if not parent or parent not in parents or self.cycle(key,parent,parents):
                        continue
                    node = self.nodes[section,key]
                    root.removeChild(node)
                    target = self.nodes[section,parent]
                    target.addChild(node)
                    target.setExpanded(True)
        self.filter()
        target = self.ide.target
        old = target.currentText()
        target.clear()
        target.addItems(self.ids("shaders"))
        target.setCurrentText(old)
        self.select(*(self.selection if self.selection in self.nodes else (self.selected_section, "")))
        if push:
            self.queue("all")

    @staticmethod
    def cycle(key,parent,parents):
        visited = {key}
        while parent:
            if parent in visited:
                return True
            visited.add(parent)
            parent = parents.get(parent)
        return False

    @staticmethod
    def node_label(item):
        enabled = item.get("active",item.get("enabled",True))
        return ("●  " if enabled else "○  ")+(item.get("name") or item["id"])

    def filter(self):
        query = self.search.text().strip().casefold()
        for key,node in self.nodes.items():
            node.setHidden(query not in (node.text(0)+key[1]).casefold())
        if query:
            for node in self.nodes.values():
                if not node.isHidden():
                    parent = node.parent()
                    while parent:
                        parent.setHidden(False)
                        parent.setExpanded(True)
                        parent = parent.parent()

    def tree_changed(self, node, previous):
        self.select(*((node.data(0,Qt.UserRole) if node else None) or ("","")))

    def select(self, section, key):
        self.selected_section = section if not key and section in self.section_nodes else ""
        self.selection = (section, key) if key else ("", "")
        node = self.nodes.get(self.selection) if key else self.section_nodes.get(section)
        if node is not None:
            with QSignalBlocker(self.tree):
                if node.isHidden():
                    self.search.clear()
                self.tree.setCurrentItem(node)
                self.tree.scrollToItem(node)
        if section == "shaders" and key:
            self.ide.target.setCurrentText(key)
        self.inspect_item()
        self.changed()

    def context(self,point):
        menu = QMenu(self)
        menu.addAction("复制",self.duplicate)
        menu.addAction("显隐",self.toggle_visible)
        menu.addAction("删除",self.delete_selected)
        menu.exec(self.tree.viewport().mapToGlobal(point))

    def mutate(self, method, *args):
        try:
            result = getattr(self.doc,method)(*args)
            if result and method in ("duplicate_item","add_item"):
                self.selection = args[0],field(result,"id",result)
            self.refresh(True)
        except Exception as exc:
            self.warn(exc)

    def duplicate(self):
        if self.current():
            self.mutate("duplicate_item",*self.selection)

    def delete_selected(self):
        if self.current() and not isinstance(QApplication.focusWidget(),(QLineEdit,QPlainTextEdit)):
            self.mutate("delete_item",*self.selection)

    def undo(self):
        editor = QApplication.focusWidget()
        if editor in (self.json,self.ide.editor) and editor.document().isUndoAvailable():
            editor.undo()
        elif self.doc.can_undo():
            self.mutate("undo")

    def redo(self):
        editor = QApplication.focusWidget()
        if editor in (self.json,self.ide.editor) and editor.document().isRedoAvailable():
            editor.redo()
        elif self.doc.can_redo():
            self.mutate("redo")

    def toggle_visible(self):
        item = self.current()
        if item:
            key = "active" if self.selection[0]=="game_objects" else "enabled"
            self.edit((key,),not item.get(key,True))
            self.inspect_item()

    def move_node(self,section,key,x,y,first):
        if self.selection != (section,key) or not self.current():
            return
        path = ("bounds","center") if section=="volumes" else ("transform","pos")
        pos = list(self.current().get(path[0],{}).get(path[1],[0,0,0]))
        pos[:2] = [round(x,3),round(y,3)]
        self.edit(path,pos,first)
        for spin,value in zip(self.vectors.get(path,()),pos):
            with QSignalBlocker(spin):
                spin.setValue(value)

    def edit(self,path,value,record=True):
        try:
            json.dumps(value, allow_nan=False)
        except (ValueError, TypeError, RecursionError):
            return
        item = self.current()
        if not item:
            return
        existing = item
        for key in path:
            if not isinstance(existing,dict) or key not in existing:
                break
            existing = existing[key]
        else:
            if existing == value:
                return
        patch = {}
        target = patch
        for key in path[:-1]:
            target[key] = deepcopy(item.get(key) or {})
            target = item = target[key]
        target[path[-1]] = value
        if path[0] in ("light","particle","trail","mesh_renderer","animator") and path[0] not in self.current():
            patch[path[0]] = {**deepcopy(getattr(self, "defaults", {}).get(path[0], {})), "enabled":True, **patch[path[0]]}
            QTimer.singleShot(0,self.inspect_item)
        self.doc.update_item(*self.selection,patch,record_undo=record)
        if self.selection[0] == "volumes" and path[0] == "profile":
            ab = getattr(self, "asset_browser", None)
            if ab is not None:
                ab.params.load_values(ENVIRONMENT, self.current()["profile"])
        elif self.selection[0] == "materials" and path[0] == "floats":
            sync_fn = getattr(self, "_sync_material", None)
            if sync_fn is not None:
                sync_fn(self.current())
        self.nodes[self.selection].setText(0,self.node_label(self.current()))
        self.changed()
        self.queue(path[0])
        if path == ("shader",):
            QTimer.singleShot(0,self.inspect_item)

    def ids(self,section):
        return [i["id"] for i in self.doc.list_items(section)]

    def cooked(self,key,path,blob,ref):
        if not key or not self.doc.find_item("shaders",key):
            self.log("WARN","未绑定 Shader ID，已生成 "+path)
            return
        file = Path(path).resolve()
        asset = file.relative_to(self.root).as_posix() if file.is_relative_to(self.root) else str(file)
        self.doc.update_item("shaders",key,{"path":asset})
        self.refs[asset] = ref
        self.inspect_item()
        self.changed()
        if self.connected:
            self.send("shader_hot_reload",key,mmrs_path=asset,mmrs_b64=base64.b64encode(blob).decode("ascii"))

    link_state = Signal(object,bool)

    def _matches_bridge(self):
        return (self.bridge is not None and self.host.text().strip() == self.bridge.host
                and self.port.hasAcceptableInput() and int(self.port.text()) == int(self.bridge.port))

    def _attach_shared(self):
        client = self.client = self.bridge
        self._listener = lambda ok: self.link_state.emit(client, ok)
        client.add_state_listener(self._listener)
        self.state_changed(client, client.connected)

    def toggle_link(self):
        if self.client is not None and (self.client is not self.bridge or self.connected):
            self.disconnect_link()
            return
        if not self.port.hasAcceptableInput():
            self.warn("端口范围 1–65535")
            return
        if self._matches_bridge():
            if self.client is None:
                self._attach_shared()
            if self.connected:
                return
            client = self.client
        else:
            if self.client is not None:
                self.disconnect_link()
            client = self.client = StudioBridgeClient(self.host.text().strip(),int(self.port.text()))
            self._listener = lambda ok: self.link_state.emit(client, ok)
            client.add_state_listener(self._listener)
        self.status.setText("● 连接中")
        self.connect_btn.setText("断开")
        client.connect_async(on_fail=lambda _:self.link_state.emit(client,False))

    def state_changed(self,client,ok):
        if client is not self.client:
            return
        if client is self.bridge and not ok:
            self.connected = False
            self.camera_sync.setChecked(False)
            self.sequencer.loaded = None
            self.timer.stop()
            self.cancel_pending()
            self.status.setText("● 离线")
            self.connect_btn.setText("连接魔兽")
            self.show_stats({})
            return
        if not ok:
            self.disconnect_link()
            self.log("WARN","Live Link 已断开或连接失败")
            return
        self.connected = True
        self.connect_btn.setText("断开")
        self.status.setText("🟢 在线")
        client.request_re_snapshot()
        self.timer.start()
        self.poll()

    def disconnect_link(self):
        self.camera_sync.setChecked(False)
        self.sequencer.loaded = None
        self.timer.stop()
        self.cancel_pending()
        self.connected = False
        client,self.client = self.client,None
        if client is not None and self._listener is not None:
            client.remove_state_listener(self._listener)
            self._listener = None
        if client is not None and client is not self.bridge:
            client.close()
        self.status.setText("● 离线")
        self.connect_btn.setText("连接魔兽")
        self.show_stats({})

    def poll(self):
        if self.connected:
            try:
                self.client.request_re_stats()
                if self.camera_sync.isChecked():
                    self.sync_camera(True)
                self.show_stats(self.client.get_re_stats() or {})
            except Exception as exc:
                self.log("ERROR",str(exc))
                self.disconnect_link()

    def show_stats(self,stats):
        flat = {}
        if isinstance(stats, dict):
            flat.update(stats)
            dx11 = stats.get("dx11")
            if isinstance(dx11, dict):
                flat.update(dx11)
        normalized = {str(k).lower().replace("_",""):v for k,v in flat.items()}
        fps = normalized.get("livefps", normalized.get("fps", "—"))
        ren = normalized.get("rendermsavg", normalized.get("renderms", "—"))
        draws = normalized.get("draws", normalized.get("drawcalls"))
        if draws is None and any(k in normalized for k in ("scenedraws", "unitdraws", "doodaddraws")):
            draws = int(normalized.get("scenedraws", 0) or 0) + int(normalized.get("unitdraws", 0) or 0) + int(normalized.get("doodaddraws", 0) or 0)
        if draws is None:
            draws = "—"
        inst = normalized.get("instancedbatches", normalized.get("instanced", normalized.get("instanceddraws", "—")))
        vram = normalized.get("vrammb")
        if vram is None and "worldvrambytes" in normalized:
            vram = round(float(normalized["worldvrambytes"]) / (1024.0 * 1024.0), 1)
        if vram is None:
            vram = "—"
        d3dc = normalized.get("shadercompiles", normalized.get("d3dcompile", normalized.get("d3dcompilecount", "—")))
        pw = normalized.get("prewarmdone", normalized.get("prewarm", normalized.get("prewarmstatus", "—")))
        parts = []
        for label, value in (("FPS", fps), ("Render ms", ren), ("Draws", draws),
                             ("Instanced", inst), ("VRAM MB", vram),
                             ("D3DCompile", d3dc), ("Prewarm", pw)):
            if isinstance(value, float):
                value = round(value, 2)
            parts.append(f"{label}={value}")
        self.stats.setText("   ".join(parts))

    def send(self,operation,*args,**kwargs):
        if not self.connected:
            self.status.setText("● 请先连接")
            return
        try:
            if not getattr(self.client,"send_re_"+operation)(*args,**kwargs):
                raise RuntimeError(operation+" 发送失败")
        except Exception as exc:
            self.log("ERROR",str(exc))
            self.status.setText("● 发送失败")

    def cancel_pending(self):
        self.pending.clear()
        self.debounce.stop()

    def push(self):
        self.cancel_pending()
        self.send("scene_apply",self.doc.export_data(),base_dir=str(self.root))

    def unload(self):
        self.cancel_pending()
        self.send("scene_unload")

    def queue(self,key):
        if self.connected and self.auto.isChecked():
            self.pending.setdefault(self.selection,set()).add(key)
            if self.canvas.drag is None or not self.debounce.isActive():
                self.debounce.start()

    def flush(self):
        pending,self.pending = self.pending,{}
        simple = {
            "materials":("material",{"floats","colors","vec4s","state"}),
            "render_features":("feature",{"enabled","priority"}),
        }
        vol_bound_keys = {"bounds","global","shape","center","half_extents","radius","blend_distance","priority"}
        for (section,key),keys in pending.items():
            if "all" in keys:
                return self.push()
            item = self.doc.find_item(section,key)
            if not item:
                return self.push()
            if section == "volumes" and keys <= (vol_bound_keys | {"profile","weight","enabled"}):
                kw = {}
                if keys & vol_bound_keys:
                    b = dict(item.get("bounds", {})) if isinstance(item.get("bounds"), dict) else {}
                    for bk in ("global","shape","center","half_extents","radius","blend_distance","priority"):
                        if bk in item:
                            b[bk] = item[bk]
                    kw["bounds"] = b
                if "profile" in keys and isinstance(item.get("profile"), dict):
                    kw["profile"] = clean_volume_profile(item["profile"])
                if "weight" in keys:
                    kw["weight"] = item["weight"]
                if "enabled" in keys:
                    kw["enabled"] = item["enabled"]
                self.send("volume_update", key, **kw)
            elif section in simple and keys <= simple[section][1]:
                self.send(simple[section][0]+"_update",key,**{k:item[k] for k in keys})
            elif section=="terrain_layers":
                self.send("terrain_layer_update",item["index"],item)
            elif section=="game_objects" and keys <= {"active","transform","light","particle","trail"}:
                if keys & {"transform","active"}:
                    trans = item.get("transform",{})
                    self.send("transform_update",key,active=item.get("active",True),
                              **{k:trans[k] for k in ("pos","rot_euler_deg","scale") if k in trans})
                if "light" in keys:
                    self.send("light_update",key,item["light"])
                if keys & {"particle","trail"}:
                    self.send("vfx_update",key,particle=item.get("particle"),trail=item.get("trail"))
            else:
                return self.push()

    def shutdown(self):
        self._world_ready = False
        self.world_3d.shutdown()
        self.disconnect_link()
        if self.ide:
            self.ide.shutdown()

    def closeEvent(self,event):
        self.shutdown()
        super().closeEvent(event)

    def group(self,title,expanded=True):
        toggle = QToolButton(text=title,checkable=True,checked=expanded)
        toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toggle.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        self.fields.addWidget(toggle)
        area = QWidget()
        form = QFormLayout(area)
        form.setContentsMargins(3,5,3,8)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.fields.addWidget(area)

        def expand(show):
            toggle.setArrowType(Qt.DownArrow if show else Qt.RightArrow)
            area.setVisible(show)
        toggle.toggled.connect(expand)
        expand(expanded)
        return form

    def inspect_item(self):
        container = QWidget()
        container.setObjectName("InspectorContent")
        container.setAttribute(Qt.WA_StyledBackground, True)
        self.fields = QVBoxLayout(container)
        self.fields.setContentsMargins(4,4,4,4)
        self.vectors = {}
        old = self.scroll.takeWidget()
        if old:
            old.deleteLater()
        self.scroll.setWidget(container)
        section,key = self.selection
        item = self.current()
        self.heading.setText("INSPECTOR   /   "+(key or "选择场景节点"))
        if not item:
            group = self.selected_section
            if group:
                name = GROUPS[group].split(maxsplit=1)[1]
                self.heading.setText("INSPECTOR   /   " + name)
                message = f"{SECTION_HELP[group]}\n\n当前节点数量：{len(self.doc.list_items(group))}"
            elif self.nodes:
                message = "在左侧选择节点查看和编辑属性，或选择分组添加节点。"
            else:
                message = "当前场景为空。可从顶部切换预设场景，或点击左侧「+ 添加节点」开始创建。"
            guide = QLabel(message)
            guide.setWordWrap(True)
            guide.setMargin(8)
            self.fields.addWidget(guide)
            if group:
                add = button(f"＋ 添加 {name.replace('&', '&&')} 节点", lambda: self.mutate("add_item", group))
                add.setObjectName("AddNode")
                self.fields.addWidget(add)
            self.fields.addStretch()
            return
        white = [1.,1.,1.,1.]
        zero = [0.,0.,0.]
        schema = {
            "game_objects":dict(active=True,name="",layer=0,parent="",bone_socket="",
                mesh="",material="",
                transform=dict(pos=zero,rot_euler_deg=zero,scale=[1.,1.,1.]),
                light=dict(enabled=False,type="point",color=white[:3],intensity=1.5,range=480.,
                           spot_inner_deg=18.,spot_outer_deg=42.),
                particle=dict(enabled=False,looping=True,shape="sphere",shape_radius=64.,max_particles=128,
                              rate_over_time=32.,lifetime_min=0.8,lifetime_max=1.8,speed_min=20.,speed_max=60.,
                              size_start=20.,size_end=4.,color_start=white,color_end=[1.,1.,1.,0.],
                              gravity=zero,drag=0.1,soft_fade_dist=24.,material=""),
                trail=dict(enabled=False,emitting=True,time_sec=1.0,width_start=28.,width_end=2.,
                           min_vertex_distance=6.,color_start=white,color_end=[1.,1.,1.,0.],material=""),
                animator=dict(enabled=False,speed_mult=1.,crossfade_sec=.2,forced_state="")),
            "volumes":dict(name="",enabled=True,**{"global":True},shape="global",priority=10,weight=1.,
                center=zero,half_extents=[512.,512.,256.],radius=512.,blend_distance=160.,
                profile=_defaults("volumes", "global")["profile"]),
            "materials":dict(shader="MMR/Lit",state=dict(blend_mode="opaque",cull_mode="back",
                             z_test="less_equal",z_write=True,render_queue=2000)),
            "render_features":dict(enabled=True,injection="BeforePostProcess",mode="FullscreenBlit",priority=100,
                                   layer_mask=4294967295,material=""),
            "terrain_layers":dict(index=0,inv_scale=1.,pom_depth=0.02,wet_mul=1.,
                                  emissive_mode=0.,tint=[1.,1.,1.],ridge_contrast=1.,reset=False),
            "shaders":dict(builtin="",path=""),"textures":dict(path="",flags=0),
            "meshes":dict(primitive="",glb=""),"render_textures":dict(width=512,height=512,format="rgba8",has_depth=True),
            "cameras":dict(enabled=True,eye=[0.,-10200.,1200.],target=[0.,-9344.,80.],up=[0.,0.,1.],
                           fov_y_deg=55.,near_z=16.,far_z=18000.,target_rt="",culling_mask=4294967295,priority=10),
        }
        self.defaults = schema[section]
        self.options = dict(self.enums,shader=[*self.shaders,*self.ids("shaders")],
                            mesh=["",*self.primitives,*self.ids("meshes")],primitive=["",*self.primitives],
                            material=["",*self.ids("materials")],target_rt=["",*self.ids("render_textures")],
                            builtin=["",*self.shaders],
                            texture=["",*self.ids("textures"),*self.texture_paths])
        parents = {o["id"]:o.get("parent") for o in self.doc.list_items("game_objects")}
        self.options["parent"] = [""]+[p for p in parents if not self.cycle(key,p,parents)]
        self.build_fields((),self.defaults,item)
        if section == "volumes":
            form = self.group("P4 局部阴影 · 动态雨雪 · 空间混响")
            profile = item.get("profile", {})
            self.asset_browser.params.load_values(ENVIRONMENT, profile)
            for name, (_, default) in P4_FIELDS.items():
                self.control(form, ("profile", name), profile.get(name, default))
            form = self.group("P5 云影 · 间接光 · 水面与扭曲")
            for name, (default, _, _) in P5_FIELDS.items():
                self.control(form, ("profile", name), profile.get(name, default))
            form.addRow(button("推送 P5 参数", self._push_p5_profile))
            form = self.group("P6 动态分辨率 / FSR 超分")
            for name in P6_FIELDS:
                self.control(form, ("profile", name), volume_value(name, profile.get(name)))
            form.addRow(button("推送 P6 参数", self._push_p6_profile))
            self._p6_tools()
        if section == "materials":
            self._sync_material(item)
            self.material_fields(item)
        if section == "shaders":
            self.fields.addWidget(button("⚡ 在 HLSL IDE 中打开",self.open_shader))
        self.fields.addStretch()

    def _push_p6_profile(self):
        profile = self.current().get("profile", {})
        self.send("exec_json", dict(op="set_p6_config",
                  render_scale=volume_value("render_scale", profile.get("render_scale")),
                  fsr_enabled=bool(volume_value("fsr_enabled", profile.get("fsr_enabled")))))

    def _p6_tools(self):
        form = self.group("P6 原语实机联调")

        def send(op, **params):
            self.send("exec_json", {"op": op, **params})

        def pulse():
            send("camera_impulse", amplitude=3., frequency_hz=12., duration_sec=.25)
            send("post_pulse", chromatic_aberration=.3, flash_rgba=[1., 1., 1., .12], duration_sec=.25)

        def shells():
            send("upsert_refract_shells", shells=[
                dict(id=i, shape=shape, center=[x, 0., 96.], radius=80.,
                     height=192., strength=.025, duration_sec=3.)
                for i, shape, x in ((1, "sphere", -100.), (2, "cylinder", 100.))])

        def movers():
            send("spawn_gpu_movers", movers=[
                dict(position=[-160., y, 96.], velocity=[180., 0., 0.],
                     radius=8., color=[.7, .9, 1., 1.], lifetime_sec=2.)
                for y in (-40., 0., 40.)])

        form.addRow(row(button("镜头脉冲测试", pulse), button("视觉时缓测试", lambda:
                        send("visual_time_dilation", scale=.35, duration_sec=1.5))))
        form.addRow(row(button("折射壳体预览", shells),
                        button("清除折射壳体", lambda: send("clear_refract_shells"))))
        form.addRow(row(button("GPU 运动体预览", movers),
                        button("清除 GPU 运动体", lambda: send("clear_gpu_movers"))))
        form = self.group("P6 4 轨音频混音")
        layer, gain, fade = self.number(0, True), self.number(1.), self.number(.5)
        for widget, key, title, limit in ((layer, "layer_id", "轨道", 3),
                                         (gain, "target_gain", "目标增益", 1),
                                         (fade, "fade_sec", "渐变秒数", 60)):
            widget.setObjectName("p6_" + key)
            widget.setRange(0, limit)
            widget.setButtonSymbols(QSpinBox.UpDownArrows)
            form.addRow(title, widget)
        form.addRow(row(button("渐变增益", lambda: send("audio_layer_fade", layer_id=layer.value(),
                        target_gain=gain.value(), fade_sec=fade.value())),
                        button("停止轨道", lambda: send("audio_layer_stop", layer_id=layer.value(),
                        fade_sec=fade.value()))))

    def _push_p5_profile(self):
        profile = self.current().get("profile", {})
        self._push_workshop({k: profile.get(k, spec[0]) for k, spec in P5_FIELDS.items()})

    def _sync_material(self, item):
        for panel in (self.asset_browser.params, self.ide.pbr_panel):
            panel.load_values(PBR, item.get("floats", {}))

    def open_shader(self):
        self.tabs.setCurrentWidget(self.ide)
        path = self.current().get("path")
        self.ide.open_file(self.root/path if path else None)

    def build_fields(self,path,defaults,actual):
        section = self.selection[0]
        title = path[-1].replace("_"," ").title() if path else GROUPS[section]
        if path == ("profile",):
            title = "URP Override"
        form = self.group(title,not path or path[0] != "profile" or len(path)==1)
        groups = []
        for key,value in {**defaults,**actual}.items():
            if path == ("profile",) and (key in P4_FIELDS or key in P5_FIELDS or key in P6_FIELDS):
                continue
            if not path and (key=="id" or section=="materials" and key in ("colors","floats","vec4s","textures")):
                continue
            sub = path+(key,)
            if isinstance(value,dict) and len(path)<6:
                base = defaults.get(key,{})
                base = dict(base) if isinstance(base,dict) else {}
                if key in actual and "enabled" in base:
                    base["enabled"] = True
                groups.append((sub,base,value))
            else:
                self.control(form,sub,value)
        for args in groups:
            self.build_fields(*args)

    def material_fields(self,item):
        shader = item.get("shader","")
        asset = (self.doc.find_item("shaders",shader) or {}).get("path") or ""
        if asset.lower().endswith(".hlsl"):
            asset = str(Path(asset).with_suffix(".mmrs")).replace("\\","/")
        ref = self.refs.get(asset)
        if not ref and asset.lower().endswith(".mmrs"):
            try:
                ref = self.parse_ref(self.root/asset)
                self.refs[asset] = ref
            except Exception as exc:
                self.log("WARN",str(exc))
        form = self.group("MMRS02  ·  Properties" if ref else "Shader  ·  Properties")
        params = {}
        for name,kind,value,_ in properties(ref or self.builtin.get(shader,{})):
            group = {"texture":"textures","color":"colors","vec4":"vec4s","float4":"vec4s"}.get(kind,"floats")
            limits = None
            if group=="floats" and isinstance(value,(tuple,list)):
                if len(value)==3:
                    limits = value[1:]
                value = value[0] if value else 0.
            if group=="vec4s" and name in item.get("colors",{}):
                group = "colors"
            params[group,name] = value,limits
        for group in ("floats","colors","textures","vec4s"):
            for name,value in item.get(group,{}).items():
                params[group,name] = value,params.get((group,name),(None,None))[1]
        for path,(value,limits) in params.items():
            self.control(form,path,value,limits)
        form.addRow(button("+ 添加自定义属性",self.custom))

    def custom(self):
        group,ok = QInputDialog.getItem(self,"属性","类型",["floats","colors","vec4s","textures"],0,False)
        if not ok:
            return
        name,ok = QInputDialog.getText(self,"属性","参数名")
        if ok and name.strip() and name not in self.current().get(group,{}):
            self.edit((group,name),{"floats":0.,"textures":"","colors":[1.]*4,"vec4s":[0.]*4}[group])
            self.inspect_item()

    def control(self,form,path,value,limits=None):
        key = path[-1]
        is_mask = key in ("layer_mask", "culling_mask")
        label = key if key.startswith("_") else key.replace("_"," ").title()
        if path==("bounds","size") and isinstance(value,list) and len(value)==3 and all(isinstance(v,(float,int)) for v in value):
            label = "Half Extents"
            value = [v/2 for v in value]
        selection = self.selection
        owner = self.fields.parentWidget()

        def commit(v):
            if selection==self.selection and owner is self.scroll.widget():
                self.edit(path,v)
                if self.connected and path == ("profile", key) and key in P6_FIELDS:
                    self._push_p6_profile()

        choices = self.options.get(key) if isinstance(value,str) else None
        if path==("particle","shape"):
            choices = self.enums["particle_shape"]
        if path[0]=="textures":
            choices = self.options["texture"]
        if path == ("profile", key) and key in P4_FIELDS:
            label, default = P4_FIELDS[key]
            if key in VOLUME_FIELDS:
                value = volume_value(key, value)
            elif not isinstance(value, (float, int)) or not 0 <= value <= 4:
                value = default
            if isinstance(default, bool):
                widget = QCheckBox(checked=bool(value))
                widget.toggled.connect(commit)
            elif key == "reverb_preset":
                widget = combo(["关闭", "旷野", "大教堂", "洞穴", "森林"])
                widget.setCurrentIndex(int(value))
                widget.currentIndexChanged.connect(commit)
            else:
                widget = self.number(value)
                widget.setRange(0, .65 if key == "reverb_wet" else 1.)
                widget.setSingleStep(.01)
                widget.valueChanged.connect(commit)
            widget.setObjectName("volume_" + key)
        elif path == ("profile", key) and key in VOLUME_FIELDS:
            label = VOLUME_LABELS[key]
            value = volume_value(key, value)
            if key in VOLUME_SWITCHES:
                widget = QCheckBox(checked=bool(value))
                widget.toggled.connect(lambda checked: commit(float(checked)))
            elif key in VOLUME_CHOICES:
                widget = combo(f"{i} = {name}" for i, name in enumerate(VOLUME_CHOICES[key]))
                widget.setCurrentIndex(int(value))
                widget.activated.connect(lambda index: commit(float(index)))
            else:
                widget = self.number(value)
                if key == "cloud_shadow_scale":
                    widget.setDecimals(6)
                    widget.setValue(value)
                widget.setRange(*VOLUME_FIELDS[key][1:])
                widget.setSingleStep({"render_scale": .05, "cloud_shadow_scale": .00001, "cloud_shadow_speed": .001,
                                      "volumetric_fog_height_falloff": .0001}.get(key, .01))
                widget.setButtonSymbols(QSpinBox.UpDownArrows)
                widget.valueChanged.connect(commit)
            widget.setObjectName("volume_" + key)
            if key == "render_scale":
                slider = QSlider(Qt.Horizontal)
                slider.setObjectName("slider_render_scale")
                slider.setRange(13, 20)
                slider.setPageStep(1)
                slider.setValue(round(value*20))
                spin = widget
                slider.valueChanged.connect(lambda n: spin.setValue(n/20))
                def sync_scale(v):
                    with QSignalBlocker(slider):
                        slider.setValue(round(v*20))
                spin.valueChanged.connect(sync_scale)
                widget = row(slider, spin)
            elif key.startswith(("grass_", "ssr_")) and key not in VOLUME_SWITCHES:
                slider = QSlider(Qt.Horizontal)
                slider.setObjectName("slider_" + key)
                slider.setRange(round(widget.minimum()*100), round(widget.maximum()*100))
                slider.setValue(round(value*100))
                spin = widget
                slider.valueChanged.connect(lambda n: spin.setValue(n/100))
                def update_slider(v):
                    with QSignalBlocker(slider):
                        slider.setValue(round(v*100))
                spin.valueChanged.connect(update_slider)
                widget = row(slider, spin)
        elif choices is not None:
            widget = combo(choices, path[0]=="textures" or key=="texture")
            if widget.findText(str(value))<0:
                widget.addItem(str(value))
            widget.setCurrentText(str(value))
            widget.textActivated.connect(commit)
            if widget.isEditable():
                widget.lineEdit().editingFinished.connect(
                    lambda: commit(widget.currentText()) if widget.lineEdit().isModified() else None)
        elif isinstance(value,bool):
            widget = QCheckBox(checked=value)
            widget.toggled.connect(commit)
        elif isinstance(value,(tuple,list)) and 2<=len(value)<=4 and all(isinstance(v,(int,float)) for v in value):
            spins = [self.number(v) for v in value]
            for spin,axis in zip(spins,"RGBA" if "color" in key.lower() or path[0]=="colors" else "XYZW"):
                spin.setToolTip(axis)
            self.vectors[path] = spins
            widget = row(*spins)
            color = "color" in key.lower() or path[0]=="colors" or key=="tint"
            def update():
                values = [s.value() for s in spins]
                if color:
                    tint = QColor.fromRgbF(*[max(0,min(1,v)) for v in values[:3]])
                    picker.setStyleSheet(f"QPushButton {{background:{tint.name()};border:1px solid palette(mid);}}")
                if label=="Half Extents":
                    values = [v*2 for v in values]
                return values
            if color and len(spins)>=3:
                picker = button("")
                picker.setFixedWidth(26)
                picker.setToolTip("选择 RGB · 数值可输入 HDR")
                widget.addWidget(picker)
                def choose():
                    rgb = [s.value() for s in spins[:3]]
                    gain = max(1.,*rgb)
                    chosen = QColorDialog.getColor(QColor.fromRgbF(*[max(0,v/gain) for v in rgb]),self)
                    if chosen.isValid():
                        for spin,v in zip(spins,chosen.getRgbF()[:3]):
                            with QSignalBlocker(spin):
                                spin.setValue(v*gain)
                        commit(update())
                picker.clicked.connect(choose)
                update()
            else:
                color = False
            for spin in spins:
                spin.valueChanged.connect(lambda _:commit(update()))
        elif isinstance(value,(int,float)) and not is_mask:
            integer = isinstance(value,int) and path[0]!="floats" and key not in ("range","radius","weight","intensity")
            spin = self.number(value,integer)
            if path[0] == "profile" and key in ("weather_intensity", "fog_max_opacity"):
                limits = (0., 1.)
                spin.setRange(0, 1)
            if path == ("profile", "fog_height_falloff"):
                spin.setSingleStep(.0001)
                spin.setMinimum(0)
            if key=="index" and self.selection[0]=="terrain_layers":
                spin.setRange(0,15)
            if key=="weight":
                limits = (0.,1.)
                spin.setRange(0,1)
            if path[0]=="floats" and not limits:
                limits = min(0,value),max(1,value)
            widget = spin
            if limits and limits[1]>limits[0]:
                lo,hi = limits
                slider = QSlider(Qt.Horizontal)
                slider.setRange(0,1000)
                def sync(v):
                    with QSignalBlocker(slider):
                        slider.setValue(round(max(0,min(1,(v-lo)/(hi-lo)))*1000))
                sync(value)
                spin.valueChanged.connect(sync)
                slider.valueChanged.connect(lambda n:spin.setValue(lo+(hi-lo)*n/1000))
                widget = row(slider,spin)
            spin.valueChanged.connect(commit)
        else:
            text = value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)
            line = QLineEdit(text)
            def finish():
                if not line.isModified():
                    return
                try:
                    v = line.text() if isinstance(value,str) else json.loads(line.text())
                    if is_mask and (type(v) != int or not 0 <= v <= 0xffffffff):
                        raise ValueError(f"{label} 需要 32 位无符号整数")
                    line.setModified(False)
                    commit(v)
                except ValueError as exc:
                    self.warn(exc)
            line.editingFinished.connect(finish)
            widget = line
            if key=="path":
                def browse():
                    start = next((p for p in (self.root/"assets", self.root/"resource") if p.is_dir()), self.root)
                    filename = QFileDialog.getOpenFileName(self,"选择资源",str(start))[0]
                    if filename:
                        file = Path(filename)
                        line.setText(file.relative_to(self.root).as_posix() if file.is_relative_to(self.root) else filename)
                        commit(line.text())
                widget = row(line,button("…",browse))
        form.addRow(label,widget)

    @staticmethod
    def number(value,integer=False):
        spin = QSpinBox() if integer else QDoubleSpinBox()
        if not integer:
            spin.setDecimals(4)
            spin.setSingleStep(.05)
        spin.setRange(-1000000000,1000000000)
        spin.setValue(value)
        spin.setButtonSymbols(QSpinBox.NoButtons)
        spin.setMinimumWidth(45)
        spin.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        spin.setKeyboardTracking(False)
        return spin


SceneEditorPage = QtRenderEnginePage
