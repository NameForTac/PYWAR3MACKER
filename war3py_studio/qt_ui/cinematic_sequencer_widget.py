"""Cinematic tracks, local preview and live transport."""
import json
import math
from bisect import bisect_right
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import Qt, QPointF, QSaveFile, QIODevice, Signal
from PySide6.QtGui import QColor, QPainter, QPolygonF, QPen
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QLineEdit,
    QListWidget, QDoubleSpinBox, QFormLayout, QScrollArea, QCheckBox, QFileDialog,
)

# default, lower bound, upper bound
SCALARS = {
    "t": (0., 0., 86400.), "fov_y_deg": (42., 15., 110.),
    "roll_deg": (0., -360., 360.), "radial_blur": (0., 0., 1.),
    "temperature": (0., -1., 1.), "exposure": (1., 0., 32.),
    "time_scale": (1., 0., 16.), "audio_volume": (.85, 0., 1.),
}
VECTORS = {"eye": [0., -900., 620.], "target": [0., 0., 40.],
           "up": [0., 0., 1.], "audio_3d_pos": [0., 0., 0.]}
STRINGS = ("subtitle", "audio_2d", "audio_3d_path")
CURVES = (("fov_y_deg", "FOV", "#60cdff"), ("exposure", "曝光", "#ffc66d"),
          ("time_scale", "速度", "#72e2ac"))


def bounded(value, low, high):
    if type(value) not in (float, int) or (type(value) is float and not math.isfinite(value)):
        raise ValueError("需输入有限数值")
    return float(min(high, max(low, value)))


def frame(data):
    if not isinstance(data, dict):
        raise ValueError("关键帧必须为对象")
    out = {k: bounded(data.get(k, d), lo, hi) for k, (d, lo, hi) in SCALARS.items()}
    for k, default in VECTORS.items():
        v = data.get(k, default)
        if not isinstance(v, (list, tuple)) or len(v) != 3:
            raise ValueError(f"{k} 需要三个分量")
        out[k] = [bounded(x, -1e7, 1e7) for x in v]
    for k in STRINGS:
        out[k] = data.get(k, "")
        if not isinstance(out[k], str):
            raise ValueError(f"{k} 需要文本")
    return out


@dataclass
class CinematicDocument:
    name: str = "boss_intro"
    loop: bool = False
    restore_on_end: bool = True
    keyframes: list = field(default_factory=list)

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("请输入轨道名")
        if type(self.loop) is not bool or type(self.restore_on_end) is not bool:
            raise ValueError("循环与视角恢复必须是布尔值")
        if not isinstance(self.keyframes, list):
            raise ValueError("keyframes 必须为数组")
        self.keyframes = sorted(map(frame, self.keyframes), key=lambda f: f["t"])

    @classmethod
    def from_dict(cls, data):
        if (not isinstance(data, dict) or type(data.get("schema_version")) is not int
                or data["schema_version"] != 1 or "keyframes" not in data):
            raise ValueError("需要版本 1 的过场文档")
        return cls(data.get("name", "boss_intro"), data.get("loop", False),
                   data.get("restore_on_end", True), data["keyframes"])

    def to_dict(self):
        clean = CinematicDocument(**vars(self))
        return dict(schema_version=1, **vars(clean))

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8-sig")))

    def save(self, path):
        raw = json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False, indent=2).encode()
        path = Path(path)
        path.parent.mkdir(exist_ok=True, parents=True)
        output = QSaveFile(str(path))
        if (not output.open(QIODevice.WriteOnly) or output.write(raw) != len(raw)
                or not output.commit()):
            raise OSError(output.errorString())


def _sample(frames, t):
    if not frames:
        return frame({})
    i = bisect_right(frames, t, key=lambda f: f["t"]) - 1
    if i < 0 or i == len(frames) - 1:
        return deepcopy(frames[max(0, i)])
    a, b, c, d = (frames[j] for j in (max(0, i-1), i, i+1, min(len(frames)-1, i+2)))
    u = (t - b["t"]) / (c["t"] - b["t"])

    def cubic(p, q, r, s):
        return q + .5*u*((r-p) + u*((2*p-5*q+4*r-s) + u*(3*(q-r)+s-p)))

    out = dict(b, t=t)
    for k in ("fov_y_deg", "roll_deg", "radial_blur", "temperature", "exposure", "time_scale"):
        out[k] = cubic(a[k], b[k], c[k], d[k])
    for k in ("eye", "target", "up"):
        out[k] = [cubic(*v) for v in zip(a[k], b[k], c[k], d[k])]
    return frame(out)


def evaluate_cinematic_track(keyframes, t):
    return _sample(CinematicDocument(keyframes=list(keyframes)).keyframes, bounded(t, 0, 86400))


class Timeline(QWidget):
    seek = Signal(float)
    selected = Signal(int)
    moved = Signal(float)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(240, 166)
        self.frames = []
        self.index = -1
        self.head = 0.
        self.drag = None

    def duration(self):
        return max(1., self.frames[-1]["t"] if self.frames else 0.) * 1.1

    def x(self, t):
        return 54 + (self.width()-70)*t/(self.drag or self.duration())

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#131b27"))
        p.setRenderHint(QPainter.Antialiasing)
        length = self.drag or self.duration()
        ticks = max(2, self.width()//85)
        for j in range(ticks+1):
            t = length*j/ticks
            x = round(self.x(t))
            p.setPen(QColor("#2e4056"))
            p.drawLine(x, 20, x, self.height())
            p.setPen(QColor("#afbed0"))
            p.drawText(x-15, 15, f"{t:.2f}")
        if self.frames:
            samples = [_sample(self.frames, length*j/120) for j in range(121)]
            for row, (key, label, color) in enumerate(CURVES):
                base = 86 + row*35
                p.setPen(QPen(QColor(color), 1.6))
                p.drawText(6, base-6, label)
                peak = max(1., max(f[key] for f in samples))
                p.drawPolyline(QPolygonF([QPointF(self.x(length*j/120), base-25*f[key]/peak)
                                          for j, f in enumerate(samples)]))
        for j, f in enumerate(self.frames):
            x = self.x(f["t"])
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ffbf55" if j == self.index else "#a9c6e8"))
            p.drawPolygon(QPolygonF([QPointF(x+dx, 33+dy) for dx, dy in
                                     ((0,-7),(7,0),(0,7),(-7,0))]))
            if f["audio_2d"] or f["audio_3d_path"]:
                p.setPen(QColor("#ffd475"))
                p.drawText(round(x)-4, 56, "♫")
        x = round(self.x(self.head))
        p.setPen(QPen(QColor("#ff5269"), 2))
        p.drawLine(x, 20, x, self.height())
        p.end()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self.drag = self.duration()
        self.marker = False
        for j, f in enumerate(self.frames):
            if abs(e.position().y()-33) <= 9 and abs(e.position().x()-self.x(f["t"])) <= 9:
                self.marker = True
                self.selected.emit(j)
                return
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if self.drag:
            t = bounded((e.position().x()-54)*self.drag/(self.width()-70), 0, 86400)
            (self.moved if self.marker else self.seek).emit(round(min(self.drag, t), 3))

    def mouseReleaseEvent(self, e):
        self.drag = None
        self.update()


class CinematicSequencerWidget(QWidget):
    def __init__(self, project_dir=None, bridge=None, camera_sampler=None, parent=None):
        super().__init__(parent)
        self.bridge = bridge
        self.camera_sampler = camera_sampler
        self.project_dir = Path(project_dir) if project_dir else None
        self.doc = CinematicDocument()
        self.loaded = None
        self.busy = False
        layout = QVBoxLayout(self)
        self.name = QLineEdit()
        self.loop = QCheckBox("🔁 循环")
        self.restore = QCheckBox("结束恢复视角")
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)

        def bar(*items):
            row = QHBoxLayout()
            layout.addLayout(row)
            for item in items:
                if isinstance(item, tuple):
                    title, fn = item
                    item = QPushButton(title)
                    item.clicked.connect(lambda checked=False, cb=fn: self.run(cb))
                row.addWidget(item)

        bar(self.name, self.loop, self.restore, ("📂 加载", lambda: self.file(False)),
            ("💾 保存", lambda: self.file(True)))
        bar(("▶ 实机试播", self.play), ("⏸ 暂停", lambda: self.send("pause", paused=True)),
            ("⏹ 停止并交还玩家视角", self.stop), ("史诗开场环绕运镜", self.example))
        self.track = Timeline()
        layout.addWidget(self.track)
        self.track.seek.connect(lambda t: self.run(lambda: self.seek(t)))
        self.track.moved.connect(lambda t: self.change("t", t))
        bar(("+ 添加", lambda: self.add({})), ("复制", self.duplicate), ("删除", self.remove),
            ("排序", self.refresh), ("📷 从当前视角捕获关键帧", self.capture))
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        self.keys = QListWidget()
        self.keys.setMaximumWidth(145)
        self.keys.currentRowChanged.connect(self.select)
        self.track.selected.connect(self.keys.setCurrentRow)
        body.addWidget(self.keys)
        scroll = QScrollArea(widgetResizable=True)
        body.addWidget(scroll, 1)
        self.panel = QWidget()
        scroll.setWidget(self.panel)
        form = QFormLayout(self.panel)
        self.inputs = {}
        for key in (*SCALARS, *VECTORS, *STRINGS):
            if key in STRINGS:
                edit = QLineEdit()
                edit.textEdited.connect(lambda v, k=key: self.change(k, v))
                form.addRow(key, edit)
                self.inputs[key] = edit
                continue
            row = QHBoxLayout()
            spins = []
            for i in range(3 if key in VECTORS else 1):
                spin = QDoubleSpinBox()
                spin.setDecimals(4)
                spin.setRange(*SCALARS.get(key, (0, -1e7, 1e7))[1:])
                spin.setSingleStep(1 if key in VECTORS else .05)
                spin.setKeyboardTracking(False)
                spin.valueChanged.connect(lambda v, k=key, axis=i: self.change(k, v, axis))
                row.addWidget(spin)
                spins.append(spin)
            self.inputs[key] = spins
            form.addRow(key, row)
        layout.addWidget(self.status)
        self.reset(self.doc)

    def run(self, action):
        try:
            action()
        except Exception as exc:
            self.status.setText(str(exc))

    def reset(self, doc):
        self.doc = doc
        self.loaded = None
        self.track.head = 0.
        self.name.setText(doc.name)
        self.loop.setChecked(doc.loop)
        self.restore.setChecked(doc.restore_on_end)
        self.status.clear()
        self.refresh()

    def refresh(self, selected=None):
        frames = self.track.frames = self.doc.keyframes
        frames.sort(key=lambda f: f["t"])
        self.track.head = min(self.track.head, frames[-1]["t"] if frames else 0.)
        index = next((i for i, f in enumerate(frames) if f is selected), 0)
        self.keys.clear()
        self.keys.addItems([f'{i+1:02}   {f["t"]:.4f} s' for i, f in enumerate(frames)])
        self.keys.setCurrentRow(index if frames else -1)
        self.select(self.keys.currentRow())

    def select(self, index):
        self.track.index = index
        self.track.update()
        self.panel.setEnabled(index >= 0)
        if index < 0:
            return
        self.busy = True
        try:
            for k, editor in self.inputs.items():
                value = self.doc.keyframes[index][k]
                if k in STRINGS:
                    editor.setText(value)
                else:
                    for spin, v in zip(editor, value if k in VECTORS else [value]):
                        spin.setValue(v)
        finally:
            self.busy = False

    def change(self, k, v, axis=0):
        if self.busy or self.track.index < 0:
            return
        f = self.doc.keyframes[self.track.index]
        if k in VECTORS:
            f[k][axis] = v
        else:
            f[k] = v
        if k == "t":
            self.refresh(f)
        self.track.update()

    def add(self, data):
        frames = self.doc.keyframes
        new = frame(dict(data, t=frames[-1]["t"]+1 if frames else 0))
        frames.append(new)
        self.refresh(new)

    def duplicate(self):
        if self.doc.keyframes:
            self.add(self.doc.keyframes[self.track.index])

    def remove(self):
        if self.doc.keyframes:
            self.doc.keyframes.pop(self.track.index)
            self.refresh()

    def capture(self):
        if not self.camera_sampler:
            raise ValueError("请先加载 3D 视口")
        self.add(self.camera_sampler())

    def example(self):
        self.reset(CinematicDocument("史诗开场环绕运镜", keyframes=[
            dict(t=i*1.5, eye=[900*math.sin(i*math.pi/4), -900*math.cos(i*math.pi/4),
                                680-i*58], fov_y_deg=58-i*3, exposure=1+i*.04,
                 time_scale=1-.5*math.sin(i*math.pi/8)) for i in range(9)]))

    def data(self):
        self.doc.name = self.name.text().strip()
        self.doc.loop = self.loop.isChecked()
        self.doc.restore_on_end = self.restore.isChecked()
        return self.doc.to_dict()

    def file(self, save):
        if not self.project_dir:
            raise ValueError("请先选择项目")
        folder = self.project_dir / "assets" / "cinematics"
        folder.mkdir(parents=True, exist_ok=True)
        if save:
            name = self.data()["name"]
            if Path(name).name != name:
                raise ValueError("轨道名不能包含路径")
            folder /= name + ".cinematic.json"
        choose = QFileDialog.getSaveFileName if save else QFileDialog.getOpenFileName
        path, _ = choose(self, "过场运镜", str(folder), "Cinematic (*.cinematic.json)")
        if path:
            if save:
                if not path.lower().endswith(".cinematic.json"):
                    path += ".cinematic.json"
                self.doc.save(path)
            else:
                self.reset(CinematicDocument.load(path))
            self.status.setText(path)

    def send(self, op, **kwargs):
        client = self.bridge
        if callable(client) and not hasattr(client, "send_sequencer_load"):
            client = client()
        if client is None:
            raise ValueError("请先连接魔兽")
        if op in ("play", "seek"):
            data = self.data()
            if not data["keyframes"]:
                raise ValueError("请先添加关键帧")
            if op == "play" or self.loaded != (client, data):
                if client.send_sequencer_load(data, auto_play=False) is False:
                    raise ValueError("实机加载失败")
                self.loaded = (client, data)
        if getattr(client, "send_sequencer_" + op)(**kwargs) is False:
            self.loaded = None
            raise ValueError("发送失败，请检查连接")
        self.status.setText(f"已发送 {op}   ·   {self.track.head:.3f} s")

    def seek(self, t):
        self.track.head = bounded(t, 0, self.doc.keyframes[-1]["t"] if self.doc.keyframes else 0)
        self.track.update()
        self.send("seek", t=self.track.head, keep_active=True, paused=True)

    def play(self):
        self.send("play", from_t=self.track.head, loop=self.loop.isChecked())

    def stop(self):
        self.track.head = 0.
        self.track.update()
        self.loaded = None
        self.send("stop")
