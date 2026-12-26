"""Wave 2 (v0.4.0) 4-in-1 Modern GPU VFX System client (`shared/vfx_system/`, @268..@280 __cdecl).

Provides two-tier 32-bit `mmr_engine.dll` ctypes.CDLL bindings with deterministic 64-bit Studio offline parity for:
  1. Soft Flipbook GPU Particle Emitters (up to 8,192 active SoA SSE2 particles)
  2. 3D Ribbon Trails (Blade Arc Catmull-Rom + Projectile camera-facing)
  3. 3D Procedural Beams & Fractal Branching Lightning (Render-Only visual PRNG)
  4. Composite Asset Loader (`.mmrfx` JSON + Effekseer `.efk`/`.efkefc` binary subset)

Strictly Render-Only: NEVER writes back to authoritative game logic, JASS handles, or simulation RNG.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
from pathlib import Path
import platform
from typing import Any, Dict, Optional, Sequence, Tuple

MMR_VFX_MAX_PARTICLES = 8192
MMR_VFX_MAX_EMITTERS = 256
MMR_VFX_MAX_RIBBONS = 256
MMR_VFX_MAX_RIBBON_POINTS = 64
MMR_VFX_MAX_BEAMS = 128
MMR_VFX_MAX_RINGS = 128
MMR_VFX_MAX_CHAIN_POINTS = 16
MMR_VFX_MAX_BEZIER_POINTS = 16
MMR_VFX_MAX_TEXTURES = 128
MMR_VFX_MAX_TEXTURE_DIM = 4096
MMR_VFX_MAX_TEXTURE_BYTES = 16 * 1024 * 1024
MMR_VFX_MAX_ASSETS = 128
MMR_VFX_MAX_ASSET_INSTANCES = 256
MMR_VFX_MAX_SINGLE_ASSET_BYTES = 4 * 1024 * 1024
MMR_VFX_HARD_MEMORY_CAP_BYTES = 12 * 1024 * 1024

MMR_VFX_PRESSURE_L0 = 0
MMR_VFX_PRESSURE_L1 = 1
MMR_VFX_PRESSURE_L2 = 2
MMR_VFX_PRESSURE_L3 = 3

MMR_VFX_BLEND_ALPHA = 0
MMR_VFX_BLEND_ADDITIVE = 1
MMR_VFX_BLEND_PREMULTIPLIED = 2

MMR_VFX_TEX_PROCEDURAL_SOFT_GLOW = 0
MMR_VFX_TEX_PROCEDURAL_SPARK = 0xFFFFFFFE
MMR_VFX_TEX_PROCEDURAL_BEAM = 0xFFFFFFFD

MMR_VFX_RIBBON_PROJECTILE = 0
MMR_VFX_RIBBON_BLADE_ARC = 1

MMR_VFX_BEAM_ENERGY = 0
MMR_VFX_BEAM_LIGHTNING = 1

BUILTIN_MMRFX_SAMPLES: Tuple[str, ...] = (
    "fireball_explosion.mmrfx",
    "chain_lightning.mmrfx",
    "blade_slash_trail.mmrfx",
)


def vfx_rgba(r: int, g: int, b: int, a: int = 255) -> int:
    """Pack RGBA8 as uint32 (R=byte0, G=byte1, B=byte2, A=byte3), matching MMR_VFX_RGBA."""
    return (
        (int(r) & 0xFF)
        | ((int(g) & 0xFF) << 8)
        | ((int(b) & 0xFF) << 16)
        | ((int(a) & 0xFF) << 24)
    )


class VfxEmitterDesc(ctypes.Structure):
    """Frozen 140-byte POD matching `mmr_vfx_emitter_desc_t` in `mmr_vfx_system.h`."""

    _fields_ = [
        ("pos", ctypes.c_float * 3),
        ("pos_jitter", ctypes.c_float * 3),
        ("dir", ctypes.c_float * 3),
        ("spread_rad", ctypes.c_float),
        ("speed_min", ctypes.c_float),
        ("speed_max", ctypes.c_float),
        ("life_min", ctypes.c_float),
        ("life_max", ctypes.c_float),
        ("size_start", ctypes.c_float),
        ("size_end", ctypes.c_float),
        ("gravity", ctypes.c_float),
        ("drag", ctypes.c_float),
        ("vortex_strength", ctypes.c_float),
        ("rot_min", ctypes.c_float),
        ("rot_max", ctypes.c_float),
        ("rot_vel_min", ctypes.c_float),
        ("rot_vel_max", ctypes.c_float),
        ("emit_rate", ctypes.c_float),
        ("duration", ctypes.c_float),
        ("hdr_intensity", ctypes.c_float),
        ("soft_range", ctypes.c_float),
        ("flipbook_fps", ctypes.c_float),
        ("color_keys", ctypes.c_uint32 * 4),
        ("tex_id", ctypes.c_uint32),
        ("initial_burst", ctypes.c_uint32),
        ("flipbook_cols", ctypes.c_uint8),
        ("flipbook_rows", ctypes.c_uint8),
        ("blend_mode", ctypes.c_uint8),
        ("flags", ctypes.c_uint8),
    ]


# Header-compatible name used by the v0.5.0 helper prototypes.
MmrVfxEmitterDesc = VfxEmitterDesc


class VfxRibbonDesc(ctypes.Structure):
    """Frozen 52-byte POD matching `mmr_vfx_ribbon_desc_t` in `mmr_vfx_system.h`."""

    _fields_ = [
        ("mode", ctypes.c_uint32),
        ("blend_mode", ctypes.c_uint32),
        ("tex_id", ctypes.c_uint32),
        ("color_head", ctypes.c_uint32),
        ("color_tail", ctypes.c_uint32),
        ("width_head", ctypes.c_float),
        ("width_tail", ctypes.c_float),
        ("lifetime", ctypes.c_float),
        ("uv_scroll_speed", ctypes.c_float),
        ("hdr_intensity", ctypes.c_float),
        ("min_step_dist", ctypes.c_float),
        ("subdiv_steps", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


class VfxBeamDesc(ctypes.Structure):
    """Frozen 76-byte POD matching `mmr_vfx_beam_desc_t` in `mmr_vfx_system.h`."""

    _fields_ = [
        ("mode", ctypes.c_uint32),
        ("blend_mode", ctypes.c_uint32),
        ("tex_id", ctypes.c_uint32),
        ("color_core", ctypes.c_uint32),
        ("color_glow", ctypes.c_uint32),
        ("start_pos", ctypes.c_float * 3),
        ("end_pos", ctypes.c_float * 3),
        ("width", ctypes.c_float),
        ("duration", ctypes.c_float),
        ("jitter_amp", ctypes.c_float),
        ("jitter_hz", ctypes.c_float),
        ("uv_scroll_speed", ctypes.c_float),
        ("hdr_intensity", ctypes.c_float),
        ("segments", ctypes.c_uint32),
        ("branch_count", ctypes.c_uint32),
    ]


class MmrVfxEmitterExt(ctypes.Structure):
    """Frozen 116-byte POD matching v0.5.0 `mmr_vfx_emitter_ext_t`."""

    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("emitter_id", ctypes.c_uint32),
        ("render_mode", ctypes.c_uint32),
        ("emit_shape", ctypes.c_uint32),
        ("shape_radius", ctypes.c_float),
        ("shape_inner_radius", ctypes.c_float),
        ("stretch_scale", ctypes.c_float),
        ("curl_strength", ctypes.c_float),
        ("curl_freq", ctypes.c_float),
        ("attractor_pos", ctypes.c_float * 3),
        ("attractor_strength", ctypes.c_float),
        ("bounce_restitution", ctypes.c_float),
        ("bounce_enable", ctypes.c_uint32),
        ("dissolve_tex_id", ctypes.c_uint32),
        ("dissolve_edge_color", ctypes.c_uint32),
        ("dissolve_edge_width", ctypes.c_float),
        ("uv_scroll_u", ctypes.c_float),
        ("uv_scroll_v", ctypes.c_float),
        ("polar_enable", ctypes.c_uint32),
        ("distortion_strength", ctypes.c_float),
        ("light_enable", ctypes.c_uint32),
        ("light_radius", ctypes.c_float),
        ("light_intensity", ctypes.c_float),
        ("light_color_rgba", ctypes.c_uint32),
        ("sub_emitter_asset_id", ctypes.c_uint32),
        ("sub_trigger_flags", ctypes.c_uint32),
        ("wrap_mode", ctypes.c_uint32),
    ]


_CHAIN_POINTS_PTR_TYPE = (
    ctypes.POINTER(ctypes.c_float) if ctypes.sizeof(ctypes.c_void_p) == 4 else ctypes.c_uint32
)


class MmrVfxChainLightningDesc(ctypes.Structure):
    """Frozen 92-byte (x86) POD matching v0.5.0 `mmr_vfx_chain_lightning_desc_t`."""

    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("blend_mode", ctypes.c_uint32),
        ("tex_id", ctypes.c_uint32),
        ("color_core", ctypes.c_uint32),
        ("color_glow", ctypes.c_uint32),
        ("points_xyz", _CHAIN_POINTS_PTR_TYPE),
        ("point_count", ctypes.c_uint32),
        ("width", ctypes.c_float),
        ("taper_end", ctypes.c_float),
        ("duration", ctypes.c_float),
        ("jitter_amp", ctypes.c_float),
        ("jitter_hz", ctypes.c_float),
        ("ghost_fade_sec", ctypes.c_float),
        ("curve_bend", ctypes.c_float),
        ("uv_scroll_speed", ctypes.c_float),
        ("hdr_intensity", ctypes.c_float),
        ("segments_per_hop", ctypes.c_uint32),
        ("branch_count", ctypes.c_uint32),
        ("impact_spark_count", ctypes.c_uint32),
        ("light_enable", ctypes.c_uint32),
        ("light_radius", ctypes.c_float),
        ("light_intensity", ctypes.c_float),
        ("reserved", ctypes.c_uint32),
    ]


class MmrVfxRingDesc(ctypes.Structure):
    """Frozen 96-byte POD matching v0.5.0 `mmr_vfx_ring_desc_t`."""

    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("pos", ctypes.c_float * 3),
        ("normal", ctypes.c_float * 3),
        ("inner_r_start", ctypes.c_float),
        ("inner_r_end", ctypes.c_float),
        ("outer_r_start", ctypes.c_float),
        ("outer_r_end", ctypes.c_float),
        ("duration", ctypes.c_float),
        ("segments", ctypes.c_uint32),
        ("color_start", ctypes.c_uint32),
        ("color_end", ctypes.c_uint32),
        ("tex_id", ctypes.c_uint32),
        ("dissolve_tex_id", ctypes.c_uint32),
        ("blend_mode", ctypes.c_uint32),
        ("uv_scroll_u", ctypes.c_float),
        ("uv_scroll_v", ctypes.c_float),
        ("hdr_intensity", ctypes.c_float),
        ("distortion_strength", ctypes.c_float),
        ("dissolve_edge_width", ctypes.c_float),
        ("flags", ctypes.c_uint32),
    ]


assert ctypes.sizeof(MmrVfxEmitterExt) == 116
assert ctypes.sizeof(MmrVfxChainLightningDesc) == 92
assert ctypes.sizeof(MmrVfxRingDesc) == 96


def _all_finite(*vals: float) -> bool:
    return all(not isinstance(v, bool) and math.isfinite(float(v)) for v in vals)


def make_emitter_desc(
    pos: Sequence[float] = (0.0, 0.0, 0.0),
    *,
    pos_jitter: Sequence[float] = (0.0, 0.0, 0.0),
    direction: Sequence[float] = (0.0, 0.0, 1.0),
    spread_rad: float = math.pi,
    speed_min: float = 40.0,
    speed_max: float = 160.0,
    life_min: float = 0.4,
    life_max: float = 0.9,
    size_start: float = 24.0,
    size_end: float = 64.0,
    gravity: float = -80.0,
    drag: float = 1.2,
    vortex_strength: float = 0.0,
    rot_min: float = 0.0,
    rot_max: float = 6.2831853,
    rot_vel_min: float = -1.5,
    rot_vel_max: float = 1.5,
    emit_rate: float = 0.0,
    duration: float = 0.8,
    hdr_intensity: float = 2.5,
    soft_range: float = 40.0,
    flipbook_fps: float = 0.0,
    color_keys: Sequence[int] = (
        vfx_rgba(255, 240, 180, 255),
        vfx_rgba(255, 140, 40, 220),
        vfx_rgba(180, 40, 10, 110),
        vfx_rgba(30, 15, 15, 0),
    ),
    tex_id: int = MMR_VFX_TEX_PROCEDURAL_SOFT_GLOW,
    initial_burst: int = 32,
    flipbook_cols: int = 1,
    flipbook_rows: int = 1,
    blend_mode: int = MMR_VFX_BLEND_ADDITIVE,
    soft_depth: bool = True,
) -> VfxEmitterDesc:
    ck = list(color_keys[:4])
    while len(ck) < 4:
        ck.append(ck[-1] if ck else vfx_rgba(255, 255, 255, 0))
    return VfxEmitterDesc(
        pos=(ctypes.c_float * 3)(float(pos[0]), float(pos[1]), float(pos[2])),
        pos_jitter=(ctypes.c_float * 3)(float(pos_jitter[0]), float(pos_jitter[1]), float(pos_jitter[2])),
        dir=(ctypes.c_float * 3)(float(direction[0]), float(direction[1]), float(direction[2])),
        spread_rad=float(spread_rad),
        speed_min=float(speed_min),
        speed_max=float(speed_max),
        life_min=float(life_min),
        life_max=float(life_max),
        size_start=float(size_start),
        size_end=float(size_end),
        gravity=float(gravity),
        drag=float(drag),
        vortex_strength=float(vortex_strength),
        rot_min=float(rot_min),
        rot_max=float(rot_max),
        rot_vel_min=float(rot_vel_min),
        rot_vel_max=float(rot_vel_max),
        emit_rate=float(emit_rate),
        duration=float(duration),
        hdr_intensity=float(hdr_intensity),
        soft_range=float(soft_range),
        flipbook_fps=float(flipbook_fps),
        color_keys=(ctypes.c_uint32 * 4)(*[int(c) & 0xFFFFFFFF for c in ck]),
        tex_id=int(tex_id) & 0xFFFFFFFF,
        initial_burst=max(0, int(initial_burst)),
        flipbook_cols=max(1, min(16, int(flipbook_cols))),
        flipbook_rows=max(1, min(16, int(flipbook_rows))),
        blend_mode=int(blend_mode) & 0xFF,
        flags=1 if soft_depth else 0,
    )


def make_ribbon_desc(
    *,
    mode: int = MMR_VFX_RIBBON_BLADE_ARC,
    blend_mode: int = MMR_VFX_BLEND_ADDITIVE,
    tex_id: int = MMR_VFX_TEX_PROCEDURAL_BEAM,
    color_head: int = vfx_rgba(255, 240, 160, 255),
    color_tail: int = vfx_rgba(255, 70, 20, 0),
    width_head: float = 28.0,
    width_tail: float = 4.0,
    lifetime: float = 0.35,
    uv_scroll_speed: float = 2.0,
    hdr_intensity: float = 3.0,
    min_step_dist: float = 4.0,
    subdiv_steps: int = 3,
) -> VfxRibbonDesc:
    return VfxRibbonDesc(
        mode=int(mode) & 0xFFFFFFFF,
        blend_mode=int(blend_mode) & 0xFFFFFFFF,
        tex_id=int(tex_id) & 0xFFFFFFFF,
        color_head=int(color_head) & 0xFFFFFFFF,
        color_tail=int(color_tail) & 0xFFFFFFFF,
        width_head=float(width_head),
        width_tail=float(width_tail),
        lifetime=float(lifetime),
        uv_scroll_speed=float(uv_scroll_speed),
        hdr_intensity=float(hdr_intensity),
        min_step_dist=float(min_step_dist),
        subdiv_steps=max(1, min(4, int(subdiv_steps))),
        reserved=0,
    )


def make_beam_desc(
    start_pos: Sequence[float] = (0.0, 0.0, 48.0),
    end_pos: Sequence[float] = (320.0, 0.0, 48.0),
    *,
    mode: int = MMR_VFX_BEAM_LIGHTNING,
    blend_mode: int = MMR_VFX_BLEND_ADDITIVE,
    tex_id: int = MMR_VFX_TEX_PROCEDURAL_BEAM,
    color_core: int = vfx_rgba(230, 248, 255, 255),
    color_glow: int = vfx_rgba(70, 160, 255, 200),
    width: float = 16.0,
    duration: float = 0.45,
    jitter_amp: float = 36.0,
    jitter_hz: float = 20.0,
    uv_scroll_speed: float = 4.0,
    hdr_intensity: float = 4.5,
    segments: int = 16,
    branch_count: int = 2,
) -> VfxBeamDesc:
    return VfxBeamDesc(
        mode=int(mode) & 0xFFFFFFFF,
        blend_mode=int(blend_mode) & 0xFFFFFFFF,
        tex_id=int(tex_id) & 0xFFFFFFFF,
        color_core=int(color_core) & 0xFFFFFFFF,
        color_glow=int(color_glow) & 0xFFFFFFFF,
        start_pos=(ctypes.c_float * 3)(float(start_pos[0]), float(start_pos[1]), float(start_pos[2])),
        end_pos=(ctypes.c_float * 3)(float(end_pos[0]), float(end_pos[1]), float(end_pos[2])),
        width=float(width),
        duration=float(duration),
        jitter_amp=float(jitter_amp),
        jitter_hz=float(jitter_hz),
        uv_scroll_speed=float(uv_scroll_speed),
        hdr_intensity=float(hdr_intensity),
        segments=max(4, min(32, int(segments))),
        branch_count=max(0, min(4, int(branch_count))),
    )


def make_emitter_ext(
    *,
    emitter_id: int = 0,
    render_mode: int = 0,
    emit_shape: Optional[int] = None,
    shape_radius: Optional[float] = None,
    shape_inner_radius: Optional[float] = None,
    stretch_scale: Optional[float] = None,
    curl_strength: Optional[float] = None,
    curl_freq: Optional[float] = None,
    attractor_pos: Sequence[float] = (0.0, 0.0, 0.0),
    attractor_strength: float = 0.0,
    bounce_restitution: float = 0.5,
    bounce_enable: bool = False,
    dissolve_tex_id: int = 0,
    dissolve_edge_color: int = 0,
    dissolve_edge_width: float = 0.0,
    uv_scroll_u: float = 0.0,
    uv_scroll_v: float = 0.0,
    polar_enable: bool = False,
    distortion_strength: float = 0.0,
    light_enable: Optional[bool] = None,
    light_radius: Optional[float] = None,
    light_intensity: Optional[float] = None,
    light_color_rgba: Optional[int] = None,
    sub_emitter_asset_id: Optional[int] = None,
    sub_trigger_flags: int = 0,
    wrap_mode: int = 0,
    # Legacy keyword aliases
    shape_type: int = 0,
    shape_params: Sequence[float] = (0.0, 0.0, 0.0, 0.0),
    turbulence_amp: float = 0.0,
    turbulence_freq: float = 1.0,
    stretch_factor: float = 1.0,
    auto_light_enabled: bool = False,
    auto_light_color: Sequence[float] = (1.0, 0.7, 0.3),
    auto_light_radius: float = 180.0,
    auto_light_intensity: float = 1.0,
    sub_emitter_on_death: int = 0,
    **_: Any,
) -> MmrVfxEmitterExt:
    sp = list(shape_params[:4])
    while len(sp) < 4:
        sp.append(0.0)
    ap = list(attractor_pos[:3])
    while len(ap) < 3:
        ap.append(0.0)
    lc = list(auto_light_color[:3])
    while len(lc) < 3:
        lc.append(1.0)
    if light_color_rgba is None:
        packed_lc = vfx_rgba(
            max(0, min(255, int(round(float(lc[0]) * 255.0)))),
            max(0, min(255, int(round(float(lc[1]) * 255.0)))),
            max(0, min(255, int(round(float(lc[2]) * 255.0)))),
            255,
        )
    else:
        packed_lc = int(light_color_rgba) & 0xFFFFFFFF

    return MmrVfxEmitterExt(
        struct_size=ctypes.sizeof(MmrVfxEmitterExt),
        emitter_id=int(emitter_id) & 0xFFFFFFFF,
        render_mode=int(render_mode) & 0xFFFFFFFF,
        emit_shape=int(shape_type if emit_shape is None else emit_shape) & 0xFFFFFFFF,
        shape_radius=float(sp[0] if shape_radius is None else shape_radius),
        shape_inner_radius=float(sp[1] if shape_inner_radius is None else shape_inner_radius),
        stretch_scale=float(stretch_factor if stretch_scale is None else stretch_scale),
        curl_strength=float(turbulence_amp if curl_strength is None else curl_strength),
        curl_freq=float(turbulence_freq if curl_freq is None else curl_freq),
        attractor_pos=(ctypes.c_float * 3)(*[float(x) for x in ap]),
        attractor_strength=float(attractor_strength),
        bounce_restitution=float(bounce_restitution),
        bounce_enable=1 if bounce_enable else 0,
        dissolve_tex_id=int(dissolve_tex_id) & 0xFFFFFFFF,
        dissolve_edge_color=int(dissolve_edge_color) & 0xFFFFFFFF,
        dissolve_edge_width=float(dissolve_edge_width),
        uv_scroll_u=float(uv_scroll_u),
        uv_scroll_v=float(uv_scroll_v),
        polar_enable=1 if polar_enable else 0,
        distortion_strength=float(distortion_strength),
        light_enable=1 if (auto_light_enabled if light_enable is None else light_enable) else 0,
        light_radius=float(auto_light_radius if light_radius is None else light_radius),
        light_intensity=float(auto_light_intensity if light_intensity is None else light_intensity),
        light_color_rgba=packed_lc,
        sub_emitter_asset_id=int(sub_emitter_on_death if sub_emitter_asset_id is None else sub_emitter_asset_id) & 0xFFFFFFFF,
        sub_trigger_flags=int(sub_trigger_flags) & 0xFFFFFFFF,
        wrap_mode=int(wrap_mode) & 0xFFFFFFFF,
    )


def make_chain_lightning_desc(
    *,
    blend_mode: int = MMR_VFX_BLEND_ADDITIVE,
    tex_id: int = MMR_VFX_TEX_PROCEDURAL_BEAM,
    color_core: int = vfx_rgba(235, 250, 255, 255),
    color_glow: int = vfx_rgba(70, 160, 255, 220),
    width: float = 16.0,
    taper_end: Optional[float] = None,
    duration: float = 0.45,
    jitter_amp: float = 32.0,
    jitter_hz: float = 20.0,
    ghost_fade_sec: Optional[float] = None,
    curve_bend: float = 0.0,
    uv_scroll_speed: float = 4.0,
    hdr_intensity: float = 4.0,
    segments_per_hop: int = 12,
    branch_count: int = 2,
    impact_spark_count: int = 4,
    light_enable: Optional[bool] = None,
    light_radius: Optional[float] = None,
    light_intensity: Optional[float] = None,
    reserved: int = 0,
    # Legacy keyword aliases
    width_taper: float = 0.85,
    fade_out_time: float = 0.15,
    auto_light_enabled: bool = True,
    auto_light_radius: float = 220.0,
    auto_light_intensity: float = 1.5,
    **_: Any,
) -> MmrVfxChainLightningDesc:
    ptr_default: Any = None if ctypes.sizeof(ctypes.c_void_p) == 4 else 0
    return MmrVfxChainLightningDesc(
        struct_size=ctypes.sizeof(MmrVfxChainLightningDesc),
        blend_mode=int(blend_mode) & 0xFFFFFFFF,
        tex_id=int(tex_id) & 0xFFFFFFFF,
        color_core=int(color_core) & 0xFFFFFFFF,
        color_glow=int(color_glow) & 0xFFFFFFFF,
        points_xyz=ptr_default,
        point_count=0,
        width=float(width),
        taper_end=float(width_taper if taper_end is None else taper_end),
        duration=float(duration),
        jitter_amp=float(jitter_amp),
        jitter_hz=float(jitter_hz),
        ghost_fade_sec=float(fade_out_time if ghost_fade_sec is None else ghost_fade_sec),
        curve_bend=float(curve_bend),
        uv_scroll_speed=float(uv_scroll_speed),
        hdr_intensity=float(hdr_intensity),
        segments_per_hop=max(1, min(64, int(segments_per_hop))),
        branch_count=max(0, min(8, int(branch_count))),
        impact_spark_count=max(0, int(impact_spark_count)),
        light_enable=1 if (auto_light_enabled if light_enable is None else light_enable) else 0,
        light_radius=float(auto_light_radius if light_radius is None else light_radius),
        light_intensity=float(auto_light_intensity if light_intensity is None else light_intensity),
        reserved=int(reserved) & 0xFFFFFFFF,
    )


def make_ring_desc(
    pos: Sequence[float] = (0.0, 0.0, 0.0),
    *,
    normal: Sequence[float] = (0.0, 0.0, 1.0),
    inner_r_start: float = 0.0,
    inner_r_end: float = 200.0,
    outer_r_start: Optional[float] = None,
    outer_r_end: Optional[float] = None,
    duration: float = 0.6,
    segments: int = 32,
    color_start: Optional[int] = None,
    color_end: Optional[int] = None,
    tex_id: int = MMR_VFX_TEX_PROCEDURAL_BEAM,
    dissolve_tex_id: int = 0,
    blend_mode: int = MMR_VFX_BLEND_ADDITIVE,
    uv_scroll_u: Optional[float] = None,
    uv_scroll_v: float = 0.0,
    hdr_intensity: float = 2.5,
    distortion_strength: float = 0.0,
    dissolve_edge_width: float = 0.0,
    flags: int = 0,
    # Legacy keyword aliases
    radius_start: float = 20.0,
    radius_end: float = 260.0,
    color_inner: int = vfx_rgba(255, 220, 140, 255),
    color_outer: int = vfx_rgba(255, 90, 20, 0),
    uv_scroll_speed: float = 1.0,
    **_: Any,
) -> MmrVfxRingDesc:
    return MmrVfxRingDesc(
        struct_size=ctypes.sizeof(MmrVfxRingDesc),
        pos=(ctypes.c_float * 3)(float(pos[0]), float(pos[1]), float(pos[2])),
        normal=(ctypes.c_float * 3)(float(normal[0]), float(normal[1]), float(normal[2])),
        inner_r_start=float(inner_r_start),
        inner_r_end=float(inner_r_end),
        outer_r_start=float(radius_start if outer_r_start is None else outer_r_start),
        outer_r_end=float(radius_end if outer_r_end is None else outer_r_end),
        duration=float(duration),
        segments=max(4, min(128, int(segments))),
        color_start=int(color_inner if color_start is None else color_start) & 0xFFFFFFFF,
        color_end=int(color_outer if color_end is None else color_end) & 0xFFFFFFFF,
        tex_id=int(tex_id) & 0xFFFFFFFF,
        dissolve_tex_id=int(dissolve_tex_id) & 0xFFFFFFFF,
        blend_mode=int(blend_mode) & 0xFFFFFFFF,
        uv_scroll_u=float(uv_scroll_speed if uv_scroll_u is None else uv_scroll_u),
        uv_scroll_v=float(uv_scroll_v),
        hdr_intensity=float(hdr_intensity),
        distortion_strength=float(distortion_strength),
        dissolve_edge_width=float(dissolve_edge_width),
        flags=int(flags) & 0xFFFFFFFF,
    )


def _validate_asset_bytes(raw: bytes) -> Optional[str]:
    """Validate `.mmrfx` JSON or Effekseer `.efk`/`.efkefc` binary container for offline parity."""
    if not raw or len(raw) > MMR_VFX_MAX_SINGLE_ASSET_BYTES:
        return None
    if len(raw) >= 4 and raw[:4] in (b"SKFE", b"EFKE"):
        return "efk"
    text = raw.lstrip(b"\xef\xbb\xbf").strip()
    if not text.startswith(b"{"):
        return None
    try:
        doc = json.loads(text.decode("utf-8"), parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(doc, dict):
        return None
    layers = doc.get("layers")
    if not isinstance(layers, list) or not layers:
        return None

    def valid_color(value: str) -> bool:
        if value.startswith("#"):
            digits = value[1:]
            return len(digits) in (3, 4, 6, 8) and all(ch in "0123456789abcdefABCDEF" for ch in digits)
        if value.lower().startswith("0x"):
            digits = value[2:]
            return len(digits) in (6, 8) and all(ch in "0123456789abcdefABCDEF" for ch in digits)
        return False

    def validate_value(value: Any, key: str = "") -> bool:
        if isinstance(value, bool):
            return True
        if isinstance(value, (int, float)):
            try:
                return math.isfinite(float(value))
            except (OverflowError, ValueError):
                return False
        if isinstance(value, str):
            return not ("color" in key.lower() and not valid_color(value))
        if isinstance(value, list):
            return all(validate_value(item, key) for item in value)
        if isinstance(value, dict):
            return all(validate_value(item, str(item_key)) for item_key, item in value.items())
        return value is None

    if not validate_value(doc):
        return None
    for layer in layers:
        if not isinstance(layer, dict):
            return None
        if not validate_value(layer):
            return None
        tex = layer.get("texture", "")
        if isinstance(tex, str) and tex:
            if tex.startswith(("/", "\\")) or ".." in tex or (len(tex) >= 2 and tex[1] == ":"):
                return None
    return "mmrfx"


def resolve_vfx_asset_path(filename: str) -> Path:
    """Resolve a `.mmrfx` / `.efk` asset path under `WAR3PY_ASSETS_DIR/vfx` or template `assets/vfx`."""
    env_assets = os.environ.get("WAR3PY_ASSETS_DIR", "").strip()
    if env_assets:
        cand = Path(env_assets) / "vfx" / filename
        if cand.is_file():
            return cand
    return Path(__file__).resolve().parent.parent / "assets" / "vfx" / filename


class VfxSystemClient:
    """Two-tier CDLL binding for Wave 2 `mmr_vfx_*` (@268..@280) with 64-bit Studio offline parity."""

    def __init__(self, dll_path: Optional[str] = None, offline: bool = False) -> None:
        self._dll: Optional[ctypes.CDLL] = None
        self._live = False
        self._next_id = 1
        self._emitters: Dict[int, VfxEmitterDesc] = {}
        self._ribbons: Dict[int, Tuple[VfxRibbonDesc, list]] = {}
        self._beams: Dict[int, VfxBeamDesc] = {}
        self._assets: Dict[int, Tuple[str, str, int]] = {}  # id -> (tag, kind, byte_len)
        self._asset_instances: Dict[int, int] = {}
        self._textures: Dict[int, Tuple[str, int, int, int]] = {}
        self._emitter_transforms: Dict[int, Tuple[float, float, float, float, float, float, float]] = {}
        self._emitter_exts: Dict[int, MmrVfxEmitterExt] = {}
        self._manual_particles: Dict[int, int] = {}
        self._rings: Dict[int, MmrVfxRingDesc] = {}
        self._beam_beziers: Dict[int, list] = {}
        self._chain_lightnings: Dict[int, Tuple[MmrVfxChainLightningDesc, list]] = {}
        self._terrain_enabled: bool = False
        self._terrain_offset: float = 0.0
        self._auto_light_enabled: bool = False
        self._auto_light_radius_scale: float = 1.0
        self._auto_light_intensity_scale: float = 1.0
        self._distortion_enabled: bool = False
        self._distortion_strength: float = 1.0
        self._pressure_level = MMR_VFX_PRESSURE_L0
        self._trim_calls = 0

        if not offline and platform.architecture()[0] == "32bit":
            if dll_path is None:
                try:
                    from core.m22_native_dll import load_first_native_dll

                    self._dll, _ = load_first_native_dll(
                        ("mmr_engine.dll",),
                        calling_convention="cdecl",
                        required_exports=("mmr_vfx_spawn_emitter", "mmr_vfx_get_stats_json"),
                    )
                except Exception:
                    self._dll = None
            if self._dll is None:
                target = dll_path or os.environ.get("MMR_ENGINE_DLL", "mmr_engine.dll")
                try:
                    self._dll = ctypes.CDLL(target)
                except OSError:
                    self._dll = None
            if self._dll is not None:
                self._bind_exports()

    def _bind_exports(self) -> None:
        specs = {
            "mmr_vfx_spawn_emitter": (ctypes.c_uint32, [ctypes.POINTER(VfxEmitterDesc)]),
            "mmr_vfx_stop_emitter": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_vfx_ribbon_create": (ctypes.c_uint32, [ctypes.POINTER(VfxRibbonDesc)]),
            "mmr_vfx_ribbon_push_sample": (
                ctypes.c_int,
                [
                    ctypes.c_uint32,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                ],
            ),
            "mmr_vfx_ribbon_destroy": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_vfx_spawn_beam": (ctypes.c_uint32, [ctypes.POINTER(VfxBeamDesc)]),
            "mmr_vfx_stop_beam": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_vfx_load_asset_memory": (ctypes.c_uint32, [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t]),
            "mmr_vfx_unload_asset": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_vfx_spawn_asset": (
                ctypes.c_uint32,
                [ctypes.c_uint32, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float],
            ),
            "mmr_vfx_trim_memory": (ctypes.c_int, [ctypes.c_int]),
            "mmr_vfx_get_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
            "mmr_vfx_clear_all": (None, []),
        }
        bound = 0
        for name, (restype, argtypes) in specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
                bound += 1
            except AttributeError:
                setattr(self, "_" + name, None)
        self._live = bound == len(specs)

        # Optional v0.5.0 exports: older DLLs lacking these keep all v0.4.0 APIs live.
        opt_specs = {
            "mmr_vfx_register_texture_memory": (
                ctypes.c_uint32,
                [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t],
            ),
            "mmr_vfx_unregister_texture": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_vfx_emitter_set_transform": (
                ctypes.c_int,
                [
                    ctypes.c_uint32,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                ],
            ),
            "mmr_vfx_emitter_burst": (ctypes.c_int, [ctypes.c_uint32, ctypes.c_uint32]),
            "mmr_vfx_spawn_particles": (
                ctypes.c_int,
                [ctypes.POINTER(MmrVfxEmitterDesc), ctypes.c_uint32],
            ),
            "mmr_vfx_ribbon_push_point": (
                ctypes.c_int,
                [ctypes.c_uint32, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float],
            ),
            "mmr_vfx_ribbon_push_blade": (
                ctypes.c_int,
                [
                    ctypes.c_uint32,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                ],
            ),
            "mmr_vfx_beam_update_endpoints": (
                ctypes.c_int,
                [
                    ctypes.c_uint32,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                ],
            ),
            "mmr_vfx_stop_asset_instance": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_vfx_emitter_set_ext": (ctypes.c_int, [ctypes.POINTER(MmrVfxEmitterExt)]),
            "mmr_vfx_spawn_chain_lightning": (
                ctypes.c_uint32,
                [ctypes.POINTER(MmrVfxChainLightningDesc)],
            ),
            "mmr_vfx_beam_set_bezier": (
                ctypes.c_int,
                [
                    ctypes.c_uint32,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                    ctypes.c_float,
                ],
            ),
            "mmr_vfx_spawn_ring": (ctypes.c_uint32, [ctypes.POINTER(MmrVfxRingDesc)]),
            "mmr_vfx_stop_ring": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_vfx_set_terrain_height_enabled": (ctypes.c_int, [ctypes.c_int]),
            "mmr_vfx_set_auto_light_enabled": (ctypes.c_int, [ctypes.c_int]),
            "mmr_vfx_set_distortion_enabled": (ctypes.c_int, [ctypes.c_int]),
        }
        for name, (restype, argtypes) in opt_specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
            except AttributeError:
                setattr(self, "_" + name, None)

    @property
    def is_native(self) -> bool:
        return self._live

    def _alloc_id(self) -> int:
        hid = self._next_id
        self._next_id += 1
        return hid

    def spawn_emitter(self, desc: VfxEmitterDesc) -> int:
        """Spawn a soft flipbook GPU particle emitter (@268). Returns handle > 0 or 0 on rejection."""
        if not isinstance(desc, VfxEmitterDesc):
            return 0
        if not _all_finite(
            desc.pos[0], desc.pos[1], desc.pos[2],
            desc.spread_rad, desc.speed_min, desc.speed_max,
            desc.life_min, desc.life_max, desc.size_start, desc.size_end,
            desc.gravity, desc.drag, desc.hdr_intensity,
        ):
            return 0
        if desc.life_max <= 0.0 or desc.size_start < 0.0 or desc.size_end < 0.0:
            return 0
        fn = getattr(self, "_mmr_vfx_spawn_emitter", None)
        if self._live and fn is not None:
            return int(fn(ctypes.byref(desc)))
        if len(self._emitters) >= MMR_VFX_MAX_EMITTERS:
            return 0
        eid = self._alloc_id()
        self._emitters[eid] = VfxEmitterDesc.from_buffer_copy(desc)
        return eid

    def stop_emitter(self, emitter_id: int) -> bool:
        """Stop and destroy a particle emitter (@269)."""
        eid = int(emitter_id)
        if eid <= 0 or eid > 0xFFFFFFFF:
            return False
        fn = getattr(self, "_mmr_vfx_stop_emitter", None)
        if self._live and fn is not None:
            return bool(fn(eid))
        return self._emitters.pop(eid, None) is not None

    def create_ribbon(self, desc: VfxRibbonDesc) -> int:
        """Create a 3D ribbon trail (Blade Arc Catmull-Rom or Projectile trail, @270)."""
        if not isinstance(desc, VfxRibbonDesc):
            return 0
        if not _all_finite(desc.width_head, desc.width_tail, desc.lifetime, desc.hdr_intensity):
            return 0
        if desc.lifetime <= 0.0 or desc.width_head < 0.0 or desc.width_tail < 0.0:
            return 0
        fn = getattr(self, "_mmr_vfx_ribbon_create", None)
        if self._live and fn is not None:
            return int(fn(ctypes.byref(desc)))
        if len(self._ribbons) >= MMR_VFX_MAX_RIBBONS:
            return 0
        rid = self._alloc_id()
        self._ribbons[rid] = (VfxRibbonDesc.from_buffer_copy(desc), [])
        return rid

    def push_ribbon_sample(
        self,
        ribbon_id: int,
        ax: float,
        ay: float,
        az: float,
        bx: float = 0.0,
        by: float = 0.0,
        bz: float = 0.0,
        width_override: float = 0.0,
    ) -> bool:
        """Push a sample to a 3D ribbon (@271). Blade arc uses (a=base, b=tip); projectile uses a + width_override."""
        rid = int(ribbon_id)
        if rid <= 0 or rid > 0xFFFFFFFF or not _all_finite(ax, ay, az, bx, by, bz, width_override):
            return False
        fn = getattr(self, "_mmr_vfx_ribbon_push_sample", None)
        if self._live and fn is not None:
            return bool(fn(rid, float(ax), float(ay), float(az), float(bx), float(by), float(bz), float(width_override)))
        rec = self._ribbons.get(rid)
        if rec is None:
            return False
        pts = rec[1]
        pts.append((float(ax), float(ay), float(az), float(bx), float(by), float(bz), float(width_override)))
        if len(pts) > MMR_VFX_MAX_RIBBON_POINTS:
            del pts[:-MMR_VFX_MAX_RIBBON_POINTS]
        return True

    def ribbon_push_point(self, ribbon_id: int, x: float, y: float, z: float, width_override: float = 0.0) -> bool:
        if isinstance(ribbon_id, bool):
            return False
        rid = int(ribbon_id)
        if rid <= 0 or rid > 0xFFFFFFFF or not _all_finite(x, y, z, width_override) or float(width_override) < 0.0:
            return False
        fn = getattr(self, "_mmr_vfx_ribbon_push_point", None)
        if self._live and fn is not None:
            return bool(fn(rid, float(x), float(y), float(z), float(width_override)))
        return self.push_ribbon_sample(rid, x, y, z, x, y, z, width_override)

    def push_ribbon_point(self, ribbon_id: int, x: float, y: float, z: float, width_override: float = 0.0) -> bool:
        return self.ribbon_push_point(ribbon_id, x, y, z, width_override)

    def ribbon_push_blade(
        self,
        ribbon_id: int,
        base_x: float,
        base_y: float,
        base_z: float,
        tip_x: float,
        tip_y: float,
        tip_z: float,
    ) -> bool:
        if isinstance(ribbon_id, bool):
            return False
        rid = int(ribbon_id)
        if rid <= 0 or rid > 0xFFFFFFFF or not _all_finite(base_x, base_y, base_z, tip_x, tip_y, tip_z):
            return False
        fn = getattr(self, "_mmr_vfx_ribbon_push_blade", None)
        if self._live and fn is not None:
            return bool(fn(rid, float(base_x), float(base_y), float(base_z), float(tip_x), float(tip_y), float(tip_z)))
        return self.push_ribbon_sample(rid, base_x, base_y, base_z, tip_x, tip_y, tip_z, 0.0)

    def push_ribbon_blade(
        self,
        ribbon_id: int,
        base_x: float,
        base_y: float,
        base_z: float,
        tip_x: float,
        tip_y: float,
        tip_z: float,
    ) -> bool:
        return self.ribbon_push_blade(ribbon_id, base_x, base_y, base_z, tip_x, tip_y, tip_z)

    def destroy_ribbon(self, ribbon_id: int) -> bool:
        """Destroy a 3D ribbon trail (@272)."""
        rid = int(ribbon_id)
        if rid <= 0 or rid > 0xFFFFFFFF:
            return False
        fn = getattr(self, "_mmr_vfx_ribbon_destroy", None)
        if self._live and fn is not None:
            return bool(fn(rid))
        return self._ribbons.pop(rid, None) is not None

    def spawn_beam(self, desc: VfxBeamDesc) -> int:
        """Spawn a 3D energy beam or fractal branching lightning bolt (@273)."""
        if not isinstance(desc, VfxBeamDesc):
            return 0
        if not _all_finite(
            desc.start_pos[0], desc.start_pos[1], desc.start_pos[2],
            desc.end_pos[0], desc.end_pos[1], desc.end_pos[2],
            desc.width, desc.duration, desc.jitter_amp, desc.jitter_hz, desc.hdr_intensity,
        ):
            return 0
        if desc.width <= 0.0:
            return 0
        fn = getattr(self, "_mmr_vfx_spawn_beam", None)
        if self._live and fn is not None:
            return int(fn(ctypes.byref(desc)))
        if len(self._beams) >= MMR_VFX_MAX_BEAMS:
            return 0
        bid = self._alloc_id()
        self._beams[bid] = VfxBeamDesc.from_buffer_copy(desc)
        return bid

    def stop_beam(self, beam_id: int) -> bool:
        """Stop and destroy a 3D beam or lightning bolt (@274)."""
        bid = int(beam_id)
        if bid <= 0 or bid > 0xFFFFFFFF:
            return False
        fn = getattr(self, "_mmr_vfx_stop_beam", None)
        if self._live and fn is not None:
            return bool(fn(bid))
        return self._beams.pop(bid, None) is not None

    def load_asset_memory(self, tag: str, data: bytes) -> int:
        """Load a `.mmrfx` JSON or Effekseer `.efk`/`.efkefc` binary asset from bytes (@275)."""
        raw = bytes(data)
        if not raw or len(raw) > MMR_VFX_MAX_SINGLE_ASSET_BYTES:
            return 0
        kind = _validate_asset_bytes(raw)
        if kind is None:
            return 0
        tag_b = str(tag or "vfx_asset").encode("utf-8", errors="ignore")[:63]
        fn = getattr(self, "_mmr_vfx_load_asset_memory", None)
        if self._live and fn is not None:
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            return int(fn(tag_b, ctypes.cast(buf, ctypes.c_void_p), len(raw)))
        if len(self._assets) >= MMR_VFX_MAX_ASSETS:
            return 0
        aid = self._alloc_id()
        self._assets[aid] = (tag_b.decode("utf-8", errors="ignore"), kind, len(raw))
        return aid

    def load_asset_file(self, path: str | Path, tag: Optional[str] = None) -> int:
        """Read and register a `.mmrfx` or `.efk`/`.efkefc` asset from disk."""
        p = Path(path)
        if not p.is_file():
            return 0
        try:
            if p.stat().st_size > MMR_VFX_MAX_SINGLE_ASSET_BYTES:
                return 0
            raw = p.read_bytes()
        except OSError:
            return 0
        return self.load_asset_memory(tag or p.stem, raw)

    def load_builtin_sample(self, filename: str) -> int:
        """Load one of the built-in template `.mmrfx` showcase assets from `assets/vfx/`."""
        return self.load_asset_file(resolve_vfx_asset_path(filename), tag=Path(filename).stem)

    def stop_asset_instance(self, instance_id: int) -> bool:
        """Stop and remove a spawned composite asset instance (v0.5.0)."""
        if isinstance(instance_id, bool):
            return False
        iid = int(instance_id)
        if iid <= 0 or iid > 0xFFFFFFFF:
            return False
        fn = getattr(self, "_mmr_vfx_stop_asset_instance", None)
        if self._live and fn is not None:
            return bool(fn(iid))
        return self._asset_instances.pop(iid, None) is not None

    def stop_asset(self, instance_id: int) -> bool:
        return self.stop_asset_instance(instance_id)

    @staticmethod
    def _validate_emitter_ext(ext: MmrVfxEmitterExt) -> bool:
        if not isinstance(ext, MmrVfxEmitterExt):
            return False
        if int(ext.struct_size) not in (0, ctypes.sizeof(MmrVfxEmitterExt)):
            return False
        vals = (
            ext.shape_radius,
            ext.shape_inner_radius,
            ext.stretch_scale,
            ext.curl_strength,
            ext.curl_freq,
            ext.attractor_pos[0],
            ext.attractor_pos[1],
            ext.attractor_pos[2],
            ext.attractor_strength,
            ext.bounce_restitution,
            ext.dissolve_edge_width,
            ext.uv_scroll_u,
            ext.uv_scroll_v,
            ext.distortion_strength,
            ext.light_radius,
            ext.light_intensity,
        )
        if not _all_finite(*vals):
            return False
        if (
            ext.shape_radius < 0.0
            or ext.shape_inner_radius < 0.0
            or ext.stretch_scale < 0.0
            or ext.curl_strength < 0.0
            or ext.curl_freq < 0.0
            or ext.bounce_restitution < 0.0
            or ext.bounce_restitution > 2.0
            or not (0.0 <= ext.dissolve_edge_width <= 1.0)
            or ext.distortion_strength < 0.0
            or ext.light_radius < 0.0
            or ext.light_intensity < 0.0
        ):
            return False
        return True

    @staticmethod
    def _parse_points3(points: Sequence[Any], min_pts: int, max_pts: int) -> Optional[list[float]]:
        if isinstance(points, (str, bytes, bytearray)):
            return None
        pts = list(points)
        if not pts:
            return None
        flat: list[float] = []
        if isinstance(pts[0], (tuple, list)):
            if len(pts) < min_pts or len(pts) > max_pts:
                return None
            for p in pts:
                if not isinstance(p, (tuple, list)) or len(p) != 3:
                    return None
                if not _all_finite(p[0], p[1], p[2]):
                    return None
                flat.extend((float(p[0]), float(p[1]), float(p[2])))
        else:
            if len(pts) % 3 != 0:
                return None
            cnt = len(pts) // 3
            if cnt < min_pts or cnt > max_pts:
                return None
            if not _all_finite(*pts):
                return None
            flat = [float(x) for x in pts]
        return flat

    def register_texture_memory(self, tag: str, data: bytes, width: int = 0, height: int = 0) -> int:
        """Register a VFX texture from encoded bytes or raw RGBA8 buffer (v0.5.0)."""
        if isinstance(width, bool) or isinstance(height, bool):
            return 0
        w, h = int(width), int(height)
        if w < 0 or h < 0 or w > MMR_VFX_MAX_TEXTURE_DIM or h > MMR_VFX_MAX_TEXTURE_DIM:
            return 0
        raw = bytes(data)
        if not raw or len(raw) > MMR_VFX_MAX_TEXTURE_BYTES:
            return 0
        if (w > 0 and h == 0) or (h > 0 and w == 0):
            return 0
        is_encoded = len(raw) >= 4 and raw[:4] in (b"DDS ", b"\x89PNG", b"BLP1", b"BLP2")
        if w > 0 and h > 0 and not is_encoded and len(raw) != w * h * 4:
            return 0
        tag_b = str(tag or "vfx_tex").encode("utf-8", errors="ignore")[:63]
        fn = getattr(self, "_mmr_vfx_register_texture_memory", None)
        if self._live and fn is not None:
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            return int(fn(tag_b, ctypes.cast(buf, ctypes.c_void_p), len(raw)))
        if len(self._textures) >= MMR_VFX_MAX_TEXTURES:
            return 0
        tid = self._alloc_id()
        self._textures[tid] = (tag_b.decode("utf-8", errors="ignore"), w, h, len(raw))
        return tid

    def register_texture(self, tag: str, data: bytes, width: int = 0, height: int = 0) -> int:
        return self.register_texture_memory(tag, data, width, height)

    def unregister_texture(self, tex_id: int) -> bool:
        """Unregister a VFX texture handle (v0.5.0)."""
        if isinstance(tex_id, bool):
            return False
        tid = int(tex_id)
        if tid <= 0 or tid > 0xFFFFFFFF:
            return False
        fn = getattr(self, "_mmr_vfx_unregister_texture", None)
        if self._live and fn is not None:
            return bool(fn(tid))
        return self._textures.pop(tid, None) is not None

    def emitter_set_transform(
        self,
        emitter_id: int,
        x: float,
        y: float,
        z: float,
        yaw: float = 0.0,
        pitch: float = 0.0,
        roll: float = 0.0,
        scale: float = 1.0,
    ) -> bool:
        """Update an active emitter world transform (v0.5.0)."""
        if isinstance(emitter_id, bool):
            return False
        eid = int(emitter_id)
        if eid <= 0 or eid > 0xFFFFFFFF or not _all_finite(x, y, z, yaw, pitch, roll, scale) or float(scale) <= 0.0:
            return False
        fn = getattr(self, "_mmr_vfx_emitter_set_transform", None)
        if self._live and fn is not None:
            return bool(fn(eid, float(x), float(y), float(z), float(yaw)))
        em = self._emitters.get(eid)
        if em is None:
            return False
        em.pos[0], em.pos[1], em.pos[2] = float(x), float(y), float(z)
        self._emitter_transforms[eid] = (float(x), float(y), float(z), float(yaw), float(pitch), float(roll), float(scale))
        return True

    def set_emitter_transform(
        self,
        emitter_id: int,
        x: float,
        y: float,
        z: float,
        yaw: float = 0.0,
        pitch: float = 0.0,
        roll: float = 0.0,
        scale: float = 1.0,
    ) -> bool:
        return self.emitter_set_transform(emitter_id, x, y, z, yaw, pitch, roll, scale)

    def emitter_burst(self, emitter_id: int, count: int) -> bool:
        """Trigger an immediate particle burst on an existing emitter (v0.5.0)."""
        if isinstance(emitter_id, bool) or isinstance(count, bool):
            return False
        eid = int(emitter_id)
        cnt = int(count)
        if eid <= 0 or eid > 0xFFFFFFFF or cnt <= 0 or cnt > MMR_VFX_MAX_PARTICLES:
            return False
        fn = getattr(self, "_mmr_vfx_emitter_burst", None)
        if self._live and fn is not None:
            return bool(fn(eid, cnt))
        if eid not in self._emitters:
            return False
        self._manual_particles[eid] = min(MMR_VFX_MAX_PARTICLES, self._manual_particles.get(eid, 0) + cnt)
        return True

    def spawn_particles(
        self,
        emitter_or_desc: int | VfxEmitterDesc,
        positions_or_count: Sequence[Any] | int,
        velocities: Optional[Sequence[Any]] = None,
    ) -> int:
        """Spawn particles while keeping the legacy emitter/positions convenience form."""
        desc_struct: Optional[VfxEmitterDesc] = None
        eid: Optional[int] = None
        if isinstance(emitter_or_desc, VfxEmitterDesc):
            desc_struct = VfxEmitterDesc.from_buffer_copy(emitter_or_desc)
            if isinstance(positions_or_count, bool):
                return 0
            cnt = int(positions_or_count)
            if cnt <= 0 or cnt > MMR_VFX_MAX_PARTICLES:
                return 0
        else:
            if isinstance(emitter_or_desc, bool):
                return 0
            eid = int(emitter_or_desc)
            if eid <= 0 or eid > 0xFFFFFFFF:
                return 0
            pos_flat = self._parse_points3(positions_or_count, 1, MMR_VFX_MAX_PARTICLES)
            if pos_flat is None:
                return 0
            cnt = len(pos_flat) // 3
            if velocities is not None and self._parse_points3(velocities, cnt, cnt) is None:
                return 0
            desc_struct = VfxEmitterDesc.from_buffer_copy(self._emitters[eid]) if eid in self._emitters else make_emitter_desc(pos=pos_flat[:3])

        fn = getattr(self, "_mmr_vfx_spawn_particles", None)
        if self._live and fn is not None and desc_struct is not None:
            return int(fn(ctypes.byref(desc_struct), cnt))
        if eid is None:
            return cnt
        if eid not in self._emitters:
            return 0
        self._manual_particles[eid] = min(MMR_VFX_MAX_PARTICLES, self._manual_particles.get(eid, 0) + cnt)
        return cnt

    def beam_update_endpoints(self, beam_id: int, start_pos: Sequence[float], end_pos: Sequence[float]) -> bool:
        """Update start and end endpoints of an active beam (v0.5.0)."""
        if isinstance(beam_id, bool) or len(start_pos) != 3 or len(end_pos) != 3:
            return False
        bid = int(beam_id)
        if bid <= 0 or bid > 0xFFFFFFFF:
            return False
        if not _all_finite(*start_pos, *end_pos):
            return False
        sx, sy, sz = (float(start_pos[0]), float(start_pos[1]), float(start_pos[2]))
        ex, ey, ez = (float(end_pos[0]), float(end_pos[1]), float(end_pos[2]))
        fn = getattr(self, "_mmr_vfx_beam_update_endpoints", None)
        if self._live and fn is not None:
            return bool(fn(bid, sx, sy, sz, ex, ey, ez))
        bm = self._beams.get(bid)
        if bm is None:
            return False
        bm.start_pos[0], bm.start_pos[1], bm.start_pos[2] = sx, sy, sz
        bm.end_pos[0], bm.end_pos[1], bm.end_pos[2] = ex, ey, ez
        return True

    def set_beam_endpoints(self, beam_id: int, start_pos: Sequence[float], end_pos: Sequence[float]) -> bool:
        return self.beam_update_endpoints(beam_id, start_pos, end_pos)

    def spawn_emitter_ext(self, desc: VfxEmitterDesc, ext: MmrVfxEmitterExt) -> int:
        """Spawn an emitter and attach v0.5.0 extended parameters."""
        if not isinstance(desc, VfxEmitterDesc) or not self._validate_emitter_ext(ext):
            return 0
        eid = self.spawn_emitter(desc)
        if eid <= 0:
            return 0
        if not self.emitter_set_ext(eid, ext):
            self.stop_emitter(eid)
            return 0
        return eid

    def emitter_set_ext(self, emitter_id: int, ext: MmrVfxEmitterExt) -> bool:
        """Update v0.5.0 extended parameters on an existing emitter."""
        if isinstance(emitter_id, bool) or not self._validate_emitter_ext(ext):
            return False
        eid = int(emitter_id)
        if eid <= 0 or eid > 0xFFFFFFFF:
            return False
        copied = MmrVfxEmitterExt.from_buffer_copy(ext)
        copied.struct_size = ctypes.sizeof(MmrVfxEmitterExt)
        copied.emitter_id = eid
        fn = getattr(self, "_mmr_vfx_emitter_set_ext", None)
        if self._live and fn is not None:
            return bool(fn(ctypes.byref(copied)))
        if eid not in self._emitters:
            return False
        self._emitter_exts[eid] = copied
        return True

    def set_emitter_ext(self, emitter_id: int, ext: MmrVfxEmitterExt) -> bool:
        return self.emitter_set_ext(emitter_id, ext)

    def spawn_chain_lightning(
        self,
        desc: MmrVfxChainLightningDesc,
        points: Optional[Sequence[Any]] = None,
    ) -> int:
        """Spawn a multi-hop chain lightning bolt across 2..16 world nodes (v0.5.0)."""
        if not isinstance(desc, MmrVfxChainLightningDesc):
            return 0
        if int(desc.struct_size) not in (0, ctypes.sizeof(MmrVfxChainLightningDesc)):
            return 0
        if not _all_finite(
            desc.width, desc.taper_end, desc.duration, desc.jitter_amp, desc.jitter_hz,
            desc.ghost_fade_sec, desc.curve_bend, desc.uv_scroll_speed, desc.hdr_intensity,
            desc.light_radius, desc.light_intensity,
        ):
            return 0
        if (
            desc.width <= 0.0
            or desc.taper_end < 0.0
            or desc.duration <= 0.0
            or desc.jitter_amp < 0.0
            or desc.jitter_hz < 0.0
            or desc.ghost_fade_sec < 0.0
            or desc.hdr_intensity < 0.0
            or desc.light_radius < 0.0
            or desc.light_intensity < 0.0
            or int(desc.segments_per_hop) == 0
        ):
            return 0
        copied = MmrVfxChainLightningDesc.from_buffer_copy(desc)
        if copied.struct_size == 0:
            copied.struct_size = ctypes.sizeof(MmrVfxChainLightningDesc)
        arr = None
        if points is not None:
            flat = self._parse_points3(points, 2, MMR_VFX_MAX_CHAIN_POINTS)
            if flat is None:
                return 0
            node_cnt = len(flat) // 3
            if node_cnt > MMR_VFX_MAX_CHAIN_POINTS:
                return 0
            copied.point_count = node_cnt
            if ctypes.sizeof(ctypes.c_void_p) == 4:
                arr = (ctypes.c_float * len(flat))(*flat)
                copied.points_xyz = ctypes.cast(arr, ctypes.POINTER(ctypes.c_float))
            else:
                copied.points_xyz = int(copied.points_xyz) or 1
        else:
            node_cnt = int(copied.point_count)
            if node_cnt < 2 or node_cnt > MMR_VFX_MAX_CHAIN_POINTS or not bool(copied.points_xyz):
                return 0
            if ctypes.sizeof(ctypes.c_void_p) == 4:
                flat = [float(copied.points_xyz[i]) for i in range(node_cnt * 3)]
                if not _all_finite(*flat):
                    return 0
            else:
                flat = []
        fn = getattr(self, "_mmr_vfx_spawn_chain_lightning", None)
        if self._live and fn is not None:
            return int(fn(ctypes.byref(copied)))
        if len(self._beams) + len(self._chain_lightnings) >= MMR_VFX_MAX_BEAMS:
            return 0
        cid = self._alloc_id()
        self._chain_lightnings[cid] = (copied, flat)
        return cid

    def beam_set_bezier(
        self,
        beam_id: int,
        control_points: Sequence[Any] | float,
        ctrl_y: Optional[float] = None,
        ctrl_z: Optional[float] = None,
        taper_end: float = 1.0,
        ghost_fade_sec: float = 0.0,
    ) -> bool:
        """Configure Bezier control data with tuple and scalar calling forms."""
        if isinstance(beam_id, bool):
            return False
        bid = int(beam_id)
        if bid <= 0 or bid > 0xFFFFFFFF:
            return False
        if ctrl_y is not None or ctrl_z is not None or isinstance(control_points, (int, float)):
            if ctrl_y is None or ctrl_z is None:
                return False
            flat = [float(control_points), float(ctrl_y), float(ctrl_z)]
        else:
            flat = self._parse_points3(control_points, 1, MMR_VFX_MAX_BEZIER_POINTS)
            if flat is None:
                return False
        if not _all_finite(*flat[:3], taper_end, ghost_fade_sec):
            return False
        ctrl_x, ctrl_y_value, ctrl_z_value = flat[:3]
        fn = getattr(self, "_mmr_vfx_beam_set_bezier", None)
        if self._live and fn is not None:
            return bool(fn(bid, ctrl_x, ctrl_y_value, ctrl_z_value, float(taper_end), float(ghost_fade_sec)))
        bm = self._beams.get(bid)
        if bm is None:
            return False
        bm.start_pos[0], bm.start_pos[1], bm.start_pos[2] = flat[0], flat[1], flat[2]
        bm.end_pos[0], bm.end_pos[1], bm.end_pos[2] = flat[-3], flat[-2], flat[-1]
        self._beam_beziers[bid] = flat
        return True

    def spawn_beam_bezier(self, desc: VfxBeamDesc, control_points: Sequence[Any]) -> int:
        """Spawn a smooth Bezier curved energy beam across 2..16 control points (v0.5.0)."""
        if not isinstance(desc, VfxBeamDesc):
            return 0
        if not _all_finite(
            desc.width, desc.duration, desc.jitter_amp, desc.jitter_hz, desc.uv_scroll_speed, desc.hdr_intensity,
        ) or desc.width <= 0.0:
            return 0
        flat = self._parse_points3(control_points, 2, MMR_VFX_MAX_BEZIER_POINTS)
        if flat is None:
            return 0
        copied = VfxBeamDesc.from_buffer_copy(desc)
        copied.start_pos[0], copied.start_pos[1], copied.start_pos[2] = flat[0], flat[1], flat[2]
        copied.end_pos[0], copied.end_pos[1], copied.end_pos[2] = flat[-3], flat[-2], flat[-1]
        bid = self.spawn_beam(copied)
        if bid <= 0:
            return 0
        if not self.beam_set_bezier(bid, control_points):
            self.stop_beam(bid)
            return 0
        return bid

    def spawn_ring(self, desc: MmrVfxRingDesc) -> int:
        """Spawn an expanding shockwave/aura ring effect (v0.5.0)."""
        if not isinstance(desc, MmrVfxRingDesc):
            return 0
        if int(desc.struct_size) not in (0, ctypes.sizeof(MmrVfxRingDesc)):
            return 0
        if not _all_finite(
            desc.pos[0], desc.pos[1], desc.pos[2],
            desc.normal[0], desc.normal[1], desc.normal[2],
            desc.inner_r_start, desc.inner_r_end,
            desc.outer_r_start, desc.outer_r_end,
            desc.duration, desc.uv_scroll_u, desc.uv_scroll_v,
            desc.hdr_intensity, desc.distortion_strength, desc.dissolve_edge_width,
        ):
            return 0
        if (
            desc.inner_r_start < 0.0
            or desc.inner_r_end < 0.0
            or desc.outer_r_start < 0.0
            or desc.outer_r_end < 0.0
            or desc.duration <= 0.0
            or desc.hdr_intensity < 0.0
            or desc.distortion_strength < 0.0
            or not (0.0 <= desc.dissolve_edge_width <= 1.0)
            or not (4 <= int(desc.segments) <= 128)
        ):
            return 0
        copied = MmrVfxRingDesc.from_buffer_copy(desc)
        if copied.struct_size == 0:
            copied.struct_size = ctypes.sizeof(MmrVfxRingDesc)
        fn = getattr(self, "_mmr_vfx_spawn_ring", None)
        if self._live and fn is not None:
            return int(fn(ctypes.byref(copied)))
        if len(self._rings) >= MMR_VFX_MAX_RINGS:
            return 0
        rid = self._alloc_id()
        self._rings[rid] = copied
        return rid

    def stop_ring(self, ring_id: int) -> bool:
        """Stop and destroy a shockwave/aura ring effect (v0.5.0)."""
        if isinstance(ring_id, bool):
            return False
        rid = int(ring_id)
        if rid <= 0 or rid > 0xFFFFFFFF:
            return False
        fn = getattr(self, "_mmr_vfx_stop_ring", None)
        if self._live and fn is not None:
            return bool(fn(rid))
        return self._rings.pop(rid, None) is not None

    def set_terrain_height_enabled(self, enabled: bool, height_offset: float = 0.0) -> bool:
        """Configure VFX terrain-snapping height awareness (v0.5.0)."""
        if not isinstance(enabled, bool) or not _all_finite(height_offset):
            return False
        off = float(height_offset)
        if off < -4096.0 or off > 4096.0:
            return False
        fn = getattr(self, "_mmr_vfx_set_terrain_height_enabled", None)
        if self._live:
            if fn is None:
                return False
            if not bool(fn(1 if enabled else 0)):
                return False
        self._terrain_enabled = enabled
        self._terrain_offset = off
        return True

    def set_terrain_config(self, enabled: bool, height_offset: float = 0.0) -> bool:
        return self.set_terrain_height_enabled(enabled, height_offset)

    def set_auto_light_enabled(
        self,
        enabled: bool,
        radius_scale: float = 1.0,
        intensity_scale: float = 1.0,
    ) -> bool:
        """Configure automatic dynamic point light injection from VFX (v0.5.0)."""
        if not isinstance(enabled, bool) or not _all_finite(radius_scale, intensity_scale):
            return False
        rs, isc = float(radius_scale), float(intensity_scale)
        if not (0.0 <= rs <= 8.0) or not (0.0 <= isc <= 8.0):
            return False
        fn = getattr(self, "_mmr_vfx_set_auto_light_enabled", None)
        if self._live:
            if fn is None:
                return False
            if not bool(fn(1 if enabled else 0)):
                return False
        self._auto_light_enabled = enabled
        self._auto_light_radius_scale = rs
        self._auto_light_intensity_scale = isc
        return True

    def set_auto_light_config(
        self,
        enabled: bool,
        radius_scale: float = 1.0,
        intensity_scale: float = 1.0,
    ) -> bool:
        return self.set_auto_light_enabled(enabled, radius_scale, intensity_scale)

    def set_distortion_enabled(self, enabled: bool, strength: float = 1.0) -> bool:
        """Configure VFX screen-space refraction/distortion pass (v0.5.0)."""
        if not isinstance(enabled, bool) or not _all_finite(strength):
            return False
        st = float(strength)
        if not (0.0 <= st <= 8.0):
            return False
        fn = getattr(self, "_mmr_vfx_set_distortion_enabled", None)
        if self._live:
            if fn is None:
                return False
            if not bool(fn(1 if enabled else 0)):
                return False
        self._distortion_enabled = enabled
        self._distortion_strength = st
        return True

    def set_distortion_config(self, enabled: bool, strength: float = 1.0) -> bool:
        return self.set_distortion_enabled(enabled, strength)

    def unload_asset(self, asset_id: int) -> bool:
        """Unload a registered VFX asset (@276)."""
        aid = int(asset_id)
        if aid <= 0 or aid > 0xFFFFFFFF:
            return False
        fn = getattr(self, "_mmr_vfx_unload_asset", None)
        if self._live and fn is not None:
            return bool(fn(aid))
        return self._assets.pop(aid, None) is not None

    def spawn_asset(
        self,
        asset_id: int,
        x: float,
        y: float,
        z: float = 0.0,
        yaw: float = 0.0,
        scale: float = 1.0,
    ) -> int:
        """Spawn a loaded `.mmrfx`/`.efk` composite asset in world space (@277)."""
        aid = int(asset_id)
        if aid <= 0 or aid > 0xFFFFFFFF or not _all_finite(x, y, z, yaw, scale) or scale <= 0.0:
            return 0
        fn = getattr(self, "_mmr_vfx_spawn_asset", None)
        if self._live and fn is not None:
            return int(fn(aid, float(x), float(y), float(z), float(yaw), float(scale)))
        if aid not in self._assets or len(self._asset_instances) >= MMR_VFX_MAX_ASSET_INSTANCES:
            return 0
        iid = self._alloc_id()
        self._asset_instances[iid] = aid
        return iid

    def trim_memory(self, pressure_level: int) -> int:
        """Trim VFX textures/cold assets under VA-Guard pressure L0..L3 (@278)."""
        if isinstance(pressure_level, bool):
            raise ValueError("pressure_level must be an integer 0..3")
        lvl = max(MMR_VFX_PRESSURE_L0, min(MMR_VFX_PRESSURE_L3, int(pressure_level)))
        self._pressure_level = lvl
        self._trim_calls += 1
        fn = getattr(self, "_mmr_vfx_trim_memory", None)
        if self._live and fn is not None:
            return int(fn(lvl))
        if lvl >= MMR_VFX_PRESSURE_L3:
            reclaimed = sum(sz for _tag, _k, sz in self._assets.values())
            self._asset_instances.clear()
            return reclaimed
        return 0

    def get_stats(self) -> Dict[str, Any]:
        """Return Wait-Free CR-06 VFX telemetry JSON snapshot (@279)."""
        fn = getattr(self, "_mmr_vfx_get_stats_json", None)
        if self._live and fn is not None:
            for cap in (2048, 8192):
                buf = ctypes.create_string_buffer(cap)
                n = int(fn(buf, cap))
                if 0 < n < cap:
                    try:
                        return json.loads(buf.value.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        break
                if n == 0:
                    break
        mmrfx_n = sum(1 for _t, k, _sz in self._assets.values() if k == "mmrfx")
        efk_n = sum(1 for _t, k, _sz in self._assets.values() if k == "efk")
        return {
            "render_only_isolated": True,
            "active_particles": sum(int(e.initial_burst) for e in self._emitters.values()) + sum(self._manual_particles.values()),
            "active_emitters": len(self._emitters),
            "active_ribbons": len(self._ribbons),
            "active_beams": len(self._beams),
            "active_rings": len(self._rings),
            "active_chain_lightnings": len(self._chain_lightnings),
            "loaded_textures": len(self._textures),
            "loaded_mmrfx_assets": mmrfx_n,
            "loaded_efk_assets": efk_n,
            "active_asset_instances": len(self._asset_instances),
            "terrain_enabled": bool(self._terrain_enabled),
            "auto_light_enabled": bool(self._auto_light_enabled),
            "distortion_enabled": bool(self._distortion_enabled),
            "cpu_step_us": 0.0,
            "render_draws": 0,
            "pressure_level": int(self._pressure_level),
            "trim_calls": int(self._trim_calls),
            "memory_cap_bytes": MMR_VFX_HARD_MEMORY_CAP_BYTES,
        }

    def clear_all(self) -> None:
        """Clear all active emitters, ribbons, beams and asset instances (@280)."""
        fn = getattr(self, "_mmr_vfx_clear_all", None)
        if self._live and fn is not None:
            fn()
        self._emitters.clear()
        self._emitter_transforms.clear()
        self._emitter_exts.clear()
        self._manual_particles.clear()
        self._ribbons.clear()
        self._beams.clear()
        self._beam_beziers.clear()
        self._rings.clear()
        self._chain_lightnings.clear()
        self._asset_instances.clear()

    def reset_match(self) -> None:
        self.clear_all()
        self._pressure_level = MMR_VFX_PRESSURE_L0


_DEFAULT_VFX: Optional[VfxSystemClient] = None


def get_vfx_client(offline: bool = False) -> VfxSystemClient:
    global _DEFAULT_VFX
    if _DEFAULT_VFX is None:
        _DEFAULT_VFX = VfxSystemClient(offline=offline)
    return _DEFAULT_VFX
