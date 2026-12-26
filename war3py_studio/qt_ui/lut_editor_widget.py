"""Visual 3D LUT and colour-grading workshop for War3PyStudio.

The widget deliberately keeps the baker dependency optional.  This makes the
editor useful while the core baker is being developed and also keeps preview
and import/export behaviour deterministic in a headless Qt test process.
"""

from __future__ import annotations

import base64
import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

try:  # The baker is optional during parallel development and isolated tests.
    from war3py_studio.core import lut_baker as _lut_baker
except Exception:  # pragma: no cover - exercised when the optional module is absent
    _lut_baker = None


_LUT_SIZE = 16 * 16 * 16 * 4
_PRESETS = (
    "DarkEpic", "FrostWinter", "EmberDusk", "ClassicHD", "Identity",
    "NeutralFilmic", "DarkSanctuary", "FrostCitadel", "EmeraldMeadow", "AbyssalVoid",
)
try:
    from war3py_studio.core import render_preset_library as _render_preset_library
    _BIOME_IDS = tuple(getattr(_render_preset_library, "BIOME_PRESET_NAMES", ()))
except Exception:  # pragma: no cover - optional in isolated widget tests
    _BIOME_IDS = ()
_BIOME_LUT_PRESETS = tuple(f"Diablo4_{preset_id}" for preset_id in _BIOME_IDS)
_PRESETS = _PRESETS + _BIOME_LUT_PRESETS
_PRESET_LABELS_ZH = {
    "Identity": "原色 Identity",
    "DarkEpic": "暗夜史诗 DarkEpic",
    "FrostWinter": "霜冬 FrostWinter",
    "EmberDusk": "余烬黄昏 EmberDusk",
    "ClassicHD": "经典高清 ClassicHD",
    "NeutralFilmic": "中性胶片 NeutralFilmic",
    "DarkSanctuary": "暗影圣所 DarkSanctuary",
    "FrostCitadel": "冰霜城塞 FrostCitadel",
    "EmeraldMeadow": "翡翠草甸 EmeraldMeadow",
    "AbyssalVoid": "深渊虚空 AbyssalVoid",
}
_PRESET_LABELS_ZH.update({name: f"Diablo 4 biome LUT · {name[8:]}" for name in _BIOME_LUT_PRESETS})
_AGX_SPLIT_CONTROLS = {
    "EmberDusk": {
        "agx": True, "shadow_tint": (0.030, 0.008, -0.004), "midtone_tint": (0.020, 0.006, 0.0),
        "highlight_tint": (0.036, 0.016, 0.004), "shadow_saturation": 0.96, "midtone_saturation": 1.08,
        "highlight_saturation": 1.04, "shadow_contrast": 1.04, "midtone_contrast": 1.10, "highlight_contrast": 1.06,
    },
    "NeutralFilmic": {
        "agx": True, "shadow_tint": (0.008, 0.010, 0.012), "midtone_tint": (0.0, 0.0, 0.0),
        "highlight_tint": (0.012, 0.010, 0.008), "shadow_saturation": 0.96, "midtone_saturation": 0.99,
        "highlight_saturation": 0.98, "shadow_contrast": 0.98, "midtone_contrast": 1.03, "highlight_contrast": 1.01,
    },
    "DarkSanctuary": {
        "agx": True, "shadow_tint": (0.018, 0.010, 0.030), "midtone_tint": (0.004, 0.002, 0.008),
        "highlight_tint": (0.010, 0.008, 0.006), "shadow_saturation": 0.82, "midtone_saturation": 0.94,
        "highlight_saturation": 0.90, "shadow_contrast": 1.08, "midtone_contrast": 1.10, "highlight_contrast": 1.04,
    },
    "FrostCitadel": {
        "agx": True, "shadow_tint": (-0.004, 0.010, 0.030), "midtone_tint": (0.0, 0.006, 0.018),
        "highlight_tint": (0.010, 0.020, 0.032), "shadow_saturation": 0.84, "midtone_saturation": 0.90,
        "highlight_saturation": 0.92, "shadow_contrast": 1.02, "midtone_contrast": 1.06, "highlight_contrast": 1.02,
    },
    "EmeraldMeadow": {
        "agx": True, "shadow_tint": (0.004, 0.020, 0.010), "midtone_tint": (0.002, 0.024, 0.006),
        "highlight_tint": (0.012, 0.024, 0.010), "shadow_saturation": 0.92, "midtone_saturation": 1.08,
        "highlight_saturation": 1.02, "shadow_contrast": 0.98, "midtone_contrast": 1.02, "highlight_contrast": 1.00,
    },
    "AbyssalVoid": {
        "agx": True, "shadow_tint": (-0.012, 0.004, 0.026), "midtone_tint": (-0.004, 0.0, 0.016),
        "highlight_tint": (0.008, 0.010, 0.024), "shadow_saturation": 0.78, "midtone_saturation": 0.92,
        "highlight_saturation": 0.96, "shadow_contrast": 1.16, "midtone_contrast": 1.14, "highlight_contrast": 1.08,
    },
}


def _finite(value: Any, default: float, lo: float, hi: float) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(result):
        return default
    return max(lo, min(hi, result))


def _byte(value: float) -> int:
    return int(max(0.0, min(255.0, value)) + 0.5)


def _normalise_rgba(value: Any) -> Optional[bytes]:
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        if len(raw) == _LUT_SIZE:
            return raw
        return None
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        try:
            raw = bytes(max(0, min(255, int(float(v)))) for v in value)
        except (TypeError, ValueError, OverflowError):
            return None
        return raw if len(raw) == _LUT_SIZE else None
    return None


def _coerce_baker_lut(value: Any) -> Optional[bytes]:
    raw = _normalise_rgba(value)
    if raw is not None:
        return raw
    if value is None:
        return None
    resampled = _call_baker("resample_lut_3d_to_16", value)
    packed = _call_baker("pack_lut_256x16_rgba", resampled)
    return _normalise_rgba(packed) or _normalise_rgba(resampled)


def _call_baker(name: str, *args: Any, **kwargs: Any) -> Any:
    fn = getattr(_lut_baker, name, None) if _lut_baker is not None else None
    if not callable(fn):
        return None
    try:
        return fn(*args, **kwargs)
    except Exception:
        return None


def _apply_sample(raw: bytes, rgb: Tuple[float, float, float]) -> Tuple[int, int, int]:
    result = _call_baker("apply_lut_rgba_to_rgb", raw, *rgb)
    if result is None:
        result = _call_baker("apply_lut_rgba_to_rgb", raw, rgb)
    if result is None:
        result = _call_baker("apply_lut_rgba_to_rgb", rgb, raw)
    if isinstance(result, Sequence) and len(result) >= 3:
        try:
            return tuple(_byte(_finite(result[index], 0.0, 0.0, 1.0) * 255.0) for index in range(3))  # type: ignore[return-value]
        except (TypeError, ValueError, OverflowError):
            pass
    safe_rgb = tuple(max(0.0, min(1.0, _finite(component, 0.0, 0.0, 1.0))) for component in rgb)
    idx = (int(safe_rgb[1] * 15) * 16 * 16 + int(safe_rgb[2] * 15) * 16 + int(safe_rgb[0] * 15)) * 4
    return tuple(raw[idx + index] for index in range(3))


def _identity_lut() -> bytes:
    out = bytearray(_LUT_SIZE)
    for blue in range(16):
        for green in range(16):
            for red in range(16):
                i = (green * 16 * 16 + blue * 16 + red) * 4
                out[i : i + 4] = bytes((_byte(red * 17), _byte(green * 17), _byte(blue * 17), 255))
    return bytes(out)


def _fallback_parametric(values: Dict[str, float], preset: str) -> bytes:
    # A compact, finite-safe RGB transform.  It matches the UI semantics and
    # produces the same 16^3 ordering used by the strip preview.
    defaults = {
        "exposure": 0.0, "contrast": 1.0, "saturation": 1.0,
        "temperature": 0.0, "tint": 0.0, "lift": 0.0,
        "gamma": 1.0, "gain": 1.0,
    }
    p = {
        key: _finite(values.get(key, default), default, -4.0 if key == "exposure" else (-1.0 if key in ("temperature", "tint", "lift") else 0.0), 4.0 if key == "exposure" else (1.0 if key in ("temperature", "tint", "lift") else 3.0))
        for key, default in defaults.items()
    }
    out = bytearray(_LUT_SIZE)
    exposure_scale = 2.0 ** p["exposure"]
    for blue in range(16):
        for green in range(16):
            for red in range(16):
                i = (green * 16 * 16 + blue * 16 + red) * 4
                rgb = [red / 15.0, green / 15.0, blue / 15.0]
                rgb = [((c - 0.5) * p["contrast"] + 0.5) * exposure_scale for c in rgb]
                rgb[0] += p["temperature"] * 0.18 + p["tint"] * 0.04
                rgb[1] += p["tint"] * 0.10
                rgb[2] -= p["temperature"] * 0.18 + p["tint"] * 0.04
                lum = rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722
                rgb = [lum + (c - lum) * p["saturation"] for c in rgb]
                rgb = [(max(0.0, c + p["lift"]) ** (1.0 / max(0.1, p["gamma"]))) * p["gain"] for c in rgb]
                if values.get("fow_guard", 0.0):
                    rgb = [max(0.015, c) for c in rgb]
                out[i : i + 4] = bytes(_byte(c * 255.0) for c in (*rgb, 1.0))
    return bytes(out)


def _parse_cube_fallback(text: str) -> Optional[bytes]:
    if not isinstance(text, str) or not text.strip():
        return None
    size = 0
    values: List[Tuple[float, float, float]] = []
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if parts[0].upper() == "LUT_3D_SIZE" and len(parts) >= 2:
            try:
                size = int(parts[1])
            except (TypeError, ValueError):
                return None
        elif len(parts) >= 3:
            try:
                triplet = tuple(float(parts[index]) for index in range(3))
            except (TypeError, ValueError, OverflowError):
                continue
            if all(math.isfinite(v) for v in triplet):
                values.append(triplet)  # type: ignore[arg-type]
    if size < 2 or len(values) < size ** 3:
        return None
    values = values[: size ** 3]
    out = bytearray(_LUT_SIZE)
    for blue in range(16):
        bz = blue / 15.0 * (size - 1)
        z0, z1, fz = min(size - 1, int(bz)), min(size - 1, int(bz) + 1), bz - int(bz)
        for green in range(16):
            gy = green / 15.0 * (size - 1)
            y0, y1, fy = min(size - 1, int(gy)), min(size - 1, int(gy) + 1), gy - int(gy)
            for red in range(16):
                i = (green * 16 * 16 + blue * 16 + red) * 4
                rx = red / 15.0 * (size - 1)
                x0, x1, fx = min(size - 1, int(rx)), min(size - 1, int(rx) + 1), rx - int(rx)
                def sample(x: int, y: int, z: int) -> Tuple[float, float, float]:
                    return values[z * size * size + y * size + x]
                channels = []
                for channel in range(3):
                    c000 = sample(x0, y0, z0)[channel]; c100 = sample(x1, y0, z0)[channel]
                    c010 = sample(x0, y1, z0)[channel]; c110 = sample(x1, y1, z0)[channel]
                    c001 = sample(x0, y0, z1)[channel]; c101 = sample(x1, y0, z1)[channel]
                    c011 = sample(x0, y1, z1)[channel]; c111 = sample(x1, y1, z1)[channel]
                    c00 = c000 + (c100 - c000) * fx; c10 = c010 + (c110 - c010) * fx
                    c01 = c001 + (c101 - c001) * fx; c11 = c011 + (c111 - c011) * fx
                    channels.append(c00 * (1 - fy) * (1 - fz) + c10 * fy * (1 - fz) + c01 * (1 - fy) * fz + c11 * fy * fz)
                out[i : i + 4] = bytes((_byte(_finite(channels[0], 0.0, 0.0, 1.0) * 255), _byte(_finite(channels[1], 0.0, 0.0, 1.0) * 255), _byte(_finite(channels[2], 0.0, 0.0, 1.0) * 255), 255))
    return bytes(out)


class _LutStripPreview(QWidget):
    def __init__(self, owner: "QtLutEditorWidget") -> None:
        super().__init__(owner)
        self.owner = owner
        self.setMinimumHeight(42)

    def paintEvent(self, event: Any) -> None:
        del event
        painter = QPainter(self)
        width, height = max(1, self.width()), max(1, self.height())
        data = self.owner.current_lut_bytes()
        for x in range(width):
            index = min(4095, int(x / width * 4096)) * 4
            color = QColor(data[index], data[index + 1], data[index + 2], data[index + 3])
            painter.fillRect(x, 0, 1, height, color)
        painter.setPen(QPen(QColor("#FFFFFF"), 1))
        painter.drawRect(0, 0, width - 1, height - 1)


class _SwatchPreview(QWidget):
    def __init__(self, owner: "QtLutEditorWidget") -> None:
        super().__init__(owner)
        self.owner = owner
        self.setMinimumHeight(100)

    def paintEvent(self, event: Any) -> None:
        del event
        painter = QPainter(self)
        width, height = max(2, self.width()), max(1, self.height())
        split = width // 2
        before = ((0.20, 0.38, 0.16), (0.48, 0.34, 0.18), (0.72, 0.70, 0.58), (0.16, 0.23, 0.40))
        data = self.owner.current_lut_bytes()
        for side, samples in ((0, before), (1, before)):
            left, right = (0, split) if side == 0 else (split, width)
            for row, sample in enumerate(samples):
                rgb = tuple(_byte(v * 255.0) for v in sample)
                if side:
                    rgb = _apply_sample(data, sample)
                painter.fillRect(left, row * height // 4, right - left, (row + 1) * height // 4, QColor(*rgb))
        painter.setPen(QPen(QColor("#FFFFFF"), 2))
        painter.drawLine(split, 0, split, height)


class _CurvePreview(QWidget):
    """Small live transfer-curve view for the current LUT."""

    def __init__(self, owner: "QtLutEditorWidget") -> None:
        super().__init__(owner)
        self.owner = owner
        self.setMinimumHeight(90)

    def paintEvent(self, event: Any) -> None:
        del event
        painter = QPainter(self)
        width, height = max(2, self.width()), max(2, self.height())
        painter.fillRect(0, 0, width, height, QColor("#20242a"))
        painter.setPen(QPen(QColor("#4b5563"), 1))
        for fraction in (0.25, 0.5, 0.75):
            x = int(fraction * (width - 1))
            y = int(fraction * (height - 1))
            painter.drawLine(x, 0, x, height - 1)
            painter.drawLine(0, height - 1 - y, width - 1, height - 1 - y)
        painter.setPen(QPen(QColor("#d8dee9"), 2))
        data = self.owner.current_lut_bytes()
        previous = None
        for x in range(width):
            value = x / float(width - 1)
            red, green, blue = _apply_sample(data, (value, value, value))
            output = (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255.0
            point = (x, height - 1 - int(_finite(output, 0.0, 0.0, 1.0) * (height - 1)))
            if previous is not None:
                painter.drawLine(previous[0], previous[1], point[0], point[1])
            previous = point
        painter.setPen(QPen(QColor("#ffffff"), 1))
        painter.drawRect(0, 0, width - 1, height - 1)


class _ColorWheelControl(QWidget):
    """Compact RGB-tint wheel used by each tonal range."""

    color_changed = Signal()

    def __init__(self, title: str, owner: "QtLutEditorWidget") -> None:
        super().__init__(owner)
        self.owner = owner
        self.title = title
        self.sliders: Dict[str, QSlider] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        self.preview = QWidget(self)
        self.preview.setMinimumHeight(42)
        self.preview.paintEvent = self._paint_preview  # type: ignore[method-assign]
        layout.addWidget(self.preview)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        for row, channel in enumerate(("R", "G", "B")):
            slider = QSlider(Qt.Orientation.Horizontal, self)
            slider.setRange(-100, 100)
            slider.valueChanged.connect(self._changed)
            self.sliders[channel] = slider
            grid.addWidget(QLabel(channel, self), row, 0)
            grid.addWidget(slider, row, 1)
        layout.addLayout(grid)

    def _changed(self, *_args: Any) -> None:
        self.color_changed.emit()
        self.preview.update()

    def color(self) -> Tuple[float, float, float]:
        return tuple(self.sliders[channel].value() / 100.0 for channel in ("R", "G", "B"))  # type: ignore[return-value]

    def set_color(self, value: Sequence[float]) -> None:
        for channel, component in zip(("R", "G", "B"), value):
            slider = self.sliders[channel]
            slider.blockSignals(True)
            try:
                slider.setValue(round(_finite(component, 0.0, -1.0, 1.0) * 100))
            finally:
                slider.blockSignals(False)
        self.preview.update()

    def _paint_preview(self, event: Any) -> None:
        del event
        painter = QPainter(self.preview)
        width, height = max(2, self.preview.width()), max(2, self.preview.height())
        red, green, blue = self.color()
        color = QColor(_byte((red + 1.0) * 127.5), _byte((green + 1.0) * 127.5), _byte((blue + 1.0) * 127.5))
        painter.fillRect(0, 0, width, height, color)
        painter.setPen(QPen(QColor("#ffffff"), 1))
        painter.drawEllipse(2, 2, width - 4, height - 4)
        painter.drawLine(width // 2, 2, width // 2, height - 2)
        painter.drawLine(2, height // 2, width - 2, height // 2)


class _HistogramPreview(QWidget):
    """Before/after luminance histogram for quick clipping comparisons."""

    def __init__(self, owner: "QtLutEditorWidget") -> None:
        super().__init__(owner)
        self.owner = owner
        self.setMinimumHeight(78)

    @staticmethod
    def _histogram(data: bytes) -> List[int]:
        bins = [0] * 32
        for index in range(0, len(data), 4):
            value = (0.2126 * data[index] + 0.7152 * data[index + 1] + 0.0722 * data[index + 2]) / 255.0
            bins[min(31, max(0, int(value * 31)))] += 1
        return bins

    def paintEvent(self, event: Any) -> None:
        del event
        painter = QPainter(self)
        width, height = max(2, self.width()), max(2, self.height())
        painter.fillRect(0, 0, width, height, QColor("#171a1f"))
        before = self._histogram(_identity_lut())
        after = self._histogram(self.owner.current_lut_bytes())
        maximum = max(1, max(before), max(after))
        column = max(1, width // 32)
        for index in range(32):
            x = index * width // 32
            before_height = int(before[index] / maximum * (height - 8))
            after_height = int(after[index] / maximum * (height - 8))
            painter.fillRect(x, height - before_height - 1, column, before_height, QColor(90, 120, 160, 130))
            painter.fillRect(x + column // 3, height - after_height - 1, max(1, column // 2), after_height, QColor(240, 170, 80, 190))
        painter.setPen(QPen(QColor("#ffffff"), 1))
        painter.drawRect(0, 0, width - 1, height - 1)


class QtLutEditorWidget(QWidget):
    """Interactive 16³ LUT editor with a live, synthetic terrain preview."""

    lut_pushed = Signal(dict)
    lut_changed = Signal(bytes)

    def __init__(self, bridge: Any = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self._preset_name = "Identity"
        self._custom_lut: Optional[bytes] = None
        self._values: Dict[str, float] = {
            "exposure": 0.0, "contrast": 1.0, "saturation": 1.0,
            "temperature": 0.0, "tint": 0.0, "lift": 0.0,
            "gamma": 1.0, "gain": 1.0,
        }
        self._split_controls: Dict[str, Any] = {}
        self._tonal_colors: Dict[str, Tuple[float, float, float]] = {
            "shadow": (0.0, 0.0, 0.0),
            "midtone": (0.0, 0.0, 0.0),
            "highlight": (0.0, 0.0, 0.0),
        }
        self.color_wheels: Dict[str, _ColorWheelControl] = {}
        self._ranges = {
            "exposure": (-4.0, 4.0), "contrast": (0.0, 3.0), "saturation": (0.0, 3.0),
            "temperature": (-1.0, 1.0), "tint": (-1.0, 1.0), "lift": (-1.0, 1.0),
            "gamma": (0.1, 3.0), "gain": (0.0, 3.0),
        }
        self.sliders: Dict[str, QSlider] = {}
        self._build_ui()
        self.apply_preset("Identity")

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Preset / 预设"))
        self.preset_combo = QComboBox(self)
        self.preset_combo.addItems(_PRESETS)
        for index, preset in enumerate(_PRESETS):
            self.preset_combo.setItemData(index, _PRESET_LABELS_ZH[preset], Qt.ItemDataRole.ToolTipRole)
        self.preset_combo.currentTextChanged.connect(self.apply_preset)
        top.addWidget(self.preset_combo)
        self.import_button = QPushButton("Import .cube / 导入", self)
        self.export_button = QPushButton("Export .cube / 导出", self)
        self.reset_button = QPushButton("Reset / 重置", self)
        self.push_button = QPushButton("一键推送至实机 (Push Custom LUT)", self)
        self.import_button.clicked.connect(self._import_cube)
        self.export_button.clicked.connect(self._export_cube)
        self.reset_button.clicked.connect(lambda: self.apply_preset("Identity"))
        self.push_button.clicked.connect(self.push_to_bridge)
        for button in (self.import_button, self.export_button, self.reset_button, self.push_button):
            top.addWidget(button)
        root.addLayout(top)
        self.curve_preview = _CurvePreview(self)
        root.addWidget(self.curve_preview)
        self.strip_preview = _LutStripPreview(self)
        self.swatch_preview = _SwatchPreview(self)
        root.addWidget(self.strip_preview)
        root.addWidget(self.swatch_preview)
        self.histogram_preview = _HistogramPreview(self)
        root.addWidget(self.histogram_preview)
        wheel_box = QGroupBox("Three-band color wheels")
        wheel_layout = QHBoxLayout(wheel_box)
        for key, label in (("shadow", "Dark / Shadow"), ("midtone", "Mid-gray"), ("highlight", "Highlight")):
            wheel = _ColorWheelControl(label, self)
            wheel.setToolTip(label)
            wheel.color_changed.connect(lambda name=key: self._wheel_changed(name))
            self.color_wheels[key] = wheel
            wheel_layout.addWidget(wheel, 1)
        self.shadow_wheel = self.color_wheels["shadow"]
        self.midtone_wheel = self.color_wheels["midtone"]
        self.highlight_wheel = self.color_wheels["highlight"]
        root.addWidget(wheel_box)
        form = QFormLayout()
        labels = {
            "exposure": "曝光 Exposure", "contrast": "对比度 Contrast", "saturation": "饱和度 Saturation",
            "temperature": "色温 Temperature", "tint": "色调 Tint", "lift": "黑位 Lift",
            "gamma": "伽马 Gamma", "gain": "增益 Gain",
        }
        for key, label in labels.items():
            slider = QSlider(Qt.Orientation.Horizontal, self)
            lo, hi = self._ranges[key]
            slider.setRange(round(lo * 100), round(hi * 100))
            slider.valueChanged.connect(lambda raw, name=key: self._slider_changed(name, raw))
            self.sliders[key] = slider
            setattr(self, f"{key}_slider", slider)
            form.addRow(label, slider)
        self.fow_guard_check = QCheckBox("FoW 黑位保护 Black-Floor Guard", self)
        self.fow_guard_check.setChecked(True)
        self.fow_guard_check.toggled.connect(self._guard_changed)
        form.addRow(self.fow_guard_check)
        root.addLayout(form)
        root.addStretch(1)

    @staticmethod
    def _preset_values(name: str) -> Dict[str, float]:
        return {"exposure": 0.0, "contrast": 1.0, "saturation": 1.0, "temperature": 0.0, "tint": 0.0, "lift": 0.0, "gamma": 1.0, "gain": 1.0} if name == "Identity" else {}

    def _slider_changed(self, name: str, raw: int) -> None:
        lo, hi = self._ranges[name]
        self._values[name] = _finite(raw / 100.0, self._values.get(name, 0.0), lo, hi)
        self._custom_lut = None
        self._controls_changed()

    def _wheel_changed(self, name: str) -> None:
        color = self.color_wheels[name].color()
        self._tonal_colors[name] = color
        self._split_controls[f"{name}_tint"] = color
        self._custom_lut = None
        self._controls_changed()

    def _controls_changed(self, *_args: Any) -> None:
        self.curve_preview.update()
        self.strip_preview.update()
        self.swatch_preview.update()
        self.histogram_preview.update()
        self.lut_changed.emit(self.current_lut_bytes())

    def _guard_changed(self, *_args: Any) -> None:
        self._custom_lut = None
        self._controls_changed()

    def _generate(self) -> bytes:
        if self._custom_lut is not None:
            return self._custom_lut
        values = dict(self._values)
        values["fow_guard"] = 1.0 if self.fow_guard_check.isChecked() else 0.0
        baker_values = dict(values)
        baker_values["exposure"] = 2.0 ** _finite(values.get("exposure"), 0.0, -4.0, 4.0)
        baker_values["lift"] = (values.get("lift", 0.0),) * 3
        baker_values["gamma"] = (values.get("gamma", 1.0),) * 3
        baker_values["gain"] = (values.get("gain", 1.0),) * 3
        baker_values.update(self._split_controls)
        result = _call_baker("generate_parametric_lut_rgba", **baker_values)
        normal = _coerce_baker_lut(result)
        if normal is None:
            result = _call_baker("generate_parametric_lut_rgba", values)
            normal = _coerce_baker_lut(result)
        if normal is None:
            legacy_values = {key: value for key, value in baker_values.items() if key != "fow_guard"}
            result = _call_baker("generate_parametric_lut_rgba", **legacy_values)
            normal = _coerce_baker_lut(result)
        return normal or _fallback_parametric(values, self._preset_name)

    def current_lut_bytes(self) -> bytes:
        result = self._generate()
        return result if len(result) == _LUT_SIZE else _identity_lut()

    def apply_preset(self, name: str) -> bytes:
        if not isinstance(name, str) or not name:
            name = "Identity"
        if name.startswith("Diablo4_"):
            library = globals().get("_render_preset_library")
            aliases = getattr(library, "BIOME_PRESET_ALIASES", {}) if library is not None else {}
            biome_id = name[len("Diablo4_"):]
            if isinstance(aliases, Mapping):
                name = f"Diablo4_{aliases.get(biome_id, biome_id)}"
        if name not in _PRESETS and not str(name).startswith("Diablo4_"):
            name = "Identity"
        self._preset_name = name
        recipe_name = name
        if name.startswith("Diablo4_"):
            lowered = name.lower()
            if "frost" in lowered or "peak" in lowered:
                recipe_name = "FrostCitadel"
            elif "scosglen" in lowered or "meadow" in lowered:
                recipe_name = "EmeraldMeadow"
            elif "hawezar" in lowered or "swamp" in lowered:
                recipe_name = "FrostWinter"
            elif "kehjistan" in lowered or "desert" in lowered:
                recipe_name = "EmberDusk"
            elif "helltide" in lowered or "blood" in lowered or "cathedral" in lowered or "sanctuary" in lowered:
                recipe_name = "DarkSanctuary"
            elif "vanilla" in lowered:
                recipe_name = "Identity"
            else:
                recipe_name = "DarkEpic"
        preset = {
            "Identity": {"exposure": 0.0, "contrast": 1.0, "saturation": 1.0, "temperature": 0.0, "tint": 0.0, "lift": 0.0, "gamma": 1.0, "gain": 1.0},
            "DarkEpic": {"exposure": -0.35, "contrast": 1.16, "saturation": 0.84, "temperature": 0.08, "tint": 0.02, "lift": -0.02, "gamma": 0.95, "gain": 1.03},
            "FrostWinter": {"exposure": 0.08, "contrast": 1.04, "saturation": 0.86, "temperature": -0.18, "tint": -0.03, "lift": 0.0, "gamma": 1.02, "gain": 1.02},
            "EmberDusk": {"exposure": -0.08, "contrast": 1.12, "saturation": 1.15, "temperature": 0.22, "tint": 0.03, "lift": -0.01, "gamma": 0.96, "gain": 1.04},
            "ClassicHD": {"exposure": 0.03, "contrast": 1.08, "saturation": 1.05, "temperature": 0.02, "tint": 0.0, "lift": 0.0, "gamma": 0.98, "gain": 1.01},
            "NeutralFilmic": {"exposure": -0.02, "contrast": 1.04, "saturation": 0.98, "temperature": 0.0, "tint": 0.0, "lift": 0.0, "gamma": 1.0, "gain": 1.02},
            "DarkSanctuary": {"exposure": -0.26, "contrast": 1.18, "saturation": 0.90, "temperature": -0.03, "tint": 0.02, "lift": -0.01, "gamma": 1.08, "gain": 1.02},
            "FrostCitadel": {"exposure": -0.01, "contrast": 1.08, "saturation": 0.88, "temperature": -0.20, "tint": 0.04, "lift": 0.0, "gamma": 0.98, "gain": 1.03},
            "EmeraldMeadow": {"exposure": 0.04, "contrast": 1.03, "saturation": 1.08, "temperature": -0.02, "tint": 0.08, "lift": 0.0, "gamma": 1.02, "gain": 1.04},
            "AbyssalVoid": {"exposure": -0.36, "contrast": 1.24, "saturation": 0.96, "temperature": -0.10, "tint": -0.02, "lift": -0.01, "gamma": 1.10, "gain": 1.02},
        }[recipe_name]
        self._values.update(preset)
        self._split_controls = dict(_AGX_SPLIT_CONTROLS.get(recipe_name, {}))
        for band in ("shadow", "midtone", "highlight"):
            color = self._split_controls.get(f"{band}_tint", (0.0, 0.0, 0.0))
            self._tonal_colors[band] = tuple(color)  # type: ignore[assignment]
            self.color_wheels[band].set_color(color)
        for key, value in preset.items():
            slider = self.sliders[key]
            slider.blockSignals(True)
            try:
                slider.setValue(round(value * 100))
            finally:
                slider.blockSignals(False)
        builtin = _call_baker("get_builtin_lut_rgba", name)
        builtin_bytes = _coerce_baker_lut(builtin)
        if builtin_bytes is not None:
            self._custom_lut = builtin_bytes
        else:
            self._custom_lut = None
        self.preset_combo.blockSignals(True)
        try:
            if self.preset_combo.findText(name) < 0:
                self.preset_combo.addItem(name)
            self.preset_combo.setCurrentText(name)
        finally:
            self.preset_combo.blockSignals(False)
        self._controls_changed()
        return self.current_lut_bytes()

    def load_biome_lut(self, preset_id: str) -> bytes:
        """Load one of the six Diablo 4 biome shortcuts by id or LUT name."""
        preset_text = preset_id if isinstance(preset_id, str) else ""
        if not preset_text:
            return self.apply_preset("Identity")
        name = preset_text if preset_text.startswith("Diablo4_") else f"Diablo4_{preset_text}"
        return self.apply_preset(name)

    def tonal_controls(self) -> Dict[str, Tuple[float, float, float]]:
        """Return the three color-wheel tints as JSON-safe tuples."""
        return {key: tuple(value) for key, value in self._tonal_colors.items()}

    def load_cube_text(self, text: str) -> bool:
        if not isinstance(text, str):
            return False
        parsed = _call_baker("parse_cube_text", text)
        raw = _coerce_baker_lut(parsed)
        if raw is None:
            parsed = _call_baker("parse_cube_file", text)
            raw = _coerce_baker_lut(parsed)
        if raw is None:
            raw = _parse_cube_fallback(text)
        if raw is None or len(raw) != _LUT_SIZE:
            return False
        self._custom_lut = raw
        self._preset_name = "Custom"
        self._split_controls = {}
        self._controls_changed()
        return True

    def export_current_cube_text(self) -> str:
        raw = self.current_lut_bytes()
        grid = _call_baker("unpack_lut_256x16_rgba", raw)
        exported = _call_baker("export_cube_text", grid or raw)
        if isinstance(exported, str) and exported:
            return exported
        lines = ["# War3PyStudio LUT", "LUT_3D_SIZE 16", "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
        for blue in range(16):
            for green in range(16):
                for red in range(16):
                    index = (green * 16 * 16 + blue * 16 + red) * 4
                    lines.append("{:.10f} {:.10f} {:.10f}".format(
                        raw[index] / 255.0, raw[index + 1] / 255.0, raw[index + 2] / 255.0))
        return "\n".join(lines) + "\n"

    def push_to_bridge(self) -> dict:
        encoded = base64.b64encode(self.current_lut_bytes()).decode("ascii")
        result = {"command": "render.set_custom_lut_rgba", "rgba_b64": encoded, "strength": 1.0}
        fn = getattr(self.bridge, "send_command", None) if self.bridge is not None else None
        connected = getattr(self.bridge, "connected", True) if self.bridge is not None else False
        if callable(connected):
            try:
                connected = connected()
            except Exception:
                connected = False
        if callable(fn) and bool(connected):
            try:
                fn("render.set_custom_lut_rgba", {"rgba_b64": encoded, "strength": 1.0})
            except TypeError:
                try:
                    fn(result)
                except Exception:
                    pass
            except Exception:
                pass
        self.lut_pushed.emit(result)
        return result

    def _import_cube(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import .cube", "", "Cube LUT (*.cube)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
            self.load_cube_text(text)
        except (OSError, UnicodeError, ValueError):
            return

    def _export_cube(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export .cube", "lut.cube", "Cube LUT (*.cube)")
        if not path:
            return
        try:
            cube_text = self.export_current_cube_text()
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(cube_text)
        except (OSError, UnicodeError, ValueError):
            return

