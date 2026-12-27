"""PySide6 visual composer for War3PyStudio MMRFX v2 effects.

The widget deliberately keeps the document as ordinary JSON-compatible Python
data.  This makes the editor useful in the live application and straightforward
to exercise in an offscreen Qt test process.
"""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QPolygonF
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
TRACK_TYPES = ("Emitters", "Ribbons", "Beams", "Rings", "Distortions")
TRACK_TO_LAYER = {
    "Emitters": "emitter",
    "Ribbons": "ribbon",
    "Beams": "beam",
    "Rings": "ring",
    "Distortions": "distortion",
}
DIABLO4_TEMPLATE_NAMES = (
    "blood_moon_cleave", "frost_nova_ring", "abyss_meteor_storm",
    "celestial_judgment_beam", "void_vortex_portal", "chain_storm",
    "scorch_ground_decal",
)
LAYER_TO_TRACK = {value: key for key, value in TRACK_TO_LAYER.items()}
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


def _sanitize_value(value: Any) -> Any:
    """Make nested document numbers finite while preserving JSON structure."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return _finite(value)
    if isinstance(value, Mapping):
        return {str(key): _sanitize_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value]
    return str(value)


def _color(value: Any, fallback: str) -> str:
    if isinstance(value, str):
        candidate = QColor(value)
    elif isinstance(value, (list, tuple)) and len(value) >= 3:
        channels = [int(round(_finite(channel, 0.0, 0.0, 1.0) * 255.0)) for channel in value[:4]]
        if len(channels) == 3:
            channels.append(255)
        candidate = QColor(*channels)
    else:
        candidate = QColor()
    if not candidate.isValid():
        candidate = QColor(fallback)
    return candidate.name(QColor.NameFormat.HexArgb).upper()


def _colors(stops: Any) -> list[str]:
    result = []
    if isinstance(stops, (list, tuple)):
        result = [_color(value, DEFAULT_COLORS[index]) for index, value in enumerate(stops[:4])]
    while len(result) < 4:
        result.append(DEFAULT_COLORS[len(result)])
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
            color = QColor(self.color_stops[left])
            color2 = QColor(self.color_stops[right])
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


class VfxPreviewCanvas(QWidget):
    """Realtime preview surface with a safe QPainter fallback for offscreen Qt."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(190)
        self.document: dict[str, Any] = {}
        self.current_time = 0.0
        self.render_backend = "qPainter"
        self.opengl_available = False
        try:
            from PySide6.QtOpenGLWidgets import QOpenGLWidget  # noqa: F401
            self.opengl_available = True
        except Exception:
            self.opengl_available = False

    def set_document(self, document: Mapping[str, Any]) -> None:
        self.document = copy.deepcopy(dict(document)) if isinstance(document, Mapping) else {}
        self.update()

    def set_time(self, time: float) -> None:
        self.current_time = max(0.0, _finite(time, 0.0, 0.0, 86_400.0))
        self.update()

    def set_render_backend(self, backend: str) -> str:
        requested = str(backend).lower()
        self.render_backend = "opengl" if requested == "opengl" and self.opengl_available else "qPainter"
        self.update()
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

    def paintEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#090A0F"))
        grid_pen = QPen(QColor("#1A1E2A"), 1)
        painter.setPen(grid_pen)
        for x in range(0, max(self.width(), 1), 24):
            painter.drawLine(x, 0, x, self.height())
        for y in range(0, max(self.height(), 1), 24):
            painter.drawLine(0, y, self.width(), y)
        evaluation = self._evaluation()
        active = evaluation.get("active_tracks", []) if isinstance(evaluation, Mapping) else []
        center = QPointF(self.width() * 0.5, self.height() * 0.53)
        for index, track in enumerate(active if isinstance(active, list) else []):
            if not isinstance(track, Mapping):
                continue
            thermal = _finite(track.get("thermal_intensity", 1.0), 1.0, 0.0, 32.0)
            radius = 12.0 + min(110.0, _finite(track.get("size", 1.0), 1.0, 0.0, 256.0) * 0.7 if isinstance(track.get("size"), (int, float)) else 20.0)
            color = QColor(str(track.get("color", "#6E8CFFFF")))
            if not color.isValid():
                color = QColor("#6E8CFFFF")
            color.setAlpha(max(40, min(230, int(150 + thermal * 12.0))))
            painter.setBrush(QBrush(color))
            painter.setPen(QPen(QColor("#FFFFFF"), 1))
            offset = QPointF((index % 3 - 1) * 24.0, (index // 3) * 18.0)
            painter.drawEllipse(QPointF(center.x() + offset.x(), center.y() + offset.y()), radius, radius)
        thermal_peak = _finite(evaluation.get("thermal_peak", 0.0) if isinstance(evaluation, Mapping) else 0.0)
        if thermal_peak > 4.5:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#FF304F"), 3))
            painter.drawRect(self.rect().adjusted(2, 2, -2, -2))
            painter.setPen(QPen(QColor("#FF7182"), 1))
            painter.drawText(QPointF(10.0, 20.0), "THERMAL OVEREXPOSURE")


class QtVfxComposerWidget(QWidget):
    """MMRFX v2 composer and live War3 spawn panel."""

    vfx_spawned = Signal(dict)
    document_changed = Signal(dict)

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
        header.addWidget(QLabel("MMRFX v2 VFX Composer"))
        self.template_combo = QComboBox()
        self.template_combo.addItem("Current document", "")
        for path in self._template_paths():
            self.template_combo.addItem(path.stem, str(path))
        self.load_button = QPushButton("Load template")
        self.load_dark4_button = QPushButton("Load Diablo IV template")
        self.import_button = QPushButton("Import .efk/.efkefc")
        self.save_button = QPushButton("Save .mmrfx JSON")
        self.safe_export_button = QPushButton("Safe export .mmrfx v2")
        self.export_x64_button = QPushButton("导出 64 位事件 JSON")
        self.x64_export_button = self.export_x64_button
        self.apply_dark4_button = QPushButton("Apply Diablo IV preset")
        self.spawn_button = QPushButton("实机触发预览 (Spawn in Live War3)")
        for name in DIABLO4_TEMPLATE_NAMES:
            self.template_combo.addItem(f"Diablo IV / {name}", f"dark4:{name}")
        for widget in (self.template_combo, self.load_button, self.load_dark4_button, self.apply_dark4_button, self.import_button, self.save_button, self.safe_export_button, self.export_x64_button, self.spawn_button):
            header.addWidget(widget)
        root.addLayout(header)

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
            add = QPushButton(f"Add {track[:-1] if track.endswith('s') else track}")
            remove = QPushButton("Remove selected")
            add.clicked.connect(lambda checked=False, track_name=track: self.add_track(track_name))
            remove.clicked.connect(lambda checked=False, track_name=track: self.remove_track(track_name))
            controls.addWidget(add)
            controls.addWidget(remove)
            page_layout.addLayout(controls)
            self.track_tabs.addTab(page, track)
        root.addWidget(self.track_tabs)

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
        root.addLayout(timeline_controls)
        preview_row = QHBoxLayout()
        self.timeline_canvas = VfxTimelineCanvas()
        self.preview_canvas = VfxPreviewCanvas()
        preview_row.addWidget(self.timeline_canvas, 3)
        preview_row.addWidget(self.preview_canvas, 2)
        root.addLayout(preview_row)

        self.parameter_form = QFormLayout()
        self.parameter_panel = QWidget()
        self.parameter_panel.setLayout(self.parameter_form)
        root.addWidget(self.parameter_panel)

        curve_row = QHBoxLayout()
        curve_row.addWidget(QLabel("Curve"))
        self.curve_combo = QComboBox()
        self.curve_combo.addItems(["Size over life", "Alpha over life"])
        self.curve_combo.currentTextChanged.connect(lambda text: self.curve_canvas.set_active_curve(text))
        curve_row.addWidget(self.curve_combo)
        self.curve_canvas = VfxCurveCanvas()
        curve_row.addWidget(self.curve_canvas, 1)
        root.addLayout(curve_row)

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
            self._playback_timer.stop()
            self.play_button.setText("Play")
        else:
            self._playback_timer.start()
            self.play_button.setText("Pause")

    def play(self) -> None:
        if not self._playback_timer.isActive():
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
        result = copy.deepcopy(dict(document))
        result["schema_version"] = 2
        result["name"] = str(result.get("name") or "untitled_vfx")[:128]
        result["duration"] = _finite(result.get("duration", 1.0), 1.0, 0.001, 86_400.0)
        result["loop"] = bool(result.get("loop", False))
        result["textures"] = copy.deepcopy(result.get("textures", [])) if isinstance(result.get("textures", []), list) else []
        layers = result.get("layers", [])
        result["layers"] = []
        if isinstance(layers, list):
            for layer in layers[:64]:
                if isinstance(layer, Mapping):
                    normalized = _sanitize_value(copy.deepcopy(dict(layer)))
                    normalized["type"] = str(normalized.get("type", "emitter")).lower()
                    if normalized["type"] == "distortions":
                        normalized["type"] = "distortion"
                    if normalized["type"] not in LAYER_TO_TRACK:
                        normalized["type"] = "emitter"
                    base = _default_layer(normalized["type"])
                    base.update(normalized)
                    for key in ("burst", "rate", "hdr_intensity", "soft_range", "noise_turbulence", "distortion_strength", "width", "width_tail", "delay", "duration"):
                        if key in base:
                            upper = 12.0 if key == "hdr_intensity" else 1_000_000.0
                            base[key] = _finite(base[key], 0.0, 0.0, upper)
                    if "flipbook" in base and isinstance(base["flipbook"], Mapping):
                        base["flipbook"] = {"rows": _clamp_int(base["flipbook"].get("rows"), 1, 1, 64), "cols": _clamp_int(base["flipbook"].get("cols"), 1, 1, 64)}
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
        candidate = self._normalize_document(doc)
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
                    if layer.get("type") == layer_type:
                        item = QListWidgetItem(f"{layer_type.title()} {index + 1}")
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
        for track in TRACK_TYPES:
            if self.track_lists[track].count():
                self.track_tabs.setCurrentIndex(TRACK_TYPES.index(track))
                self.track_lists[track].setCurrentRow(0)
                return
        self._rebuild_parameter_editor()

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
            self._rebuild_parameter_editor()

    def add_track(self, track_type: str = "Emitters") -> int:
        track_type = track_type if track_type in TRACK_TO_LAYER else "Emitters"
        layer = _default_layer(TRACK_TO_LAYER[track_type])
        self._document["layers"].append(layer)
        index = len(self._document["layers"]) - 1
        self._sync_ui_from_document()
        listing = self.track_lists[track_type]
        for row in range(listing.count()):
            if listing.item(row).data(Qt.ItemDataRole.UserRole) == index:
                listing.setCurrentRow(row)
                break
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
        if self._document["layers"][index].get("type") != TRACK_TO_LAYER.get(track_type):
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
        polar.setChecked(bool(layer.get("polar_uv", False)))
        polar.toggled.connect(lambda value: self._set_layer_value("polar_uv", value))
        self.parameter_form.addRow(polar)
        self._parameter_widgets["polar_uv"] = polar
        soft_depth = QCheckBox("Soft depth")
        soft_depth.setChecked(bool(layer.get("soft_depth", False)))
        soft_depth.toggled.connect(lambda value: self._set_layer_value("soft_depth", value))
        self.parameter_form.addRow(soft_depth)
        self._parameter_widgets["soft_depth"] = soft_depth
        for field in ("rows", "cols"):
            widget = QSpinBox()
            widget.setRange(1, 64)
            flipbook = layer.get("flipbook", {})
            widget.setValue(_clamp_int(flipbook.get(field, 1) if isinstance(flipbook, Mapping) else 1, 1, 1, 64))
            widget.valueChanged.connect(lambda value, name=field: self._set_flipbook(name, value))
            self.parameter_form.addRow(f"Flipbook {field}", widget)
            self._parameter_widgets[f"flipbook_{field}"] = widget

    def _set_flipbook(self, field: str, value: int) -> None:
        if self._building_editor or not (0 <= self._current_layer_index < len(self._document.get("layers", []))):
            return
        layer = self._document["layers"][self._current_layer_index]
        flipbook = dict(layer.get("flipbook", {})) if isinstance(layer.get("flipbook"), Mapping) else {"rows": 1, "cols": 1}
        flipbook[field] = _clamp_int(value, 1, 1, 64)
        layer["flipbook"] = flipbook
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
        elif len(raw_layers) > 64:
            errors.append("layers exceed 64")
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
        self._update_badges()
        self.document_changed.emit(self.export_document())

    def save_mmrfx(self, path: str | Path) -> bool:
        try:
            if not self.validate_current()["valid"]:
                return False
            with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
                json.dump(self.export_document(), handle, ensure_ascii=False, indent=2, allow_nan=False)
                handle.write("\n")
            return True
        except OSError:
            return False

    def safe_export_mmrfx(self, path: str | Path) -> bool:
        """Repair known thermal and budget hazards, then write a v2 JSON asset."""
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
            with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
                json.dump(normalized, handle, ensure_ascii=False, indent=2, allow_nan=False)
                handle.write("\n")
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
        path, _ = QFileDialog.getSaveFileName(self, "Save MMRFX v2", "effect_v2.mmrfx", "MMRFX v2 (*.mmrfx);;JSON (*.json)")
        if path:
            self.save_mmrfx(path)

    def _safe_export_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Safe export MMRFX v2", "effect_safe_v2.mmrfx", "MMRFX v2 (*.mmrfx);;JSON (*.json)")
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


__all__ = ["QtVfxComposerWidget", "VfxCurveCanvas", "VfxTimelineCanvas", "VfxPreviewCanvas", "MAX_MMRFX_BYTES", "DIABLO4_TEMPLATE_NAMES"]
