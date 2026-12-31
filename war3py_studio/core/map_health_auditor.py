"""Read-only project audit. Findings are heuristics, never multiplayer proofs."""
from __future__ import annotations

import ast
from collections import Counter
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path, PureWindowsPath
import posixpath
import re

SOURCES = {".png", ".tga", ".blp"}
ASSETS = {".glb", ".mdx", ".blp", ".dds", ".mmrfx", ".mmrs"}
REFERENCES = SOURCES | ASSETS | {".gltf", ".mdl", ".wav", ".mp3", ".ogg", ".jpg", ".fbx"}
LEVELS = ("critical", "warning", "info")


@dataclass(frozen=True)
class HealthFinding:
    category: str
    severity: str
    path: str
    message: str
    suggestion: str
    line: int | None = None
    size_bytes: int = 0


@dataclass
class MapHealthReport:
    findings: list[HealthFinding]
    savings: dict

    def to_dict(self):
        counts = Counter(f.severity for f in self.findings)
        score = max(0, 100 - counts["critical"] * 15 - counts["warning"] * 4)
        return dict(score=score, counts={k: counts[k] for k in LEVELS},
                    categories=dict(Counter(f.category for f in self.findings)), **asdict(self))


def _inventory(project_dir):
    if not str(project_dir).strip():
        raise ValueError("请选择项目")
    root = Path(project_dir).resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(root)
    files = {}
    def fail(error):
        raise error

    skip_dirs = {
        ".git", ".venv", "__pycache__", "node_modules", "venv",
        "outputs", "release", "probe_dir", "modified", "tests",
    }
    for folder, dirs, names in os.walk(root, onerror=fail):
        base = Path(folder)
        dirs[:] = sorted(
            d for d in dirs
            if d not in skip_dirs
            and not d.startswith(".")
            and not d.startswith("tmp")
            and not (base / d).is_symlink() and not (base / d).is_junction()
        )
        for name in sorted(names):
            path = base / name
            if not path.is_symlink() and path.is_file():
                files[path.relative_to(root).as_posix().casefold()] = path
    return root, files


def _texture(key):
    parts = key.split("/")
    folders = set(parts[:-1])
    return (posixpath.splitext(key)[1] in SOURCES
            and folders.intersection({"assets", "resource", "d4_pbr"})
            and not folders.intersection({"icons", "ui", "commandbuttons", "commandbuttonsdisabled"})
            and parts[-1] != "d4_world_splat.png")


def asset_catalog(project_dir):
    from .bc_texture_baker import inspect_dds_header

    root, files = _inventory(project_dir)
    assets, covered = [], set()
    stems = {posixpath.splitext(k)[0] for k in files if _texture(k)}
    for key, path in files.items():
        ext = path.suffix.lower()
        if ext not in ASSETS:
            continue
        item = dict(path=path.relative_to(root).as_posix(), size_bytes=path.stat().st_size, extension=ext)
        if ext == ".dds":
            try:
                item["format"] = inspect_dds_header(path)["format_name"]
                if item["format"].startswith("BC7"):
                    covered.add(key[:-4])
            except (OSError, ValueError) as exc:
                item["error"] = str(exc)
        assets.append(item)
    count = len(stems & covered)
    return dict(assets=assets, texture_count=len(stems), bc7_count=count,
                bc7_coverage_percent=round(100 * count / len(stems), 2) if stems else 0)


def _references(doc):
    stack = [doc]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)
        elif isinstance(value, str) and not PureWindowsPath(value).anchor and "://" not in value:
            key = value.replace("\\", "/").casefold()
            if posixpath.splitext(key)[1] in REFERENCES:
                yield key


def _desync(tree, path):
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for a in node.names:
                aliases[a.asname or a.name] = f"{node.module}.{a.name}"
        elif isinstance(node, ast.Import):
            aliases.update({a.asname: a.name for a in node.names if a.asname})

    def name(node):
        if isinstance(node, ast.Name):
            return aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return name(node.value) + "." + node.attr
        return ""

    def unordered(node, sets):
        return (isinstance(node, (ast.Set, ast.SetComp)) or name(node) in sets
                or isinstance(node, ast.Call) and name(node.func) in ("set", "frozenset"))

    def sources(expr, taint):
        risks = set()
        for sub in ast.walk(expr):
            if isinstance(sub, ast.Name):
                risks.update(taint.get(sub.id, ()))
            if isinstance(sub, ast.Call):
                func = name(sub.func).split(".")[-1]
                if func == "GetLocalPlayer" or func.startswith("mmr_dx11_"):
                    risks.add(func)
        return risks

    def walk(node, context, taint, sets):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            taint = taint.copy()
            sets = sets.copy()
        if isinstance(node, (ast.If, ast.IfExp, ast.While)):
            context = context | sources(node.test, taint)
        if isinstance(node, ast.For):
            context = context | sources(node.iter, taint)
            if unordered(node.iter, sets):
                context = context | {"set 无序遍历"}
        if isinstance(node, ast.Call):
            func = name(node.func)
            if func in {"random.random", "random.randint", "random.choice", "time.time", "os.urandom"}:
                yield HealthFinding("desync", "warning", path, f"{func} 可能导致客户端结果不同",
                                    "逻辑使用同步随机流或游戏帧计时", node.lineno)
            if re.search(r"createunit|killunit|removeunit|damage|setwidgetlife|setunit|sync.*(?:set|write)|saveinteger",
                         func, re.I):
                risks = context | sources(node, taint)
                if risks:
                    yield HealthFinding("desync", "critical", path, f"{', '.join(sorted(risks))} → {func}",
                                        "按稳定 ID 排序并在同步逻辑中执行，本地分支仅更新表现", node.lineno)
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and node.value:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            risks = context | sources(node.value, taint)
            for target in targets:
                if isinstance(target, ast.Name):
                    taint[target.id] = risks
                    if unordered(node.value, sets):
                        sets.add(target.id)
                    else:
                        sets.discard(target.id)
                if risks and (isinstance(target, (ast.Subscript, ast.Attribute))
                              or re.search("sync|damage|health|state|^hp$", name(target), re.I)):
                    yield HealthFinding("desync", "critical", path, f"{', '.join(sorted(risks))} → 状态写入",
                                        "隔离本地显示状态，禁止渲染结果反写游戏逻辑", node.lineno)
        for child in ast.iter_child_nodes(node):
            yield from walk(child, context, taint, sets)

    yield from walk(tree, set(), {}, set())


def audit_project_health(project_dir: str | Path) -> dict:
    root, files = _inventory(project_dir)
    findings = []
    total = ready = pending = 0
    for key, path in files.items():
        rel = path.relative_to(root).as_posix()
        ext = path.suffix.lower()
        size = path.stat().st_size
        total += size
        if _texture(key):
            if posixpath.splitext(key)[0] + ".dds" in files:
                ready += size
            elif size >= 256 << 10:
                pending += size
                findings.append(HealthFinding("texture", "warning", rel, "大贴图缺少同名 DDS",
                                              "烘焙并验证 BC 纹理后启用发布替换", size_bytes=size))
        if ext in {".glb", ".mdx"} and size >= 4 << 20:
            findings.append(HealthFinding("model", "critical" if size >= 10 << 20 else "warning",
                                          rel, "模型过大", "检查面数、LOD 和压缩设置", size_bytes=size))
        if ext not in {".py", ".json", ".mmrfx"}:
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
            if ext == ".py":
                findings.extend(_desync(ast.parse(text), rel))
                continue
            for ref in sorted(set(_references(json.loads(text)))):
                bases = (posixpath.dirname(key), "", "src", "src/assets", "assets", "resource", "d4_pbr")
                if not any(posixpath.normpath(posixpath.join(base, ref)) in files for base in bases):
                    findings.append(HealthFinding("missing", "critical", rel, f"未找到 {ref}",
                                                  "核对项目路径、导入资源或确认是游戏内置资源"))
        except (ValueError, SyntaxError, OSError, RecursionError) as exc:
            findings.append(HealthFinding("desync" if ext == ".py" else "missing", "warning", rel,
                                          f"无法解析，未完成检查：{exc}", "检查编码和语法", getattr(exc, "lineno", None)))
    estimate = ready + pending * 3 // 4
    return MapHealthReport(findings, dict(
        command="w3pack --mode release --bc-replace-source", project_bytes=total,
        paired_source_bytes=ready, unbaked_bytes=pending, estimated_saved_bytes=estimate,
        estimated_saved_percent=round(100 * estimate / total, 2) if total else 0,
        assumption="按项目文件总量计算，假定待烘焙 DDS 为源文件的 25%，未计归档压缩，实际可能增大"
    )).to_dict()
