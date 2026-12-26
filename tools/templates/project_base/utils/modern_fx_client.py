"""32-bit ctypes bridge for mmr_engine.dll M1-03/M1-04 modern FX exports with full offline mock."""
from __future__ import annotations

import ctypes
import json
import math
import os
import platform
from typing import Any, Dict, Optional

PARAM_RANGES: Dict[str, tuple[float, float]] = {
    "bloom_intensity": (0.0, 4.0),
    "bloom_threshold": (0.0, 4.0),
    "exposure": (0.1, 4.0),
    "saturation": (0.0, 3.0),
    "temperature": (-1.0, 1.0),
    "radial_blur": (0.0, 1.0),
    "vignette": (0.0, 1.0),
    "contrast": (0.2, 3.0),
    "z_bias": (0.0, 128.0),
    "enabled": (0.0, 1.0),
    "cas_sharpness": (0.0, 1.0),
    "ssao_strength": (0.0, 2.0),
    "bloom_radius": (0.25, 4.0),
    "lut_preset": (0.0, 16.0),
    "lut_strength": (0.0, 1.0),
    "water_enhance": (0.0, 1.0),
    "terrain_2stage": (0.0, 1.0),
    "height_fog_density": (0.0, 1.0),
    "distortion_enable": (0.0, 1.0),
    "csm_shadow_strength": (0.0, 1.0),
    "pbr_strength": (0.0, 1.0),
    "aa_mode": (0.0, 3.0),
    "aa_strength": (0.0, 1.0),
    "shadow_quality": (0.0, 3.0),
    "grass_density": (0.0, 1.0),
    "volumetric_light": (0.0, 1.0),
    "water_reflection": (0.0, 1.0),
    "agx_tonemap": (0.0, 1.0),
}

PARAM_DEFAULTS: Dict[str, float] = {
    "bloom_intensity": 0.65,
    "bloom_threshold": 0.80,
    "exposure": 1.0,
    "saturation": 1.0,
    "temperature": 0.0,
    "radial_blur": 0.0,
    "vignette": 0.15,
    "contrast": 1.0,
    "z_bias": 6.0,
    "enabled": 1.0,
    "cas_sharpness": 0.0,
    "ssao_strength": 0.0,
    "bloom_radius": 1.0,
    "lut_preset": 0.0,
    "lut_strength": 0.0,
    "water_enhance": 0.0,
    "terrain_2stage": 0.0,
    "height_fog_density": 0.0,
    "distortion_enable": 0.0,
    "csm_shadow_strength": 0.78,
    "pbr_strength": 0.75,
    "aa_mode": 3.0,
    "aa_strength": 0.75,
    "shadow_quality": 2.0,
    "grass_density": 0.85,
    "volumetric_light": 0.35,
    "water_reflection": 0.45,
    "agx_tonemap": 1.0,
}

MMR_FX_MAX_LUT_BYTES = 4 * 1024 * 1024
MMR_FX_MAX_DECAL_TEX_BYTES = 16 * 1024 * 1024
MMR_FX_MAX_DISTORTION_QUADS = 128

# ---- D3D9 Hub GPU Profile & Render Takeover ABI constants (mmr_d3d9_hub.h) ----
MMR_D3D9_TAKEOVER_PASSTHROUGH = 0
MMR_D3D9_TAKEOVER_ENHANCED_OVERLAY = 1
MMR_D3D9_TAKEOVER_FULL_SCENE = 2

MMR_D3D9_VENDOR_UNKNOWN = 0
MMR_D3D9_VENDOR_AMD = 1
MMR_D3D9_VENDOR_NVIDIA = 2
MMR_D3D9_VENDOR_INTEL = 3
MMR_D3D9_VENDOR_SOFTWARE = 4

MMR_D3D9_LAYER_NATIVE = 0
MMR_D3D9_LAYER_DXVK = 1
MMR_D3D9_LAYER_D3D9ON12 = 2
MMR_D3D9_LAYER_SOFTWARE = 3

MMR_D3D9_DEPTH_FMT_NONE = 0
MMR_D3D9_DEPTH_FMT_INTZ = 1
MMR_D3D9_DEPTH_FMT_DF24 = 2
MMR_D3D9_DEPTH_FMT_DF16 = 3
MMR_D3D9_DEPTH_FMT_RAWZ = 4
MMR_D3D9_DEPTH_FMT_R32F = 5
MMR_D3D9_DEPTH_FMT_R16F = 6
MMR_D3D9_DEPTH_FMT_APPROX = 7

MMR_D3D9_DEPTH_BIT_INTZ = 1 << 0
MMR_D3D9_DEPTH_BIT_DF24 = 1 << 1
MMR_D3D9_DEPTH_BIT_DF16 = 1 << 2
MMR_D3D9_DEPTH_BIT_RAWZ = 1 << 3
MMR_D3D9_DEPTH_BIT_R32F = 1 << 4
MMR_D3D9_DEPTH_BIT_R16F = 1 << 5

_TAKEOVER_MODE_NAMES: Dict[int, str] = {
    MMR_D3D9_TAKEOVER_PASSTHROUGH: "PASSTHROUGH",
    MMR_D3D9_TAKEOVER_ENHANCED_OVERLAY: "ENHANCED_OVERLAY",
    MMR_D3D9_TAKEOVER_FULL_SCENE: "FULL_SCENE",
}


class D3D9GpuProfile(ctypes.Structure):
    """POD layout matching mmr_d3d9_gpu_profile_t in mmr_d3d9_hub.h."""

    _fields_ = [
        ("probed", ctypes.c_uint32),
        ("vendor_id", ctypes.c_uint32),
        ("device_id", ctypes.c_uint32),
        ("subsys_id", ctypes.c_uint32),
        ("revision", ctypes.c_uint32),
        ("driver_version_high", ctypes.c_uint32),
        ("driver_version_low", ctypes.c_uint32),
        ("vendor", ctypes.c_int32),
        ("driver_layer", ctypes.c_int32),
        ("is_dxvk", ctypes.c_uint32),
        ("is_d3d9on12", ctypes.c_uint32),
        ("is_d3d9ex", ctypes.c_uint32),
        ("vs_major", ctypes.c_uint32),
        ("vs_minor", ctypes.c_uint32),
        ("ps_major", ctypes.c_uint32),
        ("ps_minor", ctypes.c_uint32),
        ("vs_3_0", ctypes.c_uint32),
        ("ps_3_0", ctypes.c_uint32),
        ("max_vertex_shader_const", ctypes.c_uint32),
        ("max_simultaneous_textures", ctypes.c_uint32),
        ("max_streams", ctypes.c_uint32),
        ("supports_stream_offset", ctypes.c_uint32),
        ("max_texture_width", ctypes.c_uint32),
        ("max_texture_height", ctypes.c_uint32),
        ("num_simultaneous_rts", ctypes.c_uint32),
        ("vtf_a32b32g32r32f", ctypes.c_uint32),
        ("depth_format_mask", ctypes.c_uint32),
        ("selected_depth_format", ctypes.c_int32),
        ("selected_depth_d3dfmt", ctypes.c_uint32),
        ("creation_behavior_flags", ctypes.c_uint32),
        ("fpu_preserve", ctypes.c_uint32),
        ("pure_device", ctypes.c_uint32),
        ("backbuffer_msaa", ctypes.c_uint32),
        ("driver_name", ctypes.c_char * 128),
        ("description", ctypes.c_char * 128),
    ]


class D3D9GpuTiming(ctypes.Structure):
    """Frozen 40-byte POD matching mmr_d3d9_gpu_timing_t in mmr_d3d9_hub.h (@232)."""

    _fields_ = [
        ("supported", ctypes.c_uint32),
        ("gpu_pass_us_last", ctypes.c_uint32),
        ("gpu_pass_us_p50", ctypes.c_uint32),
        ("gpu_pass_us_p95", ctypes.c_uint32),
        ("sample_count", ctypes.c_uint32),
        ("disjoint_drops", ctypes.c_uint32),
        ("query_not_ready_skips", ctypes.c_uint32),
        ("state_guard_get_calls", ctypes.c_uint32),
        ("state_guard_saved_gets", ctypes.c_uint32),
        ("state_guard_reduction_pct", ctypes.c_uint32),
    ]


class D3D9RenderInstance(ctypes.Structure):
    """32-byte read-only render instance POD aligned with spatial_engine & crowd_instancing (ADR-08)."""

    _fields_ = [
        ("x", ctypes.c_float),
        ("y", ctypes.c_float),
        ("z", ctypes.c_float),
        ("yaw", ctypes.c_float),
        ("scale", ctypes.c_float),
        ("anim_frame", ctypes.c_float),
        ("team_color_abgr", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
    ]


class D3D9FrameSnapshot(ctypes.Structure):
    """Read-only frame snapshot header matching mmr_d3d9_frame_snapshot_t."""

    _fields_ = [
        ("snapshot_seq", ctypes.c_uint64),
        ("logic_tick", ctypes.c_uint32),
        ("instance_count", ctypes.c_uint32),
        ("sim_time_sec", ctypes.c_float),
        ("interp_alpha", ctypes.c_float),
        ("sim_state_hash64", ctypes.c_uint64),
        ("view_4x4", ctypes.c_float * 16),
        ("proj_4x4", ctypes.c_float * 16),
    ]


class DecalDesc(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_uint32),
        ("shape", ctypes.c_int32),
        ("x", ctypes.c_float),
        ("y", ctypes.c_float),
        ("radius", ctypes.c_float),
        ("inner_radius", ctypes.c_float),
        ("angle", ctypes.c_float),
        ("arc", ctypes.c_float),
        ("width", ctypes.c_float),
        ("length", ctypes.c_float),
        ("progress", ctypes.c_float),
        ("z_bias", ctypes.c_float),
        ("duration", ctypes.c_float),
        ("inner_color", ctypes.c_uint32),
        ("outer_color", ctypes.c_uint32),
    ]


class TextDesc(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_uint32),
        ("x", ctypes.c_float),
        ("y", ctypes.c_float),
        ("z", ctypes.c_float),
        ("value", ctypes.c_float),
        ("style", ctypes.c_int32),
        ("color", ctypes.c_uint32),
        ("lifetime", ctypes.c_float),
    ]


class BarDesc(ctypes.Structure):
    _fields_ = [
        ("unit", ctypes.c_uint32),
        ("hp", ctypes.c_float),
        ("max_hp", ctypes.c_float),
        ("shield_white", ctypes.c_float),
        ("shield_blue", ctypes.c_float),
        ("shield_purple", ctypes.c_float),
        ("mp", ctypes.c_float),
        ("max_mp", ctypes.c_float),
        ("flags", ctypes.c_uint32),
    ]


class ShaderState(ctypes.Structure):
    _fields_ = [
        ("unit", ctypes.c_uint32),
        ("effects", ctypes.c_uint32),
        ("intensity", ctypes.c_float * 6),
        ("remaining", ctypes.c_float * 6),
    ]


class MmrFxV050RenderConfig(ctypes.Structure):
    """Frozen 68-byte POD matching v0.5.0 `mmr_fx_v050_render_config_t`."""

    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("bloom_levels", ctypes.c_uint32),
        ("bloom_radius", ctypes.c_float),
        ("bloom_karis_enable", ctypes.c_uint32),
        ("ssao_enable", ctypes.c_uint32),
        ("ssao_strength", ctypes.c_float),
        ("ssao_radius", ctypes.c_float),
        ("ssao_bias", ctypes.c_float),
        ("cas_sharpness", ctypes.c_float),
        ("lut_preset", ctypes.c_uint32),
        ("lut_strength", ctypes.c_float),
        ("water_enhance_enable", ctypes.c_uint32),
        ("terrain_2stage_enable", ctypes.c_uint32),
        ("height_fog_enable", ctypes.c_uint32),
        ("height_fog_base_z", ctypes.c_float),
        ("height_fog_density", ctypes.c_float),
        ("distortion_enable", ctypes.c_uint32),
    ]


class MmrFxDecalStyle(ctypes.Structure):
    """Frozen 32-byte POD matching v0.5.0 `mmr_fx_decal_style_t`."""

    _fields_ = [
        ("id", ctypes.c_uint32),
        ("tex_id", ctypes.c_uint32),
        ("soft_edge", ctypes.c_float),
        ("pulse_speed", ctypes.c_float),
        ("pulse_amp", ctypes.c_float),
        ("uv_rotate_speed", ctypes.c_float),
        ("hdr_glow", ctypes.c_float),
        ("flags", ctypes.c_uint32),
    ]


assert ctypes.sizeof(MmrFxV050RenderConfig) == 68
assert ctypes.sizeof(MmrFxDecalStyle) == 32


def make_v050_render_config(**kwargs: Any) -> MmrFxV050RenderConfig:
    ssao_strength = float(kwargs.get("ssao_strength", 0.0))
    height_fog_density = float(kwargs.get("height_fog_density", 0.0))
    water_raw = kwargs.get("water_enhance_enable", kwargs.get("water_enhance", 0))
    terrain_raw = kwargs.get("terrain_2stage_enable", kwargs.get("terrain_2stage", 0))
    ssao_en_raw = kwargs.get("ssao_enable", 1 if ssao_strength > 0.0 else 0)
    hf_en_raw = kwargs.get("height_fog_enable", 1 if height_fog_density > 0.0 else 0)
    cfg = MmrFxV050RenderConfig(
        struct_size=68,
        bloom_levels=int(kwargs.get("bloom_levels", 5)) & 0xFFFFFFFF,
        bloom_radius=float(kwargs.get("bloom_radius", 1.0)),
        bloom_karis_enable=int(bool(kwargs.get("bloom_karis_enable", 1))),
        ssao_enable=int(bool(ssao_en_raw)),
        ssao_strength=ssao_strength,
        ssao_radius=float(kwargs.get("ssao_radius", 24.0)),
        ssao_bias=float(kwargs.get("ssao_bias", 0.05)),
        cas_sharpness=float(kwargs.get("cas_sharpness", 0.0)),
        lut_preset=int(kwargs.get("lut_preset", 0)) & 0xFFFFFFFF,
        lut_strength=float(kwargs.get("lut_strength", 0.0)),
        water_enhance_enable=int(bool(water_raw)),
        terrain_2stage_enable=int(bool(terrain_raw)),
        height_fog_enable=int(bool(hf_en_raw)),
        height_fog_base_z=float(kwargs.get("height_fog_base_z", 0.0)),
        height_fog_density=height_fog_density,
        distortion_enable=int(bool(kwargs.get("distortion_enable", 0))),
    )
    return cfg


def _validate_v050_config(cfg: MmrFxV050RenderConfig) -> bool:
    if not isinstance(cfg, MmrFxV050RenderConfig):
        return False
    if int(cfg.struct_size) not in (0, ctypes.sizeof(MmrFxV050RenderConfig)):
        return False
    floats = (
        cfg.bloom_radius,
        cfg.ssao_strength,
        cfg.ssao_radius,
        cfg.ssao_bias,
        cfg.cas_sharpness,
        cfg.lut_strength,
        cfg.height_fog_base_z,
        cfg.height_fog_density,
    )
    if not all(math.isfinite(float(v)) for v in floats):
        return False
    if int(cfg.bloom_levels) > 16 or not (0.25 <= cfg.bloom_radius <= 4.0):
        return False
    if not (0.0 <= cfg.ssao_strength <= 2.0) or cfg.ssao_radius < 0.0 or not (0.0 <= cfg.ssao_bias <= 1.0):
        return False
    if not (0.0 <= cfg.cas_sharpness <= 1.0):
        return False
    if int(cfg.lut_preset) > 16 or not (0.0 <= cfg.lut_strength <= 1.0):
        return False
    if not (0.0 <= cfg.height_fog_density <= 1.0):
        return False
    return True


def _validate_decal_style(style: MmrFxDecalStyle) -> bool:
    if not isinstance(style, MmrFxDecalStyle):
        return False
    if int(style.id) == 0:
        return False
    floats = (style.soft_edge, style.pulse_speed, style.pulse_amp, style.uv_rotate_speed, style.hdr_glow)
    if not all(math.isfinite(float(v)) for v in floats):
        return False
    if (
        not (0.0 <= style.soft_edge <= 1.0)
        or style.pulse_speed < 0.0
        or not (0.0 <= style.pulse_amp <= 4.0)
        or not (0.0 <= style.hdr_glow <= 16.0)
    ):
        return False
    return True


def _finite(val: Any, default: float = 0.0) -> Optional[float]:
    if isinstance(val, bool):
        return None
    try:
        f = float(default if val is None else val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _uint32_value(val: Any) -> Optional[int]:
    if isinstance(val, bool) or not isinstance(val, int):
        return None
    return val if 0 <= val <= 0xFFFFFFFF else None


class MockModernFxClient:
    def __init__(self) -> None:
        self.decals: Dict[int, Dict[str, Any]] = {}
        self.texts: Dict[int, Dict[str, Any]] = {}
        self.bars: Dict[int, Dict[str, Any]] = {}
        self.shaders: Dict[int, Dict[int, tuple[float, float]]] = {}
        self.params: Dict[str, float] = dict(PARAM_DEFAULTS)
        self.reset_count = 0
        self.match_resets = 0
        self._anon_seq = -1
        self._takeover_mode: int = MMR_D3D9_TAKEOVER_PASSTHROUGH
        self._depth_capture_enabled: bool = False
        self._v050_config: MmrFxV050RenderConfig = make_v050_render_config()
        self._decal_styles: Dict[int, MmrFxDecalStyle] = {}
        self._luts: Dict[int, tuple[str, int]] = {}
        self._decal_textures: Dict[int, tuple[str, int]] = {}
        self._distortion_quads: list[tuple[float, float, float, float, float, float, int]] = []
        self._active_unit_context: tuple[int, int, int] = (0, 0, 0)
        self._next_v050_id: int = 1
        self._gpu_profile: Dict[str, Any] = {
            "probed": 0,
            "vendor_id": 0,
            "device_id": 0,
            "vendor": "SOFTWARE",
            "vendor_code": MMR_D3D9_VENDOR_SOFTWARE,
            "driver_layer": "SOFTWARE",
            "driver_layer_code": MMR_D3D9_LAYER_SOFTWARE,
            "is_dxvk": 0,
            "is_d3d9on12": 0,
            "is_d3d9ex": 0,
            "vs_major": 3,
            "vs_minor": 0,
            "ps_major": 3,
            "ps_minor": 0,
            "vs_3_0": 1,
            "ps_3_0": 1,
            "max_vertex_shader_const": 256,
            "max_simultaneous_textures": 8,
            "max_streams": 16,
            "supports_stream_offset": 1,
            "max_texture_width": 4096,
            "max_texture_height": 4096,
            "num_simultaneous_rts": 4,
            "vtf_a32b32g32r32f": 0,
            "depth_format_mask": 0,
            "selected_depth_format": "APPROX",
            "selected_depth_format_code": MMR_D3D9_DEPTH_FMT_APPROX,
            "selected_depth_d3dfmt": 0,
            "takeover_mode": MMR_D3D9_TAKEOVER_PASSTHROUGH,
            "takeover_mode_name": _TAKEOVER_MODE_NAMES[MMR_D3D9_TAKEOVER_PASSTHROUGH],
            "evict_managed_count": 0,
            "memory_trim_calls": 0,
            "last_trim_level": 0,
            "gpu_pass_us_p50": 0.0,
            "gpu_pass_us_p95": 0.0,
            "driver_name": "offline_mock",
            "description": "64-bit Studio Offline Mock GPU",
        }

    def _alloc_key(self, raw_id: Any) -> int:
        iid = int(raw_id)
        if iid != 0:
            return iid
        key = self._anon_seq
        self._anon_seq -= 1
        return key

    def add_decal(self, **k: Any) -> bool:
        shape = int(k.get("shape", 0))
        if not (0 <= shape <= 4):
            return False
        vals = {
            "x": _finite(k.get("x", 0.0)),
            "y": _finite(k.get("y", 0.0)),
            "radius": _finite(k.get("radius", 0.0)),
            "inner_radius": _finite(k.get("inner_radius", 0.0)),
            "angle": _finite(k.get("angle", 0.0)),
            "arc": _finite(k.get("arc", 0.0)),
            "width": _finite(k.get("width", 0.0)),
            "length": _finite(k.get("length", 0.0)),
            "progress": _finite(k.get("progress", 1.0)),
            "z_bias": _finite(k.get("z_bias", 0.0)),
            "duration": _finite(k.get("duration", 0.0)),
        }
        if any(v is None for v in vals.values()):
            return False
        if (
            vals["radius"] < 0.0
            or vals["inner_radius"] < 0.0
            or vals["width"] < 0.0
            or vals["length"] < 0.0
            or vals["duration"] < 0.0
        ):
            return False
        rec = dict(k)
        rec.update(vals)
        rec["shape"] = shape
        rec["progress"] = max(0.0, min(1.0, float(vals["progress"])))
        self.decals[self._alloc_key(k.get("id", 0))] = rec
        return True

    def remove_decal(self, decal_id: int) -> bool:
        return self.decals.pop(int(decal_id), None) is not None

    def add_floating_text(self, **k: Any) -> bool:
        style = int(k.get("style", 0))
        if not (0 <= style <= 4):
            return False
        vals = {
            "x": _finite(k.get("x", 0.0)),
            "y": _finite(k.get("y", 0.0)),
            "z": _finite(k.get("z", 0.0)),
            "value": _finite(k.get("value", 0.0)),
            "lifetime": _finite(k.get("lifetime", 1.2)),
        }
        if any(v is None for v in vals.values()) or float(vals["lifetime"]) <= 0.0:
            return False
        rec = dict(k)
        rec.update(vals)
        rec["style"] = style
        self.texts[self._alloc_key(k.get("id", 0))] = rec
        return True

    def set_unit_bar(self, **k: Any) -> bool:
        if "unit" not in k:
            return False
        vals = {
            "hp": _finite(k.get("hp", 0.0)),
            "max_hp": _finite(k.get("max_hp", 1.0)),
            "shield_white": _finite(k.get("shield_white", 0.0)),
            "shield_blue": _finite(k.get("shield_blue", 0.0)),
            "shield_purple": _finite(k.get("shield_purple", 0.0)),
            "mp": _finite(k.get("mp", 0.0)),
            "max_mp": _finite(k.get("max_mp", 0.0)),
        }
        if any(v is None for v in vals.values()):
            return False
        rec = dict(k)
        rec.update(vals)
        self.bars[int(k["unit"])] = rec
        return True

    def remove_unit_bar(self, unit: int) -> bool:
        return self.bars.pop(int(unit), None) is not None

    def bind_unit_shader(
        self,
        unit: int,
        effects: int,
        intensities: Optional[list[float]] = None,
        durations: Optional[list[float]] = None,
    ) -> bool:
        mask = int(effects) & 0x3F
        ints = list(intensities or [0.0] * 6)[:6]
        durs = list(durations or [0.0] * 6)[:6]
        while len(ints) < 6:
            ints.append(0.0)
        while len(durs) < 6:
            durs.append(0.0)
        entry: Dict[int, tuple[float, float]] = {}
        for idx in range(6):
            if mask & (1 << idx):
                iv = _finite(ints[idx], 0.0)
                dv = _finite(durs[idx], 0.0)
                ci = max(0.0, min(4.0, iv if iv is not None else 0.0))
                cd = max(0.0, dv if dv is not None else 0.0)
                entry[idx] = (ci, cd)
        self.shaders[int(unit)] = entry
        return True

    def set_unit_shader_effect(self, unit: int, effect: int, intensity: float, duration: float = 0.0) -> bool:
        if not (0 <= int(effect) < 6):
            return False
        iv = _finite(intensity, 0.0)
        dv = _finite(duration, 0.0)
        ci = max(0.0, min(4.0, iv if iv is not None else 0.0))
        cd = max(0.0, dv if dv is not None else 0.0)
        self.shaders.setdefault(int(unit), {})[int(effect)] = (ci, cd)
        return True

    def remove_unit_shader(self, unit: int) -> bool:
        return self.shaders.pop(int(unit), None) is not None

    def _sync_param_to_v050_config(self, key: str, clamped: float) -> None:
        cfg = self._v050_config
        if key == "cas_sharpness":
            cfg.cas_sharpness = clamped
        elif key == "ssao_strength":
            cfg.ssao_strength = clamped
            cfg.ssao_enable = 1 if clamped > 0.0 else 0
        elif key == "bloom_radius":
            cfg.bloom_radius = clamped
        elif key == "lut_preset":
            cfg.lut_preset = int(round(clamped)) & 0xFFFFFFFF
        elif key == "lut_strength":
            cfg.lut_strength = clamped
        elif key == "water_enhance":
            cfg.water_enhance_enable = 1 if clamped >= 0.5 else 0
        elif key == "terrain_2stage":
            cfg.terrain_2stage_enable = 1 if clamped >= 0.5 else 0
        elif key == "height_fog_density":
            cfg.height_fog_density = clamped
            cfg.height_fog_enable = 1 if clamped > 0.0 else 0
        elif key == "distortion_enable":
            cfg.distortion_enable = 1 if clamped >= 0.5 else 0

    def set_render_param(self, key: str, value: float) -> float:
        if key not in PARAM_RANGES or isinstance(value, bool):
            raise ValueError(f"invalid parameter: {key!r}")
        fval = float(value)
        if not math.isfinite(fval):
            raise ValueError(f"non-finite value for {key!r}")
        lo, hi = PARAM_RANGES[key]
        clamped = max(lo, min(hi, fval))
        self.params[key] = clamped
        self._sync_param_to_v050_config(key, clamped)
        return clamped

    def set_param(self, key: str, value: float) -> bool:
        try:
            self.set_render_param(key, value)
            return True
        except (TypeError, ValueError, OverflowError, RuntimeError):
            return False

    def get_render_param(self, key: str) -> float:
        return self.params[key]

    def init_native(self) -> bool:
        return True

    def install_127a(self) -> bool:
        return False

    def get_stats(self) -> Dict[str, Any]:
        return {
            "decals": len(self.decals),
            "texts": len(self.texts),
            "bars": len(self.bars),
            "shaders": len(self.shaders),
            "decal_vertices": 0,
            "text_vertices": 0,
            "resource_count": 0,
            "compiled_shaders": 0,
            "fallback_mode": 0,
            "reset_count": self.reset_count,
            "match_resets": self.match_resets,
            "frame_count": 0,
        }

    def get_gpu_profile(self) -> Dict[str, Any]:
        prof = dict(self._gpu_profile)
        prof["takeover_mode"] = int(self._takeover_mode)
        prof["takeover_mode_name"] = _TAKEOVER_MODE_NAMES.get(self._takeover_mode, "PASSTHROUGH")
        return prof

    def set_takeover_mode(self, mode: int) -> bool:
        if isinstance(mode, bool):
            return False
        try:
            m = int(mode)
        except (TypeError, ValueError, OverflowError):
            return False
        if m not in (
            MMR_D3D9_TAKEOVER_PASSTHROUGH,
            MMR_D3D9_TAKEOVER_ENHANCED_OVERLAY,
            MMR_D3D9_TAKEOVER_FULL_SCENE,
        ):
            return False
        self._takeover_mode = m
        return True

    def get_takeover_mode(self) -> int:
        return int(self._takeover_mode)

    def set_depth_capture_enabled(self, enabled: bool) -> bool:
        if not isinstance(enabled, bool):
            return False
        self._depth_capture_enabled = enabled
        return True

    def get_depth_capture_stats(self) -> Dict[str, Any]:
        return {
            "enabled": 1 if self._depth_capture_enabled else 0,
            "captured_frames": 0,
            "depth_format": self._gpu_profile.get("selected_depth_format", "APPROX"),
            "resolve_us": 0.0,
        }

    def set_v050_config(self, cfg: MmrFxV050RenderConfig) -> bool:
        if not _validate_v050_config(cfg):
            return False
        copied = MmrFxV050RenderConfig.from_buffer_copy(cfg)
        if copied.struct_size == 0:
            copied.struct_size = ctypes.sizeof(MmrFxV050RenderConfig)
        self._v050_config = copied
        self.params["cas_sharpness"] = float(copied.cas_sharpness)
        self.params["ssao_strength"] = float(copied.ssao_strength)
        self.params["bloom_radius"] = float(copied.bloom_radius)
        self.params["lut_preset"] = float(copied.lut_preset)
        self.params["lut_strength"] = float(copied.lut_strength)
        self.params["water_enhance"] = 1.0 if copied.water_enhance_enable else 0.0
        self.params["terrain_2stage"] = 1.0 if copied.terrain_2stage_enable else 0.0
        self.params["height_fog_density"] = float(copied.height_fog_density)
        self.params["distortion_enable"] = 1.0 if copied.distortion_enable else 0.0
        return True

    def get_v050_config(self) -> MmrFxV050RenderConfig:
        return MmrFxV050RenderConfig.from_buffer_copy(self._v050_config)

    def load_lut_strip_memory(self, tag: str, data: bytes) -> int:
        raw = bytes(data)
        if not raw or len(raw) > MMR_FX_MAX_LUT_BYTES:
            return 0
        lid = self._next_v050_id
        self._next_v050_id += 1
        self._luts[lid] = (str(tag or "lut")[:63], len(raw))
        return lid

    def set_decal_style(self, style: MmrFxDecalStyle) -> bool:
        if not _validate_decal_style(style):
            return False
        self._decal_styles[int(style.id)] = MmrFxDecalStyle.from_buffer_copy(style)
        return True

    def register_decal_texture_memory(self, tag: str, data: bytes) -> int:
        raw = bytes(data)
        if not raw or len(raw) > MMR_FX_MAX_DECAL_TEX_BYTES:
            return 0
        tid = self._next_v050_id
        self._next_v050_id += 1
        self._decal_textures[tid] = (str(tag or "decal_tex")[:63], len(raw))
        return tid

    def submit_distortion_quad(
        self,
        x: float,
        y: float,
        z: float,
        radius: float,
        strength: float,
        dir_x: float = 0.5,
        dir_y: float = 0.0,
        flags: int = 0,
        *,
        duration: Optional[float] = None,
    ) -> bool:
        if duration is not None:
            dir_x = duration
        elif isinstance(dir_y, int) and not isinstance(dir_y, bool) and flags == 0:
            flags, dir_y = dir_y, 0.0
        if isinstance(flags, bool):
            return False
        vals = (_finite(x), _finite(y), _finite(z), _finite(radius), _finite(strength), _finite(dir_x), _finite(dir_y))
        if any(v is None for v in vals):
            return False
        fx, fy, fz, fr, fst, fdx, fdy = (float(v) for v in vals)  # type: ignore[arg-type]
        if fr <= 0.0 or not (0.0 <= fst <= 8.0):
            return False
        if len(self._distortion_quads) >= MMR_FX_MAX_DISTORTION_QUADS:
            return False
        self._distortion_quads.append((fx, fy, fz, fr, fst, fdx, int(flags) & 0xFFFFFFFF))
        return True

    def set_active_unit_context(self, unit_id: int, team_id: int = 0, flags: int = 0) -> bool:
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (unit_id, team_id, flags)):
            return False
        if unit_id < 0 or unit_id > 0xFFFFFFFF or team_id < 0 or team_id > 0xFFFFFFFF or flags < 0 or flags > 0xFFFFFFFF:
            return False
        self._active_unit_context = (unit_id, team_id, flags)
        return True

    def get_v050_stats(self) -> Dict[str, Any]:
        return {
            "depth_capture_enabled": 1 if self._depth_capture_enabled else 0,
            "loaded_luts": len(self._luts),
            "decal_styles": len(self._decal_styles),
            "decal_textures": len(self._decal_textures),
            "distortion_quads": len(self._distortion_quads),
            "active_unit_id": self._active_unit_context[0],
            "cas_sharpness": float(self._v050_config.cas_sharpness),
            "ssao_strength": float(self._v050_config.ssao_strength),
            "bloom_radius": float(self._v050_config.bloom_radius),
            "lut_preset": int(self._v050_config.lut_preset),
            "lut_strength": float(self._v050_config.lut_strength),
            "water_enhance_enable": int(self._v050_config.water_enhance_enable),
            "terrain_2stage_enable": int(self._v050_config.terrain_2stage_enable),
            "height_fog_enable": int(self._v050_config.height_fog_enable),
            "height_fog_density": float(self._v050_config.height_fog_density),
            "distortion_enable": int(self._v050_config.distortion_enable),
        }

    def get_v050_stats_json(self) -> Dict[str, Any]:
        return self.get_v050_stats()

    def reset_match(self) -> None:
        self.decals.clear()
        self.texts.clear()
        self.bars.clear()
        self.shaders.clear()
        self._distortion_quads.clear()
        self._active_unit_context = (0, 0, 0)
        self._takeover_mode = MMR_D3D9_TAKEOVER_PASSTHROUGH
        self.match_resets += 1


class ModernFxClient(MockModernFxClient):
    """Live 32-bit mmr_engine.dll binding with transparent offline fallback on 64-bit Studio."""

    def __init__(self, dll_path: Optional[str] = None, offline: bool = False) -> None:
        super().__init__()
        self._dll: Optional[ctypes.CDLL] = None
        if not offline and platform.architecture()[0] == "32bit":
            if dll_path is None:
                try:
                    from core.m22_native_dll import load_first_native_dll

                    dll, _ = load_first_native_dll(
                        ("mmr_engine.dll",),
                        calling_convention="cdecl",
                        required_exports=("mmr_fx_add_decal", "mmr_fx_set_param"),
                    )
                    self._dll = dll
                except Exception:
                    self._dll = None
            if self._dll is None:
                target = dll_path or os.environ.get("MMR_ENGINE_DLL", "mmr_engine.dll")
                try:
                    self._dll = ctypes.CDLL(target)
                except OSError:
                    self._dll = None
        self._bind_exports()

    def _bind_exports(self) -> None:
        if self._dll is None:
            return
        specs = {
            "mmr_fx_init": (ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]),
            "mmr_fx_install_127a": (ctypes.c_int, []),
            "mmr_fx_add_decal": (ctypes.c_int, [ctypes.POINTER(DecalDesc)]),
            "mmr_fx_remove_decal": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_fx_add_text": (ctypes.c_int, [ctypes.POINTER(TextDesc)]),
            "mmr_fx_step_texts": (ctypes.c_uint32, [ctypes.c_float, ctypes.c_void_p, ctypes.c_uint32]),
            "mmr_fx_set_bar": (ctypes.c_int, [ctypes.POINTER(BarDesc)]),
            "mmr_fx_remove_bar": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_fx_step_bars": (ctypes.c_uint32, [ctypes.c_float, ctypes.c_void_p, ctypes.c_uint32]),
            "mmr_fx_bind_shader": (ctypes.c_int, [ctypes.POINTER(ShaderState)]),
            "mmr_fx_set_shader_effect": (ctypes.c_int, [ctypes.c_uint32, ctypes.c_int32, ctypes.c_float, ctypes.c_float]),
            "mmr_fx_remove_shader": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_fx_set_param": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_float]),
            "mmr_fx_get_param": (ctypes.c_int, [ctypes.c_char_p, ctypes.POINTER(ctypes.c_float)]),
            "mmr_fx_get_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
            "mmr_fx_reset_match": (None, []),
        }
        bound = {}
        for name, (restype, argtypes) in specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                bound["_" + name] = fn
            except AttributeError:
                self._live = False
                return
        for key, fn in bound.items():
            setattr(self, key, fn)
        self._live = True

        # Optional D3D9 Hub v2 & Plan B pipeline exports (two-tier binding: older DLLs keep running v1 natively)
        hub_specs = {
            "mmr_d3d9_get_gpu_profile_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
            "mmr_d3d9_set_takeover_mode": (ctypes.c_int, [ctypes.c_int]),
            "mmr_d3d9_get_takeover_mode": (ctypes.c_int, []),
            "mmr_d3d9_hub_reset_match": (None, []),
            "mmr_d3d9_hub_get_gpu_timing": (ctypes.c_int, [ctypes.POINTER(D3D9GpuTiming)]),
            "mmr_d3d9_get_perf_telemetry_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
            "mmr_d3d9_set_split_compare": (ctypes.c_int, [ctypes.c_float]),
            "mmr_d3d9_get_pipeline_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
            "mmr_d3d9_hub_set_depth_capture_enabled": (ctypes.c_int, [ctypes.c_int]),
            "mmr_d3d9_hub_get_depth_capture_stats": (
                ctypes.c_int,
                [ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)],
            ),
            "mmr_fx_set_v050_config": (ctypes.c_int, [ctypes.POINTER(MmrFxV050RenderConfig)]),
            "mmr_fx_get_v050_config": (ctypes.c_int, [ctypes.POINTER(MmrFxV050RenderConfig)]),
            "mmr_fx_load_lut_strip_memory": (ctypes.c_int, [ctypes.c_void_p, ctypes.c_size_t]),
            "mmr_fx_set_decal_style": (ctypes.c_int, [ctypes.POINTER(MmrFxDecalStyle)]),
            "mmr_fx_register_decal_texture_memory": (ctypes.c_uint32, [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32]),
            "mmr_fx_submit_distortion_quad": (
                ctypes.c_int,
                [ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_uint32],
            ),
            "mmr_fx_set_active_unit_context": (None, [ctypes.c_uint32]),
            "mmr_fx_get_v050_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
        }
        for name, (restype, argtypes) in hub_specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
            except AttributeError:
                setattr(self, "_" + name, None)

    @property
    def is_native(self) -> bool:
        return bool(getattr(self, "_live", False))

    @property
    def has_d3d9_hub(self) -> bool:
        return bool(
            self.is_native
            and getattr(self, "_mmr_d3d9_get_gpu_profile_json", None) is not None
            and getattr(self, "_mmr_d3d9_set_takeover_mode", None) is not None
            and getattr(self, "_mmr_d3d9_get_takeover_mode", None) is not None
        )

    def init_native(self) -> bool:
        fn = getattr(self, "_mmr_fx_init", None)
        if fn is None:
            return super().init_native()
        return bool(fn(None, None, None, None))

    def install_127a(self) -> bool:
        fn = getattr(self, "_mmr_fx_install_127a", None)
        if fn is None:
            return super().install_127a()
        return bool(fn())

    def add_decal(self, **k: Any) -> bool:
        fn = getattr(self, "_mmr_fx_add_decal", None)
        if fn is None:
            return super().add_decal(**k)
        decal_id = _uint32_value(k.get("id", 0))
        try:
            shape = int(k.get("shape", 0))
        except (TypeError, ValueError, OverflowError):
            return False
        if decal_id is None or isinstance(k.get("shape", 0), bool) or not (0 <= shape <= 4):
            return False
        values = {name: _finite(k.get(name, default)) for name, default in {
            "x": 0.0, "y": 0.0, "radius": 0.0, "inner_radius": 0.0,
            "angle": 0.0, "arc": 0.0, "width": 0.0, "length": 0.0,
            "progress": 1.0, "z_bias": 0.0, "duration": 0.0,
        }.items()}
        if any(v is None for v in values.values()):
            return False
        if any(float(values[name]) < 0.0 for name in ("radius", "inner_radius", "width", "length", "duration")):
            return False
        inner_color = _uint32_value(k.get("inner_color", 0xFFFFFFFF))
        outer_color = _uint32_value(k.get("outer_color", 0xFFFFFFFF))
        if inner_color is None or outer_color is None:
            return False
        d = DecalDesc(
            decal_id, shape,
            *(float(values[name]) for name in ("x", "y", "radius", "inner_radius", "angle", "arc", "width", "length", "progress", "z_bias", "duration")),
            inner_color, outer_color,
        )
        return bool(fn(ctypes.byref(d)))

    def remove_decal(self, decal_id: int) -> bool:
        fn = getattr(self, "_mmr_fx_remove_decal", None)
        if fn is None:
            return super().remove_decal(decal_id)
        value = _uint32_value(decal_id)
        if value is None:
            return False
        return bool(fn(value))

    def add_floating_text(self, **k: Any) -> bool:
        fn = getattr(self, "_mmr_fx_add_text", None)
        if fn is None:
            return super().add_floating_text(**k)
        text_id = _uint32_value(k.get("id", 0))
        try:
            style = int(k.get("style", 0))
        except (TypeError, ValueError, OverflowError):
            return False
        if text_id is None or isinstance(k.get("style", 0), bool) or not (0 <= style <= 4):
            return False
        values = {name: _finite(k.get(name, default)) for name, default in {
            "x": 0.0, "y": 0.0, "z": 0.0, "value": 0.0, "lifetime": 1.2,
        }.items()}
        if any(v is None for v in values.values()) or float(values["lifetime"]) <= 0.0:
            return False
        color = _uint32_value(k.get("color", 0xFFFFFFFF))
        if color is None:
            return False
        t = TextDesc(
            text_id,
            *(float(values[name]) for name in ("x", "y", "z", "value")),
            style, color, float(values["lifetime"]),
        )
        return bool(fn(ctypes.byref(t)))

    def set_unit_bar(self, **k: Any) -> bool:
        if "unit" not in k:
            return False
        values = {name: _finite(k.get(name, default)) for name, default in {
            "hp": 0.0, "max_hp": 1.0, "shield_white": 0.0,
            "shield_blue": 0.0, "shield_purple": 0.0, "mp": 0.0, "max_mp": 0.0,
        }.items()}
        try:
            unit = int(k["unit"])
        except (TypeError, ValueError, OverflowError):
            return False
        if any(v is None for v in values.values()):
            return False
        fn = getattr(self, "_mmr_fx_set_bar", None)
        if fn is None:
            return super().set_unit_bar(**k)
        b = BarDesc(
            unit,
            *(float(values[n]) for n in ("hp", "max_hp", "shield_white", "shield_blue", "shield_purple", "mp", "max_mp")),
            int(k.get("flags", 0)),
        )
        return bool(fn(ctypes.byref(b)))

    def remove_unit_bar(self, unit: int) -> bool:
        fn = getattr(self, "_mmr_fx_remove_bar", None)
        if fn is None:
            return super().remove_unit_bar(unit)
        value = _uint32_value(unit)
        if value is None:
            return False
        return bool(fn(value))

    def bind_unit_shader(
        self,
        unit: int,
        effects: int,
        intensities: Optional[list[float]] = None,
        durations: Optional[list[float]] = None,
    ) -> bool:
        fn = getattr(self, "_mmr_fx_bind_shader", None)
        if fn is None:
            return super().bind_unit_shader(unit, effects, intensities, durations)
        unit_value = _uint32_value(unit)
        effects_value = _uint32_value(effects)
        if unit_value is None or effects_value is None or effects_value > 0x3F:
            return False
        try:
            ints = list(intensities or [0.0] * 6)[:6]
            durs = list(durations or [0.0] * 6)[:6]
        except TypeError:
            return False
        if any(_finite(v) is None for v in ints + durs):
            return False
        ints = [float(v) for v in ints]
        durs = [float(v) for v in durs]
        while len(ints) < 6:
            ints.append(0.0)
        while len(durs) < 6:
            durs.append(0.0)
        st = ShaderState(unit_value, effects_value, (ctypes.c_float * 6)(*ints), (ctypes.c_float * 6)(*durs))
        return bool(fn(ctypes.byref(st)))

    def set_unit_shader_effect(self, unit: int, effect: int, intensity: float, duration: float = 0.0) -> bool:
        fn = getattr(self, "_mmr_fx_set_shader_effect", None)
        if fn is None:
            return super().set_unit_shader_effect(unit, effect, intensity, duration)
        unit_value = _uint32_value(unit)
        try:
            effect_value = int(effect)
        except (TypeError, ValueError, OverflowError):
            return False
        if unit_value is None or isinstance(effect, bool) or not (0 <= effect_value < 6):
            return False
        iv = _finite(intensity)
        dv = _finite(duration)
        if iv is None or dv is None:
            return False
        return bool(fn(unit_value, effect_value, max(0.0, min(4.0, float(iv))), max(0.0, float(dv))))

    def remove_unit_shader(self, unit: int) -> bool:
        fn = getattr(self, "_mmr_fx_remove_shader", None)
        if fn is None:
            return super().remove_unit_shader(unit)
        value = _uint32_value(unit)
        if value is None:
            return False
        return bool(fn(value))

    def set_render_param(self, key: str, value: float) -> float:
        if key == "split_compare_x":
            if not self.set_split_compare(value):
                raise ValueError(f"invalid parameter: {key!r}")
            return float(self._split_compare_x)
        prev = self.params.get(key)
        prev_cfg = MmrFxV050RenderConfig.from_buffer_copy(self._v050_config)
        clamped = super().set_render_param(key, value)
        fn = getattr(self, "_mmr_fx_set_param", None)
        if fn is not None:
            if not fn(key.encode("ascii"), ctypes.c_float(clamped)):
                if prev is not None:
                    self.params[key] = prev
                self._v050_config = prev_cfg
                raise RuntimeError(f"native mmr_fx_set_param failed for {key!r}")
        return clamped

    def get_render_param(self, key: str) -> float:
        if key == "split_compare_x":
            return float(getattr(self, "_split_compare_x", 0.0))
        fn = getattr(self, "_mmr_fx_get_param", None)
        if fn is not None and key in PARAM_RANGES:
            out = ctypes.c_float(0.0)
            if fn(key.encode("ascii"), ctypes.byref(out)):
                return float(out.value)
        return super().get_render_param(key)

    def get_stats(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_fx_get_stats_json", None)
        if fn is not None:
            buf = ctypes.create_string_buffer(1024)
            n = int(fn(buf, 1024))
            if 0 < n < 1024:
                try:
                    return json.loads(buf.value.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    pass
        return super().get_stats()

    def get_gpu_profile(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_d3d9_get_gpu_profile_json", None)
        if self.is_native and fn is not None:
            for cap in (2048, 8192):
                buf = ctypes.create_string_buffer(cap)
                n = int(fn(buf, cap))
                if 0 < n < cap:
                    try:
                        data = json.loads(buf.value.decode("utf-8"))
                        if isinstance(data, dict):
                            if "takeover_mode" not in data:
                                data["takeover_mode"] = self.get_takeover_mode()
                            return data
                    except (ValueError, UnicodeDecodeError):
                        break
                if n == 0:
                    break
        return super().get_gpu_profile()

    def set_takeover_mode(self, mode: int) -> bool:
        if isinstance(mode, bool):
            return False
        try:
            m = int(mode)
        except (TypeError, ValueError, OverflowError):
            return False
        if m not in (
            MMR_D3D9_TAKEOVER_PASSTHROUGH,
            MMR_D3D9_TAKEOVER_ENHANCED_OVERLAY,
            MMR_D3D9_TAKEOVER_FULL_SCENE,
        ):
            return False
        fn = getattr(self, "_mmr_d3d9_set_takeover_mode", None)
        if self.is_native and fn is not None:
            ok = bool(fn(m))
            if ok:
                self._takeover_mode = m
            return ok
        return super().set_takeover_mode(m)

    def get_takeover_mode(self) -> int:
        fn = getattr(self, "_mmr_d3d9_get_takeover_mode", None)
        if self.is_native and fn is not None:
            val = int(fn())
            if val in _TAKEOVER_MODE_NAMES:
                self._takeover_mode = val
                return val
        return super().get_takeover_mode()

    def get_perf_telemetry(self) -> Dict[str, Any]:
        """Query Wave 2 @232 GPU TIMESTAMP & StateGuard telemetry (mmr_d3d9_hub_get_gpu_timing)."""
        fn_t = getattr(self, "_mmr_d3d9_hub_get_gpu_timing", None)
        if self.is_native and fn_t is not None:
            out = D3D9GpuTiming()
            if fn_t(ctypes.byref(out)):
                return {
                    "supported": int(out.supported),
                    "gpu_pass_us_last": int(out.gpu_pass_us_last),
                    "gpu_pass_us_p50": int(out.gpu_pass_us_p50),
                    "gpu_pass_us_p95": int(out.gpu_pass_us_p95),
                    "sample_count": int(out.sample_count),
                    "disjoint_drops": int(out.disjoint_drops),
                    "query_not_ready_skips": int(out.query_not_ready_skips),
                    "state_guard_get_calls": int(out.state_guard_get_calls),
                    "state_guard_saved_gets": int(out.state_guard_saved_gets),
                    "state_guard_reduction_pct": int(out.state_guard_reduction_pct),
                }
        fn = getattr(self, "_mmr_d3d9_get_perf_telemetry_json", None)
        if self.is_native and fn is not None:
            for cap in (2048, 8192):
                buf = ctypes.create_string_buffer(cap)
                n = int(fn(buf, cap))
                if 0 < n < cap:
                    try:
                        data = json.loads(buf.value.decode("utf-8"))
                        if isinstance(data, dict):
                            return data
                    except (ValueError, UnicodeDecodeError):
                        break
                if n == 0:
                    break
        return {
            "supported": 0,
            "gpu_pass_us_last": 0,
            "gpu_pass_us_p50": 0,
            "gpu_pass_us_p95": 0,
            "sample_count": 0,
            "disjoint_drops": 0,
            "query_not_ready_skips": 0,
            "state_guard_get_calls": 0,
            "state_guard_saved_gets": 0,
            "state_guard_reduction_pct": 0,
        }

    def set_split_compare(self, split_x: float) -> bool:
        val = _finite(split_x)
        if val is None or val >= 1.0:
            return False
        clamped = 0.0 if val <= 0.0 else float(val)
        fn = getattr(self, "_mmr_d3d9_set_split_compare", None)
        if self.is_native and fn is not None:
            ok = bool(fn(clamped))
            if ok:
                self._split_compare_x = clamped
            return ok
        self._split_compare_x = clamped
        return True

    def get_pipeline_stats(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_d3d9_get_pipeline_stats_json", None)
        if self.is_native and fn is not None:
            for cap in (2048, 8192):
                buf = ctypes.create_string_buffer(cap)
                n = int(fn(buf, cap))
                if 0 < n < cap:
                    try:
                        data = json.loads(buf.value.decode("utf-8"))
                        if isinstance(data, dict):
                            return data
                    except (ValueError, UnicodeDecodeError):
                        break
                if n == 0:
                    break
        mode = self.get_takeover_mode()
        return {
            "takeover_mode": mode,
            "intercept_hooks_active": 1 if mode > MMR_D3D9_TAKEOVER_PASSTHROUGH else 0,
            "world_opaque_draws": 0,
            "replaced_shader_draws": 0,
            "short_circuited_draws": 0,
            "ui_draws_untouched": 0,
            "hdr_rt_active": 1 if mode == MMR_D3D9_TAKEOVER_FULL_SCENE else 0,
            "hdr_format": "A16B16G16R16F" if mode == MMR_D3D9_TAKEOVER_FULL_SCENE else "NONE",
            "split_compare_x": float(getattr(self, "_split_compare_x", 0.0)),
            "active_point_lights": 0,
            "active_short_circuit_zones": 0,
            "gpu_pass_us_p50": 0.0,
            "gpu_pass_us_p95": 0.0,
        }

    def set_depth_capture_enabled(self, enabled: bool) -> bool:
        if not isinstance(enabled, bool):
            return False
        fn = getattr(self, "_mmr_d3d9_hub_set_depth_capture_enabled", None)
        if self.is_native and fn is not None:
            ok = bool(fn(1 if enabled else 0))
            if ok:
                super().set_depth_capture_enabled(enabled)
            return ok
        return super().set_depth_capture_enabled(enabled)

    def get_depth_capture_stats(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_d3d9_hub_get_depth_capture_stats", None)
        if self.is_native and fn is not None:
            active = ctypes.c_uint32(0)
            d3dfmt = ctypes.c_uint32(0)
            width = ctypes.c_uint32(0)
            height = ctypes.c_uint32(0)
            if int(fn(ctypes.byref(active), ctypes.byref(d3dfmt), ctypes.byref(width), ctypes.byref(height))):
                return {"active": int(active.value), "d3dfmt": int(d3dfmt.value), "width": int(width.value), "height": int(height.value)}
        return super().get_depth_capture_stats()

    def set_v050_config(self, cfg: MmrFxV050RenderConfig) -> bool:
        if not _validate_v050_config(cfg):
            return False
        copied = MmrFxV050RenderConfig.from_buffer_copy(cfg)
        if copied.struct_size == 0:
            copied.struct_size = ctypes.sizeof(MmrFxV050RenderConfig)
        fn = getattr(self, "_mmr_fx_set_v050_config", None)
        if self.is_native and fn is not None:
            ok = bool(fn(ctypes.byref(copied)))
            if ok:
                super().set_v050_config(copied)
            return ok
        return super().set_v050_config(copied)

    def get_v050_config(self) -> MmrFxV050RenderConfig:
        fn = getattr(self, "_mmr_fx_get_v050_config", None)
        if self.is_native and fn is not None:
            out = make_v050_render_config()
            if fn(ctypes.byref(out)):
                return out
        return super().get_v050_config()

    def load_lut_strip_memory(self, tag: str, data: bytes) -> int:
        raw = bytes(data)
        if not raw or len(raw) > MMR_FX_MAX_LUT_BYTES:
            return 0
        fn = getattr(self, "_mmr_fx_load_lut_strip_memory", None)
        if self.is_native and fn is not None:
            if len(raw) != 16384:
                return 0
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            return int(fn(buf, len(raw)))
        return super().load_lut_strip_memory(tag, raw)

    def set_decal_style(self, style: MmrFxDecalStyle) -> bool:
        if not _validate_decal_style(style):
            return False
        copied = MmrFxDecalStyle.from_buffer_copy(style)
        fn = getattr(self, "_mmr_fx_set_decal_style", None)
        if self.is_native and fn is not None:
            ok = bool(fn(ctypes.byref(copied)))
            if ok:
                super().set_decal_style(copied)
            return ok
        return super().set_decal_style(copied)

    def register_decal_texture_memory(self, tag: str, data: bytes) -> int:
        raw = bytes(data)
        if not raw or len(raw) > MMR_FX_MAX_DECAL_TEX_BYTES:
            return 0
        fn = getattr(self, "_mmr_fx_register_decal_texture_memory", None)
        if self.is_native and fn is not None:
            tag_b = str(tag or "decal_tex").encode("utf-8", errors="ignore")[:63]
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            return int(fn(tag_b, ctypes.cast(buf, ctypes.c_void_p), len(raw)))
        return super().register_decal_texture_memory(tag, raw)

    def submit_distortion_quad(
        self,
        x: float,
        y: float,
        z: float,
        radius: float,
        strength: float,
        dir_x: float = 0.5,
        dir_y: float = 0.0,
        flags: int = 0,
        *,
        duration: Optional[float] = None,
    ) -> bool:
        if duration is not None:
            dir_x = duration
        elif isinstance(dir_y, int) and not isinstance(dir_y, bool) and flags == 0:
            flags, dir_y = dir_y, 0.0
        if isinstance(flags, bool):
            return False
        vals = (_finite(x), _finite(y), _finite(z), _finite(radius), _finite(strength), _finite(dir_x), _finite(dir_y))
        if any(v is None for v in vals):
            return False
        fx, fy, fz, fr, fst, fdx, fdy = (float(v) for v in vals)  # type: ignore[arg-type]
        if fr <= 0.0 or not (0.0 <= fst <= 8.0):
            return False
        fn = getattr(self, "_mmr_fx_submit_distortion_quad", None)
        if self.is_native and fn is not None:
            flag_value = _uint32_value(flags)
            if flag_value is None:
                return False
            return bool(fn(fx, fy, fz, fr, fst, fdx, fdy, flag_value))
        return super().submit_distortion_quad(fx, fy, fz, fr, fst, fdx, flags)

    def set_active_unit_context(self, unit_id: int, team_id: int = 0, flags: int = 0) -> bool:
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (unit_id, team_id, flags)):
            return False
        if unit_id < 0 or unit_id > 0xFFFFFFFF or team_id < 0 or team_id > 0xFFFFFFFF or flags < 0 or flags > 0xFFFFFFFF:
            return False
        fn = getattr(self, "_mmr_fx_set_active_unit_context", None)
        if self.is_native and fn is not None:
            fn(unit_id)
            super().set_active_unit_context(unit_id, team_id, flags)
            return True
        return super().set_active_unit_context(unit_id, team_id, flags)

    def get_v050_stats(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_fx_get_v050_stats_json", None)
        if self.is_native and fn is not None:
            for cap in (2048, 8192):
                buf = ctypes.create_string_buffer(cap)
                n = int(fn(buf, cap))
                if 0 < n < cap:
                    try:
                        data = json.loads(buf.value.decode("utf-8"))
                        if isinstance(data, dict):
                            return data
                    except (ValueError, UnicodeDecodeError):
                        break
                if n == 0:
                    break
        return super().get_v050_stats()

    def get_v050_stats_json(self) -> Dict[str, Any]:
        return self.get_v050_stats()

    def reset_match(self) -> None:
        super().reset_match()
        self._split_compare_x = 0.0
        fn = getattr(self, "_mmr_fx_reset_match", None)
        if fn is not None:
            fn()
        hub_reset = getattr(self, "_mmr_d3d9_hub_reset_match", None)
        if hub_reset is not None:
            hub_reset()


_DEFAULT_CLIENT: Optional[ModernFxClient] = None


def get_client(offline: bool = False) -> ModernFxClient:
    """Return process-wide ModernFxClient singleton (auto-discovered by studio_bridge.py)."""
    global _DEFAULT_CLIENT
    if _DEFAULT_CLIENT is None:
        _DEFAULT_CLIENT = ModernFxClient(offline=offline)
    return _DEFAULT_CLIENT


def get_gpu_profile(*, offline: bool = False) -> Dict[str, Any]:
    """Return the active GPU vendor/capability profile and takeover mode."""
    return get_client(offline=offline).get_gpu_profile()


def set_takeover_mode(mode: int, *, offline: bool = False) -> bool:
    """Switch D3D9 render takeover mode (0=PASSTHROUGH, 1=ENHANCED_OVERLAY, 2=FULL_SCENE)."""
    return get_client(offline=offline).set_takeover_mode(mode)


def get_takeover_mode(*, offline: bool = False) -> int:
    """Query the current D3D9 render takeover mode (0/1/2)."""
    return get_client(offline=offline).get_takeover_mode()


def set_split_compare(split_x: float, *, offline: bool = False) -> bool:
    """Set Plan B split-screen compare ratio (0.0=full takeover, 0.5=left vanilla / right Plan B)."""
    return get_client(offline=offline).set_split_compare(split_x)


def get_pipeline_stats(*, offline: bool = False) -> Dict[str, Any]:
    """Return Plan B D3D9 world shader replacement & short-circuit pipeline stats."""
    return get_client(offline=offline).get_pipeline_stats()
