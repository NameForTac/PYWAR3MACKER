"""32-bit ctypes CDLL binding for mmr_engine.dll M1-05 miniaudio exports with full offline mock."""
from __future__ import annotations

import ctypes
import json
import math
import os
import platform
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

BUS_MASTER  = 0
BUS_BGM     = 1
BUS_SFX     = 2
BUS_VOICE   = 3
BUS_AMBIENT = 4
BUS_COUNT   = 5

MMR_AUDIO_DEVICE_LIVE            = 0
MMR_AUDIO_DEVICE_NULL            = 1
MMR_AUDIO_DEVICE_SIMULATE_NO_DEV = 2

MMR_AUDIO_STREAM_BGM_THRESHOLD   = 1024 * 1024
MMR_AUDIO_STREAM_RESIDENT_CAP    = 256 * 1024

MMR_AUDIO_ROLLOFF_LINEAR         = 0
MMR_AUDIO_ROLLOFF_INVERSE        = 1
MMR_AUDIO_ROLLOFF_EXPONENTIAL    = 2


@dataclass
class AudioStats:
    active_voices: int = 0
    bgm_voices: int = 0
    using_null_device: int = 1
    bus_gain: List[float] = field(default_factory=lambda: [1.0] * BUS_COUNT)
    mixed_frames: int = 0
    vfs_read_bytes: int = 0
    vfs_open_handles: int = 0


class _CStats(ctypes.Structure):
    _fields_ = [
        ("active_voices", ctypes.c_uint32),
        ("bgm_voices", ctypes.c_uint32),
        ("using_null_device", ctypes.c_uint32),
        ("bus_gain", ctypes.c_float * BUS_COUNT),
        ("mixed_frames", ctypes.c_uint64),
        ("vfs_read_bytes", ctypes.c_uint64),
        ("vfs_open_handles", ctypes.c_uint32),
    ]


class MockAudioClient:
    def __init__(self) -> None:
        self._next_id = 1
        self._voices: Dict[int, str] = {}
        self._bgm_id: Optional[int] = None
        self._gains = [1.0] * BUS_COUNT
        self._mutes = [False] * BUS_COUNT
        self._lowpass = [0.0] * BUS_COUNT
        self._ring_enqueued = 0
        self._reset_count = 0
        self._rolloff_model = MMR_AUDIO_ROLLOFF_LINEAR
        self._rolloff_factor = 1.0
        self._pan_spread = 1.0

    def play_bgm(self, path: str, fade_in_ms: int = 0, loop_start_ms: int = 0, loop_end_ms: int = 0) -> int:
        if not path:
            return -1
        if self._bgm_id is not None:
            self._voices.pop(self._bgm_id, None)
        vid = self._next_id
        self._next_id += 1
        self._bgm_id = vid
        self._voices[vid] = path
        self._ring_enqueued += 1
        return 0

    def stop_bgm(self, fade_out_ms: int = 0) -> None:
        self._ring_enqueued += 1
        if self._bgm_id is not None:
            self._voices.pop(self._bgm_id, None)
            self._bgm_id = None

    def play_2d(
        self,
        bus: int,
        path: str,
        volume: float = 1.0,
        pitch_min: float = 1.0,
        pitch_max: float = 1.0,
        loop: bool = False,
    ) -> int:
        if not (0 <= int(bus) < BUS_COUNT) or not path:
            return 0
        vid = self._next_id
        self._next_id += 1
        self._voices[vid] = path
        self._ring_enqueued += 1
        return vid

    def play_3d(
        self,
        bus: int,
        path: str,
        x: float,
        y: float,
        z: float,
        min_dist: float,
        max_dist: float,
        volume: float = 1.0,
        pitch_min: float = 1.0,
        pitch_max: float = 1.0,
        enable_distance_lpf: bool = False,
    ) -> int:
        return self.play_2d(bus, path, volume, pitch_min, pitch_max, False)

    def set_listener(
        self,
        x: float, y: float, z: float,
        fx: float, fy: float, fz: float,
        ux: float, uy: float, uz: float,
    ) -> int:
        return 0

    def set_bus_volume(self, bus: int, volume: float) -> int:
        b = int(bus)
        if not (0 <= b < BUS_COUNT):
            return -1
        fv = float(volume)
        self._gains[b] = max(0.0, min(4.0, fv)) if math.isfinite(fv) else 0.0
        return 0

    def get_bus_volume(self, bus: int) -> float:
        b = int(bus)
        return self._gains[b] if 0 <= b < BUS_COUNT else 0.0

    def set_bus_mute(self, bus: int, muted: bool) -> int:
        b = int(bus)
        if not (0 <= b < BUS_COUNT):
            return -1
        self._mutes[b] = bool(muted)
        return 0

    def set_bus_lowpass(self, bus: int, cutoff_hz: float) -> int:
        b = int(bus)
        if not (0 <= b < BUS_COUNT):
            return -1
        fv = float(cutoff_hz)
        self._lowpass[b] = max(20.0, min(22000.0, fv)) if math.isfinite(fv) and fv > 0.0 else 0.0
        return 0

    def stop_voice(self, voice_id: int) -> int:
        vid = int(voice_id)
        if vid not in self._voices:
            return -1
        self._voices.pop(vid, None)
        if self._bgm_id == vid:
            self._bgm_id = None
        return 0

    def reset_match(self) -> None:
        self._voices.clear()
        self._bgm_id = None
        self._reset_count += 1
        self._rolloff_model = MMR_AUDIO_ROLLOFF_LINEAR

    def set_3d_config(self, model: int = MMR_AUDIO_ROLLOFF_LINEAR, rolloff_factor: float = 1.0, pan_spread: float = 1.0) -> int:
        m = int(model)
        if m not in (MMR_AUDIO_ROLLOFF_LINEAR, MMR_AUDIO_ROLLOFF_INVERSE, MMR_AUDIO_ROLLOFF_EXPONENTIAL):
            return -1
        rf = float(rolloff_factor)
        ps = float(pan_spread)
        self._rolloff_model = m
        self._rolloff_factor = max(0.1, min(8.0, rf)) if math.isfinite(rf) else 1.0
        self._pan_spread = max(0.0, min(1.0, ps)) if math.isfinite(ps) else 1.0
        return 0

    def set_voice_position(self, voice_id: int, x: float, y: float, z: float) -> int:
        vid = int(voice_id)
        return 0 if vid > 0 else -1

    def get_diag(self) -> Dict[str, Any]:
        return {
            "initialized": True,
            "backend": "null",
            "using_null_device": True,
            "device_lost": False,
            "sample_rate": 48000,
            "max_voices": 64,
            "active_voices": len(self._voices),
            "bgm_voices": 1 if self._bgm_id is not None else 0,
            "vfs_open_handles": 0,
            "ring_capacity": 256,
            "ring_pending": 0,
            "ring_enqueued": int(self._ring_enqueued),
            "ring_drops": 0,
            "device_restarts": 0,
            "reset_count": int(self._reset_count),
            "decode_errors": 0,
            "mixed_frames": 0,
            "pressure_level": 0,
            "hard_cap_bytes": 32 * 1024 * 1024,
            "budget_bytes": 32 * 1024 * 1024,
            "active_mem_bytes": 0,
            "cache_bytes": 0,
            "cache_entries": 0,
            "cache_hits": 0,
            "trim_calls": 0,
            "trim_reclaimed_bytes": 0,
            "budget_rejects": 0,
            "streaming_bgm_voices": 0,
            "streaming_bgm_resident_bytes": 0,
            "streaming_bgm_refills": 0,
            "spatial_rolloff_model": int(self._rolloff_model),
        }

    def get_stats(self) -> AudioStats:
        return AudioStats(
            active_voices=len(self._voices),
            bgm_voices=1 if self._bgm_id is not None else 0,
            using_null_device=1,
            bus_gain=list(self._gains),
            mixed_frames=0,
            vfs_read_bytes=0,
            vfs_open_handles=0,
        )


class AudioClient:
    """Live 32-bit __cdecl (CDLL) wrapper for mmr_engine.dll with offline 64-bit mock fallback."""

    def __init__(self, dll_path: Optional[str] = None, force_mock: bool = False) -> None:
        self._mock = bool(force_mock) or platform.architecture()[0] != "32bit"
        self._dll: Optional[ctypes.CDLL] = None
        self._impl = MockAudioClient()
        if not self._mock:
            if dll_path is None:
                try:
                    from core.m22_native_dll import load_first_native_dll

                    dll, _ = load_first_native_dll(
                        ("mmr_engine.dll",),
                        calling_convention="cdecl",
                        required_exports=("mmr_audio_play_2d", "mmr_audio_get_stats"),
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
            if self._dll is not None:
                self._bind_exports()
            else:
                self._mock = True

    def _bind_exports(self) -> None:
        if self._dll is None:
            return
        specs = {
            "mmr_audio_set_bus_volume": (ctypes.c_int, [ctypes.c_int, ctypes.c_float]),
            "mmr_audio_get_bus_volume": (ctypes.c_float, [ctypes.c_int]),
            "mmr_audio_set_bus_mute": (ctypes.c_int, [ctypes.c_int, ctypes.c_int]),
            "mmr_audio_set_bus_lowpass": (ctypes.c_int, [ctypes.c_int, ctypes.c_float]),
            "mmr_audio_bgm_play": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]),
            "mmr_audio_bgm_stop": (None, [ctypes.c_uint32]),
            "mmr_audio_play_2d": (ctypes.c_uint32, [ctypes.c_int, ctypes.c_char_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_int]),
            "mmr_audio_set_listener": (ctypes.c_int, [ctypes.c_float] * 9),
            "mmr_audio_play_3d": (ctypes.c_uint32, [ctypes.c_int, ctypes.c_char_p, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_int]),
            "mmr_audio_stop_voice": (ctypes.c_int, [ctypes.c_uint32]),
            "mmr_audio_reset_match": (None, []),
            "mmr_audio_get_stats": (None, [ctypes.POINTER(_CStats)]),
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
                pass
        if bound != len(specs):
            # All-or-nothing binding: avoid split live/mock state on partial exports.
            self._mock = True
        if not self._mock:
            opt_specs = {
                "mmr_audio_get_diag_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
                "mmr_audio_set_3d_config": (ctypes.c_int, [ctypes.c_int, ctypes.c_float, ctypes.c_float]),
                "mmr_audio_set_voice_position": (ctypes.c_int, [ctypes.c_uint32, ctypes.c_float, ctypes.c_float, ctypes.c_float]),
            }
            for oname, (orest, oargs) in opt_specs.items():
                try:
                    ofn = getattr(self._dll, oname)
                    ofn.restype = orest
                    ofn.argtypes = oargs
                    setattr(self, "_" + oname, ofn)
                except AttributeError:
                    setattr(self, "_" + oname, None)
            try:
                fn = getattr(self._dll, "mmr_audio_init")
                fn.restype = ctypes.c_int
                fn.argtypes = [ctypes.c_void_p]
                self._mmr_audio_init = fn
                if fn(None) != 0:
                    self._mock = True
            except AttributeError:
                pass

    @property
    def is_native(self) -> bool:
        return not self._mock and self._dll is not None

    @staticmethod
    def _encode_path(path: str) -> Optional[bytes]:
        if not isinstance(path, str) or not path or "\x00" in path:
            return None
        return path.encode("utf-8")

    @staticmethod
    def _u32_clamped(val: int) -> int:
        iv = int(val)
        if iv < 0:
            return 0
        return min(iv, 0xFFFFFFFF)

    def play_bgm(self, path: str, fade_in_ms: int = 0, loop_start_ms: int = 0, loop_end_ms: int = 0) -> int:
        raw = self._encode_path(path)
        if raw is None:
            return -1
        fi, ls, le = self._u32_clamped(fade_in_ms), self._u32_clamped(loop_start_ms), self._u32_clamped(loop_end_ms)
        if self._mock:
            return self._impl.play_bgm(path, fi, ls, le)
        return int(self._mmr_audio_bgm_play(raw, fi, ls, le))

    def stop_bgm(self, fade_out_ms: int = 0) -> None:
        fo = self._u32_clamped(fade_out_ms)
        if self._mock:
            self._impl.stop_bgm(fo)
            return
        self._mmr_audio_bgm_stop(fo)

    def play_2d(
        self, bus: int, path: str, volume: float = 1.0,
        pitch_min: float = 1.0, pitch_max: float = 1.0, loop: bool = False,
    ) -> int:
        raw = self._encode_path(path)
        if raw is None:
            return 0
        if self._mock:
            return self._impl.play_2d(bus, path, volume, pitch_min, pitch_max, loop)
        return int(self._mmr_audio_play_2d(int(bus), raw, float(volume), float(pitch_min), float(pitch_max), int(bool(loop))))

    def play_3d(
        self, bus: int, path: str, x: float, y: float, z: float,
        min_dist: float, max_dist: float, volume: float = 1.0,
        pitch_min: float = 1.0, pitch_max: float = 1.0, enable_distance_lpf: bool = False,
    ) -> int:
        raw = self._encode_path(path)
        if raw is None:
            return 0
        if self._mock:
            return self._impl.play_3d(bus, path, x, y, z, min_dist, max_dist, volume, pitch_min, pitch_max, enable_distance_lpf)
        return int(self._mmr_audio_play_3d(
            int(bus), raw, float(x), float(y), float(z),
            float(min_dist), float(max_dist), float(volume),
            float(pitch_min), float(pitch_max), int(bool(enable_distance_lpf)),
        ))

    def set_listener(
        self, x: float, y: float, z: float,
        fx: float, fy: float, fz: float,
        ux: float, uy: float, uz: float,
    ) -> int:
        if self._mock:
            return self._impl.set_listener(x, y, z, fx, fy, fz, ux, uy, uz)
        return int(self._mmr_audio_set_listener(float(x), float(y), float(z), float(fx), float(fy), float(fz), float(ux), float(uy), float(uz)))

    def set_bus_volume(self, bus: int, volume: float) -> int:
        if self._mock:
            return self._impl.set_bus_volume(bus, volume)
        return int(self._mmr_audio_set_bus_volume(int(bus), float(volume)))

    def get_bus_volume(self, bus: int) -> float:
        if self._mock:
            return self._impl.get_bus_volume(bus)
        return float(self._mmr_audio_get_bus_volume(int(bus)))

    def set_bus_mute(self, bus: int, muted: bool) -> int:
        if self._mock:
            return self._impl.set_bus_mute(bus, muted)
        return int(self._mmr_audio_set_bus_mute(int(bus), int(bool(muted))))

    def set_bus_lowpass(self, bus: int, cutoff_hz: float) -> int:
        if self._mock:
            return self._impl.set_bus_lowpass(bus, cutoff_hz)
        return int(self._mmr_audio_set_bus_lowpass(int(bus), float(cutoff_hz)))

    def stop_voice(self, voice_id: int) -> int:
        vid = self._u32_clamped(voice_id)
        if vid == 0:
            return -1
        if self._mock:
            return self._impl.stop_voice(vid)
        return int(self._mmr_audio_stop_voice(vid))

    def reset_match(self) -> None:
        if self._mock:
            self._impl.reset_match()
            return
        self._mmr_audio_reset_match()

    def set_3d_config(self, model: int = MMR_AUDIO_ROLLOFF_LINEAR, rolloff_factor: float = 1.0, pan_spread: float = 1.0) -> int:
        fn = getattr(self, "_mmr_audio_set_3d_config", None)
        if not self._mock and fn is not None:
            return int(fn(int(model), float(rolloff_factor), float(pan_spread)))
        return self._impl.set_3d_config(model, rolloff_factor, pan_spread)

    def set_voice_position(self, voice_id: int, x: float, y: float, z: float) -> int:
        vid = self._u32_clamped(voice_id)
        if vid == 0:
            return -1
        fn = getattr(self, "_mmr_audio_set_voice_position", None)
        if not self._mock and fn is not None:
            return int(fn(vid, float(x), float(y), float(z)))
        return self._impl.set_voice_position(vid, x, y, z)

    def get_diag(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_audio_get_diag_json", None)
        if not self._mock and fn is not None:
            for cap in (2048, 4096):
                buf = ctypes.create_string_buffer(cap)
                n = int(fn(buf, cap))
                if 0 < n < cap:
                    try:
                        return json.loads(buf.value.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        break
                if n == 0:
                    break
        if not self._mock:
            st = self.get_stats()
            return {
                "initialized": True,
                "backend": "null" if st.using_null_device else "live",
                "using_null_device": bool(st.using_null_device),
                "device_lost": False,
                "sample_rate": 48000,
                "max_voices": 64,
                "active_voices": st.active_voices,
                "bgm_voices": st.bgm_voices,
                "vfs_open_handles": st.vfs_open_handles,
                "ring_capacity": 256,
                "ring_pending": 0,
                "ring_enqueued": 0,
                "ring_drops": 0,
                "device_restarts": 0,
                "reset_count": 0,
                "decode_errors": 0,
                "mixed_frames": st.mixed_frames,
            }
        return self._impl.get_diag()

    def get_stats(self) -> AudioStats:
        if self._mock:
            return self._impl.get_stats()
        s = _CStats()
        self._mmr_audio_get_stats(ctypes.byref(s))
        return AudioStats(
            active_voices=int(s.active_voices),
            bgm_voices=int(s.bgm_voices),
            using_null_device=int(s.using_null_device),
            bus_gain=[float(x) for x in s.bus_gain],
            mixed_frames=int(s.mixed_frames),
            vfs_read_bytes=int(s.vfs_read_bytes),
            vfs_open_handles=int(s.vfs_open_handles),
        )


_DEFAULT_AUDIO: Optional[AudioClient] = None


def create_audio_client(dll_path: Optional[str] = None, force_mock: bool = False) -> AudioClient:
    return AudioClient(dll_path=dll_path, force_mock=force_mock)


def get_audio_client(force_mock: bool = False) -> AudioClient:
    global _DEFAULT_AUDIO
    if _DEFAULT_AUDIO is None:
        _DEFAULT_AUDIO = AudioClient(force_mock=force_mock)
    return _DEFAULT_AUDIO
