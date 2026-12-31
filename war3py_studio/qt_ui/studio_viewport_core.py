"""Shared Qt preview widgets and compatibility-profile GL stage (GUI thread only)."""
from __future__ import annotations

import base64
import ctypes
import json
import math
import mmap
import struct
import time
from contextlib import contextmanager, suppress
from pathlib import Path

import numpy as np
from OpenGL import GL
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QOpenGLContext, QPainter, QPixmap, QSurfaceFormat, QVector3D
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from . import terrain_gl as terrain
from . import terrain_gl_pipeline as pipeline
from ..terrain_editor import store

__all__ = ["Dx11LivePreviewHost", "Dx11LiveShmReader", "StudioStageRenderer", "StudioWorld3DPreviewHost"]

def _field(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def _latest(bridge):
    for key in ("get_dx11_preview_frame", "get_re_dx11_preview_frame", "get_latest_re_dx11_preview_frame",
                "latest_re_dx11_preview_frame", "re_dx11_preview_frame",
                "get_re_dx11_preview", "latest_re_dx11_preview"):
        source = getattr(bridge, key, None)
        if source is not None:
            return source() if callable(source) else source
    return None


def _png(payload):
    if not isinstance(payload, (str, bytes)) or len(payload) > 96 << 20:
        raise ValueError("帧数据为空或过大")
    raw = base64.b64decode(payload, validate=True)
    if raw[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" or len(raw) < 33:
        raise ValueError("无效的 PNG 帧")
    size = struct.unpack_from(">II", raw, 16)
    if not all(1 <= n <= 4096 for n in size):
        raise ValueError("帧尺寸超限")
    image = QImage.fromData(raw, "PNG")
    if (image.width(), image.height()) != size:
        raise ValueError("PNG 解码失败")
    return QPixmap.fromImage(image)


def _is_connected(bridge):
    try:
        state = getattr(bridge, "connected", False)
        return bool(state() if callable(state) else state)
    except Exception:
        return False



class Dx11LiveShmReader:
    NAME = r"Local\MMR_DX11_LIVE_FRAME_V1"
    HEADER = struct.Struct("<5I2i7I2q3I")
    SLOT = 960 * 540 * 4
    SIZE = 128 + 2 * SLOT

    def __init__(self, shm_name=NAME, buffer=None):
        self.name = shm_name
        self._buffer = buffer
        self._mapping = None
        self._retry_at = 0
        self._heartbeat = None
        self._seq = None
        if hasattr(ctypes, "WinDLL"):
            self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            self._kernel.GetTickCount64.restype = ctypes.c_ulonglong
            self._kernel.OpenFileMappingW.argtypes = (ctypes.c_uint, ctypes.c_int, ctypes.c_wchar_p)
            self._kernel.OpenFileMappingW.restype = ctypes.c_void_p
            self._kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
            self._clock = self._kernel.GetTickCount64
        else:
            self._kernel = None
            self._clock = lambda: time.monotonic_ns() // 1_000_000

    def _open(self):
        if self._buffer is not None:
            return self._buffer
        if self._kernel is None:
            return None
        # Hold the existing object while mmap opens it, so probing never creates it.
        handle = self._kernel.OpenFileMappingW(6, False, self.name)
        if not handle:
            return None
        try:
            return mmap.mmap(-1, self.SIZE, tagname=self.name, access=mmap.ACCESS_WRITE)
        finally:
            self._kernel.CloseHandle(handle)

    @property
    def live(self):
        return self._seq is not None

    def close(self):
        mapping, self._mapping = self._mapping, None
        self._seq = None
        if mapping is not None and self._heartbeat is not None:
            with suppress(ValueError, OSError, struct.error, TypeError, BufferError):
                if struct.unpack_from("<q", mapping, 64)[0] == self._heartbeat:
                    struct.pack_into("<q", mapping, 64, 0)
        self._heartbeat = None
        if mapping is not None and mapping is not self._buffer:
            mapping.close()

    def read(self, width, height):
        now = self._clock()
        try:
            if self._mapping is None:
                if now < self._retry_at:
                    return None
                self._retry_at = now + 500
                self._mapping = self._open()
                self._last_new = now
            data = self._mapping
            if data is None:
                return None
            if len(data) != self.SIZE:
                raise ValueError
            for _ in range(2):
                header = self.HEADER.unpack_from(data)
                if header[:5] != (0x31464C4D, 1, 960, 540, self.SLOT) or header[-1]:
                    raise ValueError
                slot, seq, w, h, stride, fmt = header[5:11]
                if now - self._last_new > 1500 and (seq == self._seq or not self.live):
                    raise ValueError
                if self._heartbeat is None or now - self._heartbeat >= 125:
                    struct.pack_into("<II", data, 72, max(160, min(width, 960)),
                                     max(90, min(height, 540)))
                    struct.pack_into("<q", data, 64, now)
                    self._heartbeat = now
                # An idle producer needs a heartbeat before it can replace stale pixels.
                if not 0 <= self._clock() - header[14] <= 1500 or not header[14]:
                    if self.live:
                        raise ValueError
                    return None
                if (slot not in (0, 1) or fmt not in (1, 2) or not 1 <= w <= 960
                        or not 1 <= h <= 540 or stride < w * 4 or stride * h > self.SLOT):
                    raise ValueError
                if seq == self._seq:
                    return None
                start = 128 + slot * self.SLOT
                pixels = bytes(data[start:start + stride * h])
                check = self.HEADER.unpack_from(data)
                if check[-1]:
                    raise ValueError
                if check[:15] != header[:15]:
                    continue
                image = QImage(pixels, w, h, stride, QImage.Format_RGBA8888).copy()
                if image.isNull():
                    raise ValueError
                self._seq, self._last_new = seq, now
                return QPixmap.fromImage(image.rgbSwapped() if fmt == 1 else image)
        except (OSError, ValueError, TypeError, BufferError, struct.error):
            self.close()
            self._retry_at = now + 500
        return None


def _camera_vectors(eye, focus):
    if not all(isinstance(v, (list, tuple)) and len(v) == 3 and
               all(type(n) in (float, int) and -3.4e38 <= n <= 3.4e38 for n in v)
               for v in (eye, focus)) or math.dist(eye, focus) < 1e-8:
        return None
    return tuple(map(float, eye)), tuple(map(float, focus))


def screen_uv_to_world_pos(u, v, cam_eye, cam_focus, fov_y_deg, aspect,
                           ground_z=0.0) -> tuple[float, float, float] | None:
    """Top-left normalized image coordinates, Z up. Reject non-convergent terrain hits."""
    camera = _camera_vectors(cam_eye, cam_focus)
    if not camera or not all(type(n) in (float, int) for n in (u, v, fov_y_deg, aspect)):
        return None
    if not (0 <= u <= 1 and 0 <= v <= 1 and 0 < fov_y_deg < 180 and 0 < aspect <= 1e6):
        return None
    eye, focus = camera
    forward = np.subtract(focus, eye) / math.dist(focus, eye)
    right = np.cross(forward, (0., 0., 1.))
    length = math.hypot(*right)
    right = right/length if length > 1e-9 else np.array([1., 0., 0.])
    up = np.cross(right, forward)
    scale = math.tan(math.radians(fov_y_deg)*.5)
    ray = forward + scale*((2*u-1)*aspect*right + (1-2*v)*up)
    dx, dy, dz = map(float, ray)
    if abs(dz) < 1e-9:
        return None
    try:
        z = float(ground_z(*focus[:2]) if callable(ground_z) else ground_z)
        for _ in range(16):
            t = (z-eye[2])/dz
            x, y = eye[0]+t*dx, eye[1]+t*dy
            if t <= 0 or not all(math.isfinite(n) for n in (x, y, z, t)):
                return None
            height = float(ground_z(x, y)) if callable(ground_z) else z
            if abs(height-z) < 1e-5:
                return x, y, height
            z = height
    except (ArithmeticError, TypeError, ValueError, LookupError):
        return None
    return None


class _PickCanvas(QLabel):
    picked = Signal(float, float, bool)
    marker = None

    def _pick(self, event, dragging):
        pix = self.pixmap()
        if pix is None or pix.isNull():
            return
        pos = event.position() - self.contentsRect().center()
        u, v = .5 + pos.x()/pix.width(), .5 + pos.y()/pix.height()
        if 0 <= u <= 1 and 0 <= v <= 1:
            self.picked.emit(u, v, dragging)

    def mousePressEvent(self, event):
        self.marker = None
        self.update()
        if event.button() == Qt.LeftButton:
            self._pick(event, False)

    def mouseMoveEvent(self, event):
        if self.marker is not None and event.buttons() & Qt.LeftButton:
            self._pick(event, True)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.marker is None:
            return
        u, v, text = self.marker
        pix = self.pixmap()
        center = self.contentsRect().center()
        x = round(center.x() + (u-.5)*pix.width())
        y = round(center.y() + (v-.5)*pix.height())
        with QPainter(self) as painter:
            painter.setPen(QColor("#7fffd4"))
            painter.drawLine(x-10, y, x+10, y)
            painter.drawLine(x, y-10, x, y+10)
            painter.fillRect(4, 4, self.fontMetrics().horizontalAdvance(text)+14, 25, QColor(0, 0, 0, 175))
            painter.drawText(10, 22, text)


class Dx11LivePreviewHost(QWidget):
    world_picked = Signal(str, float, float, float, bool)
    camera_received = Signal(tuple, tuple, float)

    def __init__(self, get_bridge, *, on_status=None, extra_action=None,
                 extra_label="", frame_size=(800, 520), parent=None, shm_reader=None,
                 get_camera=None, set_camera=None, ground_z=0.0):
        super().__init__(parent)
        self.setObjectName("dx11Host")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._bridge = get_bridge
        self._shm = shm_reader if shm_reader is not None else Dx11LiveShmReader()
        self.destroyed.connect(self._shm.close)
        self._status = on_status or (lambda message: None)
        self.set_frame_size(*frame_size)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.refresh_btn = QPushButton("刷新实机画面")
        self.refresh_btn.clicked.connect(self.request)
        bar.addWidget(self.refresh_btn)
        self.auto = QCheckBox("自动刷新")
        self.auto.setChecked(True)
        bar.addWidget(self.auto)
        self.mode_badge = QLabel("未连接")
        bar.addWidget(self.mode_badge)
        if extra_label:
            self.extra_btn = QPushButton(extra_label)
            if extra_action:
                self.extra_btn.clicked.connect(extra_action)
            bar.addWidget(self.extra_btn)
        bar.addStretch()
        self.get_camera, self.set_camera = get_camera, set_camera
        self.ground_z = ground_z
        self.tool_mode = QComboBox()
        for label, mode in zip(("查看", "放置灯光", "放置贴花", "放置特效"), ("view", "light", "decal", "vfx")):
            self.tool_mode.addItem(label, mode)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        tools.addWidget(self.tool_mode)
        for label, action in (("📷 Studio → 魔兽", self.push_camera), ("🎯 魔兽 → Studio", self.pull_camera),
                              ("🔓 释放魔兽相机", self.release_camera)):
            button = QPushButton(label)
            button.clicked.connect(action)
            tools.addWidget(button)
        self.follow = QCheckBox("跟拍")
        tools.addWidget(self.follow)
        tools.addStretch()
        self.canvas = _PickCanvas()
        self.canvas.picked.connect(self._pick_world)
        self.tool_mode.currentIndexChanged.connect(self._clear_marker)
        self.canvas.setObjectName("viewportCanvas")
        self.canvas.setAlignment(Qt.AlignCenter)
        self.canvas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.canvas.setMinimumSize(160, 100)
        layout.addWidget(self.canvas, 1)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(16)
        self.reset()

    def _clear_marker(self):
        self.canvas.marker = None
        self.canvas.update()

    def _live_camera(self, bridge):
        stats = getattr(bridge, "get_re_stats", lambda: {})()
        dx = _field(stats, "dx11", {})
        camera = _camera_vectors(_field(dx, "cam_eye"), _field(dx, "cam_focus"))
        fov = _field(dx, "fov_y_deg", self._fov)
        if not camera:
            ack = getattr(bridge, "get_last_re_exec_result", lambda op: None)("camera_sync_get")
            result = _field(ack, "result", {}) if _field(ack, "ok") else {}
            camera = _camera_vectors(_field(result, "eye"), _field(result, "target"))
            fov = _field(result, "fov_y_deg", self._fov)
        if camera:
            if type(fov) in (float, int) and 15 <= fov <= 110:
                self._fov = float(fov)
            return (*camera, self._fov)

    def _studio_view(self):
        # Prefer the closest loaded 3D host when several workbenches share a window.
        parent = self.parentWidget()
        while parent is not None:
            for host in parent.findChildren(StudioWorld3DPreviewHost):
                if host.gl_view is not None:
                    return host.gl_view
            parent = parent.parentWidget()
        return None

    def _studio_camera(self):
        view = self._studio_view()
        if view is not None:
            cam = view.cam
            return (cam.basis()[0].tolist(), list(map(float, (cam.target_x, cam.target_y, cam.target_z))),
                    float(cam.fov_y_deg))

    def _position_studio(self, eye, target, fov):
        view = self._studio_view()
        if view is None:
            return
        cam = view.cam
        dx, dy, dz = (a-b for a, b in zip(target, eye))
        cam.target_x, cam.target_y, cam.target_z = target
        cam.distance = math.hypot(dx, dy, dz)
        cam.yaw_deg = math.degrees(math.atan2(dx, dy))
        cam.pitch_deg = math.degrees(math.atan2(-dz, math.hypot(dx, dy)))
        cam.fov_y_deg = fov
        view.update()

    def push_camera(self):
        bridge = self._bridge()
        if not _is_connected(bridge):
            return self._status("未连接魔兽实机")
        camera = self.get_camera() if self.get_camera else self._studio_camera()
        if not camera:
            return self._status("请先载入 Studio 3D 视口")
        eye, target, fov = camera
        if bridge.send_camera_sync(active=True, eye=eye, target=target, fov_y_deg=fov):
            self._fov = fov
        else:
            self._status("推送相机失败")

    def release_camera(self):
        bridge = self._bridge()
        if not _is_connected(bridge) or not bridge.send_camera_sync(active=False):
            self._status("释放相机失败")

    def pull_camera(self):
        bridge = self._bridge()
        if not _is_connected(bridge):
            return self._status("未连接魔兽实机")
        getattr(bridge, "request_camera_sync", lambda: None)()
        self._pull_until = time.monotonic()+2.
        self._apply_camera(bridge)

    def _apply_camera(self, bridge):
        camera = self._live_camera(bridge)
        if camera:
            self._pull_until = 0.
            if self.set_camera:
                self.set_camera(*camera)
            else:
                self._position_studio(*camera)
            self.camera_received.emit(*camera)

    def _pick_world(self, u, v, dragging):
        mode = self.tool_mode.currentData()
        if mode == "view" or self._pixmap is None or self._pixmap.isNull():
            return
        bridge = self._bridge()
        camera = self._live_camera(bridge)
        if not camera:
            self._status("等待实机相机数据")
            return
        hit = screen_uv_to_world_pos(u, v, *camera, self._pixmap.width()/self._pixmap.height(), self.ground_z)
        if hit is None:
            self._clear_marker()
            return
        self.canvas.marker = (u, v, "  ".join(f"{k} {n:.1f}" for k, n in zip("XYZ", hit)))
        self.canvas.update()
        if not dragging:
            self._pick_id = self._pick_id % 0x7ffffffe + 1
        self.world_picked.emit(mode, *hit, dragging)
        if not _is_connected(bridge):
            return
        tag = f"studio_{mode}_{self._pick_id}"
        if mode == "decal":
            sent = bridge.send_depth_decal(self._pick_id, list(hit), [64., 64., 32.])
        elif mode == "light":
            sent = bridge.send_re_light_update(tag, dict(type="point", pos=list(hit),
                                                color=[1., .85, .65], intensity=1.5, range=480.))
        else:
            sent = bridge.send_re_mmrfx_reload(tag, {"layers": [{"type": "ring"}]}, pos=list(hit))
        if sent is False:
            self._status("实机未接受放置请求")

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        self._shm.close()
        self.mode_badge.setText("未连接")
        super().hideEvent(event)

    def shutdown(self):
        self._timer.stop()
        self.reset()

    def set_frame_size(self, w, h):
        self._size = tuple(max(1, min(4096, int(n))) for n in (w, h))

    def reset(self):
        self._shm.close()
        self.mode_badge.setText("未连接")
        self._capture_inflight = False
        self._baseline = self._pixmap = None
        self._last = -math.inf
        self._fov = 42.
        self._pick_id = time.monotonic_ns() % 0x7ffffffe + 1
        self._pull_until = self._next_stats = 0.
        self._clear_marker()
        self.canvas.setText("等待 1B DX11 实机画面")

    def _tick(self):
        bridge = self._bridge()
        connected = _is_connected(bridge)
        now = time.monotonic()
        if connected and (self.follow.isChecked() or self._pull_until > now or self.tool_mode.currentIndex()):
            if now >= self._next_stats:
                getattr(bridge, "request_re_stats", lambda: None)()
                self._next_stats = now + (1/60 if self.follow.isChecked() else .05)
            if self.follow.isChecked() or self._pull_until > now:
                self._apply_camera(bridge)
        was_live = self._shm.live
        if connected and self.isVisible() and (getattr(bridge, "host", "") or "").strip().lower() in (
                "", "localhost", "127.0.0.1"):
            pixmap = self._shm.read(*self._size)
            if self._shm.live:
                self._capture_inflight = False
                if pixmap is not None:
                    now = time.monotonic()
                    if not was_live:
                        self._fps_start, self._frames = now, 0
                        self.mode_badge.setText("SHM 60Hz · 0.0 FPS")
                    else:
                        self._frames += 1
                        elapsed = now - self._fps_start
                        if elapsed >= .5:
                            self.mode_badge.setText(f"SHM 60Hz · {self._frames / elapsed:.1f} FPS")
                            self._fps_start, self._frames = now, 0
                    self._pixmap = pixmap
                    self._scale()
                return
        else:
            self._shm.close()
        if not connected:
            self.mode_badge.setText("未连接")
            self._capture_inflight = False
            return
        self.mode_badge.setText("TCP 15679 PNG (回退)")
        if self._capture_inflight:
            self.poll()
        if self.isVisible() and (was_live or (self.auto.isChecked() and time.monotonic()-self._last >= .5)):
            self.request()

    @staticmethod
    def _frame(bridge):
        frame = _latest(bridge)
        if isinstance(frame, (str, bytes)):
            return frame, frame
        payload = next((_field(frame, k) for k in
                        ("png_base64", "png_b64", "image_base64", "image_b64", "data_base64", "data")
                        if _field(frame, k)), None)
        return (_field(frame, "frame_id"), _field(frame, "seq"),
                _field(frame, "timestamp"), _field(frame, "frame_seq"),
                _field(frame, "updated_at"), _field(frame, "ts_ms"), payload), payload

    def request(self):
        try:
            if self._shm.live:
                self._tick()
                return
            bridge = self._bridge()
            if not _is_connected(bridge):
                self._capture_inflight = False
                self._status("未连接魔兽实机 (15679) · 请先启动并连接实机")
                return
            now = time.monotonic()
            if self._capture_inflight and now-self._last < 2.5:
                return
            self._last = now
            self._baseline, _ = self._frame(bridge)
            self._capture_inflight = True
            if bridge.request_re_dx11_preview_frame(*self._size) is False:
                raise RuntimeError("实机暂不支持或繁忙，截图请求未受理")
        except Exception as exc:
            self._capture_inflight = False
            self._status(str(exc))

    def poll(self):
        if self._shm.live:
            self._tick()
            return
        try:
            key, payload = self._frame(self._bridge())
            if not payload or key == self._baseline:
                if self._capture_inflight and time.monotonic()-self._last >= 2.5:
                    self._capture_inflight = False
                    self._status("实机画面请求超时")
                return
            self._baseline = key
            self._pixmap = _png(payload)
            self._scale()
        except Exception as exc:
            self._status(f"读取实机画面失败：{exc}")
        self._capture_inflight = False

    def _scale(self):
        if self._pixmap:
            self.canvas.setPixmap(self._pixmap.scaled(
                self.canvas.contentsRect().size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scale()


def _headless():
    return QApplication.platformName() in ("offscreen", "minimal")


def _merge_world_catalogs(map_dir: Path, loader) -> tuple[dict, dict, dict]:
    """Merge map custom table/objects overrides onto War3 MPQ unit/doodad catalogs."""
    unit_meta = {k: dict(v) for k, v in (loader.get_unit_slk() or {}).items()}
    unit_names = {k: str(v.get("name") or k) for k, v in unit_meta.items()}
    doodad_meta = {k: dict(v) for k, v in (loader.get_doodad_catalog() or {}).items()}
    if not ((map_dir / "objects").is_dir() or (map_dir / "table").is_dir()):
        return unit_names, unit_meta, doodad_meta
    try:
        from ..object_editor.store import load_map_objects, unquote_lni_value
    except Exception:
        return unit_names, unit_meta, doodad_meta

    def _val(fields: dict, key: str) -> str:
        raw = fields.get(key)
        return unquote_lni_value(str(raw)) if raw is not None else ""

    for entry in load_map_objects(map_dir, "unit"):
        pid = entry.parent_id or entry.obj_id
        base = dict(unit_meta.get(pid, {}))
        name = _val(entry.fields, "Name") or _val(entry.fields, "name") or base.get("name") or entry.obj_id
        unit_names[entry.obj_id] = name
        merged = {
            **base,
            "name": name,
            "file": _val(entry.fields, "file") or str(base.get("file") or "").strip('"'),
            "art": _val(entry.fields, "Art") or _val(entry.fields, "art") or str(base.get("art") or "").strip('"'),
            "model_scale": _val(entry.fields, "modelScale") or str(base.get("model_scale") or "1.0"),
            "parent_id": pid,
            "anim_props": (_val(entry.fields, "animProps") or str(base.get("anim_props") or "")).lower(),
            "move_height": _val(entry.fields, "moveHeight") or str(base.get("move_height") or "0"),
            "path_tex": _val(entry.fields, "pathTex") or str(base.get("path_tex") or "").strip('"'),
        }
        for src, dst in (
            ("red", "red"), ("green", "green"), ("blue", "blue"),
            ("maxPitch", "max_pitch"), ("maxRoll", "max_roll"),
            ("unitShadow", "unit_shadow"), ("buildingShadow", "building_shadow"),
            ("shadowW", "shadow_w"), ("shadowH", "shadow_h"),
            ("shadowX", "shadow_x"), ("shadowY", "shadow_y"),
            ("shadowOnWater", "shadow_on_water"), ("isbldg", "is_bldg"), ("collision", "collision"),
        ):
            if src in entry.fields:
                merged[dst] = _val(entry.fields, src)
        unit_meta[entry.obj_id] = merged

    for kind_key in ("doodad", "destructable"):
        for entry in load_map_objects(map_dir, kind_key):
            pid = entry.parent_id or entry.obj_id
            merged = dict(doodad_meta.get(pid, {}))
            merged["name"] = _val(entry.fields, "Name") or _val(entry.fields, "name") or merged.get("name") or entry.obj_id
            merged["kind"] = kind_key
            if entry.fields.get("file"):
                merged["file"] = _val(entry.fields, "file")
            if entry.fields.get("defScale"):
                merged["def_scale"] = _val(entry.fields, "defScale")
            if entry.fields.get("pathTex"):
                merged["path_tex"] = _val(entry.fields, "pathTex")
            for src, dst in (("maxPitch", "max_pitch"), ("maxRoll", "max_roll"),
                             ("walkable", "walkable"), ("shadow", "shadow"),
                             ("numVar", "num_var"), ("texID", "tex_id")):
                if src in entry.fields:
                    merged[dst] = _val(entry.fields, src)
            if entry.fields.get("texFile"):
                tf = _val(entry.fields, "texFile")
                merged["tex_file"] = f"{tf}.blp" if (tf and not tf.lower().endswith(".blp")) else tf
            if kind_key == "destructable":
                for ch in "RGB":
                    if "color" + ch in entry.fields:
                        merged["color_" + ch.lower()] = _val(entry.fields, "color" + ch)
                merged["vert_colors"] = ",".join(merged.get("color_" + c, "255") for c in "rgb")
            doodad_meta[entry.obj_id] = merged

    return unit_names, unit_meta, doodad_meta


class StudioWorld3DPreviewHost(QWidget):
    def __init__(self, get_cfg, *, asset_loader=None, on_log=None, parent=None):
        super().__init__(parent)
        self.setObjectName("worldHost")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._cfg, self._loader, self._log = get_cfg, asset_loader, on_log
        self._view = self._loaded = None
        self._scene = None
        self._options = {}
        self._message = QLabel("当前环境不支持 3D 视口" if _headless() else "等待加载项目地图")
        self._message.setWordWrap(True)
        self._message.setObjectName("viewportCanvas")
        QVBoxLayout(self).addWidget(self._message)

    @property
    def gl_view(self):
        return self._view

    def _placeholder(self, message: str) -> bool:
        self._loaded = None
        if self._view:
            self._view.hide()
        self._message.setText(message)
        self._message.show()
        return False

    def ensure_loaded(self, force: bool = False) -> bool:
        if _headless():
            return self._placeholder("当前为离屏环境，请在桌面模式下查看 3D 实时场景。")
        try:
            cfg = self._cfg()
            root = cfg if isinstance(cfg, (str, Path)) else _field(cfg, "project_dir")
            if not root:
                return self._placeholder("请先在工作台选择项目目录，再查看 3D 实时场景。")
            root = Path(root)
            name = _field(cfg, "map_name") or root.name
            lni = Path(_field(cfg, "map_lni_dir") or root/"dist"/"maps"/name)
            folder = next((p for p in (lni/"map", lni, root/"map", root)
                           if (p/"war3map.w3e").is_file()), None)
            if folder is None:
                return self._placeholder("未找到 war3map.w3e，请先在工作台将地图转换为 LNI 后重新加载。")
            key = root, folder, _field(cfg, "war3_dir")
            if not force and self._loaded == key:
                return True
            world = store.load_w3e(folder/"war3map.w3e")

            def optional(filename, load):
                path = folder/filename
                return load(path) if path.is_file() else []

            units = optional("war3mapUnits.doo", store.load_units_doo)
            props = optional("war3map.doo", store.load_doodads_doo)
            regions = optional("war3map.w3r", store.load_w3r)
            loader = self._loader or terrain.War3AssetLoader()
            map_dir = folder.parent if folder.name == "map" else folder
            if (getattr(loader, "_project_dir", None) != root or
                    getattr(loader, "_map_lni_dir", None) != map_dir or
                    (key[2] and getattr(loader, "_war3_dir", None) != Path(key[2]))):
                loader.configure(key[2] or getattr(loader, "_war3_dir", None), map_dir, root)
            if self._view is None:
                self._view = terrain.TerrainGLWidget(self)
                self.layout().addWidget(self._view, 1)
            view = self._view
            unit_names, unit_meta, doodad_meta = _merge_world_catalogs(map_dir, loader)
            view.set_scene(world, units, regions, unit_names, unit_meta, loader)
            view.set_doodads(props, doodad_meta, reset_pose_cache=True)
            view.set_realtime_render_options(**self._options)
            if self._scene:
                self.apply_scene(*self._scene)
            view.reset_camera()
            self._message.hide()
            view.show()
            self._loaded = key
            return True
        except Exception as exc:
            self._placeholder(f"3D 地图加载失败：{exc}")
            if self._log:
                self._log(self._message.text())
            return False

    def apply_scene(self, doc, snapshot=None, scene_name="") -> None:
        self._scene = doc, snapshot, scene_name
        if self._view:
            view = self._view
            view.apply_re_scene_document(doc, scene_name)
            if isinstance(snapshot, dict):
                state = dict(view._re_scene_gizmos or {})
                snap_name = snapshot.get("scene_name")
                if scene_name == "" and snap_name == "":
                    name = ""
                else:
                    name = scene_name or snap_name or state.get("scene_name", "")
                view.set_re_scene_gizmos({**state, **snapshot, "scene_name": name})
            view.update()

    def reset_camera(self) -> None:
        if self._view:
            self._view.reset_camera()

    def set_render_options(self, **kwargs):
        self._options.update(kwargs)
        if self._view:
            return self._view.set_realtime_render_options(**kwargs)

    def shutdown(self) -> None:
        view, self._view = self._view, None
        self._loaded = None
        if view:
            with suppress(RuntimeError):
                view.hide()
                view.cleanup()
                view.deleteLater()


_compile = terrain.TerrainGLWidget._compile_d4_shader
_EYE = (0., -300., 150.)
DX11_SUN = tuple(v / math.hypot(-.56, -.62, .55) for v in (-.56, -.62, .55))
_LIMIT = 4 << 20


def _texture(pixels, wrap):
    handle = int(GL.glGenTextures(1))
    if not handle:
        raise RuntimeError("GL texture allocation failed")
    try:
        target = GL.GL_TEXTURE_2D
        GL.glBindTexture(target, handle)
        for axis in (GL.GL_TEXTURE_WRAP_S, GL.GL_TEXTURE_WRAP_T):
            GL.glTexParameteri(target, axis, wrap)
        for param in (GL.GL_TEXTURE_MIN_FILTER, GL.GL_TEXTURE_MAG_FILTER):
            GL.glTexParameteri(target, param, GL.GL_LINEAR)
        h, w = pixels.shape[:2]
        GL.glTexImage2D(target, 0, GL.GL_RGBA, w, h, 0, GL.GL_RGBA,
                        GL.GL_UNSIGNED_BYTE, np.ascontiguousarray(pixels))
        return handle
    except Exception:
        GL.glDeleteTextures([handle])
        raise


@contextmanager
def _drawing():
    GL.glPushAttrib(GL.GL_ALL_ATTRIB_BITS)
    GL.glPushClientAttrib(GL.GL_CLIENT_VERTEX_ARRAY_BIT)
    try:
        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glClientActiveTexture(GL.GL_TEXTURE0)
        if GL.glBindBuffer:
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, 0)
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_FOG)
        GL.glDisable(GL.GL_CULL_FACE)
        GL.glDisable(GL.GL_ALPHA_TEST)
        if GL.glUseProgram:
            GL.glUseProgram(0)
        yield
    finally:
        if GL.glUseProgram:
            GL.glUseProgram(0)
        GL.glPopClientAttrib()
        GL.glPopAttrib()


class StudioStageRenderer:
    """One instance per GL context. Caller owns the camera matrices and MDX texture cache."""

    def __init__(self):
        self._ctx = None
        self._mdx = pipeline.MdxLitShader()
        self._hdr = pipeline.HdrPostProcessPipeline()
        self._radial = self._sprite = 0
        self._documents = {}
        self._active = False

    @property
    def mdx_shader_ready(self):
        return bool(self._mdx.program)

    def load_mmrfx_cached(self, path: str | Path | None) -> dict | None:
        if not path:
            return None
        try:
            path = Path(path).absolute()
            info = path.stat()
            if info.st_size > _LIMIT:
                return None
            cached = self._documents.get(path)
            if cached and cached[0] == info.st_mtime_ns:
                return cached[1]
            with path.open("rb") as stream:
                raw = stream.read(_LIMIT+1)
            if len(raw) > _LIMIT:
                return None
            doc = json.loads(raw)
            if not isinstance(doc, dict) or not isinstance(doc.get("layers", []), list):
                return None
            if len(self._documents) >= 32 and path not in self._documents:
                self._documents.pop(next(iter(self._documents)))
            self._documents[path] = info.st_mtime_ns, doc
            return doc
        except (ValueError, OSError, TypeError, RecursionError):
            return None

    def initialize(self) -> None:
        ctx = QOpenGLContext.currentContext()
        if not ctx or not ctx.isValid() or ctx is self._ctx:
            return
        if self._ctx is not None:
            self.release()
        if ctx.isOpenGLES() or ctx.format().profile() == QSurfaceFormat.CoreProfile:
            return
        self._ctx = ctx
        ctx.aboutToBeDestroyed.connect(self.release)
        with _drawing():
            with suppress(Exception):
                y, x = np.mgrid[-1:1:96j, -1:1:96j]
                pixels = np.full((96, 96, 4), 255, np.uint8)
                pixels[:, :, 3] = 255*np.maximum(0, 1-x*x-y*y)**3
                self._radial = _texture(pixels, GL.GL_CLAMP_TO_EDGE)
            if _headless() or not GL.glCreateShader or not GL.glUseProgram:
                return
            self._mdx.initialize(_compile, terrain._DIABLO4_GLB_VERTEX_SHADER,
                                 terrain._D4_LIGHTING, terrain._UNIT_EFFECTS,
                                 terrain._D4_ENV_UNIFORMS)
            self._stage_uniforms = {}
            if self.mdx_shader_ready:
                program = self._mdx.program
                for index in range(GL.glGetProgramiv(program, GL.GL_ACTIVE_UNIFORMS)):
                    name, _, kind = GL.glGetActiveUniform(program, index)
                    if name in (b"u_unfogged", b"u_blend_mode"):
                        self._stage_uniforms[name] = (GL.glGetUniformLocation(program, name), kind)
            # Carry unclamped radiance separately from fixed-function vertex color.
            from .vfx_composer_widget import _RING_GLSL
            self._sprite, _ = _compile("""#version 120
                varying vec4 tint;
                void main(){ gl_Position=ftransform(); tint=gl_MultiTexCoord1;
                             gl_TexCoord[0]=gl_MultiTexCoord0; }
            """, """#version 120
                varying vec4 tint;
                uniform sampler2D sprite;
                """ + _RING_GLSL + """
                void main(){
                    vec3 uv=gl_TexCoord[0].xyz;
                    gl_FragColor=tint;
                    if(uv.z>2.5) gl_FragColor*=shockwave(uv.xy,uv.z>3.5);
                    else if(uv.z>0.5) gl_FragColor.a*=texture2D(sprite,uv.xy).a;
                }
            """, ())

    def release(self) -> None:
        ctx, self._ctx = self._ctx, None
        if ctx is not None:
            with suppress(Exception):
                ctx.aboutToBeDestroyed.disconnect(self.release)
            if ctx is QOpenGLContext.currentContext():
                self._hdr.release()
                self._mdx.release()
                if self._sprite:
                    with suppress(Exception):
                        GL.glDeleteProgram(self._sprite)
                if self._radial:
                    with suppress(Exception):
                        GL.glDeleteTextures([self._radial])
        self._mdx = pipeline.MdxLitShader()
        self._hdr = pipeline.HdrPostProcessPipeline()
        self._radial = self._sprite = 0
        self._active = False
        self._documents.clear()

    def resolve_stage_env(self, scene_gizmos=None, *, lookdev=None, eye_pos=_EYE) -> dict:
        look = dict(main_light_direction=DX11_SUN, main_light_color=(1.16, 1.04, .88),
                    main_light_intensity=1.66, sky_ambient=(.14, .16, .19),
                    ground_ambient=(.09, .08, .07), exposure=1.12,
                    bloom_threshold=1.18, bloom_intensity=.30, tone_mapper="d4_neutral")
        look.update(lookdev or {})
        return pipeline.resolve_scene_volume_environment(scene_gizmos, eye_pos, None, None, look)

    def begin_frame(self, default_fbo: int, size_px: tuple[int, int], *,
                    hdr_enabled: bool = True, clear_color=(.055, .071, .106, 1.)) -> bool:
        self.initialize()
        self._active = False
        if self._ctx is None or self._ctx is not QOpenGLContext.currentContext():
            return False
        w, h = (max(1, int(n)) for n in size_px)
        target = default_fbo
        if GL.glBindFramebuffer:
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, default_fbo)
            if hdr_enabled and self.mdx_shader_ready and GL.glGenFramebuffers:
                try:
                    if self._hdr.prepare(default_fbo, (w, h), False, _compile):
                        target = self._hdr.scene[0]
                except Exception:
                    self._hdr.disable()
                finally:
                    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, default_fbo)
        try:
            if target != default_fbo:
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, target)
            GL.glViewport(0, 0, w, h)
            GL.glDisable(GL.GL_SCISSOR_TEST)
            GL.glColorMask(True, True, True, True)
            GL.glDepthMask(True)
            GL.glEnable(GL.GL_DEPTH_TEST)
            if target != default_fbo:
                cr, cg, cb = (max(0.0, float(c)) ** 2.2 for c in clear_color[:3])
                GL.glClearColor(cr, cg, cb, float(clear_color[3]) if len(clear_color) > 3 else 1.0)
            else:
                GL.glClearColor(*clear_color)
            GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
            self._active = target != default_fbo
            return self._active
        finally:
            if not self._active and GL.glBindFramebuffer:
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, default_fbo)

    def end_frame(self, default_fbo: int, env: dict | None = None, *,
                  bloom: bool = True, hdr_active: bool = False) -> None:
        if self._ctx is None or self._ctx is not QOpenGLContext.currentContext():
            return
        try:
            if self._active and hdr_active:
                self._hdr.composite(default_fbo, env or self.resolve_stage_env(), bloom, -1.)
        except Exception:
            self._hdr.disable()
        finally:
            self._active = False
            if GL.glBindFramebuffer:
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, default_fbo)
            if GL.glUseProgram:
                GL.glUseProgram(0)
            GL.glDepthMask(True)
            GL.glActiveTexture(GL.GL_TEXTURE0)

    def _lights(self, env, eye, seconds, fx, hdr):
        u = self._mdx.u
        GL.glUseProgram(self._mdx.program)
        pipeline.upload_grade(u, env)
        axes = np.array(GL.glGetFloatv(GL.GL_MODELVIEW_MATRIX))[:3, :3].T.copy()
        axes /= np.maximum(np.linalg.norm(axes, axis=1, keepdims=True), 1e-6)
        GL.glUniformMatrix3fv(u["u_view_to_world"], 1, False, axes)
        GL.glUniform3f(u["u_eye_pos"], *eye)
        GL.glUniform1f(u["u_time"], seconds)
        GL.glUniform4f(u["u_sun_dir"], *env["main_light_direction"], 0.)
        GL.glUniform3f(u["u_sun_color"], *(c*env["main_light_intensity"]
                                          for c in env["main_light_color"]))
        for key in ("sky_ambient", "ground_ambient"):
            GL.glUniform3f(u["u_"+key], *env[key])
        GL.glUniform4f(u["u_fog_color"], *env["fog_color"])
        GL.glUniform2f(u["u_fog_start_end"], env["fog_start"], env["fog_end"])
        GL.glUniform3f(u["u_fog_height_params"], env["fog_height_datum"],
                       env["fog_height_falloff"], env["fog_max_opacity"])
        for key in ("fog_density", "mist_density"):
            GL.glUniform1f(u["u_"+key], env[key])
        GL.glUniform1f(u["u_hdr_output"], float(hdr))
        effect = fx.get("effect")
        effect = {"ice_freeze": "frost", "stealth_ghost": "sheen"}.get(effect, effect)
        color = terrain._unit_preview(fx)["color"]
        gain = pipeline.number(fx.get("intensity"), 1., 0., 16.)*color[3]
        weights = [gain if name == effect else 0. for name in terrain._FX_NAMES]
        progress = pipeline.number(fx.get("dissolve_progress"), .5, 0., 1.)
        GL.glUniform4f(u["u_unit_fx0"], *weights[:4])
        GL.glUniform4f(u["u_unit_fx1"], *weights[4:], progress, 0.)
        GL.glUniform4f(u["u_unit_fx_color"], *color)
        return u

    def render_mdx_pose(self, pose: dict, *, loader, textures_cache: dict,
                        category: str = "player", wire: bool = False, env: dict | None = None,
                        eye_pos=_EYE, time_sec: float = 0., unit_fx: dict | None = None,
                        hdr_active: bool = False) -> None:
        if self._ctx is None or self._ctx is not QOpenGLContext.currentContext():
            return
        fx = unit_fx or {}
        ghost = .38 if fx.get("effect") == "stealth_ghost" else 1.
        team = {"boss": (1., .23, .04), "enemy": (.92, .08, .54)}.get(category, (.1, .44, 1.))
        groups = []
        for group in pose.get("geosets", ()):
            mode = 4 if group.get("is_team_glow") else int(group.get("filter_mode", 0))
            alpha = ghost*pipeline.number(group.get("alpha"), 1., 0., 1.)
            if alpha > 0:
                groups.append((mode > 1 or alpha < .99, mode, alpha, group))
        with _drawing():
            u = None
            if self.mdx_shader_ready:
                try:
                    u = self._lights(env or self.resolve_stage_env(eye_pos=eye_pos),
                                     eye_pos, time_sec, fx, hdr_active)
                except Exception:
                    GL.glUseProgram(0)
                    self._mdx.disable()
            if wire:
                GL.glPolygonMode(GL.GL_FRONT_AND_BACK, GL.GL_LINE)
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDepthFunc(GL.GL_LEQUAL)
            for attr in (GL.GL_VERTEX_ARRAY, GL.GL_NORMAL_ARRAY, GL.GL_TEXTURE_COORD_ARRAY):
                GL.glEnableClientState(attr)
            for transparent, mode, alpha, g in sorted(groups, key=lambda item: item[0]):
                verts = np.ascontiguousarray(g["verts"], dtype=np.float32)
                faces = np.asarray(g["faces"])
                if (verts.ndim != 2 or verts.shape[1] != 3 or not faces.size or
                        faces.size % 3 or faces.dtype.kind not in "iu" or
                        faces.min() < 0 or faces.max() >= len(verts)):
                    continue
                normals = np.ascontiguousarray(g.get("norms"), dtype=np.float32)
                uv = np.ascontiguousarray(g.get("uvs"), dtype=np.float32)
                if normals.shape != verts.shape:
                    normals = np.zeros_like(verts)
                    normals[:, 2] = 1.
                if uv.shape != (len(verts), 2):
                    uv = np.zeros((len(verts), 2), np.float32)
                glow = g.get("is_team_glow")
                if glow:
                    # Some MDX glow planes sample only the inner 80% of the atlas.
                    # Bring their borders to zero alpha, even on cropped UVs.
                    uv = (uv-uv.min(axis=0))/np.maximum(np.ptp(uv, axis=0), 1e-6)
                    alpha *= .06
                tint = team if glow or g.get("is_team_color") else (1.,)*3
                tid = self._radial if glow else 0
                path = g.get("texture_path")
                if path and not glow and not g.get("is_team_color") and loader:
                    if path not in textures_cache:
                        try:
                            image = loader.load_blp(path)
                            textures_cache[path] = (_texture(np.asarray(image.convert("RGBA")), GL.GL_REPEAT)
                                                    if image is not None else 0)
                        except (OSError, ValueError, RuntimeError):
                            textures_cache[path] = 0
                    tid = textures_cache[path]
                GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                (GL.glEnable if tid else GL.glDisable)(GL.GL_TEXTURE_2D)
                GL.glDepthMask(not transparent)
                _blend(mode if mode >= 2 else (2 if transparent else 0))
                if u:
                    for key, value in (("has_tex", bool(tid)), ("opacity", alpha),
                                       ("alpha_cutoff", .5*alpha if mode == 1 else -.01),
                                       ("unshaded", mode in (3, 4)), ("emission", not glow and mode in (3, 4))):
                        GL.glUniform1f(u["u_"+key], float(value))
                    for name, (location, kind) in self._stage_uniforms.items():
                        value = 1 if name == b"u_unfogged" else (2 if glow else mode)
                        if kind == GL.GL_FLOAT:
                            GL.glUniform1f(location, float(value))
                        else:
                            GL.glUniform1i(location, value)
                else:
                    (GL.glEnable if mode == 1 else GL.glDisable)(GL.GL_ALPHA_TEST)
                    GL.glAlphaFunc(GL.GL_GREATER, .5*alpha)
                GL.glColor4f(*tint, 1. if u else alpha)
                GL.glVertexPointerf(verts)
                GL.glNormalPointerf(normals)
                GL.glTexCoordPointerf(uv)
                GL.glDrawElementsui(GL.GL_TRIANGLES, np.ascontiguousarray(faces, np.uint32))

    def render_mmrfx_document(self, doc: dict, time_sec: float, *, origin=(0., 0., 0.),
                              scale: float = 1., cam_right=(1., 0., 0.), cam_up=(0., 0., 1.),
                              hdr_boost: float = 1.) -> int:
        if not doc or self._ctx is None or self._ctx is not QOpenGLContext.currentContext():
            return 0
        # Lazy import avoids a cycle when the composer embeds this stage.
        from .vfx_composer_widget import _Scene, MMRFX_MAX_LAYERS

        class Sampler(_Scene):
            """Reuse the editor's deterministic birth sampling and procedural mesh geometry."""
            def __init__(self):
                self.doc, self.time = doc, time_sec
                self._sample_burst = False
                self.remaining = 800
                self.right, self.up = QVector3D(*cam_right), QVector3D(*cam_up)
                self.eye = QVector3D.crossProduct(self.right, self.up)*900.
                self.hdr = True
                self.quads = []
                self.surfaces = self.quads

            @property
            def canvas(self):
                return self

            def roots(self):
                return []

            def resolve_texture(self, path):
                return None

            def surface(self, vertices, color, alpha, soft=0, texture=None, uv=(0.,0.,1.,1.)):
                opacity = min(1., alpha*color[3])
                if opacity <= .001 or len(self.quads) >= 10000:
                    return
                rgb = tuple(v*hdr_boost for v in color[:3])
                if soft == 2:
                    rgb = tuple(v*.48 for v in rgb)
                self.quads.append((self.mode, soft, vertices, (*rgb, opacity), uv))

        sampler = Sampler()
        sampler.doc = _normalize_layer(doc)
        for index, layer in enumerate(doc.get("layers", [])[:MMRFX_MAX_LAYERS]):
            if not isinstance(layer, dict) or not layer.get("enabled", True):
                continue
            layer = _normalize_layer(layer)
            sampler.mode = _effect_blend(layer)
            seed = int(pipeline.number(layer.get("seed", doc.get("seed")), 0, 0, 2**31-1))
            with suppress(ValueError, TypeError, IndexError, OverflowError):
                sampler.layer(layer, index+seed)
        if not sampler.quads:
            return 0
        with _drawing():
            GL.glDepthMask(False)
            if self._sprite:
                GL.glUseProgram(self._sprite)
                GL.glUniform1f(GL.glGetUniformLocation(self._sprite, "u_time"), time_sec)
            GL.glBindTexture(GL.GL_TEXTURE_2D, self._radial)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            from itertools import groupby
            for (mode, soft), group in groupby(sampler.quads, key=lambda row: row[:2]):
                _blend(mode)
                radial = soft in (1, 2) and bool(self._radial)
                (GL.glEnable if radial else GL.glDisable)(GL.GL_TEXTURE_2D)
                positions, colors, coords = [], [], []
                for _, _, quad, rgba, (l, t, r, b) in group:
                    positions.extend(v.toTuple() for v in quad)
                    colors.extend([rgba]*4)
                    kernel = soft if soft >= 3 else int(radial)
                    coords.extend(((l,t,kernel), (l,b,kernel), (r,b,kernel), (r,t,kernel)))
                xyz = np.asarray(positions, np.float32)*scale + np.asarray(origin, np.float32)
                tint = np.asarray(colors, np.float32)
                coords = np.asarray(coords, np.float32)
                GL.glVertexPointerf(xyz)
                GL.glTexCoordPointerf(coords)
                if self._sprite:
                    GL.glClientActiveTexture(GL.GL_TEXTURE1)
                    GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                    GL.glTexCoordPointerf(tint)
                    GL.glClientActiveTexture(GL.GL_TEXTURE0)
                else:
                    GL.glEnableClientState(GL.GL_COLOR_ARRAY)
                    GL.glColorPointerf(tint)
                GL.glDrawArrays(GL.GL_QUADS, 0, len(positions))
        return len(sampler.quads)


def _normalize_layer(source):
    layer = dict(source)
    if layer.get("type") in ("mesh", "mesh_fx") and not layer.get("mesh_shape"):
        layer["mesh_shape"] = "dome_shock"
    for key, default in (("speed", 60.), ("life", .85)):
        if key+"_min" in layer or key+"_max" in layer:
            layer[key] = [layer.get(key+"_min", default), layer.get(key+"_max", default)]
    for src, dst in (("size_over_life", "size_curve"), ("alpha_over_life", "alpha_curve"),
                     ("color_over_life", "colors")):
        values = layer.get(src)
        if isinstance(values, list) and values:
            if isinstance(values[0], dict):
                values = [(p.get("time", 0), p.get("value", p.get("color"))) for p in values
                          if isinstance(p, dict)]
            if dst == "colors":
                values = [p[1] if isinstance(p, (tuple, list)) and len(p) == 2 else p for p in values]
            elif isinstance(values[0], (int, float)):
                values = [[i/max(1, len(values)-1), v] for i, v in enumerate(values)]
            layer[dst] = values
    # The composer pads partial curves with unrelated default control points.
    # Repeat the endpoint instead so a two-key ramp stays linear.
    for key in ("size_curve", "alpha_curve"):
        points = layer.get(key)
        if isinstance(points, list) and 0 < len(points) < 4:
            layer[key] = points + [points[-1]]*(4-len(points))
    if layer.get("smoke"):
        layer["lit_smoke"] = True
    return layer


def _effect_blend(layer):
    default = "alpha" if layer.get("lit_smoke") else "additive"
    name = str(layer.get("blend_mode", layer.get("blend", default))).lower()
    return {"alpha": 2, "normal": 2, "blend": 2, "multiply": 5, "modulate": 5,
            "modulate2x": 6, "opaque": 0}.get(name, 4)


def _blend(mode):
    if not mode:
        GL.glDisable(GL.GL_BLEND)
        return
    GL.glEnable(GL.GL_BLEND)
    factors = {3: (GL.GL_ONE, GL.GL_ONE), 4: (GL.GL_SRC_ALPHA, GL.GL_ONE),
               5: (GL.GL_ZERO, GL.GL_SRC_COLOR), 6: (GL.GL_DST_COLOR, GL.GL_SRC_COLOR)}
    GL.glBlendFunc(*factors.get(mode, (GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)))
