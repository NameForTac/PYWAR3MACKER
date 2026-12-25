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

MMR_VA_VAULT_TRANSIENT = 0
MMR_VA_VAULT_MATCH = 1
MMR_VA_VAULT_PERSISTENT = 2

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
        self._offline_vault: Dict[int, tuple[int, bytes]] = {}
        self._offline_vault_gen = 1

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
            # Optional Wave 2 VaVault 64-bit generation-handle exports (@239..@244)
            "mmr_va_vault_put": (ctypes.c_uint64, [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]),
            "mmr_va_vault_read": (ctypes.c_size_t, [ctypes.c_uint64, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]),
            "mmr_va_vault_get_size": (ctypes.c_size_t, [ctypes.c_uint64]),
            "mmr_va_vault_free": (ctypes.c_int32, [ctypes.c_uint64]),
            "mmr_va_vault_trim_memory": (ctypes.c_int32, [ctypes.c_int32]),
            "mmr_va_vault_get_stats_json": (ctypes.c_int32, [ctypes.c_char_p, ctypes.c_int32]),
            "mmr_vfx_trim_memory": (ctypes.c_int32, [ctypes.c_int32]),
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
        # Keep PERSISTENT vault entries across match resets, drop TRANSIENT & MATCH
        self._offline_vault = {
            h: (lt, payload)
            for h, (lt, payload) in self._offline_vault.items()
            if lt == MMR_VA_VAULT_PERSISTENT
        }

    def vault_put(self, data: bytes, lifetime: int = MMR_VA_VAULT_MATCH) -> int:
        raw = bytes(data)
        if not raw:
            return 0
        lt = int(lifetime)
        if lt not in (MMR_VA_VAULT_TRANSIENT, MMR_VA_VAULT_MATCH, MMR_VA_VAULT_PERSISTENT):
            return 0
        fn = getattr(self, "_mmr_va_vault_put", None)
        if self._live and fn is not None:
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            return int(fn(ctypes.cast(buf, ctypes.c_void_p), len(raw), lt))
        h = ((self._offline_vault_gen & 0xFFFFFFFF) << 32) | ((len(self._offline_vault) + 1) & 0xFFFFFFFF)
        self._offline_vault_gen += 1
        self._offline_vault[h] = (lt, raw)
        return h

    def vault_get_size(self, vault_handle: int) -> int:
        h = int(vault_handle)
        if h <= 0:
            return 0
        fn = getattr(self, "_mmr_va_vault_get_size", None)
        if self._live and fn is not None:
            return int(fn(ctypes.c_uint64(h)))
        rec = self._offline_vault.get(h)
        return len(rec[1]) if rec is not None else 0

    def vault_read(self, vault_handle: int, rel_offset: int = 0, length: Optional[int] = None) -> bytes:
        h = int(vault_handle)
        off = max(0, int(rel_offset))
        if h <= 0:
            return b""
        sz = self.vault_get_size(h)
        if sz <= 0 or off >= sz:
            return b""
        req = (sz - off) if length is None else max(0, min(int(length), sz - off))
        if req <= 0:
            return b""
        fn = getattr(self, "_mmr_va_vault_read", None)
        if self._live and fn is not None:
            dst = ctypes.create_string_buffer(req)
            got = int(fn(ctypes.c_uint64(h), off, dst, req))
            return dst.raw[: max(0, min(got, req))]
        rec = self._offline_vault.get(h)
        return rec[1][off : off + req] if rec is not None else b""

    def vault_free(self, vault_handle: int) -> bool:
        h = int(vault_handle)
        if h <= 0:
            return False
        fn = getattr(self, "_mmr_va_vault_free", None)
        if self._live and fn is not None:
            return bool(fn(ctypes.c_uint64(h)))
        return self._offline_vault.pop(h, None) is not None

    def vault_trim_memory(self, pressure_level: int) -> int:
        lvl = max(MMR_VA_LEVEL_NORMAL, min(MMR_VA_LEVEL_CRITICAL, int(pressure_level)))
        fn = getattr(self, "_mmr_va_vault_trim_memory", None)
        if self._live and fn is not None:
            return int(fn(lvl))
        if lvl >= MMR_VA_LEVEL_HIGH:
            reclaimed = sum(len(p) for lt, p in self._offline_vault.values() if lt == MMR_VA_VAULT_TRANSIENT)
            self._offline_vault = {
                h: (lt, p) for h, (lt, p) in self._offline_vault.items() if lt != MMR_VA_VAULT_TRANSIENT
            }
            return reclaimed
        return 0

    def get_vault_stats(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_va_vault_get_stats_json", None)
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
        active_bytes = sum(len(p) for _lt, p in self._offline_vault.values())
        return {
            "initialized": True,
            "active_handles": len(self._offline_vault),
            "active_bytes": active_bytes,
            "budget_bytes": 256 * 1024 * 1024,
            "active_mapped_views": 0,
            "slab_count": 1 if active_bytes > 0 else 0,
        }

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
            ("va_vault", "_mmr_va_vault_trim_memory"),
            ("vfx_system", "_mmr_vfx_trim_memory"),
        ):
            fn = getattr(self, fn_name, None)
            if self._live and fn is not None:
                results[key] = int(fn(lvl))
            elif key == "va_vault":
                results[key] = self.vault_trim_memory(lvl)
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
