# -*- coding: utf-8 -*-
"""
qt_ui/blueprint_custom_node_dialog.py — UE5 风格自定义蓝图节点可视化编辑器 & Python 函数一键导入器
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..blueprint.catalog import custom_node_spec_to_def, import_python_function_as_custom_node
from ..blueprint.schema import COMMENT_COLOR_PRESETS, VAR_TYPE_CHOICES

_PIN_TYPE_KEYS = [k for k, _ in VAR_TYPE_CHOICES]


class CustomNodeEditorDialog(QDialog):
    """创建 / 编辑自定义蓝图节点（支持任意输入输出引脚、导入语句与 Python 代码体）。"""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        initial_spec: Optional[Dict[str, Any]] = None,
        project_root: Optional[Path] = None,
        highlighter_cls=None,
    ) -> None:
        super().__init__(parent)
        self._project_root = project_root
        self.result_spec: Optional[Dict[str, Any]] = None
        self.setWindowTitle("🧩 自定义蓝图节点编辑器")
        self.resize(760, 720)

        root = QVBoxLayout(self)
        root.setSpacing(8)

        # 顶部快捷导入条
        top_bar = QHBoxLayout()
        lbl_tip = QLabel("自定义节点会保存到项目 `custom_nodes.json`，可像内置/魔兽节点一样无限复用与编译。")
        lbl_tip.setObjectName("Muted")
        btn_imp_file = QPushButton("📂 从项目 .py 函数导入")
        btn_imp_file.clicked.connect(self._import_from_py_file)
        btn_imp_paste = QPushButton("📋 粘贴 def 函数导入")
        btn_imp_paste.clicked.connect(self._import_from_paste)
        top_bar.addWidget(lbl_tip, 1)
        top_bar.addWidget(btn_imp_file)
        top_bar.addWidget(btn_imp_paste)
        root.addLayout(top_bar)

        # 基础属性表单
        form = QFormLayout()
        form.setSpacing(6)
        self.title_edit = QLineEdit("自定义动作")
        self.id_edit = QLineEdit("custom_my_action")
        self.desc_edit = QLineEdit("执行自定义 Python 逻辑")

        mode_row = QHBoxLayout()
        self.chk_pure = QCheckBox("纯数据节点（无执行流箭头，作为表达式/查询节点）")
        self.color_combo = QComboBox()
        self.color_combo.addItem("洋红 (默认)", "#DB2777")
        for cname, chex in COMMENT_COLOR_PRESETS:
            self.color_combo.addItem(cname, chex)
        mode_row.addWidget(self.chk_pure, 1)
        mode_row.addWidget(QLabel("标题色:"))
        mode_row.addWidget(self.color_combo)

        form.addRow("节点标题", self.title_edit)
        form.addRow("节点 ID", self.id_edit)
        form.addRow("节点说明", self.desc_edit)
        form.addRow("节点模式", mode_row)
        root.addLayout(form)

        # 输入 / 输出引脚表（左右并排）
        pins_row = QHBoxLayout()
        pins_row.setSpacing(10)

        # 输入引脚区
        in_box = QVBoxLayout()
        in_hdr = QHBoxLayout()
        in_hdr.addWidget(QLabel("输入引脚（代码里可直接用引脚名作变量）"))
        btn_add_in = QPushButton("➕ 添加")
        btn_add_in.clicked.connect(lambda: self._add_pin_row(self.in_table, f"arg{self.in_table.rowCount()}", "参数", "any", ""))
        btn_del_in = QPushButton("➖ 删除")
        btn_del_in.clicked.connect(lambda: self._del_selected_row(self.in_table))
        in_hdr.addWidget(btn_add_in)
        in_hdr.addWidget(btn_del_in)
        in_box.addLayout(in_hdr)

        self.in_table = QTableWidget(0, 4)
        self.in_table.setHorizontalHeaderLabels(["变量名", "显示标签", "类型", "默认值"])
        self.in_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.in_table.setMaximumHeight(175)
        in_box.addWidget(self.in_table)
        pins_row.addLayout(in_box, 1)

        # 输出引脚区
        out_box = QVBoxLayout()
        out_hdr = QHBoxLayout()
        out_hdr.addWidget(QLabel("输出引脚（给同名变量赋值即输出）"))
        btn_add_out = QPushButton("➕ 添加")
        btn_add_out.clicked.connect(lambda: self._add_pin_row(self.out_table, f"out{self.out_table.rowCount()}", "输出", "any", None))
        btn_del_out = QPushButton("➖ 删除")
        btn_del_out.clicked.connect(lambda: self._del_selected_row(self.out_table))
        out_hdr.addWidget(btn_add_out)
        out_hdr.addWidget(btn_del_out)
        out_box.addLayout(out_hdr)

        self.out_table = QTableWidget(0, 3)
        self.out_table.setHorizontalHeaderLabels(["变量名", "显示标签", "类型"])
        self.out_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.out_table.setMaximumHeight(175)
        out_box.addWidget(self.out_table)
        pins_row.addLayout(out_box, 1)

        root.addLayout(pins_row)

        # 导入语句
        root.addWidget(QLabel("模块导入（每行一条，可选，如 `from core import Unit, Effect`）"))
        self.imports_edit = QPlainTextEdit()
        self.imports_edit.setFont(QFont("Consolas", 9))
        self.imports_edit.setMaximumHeight(68)
        self.imports_edit.setPlaceholderText("from core import Unit, log_info")
        root.addWidget(self.imports_edit)

        # Python 代码体
        root.addWidget(QLabel("Python 实现代码（直接读取输入引脚变量，给输出引脚变量赋值）"))
        self.code_edit = QPlainTextEdit()
        self.code_edit.setFont(QFont("Consolas", 10))
        self.code_edit.setMinimumHeight(170)
        self.code_edit.setStyleSheet(
            "QPlainTextEdit { background: #0B101B; color: #E2E8F0; border: 1px solid #334155; border-radius: 6px; padding: 6px; }"
        )
        if highlighter_cls is not None:
            self._hl = highlighter_cls(self.code_edit.document())
        root.addWidget(self.code_edit, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

        if initial_spec is not None:
            self._load_spec(initial_spec)
        else:
            # 给一个清晰易懂的默认示例
            self._load_spec({
                "node_type": "custom_bonus_gold",
                "title": "暴击发双倍赏金",
                "description": "给目标玩家发放 base_gold * mult 金币并输出总额",
                "pure": False,
                "color": "#DB2777",
                "imports": [],
                "inputs": [
                    {"name": "player", "label": "目标玩家", "pin_type": "player", "default": None},
                    {"name": "base_gold", "label": "基础金币", "pin_type": "int", "default": 100},
                    {"name": "mult", "label": "倍率", "pin_type": "float", "default": 2.0},
                ],
                "outputs": [
                    {"name": "total", "label": "实发金币", "pin_type": "int"},
                ],
                "code": "total = int(base_gold * mult)\nif player is not None:\n    player.add_gold(total)",
            })

    def _add_pin_row(
        self,
        table: QTableWidget,
        name: str,
        label: str,
        pin_type: str,
        default: Any,
    ) -> None:
        r = table.rowCount()
        table.insertRow(r)
        table.setItem(r, 0, QTableWidgetItem(str(name)))
        table.setItem(r, 1, QTableWidgetItem(str(label)))
        cb = QComboBox()
        for k, lbl in VAR_TYPE_CHOICES:
            cb.addItem(k, k)
        idx = cb.findData(pin_type)
        if idx >= 0:
            cb.setCurrentIndex(idx)
        table.setCellWidget(r, 2, cb)
        if table.columnCount() >= 4:
            def_text = "" if default is None else str(default)
            table.setItem(r, 3, QTableWidgetItem(def_text))

    def _del_selected_row(self, table: QTableWidget) -> None:
        row = table.currentRow()
        if row >= 0:
            table.removeRow(row)

    def _load_spec(self, spec: Dict[str, Any]) -> None:
        self.title_edit.setText(str(spec.get("title") or ""))
        self.id_edit.setText(str(spec.get("node_type") or "custom_node"))
        self.desc_edit.setText(str(spec.get("description") or ""))
        self.chk_pure.setChecked(bool(spec.get("pure", False)))
        cidx = self.color_combo.findData(str(spec.get("color") or "#DB2777"))
        if cidx >= 0:
            self.color_combo.setCurrentIndex(cidx)

        self.in_table.setRowCount(0)
        for p in spec.get("inputs") or []:
            self._add_pin_row(
                self.in_table,
                p.get("name", "arg"),
                p.get("label", p.get("name", "arg")),
                p.get("pin_type", "any"),
                p.get("default"),
            )
        self.out_table.setRowCount(0)
        for p in spec.get("outputs") or []:
            self._add_pin_row(
                self.out_table,
                p.get("name", "result"),
                p.get("label", p.get("name", "result")),
                p.get("pin_type", "any"),
                None,
            )
        self.imports_edit.setPlainText("\n".join(spec.get("imports") or []))
        self.code_edit.setPlainText(str(spec.get("code") or ""))

    def _import_from_py_file(self) -> None:
        start_dir = str(self._project_root) if self._project_root and self._project_root.is_dir() else ""
        file_path, _ = QFileDialog.getOpenFileName(self, "选择项目 Python 文件", start_dir, "Python Files (*.py)")
        if not file_path:
            return
        p = Path(file_path)
        try:
            src = p.read_text(encoding="utf-8")
            tree = ast.parse(src)
        except Exception as exc:
            QMessageBox.warning(self, "解析失败", f"无法解析该 Python 文件：\n{exc}")
            return
        fn_names = [n.name for n in tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]
        if not fn_names:
            QMessageBox.information(self, "未找到函数", "该文件顶层没有可导入的公开函数 (`def ...`)。")
            return
        chosen, ok = QInputDialog.getItem(self, "选择要导入的函数", "函数列表：", fn_names, 0, False)
        if not ok or not chosen:
            return

        # 推断项目相对模块导入路径
        mod_path = p.stem
        if self._project_root is not None:
            for base in (self._project_root / "src", self._project_root):
                try:
                    rel = p.resolve().relative_to(base.resolve())
                    parts = list(rel.with_suffix("").parts)
                    if parts and parts[-1] == "__init__":
                        parts.pop()
                    if parts and all(part.isidentifier() for part in parts):
                        mod_path = ".".join(parts)
                        break
                except Exception:
                    continue

        spec = import_python_function_as_custom_node(src, module_import_path=mod_path, func_name=chosen)
        if spec is None:
            QMessageBox.warning(self, "导入失败", "未能从所选函数生成自定义节点。")
            return
        self._load_spec(spec)

    def _import_from_paste(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("粘贴 Python 函数定义 (def ...)")
        dlg.resize(520, 320)
        lay = QVBoxLayout(dlg)
        ed = QPlainTextEdit()
        ed.setFont(QFont("Consolas", 9))
        ed.setPlaceholderText("def calc_crit_damage(base: float = 100.0, rate: float = 2.0) -> float:\n    '''计算暴击伤害'''\n    return base * rate")
        lay.addWidget(ed, 1)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        spec = import_python_function_as_custom_node(ed.toPlainText())
        if spec is None:
            QMessageBox.warning(self, "解析失败", "未找到合法的顶层 `def` 函数定义，请检查 Python 语法。")
            return
        self._load_spec(spec)

    def _collect_pins(self, table: QTableWidget, *, has_default: bool) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for r in range(table.rowCount()):
            n_it = table.item(r, 0)
            l_it = table.item(r, 1)
            cb = table.cellWidget(r, 2)
            pname = (n_it.text() if n_it else "").strip()
            if not pname:
                continue
            plabel = (l_it.text() if l_it else "").strip() or pname
            ptype = str(cb.currentData() or "any") if isinstance(cb, QComboBox) else "any"
            entry: Dict[str, Any] = {"name": pname, "label": plabel, "pin_type": ptype}
            if has_default:
                d_it = table.item(r, 3)
                raw_d = (d_it.text() if d_it else "").strip()
                if raw_d == "":
                    entry["default"] = None
                elif ptype == "int":
                    try:
                        entry["default"] = int(float(raw_d))
                    except ValueError:
                        entry["default"] = 0
                elif ptype == "float":
                    try:
                        entry["default"] = float(raw_d)
                    except ValueError:
                        entry["default"] = 0.0
                elif ptype == "bool":
                    entry["default"] = raw_d.lower() in ("1", "true", "yes", "on")
                else:
                    entry["default"] = raw_d
            out.append(entry)
        return out

    def _on_save(self) -> None:
        code_txt = self.code_edit.toPlainText().strip() or "pass"
        # 语法预检：包装在函数体内做 AST 验证
        check_src = "def _check():\n" + "\n".join(f"    {ln}" for ln in code_txt.splitlines())
        try:
            ast.parse(check_src)
        except SyntaxError as exc:
            QMessageBox.warning(self, "Python 代码语法错误", f"第 {max(1, (exc.lineno or 2) - 1)} 行语法有误：\n{exc.msg}")
            return

        imports = [ln.strip() for ln in self.imports_edit.toPlainText().splitlines() if ln.strip()]
        for imp in imports:
            try:
                ast.parse(imp)
            except SyntaxError as exc:
                QMessageBox.warning(self, "导入语句语法错误", f"`{imp}` 语法错误：\n{exc.msg}")
                return

        raw_spec = {
            "node_type": self.id_edit.text().strip() or "custom_node",
            "title": self.title_edit.text().strip() or "自定义节点",
            "description": self.desc_edit.text().strip(),
            "pure": self.chk_pure.isChecked(),
            "color": str(self.color_combo.currentData() or "#DB2777"),
            "imports": imports,
            "inputs": self._collect_pins(self.in_table, has_default=True),
            "outputs": self._collect_pins(self.out_table, has_default=False),
            "code": code_txt,
        }
        _, _, norm = custom_node_spec_to_def(raw_spec)
        self.result_spec = norm
        self.accept()
