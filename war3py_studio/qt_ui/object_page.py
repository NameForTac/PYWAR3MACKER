"""Qt6 原生物编编辑器页面（7大分类、详表/批量表格双视图、数值类型严格校验、魔兽富文本预览与全局秒搜）。"""

from __future__ import annotations

import copy
import csv
import json
import math
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QFileSystemWatcher, QPoint, QRegularExpression, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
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
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import StudioConfig
from ..object_editor.store import (
    COMMON_FIELDS,
    OBJECT_CATEGORIES,
    OBJECT_SUBCATEGORIES,
    ObjectEntry,
    format_lni_value,
    generate_slk_object_id,
    get_object_subtags,
    get_primary_subcat_label,
    load_base_templates,
    load_map_objects,
    save_map_objects,
    unquote_lni_value,
    validate_slk_object_id,
)
from .theme import get_app_qicon

_WAR3_COLOR_RE = re.compile(r"\|c[0-9a-fA-F]{8}|\|r|\|n", re.IGNORECASE)

# 严格枚举下拉表：防止乱填非法字符串导致魔兽/w3x2lni 崩溃
_FIELD_ENUMS: Dict[str, List[Tuple[str, str]]] = {
    "defType": [
        ("small", "轻甲 (small)"),
        ("medium", "中甲 (medium)"),
        ("large", "重甲 (large)"),
        ("fort", "城甲 (fort)"),
        ("normal", "普通 (normal)"),
        ("hero", "英雄 (hero)"),
        ("divine", "神圣 (divine)"),
        ("none", "无甲 (none)"),
    ],
    "atkType1": [
        ("normal", "普通 (normal)"),
        ("pierce", "穿刺 (pierce)"),
        ("siege", "攻城 (siege)"),
        ("magic", "魔法 (magic)"),
        ("chaos", "混乱 (chaos)"),
        ("spells", "法术 (spells)"),
        ("hero", "英雄 (hero)"),
        ("unknown", "无攻击 (unknown)"),
    ],
    "Primary": [
        ("STR", "力量 (STR)"),
        ("AGI", "敏捷 (AGI)"),
        ("INT", "智力 (INT)"),
        ("", "无 (非英雄)"),
    ],
    "race": [
        ("human", "人族 (human)"),
        ("orc", "兽族 (orc)"),
        ("nightelf", "暗夜精灵 (nightelf)"),
        ("undead", "不死族 (undead)"),
        ("creeps", "中立生物 (creeps)"),
        ("demon", "恶魔 (demon)"),
        ("critter", "小动物 (critter)"),
        ("commoner", "平民 (commoner)"),
        ("other", "其他 (other)"),
    ],
    "class": [
        ("Permanent", "永久 (Permanent)"),
        ("Charged", "充能/消耗 (Charged)"),
        ("PowerUp", "即时强化 (PowerUp)"),
        ("Artifact", "神器 (Artifact)"),
        ("Purchasable", "可购买 (Purchasable)"),
        ("Campaign", "战役 (Campaign)"),
        ("Miscellaneous", "杂项 (Miscellaneous)"),
    ],
    "Targetattach": [
        ("origin", "脚底 (origin)"),
        ("overhead", "头顶 (overhead)"),
        ("chest", "胸部 (chest)"),
        ("head", "头部 (head)"),
        ("hand,left", "左手 (hand,left)"),
        ("hand,right", "右手 (hand,right)"),
        ("weapon", "武器 (weapon)"),
        ("", "无"),
    ],
    "Buttonpos_1": [("0", "第 1 列 (0)"), ("1", "第 2 列 (1)"), ("2", "第 3 列 (2)"), ("3", "第 4 列 (3)")],
    "Buttonpos_2": [("0", "第 1 行 (0)"), ("1", "第 2 行 (1)"), ("2", "第 3 行 (2)")],
    "usable": [("0", "否 (0)"), ("1", "是 (1)")],
    "perishable": [("0", "否 (0)"), ("1", "是 (1)")],
    "droppable": [("0", "否 (0)"), ("1", "是 (1)")],
    "sellable": [("0", "否 (0)"), ("1", "是 (1)")],
    "hero": [("0", "否 (0)"), ("1", "是 (1)")],
    "item": [("0", "否 (0)"), ("1", "是 (1)")],
    "walkable": [("0", "不可行走 (0)"), ("1", "可行走 (1)")],
    "armor": [
        ("Wood", "木材 (Wood)"),
        ("Stone", "石头 (Stone)"),
        ("Metal", "金属 (Metal)"),
        ("Flesh", "血肉 (Flesh)"),
        ("Ethereal", "虚无 (Ethereal)"),
    ],
    "onCliffs": [("0", "否 (0)"), ("1", "是 (1)")],
    "onWater": [("0", "否 (0)"), ("1", "是 (1)")],
    "selectable": [("0", "否 (0)"), ("1", "是 (1)")],
    "floats": [("0", "否 (0)"), ("1", "是 (1)")],
    "showInFog": [("0", "否 (0)"), ("1", "是 (1)")],
    "animInFog": [("0", "否 (0)"), ("1", "是 (1)")],
    "fogVis": [("0", "否 (0)"), ("1", "是 (1)")],
    "showInMM": [("0", "否 (0)"), ("1", "是 (1)")],
    "useMMColor": [("0", "否 (0)"), ("1", "是 (1)")],
    "canPlaceRandScale": [("0", "否 (0)"), ("1", "是 (1)")],
    "canPlaceDead": [("0", "否 (0)"), ("1", "是 (1)")],
    "fatLOS": [("0", "否 (0)"), ("1", "是 (1)")],
    "lightweight": [("0", "否 (0)"), ("1", "是 (1)")],
    "useClickHelper": [("0", "否 (0)"), ("1", "是 (1)")],
    "ignoreModelClick": [("0", "否 (0)"), ("1", "是 (1)")],
    "tilesetSpecific": [("0", "否 (0)"), ("1", "是 (1)")],
    "UserList": [("0", "否 (0)"), ("1", "是 (1)")],
}

# 按分类区分的枚举表（如 category 在可破坏物与装饰物下含义不同，shadow 在装饰物为 0/1）
_FIELD_ENUMS_BY_CAT: Dict[Tuple[str, str], List[Tuple[str, str]]] = {
    ("destructable", "category"): [
        ("D", "树木/可破坏物 (D)"),
        ("B", "桥/斜坡 (B)"),
        ("P", "路径阻挡器 (P)"),
    ],
    ("doodad", "category"): [
        ("O", "道具 (O)"),
        ("S", "建筑/结构 (S)"),
        ("E", "环境 (E)"),
        ("Z", "悬崖/地形 (Z)"),
        ("W", "水面 (W)"),
        ("C", "电影/特殊 (C)"),
    ],
    ("doodad", "shadow"): [
        ("0", "否 (0)"),
        ("1", "是 (1)"),
    ],
}

# 数值合法上下界：防止负数血量、0秒攻击间隔、超速等越界值
_FIELD_RANGES: Dict[str, Tuple[float, float]] = {
    "HP": (1, 10000000),
    "manaN": (0, 10000000),
    "mana0": (0, 10000000),
    "spd": (0, 522),
    "cool1": (0.05, 3600.0),
    "rangeN1": (0, 20000),
    "dice1": (0, 100),
    "sides1": (0, 100),
    "goldcost": (0, 10000000),
    "lumbercost": (0, 10000000),
    "goldbase": (0, 10000000),
    "lumberbase": (0, 10000000),
    "timebase": (0, 36000),
    "uses": (0, 10000),
    "Level": (0, 100),
    "levels": (1, 100),
    "maxlevel": (1, 100),
    "modelScale": (0.05, 20.0),
    "scale": (0.05, 20.0),
    "defScale": (0.05, 20.0),
    "minScale": (0.05, 20.0),
    "maxScale": (0.05, 20.0),
    "collision": (0.0, 512.0),
    "STR": (0, 10000),
    "AGI": (0, 10000),
    "INT": (0, 10000),
    "STRplus": (0.0, 1000.0),
    "AGIplus": (0.0, 1000.0),
    "INTplus": (0.0, 1000.0),
    "numVar": (1, 20),
    "colorR": (0, 255),
    "colorG": (0, 255),
    "colorB": (0, 255),
    "MMRed": (0, 255),
    "MMGreen": (0, 255),
    "MMBlue": (0, 255),
    "fixedRot": (-1.0, 360.0),
    "maxPitch": (-360.0, 360.0),
    "maxRoll": (-360.0, 360.0),
    "flyH": (-1000.0, 5000.0),
    "occH": (0.0, 5000.0),
    "selSize": (0.0, 5000.0),
    "selcircsize": (0.0, 5000.0),
    "radius": (0.0, 5000.0),
    "visRadius": (0.0, 5000.0),
    "fogRadius": (0.0, 5000.0),
    "cliffHeight": (0, 10),
    "buildTime": (0, 1000000),
    "repairTime": (0, 1000000),
    "goldRep": (0, 1000000),
    "lumberRep": (0, 1000000),
    "texID": (0, 99),
}

_ASSET_FIELDS = {
    "file", "Art", "ResearchArt", "Buffart", "CasterArt", "TargetArt", "EffectArt", "Missileart",
    "pathTex", "pathTexDeath", "portraitmodel", "texFile",
}
_FOURCC_LIST_FIELDS = {"abilList", "heroAbilList"}

_GROUP_ORDER = [
    "基础与提示",
    "美术与模型",
    "战斗与属性",
    "移动与碰撞",
    "技能、科技与经济",
    "小地图显示",
]

_FIELD_GROUP_MAP: Dict[str, str] = {
    # 基础与提示
    "Name": "基础与提示", "Propernames": "基础与提示", "Tip": "基础与提示", "Ubertip": "基础与提示",
    "Description": "基础与提示", "EditorName": "基础与提示", "EditorSuffix": "基础与提示",
    "Bufftip": "基础与提示", "Buffubertip": "基础与提示",
    "Hotkey": "基础与提示", "race": "基础与提示", "class": "基础与提示", "Level": "基础与提示",
    "Buttonpos_1": "基础与提示", "Buttonpos_2": "基础与提示",
    "category": "基础与提示", "tilesets": "基础与提示", "tilesetSpecific": "基础与提示", "UserList": "基础与提示",
    # 美术与模型
    "file": "美术与模型", "Art": "美术与模型", "ResearchArt": "美术与模型", "Buffart": "美术与模型",
    "modelScale": "美术与模型", "scale": "美术与模型", "defScale": "美术与模型", "minScale": "美术与模型",
    "maxScale": "美术与模型", "canPlaceRandScale": "美术与模型", "numVar": "美术与模型",
    "texFile": "美术与模型", "texID": "美术与模型", "portraitmodel": "美术与模型", "shadow": "美术与模型",
    "fixedRot": "美术与模型", "maxPitch": "美术与模型", "maxRoll": "美术与模型",
    "colorR": "美术与模型", "colorG": "美术与模型", "colorB": "美术与模型",
    "vertR": "美术与模型", "vertG": "美术与模型", "vertB": "美术与模型",
    "flyH": "美术与模型", "occH": "美术与模型", "selSize": "美术与模型", "selcircsize": "美术与模型",
    "visRadius": "美术与模型", "showInFog": "美术与模型", "animInFog": "美术与模型",
    "lightweight": "美术与模型", "useClickHelper": "美术与模型", "ignoreModelClick": "美术与模型",
    "canPlaceDead": "美术与模型", "deathSnd": "美术与模型", "soundLoop": "美术与模型",
    "CasterArt": "美术与模型", "TargetArt": "美术与模型", "Targetattach": "美术与模型",
    "EffectArt": "美术与模型", "Missileart": "美术与模型",
    # 战斗与属性
    "HP": "战斗与属性", "regenHP": "战斗与属性", "manaN": "战斗与属性", "mana0": "战斗与属性",
    "regenMana": "战斗与属性", "def": "战斗与属性", "defType": "战斗与属性", "armor": "战斗与属性",
    "targType": "战斗与属性", "selectable": "战斗与属性", "fogVis": "战斗与属性",
    "fogRadius": "战斗与属性", "fatLOS": "战斗与属性", "radius": "战斗与属性",
    "dmgplus1": "战斗与属性", "dice1": "战斗与属性", "sides1": "战斗与属性", "cool1": "战斗与属性",
    "rangeN1": "战斗与属性", "atkType1": "战斗与属性", "Primary": "战斗与属性", "STR": "战斗与属性",
    "AGI": "战斗与属性", "INT": "战斗与属性", "STRplus": "战斗与属性", "AGIplus": "战斗与属性",
    "INTplus": "战斗与属性",
    # 移动与碰撞
    "spd": "移动与碰撞", "collision": "移动与碰撞", "pathTex": "移动与碰撞", "pathTexDeath": "移动与碰撞",
    "walkable": "移动与碰撞", "onCliffs": "移动与碰撞", "onWater": "移动与碰撞",
    "cliffHeight": "移动与碰撞", "floats": "移动与碰撞",
    # 技能、科技与经济
    "abilList": "技能、科技与经济", "heroAbilList": "技能、科技与经济", "goldcost": "技能、科技与经济",
    "lumbercost": "技能、科技与经济", "uses": "技能、科技与经济", "usable": "技能、科技与经济",
    "perishable": "技能、科技与经济", "droppable": "技能、科技与经济", "sellable": "技能、科技与经济",
    "levels": "技能、科技与经济", "hero": "技能、科技与经济", "item": "技能、科技与经济",
    "Cool": "技能、科技与经济", "Cost": "技能、科技与经济", "Rng": "技能、科技与经济",
    "Area": "技能、科技与经济", "Dur": "技能、科技与经济", "HeroDur": "技能、科技与经济",
    "targs": "技能、科技与经济", "DataA": "技能、科技与经济", "DataB": "技能、科技与经济",
    "DataC": "技能、科技与经济", "DataD": "技能、科技与经济", "maxlevel": "技能、科技与经济",
    "goldbase": "技能、科技与经济", "goldmod": "技能、科技与经济", "lumberbase": "技能、科技与经济",
    "lumbermod": "技能、科技与经济", "timebase": "技能、科技与经济",
    "buildTime": "技能、科技与经济", "repairTime": "技能、科技与经济",
    "goldRep": "技能、科技与经济", "lumberRep": "技能、科技与经济",
    # 小地图显示
    "showInMM": "小地图显示", "useMMColor": "小地图显示",
    "MMRed": "小地图显示", "MMGreen": "小地图显示", "MMBlue": "小地图显示",
}


def war3_text_to_html(text: str) -> str:
    """将魔兽3 `|cAARRGGBB...|r` / `|n` 富文本转为 Qt HTML 预览。"""
    if not text:
        return ""
    out: List[str] = []
    pos = 0
    open_span = False
    for m in _WAR3_COLOR_RE.finditer(text):
        seg = text[pos : m.start()].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        out.append(seg)
        tok = m.group(0)
        tl = tok.lower()
        if tl == "|n":
            out.append("<br>")
        elif tl == "|r":
            if open_span:
                out.append("</span>")
                open_span = False
        elif tl.startswith("|c") and len(tok) == 10:
            if open_span:
                out.append("</span>")
            rgb_hex = tok[4:10]
            out.append(f'<span style="color:#{rgb_hex};">')
            open_span = True
        pos = m.end()
    tail = text[pos:].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    out.append(tail)
    if open_span:
        out.append("</span>")
    return "".join(out)


def _format_num_display(val: str, ftype: str) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    if ftype == "float":
        try:
            f = float(s)
            txt = f"{f:.4f}".rstrip("0").rstrip(".")
            return txt if txt else "0"
        except ValueError:
            return s
    return s


class _FolderObjTree(QTreeWidget):
    """支持将物编条目拖拽到自定义文件夹或根目录的树控件。"""

    def __init__(self, on_drop_obj: Callable[[str, Optional[str]], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._on_drop_obj = on_drop_obj

    def dropEvent(self, event) -> None:
        src = self.currentItem()
        if src is None:
            event.ignore()
            return
        src_data = src.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(src_data, tuple) or src_data[0] != "obj":
            event.ignore()
            return
        obj_id = src_data[1]
        target = self.itemAt(event.position().toPoint())
        dest_folder: Optional[str] = None
        if target is not None:
            td = target.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(td, tuple) and td[0] == "folder":
                dest_folder = td[1]
            elif target.parent() is not None:
                pd = target.parent().data(0, Qt.ItemDataRole.UserRole)
                if isinstance(pd, tuple) and pd[0] == "folder":
                    dest_folder = pd[1]
        event.ignore()
        self._on_drop_obj(obj_id, dest_folder)


class _NewObjectDialog(QDialog):
    """带原版模板模糊搜索与 SLK 4 字符 ID 自动生成/校验的新建物编弹窗。"""

    def __init__(
        self,
        parent: QWidget,
        cat_key: str,
        base_templates: Dict[str, Dict[str, str]],
        existing_ids: set[str],
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("新建自定义物编")
        self.setWindowIcon(get_app_qicon())
        self.resize(520, 440)
        self._cat_key = cat_key
        self._base = base_templates
        self._existing = existing_ids
        self._base_ids = set(base_templates.keys())
        self.result_data: Optional[Tuple[str, str, str]] = None  # (new_id, parent_id, name)

        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        lay.addWidget(QLabel("1. 搜索并选择原版父模板（或直接输入 4 字符模板 ID）："))
        s_row = QHBoxLayout()
        self.cmb_tpl_subcat = QComboBox()
        for sc in OBJECT_SUBCATEGORIES.get(cat_key, ("全部",)):
            self.cmb_tpl_subcat.addItem(sc)
        self.cmb_tpl_subcat.setFixedWidth(120)
        self.cmb_tpl_subcat.currentTextChanged.connect(lambda _t: self._fill_list(self.ed_search.text()))
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("输入关键词筛选模板（如 步兵 / 圣骑士 / 树木 / 城门 / hfoo）...")
        self.ed_search.textChanged.connect(self._fill_list)
        s_row.addWidget(self.cmb_tpl_subcat)
        s_row.addWidget(self.ed_search, 1)
        lay.addLayout(s_row)

        self.lst = QListWidget()
        self.lst.currentItemChanged.connect(self._on_pick_template)
        self.lst.itemDoubleClicked.connect(lambda _it: self._on_ok())
        lay.addWidget(self.lst, 1)

        self.lbl_tpl_count = QLabel("")
        self.lbl_tpl_count.setObjectName("Muted")
        lay.addWidget(self.lbl_tpl_count)

        form = QFormLayout()
        self.ed_pid = QLineEdit()
        self.ed_pid.setMaxLength(4)
        self.ed_pid.setFont(QFont("Consolas", 10))
        self.ed_pid.textChanged.connect(self._on_pid_changed)

        id_row = QHBoxLayout()
        self.ed_nid = QLineEdit()
        self.ed_nid.setMaxLength(4)
        self.ed_nid.setFont(QFont("Consolas", 10))
        b_auto = QPushButton("自动生成 ID")
        b_auto.clicked.connect(self._regen_id)
        id_row.addWidget(self.ed_nid, 1)
        id_row.addWidget(b_auto)

        self.ed_name = QLineEdit()
        self.ed_name.setPlaceholderText("留空则继承父模板名称")

        form.addRow("父模板 ID:", self.ed_pid)
        form.addRow("新物编 ID:", id_row)
        form.addRow("物编名称:", self.ed_name)
        lay.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        b_cancel = QPushButton("取消")
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton("创建")
        b_ok.setProperty("accent", "primary")
        b_ok.clicked.connect(self._on_ok)
        btn_row.addWidget(b_cancel)
        btn_row.addWidget(b_ok)
        lay.addLayout(btn_row)

        def _tpl_display_name(tid: str, props: Dict[str, str]) -> str:
            nm = (props.get("name") or props.get("bufftip") or props.get("editorname") or tid).strip()
            suf = str(props.get("editorsuffix", "")).strip()
            if suf and suf not in nm:
                return f"{nm} {suf}"
            return nm

        self._sorted_templates = sorted(
            [
                (
                    tid,
                    _tpl_display_name(tid, props),
                    get_object_subtags(cat_key, tid, props),
                    get_primary_subcat_label(cat_key, tid, props),
                )
                for tid, props in base_templates.items()
            ],
            key=lambda t: (t[0].lower(), t[1]),
        )
        self._fill_list("")

    def _fill_list(self, q: str) -> None:
        ql = q.strip().lower()
        sub_lbl = self.cmb_tpl_subcat.currentText() if hasattr(self, "cmb_tpl_subcat") else "全部"
        self.lst.setUpdatesEnabled(False)
        self.lst.clear()
        shown = 0
        for tid, tname, tags, primary_sc in self._sorted_templates:
            if sub_lbl and sub_lbl != "全部" and sub_lbl not in tags:
                continue
            if ql and ql not in tid.lower() and ql not in tname.lower() and ql not in primary_sc.lower():
                continue
            sc_part = f"  [{primary_sc}]" if primary_sc and primary_sc != "-" else ""
            it = QListWidgetItem(f"[{tid}] {tname}{sc_part}")
            it.setData(Qt.ItemDataRole.UserRole, (tid, tname))
            self.lst.addItem(it)
            shown += 1
        self.lst.setUpdatesEnabled(True)
        if hasattr(self, "lbl_tpl_count"):
            self.lbl_tpl_count.setText(f"显示 {shown} / 共 {len(self._sorted_templates)} 个原版模板")
        if self.lst.count() > 0:
            self.lst.setCurrentRow(0)

    def _on_pick_template(self, cur: Optional[QListWidgetItem], _prev) -> None:
        if cur is None:
            return
        tid, tname = cur.data(Qt.ItemDataRole.UserRole)
        self.ed_pid.setText(tid)
        self.ed_name.setText(f"{tname} (自定义)")

    def _on_pid_changed(self, pid: str) -> None:
        if len(pid.strip()) == 4:
            self._regen_id()

    def _regen_id(self) -> None:
        pid = self.ed_pid.text().strip()
        nid = generate_slk_object_id(self._cat_key, self._existing, parent_id=pid, base_ids=self._base_ids)
        self.ed_nid.setText(nid)

    def _on_ok(self) -> None:
        pid = self.ed_pid.text().strip()
        nid = self.ed_nid.text().strip()
        name = self.ed_name.text().strip()
        if len(pid) != 4:
            QMessageBox.warning(self, "父模板 ID 无效", "父模板 ID 必须为 4 字符（如 hfoo / Hpal / AIhl）。")
            return
        err = validate_slk_object_id(self._cat_key, nid, pid, self._existing, base_ids=self._base_ids)
        if err:
            QMessageBox.warning(self, "新物编 ID 无效", err)
            return
        self.result_data = (nid, pid, name or f"自定义_{nid}")
        self.accept()


class _GlobalSearchDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        items: List[Tuple[str, str, str, str]],  # (cat_key, cat_label, obj_id, name)
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("物编全局秒搜 (Ctrl+P)")
        self.setWindowIcon(get_app_qicon())
        self.resize(540, 420)
        self._items = items
        self.picked: Optional[Tuple[str, str]] = None

        lay = QVBoxLayout(self)
        self.ed = QLineEdit()
        self.ed.setPlaceholderText("输入物编 ID 或名称关键词，回车跳转...")
        self.ed.textChanged.connect(self._filter)
        self.ed.returnPressed.connect(self._accept_current)
        lay.addWidget(self.ed)

        self.lst = QListWidget()
        self.lst.itemDoubleClicked.connect(lambda _it: self._accept_current())
        lay.addWidget(self.lst, 1)
        self._filter("")
        self.ed.setFocus()

    def _filter(self, q: str) -> None:
        ql = q.strip().lower()
        self.lst.clear()
        shown = 0
        for ck, clbl, oid, name in self._items:
            if ql and ql not in oid.lower() and ql not in name.lower() and ql not in clbl.lower():
                continue
            it = QListWidgetItem(f"[{clbl}] [{oid}] {name}")
            it.setData(Qt.ItemDataRole.UserRole, (ck, oid))
            self.lst.addItem(it)
            shown += 1
            if shown >= 200:
                break
        if self.lst.count() > 0:
            self.lst.setCurrentRow(0)

    def _accept_current(self) -> None:
        it = self.lst.currentItem()
        if it is not None:
            self.picked = it.data(Qt.ItemDataRole.UserRole)
            self.accept()


class QtObjectEditorPage(QWidget):
    def __init__(
        self,
        get_cfg: Callable[[], StudioConfig],
        on_log: Callable[[str, str], None],
        on_request_lni: Optional[Callable[[], None]] = None,
        on_saved: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.get_cfg = get_cfg
        self.on_log = on_log
        self.on_request_lni = on_request_lni
        self.on_saved = on_saved

        self._cat_key = "unit"
        self._entries: Dict[str, List[ObjectEntry]] = {}
        self._base_templates: Dict[str, Dict[str, Dict[str, str]]] = {}
        self._selected_id: Optional[str] = None
        self._selected_folder: Optional[str] = None
        self._folder_store: Dict[str, Dict[str, Dict[str, object]]] = {}  # map_name -> cat -> {folders:[], assign:{}}
        self._dirty_cats: set[str] = set()
        self._undo_stack: List[Tuple[str, List[ObjectEntry]]] = []
        self._redo_stack: List[Tuple[str, List[ObjectEntry]]] = []
        self._clipboard_fields: Dict[str, str] = {}
        self._batch_mode = False
        self._field_editors: Dict[str, QWidget] = {}
        self._field_badges: Dict[str, QLabel] = {}
        self._collapsed_groups: set[str] = set()
        self._building_form = False
        self._disk_snapshot: Dict[str, Tuple[int, int]] = {}
        self._external_conflict = False
        self._ext_retry_count = 0

        self._int_validator = QRegularExpressionValidator(QRegularExpression(r"^-?\d*$"), self)
        self._float_validator = QRegularExpressionValidator(QRegularExpression(r"^-?\d*(\.\d{0,4})?$"), self)
        self._hotkey_validator = QRegularExpressionValidator(QRegularExpression(r"^[A-Za-z0-9]?$"), self)
        self._fourcc_list_validator = QRegularExpressionValidator(QRegularExpression(r"^[A-Za-z0-9,]*$"), self)

        self._fs_watcher = QFileSystemWatcher(self)
        self._fs_watcher.fileChanged.connect(self._on_fs_event)
        self._fs_watcher.directoryChanged.connect(self._on_fs_event)

        self._ext_debounce_timer = QTimer(self)
        self._ext_debounce_timer.setSingleShot(True)
        self._ext_debounce_timer.setInterval(300)
        self._ext_debounce_timer.timeout.connect(self._check_external_changes)

        self._ext_poll_timer = QTimer(self)
        self._ext_poll_timer.setInterval(1500)
        self._ext_poll_timer.timeout.connect(self._poll_external_changes)
        self._ext_poll_timer.start()

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # ── 顶部工具栏 ───────────────────────────────────────────────────────
        bar = QFrame()
        bar.setObjectName("Card")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 7, 10, 7)
        bl.setSpacing(5)

        bl.addWidget(QLabel("物编分类:"))
        self._cat_btns: Dict[str, QPushButton] = {}
        for cat in OBJECT_CATEGORIES:
            ck, clbl = cat[0], cat[1]
            btn = QPushButton(clbl)
            btn.setCheckable(True)
            btn.setProperty("toggle", "true")
            btn.setChecked(ck == self._cat_key)
            btn.clicked.connect(lambda _=False, k=ck: self._switch_cat(k))
            bl.addWidget(btn)
            self._cat_btns[ck] = btn

        bl.addStretch(1)

        self.btn_batch = QPushButton("▦ 表格批量")
        self.btn_batch.setCheckable(True)
        self.btn_batch.setProperty("toggle", "true")
        self.btn_batch.clicked.connect(self._toggle_batch_mode)
        bl.addWidget(self.btn_batch)

        btn_gsearch = QPushButton("🔍 全局搜 (Ctrl+P)")
        btn_gsearch.clicked.connect(self.open_global_search)
        bl.addWidget(btn_gsearch)

        btn_undo = QPushButton("↶")
        btn_undo.setToolTip("撤销 (Ctrl+Z)")
        btn_undo.clicked.connect(self.undo)
        btn_redo = QPushButton("↷")
        btn_redo.setToolTip("重做 (Ctrl+Y)")
        btn_redo.clicked.connect(self.redo)
        bl.addWidget(btn_undo)
        bl.addWidget(btn_redo)

        self.btn_reload = QPushButton("🔄 刷新")
        self.btn_reload.setToolTip("从磁盘重新加载物编与文件夹配置")
        self.btn_reload.clicked.connect(self._on_manual_reload)
        bl.addWidget(self.btn_reload)

        self.btn_save = QPushButton("💾 保存 (Ctrl+S)")
        self.btn_save.setProperty("accent", "green")
        self.btn_save.clicked.connect(self.save_all)
        bl.addWidget(self.btn_save)

        self.lbl_dirty = QLabel("已同步")
        self.lbl_dirty.setStyleSheet("color:#10B981; font-weight:700;")
        bl.addWidget(self.lbl_dirty)

        root.addWidget(bar)

        # ── 无 Lni 提示条 ────────────────────────────────────────────────────
        self.warn_bar = QFrame()
        self.warn_bar.setObjectName("Card")
        wl = QHBoxLayout(self.warn_bar)
        wl.setContentsMargins(12, 8, 12, 8)
        wl.addWidget(QLabel("当前地图缺少物编工程目录（dist/maps/<图名>/objects/），请先选择项目或执行「解包地图 (JSON)」。"))
        wl.addStretch(1)
        if self.on_request_lni:
            b_lni = QPushButton("一键解包地图 (JSON)")
            b_lni.setProperty("accent", "amber")
            b_lni.clicked.connect(self.on_request_lni)
            wl.addWidget(b_lni)
        self.warn_bar.hide()
        root.addWidget(self.warn_bar)

        # ── 外部文件修改冲突提示条（本地有未保存修改且磁盘被外部改动时显示）──
        self.ext_change_bar = QFrame()
        self.ext_change_bar.setObjectName("Card")
        self.ext_change_bar.setStyleSheet("QFrame#Card { border: 1px solid #F59E0B; }")
        el = QHBoxLayout(self.ext_change_bar)
        el.setContentsMargins(12, 8, 12, 8)
        self.lbl_ext_change = QLabel("⚠ 检测到磁盘上的物编文件已被外部修改，但当前有未保存的本地编辑。")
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

        # ── 主体：详情视图 / 表格批量视图切换 ────────────────────────────────
        self.view_stack = QStackedWidget()
        root.addWidget(self.view_stack, 1)

        # View 0: 左右分栏详情视图
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.view_stack.addWidget(splitter)

        # 左侧列表卡
        left_card = QFrame()
        left_card.setObjectName("Card")
        ll = QVBoxLayout(left_card)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(6)

        act_row = QHBoxLayout()
        b_new = QPushButton("＋ 新建")
        b_new.setProperty("accent", "primary")
        b_new.clicked.connect(self._on_new_object)
        b_fld = QPushButton("📁 文件夹")
        b_fld.setToolTip("新建物编分类文件夹")
        b_fld.clicked.connect(self._on_new_folder)
        b_dup = QPushButton("📋 复制")
        b_dup.clicked.connect(self._on_clone_object)
        b_del = QPushButton("🗑 删除")
        b_del.setProperty("accent", "red")
        b_del.clicked.connect(self._on_delete_object)
        act_row.addWidget(b_new)
        act_row.addWidget(b_fld)
        act_row.addWidget(b_dup)
        act_row.addWidget(b_del)
        ll.addLayout(act_row)

        flt_row = QHBoxLayout()
        self.cmb_subcat = QComboBox()
        self.cmb_subcat.currentTextChanged.connect(self._refresh_list)
        self.ed_filter = QLineEdit()
        self.ed_filter.setPlaceholderText("筛选 ID / 名称...")
        self.ed_filter.textChanged.connect(self._refresh_list)
        flt_row.addWidget(self.cmb_subcat, 1)
        flt_row.addWidget(self.ed_filter, 2)
        ll.addLayout(flt_row)

        self.obj_tree = _FolderObjTree(self._on_drop_object_to_folder)
        self.obj_tree.setHeaderLabels(["ID", "名称", "子分类", "父模板"])
        self.obj_tree.setAlternatingRowColors(True)
        self.obj_tree.setRootIsDecorated(True)
        self.obj_tree.setIndentation(16)
        self.obj_tree.setDragEnabled(True)
        self.obj_tree.setAcceptDrops(True)
        self.obj_tree.setDropIndicatorShown(True)
        self.obj_tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.obj_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.obj_tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self.obj_tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.obj_tree.setColumnWidth(0, 82)
        self.obj_tree.setColumnWidth(2, 86)
        self.obj_tree.setColumnWidth(3, 58)
        self.obj_tree.currentItemChanged.connect(self._on_tree_selected)
        ll.addWidget(self.obj_tree, 1)

        self.lbl_count = QLabel("共 0 条物编")
        self.lbl_count.setObjectName("Muted")
        ll.addWidget(self.lbl_count)
        splitter.addWidget(left_card)

        # 右侧属性卡
        right_card = QFrame()
        right_card.setObjectName("Card")
        rl = QVBoxLayout(right_card)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(8)

        head = QHBoxLayout()
        self.lbl_obj_title = QLabel("请选择左侧物编条目")
        self.lbl_obj_title.setObjectName("SectionTitle")
        btn_cp = QPushButton("复制属性")
        btn_cp.clicked.connect(self._copy_fields)
        btn_ps = QPushButton("粘贴属性")
        btn_ps.clicked.connect(self._paste_fields)
        head.addWidget(self.lbl_obj_title, 1)
        head.addWidget(btn_cp)
        head.addWidget(btn_ps)
        rl.addLayout(head)

        self.prop_tabs = QTabWidget()
        rl.addWidget(self.prop_tabs, 1)

        # Tab 1: 常用属性
        common_tab = QWidget()
        cl = QVBoxLayout(common_tab)
        cl.setContentsMargins(8, 8, 8, 8)
        cl.setSpacing(6)

        pf_row = QHBoxLayout()
        self.ed_prop_search = QLineEdit()
        self.ed_prop_search.setPlaceholderText("🔍 搜属性名或字段 Key...")
        self.ed_prop_search.textChanged.connect(self._rebuild_prop_form)
        self.chk_diff_only = QCheckBox("仅看已修改 (Diff)")
        self.chk_diff_only.toggled.connect(self._rebuild_prop_form)
        pf_row.addWidget(self.ed_prop_search, 1)
        pf_row.addWidget(self.chk_diff_only)
        cl.addLayout(pf_row)

        self.prop_scroll = QScrollArea()
        self.prop_scroll.setWidgetResizable(True)
        self.prop_container = QWidget()
        self.prop_vbox = QVBoxLayout(self.prop_container)
        self.prop_vbox.setContentsMargins(2, 2, 6, 4)
        self.prop_vbox.setSpacing(6)
        self.prop_scroll.setWidget(self.prop_container)
        cl.addWidget(self.prop_scroll, 1)

        # 魔兽富文本实时预览区
        self.tip_preview = QTextBrowser()
        self.tip_preview.setMaximumHeight(82)
        self.tip_preview.setPlaceholderText("魔兽富文本提示预览 (Tip / Ubertip)")
        cl.addWidget(self.tip_preview)
        self.prop_tabs.addTab(common_tab, "常用属性")

        # Tab 2: 全部 Lni 原始字段
        raw_tab = QWidget()
        rwl = QVBoxLayout(raw_tab)
        rwl.setContentsMargins(8, 8, 8, 8)
        rw_bar = QHBoxLayout()
        b_add_f = QPushButton("＋ 新增原始字段")
        b_add_f.clicked.connect(self._add_raw_field)
        b_del_f = QPushButton("🗑 删除选中字段")
        b_del_f.clicked.connect(self._del_raw_field)
        rw_bar.addWidget(b_add_f)
        rw_bar.addWidget(b_del_f)
        rw_bar.addStretch(1)
        rwl.addLayout(rw_bar)

        self.raw_table = QTableWidget(0, 2)
        self.raw_table.setHorizontalHeaderLabels(["字段 Key", "字段原始值"])
        self.raw_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.raw_table.setColumnWidth(0, 160)
        self.raw_table.itemChanged.connect(self._on_raw_table_changed)
        rwl.addWidget(self.raw_table, 1)
        self.prop_tabs.addTab(raw_tab, "全部 JSON 原始字段")

        splitter.addWidget(right_card)
        splitter.setSizes([380, 740])

        # View 1: 表格批量视图
        batch_card = QFrame()
        batch_card.setObjectName("Card")
        btl = QVBoxLayout(batch_card)
        btl.setContentsMargins(10, 10, 10, 10)
        btl.setSpacing(6)

        b_bar = QHBoxLayout()
        b_bar.addWidget(QLabel("批量表格编辑（直接双击单元格修改，支持 CSV 导入导出与批量数值缩放）"))
        b_bar.addStretch(1)
        b_scale = QPushButton("× 批量数值缩放")
        b_scale.clicked.connect(self._batch_scale_column)
        b_exp = QPushButton("导出 CSV")
        b_exp.clicked.connect(self._export_csv)
        b_imp = QPushButton("导入 CSV")
        b_imp.clicked.connect(self._import_csv)
        b_bar.addWidget(b_scale)
        b_bar.addWidget(b_exp)
        b_bar.addWidget(b_imp)
        btl.addLayout(b_bar)

        self.batch_table = QTableWidget(0, 0)
        self.batch_table.setAlternatingRowColors(True)
        self.batch_table.itemChanged.connect(self._on_batch_cell_changed)
        btl.addWidget(self.batch_table, 1)
        self.view_stack.addWidget(batch_card)

    # ── 数据加载、外部文件监听与刷新 ─────────────────────────────────────────
    def _watched_object_files(self) -> List[Path]:
        cfg = self.get_cfg()
        files: List[Path] = []
        if cfg.project_dir:
            files.append(cfg.project_path / ".war3py_object_folders.json")
        if cfg.project_dir and cfg.map_name:
            lni_dir = cfg.map_lni_dir
            for cat_key, _lbl, ini_name, _pref, _def_parent in OBJECT_CATEGORIES:
                files.append(lni_dir / "objects" / f"{cat_key}.json")
                files.append(lni_dir / "table" / ini_name)
        return files

    def _compute_disk_snapshot(self) -> Dict[str, Tuple[int, int]]:
        snap: Dict[str, Tuple[int, int]] = {}
        for p in self._watched_object_files():
            try:
                if p.is_file():
                    st = p.stat()
                    snap[str(p)] = (st.st_mtime_ns, st.st_size)
            except OSError:
                continue
        return snap

    def _sync_file_watcher(self) -> None:
        old_files = self._fs_watcher.files()
        if old_files:
            self._fs_watcher.removePaths(old_files)
        old_dirs = self._fs_watcher.directories()
        if old_dirs:
            self._fs_watcher.removePaths(old_dirs)

        cfg = self.get_cfg()
        watch_dirs: List[str] = []
        watch_files: List[str] = []
        if cfg.project_dir and cfg.project_path.is_dir():
            watch_dirs.append(str(cfg.project_path))
        if cfg.project_dir and cfg.map_name:
            for d in (cfg.map_lni_dir, cfg.map_lni_dir / "objects", cfg.map_lni_dir / "table"):
                if d.is_dir():
                    watch_dirs.append(str(d))
        for p in self._watched_object_files():
            if p.is_file():
                watch_files.append(str(p))

        if watch_dirs:
            self._fs_watcher.addPaths(watch_dirs)
        if watch_files:
            self._fs_watcher.addPaths(watch_files)

    def _on_fs_event(self, _path: str) -> None:
        self._ext_debounce_timer.start()

    def _poll_external_changes(self) -> None:
        if not self.isVisible():
            return
        self._check_external_changes()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._check_external_changes()

    def _json_files_ready(self, changed_paths: List[str]) -> bool:
        for ps in changed_paths:
            p = Path(ps)
            if p.suffix.lower() != ".json" or not p.is_file():
                continue
            try:
                json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                return False
        return True

    def _check_external_changes(self) -> bool:
        """检测磁盘物编文件（objects/*.json、table/*.ini、.war3py_object_folders.json）是否被外部修改。"""
        cfg = self.get_cfg()
        if not (cfg.project_dir and cfg.map_name):
            return False
        current = self._compute_disk_snapshot()
        if current == self._disk_snapshot:
            self._ext_retry_count = 0
            return False

        changed_paths = [
            k for k in (set(current.keys()) | set(self._disk_snapshot.keys()))
            if current.get(k) != self._disk_snapshot.get(k)
        ]

        # 若外部进程正写到一半导致 JSON 暂不可解析，短暂重试避免误读
        if not self._json_files_ready(changed_paths):
            if self._ext_retry_count < 5:
                self._ext_retry_count += 1
                self._ext_debounce_timer.start(400)
                return False
        self._ext_retry_count = 0

        self._sync_file_watcher()

        if not self._dirty_cats:
            self.reload(force=True)
            names = sorted({Path(p).name for p in changed_paths})
            preview = ", ".join(names[:4]) + ("..." if len(names) > 4 else "")
            self.on_log("INFO", f"检测到外部修改物编文件（{preview}），已自动重新加载。")
            if self.on_saved:
                self.on_saved()
            return True

        # 本地存在未保存修改：保护用户编辑，弹出冲突提示条
        self._external_conflict = True
        self._disk_snapshot = current
        self.ext_change_bar.show()
        self._update_dirty_label()
        self.on_log("WARN", "检测到磁盘物编文件已被外部修改，但本地存在未保存修改，请选择重新加载或谨慎保存。")
        return True

    def _on_manual_reload(self) -> None:
        if self._dirty_cats:
            ans = QMessageBox.question(
                self,
                "确认重新加载",
                "当前有未保存的本地物编修改，确定放弃本地修改并从磁盘重新加载吗？",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.reload(force=True)
        self.on_log("OK", "已从磁盘重新加载物编数据。")

    def _on_accept_external_reload(self) -> None:
        self.reload(force=True)
        self.on_log("OK", "已放弃本地未保存修改，并从磁盘重新加载物编数据。")
        if self.on_saved:
            self.on_saved()

    def _on_ignore_external_change(self) -> None:
        self.ext_change_bar.hide()

    def reload(self, force: bool = False) -> None:
        if self._dirty_cats and not force:
            return
        self._external_conflict = False
        self._ext_retry_count = 0
        self.ext_change_bar.hide()
        cfg = self.get_cfg()
        has_obj_dir = (cfg.map_lni_dir / "objects").is_dir() or (cfg.map_lni_dir / "table").is_dir()
        if not (cfg.project_dir and cfg.map_name and has_obj_dir):
            self.warn_bar.show()
            self._entries.clear()
            self._selected_id = None
            self.obj_tree.clear()
            self._disk_snapshot = self._compute_disk_snapshot()
            self._sync_file_watcher()
            self._update_dirty_label()
            return
        self.warn_bar.hide()
        self._entries.clear()
        self._dirty_cats.clear()
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._load_folders()
        self._ensure_cat_loaded(self._cat_key)
        self._refresh_subcat_combo()
        self._refresh_list()
        if self._batch_mode:
            self._populate_batch_table()
        self._disk_snapshot = self._compute_disk_snapshot()
        self._sync_file_watcher()
        self._update_dirty_label()

    # ── 自定义文件夹持久化（独立存于项目 .war3py_object_folders.json，不污染 Lni）─
    def _folders_file_path(self) -> Optional[Path]:
        cfg = self.get_cfg()
        if not cfg.project_dir:
            return None
        return cfg.project_path / ".war3py_object_folders.json"

    def _load_folders(self) -> None:
        p = self._folders_file_path()
        if p is not None and p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._folder_store = data
                    return
            except Exception as exc:
                self.on_log("WARN", f"读取物编文件夹配置失败 ({p.name}): {exc}")
        self._folder_store = {}

    def _save_folders(self) -> None:
        p = self._folders_file_path()
        if p is None:
            return
        try:
            p.write_text(json.dumps(self._folder_store, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            st = p.stat()
            self._disk_snapshot[str(p)] = (st.st_mtime_ns, st.st_size)
            if str(p) not in self._fs_watcher.files():
                self._fs_watcher.addPath(str(p))
        except Exception as exc:
            self.on_log("WARN", f"保存物编文件夹配置失败 ({p.name}): {exc}")

    def _cat_folder_data(self) -> Tuple[List[str], Dict[str, str]]:
        cfg = self.get_cfg()
        mkey = cfg.map_name or "_default"
        if not isinstance(self._folder_store, dict):
            self._folder_store = {}
        m_dict = self._folder_store.get(mkey)
        if not isinstance(m_dict, dict):
            m_dict = {}
            self._folder_store[mkey] = m_dict
        c_dict = m_dict.get(self._cat_key)
        if not isinstance(c_dict, dict):
            c_dict = {}
            m_dict[self._cat_key] = c_dict
        raw_folders = c_dict.get("folders")
        folders = [x.strip() for x in raw_folders if isinstance(x, str) and x.strip()] if isinstance(raw_folders, list) else []
        raw_assign = c_dict.get("assign")
        assign = {
            str(k): v.strip()
            for k, v in raw_assign.items()
            if isinstance(v, str) and v.strip()
        } if isinstance(raw_assign, dict) else {}
        c_dict["folders"] = folders
        c_dict["assign"] = assign
        return folders, assign

    def _on_new_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "新建物编文件夹", "请输入文件夹名称（如 BOSS / 小怪 / 装备 / 技能组）:")
        if not ok or not name.strip():
            return
        fname = name.strip()
        folders, _assign = self._cat_folder_data()
        if fname in folders:
            QMessageBox.information(self, "提示", f"文件夹「{fname}」已存在。")
            return
        folders.append(fname)
        self._save_folders()
        self._refresh_list()

    def _rename_folder(self, old_name: str) -> None:
        new_name, ok = QInputDialog.getText(self, "重命名文件夹", "请输入新文件夹名称:", text=old_name)
        if not ok or not new_name.strip() or new_name.strip() == old_name:
            return
        nn = new_name.strip()
        folders, assign = self._cat_folder_data()
        if nn in folders:
            QMessageBox.warning(self, "名称冲突", f"文件夹「{nn}」已存在。")
            return
        folders[folders.index(old_name)] = nn
        for oid, fn in list(assign.items()):
            if fn == old_name:
                assign[oid] = nn
        self._save_folders()
        self._refresh_list()

    def _delete_folder(self, fname: str) -> None:
        if QMessageBox.question(
            self, "删除文件夹", f"确定删除文件夹「{fname}」吗？\n（文件夹内的物编会安全移回根目录，不会被删除）"
        ) != QMessageBox.StandardButton.Yes:
            return
        folders, assign = self._cat_folder_data()
        if fname in folders:
            folders.remove(fname)
        for oid, fn in list(assign.items()):
            if fn == fname:
                assign.pop(oid, None)
        self._save_folders()
        self._refresh_list()

    def _on_drop_object_to_folder(self, obj_id: str, dest_folder: Optional[str]) -> None:
        folders, assign = self._cat_folder_data()
        if dest_folder is None:
            assign.pop(obj_id, None)
        elif dest_folder in folders:
            assign[obj_id] = dest_folder
        self._save_folders()
        self._selected_id = obj_id
        self._refresh_list()

    def _on_tree_context_menu(self, pos: QPoint) -> None:
        item = self.obj_tree.itemAt(pos)
        menu = QMenu(self)
        folders, _assign = self._cat_folder_data()

        if item is not None:
            ud = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(ud, tuple) and ud[0] == "folder":
                fname = ud[1]
                act_new_in = menu.addAction(f"＋ 在「{fname}」中新建物编")
                act_ren = menu.addAction("✏ 重命名文件夹")
                act_del = menu.addAction("🗑 删除文件夹（保留内部物编）")
                act = menu.exec(self.obj_tree.viewport().mapToGlobal(pos))
                if act == act_new_in:
                    self._selected_folder = fname
                    self._on_new_object()
                elif act == act_ren:
                    self._rename_folder(fname)
                elif act == act_del:
                    self._delete_folder(fname)
                return
            elif isinstance(ud, tuple) and ud[0] == "obj":
                oid = ud[1]
                sub = menu.addMenu("📁 移动到文件夹")
                act_root = sub.addAction("（移回根目录）")
                fld_acts = {sub.addAction(f"📁 {fn}"): fn for fn in folders}
                menu.addSeparator()
                act_dup = menu.addAction("📋 复制物编")
                act_del = menu.addAction("🗑 删除物编")
                act = menu.exec(self.obj_tree.viewport().mapToGlobal(pos))
                if act == act_root:
                    self._on_drop_object_to_folder(oid, None)
                elif act in fld_acts:
                    self._on_drop_object_to_folder(oid, fld_acts[act])
                elif act == act_dup:
                    self._selected_id = oid
                    self._on_clone_object()
                elif act == act_del:
                    self._selected_id = oid
                    self._on_delete_object()
                return

        act_nf = menu.addAction("📁 新建文件夹")
        act_no = menu.addAction("＋ 新建物编")
        act = menu.exec(self.obj_tree.viewport().mapToGlobal(pos))
        if act == act_nf:
            self._on_new_folder()
        elif act == act_no:
            self._selected_folder = None
            self._on_new_object()

    def _ensure_cat_loaded(self, cat_key: str) -> None:
        cfg = self.get_cfg()
        if cat_key not in self._base_templates:
            self._base_templates[cat_key] = load_base_templates(cfg.tools_path, cat_key)
        if cat_key not in self._entries:
            self._entries[cat_key] = load_map_objects(cfg.map_lni_dir, cat_key)

    def _switch_cat(self, cat_key: str) -> None:
        self._cat_key = cat_key
        for k, b in self._cat_btns.items():
            b.setChecked(k == cat_key)
        self._ensure_cat_loaded(cat_key)
        self._selected_id = None
        self._refresh_subcat_combo()
        self._refresh_list()
        if self._batch_mode:
            self._populate_batch_table()

    def _refresh_subcat_combo(self) -> None:
        self.cmb_subcat.blockSignals(True)
        self.cmb_subcat.clear()
        subs = OBJECT_SUBCATEGORIES.get(self._cat_key, ("全部",))
        if not subs or subs[0] != "全部":
            self.cmb_subcat.addItem("全部")
        for sc in subs:
            self.cmb_subcat.addItem(sc)
        self.cmb_subcat.blockSignals(False)

    def _refresh_list(self) -> None:
        entries = self._entries.get(self._cat_key, [])
        base = self._base_templates.get(self._cat_key, {})
        q = self.ed_filter.text().strip().lower()
        sub_lbl = self.cmb_subcat.currentText()
        sub_key = None if (not sub_lbl or sub_lbl == "全部") else sub_lbl

        folders, assign = self._cat_folder_data()
        self.obj_tree.blockSignals(True)
        self.obj_tree.clear()

        folder_items: Dict[str, QTreeWidgetItem] = {}
        folder_counts: Dict[str, int] = {fn: 0 for fn in folders}
        for fn in folders:
            fit = QTreeWidgetItem([f"📁 {fn}", "", "文件夹", ""])
            fit.setData(0, Qt.ItemDataRole.UserRole, ("folder", fn))
            fit.setFlags(fit.flags() & ~Qt.ItemFlag.ItemIsDragEnabled)
            fnt = fit.font(0)
            fnt.setBold(True)
            fit.setFont(0, fnt)
            fit.setForeground(0, QColor("#FBBF24"))
            self.obj_tree.addTopLevelItem(fit)
            fit.setExpanded(True)
            folder_items[fn] = fit

        shown = 0
        sel_item = None
        first_obj_item = None
        for e in entries:
            dname = e.display_name(base)
            p_props = dict(base.get(e.parent_id, {}))
            for _ck in ("category", "race", "class", "isbldg", "hero", "item", "file"):
                _rv = e.get_raw(_ck)
                if _rv is not None:
                    p_props[_ck] = unquote_lni_value(_rv)
            if sub_key and sub_key not in get_object_subtags(self._cat_key, e.obj_id, p_props):
                continue
            if q and q not in e.obj_id.lower() and q not in dname.lower() and q not in e.parent_id.lower():
                continue
            sc_lbl = get_primary_subcat_label(self._cat_key, e.obj_id, p_props)
            it = QTreeWidgetItem([e.obj_id, dname, sc_lbl, e.parent_id])
            it.setData(0, Qt.ItemDataRole.UserRole, ("obj", e.obj_id))
            fn = assign.get(e.obj_id)
            if fn and fn in folder_items:
                folder_items[fn].addChild(it)
                folder_counts[fn] += 1
            else:
                self.obj_tree.addTopLevelItem(it)
            if first_obj_item is None:
                first_obj_item = it
            if e.obj_id == self._selected_id:
                sel_item = it
            shown += 1

        for fn, fit in folder_items.items():
            fit.setText(1, f"({folder_counts[fn]} 项)")

        self.obj_tree.blockSignals(False)
        self.lbl_count.setText(f"显示 {shown} / 共 {len(entries)} 条物编 · {len(folders)} 个文件夹")
        if sel_item is not None:
            self.obj_tree.setCurrentItem(sel_item)
        elif first_obj_item is not None:
            self.obj_tree.setCurrentItem(first_obj_item)
        else:
            self._selected_id = None
            self._rebuild_prop_form()

    def _current_entry(self) -> Optional[ObjectEntry]:
        if not self._selected_id:
            return None
        for e in self._entries.get(self._cat_key, []):
            if e.obj_id == self._selected_id:
                return e
        return None

    def _on_tree_selected(self, cur: Optional[QTreeWidgetItem], _prev) -> None:
        if cur is None:
            self._selected_id = None
            self._selected_folder = None
        else:
            ud = cur.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(ud, tuple) and ud[0] == "obj":
                self._selected_id = ud[1]
                par = cur.parent()
                pd = par.data(0, Qt.ItemDataRole.UserRole) if par is not None else None
                self._selected_folder = pd[1] if (isinstance(pd, tuple) and pd[0] == "folder") else None
            elif isinstance(ud, tuple) and ud[0] == "folder":
                self._selected_folder = ud[1]
                return
            else:
                self._selected_id = None
        self._rebuild_prop_form()
        self._rebuild_raw_table()

    # ── 右侧属性表单（分区折叠 + 严格枚举防呆 + 数值上下界与 4 位小数校验）──────
    def _clear_prop_vbox(self) -> None:
        while self.prop_vbox.count():
            it = self.prop_vbox.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def _toggle_group(self, gname: str) -> None:
        if gname in self._collapsed_groups:
            self._collapsed_groups.remove(gname)
        else:
            self._collapsed_groups.add(gname)
        self._rebuild_prop_form()

    def _rebuild_prop_form(self) -> None:
        self._building_form = True
        self._clear_prop_vbox()
        self._field_editors.clear()
        self._field_badges.clear()

        entry = self._current_entry()
        if entry is None:
            self.lbl_obj_title.setText("请选择左侧物编条目")
            self.tip_preview.clear()
            self._building_form = False
            return

        base = self._base_templates.get(self._cat_key, {})
        parent_map = base.get(entry.parent_id, {})
        self.lbl_obj_title.setText(f"[{entry.obj_id}] {entry.display_name(base)}  （父模板: {entry.parent_id}）")

        q = self.ed_prop_search.text().strip().lower()
        diff_only = self.chk_diff_only.isChecked()

        # 按分组归类字段
        grouped: Dict[str, List[Tuple[str, str, str]]] = {g: [] for g in _GROUP_ORDER}
        grouped["其他属性"] = []
        for fkey, flbl, ftype in COMMON_FIELDS.get(self._cat_key, []):
            is_mod = entry.get_raw(fkey) is not None
            if diff_only and not is_mod:
                continue
            if q and q not in fkey.lower() and q not in flbl.lower():
                continue
            g = _FIELD_GROUP_MAP.get(fkey, "其他属性")
            grouped.setdefault(g, []).append((fkey, flbl, ftype))

        for gname in _GROUP_ORDER + ["其他属性"]:
            fields = grouped.get(gname, [])
            if not fields:
                continue
            mod_cnt = sum(1 for fk, _fl, _ft in fields if entry.get_raw(fk) is not None)
            collapsed = (gname in self._collapsed_groups) and (not q)
            arrow = "▶" if collapsed else "▼"
            mod_txt = f" · {mod_cnt} 已改" if mod_cnt else ""
            hdr_btn = QPushButton(f"{arrow}  {gname} ({len(fields)} 项{mod_txt})")
            hdr_btn.setStyleSheet(
                "text-align:left; font-weight:700; padding:5px 10px; border-radius:6px;"
            )
            hdr_btn.clicked.connect(lambda _=False, g=gname: self._toggle_group(g))
            self.prop_vbox.addWidget(hdr_btn)

            if collapsed:
                continue

            g_box = QWidget()
            gform = QFormLayout(g_box)
            gform.setContentsMargins(8, 4, 2, 8)
            gform.setSpacing(6)

            for fkey, flbl, ftype in fields:
                raw_val = entry.get_raw(fkey)
                is_mod = raw_val is not None
                if raw_val is not None:
                    disp = unquote_lni_value(raw_val)
                else:
                    disp = str(parent_map.get(fkey.lower(), parent_map.get(fkey, "")))
                disp = _format_num_display(disp, ftype)

                row_w = QWidget()
                rl = QHBoxLayout(row_w)
                rl.setContentsMargins(0, 0, 0, 0)
                rl.setSpacing(5)

                enum_opts = _FIELD_ENUMS_BY_CAT.get((self._cat_key, fkey)) or _FIELD_ENUMS.get(fkey)
                if enum_opts is not None:
                    cmb = QComboBox()
                    opts = enum_opts
                    matched_idx = -1
                    for idx_o, (ov, olbl) in enumerate(opts):
                        cmb.addItem(olbl, ov)
                        if ov.lower() == disp.strip().lower():
                            matched_idx = idx_o
                    if matched_idx < 0 and disp.strip():
                        cmb.addItem(f"自定义 ({disp.strip()})", disp.strip())
                        matched_idx = cmb.count() - 1
                    if matched_idx >= 0:
                        cmb.setCurrentIndex(matched_idx)
                    cmb.currentIndexChanged.connect(
                        lambda _i, k=fkey, ft=ftype, w=cmb: self._commit_enum_field(k, ft, w)
                    )
                    rl.addWidget(cmb, 1)
                    self._field_editors[fkey] = cmb
                else:
                    ed = QLineEdit(disp)
                    if fkey == "Hotkey" and ftype == "str":
                        ed.setValidator(self._hotkey_validator)
                        ed.setPlaceholderText("单字母 A-Z")
                        ed.setFont(QFont("Consolas", 10))
                    elif fkey in _FOURCC_LIST_FIELDS:
                        ed.setValidator(self._fourcc_list_validator)
                        ed.setPlaceholderText("4字符技能ID，逗号分隔，如 AHhb,AHds")
                        ed.setFont(QFont("Consolas", 10))
                    elif ftype == "int":
                        ed.setValidator(self._int_validator)
                        ed.setFont(QFont("Consolas", 10))
                        if fkey in _FIELD_RANGES:
                            lo, hi = _FIELD_RANGES[fkey]
                            ed.setToolTip(f"整数范围：{int(lo)} ~ {int(hi)}")
                    elif ftype == "float":
                        ed.setValidator(self._float_validator)
                        ed.setFont(QFont("Consolas", 10))
                        if fkey in _FIELD_RANGES:
                            lo, hi = _FIELD_RANGES[fkey]
                            ed.setToolTip(f"浮点数范围：{lo} ~ {hi}（最多 4 位小数）")
                    ed.editingFinished.connect(lambda k=fkey, ft=ftype, w=ed: self._commit_field(k, ft, w))
                    rl.addWidget(ed, 1)
                    if fkey in _ASSET_FIELDS:
                        b_pick = QPushButton("📁")
                        b_pick.setToolTip("从地图 resource/ 或项目 assets/ 选择资源")
                        b_pick.setFixedWidth(28)
                        b_pick.clicked.connect(lambda _=False, k=fkey, ft=ftype, w=ed: self._pick_asset_for_field(k, ft, w))
                        rl.addWidget(b_pick)
                    self._field_editors[fkey] = ed

                badge = QLabel("已修改" if is_mod else "继承")
                badge.setFixedWidth(48)
                badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                badge.setStyleSheet("color:#60A5FA; font-weight:700;" if is_mod else "color:#94A3B8;")

                btn_rst = QPushButton("↺")
                btn_rst.setToolTip("恢复继承父模板默认值")
                btn_rst.setFixedWidth(28)
                btn_rst.clicked.connect(lambda _=False, k=fkey: self._reset_field(k))

                rl.addWidget(badge)
                rl.addWidget(btn_rst)

                lbl = QLabel(flbl)
                if is_mod:
                    lbl.setStyleSheet("color:#60A5FA; font-weight:700;")
                gform.addRow(lbl, row_w)
                self._field_badges[fkey] = badge

            self.prop_vbox.addWidget(g_box)

        self.prop_vbox.addStretch(1)
        self._update_tip_preview(entry, parent_map)
        self._building_form = False

    def _pick_asset_for_field(self, fkey: str, ftype: str, ed: QLineEdit) -> None:
        cfg = self.get_cfg()
        res_dir = cfg.map_lni_dir / "resource"
        assets_dir = cfg.project_path / "assets"
        start_dir = str(res_dir if res_dir.is_dir() else (assets_dir if assets_dir.is_dir() else cfg.project_path))
        flt = "模型/贴图 (*.mdx *.mdl *.blp *.tga *.dds);;所有文件 (*.*)"
        path, _ = QFileDialog.getOpenFileName(self, f"为 {fkey} 选择资源文件", start_dir, flt)
        if not path:
            return
        p = Path(path)
        rel = str(p.name)
        for base_d in (res_dir, assets_dir):
            try:
                rel = str(p.relative_to(base_d)).replace("/", "\\")
                break
            except ValueError:
                continue
        ed.setText(rel)
        self._commit_field(fkey, ftype, ed)

    def _commit_enum_field(self, fkey: str, ftype: str, cmb: QComboBox) -> None:
        if self._building_form:
            return
        entry = self._current_entry()
        if entry is None:
            return
        val = str(cmb.currentData() if cmb.currentData() is not None else "")
        formatted = format_lni_value(val, ftype)
        if entry.get_raw(fkey) == formatted:
            return
        self._push_undo()
        entry.set_raw(fkey, formatted)
        self._mark_dirty()
        if fkey in self._field_badges:
            self._field_badges[fkey].setText("已修改")
            self._field_badges[fkey].setStyleSheet("color:#60A5FA; font-weight:700;")
        if fkey == "category":
            self._refresh_list()
        self._rebuild_raw_table()

    def _update_tip_preview(self, entry: ObjectEntry, parent_map: Dict[str, str]) -> None:
        tip = unquote_lni_value(entry.get_raw("Tip") or "") or parent_map.get("tip", "")
        ub = unquote_lni_value(entry.get_raw("Ubertip") or "") or parent_map.get("ubertip", "")
        html = f"<b>{war3_text_to_html(tip)}</b><br>{war3_text_to_html(ub)}"
        self.tip_preview.setHtml(html)

    def _commit_field(self, fkey: str, ftype: str, ed: QLineEdit) -> None:
        if self._building_form:
            return
        entry = self._current_entry()
        if entry is None:
            return
        val = ed.text().strip()
        if fkey == "Hotkey" and ftype == "str":
            val = val[:1].upper()
            ed.setText(val)
        elif fkey in _FOURCC_LIST_FIELDS and val:
            parts = [p.strip() for p in val.split(",") if p.strip()]
            bad = [p for p in parts if len(p) != 4]
            if bad:
                QMessageBox.warning(self, "技能 ID 格式错误", f"技能列表必须为 4 字符魔兽 ID（逗号分隔），发现非法项：{', '.join(bad)}")
                return
            val = ",".join(parts)
            ed.setText(val)
        elif ftype == "int" and val:
            try:
                iv = int(val)
                if fkey in _FIELD_RANGES:
                    lo, hi = _FIELD_RANGES[fkey]
                    iv = int(max(lo, min(hi, iv)))
                val = str(iv)
                ed.setText(val)
            except ValueError:
                return
        elif ftype == "float" and val:
            try:
                f = float(val)
                if fkey in _FIELD_RANGES:
                    lo, hi = _FIELD_RANGES[fkey]
                    f = max(lo, min(hi, f))
                f = round(f, 4)
                val = f"{f:.4f}".rstrip("0").rstrip(".") or "0"
                ed.setText(val)
            except ValueError:
                return
        formatted = format_lni_value(val, ftype)
        if entry.get_raw(fkey) == formatted:
            return
        self._push_undo()
        entry.set_raw(fkey, formatted)
        self._mark_dirty()
        if fkey in self._field_badges:
            self._field_badges[fkey].setText("已修改")
            self._field_badges[fkey].setStyleSheet("color:#60A5FA; font-weight:700;")
        base = self._base_templates.get(self._cat_key, {})
        self._update_tip_preview(entry, base.get(entry.parent_id, {}))
        if fkey == "Name":
            self._refresh_list()
        self._rebuild_raw_table()

    def _reset_field(self, fkey: str) -> None:
        entry = self._current_entry()
        if entry is None or entry.get_raw(fkey) is None:
            return
        self._push_undo()
        entry.delete_key(fkey)
        self._mark_dirty()
        self._rebuild_prop_form()
        self._rebuild_raw_table()

    # ── 原始字段表 ───────────────────────────────────────────────────────────
    def _rebuild_raw_table(self) -> None:
        self.raw_table.blockSignals(True)
        self.raw_table.setRowCount(0)
        entry = self._current_entry()
        if entry is not None:
            for r, (k, v) in enumerate(sorted(entry.fields.items())):
                self.raw_table.insertRow(r)
                it_k = QTableWidgetItem(k)
                it_k.setFlags(it_k.flags() & ~Qt.ItemFlag.ItemIsEditable)
                it_v = QTableWidgetItem(v)
                self.raw_table.setItem(r, 0, it_k)
                self.raw_table.setItem(r, 1, it_v)
        self.raw_table.blockSignals(False)

    def _on_raw_table_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 1:
            return
        entry = self._current_entry()
        if entry is None:
            return
        k_item = self.raw_table.item(item.row(), 0)
        if k_item is None:
            return
        fkey = k_item.text().strip()
        if not fkey:
            return
        self._push_undo()
        entry.fields[fkey] = item.text()
        self._mark_dirty()
        self._rebuild_prop_form()

    def _add_raw_field(self) -> None:
        entry = self._current_entry()
        if entry is None:
            return
        k, ok = QInputDialog.getText(self, "新增物编字段", "字段名 (如 HP / dmgplus1 / AbilList):")
        if not ok or not k.strip():
            return
        v, ok2 = QInputDialog.getText(self, "字段值", f"字段 {k.strip()} 的值:")
        if not ok2:
            return
        self._push_undo()
        entry.fields[k.strip()] = v
        self._mark_dirty()
        self._rebuild_prop_form()
        self._rebuild_raw_table()

    def _del_raw_field(self) -> None:
        entry = self._current_entry()
        row = self.raw_table.currentRow()
        if entry is None or row < 0:
            return
        k_item = self.raw_table.item(row, 0)
        if k_item and k_item.text() in entry.fields:
            self._push_undo()
            entry.fields.pop(k_item.text(), None)
            self._mark_dirty()
            self._rebuild_prop_form()
            self._rebuild_raw_table()

    # ── 批量表格视图 + CSV + 批量缩放 ────────────────────────────────────────
    def _toggle_batch_mode(self) -> None:
        self._batch_mode = self.btn_batch.isChecked()
        if self._batch_mode:
            self._populate_batch_table()
            self.view_stack.setCurrentIndex(1)
        else:
            self.view_stack.setCurrentIndex(0)
            self._rebuild_prop_form()

    def _populate_batch_table(self) -> None:
        entries = self._entries.get(self._cat_key, [])
        base = self._base_templates.get(self._cat_key, {})
        cols = COMMON_FIELDS.get(self._cat_key, [])[:14]
        self._batch_cols = cols

        self.batch_table.blockSignals(True)
        self.batch_table.setRowCount(len(entries))
        self.batch_table.setColumnCount(2 + len(cols))
        self.batch_table.setHorizontalHeaderLabels(["ID", "父模板"] + [lbl.split(" (")[0] for _k, lbl, _ft in cols])

        for r, e in enumerate(entries):
            p_map = base.get(e.parent_id, {})
            it0 = QTableWidgetItem(e.obj_id)
            it0.setFlags(it0.flags() & ~Qt.ItemFlag.ItemIsEditable)
            it1 = QTableWidgetItem(e.parent_id)
            it1.setFlags(it1.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.batch_table.setItem(r, 0, it0)
            self.batch_table.setItem(r, 1, it1)
            for c, (fkey, _lbl, ftype) in enumerate(cols, start=2):
                raw = e.get_raw(fkey)
                val = unquote_lni_value(raw) if raw is not None else str(p_map.get(fkey.lower(), ""))
                val = _format_num_display(val, ftype)
                it = QTableWidgetItem(val)
                if raw is not None:
                    it.setForeground(QColor("#60A5FA"))
                self.batch_table.setItem(r, c, it)
        self.batch_table.blockSignals(False)

    def _on_batch_cell_changed(self, item: QTableWidgetItem) -> None:
        if item.column() < 2:
            return
        entries = self._entries.get(self._cat_key, [])
        if not (0 <= item.row() < len(entries)):
            return
        col_idx = item.column() - 2
        if not (0 <= col_idx < len(self._batch_cols)):
            return
        fkey, _lbl, ftype = self._batch_cols[col_idx]
        val = item.text().strip()
        if ftype == "int":
            try:
                iv = int(val)
                if fkey in _FIELD_RANGES:
                    lo, hi = _FIELD_RANGES[fkey]
                    iv = int(max(lo, min(hi, iv)))
                val = str(iv)
            except (TypeError, ValueError, OverflowError):
                return
        elif ftype == "float":
            try:
                f = float(val)
                if not math.isfinite(f):
                    return
                if fkey in _FIELD_RANGES:
                    lo, hi = _FIELD_RANGES[fkey]
                    f = max(lo, min(hi, f))
                f = round(f, 4)
                val = f"{f:.4f}".rstrip("0").rstrip(".") or "0"
            except (TypeError, ValueError, OverflowError):
                return
        elif fkey == "Hotkey" and ftype == "str":
            val = val[:1].upper()
        elif fkey in _FOURCC_LIST_FIELDS and val:
            parts = [part.strip() for part in val.split(",") if part.strip()]
            if any(len(part) != 4 for part in parts):
                return
            val = ",".join(parts)
        self._push_undo()
        entries[item.row()].set_raw(fkey, format_lni_value(val, ftype))
        item.setForeground(QColor("#60A5FA"))
        self._mark_dirty()

    def _batch_scale_column(self) -> None:
        col = self.batch_table.currentColumn()
        if col < 2:
            QMessageBox.information(self, "提示", "请先点击选择一个数值列。")
            return
        fkey, flbl, ftype = self._batch_cols[col - 2]
        if ftype not in ("int", "float"):
            QMessageBox.warning(self, "非数值列", f"列「{flbl}」不是数值字段。")
            return
        factor, ok = QInputDialog.getDouble(self, "批量数值缩放", f"将所有条目的「{flbl}」乘以系数:", 1.5, 0.01, 100.0, 4)
        if not ok:
            return
        entries = self._entries.get(self._cat_key, [])
        base = self._base_templates.get(self._cat_key, {})
        self._push_undo()
        for e in entries:
            p_map = base.get(e.parent_id, {})
            raw = e.fields.get(fkey)
            val_s = unquote_lni_value(raw) if raw is not None else str(p_map.get(fkey.lower(), "0"))
            try:
                nv = float(val_s) * factor
                out_s = str(int(round(nv))) if ftype == "int" else (f"{round(nv, 4):.4f}".rstrip("0").rstrip(".") or "0")
                e.fields[fkey] = format_lni_value(out_s, ftype)
            except ValueError:
                continue
        self._mark_dirty()
        self._populate_batch_table()

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出当前物编分类为 CSV", f"{self._cat_key}.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow([self.batch_table.horizontalHeaderItem(c).text() for c in range(self.batch_table.columnCount())])
                for r in range(self.batch_table.rowCount()):
                    w.writerow([self.batch_table.item(r, c).text() if self.batch_table.item(r, c) else "" for c in range(self.batch_table.columnCount())])
        except (OSError, csv.Error, UnicodeError) as exc:
            self.on_log("WARN", f"CSV 导出失败: {exc}")
            return
        self.on_log("OK", f"已导出 CSV: {path}")

    def _import_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入 CSV 覆盖当前分类", "", "CSV (*.csv)")
        if not path:
            return
        entries = self._entries.get(self._cat_key, [])
        by_id = {e.obj_id: e for e in entries}
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
        except (OSError, csv.Error, UnicodeError) as exc:
            self.on_log("WARN", f"CSV 导入失败: {exc}")
            return
        self._push_undo()
        cnt = 0
        for row in rows[1:]:
            if not row or row[0] not in by_id:
                continue
            e = by_id[row[0]]
            for c, (fkey, _lbl, ftype) in enumerate(self._batch_cols, start=2):
                if c < len(row) and row[c].strip():
                    e.fields[fkey] = format_lni_value(row[c].strip(), ftype)
            cnt += 1
        self._mark_dirty()
        self._populate_batch_table()
        self.on_log("OK", f"已从 CSV 更新 {cnt} 条物编。")

    # ── 新建 / 复制 / 删除 / 剪贴板 / 全局搜索 / 撤销重做 / 保存 ─────────────
    def _on_new_object(self) -> None:
        self._ensure_cat_loaded(self._cat_key)
        entries = self._entries[self._cat_key]
        base = self._base_templates.get(self._cat_key, {})
        existing = {e.obj_id for e in entries}
        dlg = _NewObjectDialog(self, self._cat_key, base, existing)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.result_data:
            return
        new_id, pid, name = dlg.result_data
        self._push_undo()
        name_key = "Bufftip" if self._cat_key == "buff" else "Name"
        name_ft = "raw" if self._cat_key in ("ability", "upgrade") else "str"
        fields = {
            "_parent": format_lni_value(pid, "str"),
            name_key: format_lni_value(name, name_ft),
        }
        entries.append(ObjectEntry(obj_id=new_id, fields=fields))
        if self._selected_folder:
            folders, assign = self._cat_folder_data()
            if self._selected_folder in folders:
                assign[new_id] = self._selected_folder
                self._save_folders()
        self._selected_id = new_id
        self._mark_dirty()
        self._refresh_list()
        self.on_log("OK", f"已新建物编 [{new_id}]（父模板: {pid}）。")

    def _on_clone_object(self) -> None:
        entry = self._current_entry()
        if entry is None:
            return
        entries = self._entries[self._cat_key]
        base_ids = set(self._base_templates.get(self._cat_key, {}).keys())
        existing = {e.obj_id for e in entries}
        new_id = generate_slk_object_id(self._cat_key, existing, parent_id=entry.parent_id, base_ids=base_ids)
        self._push_undo()
        cloned_fields = dict(entry.fields)
        if "_parent" not in cloned_fields and entry.parent_id:
            cloned_fields["_parent"] = format_lni_value(entry.parent_id, "str")
        entries.append(ObjectEntry(obj_id=new_id, fields=cloned_fields))
        if self._selected_folder:
            folders, assign = self._cat_folder_data()
            if self._selected_folder in folders:
                assign[new_id] = self._selected_folder
                self._save_folders()
        self._selected_id = new_id
        self._mark_dirty()
        self._refresh_list()
        self.on_log("OK", f"已复制物编 [{entry.obj_id}] -> [{new_id}]。")

    def _on_delete_object(self) -> None:
        entry = self._current_entry()
        if entry is None:
            return
        if QMessageBox.question(self, "确认删除", f"确定删除物编 [{entry.obj_id}] 吗？") != QMessageBox.StandardButton.Yes:
            return
        self._push_undo()
        self._entries[self._cat_key] = [e for e in self._entries[self._cat_key] if e.obj_id != entry.obj_id]
        self._selected_id = None
        self._mark_dirty()
        self._refresh_list()

    def _copy_fields(self) -> None:
        entry = self._current_entry()
        if entry is not None:
            self._clipboard_fields = dict(entry.fields)
            self.on_log("INFO", f"已复制 [{entry.obj_id}] 的 {len(entry.fields)} 个自定义字段。")

    def _paste_fields(self) -> None:
        entry = self._current_entry()
        if entry is None or not self._clipboard_fields:
            return
        self._push_undo()
        entry.fields.update(self._clipboard_fields)
        self._mark_dirty()
        self._rebuild_prop_form()
        self._rebuild_raw_table()

    def open_global_search(self) -> None:
        items: List[Tuple[str, str, str, str]] = []
        for cat in OBJECT_CATEGORIES:
            ck, clbl = cat[0], cat[1]
            self._ensure_cat_loaded(ck)
            base = self._base_templates.get(ck, {})
            for e in self._entries.get(ck, []):
                items.append((ck, clbl, e.obj_id, e.display_name(base)))
        dlg = _GlobalSearchDialog(self, items)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.picked:
            ck, oid = dlg.picked
            self.jump_to_object(ck, oid)

    def jump_to_object(self, cat_key: str, obj_id: str) -> bool:
        """切换到指定物编分类并精准选中目标 4 字符物编 ID。"""
        valid_cats = {c[0] for c in OBJECT_CATEGORIES}
        if cat_key not in valid_cats:
            return False
        if cat_key != self._cat_key:
            self._switch_cat(cat_key)
        else:
            self._ensure_cat_loaded(cat_key)
        self._selected_id = obj_id
        self._refresh_list()
        return True

    def _push_undo(self) -> None:
        self._undo_stack.append((self._cat_key, copy.deepcopy(self._entries.get(self._cat_key, []))))
        if len(self._undo_stack) > 30:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        ck, snap = self._undo_stack.pop()
        self._redo_stack.append((ck, copy.deepcopy(self._entries.get(ck, []))))
        self._entries[ck] = snap
        self._dirty_cats.add(ck)
        if ck == self._cat_key:
            self._refresh_list()
            if self._batch_mode:
                self._populate_batch_table()
        self._update_dirty_label()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        ck, snap = self._redo_stack.pop()
        self._undo_stack.append((ck, copy.deepcopy(self._entries.get(ck, []))))
        self._entries[ck] = snap
        self._dirty_cats.add(ck)
        if ck == self._cat_key:
            self._refresh_list()
            if self._batch_mode:
                self._populate_batch_table()
        self._update_dirty_label()

    def _mark_dirty(self) -> None:
        self._dirty_cats.add(self._cat_key)
        self._update_dirty_label()

    def _update_dirty_label(self) -> None:
        if self._dirty_cats and self._external_conflict:
            self.lbl_dirty.setText("⚠ 磁盘已变更 · 有未保存修改")
            self.lbl_dirty.setStyleSheet("color:#EF4444; font-weight:700;")
        elif self._dirty_cats:
            self.lbl_dirty.setText("● 有未保存修改")
            self.lbl_dirty.setStyleSheet("color:#F59E0B; font-weight:700;")
        else:
            self.lbl_dirty.setText("已同步")
            self.lbl_dirty.setStyleSheet("color:#10B981; font-weight:700;")

    def save_all(self) -> bool:
        cfg = self.get_cfg()
        if not (cfg.project_dir and cfg.map_name):
            return False
        disk_changed = self._compute_disk_snapshot() != self._disk_snapshot
        if not self._dirty_cats:
            if disk_changed:
                self.reload(force=True)
                self.on_log("INFO", "检测到磁盘物编已被外部更新且本地无未保存修改，已自动从磁盘刷新（未覆盖磁盘）。")
                if self.on_saved:
                    self.on_saved()
                return False
            cur_json = cfg.map_lni_dir / "objects" / f"{self._cat_key}.json"
            if cur_json.is_file() or self._cat_key not in self._entries:
                self._update_dirty_label()
                self.on_log("INFO", "当前物编已与磁盘同步，无需重复保存。")
                return True
            saved_cats = [self._cat_key]
        else:
            if disk_changed or self._external_conflict:
                ans = QMessageBox.question(
                    self,
                    "检测到外部修改",
                    "磁盘上的物编文件已被外部修改。\n确定要用当前未保存的本地编辑覆盖磁盘吗？\n（选择「否」取消保存，可点击「刷新」加载磁盘最新版本）",
                )
                if ans != QMessageBox.StandardButton.Yes:
                    if disk_changed:
                        self._external_conflict = True
                        self._disk_snapshot = self._compute_disk_snapshot()
                        self.ext_change_bar.show()
                        self._update_dirty_label()
                    return False
            saved_cats = list(self._dirty_cats)

        try:
            for ck in saved_cats:
                if ck in self._entries:
                    save_map_objects(cfg.map_lni_dir, ck, self._entries[ck])
        except Exception as exc:
            self.on_log("WARN", f"鐗╃紪淇濆瓨澶辫触: {exc}")
            return False
        self._dirty_cats.clear()
        self._external_conflict = False
        self.ext_change_bar.hide()
        self._disk_snapshot = self._compute_disk_snapshot()
        self._sync_file_watcher()
        self._update_dirty_label()
        self.on_log("OK", f"物编已保存为 JSON（分类: {', '.join(saved_cats)}）。")
        if self.on_saved:
            self.on_saved()
        return True
