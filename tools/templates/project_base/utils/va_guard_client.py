"""32-bit mmr_engine.dll VA-Guard & Wave 1.5 long-match memory trim client with 64-bit offline parity."""
from __future__ import annotations

import ctypes
import json
import os
import platform
from typing import Any, Dict, Optional

MMR_VA_LEVEL_NORMAL = 0
MMR_VA_LEVEL_WARN = 1
MMR_VA_LEVEL_HIGH = 2
MMR_VA_LEVEL_CRITICAL = 3

_LEVEL_NAMES: Dict[int, str] = {
    MMR_VA_LEVEL_NORMAL: "NORMAL",
    MMR_VA_LEVEL_WARN: "WARN",
    MMR_VA_LEVEL_HIGH: "HIGH",
    MMR_VA_LEVEL_CRITICAL: "CRITICAL",
}


class VaGuardClient:
    """Two-tier CDLL binding for mmr_va_guard_* & cross-subsystem Wave 1.5 memory trim APIs."""

    def __init__(self, dll_path: Optional[str] = None, offline: bool = False) -> None:
        self._dll: Optional[ctypes.CDLL] = None
        self._live = False
        self._offline_level = MMR_VA_LEVEL_NORMAL
        self._offline_is_laa = platform.architecture()[0] == "64bit"
        self._offline_tick_count = 0
        self._offline_trim_calls = 0

        if not offline and platform.architecture()[0] == "32bit":
            if dll_path is None:
                try:
                    from core.m22_native_dll import load_first_native_dll

                    self._dll, _ = load_first_native_dll(
                        ("mmr_engine.dll",),
                        calling_convention="cdecl",
                        required_exports=("mmr_va_guard_get_level",),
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
            "mmr_va_guard_init": (ctypes.c_int, []),
            "mmr_va_guard_reset_match": (None, []),
            "mmr_va_guard_is_laa": (ctypes.c_int, []),
            "mmr_va_guard_get_level": (ctypes.c_int, []),
            "mmr_va_guard_tick_fast": (ctypes.c_int, []),
            "mmr_va_guard_get_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
            # Optional cross-subsystem Wave 1.5 trim & memory telemetry exports
            "mmr_py_host_trim_memory": (ctypes.c_int, [ctypes.c_int]),
            "mmr_py_host_get_mem_stats_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
            "mmr_d3d9_hub_request_memory_trim": (ctypes.c_int, [ctypes.c_int]),
            "mmr_d3d9_hub_get_evict_managed_count": (ctypes.c_uint32, []),
            "mmr_inst_trim_memory": (ctypes.c_int, [ctypes.c_int]),
            "mmr_w3ui_trim_memory": (ctypes.c_int, [ctypes.c_int]),
            "mmr_asset_trim_memory": (ctypes.c_int, [ctypes.c_int]),
            "mmr_asset_get_pressure_level": (ctypes.c_int, []),
            "mmr_audio_trim_memory": (ctypes.c_int, [ctypes.c_int]),
        }
        for name, (restype, argtypes) in specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
            except AttributeError:
                setattr(self, "_" + name, None)
        self._live = getattr(self, "_mmr_va_guard_get_level", None) is not None and getattr(self, "_mmr_va_guard_get_stats_json", None) is not None

    @property
    def is_native(self) -> bool:
        return self._live

    def is_laa(self) -> bool:
        fn = getattr(self, "_mmr_va_guard_is_laa", None)
        if self._live and fn is not None:
            return bool(fn())
        return self._offline_is_laa

    def get_level(self) -> int:
        fn = getattr(self, "_mmr_va_guard_get_level", None)
        if self._live and fn is not None:
            return int(fn())
        return int(self._offline_level)

    def tick_fast(self) -> int:
        fn = getattr(self, "_mmr_va_guard_tick_fast", None)
        if self._live and fn is not None:
            return int(fn())
        self._offline_tick_count += 1
        return int(self._offline_level)

    def reset_match(self) -> None:
        fn = getattr(self, "_mmr_va_guard_reset_match", None)
        if self._live and fn is not None:
            fn()
        self._offline_level = MMR_VA_LEVEL_NORMAL

    def request_trim(self, pressure_level: int) -> Dict[str, int]:
        if isinstance(pressure_level, bool):
            raise ValueError("pressure_level must be an integer 0..3")
        lvl = max(MMR_VA_LEVEL_NORMAL, min(MMR_VA_LEVEL_CRITICAL, int(pressure_level)))
        self._offline_level = lvl
        self._offline_trim_calls += 1
        results: Dict[str, int] = {}
        for key, fn_name in (
            ("py_host", "_mmr_py_host_trim_memory"),
            ("d3d9_hub", "_mmr_d3d9_hub_request_memory_trim"),
            ("instancing", "_mmr_inst_trim_memory"),
            ("w3ui", "_mmr_w3ui_trim_memory"),
            ("asset_loader", "_mmr_asset_trim_memory"),
            ("audio", "_mmr_audio_trim_memory"),
        ):
            fn = getattr(self, fn_name, None)
            if self._live and fn is not None:
                results[key] = int(fn(lvl))
            else:
                results[key] = 0
        return results

    def get_stats(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_va_guard_get_stats_json", None)
        if self._live and fn is not None:
            for cap in (2048, 8192):
                buf = ctypes.create_string_buffer(cap)
                n = int(fn(buf, cap))
                if 0 < n < cap:
                    try:
                        return json.loads(buf.value.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        break
                if n == 0:
                    break
        return {
            "initialized": True,
            "is_laa": self._offline_is_laa,
            "pressure_level": int(self._offline_level),
            "level_name": _LEVEL_NAMES.get(self._offline_level, "NORMAL"),
            "total_va_bytes": 4 * 1024 * 1024 * 1024 if self._offline_is_laa else 2 * 1024 * 1024 * 1024,
            "avail_va_bytes": 3 * 1024 * 1024 * 1024 if self._offline_is_laa else 1536 * 1024 * 1024,
            "low_2gb_free_bytes": 1536 * 1024 * 1024,
            "largest_low_free_bytes": 512 * 1024 * 1024,
            "low_stranded_bytes": 0,
            "fit_low_64mb": 8,
            "memory_load_pct": 0,
            "tick_count": int(self._offline_tick_count),
            "scan_count": int(self._offline_tick_count),
            "trim_cb_count": 0,
            "trim_dispatch_count": int(self._offline_trim_calls),
            "high_alloc_count": 0,
            "high_alloc_high2gb_count": 0,
            "high_free_count": 0,
            "high_active_bytes": 0,
            "high_peak_bytes": 0,
        }

    def get_evict_managed_count(self) -> int:
        fn = getattr(self, "_mmr_d3d9_hub_get_evict_managed_count", None)
        if self._live and fn is not None:
            return int(fn())
        return 0

    def get_py_mem_stats(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_py_host_get_mem_stats_json", None)
        if self._live and fn is not None:
            for cap in (1024, 4096):
                buf = ctypes.create_string_buffer(cap)
                n = int(fn(buf, cap))
                if 0 < n < cap:
                    try:
                        return json.loads(buf.value.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        break
                if n == 0:
                    break
        return {
            "is_laa": 1 if self._offline_is_laa else 0,
            "arena_installed": 0,
            "arena_alloc_count": 0,
            "arena_free_count": 0,
            "arena_high2gb_count": 0,
            "arena_active_bytes": 0,
            "arena_peak_bytes": 0,
            "last_trim_level": int(self._offline_level),
            "trim_exec_count": int(self._offline_trim_calls),
        }


_DEFAULT_VA_CLIENT: Optional[VaGuardClient] = None


def get_va_guard_client(offline: bool = False) -> VaGuardClient:
    global _DEFAULT_VA_CLIENT
    if _DEFAULT_VA_CLIENT is None:
        _DEFAULT_VA_CLIENT = VaGuardClient(offline=offline)
    return _DEFAULT_VA_CLIENT


def get_va_guard_stats(*, offline: bool = False) -> Dict[str, Any]:
    return get_va_guard_client(offline=offline).get_stats()


def request_memory_trim(pressure_level: int, *, offline: bool = False) -> Dict[str, int]:
    return get_va_guard_client(offline=offline).request_trim(pressure_level)
