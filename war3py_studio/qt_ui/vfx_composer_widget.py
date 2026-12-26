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

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QBrush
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
LAYER_TO_TRACK = {value: key for key, value in TRACK_TO_LAYER.items()}
DEFAULT_SIZE_CURVE = [[0.0, 0.0], [0.33, 0.9], [0.66, 0.75], [1.0, 0.0]]
DEFAULT_ALPHA_CURVE = [[0.0, 0.0], [0.2, 1.0], [0.72, 0.8], [1.0, 0.0]]
DEFAULT_COLORS = ["#FFFFFFFF", "#66CCFFFF", "#FF66CCFF", "#00000000"]


def _finite(value: Any, default: float = 0.0, low: float = -1_000_000.0, high: float = 1_000_000.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        result = default
    if not math.isfinite(result):
        result = default
    return max(low, min(high, result))


def _clamp_int(value: Any, default: int, low: int, high: int) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError):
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
        self._build_ui()
        self._sync_ui_from_document()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        header = QHBoxLayout()
        header.addWidget(QLabel("MMRFX v2 VFX Composer"))
        self.template_combo = QComboBox()
        self.template_combo.addItem("Current document", "")
        for path in self._template_paths():
            self.template_combo.addItem(path.stem, str(path))
        self.load_button = QPushButton("Load template")
        self.import_button = QPushButton("Import .efk/.efkefc")
        self.save_button = QPushButton("Save .mmrfx JSON")
        self.spawn_button = QPushButton("实机触发预览 (Spawn in Live War3)")
        for widget in (self.template_combo, self.load_button, self.import_button, self.save_button, self.spawn_button):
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
        self.memory_badge = QLabel()
        footer.addWidget(self.validation_badge)
        footer.addWidget(self.memory_badge)
        footer.addStretch(1)
        root.addLayout(footer)

        self.load_button.clicked.connect(self._load_selected_template)
        self.import_button.clicked.connect(self._import_dialog)
        self.save_button.clicked.connect(self._save_dialog)
        self.spawn_button.clicked.connect(lambda checked=False: self.spawn_in_live_war3())
        self.curve_canvas.size_curve_changed.connect(self.set_size_curve)
        self.curve_canvas.alpha_curve_changed.connect(self._set_alpha_curve)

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
        except (ImportError, AttributeError):
            return {}

    def load_builtin_template(self, name: Optional[str] = None) -> bool:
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

    def load_template(self, source: Any = None) -> bool:
        if isinstance(source, Mapping):
            return self.load_document(dict(source))
        if source is None:
            source = self.template_combo.currentData()
        if not source:
            return self.load_builtin_template()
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
            for layer in layers[:12]:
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
            listing.clear()
            layer_type = TRACK_TO_LAYER[track]
            for index, layer in enumerate(self._document.get("layers", [])):
                if layer.get("type") == layer_type:
                    item = QListWidgetItem(f"{layer_type.title()} {index + 1}")
                    item.setData(Qt.ItemDataRole.UserRole, index)
                    listing.addItem(item)
            listing.blockSignals(False)
        self.curve_canvas.set_size_curve(self._document["size_curve"])
        self.curve_canvas.set_alpha_curve(self._document["alpha_curve"])
        self.curve_canvas.set_color_stops(self._document["color_stops"])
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
        if row < 0:
            return
        item = self.track_lists[track].item(row)
        if item is not None:
            self._current_layer_index = int(item.data(Qt.ItemDataRole.UserRole))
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
        track_type = track_type or TRACK_TYPES[self.track_tabs.currentIndex()]
        listing = self.track_lists.get(track_type)
        if index is None and listing is not None and listing.currentItem() is not None:
            index = int(listing.currentItem().data(Qt.ItemDataRole.UserRole))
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
                widget.setValue(current_value)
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
        if not isinstance(document.get("layers"), list) or not document["layers"]:
            errors.append("layers must be non-empty")
        elif len(document["layers"]) > 12:
            errors.append("layers exceed 12")
        for index, layer in enumerate(document.get("layers", [])):
            if not isinstance(layer, Mapping) or layer.get("type") not in LAYER_TO_TRACK:
                errors.append(f"layer {index} has invalid type")
            for key in ("burst", "rate", "hdr_intensity", "soft_range", "noise_turbulence", "distortion_strength"):
                if key in layer:
                    try:
                        if not math.isfinite(float(layer[key])):
                            errors.append(f"layer {index} {key} is not finite")
                    except (TypeError, ValueError):
                        errors.append(f"layer {index} {key} is not numeric")
        memory_bytes = len(json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        return {"valid": not errors and memory_bytes <= MAX_MMRFX_BYTES, "errors": errors + (["document exceeds 4 MiB"] if memory_bytes > MAX_MMRFX_BYTES else []), "memory_bytes": memory_bytes, "memory_budget_bytes": MAX_MMRFX_BYTES, "memory_ok": memory_bytes <= MAX_MMRFX_BYTES}

    def _update_badges(self) -> None:
        result = self.validate_current()
        self.validation_badge.setText("✓ Valid" if result["valid"] else "⚠ " + (result["errors"][0] if result["errors"] else "Invalid"))
        self.memory_badge.setText(f"Memory {result['memory_bytes']:,} / {MAX_MMRFX_BYTES:,} bytes")
        self.validation_badge.setToolTip("\n".join(result["errors"]))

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

    def _save_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save MMRFX v2", "effect_v2.mmrfx", "MMRFX v2 (*.mmrfx);;JSON (*.json)")
        if path:
            self.save_mmrfx(path)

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
        if self.bridge is not None and hasattr(self.bridge, "send_command"):
            self.bridge.send_command("vfx.spawn_mmrfx_doc", payload)
        self.vfx_spawned.emit(payload)
        return payload


__all__ = ["QtVfxComposerWidget", "VfxCurveCanvas", "MAX_MMRFX_BYTES"]
