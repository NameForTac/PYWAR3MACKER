"""地形编辑器纹理预设、多选批量替换与整套风格主题弹窗模块。"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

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
        chosen = menu.exec(self.cursor().pos())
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
