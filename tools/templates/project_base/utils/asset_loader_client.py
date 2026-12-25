"""Multi-vendor GPU texture format negotiation & streaming asset loader telemetry (32-bit mmr_engine.dll + 64-bit fallback)."""
from __future__ import annotations

import ctypes
import json
import os
import platform
from typing import Any, Dict, Optional

MMR_GPU_VENDOR_AMD = 0x1002
MMR_GPU_VENDOR_NVIDIA = 0x10DE
MMR_GPU_VENDOR_INTEL = 0x8086
MMR_GPU_VENDOR_MSFT = 0x1414

MMR_GPU_FMT_A8R8G8B8 = 21
MMR_GPU_FMT_DXT1 = 0x31545844
MMR_GPU_FMT_DXT3 = 0x33545844
MMR_GPU_FMT_DXT5 = 0x35545844

MMR_GPU_CAP_DXT1 = 1 << 0
MMR_GPU_CAP_DXT3 = 1 << 1
MMR_GPU_CAP_DXT5 = 1 << 2
MMR_GPU_CAP_BCN_ALL = 0x7
MMR_GPU_CAP_A8B8G8R8 = 1 << 3
MMR_GPU_CAP_NPOT_COND = 1 << 4
MMR_GPU_CAP_NPOT_FULL = 1 << 5
MMR_GPU_CAP_SRGB_READ = 1 << 6
MMR_GPU_CAP_DXVK = 1 << 7
MMR_GPU_CAP_D3D9ON12 = 1 << 8
MMR_GPU_CAP_FORCE_SW_DECODE = 1 << 9
MMR_GPU_CAP_BCN_NON4_UNSAFE = 1 << 10
MMR_GPU_CAP_ALPHA_BLEED = 1 << 11

MMR_GPU_TEX_FLAG_ALPHA_BLED = 1 << 6
MMR_GPU_TEX_FLAG_AVX2_USED = 1 << 7

MMR_ASSET_SIMD_AUTO = 0
MMR_ASSET_SIMD_FORCE_SCALAR = 1
MMR_ASSET_SIMD_FORCE_SSE2 = 2


class AssetAsyncReq(ctypes.Structure):
    """PE32 x86 ABI layout matching mmr_asset_async_req_t (40B on x86, natural alignment)."""

    _fields_ = [
        ("asset_key", ctypes.c_uint64),
        ("src_bytes", ctypes.c_uint32),
        ("src_len", ctypes.c_uint32),
        ("vendor_id", ctypes.c_uint32),
        ("caps_flags", ctypes.c_uint32),
        ("max_dim", ctypes.c_uint32),
        ("asset_kind", ctypes.c_uint32),
        ("user_tag", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


class AssetLoaderClient:
    """Two-tier CDLL binding for mmr_asset_* GPU format & streaming telemetry exports with 64-bit offline parity."""

    def __init__(self, dll_path: Optional[str] = None, offline: bool = False) -> None:
        self._dll: Optional[ctypes.CDLL] = None
        self._live = False
        self._offline_negotiations = 0
        self._offline_bcn_passthrough = 0
        self._offline_pressure_level = 0
        self._offline_trim_calls = 0
        self._offline_simd_mode = MMR_ASSET_SIMD_AUTO
        self._offline_async_running = False

        if not offline and platform.architecture()[0] == "32bit":
            if dll_path is None:
                try:
                    from core.m22_native_dll import load_first_native_dll

                    self._dll, _ = load_first_native_dll(
                        ("mmr_engine.dll",),
                        calling_convention="cdecl",
                        required_exports=("mmr_asset_select_gpu_format",),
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
            "mmr_asset_select_gpu_format": (ctypes.c_uint32, [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]),
            "mmr_asset_get_perf_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
            "mmr_asset_reset_perf_stats": (None, []),
            "mmr_asset_has_sse2": (ctypes.c_int, []),
            "mmr_asset_is_decode_worker_thread": (ctypes.c_int, []),
            "mmr_asset_trim_memory": (ctypes.c_int, [ctypes.c_int]),
            "mmr_asset_get_pressure_level": (ctypes.c_int, []),
            "mmr_asset_has_avx2": (ctypes.c_int, []),
            "mmr_asset_get_simd_tier": (ctypes.c_int, []),
            "mmr_asset_alpha_bleed_rgba32": (ctypes.c_int, [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]),
            "mmr_asset_async_submit": (ctypes.c_int, [ctypes.POINTER(AssetAsyncReq)]),
            "mmr_asset_async_poll_ready": (ctypes.c_int, [ctypes.c_void_p]),
            "mmr_asset_async_release_result": (None, [ctypes.c_void_p]),
            "mmr_asset_async_is_running": (ctypes.c_int, []),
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
        self._live = getattr(self, "_mmr_asset_select_gpu_format", None) is not None and bound >= 2

    @property
    def is_native(self) -> bool:
        return self._live

    def select_gpu_format(self, vendor_id: int, caps_flags: int, src_fmt: int) -> int:
        v = int(vendor_id) & 0xFFFFFFFF
        c = int(caps_flags) & 0xFFFFFFFF
        s = int(src_fmt) & 0xFFFFFFFF
        fn = getattr(self, "_mmr_asset_select_gpu_format", None)
        if self._live and fn is not None:
            return int(fn(v, c, s))
        self._offline_negotiations += 1
        if (c & MMR_GPU_CAP_FORCE_SW_DECODE) or (c & MMR_GPU_CAP_BCN_NON4_UNSAFE):
            return MMR_GPU_FMT_A8R8G8B8
        if s == MMR_GPU_FMT_DXT1 and (c & MMR_GPU_CAP_DXT1):
            self._offline_bcn_passthrough += 1
            return MMR_GPU_FMT_DXT1
        if s == MMR_GPU_FMT_DXT3 and (c & MMR_GPU_CAP_DXT3):
            self._offline_bcn_passthrough += 1
            return MMR_GPU_FMT_DXT3
        if s == MMR_GPU_FMT_DXT5 and (c & MMR_GPU_CAP_DXT5):
            self._offline_bcn_passthrough += 1
            return MMR_GPU_FMT_DXT5
        return MMR_GPU_FMT_A8R8G8B8

    def get_perf_stats(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_asset_get_perf_stats_json", None)
        if self._live and fn is not None:
            for cap in (2048, 8192):
                buf = ctypes.create_string_buffer(cap)
                n = int(fn(buf, cap))
                if 0 < n < cap:
                    try:
                        return json.loads(buf.value.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        break
        return {
            "render_only_isolated": True,
            "logic_state_writes": 0,
            "sse2_enabled": True,
            "format_negotiations": int(self._offline_negotiations),
            "bcn_passthrough_count": int(self._offline_bcn_passthrough),
            "zvfs_cache_hits": 0,
            "zvfs_dctx_reuses": 0,
            "zvfs_buf_recycles": 0,
            "scratch_reuse_hits": 0,
            "rejected_malformed": 0,
            "async_worker_decodes": 0,
            "pressure_level": int(self._offline_pressure_level),
            "trim_calls": int(self._offline_trim_calls),
            "trim_bytes_reclaimed": 0,
        }

    def trim_memory(self, pressure_level: int) -> int:
        lvl = max(0, min(3, int(pressure_level)))
        self._offline_pressure_level = lvl
        self._offline_trim_calls += 1
        fn = getattr(self, "_mmr_asset_trim_memory", None)
        if self._live and fn is not None:
            return int(fn(lvl))
        return 0

    def get_pressure_level(self) -> int:
        fn = getattr(self, "_mmr_asset_get_pressure_level", None)
        if self._live and fn is not None:
            return int(fn())
        return int(self._offline_pressure_level)

    def reset_perf_stats(self) -> None:
        fn = getattr(self, "_mmr_asset_reset_perf_stats", None)
        if self._live and fn is not None:
            fn()
        self._offline_negotiations = 0
        self._offline_bcn_passthrough = 0
        self._offline_pressure_level = 0
        self._offline_trim_calls = 0
        self._offline_simd_mode = MMR_ASSET_SIMD_AUTO
        self._offline_async_running = False

    def has_sse2(self) -> bool:
        fn = getattr(self, "_mmr_asset_has_sse2", None)
        if self._live and fn is not None:
            return bool(fn())
        return True

    def is_decode_worker_thread(self) -> bool:
        fn = getattr(self, "_mmr_asset_is_decode_worker_thread", None)
        if self._live and fn is not None:
            return bool(fn())
        return False

    def has_avx2(self) -> bool:
        fn = getattr(self, "_mmr_asset_has_avx2", None)
        if self._live and fn is not None:
            return bool(fn())
        return False

    def set_simd_override(self, mode: int) -> None:
        m = int(mode)
        if m not in (MMR_ASSET_SIMD_AUTO, MMR_ASSET_SIMD_FORCE_SCALAR, MMR_ASSET_SIMD_FORCE_SSE2):
            m = MMR_ASSET_SIMD_AUTO
        self._offline_simd_mode = m
        fn = getattr(self, "_mmr_asset_set_simd_override", None)
        if self._live and fn is not None:
            fn(m)

    def get_simd_tier(self) -> int:
        fn = getattr(self, "_mmr_asset_get_simd_tier", None)
        if self._live and fn is not None:
            return int(fn())
        if self._offline_simd_mode == MMR_ASSET_SIMD_FORCE_SCALAR:
            return 0
        return 1

    def alpha_bleed_rgba32(self, pixels: bytearray, width: int, height: int) -> bool:
        """Wave 2 @252 in-place 8-neighbor RGB alpha-bleed on RGBA8/BGRA8 buffer."""
        w, h = int(width), int(height)
        if w <= 0 or h <= 0 or len(pixels) < w * h * 4:
            return False
        fn = getattr(self, "_mmr_asset_alpha_bleed_rgba32", None)
        if self._live and fn is not None:
            buf = (ctypes.c_ubyte * (w * h * 4)).from_buffer(pixels)
            return bool(fn(ctypes.cast(buf, ctypes.c_void_p), w, h))
        src = bytes(pixels[: w * h * 4])
        for y in range(h):
            for x in range(w):
                idx = (y * w + x) * 4
                if src[idx + 3] != 0:
                    continue
                r = g = b = cnt = 0
                for dy in (-1, 0, 1):
                    ny = y + dy
                    if ny < 0 or ny >= h:
                        continue
                    for dx in (-1, 0, 1):
                        nx = x + dx
                        if (dx == 0 and dy == 0) or nx < 0 or nx >= w:
                            continue
                        nidx = (ny * w + nx) * 4
                        if src[nidx + 3] != 0:
                            r += src[nidx]
                            g += src[nidx + 1]
                            b += src[nidx + 2]
                            cnt += 1
                if cnt > 0:
                    pixels[idx] = r // cnt
                    pixels[idx + 1] = g // cnt
                    pixels[idx + 2] = b // cnt
        return True

    def async_is_running(self) -> bool:
        fn = getattr(self, "_mmr_asset_async_is_running", None)
        if self._live and fn is not None:
            return bool(fn())
        return self._offline_async_running

    def async_reset_match(self) -> None:
        self._offline_async_running = False


_DEFAULT_ASSET_CLIENT: Optional[AssetLoaderClient] = None


def get_asset_loader_client(offline: bool = False) -> AssetLoaderClient:
    global _DEFAULT_ASSET_CLIENT
    if _DEFAULT_ASSET_CLIENT is None:
        _DEFAULT_ASSET_CLIENT = AssetLoaderClient(offline=offline)
    return _DEFAULT_ASSET_CLIENT
