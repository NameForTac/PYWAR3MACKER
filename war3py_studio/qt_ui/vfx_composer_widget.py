"""PySide6 visual composer for War3PyStudio MMRFX v3 effects.

The widget deliberately keeps the document as ordinary JSON-compatible Python
data.  This makes the editor useful in the live application and straightforward
to exercise in an offscreen Qt test process.
"""

from __future__ import annotations

import copy
import base64
import struct
from array import array
import json
import math
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, QTimer, Slot
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QPolygonF
from PySide6.QtCore import QIODevice, QSaveFile
from PySide6.QtGui import (QGuiApplication, QMatrix4x4, QPixmap, QRadialGradient, QSurfaceFormat,
                           QVector3D, QVector4D)
from PySide6.QtWidgets import QColorDialog, QLineEdit, QScrollArea, QStackedWidget, QTabBar, QSizePolicy
from ..core.mmrfx_composer import (
    MMRFX_MAX_LAYERS, MMRFX_MESH_SHAPES, canonical_mesh_shape,
    export_runtime_mmrfx_v3, layer_color_stops, normalize,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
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
        common.update(render_mode="mesh", mesh_shape="dome_shock")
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
        self.setMinimumHeight(220)
        self.setMouseTracking(True)
        self.active_curve = "size"
        self.size_points = copy.deepcopy(DEFAULT_SIZE_CURVE)
        self.alpha_points = copy.deepcopy(DEFAULT_ALPHA_CURVE)
        self.color_stops = list(DEFAULT_COLORS)
        self._drag_index: Optional[int] = None

    def set_active_curve(self, curve: str) -> None:
        self.active_curve = "alpha" if str(curve).lower().startswith("alpha") else "size"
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
        painter.fillRect(self.rect(), QColor("#111827"))
        rect = self._graph_rect()
        painter.setPen(QPen(QColor("#334155"), 1))
        for step in range(5):
            x = rect.left() + rect.width() * step / 4.0
            y = rect.top() + rect.height() * step / 4.0
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        self._draw_curve(painter, self.size_points, QColor("#38BDF8"), self.active_curve == "size")
        self._draw_curve(painter, self.alpha_points, QColor("#F59E0B"), self.active_curve == "alpha")
        strip = QRectF(18.0, self.height() - 35.0, max(1.0, self.width() - 36.0), 20.0)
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
            painter.fillRect(QRectF(strip.left() + strip.width() * fraction, strip.top(), strip.width() / 63.0 + 1, strip.height()), mixed)
        painter.setPen(QPen(QColor("#CBD5E1"), 1))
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
        painter.setBrush(QBrush(color))
        for point in points:
            pixel = self._to_pixel(point)
            painter.drawEllipse(pixel, 5.0 if active else 4.0, 5.0 if active else 4.0)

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
    keyframe_changed = Signal(dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(190)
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
        return QRectF(90.0, 12.0, max(1.0, self.width() - 104.0), max(1.0, self.height() - 28.0))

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
        painter.fillRect(self.rect(), QColor("#0B0D12"))
        rect = self._plot_rect()
        painter.setPen(QPen(QColor("#242938"), 1))
        for step in range(11):
            x = rect.left() + rect.width() * step / 10.0
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            painter.setPen(QPen(QColor("#6E768B"), 1))
            painter.drawText(QPointF(x + 2.0, rect.bottom() + 12.0), f"{_finite(self.timeline.get('duration', 1.0), 1.0) * step / 10.0:.2f}s")
            painter.setPen(QPen(QColor("#242938"), 1))
        tracks = self.timeline.get("tracks", [])
        for index, track in enumerate(tracks if isinstance(tracks, list) else []):
            if not isinstance(track, Mapping):
                continue
            row = self._track_geometry(index)
            label = str(track.get("name", track.get("track_id", f"Emitter {index + 1}")))
            painter.setPen(QPen(QColor("#AEB7C6"), 1))
            painter.drawText(QPointF(6.0, row.top() + row.height() * 0.7), label[:13])
            start = _finite(track.get("start_time", track.get("start", 0.0)), 0.0, 0.0, 86_400.0)
            end = _finite(track.get("end_time", track.get("end", self.timeline.get("duration", 1.0))), 1.0, start, 86_400.0)
            bar = QRectF(self._time_to_x(start), row.top(), max(4.0, self._time_to_x(end) - self._time_to_x(start)), row.height())
            painter.fillRect(bar, QColor("#343B55"))
            painter.setPen(QPen(QColor("#5B8CFF"), 1))
            painter.drawRect(bar)
            curves = (("size_curve", QColor("#48B7FF")), ("color_curve", QColor("#FF75B5")), ("thermal_curve", QColor("#FF9E42")))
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
        painter.setPen(QPen(QColor("#FF4E5E"), 2))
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


class _Scene:
    """Shared world-space primitives. Transparent surfaces are sorted back to front."""
    def __init__(self, canvas):
        self.doc, self.time = canvas.document, canvas.current_time
        az, el = math.radians(canvas.yaw), math.radians(canvas.pitch)
        direction = QVector3D(math.cos(az)*math.cos(el), math.sin(az)*math.cos(el), math.sin(el))
        self.right = QVector3D(-math.sin(az), math.cos(az), 0)
        self.up = QVector3D.crossProduct(direction, self.right)
        target = QVector3D(0, 0, 22)
        self.view = QMatrix4x4()
        self.view.lookAt(target + direction*canvas.distance, target, self.up)
        self.matrix = QMatrix4x4()
        self.matrix.perspective(43., canvas.width()/max(1, canvas.height()), .5, 5000.)
        self.matrix *= self.view
        self.grid, self.surfaces = [], []
        self.remaining = 800
        for i in range(-12, 13):
            c = (.22, .39, .5, .7) if not i else (.16, .23, .31, .55 if i % 4 == 0 else .3)
            for axis in (0, 1):
                def point(d):
                    return QVector3D(i*20, d, 0) if axis else QVector3D(d, i*20, 0)
                self.grid.append((point(-240), point(240), c))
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
                    self.ring(QVector3D(), 0, radius, color, .24*(1-p))
                    self.ring(QVector3D(), radius*.92, radius, color, .75*(1-p))
            else:
                power = _finite(item.get("intensity"), 1, 0, 20)
                self.glow(QVector3D(0, 0, .2), radius, _tint(item.get("color", "#FFB658FF")),
                          min(.8, power*.15), ground=True)
        for index, layer in enumerate(self.doc.get("layers", [])[:MMRFX_MAX_LAYERS]):
            if isinstance(layer, dict) and layer.get("enabled", True):
                self.layer(layer, index)
        self.surfaces.sort(key=lambda item: item[0])

    def surface(self, vertices, color, alpha, soft=0):
        if alpha <= .001 or color[3] <= 0 or len(self.surfaces) >= 10000:
            return
        center = (vertices[0]+vertices[2])*.5
        self.surfaces.append((self.view.map(center).z(), vertices,
                              (*color[:3], min(1., alpha*color[3])), soft))

    def glow(self, pos, size, color, alpha, ground=False, smoke=False):
        a, b = (QVector3D(size, 0, 0), QVector3D(0, size, 0)) if ground else (self.right*size, self.up*size)
        self.surface((pos-a-b, pos+a-b, pos+a+b, pos-a+b), color, alpha, 2 if smoke else 1)

    def ring(self, center, inner, outer, color, alpha):
        for i in range(64):
            a, b = i*math.tau/64, (i+1)*math.tau/64
            u, v = QVector3D(math.cos(a), math.sin(a), 0), QVector3D(math.cos(b), math.sin(b), 0)
            self.surface((center+u*inner, center+u*outer, center+v*outer, center+v*inner), color, alpha)

    def layer(self, layer, index):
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
                # Modulate the authored gradient as the particle cools.
                heat = _mix((1., 1., .94), (1., .24, .045), min(1., t*1.5))
                c = (*(channel*gain for channel, gain in zip(c, heat)), c[3])
            return (*[1-math.exp(-1.6*hdr*v) for v in c[:3]], c[3])

        color = shade(p)
        shape = layer.get("mesh_shape")
        kind = layer.get("type")
        if shape or kind in ("mesh", "mesh_fx"):
            self.mesh(layer, canonical_mesh_shape(shape), base, p, color)
        elif kind in ("ring", "distortion"):
            r = _range_value(layer.get("outer_r", layer.get("outer_radius")), p, 12+82*p)
            inner = _range_value(layer.get("inner_r", layer.get("inner_radius")), p, r*.93)
            self.ring(base, max(0, inner), r, color, .8)
            self.ring(base, r*.94, r*1.1, color, .25)
        elif kind in ("ribbon", "beam", "chain", "chain_lightning"):
            previous = None
            for i in range(33):
                t = i/32
                if kind == "ribbon":
                    angle = 5*p - 3*t
                    pos = base + QVector3D(65*math.cos(angle), 65*math.sin(angle), 8+40*t)
                    width = (1-t)*_finite(layer.get("width"), 12)
                else:
                    noise = math.sin(i*131+int(age*19))*math.sin(math.pi*t)
                    pos = base + _vec(layer.get("end_offset"), (92, 0, 55))*t + QVector3D(0, noise*11, noise*6)
                    width = _finite(layer.get("width"), 6)*.35
                if previous is not None:
                    start, w = previous
                    for gain, opacity in ((2., .15), (.6, .85)):
                        a, b = self.up*(w*gain), self.up*(width*gain)
                        self.surface((start-a, pos-b, pos+b, start+a), color, opacity)
                previous = pos, width
        else:
            size_curve = _curve_points(layer.get("size_curve"), self.doc.get("size_curve", DEFAULT_SIZE_CURVE))
            alpha_curve = _curve_points(layer.get("alpha_curve"), self.doc.get("alpha_curve", DEFAULT_ALPHA_CURVE))
            curl = _finite(layer.get("curl_strength", layer.get("noise_turbulence")), 0, 0, 100)
            smoke = layer.get("lit_smoke")
            burst = _clamp_int(layer.get("burst"), 8, 0, 300)
            rate = _finite(layer.get("rate"), 12, 0, 500)
            count = min(self.remaining, 300, burst + int(rate*age))
            self.remaining -= count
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
                a = birth*2.4 + index + t*(1+curl*.12)
                speed = _range_value(layer.get("speed"), 1-seed, 60)
                radius = max(.3, _range_value(layer.get("size"), t, 9)*(.25+_sample(size_curve, t)))
                if i < burst:
                    radius *= min(1., .32 + 2*t)
                    dist = (4 + radius*2.5)*math.sqrt(seed) + speed*elapsed*(.65+.35*seed)
                else:
                    dist = 2 + seed*6 + elapsed*speed*.5
                pos = base + _vec(layer.get("dir"), (0, 0, 1))*float(speed*elapsed*(.15+.45*seed if i < burst else 1.))
                pos += QVector3D(dist*math.cos(a), dist*math.sin(a),
                                 2 + curl*.2*math.sin(a*2) + _finite(layer.get("gravity"))*elapsed**2*.5)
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

    def mesh(self, layer, shape, base, p, color):
        uv_scroll = layer.get("uv_scroll", [.6, 0.])
        scroll = _range_value(uv_scroll, 0, .6)*self.time
        vertical = _range_value(uv_scroll, 1, 0.)*self.time
        heat = _finite(layer.get("heat_distortion"), 0, 0, 1)
        edge = _finite(layer.get("dissolve_width", layer.get("dissolve_edge_width")), .1, 0, .35)
        glow = _tint(layer.get("dissolve_color", color))

        def vertex(u, v):
            a = math.tau*u
            if shape == "crescent_arc":
                a = (u-.5)*3.8 + p*3
                r, z = 58+22*v*math.sin(math.pi*u), 18+20*u+5*v
            elif shape == "plane_decal":
                return base + QVector3D((u-.5)*130, (v-.5)*130, .2)
            elif shape == "torus_ring":
                angle = math.tau*v
                r, z = 54+9*math.cos(angle), 10+9*math.sin(angle)
            elif shape == "dome_shock":
                radius = 20+65*p
                r, z = radius*math.cos(v*math.pi/2), radius*math.sin(v*math.pi/2)
            elif shape == "vortex_cone":
                a += v*4+p*6
                r, z = 8+48*v*v, 100*v
            elif shape == "pillar_beam":
                r, z = 23, 95*v
            else:
                raise ValueError("Unsupported mesh shape")
            r += heat*3*math.sin(5*a+v*12+p*17)
            return base + QVector3D(r*math.cos(a), r*math.sin(a), z)

        n = 36
        rows = [[vertex(i/n, j/10) for i in range(n+1)] for j in range(11)]
        for j in range(10):
            for i in range(n):
                uv = i/n*5 + j*.15 - scroll
                wave = .5+.5*math.cos(math.tau*uv + .8*math.sin(math.tau*(j/10-vertical)))
                threshold = (.65*j/10 + .35*wave) - p if layer.get("dissolve") else 1
                if threshold < 0:
                    continue
                a, b = rows[j], rows[j+1]
                self.surface((a[i], a[i+1], b[i+1], b[i]), glow if threshold < edge else color,
                             (.16+.62*wave**3)*(1-p*.55))

try:
    from PySide6.QtOpenGLWidgets import QOpenGLWidget
    from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram, QOpenGLVertexArrayObject
except ImportError:
    QOpenGLWidget = None


class Vfx3DPreviewGLWidget(QOpenGLWidget or QWidget):
    """Stream world-space vertices into a single VAO, with soft billboard fragments."""
    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setProfile(QSurfaceFormat.CoreProfile)
        fmt.setDepthBufferSize(24)
        self.setFormat(fmt)
        self.program = self.buffer = self.vao = None

    def initializeGL(self):
        self.context().aboutToBeDestroyed.connect(self.cleanup, Qt.ConnectionType.UniqueConnection)
        try:
            self.program = QOpenGLShaderProgram(self)
            vs = """#version 330 core
layout(location=0) in vec3 position;
layout(location=1) in vec4 tint;
layout(location=2) in vec3 tex;
uniform mat4 camera;
out vec4 color;
out vec3 uv;
void main(){ gl_Position=camera*vec4(position,1.); color=tint; uv=tex; }"""
            fs = """#version 330 core
in vec4 color;
in vec3 uv;
out vec4 pixel;
void main(){
    pixel=color;
    if(uv.z>.5){
        float r=dot(uv.xy,uv.xy);
        if(r>=1.) discard;
        pixel.a*=pow(1.-r,2.);
        if(uv.z>1.5){
            vec3 normal=vec3(uv.xy,sqrt(1.-r));
            pixel.rgb*=.43+max(dot(normal,normalize(vec3(-.4,.7,.55))),0.);
        }
    }
}"""
            if not (self.program.addShaderFromSourceCode(QOpenGLShader.Vertex, vs)
                    and self.program.addShaderFromSourceCode(QOpenGLShader.Fragment, fs)
                    and self.program.link()):
                raise RuntimeError(self.program.log())
            self.vao = QOpenGLVertexArrayObject(self)
            self.buffer = QOpenGLBuffer()
            self._capacity = 0
            self.buffer.setUsagePattern(QOpenGLBuffer.UsagePattern.DynamicDraw)
            if not self.vao.create() or not self.buffer.create():
                raise RuntimeError("OpenGL buffer unavailable")
        except Exception as exc:
            self.canvas.fallback(str(exc))

    @Slot()
    def cleanup(self):
        if self.context() and self.program:
            self.makeCurrent()
            if self.buffer:
                self.buffer.destroy()
            if self.vao:
                self.vao.destroy()
                self.vao.deleteLater()
            self.program.removeAllShaders()
            self.program.deleteLater()
            self.program = self.buffer = self.vao = None
            self.doneCurrent()

    def paintGL(self):
        if not self.buffer or self.canvas.render_backend != "opengl":
            return
        try:
            self._draw(_Scene(self.canvas))
        except Exception as exc:
            self.canvas.fallback(str(exc))

    def _draw(self, scene):
        gl = self.context().functions()
        gl.glClearColor(.025, .033, .052, 1.)
        gl.glClear(0x4100)
        gl.glEnable(0x0BE2)  # GL_BLEND
        # Preserve the opaque background for Qt's premultiplied framebuffer.
        gl.glBlendFuncSeparate(0x0302, 0x0303, 1, 0x0303)
        data = array("f")
        for start, end, color in scene.grid:
            for v in (start, end):
                data.extend((v.x(), v.y(), v.z(), *color, 0, 0, 0))
        lines = len(data)//10
        uv = ((-1,-1), (1,-1), (1,1), (-1,1))
        for _, vertices, color, soft in scene.surfaces:
            for i in (0, 1, 2, 0, 2, 3):
                v = vertices[i]
                data.extend((v.x(), v.y(), v.z(), *color, *uv[i], soft))
        self.program.bind()
        self.vao.bind()
        self.buffer.bind()
        try:
            size = len(data)*data.itemsize
            if size > self._capacity:
                capacity = max(size, self._capacity*2)
                self.buffer.allocate(capacity)
                self._capacity = capacity
            self.buffer.write(0, data.tobytes(), size)  # QOpenGLBuffer wraps glBufferSubData
            for i, offset, count in ((0, 0, 3), (1, 12, 4), (2, 28, 3)):
                self.program.enableAttributeArray(i)
                self.program.setAttributeBuffer(i, 0x1406, offset, count, 40)
            self.program.setUniformValue("camera", scene.matrix)
            gl.glDrawArrays(1, 0, lines)
            gl.glDrawArrays(4, lines, len(data)//10-lines)
        finally:
            self.buffer.release()
            self.vao.release()
            self.program.release()


def _track(layer):
    if layer.get("mesh_shape"):
        return "Meshes"
    if layer.get("type") in ("chain", "chain_lightning"):
        return "Beams"
    return LAYER_TO_TRACK.get(layer.get("type"), "Emitters")


class VfxPreviewCanvas(QWidget):
    """Realtime preview surface with a safe QPainter fallback for offscreen Qt."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(190)
        self.document: dict[str, Any] = {}
        self.current_time = 0.0
        self.yaw, self.pitch, self.distance = -57., 29., 245.
        self._last = None
        self.opengl_available = QOpenGLWidget is not None and QGuiApplication.platformName() not in (
            "offscreen", "minimal", "vnc")
        self.gl_widget = Vfx3DPreviewGLWidget(self) if self.opengl_available else None
        self.render_backend = "opengl" if self.opengl_available else "qPainter"
        self.setToolTip("拖动旋转 · 滚轮缩放")

    def set_document(self, document: Mapping[str, Any]) -> None:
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
            QTimer.singleShot(0, self.gl_widget, self.gl_widget.hide)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.gl_widget:
            self.gl_widget.setGeometry(self.rect())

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
            painter.fillRect(self.rect(), QColor("#070912"))
            for a, b, c in scene.grid:
                start, end = project(a), project(b)
                if start is not None and end is not None:
                    painter.setPen(QColor.fromRgbF(*c))
                    painter.drawLine(start, end)
            painter.setPen(Qt.NoPen)
            for _, vertices, color, soft in scene.surfaces:
                points = [project(v) for v in vertices]
                if None in points:
                    continue
                tint = QColor.fromRgbF(*color)
                if soft:
                    center = (points[0]+points[2])*.5
                    delta = points[0]-points[1]
                    radius = max(1., math.hypot(delta.x(), delta.y())*.5)
                    gradient = QRadialGradient(center, radius)
                    gradient.setColorAt(0, tint)
                    gradient.setColorAt(.5, tint.darker(145) if soft == 2 else tint)
                    tint.setAlpha(0)
                    gradient.setColorAt(1, tint)
                    painter.setBrush(gradient)
                else:
                    painter.setBrush(tint)
                painter.drawPolygon(QPolygonF(points))




class QtVfxComposerWidget(QWidget):
    """MMRFX v3 composer and live War3 spawn panel."""

    vfx_spawned = Signal(dict)
    document_changed = Signal(dict)
    sig_mmrfx_saved = Signal(str, dict)

    def __init__(self, bridge: Any = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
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
        self._build_ui()
        self._sync_ui_from_document()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        self.setStyleSheet("QWidget { background: #0B0D12; color: #D8DEE9; } QPushButton { background: #202638; border: 1px solid #3A4664; padding: 5px 9px; } QPushButton:hover { background: #2B3652; } QComboBox, QDoubleSpinBox, QSpinBox, QListWidget { background: #121722; color: #E6EDF3; border: 1px solid #30394F; }")
        header = QHBoxLayout()
        header.addWidget(QLabel("MMRFX  /  V3"))
        self.template_combo = QComboBox()
        self.template_combo.addItem("Current document", "")
        for path in self._template_paths():
            self.template_combo.addItem(path.stem, str(path))
        self.load_button = QPushButton("Load template")
        self.load_dark4_button = QPushButton("Load Diablo IV template")
        self.import_button = QPushButton("Import .efk/.efkefc")
        self.save_button = QPushButton("Save .mmrfx JSON")
        self.safe_export_button = QPushButton("Safe export .mmrfx v3")
        self.export_x64_button = QPushButton("导出 64 位事件 JSON")
        self.x64_export_button = self.export_x64_button
        self.apply_dark4_button = QPushButton("Apply Diablo IV preset")
        self.spawn_button = QPushButton("实机触发预览 (Spawn in Live War3)")
        for name in DIABLO4_TEMPLATE_NAMES:
            self.template_combo.addItem(f"Diablo IV / {name}", f"dark4:{name}")
        self.template_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.template_combo.setMinimumContentsLength(12)
        header.addWidget(self.template_combo, 1)
        for widget in (self.load_button, self.load_dark4_button, self.apply_dark4_button, self.import_button):
            header.addWidget(widget)
        root.addLayout(header)
        actions = QHBoxLayout()
        self.auto_hot_reload = QCheckBox("保存即热推实机")
        self.auto_hot_reload.setChecked(True)
        for widget in (self.save_button, self.safe_export_button, self.auto_hot_reload,
                       self.export_x64_button, self.spawn_button):
            actions.addWidget(widget)
        actions.addStretch()
        root.addLayout(actions)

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
            add = QPushButton("Add Mesh" if track == "Meshes" else f"Add {track[:-1]}")
            remove = QPushButton("Remove selected")
            add.clicked.connect(lambda checked=False, track_name=track: self.add_track(track_name))
            remove.clicked.connect(lambda checked=False, track_name=track: self.remove_track(track_name))
            controls.addWidget(add)
            controls.addWidget(remove)
            page_layout.addLayout(controls)
            self.track_tabs.addTab(page, track)
        self.track_tabs.currentChanged.connect(self._tab_selected)
        workspace = QHBoxLayout()
        root.addLayout(workspace, 1)
        stage = QVBoxLayout()
        workspace.addLayout(stage, 3)
        mode = QHBoxLayout()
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
        stage.addLayout(mode)
        self.preview_stack = QStackedWidget()
        self.preview_canvas = VfxPreviewCanvas()
        self.preview_stack.addWidget(self.preview_canvas)
        self.dx_frame = QLabel("等待 DX11 帧", alignment=Qt.AlignCenter)
        self.dx_frame.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.preview_stack.addWidget(self.dx_frame)
        stage.addWidget(self.preview_stack, 4)
        self.live_status = QLabel("拖动旋转 · 滚轮缩放     /     Live 15679")
        self.live_status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        stage.addWidget(self.live_status)
        self._frame_timer = QTimer(self, interval=250)
        self._frame_key = None
        self._frame_timer.timeout.connect(self._sync_frame)
        self.mode_bar.currentChanged.connect(self._preview_mode)

        timeline_controls = QHBoxLayout()
        self.play_button = QPushButton("Play")
        self.speed_combo = QComboBox()
        self.speed_combo.addItems(["0.25x", "0.5x", "1x", "2x", "4x"])
        self.speed_combo.setCurrentText("1x")
        self.time_slider = QSlider(Qt.Orientation.Horizontal)
        self.time_slider.setRange(0, 1000)
        self.time_label = QLabel("0.00 / 1.00 s")
        timeline_controls.addWidget(QLabel("Timeline"))
        timeline_controls.addWidget(self.play_button)
        timeline_controls.addWidget(self.speed_combo)
        timeline_controls.addWidget(self.time_slider, 1)
        timeline_controls.addWidget(self.time_label)
        stage.addLayout(timeline_controls)
        self.timeline_canvas = VfxTimelineCanvas()
        stage.addWidget(self.timeline_canvas, 1)
        inspector = QVBoxLayout()
        workspace.addLayout(inspector, 2)
        self.track_tabs.setMaximumHeight(160)
        inspector.addWidget(self.track_tabs)

        self.parameter_form = QFormLayout()
        self.parameter_panel = QWidget()
        self.parameter_panel.setLayout(self.parameter_form)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(self.parameter_panel)
        self.parameter_form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        inspector.addWidget(scroll, 1)

        curve_row = QHBoxLayout()
        curve_row.addWidget(QLabel("Curve"))
        self.curve_combo = QComboBox()
        self.curve_combo.addItems(["Size over life", "Alpha over life"])
        self.curve_combo.currentTextChanged.connect(lambda text: self.curve_canvas.set_active_curve(text))
        curve_row.addWidget(self.curve_combo)
        self.curve_canvas = VfxCurveCanvas()
        curve_row.addWidget(self.curve_canvas, 1)
        stage.addLayout(curve_row)

        footer = QHBoxLayout()
        self.validation_badge = QLabel()
        self.hdr_safety_badge = QLabel()
        self.linear_hdr_safety_badge = self.hdr_safety_badge
        self.linear_hdr_safety_indicator = self.hdr_safety_badge
        self.safety_clamp_button = QPushButton("Clamp linear HDR safety")
        self.memory_badge = QLabel()
        footer.addWidget(self.validation_badge)
        footer.addWidget(self.hdr_safety_badge)
        footer.addWidget(self.safety_clamp_button)
        footer.addWidget(self.memory_badge)
        footer.addStretch(1)
        root.addLayout(footer)

        self.load_button.clicked.connect(self._load_selected_template)
        self.load_dark4_button.clicked.connect(lambda checked=False: self.load_builtin_template(self.template_combo.currentData().split(":", 1)[1] if isinstance(self.template_combo.currentData(), str) and self.template_combo.currentData().startswith("dark4:") else DIABLO4_TEMPLATE_NAMES[0]))
        self.apply_dark4_button.clicked.connect(lambda checked=False: self.apply_dark4_preset())
        self.import_button.clicked.connect(self._import_dialog)
        self.save_button.clicked.connect(self._save_dialog)
        self.safe_export_button.clicked.connect(self._safe_export_dialog)
        self.export_x64_button.clicked.connect(self._export_x64_dialog)
        self.spawn_button.clicked.connect(lambda checked=False: self.spawn_in_live_war3())
        self.curve_canvas.size_curve_changed.connect(self.set_size_curve)
        self.curve_canvas.alpha_curve_changed.connect(self._set_alpha_curve)
        self.safety_clamp_button.clicked.connect(self.clamp_linear_hdr_safety)
        self.play_button.clicked.connect(self.toggle_playback)
        self.time_slider.valueChanged.connect(self._slider_time_changed)
        self.timeline_canvas.time_changed.connect(self.set_playback_time)
        self.timeline_canvas.keyframe_changed.connect(self._apply_timeline_keyframe)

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
            self.play_button.setText("Pause")

    def pause(self) -> None:
        self._playback_timer.stop()
        self.play_button.setText("Play")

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
                self._playback_timer.stop()
                self.play_button.setText("Play")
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
            return self.load_document(recipe) if recipe else False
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
        selected = name or DIABLO4_TEMPLATE_NAMES[0]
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
        try:
            with Path(str(source)).open("r", encoding="utf-8") as handle:
                return self.load_document(json.load(handle))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return False

    def _load_selected_template(self) -> None:
        self.load_template()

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

    def load_document(self, doc: dict) -> bool:
        if not isinstance(doc, Mapping):
            return False
        try:
            candidate = self._normalize_document(doc)
        except (TypeError, ValueError, RecursionError, OverflowError):
            return False
        if not candidate["layers"]:
            return False
        self._document = candidate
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
                layer_type = TRACK_TO_LAYER[track]
                for index, layer in enumerate(self._document.get("layers", [])):
                    if _track(layer) == track:
                        item = QListWidgetItem(f"{layer.get('mesh_shape') or layer_type.title()} {index + 1}")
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
        specs = (("burst", 0.0, 1_000_000.0, 1.0), ("rate", 0.0, 1_000_000.0, 1.0), ("hdr_intensity", 0.1, 12.0, 0.1), ("soft_range", 0.0, 1_000_000.0, 1.0), ("noise_turbulence", 0.0, 1_000_000.0, 0.01), ("distortion_strength", 0.0, 1_000_000.0, 0.01))
        for key, low, high, step in specs:
            widget = QDoubleSpinBox()
            widget.setRange(low, high)
            widget.setSingleStep(step)
            widget.setDecimals(4)
            value = layer.get(key, 0.0)
            widget.setValue(_finite(value, low, low, high))
            widget.valueChanged.connect(lambda value, field=key: self._set_layer_value(field, value))
            self.parameter_form.addRow(key.replace("_", " ").title(), widget)
            self._parameter_widgets[key] = widget
        for field, label in (("speed", "Speed"), ("lifetime", "Life")):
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
                self.parameter_form.addRow(f"{label} {suffix}", widget)
                self._parameter_widgets[f"{field}_{suffix}"] = widget
            self._parameter_widgets[field] = self._parameter_widgets[f"{field}_min"]
        blend = QComboBox()
        blend.addItems(["alpha", "additive", "premultiplied", "multiply"])
        blend.setCurrentText(str(layer.get("blend", "additive")))
        blend.currentTextChanged.connect(lambda value: self._set_layer_value("blend", value))
        self.parameter_form.addRow("Blend mode", blend)
        self._parameter_widgets["blend"] = blend
        polar = QCheckBox("Polar UV")
        polar.setChecked(bool(layer.get("polar", layer.get("polar_uv", False))))
        polar.toggled.connect(lambda value: self._set_layer_value("polar_uv", value))
        self.parameter_form.addRow(polar)
        self._parameter_widgets["polar_uv"] = polar
        soft_depth = QCheckBox("深度软融合")
        soft_depth.setChecked(bool(layer.get("soft_depth", True)))
        soft_depth.toggled.connect(lambda value: self._set_layer_value("soft_depth", value))
        self.parameter_form.addRow(soft_depth)
        self._parameter_widgets["soft_depth"] = soft_depth
        for field in ("rows", "cols"):
            widget = QSpinBox()
            widget.setRange(1, 64)
            flipbook = layer.get("flipbook", {})
            if isinstance(flipbook, list) and len(flipbook) >= 2:
                flipbook = dict(cols=flipbook[0], rows=flipbook[1])
            widget.setValue(_clamp_int(flipbook.get(field, 1) if isinstance(flipbook, Mapping) else 1, 1, 1, 64))
            widget.valueChanged.connect(lambda value, name=field: self._set_flipbook(name, value))
            self.parameter_form.addRow(f"Flipbook {field}", widget)
            self._parameter_widgets[f"flipbook_{field}"] = widget
        for key, label in (("blackbody", "暗黑4黑体热力辐射"), ("lit_smoke", "受光体积暗烟"),
                           ("dissolve", "溶解")):
            check = QCheckBox(label)
            check.setChecked(bool(layer.get(key)))
            check.toggled.connect(lambda value, k=key: self._set_layer_value(k, value))
            self._parameter_widgets[key] = check
            self.parameter_form.addRow(check)
        shape = QComboBox()
        shape.addItems(MMRFX_MESH_SHAPES)
        shape.setCurrentText(layer.get("mesh_shape", ""))
        shape.currentTextChanged.connect(self._shape_changed)
        self._parameter_widgets["mesh_shape"] = shape
        self.parameter_form.addRow("Mesh Shape", shape)

        def spin(key, value, low, high, callback):
            field = QDoubleSpinBox()
            field.setRange(low, high)
            field.setDecimals(3)
            field.setSingleStep(.01 if high <= 1 else 1.)
            field.setValue(_finite(value, low, low, high))
            field.valueChanged.connect(callback)
            self._parameter_widgets[key] = field
            self.parameter_form.addRow(key.replace("_", " ").title(), field)

        for key, high in (("heat_distortion", 1.), ("dissolve_width", .35)):
            spin(key, layer.get(key, 0.), 0., high, lambda value, k=key: self._set_layer_value(k, value))
        scroll = layer.get("uv_scroll", [.6, 0.])
        for axis in range(2):
            spin("UV scroll " + "UV"[axis], _range_value(scroll, axis, 0.), -100., 100.,
                 lambda value, i=axis: self._scroll_value(i, value))
        self.parameter_form.addRow("Dissolve Color", self._color_button(
            "dissolve_color", layer.get("dissolve_color", "#FFFFFFFF"),
            lambda color: self._set_layer_value("dissolve_color", color)))
        stops = QHBoxLayout()
        for i, color in enumerate(_colors(layer.get("colors") or self._document["color_stops"])):
            stops.addWidget(self._color_button(f"stop_{i}", color, lambda c, n=i: self._stop(n, c), True))
        self.parameter_form.addRow("Color Stops", stops)
        for group, title, defaults in (
            ("dynamic_light", "Dynamic Point Light", dict(color="#FFAA55FF", radius=96., intensity=2.)),
            ("ground_decal", "Ground Decal", dict(texture="", radius=65., duration=1.))):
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
                    self.parameter_form.addRow("Color", self._color_button(name, value, apply))
                elif key == "texture":
                    field = QLineEdit(str(value))
                    field.textEdited.connect(apply)
                    self._parameter_widgets[name] = field
                    self.parameter_form.addRow("Texture", field)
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
        self.validation_badge.setText("✓ Valid" if result["valid"] else "⚠ " + (result["errors"][0] if result["errors"] else "Invalid"))
        self.memory_badge.setText(f"Memory {result['memory_bytes']:,} / {MAX_MMRFX_BYTES:,} bytes")
        self.validation_badge.setToolTip("\n".join(result["errors"]))
        safety = self.validate_linear_hdr_safety()
        self.hdr_safety_badge.setText("Linear HDR safe <= 4.5" if bool(safety.get("safe", False)) else "Linear HDR > 4.5")
        details = ["linear HDR hot-core limit: 4.5"]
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
        self._frame_key = None
        self.dx_frame.setText("等待 DX11 帧")
        if self.mode_bar.currentIndex() == 1:
            self.refresh_dx11_frame()

    def load_mmrfx_file(self, path: str | Path) -> bool:
        try:
            with Path(path).open("rb") as stream:
                raw = stream.read(MAX_MMRFX_BYTES+1)
            return len(raw) <= MAX_MMRFX_BYTES and self.load_document(json.loads(raw.decode("utf-8-sig")))
        except (OSError, ValueError, TypeError, RecursionError):
            return False

    def _connected(self):
        state = getattr(self.bridge, "connected", False)
        return bool(state() if callable(state) else state)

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
        self._frame_timer.stop()
        if index == 1:
            self.refresh_dx11_frame()
            if self.isVisible():
                self._frame_timer.start()

    def _show_live_frame(self):
        if self.mode_bar.currentIndex() == 1:
            self.refresh_dx11_frame()
        else:
            self.mode_bar.setCurrentIndex(1)

    def _sync_frame(self):
        self._poll_frame()
        # Request another capture only after the last one arrived or timed out.
        if self._pending_ticks <= 0:
            self.refresh_dx11_frame()
        else:
            self._pending_ticks -= 1

    def refresh_dx11_frame(self):
        self._pending_ticks = 4
        try:
            if self._connected() and self.bridge.request_re_dx11_preview_frame(640, 420):
                self._poll_frame()
                return True
            self.live_status.setText("15679 未连接或请求失败")
        except Exception as exc:
            self.live_status.setText(str(exc)[:80])
        return False

    def _poll_frame(self):
        getter = getattr(self.bridge, "get_dx11_preview_frame", None)
        if not callable(getter):
            return
        try:
            frame = getter()
            if not isinstance(frame, dict):
                return
            data = frame.get("png_b64")
            key = (frame.get("ts_ms"), data, self.dx_frame.size())
            if not isinstance(data, str) or len(data) > 4*1024*1024 or key == self._frame_key:
                return
            raw = frame.get("png_bytes")
            if not isinstance(raw, bytes):
                raw = base64.b64decode(data, validate=True)
            if raw[:8] != b"\x89PNG\r\n\x1a\n" or len(raw) < 24:
                return
            w, h = struct.unpack_from(">II", raw, 16)
            if not (1 <= w <= 4096 and 1 <= h <= 4096):
                return
            image = QPixmap()
            if image.loadFromData(raw, "PNG"):
                self._frame_key = key
                self._pending_ticks = 0
                self.dx_frame.setPixmap(image.scaled(self.dx_frame.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
                self.live_status.setText(f"DX11 · {w}×{h} · {key[0]} ms")
        except (ValueError, TypeError, RuntimeError, OSError):
            return

    def hideEvent(self, event):
        self._frame_timer.stop()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        canvas = self.preview_canvas
        if canvas.opengl_available and canvas.gl_widget is None:
            canvas.gl_widget = Vfx3DPreviewGLWidget(canvas)
            canvas.gl_widget.setGeometry(canvas.rect())
            canvas.set_render_backend("opengl")
        if self.mode_bar.currentIndex() == 1:
            self._frame_timer.start()

    def closeEvent(self, event):
        self.pause()
        self._frame_timer.stop()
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
        path, _ = QFileDialog.getSaveFileName(self, "Save MMRFX v3", "effect_v3.mmrfx", "MMRFX v3 (*.mmrfx);;JSON (*.json)")
        if path:
            self.save_mmrfx(path)

    def _safe_export_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Safe export MMRFX v3", "effect_safe_v3.mmrfx", "MMRFX v3 (*.mmrfx);;JSON (*.json)")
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
        path, _ = QFileDialog.getOpenFileName(self, "Import Effekseer", "", "Effekseer (*.efk *.efkefc)")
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


__all__ = ["Vfx3DPreviewGLWidget", "QtVfxComposerWidget", "VfxCurveCanvas", "VfxTimelineCanvas", "VfxPreviewCanvas", "MAX_MMRFX_BYTES", "DIABLO4_TEMPLATE_NAMES"]
