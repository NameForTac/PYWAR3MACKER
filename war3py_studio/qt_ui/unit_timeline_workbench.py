"""Unit actions, socket markers and combat preview. All times are local milliseconds."""
from __future__ import annotations

import base64
import math
import time
from pathlib import Path

import numpy as np
from OpenGL import GL
from PySide6.QtCore import Qt, QTimer, QPointF, QRectF, QSize, Signal, Slot, QSignalBlocker
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QPixmap, QRadialGradient
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import (
    QApplication, QWidget, QPushButton, QCheckBox, QComboBox, QDoubleSpinBox, QSpinBox,
    QLineEdit, QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout, QLabel, QSplitter,
    QListWidget, QListWidgetItem, QStackedWidget, QTabWidget, QScrollArea, QSlider,
    QFileDialog, QDialog, QPlainTextEdit, QMessageBox, QButtonGroup, QSizePolicy, QFrame,
)

from ..config import detect_war3_dir
from ..core.bridge_client import StudioBridgeClient
from ..core.unit_timeline_doc import (
    ATTACK_MODE_PRESETS, QUICK_SOCKETS, TIMELINE_TRACKS, UNIT_SHADER_FX_MODES,
    UnitTimelineDocument, scan_map_units_catalog,
)
from ..terrain_editor.mdx_renderer import War3AssetLoader

LABELS = ("伤害判定", "投射创建", "投射发射", "刀光区间", "特效事件", "打击感")
COLORS = ("#ff6686", "#ffce52", "#ff9147", "#62e4be", "#ae90ff", "#56c8ff")
KEYS = "DCPSMH"
FRAME = 1000 / 32
STYLE = """
QWidget#timeline {background:#0d1019;color:#ebf1ff;}
#timeline QLabel,#timeline QCheckBox {color:#c8d6eb;}
#timeline QLabel[role="title"] {font-size:15px;font-weight:bold;color:#f2f6ff;}
#timeline QLabel[role="badge"] {background:#203550;color:#82d7ff;border-radius:6px;padding:5px;}
#timeline QFrame[panel="true"] {background:#171e2e;border:1px solid #303d55;border-radius:8px;}
#timeline QPushButton,#timeline QTabBar::tab {background:#1b2335;color:#c3cfe6;border:1px solid #303b52;
 border-radius:5px;padding:5px 7px;}
#timeline QPushButton:hover,#timeline QTabBar::tab:hover {background:#283b57;}
#timeline QPushButton:checked,#timeline QTabBar::tab:selected,#timeline QPushButton[primary="true"] {
 background:#255ec6;color:white;border-color:#548dff;}
#timeline QLineEdit,#timeline QComboBox,#timeline QAbstractSpinBox,#timeline QListWidget {
 background:#101622;color:#deebff;border:1px solid #29344b;border-radius:5px;padding:4px;}
#timeline QListWidget::item {padding:5px;border-bottom:1px solid #222c40;}
#timeline QListWidget::item:selected {background:#20365a;color:#edf5ff;}
#timeline QSlider::groove:horizontal {height:5px;background:#344561;border-radius:2px;}
#timeline QSlider::handle:horizontal {width:14px;margin:-5px 0;background:#ae90ff;border-radius:7px;}
#timeline QTabWidget::pane,#timeline QScrollArea {border:0;}
#timeline QScrollArea > QWidget > QWidget {background:#111724;}
"""


def label(text, role=""):
    w = QLabel(text)
    w.setProperty("role", role)
    return w


def button(text, fn, primary=False):
    w = QPushButton(text)
    w.setProperty("primary", primary)
    w.clicked.connect(lambda checked=False: fn())
    return w


def combo(items, current=None):
    w = QComboBox()
    w.addItems(list(items))
    w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    w.setMinimumContentsLength(5)
    if current is not None:
        w.setCurrentText(current)
    return w


def row(*items):
    w = QWidget()
    box = QHBoxLayout(w)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(4)
    for item in items:
        if item is None:
            box.addStretch()
        else:
            box.addWidget(item)
    return w


def column(panel=False):
    w = QFrame()
    if panel:
        w.setProperty("panel", True)
    box = QVBoxLayout(w)
    box.setContentsMargins(7, 7, 7, 7)
    box.setSpacing(5)
    return w, box


def grid(items, cols):
    w = QWidget()
    box = QGridLayout(w)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(4)
    for i, item in enumerate(items):
        box.addWidget(item, i//cols, i%cols)
    return w


def check(title, value, fn):
    w = QCheckBox(title)
    w.setChecked(value)
    w.toggled.connect(fn)
    return w


def segments(names, fn):
    box = row()
    group = QButtonGroup(box)
    for i, name in enumerate(names):
        b = QPushButton(name)
        b.setCheckable(True)
        group.addButton(b, i)
        b.setChecked(i == 0)
        box.layout().addWidget(b)
    group.idClicked.connect(fn)
    return box, group


class MultiTrackTimelineWidget(QWidget):
    scrubbed = Signal(float)
    picked = Signal(str)
    moved = Signal(str, float, float)

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setMinimumSize(315, 184)
        self.drag = None
        self.hits = []

    def x(self, ms):
        return 102 + (self.width()-138)*min(1, max(0, ms/self.page.duration_ms))

    def ms(self, x):
        return self.page.snap((x-102)*self.page.duration_ms/(self.width()-138))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#101520"))
        h = (self.height()-34)/6
        page = self.page
        for i, title in enumerate(LABELS):
            y = 34+i*h
            p.fillRect(QRectF(0, y, self.width(), h-1), QColor(("#151c2b", "#111827")[i%2]))
            p.setPen(QColor(COLORS[i]))
            p.drawText(QPointF(9, y+h/2+5), f"{KEYS[i]}  {title}")
        n = max(2, int((self.width()-138)/82))
        for i in range(n+1):
            ms = page.duration_ms*i/n
            x = self.x(ms)
            p.setPen(QColor("#2a3851"))
            p.drawLine(QPointF(x, 29), QPointF(x, self.height()))
            p.setPen(QColor("#98abc8"))
            p.drawText(QPointF(x-12, 12), f"{ms:.0f}ms")
            p.drawText(QPointF(x-12, 27), f"p={i/n:.2f}")
        self.hits.clear()
        for m in sorted(page.markers(), key=lambda v: v["id"] == page.selected):
            i = TIMELINE_TRACKS.index(m["track"])
            t, d = m["time_ms"], m["duration_ms"]
            if self.drag and self.drag[0] == m["id"]:
                t, d = self.drag[3:]
            x = self.x(t)
            color = QColor(COLORS[i])
            rect = QRectF(x-5, 37+i*h, max(42, self.x(t+d)-x+5), h-6)
            if rect.right() > self.width():
                rect.moveRight(self.width()-1)
            self.hits.append((rect, m))
            p.setPen(QPen(QColor("white") if m["id"] == page.selected else color, 1.5))
            p.setBrush(color.darker(215))
            p.drawRoundedRect(rect, 7, 7)
            p.drawText(rect, Qt.AlignCenter, f"{t:.0f}")
        x = self.x(page.time_ms)
        p.setPen(QPen(QColor("#41d8ff"), 2))
        p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        p.setBrush(QColor("#41d8ff"))
        p.drawPolygon(QPolygonF([QPointF(x-6, 0), QPointF(x+6, 0), QPointF(x, 9)]))
        p.end()

    def mousePressEvent(self, e):
        self.page.play(False)
        for rect, m in reversed(self.hits):
            if rect.contains(e.position()):
                self.drag = (m["id"], e.position().x()-self.x(m["time_ms"]),
                             rect.right()-e.position().x() < 6, m["time_ms"], m["duration_ms"])
                self.picked.emit(m["id"])
                return
        self.scrubbed.emit(self.ms(e.position().x()))

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if self.drag:
            key, offset, resize, t, d = self.drag
            if resize:
                d = max(0, self.ms(x)-t)
            else:
                t = max(0, min(self.ms(x-offset), self.page.duration_ms-d))
            self.drag = key, offset, resize, t, d
            self.scrubbed.emit(t+d if resize else t)
        else:
            self.scrubbed.emit(self.ms(x))

    def mouseReleaseEvent(self, e):
        if self.drag:
            key, _, _, t, d = self.drag
            self.drag = None
            self.moved.emit(key, t, d)


class _Scene:
    """An orthographic camera shared by GL vertices, painter overlays and picking."""

    def setup(self, page):
        self.page = page
        self.flags = dict(zip(("网格", "挂点", "骨骼", "标记", "攻击范围", "线框"),
                              (True, True, False, True, True, False)))
        self.pins = []
        self.camera(-22, 31)
        self.setMinimumSize(155, 145)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setFocusPolicy(Qt.StrongFocus)

    def camera(self, yaw, pitch):
        self.yaw, self.pitch, self.zoom, self.pan = yaw, pitch, 1., QPointF()
        self.update()

    def mousePressEvent(self, e):
        self.start = self.prev = e.position()

    def mouseMoveEvent(self, e):
        delta = e.position()-self.prev
        self.prev = e.position()
        if e.buttons() & Qt.RightButton:
            self.pan += delta
        else:
            self.yaw += delta.x()*.45
            self.pitch = min(90, max(-15, self.pitch+delta.y()*.35))
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and (e.position()-self.start).manhattanLength() < 6:
            hits = [((q-e.position()).manhattanLength(), depth, name) for q, depth, name in self.pins]
            if hits and min(hits)[0] <= 16:
                self.page.assign_socket(min(hits)[2])
                self.page.pick.setChecked(False)

    def wheelEvent(self, e):
        self.zoom = min(10, max(.15, self.zoom*1.15**(e.angleDelta().y()/120)))
        self.update()

    def _view_transform(self):
        w, h = self.width(), self.height()
        page = self.page
        yaw, pitch = map(math.radians, (self.yaw, self.pitch))
        c, s, a, b = math.cos(yaw), math.sin(yaw), math.sin(pitch), math.cos(pitch)
        reach = max((v["pos"][0] for v in page.preview.get("bounce_nodes", [])), default=0)
        scale = self.zoom*min(w/max(840, page.distance*1.65, reach*1.55), h/540)
        center = QPointF(w*.34, h*.58)+self.pan
        return w, h, c, s, a, b, scale, center

    def draw(self, p, native, *, pre_rendered_pose=None):
        w, h, c, s, a, b, scale, center = self._view_transform()
        page = self.page
        def project(v):
            x, y, z = v
            return center+QPointF(scale*(c*x-s*y), -scale*(a*(s*x+c*y)+b*z))

        p.setRenderHint(QPainter.Antialiasing)
        if not native:
            p.fillRect(self.rect(), QColor("#0e121b"))
            if self.flags["网格"]:
                for i in range(-500, 1001, 50):
                    p.setPen(QColor("#374761" if i%250 == 0 else "#202939"))
                    p.drawLine(project((i,-500,0)), project((i,500,0)))
                    if i <= 500:
                        p.drawLine(project((-500,i,0)), project((1000,i,0)))
        pose = pre_rendered_pose if native else page.pose()
        factor = page.scale
        def world(v):
            return tuple(float(k)*factor for k in v)
        if pose:
            pins = {k: world(v["pos"]) for k, v in pose["sockets"].items()}
            segments3 = [(world(u), world(v)) for u, v in pose["bone_segments"]]
            if self.flags["骨骼"] or page.pick.isChecked():
                pins.update({v["name"]: world(v["pos"]) for v in pose["bones"].values()})
        else:
            swing = 25*math.sin(page.time_ms/page.duration_ms*math.tau)
            pins = dict(zip(QUICK_SOCKETS, [(85+swing,-33,90),(47,42,93),(55+swing,-32,85),
                                             (35,32,86),(0,0,160),(0,0,103),(0,0,0)]))
            hips = (0,0,57)
            segments3 = [(hips, pins["Chest"]), (pins["Chest"], (0,0,135))]
            for sign, side in ((-1, "Right"), (1, "Left")):
                segments3.extend([(hips, (8, sign*21, 0)), (pins["Chest"], pins["Hand "+side]),
                                  (pins["Hand "+side], pins["Weapon "+side])])
            p.setPen(QPen(QColor("#8badce"), 2))
            p.drawEllipse(project((0,0,141)), scale*15, scale*15)
        if not native or not pose or self.flags["骨骼"]:
            p.setPen(QPen(QColor("#84a8cf"), 2))
            for u, v in segments3:
                p.drawLine(project(u), project(v))

        def badge(q, text, color):
            width = p.fontMetrics().horizontalAdvance(text)+12
            q = QPointF(max(1, min(w-width, q.x()+8)), max(18, q.y()-10))
            p.fillRect(QRectF(q.x(), q.y()-16, width, 21), QColor("#e4151a29"))
            p.setPen(QColor(color))
            p.drawText(q+QPointF(6,0), text)

        self.pins = []
        if self.flags["挂点"] or page.pick.isChecked():
            for name, v in pins.items():
                if (pose and pose["sockets"].get(name, {}).get("kind") == "bone"
                        and not (self.flags["骨骼"] or page.pick.isChecked() or name==page.socket.currentText())):
                    continue
                q = project(v)
                self.pins.append((q, b*(s*v[0]+c*v[1])-a*v[2], name))
                color = QColor("#ffce58" if name == page.socket.currentText() else "#4edcff")
                halo = QColor(color)
                halo.setAlpha(42)
                p.setPen(Qt.NoPen)
                p.setBrush(halo)
                p.drawEllipse(q, 9, 9)
                p.setBrush(color)
                p.setPen(QColor("#142b42"))
                p.drawPolygon(QPolygonF([q+QPointF(x,y) for x,y in ((0,-6),(6,0),(0,6),(-6,0))]))
                if name == page.socket.currentText():
                    badge(q, name, color)
        if self.flags["攻击范围"] and page.preview:
            sim = page.preview
            p.setBrush(QColor("#32ff8b48"))
            p.setPen(QPen(QColor("#ffb078"), 1.5))
            for sector in sim["sectors"]:
                p.drawPolygon(QPolygonF([project(v) for v in sector["points"]]))
            for node in [dict(pos=sim["main_target"], label="主目标", damage_pct=100), *sim["bounce_nodes"]]:
                q = project(node["pos"])
                main = node["label"] == "主目标"
                color = "#ff6686" if main else "#b194ff"
                p.setPen(QPen(QColor(color), 2))
                p.setBrush(QColor("#45ed557e"))
                p.drawEllipse(q, 14, 7)
                badge(q, f"主目标 ({page.distance}码)" if main else
                      f'{node["label"]}  {node["damage_pct"]:.0f}%', color)

        if self.flags["标记"]:
            self.projectile(p, project, pins, badge)
        p.fillRect(QRectF(8,h-68,min(454,w-16),60), QColor("#db0a101c"))
        p.setPen(QColor("#e0eaff"))
        p.drawText(16,h-50, f"{page.sequence}    时间戳 {page.time_ms:.0f} ms")
        p.setPen(QColor("#8acfff"))
        p.drawText(16,h-32, f"当前帧 {page.time_ms/FRAME:.1f}  (32 FPS)     归一化进度 {page.time_ms/page.duration_ms:.4f}")
        p.drawText(16,h-14,"Space 播放 · ←/→ 单帧 · D 伤害 · C 随骨 · P 发射 · S 刀光 · M 特效 · H 打击感")

    def projectile(self, p, project, pins, badge):
        page = self.page
        markers = sorted(page.markers(), key=lambda m: m["time_ms"])
        spawn = launch = None
        for m in markers:
            if m["time_ms"] > page.time_ms:
                break
            if m["track"] == "spawn_attach":
                spawn, launch = m, None
            elif m["track"] == "launch_detach":
                launch = m
        anchor = spawn or launch or {}
        name = anchor.get("socket_name", page.socket.currentText())
        pos = pins.get(name, (0,0,80))
        if launch:
            # Sample the release pose once. Scrubbing backwards must give the same flight.
            key = (page.code, page.seq_index, launch["time_ms"], name)
            if getattr(self, "launch_key", None) != key:
                if page.model and page.seq_index >= 0:
                    try:
                        released = page.model.evaluate_sequence_pose(page.seq_index, launch["time_ms"])
                        pos = np.asarray(released["sockets"][name]["pos"])*page.scale
                    except (KeyError, ValueError, IndexError, TypeError):
                        pass
                elif name in ("Weapon Right", "Hand Right"):
                    swing = 25*math.sin(launch["time_ms"]/page.duration_ms*math.tau)
                    pos = (85+swing,-33,90) if name=="Weapon Right" else (55+swing,-32,85)
                self.launch_key, self.release_pos = key, pos
            pos = self.release_pos
        start = np.add(pos, anchor.get("offset_xyz", (0,0,0)))
        def orb(q):
            glow = QRadialGradient(q, 29)
            glow.setColorAt(0, QColor("#fff6ad"))
            glow.setColorAt(.32, QColor("#ff7131"))
            glow.setColorAt(1, QColor("#00ff3400"))
            p.setBrush(glow)
            p.setPen(Qt.NoPen)
            p.drawEllipse(q, 29, 29)
        if spawn and not launch:
            orb(project(start))
            badge(project(start), "随骨 · "+name, "#ffcc61")
        if not self.flags["攻击范围"]:
            return
        elapsed = page.time_ms-launch["time_ms"] if launch else -1
        clocks = {}
        arcs = page.preview.get("arcs", [])
        if not arcs and page.doc and not page.doc.attack_modes:
            arcs = [dict(points=[(page.distance*i/24,0,360*i/24*(1-i/24)) for i in range(25)],
                         mode_id="", kind="", duration_ms=page.distance/1.4)]
        for arc in arcs:
            chain = arc["kind"] in ("instant_chain","chain_bounce")
            key = arc["mode_id"]
            t = clocks.get(key, elapsed)
            duration = max(1., arc["duration_ms"])
            if chain or (arc["kind"]=="fission_shrapnel" and key not in clocks):
                clocks[key] = t-duration
            pts = arc["points"]
            line = QPolygonF([project(np.add(v, start*(1-i/(len(pts)-1))) if pts[0] == (0.,0.,0.) else v)
                              for i,v in enumerate(pts)])
            p.setPen(QPen(QColor("#b392ff" if chain else "#ffa857"), 1.6, Qt.DashLine))
            p.drawPolyline(line)
            if 0 <= t <= duration:
                orb(line[round(t/duration*(len(pts)-1))])


class UnitTimelineGLViewport(_Scene, QOpenGLWidget):
    def __init__(self, page):
        super().__init__()
        self.setAutoFillBackground(False)
        self.setup(page)
        self.textures = {}
        self._hud_tex = 0
        self._hud_tex_size = (0, 0)

    def initializeGL(self):
        self.textures.clear()
        self._hud_tex = 0
        self._hud_tex_size = (0, 0)
        context = self.context()
        if context is not None:
            context.aboutToBeDestroyed.connect(self.cleanup, Qt.UniqueConnection)

    @Slot()
    def cleanup(self):
        self.release_textures()

    def release_textures(self):
        ids = [tid for tid in self.textures.values() if tid]
        if self._hud_tex:
            ids.append(self._hud_tex)
            self._hud_tex = 0
            self._hud_tex_size = (0, 0)
        self.textures.clear()
        if ids and self.isValid():
            self.makeCurrent()
            try:
                GL.glDeleteTextures(ids)
            finally:
                self.doneCurrent()

    def _draw_gl_grid(self, center, scale):
        if not self.flags["网格"]:
            return
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDisable(GL.GL_ALPHA_TEST)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(False)
        GL.glPushMatrix()
        GL.glLoadIdentity()
        GL.glTranslatef(center.x(), center.y(), 0.0)
        GL.glScalef(scale, -scale, scale)
        GL.glRotatef(self.pitch - 90.0, 1.0, 0.0, 0.0)
        GL.glRotatef(self.yaw, 0.0, 0.0, 1.0)
        GL.glLineWidth(1.0)
        GL.glBegin(GL.GL_LINES)
        for i in range(-500, 1001, 50):
            if i % 250 == 0:
                GL.glColor4f(0.24, 0.31, 0.42, 0.85)
            else:
                GL.glColor4f(0.14, 0.18, 0.25, 0.65)
            GL.glVertex3f(float(i), -500.0, 0.0)
            GL.glVertex3f(float(i), 500.0, 0.0)
            if i <= 500:
                GL.glVertex3f(-500.0, float(i), 0.0)
                GL.glVertex3f(1000.0, float(i), 0.0)
        GL.glEnd()
        GL.glPopMatrix()
        GL.glDepthMask(True)

    def mesh(self, pose, center, scale):
        GL.glUseProgram(0)
        if hasattr(GL, "glBindVertexArray"):
            try:
                GL.glBindVertexArray(0)
            except Exception:
                pass
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        GL.glOrtho(0, max(1, self.width()), max(1, self.height()), 0, -1e6, 1e6)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glDisable(GL.GL_CULL_FACE)
        self._draw_gl_grid(center, scale / max(self.page.scale, 1e-4))
        if not pose:
            return

        GL.glLoadIdentity()
        GL.glTranslatef(center.x(), center.y(), 0.0)
        GL.glScalef(scale, -scale, scale)
        GL.glRotatef(self.pitch - 90.0, 1.0, 0.0, 0.0)
        GL.glRotatef(self.yaw, 0.0, 0.0, 1.0)
        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glClientActiveTexture(GL.GL_TEXTURE0)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, 0)
        GL.glTexEnvi(GL.GL_TEXTURE_ENV, GL.GL_TEXTURE_ENV_MODE, GL.GL_MODULATE)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        wire = bool(self.flags["线框"])
        GL.glPolygonMode(GL.GL_FRONT_AND_BACK, GL.GL_LINE if wire else GL.GL_FILL)

        # Render opaque & alpha-test geosets first, then blended/additive geosets
        ordered = sorted(
            pose["geosets"],
            key=lambda g: (1 if int(g.get("filter_mode", 0)) >= 2 else 0),
        )
        try:
            for part in ordered:
                if part.get("is_team_glow"):
                    continue
                alpha = float(part.get("alpha", 1.0))
                if alpha < 0.02:
                    continue
                fmode = int(part.get("filter_mode", 0))
                path = part.get("texture_path") or ""
                if path and path not in self.textures:
                    self.textures[path] = 0
                    try:
                        img = self.page.loader.load_blp(path)
                    except Exception as exc:
                        self.page._emit_log("WARN", f"{path}: {exc}")
                        img = None
                    if img is not None:
                        rgba = img.convert("RGBA")
                        tid = int(GL.glGenTextures(1))
                        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                        GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
                        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
                        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
                        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_REPEAT)
                        GL.glTexImage2D(
                            GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, rgba.width, rgba.height, 0,
                            GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, rgba.tobytes(),
                        )
                        self.textures[path] = tid
                tex_id = self.textures.get(path, 0)
                # Skip untextured translucent/additive hero-glow or FX billboard planes
                if fmode >= 2 and not tex_id:
                    continue

                faces = np.ascontiguousarray(part["faces"], dtype=np.uint32)
                verts = np.ascontiguousarray(part["verts"], dtype=np.float32)
                if not faces.size or faces.max() >= len(verts):
                    continue
                uv = np.ascontiguousarray(part["uvs"], dtype=np.float32)
                normals = np.asarray(part["norms"])
                if uv.shape != (len(verts), 2) or normals.shape != verts.shape:
                    continue
                light = np.clip(normals @ [0.30, -0.60, 0.74], 0.0, 1.0)
                colors = np.empty((len(verts), 4), np.float32)
                if part.get("is_team_color") and not tex_id:
                    colors[:, :3] = [0.42, 0.10, 0.10] + light[:, None] * [0.55, 0.14, 0.12]
                elif fmode in (3, 4):
                    colors[:, :3] = 1.0
                else:
                    colors[:, :3] = [0.38, 0.42, 0.50] + light[:, None] * [0.68, 0.62, 0.56]
                colors[:, 3] = alpha

                if fmode == 0:
                    GL.glDisable(GL.GL_ALPHA_TEST)
                    GL.glDisable(GL.GL_BLEND)
                    GL.glDepthMask(True)
                elif fmode == 1:
                    GL.glEnable(GL.GL_ALPHA_TEST)
                    GL.glAlphaFunc(GL.GL_GREATER, 0.35)
                    GL.glDisable(GL.GL_BLEND)
                    GL.glDepthMask(True)
                elif fmode in (3, 4):
                    GL.glDisable(GL.GL_ALPHA_TEST)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE)
                    GL.glDepthMask(False)
                elif fmode == 5:
                    GL.glDisable(GL.GL_ALPHA_TEST)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_ZERO, GL.GL_SRC_COLOR)
                    GL.glDepthMask(False)
                else:
                    GL.glDisable(GL.GL_ALPHA_TEST)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                    GL.glDepthMask(False)

                if tex_id:
                    GL.glEnable(GL.GL_TEXTURE_2D)
                    GL.glBindTexture(GL.GL_TEXTURE_2D, tex_id)
                else:
                    GL.glDisable(GL.GL_TEXTURE_2D)

                GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts)
                GL.glColorPointer(4, GL.GL_FLOAT, 0, colors)
                GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv)
                GL.glDrawElements(GL.GL_TRIANGLES, faces.size, GL.GL_UNSIGNED_INT, faces)
        finally:
            GL.glPolygonMode(GL.GL_FRONT_AND_BACK, GL.GL_FILL)
            GL.glDisable(GL.GL_TEXTURE_2D)
            GL.glDisable(GL.GL_ALPHA_TEST)
            GL.glDisable(GL.GL_DEPTH_TEST)
            GL.glDepthMask(True)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glDisableClientState(GL.GL_COLOR_ARRAY)
            GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)

    def _draw_hud_overlay_gl(self, w, h, pose):
        from PySide6.QtGui import QImage
        iw, ih = max(1, int(w)), max(1, int(h))
        img = QImage(iw, ih, QImage.Format_RGBA8888)
        img.fill(Qt.transparent)
        p = QPainter(img)
        try:
            self.draw(p, True, pre_rendered_pose=pose)
        finally:
            p.end()
        raw = bytes(img.constBits())
        if not self._hud_tex:
            self._hud_tex = int(GL.glGenTextures(1))
        GL.glBindTexture(GL.GL_TEXTURE_2D, self._hud_tex)
        GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
        if self._hud_tex_size != (iw, ih):
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, iw, ih, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, raw)
            self._hud_tex_size = (iw, ih)
        else:
            GL.glTexSubImage2D(GL.GL_TEXTURE_2D, 0, 0, 0, iw, ih, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, raw)

        GL.glUseProgram(0)
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        GL.glOrtho(0, iw, ih, 0, -1, 1)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_ALPHA_TEST)
        GL.glDisable(GL.GL_CULL_FACE)
        GL.glDepthMask(False)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glEnable(GL.GL_TEXTURE_2D)
        GL.glTexEnvi(GL.GL_TEXTURE_ENV, GL.GL_TEXTURE_ENV_MODE, GL.GL_MODULATE)
        GL.glColor4f(1.0, 1.0, 1.0, 1.0)
        GL.glBegin(GL.GL_QUADS)
        GL.glTexCoord2f(0.0, 0.0); GL.glVertex2f(0.0, 0.0)
        GL.glTexCoord2f(1.0, 0.0); GL.glVertex2f(float(iw), 0.0)
        GL.glTexCoord2f(1.0, 1.0); GL.glVertex2f(float(iw), float(ih))
        GL.glTexCoord2f(0.0, 1.0); GL.glVertex2f(0.0, float(ih))
        GL.glEnd()
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDepthMask(True)

    def paintGL(self):
        w, h, _c, _s, _a, _b, scale, center = self._view_transform()
        dpr = float(self.devicePixelRatioF() or 1.0)
        GL.glViewport(0, 0, max(1, int(round(w * dpr))), max(1, int(round(h * dpr))))
        GL.glDisable(GL.GL_SCISSOR_TEST)
        GL.glDisable(GL.GL_STENCIL_TEST)
        GL.glDepthMask(True)
        GL.glClearColor(0.055, 0.071, 0.106, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)

        pose = self.page.pose()
        try:
            self.mesh(pose, center, scale * self.page.scale)
        except Exception as exc:
            self.page.status.setText(str(exc))
            pose = None
        self._draw_hud_overlay_gl(w, h, pose)


class _OfflineViewport(_Scene, QWidget):
    def __init__(self, page):
        super().__init__()
        self.setup(page)

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            self.draw(p, False)
        finally:
            p.end()


class Dx11LivePreviewPane(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.last = None
        self._capture_inflight = False
        self._capture_started = 0.
        self._capture_baseline = None
        self.canvas = label("等待连接 War3 · 15679")
        self.canvas.setAlignment(Qt.AlignCenter)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        box = QVBoxLayout(self)
        box.addWidget(self.canvas, 1)
        self.auto = QCheckBox("自动刷新 (2Hz)")
        box.addWidget(row(button("刷新 DX11 帧", self.request), self.auto))
        box.addWidget(button("▶ 实机触发当前动作", self.trigger, True))

    def request(self):
        if self.page.bridge.connected:
            now = time.monotonic()
            if self._capture_inflight and now - self._capture_started < 2.5:
                return
            frame = self.page.bridge.get_dx11_preview_frame() or {}
            self._capture_baseline = frame.get("png_b64")
            self._capture_started = now
            self._capture_inflight = self.page.bridge.request_re_dx11_preview_frame(800, 520) is not False
        else:
            self.page.status.setText("请先连接 War3 · 15679")

    def trigger(self):
        p = self.page
        if p.bridge.connected and p.doc:
            index = next((i for i,m in enumerate(p.doc.attack_modes) if m["id"] == p.mode_id), -1)
            ok = p.bridge.send_re_unit_timeline_preview(p.code, p.sequence, p.time_ms, index, p.distance)
            p.status.setText("动作已发送" if ok else "发送失败")
            self.request()
        else:
            p.status.setText("请选择单位并连接 War3")

    def poll(self):
        if not self.page.bridge.connected:
            self.last = None
            self._capture_inflight = False
            self._capture_baseline = None
            self.canvas.setText("等待连接 War3 · 15679")
            return
        frame = self.page.bridge.get_dx11_preview_frame() or {}
        data = frame.get("png_b64")
        if self._capture_inflight and (
            (data and data != self._capture_baseline) or time.monotonic() - self._capture_started >= 2.5
        ):
            self._capture_inflight = False
        if self.auto.isChecked():
            self.request()
        if not data:
            self.canvas.setText("已连接 · 请刷新 DX11 帧")
        elif data != self.last or self.size() != getattr(self, "last_size", None):
            self.last, self.last_size = data, self.size()
            try:
                raw = base64.b64decode(data, validate=True)
                if len(raw)<24 or max(int.from_bytes(raw[i:i+4],"big") for i in (16,20)) > 4096:
                    raise ValueError
                pix = QPixmap()
                if not pix.loadFromData(raw, "PNG"):
                    raise ValueError
                self.canvas.setPixmap(pix.scaled(self.canvas.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            except (ValueError, TypeError):
                self.canvas.setText("帧解码失败 · 请刷新")


class QtUnitTimelineWorkbenchPage(QWidget):
    def __init__(self, get_cfg, on_log=None, bridge=None, parent=None):
        super().__init__(parent)
        self.get_cfg, self._on_log = get_cfg, on_log
        self._pose_key = self._pose_value = None
        self._asset_paths = None
        self._closed = False
        self.bridge = bridge if bridge is not None else StudioBridgeClient()
        self.owns_bridge = bridge is None
        self.loader = War3AssetLoader()
        self.doc = self.model = self.composer = self.fx_path = None
        self.code = self.selected = self.mode_id = ""
        self.sequence, self.duration_ms, self.time_ms = "Attack 1", 1200., 0.
        self.distance, self.scale, self.preview = 460, 1., {}
        self.docs, self.saved, self.catalog = {}, {}, {}
        self.setObjectName("timeline")
        self.setStyleSheet(STYLE)
        self.clock = QTimer(self, interval=16)
        self.clock.timeout.connect(self.advance)
        self.poller = QTimer(self, interval=500)
        self.poller.timeout.connect(self.poll)
        self.build()
        self.reload()

    def build(self):
        box = QVBoxLayout(self)
        box.setContentsMargins(7,7,7,7)
        self.badge, self.path_info, self.dirty = label("","badge"), label(""), label("")
        self.path_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.connect_btn = button("连接 15679", self.connect_live)
        self.workspaces, self.workspace_group = segments(["🎬 单位动作时间轴","✨ .mmrfx v3 特效工坊"], self.workspace)
        box.addWidget(row(label("🎬 地图单位动作与时间轴标记工作台","title"), self.badge,
                          self.path_info, self.dirty, self.workspaces))
        self.stack = QStackedWidget()
        box.addWidget(self.stack, 1)
        body, contents = column()
        self.stack.addWidget(body)
        modes, self.view_group = segments(["1A OpenGL 交互","1B DX11 实机画质","AB 分屏对比"], self.set_viewport_mode)
        contents.addWidget(row(modes, None, self.connect_btn, button("🔄 重载",self.reload),
                               button("💾 保存标记 & 热刷新",self.save_current_timeline,True),
                               button("📄 导出配置 (Lua/Py)",self.show_export_dialog),
                               button("⚡ 战斗代码片段",lambda: self.show_export_dialog(1))))
        split = QSplitter()
        contents.addWidget(split,1)
        left, l = column(True)
        self.count = label("", "badge")
        l.addWidget(row(label("地图单位模型","title"),None,self.count))
        self.search = QLineEdit(placeholderText="搜索单位名 / 编号 / MDX")
        self.search.textChanged.connect(self.filter_units)
        l.addWidget(self.search)
        filters, self.filter_group = segments(["全部","玩家单位","进攻怪物","已标记"],self.filter_units)
        l.addWidget(filters)
        self.units = QListWidget()
        self.units.currentItemChanged.connect(lambda item, old: self.load_unit(item.data(Qt.UserRole)) if item else None)
        l.addWidget(self.units)
        split.addWidget(left)
        center, mid = column()
        split.addWidget(center)
        self.viewport = (_OfflineViewport if QApplication.platformName() in ("offscreen","minimal")
                         else UnitTimelineGLViewport)(self)
        self.dx11 = Dx11LivePreviewPane(self)
        self.views = QSplitter()
        self.views.addWidget(self.viewport)
        self.views.addWidget(self.dx11)
        self.views.setChildrenCollapsible(False)
        self.dx11.hide()
        cameras = [button(title,lambda y=y,p=p:self.viewport.camera(y,p))
                   for title,y,p in (("正面",90,5),("侧面",0,5),("俯视",0,90),("背面",-90,5))]
        self.toggles = {k:check(k,v,lambda value,k=k:self.toggle(k,value))
                        for k,v in self.viewport.flags.items()}
        mid.addWidget(row(*cameras,None,*self.toggles.values()))
        mid.addWidget(self.views,1)
        self.socket = combo(QUICK_SOCKETS,"Origin")
        self.socket.activated.connect(lambda i:self.assign_socket(self.socket.itemText(i)))
        self.pick = check("3D点选骨骼",False,lambda _:self.viewport.update())
        mid.addWidget(row(label("投射骨骼"),self.socket,self.pick))
        mid.addWidget(grid([button(k,lambda k=k:self.assign_socket(k)) for k in QUICK_SOCKETS], 4))
        self.play_btn = button("▶ 播放",self.play,True)
        self.loop, self.align = QCheckBox("循环"), QCheckBox("对齐帧")
        self.loop.setChecked(True)
        self.align.setChecked(True)
        self.speed = combo(["0.25x","0.5x","1.0x","1.5x","2.0x"],"1.0x")
        mid.addWidget(row(self.play_btn,button("⏮",lambda:self.seek(0)),button("◀ 帧",lambda:self.step(-1)),
                          button("帧 ▶",lambda:self.step(1)),self.loop,self.align,self.speed))
        adds = []
        for k,t,title,color in zip(KEYS,TIMELINE_TRACKS,LABELS,COLORS):
            b = button(f"+ {title} [{k}]",lambda t=t:self.add_marker(t))
            b.setStyleSheet(f"QPushButton {{color:{color};border:1px solid {color};}}")
            adds.append(b)
        mid.addWidget(grid(adds,3))
        self.timeline = MultiTrackTimelineWidget(self)
        self.timeline.scrubbed.connect(self.seek)
        self.timeline.picked.connect(self.select_marker)
        self.timeline.moved.connect(self.move_marker)
        mid.addWidget(self.timeline)
        self.tabs = QTabWidget()
        split.addWidget(self.tabs)
        self.actions = QListWidget()
        self.actions.currentRowChanged.connect(self.choose_sequence)
        self.tabs.addTab(self.actions,"动作")
        self.marker_scroll, self.attack_scroll = QScrollArea(), QScrollArea()
        for scroll,title in ((self.marker_scroll,"标记"),(self.attack_scroll,"攻击模式")):
            scroll.setWidgetResizable(True)
            self.tabs.addTab(scroll,title)
        bones, bones_box = column()
        self.bones = QListWidget()
        search = QLineEdit(placeholderText="搜索挂点 / 骨骼")
        search.textChanged.connect(self.filter_bones)
        self.bones.itemClicked.connect(lambda item:self.assign_socket(item.data(Qt.UserRole)))
        bones_box.addWidget(search)
        bones_box.addWidget(self.bones)
        self.tabs.addTab(bones,"骨骼")
        split.setSizes([245,720,344])
        split.setStretchFactor(1,1)
        split.setChildrenCollapsible(False)
        self.status = label("")
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        box.addWidget(self.status)

    def _emit_log(self, level, msg):
        if self._on_log is not None:
            self._on_log(level, msg)

    def reload(self, force=False):
        cfg = self.get_cfg()
        root = getattr(cfg, "project_dir", None) or getattr(cfg, "project_path", None)
        self.set_asset_paths(getattr(cfg, "war3_dir", None), getattr(cfg, "map_lni_dir", None),
                             root, force=True)

    def set_asset_paths(self, war3_dir, map_lni_dir, project_dir, *, force=False):
        root = Path(project_dir).resolve() if project_dir else None
        if not war3_dir:
            try:
                war3_dir = detect_war3_dir()
            except OSError as exc:
                self._emit_log("WARN", str(exc))
        war3 = Path(war3_dir) if war3_dir else None
        lni = Path(map_lni_dir) if map_lni_dir else None
        if root and not lni:
            tables = sorted((root / "dist" / "maps").glob("*/table/unit.ini"))
            lni = next((p.parent.parent for p in tables if p.is_file()), None)
        paths = (war3, lni, root)
        if not force and paths == self._asset_paths:
            return
        if self.docs and not self.confirm_leave():
            return
        self.play(False)
        self.root = root
        self._asset_paths = None
        self._pose_key = self._pose_value = None
        if isinstance(self.viewport, UnitTimelineGLViewport):
            self.viewport.release_textures()
        self.assets = self.root/"assets" if self.root else None
        self.path_info.setText(str(self.root or "尚未选择项目"))
        self.path_info.setToolTip(self.path_info.text())
        self.docs.clear()
        self.saved.clear()
        self.units.clear()
        self.catalog.clear()
        self.fx_path = None
        self.viewport.launch_key = None
        self.code = self.selected = self.mode_id = ""
        self.doc = self.model = None
        self.actions.clear()
        self.bones.clear()
        self.preview = {}
        self.status.setText("请在项目工作台选择地图，或先放置单位")
        try:
            if self.root:
                self.catalog = {u["unit_code"]:u for u in scan_map_units_catalog(self.root,lni)}
            self.loader.configure(war3, lni, root)
            self._asset_paths = paths
        except Exception as exc:
            self.status.setText(str(exc))
            self._emit_log("WARN", str(exc))
        for code in self.catalog:
            item = QListWidgetItem(self.units)
            item.setData(Qt.UserRole,code)
            item.setSizeHint(QSize(180,61))
            u = self.catalog[code]
            title = label(u["name"], "title")
            title.setTextFormat(Qt.PlainText)
            title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            cat = {"player":"玩家","enemy":"怪物","boss":"首领"}[u["category"]]
            info = label("")
            info.setObjectName("stats")
            info.setTextFormat(Qt.PlainText)
            info.setStyleSheet("color:#8ba4c6")
            card, box = column()
            box.setContentsMargins(6,2,6,2)
            box.setSpacing(1)
            box.addWidget(row(title,label(cat,"badge")))
            box.addWidget(info)
            card.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.units.setItemWidget(item,card)
        self.filter_units()
        if self.units.count():
            self.units.setCurrentRow(next((i for i in range(self.units.count()) if not self.units.item(i).isHidden()),0))
        else:
            self.refresh()

    def filter_units(self, *_):
        f, query = self.filter_group.checkedId(), self.search.text().casefold()
        count = 0
        for i in range(self.units.count()):
            item = self.units.item(i)
            code = item.data(Qt.UserRole)
            u = self.catalog[code]
            player = u["category"]=="player"
            doc = self.docs.get(code)
            n, a = (len(doc.markers),len(doc.attack_modes)) if doc else (u["marker_count"],u["attack_mode_count"])
            self.units.itemWidget(item).findChild(QLabel,"stats").setText(f"{code}    ◆ {n}   ⚔ {a}")
            item.setToolTip(u["model_path"])
            match = query in (code+u["name"]+u["model_path"]).casefold()
            show = match and (True,player,not player,bool(n or a))[f]
            item.setHidden(not show)
            count += int(show)
        self.count.setText(str(count))

    def timeline_path(self, code):
        if not self.assets or not code or Path(code).name != code or ":" in code or code in (".",".."):
            raise ValueError("无效项目或单位编号")
        return self.assets/"timelines"/(code+".unit_timeline.json")

    def load_unit(self, code):
        self.play(False)
        self._pose_key = self._pose_value = None
        self.selected = self.mode_id = ""
        self.doc = self.model = None
        self.code = code
        u = self.catalog[code]
        try:
            if code not in self.docs:
                path = self.timeline_path(code)
                if not path.exists() and u["timeline_path"]:
                    path = Path(u["timeline_path"])
                doc = (UnitTimelineDocument.from_file(path) if path.is_file() else
                       UnitTimelineDocument.new_for_unit(code,u["name"],u["category"],u["model_path"],u["scale"]))
                if doc.data["unit_code"] != code or doc.validate():
                    raise ValueError("单位时间轴无效")
                self.docs[code], self.saved[code] = doc, doc.to_dict()
            self.doc = self.docs[code]
        except Exception as exc:
            self.status.setText(f"读取失败 · {exc}")
            self.actions.clear()
            self.bones.clear()
            self.refresh()
            return
        if isinstance(self.viewport, UnitTimelineGLViewport):
            self.viewport.release_textures()
        self.scale = min(100.,self.doc.data["scale"])
        sequences, sockets = [], []
        try:
            path = self.doc.data["model_path"]
            if path:
                self.model = self.loader.load_mdx_textured(path)
            if self.model:
                sequences, sockets = self.model.list_sequences(), self.model.list_sockets()
        except Exception as exc:
            self._emit_log("WARN", str(exc))
            self.model = None
        self.status.setText(path if self.model else "离线线框预览 · 未找到可用的 MDX / MPQ")
        self.sequences = list(sequences)
        for m in self.doc.markers:
            if not any(s["name"] == m["sequence"] for s in self.sequences):
                self.sequences.append(dict(name=m["sequence"],duration_ms=max(1200,m["time_ms"]+m["duration_ms"]),index=-1))
        if not self.sequences:
            self.sequences = [dict(name="Attack 1",duration_ms=1200,index=0)]
        with QSignalBlocker(self.actions):
            self.actions.clear()
            for seq in self.sequences:
                self.actions.addItem(seq["name"])
        self.socket.clear()
        self.bones.clear()
        names = {s["name"]: f'{s["kind"]} · #{s["obj_id"]}' for s in sockets}
        for name in QUICK_SOCKETS:
            names.setdefault(name,"快捷挂点")
        for name,desc in names.items():
            self.socket.addItem(name)
            item = QListWidgetItem(f"{name}   {desc}", self.bones)
            item.setData(Qt.UserRole,name)
        self.socket.setCurrentText("Origin")
        self.actions.setCurrentRow(next((i for i,s in enumerate(self.sequences)
                                         if "attack" in s["name"].lower()),0))
        self.refresh()

    def choose_sequence(self, index):
        if index < 0:
            return
        self.play(False)
        seq = self.sequences[index]
        self.sequence, self.seq_index = seq["name"], seq["index"]
        self.duration_ms = max(1,seq["duration_ms"])
        self.selected = ""
        self.seek(0)
        self.marker_editor()

    def pose(self):
        if self.model and self.seq_index >= 0:
            try:
                key = (id(self.model), self.seq_index, int(round(self.time_ms)))
                if key != self._pose_key:
                    self._pose_value = self.model.evaluate_sequence_pose(self.seq_index, self.time_ms)
                    self._pose_key = key
                return self._pose_value
            except Exception as exc:
                self.status.setText(f"姿态不可用 · {exc}")
                self.model = None
        return None

    def markers(self):
        return [m for m in self.doc.markers if m["sequence"]==self.sequence] if self.doc else []

    def seek(self, ms):
        self.time_ms = min(self.duration_ms,max(0.,ms))
        self.viewport.update()
        self.timeline.update()

    def snap(self, ms):
        if self.align.isChecked() and ms < self.duration_ms:
            ms = round(ms/FRAME)*FRAME
        return min(self.duration_ms,max(0.,ms))

    def step(self, n):
        self.play(False)
        self.seek((round(self.time_ms/FRAME)+n)*FRAME)

    def play(self, enabled=None):
        if enabled is None:
            enabled = not self.clock.isActive()
        if enabled and self.doc:
            if self.time_ms >= self.duration_ms:
                self.seek(0)
            self.last_time = time.monotonic()
            self.clock.start()
        else:
            self.clock.stop()
        self.play_btn.setText("Ⅱ 暂停" if self.clock.isActive() else "▶ 播放")

    def advance(self):
        now = time.monotonic()
        t = self.time_ms+(now-self.last_time)*1000*float(self.speed.currentText()[:-1])
        self.last_time = now
        if t >= self.duration_ms:
            if self.loop.isChecked():
                t %= self.duration_ms
            else:
                self.play(False)
        self.seek(t)

    def keyPressEvent(self, event):
        if self.stack.currentIndex() or event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            return super().keyPressEvent(event)
        key = event.key()
        if key == Qt.Key_Space:
            self.play()
        elif key in (Qt.Key_Left,Qt.Key_Right):
            self.step(1 if key==Qt.Key_Right else -1)
        elif key in map(ord,KEYS):
            self.add_marker(TIMELINE_TRACKS[KEYS.index(chr(key))])
        else:
            super().keyPressEvent(event)

    def filter_bones(self, text):
        for i in range(self.bones.count()):
            item = self.bones.item(i)
            item.setHidden(text.lower() not in item.text().lower())

    def assign_socket(self, name):
        if self.socket.findText(name)<0:
            self.socket.addItem(name)
        self.socket.setCurrentText(name)
        if self.selected:
            self.edit(self.selected, {"socket_name":name})
            self.marker_editor()
        self.viewport.update()

    def toggle(self, k, value):
        self.viewport.flags[k] = value
        if k=="攻击范围" and hasattr(self,"range_check"):
            for control in (self.toggles[k], self.range_check):
                with QSignalBlocker(control):
                    control.setChecked(value)
        self.viewport.update()

    def set_viewport_mode(self, mode):
        if isinstance(mode,str):
            mode = {"1a":0,"opengl":0,"1b":1,"dx11":1,"ab":2,"split":2}[mode.lower()]
        target = self.view_group.button(mode)
        with QSignalBlocker(target):
            target.setChecked(True)
        self.viewport.setVisible(mode!=1)
        self.dx11.setVisible(mode!=0)
        if mode==2:
            self.views.setSizes([400,400])
        if mode:
            self.dx11.request()
            self.dx11.poll()

    def dirty_codes(self):
        return [k for k,d in self.docs.items() if d.data != self.saved[k]]

    def refresh(self, rebuild=True):
        self.badge.setText(self.code or "未选择")
        n = len(self.dirty_codes())
        self.dirty.setText(f"未保存 ({n})" if n else "已同步到本地" if self.doc and self.doc.file_path else "无改动")
        self.dirty.setStyleSheet("color:#ffc45d;background:#322619;padding:5px;border-radius:7px" if n else "color:#63dbbd")
        self.filter_units()
        self.preview = {}
        if self.doc:
            for i,s in enumerate(self.sequences):
                count = sum(m["sequence"]==s["name"] for m in self.doc.markers)
                self.actions.item(i).setText(f'{s["name"]}    {s["duration_ms"]:.0f} ms    ◆ {count}')
            try:
                self.preview = self.doc.simulate_attack_preview(self.distance)
            except ValueError as exc:
                self.status.setText(str(exc))
        if rebuild:
            self.marker_editor()
            self.attack_editor()
        self.timeline.update()
        self.viewport.update()

    def add_marker(self, track):
        if not self.doc:
            return
        self.play(False)
        t = self.snap(self.time_ms)
        m = self.doc.add_marker(self.sequence,track,t,norm_p=t/self.duration_ms,
                                duration_ms=min(180,self.duration_ms-t) if track=="slash_window" else 0.,
                                socket_name=self.socket.currentText())
        self.select_marker(m["id"])
        self.refresh(False)

    def select_marker(self, key):
        self.selected = key
        m = next(m for m in self.markers() if m["id"]==key)
        self.seek(m["time_ms"])
        self.selected = ""
        self.assign_socket(m["socket_name"])
        self.selected = key
        self.marker_editor()
        self.tabs.setCurrentIndex(1)

    def move_marker(self,key,t,d):
        self.edit(key,dict(time_ms=t,duration_ms=d))
        self.marker_editor()

    def edit(self, key, patch, attack=False):
        if not self.doc:
            return
        rows = self.doc.attack_modes if attack else self.doc.markers
        old = next((r for r in rows if r["id"]==key),None)
        if old is None:
            return
        if "time_ms" in patch:
            patch["norm_p"] = min(1.,patch["time_ms"]/self.duration_ms)
        if all(old[k]==v for k,v in patch.items()):
            return
        if attack:
            self.mode_id = key
            self.doc.update_attack_mode(key,patch)
        else:
            self.doc.update_marker(key,patch)
            if "time_ms" in patch:
                self.seek(patch["time_ms"])
        self.refresh(False)

    def replace_panel(self, scroll, widget):
        old = scroll.takeWidget()
        if old:
            old.deleteLater()
        scroll.setWidget(widget)

    def marker_editor(self):
        w, box = column()
        self.replace_panel(self.marker_scroll,w)
        items = self.markers()
        if not items:
            self.selected = ""
            box.addWidget(label("在时间轴定位后，点击下方按钮添加标记。"))
            box.addStretch()
            return
        chooser = combo([f'{LABELS[TIMELINE_TRACKS.index(m["track"])]} · {m["time_ms"]:.0f} ms' for m in items])
        chooser.setCurrentIndex(next((i for i,m in enumerate(items) if m["id"]==self.selected),-1))
        chooser.setPlaceholderText("选择标记")
        chooser.activated.connect(lambda i:self.select_marker(items[i]["id"]))
        box.addWidget(chooser)
        if chooser.currentIndex() < 0:
            self.selected = ""
            box.addStretch()
            return
        m = items[chooser.currentIndex()]
        form = QFormLayout()
        box.addLayout(form)
        for field,title in zip(("track","time_ms","duration_ms","socket_name","vfx_path","scale","offset_xyz",
                                "hitstop_ms","shake_amp","unit_pbr_fx","note"),
                               ("轨道","时间 ms","时长 ms","挂点","特效文件","缩放","偏移 XYZ","停顿 ms","震屏","材质特效","备注")):
            form.addRow(title,self.field(m,field,False))
            if field=="vfx_path":
                form.addRow(button("✨ 编辑此特效",self.edit_vfx))
        box.addWidget(button("删除标记",self.delete_selected))
        box.addStretch()

    def field(self, data, key, attack):
        value = data[key]
        def commit(v):
            self.edit(data["id"],{key:v},attack)
        choices = {"track":TIMELINE_TRACKS,"unit_pbr_fx":UNIT_SHADER_FX_MODES,
                   "trigger":("on_cast","on_hit","on_launch"),"damage_basis":("base","final"),
                   "decay_curve":("mul","linear","custom")}
        if key=="socket_name":
            w = combo([self.socket.itemText(i) for i in range(self.socket.count())],value)
            w.textActivated.connect(self.assign_socket)
            return w
        if key in choices:
            w = combo(choices[key],value)
            w.textActivated.connect(commit)
            return w
        if isinstance(value,bool):
            return check("",value,commit)
        if isinstance(value,(int,float)):
            integer = key in ("max_depth","split_count","max_bounces")
            w = QSpinBox() if integer else QDoubleSpinBox()
            if not integer:
                w.setDecimals(4)
                w.setSingleStep(.05 if abs(value)<10 else 1)
            bounds = {"time_ms":(0,self.duration_ms),"duration_ms":(0,self.duration_ms),"scale":(.0001,10000),
                      "hitstop_ms":(0,200),"shake_amp":(0,2),"damage_ratio":(0,5),"search_radius":(0,2400),
                      "max_bounces":(0,16),"per_hop_decay":(0,1),"min_ratio":(0,1),"missile_speed":(100,6000),
                      "arc_height":(0,800),"cone_angle_deg":(10,360),"split_count":(1,12),"max_depth":(0,4),
                      "proj_scale":(.1,5),"hit_scale":(.1,5),"hit_duration":(0,10),"yaw_offset_deg":(-180,180)}
            w.setRange(*bounds[key])
            w.setKeyboardTracking(False)
            w.setValue(value)
            w.valueChanged.connect(commit)
            return w
        array = isinstance(value,list)
        w = QLineEdit(", ".join(map(str,value)) if array else value)
        def finish():
            try:
                v = w.text()
                if array:
                    v = [float(s) for s in v.split(",")] if v.strip() else []
                    if not all(math.isfinite(x) for x in v) or (key=="offset_xyz" and len(v)!=3):
                        raise ValueError
                    if key=="custom_ratios" and not all(0<=x<=5 for x in v):
                        raise ValueError
                commit(v)
            except ValueError:
                self.status.setText("请检查逗号分隔的数值")
                w.setText(", ".join(map(str,data[key])))
        w.editingFinished.connect(finish)
        if key.endswith("_vfx") or key=="vfx_path":
            def browse():
                path,_ = QFileDialog.getOpenFileName(self,"特效文件",str(self.assets/"vfx"),"VFX (*.mmrfx *.mdx)")
                if path:
                    file = Path(path)
                    w.setText(file.relative_to(self.assets).as_posix() if file.is_relative_to(self.assets) else path)
                    finish()
            return row(w,button("…",browse))
        return w

    def attack_editor(self):
        w, box = column()
        self.replace_panel(self.attack_scroll,w)
        self.range_check = check("3D 范围预览", self.viewport.flags["攻击范围"],
                                 lambda value: self.toggle("攻击范围", value))
        distance = QSlider(Qt.Horizontal)
        distance.setRange(100,1400)
        distance.setValue(self.distance)
        readout = label(str(self.distance),"badge")
        def change(v):
            readout.setText(str(v))
            self.distance = v
            self.refresh(False)
        distance.valueChanged.connect(change)
        box.addWidget(row(self.range_check,label("靶距"),distance,readout))
        box.addWidget(label("快捷组合预设","title"))
        presets = list(ATTACK_MODE_PRESETS)
        box.addWidget(grid([button(v["name"],lambda k=k:self.add_attack_mode(k))
                            for k,v in ATTACK_MODE_PRESETS.items()], 3))
        types = combo([m["name"] for m in ATTACK_MODE_PRESETS.values()])
        box.addWidget(row(types,button("+ 添加",lambda:self.add_attack_mode(presets[types.currentIndex()]),True)))
        labels = dict(name="名称",trigger="触发",damage_ratio="派生伤害比例",search_radius="搜索半径",
                      max_bounces="弹射次数",per_hop_decay="每跳衰减",decay_curve="衰减曲线",
                      min_ratio="最低比例",custom_ratios="逐跳比例",missile_speed="弹道速度",
                      arc_height="弧高",cone_angle_deg="锥角 °",split_count="分裂数",
                      allow_repeat_bounce="允许重复",exclude_prev_target="排除上一跳",damage_basis="伤害基准",
                      max_depth="递归深度",affect_buildings="波及建筑",trigger_reflect="触发反伤",
                      cast_vfx="施法特效",proj_vfx="弹道特效",hit_vfx="命中特效",decal_vfx="贴花特效",
                      proj_scale="弹道缩放",hit_scale="命中缩放",hit_duration="命中时长 s",yaw_offset_deg="朝向偏角")
        for i,m in enumerate(self.doc.attack_modes if self.doc else []):
            card, layout = column(True)
            key = m["id"]
            layout.addWidget(row(self.field(m,"enabled",True),
                                 button(f'{i+1} · {m["name"]}',lambda k=key:self.select_mode(k)),
                                 button("↑",lambda k=key,j=i:self.reorder(k,j-1)),
                                 button("↓",lambda k=key,j=i:self.reorder(k,j+1)),
                                 button("×",lambda k=key:self.remove_mode(k))))
            basic = QFormLayout()
            layout.addLayout(basic)
            more = QWidget()
            advanced = QFormLayout(more)
            more.hide()
            layout.addWidget(check("进阶规则 & VFX 特效覆盖",False,more.setVisible))
            layout.addWidget(more)
            form = basic
            for field,title in labels.items():
                if field=="damage_basis":
                    form = advanced
                form.addRow(title,self.field(m,field,True))
            box.addWidget(card)
        box.addStretch()

    def select_mode(self,key):
        self.mode_id = key
        self.status.setText("实机预览攻击模式 · "+key)

    def add_attack_mode(self,kind):
        if self.doc:
            self.select_mode(self.doc.add_attack_mode(kind)["id"])
            self.tabs.setCurrentIndex(2)
            self.refresh()

    def reorder(self,key,index):
        if 0<=index<len(self.doc.attack_modes):
            self.doc.reorder_attack_mode(key,index)
            self.refresh()

    def remove_mode(self,key):
        self.doc.delete_attack_mode(key)
        self.mode_id = ""
        self.refresh()

    def delete_selected(self):
        if self.stack.currentIndex():
            self.composer_action("delete_selected")
        elif self.doc and self.tabs.currentIndex()==2:
            if self.mode_id and any(m["id"]==self.mode_id for m in self.doc.attack_modes):
                self.remove_mode(self.mode_id)
        elif self.doc and self.selected:
            self.doc.delete_marker(self.selected)
            self.selected = ""
            self.refresh()

    def undo(self):
        if self.stack.currentIndex():
            self.composer_action("undo")
        elif self.doc:
            self.doc.undo()
            self.refresh()

    def redo(self):
        if self.stack.currentIndex():
            self.composer_action("redo")
        elif self.doc:
            self.doc.redo()
            self.refresh()

    def save_current_timeline(self):
        return self.save_code(self.code) if self.doc else False

    def save_code(self,code):
        doc = self.docs[code]
        try:
            path = doc.save(self.timeline_path(code))
            self.saved[code] = doc.to_dict()
            self.catalog[code].update(marker_count=len(doc.markers),attack_mode_count=len(doc.attack_modes),
                                      has_timeline=True,timeline_path=str(path))
        except (OSError,ValueError,TypeError) as exc:
            self.status.setText(f"未保存 · {exc}")
            return False
        self.refresh(False)
        msg = "已保存 · "+str(path)
        if self.bridge.connected:
            try:
                sent = self.bridge.send_re_unit_timeline_reload(code,doc.to_dict())
                msg += " · 已发送热刷新" if sent else " · 热刷新发送失败"
            except Exception as exc:
                msg += f" · 热刷新失败 {exc}"
        self.status.setText(msg)
        return True

    def confirm_leave(self):
        dirty = self.dirty_codes()
        if not dirty:
            return True
        answer = QMessageBox.question(self,"未保存的时间轴",f"保存 {len(dirty)} 个单位的修改？",
                                      QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Cancel)
        return answer==QMessageBox.Discard or (answer==QMessageBox.Save and all(self.save_code(k) for k in dirty))

    def show_export_dialog(self,index=0):
        if not self.doc:
            return
        try:
            texts = (self.doc.export_lua_config(),self.doc.export_python_snippet())
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        dlg = QDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.setWindowTitle("导出配置 · "+self.code)
        dlg.resize(700,520)
        layout = QVBoxLayout(dlg)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        code = self.code
        for name,text in zip(("Lua 配置","Python 战斗代码片段"),texts):
            edit = QPlainTextEdit(text)
            edit.setReadOnly(True)
            tabs.addTab(edit,name)
        tabs.setCurrentIndex(index)
        def save():
            i = tabs.currentIndex()
            path,_ = QFileDialog.getSaveFileName(dlg,"保存配置",code+(".lua",".py")[i])
            if path:
                try:
                    Path(path).write_text(texts[i],encoding="utf8")
                except OSError as exc:
                    QMessageBox.warning(dlg,"保存失败",str(exc))
        layout.addWidget(row(None,button("复制",lambda:QApplication.clipboard().setText(texts[tabs.currentIndex()])),
                             button("保存文件",save,True),button("关闭",dlg.close)))
        dlg.show()
        return dlg

    def workspace(self,index):
        self.play(False)
        if index and self.composer is None:
            try:
                from .vfx_composer_widget import QtVfxComposerWidget
                self.composer = QtVfxComposerWidget(bridge=self.bridge)
                self.composer.sig_mmrfx_saved.connect(self.fx_saved)
                host, layout = column()
                layout.addWidget(row(label(".mmrfx v3","title"),None,button("打开特效",self.open_fx),
                                     button("保存特效 & 热刷新",self.save_fx,True)))
                scroll = QScrollArea()
                scroll.setWidgetResizable(True)
                scroll.setWidget(self.composer)
                layout.addWidget(scroll,1)
                self.stack.addWidget(host)
            except Exception as exc:
                self.status.setText(f"特效工坊不可用 · {exc}")
                index = 0
        if not index:
            self.composer_action("pause")
        target = self.workspace_group.button(index)
        with QSignalBlocker(target):
            target.setChecked(True)
        self.stack.setCurrentIndex(index)

    def composer_action(self,name):
        action = getattr(self.composer,name,None)
        if callable(action):
            action()

    def edit_vfx(self):
        m = next((m for m in self.markers() if m["id"]==self.selected),None)
        if m:
            self.workspace(1)
            if self.composer and m["vfx_path"]:
                path = Path(m["vfx_path"])
                self.open_fx((self.root if path.parts[:1]==("assets",) else self.assets)/path)

    def open_fx(self,path=None):
        if not path:
            path,_ = QFileDialog.getOpenFileName(self,"打开特效",str(self.assets or ""),"MMRFX (*.mmrfx)")
        if path and self.composer:
            try:
                path = Path(path)
                if path.suffix.lower()!=".mmrfx" or path.stat().st_size>4*1024*1024:
                    raise ValueError("请选择 4 MB 以内的 .mmrfx")
                if not self.composer.load_mmrfx_file(path):
                    raise ValueError("无效的 .mmrfx")
                self.fx_path = path
                self.status.setText(str(path))
            except (OSError,ValueError,TypeError) as exc:
                self.status.setText(f"打开失败 · {exc}")

    def fx_saved(self, path, runtime):
        self.fx_path = Path(path)
        self.status.setText(f"已保存 · {path}")

    def save_fx(self):
        path = self.fx_path
        if not path:
            path,_ = QFileDialog.getSaveFileName(self,"保存特效",str(self.assets/"vfx" if self.assets else ""),
                                                 "MMRFX (*.mmrfx)")
        if path:
            try:
                path = Path(path).with_suffix(".mmrfx")
                if not self.composer.save_mmrfx(path):
                    raise ValueError("特效校验或保存失败")
                # The composer sends its normalized v3 runtime once, respecting auto_hot_reload.
            except Exception as exc:
                self.status.setText(str(exc))

    def save_now(self):
        return self.save_fx() if self.stack.currentIndex() else self.save_current_timeline()

    def connect_live(self):
        if self.bridge.connected:
            self.bridge.close()
        else:
            self.bridge.connect_async()
        self.poll()

    def poll(self):
        self.connect_btn.setText("● 已连接 15679" if self.bridge.connected else "连接 15679")
        if self.dx11.isVisible():
            self.dx11.poll()

    def showEvent(self,event):
        super().showEvent(event)
        if not self._closed:
            self.poller.start()

    def hideEvent(self,event):
        self.clock.stop()
        self.composer_action("pause")
        self.poller.stop()
        self.play_btn.setText("▶ 播放")
        super().hideEvent(event)

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self.play(False)
        self.poller.stop()
        self._pose_key = self._pose_value = None
        self.composer_action("shutdown")
        if self.composer:
            self.composer.close()
        for timer in self.findChildren(QTimer):
            timer.stop()
        if isinstance(self.viewport,UnitTimelineGLViewport):
            self.viewport.release_textures()
        if self.owns_bridge:
            self.bridge.destroy()

