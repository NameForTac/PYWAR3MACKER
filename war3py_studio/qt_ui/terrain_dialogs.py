"""地形编辑器纹理预设、多选批量替换与整套风格主题弹窗模块。"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..terrain_editor.ai_bridge import build_ai_prompt_guide, build_mcp_config_snippet
from ..terrain_editor.mdx_renderer import War3AssetLoader

# ── 魔兽3 精选地表与悬崖快捷替换预设（直接从客户端 MPQ 读取原版 BLP1，零失真） ──
GROUND_QUICK_PRESETS: List[Tuple[str, str, str]] = [
    ("Wsnw", "雪地 (洛丹伦冬)", r"TerrainArt\LordaeronWinter\Lordw_Snow.blp"),
    ("Isnw", "厚雪 (冰冠冰川)", r"TerrainArt\Icecrown\Ice_Snow.blp"),
    ("Iice", "冰面 (冰冠冰川)", r"TerrainArt\Icecrown\Ice_Ice.blp"),
    ("Irbk", "符文冰砖 (冰冠)", r"TerrainArt\Icecrown\Ice_RuneBricks.blp"),
    ("Ysqd", "城邦方砖 (达拉然/城邦)", r"TerrainArt\Cityscape\City_SquareTiles.blp"),
    ("Ybtl", "红砖地面 (城邦)", r"TerrainArt\Cityscape\City_BrickTiles.blp"),
    ("Yblm", "黑大理石 (城邦)", r"TerrainArt\Cityscape\City_BlackMarble.blp"),
    ("Xsqd", "达拉然方砖", r"TerrainArt\Dalaran\Dalaran_SquareTiles.blp"),
    ("Jsqd", "达拉然废墟方砖", r"TerrainArt\DalaranRuins\DRuins_SquareTiles.blp"),
    ("Dlav", "岩浆熔岩 (地牢)", r"TerrainArt\Dungeon\Cave_Lava.blp"),
    ("Dlvc", "熔岩裂隙 (地牢)", r"TerrainArt\Dungeon\Cave_LavaCracks.blp"),
    ("Dsqd", "地牢石砖 (地牢)", r"TerrainArt\Dungeon\Cave_SquareTiles.blp"),
    ("Gsqd", "地下城方砖", r"TerrainArt\Dungeon2\GSquareTiles.blp"),
    ("Zbkl", "遗迹大石砖 (沉没)", r"TerrainArt\Ruins\Ruins_LargeBricks.blp"),
    ("Zsan", "海滩白沙 (沉没)", r"TerrainArt\Ruins\Ruins_Sand.blp"),
    ("Bdsr", "红土荒漠 (贫瘠)", r"TerrainArt\Barrens\Barrens_Desert.blp"),
    ("Oaby", "虚空深渊 (外域)", r"TerrainArt\Outland\Outland_Abyss.blp"),
    ("Agrs", "灰谷森草 (灰谷)", r"TerrainArt\Ashenvale\Ashen_Grass.blp"),
    ("Cgrs", "费伍德腐草", r"TerrainArt\Felwood\Felwood_Grass.blp"),
    ("Vgrt", "村庄厚草 (村庄)", r"TerrainArt\Village\Village_GrassThick.blp"),
    ("Lgrs", "洛丹伦草地 (夏)", r"TerrainArt\LordaeronSummer\Lords_Grass.blp"),
    ("Ldrt", "洛丹伦泥土 (夏)", r"TerrainArt\LordaeronSummer\Lords_Dirt.blp"),
    ("Lrok", "洛丹伦岩石 (夏)", r"TerrainArt\LordaeronSummer\Lords_Rock.blp"),
    ("Fgrs", "洛丹伦秋草 (秋)", r"TerrainArt\LordaeronFall\Lordf_Grass.blp"),
]

CLIFF_QUICK_PRESETS: List[Tuple[str, str, str]] = [
    ("Cliff0", "洛丹伦夏·泥土岩壁", r"ReplaceableTextures\Cliff\Cliff0.blp"),
    ("Cliff1", "洛丹伦夏·草地岩壁", r"ReplaceableTextures\Cliff\Cliff1.blp"),
    ("Y_Cliff1", "城邦·大理石方砖壁", r"ReplaceableTextures\Cliff\Y_Cliff1.blp"),
    ("Y_Cliff0", "城邦·黄土岩壁", r"ReplaceableTextures\Cliff\Y_Cliff0.blp"),
    ("X_Cliff1", "达拉然·紫石方砖壁", r"ReplaceableTextures\Cliff\X_Cliff1.blp"),
    ("X_Cliff0", "达拉然·暗土岩壁", r"ReplaceableTextures\Cliff\X_Cliff0.blp"),
    ("W_Cliff1", "洛丹伦冬·白雪岩壁", r"ReplaceableTextures\Cliff\W_Cliff1.blp"),
    ("W_Cliff0", "洛丹伦冬·冻草岩壁", r"ReplaceableTextures\Cliff\W_Cliff0.blp"),
    ("N_Cliff1", "诺森德·冰原雪壁", r"ReplaceableTextures\Cliff\N_Cliff1.blp"),
    ("N_Cliff0", "诺森德·冻土岩壁", r"ReplaceableTextures\Cliff\N_Cliff0.blp"),
    ("D_Cliff1", "地牢·黑石方砖壁", r"ReplaceableTextures\Cliff\D_Cliff1.blp"),
    ("D_Cliff0", "地牢·熔岩岩壁", r"ReplaceableTextures\Cliff\D_Cliff0.blp"),
    ("G_Cliff1", "地下城·灰石方砖壁", r"ReplaceableTextures\Cliff\G_Cliff1.blp"),
    ("G_Cliff0", "地下城·褐石岩壁", r"ReplaceableTextures\Cliff\G_Cliff0.blp"),
    ("A_Cliff1", "灰谷·青苔草壁", r"ReplaceableTextures\Cliff\A_Cliff1.blp"),
    ("A_Cliff0", "灰谷·深林岩壁", r"ReplaceableTextures\Cliff\A_Cliff0.blp"),
    ("B_Cliff0", "贫瘠之地·红沙岩壁", r"ReplaceableTextures\Cliff\B_Cliff0.blp"),
    ("B_Cliff1", "贫瘠之地·枯草岩壁", r"ReplaceableTextures\Cliff\B_Cliff1.blp"),
    ("C_Cliff0", "费伍德·腐化黑岩壁", r"ReplaceableTextures\Cliff\C_Cliff0.blp"),
    ("C_Cliff1", "费伍德·毒苔岩壁", r"ReplaceableTextures\Cliff\C_Cliff1.blp"),
    ("F_Cliff0", "洛丹伦秋·红叶土壁", r"ReplaceableTextures\Cliff\F_Cliff0.blp"),
    ("F_Cliff1", "洛丹伦秋·秋草岩壁", r"ReplaceableTextures\Cliff\F_Cliff1.blp"),
    ("V_Cliff0", "村庄·黄泥岩壁", r"ReplaceableTextures\Cliff\V_Cliff0.blp"),
    ("V_Cliff1", "村庄·绿草岩壁", r"ReplaceableTextures\Cliff\V_Cliff1.blp"),
    ("Q_Cliff0", "秋村·红土岩壁", r"ReplaceableTextures\Cliff\Q_Cliff0.blp"),
    ("Q_Cliff1", "秋村·秋草岩壁", r"ReplaceableTextures\Cliff\Q_Cliff1.blp"),
]

FULL_TILESET_THEMES: Dict[str, Tuple[str, List[str], List[str]]] = {
    "icecrown": (
        "❄ 冰冠雪原风",
        [
            r"TerrainArt\Icecrown\Ice_Dirt.blp",
            r"TerrainArt\Icecrown\Ice_DirtRough.blp",
            r"TerrainArt\Icecrown\Ice_DarkIce.blp",
            r"TerrainArt\Icecrown\Ice_RuneBricks.blp",
            r"TerrainArt\Icecrown\Ice_Snow.blp",
            r"TerrainArt\Icecrown\Ice_Ice.blp",
        ],
        [r"ReplaceableTextures\Cliff\N_Cliff0.blp", r"ReplaceableTextures\Cliff\N_Cliff1.blp"],
    ),
    "cityscape": (
        "🏛 城邦达拉然风",
        [
            r"TerrainArt\Cityscape\City_Dirt.blp",
            r"TerrainArt\Cityscape\City_DirtRough.blp",
            r"TerrainArt\Cityscape\City_BrickTiles.blp",
            r"TerrainArt\Cityscape\City_BlackMarble.blp",
            r"TerrainArt\Cityscape\City_SquareTiles.blp",
            r"TerrainArt\Dalaran\Dalaran_SquareTiles.blp",
        ],
        [r"ReplaceableTextures\Cliff\Y_Cliff0.blp", r"ReplaceableTextures\Cliff\Y_Cliff1.blp"],
    ),
    "dungeon": (
        "🔥 地牢熔岩风",
        [
            r"TerrainArt\Dungeon\Cave_Dirt.blp",
            r"TerrainArt\Dungeon\Cave_LavaCracks.blp",
            r"TerrainArt\Dungeon\Cave_Lava.blp",
            r"TerrainArt\Dungeon\Cave_DarkRocks.blp",
            r"TerrainArt\Dungeon\Cave_SquareTiles.blp",
            r"TerrainArt\Dungeon2\GSquareTiles.blp",
        ],
        [r"ReplaceableTextures\Cliff\D_Cliff0.blp", r"ReplaceableTextures\Cliff\D_Cliff1.blp"],
    ),
    "ruins": (
        "🏝 沉没遗迹风",
        [
            r"TerrainArt\Ruins\Ruins_Dirt.blp",
            r"TerrainArt\Ruins\Ruins_Sand.blp",
            r"TerrainArt\Ruins\Ruins_DirtGrass.blp",
            r"TerrainArt\Ruins\Ruins_LargeBricks.blp",
            r"TerrainArt\Ruins\Ruins_Grass.blp",
            r"TerrainArt\Ruins\Ruins_GrassDark.blp",
        ],
        [r"ReplaceableTextures\Cliff\V_Cliff0.blp", r"ReplaceableTextures\Cliff\A_Cliff1.blp"],
    ),
    "ashenvale": (
        "🌲 灰谷密林风",
        [
            r"TerrainArt\Ashenvale\Ashen_Dirt.blp",
            r"TerrainArt\Ashenvale\Ashen_DirtRough.blp",
            r"TerrainArt\Ashenvale\Ashen_Leaves.blp",
            r"TerrainArt\Ashenvale\Ashen_Rock.blp",
            r"TerrainArt\Ashenvale\Ashen_Grass.blp",
            r"TerrainArt\Ashenvale\Ashen_GrassLumpy.blp",
        ],
        [r"ReplaceableTextures\Cliff\A_Cliff0.blp", r"ReplaceableTextures\Cliff\A_Cliff1.blp"],
    ),
    "barrens": (
        "🏜 贫瘠荒漠风",
        [
            r"TerrainArt\Barrens\Barrens_Dirt.blp",
            r"TerrainArt\Barrens\Barrens_DirtRough.blp",
            r"TerrainArt\Barrens\Barrens_Pebbles.blp",
            r"TerrainArt\Barrens\Barrens_Desert.blp",
            r"TerrainArt\Barrens\Barrens_Grass.blp",
            r"TerrainArt\Barrens\Barrens_DirtGrass.blp",
        ],
        [r"ReplaceableTextures\Cliff\B_Cliff0.blp", r"ReplaceableTextures\Cliff\B_Cliff1.blp"],
    ),
}


V060_BIOME_RENDER_DEFAULTS: Dict[str, object] = {
    "biome": "lordaeron_meadow",
    "grass_density": 55.0,
    "grass_density_by_biome": {},
    "csm_shadow_strength": 72.0,
    "water_reflection": 68.0,
    "volumetric_light": 45.0,
    "pbr_strength": 62.0,
    "sun_elevation": 42.0,
    "sun_azimuth": 135.0,
    "water_depth_absorption": 0.35,
    "caustics_preset": "standard",
}

V060_CAUSTICS_PRESETS: Tuple[Tuple[str, str], ...] = (
    ("off", "关闭"),
    ("soft", "柔和"),
    ("standard", "标准"),
    ("strong", "强烈"),
)


def _clamp_v060(value: object, low: float, high: float, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = default
    if number != number or number in (float("inf"), float("-inf")):
        number = default
    return round(max(low, min(high, number)), 3)


class V060BiomeRenderControls(QWidget):
    """v0.6.0 次世代生物群系渲染参数控件，可嵌入页面或设置对话框。"""

    configChanged = Signal(dict)

    def __init__(self, config: Optional[Dict[str, object]] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("V060BiomeRenderControls")
        self._updating = False
        self._grass_density_by_biome: Dict[str, float] = {}
        self._active_biome = "lordaeron_meadow"

        box = QGroupBox("v0.6.0 次世代生物群系渲染")
        form = QFormLayout(box)
        form.setContentsMargins(10, 8, 10, 8)
        form.setSpacing(6)

        self.cmb_biome = QComboBox()
        for key, label in (
            ("lordaeron_meadow", "洛丹伦草甸"),
            ("northrend_glacier", "诺森德冰原"),
            ("sunken_ruins", "沉没遗迹"),
            ("felwood_corruption", "费伍德腐地"),
            ("barrens_dust", "贫瘠之地"),
            ("ashenvale_forest", "灰谷密林"),
            ("outland_void", "外域虚空"),
            ("dungeon_lava", "地底熔岩"),
        ):
            self.cmb_biome.addItem(label, key)
        self.cmb_biome.currentIndexChanged.connect(self._on_biome_changed)
        form.addRow("生物群系", self.cmb_biome)

        self.sp_grass_density = self._percent_spin(55.0)
        self.sp_grass_density.valueChanged.connect(self._on_grass_changed)
        form.addRow("GPU 实例化草密度", self.sp_grass_density)
        self.grass_density_spin = self.sp_grass_density

        self.sp_csm_shadow_strength = self._percent_spin(72.0)
        self.sp_csm_shadow_strength.valueChanged.connect(self._emit_changed)
        form.addRow("CSM 太阳阴影强度", self.sp_csm_shadow_strength)
        self.csm_shadow_strength_spin = self.sp_csm_shadow_strength

        self.sp_sun_elevation = QDoubleSpinBox()
        self.sp_sun_elevation.setRange(-90.0, 90.0)
        self.sp_sun_elevation.setDecimals(1)
        self.sp_sun_elevation.setSingleStep(1.0)
        self.sp_sun_elevation.setSuffix("°")
        self.sp_sun_elevation.valueChanged.connect(self._emit_changed)
        form.addRow("定向太阳高度角", self.sp_sun_elevation)
        self.sun_elevation_spin = self.sp_sun_elevation

        self.sp_sun_azimuth = QDoubleSpinBox()
        self.sp_sun_azimuth.setRange(0.0, 360.0)
        self.sp_sun_azimuth.setDecimals(1)
        self.sp_sun_azimuth.setSingleStep(1.0)
        self.sp_sun_azimuth.setSuffix("°")
        self.sp_sun_azimuth.valueChanged.connect(self._emit_changed)
        form.addRow("定向太阳方位角", self.sp_sun_azimuth)
        self.sun_azimuth_spin = self.sp_sun_azimuth

        self.sp_water_depth_absorption = QDoubleSpinBox()
        self.sp_water_depth_absorption.setRange(0.0, 1.0)
        self.sp_water_depth_absorption.setDecimals(3)
        self.sp_water_depth_absorption.setSingleStep(0.05)
        self.sp_water_depth_absorption.valueChanged.connect(self._emit_changed)
        form.addRow("水体深度吸收", self.sp_water_depth_absorption)
        self.water_depth_absorption_spin = self.sp_water_depth_absorption

        self.cmb_caustics_preset = QComboBox()
        for key, label in V060_CAUSTICS_PRESETS:
            self.cmb_caustics_preset.addItem(label, key)
        self.cmb_caustics_preset.currentIndexChanged.connect(self._emit_changed)
        form.addRow("水下焦散预设", self.cmb_caustics_preset)
        self.caustics_preset_combo = self.cmb_caustics_preset

        self.sp_water_reflection = self._percent_spin(68.0)
        self.sp_water_reflection.valueChanged.connect(self._emit_changed)
        form.addRow("水面反射", self.sp_water_reflection)
        self.water_reflection_spin = self.sp_water_reflection

        self.sp_volumetric_light = self._percent_spin(45.0)
        self.sp_volumetric_light.valueChanged.connect(self._emit_changed)
        form.addRow("体积光", self.sp_volumetric_light)
        self.volumetric_light_spin = self.sp_volumetric_light

        self.sp_pbr_strength = self._percent_spin(62.0)
        self.sp_pbr_strength.valueChanged.connect(self._emit_changed)
        form.addRow("PBR 材质强度", self.sp_pbr_strength)
        self.pbr_strength_spin = self.sp_pbr_strength

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)

        self.set_config(config or {})

    @staticmethod
    def _percent_spin(value: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(0.0, 100.0)
        spin.setDecimals(1)
        spin.setSingleStep(5.0)
        spin.setSuffix(" %")
        spin.setValue(value)
        return spin

    def _on_biome_changed(self, _index: int) -> None:
        if self._updating:
            return
        previous = self._active_biome
        self._grass_density_by_biome[previous] = _clamp_v060(self.sp_grass_density.value(), 0.0, 100.0, 55.0)
        key = str(self.cmb_biome.currentData() or "lordaeron_meadow")
        self._active_biome = key
        self._updating = True
        try:
            self.sp_grass_density.setValue(self._grass_density_by_biome.get(key, 55.0))
        finally:
            self._updating = False
        self._emit_changed()

    def _on_grass_changed(self, value: float) -> None:
        if not self._updating:
            key = str(self.cmb_biome.currentData() or "lordaeron_meadow")
            self._grass_density_by_biome[key] = _clamp_v060(value, 0.0, 100.0, 55.0)
            self._emit_changed()

    def set_config(self, config: Dict[str, object]) -> None:
        data = dict(V060_BIOME_RENDER_DEFAULTS)
        data.update(config or {})
        mapping = data.get("grass_density_by_biome")
        if isinstance(mapping, dict):
            self._grass_density_by_biome = {
                str(key): _clamp_v060(value, 0.0, 100.0, 55.0) for key, value in mapping.items()
            }
        else:
            self._grass_density_by_biome = {}
        biome = str(data.get("biome") or "lordaeron_meadow")
        self._active_biome = biome if self.cmb_biome.findData(biome) >= 0 else "lordaeron_meadow"
        self._updating = True
        try:
            idx = self.cmb_biome.findData(biome)
            self.cmb_biome.setCurrentIndex(idx if idx >= 0 else 0)
            self.sp_grass_density.setValue(_clamp_v060(
                self._grass_density_by_biome.get(biome, data.get("grass_density", 55.0)), 0.0, 100.0, 55.0
            ))
            self.sp_csm_shadow_strength.setValue(_clamp_v060(data.get("csm_shadow_strength"), 0.0, 100.0, 72.0))
            self.sp_water_reflection.setValue(_clamp_v060(data.get("water_reflection"), 0.0, 100.0, 68.0))
            self.sp_volumetric_light.setValue(_clamp_v060(data.get("volumetric_light"), 0.0, 100.0, 45.0))
            self.sp_pbr_strength.setValue(_clamp_v060(data.get("pbr_strength"), 0.0, 100.0, 62.0))
            self.sp_sun_elevation.setValue(_clamp_v060(data.get("sun_elevation"), -90.0, 90.0, 42.0))
            self.sp_sun_azimuth.setValue(_clamp_v060(data.get("sun_azimuth"), 0.0, 360.0, 135.0))
            self.sp_water_depth_absorption.setValue(_clamp_v060(data.get("water_depth_absorption"), 0.0, 1.0, 0.35))
            caustics = str(data.get("caustics_preset") or "standard")
            idx_caustics = self.cmb_caustics_preset.findData(caustics)
            self.cmb_caustics_preset.setCurrentIndex(idx_caustics if idx_caustics >= 0 else 2)
        finally:
            self._updating = False

    def export_v060_biome_render_config(self) -> Dict[str, float]:
        """导出稳定的五项 v0.6.0 元数据，并将所有数值限制在有效范围内。"""
        return {
            "grass_density": _clamp_v060(self.sp_grass_density.value(), 0.0, 100.0, 55.0),
            "csm_shadow_strength": _clamp_v060(self.sp_csm_shadow_strength.value(), 0.0, 100.0, 72.0),
            "water_reflection": _clamp_v060(self.sp_water_reflection.value(), 0.0, 100.0, 68.0),
            "volumetric_light": _clamp_v060(self.sp_volumetric_light.value(), 0.0, 100.0, 45.0),
            "pbr_strength": _clamp_v060(self.sp_pbr_strength.value(), 0.0, 100.0, 62.0),
        }

    def export_v060_terrain_render_config(self) -> Dict[str, object]:
        config = self.export_v060_biome_render_config()
        biome = str(self.cmb_biome.currentData() or "lordaeron_meadow")
        densities = dict(self._grass_density_by_biome)
        densities[biome] = config["grass_density"]
        config.update({
            "biome": biome,
            "grass_density_by_biome": densities,
            "sun_elevation": _clamp_v060(self.sp_sun_elevation.value(), -90.0, 90.0, 42.0),
            "sun_azimuth": _clamp_v060(self.sp_sun_azimuth.value(), 0.0, 360.0, 135.0),
            "water_depth_absorption": _clamp_v060(self.sp_water_depth_absorption.value(), 0.0, 1.0, 0.35),
            "caustics_preset": str(self.cmb_caustics_preset.currentData() or "standard"),
        })
        return config

    def _emit_changed(self, *_args) -> None:
        if not self._updating:
            self.configChanged.emit(self.export_v060_terrain_render_config())


class BiomeRenderSettingsDialog(QDialog):
    """v0.6.0 生物群系渲染设置对话框。"""

    def __init__(self, config: Optional[Dict[str, object]] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("v0.6.0 次世代地形渲染设置")
        self.resize(440, 520)
        self.controls = V060BiomeRenderControls(config, self)
        self.biome_controls = self.controls
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(self.controls)
        hint = QLabel("参数仅影响 GPU 3D 预览和渲染元数据，不会改变原有地形布局。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #64748B;")
        layout.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def export_v060_biome_render_config(self) -> Dict[str, float]:
        return self.controls.export_v060_biome_render_config()

    def export_v060_terrain_render_config(self) -> Dict[str, object]:
        return self.controls.export_v060_terrain_render_config()


class TexturePresetDialog(QDialog):
    """带 56x56 真实 BLP 缩略图与搜索过滤的快捷纹理替换弹窗（支持 MPQ 预设 + 多选批量替换 + 整套主题）。"""

    def __init__(
        self,
        parent: Optional[QWidget],
        title: str,
        target_hint: str,
        presets: List[Tuple[str, str, str]],
        asset_loader: War3AssetLoader,
        is_cliff: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(670, 500)
        self.selected_mpq_blp: Optional[str] = None
        self.selected_code: str = ""
        self.selected_label: str = ""
        self.sync_cliff_ground: bool = True
        self.choose_local_file: bool = False
        self.choose_batch_local: bool = False
        self.selected_theme_key: Optional[str] = None
        self._asset_loader = asset_loader
        self._is_cliff = is_cliff
        self._all_items: List[Tuple[str, str, str, QIcon]] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        lbl_hint = QLabel(target_hint)
        lbl_hint.setWordWrap(True)
        lbl_hint.setProperty("role", "muted")
        lay.addWidget(lbl_hint)

        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("🔍 搜索预设风格（如：雪、冰、方砖、熔岩、地牢、城邦、灰谷、遗迹...）")
        self.ed_search.textChanged.connect(self._refill)
        lay.addWidget(self.ed_search)

        self.list_w = QListWidget()
        self.list_w.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_w.setIconSize(QSize(56, 56))
        self.list_w.setGridSize(QSize(114, 92))
        self.list_w.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list_w.setMovement(QListWidget.Movement.Static)
        self.list_w.setWordWrap(True)
        self.list_w.setSpacing(4)
        self.list_w.itemDoubleClicked.connect(lambda _it: self._accept_selected())
        lay.addWidget(self.list_w, 1)

        from PIL import Image
        for code, name, rel_blp in presets:
            im = asset_loader.load_blp(rel_blp)
            if im is None:
                continue
            ic = im.convert("RGB")
            w, h = ic.size
            if is_cliff:
                crop = ic.crop((0, 0, min(128, w), min(128, h))) if (w >= 128 and h >= 128) else ic
            else:
                tpx = h // 4 if (w >= 256 and h >= 256 and (w == h or w == h * 2)) else 64
                crop = ic.crop((0, 0, tpx, tpx)) if (w >= 256 and h >= 256) else ic
            sm = crop.resize((56, 56), Image.Resampling.BILINEAR)
            qimg = QImage(sm.tobytes("raw", "RGB"), 56, 56, 56 * 3, QImage.Format.Format_RGB888).copy()
            self._all_items.append((code, name, rel_blp, QIcon(QPixmap.fromImage(qimg))))

        self._refill("")

        if is_cliff:
            chk_sync = QCheckBox("🔗 同步替换悬崖边缘关联地表（自动消除原版草地/泥土边缘）")
            chk_sync.setChecked(True)
            chk_sync.toggled.connect(lambda v: setattr(self, "sync_cliff_ground", bool(v)))
            lay.addWidget(chk_sync)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        b_local = QPushButton("📂 单张文件...")
        b_local.setToolTip("从本地选择单张 BLP/PNG/TGA 替换当前槽位")
        b_local.clicked.connect(self._pick_local)
        b_batch = QPushButton("📦 多选批量替换...")
        b_batch.setToolTip("一次多选多张贴图：优先按文件名智能匹配魔兽原版路径，其余按顺序替换后续槽位")
        b_batch.clicked.connect(self._pick_batch_local)
        b_theme = QPushButton("✨ 整套风格 ▾")
        b_theme.setToolTip("一键将当前地图全部地表与悬崖成套替换为完整魔兽主题风格")
        b_theme.clicked.connect(self._pick_theme_menu)
        btn_row.addWidget(b_local)
        btn_row.addWidget(b_batch)
        btn_row.addWidget(b_theme)
        btn_row.addStretch(1)
        b_cancel = QPushButton("取消")
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton("✓ 应用所选")
        b_ok.setProperty("accent", "primary")
        b_ok.clicked.connect(self._accept_selected)
        btn_row.addWidget(b_cancel)
        btn_row.addWidget(b_ok)
        lay.addLayout(btn_row)

    def _refill(self, query: str) -> None:
        q = query.strip().lower()
        self.list_w.clear()
        for code, name, rel_blp, icon in self._all_items:
            if q and (q not in name.lower()) and (q not in code.lower()) and (q not in rel_blp.lower()):
                continue
            it = QListWidgetItem(icon, name)
            it.setData(Qt.ItemDataRole.UserRole, (rel_blp, name, code))
            it.setToolTip(f"{name}\nMPQ 源路径: {rel_blp}")
            self.list_w.addItem(it)
        if self.list_w.count() > 0:
            self.list_w.setCurrentRow(0)

    def _pick_local(self) -> None:
        self.choose_local_file = True
        self.accept()

    def _pick_batch_local(self) -> None:
        self.choose_batch_local = True
        self.accept()

    def _pick_theme_menu(self) -> None:
        menu = QMenu(self)
        acts: Dict[object, str] = {}
        for k, (label, _glist, _clist) in FULL_TILESET_THEMES.items():
            acts[menu.addAction(label)] = k
        chosen = menu.exec(self.mapToGlobal(self.rect().center()))
        if chosen in acts:
            self.selected_theme_key = acts[chosen]
            self.accept()

    def _accept_selected(self) -> None:
        it = self.list_w.currentItem()
        if it is None:
            return
        rel_blp, name, code = it.data(Qt.ItemDataRole.UserRole)
        self.selected_mpq_blp = rel_blp
        self.selected_label = name
        self.selected_code = code
        self.accept()


class AddTileSlotDialog(QDialog):
    """按图块集分类 + 官方中文名 + 真实 BLP 缩略图预览的新增地表纹理槽弹窗。"""

    def __init__(
        self,
        parent: QWidget,
        *,
        candidates: List[Dict[str, str]],
        current_tileset: str,
        icon_builder: Callable[[str], QIcon],
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("新增地表纹理槽")
        self.resize(520, 480)
        self._candidates = candidates
        self._icon_builder = icon_builder
        self._icon_cache: Dict[str, QIcon] = {}
        self.picked_code: Optional[str] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        flt = QHBoxLayout()
        flt.addWidget(QLabel("图块集:"))
        self.cmb_ts = QComboBox()
        # 汇总所有包含候选项的图块集，当前地图图块集置顶
        ts_groups: Dict[str, Tuple[str, int]] = {}
        for it in candidates:
            ch = it.get("tileset_char", "")
            cn = it.get("tileset_cn", ch)
            ts_groups[cn] = (ch, ts_groups.get(cn, (ch, 0))[1] + 1)

        self.cmb_ts.addItem(f"全部图块集 ({len(candidates)})", "__ALL__")
        cur_idx = 0
        ordered_groups = sorted(
            ts_groups.items(),
            key=lambda kv: (0 if kv[1][0] == current_tileset else 1, kv[0]),
        )
        for cn, (ch, cnt) in ordered_groups:
            tag = " ★当前" if ch == current_tileset else ""
            self.cmb_ts.addItem(f"{cn} ({cnt}){tag}", cn)
            if ch == current_tileset and cur_idx == 0:
                cur_idx = self.cmb_ts.count() - 1
        self.cmb_ts.setCurrentIndex(cur_idx)
        self.cmb_ts.currentIndexChanged.connect(self._refill)
        flt.addWidget(self.cmb_ts, 1)

        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("🔍 搜中文名或 4 字符 ID（如 大理石 / 雪 / Ywmb）...")
        self.ed_search.textChanged.connect(self._refill)
        flt.addWidget(self.ed_search, 1)
        lay.addLayout(flt)

        self.list_w = QListWidget()
        self.list_w.setIconSize(QSize(32, 32))
        self.list_w.setSpacing(2)
        self.list_w.itemDoubleClicked.connect(lambda _it: self._accept_current())
        lay.addWidget(self.list_w, 1)

        btn_row = QHBoxLayout()
        self.lbl_hint = QLabel("")
        self.lbl_hint.setObjectName("Muted")
        btn_row.addWidget(self.lbl_hint, 1)
        b_cancel = QPushButton("取消")
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton("＋ 添加到地图")
        b_ok.setProperty("accent", "primary")
        b_ok.clicked.connect(self._accept_current)
        btn_row.addWidget(b_cancel)
        btn_row.addWidget(b_ok)
        lay.addLayout(btn_row)

        self._refill()

    def _get_icon(self, code: str) -> QIcon:
        ic = self._icon_cache.get(code)
        if ic is None:
            ic = self._icon_builder(code)
            self._icon_cache[code] = ic
        return ic

    def _refill(self) -> None:
        sel_ts = self.cmb_ts.currentData()
        q = self.ed_search.text().strip().lower()
        self.list_w.clear()
        shown = 0
        for it in self._candidates:
            if sel_ts != "__ALL__" and not q and it.get("tileset_cn") != sel_ts:
                continue
            code = it["id"]
            name = it["name"]
            ts_cn = it.get("tileset_cn", "")
            if q and (q not in name.lower()) and (q not in code.lower()) and (q not in ts_cn.lower()):
                continue
            row_txt = f"{name} ({code})   ·   {ts_cn}"
            li = QListWidgetItem(self._get_icon(code), row_txt)
            li.setData(Qt.ItemDataRole.UserRole, code)
            li.setToolTip(f"{name} ({code})\n图块集: {ts_cn}\n路径: {it.get('blp', '')}")
            self.list_w.addItem(li)
            shown += 1
        if self.list_w.count() > 0:
            self.list_w.setCurrentRow(0)
        self.lbl_hint.setText(f"共 {shown} 种可选原版地表（已自动过滤 36 个内部悬崖专用格）")

    def _accept_current(self) -> None:
        it = self.list_w.currentItem()
        if it is None:
            return
        self.picked_code = str(it.data(Qt.ItemDataRole.UserRole) or "")
        if self.picked_code:
            self.accept()


class TerrainAIBridgeDialog(QDialog):
    """地形编辑器外部 AI 联动控制面板（本地 HTTP 桥接 + MCP Server 一键配置 + AI 操作日志）。"""

    def __init__(
        self,
        *,
        is_running_fn: Callable[[], bool],
        get_port_fn: Callable[[], int],
        get_conflict_ports_fn: Callable[[], Dict[int, str]],
        get_project_info_fn: Callable[[], Tuple[str, str]],
        get_history_fn: Callable[[], List[str]],
        on_start: Callable[[int], Tuple[bool, str]],
        on_stop: Callable[[], None],
        on_undo: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._is_running_fn = is_running_fn
        self._get_port_fn = get_port_fn
        self._get_conflict_ports_fn = get_conflict_ports_fn
        self._get_project_info_fn = get_project_info_fn
        self._get_history_fn = get_history_fn
        self._on_start = on_start
        self._on_stop = on_stop
        self._on_undo = on_undo

        self.setWindowTitle("🤖 地形编辑器 · 外部 AI 联动桥接 (HTTP + MCP)")
        self.resize(660, 560)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        intro = QLabel(
            "开启后，外部 AI 助手（Antigravity / Cursor / Claude Code / Codex）可通过标准 MCP Server 或本地 HTTP "
            "实时读取地形结构、生成地貌/水域/装饰物/单位/区域、执行通行连通性审计并截取 3D 与俯视验收图；"
            "所有批量修改均支持在编辑器内 Ctrl+Z 一键撤销。"
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color:#94A3B8; font-size:12px;")
        lay.addWidget(intro)

        # 状态与端口控制行
        ctrl = QHBoxLayout()
        ctrl.setSpacing(8)
        self.lbl_status = QLabel()
        self.lbl_status.setStyleSheet("font-weight:700; font-size:13px;")
        ctrl.addWidget(self.lbl_status)
        ctrl.addStretch(1)

        ctrl.addWidget(QLabel("本地端口:"))
        self.sp_port = QSpinBox()
        self.sp_port.setRange(1024, 65535)
        self.sp_port.setValue(int(get_port_fn()))
        self.sp_port.setFixedWidth(86)
        self.sp_port.setToolTip("仅监听本机 127.0.0.1；默认 15680，避免与魔兽联调端口 15679 及 debugpy 5678 冲突")
        self.sp_port.valueChanged.connect(self._on_port_changed)
        ctrl.addWidget(self.sp_port)

        self.btn_toggle = QPushButton()
        self.btn_toggle.setFixedHeight(30)
        self.btn_toggle.clicked.connect(self._on_toggle)
        ctrl.addWidget(self.btn_toggle)
        lay.addLayout(ctrl)

        self.lbl_port_warn = QLabel("")
        self.lbl_port_warn.setWordWrap(True)
        self.lbl_port_warn.setStyleSheet("color:#F59E0B; font-size:11px;")
        self.lbl_port_warn.hide()
        lay.addWidget(self.lbl_port_warn)

        # MCP 配置 / 提示词标签页
        self.tabs = QTabWidget()

        tab_mcp = QWidget()
        t1 = QVBoxLayout(tab_mcp)
        t1.setContentsMargins(8, 8, 8, 8)
        t1.setSpacing(6)
        t1_desc = QLabel("将以下 JSON 粘贴至 Antigravity / Cursor / Claude Code / Codex 的 MCP 配置文件即可直连（未开地编时自动离线改图）：")
        t1_desc.setWordWrap(True)
        t1_desc.setStyleSheet("color:#94A3B8; font-size:11px;")
        t1.addWidget(t1_desc)
        self.ed_mcp = QPlainTextEdit()
        self.ed_mcp.setReadOnly(True)
        self.ed_mcp.setStyleSheet("font-family: Consolas, monospace; font-size: 12px;")
        t1.addWidget(self.ed_mcp, 1)
        r_mcp = QHBoxLayout()
        r_mcp.addStretch(1)
        b_copy_mcp = QPushButton("📋 复制 MCP 配置 JSON")
        b_copy_mcp.clicked.connect(lambda: self._copy_text(self.ed_mcp.toPlainText(), "已复制 MCP 配置 JSON"))
        r_mcp.addWidget(b_copy_mcp)
        t1.addLayout(r_mcp)
        self.tabs.addTab(tab_mcp, "MCP Server 配置（推荐）")

        tab_prompt = QWidget()
        t2 = QVBoxLayout(tab_prompt)
        t2.setContentsMargins(8, 8, 8, 8)
        t2.setSpacing(6)
        t2_desc = QLabel("若暂不配置 MCP，可直接复制以下联动提示词发给外部 AI 聊天窗口，让它通过本地 HTTP / CLI 操控当前地编：")
        t2_desc.setWordWrap(True)
        t2_desc.setStyleSheet("color:#94A3B8; font-size:11px;")
        t2.addWidget(t2_desc)
        self.ed_prompt = QPlainTextEdit()
        self.ed_prompt.setReadOnly(True)
        self.ed_prompt.setStyleSheet("font-family: Consolas, monospace; font-size: 12px;")
        t2.addWidget(self.ed_prompt, 1)
        r_pr = QHBoxLayout()
        r_pr.addStretch(1)
        b_copy_pr = QPushButton("📋 复制 AI 提示词")
        b_copy_pr.clicked.connect(lambda: self._copy_text(self.ed_prompt.toPlainText(), "已复制 AI 联动提示词"))
        r_pr.addWidget(b_copy_pr)
        t2.addLayout(r_pr)
        self.tabs.addTab(tab_prompt, "对话提示词 / HTTP API")

        lay.addWidget(self.tabs, 1)

        # 最近 AI 操作日志
        log_hdr = QHBoxLayout()
        log_hdr.addWidget(QLabel("最近 AI 联动记录:"))
        log_hdr.addStretch(1)
        b_ref = QPushButton("🔄 刷新")
        b_ref.clicked.connect(self._refresh_ui)
        b_undo = QPushButton("↶ 撤销上一步 AI 操作")
        b_undo.clicked.connect(self._on_undo_clicked)
        log_hdr.addWidget(b_ref)
        log_hdr.addWidget(b_undo)
        lay.addLayout(log_hdr)

        self.ed_log = QPlainTextEdit()
        self.ed_log.setReadOnly(True)
        self.ed_log.setFixedHeight(105)
        self.ed_log.setPlaceholderText("尚未收到外部 AI 操作请求...")
        self.ed_log.setStyleSheet("font-family: Consolas, monospace; font-size: 11px;")
        lay.addWidget(self.ed_log)

        bot = QHBoxLayout()
        self.lbl_copy_tip = QLabel("")
        self.lbl_copy_tip.setStyleSheet("color:#10B981; font-size:12px;")
        bot.addWidget(self.lbl_copy_tip)
        bot.addStretch(1)
        b_close = QPushButton("关闭")
        b_close.clicked.connect(self.accept)
        bot.addWidget(b_close)
        lay.addLayout(bot)

        self._refresh_ui()

    def _on_port_changed(self, _val: int) -> None:
        self._refresh_snippets()
        self._check_port_warning()

    def _check_port_warning(self) -> Optional[str]:
        port = int(self.sp_port.value())
        conflicts = self._get_conflict_ports_fn() or {}
        reason = conflicts.get(port)
        if reason:
            msg = f"⚠ 端口 {port} 已被「{reason}」占用或保留，请改用其他端口（推荐 15680）。"
            self.lbl_port_warn.setText(msg)
            self.lbl_port_warn.show()
            return msg
        self.lbl_port_warn.hide()
        return None

    def _refresh_snippets(self) -> None:
        port = int(self.sp_port.value())
        proj_dir, map_name = self._get_project_info_fn()
        self.ed_mcp.setPlainText(build_mcp_config_snippet(port=port, project_dir=proj_dir, map_name=map_name))
        self.ed_prompt.setPlainText(build_ai_prompt_guide(port=port, project_dir=proj_dir, map_name=map_name))

    def _refresh_ui(self) -> None:
        running = self._is_running_fn()
        cur_port = int(self._get_port_fn())
        if running:
            self.sp_port.blockSignals(True)
            self.sp_port.setValue(cur_port)
            self.sp_port.blockSignals(False)
            self.sp_port.setEnabled(False)
            self.lbl_status.setText(f"● 运行中  http://127.0.0.1:{cur_port}")
            self.lbl_status.setStyleSheet("color:#10B981; font-weight:700; font-size:13px;")
            self.btn_toggle.setText("■ 停止 AI 联动")
            self.btn_toggle.setProperty("accent", "red")
        else:
            self.sp_port.setEnabled(True)
            self.lbl_status.setText("○ 未开启（外部 MCP 仍可离线直改磁盘）")
            self.lbl_status.setStyleSheet("color:#94A3B8; font-weight:700; font-size:13px;")
            self.btn_toggle.setText("▶ 开启 AI 联动")
            self.btn_toggle.setProperty("accent", "green")
        self.btn_toggle.style().unpolish(self.btn_toggle)
        self.btn_toggle.style().polish(self.btn_toggle)
        self._refresh_snippets()
        self._check_port_warning()
        hist = self._get_history_fn() or []
        self.ed_log.setPlainText("\n".join(hist[-30:]))

    def _on_toggle(self) -> None:
        if self._is_running_fn():
            self._on_stop()
            self._refresh_ui()
            return
        warn = self._check_port_warning()
        if warn:
            QMessageBox.warning(self, "端口冲突", warn)
            return
        ok, msg = self._on_start(int(self.sp_port.value()))
        if not ok:
            QMessageBox.warning(self, "启动失败", msg)
        else:
            self.lbl_copy_tip.setText(f"✓ {msg}")
        self._refresh_ui()

    def _on_undo_clicked(self) -> None:
        self._on_undo()
        self.lbl_copy_tip.setText("✓ 已撤销上一步地形操作")
        self._refresh_ui()

    def _copy_text(self, text: str, tip: str) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        self.lbl_copy_tip.setText(f"✓ {tip}")
