"""Texture-to-PBR baking helpers for War3 diffuse textures.

The implementation is deliberately self-contained.  Pillow is used when it is
available for broad image-format support, while PNG writing and basic PNG/TGA/
BMP reading remain available through the standard library.
"""

from __future__ import annotations

import json
import math
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union


_PROFILES = {
    "generic": {"roughness": 1.0, "roughness_gamma": 1.0, "metallic": 0.0, "ao": 1.0},
    "terrain_grass": {"roughness": 1.08, "roughness_gamma": 0.94, "metallic": 0.05, "ao": 1.08},
    "stone_brick": {"roughness": 1.12, "roughness_gamma": 0.92, "metallic": 0.02, "ao": 1.18},
    "metal_armor": {"roughness": 0.78, "roughness_gamma": 1.08, "metallic": 1.0, "ao": 0.82},
    "wood_bark": {"roughness": 1.05, "roughness_gamma": 0.96, "metallic": 0.02, "ao": 1.02},
    "water_ice": {"roughness": 0.52, "roughness_gamma": 1.05, "metallic": 0.0, "ao": 0.72},
    "metal": {"roughness": 0.74, "roughness_gamma": 1.08, "metallic": 1.0, "ao": 0.80},
    "stone": {"roughness": 1.12, "roughness_gamma": 0.92, "metallic": 0.02, "ao": 1.18},
    "foliage": {"roughness": 1.04, "roughness_gamma": 0.96, "metallic": 0.02, "ao": 1.06},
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
    normal_contrast: float = 1.0
    micro_detail_strength: float = 0.35
    micro_detail_contrast: float = 1.0
    # War3 diffuse assets are sRGB encoded.  Derivatives and cavity statistics
    # must be formed in linear space for the Linear HDR render path.
    linearize_input: bool = True


@dataclass
class PbrBakeResult:
    width: int
    height: int
    normal_rgba: bytes
    orm_rgba: bytes
    height_u8: bytes
    mean_roughness: float
    mean_ao: float
    # kStage1SingleOpaquePbrPs20 layout: R=Nx, G=Ny, B=roughness, A=cavity AO.
    pbr_rgba: bytes = b""


@dataclass(frozen=True)
class MipLevel:
    level: int
    width: int
    height: int
    rgba: bytes


@dataclass(frozen=True)
class TextureBudgetReport:
    valid: bool
    total_bytes: int
    max_bytes: int
    level_count: int
    per_level_bytes: Tuple[int, ...]
    reasons: Tuple[str, ...] = ()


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
    for name in (
        "detail_weight",
        "roughness_base",
        "roughness_contrast",
        "metallic_hint",
        "ao_strength",
        "micro_detail_strength",
    ):
        value = _finite(getattr(config, name), name)
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"{name} must be between 0 and 1")
    for name in ("normal_contrast", "micro_detail_contrast"):
        value = _finite(getattr(config, name), name)
        if not 0.05 <= value <= 4.0:
            raise ValueError(f"{name} must be between 0.05 and 4")
    if not isinstance(config.invert_green_y, bool):
        raise ValueError("invert_green_y must be bool")
    if not isinstance(config.linearize_input, bool):
        raise ValueError("linearize_input must be bool")
    if not isinstance(config.material_profile, str) or config.material_profile not in _PROFILES:
        raise ValueError("unsupported material_profile")


def _validate_rgba(rgba: bytes, width: int, height: int) -> None:
    if isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int) or not isinstance(height, int):
        raise ValueError("width and height must be integers")
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    if width > _MAX_DIFFUSE_DIMENSION or height > _MAX_DIFFUSE_DIMENSION:
        raise ValueError("texture dimensions exceed the 1024px engine cap")
    if not isinstance(rgba, (bytes, bytearray, memoryview)):
        raise TypeError("rgba must be bytes-like")
    expected = width * height * 4
    if len(rgba) != expected:
        raise ValueError("rgba length does not match dimensions")


def _wrap(index: int, size: int) -> int:
    return index % size


def _gray_at(gray: List[float], width: int, height: int, x: int, y: int) -> float:
    return gray[_wrap(y, height) * width + _wrap(x, width)]


def _luminance(rgba: bytes, linearize: bool = True) -> List[float]:
    result: List[float] = []
    for offset in range(0, len(rgba), 4):
        # Decode sRGB before Rec. 709 weighting so height and roughness remain
        # physically meaningful when consumed by the Linear HDR shader path.
        channels = [rgba[offset + index] / 255.0 for index in range(3)]
        if linearize:
            channels = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
        result.append(0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2])
    return result


def _scale_gradient(gray: List[float], width: int, height: int, x: int, y: int, radius: int) -> Tuple[float, float]:
    """Return a wrapped Sobel derivative at a given octave scale."""
    r = radius
    nw = _gray_at(gray, width, height, x - r, y - r)
    n = _gray_at(gray, width, height, x, y - r)
    ne = _gray_at(gray, width, height, x + r, y - r)
    w = _gray_at(gray, width, height, x - r, y)
    e = _gray_at(gray, width, height, x + r, y)
    sw = _gray_at(gray, width, height, x - r, y + r)
    s = _gray_at(gray, width, height, x, y + r)
    se = _gray_at(gray, width, height, x + r, y + r)
    gx = (ne + 2.0 * e + se - nw - 2.0 * w - sw) / (8.0 * r)
    gy = (sw + 2.0 * s + se - nw - 2.0 * n - ne) / (8.0 * r)
    return gx, gy


def _contrast(value: float, contrast: float) -> float:
    """Apply a bounded signed contrast curve to a normalized derivative."""
    if not math.isfinite(value):
        return 0.0
    magnitude = min(1.0, abs(value))
    return math.copysign(magnitude ** contrast, value) if magnitude else 0.0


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
    gray = _luminance(source, cfg.linearize_input)
    profile = _PROFILES[cfg.material_profile]
    normal_out = bytearray()
    pbr_out = bytearray()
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
            # The difference between the first two octaves isolates micro detail.
            micro_gx = gradients[0][0] - gradients[1][0]
            micro_gy = gradients[0][1] - gradients[1][1]
            gx += cfg.micro_detail_strength * micro_gx
            gy += cfg.micro_detail_strength * micro_gy
            gx = _contrast(gx, cfg.normal_contrast)
            gy = _contrast(gy, cfg.normal_contrast)
            gx *= cfg.micro_detail_contrast
            gy *= cfg.micro_detail_contrast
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
            roughness = roughness ** profile["roughness_gamma"]
            roughness *= profile["roughness"]
            roughness = max(0.0, min(1.0, roughness))
            # Average larger wrapped neighborhoods to estimate cavity occlusion.
            octave_means = []
            for radius in (1, 2, 4):
                total = 0.0
                for oy in (-radius, 0, radius):
                    for ox in (-radius, 0, radius):
                        total += _gray_at(gray, width, height, x + ox, y + oy)
                octave_means.append(total / 9.0)
            crevice = max(0.0, sum(octave_means) / len(octave_means) - center)
            ao = 1.0 - min(1.0, crevice * (2.5 + 2.0 * cfg.detail_weight) * cfg.ao_strength * profile["ao"])
            ao = max(0.0, min(1.0, ao))
            # A metal profile is physically metallic by default.  A positive
            # hint remains an explicit caller override.
            metallic_hint = cfg.metallic_hint if cfg.metallic_hint > 0.0 else profile["metallic"]
            metallic = max(0.0, min(1.0, metallic_hint))
            orm_out.extend((int(round(ao * 255.0)), int(round(roughness * 255.0)), int(round(metallic * 255.0)), 255))
            pbr_out.extend((
                max(0, min(255, int(round(nx * 127.5 + 127.5)))),
                max(0, min(255, int(round(ny * 127.5 + 127.5)))),
                int(round(roughness * 255.0)),
                int(round(ao * 255.0)),
            ))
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
        pbr_rgba=bytes(pbr_out),
    )


# ---------------------------------------------------------------------------
# War3 texture runtime helpers.  All paths have a pure-Python implementation,
# with optional NumPy left to callers that need bulk throughput.
# ---------------------------------------------------------------------------

_MAX_DIFFUSE_DIMENSION = 1024
_MAX_AUX_DIMENSION = 512
_MAX_TEXTURE_BYTES = 64 * 1024 * 1024


def srgb_u8_to_linear_f32(rgba: bytes, convert_alpha: bool = False) -> List[float]:
    if not isinstance(rgba, (bytes, bytearray, memoryview)) or len(rgba) % 4:
        raise ValueError("rgba must contain complete RGBA texels")
    result: List[float] = []
    for offset in range(0, len(rgba), 4):
        for channel in range(4):
            value = rgba[offset + channel] / 255.0
            if channel < 3 or convert_alpha:
                value = value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
            result.append(value)
    return result


def linear_f32_to_srgb_u8(values: Sequence[float], *, convert_alpha: bool = False) -> bytes:
    if len(values) % 4:
        raise ValueError("linear values must contain complete RGBA texels")
    output = bytearray()
    for offset in range(0, len(values), 4):
        for channel in range(4):
            value = float(values[offset + channel])
            if not math.isfinite(value):
                raise ValueError("linear values must be finite")
            value = max(0.0, min(1.0, value))
            if channel < 3 or convert_alpha:
                value = 12.92 * value if value <= 0.0031308 else 1.055 * (value ** (1.0 / 2.4)) - 0.055
            output.append(max(0, min(255, int(round(value * 255.0)))))
    return bytes(output)


def merge_metallic_roughness_rgba(
    metallic_rgba: bytes,
    roughness_rgba: bytes,
    width: int,
    height: int,
    ao_rgba: Optional[bytes] = None,
    metallic_channel: int = 0,
    roughness_channel: int = 0,
    ao_channel: int = 0,
) -> bytes:
    _validate_rgba(metallic_rgba, width, height)
    _validate_rgba(roughness_rgba, width, height)
    if ao_rgba is not None:
        _validate_rgba(ao_rgba, width, height)
    for name, channel in (("metallic_channel", metallic_channel), ("roughness_channel", roughness_channel), ("ao_channel", ao_channel)):
        if isinstance(channel, bool) or not isinstance(channel, int) or channel < 0 or channel > 3:
            raise ValueError(f"{name} must be between 0 and 3")
    output = bytearray(width * height * 4)
    for pixel in range(width * height):
        output[pixel * 4] = ao_rgba[pixel * 4 + ao_channel] if ao_rgba is not None else 255
        output[pixel * 4 + 1] = roughness_rgba[pixel * 4 + roughness_channel]
        output[pixel * 4 + 2] = metallic_rgba[pixel * 4 + metallic_channel]
        output[pixel * 4 + 3] = 255
    return bytes(output)


def _srgb_to_linear(value: int) -> float:
    normalized = value / 255.0
    return normalized / 12.92 if normalized <= 0.04045 else ((normalized + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(value: float) -> int:
    if not math.isfinite(value):
        raise ValueError("linear color value must be finite")
    clamped = max(0.0, min(1.0, value))
    encoded = 12.92 * clamped if clamped <= 0.0031308 else 1.055 * (clamped ** (1.0 / 2.4)) - 0.055
    return max(0, min(255, int(round(encoded * 255.0))))


def _bessel_i0(value: float) -> float:
    term = 1.0
    total = 1.0
    half = value * 0.5
    for order in range(1, 25):
        term *= (half / order) ** 2
        total += term
        if term <= total * 1.0e-12:
            break
    return total


def _kaiser_weight(distance: float, radius: float, alpha: float) -> float:
    absolute = abs(distance)
    if absolute > radius:
        return 0.0
    sinc_arg = math.pi * distance
    sinc = 1.0 if abs(sinc_arg) <= 1.0e-12 else math.sin(sinc_arg) / sinc_arg
    window_arg = alpha * math.sqrt(max(0.0, 1.0 - (absolute / radius) ** 2))
    return sinc * (_bessel_i0(window_arg) / _bessel_i0(alpha))


def generate_mip_pyramid(
    rgba: bytes,
    width: int,
    height: int,
    filter_mode: str = "box",
    srgb: bool = True,
    max_levels: Optional[int] = None,
    kaiser_alpha: float = 4.0,
    kaiser_radius: float = 3.0,
) -> List[MipLevel]:
    _validate_rgba(rgba, width, height)
    if filter_mode not in {"box", "kaiser"}:
        raise ValueError("filter_mode must be 'box' or 'kaiser'")
    try:
        if isinstance(kaiser_alpha, bool) or isinstance(kaiser_radius, bool):
            raise TypeError
        safe_kaiser_alpha = float(kaiser_alpha)
        safe_kaiser_radius = float(kaiser_radius)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid Kaiser parameters") from exc
    if (
        not math.isfinite(safe_kaiser_alpha) or safe_kaiser_alpha < 0.0 or safe_kaiser_alpha > 64.0
        or not math.isfinite(safe_kaiser_radius) or safe_kaiser_radius < 1.0 or safe_kaiser_radius > 64.0
    ):
        raise ValueError("invalid Kaiser parameters")
    if max_levels is None:
        level_limit = 64
    else:
        if isinstance(max_levels, bool) or not isinstance(max_levels, int):
            raise ValueError("max_levels must be an integer")
        try:
            level_limit = max(1, min(64, max_levels))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("max_levels must be an integer") from exc
    levels = [MipLevel(0, width, height, bytes(rgba))]
    current = bytes(rgba)
    current_w, current_h = width, height
    level = 1
    while (current_w > 1 or current_h > 1) and level < level_limit:
        next_w, next_h = max(1, current_w // 2), max(1, current_h // 2)
        out = bytearray(next_w * next_h * 4)
        for y in range(next_h):
            for x in range(next_w):
                samples: List[Tuple[int, int, int, int]] = []
                if filter_mode == "box":
                    coords = ((min(current_w - 1, x * 2 + dx), min(current_h - 1, y * 2 + dy)) for dy in (0, 1) for dx in (0, 1))
                    weighted_coords = None
                else:
                    center_x = (x + 0.5) * current_w / next_w - 0.5
                    center_y = (y + 0.5) * current_h / next_h - 0.5
                    weighted_coords = []
                    start_x, end_x = math.floor(center_x - kaiser_radius), math.ceil(center_x + kaiser_radius)
                    start_y, end_y = math.floor(center_y - kaiser_radius), math.ceil(center_y + kaiser_radius)
                    for sample_y in range(start_y, end_y + 1):
                        for sample_x in range(start_x, end_x + 1):
                            weight = _kaiser_weight(sample_x - center_x, safe_kaiser_radius, safe_kaiser_alpha) * _kaiser_weight(sample_y - center_y, safe_kaiser_radius, safe_kaiser_alpha)
                            if weight:
                                weighted_coords.append((min(current_w - 1, max(0, sample_x)), min(current_h - 1, max(0, sample_y)), weight))
                    if not weighted_coords:
                        weighted_coords = [(min(current_w - 1, max(0, int(round(center_x)))), min(current_h - 1, max(0, int(round(center_y)))), 1.0)]
                    coords = ((sample_x, sample_y) for sample_x, sample_y, _weight in weighted_coords)
                for sx, sy in coords:
                    pos = (sy * current_w + sx) * 4
                    samples.append((current[pos], current[pos + 1], current[pos + 2], current[pos + 3]))
                if filter_mode == "kaiser" and weighted_coords:
                    total_weight = sum(item[2] for item in weighted_coords)
                else:
                    total_weight = float(len(samples))
                if not math.isfinite(total_weight) or abs(total_weight) <= 1.0e-12:
                    raise ValueError("mipmap filter produced an invalid weight sum")
                for channel in range(4):
                    if channel < 3 and srgb:
                        if filter_mode == "kaiser" and weighted_coords:
                            value = sum(_srgb_to_linear(sample[channel]) * item[2] for sample, item in zip(samples, weighted_coords)) / total_weight
                        else:
                            value = sum(_srgb_to_linear(sample[channel]) for sample in samples) / total_weight
                        encoded = _linear_to_srgb(value)
                    else:
                        if filter_mode == "kaiser" and weighted_coords:
                            value = sum(sample[channel] * item[2] for sample, item in zip(samples, weighted_coords)) / total_weight
                        else:
                            value = sum(sample[channel] for sample in samples) / total_weight
                        encoded = int(round(value))
                    out[(y * next_w + x) * 4 + channel] = max(0, min(255, encoded))
        current = bytes(out)
        current_w, current_h = next_w, next_h
        levels.append(MipLevel(level, current_w, current_h, current))
        level += 1
    return levels


def _rgb565_unpack(value: int) -> Tuple[int, int, int]:
    r = (value >> 11) & 31
    g = (value >> 5) & 63
    b = value & 31
    return ((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2))


def _rgb565_pack(r: int, g: int, b: int) -> int:
    return ((max(0, min(255, r)) >> 3) << 11) | ((max(0, min(255, g)) >> 2) << 5) | (max(0, min(255, b)) >> 3)


def _bc1_block(pixels: Sequence[Tuple[int, int, int]], alpha: Optional[Sequence[int]] = None, alpha_threshold: int = 128) -> bytes:
    if len(pixels) != 16:
        raise ValueError("BC1 blocks require 16 pixels")
    if alpha is not None and len(alpha) != 16:
        raise ValueError("BC1 alpha blocks require 16 values")
    minimum = tuple(min(pixel[channel] for pixel in pixels) for channel in range(3))
    maximum = tuple(max(pixel[channel] for pixel in pixels) for channel in range(3))
    c_min, c_max = _rgb565_pack(*minimum), _rgb565_pack(*maximum)
    punchthrough = alpha is not None and any(value < alpha_threshold for value in alpha)
    if punchthrough:
        if c_min > c_max:
            c_min, c_max = c_max, c_min
        palette = [_rgb565_unpack(c_min), _rgb565_unpack(c_max), tuple((a + b) // 2 for a, b in zip(_rgb565_unpack(c_min), _rgb565_unpack(c_max)))]
        mask = 0
        for idx, pixel in enumerate(pixels):
            if alpha[idx] < alpha_threshold:
                choice = 3
            else:
                choice = min(range(3), key=lambda candidate: sum((pixel[c] - palette[candidate][c]) ** 2 for c in range(3)))
            mask |= choice << (idx * 2)
    else:
        if c_min == c_max:
            c0 = c_min if c_min > 0 else 1
            c1 = c_min - 1 if c_min > 0 else 0
            return struct.pack("<HHI", c0, c1, 0)
        c0, c1 = max(c_min, c_max), min(c_min, c_max)
        first, second = _rgb565_unpack(c0), _rgb565_unpack(c1)
        palette = [first, second, tuple((2 * a + b) // 3 for a, b in zip(first, second)), tuple((a + 2 * b) // 3 for a, b in zip(first, second))]
        mask = 0
        for idx, pixel in enumerate(pixels):
            choice = min(range(4), key=lambda candidate: sum((pixel[c] - palette[candidate][c]) ** 2 for c in range(3)))
            mask |= choice << (idx * 2)
        c_min, c_max = c0, c1
    return struct.pack("<HHI", c_min, c_max, mask)


def _bc3_alpha_block(alpha: Sequence[int]) -> bytes:
    if len(alpha) != 16:
        raise ValueError("BC3 alpha blocks require 16 values")
    a0, a1 = max(alpha), min(alpha)
    if a0 == a1:
        return struct.pack("<BBQ", a0, a1, 0)[:8]
    palette = [a0, a1] + [int(round(((7 - k) * a0 + k * a1) / 7.0)) for k in range(1, 7)]
    bits = 0
    for idx, value in enumerate(alpha):
        choice = min(range(8), key=lambda candidate: abs(value - palette[candidate]))
        bits |= choice << (idx * 3)
    return bytes((a0, a1)) + bits.to_bytes(6, "little")


def _block_pixels(rgba: bytes, width: int, height: int, block_x: int, block_y: int) -> Tuple[List[Tuple[int, int, int]], List[int]]:
    pixels: List[Tuple[int, int, int]] = []
    alpha: List[int] = []
    for local_y in range(4):
        for local_x in range(4):
            x, y = min(width - 1, block_x * 4 + local_x), min(height - 1, block_y * 4 + local_y)
            offset = (y * width + x) * 4
            pixels.append((rgba[offset], rgba[offset + 1], rgba[offset + 2]))
            alpha.append(rgba[offset + 3])
    return pixels, alpha


def encode_dxt1(rgba: bytes, width: int, height: int, punchthrough_alpha: bool = False, alpha_threshold: int = 128) -> bytes:
    _validate_rgba(rgba, width, height)
    if not isinstance(punchthrough_alpha, bool):
        raise ValueError("punchthrough_alpha must be bool")
    if isinstance(alpha_threshold, bool) or not isinstance(alpha_threshold, int) or not 0 <= alpha_threshold <= 255:
        raise ValueError("alpha_threshold must be between 0 and 255")
    output = bytearray()
    source = bytes(rgba)
    for block_y in range((height + 3) // 4):
        for block_x in range((width + 3) // 4):
            pixels, alpha = _block_pixels(source, width, height, block_x, block_y)
            output.extend(_bc1_block(pixels, alpha if punchthrough_alpha else None, alpha_threshold))
    return bytes(output)


def encode_dxt5(rgba: bytes, width: int, height: int) -> bytes:
    _validate_rgba(rgba, width, height)
    output = bytearray()
    source = bytes(rgba)
    for block_y in range((height + 3) // 4):
        for block_x in range((width + 3) // 4):
            pixels, alpha = _block_pixels(source, width, height, block_x, block_y)
            output.extend(_bc3_alpha_block(alpha))
            output.extend(_bc1_block(pixels))
    return bytes(output)


def validate_texture_budget(
    width: int,
    height: int,
    fmt: str = "BC3",
    include_mips: bool = True,
    max_levels: Optional[int] = None,
    max_bytes: int = _MAX_TEXTURE_BYTES,
    max_dimension: int = _MAX_DIFFUSE_DIMENSION,
    require_multiple_of_4: bool = False,
) -> TextureBudgetReport:
    if isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int) or not isinstance(height, int) or width <= 0 or height <= 0:
        raise ValueError("texture dimensions must be positive integers")
    if not isinstance(include_mips, bool):
        raise ValueError("include_mips must be bool")
    if isinstance(max_dimension, bool) or not isinstance(max_dimension, int) or max_dimension <= 0:
        raise ValueError("max_dimension must be a positive integer")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise ValueError("max_bytes must be a positive integer")
    normalized_format = str(fmt).upper()
    bpp = {"RGBA8": 32, "RGB8": 24, "R8": 8, "BC1": 4, "DXT1": 4, "BC3": 8, "DXT5": 8}.get(normalized_format)
    if bpp is None:
        raise ValueError("unsupported texture format")
    reasons: List[str] = []
    if width > max_dimension or height > max_dimension:
        reasons.append("dimension exceeds engine cap")
    if normalized_format in {"BC1", "DXT1", "BC3", "DXT5"} and require_multiple_of_4 and (width % 4 or height % 4):
        reasons.append("block-compressed dimensions must be multiples of four")
    levels: List[Tuple[int, int]] = [(width, height)]
    if include_mips:
        if max_levels is None:
            level_limit = None
        else:
            if isinstance(max_levels, bool) or not isinstance(max_levels, int):
                raise ValueError("max_levels must be an integer")
            try:
                level_limit = max(1, max_levels)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("max_levels must be an integer") from exc
        while levels[-1] != (1, 1) and (level_limit is None or len(levels) < level_limit):
            prev_w, prev_h = levels[-1]
            levels.append((max(1, prev_w // 2), max(1, prev_h // 2)))
    per_level: List[int] = []
    for level_w, level_h in levels:
        if normalized_format in {"BC1", "DXT1", "BC3", "DXT5"}:
            block_bytes = 8 if normalized_format in {"BC1", "DXT1"} else 16
            per_level.append(max(1, (level_w + 3) // 4) * max(1, (level_h + 3) // 4) * block_bytes)
        else:
            per_level.append(level_w * level_h * (bpp // 8))
    total = sum(per_level)
    if total > max_bytes:
        reasons.append("estimated texture memory exceeds budget")
    return TextureBudgetReport(not reasons, total, int(max_bytes), len(levels), tuple(per_level), tuple(reasons))


def validate_war3_texture_budget(width: int, height: int, texture_kind: str = "diffuse", fmt: str = "BC3", include_mips: bool = True) -> TextureBudgetReport:
    kind = str(texture_kind).lower().replace("-", "_")
    if kind not in {"diffuse", "normal", "normal_roughness", "metallic_roughness", "orm", "height"}:
        raise ValueError("unsupported texture kind")
    cap = _MAX_DIFFUSE_DIMENSION if kind == "diffuse" else _MAX_AUX_DIMENSION
    return validate_texture_budget(width, height, fmt=fmt, include_mips=include_mips, max_dimension=cap)


def compress_texture_dxt(
    rgba: bytes,
    width: int,
    height: int,
    fmt: str = "DXT5",
    *,
    mip_filter: str = "box",
    srgb: bool = True,
    texture_kind: str = "diffuse",
) -> Dict[str, Any]:
    budget = validate_war3_texture_budget(width, height, texture_kind, fmt, include_mips=True)
    if not budget.valid:
        raise ValueError("texture exceeds War3 budget: " + "; ".join(budget.reasons))
    levels = generate_mip_pyramid(rgba, width, height, filter_mode=mip_filter, srgb=srgb)
    normalized_format = str(fmt).upper()
    compressed_levels: List[bytes] = []
    for level in levels:
        compressed_levels.append(encode_dxt1(level.rgba, level.width, level.height) if normalized_format in {"BC1", "DXT1"} else encode_dxt5(level.rgba, level.width, level.height))
    return {"format": "BC1" if normalized_format in {"BC1", "DXT1"} else "BC3", "width": width, "height": height, "mip_count": len(levels), "mips": compressed_levels, "data": b"".join(compressed_levels), "budget": budget}


def estimate_texture_memory(width: int, height: int, fmt: str = "BC3", include_mips: bool = True) -> int:
    """Return the bounded byte estimate used by the War3 import budget."""
    return validate_texture_budget(width, height, fmt=fmt, include_mips=include_mips).total_bytes


def bake_pbr_and_compress(
    rgba: bytes,
    width: int,
    height: int,
    config: Optional[PbrBakeConfig] = None,
    *,
    diffuse_format: str = "BC1",
    auxiliary_format: str = "BC3",
) -> Dict[str, Any]:
    """Bake PBR channels and return budget-checked compressed payloads."""
    result = bake_pbr_from_rgba(rgba, width, height, config)
    aux_width, aux_height = width, height
    aux_normal, aux_orm = result.normal_rgba, result.orm_rgba
    while aux_width > _MAX_AUX_DIMENSION or aux_height > _MAX_AUX_DIMENSION:
        normal_level = generate_mip_pyramid(aux_normal, aux_width, aux_height, srgb=False, max_levels=2)[-1]
        orm_level = generate_mip_pyramid(aux_orm, aux_width, aux_height, srgb=False, max_levels=2)[-1]
        aux_normal, aux_orm = normal_level.rgba, orm_level.rgba
        aux_width, aux_height = normal_level.width, normal_level.height
    return {
        "result": result,
        "diffuse": compress_texture_dxt(bytes(rgba), width, height, diffuse_format, srgb=True, texture_kind="diffuse"),
        "normal": compress_texture_dxt(aux_normal, aux_width, aux_height, auxiliary_format, srgb=False, texture_kind="normal"),
        "metallic_roughness": compress_texture_dxt(aux_orm, aux_width, aux_height, auxiliary_format, srgb=False, texture_kind="metallic_roughness"),
        "auxiliary_dimensions": (aux_width, aux_height),
    }


# Common spelling aliases retained as additive helpers for importers.
compress_dxt1 = encode_dxt1
compress_dxt5 = encode_dxt5
generate_mipmaps = generate_mip_pyramid


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def _write_png(path: Path, width: int, height: int, pixels: bytes, channels: int) -> None:
    if width <= 0 or height <= 0 or channels not in (1, 4):
        raise ValueError("PNG dimensions and channels must be valid")
    if not isinstance(pixels, (bytes, bytearray, memoryview)) or len(pixels) != width * height * channels:
        raise ValueError("PNG pixel data does not match dimensions")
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
    saw_iend = False
    while pos < len(data):
        if pos + 12 > len(data):
            raise ValueError("truncated PNG chunk header")
        size = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        if size > len(data) - pos - 12:
            raise ValueError("truncated PNG chunk")
        chunk = data[pos + 8:pos + 8 + size]
        expected_crc = struct.unpack(">I", data[pos + 8 + size:pos + 12 + size])[0]
        actual_crc = zlib.crc32(kind + chunk) & 0xFFFFFFFF
        if expected_crc != actual_crc:
            raise ValueError("PNG chunk CRC mismatch")
        pos += 12 + size
        if kind == b"IHDR":
            if len(chunk) != 13:
                raise ValueError("invalid PNG IHDR chunk")
            width, height, bit_depth, color_type, compression, filt, interlace = struct.unpack(">IIBBBBB", chunk)
            if bit_depth != 8 or compression != 0 or filt != 0 or interlace != 0 or color_type not in (0, 2, 4, 6):
                raise ValueError("unsupported PNG format")
            if width <= 0 or height <= 0 or width > _MAX_DIFFUSE_DIMENSION or height > _MAX_DIFFUSE_DIMENSION or width * height > 4_194_304:
                raise ValueError("PNG dimensions exceed the engine cap")
        elif kind == b"IDAT":
            if len(compressed) + size > 16 * 1024 * 1024:
                raise ValueError("PNG compressed payload exceeds safety cap")
            compressed.extend(chunk)
        elif kind == b"IEND":
            if size != 0:
                raise ValueError("invalid PNG IEND chunk")
            saw_iend = True
            break
    if not saw_iend or pos != len(data) or width is None or height is None or bit_depth is None or color_type is None:
        raise ValueError("invalid PNG")
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    stride = width * channels
    expected = height * (stride + 1)
    decompressor = zlib.decompressobj()
    try:
        decoded = decompressor.decompress(bytes(compressed), expected + 1)
        if len(decoded) < expected:
            decoded += decompressor.flush(expected + 1 - len(decoded))
    except zlib.error as exc:
        raise ValueError("invalid PNG zlib stream") from exc
    if len(decoded) != expected or not decompressor.eof or decompressor.unconsumed_tail or decompressor.unused_data:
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
    if width > _MAX_DIFFUSE_DIMENSION or height > _MAX_DIFFUSE_DIMENSION or width * height > 4_194_304:
        raise ValueError("BMP dimensions exceed the engine cap")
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
    if width > _MAX_DIFFUSE_DIMENSION or height > _MAX_DIFFUSE_DIMENSION or width * height > 4_194_304:
        raise ValueError("TGA dimensions exceed the engine cap")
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
        if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("image file exceeds the 16 MiB import limit")
    except OSError as exc:
        raise ValueError("unable to stat image file") from exc
    try:
        from PIL import Image  # type: ignore
    except Exception:
        Image = None
    if Image is not None:
        try:
            with Image.open(path) as image:
                if image.width <= 0 or image.height <= 0 or image.width > _MAX_DIFFUSE_DIMENSION or image.height > _MAX_DIFFUSE_DIMENSION:
                    raise ValueError("image dimensions exceed the 1024px diffuse cap")
                rgba = image.convert("RGBA")
                return rgba.tobytes(), rgba.width, rgba.height
        except ValueError as exc:
            if "1024px diffuse cap" in str(exc):
                raise
        except (OSError, ImportError):
            pass
    data = path.read_bytes()
    suffix = path.suffix.lower()
    if suffix == ".png":
        result = _decode_png(data)
    elif suffix == ".bmp":
        result = _decode_bmp(data)
    elif suffix == ".tga":
        result = _decode_tga(data)
    else:
        raise ValueError("unsupported image format")
    if result[1] > _MAX_DIFFUSE_DIMENSION or result[2] > _MAX_DIFFUSE_DIMENSION:
        raise ValueError("image dimensions exceed the 1024px diffuse cap")
    return result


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


def _save_pbr_png(path: Path, width: int, height: int, pixels: bytes) -> None:
    """Write the shader-facing R=Nx, G=Ny, B=roughness, A=cavity AO pack."""
    _validate_rgba(pixels, width, height)
    _save_rgba_png(path, width, height, pixels)


_X64_MAX_DIMENSION = 4096
_MAX_X64_TOTAL_OUTPUT_BYTES = 128 * 1024 * 1024
_X64_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tga"}
_X64_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}


def _resize_rgba_for_x64(pixels: bytes, width: int, height: int, size: int) -> bytes:
    """Resize an RGBA image without changing its channel color space."""
    if (
        isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int) or not isinstance(height, int)
        or width <= 0 or height <= 0 or width > _X64_MAX_DIMENSION or height > _X64_MAX_DIMENSION
    ):
        raise ValueError(f"source dimensions must be integers between 1 and {_X64_MAX_DIMENSION}")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0 or size > _X64_MAX_DIMENSION:
        raise ValueError(f"size must be an integer between 1 and {_X64_MAX_DIMENSION}")
    if len(pixels) != width * height * 4:
        raise ValueError("RGBA pixel data does not match dimensions")
    if size * size * 4 > _MAX_X64_TOTAL_OUTPUT_BYTES // 2:
        raise ValueError("resized texture exceeds the safe memory budget")
    if width == size and height == size:
        return bytes(pixels)
    try:
        from PIL import Image  # type: ignore
    except Exception:
        Image = None
    if Image is not None:
        image = Image.frombytes("RGBA", (width, height), bytes(pixels))
        resampling = getattr(Image, "Resampling", Image)
        # Nearest-neighbour keeps linear ORM/data channels exact and avoids
        # introducing out-of-range ringing into packed material values.
        filter_mode = getattr(resampling, "NEAREST", 0)
        return image.resize((size, size), filter_mode).tobytes()

    output = bytearray(size * size * 4)
    for y in range(size):
        y0 = min(height - 1, int((y + 0.5) * height / size))
        for x in range(size):
            x0 = min(width - 1, int((x + 0.5) * width / size))
            out_offset = (y * size + x) * 4
            for channel in range(4):
                output[out_offset + channel] = pixels[(y0 * width + x0) * 4 + channel]
    return bytes(output)


def _resize_channel_for_x64(values: bytes, width: int, height: int, size: int) -> bytes:
    if len(values) != width * height:
        raise ValueError("channel data does not match dimensions")
    rgba = bytearray(width * height * 4)
    for index, value in enumerate(values):
        rgba[index * 4:index * 4 + 4] = bytes((value, value, value, 255))
    return _resize_rgba_for_x64(bytes(rgba), width, height, size)[::4]


def _x64_image_candidates(source_dir: Path) -> List[Path]:
    root = source_dir.resolve()
    paths: List[Path] = []
    for path in source_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in _X64_IMAGE_EXTENSIONS:
            continue
        try:
            path.resolve().relative_to(root)
        except (OSError, ValueError):
            continue
        paths.append(path)
    return sorted(
        paths,
        key=lambda path: path.relative_to(source_dir).as_posix().lower(),
    )


def _is_within_directory(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root)
    except (OSError, ValueError):
        return False
    return True


def _find_x64_map(source_dir: Path, material_name: str, kind: str, candidates: Sequence[Path]) -> Optional[Path]:
    by_stem: Dict[str, Path] = {}
    for path in candidates:
        by_stem.setdefault(path.stem.lower(), path)
    name = material_name.lower()
    preferred = {
        "albedo": (f"{name}_albedo", f"{name}_diffuse", f"{name}_basecolor", f"{name}_base_color", name, "albedo", "diffuse", "basecolor", "base_color"),
        "normal": (f"{name}_normal", f"{name}_n", "normal", "normal_map"),
        "orm": (f"{name}_orm", "orm"),
        "metallic_roughness": (f"{name}_metallic_roughness", "metallic_roughness"),
        "ao": (f"{name}_ao", "ao", "ambient_occlusion", "occlusion"),
        "roughness": (f"{name}_roughness", "roughness", "rough"),
        "metallic": (f"{name}_metallic", "metallic", "metalness", "metal"),
        "height_wet": (f"{name}_height_wet", f"{name}_height_wetness", "height_wet", "height_wetness"),
        "height": (f"{name}_height", f"{name}_h", "height", "displacement"),
        "wetness": (f"{name}_wetness", "wetness", "wet"),
    }.get(kind, (f"{name}_{kind}", kind))
    for stem in preferred:
        if stem in by_stem:
            return by_stem[stem]
    return None


def _load_x64_map(path: Path, size: int) -> bytes:
    pixels, width, height = _load_image(path)
    return _resize_rgba_for_x64(pixels, width, height, size)


def _normalize_x64_normal(pixels: bytes) -> bytes:
    if not isinstance(pixels, (bytes, bytearray, memoryview)) or len(pixels) % 4:
        raise ValueError("normal map must contain complete RGBA texels")
    output = bytearray(len(pixels))
    for offset in range(0, len(pixels), 4):
        vector = [pixels[offset + channel] / 127.5 - 1.0 for channel in range(3)]
        length = math.sqrt(sum(value * value for value in vector))
        if not math.isfinite(length) or length <= 1.0e-12 or vector[2] <= 0.0:
            vector = [0.0, 0.0, 1.0]
            length = 1.0
        for channel in range(3):
            output[offset + channel] = max(0, min(255, int(round((vector[channel] / length) * 127.5 + 127.5))))
        output[offset + 3] = 255
    return bytes(output)


def _x64_channel(pixels: bytes, channel: int) -> bytes:
    if channel < 0 or channel > 3 or len(pixels) % 4:
        raise ValueError("invalid RGBA channel")
    return bytes(pixels[offset + channel] for offset in range(0, len(pixels), 4))


def validate_seamless_edges(
    rgba: bytes,
    width: int,
    height: int,
    tolerance: int = 1,
) -> bool:
    """Check that opposite horizontal and vertical borders are tile-safe.

    The check is deliberately non-mutating.  Procedural baking uses wrapped
    sampling, while imported source maps can be audited before registration.
    ``tolerance`` is an 8-bit per-channel difference and must be an integer.
    """

    if isinstance(tolerance, bool) or not isinstance(tolerance, int) or not 0 <= tolerance <= 255:
        raise ValueError("tolerance must be an integer between 0 and 255")
    if (
        isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int) or not isinstance(height, int)
        or width <= 0 or height <= 0 or width > _X64_MAX_DIMENSION or height > _X64_MAX_DIMENSION
    ):
        raise ValueError("width and height must be positive bounded integers")
    if not isinstance(rgba, (bytes, bytearray, memoryview)) or len(rgba) != width * height * 4:
        raise ValueError("RGBA pixel data does not match dimensions")
    pixels = bytes(rgba)
    for y in range(height):
        left = (y * width) * 4
        right = (y * width + width - 1) * 4
        if any(abs(pixels[left + channel] - pixels[right + channel]) > tolerance for channel in range(4)):
            return False
    for x in range(width):
        top = x * 4
        bottom = ((height - 1) * width + x) * 4
        if any(abs(pixels[top + channel] - pixels[bottom + channel]) > tolerance for channel in range(4)):
            return False
    return True


def bake_x64_pbr_material_set(
    src_dir: Union[str, Path],
    out_dir: Union[str, Path],
    material_name: str,
    size: int = 1024,
    config: Optional[PbrBakeConfig] = None,
) -> Dict[str, Any]:
    """Bake the four PNGs consumed by renderer_x64's ``PbrTexturePool``.

    The source directory may contain a single albedo image or named auxiliary
    maps.  Named ``ao``, ``roughness``, ``metallic``, ``normal``, and
    ``height_wet`` maps are preserved where present.  Missing maps are derived
    from the albedo through the existing linear-space baker.
    """
    source_dir = Path(src_dir)
    output_dir = Path(out_dir)
    if not source_dir.is_dir():
        raise ValueError("src_dir must be a directory")
    if isinstance(material_name, bool) or not isinstance(material_name, str) or not material_name.strip():
        raise ValueError("material_name must be a non-empty string")
    if (
        "\x00" in material_name
        or material_name != material_name.strip(" .")
        or material_name in {".", ".."}
        or "/" in material_name
        or "\\" in material_name
        or any(character in '<>:"/\\|?*' for character in material_name)
        or any(ord(character) < 0x20 or ord(character) == 0x7F for character in material_name)
        or material_name.split(".", 1)[0].upper() in _X64_WINDOWS_RESERVED
    ):
        raise ValueError("material_name must be a single safe filename stem")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0 or size > _X64_MAX_DIMENSION:
        raise ValueError(f"size must be an integer between 1 and {_X64_MAX_DIMENSION}")
    estimated_output_bytes = size * size * 4 * 4
    if estimated_output_bytes > _MAX_X64_TOTAL_OUTPUT_BYTES:
        raise ValueError("requested PBR set exceeds the safe memory budget")

    candidates = _x64_image_candidates(source_dir)
    if not candidates:
        raise ValueError("src_dir contains no supported source images")
    albedo_source = _find_x64_map(source_dir, material_name, "albedo", candidates)
    if albedo_source is None:
        albedo_source = candidates[0]
    albedo_raw, source_width, source_height = _load_image(albedo_source)
    albedo = _resize_rgba_for_x64(albedo_raw, source_width, source_height, size)

    cfg = config if config is not None else PbrBakeConfig()
    _validate_config(cfg)
    bake_pixels = albedo if size <= _MAX_DIFFUSE_DIMENSION else albedo_raw
    bake_width = size if size <= _MAX_DIFFUSE_DIMENSION else source_width
    bake_height = size if size <= _MAX_DIFFUSE_DIMENSION else source_height
    baked = bake_pbr_from_rgba(bake_pixels, bake_width, bake_height, cfg)
    baked_normal = _normalize_x64_normal(_resize_rgba_for_x64(baked.normal_rgba, bake_width, bake_height, size))
    baked_orm = _resize_rgba_for_x64(baked.orm_rgba, bake_width, bake_height, size)
    baked_height = _resize_channel_for_x64(baked.height_u8, bake_width, bake_height, size)

    normal_source = _find_x64_map(source_dir, material_name, "normal", candidates)
    normal = _normalize_x64_normal(_load_x64_map(normal_source, size)) if normal_source is not None else baked_normal

    orm_source = _find_x64_map(source_dir, material_name, "orm", candidates)
    if orm_source is not None:
        orm_raw = _load_x64_map(orm_source, size)
        orm = bytearray()
        for offset in range(0, len(orm_raw), 4):
            orm.extend((orm_raw[offset], orm_raw[offset + 1], orm_raw[offset + 2], 255))
        orm_pixels = bytes(orm)
    else:
        orm_pixels = baked_orm
        separate_maps = {
            key: _find_x64_map(source_dir, material_name, key, candidates)
            for key in ("ao", "roughness", "metallic", "metallic_roughness")
        }
        if any(path is not None for path in separate_maps.values()):
            channels = [bytearray(_x64_channel(orm_pixels, channel)) for channel in range(3)]
            for channel, key in enumerate(("ao", "roughness", "metallic")):
                map_path = separate_maps[key]
                if map_path is not None:
                    channels[channel][:] = _x64_channel(_load_x64_map(map_path, size), 0)
            metallic_roughness = separate_maps["metallic_roughness"]
            if metallic_roughness is not None:
                packed = _load_x64_map(metallic_roughness, size)
                if separate_maps["roughness"] is None:
                    channels[1][:] = _x64_channel(packed, 1)
                if separate_maps["metallic"] is None:
                    channels[2][:] = _x64_channel(packed, 2)
            orm = bytearray()
            for index in range(size * size):
                orm.extend((channels[0][index], channels[1][index], channels[2][index], 255))
            orm_pixels = bytes(orm)

    height_wet_source = _find_x64_map(source_dir, material_name, "height_wet", candidates)
    if height_wet_source is not None:
        source_height_wet = _load_x64_map(height_wet_source, size)
        height = _x64_channel(source_height_wet, 0)
        wetness = _x64_channel(source_height_wet, 1)
        cavity = _x64_channel(source_height_wet, 2)
        crack = _x64_channel(source_height_wet, 3)
    else:
        height_source = _find_x64_map(source_dir, material_name, "height", candidates)
        if height_source is not None:
            height_rgba = _load_x64_map(height_source, size)
            height = _x64_channel(height_rgba, 0)
        else:
            height = baked_height
        wetness_source = _find_x64_map(source_dir, material_name, "wetness", candidates)
        wetness = _x64_channel(_load_x64_map(wetness_source, size), 0) if wetness_source is not None else bytes(size * size)
        cavity = _x64_channel(orm_pixels, 0)
        crack = bytes(size * size)
    height_wet = bytearray()
    for index in range(size * size):
        height_wet.extend((height[index], wetness[index], cavity[index], crack[index]))
    height_wet_pixels = bytes(height_wet)

    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "albedo": output_dir / f"{material_name}_albedo.png",
        "normal": output_dir / f"{material_name}_normal.png",
        "orm": output_dir / f"{material_name}_orm.png",
        "height_wet": output_dir / f"{material_name}_height_wet.png",
    }
    _save_rgba_png(paths["albedo"], size, size, albedo)
    _save_rgba_png(paths["normal"], size, size, normal)
    _save_rgba_png(paths["orm"], size, size, orm_pixels)
    _save_rgba_png(paths["height_wet"], size, size, height_wet_pixels)
    return {
        "version": 2,
        "material_name": material_name,
        "size": size,
        "source": albedo_source,
        **paths,
        "height_wetness": paths["height_wet"],
        "mean_roughness": sum(orm_pixels[1::4]) / (255.0 * size * size),
        "mean_ao": sum(orm_pixels[0::4]) / (255.0 * size * size),
        "seamless_edges": {
            "albedo": validate_seamless_edges(albedo, size, size),
            "normal": validate_seamless_edges(normal, size, size),
            "orm": validate_seamless_edges(orm_pixels, size, size),
            "height_wet": validate_seamless_edges(height_wet_pixels, size, size),
        },
        "contract": {
            "albedo": "sRGB RGBA8",
            "normal": "linear RGBA8 unit tangent-space +Z",
            "orm": {"R": "AO", "G": "Roughness", "B": "Metallic", "color_space": "linear"},
            "height_wet": {"R": "Height", "G": "Wetness", "B": "Cavity", "A": "Crack"},
        },
    }


def _fit_auxiliary_dimensions(pixels: bytes, width: int, height: int) -> Tuple[bytes, int, int]:
    current_pixels, current_width, current_height = bytes(pixels), width, height
    while current_width > _MAX_AUX_DIMENSION or current_height > _MAX_AUX_DIMENSION:
        level = generate_mip_pyramid(current_pixels, current_width, current_height, srgb=False, max_levels=2)[-1]
        current_pixels, current_width, current_height = level.rgba, level.width, level.height
    return current_pixels, current_width, current_height


def _fit_gray_dimensions(pixels: bytes, width: int, height: int) -> Tuple[bytes, int, int]:
    if len(pixels) != width * height:
        raise ValueError("grayscale pixel data does not match dimensions")
    current = bytes(pixels)
    current_width, current_height = width, height
    while current_width > _MAX_AUX_DIMENSION or current_height > _MAX_AUX_DIMENSION:
        next_width = max(1, current_width // 2)
        next_height = max(1, current_height // 2)
        output = bytearray(next_width * next_height)
        for y in range(next_height):
            for x in range(next_width):
                samples = [
                    current[min(current_height - 1, y * 2 + dy) * current_width + min(current_width - 1, x * 2 + dx)]
                    for dy in (0, 1) for dx in (0, 1)
                ]
                output[y * next_width + x] = (sum(samples) + 2) // 4
        current = bytes(output)
        current_width, current_height = next_width, next_height
    return current, current_width, current_height


def bake_pbr_from_image_file(
    src_path: Union[str, Path],
    out_dir: Union[str, Path],
    config: Optional[PbrBakeConfig] = None,
) -> Dict[str, Path]:
    source_path = Path(src_path)
    output_dir = Path(out_dir)
    rgba, width, height = _load_image(source_path)
    result = bake_pbr_from_rgba(rgba, width, height, config)
    normal_pixels, aux_width, aux_height = _fit_auxiliary_dimensions(result.normal_rgba, width, height)
    orm_pixels, _, _ = _fit_auxiliary_dimensions(result.orm_rgba, width, height)
    height_pixels, height_width, height_height = _fit_gray_dimensions(result.height_u8, width, height)
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = source_path.stem
    normal_path = output_dir / f"{stem}_n.png"
    orm_path = output_dir / f"{stem}_orm.png"
    height_path = output_dir / f"{stem}_h.png"
    _save_rgba_png(normal_path, aux_width, aux_height, normal_pixels)
    _save_rgba_png(orm_path, aux_width, aux_height, orm_pixels)
    _save_gray_png(height_path, height_width, height_height, height_pixels)
    return {"normal": normal_path, "orm": orm_path, "height": height_path}


def batch_bake_directory(
    src_dir: Union[str, Path],
    out_dir: Union[str, Path],
    config: Optional[PbrBakeConfig] = None,
) -> List[Dict[str, Any]]:
    source_dir = Path(src_dir)
    if not source_dir.is_dir():
        raise ValueError("src_dir must be a directory")
    source_root = source_dir.resolve()
    results: List[Dict[str, Any]] = []
    for path in sorted(source_dir.iterdir(), key=lambda item: item.name.lower()):
        try:
            path.resolve().relative_to(source_root)
        except (OSError, ValueError):
            continue
        if path.is_file() and path.suffix.lower() in {".png", ".tga", ".bmp"}:
            outputs = bake_pbr_from_image_file(path, out_dir, config)
            results.append({"source": path, **outputs})
    return results


def bake_pbr_pack_directory(
    src_dir: Union[str, Path],
    out_dir: Union[str, Path],
    config: Optional[PbrBakeConfig] = None,
) -> Dict[str, Path]:
    """Bake diffuse images recursively and emit a relative-path PBR manifest.

    Each source image receives a sibling ``*_pbr.png`` path under ``out_dir``.
    The returned mapping uses the same POSIX relative keys written to
    ``pbr_manifest.json`` and contains absolute-free ``Path`` values for callers
    that want to register the generated files immediately.
    """
    source_dir = Path(src_dir)
    output_dir = Path(out_dir)
    if not source_dir.is_dir():
        raise ValueError("src_dir must be a directory")
    cfg = config if config is not None else PbrBakeConfig()
    _validate_config(cfg)
    source_root = source_dir.resolve()
    extensions = {".png", ".tga", ".bmp"}
    source_paths = [
        path for path in source_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in extensions and not path.name.endswith("_pbr.png")
        and _is_within_directory(path, source_root)
    ]
    source_paths.sort(key=lambda item: item.relative_to(source_dir).as_posix().lower())
    manifest: Dict[str, str] = {}
    outputs: Dict[str, Path] = {}
    for source_path in source_paths:
        relative_source = source_path.relative_to(source_dir)
        relative_output = relative_source.with_name(f"{relative_source.stem}_pbr.png")
        destination = output_dir / relative_output
        rgba, width, height = _load_image(source_path)
        result = bake_pbr_from_rgba(rgba, width, height, cfg)
        destination.parent.mkdir(parents=True, exist_ok=True)
        pbr_pixels, pbr_width, pbr_height = _fit_auxiliary_dimensions(result.pbr_rgba, width, height)
        _save_pbr_png(destination, pbr_width, pbr_height, pbr_pixels)
        key = relative_source.as_posix()
        value = relative_output.as_posix()
        manifest[key] = value
        outputs[key] = destination
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "pbr_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return outputs


__all__ = [
    "MipLevel",
    "PbrBakeConfig",
    "PbrBakeResult",
    "TextureBudgetReport",
    "bake_pbr_and_compress",
    "bake_pbr_from_rgba",
    "bake_pbr_from_image_file",
    "batch_bake_directory",
    "bake_pbr_pack_directory",
    "bake_x64_pbr_material_set",
    "compress_texture_dxt",
    "compress_dxt1",
    "compress_dxt5",
    "encode_dxt1",
    "encode_dxt5",
    "generate_mip_pyramid",
    "generate_mipmaps",
    "linear_f32_to_srgb_u8",
    "merge_metallic_roughness_rgba",
    "estimate_texture_memory",
    "srgb_u8_to_linear_f32",
    "validate_texture_budget",
    "validate_war3_texture_budget",
    "validate_seamless_edges",
]
