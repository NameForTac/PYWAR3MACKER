"""Deterministic 2D spatial grid & zero-Handle projectile client (32-bit mmr_engine.dll + 64-bit fallback)."""
from __future__ import annotations

import ctypes
import json
import math
import os
import platform
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

MAX_UNITS = 4096
MAX_PROJECTILES = 2048
MAX_HIT_EVENTS = 8192
GRID_MAX_DIM = 128
_U32_MAX = 0xFFFFFFFF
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
        else:
            self._live = True

    @property
    def is_native(self) -> bool:
        return self._live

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
            return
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

    def shutdown(self) -> None:
        if self._live:
            self._mmr_spatial_shutdown()
        self.units.clear()
        self.projectiles.clear()
        self._proj_hit_sets.clear()
        self._grid.clear()
        self._grid_dirty = False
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
                return memoryview(arr)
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
