"""魔兽3 Python 地图代码结构分析、AST 符号大纲、物编/地形双向引用与脚手架引擎。"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .object_editor.store import OBJECT_CATEGORIES, load_base_templates, load_map_objects
from .terrain_editor.store import load_w3r

LAYER_ORDER: Tuple[Tuple[str, str], ...] = (
    ("trigger", "🎯 触发入口"),
    ("gameplay", "⚔ 玩法系统"),
    ("tables", "📊 数据配表"),
    ("design", "📝 策划文档"),
    ("other", "📁 其他配置与脚本"),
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

_FRAMEWORK_TOP_DIRS: Set[str] = {"core", "combat", "ui", "utils", "war3", "ac", "jass", "types", "assets", "docs"}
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

# 4 字符魔兽 Rawcode 规则：首字母为英文字母，后 3 位为字母或数字
_RAWCODE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{3}$")
# 至少含 1 位数字的 4 字符码（如 h001 / A002 / I01a / B001），用于捕获未定义的自定义悬空 ID 而不误报普通英文词
_CUSTOM_LIKE_RAWCODE_RE = re.compile(r"^[A-Za-z](?=[A-Za-z0-9]*\d)[A-Za-z0-9]{3}$")
# 常见非物编 4 字符（如 utf8 / md5a / sha1 / ipv4 / dx90 / gl20 / rgb8 / argb 等）
_NON_OBJECT_CODES: Set[str] = {
    "utf8", "gbk0", "sha1", "md50", "ipv4", "ipv6", "dx90", "dx11", "gl20", "gl30",
    "mp30", "wav0", "png0", "jpg0", "blp1", "blp2", "mdx0", "mdl0", "w3x0", "w3m0",
    "v100", "v200", "win3", "py31", "x860", "x640", "lvl1", "lvl2", "lvl3", "btn1",
    "btn2", "row1", "col1", "pos1", "pos2", "tab1", "tab2", "img1", "txt1", "box1",
    "key1", "key2", "val1", "val2", "num1", "num2", "str1", "int1", "rgb8", "rgba",
    "argb", "bgra", "http", "json", "toml", "yaml", "html", "none", "null", "true",
    "false",
}
_REGION_PREFIX_RE = re.compile(r"^(?:Region_\d+|gg_rct_[A-Za-z0-9_]+)$")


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


def _classify_layer(rel_parts: Tuple[str, ...]) -> str:
    if not rel_parts:
        return "other"
    p0 = rel_parts[0].lower()
    p1 = rel_parts[1].lower() if len(rel_parts) >= 2 else ""

    if p0 == "src":
        if p1 == "trigger":
            return "trigger"
        if p1 == "gameplay":
            return "gameplay"
        if p1 in _FRAMEWORK_TOP_DIRS:
            return "framework"
        return "gameplay"
    if p0 == "trigger":
        return "trigger"
    if p0 == "gameplay":
        return "gameplay"
    if p0 == "tables":
        return "tables"
    if p0 == "design":
        return "design"
    if p0 in _FRAMEWORK_TOP_DIRS:
        return "framework"
    if len(rel_parts) == 1:
        fname = rel_parts[0].lower()
        if fname in _FRAMEWORK_ROOT_FILES:
            return "framework"
        if fname.endswith(".md"):
            return "design"
    return "other"


def _first_doc_line(node: ast.AST) -> str:
    try:
        doc = ast.get_docstring(node) or ""
    except Exception:
        doc = ""
    for ln in doc.splitlines():
        s = ln.strip()
        if s:
            return s[:90]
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
        elif isinstance(node, ast.Import):
            for alias in node.names:
                info.imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            prefix = "." * int(node.level or 0)
            info.imports.append(f"{prefix}{mod}")

    # 扫描业务脚本中的物编 4 字符 ID 与地图区域名引用
    if scan_refs:
        seen_on_line: Set[Tuple[int, str]] = set()
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            val = node.value
            ln = int(getattr(node, "lineno", 1) or 1)
            if not val or len(val) > 64:
                continue
            if (ln, val) in seen_on_line:
                continue
            line_txt = lines[ln - 1].strip()[:110] if 1 <= ln <= len(lines) else ""

            # 1. 精确命中自定义物编
            if val in custom_objs:
                cat, nm = custom_objs[val]
                info.refs.append(CodeRefItem("object", val, "custom", nm, cat, rel_path, ln, line_txt))
                seen_on_line.add((ln, val))
                continue

            # 2. 精确命中原版 1.27a 物编（4 字符）
            if len(val) == 4 and val in base_objs and val.lower() not in _NON_OBJECT_CODES:
                cat, nm = base_objs[val]
                info.refs.append(CodeRefItem("object", val, "base", nm, cat, rel_path, ln, line_txt))
                seen_on_line.add((ln, val))
                continue

            # 3. 精确命中地图区域名或标准区域前缀（悬空区域）
            if val in known_regions:
                info.refs.append(CodeRefItem("region", val, "region", val, "region", rel_path, ln, line_txt))
                seen_on_line.add((ln, val))
                continue
            if _REGION_PREFIX_RE.match(val):
                info.refs.append(CodeRefItem("region", val, "missing", "未在 war3map.w3r 中定义", "region", rel_path, ln, line_txt))
                seen_on_line.add((ln, val))
                continue

            # 4. 形如自定义物编 ID（首字母 + 含数字的 4 字符码，如 h001 / A002 / I003）但未在物编中定义
            if len(val) == 4 and _CUSTOM_LIKE_RAWCODE_RE.match(val) and val.lower() not in _NON_OBJECT_CODES:
                info.refs.append(CodeRefItem("object", val, "missing", "未在物编中定义", "unknown", rel_path, ln, line_txt))
                seen_on_line.add((ln, val))

    return info


def scan_project_structure(
    project_dir: Path,
    lni_dir: Optional[Path] = None,
    tools_dir: Optional[Path] = None,
) -> ProjectStructureReport:
    """扫描项目目录，返回分层文件树、AST 符号大纲与代码↔物编/区域双向引用报告。"""
    report = ProjectStructureReport(project_dir=project_dir)
    if not project_dir.is_dir():
        return report

    custom_objs, base_objs, known_regions = _collect_known_map_ids(lni_dir, tools_dir)
    report.known_custom_objects = custom_objs
    report.known_base_objects = base_objs
    report.known_regions = known_regions

    layer_rank = {k: i for i, (k, _) in enumerate(LAYER_ORDER)}
    collected: List[FileStructureInfo] = []

    for root_s, dirs, filenames in os.walk(project_dir):
        # 原地过滤忽略目录
        dirs[:] = sorted(
            d for d in dirs if d not in _IGNORED_DIRS and not d.startswith(".venv") and not d.startswith("_stage")
        )
        root_p = Path(root_s)
        for fn in sorted(filenames):
            fp = root_p / fn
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
                scan_refs = layer in ("trigger", "gameplay", "other")
                finfo = _analyze_python_file(fp, rel_str, layer, custom_objs, base_objs, known_regions, scan_refs)
            else:
                try:
                    raw_lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
                    lcnt = len(raw_lines)
                    first_non_empty = next((ln.strip().lstrip("#").strip()[:80] for ln in raw_lines if ln.strip()), "")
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
                )
            collected.append(finfo)

    collected.sort(key=lambda f: (layer_rank.get(f.layer, 99), f.rel_path.lower()))
    report.files = collected
    all_refs: List[CodeRefItem] = []
    for f in collected:
        all_refs.extend(f.refs)
    # 悬空错误排最前，其次自定义物编、地图区域、原版物编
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

    # 默认 gameplay 玩法模块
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
