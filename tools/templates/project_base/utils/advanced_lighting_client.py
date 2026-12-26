"""M3-02 Advanced Lighting (INTZ Tiered DoF / Heat Haze / Shadow Map / Day-Night Fog) client.

Binds 32-bit mmr_engine.dll mmr_fx_adv_* C exports via ctypes.CDLL when available,
with deterministic offline fallback parity for 64-bit Studio testing.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
import platform
from typing import Any, Dict, Optional

try:
    from .modern_fx_client import (
        MMR_FX_MAX_DECAL_TEX_BYTES,
        MMR_FX_MAX_DISTORTION_QUADS,
        MMR_FX_MAX_LUT_BYTES,
        MmrFxDecalStyle,
        MmrFxV050RenderConfig,
        _finite,
        _validate_decal_style,
        _validate_v050_config,
        make_v050_render_config,
    )
except ImportError:
    try:
        from modern_fx_client import (  # type: ignore[no-redef]
            MMR_FX_MAX_DECAL_TEX_BYTES,
            MMR_FX_MAX_DISTORTION_QUADS,
            MMR_FX_MAX_LUT_BYTES,
            MmrFxDecalStyle,
            MmrFxV050RenderConfig,
            _finite,
            _validate_decal_style,
            _validate_v050_config,
            make_v050_render_config,
        )
    except ImportError:
        import importlib.util as _ilu
        from pathlib import Path as _Path

        _mfx_spec = _ilu.spec_from_file_location(
            "_mmr_sibling_modern_fx_client",
            _Path(__file__).resolve().with_name("modern_fx_client.py"),
        )
        assert _mfx_spec is not None and _mfx_spec.loader is not None
        _mfx_mod = _ilu.module_from_spec(_mfx_spec)
        _mfx_spec.loader.exec_module(_mfx_mod)
        MMR_FX_MAX_DECAL_TEX_BYTES = _mfx_mod.MMR_FX_MAX_DECAL_TEX_BYTES
        MMR_FX_MAX_DISTORTION_QUADS = _mfx_mod.MMR_FX_MAX_DISTORTION_QUADS
        MMR_FX_MAX_LUT_BYTES = _mfx_mod.MMR_FX_MAX_LUT_BYTES
        MmrFxDecalStyle = _mfx_mod.MmrFxDecalStyle
        MmrFxV050RenderConfig = _mfx_mod.MmrFxV050RenderConfig
        _finite = _mfx_mod._finite
        _validate_decal_style = _mfx_mod._validate_decal_style
        _validate_v050_config = _mfx_mod._validate_v050_config
        make_v050_render_config = _mfx_mod.make_v050_render_config

assert ctypes.sizeof(MmrFxV050RenderConfig) == 68
assert ctypes.sizeof(MmrFxDecalStyle) == 32

DEPTH_NONE = 0
DEPTH_INTZ = 1
DEPTH_MRT_R16F = 2
DEPTH_APPROX = 3

MAX_HEAT_EMITTERS = 64
MMR_FX_MAX_POINT_LIGHTS = 64


class FxPointLight(ctypes.Structure):
    """Frozen 40-byte Mode-2 / Plan B dynamic point light descriptor (mmr_fx_point_light_t)."""

    _fields_ = [
        ("id", ctypes.c_uint32),
        ("x", ctypes.c_float),
        ("y", ctypes.c_float),
        ("z", ctypes.c_float),
        ("radius", ctypes.c_float),
        ("r", ctypes.c_float),
        ("g", ctypes.c_float),
        ("b", ctypes.c_float),
        ("intensity", ctypes.c_float),
        ("flags", ctypes.c_uint32),
    ]


class AdvConfig(ctypes.Structure):
    _fields_ = [
        ("dof_enabled", ctypes.c_int),
        ("dof_focus_dist", ctypes.c_float),
        ("dof_focus_range", ctypes.c_float),
        ("dof_max_blur", ctypes.c_float),
        ("heat_haze_enabled", ctypes.c_int),
        ("heat_haze_strength", ctypes.c_float),
        ("shadow_enabled", ctypes.c_int),
        ("shadow_resolution", ctypes.c_uint32),
        ("shadow_bias", ctypes.c_float),
        ("shadow_strength", ctypes.c_float),
        ("day_night_enabled", ctypes.c_int),
        ("time_of_day", ctypes.c_float),
        ("fog_density", ctypes.c_float),
    ]


class HeatEmitter(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_uint32),
        ("x", ctypes.c_float),
        ("y", ctypes.c_float),
        ("radius", ctypes.c_float),
        ("strength", ctypes.c_float),
        ("freq", ctypes.c_float),
        ("lifetime", ctypes.c_float),
    ]


class DayNightState(ctypes.Structure):
    _fields_ = [
        ("time_of_day", ctypes.c_float),
        ("sun_dir", ctypes.c_float * 3),
        ("sun_color", ctypes.c_float * 3),
        ("ambient_color", ctypes.c_float * 3),
        ("fog_color", ctypes.c_float * 3),
        ("fog_start", ctypes.c_float),
        ("fog_end", ctypes.c_float),
    ]


class AdvStats(ctypes.Structure):
    _fields_ = [
        ("intz_supported", ctypes.c_uint32),
        ("r16f_supported", ctypes.c_uint32),
        ("active_depth_tier", ctypes.c_uint32),
        ("heat_emitters", ctypes.c_uint32),
        ("shadow_active", ctypes.c_uint32),
        ("compiled_shaders", ctypes.c_uint32),
        ("reset_count", ctypes.c_uint32),
        ("pass_count", ctypes.c_uint32),
    ]


def _validate_config(cfg: AdvConfig) -> bool:
    vals = (
        cfg.dof_focus_dist,
        cfg.dof_focus_range,
        cfg.dof_max_blur,
        cfg.heat_haze_strength,
        cfg.shadow_bias,
        cfg.shadow_strength,
        cfg.time_of_day,
        cfg.fog_density,
    )
    if not all(math.isfinite(float(v)) for v in vals):
        return False
    if cfg.dof_focus_dist < 0.0 or cfg.dof_focus_range < 0.01 or not (0.0 <= cfg.dof_max_blur <= 8.0):
        return False
    if not (0.0 <= cfg.heat_haze_strength <= 4.0):
        return False
    if int(cfg.shadow_resolution) not in (512, 1024):
        return False
    if not (0.0 <= cfg.shadow_bias <= 0.5) or not (0.0 <= cfg.shadow_strength <= 1.0):
        return False
    if not (0.0 <= cfg.time_of_day < 24.0) or not (0.0 <= cfg.fog_density <= 1.0):
        return False
    return True


def _validate_emitter(em: HeatEmitter) -> bool:
    if int(em.id) == 0:
        return False
    vals = (em.x, em.y, em.radius, em.strength, em.freq, em.lifetime)
    if not all(math.isfinite(float(v)) for v in vals):
        return False
    if em.radius <= 0.0 or not (0.0 <= em.strength <= 4.0) or em.freq < 0.0 or em.lifetime < 0.0:
        return False
    return True


def _validate_point_light(pl: FxPointLight) -> bool:
    if int(pl.id) == 0:
        return False
    vals = (pl.x, pl.y, pl.z, pl.radius, pl.r, pl.g, pl.b, pl.intensity)
    if not all(math.isfinite(float(v)) for v in vals):
        return False
    if pl.radius <= 0.0 or not (0.0 <= pl.intensity <= 4.0):
        return False
    if any(not (0.0 <= c <= 4.0) for c in (pl.r, pl.g, pl.b)):
        return False
    return True


def eval_day_night(time_of_day: float) -> DayNightState:
    if isinstance(time_of_day, bool) or not math.isfinite(float(time_of_day)):
        raise ValueError("time_of_day must be finite")
    t = float(ctypes.c_float(float(time_of_day) % 24.0).value)
    if t >= 24.0 or t < 0.0:
        t = 0.0
    keys = (
        (0.04, 0.06, 0.12),
        (0.75, 0.48, 0.30),
        (0.95, 0.95, 1.00),
        (0.85, 0.38, 0.18),
        (0.04, 0.06, 0.12),
    )
    seg = min(3, max(0, int(t // 6.0)))
    u = (t - seg * 6.0) / 6.0
    out = DayNightState()
    out.time_of_day = t
    for i in range(3):
        out.fog_color[i] = keys[seg][i] + (keys[seg + 1][i] - keys[seg][i]) * u
    angle = (t - 6.0) * math.pi / 12.0
    sx, sy, sz = math.cos(angle), 0.35, math.sin(angle)
    norm = math.sqrt(sx * sx + sy * sy + sz * sz) or 1.0
    out.sun_dir[0] = sx / norm
    out.sun_dir[1] = sy / norm
    out.sun_dir[2] = sz / norm
    daylight = max(0.0, math.sin(angle))
    for i in range(3):
        out.sun_color[i] = keys[2][i] * daylight
        out.ambient_color[i] = 0.08 + 0.25 * daylight
    out.fog_start = 10.0 + 20.0 * daylight
    out.fog_end = 100.0 + 200.0 * daylight
    return out


class AdvancedLightingClient:
    """Dual-mode (32-bit native mmr_engine.dll + 64-bit offline parity) Advanced Lighting client."""

    def __init__(self, dll_path: Optional[str] = None, offline: bool = False) -> None:
        self._dll: Optional[ctypes.CDLL] = None
        self._funcs: Dict[str, Any] = {}
        self._opt_funcs: Dict[str, Any] = {}
        self.emitters: Dict[int, HeatEmitter] = {}
        self.point_lights: Dict[int, FxPointLight] = {}
        self.config = AdvConfig(1, 10.0, 5.0, 1.0, 1, 0.35, 0, 512, 0.002, 0.75, 1, 12.0, 0.02)
        self.v050_config = make_v050_render_config()
        self.decal_styles: Dict[int, MmrFxDecalStyle] = {}
        self._luts: Dict[int, tuple[str, int]] = {}
        self._decal_textures: Dict[int, tuple[str, int]] = {}
        self._distortion_quads: list[tuple[float, float, float, float, float, float, float, int]] = []
        self._active_unit_context: tuple[int, int, int] = (0, 0, 0)
        self._next_v050_id: int = 1
        self._depth_capture_enabled: bool = False
        self._force_tier = DEPTH_NONE
        self._active_tier = DEPTH_APPROX
        self._pass_count = 0

        if not offline and platform.architecture()[0] == "32bit":
            if dll_path is None:
                try:
                    from core.m22_native_dll import load_first_native_dll
                    self._dll, _ = load_first_native_dll(("mmr_engine.dll",), calling_convention="cdecl", required_exports=("mmr_fx_adv_init",))
                except Exception:
                    self._dll = None
            if self._dll is None:
                candidate = dll_path or os.environ.get("MMR_ENGINE_DLL") or "mmr_engine.dll"
                try:
                    self._dll = ctypes.CDLL(candidate)
                except OSError:
                    self._dll = None
        if self._dll is not None:
            self._bind()

    @property
    def is_native(self) -> bool:
        return bool(self._funcs)

    def _bind(self) -> None:
        specs = (
            ("mmr_fx_adv_init", ctypes.c_int, []),
            ("mmr_fx_adv_shutdown", None, []),
            ("mmr_fx_adv_reset_match", None, []),
            ("mmr_fx_adv_set_config", ctypes.c_int, [ctypes.POINTER(AdvConfig)]),
            ("mmr_fx_adv_get_config", ctypes.c_int, [ctypes.POINTER(AdvConfig)]),
            ("mmr_fx_adv_probe_depth_tier", ctypes.c_int, [ctypes.c_void_p, ctypes.c_int]),
            ("mmr_fx_adv_set_force_depth_tier", None, [ctypes.c_int]),
            ("mmr_fx_adv_add_heat_emitter", ctypes.c_int, [ctypes.POINTER(HeatEmitter)]),
            ("mmr_fx_adv_remove_heat_emitter", ctypes.c_int, [ctypes.c_uint32]),
            ("mmr_fx_adv_eval_day_night", ctypes.c_int, [ctypes.c_float, ctypes.POINTER(DayNightState)]),
            ("mmr_fx_adv_get_stats", None, [ctypes.POINTER(AdvStats)]),
            ("mmr_fx_adv_get_stats_json", ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
        )
        bound: Dict[str, Any] = {}
        self._opt_funcs = {}
        for name, restype, argtypes in specs:
            try:
                fn = getattr(self._dll, name)
            except AttributeError:
                self._dll = None
                self._funcs = {}
                self._opt_funcs = {}
                return
            fn.restype = restype
            fn.argtypes = argtypes
            bound[name] = fn
        self._funcs = bound
        # Optional Wave 2 / Plan B & v0.5.0 exports
        opt_specs = (
            ("mmr_fx_adv_set_point_light", ctypes.c_int, [ctypes.POINTER(FxPointLight)]),
            ("mmr_fx_adv_remove_point_light", ctypes.c_int, [ctypes.c_uint32]),
            ("mmr_fx_set_v050_config", ctypes.c_int, [ctypes.POINTER(MmrFxV050RenderConfig)]),
            ("mmr_fx_get_v050_config", ctypes.c_int, [ctypes.POINTER(MmrFxV050RenderConfig)]),
            ("mmr_fx_load_lut_strip_memory", ctypes.c_int, [ctypes.c_void_p, ctypes.c_size_t]),
            ("mmr_fx_set_decal_style", ctypes.c_int, [ctypes.POINTER(MmrFxDecalStyle)]),
            ("mmr_fx_register_decal_texture_memory", ctypes.c_uint32, [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32]),
            ("mmr_fx_submit_distortion_quad", ctypes.c_int, [ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_uint32]),
            ("mmr_fx_set_active_unit_context", None, [ctypes.c_uint32]),
            ("mmr_fx_get_v050_stats_json", ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
            ("mmr_d3d9_hub_set_depth_capture_enabled", ctypes.c_int, [ctypes.c_int]),
            (
                "mmr_d3d9_hub_get_depth_capture_stats",
                ctypes.c_int,
                [ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)],
            ),
        )
        for name, restype, argtypes in opt_specs:
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                self._opt_funcs[name] = fn
            except AttributeError:
                pass

    def init(self) -> bool:
        if self.is_native:
            return bool(self._funcs["mmr_fx_adv_init"]())
        return True

    def shutdown(self) -> None:
        if self.is_native:
            self._funcs["mmr_fx_adv_shutdown"]()
        self.emitters.clear()
        self.point_lights.clear()
        self.decal_styles.clear()
        self._luts.clear()
        self._decal_textures.clear()
        self._distortion_quads.clear()
        self._active_unit_context = (0, 0, 0)
        self._depth_capture_enabled = False
        self._force_tier = DEPTH_NONE
        self._active_tier = DEPTH_APPROX
        self.v050_config = make_v050_render_config()
        self._next_v050_id = 1
        self._pass_count = 0

    def reset_match(self) -> None:
        if self.is_native:
            self._funcs["mmr_fx_adv_reset_match"]()
        self.emitters.clear()
        self.point_lights.clear()
        self.decal_styles.clear()
        self._luts.clear()
        self._decal_textures.clear()
        self._distortion_quads.clear()
        self._active_unit_context = (0, 0, 0)
        self._depth_capture_enabled = False
        self._force_tier = DEPTH_NONE
        self._active_tier = DEPTH_APPROX
        self.v050_config = make_v050_render_config()
        self._next_v050_id = 1
        self._pass_count = 0

    def set_config(self, cfg: AdvConfig) -> bool:
        if not _validate_config(cfg):
            return False
        copied = AdvConfig.from_buffer_copy(cfg)
        if self.is_native:
            ok = bool(self._funcs["mmr_fx_adv_set_config"](ctypes.byref(copied)))
            if ok:
                self.config = copied
            return ok
        self.config = copied
        return True

    def get_config(self) -> AdvConfig:
        if self.is_native:
            out = AdvConfig()
            if self._funcs["mmr_fx_adv_get_config"](ctypes.byref(out)):
                return out
        return AdvConfig.from_buffer_copy(self.config)

    def probe_depth_tier(self, device_ptr: int = 0, msaa_active: bool = False) -> int:
        if isinstance(device_ptr, bool) or not isinstance(device_ptr, int) or device_ptr < 0:
            return 0
        if self.is_native:
            if device_ptr == 0:
                return 0
            try:
                return int(self._funcs["mmr_fx_adv_probe_depth_tier"](ctypes.c_void_p(device_ptr), int(bool(msaa_active))))
            except (TypeError, OverflowError, ValueError):
                return 0
        self._active_tier = DEPTH_APPROX
        return self._active_tier

    def set_force_depth_tier(self, tier: int) -> None:
        if isinstance(tier, bool) or not isinstance(tier, int) or not 0 <= tier <= 3:
            return
        t = int(tier)
        if self.is_native:
            self._funcs["mmr_fx_adv_set_force_depth_tier"](t)
            self._force_tier = t
            return
        self._force_tier = t
        if self._force_tier == DEPTH_APPROX:
            self._active_tier = DEPTH_APPROX

    def add_heat_emitter(self, emitter: HeatEmitter) -> bool:
        if not _validate_emitter(emitter):
            return False
        copied = HeatEmitter.from_buffer_copy(emitter)
        if self.is_native:
            ok = bool(self._funcs["mmr_fx_adv_add_heat_emitter"](ctypes.byref(copied)))
            if ok:
                self.emitters[int(copied.id)] = copied
            return ok
        eid = int(copied.id)
        if eid not in self.emitters and len(self.emitters) >= MAX_HEAT_EMITTERS:
            return False
        self.emitters[eid] = copied
        return True

    def remove_heat_emitter(self, emitter_id: int) -> bool:
        if isinstance(emitter_id, bool):
            return False
        eid = int(emitter_id)
        if eid <= 0 or eid > 0xFFFFFFFF:
            return False
        if self.is_native:
            ok = bool(self._funcs["mmr_fx_adv_remove_heat_emitter"](ctypes.c_uint32(eid)))
            if ok:
                self.emitters.pop(eid, None)
            return ok
        return self.emitters.pop(eid, None) is not None

    def set_point_light(self, light: FxPointLight) -> bool:
        """Upsert a Wave 2 / Plan B dynamic world/screen point light (@237)."""
        if not _validate_point_light(light):
            return False
        copied = FxPointLight.from_buffer_copy(light)
        lid = int(copied.id)
        fn = self._opt_funcs.get("mmr_fx_adv_set_point_light")
        if self.is_native and fn is not None:
            ok = bool(fn(ctypes.byref(copied)))
            if ok:
                self.point_lights[lid] = copied
            return ok
        if lid not in self.point_lights and len(self.point_lights) >= MMR_FX_MAX_POINT_LIGHTS:
            return False
        self.point_lights[lid] = copied
        return True

    def remove_point_light(self, light_id: int) -> bool:
        """Remove point light by id; light_id == 0 clears ALL active point lights (@238)."""
        if isinstance(light_id, bool):
            return False
        lid = int(light_id)
        if lid < 0 or lid > 0xFFFFFFFF:
            return False
        fn = self._opt_funcs.get("mmr_fx_adv_remove_point_light")
        if self.is_native and fn is not None:
            ok = bool(fn(ctypes.c_uint32(lid)))
            if ok:
                if lid == 0:
                    self.point_lights.clear()
                else:
                    self.point_lights.pop(lid, None)
            return ok
        if lid == 0:
            self.point_lights.clear()
            return True
        return self.point_lights.pop(lid, None) is not None

    def eval_day_night(self, time_of_day: float) -> DayNightState:
        if isinstance(time_of_day, bool) or not math.isfinite(float(time_of_day)):
            raise ValueError("time_of_day must be finite")
        if self.is_native:
            out = DayNightState()
            if not self._funcs["mmr_fx_adv_eval_day_night"](ctypes.c_float(float(time_of_day)), ctypes.byref(out)):
                raise ValueError("mmr_fx_adv_eval_day_night failed")
            return out
        return eval_day_night(float(time_of_day))

    def get_stats(self) -> Dict[str, int]:
        if self.is_native:
            buf = ctypes.create_string_buffer(512)
            n = int(self._funcs["mmr_fx_adv_get_stats_json"](buf, len(buf)))
            if 0 < n < len(buf):
                try:
                    return json.loads(buf.value.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    pass
            st = AdvStats()
            self._funcs["mmr_fx_adv_get_stats"](ctypes.byref(st))
            return {
                "intz_supported": int(st.intz_supported),
                "r16f_supported": int(st.r16f_supported),
                "active_depth_tier": int(st.active_depth_tier),
                "heat_emitters": int(st.heat_emitters),
                "shadow_active": int(st.shadow_active),
                "compiled_shaders": int(st.compiled_shaders),
                "reset_count": int(st.reset_count),
                "pass_count": int(st.pass_count),
            }
        return {
            "intz_supported": 0,
            "r16f_supported": 0,
            "active_depth_tier": int(self._active_tier),
            "heat_emitters": len(self.emitters),
            "shadow_active": 1 if self.config.shadow_enabled else 0,
            "compiled_shaders": 0,
            "reset_count": 0,
            "pass_count": int(self._pass_count),
        }

    def stats(self) -> Dict[str, int]:
        return self.get_stats()

    def set_v050_config(self, cfg: MmrFxV050RenderConfig) -> bool:
        """Apply v0.5.0 render configuration (CAS/SSAO/Bloom/LUT/HeightFog/Distortion)."""
        if not _validate_v050_config(cfg):
            return False
        copied = MmrFxV050RenderConfig.from_buffer_copy(cfg)
        if copied.struct_size == 0:
            copied.struct_size = ctypes.sizeof(MmrFxV050RenderConfig)
        fn = self._opt_funcs.get("mmr_fx_set_v050_config")
        if self.is_native and fn is not None:
            ok = bool(fn(ctypes.byref(copied)))
            if ok:
                self.v050_config = copied
            return ok
        self.v050_config = copied
        return True

    def get_v050_config(self) -> MmrFxV050RenderConfig:
        """Retrieve current v0.5.0 render configuration."""
        fn = self._opt_funcs.get("mmr_fx_get_v050_config")
        if self.is_native and fn is not None:
            out = make_v050_render_config()
            if fn(ctypes.byref(out)):
                return out
        return MmrFxV050RenderConfig.from_buffer_copy(self.v050_config)

    def load_lut_strip_memory(self, tag: str, data: bytes) -> int:
        """Load a 1D/3D LUT strip texture from memory for color grading (v0.5.0)."""
        raw = bytes(data)
        if not raw or len(raw) > MMR_FX_MAX_LUT_BYTES:
            return 0
        fn = self._opt_funcs.get("mmr_fx_load_lut_strip_memory")
        if self.is_native and fn is not None:
            if len(raw) != 16384:
                return 0
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            lid = int(fn(buf, len(raw)))
            if lid > 0:
                self._luts[lid] = (str(tag or "lut")[:63], len(raw))
            return lid
        lid = self._next_v050_id
        self._next_v050_id += 1
        self._luts[lid] = (str(tag or "lut")[:63], len(raw))
        return lid

    def set_decal_style(self, style: MmrFxDecalStyle) -> bool:
        """Register or update a v0.5.0 decal style descriptor."""
        if not _validate_decal_style(style):
            return False
        copied = MmrFxDecalStyle.from_buffer_copy(style)
        fn = self._opt_funcs.get("mmr_fx_set_decal_style")
        if self.is_native and fn is not None:
            ok = bool(fn(ctypes.byref(copied)))
            if ok:
                self.decal_styles[int(copied.id)] = copied
            return ok
        self.decal_styles[int(copied.id)] = copied
        return True

    def register_decal_texture_memory(self, tag: str, data: bytes) -> int:
        """Register a decal texture from memory for v0.5.0 styled decals."""
        raw = bytes(data)
        if not raw or len(raw) > MMR_FX_MAX_DECAL_TEX_BYTES:
            return 0
        fn = self._opt_funcs.get("mmr_fx_register_decal_texture_memory")
        if self.is_native and fn is not None:
            tag_b = str(tag or "decal_tex").encode("utf-8", errors="ignore")[:63]
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            tid = int(fn(tag_b, ctypes.cast(buf, ctypes.c_void_p), len(raw)))
            if tid > 0:
                self._decal_textures[tid] = (tag_b.decode("utf-8", errors="ignore"), len(raw))
            return tid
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
        """Submit a screen-space distortion quad (v0.5.0)."""
        if duration is not None:
            dir_x = duration
        if isinstance(flags, bool):
            return False
        vals = (_finite(x), _finite(y), _finite(z), _finite(radius), _finite(strength), _finite(dir_x), _finite(dir_y))
        if any(v is None for v in vals):
            return False
        fx, fy, fz, fr, fst, fdx, fdy = (float(v) for v in vals)  # type: ignore[arg-type]
        if fr <= 0.0 or not (0.0 <= fst <= 8.0):
            return False
        fn = self._opt_funcs.get("mmr_fx_submit_distortion_quad")
        if self.is_native and fn is not None:
            if isinstance(flags, bool) or not isinstance(flags, int) or not 0 <= flags <= 0xFFFFFFFF:
                return False
            return bool(fn(fx, fy, fz, fr, fst, fdx, fdy, flags))
        if len(self._distortion_quads) >= MMR_FX_MAX_DISTORTION_QUADS:
            return False
        self._distortion_quads.append((fx, fy, fz, fr, fst, fdx, fdy, int(flags) & 0xFFFFFFFF))
        return True

    def set_active_unit_context(self, unit_id: int, team_id: int = 0, flags: int = 0) -> bool:
        """Bind active unit context for unit shader FX (v0.5.0)."""
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (unit_id, team_id, flags)):
            return False
        if unit_id < 0 or unit_id > 0xFFFFFFFF or team_id < 0 or team_id > 0xFFFFFFFF or flags < 0 or flags > 0xFFFFFFFF:
            return False
        fn = self._opt_funcs.get("mmr_fx_set_active_unit_context")
        if self.is_native and fn is not None:
            fn(unit_id)
            self._active_unit_context = (unit_id, team_id, flags)
            return True
        self._active_unit_context = (unit_id, team_id, flags)
        return True

    def set_depth_capture_enabled(self, enabled: bool) -> bool:
        """Enable or disable D3D9 depth capture for v0.5.0 lighting/SSAO/soft-particles."""
        if not isinstance(enabled, bool):
            return False
        fn = self._opt_funcs.get("mmr_d3d9_hub_set_depth_capture_enabled")
        if self.is_native and fn is not None:
            ok = bool(fn(1 if enabled else 0))
            if ok:
                self._depth_capture_enabled = enabled
            return ok
        self._depth_capture_enabled = enabled
        return True

    def get_depth_capture_stats(self) -> Dict[str, Any]:
        fn = self._opt_funcs.get("mmr_d3d9_hub_get_depth_capture_stats")
        if self.is_native and fn is not None:
            active = ctypes.c_uint32(0)
            d3dfmt = ctypes.c_uint32(0)
            width = ctypes.c_uint32(0)
            height = ctypes.c_uint32(0)
            if int(fn(ctypes.byref(active), ctypes.byref(d3dfmt), ctypes.byref(width), ctypes.byref(height))):
                return {"active": int(active.value), "d3dfmt": int(d3dfmt.value), "width": int(width.value), "height": int(height.value)}
        return {
            "enabled": 1 if self._depth_capture_enabled else 0,
            "captured_frames": 0,
            "depth_format": {
                DEPTH_NONE: "NONE",
                DEPTH_INTZ: "INTZ",
                DEPTH_MRT_R16F: "R16F",
                DEPTH_APPROX: "APPROX",
            }.get(int(self._active_tier), "APPROX"),
            "active_depth_tier": int(self._active_tier),
            "resolve_us": 0.0,
        }

    def get_v050_stats(self) -> Dict[str, Any]:
        fn = self._opt_funcs.get("mmr_fx_get_v050_stats_json")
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
            "depth_capture_enabled": 1 if self._depth_capture_enabled else 0,
            "loaded_luts": len(self._luts),
            "decal_styles": len(self.decal_styles),
            "decal_textures": len(self._decal_textures),
            "distortion_quads": len(self._distortion_quads),
            "active_unit_id": self._active_unit_context[0],
            "cas_sharpness": float(self.v050_config.cas_sharpness),
            "ssao_strength": float(self.v050_config.ssao_strength),
            "bloom_radius": float(self.v050_config.bloom_radius),
            "lut_preset": int(self.v050_config.lut_preset),
            "lut_strength": float(self.v050_config.lut_strength),
            "water_enhance_enable": int(self.v050_config.water_enhance_enable),
            "terrain_2stage_enable": int(self.v050_config.terrain_2stage_enable),
            "height_fog_enable": int(self.v050_config.height_fog_enable),
            "height_fog_density": float(self.v050_config.height_fog_density),
            "distortion_enable": int(self.v050_config.distortion_enable),
        }

    def get_v050_stats_json(self) -> Dict[str, Any]:
        return self.get_v050_stats()

_DEFAULT_CLIENT: Optional[AdvancedLightingClient] = None


def get_client(offline: bool = False) -> AdvancedLightingClient:
    """Return the process-wide advanced-lighting client used by Studio Bridge."""
    global _DEFAULT_CLIENT
    if _DEFAULT_CLIENT is None:
        _DEFAULT_CLIENT = AdvancedLightingClient(offline=offline)
    return _DEFAULT_CLIENT


def set_day_night(enabled: bool, time_of_day: float, fog_density: float, *, offline: bool = False) -> bool:
    """Apply day/night state through the same config path in both runtimes."""
    if not isinstance(enabled, bool):
        return False
    try:
        tod = float(time_of_day)
        fog = float(fog_density)
    except (TypeError, ValueError, OverflowError):
        return False
    if not math.isfinite(tod) or not math.isfinite(fog):
        return False
    client = get_client(offline=offline)
    cfg = AdvConfig.from_buffer_copy(client.config)
    cfg.day_night_enabled = 1 if enabled else 0
    cfg.time_of_day = max(0.0, min(23.999, tod))
    cfg.fog_density = max(0.0, min(1.0, fog))
    return bool(client.set_config(cfg))

