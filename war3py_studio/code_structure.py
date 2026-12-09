"""魔兽3 Python 地图代码结构分析、AST 符号大纲、依赖关系、物编/地形双向引用与脚手架引擎。"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .object_editor.store import OBJECT_CATEGORIES, load_base_templates, load_map_objects
from .terrain_editor.store import load_w3r

LAYER_ORDER: Tuple[Tuple[str, str], ...] = (
    ("trigger", "🎯 触发入口"),
    ("gameplay", "⚔ 玩法系统"),
    ("game_ui", "🖥 游戏界面"),
    ("data", "📊 数据与配表"),
    ("design", "📝 策划文档"),
    ("other", "📁 项目文件"),
    ("framework", "⚙ 底层引擎框架"),
)

_IGNORED_DIRS: Set[str] = {
    ".git",
    ".vscode",
    "__pycache__",
    "dist",
    "build",
    "node_modules",
    ".w3pack_cache",
    ".pytest_cache",
    "map_lni",
    "outputs",
}

_FRAMEWORK_TOP_DIRS: Set[str] = {
    "core",
    "combat",
    "ui",
    "utils",
    "tools",
    "war3",
    "ac",
    "jass",
    "types",
    "assets",
    "docs",
}
_FRAMEWORK_ROOT_FILES: Set[str] = {
    "async_engine.py",
    "bootstrap.py",
    "debug.py",
    "test.py",
    "test_debug.py",
    "verify_packages.py",
    "__init__.py",
}

_TRACKED_EXTS: Set[str] = {".py", ".csv", ".json", ".toml", ".md", ".txt"}

# 标准魔兽自定义物编 ID 格式：首字母 + 第2位数字 + 后2位字母数字（如 h001, H00A, A012, I003, B001, R001, e000）
_WAR3_CUSTOM_ID_RE = re.compile(r"^[A-Za-z][0-9][A-Za-z0-9]{2}$")
# 泛化 4 字符码（仅在明确物编上下文中使用）
_RAWCODE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{3}$")

# 明确表示物编 ID 的语义上下文关键词（变量名、关键字参数、函数调用名）
_OBJECT_CTX_RE = re.compile(
    r"(?:unit|hero|ability|skill|spell|item|equip|buff|upgrade|tech|doodad|destruct|rawcode|fourcc|"
    r"type_id|obj_id|unit_id|item_id|abil_id|ability_id|buff_id|skill_id|hero_id|_parent|"
    r"create_unit|add_ability|create_item|has_buff|issue_order)",
    re.IGNORECASE,
)

# 常见非物编 4 字符（版本号、UI 编号、颜色/编码、英文词等）
_NON_OBJECT_CODES: Set[str] = {
    "utf8", "gbk0", "sha1", "md50", "ipv4", "ipv6", "dx90", "dx11", "gl20", "gl30",
    "mp30", "wav0", "png0", "jpg0", "blp1", "blp2", "mdx0", "mdl0", "w3x0", "w3m0",
    "v100", "v200", "v300", "win3", "py31", "x860", "x640", "rgb8", "rgba", "argb",
    "bgra", "http", "json", "toml", "yaml", "html", "none", "null", "true", "false",
    "name", "desc", "text", "type", "kind", "mode", "size", "left", "top0", "base",
    "unit", "item", "hero", "buff", "gold", "wood", "mana", "life", "time", "wave",
    "boss", "room", "shop", "loot", "data", "info", "list", "dict", "code", "path",
    "file", "line", "icon", "skin", "font", "view", "page", "menu", "tabs", "main",
}
_NON_OBJ_PREFIX_RE = re.compile(r"^(?:v\d{3}|p\d{2,3}|t\d{3}|q\d{3}|f\d{3}|k\d{3})$", re.IGNORECASE)
_REGION_PREFIX_RE = re.compile(r"^(?:Region_\d+|gg_rct_[A-Za-z0-9_]+)$")

_IGNORE_FILE_NAME = ".war3py_code_ignore.json"


@dataclass
class SymbolInfo:
    name: str
    kind: str  # "class" | "function" | "method"
    line_no: int
    signature: str = ""
    doc: str = ""
    parent_class: str = ""


@dataclass
class CodeRefItem:
    kind: str  # "object" | "region"
    ref_id: str
    status: str  # "custom" | "base" | "region" | "missing"
    display_name: str
    category: str  # unit/item/ability/buff/upgrade/destructable/doodad/region/unknown
    file_rel: str
    line_no: int
    line_text: str = ""


@dataclass
class FileStructureInfo:
    path: Path
    rel_path: str
    layer: str
    ext: str
    line_count: int = 0
    summary: str = ""
    symbols: List[SymbolInfo] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)
    internal_deps: List[str] = field(default_factory=list)   # 解析出的本项目内被依赖文件 rel_path
    imported_by: List[str] = field(default_factory=list)     # 本项目内引用了本文件的 rel_path
    syntax_error: str = ""
    syntax_error_line: int = 0
    refs: List[CodeRefItem] = field(default_factory=list)

    @property
    def missing_ref_count(self) -> int:
        return sum(1 for r in self.refs if r.status == "missing")


@dataclass
class ProjectStructureReport:
    project_dir: Path
    files: List[FileStructureInfo] = field(default_factory=list)
    refs: List[CodeRefItem] = field(default_factory=list)
    known_custom_objects: Dict[str, Tuple[str, str]] = field(default_factory=dict)  # oid -> (cat, name)
    known_base_objects: Dict[str, Tuple[str, str]] = field(default_factory=dict)    # oid -> (cat, name)
    known_regions: Set[str] = field(default_factory=set)
    ignored_ids: Set[str] = field(default_factory=set)

    @property
    def py_file_count(self) -> int:
        return sum(1 for f in self.files if f.ext == ".py")

    @property
    def total_py_lines(self) -> int:
        return sum(f.line_count for f in self.files if f.ext == ".py")

    @property
    def syntax_error_count(self) -> int:
        return sum(1 for f in self.files if f.syntax_error)

    @property
    def missing_ref_count(self) -> int:
        return sum(1 for r in self.refs if r.status == "missing")

    @property
    def unique_missing_ids(self) -> int:
        return len({r.ref_id for r in self.refs if r.status == "missing"})


def load_ignored_ref_ids(project_dir: Path) -> Set[str]:
    p = project_dir / _IGNORE_FILE_NAME
    if not p.is_file():
        return set()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("ignored_ids"), list):
            return {str(x) for x in data["ignored_ids"] if x}
    except Exception:
        pass
    return set()


def save_ignored_ref_ids(project_dir: Path, ignored_ids: Set[str]) -> None:
    p = project_dir / _IGNORE_FILE_NAME
    payload = {"ignored_ids": sorted(ignored_ids)}
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _classify_layer(rel_parts: Tuple[str, ...]) -> str:
    if not rel_parts:
        return "other"
    p0 = rel_parts[0].lower()
    p1 = rel_parts[1].lower() if len(rel_parts) >= 2 else ""

    if p0 == "src":
        if len(rel_parts) == 2 and p1 in _FRAMEWORK_ROOT_FILES:
            return "framework"
        if p1 == "trigger":
            return "trigger"
        if p1 == "gameplay":
            return "gameplay"
        if p1 == "game_ui":
            return "game_ui"
        if p1 in ("data", "tables"):
            return "data"
        if p1 in _FRAMEWORK_TOP_DIRS:
            return "framework"
        return "other"
    if p0 == "trigger":
        return "trigger"
    if p0 == "gameplay":
        return "gameplay"
    if p0 == "game_ui":
        return "game_ui"
    if p0 in ("tables", "data"):
        return "data"
    if p0 == "design":
        return "design"
    if p0 in _FRAMEWORK_TOP_DIRS:
        return "framework"
    if len(rel_parts) == 1:
        fname = rel_parts[0].lower()
        if fname in _FRAMEWORK_ROOT_FILES:
            return "framework"
    return "other"


_SUMMARY_PATH_PREFIX_RE = re.compile(
    r"^(?:"
    r"[A-Za-z0-9_.\u4e00-\u9fff-]+(?:/[A-Za-z0-9_.\u4e00-\u9fff-]+)+"  # 含斜杠路径，如 gameplay/boss_ai.py 或 trigger/玩法
    r"|[A-Za-z0-9_.\u4e00-\u9fff-]+\.(?:py|md|csv|json|txt|toml)"     # 带扩展名文件名，如 boss_ai.py
    r"|[A-Za-z_][A-Za-z0-9_]*"                                         # 裸英文模块名，如 gameplay
    r")\s*(?:—+|–+|-+|[:：|·])\s*"
)


def _clean_summary_text(raw: str) -> str:
    """剥离 docstring 开头重复的文件路径/模块名前缀，让窄列直接显示中文职责。"""
    s = (raw or "").strip()
    if not s:
        return ""
    cleaned = _SUMMARY_PATH_PREFIX_RE.sub("", s, count=1).strip()
    if cleaned:
        s = cleaned
    return s[:90]


def _first_doc_line(node: ast.AST) -> str:
    try:
        doc = ast.get_docstring(node) or ""
    except Exception:
        doc = ""
    for ln in doc.splitlines():
        s = ln.strip()
        if s:
            return _clean_summary_text(s)
    return ""


def _format_args(args: ast.arguments) -> str:
    names: List[str] = []
    for a in args.posonlyargs:
        names.append(a.arg)
    if args.posonlyargs:
        names.append("/")
    for a in args.args:
        names.append(a.arg)
    if args.vararg:
        names.append(f"*{args.vararg.arg}")
    elif args.kwonlyargs:
        names.append("*")
    for a in args.kwonlyargs:
        names.append(a.arg)
    if args.kwarg:
        names.append(f"**{args.kwarg.arg}")
    sig = ", ".join(names)
    return f"({sig})" if len(sig) <= 48 else f"({sig[:45]}...)"


def _collect_known_map_ids(
    lni_dir: Optional[Path],
    tools_dir: Optional[Path],
) -> Tuple[Dict[str, Tuple[str, str]], Dict[str, Tuple[str, str]], Set[str]]:
    custom_map: Dict[str, Tuple[str, str]] = {}
    base_map: Dict[str, Tuple[str, str]] = {}
    region_names: Set[str] = set()

    for cat_tuple in OBJECT_CATEGORIES:
        cat_key = cat_tuple[0]
        base_dict: Dict[str, Dict[str, str]] = {}
        if tools_dir is not None and tools_dir.is_dir():
            try:
                base_dict = load_base_templates(tools_dir, cat_key)
                for oid, meta in base_dict.items():
                    if oid not in base_map:
                        base_map[oid] = (cat_key, meta.get("name", "") or oid)
            except Exception:
                base_dict = {}
        if lni_dir is not None and lni_dir.is_dir():
            try:
                entries = load_map_objects(lni_dir, cat_key)
                for e in entries:
                    custom_map[e.obj_id] = (cat_key, e.display_name(base_dict))
            except Exception:
                pass

    if lni_dir is not None and lni_dir.is_dir():
        w3r_path = lni_dir / "map" / "war3map.w3r"
        if w3r_path.is_file():
            try:
                for r in load_w3r(w3r_path):
                    if r.name:
                        region_names.add(r.name)
                        region_names.add(f"gg_rct_{r.name.replace(' ', '_')}")
            except Exception:
                pass

    return custom_map, base_map, region_names


def _analyze_python_file(
    path: Path,
    rel_path: str,
    layer: str,
    custom_objs: Dict[str, Tuple[str, str]],
    base_objs: Dict[str, Tuple[str, str]],
    known_regions: Set[str],
    ignored_ids: Set[str],
    scan_refs: bool,
) -> FileStructureInfo:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return FileStructureInfo(path=path, rel_path=rel_path, layer=layer, ext=".py", syntax_error=str(exc))

    lines = text.splitlines()
    info = FileStructureInfo(
        path=path,
        rel_path=rel_path,
        layer=layer,
        ext=".py",
        line_count=len(lines),
    )

    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        info.syntax_error = f"语法错误 (第 {exc.lineno or 1} 行): {exc.msg}"
        info.syntax_error_line = int(exc.lineno or 1)
        return info

    info.summary = _first_doc_line(tree)

    # 提取顶层类、方法、函数与 import
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            info.symbols.append(
                SymbolInfo(
                    name=node.name,
                    kind="class",
                    line_no=node.lineno,
                    signature="",
                    doc=_first_doc_line(node),
                )
            )
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    info.symbols.append(
                        SymbolInfo(
                            name=child.name,
                            kind="method",
                            line_no=child.lineno,
                            signature=_format_args(child.args),
                            doc=_first_doc_line(child),
                            parent_class=node.name,
                        )
                    )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            info.symbols.append(
                SymbolInfo(
                    name=node.name,
                    kind="function",
                    line_no=node.lineno,
                    signature=_format_args(node.args),
                    doc=_first_doc_line(node),
                )
            )

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                info.imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            prefix = "." * int(node.level or 0)
            if mod:
                info.imports.append(f"{prefix}{mod}")
            for alias in node.names:
                if alias.name and alias.name != "*":
                    full = f"{prefix}{mod}.{alias.name}" if mod else f"{prefix}{alias.name}"
                    info.imports.append(full)

    # 扫描业务脚本中的物编 4 字符 ID 与地图区域名引用（结合上下文去误报）
    if scan_refs:
        seen_on_line: Set[Tuple[int, str]] = set()
        # 跳过纯 docstring 常量节点
        doc_nodes: Set[int] = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
                    doc_nodes.add(id(n.body[0].value))

        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            if id(node) in doc_nodes:
                continue
            val = node.value
            ln = int(getattr(node, "lineno", 1) or 1)
            if not val or len(val) > 64 or val in ignored_ids:
                continue
            if (ln, val) in seen_on_line:
                continue
            line_txt = lines[ln - 1].strip()[:110] if 1 <= ln <= len(lines) else ""
            has_obj_ctx = bool(_OBJECT_CTX_RE.search(line_txt))

            # 1. 精确命中地图自定义物编
            if val in custom_objs:
                cat, nm = custom_objs[val]
                info.refs.append(CodeRefItem("object", val, "custom", nm, cat, rel_path, ln, line_txt))
                seen_on_line.add((ln, val))
                continue

            # 2. 精确命中原版 1.27a 物编（4 字符，排除普通英文词）
            if len(val) == 4 and val in base_objs and val.lower() not in _NON_OBJECT_CODES:
                cat, nm = base_objs[val]
                info.refs.append(CodeRefItem("object", val, "base", nm, cat, rel_path, ln, line_txt))
                seen_on_line.add((ln, val))
                continue

            # 3. 精确命中地图区域名或标准区域前缀
            if val in known_regions:
                info.refs.append(CodeRefItem("region", val, "region", val, "region", rel_path, ln, line_txt))
                seen_on_line.add((ln, val))
                continue
            if _REGION_PREFIX_RE.match(val):
                info.refs.append(CodeRefItem("region", val, "missing", "未在 war3map.w3r 中定义", "region", rel_path, ln, line_txt))
                seen_on_line.add((ln, val))
                continue

            # 4. 严格判定悬空自定义物编 ID（标准 War3 自定义格式 [A-Za-z][0-9][A-Za-z0-9]{2}，或在明确物编语义上下文中的 4 字符码）
            if len(val) == 4 and val.lower() not in _NON_OBJECT_CODES and not _NON_OBJ_PREFIX_RE.match(val):
                if _WAR3_CUSTOM_ID_RE.match(val) or (has_obj_ctx and _RAWCODE_RE.match(val) and any(ch.isdigit() for ch in val)):
                    info.refs.append(CodeRefItem("object", val, "missing", "未在物编中定义", "unknown", rel_path, ln, line_txt))
                    seen_on_line.add((ln, val))

    return info


def _resolve_internal_dependencies(files: List[FileStructureInfo]) -> None:
    """将每个 .py 文件的 import 解析为项目内部文件依赖（internal_deps 与 imported_by）。"""
    # 建立模块名 -> rel_path 映射（支持 src.gameplay.boss_ai 与 gameplay.boss_ai 两种导入根）
    mod_to_rel: Dict[str, str] = {}
    for f in files:
        if f.ext != ".py":
            continue
        p = Path(f.rel_path)
        parts = list(p.with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        if not parts:
            continue
        full_mod = ".".join(parts)
        mod_to_rel[full_mod] = f.rel_path
        if parts[0] == "src" and len(parts) > 1:
            mod_to_rel[".".join(parts[1:])] = f.rel_path

    by_rel = {f.rel_path: f for f in files}
    for f in files:
        if f.ext != ".py" or not f.imports:
            continue
        cur_parts = list(Path(f.rel_path).parent.parts)
        deps_set: Set[str] = set()
        for imp in f.imports:
            if not imp:
                continue
            target_mod = imp
            if imp.startswith("."):
                dots = len(imp) - len(imp.lstrip("."))
                rest = imp.lstrip(".")
                up = dots - 1
                base_parts = cur_parts[: max(0, len(cur_parts) - up)]
                target_mod = ".".join(base_parts + ([rest] if rest else []))
            # 精确匹配或父模块匹配
            cand = mod_to_rel.get(target_mod)
            if cand is None and "." in target_mod:
                cand = mod_to_rel.get(target_mod.rsplit(".", 1)[0])
            if cand and cand != f.rel_path:
                deps_set.add(cand)
        f.internal_deps = sorted(deps_set)
        for dep_rel in f.internal_deps:
            if dep_rel in by_rel:
                by_rel[dep_rel].imported_by.append(f.rel_path)

    for f in files:
        if f.imported_by:
            f.imported_by = sorted(set(f.imported_by))


_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")


def _extract_markdown_headings(lines: List[str]) -> List[SymbolInfo]:
    """提取 Markdown 文档中的标题（跳过代码块内的 # 注释）。"""
    headings: List[SymbolInfo] = []
    in_fence = False
    for idx, ln in enumerate(lines, start=1):
        stripped = ln.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = _MD_HEADING_RE.match(stripped)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            if title:
                headings.append(
                    SymbolInfo(
                        name=title,
                        kind="heading",
                        line_no=idx,
                        signature=f"H{level}",
                    )
                )
    return headings


def scan_project_structure(
    project_dir: Path,
    lni_dir: Optional[Path] = None,
    tools_dir: Optional[Path] = None,
) -> ProjectStructureReport:
    """扫描项目目录，返回分层文件树、AST 符号大纲、模块双向依赖与代码↔物编/区域双向引用报告。"""
    report = ProjectStructureReport(project_dir=project_dir)
    if not project_dir.is_dir():
        return report

    ignored_ids = load_ignored_ref_ids(project_dir)
    custom_objs, base_objs, known_regions = _collect_known_map_ids(lni_dir, tools_dir)
    report.known_custom_objects = custom_objs
    report.known_base_objects = base_objs
    report.known_regions = known_regions
    report.ignored_ids = ignored_ids

    layer_rank = {k: i for i, (k, _) in enumerate(LAYER_ORDER)}
    collected: List[FileStructureInfo] = []

    for root_s, dirs, filenames in os.walk(project_dir):
        dirs[:] = sorted(
            d for d in dirs if d not in _IGNORED_DIRS and not d.startswith(".venv") and not d.startswith("_stage")
        )
        root_p = Path(root_s)
        for fn in sorted(filenames):
            fp = root_p / fn
            if fn == _IGNORE_FILE_NAME or fn.startswith(".war3py_"):
                continue
            ext = fp.suffix.lower()
            if ext not in _TRACKED_EXTS:
                continue
            try:
                rel = fp.relative_to(project_dir)
            except ValueError:
                continue
            rel_str = rel.as_posix()
            layer = _classify_layer(rel.parts)

            if ext == ".py":
                scan_refs = layer in ("trigger", "gameplay", "game_ui", "data", "other")
                finfo = _analyze_python_file(
                    fp, rel_str, layer, custom_objs, base_objs, known_regions, ignored_ids, scan_refs
                )
            else:
                md_syms: List[SymbolInfo] = []
                try:
                    raw_text = fp.read_text(encoding="utf-8", errors="ignore")
                    raw_lines = raw_text.splitlines()
                    lcnt = len(raw_lines)
                    if ext == ".json":
                        try:
                            jobj = json.loads(raw_text)
                            if isinstance(jobj, dict):
                                first_non_empty = f"JSON 配置 ({len(jobj)} 项)"
                            elif isinstance(jobj, list):
                                first_non_empty = f"JSON 列表 ({len(jobj)} 条)"
                            else:
                                first_non_empty = "JSON 配置"
                        except Exception:
                            first_non_empty = "JSON 配置"
                    else:
                        if ext == ".md":
                            md_syms = _extract_markdown_headings(raw_lines)
                        first_non_empty = next(
                            (_clean_summary_text(ln.strip().lstrip("#").strip()) for ln in raw_lines if ln.strip()),
                            "",
                        )
                except Exception:
                    lcnt = 0
                    first_non_empty = ""
                finfo = FileStructureInfo(
                    path=fp,
                    rel_path=rel_str,
                    layer=layer,
                    ext=ext,
                    line_count=lcnt,
                    summary=first_non_empty,
                    symbols=md_syms,
                )
            collected.append(finfo)

    collected.sort(key=lambda f: (layer_rank.get(f.layer, 99), f.rel_path.lower()))
    _resolve_internal_dependencies(collected)
    report.files = collected

    all_refs: List[CodeRefItem] = []
    for f in collected:
        all_refs.extend(f.refs)
    status_rank = {"missing": 0, "custom": 1, "region": 2, "base": 3}
    all_refs.sort(key=lambda r: (status_rank.get(r.status, 9), r.ref_id, r.file_rel, r.line_no))
    report.refs = all_refs
    return report


def create_module_from_template(
    project_dir: Path,
    kind: str,
    module_name: str,
    description: str = "",
) -> Path:
    """按魔兽 Python 项目规范脚手架新建模块文件（trigger / gameplay / hero / table）。"""
    safe_name = re.sub(r"[^A-Za-z0-9_\u4e00-\u9fff]+", "_", (module_name or "").strip()).strip("_")
    if not safe_name:
        raise ValueError("模块名称不能为空。")

    desc_txt = (description or "").strip() or f"{safe_name} 模块"
    has_src = (project_dir / "src").is_dir()

    if kind == "trigger":
        base_dir = (project_dir / "src" / "trigger" / "玩法") if has_src else (project_dir / "trigger")
        base_dir.mkdir(parents=True, exist_ok=True)
        target = base_dir / f"{safe_name}.py"
        if target.exists():
            raise FileExistsError(f"文件已存在: {target}")
        content = (
            f'"""触发器模块：{desc_txt}。"""\n\n'
            "from __future__ import annotations\n\n\n"
            f"def init_{safe_name}() -> None:\n"
            f'    """注册 {desc_txt} 相关事件与触发器。"""\n'
            "    pass\n"
        )
        target.write_text(content, encoding="utf-8")
        return target

    if kind == "hero":
        base_dir = (project_dir / "src" / "gameplay" / "heroes") if has_src else (project_dir / "gameplay" / "heroes")
        base_dir.mkdir(parents=True, exist_ok=True)
        target = base_dir / f"{safe_name}.py"
        if target.exists():
            raise FileExistsError(f"文件已存在: {target}")
        cls_name = "".join(w.capitalize() for w in safe_name.split("_") if w) or "CustomHero"
        content = (
            f'"""英雄模块：{desc_txt}。"""\n\n'
            "from __future__ import annotations\n\n\n"
            f"class {cls_name}:\n"
            f'    """{desc_txt} 技能与成长逻辑。"""\n\n'
            '    UNIT_ID = "H000"\n\n'
            "    def on_cast(self, caster, ability_id: str) -> None:\n"
            "        pass\n"
        )
        target.write_text(content, encoding="utf-8")
        return target

    if kind == "table":
        base_dir = project_dir / "tables"
        base_dir.mkdir(parents=True, exist_ok=True)
        target = base_dir / f"{safe_name}.csv"
        if target.exists():
            raise FileExistsError(f"文件已存在: {target}")
        target.write_text("id,name,desc,value\n", encoding="utf-8-sig")
        return target

    base_dir = (project_dir / "src" / "gameplay") if has_src else (project_dir / "gameplay")
    base_dir.mkdir(parents=True, exist_ok=True)
    target = base_dir / f"{safe_name}.py"
    if target.exists():
        raise FileExistsError(f"文件已存在: {target}")
    cls_name = "".join(w.capitalize() for w in safe_name.split("_") if w) or "GameplayModule"
    content = (
        f'"""玩法系统：{desc_txt}。"""\n\n'
        "from __future__ import annotations\n\n\n"
        f"class {cls_name}:\n"
        f'    """{desc_txt} 核心管理器。"""\n\n'
        "    def __init__(self) -> None:\n"
        "        pass\n\n"
        "    def start(self) -> None:\n"
        "        pass\n"
    )
    target.write_text(content, encoding="utf-8")
    return target


def open_in_external_editor(file_path: Path, line_no: int = 1) -> Tuple[bool, str]:
    """优先使用 VS Code / Cursor 精准跳转到指定行，找不到则用系统默认程序打开。"""
    if not file_path.is_file():
        return False, f"文件不存在: {file_path}"
    ln = max(1, int(line_no))
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    for cli in ("cursor", "code"):
        exe = shutil.which(cli) or shutil.which(f"{cli}.cmd")
        if exe:
            try:
                subprocess.Popen([exe, "--goto", f"{file_path}:{ln}"], creationflags=creationflags)
                return True, f"已使用 {cli} 打开 {file_path.name}:{ln}"
            except Exception:
                continue
    try:
        os.startfile(str(file_path))  # type: ignore[attr-defined]
        return True, f"已使用系统默认编辑器打开 {file_path.name}"
    except Exception as exc:
        return False, f"无法打开文件: {exc}"
