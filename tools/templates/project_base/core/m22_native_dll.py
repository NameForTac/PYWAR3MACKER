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
from typing import Any, Dict, List, Optional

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
    here = Path(__file__).resolve()
    for cand in (
        here.parents[1] / "native",
        here.parents[2] / "src" / "native",
        Path.cwd() / "native",
    ):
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
    """加载并缓存 32 位原生扩展 DLL（支持 `stdcall`/`WinDLL` 与 `cdecl`/`CDLL`，离线 64 位单测静默返回 None）。"""
    if (not force) and (not in_war3() or sys.maxsize > 2**32):
        return None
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
        log_warn(f"[NativeDLL] 加载 {fp.name} 失败: {exc}")
        return None


__all__ = [
    "find_native_dll",
    "get_native_search_dirs",
    "list_native_dlls",
    "load_native_dll",
]
