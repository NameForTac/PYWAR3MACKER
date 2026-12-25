"""Git and SDK-package application updates with strict security gates and atomic rollback."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Set, Tuple

from . import __version__
from .config import get_app_base_dir
from .core.runtime_sdk_manifest import validate_runtime_sdk_manifest

LogCallback = Callable[[str, str], None]
_MAX_INDEX_BYTES = 4 * 1024 * 1024
_MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
_MAX_ZIP_ENTRIES = 4096
_FORBIDDEN_SUFFIXES = {
    ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inl",
    ".rs", ".pdb", ".lib", ".pfx", ".map", ".obj", ".key", ".pem", ".snk",
}
_ALLOWED_STUB_SUFFIXES = {".pyi", ".lua", ".j"}
_WIN_RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *{f"com{i}" for i in range(1, 10)},
    *{f"lpt{i}" for i in range(1, 10)},
}
_SAFE_GIT_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/\-]{1,128}$")
_SAFE_GIT_URL_PREFIXES = ("https://", "http://", "ssh://", "git@")


def _default_log(level: str, msg: str) -> None:
    print(f"[{level}] {msg}")


def _decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8", "gbk", "cp936"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


def _run_git(cwd: Path, args: List[str], timeout: int = 60) -> Tuple[int, str, str]:
    try:
        res = subprocess.run(
            ["git", "-c", "core.symlinks=false", *args],
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=timeout,
        )
        return res.returncode, _decode_bytes(res.stdout).strip(), _decode_bytes(res.stderr).strip()
    except FileNotFoundError:
        return 127, "", "git was not found"
    except subprocess.TimeoutExpired:
        return 124, "", f"git operation timed out ({timeout}s)"
    except Exception as exc:
        return 1, "", str(exc)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def parse_version_tuple(ver: str) -> Tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", (ver or "").strip().lstrip("vV"))]
    return tuple(nums) if nums else (0,)


def is_newer_version(remote_ver: str, local_ver: str) -> bool:
    r, l = parse_version_tuple(remote_ver), parse_version_tuple(local_ver)
    n = max(len(r), len(l))
    return r + (0,) * (n - len(r)) > l + (0,) * (n - len(l))


def _is_windows_drive_path(text: str) -> bool:
    return len(text) >= 2 and text[0].isalpha() and text[1] == ":" and (len(text) == 2 or text[2] in ("/", "\\"))


def _has_forbidden_suffix(segment: str) -> bool:
    cleaned = segment.rstrip(". ")
    if not cleaned:
        return False
    low = cleaned.lower()
    for suf in _FORBIDDEN_SUFFIXES:
        if low.endswith(suf):
            return True
    parts = low.split(".")
    if len(parts) > 1:
        for ext in parts[1:]:
            if ("." + ext) in _FORBIDDEN_SUFFIXES:
                return True
    return False


def _validate_archive_relpath(raw_name: str, *, is_dir: bool = False) -> Path:
    if not isinstance(raw_name, str) or not raw_name:
        raise ValueError(f"Zip Slip path rejected: {raw_name!r}")
    norm = raw_name.replace("\\", "/")
    if norm.startswith("/") or ":" in norm:
        raise ValueError(f"Zip Slip path rejected: {raw_name!r}")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in norm):
        raise ValueError(f"Zip Slip control char rejected: {raw_name!r}")
    trimmed = norm.rstrip("/") if is_dir else norm
    if not trimmed:
        raise ValueError(f"Zip Slip path rejected: {raw_name!r}")
    parts = trimmed.split("/")
    for seg in parts:
        if not seg or seg in (".", ".."):
            raise ValueError(f"Zip Slip path rejected: {raw_name!r}")
        if seg.endswith(".") or seg.endswith(" ") or seg.startswith(" "):
            raise ValueError(f"unsafe Windows path segment rejected: {raw_name!r}")
        base = seg.split(".", 1)[0].lower()
        if base in _WIN_RESERVED_NAMES:
            raise ValueError(f"reserved Windows device name rejected: {raw_name!r}")
        if not is_dir and _has_forbidden_suffix(seg):
            raise ValueError(f"forbidden SDK artifact: {raw_name!r}")
    pure = Path(*parts)
    if pure.is_absolute() or pure.drive or pure.root:
        raise ValueError(f"Zip Slip path rejected: {raw_name!r}")
    return pure


def _validate_git_inputs(repo_url: str, branch: str) -> Tuple[str, str]:
    url = (repo_url or "").strip()
    br = (branch or "main").strip()
    if not url:
        raise ValueError("Git repository URL is empty")
    if url.startswith("-"):
        raise ValueError("Git repository URL must not start with '-'")
    if url.lower().startswith("ext::"):
        raise ValueError("Git ext:: transport is forbidden")
    if not any(url.lower().startswith(p) for p in _SAFE_GIT_URL_PREFIXES):
        if url.replace("\\", "/").startswith("//"):
            raise ValueError(f"UNC Git repository path rejected: {url!r}")
        local = Path(url)
        if not local.is_dir():
            raise ValueError(f"unsupported Git repository URL scheme: {url!r}")
    if not br or br.startswith("-") or ".." in br or not _SAFE_GIT_BRANCH_RE.match(br):
        raise ValueError(f"invalid Git branch name: {br!r}")
    return url, br


def _build_safe_opener(allowed_schemes: Set[str]) -> urllib.request.OpenerDirector:
    class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            scheme = urllib.parse.urlparse(newurl).scheme.lower()
            if scheme not in allowed_schemes:
                raise ValueError(f"blocked redirect to disallowed URL scheme: {scheme!r}")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    return urllib.request.build_opener(_SafeRedirectHandler())


def _reject_unc_path(p: Path) -> Path:
    if p.drive.startswith("\\\\") or str(p).startswith("\\\\") or str(p).replace("\\", "/").startswith("//"):
        raise ValueError(f"UNC local update paths are forbidden: {str(p)!r}")
    return p


def _resolve_local_url_path(url: str) -> Optional[Path]:
    if _is_windows_drive_path(url):
        return _reject_unc_path(Path(url))
    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower()
    if scheme == "":
        if url.replace("\\", "/").startswith("//"):
            raise ValueError("UNC local update paths are forbidden")
        return _reject_unc_path(Path(url))
    if scheme == "file":
        if parsed.netloc and parsed.netloc.lower() != "localhost":
            raise ValueError(f"remote UNC file:// host rejected: {parsed.netloc!r}")
        local_str = urllib.request.url2pathname(parsed.path)
        if local_str.replace("\\", "/").startswith("//"):
            raise ValueError("UNC file:// path rejected")
        return _reject_unc_path(Path(local_str))
    return None


def _stream_url_to_file(
    url: str,
    dest: Path,
    limit: int,
    *,
    allowed_schemes: Optional[Set[str]] = None,
    timeout: int = 15,
) -> str:
    """Stream URL or local path directly into `dest` enforcing `limit` bytes, returning SHA-256."""
    local = _resolve_local_url_path(url)
    if local is not None:
        if allowed_schemes is not None and "file" not in allowed_schemes and "" not in allowed_schemes:
            raise ValueError("cross-protocol file:// access is forbidden for remote manifests")
        if local.is_dir():
            for n in ("sdk_packages.json", "index.json"):
                if (local / n).is_file():
                    local = local / n
                    break
        if not local.is_file():
            raise FileNotFoundError(str(local))
        if local.stat().st_size > limit:
            raise ValueError("download exceeds size limit")
        h = hashlib.sha256()
        total = 0
        with local.open("rb") as src, dest.open("wb") as out:
            while True:
                chunk = src.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ValueError("download exceeds size limit")
                h.update(chunk)
                out.write(chunk)
        return h.hexdigest().lower()

    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower()
    permitted = allowed_schemes if allowed_schemes is not None else {"http", "https"}
    if scheme not in permitted or scheme not in ("http", "https"):
        raise ValueError(f"unsupported update URL scheme: {scheme!r}")
    redirect_schemes = {"https"} if scheme == "https" else (permitted & {"http", "https"})
    opener = _build_safe_opener(redirect_schemes)
    req = urllib.request.Request(url, headers={"User-Agent": "War3PyStudio-Updater"})
    h = hashlib.sha256()
    total = 0
    with opener.open(req, timeout=timeout) as resp:
        final_scheme = urllib.parse.urlparse(resp.geturl()).scheme.lower()
        if final_scheme not in redirect_schemes:
            raise ValueError(f"disallowed final redirect scheme: {final_scheme!r}")
        try:
            length = int(resp.headers.get("Content-Length", "0") or 0)
        except (TypeError, ValueError):
            length = 0
        if length > limit:
            raise ValueError("download exceeds size limit")
        with dest.open("wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ValueError("download exceeds size limit")
                h.update(chunk)
                out.write(chunk)
    return h.hexdigest().lower()


def _read_url_limited(url: str, limit: int, timeout: int = 15) -> bytes:
    with tempfile.TemporaryDirectory(prefix="war3py_idx_") as td:
        tmp = Path(td) / "payload.bin"
        _stream_url_to_file(url, tmp, limit, timeout=timeout)
        return tmp.read_bytes()


@dataclass
class UpdateCheckResult:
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


@dataclass(frozen=True)
class SdkPackageSpec:
    sdk_version: str
    abi_version: int
    min_studio_abi: int
    archive_url: str
    archive_sha256: str
    changelog: str = ""
    manifest_url: str = ""


def _get_update_cache_dir(repo_url: str) -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "War3PyStudio" / "update_cache"
    target = base / ("repo_" + hashlib.sha1(repo_url.strip().lower().encode()).hexdigest()[:10])
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def _detect_payload_root(repo_dir: Path) -> Tuple[Optional[Path], Optional[Path]]:
    for root in (repo_dir, repo_dir / "release_app" / "War3PyStudio_Portable", repo_dir / "War3PyStudio_Portable", repo_dir / "dist"):
        exe = root / "PY作图小助手.exe"
        if exe.is_file():
            return root, exe
    return (repo_dir, None) if (repo_dir / "tools" / "templates").is_dir() else (None, None)


def _read_remote_version_info(repo_dir: Path, payload_root: Optional[Path]) -> Tuple[str, str, str]:
    for root in (payload_root, repo_dir):
        if root is not None and (root / "version.json").is_file():
            try:
                d = json.loads((root / "version.json").read_text(encoding="utf-8"))
                return str(d.get("version", "")), str(d.get("changelog", "")), str(d.get("exe_sha256", "")).lower()
            except Exception:
                pass
    for p in (repo_dir / "tools" / "war3py_studio" / "war3py_studio" / "__init__.py", repo_dir / "war3py_studio" / "__init__.py"):
        if p.is_file():
            m = re.search(r'__version__\s*=\s*["\']([^"\']+)', p.read_text(encoding="utf-8", errors="ignore"))
            if m:
                return m.group(1), "", ""
    return "", "", ""


def check_app_update(repo_url: str, branch: str = "main", on_log: LogCallback = _default_log) -> UpdateCheckResult:
    out = UpdateCheckResult(local_version=__version__)
    try:
        repo_url, branch = _validate_git_inputs(repo_url, branch)
    except ValueError as exc:
        out.error = str(exc)
        return out
    if not shutil.which("git"):
        out.error = "Git was not found on PATH"
        return out
    cache = _get_update_cache_dir(repo_url)
    if (cache / ".git").is_dir():
        rc, _, err = _run_git(cache, ["fetch", "--depth", "1", "origin", "--", branch], 90)
        if rc == 0:
            rc, _, err = _run_git(cache, ["reset", "--hard", "FETCH_HEAD"], 30)
            if rc == 0:
                _run_git(cache, ["clean", "-fdx"], 30)
    else:
        if cache.exists():
            shutil.rmtree(cache, ignore_errors=True)
        rc, _, err = _run_git(cache.parent, ["clone", "--depth", "1", "--branch", branch, "--", repo_url, cache.name], 120)
    if rc != 0:
        out.error = f"git update failed: {err}"
        return out
    _, out.remote_commit, _ = _run_git(cache, ["log", "-1", "--format=%h | %ad | %s", "--date=short"])
    root, exe = _detect_payload_root(cache)
    if root is None:
        out.error = "repository contains no update payload"
        return out
    remote, out.changelog, expected = _read_remote_version_info(cache, root)
    out.remote_version = remote or __version__
    if remote and is_newer_version(__version__, remote):
        out.error = f"downgrade rejected: remote={remote} < local={__version__}"
        return out
    out.source_root = root
    out.exe_file = exe
    if exe is not None:
        actual = sha256_file(exe)
        if not expected or len(expected) != 64:
            out.sha256_verified = False
            out.error = f"missing or invalid exe_sha256 in version.json (refusing unverified EXE {actual[:16]}...)"
            return out
        if actual != expected:
            out.error = f"SHA-256 mismatch: expected {expected}, got {actual}"
            return out
        out.sha256_verified = True
        out.sha256_detail = f"SHA-256 verified ({actual[:16]}...)"
        cur = get_app_base_dir() / "PY作图小助手.exe"
        out.has_update = is_newer_version(out.remote_version, __version__) or not cur.is_file() or sha256_file(cur) != actual
        out.sync_items.append("PY作图小助手.exe")
    else:
        out.sha256_verified = False
        out.sha256_detail = "template-only update (no EXE hash)"
        out.has_update = is_newer_version(out.remote_version, __version__)
    for rel in ("tools/templates", "tools/w3pack", "使用说明.txt", "CLI使用说明.txt", "创建桌面快捷方式.bat"):
        if (root / rel).exists():
            out.sync_items.append(rel)
    out.ok = True
    return out


def _is_reparse_or_link(p: Path) -> bool:
    try:
        if p.is_symlink():
            return True
        is_junc = getattr(p, "is_junction", None)
        if callable(is_junc) and is_junc():
            return True
    except OSError:
        return True
    return False


def _copy_tree_filtered(src: Path, dst: Path) -> None:
    if _is_reparse_or_link(src):
        raise ValueError(f"symlink/junction rejected during update staging: {src}")
    for item in src.rglob("*"):
        if _is_reparse_or_link(item):
            raise ValueError(f"symlink/junction rejected during update staging: {item}")
        rel = item.relative_to(src)
        if any(part in {"__pycache__", "debug_pkgs", "pydevd_attach_to_process"} for part in rel.parts):
            continue
        if item.is_dir():
            (dst / rel).mkdir(parents=True, exist_ok=True)
            continue
        if any(_has_forbidden_suffix(part) for part in rel.parts):
            raise ValueError(f"forbidden source/debug artifact rejected in update payload: {rel.as_posix()}")
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)


def stage_app_update(check_res: UpdateCheckResult, on_log: LogCallback = _default_log) -> Path:
    if not check_res.ok or check_res.source_root is None:
        raise RuntimeError("update check did not pass")
    if check_res.exe_file is not None and not check_res.sha256_verified:
        raise RuntimeError("refusing to stage unverified EXE update")
    staging = get_app_base_dir() / "_update_staging"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    root = check_res.source_root
    if check_res.exe_file and check_res.exe_file.is_file():
        shutil.copy2(check_res.exe_file, staging / "PY作图小助手.exe")
    if (root / "version.json").is_file():
        shutil.copy2(root / "version.json", staging / "version.json")
    for rel in ("tools/templates", "tools/w3pack"):
        if (root / rel).is_dir():
            _copy_tree_filtered(root / rel, staging / rel)
    for name in ("使用说明.txt", "CLI使用说明.txt", "创建桌面快捷方式.bat", "THIRD_PARTY_NOTICES.md"):
        if (root / name).is_file():
            shutil.copy2(root / name, staging / name)
    on_log("OK", f"staged update at {staging}")
    return staging


def _ps_quote(path: Path) -> str:
    text = str(path)
    for bad in ("\u2018", "\u2019", "\u201a", "\u201b", "\r", "\n"):
        if bad in text:
            raise ValueError(f"unsafe character in update path: {text!r}")
    return "'" + text.replace("'", "''") + "'"


def launch_self_update_script(
    staging_dir: Path,
    on_log: LogCallback = _default_log,
    *,
    app_dir: Optional[Path] = None,
    wait_pid: Optional[int] = None,
) -> Path:
    app = Path(app_dir) if app_dir is not None else get_app_base_dir()
    pid = os.getpid() if wait_pid is None else int(wait_pid)
    token = uuid.uuid4().hex[:10]
    exe = app / "PY作图小助手.exe"
    backup = app.parent / f"_war3py_update_backup_{pid}_{token}"
    ps1 = Path(tempfile.gettempdir()) / f"war3py_apply_update_{pid}_{token}.ps1"
    code = f"""$ErrorActionPreference = 'Stop'
$pidToWait = {pid}
$src = {_ps_quote(Path(staging_dir))}
$dst = {_ps_quote(app)}
$backup = {_ps_quote(backup)}
$exe = {_ps_quote(exe)}
$errLog = Join-Path $dst 'update_error.log'
$backupComplete = $false
$swapStarted = $false

if ($pidToWait -gt 0) {{
    $exited = $false
    for ($i = 0; $i -lt 40; $i++) {{
        if (-not (Get-Process -Id $pidToWait -ErrorAction Ignore)) {{ $exited = $true; break }}
        Start-Sleep -Milliseconds 250
    }}
    if (-not $exited) {{
        "Update aborted: parent process $pidToWait did not exit within timeout." | Out-File -LiteralPath $errLog -Encoding UTF8
        exit 2
    }}
}}

try {{
    if (-not (Test-Path -LiteralPath $src)) {{
        throw "Staging directory missing: $src"
    }}
    if (Test-Path -LiteralPath $backup) {{
        Remove-Item -LiteralPath $backup -Recurse -Force
    }}
    if (Test-Path -LiteralPath $dst) {{
        New-Item -ItemType Directory -Path $backup -Force | Out-Null
        Get-ChildItem -LiteralPath $dst -Force |
            Where-Object {{ $_.Name -ne '_update_staging' -and $_.Name -notlike '_war3py_update_backup_*' -and $_.Name -notlike '_update_backup_*' }} |
            ForEach-Object {{ Copy-Item -LiteralPath $_.FullName -Destination $backup -Recurse -Force }}
        $backupComplete = $true
    }}
    $swapStarted = $true
    Get-ChildItem -LiteralPath $src -Force | ForEach-Object {{
        Copy-Item -LiteralPath $_.FullName -Destination $dst -Recurse -Force
    }}
    Remove-Item -LiteralPath $src -Recurse -Force
    if (Test-Path -LiteralPath $backup) {{
        Remove-Item -LiteralPath $backup -Recurse -Force
    }}
    if (Test-Path -LiteralPath $exe) {{
        Start-Process -FilePath $exe -WorkingDirectory $dst
    }}
}} catch {{
    $origErr = $_.ToString()
    $rbErr = ''
    if ($backupComplete -and $swapStarted -and (Test-Path -LiteralPath $backup)) {{
        try {{
            Get-ChildItem -LiteralPath $backup -Force | ForEach-Object {{
                Copy-Item -LiteralPath $_.FullName -Destination $dst -Recurse -Force
            }}
        }} catch {{
            $rbErr = " | Rollback error: " + $_.ToString()
        }}
    }}
    ("Update failed: " + $origErr + $rbErr) | Out-File -LiteralPath $errLog -Encoding UTF8
    exit 1
}} finally {{
    if (Test-Path -LiteralPath $MyInvocation.MyCommand.Path) {{
        Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction Ignore
    }}
}}
"""
    ps1.write_text(code, encoding="utf-8-sig")
    ps_exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    ps_cmd = str(ps_exe) if ps_exe.is_file() else "powershell"
    subprocess.Popen(
        [ps_cmd, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)],
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    on_log("OK", "transactional self-update script started")
    return ps1


def check_sdk_package_update(
    manifest_url: str,
    expected_abi: int = 1,
    timeout: int = 15,
    *,
    current_sdk_version: str = "",
) -> SdkPackageSpec:
    if not manifest_url:
        raise ValueError("manifest_url is empty")
    raw_idx = _read_url_limited(manifest_url, _MAX_INDEX_BYTES, timeout)
    d = json.loads(raw_idx.decode("utf-8"))
    if isinstance(d, dict) and isinstance(d.get("sdk_packages"), list):
        if not d["sdk_packages"]:
            raise ValueError("sdk_packages list is empty")
        d = d["sdk_packages"][-1]
    if not isinstance(d, dict):
        raise ValueError("sdk_packages manifest must be an object")
    required = ("sdk_version", "abi_version", "min_studio_abi", "archive_url", "archive_sha256")
    missing = [k for k in required if k not in d]
    if missing:
        raise ValueError("missing manifest fields: " + ", ".join(missing))
    abi, minimum = int(d["abi_version"]), int(d["min_studio_abi"])
    if abi < expected_abi or minimum > expected_abi:
        raise ValueError(f"SDK ABI incompatible: abi={abi}, min_studio_abi={minimum}, expected={expected_abi}")
    if current_sdk_version and is_newer_version(current_sdk_version, str(d["sdk_version"])):
        raise ValueError(f"SDK downgrade rejected: remote={d['sdk_version']} < local={current_sdk_version}")
    raw_archive = str(d["archive_url"]).strip()
    if not raw_archive:
        raise ValueError("archive_url is empty")

    local_manifest = _resolve_local_url_path(manifest_url)
    if local_manifest is not None:
        base_dir = local_manifest if local_manifest.is_dir() else local_manifest.parent
        if raw_archive.replace("\\", "/").startswith("//"):
            raise ValueError(f"UNC archive_url rejected: {raw_archive!r}")
        if urllib.parse.urlparse(raw_archive).scheme.lower() in ("http", "https", "file"):
            if urllib.parse.urlparse(raw_archive).scheme.lower() == "file":
                _resolve_local_url_path(raw_archive)
            archive = raw_archive
        else:
            cand = _reject_unc_path(Path(raw_archive))
            if cand.is_absolute():
                raise ValueError(f"absolute local archive_url rejected: {raw_archive!r}")
            resolved_base = base_dir.resolve()
            resolved_cand = (resolved_base / cand).resolve()
            if resolved_cand != resolved_base and resolved_base not in resolved_cand.parents:
                raise ValueError(f"archive_url escapes manifest directory: {raw_archive!r}")
            archive = resolved_cand.as_uri()
    else:
        src_scheme = urllib.parse.urlparse(manifest_url).scheme.lower()
        archive = urllib.parse.urljoin(manifest_url, raw_archive)
        dst_scheme = urllib.parse.urlparse(archive).scheme.lower()
        if dst_scheme not in ("http", "https"):
            raise ValueError(f"remote manifest cannot reference non-HTTP archive URL: {archive!r}")
        if src_scheme == "https" and dst_scheme != "https":
            raise ValueError("HTTPS manifest cannot downgrade archive_url to HTTP")

    return SdkPackageSpec(
        str(d["sdk_version"]),
        abi,
        minimum,
        archive,
        str(d["archive_sha256"]).lower(),
        str(d.get("changelog", "")),
        manifest_url,
    )


def _allowed_archive_schemes_for(pkg: SdkPackageSpec) -> Set[str]:
    if pkg.manifest_url:
        local_manifest = _resolve_local_url_path(pkg.manifest_url)
        if local_manifest is None:
            src_scheme = urllib.parse.urlparse(pkg.manifest_url).scheme.lower()
            return {"https"} if src_scheme == "https" else {"http", "https"}
    return {"http", "https", "file", ""}


def _extract_sdk_zip_safe(archive: Path, staged: Path, expected_abi: int, expected_sdk_version: str) -> None:
    staged.mkdir(parents=True, exist_ok=True)
    root = staged.resolve()
    extracted_bytes = 0
    extracted_files: Set[str] = set()
    seen_casefold: Set[str] = set()

    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        if len(infos) > _MAX_ZIP_ENTRIES:
            raise ValueError(f"SDK archive exceeds max entry count ({_MAX_ZIP_ENTRIES})")
        for info in infos:
            # Reject Unix symlinks AND Windows reparse points (junctions/symlinks)
            if ((info.external_attr >> 16) & 0o170000) == 0o120000 or (info.external_attr & 0x0400) != 0:
                raise ValueError(f"symlink entry rejected: {info.filename}")
            norm_name = info.filename.replace("\\", "/")
            is_dir = info.is_dir() or norm_name.endswith("/")
            pure = _validate_archive_relpath(info.filename, is_dir=is_dir)
            posix_key = pure.as_posix().lower()
            if not is_dir:
                if posix_key in seen_casefold:
                    raise ValueError(f"duplicate or case-colliding ZIP entry rejected: {info.filename}")
                seen_casefold.add(posix_key)
            dest = (staged / pure).resolve()
            if dest != root and root not in dest.parents:
                raise ValueError(f"Zip Slip path rejected: {info.filename}")
            if is_dir:
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, dest.open("wb") as out:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    extracted_bytes += len(chunk)
                    if extracted_bytes > _MAX_ARCHIVE_BYTES:
                        raise ValueError("extracted SDK archive exceeds size limit")
                    out.write(chunk)
            extracted_files.add(pure.as_posix())

    manifest_path = staged / "abi_manifest.json"
    if not manifest_path.is_file():
        raise ValueError("SDK archive missing abi_manifest.json")
    report = validate_runtime_sdk_manifest(
        manifest_path, expected_abi=expected_abi, require_binaries=True, verify_hashes=True
    )
    if not report.ok or report.manifest is None:
        raise ValueError("SDK manifest validation failed: " + "; ".join(report.errors))
    m = report.manifest
    if m.abi_version < expected_abi or m.min_studio_abi > expected_abi:
        raise ValueError(f"SDK manifest ABI mismatch: abi={m.abi_version}, min={m.min_studio_abi}, expected={expected_abi}")
    if expected_sdk_version and m.sdk_version != expected_sdk_version:
        raise ValueError(f"SDK version mismatch: manifest={m.sdk_version!r}, expected={expected_sdk_version!r}")
    if not m.artifacts:
        raise ValueError("SDK manifest declares zero artifacts")
    allowed_files: Set[str] = {"abi_manifest.json"}
    for art in m.artifacts:
        if not art.sha256 or len(art.sha256) != 64:
            raise ValueError(f"SDK manifest artifact missing SHA-256: {art.path}")
        allowed_files.add(_validate_archive_relpath(art.path).as_posix())
    # Reject any undeclared extra files (only allow declared artifacts, abi_manifest.json, and safe stubs/*)
    for rel in sorted(extracted_files):
        if rel in allowed_files:
            continue
        p = Path(rel)
        if ((len(p.parts) >= 2 and p.parts[0].lower() in {"stubs", "stubs_zh"} and p.suffix.lower() in _ALLOWED_STUB_SUFFIXES)
                or (len(p.parts) == 1 and p.name.upper() in {"README.MD", "BINARY_RUNTIME_NOTICE.MD"})):
            continue
        raise ValueError(f"undeclared file in SDK archive rejected: {rel}")


def download_and_apply_sdk_package(
    pkg: SdkPackageSpec,
    target_sdk_dir: Path,
    expected_abi: int = 1,
    timeout: int = 30,
) -> Path:
    if not isinstance(pkg, SdkPackageSpec):
        raise TypeError("pkg must be SdkPackageSpec")
    if pkg.abi_version < expected_abi or pkg.min_studio_abi > expected_abi:
        raise ValueError("SDK ABI is incompatible")
    target = Path(target_sdk_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:12]
    tmp = Path(tempfile.mkdtemp(prefix="war3py_sdk_update_", dir=str(target.parent)))
    archive = tmp / "package.zip"
    staged = tmp / "staged"
    backup = target.parent / f"_sdk_backup_{token}"
    failed_swap = target.parent / f"_sdk_failed_{token}"
    try:
        actual = _stream_url_to_file(
            pkg.archive_url,
            archive,
            _MAX_ARCHIVE_BYTES,
            allowed_schemes=_allowed_archive_schemes_for(pkg),
            timeout=timeout,
        )
        if actual != pkg.archive_sha256.lower():
            raise ValueError(f"archive SHA-256 mismatch: expected {pkg.archive_sha256}, got {actual}")
        _extract_sdk_zip_safe(archive, staged, expected_abi, pkg.sdk_version)

        had_target = target.exists()
        moved_old = False
        swapped_new = False
        try:
            if had_target:
                # Strictly atomic same-volume rename: never partially deletes locked target
                os.rename(str(target), str(backup))
                moved_old = True
            os.rename(str(staged), str(target))
            swapped_new = True
            report = validate_runtime_sdk_manifest(
                target / "abi_manifest.json", expected_abi=expected_abi, require_binaries=True, verify_hashes=True
            )
            if not report.ok:
                raise ValueError("post-swap SDK validation failed: " + "; ".join(report.errors))
        except Exception:
            if swapped_new and target.exists():
                try:
                    os.rename(str(target), str(failed_swap))
                except OSError:
                    shutil.rmtree(target, ignore_errors=True)
            if moved_old and backup.exists():
                os.rename(str(backup), str(target))
            if failed_swap.exists():
                shutil.rmtree(failed_swap, ignore_errors=True)
            raise
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        return target
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def generate_version_manifest(portable_dir: Optional[Path] = None, changelog: str = "") -> Path:
    root = portable_dir or get_app_base_dir()
    exe = root / "PY作图小助手.exe"
    out = root / "version.json"
    out.write_text(
        json.dumps(
            {
                "app": "PY作图小助手",
                "version": __version__,
                "exe_sha256": sha256_file(exe) if exe.is_file() else "",
                "changelog": changelog or f"PY作图小助手 v{__version__} update",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return out
