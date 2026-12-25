"""Live 32-bit mmr_engine.dll CDLL binding and byte-identical 64-bit fallback for mmr_sync_diag.

v2 upgrade adds:
- FPU/MXCSR deterministic tick guard (`enter_det_tick`, `leave_det_tick`, `det_tick_scope`)
- Render-thread isolation watchdog (`set_render_thread_phase`, `is_render_thread_phase`, `assert_sim_thread`)
- Extended root cause codes (`NONE`, `FPU_CW_DRIFT`, `RENDER_THREAD_MUTATION`, `HASH_MISMATCH`, `RNG_DIVERGENCE`)
- Two-tier binding: v1 12 exports required; v2 7 exports optionally bound so older DLLs keep working seamlessly.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import json
import os
import platform
import threading
from collections import deque
from typing import Any, Dict, Iterator, List, Optional

RING_FRAMES = 256
MAX_EVENTS_PER_FRAME = 32
TAG_MAX = 32
_FNV_OFFSET = 0xCBF29CE484222325
_FNV_PRIME = 0x00000100000001B3
_U64_MASK = 0xFFFFFFFFFFFFFFFF
_U32_MASK = 0xFFFFFFFF

MMR_SYNC_MXCSR_CTRL_MASK = 0xFFC0
MMR_SYNC_MXCSR_CANONICAL = 0x1F80
MMR_SYNC_X87_CW_CANONICAL = 0x027F
MMR_SYNC_FPU_DRIFT_X87_CW = 1 << 0
MMR_SYNC_FPU_DRIFT_MXCSR = 1 << 1

MMR_SYNC_CAUSE_NONE = 0
MMR_SYNC_CAUSE_FPU_CW_DRIFT = 1
MMR_SYNC_CAUSE_RENDER_THREAD_MUTATION = 2
MMR_SYNC_CAUSE_HASH_MISMATCH = 3
MMR_SYNC_CAUSE_RNG_DIVERGENCE = 4

_CAUSE_NAMES: Dict[int, str] = {
    MMR_SYNC_CAUSE_NONE: "NONE",
    MMR_SYNC_CAUSE_FPU_CW_DRIFT: "FPU_CW_DRIFT",
    MMR_SYNC_CAUSE_RENDER_THREAD_MUTATION: "RENDER_THREAD_MUTATION",
    MMR_SYNC_CAUSE_HASH_MISMATCH: "HASH_MISMATCH",
    MMR_SYNC_CAUSE_RNG_DIVERGENCE: "RNG_DIVERGENCE",
}


class SyncDiagStatsV1(ctypes.Structure):
    """Frozen 32-byte legacy stats POD matching mmr_sync_diag_stats_t (@168)."""

    _fields_ = [
        ("enabled", ctypes.c_uint32),
        ("frames_recorded", ctypes.c_uint32),
        ("total_events", ctypes.c_uint32),
        ("divergence_detected", ctypes.c_uint32),
        ("first_diverged_tick", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("last_combined_hash64", ctypes.c_uint64),
    ]


class SyncDiagStatsEx(ctypes.Structure):
    """56-byte extended stats POD matching mmr_sync_diag_stats_ex_t (size-handshaked)."""

    _fields_ = [
        ("enabled", ctypes.c_uint32),
        ("frames_recorded", ctypes.c_uint32),
        ("total_events", ctypes.c_uint32),
        ("divergence_detected", ctypes.c_uint32),
        ("first_diverged_tick", ctypes.c_uint32),
        ("root_cause", ctypes.c_uint32),
        ("last_combined_hash64", ctypes.c_uint64),
        ("fpu_cw", ctypes.c_uint32),
        ("mxcsr", ctypes.c_uint32),
        ("fpu_drift_count", ctypes.c_uint32),
        ("render_mutation_violations", ctypes.c_uint32),
        ("root_cause_flags", ctypes.c_uint32),
        ("in_render_phase", ctypes.c_uint32),
    ]


class FpuGuard(ctypes.Structure):
    """Exact 24-byte flat POD matching mmr_fpu_guard_t in mmr_sync_diag.h."""

    _fields_ = [
        ("prev_fpu_cw", ctypes.c_uint32),
        ("prev_mxcsr", ctypes.c_uint32),
        ("active_fpu_cw", ctypes.c_uint32),
        ("active_mxcsr", ctypes.c_uint32),
        ("drift_flags", ctypes.c_uint32),
        ("valid", ctypes.c_uint32),
    ]


def _fnv_bytes(h: int, data: bytes) -> int:
    for b in data:
        h = ((h ^ b) * _FNV_PRIME) & _U64_MASK
    return h


def _u_le(v: int, size: int) -> bytes:
    mask = _U32_MASK if size == 4 else _U64_MASK
    return (int(v) & mask).to_bytes(size, "little", signed=False)


def _sanitize_tag(tag: str) -> str:
    raw = str(tag or "").encode("utf-8", errors="replace")
    nul = raw.find(b"\x00")
    if nul >= 0:
        raw = raw[:nul]
    out = bytearray()
    for b in raw[: TAG_MAX - 1]:
        out.append(b if (0x20 <= b <= 0x7E and b not in (0x22, 0x5C)) else 0x5F)
    return out.decode("ascii")


class SyncDiagClient:
    """Deterministic multiplayer desync ring-buffer & FPU/render-isolation client (32-bit mmr_engine.dll + 64-bit fallback)."""

    def __init__(self, dll_path: Optional[str] = None, offline: bool = False) -> None:
        self._dll: Optional[ctypes.CDLL] = None
        self._live = False
        self._live_v2 = False
        self._closed = False
        self.enabled = True
        self.frames = deque(maxlen=RING_FRAMES)
        self._current: Optional[Dict[str, Any]] = None
        self._total_events = 0
        self.divergence_detected = False
        self.first_diverged_tick = 0
        # v2 offline deterministic parity state
        self._tls = threading.local()
        self._fpu_cw = MMR_SYNC_X87_CW_CANONICAL
        self._mxcsr = MMR_SYNC_MXCSR_CANONICAL
        self._fpu_drift_count = 0
        self._render_mutation_violations = 0
        self._root_cause_code = MMR_SYNC_CAUSE_NONE
        self._root_cause_flags = 0
        self._diag_events: deque = deque(maxlen=64)

        if not offline and platform.architecture()[0] == "32bit":
            if dll_path is None:
                try:
                    from core.m22_native_dll import load_first_native_dll

                    self._dll, _ = load_first_native_dll(
                        ("mmr_engine.dll",),
                        calling_convention="cdecl",
                        required_exports=("mmr_sync_diag_init", "mmr_sync_diag_end_frame"),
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
            self._mmr_sync_diag_init()

    def _bind_exports(self) -> None:
        v1_specs = {
            "mmr_sync_diag_init": (ctypes.c_int, []),
            "mmr_sync_diag_shutdown": (None, []),
            "mmr_sync_diag_reset_match": (None, []),
            "mmr_sync_diag_set_enabled": (None, [ctypes.c_int]),
            "mmr_sync_diag_is_enabled": (ctypes.c_int, []),
            "mmr_sync_diag_begin_frame": (ctypes.c_int, [ctypes.c_uint32, ctypes.c_uint32]),
            "mmr_sync_diag_record_rng": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_sync_diag_record_event": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]),
            "mmr_sync_diag_end_frame": (ctypes.c_uint64, [ctypes.c_uint32, ctypes.c_uint64]),
            "mmr_sync_diag_compare_peer_frame": (ctypes.c_int, [ctypes.c_uint32, ctypes.c_uint64]),
            "mmr_sync_diag_export_snapshot_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int, ctypes.c_uint32]),
            "mmr_sync_diag_get_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
        }
        bound: List[str] = []
        for name, (restype, argtypes) in v1_specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
                bound.append(name)
            except AttributeError:
                pass
        if len(bound) != len(v1_specs):
            for name in bound:
                delattr(self, "_" + name)
            self._live = False
            self._live_v2 = False
            return
        self._live = True

        # Optional v2 exports (additive upgrade; older DLLs continue using v1 natively)
        v2_specs = {
            "mmr_sync_enter_det_tick": (ctypes.c_int, [ctypes.POINTER(FpuGuard)]),
            "mmr_sync_leave_det_tick": (None, [ctypes.POINTER(FpuGuard)]),
            "mmr_sync_set_render_thread_phase": (None, [ctypes.c_int]),
            "mmr_sync_is_render_thread_phase": (ctypes.c_int, []),
            "mmr_sync_assert_sim_thread": (ctypes.c_int, [ctypes.c_char_p]),
            "mmr_sync_diag_root_cause_name": (ctypes.c_char_p, [ctypes.c_uint32]),
            "mmr_sync_diag_compare_peer_frame_ex": (ctypes.c_int, [ctypes.c_uint32, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint32]),
            "mmr_sync_diag_get_stats_ex": (ctypes.c_int, [ctypes.POINTER(SyncDiagStatsEx), ctypes.c_size_t]),
        }
        v2_core_required = {
            "mmr_sync_enter_det_tick",
            "mmr_sync_leave_det_tick",
            "mmr_sync_set_render_thread_phase",
            "mmr_sync_is_render_thread_phase",
            "mmr_sync_assert_sim_thread",
            "mmr_sync_diag_compare_peer_frame_ex",
        }
        v2_bound_names = set()
        for name, (restype, argtypes) in v2_specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
                v2_bound_names.add(name)
            except AttributeError:
                setattr(self, "_" + name, None)
        self._live_v2 = v2_core_required.issubset(v2_bound_names)

    @property
    def is_native(self) -> bool:
        return self._live

    @property
    def has_native_v2(self) -> bool:
        return self._live and self._live_v2

    def _record_cause(self, cause_code: int, op_name: str = "") -> None:
        code = int(cause_code)
        if code != MMR_SYNC_CAUSE_NONE:
            self._root_cause_flags |= 1 << code
            if self._root_cause_code == MMR_SYNC_CAUSE_NONE or code == MMR_SYNC_CAUSE_RENDER_THREAD_MUTATION:
                self._root_cause_code = code
            tick = self._current["tick"] if self._current is not None else (self.frames[-1]["tick"] if self.frames else 0)
            self._diag_events.append({
                "tick": int(tick),
                "cause_code": code,
                "cause": self.root_cause_name(code),
                "tid": threading.get_ident() & _U32_MASK,
                "count": int(self._render_mutation_violations if code == MMR_SYNC_CAUSE_RENDER_THREAD_MUTATION else self._fpu_drift_count),
                "op": _sanitize_tag(op_name),
            })

    def simulate_fpu_drift(self, fpu_cw: int = 0x007F, mxcsr: int = 0x9F80) -> None:
        """Offline test helper: inject simulated D3D9 24-bit x87 / MXCSR FTZ-DAZ drift."""
        self._fpu_cw = int(fpu_cw) & 0xFFFF
        self._mxcsr = int(mxcsr) & 0xFFFF

    def enter_det_tick(self) -> FpuGuard:
        guard = FpuGuard()
        fn = getattr(self, "_mmr_sync_enter_det_tick", None)
        if self._live and fn is not None:
            fn(ctypes.byref(guard))
            return guard
        prev_cw = self._fpu_cw
        prev_mx = self._mxcsr
        drift = 0
        if prev_cw != MMR_SYNC_X87_CW_CANONICAL:
            drift |= MMR_SYNC_FPU_DRIFT_X87_CW
        if (prev_mx & MMR_SYNC_MXCSR_CTRL_MASK) != MMR_SYNC_MXCSR_CANONICAL:
            drift |= MMR_SYNC_FPU_DRIFT_MXCSR
        self._fpu_cw = MMR_SYNC_X87_CW_CANONICAL
        self._mxcsr = MMR_SYNC_MXCSR_CANONICAL
        if drift:
            self._fpu_drift_count += 1
            self._record_cause(MMR_SYNC_CAUSE_FPU_CW_DRIFT, "enter_det_tick")
        guard.prev_fpu_cw = prev_cw
        guard.prev_mxcsr = prev_mx
        guard.active_fpu_cw = self._fpu_cw
        guard.active_mxcsr = self._mxcsr
        guard.drift_flags = drift
        guard.valid = 1
        return guard

    def leave_det_tick(self, guard: Optional[FpuGuard]) -> None:
        if guard is None or not getattr(guard, "valid", 0):
            return
        fn = getattr(self, "_mmr_sync_leave_det_tick", None)
        if self._live and fn is not None:
            fn(ctypes.byref(guard))
            return
        self._fpu_cw = int(guard.prev_fpu_cw) & 0xFFFF
        self._mxcsr = int(guard.prev_mxcsr) & 0xFFFF

    @contextmanager
    def det_tick_scope(self) -> Iterator[FpuGuard]:
        guard = self.enter_det_tick()
        try:
            yield guard
        finally:
            self.leave_det_tick(guard)

    def set_render_thread_phase(self, in_render: bool) -> None:
        flag = 1 if bool(in_render) else 0
        fn = getattr(self, "_mmr_sync_set_render_thread_phase", None)
        if self._live and fn is not None:
            fn(flag)
            return
        self._tls.in_render_phase = bool(flag)

    def is_render_thread_phase(self) -> bool:
        fn = getattr(self, "_mmr_sync_is_render_thread_phase", None)
        if self._live and fn is not None:
            return bool(fn())
        return bool(getattr(self._tls, "in_render_phase", False))

    def assert_sim_thread(self, op_name: str = "") -> bool:
        clean = _sanitize_tag(op_name) if op_name else ""
        fn = getattr(self, "_mmr_sync_assert_sim_thread", None)
        if self._live and fn is not None:
            return bool(fn(clean.encode("ascii") if clean else None))
        if self.is_render_thread_phase():
            self._render_mutation_violations += 1
            self._record_cause(MMR_SYNC_CAUSE_RENDER_THREAD_MUTATION, clean or "sim_write")
            if self._current is not None and len(self._current["events"]) < MAX_EVENTS_PER_FRAME:
                self._current["events"].append({
                    "tick": self._current["tick"],
                    "seq_in_frame": len(self._current["events"]),
                    "arg0": MMR_SYNC_CAUSE_RENDER_THREAD_MUTATION,
                    "arg1": self._render_mutation_violations,
                    "arg2": 0,
                    "tag": "RENDER_THREAD_MUTATION",
                })
            return False
        return True

    def root_cause_name(self, cause_code: int) -> str:
        code = int(cause_code) & _U32_MASK
        fn = getattr(self, "_mmr_sync_diag_root_cause_name", None)
        if self._live and fn is not None:
            raw = fn(code)
            if raw:
                return raw.decode("ascii", errors="replace")
        return _CAUSE_NAMES.get(code, "NONE")

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)
        if self._live:
            self._mmr_sync_diag_set_enabled(1 if self.enabled else 0)
            return
        if not self.enabled:
            self._current = None

    def is_enabled(self) -> bool:
        if self._live:
            return bool(self._mmr_sync_diag_is_enabled())
        return self.enabled and not self._closed

    def reset_match(self) -> None:
        if self._live:
            self._mmr_sync_diag_reset_match()
        self.frames.clear()
        self._current = None
        self._total_events = 0
        self.divergence_detected = False
        self.first_diverged_tick = 0
        self._tls.in_render_phase = False
        self._fpu_cw = MMR_SYNC_X87_CW_CANONICAL
        self._mxcsr = MMR_SYNC_MXCSR_CANONICAL
        self._fpu_drift_count = 0
        self._render_mutation_violations = 0
        self._root_cause_code = MMR_SYNC_CAUSE_NONE
        self._root_cause_flags = 0
        self._diag_events.clear()

    def shutdown(self) -> None:
        if self._live:
            self._mmr_sync_diag_shutdown()
        self.frames.clear()
        self._current = None
        self._total_events = 0
        self.divergence_detected = False
        self.first_diverged_tick = 0
        self._tls.in_render_phase = False
        self._fpu_drift_count = 0
        self._render_mutation_violations = 0
        self._root_cause_code = MMR_SYNC_CAUSE_NONE
        self._root_cause_flags = 0
        self._diag_events.clear()
        self._closed = True

    def begin_frame(self, tick: int, rng_seed: int) -> bool:
        if self._closed or not self.enabled:
            return False
        t = int(tick) & _U32_MASK
        s = int(rng_seed) & _U32_MASK
        if self._live:
            return bool(self._mmr_sync_diag_begin_frame(t, s))
        if self._current is not None:
            return False
        self._current = {
            "tick": t,
            "rng_seed": s,
            "rng_calls": 0,
            "rng_hash64": _FNV_OFFSET,
            "events": [],
        }
        return True

    def record_rng(self, value: int) -> bool:
        if self._closed or not self.enabled:
            return False
        v = int(value) & _U32_MASK
        if self._live:
            return bool(self._mmr_sync_diag_record_rng(v))
        if self._current is None:
            return False
        self._current["rng_calls"] += 1
        self._current["rng_hash64"] = _fnv_bytes(self._current["rng_hash64"], _u_le(v, 4))
        return True

    def record_event(self, tag: str, arg0: int = 0, arg1: int = 0, arg2: int = 0) -> bool:
        if self._closed or not self.enabled:
            return False
        clean = _sanitize_tag(tag)
        a0, a1, a2 = int(arg0) & _U32_MASK, int(arg1) & _U32_MASK, int(arg2) & _U32_MASK
        if self._live:
            return bool(self._mmr_sync_diag_record_event(clean.encode("ascii"), a0, a1, a2))
        if self._current is None or len(self._current["events"]) >= MAX_EVENTS_PER_FRAME:
            return False
        self._current["events"].append({
            "tick": self._current["tick"],
            "seq_in_frame": len(self._current["events"]),
            "arg0": a0,
            "arg1": a1,
            "arg2": a2,
            "tag": clean,
        })
        return True

    def end_frame(self, game_checksum32: int = 0, spatial_checksum64: int = 0) -> int:
        if self._closed or not self.enabled:
            return 0
        gc = int(game_checksum32) & _U32_MASK
        sc = int(spatial_checksum64) & _U64_MASK
        if self._live:
            return int(self._mmr_sync_diag_end_frame(gc, sc))
        if self._current is None:
            return 0
        f = self._current
        f["game_checksum32"] = gc
        f["spatial_checksum64"] = sc
        h = _FNV_OFFSET
        h = _fnv_bytes(h, _u_le(f["tick"], 4))
        h = _fnv_bytes(h, _u_le(f["rng_seed"], 4))
        h = _fnv_bytes(h, _u_le(f["rng_calls"], 4))
        h = _fnv_bytes(h, _u_le(f["rng_hash64"], 8))
        h = _fnv_bytes(h, _u_le(sc, 8))
        h = _fnv_bytes(h, _u_le(gc, 4))
        for e in f["events"]:
            h = _fnv_bytes(h, _u_le(e["tick"], 4))
            h = _fnv_bytes(h, _u_le(e["seq_in_frame"], 4))
            h = _fnv_bytes(h, _u_le(e["arg0"], 4))
            h = _fnv_bytes(h, _u_le(e["arg1"], 4))
            h = _fnv_bytes(h, _u_le(e["arg2"], 4))
            tb = e["tag"].encode("ascii")
            h = _fnv_bytes(h, tb + b"\x00" * (TAG_MAX - len(tb)))
        f["combined_hash64"] = h
        f["fpu_cw"] = int(self._fpu_cw)
        f["mxcsr"] = int(self._mxcsr)
        f["fpu_drift_count"] = int(self._fpu_drift_count)
        f["render_mutation_violations"] = int(self._render_mutation_violations)
        f["root_cause"] = self.root_cause_name(self._root_cause_code)
        self.frames.append(f)
        self._total_events += len(f["events"])
        self._current = None
        return h

    def compare_peer_frame(self, tick: int, peer_combined_hash64: int) -> int:
        t = int(tick) & _U32_MASK
        ph = int(peer_combined_hash64) & _U64_MASK
        if self._live:
            return int(self._mmr_sync_diag_compare_peer_frame(t, ph))
        for f in self.frames:
            if f["tick"] == t:
                if f["combined_hash64"] == ph:
                    return 1
                if not self.divergence_detected or t < self.first_diverged_tick:
                    self.divergence_detected = True
                    self.first_diverged_tick = t
                self._record_cause(MMR_SYNC_CAUSE_HASH_MISMATCH, "compare_peer_frame")
                return 0
        return -1

    def compare_peer_frame_ex(
        self,
        tick: int,
        peer_combined_hash64: int,
        peer_rng_hash64: int = 0,
        peer_rng_calls: int = 0,
    ) -> int:
        t = int(tick) & _U32_MASK
        ph = int(peer_combined_hash64) & _U64_MASK
        prh = int(peer_rng_hash64) & _U64_MASK
        prc = int(peer_rng_calls) & _U32_MASK
        fn = getattr(self, "_mmr_sync_diag_compare_peer_frame_ex", None)
        if self._live and fn is not None:
            return int(fn(t, ph, prh, prc))
        if self._live:
            return self.compare_peer_frame(t, ph)
        for f in self.frames:
            if f["tick"] == t:
                if f["combined_hash64"] == ph and f["rng_hash64"] == prh and f["rng_calls"] == prc:
                    return 1
                if not self.divergence_detected or t < self.first_diverged_tick:
                    self.divergence_detected = True
                    self.first_diverged_tick = t
                cause = (
                    MMR_SYNC_CAUSE_RNG_DIVERGENCE
                    if (f["rng_hash64"] != prh or f["rng_calls"] != prc)
                    else MMR_SYNC_CAUSE_HASH_MISMATCH
                )
                self._record_cause(cause, "compare_peer_frame_ex")
                return 0
        return -1

    def export_snapshot(self, last_n_frames: int = RING_FRAMES) -> str:
        n = max(0, min(RING_FRAMES, int(last_n_frames)))
        if self._live:
            for cap in (262144, 1048576, 2097152):
                buf = ctypes.create_string_buffer(cap)
                written = int(self._mmr_sync_diag_export_snapshot_json(buf, cap, n))
                if written > 0:
                    return buf.value.decode("utf-8")
                if written == 0:
                    break
            return '{"divergence_detected":0,"first_diverged_tick":0,"frames":[]}'
        selected = list(self.frames) if n == 0 else list(self.frames)[-n:]
        return json.dumps(
            {
                "divergence_detected": 1 if self.divergence_detected else 0,
                "first_diverged_tick": self.first_diverged_tick,
                "fpu_cw": int(self._fpu_cw),
                "mxcsr": int(self._mxcsr),
                "fpu_drift_count": int(self._fpu_drift_count),
                "render_mutation_violations": int(self._render_mutation_violations),
                "root_cause_code": int(self._root_cause_code),
                "root_cause": self.root_cause_name(self._root_cause_code),
                "root_cause_flags": int(self._root_cause_flags),
                "diag_events": list(self._diag_events),
                "frames": selected,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )

    def get_stats_ex(self) -> SyncDiagStatsEx:
        out = SyncDiagStatsEx()
        fn = getattr(self, "_mmr_sync_diag_get_stats_ex", None)
        if self._live and fn is not None:
            if fn(ctypes.byref(out), ctypes.sizeof(SyncDiagStatsEx)):
                return out
        st = self.get_stats()
        out.enabled = int(st.get("enabled", 0))
        out.frames_recorded = int(st.get("frames_recorded", 0))
        out.total_events = int(st.get("total_events", 0))
        out.divergence_detected = int(st.get("divergence_detected", 0))
        out.first_diverged_tick = int(st.get("first_diverged_tick", 0))
        out.root_cause = int(st.get("root_cause_code", self._root_cause_code))
        out.last_combined_hash64 = int(st.get("last_combined_hash64", 0)) & _U64_MASK
        out.fpu_cw = int(st.get("fpu_cw", self._fpu_cw)) & _U32_MASK
        out.mxcsr = int(st.get("mxcsr", self._mxcsr)) & _U32_MASK
        out.fpu_drift_count = int(st.get("fpu_drift_count", self._fpu_drift_count)) & _U32_MASK
        out.render_mutation_violations = int(st.get("render_mutation_violations", self._render_mutation_violations)) & _U32_MASK
        out.root_cause_flags = int(st.get("root_cause_flags", self._root_cause_flags)) & _U32_MASK
        out.in_render_phase = 1 if self.is_render_thread_phase() else 0
        return out

    def get_stats(self) -> Dict[str, Any]:
        if self._live:
            buf = ctypes.create_string_buffer(1024)
            if self._mmr_sync_diag_get_stats_json(buf, 1024) > 0:
                try:
                    return json.loads(buf.value.decode("utf-8"))
                except Exception:
                    pass
        return {
            "enabled": 1 if self.is_enabled() else 0,
            "frames_recorded": len(self.frames),
            "total_events": int(self._total_events),
            "divergence_detected": 1 if self.divergence_detected else 0,
            "first_diverged_tick": self.first_diverged_tick,
            "last_combined_hash64": self.frames[-1]["combined_hash64"] if self.frames else 0,
            "fpu_cw": int(self._fpu_cw),
            "mxcsr": int(self._mxcsr),
            "fpu_drift_count": int(self._fpu_drift_count),
            "render_mutation_violations": int(self._render_mutation_violations),
            "root_cause_code": int(self._root_cause_code),
            "root_cause": self.root_cause_name(self._root_cause_code),
            "root_cause_flags": int(self._root_cause_flags),
        }
