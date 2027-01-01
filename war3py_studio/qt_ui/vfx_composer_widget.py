"""PySide6 visual composer for War3PyStudio MMRFX v3 effects.

The widget deliberately keeps the document as ordinary JSON-compatible Python
data.  This makes the editor useful in the live application and straightforward
to exercise in an offscreen Qt test process.
"""

from __future__ import annotations

import copy
from collections import Counter
from hashlib import sha256
from OpenGL import GL
import ctypes
import re
import shutil
import socket
import subprocess
import sys
from array import array
from itertools import groupby

from PySide6.QtCore import QFileSystemWatcher, QSignalBlocker, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QLinearGradient, QPixmap
from PySide6.QtWidgets import QDialog, QTreeWidget, QTreeWidgetItem
from ..core import tsubunova_baker as baker
from .studio_viewport_core import Dx11LivePreviewHost, _is_connected
from .theme import get_workbench_paint_palette
import json
import math
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, QTimer, Slot
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QPolygonF
from PySide6.QtCore import QIODevice, QSaveFile
from PySide6.QtGui import (QGuiApplication, QMatrix4x4, QRadialGradient, QSurfaceFormat,
                           QVector3D, QVector4D)
from PySide6.QtWidgets import QColorDialog, QLineEdit, QScrollArea, QStackedWidget, QTabBar, QSizePolicy
from ..core.mmrfx_composer import (
    MMRFX_MAX_LAYERS, MMRFX_MESH_SHAPES, canonical_mesh_shape,
    particle_frame, preview_mesh, radial_emission, ring_fbm, validate_emitter,
    export_runtime_mmrfx_v3, layer_color_stops, normalize,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


MAX_MMRFX_BYTES = 4 * 1024 * 1024
TRACK_TYPES = ("Emitters", "Ribbons", "Beams", "Rings", "Distortions", "Meshes")
_TRACK_LABELS = dict(zip(TRACK_TYPES, ("发射器", "丝带", "光束", "光环", "扭曲", "网格")))
_PARAMETER_LABELS = {
    "burst": "爆发数 (Burst)", "rate": "发射率 (Rate)", "hdr_intensity": "HDR 强度",
    "soft_range": "软粒子范围", "noise_turbulence": "噪波扰动", "distortion_strength": "扭曲强度",
    "heat_distortion": "热扭曲", "dissolve_width": "溶解宽度",
    "UV scroll U": "UV 滚动 U", "UV scroll V": "UV 滚动 V",
    "dynamic_light.radius": "光照半径", "dynamic_light.intensity": "光照强度",
    "ground_decal.radius": "贴花半径", "ground_decal.duration": "贴花时长",
}


def _panel_row(parent_layout: QVBoxLayout) -> QHBoxLayout:
    panel = QFrame()
    panel.setProperty("panel", True)
    panel.setAttribute(Qt.WA_StyledBackground, True)
    row = QHBoxLayout(panel)
    row.setContentsMargins(6, 3, 6, 3)
    row.setSpacing(4)
    parent_layout.addWidget(panel)
    return row


TRACK_TO_LAYER = {
    "Emitters": "emitter",
    "Ribbons": "ribbon",
    "Beams": "beam",
    "Rings": "ring",
    "Meshes": "mesh",
    "Distortions": "distortion",
}
DIABLO4_TEMPLATE_NAMES = (
    "blood_moon_cleave", "frost_nova_ring", "abyss_meteor_storm",
    "celestial_judgment_beam", "void_vortex_portal", "chain_storm",
    "scorch_ground_decal",
)
LAYER_TO_TRACK = {value: key for key, value in TRACK_TO_LAYER.items()}
LAYER_TO_TRACK.update(chain="Beams", chain_lightning="Beams")
DEFAULT_SIZE_CURVE = [[0.0, 0.0], [0.33, 0.9], [0.66, 0.75], [1.0, 0.0]]
DEFAULT_ALPHA_CURVE = [[0.0, 0.0], [0.2, 1.0], [0.72, 0.8], [1.0, 0.0]]
DEFAULT_COLORS = ["#FFFFFFFF", "#66CCFFFF", "#FF66CCFF", "#00000000"]


def _finite(value: Any, default: float = 0.0, low: float = -1_000_000.0, high: float = 1_000_000.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        result = default
    if not math.isfinite(result):
        result = default
    return max(low, min(high, result))


def _clamp_int(value: Any, default: int, low: int, high: int) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError, OverflowError):
        result = default
    return max(low, min(high, result))


def _curve_points(points: Any, fallback: Sequence[Sequence[float]]) -> list[list[float]]:
    result: list[list[float]] = []
    if isinstance(points, (list, tuple)):
        for item in points[:4]:
            if isinstance(item, Mapping):
                t, value = item.get("time", item.get("t", 0.0)), item.get("value", item.get("v", 0.0))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                t, value = item[0], item[1]
            else:
                continue
            result.append([_finite(t, 0.0, 0.0, 1.0), _finite(value, 0.0, 0.0, 1.0)])
    while len(result) < 4:
        result.append(list(fallback[len(result)]))
    result.sort(key=lambda point: point[0])
    return result[:4]


def _color(value: Any, fallback: str) -> str:
    if isinstance(value, str):
        candidate = _rgba(value)
    elif isinstance(value, (list, tuple)) and len(value) >= 3:
        channels = [int(round(_finite(channel, 0.0, 0.0, 1.0) * 255.0)) for channel in value[:4]]
        if len(channels) == 3:
            channels.append(255)
        candidate = QColor(*channels)
    else:
        candidate = QColor()
    if not candidate.isValid():
        candidate = _rgba(fallback)
    return _hex(candidate)


def _colors(stops: Any) -> list[str]:
    result = []
    if isinstance(stops, str):
        stops = [stops]
    if not stops:
        return list(DEFAULT_COLORS)
    if isinstance(stops, (list, tuple)):
        if len(stops) in (3, 4) and all(isinstance(v, (int, float)) for v in stops):
            stops = [stops]
        result = [_color(value, DEFAULT_COLORS[index]) for index, value in enumerate(stops[:4])]
    while len(result) < 4:
        result.append(result[-1] if result else DEFAULT_COLORS[0])
    return result[:4]


def _default_layer(layer_type: str = "emitter") -> dict[str, Any]:
    layer_type = layer_type if layer_type in LAYER_TO_TRACK else "emitter"
    common = {"type": layer_type, "blend": "additive", "delay": 0.0, "duration": 1.0, "hdr_intensity": 1.0}
    if layer_type == "emitter":
        common.update({
            "render_mode": "billboard", "burst": 8.0, "rate": 12.0, "speed": [30.0, 70.0],
            "life": [0.2, 0.8], "size": [8.0, 2.0], "soft_range": 16.0,
            "soft_depth": True, "polar_uv": False, "flipbook": {"rows": 1, "cols": 1},
            "noise_turbulence": 0.0, "distortion_strength": 0.0,
        })
    elif layer_type == "ribbon":
        common.update({"mode": "ribbon", "life": 0.8, "width": 12.0, "width_tail": 2.0, "soft_range": 16.0})
    elif layer_type == "beam":
        common.update({"mode": "beam", "width": 8.0, "speed": 20.0, "noise_turbulence": 0.0})
    elif layer_type == "ring":
        common.update({"inner_radius": [2.0, 12.0], "outer_radius": [8.0, 24.0], "segments": 24, "polar_uv": True, "distortion_strength": 0.0})
    elif layer_type == "mesh":
        common.update(render_mode="mesh", mesh_shape="dome")
    else:
        common.update({"distortion_strength": 0.5, "noise_turbulence": 0.25, "soft_range": 16.0})
    return common


def _default_document() -> dict[str, Any]:
    document = {
        "schema_version": 2,
        "name": "untitled_vfx",
        "duration": 1.0,
        "loop": False,
        "textures": [],
        "layers": [_default_layer()],
        "timeline": {"duration": 1.0, "tracks": [{"track_id": "emitter_1", "name": "Emitter 1", "start_time": 0.0, "end_time": 1.0, "size_curve": [{"time": 0.0, "value": 8.0}, {"time": 1.0, "value": 2.0}], "color_curve": [{"time": 0.0, "value": "#FFFFFFFF"}, {"time": 1.0, "value": "#00000000"}], "thermal_curve": [{"time": 0.0, "value": 1.0}, {"time": 1.0, "value": 1.0}], "burst": 8.0, "rate": 12.0}]},
        "size_curve": copy.deepcopy(DEFAULT_SIZE_CURVE),
        "alpha_curve": copy.deepcopy(DEFAULT_ALPHA_CURVE),
        "color_stops": list(DEFAULT_COLORS),
    }
    return document


class VfxCurveCanvas(QWidget):
    """Interactive four-point curve editor with a four-stop color preview."""

    size_curve_changed = Signal(list)
    alpha_curve_changed = Signal(list)
    color_stops_changed = Signal(list)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(104)
        self.setMouseTracking(True)
        self.active_curve = "size"
        self.size_points = copy.deepcopy(DEFAULT_SIZE_CURVE)
        self.alpha_points = copy.deepcopy(DEFAULT_ALPHA_CURVE)
        self.color_stops = list(DEFAULT_COLORS)
        self._drag_index: Optional[int] = None

    def set_active_curve(self, curve: str) -> None:
        self.active_curve = "alpha" if str(curve).lower().startswith(("alpha", "透明度")) else "size"
        self.update()

    def set_size_curve(self, points: Sequence[Any]) -> None:
        self.size_points = _curve_points(points, DEFAULT_SIZE_CURVE)
        self.update()

    def set_alpha_curve(self, points: Sequence[Any]) -> None:
        self.alpha_points = _curve_points(points, DEFAULT_ALPHA_CURVE)
        self.update()

    def set_color_stops(self, stops: Sequence[Any]) -> None:
        self.color_stops = _colors(stops)
        self.update()

    def _graph_rect(self) -> QRectF:
        return QRectF(18.0, 12.0, max(1.0, self.width() - 36.0), max(1.0, self.height() - 58.0))

    def _to_pixel(self, point: Sequence[float]) -> QPointF:
        rect = self._graph_rect()
        return QPointF(rect.left() + point[0] * rect.width(), rect.bottom() - point[1] * rect.height())

    def _from_pixel(self, position: QPointF) -> list[float]:
        rect = self._graph_rect()
        return [
            _finite((position.x() - rect.left()) / rect.width(), 0.0, 0.0, 1.0),
            _finite((rect.bottom() - position.y()) / rect.height(), 0.0, 0.0, 1.0),
        ]

    def paintEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors = get_workbench_paint_palette(self.palette())
        painter.fillRect(self.rect(), colors["bg"])
        rect = self._graph_rect()
        painter.setPen(QPen(colors["grid"], 1))
        for step in range(5):
            x = rect.left() + rect.width() * step / 4.0
            y = rect.top() + rect.height() * step / 4.0
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        self._draw_curve(painter, self.size_points, colors["cyan"], self.active_curve == "size")
        self._draw_curve(painter, self.alpha_points, colors["orange"], self.active_curve == "alpha")
        strip = QRectF(18.0, self.height() - 35.0, max(1.0, self.width() - 36.0), 20.0)
        painter.setRenderHint(QPainter.Antialiasing, False)
        for y in range(4):
            for x in range(math.ceil(strip.width()/5)):
                painter.fillRect(QRectF(strip.left()+5*x, strip.top()+5*y, min(5, strip.width()-5*x), 5),
                                 colors["grid" if (x+y)%2 else "line"])
        for index in range(64):
            fraction = index / 63.0
            left = int(fraction * 3)
            right = min(3, left + 1)
            blend = fraction * 3 - left
            color = _rgba(self.color_stops[left])
            color2 = _rgba(self.color_stops[right])
            mixed = QColor(
                int(color.red() + (color2.red() - color.red()) * blend),
                int(color.green() + (color2.green() - color.green()) * blend),
                int(color.blue() + (color2.blue() - color.blue()) * blend),
                int(color.alpha() + (color2.alpha() - color.alpha()) * blend),
            )
            x = round(strip.width()*index/64)
            painter.fillRect(QRectF(strip.left()+x, strip.top(), round(strip.width()*(index+1)/64)-x, 20), mixed)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(colors["muted"], 1))
        painter.drawRect(strip)

    def _draw_curve(self, painter: QPainter, points: Sequence[Sequence[float]], color: QColor, active: bool) -> None:
        pen = QPen(color, 2.5 if active else 1.5)
        painter.setPen(pen)
        previous = self._to_pixel(points[0])
        for index in range(1, 101):
            t = index / 100.0
            omt = 1.0 - t
            value = omt ** 3 * points[0][1] + 3 * omt ** 2 * t * points[1][1] + 3 * omt * t ** 2 * points[2][1] + t ** 3 * points[3][1]
            current = self._to_pixel([t, value])
            painter.drawLine(previous, current)
            previous = current
        if active:
            guide = get_workbench_paint_palette(self.palette())["muted"]
            painter.setPen(QPen(guide, 1, Qt.DashLine))
            for i, j in ((0, 1), (3, 2)):
                painter.drawLine(self._to_pixel(points[i]), self._to_pixel(points[j]))
        painter.setPen(Qt.NoPen)
        painter.setBrush(color if active else color.darker(180))
        radius = 5. if active else 2.5
        for point in points:
            painter.drawEllipse(self._to_pixel(point), radius, radius)

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        if event.button() != Qt.MouseButton.LeftButton:
            return
        points = self.size_points if self.active_curve == "size" else self.alpha_points
        position = event.position()
        nearest = min(range(4), key=lambda index: (self._to_pixel(points[index]) - position).manhattanLength())
        if (self._to_pixel(points[nearest]) - position).manhattanLength() <= 18:
            self._drag_index = nearest

    def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        if self._drag_index is None:
            return
        points = self.size_points if self.active_curve == "size" else self.alpha_points
        dragged = points[self._drag_index]
        updated = self._from_pixel(event.position())
        dragged[0], dragged[1] = updated[0], updated[1]
        points.sort(key=lambda item: item[0])
        self._drag_index = next((index for index, point in enumerate(points) if point is dragged), min(self._drag_index, 3))
        if self.active_curve == "size":
            self.size_curve_changed.emit(copy.deepcopy(self.size_points))
        else:
            self.alpha_curve_changed.emit(copy.deepcopy(self.alpha_points))
        self.update()

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_index = None


class VfxTimelineCanvas(QWidget):
    """Dark timeline view with draggable playhead and curve keyframes."""

    time_changed = Signal(float)
    _scrubbing = Signal(bool)
    keyframe_changed = Signal(dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(96)
        self.setMouseTracking(True)
        self.timeline: dict[str, Any] = {"duration": 1.0, "tracks": []}
        self.current_time = 0.0
        self._drag_playhead = False
        self._drag_keyframe: Optional[tuple[int, str, int]] = None

    def set_document(self, document: Mapping[str, Any]) -> None:
        timeline = document.get("timeline") if isinstance(document, Mapping) else None
        self.timeline = copy.deepcopy(dict(timeline)) if isinstance(timeline, Mapping) else {"duration": _finite(document.get("duration", 1.0), 1.0, 0.001, 86_400.0), "tracks": []}
        if not isinstance(self.timeline.get("tracks"), list):
            self.timeline["tracks"] = []
        self.timeline["duration"] = _finite(self.timeline.get("duration", document.get("duration", 1.0)), 1.0, 0.001, 86_400.0)
        self.current_time = max(0.0, min(self.timeline["duration"], self.current_time))
        self.update()

    def set_time(self, time: float, emit: bool = False) -> None:
        duration = _finite(self.timeline.get("duration", 1.0), 1.0, 0.001, 86_400.0)
        self.current_time = max(0.0, min(duration, _finite(time, 0.0, 0.0, duration)))
        self.update()
        if emit:
            self.time_changed.emit(self.current_time)

    @property
    def playhead_time(self) -> float:
        return self.current_time

    def _plot_rect(self) -> QRectF:
        metrics = self.fontMetrics()
        duration = _finite(self.timeline.get("duration", 1.0), 1.0)
        right = max(32, metrics.horizontalAdvance(f"{duration:.2f}s") // 2 + 6)
        return QRectF(90.0, 12.0, max(1.0, self.width() - 90 - right),
                      max(1.0, self.height() - metrics.height() - 18))

    def _time_to_x(self, time: float) -> float:
        rect = self._plot_rect()
        duration = max(_finite(self.timeline.get("duration", 1.0), 1.0, 0.001, 86_400.0), 0.001)
        return rect.left() + max(0.0, min(1.0, time / duration)) * rect.width()

    def _x_to_time(self, x: float) -> float:
        rect = self._plot_rect()
        duration = max(_finite(self.timeline.get("duration", 1.0), 1.0, 0.001, 86_400.0), 0.001)
        return max(0.0, min(duration, (x - rect.left()) / max(rect.width(), 1.0) * duration))

    def _track_geometry(self, index: int) -> QRectF:
        rect = self._plot_rect()
        rows = max(len(self.timeline.get("tracks", [])), 1)
        row_height = rect.height() / rows
        return QRectF(rect.left(), rect.top() + index * row_height + 2.0, rect.width(), max(12.0, row_height - 4.0))

    def paintEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors = get_workbench_paint_palette(self.palette())
        painter.fillRect(self.rect(), colors["bg"])
        rect = self._plot_rect()
        painter.setPen(QPen(colors["grid"], 1))
        duration = _finite(self.timeline.get("duration", 1.0), 1.0)
        metrics = painter.fontMetrics()
        spacing = metrics.horizontalAdvance(f"{duration:.2f}s") + 8
        stride = next(n for n in (1, 2, 5, 10) if n == 10 or rect.width() * n >= spacing * 10)
        for step in range(11):
            x = rect.left() + rect.width() * step / 10.0
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            painter.setPen(QPen(colors["muted"], 1))
            if step % stride == 0:
                tick = f"{duration * step / 10.0:.2f}s"
                painter.drawText(QPointF(x - metrics.horizontalAdvance(tick) / 2,
                                         rect.bottom() + metrics.ascent() + 3), tick)
            painter.setPen(QPen(colors["grid"], 1))
        tracks = self.timeline.get("tracks", [])
        for index, track in enumerate(tracks if isinstance(tracks, list) else []):
            if not isinstance(track, Mapping):
                continue
            row = self._track_geometry(index)
            label = str(track.get("name", track.get("track_id", f"Emitter {index + 1}")))
            painter.setPen(QPen(colors["text"], 1))
            if label.startswith("Emitter ") and label[8:].isdigit():
                label = "发射器 " + label[8:]
            painter.drawText(QPointF(6.0, row.top() + row.height() * 0.7),
                             metrics.elidedText(label, Qt.ElideRight, 80))
            start = _finite(track.get("start_time", track.get("start", 0.0)), 0.0, 0.0, 86_400.0)
            end = _finite(track.get("end_time", track.get("end", self.timeline.get("duration", 1.0))), 1.0, start, 86_400.0)
            bar = QRectF(self._time_to_x(start), row.top(), max(4.0, self._time_to_x(end) - self._time_to_x(start)), row.height())
            painter.fillRect(bar, colors["line"])
            painter.setPen(QPen(colors["accent"], 1))
            painter.drawRect(bar)
            curves = (("size_curve", colors["blue"]), ("color_curve", colors["pink"]), ("thermal_curve", colors["orange"]))
            for curve_name, color in curves:
                points = track.get(curve_name, [])
                if not isinstance(points, list):
                    continue
                painter.setBrush(QBrush(color))
                for key_index, point in enumerate(points[:64]):
                    if not isinstance(point, Mapping):
                        continue
                    local = _finite(point.get("time", point.get("t", 0.0)), 0.0, 0.0, max(end - start, 0.001))
                    pixel = QPointF(self._time_to_x(start + local), row.center().y())
                    painter.drawPolygon(QPolygonF([QPointF(pixel.x(), pixel.y() - 4.0), QPointF(pixel.x() + 4.0, pixel.y()), QPointF(pixel.x(), pixel.y() + 4.0), QPointF(pixel.x() - 4.0, pixel.y())]))
        playhead = self._time_to_x(self.current_time)
        painter.setPen(QPen(colors["red"], 2))
        painter.drawLine(QPointF(playhead, rect.top() - 4.0), QPointF(playhead, rect.bottom() + 2.0))

    def _nearest_keyframe(self, position: QPointF) -> Optional[tuple[int, str, int]]:
        tracks = self.timeline.get("tracks", [])
        if not isinstance(tracks, list):
            return None
        for index, track in enumerate(tracks):
            if not isinstance(track, Mapping):
                continue
            row = self._track_geometry(index)
            if not row.contains(position):
                continue
            start = _finite(track.get("start_time", track.get("start", 0.0)), 0.0, 0.0, 86_400.0)
            end = _finite(track.get("end_time", track.get("end", self.timeline.get("duration", 1.0))), 1.0, start, 86_400.0)
            for curve_name in ("size_curve", "color_curve", "thermal_curve"):
                points = track.get(curve_name, [])
                if not isinstance(points, list):
                    continue
                for key_index, point in enumerate(points[:64]):
                    if isinstance(point, Mapping):
                        x = self._time_to_x(start + _finite(point.get("time", 0.0), 0.0, 0.0, max(end - start, 0.001)))
                        if abs(x - position.x()) <= 9.0:
                            return index, curve_name, key_index
        return None

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        if event.button() != Qt.MouseButton.LeftButton:
            return
        position = event.position()
        nearest = self._nearest_keyframe(position)
        if nearest is not None:
            self._drag_keyframe = nearest
            return
        if self._plot_rect().contains(position):
            self._drag_playhead = True
            self._scrubbing.emit(True)
            self.set_time(self._x_to_time(position.x()), emit=True)

    def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        position = event.position()
        if self._drag_playhead:
            self.set_time(self._x_to_time(position.x()), emit=True)
            return
        if self._drag_keyframe is None:
            return
        track_index, curve_name, key_index = self._drag_keyframe
        tracks = self.timeline.get("tracks", [])
        if not isinstance(tracks, list) or track_index >= len(tracks) or not isinstance(tracks[track_index], dict):
            return
        track = tracks[track_index]
        points = track.get(curve_name, [])
        if not isinstance(points, list) or key_index >= len(points) or not isinstance(points[key_index], dict):
            return
        start = _finite(track.get("start_time", track.get("start", 0.0)), 0.0, 0.0, 86_400.0)
        local_time = max(0.0, self._x_to_time(position.x()) - start)
        target = points[key_index]
        target["time"] = local_time
        points.sort(key=lambda item: _finite(item.get("time", 0.0)) if isinstance(item, Mapping) else 0.0)
        new_index = next((index for index, point in enumerate(points) if point is target), key_index)
        self._drag_keyframe = (track_index, curve_name, new_index)
        self.keyframe_changed.emit({"track_index": track_index, "curve": curve_name, "index": new_index, "time": local_time})
        self.update()

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton:
            if self._drag_playhead:
                self._scrubbing.emit(False)
            self._drag_playhead = False
            self._drag_keyframe = None


def _rgba(value):
    """MMRFX stores RRGGBBAA, while QColor's eight-digit constructor reads AARRGGBB."""
    if isinstance(value, str) and len(value.lstrip("#")) == 8:
        raw = value.lstrip("#")
        return QColor("#" + raw[6:] + raw[:6])
    return QColor(value)


def _hex(color):
    return color.name().upper() + f"{color.alpha():02X}"


def _sample(points, t):
    for (a, left), (b, right) in zip(points, points[1:]):
        if t <= b:
            return left + (right-left)*max(0., (t-a)/max(.00001, b-a))
    return points[-1][1]


def _mix(a, b, t):
    return tuple(x+(y-x)*t for x, y in zip(a, b))


def _range_value(value, t, default):
    if isinstance(value, (tuple, list)):
        if not value:
            return default
        return _finite(value[0], default)*(1-t) + _finite(value[-1], default)*t
    return _finite(value, default)


def _vec(value, default=(0, 0, 0)):
    if not isinstance(value, (list, tuple)):
        value = default
    return QVector3D(*[_finite(v) for v in (list(value[:3]) + [0]*3)[:3]])


def _tint(value):
    if isinstance(value, (tuple, list)) and len(value) in (3, 4):
        return tuple(_finite(v, 0., 0., 1.) for v in value) + (1.,) * (4-len(value))
    return _rgba(_color(value, "#FFFFFFFF")).getRgbF()


def _nova_root():
    origin = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve()
    for parent in origin.parents:
        for candidate in (parent / "tsubunova", parent / "tools" / "tsubunova"):
            if candidate.is_dir():
                return candidate
    return baker.DEFAULT_TSUBUNOVA_ROOT


def _output_assets():
    nova = _nova_root()
    base = nova.parent.parent if nova.parent.name.lower() == "tools" else nova.parent
    return base / "outputs/mmrfx_mcp/assets"


def _slug(value):
    return "".join(c for c in str(value).casefold() if c.isalnum())


def _sheet_uv(book, t, elapsed):
    if isinstance(book, (list, tuple)):
        # The legacy runtime exporter writes [cols, rows, fps].
        fields = ("cols", "rows", "fps") if len(book) == 3 else ("cols", "rows", "frames", "fps")
        book = dict(zip(fields, book))
    if not isinstance(book, Mapping):
        book = {}
    cols = _clamp_int(book.get("cols"), 1, 1, 1024)
    rows = _clamp_int(book.get("rows"), 1, 1, 1024)
    frames = _clamp_int(book.get("frames"), cols*rows, 1, cols*rows)
    fps = _finite(book.get("fps"), 0, 0, 1000)
    frame = min(frames-1, int(elapsed*fps if fps else t*frames))
    y, x = divmod(frame, cols)
    return x/cols, y/rows, (x+1)/cols, (y+1)/rows



_RING_GLSL = """
    uniform float u_time;
    float hash2(vec2 p){
        vec3 q=fract(p.xyx*vec3(.1031,.1030,.0973));
        q+=dot(q,q.yzx+33.33);
        return fract((q.x+q.y)*q.z);
    }
    float noise2d(vec2 p){
        vec2 i=floor(p), f=fract(p);
        f=f*f*(3.-2.*f);
        return mix(mix(hash2(i),hash2(i+vec2(1.,0.)),f.x),
                   mix(hash2(i+vec2(0.,1.)),hash2(i+1.),f.x),f.y);
    }
    float fbm(vec2 p){
        return (.5*noise2d(p)+.25*noise2d(2.*p)+.125*noise2d(4.*p))/.875;
    }
    vec4 beamEnergy(vec2 coord){
        float d=abs(2.0*coord.y-1.0);
        float plasma=fbm(vec2(coord.x*15.-u_time*3.,coord.y*3.+u_time*.4));
        float core=exp(-85.*d*d);
        float halo=exp(-4.*d*d)*(1.-smoothstep(.72,1.,d));
        float ends=smoothstep(0.,.05,min(coord.x,1.-coord.x));
        return vec4(vec3(.8+.55*core+.3*plasma),
                    ends*(.6*core+(.21+.19*plasma)*halo));
    }
    // Wrap both lattice corners before hashing. Cubic interpolation has
    // zero slope at cell boundaries, including the periodic boundary.
    float periodicNoise(vec2 p, float period){
        vec2 i=floor(p), f=fract(p);
        f=f*f*(3.-2.*f);
        vec2 a=vec2(mod(i.x,period),i.y);
        vec2 b=vec2(mod(i.x+1.,period),i.y);
        vec2 dy=vec2(0.,1.);
        return mix(mix(hash2(a),hash2(b),f.x),
                   mix(hash2(a+dy),hash2(b+dy),f.x),f.y);
    }
    float periodicFbm(vec2 p, float period){
        return (4.*periodicNoise(p,period)+2.*periodicNoise(2.*p,2.*period)
                +periodicNoise(4.*p,4.*period))/7.;
    }
    vec4 meshEnergy(vec2 coord, float cut, bool fire){
        float v=clamp(coord.y,0.,1.);
        float flow=periodicFbm(vec2(6.*coord.x,4.*v-u_time*.85),6.);
        float detail=periodicFbm(vec2(12.*coord.x+flow*1.7,9.*v-u_time*1.6+flow),12.);
        // Collapse angular variation at the pole without opening a hole.
        float pole=smoothstep(.82,1.,v);
        float mist=mix(.55*flow+.45*detail,.52,pole);
        float silk=(1.-pole)*(1.-smoothstep(.01,.11,abs(detail+.35*flow-.68)));
        float mask=1., rim=0.;
        if(cut>0.001){
            float fade=.65*v+.35*mist-cut;
            mask=smoothstep(0.0, 0.06, fade);
            rim=1.-smoothstep(.025,.105,fade);
        }
        float envelope=smoothstep(0.,.12,v)*(1.-.42*pole);
        vec3 energy=fire ? mix(vec3(1.,.24,.04),vec3(1.8,1.1,.55),mist)
                         : vec3(.82+.38*mist);
        return vec4(energy+.55*silk+rim*vec3(1.6,.88,.36),
                    envelope*mask*(.08+.28*mist+.24*silk+.32*rim));
    }
    vec2 clouds(vec2 fp){
        float n1=fbm(fp);
        float n2=fbm(fp*2.15+vec2(n1*1.4,-u_time*.8));
        return vec2(n1,n2);
    }
    vec4 shockwave(vec2 coord, bool fire){
        vec2 fp=vec2(coord.x*9.,coord.y*5.5)+vec2(u_time*.55,-u_time*1.35);
        vec2 n=clouds(fp);
        // Crossfade to the start of the polar strip at the wrap seam.
        if(coord.x>.88) n=mix(n,clouds(fp-vec2(9.,0.)),smoothstep(.88,1.,coord.x));
        float v=clamp(coord.y,0.,1.);
        float radEdge=pow(max(sin(v*3.14159265),0.),.75);
        float d=(v-.86)/.09;
        float rimRing=exp(-d*d);
        float ridge=1.-smoothstep(.01,.16,abs(n.y-.5));
        float mist=smoothstep(.21,.78,n.x*.6+n.y*.4);
        float edge=rimRing*(.76+.38*n.x)*smoothstep(0.,.08,1.-v);
        if(fire){
            float line=(v-.86+.055*(n.y-.5))/.035;
            float core=exp(-line*line);
            return vec4(mix(vec3(1.,.16,.02),vec3(2.,1.1,.45),core),
                        .065*radEdge*mist+.24*edge+.69*core);
        }
        return vec4(vec3(.76+.42*ridge+.36*edge),
                    radEdge*mist*(.12+.32*ridge)+.69*edge);
    }
"""


class _Scene:
    """Shared world-space primitives. Transparent surfaces are sorted back to front."""
    def __init__(self, canvas, *, camera_only=False, hdr=False):
        self.hdr = hdr
        self.doc, self.time = canvas.document, canvas.current_time
        self.canvas = canvas
        self.blend = "alpha"
        self._sample_burst = canvas._show_initial_burst and self.time <= .001
        az, el = math.radians(canvas.yaw), math.radians(canvas.pitch)
        direction = QVector3D(math.cos(az)*math.cos(el), math.sin(az)*math.cos(el), math.sin(el))
        self.right = QVector3D(-math.sin(az), math.cos(az), 0)
        self.up = QVector3D.crossProduct(direction, self.right)
        target = QVector3D(0, 0, 22)
        self.view = QMatrix4x4()
        self.eye = target + direction*canvas.distance
        self.view.lookAt(self.eye, target, self.up)
        self.matrix = QMatrix4x4()
        self.matrix.perspective(43., canvas.width()/max(1, canvas.height()), .5, 5000.)
        self.matrix *= self.view
        self.grid, self.surfaces = [], []
        self.remaining = 800
        for i in range(-12, 13):
            c = (.22, .39, .5, .7) if not i else (.16, .23, .31, .55 if i % 4 == 0 else .3)
            if hdr:
                c = (*(v**2.2 for v in c[:3]), c[3])
            for axis in (0, 1):
                def point(d):
                    return QVector3D(i*20, d, 0) if axis else QVector3D(d, i*20, 0)
                self.grid.append((point(-240), point(240), c))
        if camera_only:
            return
        for key in ("ground_decal", "dynamic_light"):
            item = self.doc.get(key)
            if not isinstance(item, dict) or not item.get("enabled", True):
                continue
            radius = _finite(item.get("radius"), 70, 0, 2000)
            if key == "ground_decal":
                p = self.time / _finite(item.get("duration"), 1, .001)
                if p < 1:
                    icy = "frost" in str(item.get("texture")).lower()
                    color = _tint(item.get("color", "#56BFFFFF" if icy else "#F05319FF"))
                    if hdr:
                        color = (*(v**2.2 for v in color[:3]), color[3])
                    self.ring(QVector3D(), 0, radius, color, .24*(1-p))
                    self.ring(QVector3D(), radius*.92, radius, color, .75*(1-p))
            else:
                power = _finite(item.get("intensity"), 1, 0, 20)
                color = _tint(item.get("color", "#FFB658FF"))
                if hdr:
                    color = (*(v**2.2 for v in color[:3]), color[3])
                self.glow(QVector3D(0, 0, .2), radius, color,
                          min(.8, power*.15), ground=True)
        for index, layer in enumerate(self.doc.get("layers", [])[:MMRFX_MAX_LAYERS]):
            if isinstance(layer, dict) and layer.get("enabled", True):
                self.layer(layer, index)
        self.surfaces.sort(key=lambda item: item[0])

    def surface(self, vertices, color, alpha, soft=0, texture=None, uv=(0., 0., 1., 1.)):
        if alpha <= .001 or color[3] <= 0 or len(self.surfaces) >= 10000:
            return
        center = (vertices[0]+vertices[2])*.5
        self.surfaces.append((self.view.map(center).z(), vertices,
                              (*color[:3], min(1., alpha*color[3])), soft, self.blend, texture, uv))

    def glow(self, pos, size, color, alpha, ground=False, smoke=False):
        a, b = (QVector3D(size, 0, 0), QVector3D(0, size, 0)) if ground else (self.right*size, self.up*size)
        self.surface((pos-a-b, pos+a-b, pos+a+b, pos-a+b), color, alpha, 2 if smoke else 1)

    def ring(self, center, inner, outer, color, alpha, kernel=3):
        if outer <= inner:
            return
        for i in range(64):
            a, b = i*math.tau/64, (i+1)*math.tau/64
            u, v = QVector3D(math.cos(a), math.sin(a), 0), QVector3D(math.cos(b), math.sin(b), 0)
            self.surface((center+u*inner, center+u*outer, center+v*outer, center+v*inner),
                         color, alpha, kernel, uv=(i/64, 0., (i+1)/64, 1.))

    def layer(self, layer, index):
        self.blend = str(layer.get("blend", "additive")).lower()
        age = self.time - _finite(layer.get("delay"))
        duration = _finite(layer.get("duration"), 1, .001)
        if age < 0 or age > duration:
            return
        p = age/duration
        base = _vec(layer.get("offset"))
        colors = layer.get("colors") or self.doc.get("color_stops")
        if isinstance(colors, str) or (isinstance(colors, (list, tuple)) and colors and
                                       isinstance(colors[0], (int, float))):
            colors = [colors]
        palette = [_tint(c) for c in colors] if isinstance(colors, (list, tuple)) and colors else [_tint("#FFFFFFFF")]
        hdr = _finite(layer.get("hdr_intensity"), 1, .1, 12)

        def shade(t):
            x = t*(len(palette)-1)
            i = int(x)
            c = _mix(palette[i], palette[min(i+1, len(palette)-1)], x-i)
            if layer.get("blackbody"):
                # Sample Planck radiance at red, green and blue wavelengths (nm).
                kelvin = 6500-5000*t
                radiance = [(650/w)**5/math.expm1(14387769/(w*kelvin)) for w in (650, 550, 450)]
                peak = max(radiance)
                heat = [v/peak for v in radiance]
                c = (*(channel*gain for channel, gain in zip(c, heat)), c[3])
            if self.hdr:
                e_gain = hdr / (1. + .14*hdr)
                return (*(e_gain*max(0., v)**2.2 for v in c[:3]), c[3])
            return (*[1-math.exp(-1.6*hdr*v) for v in c[:3]], c[3])

        color = shade(p)
        shape = layer.get("mesh_shape")
        kind = layer.get("type")
        if kind in ("mesh", "mesh_fx"):
            self.mesh(layer, canonical_mesh_shape(shape), base, p, color)
        elif kind in ("ring", "distortion"):
            r = _range_value(layer.get("outer_r", layer.get("outer_radius")), p, 12+82*p)
            inner = _range_value(layer.get("inner_r", layer.get("inner_radius")), p, r*.93)
            self.ring(base, max(0, inner), r, color, .72 if kind == "ring" else .32,
                      4 if layer.get("blackbody") else 3)
        elif kind in ("ribbon", "beam", "chain", "chain_lightning"):
            points = []
            for i in range(33):
                t = i/32
                if kind == "ribbon":
                    angle = 5*p - 3*t
                    pos = base + QVector3D(65*math.cos(angle), 65*math.sin(angle), 8+40*t)
                    width = (1-t)*_finite(layer.get("width"), 12)
                else:
                    noise = math.sin(i*131+int(age*19))*math.sin(math.pi*t) if kind != "beam" else 0.
                    pos = base + _vec(layer.get("end_offset"), (92, 0, 55))*t + QVector3D(0, noise*11, noise*6)
                    width = _finite(layer.get("width"), 6)*.35
                points.append((pos, width))
            sides = []
            for i, (pos, _) in enumerate(points):
                tangent = points[min(32, i+1)][0] - points[max(0, i-1)][0]
                side = QVector3D.crossProduct(tangent, self.eye - pos)
                if side.lengthSquared() < 1e-6:
                    side = self.right if abs(QVector3D.dotProduct(tangent.normalized(), self.up)) > .9 else self.up
                else:
                    side.normalize()
                if sides and QVector3D.dotProduct(side, sides[-1]) < 0:
                    side = -side
                sides.append(side)
            for i in range(1, 33):
                start, w = points[i-1]
                pos, width = points[i]
                a, b = sides[i-1]*(w*2.2), sides[i]*(width*2.2)
                self.surface((start-a, pos-b, pos+b, start+a), color, 1., 2.25,
                             uv=((i-1)/32, 0., i/32, 1.))
        else:
            mode = layer.get("render_mode")
            faces = preview_mesh(layer, self.canvas.roots()) if mode in ("mesh", "mesh_3d") else None
            texture = None if faces else self.canvas.resolve_texture(layer.get("texture"))
            size_curve = _curve_points(layer.get("size_curve"), self.doc.get("size_curve", DEFAULT_SIZE_CURVE))
            alpha_curve = _curve_points(layer.get("alpha_curve"), self.doc.get("alpha_curve", DEFAULT_ALPHA_CURVE))
            curl = _finite(layer.get("curl_strength", layer.get("noise_turbulence")), 0, 0, 100)
            smoke = layer.get("lit_smoke")
            burst = _clamp_int(layer.get("burst"), 8, 0, 300)
            rate = _finite(layer.get("rate"), 12, 0, 500)
            # Sample only the idle emitter. Keep the playhead and other layers at zero.
            if not texture and self._sample_burst and burst and not _finite(layer.get("delay")):
                age = min(.28, duration * .5, max(.01, _range_value(layer.get("life"), 1., .85)) * .5)
            count = min(self.remaining, 300, burst + int(rate*age))
            self.remaining -= count
            axis = _vec(layer.get("dir"), (0,0,1)).normalized()
            if axis.isNull():
                axis = QVector3D(0,0,1)
            tangent = QVector3D.crossProduct(axis, QVector3D(0,0,1) if abs(axis.z()) < .99
                                             else QVector3D(1,0,0)).normalized()
            bitangent = QVector3D.crossProduct(axis, tangent)
            spread = math.radians(_finite(layer.get("spread_deg"), 0 if texture else 180, 0, 180))
            for i in range(count):
                # Rate particles are enumerated newest first. Keep each birth's seed
                # stable as it advances through the list.
                birth = i if i < burst else int(age*rate)-1-(i-burst)+burst
                seed = (birth*.61803399 + index*.37) % 1
                life = max(.01, _range_value(layer.get("life"), seed, .85))
                elapsed = age if i < burst else (i-burst + age*rate%1)/max(.01, rate)
                t = elapsed/life
                if t >= 1:
                    continue
                a = birth*2.4 + index + t*curl*.12
                speed = _range_value(layer.get("speed"), 1-seed, 0 if texture else 60)
                radius = max(.3, _range_value(layer.get("size"), t, 9)*(.25+_sample(size_curve, t)))
                if i < burst:
                    radius *= min(1., .32 + 2*t)
                gravity = _finite(layer.get("gravity"))
                radial = radial_emission(layer, birth*2.4+index, seed)
                if radial:
                    origin, direction = radial
                    velocity = QVector3D(*direction)*speed
                    pos = base+QVector3D(*origin)+velocity*elapsed+QVector3D(0,0,gravity*elapsed**2*.5)
                else:
                    # Uniform solid-angle sampling. Sprite size never affects the spawn point.
                    cosine = 1.-seed*(1.-math.cos(spread))
                    outward = tangent*math.cos(a) + bitangent*math.sin(a)
                    velocity = (axis*cosine + outward*math.sqrt(max(0., 1.-cosine*cosine)))*speed
                    pos = base + velocity*elapsed + QVector3D(0,0,gravity*elapsed**2*.5)
                velocity += QVector3D(0,0,gravity*elapsed)
                if faces or mode in ("stretched", "horizontal", "vertical"):
                    opacity = _sample(alpha_curve, t)*(1-t)
                    if faces:
                        self.model_particle(faces, pos, radius, velocity, layer.get("mesh_align_velocity"),
                                            seed*math.tau+elapsed*5, shade(t), opacity,
                                            layer.get("blackbody") and shape == "rock_chunk")
                        continue
                    x, y = self.right*radius, QVector3D(0,0,radius)
                    if mode == "horizontal":
                        x, y = QVector3D(radius,0,0), QVector3D(0,radius,0)
                    elif mode == "stretched":
                        view = (self.eye-pos).normalized()
                        side = QVector3D.crossProduct(velocity, view).normalized()
                        if side.isNull():
                            side = self.right
                        x = side*(radius*.32)
                        y = QVector3D.crossProduct(view, side)*(radius+velocity.length()*layer.get("stretch_scale",1)*.045)
                    self.surface((pos-x-y,pos+x-y,pos+x+y,pos-x+y), shade(t), opacity, int(mode=="stretched"),
                                 texture=texture, uv=_sheet_uv(layer.get("flipbook"), t, elapsed))
                    continue
                if texture:
                    size = max(.1, _range_value(layer.get("size"), t, 64))*.5
                    if layer.get("size_curve"):
                        size *= max(.01, _sample(size_curve, t))
                    a, b = self.right*size, self.up*size
                    opacity = _sample(alpha_curve, t) if layer.get("alpha_curve") else 1.
                    self.surface((pos-a-b, pos+a-b, pos+a+b, pos-a+b), shade(t), opacity,
                                 texture=texture, uv=_sheet_uv(layer.get("flipbook"), t, elapsed))
                    continue
                alpha = _sample(alpha_curve, t)*(1-t)
                if i < burst:
                    alpha = max(alpha, .45*max(0., 1-6*t)) / max(1., math.sqrt(burst/12))
                if layer.get("soft_depth", True):
                    alpha *= min(1., max(0., (pos.z()+radius)/(2*radius)))
                c = shade(t)
                if smoke:
                    c = (*[v*.65 for v in c[:3]], c[3])
                self.glow(pos, radius*(3 if smoke else 1.8), c, alpha, smoke=smoke)
                if not smoke:
                    self.glow(pos, radius*.6, c, alpha)

    def model_particle(self, faces, center, size, velocity, align, phase, color, alpha, molten=False):
        if alpha <= .001 or color[3] <= 0 or len(self.surfaces) >= 10000:
            return
        axes = [QVector3D(*axis) for axis in particle_frame(velocity.toTuple(), align, phase)]
        light = QVector3D(-.56, -.62, .55).normalized()
        eye = (self.eye-center).normalized()

        def rotate(point):
            x, y, z = point
            return axes[0]*x + axes[1]*y + axes[2]*z

        for face, normals in faces[:10000-len(self.surfaces)]:
            points = [rotate(point) for point in face]
            if normals:
                normal = rotate(tuple(sum(axis)/len(normals) for axis in zip(*normals))).normalized()
            else:
                normal = QVector3D.normal(points[1]-points[0], points[2]-points[0])
            rim = max(0., 1-abs(QVector3D.dotProduct(normal, eye)))**2.5
            sun = min(1., max(0., (QVector3D.dotProduct(normal, light)+.35)/1.35))
            sky = .5+.5*normal.z()
            heat = .45 + .55*rim if molten and self.blend != "additive" else 0.
            rgb = []
            for v, low, high, warm, lava, gold in zip(color, (.26,.22,.24), (.55,.60,.70),
                                                      (1.15,1.02,.86), (1.,.32,.045), (2.8,1.05,.22)):
                lit = v*(low+(high-low)*sky+warm*sun)*(1.+1.35*rim)
                if molten:
                    crust = .055*lit + lava*rim*max(color[:3])
                    lit = crust*(1.-heat) + gold*heat
                rgb.append(lit)
            tint = (*rgb, color[3])
            vertices = [center+point*size for point in points]
            if len(vertices) == 3:
                vertices.append(vertices[-1])
            self.surface(vertices, tint, alpha, -1)

    def mesh(self, layer, shape, base, p, color):
        if shape in ("rock_chunk", "crystal_shard", "ember_shard", "debris_plate"):
            self.model_particle(preview_mesh(layer, self.canvas.roots()), base, 36, QVector3D(),
                                False, p*5, color, 1-p*.5, layer.get("blackbody") and shape == "rock_chunk")
            return
        uv_scroll = layer.get("uv_scroll", [.6, 0.])
        scroll_u = -_range_value(uv_scroll, 0, .6)*self.time
        cut = min(.98, max(.01, p)) if layer.get("dissolve") else 0.
        soft = (6. if layer.get("blackbody") else 5.) + cut
        heat = _finite(layer.get("heat_distortion"), 0, 0, 1)

        def vertex(u, v):
            a = math.tau*u
            if shape == "crescent_arc":
                a = (u-.5)*3.8 + p*3
                r, z = 58+22*v*math.sin(math.pi*u), 18+20*u+5*v
            elif shape == "shockwave_cone":
                r, z = 12+60*v, 35*(1-v)
            elif shape == "icicle":
                r, z = 22*(1-v), 100*v
            elif shape == "dome":
                radius = 20+65*p
                r, z = radius*math.cos(v*math.pi/2), radius*math.sin(v*math.pi/2)
            elif shape == "vortex_funnel":
                a += v*4+p*6
                r, z = 8+48*v*v, 100*v
            elif shape == "pillar":
                r, z = 23, 95*v
            else:
                raise ValueError("Unsupported mesh shape")
            if shape in ("dome", "icicle"):
                r = 0. if v == 1. else r
                r += heat*3*(1-v)*math.sin(5*a+v*12+p*17)
            else:
                r += heat*3*math.sin(5*a+v*12+p*17)
            return base + QVector3D(r*math.cos(a), r*math.sin(a), z)

        n, m = 48, 16
        rows = [[vertex(i/n, j/m) for i in range(n)] for j in range(m+1)]
        for j, row in enumerate(rows):
            row.append(vertex(1., j/m) if shape == "crescent_arc" else row[0])
        for j in range(m):
            a, b = rows[j], rows[j+1]
            for i in range(n):
                self.surface((a[i], a[i+1], b[i+1], b[i]), color, 1-p*.55, soft,
                             uv=(i/n+scroll_u, j/m, (i+1)/n+scroll_u, (j+1)/m))


def _surface_uv(soft, l, t, r, b):
    if soft >= 4.5:
        return ((l, t), (r, t), (r, b), (l, b))
    if soft in (3, 4):
        return ((l, t), (l, b), (r, b), (r, t))
    return ((l, b), (r, b), (r, t), (l, t))

try:
    from PySide6.QtOpenGLWidgets import QOpenGLWidget
except ImportError:
    QOpenGLWidget = None


def _attach_shader(program, kind, source):
    shader = GL.glCreateShader(kind)
    try:
        GL.glShaderSource(shader, source)
        GL.glCompileShader(shader)
        if not GL.glGetShaderiv(shader, GL.GL_COMPILE_STATUS):
            raise RuntimeError(GL.glGetShaderInfoLog(shader))
        GL.glAttachShader(program, shader)
    finally:
        GL.glDeleteShader(shader)


class Vfx3DPreviewGLWidget(QOpenGLWidget or QWidget):
    """Core-profile renderer. Keep transparent faces in back-to-front order."""
    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setDepthBufferSize(24)
        fmt.setProfile(QSurfaceFormat.CoreProfile)
        self.setFormat(fmt)
        self.textures = {}
        self.generation = -1
        self.program = self.vao = self.vbo = self.primitive_count = 0
        self.hdr_active = False
        self._targets, self._colors = [], []
        self._depth = 0
        self._post = 0
        self._extent = None
        self._hdr_failed = False

    def initializeGL(self):
        self.context().aboutToBeDestroyed.connect(self.cleanup, Qt.ConnectionType.UniqueConnection)
        try:
            self._hdr_failed = False
            self.program = GL.glCreateProgram()
            for kind, source in (
                (GL.GL_VERTEX_SHADER, """#version 330 core
                layout(location=0) in vec3 pos;
                layout(location=1) in vec4 color;
                layout(location=2) in vec2 uv;
                layout(location=3) in float soft;
                uniform mat4 camera;
                out vec4 tint;
                out vec2 coord;
                out vec2 cell_uv;
                flat out float kernel;
                void main(){
                    gl_Position=camera*vec4(pos,1);
                    tint=color; coord=uv; kernel=soft;
                    // Each quad emits corners 0,1,2,0,2,3 regardless of atlas frame.
                    const vec2 corners[6]=vec2[6](vec2(0,1),vec2(1,1),vec2(1,0),
                                                   vec2(0,1),vec2(1,0),vec2(0,0));
                    cell_uv=corners[gl_VertexID%6];
                }"""),
                (GL.GL_FRAGMENT_SHADER, """#version 330 core
                uniform sampler2D u_tex;
                uniform int u_use_tex;
                uniform int u_hdr;
                in vec4 tint;
                in vec2 coord;
                in vec2 cell_uv;
                flat in float kernel;
                out vec4 frag;
                """ + _RING_GLSL + """
                void main(){
                    frag=tint;
                    if(u_use_tex!=0){
                        vec4 tex=texture(u_tex,coord);
                        if(u_hdr!=0) tex.rgb=pow(max(tex.rgb,0.),vec3(2.2));
                        vec2 edge=min(cell_uv,1.-cell_uv);
                        tex.a*=smoothstep(0.,.08,min(edge.x,edge.y));
                        frag*=tex;
                    }
                    else if(kernel >= 4.5) frag*=meshEnergy(coord,fract(kernel),kernel>=6.);
                    else if(kernel>2.5) frag*=shockwave(coord,kernel>3.5);
                    else if(kernel > 2.05 && kernel < 2.5) frag*=beamEnergy(coord);
                    else if(kernel>0.5){
                        float a=max(0.,1.-length(2.*coord-1.));
                        frag.a*=kernel>1.5?a:a*a;
                    }
                }""")):
                _attach_shader(self.program, kind, source)
            GL.glLinkProgram(self.program)
            if not GL.glGetProgramiv(self.program, GL.GL_LINK_STATUS):
                raise RuntimeError(GL.glGetProgramInfoLog(self.program))
            self.vao = int(GL.glGenVertexArrays(1))
            self.vbo = int(GL.glGenBuffers(1))
            GL.glBindVertexArray(self.vao)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.vbo)
            for i, (count, offset) in enumerate(((3, 0), (4, 12), (2, 28), (1, 36))):
                GL.glEnableVertexAttribArray(i)
                GL.glVertexAttribPointer(i, count, GL.GL_FLOAT, False, 40, ctypes.c_void_p(offset))
            GL.glBindVertexArray(0)
        except Exception as exc:
            self.canvas.fallback(str(exc))

    def _release_hdr(self, valid=True):
        if valid:
            if self._depth:
                GL.glDeleteRenderbuffers(1, [self._depth])
            if self._targets:
                GL.glDeleteFramebuffers(len(self._targets), self._targets)
            if self._colors:
                GL.glDeleteTextures(self._colors)
            if self._post:
                GL.glDeleteProgram(self._post)
        self._targets.clear()
        self._depth = 0
        self._colors.clear()
        self._post = 0
        self._extent = None
        self.hdr_active = False

    def _prepare_hdr(self, width, height):
        if self._extent == (width, height):
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self._targets[0])
            return
        self._release_hdr()
        self._post = GL.glCreateProgram()
        _attach_shader(self._post, GL.GL_VERTEX_SHADER, """#version 330 core
            out vec2 uv;
            void main(){
                uv=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
                gl_Position=vec4(uv*2.-1.,0.,1.);
            }""")
        _attach_shader(self._post, GL.GL_FRAGMENT_SHADER, """#version 330 core
            in vec2 uv;
            out vec4 frag;
            uniform sampler2D source, bloom;
            uniform int stage;
            vec3 tap(vec2 p){
                vec3 c=texture(source,p).rgb;
                float peak=max(c.r,max(c.g,c.b));
                const float t=1.18, knee=.67*t;
                float soft=clamp(peak-t+knee,0.,2.*knee);
                soft=soft*soft/(4.*knee);
                return stage==0 ? c*max(soft,peak-t)/max(.001,peak) : c;
            }
            void main(){
                if(stage==2){
                    vec3 x=max(texture(source,uv).rgb+.32*texture(bloom,uv).rgb,0.);
                    // Neutral shoulder preserves dark sRGB values and highlight hue.
                    float peak=max(x.r,max(x.g,x.b));
                    if(peak>.76){
                        float mapped=1.-.24*.24/(peak-.52);
                        x=mix(x*(mapped/peak),vec3(mapped),1.-1./(1.+.15*(peak-mapped)));
                    }
                    frag=vec4(pow(x,vec3(1./2.2)),1.);
                }else{
                    vec2 d=(stage==0 ? vec2(2,0) : vec2(0,1))/vec2(textureSize(source,0));
                    vec3 c=.227027*tap(uv);
                    c+=.316216*(tap(uv+d*1.384615)+tap(uv-d*1.384615));
                    c+=.070270*(tap(uv+d*3.230769)+tap(uv-d*3.230769));
                    frag=vec4(c,1.);
                }
            }""")
        GL.glLinkProgram(self._post)
        if not GL.glGetProgramiv(self._post, GL.GL_LINK_STATUS):
            raise RuntimeError(GL.glGetProgramInfoLog(self._post))
        for scale in (1, 2, 2):
            self._targets.append(int(GL.glGenFramebuffers(1)))
            self._colors.append(int(GL.glGenTextures(1)))
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self._targets[-1])
            GL.glBindTexture(GL.GL_TEXTURE_2D, self._colors[-1])
            for key in (GL.GL_TEXTURE_MIN_FILTER, GL.GL_TEXTURE_MAG_FILTER):
                GL.glTexParameteri(GL.GL_TEXTURE_2D, key, GL.GL_LINEAR)
            for key in (GL.GL_TEXTURE_WRAP_S, GL.GL_TEXTURE_WRAP_T):
                GL.glTexParameteri(GL.GL_TEXTURE_2D, key, GL.GL_CLAMP_TO_EDGE)
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA16F, max(1,width//scale), max(1,height//scale),
                            0, GL.GL_RGBA, GL.GL_FLOAT, None)
            GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0,
                                      GL.GL_TEXTURE_2D, self._colors[-1], 0)
            if scale == 1 and hasattr(GL, "glGenRenderbuffers"):
                self._depth = int(GL.glGenRenderbuffers(1))
                GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, self._depth)
                try:
                    GL.glRenderbufferStorage(GL.GL_RENDERBUFFER, GL.GL_DEPTH_COMPONENT24, width, height)
                    GL.glFramebufferRenderbuffer(GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT,
                                                 GL.GL_RENDERBUFFER, self._depth)
                finally:
                    GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, 0)
            if GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) != GL.GL_FRAMEBUFFER_COMPLETE:
                raise RuntimeError("Incomplete HDR framebuffer")
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, self._targets[0])
        self._extent = width, height
        self.hdr_active = True

    def _composite(self, target, width, height):
        GL.glDisable(GL.GL_BLEND)
        GL.glUseProgram(self._post)
        GL.glUniform1i(GL.glGetUniformLocation(self._post, "source"), 0)
        GL.glUniform1i(GL.glGetUniformLocation(self._post, "bloom"), 1)
        for stage, output in enumerate((*self._targets[1:], target)):
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, output)
            scale = 1 if stage == 2 else 2
            GL.glViewport(0, 0, max(1,width//scale), max(1,height//scale))
            if stage == 2:
                GL.glActiveTexture(GL.GL_TEXTURE1)
                GL.glBindTexture(GL.GL_TEXTURE_2D, self._colors[2])
                GL.glActiveTexture(GL.GL_TEXTURE0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, self._colors[stage % 2])
            GL.glUniform1i(GL.glGetUniformLocation(self._post, "stage"), stage)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, 3)

    @Slot()
    def cleanup(self):
        if not self.isValid():
            # Context loss also destroys its objects. Never reuse their names.
            self._release_hdr(False)
            self.textures.clear()
            self.program = self.vao = self.vbo = 0
            return
        self.makeCurrent()
        try:
            self._release_hdr()
            if self.textures:
                GL.glDeleteTextures(list(self.textures.values()))
                self.textures.clear()
            if self.vbo:
                GL.glDeleteBuffers(1, [self.vbo])
                self.vbo = 0
            if self.vao:
                GL.glDeleteVertexArrays(1, [self.vao])
                self.vao = 0
            if self.program:
                GL.glDeleteProgram(self.program)
                self.program = 0
        finally:
            self.doneCurrent()

    def _texture(self, path):
        if path in self.textures:
            return self.textures[path]
        image = self.canvas.images[path].convertToFormat(QImage.Format_RGBA8888)
        if image.isNull():
            raise RuntimeError("纹理解码失败")
        handle = int(GL.glGenTextures(1))
        try:
            GL.glBindTexture(GL.GL_TEXTURE_2D, handle)
            for param in (GL.GL_TEXTURE_MIN_FILTER, GL.GL_TEXTURE_MAG_FILTER):
                GL.glTexParameteri(GL.GL_TEXTURE_2D, param, GL.GL_LINEAR)
            for param in (GL.GL_TEXTURE_WRAP_S, GL.GL_TEXTURE_WRAP_T):
                GL.glTexParameteri(GL.GL_TEXTURE_2D, param, GL.GL_CLAMP_TO_EDGE)
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA8, image.width(), image.height(),
                            0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, bytes(image.constBits()))
        except Exception:
            GL.glDeleteTextures([handle])
            raise
        self.textures[path] = handle
        return handle

    def paintGL(self):
        if self.canvas.render_backend != "opengl":
            return
        try:
            target = self.defaultFramebufferObject()
            ratio = self.devicePixelRatioF()
            w, h = max(1, round(self.width()*ratio)), max(1, round(self.height()*ratio))
            try:
                GL.glViewport(0, 0, w, h)
                if not self._hdr_failed:
                    self._prepare_hdr(w, h)
                self._draw_scene(_Scene(self.canvas, hdr=self.hdr_active))
                if self.hdr_active:
                    self._composite(target, w, h)
            except Exception:
                if self._hdr_failed:
                    raise
                self._hdr_failed = True
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, target)
                GL.glViewport(0, 0, w, h)
                GL.glActiveTexture(GL.GL_TEXTURE0)
                self._release_hdr()
                self._draw_scene(_Scene(self.canvas))
        except Exception as exc:
            self.canvas.fallback(str(exc))
        finally:
            GL.glBindVertexArray(0)
            GL.glUseProgram(0)
            GL.glActiveTexture(GL.GL_TEXTURE1)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glActiveTexture(GL.GL_TEXTURE0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)

    def _draw_scene(self, scene):
        self.primitive_count = len(scene.surfaces)
        if self.generation != self.canvas.generation:
            if self.textures:
                GL.glDeleteTextures(list(self.textures.values()))
                self.textures.clear()
            self.generation = self.canvas.generation
        for path in self.textures.keys() - self.canvas.images.keys():
            GL.glDeleteTextures([self.textures.pop(path)])
        gamma = 2.2 if self.hdr_active else 1.
        GL.glClearColor(*((c/255)**gamma for c in (11,14,23)), 1.)
        GL.glDepthMask(True)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_BLEND)
        GL.glUseProgram(self.program)
        GL.glBindVertexArray(self.vao)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self.vbo)
        GL.glUniformMatrix4fv(GL.glGetUniformLocation(self.program, "camera"), 1, False, scene.matrix.data())
        GL.glActiveTexture(GL.GL_TEXTURE0)
        GL.glUniform1i(GL.glGetUniformLocation(self.program, "u_tex"), 0)
        GL.glUniform1i(GL.glGetUniformLocation(self.program, "u_hdr"), int(self.hdr_active))
        GL.glUniform1f(GL.glGetUniformLocation(self.program, "u_time"), scene.time)
        use_tex = GL.glGetUniformLocation(self.program, "u_use_tex")

        def draw(data, mode, path=None, blend="alpha"):
            GL.glBindTexture(GL.GL_TEXTURE_2D, self._texture(path) if path else 0)
            GL.glUniform1i(use_tex, int(bool(path)))
            dst = GL.GL_ONE if blend == "additive" else GL.GL_ONE_MINUS_SRC_ALPHA
            GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, dst, GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glBufferData(GL.GL_ARRAY_BUFFER, len(data)*4, data.tobytes(), GL.GL_STREAM_DRAW)
            GL.glDrawArrays(mode, 0, len(data)//10)

        data = array("f")
        for a, b, color in scene.grid:
            for v in (a, b):
                data.extend((*v.toTuple(), *color, 0, 0, 0))
        draw(data, GL.GL_LINES)
        def batch_key(face):
            return face[5], face[4], face[3] == -1 and face[4] == "alpha"

        for (path, blend, depth), batch in groupby(scene.surfaces, batch_key):
            (GL.glEnable if depth else GL.glDisable)(GL.GL_DEPTH_TEST)
            data = array("f")
            for _, vertices, color, soft, _, _, (l, t, r, b) in batch:
                if path:
                    image = self.canvas.images[path]
                    dx, dy = .5/image.width(), .5/image.height()
                    l, t, r, b = l+dx, t+dy, r-dx, b-dy
                uv = _surface_uv(soft, l, t, r, b)
                for i in (0, 1, 2, 0, 2, 3):
                    data.extend((*vertices[i].toTuple(), *color, *uv[i], soft))
            draw(data, GL.GL_TRIANGLES, path, blend)
        GL.glDisable(GL.GL_DEPTH_TEST)



def _track(layer):
    if layer.get("mesh_shape") and layer.get("type") != "emitter":
        return "Meshes"
    if layer.get("type") in ("chain", "chain_lightning"):
        return "Beams"
    return LAYER_TO_TRACK.get(layer.get("type"), "Emitters")


class VfxPreviewCanvas(QWidget):
    """Realtime preview surface with a safe QPainter fallback for offscreen Qt."""

    def __init__(self, parent: Optional[QWidget] = None, *, asset_dir=None) -> None:
        super().__init__(parent)
        self.setObjectName("vfxPreview")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.asset_dir = Path(asset_dir).resolve() if asset_dir else None
        self.file_dir = None
        self.images, self.pixmaps, self.paths = {}, {}, {}
        self.generation = 0
        self.setMinimumHeight(132)
        self.document: dict[str, Any] = {}
        self.current_time = 0.0
        self.yaw, self.pitch, self.distance = -57., 62., 450.
        self._show_initial_burst = True
        self._last = None
        self.opengl_available = QOpenGLWidget is not None and QGuiApplication.platformName() not in (
            "offscreen", "minimal", "vnc")
        self.gl_widget = Vfx3DPreviewGLWidget(self) if self.opengl_available else None
        self.render_backend = "opengl" if self.opengl_available else "qPainter"
        self.setToolTip("拖动旋转 · 滚轮缩放")

    def set_asset_dir(self, path):
        self.asset_dir = Path(path).resolve() if path else None
        self.images.clear()
        self.pixmaps.clear()
        self.paths.clear()
        self.generation += 1
        self._redraw()

    def roots(self):
        if self.asset_dir:
            yield self.asset_dir
        if self.file_dir:
            yield self.file_dir
            for parent in self.file_dir.parents:
                yield parent / "assets"
        yield _output_assets()

    def resolve_texture(self, value):
        if not isinstance(value, str) or not value.lower().endswith(".png"):
            return None
        if value in self.paths:
            return self.paths[value]
        self.paths[value] = None
        path = Path(value.replace("\\", "/"))
        try:
            source = path if path.is_absolute() else None
            if source is None:
                for root in self.roots():
                    relative = path
                    if path.parts[0].casefold() == "assets" and root.name.casefold() == "assets":
                        relative = Path(*path.parts[1:])
                    if (root/relative).is_file():
                        source = root/relative
                        break
            if source is None:
                slug = _slug(path.stem)
                rows = baker.search_tsubunova_catalog(kind="flipbook", limit=4096, tsubunova_root=_nova_root())
                source = next((Path(row["abs_path"]) for row in rows
                               if slug in (_slug(row["id"]), _slug(Path(row["file"]).stem))), None)
            if source and source.is_file():
                key = str(source.resolve())
                if key not in self.images:
                    image = QImage(key, "PNG")
                    if image.isNull():
                        return None
                    self.images[key] = image
                self.paths[value] = key
        except (OSError, ValueError, RuntimeError, KeyError):
            return None
        return self.paths[value]

    def set_document(self, document: Mapping[str, Any]) -> None:
        layers = document.get("layers") if isinstance(document, Mapping) else None
        names = {str(layer.get("texture")) for layer in (layers or []) if isinstance(layer, Mapping)}
        self.paths = {k: v for k, v in self.paths.items() if k in names}
        for key in self.images.keys() - set(self.paths.values()):
            self.images.pop(key)
            self.pixmaps.pop(key, None)
        self.document = copy.deepcopy(dict(document)) if isinstance(document, Mapping) else {}
        self._redraw()

    def set_time(self, time: float) -> None:
        self.current_time = max(0.0, _finite(time, 0.0, 0.0, 86_400.0))
        self._redraw()

    def set_render_backend(self, backend: str) -> str:
        requested = str(backend).lower()
        self.render_backend = "opengl" if requested == "opengl" and self.opengl_available else "qPainter"
        if self.gl_widget:
            self.gl_widget.setVisible(self.render_backend == "opengl")
        self._redraw()
        return self.render_backend

    def _evaluation(self) -> dict[str, Any]:
        try:
            from ..core import mmrfx_composer
            evaluator = getattr(mmrfx_composer, "evaluate_timeline", None)
            if callable(evaluator):
                return evaluator(self.document, self.current_time)
        except Exception:
            pass
        return {"active_tracks": [], "thermal_peak": 0.0, "particle_count": 0.0}

    def fallback(self, reason):
        self.opengl_available = False
        self.render_backend = "qPainter"
        self.setToolTip(str(reason))
        if self.gl_widget:
            gl = self.gl_widget
            QTimer.singleShot(0, gl, gl.hide)
            QTimer.singleShot(0, gl, gl.cleanup)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.gl_widget:
            self.gl_widget.setGeometry(self.contentsRect())

    def showEvent(self, event):
        super().showEvent(event)
        if self.gl_widget:
            QTimer.singleShot(200, self, self._check_context)

    def _check_context(self):
        if self.gl_widget and self.gl_widget.isVisible() and not self.gl_widget.isValid():
            self.fallback("OpenGL context unavailable")

    def mousePressEvent(self, event):
        self._last = event.position()

    def mouseMoveEvent(self, event):
        if self._last is not None and event.buttons():
            d = event.position()-self._last
            self._last = event.position()
            self.yaw = (self.yaw+d.x()*.55) % 360
            self.pitch = max(4., min(88., self.pitch+d.y()*.45))
            self._redraw()

    def mouseReleaseEvent(self, event):
        self._last = None

    def wheelEvent(self, event):
        self.distance = max(50., min(1800., self.distance*math.exp(-event.angleDelta().y()*.001)))
        self._redraw()
        event.accept()

    def _redraw(self):
        if self.render_backend == "opengl" and self.gl_widget:
            self.gl_widget.update()
        else:
            self.update()

    def paintEvent(self, event):
        if self.render_backend == "opengl":
            return
        scene = _Scene(self)

        def project(v):
            pt = scene.matrix.map(QVector4D(v, 1.))
            if pt.w() < .5:
                return None
            return QPointF((1+pt.x()/pt.w())*self.width()/2, (1-pt.y()/pt.w())*self.height()/2)

        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.fillRect(self.contentsRect(), QColor("#0B0E17"))
            for a, b, c in scene.grid:
                start, end = project(a), project(b)
                if start is not None and end is not None:
                    painter.setPen(QColor.fromRgbF(*c))
                    painter.drawLine(start, end)
            painter.setPen(Qt.NoPen)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            for _, vertices, color, soft, blend, path, uv in scene.surfaces:
                points = [project(v) for v in vertices]
                if None in points:
                    continue
                painter.setCompositionMode(QPainter.CompositionMode_Plus if blend == "additive"
                                           else QPainter.CompositionMode_SourceOver)
                if path:
                    if path not in self.pixmaps:
                        self.pixmaps[path] = QPixmap.fromImage(self.images[path])
                    pixmap = self.pixmaps[path]
                    w, h = pixmap.width(), pixmap.height()
                    l, t, r, b = uv
                    painter.setOpacity(color[3])
                    painter.drawPixmap(QRectF(points[3], points[1]).normalized(), pixmap,
                                       QRectF(l*w, t*h, (r-l)*w, (b-t)*h))
                    painter.setOpacity(1.)
                    continue
                tint = QColor.fromRgbF(*(min(1., max(0., v)) for v in color))
                if soft == 2.25 or soft >= 4.5:
                    # Approximate the transverse profile or vertical envelope.
                    gradient = QLinearGradient((points[0]+points[1])*.5, (points[3]+points[2])*.5)
                    l, t, r, b = uv
                    if soft == 2.25:
                        end = min(1., 20*min((l+r)*.5, 1.-(l+r)*.5))
                        stops = ((0., 0.), (.36, .24*end), (.5, end), (.64, .24*end), (1., 0.))
                    else:
                        cut = soft % 1.
                        def opacity(v):
                            fade = min(1., max(0., (.65*v+.18-cut)/.12))
                            return .3*min(1., v/.12)*(1-.4*v**4)*fade*fade*(3-2*fade)
                        stops = ((0., opacity(t)), (1., opacity(b)))
                    for offset, gain in stops:
                        stop = QColor(tint)
                        stop.setAlphaF(tint.alphaF()*gain)
                        gradient.setColorAt(offset, stop)
                    painter.setBrush(gradient)
                elif soft in (1, 2):
                    center = (points[0]+points[2])*.5
                    delta = points[0]-points[1]
                    length = points[1]-points[2]
                    radius = max(1., math.hypot(delta.x(), delta.y())*.5,
                                 math.hypot(length.x(), length.y())*.5)
                    gradient = QRadialGradient(center, radius)
                    gradient.setColorAt(0, tint)
                    mid = QColor(tint)
                    mid.setAlphaF(tint.alphaF()*(.5 if soft == 2 else .25))
                    gradient.setColorAt(.5, mid)
                    tint.setAlpha(0)
                    gradient.setColorAt(1, tint)
                    painter.setBrush(gradient)
                else:
                    painter.setBrush(tint)
                painter.drawPolygon(QPolygonF(points))




class TsubuNovaImportDialog(QDialog):
    def __init__(self, composer):
        super().__init__(composer)
        self.composer = composer
        self.setWindowTitle("导入 TsubuNova")
        self.resize(790, 520)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索中文、英文、ID 或 motion")
        bar.addWidget(self.search, 1)
        self.kind = QComboBox()
        self.labels = {"all": "全部", "flipbook": "64帧图集 Flipbook", "skill": "技能 Skills",
                       "impact": "命中 Impacts", "recipe": "组合 Recipes", "part": "部件 Parts"}
        for key, label in self.labels.items():
            self.kind.addItem(label, key)
        bar.addWidget(self.kind)
        self.listing = QTreeWidget()
        self.listing.setRootIsDecorated(False)
        self.listing.setHeaderLabels(["名称", "分类", "层数 / 帧数", "Motion"])
        self.listing.setColumnWidth(0, 310)
        self.listing.setColumnWidth(1, 160)
        layout.addWidget(self.listing)
        self.attach = QCheckBox("导入项目配方时自动附带匹配 Flipbook（若选项目）")
        self.attach.setChecked(True)
        layout.addWidget(self.attach)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.submit = QPushButton("导入并播放")
        layout.addWidget(self.submit)
        self.submit.clicked.connect(self._import)
        self.listing.itemDoubleClicked.connect(lambda *_: self._import())
        self.listing.currentItemChanged.connect(self._selection)
        self.search.textChanged.connect(self._refresh)
        self.kind.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def _selection(self, item):
        self.submit.setEnabled(item is not None)
        self.attach.setEnabled(bool(item and item.data(0, Qt.UserRole)["kind"] != "flipbook"))

    def _refresh(self):
        self.listing.clear()
        self.submit.setEnabled(False)
        root = _nova_root()
        try:
            rows = baker.search_tsubunova_catalog(self.search.text(), kind=self.kind.currentData(),
                                                   limit=4096, tsubunova_root=root)
            for row in rows:
                names = row["names"]
                name = names.get("zh-CN") or names.get("zh") or row["name"]
                book = row["kind"] == "flipbook"
                count = row.get("frames", 64) if book else row.get("layerCount", row.get("layers", "—"))
                if isinstance(count, list):
                    count = len(count)
                item = QTreeWidgetItem([f'{name} · {row["id"]}', self.labels[row["kind"]],
                                        str(count)+(" 帧" if book else " 层"),
                                        ", ".join(map(str, row.get("motions") or [row.get("motion", "")]))])
                item.setData(0, Qt.UserRole, row)
                self.listing.addTopLevelItem(item)
            self.listing.setCurrentItem(self.listing.topLevelItem(0))
            self.status.setText(f"{len(rows)} 项" if rows else f"未找到匹配项，请检查搜索条件及目录 {root}")
        except Exception as exc:
            self.status.setText(f"请检查 {root} 下的 parts 和 flipbooks 目录 · {exc}")

    def _import(self):
        item = self.listing.currentItem()
        if not item:
            return
        row = item.data(0, Qt.UserRole)
        try:
            if row["kind"] == "flipbook":
                self.composer.import_tsubunova_flipbook(row["id"])
            else:
                match = None
                if self.attach.isChecked():
                    sheets = baker.discover_tsubunova_catalog(_nova_root())["flipbooks"]
                    ids = {_slug(row.get(k, "")) for k in ("id", "name", "effectId", "flipbookId")} - {""}
                    match = next((s["id"] for s in sheets if ids.intersection(
                        {_slug(s.get(k, "")) for k in ("id", "name", "effectId", "projectId")})), None)
                self.composer.import_tsubunova_project(row["abs_path"], attach_flipbook_id=match)
            self.accept()
        except Exception as exc:
            self.status.setText(f"导入失败 · {exc}")



class QtVfxComposerWidget(QWidget):
    """MMRFX v3 composer and live War3 spawn panel."""

    vfx_spawned = Signal(dict)
    document_changed = Signal(dict)
    sig_mmrfx_saved = Signal(str, dict)

    document_loaded = Signal()

    def __init__(self, bridge: Any = None, parent: Optional[QWidget] = None, *, asset_dir=None, embedded=False) -> None:
        super().__init__(parent)
        self.embedded = embedded
        self.asset_dir = Path(asset_dir).resolve() if asset_dir else None
        self.bridge = bridge
        self._document = _default_document()
        self._current_layer_index = 0
        self._building_editor = False
        self._parameter_widgets: dict[str, QWidget] = {}
        self._playback_time = 0.0
        self._x64_export_dialog: Optional[QFileDialog] = None
        self._playback_timer = QTimer(self)
        self._playback_timer.setInterval(33)
        self._playback_timer.timeout.connect(self._tick_playback)
        self.current_path = None
        self._last_synced_digest = None
        self.set_unit_context()
        self._watcher = QFileSystemWatcher(self)
        self._watch_timer = QTimer(self, singleShot=True, interval=250)
        self._watch_timer.timeout.connect(self._external_change)
        self._watcher.directoryChanged.connect(self._schedule_check)
        self._watcher.fileChanged.connect(self._schedule_check)
        self._watch_closed = False
        self._watch_retries = 0
        self._build_ui()
        self._sync_ui_from_document()
        self._refresh_project_effects()
        self._sync_watch()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        self.setObjectName("vfxComposer")
        self.setAttribute(Qt.WA_StyledBackground, True)
        root.setContentsMargins(5, 5, 5, 5)
        root.setSpacing(4)
        header = _panel_row(root)
        self.template_combo = QComboBox()
        self.template_combo.addItem("当前特效 · 空白 / 自定义", "")
        for path in self._template_paths():
            self.template_combo.addItem(path.stem, str(path))
        self.load_button = QPushButton("重载模板")
        self.nova_button = QPushButton("✨ 导入 TsubuNova")
        self.import_button = QPushButton("导入 .efk")
        self.workshop_button = QPushButton("🌐 TsubuNova 工坊")
        self.nova_button.clicked.connect(self._import_nova_dialog)
        self.workshop_button.clicked.connect(self._open_workshop)
        for name in DIABLO4_TEMPLATE_NAMES:
            self.template_combo.addItem(f"暗黑4 / {name}", f"dark4:{name}")
        self._project_start = self.template_combo.count()
        self.template_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.template_combo.setMinimumContentsLength(9)
        header.addWidget(self.template_combo, 1)
        self.auto_hot_reload = QCheckBox("保存即热推实机")
        self.auto_hot_reload.setChecked(True)
        for widget in (self.load_button, self.nova_button, self.import_button, self.workshop_button, self.auto_hot_reload):
            header.addWidget(widget)
        if not self.embedded:
            self.save_button = QPushButton("保存 .mmrfx")
            self.safe_export_button = QPushButton("安全导出 v3")
            self.save_button.clicked.connect(self._save_dialog)
            self.safe_export_button.clicked.connect(self._safe_export_dialog)

        self.auto_watch_cb = QCheckBox("自动热重载")
        self.auto_watch_cb.setToolTip("监听项目 assets/vfx 目录与当前文件，AI 写回后自动重载")
        self.auto_watch_cb.setChecked(True)
        self.auto_watch_cb.toggled.connect(self._toggle_watch)
        self.copy_ai_prompt_btn = QPushButton("🤖 AI 上下文")
        self.copy_ai_prompt_btn.setToolTip("复制 AI 上下文，包含项目、特效、单位动作和实机连接信息")
        self.copy_ai_prompt_btn.clicked.connect(self._copy_ai_context)
        header.addWidget(self.auto_watch_cb)
        header.addWidget(self.copy_ai_prompt_btn)

        self.track_tabs = QTabWidget()
        self.track_lists: dict[str, QListWidget] = {}
        for track in TRACK_TYPES:
            page = QWidget()
            page_layout = QVBoxLayout(page)
            listing = QListWidget()
            listing.currentRowChanged.connect(lambda row, track_name=track: self._select_track(track_name, row))
            self.track_lists[track] = listing
            page_layout.addWidget(listing)
            controls = QHBoxLayout()
            add = QPushButton("+ 新增")
            remove = QPushButton("删除选中")
            add.clicked.connect(lambda checked=False, track_name=track: self.add_track(track_name))
            remove.clicked.connect(lambda checked=False, track_name=track: self.remove_track(track_name))
            controls.addWidget(add)
            controls.addWidget(remove)
            page_layout.addLayout(controls)
            self.track_tabs.addTab(page, _TRACK_LABELS[track])
        self.track_tabs.currentChanged.connect(self._tab_selected)
        workspace = QHBoxLayout()
        root.addLayout(workspace, 1)
        stage = QVBoxLayout()
        workspace.addLayout(stage, 3)
        mode = _panel_row(stage)
        self.mode_bar = QTabBar()
        self.mode_bar.addTab("1A 3D OpenGL 预览")
        self.mode_bar.addTab("1B DX11 实机帧")
        mode.addWidget(self.mode_bar)
        self.reload_button = QPushButton("🔥 实机热刷新并试放")
        self.reload_button.clicked.connect(lambda: self.hot_reload())
        self.frame_button = QPushButton("刷新 DX11 帧")
        self.frame_button.clicked.connect(self._show_live_frame)
        mode.addWidget(self.reload_button)
        mode.addWidget(self.frame_button)
        self.preview_stack = QStackedWidget()
        self.preview_canvas = VfxPreviewCanvas(asset_dir=self.asset_dir)
        self.preview_stack.addWidget(self.preview_canvas)
        self.live_status = QLabel("3D 预览就绪（左键旋转 · 滚轮缩放）· Live 15679 待连接")
        self.dx11 = Dx11LivePreviewHost(lambda: self.bridge, on_status=self.live_status.setText)
        self.dx11.set_frame_size(640, 420)
        self.dx11.auto.setChecked(True)
        self.dx_frame = self.dx11.canvas
        self.dx_frame.setObjectName("dxFrame")
        self.dx_frame.setAttribute(Qt.WA_StyledBackground, True)
        self.preview_stack.addWidget(self.dx11)
        stage.addWidget(self.preview_stack, 4)
        self.live_status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        stage.addWidget(self.live_status)
        self.mode_bar.currentChanged.connect(self._preview_mode)

        timeline_controls = _panel_row(stage)
        self.play_button = QPushButton("▶ 播放")
        self.speed_combo = QComboBox()
        self.speed_combo.addItems(["0.25x", "0.5x", "1x", "2x", "4x"])
        self.speed_combo.setCurrentText("1x")
        self.time_slider = QSlider(Qt.Orientation.Horizontal)
        self.time_slider.setRange(0, 1000)
        self.time_label = QLabel("0.00 / 1.00 s")
        self.time_label.setObjectName("timeReadout")
        self.time_label.setMinimumWidth(108)
        self.time_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.time_label.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        timeline_controls.addWidget(QLabel("时间轴"))
        timeline_controls.addWidget(self.play_button)
        timeline_controls.addWidget(self.speed_combo)
        timeline_controls.addWidget(self.time_slider, 1)
        timeline_controls.addWidget(self.time_label)
        self.timeline_canvas = VfxTimelineCanvas()
        stage.addWidget(self.timeline_canvas, 1)
        inspector = QVBoxLayout()
        workspace.addLayout(inspector, 2)
        self.track_tabs.setMaximumHeight(160)
        inspector.addWidget(self.track_tabs)

        self.parameter_form = QFormLayout()
        self.parameter_panel = QWidget()
        self.parameter_panel.setLayout(self.parameter_form)
        self.parameter_panel.setAttribute(Qt.WA_StyledBackground, True)
        self.parameter_form.setContentsMargins(8, 8, 8, 16)
        self.parameter_form.setVerticalSpacing(6)
        self.parameter_form.setHorizontalSpacing(12)
        self.parameter_form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(self.parameter_panel)
        self.parameter_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        inspector.addWidget(scroll, 1)

        curve_row = _panel_row(stage)
        curve_row.addWidget(QLabel("曲线"))
        self.curve_combo = QComboBox()
        self.curve_combo.addItems(["大小随生命", "透明度随生命"])
        self.curve_combo.currentTextChanged.connect(lambda text: self.curve_canvas.set_active_curve(text))
        curve_row.addWidget(self.curve_combo)
        self.curve_canvas = VfxCurveCanvas()
        curve_row.addWidget(self.curve_canvas, 1)

        footer = _panel_row(root)
        self.validation_badge = QLabel()
        self.hdr_safety_badge = QLabel()
        self.linear_hdr_safety_badge = self.hdr_safety_badge
        self.linear_hdr_safety_indicator = self.hdr_safety_badge
        self.safety_clamp_button = QPushButton("钳制 HDR 安全值")
        self.memory_badge = QLabel()
        for badge in (self.validation_badge, self.hdr_safety_badge, self.memory_badge):
            badge.setProperty("badge", True)
            badge.setTextFormat(Qt.PlainText)
            badge.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Preferred)
        self.validation_badge.setWordWrap(True)
        footer.addWidget(self.validation_badge)
        footer.addWidget(self.hdr_safety_badge)
        footer.addWidget(self.safety_clamp_button)
        footer.addWidget(self.memory_badge)
        footer.addStretch(1)
        if not self.embedded:
            footer.addWidget(self.save_button)
            footer.addWidget(self.safe_export_button)

        self.load_button.clicked.connect(self._load_selected_template)
        self.template_combo.activated.connect(self._load_selected_template)
        self.load_button.setEnabled(False)
        self.template_combo.currentIndexChanged.connect(lambda i: self.load_button.setEnabled(i > 0))
        self.import_button.clicked.connect(self._import_dialog)
        self.curve_canvas.size_curve_changed.connect(self.set_size_curve)
        self.curve_canvas.alpha_curve_changed.connect(self._set_alpha_curve)
        self.safety_clamp_button.clicked.connect(self.clamp_linear_hdr_safety)
        self.play_button.clicked.connect(self.toggle_playback)
        self.time_slider.valueChanged.connect(self._slider_time_changed)
        self.timeline_canvas.time_changed.connect(self.set_playback_time)
        self.timeline_canvas.keyframe_changed.connect(self._apply_timeline_keyframe)
        self.timeline_canvas._scrubbing.connect(self._update_idle_preview)
        self.time_slider.sliderPressed.connect(lambda: self._update_idle_preview(True))
        self.time_slider.sliderReleased.connect(self._update_idle_preview)

    def _update_idle_preview(self, scrubbing: bool = False) -> None:
        self.preview_canvas._show_initial_burst = not (scrubbing or self._playback_timer.isActive())
        self.preview_canvas._redraw()

    def _duration(self) -> float:
        return _finite(self._document.get("duration", 1.0), 1.0, 0.001, 86_400.0)

    def set_playback_time(self, time: float) -> None:
        duration = self._duration()
        self._playback_time = max(0.0, min(duration, _finite(time, 0.0, 0.0, duration)))
        self.timeline_canvas.set_time(self._playback_time)
        self.preview_canvas.set_time(self._playback_time)
        self.time_slider.blockSignals(True)
        try:
            self.time_slider.setValue(int(round(self._playback_time / duration * 1000.0)))
        finally:
            self.time_slider.blockSignals(False)
        self.time_label.setText(f"{self._playback_time:.2f} / {duration:.2f} s")

    def _slider_time_changed(self, value: int) -> None:
        self.set_playback_time(self._duration() * max(0, min(1000, int(value))) / 1000.0)

    def toggle_playback(self) -> None:
        if self._playback_timer.isActive():
            self.pause()
        else:
            self.play()

    def play(self) -> None:
        if not self._playback_timer.isActive():
            if self._playback_time >= self._duration():
                self.set_playback_time(0.)
            self._playback_timer.start()
            self._update_idle_preview()
            self.play_button.setText("Ⅱ 暂停")

    def pause(self) -> None:
        self._playback_timer.stop()
        self._update_idle_preview()
        self.play_button.setText("▶ 播放")

    def set_playback_speed(self, speed: float) -> None:
        value = _finite(speed, 1.0, 0.25, 4.0)
        self.speed_combo.setCurrentText(f"{value:g}x")

    @property
    def playback_time(self) -> float:
        return self._playback_time

    def _tick_playback(self) -> None:
        speed_text = str(self.speed_combo.currentText()).rstrip("x")
        speed = _finite(speed_text, 1.0, 0.01, 16.0)
        next_time = self._playback_time + 0.033 * speed
        if next_time >= self._duration():
            if bool(self._document.get("loop", False)):
                next_time = 0.0
            else:
                next_time = self._duration()
                self.pause()
        self.set_playback_time(next_time)

    def _apply_timeline_keyframe(self, change: Mapping[str, Any]) -> None:
        timeline = self._document.get("timeline")
        if not isinstance(timeline, dict) or not isinstance(timeline.get("tracks"), list):
            return
        track_index = _clamp_int(change.get("track_index", -1), -1, -1, len(timeline["tracks"]) - 1)
        if track_index < 0 or track_index >= len(timeline["tracks"]):
            return
        track = timeline["tracks"][track_index]
        if not isinstance(track, dict):
            return
        curve = str(change.get("curve", ""))
        points = track.get(curve)
        if not isinstance(points, list):
            return
        key_index = _clamp_int(change.get("index", -1), -1, -1, len(points) - 1)
        if key_index < 0 or key_index >= len(points) or not isinstance(points[key_index], dict):
            return
        points[key_index]["time"] = _finite(change.get("time", 0.0), 0.0, 0.0, self._duration())
        self._emit_changed()

    def set_asset_dir(self, path):
        self.asset_dir = Path(path).resolve() if path else None
        self.preview_canvas.set_asset_dir(self.asset_dir)
        self._refresh_project_effects()
        self._sync_watch()

    def _refresh_project_effects(self):
        combo = self.template_combo
        selected = combo.currentData()
        try:
            paths = sorted((p for p in (self.asset_dir / "vfx").glob("*.mmrfx") if p.is_file()),
                           key=lambda p: p.name.casefold()) if self.asset_dir else []
        except OSError:
            return
        with QSignalBlocker(combo):
            while combo.count() > self._project_start:
                combo.removeItem(combo.count() - 1)
            for path in paths:
                combo.addItem(f"项目特效 / {path.stem}", str(path))
            combo.setCurrentIndex(max(0, combo.findData(selected)))
        self.load_button.setEnabled(combo.currentIndex() > 0)

    def _sync_watch(self):
        wanted = set()
        if not self._watch_closed and self.auto_watch_cb.isChecked():
            if self.asset_dir:
                folder = self.asset_dir / "vfx"
                for candidate in (folder, self.asset_dir, self.asset_dir.parent):
                    if candidate.is_dir():
                        wanted.add(candidate)
                        break
            if self.current_path:
                if self.current_path.parent.is_dir():
                    wanted.add(self.current_path.parent)
                if self.current_path.is_file():
                    wanted.add(self.current_path)
        active = {Path(s): s for s in self._watcher.files() + self._watcher.directories()}
        for path in active.keys() - wanted:
            self._watcher.removePath(active[path])
        for path in wanted - active.keys():
            self._watcher.addPath(str(path))

    def _toggle_watch(self, enabled):
        self._watch_timer.stop()
        self._sync_watch()
        if enabled:
            self._schedule_check()

    def _schedule_check(self, *_):
        if not self._watch_closed and self.auto_watch_cb.isChecked():
            self._watch_retries = 2
            self._watch_timer.start()

    def _external_change(self):
        if self._watch_closed or not self.auto_watch_cb.isChecked():
            return
        self._refresh_project_effects()
        self._sync_watch()
        path = self.current_path
        if not path:
            return
        try:
            with path.open("rb") as stream:
                raw = stream.read(MAX_MMRFX_BYTES + 1)
            if len(raw) > MAX_MMRFX_BYTES or sha256(raw).digest() == self._last_synced_digest:
                return
            loaded = self.load_mmrfx_file(path)
        except (OSError, ValueError):
            loaded = False
        if not loaded:
            if self._watch_retries:
                self._watch_retries -= 1
                self._watch_timer.start()
            return
        if self.auto_hot_reload.isChecked() and self._connected():
            self.hot_reload()
        self.live_status.setText(f"✨ 外部已更新，自动重载 · {path.name}")

    def set_unit_context(self, unit_code: str = "", unit_name: str = "", sequence: str = "",
                         time_ms: float = 0.0):
        self._unit_context = (unit_code, unit_name, sequence, time_ms)

    def build_ai_context_prompt(self) -> str:
        code, name, sequence, ms = self._unit_context
        doc = self._document
        counts = Counter(layer["type"] for layer in doc["layers"])
        summary = "、".join(f"{key} × {n}" for key, n in sorted(counts.items()))
        hdr = self.validate_linear_hdr_safety()
        tag = doc.get("tag")
        if not tag:
            try:
                tag = self._runtime(doc).get("tag")
            except (TypeError, ValueError, KeyError):
                tag = None
        lines = [
            "【War3Py Studio · .mmrfx v3 特效迭代】",
            f"地图项目目录：{self.asset_dir.parent if self.asset_dir else '未选择'}",
            f"assets/vfx：{self.asset_dir / 'vfx' if self.asset_dir else '未选择'}",
        ]
        if code or name or sequence:
            lines.append(f"单位：{code} {name} · 动作：{sequence} · 时间：{ms} ms")
        lines.extend([
            f"当前 .mmrfx：{self.current_path or '未保存'}",
            f"tag={tag or '未设置'} · name={doc.get('name')} · duration={self._duration()} s",
            f"图层总数：{len(doc['layers'])} · {summary}",
            f"HDR 峰值：{hdr.get('thermal_peak', '未知')} · {'安全' if hdr.get('safe') else '超限'}"
            f" · 体检：{'Valid' if self.validate_current()['valid'] else 'Invalid'}",
            f"15679 魔兽实机：{'已连接' if self._connected() else '未连接'}",
            "请使用 mmrfx + tsubunova MCP 工具链，以 mmrfx_author 修改特效，"
            "用 mmrfx_render_sheet 预览、mmrfx_verify_runtime 校验，"
            "再用 mmrfx_install_project 写回上述项目 assets/vfx，保留原文件名和绑定。",
            "工坊将自动热重载。" if self.auto_watch_cb.isChecked() else "目录自动热重载已关闭，请提醒我手动刷新。",
            "实机连接后可用 mmrfx_live_push 推送、mmrfx_capture_dx11 截图复核。",
            "【我的修改需求】：...",
        ])
        return "\n".join(lines)

    def _copy_ai_context(self):
        QApplication.clipboard().setText(self.build_ai_context_prompt())
        self.live_status.setText("📋 已复制 AI 上下文（粘贴给 AI 即可迭代，写回后工坊将自动刷新）")

    def import_tsubunova_flipbook(self, sheet_id_or_png, out_asset_dir=None, **kwargs):
        return self._bake(baker.bake_tsubunova_flipbook_to_mmrfx, sheet_id_or_png, out_asset_dir, kwargs)

    def import_tsubunova_project(self, project_or_path, out_asset_dir=None, **kwargs):
        return self._bake(baker.bake_tsubunova_project_to_mmrfx, project_or_path, out_asset_dir, kwargs)

    def _import_nova_dialog(self):
        dialog = TsubuNovaImportDialog(self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _bake(self, bake, source, output, options):
        output = Path(output or self.asset_dir or _output_assets())
        options.setdefault("tsubunova_root", _nova_root())
        result = bake(source, out_asset_dir=output, **options)
        previous = self.asset_dir
        self.set_asset_dir(output)
        if not self.load_document(result["doc"]):
            self.set_asset_dir(previous)
            raise ValueError("无法加载烘焙文档")
        self.mode_bar.setCurrentIndex(0)
        self.set_playback_time(self._highlight())
        self.play()
        return result

    def _highlight(self):
        # Estimate the first bright frame from a small premultiplied thumbnail.
        for layer in self._document["layers"]:
            book = layer.get("flipbook")
            if not isinstance(book, Mapping):
                continue
            path = self.preview_canvas.resolve_texture(layer.get("texture"))
            if not path:
                continue
            cols = _clamp_int(book.get("cols"), 1, 1, 64)
            rows = _clamp_int(book.get("rows"), 1, 1, 64)
            frames = _clamp_int(book.get("frames"), cols*rows, 1, cols*rows)
            fps = _finite(book.get("fps"), frames/self._duration(), .01)
            delay = _finite(layer.get("delay"), 0, 0)
            small = self.preview_canvas.images[path].scaled(cols*4, rows*4, Qt.IgnoreAspectRatio,
                                                            Qt.SmoothTransformation)
            scores = []
            for i in range(min(frames, max(1, int((self._duration()-delay)*fps)))):
                y, x = divmod(i, cols)
                pixels = (small.pixelColor(x*4+j%4, y*4+j//4) for j in range(16))
                scores.append(sum(c.value()*c.alpha() for c in pixels))
            threshold = max(scores)*.7
            first = next(i for i, score in enumerate(scores) if score >= threshold)
            return min(self._duration()*.99, delay+(first+.5)/fps)
        return min(self._duration()*.3, .28)

    def _open_workshop(self):
        root = _nova_root()
        url = QUrl("http://127.0.0.1:4317/")

        def listening():
            try:
                with socket.create_connection(("127.0.0.1", 4317), timeout=.05):
                    return True
            except OSError:
                return False

        def offline():
            for folder in ("parts", "flipbooks", "app", ""):
                base = root / folder
                for page in (base/"index.zh-CN.html", *base.glob("TsubuNova-*/index.zh-CN.html")):
                    if page.is_file():
                        QDesktopServices.openUrl(QUrl.fromLocalFile(str(page)))
                        return
            self.live_status.setText(f"未能启动 Node 或找到离线目录 · {root}")

        if listening():
            QDesktopServices.openUrl(url)
            return
        node = shutil.which("node")
        server = next((root/"app").glob("TsubuNova-*-Node/server.mjs"), None)
        if not node or not server:
            offline()
            return
        try:
            self._nova_process = subprocess.Popen([node, "server.mjs"], cwd=server.parent,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            offline()
            return
        self.workshop_button.setEnabled(False)

        def check(remaining=40):
            if listening():
                QDesktopServices.openUrl(url)
            elif remaining and self._nova_process.poll() is None:
                QTimer.singleShot(125, self, lambda: check(remaining-1))
                return
            else:
                offline()
            self.workshop_button.setEnabled(True)

        check()

    def _template_paths(self) -> list[Path]:
        root = Path(__file__).resolve().parents[2]
        directory = root / "tools" / "templates" / "project_base" / "assets" / "vfx"
        if not directory.is_dir():
            directory = Path.cwd() / "tools" / "templates" / "project_base" / "assets" / "vfx"
        return sorted(directory.glob("*_v2.mmrfx")) if directory.is_dir() else []

    def _builtin_recipes(self) -> Mapping[str, Any] | Sequence[Any]:
        try:
            from ..core import mmrfx_composer  # type: ignore
            return getattr(mmrfx_composer, "BUILTIN_ULTIMATE_V2_RECIPES", {})
        except Exception:
            return {}

    def _dark4_template(self, name: str) -> Optional[dict[str, Any]]:
        try:
            from ..core.vfx_ultimate_pack import DARK4_VFX_TEMPLATES
            template = DARK4_VFX_TEMPLATES.get(str(name))
            return copy.deepcopy(template) if isinstance(template, Mapping) else None
        except Exception:
            return None

    def load_builtin_template(self, name: Optional[str] = None) -> bool:
        if name in DIABLO4_TEMPLATE_NAMES:
            recipe = self._dark4_template(name)
            if not recipe or not self.load_document(recipe):
                return False
            self.template_combo.setCurrentIndex(self.template_combo.findData(f"dark4:{name}"))
            return True
        recipes = self._builtin_recipes()
        recipe: Any = None
        if isinstance(recipes, Mapping):
            if name and name in recipes:
                recipe = recipes[name]
            elif recipes:
                recipe = next(iter(recipes.values()))
        elif isinstance(recipes, Sequence) and recipes:
            recipe = recipes[0]
        if callable(recipe):
            try:
                recipe = recipe()
            except Exception:
                return False
        return self.load_document(recipe) if isinstance(recipe, Mapping) else False

    def apply_dark4_preset(self, name: Optional[str] = None) -> bool:
        """Apply a Diablo IV preset through the optional W19-compatible provider."""
        data = self.template_combo.currentData() or ""
        selected = name or (data[6:] if data.startswith("dark4:") else DIABLO4_TEMPLATE_NAMES[0])
        return self.load_builtin_template(selected)

    def load_template(self, source: Any = None) -> bool:
        if isinstance(source, Mapping):
            return self.load_document(dict(source))
        if source is None:
            source = self.template_combo.currentData()
        if not source:
            return self.load_builtin_template()
        if isinstance(source, str) and source.startswith("dark4:"):
            return self.load_builtin_template(source.split(":", 1)[1])
        if not self.load_mmrfx_file(source):
            return False
        self.template_combo.setCurrentIndex(max(0, self.template_combo.findData(str(source))))
        return True

    def _load_selected_template(self) -> None:
        if self.template_combo.currentData() and not self.load_template():
            self.template_combo.setCurrentIndex(0)
            self.live_status.setText("模板加载失败")

    def _normalize_document(self, document: Mapping[str, Any]) -> dict[str, Any]:
        result = normalize(document)
        result["schema_version"] = 2
        result["name"] = str(result.get("name") or "untitled_vfx")[:128]
        result["duration"] = _finite(result.get("duration", 1.0), 1.0, 0.001, 86_400.0)
        result["loop"] = bool(result.get("loop", False))
        result["textures"] = copy.deepcopy(result.get("textures", [])) if isinstance(result.get("textures", []), list) else []
        layers = result.get("layers", [])
        result["layers"] = []
        if isinstance(layers, list):
            for layer in layers:
                if isinstance(layer, Mapping):
                    normalized = dict(layer)
                    normalized["type"] = str(normalized.get("type", "emitter")).lower()
                    if normalized["type"] == "distortions":
                        normalized["type"] = "distortion"
                    if normalized.pop("distortion_only", False):
                        normalized["type"] = "distortion"
                    if normalized["type"] not in (*LAYER_TO_TRACK, "chain", "chain_lightning"):
                        raise ValueError("Unsupported layer")
                    if "colors" not in normalized and not result.get("color_stops"):
                        normalized["colors"] = layer_color_stops(normalized)
                    if result["version"] == 3:
                        result["layers"].append(normalized)
                        continue
                    if "polar" in normalized:
                        normalized["polar_uv"] = normalized["polar"]
                    normalized.setdefault("dissolve_width", normalized.get("dissolve_edge_width", 0.))
                    normalized.setdefault("dissolve_color", normalized.get("dissolve_edge_color", "#FFFFFFFF"))
                    normalized.setdefault("heat_distortion", normalized.get("distortion_strength", 0.))
                    base = _default_layer(normalized["type"])
                    base.update(normalized)
                    for key in ("burst", "rate", "hdr_intensity", "soft_range", "noise_turbulence", "distortion_strength", "width", "width_tail", "delay", "duration"):
                        if key in base:
                            upper = 12.0 if key == "hdr_intensity" else 1_000_000.0
                            base[key] = _finite(base[key], 0.0, 0.0, upper)
                    if "flipbook" in base and isinstance(base["flipbook"], Mapping):
                        for field in ("rows", "cols"):
                            base["flipbook"][field] = _clamp_int(base["flipbook"].get(field), 1, 1, 64)
                    result["layers"].append(base)
        result["size_curve"] = _curve_points(result.get("size_curve"), DEFAULT_SIZE_CURVE)
        result["alpha_curve"] = _curve_points(result.get("alpha_curve"), DEFAULT_ALPHA_CURVE)
        result["color_stops"] = _colors(result.get("color_stops"))
        try:
            from ..core import mmrfx_composer
            timeline_model = getattr(mmrfx_composer, "MMRFXTimeline", None)
            if timeline_model is not None and hasattr(timeline_model, "from_document"):
                result["timeline"] = timeline_model.from_document(result).to_mapping()
        except (ImportError, AttributeError, TypeError, ValueError):
            timeline = result.get("timeline")
            if not isinstance(timeline, dict):
                timeline = {"duration": result["duration"], "tracks": []}
            timeline["duration"] = result["duration"]
            if not isinstance(timeline.get("tracks"), list):
                timeline["tracks"] = []
            result["timeline"] = timeline
        return result

    def load_document(self, doc: dict, *, source=None, digest=None) -> bool:
        if not isinstance(doc, Mapping):
            return False
        try:
            candidate = self._normalize_document(doc)
        except (TypeError, ValueError, RecursionError, OverflowError):
            return False
        if not candidate["layers"]:
            return False
        self.current_path = source
        self._last_synced_digest = digest
        self._sync_watch()
        self.template_combo.setCurrentIndex(max(0, self.template_combo.findData(str(source))))
        self.preview_canvas.file_dir = source.parent if source else None
        self.preview_canvas.set_asset_dir(self.asset_dir)
        self._playback_time = 0.
        self._document = candidate
        self.document_loaded.emit()
        self._current_layer_index = 0
        self._sync_ui_from_document()
        self._emit_changed()
        return True

    def export_document(self) -> dict:
        return copy.deepcopy(self._document)

    def _sync_ui_from_document(self) -> None:
        for track, listing in self.track_lists.items():
            listing.blockSignals(True)
            try:
                listing.clear()
                layer_type = _TRACK_LABELS[track]
                for index, layer in enumerate(self._document.get("layers", [])):
                    if _track(layer) == track:
                        item = QListWidgetItem(str(layer.get("name") or f"{layer.get('mesh_shape') or layer_type} {index + 1}"))
                        item.setData(Qt.ItemDataRole.UserRole, index)
                        listing.addItem(item)
            finally:
                listing.blockSignals(False)
        self.curve_canvas.set_size_curve(self._document["size_curve"])
        self.curve_canvas.set_alpha_curve(self._document["alpha_curve"])
        self.curve_canvas.set_color_stops(self._document["color_stops"])
        self.timeline_canvas.set_document(self._document)
        self.preview_canvas.set_document(self._document)
        self.set_playback_time(self._playback_time)
        self._select_first_track()
        self._update_badges()

    def _select_first_track(self) -> None:
        for track, listing in self.track_lists.items():
            for row in range(listing.count()):
                if listing.item(row).data(Qt.UserRole) == self._current_layer_index:
                    self.track_tabs.blockSignals(True)
                    self.track_tabs.setCurrentIndex(TRACK_TYPES.index(track))
                    self.track_tabs.blockSignals(False)
                    listing.setCurrentRow(row)
                    return
        self._rebuild_parameter_editor()

    def _tab_selected(self, index):
        if index >= 0:
            track = TRACK_TYPES[index]
            listing = self.track_lists[track]
            if listing.currentRow() < 0:
                listing.setCurrentRow(0)
            else:
                self._select_track(track, listing.currentRow())

    def _select_track(self, track: str, row: int) -> None:
        if track not in self.track_lists or row < 0:
            return
        item = self.track_lists[track].item(row)
        if item is not None:
            data = item.data(Qt.ItemDataRole.UserRole)
            try:
                index = int(data)
            except (TypeError, ValueError, OverflowError):
                return
            if not 0 <= index < len(self._document.get("layers", [])):
                return
            self._current_layer_index = index
            colors = self._document["layers"][index].get("colors") or self._document["color_stops"]
            self.curve_canvas.set_color_stops(colors)
            self._rebuild_parameter_editor()

    def add_track(self, track_type: str = "Emitters") -> int:
        if len(self._document["layers"]) >= MMRFX_MAX_LAYERS:
            return -1
        track_type = track_type if track_type in TRACK_TO_LAYER else "Emitters"
        layer = _default_layer(TRACK_TO_LAYER[track_type])
        if track_type == "Meshes":
            layer = dict(layer, uv_scroll=[.6, 0.])
        self._document["layers"].append(layer)
        index = len(self._document["layers"]) - 1
        self._current_layer_index = index
        self._sync_ui_from_document()
        self._emit_changed()
        return index

    def remove_track(self, track_type: Optional[str] = None, index: Optional[int] = None) -> bool:
        if track_type is None:
            tab_index = self.track_tabs.currentIndex()
            if not 0 <= tab_index < len(TRACK_TYPES):
                return False
            track_type = TRACK_TYPES[tab_index]
        if track_type not in TRACK_TO_LAYER:
            return False
        listing = self.track_lists.get(track_type)
        if index is None and listing is not None and listing.currentItem() is not None:
            data = listing.currentItem().data(Qt.ItemDataRole.UserRole)
            try:
                index = int(data)
            except (TypeError, ValueError, OverflowError):
                return False
        if index is None or not (0 <= index < len(self._document["layers"])):
            return False
        if _track(self._document["layers"][index]) != track_type:
            return False
        self._document["layers"].pop(index)
        self._current_layer_index = max(0, min(index - 1, len(self._document["layers"]) - 1))
        self._sync_ui_from_document()
        self._emit_changed()
        return True

    def _rebuild_parameter_editor(self) -> None:
        was_building = self._building_editor
        self._building_editor = True
        try:
            self._rebuild_parameter_editor_impl()
        finally:
            self._building_editor = was_building

    def _rebuild_parameter_editor_impl(self) -> None:
        while self.parameter_form.rowCount():
            self.parameter_form.removeRow(0)
        self._parameter_widgets.clear()
        if not (0 <= self._current_layer_index < len(self._document["layers"])):
            return
        layer = self._document["layers"][self._current_layer_index]
        def section(text):
            title = QLabel(text)
            title.setObjectName("SectionTitle")
            self.parameter_form.addRow(title)

        if layer.get("type") == "emitter":
            self._emitter_fields(layer)
        section("基础发射与物理")
        specs = (("burst", 0.0, 1_000_000.0, 1.0), ("rate", 0.0, 1_000_000.0, 1.0), ("hdr_intensity", 0.1, 12.0, 0.1), ("soft_range", 0.0, 1_000_000.0, 1.0), ("noise_turbulence", 0.0, 1_000_000.0, 0.01), ("distortion_strength", 0.0, 1_000_000.0, 0.01))
        for key, low, high, step in specs:
            widget = QDoubleSpinBox()
            widget.setRange(low, high)
            widget.setSingleStep(step)
            widget.setDecimals(4)
            value = layer.get(key, 0.0)
            widget.setValue(_finite(value, low, low, high))
            widget.valueChanged.connect(lambda value, field=key: self._set_layer_value(field, value))
            self.parameter_form.addRow(_PARAMETER_LABELS[key], widget)
            self._parameter_widgets[key] = widget
        for field, label in (("speed", "初速度"), ("lifetime", "寿命")):
            target = "life" if field == "lifetime" else field
            current = layer.get(target, [0.0, 0.0])
            if not isinstance(current, (list, tuple)):
                current = [current, current]
            values = list(current[:2]) + [current[-1] if current else 0.0] * max(0, 2 - len(current))
            for endpoint, suffix in enumerate(("min", "max")):
                widget = QDoubleSpinBox()
                widget.setRange(0.0, 1_000_000.0)
                widget.setSingleStep(0.01 if field == "lifetime" else 1.0)
                widget.setDecimals(4)
                widget.setValue(_finite(values[endpoint], 0.0, 0.0, 1_000_000.0))
                widget.valueChanged.connect(lambda value, f=target, e=endpoint: self._set_range_layer_value(f, e, value))
                self.parameter_form.addRow(f"{label} {'最小' if endpoint == 0 else '最大'}", widget)
                self._parameter_widgets[f"{field}_{suffix}"] = widget
            self._parameter_widgets[field] = self._parameter_widgets[f"{field}_min"]
        blend = QComboBox()
        blend.addItems(["alpha", "additive", "premultiplied", "multiply"])
        blend.setCurrentText(str(layer.get("blend", "additive")))
        blend.currentTextChanged.connect(lambda value: self._set_layer_value("blend", value))
        self.parameter_form.addRow("混合模式", blend)
        self._parameter_widgets["blend"] = blend
        section("贴图与序列帧")
        polar = QCheckBox("极坐标 UV")
        polar.setChecked(bool(layer.get("polar", layer.get("polar_uv", False))))
        polar.toggled.connect(lambda value: self._set_layer_value("polar_uv", value))
        self.parameter_form.addRow(polar)
        self._parameter_widgets["polar_uv"] = polar
        soft_depth = QCheckBox("深度软融合")
        soft_depth.setChecked(bool(layer.get("soft_depth", True)))
        soft_depth.toggled.connect(lambda value: self._set_layer_value("soft_depth", value))
        self.parameter_form.addRow(soft_depth)
        self._parameter_widgets["soft_depth"] = soft_depth
        texture = QLineEdit(str(layer.get("texture") or ""))
        texture.setPlaceholderText("vfx/… .png")
        browse = QPushButton("浏览…")
        line = QHBoxLayout()
        line.addWidget(texture, 1)
        line.addWidget(browse)
        self.parameter_form.addRow("贴图纹理", line)
        self._parameter_widgets["texture"] = texture

        def commit():
            value = texture.text().strip().replace("\\", "/")
            if value:
                path = Path(value)
                if path.is_absolute():
                    path = path.resolve()
                    path = next((path.relative_to(root) for root in self.preview_canvas.roots()
                                 if path.is_relative_to(root)), path)
                value = path.as_posix()
            texture.setText(value)
            self._set_layer_value("texture", value)

        def choose():
            path, _ = QFileDialog.getOpenFileName(self, "贴图纹理", str(self.asset_dir or ""), "PNG (*.png)")
            if path:
                texture.setText(path)
                commit()

        texture.editingFinished.connect(commit)
        browse.clicked.connect(choose)
        for field in ("rows", "cols"):
            widget = QSpinBox()
            widget.setRange(1, 64)
            flipbook = layer.get("flipbook", {})
            if isinstance(flipbook, list) and len(flipbook) >= 2:
                flipbook = dict(cols=flipbook[0], rows=flipbook[1])
            widget.setValue(_clamp_int(flipbook.get(field, 1) if isinstance(flipbook, Mapping) else 1, 1, 1, 64))
            widget.valueChanged.connect(lambda value, name=field: self._set_flipbook(name, value))
            self.parameter_form.addRow("序列帧 行" if field == "rows" else "序列帧 列", widget)
            self._parameter_widgets[f"flipbook_{field}"] = widget
        section("网格、溶解与扭曲")
        for key, label in (("blackbody", "暗黑4黑体热力辐射"), ("lit_smoke", "受光体积暗烟"),
                           ("dissolve", "溶解")):
            check = QCheckBox(label)
            check.setChecked(bool(layer.get(key)))
            check.toggled.connect(lambda value, k=key: self._set_layer_value(k, value))
            self._parameter_widgets[key] = check
            self.parameter_form.addRow(check)
        if layer.get("type") != "emitter":
            shape = QComboBox()
            shape.addItems(MMRFX_MESH_SHAPES)
            shape.setCurrentText(layer.get("mesh_shape", ""))
            shape.currentTextChanged.connect(self._shape_changed)
            self._parameter_widgets["mesh_shape"] = shape
            self.parameter_form.addRow("网格形状", shape)

        def spin(key, value, low, high, callback):
            field = QDoubleSpinBox()
            field.setRange(low, high)
            field.setDecimals(3)
            field.setSingleStep(.01 if high <= 1 else 1.)
            field.setValue(_finite(value, low, low, high))
            field.valueChanged.connect(callback)
            self._parameter_widgets[key] = field
            self.parameter_form.addRow(_PARAMETER_LABELS[key], field)

        for key, high in (("heat_distortion", 1.), ("dissolve_width", .35)):
            spin(key, layer.get(key, 0.), 0., high, lambda value, k=key: self._set_layer_value(k, value))
        scroll = layer.get("uv_scroll", [.6, 0.])
        for axis in range(2):
            spin("UV scroll " + "UV"[axis], _range_value(scroll, axis, 0.), -100., 100.,
                 lambda value, i=axis: self._scroll_value(i, value))
        self.parameter_form.addRow("溶解颜色", self._color_button(
            "dissolve_color", layer.get("dissolve_color", "#FFFFFFFF"),
            lambda color: self._set_layer_value("dissolve_color", color)))
        section("颜色、点光与地面贴花")
        stops = QHBoxLayout()
        for i, color in enumerate(_colors(layer.get("colors") or self._document["color_stops"])):
            stops.addWidget(self._color_button(f"stop_{i}", color, lambda c, n=i: self._stop(n, c), True))
        self.parameter_form.addRow("颜色节点", stops)
        for group, title, defaults in (
            ("dynamic_light", "动态点光源", dict(color="#FFAA55FF", radius=96., intensity=2.)),
            ("ground_decal", "地面贴花", dict(texture="", radius=65., duration=1.))):
            values = self._document.get(group)
            values = values if isinstance(values, dict) else {}
            def change(key, value, g=group, base=defaults):
                current = self._document.get(g)
                self._document[g] = {**base, **(current if isinstance(current, dict) else {}), key: value}
                self._emit_changed()
            enabled = QCheckBox(title)
            enabled.setChecked(bool(values.get("enabled", bool(values))))
            enabled.toggled.connect(lambda v, fn=change: fn("enabled", v))
            self.parameter_form.addRow(enabled)
            self._parameter_widgets[group+".enabled"] = enabled
            for key, default in defaults.items():
                value = values.get(key, default)
                name = group+"."+key
                def apply(v, fn=change, k=key, box=enabled):
                    if not box.isChecked():
                        box.setChecked(True)
                    fn(k, v)
                if key == "color":
                    self.parameter_form.addRow("颜色", self._color_button(name, value, apply))
                elif key == "texture":
                    field = QLineEdit(str(value))
                    field.textEdited.connect(apply)
                    self._parameter_widgets[name] = field
                    self.parameter_form.addRow("纹理", field)
                else:
                    spin(name, value, 0., {"radius": 4096., "intensity": 20., "duration": 60.}[key], apply)

    def _scroll_value(self, axis, value):
        scroll = self._document["layers"][self._current_layer_index].get("uv_scroll", [.6, 0.])
        pair = [_range_value(scroll, i, 0.) for i in range(2)]
        pair[axis] = value
        self._set_layer_value("uv_scroll", pair)

    def _color_button(self, key, value, callback, compact=False):
        button = QPushButton()
        self._parameter_widgets[key] = button

        def paint(color):
            button.setProperty("rgba", _hex(color))
            button.setToolTip(_hex(color))
            button.setText("" if compact else _hex(color))
            button.setMinimumSize(26, 24)
            button.setStyleSheet(f"background:{color.name()};color:{'black' if color.lightness()>140 else 'white'};")

        def choose():
            color = QColorDialog.getColor(_rgba(button.property("rgba")), self, "RGBA", QColorDialog.ShowAlphaChannel)
            if color.isValid():
                paint(color)
                callback(_hex(color))

        paint(_rgba(_color(value, "#FFFFFFFF")))
        button.clicked.connect(choose)
        return button

    def _stop(self, index, color):
        layer = self._document["layers"][self._current_layer_index]
        colors = _colors(layer.get("colors") or self._document["color_stops"])
        colors[index] = color
        self.set_color_stops(colors)

    def _emitter_fields(self, layer):
        def combo(key, label, choices):
            field = QComboBox()
            for title, value in choices:
                field.addItem(title, value)
            field.setCurrentIndex(max(0, field.findData(layer.get(key))))
            field.currentIndexChanged.connect(lambda i: self._set_layer_value(key, field.itemData(i)))
            self._parameter_widgets[key] = field
            self.parameter_form.addRow(label, field)

        combo("render_mode", "渲染模式", (("公告牌", "billboard"), ("速度拉伸", "stretched"),
              ("水平贴地", "horizontal"), ("垂直立面", "vertical"), ("3D 模型粒子", "mesh_3d"),
              ("网格四边形", "mesh_quad")))
        combo("emit_shape", "发射形状", (("点/盒", "box"), ("点", "point"), ("圆环", "ring"), ("球体", "sphere"), ("锥体", "cone")))
        for key, label, limit, default in (("shape_radius", "发射半径", 4096, 0),
                                           ("shape_inner_radius", "内径", 4096, 0),
                                           ("stretch_scale", "拉伸倍率", 16, 1)):
            field = QDoubleSpinBox()
            field.setRange(0, limit)
            field.setValue(layer.get(key, default))
            field.valueChanged.connect(lambda value, k=key: self._set_layer_value(k, value))
            self._parameter_widgets[key] = field
            self.parameter_form.addRow(label, field)
        combo("mesh_shape", "3D 网格形态", [(s or "默认碎石", s) for s in MMRFX_MESH_SHAPES])
        line = QHBoxLayout()
        model = QLineEdit(layer.get("mesh_path", ""))
        browse = QPushButton("浏览…")
        line.addWidget(model, 1)
        line.addWidget(browse)
        self.parameter_form.addRow("自定义模型 (.glb/.mdx)", line)
        self._parameter_widgets["mesh_path"] = model

        def commit():
            value = model.text().replace("\\", "/")
            try:
                if Path(value).is_absolute():
                    path = Path(value).resolve()
                    value = next(path.relative_to(root.resolve()).as_posix() for root in self.preview_canvas.roots()
                                 if path.is_relative_to(root.resolve()))
                validate_emitter({"mesh_path": value})
            except (StopIteration, ValueError, OSError, RuntimeError):
                model.setText(layer.get("mesh_path", ""))
                model.setToolTip("请选择资源目录内的 .glb 或 .mdx 模型")
                return
            model.setText(value)
            model.setToolTip("")
            self._set_layer_value("mesh_path", value)

        def choose():
            path, _ = QFileDialog.getOpenFileName(self, "自定义模型", str(self.asset_dir or ""), "模型 (*.glb *.mdx)")
            if path:
                model.setText(path)
                commit()

        model.editingFinished.connect(commit)
        browse.clicked.connect(choose)
        align = QCheckBox("速度朝向对齐")
        align.setChecked(layer.get("mesh_align_velocity", False))
        align.toggled.connect(lambda value: self._set_layer_value("mesh_align_velocity", value))
        self._parameter_widgets["mesh_align_velocity"] = align
        self.parameter_form.addRow(align)

    def _shape_changed(self, value):
        if self._building_editor:
            return
        layer = self._document["layers"][self._current_layer_index]
        previous = _track(layer)
        layer.update(mesh_shape=value, render_mode="mesh" if value else "billboard")
        layer["type"] = "mesh" if value else "emitter"
        if value:
            layer.pop("mode", None)
        self._emit_changed()
        if _track(layer) != previous:
            QTimer.singleShot(0, self, self._sync_ui_from_document)
        elif value:
            item = self.track_lists["Meshes"].currentItem()
            if item:
                item.setText(f"{value} {self._current_layer_index + 1}")


    def _set_flipbook(self, field: str, value: int) -> None:
        if self._building_editor or not (0 <= self._current_layer_index < len(self._document.get("layers", []))):
            return
        layer = self._document["layers"][self._current_layer_index]
        flipbook = layer.get("flipbook")
        value = _clamp_int(value, 1, 1, 64)
        if isinstance(flipbook, list) and len(flipbook) >= 2:
            flipbook[int(field == "rows")] = value
        else:
            layer["flipbook"] = {**(flipbook if isinstance(flipbook, dict) else {"rows": 1, "cols": 1}), field: value}
        self._emit_changed()

    def _set_layer_value(self, field: str, value: Any) -> None:
        if self._building_editor or not (0 <= self._current_layer_index < len(self._document["layers"])):
            return
        layer = self._document["layers"][self._current_layer_index]
        if field == "lifetime":
            self._set_range_layer_value("life", 0, value)
            return
        elif field in {"speed", "life"} and isinstance(layer.get(field), (list, tuple)):
            self._set_range_layer_value(field, 0, value)
            return
        elif isinstance(value, bool):
            layer[field] = value
            if field == "polar_uv" and "polar" in layer:
                layer["polar"] = value
        elif isinstance(value, (int, float)):
            high = 12.0 if field == "hdr_intensity" else 1_000_000.0
            layer[field] = _finite(value, 0.0, 0.0, high)
        else:
            layer[field] = value
        self._emit_changed()

    def _set_range_layer_value(self, field: str, endpoint: int, value: Any) -> None:
        if self._building_editor or not (0 <= self._current_layer_index < len(self._document["layers"])):
            return
        layer = self._document["layers"][self._current_layer_index]
        current = layer.get(field, [0.0, 0.0])
        if not isinstance(current, (list, tuple)):
            current = [current, current]
        values = [_finite(item, 0.0, 0.0, 1_000_000.0) for item in list(current[:2])]
        while len(values) < 2:
            values.append(values[-1] if values else 0.0)
        values[endpoint] = _finite(value, values[endpoint], 0.0, 1_000_000.0)
        values.sort()
        layer[field] = values
        for suffix, current_value in zip(("min", "max"), values):
            widget = self._parameter_widgets.get(f"{field}_{suffix}") or self._parameter_widgets.get(f"{'lifetime' if field == 'life' else field}_{suffix}")
            if isinstance(widget, QDoubleSpinBox):
                widget.blockSignals(True)
                try:
                    widget.setValue(current_value)
                finally:
                    widget.blockSignals(False)
        self._emit_changed()

    def set_size_curve(self, points: Sequence[Any]) -> None:
        self._document["size_curve"] = _curve_points(points, DEFAULT_SIZE_CURVE)
        self.curve_canvas.set_size_curve(self._document["size_curve"])
        self._emit_changed()

    def _set_alpha_curve(self, points: Sequence[Any]) -> None:
        self._document["alpha_curve"] = _curve_points(points, DEFAULT_ALPHA_CURVE)
        self.curve_canvas.set_alpha_curve(self._document["alpha_curve"])
        self._emit_changed()

    def set_color_stops(self, stops: Sequence[Any]) -> None:
        self._document["color_stops"] = _colors(stops)
        if 0 <= self._current_layer_index < len(self._document["layers"]):
            self._document["layers"][self._current_layer_index]["colors"] = list(self._document["color_stops"])
        self.curve_canvas.set_color_stops(self._document["color_stops"])
        self._emit_changed()

    def validate_current(self) -> dict[str, Any]:
        errors: list[str] = []
        document = self._document
        if document.get("schema_version") != 2:
            errors.append("schema_version must be 2")
        if not str(document.get("name", "")):
            errors.append("name must be non-empty")
        if _finite(document.get("duration"), -1.0) <= 0.0:
            errors.append("duration must be positive")
        raw_layers = document.get("layers")
        if not isinstance(raw_layers, list) or not raw_layers:
            errors.append("layers must be non-empty")
            raw_layers = []
        elif len(raw_layers) > MMRFX_MAX_LAYERS:
            errors.append("Runtime v3 supports at most 32 layers")
        for index, layer in enumerate(raw_layers):
            if not isinstance(layer, Mapping) or layer.get("type") not in LAYER_TO_TRACK:
                errors.append(f"layer {index} has invalid type")
                if not isinstance(layer, Mapping):
                    continue
            for key in ("burst", "rate", "hdr_intensity", "soft_range", "noise_turbulence", "distortion_strength"):
                if key in layer:
                    try:
                        if not math.isfinite(float(layer[key])):
                            errors.append(f"layer {index} {key} is not finite")
                    except (TypeError, ValueError, OverflowError):
                        errors.append(f"layer {index} {key} is not numeric")
        try:
            memory_bytes = len(json.dumps(document, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))
        except (TypeError, ValueError, OverflowError):
            memory_bytes = MAX_MMRFX_BYTES + 1
            errors.append("document contains a non-JSON value")
        safety = self._timeline_safety()
        errors.extend(str(item) for item in safety.get("issues", []))
        return {"valid": not errors and memory_bytes <= MAX_MMRFX_BYTES, "errors": errors + (["document exceeds 4 MiB"] if memory_bytes > MAX_MMRFX_BYTES else []), "memory_bytes": memory_bytes, "memory_budget_bytes": MAX_MMRFX_BYTES, "memory_ok": memory_bytes <= MAX_MMRFX_BYTES, "safety": safety}

    def _timeline_safety(self) -> dict[str, Any]:
        try:
            from ..core import mmrfx_composer
            checker = getattr(mmrfx_composer, "inspect_mmrfx_safety", None)
            if callable(checker):
                result = checker(self._document)
                if isinstance(result, Mapping):
                    return dict(result)
        except Exception:
            pass
        return {"safe": True, "issues": [], "thermal_peak": 0.0, "particle_count": 0.0, "estimated_vram_bytes": 0}

    def _update_badges(self) -> None:
        result = self.validate_current()
        self.validation_badge.setText("✓ 有效 Valid" if result["valid"] else "⚠ " + (result["errors"][0] if result["errors"] else "Invalid"))
        self.memory_badge.setText(f"内存 {result['memory_bytes']:,} / {MAX_MMRFX_BYTES:,} 字节")
        self.validation_badge.setToolTip("\n".join(result["errors"]))
        safety = self.validate_linear_hdr_safety()
        self.hdr_safety_badge.setText("Linear HDR 安全 ≤ 4.5" if bool(safety.get("safe", False)) else "Linear HDR > 4.5")
        details = ["线性 HDR 亮度上限: 4.5"]
        details.extend(str(item) for item in safety.get("issues", []))
        self.hdr_safety_badge.setToolTip("\n".join(details))

    def validate_linear_hdr_safety(self) -> dict[str, Any]:
        try:
            from ..core import mmrfx_composer
            checker = getattr(mmrfx_composer, "inspect_mmrfx_safety", None)
            if callable(checker):
                result = checker(self._document, thermal_limit=4.5)
                if isinstance(result, Mapping):
                    thermal_peak = _finite(result.get("thermal_peak", 0.0), 0.0, 0.0, 1_000_000.0)
                    issues = [str(item) for item in result.get("issues", []) if "thermal" in str(item).lower() or "hdr" in str(item).lower()]
                    safe = thermal_peak <= 4.5 and not issues
                    return {"safe": safe, "valid": safe, "warnings": [], "issues": issues, "thermal_peak": thermal_peak, "limit": 4.5}
        except Exception:
            pass
        try:
            from ..core import vfx_engine
            validator = getattr(vfx_engine, "validate_linear_hdr_vfx", None)
            if callable(validator):
                result = validator(self._document)
                if isinstance(result, Mapping):
                    return dict(result)
        except Exception:
            pass
        safety = self._timeline_safety()
        return {"safe": bool(safety.get("safe", True)), "valid": bool(safety.get("safe", True)), "warnings": [], "issues": list(safety.get("issues", []))}

    def clamp_linear_hdr_safety(self) -> bool:
        try:
            from ..core import mmrfx_composer
            repair = getattr(mmrfx_composer, "repair_mmrfx_safety", None)
            if callable(repair):
                candidate = repair(self._document, thermal_limit=4.5)
                if isinstance(candidate, Mapping):
                    self._document = self._normalize_document(candidate)
                    self._sync_ui_from_document()
                    self._emit_changed()
                    return True
        except Exception:
            pass
        try:
            from ..core import vfx_engine
            clamp = getattr(vfx_engine, "clamp_linear_hdr_safety", None)
            if callable(clamp):
                self._document = self._normalize_document(clamp(self._document))
                self._sync_ui_from_document()
                self._emit_changed()
                return True
        except Exception:
            pass
        return False

    def _emit_changed(self) -> None:
        self.preview_canvas.set_document(self._document)
        self.timeline_canvas.set_document(self._document)
        self._update_badges()
        self.document_changed.emit(self.export_document())

    def set_bridge(self, bridge):
        self.bridge = bridge
        self.dx11.reset()
        if self.mode_bar.currentIndex() == 1:
            self.refresh_dx11_frame()

    def load_mmrfx_file(self, path: str | Path) -> bool:
        try:
            with Path(path).open("rb") as stream:
                raw = stream.read(MAX_MMRFX_BYTES+1)
            if len(raw) > MAX_MMRFX_BYTES:
                return False
            return self.load_document(json.loads(raw.decode("utf-8-sig")), source=Path(path).resolve(),
                                      digest=sha256(raw).digest())
        except (OSError, ValueError, TypeError, RecursionError):
            return False

    def _connected(self):
        return _is_connected(self.bridge)

    def _runtime(self, document):
        doc = copy.deepcopy(document)
        for layer in doc["layers"]:
            if layer["type"] == "distortion":
                layer.update(type="ring", distortion_only=True)
            layer.setdefault("colors", doc["color_stops"])
            flip = layer.get("flipbook")
            if isinstance(flip, dict) and doc.get("version") != 3:
                layer["flipbook"] = [flip["cols"], flip["rows"]]
                if "fps" in flip:
                    layer["flipbook"].append(flip["fps"])
            if layer.get("mode") in ("beam", "ribbon"):
                layer["mode"] = "energy" if layer["mode"] == "beam" else "blade"
        return export_runtime_mmrfx_v3(doc)

    def hot_reload(self, document=None):
        try:
            runtime = document if document is not None else self._runtime(self._document)
            if self._connected() and self.bridge.send_re_mmrfx_reload(runtime["tag"], runtime, replay=True):
                self.live_status.setText("已推送 · " + runtime["tag"])
                if self.mode_bar.currentIndex() == 1:
                    self.refresh_dx11_frame()
                return True
            self.live_status.setText("15679 未连接或推送失败")
        except Exception as exc:
            self.live_status.setText(str(exc)[:80])
        return False

    def _preview_mode(self, index):
        self.preview_stack.setCurrentIndex(index)
        if index == 1:
            self.refresh_dx11_frame()

    def _show_live_frame(self):
        if self.mode_bar.currentIndex() == 1:
            self.refresh_dx11_frame()
        else:
            self.mode_bar.setCurrentIndex(1)

    def _sync_frame(self):
        self._poll_frame()
        if not self.dx11._capture_inflight:
            self.refresh_dx11_frame()

    def refresh_dx11_frame(self):
        self.dx11.request()
        accepted = self.dx11._capture_inflight
        if accepted:
            self._poll_frame()
        return accepted

    def _poll_frame(self):
        self.dx11.poll()


    def showEvent(self, event):
        super().showEvent(event)
        if self._watch_closed:
            self._watch_closed = False
            self._toggle_watch(self.auto_watch_cb.isChecked())
        canvas = self.preview_canvas
        if canvas.opengl_available and canvas.gl_widget is None:
            canvas.gl_widget = Vfx3DPreviewGLWidget(canvas)
            canvas.gl_widget.setGeometry(canvas.contentsRect())
            canvas.set_render_backend("opengl")

    def closeEvent(self, event):
        self._watch_closed = True
        self._toggle_watch(False)
        self.pause()
        gl = self.preview_canvas.gl_widget
        if gl:
            gl.hide()
            gl.cleanup()
            gl.deleteLater()
            self.preview_canvas.gl_widget = None
            self.preview_canvas.render_backend = "qPainter"
        super().closeEvent(event)

    def _write_runtime(self, path, document):
        runtime = self._runtime(document)
        raw = (json.dumps(runtime, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()
        if len(raw) > MAX_MMRFX_BYTES:
            return False
        output = QSaveFile(str(path))
        if not output.open(QIODevice.WriteOnly):
            return False
        if output.write(raw) != len(raw):
            output.cancelWriting()
            return False
        if not output.commit():
            return False
        self.current_path = Path(path).resolve()
        self._last_synced_digest = sha256(raw).digest()
        self._refresh_project_effects()
        self.template_combo.setCurrentIndex(max(0, self.template_combo.findData(str(self.current_path))))
        self._sync_watch()
        self.sig_mmrfx_saved.emit(str(path), copy.deepcopy(runtime))
        if self.auto_hot_reload.isChecked() and self.bridge is not None:
            self.hot_reload(runtime)
        return True

    def save_mmrfx(self, path: str | Path) -> bool:
        try:
            if not self.validate_current()["valid"]:
                return False
            return self._write_runtime(path, self._document)
        except (OSError, TypeError, ValueError, OverflowError):
            return False

    def safe_export_mmrfx(self, path: str | Path) -> bool:
        """Repair known thermal and budget hazards, then write a v3 JSON asset."""
        try:
            from ..core import mmrfx_composer
            repair = getattr(mmrfx_composer, "repair_mmrfx_safety", None)
            candidate = repair(self._document) if callable(repair) else self.export_document()
            if not isinstance(candidate, Mapping):
                return False
            normalized = self._normalize_document(candidate)
            safety = self._timeline_safety_for(normalized)
            if not bool(safety.get("safe", True)):
                return False
            if not self._write_runtime(path, normalized):
                return False
            self._document = normalized
            self._sync_ui_from_document()
            self._emit_changed()
            return True
        except Exception:
            return False

    def _timeline_safety_for(self, document: Mapping[str, Any]) -> dict[str, Any]:
        try:
            from ..core import mmrfx_composer
            checker = getattr(mmrfx_composer, "inspect_mmrfx_safety", None)
            if callable(checker):
                result = checker(document)
                if isinstance(result, Mapping):
                    return dict(result)
        except Exception:
            pass
        return {"safe": True, "issues": []}

    def _save_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "保存 MMRFX v3", "effect_v3.mmrfx", "MMRFX v3 (*.mmrfx);;JSON (*.json)")
        if path:
            self.save_mmrfx(path)

    def _safe_export_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "安全导出 MMRFX v3", "effect_safe_v3.mmrfx", "MMRFX v3 (*.mmrfx);;JSON (*.json)")
        if path:
            self.safe_export_mmrfx(path)

    def export_x64_vfx_event_json(self, path: str | Path | None = None) -> bytes | bool:
        """Build the renderer_x64 event JSON without opening a modal dialog."""
        try:
            from ..core import mmrfx_composer
            exporter = getattr(mmrfx_composer, "export_x64_vfx_event_json", None)
            if not callable(exporter):
                return False
            payload = exporter(self._document, position=(0.0, 0.0, 0.0), direction=(0.0, 0.0, 1.0), repair=True)
            if not isinstance(payload, (bytes, bytearray)):
                payload = str(payload).encode("utf-8")
            payload = bytes(payload)
            if path is None:
                return payload
            with Path(path).open("wb") as handle:
                handle.write(payload)
            return True
        except (OSError, ImportError, TypeError, ValueError, AttributeError):
            return False

    def _export_x64_dialog(self) -> None:
        dialog = QFileDialog(self, "导出 64 位事件 JSON")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter("JSON (*.json)")
        dialog.setDefaultSuffix("json")
        dialog.selectFile("effect_x64_event.json")
        dialog.fileSelected.connect(self.export_x64_vfx_event_json)
        self._x64_export_dialog = dialog
        dialog.open()

    save_x64_vfx_event_json = export_x64_vfx_event_json
    export_x64_event_json = export_x64_vfx_event_json

    def import_efk(self, path: str | Path) -> bool:
        try:
            from ..core import efk_baker
            baker = getattr(efk_baker, "bake_efk_to_mmrfx", None) or getattr(efk_baker, "bake_efk_file", None)
            if baker is None:
                baker = getattr(efk_baker, "bake_efk_bytes_to_mmrfx")
                document = baker(Path(path).read_bytes())
            else:
                document = baker(path)
            return self.load_document(document)
        except (ImportError, OSError, ValueError, TypeError, AttributeError):
            return False

    def _import_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入 Effekseer", "", "Effekseer (*.efk *.efkefc)")
        if path:
            self.import_efk(path)

    def spawn_in_live_war3(self, x: float = 0.0, y: float = 0.0, z: float = 48.0) -> dict[str, Any]:
        payload = {"doc": self.export_document(), "x": _finite(x), "y": _finite(y), "z": _finite(z), "scale": 1.0}
        sender = getattr(self.bridge, "send_command", None)
        if callable(sender):
            connected = getattr(self.bridge, "connected", True)
            try:
                if callable(connected):
                    connected = connected()
                if not bool(connected):
                    sender = None
            except Exception:
                sender = None
        if callable(sender):
            try:
                sender("vfx.spawn_mmrfx_doc", payload)
            except TypeError:
                try:
                    sender({"type": "vfx.spawn_mmrfx_doc", **payload})
                except Exception:
                    pass
            except Exception:
                pass
        self.vfx_spawned.emit(payload)
        return payload


__all__ = ["Vfx3DPreviewGLWidget", "QtVfxComposerWidget", "VfxCurveCanvas", "VfxTimelineCanvas",
           "VfxPreviewCanvas", "MAX_MMRFX_BYTES", "DIABLO4_TEMPLATE_NAMES", "TsubuNovaImportDialog"]
