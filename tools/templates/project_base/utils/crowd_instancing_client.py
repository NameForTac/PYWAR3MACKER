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


class MmrInstMaterialDesc(ctypes.Structure):
    """Frozen 48-byte POD matching v0.5.0 `mmr_inst_material_desc_t`."""

    _fields_ = [
        ("struct_size", ctypes.c_uint32),
        ("archetype_id", ctypes.c_uint32),
        ("diffuse_tex_id", ctypes.c_uint32),
        ("normal_tex_id", ctypes.c_uint32),
        ("emissive_tex_id", ctypes.c_uint32),
        ("team_mask_mode", ctypes.c_uint32),
        ("roughness", ctypes.c_float),
        ("metallic", ctypes.c_float),
        ("rim_strength", ctypes.c_float),
        ("hdr_emissive_gain", ctypes.c_float),
        ("contact_shadow_radius", ctypes.c_float),
        ("flags", ctypes.c_uint32),
    ]


class MmrInstAnimClipDesc(ctypes.Structure):
    """Frozen 20-byte POD matching v0.5.0 `mmr_inst_anim_clip_desc_t`."""

    _fields_ = [
        ("clip_id", ctypes.c_uint32),
        ("start_frame", ctypes.c_uint32),
        ("frame_count", ctypes.c_uint32),
        ("fps", ctypes.c_float),
        ("loop_flags", ctypes.c_uint32),
    ]


class MmrInstProjStyle(ctypes.Structure):
    """Frozen 28-byte POD matching v0.5.0 `mmr_inst_proj_style_t`."""

    _fields_ = [
        ("tex_id", ctypes.c_uint32),
        ("blend_mode", ctypes.c_uint32),
        ("flipbook_cols", ctypes.c_uint32),
        ("flipbook_rows", ctypes.c_uint32),
        ("stretch_factor", ctypes.c_float),
        ("hdr_intensity", ctypes.c_float),
        ("flags", ctypes.c_uint32),
    ]


class MmrInstScSignature(ctypes.Structure):
    """Frozen 24-byte POD matching v0.5.0 `mmr_inst_sc_signature_t`."""

    _fields_ = [
        ("sig_id", ctypes.c_uint32),
        ("min_verts", ctypes.c_uint32),
        ("max_verts", ctypes.c_uint32),
        ("min_prims", ctypes.c_uint32),
        ("max_prims", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
    ]


assert ctypes.sizeof(MmrInstMaterialDesc) == 48
assert ctypes.sizeof(MmrInstAnimClipDesc) == 20
assert ctypes.sizeof(MmrInstProjStyle) == 28
assert ctypes.sizeof(MmrInstScSignature) == 24

MMR_INST_MAX_TEXTURES = 256
MMR_INST_MAX_TEXTURE_BYTES = 16 * 1024 * 1024
MMR_INST_MAX_TEXTURE_DIM = 4096
MMR_INST_MAX_CLIPS = 16
MMR_INST_MAX_SC_SIGS = 64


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
        self.textures: Dict[int, tuple[str, int, int, int]] = {}
        self.archetype_materials: Dict[int, MmrInstMaterialDesc] = {}
        self.archetype_clips: Dict[int, List[MmrInstAnimClipDesc]] = {}
        self.archetype_lods: Dict[tuple[int, int], tuple[int, int]] = {}
        self.cull_lod_config: tuple[float, float, float, float, bool] = (3000.0, 800.0, 1500.0, 2400.0, True)
        self.proj_styles: Dict[int, MmrInstProjStyle] = {}
        self.short_circuit_sigs: Dict[int, MmrInstScSignature] = {}
        self._next_tex_id: int = 1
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
        self.textures.clear()
        self.archetype_materials.clear()
        self.archetype_clips.clear()
        self.archetype_lods.clear()
        self.proj_styles.clear()
        self.short_circuit_sigs.clear()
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

    def _purge_archetype_caches(self, aid: int) -> None:
        self.archetype_frames.pop(aid, None)
        self.crowd.pop(aid, None)
        self.archetype_materials.pop(aid, None)
        self.archetype_clips.pop(aid, None)
        for key in [k for k in self.archetype_lods if k[0] == aid]:
            self.archetype_lods.pop(key, None)

    def unregister_crowd_archetype(self, archetype_id: int) -> bool:
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        existed = aid in self.archetype_frames
        self._purge_archetype_caches(aid)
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

    def _validate_texture_args(self, tag: str, data: bytes, width: int, height: int) -> Optional[tuple[bytes, bytes, int, int]]:
        if isinstance(width, bool) or isinstance(height, bool) or not isinstance(width, int) or not isinstance(height, int):
            return None
        if width < 0 or height < 0 or width > MMR_INST_MAX_TEXTURE_DIM or height > MMR_INST_MAX_TEXTURE_DIM:
            return None
        if (width > 0 and height == 0) or (height > 0 and width == 0):
            return None
        raw = bytes(data)
        if not raw or len(raw) > MMR_INST_MAX_TEXTURE_BYTES:
            return None
        is_encoded = len(raw) >= 4 and raw[:4] in (b"DDS ", b"\x89PNG", b"BLP1", b"BLP2")
        if width > 0 and height > 0 and not is_encoded and len(raw) != width * height * 4:
            return None
        tag_b = str(tag or "inst_tex").encode("utf-8", errors="ignore")[:63]
        return tag_b, raw, width, height

    def _validate_material_desc(self, desc: MmrInstMaterialDesc) -> bool:
        if not isinstance(desc, MmrInstMaterialDesc):
            return False
        if int(desc.struct_size) not in (0, ctypes.sizeof(MmrInstMaterialDesc)):
            return False
        vals = (
            desc.roughness,
            desc.metallic,
            desc.rim_strength,
            desc.hdr_emissive_gain,
            desc.contact_shadow_radius,
        )
        if any(not math.isfinite(float(v)) or float(v) < 0.0 for v in vals):
            return False
        if (
            desc.roughness > 1.0
            or desc.metallic > 1.0
            or desc.rim_strength > 8.0
            or desc.hdr_emissive_gain > 16.0
            or desc.contact_shadow_radius > 1024.0
        ):
            return False
        return True

    def _validate_clips(self, clips: Sequence[MmrInstAnimClipDesc]) -> Optional[List[MmrInstAnimClipDesc]]:
        if isinstance(clips, (str, bytes, bytearray)):
            return None
        lst = list(clips)
        if not lst or len(lst) > MMR_INST_MAX_CLIPS:
            return None
        out: List[MmrInstAnimClipDesc] = []
        for c in lst:
            if not isinstance(c, MmrInstAnimClipDesc):
                return None
            if int(c.frame_count) == 0 or int(c.start_frame) + int(c.frame_count) > 4096:
                return None
            if not math.isfinite(float(c.fps)) or float(c.fps) <= 0.0 or float(c.fps) > 240.0:
                return None
            out.append(MmrInstAnimClipDesc.from_buffer_copy(c))
        return out

    def register_texture_memory(self, tag: str, data: bytes, width: int = 0, height: int = 0) -> int:
        if self._closed:
            return 0
        parsed = self._validate_texture_args(tag, data, width, height)
        if parsed is None or len(self.textures) >= MMR_INST_MAX_TEXTURES:
            return 0
        tag_b, raw, w, h = parsed
        tid = self._next_tex_id
        self._next_tex_id += 1
        self.textures[tid] = (tag_b.decode("utf-8", errors="ignore"), w, h, len(raw))
        return tid

    def register_texture(self, tag: str, data: bytes, width: int = 0, height: int = 0) -> int:
        return self.register_texture_memory(tag, data, width, height)

    def unregister_texture(self, tex_id: int) -> bool:
        if self._closed:
            return False
        tid = _u32(tex_id, "tex_id")
        if tid == 0:
            return False
        return self.textures.pop(tid, None) is not None

    def set_archetype_material(self, archetype_id: int, desc: MmrInstMaterialDesc) -> bool:
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        if aid not in self.archetype_frames or not self._validate_material_desc(desc):
            return False
        copied = MmrInstMaterialDesc.from_buffer_copy(desc)
        copied.struct_size = 48
        copied.archetype_id = aid
        self.archetype_materials[aid] = copied
        return True

    def set_archetype_clips(self, archetype_id: int, clips: Sequence[MmrInstAnimClipDesc]) -> bool:
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        parsed = self._validate_clips(clips)
        if aid not in self.archetype_frames or parsed is None:
            return False
        self.archetype_clips[aid] = parsed
        return True

    def set_archetype_lod_mesh(
        self,
        archetype_id: int,
        lod_level: int,
        vertices: Sequence[SkinVertex],
        indices: Sequence[int],
    ) -> bool:
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        if isinstance(lod_level, bool) or not isinstance(lod_level, int) or lod_level < 1 or lod_level > 3:
            return False
        if aid not in self.archetype_frames:
            return False
        parsed = self._validate_archetype(aid, vertices, indices, 1, 1, None)
        if parsed is None:
            return False
        _, verts, inds, _, _, _ = parsed
        self.archetype_lods[(aid, lod_level)] = (len(verts), len(inds))
        return True

    def _validate_cull_lod_config(
        self,
        enable_cull: bool,
        lod1_dist: float,
        lod2_dist: float,
        lod3_dist: float,
        max_cull_dist: float,
    ) -> Optional[tuple[float, float, float, float, bool]]:
        if self._closed or not isinstance(enable_cull, bool):
            return None
        try:
            l1 = _finite(lod1_dist, "lod1_dist")
            l2 = _finite(lod2_dist, "lod2_dist")
            l3 = _finite(lod3_dist, "lod3_dist")
            md = _finite(max_cull_dist, "max_cull_dist")
        except (TypeError, ValueError):
            return None
        if md <= 0.0 or l1 <= 0.0 or l1 > l2 or l2 > l3 or l3 > md:
            return None
        return (md, l1, l2, l3, enable_cull)

    def set_cull_lod_config(
        self,
        enable_cull: bool,
        lod1_dist: float,
        lod2_dist: float,
        lod3_dist: float,
        max_cull_dist: float,
    ) -> bool:
        parsed = self._validate_cull_lod_config(enable_cull, lod1_dist, lod2_dist, lod3_dist, max_cull_dist)
        if parsed is None:
            return False
        self.cull_lod_config = parsed
        return True

    def set_projectile_style(self, style: MmrInstProjStyle) -> bool:
        if self._closed or not isinstance(style, MmrInstProjStyle):
            return False
        if int(style.tex_id) == 0 or int(style.flipbook_cols) == 0 or int(style.flipbook_rows) == 0:
            return False
        if not (
            math.isfinite(float(style.stretch_factor))
            and math.isfinite(float(style.hdr_intensity))
        ):
            return False
        if style.stretch_factor <= 0.0 or style.hdr_intensity < 0.0:
            return False
        self.proj_styles[int(style.tex_id)] = MmrInstProjStyle.from_buffer_copy(style)
        return True

    def _validate_short_circuit_sig(self, sig: MmrInstScSignature) -> bool:
        if self._closed or not isinstance(sig, MmrInstScSignature):
            return False
        if (
            int(sig.sig_id) == 0
            or int(sig.max_verts) == 0
            or int(sig.min_verts) > int(sig.max_verts)
            or int(sig.min_prims) > int(sig.max_prims)
        ):
            return False
        if int(sig.sig_id) not in self.short_circuit_sigs and len(self.short_circuit_sigs) >= MMR_INST_MAX_SC_SIGS:
            return False
        return True

    def register_short_circuit_sig(self, sig: MmrInstScSignature) -> bool:
        if not self._validate_short_circuit_sig(sig):
            return False
        self.short_circuit_sigs[int(sig.sig_id)] = MmrInstScSignature.from_buffer_copy(sig)
        return True

    def clear_short_circuit_sigs(self) -> None:
        self.short_circuit_sigs.clear()

    def bake_glb_vat_multi_clip(
        self,
        archetype_id: int,
        glb_bytes: bytes,
        mesh_index: int = 0,
        sample_fps: float = 30.0,
        max_frames_per_clip: int = 60,
        max_clips: int = 16,
    ) -> bool:
        """v0.5.0 multi-clip .glb skeletal animation -> VAT crowd archetype bake."""
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (mesh_index, max_frames_per_clip, max_clips)):
            return False
        if mesh_index < 0 or max_frames_per_clip <= 0 or max_frames_per_clip > 120 or max_clips <= 0 or max_clips > MMR_INST_MAX_CLIPS:
            return False
        raw = bytes(glb_bytes)
        try:
            fps = _finite(sample_fps, "sample_fps")
        except (TypeError, ValueError):
            return False
        if len(raw) < 12 or raw[:4] != b"glTF" or fps <= 0.0 or fps > 240.0:
            return False
        self.archetype_frames[aid] = max_frames_per_clip
        self.crowd.setdefault(aid, [])
        return True

    def mdx_bake_multi_clip_bone_vat(
        self,
        archetype_id: int,
        vertices: Optional[Sequence[SkinVertex]] = None,
        indices: Optional[Sequence[int]] = None,
        bone_count: int = 1,
        frame_count: int = 8,
        bone_matrices: Optional[Sequence[float]] = None,
        clips: Optional[Sequence[MmrInstAnimClipDesc]] = None,
    ) -> bool:
        """Bake multi-clip bone VAT frames via `mmr_mdx_bake_multi_clip_bone_vat`."""
        if self._closed:
            return False
        parsed = self._validate_archetype(archetype_id, vertices, indices, bone_count, frame_count, bone_matrices)
        if parsed is None:
            return False
        aid, _verts, _inds, _bc, fc, _mats = parsed
        parsed_clips: Optional[List[MmrInstAnimClipDesc]] = None
        if clips is not None:
            parsed_clips = self._validate_clips(clips)
            if parsed_clips is None:
                return False
            if any(int(c.start_frame) + int(c.frame_count) > fc for c in parsed_clips):
                return False
        self.archetype_frames[aid] = fc
        self.crowd.setdefault(aid, [])
        if parsed_clips is not None:
            self.archetype_clips[aid] = parsed_clips
        return True

    def bake_multi_clip_bone_vat(
        self,
        archetype_id: int,
        vertices: Optional[Sequence[SkinVertex]] = None,
        indices: Optional[Sequence[int]] = None,
        bone_count: int = 1,
        frame_count: int = 8,
        bone_matrices: Optional[Sequence[float]] = None,
        clips: Optional[Sequence[MmrInstAnimClipDesc]] = None,
    ) -> bool:
        return self.mdx_bake_multi_clip_bone_vat(
            archetype_id, vertices, indices, bone_count, frame_count, bone_matrices, clips
        )

    def _parse_frustum_inputs(
        self,
        bounds_xyzr: Sequence[Sequence[float]],
        frustum_planes: Sequence[float],
    ) -> Optional[tuple[List[float], List[float], int]]:
        if self._closed or isinstance(frustum_planes, (str, bytes, bytearray)):
            return None
        planes = [_finite(p, "frustum_plane") for p in frustum_planes]
        if len(planes) != 24:
            raise ValueError("frustum_planes must contain 24 finite floats")
        bounds = list(bounds_xyzr)
        if len(bounds) > 16384:
            raise ValueError("bounds_xyzr exceeds 16384 items")
        flat_b: List[float] = []
        for b in bounds:
            if len(b) != 4:
                raise ValueError("each bound must be (x, y, z, radius)")
            x, y, z, r = (_finite(b[0], "x"), _finite(b[1], "y"), _finite(b[2], "z"), _finite(b[3], "r"))
            if r < 0.0:
                raise ValueError("radius must be >= 0")
            flat_b.extend((x, y, z, r))
        return planes, flat_b, len(bounds)

    def mdx_batch_frustum_cull(self, bounds_xyzr: Sequence[Sequence[float]], frustum_planes: Sequence[float]) -> List[bool]:
        parsed = self._parse_frustum_inputs(bounds_xyzr, frustum_planes)
        if parsed is None:
            return []
        planes, flat_b, cnt = parsed
        out: List[bool] = []
        for i in range(cnt):
            base = i * 4
            x, y, z, r = flat_b[base], flat_b[base + 1], flat_b[base + 2], flat_b[base + 3]
            vis = True
            for pi in range(6):
                pbase = pi * 4
                if planes[pbase] * x + planes[pbase + 1] * y + planes[pbase + 2] * z + planes[pbase + 3] < -r:
                    vis = False
                    break
            out.append(vis)
        return out

    def _parse_lod_inputs(
        self,
        distances: Sequence[float],
        lod1_dist: float,
        lod2_dist: float,
    ) -> Optional[tuple[List[float], float, float]]:
        if self._closed:
            return None
        l1 = _finite(lod1_dist, "lod1_dist")
        l2 = _finite(lod2_dist, "lod2_dist")
        if l1 <= 0.0 or l2 < l1:
            raise ValueError("invalid LOD distances")
        raw_dists = list(distances)
        if len(raw_dists) > 16384:
            raise ValueError("distances exceeds 16384 items")
        dists: List[float] = []
        for dv in raw_dists:
            d = _finite(dv, "distance")
            if d < 0.0:
                raise ValueError("distance must be >= 0")
            dists.append(d)
        return dists, l1, l2

    def mdx_eval_lod_levels(self, distances: Sequence[float], lod1_dist: float, lod2_dist: float) -> List[int]:
        parsed = self._parse_lod_inputs(distances, lod1_dist, lod2_dist)
        if parsed is None:
            return []
        dists, l1, l2 = parsed
        return [0 if d < l1 else (1 if d < l2 else 2) for d in dists]

    def get_mdx_stats(self) -> Dict[str, Any]:
        return {
            "cull_max_draw_dist": self.cull_lod_config[0],
            "lod1_dist": self.cull_lod_config[1],
            "lod2_dist": self.cull_lod_config[2],
            "lod3_dist": self.cull_lod_config[3],
            "cull_enabled": 1 if self.cull_lod_config[4] else 0,
            "registered_lods": len(self.archetype_lods),
        }

    def mdx_get_stats_json(self) -> Dict[str, Any]:
        return self.get_mdx_stats()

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
                "mmr_inst_register_texture_memory": (
                    ctypes.c_uint32,
                    [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t],
                ),
                "mmr_inst_unregister_texture": (ctypes.c_int, [ctypes.c_uint32]),
                "mmr_inst_set_archetype_material": (
                    ctypes.c_int,
                    [ctypes.POINTER(MmrInstMaterialDesc)],
                ),
                "mmr_inst_set_archetype_clips": (
                    ctypes.c_int,
                    [ctypes.c_uint32, ctypes.POINTER(MmrInstAnimClipDesc), ctypes.c_uint32],
                ),
                "mmr_inst_set_archetype_lod_mesh": (
                    ctypes.c_int,
                    [
                        ctypes.c_uint32,
                        ctypes.c_uint32,
                        ctypes.POINTER(SkinVertex),
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_uint16),
                        ctypes.c_uint32,
                    ],
                ),
                "mmr_inst_set_cull_lod_config": (
                    ctypes.c_int,
                    [ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float],
                ),
                "mmr_inst_set_projectile_style": (ctypes.c_int, [ctypes.POINTER(MmrInstProjStyle)]),
                "mmr_inst_register_short_circuit_sig": (ctypes.c_int, [ctypes.POINTER(MmrInstScSignature)]),
                "mmr_inst_clear_short_circuit_sigs": (None, []),
                "mmr_engine_bake_glb_vat_multi_clip": (
                    ctypes.c_int32,
                    [
                        ctypes.c_uint32,
                        ctypes.c_void_p,
                        ctypes.c_size_t,
                        ctypes.POINTER(ctypes.c_uint32),
                        ctypes.c_uint32,
                        ctypes.c_uint32,
                        ctypes.c_uint32,
                    ],
                ),
                "mmr_inst_bake_glb_vat_multi_clip": (
                    ctypes.c_int,
                    [
                        ctypes.c_uint32,
                        ctypes.c_void_p,
                        ctypes.c_uint32,
                        ctypes.c_uint32,
                        ctypes.c_float,
                        ctypes.c_uint32,
                        ctypes.c_uint32,
                    ],
                ),
                "mmr_mdx_get_merged_mesh_geometry": (
                    ctypes.c_int,
                    [
                        ctypes.c_void_p,
                        ctypes.POINTER(ctypes.c_float),
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_uint32),
                        ctypes.POINTER(ctypes.c_uint32),
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_uint32),
                        ctypes.POINTER(ctypes.c_uint32),
                    ],
                ),
                "mmr_mdx_get_material_textures": (
                    ctypes.c_int,
                    [
                        ctypes.c_void_p,
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_int32),
                        ctypes.POINTER(ctypes.c_int32),
                        ctypes.POINTER(ctypes.c_int32),
                        ctypes.POINTER(ctypes.c_float),
                    ],
                ),
                "mmr_mdx_test_frustum_aabb_batch": (
                    ctypes.c_uint32,
                    [
                        ctypes.POINTER(ctypes.c_float),
                        ctypes.POINTER(ctypes.c_float),
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_uint8),
                    ],
                ),
                "mmr_mdx_cull_and_lod_batch": (
                    ctypes.c_uint32,
                    [
                        ctypes.POINTER(ctypes.c_float),
                        ctypes.POINTER(ctypes.c_float),
                        ctypes.POINTER(ctypes.c_float),
                        ctypes.c_float,
                        ctypes.POINTER(ctypes.c_float),
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_uint8),
                    ],
                ),
                "mmr_mdx_bake_multi_clip_bone_vat": (
                    ctypes.c_int,
                    [
                        ctypes.c_void_p,
                        ctypes.POINTER(ctypes.c_uint32),
                        ctypes.c_uint32,
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_float),
                        ctypes.c_uint32,
                        ctypes.POINTER(ctypes.c_uint32),
                        ctypes.POINTER(ctypes.c_uint32),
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
                self._purge_archetype_caches(aid)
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
                self.crowd[aid] = []
                return 0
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
        try:
            dur = _finite(duration_sec, "duration_sec")
        except (TypeError, ValueError):
            return False
        if vc <= 0 or vc > 65535 or ic <= 0 or (ic % 3) != 0 or fc <= 0 or fc > 120 or dur <= 0.0:
            return False
        if len(base_pos_norm_uv) < vc * 8 or len(baked_frames_xyz) < fc * vc * 3:
            return False
        try:
            for value in base_pos_norm_uv:
                if not math.isfinite(float(value)):
                    return False
            for value in baked_frames_xyz:
                if not math.isfinite(float(value)):
                    return False
            index_values = []
            for value in indices:
                if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value >= vc:
                    return False
                index_values.append(value)
        except (TypeError, ValueError, OverflowError):
            return False
        try:
            base_values = [float(x) for x in base_pos_norm_uv[: vc * 8]]
            frame_values = [float(x) for x in baked_frames_xyz[: fc * vc * 3]]
        except (TypeError, ValueError, OverflowError):
            return False
        total_bytes = (len(base_values) + len(frame_values)) * ctypes.sizeof(ctypes.c_float)
        total_bytes += len(index_values) * ctypes.sizeof(ctypes.c_uint32)
        if total_bytes > 16 * 1024 * 1024:
            return False
        fn = getattr(self, "_mmr_inst_bake_vat_from_frames", None)
        if self._live and fn is not None:
            v_arr = (ctypes.c_float * (vc * 8))(*base_values)
            i_arr = (ctypes.c_uint32 * ic)(*index_values)
            f_arr = (ctypes.c_float * (fc * vc * 3))(*frame_values)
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
        if len(raw) < 12 or len(raw) > 16 * 1024 * 1024 or raw[:4] != b"glTF" or fps <= 0.0 or mf <= 0 or mf > 120:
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

    def register_texture_memory(self, tag: str, data: bytes, width: int = 0, height: int = 0) -> int:
        if self._closed:
            return 0
        parsed = self._validate_texture_args(tag, data, width, height)
        if parsed is None:
            return 0
        tag_b, raw, w, h = parsed
        fn = getattr(self, "_mmr_inst_register_texture_memory", None)
        if self._live and fn is not None:
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            tid = int(fn(tag_b, ctypes.cast(buf, ctypes.c_void_p), len(raw)))
            if tid > 0:
                self.textures[tid] = (tag_b.decode("utf-8", errors="ignore"), w, h, len(raw))
            return tid
        return super().register_texture_memory(tag, raw, w, h)

    def register_texture(self, tag: str, data: bytes, width: int = 0, height: int = 0) -> int:
        return self.register_texture_memory(tag, data, width, height)

    def unregister_texture(self, tex_id: int) -> bool:
        if self._closed:
            return False
        tid = _u32(tex_id, "tex_id")
        if tid == 0:
            return False
        fn = getattr(self, "_mmr_inst_unregister_texture", None)
        if self._live and fn is not None:
            ok = bool(fn(tid))
            if ok:
                self.textures.pop(tid, None)
            return ok
        return super().unregister_texture(tid)

    def set_archetype_material(self, archetype_id: int, desc: MmrInstMaterialDesc) -> bool:
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        if aid not in self.archetype_frames or not self._validate_material_desc(desc):
            return False
        copied = MmrInstMaterialDesc.from_buffer_copy(desc)
        copied.struct_size = 48
        copied.archetype_id = aid
        fn = getattr(self, "_mmr_inst_set_archetype_material", None)
        if self._live and fn is not None:
            ok = bool(fn(ctypes.byref(copied)))
            if ok:
                self.archetype_materials[aid] = copied
            return ok
        return super().set_archetype_material(aid, copied)

    def set_archetype_clips(self, archetype_id: int, clips: Sequence[MmrInstAnimClipDesc]) -> bool:
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        parsed = self._validate_clips(clips)
        if aid not in self.archetype_frames or parsed is None:
            return False
        fn = getattr(self, "_mmr_inst_set_archetype_clips", None)
        if self._live and fn is not None:
            arr = (MmrInstAnimClipDesc * len(parsed))(*parsed)
            ok = bool(fn(aid, arr, len(parsed)))
            if ok:
                self.archetype_clips[aid] = parsed
            return ok
        return super().set_archetype_clips(aid, parsed)

    def set_archetype_lod_mesh(
        self,
        archetype_id: int,
        lod_level: int,
        vertices: Sequence[SkinVertex],
        indices: Sequence[int],
    ) -> bool:
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        if isinstance(lod_level, bool) or not isinstance(lod_level, int) or lod_level < 1 or lod_level > 3:
            return False
        if aid not in self.archetype_frames:
            return False
        parsed = self._validate_archetype(aid, vertices, indices, 1, 1, None)
        if parsed is None:
            return False
        _, verts, inds, _, _, _ = parsed
        fn = getattr(self, "_mmr_inst_set_archetype_lod_mesh", None)
        if self._live and fn is not None:
            v_arr = (SkinVertex * len(verts))(*verts)
            i_arr = (ctypes.c_uint16 * len(inds))(*inds)
            ok = bool(fn(aid, lod_level, v_arr, len(verts), i_arr, len(inds)))
            if ok:
                self.archetype_lods[(aid, lod_level)] = (len(verts), len(inds))
            return ok
        return super().set_archetype_lod_mesh(aid, lod_level, verts, inds)

    def set_cull_lod_config(
        self,
        enable_cull: bool,
        lod1_dist: float,
        lod2_dist: float,
        lod3_dist: float,
        max_cull_dist: float,
    ) -> bool:
        parsed = self._validate_cull_lod_config(enable_cull, lod1_dist, lod2_dist, lod3_dist, max_cull_dist)
        if parsed is None:
            return False
        md, l1, l2, fp, en = parsed
        fn = getattr(self, "_mmr_inst_set_cull_lod_config", None)
        if self._live and fn is not None:
            if not fn(1 if en else 0, l1, l2, fp, md):
                return False
        self.cull_lod_config = parsed
        return True

    def set_projectile_style(self, style: MmrInstProjStyle) -> bool:
        if self._closed or not isinstance(style, MmrInstProjStyle):
            return False
        if int(style.tex_id) == 0 or int(style.flipbook_cols) == 0 or int(style.flipbook_rows) == 0:
            return False
        if not (
            math.isfinite(float(style.stretch_factor))
            and math.isfinite(float(style.hdr_intensity))
        ):
            return False
        if style.stretch_factor <= 0.0 or style.hdr_intensity < 0.0:
            return False
        copied = MmrInstProjStyle.from_buffer_copy(style)
        fn = getattr(self, "_mmr_inst_set_projectile_style", None)
        if self._live and fn is not None:
            ok = bool(fn(ctypes.byref(copied)))
            if ok:
                self.proj_styles[int(copied.tex_id)] = copied
            return ok
        return super().set_projectile_style(copied)

    def register_short_circuit_sig(self, sig: MmrInstScSignature) -> bool:
        if not self._validate_short_circuit_sig(sig):
            return False
        copied = MmrInstScSignature.from_buffer_copy(sig)
        fn = getattr(self, "_mmr_inst_register_short_circuit_sig", None)
        if self._live and fn is not None:
            if not fn(ctypes.byref(copied)):
                return False
        self.short_circuit_sigs[int(copied.sig_id)] = copied
        return True

    def clear_short_circuit_sigs(self) -> None:
        fn = getattr(self, "_mmr_inst_clear_short_circuit_sigs", None)
        if self._live and fn is not None:
            fn()
        super().clear_short_circuit_sigs()

    def bake_glb_vat_multi_clip(
        self,
        archetype_id: int,
        glb_bytes: bytes,
        mesh_index: int = 0,
        sample_fps: float = 30.0,
        max_frames_per_clip: int = 60,
        max_clips: int = 16,
    ) -> bool:
        """v0.5.0 multi-clip .glb skeletal animation -> VAT crowd archetype bake."""
        if self._closed:
            return False
        aid = _u32(archetype_id, "archetype_id")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (mesh_index, max_frames_per_clip, max_clips)):
            return False
        if mesh_index < 0 or max_frames_per_clip <= 0 or max_frames_per_clip > 120 or max_clips <= 0 or max_clips > MMR_INST_MAX_CLIPS:
            return False
        raw = bytes(glb_bytes)
        try:
            fps = _finite(sample_fps, "sample_fps")
        except (TypeError, ValueError):
            return False
        if len(raw) < 12 or raw[:4] != b"glTF" or fps <= 0.0 or fps > 240.0:
            return False
        fn = getattr(self, "_mmr_engine_bake_glb_vat_multi_clip", None) or getattr(
            self, "_mmr_inst_bake_glb_vat_multi_clip", None
        )
        if self._live and fn is not None:
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            clip_indices = (ctypes.c_uint32 * 1)(mesh_index)
            ok = bool(
                fn(
                    aid,
                    ctypes.cast(buf, ctypes.c_void_p),
                    len(raw),
                    clip_indices,
                    1,
                    max_frames_per_clip,
                    max_clips,
                )
            )
            if ok:
                self.archetype_frames[aid] = max_frames_per_clip
                self.crowd.setdefault(aid, [])
            return ok
        return super().bake_glb_vat_multi_clip(aid, raw, mesh_index, fps, max_frames_per_clip, max_clips)

    def mdx_bake_multi_clip_bone_vat(
        self,
        archetype_id: int,
        vertices: Optional[Sequence[SkinVertex]] = None,
        indices: Optional[Sequence[int]] = None,
        bone_count: int = 1,
        frame_count: int = 8,
        bone_matrices: Optional[Sequence[float]] = None,
        clips: Optional[Sequence[MmrInstAnimClipDesc]] = None,
    ) -> bool:
        """Bake multi-clip bone VAT frames via `mmr_mdx_bake_multi_clip_bone_vat`."""
        if self._closed:
            return False
        parsed = self._validate_archetype(archetype_id, vertices, indices, bone_count, frame_count, bone_matrices)
        if parsed is None:
            return False
        aid, verts, inds, bc, fc, mats = parsed
        parsed_clips: Optional[List[MmrInstAnimClipDesc]] = None
        if clips is not None:
            parsed_clips = self._validate_clips(clips)
            if parsed_clips is None:
                return False
            if any(int(c.start_frame) + int(c.frame_count) > fc for c in parsed_clips):
                return False
        fn = getattr(self, "_mmr_mdx_bake_multi_clip_bone_vat", None)
        if self._live and fn is not None:
            clip_values = [int(c.clip_id) for c in parsed_clips] if parsed_clips is not None else [0]
            clip_arr = (ctypes.c_uint32 * len(clip_values))(*clip_values)
            clip_count = len(clip_values)
            max_floats = max(1, clip_count * fc * bc * 12)
            out_arr = (ctypes.c_float * max_floats)()
            out_bone_count = ctypes.c_uint32(0)
            out_total_frames = ctypes.c_uint32(0)
            ok = bool(
                fn(
                    ctypes.c_void_p(aid),
                    clip_arr,
                    clip_count,
                    fc,
                    out_arr,
                    max_floats,
                    ctypes.byref(out_bone_count),
                    ctypes.byref(out_total_frames),
                )
            )
            if ok:
                self.archetype_frames[aid] = int(out_total_frames.value or (fc * clip_count))
                self.crowd.setdefault(aid, [])
                if parsed_clips is not None:
                    self.archetype_clips[aid] = parsed_clips
            return ok
        return super().mdx_bake_multi_clip_bone_vat(aid, verts, inds, bc, fc, mats, parsed_clips)

    def mdx_batch_frustum_cull(self, bounds_xyzr: Sequence[Sequence[float]], frustum_planes: Sequence[float]) -> List[bool]:
        fn = getattr(self, "_mmr_mdx_test_frustum_aabb_batch", None)
        if self._live and fn is not None:
            parsed = self._parse_frustum_inputs(bounds_xyzr, frustum_planes)
            if parsed is None:
                return []
            planes, flat_b, cnt = parsed
            if cnt == 0:
                return []
            aabbs: List[float] = []
            for i in range(cnt):
                x, y, z, r = flat_b[i * 4 : i * 4 + 4]
                aabbs.extend((x - r, y - r, z - r, x + r, y + r, z + r))
            b_arr = (ctypes.c_float * len(aabbs))(*aabbs)
            p_arr = (ctypes.c_float * 24)(*planes)
            out_arr = (ctypes.c_uint8 * cnt)()
            fn(p_arr, b_arr, cnt, out_arr)
            return [bool(out_arr[i]) for i in range(cnt)]
        return super().mdx_batch_frustum_cull(bounds_xyzr, frustum_planes)

    def mdx_eval_lod_levels(self, distances: Sequence[float], lod1_dist: float, lod2_dist: float) -> List[int]:
        return super().mdx_eval_lod_levels(distances, lod1_dist, lod2_dist)

    def get_mdx_stats(self) -> Dict[str, Any]:
        return super().get_mdx_stats()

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
