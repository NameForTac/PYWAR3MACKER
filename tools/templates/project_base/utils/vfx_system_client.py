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
        doc = json.loads(text.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(doc, dict):
        return None
    layers = doc.get("layers")
    if not isinstance(layers, list) or not layers:
        return None
    for layer in layers:
        if not isinstance(layer, dict):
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

    def push_ribbon_point(self, ribbon_id: int, x: float, y: float, z: float, width_override: float = 0.0) -> bool:
        return self.push_ribbon_sample(ribbon_id, x, y, z, x, y, z, width_override)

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
        return self.push_ribbon_sample(ribbon_id, base_x, base_y, base_z, tip_x, tip_y, tip_z, 0.0)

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
        tag_b = str(tag or "vfx_asset").encode("utf-8", errors="ignore")[:63]
        fn = getattr(self, "_mmr_vfx_load_asset_memory", None)
        if self._live and fn is not None:
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            return int(fn(tag_b, ctypes.cast(buf, ctypes.c_void_p), len(raw)))
        kind = _validate_asset_bytes(raw)
        if kind is None or len(self._assets) >= MMR_VFX_MAX_ASSETS:
            return 0
        aid = self._alloc_id()
        self._assets[aid] = (tag_b.decode("utf-8", errors="ignore"), kind, len(raw))
        return aid

    def load_asset_file(self, path: str | Path, tag: Optional[str] = None) -> int:
        """Read and register a `.mmrfx` or `.efk`/`.efkefc` asset from disk."""
        p = Path(path)
        if not p.is_file():
            return 0
        raw = p.read_bytes()
        return self.load_asset_memory(tag or p.stem, raw)

    def load_builtin_sample(self, filename: str) -> int:
        """Load one of the built-in template `.mmrfx` showcase assets from `assets/vfx/`."""
        return self.load_asset_file(resolve_vfx_asset_path(filename), tag=Path(filename).stem)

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
            "active_particles": sum(int(e.initial_burst) for e in self._emitters.values()),
            "active_emitters": len(self._emitters),
            "active_ribbons": len(self._ribbons),
            "active_beams": len(self._beams),
            "loaded_mmrfx_assets": mmrfx_n,
            "loaded_efk_assets": efk_n,
            "active_asset_instances": len(self._asset_instances),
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
        self._ribbons.clear()
        self._beams.clear()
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
