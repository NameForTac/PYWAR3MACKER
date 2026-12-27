"""Adobe .cube LUT parsing, grading, resampling, and War3 strip export."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import struct
from typing import Any, List, Mapping, Optional, Sequence, Tuple, Union
import zlib


LUT_DIM = 16
LUT_STRIP_WIDTH = 256
LUT_STRIP_HEIGHT = 16
LUT_RGBA_BYTES = LUT_STRIP_WIDTH * LUT_STRIP_HEIGHT * 4
_GRID_VALUES = LUT_DIM * LUT_DIM * LUT_DIM
LUT_SIZE = LUT_DIM

# renderer_x64's PostProcessStack accepts a higher-resolution RGBA strip in
# the same R-fastest, G-row, B-slice layout as the legacy D3D9 strip.
LUT_DIM_32 = 32
LUT_STRIP_WIDTH_32 = LUT_DIM_32 * LUT_DIM_32
LUT_STRIP_HEIGHT_32 = LUT_DIM_32
LUT_RGBA_BYTES_32 = LUT_STRIP_WIDTH_32 * LUT_STRIP_HEIGHT_32 * 4
LUT_32_DIM = LUT_DIM_32
LUT_32_STRIP_WIDTH = LUT_STRIP_WIDTH_32
LUT_32_STRIP_HEIGHT = LUT_STRIP_HEIGHT_32
LUT_32_RGBA_BYTES = LUT_RGBA_BYTES_32


def _validate_dim(dim: Any) -> int:
    if isinstance(dim, bool) or not isinstance(dim, int) or not 2 <= dim <= 65:
        raise ValueError("LUT dimension must be an integer between 2 and 65")
    return dim


def _resolve_dim(dim: int, size: Optional[int]) -> int:
    return _validate_dim(dim if size is None else size)


def _strip_dimensions(dim: Any) -> Tuple[int, int, int]:
    size = _validate_dim(dim)
    return size, size * size, size * size * size * 4


def _infer_dim_from_rgba_length(length: int) -> int:
    if isinstance(length, bool) or not isinstance(length, int) or length <= 0 or length % 4:
        raise ValueError("RGBA strip length must be a positive multiple of four")
    texel_count = length // 4
    low, high = 2, 65
    while low <= high:
        candidate = (low + high) // 2
        cube = candidate * candidate * candidate
        if cube == texel_count:
            return candidate
        if cube < texel_count:
            low = candidate + 1
        else:
            high = candidate - 1
    raise ValueError("RGBA strip length must be exactly dim^3*4 for a dimension between 2 and 65")


def _strip_comment(line: str) -> str:
    quoted = False
    escaped = False
    for index, character in enumerate(line):
        if character == '"' and not escaped:
            quoted = not quoted
        elif character == "#" and not quoted:
            return line[:index]
        if character == "\\":
            escaped = not escaped
        else:
            escaped = False
    return line


def _decode_title(value: str) -> str:
    decoded: List[str] = []
    index = 0
    while index < len(value):
        if value[index] == "\\" and index + 1 < len(value) and value[index + 1] in ('"', "\\"):
            decoded.append(value[index + 1])
            index += 2
        else:
            decoded.append(value[index])
            index += 1
    return "".join(decoded)


@dataclass(frozen=True)
class CubeLutData:
    title: str
    size: int
    domain_min: Tuple[float, float, float]
    domain_max: Tuple[float, float, float]
    table: List[Tuple[float, float, float]]


def _finite(value: Any, label: str) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{label} must be finite") from exc
    if not math.isfinite(numeric):
        raise ValueError(f"{label} must be finite")
    return numeric


def _parse_triplet(parts: Sequence[str], label: str) -> Tuple[float, float, float]:
    if len(parts) != 3:
        raise ValueError(f"{label} requires three numbers")
    try:
        values = tuple(_finite(part, label) for part in parts)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"invalid {label}") from exc
    return values  # type: ignore[return-value]


def parse_cube_text(text: str) -> CubeLutData:
    """Parse a 3D Adobe .cube document into R-fastest table order."""
    if not isinstance(text, str):
        raise TypeError("text must be str")
    if text.startswith("\ufeff"):
        text = text[1:]
    title = ""
    size = None
    domain_min = (0.0, 0.0, 0.0)
    domain_max = (1.0, 1.0, 1.0)
    rows: List[Tuple[float, float, float]] = []

    seen_domain_min = False
    seen_domain_max = False
    seen_title = False
    for line_number, raw_line in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw_line).strip()
        if not line:
            continue
        upper = line.upper()
        if upper == "TITLE" or (upper.startswith("TITLE") and len(upper) > 5 and upper[5].isspace()):
            if seen_title:
                raise ValueError("duplicate TITLE")
            seen_title = True
            rest = line[5:].strip()
            if not rest:
                raise ValueError(f"line {line_number}: empty TITLE")
            if rest.startswith('"') and (len(rest) < 2 or not rest.endswith('"')):
                raise ValueError(f"line {line_number}: malformed TITLE")
            if len(rest) >= 2 and rest[0] == rest[-1] == '"':
                title = _decode_title(rest[1:-1])
            else:
                title = rest
            continue
        parts = line.split()
        directive = parts[0].upper()
        if directive == "LUT_1D_SIZE":
            raise ValueError("1D LUTs are not supported")
        if directive == "LUT_3D_SIZE":
            if size is not None or len(parts) != 2:
                raise ValueError(f"line {line_number}: malformed LUT_3D_SIZE")
            if not parts[1] or not all("0" <= character <= "9" for character in parts[1]):
                raise ValueError(f"line {line_number}: invalid LUT_3D_SIZE")
            try:
                parsed_size = int(parts[1], 10)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"line {line_number}: invalid LUT_3D_SIZE") from exc
            if not 2 <= parsed_size <= 65:
                raise ValueError("LUT_3D_SIZE must be between 2 and 65")
            size = parsed_size
            continue
        if directive in ("DOMAIN_MIN", "DOMAIN_MAX"):
            if directive == "DOMAIN_MIN" and seen_domain_min:
                raise ValueError("duplicate DOMAIN_MIN")
            if directive == "DOMAIN_MAX" and seen_domain_max:
                raise ValueError("duplicate DOMAIN_MAX")
            value = _parse_triplet(parts[1:], directive)
            if directive == "DOMAIN_MIN":
                domain_min = value
                seen_domain_min = True
            else:
                domain_max = value
                seen_domain_max = True
            continue
        if directive in {"TITLE", "LUT_3D_SIZE", "DOMAIN_MIN", "DOMAIN_MAX"}:
            raise ValueError(f"line {line_number}: malformed directive")
        if len(parts) != 3:
            raise ValueError(f"line {line_number}: expected RGB triplet")
        try:
            float(parts[0])
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"line {line_number}: unknown directive") from exc
        if size is None:
            raise ValueError(f"line {line_number}: LUT_3D_SIZE must precede table data")
        rows.append(_parse_triplet(parts, "table row"))

    if size is None:
        raise ValueError("missing LUT_3D_SIZE")
    expected = size * size * size
    if len(rows) != expected:
        raise ValueError(f"expected {expected} table rows, got {len(rows)}")
    if any(lo >= hi for lo, hi in zip(domain_min, domain_max)):
        raise ValueError("DOMAIN_MIN must be less than DOMAIN_MAX")
    return CubeLutData(title, size, domain_min, domain_max, rows)


def parse_cube_file(path: Union[str, Path]) -> CubeLutData:
    return parse_cube_text(Path(path).read_text(encoding="utf-8-sig"))


def _clamp01(value: Any) -> float:
    numeric = _finite(value, "value")
    return 0.0 if numeric < 0.0 else 1.0 if numeric > 1.0 else numeric


def _source_index(r: int, g: int, b: int, size: int) -> int:
    return r + size * (g + size * b)


def _domain_coordinate(value: float, domain_min: float, domain_max: float) -> float:
    if value <= domain_min:
        return 0.0
    if value >= domain_max:
        return 1.0
    span = domain_max - domain_min
    if math.isfinite(span):
        return _clamp01((value - domain_min) / span)
    scale = max(abs(value), abs(domain_min), abs(domain_max), 1.0)
    scaled_min = domain_min / scale
    scaled_max = domain_max / scale
    scaled_span = scaled_max - scaled_min
    if not math.isfinite(scaled_span) or scaled_span <= 0.0:
        raise ValueError("invalid LUT domain")
    return _clamp01((value / scale - scaled_min) / scaled_span)


def resample_lut_3d(lut: CubeLutData, dim: int = LUT_DIM) -> List[Tuple[float, float, float]]:
    """Resample a parsed .cube LUT into a dimensioned Studio grid."""
    target_dim = _validate_dim(dim)
    if not isinstance(lut, CubeLutData) or not 2 <= lut.size <= 65:
        raise ValueError("invalid CubeLutData")
    try:
        table_length = len(lut.table)
        domain_min_length = len(lut.domain_min)
        domain_max_length = len(lut.domain_max)
    except TypeError as exc:
        raise ValueError("LUT table and domains must be sequences") from exc
    if table_length != lut.size ** 3:
        raise ValueError("LUT table length does not match size")
    if domain_min_length != 3 or domain_max_length != 3:
        raise ValueError("LUT domains must contain three values")
    normalised_table: List[Tuple[float, float, float]] = []
    for value in lut.table:
        try:
            if len(value) != 3:
                raise ValueError
            normalised_table.append(tuple(_clamp01(_finite(channel, "LUT table channel")) for channel in value))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("LUT table contains an invalid RGB value") from exc
    try:
        domain_min = tuple(_finite(value, "DOMAIN_MIN") for value in lut.domain_min)
        domain_max = tuple(_finite(value, "DOMAIN_MAX") for value in lut.domain_max)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid LUT domain") from exc
    if any(lo >= hi for lo, hi in zip(domain_min, domain_max)):
        raise ValueError("invalid LUT domain")
    n = lut.size
    result: List[Tuple[float, float, float]] = []
    for b16 in range(target_dim):
        bz = b16 / (target_dim - 1)
        pz = _domain_coordinate(bz, domain_min[2], domain_max[2]) * (n - 1)
        z0 = min(int(math.floor(pz)), n - 1)
        z1 = min(z0 + 1, n - 1)
        fz = pz - z0
        for g16 in range(target_dim):
            gy = g16 / (target_dim - 1)
            py = _domain_coordinate(gy, domain_min[1], domain_max[1]) * (n - 1)
            y0 = min(int(math.floor(py)), n - 1)
            y1 = min(y0 + 1, n - 1)
            fy = py - y0
            for r16 in range(target_dim):
                rx = r16 / (target_dim - 1)
                px = _domain_coordinate(rx, domain_min[0], domain_max[0]) * (n - 1)
                x0 = min(int(math.floor(px)), n - 1)
                x1 = min(x0 + 1, n - 1)
                fx = px - x0
                corners = []
                for bz_i in (z0, z1):
                    for gy_i in (y0, y1):
                        for rx_i in (x0, x1):
                            corners.append(normalised_table[_source_index(rx_i, gy_i, bz_i, n)])
                values = []
                for channel in range(3):
                    c000 = corners[0][channel]
                    c100 = corners[1][channel]
                    c010 = corners[2][channel]
                    c110 = corners[3][channel]
                    c001 = corners[4][channel]
                    c101 = corners[5][channel]
                    c011 = corners[6][channel]
                    c111 = corners[7][channel]
                    x00 = c000 + (c100 - c000) * fx
                    x10 = c010 + (c110 - c010) * fx
                    x01 = c001 + (c101 - c001) * fx
                    x11 = c011 + (c111 - c011) * fx
                    y0v = x00 + (x10 - x00) * fy
                    y1v = x01 + (x11 - x01) * fy
                    values.append(_clamp01(y0v + (y1v - y0v) * fz))
                result.append((values[0], values[1], values[2]))
    return result


def resample_lut_3d_to_16(lut: CubeLutData) -> List[Tuple[float, float, float]]:
    return resample_lut_3d(lut, LUT_DIM)


def resample_lut_3d_to_32(lut: CubeLutData) -> List[Tuple[float, float, float]]:
    return resample_lut_3d(lut, LUT_DIM_32)


def _validate_grid(grid: Sequence[Tuple[float, float, float]], dim: int = LUT_DIM) -> None:
    target_dim = _validate_dim(dim)
    expected_length = target_dim * target_dim * target_dim
    try:
        grid_length = len(grid)
    except TypeError as exc:
        raise ValueError("grid must contain RGB values") from exc
    if grid_length != expected_length:
        raise ValueError(f"grid must contain {expected_length} RGB values")
    for value in grid:
        try:
            if len(value) != 3:
                raise ValueError
            for channel in value:
                _finite(channel, "grid channel")
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("grid contains an invalid RGB value")


def pack_lut_strip_rgba(grid: Sequence[Tuple[float, float, float]], dim: int = LUT_DIM) -> bytes:
    target_dim, strip_width, rgba_bytes = _strip_dimensions(dim)
    _validate_grid(grid, target_dim)
    output = bytearray(rgba_bytes)
    index = 0
    for b in range(target_dim):
        for g in range(target_dim):
            for r in range(target_dim):
                red, green, blue = grid[index]
                offset = (g * strip_width + b * target_dim + r) * 4
                output[offset:offset + 4] = bytes(
                    (int(_clamp01(red) * 255.0 + 0.5),
                     int(_clamp01(green) * 255.0 + 0.5),
                     int(_clamp01(blue) * 255.0 + 0.5), 255)
                )
                index += 1
    return bytes(output)


def pack_lut_256x16_rgba(grid_16: Sequence[Tuple[float, float, float]]) -> bytes:
    return pack_lut_strip_rgba(grid_16, LUT_DIM)


def pack_lut_1024x32_rgba(grid_32: Sequence[Tuple[float, float, float]]) -> bytes:
    return pack_lut_strip_rgba(grid_32, LUT_DIM_32)


def unpack_lut_strip_rgba(rgba: bytes, dim: Optional[int] = None) -> List[Tuple[float, float, float]]:
    if not isinstance(rgba, (bytes, bytearray, memoryview)):
        raise ValueError("RGBA strip must be bytes-like")
    target_dim = _infer_dim_from_rgba_length(len(rgba)) if dim is None else _validate_dim(dim)
    _, strip_width, rgba_bytes = _strip_dimensions(target_dim)
    if len(rgba) != rgba_bytes:
        raise ValueError(f"RGBA strip must be exactly {rgba_bytes} bytes")
    data = bytes(rgba)
    result: List[Tuple[float, float, float]] = []
    for b in range(target_dim):
        for g in range(target_dim):
            for r in range(target_dim):
                offset = (g * strip_width + b * target_dim + r) * 4
                result.append((data[offset] / 255.0, data[offset + 1] / 255.0, data[offset + 2] / 255.0))
    return result


def unpack_lut_256x16_rgba(rgba: bytes) -> List[Tuple[float, float, float]]:
    return unpack_lut_strip_rgba(rgba, LUT_DIM)


def unpack_lut_1024x32_rgba(rgba: bytes) -> List[Tuple[float, float, float]]:
    return unpack_lut_strip_rgba(rgba, LUT_DIM_32)


def apply_lut_rgba_to_rgb(rgba: bytes, r: float, g: float, b: float) -> Tuple[float, float, float]:
    if not isinstance(rgba, (bytes, bytearray, memoryview)):
        raise ValueError("RGBA strip must be bytes-like")
    target_dim = _infer_dim_from_rgba_length(len(rgba))
    _, strip_width, rgba_bytes = _strip_dimensions(target_dim)
    if len(rgba) != rgba_bytes:
        raise ValueError(f"RGBA strip must be exactly {rgba_bytes} bytes")
    last = target_dim - 1
    coords = (_clamp01(r) * last, _clamp01(g) * last, _clamp01(b) * last)
    x0 = [min(int(math.floor(coord)), last) for coord in coords]
    x1 = [min(v + 1, last) for v in x0]
    frac = [coords[i] - x0[i] for i in range(3)]
    data = bytes(rgba)

    def sample(rr: int, gg: int, bb: int, channel: int) -> float:
        offset = (gg * strip_width + bb * target_dim + rr) * 4 + channel
        return data[offset] / 255.0

    out = []
    for channel in range(3):
        c000 = sample(x0[0], x0[1], x0[2], channel)
        c100 = sample(x1[0], x0[1], x0[2], channel)
        c010 = sample(x0[0], x1[1], x0[2], channel)
        c110 = sample(x1[0], x1[1], x0[2], channel)
        c001 = sample(x0[0], x0[1], x1[2], channel)
        c101 = sample(x1[0], x0[1], x1[2], channel)
        c011 = sample(x0[0], x1[1], x1[2], channel)
        c111 = sample(x1[0], x1[1], x1[2], channel)
        x00 = c000 + (c100 - c000) * frac[0]
        x10 = c010 + (c110 - c010) * frac[0]
        x01 = c001 + (c101 - c001) * frac[0]
        x11 = c011 + (c111 - c011) * frac[0]
        out.append((x00 + (x10 - x00) * frac[1]) * (1.0 - frac[2]) + (x01 + (x11 - x01) * frac[1]) * frac[2])
    return tuple(out)  # type: ignore[return-value]


def _smoothstep(edge0: float, edge1: float, value: float) -> float:
    if edge0 == edge1:
        return 1.0 if value >= edge1 else 0.0
    t = _clamp01((value - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def _agx_tonemap(value: float) -> float:
    """Finite-safe AgX-style toe and shoulder fit for a normalized channel."""
    value = max(0.0, float(value))
    compressed = value / (value + 0.25) if value else 0.0
    return _clamp01(compressed * compressed * (3.0 - 2.0 * compressed))


def _apply_agx_filmic(
    channels: Sequence[float],
    *,
    shadow_tint: Tuple[float, float, float],
    midtone_tint: Tuple[float, float, float],
    highlight_tint: Tuple[float, float, float],
    shadow_saturation: float,
    midtone_saturation: float,
    highlight_saturation: float,
    shadow_contrast: float,
    midtone_contrast: float,
    highlight_contrast: float,
) -> List[float]:
    luma = max(0.0, channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722)
    shadow_weight = 1.0 - _smoothstep(0.0, 0.45, luma)
    highlight_weight = _smoothstep(0.55, 1.0, luma)
    midtone_weight = max(0.0, 1.0 - shadow_weight - highlight_weight)
    result = [float(channel) for channel in channels]
    zones = (
        (shadow_weight, shadow_tint, shadow_saturation, shadow_contrast),
        (midtone_weight, midtone_tint, midtone_saturation, midtone_contrast),
        (highlight_weight, highlight_tint, highlight_saturation, highlight_contrast),
    )
    for weight, tint_value, zone_saturation, zone_contrast in zones:
        if weight <= 0.0:
            continue
        zone_luma = result[0] * 0.2126 + result[1] * 0.7152 + result[2] * 0.0722
        zone = [zone_luma + (channel - zone_luma) * zone_saturation for channel in result]
        zone = [(channel - 0.5) * zone_contrast + 0.5 for channel in zone]
        for index in range(3):
            result[index] += (zone[index] - result[index]) * weight + tint_value[index] * weight
    return [_agx_tonemap(channel) for channel in result]


def generate_parametric_lut_rgba(
    *, exposure: float = 1.0, contrast: float = 1.0, saturation: float = 1.0,
    temperature: float = 0.0, tint: float = 0.0,
    lift: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    gamma: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    gain: Tuple[float, float, float] = (1.0, 1.0, 1.0), fow_guard: bool = True,
    agx: bool = False,
    shadow_tint: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    midtone_tint: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    highlight_tint: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    shadow_saturation: float = 1.0, midtone_saturation: float = 1.0,
    highlight_saturation: float = 1.0,
    shadow_contrast: float = 1.0, midtone_contrast: float = 1.0,
    highlight_contrast: float = 1.0,
    agx_filmic: Optional[bool] = None,
    agx_pre_response: bool = False,
    shadow_wheel: Optional[Tuple[float, float, float]] = None,
    midtone_wheel: Optional[Tuple[float, float, float]] = None,
    highlight_wheel: Optional[Tuple[float, float, float]] = None,
    agx_exposure: Optional[float] = None,
    wet_moss_degreen_strength: float = 0.0,
    dim: int = LUT_DIM,
    size: Optional[int] = None,
) -> bytes:
    target_dim = _resolve_dim(dim, size)
    if not isinstance(agx, bool):
        raise ValueError("agx must be a boolean")
    if not isinstance(fow_guard, bool):
        raise ValueError("fow_guard must be a boolean")
    if agx_exposure is not None:
        exposure = agx_exposure
    try:
        wet_moss_strength = float(wet_moss_degreen_strength)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("wet_moss_degreen_strength must be within [0, 1]") from exc
    if not math.isfinite(wet_moss_strength) or not 0.0 <= wet_moss_strength <= 1.0:
        raise ValueError("wet_moss_degreen_strength must be within [0, 1]")
    if agx_filmic is not None:
        if not isinstance(agx_filmic, bool):
            raise ValueError("agx_filmic must be a boolean")
        agx = agx_filmic
    if not isinstance(agx_pre_response, bool):
        raise ValueError("agx_pre_response must be a boolean")
    if shadow_wheel is not None:
        shadow_tint = shadow_wheel
    if midtone_wheel is not None:
        midtone_tint = midtone_wheel
    if highlight_wheel is not None:
        highlight_tint = highlight_wheel
    triplets = (lift, gamma, gain, shadow_tint, midtone_tint, highlight_tint)
    try:
        invalid_triplet = any(len(channel_values) != 3 for channel_values in triplets)
    except TypeError as exc:
        raise ValueError("grading triplets must each contain three values") from exc
    if invalid_triplet:
        raise ValueError("grading triplets must each contain three values")
    values = (
        exposure, contrast, saturation, temperature, tint,
        *lift, *gamma, *gain, *shadow_tint, *midtone_tint, *highlight_tint,
        shadow_saturation, midtone_saturation, highlight_saturation,
        shadow_contrast, midtone_contrast, highlight_contrast,
    )
    try:
        values_finite = all(math.isfinite(float(value)) for value in values)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("grading parameters must be finite") from exc
    if not values_finite:
        raise ValueError("grading parameters must be finite")
    try:
        gamma_positive = all(float(value) > 0.0 for value in gamma)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("gamma values must be positive") from exc
    if not gamma_positive:
        raise ValueError("gamma values must be positive")
    grid: List[Tuple[float, float, float]] = []
    denominator = float(target_dim - 1)
    for b_index in range(target_dim):
        b = b_index / denominator
        for g_index in range(target_dim):
            g = g_index / denominator
            for r_index in range(target_dim):
                r = r_index / denominator
                if fow_guard and r == 0.0 and g == 0.0 and b == 0.0:
                    grid.append((0.0, 0.0, 0.0))
                    continue
                channels = [r * exposure, g * exposure, b * exposure]
                channels[0] += temperature * 0.1
                channels[2] -= temperature * 0.1
                channels[1] += tint * 0.1
                if agx and agx_pre_response:
                    channels = _apply_agx_filmic(
                        channels,
                        shadow_tint=tuple(float(value) for value in shadow_tint),  # type: ignore[arg-type]
                        midtone_tint=tuple(float(value) for value in midtone_tint),  # type: ignore[arg-type]
                        highlight_tint=tuple(float(value) for value in highlight_tint),  # type: ignore[arg-type]
                        shadow_saturation=float(shadow_saturation),
                        midtone_saturation=float(midtone_saturation),
                        highlight_saturation=float(highlight_saturation),
                        shadow_contrast=float(shadow_contrast),
                        midtone_contrast=float(midtone_contrast),
                        highlight_contrast=float(highlight_contrast),
                    )
                channels = [(channel - 0.5) * contrast + 0.5 for channel in channels]
                luma = channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722
                channels = [luma + (channel - luma) * saturation for channel in channels]
                channels[1] -= wet_moss_strength * max(0.0, channels[1] - channels[0] * 0.9)
                channels = [channels[i] + float(lift[i]) for i in range(3)]
                if agx and not agx_pre_response:
                    channels = _apply_agx_filmic(
                        channels,
                        shadow_tint=tuple(float(value) for value in shadow_tint),  # type: ignore[arg-type]
                        midtone_tint=tuple(float(value) for value in midtone_tint),  # type: ignore[arg-type]
                        highlight_tint=tuple(float(value) for value in highlight_tint),  # type: ignore[arg-type]
                        shadow_saturation=float(shadow_saturation),
                        midtone_saturation=float(midtone_saturation),
                        highlight_saturation=float(highlight_saturation),
                        shadow_contrast=float(shadow_contrast),
                        midtone_contrast=float(midtone_contrast),
                        highlight_contrast=float(highlight_contrast),
                    )
                channels = [max(channel, 0.0) ** (1.0 / float(gamma[i])) * float(gain[i]) for i, channel in enumerate(channels)]
                grid.append(tuple(_clamp01(channel) for channel in channels))  # type: ignore[arg-type]
    return pack_lut_strip_rgba(grid, target_dim)


BUILTIN_LUT_NAMES = (
    "DarkEpic", "FrostWinter", "EmberDusk", "ClassicHD", "Identity",
    "NeutralFilmic", "DarkSanctuary", "FrostCitadel", "EmeraldMeadow", "AbyssalVoid",
)


_BUILTIN_RECIPES = {
    "DarkEpic": dict(exposure=0.88, contrast=1.18, saturation=0.92, temperature=-0.04, tint=0.02, lift=(0.0, 0.0, 0.0), gamma=(1.0, 1.0, 1.0), gain=(1.0, 1.0, 1.0)),
    "FrostWinter": dict(exposure=1.02, contrast=1.04, saturation=0.86, temperature=-0.18, tint=0.03, lift=(0.0, 0.005, 0.015), gamma=(0.98, 1.0, 1.03), gain=(0.96, 1.0, 1.08)),
    "EmberDusk": dict(exposure=0.92, contrast=1.14, saturation=1.02, temperature=0.18, tint=-0.02, lift=(0.0, 0.0, -0.004), gamma=(1.0, 1.0, 1.0), gain=(1.04, 0.99, 0.92)),
    "ClassicHD": dict(exposure=1.0, contrast=1.06, saturation=1.04, temperature=0.0, tint=0.0, lift=(0.0, 0.0, 0.0), gamma=(1.0, 1.0, 1.0), gain=(1.0, 1.0, 1.0)),
    "NeutralFilmic": dict(exposure=0.98, contrast=1.04, saturation=0.98, temperature=0.0, tint=0.0, lift=(0.0, 0.0, 0.0), gamma=(1.0, 1.0, 1.0), gain=(1.02, 1.02, 1.02)),
    "DarkSanctuary": dict(exposure=0.76, contrast=1.18, saturation=0.82, temperature=-0.03, tint=0.01, lift=(-0.012, -0.010, -0.006), gamma=(1.0, 1.0, 1.0), gain=(1.02, 1.0, 0.98)),
    "FrostCitadel": dict(exposure=0.99, contrast=1.08, saturation=0.88, temperature=-0.20, tint=0.03, lift=(0.0, 0.0, 0.006), gamma=(1.0, 1.0, 1.0), gain=(0.96, 1.0, 1.08)),
    "EmeraldMeadow": dict(exposure=1.0, contrast=1.06, saturation=0.78, temperature=-0.04, tint=0.015, lift=(0.0, 0.0, 0.0), gamma=(1.0, 1.0, 1.0), gain=(0.99, 1.0, 0.98)),
    "AbyssalVoid": dict(exposure=0.70, contrast=1.24, saturation=0.88, temperature=-0.10, tint=-0.01, lift=(-0.014, -0.012, -0.006), gamma=(1.0, 1.0, 1.0), gain=(0.96, 0.98, 1.08)),
}


def get_builtin_lut_rgba(name: str, dim: int = LUT_DIM, size: Optional[int] = None) -> bytes:
    target_dim = _resolve_dim(dim, size)
    if name == "Identity":
        return generate_parametric_lut_rgba(dim=target_dim)
    try:
        return generate_parametric_lut_rgba(dim=target_dim, **_BUILTIN_RECIPES[name])
    except KeyError as exc:
        raise ValueError(f"unknown built-in LUT {name!r}") from exc


def export_cube_text(
    grid_16: Sequence[Tuple[float, float, float]],
    title: str = "War3PyStudio LUT",
    dim: int = LUT_DIM,
    size: Optional[int] = None,
) -> str:
    target_dim = _resolve_dim(dim, size)
    _validate_grid(grid_16, target_dim)
    title_text = str(title)
    if "\n" in title_text or "\r" in title_text:
        raise ValueError("title must not contain newlines")
    escaped_title = title_text.replace('\\', '\\\\').replace('"', '\\"')
    lines = [f'TITLE "{escaped_title}"', f"LUT_3D_SIZE {target_dim}", "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
    for rgb in grid_16:
        lines.append(" ".join(f"{_clamp01(float(channel)):.10f}" for channel in rgb))
    return "\n".join(lines) + "\n"


def cube_text_to_lut_rgba(text: str, dim: int = LUT_DIM, size: Optional[int] = None) -> bytes:
    """Read any supported .cube size and bake it into a dimensioned strip."""
    target_dim = _resolve_dim(dim, size)
    return pack_lut_strip_rgba(resample_lut_3d(parse_cube_text(text), target_dim), target_dim)


def cube_file_to_lut_rgba(path: Union[str, Path], dim: int = LUT_DIM, size: Optional[int] = None) -> bytes:
    return cube_text_to_lut_rgba(Path(path).read_text(encoding="utf-8-sig"), dim=dim, size=size)


def export_cube_file(
    grid_16: Sequence[Tuple[float, float, float]], path: Union[str, Path],
    title: str = "War3PyStudio LUT", dim: int = LUT_DIM, size: Optional[int] = None
) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(export_cube_text(grid_16, title, dim, size=size), encoding="utf-8", newline="\n")
    return destination


def rgba_to_cube_text(rgba: bytes, title: str = "War3PyStudio LUT") -> str:
    target_dim = _infer_dim_from_rgba_length(len(rgba)) if isinstance(rgba, (bytes, bytearray, memoryview)) else LUT_DIM
    return export_cube_text(unpack_lut_strip_rgba(rgba, target_dim), title, target_dim)


def rgba_to_cube_file(rgba: bytes, path: Union[str, Path], title: str = "War3PyStudio LUT") -> Path:
    target_dim = _infer_dim_from_rgba_length(len(rgba)) if isinstance(rgba, (bytes, bytearray, memoryview)) else LUT_DIM
    return export_cube_file(unpack_lut_strip_rgba(rgba, target_dim), path, title, target_dim)


def cube_roundtrip_error(
    value: Union[str, CubeLutData, bytes, bytearray, memoryview],
    dim: int = LUT_DIM,
) -> float:
    """Return the maximum channel error after a .cube/16³ strip round trip."""
    target_dim = _validate_dim(dim)
    if isinstance(value, CubeLutData):
        source = resample_lut_3d(value, target_dim)
    elif isinstance(value, str):
        source = resample_lut_3d(parse_cube_text(value), target_dim)
    elif isinstance(value, (bytes, bytearray, memoryview)):
        target_dim = _infer_dim_from_rgba_length(len(value))
        if dim not in (LUT_DIM, target_dim):
            raise ValueError("dim does not match the RGBA strip")
        source = unpack_lut_strip_rgba(value, target_dim)
    else:
        raise TypeError("value must be cube text, CubeLutData, or RGBA strip bytes")
    encoded = pack_lut_strip_rgba(source, target_dim)
    decoded = unpack_lut_strip_rgba(encoded, target_dim)
    return max(abs(float(a) - float(b)) for left, right in zip(source, decoded) for a, b in zip(left, right))


def verify_cube_roundtrip(
    value: Union[str, CubeLutData, bytes, bytearray, memoryview],
    tolerance: float = 1.0 / 255.0 + 1e-9,
    dim: int = LUT_DIM,
) -> bool:
    if not math.isfinite(float(tolerance)) or float(tolerance) < 0.0:
        raise ValueError("tolerance must be finite and non-negative")
    return cube_roundtrip_error(value, dim=dim) <= float(tolerance)


def identity_lut_error(rgba: bytes) -> float:
    """Measure the maximum error from the 16³ identity transform."""
    target_dim = _infer_dim_from_rgba_length(len(rgba)) if isinstance(rgba, (bytes, bytearray, memoryview)) else LUT_DIM
    grid = unpack_lut_strip_rgba(rgba, target_dim)
    maximum = 0.0
    index = 0
    denominator = float(target_dim - 1)
    for b in range(target_dim):
        for g in range(target_dim):
            for r in range(target_dim):
                expected = (r / denominator, g / denominator, b / denominator)
                maximum = max(maximum, *(abs(grid[index][channel] - expected[channel]) for channel in range(3)))
                index += 1
    return maximum


def check_identity_error(rgba: bytes, tolerance: float = 1.0 / 255.0 + 1e-9) -> float:
    if not math.isfinite(float(tolerance)) or float(tolerance) < 0.0:
        raise ValueError("tolerance must be finite and non-negative")
    error = identity_lut_error(rgba)
    if error > float(tolerance):
        raise ValueError(f"identity LUT error {error:.9g} exceeds tolerance {float(tolerance):.9g}")
    return error


def assert_identity_lut(rgba: bytes, tolerance: float = 1.0 / 255.0 + 1e-9) -> None:
    check_identity_error(rgba, tolerance)


def roundtrip_cube_text(
    text: str, title: Optional[str] = None, dim: int = LUT_DIM, size: Optional[int] = None
) -> str:
    lut = parse_cube_text(text)
    target_dim = _resolve_dim(dim, size)
    grid = resample_lut_3d(lut, target_dim)
    return export_cube_text(grid, lut.title if title is None else title, target_dim)


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def export_lut_strip_png(rgba: bytes, out_path: Union[str, Path]) -> Path:
    if not isinstance(rgba, (bytes, bytearray, memoryview)):
        raise ValueError("RGBA strip must be bytes-like")
    target_dim = _infer_dim_from_rgba_length(len(rgba))
    _, strip_width, rgba_bytes = _strip_dimensions(target_dim)
    if len(rgba) != rgba_bytes:
        raise ValueError(f"RGBA strip must be exactly {rgba_bytes} bytes")
    path = Path(out_path)
    raw = bytearray()
    row_bytes = strip_width * 4
    data = bytes(rgba)
    for row in range(target_dim):
        raw.append(0)
        raw.extend(data[row * row_bytes:(row + 1) * row_bytes])
    png = bytearray(b"\x89PNG\r\n\x1a\n")
    png.extend(_png_chunk(b"IHDR", struct.pack(">IIBBBBB", strip_width, target_dim, 8, 6, 0, 0, 0)))
    png.extend(_png_chunk(b"IDAT", zlib.compress(bytes(raw), 9)))
    png.extend(_png_chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(png))
    return path


BIOME_LUT_NAMES = (
    "scosglen_moss", "fractured_peaks", "hawezar_swamp",
    "dark_cathedral", "blood_moon", "vanilla_2002",
)
_BIOME_LUT_RECIPES: Mapping[str, Mapping[str, Any]] = {
    "scosglen_moss": {
        "exposure": 0.92, "contrast": 1.16, "saturation": 0.94,
        "temperature": 0.03, "tint": 0.01, "agx": True,
        "wet_moss_degreen_strength": 0.72,
        "shadow_tint": (-0.005, 0.0, 0.008),
        "midtone_tint": (0.0, 0.008, 0.0),
        "highlight_tint": (0.01, 0.015, 0.0),
    },
    "fractured_peaks": {
        "exposure": 0.72, "contrast": 1.14, "saturation": 0.88,
        "temperature": -0.22, "tint": 0.02, "agx": True,
        "shadow_tint": (0.0, 0.004, 0.02),
        "midtone_tint": (0.0, 0.0, 0.01),
        "highlight_tint": (0.01, 0.015, 0.025),
    },
    "hawezar_swamp": {
        "exposure": 0.78, "contrast": 1.18, "saturation": 0.90,
        "temperature": -0.04, "tint": -0.02, "agx": True,
        "shadow_tint": (0.0, 0.006, 0.0),
        "midtone_tint": (-0.004, 0.01, 0.0),
        "highlight_tint": (0.0, 0.01, 0.004),
    },
    "dark_cathedral": {
        "exposure": 0.68, "contrast": 1.22, "saturation": 0.82,
        "temperature": 0.08, "tint": 0.0, "agx": True,
        "shadow_tint": (-0.008, -0.006, -0.002),
        "midtone_tint": (0.01, 0.002, -0.004),
        "highlight_tint": (0.02, 0.008, -0.004),
    },
    "blood_moon": {
        "exposure": 0.74, "contrast": 1.20, "saturation": 1.08,
        "temperature": 0.34, "tint": 0.02, "agx": True,
        "shadow_tint": (0.012, -0.004, -0.002),
        "midtone_tint": (0.024, 0.0, -0.004),
        "highlight_tint": (0.032, 0.006, 0.0),
    },
    "vanilla_2002": {
        "exposure": 1.0, "contrast": 1.0, "saturation": 1.0,
        "temperature": 0.0, "tint": 0.0, "agx": False,
    },
}

# Five renderer_x64 PostProcessStack looks. These recipes deliberately keep
# the high-resolution output on the same AgX-style grading implementation used
# by the original Studio biome baker.
DIABLO4_AGX_LUT_NAMES = (
    "fractured_peaks",
    "scosglen_wet_storm",
    "dark_cathedral",
    "scorched_ash",
    "dark_sanctuary_py0001",
)
DIABLO4_RENDERER_X64_BIOME_NAMES = (
    "fractured_peaks", "scosglen", "dark_cathedral", "blood_moon_abyss", "dark_sanctuary",
)
DIABLO4_LUT_NAMES = DIABLO4_AGX_LUT_NAMES
DIABLO4_BIOME_LUT_NAMES = DIABLO4_AGX_LUT_NAMES
DIABLO4_AGX_BIOME_NAMES = DIABLO4_AGX_LUT_NAMES
_DIABLO4_AGX_LUT_RECIPES: Mapping[str, Mapping[str, Any]] = {
    "fractured_peaks": {
        "exposure": 0.72, "contrast": 1.14, "saturation": 0.88,
        "temperature": -0.22, "tint": 0.02, "agx": True,
        "shadow_tint": (0.0, 0.006, 0.028),
        "midtone_tint": (0.0, 0.001, 0.012),
        "highlight_tint": (0.008, 0.016, 0.030),
        "shadow_saturation": 0.82, "midtone_saturation": 0.90,
        "highlight_saturation": 0.92, "shadow_contrast": 0.92,
        "midtone_contrast": 1.06, "highlight_contrast": 1.02,
    },
    "scosglen_wet_storm": {
        "exposure": 0.84, "contrast": 1.16, "saturation": 0.90,
        "temperature": -0.05, "tint": 0.04, "agx": True,
        "wet_moss_degreen_strength": 0.72,
        "shadow_tint": (0.004, 0.010, 0.020),
        "midtone_tint": (0.002, 0.012, 0.014),
        "highlight_tint": (0.010, 0.018, 0.020),
        "shadow_saturation": 0.84, "midtone_saturation": 0.94,
        "highlight_saturation": 0.96, "shadow_contrast": 0.96,
        "midtone_contrast": 1.08, "highlight_contrast": 1.03,
    },
    "dark_cathedral": {
        "exposure": 0.66, "contrast": 1.24, "saturation": 0.84,
        "temperature": 0.14, "tint": 0.01, "agx": True,
        "shadow_tint": (0.012, 0.004, -0.006),
        "midtone_tint": (0.022, 0.008, -0.004),
        "highlight_tint": (0.040, 0.018, 0.002),
        "shadow_saturation": 0.78, "midtone_saturation": 0.90,
        "highlight_saturation": 0.98, "shadow_contrast": 1.10,
        "midtone_contrast": 1.14, "highlight_contrast": 1.08,
    },
    "scorched_ash": {
        "exposure": 0.70, "contrast": 1.22, "saturation": 0.90,
        "temperature": 0.18, "tint": 0.02, "agx": True,
        "shadow_tint": (0.010, 0.006, 0.004),
        "midtone_tint": (0.018, 0.010, 0.006),
        "highlight_tint": (0.030, 0.018, 0.010),
        "shadow_saturation": 0.80, "midtone_saturation": 0.92,
        "highlight_saturation": 0.98, "shadow_contrast": 1.06,
        "midtone_contrast": 1.12, "highlight_contrast": 1.06,
    },
    "dark_sanctuary_py0001": {
        "exposure": 0.78, "contrast": 1.20, "saturation": 0.86,
        "temperature": 0.02, "tint": 0.03, "agx": True,
        "shadow_tint": (0.012, 0.006, 0.026),
        "midtone_tint": (0.008, 0.004, 0.016),
        "highlight_tint": (0.022, 0.012, 0.010),
        "shadow_saturation": 0.80, "midtone_saturation": 0.92,
        "highlight_saturation": 0.96, "shadow_contrast": 1.08,
        "midtone_contrast": 1.12, "highlight_contrast": 1.05,
    },
}
_DIABLO4_AGX_LUT_ALIASES = {
    "fracturedpeaks": "fractured_peaks",
    "scosglen": "scosglen_wet_storm",
    "scosglen_moor": "scosglen_wet_storm",
    "scosglenwetstorm": "scosglen_wet_storm",
    "blood_moon_abyss": "scorched_ash",
    "bloodmoonabyss": "scorched_ash",
    "darkcathedral": "dark_cathedral",
    "scorchedash": "scorched_ash",
    "darksanctuarypy0001": "dark_sanctuary_py0001",
    "diablo4_fracturedpeaks": "fractured_peaks",
    "diablo4_fractured_peaks": "fractured_peaks",
    "diablo_4_fractured_peaks": "fractured_peaks",
    "diablo4_scosglen": "scosglen_wet_storm",
    "diablo_4_scosglen": "scosglen_wet_storm",
    "diablo4_bloodmoonabyss": "scorched_ash",
    "diablo4_blood_moon_abyss": "scorched_ash",
    "diablo4_scosglenwetstorm": "scosglen_wet_storm",
    "diablo4_scosglen_wet_storm": "scosglen_wet_storm",
    "diablo4_darkcathedral": "dark_cathedral",
    "diablo4_dark_cathedral": "dark_cathedral",
    "diablo_4_dark_cathedral": "dark_cathedral",
    "diablo4_scorchedash": "scorched_ash",
    "diablo4_scorched_ash": "scorched_ash",
    "diablo4_darksanctuarypy0001": "dark_sanctuary_py0001",
    "diablo4_dark_sanctuary_py0001": "dark_sanctuary_py0001",
    "diablo_4_dark_sanctuary": "dark_sanctuary_py0001",
    "scosglen_storm": "scosglen_wet_storm",
    "dark_sanctuary": "dark_sanctuary_py0001",
    "py0001": "dark_sanctuary_py0001",
}


def _canonical_diablo4_agx_name(name: str) -> str:
    if not isinstance(name, str):
        raise TypeError("Diablo 4 LUT name must be a string")
    key = name.strip().lower().replace("-", "_").replace(" ", "_")
    key = _DIABLO4_AGX_LUT_ALIASES.get(key, key)
    if key not in _DIABLO4_AGX_LUT_RECIPES:
        raise ValueError(f"unknown Diablo 4 renderer_x64 LUT {name!r}")
    return key


def bake_diablo4_agx_lut_rgba(name: str, dim: int = LUT_DIM_32, size: Optional[int] = None, **overrides: Any) -> bytes:
    target_dim = _resolve_dim(dim, size)
    recipe = dict(_DIABLO4_AGX_LUT_RECIPES[_canonical_diablo4_agx_name(name)])
    recipe.update(overrides)
    return generate_parametric_lut_rgba(dim=target_dim, **recipe)


def get_diablo4_agx_lut_rgba(name: str, dim: int = LUT_DIM_32, size: Optional[int] = None) -> bytes:
    return bake_diablo4_agx_lut_rgba(name, dim=dim, size=size)


def bake_renderer_x64_lut_rgba(name: str, dim: int = LUT_DIM_32, size: Optional[int] = None, **overrides: Any) -> bytes:
    return bake_diablo4_agx_lut_rgba(name, dim=dim, size=size, **overrides)


def get_renderer_x64_lut_rgba(name: str, dim: int = LUT_DIM_32, size: Optional[int] = None) -> bytes:
    return get_diablo4_agx_lut_rgba(name, dim=dim, size=size)


bake_diablo4_biome_lut_rgba = bake_diablo4_agx_lut_rgba
get_diablo4_biome_lut_rgba = get_diablo4_agx_lut_rgba


def bake_biome_lut_rgba(name: str, dim: int = LUT_DIM, size: Optional[int] = None, **overrides: Any) -> bytes:
    if isinstance(name, str) and name not in _BIOME_LUT_RECIPES:
        try:
            _canonical_diablo4_agx_name(name)
        except (TypeError, ValueError):
            pass
        else:
            return bake_diablo4_agx_lut_rgba(name, dim=dim, size=size, **overrides)
    if not isinstance(name, str) or name not in _BIOME_LUT_RECIPES:
        raise ValueError(f"unknown biome LUT {name!r}")
    recipe = dict(_BIOME_LUT_RECIPES[name])
    recipe.update(overrides)
    return generate_parametric_lut_rgba(dim=dim, size=size, **recipe)


def get_biome_lut_rgba(name: str, dim: int = LUT_DIM, size: Optional[int] = None) -> bytes:
    if isinstance(name, str) and name in _BIOME_LUT_RECIPES:
        return bake_biome_lut_rgba(name, dim=dim, size=size)
    if isinstance(name, str):
        try:
            _canonical_diablo4_agx_name(name)
        except (TypeError, ValueError):
            pass
        else:
            return bake_diablo4_agx_lut_rgba(name, dim=dim, size=size)
    return bake_biome_lut_rgba(name, dim=dim, size=size)


def bake_lut_rgba(recipe: Mapping[str, Any]) -> bytes:
    if not isinstance(recipe, Mapping):
        raise TypeError("recipe must be a mapping")
    return generate_parametric_lut_rgba(**dict(recipe))


# Short aliases used by offline Studio tools.
read_cube_file = parse_cube_file
write_cube_file = export_cube_file
bake_biome_lut = bake_biome_lut_rgba
bake_lut = bake_lut_rgba
read_cube = parse_cube_file
write_cube = export_cube_file
identity_error = identity_lut_error


__all__ = [
    "BIOME_LUT_NAMES", "DIABLO4_AGX_LUT_NAMES", "DIABLO4_RENDERER_X64_BIOME_NAMES", "DIABLO4_LUT_NAMES", "DIABLO4_BIOME_LUT_NAMES",
    "DIABLO4_AGX_BIOME_NAMES", "CubeLutData",
    "LUT_DIM", "LUT_SIZE", "LUT_RGBA_BYTES", "LUT_DIM_32", "LUT_STRIP_HEIGHT_32",
    "LUT_STRIP_WIDTH_32", "LUT_RGBA_BYTES_32", "LUT_32_DIM", "LUT_32_STRIP_HEIGHT",
    "LUT_32_STRIP_WIDTH", "LUT_32_RGBA_BYTES", "LUT_STRIP_HEIGHT", "LUT_STRIP_WIDTH",
    "apply_lut_rgba_to_rgb",
    "assert_identity_lut", "bake_biome_lut", "bake_biome_lut_rgba", "bake_lut", "bake_lut_rgba",
    "bake_diablo4_agx_lut_rgba", "bake_diablo4_biome_lut_rgba", "bake_renderer_x64_lut_rgba",
    "check_identity_error", "cube_file_to_lut_rgba", "cube_roundtrip_error",
    "cube_text_to_lut_rgba", "export_cube_file", "export_cube_text", "export_lut_strip_png",
    "generate_parametric_lut_rgba", "get_biome_lut_rgba", "get_builtin_lut_rgba",
    "get_diablo4_agx_lut_rgba", "get_diablo4_biome_lut_rgba", "get_renderer_x64_lut_rgba",
    "identity_error", "identity_lut_error", "pack_lut_256x16_rgba", "parse_cube_file",
    "pack_lut_1024x32_rgba", "pack_lut_strip_rgba", "parse_cube_text", "read_cube", "read_cube_file",
    "resample_lut_3d", "resample_lut_3d_to_16", "resample_lut_3d_to_32", "rgba_to_cube_file",
    "rgba_to_cube_text", "roundtrip_cube_text", "unpack_lut_256x16_rgba", "unpack_lut_1024x32_rgba",
    "unpack_lut_strip_rgba", "verify_cube_roundtrip",
    "write_cube", "write_cube_file",
]

