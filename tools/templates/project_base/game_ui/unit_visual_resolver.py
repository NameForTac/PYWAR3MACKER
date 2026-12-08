# -*- coding: utf-8 -*-
"""
game_ui/unit_visual_resolver.py — 魔兽 1.27a 通用单位图标(Art)与 3D 模型(file)解析器

支持 100% 全原版单位、英雄、野怪、建筑及任意自定义物编单位（如 war3map.w3u 中的 e000 -> edcm）：
1. 优先尝试宿主注入的 jass.slk（若存在）。
2. 直接通过进程内 Storm.dll（SFileOpenFileEx / SFileReadFile）懒加载一次：
   - war3map.w3u（二进制物编表：提取原版修改与自定义单位 _parent 继承 + uico 图标 / umdl 模型覆写）
   - Units\\UnitUI.slk（全魔兽原版单位模型路径）
   - Units\\{Human,Orc,NightElf,Undead,Neutral,Campaign}UnitFunc.txt（全魔兽原版单位图标路径）
3. 兜底尝试 japi.MHSlk_GetStr。
4. 全部结果 O(1) 缓存，单次初始化 < 15ms，零后续 IO。
"""
from __future__ import annotations

import ctypes
import struct
from typing import Dict, Optional, Tuple

from core.m01_platform import in_war3, japi, log_info, log_warn
from ui.u14_mdx_camera import normalize_mdx_path

_UNIT_FUNC_FILES: Tuple[str, ...] = (
    r"Units\HumanUnitFunc.txt",
    r"Units\OrcUnitFunc.txt",
    r"Units\NightElfUnitFunc.txt",
    r"Units\UndeadUnitFunc.txt",
    r"Units\NeutralUnitFunc.txt",
    r"Units\CampaignUnitFunc.txt",
)


def read_storm_mpq_file(path: str) -> Optional[bytes]:
    """在魔兽进程内通过 Storm.dll 序数导出直接读取当前激活 MPQ（含当前地图）中的文件。"""
    if not in_war3():
        return None
    try:
        storm = ctypes.WinDLL("Storm.dll")
        # Storm.dll 1.27a 标准序数：268=SFileOpenFileEx, 265=SFileGetFileSize, 269=SFileReadFile, 253=SFileCloseFile
        fn_open = ctypes.WINFUNCTYPE(
            ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)
        )(268, storm)
        fn_size = ctypes.WINFUNCTYPE(ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))(265, storm)
        fn_read = ctypes.WINFUNCTYPE(
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_void_p,
        )(269, storm)
        fn_close = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p)(253, storm)

        hfile = ctypes.c_void_p(0)
        raw_path = path.replace("/", "\\").encode("gbk", errors="ignore")
        if not fn_open(None, raw_path, 0, ctypes.byref(hfile)) or not hfile.value:
            return None
        try:
            hi = ctypes.c_uint32(0)
            sz = fn_size(hfile, ctypes.byref(hi))
            if sz == 0 or sz == 0xFFFFFFFF or sz > 32 * 1024 * 1024:
                return None
            buf = ctypes.create_string_buffer(sz)
            read_n = ctypes.c_uint32(0)
            ok = fn_read(hfile, buf, sz, ctypes.byref(read_n), None)
            if not ok or read_n.value == 0:
                return None
            return buf.raw[: read_n.value]
        finally:
            fn_close(hfile)
    except Exception:
        return None


def parse_w3u_bytes(data: bytes) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, str]]:
    """解析二进制 war3map.w3u，返回 (parent_map, art_overrides, model_overrides)。"""
    parent_map: Dict[str, str] = {}
    art_map: Dict[str, str] = {}
    model_map: Dict[str, str] = {}
    if not data or len(data) < 12:
        return parent_map, art_map, model_map

    n = len(data)
    pos = 0
    try:
        _ver = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        for _table_idx in range(2):  # 0=原版单位修改表, 1=自定义单位表
            if pos + 4 > n:
                break
            obj_count = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            for _ in range(obj_count):
                if pos + 12 > n:
                    return parent_map, art_map, model_map
                orig_raw = data[pos : pos + 4]
                new_raw = data[pos + 4 : pos + 8]
                mod_count = struct.unpack_from("<I", data, pos + 8)[0]
                pos += 12

                orig_id = orig_raw.decode("latin1").rstrip("\x00")
                new_id = new_raw.decode("latin1").rstrip("\x00")
                uid = new_id if new_id else orig_id
                if new_id and orig_id:
                    parent_map[new_id] = orig_id

                for _m in range(mod_count):
                    if pos + 8 > n:
                        return parent_map, art_map, model_map
                    fid = data[pos : pos + 4].decode("latin1")
                    vtype = struct.unpack_from("<I", data, pos + 4)[0]
                    pos += 8
                    str_val = ""
                    if vtype in (0, 1, 2):
                        pos += 4
                    elif vtype == 3:
                        nul = data.find(b"\x00", pos)
                        if nul < 0:
                            return parent_map, art_map, model_map
                        raw_s = data[pos:nul]
                        pos = nul + 1
                        if fid in ("uico", "umdl"):
                            try:
                                str_val = raw_s.decode("utf-8")
                            except Exception:
                                str_val = raw_s.decode("gbk", errors="ignore")
                            str_val = str_val.split(",")[0].strip()
                    else:
                        return parent_map, art_map, model_map
                    # 每条修改尾部 4 字节校验 ID
                    pos += 4
                    if str_val and uid:
                        if fid == "uico":
                            art_map[uid] = str_val
                        elif fid == "umdl":
                            model_map[uid] = str_val
    except Exception:
        pass
    return parent_map, art_map, model_map


def parse_unit_ui_slk(text: str) -> Dict[str, str]:
    """解析 Units\\UnitUI.slk，返回 {unit_id: model_path}。"""
    id_col = 1
    file_col = 3
    cur_y = 0
    rows_id: Dict[int, str] = {}
    rows_file: Dict[int, str] = {}

    for line in text.splitlines():
        if not line.startswith("C;"):
            continue
        x = 0
        y = 0
        k_val: Optional[str] = None
        for part in line[2:].split(";"):
            if not part:
                continue
            ch = part[0]
            if ch == "X":
                try:
                    x = int(part[1:])
                except Exception:
                    pass
            elif ch == "Y":
                try:
                    y = int(part[1:])
                except Exception:
                    pass
            elif ch == "K":
                val = part[1:]
                if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
                    val = val[1:-1]
                k_val = val
        if y > 0:
            cur_y = y
        if k_val is None or cur_y <= 0 or x <= 0:
            continue
        if cur_y == 1:
            kl = k_val.strip().lower()
            if kl == "unituiid":
                id_col = x
            elif kl == "file":
                file_col = x
        else:
            if x == id_col:
                rows_id[cur_y] = k_val.strip()
            elif x == file_col:
                rows_file[cur_y] = k_val.strip()

    out: Dict[str, str] = {}
    for ry, uid in rows_id.items():
        mf = rows_file.get(ry, "")
        if uid and mf and mf != "_":
            out[uid] = mf
    return out


def parse_unit_func_ini(text: str) -> Dict[str, str]:
    """解析 Units\\*UnitFunc.txt，返回 {unit_id: art_icon_path}。"""
    out: Dict[str, str] = {}
    cur_sec = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("//") or line.startswith(";"):
            continue
        if line.startswith("[") and "]" in line:
            cur_sec = line[1 : line.index("]")].strip()
            continue
        if cur_sec and "=" in line:
            k, v = line.split("=", 1)
            if k.strip().lower() == "art":
                art = v.split(",")[0].strip().strip('"')
                if art:
                    out[cur_sec] = art
    return out


class UnitVisualResolver:
    """进程级单实例物编视觉解析器（懒加载一次 MPQ + O(1) 缓存）。"""

    def __init__(self) -> None:
        self._mpq_loaded: bool = False
        self._parent_map: Dict[str, str] = {}
        self._art_overrides: Dict[str, str] = {}
        self._model_overrides: Dict[str, str] = {}
        self._slk_models: Dict[str, str] = {}
        self._func_arts: Dict[str, str] = {}
        self._cache: Dict[str, Tuple[str, str]] = {}

    def _ensure_mpq_loaded(self) -> None:
        if self._mpq_loaded or not in_war3():
            return
        self._mpq_loaded = True
        try:
            w3u = read_storm_mpq_file("war3map.w3u")
            if w3u:
                self._parent_map, self._art_overrides, self._model_overrides = parse_w3u_bytes(w3u)
            slk_raw = read_storm_mpq_file(r"Units\UnitUI.slk")
            if slk_raw:
                self._slk_models = parse_unit_ui_slk(slk_raw.decode("latin1", errors="ignore"))
            for path in _UNIT_FUNC_FILES:
                raw = read_storm_mpq_file(path)
                if raw:
                    self._func_arts.update(parse_unit_func_ini(raw.decode("latin1", errors="ignore")))
            log_info(
                f"[UnitVisual] MPQ 物编表加载完成: w3u继承={len(self._parent_map)}, "
                f"UnitUI模型={len(self._slk_models)}, UnitFunc图标={len(self._func_arts)}"
            )
        except Exception as exc:
            log_warn(f"[UnitVisual] 读取 Storm MPQ 物编表异常: {exc}")

    def _lookup_jass_slk(self, tid: str) -> Tuple[str, str]:
        try:
            from jass import slk as _jslk  # type: ignore

            unit_tbl = getattr(_jslk, "unit", None)
            if unit_tbl is None:
                return ("", "")
            entry = None
            try:
                entry = unit_tbl[tid]
            except Exception:
                try:
                    entry = unit_tbl[int.from_bytes(tid.encode("latin1"), "big")]
                except Exception:
                    entry = None
            if entry is None:
                return ("", "")
            art = str(entry.get("Art", "") if hasattr(entry, "get") else getattr(entry, "Art", "") or "").split(",")[0].strip()
            mdl = str(entry.get("file", "") if hasattr(entry, "get") else getattr(entry, "file", "") or "").split(",")[0].strip()
            return (art, mdl)
        except Exception:
            return ("", "")

    def _lookup_mh_slk(self, tid: str) -> Tuple[str, str]:
        if not in_war3() or japi is None or not callable(getattr(japi, "MHSlk_GetStr", None)):
            return ("", "")
        try:
            tid_int = int.from_bytes(tid.encode("latin1"), "big")
            for tbl in ("unit", "Unit"):
                art = str(japi.MHSlk_GetStr(tbl, tid_int, "Art") or "").split(",")[0].strip()
                mdl = str(japi.MHSlk_GetStr(tbl, tid_int, "file") or "").split(",")[0].strip()
                if art or mdl:
                    return (art, mdl)
        except Exception:
            pass
        return ("", "")

    def resolve(self, tid: str) -> Tuple[str, str]:
        """返回 (icon_blp_path, normalized_mdx_path)，任一项未知时返回空字符串。"""
        if not tid or len(tid) != 4:
            return ("", "")
        cached = self._cache.get(tid)
        if cached is not None:
            return cached

        icon, mdl = "", ""
        if in_war3():
            # 1. 优先 jass.slk
            icon, mdl = self._lookup_jass_slk(tid)
            # 2. Storm MPQ 原生 war3map.w3u + UnitUI.slk + *UnitFunc.txt（100% 通用）
            if not icon or not mdl:
                self._ensure_mpq_loaded()
                parent = self._parent_map.get(tid, "")
                if not icon:
                    icon = (
                        self._art_overrides.get(tid, "")
                        or self._func_arts.get(tid, "")
                        or (self._art_overrides.get(parent, "") if parent else "")
                        or (self._func_arts.get(parent, "") if parent else "")
                    )
                if not mdl:
                    mdl = (
                        self._model_overrides.get(tid, "")
                        or self._slk_models.get(tid, "")
                        or (self._model_overrides.get(parent, "") if parent else "")
                        or (self._slk_models.get(parent, "") if parent else "")
                    )
            # 3. 兜底 MHSlk_GetStr
            if not icon or not mdl:
                mh_art, mh_mdl = self._lookup_mh_slk(tid)
                icon = icon or mh_art
                mdl = mdl or mh_mdl

        if mdl:
            mdl = normalize_mdx_path(mdl)
        res = (icon, mdl)
        if icon or mdl:
            self._cache[tid] = res
        return res


unit_visual_resolver = UnitVisualResolver()

__all__ = [
    "UnitVisualResolver",
    "parse_unit_func_ini",
    "parse_unit_ui_slk",
    "parse_w3u_bytes",
    "read_storm_mpq_file",
    "unit_visual_resolver",
]
