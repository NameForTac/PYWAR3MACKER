from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
    QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)
from PySide6.QtGui import QColor

from ..core.map_health_auditor import audit_project_health

GROUPS = dict(texture="未压缩大贴图", missing="缺失引用", model="超大模型", desync="Desync 风险")
LEVELS = dict(critical="高危", warning="警告", info="提示")
COLORS = dict(critical="#ff8089", warning="#ffc76d", info="#75caff")


class _Signals(QObject):
    done = Signal(dict)
    failed = Signal(str)


class _Scan(QRunnable):
    def __init__(self, project):
        super().__init__()
        self.project = project
        self.signals = _Signals()

    def run(self):
        try:
            report = audit_project_health(self.project)
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        else:
            self.signals.done.emit(report)


def markdown_report(report):
    savings = report["savings"]
    lines = ["# 地图发布体检", "", f"健康评分 **{report['score']} / 100**",
             " · ".join(f"{LEVELS[k]} {v}" for k, v in report["counts"].items()),
             "", f"预计节省 {savings['estimated_saved_bytes']} B（{savings['estimated_saved_percent']}%）",
             f"已有 DDS 对应源文件 {savings['paired_source_bytes']} B",
             savings["assumption"], f"执行命令 `{savings['command']}`"]
    for key, title in GROUPS.items():
        lines.extend(["", f"## {title}（{report['categories'].get(key, 0)}）"])
        for f in report["findings"]:
            if f["category"] == key:
                location = f["path"] + (f":{f['line']}" if f["line"] else "")
                lines.append(f"- **{LEVELS[f['severity']]}** `{location}` {f['message']}。{f['suggestion']}")
    return "\n".join(lines) + "\n"


class MapHealthDialog(QDialog):
    def __init__(self, project_dir, parent=None, *, report=None, bake=None):
        super().__init__(parent)
        self.report = None
        self.setWindowTitle("地图发布体检台")
        self.resize(1080, 640)
        self.setStyleSheet("""
            QDialog, QTableWidget {background:#101722; color:#dee7f4}
            QLabel {color:#cbd9ed}
            QLabel[card="true"] {background:#1d2a3c; border-radius:10px; padding:16px; font-size:15px}
            QHeaderView::section, QPushButton, QComboBox {background:#253750; color:#e1efff;
                border:0; padding:9px; border-radius:4px}
            QPushButton:hover {background:#36567c}
            QPushButton:disabled {color:#8290a3}
            QTableWidget {gridline-color:#243145; selection-background-color:#284563}
        """)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.score = QLabel("检查中…")
        self.score.setStyleSheet("background:#153d43;color:#70ead8;padding:16px;border-radius:12px;font-size:21px")
        top.addWidget(self.score)
        self.cards = {}
        for key, title in GROUPS.items():
            card = QLabel(title)
            card.setProperty("card", True)
            self.cards[key] = card
            top.addWidget(card, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.level = QComboBox()
        self.level.addItem("全部级别", "")
        for key, label in LEVELS.items():
            self.level.addItem(label, key)
        bar.addWidget(self.level)
        bar.addStretch()
        if bake:
            button = QPushButton("打开 BC7 烘焙")
            button.clicked.connect(lambda: bake(self, project_dir))
            bar.addWidget(button)
        diff = QPushButton("联机 Desync 对比")
        diff.clicked.connect(self._diff)
        bar.addWidget(diff)
        self.export = QPushButton("导出 Markdown 报告")
        self.export.setEnabled(False)
        self.export.clicked.connect(self._export)
        bar.addWidget(self.export)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["级别", "分类", "文件 / 行号", "发现", "修复建议"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        for i in range(2, 5):
            self.table.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch)
        layout.addWidget(self.table)
        self.level.currentIndexChanged.connect(self._filter)
        if report is not None:
            self._display(report)
        else:
            scan = _Scan(project_dir)
            scan.signals.done.connect(self._display)
            scan.signals.failed.connect(self._failed)
            QThreadPool.globalInstance().start(scan)

    @Slot(str)
    def _failed(self, error):
        self.score.setText("检查失败")
        self.summary.setText(error)

    @Slot(dict)
    def _display(self, report):
        self.report = report
        self.score.setText(f"{report['score']} / 100")
        savings = report["savings"]
        for key, card in self.cards.items():
            label = f"{GROUPS[key]}\n{report['categories'].get(key, 0)} 项"
            if key == "texture":
                label += f" · 预计省 {savings['estimated_saved_percent']}%"
            card.setText(label)
        self.summary.setText(
            f"预计节省 {savings['estimated_saved_bytes']:,} B，已有 DDS 对应源文件 "
            f"{savings['paired_source_bytes']:,} B。{savings['assumption']}。")
        self.table.setRowCount(len(report["findings"]))
        for row, f in enumerate(report["findings"]):
            location = f["path"] + (f":{f['line']}" if f["line"] else "")
            message = f["message"] + (f" ({f['size_bytes'] / 2**20:.2f} MiB)" if f["size_bytes"] else "")
            for col, value in enumerate((LEVELS[f["severity"]], GROUPS[f["category"]],
                                         location, message, f["suggestion"])):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if not col:
                    item.setForeground(QColor(COLORS[f["severity"]]))
                self.table.setItem(row, col, item)
        self.table.resizeRowsToContents()
        self.export.setEnabled(True)
        self._filter()

    def _filter(self):
        level = self.level.currentData()
        if self.report:
            for row, f in enumerate(self.report["findings"]):
                self.table.setRowHidden(row, bool(level) and level != f["severity"])

    def _diff(self):
        from .desync_diff_dialog import QtDesyncDiffDialog
        dialog = QtDesyncDiffDialog(self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.open()

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "导出体检报告", "map-health.md", "Markdown (*.md)")
        if path:
            try:
                Path(path).write_text(markdown_report(self.report), encoding="utf-8")
            except OSError as exc:
                QMessageBox.warning(self, "导出失败", str(exc))
