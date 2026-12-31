"""Project asset grid and shared material controls."""
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtGui import QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QScrollArea, QSlider, QSplitter, QStyle,
    QTabBar, QVBoxLayout, QWidget,
)

CATEGORIES = {
    "全部": (),
    "3D 模型": (".glb", ".mdx"),
    "贴图": (".blp", ".dds", ".png", ".tga"),
    "特效与着色器": (".mmrfx", ".mmrs"),
}
PBR = {
    "roughness": ("粗糙度", .5), "metallic": ("金属度", 0.),
    "emissive_strength": ("自发光强度", 0.), "wetness": ("湿润度", 0.),
    "snow_response": ("积雪覆白响应", 0.),
}
ENVIRONMENT = {
    "rain_puddle_strength": ("雨夜积水", 0.), "snow_cover_strength": ("坡面积雪", 0.),
    "local_shadow_enabled": ("局部阴影", False), "local_shadow_strength": ("阴影强度", 0.),
    "sscs_strength": ("SSCS 强度", 0.),
}


class ParameterPanel(QWidget):
    def __init__(self, specs):
        super().__init__()
        self.controls = {}
        form = QFormLayout(self)
        for key, (title, default) in specs.items():
            if isinstance(default, bool):
                control = QCheckBox()
                control.setChecked(default)
                form.addRow(title, control)
            else:
                control = QSlider(Qt.Horizontal)
                control.setRange(0, 1000 if key == "emissive_strength" else 100)
                control.setValue(round(default * 100))
                label = QLabel(f"{default:.2f}")
                control.valueChanged.connect(lambda n, out=label: out.setText(f"{n / 100:.2f}"))
                line = QHBoxLayout()
                line.addWidget(control)
                line.addWidget(label)
                form.addRow(title, line)
            control.setObjectName(key)
            self.controls[key] = control

    def values(self):
        return {k: c.isChecked() if isinstance(c, QCheckBox) else c.value() / 100
                for k, c in self.controls.items()}

    def load_values(self, specs, values):
        for key, (_, default) in specs.items():
            value = values.get(key, default)
            control = self.controls[key]
            if not isinstance(value, (int, float)) or not 0 <= value <= 10:
                value = default
            if isinstance(control, QCheckBox):
                control.setChecked(bool(value))
            else:
                control.setValue(round(value * 100))


def _files(root):
    try:
        for path in root.rglob("*"):
            try:
                if path.is_file() and not path.is_symlink():
                    yield path, path.stat().st_size
            except (OSError, ValueError):
                continue
    except (OSError, ValueError):
        return


class _BakeResult(QObject):
    finished = Signal(str)


class _Bake(QRunnable):
    def __init__(self, root):
        super().__init__()
        self.root = root
        self.result = _BakeResult()

    def run(self):
        try:
            from ..core.bc_texture_baker import bake_project_textures
            report = bake_project_textures(self.root)
            sizes = dict(_files(self.root))
            pairs = [(size, sizes[path.with_suffix(".dds")]) for path, size in sizes.items()
                     if path.suffix.lower() in (".png", ".blp", ".tga")
                     and path.with_suffix(".dds") in sizes]
            source = sum(a for a, _ in pairs)
            output = sum(b for _, b in pairs)
            message = f"目录配对（含已有） {len(pairs)} 张 · 源 {source:,} B → DDS {output:,} B"
            if report.get("error") or report.get("ok") is False:
                message = f"烘焙失败 {report.get('error') or report}"
        except Exception as exc:
            message = f"烘焙失败 {exc}"
        self.result.finished.emit(message)


class AssetPbrBrowserWidget(QWidget):
    asset_selected = Signal(dict)
    p4_config_pushed = Signal(dict)

    def __init__(self, project_dir=None, parent=None):
        super().__init__(parent)
        self._busy = self._refreshing = False
        self.setObjectName("assetWorkshop")
        self.setStyleSheet("""
            #assetWorkshop QListWidget, #assetWorkshop QLineEdit {
                background:#151b25; color:#d9e4f2; border:1px solid #344155; border-radius:6px; padding:5px }
            #assetWorkshop QListWidget::item { background:#222c3a; border-radius:6px }
            #assetWorkshop QListWidget::item:selected { background:#225879 }
            #assetWorkshop QPushButton { background:#254460; color:#eef6ff; padding:6px; border-radius:4px }
            #assetWorkshop QPushButton:hover { background:#30658b }
            #assetWorkshop QPushButton:disabled { color:#8493a5 }
        """)
        split = QSplitter()
        QVBoxLayout(self).addWidget(split)
        left = QWidget()
        split.addWidget(left)
        layout = QVBoxLayout(left)
        line = QHBoxLayout()
        self.search = QLineEdit(placeholderText="搜索名称或相对路径")
        self.search.setClearButtonEnabled(True)
        line.addWidget(self.search)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        line.addWidget(refresh)
        layout.addLayout(line)
        self.categories = QTabBar()
        for name in CATEGORIES:
            self.categories.addTab(name)
        layout.addWidget(self.categories)
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setIconSize(QSize(88, 72))
        self.grid.setGridSize(QSize(142, 132))
        self.thumbnails = QTimer(self)
        self.thumbnails.timeout.connect(self._thumbnail)
        layout.addWidget(self.grid)
        self.details = QLabel(wordWrap=True, textFormat=Qt.PlainText)
        layout.addWidget(self.details)
        side = QWidget()
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(side)
        split.addWidget(scroll)
        split.setSizes([490, 275])
        controls = QVBoxLayout(side)
        controls.addWidget(QLabel("PBR 材质 & P4 环境快调"))
        self.params = ParameterPanel({**PBR, **ENVIRONMENT})
        controls.addWidget(self.params)
        self.push_button = QPushButton("推送至 1B 实机视口")
        self.push_button.clicked.connect(lambda: self.p4_config_pushed.emit(self.p4_config()))
        controls.addWidget(self.push_button)
        self.bake_button = QPushButton("一键烘焙 BC7/BC5/BC4（资产目录）")
        self.bake_button.clicked.connect(self.bake)
        controls.addWidget(self.bake_button)
        self.status = QLabel(wordWrap=True, textFormat=Qt.PlainText)
        controls.addWidget(self.status)
        controls.addStretch()
        self.grid.currentItemChanged.connect(self._select)
        self.categories.currentChanged.connect(self._filter)
        self.search.textChanged.connect(self._filter)
        self.set_project_dir(project_dir)

    def p4_config(self):
        return self.params.values()

    def set_project_dir(self, directory, *, lazy=False):
        self.root = Path(directory) if directory else None
        self.grid.clear()
        self.thumbnails.stop()
        self.images = []
        self.params.load_values({**PBR, **ENVIRONMENT}, {})
        self.pending_scan = lazy
        self.status.clear()
        self.details.clear()
        if not lazy:
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        if self.pending_scan:
            self.refresh()

    def _thumbnail(self):
        if not self.images:
            self.thumbnails.stop()
            return
        item = self.images.pop()
        reader = QImageReader(item.data(Qt.UserRole)["path"])
        size = reader.size()
        if 0 < size.width() * size.height() <= 16777216 and size.isValid():
            reader.setScaledSize(size.scaled(88, 72, Qt.KeepAspectRatio))
            image = reader.read()
            if not image.isNull():
                item.setIcon(QIcon(QPixmap.fromImage(image)))

    def refresh(self):
        if self._refreshing:
            return
        self._refreshing = True
        try:
            self.pending_scan = False
            self.grid.clear()
            self.images = []
            types = {ext: name for name, extensions in CATEGORIES.items() for ext in extensions}
            files = {p: n for p, n in _files(self.root) if p.suffix.lower() in types} if self.root else {}
            names = {str(p).casefold() for p in files}
            for path, size in sorted(files.items()):
                ext = path.suffix.lower()
                relative = path.relative_to(self.root).as_posix()
                companion = types[ext] == "贴图" and ext != ".dds" and str(path.with_suffix(".dds")).casefold() in names
                info = dict(path=str(path), relative=relative, extension=ext, size=size,
                            category=types[ext], has_dds=companion)
                icon = self.style().standardIcon(QStyle.SP_FileIcon)
                caption = self.fontMetrics().elidedText(path.name, Qt.ElideMiddle, 123)
                item = QListWidgetItem(icon, caption + ("\nBC7 · DDS" if companion else "\n" + ext))
                item.setData(Qt.UserRole, info)
                item.setToolTip(f"{relative} · {ext} · {size:,} B · DDS 伴生 {'有' if companion else '无'}")
                self.grid.addItem(item)
                if types[ext] == "贴图":
                    self.images.append(item)
            self.images.reverse()
            self.thumbnails.start(5)
            self._filter()
        finally:
            self._refreshing = False

    def _filter(self):
        query = self.search.text().strip().casefold()
        index = self.categories.currentIndex()
        count = 0
        for i in range(self.grid.count()):
            item = self.grid.item(i)
            data = item.data(Qt.UserRole)
            visible = (not index or data["category"] == self.categories.tabText(index)) and query in data["relative"].casefold()
            item.setHidden(not visible)
            count += visible
        self.grid.setCurrentRow(-1)
        self.details.setText(f"{count} 项资产" if count else "暂无匹配资产")

    def _select(self, item, previous):
        if item and not self._refreshing:
            self.details.setText(item.toolTip())
            self.asset_selected.emit(item.data(Qt.UserRole))

    @Slot()
    def bake(self):
        if self._busy:
            return
        root = self.root
        try:
            if root and (root / "assets").is_dir():
                root = root / "assets"
            if not root or not root.is_dir():
                raise FileNotFoundError
        except (OSError, ValueError):
            self.status.setText("资产目录不存在")
            return
        self._bake_project = self.root
        self._busy = True
        self.bake_button.setEnabled(False)
        self.status.setText(f"正在烘焙 {root}")
        job = _Bake(root)
        job.result.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    @Slot(str)
    def _finished(self, message):
        self._busy = False
        self.bake_button.setEnabled(True)
        if self._bake_project != self.root:
            return
        self.status.setText(message)
        self.refresh()
