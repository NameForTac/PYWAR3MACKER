"""Headless release checks and atomic map publication."""
from __future__ import annotations

import keyword
import os
from pathlib import Path
import subprocess
import tempfile
import time
from typing import Callable, Optional

from ..config import StudioConfig, scan_project_maps
from .map_health_auditor import audit_project_health
from .runtime_sdk_manifest import validate_runtime_sdk_manifest


def valid_module(name: str) -> bool:
    return all(part.isidentifier() and not keyword.iskeyword(part) for part in name.split("."))


def discover_reloadable_modules(project_dir: str | Path, *, since_mtime: Optional[float] = None,
                                limit: int = 64) -> list[str]:
    src = Path(project_dir) / "src"
    recent = {}
    if limit <= 0 or not src.is_dir() or src.is_symlink() or src.is_junction():
        return []
    for folder, dirs, files in os.walk(src):
        base = Path(folder)
        dirs[:] = [d for d in dirs if d != "__pycache__" and d.isidentifier()
                   and not (base / d).is_junction()]
        for filename in files:
            path = base / filename
            if path.suffix != ".py" or not path.stem.isidentifier() or path.is_symlink():
                continue
            parts = base.relative_to(src).parts
            name = ".".join(parts if filename == "__init__.py" else (*parts, path.stem))
            try:
                stamp = path.stat().st_mtime
            except OSError:
                continue
            if valid_module(name) and (since_mtime is None or stamp > since_mtime):
                recent[name] = max(stamp, recent.get(name, stamp))
    return sorted(recent, key=lambda name: (-recent[name], name))[:limit]


def _signature_status(path):
    if not path.is_file():
        return "missing"
    if os.name != "nt":
        return "unsupported"
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        proc = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-Command",
             "(Get-AuthenticodeSignature -LiteralPath $env:SDK_CHECK_FILE -ErrorAction Stop).Status.ToString()"],
            env=dict(os.environ, SDK_CHECK_FILE=str(path)), timeout=10,
            capture_output=True, text=True, errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable"
    return proc.stdout.strip() if not proc.returncode and proc.stdout.strip() else "unavailable"


def _verify(cfg):
    from ..runner import _resolve_sdk_root

    root = Path(cfg.project_dir)
    local = (root / "runtime_sdk", root / "tools/runtime_sdk")
    sdk = None
    if not os.environ.get("WAR3PY_RUNTIME_SDK_DIR", "").strip():
        sdk = next((p for p in local if (p / "abi_manifest.json").is_file()), None)
    sdk = sdk or _resolve_sdk_root(cfg)
    if not sdk:
        raise ValueError("找不到 Runtime SDK abi_manifest.json，请检查 WAR3PY_RUNTIME_SDK_DIR")
    manifest = sdk / "abi_manifest.json"
    check = validate_runtime_sdk_manifest(manifest, require_binaries=True, verify_hashes=True)
    errors = list(check.errors)
    if not check.ok and not errors:
        errors.append("SDK 清单验证失败")
    if check.ok and (not check.manifest or not check.manifest.artifacts):
        errors.append("SDK 清单没有产物")
    signature = "not_checked"
    if not errors and os.environ.get("WAR3PY_VERIFY_AUTHENTICODE") == "1":
        signature = _signature_status(sdk / "bin/mmr_engine.dll")
    return dict(manifest=str(manifest), errors=errors, authenticode=signature,
                sha256_verified=not errors)


def _pack(cfg, mode, replace, output_path, runner):
    root = Path(cfg.project_dir)
    maps = root / "dist/maps"
    names = [n for n in scan_project_maps(root) if (maps / n).is_dir()]
    target = root / output_path if output_path else None
    if len(names) == 1:
        cfg.map_name = names[0]
    elif target and target.stem in names:
        cfg.map_name = target.stem
    else:
        raise ValueError("需要唯一的 LNI 地图目录，多地图请用 output_path 指定同名 .w3x")
    source = cfg.map_lni_dir
    target = target or cfg.map_w3x_path
    if target.suffix.lower() != ".w3x" or not target.resolve().is_relative_to(root):
        raise ValueError("输出必须是项目内的 .w3x")
    if not source.resolve().is_relative_to(root) or target.resolve().is_relative_to(source.resolve()):
        raise ValueError("地图输入或输出路径无效")
    exe = cfg.w3pack_exe
    if runner is None and not exe.is_file():
        raise FileNotFoundError(f"找不到 w3pack：{exe}")
    if replace and mode == "release":
        from ..runner import _is_kk_project, _sync_baked_dds_to_lni, maybe_auto_bake_bc_textures

        if _is_kk_project(cfg):
            replace = False
        elif runner is None and (root / "assets").is_dir():
            bake = maybe_auto_bake_bc_textures(cfg, force=True)
            if bake.get("failed_count"):
                replace = False
            if not bake.get("skipped"):
                _sync_baked_dds_to_lni(cfg)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        tmp = Path(work) / target.name
        cmd = [str(exe), "--mode", mode, "--input", str(source), "--output", str(tmp)]
        if replace and mode == "release":
            cmd.append("--bc-replace-source")
        if runner is None:
            proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=300,
                                  encoding="utf-8", errors="replace")
            result = dict(returncode=proc.returncode, error=proc.stderr or proc.stdout)
        else:
            result = runner(cmd, cwd=root)
        if result.get("returncode", result.get("exit_code", 0)) or not result.get("ok", True):
            raise RuntimeError(str(result.get("error") or result.get("stderr") or "w3pack 失败")[-4096:])
        if not tmp.is_file() or tmp.is_symlink() or not (size := tmp.stat().st_size):
            raise RuntimeError("w3pack 未生成有效地图")
        tmp.replace(target)
    return dict(output_path=str(target), size_mib=size / 1048576, mode=mode,
                bc_replace_source="--bc-replace-source" in cmd)


def run_release_pipeline(project_dir: str | Path, *, mode: str = "release",
                         bc_replace_source: bool = True, verify_sdk: bool = True,
                         run_audit: bool = True, pack_map: bool = True,
                         output_path: Optional[str | Path] = None,
                         progress_cb: Optional[Callable[[str, str, float], None]] = None,
                         pack_runner: Optional[Callable[..., dict]] = None) -> dict:
    """Progress is in [0, 1]. An injected runner(cmd, cwd=...) writes the --output file."""
    root = Path(project_dir).resolve()
    cfg = StudioConfig()
    cfg.project_dir = str(root)
    errors, warnings, stages = [], [], {}
    if not str(project_dir).strip() or not (root / "src").is_dir():
        errors.append("项目缺少 src 目录")
    if mode not in ("dev", "release"):
        errors.append("mode 必须为 dev 或 release")
    for index, (key, enabled) in enumerate((("audit", run_audit), ("sdk_verify", verify_sdk),
                                             ("pack", pack_map), ("report", True))):
        start = time.perf_counter()
        before = len(errors)
        skipped = not enabled or (key == "pack" and bool(errors))
        details = {}
        summary = "前置检查失败，跳过打包" if enabled else "已跳过"
        try:
            if key == "audit" and enabled:
                if errors:
                    summary = errors[0]
                else:
                    details = audit_project_health(root)
                    for item in details["findings"]:
                        level = item["severity"]
                        if level in ("critical", "error", "warning"):
                            dest = warnings if level == "warning" else errors
                            dest.append(f"{item['path']}：{item['message']}")
                    summary = f"健康评分 {details['score']}/100"
            elif key == "sdk_verify" and enabled:
                details = _verify(cfg)
                errors.extend(details["errors"])
                status = details["authenticode"]
                if status not in ("Valid", "not_checked"):
                    warnings.append(f"Authenticode · {status}")
                summary = f"SHA-256 校验通过，Authenticode · {status}" if details["sha256_verified"] else "SDK 校验失败"
            elif key == "pack" and not skipped:
                details = _pack(cfg, mode, bc_replace_source, output_path, pack_runner)
                summary = f"{details['output_path']} ({details['size_mib']:.3f} MiB)"
            elif key == "report":
                summary = f"阻塞 {len(errors)}，警告 {len(warnings)}"
                details = dict(errors=errors, warnings=warnings)
        except Exception as exc:
            summary = str(exc) or type(exc).__name__
            errors.append(f"{key}：{summary}")
        ok = not errors if key in ("audit", "report") else len(errors) == before
        stages[key] = dict(ok=ok, skipped=skipped, summary=summary, details=details,
                           elapsed_ms=round((time.perf_counter() - start) * 1000, 2))
        if progress_cb:
            progress_cb(key, summary, (index + 1) / 4)
    lines = [f"# 发布检查 · {'未通过' if errors else '通过'}", str(root), ""]
    lines.extend(f"- {k} · {s['summary']}" for k, s in stages.items())
    lines.extend(f"- 阻塞 · {e}" for e in errors)
    lines.extend(f"- 警告 · {w}" for w in warnings)
    return dict(ok=not errors, stages=stages, errors=errors, warnings=warnings,
                markdown_summary="\n".join(lines))
