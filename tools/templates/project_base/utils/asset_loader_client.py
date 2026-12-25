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


class AssetLoaderClient:
    """Two-tier CDLL binding for mmr_asset_* GPU format & streaming telemetry exports with 64-bit offline parity."""

    def __init__(self, dll_path: Optional[str] = None, offline: bool = False) -> None:
        self._dll: Optional[ctypes.CDLL] = None
        self._live = False
        self._offline_negotiations = 0
        self._offline_bcn_passthrough = 0
        self._offline_pressure_level = 0
        self._offline_trim_calls = 0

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


_DEFAULT_ASSET_CLIENT: Optional[AssetLoaderClient] = None


def get_asset_loader_client(offline: bool = False) -> AssetLoaderClient:
    global _DEFAULT_ASSET_CLIENT
    if _DEFAULT_ASSET_CLIENT is None:
        _DEFAULT_ASSET_CLIENT = AssetLoaderClient(offline=offline)
    return _DEFAULT_ASSET_CLIENT
