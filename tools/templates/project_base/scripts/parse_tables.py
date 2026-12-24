"""项目默认表格解析脚本（零第三方依赖，支持 .xlsx 与 .csv）。

用法：
    python scripts/parse_tables.py

约定：
    - 源表格放在项目根目录 `tables/` 下（支持 .xlsx 和 .csv）
    - 第 1 行为字段名（表头）；若某列名为空则自动跳过
    - 以 `#` 开头的行视为注释行（可用来写中文说明），自动跳过
    - 输出到 `src/data/<表名>.json`，并自动生成 `src/data/__init__.py` 供 Python 直接读取
    - .xlsx 若包含多个 Sheet，单 Sheet 用文件名，多 Sheet 用 `<文件名>_<Sheet名>`
"""

from __future__ import annotations

import csv
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple


def _convert_cell(val: str) -> Any:
    """自动将单元格字符串转换为 int / float / bool / JSON / str。"""
    s = val.strip()
    if s == "":
        return ""
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"-?\d+", s):
        try:
            return int(s)
        except ValueError:
            pass
    if re.fullmatch(r"-?\d+\.\d+", s):
        try:
            return float(s)
        except ValueError:
            pass
    if (s.startswith("[") and s.endswith("]")) or (s.startswith("{") and s.endswith("}")):
        try:
            return json.loads(s)
        except Exception:
            pass
    return s


def _col_ref_to_index(ref: str) -> int:
    col = "".join(ch for ch in ref if ch.isalpha()).upper()
    idx = 0
    for ch in col:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _read_csv_rows(path: Path) -> List[List[str]]:
    for enc in ("utf-8-sig", "utf-8", "gbk", "cp936"):
        try:
            with path.open("r", encoding=enc, newline="") as f:
                return [row for row in csv.reader(f)]
        except UnicodeDecodeError:
            continue
    with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        return [row for row in csv.reader(f)]


def _read_xlsx_sheets(path: Path) -> List[Tuple[str, List[List[str]]]]:
    """纯标准库读取 .xlsx 所有工作表（兼容共享字符串、内联字符串与数值）。"""
    ns = {
        "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    }
    sheets_out: List[Tuple[str, List[List[str]]]] = []

    with zipfile.ZipFile(path, "r") as zf:
        # 1. 共享字符串表
        shared_strings: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root_ss.findall("m:si", ns):
                parts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
                shared_strings.append("".join(parts))

        # 2. 解析 workbook 与关系映射
        rel_map: Dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in zf.namelist():
            root_rel = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in root_rel:
                rid = rel.attrib.get("Id", "")
                target = rel.attrib.get("Target", "").lstrip("/")
                if target and not target.startswith("xl/"):
                    target = f"xl/{target}"
                rel_map[rid] = target

        sheet_entries: List[Tuple[str, str]] = []
        if "xl/workbook.xml" in zf.namelist():
            root_wb = ET.fromstring(zf.read("xl/workbook.xml"))
            for sh in root_wb.findall(".//m:sheets/m:sheet", ns):
                name = sh.attrib.get("name", "Sheet1")
                rid = sh.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")
                target = rel_map.get(rid, "")
                if target in zf.namelist():
                    sheet_entries.append((name, target))

        if not sheet_entries:
            for name in sorted(zf.namelist()):
                if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"):
                    sheet_entries.append((Path(name).stem, name))

        # 3. 逐 Sheet 读取单元格
        for sheet_name, xml_path in sheet_entries:
            root_sh = ET.fromstring(zf.read(xml_path))
            rows: List[List[str]] = []
            for row_el in root_sh.findall(".//m:sheetData/m:row", ns):
                row_vals: List[str] = []
                for c_el in row_el.findall("m:c", ns):
                    ref = c_el.attrib.get("r", "")
                    col_idx = _col_ref_to_index(ref) if ref else len(row_vals)
                    while len(row_vals) <= col_idx:
                        row_vals.append("")

                    ctype = c_el.attrib.get("t", "")
                    text_val = ""
                    if ctype == "s":
                        v_el = c_el.find("m:v", ns)
                        if v_el is not None and v_el.text:
                            idx = int(v_el.text)
                            if 0 <= idx < len(shared_strings):
                                text_val = shared_strings[idx]
                    elif ctype == "inlineStr":
                        parts = [t.text or "" for t in c_el.iter() if t.tag.endswith("}t") or t.tag == "t"]
                        text_val = "".join(parts)
                    elif ctype == "b":
                        v_el = c_el.find("m:v", ns)
                        text_val = "true" if (v_el is not None and v_el.text == "1") else "false"
                    else:
                        v_el = c_el.find("m:v", ns)
                        if v_el is not None and v_el.text is not None:
                            text_val = v_el.text
                    row_vals[col_idx] = text_val
                if any(cell.strip() for cell in row_vals):
                    rows.append(row_vals)
            sheets_out.append((sheet_name, rows))

    return sheets_out


def _rows_to_records(rows: List[List[str]]) -> List[Dict[str, Any]]:
    """将二维行转换为字典列表（首行为字段名，忽略以 # 开头的注释行）。"""
    header: List[str] = []
    records: List[Dict[str, Any]] = []
    for row in rows:
        if not row or not any(c.strip() for c in row):
            continue
        first = row[0].strip()
        if first.startswith("#"):
            continue
        if not header:
            header = [c.strip() for c in row]
            continue
        item: Dict[str, Any] = {}
        for i, col_name in enumerate(header):
            if not col_name or col_name.startswith("#"):
                continue
            raw = row[i] if i < len(row) else ""
            item[col_name] = _convert_cell(raw)
        if item:
            records.append(item)
    return records


def _safe_name(name: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name.strip())
    return cleaned.strip("_") or "table"


def _write_data_loader_init(data_dir: Path, table_names: List[str]) -> None:
    """生成 src/data/__init__.py，供游戏逻辑一行直接读取配表。"""
    names_literal = ",\n".join(f'    "{n}"' for n in sorted(table_names))
    code = f'''"""自动生成的配表数据访问层（由 scripts/parse_tables.py 生成，请勿手改）。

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
{names_literal}
]

_CACHE: Dict[str, List[Dict[str, Any]]] = {{}}
_INDEX_CACHE: Dict[tuple[str, str], Dict[Any, Dict[str, Any]]] = {{}}


def reload_tables() -> None:
    """清空内存缓存，供热重载配表时调用。"""
    _CACHE.clear()
    _INDEX_CACHE.clear()


def _read_table_text(name: str) -> str:
    """优先从本地磁盘读取（支持开发期热更），不存在时走 importlib.resources（支持零 LGPL MPAK v1 内存加载）。"""
    filename = f"{{name}}.json"
    if DATA_DIR is not None:
        path = DATA_DIR / filename
        if path.is_file():
            return path.read_text(encoding="utf-8")
    try:
        res = importlib.resources.files(__name__).joinpath(filename)
        return res.read_text(encoding="utf-8")
    except Exception as exc:
        raise FileNotFoundError(f"未找到配表数据文件: {{filename}}") from exc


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
        _INDEX_CACHE[cache_key] = {{r.get(id_field): r for r in rows if id_field in r}}
    return _INDEX_CACHE[cache_key].get(key)
'''
    (data_dir / "__init__.py").write_text(code, encoding="utf-8")


def _sync_static_terrain(project_root: Path) -> None:
    try:
        if __package__:
            from .export_static_terrain import export_static_terrain
        else:
            from export_static_terrain import export_static_terrain

        status, _, summary = export_static_terrain(project_root)
        if status == "ok":
            print(f"[OK] {summary}")
    except Exception as exc:
        print(f"[WARN] 静态地形高度表导出失败: {exc}")


def main() -> int:
    project_root = Path(__file__).resolve().parent.parent
    tables_dir = project_root / "tables"
    data_dir = (project_root / "src" / "data") if (project_root / "src").is_dir() else (project_root / "data")
    data_dir.mkdir(parents=True, exist_ok=True)

    if not tables_dir.is_dir():
        print(f"[WARN] 未找到 tables 目录: {tables_dir}")
        _write_data_loader_init(data_dir, [])
        _sync_static_terrain(project_root)
        return 0

    generated: List[str] = []
    files = sorted(
        p for p in tables_dir.rglob("*")
        if p.is_file() and not p.name.startswith("~$") and p.suffix.lower() in {".csv", ".xlsx"}
    )

    for fp in files:
        rel_stem = _safe_name("_".join(fp.relative_to(tables_dir).with_suffix("").parts))
        if fp.suffix.lower() == ".csv":
            rows = _read_csv_rows(fp)
            records = _rows_to_records(rows)
            out_path = data_dir / f"{rel_stem}.json"
            out_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
            generated.append(rel_stem)
            print(f"[OK] 解析 CSV: {fp.name} -> {out_path.name} ({len(records)} 行)")
        elif fp.suffix.lower() == ".xlsx":
            sheets = _read_xlsx_sheets(fp)
            non_empty = [(sname, _rows_to_records(rows)) for sname, rows in sheets]
            non_empty = [(sname, recs) for sname, recs in non_empty if recs]
            for sname, recs in non_empty:
                tname = rel_stem if len(non_empty) == 1 else f"{rel_stem}_{_safe_name(sname)}"
                out_path = data_dir / f"{tname}.json"
                out_path.write_text(json.dumps(recs, ensure_ascii=False, indent=2), encoding="utf-8")
                generated.append(tname)
                print(f"[OK] 解析 XLSX: {fp.name}[{sname}] -> {out_path.name} ({len(recs)} 行)")

    _write_data_loader_init(data_dir, generated)
    _sync_static_terrain(project_root)
    print(f"[DONE] 表格解析完成，共生成 {len(generated)} 份数据表到 {data_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
