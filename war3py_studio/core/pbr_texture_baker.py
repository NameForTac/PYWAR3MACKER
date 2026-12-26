"""Texture-to-PBR baking helpers for War3 diffuse textures.

The implementation is deliberately self-contained.  Pillow is used when it is
available for broad image-format support, while PNG writing and basic PNG/TGA/
BMP reading remain available through the standard library.
"""

from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union


_PROFILES = {
    "generic": {"roughness": 1.0, "metallic": 1.0, "ao": 1.0},
    "terrain_grass": {"roughness": 1.08, "metallic": 0.05, "ao": 1.08},
    "stone_brick": {"roughness": 1.12, "metallic": 0.08, "ao": 1.18},
    "metal_armor": {"roughness": 0.78, "metallic": 1.0, "ao": 0.82},
    "wood_bark": {"roughness": 1.05, "metallic": 0.02, "ao": 1.02},
    "water_ice": {"roughness": 0.52, "metallic": 0.12, "ao": 0.72},
}
_MAX_NORMAL_STRENGTH = 10_000.0


@dataclass
class PbrBakeConfig:
    normal_strength: float = 2.2
    detail_weight: float = 0.35
    roughness_base: float = 0.65
    roughness_contrast: float = 0.35
    metallic_hint: float = 0.0
    ao_strength: float = 0.65
    invert_green_y: bool = False
    material_profile: str = "generic"


@dataclass
class PbrBakeResult:
    width: int
    height: int
    normal_rgba: bytes
    orm_rgba: bytes
    height_u8: bytes
    mean_roughness: float
    mean_ao: float


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be finite")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite")
    return result


def _validate_config(config: PbrBakeConfig) -> None:
    if not isinstance(config, PbrBakeConfig):
        raise TypeError("config must be a PbrBakeConfig")
    normal_strength = _finite(config.normal_strength, "normal_strength")
    if not 0.0 <= normal_strength <= _MAX_NORMAL_STRENGTH:
        raise ValueError(f"normal_strength must be between 0 and {_MAX_NORMAL_STRENGTH:g}")
    for name in ("detail_weight", "roughness_base", "roughness_contrast", "metallic_hint", "ao_strength"):
        value = _finite(getattr(config, name), name)
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"{name} must be between 0 and 1")
    if not isinstance(config.invert_green_y, bool):
        raise ValueError("invert_green_y must be bool")
    if config.material_profile not in _PROFILES:
        raise ValueError("unsupported material_profile")


def _validate_rgba(rgba: bytes, width: int, height: int) -> None:
    if isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int) or not isinstance(height, int):
        raise ValueError("width and height must be integers")
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    if not isinstance(rgba, (bytes, bytearray, memoryview)):
        raise TypeError("rgba must be bytes-like")
    expected = width * height * 4
    if len(rgba) != expected:
        raise ValueError("rgba length does not match dimensions")


def _wrap(index: int, size: int) -> int:
    return index % size


def _gray_at(gray: List[float], width: int, height: int, x: int, y: int) -> float:
    return gray[_wrap(y, height) * width + _wrap(x, width)]


def _luminance(rgba: bytes) -> List[float]:
    result: List[float] = []
    for offset in range(0, len(rgba), 4):
        # Rec. 709 luminance gives stable height behavior for colored terrain.
        result.append((0.2126 * rgba[offset] + 0.7152 * rgba[offset + 1] + 0.0722 * rgba[offset + 2]) / 255.0)
    return result


def _scale_gradient(gray: List[float], width: int, height: int, x: int, y: int, radius: int) -> Tuple[float, float]:
    """Return wrapped Scharr-like derivatives at a given scale."""
    r = radius
    # The four-neighbor Scharr approximation is stable for tiny wrapped images.
    left = _gray_at(gray, width, height, x - r, y)
    right = _gray_at(gray, width, height, x + r, y)
    up = _gray_at(gray, width, height, x, y - r)
    down = _gray_at(gray, width, height, x, y + r)
    # Add diagonals to approximate a Scharr response without border branches.
    nw = _gray_at(gray, width, height, x - r, y - r)
    ne = _gray_at(gray, width, height, x + r, y - r)
    sw = _gray_at(gray, width, height, x - r, y + r)
    se = _gray_at(gray, width, height, x + r, y + r)
    gx = (3.0 * (right - left) + (ne - nw) + (se - sw)) / (8.0 * r)
    gy = (3.0 * (down - up) + (sw - nw) + (se - ne)) / (8.0 * r)
    return gx, gy


def _local_stats(gray: List[float], width: int, height: int, x: int, y: int) -> Tuple[float, float]:
    samples: List[float] = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            samples.append(_gray_at(gray, width, height, x + dx, y + dy))
    mean = sum(samples) / len(samples)
    variance = sum((sample - mean) ** 2 for sample in samples) / len(samples)
    return mean, variance


def bake_pbr_from_rgba(
    rgba: bytes,
    width: int,
    height: int,
    config: Optional[PbrBakeConfig] = None,
) -> PbrBakeResult:
    """Bake tangent-space normal, ORM, and height maps from packed RGBA bytes."""
    _validate_rgba(rgba, width, height)
    cfg = config if config is not None else PbrBakeConfig()
    _validate_config(cfg)
    source = bytes(rgba)
    gray = _luminance(source)
    profile = _PROFILES[cfg.material_profile]
    normal_out = bytearray()
    orm_out = bytearray()
    height_out = bytearray()
    roughness_sum = 0.0
    ao_sum = 0.0
    scale_weights = (0.55, 0.30, 0.15)
    scales = (1, 2, 4)

    for y in range(height):
        for x in range(width):
            gradients = [_scale_gradient(gray, width, height, x, y, scale) for scale in scales]
            gx = sum(weight * value[0] for weight, value in zip(scale_weights, gradients))
            gy = sum(weight * value[1] for weight, value in zip(scale_weights, gradients))
            fine_gx, fine_gy = gradients[0]
            gx = (1.0 - cfg.detail_weight) * gx + cfg.detail_weight * fine_gx
            gy = (1.0 - cfg.detail_weight) * gy + cfg.detail_weight * fine_gy
            nx = -gx * cfg.normal_strength
            ny = -gy * cfg.normal_strength
            if cfg.invert_green_y:
                ny = -ny
            length = math.sqrt(nx * nx + ny * ny + 1.0)
            nx /= length
            ny /= length
            nz = 1.0 / length
            normal_out.extend((
                max(0, min(255, int(round(nx * 127.5 + 127.5)))),
                max(0, min(255, int(round(ny * 127.5 + 127.5)))),
                max(0, min(255, int(round(nz * 127.5 + 127.5)))),
                255,
            ))

            center = _gray_at(gray, width, height, x, y)
            local_mean, variance = _local_stats(gray, width, height, x, y)
            variance_norm = min(1.0, math.sqrt(max(0.0, variance)) * 4.0)
            roughness = cfg.roughness_base + cfg.roughness_contrast * variance_norm
            roughness *= profile["roughness"]
            roughness = max(0.0, min(1.0, roughness))
            # Lower-than-neighborhood pixels are treated as crevices.
            crevice = max(0.0, local_mean - center)
            ao = 1.0 - min(1.0, crevice * (2.5 + 2.0 * cfg.detail_weight) * cfg.ao_strength * profile["ao"])
            ao = max(0.0, min(1.0, ao))
            metallic = max(0.0, min(1.0, cfg.metallic_hint * profile["metallic"]))
            orm_out.extend((int(round(ao * 255.0)), int(round(roughness * 255.0)), int(round(metallic * 255.0)), 255))
            height_out.append(max(0, min(255, int(round(center * 255.0)))))
            roughness_sum += roughness
            ao_sum += ao

    count = float(width * height)
    return PbrBakeResult(
        width=width,
        height=height,
        normal_rgba=bytes(normal_out),
        orm_rgba=bytes(orm_out),
        height_u8=bytes(height_out),
        mean_roughness=roughness_sum / count,
        mean_ao=ao_sum / count,
    )


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def _write_png(path: Path, width: int, height: int, pixels: bytes, channels: int) -> None:
    color_type = 6 if channels == 4 else 0
    stride = width * channels
    raw = b"".join(b"\x00" + pixels[row * stride:(row + 1) * stride] for row in range(height))
    payload = b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0))
    payload += _png_chunk(b"IDAT", zlib.compress(raw, 9)) + _png_chunk(b"IEND", b"")
    path.write_bytes(payload)


def _decode_png(data: bytes) -> Tuple[bytes, int, int]:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("unsupported image data")
    pos = 8
    width = height = None
    bit_depth = color_type = None
    compressed = bytearray()
    while pos + 8 <= len(data):
        size = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + size]
        pos += 12 + size
        if kind == b"IHDR":
            width, height, bit_depth, color_type, compression, filt, interlace = struct.unpack(">IIBBBBB", chunk)
            if bit_depth != 8 or compression != 0 or filt != 0 or interlace != 0 or color_type not in (0, 2, 4, 6):
                raise ValueError("unsupported PNG format")
        elif kind == b"IDAT":
            compressed.extend(chunk)
        elif kind == b"IEND":
            break
    if width is None or height is None or bit_depth is None or color_type is None:
        raise ValueError("invalid PNG")
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    stride = width * channels
    decoded = zlib.decompress(bytes(compressed))
    expected = height * (stride + 1)
    if len(decoded) != expected:
        raise ValueError("invalid PNG scanlines")
    rows: List[bytes] = []
    cursor = 0
    for _ in range(height):
        filter_type = decoded[cursor]
        cursor += 1
        current = bytearray(decoded[cursor:cursor + stride])
        cursor += stride
        previous = rows[-1] if rows else bytes(stride)
        for index in range(stride):
            left = current[index - channels] if index >= channels else 0
            up = previous[index]
            up_left = previous[index - channels] if index >= channels else 0
            if filter_type == 1:
                current[index] = (current[index] + left) & 255
            elif filter_type == 2:
                current[index] = (current[index] + up) & 255
            elif filter_type == 3:
                current[index] = (current[index] + ((left + up) // 2)) & 255
            elif filter_type == 4:
                estimate = left + up - up_left
                pa, pb, pc = abs(estimate - left), abs(estimate - up), abs(estimate - up_left)
                predictor = left if pa <= pb and pa <= pc else (up if pb <= pc else up_left)
                current[index] = (current[index] + predictor) & 255
            elif filter_type != 0:
                raise ValueError("unsupported PNG filter")
        rows.append(bytes(current))
    rgba = bytearray()
    for row in rows:
        if color_type == 0:
            for value in row:
                rgba.extend((value, value, value, 255))
        elif color_type == 2:
            for index in range(0, len(row), 3):
                rgba.extend((row[index], row[index + 1], row[index + 2], 255))
        elif color_type == 4:
            for index in range(0, len(row), 2):
                rgba.extend((row[index], row[index], row[index], row[index + 1]))
        else:
            rgba.extend(row)
    return bytes(rgba), width, height


def _decode_bmp(data: bytes) -> Tuple[bytes, int, int]:
    if len(data) < 54 or data[:2] != b"BM":
        raise ValueError("invalid BMP")
    pixel_offset = struct.unpack_from("<I", data, 10)[0]
    dib_size = struct.unpack_from("<I", data, 14)[0]
    if dib_size < 40:
        raise ValueError("unsupported BMP")
    width, raw_height, planes, bits, compression = struct.unpack_from("<iiHHI", data, 18)
    if width <= 0 or raw_height == 0 or planes != 1 or compression != 0 or bits not in (24, 32):
        raise ValueError("unsupported BMP")
    height = abs(raw_height)
    row_stride = ((width * bits + 31) // 32) * 4
    rgba = bytearray(width * height * 4)
    for row in range(height):
        source_row = row if raw_height < 0 else height - 1 - row
        start = pixel_offset + source_row * row_stride
        for x in range(width):
            base = start + x * (bits // 8)
            bytes_per_pixel = bits // 8
            if base + bytes_per_pixel > len(data):
                raise ValueError("truncated BMP")
            out = (row * width + x) * 4
            rgba[out:out + 4] = bytes((data[base + 2], data[base + 1], data[base], data[base + 3] if bits == 32 else 255))
    return bytes(rgba), width, height


def _decode_tga(data: bytes) -> Tuple[bytes, int, int]:
    if len(data) < 18:
        raise ValueError("invalid TGA")
    id_length, color_map_type, image_type = data[0], data[1], data[2]
    if color_map_type != 0 or image_type not in (2, 3, 10, 11):
        raise ValueError("unsupported TGA")
    width, height, bits = struct.unpack_from("<HHB", data, 12)
    if width <= 0 or height <= 0 or bits not in (8, 24, 32):
        raise ValueError("unsupported TGA")
    channels = bits // 8
    start = 18 + id_length
    pixel_count = width * height
    pixels: List[bytes] = []
    cursor = start

    def read_pixel() -> bytes:
        nonlocal cursor
        if cursor + channels > len(data):
            raise ValueError("truncated TGA")
        value = data[cursor:cursor + channels]
        cursor += channels
        return value

    if image_type in (10, 11):
        while len(pixels) < pixel_count:
            if cursor >= len(data):
                raise ValueError("truncated TGA")
            packet = data[cursor]
            cursor += 1
            count = (packet & 0x7F) + 1
            if len(pixels) + count > pixel_count:
                raise ValueError("invalid TGA packet")
            if packet & 0x80:
                value = read_pixel()
                pixels.extend([value] * count)
            else:
                pixels.extend(read_pixel() for _ in range(count))
    else:
        pixels = [read_pixel() for _ in range(pixel_count)]
    origin_top = bool(data[17] & 0x20)
    rgba = bytearray(width * height * 4)
    for row in range(height):
        source_row = row if origin_top else height - 1 - row
        for x in range(width):
            pixel = pixels[source_row * width + x]
            out = (row * width + x) * 4
            if channels == 1:
                rgba[out:out + 4] = bytes((pixel[0], pixel[0], pixel[0], 255))
            else:
                rgba[out:out + 4] = bytes((pixel[2], pixel[1], pixel[0], pixel[3] if channels == 4 else 255))
    return bytes(rgba), width, height


def _load_image(path: Path) -> Tuple[bytes, int, int]:
    try:
        from PIL import Image  # type: ignore
    except Exception:
        Image = None
    if Image is not None:
        try:
            with Image.open(path) as image:
                rgba = image.convert("RGBA")
                return rgba.tobytes(), rgba.width, rgba.height
        except Exception:
            pass
    data = path.read_bytes()
    suffix = path.suffix.lower()
    if suffix == ".png":
        return _decode_png(data)
    if suffix == ".bmp":
        return _decode_bmp(data)
    if suffix == ".tga":
        return _decode_tga(data)
    raise ValueError("unsupported image format")


def _save_rgba_png(path: Path, width: int, height: int, pixels: bytes) -> None:
    try:
        from PIL import Image  # type: ignore
    except Exception:
        Image = None
    if Image is not None:
        Image.frombytes("RGBA", (width, height), pixels).save(path, format="PNG")
    else:
        _write_png(path, width, height, pixels, 4)


def _save_gray_png(path: Path, width: int, height: int, pixels: bytes) -> None:
    try:
        from PIL import Image  # type: ignore
    except Exception:
        Image = None
    if Image is not None:
        Image.frombytes("L", (width, height), pixels).save(path, format="PNG")
    else:
        _write_png(path, width, height, pixels, 1)


def bake_pbr_from_image_file(
    src_path: Union[str, Path],
    out_dir: Union[str, Path],
    config: Optional[PbrBakeConfig] = None,
) -> Dict[str, Path]:
    source_path = Path(src_path)
    output_dir = Path(out_dir)
    rgba, width, height = _load_image(source_path)
    result = bake_pbr_from_rgba(rgba, width, height, config)
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = source_path.stem
    normal_path = output_dir / f"{stem}_n.png"
    orm_path = output_dir / f"{stem}_orm.png"
    height_path = output_dir / f"{stem}_h.png"
    _save_rgba_png(normal_path, width, height, result.normal_rgba)
    _save_rgba_png(orm_path, width, height, result.orm_rgba)
    _save_gray_png(height_path, width, height, result.height_u8)
    return {"normal": normal_path, "orm": orm_path, "height": height_path}


def batch_bake_directory(
    src_dir: Union[str, Path],
    out_dir: Union[str, Path],
    config: Optional[PbrBakeConfig] = None,
) -> List[Dict[str, Any]]:
    source_dir = Path(src_dir)
    if not source_dir.is_dir():
        raise ValueError("src_dir must be a directory")
    results: List[Dict[str, Any]] = []
    for path in sorted(source_dir.iterdir(), key=lambda item: item.name.lower()):
        if path.is_file() and path.suffix.lower() in {".png", ".tga", ".bmp"}:
            outputs = bake_pbr_from_image_file(path, out_dir, config)
            results.append({"source": path, **outputs})
    return results


__all__ = [
    "PbrBakeConfig",
    "PbrBakeResult",
    "bake_pbr_from_rgba",
    "bake_pbr_from_image_file",
    "batch_bake_directory",
]
