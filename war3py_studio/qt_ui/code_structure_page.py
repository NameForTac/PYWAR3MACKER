"""Qt6 代码结构管理器页面（子目录折叠树 + 模块剖析/双向依赖 + 层级 AST 大纲 + 行号源码预览 + 聚合式物编/区域双向引用）。"""

from __future__ import annotations

import os
import re
import subprocess
from collections import OrderedDict
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QFileSystemWatcher, QRect, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QApplication,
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
    QStackedWidget,
    QTextBrowser,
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
    load_ignored_ref_ids,
    open_in_external_editor,
    save_ignored_ref_ids,
    scan_project_structure,
)
from ..config import StudioConfig
from ..object_editor.store import OBJECT_CATEGORIES

_CAT_LABEL_MAP: Dict[str, str] = {c[0]: c[1] for c in OBJECT_CATEGORIES}
_CAT_LABEL_MAP["region"] = "地图区域"
_CAT_LABEL_MAP["unknown"] = "未知"
_LAYER_LABEL_MAP: Dict[str, str] = {k: v for k, v in LAYER_ORDER}
MODE3_RENDER_TAKEOVER = "MMR_D3D9_TAKEOVER_FULL_WORLD_BYPASS"
_X64_RENDER_RE = re.compile(r"(?i)(?:\bx64\b|\bamd64\b|\bwin64\b|64[\s-]?bit|64\s*位)")


def _runtime_compatibility_hints(text: str) -> List[str]:
    value = str(text or "")
    hints: List[str] = []
    if MODE3_RENDER_TAKEOVER in value or re.search(r"(?i)\bmode[\s_-]*3\b", value):
        hints.append(f"v2.0 Mode 3: {MODE3_RENDER_TAKEOVER}")
    if _X64_RENDER_RE.search(value):
        hints.append("64 位渲染节点")
    return hints


class _PythonMiniHighlighter(QSyntaxHighlighter):
    """轻量级 Python 语法高亮器。"""

    _KW_RE = re.compile(
        r"\b(?:def|class|return|if|elif|else|for|while|break|continue|pass|import|from|as|"
        r"try|except|finally|raise|with|yield|lambda|and|or|not|in|is|None|True|False|async|await)\b"
    )
    _STR_RE = re.compile(r'(""".*?"""|\'\'\'.*?\'\'\'|"[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\')')
    _NUM_RE = re.compile(r"\b(?:0x[0-9a-fA-F]+|\d+(?:\.\d+)?)\b")
    _CMT_RE = re.compile(r"#.*$")

    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.enabled: bool = True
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
        if not self.enabled:
            return
        for m in self._KW_RE.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_kw)
        for m in self._NUM_RE.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_num)
        for m in self._STR_RE.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt_str)
        m_cmt = self._CMT_RE.search(text)
        if m_cmt:
            self.setFormat(m_cmt.start(), m_cmt.end() - m_cmt.start(), self._fmt_cmt)


class _LineNumberArea(QWidget):
    def __init__(self, editor: "_CodePreviewEdit") -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self._editor.paint_line_numbers(event)


class _CodePreviewEdit(QPlainTextEdit):
    """带左侧行号边栏的只读源码预览器。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        mono = QFont("Consolas", 10)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(mono)
        self._line_area = _LineNumberArea(self)
        self.blockCountChanged.connect(self._update_line_area_width)
        self.updateRequest.connect(self._update_line_area)
        self._update_line_area_width(0)

    def line_number_area_width(self) -> int:
        digits = max(3, len(str(max(1, self.blockCount()))))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_line_area_width(self, _count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_area.scroll(0, dy)
        else:
            self._line_area.update(0, rect.y(), self._line_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_area_width(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._line_area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))

    def paint_line_numbers(self, event) -> None:
        p = QPainter(self._line_area)
        p.fillRect(event.rect(), QColor(15, 23, 42, 42))
        block = self.firstVisibleBlock()
        block_num = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())
        cur_block_num = self.textCursor().blockNumber()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                is_cur = block_num == cur_block_num
                p.setPen(QColor("#38BDF8") if is_cur else QColor("#64748B"))
                p.drawText(
                    0,
                    top,
                    self._line_area.width() - 6,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    str(block_num + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            block_num += 1
        p.end()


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


_MUTED_FRAMEWORK_DIRS = {
    "core",
    "combat",
    "ui",
    "utils",
    "tools",
    "war3",
    "ac",
    "jass",
    "types",
    "assets",
    "docs",
}


class QtCodeStructurePage(QWidget):
    """代码结构管理器：子目录折叠树 + 模块剖析/双向依赖 + 层级 AST 大纲 + 行号预览 + 聚合式物编/区域双向引用。"""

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
        self._md_render_mode: bool = True
        self._tree_item_by_rel: Dict[str, QTreeWidgetItem] = {}

        self._disk_snapshot: Dict[str, Tuple[int, int]] = {}
        self._fs_watcher = QFileSystemWatcher(self)
        self._fs_watcher.fileChanged.connect(self._on_fs_event)
        self._fs_watcher.directoryChanged.connect(self._on_fs_event)
        self._ext_debounce_timer = QTimer(self)
        self._ext_debounce_timer.setSingleShot(True)
        self._ext_debounce_timer.setInterval(400)
        self._ext_debounce_timer.timeout.connect(self._check_external_changes)
        self._ext_poll_timer = QTimer(self)
        self._ext_poll_timer.setInterval(3000)
        self._ext_poll_timer.timeout.connect(self._poll_external_changes)
        self._ext_poll_timer.start()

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
        self.ed_search.setPlaceholderText("🔍 搜索文件名、类/函数、中文职责或物编 ID...")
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
        btn_open.setToolTip("使用 Cursor / VS Code 精准跳转到当前文件及行号")
        btn_open.clicked.connect(self._on_open_current_external)
        tl.addWidget(btn_open)

        self.lbl_stats = QLabel("未扫描项目")
        self.lbl_stats.setProperty("role", "muted")
        tl.addWidget(self.lbl_stats)

        root.addWidget(top_card)

        # ── 主体三栏 Splitter ─────────────────────────────────────────────────
        main_split = QSplitter(Qt.Orientation.Horizontal)
        main_split.setHandleWidth(5)

        # 1. 左栏：VS Code 风格纯真实目录树（仅文件名 + 行数/状态）
        left_card = QFrame()
        left_card.setObjectName("Card")
        ll = QVBoxLayout(left_card)
        ll.setContentsMargins(8, 8, 8, 8)
        ll.setSpacing(6)
        tree_head = QHBoxLayout()
        lbl_tree = QLabel("📁 项目目录")
        lbl_tree.setObjectName("SectionTitle")
        tree_head.addWidget(lbl_tree, 1)
        b_col = QPushButton("折叠")
        b_col.setFixedHeight(24)
        b_col.clicked.connect(self.file_tree_collapse_all)
        b_exp = QPushButton("展开")
        b_exp.setFixedHeight(24)
        b_exp.clicked.connect(self.file_tree_expand_business)
        tree_head.addWidget(b_col)
        tree_head.addWidget(b_exp)
        ll.addLayout(tree_head)

        self.file_tree = QTreeWidget()
        self.file_tree.setHeaderLabels(["文件 / 目录", "行"])
        self.file_tree.header().setStretchLastSection(False)
        self.file_tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.file_tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.file_tree.setColumnWidth(1, 52)
        self.file_tree.setIndentation(14)
        self.file_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self.file_tree.currentItemChanged.connect(self._on_tree_item_changed)
        self.file_tree.itemDoubleClicked.connect(self._on_tree_double_clicked)
        ll.addWidget(self.file_tree, 1)
        main_split.addWidget(left_card)

        # 2. 中栏：模块剖析卡片 + 层级 AST 符号树 + 带行号源码预览
        mid_wrap = QWidget()
        ml = QVBoxLayout(mid_wrap)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)

        # 2a. 模块剖析卡片（职责 + 双向依赖互跳）
        brief_card = QFrame()
        brief_card.setObjectName("Card")
        bl = QVBoxLayout(brief_card)
        bl.setContentsMargins(10, 8, 10, 8)
        bl.setSpacing(4)
        self.lbl_mod_title = QLabel("📄 选择左侧模块查看结构剖析与依赖关系")
        self.lbl_mod_title.setWordWrap(True)
        bl.addWidget(self.lbl_mod_title)

        self.lbl_mod_deps = QLabel("")
        self.lbl_mod_deps.setWordWrap(True)
        self.lbl_mod_deps.setOpenExternalLinks(False)
        self.lbl_mod_deps.linkActivated.connect(lambda rel: self._focus_file_in_tree(rel))
        bl.addWidget(self.lbl_mod_deps)
        ml.addWidget(brief_card)

        mid_split = QSplitter(Qt.Orientation.Vertical)
        mid_split.setHandleWidth(5)

        # 2b. 层级 AST 符号大纲树
        sym_card = QFrame()
        sym_card.setObjectName("Card")
        sl = QVBoxLayout(sym_card)
        sl.setContentsMargins(8, 8, 8, 8)
        sl.setSpacing(4)
        sym_head = QHBoxLayout()
        self.lbl_sym_title = QLabel("🧭 符号大纲 (类 / 方法 / 函数)")
        self.lbl_sym_title.setObjectName("SectionTitle")
        sym_head.addWidget(self.lbl_sym_title, 1)
        hint_sym = QLabel("单击定位 · 双击跳编辑器")
        hint_sym.setProperty("role", "muted")
        sym_head.addWidget(hint_sym)
        sl.addLayout(sym_head)

        self.sym_tree = QTreeWidget()
        self.sym_tree.setHeaderLabels(["符号名称", "行号", "参数与说明"])
        self.sym_tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.sym_tree.setColumnWidth(0, 175)
        self.sym_tree.setColumnWidth(1, 50)
        self.sym_tree.setIndentation(14)
        self.sym_tree.itemClicked.connect(self._on_symbol_clicked)
        self.sym_tree.itemDoubleClicked.connect(self._on_symbol_double_clicked)
        sl.addWidget(self.sym_tree, 1)
        mid_split.addWidget(sym_card)

        # 2c. 预览区（支持带行号源码预览 + Markdown 富文本阅读视图一键切换）
        code_card = QFrame()
        code_card.setObjectName("Card")
        cl = QVBoxLayout(code_card)
        cl.setContentsMargins(8, 8, 8, 8)
        cl.setSpacing(4)
        code_head = QHBoxLayout()
        self.lbl_file_info = QLabel("源码预览")
        self.lbl_file_info.setProperty("role", "muted")
        code_head.addWidget(self.lbl_file_info, 1)
        self.lbl_runtime_hint = QLabel("")
        self.lbl_runtime_hint.setProperty("role", "runtime-hint")
        self.lbl_runtime_hint.setWordWrap(True)
        self.lbl_runtime_hint.setVisible(False)
        code_head.addWidget(self.lbl_runtime_hint)
        self.btn_toggle_md = QPushButton("📝 查看源码")
        self.btn_toggle_md.setFixedHeight(26)
        self.btn_toggle_md.setVisible(False)
        self.btn_toggle_md.clicked.connect(self._on_toggle_md_mode)
        code_head.addWidget(self.btn_toggle_md)
        btn_open_line = QPushButton("🚀 跳到此行编辑")
        btn_open_line.setFixedHeight(26)
        btn_open_line.clicked.connect(self._on_open_current_external)
        code_head.addWidget(btn_open_line)
        cl.addLayout(code_head)

        self.preview_stack = QStackedWidget()
        self.code_view = _CodePreviewEdit()
        self._highlighter = _PythonMiniHighlighter(self.code_view.document())
        self.preview_stack.addWidget(self.code_view)

        self.md_view = QTextBrowser()
        self.md_view.setOpenExternalLinks(True)
        self.md_view.setReadOnly(True)
        md_font = QFont("Microsoft YaHei UI", 10)
        self.md_view.setFont(md_font)
        self.md_view.document().setDocumentMargin(14)
        self.md_view.document().setDefaultStyleSheet(
            "body { line-height: 1.65; }"
            "h1 { font-size: 17pt; font-weight: 700; margin-top: 8px; margin-bottom: 10px; }"
            "h2 { font-size: 13.5pt; font-weight: 700; margin-top: 14px; margin-bottom: 6px; }"
            "h3 { font-size: 11.5pt; font-weight: 700; margin-top: 10px; margin-bottom: 4px; }"
            "h4 { font-size: 10.5pt; font-weight: 700; margin-top: 8px; margin-bottom: 4px; }"
            "p { margin-top: 4px; margin-bottom: 8px; }"
            "ul, ol { margin-top: 4px; margin-bottom: 8px; }"
            "li { margin-bottom: 3px; }"
            "blockquote { margin: 8px 0; padding: 6px 12px; border-left: 3px solid #38BDF8; background-color: rgba(56,189,248,0.08); }"
            "code { font-family: Consolas, monospace; background-color: rgba(148,163,184,0.18); padding: 1px 4px; }"
            "pre { font-family: Consolas, monospace; background-color: rgba(15,23,42,0.12); padding: 8px 10px; margin: 8px 0; }"
            "table { border-collapse: collapse; margin: 8px 0; }"
            "th, td { border: 1px solid rgba(148,163,184,0.45); padding: 4px 8px; }"
            "th { background-color: rgba(148,163,184,0.16); font-weight: 700; }"
            "hr { border: none; border-top: 1px solid rgba(148,163,184,0.35); margin: 12px 0; }"
        )
        self.preview_stack.addWidget(self.md_view)
        cl.addWidget(self.preview_stack, 1)
        mid_split.addWidget(code_card)
        mid_split.setSizes([210, 410])
        ml.addWidget(mid_split, 1)
        main_split.addWidget(mid_wrap)

        # 3. 右栏：按 ID 分组聚合的物编 / 区域双向引用树
        right_card = QFrame()
        right_card.setObjectName("Card")
        rl = QVBoxLayout(right_card)
        rl.setContentsMargins(8, 8, 8, 8)
        rl.setSpacing(6)

        ref_head = QHBoxLayout()
        self.lbl_ref_title = QLabel("🧩 物编 / 区域引用")
        self.lbl_ref_title.setObjectName("SectionTitle")
        ref_head.addWidget(self.lbl_ref_title, 1)
        self.chk_only_cur_file = QCheckBox("仅当前文件")
        self.chk_only_cur_file.toggled.connect(self._refresh_ref_tree)
        ref_head.addWidget(self.chk_only_cur_file)
        rl.addLayout(ref_head)

        self.cmb_ref_filter = QComboBox()
        self.cmb_ref_filter.addItem("全部引用（按 ID 聚合）", "all")
        self.cmb_ref_filter.addItem("❌ 仅悬空未定义", "missing")
        self.cmb_ref_filter.addItem("✅ 自定义物编", "custom")
        self.cmb_ref_filter.addItem("📦 原版物编", "base")
        self.cmb_ref_filter.addItem("📐 地图区域", "region")
        self.cmb_ref_filter.currentIndexChanged.connect(self._refresh_ref_tree)
        rl.addWidget(self.cmb_ref_filter)

        self.ref_tree = QTreeWidget()
        self.ref_tree.setHeaderLabels(["ID / 位置", "状态", "名称 / 代码片段"])
        self.ref_tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.ref_tree.setColumnWidth(0, 128)
        self.ref_tree.setColumnWidth(1, 66)
        self.ref_tree.setIndentation(14)
        self.ref_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.ref_tree.customContextMenuRequested.connect(self._on_ref_context_menu)
        self.ref_tree.itemClicked.connect(self._on_ref_item_clicked)
        self.ref_tree.itemDoubleClicked.connect(self._on_ref_item_double_clicked)
        rl.addWidget(self.ref_tree, 1)

        ref_btn_row = QHBoxLayout()
        ref_btn_row.setSpacing(6)
        b_jump_obj = QPushButton("🧩 跳转物编")
        b_jump_obj.setToolTip("在物编编辑器中定位当前选中的自定义物编 ID")
        b_jump_obj.clicked.connect(self._on_jump_selected_ref_to_object)
        self.btn_restore_ignored = QPushButton("👁 恢复忽略 (0)")
        self.btn_restore_ignored.setToolTip("清空当前项目的忽略 ID 列表并重新扫描")
        self.btn_restore_ignored.clicked.connect(self._on_restore_ignored_ids)
        ref_btn_row.addWidget(b_jump_obj, 1)
        ref_btn_row.addWidget(self.btn_restore_ignored)
        rl.addLayout(ref_btn_row)

        main_split.addWidget(right_card)
        main_split.setSizes([255, 565, 360])
        root.addWidget(main_split, 1)

    def file_tree_collapse_all(self) -> None:
        self.file_tree.collapseAll()

    def file_tree_expand_business(self) -> None:
        def _walk(item: QTreeWidgetItem) -> None:
            is_muted = bool(item.data(0, Qt.ItemDataRole.UserRole + 2))
            if is_muted:
                item.setExpanded(False)
                return
            if item.childCount() > 0:
                item.setExpanded(True)
                for i in range(item.childCount()):
                    ch = item.child(i)
                    if ch is not None and ch.childCount() > 0:
                        _walk(ch)

        for i in range(self.file_tree.topLevelItemCount()):
            top = self.file_tree.topLevelItem(i)
            if top is not None:
                _walk(top)

    # ── 外部代码/引用变更实时监听 ─────────────────────────────────────────────
    def _scan_watched_snapshot(self) -> Tuple[Dict[str, Tuple[int, int]], List[str]]:
        cfg = self.get_cfg()
        snap: Dict[str, Tuple[int, int]] = {}
        dirs: List[str] = []
        if not cfg.project_dir or not cfg.project_path.is_dir():
            return snap, dirs

        proj = cfg.project_path
        skip_dirs = {"__pycache__", ".git", ".venv", "venv", "node_modules", "dist", "build", ".mypy_cache", ".pytest_cache"}
        watch_exts = {".py", ".md", ".json", ".toml", ".yaml", ".yml"}
        seen_dirs: set[str] = set()

        # 1. 项目根目录下直属脚本/文档
        dirs.append(str(proj))
        seen_dirs.add(str(proj))
        try:
            with os.scandir(str(proj)) as it:
                for ent in it:
                    if ent.is_file(follow_symlinks=False):
                        _, ext = os.path.splitext(ent.name)
                        if ext.lower() in watch_exts:
                            try:
                                st = ent.stat(follow_symlinks=False)
                                snap[ent.path] = (st.st_mtime_ns, st.st_size)
                            except OSError:
                                pass
        except OSError:
            pass

        # 2. 递归扫描 src/（与 docs/）
        for sub_name in ("src", "docs"):
            root = proj / sub_name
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
                            if name.startswith(".") or name in skip_dirs:
                                continue
                            if ent.is_dir(follow_symlinks=False):
                                stack.append(ent.path)
                            elif ent.is_file(follow_symlinks=False):
                                _, ext = os.path.splitext(name)
                                if ext.lower() in watch_exts:
                                    try:
                                        st = ent.stat(follow_symlinks=False)
                                        snap[ent.path] = (st.st_mtime_ns, st.st_size)
                                    except OSError:
                                        pass
                except OSError:
                    continue

        # 3. 关联的地图物编与区域引用文件（objects/*.json、table/*.ini、map/war3map.w3r）
        if cfg.map_name and cfg.map_lni_dir.is_dir():
            for d_rel, exts in (("objects", {".json"}), ("table", {".ini"})):
                d_path = cfg.map_lni_dir / d_rel
                if d_path.is_dir():
                    if str(d_path) not in seen_dirs and len(dirs) < 256:
                        dirs.append(str(d_path))
                        seen_dirs.add(str(d_path))
                    try:
                        with os.scandir(str(d_path)) as it:
                            for ent in it:
                                if ent.is_file(follow_symlinks=False):
                                    _, ext = os.path.splitext(ent.name)
                                    if ext.lower() in exts:
                                        try:
                                            st = ent.stat(follow_symlinks=False)
                                            snap[ent.path] = (st.st_mtime_ns, st.st_size)
                                        except OSError:
                                            pass
                    except OSError:
                        pass
            w3r = cfg.map_lni_dir / "map" / "war3map.w3r"
            if w3r.is_file():
                try:
                    st = w3r.stat()
                    snap[str(w3r)] = (st.st_mtime_ns, st.st_size)
                except OSError:
                    pass
                if str(w3r.parent) not in seen_dirs and len(dirs) < 256:
                    dirs.append(str(w3r.parent))
                    seen_dirs.add(str(w3r.parent))

        return snap, dirs

    def _sync_file_watcher(self, watch_dirs: Optional[List[str]] = None) -> None:
        if watch_dirs is None:
            _, watch_dirs = self._scan_watched_snapshot()
        want_dirs = set(watch_dirs)
        old_dirs = set(self._fs_watcher.directories())
        rem_dirs = list(old_dirs - want_dirs)
        add_dirs = list(want_dirs - old_dirs)
        if rem_dirs:
            self._fs_watcher.removePaths(rem_dirs)
        if add_dirs:
            self._fs_watcher.addPaths(add_dirs)

    def _on_fs_event(self, _path: str) -> None:
        self._ext_debounce_timer.start()

    def _poll_external_changes(self) -> None:
        if not self.isVisible():
            return
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return
        self._check_external_changes()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._check_external_changes()

    def stop_watcher(self) -> None:
        self._ext_poll_timer.stop()
        self._ext_debounce_timer.stop()
        paths = self._fs_watcher.files() + self._fs_watcher.directories()
        if paths:
            self._fs_watcher.removePaths(paths)

    def closeEvent(self, event) -> None:
        self.stop_watcher()
        super().closeEvent(event)

    def _check_external_changes(self) -> bool:
        cfg = self.get_cfg()
        if not cfg.project_dir or not cfg.project_path.is_dir():
            return False
        cur_snap, watch_dirs = self._scan_watched_snapshot()
        if cur_snap == self._disk_snapshot:
            return False
        changed = [
            k for k in (set(cur_snap.keys()) | set(self._disk_snapshot.keys()))
            if cur_snap.get(k) != self._disk_snapshot.get(k)
        ]
        prev_scroll = self.code_view.verticalScrollBar().value()
        prev_line = self._current_line
        self._disk_snapshot = cur_snap
        self.reload(force=True, _prescanned=(cur_snap, watch_dirs))
        self._current_line = prev_line
        self.code_view.verticalScrollBar().setValue(prev_scroll)
        names = sorted({Path(p).name for p in changed})
        if names:
            preview = ", ".join(names[:4]) + ("..." if len(names) > 4 else "")
            self.on_log("INFO", f"检测到代码/引用文件变更（{preview}），已自动刷新代码结构与源码预览。")
        return True

    # ── 数据加载与刷新 ────────────────────────────────────────────────────────
    def reload(
        self,
        force: bool = False,
        _prescanned: Optional[Tuple[Dict[str, Tuple[int, int]], List[str]]] = None,
    ) -> None:
        cfg = self.get_cfg()
        if not cfg.project_dir or not cfg.project_path.is_dir():
            self._report = None
            self._file_map.clear()
            self._tree_item_by_rel.clear()
            self.file_tree.clear()
            self.sym_tree.clear()
            self.ref_tree.clear()
            self.code_view.setPlainText("")
            self.lbl_runtime_hint.clear()
            self.lbl_runtime_hint.setVisible(False)
            self.lbl_stats.setText("未选择项目")
            self._disk_snapshot.clear()
            self._sync_file_watcher([])
            return

        self._report = scan_project_structure(
            cfg.project_path,
            lni_dir=cfg.map_lni_dir if cfg.map_lni_dir.is_dir() else None,
            tools_dir=cfg.tools_path if cfg.tools_path.is_dir() else None,
        )
        self._file_map = {f.rel_path: f for f in self._report.files}
        self._update_stats_badge()
        self._apply_filters()
        if _prescanned is not None:
            self._disk_snapshot, wdirs = _prescanned
        else:
            self._disk_snapshot, wdirs = self._scan_watched_snapshot()
        self._sync_file_watcher(wdirs)

    def _update_stats_badge(self) -> None:
        rep = self._report
        if rep is None:
            self.lbl_stats.setText("未扫描")
            return
        ign_n = len(rep.ignored_ids)
        self.btn_restore_ignored.setText(f"👁 恢复忽略 ({ign_n})")
        self.btn_restore_ignored.setEnabled(ign_n > 0)

        miss_u = rep.unique_missing_ids
        syn = rep.syntax_error_count
        uniq_refs = len({r.ref_id for r in rep.refs})
        txt = f"{rep.py_file_count} 脚本 · {rep.total_py_lines:,} 行 · {uniq_refs} 个引用 ID"
        if miss_u > 0 or syn > 0:
            warns = []
            if syn:
                warns.append(f"语法错 {syn}")
            if miss_u:
                warns.append(f"悬空 {miss_u} 个")
            txt += f" · ⚠ {' / '.join(warns)}"
            self.lbl_stats.setStyleSheet("color:#F59E0B; font-weight:700;")
        else:
            txt += " · ✅ 无悬空"
            self.lbl_stats.setStyleSheet("color:#10B981; font-weight:700;")
        self.lbl_stats.setText(txt)

    def _apply_filters(self) -> None:
        self._refresh_file_tree()
        self._refresh_ref_tree()

    def _refresh_file_tree(self) -> None:
        self.file_tree.clear()
        self._tree_item_by_rel.clear()
        rep = self._report
        if rep is None:
            return
        q = self.ed_search.text().strip().lower()
        matched: List[FileStructureInfo] = []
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
            matched.append(f)

        prev_rel = self._current_file.rel_path if self._current_file else None
        restore_item: Optional[QTreeWidgetItem] = None

        # 直接按磁盘真实目录结构建树（零虚拟分组、文件夹在前、文件在后）
        root_branch: Dict[str, object] = {"__files__": []}
        for f in matched:
            parts = Path(f.rel_path).parts
            cur = root_branch
            for folder_name in parts[:-1]:
                nxt = cur.get(folder_name)
                if not isinstance(nxt, dict):
                    nxt = {"__files__": []}
                    cur[folder_name] = nxt
                cur = nxt
            cur["__files__"].append((parts[-1] if parts else f.rel_path, f))  # type: ignore[union-attr]

        def _populate(
            branch: Dict[str, object],
            parent_item: Optional[QTreeWidgetItem],
            dir_parts: Tuple[str, ...],
        ) -> int:
            nonlocal restore_item
            total_files = 0

            # 1) 子目录在前，按名称排序
            sub_names = sorted((k for k in branch.keys() if k != "__files__"), key=lambda s: s.lower())
            for folder_name in sub_names:
                sub_branch = branch[folder_name]
                assert isinstance(sub_branch, dict)
                cur_parts = dir_parts + (folder_name,)
                is_muted = folder_name.lower() in _MUTED_FRAMEWORK_DIRS

                fn_item = QTreeWidgetItem([f"📁 {folder_name}", ""])
                fn_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                fn_item.setData(0, Qt.ItemDataRole.UserRole + 1, "/".join(cur_parts))
                fn_item.setData(0, Qt.ItemDataRole.UserRole + 2, is_muted)
                if is_muted:
                    fn_item.setForeground(0, QColor("#94A3B8"))
                if parent_item is None:
                    self.file_tree.addTopLevelItem(fn_item)
                else:
                    parent_item.addChild(fn_item)

                sub_cnt = _populate(sub_branch, fn_item, cur_parts)
                fn_item.setText(0, f"📁 {folder_name}")
                fn_item.setText(1, f"{sub_cnt}")
                fn_item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                fn_item.setForeground(1, QColor("#64748B"))
                fn_item.setToolTip(0, f"{'/'.join(cur_parts)}/  ({sub_cnt} 个文件)")
                # 默认仅展开顶层 src/（搜索时全部展开），其余目录保持收起清爽
                fn_item.setExpanded(bool(q) or (len(cur_parts) == 1 and folder_name.lower() == "src"))
                total_files += sub_cnt

            # 2) 文件在后，按文件名排序
            file_entries: List[Tuple[str, FileStructureInfo]] = branch["__files__"]  # type: ignore[assignment]
            file_entries.sort(key=lambda pair: pair[0].lower())
            for fname, f in file_entries:
                right_txt = str(f.line_count)
                right_color = QColor("#64748B")
                if f.syntax_error:
                    right_txt = "❌"
                    right_color = QColor("#EF4444")
                elif f.missing_ref_count > 0:
                    miss_u = len({r.ref_id for r in f.refs if r.status == "missing"})
                    right_txt = f"⚠{miss_u}"
                    right_color = QColor("#F59E0B")

                child = QTreeWidgetItem([fname, right_txt])
                child.setData(0, Qt.ItemDataRole.UserRole, f.rel_path)
                child.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                child.setForeground(1, right_color)
                if f.layer == "framework":
                    child.setForeground(0, QColor("#94A3B8"))
                tip = f.rel_path
                if f.summary:
                    tip += f"\n{f.summary}"
                if f.syntax_error:
                    tip += f"\n❌ {f.syntax_error}"
                child.setToolTip(0, tip)
                child.setToolTip(1, tip)
                if parent_item is None:
                    self.file_tree.addTopLevelItem(child)
                else:
                    parent_item.addChild(child)
                self._tree_item_by_rel[f.rel_path] = child
                if prev_rel and f.rel_path == prev_rel:
                    restore_item = child
                total_files += 1

            return total_files

        _populate(root_branch, None, ())

        if restore_item is not None:
            self.file_tree.setCurrentItem(restore_item)

    def _refresh_ref_tree(self) -> None:
        self.ref_tree.clear()
        rep = self._report
        if rep is None:
            self.lbl_ref_title.setText("🧩 物编 / 区域引用")
            return

        mode = str(self.cmb_ref_filter.currentData() or "all")
        q = self.ed_search.text().strip().lower()
        only_cur = self.chk_only_cur_file.isChecked()
        cur_rel = self._current_file.rel_path if self._current_file else None

        # 按 (kind, ref_id, status) 聚合
        groups: "OrderedDict[Tuple[str, str, str], List[CodeRefItem]]" = OrderedDict()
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
            key = (r.kind, r.ref_id, r.status)
            groups.setdefault(key, []).append(r)

        status_badge = {
            "missing": ("❌ 悬空", QColor("#EF4444")),
            "custom": ("✅ 自定义", QColor("#10B981")),
            "base": ("📦 原版", QColor("#94A3B8")),
            "region": ("📐 区域", QColor("#38BDF8")),
        }

        total_occ = sum(len(v) for v in groups.values())
        self.lbl_ref_title.setText(f"🧩 物编 / 区域引用 ({len(groups)} 个 · {total_occ} 处)")

        for (_kind, ref_id, status), items in groups.items():
            head = items[0]
            st_lbl, st_col = status_badge.get(status, (status, QColor("#CBD5E1")))
            cat_lbl = _CAT_LABEL_MAP.get(head.category, head.category)
            top = QTreeWidgetItem(
                [f"{ref_id} ({len(items)}处)", st_lbl, f"{head.display_name} [{cat_lbl}]"]
            )
            top.setForeground(1, st_col)
            top.setData(0, Qt.ItemDataRole.UserRole, ("group", head))
            f_bold = top.font(0)
            f_bold.setBold(True)
            top.setFont(0, f_bold)
            self.ref_tree.addTopLevelItem(top)

            for r in items:
                short_f = Path(r.file_rel).name
                ch = QTreeWidgetItem([f"↳ {short_f}:{r.line_no}", "", r.line_text])
                ch.setData(0, Qt.ItemDataRole.UserRole, ("ref", r))
                ch.setToolTip(0, f"{r.file_rel}:{r.line_no}")
                ch.setToolTip(2, r.line_text)
                ch.setForeground(2, QColor("#94A3B8"))
                top.addChild(ch)

            # 悬空错误默认展开前几条方便排查
            if status == "missing" and len(groups) <= 15:
                top.setExpanded(True)

    # ── 文件选中、模块剖析与源码高亮 ──────────────────────────────────────────
    def _focus_file_in_tree(self, rel_path: str, line_no: int = 1) -> None:
        item = self._tree_item_by_rel.get(rel_path)
        if item is not None:
            p = item.parent()
            while p is not None:
                p.setExpanded(True)
                p = p.parent()
            self.file_tree.setCurrentItem(item)
        self._select_file(rel_path, line_no)

    def _select_file(self, rel_path: str, line_no: int = 1) -> None:
        f = self._file_map.get(rel_path)
        if f is None:
            return
        self._current_file = f
        self._current_line = max(1, int(line_no))

        # 1. 更新顶部模块剖析卡片
        layer_lbl = _LAYER_LABEL_MAP.get(f.layer, f.layer)
        sum_s = f" — {f.summary}" if f.summary else ""
        if f.syntax_error:
            self.lbl_mod_title.setText(
                f"<b>{Path(f.rel_path).name}</b> [{layer_lbl}] · <span style='color:#EF4444;'>❌ {f.syntax_error}</span>"
            )
        else:
            self.lbl_mod_title.setText(
                f"<b>{Path(f.rel_path).name}</b> [{layer_lbl}] · {f.line_count} 行{sum_s}"
            )

        dep_parts: List[str] = []
        if f.internal_deps:
            links = ", ".join(f"<a href='{d}' style='color:#38BDF8; text-decoration:none;'>{Path(d).name}</a>" for d in f.internal_deps[:8])
            more = f" +{len(f.internal_deps) - 8}" if len(f.internal_deps) > 8 else ""
            dep_parts.append(f"📥 引入({len(f.internal_deps)}): {links}{more}")
        if f.imported_by:
            links = ", ".join(f"<a href='{d}' style='color:#34D399; text-decoration:none;'>{Path(d).name}</a>" for d in f.imported_by[:8])
            more = f" +{len(f.imported_by) - 8}" if len(f.imported_by) > 8 else ""
            dep_parts.append(f"📤 被引用({len(f.imported_by)}): {links}{more}")
        if f.refs:
            c_cnt = len({r.ref_id for r in f.refs if r.status == "custom"})
            b_cnt = len({r.ref_id for r in f.refs if r.status == "base"})
            m_cnt = len({r.ref_id for r in f.refs if r.status == "missing"})
            dep_parts.append(f"🧩 物编/区域: 自定义 {c_cnt} · 原版 {b_cnt}" + (f" · <span style='color:#EF4444;'>悬空 {m_cnt}</span>" if m_cnt else ""))
        self.lbl_mod_deps.setText("  |  ".join(dep_parts) if dep_parts else f"<span style='color:#94A3B8;'>路径: {f.rel_path}（无内部模块依赖）</span>")

        # 2. 更新层级 AST 符号大纲 / Markdown 文档目录树
        self.sym_tree.clear()
        if f.ext == ".md":
            for s in f.symbols:
                lvl = int(s.signature[1:]) if s.signature.startswith("H") and s.signature[1:].isdigit() else 1
                indent = "  " * max(0, lvl - 1)
                prefix = "📌 " if lvl == 1 else ("▸ " if lvl == 2 else "· ")
                it = QTreeWidgetItem([f"{indent}{prefix}{s.name}", str(s.line_no), s.signature])
                it.setData(0, Qt.ItemDataRole.UserRole, s.line_no)
                it.setData(0, Qt.ItemDataRole.UserRole + 1, s.name)
                if lvl == 1:
                    f_b = it.font(0)
                    f_b.setBold(True)
                    it.setFont(0, f_b)
                    it.setForeground(0, QColor("#38BDF8"))
                self.sym_tree.addTopLevelItem(it)
            self.lbl_sym_title.setText(f"📑 文档目录 ({len(f.symbols)} 个标题)")
        else:
            class_nodes: Dict[str, QTreeWidgetItem] = {}
            cls_cnt = 0
            fn_cnt = 0
            for s in f.symbols:
                sig_doc = f"{s.signature}  {s.doc}".strip()
                if s.kind == "class":
                    cls_cnt += 1
                    it = QTreeWidgetItem([f"🔷 {s.name}", str(s.line_no), s.doc])
                    it.setData(0, Qt.ItemDataRole.UserRole, s.line_no)
                    it.setForeground(0, QColor("#38BDF8"))
                    self.sym_tree.addTopLevelItem(it)
                    class_nodes[s.name] = it
                    it.setExpanded(True)
                elif s.kind == "method" and s.parent_class in class_nodes:
                    fn_cnt += 1
                    it = QTreeWidgetItem([f"🔹 {s.name}", str(s.line_no), sig_doc])
                    it.setData(0, Qt.ItemDataRole.UserRole, s.line_no)
                    it.setForeground(0, QColor("#C084FC"))
                    class_nodes[s.parent_class].addChild(it)
                else:
                    fn_cnt += 1
                    it = QTreeWidgetItem([f"⚡ {s.name}", str(s.line_no), sig_doc])
                    it.setData(0, Qt.ItemDataRole.UserRole, s.line_no)
                    it.setForeground(0, QColor("#34D399"))
                    self.sym_tree.addTopLevelItem(it)
            self.lbl_sym_title.setText(f"🧭 符号大纲 ({cls_cnt} 类 · {fn_cnt} 函数/方法)")

        # 3. 填充预览区（.md 自动渲染阅读模式，非 .py 关闭 Python 高亮）
        try:
            text = f.path.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            text = f"# 读取失败: {exc}"

        self._highlighter.enabled = f.ext == ".py"
        runtime_hints = _runtime_compatibility_hints(text)
        if runtime_hints:
            self.lbl_runtime_hint.setText("兼容性提示: " + " / ".join(runtime_hints))
            self.lbl_runtime_hint.setVisible(True)
        else:
            self.lbl_runtime_hint.clear()
            self.lbl_runtime_hint.setVisible(False)
        self.code_view.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth
            if f.ext in (".md", ".txt")
            else QPlainTextEdit.LineWrapMode.NoWrap
        )
        self.code_view.setPlainText(text)
        self.lbl_file_info.setText(f"📄 {f.rel_path}")

        if f.ext == ".md":
            self.md_view.setMarkdown(text)
            self.btn_toggle_md.setVisible(True)
            self._apply_md_view_mode()
        else:
            self.btn_toggle_md.setVisible(False)
            self.preview_stack.setCurrentWidget(self.code_view)

        self._highlight_code_line(f.syntax_error_line if f.syntax_error else self._current_line)

        if self.chk_only_cur_file.isChecked():
            self._refresh_ref_tree()

    def _apply_md_view_mode(self) -> None:
        if self._md_render_mode:
            self.preview_stack.setCurrentWidget(self.md_view)
            self.btn_toggle_md.setText("📝 查看源码")
        else:
            self.preview_stack.setCurrentWidget(self.code_view)
            self.btn_toggle_md.setText("📖 渲染预览")

    def _on_toggle_md_mode(self) -> None:
        self._md_render_mode = not self._md_render_mode
        self._apply_md_view_mode()
        if not self._md_render_mode:
            self._highlight_code_line(self._current_line)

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
        act_reveal_dir = None
        rel = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        dir_rel = item.data(0, Qt.ItemDataRole.UserRole + 1) if item else None
        if rel and rel in self._file_map:
            act_open = menu.addAction("🚀 用外部编辑器打开")
            act_reveal = menu.addAction("📂 在资源管理器中显示")
        elif dir_rel and self._report is not None:
            act_reveal_dir = menu.addAction("📂 在资源管理器中打开文件夹")

        picked = menu.exec(self.file_tree.viewport().mapToGlobal(pos))
        if picked == act_new:
            self._on_new_module()
        elif picked is not None and picked == act_open and rel in self._file_map:
            ok, msg = open_in_external_editor(self._file_map[rel].path, 1)
            self.on_log("OK" if ok else "WARN", msg)
        elif picked is not None and picked == act_reveal and rel in self._file_map:
            subprocess.Popen(["explorer", "/select,", str(self._file_map[rel].path)])
        elif picked is not None and picked == act_reveal_dir and self._report is not None:
            target_dir = self._report.project_dir / str(dir_rel)
            if target_dir.is_dir():
                subprocess.Popen(["explorer", str(target_dir)])

    def _on_symbol_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        ln = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(ln, int):
            self._current_line = max(1, ln)
            if self._current_file is not None and self._current_file.ext == ".md" and self._md_render_mode:
                heading_txt = str(item.data(0, Qt.ItemDataRole.UserRole + 1) or "")
                if heading_txt:
                    self.md_view.moveCursor(QTextCursor.MoveOperation.Start)
                    self.md_view.find(heading_txt)
                    self.md_view.ensureCursorVisible()
            else:
                self._highlight_code_line(ln)

    def _on_symbol_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        if self._current_file is None:
            return
        ln = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(ln, int):
            ok, msg = open_in_external_editor(self._current_file.path, ln)
            self.on_log("OK" if ok else "WARN", msg)

    def _get_selected_ref(self) -> Optional[Tuple[str, CodeRefItem]]:
        item = self.ref_tree.currentItem()
        if item is None:
            return None
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(payload, tuple) and len(payload) == 2:
            return payload[0], payload[1]
        return None

    def _on_ref_item_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not (isinstance(payload, tuple) and len(payload) == 2):
            return
        kind, ref = payload
        if kind == "ref":
            self._focus_file_in_tree(ref.file_rel, ref.line_no)

    def _on_ref_item_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not (isinstance(payload, tuple) and len(payload) == 2):
            return
        kind, ref = payload
        if kind == "group" and ref.kind == "object" and ref.status == "custom" and self.on_jump_to_object is not None:
            self.on_jump_to_object(ref.category, ref.ref_id)
        elif kind == "ref":
            self._focus_file_in_tree(ref.file_rel, ref.line_no)
            if ref.file_rel in self._file_map:
                ok, msg = open_in_external_editor(self._file_map[ref.file_rel].path, ref.line_no)
                self.on_log("OK" if ok else "WARN", msg)

    def _on_ref_context_menu(self, pos) -> None:
        item = self.ref_tree.itemAt(pos)
        if item is None:
            return
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not (isinstance(payload, tuple) and len(payload) == 2):
            return
        _kind, ref = payload
        menu = QMenu(self)
        act_jump = menu.addAction(f"🧩 在物编编辑器中查看 {ref.ref_id}") if (ref.kind == "object" and ref.status == "custom") else None
        act_ignore = menu.addAction(f"🙈 忽略「{ref.ref_id}」（不再显示/报悬空）")
        picked = menu.exec(self.ref_tree.viewport().mapToGlobal(pos))
        if picked is None:
            return
        if picked == act_jump and self.on_jump_to_object is not None:
            self.on_jump_to_object(ref.category, ref.ref_id)
        elif picked == act_ignore:
            cfg = self.get_cfg()
            if cfg.project_dir and cfg.project_path.is_dir():
                ignored = load_ignored_ref_ids(cfg.project_path)
                ignored.add(ref.ref_id)
                save_ignored_ref_ids(cfg.project_path, ignored)
                self.on_log("INFO", f"已忽略引用 ID: {ref.ref_id}（可随时点右下角「恢复忽略」还原）。")
                self.reload(force=True)

    def _on_restore_ignored_ids(self) -> None:
        cfg = self.get_cfg()
        if not cfg.project_dir or not cfg.project_path.is_dir():
            return
        save_ignored_ref_ids(cfg.project_path, set())
        self.on_log("OK", "已清空忽略列表并重新扫描。")
        self.reload(force=True)

    def _on_jump_selected_ref_to_object(self) -> None:
        sel = self._get_selected_ref()
        if sel is None:
            QMessageBox.information(self, "提示", "请先在右侧引用列表中选中一条物编引用。")
            return
        _kind, ref = sel
        if ref.kind != "object":
            QMessageBox.information(self, "提示", f"「{ref.ref_id}」是地图区域引用，不是物编 ID。")
            return
        if ref.status != "custom":
            QMessageBox.information(
                self,
                "提示",
                f"「{ref.ref_id}」当前为「{ref.display_name}」，不是地图自定义物编。",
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
        self._focus_file_in_tree(rel, 1)
