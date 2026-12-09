"""Qt6 代码结构管理器页面（分层模块树 + AST 符号大纲 + 源码预览 + 代码↔物编/地形双向引用检查）。"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..code_structure import (
    LAYER_ORDER,
    CodeRefItem,
    FileStructureInfo,
    ProjectStructureReport,
    create_module_from_template,
    open_in_external_editor,
    scan_project_structure,
)
from ..config import StudioConfig
from ..object_editor.store import OBJECT_CATEGORIES

_CAT_LABEL_MAP: Dict[str, str] = {c[0]: c[1] for c in OBJECT_CATEGORIES}
_CAT_LABEL_MAP["region"] = "地图区域"
_CAT_LABEL_MAP["unknown"] = "未知分类"


class _PythonMiniHighlighter(QSyntaxHighlighter):
    """轻量级 Python 语法高亮器（用于源码只读预览）。"""

    _KW_RE = re.compile(
        r"\b(?:def|class|return|if|elif|else|for|while|break|continue|pass|import|from|as|"
        r"try|except|finally|raise|with|yield|lambda|and|or|not|in|is|None|True|False|async|await)\b"
    )
    _STR_RE = re.compile(r'(""".*?"""|\'\'\'.*?\'\'\'|"[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\')')
    _NUM_RE = re.compile(r"\b(?:0x[0-9a-fA-F]+|\d+(?:\.\d+)?)\b")
    _CMT_RE = re.compile(r"#.*$")

    def __init__(self, parent) -> None:
        super().__init__(parent)
        self._fmt_kw = QTextCharFormat()
        self._fmt_kw.setForeground(QColor("#C084FC"))
        self._fmt_kw.setFontWeight(QFont.Weight.Bold)

        self._fmt_str = QTextCharFormat()
        self._fmt_str.setForeground(QColor("#34D399"))

        self._fmt_num = QTextCharFormat()
        self._fmt_num.setForeground(QColor("#FBBF24"))

        self._fmt_cmt = QTextCharFormat()
        self._fmt_cmt.setForeground(QColor("#94A3B8"))

    def highlightBlock(self, text: str) -> None:
        for m in self._KW_RE.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_kw)
        for m in self._NUM_RE.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_num)
        for m in self._STR_RE.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_str)
        m_cmt = self._CMT_RE.search(text)
        if m_cmt:
            self.setFormat(m_cmt.start(), m_cmt.end() - m_cmt.start(), self._fmt_cmt)


class _NewModuleDialog(QDialog):
    """脚手架新建模块弹窗。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("＋ 新建项目模块")
        self.resize(420, 200)
        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.cmb_kind = QComboBox()
        self.cmb_kind.addItem("⚔ 玩法系统模块 (src/gameplay/*.py)", "gameplay")
        self.cmb_kind.addItem("🎯 触发器模块 (src/trigger/玩法/*.py)", "trigger")
        self.cmb_kind.addItem("🦸 英雄模块 (src/gameplay/heroes/*.py)", "hero")
        self.cmb_kind.addItem("📊 数据配表 (tables/*.csv)", "table")

        self.ed_name = QLineEdit()
        self.ed_name.setPlaceholderText("例如：boss_challenge / h16_paladin / equip_table")
        self.ed_desc = QLineEdit()
        self.ed_desc.setPlaceholderText("一句话说明该模块职责（自动写入文件头注释）")

        form.addRow("模块类型:", self.cmb_kind)
        form.addRow("模块名称:", self.ed_name)
        form.addRow("职责简介:", self.ed_desc)
        lay.addLayout(form)

        row = QHBoxLayout()
        row.addStretch(1)
        b_cancel = QPushButton("取消")
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton("✨ 创建模块")
        b_ok.setProperty("accent", "primary")
        b_ok.clicked.connect(self._on_ok)
        row.addWidget(b_cancel)
        row.addWidget(b_ok)
        lay.addLayout(row)

    def _on_ok(self) -> None:
        if not self.ed_name.text().strip():
            QMessageBox.warning(self, "提示", "请输入模块名称。")
            return
        self.accept()


class QtCodeStructurePage(QWidget):
    """代码结构管理器：分层模块树 + AST 符号大纲 + 源码预览 + 代码↔物编/地形双向引用。"""

    def __init__(
        self,
        get_cfg: Callable[[], StudioConfig],
        on_log: Callable[[str, str], None],
        on_jump_to_object: Optional[Callable[[str, str], None]] = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.get_cfg = get_cfg
        self.on_log = on_log
        self.on_jump_to_object = on_jump_to_object

        self._report: Optional[ProjectStructureReport] = None
        self._file_map: Dict[str, FileStructureInfo] = {}
        self._current_file: Optional[FileStructureInfo] = None
        self._current_line: int = 1
        self._visible_refs: List[CodeRefItem] = []

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)

        # ── 顶部工具栏卡片 ────────────────────────────────────────────────────
        top_card = QFrame()
        top_card.setObjectName("Card")
        tl = QHBoxLayout(top_card)
        tl.setContentsMargins(10, 8, 10, 8)
        tl.setSpacing(8)

        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("🔍 搜索文件、类、函数或物编 ID (如 h001 / boss_ai)...")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self._apply_filters)
        tl.addWidget(self.ed_search, 2)

        btn_scan = QPushButton("🔄 重新扫描")
        btn_scan.clicked.connect(lambda: self.reload(force=True))
        tl.addWidget(btn_scan)

        btn_new = QPushButton("＋ 新建模块")
        btn_new.setProperty("accent", "primary")
        btn_new.clicked.connect(self._on_new_module)
        tl.addWidget(btn_new)

        btn_open = QPushButton("🚀 编辑器打开")
        btn_open.setToolTip("使用 VS Code / Cursor 精准跳转到当前文件及行号")
        btn_open.clicked.connect(self._on_open_current_external)
        tl.addWidget(btn_open)

        self.lbl_stats = QLabel("未扫描项目")
        self.lbl_stats.setProperty("role", "muted")
        tl.addWidget(self.lbl_stats)

        root.addWidget(top_card)

        # ── 主体三栏 Splitter ─────────────────────────────────────────────────
        main_split = QSplitter(Qt.Orientation.Horizontal)
        main_split.setHandleWidth(5)

        # 1. 左栏：分层模块树
        left_card = QFrame()
        left_card.setObjectName("Card")
        ll = QVBoxLayout(left_card)
        ll.setContentsMargins(8, 8, 8, 8)
        ll.setSpacing(6)
        lbl_tree = QLabel("🗂 项目分层结构")
        lbl_tree.setObjectName("SectionTitle")
        ll.addWidget(lbl_tree)

        self.file_tree = QTreeWidget()
        self.file_tree.setHeaderLabels(["模块 / 文件", "行数", "状态"])
        self.file_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.file_tree.setColumnWidth(1, 52)
        self.file_tree.setColumnWidth(2, 74)
        self.file_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self.file_tree.currentItemChanged.connect(self._on_tree_item_changed)
        self.file_tree.itemDoubleClicked.connect(self._on_tree_double_clicked)
        ll.addWidget(self.file_tree, 1)
        main_split.addWidget(left_card)

        # 2. 中栏：AST 符号大纲 + 源码预览
        mid_split = QSplitter(Qt.Orientation.Vertical)
        mid_split.setHandleWidth(5)

        sym_card = QFrame()
        sym_card.setObjectName("Card")
        sl = QVBoxLayout(sym_card)
        sl.setContentsMargins(8, 8, 8, 8)
        sl.setSpacing(6)
        sym_head = QHBoxLayout()
        self.lbl_sym_title = QLabel("🧭 AST 符号大纲")
        self.lbl_sym_title.setObjectName("SectionTitle")
        sym_head.addWidget(self.lbl_sym_title, 1)
        sym_head.addWidget(QLabel("单击定位 · 双击跳外部编辑器"))
        sl.addLayout(sym_head)

        self.tbl_symbols = QTableWidget(0, 4)
        self.tbl_symbols.setHorizontalHeaderLabels(["符号", "类型", "行号", "签名 / 说明"])
        self.tbl_symbols.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl_symbols.setColumnWidth(0, 150)
        self.tbl_symbols.setColumnWidth(1, 62)
        self.tbl_symbols.setColumnWidth(2, 52)
        self.tbl_symbols.verticalHeader().setVisible(False)
        self.tbl_symbols.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_symbols.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_symbols.cellClicked.connect(self._on_symbol_clicked)
        self.tbl_symbols.cellDoubleClicked.connect(self._on_symbol_double_clicked)
        sl.addWidget(self.tbl_symbols, 1)
        mid_split.addWidget(sym_card)

        code_card = QFrame()
        code_card.setObjectName("Card")
        cl = QVBoxLayout(code_card)
        cl.setContentsMargins(8, 8, 8, 8)
        cl.setSpacing(6)
        code_head = QHBoxLayout()
        self.lbl_file_info = QLabel("📄 选择左侧文件查看源码与符号大纲")
        self.lbl_file_info.setWordWrap(True)
        code_head.addWidget(self.lbl_file_info, 1)
        btn_open_line = QPushButton("跳到此行编辑")
        btn_open_line.clicked.connect(self._on_open_current_external)
        code_head.addWidget(btn_open_line)
        cl.addLayout(code_head)

        self.code_view = QPlainTextEdit()
        self.code_view.setReadOnly(True)
        self.code_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        mono = QFont("Consolas", 10)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.code_view.setFont(mono)
        self._highlighter = _PythonMiniHighlighter(self.code_view.document())
        cl.addWidget(self.code_view, 1)
        mid_split.addWidget(code_card)
        mid_split.setSizes([240, 420])
        main_split.addWidget(mid_split)

        # 3. 右栏：代码 ↔ 物编 / 地形双向引用
        right_card = QFrame()
        right_card.setObjectName("Card")
        rl = QVBoxLayout(right_card)
        rl.setContentsMargins(8, 8, 8, 8)
        rl.setSpacing(6)

        ref_title = QLabel("🧩 代码 ↔ 物编 / 区域引用")
        ref_title.setObjectName("SectionTitle")
        rl.addWidget(ref_title)

        ref_filter_row = QHBoxLayout()
        ref_filter_row.setSpacing(6)
        self.cmb_ref_filter = QComboBox()
        self.cmb_ref_filter.addItem("全部引用", "all")
        self.cmb_ref_filter.addItem("❌ 仅悬空未定义", "missing")
        self.cmb_ref_filter.addItem("✅ 自定义物编", "custom")
        self.cmb_ref_filter.addItem("📦 原版物编", "base")
        self.cmb_ref_filter.addItem("📐 地图区域", "region")
        self.cmb_ref_filter.currentIndexChanged.connect(self._refresh_ref_table)
        ref_filter_row.addWidget(self.cmb_ref_filter, 1)

        self.chk_only_cur_file = QCheckBox("仅当前文件")
        self.chk_only_cur_file.toggled.connect(self._refresh_ref_table)
        ref_filter_row.addWidget(self.chk_only_cur_file)
        rl.addLayout(ref_filter_row)

        self.tbl_refs = QTableWidget(0, 4)
        self.tbl_refs.setHorizontalHeaderLabels(["ID / 区域", "状态", "名称 (分类)", "代码位置"])
        self.tbl_refs.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl_refs.setColumnWidth(0, 82)
        self.tbl_refs.setColumnWidth(1, 70)
        self.tbl_refs.setColumnWidth(2, 128)
        self.tbl_refs.verticalHeader().setVisible(False)
        self.tbl_refs.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_refs.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_refs.cellClicked.connect(self._on_ref_clicked)
        self.tbl_refs.cellDoubleClicked.connect(self._on_ref_double_clicked)
        rl.addWidget(self.tbl_refs, 1)

        ref_btn_row = QHBoxLayout()
        b_jump_obj = QPushButton("🧩 跳转到物编编辑器")
        b_jump_obj.setToolTip("在物编编辑器中定位当前选中的自定义物编 ID")
        b_jump_obj.clicked.connect(self._on_jump_selected_ref_to_object)
        ref_btn_row.addWidget(b_jump_obj, 1)
        rl.addLayout(ref_btn_row)

        main_split.addWidget(right_card)
        main_split.setSizes([310, 480, 390])
        root.addWidget(main_split, 1)

    # ── 数据加载与刷新 ────────────────────────────────────────────────────────
    def reload(self, force: bool = False) -> None:
        cfg = self.get_cfg()
        if not cfg.project_dir or not cfg.project_path.is_dir():
            self._report = None
            self._file_map.clear()
            self.file_tree.clear()
            self.tbl_symbols.setRowCount(0)
            self.tbl_refs.setRowCount(0)
            self.code_view.setPlainText("")
            self.lbl_stats.setText("未选择项目")
            return

        self._report = scan_project_structure(
            cfg.project_path,
            lni_dir=cfg.map_lni_dir if cfg.map_lni_dir.is_dir() else None,
            tools_dir=cfg.tools_path if cfg.tools_path.is_dir() else None,
        )
        self._file_map = {f.rel_path: f for f in self._report.files}
        self._update_stats_badge()
        self._apply_filters()

    def _update_stats_badge(self) -> None:
        rep = self._report
        if rep is None:
            self.lbl_stats.setText("未扫描")
            return
        miss = rep.missing_ref_count
        syn = rep.syntax_error_count
        txt = f"{rep.py_file_count} 脚本 · {rep.total_py_lines:,} 行 · 引用 {len(rep.refs)}"
        if miss > 0 or syn > 0:
            warns = []
            if syn:
                warns.append(f"语法错 {syn}")
            if miss:
                warns.append(f"悬空ID {miss}")
            txt += f" · ⚠ {' / '.join(warns)}"
            self.lbl_stats.setStyleSheet("color:#F59E0B; font-weight:700;")
        else:
            txt += " · ✅ 无悬空"
            self.lbl_stats.setStyleSheet("color:#10B981; font-weight:700;")
        self.lbl_stats.setText(txt)

    def _apply_filters(self) -> None:
        self._refresh_file_tree()
        self._refresh_ref_table()

    def _refresh_file_tree(self) -> None:
        self.file_tree.clear()
        rep = self._report
        if rep is None:
            return
        q = self.ed_search.text().strip().lower()
        grouped: Dict[str, List[FileStructureInfo]] = {k: [] for k, _ in LAYER_ORDER}
        for f in rep.files:
            if q:
                hit = (
                    q in f.rel_path.lower()
                    or q in f.summary.lower()
                    or any(q in s.name.lower() for s in f.symbols)
                    or any(q in r.ref_id.lower() or q in r.display_name.lower() for r in f.refs)
                )
                if not hit:
                    continue
            grouped.setdefault(f.layer, []).append(f)

        prev_rel = self._current_file.rel_path if self._current_file else None
        restore_item: Optional[QTreeWidgetItem] = None

        for layer_key, layer_label in LAYER_ORDER:
            flist = grouped.get(layer_key, [])
            if not flist:
                continue
            grp_item = QTreeWidgetItem([f"{layer_label} ({len(flist)})", "", ""])
            grp_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            font_b = grp_item.font(0)
            font_b.setBold(True)
            grp_item.setFont(0, font_b)
            self.file_tree.addTopLevelItem(grp_item)

            for f in flist:
                status_txt = ""
                status_col: Optional[QColor] = None
                if f.syntax_error:
                    status_txt = "❌ 语法错"
                    status_col = QColor("#EF4444")
                elif f.missing_ref_count > 0:
                    status_txt = f"⚠ {f.missing_ref_count} 悬空"
                    status_col = QColor("#F59E0B")
                elif f.refs:
                    status_txt = f"🧩 {len(f.refs)}"
                    status_col = QColor("#38BDF8")

                child = QTreeWidgetItem([f.rel_path, str(f.line_count), status_txt])
                child.setData(0, Qt.ItemDataRole.UserRole, f.rel_path)
                if f.summary:
                    child.setToolTip(0, f"{f.rel_path}\n{f.summary}")
                if status_col is not None:
                    child.setForeground(2, status_col)
                grp_item.addChild(child)
                if prev_rel and f.rel_path == prev_rel:
                    restore_item = child

            grp_item.setExpanded(bool(q) or layer_key != "framework")

        if restore_item is not None:
            self.file_tree.setCurrentItem(restore_item)

    def _refresh_ref_table(self) -> None:
        self.tbl_refs.setRowCount(0)
        self._visible_refs.clear()
        rep = self._report
        if rep is None:
            return
        mode = str(self.cmb_ref_filter.currentData() or "all")
        q = self.ed_search.text().strip().lower()
        only_cur = self.chk_only_cur_file.isChecked()
        cur_rel = self._current_file.rel_path if self._current_file else None

        status_badge = {
            "missing": ("❌ 悬空", QColor("#EF4444")),
            "custom": ("✅ 自定义", QColor("#10B981")),
            "base": ("📦 原版", QColor("#94A3B8")),
            "region": ("📐 区域", QColor("#38BDF8")),
        }

        for r in rep.refs:
            if mode != "all" and r.status != mode:
                continue
            if only_cur and cur_rel and r.file_rel != cur_rel:
                continue
            if q and not (
                q in r.ref_id.lower()
                or q in r.display_name.lower()
                or q in r.file_rel.lower()
                or q in r.line_text.lower()
            ):
                continue
            self._visible_refs.append(r)

        self.tbl_refs.setRowCount(len(self._visible_refs))
        for row_i, r in enumerate(self._visible_refs):
            it_id = QTableWidgetItem(r.ref_id)
            st_lbl, st_col = status_badge.get(r.status, (r.status, QColor("#CBD5E1")))
            it_st = QTableWidgetItem(st_lbl)
            it_st.setForeground(st_col)
            cat_lbl = _CAT_LABEL_MAP.get(r.category, r.category)
            it_nm = QTableWidgetItem(f"{r.display_name} ({cat_lbl})")
            it_loc = QTableWidgetItem(f"{r.file_rel}:{r.line_no}")
            it_loc.setToolTip(r.line_text)
            self.tbl_refs.setItem(row_i, 0, it_id)
            self.tbl_refs.setItem(row_i, 1, it_st)
            self.tbl_refs.setItem(row_i, 2, it_nm)
            self.tbl_refs.setItem(row_i, 3, it_loc)

    # ── 文件选中、源码预览与定位 ──────────────────────────────────────────────
    def _select_file(self, rel_path: str, line_no: int = 1) -> None:
        f = self._file_map.get(rel_path)
        if f is None:
            return
        self._current_file = f
        self._current_line = max(1, int(line_no))

        # 填充符号大纲
        self.tbl_symbols.setRowCount(len(f.symbols))
        kind_lbl = {"class": "类", "function": "函数", "method": "方法"}
        kind_col = {"class": QColor("#38BDF8"), "function": QColor("#34D399"), "method": QColor("#C084FC")}
        for idx, s in enumerate(f.symbols):
            disp = f"  ↳ {s.name}" if s.kind == "method" else s.name
            it_n = QTableWidgetItem(disp)
            it_k = QTableWidgetItem(kind_lbl.get(s.kind, s.kind))
            it_k.setForeground(kind_col.get(s.kind, QColor("#CBD5E1")))
            it_l = QTableWidgetItem(str(s.line_no))
            sig_doc = f"{s.signature}  {s.doc}".strip()
            it_d = QTableWidgetItem(sig_doc)
            self.tbl_symbols.setItem(idx, 0, it_n)
            self.tbl_symbols.setItem(idx, 1, it_k)
            self.tbl_symbols.setItem(idx, 2, it_l)
            self.tbl_symbols.setItem(idx, 3, it_d)

        self.lbl_sym_title.setText(f"🧭 AST 符号大纲 ({len(f.symbols)})")

        # 填充源码预览
        try:
            text = f.path.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            text = f"# 读取失败: {exc}"
        self.code_view.setPlainText(text)
        summary_s = f" — {f.summary}" if f.summary else ""
        if f.syntax_error:
            self.lbl_file_info.setText(f"<span style='color:#EF4444;'>❌ {f.rel_path} · {f.syntax_error}</span>")
            self._highlight_code_line(f.syntax_error_line or 1)
        else:
            self.lbl_file_info.setText(f"<b>{f.rel_path}</b> ({f.line_count} 行){summary_s}")
            self._highlight_code_line(self._current_line)

        if self.chk_only_cur_file.isChecked():
            self._refresh_ref_table()

    def _highlight_code_line(self, line_no: int) -> None:
        self._current_line = max(1, int(line_no))
        block = self.code_view.document().findBlockByLineNumber(self._current_line - 1)
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        self.code_view.setTextCursor(cursor)
        self.code_view.centerCursor()

        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(QColor(56, 189, 248, 52))
        sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        sel.cursor = cursor
        sel.cursor.clearSelection()
        self.code_view.setExtraSelections([sel])

    # ── 交互事件 ──────────────────────────────────────────────────────────────
    def _on_tree_item_changed(self, cur: Optional[QTreeWidgetItem], _prev: Optional[QTreeWidgetItem]) -> None:
        if cur is None:
            return
        rel = cur.data(0, Qt.ItemDataRole.UserRole)
        if rel:
            self._select_file(str(rel), 1)

    def _on_tree_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        rel = item.data(0, Qt.ItemDataRole.UserRole)
        if rel and rel in self._file_map:
            ok, msg = open_in_external_editor(self._file_map[rel].path, 1)
            self.on_log("OK" if ok else "WARN", msg)

    def _on_tree_context_menu(self, pos) -> None:
        item = self.file_tree.itemAt(pos)
        menu = QMenu(self)
        act_new = menu.addAction("＋ 新建项目模块...")
        act_open = None
        act_reveal = None
        rel = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if rel and rel in self._file_map:
            act_open = menu.addAction("🚀 用外部编辑器打开")
            act_reveal = menu.addAction("📂 在资源管理器中显示")

        picked = menu.exec(self.file_tree.viewport().mapToGlobal(pos))
        if picked == act_new:
            self._on_new_module()
        elif picked is not None and picked == act_open and rel in self._file_map:
            ok, msg = open_in_external_editor(self._file_map[rel].path, 1)
            self.on_log("OK" if ok else "WARN", msg)
        elif picked is not None and picked == act_reveal and rel in self._file_map:
            subprocess.Popen(["explorer", "/select,", str(self._file_map[rel].path)])

    def _on_symbol_clicked(self, row: int, _col: int) -> None:
        if self._current_file is None or not (0 <= row < len(self._current_file.symbols)):
            return
        self._highlight_code_line(self._current_file.symbols[row].line_no)

    def _on_symbol_double_clicked(self, row: int, _col: int) -> None:
        if self._current_file is None or not (0 <= row < len(self._current_file.symbols)):
            return
        ln = self._current_file.symbols[row].line_no
        ok, msg = open_in_external_editor(self._current_file.path, ln)
        self.on_log("OK" if ok else "WARN", msg)

    def _on_ref_clicked(self, row: int, _col: int) -> None:
        if not (0 <= row < len(self._visible_refs)):
            return
        ref = self._visible_refs[row]
        self._select_file(ref.file_rel, ref.line_no)

    def _on_ref_double_clicked(self, row: int, _col: int) -> None:
        if not (0 <= row < len(self._visible_refs)):
            return
        ref = self._visible_refs[row]
        if ref.kind == "object" and ref.status == "custom" and self.on_jump_to_object is not None:
            self.on_jump_to_object(ref.category, ref.ref_id)
        else:
            self._select_file(ref.file_rel, ref.line_no)
            if ref.file_rel in self._file_map:
                ok, msg = open_in_external_editor(self._file_map[ref.file_rel].path, ref.line_no)
                self.on_log("OK" if ok else "WARN", msg)

    def _on_jump_selected_ref_to_object(self) -> None:
        row = self.tbl_refs.currentRow()
        if not (0 <= row < len(self._visible_refs)):
            QMessageBox.information(self, "提示", "请先在右侧引用列表中选中一条物编引用。")
            return
        ref = self._visible_refs[row]
        if ref.kind != "object":
            QMessageBox.information(self, "提示", f"「{ref.ref_id}」是地图区域引用，不是物编 ID。")
            return
        if ref.status != "custom":
            QMessageBox.information(
                self,
                "提示",
                f"「{ref.ref_id}」当前状态为「{ref.display_name}」，不是地图自定义物编（可在物编编辑器中新建或查看原版模板）。",
            )
            return
        if self.on_jump_to_object is not None:
            self.on_jump_to_object(ref.category, ref.ref_id)

    def _on_open_current_external(self) -> None:
        if self._current_file is None:
            QMessageBox.information(self, "提示", "请先在左侧选择一个文件。")
            return
        ok, msg = open_in_external_editor(self._current_file.path, self._current_line)
        self.on_log("OK" if ok else "WARN", msg)

    def _on_new_module(self) -> None:
        cfg = self.get_cfg()
        if not cfg.project_dir or not cfg.project_path.is_dir():
            QMessageBox.warning(self, "未选择项目", "请先在项目工作台选择一个地图项目目录。")
            return
        dlg = _NewModuleDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            created = create_module_from_template(
                cfg.project_path,
                str(dlg.cmb_kind.currentData() or "gameplay"),
                dlg.ed_name.text().strip(),
                dlg.ed_desc.text().strip(),
            )
        except Exception as exc:
            QMessageBox.warning(self, "创建失败", str(exc))
            return
        rel = created.relative_to(cfg.project_path).as_posix()
        self.on_log("OK", f"已创建模块: {rel}")
        self.reload(force=True)
        self._select_file(rel, 1)
