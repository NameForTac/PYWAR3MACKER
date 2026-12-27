"""Visual 3D LUT and colour-grading workshop for War3PyStudio.

The widget deliberately keeps the baker dependency optional.  This makes the
editor useful while the core baker is being developed and also keeps preview
and import/export behaviour deterministic in a headless Qt test process.
"""

from __future__ import annotations

import base64
from functools import lru_cache
import math
import weakref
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


_LUT_DIM = 16
_LUT_DIM_32 = 32
_LUT_SIZE = _LUT_DIM * _LUT_DIM * _LUT_DIM * 4
_LUT_SIZE_32 = _LUT_DIM_32 * _LUT_DIM_32 * _LUT_DIM_32 * 4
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
_DIABLO4_32_PRESETS = (
    "Diablo4_FracturedPeaks",
    "Diablo4_ScosglenWetStorm",
    "Diablo4_DarkCathedral",
    "Diablo4_ScorchedAsh",
    "Diablo4_DarkSanctuaryPY0001",
)
_PRESETS = _PRESETS + _BIOME_LUT_PRESETS + _DIABLO4_32_PRESETS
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
_PRESET_LABELS_ZH.update({name: f"Diablo IV AgX 32³ / {name[8:]}" for name in _DIABLO4_32_PRESETS})
_DIABLO4_32_PRESET_KEYS = {
    "Diablo4_FracturedPeaks": "fractured_peaks",
    "Diablo4_Scosglen": "scosglen_wet_storm",
    "Diablo4_ScosglenWetStorm": "scosglen_wet_storm",
    "Diablo4_DarkCathedral": "dark_cathedral",
    "Diablo4_BloodMoonAbyss": "scorched_ash",
    "Diablo4_ScorchedAsh": "scorched_ash",
    "Diablo4_DarkSanctuaryPY0001": "dark_sanctuary_py0001",
}
_DIABLO4_32_PRESET_LOOKUP = {key.lower(): value for key, value in _DIABLO4_32_PRESET_KEYS.items()}
_DIABLO4_32_RECIPE_NAMES = {
    "fractured_peaks": "FrostCitadel",
    "scosglen_wet_storm": "EmeraldMeadow",
    "dark_cathedral": "DarkSanctuary",
    "scorched_ash": "EmberDusk",
    "dark_sanctuary_py0001": "DarkSanctuary",
}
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


def _normalise_rgba(value: Any, expected_size: Optional[int] = None) -> Optional[bytes]:
    expected = _LUT_SIZE if expected_size is None else int(expected_size)
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        if len(raw) == expected:
            return raw
        return None
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        try:
            raw = bytes(max(0, min(255, int(float(v)))) for v in value)
        except (TypeError, ValueError, OverflowError):
            return None
        return raw if len(raw) == expected else None
    return None


def _coerce_baker_lut(value: Any, lut_dim: int = _LUT_DIM) -> Optional[bytes]:
    expected_size = int(lut_dim) ** 3 * 4
    raw = _normalise_rgba(value, expected_size)
    if raw is not None:
        return raw
    if value is None:
        return None
    resampled = _call_baker("resample_lut_3d", value, lut_dim)
    if resampled is None:
        resampled = _call_baker("resample_lut_3d_to_32" if lut_dim == _LUT_DIM_32 else "resample_lut_3d_to_16", value)
    packed = _call_baker("pack_lut_strip_rgba", resampled, lut_dim)
    if packed is None:
        packed = _call_baker("pack_lut_1024x32_rgba" if lut_dim == _LUT_DIM_32 else "pack_lut_256x16_rgba", resampled)
    return _normalise_rgba(packed, expected_size) or _normalise_rgba(resampled, expected_size)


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
    lut_dim = _LUT_DIM_32 if len(raw) == _LUT_SIZE_32 else _LUT_DIM
    last = lut_dim - 1
    coords = tuple(component * last for component in safe_rgb)
    base = tuple(min(last, int(math.floor(component))) for component in coords)
    upper = tuple(min(last, value + 1) for value in base)
    fraction = tuple(coords[index] - base[index] for index in range(3))

    def sample(red: int, green: int, blue: int, channel: int) -> float:
        offset = (green * lut_dim * lut_dim + blue * lut_dim + red) * 4 + channel
        return raw[offset] / 255.0

    values: List[float] = []
    for channel in range(3):
        c000 = sample(base[0], base[1], base[2], channel)
        c100 = sample(upper[0], base[1], base[2], channel)
        c010 = sample(base[0], upper[1], base[2], channel)
        c110 = sample(upper[0], upper[1], base[2], channel)
        c001 = sample(base[0], base[1], upper[2], channel)
        c101 = sample(upper[0], base[1], upper[2], channel)
        c011 = sample(base[0], upper[1], upper[2], channel)
        c111 = sample(upper[0], upper[1], upper[2], channel)
        x00 = c000 + (c100 - c000) * fraction[0]
        x10 = c010 + (c110 - c010) * fraction[0]
        x01 = c001 + (c101 - c001) * fraction[0]
        x11 = c011 + (c111 - c011) * fraction[0]
        values.append((x00 + (x10 - x00) * fraction[1]) * (1.0 - fraction[2]) + (x01 + (x11 - x01) * fraction[1]) * fraction[2])
    return tuple(_byte(value * 255.0) for value in values)  # type: ignore[return-value]


def _identity_lut(lut_dim: int = _LUT_DIM) -> bytes:
    dim = int(lut_dim)
    out = bytearray(dim ** 3 * 4)
    denominator = float(dim - 1)
    for blue in range(dim):
        for green in range(dim):
            for red in range(dim):
                i = (green * dim * dim + blue * dim + red) * 4
                out[i : i + 4] = bytes((_byte(red / denominator * 255.0), _byte(green / denominator * 255.0), _byte(blue / denominator * 255.0), 255))
    return bytes(out)


@lru_cache(maxsize=2)
def _cached_identity_lut(lut_dim: int) -> bytes:
    return _identity_lut(lut_dim)


def _fallback_parametric(
    values: Dict[str, float], preset: str, lut_dim: int = _LUT_DIM,
    split_controls: Optional[Mapping[str, Any]] = None,
) -> bytes:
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
    dim = int(lut_dim)
    out = bytearray(dim ** 3 * 4)
    exposure_scale = 2.0 ** p["exposure"]
    denominator = float(dim - 1)
    controls = split_controls or {}
    shadow = tuple(_finite(v, 0.0, -1.0, 1.0) for v in controls.get("shadow_tint", (0.0, 0.0, 0.0)))
    midtone = tuple(_finite(v, 0.0, -1.0, 1.0) for v in controls.get("midtone_tint", (0.0, 0.0, 0.0)))
    highlight = tuple(_finite(v, 0.0, -1.0, 1.0) for v in controls.get("highlight_tint", (0.0, 0.0, 0.0)))
    for blue in range(dim):
        for green in range(dim):
            for red in range(dim):
                i = (green * dim * dim + blue * dim + red) * 4
                rgb = [red / denominator, green / denominator, blue / denominator]
                rgb = [((c - 0.5) * p["contrast"] + 0.5) * exposure_scale for c in rgb]
                rgb[0] += p["temperature"] * 0.18 + p["tint"] * 0.04
                rgb[1] += p["tint"] * 0.10
                rgb[2] -= p["temperature"] * 0.18 + p["tint"] * 0.04
                lum = rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722
                rgb = [lum + (c - lum) * p["saturation"] for c in rgb]
                shadow_weight = max(0.0, min(1.0, 1.0 - lum / 0.45))
                highlight_weight = max(0.0, min(1.0, (lum - 0.55) / 0.45))
                midtone_weight = max(0.0, 1.0 - shadow_weight - highlight_weight)
                rgb = [
                    channel + shadow[index] * shadow_weight + midtone[index] * midtone_weight + highlight[index] * highlight_weight
                    for index, channel in enumerate(rgb)
                ]
                rgb = [(max(0.0, c + p["lift"]) ** (1.0 / max(0.1, p["gamma"]))) * p["gain"] for c in rgb]
                if values.get("fow_guard", 0.0):
                    rgb = [max(0.015, c) for c in rgb]
                out[i : i + 4] = bytes(_byte(c * 255.0) for c in (*rgb, 1.0))
    return bytes(out)


def _parse_cube_fallback(text: str, lut_dim: int = _LUT_DIM) -> Optional[bytes]:
    if not isinstance(text, str) or not text.strip():
        return None
    if text.startswith("\ufeff"):
        text = text[1:]
    size: Optional[int] = None
    values: List[Tuple[float, float, float]] = []
    domain_min = (0.0, 0.0, 0.0)
    domain_max = (1.0, 1.0, 1.0)
    seen_size = False
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        directive = parts[0].upper()
        if directive == "TITLE":
            if len(parts) < 2:
                return None
            continue
        if directive == "LUT_1D_SIZE":
            return None
        if directive == "LUT_3D_SIZE":
            if seen_size or len(parts) != 2 or not parts[1].isdigit():
                return None
            try:
                size = int(parts[1])
            except (TypeError, ValueError, OverflowError):
                return None
            if size < 2 or size > 65:
                return None
            seen_size = True
            continue
        if directive in ("DOMAIN_MIN", "DOMAIN_MAX"):
            if len(parts) != 4:
                return None
            try:
                triplet = tuple(float(parts[index]) for index in range(1, 4))
            except (TypeError, ValueError, OverflowError):
                return None
            if not all(math.isfinite(v) for v in triplet):
                return None
            if directive == "DOMAIN_MIN":
                domain_min = triplet  # type: ignore[assignment]
            else:
                domain_max = triplet  # type: ignore[assignment]
            continue
        if len(parts) != 3 or size is None:
            return None
        try:
            triplet = tuple(float(parts[index]) for index in range(3))
        except (TypeError, ValueError, OverflowError):
            return None
        if not all(math.isfinite(v) for v in triplet):
            return None
        values.append(triplet)  # type: ignore[arg-type]
    if size is None or len(values) != size ** 3:
        return None
    if any(lo >= hi for lo, hi in zip(domain_min, domain_max)):
        return None
    dim = int(lut_dim)
    out = bytearray(dim ** 3 * 4)
    denominator = float(dim - 1)
    def coordinate(value: float, index: int) -> float:
        lo, hi = domain_min[index], domain_max[index]
        if value <= lo:
            return 0.0
        if value >= hi:
            return 1.0
        return max(0.0, min(1.0, (value - lo) / (hi - lo)))
    for blue in range(dim):
        bz = coordinate(blue / denominator, 2) * (size - 1)
        z0, z1, fz = min(size - 1, int(bz)), min(size - 1, int(bz) + 1), bz - int(bz)
        for green in range(dim):
            gy = coordinate(green / denominator, 1) * (size - 1)
            y0, y1, fy = min(size - 1, int(gy)), min(size - 1, int(gy) + 1), gy - int(gy)
            for red in range(dim):
                i = (green * dim * dim + blue * dim + red) * 4
                rx = coordinate(red / denominator, 0) * (size - 1)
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


def _resample_raw_lut(raw: bytes, source_dim: int, target_dim: int) -> Optional[bytes]:
    """Resize an in-memory strip when the editor dimension is changed."""
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        return None
    source_size = int(source_dim) ** 3 * 4
    if len(raw) != source_size or source_dim < 2 or target_dim < 2:
        return None
    data = bytes(raw)
    source_width = int(source_dim) * int(source_dim)
    output = bytearray(int(target_dim) ** 3 * 4)
    source_last = float(source_dim - 1)
    target_last = float(target_dim - 1)

    def sample(red: int, green: int, blue: int, channel: int) -> float:
        offset = (green * source_width + blue * source_dim + red) * 4 + channel
        return data[offset] / 255.0

    for blue in range(target_dim):
        bz = blue / target_last * source_last
        z0, z1 = min(source_dim - 1, int(bz)), min(source_dim - 1, int(bz) + 1)
        fz = bz - int(bz)
        for green in range(target_dim):
            gy = green / target_last * source_last
            y0, y1 = min(source_dim - 1, int(gy)), min(source_dim - 1, int(gy) + 1)
            fy = gy - int(gy)
            for red in range(target_dim):
                rx = red / target_last * source_last
                x0, x1 = min(source_dim - 1, int(rx)), min(source_dim - 1, int(rx) + 1)
                fx = rx - int(rx)
                offset = (green * target_dim * target_dim + blue * target_dim + red) * 4
                for channel in range(3):
                    c000 = sample(x0, y0, z0, channel); c100 = sample(x1, y0, z0, channel)
                    c010 = sample(x0, y1, z0, channel); c110 = sample(x1, y1, z0, channel)
                    c001 = sample(x0, y0, z1, channel); c101 = sample(x1, y0, z1, channel)
                    c011 = sample(x0, y1, z1, channel); c111 = sample(x1, y1, z1, channel)
                    c00 = c000 + (c100 - c000) * fx; c10 = c010 + (c110 - c010) * fx
                    c01 = c001 + (c101 - c001) * fx; c11 = c011 + (c111 - c011) * fx
                    value = (c00 + (c10 - c00) * fy) * (1.0 - fz) + (c01 + (c11 - c01) * fy) * fz
                    output[offset + channel] = _byte(value * 255.0)
                output[offset + 3] = 255
    return bytes(output)


class _LutStripPreview(QWidget):
    def __init__(self, owner: "QtLutEditorWidget") -> None:
        super().__init__(owner)
        self._owner_ref = weakref.ref(owner)
        self.setMinimumHeight(42)

    def paintEvent(self, event: Any) -> None:
        del event
        owner = self._owner_ref()
        if owner is None:
            return
        painter = QPainter(self)
        width, height = max(1, self.width()), max(1, self.height())
        data = owner.current_lut_bytes()
        texel_count = max(1, len(data) // 4)
        for x in range(width):
            index = min(texel_count - 1, int(x / width * texel_count)) * 4
            color = QColor(data[index], data[index + 1], data[index + 2], data[index + 3])
            painter.fillRect(x, 0, 1, height, color)
        painter.setPen(QPen(QColor("#FFFFFF"), 1))
        painter.drawRect(0, 0, width - 1, height - 1)
        is_active = getattr(painter, "isActive", None)
        if callable(is_active) and is_active():
            painter.end()


class _SwatchPreview(QWidget):
    def __init__(self, owner: "QtLutEditorWidget") -> None:
        super().__init__(owner)
        self._owner_ref = weakref.ref(owner)
        self.setMinimumHeight(100)

    def paintEvent(self, event: Any) -> None:
        del event
        owner = self._owner_ref()
        if owner is None:
            return
        painter = QPainter(self)
        width, height = max(2, self.width()), max(1, self.height())
        split = width // 2
        before = ((0.20, 0.38, 0.16), (0.48, 0.34, 0.18), (0.72, 0.70, 0.58), (0.16, 0.23, 0.40))
        data = owner.current_lut_bytes()
        for side, samples in ((0, before), (1, before)):
            left, right = (0, split) if side == 0 else (split, width)
            for row, sample in enumerate(samples):
                rgb = tuple(_byte(v * 255.0) for v in sample)
                if side:
                    rgb = _apply_sample(data, sample)
                painter.fillRect(left, row * height // 4, right - left, (row + 1) * height // 4, QColor(*rgb))
        painter.setPen(QPen(QColor("#FFFFFF"), 2))
        painter.drawLine(split, 0, split, height)
        is_active = getattr(painter, "isActive", None)
        if callable(is_active) and is_active():
            painter.end()


class _CurvePreview(QWidget):
    """Small live transfer-curve view for the current LUT."""

    def __init__(self, owner: "QtLutEditorWidget") -> None:
        super().__init__(owner)
        self._owner_ref = weakref.ref(owner)
        self.setMinimumHeight(90)

    def paintEvent(self, event: Any) -> None:
        del event
        owner = self._owner_ref()
        if owner is None:
            return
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
        data = owner.current_lut_bytes()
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
        is_active = getattr(painter, "isActive", None)
        if callable(is_active) and is_active():
            painter.end()


class _ColorWheelPreview(QWidget):
    def __init__(self, owner: "_ColorWheelControl") -> None:
        super().__init__(owner)
        self._owner_ref = weakref.ref(owner)
        self.setMinimumHeight(42)

    def paintEvent(self, event: Any) -> None:
        del event
        owner = self._owner_ref()
        if owner is None:
            return
        painter = QPainter(self)
        width, height = max(2, self.width()), max(2, self.height())
        red, green, blue = owner.color()
        color = QColor(_byte((red + 1.0) * 127.5), _byte((green + 1.0) * 127.5), _byte((blue + 1.0) * 127.5))
        painter.fillRect(0, 0, width, height, color)
        painter.setPen(QPen(QColor("#ffffff"), 1))
        painter.drawEllipse(2, 2, width - 4, height - 4)
        painter.drawLine(width // 2, 2, width // 2, height - 2)
        painter.drawLine(2, height // 2, width - 2, height // 2)
        is_active = getattr(painter, "isActive", None)
        if callable(is_active) and is_active():
            painter.end()


class _ColorWheelControl(QWidget):
    """Compact RGB-tint wheel used by each tonal range."""

    color_changed = Signal()

    def __init__(self, title: str, owner: "QtLutEditorWidget") -> None:
        super().__init__(owner)
        self.title = title
        self.sliders: Dict[str, QSlider] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        self.preview = _ColorWheelPreview(self)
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

class _HistogramPreview(QWidget):
    """Before/after luminance histogram for quick clipping comparisons."""

    def __init__(self, owner: "QtLutEditorWidget") -> None:
        super().__init__(owner)
        self._owner_ref = weakref.ref(owner)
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
        owner = self._owner_ref()
        if owner is None:
            return
        painter = QPainter(self)
        width, height = max(2, self.width()), max(2, self.height())
        painter.fillRect(0, 0, width, height, QColor("#171a1f"))
        before = self._histogram(_cached_identity_lut(owner.lut_dim))
        after = self._histogram(owner.current_lut_bytes())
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
        is_active = getattr(painter, "isActive", None)
        if callable(is_active) and is_active():
            painter.end()


class QtLutEditorWidget(QWidget):
    """Interactive 16³ LUT editor with a live, synthetic terrain preview."""

    lut_pushed = Signal(dict)
    lut_changed = Signal(bytes)

    def __init__(
        self,
        bridge: Any = None,
        parent: Optional[QWidget] = None,
        lut_dim: int = _LUT_DIM,
    ) -> None:
        super().__init__(parent)
        if isinstance(lut_dim, bool) or not isinstance(lut_dim, int) or lut_dim not in (_LUT_DIM, _LUT_DIM_32):
            raise ValueError("lut_dim must be 16 or 32")
        self.bridge = bridge
        self._lut_dim = int(lut_dim)
        self._base_lut_dim = int(lut_dim)
        self._preset_name = "Identity"
        self._custom_lut: Optional[bytes] = None
        self._cached_lut_bytes: Optional[bytes] = None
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

    @property
    def lut_dim(self) -> int:
        return self._lut_dim

    def set_lut_dimension(self, lut_dim: int) -> bytes:
        if isinstance(lut_dim, bool) or not isinstance(lut_dim, int) or lut_dim not in (_LUT_DIM, _LUT_DIM_32):
            raise ValueError("lut_dim must be 16 or 32")
        target_dim = int(lut_dim)
        if target_dim == self._lut_dim:
            return self.current_lut_bytes()
        previous_dim = self._lut_dim
        previous_custom = self._custom_lut
        self._base_lut_dim = target_dim
        self._lut_dim = target_dim
        self._custom_lut = _resample_raw_lut(previous_custom, previous_dim, target_dim) if previous_custom is not None else None
        self._cached_lut_bytes = None
        self._controls_changed()
        return self.current_lut_bytes()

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
        self.reset_button.clicked.connect(self._reset_preset)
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
            wheel.setProperty("wheel_name", key)
            wheel.color_changed.connect(self._on_wheel_changed)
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
            slider.setProperty("lut_name", key)
            slider.valueChanged.connect(self._on_slider_changed)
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
        self._cached_lut_bytes = None
        self._controls_changed()

    def _on_slider_changed(self, raw: int) -> None:
        slider = self.sender()
        name = slider.property("lut_name") if slider is not None else None
        if isinstance(name, str) and name in self._ranges:
            self._slider_changed(name, raw)

    def _wheel_changed(self, name: str) -> None:
        color = self.color_wheels[name].color()
        self._tonal_colors[name] = color
        self._split_controls[f"{name}_tint"] = color
        self._custom_lut = None
        self._cached_lut_bytes = None
        self._controls_changed()

    def _on_wheel_changed(self) -> None:
        wheel = self.sender()
        name = wheel.property("wheel_name") if wheel is not None else None
        if isinstance(name, str) and name in self.color_wheels:
            self._wheel_changed(name)

    def _reset_preset(self) -> None:
        self.apply_preset("Identity")

    def _controls_changed(self, *_args: Any) -> None:
        lut_bytes = self.current_lut_bytes()
        self.curve_preview.update()
        self.strip_preview.update()
        self.swatch_preview.update()
        self.histogram_preview.update()
        self.lut_changed.emit(lut_bytes)

    def _guard_changed(self, *_args: Any) -> None:
        self._custom_lut = None
        self._cached_lut_bytes = None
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
        result = _call_baker("generate_parametric_lut_rgba", dim=self._lut_dim, **baker_values)
        normal = _coerce_baker_lut(result, self._lut_dim)
        if normal is None:
            result = _call_baker("generate_parametric_lut_rgba", values)
            normal = _coerce_baker_lut(result, self._lut_dim)
        if normal is None:
            legacy_values = {key: value for key, value in baker_values.items() if key != "fow_guard"}
            result = _call_baker("generate_parametric_lut_rgba", **legacy_values)
            normal = _coerce_baker_lut(result, self._lut_dim)
        return normal or _fallback_parametric(values, self._preset_name, self._lut_dim, self._split_controls)

    def current_lut_bytes(self) -> bytes:
        if self._cached_lut_bytes is not None:
            return self._cached_lut_bytes
        result = self._generate()
        expected_size = self._lut_dim ** 3 * 4
        self._cached_lut_bytes = result if len(result) == expected_size else _cached_identity_lut(self._lut_dim)
        return self._cached_lut_bytes

    def apply_preset(self, name: str) -> bytes:
        if not isinstance(name, str) or not name:
            name = "Identity"
        x64_key = _DIABLO4_32_PRESET_LOOKUP.get(name.lower())
        if x64_key is not None:
            self._lut_dim = _LUT_DIM_32
        else:
            self._lut_dim = self._base_lut_dim
        if name.startswith("Diablo4_"):
            library = globals().get("_render_preset_library")
            aliases = getattr(library, "BIOME_PRESET_ALIASES", {}) if library is not None else {}
            biome_id = name[len("Diablo4_"):]
            if isinstance(aliases, Mapping):
                name = f"Diablo4_{aliases.get(biome_id, biome_id)}"
        if name.startswith("Diablo4_") and x64_key is None and name[8:] not in _BIOME_IDS:
            name = "Identity"
        if name not in _PRESETS and x64_key is None and not str(name).startswith("Diablo4_"):
            name = "Identity"
        self._preset_name = name
        recipe_name = name
        if x64_key is not None:
            recipe_name = _DIABLO4_32_RECIPE_NAMES[x64_key]
        elif name.startswith("Diablo4_"):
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
        if x64_key is not None:
            builtin = _call_baker("bake_diablo4_agx_lut_rgba", x64_key, dim=_LUT_DIM_32)
            if builtin is None:
                builtin = _call_baker("get_renderer_x64_lut_rgba", x64_key, dim=_LUT_DIM_32)
        elif name.startswith("Diablo4_") and name[8:] in _BIOME_IDS:
            builtin = _call_baker("bake_biome_lut_rgba", name[8:], dim=self._lut_dim)
        else:
            builtin = _call_baker("get_builtin_lut_rgba", name, dim=self._lut_dim)
        builtin_bytes = _coerce_baker_lut(builtin, self._lut_dim)
        if builtin_bytes is not None:
            self._custom_lut = builtin_bytes
        else:
            self._custom_lut = None
        self._cached_lut_bytes = None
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
        raw = _coerce_baker_lut(parsed, self._lut_dim)
        if raw is None:
            raw = _parse_cube_fallback(text, self._lut_dim)
        if raw is None or len(raw) != self._lut_dim ** 3 * 4:
            return False
        self._custom_lut = raw
        self._preset_name = "Custom"
        self._split_controls = {}
        self._values.update(self._preset_values("Identity"))
        for band in ("shadow", "midtone", "highlight"):
            self._tonal_colors[band] = (0.0, 0.0, 0.0)
            self.color_wheels[band].set_color((0.0, 0.0, 0.0))
        for key, value in self._values.items():
            slider = self.sliders[key]
            slider.blockSignals(True)
            try:
                slider.setValue(round(value * 100))
            finally:
                slider.blockSignals(False)
        self._cached_lut_bytes = None
        self.preset_combo.blockSignals(True)
        try:
            if self.preset_combo.findText("Custom") < 0:
                self.preset_combo.addItem("Custom")
            self.preset_combo.setCurrentText("Custom")
        finally:
            self.preset_combo.blockSignals(False)
        self._controls_changed()
        return True

    def export_current_cube_text(self) -> str:
        raw = self.current_lut_bytes()
        grid = _call_baker("unpack_lut_strip_rgba", raw, self._lut_dim)
        if grid is None:
            grid = _call_baker("unpack_lut_1024x32_rgba" if self._lut_dim == _LUT_DIM_32 else "unpack_lut_256x16_rgba", raw)
        exported = _call_baker("export_cube_text", grid or raw, dim=self._lut_dim)
        if isinstance(exported, str) and exported:
            return exported
        dim = self._lut_dim
        lines = ["# War3PyStudio LUT", f"LUT_3D_SIZE {dim}", "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
        for blue in range(dim):
            for green in range(dim):
                for red in range(dim):
                    index = (green * dim * dim + blue * dim + red) * 4
                    lines.append("{:.10f} {:.10f} {:.10f}".format(
                        raw[index] / 255.0, raw[index + 1] / 255.0, raw[index + 2] / 255.0))
        return "\n".join(lines) + "\n"

    def push_to_bridge(self) -> dict:
        raw = self.current_lut_bytes()
        encoded = base64.b64encode(raw).decode("ascii")
        strip_width = self._lut_dim * self._lut_dim
        result = {"command": "render.set_custom_lut_rgba", "rgba_b64": encoded, "strength": 1.0}
        if self._lut_dim == _LUT_DIM_32:
            result.update({"lut_dim": self._lut_dim, "width": strip_width, "height": self._lut_dim})
        fn = getattr(self.bridge, "send_command", None) if self.bridge is not None else None
        connected = getattr(self.bridge, "connected", True) if self.bridge is not None else False
        if callable(connected):
            try:
                connected = connected()
            except Exception:
                connected = False
        if callable(fn) and bool(connected):
            try:
                params = {"rgba_b64": encoded, "strength": 1.0}
                if self._lut_dim == _LUT_DIM_32:
                    params.update({"lut_dim": self._lut_dim, "width": strip_width, "height": self._lut_dim})
                fn("render.set_custom_lut_rgba", params)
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

