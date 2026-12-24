"""Live 32-bit mmr_engine.dll CDLL binding and byte-identical 64-bit fallback for mmr_sync_diag."""
from __future__ import annotations

import ctypes
import json
import os
import platform
from typing import Any, Dict, List, Optional

RING_FRAMES = 256
MAX_EVENTS_PER_FRAME = 32
TAG_MAX = 32
_FNV_OFFSET = 0xCBF29CE484222325
_FNV_PRIME = 0x00000100000001B3
_U64_MASK = 0xFFFFFFFFFFFFFFFF
_U32_MASK = 0xFFFFFFFF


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
    """Deterministic multiplayer desync ring-buffer client (32-bit mmr_engine.dll + 64-bit fallback)."""

    def __init__(self, dll_path: Optional[str] = None, offline: bool = False) -> None:
        self._dll: Optional[ctypes.CDLL] = None
        self._live = False
        self._closed = False
        self.enabled = True
        self.frames: List[Dict[str, Any]] = []
        self._current: Optional[Dict[str, Any]] = None
        self._total_events = 0
        self.divergence_detected = False
        self.first_diverged_tick = 0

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
        specs = {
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
        for name, (restype, argtypes) in specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
                bound.append(name)
            except AttributeError:
                pass
        if len(bound) != len(specs):
            for name in bound:
                delattr(self, "_" + name)
            self._live = False
        else:
            self._live = True

    @property
    def is_native(self) -> bool:
        return self._live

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

    def shutdown(self) -> None:
        if self._live:
            self._mmr_sync_diag_shutdown()
        self.frames.clear()
        self._current = None
        self._total_events = 0
        self.divergence_detected = False
        self.first_diverged_tick = 0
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
        self.frames.append(f)
        if len(self.frames) > RING_FRAMES:
            self.frames = self.frames[-RING_FRAMES:]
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
        selected = self.frames if n == 0 else self.frames[-n:]
        return json.dumps(
            {
                "divergence_detected": 1 if self.divergence_detected else 0,
                "first_diverged_tick": self.first_diverged_tick,
                "frames": selected,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )

    def get_stats(self) -> Dict[str, Any]:
        if self._live:
            buf = ctypes.create_string_buffer(512)
            if self._mmr_sync_diag_get_stats_json(buf, 512) > 0:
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
        }
