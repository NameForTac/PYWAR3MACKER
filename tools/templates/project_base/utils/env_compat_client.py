"""War3 multi-version fingerprint & KK Battle Platform compatibility client (32-bit mmr_engine.dll + 64-bit fallback)."""
from __future__ import annotations

import ctypes
import json
import os
import platform
from typing import Any, Dict, Optional

MMR_ENV_WAR3_127A_VERIFIED = 1 << 0
MMR_ENV_KK_PLATFORM = 1 << 1
MMR_ENV_YDWE = 1 << 2
MMR_ENV_DZAPI = 1 << 3
MMR_ENV_OVERLAY_PROXY = 1 << 4
MMR_ENV_GAMEDLL_PRESENT = 1 << 5
MMR_ENV_WAR3_UNSUPPORTED = 1 << 6

KK_COMPAT_AUTO = 0
KK_COMPAT_FORCE_STANDALONE = 1
KK_COMPAT_KK_COEXIST = 2

_VALID_KK_MODES = (KK_COMPAT_AUTO, KK_COMPAT_FORCE_STANDALONE, KK_COMPAT_KK_COEXIST)


class EnvCompatClient:
    """Two-tier ctypes CDLL binding for mmr_env_* and mmr_japi_* host sovereignty exports with 64-bit offline fallback."""

    def __init__(self, dll_path: Optional[str] = None, offline: bool = False) -> None:
        self._dll: Optional[ctypes.CDLL] = None
        self._live_env = False
        self._live_kk = False
        self._offline_flags = 0
        self._offline_kk_mode = KK_COMPAT_AUTO
        self._offline_detected_modules: list[str] = []

        if not offline and platform.architecture()[0] == "32bit":
            if dll_path is None:
                try:
                    from core.m22_native_dll import load_first_native_dll

                    self._dll, _ = load_first_native_dll(
                        ("mmr_engine.dll",),
                        calling_convention="cdecl",
                        required_exports=("mmr_engine_get_abi_version",),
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
        env_specs = {
            "mmr_env_detect": (ctypes.c_uint32, []),
            "mmr_env_get_flags": (ctypes.c_uint32, []),
            "mmr_env_get_compat_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
        }
        opt_env_specs = {
            "mmr_env_is_war3_127a_verified": (ctypes.c_int, []),
            "mmr_env_get_deep_diag_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
            "mmr_env_get_overlay_diag_json": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]),
        }
        kk_specs = {
            "mmr_japi_set_host_policy": (ctypes.c_int, [ctypes.c_int]),
            "mmr_japi_get_host_policy": (ctypes.c_int, []),
            "mmr_japi_is_defer_effective": (ctypes.c_int, []),
            "mmr_japi_should_defer_to_host": (ctypes.c_int, [ctypes.c_char_p]),
            "mmr_engine_japi_has_api": (ctypes.c_int, [ctypes.c_char_p]),
        }
        env_bound = 0
        for name, (restype, argtypes) in env_specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
                env_bound += 1
            except AttributeError:
                setattr(self, "_" + name, None)
        self._live_env = env_bound == len(env_specs)
        for name, (restype, argtypes) in opt_env_specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
            except AttributeError:
                setattr(self, "_" + name, None)

        kk_bound = 0
        for name, (restype, argtypes) in kk_specs.items():
            try:
                fn = getattr(self._dll, name)
                fn.restype = restype
                fn.argtypes = argtypes
                setattr(self, "_" + name, fn)
                kk_bound += 1
            except AttributeError:
                setattr(self, "_" + name, None)
        self._live_kk = getattr(self, "_mmr_japi_set_host_policy", None) is not None and getattr(self, "_mmr_japi_get_host_policy", None) is not None

    @property
    def is_native(self) -> bool:
        return self._live_env or self._live_kk

    def detect_env(self) -> int:
        fn = getattr(self, "_mmr_env_detect", None)
        if self._live_env and fn is not None:
            return int(fn())
        return int(self._offline_flags)

    def get_env_flags(self) -> int:
        fn = getattr(self, "_mmr_env_get_flags", None)
        if self._live_env and fn is not None:
            return int(fn())
        return int(self._offline_flags)

    def is_war3_127a_verified(self) -> bool:
        fn = getattr(self, "_mmr_env_is_war3_127a_verified", None)
        if self._live_env and fn is not None:
            return bool(fn())
        return bool(self.get_env_flags() & MMR_ENV_WAR3_127A_VERIFIED)

    def get_deep_diag(self) -> Dict[str, Any]:
        """Wave 2 @245 read-only KK/OBS/RTSS/ReShade/YDWE/DZAPI deep coexistence diagnostics."""
        fn = getattr(self, "_mmr_env_get_deep_diag_json", None) or getattr(self, "_mmr_env_get_overlay_diag_json", None)
        if self._live_env and fn is not None:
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
        flags = self.get_env_flags()
        return {
            "flags": flags,
            "coexistence_tier": 2 if (flags & MMR_ENV_KK_PLATFORM) else (1 if (flags & MMR_ENV_YDWE) else 0),
            "overlay_mask": 0,
            "late_overlay_mask": 0,
            "recommended_kk_compat_mode": KK_COMPAT_KK_COEXIST if (flags & MMR_ENV_KK_PLATFORM) else KK_COMPAT_AUTO,
            "detected_overlays": [],
        }

    get_overlay_diag = get_deep_diag

    def get_env_compat(self) -> Dict[str, Any]:
        fn = getattr(self, "_mmr_env_get_compat_json", None)
        if self._live_env and fn is not None:
            for cap in (2048, 8192):
                buf = ctypes.create_string_buffer(cap)
                n = int(fn(buf, cap))
                if n > 0:
                    try:
                        return json.loads(buf.value.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        break
                if n == 0:
                    break
        flags = int(self._offline_flags)
        verified = bool(flags & MMR_ENV_WAR3_127A_VERIFIED)
        return {
            "flags": flags,
            "war3_127a_verified": verified,
            "war3_version": "1.27a" if verified else "offline",
            "war3_version_code": 4 if verified else 0,
            "game_dll_present": bool(flags & MMR_ENV_GAMEDLL_PRESENT),
            "game_size_of_image": 0xCD8000 if verified else 0,
            "game_file_version": "1.27.0.52240" if verified else "",
            "anchor_matched": 12 if verified else 0,
            "anchor_chained_e9": 0,
            "anchor_total": 12,
            "kk_platform": bool(flags & MMR_ENV_KK_PLATFORM),
            "ydwe": bool(flags & MMR_ENV_YDWE),
            "dzapi": bool(flags & MMR_ENV_DZAPI),
            "overlay_proxy": bool(flags & MMR_ENV_OVERLAY_PROXY),
            "safe_rva_hooks": verified,
            "detected_modules": list(self._offline_detected_modules),
        }

    def set_kk_compat_mode(self, mode: int) -> bool:
        if isinstance(mode, bool):
            return False
        try:
            m = int(mode)
        except (TypeError, ValueError):
            return False
        if m not in _VALID_KK_MODES:
            return False
        fn = getattr(self, "_mmr_japi_set_host_policy", None)
        if self._live_kk and fn is not None:
            ok = int(fn(m)) == 0
            if ok:
                self._offline_kk_mode = m
            return ok
        self._offline_kk_mode = m
        return True

    def get_kk_compat_mode(self) -> int:
        fn = getattr(self, "_mmr_japi_get_host_policy", None)
        if self._live_kk and fn is not None:
            return int(fn())
        return int(self._offline_kk_mode)

    def is_kk_coexist_effective(self) -> bool:
        fn = getattr(self, "_mmr_japi_is_defer_effective", None)
        if self._live_kk and fn is not None:
            return bool(fn())
        if self._offline_kk_mode == KK_COMPAT_KK_COEXIST:
            return True
        if self._offline_kk_mode == KK_COMPAT_FORCE_STANDALONE:
            return False
        return bool(self._offline_flags & (MMR_ENV_KK_PLATFORM | MMR_ENV_DZAPI))

    def should_defer_to_kk(self, func_name: str) -> bool:
        if not isinstance(func_name, str) or not func_name or "\x00" in func_name:
            return False
        fn = getattr(self, "_mmr_japi_should_defer_to_host", None)
        if self._live_kk and fn is not None:
            return bool(fn(func_name.encode("ascii", errors="ignore")))
        return self.is_kk_coexist_effective() and func_name.startswith(("DzFrame", "Frame"))

    def has_real_api(self, func_name: str) -> bool:
        if not isinstance(func_name, str) or not func_name or "\x00" in func_name:
            return False
        fn = getattr(self, "_mmr_engine_japi_has_api", None)
        if self._live_kk and fn is not None:
            return bool(fn(func_name.encode("ascii", errors="ignore")))
        return False

    set_host_policy = set_kk_compat_mode
    get_host_policy = get_kk_compat_mode
    is_defer_effective = is_kk_coexist_effective
    should_defer_to_host = should_defer_to_kk
    has_api = has_real_api


_DEFAULT_ENV_CLIENT: Optional[EnvCompatClient] = None


def get_env_compat_client(offline: bool = False) -> EnvCompatClient:
    global _DEFAULT_ENV_CLIENT
    if _DEFAULT_ENV_CLIENT is None:
        _DEFAULT_ENV_CLIENT = EnvCompatClient(offline=offline)
    return _DEFAULT_ENV_CLIENT


def get_env_compat(offline: bool = False) -> Dict[str, Any]:
    return get_env_compat_client(offline=offline).get_env_compat()


def set_kk_compat_mode(mode: int, offline: bool = False) -> bool:
    return get_env_compat_client(offline=offline).set_kk_compat_mode(mode)


def get_kk_compat_mode(offline: bool = False) -> int:
    return get_env_compat_client(offline=offline).get_kk_compat_mode()
