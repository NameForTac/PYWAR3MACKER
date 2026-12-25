"""32-bit mmr_engine.dll ctypes CDLL binding for M2-03/M2-04 D3D9Ex SM3 instancing & VAT with 64-bit offline mock."""
from __future__ import annotations

import ctypes
import json
import math
import os
import platform
from typing import Any, Dict, Iterable, List, Optional, Sequence


class SkinVertex(ctypes.Structure):
    _fields_ = [
        ("px", ctypes.c_float),
        ("py", ctypes.c_float),
        ("pz", ctypes.c_float),
        ("nx", ctypes.c_float),
        ("ny", ctypes.c_float),
        ("nz", ctypes.c_float),
        ("u", ctypes.c_float),
        ("v", ctypes.c_float),
        ("bone_idx", ctypes.c_uint16 * 4),
        ("weight", ctypes.c_float * 4),
    ]


class VatArchetypeDesc(ctypes.Structure):
    _fields_ = [
        ("vertices", ctypes.POINTER(SkinVertex)),
        ("vertex_count", ctypes.c_uint32),
        ("indices", ctypes.POINTER(ctypes.c_uint16)),
        ("index_count", ctypes.c_uint32),
        ("bone_count", ctypes.c_uint32),
        ("frame_count", ctypes.c_uint32),
        ("vat_matrices", ctypes.POINTER(ctypes.c_float)),
    ]


class TakeoverPolicy(ctypes.Structure):
    _fields_ = [
        ("shadow_consumers_open", ctypes.c_uint32),
        ("picking_consumers_open", ctypes.c_uint32),
        ("takeover_tier", ctypes.c_uint32),
        ("allow_native_short_circuit", ctypes.c_uint32),
    ]


class CrowdInstance(ctypes.Structure):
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


class ProjectileInstance(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_float),
        ("y", ctypes.c_float),
        ("z", ctypes.c_float),
        ("vx", ctypes.c_float),
        ("vy", ctypes.c_float),
        ("vz", ctypes.c_float),
        ("scale", ctypes.c_float),
        ("color_abgr", ctypes.c_uint32),
    ]


def _finite(v: Any, name: str) -> float:
    if isinstance(v, bool):
        raise TypeError(f"{name} must be numeric")
    try:
        f = float(v)
    except (TypeError, ValueError) as exc:
        raise TypeError(f"{name} must be numeric") from exc
    if not math.isfinite(f):
        raise ValueError(f"{name} must be finite")
    return f


def _u32(v: Any, name: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise TypeError(f"{name} must be int")
    if v < 0 or v > 0xFFFFFFFF:
        raise ValueError(f"{name} out of uint32 range")
    return v


def _default_quad_mesh() -> tuple[List[SkinVertex], List[int]]:
    verts = [
        SkinVertex(0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, (0, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)),
        SkinVertex(1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0, (0, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)),
        SkinVertex(0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0, (0, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)),
    ]
    return verts, [0, 1, 2]


class MockCrowdInstancingClient:
    """Deterministic 64-bit offline mock mirroring mmr_d3d9_instancing.h semantics."""

    def __init__(self) -> None:
        self.policy = TakeoverPolicy(0, 0, 0, 0)
        self.force_legacy = False
        self.archetype_frames: Dict[int, int] = {}
        self.crowd: Dict[int, List[CrowdInstance]] = {}
        self.projectiles: List[ProjectileInstance] = []
        self.match_resets = 0
        self._closed = False

    def reset_match(self) -> None:
        self.crowd.clear()
        self.projectiles.clear()
        self.match_resets += 1

    def shutdown(self) -> None:
        self.crowd.clear()
        self.projectiles.clear()
        self.archetype_frames.clear()
        self._closed = True

    def _validate_archetype(
        self,
        archetype_id: int,
        vertices: Optional[Sequence[SkinVertex]],
        indices: Optional[Sequence[int]],
        bone_count: int,
        frame_count: int,
        vat_matrices: Optional[Sequence[float]],
    ) -> Optional[tuple[int, List[SkinVertex], List[int], int, int, Optional[List[float]]]]:
        aid = _u32(archetype_id, "archetype_id")
        bc = _u32(bone_count, "bone_count")
        fc = _u32(frame_count, "frame_count")
        if bc == 0 or bc > 72 or fc == 0 or fc > 1024:
            return None
        if vertices is None or indices is None:
            verts, inds = _default_quad_mesh()
        else:
            verts = list(vertices)
            raw_inds = list(indices)
            if any(isinstance(i, bool) or not isinstance(i, int) for i in raw_inds):
                return None
            inds = raw_inds
        if not verts or len(verts) > 65535 or not inds or (len(inds) % 3) != 0:
            return None
        if any(i < 0 or i >= len(verts) or i > 0xFFFF for i in inds):
            return None
        for v in verts:
            if not isinstance(v, SkinVertex):
                return None
            if any(not math.isfinite(float(x)) for x in (v.px, v.py, v.pz, v.nx, v.ny, v.nz, v.u, v.v)):
                return None
            if any(not math.isfinite(float(w)) or float(w) < 0.0 for w in v.weight):
                return None
        mats: Optional[List[float]] = None
        if vat_matrices is not None:
            expected = fc * bc * 12
            if len(vat_matrices) != expected:
                return None
            mats = []
            for x in vat_matrices:
                if isinstance(x, bool):
                    return None
                fx = float(x)
                if not math.isfinite(fx):
                    return None
                mats.append(fx)
        return aid, verts, inds, bc, fc, mats

    def register_crowd_archetype(
        self,
        archetype_id: int,
        vertices: Optional[Sequence[SkinVertex]] = None,
        indices: Optional[Sequence[int]] = None,
        bone_count: int = 1,
        frame_count: int = 8,
        vat_matrices: Optional[Sequence[float]] = None,
    ) -> bool:
        if self._closed:
            return False
        parsed = self._validate_archetype(archetype_id, vertices, indices, bone_count, frame_count, vat_matrices)
        if parsed is None:
            return False
        aid, _verts, _inds, _bc, fc, _mats = parsed
        self.archetype_frames[aid] = fc
        self.crowd.setdefault(aid, [])
        return True

    def unregister_crowd_archetype(self, archetype_id: int) -> bool:
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        fn = getattr(self, "_mmr_inst_unregister_crowd_archetype", None)
        if self._live and fn is not None:
            ok = bool(fn(aid))
            if ok:
                self.archetype_frames.pop(aid, None)
                self.crowd.pop(aid, None)
            return ok
        return super().unregister_crowd_archetype(aid)

    def probe_vtf_support(self, device_ptr: int = 0) -> bool:
        return bool(device_ptr)

    def set_takeover_policy(
        self,
        shadow_consumers_open: int = 0,
        picking_consumers_open: int = 0,
        takeover_tier: int = 0,
        allow_native_short_circuit: bool = False,
    ) -> None:
        self.policy = TakeoverPolicy(
            _u32(shadow_consumers_open, "shadow_consumers_open"),
            _u32(picking_consumers_open, "picking_consumers_open"),
            _u32(takeover_tier, "takeover_tier"),
            1 if bool(allow_native_short_circuit) else 0,
        )

    def can_short_circuit_native(self) -> bool:
        return bool(
            self.policy.allow_native_short_circuit
            and self.policy.shadow_consumers_open == 0
            and self.policy.picking_consumers_open == 0
        )

    def set_force_legacy_fallback(self, enabled: bool) -> None:
        if not isinstance(enabled, bool):
            raise TypeError("enabled must be bool")
        self.force_legacy = enabled

    def _parse_projectiles(self, items: Iterable[Any]) -> List[ProjectileInstance]:
        out: List[ProjectileInstance] = []
        for item in items:
            if isinstance(item, ProjectileInstance):
                vals = [item.x, item.y, item.z, item.vx, item.vy, item.vz, item.scale, int(item.color_abgr)]
            elif isinstance(item, (tuple, list)):
                vals = list(item)
            else:
                vals = [getattr(item, n) for n in ("x", "y", "z", "vx", "vy", "vz", "scale", "color_abgr")]
            if len(vals) != 8:
                raise ValueError("projectile requires 8 fields")
            fl = [_finite(v, n) for v, n in zip(vals[:7], ("x", "y", "z", "vx", "vy", "vz", "scale"))]
            if fl[6] < 0.0:
                raise ValueError("scale must be >= 0")
            out.append(ProjectileInstance(*fl, _u32(vals[7], "color_abgr")))
        return out

    def _parse_crowd(self, instances: Iterable[Any]) -> List[CrowdInstance]:
        out: List[CrowdInstance] = []
        for item in instances:
            if isinstance(item, CrowdInstance):
                vals = [item.x, item.y, item.z, item.yaw, item.scale, item.anim_frame, int(item.team_color_abgr), int(item.flags)]
            elif isinstance(item, (tuple, list)):
                vals = list(item)
            else:
                vals = [getattr(item, n) for n in ("x", "y", "z", "yaw", "scale", "anim_frame", "team_color_abgr", "flags")]
            if len(vals) != 8:
                raise ValueError("crowd instance requires 8 fields")
            fl = [_finite(v, n) for v, n in zip(vals[:6], ("x", "y", "z", "yaw", "scale", "anim_frame"))]
            if fl[4] < 0.0:
                raise ValueError("scale must be >= 0")
            out.append(CrowdInstance(*fl, _u32(vals[6], "team_color_abgr"), _u32(vals[7], "flags")))
        return out

    def submit_projectiles(self, items: Iterable[Any]) -> int:
        if self._closed:
            return 0
        out = self._parse_projectiles(items)
        if len(out) > 4096:
            raise ValueError("max 4096 projectiles")
        self.projectiles = out
        return len(out)

    def unregister_crowd_archetype(self, archetype_id: int) -> bool:
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        existed = self.archetype_frames.pop(aid, None) is not None
        self.crowd.pop(aid, None)
        return existed

    def submit_crowd_raw32(self, archetype_id: int, pod32_buf: Any, count: int) -> int:
        if self._closed:
            return 0
        aid = _u32(archetype_id, "archetype_id")
        cnt = int(count)
        if cnt < 0 or cnt > 16384:
            raise ValueError("count must be in [0, 16384]")
        if aid not in self.archetype_frames:
            return 0
        if cnt == 0:
            self.crowd[aid] = []
            return 0
        mv = memoryview(pod32_buf).cast("B")
        if len(mv) < cnt * 32:
            raise ValueError("pod32_buf too small for count * 32 bytes")
        import struct

        out: List[CrowdInstance] = []
        for x, y, z, yaw, scale, anim_frame, col, flags in struct.iter_unpack("<ffffffII", mv[: cnt * 32]):
            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z) and math.isfinite(yaw) and math.isfinite(scale) and math.isfinite(anim_frame)):
                raise ValueError("non-finite float in pod32_buf")
            if scale < 0.0:
                raise ValueError("scale must be >= 0")
            out.append(CrowdInstance(x, y, z, yaw, scale, anim_frame, col, flags))
        self.crowd[aid] = out
        return len(out)

    def register_short_circuit_zone(self, zone_id: int, x: float, y: float, z: float, radius: float) -> bool:
        if self._closed:
            return False
        zid = _u32(zone_id, "zone_id")
        r = _finite(radius, "radius")
        if r <= 0.0:
            return False
        zones = getattr(self, "_short_circuit_zones", None)
        if zones is None:
            zones = {}
            self._short_circuit_zones = zones
        zones[zid] = (_finite(x, "x"), _finite(y, "y"), _finite(z, "z"), r)
        return True

    def clear_short_circuit_zones(self) -> None:
        zones = getattr(self, "_short_circuit_zones", None)
        if zones is not None:
            zones.clear()

    def submit_crowd(self, archetype_id: int, instances: Iterable[Any]) -> int:
        if self._closed:
            return 0
        aid = _u32(archetype_id, "archetype_id")
        out = self._parse_crowd(instances)
        if len(out) > 4096:
            raise ValueError("max 4096 crowd instances")
        if aid not in self.archetype_frames:
            return 0
        self.crowd[aid] = out
        return len(out)

    def get_stats(self) -> Dict[str, Any]:
        non_empty = [(aid, xs) for aid, xs in self.crowd.items() if xs]
        units = sum(len(xs) for _, xs in non_empty)
        proj = len(self.projectiles)
        if not self.force_legacy:
            crowd_dc = len(non_empty)
            active_mode = 1 if units else 0
        else:
            crowd_dc = 0
            for aid, xs in non_empty:
                fc = max(1, self.archetype_frames.get(aid, 8))
                nb = min(16, fc)
                buckets = set()
                for inst in xs:
                    wrapped = math.fmod(math.floor(inst.anim_frame), float(fc))
                    if wrapped < 0.0:
                        wrapped += float(fc)
                    fidx = int(wrapped) % fc
                    buckets.add((fidx * nb) // fc)
                crowd_dc += len(buckets)
            active_mode = 2 if units else 0
        return {
            "vtf_supported": 1,
            "active_mode": active_mode,
            "crowd_instances": units,
            "projectile_instances": proj,
            "draw_calls": crowd_dc + (1 if proj else 0),
            "chunks_created": 0,
            "compiled_shaders": 0,
            "reset_count": 0,
            "short_circuit_allowed": 1 if self.can_short_circuit_native() else 0,
        }


class CrowdInstancingClient(MockCrowdInstancingClient):
    """Live 32-bit mmr_engine.dll binding with transparent 64-bit offline mock fallback."""

    def __init__(self, dll_path: Optional[str] = None, offline: bool = False) -> None:
        super().__init__()
        self._dll: Optional[ctypes.CDLL] = None
        self._live = False
        self._crowd_scratch = None
        self._projectile_scratch = None
        if not offline and platform.architecture()[0] == "32bit":
            if dll_path is None:
                try:
                    from core.m22_native_dll import load_first_native_dll

                    self._dll, _ = load_first_native_dll(
                        ("mmr_engine.dll",),
                        calling_convention="cdecl",
                        required_exports=("mmr_inst_init", "mmr_inst_register_crowd_archetype", "mmr_inst_get_stats_json"),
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
            self._mmr_inst_init()

    def _bind_exports(self) -> None:
        specs = {
            "mmr_inst_init": (ctypes.c_int, []),
            "mmr_inst_shutdown": (None, []),
            "mmr_inst_reset_match": (None, []),
            "mmr_inst_probe_vtf_support": (ctypes.c_int, [ctypes.c_void_p]),
            "mmr_inst_register_crowd_archetype": (ctypes.c_int, [ctypes.c_uint32, ctypes.POINTER(VatArchetypeDesc)]),
            "mmr_inst_set_takeover_policy": (None, [ctypes.POINTER(TakeoverPolicy)]),
            "mmr_inst_can_short_circuit_native": (ctypes.c_int, []),
            "mmr_inst_set_force_legacy_fallback": (None, [ctypes.c_int]),
            "mmr_inst_submit_projectiles": (ctypes.c_int, [ctypes.POINTER(ProjectileInstance), ctypes.c_uint32]),
            "mmr_inst_submit_crowd": (ctypes.c_int, [ctypes.c_uint32, ctypes.POINTER(CrowdInstance), ctypes.c_uint32]),
            "mmr_inst_get_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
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
            # Optional v2/Wave 2 exports (two-tier binding: older DLLs keep working natively)
            opt_specs = {
                "mmr_inst_unregister_crowd_archetype": (ctypes.c_int, [ctypes.c_uint32]),
                "mmr_inst_trim_memory": (ctypes.c_int, [ctypes.c_int]),
                "mmr_inst_submit_crowd_raw32": (ctypes.c_int, [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]),
                "mmr_inst_register_short_circuit_zone": (
                    ctypes.c_int,
                    [ctypes.c_uint32, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float],
                ),
                "mmr_inst_clear_short_circuit_zones": (None, []),
                "mmr_inst_bake_vat_from_frames": (
                    ctypes.c_int,
                    [
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_float),
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_uint32),
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_float),
                        ctypes.c_uint32,
                        ctypes.c_float,
                    ],
                ),
                "mmr_engine_bake_glb_vat_archetype": (
                    ctypes.c_int,
                    [
                        ctypes.c_uint32,
                        ctypes.c_void_p,
                        ctypes.c_uint32,
                        ctypes.c_uint32,
                        ctypes.c_uint32,
                        ctypes.c_float,
                        ctypes.c_uint32,
                    ],
                ),
            }
            for oname, (orest, oargs) in opt_specs.items():
                try:
                    ofn = getattr(self._dll, oname)
                    ofn.restype = orest
                    ofn.argtypes = oargs
                    setattr(self, "_" + oname, ofn)
                except AttributeError:
                    setattr(self, "_" + oname, None)

    @property
    def is_native(self) -> bool:
        return self._live

    def register_crowd_archetype(
        self,
        archetype_id: int,
        vertices: Optional[Sequence[SkinVertex]] = None,
        indices: Optional[Sequence[int]] = None,
        bone_count: int = 1,
        frame_count: int = 8,
        vat_matrices: Optional[Sequence[float]] = None,
    ) -> bool:
        if self._closed:
            return False
        # Strictly validate ALL lengths/ranges BEFORE allocating ctypes arrays or calling native C (HIGH-1).
        parsed = self._validate_archetype(archetype_id, vertices, indices, bone_count, frame_count, vat_matrices)
        if parsed is None:
            return False
        aid, verts, inds, bc, fc, mats = parsed
        if self._live:
            v_arr = (SkinVertex * len(verts))(*verts)
            i_arr = (ctypes.c_uint16 * len(inds))(*inds)
            m_arr = (ctypes.c_float * len(mats))(*mats) if mats is not None else None
            desc = VatArchetypeDesc(v_arr, len(verts), i_arr, len(inds), bc, fc, m_arr)
            if not self._mmr_inst_register_crowd_archetype(aid, ctypes.byref(desc)):
                return False
        self.archetype_frames[aid] = fc
        self.crowd.setdefault(aid, [])
        return True

    def unregister_crowd_archetype(self, archetype_id: int) -> bool:
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        fn = getattr(self, "_mmr_inst_unregister_crowd_archetype", None)
        if self._live and fn is not None:
            ok = bool(fn(aid))
            if ok:
                self.archetype_frames.pop(aid, None)
                self.crowd.pop(aid, None)
            return ok
        return super().unregister_crowd_archetype(aid)

    def probe_vtf_support(self, device_ptr: int = 0) -> bool:
        if self._live:
            if not device_ptr:
                return False
            return bool(self._mmr_inst_probe_vtf_support(ctypes.c_void_p(int(device_ptr))))
        return super().probe_vtf_support(device_ptr)

    def set_takeover_policy(
        self,
        shadow_consumers_open: int = 0,
        picking_consumers_open: int = 0,
        takeover_tier: int = 0,
        allow_native_short_circuit: bool = False,
    ) -> None:
        super().set_takeover_policy(
            shadow_consumers_open, picking_consumers_open, takeover_tier, allow_native_short_circuit
        )
        if self._live:
            self._mmr_inst_set_takeover_policy(ctypes.byref(self.policy))

    def can_short_circuit_native(self) -> bool:
        if self._live:
            return bool(self._mmr_inst_can_short_circuit_native())
        return super().can_short_circuit_native()

    def set_force_legacy_fallback(self, enabled: bool) -> None:
        super().set_force_legacy_fallback(enabled)
        if self._live:
            self._mmr_inst_set_force_legacy_fallback(1 if enabled else 0)

    def submit_projectiles(self, items: Iterable[Any]) -> int:
        if self._closed:
            return 0
        out = self._parse_projectiles(items)
        if len(out) > 4096:
            raise ValueError("max 4096 projectiles")
        if self._live:
            if out:
                if self._projectile_scratch is None or len(self._projectile_scratch) < len(out):
                    self._projectile_scratch = (ProjectileInstance * len(out))()
                arr = self._projectile_scratch
                for i, item in enumerate(out): arr[i] = item
            else:
                arr = None
            if not self._mmr_inst_submit_projectiles(arr, len(out)):
                return 0
        self.projectiles = out
        return len(out)

    def submit_crowd_raw32(self, archetype_id: int, pod32_buf: Any, count: int) -> int:
        if self._closed:
            return 0
        aid = _u32(archetype_id, "archetype_id")
        cnt = int(count)
        if cnt < 0 or cnt > 16384:
            raise ValueError("count must be in [0, 16384]")
        fn = getattr(self, "_mmr_inst_submit_crowd_raw32", None)
        if self._live and fn is not None:
            if cnt == 0:
                ok = int(fn(aid, None, 0))
                if ok:
                    self.crowd[aid] = []
                return 0 if ok else 0
            mv = memoryview(pod32_buf).cast("B")
            if len(mv) < cnt * 32:
                raise ValueError("pod32_buf too small for count * 32 bytes")
            if isinstance(pod32_buf, (ctypes.Array, ctypes._SimpleCData)):
                ptr = ctypes.cast(pod32_buf, ctypes.c_void_p)
            else:
                c_buf = (ctypes.c_ubyte * (cnt * 32)).from_buffer(mv) if not mv.readonly else (ctypes.c_ubyte * (cnt * 32)).from_buffer_copy(mv[: cnt * 32])
                ptr = ctypes.cast(c_buf, ctypes.c_void_p)
            ok = int(fn(aid, ptr, cnt))
            if ok:
                self.archetype_frames.setdefault(aid, 8)
                return cnt
            return 0
        return super().submit_crowd_raw32(aid, pod32_buf, cnt)

    def register_short_circuit_zone(self, zone_id: int, x: float, y: float, z: float, radius: float) -> bool:
        if self._closed:
            return False
        zid = _u32(zone_id, "zone_id")
        fx, fy, fz, fr = _finite(x, "x"), _finite(y, "y"), _finite(z, "z"), _finite(radius, "radius")
        if fr <= 0.0:
            return False
        fn = getattr(self, "_mmr_inst_register_short_circuit_zone", None)
        if self._live and fn is not None:
            ok = bool(fn(zid, fx, fy, fz, fr))
            if ok:
                super().register_short_circuit_zone(zid, fx, fy, fz, fr)
            return ok
        return super().register_short_circuit_zone(zid, fx, fy, fz, fr)

    def clear_short_circuit_zones(self) -> None:
        fn = getattr(self, "_mmr_inst_clear_short_circuit_zones", None)
        if self._live and fn is not None:
            fn()
        super().clear_short_circuit_zones()

    def bake_vat_from_frames(
        self,
        archetype_id: int,
        base_pos_norm_uv: Sequence[float],
        vert_count: int,
        indices: Sequence[int],
        baked_frames_xyz: Sequence[float],
        frame_count: int,
        duration_sec: float = 1.0,
    ) -> bool:
        """Wave 2 @261 direct pre-baked VAT frame registration (<=120 frames, <=16 MiB)."""
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        vc, fc = int(vert_count), int(frame_count)
        ic = len(indices)
        dur = _finite(duration_sec, "duration_sec")
        if vc <= 0 or vc > 65535 or ic <= 0 or (ic % 3) != 0 or fc <= 0 or fc > 120 or dur <= 0.0:
            return False
        if len(base_pos_norm_uv) < vc * 8 or len(baked_frames_xyz) < fc * vc * 3:
            return False
        if fc * vc * 12 > 16 * 1024 * 1024:
            return False
        fn = getattr(self, "_mmr_inst_bake_vat_from_frames", None)
        if self._live and fn is not None:
            v_arr = (ctypes.c_float * (vc * 8))(*[float(x) for x in base_pos_norm_uv[: vc * 8]])
            i_arr = (ctypes.c_uint32 * ic)(*[int(x) & 0xFFFFFFFF for x in indices])
            f_arr = (ctypes.c_float * (fc * vc * 3))(*[float(x) for x in baked_frames_xyz[: fc * vc * 3]])
            ok = bool(fn(aid, v_arr, vc, i_arr, ic, f_arr, fc, dur))
            if ok:
                self.archetype_frames[aid] = fc
                self.crowd.setdefault(aid, [])
            return ok
        self.archetype_frames[aid] = fc
        self.crowd.setdefault(aid, [])
        return True

    def bake_glb_vat_archetype(
        self,
        archetype_id: int,
        glb_bytes: bytes,
        mesh_index: int = 0,
        seq_index: int = 0,
        sample_fps: float = 30.0,
        max_frames: int = 60,
    ) -> bool:
        """Wave 2 @262 one-step .glb skeletal animation -> VAT crowd archetype bake."""
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        raw = bytes(glb_bytes)
        fps = _finite(sample_fps, "sample_fps")
        mf = int(max_frames)
        if len(raw) < 12 or raw[:4] != b"glTF" or fps <= 0.0 or mf <= 0 or mf > 120:
            return False
        fn = getattr(self, "_mmr_engine_bake_glb_vat_archetype", None)
        if self._live and fn is not None:
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            ok = bool(fn(aid, ctypes.cast(buf, ctypes.c_void_p), len(raw), int(mesh_index), int(seq_index), fps, mf))
            if ok:
                self.archetype_frames[aid] = mf
                self.crowd.setdefault(aid, [])
            return ok
        self.archetype_frames[aid] = mf
        self.crowd.setdefault(aid, [])
        return True

    def submit_crowd(self, archetype_id: int, instances: Iterable[Any]) -> int:
        if self._closed:
            return 0
        aid = _u32(archetype_id, "archetype_id")
        out = self._parse_crowd(instances)
        if len(out) > 4096:
            raise ValueError("max 4096 crowd instances")
        if self._live:
            if out:
                if self._crowd_scratch is None or len(self._crowd_scratch) < len(out):
                    self._crowd_scratch = (CrowdInstance * len(out))()
                arr = self._crowd_scratch
                for i, item in enumerate(out): arr[i] = item
            else:
                arr = None
            if not self._mmr_inst_submit_crowd(aid, arr, len(out)):
                return 0
            self.archetype_frames.setdefault(aid, 8)
            self.crowd[aid] = out
            return len(out)
        if aid not in self.archetype_frames:
            return 0
        self.crowd[aid] = out
        return len(out)

    def reset_match(self) -> None:
        super().reset_match()
        if self._live:
            self._mmr_inst_reset_match()

    def shutdown(self) -> None:
        if self._live:
            self._mmr_inst_shutdown()
        super().shutdown()

    def get_stats(self) -> Dict[str, Any]:
        if self._live:
            buf = ctypes.create_string_buffer(512)
            if self._mmr_inst_get_stats_json(buf, 512) > 0:
                try:
                    return json.loads(buf.value.decode("utf-8"))
                except Exception:
                    pass
        return super().get_stats()


_DEFAULT_CROWD: Optional[CrowdInstancingClient] = None


def get_crowd_client(offline: bool = False) -> CrowdInstancingClient:
    global _DEFAULT_CROWD
    if _DEFAULT_CROWD is None:
        _DEFAULT_CROWD = CrowdInstancingClient(offline=offline)
    return _DEFAULT_CROWD
