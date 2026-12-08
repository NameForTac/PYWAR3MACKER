"""PY作图小助手 自身 Git 校验与无感热更新模块。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import __version__
from .config import get_app_base_dir

LogCallback = Callable[[str, str], None]


def _default_log(level: str, msg: str) -> None:
    print(f"[{level}] {msg}")


def _decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8", "gbk", "cp936"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _run_git(cwd: Path, args: List[str], timeout: int = 60) -> Tuple[int, str, str]:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
            timeout=timeout,
        )
        return res.returncode, _decode_bytes(res.stdout).strip(), _decode_bytes(res.stderr).strip()
    except FileNotFoundError:
        return 127, "", "系统未安装 Git（未在 PATH 中找到 git.exe）。"
    except subprocess.TimeoutExpired:
        return 124, "", f"Git 操作超时（>{timeout}s），请检查网络或仓库权限。"
    except Exception as exc:
        return 1, "", str(exc)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def parse_version_tuple(ver: str) -> Tuple[int, ...]:
    raw = (ver or "").strip().lstrip("vV")
    nums = [int(x) for x in re.findall(r"\d+", raw)]
    return tuple(nums) if nums else (0,)


def is_newer_version(remote_ver: str, local_ver: str) -> bool:
    r = parse_version_tuple(remote_ver)
    l = parse_version_tuple(local_ver)
    max_len = max(len(r), len(l))
    r_pad = r + (0,) * (max_len - len(r))
    l_pad = l + (0,) * (max_len - len(l))
    return r_pad > l_pad


@dataclass
class UpdateCheckResult:
    """软件自身 Git 更新校验结果。"""

    ok: bool = False
    has_update: bool = False
    local_version: str = __version__
    remote_version: str = ""
    remote_commit: str = ""
    changelog: str = ""
    sha256_verified: bool = False
    sha256_detail: str = ""
    source_root: Optional[Path] = None
    exe_file: Optional[Path] = None
    sync_items: List[str] = field(default_factory=list)
    error: str = ""


def _get_update_cache_dir(repo_url: str) -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "War3PyStudio" / "update_cache"
    repo_hash = hashlib.sha1(repo_url.strip().lower().encode("utf-8")).hexdigest()[:10]
    target = base / f"repo_{repo_hash}"
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def _detect_payload_root(repo_dir: Path) -> Tuple[Optional[Path], Optional[Path]]:
    """自动识别仓库中的软件发布根目录（兼容仓库根目录或 release_app/War3PyStudio_Portable）。"""
    candidates = [
        repo_dir,
        repo_dir / "release_app" / "War3PyStudio_Portable",
        repo_dir / "War3PyStudio_Portable",
        repo_dir / "dist",
    ]
    for root in candidates:
        exe = root / "PY作图小助手.exe"
        if exe.is_file():
            return root, exe
    # 若仓库仅包含模板或源码而无 exe，则把仓库根目录作为 payload 根
    if (repo_dir / "tools" / "templates").is_dir():
        return repo_dir, None
    return None, None


def _read_remote_version_info(repo_dir: Path, payload_root: Optional[Path]) -> Tuple[str, str, str]:
    """读取远端版本号、更新说明、期望 exe SHA-256。"""
    search_roots = [r for r in (payload_root, repo_dir) if r is not None]
    for root in search_roots:
        vj = root / "version.json"
        if vj.is_file():
            try:
                data = json.loads(vj.read_text(encoding="utf-8"))
                return (
                    str(data.get("version", "")).strip(),
                    str(data.get("changelog", "")).strip(),
                    str(data.get("exe_sha256", "")).strip().lower(),
                )
            except Exception:
                pass

    # 回退读取源码 __init__.py 中的 __version__
    for init_py in (
        repo_dir / "tools" / "war3py_studio" / "war3py_studio" / "__init__.py",
        repo_dir / "war3py_studio" / "__init__.py",
    ):
        if init_py.is_file():
            txt = init_py.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', txt)
            if m:
                return m.group(1).strip(), "", ""
    return "", "", ""


def check_app_update(
    repo_url: str,
    branch: str = "main",
    on_log: LogCallback = _default_log,
) -> UpdateCheckResult:
    """从指定 Git 仓库拉取最新软件文件并进行版本与 SHA-256 完整性校验。"""
    res = UpdateCheckResult(local_version=__version__)
    repo_url = (repo_url or "").strip()
    branch = (branch or "main").strip()
    if not repo_url:
        res.error = "请先填写 Git 更新仓库地址（支持 HTTPS / SSH / 本地测试仓库路径）。"
        return res
    if not shutil.which("git"):
        res.error = "未检测到 Git，请先安装 Git for Windows 并加入系统 PATH。"
        return res

    cache_dir = _get_update_cache_dir(repo_url)
    if (cache_dir / ".git").is_dir():
        on_log("INFO", f"正在从远端 Git 拉取最新软件文件 ({branch})...")
        rc, _, err = _run_git(cache_dir, ["fetch", "--depth", "1", "origin", branch], timeout=90)
        if rc != 0:
            res.error = f"git fetch 失败: {err}"
            return res
        rc, _, err = _run_git(cache_dir, ["reset", "--hard", "FETCH_HEAD"], timeout=30)
        if rc != 0:
            res.error = f"git reset 失败: {err}"
            return res
    else:
        if cache_dir.exists():
            shutil.rmtree(cache_dir, ignore_errors=True)
        on_log("INFO", f"首次浅克隆更新仓库 ({repo_url} @ {branch})...")
        rc, _, err = _run_git(
            cache_dir.parent,
            ["clone", "--depth", "1", "--branch", branch, repo_url, cache_dir.name],
            timeout=120,
        )
        if rc != 0:
            res.error = f"git clone 失败: {err}"
            return res

    _, res.remote_commit, _ = _run_git(cache_dir, ["log", "-1", "--format=%h | %ad | %s", "--date=short"])
    payload_root, exe_file = _detect_payload_root(cache_dir)
    if payload_root is None:
        res.error = "仓库中未找到可更新的软件文件（需要 PY作图小助手.exe 或 tools/templates/）。"
        return res

    remote_ver, changelog, expected_sha = _read_remote_version_info(cache_dir, payload_root)
    res.remote_version = remote_ver or __version__
    res.changelog = changelog
    res.source_root = payload_root
    res.exe_file = exe_file

    # 校验主程序 SHA-256 完整性
    if exe_file is not None:
        actual_sha = sha256_file(exe_file)
        if expected_sha:
            if actual_sha != expected_sha:
                res.sha256_verified = False
                res.error = (
                    f"SHA-256 校验失败，已拦截更新！\n"
                    f"期望: {expected_sha}\n实际: {actual_sha}"
                )
                return res
            res.sha256_verified = True
            res.sha256_detail = f"SHA-256 校验通过 ({actual_sha[:16]}...)"
        else:
            res.sha256_verified = True
            res.sha256_detail = f"已计算 SHA-256 ({actual_sha[:16]}...，仓库未提供 version.json 校验值)"

        # 判断是否需要更新：版本号更高，或与当前运行 EXE 哈希不同
        cur_exe = get_app_base_dir() / "PY作图小助手.exe"
        exe_diff = (not cur_exe.is_file()) or (sha256_file(cur_exe) != actual_sha)
        res.has_update = is_newer_version(res.remote_version, __version__) or exe_diff
        res.sync_items.append("PY作图小助手.exe")
    else:
        res.sha256_verified = True
        res.sha256_detail = "仅同步模板/说明文件（仓库未包含主程序 EXE）"
        res.has_update = True

    if (payload_root / "tools" / "templates").is_dir():
        res.sync_items.append("tools/templates/ (模板与内置脚本)")
    if (payload_root / "tools" / "w3pack").is_dir():
        res.sync_items.append("tools/w3pack/ (自研高速 1.27a 打包内核)")
    for doc_name in ("使用说明.txt", "CLI使用说明.txt", "创建桌面快捷方式.bat"):
        if (payload_root / doc_name).is_file():
            res.sync_items.append(doc_name)

    res.ok = True
    return res


def stage_app_update(check_res: UpdateCheckResult, on_log: LogCallback = _default_log) -> Path:
    """将校验通过的软件文件暂存到 <app_dir>/_update_staging/（绝不触碰 saver/）。"""
    if not check_res.ok or check_res.source_root is None:
        raise RuntimeError("更新校验未通过，无法暂存更新文件。")

    app_dir = get_app_base_dir()
    staging = app_dir / "_update_staging"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)

    src_root = check_res.source_root
    if check_res.exe_file and check_res.exe_file.is_file():
        shutil.copy2(check_res.exe_file, staging / "PY作图小助手.exe")

    tpl_src = src_root / "tools" / "templates"
    if tpl_src.is_dir():
        shutil.copytree(tpl_src, staging / "tools" / "templates", dirs_exist_ok=True)

    w3pack_src = src_root / "tools" / "w3pack"
    if w3pack_src.is_dir():
        shutil.copytree(w3pack_src, staging / "tools" / "w3pack", dirs_exist_ok=True)

    for doc_name in ("使用说明.txt", "CLI使用说明.txt", "创建桌面快捷方式.bat"):
        if (src_root / doc_name).is_file():
            shutil.copy2(src_root / doc_name, staging / doc_name)

    on_log("OK", f"更新文件已校验并暂存到: {staging}")
    return staging


def launch_self_update_script(staging_dir: Path, on_log: LogCallback = _default_log) -> Path:
    """启动独立后台更新脚本：等待当前进程退出 -> 覆盖更新文件 -> 清理暂存 -> 自动重启新版软件。"""
    app_dir = get_app_base_dir()
    target_exe = app_dir / "PY作图小助手.exe"
    pid = os.getpid()

    ps1_path = Path(tempfile.gettempdir()) / f"war3py_apply_update_{pid}.ps1"
    ps1_code = f"""$ErrorActionPreference = 'SilentlyContinue'
$pidToWait = {pid}
for ($i = 0; $i -lt 40; $i++) {{
    if (-not (Get-Process -Id $pidToWait -ErrorAction SilentlyContinue)) {{ break }}
    Start-Sleep -Milliseconds 250
}}
Start-Sleep -Milliseconds 300
$src = '{str(staging_dir).replace("'", "''")}'
$dst = '{str(app_dir).replace("'", "''")}'
if (Test-Path -LiteralPath $src) {{
    Copy-Item -Path "$src\\*" -Destination $dst -Recurse -Force
    Remove-Item -LiteralPath $src -Recurse -Force
}}
$exe = '{str(target_exe).replace("'", "''")}'
if (Test-Path -LiteralPath $exe) {{
    Start-Process -FilePath $exe -WorkingDirectory $dst
}}
Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force
"""
    ps1_path.write_text(ps1_code, encoding="utf-8-sig")

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1_path)],
        stdin=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    on_log("OK", "已启动后台热替换脚本，当前窗口退出后将自动完成升级并重启...")
    return ps1_path


def generate_version_manifest(
    portable_dir: Optional[Path] = None,
    changelog: str = "",
) -> Path:
    """为发布者一键生成 Git 仓库所需的 version.json（含当前版本号与 EXE SHA-256）。"""
    root = portable_dir or get_app_base_dir()
    exe = root / "PY作图小助手.exe"
    exe_sha = sha256_file(exe) if exe.is_file() else ""
    payload = {
        "app": "PY作图小助手",
        "version": __version__,
        "exe_sha256": exe_sha,
        "changelog": changelog or f"PY作图小助手 v{__version__} 更新发布",
    }
    out = root / "version.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out
