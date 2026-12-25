"""Deterministic 2D spatial grid & zero-Handle projectile client (32-bit mmr_engine.dll + 64-bit fallback)."""
from __future__ import annotations

import ctypes
import json
import math
import os
import platform
import struct
import time
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple, Union

MAX_UNITS = 4096
MAX_PROJECTILES = 2048
MAX_HIT_EVENTS = 8192
GRID_MAX_DIM = 128

# ---- v2 deterministic SoA / Q16.16 / SSE2 batch ABI constants (mmr_spatial_engine.h) ----
V2_API_VERSION = 2
V2_MAX_UNITS = 16384
V2_MAX_PROJECTILES = 16384
V2_MAX_QUERIES = 4096
Q16_SHIFT = 16
Q16_ONE = 65536

UNIT_FLAG_INACTIVE = 0x00000001
UNIT_FLAG_NO_SEPARATION = 0x00000002

KIN_FLAG_SEPARATION = 0x00000001
KIN_FLAG_CLAMP_BOUNDS = 0x00000002
KIN_FLAG_UPDATE_YAW = 0x00000004
KIN_FLAG_BOUNDED_CROWD = 0x00000008

PROJ_FLAG_ACTIVE = 0x00000001
PROJ_FLAG_HOMING = 0x00000002
PROJ_FLAG_EXPIRED = 0x00000004

_RADIUS_HIT_STRUCT = struct.Struct("<IIQ")
_PROJ_HIT_Q16_STRUCT = struct.Struct("<IIiiiI")
_RENDER_INST_STRUCT = struct.Struct("<ffffffII")

_U32_MAX = 0xFFFFFFFF
_I32_MIN = -0x80000000
_I32_MAX = 0x7FFFFFFF
_U64_MAX = 0xFFFFFFFFFFFFFFFF
_FNV1A_OFFSET = 1469598103934665603
_FNV1A_PRIME = 1099511628211
_TWO_PI = 2.0 * math.pi
_PYCAPSULE_NAME = b"mmr_spatial_api_v1"


class SpatialConfig(ctypes.Structure):
    _fields_ = [
        ("min_x", ctypes.c_float),
        ("max_x", ctypes.c_float),
        ("min_y", ctypes.c_float),
        ("max_y", ctypes.c_float),
        ("cell_size", ctypes.c_float),
        ("max_units", ctypes.c_uint32),
        ("max_projectiles", ctypes.c_uint32),
    ]


class Unit(ctypes.Structure):
    _fields_ = [
        ("handle_id", ctypes.c_uint32),
        ("x", ctypes.c_float),
        ("y", ctypes.c_float),
        ("z", ctypes.c_float),
        ("radius", ctypes.c_float),
        ("team_mask", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("active", ctypes.c_uint32),
    ]


class Projectile(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_uint32),
        ("owner_handle", ctypes.c_uint32),
        ("target_handle", ctypes.c_uint32),
        ("x", ctypes.c_float),
        ("y", ctypes.c_float),
        ("z", ctypes.c_float),
        ("vx", ctypes.c_float),
        ("vy", ctypes.c_float),
        ("vz", ctypes.c_float),
        ("radius", ctypes.c_float),
        ("speed", ctypes.c_float),
        ("gravity", ctypes.c_float),
        ("lifetime", ctypes.c_float),
        ("age", ctypes.c_float),
        ("team_mask", ctypes.c_uint32),
        ("pierce_left", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("active", ctypes.c_uint32),
    ]


class HitEvent(ctypes.Structure):
    _fields_ = [
        ("projectile_id", ctypes.c_uint32),
        ("unit_handle", ctypes.c_uint32),
        ("hit_x", ctypes.c_float),
        ("hit_y", ctypes.c_float),
        ("hit_z", ctypes.c_float),
        ("tick", ctypes.c_uint32),
    ]


class SpatialStats(ctypes.Structure):
    _fields_ = [
        ("active_units", ctypes.c_uint32),
        ("active_projectiles", ctypes.c_uint32),
        ("total_hits", ctypes.c_uint32),
        ("tick", ctypes.c_uint32),
        ("grid_cols", ctypes.c_uint32),
        ("grid_rows", ctypes.c_uint32),
        ("grid_rebuilds", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("sync_checksum", ctypes.c_uint64),
    ]


# ---- v2 deterministic Q16.16 batch POD structs (exact match to mmr_spatial_engine.h) ----

class UnitKinematics(ctypes.Structure):
    """64-byte cache-line-aligned POD matching mmr_spatial_unit_kinematics_t."""

    _fields_ = [
        ("entity_id", ctypes.c_uint32),
        ("x_q16", ctypes.c_int32),
        ("y_q16", ctypes.c_int32),
        ("z_q16", ctypes.c_int32),
        ("vx_q16", ctypes.c_int32),
        ("vy_q16", ctypes.c_int32),
        ("vz_q16", ctypes.c_int32),
        ("radius_q16", ctypes.c_int32),
        ("yaw_q16", ctypes.c_int32),
        ("scale_q16", ctypes.c_int32),
        ("anim_frame_q16", ctypes.c_int32),
        ("team_mask", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("archetype_id", ctypes.c_uint32),
        ("color_abgr", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


class KinematicsParams(ctypes.Structure):
    """40-byte POD matching mmr_spatial_kinematics_params_t."""

    _fields_ = [
        ("dt_q16", ctypes.c_int32),
        ("separation_weight_q16", ctypes.c_int32),
        ("max_push_q16", ctypes.c_int32),
        ("min_x_q16", ctypes.c_int32),
        ("max_x_q16", ctypes.c_int32),
        ("min_y_q16", ctypes.c_int32),
        ("max_y_q16", ctypes.c_int32),
        ("anim_rate_q16", ctypes.c_int32),
        ("flags", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


class RadiusQuery(ctypes.Structure):
    """24-byte POD matching mmr_spatial_radius_query_t."""

    _fields_ = [
        ("x_q16", ctypes.c_int32),
        ("y_q16", ctypes.c_int32),
        ("radius_q16", ctypes.c_int32),
        ("team_mask", ctypes.c_uint32),
        ("exclude_entity", ctypes.c_uint32),
        ("max_hits", ctypes.c_uint32),
    ]


class RadiusHit(ctypes.Structure):
    """16-byte POD matching mmr_spatial_radius_hit_t."""

    _fields_ = [
        ("query_idx", ctypes.c_uint32),
        ("entity_id", ctypes.c_uint32),
        ("dist_sq_q16", ctypes.c_uint64),
    ]


class ProjBatch(ctypes.Structure):
    """72-byte POD matching mmr_spatial_proj_batch_t."""

    _fields_ = [
        ("proj_id", ctypes.c_uint32),
        ("owner_id", ctypes.c_uint32),
        ("target_id", ctypes.c_uint32),
        ("x_q16", ctypes.c_int32),
        ("y_q16", ctypes.c_int32),
        ("z_q16", ctypes.c_int32),
        ("vx_q16", ctypes.c_int32),
        ("vy_q16", ctypes.c_int32),
        ("vz_q16", ctypes.c_int32),
        ("radius_q16", ctypes.c_int32),
        ("speed_q16", ctypes.c_int32),
        ("turn_rate_q16", ctypes.c_int32),
        ("gravity_q16", ctypes.c_int32),
        ("age_q16", ctypes.c_int32),
        ("lifetime_q16", ctypes.c_int32),
        ("team_mask", ctypes.c_uint32),
        ("pierce_left", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
    ]


class ProjHitQ16(ctypes.Structure):
    """24-byte POD matching mmr_spatial_proj_hit_q16_t."""

    _fields_ = [
        ("proj_id", ctypes.c_uint32),
        ("entity_id", ctypes.c_uint32),
        ("hit_x_q16", ctypes.c_int32),
        ("hit_y_q16", ctypes.c_int32),
        ("hit_z_q16", ctypes.c_int32),
        ("tick", ctypes.c_uint32),
    ]


class RenderInstance(ctypes.Structure):
    """32-byte read-only GPU render instance POD aligned with mmr_crowd_instance_t & mmr_d3d9_render_instance_t."""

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


class SpatialPerfStats(ctypes.Structure):
    """96-byte v2 telemetry POD matching mmr_spatial_perf_stats_t."""

    _fields_ = [
        ("cpu_has_sse2", ctypes.c_uint32),
        ("simd_enabled", ctypes.c_uint32),
        ("active_v2_units", ctypes.c_uint32),
        ("active_v2_projectiles", ctypes.c_uint32),
        ("grid_cols", ctypes.c_uint32),
        ("grid_rows", ctypes.c_uint32),
        ("grid_rebuilds", ctypes.c_uint32),
        ("tick", ctypes.c_uint32),
        ("total_entity_ops", ctypes.c_uint64),
        ("last_frame_ops", ctypes.c_uint64),
        ("last_kinematics_us", ctypes.c_double),
        ("last_query_batch_us", ctypes.c_double),
        ("last_proj_batch_us", ctypes.c_double),
        ("entity_ops_per_sec", ctypes.c_double),
        ("state_hash", ctypes.c_uint64),
        ("sync_checksum", ctypes.c_uint64),
    ]


def to_q16(value: float) -> int:
    """Convert a finite float to saturated signed 32-bit Q16.16 fixed-point integer."""
    f = float(value)
    if not math.isfinite(f):
        raise ValueError(f"non-finite Q16.16 value: {value!r}")
    iv = int(round(f * Q16_ONE))
    return _I32_MIN if iv < _I32_MIN else (_I32_MAX if iv > _I32_MAX else iv)


def from_q16(value: int) -> float:
    """Convert a Q16.16 fixed-point integer to float."""
    return float(int(value)) / float(Q16_ONE)


def _clamp_i32(v: int) -> int:
    return _I32_MIN if v < _I32_MIN else (_I32_MAX if v > _I32_MAX else v)


def _q16_mul_trunc(a: int, b: int) -> int:
    """Symmetric truncation-toward-zero Q16.16 multiply matching C mmr_spatial_engine (F5 parity)."""
    prod = int(a) * int(b)
    return -((-prod) >> Q16_SHIFT) if prod < 0 else (prod >> Q16_SHIFT)


def _fnv64_u32(h: int, v: int) -> int:
    for b in (int(v) & _U32_MAX).to_bytes(4, "little"):
        h = ((h ^ b) * _FNV1A_PRIME) & _U64_MAX
    return h


def _alloc_zero_copy_array(elem_cls: type, count: int) -> ctypes.Array:
    n = int(count)
    if n < 0:
        raise ValueError(f"negative buffer count: {count}")
    ba = bytearray(n * ctypes.sizeof(elem_cls))
    return (elem_cls * n).from_buffer(ba)


def alloc_kinematics_buffer(count: int) -> ctypes.Array:
    """Allocate a persistent zero-copy UnitKinematics[count] array backed by bytearray."""
    if count > V2_MAX_UNITS:
        raise ValueError(f"count {count} exceeds V2_MAX_UNITS ({V2_MAX_UNITS})")
    return _alloc_zero_copy_array(UnitKinematics, count)


def alloc_radius_query_buffer(count: int) -> ctypes.Array:
    """Allocate a persistent zero-copy RadiusQuery[count] array backed by bytearray."""
    if count > V2_MAX_QUERIES:
        raise ValueError(f"count {count} exceeds V2_MAX_QUERIES ({V2_MAX_QUERIES})")
    return _alloc_zero_copy_array(RadiusQuery, count)


def alloc_radius_hit_buffer(count: int) -> ctypes.Array:
    """Allocate a persistent zero-copy RadiusHit[count] array backed by bytearray."""
    return _alloc_zero_copy_array(RadiusHit, count)


def alloc_projectile_batch_buffer(count: int) -> ctypes.Array:
    """Allocate a persistent zero-copy ProjBatch[count] array backed by bytearray."""
    if count > V2_MAX_PROJECTILES:
        raise ValueError(f"count {count} exceeds V2_MAX_PROJECTILES ({V2_MAX_PROJECTILES})")
    return _alloc_zero_copy_array(ProjBatch, count)


def alloc_projectile_hit_buffer(count: int) -> ctypes.Array:
    """Allocate a persistent zero-copy ProjHitQ16[count] array backed by bytearray."""
    return _alloc_zero_copy_array(ProjHitQ16, count)


def alloc_render_instance_buffer(count: int) -> ctypes.Array:
    """Allocate a persistent zero-copy RenderInstance[count] array backed by bytearray."""
    if count > V2_MAX_UNITS:
        raise ValueError(f"count {count} exceeds V2_MAX_UNITS ({V2_MAX_UNITS})")
    return _alloc_zero_copy_array(RenderInstance, count)


def _finite(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _u32_id(v: Any) -> Optional[int]:
    if isinstance(v, bool):
        return None
    try:
        i = int(v)
    except (TypeError, ValueError):
        return None
    return i if 1 <= i <= _U32_MAX else None


class SpatialBackendMixin:
    """Attach a SpatialEngineClient to an EngineBackend / MockBackend instance."""

    backend: Any = None

    def bind_to_backend(self, backend: Any) -> "SpatialBackendMixin":
        self.backend = backend
        setattr(backend, "spatial_engine", self)
        return self


class SpatialEngineClient(SpatialBackendMixin):
    """Live 32-bit mmr_engine.dll CDLL binding with full deterministic 64-bit spatial-grid fallback."""

    def __init__(
        self,
        dll_path: Optional[str] = None,
        offline: bool = False,
        min_x: float = -8192.0,
        max_x: float = 8192.0,
        min_y: float = -8192.0,
        max_y: float = 8192.0,
        cell_size: float = 256.0,
        max_units: int = MAX_UNITS,
        max_projectiles: int = MAX_PROJECTILES,
    ) -> None:
        f_min_x, f_max_x = _finite(min_x), _finite(max_x)
        f_min_y, f_max_y = _finite(min_y), _finite(max_y)
        f_cs = _finite(cell_size)
        if (
            None in (f_min_x, f_max_x, f_min_y, f_max_y, f_cs)
            or f_cs <= 0.0
            or f_max_x <= f_min_x
            or f_max_y <= f_min_y
            or not math.isfinite(f_max_x - f_min_x)
            or not math.isfinite(f_max_y - f_min_y)
            or isinstance(max_units, bool)
            or isinstance(max_projectiles, bool)
            or not (1 <= int(max_units) <= MAX_UNITS)
            or not (1 <= int(max_projectiles) <= MAX_PROJECTILES)
        ):
            raise ValueError("invalid SpatialConfig parameters")

        width = f_max_x - f_min_x
        height = f_max_y - f_min_y
        cols_f = math.ceil(width / f_cs) if math.isfinite(width / f_cs) else GRID_MAX_DIM
        rows_f = math.ceil(height / f_cs) if math.isfinite(height / f_cs) else GRID_MAX_DIM
        self._grid_cols = max(1, min(GRID_MAX_DIM, int(cols_f)))
        self._grid_rows = max(1, min(GRID_MAX_DIM, int(rows_f)))
        self._inv_cell_w = float(self._grid_cols) / width
        self._inv_cell_h = float(self._grid_rows) / height

        self._cfg = SpatialConfig(
            float(f_min_x), float(f_max_x), float(f_min_y), float(f_max_y),
            float(f_cs), int(max_units), int(max_projectiles),
        )
        self._dll: Optional[ctypes.CDLL] = None
        self._live = False
        self._live_v2 = False
        self._closed = False
        self.units: Dict[int, Unit] = {}
        self.projectiles: Dict[int, Projectile] = {}
        self._proj_hit_sets: Dict[int, Set[int]] = {}
        self._grid: Dict[Tuple[int, int], List[int]] = {}
        self._grid_dirty = True
        self._grid_rebuilds = 0
        self._max_radius = 0.0
        self.tick = 0
        self.total_hits = 0
        self.checksum = _FNV1A_OFFSET
        self._unit_buf = bytearray(MAX_UNITS * ctypes.sizeof(Unit))
        self._projectile_buf = bytearray(MAX_PROJECTILES * ctypes.sizeof(Projectile))
        self._hit_buf = bytearray(MAX_HIT_EVENTS * ctypes.sizeof(HitEvent))

        # v2 offline deterministic parity state & persistent zero-copy scratch arenas
        self._v2_simd_enabled = True
        self._v2_units: Dict[int, UnitKinematics] = {}
        self._v2_render_buf = bytearray()
        self._v2_render_count = 0
        self._v2_state_hash = _FNV1A_OFFSET
        self._v2_active_projectiles = 0
        self._v2_total_entity_ops = 0
        self._v2_last_frame_ops = 0
        self._v2_last_kin_us = 0.0
        self._v2_last_query_us = 0.0
        self._v2_last_proj_us = 0.0
        self._v2_kin_scratch = bytearray()
        self._v2_query_scratch = bytearray()
        self._v2_rhit_scratch = bytearray()
        self._v2_proj_scratch = bytearray()
        self._v2_phit_scratch = bytearray()

        if not offline and platform.architecture()[0] == "32bit":
            if dll_path is None:
                try:
                    from core.m22_native_dll import load_first_native_dll

                    self._dll, _ = load_first_native_dll(
                        ("mmr_engine.dll",),
                        calling_convention="cdecl",
                        required_exports=("mmr_spatial_init", "mmr_spatial_step_projectiles"),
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
        if self._live:
            if not self._mmr_spatial_init(ctypes.byref(self._cfg)):
                raise ValueError("mmr_spatial_init rejected SpatialConfig")

    def _bind_exports(self) -> None:
        specs = {
            "mmr_spatial_init": (ctypes.c_int, [ctypes.POINTER(SpatialConfig)]),
            "mmr_spatial_shutdown": (None, []),
            "mmr_spatial_reset_match": (None, []),
            "mmr_spatial_upsert_unit": (ctypes.c_int, [ctypes.POINTER(Unit)]),
            "mmr_spatial_remove_unit": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_spatial_bulk_sync_units": (ctypes.c_int, [ctypes.POINTER(Unit), ctypes.c_uint32]),
            "mmr_spatial_rebuild_grid": (None, []),
            "mmr_spatial_query_circle_sync": (ctypes.c_uint32, [ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint32]),
            "mmr_spatial_query_rect_sync": (ctypes.c_uint32, [ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint32]),
            "mmr_spatial_query_cone_sync": (ctypes.c_uint32, [ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint32]),
            "mmr_spatial_query_local_readonly": (ctypes.c_uint32, [ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint32]),
            "mmr_spatial_pick_nearest_local": (ctypes.c_uint32, [ctypes.c_float, ctypes.c_float, ctypes.POINTER(ctypes.c_uint32)]),
            "mmr_spatial_spawn_projectile": (ctypes.c_int, [ctypes.POINTER(Projectile)]),
            "mmr_spatial_destroy_projectile": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_spatial_step_projectiles": (ctypes.c_uint32, [ctypes.c_float, ctypes.POINTER(HitEvent), ctypes.c_uint32]),
            "mmr_spatial_get_sync_checksum": (ctypes.c_uint64, []),
            "mmr_spatial_get_unit_buffer": (ctypes.c_int, [ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)]),
            "mmr_spatial_get_projectile_buffer": (ctypes.c_int, [ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)]),
            "mmr_spatial_get_hit_event_buffer": (ctypes.c_int, [ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)]),
            "mmr_spatial_get_api_table": (ctypes.c_void_p, []),
            "mmr_spatial_get_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
        }
        bound_names: List[str] = []
        for name, (restype, argtypes) in specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
                bound_names.append(name)
            except AttributeError:
                pass
        if len(bound_names) != len(specs):
            for name in bound_names:
                delattr(self, "_" + name)
            self._live = False
            self._live_v2 = False
            return
        self._live = True

        # Optional v2 batch exports (two-tier binding: older DLLs continue using v1 natively)
        v2_specs = {
            "mmr_spatial_set_simd_mode": (ctypes.c_int, [ctypes.c_int]),
            "mmr_spatial_get_simd_mode": (ctypes.c_int, []),
            "mmr_spatial_step_units_kinematics_batch": (
                ctypes.c_uint32,
                [ctypes.POINTER(UnitKinematics), ctypes.c_uint32, ctypes.POINTER(KinematicsParams), ctypes.POINTER(ctypes.c_uint64)],
            ),
            "mmr_spatial_query_radius_batch": (
                ctypes.c_uint32,
                [ctypes.POINTER(RadiusQuery), ctypes.c_uint32, ctypes.POINTER(RadiusHit), ctypes.c_uint32],
            ),
            "mmr_spatial_step_projectiles_batch": (
                ctypes.c_uint32,
                [ctypes.POINTER(ProjBatch), ctypes.c_uint32, ctypes.c_int32, ctypes.POINTER(ProjHitQ16), ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint64)],
            ),
            "mmr_spatial_export_render_instances": (
                ctypes.c_uint32,
                [ctypes.POINTER(RenderInstance), ctypes.c_uint32],
            ),
            "mmr_spatial_get_render_instance_buffer": (
                ctypes.c_int,
                [ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)],
            ),
            "mmr_spatial_get_perf_stats": (ctypes.c_int, [ctypes.POINTER(SpatialPerfStats)]),
            "mmr_spatial_get_perf_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
        }
        v2_bound = 0
        for name, (restype, argtypes) in v2_specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
                v2_bound += 1
            except AttributeError:
                setattr(self, "_" + name, None)
        self._live_v2 = v2_bound == len(v2_specs)
        # Optional Wave 2 Zero-Copy 32B POD filtered export (independent of v2_specs so v0.3.0 stays has_native_v2=True)
        try:
            fn32 = getattr(self._dll, "mmr_spatial_export_render_instances_32b")
            fn32.restype = ctypes.c_uint32
            fn32.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
            self._mmr_spatial_export_render_instances_32b = fn32
        except AttributeError:
            self._mmr_spatial_export_render_instances_32b = None

    @property
    def is_native(self) -> bool:
        return self._live

    @property
    def has_native_v2(self) -> bool:
        return self._live and self._live_v2

    def _hash_u32(self, v: int) -> None:
        h = self.checksum
        for b in (int(v) & _U32_MAX).to_bytes(4, "little"):
            h = ((h ^ b) * _FNV1A_PRIME) & 0xFFFFFFFFFFFFFFFF
        self.checksum = h

    def _cell(self, x: float, y: float) -> Tuple[int, int]:
        fx = (x - float(self._cfg.min_x)) * self._inv_cell_w
        fy = (y - float(self._cfg.min_y)) * self._inv_cell_h
        max_cx = self._grid_cols - 1
        max_cy = self._grid_rows - 1
        cx = 0 if not (fx > 0.0) else (max_cx if fx >= max_cx else int(fx))
        cy = 0 if not (fy > 0.0) else (max_cy if fy >= max_cy else int(fy))
        return (cx, cy)

    def _ensure_grid(self) -> None:
        if not self._grid_dirty:
            return
        grid: Dict[Tuple[int, int], List[int]] = {}
        max_r = 0.0
        for hid, u in self.units.items():
            if not u.active:
                continue
            key = self._cell(u.x, u.y)
            grid.setdefault(key, []).append(hid)
            if u.radius > max_r:
                max_r = u.radius
        self._grid = grid
        self._max_radius = max_r
        self._grid_dirty = False
        self._grid_rebuilds += 1

    def rebuild_grid(self) -> None:
        if self._live:
            self._mmr_spatial_rebuild_grid()
            return
        if self._closed:
            return
        self._grid_dirty = True
        self._ensure_grid()

    def reset_match(self) -> None:
        if self._live:
            self._mmr_spatial_reset_match()
        if self._closed:
            return
        self.units.clear()
        self.projectiles.clear()
        self._proj_hit_sets.clear()
        self._grid.clear()
        self._grid_dirty = False
        self._grid_rebuilds = 0
        self._max_radius = 0.0
        self.tick = 0
        self.total_hits = 0
        self.checksum = _FNV1A_OFFSET
        self._v2_units.clear()
        self._v2_render_count = 0
        self._v2_state_hash = _FNV1A_OFFSET
        self._v2_active_projectiles = 0
        self._v2_total_entity_ops = 0
        self._v2_last_frame_ops = 0
        self._v2_last_kin_us = 0.0
        self._v2_last_query_us = 0.0
        self._v2_last_proj_us = 0.0

    def shutdown(self) -> None:
        if self._live:
            self._mmr_spatial_shutdown()
        self.units.clear()
        self.projectiles.clear()
        self._proj_hit_sets.clear()
        self._grid.clear()
        self._grid_dirty = False
        self._v2_units.clear()
        self._v2_render_count = 0
        self._v2_active_projectiles = 0
        self._closed = True

    def upsert_unit(
        self, handle_id: int, x: float, y: float, z: float = 0.0,
        radius: float = 0.0, team_mask: int = 0, flags: int = 0,
    ) -> bool:
        if self._closed:
            return False
        hid = _u32_id(handle_id)
        vals = [_finite(x), _finite(y), _finite(z), _finite(radius)]
        if hid is None or any(v is None for v in vals) or vals[3] < 0.0:
            return False
        u = Unit(hid, float(vals[0]), float(vals[1]), float(vals[2]), float(vals[3]), int(team_mask) & _U32_MAX, int(flags) & _U32_MAX, 1)
        if self._live:
            return bool(self._mmr_spatial_upsert_unit(ctypes.byref(u)))
        if hid not in self.units and len(self.units) >= int(self._cfg.max_units):
            return False
        self.units[hid] = u
        self._grid_dirty = True
        return True

    def remove_unit(self, handle_id: int) -> bool:
        if self._closed:
            return False
        hid = _u32_id(handle_id)
        if hid is None:
            return False
        if self._live:
            return bool(self._mmr_spatial_remove_unit(hid))
        removed = self.units.pop(hid, None) is not None
        if removed:
            for hit_set in self._proj_hit_sets.values():
                hit_set.discard(hid)
            self._grid_dirty = True
        return removed

    def bulk_sync_units(self, units: Iterable[Any]) -> bool:
        if self._closed:
            return False
        parsed: List[Unit] = []
        seen: Set[int] = set()
        for item in units:
            if isinstance(item, Unit):
                hid = _u32_id(item.handle_id)
                vals = [_finite(item.x), _finite(item.y), _finite(item.z), _finite(item.radius)]
                tm, fl = int(item.team_mask) & _U32_MAX, int(item.flags) & _U32_MAX
            elif isinstance(item, dict):
                hid = _u32_id(item.get("handle_id"))
                vals = [_finite(item.get("x", 0.0)), _finite(item.get("y", 0.0)), _finite(item.get("z", 0.0)), _finite(item.get("radius", 0.0))]
                tm, fl = int(item.get("team_mask", 0)) & _U32_MAX, int(item.get("flags", 0)) & _U32_MAX
            else:
                return False
            if hid is None or hid in seen or any(v is None for v in vals) or vals[3] < 0.0:
                return False
            seen.add(hid)
            parsed.append(Unit(hid, float(vals[0]), float(vals[1]), float(vals[2]), float(vals[3]), tm, fl, 1))
        if len(parsed) > int(self._cfg.max_units):
            return False
        if self._live:
            arr = (Unit * len(parsed))(*parsed) if parsed else None
            return bool(self._mmr_spatial_bulk_sync_units(arr, len(parsed)))
        vanished = set(self.units.keys()) - seen
        for hid in vanished:
            for hit_set in self._proj_hit_sets.values():
                hit_set.discard(hid)
        self.units = {int(u.handle_id): u for u in parsed}
        self._grid_dirty = True
        self._ensure_grid()
        return True

    def _iter_candidates(self, minx: float, miny: float, maxx: float, maxy: float, use_grid: bool) -> List[Unit]:
        if not use_grid:
            return [u for u in self.units.values() if u.active]
        pad = self._max_radius
        c0x, c0y = self._cell(minx - pad, miny - pad)
        c1x, c1y = self._cell(maxx + pad, maxy + pad)
        out: List[Unit] = []
        grid = self._grid
        units = self.units
        for cy in range(c0y, c1y + 1):
            for cx in range(c0x, c1x + 1):
                bucket = grid.get((cx, cy))
                if bucket:
                    for hid in bucket:
                        u = units.get(hid)
                        if u is not None and u.active:
                            out.append(u)
        return out

    def query_circle_sync(self, x: float, y: float, radius: float, cap: int = MAX_UNITS) -> List[int]:
        if self._closed:
            return []
        cap = min(65536, max(0, int(cap)))
        fx, fy, fr = _finite(x), _finite(y), _finite(radius)
        if None in (fx, fy, fr) or fr < 0.0 or cap <= 0:
            return []
        if self._live:
            buf = (ctypes.c_uint32 * cap)()
            n = self._mmr_spatial_query_circle_sync(fx, fy, fr, buf, cap)
            return [int(buf[i]) for i in range(n)]
        self._ensure_grid()
        hits = []
        for u in self._iter_candidates(fx - fr, fy - fr, fx + fr, fy + fr, True):
            dx, dy = u.x - fx, u.y - fy
            lim = fr + u.radius
            if dx * dx + dy * dy <= lim * lim:
                hits.append(int(u.handle_id))
        hits.sort()
        return hits[:cap]

    def query_rect_sync(self, x0: float, y0: float, x1: float, y1: float, cap: int = MAX_UNITS) -> List[int]:
        if self._closed:
            return []
        cap = min(65536, max(0, int(cap)))
        vals = [_finite(x0), _finite(y0), _finite(x1), _finite(y1)]
        if any(v is None for v in vals) or cap <= 0:
            return []
        minx, maxx = (vals[0], vals[2]) if vals[0] <= vals[2] else (vals[2], vals[0])
        miny, maxy = (vals[1], vals[3]) if vals[1] <= vals[3] else (vals[3], vals[1])
        if self._live:
            buf = (ctypes.c_uint32 * cap)()
            n = self._mmr_spatial_query_rect_sync(minx, miny, maxx, maxy, buf, cap)
            return [int(buf[i]) for i in range(n)]
        self._ensure_grid()
        hits = [
            int(u.handle_id)
            for u in self._iter_candidates(minx, miny, maxx, maxy, True)
            if (u.x + u.radius >= minx and u.x - u.radius <= maxx and u.y + u.radius >= miny and u.y - u.radius <= maxy)
        ]
        hits.sort()
        return hits[:cap]

    def query_cone_sync(self, x: float, y: float, radius: float, angle: float, arc: float, cap: int = MAX_UNITS) -> List[int]:
        if self._closed:
            return []
        cap = min(65536, max(0, int(cap)))
        vals = [_finite(x), _finite(y), _finite(radius), _finite(angle), _finite(arc)]
        if any(v is None for v in vals) or vals[2] < 0.0 or vals[4] <= 0.0 or cap <= 0:
            return []
        fx, fy, fr, fa, farc = vals
        if self._live:
            buf = (ctypes.c_uint32 * cap)()
            n = self._mmr_spatial_query_cone_sync(fx, fy, fr, fa, farc, buf, cap)
            return [int(buf[i]) for i in range(n)]
        self._ensure_grid()
        half = farc * 0.5
        norm_fa = math.remainder(fa, _TWO_PI)
        hits = []
        for u in self._iter_candidates(fx - fr, fy - fr, fx + fr, fy + fr, True):
            dx, dy = u.x - fx, u.y - fy
            lim = fr + u.radius
            d2 = dx * dx + dy * dy
            if d2 <= lim * lim:
                if d2 <= 1e-12:
                    hits.append(int(u.handle_id))
                else:
                    diff = math.remainder(math.atan2(dy, dx) - norm_fa, _TWO_PI)
                    if abs(diff) <= half:
                        hits.append(int(u.handle_id))
        hits.sort()
        return hits[:cap]

    def query_local_readonly(self, x: float, y: float, radius: float, cap: int = MAX_UNITS) -> List[int]:
        """Strictly read-only query: NEVER rebuilds grid, advances tick, or mutates sync_checksum."""
        if self._closed:
            return []
        cap = min(65536, max(0, int(cap)))
        fx, fy, fr = _finite(x), _finite(y), _finite(radius)
        if None in (fx, fy, fr) or fr < 0.0 or cap <= 0:
            return []
        if self._live:
            buf = (ctypes.c_uint32 * cap)()
            n = self._mmr_spatial_query_local_readonly(fx, fy, fr, buf, cap)
            return [int(buf[i]) for i in range(n)]
        hits = []
        for u in self._iter_candidates(fx - fr, fy - fr, fx + fr, fy + fr, not self._grid_dirty):
            dx, dy = u.x - fx, u.y - fy
            lim = fr + u.radius
            if dx * dx + dy * dy <= lim * lim:
                hits.append(int(u.handle_id))
        hits.sort()
        return hits[:cap]

    def pick_nearest_local(self, x: float, y: float) -> int:
        if self._closed:
            return 0
        fx, fy = _finite(x), _finite(y)
        if fx is None or fy is None:
            return 0
        if self._live:
            out = ctypes.c_uint32(0)
            return int(out.value) if self._mmr_spatial_pick_nearest_local(fx, fy, ctypes.byref(out)) else 0
        best_id = 0
        best_d2 = float("inf")
        for hid, u in self.units.items():
            if not u.active:
                continue
            d2 = (u.x - fx) ** 2 + (u.y - fy) ** 2
            if not math.isfinite(d2):
                continue
            if best_id == 0 or d2 < best_d2 or (d2 == best_d2 and hid < best_id):
                best_d2 = d2
                best_id = hid
        return best_id

    def spawn_projectile(self, **kw: Any) -> bool:
        if self._closed:
            return False
        pid = _u32_id(kw.get("id", 0))
        if pid is None:
            return False
        floats = {
            k: _finite(kw.get(k, d))
            for k, d in (
                ("x", 0.0), ("y", 0.0), ("z", 0.0),
                ("vx", 0.0), ("vy", 0.0), ("vz", 0.0),
                ("radius", 0.0), ("speed", 0.0), ("gravity", 0.0), ("lifetime", 1.0),
            )
        }
        if any(v is None for v in floats.values()) or floats["radius"] < 0.0 or floats["speed"] < 0.0 or floats["lifetime"] <= 0.0:
            return False
        p = Projectile(
            pid,
            int(kw.get("owner_handle", 0)) & _U32_MAX,
            int(kw.get("target_handle", 0)) & _U32_MAX,
            float(floats["x"]), float(floats["y"]), float(floats["z"]),
            float(floats["vx"]), float(floats["vy"]), float(floats["vz"]),
            float(floats["radius"]), float(floats["speed"]), float(floats["gravity"]),
            float(floats["lifetime"]), 0.0,
            int(kw.get("team_mask", 0)) & _U32_MAX,
            max(0, int(kw.get("pierce_left", 0))) & _U32_MAX,
            int(kw.get("flags", 0)) & _U32_MAX,
            1,
        )
        if self._live:
            return bool(self._mmr_spatial_spawn_projectile(ctypes.byref(p)))
        if pid in self.projectiles or len(self.projectiles) >= int(self._cfg.max_projectiles):
            return False
        self.projectiles[pid] = p
        self._proj_hit_sets[pid] = set()
        return True

    def destroy_projectile(self, proj_id: int) -> bool:
        if self._closed:
            return False
        pid = _u32_id(proj_id)
        if pid is None:
            return False
        if self._live:
            return bool(self._mmr_spatial_destroy_projectile(pid))
        self._proj_hit_sets.pop(pid, None)
        return self.projectiles.pop(pid, None) is not None

    def step_projectiles(self, dt: float, max_hits: int = 4096) -> List[HitEvent]:
        if self._closed or isinstance(max_hits, bool):
            return []
        try:
            m_hits = int(max_hits)
        except (TypeError, ValueError, OverflowError):
            return []
        if m_hits < 0:
            return []
        m_hits = min(65536, m_hits)
        fdt = _finite(dt)
        if fdt is None or fdt < 0.0 or fdt > 10.0:
            return []
        if self._live:
            if m_hits == 0:
                self._mmr_spatial_step_projectiles(fdt, None, 0)
                return []
            buf = (HitEvent * m_hits)()
            n = self._mmr_spatial_step_projectiles(fdt, buf, m_hits)
            return [buf[i] for i in range(n)]
        self._ensure_grid()
        self.tick += 1
        pids = sorted(self.projectiles.keys())
        self._hash_u32(self.tick)
        self._hash_u32(len(pids))
        hits: List[HitEvent] = []
        for pid in pids:
            p = self.projectiles[pid]
            if not p.active:
                continue
            if p.target_handle and p.speed > 0.0:
                t = self.units.get(int(p.target_handle))
                if t and t.active:
                    dx, dy = t.x - p.x, t.y - p.y
                    d = math.hypot(dx, dy)
                    if d > 1e-6:
                        p.vx = p.speed * (dx / d)
                        p.vy = p.speed * (dy / d)
            p.vz -= p.gravity * fdt
            p.x += p.vx * fdt
            p.y += p.vy * fdt
            p.z += p.vz * fdt
            p.age += fdt

            hist = self._proj_hit_sets.setdefault(pid, set())
            cands = []
            for u in self._iter_candidates(p.x - p.radius, p.y - p.radius, p.x + p.radius, p.y + p.radius, True):
                hid = int(u.handle_id)
                if hid == p.owner_handle or (p.team_mask & u.team_mask) or (hid in hist):
                    continue
                dx, dy = u.x - p.x, u.y - p.y
                lim = p.radius + u.radius
                if dx * dx + dy * dy <= lim * lim:
                    cands.append(hid)
            cands.sort()
            for hid in cands:
                ev = HitEvent(pid, hid, p.x, p.y, p.z, self.tick)
                self.total_hits += 1
                if len(hits) < m_hits:
                    hits.append(ev)
                self._hash_u32(pid)
                self._hash_u32(hid)
                hist.add(hid)
                if p.pierce_left == 0:
                    p.active = 0
                    break
                p.pierce_left -= 1
            if p.active and p.age >= p.lifetime:
                p.active = 0
            if not p.active:
                self.projectiles.pop(pid, None)
                self._proj_hit_sets.pop(pid, None)
        return hits

    def _live_memoryview(self, fn_name: str, fallback: bytearray) -> memoryview:
        if self._live:
            ptr = ctypes.c_void_p(0)
            stride = ctypes.c_uint32(0)
            cap = ctypes.c_uint32(0)
            if getattr(self, "_" + fn_name)(ctypes.byref(ptr), ctypes.byref(stride), ctypes.byref(cap)) and ptr.value:
                total = int(stride.value) * int(cap.value)
                arr = (ctypes.c_ubyte * total).from_address(int(ptr.value))
                # Always cast to canonical unsigned byte format "B" (fixes 32-bit Py3.14 "<B" write crash)
                return memoryview(arr).cast("B")
        return memoryview(fallback)

    def get_unit_memoryview(self) -> memoryview:
        return self._live_memoryview("mmr_spatial_get_unit_buffer", self._unit_buf)

    def get_projectile_memoryview(self) -> memoryview:
        return self._live_memoryview("mmr_spatial_get_projectile_buffer", self._projectile_buf)

    def get_hit_memoryview(self) -> memoryview:
        return self._live_memoryview("mmr_spatial_get_hit_event_buffer", self._hit_buf)

    def get_pycapsule_address(self) -> int:
        if self._live:
            return int(self._mmr_spatial_get_api_table() or 0)
        return 0

    def get_pycapsule(self) -> Any:
        """Return a real CPython PyCapsule('mmr_spatial_api_v1') when bound to live mmr_engine.dll, else None."""
        addr = self.get_pycapsule_address()
        if not addr:
            return None
        fn = ctypes.pythonapi.PyCapsule_New
        fn.restype = ctypes.py_object
        fn.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
        return fn(ctypes.c_void_p(addr), _PYCAPSULE_NAME, None)

    def get_sync_checksum(self) -> int:
        if self._live:
            return int(self._mmr_spatial_get_sync_checksum())
        return self.checksum

    # ------------------------------------------------------------------
    # v2 deterministic batch engine zero-copy ctypes wrappers + 64-bit Q16.16 fallback
    # ------------------------------------------------------------------

    @staticmethod
    def _ensure_scratch(scratch: bytearray, elem_cls: type, count: int) -> ctypes.Array:
        need = count * ctypes.sizeof(elem_cls)
        if len(scratch) < need:
            scratch.extend(b"\x00" * (need - len(scratch)))
        return (elem_cls * count).from_buffer(scratch)

    @staticmethod
    def _coerce_struct_array(
        data: Any,
        elem_cls: type,
        scratch: bytearray,
        count: Optional[int],
        max_count: int,
    ) -> Tuple[Optional[ctypes.Array], int, bool]:
        """Coerce ctypes array / writable buffer (zero-copy) or Python sequence into a contiguous ctypes array.

        Returns `(arr, n, copied_from_python_seq)`.
        """
        elem_size = ctypes.sizeof(elem_cls)
        if isinstance(data, ctypes.Array) and getattr(data, "_type_", None) is elem_cls:
            n = len(data) if count is None else int(count)
            if n < 0 or n > len(data) or n > max_count:
                raise ValueError(f"invalid element count {n} (len={len(data)}, max={max_count})")
            return data, n, False
        if isinstance(data, (bytearray, memoryview)):
            mv = memoryview(data).cast("B")
            if mv.readonly:
                # Read-only buffer: safe for read-only inputs via from_buffer_copy only if needed,
                # reject here and handle explicitly for read-only views below.
                max_elems = len(mv) // elem_size
                n = max_elems if count is None else int(count)
                if n < 0 or n > max_elems or n > max_count:
                    raise ValueError(f"invalid buffer count {n}")
                arr = SpatialEngineClient._ensure_scratch(scratch, elem_cls, n)
                memoryview(arr).cast("B")[: n * elem_size] = mv[: n * elem_size]
                return arr, n, False
            max_elems = len(mv) // elem_size
            n = max_elems if count is None else int(count)
            if n < 0 or n > max_elems or n > max_count:
                raise ValueError(f"invalid buffer count {n} (max_elems={max_elems}, max={max_count})")
            return (elem_cls * n).from_buffer(data), n, False
        seq = list(data) if data is not None else []
        n = len(seq) if count is None else int(count)
        if n < 0 or n > len(seq) or n > max_count:
            raise ValueError(f"invalid sequence count {n} (len={len(seq)}, max={max_count})")
        if n == 0:
            return None, 0, False
        arr = SpatialEngineClient._ensure_scratch(scratch, elem_cls, n)
        fields = [f[0] for f in elem_cls._fields_]
        for i in range(n):
            item = seq[i]
            if isinstance(item, elem_cls):
                arr[i] = item
            elif isinstance(item, dict):
                dst = arr[i]
                for fname in fields:
                    setattr(dst, fname, item.get(fname, 0))
            else:
                raise TypeError(f"expected {elem_cls.__name__} or dict, got {type(item).__name__}")
        return arr, n, True

    def set_simd_mode(self, enable: bool) -> bool:
        flag = 1 if bool(enable) else 0
        fn = getattr(self, "_mmr_spatial_set_simd_mode", None)
        if self._live and fn is not None:
            res = bool(fn(flag))
            self._v2_simd_enabled = bool(self.get_simd_mode())
            return res
        self._v2_simd_enabled = bool(flag)
        return self._v2_simd_enabled

    def get_simd_mode(self) -> bool:
        fn = getattr(self, "_mmr_spatial_get_simd_mode", None)
        if self._live and fn is not None:
            return bool(fn())
        return bool(self._v2_simd_enabled)

    def _rebuild_v2_render_snapshot(self) -> None:
        ordered = sorted(
            (u for u in self._v2_units.values() if not (int(u.flags) & UNIT_FLAG_INACTIVE)),
            key=lambda u: int(u.entity_id),
        )
        n = len(ordered)
        need = n * ctypes.sizeof(RenderInstance)
        if len(self._v2_render_buf) < need:
            self._v2_render_buf.extend(b"\x00" * (need - len(self._v2_render_buf)))
        inv_q16 = 1.0 / float(Q16_ONE)
        pack_into = _RENDER_INST_STRUCT.pack_into
        buf = self._v2_render_buf
        for i, u in enumerate(ordered):
            scale = float(u.scale_q16) * inv_q16 if u.scale_q16 else 1.0
            pack_into(
                buf,
                i * 32,
                float(u.x_q16) * inv_q16,
                float(u.y_q16) * inv_q16,
                float(u.z_q16) * inv_q16,
                float(u.yaw_q16) * inv_q16,
                scale,
                float(u.anim_frame_q16) * inv_q16,
                int(u.color_abgr) & _U32_MAX,
                int(u.flags) & _U32_MAX,
            )
        self._v2_render_count = n

    def step_units_kinematics_batch(
        self,
        units: Any,
        params: Optional[Union[KinematicsParams, Dict[str, Any]]] = None,
        *,
        count: Optional[int] = None,
    ) -> Tuple[int, int]:
        """Step batch Q16.16 unit kinematics & deterministic separation.

        Accepts zero-copy `UnitKinematics[N]` ctypes array / writable `bytearray`/`memoryview`,
        or a Python sequence of `UnitKinematics`/`dict`. Returns `(processed_count, state_hash64)`.
        """
        if self._closed:
            return (0, 0)
        if params is None:
            p = KinematicsParams(
                dt_q16=int(round(0.01 * Q16_ONE)),
                separation_weight_q16=Q16_ONE // 2,
                max_push_q16=16 * Q16_ONE,
                min_x_q16=to_q16(self._cfg.min_x),
                max_x_q16=to_q16(self._cfg.max_x),
                min_y_q16=to_q16(self._cfg.min_y),
                max_y_q16=to_q16(self._cfg.max_y),
                anim_rate_q16=Q16_ONE,
                flags=KIN_FLAG_SEPARATION | KIN_FLAG_CLAMP_BOUNDS,
                reserved=0,
            )
        elif isinstance(params, KinematicsParams):
            p = params
        elif isinstance(params, dict):
            p = KinematicsParams(**{k: int(params.get(k, 0)) for k, _ in KinematicsParams._fields_})
        else:
            raise TypeError("params must be KinematicsParams, dict, or None")

        arr, n, copied = self._coerce_struct_array(units, UnitKinematics, self._v2_kin_scratch, count, V2_MAX_UNITS)
        if n == 0 or arr is None:
            return (0, self._v2_state_hash)

        fn = getattr(self, "_mmr_spatial_step_units_kinematics_batch", None)
        if self._live and fn is not None:
            out_hash = ctypes.c_uint64(0)
            processed = int(fn(arr, n, ctypes.byref(p), ctypes.byref(out_hash)))
            if copied and processed > 0:
                self._writeback_seq(units, arr, n)
            self._v2_state_hash = int(out_hash.value)
            return (processed, int(out_hash.value))

        # 64-bit deterministic pure-integer Q16.16 offline fallback
        t0 = time.perf_counter()
        seen_ids: Set[int] = set()
        active_indices: List[int] = []
        for i in range(n):
            u = arr[i]
            if int(u.flags) & UNIT_FLAG_INACTIVE:
                continue
            eid = int(u.entity_id)
            if eid == 0 or eid in seen_ids:
                return (0, 0)
            seen_ids.add(eid)
            active_indices.append(i)
        active_indices.sort(key=lambda idx: int(arr[idx].entity_id))

        dt_q16 = int(p.dt_q16)
        if dt_q16 < 0:
            return (0, 0)
        flags = int(p.flags)
        use_sep = bool(flags & KIN_FLAG_SEPARATION) and int(p.separation_weight_q16) > 0 and int(p.max_push_q16) > 0
        clamp_bounds = bool(flags & KIN_FLAG_CLAMP_BOUNDS) and int(p.max_x_q16) > int(p.min_x_q16) and int(p.max_y_q16) > int(p.min_y_q16)
        update_yaw = bool(flags & KIN_FLAG_UPDATE_YAW)

        # Phase 1: integrate position + anim (trunc-toward-zero Q16.16 matching C engine)
        for idx in active_indices:
            u = arr[idx]
            u.x_q16 = _clamp_i32(int(u.x_q16) + _q16_mul_trunc(u.vx_q16, dt_q16))
            u.y_q16 = _clamp_i32(int(u.y_q16) + _q16_mul_trunc(u.vy_q16, dt_q16))
            u.z_q16 = _clamp_i32(int(u.z_q16) + _q16_mul_trunc(u.vz_q16, dt_q16))
            if int(p.anim_rate_q16) != 0:
                u.anim_frame_q16 = _clamp_i32(int(u.anim_frame_q16) + _q16_mul_trunc(p.anim_rate_q16, dt_q16))
            if update_yaw and (int(u.vx_q16) != 0 or int(u.vy_q16) != 0):
                u.yaw_q16 = to_q16(math.atan2(float(u.vy_q16), float(u.vx_q16)))

        # Phase 2: symmetric integer Q16.16 separation (Newton's 3rd law: exact opposite pushes)
        if use_sep and len(active_indices) > 1:
            sep_list = [idx for idx in active_indices if not (int(arr[idx].flags) & UNIT_FLAG_NO_SEPARATION)]
            push_x: Dict[int, int] = {idx: 0 for idx in sep_list}
            push_y: Dict[int, int] = {idx: 0 for idx in sep_list}
            w_q16 = int(p.separation_weight_q16)
            max_push = int(p.max_push_q16)
            m = len(sep_list)
            for a_pos in range(m):
                ia = sep_list[a_pos]
                ua = arr[ia]
                ax, ay, ar = int(ua.x_q16), int(ua.y_q16), max(0, int(ua.radius_q16))
                for b_pos in range(a_pos + 1, m):
                    ib = sep_list[b_pos]
                    ub = arr[ib]
                    min_dist = ar + max(0, int(ub.radius_q16))
                    if min_dist <= 0:
                        continue
                    dx = ax - int(ub.x_q16)
                    dy = ay - int(ub.y_q16)
                    if abs(dx) >= min_dist or abs(dy) >= min_dist:
                        continue
                    dist_sq = dx * dx + dy * dy
                    if dist_sq >= min_dist * min_dist:
                        continue
                    if dist_sq == 0:
                        mag = min(max_push, (min_dist * w_q16) >> Q16_SHIFT)
                        px, py = mag, 0
                    else:
                        dist = math.isqrt(dist_sq)
                        if dist <= 0:
                            dist = 1
                        overlap = min_dist - dist
                        mag = (overlap * w_q16) >> Q16_SHIFT
                        if mag > max_push:
                            mag = max_push
                        adx, ady = abs(dx), abs(dy)
                        px = (mag * adx) // dist
                        py = (mag * ady) // dist
                        if dx < 0:
                            px = -px
                        if dy < 0:
                            py = -py
                    push_x[ia] += px
                    push_y[ia] += py
                    push_x[ib] -= px
                    push_y[ib] -= py
            for idx in sep_list:
                px = max(-max_push, min(max_push, push_x[idx]))
                py = max(-max_push, min(max_push, push_y[idx]))
                arr[idx].x_q16 = _clamp_i32(int(arr[idx].x_q16) + px)
                arr[idx].y_q16 = _clamp_i32(int(arr[idx].y_q16) + py)

        # Phase 3: bounds clamp + canonical ascending-entity_id state hash + render snapshot
        h = _FNV1A_OFFSET
        self._v2_units.clear()
        for idx in active_indices:
            u = arr[idx]
            if clamp_bounds:
                u.x_q16 = max(int(p.min_x_q16), min(int(p.max_x_q16), int(u.x_q16)))
                u.y_q16 = max(int(p.min_y_q16), min(int(p.max_y_q16), int(u.y_q16)))
            snap_u = UnitKinematics.from_buffer_copy(u)
            self._v2_units[int(u.entity_id)] = snap_u
            h = _fnv64_u32(h, u.entity_id)
            h = _fnv64_u32(h, u.x_q16)
            h = _fnv64_u32(h, u.y_q16)
            h = _fnv64_u32(h, u.z_q16)
            h = _fnv64_u32(h, u.anim_frame_q16)

        self.tick += 1
        self._v2_state_hash = h
        self.checksum = _fnv64_u32(self.checksum, h & _U32_MAX)
        self._v2_last_kin_us = (time.perf_counter() - t0) * 1e6
        self._v2_last_frame_ops = len(active_indices)
        self._v2_total_entity_ops += len(active_indices)
        self._rebuild_v2_render_snapshot()

        if copied:
            self._writeback_seq(units, arr, n)
        return (len(active_indices), h)

    @staticmethod
    def _writeback_seq(seq: Any, arr: ctypes.Array, n: int) -> None:
        if not isinstance(seq, list):
            return
        fields = [f[0] for f in arr._type_._fields_]
        for i in range(n):
            dst = seq[i]
            src = arr[i]
            if isinstance(dst, dict):
                for fname in fields:
                    dst[fname] = getattr(src, fname)
            elif isinstance(dst, arr._type_):
                ctypes.memmove(ctypes.byref(dst), ctypes.byref(src), ctypes.sizeof(arr._type_))

    def query_radius_batch(
        self,
        queries: Any,
        out_hits: Any = None,
        *,
        query_count: Optional[int] = None,
        max_total_hits: int = 4096,
    ) -> Union[int, List[Tuple[int, int, int]]]:
        """Run deterministic batch radius queries.

        - If `out_hits` (RadiusHit ctypes array / writable buffer) is provided: writes hits zero-copy in-place and returns `hit_count: int`.
        - If `out_hits is None`: returns `List[(query_idx, entity_id, dist_sq_q16)]` unpacked via fast `struct.Struct.iter_unpack`.
        """
        if self._closed:
            return 0 if out_hits is not None else []
        q_arr, q_n, _ = self._coerce_struct_array(queries, RadiusQuery, self._v2_query_scratch, query_count, V2_MAX_QUERIES)
        if q_n == 0 or q_arr is None:
            return 0 if out_hits is not None else []

        in_place = out_hits is not None
        if in_place:
            h_arr, cap_hits, _ = self._coerce_struct_array(out_hits, RadiusHit, self._v2_rhit_scratch, None, 1 << 20)
            cap_hits = min(cap_hits, max(0, int(max_total_hits))) if max_total_hits > 0 else cap_hits
        else:
            cap_hits = max(1, min(1 << 20, int(max_total_hits)))
            h_arr = self._ensure_scratch(self._v2_rhit_scratch, RadiusHit, cap_hits)

        if cap_hits <= 0 or h_arr is None:
            return 0 if in_place else []

        fn = getattr(self, "_mmr_spatial_query_radius_batch", None)
        if self._live and fn is not None:
            hit_n = int(fn(q_arr, q_n, h_arr, cap_hits))
            if in_place:
                return hit_n
            mv = memoryview(h_arr).cast("B")[: hit_n * _RADIUS_HIT_STRUCT.size]
            return list(_RADIUS_HIT_STRUCT.iter_unpack(mv))

        t0 = time.perf_counter()
        if self._v2_units:
            pool = sorted(
                (
                    (int(u.entity_id), int(u.x_q16), int(u.y_q16), max(0, int(u.radius_q16)), int(u.team_mask))
                    for u in self._v2_units.values()
                    if not (int(u.flags) & UNIT_FLAG_INACTIVE)
                ),
                key=lambda item: item[0],
            )
        else:
            pool = sorted(
                (
                    (int(u.handle_id), to_q16(u.x), to_q16(u.y), max(0, to_q16(u.radius)), int(u.team_mask))
                    for u in self.units.values()
                    if u.active
                ),
                key=lambda item: item[0],
            )

        hit_n = 0
        out_mv = memoryview(h_arr).cast("B")
        pack_into = _RADIUS_HIT_STRUCT.pack_into
        for qi in range(q_n):
            if hit_n >= cap_hits:
                break
            q = q_arr[qi]
            qx, qy, qr = int(q.x_q16), int(q.y_q16), int(q.radius_q16)
            if qr < 0:
                continue
            qmask = int(q.team_mask)
            excl = int(q.exclude_entity)
            q_max = int(q.max_hits)
            q_found = 0
            for eid, ux, uy, ur, umask in pool:
                if hit_n >= cap_hits:
                    break
                if q_max > 0 and q_found >= q_max:
                    break
                if excl and eid == excl:
                    continue
                if qmask and (umask & qmask) == 0:
                    continue
                dx = ux - qx
                dy = uy - qy
                lim = qr + ur
                if abs(dx) > lim or abs(dy) > lim:
                    continue
                d2 = dx * dx + dy * dy
                if d2 <= lim * lim:
                    pack_into(out_mv, hit_n * 16, qi, eid, (d2 >> Q16_SHIFT) & _U64_MAX)
                    hit_n += 1
                    q_found += 1

        self._v2_last_query_us = (time.perf_counter() - t0) * 1e6
        self._v2_total_entity_ops += q_n
        if in_place:
            return hit_n
        return list(_RADIUS_HIT_STRUCT.iter_unpack(out_mv[: hit_n * 16]))

    def step_projectiles_batch(
        self,
        projs: Any,
        dt_q16: int,
        out_hits: Any = None,
        *,
        proj_count: Optional[int] = None,
        max_hits: int = 4096,
    ) -> Tuple[Union[int, List[Tuple[int, int, int, int, int, int]]], int]:
        """Step deterministic Q16.16 batch projectiles with continuous swept collision.

        - If `out_hits` (ProjHitQ16 ctypes array / writable buffer) is provided: writes hits zero-copy in-place and returns `(hit_count, state_hash64)`.
        - If `out_hits is None`: returns `(hits_list, state_hash64)` where each hit is `(proj_id, entity_id, hit_x_q16, hit_y_q16, hit_z_q16, tick)`.
        """
        if self._closed or isinstance(dt_q16, bool):
            return (0 if out_hits is not None else [], 0)
        idt = int(dt_q16)
        if idt < 0:
            return (0 if out_hits is not None else [], 0)

        p_arr, p_n, copied = self._coerce_struct_array(projs, ProjBatch, self._v2_proj_scratch, proj_count, V2_MAX_PROJECTILES)
        in_place = out_hits is not None
        if p_n == 0 or p_arr is None:
            return (0 if in_place else [], self._v2_state_hash)

        if in_place:
            h_arr, cap_hits, _ = self._coerce_struct_array(out_hits, ProjHitQ16, self._v2_phit_scratch, None, 1 << 20)
            cap_hits = min(cap_hits, max(0, int(max_hits))) if max_hits > 0 else cap_hits
        else:
            cap_hits = max(1, min(1 << 20, int(max_hits)))
            h_arr = self._ensure_scratch(self._v2_phit_scratch, ProjHitQ16, cap_hits)

        fn = getattr(self, "_mmr_spatial_step_projectiles_batch", None)
        if self._live and fn is not None:
            out_hash = ctypes.c_uint64(0)
            hit_n = int(fn(p_arr, p_n, idt, h_arr if cap_hits > 0 else None, cap_hits, ctypes.byref(out_hash)))
            if copied:
                self._writeback_seq(projs, p_arr, p_n)
            self._v2_state_hash = int(out_hash.value)
            if in_place:
                return (hit_n, int(out_hash.value))
            mv = memoryview(h_arr).cast("B")[: hit_n * _PROJ_HIT_Q16_STRUCT.size]
            return (list(_PROJ_HIT_Q16_STRUCT.iter_unpack(mv)), int(out_hash.value))

        t0 = time.perf_counter()
        self.tick += 1
        unit_map = self._v2_units
        if unit_map:
            unit_pool = sorted(
                (
                    (int(u.entity_id), int(u.x_q16), int(u.y_q16), max(0, int(u.radius_q16)), int(u.team_mask))
                    for u in unit_map.values()
                    if not (int(u.flags) & UNIT_FLAG_INACTIVE)
                ),
                key=lambda item: item[0],
            )
        else:
            unit_pool = sorted(
                (
                    (int(u.handle_id), to_q16(u.x), to_q16(u.y), max(0, to_q16(u.radius)), int(u.team_mask))
                    for u in self.units.values()
                    if u.active
                ),
                key=lambda item: item[0],
            )
        unit_by_id = {row[0]: row for row in unit_pool}

        order = sorted(range(p_n), key=lambda i: int(p_arr[i].proj_id))
        hit_n = 0
        active_cnt = 0
        out_mv = memoryview(h_arr).cast("B") if h_arr is not None else memoryview(b"")
        pack_into = _PROJ_HIT_Q16_STRUCT.pack_into
        h = _FNV1A_OFFSET

        for idx in order:
            pr = p_arr[idx]
            flags = int(pr.flags)
            if not (flags & PROJ_FLAG_ACTIVE) or (flags & PROJ_FLAG_EXPIRED):
                continue
            active_cnt += 1
            # Homing activates ONLY when PROJ_FLAG_HOMING is set AND target_id != 0
            if (flags & PROJ_FLAG_HOMING) and int(pr.target_id) != 0 and int(pr.speed_q16) > 0:
                tgt = unit_by_id.get(int(pr.target_id))
                if tgt is not None:
                    dx = tgt[1] - int(pr.x_q16)
                    dy = tgt[2] - int(pr.y_q16)
                    d = math.isqrt(dx * dx + dy * dy)
                    if d > 0:
                        spd = int(pr.speed_q16)
                        dvx = (spd * abs(dx)) // d
                        dvy = (spd * abs(dy)) // d
                        pr.vx_q16 = _clamp_i32(-dvx if dx < 0 else dvx)
                        pr.vy_q16 = _clamp_i32(-dvy if dy < 0 else dvy)

            x0, y0 = int(pr.x_q16), int(pr.y_q16)
            pr.vz_q16 = _clamp_i32(int(pr.vz_q16) - _q16_mul_trunc(pr.gravity_q16, idt))
            x1 = _clamp_i32(x0 + _q16_mul_trunc(pr.vx_q16, idt))
            y1 = _clamp_i32(y0 + _q16_mul_trunc(pr.vy_q16, idt))
            z1 = _clamp_i32(int(pr.z_q16) + _q16_mul_trunc(pr.vz_q16, idt))
            pr.x_q16, pr.y_q16, pr.z_q16 = x1, y1, z1
            pr.age_q16 = _clamp_i32(int(pr.age_q16) + idt)

            # Continuous swept-segment vs circle collision in exact integer arithmetic (zero tunneling)
            sx, sy = x1 - x0, y1 - y0
            seg_len_sq = sx * sx + sy * sy
            pr_rad = max(0, int(pr.radius_q16))
            pr_owner = int(pr.owner_id)
            pr_tmask = int(pr.team_mask)
            for eid, ux, uy, ur, umask in unit_pool:
                if eid == pr_owner or (pr_tmask and (umask & pr_tmask) != 0):
                    continue
                lim = pr_rad + ur
                if seg_len_sq == 0:
                    dx, dy = ux - x1, uy - y1
                    hit = (dx * dx + dy * dy) <= lim * lim
                else:
                    dot = (ux - x0) * sx + (uy - y0) * sy
                    if dot <= 0:
                        dx, dy = ux - x0, uy - y0
                        hit = (dx * dx + dy * dy) <= lim * lim
                    elif dot >= seg_len_sq:
                        dx, dy = ux - x1, uy - y1
                        hit = (dx * dx + dy * dy) <= lim * lim
                    else:
                        # Exact perpendicular distance: (cross^2) <= lim^2 * seg_len_sq
                        cross = (ux - x0) * sy - (uy - y0) * sx
                        hit = (cross * cross) <= (lim * lim * seg_len_sq)
                if hit:
                    self.total_hits += 1
                    if hit_n < cap_hits:
                        pack_into(out_mv, hit_n * 24, int(pr.proj_id), eid, x1, y1, z1, self.tick)
                        hit_n += 1
                    h = _fnv64_u32(h, pr.proj_id)
                    h = _fnv64_u32(h, eid)
                    if int(pr.pierce_left) == 0:
                        pr.flags = (int(pr.flags) & ~PROJ_FLAG_ACTIVE) | PROJ_FLAG_EXPIRED
                        break
                    pr.pierce_left = int(pr.pierce_left) - 1

            if (int(pr.flags) & PROJ_FLAG_ACTIVE) and int(pr.lifetime_q16) > 0 and int(pr.age_q16) >= int(pr.lifetime_q16):
                pr.flags = (int(pr.flags) & ~PROJ_FLAG_ACTIVE) | PROJ_FLAG_EXPIRED

            h = _fnv64_u32(h, pr.proj_id)
            h = _fnv64_u32(h, pr.x_q16)
            h = _fnv64_u32(h, pr.y_q16)
            h = _fnv64_u32(h, pr.flags)

        self._v2_active_projectiles = active_cnt
        self._v2_state_hash = h
        self.checksum = _fnv64_u32(self.checksum, h & _U32_MAX)
        self._v2_last_proj_us = (time.perf_counter() - t0) * 1e6
        self._v2_total_entity_ops += active_cnt
        if copied:
            self._writeback_seq(projs, p_arr, p_n)
        if in_place:
            return (hit_n, h)
        return (list(_PROJ_HIT_Q16_STRUCT.iter_unpack(out_mv[: hit_n * 24])), h)

    def export_render_instances(
        self,
        out_instances: Any = None,
        *,
        max_instances: int = V2_MAX_UNITS,
    ) -> Union[int, ctypes.Array]:
        """Strictly read-only one-way render snapshot export (NEVER mutates simulation state/checksum).

        - If `out_instances` (RenderInstance ctypes array / writable buffer) is provided: writes zero-copy and returns exported count.
        - If `out_instances is None`: returns a `RenderInstance[count]` ctypes array snapshot.
        """
        if self._closed:
            return 0 if out_instances is not None else alloc_render_instance_buffer(0)
        in_place = out_instances is not None
        fn = getattr(self, "_mmr_spatial_export_render_instances", None)
        if in_place:
            if isinstance(out_instances, ctypes.Array) and getattr(out_instances, "_type_", None) is RenderInstance:
                cap = min(len(out_instances), max(0, int(max_instances)))
                dst_arr = out_instances
            elif isinstance(out_instances, (bytearray, memoryview)):
                mv = memoryview(out_instances).cast("B")
                if mv.readonly:
                    raise TypeError("out_instances buffer must be writable")
                cap = min(len(mv) // 32, max(0, int(max_instances)))
                dst_arr = (RenderInstance * cap).from_buffer(out_instances)
            else:
                raise TypeError("out_instances must be a RenderInstance ctypes array or writable buffer")
            if cap <= 0:
                return 0
            if self._live and fn is not None:
                return int(fn(dst_arr, cap))
            n = min(cap, self._v2_render_count)
            if n > 0:
                memoryview(dst_arr).cast("B")[: n * 32] = memoryview(self._v2_render_buf)[: n * 32]
            return n

        cap = max(0, min(V2_MAX_UNITS, int(max_instances)))
        if self._live and fn is not None:
            tmp = alloc_render_instance_buffer(cap)
            n = int(fn(tmp, cap))
            if n == cap:
                return tmp
            res = alloc_render_instance_buffer(n)
            if n > 0:
                memoryview(res).cast("B")[: n * 32] = memoryview(tmp).cast("B")[: n * 32]
            return res
        n = min(cap, self._v2_render_count)
        res = alloc_render_instance_buffer(n)
        if n > 0:
            memoryview(res).cast("B")[: n * 32] = memoryview(self._v2_render_buf)[: n * 32]
        return res

    def export_render_instances_32b(
        self,
        out_instances: Any = None,
        max_instances: int = 16384,
        archetype_filter: int = 0xFFFFFFFF,
    ) -> Any:
        """Wave 2 Zero-Copy 32B POD filtered export for mmr_inst_submit_crowd_raw32 (0xFFFFFFFF = all archetypes)."""
        af = int(archetype_filter) & 0xFFFFFFFF
        fn32 = getattr(self, "_mmr_spatial_export_render_instances_32b", None)
        if out_instances is not None:
            if isinstance(out_instances, ctypes.Array):
                mv = memoryview(out_instances).cast("B")
                cap = len(mv) // 32
                ptr = ctypes.cast(out_instances, ctypes.c_void_p)
            elif isinstance(out_instances, (bytearray, memoryview)):
                mv = memoryview(out_instances).cast("B")
                if mv.readonly:
                    raise TypeError("out_instances must be writable")
                cap = len(mv) // 32
                c_buf = (ctypes.c_ubyte * (cap * 32)).from_buffer(mv)
                ptr = ctypes.cast(c_buf, ctypes.c_void_p)
            else:
                raise TypeError("out_instances must be a ctypes Array or writable buffer")
            if cap <= 0:
                return 0
            if self._live and fn32 is not None:
                return int(fn32(ptr, cap, af))
            if af == 0xFFFFFFFF:
                n = min(cap, self._v2_render_count)
                if n > 0:
                    mv[: n * 32] = memoryview(self._v2_render_buf)[: n * 32]
                return n
            # Offline filter by archetype_id recorded on _v2_units in deterministic ascending entity_id order
            matched = 0
            ordered_ids = sorted(self._v2_units.keys())
            for idx, eid in enumerate(ordered_ids):
                if idx >= self._v2_render_count or matched >= cap:
                    break
                u = self._v2_units[eid]
                u_arch = int(u[13]) & 0xFFFFFFFF if isinstance(u, (tuple, list)) and len(u) > 13 else int(getattr(u, "archetype_id", 0)) & 0xFFFFFFFF
                if u_arch == af:
                    mv[matched * 32 : (matched + 1) * 32] = memoryview(self._v2_render_buf)[idx * 32 : (idx + 1) * 32]
                    matched += 1
            return matched

        cap = max(0, min(16384, int(max_instances)))
        tmp = alloc_render_instance_buffer(cap)
        n = int(self.export_render_instances_32b(tmp, max_instances=cap, archetype_filter=af))
        if n == cap:
            return tmp
        res = alloc_render_instance_buffer(n)
        if n > 0:
            memoryview(res).cast("B")[: n * 32] = memoryview(tmp).cast("B")[: n * 32]
        return res

    def get_render_instance_memoryview(self) -> Tuple[memoryview, int, int]:
        """Return strictly read-only zero-copy `(memoryview, count, stride)` of the exported render snapshot."""
        fn = getattr(self, "_mmr_spatial_get_render_instance_buffer", None)
        if self._live and fn is not None:
            ptr = ctypes.c_void_p(0)
            cnt = ctypes.c_uint32(0)
            stride = ctypes.c_uint32(0)
            if fn(ctypes.byref(ptr), ctypes.byref(cnt), ctypes.byref(stride)) and ptr.value and cnt.value > 0:
                total = int(cnt.value) * int(stride.value)
                arr = (ctypes.c_ubyte * total).from_address(int(ptr.value))
                return (memoryview(arr).cast("B").toreadonly(), int(cnt.value), int(stride.value))
            return (memoryview(b""), 0, ctypes.sizeof(RenderInstance))
        n = self._v2_render_count
        return (memoryview(self._v2_render_buf)[: n * 32].toreadonly(), n, ctypes.sizeof(RenderInstance))

    def get_perf_stats(self) -> Dict[str, Any]:
        """Return v2 determinism & throughput performance telemetry."""
        fn_json = getattr(self, "_mmr_spatial_get_perf_stats_json", None)
        if self._live and fn_json is not None:
            buf = ctypes.create_string_buffer(1024)
            n = int(fn_json(buf, 1024))
            if 0 < n < 1024:
                try:
                    return json.loads(buf.value.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    pass
        fn_st = getattr(self, "_mmr_spatial_get_perf_stats", None)
        if self._live and fn_st is not None:
            st = SpatialPerfStats()
            if fn_st(ctypes.byref(st)):
                return {
                    "cpu_has_sse2": int(st.cpu_has_sse2),
                    "simd_enabled": int(st.simd_enabled),
                    "active_v2_units": int(st.active_v2_units),
                    "active_v2_projectiles": int(st.active_v2_projectiles),
                    "grid_cols": int(st.grid_cols),
                    "grid_rows": int(st.grid_rows),
                    "grid_rebuilds": int(st.grid_rebuilds),
                    "tick": int(st.tick),
                    "total_entity_ops": int(st.total_entity_ops),
                    "last_frame_ops": int(st.last_frame_ops),
                    "last_kinematics_us": float(st.last_kinematics_us),
                    "last_query_batch_us": float(st.last_query_batch_us),
                    "last_proj_batch_us": float(st.last_proj_batch_us),
                    "entity_ops_per_sec": float(st.entity_ops_per_sec),
                    "state_hash": int(st.state_hash),
                    "sync_checksum": int(st.sync_checksum),
                }
        frame_us = self._v2_last_kin_us + self._v2_last_query_us + self._v2_last_proj_us
        ops_sec = (self._v2_last_frame_ops * 1e6 / frame_us) if frame_us > 1e-6 else 0.0
        return {
            "cpu_has_sse2": 1,
            "simd_enabled": 1 if self._v2_simd_enabled else 0,
            "active_v2_units": len(self._v2_units),
            "active_v2_projectiles": int(self._v2_active_projectiles),
            "grid_cols": self._grid_cols,
            "grid_rows": self._grid_rows,
            "grid_rebuilds": self._grid_rebuilds,
            "tick": self.tick,
            "total_entity_ops": int(self._v2_total_entity_ops),
            "last_frame_ops": int(self._v2_last_frame_ops),
            "last_kinematics_us": round(self._v2_last_kin_us, 3),
            "last_query_batch_us": round(self._v2_last_query_us, 3),
            "last_proj_batch_us": round(self._v2_last_proj_us, 3),
            "entity_ops_per_sec": round(ops_sec, 1),
            "state_hash": int(self._v2_state_hash),
            "sync_checksum": int(self.checksum),
        }

    def get_stats(self) -> Dict[str, Any]:
        if self._live:
            buf = ctypes.create_string_buffer(512)
            if self._mmr_spatial_get_stats_json(buf, 512) > 0:
                try:
                    return json.loads(buf.value.decode("utf-8"))
                except Exception:
                    pass
        return {
            "active_units": len(self.units),
            "active_projectiles": len(self.projectiles),
            "total_hits": self.total_hits,
            "tick": self.tick,
            "grid_cols": self._grid_cols,
            "grid_rows": self._grid_rows,
            "grid_rebuilds": self._grid_rebuilds,
            "sync_checksum": self.checksum,
        }


def bind_to_backend(backend: Any, *, offline: bool = False) -> SpatialEngineClient:
    client = SpatialEngineClient(offline=offline)
    client.bind_to_backend(backend)
    return client
