# -*- coding: utf-8 -*-
"""
qt_ui/blueprint_page.py — PY作图小助手 可视化蓝图节点编辑器（Qt6 QGraphicsView）

核心特性：
1. UE 风格节点画布：无限暗色网格、滚轮缩放、中键/右键拖拽平移、框选多选、Tab/右键搜索快速创建节点。
2. 强类型磁吸连线：拖拽引脚实时贝塞尔曲线预览，悬停兼容引脚绿线磁吸、不兼容红线提示；拖线松开到空白处自动弹出兼容节点搜索并自动连线！
3. 孤立节点告警标记：实时 AST 编译诊断会在未接入事件流的动作节点右上角标注 ⚠ 提示。
4. 物编 & 地图区域双向联动：单位/技能 ID 支持搜索当前地图物编；区域节点支持直接从 `war3map.w3r` 一键导入矩形坐标。
5. 一键编译与入口接入：源文件保存为 `src/blueprints/*.bp.json`，编译输出独立 `src/trigger/blueprints/<id>.py` 并支持一键接入 `trigger/__init__.py`，监听外部 `.bp.json` 热更新。
"""
from __future__ import annotations

def _event_pos(event):
    position = getattr(event, "position", None)
    if callable(position):
        return position().toPoint()
    legacy = getattr(event, "pos", None)
    return legacy() if callable(legacy) else QPoint()

import copy
import json
import os
import re
import subprocess
import sys
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from PySide6.QtCore import QFileSystemWatcher, QMimeData, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QDrag,
    QFont,
    QGuiApplication,
    QImage,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPixmap,
    QPolygonF,
    QShortcut,
    QSyntaxHighlighter,
    QTextCharFormat,
    QWheelEvent,
)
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
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..blueprint.catalog import (
    AssetEntry,
    ProjectUICatalog,
    ensure_war3_api_loaded,
    get_custom_node_defs,
    get_custom_node_spec,
    get_custom_node_specs,
    get_war3_api_counts,
    get_war3_enum_choices,
    get_war3_node_defs,
    get_war3_node_meta,
    import_external_asset_to_project,
    load_custom_nodes_for_project,
    match_node_keywords,
    register_custom_node,
    resolve_any_node_def,
    resolve_any_node_meta,
    save_custom_nodes_for_project,
    scan_project_assets,
    scan_project_data_tables,
    scan_project_ui_layouts,
    strip_war3_enum_const,
    unregister_custom_node,
)
from ..blueprint.compiler import (
    CompileDiagnostic,
    CompileResult,
    audit_blueprint_resources,
    compile_all_blueprints,
    compile_and_write_blueprint,
    compile_blueprint,
    ensure_trigger_init_imports_blueprints,
    is_trigger_init_wired,
    resolve_blueprint_dirs,
    sync_blueprints_init,
)
from ..blueprint.schema import (
    BUILTIN_BLUEPRINT_TEMPLATES,
    CATEGORY_META,
    CATEGORY_ORDER,
    COMMENT_COLOR_PRESETS,
    NODE_DEFS,
    NODE_DEFS_LIST,
    VAR_TYPE_CHOICES,
    NodeDef,
    PinDef,
    create_blueprint_template,
    find_compatible_pin,
    get_nodes_by_category,
    is_pin_type_compatible,
    load_blueprint_file,
    make_comment_instance,
    make_edge_instance,
    make_node_instance,
    new_uid,
    pin_color,
    pin_type_label,
    sanitize_identifier,
    save_blueprint_file,
)
from ..blueprint.simulator import SimulationResult, simulate_blueprint
from ..config import StudioConfig
from ..object_editor.store import load_base_templates, load_map_objects
from ..terrain_editor.store import MapRegion, load_w3r
from .blueprint_custom_node_dialog import CustomNodeEditorDialog

# ---------------------------------------------------------------------------
# 轻量 Python 语法高亮器（用于实时代码预览面板）
# ---------------------------------------------------------------------------

MODE3_RENDER_TAKEOVER = "MMR_D3D9_TAKEOVER_FULL_WORLD_BYPASS"
_MODE3_HINT = f"v2.0 Mode 3: {MODE3_RENDER_TAKEOVER}"
_X64_RENDER_RE = re.compile(r"(?i)(?:\bx64\b|\bamd64\b|\bwin64\b|64[\s-]?bit|64\s*位)")


def _node_metadata_blob(nd: NodeDef, meta: Any = None) -> str:
    parts = [str(getattr(nd, "node_type", "")), str(getattr(nd, "title", "")), str(getattr(nd, "description", ""))]
    if isinstance(meta, dict):
        parts.extend(f"{key}={value}" for key, value in meta.items())
    elif meta is not None:
        for key in (
            "description", "doc", "notes", "tags", "capabilities", "mode", "modes",
            "architecture", "bitness", "platform", "render_mode", "runtime",
        ):
            value = getattr(meta, key, None)
            if value is not None:
                parts.append(str(value))
        parts.append(str(meta))
    return " ".join(parts)


def _node_capability_hints(nd: NodeDef, meta: Any = None) -> List[str]:
    blob = _node_metadata_blob(nd, meta)
    hints: List[str] = []
    if MODE3_RENDER_TAKEOVER in blob or re.search(r"(?i)\bmode[\s_-]*3\b", blob):
        hints.append(_MODE3_HINT)
    if _X64_RENDER_RE.search(blob):
        hints.append("64 位渲染节点")
    return hints


def _node_keyword_score(nd: NodeDef, keywords: str, meta: Any = None) -> int:
    score = match_node_keywords(nd, keywords, meta) if meta is not None else match_node_keywords(nd, keywords)
    if score >= 0 or not keywords.strip():
        return score
    blob = _node_metadata_blob(nd, meta).lower()
    if all(token in blob for token in keywords.lower().split()):
        return 0
    return score


class PythonCodeHighlighter(QSyntaxHighlighter):
    def __init__(self, parent) -> None:
        super().__init__(parent)
        self._rules: List[Tuple[re.Pattern[str], QTextCharFormat]] = []

        def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Weight.Bold)
            if italic:
                f.setFontItalic(True)
            return f

        kw_fmt = _fmt("#C084FC", bold=True)
        keywords = (
            "and", "as", "assert", "break", "class", "continue", "def", "del",
            "elif", "else", "except", "False", "finally", "for", "from", "global",
            "if", "import", "in", "is", "lambda", "None", "nonlocal", "not", "or",
            "pass", "raise", "return", "True", "try", "while", "with", "yield",
        )
        kw_re = re.compile(r"\b(?:" + "|".join(keywords) + r")\b")
        self._rules.append((kw_re, kw_fmt))

        builtin_fmt = _fmt("#38BDF8")
        builtins = (
            "int", "float", "str", "bool", "list", "dict", "tuple", "set",
            "len", "range", "min", "max", "getattr", "hasattr", "isinstance", "print",
        )
        self._rules.append((re.compile(r"\b(?:" + "|".join(builtins) + r")\b"), builtin_fmt))
        self._rules.append((re.compile(r"\bdef\s+([A-Za-z_]\w*)"), _fmt("#60A5FA", bold=True)))
        self._rules.append((re.compile(r"\b\d+(?:\.\d+)?\b"), _fmt("#FBBF24")))
        self._rules.append((re.compile(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\""), _fmt("#34D399")))
        self._rules.append((re.compile(r"#[^\n]*"), _fmt("#64748B", italic=True)))

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt in self._rules:
            for m in pattern.finditer(text):
                start, end = m.span()
                self.setFormat(start, end - start, fmt)


# ---------------------------------------------------------------------------
# 搜索式节点快速创建弹窗（右键画布 / 拖线松开自动过滤兼容节点）
# ---------------------------------------------------------------------------

def _clamp_popup_to_screen(popup: QWidget, global_pos: QPoint) -> None:
    """将弹窗坐标钳制在当前显示器可用工作区内，防止靠近屏幕边缘被截断。"""
    popup.adjustSize()
    scr = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
    if scr is None:
        popup.move(global_pos)
        return
    geo = scr.availableGeometry()
    pw = max(popup.width(), popup.sizeHint().width())
    ph = max(popup.height(), popup.sizeHint().height())
    x = max(geo.left() + 6, min(global_pos.x(), geo.right() - pw - 6))
    y = max(geo.top() + 6, min(global_pos.y(), geo.bottom() - ph - 6))
    popup.move(x, y)


def _format_node_signature(nd: NodeDef) -> str:
    """格式化紧凑的节点参数/返回值签名，方便在搜索弹窗中一眼识别魔兽函数用法。"""
    in_parts = [f"{p.name}:{p.pin_type}" for p in nd.inputs if p.pin_type != "exec"]
    out_parts = [f"{p.pin_type}" for p in nd.outputs if p.pin_type != "exec"]
    args_s = ", ".join(in_parts[:4]) + ("…" if len(in_parts) > 4 else "")
    ret_s = f" → {'/'.join(out_parts)}" if out_parts else ""
    if not args_s and not ret_s:
        return ""
    return f"({args_s}){ret_s}"


class DraggablePaletteTree(QTreeWidget):
    """支持直接拖拽节点到蓝图画布的左侧节点库树。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QTreeWidget.DragDropMode.DragOnly)

    def startDrag(self, supportedActions) -> None:
        item = self.currentItem()
        if item is None:
            return
        ntype = str(item.data(0, Qt.ItemDataRole.UserRole) or "")
        if not ntype:
            return
        mime = QMimeData()
        mime.setData("application/x-war3py-bp-node", ntype.encode("utf-8"))
        mime.setText(ntype)
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)


class DraggableVarList(QListWidget):
    """支持直接拖拽蓝图变量到画布（默认建 Get 节点，按住 Alt 建 Set 节点）。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QListWidget.DragDropMode.DragOnly)

    def startDrag(self, supportedActions) -> None:
        item = self.currentItem()
        if item is None:
            return
        vname = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not vname:
            return
        mime = QMimeData()
        mime.setData("application/x-war3py-bp-var", vname.encode("utf-8"))
        mime.setText(vname)
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)


class InlinePinEditorPopup(QDialog):
    """UE5 风格画布内联快捷改值弹窗：双击节点未连接输入引脚，直接在原地修改数值/文本/布尔/魔兽枚举。"""

    def __init__(
        self,
        parent: Optional[QWidget],
        pin: PinDef,
        current_val: Any,
        *,
        variables: Optional[List[Dict[str, Any]]] = None,
        ui_catalog: Optional[ProjectUICatalog] = None,
        layout_id_hint: str = "",
    ) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self._pin = pin
        self.result_value: Any = current_val
        self.accepted_edit: bool = False

        self.setMinimumWidth(260)
        self.setStyleSheet(
            "QDialog { background: #141925; border: 1.5px solid #3B82F6; border-radius: 8px; }"
            "QLabel { color: #CBD5E1; font-size: 11px; font-weight: 600; }"
            "QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { "
            "  background: #0B101B; color: #F8FAFC; border: 1px solid #334155; border-radius: 5px; padding: 4px 6px; }"
            "QPushButton { background: #2563EB; color: #FFFFFF; border: none; border-radius: 5px; padding: 4px 10px; font-weight: 600; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        lbl = QLabel(f"✏ {pin.label or pin.name}  ({pin_type_label(pin.pin_type)})")
        lbl.setStyleSheet(f"color: {pin_color(pin.pin_type)}; font-size: 11px; font-weight: 700;")
        lay.addWidget(lbl)

        self._editor: QWidget
        if pin.picker.startswith("war3_enum:"):
            etype = pin.picker.split(":", 1)[1]
            opts = get_war3_enum_choices(etype)
            cb = QComboBox()
            cb.setEditable(True)
            cb.setMaxVisibleItems(16)
            cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            cur_clean = strip_war3_enum_const(current_val)
            sel_idx = -1
            for idx, (cname, disp) in enumerate(opts):
                cb.addItem(disp, cname)
                if cname == cur_clean:
                    sel_idx = idx
            if sel_idx >= 0:
                cb.setCurrentIndex(sel_idx)
            elif cur_clean:
                cb.setCurrentText(cur_clean)
            if cb.lineEdit() is not None:
                cb.lineEdit().setPlaceholderText("输入关键词筛选魔兽原生枚举常量...")
                cb.lineEdit().returnPressed.connect(self._commit)
            self._editor = cb
        elif pin.choices:
            cb = QComboBox()
            for ch in pin.choices:
                cb.addItem(ch, ch)
            idx = cb.findData(str(current_val))
            if idx >= 0:
                cb.setCurrentIndex(idx)
            self._editor = cb
        elif pin.picker == "variable":
            cb = QComboBox()
            cb.setEditable(True)
            for v in (variables or []):
                cb.addItem(str(v.get("name") or ""))
            cb.setCurrentText(str(current_val or ""))
            if cb.lineEdit() is not None:
                cb.lineEdit().returnPressed.connect(self._commit)
            self._editor = cb
        elif pin.picker in ("ui_layout", "ui_action", "ui_sync_action", "ui_data_key"):
            cb = QComboBox()
            cb.setEditable(True)
            cb.setMaxVisibleItems(16)
            cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            cat = ui_catalog
            cur_s = str(current_val or "").strip()
            sel_idx = -1
            if cat is not None:
                if pin.picker == "ui_layout":
                    for lid, lname in cat.layouts:
                        cb.addItem(f"{lid} · {lname}" if lname != lid else lid, lid)
                        if lid == cur_s:
                            sel_idx = cb.count() - 1
                elif pin.picker in ("ui_action", "ui_sync_action"):
                    want_sync = pin.picker == "ui_sync_action"
                    ordered = sorted(
                        cat.actions,
                        key=lambda x: (0 if (x[1] == "sync") == want_sync else 1, x[0]),
                    )
                    for act, mode, lid, wlbl in ordered:
                        tag = "联机sync" if mode == "sync" else "本地"
                        cb.addItem(f"{act}  [{tag} · {lid}/{wlbl}]", act)
                        if act == cur_s:
                            sel_idx = cb.count() - 1
                elif pin.picker == "ui_data_key":
                    hint = str(layout_id_hint or "").strip()
                    ordered_k = sorted(cat.data_keys, key=lambda x: (0 if (hint and x[1] == hint) else 1, x[0]))
                    seen_k: Set[str] = set()
                    for dk, lid, khint in ordered_k:
                        if dk in seen_k:
                            continue
                        seen_k.add(dk)
                        cb.addItem(f"{dk}  [{lid} · {khint}]", dk)
                        if dk == cur_s:
                            sel_idx = cb.count() - 1
            if sel_idx >= 0:
                cb.setCurrentIndex(sel_idx)
            elif cur_s:
                cb.setCurrentText(cur_s)
            if cb.lineEdit() is not None:
                cb.lineEdit().returnPressed.connect(self._commit)
            self._editor = cb
        elif pin.pin_type == "bool":
            chk = QCheckBox("启用 (True)")
            chk.setChecked(bool(current_val))
            chk.setStyleSheet("color: #F8FAFC; font-size: 12px;")
            self._editor = chk
        elif pin.pin_type == "int":
            sp = QSpinBox()
            sp.setRange(-99999999, 99999999)
            try:
                sp.setValue(int(float(current_val if current_val is not None else 0)))
            except (TypeError, ValueError):
                sp.setValue(0)
            sp.editingFinished.connect(self._commit)
            self._editor = sp
        elif pin.pin_type == "float":
            dsp = QDoubleSpinBox()
            dsp.setRange(-99999999.0, 99999999.0)
            dsp.setDecimals(2)
            try:
                dsp.setValue(float(current_val if current_val is not None else 0.0))
            except (TypeError, ValueError):
                dsp.setValue(0.0)
            dsp.editingFinished.connect(self._commit)
            self._editor = dsp
        else:
            ed = QLineEdit("" if current_val is None else str(current_val))
            ed.returnPressed.connect(self._commit)
            ed.selectAll()
            self._editor = ed

        lay.addWidget(self._editor)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_ok = QPushButton("✓ 确定 (Enter)")
        btn_ok.clicked.connect(self._commit)
        btn_row.addWidget(btn_ok)
        lay.addLayout(btn_row)
        self._editor.setFocus()

    def _commit(self) -> None:
        w = self._editor
        if isinstance(w, QComboBox):
            if self._pin.picker.startswith("war3_enum:"):
                txt = w.currentText()
                self.result_value = strip_war3_enum_const(txt)
            elif self._pin.picker in ("ui_layout", "ui_action", "ui_sync_action", "ui_data_key"):
                txt = w.currentText().strip()
                if w.currentIndex() >= 0 and w.itemText(w.currentIndex()) == txt and w.currentData():
                    self.result_value = str(w.currentData()).strip()
                else:
                    self.result_value = txt.split("  [", 1)[0].split(" · ", 1)[0].strip()
            else:
                self.result_value = w.currentText().strip()
        elif isinstance(w, QCheckBox):
            self.result_value = w.isChecked()
        elif isinstance(w, QSpinBox):
            self.result_value = int(w.value())
        elif isinstance(w, QDoubleSpinBox):
            self.result_value = float(w.value())
        elif isinstance(w, QLineEdit):
            self.result_value = w.text()
        self.accepted_edit = True
        self.accept()


class NodeSearchPopup(QDialog):
    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        source_pin_type: Optional[str] = None,
        source_is_input: bool = False,
        recent_nodes: Optional[List[str]] = None,
        favorite_nodes: Optional[List[str]] = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.selected_node_type: Optional[str] = None
        self.selected_pin_name: Optional[str] = None
        self._source_pin_type = source_pin_type
        self._source_is_input = source_is_input
        self._recent_nodes: List[str] = list(recent_nodes or [])
        self._favorite_nodes: Set[str] = set(favorite_nodes or [])
        self._scope = "all"

        self.setFixedSize(490, 500)
        self.setStyleSheet(
            "QDialog { background: #141925; border: 1.5px solid #3B82F6; border-radius: 10px; }"
            "QLineEdit { background: #0F1420; color: #F1F5F9; border: 1px solid #334155; border-radius: 6px; padding: 6px 8px; }"
            "QListWidget { background: transparent; border: none; color: #E2E8F0; outline: none; }"
            "QListWidget::item { padding: 5px 8px; border-radius: 6px; }"
            "QListWidget::item:selected { background: rgba(59, 130, 246, 0.35); color: #FFFFFF; }"
            "QPushButton { background: #1E293B; color: #CBD5E1; border: none; border-radius: 5px; padding: 3px 7px; font-size: 11px; }"
            "QPushButton:checked { background: #2563EB; color: #FFFFFF; font-weight: 700; }"
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        counts = get_war3_api_counts()
        total_w3 = counts["war3_common"] + counts["war3_bj"] + counts["war3_japi"] + counts["war3_ai"]
        if source_pin_type:
            tip = f"🔗 自动连接（已筛选兼容「{pin_type_label(source_pin_type)}」· 共 {total_w3} 个魔兽函数）"
        else:
            tip = f"🔍 智能搜节点（支持多词空格检索 · 含 {total_w3} 个魔兽原生/BJ/JAPI/AI 函数）"
        lbl = QLabel(tip)
        lbl.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 600;")
        lay.addWidget(lbl)

        # 7 个范围快速过滤按钮
        scope_row = QHBoxLayout()
        scope_row.setSpacing(4)
        self._scope_btns: Dict[str, QPushButton] = {}
        for skey, slabel in (
            ("all", "全部"),
            ("core", "常用"),
            ("war3_common", f"原生({counts['war3_common']})"),
            ("war3_bj", f"BJ({counts['war3_bj']})"),
            ("war3_japi", f"JAPI({counts['war3_japi']})"),
            ("war3_ai", f"AI({counts['war3_ai']})"),
            ("custom", "自定义"),
        ):
            b = QPushButton(slabel)
            b.setCheckable(True)
            b.setChecked(skey == "all")
            b.clicked.connect(lambda _=False, k=skey: self._set_scope(k))
            scope_row.addWidget(b)
            self._scope_btns[skey] = b
        lay.addLayout(scope_row)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("多词检索：如「单位 生命」「伤害 目标」「创建 单位」「SetUnitScale」「BJ」「MHUnit」...")
        self.search_edit.textChanged.connect(self._filter_list)
        lay.addWidget(self.search_edit)

        self.list_widget = QListWidget()
        self.list_widget.itemActivated.connect(self._accept_item)
        self.list_widget.itemClicked.connect(self._accept_item)
        lay.addWidget(self.list_widget, 1)

        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet("color: #64748B; font-size: 10px;")
        lay.addWidget(self.lbl_count)

        self._filter_list("")
        self.search_edit.setFocus()

    def _set_scope(self, scope_key: str) -> None:
        self._scope = scope_key
        for k, b in self._scope_btns.items():
            b.setChecked(k == scope_key)
        self._filter_list(self.search_edit.text())

    def _iter_scoped_defs(self, kw: str) -> List[Tuple[int, NodeDef]]:
        """返回按多词相关度排序的候选节点列表（零卡顿）。"""
        scored: List[Tuple[int, NodeDef]] = []
        custom_defs = list(get_custom_node_defs().values())
        war3_defs = get_war3_node_defs()
        recent_rank = {nt: i for i, nt in enumerate(self._recent_nodes)}

        def _boost(nd: NodeDef, base_rank: int) -> int:
            r = base_rank
            if not kw:
                if nd.node_type in recent_rank:
                    r -= 20 - min(10, recent_rank[nd.node_type])
                elif nd.node_type in self._favorite_nodes:
                    r -= 12
            return r

        if self._scope in ("all", "custom"):
            for nd in custom_defs:
                mscore = _node_keyword_score(nd, kw)
                if mscore >= 0:
                    scored.append((_boost(nd, mscore), nd))

        if self._scope in ("all", "core"):
            for nd in NODE_DEFS_LIST:
                mscore = _node_keyword_score(nd, kw)
                if mscore >= 0:
                    scored.append((_boost(nd, 10 + mscore), nd))

        if self._scope in ("all", "war3_common", "war3_bj", "war3_japi", "war3_ai"):
            tier_map = {"war3_common": 20, "war3_bj": 22, "war3_japi": 25, "war3_ai": 28}
            for ntype, nd in war3_defs.items():
                if self._scope != "all" and nd.category != self._scope:
                    continue
                meta = get_war3_node_meta(ntype)
                if kw:
                    mscore = _node_keyword_score(nd, kw, meta)
                    if mscore < 0:
                        continue
                    scored.append((tier_map.get(nd.category, 30) + mscore * 3, nd))
                else:
                    # 无关键词时，专属分类直接列出；全部模式展示收藏/最近使用 + 高频原生函数
                    if self._scope == "all" and ntype not in recent_rank and ntype not in self._favorite_nodes:
                        if nd.category != "war3_common":
                            continue
                    scored.append((_boost(nd, tier_map.get(nd.category, 30)), nd))

        scored.sort(key=lambda pair: (pair[0], pair[1].title))
        return scored

    def _filter_list(self, text: str) -> None:
        kw = text.strip().lower()
        self.list_widget.clear()
        candidates = self._iter_scoped_defs(kw)
        shown = 0
        total_matched = 0
        for _rank, nd in candidates:
            compat_pin: Optional[PinDef] = None
            if self._source_pin_type is not None:
                compat_pin = find_compatible_pin(
                    nd,
                    source_pin_type=self._source_pin_type,
                    source_is_input=self._source_is_input,
                )
                if compat_pin is None:
                    continue
            total_matched += 1
            if shown >= 150:
                continue
            cat_label = CATEGORY_META.get(nd.category, {}).get("label", nd.category)
            icon = cat_label.split(" ")[0]
            fav_mark = "⭐" if nd.node_type in self._favorite_nodes else ""
            sig = _format_node_signature(nd)
            pin_hint = f"  🔗{compat_pin.label or compat_pin.name}" if compat_pin is not None else ""
            sig_hint = f"  {sig}" if sig and not pin_hint else ""
            meta = get_war3_node_meta(nd.node_type) if nd.category.startswith("war3_") else None
            capability_hints = _node_capability_hints(nd, meta)
            capability_hint = f"  [{' / '.join(capability_hints)}]" if capability_hints else ""
            item = QListWidgetItem(f"{icon}{fav_mark} {nd.title}{pin_hint}{sig_hint}{capability_hint}")
            item.setData(Qt.ItemDataRole.UserRole, (nd.node_type, compat_pin.name if compat_pin else ""))
            tip_lines = [f"[{cat_label}] {nd.title}"]
            if sig:
                tip_lines.append(f"签名: {sig}")
            if capability_hints:
                tip_lines.append("兼容性提示: " + " / ".join(capability_hints))
            if nd.description:
                tip_lines.append(nd.description)
            item.setToolTip("\n".join(tip_lines))
            self.list_widget.addItem(item)
            shown += 1

        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)
        if not kw and self._scope == "all":
            w_cnt = len(get_war3_node_defs())
            self.lbl_count.setText(f"已显示常用/收藏/原生节点 · 输入多词即刻检索全部 {w_cnt} 个魔兽函数（Enter 创建）")
        else:
            more = f"（显示前 150 / 共 {total_matched} 项 · 回车创建）" if total_matched > 150 else f"（共 {total_matched} 项 · 回车创建）"
            self.lbl_count.setText(more)

    def _accept_item(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and len(data) == 2:
            self.selected_node_type, self.selected_pin_name = str(data[0]), str(data[1])
        else:
            self.selected_node_type = str(data or "")
            self.selected_pin_name = None
        self.accept()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            cur = self.list_widget.currentItem()
            if cur is not None:
                self._accept_item(cur)
                return
        elif key == Qt.Key.Key_Down:
            row = min(self.list_widget.count() - 1, self.list_widget.currentRow() + 1)
            self.list_widget.setCurrentRow(row)
            return
        elif key == Qt.Key.Key_Up:
            row = max(0, self.list_widget.currentRow() - 1)
            self.list_widget.setCurrentRow(row)
            return
        elif key == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)


# ---------------------------------------------------------------------------
# 物编 ID 选择弹窗（单位 / 技能 / 物品） & 地图区域选择弹窗（war3map.w3r）
# ---------------------------------------------------------------------------

class ObjectIdPickerDialog(QDialog):
    def __init__(
        self,
        parent: Optional[QWidget],
        category: str,
        entries: List[Tuple[str, str, bool]],
        current_id: str = "",
    ) -> None:
        super().__init__(parent)
        self.selected_id: str = current_id
        self._entries = entries
        cat_names = {
            "unit": "单位",
            "ability": "技能",
            "item": "物品",
            "buff": "魔法效果",
            "upgrade": "科技升级",
            "destructable": "可破坏物",
            "doodad": "装饰物",
        }
        self.setWindowTitle(f"选择魔兽{cat_names.get(category, '物编')} ID")
        self.resize(460, 480)

        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索四字码或中文名称（如 hfoo / 步兵 / 英雄）...")
        self.search.textChanged.connect(self._refresh)
        lay.addWidget(self.search)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(self._on_accept)
        lay.addWidget(self.list_widget, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self._refresh("")

    def _refresh(self, text: str) -> None:
        kw = text.strip().lower()
        self.list_widget.clear()
        shown = 0
        for obj_id, name, is_custom in self._entries:
            if kw and kw not in obj_id.lower() and kw not in name.lower():
                continue
            tag = "★自定义" if is_custom else "原版"
            item = QListWidgetItem(f"[{obj_id}]  {name}  ({tag})")
            item.setData(Qt.ItemDataRole.UserRole, obj_id)
            self.list_widget.addItem(item)
            shown += 1
            if shown >= 400:
                break
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _on_accept(self, *_args) -> None:
        cur = self.list_widget.currentItem()
        if cur is not None:
            self.selected_id = str(cur.data(Qt.ItemDataRole.UserRole) or "")
            self.accept()


class RegionPickerDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], regions: List[MapRegion]) -> None:
        super().__init__(parent)
        self.selected_region: Optional[MapRegion] = None
        self._regions = regions
        self.setWindowTitle("选择地图区域 (war3map.w3r)")
        self.resize(460, 400)

        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索区域名称...")
        self.search.textChanged.connect(self._refresh)
        lay.addWidget(self.search)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(self._on_accept)
        lay.addWidget(self.list_widget, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
        self._refresh("")

    def _refresh(self, text: str) -> None:
        kw = text.strip().lower()
        self.list_widget.clear()
        for r in self._regions:
            if kw and kw not in r.name.lower():
                continue
            cx = (r.left + r.right) * 0.5
            cy = (r.bottom + r.top) * 0.5
            item = QListWidgetItem(
                f"📍 {r.name}  ({r.left:.0f}, {r.bottom:.0f}) ~ ({r.right:.0f}, {r.top:.0f})  中心({cx:.0f}, {cy:.0f})"
            )
            item.setData(Qt.ItemDataRole.UserRole, r)
            self.list_widget.addItem(item)
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _on_accept(self, *_args) -> None:
        cur = self.list_widget.currentItem()
        if cur is not None:
            self.selected_region = cur.data(Qt.ItemDataRole.UserRole)
            self.accept()


class BlueprintAssetPickerDialog(QDialog):
    """UE5 风格资源浏览器弹窗：支持项目 assets/、地图 resource/、魔兽原版 MPQ，带 BLP/PNG 缩略图预览、WAV 试听与外部文件一键归档导入。"""

    def __init__(
        self,
        parent: Optional[QWidget],
        kind: str,
        entries: List[AssetEntry],
        current_path: str = "",
        *,
        project_root: Optional[Path] = None,
        map_lni_dir: Optional[Path] = None,
        war3_dir: Optional[str] = None,
    ) -> None:
        super().__init__(parent)
        self.kind = kind
        self.selected_path: str = current_path
        self._entries: List[AssetEntry] = list(entries)
        self._project_root = project_root
        self._map_lni_dir = map_lni_dir
        self._war3_dir = war3_dir
        self._scope = "all"
        self._asset_loader: Any = None

        kind_meta = {
            "model": ("✨ 选择模型 / 特效资源 (.mdx / .mdl)", "模型/特效 (*.mdx *.mdl);;所有文件 (*.*)"),
            "sound": ("🔊 选择音效 / 音乐资源 (.wav / .mp3)", "音频文件 (*.wav *.mp3 *.ogg *.flac);;所有文件 (*.*)"),
            "image": ("🖼 选择贴图 / 图标资源 (.blp / .png)", "贴图图标 (*.blp *.png *.jpg *.jpeg *.tga *.dds);;所有文件 (*.*)"),
        }
        title_str, self._file_filter = kind_meta.get(kind, kind_meta["model"])
        self.setWindowTitle(title_str)
        self.resize(740, 520)

        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        # 顶栏：范围切换 + 一键导入外部文件
        top = QHBoxLayout()
        top.setSpacing(4)
        self._scope_btns: Dict[str, QPushButton] = {}
        for skey, slbl in (("all", "全部"), ("project", "📂 项目资源"), ("map", "🗺 地图内置"), ("war3", "🛡 魔兽原版")):
            b = QPushButton(slbl)
            b.setCheckable(True)
            b.setChecked(skey == "all")
            b.clicked.connect(lambda _=False, k=skey: self._set_scope(k))
            top.addWidget(b)
            self._scope_btns[skey] = b
        top.addStretch(1)
        self.btn_import = QPushButton("📥 导入外部资源...")
        self.btn_import.setToolTip("选择本地文件并自动归档复制到项目 assets/ 目录（打包与启动测试自动同步进地图）")
        self.btn_import.setEnabled(project_root is not None)
        self.btn_import.clicked.connect(self._import_external)
        top.addWidget(self.btn_import)
        lay.addLayout(top)

        self.search = QLineEdit()
        self.search.setPlaceholderText("输入中文名或路径关键词筛选（支持空格多词，如：圣光 / 冰霜 / 弹道）...")
        self.search.textChanged.connect(self._refresh)
        lay.addWidget(self.search)

        body = QHBoxLayout()
        self.list_widget = QListWidget()
        self.list_widget.currentItemChanged.connect(self._on_item_selected)
        self.list_widget.itemDoubleClicked.connect(self._on_accept)
        body.addWidget(self.list_widget, 3)

        # 右侧预览与详情栏
        prev_card = QFrame()
        prev_card.setObjectName("Card")
        prev_card.setFixedWidth(250)
        pl = QVBoxLayout(prev_card)
        pl.setContentsMargins(10, 10, 10, 10)
        pl.setSpacing(8)

        self.lbl_preview = QLabel("预览区")
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview.setMinimumHeight(170)
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setStyleSheet("background: rgba(15, 23, 42, 0.72); border: 1px solid #334155; border-radius: 8px; padding: 8px;")
        pl.addWidget(self.lbl_preview)

        self.lbl_info = QLabel("请选择左侧资源条目")
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setStyleSheet("font-size: 11px;")
        pl.addWidget(self.lbl_info)

        if kind == "sound":
            snd_row = QHBoxLayout()
            self.btn_play = QPushButton("▶ 试听 WAV")
            self.btn_play.clicked.connect(self._audition_sound)
            self.btn_stop = QPushButton("⏹ 停止")
            self.btn_stop.setFixedWidth(64)
            self.btn_stop.clicked.connect(self._stop_sound)
            snd_row.addWidget(self.btn_play, 1)
            snd_row.addWidget(self.btn_stop)
            pl.addLayout(snd_row)

        pl.addStretch(1)
        body.addWidget(prev_card, 0)
        lay.addLayout(body, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self._refresh()

    def _ensure_loader(self) -> Any:
        if self._asset_loader is None:
            try:
                from ..terrain_editor.mdx_renderer import War3AssetLoader

                ld = War3AssetLoader()
                ld.configure(self._war3_dir, self._map_lni_dir, self._project_root)
                self._asset_loader = ld
            except Exception:
                self._asset_loader = False
        return self._asset_loader if self._asset_loader is not False else None

    def _set_scope(self, scope: str) -> None:
        self._scope = scope
        for k, b in self._scope_btns.items():
            b.setChecked(k == scope)
        self._refresh()

    def _refresh(self) -> None:
        tokens = [t for t in self.search.text().strip().lower().split() if t]
        self.list_widget.clear()
        src_badge = {"project": "📂项目", "map": "🗺地图", "war3": "🛡原版"}
        select_row = 0
        cur_low = (self.selected_path or "").replace("/", "\\").lower()
        for ent in self._entries:
            if self._scope != "all" and ent.source != self._scope:
                continue
            hay = f"{ent.label} {ent.path}".lower()
            if tokens and not all(t in hay for t in tokens):
                continue
            item = QListWidgetItem(f"[{src_badge.get(ent.source, ent.source)}] {ent.label}  —  {ent.path}")
            item.setData(Qt.ItemDataRole.UserRole, ent)
            self.list_widget.addItem(item)
            if cur_low and ent.path.replace("/", "\\").lower() == cur_low:
                select_row = self.list_widget.count() - 1
            if self.list_widget.count() >= 500:
                break
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(select_row)

    def _read_entry_bytes(self, ent: AssetEntry) -> Optional[bytes]:
        if ent.disk_path and Path(ent.disk_path).is_file():
            try:
                return Path(ent.disk_path).read_bytes()
            except Exception:
                return None
        ld = self._ensure_loader()
        if ld is not None:
            try:
                raw = ld.read_asset_bytes(ent.path)
                if raw is None and self.kind == "model" and ent.path.lower().endswith(".mdl"):
                    raw = ld.read_asset_bytes(ent.path[:-4] + ".mdx")
                return raw
            except Exception:
                return None
        return None

    def _on_item_selected(self, cur: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem] = None) -> None:
        if cur is None:
            return
        ent: Optional[AssetEntry] = cur.data(Qt.ItemDataRole.UserRole)
        if ent is None:
            return
        src_cn = {"project": "项目 assets/（打包自动同步）", "map": "地图 resource/", "war3": "魔兽原版 MPQ"}.get(ent.source, ent.source)
        sz_str = f"{ent.size_bytes / 1024:.1f} KB" if ent.size_bytes > 0 else "按需从 MPQ 读取"
        self.lbl_info.setText(f"名称：{ent.label}\n来源：{src_cn}\n体积：{sz_str}\n路径：{ent.path}")

        if self.kind == "image":
            raw = self._read_entry_bytes(ent)
            pm = self._decode_image_pixmap(ent.path, raw)
            if pm is not None and not pm.isNull():
                scaled = pm.scaled(210, 155, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                self.lbl_preview.setPixmap(scaled)
                self.lbl_info.setText(self.lbl_info.text() + f"\n尺寸：{pm.width()} × {pm.height()}")
            else:
                self.lbl_preview.setPixmap(QPixmap())
                self.lbl_preview.setText("🖼 暂未解码贴图预览\n（配置魔兽目录后可直读原版 BLP）")
        elif self.kind == "sound":
            self.lbl_preview.setPixmap(QPixmap())
            ext = Path(ent.path).suffix.upper() or ".WAV"
            self.lbl_preview.setText(f"🔊 音频资源 ({ext})\n{ent.label}\n\n点击下方「▶ 试听 WAV」即可试听")
        else:
            self.lbl_preview.setPixmap(QPixmap())
            raw = self._read_entry_bytes(ent) if ent.source != "war3" else None
            status = "✅ 本地文件已就绪" if (ent.disk_path and Path(ent.disk_path).is_file()) else (
                "✅ 魔兽内置原版路径" if ent.source == "war3" else ("✅ 可读取" if raw else "⚠ 待校验")
            )
            self.lbl_preview.setText(f"✨ 3D 模型 / 特效\n{ent.label}\n\n{status}")

    @staticmethod
    def _decode_image_pixmap(path_str: str, raw: Optional[bytes]) -> Optional[QPixmap]:
        if not raw:
            return None
        if path_str.lower().endswith(".blp"):
            try:
                from ..terrain_editor.blp_codec import decode_blp

                decoded = decode_blp(raw)
                if decoded is not None:
                    w, h, rgba = decoded
                    img = QImage(rgba, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
                    return QPixmap.fromImage(img)
            except Exception:
                return None
        pm = QPixmap()
        if pm.loadFromData(raw):
            return pm
        return None

    def _audition_sound(self) -> None:
        cur = self.list_widget.currentItem()
        if cur is None:
            return
        ent: Optional[AssetEntry] = cur.data(Qt.ItemDataRole.UserRole)
        if ent is None or sys.platform != "win32":
            return
        try:
            import winsound

            if ent.disk_path and Path(ent.disk_path).is_file() and ent.disk_path.lower().endswith(".wav"):
                winsound.PlaySound(ent.disk_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
                return
            raw = self._read_entry_bytes(ent)
            if raw and ent.path.lower().endswith(".wav"):
                winsound.PlaySound(raw, winsound.SND_MEMORY | winsound.SND_ASYNC)
            else:
                self.lbl_preview.setText("ℹ 当前仅支持直接试听 .wav 音频\n（.mp3 BGM 将在魔兽局内正常播放）")
        except Exception:
            pass

    def _stop_sound(self) -> None:
        if sys.platform == "win32":
            try:
                import winsound

                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass

    def _import_external(self) -> None:
        if self._project_root is None:
            return
        fpath, _ = QFileDialog.getOpenFileName(self, "导入外部资源到项目 assets/", str(self._project_root), self._file_filter)
        if not fpath:
            return
        try:
            rel_path = import_external_asset_to_project(Path(fpath), self._project_root, self.kind)
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", f"复制资源失败：\n{exc}")
            return
        self.selected_path = rel_path
        self._entries = scan_project_assets(self._project_root, self._map_lni_dir, self.kind)
        self._set_scope("project")

    def closeEvent(self, event) -> None:
        if self.kind == "sound":
            self._stop_sound()
        super().closeEvent(event)

    def _on_accept(self, *_args) -> None:
        cur = self.list_widget.currentItem()
        if cur is not None:
            ent: Optional[AssetEntry] = cur.data(Qt.ItemDataRole.UserRole)
            if ent is not None:
                self.selected_path = ent.path
                self.accept()


# ---------------------------------------------------------------------------
# 蓝图图形元素：引脚（Socket）、连线（Edge）、节点（Node）
# ---------------------------------------------------------------------------

NODE_HEADER_H = 32.0
NODE_PIN_ROW_H = 24.0
NODE_PAD_V = 8.0
NODE_MIN_W = 240.0
PIN_RADIUS = 6.0


def _make_bezier_path(p1: QPointF, p2: QPointF) -> QPainterPath:
    path = QPainterPath(p1)
    dx = max(48.0, abs(p2.x() - p1.x()) * 0.52)
    if p2.x() < p1.x():
        dx = max(72.0, (p1.x() - p2.x()) * 0.4 + 48.0)
    c1 = QPointF(p1.x() + dx, p1.y())
    c2 = QPointF(p2.x() - dx, p2.y())
    path.cubicTo(c1, c2, p2)
    return path


class BlueprintCommentBoxItem(QGraphicsItem):
    """UE5 风格注释分组框：支持标题条、颜色切换、右下角缩放，拖动时联动框内所有节点。"""

    HEADER_H = 30.0
    RESIZE_GRIP = 18.0

    def __init__(
        self,
        comment_data: Dict[str, Any],
        get_node_items: Callable[[], Dict[str, "BlueprintNodeItem"]],
        on_changed: Callable[[str, float, float, float, float], None],
        on_drag_started: Callable[[], None],
    ) -> None:
        super().__init__()
        self.comment_id: str = comment_data["id"]
        self.comment_data: Dict[str, Any] = comment_data
        self._get_node_items = get_node_items
        self._on_changed = on_changed
        self._on_drag_started = on_drag_started

        self._w = max(160.0, float(comment_data.get("w", 420.0)))
        self._h = max(100.0, float(comment_data.get("h", 260.0)))
        self._resizing = False
        self._resize_start_scene = QPointF()
        self._resize_start_wh = (self._w, self._h)
        self._drag_recorded = False
        self._last_pos = QPointF(float(comment_data.get("x", 0.0)), float(comment_data.get("y", 0.0)))
        self._contained_nodes: List["BlueprintNodeItem"] = []

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self.setZValue(-20.0)
        self.setPos(self._last_pos)

    def boundingRect(self) -> QRectF:
        return QRectF(-2.0, -2.0, self._w + 4.0, self._h + 4.0)

    def _in_resize_grip(self, local_pos: QPointF) -> bool:
        return (local_pos.x() >= self._w - self.RESIZE_GRIP) and (local_pos.y() >= self._h - self.RESIZE_GRIP)

    def hoverMoveEvent(self, event) -> None:
        if self._in_resize_grip(_event_pos(event)):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        self._drag_recorded = False
        if event.button() == Qt.MouseButton.LeftButton and self._in_resize_grip(_event_pos(event)):
            self._resizing = True
            self._resize_start_scene = event.scenePos()
            self._resize_start_wh = (self._w, self._h)
            self._on_drag_started()
            event.accept()
            return
        # 记录拖动开始时完全/中心位于框内的所有节点（UE5 联动拖拽）
        self._contained_nodes = []
        box_rect = QRectF(self.pos().x(), self.pos().y(), self._w, self._h)
        for nit in self._get_node_items().values():
            br = nit.boundingRect()
            center = nit.mapToScene(br.center())
            if box_rect.contains(center):
                self._contained_nodes.append(nit)
        self._last_pos = QPointF(self.pos())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._resizing:
            delta = event.scenePos() - self._resize_start_scene
            nw = max(160.0, round((self._resize_start_wh[0] + delta.x()) / 12.0) * 12.0)
            nh = max(100.0, round((self._resize_start_wh[1] + delta.y()) / 12.0) * 12.0)
            if nw != self._w or nh != self._h:
                self.prepareGeometryChange()
                self._w, self._h = nw, nh
                self._on_changed(self.comment_id, self.pos().x(), self.pos().y(), self._w, self._h)
                self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._resizing:
            self._resizing = False
            event.accept()
            return
        self._contained_nodes = []
        super().mouseReleaseEvent(event)
        # BlueprintGraphView emits sig_drag_finished after dispatching this release.

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and self.scene() is not None:
            if not self._drag_recorded:
                self._drag_recorded = True
                self._on_drag_started()
            pt: QPointF = value
            return QPointF(round(pt.x() / 12.0) * 12.0, round(pt.y() / 12.0) * 12.0)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged and self.scene() is not None:
            new_pos = self.pos()
            delta = new_pos - self._last_pos
            self._last_pos = QPointF(new_pos)
            if delta.x() != 0.0 or delta.y() != 0.0:
                for nit in self._contained_nodes:
                    if not nit.isSelected():
                        nit._drag_recorded = True
                        nit.setPos(nit.pos() + delta)
            self._on_changed(self.comment_id, new_pos.x(), new_pos.y(), self._w, self._h)
        return super().itemChange(change, value)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        base = QColor(str(self.comment_data.get("color") or "#3B82F6"))
        rect = QRectF(0.0, 0.0, self._w, self._h)

        # 半透明分组底板
        bg = QColor(base)
        bg.setAlpha(34)
        painter.setBrush(bg)
        border = QColor("#FACC15") if self.isSelected() else QColor(base.red(), base.green(), base.blue(), 175)
        painter.setPen(QPen(border, 2.2 if self.isSelected() else 1.4))
        painter.drawRoundedRect(rect, 10.0, 10.0)

        # 顶部标题条
        hdr = QRectF(0.0, 0.0, self._w, self.HEADER_H)
        hdr_path = QPainterPath()
        hdr_path.addRoundedRect(hdr, 10.0, 10.0)
        hdr_path.addRect(QRectF(0.0, self.HEADER_H - 10.0, self._w, 10.0))
        hcol = QColor(base)
        hcol.setAlpha(148)
        painter.setBrush(hcol)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(hdr_path)

        painter.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
        painter.setPen(QColor("#F8FAFC"))
        painter.drawText(
            QRectF(12.0, 0.0, self._w - 24.0, self.HEADER_H),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            str(self.comment_data.get("title") or "逻辑分组"),
        )

        # 右下角缩放手柄
        grip_col = QColor(226, 232, 240, 145)
        painter.setPen(QPen(grip_col, 1.5))
        painter.drawLine(QPointF(self._w - 13, self._h - 4), QPointF(self._w - 4, self._h - 13))
        painter.drawLine(QPointF(self._w - 8, self._h - 4), QPointF(self._w - 4, self._h - 8))


class BlueprintEdgeItem(QGraphicsPathItem):
    """节点之间的贝塞尔连线（支持 UE5 试运行炽橙色执行流高亮与选中节点关联连线强调）。"""

    def __init__(
        self,
        edge_id: str,
        from_node: str,
        from_pin: str,
        to_node: str,
        to_pin: str,
        pin_type: str,
        is_sim_active: bool = False,
    ) -> None:
        super().__init__()
        self.edge_id = edge_id
        self.from_node = from_node
        self.from_pin = from_pin
        self.to_node = to_node
        self.to_pin = to_pin
        self.pin_type = pin_type
        self.is_sim_active = is_sim_active
        self.is_focus_linked = False

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setZValue(2.0 if is_sim_active else 1.0)
        self._p1 = QPointF()
        self._p2 = QPointF()

    def update_endpoints(self, p1: QPointF, p2: QPointF) -> None:
        self._p1 = p1
        self._p2 = p2
        self.setPath(_make_bezier_path(p1, p2))

    def shape(self) -> QPainterPath:
        stroker = QPainterPathStroker()
        stroker.setWidth(12.0)
        return stroker.createStroke(self.path())

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        base_col = QColor(pin_color(self.pin_type))
        width = 3.2 if self.pin_type == "exec" else 2.4
        if self.is_sim_active:
            outer = QPen(QColor(249, 115, 22, 125), width + 6.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(outer)
            painter.drawPath(self.path())
            mid = QPen(QColor("#F97316"), width + 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(mid)
            painter.drawPath(self.path())
            core = QPen(QColor("#FEF08A"), max(1.6, width - 0.6), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(core)
            painter.drawPath(self.path())
            return
        if self.isSelected():
            glow = QPen(QColor("#FACC15"), width + 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(glow)
            painter.drawPath(self.path())
        elif self.is_focus_linked:
            glow_col = QColor(base_col)
            glow_col.setAlpha(110)
            painter.setPen(QPen(glow_col, width + 3.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(self.path())
            width += 0.7
            base_col = base_col.lighter(120)
        pen = QPen(base_col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawPath(self.path())


class BlueprintNodeItem(QGraphicsItem):
    """UE5 风格蓝图节点图元（支持紧凑中继点、F9 断点红点、单步金框、孤立告警与炽橙高亮）。"""

    def __init__(
        self,
        node_data: Dict[str, Any],
        node_def: NodeDef,
        connected_inputs: Set[str],
        connected_outputs: Set[str],
        on_moved: Callable[[str, float, float], None],
        on_drag_started: Callable[[], None],
        is_unreachable: bool = False,
        is_sim_active: bool = False,
        is_sim_current: bool = False,
        has_breakpoint: bool = False,
        reroute_color: Optional[str] = None,
        header_color: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.node_id: str = node_data["id"]
        self.node_data: Dict[str, Any] = node_data
        self.node_def: NodeDef = node_def
        self.connected_inputs: Set[str] = set(connected_inputs)
        self.connected_outputs: Set[str] = set(connected_outputs)
        self._on_moved = on_moved
        self._on_drag_started = on_drag_started
        self._drag_recorded = False
        self.is_unreachable: bool = is_unreachable
        self.is_sim_active: bool = is_sim_active
        self.is_sim_current: bool = is_sim_current
        self.has_breakpoint: bool = has_breakpoint
        self.is_reroute: bool = node_def.node_type in ("reroute_exec", "reroute_data")
        self._reroute_color: str = reroute_color or ("#F8FAFC" if node_def.node_type == "reroute_exec" else "#94A3B8")
        self._header_color: Optional[str] = header_color
        self._hovered_pin: Optional[Tuple[str, bool]] = None

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self.setZValue(14.0 if is_sim_current else (12.0 if is_sim_active else 10.0))

        if self.is_reroute:
            self._comment_h = 0.0
            self._width = 30.0
            self._height = 24.0
        else:
            self._comment_h = 20.0 if node_data.get("comment") else 0.0
            rows = max(len(node_def.inputs), len(node_def.outputs), 1)
            title_text = node_data.get("title") or node_def.title
            max_in_len = max((len(p.label) + (10 if p.name not in self.connected_inputs and p.pin_type != "exec" else 0) for p in node_def.inputs), default=0)
            max_out_len = max((len(p.label) for p in node_def.outputs), default=0)
            pin_based_w = (max_in_len + max_out_len) * 6.8 + 56.0
            title_based_w = len(title_text) * 9.8 + 86.0
            self._width = max(NODE_MIN_W, min(390.0, max(title_based_w, pin_based_w)))
            self._height = NODE_HEADER_H + self._comment_h + NODE_PAD_V * 2 + rows * NODE_PIN_ROW_H

        self._in_pin_pos: Dict[str, QPointF] = {}
        self._out_pin_pos: Dict[str, QPointF] = {}
        self._compute_pin_positions()

        self.setPos(float(node_data.get("x", 0.0)), float(node_data.get("y", 0.0)))
        capability_hints = _node_capability_hints(node_def)
        tooltip = node_def.description
        if capability_hints:
            tooltip = f"{tooltip}\n兼容性提示: {' / '.join(capability_hints)}".strip()
        self.setToolTip(tooltip)

    def _compute_pin_positions(self) -> None:
        self._in_pin_pos.clear()
        self._out_pin_pos.clear()
        if self.is_reroute:
            if self.node_def.inputs:
                self._in_pin_pos[self.node_def.inputs[0].name] = QPointF(2.0, self._height * 0.5)
            if self.node_def.outputs:
                self._out_pin_pos[self.node_def.outputs[0].name] = QPointF(self._width - 2.0, self._height * 0.5)
            return
        y0 = NODE_HEADER_H + self._comment_h + NODE_PAD_V + NODE_PIN_ROW_H * 0.5
        for idx, pin in enumerate(self.node_def.inputs):
            self._in_pin_pos[pin.name] = QPointF(0.0, y0 + idx * NODE_PIN_ROW_H)
        for idx, pin in enumerate(self.node_def.outputs):
            self._out_pin_pos[pin.name] = QPointF(self._width, y0 + idx * NODE_PIN_ROW_H)

    def pin_scene_pos(self, pin_name: str, *, is_input: bool) -> QPointF:
        local = (self._in_pin_pos if is_input else self._out_pin_pos).get(pin_name, QPointF())
        return self.mapToScene(local)

    def hit_test_pin(self, scene_pos: QPointF, radius: float = 18.0) -> Optional[Tuple[str, bool, PinDef]]:
        local = self.mapFromScene(scene_pos)
        for pin in self.node_def.inputs:
            pt = self._in_pin_pos[pin.name]
            if (local - pt).manhattanLength() <= radius * 1.45:
                return (pin.name, True, pin)
        for pin in self.node_def.outputs:
            pt = self._out_pin_pos[pin.name]
            if (local - pt).manhattanLength() <= radius * 1.45:
                return (pin.name, False, pin)
        return None

    def hit_test_editable_pin_row(self, scene_pos: QPointF) -> Optional[PinDef]:
        """命中节点内未连接的字面量/枚举输入引脚行，供双击原地快捷改值。"""
        if self.is_reroute:
            return None
        local = self.mapFromScene(scene_pos)
        if local.x() < 8.0 or local.x() > self._width * 0.78:
            return None
        for pin in self.node_def.inputs:
            if pin.pin_type in ("exec", "unit", "player", "point"):
                continue
            if pin.name in self.connected_inputs:
                continue
            pt = self._in_pin_pos.get(pin.name)
            if pt is not None and abs(local.y() - pt.y()) <= NODE_PIN_ROW_H * 0.5:
                return pin
        return None

    def hoverMoveEvent(self, event) -> None:
        hit = self.hit_test_pin(self.mapToScene(_event_pos(event)))
        new_hov = (hit[0], hit[1]) if hit is not None else None
        if new_hov != self._hovered_pin:
            self._hovered_pin = new_hov
            self.update()
        if hit is not None:
            pin_name, is_input, pin_def = hit
            side = "输入" if is_input else "输出"
            extra = " · 双击行可直接改值" if (is_input and pin_def.pin_type not in ("exec", "unit", "player", "point") and pin_name not in self.connected_inputs) else ""
            self.setToolTip(
                f"{side}引脚：{pin_def.label or pin_name} ({pin_type_label(pin_def.pin_type)})\n"
                f"拖拽或点击连线（拖到空白处可自动搜索并连线）· Alt+点击秒断{extra}"
            )
        else:
            warn = "\n⚠ 此节点未接入任何事件执行流，编译后不会执行。" if self.is_unreachable else ""
            self.setToolTip(self.node_def.description + "\n💡 双击未连线输入参数行可直接原地编辑数值/枚举" + warn)
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        if self._hovered_pin is not None:
            self._hovered_pin = None
            self.update()
        super().hoverLeaveEvent(event)

    def boundingRect(self) -> QRectF:
        return QRectF(-12.0, -6.0, self._width + 24.0, self._height + 12.0)

    def _format_inline_val(self, pin: PinDef) -> str:
        val = self.node_data.get("values", {}).get(pin.name, pin.default)
        if val is None or val == "":
            return ""
        s = strip_war3_enum_const(val) if pin.picker.startswith("war3_enum:") else str(val).replace("\n", " ")
        if len(s) > 16:
            s = s[:15] + "…"
        return s

    def _draw_socket(
        self,
        painter: QPainter,
        center: QPointF,
        pin: PinDef,
        connected: bool,
        *,
        hovered: bool = False,
    ) -> None:
        col = QColor(pin_color(pin.pin_type))
        if hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            glow = QColor(col)
            glow.setAlpha(115)
            painter.setBrush(glow)
            painter.drawEllipse(center, PIN_RADIUS + 4.8, PIN_RADIUS + 4.8)
        if pin.pin_type == "exec":
            poly = QPolygonF([
                QPointF(center.x() - 5.5, center.y() - 6.0),
                QPointF(center.x() + 1.5, center.y() - 6.0),
                QPointF(center.x() + 6.5, center.y()),
                QPointF(center.x() + 1.5, center.y() + 6.0),
                QPointF(center.x() - 5.5, center.y() + 6.0),
            ])
            painter.setPen(QPen(col.lighter(130) if hovered else col, 2.2 if hovered else 1.8))
            painter.setBrush(QBrush(col) if connected else QBrush(QColor("#111827")))
            painter.drawPolygon(poly)
        else:
            painter.setPen(QPen(col.lighter(130) if hovered else col, 2.4 if hovered else 2.0))
            painter.setBrush(QBrush(col) if connected else QBrush(QColor("#111827")))
            painter.drawEllipse(center, PIN_RADIUS + (1.0 if hovered else 0.0), PIN_RADIUS + (1.0 if hovered else 0.0))

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.0, 0.0, self._width, self._height)

        # UE5 紧凑型中继点渲染
        if self.is_reroute:
            col = QColor("#F97316") if self.is_sim_active else QColor(self._reroute_color)
            if self.is_sim_active:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(249, 115, 22, 95))
                painter.drawRoundedRect(rect.adjusted(-4, -4, 4, 4), 14.0, 14.0)
            painter.setBrush(QColor(20, 26, 38, 240))
            border_pen = QPen(QColor("#FACC15") if self.isSelected() else col, 2.2)
            painter.setPen(border_pen)
            painter.drawRoundedRect(rect, 11.0, 11.0)
            painter.setBrush(col)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(self._width * 0.5, self._height * 0.5), 4.5, 4.5)
            return

        # 试运行单步当前焦点金光 / 炽橙光晕（UE5 标志性执行高亮）
        if self.is_sim_current:
            painter.setPen(QPen(QColor(250, 204, 21, 185), 8.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-3.5, -3.5, 3.5, 3.5), 13.0, 13.0)
        elif self.is_sim_active:
            painter.setPen(QPen(QColor(249, 115, 22, 130), 6.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(-2.5, -2.5, 2.5, 2.5), 12.0, 12.0)

        # 阴影
        shadow_rect = rect.translated(3.0, 4.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 95))
        painter.drawRoundedRect(shadow_rect, 10.0, 10.0)

        # 主体背景
        body_path = QPainterPath()
        body_path.addRoundedRect(rect, 10.0, 10.0)
        painter.setBrush(QColor(23, 29, 43, 242))
        painter.drawPath(body_path)

        # 顶部渐变标题条
        cat_col = QColor(
            self._header_color
            or CATEGORY_META.get(self.node_def.category, {}).get("color", "#334155")
        )
        header_rect = QRectF(0.0, 0.0, self._width, NODE_HEADER_H)
        header_path = QPainterPath()
        header_path.addRoundedRect(header_rect, 10.0, 10.0)
        header_path.addRect(QRectF(0.0, NODE_HEADER_H - 10.0, self._width, 10.0))
        grad = QLinearGradient(0.0, 0.0, self._width, NODE_HEADER_H)
        grad.setColorAt(0.0, cat_col.lighter(112))
        grad.setColorAt(1.0, cat_col.darker(130))
        painter.save()
        painter.setClipPath(body_path)
        painter.setBrush(grad)
        painter.drawPath(header_path)
        painter.restore()

        # 标题文字 + 徽章（EVENT / PURE / ⚠孤立）
        title_font = QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold)
        painter.setFont(title_font)
        painter.setPen(QColor("#F8FAFC"))
        title = self.node_data.get("title") or self.node_def.title
        badge = "EVENT" if self.node_def.is_event else ("PURE" if self.node_def.pure else ("⚠未接" if self.is_unreachable else ""))
        title_w = self._width - (58.0 if badge else 18.0)
        painter.drawText(
            QRectF(10.0, 0.0, title_w, NODE_HEADER_H),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            title,
        )
        if badge:
            badge_font = QFont("Consolas", 7, QFont.Weight.Bold)
            painter.setFont(badge_font)
            badge_rect = QRectF(self._width - 48.0, 8.0, 40.0, 16.0)
            if self.is_unreachable:
                painter.setBrush(QColor(245, 158, 11, 210))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(badge_rect, 4.0, 4.0)
                painter.setPen(QColor("#111827"))
            else:
                painter.setBrush(QColor(0, 0, 0, 85))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(badge_rect, 4.0, 4.0)
                painter.setPen(QColor("#E2E8F0"))
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge)

        # 节点注释条
        if self._comment_h > 0:
            c_rect = QRectF(8.0, NODE_HEADER_H + 2.0, self._width - 16.0, self._comment_h - 2.0)
            painter.setFont(QFont("Microsoft YaHei UI", 8))
            painter.setPen(QColor("#94A3B8"))
            painter.drawText(c_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, str(self.node_data.get("comment") or ""))

        # 引脚绘制
        pin_font = QFont("Microsoft YaHei UI", 8)
        val_font = QFont("Consolas", 8)

        for pin in self.node_def.inputs:
            pt = self._in_pin_pos[pin.name]
            is_conn = pin.name in self.connected_inputs
            is_hov = self._hovered_pin == (pin.name, True)
            self._draw_socket(painter, pt, pin, is_conn, hovered=is_hov)
            preview = ""
            if not is_conn and pin.pin_type != "exec":
                preview = self._format_inline_val(pin)
            if preview:
                # 绘制 UE5 风格可双击编辑内联值胶囊
                lbl_w = min(self._width * 0.42, max(36.0, len(pin.label) * 7.2 + 6.0))
                painter.setFont(pin_font)
                painter.setPen(QColor("#CBD5E1"))
                painter.drawText(
                    QRectF(12.0, pt.y() - 10.0, lbl_w, 20.0),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    pin.label,
                )
                pill_x = 12.0 + lbl_w + 4.0
                pill_w = max(28.0, min(self._width * 0.72 - pill_x, len(preview) * 6.8 + 12.0))
                if pill_w >= 26.0:
                    pill_rect = QRectF(pill_x, pt.y() - 8.5, pill_w, 17.0)
                    painter.setBrush(QColor(15, 23, 42, 220))
                    painter.setPen(QPen(QColor(pin_color(pin.pin_type)).darker(120), 1.0))
                    painter.drawRoundedRect(pill_rect, 4.0, 4.0)
                    painter.setFont(val_font)
                    painter.setPen(QColor("#F8FAFC"))
                    painter.drawText(
                        pill_rect.adjusted(4.0, 0.0, -4.0, 0.0),
                        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                        preview,
                    )
            else:
                painter.setFont(pin_font)
                painter.setPen(QColor("#E2E8F0") if (is_conn or pin.pin_type == "exec") else QColor("#CBD5E1"))
                painter.drawText(
                    QRectF(12.0, pt.y() - 10.0, self._width * 0.65, 20.0),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    pin.label,
                )

        painter.setFont(pin_font)
        for pin in self.node_def.outputs:
            pt = self._out_pin_pos[pin.name]
            is_conn = pin.name in self.connected_outputs
            is_hov = self._hovered_pin == (pin.name, False)
            self._draw_socket(painter, pt, pin, is_conn, hovered=is_hov)
            painter.setPen(QColor("#E2E8F0"))
            painter.drawText(
                QRectF(self._width * 0.48, pt.y() - 10.0, self._width * 0.52 - 12.0, 20.0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                pin.label,
            )

        # 边框与选中/试运行发光
        if self.is_sim_current:
            painter.setPen(QPen(QColor("#FACC15"), 3.0))
        elif self.isSelected():
            painter.setPen(QPen(QColor("#60A5FA"), 2.4))
        elif self.is_sim_active:
            painter.setPen(QPen(QColor("#F97316"), 2.6))
        elif self.is_unreachable:
            painter.setPen(QPen(QColor(245, 158, 11, 165), 1.6, Qt.PenStyle.DashLine))
        else:
            painter.setPen(QPen(QColor(148, 163, 184, 80), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 10.0, 10.0)

        # UE5 标志性红色断点圆点（F9 切换）
        if self.has_breakpoint:
            bp_c = QPointF(6.0, 4.0)
            painter.setPen(QPen(QColor("#FEF2F2"), 1.8))
            painter.setBrush(QColor("#EF4444"))
            painter.drawEllipse(bp_c, 7.5, 7.5)

    def mousePressEvent(self, event) -> None:
        self._drag_recorded = False
        super().mousePressEvent(event)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: Any) -> Any:
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and self.scene() is not None:
            if not self._drag_recorded:
                self._drag_recorded = True
                self._on_drag_started()
            pt: QPointF = value
            return QPointF(round(pt.x() / 12.0) * 12.0, round(pt.y() / 12.0) * 12.0)
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged and self.scene() is not None:
            pos = self.pos()
            self._on_moved(self.node_id, pos.x(), pos.y())
        return super().itemChange(change, value)


# ---------------------------------------------------------------------------
# 画布视图（网格、平移缩放、磁吸拉线、拖线空白处智能建节点）
# ---------------------------------------------------------------------------

class BlueprintGraphView(QGraphicsView):
    sig_connect_pins = Signal(str, str, str, str)  # from_node, from_pin, to_node, to_pin
    sig_spawn_node = Signal(str, float, float)  # node_type, x, y
    sig_spawn_var = Signal(str, float, float, bool)  # var_name, x, y, is_set
    sig_spawn_and_connect = Signal(str, float, float, str, str, str, bool)
    # new_type, x, y, new_pin, start_node, start_pin, start_is_input
    sig_disconnect_pin = Signal(str, str, bool)  # node_id, pin_name, is_input
    sig_disconnect_node = Signal(str)  # node_id
    sig_toggle_favorite = Signal(str)  # node_type
    sig_quick_edit_pin = Signal(str, str, QPoint)  # node_id, pin_name, global_pos
    sig_split_edge_reroute = Signal(str, float, float)  # edge_id, scene_x, scene_y
    sig_slice_edges = Signal(list)  # list[edge_id]
    sig_create_comment = Signal()
    sig_edit_comment = Signal(str)  # comment_id
    sig_set_comment_color = Signal(str, str)  # comment_id, hex_color
    sig_align_selected = Signal()
    sig_open_find = Signal()
    sig_toggle_breakpoint = Signal()
    sig_delete_selected = Signal()
    sig_duplicate_selected = Signal()
    sig_zoom_changed = Signal(float)
    sig_viewport_changed = Signal()
    sig_drag_finished = Signal()

    def __init__(self, scene: QGraphicsScene, parent: Optional[QWidget] = None) -> None:
        super().__init__(scene, parent)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.BoundingRectViewportUpdate)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setBackgroundBrush(QColor("#0F131D"))
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

        # 可选外部上下文回调（用于最近使用、收藏、拔插重连）
        self.get_recent_nodes: Optional[Callable[[], List[str]]] = None
        self.get_favorite_nodes: Optional[Callable[[], List[str]]] = None
        self.detach_input_for_replug: Optional[Callable[[str, str], Optional[Tuple[BlueprintNodeItem, str, PinDef]]]] = None

        self._zoom = 1.0
        self._panning = False
        self._space_held = False
        self._space_panned = False
        self._pan_start = QPoint()
        self._right_press_pos = QPoint()
        self._right_moved = False

        # 拉线状态（同时支持拖拽连线 + 单击锁线连线）
        self._dragging_wire = False
        self._click_wire_latched = False
        self._drag_start_node: str = ""
        self._drag_start_pin: str = ""
        self._drag_start_is_input: bool = False
        self._drag_start_pin_def: Optional[PinDef] = None
        self._drag_start_scene_pos = QPointF()
        self._drag_start_view_pos = QPoint()
        self._preview_wire: Optional[QGraphicsPathItem] = None

        # Alt + 拖拽切线刀（UE5 / Houdini 经典手势）
        self._slicing = False
        self._slice_points: List[QPointF] = []
        self._slice_item: Optional[QGraphicsPathItem] = None

        self.horizontalScrollBar().valueChanged.connect(lambda _v: self.sig_viewport_changed.emit())
        self.verticalScrollBar().valueChanged.connect(lambda _v: self.sig_viewport_changed.emit())

    def dragEnterEvent(self, event) -> None:
        md = event.mimeData()
        if md.hasFormat("application/x-war3py-bp-node") or md.hasFormat("application/x-war3py-bp-var"):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        md = event.mimeData()
        if md.hasFormat("application/x-war3py-bp-node") or md.hasFormat("application/x-war3py-bp-var"):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        md = event.mimeData()
        scene_pos = self.mapToScene(event.position().toPoint())
        if md.hasFormat("application/x-war3py-bp-node"):
            ntype = bytes(md.data("application/x-war3py-bp-node")).decode("utf-8", errors="ignore").strip()
            if ntype:
                self.sig_spawn_node.emit(ntype, scene_pos.x() - 100.0, scene_pos.y() - 24.0)
                event.acceptProposedAction()
                return
        if md.hasFormat("application/x-war3py-bp-var"):
            vname = bytes(md.data("application/x-war3py-bp-var")).decode("utf-8", errors="ignore").strip()
            if vname:
                is_set = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
                self.sig_spawn_var.emit(vname, scene_pos.x() - 90.0, scene_pos.y() - 24.0, is_set)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _cancel_wire_drag(self) -> None:
        self._dragging_wire = False
        self._click_wire_latched = False
        if self._preview_wire is not None:
            self.scene().removeItem(self._preview_wire)
            self._preview_wire = None
        self._drag_start_pin_def = None

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        painter.fillRect(rect, QColor("#0F131D"))
        left = int(rect.left())
        right = int(rect.right())
        top = int(rect.top())
        bottom = int(rect.bottom())

        minor = 24
        major = 120

        first_x = left - (left % minor)
        first_y = top - (top % minor)
        painter.setPen(QPen(QColor(255, 255, 255, 11), 1.0))
        for x in range(first_x, right + minor, minor):
            painter.drawLine(x, top, x, bottom)
        for y in range(first_y, bottom + minor, minor):
            painter.drawLine(left, y, right, y)

        first_mx = left - (left % major)
        first_my = top - (top % major)
        painter.setPen(QPen(QColor(148, 163, 184, 28), 1.2))
        for x in range(first_mx, right + major, major):
            painter.drawLine(x, top, x, bottom)
        for y in range(first_my, bottom + major, major):
            painter.drawLine(left, y, right, y)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.12 if delta > 0 else (1.0 / 1.12)
        new_zoom = max(0.25, min(2.2, self._zoom * factor))
        applied = new_zoom / self._zoom
        self._zoom = new_zoom
        self.scale(applied, applied)
        self.sig_zoom_changed.emit(self._zoom)
        self.sig_viewport_changed.emit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.sig_viewport_changed.emit()

    def _find_pin_at(self, scene_pos: QPointF) -> Optional[Tuple[BlueprintNodeItem, str, bool, PinDef]]:
        for item in self.scene().items(QRectF(scene_pos.x() - 22, scene_pos.y() - 22, 44, 44)):
            if isinstance(item, BlueprintNodeItem):
                hit = item.hit_test_pin(scene_pos)
                if hit is not None:
                    return (item, hit[0], hit[1], hit[2])
        return None

    def _is_drag_target_compatible(
        self,
        target_node: BlueprintNodeItem,
        target_is_input: bool,
        target_def: PinDef,
    ) -> bool:
        if self._drag_start_pin_def is None:
            return False
        if target_node.node_id == self._drag_start_node:
            return False
        if target_is_input == self._drag_start_is_input:
            return False
        if not self._drag_start_is_input and target_is_input:
            return is_pin_type_compatible(self._drag_start_pin_def.pin_type, target_def.pin_type)
        return is_pin_type_compatible(target_def.pin_type, self._drag_start_pin_def.pin_type)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            if self._click_wire_latched:
                self._cancel_wire_drag()
            self._panning = True
            self._pan_start = _event_pos(event)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if event.button() == Qt.MouseButton.RightButton:
            if self._click_wire_latched:
                self._cancel_wire_drag()
                event.accept()
                return
            self._right_press_pos = _event_pos(event)
            self._right_moved = False
            self._panning = True
            self._pan_start = _event_pos(event)
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            # 空格 + 左键拖拽平移画布（Photoshop/Figma 习惯）
            if self._space_held:
                self._panning = True
                self._space_panned = True
                self._pan_start = _event_pos(event)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return

            scene_pos = self.mapToScene(_event_pos(event))
            # 单击锁线模式下：点击目标引脚立即完成连线，点击空白处结束/弹窗
            if self._click_wire_latched:
                self._finish_wire_drag(scene_pos, _event_pos(event), allow_latch=False)
                event.accept()
                return

            alt_down = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
            hit = self._find_pin_at(scene_pos)
            if hit is not None:
                node_item, pin_name, is_input, pin_def = hit
                if alt_down:
                    # UE5: Alt + 点击引脚秒断连线
                    self.sig_disconnect_pin.emit(node_item.node_id, pin_name, is_input)
                    event.accept()
                    return
                # UE5 拔插重连：拖拽已有连线的输入引脚时，自动拔出旧线并从源输出引脚重新拉线
                if (
                    is_input
                    and pin_name in node_item.connected_inputs
                    and pin_def.pin_type != "exec"
                    and self.detach_input_for_replug is not None
                ):
                    replug = self.detach_input_for_replug(node_item.node_id, pin_name)
                    if replug is not None:
                        src_node_item, src_pin_name, src_pin_def = replug
                        self._start_wire_drag(src_node_item, src_pin_name, False, src_pin_def, _event_pos(event))
                        event.accept()
                        return
                self._start_wire_drag(node_item, pin_name, is_input, pin_def, _event_pos(event))
                event.accept()
                return
            if alt_down:
                # UE5: Alt + 左键拖拽切线刀
                self._slicing = True
                self._slice_points = [scene_pos]
                if self._slice_item is not None:
                    self.scene().removeItem(self._slice_item)
                knife = QGraphicsPathItem()
                knife.setZValue(60.0)
                knife.setPen(QPen(QColor("#EF4444"), 2.4, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap))
                self.scene().addItem(knife)
                self._slice_item = knife
                self.setCursor(Qt.CursorShape.CrossCursor)
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._click_wire_latched:
                self._cancel_wire_drag()
            sp = self.mapToScene(_event_pos(event))
            item = self.itemAt(_event_pos(event))
            if isinstance(item, BlueprintNodeItem):
                edit_pin = item.hit_test_editable_pin_row(sp)
                if edit_pin is not None:
                    self.sig_quick_edit_pin.emit(item.node_id, edit_pin.name, self.mapToGlobal(_event_pos(event)))
                    event.accept()
                    return
            if isinstance(item, BlueprintEdgeItem):
                self.sig_split_edge_reroute.emit(item.edge_id, sp.x(), sp.y())
                event.accept()
                return
            if isinstance(item, BlueprintCommentBoxItem):
                self.sig_edit_comment.emit(item.comment_id)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def _start_wire_drag(
        self,
        node_item: BlueprintNodeItem,
        pin_name: str,
        is_input: bool,
        pin_def: PinDef,
        view_pos: QPoint,
    ) -> None:
        self._dragging_wire = True
        self._click_wire_latched = False
        self._drag_start_node = node_item.node_id
        self._drag_start_pin = pin_name
        self._drag_start_is_input = is_input
        self._drag_start_pin_def = pin_def
        self._drag_start_scene_pos = node_item.pin_scene_pos(pin_name, is_input=is_input)
        self._drag_start_view_pos = view_pos

        if self._preview_wire is not None:
            self.scene().removeItem(self._preview_wire)
        wire = QGraphicsPathItem()
        wire.setZValue(50.0)
        pen = QPen(QColor(pin_color(pin_def.pin_type)), 2.8, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap)
        wire.setPen(pen)
        self.scene().addItem(wire)
        self._preview_wire = wire

    def mouseMoveEvent(self, event) -> None:
        if self._panning:
            delta = _event_pos(event) - self._pan_start
            if (_event_pos(event) - self._right_press_pos).manhattanLength() > 5:
                self._right_moved = True
            self._pan_start = _event_pos(event)
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return

        if self._slicing and self._slice_item is not None:
            cur_scene = self.mapToScene(_event_pos(event))
            self._slice_points.append(cur_scene)
            path = QPainterPath(self._slice_points[0])
            for pt in self._slice_points[1:]:
                path.lineTo(pt)
            self._slice_item.setPath(path)
            event.accept()
            return

        if (self._dragging_wire or self._click_wire_latched) and self._preview_wire is not None and self._drag_start_pin_def is not None:
            cur_scene = self.mapToScene(_event_pos(event))
            target_pt = cur_scene
            pen = QPen(QColor(pin_color(self._drag_start_pin_def.pin_type)), 2.8, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap)

            hit = self._find_pin_at(cur_scene)
            if hit is not None:
                t_node, t_pin, t_is_in, t_def = hit
                if self._is_drag_target_compatible(t_node, t_is_in, t_def):
                    # 磁吸到目标引脚并变实心亮绿
                    target_pt = t_node.pin_scene_pos(t_pin, is_input=t_is_in)
                    pen = QPen(QColor("#22C55E"), 3.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                elif t_node.node_id != self._drag_start_node:
                    # 类型不兼容提示红虚线
                    pen = QPen(QColor("#EF4444"), 2.8, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap)

            self._preview_wire.setPen(pen)
            if self._drag_start_is_input:
                p1, p2 = target_pt, self._drag_start_scene_pos
            else:
                p1, p2 = self._drag_start_scene_pos, target_pt
            self._preview_wire.setPath(_make_bezier_path(p1, p2))
            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._panning and event.button() in (
            Qt.MouseButton.MiddleButton,
            Qt.MouseButton.RightButton,
            Qt.MouseButton.LeftButton,
        ):
            was_right_click = event.button() == Qt.MouseButton.RightButton and not self._right_moved
            self._panning = False
            self.setCursor(Qt.CursorShape.OpenHandCursor if self._space_held else Qt.CursorShape.ArrowCursor)
            event.accept()
            if was_right_click:
                self._open_context_menu(_event_pos(event))
            return

        if self._slicing and event.button() == Qt.MouseButton.LeftButton:
            self._slicing = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            hit_edges: List[str] = []
            if self._slice_item is not None:
                knife_path = self._slice_item.path()
                self.scene().removeItem(self._slice_item)
                self._slice_item = None
                if len(self._slice_points) >= 2:
                    for it in self.scene().items(knife_path, Qt.ItemSelectionMode.IntersectsItemShape):
                        if isinstance(it, BlueprintEdgeItem):
                            hit_edges.append(it.edge_id)
            self._slice_points.clear()
            if hit_edges:
                self.sig_slice_edges.emit(hit_edges)
            event.accept()
            return

        if self._dragging_wire and event.button() == Qt.MouseButton.LeftButton:
            scene_pos = self.mapToScene(_event_pos(event))
            self._finish_wire_drag(scene_pos, _event_pos(event), allow_latch=True)
            event.accept()
            return

        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.sig_drag_finished.emit()

    def _finish_wire_drag(self, scene_pos: QPointF, view_pos: QPoint, *, allow_latch: bool = False) -> None:
        # 若只是轻点引脚（未拖动），进入「单击锁线」模式，再点目标引脚即可连线（触控板福音）
        if allow_latch and (view_pos - self._drag_start_view_pos).manhattanLength() < 7:
            self._dragging_wire = False
            self._click_wire_latched = True
            return

        self._dragging_wire = False
        self._click_wire_latched = False
        if self._preview_wire is not None:
            self.scene().removeItem(self._preview_wire)
            self._preview_wire = None

        if self._drag_start_pin_def is None:
            return

        hit = self._find_pin_at(scene_pos)
        if hit is not None:
            target_node, target_pin, target_is_input, target_def = hit
            if self._is_drag_target_compatible(target_node, target_is_input, target_def):
                if not self._drag_start_is_input and target_is_input:
                    self.sig_connect_pins.emit(self._drag_start_node, self._drag_start_pin, target_node.node_id, target_pin)
                else:
                    self.sig_connect_pins.emit(target_node.node_id, target_pin, self._drag_start_node, self._drag_start_pin)
            return

        # 若拖拽距离足够且松开在画布空白处 → UE 风格弹出兼容节点搜索并自动连线！
        if (view_pos - self._drag_start_view_pos).manhattanLength() >= 24 and self.itemAt(view_pos) is None:
            popup = NodeSearchPopup(
                self,
                source_pin_type=self._drag_start_pin_def.pin_type,
                source_is_input=self._drag_start_is_input,
                recent_nodes=self.get_recent_nodes() if self.get_recent_nodes else None,
                favorite_nodes=self.get_favorite_nodes() if self.get_favorite_nodes else None,
            )
            _clamp_popup_to_screen(popup, self.mapToGlobal(view_pos))
            if popup.exec() == QDialog.DialogCode.Accepted and popup.selected_node_type and popup.selected_pin_name:
                spawn_x = scene_pos.x() - (220.0 if self._drag_start_is_input else 0.0)
                spawn_y = scene_pos.y() - 36.0
                self.sig_spawn_and_connect.emit(
                    popup.selected_node_type,
                    spawn_x,
                    spawn_y,
                    popup.selected_pin_name,
                    self._drag_start_node,
                    self._drag_start_pin,
                    self._drag_start_is_input,
                )

    def _open_context_menu(self, view_pos: QPoint) -> None:
        scene_pos = self.mapToScene(view_pos)
        global_pos = self.mapToGlobal(view_pos)

        hit_pin = self._find_pin_at(scene_pos)
        if hit_pin is not None:
            node_item, pin_name, is_input, pin_def = hit_pin
            menu = QMenu(self)
            act_edit = None
            if is_input and pin_def.pin_type not in ("exec", "unit", "player", "point") and pin_name not in node_item.connected_inputs:
                act_edit = menu.addAction(f"✏ 快捷编辑「{pin_def.label or pin_name}」参数值")
            act_disc = menu.addAction(f"✂ 断开引脚「{pin_def.label or pin_name}」的所有连线")
            act = menu.exec(global_pos)
            if act is not None and act == act_edit:
                self.sig_quick_edit_pin.emit(node_item.node_id, pin_name, global_pos)
            elif act == act_disc:
                self.sig_disconnect_pin.emit(node_item.node_id, pin_name, is_input)
            return

        item = self.itemAt(view_pos)
        if isinstance(item, BlueprintNodeItem):
            if not item.isSelected():
                self.scene().clearSelection()
                item.setSelected(True)
            favs = set(self.get_favorite_nodes()) if self.get_favorite_nodes else set()
            is_fav = item.node_def.node_type in favs
            menu = QMenu(self)
            act_fav = menu.addAction("☆ 取消收藏此节点类型" if is_fav else "⭐ 收藏到常用节点顶栏")
            act_bp = menu.addAction("🔴 切换调试断点 (F9)")
            act_comment = menu.addAction("💬 为选中节点创建注释框 (C)")
            act_align = menu.addAction("📐 对齐拉直选中节点 (Q)")
            act_disc_all = menu.addAction("✂ 断开此节点全部连线")
            menu.addSeparator()
            act_dup = menu.addAction("📋 克隆选中节点 (Ctrl+D)")
            act_del = menu.addAction("🗑 删除选中节点 (Del)")
            act = menu.exec(global_pos)
            if act == act_fav:
                self.sig_toggle_favorite.emit(item.node_def.node_type)
            elif act == act_bp:
                self.sig_toggle_breakpoint.emit()
            elif act == act_comment:
                self.sig_create_comment.emit()
            elif act == act_align:
                self.sig_align_selected.emit()
            elif act == act_disc_all:
                self.sig_disconnect_node.emit(item.node_id)
            elif act == act_dup:
                self.sig_duplicate_selected.emit()
            elif act == act_del:
                self.sig_delete_selected.emit()
            return

        if isinstance(item, BlueprintCommentBoxItem):
            self.scene().clearSelection()
            item.setSelected(True)
            menu = QMenu(self)
            act_rename = menu.addAction("✏ 重命名注释框")
            col_menu = menu.addMenu("🎨 切换分组颜色")
            col_actions = {}
            for cname, chex in COMMENT_COLOR_PRESETS:
                ca = col_menu.addAction(f"● {cname}")
                col_actions[ca] = chex
            menu.addSeparator()
            act_del = menu.addAction("🗑 删除注释框（保留内部节点）")
            act = menu.exec(global_pos)
            if act == act_rename:
                self.sig_edit_comment.emit(item.comment_id)
            elif act in col_actions:
                self.sig_set_comment_color.emit(item.comment_id, col_actions[act])
            elif act == act_del:
                self.sig_delete_selected.emit()
            return

        if isinstance(item, BlueprintEdgeItem):
            self.scene().clearSelection()
            item.setSelected(True)
            menu = QMenu(self)
            act_split = menu.addAction("🔹 插入中继点 Reroute (双击连线)")
            act_del = menu.addAction("✂ 删除此连线")
            act = menu.exec(global_pos)
            if act == act_split:
                self.sig_split_edge_reroute.emit(item.edge_id, scene_pos.x(), scene_pos.y())
            elif act == act_del:
                self.sig_delete_selected.emit()
            return

        self._open_search_popup_at(view_pos)

    def _open_search_popup_at(self, view_pos: QPoint) -> None:
        scene_pos = self.mapToScene(view_pos)
        popup = NodeSearchPopup(
            self,
            recent_nodes=self.get_recent_nodes() if self.get_recent_nodes else None,
            favorite_nodes=self.get_favorite_nodes() if self.get_favorite_nodes else None,
        )
        _clamp_popup_to_screen(popup, self.mapToGlobal(view_pos))
        if popup.exec() == QDialog.DialogCode.Accepted and popup.selected_node_type:
            self.sig_spawn_node.emit(popup.selected_node_type, scene_pos.x(), scene_pos.y())

    def reset_zoom(self) -> None:
        self.resetTransform()
        self._zoom = 1.0
        self.sig_zoom_changed.emit(self._zoom)

    def frame_all(self) -> None:
        rect = self.scene().itemsBoundingRect()
        if rect.isEmpty():
            self.resetTransform()
            self._zoom = 1.0
            self.centerOn(240, 200)
            self.sig_zoom_changed.emit(self._zoom)
            return
        self.fitInView(rect.adjusted(-80, -80, 80, 80), Qt.AspectRatioMode.KeepAspectRatio)
        self._zoom = self.transform().m11()
        self.sig_zoom_changed.emit(self._zoom)

    def frame_selected(self) -> None:
        sels = [it for it in self.scene().selectedItems() if isinstance(it, BlueprintNodeItem)]
        if not sels:
            self.frame_all()
            return
        rect = sels[0].sceneBoundingRect()
        for it in sels[1:]:
            rect = rect.united(it.sceneBoundingRect())
        self.fitInView(rect.adjusted(-90, -90, 90, 90), Qt.AspectRatioMode.KeepAspectRatio)
        self._zoom = self.transform().m11()
        self.sig_zoom_changed.emit(self._zoom)

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()
        if key == Qt.Key.Key_Escape and self._click_wire_latched:
            self._cancel_wire_drag()
            event.accept()
            return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.sig_delete_selected.emit()
            event.accept()
            return
        if key == Qt.Key.Key_A and (mods & Qt.KeyboardModifier.ControlModifier):
            for it in self.scene().items():
                if isinstance(it, BlueprintNodeItem):
                    it.setSelected(True)
            event.accept()
            return
        if key == Qt.Key.Key_F and (mods & Qt.KeyboardModifier.ControlModifier):
            self.sig_open_find.emit()
            event.accept()
            return
        if key == Qt.Key.Key_F and (mods & Qt.KeyboardModifier.ShiftModifier):
            self.frame_selected()
            event.accept()
            return
        if key == Qt.Key.Key_F and not mods:
            self.frame_all()
            event.accept()
            return
        if key == Qt.Key.Key_C and not mods:
            self.sig_create_comment.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Q and not mods:
            self.sig_align_selected.emit()
            event.accept()
            return
        if key == Qt.Key.Key_F9 and not mods:
            self.sig_toggle_breakpoint.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Space and not mods and not event.isAutoRepeat():
            self._space_held = True
            self._space_panned = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if key == Qt.Key.Key_Tab and not mods:
            vp_pos = self.viewport().mapFromGlobal(QCursor.pos())
            if not self.viewport().rect().contains(vp_pos):
                vp_pos = self.viewport().rect().center()
            self._open_search_popup_at(vp_pos)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat() and self._space_held:
            was_panned = self._space_panned
            self._space_held = False
            self._space_panned = False
            if not self._panning:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            if not was_panned:
                vp_pos = self.viewport().mapFromGlobal(QCursor.pos())
                if not self.viewport().rect().contains(vp_pos):
                    vp_pos = self.viewport().rect().center()
                self._open_search_popup_at(vp_pos)
            event.accept()
            return
        super().keyReleaseEvent(event)


# ---------------------------------------------------------------------------
# UE5 悬浮画布实时缩略图小地图（支持点击/拖拽快速跳转）
# ---------------------------------------------------------------------------

class BlueprintMiniMap(QWidget):
    def __init__(self, view: BlueprintGraphView, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent or view.viewport())
        self._view = view
        self._dragging = False
        self._world_rect = QRectF(-200, -200, 1400, 900)
        self.setFixedSize(210, 132)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("UE5 蓝图小地图：点击或拖拽快速定位画布视口")

    def _compute_world_rect(self) -> QRectF:
        items_br = self._view.scene().itemsBoundingRect()
        vp_br = self._view.mapToScene(self._view.viewport().rect()).boundingRect()
        if items_br.isEmpty():
            r = vp_br.adjusted(-200, -200, 200, 200)
        else:
            r = items_br.united(vp_br).adjusted(-160, -160, 160, 160)
        if r.width() < 400:
            r.setWidth(400)
        if r.height() < 260:
            r.setHeight(260)
        return r

    def _map_pt(self, x: float, y: float, wr: QRectF) -> QPointF:
        pad = 8.0
        uw = self.width() - pad * 2
        uh = self.height() - pad * 2
        sx = uw / max(1.0, wr.width())
        sy = uh / max(1.0, wr.height())
        sc = min(sx, sy)
        ox = pad + (uw - wr.width() * sc) * 0.5
        oy = pad + (uh - wr.height() * sc) * 0.5
        return QPointF(ox + (x - wr.left()) * sc, oy + (y - wr.top()) * sc)

    def _unmap_pt(self, pos: QPointF) -> QPointF:
        wr = self._world_rect
        pad = 8.0
        uw = self.width() - pad * 2
        uh = self.height() - pad * 2
        sc = min(uw / max(1.0, wr.width()), uh / max(1.0, wr.height()))
        ox = pad + (uw - wr.width() * sc) * 0.5
        oy = pad + (uh - wr.height() * sc) * 0.5
        wx = wr.left() + (pos.x() - ox) / max(1e-6, sc)
        wy = wr.top() + (pos.y() - oy) / max(1e-6, sc)
        return QPointF(wx, wy)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._view.centerOn(self._unmap_pt(event.position()))
            self.update()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            self._view.centerOn(self._unmap_pt(event.position()))
            self.update()
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._dragging = False
        event.accept()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(QColor(11, 16, 27, 215))
        painter.setPen(QPen(QColor(148, 163, 184, 90), 1.2))
        painter.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 8.0, 8.0)

        wr = self._compute_world_rect()
        self._world_rect = wr

        # 绘制注释框缩略
        for it in self._view.scene().items():
            if isinstance(it, BlueprintCommentBoxItem):
                p1 = self._map_pt(it.pos().x(), it.pos().y(), wr)
                p2 = self._map_pt(it.pos().x() + it._w, it.pos().y() + it._h, wr)
                col = QColor(str(it.comment_data.get("color") or "#3B82F6"))
                col.setAlpha(65)
                painter.setBrush(col)
                painter.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 160), 1.0))
                painter.drawRect(QRectF(p1, p2))

        # 绘制节点缩略
        for it in self._view.scene().items():
            if isinstance(it, BlueprintNodeItem):
                p1 = self._map_pt(it.pos().x(), it.pos().y(), wr)
                p2 = self._map_pt(it.pos().x() + it._width, it.pos().y() + it._height, wr)
                r = QRectF(p1, p2)
                if r.width() < 4:
                    r.setWidth(4)
                if r.height() < 3:
                    r.setHeight(3)
                if it.is_sim_active:
                    col = QColor("#F97316")
                else:
                    col = QColor(CATEGORY_META.get(it.node_def.category, {}).get("color", "#64748B"))
                painter.setBrush(col)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(r, 1.5, 1.5)

        # 绘制当前视口框
        vp_br = self._view.mapToScene(self._view.viewport().rect()).boundingRect()
        vp1 = self._map_pt(vp_br.left(), vp_br.top(), wr)
        vp2 = self._map_pt(vp_br.right(), vp_br.bottom(), wr)
        painter.setBrush(QColor(255, 255, 255, 22))
        painter.setPen(QPen(QColor("#F8FAFC"), 1.3))
        painter.drawRect(QRectF(vp1, vp2))
        painter.end()


# ---------------------------------------------------------------------------
# 主蓝图编辑器页面（嵌入 War3PyMainWindow）
# ---------------------------------------------------------------------------

class QtBlueprintEditorPage(QWidget):
    def __init__(
        self,
        get_cfg: Callable[[], StudioConfig],
        on_log: Optional[Callable[..., None]] = None,
        on_jump_to_ui_layout: Optional[Callable[[str], None]] = None,
        on_jump_to_object: Optional[Callable[[str, str], None]] = None,
        on_saved: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._get_cfg = get_cfg
        self._on_log = on_log
        self._on_jump_to_ui_layout = on_jump_to_ui_layout
        self._on_jump_to_object = on_jump_to_object
        self._on_saved = on_saved
        self._cfg: Optional[StudioConfig] = None
        self._ui_catalog: ProjectUICatalog = ProjectUICatalog(layouts=[], actions=[], data_keys=[], layout_files={})
        self._data_tables: List[str] = []

        self._bp_dir: Optional[Path] = None
        self._out_dir: Optional[Path] = None
        self._current_file: Optional[Path] = None
        self._doc: Dict[str, Any] = create_blueprint_template("kill_reward", "kill_reward", "击杀奖励示例")
        self._dirty: bool = False
        self._rebuilding: bool = False
        self._suppress_watcher: bool = False
        self._watcher_resume = QTimer(self)
        self._watcher_resume.setSingleShot(True)
        self._watcher_resume.timeout.connect(self._resume_watcher)

        self._undo_stack: List[Dict[str, Any]] = []
        self._redo_stack: List[Dict[str, Any]] = []
        self._last_edit_undo_key: Optional[Tuple[str, str]] = None
        self._drag_undo_active: bool = False
        self._clipboard: Optional[Dict[str, Any]] = None

        self._node_items: Dict[str, BlueprintNodeItem] = {}
        self._edge_items: Dict[str, BlueprintEdgeItem] = {}
        self._edges_by_node: Dict[str, List[BlueprintEdgeItem]] = {}
        self._comment_items: Dict[str, BlueprintCommentBoxItem] = {}
        self._unreachable_ids: Set[str] = set()
        self._breakpoints: Set[str] = set()
        self._sim_nodes: Set[str] = set()
        self._sim_edges: Set[str] = set()
        self._sim_current_node: Optional[str] = None
        self._last_sim: Optional[SimulationResult] = None
        self._sim_step_idx: int = -1
        self._favorite_nodes: List[str] = []
        self._recent_nodes: List[str] = []
        self._spawn_cascade_idx: int = 0
        self._find_matches: List[str] = []
        self._find_idx: int = -1
        self._last_compile: Optional[CompileResult] = None

        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_external_file_changed)

        self._compile_timer = QTimer(self)
        self._compile_timer.setSingleShot(True)
        self._compile_timer.setInterval(120)
        self._compile_timer.timeout.connect(self._refresh_code_preview)

        self._frame_all_timer = QTimer(self)
        self._frame_all_timer.setSingleShot(True)
        self._frame_all_timer.timeout.connect(self._frame_all_if_alive)

        self._build_ui()
        self._bind_local_shortcuts()
        self._rebuild_all()

    # ── UI 构建 ──────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # 外部变更提醒横幅（默认隐藏）
        self.ext_banner = QFrame()
        self.ext_banner.setVisible(False)
        self.ext_banner.setStyleSheet(
            "QFrame { background: rgba(245, 158, 11, 0.18); border: 1px solid #F59E0B; border-radius: 8px; }"
        )
        ebl = QHBoxLayout(self.ext_banner)
        ebl.setContentsMargins(10, 4, 10, 4)
        self.lbl_ext_msg = QLabel("检测到外部工具修改了当前蓝图 .bp.json 文件")
        btn_ext_reload = QPushButton("🔄 重新加载")
        btn_ext_reload.clicked.connect(self._reload_current_file_from_disk)
        btn_ext_ignore = QPushButton("忽略")
        btn_ext_ignore.clicked.connect(lambda: self.ext_banner.setVisible(False))
        ebl.addWidget(self.lbl_ext_msg, 1)
        ebl.addWidget(btn_ext_reload)
        ebl.addWidget(btn_ext_ignore)
        root.addWidget(self.ext_banner)

        # 顶部工具栏
        tb_frame = QFrame()
        tb_frame.setObjectName("Card")
        tb = QHBoxLayout(tb_frame)
        tb.setContentsMargins(10, 6, 10, 6)
        tb.setSpacing(6)

        lbl_title = QLabel("🔌 蓝图编辑器")
        lbl_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        tb.addWidget(lbl_title)

        self.file_combo = QComboBox()
        self.file_combo.setMinimumWidth(190)
        self.file_combo.currentIndexChanged.connect(self._on_file_combo_changed)
        tb.addWidget(self.file_combo)

        btn_new = QPushButton("➕ 新建")
        btn_new.clicked.connect(self._new_blueprint_dialog)
        tb.addWidget(btn_new)

        btn_del_bp = QPushButton("🗑")
        btn_del_bp.setToolTip("删除当前蓝图文件及对应编译产物")
        btn_del_bp.setFixedWidth(32)
        btn_del_bp.clicked.connect(self._delete_current_blueprint)
        tb.addWidget(btn_del_bp)

        self.btn_save = QPushButton("💾 保存")
        self.btn_save.clicked.connect(self.save_now)
        tb.addWidget(self.btn_save)

        self.btn_compile = QPushButton("⚡ 编译")
        self.btn_compile.setToolTip("编译当前蓝图为独立 .py 文件")
        self.btn_compile.setStyleSheet("background: #2563EB; color: #FFFFFF; font-weight: 700;")
        self.btn_compile.clicked.connect(self.compile_to_project)
        tb.addWidget(self.btn_compile)

        self.btn_simulate = QPushButton("▶ 模拟运行")
        self.btn_simulate.setToolTip("UE5 沙盒试运行：无需开魔兽，秒级高亮执行路径并打印模拟动作日志")
        self.btn_simulate.setStyleSheet("background: #059669; color: #FFFFFF; font-weight: 700;")
        self.btn_simulate.clicked.connect(self.run_simulation)
        tb.addWidget(self.btn_simulate)

        btn_compile_all = QPushButton("⚡ 全部重编")
        btn_compile_all.setToolTip("批量重新编译项目内全部 .bp.json 蓝图")
        btn_compile_all.clicked.connect(self.compile_all_in_project)
        tb.addWidget(btn_compile_all)

        self.btn_wire_trigger = QPushButton("🔗 接入触发入口")
        self.btn_wire_trigger.setToolTip("在项目 trigger/__init__.py 中自动添加 `from . import blueprints`")
        self.btn_wire_trigger.clicked.connect(self._wire_trigger_entry)
        tb.addWidget(self.btn_wire_trigger)

        self.chk_auto_compile = QCheckBox("保存自动编译")
        self.chk_auto_compile.setChecked(True)
        tb.addWidget(self.chk_auto_compile)

        tb.addSpacing(4)

        btn_undo = QPushButton("↶")
        btn_undo.setToolTip("撤销 (Ctrl+Z)")
        btn_undo.setFixedWidth(30)
        btn_undo.clicked.connect(self.undo)
        tb.addWidget(btn_undo)

        btn_redo = QPushButton("↷")
        btn_redo.setToolTip("重做 (Ctrl+Y)")
        btn_redo.setFixedWidth(30)
        btn_redo.clicked.connect(self.redo)
        tb.addWidget(btn_redo)

        btn_layout = QPushButton("🧩 整理")
        btn_layout.setToolTip("按执行与数据依赖自动排列节点")
        btn_layout.clicked.connect(self.auto_layout)
        tb.addWidget(btn_layout)

        btn_comment = QPushButton("💬 注释框")
        btn_comment.setToolTip("为选中节点包裹 UE5 注释分组框 (快捷键 C)")
        btn_comment.clicked.connect(self.create_comment_from_selection)
        tb.addWidget(btn_comment)

        btn_custom_node = QPushButton("🧩 自定义节点")
        btn_custom_node.setToolTip("新建可复用自定义蓝图节点（支持导入项目 Python 函数）")
        btn_custom_node.clicked.connect(self._create_custom_node_dialog)
        tb.addWidget(btn_custom_node)

        btn_fit = QPushButton("🔍 适应")
        btn_fit.setToolTip("居中缩放适应全部节点 (F)")
        btn_fit.clicked.connect(lambda: self.graph_view.frame_all())
        tb.addWidget(btn_fit)

        self.btn_minimap = QPushButton("🗺 小地图")
        self.btn_minimap.setCheckable(True)
        self.btn_minimap.setChecked(True)
        self.btn_minimap.setToolTip("显示/隐藏右下角 UE5 悬浮缩略图小地图")
        self.btn_minimap.toggled.connect(self._toggle_minimap)
        tb.addWidget(self.btn_minimap)

        self.btn_zoom = QPushButton("100%")
        self.btn_zoom.setToolTip("点击重置画布缩放为 100%")
        self.btn_zoom.setFixedWidth(50)
        self.btn_zoom.clicked.connect(lambda: self.graph_view.reset_zoom())
        tb.addWidget(self.btn_zoom)

        btn_open_dir = QPushButton("📂")
        btn_open_dir.setToolTip("打开编译输出目录 trigger/blueprints/")
        btn_open_dir.setFixedWidth(32)
        btn_open_dir.clicked.connect(self._open_output_dir)
        tb.addWidget(btn_open_dir)

        tb.addStretch(1)
        self.lbl_status = QLabel("就绪")
        self.lbl_status.setObjectName("Muted")
        tb.addWidget(self.lbl_status)

        root.addWidget(tb_frame)

        # 三栏主区域
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(4)
        root.addWidget(splitter, 1)

        # ── 左栏：节点库 / 变量 / 蓝图属性 ──
        left_panel = QFrame()
        left_panel.setObjectName("Card")
        left_panel.setMinimumWidth(235)
        left_panel.setMaximumWidth(350)
        ll = QVBoxLayout(left_panel)
        ll.setContentsMargins(8, 8, 8, 8)
        ll.setSpacing(6)

        self.left_tabs = QTabWidget()
        ll.addWidget(self.left_tabs)

        # Tab 1: 节点库（全量 3800+ 魔兽原生/BJ/JAPI/AI + 常用框架 + 自定义，支持拖拽建节点与多词搜索）
        pal_w = QWidget()
        pal_l = QVBoxLayout(pal_w)
        pal_l.setContentsMargins(4, 6, 4, 4)
        pal_l.setSpacing(5)

        # 快捷一键范围筛选胶囊（同步隐藏下拉框以兼容旧接口）
        self.palette_scope_combo = QComboBox()
        self.palette_scope_combo.addItem("🌐 全部节点 (3800+)", "all")
        self.palette_scope_combo.addItem("🛡 魔兽原生 (common.j)", "war3_common")
        self.palette_scope_combo.addItem("📘 魔兽 BJ (blizzard.j)", "war3_bj")
        self.palette_scope_combo.addItem("⚡ 魔兽 JAPI / MH / KK", "war3_japi")
        self.palette_scope_combo.addItem("🤖 魔兽 AI (common.ai)", "war3_ai")
        self.palette_scope_combo.addItem("⭐ 常用框架节点", "core")
        self.palette_scope_combo.addItem("🧩 自定义节点", "custom")
        self.palette_scope_combo.setVisible(False)
        self.palette_scope_combo.currentIndexChanged.connect(self._on_palette_scope_combo_changed)

        self._pal_scope_btns: Dict[str, QPushButton] = {}
        pill_style = (
            "QPushButton { background: #1E293B; color: #CBD5E1; border: none; border-radius: 5px; padding: 3px 5px; font-size: 11px; }"
            "QPushButton:checked { background: #2563EB; color: #FFFFFF; font-weight: 700; }"
        )
        pill_row1 = QHBoxLayout()
        pill_row1.setSpacing(3)
        for skey, slbl in (("all", "🌐 全部"), ("core", "⭐ 常用"), ("war3_common", "🛡 原生"), ("war3_bj", "📘 BJ")):
            b = QPushButton(slbl)
            b.setCheckable(True)
            b.setChecked(skey == "all")
            b.setStyleSheet(pill_style)
            b.clicked.connect(lambda _=False, k=skey: self._set_palette_scope(k))
            pill_row1.addWidget(b)
            self._pal_scope_btns[skey] = b
        pal_l.addLayout(pill_row1)

        pill_row2 = QHBoxLayout()
        pill_row2.setSpacing(3)
        for skey, slbl in (("war3_japi", "⚡ JAPI"), ("war3_ai", "🤖 AI"), ("custom", "🧩 自定义")):
            b = QPushButton(slbl)
            b.setCheckable(True)
            b.setChecked(False)
            b.setStyleSheet(pill_style)
            b.clicked.connect(lambda _=False, k=skey: self._set_palette_scope(k))
            pill_row2.addWidget(b)
            self._pal_scope_btns[skey] = b
        pal_l.addLayout(pill_row2)

        self.palette_search = QLineEdit()
        self.palette_search.setPlaceholderText("🔍 多词搜中英文：如「单位 生命」「伤害 目标」「BJ」「MHUnit」...")
        self.palette_search.setClearButtonEnabled(True)
        self._palette_timer = QTimer(self)
        self._palette_timer.setSingleShot(True)
        self._palette_timer.timeout.connect(self._rebuild_palette)
        self.palette_search.textChanged.connect(lambda _: self._palette_timer.start(150))
        pal_l.addWidget(self.palette_search)

        self.palette_tree = DraggablePaletteTree()
        self.palette_tree.setHeaderHidden(True)
        self.palette_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.palette_tree.customContextMenuRequested.connect(self._on_palette_context_menu)
        self.palette_tree.itemDoubleClicked.connect(self._on_palette_double_clicked)
        self.palette_tree.itemExpanded.connect(self._on_palette_item_expanded)
        pal_l.addWidget(self.palette_tree, 1)

        lbl_pal_tip = QLabel("💡 直接拖拽或双击节点到画布 · 双击节点参数行原地改值 · 拖线到空白处自动连线")
        lbl_pal_tip.setObjectName("Muted")
        lbl_pal_tip.setWordWrap(True)
        lbl_pal_tip.setStyleSheet("font-size: 11px;")
        pal_l.addWidget(lbl_pal_tip)
        self.left_tabs.addTab(pal_w, "节点库")

        # Tab 2: 🧩 自定义节点管理器
        cn_w = QWidget()
        cn_l = QVBoxLayout(cn_w)
        cn_l.setContentsMargins(4, 6, 4, 4)
        cn_l.setSpacing(6)

        cn_bar = QHBoxLayout()
        btn_cn_new = QPushButton("➕ 新建")
        btn_cn_new.clicked.connect(self._create_custom_node_dialog)
        btn_cn_edit = QPushButton("✏ 编辑")
        btn_cn_edit.clicked.connect(self._edit_selected_custom_node)
        btn_cn_del = QPushButton("🗑")
        btn_cn_del.setFixedWidth(30)
        btn_cn_del.clicked.connect(self._delete_selected_custom_node)
        cn_bar.addWidget(btn_cn_new)
        cn_bar.addWidget(btn_cn_edit)
        cn_bar.addWidget(btn_cn_del)
        cn_l.addLayout(cn_bar)

        self.custom_node_list = QListWidget()
        self.custom_node_list.itemDoubleClicked.connect(self._spawn_selected_custom_node)
        cn_l.addWidget(self.custom_node_list, 1)

        btn_cn_spawn = QPushButton("➕ 放到画布中央")
        btn_cn_spawn.clicked.connect(self._spawn_selected_custom_node)
        cn_l.addWidget(btn_cn_spawn)
        self.left_tabs.addTab(cn_w, "自定义")

        # Tab 2: 蓝图变量
        var_w = QWidget()
        var_l = QVBoxLayout(var_w)
        var_l.setContentsMargins(4, 6, 4, 4)
        var_l.setSpacing(6)

        var_bar = QHBoxLayout()
        btn_add_var = QPushButton("➕ 新增变量")
        btn_add_var.clicked.connect(self._add_variable_dialog)
        btn_del_var = QPushButton("🗑 删除")
        btn_del_var.clicked.connect(self._delete_selected_variable)
        var_bar.addWidget(btn_add_var)
        var_bar.addWidget(btn_del_var)
        var_l.addLayout(var_bar)

        self.var_list = DraggableVarList()
        self.var_list.setToolTip("直接拖到画布创建 Get 节点；按住 Alt 拖到画布创建 Set 节点")
        var_l.addWidget(self.var_list, 1)

        var_spawn_bar = QHBoxLayout()
        btn_spawn_get = QPushButton("➕ Get 节点")
        btn_spawn_get.clicked.connect(lambda: self._spawn_var_node("var_get"))
        btn_spawn_set = QPushButton("✏ Set 节点")
        btn_spawn_set.clicked.connect(lambda: self._spawn_var_node("var_set"))
        var_spawn_bar.addWidget(btn_spawn_get)
        var_spawn_bar.addWidget(btn_spawn_set)
        var_l.addLayout(var_spawn_bar)
        self.left_tabs.addTab(var_w, "变量")

        # Tab 3: 蓝图元信息
        meta_w = QWidget()
        meta_form = QFormLayout(meta_w)
        meta_form.setContentsMargins(6, 10, 6, 6)
        meta_form.setSpacing(8)
        self.meta_name_edit = QLineEdit()
        self.meta_name_edit.editingFinished.connect(self._on_meta_changed)
        self.meta_id_edit = QLineEdit()
        self.meta_id_edit.editingFinished.connect(self._on_meta_changed)
        self.meta_desc_edit = QPlainTextEdit()
        self.meta_desc_edit.setMaximumHeight(90)
        self.meta_desc_edit.textChanged.connect(self._on_meta_changed)
        self.meta_auto_reg = QCheckBox("模块导入时自动调用 register()")
        self.meta_auto_reg.stateChanged.connect(self._on_meta_changed)
        meta_form.addRow("蓝图名称", self.meta_name_edit)
        meta_form.addRow("模块 ID", self.meta_id_edit)
        meta_form.addRow("说明", self.meta_desc_edit)
        meta_form.addRow("", self.meta_auto_reg)
        self.lbl_output_preview = QLabel("")
        self.lbl_output_preview.setWordWrap(True)
        self.lbl_output_preview.setObjectName("Muted")
        meta_form.addRow("输出路径", self.lbl_output_preview)
        self.left_tabs.addTab(meta_w, "属性")

        splitter.addWidget(left_panel)

        # ── 中栏：无限网格节点画布 + 悬浮小地图 + Ctrl+F 蓝图内搜索栏 ──
        center_box = QWidget()
        center_lay = QVBoxLayout(center_box)
        center_lay.setContentsMargins(0, 0, 0, 0)
        center_lay.setSpacing(4)

        self.scene = QGraphicsScene(self)
        self.scene.setSceneRect(-5000, -5000, 10000, 10000)
        self.scene.selectionChanged.connect(self._on_selection_changed)

        self.graph_view = BlueprintGraphView(self.scene, self)
        self.graph_view.get_recent_nodes = lambda: list(self._recent_nodes)
        self.graph_view.get_favorite_nodes = lambda: list(self._favorite_nodes)
        self.graph_view.detach_input_for_replug = self._detach_input_for_replug
        self.graph_view.sig_connect_pins.connect(self._on_connect_pins)
        self.graph_view.sig_spawn_node.connect(self._spawn_node_at)
        self.graph_view.sig_spawn_var.connect(self._spawn_var_at)
        self.graph_view.sig_spawn_and_connect.connect(self._spawn_and_connect)
        self.graph_view.sig_disconnect_pin.connect(self._disconnect_pin)
        self.graph_view.sig_disconnect_node.connect(self._disconnect_all_on_node)
        self.graph_view.sig_toggle_favorite.connect(self.toggle_favorite_node)
        self.graph_view.sig_quick_edit_pin.connect(self._quick_edit_pin_inline)
        self.graph_view.sig_split_edge_reroute.connect(self._split_edge_with_reroute)
        self.graph_view.sig_slice_edges.connect(self._slice_edges)
        self.graph_view.sig_create_comment.connect(self.create_comment_from_selection)
        self.graph_view.sig_edit_comment.connect(self._edit_comment_title)
        self.graph_view.sig_set_comment_color.connect(self._set_comment_color)
        self.graph_view.sig_align_selected.connect(self.align_selected_nodes)
        self.graph_view.sig_open_find.connect(self._open_find_bar)
        self.graph_view.sig_toggle_breakpoint.connect(self.toggle_breakpoint_on_selected)
        self.graph_view.sig_delete_selected.connect(self.delete_selected)
        self.graph_view.sig_duplicate_selected.connect(self.duplicate_selected)
        self.graph_view.sig_zoom_changed.connect(lambda z: self.btn_zoom.setText(f"{int(round(z * 100))}%"))
        self.graph_view.sig_viewport_changed.connect(self._on_viewport_changed)
        self.graph_view.sig_drag_finished.connect(self._on_node_drag_finished)
        center_lay.addWidget(self.graph_view, 1)

        # 悬浮 UE5 缩略图小地图
        self.minimap = BlueprintMiniMap(self.graph_view, self.graph_view.viewport())
        self.minimap.show()

        # UE5 风格蓝图内快捷查找栏（Ctrl+F 唤出）
        self.find_bar = QFrame()
        self.find_bar.setVisible(False)
        self.find_bar.setObjectName("Card")
        fl = QHBoxLayout(self.find_bar)
        fl.setContentsMargins(8, 4, 8, 4)
        fl.setSpacing(6)
        fl.addWidget(QLabel("🔎 查找节点:"))
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("输入节点标题 / 变量名 / 注释 / 物编四字码（回车跳下一个，Esc 关闭）")
        self.find_edit.textChanged.connect(self._on_find_text_changed)
        self.find_edit.returnPressed.connect(self._find_next_match)
        fl.addWidget(self.find_edit, 1)
        self.lbl_find_count = QLabel("0 / 0")
        self.lbl_find_count.setObjectName("Muted")
        fl.addWidget(self.lbl_find_count)
        btn_find_next = QPushButton("下一个")
        btn_find_next.clicked.connect(self._find_next_match)
        btn_find_close = QPushButton("✕")
        btn_find_close.setFixedWidth(28)
        btn_find_close.clicked.connect(lambda: self.find_bar.setVisible(False))
        fl.addWidget(btn_find_next)
        fl.addWidget(btn_find_close)
        center_lay.addWidget(self.find_bar)

        splitter.addWidget(center_box)

        # ── 右栏：节点属性检查器 + 实时 Python 预览 ──
        right_panel = QFrame()
        right_panel.setObjectName("Card")
        right_panel.setMinimumWidth(300)
        right_panel.setMaximumWidth(520)
        rl = QVBoxLayout(right_panel)
        rl.setContentsMargins(8, 8, 8, 8)
        rl.setSpacing(6)

        self.right_tabs = QTabWidget()
        rl.addWidget(self.right_tabs)

        # Tab 1: 节点检查器
        insp_scroll = QScrollArea()
        insp_scroll.setWidgetResizable(True)
        insp_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.inspector_body = QWidget()
        self.inspector_layout = QVBoxLayout(self.inspector_body)
        self.inspector_layout.setContentsMargins(4, 6, 4, 6)
        self.inspector_layout.setSpacing(8)
        self.inspector_layout.addStretch(1)
        insp_scroll.setWidget(self.inspector_body)
        self.right_tabs.addTab(insp_scroll, "节点属性")

        # Tab 2: 实时 Python 代码预览
        code_w = QWidget()
        code_l = QVBoxLayout(code_w)
        code_l.setContentsMargins(4, 6, 4, 4)
        code_l.setSpacing(6)

        self.lbl_compile_banner = QLabel("✅ 语法校验通过")
        self.lbl_compile_banner.setWordWrap(True)
        self.lbl_compile_banner.setStyleSheet(
            "padding: 6px 8px; border-radius: 6px; background: rgba(16, 185, 129, 0.16); color: #34D399; font-weight: 600;"
        )
        code_l.addWidget(self.lbl_compile_banner)

        # UE5 可点击编译诊断列表（点击任意告警/异步风险/错误直接定位对应节点）
        self.diag_list = QListWidget()
        self.diag_list.setVisible(False)
        self.diag_list.setMaximumHeight(112)
        self.diag_list.setStyleSheet(
            "QListWidget { background: #131826; border: 1px solid #334155; border-radius: 6px; font-size: 11px; }"
            "QListWidget::item { padding: 4px 6px; }"
            "QListWidget::item:selected { background: rgba(59, 130, 246, 0.35); }"
        )
        self.diag_list.itemClicked.connect(self._on_diagnostic_clicked)
        code_l.addWidget(self.diag_list)

        self.code_preview = QPlainTextEdit()
        self.code_preview.setReadOnly(True)
        self.code_preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.code_preview.setFont(QFont("Consolas", 9))
        self.code_preview.setStyleSheet(
            "QPlainTextEdit { background: #0B101B; color: #E2E8F0; border: 1px solid #1E293B; border-radius: 6px; padding: 6px; }"
        )
        self.code_preview.setToolTip("点击任意生成代码行可反向定位到对应蓝图节点")
        self.code_preview.cursorPositionChanged.connect(self._on_code_preview_cursor_changed)
        self._syncing_code_cursor: bool = False
        self._highlighter = PythonCodeHighlighter(self.code_preview.document())
        code_l.addWidget(self.code_preview, 1)

        code_btns = QHBoxLayout()
        btn_copy_code = QPushButton("📋 复制代码")
        btn_copy_code.clicked.connect(self._copy_generated_code)
        btn_write_py = QPushButton("⚡ 立即编译写入 .py")
        btn_write_py.clicked.connect(self.compile_to_project)
        code_btns.addWidget(btn_copy_code)
        code_btns.addWidget(btn_write_py)
        code_l.addLayout(code_btns)

        self.right_tabs.addTab(code_w, "Python 预览")

        # Tab 3: UE5 模拟运行日志面板
        sim_w = QWidget()
        sim_l = QVBoxLayout(sim_w)
        sim_l.setContentsMargins(4, 6, 4, 4)
        sim_l.setSpacing(6)

        self.lbl_sim_banner = QLabel("点击顶部「▶ 模拟运行」免开魔兽秒测；按 F9 可在节点打红点断点单步调试")
        self.lbl_sim_banner.setWordWrap(True)
        self.lbl_sim_banner.setObjectName("Muted")
        sim_l.addWidget(self.lbl_sim_banner)

        # UE5 时间旅行单步调试工具栏
        step_bar = QHBoxLayout()
        step_bar.setSpacing(4)
        self.btn_step_prev = QPushButton("⏮ 上一步")
        self.btn_step_prev.setEnabled(False)
        self.btn_step_prev.clicked.connect(lambda: self.step_simulation(-1))
        self.btn_step_next = QPushButton("⏭ 下一步")
        self.btn_step_next.setEnabled(False)
        self.btn_step_next.clicked.connect(lambda: self.step_simulation(1))
        self.btn_step_all = QPushButton("⏩ 全部")
        self.btn_step_all.setEnabled(False)
        self.btn_step_all.clicked.connect(self.show_full_simulation)
        self.lbl_step_pos = QLabel("Step -/-")
        self.lbl_step_pos.setObjectName("Muted")
        step_bar.addWidget(self.btn_step_prev)
        step_bar.addWidget(self.btn_step_next)
        step_bar.addWidget(self.btn_step_all)
        step_bar.addWidget(self.lbl_step_pos)
        step_bar.addStretch(1)
        sim_l.addLayout(step_bar)

        self.sim_output = QPlainTextEdit()
        self.sim_output.setReadOnly(True)
        self.sim_output.setFont(QFont("Consolas", 9))
        self.sim_output.setStyleSheet(
            "QPlainTextEdit { background: #0B101B; color: #FDE68A; border: 1px solid #1E293B; border-radius: 6px; padding: 6px; }"
        )
        sim_l.addWidget(self.sim_output, 1)

        sim_btns = QHBoxLayout()
        btn_sim_again = QPushButton("▶ 重新模拟")
        btn_sim_again.clicked.connect(self.run_simulation)
        btn_sim_clear = QPushButton("🧹 清除橙色高亮")
        btn_sim_clear.clicked.connect(self.clear_simulation_highlight)
        sim_btns.addWidget(btn_sim_again)
        sim_btns.addWidget(btn_sim_clear)
        sim_l.addLayout(sim_btns)

        self.right_tabs.addTab(sim_w, "▶ 模拟日志")

        splitter.addWidget(right_panel)
        splitter.setSizes([255, 720, 360])

        self._rebuild_palette()

    def _bind_local_shortcuts(self) -> None:
        # 仅在画布拥有焦点时生效，避免拦截右侧检查器/代码预览框的文本复制粘贴
        for seq, fn in (
            ("Ctrl+D", self.duplicate_selected),
            ("Ctrl+C", self._copy_selected),
            ("Ctrl+V", self._paste_clipboard),
        ):
            sc = QShortcut(QKeySequence(seq), self.graph_view)
            sc.setContext(Qt.ShortcutContext.WidgetShortcut)
            sc.activated.connect(fn)

    # ── 项目加载与文件管理 ───────────────────────────────────────────────────

    def reload(self, *, force: bool = False) -> None:
        cfg = self._get_cfg()
        self._cfg = cfg
        self.ext_banner.setVisible(False)
        if cfg is None or not cfg.project_path:
            ensure_war3_api_loaded(None, cfg.tools_path if cfg else None)
            self._bp_dir = None
            self._out_dir = None
            self._current_file = None
            self._refresh_wire_button()
            self._rebuild_custom_nodes_ui()
            self._rebuild_palette()
            self._refresh_file_list()
            return
        proj = Path(cfg.project_path)
        ensure_war3_api_loaded(proj, cfg.tools_path)
        load_custom_nodes_for_project(proj)
        self._ui_catalog = scan_project_ui_layouts(proj)
        self._data_tables = scan_project_data_tables(proj)
        self._bp_dir, self._out_dir = resolve_blueprint_dirs(proj)
        self._bp_dir.mkdir(parents=True, exist_ok=True)
        self._load_favorites()
        self._refresh_wire_button()
        self._rebuild_custom_nodes_ui()
        self._rebuild_palette()
        self._refresh_file_list(select_first=force or self._current_file is None)

    def _refresh_wire_button(self) -> None:
        cfg = self._get_cfg()
        if cfg is None or not cfg.project_path:
            self.btn_wire_trigger.setText("🔗 接入触发入口")
            self.btn_wire_trigger.setEnabled(False)
            return
        self.btn_wire_trigger.setEnabled(True)
        wired = is_trigger_init_wired(Path(cfg.project_path))
        if wired:
            self.btn_wire_trigger.setText("✅ 已接入 trigger")
            self.btn_wire_trigger.setStyleSheet("color: #34D399;")
        else:
            self.btn_wire_trigger.setText("🔗 接入 trigger")
            self.btn_wire_trigger.setStyleSheet("color: #FBBF24;")

    def _wire_trigger_entry(self) -> None:
        cfg = self._get_cfg()
        if cfg is None or not cfg.project_path:
            return
        added, init_path = ensure_trigger_init_imports_blueprints(Path(cfg.project_path))
        self._refresh_wire_button()
        if added:
            msg = f"已在 {init_path.name} 中接入 `from . import blueprints`"
            self._set_status(msg)
            self._log("OK", f"[蓝图] {msg}")
        else:
            self._set_status("trigger/__init__.py 已接入 blueprints，无需重复操作")

    def _rewatch_current_file(self) -> None:
        existing = self._watcher.files()
        if existing:
            self._watcher.removePaths(existing)
        if self._current_file is not None and self._current_file.is_file():
            self._watcher.addPath(str(self._current_file))

    def _on_external_file_changed(self, path_str: str) -> None:
        if self._suppress_watcher:
            return
        if self._current_file is None or Path(path_str) != self._current_file:
            return
        if not self._current_file.is_file():
            return
        if not self._dirty:
            self._load_file(self._current_file)
            self._set_status("检测到外部修改，已自动热刷新蓝图")
        else:
            self.lbl_ext_msg.setText(f"外部修改了 {self._current_file.name}（当前画布有未保存更改）")
            self.ext_banner.setVisible(True)

    def _reload_current_file_from_disk(self) -> None:
        self.ext_banner.setVisible(False)
        if self._current_file is not None and self._current_file.is_file():
            self._load_file(self._current_file)

    def _confirm_discard_if_dirty(self) -> bool:
        if not self._dirty:
            return True
        ans = QMessageBox.question(
            self,
            "未保存更改",
            "当前蓝图有未保存的修改，是否先保存再继续？",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Cancel:
            return False
        if ans == QMessageBox.StandardButton.Save:
            return self.save_now()
        return True

    def _refresh_file_list(self, *, select_first: bool = False, select_path: Optional[Path] = None) -> None:
        self._rebuilding = True
        try:
            self.file_combo.clear()
            files: List[Path] = []
            if self._bp_dir is not None and self._bp_dir.is_dir():
                files = sorted(self._bp_dir.glob("*.bp.json"))
            for f in files:
                self.file_combo.addItem(f.name, str(f))
            if not files:
                self.file_combo.addItem("(示例蓝图 · 点击「保存」写入项目)", "")
                self._current_file = None
                self._doc = create_blueprint_template("kill_reward", "kill_reward", "击杀奖励示例")
                self._undo_stack.clear()
                self._redo_stack.clear()
                self._set_dirty(False)
                self._rewatch_current_file()
                self._rebuild_all()
                self._schedule_frame_all(50)
                return

            target = select_path or self._current_file
            idx = 0
            if target is not None:
                for i in range(self.file_combo.count()):
                    if self.file_combo.itemData(i) == str(target):
                        idx = i
                        break
            self.file_combo.setCurrentIndex(idx)
            if select_first or target is not None:
                p = Path(self.file_combo.itemData(idx))
                self._load_file(p)
        finally:
            self._rebuilding = False

    def _on_file_combo_changed(self, index: int) -> None:
        if self._rebuilding or index < 0:
            return
        raw = str(self.file_combo.itemData(index) or "")
        if not raw:
            return
        p = Path(raw)
        if p.is_file() and p != self._current_file:
            if not self._confirm_discard_if_dirty():
                self._refresh_file_list(select_path=self._current_file)
                return
            self._load_file(p)

    def _load_file(self, path: Path) -> None:
        try:
            self._doc = load_blueprint_file(path)
            self._current_file = path
            self._undo_stack.clear()
            self._redo_stack.clear()
            self._sim_nodes.clear()
            self._sim_edges.clear()
            self._last_edit_undo_key = None
            self.ext_banner.setVisible(False)
            self._set_dirty(False)
            self._rewatch_current_file()
            self._rebuild_all()
            self._schedule_frame_all(40)
            self._set_status(f"已加载：{path.name}")
        except Exception as exc:
            QMessageBox.warning(self, "加载失败", f"无法读取蓝图文件：\n{exc}")

    def _new_blueprint_dialog(self) -> None:
        if not self._confirm_discard_if_dirty():
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("新建蓝图触发器")
        dlg.resize(450, 240)
        form = QFormLayout(dlg)

        name_edit = QLineEdit("自定义触发器")
        id_edit = QLineEdit("my_trigger")
        tpl_combo = QComboBox()
        for k, meta in BUILTIN_BLUEPRINT_TEMPLATES.items():
            tpl_combo.addItem(f"{meta['name']} — {meta['desc']}", k)

        form.addRow("蓝图名称", name_edit)
        form.addRow("模块 ID (.py)", id_edit)
        form.addRow("起始模板", tpl_combo)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        bp_id = sanitize_identifier(id_edit.text(), "my_trigger")
        bp_name = name_edit.text().strip() or bp_id
        tpl_key = str(tpl_combo.currentData() or "blank")
        self._doc = create_blueprint_template(tpl_key, bp_id, bp_name)
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._last_edit_undo_key = None

        if self._bp_dir is not None:
            self._bp_dir.mkdir(parents=True, exist_ok=True)
            target = self._bp_dir / f"{bp_id}.bp.json"
            suffix = 1
            while target.exists():
                bp_id_try = f"{bp_id}_{suffix}"
                target = self._bp_dir / f"{bp_id_try}.bp.json"
                suffix += 1
            self._doc["id"] = target.name.replace(".bp.json", "")
            self._suppress_watcher = True
            try:
                self._doc = save_blueprint_file(target, self._doc)
            finally:
                self._suppress_watcher = False
            self._current_file = target
            self._refresh_file_list(select_path=target)
            if self.chk_auto_compile.isChecked():
                self.compile_to_project(silent=True)
        else:
            self._current_file = None
            self._rebuild_all()
            self._schedule_frame_all(40)

    def _delete_current_blueprint(self) -> None:
        if self._current_file is None or not self._current_file.is_file():
            QMessageBox.information(self, "提示", "当前为未保存的示例蓝图，无需删除。")
            return
        bp_id = sanitize_identifier(self._doc.get("id", ""), "")
        ans = QMessageBox.question(
            self,
            "确认删除蓝图",
            f"确定要删除蓝图「{self._current_file.name}」及其编译产物 `{bp_id}.py` 吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._suppress_watcher = True
        try:
            try:
                self._current_file.unlink(missing_ok=True)
            except Exception:
                pass
            if self._out_dir is not None and bp_id:
                py_file = self._out_dir / f"{bp_id}.py"
                try:
                    py_file.unlink(missing_ok=True)
                except Exception:
                    pass
                sync_blueprints_init(self._out_dir)
        finally:
            self._suppress_watcher = False
        self._current_file = None
        self._set_dirty(False)
        self._refresh_file_list(select_first=True)
        self._set_status(f"已删除蓝图：{bp_id}")

    def _resume_watcher(self) -> None:
        self._suppress_watcher = False

    def save_now(self) -> bool:
        if self._bp_dir is None:
            QMessageBox.information(self, "未选择项目", "请先在「项目工作台」选择一个项目目录后再保存蓝图。")
            return False
        bp_id = sanitize_identifier(self._doc.get("id", "my_trigger"), "my_trigger")
        self._doc["id"] = bp_id
        if self._current_file is None:
            self._current_file = self._bp_dir / f"{bp_id}.bp.json"
        self._suppress_watcher = True
        try:
            self._doc = save_blueprint_file(self._current_file, self._doc)
        finally:
            self._watcher_resume.start(250)
        self.ext_banner.setVisible(False)
        self._set_dirty(False)
        self._rewatch_current_file()
        self._refresh_file_list(select_path=self._current_file)
        self._log("INFO", f"[蓝图] 已保存：{self._current_file.name}")
        if self.chk_auto_compile.isChecked():
            self.compile_to_project(silent=True)
        else:
            self._set_status(f"已保存：{self._current_file.name}")
        if self._on_saved is not None:
            try:
                self._on_saved()
            except Exception:
                pass
        return True

    def refresh_ui_catalog(self) -> None:
        """重新扫描项目 src/ui_layouts/*.ui.json，保持与 UI 设计器实时同步。"""
        cfg = self._get_cfg()
        proj = Path(cfg.project_path) if (cfg and cfg.project_path) else None
        self._ui_catalog = scan_project_ui_layouts(proj)
        self._rebuild_inspector()

    def jump_to_or_create_ui_event(self, event_name: str, mode: str = "sync") -> str:
        """由 UI 设计器一键跳转调用：若当前蓝图或项目蓝图已有匹配 UI 事件节点则直接聚焦，否则在当前蓝图新建并选中。"""
        ev = str(event_name or "").strip() or ("ui:sync_click" if mode == "sync" else "ui:confirm")
        want_type = "event_ui_sync_click" if mode == "sync" else "event_ui_action"
        pin_key = "sync_key" if mode == "sync" else "action"

        # 1. 先查当前已打开蓝图
        for n in self._doc.get("nodes", []):
            if n.get("type") == want_type and str(n.get("values", {}).get(pin_key) or "").strip() == ev:
                self._focus_node_id(n["id"])
                self._set_status(f"🎨 已定位 UI 事件节点：{ev}")
                return n["id"]

        # 2. 查项目内其他 .bp.json 是否已绑定该事件
        if self._bp_dir is not None and self._bp_dir.is_dir():
            for p in sorted(self._bp_dir.glob("*.bp.json")):
                if p == self._current_file:
                    continue
                try:
                    bdoc = json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    continue
                for n in (bdoc.get("nodes") or []) if isinstance(bdoc, dict) else []:
                    if isinstance(n, dict) and n.get("type") == want_type and str((n.get("values") or {}).get(pin_key) or "").strip() == ev:
                        self._load_file(p)
                        self._focus_node_id(n["id"])
                        self._set_status(f"🎨 已切换至 {p.name} 并定位 UI 事件：{ev}")
                        return n["id"]

        # 3. 尚未绑定：在当前蓝图空白处新建事件节点并自动聚焦
        max_y = max((float(n.get("y", 0.0)) for n in self._doc.get("nodes", [])), default=60.0)
        new_nid = self._spawn_node_at(want_type, 80.0, max_y + 220.0)
        if new_nid:
            self._update_pin_value(new_nid, pin_key, ev, rebuild_scene=True)
            self._focus_node_id(new_nid)
            self._set_status(f"🎨 已在当前蓝图创建 UI 事件节点：{ev}")
        return new_nid or ""

    def compile_to_project(self, *, silent: bool = False) -> bool:
        cfg = self._get_cfg()
        if cfg is None or not cfg.project_path:
            if not silent:
                QMessageBox.information(self, "未选择项目", "请先在「项目工作台」选择一个项目目录。")
            return False
        res, out_path = compile_and_write_blueprint(self._doc, Path(cfg.project_path))
        self._update_compile_ui(res)
        if not res.ok or out_path is None:
            if not silent:
                QMessageBox.warning(self, "编译失败", "\n".join(res.errors))
            return False
        rel = out_path
        try:
            rel = out_path.relative_to(Path(cfg.project_path))
        except Exception:
            pass
        msg = f"⚡ 编译成功 → {rel}"
        self._set_status(msg)
        self._log("OK", f"[蓝图] {msg}")
        return True

    def compile_all_in_project(self) -> Tuple[int, List[Tuple[str, List[str]]]]:
        cfg = self._get_cfg()
        if cfg is None or not cfg.project_path:
            QMessageBox.information(self, "未选择项目", "请先在「项目工作台」选择一个项目目录。")
            return 0, []
        if self._dirty and self._current_file is not None:
            self.save_now()
        ok_cnt, failed = compile_all_blueprints(Path(cfg.project_path))
        if failed:
            detail = "\n".join(f"{name}: {'; '.join(errs)}" for name, errs in failed)
            QMessageBox.warning(self, "批量编译完成（有错误）", f"成功 {ok_cnt} 个，失败 {len(failed)} 个：\n{detail}")
        else:
            msg = f"⚡ 批量编译完成：{ok_cnt} 个蓝图全部通过"
            self._set_status(msg)
            self._log("OK", f"[蓝图] {msg}")
        return ok_cnt, failed

    def _open_output_dir(self) -> None:
        if self._out_dir is None:
            QMessageBox.information(self, "提示", "请先在项目工作台选择一个项目。")
            return
        self._out_dir.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(str(self._out_dir))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(self._out_dir)])
        except Exception:
            pass

    # ── 撤销 / 重做 / 脏标记 ─────────────────────────────────────────────────

    def _push_undo(self, *, coalesce_key: Optional[Tuple[str, str]] = None) -> None:
        if coalesce_key is not None and coalesce_key == self._last_edit_undo_key and self._undo_stack:
            return
        self._last_edit_undo_key = coalesce_key
        self._undo_stack.append(copy.deepcopy(self._doc))
        if len(self._undo_stack) > 60:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._last_edit_undo_key = None
        self._drag_undo_active = False
        self._sim_current_node = None
        self._redo_stack.append(copy.deepcopy(self._doc))
        self._doc = self._undo_stack.pop()
        self._set_dirty(True)
        self._rebuild_all()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        self._last_edit_undo_key = None
        self._drag_undo_active = False
        self._sim_current_node = None
        self._undo_stack.append(copy.deepcopy(self._doc))
        self._doc = self._redo_stack.pop()
        self._set_dirty(True)
        self._rebuild_all()

    def _set_dirty(self, dirty: bool) -> None:
        self._dirty = dirty
        self.btn_save.setText("💾 保存 *" if dirty else "💾 保存")

    def _set_status(self, text: str) -> None:
        self.lbl_status.setText(text)

    def _log(self, level: str, msg: str) -> None:
        if self._on_log is None:
            return
        try:
            self._on_log(level, msg)
        except TypeError:
            self._on_log(msg)

    def _schedule_frame_all(self, delay_ms: int = 40) -> None:
        if getattr(self, "_suppress_watcher", False):
            return
        self._frame_all_timer.stop()
        self._frame_all_timer.setInterval(max(0, int(delay_ms)))
        self._frame_all_timer.start()

    def _frame_all_if_alive(self) -> None:
        graph_view = getattr(self, "graph_view", None)
        if self._suppress_watcher or graph_view is None:
            return
        try:
            if graph_view.scene() is None:
                return
            graph_view.frame_all()
        except RuntimeError:
            # The page can be closed while a queued timer event is pending.
            return

    def stop_watcher(self) -> None:
        self._suppress_watcher = True
        self._watcher_resume.stop()
        self._palette_timer.stop()
        self._compile_timer.stop()
        self._frame_all_timer.stop()
        existing = self._watcher.files()
        if existing:
            self._watcher.removePaths(existing)

    def closeEvent(self, event) -> None:
        self.stop_watcher()
        super().closeEvent(event)

    # ── 节点库（常用 + 2700+ 魔兽原生/JAPI）、自定义节点与变量栏 ─────────────

    def _resolve_node_def(self, node_type: str) -> Optional[NodeDef]:
        return resolve_any_node_def(node_type, embedded_custom_specs=self._doc.get("custom_node_defs"))

    def _resolve_node_meta(self, node_type: str):
        return resolve_any_node_meta(node_type, embedded_custom_specs=self._doc.get("custom_node_defs"))

    def _set_palette_scope(self, scope_key: str) -> None:
        idx = self.palette_scope_combo.findData(scope_key)
        if idx >= 0 and self.palette_scope_combo.currentIndex() != idx:
            self.palette_scope_combo.setCurrentIndex(idx)
        else:
            for k, b in self._pal_scope_btns.items():
                b.setChecked(k == scope_key)
            self._rebuild_palette()

    def _on_palette_scope_combo_changed(self, _idx: int) -> None:
        scope = str(self.palette_scope_combo.currentData() or "all")
        for k, b in self._pal_scope_btns.items():
            b.setChecked(k == scope)
        self._rebuild_palette()

    def _make_palette_leaf(self, nd: NodeDef) -> QTreeWidgetItem:
        meta = get_war3_node_meta(nd.node_type) if nd.category.startswith("war3_") else None
        capability_hints = _node_capability_hints(nd, meta)
        title = f"{nd.title}  [{' / '.join(capability_hints)}]" if capability_hints else nd.title
        ch = QTreeWidgetItem([title])
        ch.setData(0, Qt.ItemDataRole.UserRole, nd.node_type)
        sig = _format_node_signature(nd)
        hint = f"兼容性提示: {' / '.join(capability_hints)}\n" if capability_hints else ""
        tip = f"{nd.title}\n{hint}{sig}\n{nd.description}".strip() if sig else f"{nd.title}\n{hint}{nd.description}".strip()
        ch.setToolTip(0, tip)
        return ch

    def _populate_war3_category_into_parent(self, parent_item: QTreeWidgetItem, cat_key: str) -> None:
        """懒加载指定魔兽原生库的全部子分组节点（展开瞬间加载，零启动卡顿）。"""
        parent_item.takeChildren()
        war3_defs = get_war3_node_defs()
        sub_groups: Dict[str, List[NodeDef]] = {}
        for ntype, nd in war3_defs.items():
            if nd.category != cat_key:
                continue
            m = get_war3_node_meta(ntype)
            sub_lbl = m.sub_category if m else cat_key
            sub_groups.setdefault(sub_lbl, []).append(nd)
        color_map = {
            "war3_common": "#38BDF8",
            "war3_bj": "#60A5FA",
            "war3_japi": "#C084FC",
            "war3_ai": "#818CF8",
        }
        col = color_map.get(cat_key, "#38BDF8")
        for sub_lbl in sorted(sub_groups.keys()):
            items = sorted(sub_groups[sub_lbl], key=lambda d: d.title)
            sub_item = QTreeWidgetItem([f"{sub_lbl} ({len(items)})"])
            sub_item.setFlags(sub_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            sub_item.setForeground(0, QColor(col))
            sf = sub_item.font(0)
            sf.setBold(True)
            sub_item.setFont(0, sf)
            parent_item.addChild(sub_item)
            for nd in items:
                sub_item.addChild(self._make_palette_leaf(nd))

    def _on_palette_item_expanded(self, item: QTreeWidgetItem) -> None:
        lazy_cat = str(item.data(0, Qt.ItemDataRole.UserRole + 1) or "")
        if not lazy_cat:
            return
        item.setData(0, Qt.ItemDataRole.UserRole + 1, "")
        self._populate_war3_category_into_parent(item, lazy_cat)

    def _rebuild_palette(self) -> None:
        kw = self.palette_search.text().strip() if hasattr(self, "palette_search") else ""
        scope = str(self.palette_scope_combo.currentData() or "all") if hasattr(self, "palette_scope_combo") else "all"
        self.palette_tree.clear()

        # 若在「常用」范围输入关键词，自动跨全库检索（含全部 3800+ 魔兽原生/BJ/JAPI/AI）
        effective_scope = "all" if (scope == "core" and kw) else scope

        # ⭐ 我的收藏置顶
        if self._favorite_nodes:
            fav_defs: List[NodeDef] = []
            for fnt in self._favorite_nodes:
                fnd = self._resolve_node_def(fnt)
                if fnd is not None and (not kw or match_node_keywords(fnd, kw, self._resolve_node_meta(fnt)) >= 0):
                    fav_defs.append(fnd)
            if fav_defs:
                fav_cat = QTreeWidgetItem([f"⭐ 我的收藏 ({len(fav_defs)})"])
                fav_cat.setFlags(fav_cat.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                fav_cat.setForeground(0, QColor("#FACC15"))
                ff = fav_cat.font(0)
                ff.setBold(True)
                fav_cat.setFont(0, ff)
                self.palette_tree.addTopLevelItem(fav_cat)
                for nd in fav_defs:
                    fav_cat.addChild(self._make_palette_leaf(nd))
                fav_cat.setExpanded(True)

        # 🕒 最近使用（无搜索词时展示）
        if not kw and self._recent_nodes and effective_scope in ("all", "core"):
            rec_defs = [nd for nt in self._recent_nodes[:8] if (nd := self._resolve_node_def(nt)) is not None]
            if rec_defs:
                rec_cat = QTreeWidgetItem([f"🕒 最近使用 ({len(rec_defs)})"])
                rec_cat.setFlags(rec_cat.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                rec_cat.setForeground(0, QColor("#94A3B8"))
                rf = rec_cat.font(0)
                rf.setBold(True)
                rec_cat.setFont(0, rf)
                self.palette_tree.addTopLevelItem(rec_cat)
                for nd in rec_defs:
                    rec_cat.addChild(self._make_palette_leaf(nd))
                rec_cat.setExpanded(False)

        # 🧩 自定义节点
        if effective_scope in ("core", "all", "custom"):
            customs = sorted(get_custom_node_defs().values(), key=lambda d: d.title)
            matched_c = [nd for nd in customs if not kw or match_node_keywords(nd, kw) >= 0]
            if matched_c:
                cat_item = QTreeWidgetItem([f"🧩 自定义节点 ({len(matched_c)})"])
                cat_item.setFlags(cat_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                cat_item.setForeground(0, QColor("#F472B6"))
                f = cat_item.font(0)
                f.setBold(True)
                cat_item.setFont(0, f)
                self.palette_tree.addTopLevelItem(cat_item)
                for nd in matched_c:
                    cat_item.addChild(self._make_palette_leaf(nd))
                cat_item.setExpanded(True)

        # 常用框架分类（事件/流控/战斗/玩家/查询/数学/变量）
        if effective_scope in ("core", "all"):
            grouped = get_nodes_by_category()
            for cat in CATEGORY_ORDER:
                meta = CATEGORY_META.get(cat, {"label": cat, "color": "#64748B"})
                nodes = grouped.get(cat, [])
                matched = [nd for nd in nodes if not kw or match_node_keywords(nd, kw) >= 0]
                if not matched:
                    continue
                cat_item = QTreeWidgetItem([f"{meta['label']} ({len(matched)})"])
                cat_item.setFlags(cat_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                cat_item.setForeground(0, QColor(meta["color"]).lighter(155))
                font = cat_item.font(0)
                font.setBold(True)
                cat_item.setFont(0, font)
                self.palette_tree.addTopLevelItem(cat_item)
                for nd in matched:
                    cat_item.addChild(self._make_palette_leaf(nd))
                cat_item.setExpanded(bool(kw) or effective_scope == "core")

        # 🛡 魔兽全量原生 / BJ / JAPI / AI 函数库（3800+ 函数）
        war3_libs = (
            ("war3_common", "🛡 魔兽原生 common.j", "#38BDF8"),
            ("war3_bj", "📘 魔兽 BJ blizzard.j", "#60A5FA"),
            ("war3_japi", "⚡ 魔兽 JAPI / MH / KK", "#C084FC"),
            ("war3_ai", "🤖 魔兽 AI common.ai", "#818CF8"),
        )
        if effective_scope in ("all", "war3_common", "war3_bj", "war3_japi", "war3_ai"):
            counts = get_war3_api_counts()
            if effective_scope == "all" and not kw:
                # 全部模式下直接展示 4 大魔兽原生库懒加载目录（点开即浏览全量 3800+ 函数，零卡顿！）
                for cat_key, title_lbl, col_hex in war3_libs:
                    cnt = counts.get(cat_key, 0)
                    if cnt <= 0:
                        continue
                    folder = QTreeWidgetItem([f"{title_lbl} ({cnt})"])
                    folder.setFlags(folder.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                    folder.setForeground(0, QColor(col_hex))
                    ff = folder.font(0)
                    ff.setBold(True)
                    folder.setFont(0, ff)
                    folder.setData(0, Qt.ItemDataRole.UserRole + 1, cat_key)
                    placeholder = QTreeWidgetItem(["展开加载全部函数..."])
                    placeholder.setFlags(placeholder.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                    folder.addChild(placeholder)
                    self.palette_tree.addTopLevelItem(folder)
            else:
                war3_defs = get_war3_node_defs()
                sub_groups: Dict[str, Tuple[str, List[Tuple[int, NodeDef]]]] = {}
                prefix_icon = {"war3_common": "🛡 ", "war3_bj": "📘 ", "war3_japi": "⚡ ", "war3_ai": "🤖 "}
                color_map = {"war3_common": "#38BDF8", "war3_bj": "#60A5FA", "war3_japi": "#C084FC", "war3_ai": "#818CF8"}
                total_added = 0
                max_items = 300 if (effective_scope == "all" and kw) else 2500
                for ntype, nd in war3_defs.items():
                    if effective_scope != "all" and nd.category != effective_scope:
                        continue
                    m = get_war3_node_meta(ntype)
                    score = 0
                    if kw:
                        score = _node_keyword_score(nd, kw, m)
                        if score < 0:
                            continue
                    sub_lbl = prefix_icon.get(nd.category, "") + (m.sub_category if m else nd.category)
                    col_hex = color_map.get(nd.category, "#38BDF8")
                    sub_groups.setdefault(sub_lbl, (col_hex, []))[1].append((score, nd))
                    total_added += 1
                    if total_added >= max_items:
                        break

                for sub_lbl in sorted(sub_groups.keys()):
                    col_hex, scored_items = sub_groups[sub_lbl]
                    scored_items.sort(key=lambda pair: (pair[0], pair[1].title))
                    cat_item = QTreeWidgetItem([f"{sub_lbl} ({len(scored_items)})"])
                    cat_item.setFlags(cat_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                    cat_item.setForeground(0, QColor(col_hex))
                    font = cat_item.font(0)
                    font.setBold(True)
                    cat_item.setFont(0, font)
                    self.palette_tree.addTopLevelItem(cat_item)
                    for _sc, nd in scored_items:
                        cat_item.addChild(self._make_palette_leaf(nd))
                    cat_item.setExpanded(bool(kw) or len(sub_groups) <= 3)

    def _rebuild_custom_nodes_ui(self) -> None:
        if not hasattr(self, "custom_node_list"):
            return
        self.custom_node_list.clear()
        for sp in get_custom_node_specs():
            mode_tag = "PURE" if sp.get("pure") else "ACT"
            item = QListWidgetItem(f"[{mode_tag}] {sp['title']} ({sp['node_type']})")
            item.setData(Qt.ItemDataRole.UserRole, sp["node_type"])
            item.setToolTip(str(sp.get("description") or ""))
            self.custom_node_list.addItem(item)

    def _persist_custom_nodes(self) -> None:
        cfg = self._get_cfg()
        if cfg is not None and cfg.project_path:
            save_custom_nodes_for_project(Path(cfg.project_path))

    def _create_custom_node_dialog(self) -> None:
        cfg = self._get_cfg()
        proj = Path(cfg.project_path) if (cfg and cfg.project_path) else None
        dlg = CustomNodeEditorDialog(self, project_root=proj, highlighter_cls=PythonCodeHighlighter)
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.result_spec is None:
            return
        nd, norm = register_custom_node(dlg.result_spec)
        self._persist_custom_nodes()
        self._rebuild_custom_nodes_ui()
        self._rebuild_palette()
        self._set_status(f"🧩 已保存自定义节点：{nd.title} ({nd.node_type})")
        self._log("OK", f"[蓝图] 已创建自定义节点：{nd.title} ({nd.node_type})")

    def _edit_selected_custom_node(self) -> None:
        cur = self.custom_node_list.currentItem()
        if cur is None:
            return
        ntype = str(cur.data(Qt.ItemDataRole.UserRole) or "")
        self._edit_custom_node_by_type(ntype)

    def _edit_custom_node_by_type(self, ntype: str) -> None:
        spec = get_custom_node_spec(ntype) or (self._doc.get("custom_node_defs") or {}).get(ntype)
        if spec is None:
            return
        cfg = self._get_cfg()
        proj = Path(cfg.project_path) if (cfg and cfg.project_path) else None
        dlg = CustomNodeEditorDialog(self, initial_spec=spec, project_root=proj, highlighter_cls=PythonCodeHighlighter)
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.result_spec is None:
            return
        if dlg.result_spec["node_type"] != ntype:
            unregister_custom_node(ntype)
        nd, norm = register_custom_node(dlg.result_spec)
        self._doc.setdefault("custom_node_defs", {})[nd.node_type] = norm
        self._persist_custom_nodes()
        self._rebuild_custom_nodes_ui()
        self._rebuild_palette()
        self._rebuild_scene()
        self._schedule_compile()
        self._set_status(f"🧩 已更新自定义节点：{nd.title}")

    def _delete_selected_custom_node(self) -> None:
        cur = self.custom_node_list.currentItem()
        if cur is None:
            return
        ntype = str(cur.data(Qt.ItemDataRole.UserRole) or "")
        ans = QMessageBox.question(
            self,
            "删除自定义节点",
            f"确定从项目库中移除自定义节点 `{ntype}` 吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        unregister_custom_node(ntype)
        self._persist_custom_nodes()
        self._rebuild_custom_nodes_ui()
        self._rebuild_palette()
        self._set_status(f"已删除自定义节点：{ntype}")

    def _spawn_selected_custom_node(self, *_args) -> None:
        cur = self.custom_node_list.currentItem()
        if cur is None:
            return
        ntype = str(cur.data(Qt.ItemDataRole.UserRole) or "")
        if not ntype:
            return
        center = self.graph_view.mapToScene(self.graph_view.viewport().rect().center())
        self._spawn_node_at(ntype, center.x() - 110.0, center.y() - 40.0)

    def _load_favorites(self) -> None:
        self._favorite_nodes = []
        if self._bp_dir is None:
            return
        fp = self._bp_dir / "favorites.json"
        if not fp.is_file():
            return
        try:
            raw = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self._favorite_nodes = [str(x) for x in raw if isinstance(x, str)]
        except Exception:
            pass

    def _save_favorites(self) -> None:
        if self._bp_dir is None:
            return
        try:
            self._bp_dir.mkdir(parents=True, exist_ok=True)
            (self._bp_dir / "favorites.json").write_text(
                json.dumps(self._favorite_nodes, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception:
            pass

    def toggle_favorite_node(self, node_type: str) -> bool:
        if not node_type:
            return False
        if node_type in self._favorite_nodes:
            self._favorite_nodes.remove(node_type)
            added = False
        else:
            self._favorite_nodes.insert(0, node_type)
            added = True
        self._save_favorites()
        self._rebuild_palette()
        return added

    def _record_recent_node(self, node_type: str) -> None:
        if not node_type or node_type in ("reroute_exec", "reroute_data"):
            return
        if node_type in self._recent_nodes:
            self._recent_nodes.remove(node_type)
        self._recent_nodes.insert(0, node_type)
        if len(self._recent_nodes) > 16:
            self._recent_nodes = self._recent_nodes[:16]

    def _next_center_spawn_pos(self) -> Tuple[float, float]:
        center = self.graph_view.mapToScene(self.graph_view.viewport().rect().center())
        step = self._spawn_cascade_idx % 8
        self._spawn_cascade_idx += 1
        return (center.x() - 120.0 + step * 36.0, center.y() - 60.0 + step * 28.0)

    def _on_palette_context_menu(self, pos: QPoint) -> None:
        item = self.palette_tree.itemAt(pos)
        if item is None:
            return
        ntype = str(item.data(0, Qt.ItemDataRole.UserRole) or "")
        if not ntype:
            return
        is_fav = ntype in self._favorite_nodes
        menu = QMenu(self)
        act_add = menu.addAction("➕ 添加到画布中央")
        act_fav = menu.addAction("☆ 取消收藏" if is_fav else "⭐ 收藏到常用顶栏")
        act = menu.exec(self.palette_tree.viewport().mapToGlobal(pos))
        if act == act_add:
            sx, sy = self._next_center_spawn_pos()
            self._spawn_node_at(ntype, sx, sy)
        elif act == act_fav:
            self.toggle_favorite_node(ntype)

    def _on_palette_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        ntype = str(item.data(0, Qt.ItemDataRole.UserRole) or "")
        if not ntype:
            return
        sx, sy = self._next_center_spawn_pos()
        self._spawn_node_at(ntype, sx, sy)

    def _rebuild_variables_ui(self) -> None:
        self.var_list.clear()
        for v in self._doc.get("variables", []):
            item = QListWidgetItem(f"{v['name']} : {v['type']} = {v.get('default')!r}")
            item.setData(Qt.ItemDataRole.UserRole, v["name"])
            self.var_list.addItem(item)

    def _add_variable_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("新增蓝图变量")
        form = QFormLayout(dlg)
        name_edit = QLineEdit("counter")
        type_combo = QComboBox()
        for tkey, tlabel in VAR_TYPE_CHOICES:
            type_combo.addItem(tlabel, tkey)
        def_edit = QLineEdit("0")
        form.addRow("变量名", name_edit)
        form.addRow("类型", type_combo)
        form.addRow("初始值", def_edit)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        vname = sanitize_identifier(name_edit.text(), "var_1")
        vtype = str(type_combo.currentData() or "int")
        raw_def = def_edit.text()
        default_val: Any = raw_def
        if vtype == "int":
            try:
                default_val = int(float(raw_def))
            except ValueError:
                default_val = 0
        elif vtype == "float":
            try:
                default_val = float(raw_def)
            except ValueError:
                default_val = 0.0
        elif vtype == "bool":
            default_val = raw_def.strip().lower() in ("1", "true", "yes", "on")
        elif vtype in ("unit", "player"):
            default_val = None

        self._push_undo()
        vars_list = self._doc.setdefault("variables", [])
        vars_list = [v for v in vars_list if v["name"] != vname]
        vars_list.append({"name": vname, "type": vtype, "default": default_val})
        self._doc["variables"] = vars_list
        self._set_dirty(True)
        self._rebuild_variables_ui()
        self._schedule_compile()

    def _delete_selected_variable(self) -> None:
        cur = self.var_list.currentItem()
        if cur is None:
            return
        vname = str(cur.data(Qt.ItemDataRole.UserRole) or "")
        self._push_undo()
        self._doc["variables"] = [v for v in self._doc.get("variables", []) if v["name"] != vname]
        self._set_dirty(True)
        self._rebuild_variables_ui()
        self._schedule_compile()

    def _spawn_var_node(self, node_type: str) -> None:
        cur = self.var_list.currentItem()
        vname = str(cur.data(Qt.ItemDataRole.UserRole) or "") if cur is not None else ""
        if not vname and self._doc.get("variables"):
            vname = self._doc["variables"][0]["name"]
        center = self.graph_view.mapToScene(self.graph_view.viewport().rect().center())
        self._push_undo()
        node = make_node_instance(
            node_type,
            center.x() - 100.0,
            center.y() - 30.0,
            values={"var_name": vname or "counter"},
        )
        self._doc["nodes"].append(node)
        self._set_dirty(True)
        self._rebuild_scene(select_node_id=node["id"])
        self._schedule_compile()

    # ── 元信息同步 ───────────────────────────────────────────────────────────

    def _rebuild_meta_ui(self) -> None:
        self._rebuilding = True
        try:
            self.meta_name_edit.setText(str(self._doc.get("name") or ""))
            self.meta_id_edit.setText(str(self._doc.get("id") or ""))
            self.meta_desc_edit.setPlainText(str(self._doc.get("description") or ""))
            self.meta_auto_reg.setChecked(bool(self._doc.get("auto_register", True)))
            bp_id = sanitize_identifier(str(self._doc.get("id") or "my_trigger"), "my_trigger")
            if self._out_dir is not None:
                self.lbl_output_preview.setText(str(self._out_dir / f"{bp_id}.py"))
            else:
                self.lbl_output_preview.setText(f"src/trigger/blueprints/{bp_id}.py")
        finally:
            self._rebuilding = False

    def _on_meta_changed(self) -> None:
        if self._rebuilding:
            return
        self._doc["name"] = self.meta_name_edit.text().strip() or self._doc.get("id", "my_trigger")
        self._doc["id"] = sanitize_identifier(self.meta_id_edit.text(), "my_trigger")
        self._doc["description"] = self.meta_desc_edit.toPlainText().strip()
        self._doc["auto_register"] = self.meta_auto_reg.isChecked()
        self._set_dirty(True)
        self._schedule_compile()

    # ── 画布重建与编辑操作 ───────────────────────────────────────────────────

    def _rebuild_all(self) -> None:
        self._rebuild_meta_ui()
        self._rebuild_variables_ui()
        self._rebuild_scene()
        self._schedule_compile()

    def _rebuild_scene(self, *, select_node_id: Optional[str] = None) -> None:
        self._rebuilding = True
        try:
            prev_selected = {nid for nid, it in self._node_items.items() if it.isSelected()}
            if select_node_id:
                prev_selected = {select_node_id}

            self.scene.clear()
            self._node_items.clear()
            self._edge_items.clear()
            self._edges_by_node.clear()
            self._comment_items.clear()

            # 1. 绘制 UE5 注释分组框（位于底层 z=-20）
            for c in self._doc.get("comments", []):
                c_item = BlueprintCommentBoxItem(
                    comment_data=c,
                    get_node_items=lambda: self._node_items,
                    on_changed=self._on_comment_changed,
                    on_drag_started=self._on_node_drag_started,
                )
                self.scene.addItem(c_item)
                self._comment_items[c["id"]] = c_item

            conn_in: Dict[str, Set[str]] = {}
            conn_out: Dict[str, Set[str]] = {}
            node_map = {n["id"]: n for n in self._doc.get("nodes", [])}
            reroute_pin_types: Dict[str, str] = {}
            for e in self._doc.get("edges", []):
                conn_out.setdefault(e["from_node"], set()).add(e["from_pin"])
                conn_in.setdefault(e["to_node"], set()).add(e["to_pin"])
                fn_data = node_map.get(e["from_node"])
                if fn_data is not None:
                    fdef = self._resolve_node_def(fn_data["type"])
                    if fdef is not None:
                        fp = next((p for p in fdef.outputs if p.name == e["from_pin"]), None)
                        if fp is not None and fp.pin_type != "any":
                            reroute_pin_types[e["to_node"]] = fp.pin_type

            # 2. 绘制节点图元
            for node in self._doc.get("nodes", []):
                nd = self._resolve_node_def(node["type"])
                if nd is None:
                    continue
                rr_type = reroute_pin_types.get(node["id"])
                rr_col = pin_color(rr_type) if rr_type else None
                dmeta = self._resolve_node_meta(node["type"])
                hdr_col = dmeta.color if (dmeta is not None and dmeta.kind == "custom") else None
                item = BlueprintNodeItem(
                    node_data=node,
                    node_def=nd,
                    connected_inputs=conn_in.get(node["id"], set()),
                    connected_outputs=conn_out.get(node["id"], set()),
                    on_moved=self._on_node_moved,
                    on_drag_started=self._on_node_drag_started,
                    is_unreachable=(node["id"] in self._unreachable_ids),
                    is_sim_active=(node["id"] in self._sim_nodes),
                    is_sim_current=(node["id"] == self._sim_current_node),
                    has_breakpoint=(node["id"] in self._breakpoints),
                    reroute_color=rr_col,
                    header_color=hdr_col,
                )
                self.scene.addItem(item)
                self._node_items[node["id"]] = item
                if node["id"] in prev_selected:
                    item.setSelected(True)

            # 3. 绘制贝塞尔连线（继承中继节点推断类型颜色 & UE5 试运行橙色光晕）
            for e in self._doc.get("edges", []):
                fn_item = self._node_items.get(e["from_node"])
                tn_item = self._node_items.get(e["to_node"])
                if fn_item is None or tn_item is None:
                    continue
                fpin = next((p for p in fn_item.node_def.outputs if p.name == e["from_pin"]), None)
                ptype = fpin.pin_type if fpin is not None else "any"
                if ptype == "any" and e["from_node"] in reroute_pin_types:
                    ptype = reroute_pin_types[e["from_node"]]
                e_item = BlueprintEdgeItem(
                    e["id"],
                    e["from_node"],
                    e["from_pin"],
                    e["to_node"],
                    e["to_pin"],
                    ptype,
                    is_sim_active=(e["id"] in self._sim_edges),
                )
                p1 = fn_item.pin_scene_pos(e["from_pin"], is_input=False)
                p2 = tn_item.pin_scene_pos(e["to_pin"], is_input=True)
                e_item.update_endpoints(p1, p2)
                self.scene.addItem(e_item)
                self._edge_items[e["id"]] = e_item
                for endpoint in {e_item.from_node, e_item.to_node}:
                    self._edges_by_node.setdefault(endpoint, []).append(e_item)
        finally:
            self._rebuilding = False

        self._rebuild_inspector()
        self._on_viewport_changed()

    def _on_node_drag_started(self) -> None:
        if not self._rebuilding and not self._drag_undo_active:
            self._drag_undo_active = True
            self._push_undo()

    def _on_node_drag_finished(self) -> None:
        self._drag_undo_active = False

    def _on_node_moved(self, node_id: str, x: float, y: float) -> None:
        if self._rebuilding:
            return
        for n in self._doc.get("nodes", []):
            if n["id"] == node_id:
                n["x"] = round(float(x), 1)
                n["y"] = round(float(y), 1)
                break
        for e_item in self._edges_by_node.get(node_id, ()):
            fn_item = self._node_items.get(e_item.from_node)
            tn_item = self._node_items.get(e_item.to_node)
            if fn_item is not None and tn_item is not None:
                e_item.update_endpoints(
                    fn_item.pin_scene_pos(e_item.from_pin, is_input=False),
                    tn_item.pin_scene_pos(e_item.to_pin, is_input=True),
                )
        self._set_dirty(True)
        if hasattr(self, "minimap"):
            self.minimap.update()

    def _spawn_var_at(self, var_name: str, x: float, y: float, is_set: bool) -> None:
        ntype = "var_set" if is_set else "var_get"
        self._push_undo()
        node = make_node_instance(
            ntype,
            round(x / 12.0) * 12.0,
            round(y / 12.0) * 12.0,
            values={"var_name": var_name or "counter"},
        )
        self._doc["nodes"].append(node)
        self._set_dirty(True)
        self._rebuild_scene(select_node_id=node["id"])
        self._schedule_compile()

    def _spawn_node_at(self, node_type: str, x: float, y: float) -> Optional[str]:
        if self._resolve_node_def(node_type) is None:
            return None
        self._push_undo()
        self._record_recent_node(node_type)
        if node_type.startswith("custom_"):
            sp = get_custom_node_spec(node_type)
            if sp is not None:
                self._doc.setdefault("custom_node_defs", {})[node_type] = sp
        node = make_node_instance(
            node_type,
            round(x / 12.0) * 12.0,
            round(y / 12.0) * 12.0,
            embedded_custom_specs=self._doc.get("custom_node_defs"),
        )
        self._doc["nodes"].append(node)
        self._set_dirty(True)
        self._rebuild_scene(select_node_id=node["id"])
        self._schedule_compile()
        return node["id"]

    def _spawn_and_connect(
        self,
        new_type: str,
        x: float,
        y: float,
        new_pin: str,
        start_node: str,
        start_pin: str,
        start_is_input: bool,
    ) -> None:
        """UE 风格：拖线松开到空白处，一次性完成新建节点并自动连线（单步可撤销）。"""
        if self._resolve_node_def(new_type) is None:
            return
        self._push_undo()
        self._record_recent_node(new_type)
        if new_type.startswith("custom_"):
            sp = get_custom_node_spec(new_type)
            if sp is not None:
                self._doc.setdefault("custom_node_defs", {})[new_type] = sp
        node = make_node_instance(
            new_type,
            round(x / 12.0) * 12.0,
            round(y / 12.0) * 12.0,
            embedded_custom_specs=self._doc.get("custom_node_defs"),
        )
        self._doc["nodes"].append(node)

        if start_is_input:
            fn, fp, tn, tp = node["id"], new_pin, start_node, start_pin
        else:
            fn, fp, tn, tp = start_node, start_pin, node["id"], new_pin

        self._apply_connection_no_undo(fn, fp, tn, tp)
        self._set_dirty(True)
        self._rebuild_scene(select_node_id=node["id"])
        self._schedule_compile()

    def _apply_connection_no_undo(self, fn: str, fp: str, tn: str, tp: str) -> bool:
        node_map = {n["id"]: n for n in self._doc["nodes"]}
        if fn not in node_map or tn not in node_map or fn == tn:
            return False
        fdef = self._resolve_node_def(node_map[fn]["type"])
        tdef = self._resolve_node_def(node_map[tn]["type"])
        if fdef is None or tdef is None:
            return False
        fpin = next((p for p in fdef.outputs if p.name == fp), None)
        tpin = next((p for p in tdef.inputs if p.name == tp), None)
        if fpin is None or tpin is None or not is_pin_type_compatible(fpin.pin_type, tpin.pin_type):
            return False

        edges = self._doc["edges"]
        if fpin.pin_type == "exec":
            edges = [e for e in edges if not (e["from_node"] == fn and e["from_pin"] == fp)]
        else:
            edges = [e for e in edges if not (e["to_node"] == tn and e["to_pin"] == tp)]
        edges = [
            e for e in edges
            if not (e["from_node"] == fn and e["from_pin"] == fp and e["to_node"] == tn and e["to_pin"] == tp)
        ]
        edges.append(make_edge_instance(fn, fp, tn, tp))
        self._doc["edges"] = edges
        return True

    def _on_connect_pins(self, fn: str, fp: str, tn: str, tp: str) -> None:
        self._push_undo()
        if not self._apply_connection_no_undo(fn, fp, tn, tp):
            self._undo_stack.pop()
            return
        self._set_dirty(True)
        self._rebuild_scene()
        self._schedule_compile()

    def _disconnect_pin(self, node_id: str, pin_name: str, is_input: bool) -> None:
        self._push_undo()
        if is_input:
            self._doc["edges"] = [
                e for e in self._doc["edges"]
                if not (e["to_node"] == node_id and e["to_pin"] == pin_name)
            ]
        else:
            self._doc["edges"] = [
                e for e in self._doc["edges"]
                if not (e["from_node"] == node_id and e["from_pin"] == pin_name)
            ]
        self._set_dirty(True)
        self._rebuild_scene()
        self._schedule_compile()

    def _disconnect_all_on_node(self, node_id: str) -> None:
        before = len(self._doc.get("edges", []))
        new_edges = [e for e in self._doc.get("edges", []) if e["from_node"] != node_id and e["to_node"] != node_id]
        if len(new_edges) == before:
            return
        self._push_undo()
        self._doc["edges"] = new_edges
        self._set_dirty(True)
        self._rebuild_scene()
        self._schedule_compile()
        self._set_status(f"✂ 已断开节点 {node_id} 的 {before - len(new_edges)} 条连线")

    def _detach_input_for_replug(self, node_id: str, pin_name: str) -> Optional[Tuple[BlueprintNodeItem, str, PinDef]]:
        """UE5 拔插重连：移除该输入引脚上的现有连线，并返回其上游源输出引脚图元以无缝继续拖拽。"""
        edge = next(
            (e for e in self._doc.get("edges", []) if e["to_node"] == node_id and e["to_pin"] == pin_name),
            None,
        )
        if edge is None:
            return None
        fn, fp = edge["from_node"], edge["from_pin"]
        self._push_undo()
        self._doc["edges"] = [e for e in self._doc["edges"] if e["id"] != edge["id"]]
        self._set_dirty(True)
        self._rebuild_scene()
        self._schedule_compile()
        src_item = self._node_items.get(fn)
        if src_item is None:
            return None
        src_pdef = next((p for p in src_item.node_def.outputs if p.name == fp), None)
        if src_pdef is None:
            return None
        return (src_item, fp, src_pdef)

    def _quick_edit_pin_inline(self, node_id: str, pin_name: str, global_pos: QPoint) -> None:
        """UE5 画布原地双击改值：直接在节点引脚位置弹出内联编辑器。"""
        node = next((n for n in self._doc.get("nodes", []) if n["id"] == node_id), None)
        if node is None:
            return
        nd = self._resolve_node_def(node["type"])
        if nd is None:
            return
        pin = next((p for p in nd.inputs if p.name == pin_name), None)
        if pin is None:
            return
        # 物编 ID / 地图区域 / 资源浏览器直接复用专业选择器
        if pin.picker == "region":
            self._pick_map_region(node_id)
            return
        if pin.picker in ("unit_id", "ability_id", "item_id", "buff_id", "upgrade_id", "destructable_id", "doodad_id"):
            cur_v = str(node.get("values", {}).get(pin.name, pin.default) or "")
            dummy = QLineEdit(cur_v)
            self._pick_object_id(node_id, pin.name, pin.picker.replace("_id", ""), dummy)
            return
        if pin.picker in ("model", "sound", "image"):
            cur_v = str(node.get("values", {}).get(pin.name, pin.default) or "")
            dummy = QLineEdit(cur_v)
            self._pick_asset_path(node_id, pin.name, pin.picker, dummy)
            return

        cur_val = node.get("values", {}).get(pin.name, pin.default)
        popup = InlinePinEditorPopup(
            self,
            pin,
            cur_val,
            variables=self._doc.get("variables", []),
            ui_catalog=self._ui_catalog,
            layout_id_hint=str(node.get("values", {}).get("layout_id") or ""),
        )
        _clamp_popup_to_screen(popup, global_pos)
        if popup.exec() == QDialog.DialogCode.Accepted and popup.accepted_edit:
            self._update_pin_value(node_id, pin.name, popup.result_value, rebuild_scene=True)
            self._rebuild_inspector()

    def delete_selected(self) -> None:
        # 防止在右侧属性文本框中按 Del 误删画布节点
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox)):
            return
        sel_nodes = {nid for nid, it in self._node_items.items() if it.isSelected()}
        sel_edges = {eid for eid, it in self._edge_items.items() if it.isSelected()}
        sel_comments = {cid for cid, it in self._comment_items.items() if it.isSelected()}
        if not sel_nodes and not sel_edges and not sel_comments:
            return
        self._push_undo()
        self._doc["nodes"] = [n for n in self._doc["nodes"] if n["id"] not in sel_nodes]
        self._doc["edges"] = [
            e for e in self._doc["edges"]
            if e["id"] not in sel_edges and e["from_node"] not in sel_nodes and e["to_node"] not in sel_nodes
        ]
        self._breakpoints -= sel_nodes
        self._sim_nodes -= sel_nodes
        if self._sim_current_node in sel_nodes:
            self._sim_current_node = None
        if sel_comments:
            self._doc["comments"] = [c for c in self._doc.get("comments", []) if c["id"] not in sel_comments]
        self._set_dirty(True)
        self._rebuild_scene()
        self._schedule_compile()

    # ── UE5 专属交互：注释框 / 中继点 / 切线刀 / 对齐 / 小地图 / 查找 / 模拟运行 ──

    def _on_comment_changed(self, cid: str, x: float, y: float, w: float, h: float) -> None:
        if self._rebuilding:
            return
        for c in self._doc.get("comments", []):
            if c["id"] == cid:
                c["x"] = round(float(x), 1)
                c["y"] = round(float(y), 1)
                c["w"] = round(float(w), 1)
                c["h"] = round(float(h), 1)
                break
        self._set_dirty(True)
        if hasattr(self, "minimap"):
            self.minimap.update()

    def create_comment_from_selection(self) -> None:
        """UE5 `C` 键：为选中的节点一键创建包裹注释分组框；无选中则在视口中央创建。"""
        sel_items = [it for it in self._node_items.values() if it.isSelected()]
        self._push_undo()
        if sel_items:
            min_x = min(it.pos().x() for it in sel_items) - 28.0
            min_y = min(it.pos().y() for it in sel_items) - 48.0
            max_x = max(it.pos().x() + it._width for it in sel_items) + 28.0
            max_y = max(it.pos().y() + it._height for it in sel_items) + 28.0
            w, h = max(240.0, max_x - min_x), max(140.0, max_y - min_y)
        else:
            center = self.graph_view.mapToScene(self.graph_view.viewport().rect().center())
            min_x, min_y, w, h = center.x() - 210.0, center.y() - 130.0, 420.0, 260.0
        idx = len(self._doc.get("comments", []))
        _, col = COMMENT_COLOR_PRESETS[idx % len(COMMENT_COLOR_PRESETS)]
        comment = make_comment_instance(f"逻辑分组 {idx + 1}", min_x, min_y, w, h, color=col)
        self._doc.setdefault("comments", []).append(comment)
        self._set_dirty(True)
        self._rebuild_scene()
        c_it = self._comment_items.get(comment["id"])
        if c_it is not None:
            self.scene.clearSelection()
            c_it.setSelected(True)
        self._set_status("已创建 UE5 注释分组框（双击可重命名，拖动可带动框内节点）")

    def _edit_comment_title(self, comment_id: str) -> None:
        target = next((c for c in self._doc.get("comments", []) if c["id"] == comment_id), None)
        if target is None:
            return
        text, ok = QInputDialog.getText(self, "重命名注释框", "注释分组标题：", text=str(target.get("title") or ""))
        if not ok or not text.strip():
            return
        self._push_undo()
        target["title"] = text.strip()
        self._set_dirty(True)
        self._rebuild_scene()

    def _set_comment_color(self, comment_id: str, hex_color: str) -> None:
        target = next((c for c in self._doc.get("comments", []) if c["id"] == comment_id), None)
        if target is None:
            return
        self._push_undo()
        target["color"] = hex_color
        self._set_dirty(True)
        self._rebuild_scene()

    def _split_edge_with_reroute(self, edge_id: str, scene_x: float, scene_y: float) -> None:
        """UE5 双击连线：在点击处插入紧凑型中继点 Reroute Knot（单步可撤销）。"""
        edge = next((e for e in self._doc.get("edges", []) if e["id"] == edge_id), None)
        if edge is None:
            return
        e_item = self._edge_items.get(edge_id)
        is_exec = (e_item.pin_type == "exec") if e_item is not None else False
        rr_type = "reroute_exec" if is_exec else "reroute_data"

        self._push_undo()
        rr_node = make_node_instance(
            rr_type,
            round((scene_x - 15.0) / 12.0) * 12.0,
            round((scene_y - 12.0) / 12.0) * 12.0,
        )
        self._doc["nodes"].append(rr_node)
        self._doc["edges"] = [e for e in self._doc["edges"] if e["id"] != edge_id]
        self._doc["edges"].append(make_edge_instance(edge["from_node"], edge["from_pin"], rr_node["id"], "in"))
        self._doc["edges"].append(make_edge_instance(rr_node["id"], "out", edge["to_node"], edge["to_pin"]))
        self._set_dirty(True)
        self._rebuild_scene(select_node_id=rr_node["id"])
        self._schedule_compile()
        self._set_status("已插入 UE5 中继点 Reroute（编译零开销透传）")

    def _slice_edges(self, edge_ids: List[str]) -> None:
        """UE5 Alt + 拖拽切线刀：一次性剪断所有划过的连线。"""
        kill_set = set(edge_ids)
        if not kill_set:
            return
        self._push_undo()
        before = len(self._doc["edges"])
        self._doc["edges"] = [e for e in self._doc["edges"] if e["id"] not in kill_set]
        cut = before - len(self._doc["edges"])
        if cut <= 0:
            self._undo_stack.pop()
            return
        self._set_dirty(True)
        self._rebuild_scene()
        self._schedule_compile()
        self._set_status(f"✂ 切线刀已剪断 {cut} 条连线")

    def align_selected_nodes(self) -> None:
        """UE5 `Q` 键：对齐拉直选中的多个节点（水平排列拉齐顶部 Y，垂直排列拉齐左 X）。"""
        sel_ids = [nid for nid, it in self._node_items.items() if it.isSelected()]
        if len(sel_ids) < 2:
            return
        sel_nodes = [n for n in self._doc["nodes"] if n["id"] in sel_ids]
        xs = [float(n["x"]) for n in sel_nodes]
        ys = [float(n["y"]) for n in sel_nodes]
        self._push_undo()
        if (max(xs) - min(xs)) >= (max(ys) - min(ys)):
            target_y = round(min(ys) / 12.0) * 12.0
            for n in sel_nodes:
                n["y"] = target_y
        else:
            target_x = round(min(xs) / 12.0) * 12.0
            for n in sel_nodes:
                n["x"] = target_x
        self._set_dirty(True)
        self._rebuild_scene()
        for nid in sel_ids:
            it = self._node_items.get(nid)
            if it is not None:
                it.setSelected(True)
        self._set_status(f"📐 已对齐 {len(sel_nodes)} 个节点")

    def _toggle_minimap(self, checked: bool) -> None:
        self.minimap.setVisible(checked)
        if checked:
            self._on_viewport_changed()

    def _on_viewport_changed(self) -> None:
        if not hasattr(self, "minimap"):
            return
        vp = self.graph_view.viewport()
        mx = max(8, vp.width() - self.minimap.width() - 12)
        my = max(8, vp.height() - self.minimap.height() - 12)
        self.minimap.move(mx, my)
        self.minimap.update()

    def _open_find_bar(self) -> None:
        self.find_bar.setVisible(True)
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def _on_find_text_changed(self, text: str) -> None:
        kw = text.strip().lower()
        self._find_matches = []
        self._find_idx = -1
        if kw:
            for n in self._doc.get("nodes", []):
                nd = self._resolve_node_def(n["type"])
                hay = " ".join([
                    str(n.get("title") or ""),
                    str(n.get("comment") or ""),
                    nd.title if nd else "",
                    str(n["type"]),
                    " ".join(str(v) for v in n.get("values", {}).values()),
                ]).lower()
                if kw in hay:
                    self._find_matches.append(n["id"])
        total = len(self._find_matches)
        if total > 0:
            self._find_idx = 0
            self._focus_node_id(self._find_matches[0])
            self.lbl_find_count.setText(f"1 / {total}")
        else:
            self.lbl_find_count.setText("0 / 0")

    def _find_next_match(self) -> None:
        if not self._find_matches:
            return
        self._find_idx = (self._find_idx + 1) % len(self._find_matches)
        self._focus_node_id(self._find_matches[self._find_idx])
        self.lbl_find_count.setText(f"{self._find_idx + 1} / {len(self._find_matches)}")

    def _focus_node_id(self, node_id: str) -> None:
        it = self._node_items.get(node_id)
        if it is None:
            return
        self.scene.clearSelection()
        it.setSelected(True)
        self.graph_view.centerOn(it)
        self._on_viewport_changed()

    def toggle_breakpoint_on_selected(self) -> None:
        """UE5 `F9` 键：为选中的节点切换红色调试断点。"""
        sel_ids = [nid for nid, it in self._node_items.items() if it.isSelected()]
        if not sel_ids:
            return
        for nid in sel_ids:
            if nid in self._breakpoints:
                self._breakpoints.remove(nid)
            else:
                self._breakpoints.add(nid)
            it = self._node_items.get(nid)
            if it is not None:
                it.has_breakpoint = nid in self._breakpoints
                it.update()
        self._set_status(f"🔴 当前已设 {len(self._breakpoints)} 个蓝图断点")

    def run_simulation(self) -> SimulationResult:
        """UE5 沙盒模拟试运行：支持 F9 断点停靠、时间旅行单步步进与炽橙路径高亮。"""
        cfg = self._get_cfg()
        proj = Path(cfg.project_path) if (cfg is not None and cfg.project_path) else None
        res = simulate_blueprint(self._doc, breakpoints=self._breakpoints, project_root=proj)
        self._last_sim = res
        total_steps = len(res.steps)
        has_steps = res.ok and total_steps > 0
        self.btn_step_prev.setEnabled(has_steps)
        self.btn_step_next.setEnabled(has_steps)
        self.btn_step_all.setEnabled(has_steps)

        if not res.ok:
            self._sim_nodes = set(res.executed_nodes)
            self._sim_edges = set(res.executed_edges)
            self._sim_current_node = None
            self._sim_step_idx = -1
            self._rebuild_scene()
            self.lbl_step_pos.setText("Step -/-")
            self.lbl_sim_banner.setText("❌ 模拟运行发生异常，请查看下方堆栈")
            self.lbl_sim_banner.setStyleSheet(
                "padding: 6px 8px; border-radius: 6px; background: rgba(239, 68, 68, 0.20); color: #F87171; font-weight: 600;"
            )
            self.sim_output.setPlainText("\n".join(res.logs + [res.error]))
            self.right_tabs.setCurrentIndex(2)
            self._set_status("❌ 试运行出错")
            return res

        if res.first_breakpoint_step is not None and has_steps:
            self._sim_step_idx = res.first_breakpoint_step
            self._apply_sim_step()
            self.right_tabs.setCurrentIndex(2)
            self._set_status(f"🔴 命中断点！暂停于 Step {self._sim_step_idx + 1}/{total_steps}")
        else:
            self.show_full_simulation()
            self.right_tabs.setCurrentIndex(2)
        return res

    def step_simulation(self, delta: int) -> None:
        if self._last_sim is None or not self._last_sim.steps:
            return
        total = len(self._last_sim.steps)
        if self._sim_step_idx < 0:
            self._sim_step_idx = 0 if delta > 0 else total - 1
        else:
            self._sim_step_idx = max(0, min(total - 1, self._sim_step_idx + delta))
        self._apply_sim_step()

    def _apply_sim_step(self) -> None:
        if self._last_sim is None or not self._last_sim.steps:
            return
        total = len(self._last_sim.steps)
        idx = max(0, min(total - 1, self._sim_step_idx))
        self._sim_step_idx = idx
        step = self._last_sim.steps[idx]
        self._sim_nodes = set(step.visited_nodes)
        self._sim_edges = set(step.visited_edges)
        self._sim_current_node = step.node_id
        self._rebuild_scene()

        it = self._node_items.get(step.node_id)
        if it is not None:
            self.graph_view.centerOn(it)
            self._on_viewport_changed()

        nd = self._resolve_node_def(self.nodes_by_id().get(step.node_id, {}).get("type", ""))
        title = nd.title if nd else step.node_id
        bp_tag = " 🔴[断点]" if step.node_id in self._breakpoints else ""
        self.lbl_step_pos.setText(f"Step {idx + 1}/{total}")
        self.lbl_sim_banner.setText(f"⏸ 单步调试 Step {idx + 1}/{total}{bp_tag}：当前节点「{title}」")
        self.lbl_sim_banner.setStyleSheet(
            "padding: 6px 8px; border-radius: 6px; background: rgba(250, 204, 21, 0.20); color: #FDE047; font-weight: 600;"
        )
        lines = list(self._last_sim.logs[: step.log_count]) or ["（当前步骤前暂无动作输出）"]
        if step.vars_snapshot:
            lines.append("")
            lines.append(f"--- Step {idx + 1} 变量快照 (_vars) ---")
            for k, v in step.vars_snapshot.items():
                lines.append(f"  {k} = {v!r}")
        self.sim_output.setPlainText("\n".join(lines))

    def show_full_simulation(self) -> None:
        if self._last_sim is None:
            return
        res = self._last_sim
        self._sim_step_idx = len(res.steps) - 1 if res.steps else -1
        self._sim_nodes = set(res.executed_nodes)
        self._sim_edges = set(res.executed_edges)
        self._sim_current_node = None
        self._rebuild_scene()
        self.lbl_step_pos.setText(f"Step {len(res.steps)}/{len(res.steps)}" if res.steps else "Step 0/0")
        self.lbl_sim_banner.setText(
            f"🔥 试运行完成：命中 {len(res.executed_nodes)} 个节点、{len(res.executed_edges)} 条连线（已在画布炽橙高亮）"
        )
        self.lbl_sim_banner.setStyleSheet(
            "padding: 6px 8px; border-radius: 6px; background: rgba(249, 115, 22, 0.20); color: #FDBA74; font-weight: 600;"
        )
        lines: List[str] = list(res.logs or ["（无动作输出）"])
        if res.final_vars:
            lines.append("")
            lines.append("--- 最终蓝图变量快照 (_vars) ---")
            for k, v in res.final_vars.items():
                lines.append(f"  {k} = {v!r}")
        self.sim_output.setPlainText("\n".join(lines))
        self._set_status(f"🔥 试运行完成（{len(res.executed_nodes)} 节点高亮）")

    def nodes_by_id(self) -> Dict[str, Dict[str, Any]]:
        return {n["id"]: n for n in self._doc.get("nodes", [])}

    def clear_simulation_highlight(self) -> None:
        self._sim_nodes.clear()
        self._sim_edges.clear()
        self._sim_current_node = None
        self._last_sim = None
        self._sim_step_idx = -1
        self.btn_step_prev.setEnabled(False)
        self.btn_step_next.setEnabled(False)
        self.btn_step_all.setEnabled(False)
        self.lbl_step_pos.setText("Step -/-")
        self._rebuild_scene()
        self.lbl_sim_banner.setText("已清除执行路径高亮，点击「▶ 模拟运行」再次测试")
        self.lbl_sim_banner.setStyleSheet("")
        self._set_status("已清除试运行高亮")

    def _copy_selected(self) -> None:
        sel_nodes = {nid for nid, it in self._node_items.items() if it.isSelected()}
        if not sel_nodes:
            return
        nodes = [copy.deepcopy(n) for n in self._doc["nodes"] if n["id"] in sel_nodes]
        edges = [
            copy.deepcopy(e) for e in self._doc["edges"]
            if e["from_node"] in sel_nodes and e["to_node"] in sel_nodes
        ]
        used_custom = {}
        for n in nodes:
            if n["type"].startswith("custom_"):
                sp = get_custom_node_spec(n["type"]) or (self._doc.get("custom_node_defs") or {}).get(n["type"])
                if sp is not None:
                    used_custom[n["type"]] = sp
        payload = {"nodes": nodes, "edges": edges, "custom_node_defs": used_custom}
        self._clipboard = payload
        # 同步写入系统剪贴板，支持跨蓝图文件 Ctrl+C / Ctrl+V 复制粘贴节点！
        try:
            QApplication.clipboard().setText("WAR3PY_BP_CLIP:" + json.dumps(payload, ensure_ascii=False))
        except Exception:
            pass

    def _paste_clipboard(self, offset: float = 36.0) -> None:
        payload = self._clipboard
        try:
            clip_txt = QApplication.clipboard().text() or ""
            if clip_txt.startswith("WAR3PY_BP_CLIP:"):
                parsed = json.loads(clip_txt[len("WAR3PY_BP_CLIP:") :])
                if isinstance(parsed, dict) and parsed.get("nodes"):
                    payload = parsed
        except Exception:
            pass
        if not payload or not payload.get("nodes"):
            return
        self._push_undo()
        for ctype, cspec in (payload.get("custom_node_defs") or {}).items():
            self._doc.setdefault("custom_node_defs", {})[ctype] = copy.deepcopy(cspec)
        id_map: Dict[str, str] = {}
        new_nodes: List[Dict[str, Any]] = []
        for n in payload["nodes"]:
            nn = copy.deepcopy(n)
            old_id = nn["id"]
            nn["id"] = new_uid("n")
            nn["x"] = round(float(nn["x"]) + offset, 1)
            nn["y"] = round(float(nn["y"]) + offset, 1)
            id_map[old_id] = nn["id"]
            new_nodes.append(nn)
        self._doc["nodes"].extend(new_nodes)
        for e in payload.get("edges", []):
            if e["from_node"] in id_map and e["to_node"] in id_map:
                self._doc["edges"].append(
                    make_edge_instance(id_map[e["from_node"]], e["from_pin"], id_map[e["to_node"]], e["to_pin"])
                )
        self._set_dirty(True)
        self._rebuild_scene()
        for nn in new_nodes:
            it = self._node_items.get(nn["id"])
            if it is not None:
                it.setSelected(True)
        self._schedule_compile()

    def duplicate_selected(self) -> None:
        self._copy_selected()
        self._paste_clipboard(offset=48.0)

    def auto_layout(self) -> None:
        """按连通子图（独立事件链）分带 + 执行/数据依赖拓扑层级一键自动整理节点坐标。"""
        nodes = self._doc.get("nodes", [])
        if not nodes:
            return
        self._push_undo()
        edges = self._doc.get("edges", [])
        node_map = {n["id"]: n for n in nodes}
        adj_next: Dict[str, List[str]] = {n["id"]: [] for n in nodes}
        undir: Dict[str, Set[str]] = {n["id"]: set() for n in nodes}
        in_deg: Dict[str, int] = {n["id"]: 0 for n in nodes}
        for e in edges:
            fn, tn = e["from_node"], e["to_node"]
            if fn in adj_next and tn in in_deg:
                adj_next[fn].append(tn)
                in_deg[tn] += 1
                undir[fn].add(tn)
                undir[tn].add(fn)

        # 1. 按弱连通分量拆分为独立事件带，彻底避免多事件蓝图垂直交错缠线
        visited: Set[str] = set()
        components: List[List[Dict[str, Any]]] = []
        for n in sorted(nodes, key=lambda x: (float(x.get("y", 0.0)), float(x.get("x", 0.0)))):
            nid = n["id"]
            if nid in visited:
                continue
            comp_ids: List[str] = []
            bfs: deque[str] = deque([nid])
            visited.add(nid)
            while bfs:
                u = bfs.popleft()
                comp_ids.append(u)
                for w in undir.get(u, ()):
                    if w not in visited:
                        visited.add(w)
                        bfs.append(w)
            components.append([node_map[cid] for cid in comp_ids])

        # 含事件入口的连通分量按原 Y 排序靠前，纯孤立节点分量放底部
        def _comp_sort_key(comp: List[Dict[str, Any]]) -> Tuple[int, float]:
            has_ev = any((nd := self._resolve_node_def(x["type"])) is not None and nd.is_event for x in comp)
            min_y = min(float(x.get("y", 0.0)) for x in comp)
            return (0 if has_ev else 1, min_y)

        components.sort(key=_comp_sort_key)

        band_y = 60.0
        for comp in components:
            comp_set = {x["id"] for x in comp}
            col: Dict[str, int] = {}
            q: deque[str] = deque()
            for n in comp:
                nd = self._resolve_node_def(n["type"])
                if in_deg[n["id"]] == 0 or (nd is not None and nd.is_event):
                    col[n["id"]] = 0
                    q.append(n["id"])
            if not q:
                col[comp[0]["id"]] = 0
                q.append(comp[0]["id"])
            while q:
                u = q.popleft()
                for v in adj_next.get(u, []):
                    if v not in comp_set:
                        continue
                    cand = col[u] + 1
                    if cand > col.get(v, -1) and cand < 30:
                        col[v] = cand
                        q.append(v)
            for n in comp:
                col.setdefault(n["id"], 0)

            by_col: Dict[int, List[Dict[str, Any]]] = {}
            for n in comp:
                by_col.setdefault(col[n["id"]], []).append(n)

            band_bottom = band_y
            for c_idx in sorted(by_col.keys()):
                group = by_col[c_idx]
                group.sort(
                    key=lambda n: (
                        0 if ((nd := self._resolve_node_def(n["type"])) and nd.is_event) else (2 if (nd and nd.pure) else 1),
                        float(n.get("y", 0.0)),
                    )
                )
                y_cursor = band_y
                for n in group:
                    n["x"] = round(60.0 + c_idx * 320.0, 1)
                    n["y"] = round(y_cursor, 1)
                    nd = self._resolve_node_def(n["type"])
                    rows = max(len(nd.inputs), len(nd.outputs), 1) if nd else 1
                    y_cursor += NODE_HEADER_H + rows * NODE_PIN_ROW_H + 56.0
                if y_cursor > band_bottom:
                    band_bottom = y_cursor
            band_y = band_bottom + 72.0

        self._set_dirty(True)
        self._rebuild_scene()
        self.graph_view.frame_all()

    # ── 右侧属性检查器 ───────────────────────────────────────────────────────

    def _on_selection_changed(self) -> None:
        if not self._rebuilding:
            self._rebuild_inspector()
            self._sync_code_preview_highlight()
            self._sync_connected_wire_focus()

    def _sync_connected_wire_focus(self) -> None:
        """选中节点时高亮与其直接相连的所有贝塞尔连线，便于复杂蓝图溯源。"""
        sel_nodes = {nid for nid, it in self._node_items.items() if it.isSelected()}
        for e_item in self._edge_items.values():
            linked = bool(sel_nodes) and (e_item.from_node in sel_nodes or e_item.to_node in sel_nodes)
            if e_item.is_focus_linked != linked:
                e_item.is_focus_linked = linked
                e_item.update()

    def _sync_code_preview_highlight(self) -> None:
        """基于 Compiler v2 的 node_line_map，点击画布节点自动高亮并滚动定位对应的 Python 代码行。"""
        if self._last_compile is None or not self._last_compile.node_line_map:
            self.code_preview.setExtraSelections([])
            return
        sel_nodes = [nid for nid, it in self._node_items.items() if it.isSelected()]
        if len(sel_nodes) != 1:
            self.code_preview.setExtraSelections([])
            return
        span = self._last_compile.node_line_map.get(sel_nodes[0])
        if span is None:
            self.code_preview.setExtraSelections([])
            return
        start_ln, end_ln = span
        doc = self.code_preview.document()
        sels: List[QTextEdit.ExtraSelection] = []
        bg = QColor(59, 130, 246, 56)
        for ln in range(max(1, start_ln), min(doc.blockCount(), end_ln) + 1):
            blk = doc.findBlockByNumber(ln - 1)
            if not blk.isValid():
                continue
            es = QTextEdit.ExtraSelection()
            es.format.setBackground(bg)
            es.format.setProperty(es.format.Property.FullWidthSelection, True)
            cur = self.code_preview.textCursor()
            cur.setPosition(blk.position())
            es.cursor = cur
            sels.append(es)
        self.code_preview.setExtraSelections(sels)
        # 仅在从画布触发选中时才自动滚动代码预览；若由代码区点击反向触发，则保留用户当前光标位置
        if not self._syncing_code_cursor:
            first_blk = doc.findBlockByNumber(max(0, start_ln - 1))
            if first_blk.isValid():
                self._syncing_code_cursor = True
                try:
                    cur = self.code_preview.textCursor()
                    cur.setPosition(first_blk.position())
                    self.code_preview.setTextCursor(cur)
                    self.code_preview.centerCursor()
                finally:
                    self._syncing_code_cursor = False

    def _on_code_preview_cursor_changed(self, *, force: bool = False) -> None:
        """双向 Source Map：点击右侧 Python 预览中的任意代码行，自动居中选中画布上的对应节点！"""
        if self._rebuilding or self._syncing_code_cursor:
            return
        if not force and not self.code_preview.hasFocus():
            return
        if self._last_compile is None or not self._last_compile.node_line_map:
            return
        ln = self.code_preview.textCursor().blockNumber() + 1
        best_nid: Optional[str] = None
        best_span = 10**9
        for nid, (s_ln, e_ln) in self._last_compile.node_line_map.items():
            if s_ln <= ln <= e_ln and (e_ln - s_ln) < best_span:
                best_span = e_ln - s_ln
                best_nid = nid
        if best_nid and best_nid in self._node_items:
            it = self._node_items[best_nid]
            if not it.isSelected() or len(self.scene.selectedItems()) != 1:
                self._syncing_code_cursor = True
                try:
                    self._focus_node_id(best_nid)
                finally:
                    self._syncing_code_cursor = False

    def _clear_inspector(self) -> None:
        while self.inspector_layout.count() > 0:
            item = self.inspector_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_inspector(self) -> None:
        self._clear_inspector()
        sel_nodes = [nid for nid, it in self._node_items.items() if it.isSelected()]
        if len(sel_nodes) != 1:
            msg = (
                f"已选中 {len(sel_nodes)} 个节点\n可按 C 建注释框 · Q 对齐拉直 · Ctrl+D 克隆 · Del 删除。"
                if len(sel_nodes) > 1
                else "点击画布中的任意节点\n在此编辑参数、注释或联动魔兽物编 / 地图区域。\n\nUE5 快捷操作：\n• Tab / 右键空白处：搜索创建节点\n• 拖线到空白处松开：自动筛选兼容节点并连线\n• 双击连线：插入中继转折点 (Reroute)\n• Alt + 拖拽：红色切线刀批量剪断连线\n• Alt + 点击引脚：瞬间断开连线\n• C：包裹注释框 · Q：对齐节点 · F：适应视图\n• Ctrl+F：蓝图内搜索定位 · ▶ 模拟运行：免开魔兽高亮路径"
            )
            lbl = QLabel(msg)
            lbl.setObjectName("Muted")
            lbl.setWordWrap(True)
            self.inspector_layout.addWidget(lbl)
            self.inspector_layout.addStretch(1)
            return

        nid = sel_nodes[0]
        node = next((n for n in self._doc["nodes"] if n["id"] == nid), None)
        if node is None:
            return
        nd = self._resolve_node_def(node["type"])
        if nd is None:
            return

        head = QLabel(f"{nd.title}")
        head.setStyleSheet("font-size: 13px; font-weight: 700;")
        head.setWordWrap(True)
        self.inspector_layout.addWidget(head)

        desc = QLabel(nd.description)
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 11px;")
        self.inspector_layout.addWidget(desc)

        if node["type"].startswith("custom_"):
            btn_edit_def = QPushButton("✏ 编辑此自定义节点定义")
            btn_edit_def.clicked.connect(lambda _=False, nt=node["type"]: self._edit_custom_node_by_type(nt))
            self.inspector_layout.addWidget(btn_edit_def)

        base_form = QFormLayout()
        base_form.setSpacing(6)
        title_edit = QLineEdit(str(node.get("title") or ""))
        title_edit.setPlaceholderText(nd.title)
        title_edit.editingFinished.connect(lambda: self._update_node_meta(nid, "title", title_edit.text().strip()))
        base_form.addRow("显示标题", title_edit)

        comment_edit = QLineEdit(str(node.get("comment") or ""))
        comment_edit.setPlaceholderText("可选：生成为 Python 注释")
        comment_edit.editingFinished.connect(lambda: self._update_node_meta(nid, "comment", comment_edit.text().strip()))
        base_form.addRow("代码注释", comment_edit)

        base_box = QWidget()
        base_box.setLayout(base_form)
        self.inspector_layout.addWidget(base_box)

        data_inputs = [p for p in nd.inputs if p.pin_type != "exec"]
        if data_inputs:
            sec = QLabel("输入引脚参数")
            sec.setStyleSheet("font-size: 12px; font-weight: 700; margin-top: 6px;")
            self.inspector_layout.addWidget(sec)

            in_edges = {
                e["to_pin"]: (e["from_node"], e["from_pin"])
                for e in self._doc["edges"]
                if e["to_node"] == nid
            }

            for pin in data_inputs:
                row_frame = QFrame()
                row_l = QVBoxLayout(row_frame)
                row_l.setContentsMargins(2, 2, 2, 4)
                row_l.setSpacing(3)

                lbl_pin = QLabel(f"● {pin.label}  ({pin_type_label(pin.pin_type)})")
                lbl_pin.setStyleSheet(f"color: {pin_color(pin.pin_type)}; font-size: 11px; font-weight: 600;")
                row_l.addWidget(lbl_pin)

                if pin.name in in_edges:
                    src_nid, src_pin = in_edges[pin.name]
                    src_node = next((n for n in self._doc["nodes"] if n["id"] == src_nid), None)
                    src_nd = self._resolve_node_def(src_node["type"]) if src_node else None
                    src_title = (src_node.get("title") or (src_nd.title if src_nd else src_node["type"])) if src_node else src_nid
                    conn_row = QHBoxLayout()
                    lbl_conn = QLabel(f"🔗 来自 {src_title}.{src_pin}")
                    lbl_conn.setObjectName("Muted")
                    lbl_conn.setWordWrap(True)
                    btn_cut = QPushButton("断开")
                    btn_cut.setFixedWidth(52)
                    btn_cut.clicked.connect(lambda _=False, pn=pin.name: self._disconnect_pin(nid, pn, True))
                    conn_row.addWidget(lbl_conn, 1)
                    conn_row.addWidget(btn_cut)
                    row_l.addLayout(conn_row)
                else:
                    editor = self._build_pin_editor(nid, node, pin)
                    if editor is not None:
                        row_l.addWidget(editor)
                self.inspector_layout.addWidget(row_frame)

        self.inspector_layout.addStretch(1)

    def _build_pin_editor(self, nid: str, node: Dict[str, Any], pin: PinDef) -> Optional[QWidget]:
        val = node.get("values", {}).get(pin.name, pin.default)

        if pin.pin_type in ("unit", "player", "point"):
            lbl = QLabel("（请从上游节点连线传入）")
            lbl.setObjectName("Muted")
            lbl.setStyleSheet("font-size: 11px;")
            return lbl

        if pin.picker.startswith("war3_enum:"):
            etype = pin.picker.split(":", 1)[1]
            opts = get_war3_enum_choices(etype)
            cb = QComboBox()
            cb.setEditable(True)
            cb.setMaxVisibleItems(18)
            cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            cur_clean = strip_war3_enum_const(val)
            sel_idx = -1
            for idx, (cname, disp) in enumerate(opts):
                cb.addItem(disp, cname)
                if cname == cur_clean:
                    sel_idx = idx
            if sel_idx >= 0:
                cb.setCurrentIndex(sel_idx)
            elif cur_clean:
                cb.setCurrentText(cur_clean)
            if cb.lineEdit() is not None:
                cb.lineEdit().setPlaceholderText("输入关键词筛选魔兽原生枚举常量...")
            cb.currentTextChanged.connect(
                lambda txt, pn=pin.name: self._update_pin_value(nid, pn, strip_war3_enum_const(txt))
            )
            return cb

        if pin.choices:
            cb = QComboBox()
            for ch in pin.choices:
                cb.addItem(ch, ch)
            idx = cb.findData(str(val))
            if idx >= 0:
                cb.setCurrentIndex(idx)
            cb.currentIndexChanged.connect(lambda _=0, c=cb, pn=pin.name: self._update_pin_value(nid, pn, c.currentText()))
            return cb

        if pin.picker == "variable":
            cb = QComboBox()
            cb.setEditable(True)
            for v in self._doc.get("variables", []):
                cb.addItem(v["name"])
            cb.setCurrentText(str(val or ""))
            cb.currentTextChanged.connect(lambda txt, pn=pin.name: self._update_pin_value(nid, pn, txt.strip()))
            return cb

        if pin.picker == "ui_layout":
            box = QWidget()
            hl = QHBoxLayout(box)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(4)
            cb = QComboBox()
            cb.setEditable(True)
            cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            cur_s = str(val or "").strip()
            sel_idx = -1
            for lid, lname in self._ui_catalog.layouts:
                cb.addItem(f"{lid} · {lname}" if lname != lid else lid, lid)
                if lid == cur_s:
                    sel_idx = cb.count() - 1
            if sel_idx >= 0:
                cb.setCurrentIndex(sel_idx)
            elif cur_s:
                cb.setCurrentText(cur_s)
            if cb.lineEdit() is not None:
                cb.lineEdit().setPlaceholderText("选择或输入 .ui.json 布局 ID")

            def _on_lid_change(txt: str, c=cb, pn=pin.name) -> None:
                clean = str(c.currentData()).strip() if (c.currentIndex() >= 0 and c.itemText(c.currentIndex()) == txt and c.currentData()) else txt.split(" · ", 1)[0].strip()
                self._update_pin_value(nid, pn, clean)

            cb.currentTextChanged.connect(_on_lid_change)
            hl.addWidget(cb, 1)
            if self._on_jump_to_ui_layout is not None:
                btn_go = QPushButton("🎨")
                btn_go.setFixedWidth(30)
                btn_go.setToolTip("在「🎨 UI 设计器」中打开此布局进行可视化编辑")
                btn_go.clicked.connect(
                    lambda _=False, c=cb: self._on_jump_to_ui_layout(
                        str(c.currentData()).strip()
                        if (c.currentIndex() >= 0 and c.itemText(c.currentIndex()) == c.currentText() and c.currentData())
                        else c.currentText().split(" · ", 1)[0].strip()
                    )
                )
                hl.addWidget(btn_go)
            return box

        if pin.picker in ("ui_action", "ui_sync_action", "ui_data_key"):
            cb = QComboBox()
            cb.setEditable(True)
            cb.setMaxVisibleItems(16)
            cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            cur_s = str(val or "").strip()
            sel_idx = -1
            if pin.picker in ("ui_action", "ui_sync_action"):
                want_sync = pin.picker == "ui_sync_action"
                ordered = sorted(
                    self._ui_catalog.actions,
                    key=lambda x: (0 if (x[1] == "sync") == want_sync else 1, x[0]),
                )
                for act, mode, lid, wlbl in ordered:
                    tag = "联机sync" if mode == "sync" else "本地"
                    cb.addItem(f"{act}  [{tag} · {lid}/{wlbl}]", act)
                    if act == cur_s:
                        sel_idx = cb.count() - 1
            else:
                hint = str(node.get("values", {}).get("layout_id") or "").strip()
                ordered_k = sorted(self._ui_catalog.data_keys, key=lambda x: (0 if (hint and x[1] == hint) else 1, x[0]))
                seen_k: Set[str] = set()
                for dk, lid, khint in ordered_k:
                    if dk in seen_k:
                        continue
                    seen_k.add(dk)
                    cb.addItem(f"{dk}  [{lid} · {khint}]", dk)
                    if dk == cur_s:
                        sel_idx = cb.count() - 1
            if sel_idx >= 0:
                cb.setCurrentIndex(sel_idx)
            elif cur_s:
                cb.setCurrentText(cur_s)

            def _on_ui_pick(txt: str, c=cb, pn=pin.name) -> None:
                clean = str(c.currentData()).strip() if (c.currentIndex() >= 0 and c.itemText(c.currentIndex()) == txt and c.currentData()) else txt.split("  [", 1)[0].strip()
                self._update_pin_value(nid, pn, clean)

            cb.currentTextChanged.connect(_on_ui_pick)
            return cb

        if pin.picker == "multiline":
            ed = QPlainTextEdit(str(val or ""))
            ed.setFont(QFont("Consolas", 9))
            ed.setMinimumHeight(90)
            ed.setMaximumHeight(160)
            ed.textChanged.connect(lambda e=ed, pn=pin.name: self._update_pin_value(nid, pn, e.toPlainText(), rebuild_scene=False))
            return ed

        if pin.picker == "region":
            box = QWidget()
            hl = QHBoxLayout(box)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(4)
            ed = QLineEdit(str(val or ""))
            ed.editingFinished.connect(lambda e=ed, pn=pin.name: self._update_pin_value(nid, pn, e.text().strip()))
            btn = QPushButton("📍 选区域")
            btn.setFixedWidth(74)
            btn.clicked.connect(lambda _=False: self._pick_map_region(nid))
            hl.addWidget(ed, 1)
            hl.addWidget(btn)
            return box

        if pin.picker in ("unit_id", "ability_id", "item_id", "buff_id", "upgrade_id", "destructable_id", "doodad_id"):
            box = QWidget()
            hl = QHBoxLayout(box)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(4)
            ed = QLineEdit(str(val or ""))
            ed.editingFinished.connect(lambda e=ed, pn=pin.name: self._update_pin_value(nid, pn, e.text().strip()))
            btn = QPushButton("🔍 物编")
            btn.setFixedWidth(64)
            obj_cat = pin.picker.replace("_id", "")
            btn.clicked.connect(lambda _=False, e=ed, pn=pin.name, oc=obj_cat: self._pick_object_id(nid, pn, oc, e))
            hl.addWidget(ed, 1)
            hl.addWidget(btn)
            if self._on_jump_to_object is not None:
                btn_go = QPushButton("🧩")
                btn_go.setFixedWidth(30)
                btn_go.setToolTip("在「🧩 物编编辑器」中跳转查看/编辑此四字码物编")
                btn_go.clicked.connect(lambda _=False, e=ed, oc=obj_cat: self._on_jump_to_object(oc, e.text().strip()))
                hl.addWidget(btn_go)
            return box

        if pin.picker in ("model", "sound", "image"):
            box = QWidget()
            hl = QHBoxLayout(box)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(4)
            ed = QLineEdit(str(val or ""))
            ed.editingFinished.connect(lambda e=ed, pn=pin.name: self._update_pin_value(nid, pn, e.text().strip()))
            btn_lbl = {"model": "✨ 模型", "sound": "🔊 音效", "image": "🖼 贴图"}[pin.picker]
            btn = QPushButton(btn_lbl)
            btn.setFixedWidth(68)
            btn.setToolTip("打开资源浏览器（支持项目 assets/、地图 resource/、魔兽原版库与外部导入）")
            btn.clicked.connect(lambda _=False, e=ed, pn=pin.name, k=pin.picker: self._pick_asset_path(nid, pn, k, e))
            hl.addWidget(ed, 1)
            hl.addWidget(btn)
            return box

        if pin.picker == "data_table":
            cb = QComboBox()
            cb.setEditable(True)
            for tname in self._data_tables:
                cb.addItem(tname)
            cb.setCurrentText(str(val or ""))
            if cb.lineEdit() is not None:
                cb.lineEdit().setPlaceholderText("选择或输入 tables/ 配表名...")
            cb.currentTextChanged.connect(lambda txt, pn=pin.name: self._update_pin_value(nid, pn, txt.strip()))
            return cb

        if pin.pin_type == "bool":
            chk = QCheckBox("启用 (True)")
            chk.setChecked(bool(val))
            chk.stateChanged.connect(lambda st, pn=pin.name: self._update_pin_value(nid, pn, st == Qt.CheckState.Checked.value))
            return chk

        if pin.pin_type == "int":
            sp = QSpinBox()
            sp.setRange(-99999999, 99999999)
            try:
                sp.setValue(int(float(val if val is not None else 0)))
            except (TypeError, ValueError):
                sp.setValue(0)
            sp.valueChanged.connect(lambda v, pn=pin.name: self._update_pin_value(nid, pn, int(v)))
            return sp

        if pin.pin_type == "float":
            dsp = QDoubleSpinBox()
            dsp.setRange(-99999999.0, 99999999.0)
            dsp.setDecimals(2)
            try:
                dsp.setValue(float(val if val is not None else 0.0))
            except (TypeError, ValueError):
                dsp.setValue(0.0)
            dsp.valueChanged.connect(lambda v, pn=pin.name: self._update_pin_value(nid, pn, float(v)))
            return dsp

        ed = QLineEdit("" if val is None else str(val))
        ed.editingFinished.connect(lambda e=ed, pn=pin.name: self._update_pin_value(nid, pn, e.text()))
        return ed

    def _update_node_meta(self, node_id: str, field_name: str, value: str) -> None:
        for n in self._doc["nodes"]:
            if n["id"] == node_id:
                if n.get(field_name) == value:
                    return
                self._push_undo()
                n[field_name] = value
                break
        self._set_dirty(True)
        self._rebuild_scene(select_node_id=node_id)
        self._schedule_compile()

    def _update_pin_value(self, node_id: str, pin_name: str, value: Any, *, rebuild_scene: bool = True) -> None:
        for n in self._doc["nodes"]:
            if n["id"] == node_id:
                vals = n.setdefault("values", {})
                if vals.get(pin_name) == value:
                    return
                self._push_undo(coalesce_key=(node_id, pin_name))
                vals[pin_name] = value
                break
        self._set_dirty(True)
        if rebuild_scene:
            item = self._node_items.get(node_id)
            if item is not None:
                item.update()
        self._schedule_compile()

    def _pick_map_region(self, node_id: str) -> None:
        cfg = self._get_cfg()
        regions: List[MapRegion] = []
        if cfg is not None and cfg.map_lni_dir:
            w3r = Path(cfg.map_lni_dir) / "map" / "war3map.w3r"
            try:
                regions = load_w3r(w3r)
            except Exception:
                regions = []
        if not regions:
            QMessageBox.information(
                self,
                "未找到地图区域",
                "当前地图 Lni 目录中暂无 war3map.w3r 区域记录。\n可在地形编辑器中创建区域后使用，或直接手动填写矩形坐标。",
            )
            return
        dlg = RegionPickerDialog(self, regions)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_region is not None:
            r = dlg.selected_region
            self._push_undo()
            for n in self._doc["nodes"]:
                if n["id"] == node_id:
                    vals = n.setdefault("values", {})
                    vals["region_name"] = r.name
                    vals["min_x"] = round(float(r.left), 1)
                    vals["min_y"] = round(float(r.bottom), 1)
                    vals["max_x"] = round(float(r.right), 1)
                    vals["max_y"] = round(float(r.top), 1)
                    break
            self._set_dirty(True)
            self._rebuild_scene(select_node_id=node_id)
            self._schedule_compile()

    def _pick_object_id(self, node_id: str, pin_name: str, obj_cat: str, target_edit: QLineEdit) -> None:
        entries: List[Tuple[str, str, bool]] = []
        cfg = self._get_cfg()
        seen: Set[str] = set()
        try:
            if cfg is not None and cfg.map_lni_dir and Path(cfg.map_lni_dir).is_dir():
                custom_objs = load_map_objects(Path(cfg.map_lni_dir), obj_cat)
                for e in sorted(custom_objs, key=lambda entry: entry.obj_id):
                    oid = e.obj_id
                    nm = str(e.fields.get("Name") or e.fields.get("Tip") or oid)
                    entries.append((oid, nm, True))
                    seen.add(oid)
        except Exception:
            pass
        try:
            if cfg is not None and cfg.tools_path:
                base_objs = load_base_templates(cfg.tools_path, obj_cat)
                for oid, data in sorted(base_objs.items()):
                    if oid in seen:
                        continue
                    nm = str(data.get("Name") or data.get("Tip") or oid)
                    entries.append((oid, nm, False))
        except Exception:
            pass

        if not entries:
            QMessageBox.information(self, "物编目录为空", "未加载到地图自定义物编或基础模板，请直接输入四字码（如 hfoo）。")
            return

        dlg = ObjectIdPickerDialog(self, obj_cat, entries, target_edit.text().strip())
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_id:
            target_edit.setText(dlg.selected_id)
            self._update_pin_value(node_id, pin_name, dlg.selected_id)

    def _pick_asset_path(self, node_id: str, pin_name: str, kind: str, target_edit: QLineEdit) -> None:
        cfg = self._get_cfg()
        proj = Path(cfg.project_path) if (cfg and cfg.project_path) else None
        lni = Path(cfg.map_lni_dir) if (cfg and cfg.map_lni_dir) else None
        war3_dir = cfg.war3_dir if cfg else None
        entries = scan_project_assets(proj, lni, kind)
        dlg = BlueprintAssetPickerDialog(
            self,
            kind,
            entries,
            target_edit.text().strip(),
            project_root=proj,
            map_lni_dir=lni,
            war3_dir=war3_dir,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_path:
            target_edit.setText(dlg.selected_path)
            self._update_pin_value(node_id, pin_name, dlg.selected_path)

    # ── 实时编译预览 ─────────────────────────────────────────────────────────

    def _schedule_compile(self) -> None:
        self._compile_timer.start()

    def _refresh_code_preview(self) -> None:
        res = compile_blueprint(self._doc)
        cfg = self._get_cfg()
        if cfg is not None and cfg.project_path:
            res_diags = audit_blueprint_resources(
                self._doc,
                project_root=Path(cfg.project_path),
                map_lni_dir=Path(cfg.map_lni_dir) if cfg.map_lni_dir else None,
            )
            if res_diags:
                res.diagnostics.extend(res_diags)
                res.warnings.extend(d.message for d in res_diags)
        self._update_compile_ui(res)

    def _update_compile_ui(self, res: CompileResult) -> None:
        self._last_compile = res
        new_unreachable = set(res.unreachable_nodes)
        if new_unreachable != self._unreachable_ids:
            self._unreachable_ids = new_unreachable
            for nid, item in self._node_items.items():
                flag = nid in new_unreachable
                if item.is_unreachable != flag:
                    item.is_unreachable = flag
                    item.update()

        self.code_preview.setPlainText(res.code)
        self._sync_code_preview_highlight()

        # 刷新可点击编译诊断列表（点击直接居中选中问题节点）
        self.diag_list.clear()
        if res.diagnostics:
            for d in res.diagnostics:
                icon = "❌" if d.level == "error" else ("🚨" if d.level == "desync" else "⚠")
                item = QListWidgetItem(f"{icon} {d.message}")
                item.setData(Qt.ItemDataRole.UserRole, d.node_id or "")
                if d.level == "error":
                    item.setForeground(QColor("#F87171"))
                elif d.level == "desync":
                    item.setForeground(QColor("#FB7185"))
                else:
                    item.setForeground(QColor("#FBBF24"))
                self.diag_list.addItem(item)
            self.diag_list.setVisible(True)
        else:
            self.diag_list.setVisible(False)

        line_cnt = len(res.code.splitlines())
        if res.errors:
            self.lbl_compile_banner.setText("❌ 编译错误：\n" + "\n".join(res.errors))
            self.lbl_compile_banner.setStyleSheet(
                "padding: 6px 8px; border-radius: 6px; background: rgba(239, 68, 68, 0.18); color: #F87171; font-weight: 600;"
            )
        elif res.warnings:
            self.lbl_compile_banner.setText(
                f"⚠ 语法通过（{res.event_count} 个事件 · {line_cnt} 行），提示：\n" + "\n".join(f"• {w}" for w in res.warnings)
            )
            self.lbl_compile_banner.setStyleSheet(
                "padding: 6px 8px; border-radius: 6px; background: rgba(245, 158, 11, 0.18); color: #FBBF24; font-weight: 600;"
            )
        else:
            self.lbl_compile_banner.setText(
                f"✅ 编译与 AST 语法校验通过（{res.event_count} 个事件入口 · {line_cnt} 行独立 Python 代码）"
            )
            self.lbl_compile_banner.setStyleSheet(
                "padding: 6px 8px; border-radius: 6px; background: rgba(16, 185, 129, 0.16); color: #34D399; font-weight: 600;"
            )

    def _on_diagnostic_clicked(self, item: QListWidgetItem) -> None:
        nid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if nid and nid in self._node_items:
            self._focus_node_id(nid)
            self._set_status(f"已定位诊断节点：{nid}")

    def _copy_generated_code(self) -> None:
        QApplication.clipboard().setText(self.code_preview.toPlainText())
        self._set_status("已复制生成的 Python 代码到剪贴板")


