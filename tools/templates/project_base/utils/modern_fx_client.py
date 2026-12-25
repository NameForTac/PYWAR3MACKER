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
}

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


def _finite(val: Any, default: float = 0.0) -> Optional[float]:
    if isinstance(val, bool):
        return None
    try:
        f = float(default if val is None else val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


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

    def set_render_param(self, key: str, value: float) -> float:
        if key not in PARAM_RANGES or isinstance(value, bool):
            raise ValueError(f"invalid parameter: {key!r}")
        fval = float(value)
        if not math.isfinite(fval):
            raise ValueError(f"non-finite value for {key!r}")
        lo, hi = PARAM_RANGES[key]
        clamped = max(lo, min(hi, fval))
        self.params[key] = clamped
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

    def reset_match(self) -> None:
        self.decals.clear()
        self.texts.clear()
        self.bars.clear()
        self.shaders.clear()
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
        d = DecalDesc(
            int(k.get("id", 0)),
            int(k.get("shape", 0)),
            float(k.get("x", 0.0)),
            float(k.get("y", 0.0)),
            float(k.get("radius", 0.0)),
            float(k.get("inner_radius", 0.0)),
            float(k.get("angle", 0.0)),
            float(k.get("arc", 0.0)),
            float(k.get("width", 0.0)),
            float(k.get("length", 0.0)),
            float(k.get("progress", 1.0)),
            float(k.get("z_bias", 0.0)),
            float(k.get("duration", 0.0)),
            int(k.get("inner_color", 0xFFFFFFFF)),
            int(k.get("outer_color", 0xFFFFFFFF)),
        )
        return bool(fn(ctypes.byref(d)))

    def remove_decal(self, decal_id: int) -> bool:
        fn = getattr(self, "_mmr_fx_remove_decal", None)
        if fn is None:
            return super().remove_decal(decal_id)
        return bool(fn(int(decal_id)))

    def add_floating_text(self, **k: Any) -> bool:
        fn = getattr(self, "_mmr_fx_add_text", None)
        if fn is None:
            return super().add_floating_text(**k)
        t = TextDesc(
            int(k.get("id", 0)),
            float(k.get("x", 0.0)),
            float(k.get("y", 0.0)),
            float(k.get("z", 0.0)),
            float(k.get("value", 0.0)),
            int(k.get("style", 0)),
            int(k.get("color", 0xFFFFFFFF)),
            float(k.get("lifetime", 1.2)),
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
        return bool(fn(int(unit)))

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
        ints = [float(v) for v in (intensities or [0.0] * 6)][:6]
        durs = [float(v) for v in (durations or [0.0] * 6)][:6]
        while len(ints) < 6:
            ints.append(0.0)
        while len(durs) < 6:
            durs.append(0.0)
        st = ShaderState(int(unit), int(effects) & 0x3F, (ctypes.c_float * 6)(*ints), (ctypes.c_float * 6)(*durs))
        return bool(fn(ctypes.byref(st)))

    def set_unit_shader_effect(self, unit: int, effect: int, intensity: float, duration: float = 0.0) -> bool:
        fn = getattr(self, "_mmr_fx_set_shader_effect", None)
        if fn is None:
            return super().set_unit_shader_effect(unit, effect, intensity, duration)
        return bool(fn(int(unit), int(effect), float(intensity), float(duration)))

    def remove_unit_shader(self, unit: int) -> bool:
        fn = getattr(self, "_mmr_fx_remove_shader", None)
        if fn is None:
            return super().remove_unit_shader(unit)
        return bool(fn(int(unit)))

    def set_render_param(self, key: str, value: float) -> float:
        prev = self.params.get(key)
        clamped = super().set_render_param(key, value)
        fn = getattr(self, "_mmr_fx_set_param", None)
        if fn is not None:
            if not fn(key.encode("ascii"), ctypes.c_float(clamped)):
                if prev is not None:
                    self.params[key] = prev
                raise RuntimeError(f"native mmr_fx_set_param failed for {key!r}")
        return clamped

    def get_render_param(self, key: str) -> float:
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
