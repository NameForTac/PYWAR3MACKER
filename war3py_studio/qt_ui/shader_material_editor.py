"""HLSL source editing and asynchronous MMRS cooking."""
import re
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal, QSize, Slot, QEventLoop, QEvent
from PySide6.QtGui import (QFontDatabase, QPainter, QSyntaxHighlighter,
                           QTextCharFormat, QTextFormat, QShortcut)
from PySide6.QtWidgets import (QApplication, QWidget, QPlainTextEdit, QTextEdit, QVBoxLayout,
                               QHBoxLayout, QComboBox, QPushButton, QFileDialog,
                               QTabWidget, QSplitter, QTableWidget, QTableWidgetItem,
                               QAbstractItemView, QMessageBox, QMenu, QLabel, QCheckBox)

from .theme import get_workbench_paint_palette
from .asset_pbr_browser_widget import PBR, ParameterPanel


class _SourceWriter(QThread):
    def __init__(self, path, source):
        super().__init__()
        self.path, self.source = path, source
        self.error = None

    def run(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(self.source, encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            self.error = exc


class HlslSyntaxHighlighter(QSyntaxHighlighter):
    tokens = re.compile(
        r'(?P<comment>//.*|/\*.*?(?:\*/|$))|(?P<string>"(?:\\.|[^"\\])*")|'
        r'(?P<directive>#\s*\w+|@mmr_\w+)|'
        r'(?P<keyword>\b(?:cbuffer|struct|register|static|const|uniform|inout|in|out|'
        r'(?:float|half|int|uint|bool)[1-4]?(?:x[1-4])?|Texture\w+|SamplerState|'
        r'return|if|else|for|while|discard|void|break|switch|case|normalize|lerp|mul|dot|saturate)\b)|'
        r'(?P<semantic>\b(?:SV_\w+|(?:TEXCOORD|NORMAL|POSITION|COLOR|TANGENT)\d*)\b)|'
        r'(?P<number>(?<!\w)(?:0x[\da-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)[fFuU]?)')
    def __init__(self, document):
        super().__init__(document)
        self.colors = get_workbench_paint_palette(QApplication.palette())

    def highlightBlock(self, text):
        self.setCurrentBlockState(0)
        # Qt indexes text in UTF-16 units.
        offsets = [0]
        for ch in text:
            offsets.append(offsets[-1] + 1 + (ord(ch) > 65535))

        def mark(a, b, kind):
            self.setFormat(offsets[a], offsets[b] - offsets[a], self.colors[kind])

        start = 0
        if self.previousBlockState() == 1:
            end = text.find("*/")
            start = len(text) if end < 0 else end + 2
            mark(0, start, "comment")
            if end < 0:
                self.setCurrentBlockState(1)
        for match in self.tokens.finditer(text, start):
            mark(*match.span(), match.lastgroup)
            if match[0].startswith("/*") and not match[0].endswith("*/"):
                self.setCurrentBlockState(1)
        for match in re.finditer(r"@mmr_\w+", text):
            mark(*match.span(), "directive")


class LineNumberArea(QWidget):
    def paintEvent(self, event):
        editor = self.parent()
        painter = QPainter(self)
        colors = editor.highlighter.colors
        painter.fillRect(event.rect(), colors["row"])
        block = editor.firstVisibleBlock()
        while block.isValid():
            y = int(editor.blockBoundingGeometry(block).translated(editor.contentOffset()).top())
            if y > event.rect().bottom():
                break
            painter.setPen(colors["orange" if block == editor.textCursor().block() else "muted"])
            painter.drawText(0, y, self.width()-8, editor.fontMetrics().height(),
                             Qt.AlignRight, str(block.blockNumber()+1))
            block = block.next()


class HlslCodeEditor(QPlainTextEdit):
    compile_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.setObjectName("hlslCode")
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.area = LineNumberArea(self)
        self.highlighter = HlslSyntaxHighlighter(self.document())
        self.blockCountChanged.connect(self._layout)
        self.updateRequest.connect(lambda *_: self.area.update())
        self.cursorPositionChanged.connect(self._highlight)
        QShortcut("Ctrl+B", self, activated=self.compile_requested.emit,
                  context=Qt.WidgetWithChildrenShortcut)
        self._layout()
        self._refresh_colors()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "highlighter"):
            self._refresh_colors()

    def _refresh_colors(self):
        self.highlighter.colors = get_workbench_paint_palette(self.palette())
        self.highlighter.rehighlight()
        self._highlight()

    def _layout(self):
        width = self.fontMetrics().horizontalAdvance("9") * max(3, len(str(self.blockCount()))) + 16
        self.setViewportMargins(width, 0, 0, 0)
        self.area.setGeometry(0, 0, width, self.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Tab and not event.modifiers():
            self.insertPlainText("    ")
        else:
            super().keyPressEvent(event)

    def _highlight(self):
        sel = QTextEdit.ExtraSelection()
        sel.format = QTextCharFormat()
        sel.format.setBackground(self.highlighter.colors["line"])
        sel.format.setProperty(QTextFormat.FullWidthSelection, True)
        sel.cursor = self.textCursor()
        sel.cursor.clearSelection()
        self.setExtraSelections([sel])
        self.area.update()


def field(obj, name, default=None):
    return obj.get(name, default) if isinstance(obj, dict) else getattr(obj, name, default)


def properties(ref):
    """Yield name, kind, default, byte offset or texture slot."""
    seen = set()
    for group, kind in (("properties", "float"), ("props", "float"), ("floats", "float"),
                        ("vec4s", "vec4"), ("colors", "color"), ("textures", "texture")):
        values = field(ref, group, ()) or ()
        for key, spec in (values.items() if isinstance(values, dict) else enumerate(values)):
            name = str(field(spec, "name", spec if isinstance(key, int) else key))
            if name in seen:
                continue
            seen.add(name)
            if field(spec, "byte_size", 0) == 16:
                kind = "color" if "color" in name.lower() else "vec4"
            elif group == "properties":
                kind = "float"
            typ = str(field(spec, "type", field(spec, "kind", kind))).lower()
            default = field(spec, "default", field(spec, "default_val", spec))
            if typ == "float" and group == "properties" and isinstance(default, (list, tuple)):
                default = default[0] if default else 0.
            if typ.startswith("tex"):
                yield name, "texture", field(spec, "default", ""), field(spec, "bind_point", key)
            else:
                yield name, typ, default, field(spec, "byte_offset", "—")


class ShaderCookWorker(QObject):
    done = Signal(object, str)

    def __init__(self, service, source, path, out):
        super().__init__()
        self.args = service, source, path, out

    @Slot()
    def run(self):
        service, source, path, out = self.args
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            if path:
                result = service.cook_hlsl(path, out, include_dirs=(path.parent,))
            else:
                result = service.cook_source_temp(source, out, shader_name=out.with_suffix(".hlsl").name,
                                                  include_dirs=(out.parent,))
            self.done.emit(result, "")
        except Exception as exc:
            self.done.emit(None, str(exc))


def table(headers):
    view = QTableWidget(0, len(headers))
    view.setHorizontalHeaderLabels(headers)
    view.setEditTriggers(QAbstractItemView.NoEditTriggers)
    view.verticalHeader().hide()
    view.horizontalHeader().setStretchLastSection(True)
    return view


def append_row(view, values):
    index = view.rowCount()
    view.insertRow(index)
    for i, value in enumerate(values):
        cell = QTableWidgetItem(str(value))
        cell.setToolTip(str(value))
        view.setItem(index, i, cell)


class ShaderMaterialEditorWidget(QWidget):
    bc7_requested = Signal()
    pbr_pushed = Signal(dict)
    sig_shader_cooked = Signal(str, str, bytes, object)
    sig_log = Signal(str, str)

    def __init__(self, tools_dir, project_dir, parent=None):
        super().__init__(parent)
        self.setObjectName("shaderEditor")
        from war3py_studio.core.render_scene_doc import ShaderCookService, BUILTIN_HLSL_TEMPLATES
        self.service = ShaderCookService(tools_dir)
        self.folder = Path(project_dir) / "resource" / "shaders"
        self.path = self.thread_job = None
        self.shader_id = ""
        self._saving = False
        self.closed = False
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.target = QComboBox()
        self.target.setMinimumContentsLength(6)
        self.target.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for label, callback in [("打开", self.open_file), ("模板", None), ("保存 .hlsl", self.save)]:
            btn = QPushButton(label)
            bar.addWidget(btn)
            if callback:
                btn.clicked.connect(callback)
            else:
                menu = QMenu(btn)
                for key, source in BUILTIN_HLSL_TEMPLATES.items():
                    menu.addAction(str(key).replace("_", " ").title().replace("Pbr", "PBR"),
                                   lambda checked=False, s=source: self.replace(s, None))
                btn.setMenu(menu)
        self.auto_cook_on_save = QCheckBox("保存即离线编译 .mmrs")
        self.auto_cook_on_save.setChecked(True)
        bar.addWidget(self.auto_cook_on_save)
        bar.addWidget(QLabel("Shader ID"))
        bar.addWidget(self.target, 1)
        self.compile_btn = QPushButton("⚡ 离线 AOT 编译 (.mmrs) & 实机热重载 (Ctrl+B)")
        self.compile_btn.clicked.connect(self.compile)
        layout.addWidget(self.compile_btn)
        split = QSplitter(Qt.Vertical)
        layout.addWidget(split, 1)
        self.editor = HlslCodeEditor()
        self.editor.compile_requested.connect(self.compile)
        split.addWidget(self.editor)
        self.tabs = QTabWidget()
        split.addWidget(self.tabs)
        logs = QSplitter(Qt.Vertical)
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(2000)
        self.errors = table(["行", "诊断 · 点击定位"])
        self.errors.setColumnWidth(0, 54)
        self.errors.cellClicked.connect(self.jump)
        logs.addWidget(self.log)
        logs.addWidget(self.errors)
        self.tabs.addTab(logs, "编译日志 / 诊断")
        self.reflection = table(["属性", "类型", "偏移 / 槽", "默认值"])
        self.tabs.addTab(self.reflection, "MMRS02 反射")
        presets = QWidget()
        preset_layout = QVBoxLayout(presets)
        self.pbr_panel = ParameterPanel(PBR)
        preset_layout.addWidget(self.pbr_panel)
        actions = QHBoxLayout()
        bake = QPushButton("烘焙 BC7（资产目录）")
        bake.clicked.connect(self.bc7_requested.emit)
        actions.addWidget(bake)
        push = QPushButton("热推选中材质")
        push.clicked.connect(lambda: self.pbr_pushed.emit(self.pbr_panel.values()))
        actions.addWidget(push)
        preset_layout.addLayout(actions)
        self.tabs.addTab(presets, "P4 PBR 材质预设")
        split.setSizes([420, 190])

    def confirm_leave(self):
        if not self.editor.document().isModified():
            return True
        answer = QMessageBox.question(self, "HLSL", "保存修改？",
                                      QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        return answer == QMessageBox.Discard or (answer == QMessageBox.Save and self.save())

    def replace(self, source, path):
        if self.confirm_leave():
            self.path = path
            self.editor.setPlainText(source)
            self.editor.document().setModified(path is None)
            self.errors.setRowCount(0)
            self.reflection.setRowCount(0)
            self.log.setPlainText(str(path or "新模板"))
            return True
        return False

    def open_file(self, path=None):
        if not path:
            path = QFileDialog.getOpenFileName(self, "Shader", str(self.folder), "Shader (*.hlsl *.mmrs)")[0]
        if not path:
            return
        path = Path(path)
        try:
            if path.suffix.lower() == ".mmrs":
                from war3py_studio.core.render_scene_doc import parse_mmrs02_file
                ref = parse_mmrs02_file(path)
                if not path.with_suffix(".hlsl").exists():
                    if not self.replace("", None):
                        return
                    self.editor.document().setModified(False)
                    self.log.setPlainText(f"{path}  ·  未找到同名 HLSL，显示只读反射")
                    self.show_reflection(ref)
                    return
                path = path.with_suffix(".hlsl")
                if self.replace(path.read_text("utf-8-sig"), path):
                    self.show_reflection(ref)
            else:
                self.replace(path.read_text("utf-8-sig"), path)
        except Exception as exc:
            QMessageBox.warning(self, "Shader", str(exc))

    def save(self, *, trigger_auto_cook: bool = True):
        if self._saving or self.closed:
            return False
        path = self.path or QFileDialog.getSaveFileName(self, "保存", str(self.folder / "New.hlsl"), "HLSL (*.hlsl)")[0]
        if not path:
            return False
        try:
            path = Path(path).with_suffix(".hlsl")
            # Keep confirm_leave's boolean contract while Qt services queued events.
            writer = _SourceWriter(path, self.editor.toPlainText())
            loop = QEventLoop()
            writer.finished.connect(loop.quit, Qt.QueuedConnection)
            self._saving = True
            writer.start()
            loop.exec(QEventLoop.ExcludeUserInputEvents)
            if writer.error:
                raise writer.error
            if self.closed or writer.source != self.editor.toPlainText():
                return False
            self.path = path
            self.editor.document().setModified(False)
            if (trigger_auto_cook and self.auto_cook_on_save.isChecked()
                    and writer.source.strip() and self.thread_job is None):
                self.compile()
            return True
        except (OSError, UnicodeError) as exc:
            QMessageBox.warning(self, "保存失败", str(exc))
            return False
        finally:
            self._saving = False

    def compile(self):
        if self.closed or self.thread_job or not self.editor.toPlainText().strip():
            return
        self.shader_id = self.target.currentText()
        stem = re.sub(r"[^\w-]", "_", self.shader_id) or "Preview"
        out = self.path.with_suffix(".mmrs") if self.path else self.folder / (stem + ".mmrs")
        self.tabs.setCurrentIndex(0)
        self.errors.setRowCount(0)
        self.log.setPlainText(f"AOT  →  {out}")
        self.compile_btn.setEnabled(False)
        thread = self.thread_job = QThread(self)
        self.worker = ShaderCookWorker(self.service, self.editor.toPlainText(),
                                       None if self.editor.document().isModified() else self.path, out)
        self.worker.moveToThread(thread)
        thread.started.connect(self.worker.run)
        self.worker.done.connect(self._result)
        self.worker.done.connect(thread.quit, Qt.DirectConnection)
        thread.finished.connect(self.worker.deleteLater)
        thread.finished.connect(self._finished)
        thread.start()

    @Slot()
    def _finished(self):
        self.thread_job.deleteLater()
        self.thread_job = None
        self.compile_btn.setEnabled(True)

    @Slot(object, str)
    def _result(self, result, error):
        if self.closed:
            return
        if result is None:
            self.log.appendPlainText(error)
            self.sig_log.emit("ERROR", error)
            return
        info = f"{result.duration_ms} ms  ·  {result.mmrs_path}"
        self.log.appendPlainText(f"{result.stdout}\n{result.stderr}\n{info}")
        diagnostics = result.diagnostics or (result.stderr or "").splitlines()
        for diag in diagnostics.splitlines() if isinstance(diagnostics, str) else diagnostics:
            match = re.search(r"[( :](\d+)[,:)]", str(diag))
            append_row(self.errors, [field(diag, "line", match[1] if match else "—"),
                                     field(diag, "message", diag)])
        self.sig_log.emit("OK" if result.ok else "ERROR", info)
        if result.ok:
            self.show_reflection(result.reflection)
            self.tabs.setCurrentIndex(0)
            self.sig_shader_cooked.emit(self.shader_id, str(result.mmrs_path),
                                        bytes(result.mmrs_bytes), result.reflection)

    def show_reflection(self, ref):
        self.reflection.setRowCount(0)
        append_row(self.reflection, ["cb_size", "bytes", "", field(ref, "cb_size", "—")])
        for name, kind, default, offset in properties(ref):
            append_row(self.reflection, [name, kind, offset, default])
        self.reflection.resizeColumnsToContents()
        self.tabs.setCurrentIndex(1)

    def jump(self, row, column):
        line = self.errors.item(row, 0).text()
        if line.isdecimal() and 0 < int(line) <= self.editor.blockCount():
            cursor = self.editor.textCursor()
            cursor.setPosition(self.editor.document().findBlockByNumber(int(line)-1).position())
            self.editor.setTextCursor(cursor)
            self.editor.centerCursor()
            self.editor.setFocus()

    def shutdown(self):
        self.closed = True
        if self.thread_job:
            self.thread_job.quit()
            self.thread_job.wait()
