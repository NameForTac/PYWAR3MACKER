# -*- coding: utf-8 -*-
"""
core/m22_native_dll.py — 通用 32 位原生扩展 DLL 自动发现、依赖目录注册与缓存加载器

使用方式（开发态 / 正式发布 `.w3x` 零差异）：
1. 将任意 32 位 `.dll` 放入 `src/native/`；
2. Python 侧直接调用 `dll = load_native_dll("xxx.dll")`；
3. 自动优先查找 `WAR3PY_NATIVE_DIR`（发布态由 `war3map.py` 解压写入），其次查找 `src/native/`（开发态）；
4. 自动通过 `os.add_dll_directory()` 注册目录，完美支持多个原生 DLL 之间相互依赖；
5. 离线 64 位 Python 单测环境自动安全返回 `None`，不触发架构不匹配异常。
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.m01_platform import in_war3, log_warn

_LOADED_CACHE: Dict[str, Any] = {}
_DLL_DIR_HANDLES: List[Any] = []
_REGISTERED_DIRS: set[str] = set()


def get_native_search_dirs() -> List[Path]:
    """返回原生 DLL 搜索目录列表（发布态释放目录优先，其次开发态 src/native）。"""
    dirs: List[Path] = []
    env_dir = os.environ.get("WAR3PY_NATIVE_DIR", "").strip()
    if env_dir:
        p = Path(env_dir)
        if p.is_dir():
            dirs.append(p)
    sdk_dir = os.environ.get("WAR3PY_RUNTIME_SDK_DIR", "").strip()
    if sdk_dir:
        sdk = Path(sdk_dir)
        for cand in (sdk / "bin", sdk):
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    here = Path(__file__).resolve()
    candidates = [
        here.parents[1] / "native",
        here.parents[2] / "src" / "native",
        Path.cwd() / "native",
    ]
    for base in (here.parent, *here.parents, Path.cwd(), *Path.cwd().parents):
        candidates.append(base / "tools" / "runtime_sdk" / "bin")
    for cand in candidates:
        if cand.is_dir() and cand not in dirs:
            dirs.append(cand)
    return dirs


def _ensure_dll_dir_registered(directory: Path) -> None:
    key = str(directory.resolve()).lower()
    if key in _REGISTERED_DIRS:
        return
    _REGISTERED_DIRS.add(key)
    if hasattr(os, "add_dll_directory"):
        try:
            _DLL_DIR_HANDLES.append(os.add_dll_directory(str(directory)))
        except Exception:
            pass


def find_native_dll(filename: str) -> Optional[Path]:
    """按优先级查找指定原生 DLL 路径（支持传 `foo` 或 `foo.dll`）。"""
    name = str(filename).strip()
    if not name:
        return None
    if not name.lower().endswith(".dll"):
        name += ".dll"
    for d in get_native_search_dirs():
        fp = d / name
        if fp.is_file():
            return fp
    return None


def list_native_dlls() -> List[str]:
    """列出当前所有可用的原生扩展 DLL 文件名（去重排序）。"""
    found: set[str] = set()
    for d in get_native_search_dirs():
        for fp in d.glob("*.dll"):
            if fp.is_file():
                found.add(fp.name)
    return sorted(found)


def load_native_dll(
    filename: str,
    *,
    calling_convention: str = "stdcall",
    force: bool = False,
) -> Optional[Any]:
    """Load and cache a native DLL (always prefers resident mmr_engine.dll to prevent dual-PE split-brain)."""
    if (not force) and (not in_war3() or sys.maxsize > 2**32):
        return None
    if str(filename).strip().lower() in ("mmr_engine", "mmr_engine.dll"):
        res_dll = load_resident_engine_dll(calling_convention=calling_convention, force=force)
        if res_dll is not None:
            return res_dll
    fp = find_native_dll(filename)
    if fp is None:
        return None
    cache_key = f"{calling_convention.lower()}:{str(fp.resolve()).lower()}"
    if cache_key in _LOADED_CACHE:
        return _LOADED_CACHE[cache_key]
    _ensure_dll_dir_registered(fp.parent)
    try:
        loader = ctypes.CDLL if calling_convention.lower() == "cdecl" else ctypes.WinDLL
        dll = loader(str(fp))
        _LOADED_CACHE[cache_key] = dll
        return dll
    except Exception as exc:
        log_warn(f"[NativeDLL] failed to load {fp.name}: {exc}")
        return None


def load_resident_engine_dll(
    *,
    calling_convention: str = "stdcall",
    force: bool = False,
) -> Optional[Any]:
    """Attach directly to the already-loaded hostless `mmr_engine.dll` (`<PID>.dll`) in-process."""
    if (not force) and (not in_war3() or sys.maxsize > 2**32):
        return None
    cache_key = f"resident_mmr_engine:{calling_convention.lower()}"
    if cache_key in _LOADED_CACHE:
        return _LOADED_CACHE[cache_key]
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        k32.GetModuleHandleW.restype = ctypes.c_void_p
        k32.GetProcAddress.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        k32.GetProcAddress.restype = ctypes.c_void_p
        for cand in (f"{os.getpid()}.dll", "mmr_engine.dll", "mmr_boot.tga"):
            hmod = k32.GetModuleHandleW(cand)
            if hmod and k32.GetProcAddress(hmod, b"mmr_engine_get_abi_version"):
                loader = ctypes.CDLL if calling_convention.lower() == "cdecl" else ctypes.WinDLL
                dll = loader(cand, handle=hmod)
                _LOADED_CACHE[cache_key] = dll
                return dll
    except Exception as exc:
        log_warn(f"[NativeDLL] failed to attach resident mmr_engine.dll: {exc}")
    return None


def load_first_native_dll(
    filenames: Sequence[str],
    *,
    calling_convention: str = "stdcall",
    force: bool = False,
    required_exports: Sequence[str] = (),
) -> Tuple[Optional[Any], Optional[Path]]:
    """Load the first available DLL in priority order that provides required exports."""
    if (not force) and (not in_war3() or sys.maxsize > 2**32):
        return None, None
    for filename in filenames:
        if str(filename).strip().lower() in ("mmr_engine", "mmr_engine.dll"):
            res_dll = load_resident_engine_dll(calling_convention=calling_convention, force=force)
            if res_dll is not None and (not required_exports or all(hasattr(res_dll, name) for name in required_exports)):
                return res_dll, Path("mmr_engine.dll")
        path = find_native_dll(filename)
        if path is None:
            continue
        dll = load_native_dll(filename, calling_convention=calling_convention, force=force)
        if dll is None:
            continue
        if required_exports and any(not hasattr(dll, name) for name in required_exports):
            continue
        return dll, path
    return None, None


__all__ = [
    "find_native_dll",
    "get_native_search_dirs",
    "list_native_dlls",
    "load_native_dll",
    "load_resident_engine_dll",
    "load_first_native_dll",
]
