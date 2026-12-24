"""自动生成的配表数据访问层（由 scripts/parse_tables.py 生成，请勿手改）。

用法示例:
    from data import load_table, get_row

    rows = load_table("example_items")
    sword = get_row("example_items", "I001")
"""

from __future__ import annotations

import importlib.resources
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

DATA_DIR = Path(__file__).resolve().parent if "__file__" in globals() and __file__ else None
TABLE_NAMES = [
    "example_items"
]

_CACHE: Dict[str, List[Dict[str, Any]]] = {}
_INDEX_CACHE: Dict[tuple[str, str], Dict[Any, Dict[str, Any]]] = {}


def reload_tables() -> None:
    """清空内存缓存，供热重载配表时调用。"""
    _CACHE.clear()
    _INDEX_CACHE.clear()


def _read_table_text(name: str) -> str:
    """优先从本地磁盘读取（支持开发期热更），不存在时走 importlib.resources（支持零 LGPL MPAK v1 内存加载）。"""
    filename = f"{name}.json"
    if DATA_DIR is not None:
        path = DATA_DIR / filename
        if path.is_file():
            return path.read_text(encoding="utf-8")
    try:
        res = importlib.resources.files(__name__).joinpath(filename)
        return res.read_text(encoding="utf-8")
    except Exception as exc:
        raise FileNotFoundError(f"未找到配表数据文件: {filename}") from exc


def load_table(name: str, force_reload: bool = False) -> List[Dict[str, Any]]:
    """按表名读取完整行列表。"""
    if force_reload or name not in _CACHE:
        _CACHE[name] = json.loads(_read_table_text(name))
        for k in list(_INDEX_CACHE.keys()):
            if k[0] == name:
                del _INDEX_CACHE[k]
    return _CACHE[name]


def get_row(name: str, key: Any, id_field: str = "id") -> Optional[Dict[str, Any]]:
    """按主键字段（默认 id）O(1) 查询单行配置。"""
    cache_key = (name, id_field)
    if cache_key not in _INDEX_CACHE:
        rows = load_table(name)
        _INDEX_CACHE[cache_key] = {r.get(id_field): r for r in rows if id_field in r}
    return _INDEX_CACHE[cache_key].get(key)
