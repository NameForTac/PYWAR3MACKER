"""Adobe .cube LUT parsing, grading, resampling, and War3 strip export."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import struct
from typing import List, Sequence, Tuple, Union
import zlib


LUT_DIM = 16
LUT_STRIP_WIDTH = 256
LUT_STRIP_HEIGHT = 16
LUT_RGBA_BYTES = LUT_STRIP_WIDTH * LUT_STRIP_HEIGHT * 4
_GRID_VALUES = LUT_DIM * LUT_DIM * LUT_DIM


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


def _finite(value: float, label: str) -> float:
    if not math.isfinite(value):
        raise ValueError(f"{label} must be finite")
    return value


def _parse_triplet(parts: Sequence[str], label: str) -> Tuple[float, float, float]:
    if len(parts) != 3:
        raise ValueError(f"{label} requires three numbers")
    try:
        values = tuple(_finite(float(part), label) for part in parts)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid {label}") from exc
    return values  # type: ignore[return-value]


def parse_cube_text(text: str) -> CubeLutData:
    """Parse a 3D Adobe .cube document into R-fastest table order."""
    if not isinstance(text, str):
        raise TypeError("text must be str")
    title = ""
    size = None
    domain_min = (0.0, 0.0, 0.0)
    domain_max = (1.0, 1.0, 1.0)
    rows: List[Tuple[float, float, float]] = []

    seen_domain_min = False
    seen_domain_max = False
    for line_number, raw_line in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw_line).strip()
        if not line:
            continue
        upper = line.upper()
        if upper == "TITLE" or upper.startswith("TITLE "):
            rest = line[5:].strip()
            if not rest:
                raise ValueError(f"line {line_number}: empty TITLE")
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
            try:
                parsed_size = int(parts[1], 10)
            except ValueError as exc:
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
        except ValueError as exc:
            raise ValueError(f"line {line_number}: unknown directive") from exc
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
    return parse_cube_text(Path(path).read_text(encoding="utf-8"))


def _clamp01(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("value must be finite")
    return 0.0 if value < 0.0 else 1.0 if value > 1.0 else value


def _source_index(r: int, g: int, b: int, size: int) -> int:
    return r + size * (g + size * b)


def resample_lut_3d_to_16(lut: CubeLutData) -> List[Tuple[float, float, float]]:
    if not isinstance(lut, CubeLutData) or not 2 <= lut.size <= 65:
        raise ValueError("invalid CubeLutData")
    if len(lut.table) != lut.size ** 3:
        raise ValueError("LUT table length does not match size")
    if len(lut.domain_min) != 3 or len(lut.domain_max) != 3:
        raise ValueError("LUT domains must contain three values")
    if any(len(value) != 3 or any(not math.isfinite(float(channel)) for channel in value) for value in lut.table):
        raise ValueError("LUT table contains an invalid RGB value")
    for lo, hi in zip(lut.domain_min, lut.domain_max):
        if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
            raise ValueError("invalid LUT domain")
    n = lut.size
    result: List[Tuple[float, float, float]] = []
    for b16 in range(LUT_DIM):
        bz = b16 / (LUT_DIM - 1)
        pz = _clamp01((bz - lut.domain_min[2]) / (lut.domain_max[2] - lut.domain_min[2])) * (n - 1)
        z0 = min(int(math.floor(pz)), n - 1)
        z1 = min(z0 + 1, n - 1)
        fz = pz - z0
        for g16 in range(LUT_DIM):
            gy = g16 / (LUT_DIM - 1)
            py = _clamp01((gy - lut.domain_min[1]) / (lut.domain_max[1] - lut.domain_min[1])) * (n - 1)
            y0 = min(int(math.floor(py)), n - 1)
            y1 = min(y0 + 1, n - 1)
            fy = py - y0
            for r16 in range(LUT_DIM):
                rx = r16 / (LUT_DIM - 1)
                px = _clamp01((rx - lut.domain_min[0]) / (lut.domain_max[0] - lut.domain_min[0])) * (n - 1)
                x0 = min(int(math.floor(px)), n - 1)
                x1 = min(x0 + 1, n - 1)
                fx = px - x0
                corners = []
                for bz_i in (z0, z1):
                    for gy_i in (y0, y1):
                        for rx_i in (x0, x1):
                            corners.append(lut.table[_source_index(rx_i, gy_i, bz_i, n)])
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


def _validate_grid(grid: Sequence[Tuple[float, float, float]]) -> None:
    if len(grid) != _GRID_VALUES:
        raise ValueError(f"grid must contain {_GRID_VALUES} RGB values")
    for value in grid:
        if len(value) != 3 or any(not math.isfinite(float(channel)) for channel in value):
            raise ValueError("grid contains an invalid RGB value")


def pack_lut_256x16_rgba(grid_16: Sequence[Tuple[float, float, float]]) -> bytes:
    _validate_grid(grid_16)
    output = bytearray(LUT_RGBA_BYTES)
    index = 0
    for b in range(LUT_DIM):
        for g in range(LUT_DIM):
            for r in range(LUT_DIM):
                red, green, blue = grid_16[index]
                offset = (g * LUT_STRIP_WIDTH + b * LUT_DIM + r) * 4
                output[offset:offset + 4] = bytes(
                    (int(_clamp01(float(red)) * 255.0 + 0.5),
                     int(_clamp01(float(green)) * 255.0 + 0.5),
                     int(_clamp01(float(blue)) * 255.0 + 0.5), 255)
                )
                index += 1
    return bytes(output)


def unpack_lut_256x16_rgba(rgba: bytes) -> List[Tuple[float, float, float]]:
    if not isinstance(rgba, (bytes, bytearray, memoryview)) or len(rgba) != LUT_RGBA_BYTES:
        raise ValueError(f"RGBA strip must be exactly {LUT_RGBA_BYTES} bytes")
    data = bytes(rgba)
    result: List[Tuple[float, float, float]] = []
    for b in range(LUT_DIM):
        for g in range(LUT_DIM):
            for r in range(LUT_DIM):
                offset = (g * LUT_STRIP_WIDTH + b * LUT_DIM + r) * 4
                result.append((data[offset] / 255.0, data[offset + 1] / 255.0, data[offset + 2] / 255.0))
    return result


def apply_lut_rgba_to_rgb(rgba: bytes, r: float, g: float, b: float) -> Tuple[float, float, float]:
    if not isinstance(rgba, (bytes, bytearray, memoryview)) or len(rgba) != LUT_RGBA_BYTES:
        raise ValueError(f"RGBA strip must be exactly {LUT_RGBA_BYTES} bytes")
    coords = (_clamp01(float(r)) * 15.0, _clamp01(float(g)) * 15.0, _clamp01(float(b)) * 15.0)
    x0 = [min(int(math.floor(coord)), 15) for coord in coords]
    x1 = [min(v + 1, 15) for v in x0]
    frac = [coords[i] - x0[i] for i in range(3)]
    data = bytes(rgba)

    def sample(rr: int, gg: int, bb: int, channel: int) -> float:
        offset = (gg * LUT_STRIP_WIDTH + bb * LUT_DIM + rr) * 4 + channel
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


def generate_parametric_lut_rgba(
    *, exposure: float = 1.0, contrast: float = 1.0, saturation: float = 1.0,
    temperature: float = 0.0, tint: float = 0.0,
    lift: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    gamma: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    gain: Tuple[float, float, float] = (1.0, 1.0, 1.0), fow_guard: bool = True,
) -> bytes:
    if any(len(channel_values) != 3 for channel_values in (lift, gamma, gain)):
        raise ValueError("lift, gamma, and gain must each contain three values")
    values = (exposure, contrast, saturation, temperature, tint, *lift, *gamma, *gain)
    if any(not math.isfinite(float(value)) for value in values):
        raise ValueError("grading parameters must be finite")
    if any(float(value) <= 0.0 for value in gamma):
        raise ValueError("gamma values must be positive")
    grid: List[Tuple[float, float, float]] = []
    for b_index in range(LUT_DIM):
        b = b_index / 15.0
        for g_index in range(LUT_DIM):
            g = g_index / 15.0
            for r_index in range(LUT_DIM):
                r = r_index / 15.0
                if fow_guard and r == 0.0 and g == 0.0 and b == 0.0:
                    grid.append((0.0, 0.0, 0.0))
                    continue
                channels = [r * exposure, g * exposure, b * exposure]
                channels[0] += temperature * 0.1
                channels[2] -= temperature * 0.1
                channels[1] += tint * 0.1
                channels = [(channel - 0.5) * contrast + 0.5 for channel in channels]
                luma = channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722
                channels = [luma + (channel - luma) * saturation for channel in channels]
                channels = [channels[i] + float(lift[i]) for i in range(3)]
                channels = [max(channel, 0.0) ** (1.0 / float(gamma[i])) * float(gain[i]) for i, channel in enumerate(channels)]
                grid.append(tuple(_clamp01(channel) for channel in channels))  # type: ignore[arg-type]
    return pack_lut_256x16_rgba(grid)


BUILTIN_LUT_NAMES = ("DarkEpic", "FrostWinter", "EmberDusk", "ClassicHD", "Identity")


def get_builtin_lut_rgba(name: str) -> bytes:
    if name == "Identity":
        return generate_parametric_lut_rgba()
    presets = {
        "DarkEpic": dict(exposure=0.88, contrast=1.18, saturation=0.92, temperature=-0.04, tint=0.02, lift=(0.0, 0.0, 0.0), gamma=(1.05, 1.05, 1.05), gain=(1.0, 1.0, 1.0)),
        "FrostWinter": dict(exposure=1.02, contrast=1.04, saturation=0.86, temperature=-0.18, tint=0.03, lift=(0.0, 0.005, 0.015), gamma=(0.98, 1.0, 1.03), gain=(0.96, 1.0, 1.08)),
        "EmberDusk": dict(exposure=0.96, contrast=1.12, saturation=1.12, temperature=0.16, tint=-0.02, lift=(0.01, 0.0, 0.0), gamma=(1.02, 1.0, 0.96), gain=(1.08, 0.98, 0.9)),
        "ClassicHD": dict(exposure=1.0, contrast=1.06, saturation=1.04, temperature=0.0, tint=0.0, lift=(0.0, 0.0, 0.0), gamma=(1.0, 1.0, 1.0), gain=(1.0, 1.0, 1.0)),
    }
    try:
        return generate_parametric_lut_rgba(**presets[name])
    except KeyError as exc:
        raise ValueError(f"unknown built-in LUT {name!r}") from exc


def export_cube_text(grid_16: Sequence[Tuple[float, float, float]], title: str = "War3PyStudio LUT") -> str:
    _validate_grid(grid_16)
    escaped_title = str(title).replace('\\', '\\\\').replace('"', '\\"')
    lines = [f'TITLE "{escaped_title}"', "LUT_3D_SIZE 16", "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
    for rgb in grid_16:
        lines.append(" ".join(f"{_clamp01(float(channel)):.10f}" for channel in rgb))
    return "\n".join(lines) + "\n"


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def export_lut_strip_png(rgba: bytes, out_path: Union[str, Path]) -> Path:
    if not isinstance(rgba, (bytes, bytearray, memoryview)) or len(rgba) != LUT_RGBA_BYTES:
        raise ValueError(f"RGBA strip must be exactly {LUT_RGBA_BYTES} bytes")
    path = Path(out_path)
    raw = bytearray()
    row_bytes = LUT_STRIP_WIDTH * 4
    data = bytes(rgba)
    for row in range(LUT_STRIP_HEIGHT):
        raw.append(0)
        raw.extend(data[row * row_bytes:(row + 1) * row_bytes])
    png = bytearray(b"\x89PNG\r\n\x1a\n")
    png.extend(_png_chunk(b"IHDR", struct.pack(">IIBBBBB", LUT_STRIP_WIDTH, LUT_STRIP_HEIGHT, 8, 6, 0, 0, 0)))
    png.extend(_png_chunk(b"IDAT", zlib.compress(bytes(raw), 9)))
    png.extend(_png_chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(png))
    return path

