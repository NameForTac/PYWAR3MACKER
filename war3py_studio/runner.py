"""工具链子进程编排、智能构建运行、一键发布流水线与项目模板初始化。"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import replace as dc_replace
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .blank_map import generate_blank_python_map
from .config import StudioConfig, detect_war3_dir, find_workspace_root
from .path_sync import sync_jass_console, sync_war3map_file
from .static_terrain import export_static_terrain
from .project_meta import (
    ProjectMeta,
    apply_meta_to_lni,
    bump_version,
    load_project_meta,
    save_project_meta,
)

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


def run_process_stream(
    cmd: List[str],
    cwd: Optional[Path] = None,
    on_log: LogCallback = _default_log,
) -> int:
    """运行子进程并实时流式输出日志。"""
    on_log("CMD", " ".join(f'"{c}"' if " " in c else c for c in cmd))
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=creationflags,
    )
    assert proc.stdout is not None
    aborted = False
    try:
        for raw_line in iter(proc.stdout.readline, b""):
            line = _decode_bytes(raw_line).rstrip("\r\n")
            if line:
                on_log("OUT", line)
    except BaseException:
        aborted = True
        raise
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
        if aborted and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except Exception:
                    pass
    rc = proc.wait()
    on_log("INFO" if rc == 0 else "ERROR", f"进程结束，退出码: {rc}")
    return rc


def launch_detached(
    cmd: List[str],
    cwd: Optional[Path] = None,
    on_log: LogCallback = _default_log,
    env: Optional[dict[str, str]] = None,
) -> None:
    """非阻塞启动 GUI 工具（KKWE / 魔兽3）。"""
    on_log("CMD", " ".join(f'"{c}"' if " " in c else c for c in cmd))
    subprocess.Popen(cmd, cwd=str(cwd) if cwd else None, env=env)
    on_log("OK", "已启动外部程序。")


def _build_war3_launch_env(cfg: StudioConfig) -> dict[str, str]:
    """为魔兽 1.27a / KKWE 子进程自动注入 MMR_PYTHON_DLL 与 MMR_PYTHON_HOME，保证自研 mmr_engine.dll 稳定加载内置 32 位 Python 3.14。"""
    env = os.environ.copy()
    py32_candidates = [
        Path(cfg.python32_dir) if getattr(cfg, "python32_dir", "") else None,
        cfg.tools_path / "python314-32",
        Path(__file__).resolve().parents[1] / "tools" / "python314-32",
    ]
    for cand in py32_candidates:
        if cand is None:
            continue
        dll = cand / "python314.dll"
        if dll.is_file():
            env["MMR_PYTHON_DLL"] = str(dll.resolve())
            env["MMR_PYTHON_HOME"] = str(cand.resolve())
            break
    return env


def _is_ascii_no_space(path_str: str) -> bool:
    return all(ord(ch) < 128 for ch in path_str) and (" " not in path_str)


def _pick_ascii_bridge_root(fallback_drive: str = "C:") -> Path:
    """选择一个 100% 纯英文、无空格且可写的桥接根目录。"""
    candidates = []
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidates.append(Path(local_app) / "War3PyStudio")
    prog_data = os.environ.get("PROGRAMDATA", "")
    if prog_data:
        candidates.append(Path(prog_data) / "War3PyStudio")
    candidates.append(Path(f"{fallback_drive}\\War3PyBridge"))
    candidates.append(Path(r"C:\War3PyBridge"))

    for cand in candidates:
        s = str(cand)
        if not _is_ascii_no_space(s):
            continue
        try:
            cand.mkdir(parents=True, exist_ok=True)
            return cand
        except OSError:
            continue
    return Path(r"C:\War3PyBridge")


def ensure_ascii_junction(
    real_dir: Path,
    link_name: str,
    on_log: LogCallback = _default_log,
) -> Path:
    """当目录路径含中文或空格时，自动创建纯英文 NTFS Junction 联接返回，0 磁盘占用且实时同步。"""
    resolved = real_dir.resolve()
    if _is_ascii_no_space(str(resolved)) or os.name != "nt":
        return resolved

    bridge_root = _pick_ascii_bridge_root(resolved.drive or "C:")
    link_path = bridge_root / link_name

    try:
        if link_path.exists() or link_path.is_symlink():
            if Path(os.path.realpath(link_path)).resolve() == resolved:
                return link_path
            # 仅删除旧联接点本身（绝不使用 rmtree，不会影响真实目录）
            subprocess.run(
                ["cmd", "/c", "rmdir", str(link_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )

        res = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_path), str(resolved)],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
        if res.returncode == 0 and link_path.is_dir():
            on_log("INFO", f"已启用纯英文路径桥接: {link_path} -> {resolved}")
            return link_path
        err = _decode_bytes(res.stderr or res.stdout).strip()
        on_log("WARN", f"创建纯英文桥接失败，回退原路径: {err}")
    except Exception as exc:
        on_log("WARN", f"创建纯英文桥接异常，回退原路径: {exc}")
    return resolved


def _lni_newer_than_w3x(lni_dir: Path, w3x_path: Path) -> bool:
    if not lni_dir.is_dir():
        return False
    if not w3x_path.is_file():
        return True
    try:
        w3x_mt = w3x_path.stat().st_mtime
        for sub in ("objects", "table", "map", "trigger", "resource"):
            sdir = lni_dir / sub
            if not sdir.is_dir():
                continue
            for p in sdir.rglob("*"):
                if p.is_file() and p.stat().st_mtime > w3x_mt + 0.05:
                    return True
    except OSError:
        return True
    return False


def _run_w2l_to_w3x(
    w2l_exe: Path,
    mode: str,
    src_lni: Path,
    dst_w3x: Path,
    on_log: LogCallback = _default_log,
) -> int:
    """执行 w2l obj/slk：先输出到纯英文临时文件再覆盖回目标路径，规避 StormLib 中文路径写入静默失败。"""
    _ensure_d4_imports(src_lni)
    tmp_dir = Path(tempfile.mkdtemp(prefix="w2l_out_"))
    tmp_w3x = tmp_dir / "output_map.w3x"
    try:
        rc = run_process_stream(
            [str(w2l_exe), mode, str(src_lni), str(tmp_w3x)],
            cwd=w2l_exe.parent,
            on_log=on_log,
        )
        if rc != 0 or not tmp_w3x.is_file():
            return rc if rc != 0 else 1
        dst_w3x.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tmp_w3x, dst_w3x)
        return 0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


_W3PACK_CACHE_FLAG_PROBE: Dict[Tuple[str, int, int], str] = {}


def _detect_w3pack_cache_flag(w3pack_exe: Path) -> str:
    """探测 w3pack.exe 支持的增量缓存 CLI 参数（Wave 2 优先 --cache-dir，向后兼容 Wave 1 --cache）。"""
    try:
        st = w3pack_exe.stat()
        key = (str(w3pack_exe.resolve()), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return "--cache"
    cached = _W3PACK_CACHE_FLAG_PROBE.get(key)
    if cached is not None:
        return cached
    flag = "--cache"
    try:
        res = subprocess.run(
            [str(w3pack_exe), "pack", "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        help_text = (res.stdout or "") + "\n" + (res.stderr or "")
        if "--cache-dir" in help_text:
            flag = "--cache-dir"
        elif "--cache" in help_text:
            flag = "--cache"
        else:
            flag = ""
    except Exception:
        flag = "--cache"
    _W3PACK_CACHE_FLAG_PROBE[key] = flag
    return flag


def _validate_safe_cache_dir(cache_dir: Optional[Path], *, base_dir: Optional[Path] = None) -> Optional[Path]:
    """校验增量缓存目录安全性（拒绝前导 '-' 参数注入、UNC 远程路径、符号链接与目录联接点，且相对路径绑定至工程根目录防污染 tools/w3pack）。"""
    if cache_dir is None:
        return None
    raw = str(cache_dir).strip()
    if not raw or raw.startswith("-") or raw.startswith("\\\\") or raw.startswith("//"):
        return None
    candidate = cache_dir
    if not candidate.is_absolute():
        anchor = base_dir if base_dir is not None else Path.cwd()
        candidate = anchor / candidate
    raw_c = str(candidate)
    if candidate.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(raw_c)):
        return None
    # Check parent chain for symlinks / junctions if parent already exists
    try:
        parent = candidate.parent
        if parent.exists() and (parent.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(str(parent)))):
            return None
    except OSError:
        return None
    return candidate.resolve()


def _run_w3pack_pack(
    w3pack_exe: Path,
    src_dir: Path,
    dst_w3x: Path,
    mode: str = "dev",
    cache_dir: Optional[Path] = None,
    extra_dirs: Optional[List[Path]] = None,
    injects: Optional[List[Tuple[str, Path]]] = None,
    prune_objects: bool = False,
    scan_dirs: Optional[List[Path]] = None,
    on_log: LogCallback = _default_log,
    incremental_cache: bool = True,
    bc_replace_source: bool = False,
) -> int:
    """调用高速 Rust 内核 w3pack.exe 打包 1.27a .w3x（原生中文路径 + BLAKE3 增量缓存，自动适配 --cache-dir/--cache）。"""
    from .object_editor.store import migrate_lni_table_to_json

    _ensure_d4_imports(src_dir)
    if not (src_dir / "objects").is_dir() and (src_dir / "table").is_dir():
        migrated = migrate_lni_table_to_json(src_dir)
        if migrated > 0:
            on_log("INFO", f"已自动将 {migrated} 个旧版 Lni 物编表迁移为 JSON (objects/*.json)。")

    def _build_cmd(active_cache: Optional[Path], cache_flag: str) -> List[str]:
        c = [
            str(w3pack_exe),
            "pack",
            str(src_dir),
            str(dst_w3x),
            "--mode",
            mode,
        ]
        if active_cache is not None and cache_flag:
            c.extend([cache_flag, str(active_cache)])
        for ed in extra_dirs or []:
            if ed.is_dir():
                c.extend(["--extra-dir", str(ed)])
        for arc, host in injects or []:
            c.extend(["--inject", f"{arc}={host}"])
        if prune_objects:
            c.append("--prune-objects")
            for sd in scan_dirs or []:
                if sd.is_dir():
                    c.extend(["--scan-dir", str(sd)])
        if bc_replace_source:
            c.append("--bc-replace-source")
        return c

    safe_cache = _validate_safe_cache_dir(cache_dir, base_dir=src_dir.parent) if incremental_cache else None
    if cache_dir is not None and incremental_cache and safe_cache is None:
        on_log("WARN", f"已跳过不安全的 w3pack 增量缓存目录（参数注入/UNC/符号链接）: {cache_dir}")
    cache_flag = _detect_w3pack_cache_flag(w3pack_exe) if safe_cache is not None else ""
    cmd = _build_cmd(safe_cache, cache_flag)
    rc = run_process_stream(cmd, cwd=w3pack_exe.parent, on_log=on_log)
    # 缓存损坏自动自愈回退：若带增量缓存打包失败且缓存目录已有残留，清空缓存并洁净重试一次
    if rc != 0 and safe_cache is not None and safe_cache.is_dir():
        try:
            has_entries = any(safe_cache.iterdir())
        except OSError:
            has_entries = False
        if has_entries:
            on_log("WARN", f"w3pack 增量缓存打包返回 {rc}，正在清理受损缓存并执行洁净重建自愈: {safe_cache}")
            shutil.rmtree(safe_cache, ignore_errors=True)
            rc = run_process_stream(_build_cmd(safe_cache, cache_flag), cwd=w3pack_exe.parent, on_log=on_log)
    return rc


def _is_kk_project(cfg: StudioConfig, meta=None) -> bool:
    if _read_project_target_platform(cfg.project_path) == "kk_platform":
        return True
    if meta is None:
        meta = load_project_meta(cfg.project_path, getattr(cfg, "map_lni_dir", None),
                                 default_name=getattr(cfg, "map_name", cfg.project_path.name))
    return getattr(meta, "target_platform", "") == "kk_platform"


def maybe_auto_bake_bc_textures(cfg: StudioConfig, on_log: LogCallback = _default_log,
                                *, force: bool = False) -> dict:
    from .core import bc_texture_baker as baker

    if _is_kk_project(cfg):
        on_log("INFO", "kk_platform 零 PE 合规包不含 DX11 引擎，跳过 BC 烘焙并保留原始贴图。")
        return dict(skipped=True, reason="kk_platform")
    if not force and not getattr(cfg, "auto_bc_bake_on_pack", True):
        return dict(skipped=True, reason="disabled")
    assets = cfg.project_path / "assets"
    if not assets.is_dir():
        return dict(skipped=True, reason="no_assets")
    exe = cfg.runtime_sdk_dir / "bin" / "mmr_tex_cook.exe"
    if not exe.is_file():
        exe = baker.resolve_tex_cook_exe()
    try:
        if exe is None:
            raise FileNotFoundError("mmr_tex_cook.exe")
        result = baker.auto_bake_project_textures_incremental(
            assets, exe_path=exe, manifest_path=cfg.w3pack_cache_dir / "bc_bake_manifest.json",
            prune_orphans=True, resource_dir=cfg.map_lni_dir / "resource" if cfg.map_name else None)
    except FileNotFoundError as exc:
        on_log("WARN", f"BC 烘焙工具或输入缺失，跳过烘焙并继续打包：{exc}")
        return dict(skipped=True, reason="missing_tool")
    if result.get("orphans_removed"):
        on_log("INFO", f"BC 已清理孤儿 DDS 共 {result['orphans_removed']} 个文件，"
               f"释放 {result['orphans_freed_bytes'] / 1048576:.2f} MiB。")
    saved = max(0, result["uncompressed_rgba_bytes"] - result["dds_bytes"])
    on_log("INFO", f"BC 新烘焙 {result['baked_count']} 张，跳过最新 {result['up_to_date_count']}，"
           f"保护路径 {result['protected_skipped']}，预计节省显存 {saved / 1048576:.2f} MiB。")
    if result["failed_count"]:
        on_log("WARN", f"BC 烘焙失败 {result['failed_count']} 项，保留原 PNG。")
    return result


def _sync_baked_dds_to_lni(cfg: StudioConfig, on_log: LogCallback = _default_log) -> int:
    from .core.bc_texture_baker import inspect_dds_header, is_protected_bc_source

    assets = cfg.project_path / "assets"
    lni = cfg.map_lni_dir
    entries = []
    copied = 0
    for src in assets.rglob("*"):
        if src.suffix.lower() != ".dds" or src.is_symlink() or not src.is_file():
            continue
        rel = src.relative_to(assets)
        if any(is_protected_bc_source(rel.with_suffix(ext)) for ext in (".png", ".tga")):
            continue
        try:
            inspect_dds_header(src)
        except (OSError, ValueError) as exc:
            on_log("WARN", f"跳过无效 DDS {rel}：{exc}")
            continue
        dst = lni / "resource" / rel
        if dst.is_symlink() or not dst.resolve().is_relative_to(lni.resolve()):
            raise ValueError(f"DDS 同步路径无效：{rel}")
        entries.append(rel.as_posix().replace("/", "\\"))
        if dst.is_file():
            a, b = src.stat(), dst.stat()
            if a.st_size == b.st_size and a.st_mtime_ns == b.st_mtime_ns:
                try:
                    inspect_dds_header(dst)
                    continue
                except (ValueError, OSError):
                    pass
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied += 1
    if entries:
        imp = lni / "table" / "imp.ini"
        if not imp.resolve().is_relative_to(lni.resolve()):
            raise ValueError("imp.ini 路径超出地图目录")
        imp.parent.mkdir(parents=True, exist_ok=True)
        if not imp.exists():
            _write_imp_ini_entries(imp, sorted(entries))
        else:
            _ensure_imp_entries(imp, sorted(entries))
    if copied:
        on_log("INFO", f"已增量同步 {copied} 张 DDS 到地图资源目录。")
    return copied


def convert_map(cfg: StudioConfig, mode: str, on_log: LogCallback = _default_log) -> int:
    """执行地图解包/打包：优先使用高速 w3pack (Rust + JSON + 增量缓存)，缺失时回退 w2l。"""
    use_w3pack = cfg.w3pack_exe.is_file()

    if mode == "lni":
        if not cfg.map_w3x_path.is_file():
            on_log("ERROR", f"找不到源地图: {cfg.map_w3x_path}")
            return 1
        if use_w3pack:
            on_log("INFO", "开始 w3pack 高速解包 (.w3x -> map/ + objects/*.json)...")
            return run_process_stream(
                [str(cfg.w3pack_exe), "unpack", str(cfg.map_w3x_path), str(cfg.map_lni_dir)],
                cwd=cfg.w3pack_exe.parent,
                on_log=on_log,
            )
        if not cfg.w2l_exe.is_file():
            on_log("ERROR", f"找不到 w3pack.exe 或 w2l.exe: {cfg.w3pack_exe}")
            return 1
        on_log("INFO", "开始 w3x2lni [LNI] 转换...")
        return run_process_stream(
            [str(cfg.w2l_exe), "lni", str(cfg.map_w3x_path), str(cfg.map_lni_dir)],
            cwd=cfg.w2l_exe.parent,
            on_log=on_log,
        )
    if mode in ("obj", "slk", "release"):
        if not cfg.map_lni_dir.is_dir():
            on_log("ERROR", f"找不到地图工程目录: {cfg.map_lni_dir}（请先执行解包地图）")
            return 1
        bake = maybe_auto_bake_bc_textures(cfg, on_log=on_log)
        is_kk_platform = _is_kk_project(cfg)
        effective_bc_replace = bool(getattr(cfg, "bc_replace_source_on_pack", True)) and not is_kk_platform
        if not is_kk_platform:
            _sync_baked_dds_to_lni(cfg, on_log=on_log)
            # A previous sync may still contain DDS files from failed jobs.
            if isinstance(bake, dict) and bake.get("failed_count"):
                effective_bc_replace = False
        _stage_d4_assets(cfg)
        _auto_ensure_hd_minimap(cfg.map_lni_dir, cfg.project_path / "assets", on_log=on_log)

    if mode == "obj":
        if use_w3pack and (cfg.map_lni_dir / "map" / "war3map.w3i").is_file():
            on_log("INFO", "开始 w3pack 增量打包 [dev]（1.27a，兼容 KKWE / 独立 1.27a）...")
            return _run_w3pack_pack(
                cfg.w3pack_exe,
                cfg.map_lni_dir,
                cfg.map_w3x_path,
                mode="dev",
                cache_dir=cfg.w3pack_cache_dir,
                bc_replace_source=effective_bc_replace,
                on_log=on_log,
            )
        if not cfg.w2l_exe.is_file():
            on_log("ERROR", f"找不到 w3pack.exe 或 w2l.exe，且目录缺少 map/war3map.w3i: {cfg.map_lni_dir}")
            return 1
        on_log("INFO", "开始 w3x2lni [OBJ] 转换（旧版无 w3i 二进制目录回退）...")
        return _run_w2l_to_w3x(cfg.w2l_exe, "obj", cfg.map_lni_dir, cfg.map_w3x_path, on_log=on_log)
    elif mode in ("slk", "release"):
        if use_w3pack and (cfg.map_lni_dir / "map" / "war3map.w3i").is_file():
            on_log("INFO", "开始 w3pack 高压缩精简打包 [release]（1.27a）...")
            return _run_w3pack_pack(
                cfg.w3pack_exe,
                cfg.map_lni_dir,
                cfg.map_slk_path,
                mode="release",
                cache_dir=cfg.w3pack_cache_dir,
                bc_replace_source=effective_bc_replace,
                on_log=on_log,
            )
        if not cfg.w2l_exe.is_file():
            on_log("ERROR", f"找不到 w3pack.exe 或 w2l.exe: {cfg.w3pack_exe}")
            return 1
        on_log("INFO", "开始 w3x2lni [SLK] 转换...")
        return _run_w2l_to_w3x(cfg.w2l_exe, "slk", cfg.map_lni_dir, cfg.map_slk_path, on_log=on_log)
    else:
        on_log("ERROR", f"不支持的转换模式: {mode}")
        return 1


def _is_lni_newer_than_w3x(cfg: StudioConfig) -> bool:
    if not cfg.map_lni_dir.is_dir():
        return False
    if not cfg.map_w3x_path.is_file():
        return True
    w3x_mtime = cfg.map_w3x_path.stat().st_mtime
    for p in cfg.map_lni_dir.rglob("*"):
        if p.is_file() and p.stat().st_mtime > w3x_mtime:
            return True
    return False


_IGNORED_ASSET_NAMES = {".gitkeep", "readme.txt", "readme.md", "thumbs.db", ".ds_store"}


def _is_assets_newer_than_resource(cfg: StudioConfig) -> bool:
    """检测项目美术源目录 assets/ 是否有新增或更新文件尚未同步到 dist/maps/<map>/resource/。"""
    assets_dir = cfg.project_path / "assets"
    if not (assets_dir.is_dir() and cfg.map_lni_dir.is_dir()):
        return False
    res_dir = cfg.map_lni_dir / "resource"
    for p in assets_dir.rglob("*"):
        if not p.is_file():
            continue
        if p.name.lower() in _IGNORED_ASSET_NAMES or p.name.startswith("."):
            continue
        rel = p.relative_to(assets_dir)
        dst = res_dir / rel
        if not dst.is_file():
            return True
        try:
            st_src = p.stat()
            st_dst = dst.stat()
            if st_src.st_size != st_dst.st_size or st_src.st_mtime > st_dst.st_mtime:
                return True
        except OSError:
            return True
    return False


def _compute_tables_manifest(tables_dir: Path) -> Dict[str, str]:
    """计算 tables/ 下所有 .xlsx/.csv 文件的相对路径 -> SHA-256 内容哈希映射。"""
    if not tables_dir.is_dir():
        return {}
    manifest: Dict[str, str] = {}
    for p in sorted(tables_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix.lower() not in {".xlsx", ".csv"} or p.name.startswith("~$"):
            continue
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        rel = str(p.relative_to(tables_dir)).replace("\\", "/")
        manifest[rel] = h.hexdigest()
    return manifest


def _tables_manifest_path(cfg: StudioConfig) -> Path:
    from .path_sync import resolve_module_root

    return resolve_module_root(cfg.project_path) / "data" / ".tables_manifest.json"


def _save_tables_manifest(cfg: StudioConfig) -> None:
    manifest = _compute_tables_manifest(cfg.project_path / "tables")
    mpath = _tables_manifest_path(cfg)
    mpath.parent.mkdir(parents=True, exist_ok=True)
    mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def _is_tables_newer_than_data(cfg: StudioConfig) -> bool:
    """基于 SHA-256 内容哈希检测 tables/ 是否有任何增/删/改（含旧时间戳覆盖）。"""
    current = _compute_tables_manifest(cfg.project_path / "tables")
    mpath = _tables_manifest_path(cfg)
    data_init = mpath.parent / "__init__.py"

    if not mpath.is_file():
        return bool(current)

    try:
        saved = json.loads(mpath.read_text(encoding="utf-8"))
        if not isinstance(saved, dict):
            return True
    except Exception:
        return True

    if current != saved:
        return True
    if current and not data_init.is_file():
        return True
    return False


def _is_blueprints_newer_than_compiled(cfg: StudioConfig) -> bool:
    """检测 src/blueprints/*.bp.json 或 custom_nodes.json 是否有新增或更新尚未编译到 trigger/blueprints/*.py。"""
    from . import is_blueprint_enabled

    if not is_blueprint_enabled():
        return False
    from .blueprint import (
        is_trigger_init_wired,
        resolve_blueprint_dirs,
        sanitize_identifier,
    )

    if not cfg.project_path.is_dir():
        return False
    bp_dir, out_dir = resolve_blueprint_dirs(cfg.project_path)
    if not bp_dir.is_dir():
        return False
    bp_files = sorted(bp_dir.glob("*.bp.json"))
    if not bp_files:
        return False
    if not (out_dir / "__init__.py").is_file() or not is_trigger_init_wired(cfg.project_path):
        return True
    cn_path = bp_dir / "custom_nodes.json"
    cn_mtime = cn_path.stat().st_mtime if cn_path.is_file() else 0.0
    for bp_f in bp_files:
        try:
            raw = json.loads(bp_f.read_text(encoding="utf-8"))
            bp_id = sanitize_identifier(str(raw.get("id") or bp_f.stem.replace(".bp", "")), "bp_trigger")
            py_f = out_dir / f"{bp_id}.py"
            if not py_f.is_file():
                return True
            src_mt = max(bp_f.stat().st_mtime, cn_mtime)
            if src_mt > py_f.stat().st_mtime:
                return True
        except Exception:
            return True
    return False


def _auto_compile_blueprints(
    cfg: StudioConfig,
    on_log: LogCallback = _default_log,
    *,
    force: bool = False,
) -> bool:
    """若项目包含 .bp.json 蓝图且有变更（或强制发布编译），自动增量编译全部蓝图并接入 trigger/__init__.py。"""
    from . import is_blueprint_enabled

    if not is_blueprint_enabled():
        return True
    from .blueprint import (
        compile_all_blueprints,
        ensure_trigger_init_imports_blueprints,
        ensure_war3_api_loaded,
        load_custom_nodes_for_project,
        resolve_blueprint_dirs,
    )

    bp_dir, _ = resolve_blueprint_dirs(cfg.project_path)
    if not bp_dir.is_dir() or not any(bp_dir.glob("*.bp.json")):
        return True
    if not force and not _is_blueprints_newer_than_compiled(cfg):
        return True

    on_log("INFO", "检测到蓝图触发器 (blueprints/*.bp.json) 有更新，正在自动编译为独立 Python 代码...")
    ensure_war3_api_loaded(cfg.project_path, cfg.tools_path)
    load_custom_nodes_for_project(cfg.project_path)
    ok_cnt, failed = compile_all_blueprints(cfg.project_path)
    if failed:
        for fname, errs in failed:
            on_log("ERROR", f"蓝图编译失败 [{fname}]: {'; '.join(errs)}")
        return False
    if ok_cnt > 0:
        ensure_trigger_init_imports_blueprints(cfg.project_path)
        on_log("OK", f"已自动编译 {ok_cnt} 张蓝图触发器并确保接入 trigger/__init__.py")
    return True


MULTIPLAYER_TEST_MIX_NAME = "(璇总的)多人测试插件.mix"


def _sync_war3_registry_install_path(war3_root: Path, on_log: LogCallback = _default_log) -> None:
    """确保 HKCU\\Software\\Blizzard Entertainment\\Warcraft III\\InstallPath 与当前魔兽目录一致。"""
    if sys.platform != "win32":
        return
    try:
        import winreg
    except ImportError:
        return

    expected = str(war3_root.resolve())
    subkey = r"Software\Blizzard Entertainment\Warcraft III"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as k:
            try:
                cur_val, _ = winreg.QueryValueEx(k, "InstallPath")
                if str(cur_val).strip() and str(Path(str(cur_val).strip()).resolve()).lower() == expected.lower():
                    return
                on_log("INFO", f"检测到注册表 War3 InstallPath 不一致 ({cur_val})，自动同步为: {expected}")
            except OSError:
                on_log("INFO", f"写入注册表 War3 InstallPath: {expected}")
    except OSError:
        on_log("INFO", f"写入注册表 War3 InstallPath: {expected}")

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, subkey) as k:
            winreg.SetValueEx(k, "InstallPath", 0, winreg.REG_SZ, expected)
    except OSError as exc:
        on_log("WARN", f"同步注册表 War3 InstallPath 失败: {exc}")


def _check_kkwe_multi_warcraft3_enabled(kkwe_dir: Path, on_log: LogCallback = _default_log) -> None:
    """检查 KKWE 的 yd_mutil_warcraft3.dll 多开插件是否启用，未启用则发出提示。"""
    w3_cfg = kkwe_dir / "plugin" / "warcraft3" / "config.cfg"
    if not w3_cfg.is_file():
        return
    try:
        txt = w3_cfg.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return
    for line in txt.splitlines():
        s = line.strip().lower()
        if s.startswith("yd_mutil_warcraft3.dll"):
            parts = s.split("=", 1)
            if len(parts) == 2 and parts[1].strip() == "0":
                on_log("WARN", f"检测到 KKWE 多开插件 yd_mutil_warcraft3.dll 未启用（{w3_cfg}），多开可能被拦截。")
            return


def ensure_war3_multiplayer_plugin(
    war3_root: Path,
    cfg: StudioConfig,
    on_log: LogCallback = _default_log,
) -> bool:
    """启动魔兽前检查魔兽根目录是否已有 (璇总的)多人测试插件.mix，缺失则自动从内置模板补齐。"""
    target_mix = war3_root / MULTIPLAYER_TEST_MIX_NAME
    if target_mix.is_file():
        return True

    tpl_root = _resolve_templates_dir(cfg)
    candidates = []
    if tpl_root is not None:
        candidates.append(tpl_root / "war3_plugins" / MULTIPLAYER_TEST_MIX_NAME)
    candidates.extend([
        cfg.tools_path / "templates" / "war3_plugins" / MULTIPLAYER_TEST_MIX_NAME,
        find_workspace_root() / "tools" / "templates" / "war3_plugins" / MULTIPLAYER_TEST_MIX_NAME,
    ])
    if cfg.kkwe_path:
        candidates.append(cfg.kkwe_path / MULTIPLAYER_TEST_MIX_NAME)

    src_mix = next((p for p in candidates if p.is_file()), None)
    if src_mix is None:
        on_log("WARN", f"未找到内置多人测试插件模板: {candidates[0]}，跳过自动补齐。")
        return False

    try:
        shutil.copy2(src_mix, target_mix)
        on_log("OK", f"检测到魔兽目录缺少多人测试插件，已自动补齐: {target_mix}")
        return True
    except Exception as exc:
        on_log("WARN", f"自动补齐多人测试插件失败（请检查魔兽目录写入权限）: {exc}")
        return False


def stage_map_to_war3_pytest(
    src_w3x: Path,
    cfg: StudioConfig,
    on_log: LogCallback = _default_log,
) -> Optional[Path]:
    """启动前确保多人测试插件就位，并将源地图复制到魔兽端 Maps/PyTest/TestMap.w3x。"""
    war3_str = cfg.war3_dir.strip() if cfg.war3_dir else ""
    if not war3_str or not Path(war3_str).is_dir():
        war3_str = detect_war3_dir()
    if not war3_str or not Path(war3_str).is_dir():
        on_log("ERROR", "未检测到魔兽争霸3安装目录，请先设置魔兽 1.27a 安装路径。")
        return None

    war3_root = Path(war3_str)
    ensure_war3_multiplayer_plugin(war3_root, cfg, on_log=on_log)

    # 魔兽标准地图目录为 Maps，若不存在但存在 Map 则兼容 Map
    if (war3_root / "Maps").is_dir():
        maps_root = war3_root / "Maps"
    elif (war3_root / "Map").is_dir():
        maps_root = war3_root / "Map"
    else:
        maps_root = war3_root / "Maps"

    pytest_dir = maps_root / "PyTest"
    pytest_dir.mkdir(parents=True, exist_ok=True)
    target_w3x = pytest_dir / "TestMap.w3x"

    shutil.copy2(src_w3x, target_w3x)
    on_log("OK", f"已复制测试地图: {src_w3x.name} -> {target_w3x}")
    return target_w3x


def _resolve_standalone_war3_exe(cfg: StudioConfig) -> Optional[Path]:
    """定位独立 1.27a 魔兽主程序（war3.exe / War3.exe / Warcraft III.exe），用于无 KKWE 时的单人回退启动。"""
    war3_str = cfg.war3_dir.strip() if cfg.war3_dir else ""
    if not war3_str or not Path(war3_str).is_dir():
        war3_str = detect_war3_dir()
    if not war3_str or not Path(war3_str).is_dir():
        return None
    war3_root = Path(war3_str)
    for exe_name in ("war3.exe", "War3.exe", "Warcraft III.exe"):
        cand = war3_root / exe_name
        if cand.is_file():
            return cand
    return None


def launch_staged_map_multiplayer_with_kkwe(
    staged_map: Path,
    cfg: StudioConfig,
    player_count: int = 2,
    on_log: LogCallback = _default_log,
) -> bool:
    """参考 War3BuilderExtensionM：直接通过 KKWE 的 YDWEConfig.exe -launchwar3 透传 -host / -join 启动本机多人测试。"""
    n = max(2, min(12, int(player_count)))
    if getattr(cfg, "kkwe_dir", "") and not Path(cfg.kkwe_dir).is_dir():
        cfg.kkwe_dir = ""
    kkwe_dir = cfg.kkwe_path
    kkwe_launcher = cfg.kkwe_launch_exe
    if kkwe_dir is None or not kkwe_launcher.is_file():
        on_log("ERROR", "未检测到 KKWE 启动器，无法启动本机多人测试（请先安装 KKWE 或在系统设置中手动指定 KKWE 目录）。")
        return False

    war3_str = cfg.war3_dir.strip() if cfg.war3_dir else ""
    if not war3_str or not Path(war3_str).is_dir():
        war3_str = detect_war3_dir()
    if not war3_str or not Path(war3_str).is_dir():
        on_log("ERROR", "未检测到魔兽争霸3安装目录，请先设置魔兽 1.27a 安装路径。")
        return False

    war3_root = Path(war3_str)
    _sync_war3_registry_install_path(war3_root, on_log=on_log)

    if not ensure_war3_multiplayer_plugin(war3_root, cfg, on_log=on_log):
        on_log("ERROR", f"缺少 {MULTIPLAYER_TEST_MIX_NAME}，无法启动本机多人测试。")
        return False

    _check_kkwe_multi_warcraft3_enabled(kkwe_dir, on_log=on_log)

    try:
        rel_map = str(staged_map.resolve().relative_to(war3_root.resolve())).replace("/", "\\")
    except ValueError:
        rel_map = str(staged_map)

    use_opengl = os.environ.get("WAR3PY_MP_RENDERER", "").strip().lower() != "d3d9"
    gfx_flags = ["-opengl"] if use_opengl else []

    launch_env = _build_war3_launch_env(cfg)
    host_cmd = [str(kkwe_launcher), "-launchwar3", f"-host {n} {rel_map}", *gfx_flags]
    on_log("INFO", f"正在通过 KKWE 启动本机 {n} 人联机测试（主机 -host {n} {rel_map} + {n - 1} 个 -join，图形={'OpenGL' if use_opengl else 'D3D9'}）...")
    launch_detached(host_cmd, cwd=kkwe_launcher.parent, on_log=on_log, env=launch_env)

    join_cmd = [str(kkwe_launcher), "-launchwar3", "-join", *gfx_flags]
    for _ in range(1, n):
        launch_detached(join_cmd, cwd=kkwe_launcher.parent, on_log=on_log, env=launch_env)

    on_log("OK", f"本机 {n} 人测试全部拉起完成，客户端将自动进入局域网加入房主房间并开局。")
    return True


def launch_w3x_multiplayer_with_kkwe(
    w3x_path: Path,
    cfg: StudioConfig,
    player_count: int = 2,
    on_log: LogCallback = _default_log,
) -> bool:
    """将指定 .w3x 复制到魔兽 Maps\\PyTest\\TestMap.w3x 并以 KKWE 本机多人模式启动。"""
    if not w3x_path.is_file():
        on_log("ERROR", f"找不到地图文件: {w3x_path}")
        return False
    staged_map = stage_map_to_war3_pytest(w3x_path, cfg, on_log=on_log)
    if staged_map is None:
        return False
    return launch_staged_map_multiplayer_with_kkwe(staged_map, cfg, player_count=player_count, on_log=on_log)


def sync_static_terrain_height(
    cfg: StudioConfig, on_log: LogCallback = _default_log, *, quiet_if_missing: bool = True,
) -> bool:
    """同步当前地图的高度表。已是最新也返回 True，缺失或失败返回 False。"""
    try:
        root = cfg.project_path
        data_dir = root / "src" / "data"
        if not data_dir.is_dir():
            data_dir = root / "data"
        w3e = cfg.map_lni_dir / "map" / "war3map.w3e"
        if not data_dir.is_dir() or not w3e.is_file():
            if not quiet_if_missing:
                on_log("WARN", f"未找到数据目录或地形文件，跳过静态高度表同步: {w3e}")
            return False
        status, _, summary = export_static_terrain(
            root, map_name=cfg.map_name, w3e_path=w3e,
            out_path=data_dir / "static_terrain_height.py",
        )
        if status == "ok":
            on_log("OK", summary)
        elif status == "missing" and not quiet_if_missing:
            on_log("WARN", summary)
        return status in ("ok", "skip")
    except Exception as exc:
        on_log("WARN", f"静态地形高度表同步失败: {exc}")
        return False


def smart_run_map(
    cfg: StudioConfig,
    on_log: LogCallback = _default_log,
    player_count: int = 1,
) -> bool:
    """智能启动测试：同步开关 -> (必要时编 Obj) -> 复制到魔兽 Maps\\PyTest\\TestMap.w3x -> 用注册表 KKWE 启动魔兽。

    当 player_count >= 2 时，使用 KKWE yd_loader.dll 注入 + (璇总的)多人测试插件.mix 启动本机多人测试。
    """
    if not (cfg.project_dir or "").strip() or not cfg.project_path.is_dir():
        on_log("ERROR", "请先选择一个有效的地图项目目录后再启动测试。")
        return False
    if not (cfg.map_name or "").strip():
        on_log("ERROR", "请先选择要测试的地图。")
        return False

    is_multiplayer = int(player_count) >= 2
    if getattr(cfg, "kkwe_dir", "") and not Path(cfg.kkwe_dir).is_dir():
        cfg.kkwe_dir = ""
    kkwe_launcher = cfg.kkwe_launch_exe
    has_kkwe = kkwe_launcher.is_file()
    standalone_war3_exe = None if has_kkwe else _resolve_standalone_war3_exe(cfg)
    if is_multiplayer and not has_kkwe:
        on_log("ERROR", "未检测到 KKWE 启动器，无法启动本机多人测试（请先安装 KKWE 或在系统设置中手动指定 KKWE 目录）。")
        return False
    if not has_kkwe and standalone_war3_exe is None:
        on_log("ERROR", "未检测到 KKWE 或魔兽 1.27a 主程序（war3.exe），无法启动测试。")
        return False

    force_rebuild_obj = False

    # 自动同步自有零黑盒无宿主自举文件（callback + mmr_boot.tga）并修复 war3map.j 转义/初始化顺序
    if cfg.auto_obj_before_run and cfg.map_lni_dir.is_dir():
        lni_map_dir = cfg.map_lni_dir / "map"
        lni_res_dir = cfg.map_lni_dir / "resource"
        imp_ini = cfg.map_lni_dir / "table" / "imp.ini"
        synced_boot: List[str] = []
        present_boot: List[str] = []
        for boot_name, target_dir in (("callback", lni_map_dir), ("mmr_boot.tga", lni_res_dir)):
            src_boot = _resolve_sdk_bin_file(cfg, boot_name)
            dst_boot = target_dir / boot_name
            if boot_name == "mmr_boot.tga" and (lni_map_dir / boot_name).is_file():
                (lni_map_dir / boot_name).unlink(missing_ok=True)
                force_rebuild_obj = True
            if src_boot is not None:
                src_bytes = src_boot.read_bytes()
                need_copy = (not dst_boot.is_file()) or (dst_boot.read_bytes() != src_bytes)
                if need_copy:
                    dst_boot.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src_boot, dst_boot)
                    synced_boot.append(boot_name)
                    force_rebuild_obj = True
            if dst_boot.is_file():
                present_boot.append(boot_name)
        for stale_dir in (lni_map_dir, lni_res_dir):
            for stale_name in ("tiara.ai", "tiara.blp", "_pakcrate.pyd"):
                stale_f = stale_dir / stale_name
                if stale_f.is_file():
                    stale_f.unlink(missing_ok=True)
                    force_rebuild_obj = True
        if imp_ini.is_file():
            if _prune_imp_entries(imp_ini, ["tiara.ai", "tiara.blp", "_pakcrate.pyd"]):
                force_rebuild_obj = True
            if present_boot and _ensure_imp_entries(imp_ini, present_boot):
                force_rebuild_obj = True
        if synced_boot:
            on_log("OK", f"已自动同步零黑盒无宿主自举文件: {', '.join(synced_boot)}")

        lni_war3map_j = cfg.map_lni_dir / "map" / "war3map.j"
        if lni_war3map_j.is_file():
            jtxt = lni_war3map_j.read_text(encoding="utf-8", errors="ignore").replace("\r\n", "\n")
            changed_j = False
            norm_j = jtxt
            migrated_j, n_sub = _migrate_jass_boot_call(norm_j)
            if n_sub > 0:
                norm_j = migrated_j
                changed_j = True
                force_rebuild_obj = True
            bad_dnc = '"Environment\\DNC\\DNCLordaeron\\DNCLordaeronTerrain\\DNCLordaeronTerrain.mdl", "Environment\\DNC\\DNCLordaeron\\DNCLordaeronUnit\\DNCLordaeronUnit.mdl"'
            good_dnc = '"Environment\\\\DNC\\\\DNCLordaeron\\\\DNCLordaeronTerrain\\\\DNCLordaeronTerrain.mdl", "Environment\\\\DNC\\\\DNCLordaeron\\\\DNCLordaeronUnit\\\\DNCLordaeronUnit.mdl"'
            if bad_dnc in norm_j:
                norm_j = norm_j.replace(bad_dnc, good_dnc)
                changed_j = True
            old_mh_block = (
                "    boolean zMHInit___MEMHACK_INITIALIZED = false\n"
                "    integer MEMHACK_FLAG_DISABLE_WENHAO = 1\n"
                "    integer MEMHACK_FLAG_DISABLE_MEMHACK = 0\n"
                "    integer MEMHACK_FLAG_DISABLE_JAPI_DAMAGE = 0"
            )
            new_mh_block = (
                "    constant integer MEMHACK_FLAG_DISABLE_WENHAO = 1\n"
                "    constant integer MEMHACK_FLAG_DISABLE_MEMHACK = 0\n"
                "    constant integer MEMHACK_FLAG_DISABLE_JAPI_DAMAGE = 1\n"
                "    boolean zMHInit___MEMHACK_INITIALIZED = false"
            )
            if old_mh_block in norm_j:
                norm_j = norm_j.replace(old_mh_block, new_mh_block)
                changed_j = True
            elif "    integer MEMHACK_FLAG_DISABLE_JAPI_DAMAGE = 0" in norm_j:
                norm_j = norm_j.replace(
                    "    integer MEMHACK_FLAG_DISABLE_WENHAO = 1",
                    "    constant integer MEMHACK_FLAG_DISABLE_WENHAO = 1",
                ).replace(
                    "    integer MEMHACK_FLAG_DISABLE_MEMHACK = 0",
                    "    constant integer MEMHACK_FLAG_DISABLE_MEMHACK = 0",
                ).replace(
                    "    integer MEMHACK_FLAG_DISABLE_JAPI_DAMAGE = 0",
                    "    constant integer MEMHACK_FLAG_DISABLE_JAPI_DAMAGE = 1",
                )
                changed_j = True
            old_main = "function main takes nothing returns nothing\n    call SetCameraBounds("
            if old_main in norm_j and "    call InitBlizzard()\n    call memhack_init()" in norm_j:
                norm_j = norm_j.replace("    call InitBlizzard()\n    call memhack_init()", "    call InitBlizzard()")
                norm_j = norm_j.replace(
                    old_main,
                    "function main takes nothing returns nothing\n    call memhack_init()\n    call SetCameraBounds(",
                )
                changed_j = True
            if changed_j:
                lni_war3map_j.write_text(norm_j, encoding="utf-8")
                on_log("OK", "已自动修复 war3map.j 的转义与 memhack_init 初始化顺序。")

    # 补齐或自动升级开发期实时调试桥 src/utils/studio_bridge.py（多开独占端口防劫持）
    from .path_sync import resolve_module_root, sync_debug_py

    mod_root = resolve_module_root(cfg.project_path)
    dst_bridge = mod_root / "utils" / "studio_bridge.py"
    tpl_root = _resolve_templates_dir(cfg)
    tpl_bridge_candidates = []
    if tpl_root is not None:
        tpl_bridge_candidates.append(tpl_root / "project_base" / "utils" / "studio_bridge.py")
    tpl_bridge_candidates.extend([
        cfg.tools_path / "templates" / "project_base" / "utils" / "studio_bridge.py",
        find_workspace_root() / "tools" / "templates" / "project_base" / "utils" / "studio_bridge.py",
    ])
    tpl_bridge = next((p for p in tpl_bridge_candidates if p.is_file()), None)
    if tpl_bridge is not None:
        need_update_bridge = not dst_bridge.is_file()
        if not need_update_bridge:
            try:
                old_bridge = dst_bridge.read_text(encoding="utf-8", errors="ignore")
                if (
                    "加入端 (-join) 自动跳过调试桥监听" not in old_bridge
                    or "ui_pull_game_data" not in old_bridge
                    or "ui_pull_live_scene" not in old_bridge
                ):
                    need_update_bridge = True
            except Exception:
                pass
        if need_update_bridge:
            dst_bridge.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tpl_bridge, dst_bridge)
            on_log("OK", f"已同步支持 UI 实时联调的调试桥: {dst_bridge}")

    # 补齐通用 .ui.json 运行时加载器 src/ui/u16_layout_loader.py（带单调版本号守卫，绝不回滚项目已升级的高版本文件）
    dst_ui_loader = mod_root / "ui" / "u16_layout_loader.py"
    tpl_ui_loader_candidates = []
    if tpl_root is not None:
        tpl_ui_loader_candidates.append(tpl_root / "project_base" / "ui" / "u16_layout_loader.py")
    tpl_ui_loader_candidates.extend([
        cfg.tools_path / "templates" / "project_base" / "ui" / "u16_layout_loader.py",
        find_workspace_root() / "tools" / "templates" / "project_base" / "ui" / "u16_layout_loader.py",
    ])
    tpl_ui_loader = next((p for p in tpl_ui_loader_candidates if p.is_file()), None)
    if tpl_ui_loader is not None:
        need_loader = not dst_ui_loader.is_file()
        if not need_loader:
            try:
                old_loader = dst_ui_loader.read_text(encoding="utf-8", errors="ignore")
                tpl_loader_txt = tpl_ui_loader.read_text(encoding="utf-8", errors="ignore")
                dst_ver = _read_template_version(old_loader, "_LOADER_TEMPLATE_VERSION")
                tpl_ver = _read_template_version(tpl_loader_txt, "_LOADER_TEMPLATE_VERSION")
                if dst_ver < tpl_ver:
                    need_loader = True
                elif dst_ver == tpl_ver and tpl_ver == 0 and (
                    '"model3d"' not in old_loader
                    or "button_row" not in old_loader
                    or "load_all_ui_layouts" not in old_loader
                    or "WAR3PY_UI_LAYOUTS_DIR" not in old_loader
                ):
                    need_loader = True
            except Exception:
                pass
        if need_loader:
            dst_ui_loader.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tpl_ui_loader, dst_ui_loader)
            on_log("OK", f"已同步支持发布版资源读取与原地联调的 ImGui 布局加载器: {dst_ui_loader}")

    # 若启用了 debugpy 调试，自动创建/同步多开防冲突版 debug.py，并在 .venv 缺少 debugpy 时补齐
    if cfg.enable_debug:
        dbg_sync_msg = sync_debug_py(cfg.project_path, dry_run=False, create_if_missing=True)
        if "[已更新]" in dbg_sync_msg:
            on_log("OK", f"已同步多开感知版 debug.py: {dbg_sync_msg}")
        venv_sp = cfg.project_path / ".venv-3.14.3" / "Lib" / "site-packages"
        if not venv_sp.is_dir():
            ensure_project_venv(cfg.project_path, cfg, on_log=on_log)
        tpl_dbg_candidates = []
        if tpl_root is not None:
            tpl_dbg_candidates.append(tpl_root / "project_base" / "debug_pkgs")
        tpl_dbg_candidates.extend([
            cfg.tools_path / "templates" / "project_base" / "debug_pkgs",
            find_workspace_root() / "tools" / "templates" / "project_base" / "debug_pkgs",
        ])
        tpl_dbg = next((p for p in tpl_dbg_candidates if (p / "debugpy").is_dir()), None)
        if venv_sp.is_dir() and not (venv_sp / "debugpy").is_dir() and tpl_dbg is not None:
            for pkg_item in tpl_dbg.iterdir():
                if pkg_item.is_dir() and pkg_item.name.startswith("debugpy"):
                    shutil.copytree(pkg_item, venv_sp / pkg_item.name, dirs_exist_ok=True)
            on_log("OK", f"已自动为虚拟环境补齐 32 位 debugpy: {venv_sp / 'debugpy'}")

    # 检测表格区 (tables/) 是否有更新，若有则启动测试前自动增量解析配表
    if _is_tables_newer_than_data(cfg):
        on_log("INFO", "检测到表格区 (tables/) 有更新，启动测试前先自动解析配表...")
        if run_parse_tables(cfg, on_log=on_log) != 0:
            on_log("ERROR", "配表自动解析失败，已中止启动魔兽。")
            return False

    # 检测蓝图区 (src/blueprints/*.bp.json) 是否有更新，若有则启动前自动编译并接入 trigger/__init__.py
    if not _auto_compile_blueprints(cfg, on_log=on_log, force=False):
        on_log("ERROR", "蓝图自动编译失败，已中止启动魔兽。")
        return False

    # 检测美术资源源目录 (assets/) 是否有新增或更新，若有则在启动测试前自动同步至地图 resource/
    if cfg.auto_obj_before_run:
        maybe_auto_bake_bc_textures(cfg, on_log=on_log)
    if cfg.auto_obj_before_run and _is_assets_newer_than_resource(cfg):
        on_log("INFO", "检测到美术资源目录 (assets/) 有更新，启动测试前先自动同步至地图 resource/...")
        if run_sync_assets(cfg, on_log=on_log) != 0:
            on_log("ERROR", "美术资源同步失败，已中止启动魔兽。")
            return False
        force_rebuild_obj = True

    if (cfg.map_lni_dir / "map" / "war3map.w3e").is_file():
        sync_static_terrain_height(cfg, on_log=on_log)

    # 如果存在 Lni 目录且开启自动编译，联动同步 war3map.py 调试/测试开关
    if is_multiplayer:
        on_log("INFO", "本机多人调试策略：已禁用 debugpy (VSCode F5)，仅主机开启 PY作图小助手实时调试终端 (15679)。")

    lni_war3map = cfg.map_lni_dir / "map" / "war3map.py"
    dist_war3map = cfg.project_path / "dist" / "war3map.py"
    if lni_war3map.is_file():
        sync_msg = sync_war3map_file(
            lni_war3map,
            cfg.project_path,
            enable_debug=cfg.enable_debug,
            enable_test=cfg.enable_test,
            dry_run=False,
        )
        if "[已更新]" in sync_msg:
            force_rebuild_obj = True
            on_log("INFO", f"已自动联动同步地图开关: {sync_msg}")
    else:
        on_log("WARN", f"未找到 Lni 入口 {lni_war3map}，调试/测试开关无法写入 .w3x（请先执行一次「地图转 Lni」）。")

    if dist_war3map.is_file():
        sync_war3map_file(
            dist_war3map,
            cfg.project_path,
            enable_debug=cfg.enable_debug,
            enable_test=cfg.enable_test,
            dry_run=False,
        )

    if cfg.auto_obj_before_run and (force_rebuild_obj or _is_lni_newer_than_w3x(cfg)):
        on_log("INFO", "检测到 Lni 目录或调试开关有更新，先自动编译为 Obj 地图...")
        rc = convert_map(cfg, "obj", on_log=on_log)
        if rc != 0:
            on_log("ERROR", "Obj 编译失败，已中止启动魔兽。")
            return False

    if not cfg.map_w3x_path.is_file():
        on_log("ERROR", f"找不到地图文件: {cfg.map_w3x_path}")
        return False

    staged_map = stage_map_to_war3_pytest(cfg.map_w3x_path, cfg, on_log=on_log)
    if staged_map is None:
        return False

    if is_multiplayer:
        return launch_staged_map_multiplayer_with_kkwe(
            staged_map,
            cfg,
            player_count=int(player_count),
            on_log=on_log,
        )

    war3_str = cfg.war3_dir.strip() if cfg.war3_dir else ""
    if not war3_str or not Path(war3_str).is_dir():
        war3_str = detect_war3_dir()
    if war3_str and Path(war3_str).is_dir():
        _sync_war3_registry_install_path(Path(war3_str), on_log=on_log)

    launch_env = _build_war3_launch_env(cfg)
    if has_kkwe:
        cmd = [str(kkwe_launcher), "-launchwar3", "-loadfile", str(staged_map)]
        launch_detached(cmd, cwd=kkwe_launcher.parent, on_log=on_log, env=launch_env)
    else:
        assert standalone_war3_exe is not None
        on_log("INFO", f"未检测到 KKWE，已自动回退独立 1.27a 启动单人测试: {standalone_war3_exe}")
        cmd = [str(standalone_war3_exe), "-window", "-loadfile", str(staged_map)]
        launch_detached(cmd, cwd=standalone_war3_exe.parent, on_log=on_log, env=launch_env)
    return True


def _find_war3_processes() -> List[tuple[str, int]]:
    """通过 tasklist 枚举当前正在运行的魔兽争霸3相关进程 (name, pid)。"""
    targets = {"war3.exe", "frozen throne.exe", "warcraft iii.exe", "unicrashreporter.exe"}
    found: List[tuple[str, int]] = []
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
        )
        text = _decode_bytes(res.stdout)
        for line in text.splitlines():
            line = line.strip()
            if not line or not line.startswith('"'):
                continue
            cols = [c.strip('"') for c in line.split('","')]
            if len(cols) >= 2 and cols[0].lower() in targets:
                try:
                    found.append((cols[0], int(cols[1])))
                except ValueError:
                    pass
    except Exception:
        pass
    return found


def kill_war3(on_log: LogCallback = _default_log) -> bool:
    """强制结束卡死或残留的魔兽争霸3进程（支持进程树强杀 + 权限不足自动 UAC 提权）。"""
    procs = _find_war3_processes()
    if not procs:
        on_log("INFO", "当前未发现正在运行的魔兽争霸3进程。")
        return False

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    killed_any = False
    denied_procs: List[tuple[str, int]] = []

    for name, pid in procs:
        res = subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
        )
        out = _decode_bytes(res.stdout).strip()
        if res.returncode == 0:
            on_log("OK", f"已强制结束进程: {name} (PID={pid})")
            killed_any = True
        else:
            on_log("WARN", f"普通权限结束 {name} (PID={pid}) 失败: {out or res.returncode}")
            denied_procs.append((name, pid))

    # 若存在管理员权限启动的魔兽进程，自动触发 UAC 提权强杀
    if denied_procs and sys.platform == "win32":
        pid_args = " ".join(f"/PID {pid}" for _, pid in denied_procs)
        args = f"/F /T {pid_args}"
        on_log("INFO", f"检测到受保护/管理员权限进程，正在请求管理员权限强杀: taskkill {args}")
        try:
            ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", "taskkill.exe", args, None, 0)
            if ret > 32:
                on_log("OK", "已提交管理员权限强制结束请求（请在弹出的 UAC 窗口中点“是”）。")
                killed_any = True
            else:
                on_log("ERROR", f"管理员权限强杀未执行（返回值: {ret}，可能取消了 UAC 授权）。")
        except Exception as exc:
            on_log("ERROR", f"提权强杀失败: {exc}")

    return killed_any


def open_in_vscode(project_dir: Path, on_log: LogCallback = _default_log) -> bool:
    """使用 VSCode 打开指定项目目录。"""
    if not project_dir.is_dir():
        on_log("ERROR", f"项目目录不存在: {project_dir}")
        return False
    code_exe = shutil.which("code.cmd") or shutil.which("code")
    if not code_exe:
        on_log("WARN", "未在系统 PATH 中找到 VSCode (code)，请确认已安装 VSCode。")
        return False
    launch_detached([code_exe, str(project_dir)], on_log=on_log)
    return True


def open_folder(folder: Path, create_if_missing: bool = False, on_log: LogCallback = _default_log) -> bool:
    """在系统资源管理器中打开目录。"""
    if create_if_missing:
        folder.mkdir(parents=True, exist_ok=True)
    if not folder.is_dir():
        on_log("WARN", f"目录不存在: {folder}")
        return False
    try:
        os.startfile(str(folder))  # type: ignore[attr-defined]
        on_log("OK", f"已打开目录: {folder}")
        return True
    except Exception as exc:
        on_log("ERROR", f"打开目录失败: {exc}")
        return False


def _resolve_templates_dir(cfg: Optional[StudioConfig]) -> Optional[Path]:
    """解析单一模板真相源目录（优先 Studio 内置 templates，回退外部 tools/templates）。"""
    candidates: List[Path] = []
    if cfg is not None:
        tpl_prop = getattr(cfg, "templates_dir", None)
        if tpl_prop is not None:
            candidates.append(Path(tpl_prop))
        candidates.append(cfg.tools_path / "templates")
    candidates.extend(
        (
            Path(__file__).resolve().parents[1] / "tools" / "templates",
            find_workspace_root() / "tools" / "templates",
        )
    )
    return next((c for c in candidates if c.is_dir()), None)


def _resolve_sdk_root(cfg: StudioConfig) -> Optional[Path]:
    """解析唯一 32 位 U1~U5 runtime_sdk 根目录（显式设置 WAR3PY_RUNTIME_SDK_DIR 时严格 fail-closed，不静默回退）。"""
    env_sdk = os.environ.get("WAR3PY_RUNTIME_SDK_DIR", "").strip()
    if env_sdk:
        p = Path(env_sdk)
        return p if (p / "abi_manifest.json").is_file() else None
    candidates: List[Path] = [
        cfg.runtime_sdk_dir,
        cfg.tools_path / "runtime_sdk",
        find_workspace_root() / "tools" / "runtime_sdk",
        Path(__file__).resolve().parents[1] / "tools" / "runtime_sdk",
        Path.cwd() / "tools" / "runtime_sdk",
    ]
    # 优先选含完整二进制的目录，其次回退含 abi_manifest.json 的目录
    for c in candidates:
        if (c / "bin" / "mmr_engine.dll").is_file() and (c / "abi_manifest.json").is_file():
            return c
    return next((c for c in candidates if (c / "abi_manifest.json").is_file()), None)


def _resolve_sdk_bin_file(cfg: StudioConfig, filename: str) -> Optional[Path]:
    """定位 tools/runtime_sdk/bin/<filename>（显式设置 WAR3PY_RUNTIME_SDK_DIR 时严格 fail-closed）。"""
    env_sdk = os.environ.get("WAR3PY_RUNTIME_SDK_DIR", "").strip()
    if env_sdk:
        for c in (Path(env_sdk) / "bin" / filename, Path(env_sdk) / filename):
            if c.is_file():
                return c
        return None
    candidates: List[Path] = []
    sdk_root = _resolve_sdk_root(cfg)
    if sdk_root is not None:
        candidates.append(sdk_root / "bin" / filename)
    candidates.extend(
        (
            cfg.runtime_sdk_dir / "bin" / filename,
            cfg.tools_path / "runtime_sdk" / "bin" / filename,
            find_workspace_root() / "tools" / "runtime_sdk" / "bin" / filename,
            Path(__file__).resolve().parents[1] / "tools" / "runtime_sdk" / "bin" / filename,
            Path.cwd() / "tools" / "runtime_sdk" / "bin" / filename,
        )
    )
    return next((c for c in candidates if c.is_file()), None)


def sync_project_engine_sdk(
    cfg: StudioConfig,
    on_log: LogCallback = _default_log,
) -> Dict[str, object]:
    """将当前 Studio 唯一 32 位 runtime_sdk 同步到目标地图工程（存根、mmr_render SDK、自举文件与 project.toml 版本印记）。"""
    from .core.runtime_sdk_manifest import validate_runtime_sdk_manifest
    from .path_sync import resolve_module_root

    result: Dict[str, object] = {
        "ok": False,
        "sdk_version": "",
        "abi_version": 0,
        "engine_dll_sha256": "",
        "synced_files": [],
        "error": "",
    }
    if not (cfg.project_dir or "").strip() or not cfg.project_path.is_dir():
        result["error"] = "请先选择一个有效的地图项目目录"
        on_log("ERROR", str(result["error"]))
        return result

    sdk_root = _resolve_sdk_root(cfg)
    if sdk_root is None or not (sdk_root / "abi_manifest.json").is_file():
        result["error"] = f"未找到有效的 runtime_sdk 目录: {cfg.runtime_sdk_dir}"
        on_log("ERROR", str(result["error"]))
        return result

    report = validate_runtime_sdk_manifest(
        sdk_root / "abi_manifest.json", require_binaries=True, verify_hashes=True
    )
    if not report.ok or report.manifest is None:
        result["error"] = "Runtime SDK 清单校验失败: " + "; ".join(report.errors)
        on_log("ERROR", str(result["error"]))
        return result

    manifest = report.manifest
    engine_sha = ""
    for art in manifest.artifacts:
        if art.path.replace("\\", "/").lower() == "bin/mmr_engine.dll":
            engine_sha = art.sha256.lower()
            break

    synced: List[str] = []
    mod_root = resolve_module_root(cfg.project_path)

    # 1. 同步 Python 类型存根 (stubs_zh 优先，回退 stubs)
    stub_src = next(
        (
            p
            for p in (
                sdk_root / "stubs_zh" / "mmr_engine.pyi",
                sdk_root / "stubs" / "mmr_engine.pyi",
            )
            if p.is_file()
        ),
        None,
    )
    if stub_src is not None:
        stub_dst = mod_root / "stubs" / "mmr_engine.pyi"
        stub_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(stub_src, stub_dst)
        synced.append("stubs/mmr_engine.pyi")
        venv_sp = cfg.venv_path / "Lib" / "site-packages"
        if venv_sp.is_dir():
            shutil.copy2(stub_src, venv_sp / "mmr_engine.pyi")

    # 2. 同步 U1~U5 渲染 SDK (mmr_render.py / 按需 mmr_render.lua)
    meta = load_project_meta(cfg.project_path, cfg.map_lni_dir if cfg.map_lni_dir.is_dir() else None, default_name=cfg.map_name or cfg.project_path.name)
    py_sdk_src = sdk_root / "sdk" / "python" / "mmr_render.py"
    if py_sdk_src.is_file():
        sdk_dst_dir = mod_root / "sdk"
        sdk_dst_dir.mkdir(parents=True, exist_ok=True)
        init_py = sdk_dst_dir / "__init__.py"
        if not init_py.is_file():
            init_py.write_text('"""MMR Engine U1~U5 Python SDK package (auto-synced by War3Py Studio)."""\n', encoding="utf-8")
        shutil.copy2(py_sdk_src, sdk_dst_dir / "mmr_render.py")
        synced.append("sdk/mmr_render.py")
    if meta.script_runtime == "lua551":
        lua_sdk_src = sdk_root / "sdk" / "lua" / "mmr_render.lua"
        if lua_sdk_src.is_file():
            lua_dst = mod_root / "sdk" / "mmr_render.lua"
            lua_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(lua_sdk_src, lua_dst)
            synced.append("sdk/mmr_render.lua")

    # 3. 同步 Lni 地图目录中的自举文件 (callback + mmr_boot.tga) 并清理黑盒旧残余
    if cfg.map_lni_dir.is_dir() and meta.target_platform != "kk_platform":
        lni_map_dir = cfg.map_lni_dir / "map"
        lni_res_dir = cfg.map_lni_dir / "resource"
        imp_ini = cfg.map_lni_dir / "table" / "imp.ini"
        present_boot: List[str] = []
        for boot_name, target_dir in (("callback", lni_map_dir), ("mmr_boot.tga", lni_res_dir)):
            src_boot = sdk_root / "bin" / boot_name
            dst_boot = target_dir / boot_name
            if boot_name == "mmr_boot.tga" and (lni_map_dir / boot_name).is_file():
                (lni_map_dir / boot_name).unlink(missing_ok=True)
            if src_boot.is_file():
                target_dir.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src_boot, dst_boot)
                synced.append(f"lni/{boot_name}")
                present_boot.append(boot_name)
        for stale_dir in (lni_map_dir, lni_res_dir):
            for stale_name in ("tiara.ai", "tiara.blp", "_pakcrate.pyd"):
                (stale_dir / stale_name).unlink(missing_ok=True)
        if imp_ini.is_file():
            _prune_imp_entries(imp_ini, ["tiara.ai", "tiara.blp", "_pakcrate.pyd"])
            if present_boot:
                _ensure_imp_entries(imp_ini, present_boot)

    # 4. 在 project.toml 写入当前已同步的引擎库版本印记
    if hasattr(meta, "engine_sdk_version"):
        meta.engine_sdk_version = manifest.sdk_version
    if hasattr(meta, "engine_sdk_sha256"):
        meta.engine_sdk_sha256 = engine_sha
    save_project_meta(cfg.project_path, meta)

    result.update(
        ok=True,
        sdk_version=manifest.sdk_version,
        abi_version=manifest.abi_version,
        engine_dll_sha256=engine_sha,
        synced_files=synced,
    )
    on_log(
        "OK",
        f"已同步引擎库到当前项目: SDK v{manifest.sdk_version} (ABI v{manifest.abi_version}, "
        f"DLL={engine_sha[:12]}...), 更新 {len(synced)} 项 ({', '.join(synced)})",
    )
    return result


def verify_pakcrate(cfg: StudioConfig, on_log: LogCallback = _default_log) -> int:
    """零 LGPL 自研 MPAK v1 打包链路与 Runtime SDK ABI 清单自检（零外部 .exe 依赖）。"""
    from .core.mpak_builder import _zstd_backend, build_mpak, parse_mpak
    from .core.runtime_sdk_manifest import validate_runtime_sdk_manifest

    on_log("INFO", "开始校验零 LGPL MPAK v1 内存包引擎与 Runtime SDK 清单完整性...")
    zstd_label = "unavailable"
    try:
        with tempfile.TemporaryDirectory(prefix="war3py_mpak_chk_") as td:
            probe = Path(td) / "probe.py"
            probe.write_text("VALUE = 42\nPAYLOAD = 'MPAK_ZSTD_CHECK_' * 32\n", encoding="utf-8")
            raw = build_mpak(Path(td), optimize=1, compress=True, include_source=False)
            entries = parse_mpak(raw, verify_crc=True)
            if not any(name.endswith("probe.pyc") for name in entries):
                on_log("ERROR", "MPAK v1 自检失败：未找到编译后的 probe.pyc 条目")
                return 1
            zstd_mod = _zstd_backend()
            if zstd_mod is not None:
                raw_z = build_mpak(Path(td), optimize=1, compress=True, compression="zstd", include_source=False)
                entries_z = parse_mpak(raw_z, verify_crc=True)
                if not any(name.endswith("probe.pyc") for name in entries_z):
                    on_log("ERROR", "MPAK v1 Zstd 自检失败：未找到编译后的 probe.pyc 条目")
                    return 1
                zstd_label = f"OK({zstd_mod.__name__})"
            else:
                on_log("WARN", "当前 Python 运行时缺少 Zstd 后端（compression.zstd / zstandard），MPAK Zstd 不可用")
    except Exception as exc:
        on_log("ERROR", f"MPAK v1 内存包自检异常: {exc}")
        return 1

    sdk_root = _resolve_sdk_root(cfg)
    manifest_path = (sdk_root / "abi_manifest.json") if sdk_root is not None else cfg.runtime_sdk_manifest
    if not manifest_path.is_file():
        on_log("ERROR", f"找不到 Runtime SDK ABI 清单: {manifest_path}")
        return 1

    report = validate_runtime_sdk_manifest(manifest_path, require_binaries=True, verify_hashes=True)
    if not report.ok:
        on_log("ERROR", "Runtime SDK 清单校验失败: " + "; ".join(report.errors))
        return 1

    on_log(
        "OK",
        f"零 LGPL MPAK v1 与 Runtime SDK 校验通过 (SDK={report.manifest.sdk_version if report.manifest else '?'}, ABI={report.manifest.abi_version if report.manifest else '?'}, Zstd={zstd_label})",
    )
    return 0


def ensure_project_venv(
    project_dir: Path,
    cfg: StudioConfig,
    template_project: Optional[Path] = None,
    on_log: LogCallback = _default_log,
) -> bool:
    """确保项目内存在 32 位 .venv-3.14.3 虚拟环境（缺失时用内置 Python 自动创建）。"""
    venv_dir = project_dir / ".venv-3.14.3"
    if (venv_dir / "Lib" / "site-packages").is_dir():
        return True

    py32_dir = Path(cfg.python32_dir) if cfg.python32_dir else (cfg.tools_path / "python314-32")
    py_exe = py32_dir / "python.exe"
    if not py_exe.is_file():
        py_exe = cfg.tools_path / "python314-32" / "python.exe"
    if not py_exe.is_file():
        on_log("ERROR", f"缺少内置 32 位 Python，无法自动创建虚拟环境: {py_exe}")
        return False

    on_log("INFO", f"未发现 .venv-3.14.3，正在使用内置 32 位 Python 自动创建虚拟环境 -> {venv_dir} ...")
    rc = run_process_stream([str(py_exe), "-m", "venv", str(venv_dir)], cwd=project_dir, on_log=on_log)
    if rc != 0 or not (venv_dir / "Lib" / "site-packages").is_dir():
        on_log("ERROR", "自动创建虚拟环境失败。")
        return False

    # 自动拷贝 jass / jass_type 类型存根（优先从软件内置 project_base/stubs，其次模板项目）
    dst_sp = venv_dir / "Lib" / "site-packages"
    tpl_root = _resolve_templates_dir(cfg)
    stub_sources = []
    if tpl_root is not None:
        stub_sources.append(tpl_root / "project_base" / "stubs")
    stub_sources.append(cfg.tools_path / "templates" / "project_base" / "stubs")
    if template_project and template_project.is_dir():
        stub_sources.append(template_project / ".venv-3.14.3" / "Lib" / "site-packages")
    for stub_name in ("jass", "jass_type"):
        for src_root in stub_sources:
            src_stub = src_root / stub_name
            if src_stub.is_dir():
                shutil.copytree(src_stub, dst_sp / stub_name, dirs_exist_ok=True)
                break
    # 自动拷贝内置 32 位 debugpy（新建项目开箱支持 VSCode F5 断点调试）
    tpl_dbg = (tpl_root / "project_base" / "debug_pkgs") if tpl_root is not None else (cfg.tools_path / "templates" / "project_base" / "debug_pkgs")
    if tpl_dbg.is_dir():
        for pkg_item in tpl_dbg.iterdir():
            if pkg_item.is_dir() and pkg_item.name.startswith("debugpy"):
                shutil.copytree(pkg_item, dst_sp / pkg_item.name, dirs_exist_ok=True)
    on_log("OK", f"虚拟环境已就绪（含 jass 存根与 debugpy）: {venv_dir}")
    return True


# 正式发布时从 resources.dll 中排除的开发期包与类型存根（避免膨胀或遮蔽魔兽内置 jass）
RELEASE_EXCLUDE_PACKAGES: Tuple[str, ...] = (
    "pip",
    "setuptools",
    "wheel",
    "pkg_resources",
    "debugpy",
    "jass",
    "jass_type",
)

# 业务/框架脚本区打包时的通用排除规则（严格隔离开发期文件与缓存）
_SCRIPT_EXCLUDED_DIRS = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".git",
    ".vscode",
    "dist",
    "docs",
    "jass",
    "tables",
    "assets",
    "native",
    "design",
    "scripts",
    "stubs",
    "debug_pkgs",
    "outputs",
    "release_app",
    "archive",
}
# 仅在旧版根目录兼容模式下排除的顶层工具目录（标准 src/ 模式下 src/tools/ 属于引擎框架核心包，必须打包）
_LEGACY_ROOT_EXCLUDED_DIRS = {"tools"}
_SCRIPT_EXCLUDED_FILES = {
    "debug.py",
    "test.py",
    "test_debug.py",
    "verify_packages.py",
    "studio_bridge.py",
    "obfuscate_plugin.py",
    ".tables_manifest.json",
}
_SCRIPT_EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".bak", ".pdb", ".lib", ".exp", ".obj", ".c", ".cpp", ".h", ".pyx"}
_LEGACY_ROOT_ALLOWED_SUFFIXES = {".py", ".lua", ".json", ".toml", ".yaml", ".yml"}


def _toml_str(value: str) -> str:
    """将路径/字符串安全转义为 TOML 基本字符串。"""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _has_runtime_third_party_packages(venv_dir: Path) -> bool:
    """判断虚拟环境 site-packages 中是否存在除开发包/存根外的运行时第三方库。"""
    sp_dir = venv_dir / "Lib" / "site-packages"
    if not sp_dir.is_dir():
        return False
    excluded_prefixes = tuple(p.lower() for p in RELEASE_EXCLUDE_PACKAGES)
    for item in sp_dir.iterdir():
        name_low = item.name.lower()
        if name_low in {"__pycache__", "_virtualenv.py", "_virtualenv.pth"}:
            continue
        if name_low.endswith((".dist-info", ".egg-info", ".pth", ".egg-link")):
            continue
        stem_low = item.stem.lower() if item.is_file() else name_low
        if stem_low in excluded_prefixes or any(
            name_low.startswith(f"{pref}-") or name_low.startswith(f"{pref}.")
            for pref in excluded_prefixes
        ):
            continue
        return True
    return False


def _strip_python_source_for_release(src_text: str) -> str:
    """发布期安全脱敏：通过 AST 仅剥离所有注释与模块/类/函数 docstring，不改任何运行时语义。"""
    import ast

    try:
        tree = ast.parse(src_text)
    except SyntaxError:
        return src_text

    class _DocstringStripper(ast.NodeTransformer):
        def _strip_body(self, body: list) -> list:
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                body = body[1:]
            if not body:
                return [ast.Pass()]
            return body

        def visit_Module(self, node: ast.Module) -> ast.Module:
            self.generic_visit(node)
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                node.body = node.body[1:]
            return node

        def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
            self.generic_visit(node)
            node.body = self._strip_body(node.body)
            return node

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
            self.generic_visit(node)
            node.body = self._strip_body(node.body)
            return node

        def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
            self.generic_visit(node)
            node.body = self._strip_body(node.body)
            return node

    try:
        cleaned = _DocstringStripper().visit(tree)
        ast.fix_missing_locations(cleaned)
        return ast.unparse(cleaned) + "\n"
    except Exception:
        return src_text


def _stage_release_scripts(
    project_path: Path,
    src_root: Path,
    staging_dir: Path,
    on_log: LogCallback = _default_log,
    obf_plugin: Any = None,
    script_runtime: str = "python314",
) -> int:
    """按代码区域筛选框架层 + 业务层 + 配表数据到干净的临时 staging 目录（排除开发期文件；lua551 严格排除 .py 明文）。"""
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    is_legacy_root = src_root.resolve() == project_path.resolve()
    is_lua_rt = (script_runtime or "python314").strip().lower() == "lua551"
    plugin_resolved = obf_plugin.plugin_path.resolve() if obf_plugin is not None else None
    count = 0
    stripped_py = 0
    for fp in sorted(src_root.rglob("*")):
        if not fp.is_file():
            continue
        if plugin_resolved is not None and fp.resolve() == plugin_resolved:
            continue
        rel = fp.relative_to(src_root)
        parts_low = [p.lower() for p in rel.parts]
        if any(
            part in _SCRIPT_EXCLUDED_DIRS or part.startswith(".venv")
            for part in parts_low[:-1]
        ):
            continue
        # 排除设计期蓝图与 AI 地形设计稿目录，保留已编译的运行时 trigger/blueprints/*.py
        if len(parts_low) > 1 and parts_low[0] in ("blueprints", "terrain_designs"):
            continue
        if is_legacy_root and len(parts_low) > 1 and parts_low[0] in _LEGACY_ROOT_EXCLUDED_DIRS:
            continue
        if fp.suffix.lower() in _SCRIPT_EXCLUDED_SUFFIXES:
            continue
        if is_lua_rt and fp.suffix.lower() == ".py":
            continue
        if fp.name.lower() in _SCRIPT_EXCLUDED_FILES:
            continue
        if is_legacy_root and len(rel.parts) == 1:
            if fp.suffix.lower() not in _LEGACY_ROOT_ALLOWED_SUFFIXES:
                continue
        dst = staging_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        rel_posix = str(rel).replace("\\", "/")
        suf = fp.suffix.lower()
        if suf == ".py":
            raw_py = fp.read_text(encoding="utf-8", errors="replace")
            out_py = _strip_python_source_for_release(raw_py)
            if obf_plugin is not None:
                out_py = obf_plugin.transform_python(rel_posix, out_py)
            dst.write_text(out_py, encoding="utf-8")
            stripped_py += 1
        elif suf == ".json":
            try:
                obj = json.loads(fp.read_text(encoding="utf-8"))
                out_json = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            except Exception:
                out_json = fp.read_text(encoding="utf-8", errors="replace")
            if obf_plugin is not None:
                out_json = obf_plugin.transform_json(rel_posix, out_json)
            dst.write_text(out_json, encoding="utf-8")
        else:
            shutil.copy2(fp, dst)
        count += 1

    # 自动补齐 ui_layouts/__init__.py，确保 Python 发布版 scripts.mpak 内支持 importlib.resources.files("ui_layouts")
    staged_ui_layouts = staging_dir / "ui_layouts"
    if not is_lua_rt and staged_ui_layouts.is_dir() and not (staged_ui_layouts / "__init__.py").is_file():
        (staged_ui_layouts / "__init__.py").write_text(
            "# Auto-generated package marker for importlib.resources in release scripts.mpak\n",
            encoding="utf-8",
        )
        count += 1

    if obf_plugin is not None:
        obf_plugin.on_post_stage(staging_dir)

    layout_label = "传统根目录兼容模式" if is_legacy_root else "标准 src/ 分层模式"
    plugin_note = (
        f"，私有插件处理 {obf_plugin.py_transformed} py / {obf_plugin.json_transformed} json"
        + (f"（回退 {obf_plugin.py_fallback}）" if obf_plugin.py_fallback else "")
        if obf_plugin is not None
        else ""
    )
    on_log("OK", f"已整理发布代码区（{layout_label}，AST 脱敏 {stripped_py} 个 .py{plugin_note}）: 共 {count} 个文件")
    return count


def _make_ascii_temp_dir(anchor_path: Path, prefix: str = "war3py_pak_") -> Path:
    """创建保证纯 ASCII 的临时目录，规避 Windows 下 PakCrate/LIEF 写盘不支持中文路径的问题。"""
    candidates = [
        Path(tempfile.gettempdir()),
        Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Temp",
        Path(anchor_path.resolve().anchor) / "_war3py_pak_tmp",
        Path("C:/_war3py_pak_tmp"),
    ]
    for base in candidates:
        try:
            if not str(base).isascii():
                continue
            base.mkdir(parents=True, exist_ok=True)
            return Path(tempfile.mkdtemp(prefix=prefix, dir=str(base)))
        except OSError:
            continue
    return Path(tempfile.mkdtemp(prefix=prefix))


def pack_release_mpak(
    cfg: StudioConfig,
    out_dir: Path,
    src_root: Path,
    on_log: LogCallback = _default_log,
    obf_plugin: Any = None,
    script_runtime: str = "python314",
) -> Tuple[bool, Optional[Path], Optional[Path]]:
    """零 LGPL 自研 MPAK v1 发布打包：支持 python314 (.pyc) 与 lua551 (.lua) 双运行时。"""
    from .core.mpak_builder import build_mpak

    out_dir.mkdir(parents=True, exist_ok=True)
    staging_dir = out_dir / "_tmp_scripts_stage"
    scripts_mpak = out_dir / "scripts.mpak"
    resources_mpak = out_dir / "resources.mpak"
    is_lua_rt = (script_runtime or "python314").strip().lower() == "lua551"

    try:
        file_count = _stage_release_scripts(
            cfg.project_path,
            src_root,
            staging_dir,
            on_log=on_log,
            obf_plugin=obf_plugin,
            script_runtime=script_runtime,
        )
        if file_count == 0:
            on_log("ERROR", f"未在代码区找到可打包的业务脚本: {src_root}")
            return False, None, None

        on_log(
            "INFO",
            f"开始零 LGPL MPAK v1 内存包打包（运行时={script_runtime} -> scripts.mpak）...",
        )
        target_py = _resolve_mpak_target_python(cfg) if not is_lua_rt else None
        mpak_comp = _read_project_mpak_compression(cfg.project_path)
        build_mpak(
            staging_dir,
            output=scripts_mpak,
            optimize=1,
            compress=True,
            include_source=is_lua_rt,
            compile_py=(not is_lua_rt),
            exclude_files=("debug.py", "test.py", "studio_bridge.py"),
            target_python=target_py,
            compression=mpak_comp,
        )
        if not scripts_mpak.is_file():
            on_log("ERROR", "MPAK v1 打包失败：未生成 scripts.mpak")
            return False, None, None

        final_resources: Optional[Path] = None
        if not is_lua_rt and cfg.venv_path.is_dir() and _has_runtime_third_party_packages(cfg.venv_path):
            site_dir = cfg.venv_path / "Lib" / "site-packages"
            if site_dir.is_dir():
                res_stage = out_dir / "_tmp_resources_stage"
                shutil.rmtree(res_stage, ignore_errors=True)
                res_stage.mkdir(parents=True, exist_ok=True)
                excl_lower = {p.lower() for p in RELEASE_EXCLUDE_PACKAGES}
                copied = 0
                try:
                    for item in sorted(site_dir.iterdir()):
                        nm = item.name.lower()
                        if nm.endswith((".dist-info", ".egg-info", ".pth")) or nm in excl_lower or nm == "__pycache__":
                            continue
                        if item.is_dir():
                            shutil.copytree(item, res_stage / item.name, dirs_exist_ok=True)
                            copied += 1
                        elif item.is_file() and item.suffix.lower() in {".py", ".pyd"}:
                            shutil.copy2(item, res_stage / item.name)
                            copied += 1
                    if copied > 0:
                        build_mpak(
                            res_stage,
                            output=resources_mpak,
                            optimize=1,
                            compress=True,
                            include_source=False,
                            target_python=target_py,
                            compression=mpak_comp,
                        )
                        final_resources = resources_mpak
                finally:
                    shutil.rmtree(res_stage, ignore_errors=True)
        if final_resources is None and resources_mpak.is_file():
            resources_mpak.unlink(missing_ok=True)

        if final_resources is not None:
            on_log(
                "OK",
                f"已生成 MPAK 内存包: scripts.mpak ({scripts_mpak.stat().st_size // 1024} KB) + "
                f"resources.mpak ({final_resources.stat().st_size // 1024} KB)",
            )
        else:
            on_log("OK", f"已生成 scripts.mpak ({scripts_mpak.stat().st_size // 1024} KB)；当前项目无运行时第三方依赖，已省略 resources.mpak")
        return True, scripts_mpak, final_resources
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)


def pack_release_dlls(
    cfg: StudioConfig,
    out_dir: Path,
    src_root: Path,
    on_log: LogCallback = _default_log,
    obf_plugin: Any = None,
    script_runtime: str = "python314",
) -> Tuple[bool, Optional[Path], Optional[Path]]:
    """兼容入口：转发至零 LGPL 自研 pack_release_mpak（不再依赖 pakcrate-runner.exe）。"""
    return pack_release_mpak(
        cfg,
        out_dir=out_dir,
        src_root=src_root,
        on_log=on_log,
        obf_plugin=obf_plugin,
        script_runtime=script_runtime,
    )


def pack_venv_dll(
    cfg: StudioConfig,
    output_dll: Optional[Path] = None,
    on_log: LogCallback = _default_log,
) -> int:
    """将项目虚拟环境第三方库打包为 MPAK v1（已移除 LGPL PakCrate 依赖）。"""
    from .core.mpak_builder import build_mpak

    if not cfg.venv_path.is_dir():
        if not ensure_project_venv(cfg.project_path, cfg, on_log=on_log):
            return 1
    target = output_dll or (cfg.resources_dll_path.with_suffix(".mpak"))
    site_dir = cfg.venv_path / "Lib" / "site-packages"
    if not site_dir.is_dir():
        on_log("ERROR", f"找不到 site-packages: {site_dir}")
        return 1
    try:
        target_py = _resolve_mpak_target_python(cfg)
    except RuntimeError as exc:
        on_log("ERROR", str(exc))
        return 1
    mpak_comp = _read_project_mpak_compression(cfg.project_path)
    res_stage = target.parent / "_tmp_venv_mpak_stage"
    shutil.rmtree(res_stage, ignore_errors=True)
    res_stage.mkdir(parents=True, exist_ok=True)
    excl_lower = {p.lower() for p in RELEASE_EXCLUDE_PACKAGES}
    try:
        for item in sorted(site_dir.iterdir()):
            nm = item.name.lower()
            if nm.endswith((".dist-info", ".egg-info", ".pth")) or nm in excl_lower or nm == "__pycache__":
                continue
            if item.is_dir():
                shutil.copytree(item, res_stage / item.name, dirs_exist_ok=True)
            elif item.is_file() and item.suffix.lower() in {".py", ".pyd"}:
                shutil.copy2(item, res_stage / item.name)
        build_mpak(
            res_stage,
            output=target,
            optimize=1,
            compress=True,
            compression=mpak_comp,
            include_source=False,
            target_python=target_py,
        )
    finally:
        shutil.rmtree(res_stage, ignore_errors=True)
    on_log("OK", f"已生成 MPAK 依赖包: {target}")
    return 0


_PYTHON_MINOR_CACHE: Dict[str, str] = {}


def _probe_python_minor(py_exe: Path) -> str:
    key = str(py_exe.resolve()).lower()
    if key in _PYTHON_MINOR_CACHE:
        return _PYTHON_MINOR_CACHE[key]
    try:
        res = subprocess.run(
            [str(py_exe), "-I", "-c", "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        ver = res.stdout.strip() if res.returncode == 0 else ""
    except Exception:
        ver = ""
    _PYTHON_MINOR_CACHE[key] = ver
    return ver


def _read_project_mpak_compression(project_path: Path) -> str:
    """读取 project.toml 中根表或 [map] 下的 mpak_compression（支持 raw/none/zlib/zstd）。"""
    proj_toml = project_path / "project.toml"
    if not proj_toml.is_file():
        return "zlib"
    try:
        data = __import__("tomllib").loads(proj_toml.read_text(encoding="utf-8"))
        raw_comp = data.get("mpak_compression")
        if raw_comp is None and isinstance(data.get("map"), dict):
            raw_comp = data["map"].get("mpak_compression")
        val = str(raw_comp or "zlib").strip().lower()
        if val in {"raw", "none", "zlib", "zstd"}:
            return "none" if val == "raw" else val
    except Exception:
        pass
    return "zlib"


def _read_project_target_platform(project_path: Path) -> str:
    """读取 project.toml 中的发布目标平台（standalone_127a 或 kk_platform）。"""
    proj_toml = project_path / "project.toml"
    if not proj_toml.is_file():
        return "standalone_127a"
    try:
        data = __import__("tomllib").loads(proj_toml.read_text(encoding="utf-8"))
        raw_tp = data.get("target_platform")
        if raw_tp is None and isinstance(data.get("map"), dict):
            raw_tp = data["map"].get("target_platform")
        val = str(raw_tp or "standalone_127a").strip().lower()
        if val in {"standalone_127a", "kk_platform"}:
            return val
    except Exception:
        pass
    return "standalone_127a"


def _resolve_mpak_target_python(cfg: StudioConfig) -> Optional[Path]:
    """严格定位 32 位 Python 3.14 解释器用于编译 MPAK .pyc，杜绝 Python 3.13 字节码混入致 3.14 运行时崩溃。"""
    candidates = [
        Path(cfg.python32_dir) / "python.exe" if cfg.python32_dir else Path(),
        cfg.tools_path / "python314-32" / "python.exe",
        Path(__file__).resolve().parents[1] / "tools" / "python314-32" / "python.exe",
    ]
    for cand in candidates:
        if cand and cand.is_file() and _probe_python_minor(cand) == "3.14":
            return cand
    if sys.version_info[:2] == (3, 14):
        return None
    raise RuntimeError(
        "编译 Python 3.14 MPAK 字节码需要内置 32 位 Python 3.14 (tools/python314-32/python.exe)，"
        f"当前宿主为 Python {sys.version_info[0]}.{sys.version_info[1]}，已中止以防跨版本 .pyc 崩溃。"
    )


def _resolve_script_python(cfg: StudioConfig) -> str:
    """选择用于运行项目构建脚本的 Python 解释器（优先内置 32位 Python，其次系统 python）。"""
    for cand in (
        Path(cfg.python32_dir) / "python.exe" if cfg.python32_dir else Path(),
        cfg.tools_path / "python314-32" / "python.exe",
    ):
        if cand and cand.is_file():
            return str(cand)
    return shutil.which("python") or "python"


def run_parse_tables(cfg: StudioConfig, on_log: LogCallback = _default_log) -> int:
    """执行项目表格解析脚本（tables/*.xlsx, *.csv -> src/data/*.json + __init__.py）。"""
    script = cfg.project_path / "scripts" / "parse_tables.py"
    if not script.is_file():
        tpl_root = _resolve_templates_dir(cfg)
        bundled = (tpl_root / "project_base" / "scripts" / "parse_tables.py") if tpl_root else (cfg.tools_path / "templates" / "project_base" / "scripts" / "parse_tables.py")
        if bundled.is_file():
            script.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(bundled, script)
            exporter = bundled.with_name("export_static_terrain.py")
            if exporter.is_file() and not script.with_name(exporter.name).exists():
                shutil.copy2(exporter, script.with_name(exporter.name))
            on_log("INFO", f"已为当前项目补齐默认表格解析脚本: {script}")
        else:
            on_log("ERROR", f"找不到表格解析脚本: {script}")
            return 1

    py_exe = _resolve_script_python(cfg)
    on_log("INFO", "开始解析项目表格 (tables/ -> src/data/)...")
    rc = run_process_stream([py_exe, str(script)], cwd=cfg.project_path, on_log=on_log)
    if rc == 0:
        _save_tables_manifest(cfg)
    return rc


def run_sync_assets(cfg: StudioConfig, on_log: LogCallback = _default_log) -> int:
    """执行项目美术资源同步脚本（assets/ -> dist/maps/<map>/resource/ + imp.ini）。"""
    script = cfg.project_path / "scripts" / "sync_assets.py"
    if not script.is_file():
        tpl_root = _resolve_templates_dir(cfg)
        bundled = (tpl_root / "project_base" / "scripts" / "sync_assets.py") if tpl_root else (cfg.tools_path / "templates" / "project_base" / "scripts" / "sync_assets.py")
        if bundled.is_file():
            script.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(bundled, script)
            on_log("INFO", f"已为当前项目补齐默认美术资源同步脚本: {script}")
        else:
            on_log("ERROR", f"找不到美术资源同步脚本: {script}")
            return 1

    py_exe = _resolve_script_python(cfg)
    on_log("INFO", f"开始同步美术资源 (assets/ -> dist/maps/{cfg.map_name}/resource/)...")
    rc = run_process_stream([py_exe, str(script), cfg.map_name], cwd=cfg.project_path, on_log=on_log)
    if rc == 0:
        _stage_d4_assets(cfg)
        _ensure_d4_imports(cfg.map_lni_dir)
    return rc


def sync_map_meta(cfg: StudioConfig, meta: ProjectMeta, on_log: LogCallback = _default_log) -> bool:
    """保存 project.toml 并将地图真实名称、版本号等信息同步写入 Lni w3i.ini 与 src/data/version.py。"""
    toml_path = save_project_meta(cfg.project_path, meta)
    on_log("OK", f"已保存地图项目信息: {toml_path}")
    data_dir = cfg.project_path / "src" / "data"
    if data_dir.is_dir():
        ver_tag = (meta.version or "1.0.000").strip().lstrip("vV")
        (data_dir / "version.py").write_text(
            f'# Auto-generated by PY作图小助手\nMAP_VERSION = "{ver_tag}"\n',
            encoding="utf-8",
        )
    msg = apply_meta_to_lni(meta, cfg.map_lni_dir)
    on_log("OK" if "[已更新]" in msg else "WARN", msg)
    return True


def _pack_src_bundle_zip(src_root: Path, out_zip: Path, on_log: LogCallback = _default_log) -> int:
    """将项目代码区 src/（含配表 data/*.json，排除 debug.py/test.py/__pycache__）打包为地图内置 scripts_bundle.zip。"""
    excluded_files = {"debug.py", "test.py"}
    excluded_dirs = {"__pycache__", ".pytest_cache", ".mypy_cache"}
    count = 0
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fp in sorted(src_root.rglob("*")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(src_root)
            if any(part in excluded_dirs for part in rel.parts):
                continue
            if fp.suffix.lower() in {".pyc", ".pyo"}:
                continue
            if len(rel.parts) == 1 and fp.name.lower() in excluded_files:
                continue
            if fp.name in {".tables_manifest.json", "studio_bridge.py"}:
                continue
            zf.write(fp, arcname=str(rel).replace("\\", "/"))
            count += 1
    on_log("OK", f"已打包项目业务脚本至地图内置包: {out_zip.name}（共 {count} 个文件）")
    return count


def _lua_escape_str(value: str) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
    )


def _build_release_war3map_lua(map_name: str, ver_tag: str, build_fingerprint: str = "") -> str:
    """生成 Lua 5.5.1 正式发布版入口 war3map.lua（零黑盒、零本机路径依赖）。"""
    safe_map = _lua_escape_str(map_name)
    safe_ver = _lua_escape_str(ver_tag)
    safe_fp = _lua_escape_str(build_fingerprint or "")
    return (
        "-- MMR Engine Lua 5.5.1 Release Entry (Auto-generated by War3Py Studio)\n"
        f'local MAP_NAME = "{safe_map}"\n'
        f'local MAP_VERSION = "{safe_ver}"\n'
        f'local BUILD_FP = "{safe_fp}"\n'
        "local M = { map_name = MAP_NAME, version = MAP_VERSION, build_fp = BUILD_FP }\n"
        "function M.main()\n"
        "    local ok, entry = pcall(require, 'main')\n"
        "    if ok and type(entry) == 'table' and type(entry.main) == 'function' then\n"
        "        return entry.main()\n"
        "    end\n"
        "end\n"
        "return M\n"
    )


def _build_release_war3map_py(
    map_name: str,
    ver_tag: str,
    has_resources_dll: bool = False,
    native_dlls: Optional[List[str]] = None,
    has_src_assets: bool = False,
    build_fingerprint: str = "",
) -> str:
    """生成正式发布版 war3map.py：内容寻址不可变目录防双开锁，纯内存挂载零 LGPL MPAK v1 并原子释放原生扩展与 UI 资源包。"""
    ascii_name = "".join(ch if (ch.isascii() and (ch.isalnum() or ch in "._-")) else "_" for ch in str(map_name)).strip("_")
    fp_clean = "".join(ch for ch in str(build_fingerprint or "") if ch.isalnum())[:8]
    name_hash = hashlib.md5(f"{map_name}_{ver_tag}_{fp_clean}".encode("utf-8")).hexdigest()[:8]
    fp_suffix = f"_{fp_clean}" if fp_clean else ""
    safe_tag = f"{ascii_name or 'map'}_{name_hash}_{ver_tag}{fp_suffix}".replace("\\", "_").replace("/", "_").replace('"', "")
    has_res_literal = "True" if has_resources_dll else "False"
    has_assets_literal = "True" if has_src_assets else "False"
    native_list_literal = repr(list(native_dlls or []))
    return f'''"""魔兽3正式发布版 Python 入口（由 PY作图小助手 自动生成，全量 DLL 内存加载，无本机路径依赖）。"""

import os
import sys
import tempfile
import traceback
import types

os.environ["PYDEVD_USE_CYTHON"] = "NO"
os.environ["WAR3PY_RELEASE"] = "1"

from jass import common as cj
from jass import japi
from jass import utils

# 正式发布版立即隐藏 Win32 控制台窗口（仅隐藏不 FreeConsole，保留 sys.stdout 防止任何打印异常）
japi.MHDebug_EnableConsole(False)
try:
    import ctypes as _ct

    _con_hwnd = _ct.windll.kernel32.GetConsoleWindow()
    if _con_hwnd:
        _ct.windll.user32.ShowWindow(_con_hwnd, 0)  # SW_HIDE
except Exception:
    pass
japi.MHGame_DisablePause(True)

if "_suggestions" not in sys.modules:
    _m = types.ModuleType("_suggestions")
    _m._generate_suggestions = lambda *args, **kwargs: []
    sys.modules["_suggestions"] = _m

_HAS_RESOURCES_DLL = {has_res_literal}
_HAS_SRC_ASSETS = {has_assets_literal}
_NATIVE_DLLS = {native_list_literal}


def _pick_ascii_runtime_root(tag: str) -> str:
    """选择纯 ASCII 运行目录，规避 War3/Storm/LIEF 底层 ANSI 接口不支持中文路径的问题。"""
    for base in (tempfile.gettempdir(), os.environ.get("PUBLIC", "C:/Users/Public"), "C:/"):
        if base and base.isascii():
            root = os.path.join(base, "War3PyRuntime", tag)
            try:
                os.makedirs(root, exist_ok=True)
                return root
            except OSError:
                continue
    root = os.path.join(tempfile.gettempdir(), "War3PyRuntime", tag)
    os.makedirs(root, exist_ok=True)
    return root


def _extract_atomic_once(mpq_name: str, dst: str) -> bool:
    """内容寻址不可变目录原子释放：同哈希已存在则只读复用，绝不原地覆写已映射 PE（根治双开 PermissionError）。"""
    if os.path.isfile(dst) and os.path.getsize(dst) > 0:
        return True
    tmp = f"{{dst}}.tmp.{{os.getpid()}}"
    try:
        if not utils.extract_file(mpq_name, tmp):
            return False
        try:
            os.replace(tmp, dst)
        except OSError:
            if os.path.isfile(dst) and os.path.getsize(dst) > 0:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                return True
            raise
        return True
    finally:
        if os.path.isfile(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _mount_internal_packages() -> None:
    """从当前地图 MPQ 内部以零 LGPL MPAK v1 纯内存挂载脚本与资源包。"""
    import importlib.abc as _iabc
    import importlib.machinery as _imach
    import importlib.util as _iutil
    import io as _io
    import json as _json
    import marshal as _marshal
    import shutil as _shutil
    import struct as _struct
    import zlib as _zlib
    from importlib.resources.abc import ResourceReader as _RR, Traversable as _Trav

    runtime_root = _pick_ascii_runtime_root("{safe_tag}")
    pyd_cache = os.path.join(runtime_root, "pyd_cache")
    os.makedirs(pyd_cache, exist_ok=True)

    def _safe_mpak_path(path: str) -> str:
        raw_p = path.encode("utf-8")
        if not path or len(raw_p) > 512 or "\\" in path or ":" in path or path.startswith("/") or path.endswith("/"):
            raise ValueError(f"unsafe MPAK path: {{path!r}}")
        if any(b < 0x20 or b == 0x7F for b in raw_p):
            raise ValueError(f"control char in MPAK path: {{path!r}}")
        for seg in path.split("/"):
            if not seg or seg in (".", ".."):
                raise ValueError(f"unsafe MPAK segment: {{path!r}}")
        return path

    def _parse_mpak_bytes(buf: bytes) -> dict:
        hdr = _struct.Struct("<4sIIIII")
        toc_s = _struct.Struct("<HBBIIII")
        if len(buf) < hdr.size:
            raise ValueError("truncated MPAK")
        magic, ver, flags, cnt, toc_off, toc_sz = hdr.unpack_from(buf)
        if magic != b"MPAK" or ver != 1 or flags != 0 or cnt > 65536 or toc_off < hdr.size or toc_off > len(buf) or toc_sz > len(buf) - toc_off or toc_off + toc_sz != len(buf):
            raise ValueError("invalid MPAK")
        pos, end, out, total_raw, spans, entries = toc_off, toc_off + toc_sz, {{}}, 0, [], []
        for _ in range(cnt):
            if end - pos < toc_s.size:
                raise ValueError("truncated TOC")
            plen, method, kind, off, csz, rsz, crc = toc_s.unpack_from(buf, pos)
            pos += toc_s.size
            if plen == 0 or plen > 512 or end - pos < plen:
                raise ValueError("invalid path len")
            name = _safe_mpak_path(buf[pos : pos + plen].decode("utf-8"))
            pos += plen
            if name in out or method not in (0, 1, 2) or kind > 3 or off < hdr.size or off > toc_off or csz > toc_off - off:
                raise ValueError(f"invalid MPAK entry: {{name}}")
            if method == 0 and csz != rsz:
                raise ValueError(f"RAW size mismatch: {{name}}")
            if rsz > 64 * 1024 * 1024:
                raise ValueError(f"entry exceeds 64 MiB: {{name}}")
            total_raw += rsz
            if total_raw > 256 * 1024 * 1024:
                raise ValueError("MPAK total raw size exceeds 256 MiB")
            if csz:
                spans.append((off, off + csz))
            out[name] = b""
            entries.append((name, method, off, csz, rsz, crc))
        if pos != end:
            raise ValueError("TOC size mismatch")
        spans.sort()
        if any(r[0] < l[1] for l, r in zip(spans, spans[1:])):
            raise ValueError("overlapping MPAK payload spans")
        for name, method, off, csz, rsz, crc in entries:
            chunk = buf[off : off + csz]
            if method == 1:
                dec = _zlib.decompressobj()
                raw = dec.decompress(chunk, rsz + 1)
                if not dec.eof or dec.unconsumed_tail or dec.unused_data or len(raw) != rsz:
                    raise ValueError(f"zlib size mismatch: {{name}}")
            elif method == 2:
                import compression.zstd as _zstd
                zd = _zstd.ZstdDecompressor(options={{_zstd.DecompressionParameter.window_log_max: 24}})
                raw = zd.decompress(chunk, max_length=rsz + 1)
                if not zd.eof or zd.unused_data or len(raw) != rsz:
                    raise ValueError(f"zstd size mismatch: {{name}}")
            else:
                raw = chunk
            if len(raw) != rsz or (_zlib.crc32(raw) & 0xFFFFFFFF) != crc:
                raise ValueError(f"MPAK CRC mismatch: {{name}}")
            out[name] = raw
        return out

    class _TravNode(_Trav):
        def __init__(self, entries: dict, path: str = ""):
            self._e, self._p = entries, path.strip("/")
        @property
        def name(self): return self._p.rsplit("/", 1)[-1] if self._p else ""
        def _full(self, n=""): return "/".join(x for x in (self._p, str(n).strip("/")) if x)
        def iterdir(self):
            pref, seen = (self._p + "/" if self._p else ""), set()
            for k in sorted(self._e):
                if k.startswith(pref):
                    h = k[len(pref):].split("/", 1)[0]
                    if h and h not in seen:
                        seen.add(h); yield _TravNode(self._e, f"{{pref}}{{h}}" if pref else h)
        def is_dir(self): return True if not self._p else any(k.startswith(self._p + "/") for k in self._e)
        def is_file(self): return self._p in self._e
        def open(self, mode="r", *a, **kw):
            raw = self._e[self._p]
            return _io.BytesIO(raw) if "b" in mode else _io.StringIO(raw.decode(kw.get("encoding") or "utf-8"))
        def read_bytes(self): return self._e[self._p]
        def read_text(self, encoding="utf-8", errors="strict"): return self._e[self._p].decode(encoding, errors)
        def joinpath(self, *desc):
            cur = self
            for d in desc: cur = _TravNode(self._e, cur._full(str(d)))
            return cur
        def __truediv__(self, c): return self.joinpath(c)

    class _ResReader(_RR):
        def __init__(self, entries: dict, pkg: str): self._r = _TravNode(entries, pkg.replace(".", "/"))
        def files(self): return self._r
        def open_resource(self, res): return self._r.joinpath(res).open("rb")
        def resource_path(self, res): raise FileNotFoundError(res)
        def is_resource(self, name): return self._r.joinpath(name).is_file()
        def contents(self): return (x.name for x in self._r.iterdir())

    class _MpakLoader(_iabc.InspectLoader):
        def __init__(self, entries: dict, fullname: str, path: str, is_pkg: bool):
            self._e, self._fn, self._p, self._pkg = entries, fullname, path, is_pkg
        def create_module(self, spec): return None
        def exec_module(self, mod):
            mod.__file__ = f"<mpak>/{{self._p}}" if self._p else f"<mpak>/{{self._fn.replace('.', '/')}}"
            if self._pkg:
                mod.__path__ = [f"<mpak>/{{self._fn.replace('.', '/')}}"]
            if self._p:
                exec(self.get_code(self._fn), mod.__dict__)
        def get_code(self, fn):
            raw = self._e[self._p]
            if self._p.endswith(".pyc"):
                if len(raw) < 16 or raw[:4] != _iutil.MAGIC_NUMBER:
                    raise ImportError(f"MPAK pyc magic mismatch: {{self._p}}")
                return _marshal.loads(raw[16:])
            return compile(raw.decode("utf-8"), f"<mpak>/{{self._p}}", "exec")
        def get_source(self, fn): return None
        def is_package(self, fn): return self._pkg
        def get_resource_reader(self, fn): return _ResReader(self._e, fn) if self._pkg else None

    class _MpakFinder(_iabc.MetaPathFinder):
        _war3py_mpak_finder = True

        def __init__(self, entries: dict):
            self._e = entries
            self._pyds = {{}}
            for k, v in entries.items():
                if k.startswith("pyd_") and k.endswith(".pyd.meta.json"):
                    try:
                        m = _json.loads(v.decode("utf-8"))
                        expected_tgt = k[:-10]
                        if m.get("module") and m.get("target") == expected_tgt and expected_tgt in entries:
                            self._pyds[m["module"]] = expected_tgt
                    except Exception:
                        pass
        def find_spec(self, fullname, path=None, target=None):
            rel = fullname.replace(".", "/")
            for cand, pkg in ((rel + "/__init__.pyc", True), (rel + "/__init__.py", True), (rel + ".pyc", False), (rel + ".py", False)):
                if cand in self._e:
                    return _iutil.spec_from_loader(fullname, _MpakLoader(self._e, fullname, cand, pkg), is_package=pkg)
            if fullname in self._pyds:
                tgt = _safe_mpak_path(self._pyds[fullname])
                raw_pyd = self._e[tgt]
                dst = os.path.join(pyd_cache, tgt.replace("/", os.sep))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if not (os.path.isfile(dst) and os.path.getsize(dst) == len(raw_pyd)):
                    tmp = f"{{dst}}.tmp.{{os.getpid()}}"
                    try:
                        with open(tmp, "wb") as wf: wf.write(raw_pyd)
                        try:
                            os.replace(tmp, dst)
                        except OSError:
                            if not (os.path.isfile(dst) and os.path.getsize(dst) == len(raw_pyd)):
                                raise
                    finally:
                        if os.path.isfile(tmp):
                            try: os.remove(tmp)
                            except OSError: pass
                return _iutil.spec_from_file_location(fullname, dst, loader=_imach.ExtensionFileLoader(fullname, dst))
            if any(k.startswith(rel + "/") for k in self._e) or any(m.startswith(fullname + ".") for m in self._pyds):
                return _iutil.spec_from_loader(fullname, _MpakLoader(self._e, fullname, "", True), is_package=True)
            return None

    # 清理跨局残留的旧 _MpakFinder，避免 sys.meta_path 无限叠加（ADR-06/11）
    sys.meta_path[:] = [f for f in sys.meta_path if not getattr(f, "_war3py_mpak_finder", False)]

    # 优先检测 C 侧 _mmr_importer 是否已零落盘纯内存挂载 scripts.mpak（ADR-11）
    _c_mpak_mounted = any(
        getattr(f, "__module__", "") == "_mmr_importer"
        or type(f).__name__ == "_MmrMpakFinder"
        or getattr(f, "_mmr_mpak_mounted", False)
        for f in sys.meta_path
    )

    def _read_mpq_mem(mpq_name: str):
        for reader in (
            getattr(utils, "read_file", None),
            getattr(sys.modules.get("_mmr_native"), "read_mpq_file", None),
        ):
            if callable(reader):
                try:
                    raw = reader(mpq_name)
                    if isinstance(raw, (bytes, bytearray)) and len(raw) >= 24:
                        return bytes(raw)
                except Exception:
                    pass
        return None

    pak_specs = [] if _c_mpak_mounted else [("scripts.mpak", True)]
    if _HAS_RESOURCES_DLL:
        pak_specs.append(("resources.mpak", False))

    insert_pos = 0
    for pak_name, required in pak_specs:
        raw_pak = _read_mpq_mem(pak_name)
        if raw_pak is None:
            pak_dst = os.path.join(runtime_root, pak_name)
            if not _extract_atomic_once(pak_name, pak_dst):
                if required:
                    raise RuntimeError(f"无法从地图 MPQ 内提取 {{pak_name}}")
                continue
            with open(pak_dst, "rb") as rf:
                raw_pak = rf.read()
        entries = _parse_mpak_bytes(raw_pak)
        sys.meta_path.insert(insert_pos, _MpakFinder(entries))
        insert_pos += 1

    # 释放地图内置的 32 位原生扩展 DLL（如 mmr_engine.dll）到不可变纯 ASCII 目录
    if _NATIVE_DLLS:
        native_dir = os.path.join(runtime_root, "native")
        os.makedirs(native_dir, exist_ok=True)
        os.environ["WAR3PY_NATIVE_DIR"] = native_dir
        for ndll in _NATIVE_DLLS:
            ndst = os.path.join(native_dir, ndll)
            _extract_atomic_once(ndll, ndst)

    # 仅在存在非脚本美术素材时释放 src_assets.zip（ui_layouts/*.ui.json 已直读自 scripts.mpak，零冗余解压）
    if _HAS_SRC_ASSETS:
        assets_dir = os.path.join(runtime_root, "assets")
        os.environ["WAR3PY_ASSETS_DIR"] = assets_dir
        marker = os.path.join(assets_dir, ".extracted_ok")
        if not os.path.isfile(marker):
            azip = os.path.join(runtime_root, "src_assets.zip")
            if _extract_atomic_once("src_assets.zip", azip):
                import zipfile as _zf

                stage_dir = f"{{assets_dir}}.tmp.{{os.getpid()}}"
                try:
                    os.makedirs(stage_dir, exist_ok=True)
                    with _zf.ZipFile(azip, "r") as zf:
                        zf.extractall(stage_dir)
                    with open(os.path.join(stage_dir, ".extracted_ok"), "w", encoding="utf-8") as mf:
                        mf.write("1")
                    try:
                        os.replace(stage_dir, assets_dir)
                    except OSError:
                        if not os.path.isfile(marker):
                            os.makedirs(assets_dir, exist_ok=True)
                            with _zf.ZipFile(azip, "r") as zf:
                                zf.extractall(assets_dir)
                            with open(marker, "w", encoding="utf-8") as mf:
                                mf.write("1")
                finally:
                    if os.path.isdir(stage_dir):
                        _shutil.rmtree(stage_dir, ignore_errors=True)
        ui_layouts_extracted = os.path.join(assets_dir, "__ui_layouts__")
        if os.path.isdir(ui_layouts_extracted):
            os.environ["WAR3PY_UI_LAYOUTS_DIR"] = ui_layouts_extracted


try:
    _mount_internal_packages()
    from async_engine import engine

    engine.start()
    _tick_trigger = cj.CreateTrigger()
    cj.TriggerAddAction(_tick_trigger, lambda: engine.tick())
    japi.MHGameTickEvent_Register(_tick_trigger)

    import trigger
except Exception as _exc:
    _err_msg = f"[Release Error] 启动异常: {{_exc}}"
    print(f"{{_err_msg}}\\n{{traceback.format_exc()}}")
    try:
        cj.DisplayTimedTextToPlayer(cj.GetLocalPlayer(), 0.0, 0.0, 30.0, f"|cffff3333{{_err_msg}}|r")
    except Exception:
        pass
    raise _exc
'''


def _auto_ensure_hd_minimap(
    lni_dir: Path,
    assets_dir: Optional[Path] = None,
    on_log: LogCallback = _default_log,
) -> None:
    """自动检测并补全高清地形小地图（已有 war3mapMap.blp 则静默跳过；新生成时自动写入 imp.ini）。"""
    try:
        from .minimap_gen import ensure_hd_minimap, has_existing_minimap_blp

        existed_before = has_existing_minimap_blp(lni_dir, assets_dir) is not None
        out = ensure_hd_minimap(lni_dir, assets_dir=assets_dir, size=512, on_log=on_log)
        if out is not None and not existed_before:
            _ensure_imp_entries(lni_dir / "table" / "imp.ini", ["war3mapMap.blp"])
    except Exception as exc:
        on_log("WARN", f"高清小地图自动补全异常（已忽略）: {exc}")


_RE_TIARA_BOOT = re.compile(
    r'StartCampaignAI\s*\([^,]+,\s*"tiara\.ai"\s*\)',
    re.IGNORECASE,
)
_RE_P0_CALLBACK_BOOT = re.compile(
    r'StartCampaignAI\s*\(\s*Player\s*\(\s*0\s*\)\s*,\s*"callback"\s*\)',
    re.IGNORECASE,
)


def _migrate_jass_boot_call(jass_text: str) -> Tuple[str, int]:
    """将旧 tiara.ai 或错误 Player(0) 自举统一迁移为 1.27a 恒具 AI 控制器的 PLAYER_NEUTRAL_AGGRESSIVE -> callback。"""
    target = 'StartCampaignAI(Player(PLAYER_NEUTRAL_AGGRESSIVE), "callback")'
    out, n1 = _RE_TIARA_BOOT.subn(target, jass_text)
    out, n2 = _RE_P0_CALLBACK_BOOT.subn(target, out)
    return out, n1 + n2


_RE_ANY_HOSTLESS_BOOT = re.compile(
    r'call\s+StartCampaignAI\s*\([^)]*,\s*"(?:callback|tiara\.ai)"\s*\)',
    re.IGNORECASE,
)


def _strip_jass_callback_boot_call(jass_text: str) -> Tuple[str, int]:
    """KK 平台打包红线：彻底剥离无宿主 JASS 字节码引导调用（StartCampaignAI callback/tiara.ai）。"""
    return _RE_ANY_HOSTLESS_BOOT.subn('call ExecuteFunc("DoNothing") // kk_platform: hostless boot omitted', jass_text)


def _sync_jass_runtime_entry(war3map_j: Path, script_runtime: str) -> bool:
    """在 python314 与 lua551 间双向同步 war3map.j 脚本启动入口与控制台设置。"""
    if not war3map_j.is_file():
        return False
    raw = war3map_j.read_text(encoding="utf-8", errors="ignore")
    updated, _ = _migrate_jass_boot_call(raw)
    rt = (script_runtime or "python314").strip().lower()
    if rt == "lua551":
        updated = re.sub(
            r'call\s+MHPython_RunScript\s*\(\s*"[^"]*"\s*\)',
            'call ExecuteFunc("DoNothing") // Lua 5.5.1 runtime entry: war3map.lua',
            updated,
        )
        updated = re.sub(
            r'call\s+MHDebug_EnableConsole\s*\(\s*true\s*\)',
            'call MHDebug_EnableConsole(false)',
            updated,
        )
    else:
        updated = re.sub(
            r'call\s+ExecuteFunc\s*\(\s*"DoNothing"\s*\)\s*//\s*Lua 5\.5\.1 runtime entry:\s*war3map\.lua',
            'call MHPython_RunScript("war3map.py")',
            updated,
        )
    if updated != raw:
        war3map_j.write_text(updated, encoding="utf-8")
        return True
    return False


_RE_IMP_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')


def _parse_imp_ini_entries(txt: str) -> List[str]:
    """解析 Lni table/imp.ini 中 import = { ... } 的全部引号字符串项（兼容单行/多行/注释/尾逗号差异）。"""
    m = re.search(r"import\s*=\s*\{(.*)\}", txt, re.DOTALL)
    body = m.group(1) if m else txt
    cleaned_lines = [re.sub(r"--.*$", "", ln) for ln in body.splitlines()]
    items: List[str] = []
    for raw_match in _RE_IMP_STRING.finditer("\n".join(cleaned_lines)):
        val = raw_match.group(1).replace("\\\\", "\\").replace('\\"', '"')
        items.append(val)
    return items


def _write_imp_ini_entries(imp_ini: Path, items: List[str]) -> None:
    lines = ["import = {"]
    for item in items:
        escaped = item.replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'"{escaped}",')
    lines.append("}")
    imp_ini.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _stage_d4_assets(cfg: StudioConfig) -> None:
    """Direct OBJ/SLK conversions may bypass the project's sync script."""
    source = cfg.project_path / "assets" / "d4_pbr"
    if not any((source / name).is_file() for name in ("d4_biomes.json", "d4_glb_overrides.json")):
        return
    destination = cfg.map_lni_dir / "resource" / "d4_pbr"
    for path in source.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".dds", ".png", ".json", ".glb"}:
            continue
        target = destination / path.relative_to(source)
        if target.is_file():
            a, b = path.stat(), target.stat()
            if a.st_size == b.st_size and a.st_mtime_ns == b.st_mtime_ns:
                continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def _ensure_d4_imports(lni: Path) -> None:
    """Restore resource-only imports after sync scripts regenerate imp.ini."""
    root = lni / "resource"
    entries = sorted(path.relative_to(root).as_posix().replace("/", "\\")
                     for path in (root / "d4_pbr").rglob("*")
                     if path.is_file() and path.suffix.lower() in {".dds", ".png", ".json", ".glb"})
    if not entries:
        return
    imp = lni / "table" / "imp.ini"
    if imp.is_file():
        _ensure_imp_entries(imp, entries)
    else:
        imp.parent.mkdir(parents=True, exist_ok=True)
        _write_imp_ini_entries(imp, entries)


def _ensure_imp_entries(imp_ini: Path, entries: List[str]) -> bool:
    """确保 imp.ini 导入表中包含指定文件项（大小写不敏感去重并规范化 Lua 表尾逗号）。"""
    if not imp_ini.is_file():
        return False
    txt = imp_ini.read_text(encoding="utf-8", errors="ignore")
    existing = _parse_imp_ini_entries(txt)
    existing_low = {e.replace("/", "\\").lower() for e in existing}
    changed = False
    for entry in entries:
        if entry.lower() not in existing_low:
            existing.append(entry)
            existing_low.add(entry.lower())
            changed = True
    if changed:
        _write_imp_ini_entries(imp_ini, existing)
    return changed


def _prune_imp_entries(imp_ini: Path, legacy_names: List[str]) -> bool:
    """从 imp.ini 导入表中移除已淘汰的旧黑盒/LGPL 文件项（含 war3mapImported\\ 前缀与单行表场景）。"""
    if not imp_ini.is_file():
        return False
    txt = imp_ini.read_text(encoding="utf-8", errors="ignore")
    targets = {name.lower() for name in legacy_names}
    existing = _parse_imp_ini_entries(txt)
    kept: List[str] = []
    changed = False
    for item in existing:
        norm = item.replace("/", "\\").lower()
        base = norm.rsplit("\\", 1)[-1]
        if norm in targets or base in targets:
            changed = True
            continue
        kept.append(item)
    if changed:
        _write_imp_ini_entries(imp_ini, kept)
    return changed


def launch_w3x_with_kkwe(
    w3x_path: Path,
    cfg: StudioConfig,
    on_log: LogCallback = _default_log,
) -> bool:
    """将指定 .w3x（如正式发布版地图）复制到魔兽 Maps\\PyTest\\TestMap.w3x 并用本机 KKWE 或回退独立 1.27a 启动验货。"""
    if not w3x_path.is_file():
        on_log("ERROR", f"找不到待测试地图文件: {w3x_path}")
        return False
    if getattr(cfg, "kkwe_dir", "") and not Path(cfg.kkwe_dir).is_dir():
        cfg.kkwe_dir = ""
    kkwe_launcher = cfg.kkwe_launch_exe
    has_kkwe = kkwe_launcher.is_file()
    standalone_war3_exe = None if has_kkwe else _resolve_standalone_war3_exe(cfg)
    if not has_kkwe and standalone_war3_exe is None:
        on_log("ERROR", "未检测到 KKWE 或魔兽 1.27a 主程序（war3.exe），无法启动魔兽验货。")
        return False

    staged_map = stage_map_to_war3_pytest(w3x_path, cfg, on_log=on_log)
    if staged_map is None:
        return False

    war3_str = cfg.war3_dir.strip() if cfg.war3_dir else ""
    if not war3_str or not Path(war3_str).is_dir():
        war3_str = detect_war3_dir()
    if war3_str and Path(war3_str).is_dir():
        _sync_war3_registry_install_path(Path(war3_str), on_log=on_log)

    launch_env = _build_war3_launch_env(cfg)
    if has_kkwe:
        on_log("INFO", f"正在使用 KKWE 启动正式发布版地图进入魔兽验货: {w3x_path.name}")
        cmd = [str(kkwe_launcher), "-launchwar3", "-loadfile", str(staged_map)]
        launch_detached(cmd, cwd=kkwe_launcher.parent, on_log=on_log, env=launch_env)
    else:
        assert standalone_war3_exe is not None
        on_log("INFO", f"未检测到 KKWE，正在使用独立 1.27a 启动正式发布版地图验货: {w3x_path.name}")
        cmd = [str(standalone_war3_exe), "-window", "-loadfile", str(staged_map)]
        launch_detached(cmd, cwd=standalone_war3_exe.parent, on_log=on_log, env=launch_env)
    return True


def _read_template_version(source_text: str, var_name: str = "_LOADER_TEMPLATE_VERSION") -> int:
    """从模板源码中读取单调递增版本号（如 _LOADER_TEMPLATE_VERSION = 3），无标记返回 0。"""
    import re as _re

    m = _re.search(rf"^\s*{_re.escape(var_name)}\s*=\s*(\d+)\b", source_text, flags=_re.MULTILINE)
    return int(m.group(1)) if m else 0


def preflight_check_ui_assets(
    project_root: Path,
    src_root: Path,
    on_log: LogCallback = _default_log,
) -> Dict[str, Any]:
    """发布前 UI 资产预检：
    1. 校验所有 .ui.json 引用的本地贴图/素材是否真实存在，避免发布后缺图；
    2. 扫描 src/assets/ 下未被任何 .py / .ui.json / .json 引用的疑似孤儿贴图并提示。
    """
    from .ui_designer.schema import _ASSET_PROP_KEYS

    proj = Path(project_root)
    src = Path(src_root)
    layouts_dir = src / "ui_layouts"
    src_assets_dir = src / "assets"

    missing: List[Tuple[str, str]] = []
    layout_count = 0
    mpq_prefixes = ("replaceabletextures/", "ui/", "textures/", "units/", "abilities/", "doodads/", "buildings/")

    def _collect_all_refs_in_doc(doc: Dict[str, Any]) -> List[str]:
        refs: List[str] = []
        seen: set[str] = set()

        def _add(val: Any) -> None:
            s = str(val or "").strip().replace("\\", "/").lstrip("./")
            if not s or "{{" in s or s in seen:
                return
            low = s.lower()
            if low.startswith(mpq_prefixes) or low == "war3mapmap.blp":
                return
            seen.add(s)
            refs.append(s)

        for w in doc.get("widgets", []) if isinstance(doc, dict) else []:
            if not isinstance(w, dict):
                continue
            pr = w.get("props") or {}
            for k in _ASSET_PROP_KEYS:
                _add(pr.get(k))
            for lk in ("buttons", "items", "cards"):
                sub = pr.get(lk)
                if isinstance(sub, list):
                    for it in sub:
                        if isinstance(it, dict):
                            for sk in _ASSET_PROP_KEYS:
                                _add(it.get(sk))
        return refs

    def _asset_exists(raw: str) -> bool:
        p_abs = Path(raw)
        if p_abs.is_absolute():
            return p_abs.is_file()
        low = raw.lower()
        stripped = raw[11:] if low.startswith("src/assets/") else (raw[7:] if low.startswith("assets/") else raw)
        for cand in (
            proj / raw,
            src / raw,
            src_assets_dir / stripped,
            proj / "assets" / stripped,
        ):
            if cand.is_file():
                return True
        return False

    if layouts_dir.is_dir():
        for lf in sorted(layouts_dir.glob("*.ui.json")):
            layout_count += 1
            try:
                doc = json.loads(lf.read_text(encoding="utf-8"))
            except Exception:
                continue
            for ref in _collect_all_refs_in_doc(doc):
                if not _asset_exists(ref):
                    missing.append((lf.name, ref))

    # 扫描 src/assets/ 下的疑似孤儿贴图（未被任何 .py / .ui.json / 索引 .json 引用）
    orphans: List[str] = []
    asset_exts = {".png", ".blp", ".jpg", ".jpeg", ".tga", ".ttf", ".ttc", ".otf"}
    if src_assets_dir.is_dir():
        text_chunks: List[str] = []
        for fp in src.rglob("*"):
            if not fp.is_file() or "__pycache__" in fp.parts:
                continue
            if fp.suffix.lower() in {".py", ".json"}:
                try:
                    text_chunks.append(fp.read_text(encoding="utf-8", errors="ignore").replace("\\", "/").lower())
                except Exception:
                    continue
        haystack = "\n".join(text_chunks)
        for af in sorted(src_assets_dir.rglob("*")):
            if not af.is_file() or af.suffix.lower() not in asset_exts:
                continue
            rel_sub = str(af.relative_to(src_assets_dir)).replace("\\", "/").lower()
            fname = af.name.lower()
            if rel_sub not in haystack and fname not in haystack:
                orphans.append(f"src/assets/{rel_sub}")

    if missing:
        preview_m = "; ".join(f"{lf} -> {rp}" for lf, rp in missing[:8])
        more_m = f" 等共 {len(missing)} 处" if len(missing) > 8 else ""
        on_log("WARN", f"[UI 资产预检] 发现 .ui.json 缺失贴图/素材 ({len(missing)} 处): {preview_m}{more_m}")
    elif layout_count > 0:
        on_log("OK", f"[UI 资产预检] 已校验 {layout_count} 套 .ui.json，全部引用贴图均存在。")

    if orphans:
        preview_o = ", ".join(orphans[:10])
        more_o = f" ...（共 {len(orphans)} 个）" if len(orphans) > 10 else ""
        on_log("WARN", f"[UI 资产预检] 发现 src/assets/ 下疑似孤儿贴图 ({len(orphans)} 个，可按需清理瘦身): {preview_o}{more_o}")

    return {"layout_count": layout_count, "missing_assets": missing, "orphan_assets": orphans}


def _sanitize_filename(name: str) -> str:
    """清理 Windows 文件名非法字符，避免作为 .w3x 文件名时报错。"""
    import re as _re

    cleaned = _re.sub(r'[\\/:*?"<>|]+', "_", (name or "").strip())
    cleaned = _re.sub(r"\s+[vV]\d+(?:\.\d+)*\s*$", "", cleaned).strip(" ._")
    return cleaned


def build_release(
    cfg: StudioConfig,
    on_log: LogCallback = _default_log,
    out_w3x_holder: Optional[List[Path]] = None,
    bc_replace_source: bool = False,
    auto_bake_bc: Optional[bool] = None,
) -> bool:
    """一键发布流水线：自动滚动版本号 -> 解析表格 -> 同步美术资源 -> 打包业务代码与 resources.dll -> 关闭控制台编译 SLK。"""
    if not (cfg.project_dir or "").strip() or not cfg.project_path.is_dir():
        on_log("ERROR", "发布中止：请先选择一个有效的地图项目目录。")
        return False
    if not (cfg.map_name or "").strip():
        on_log("ERROR", "发布中止：请先选择要发布的地图。")
        return False

    meta = load_project_meta(cfg.project_path, cfg.map_lni_dir, default_name=cfg.map_name)
    prev_version = (meta.version or "1.0.000").strip()
    release_version = bump_version(prev_version) if meta.auto_bump_version else prev_version
    ver_tag = release_version.lstrip("vV")

    safe_real_name = _sanitize_filename(meta.real_name) or cfg.map_name
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    release_base_name = f"{safe_real_name}_v{ver_tag}_{stamp}"
    out_dir = cfg.release_dir / release_base_name
    out_dir.mkdir(parents=True, exist_ok=True)
    on_log("INFO", f"=== 开始一键发布流程，输出目录: {out_dir} ===")
    if meta.auto_bump_version:
        on_log("INFO", f"发布版本号自动滚动: v{prev_version.lstrip('vV')} -> v{ver_tag}（发布成功后自动写回 project.toml）")
    else:
        on_log("INFO", f"当前发布版本号: v{ver_tag}（已关闭自动滚动）")

    # 步骤 1：解析表格（若存在 tables/ 或 scripts/parse_tables.py）
    if (cfg.project_path / "tables").is_dir() or (cfg.project_path / "scripts" / "parse_tables.py").is_file():
        if run_parse_tables(cfg, on_log=on_log) != 0:
            on_log("ERROR", "发布中止：表格解析失败。")
            return False

    # 步骤 1.2：发布前强制重编全部蓝图触发器（确保 .bp.json 与 trigger/blueprints/*.py 100% 同步）
    if not _auto_compile_blueprints(cfg, on_log=on_log, force=True):
        on_log("ERROR", "发布中止：蓝图触发器编译失败。")
        return False

    # 步骤 1.5：同步写入代码区版本号模块（供游戏内 Python 直接读取）
    data_dir = cfg.project_path / "src" / "data"
    if data_dir.is_dir():
        (data_dir / "version.py").write_text(
            f'# Auto-generated by PY作图小助手 on release\nMAP_VERSION = "{ver_tag}"\n',
            encoding="utf-8",
        )
        on_log("INFO", f"已写入游戏内版本模块: src/data/version.py (MAP_VERSION = \"{ver_tag}\")")

    # 步骤 1.6：先准备 Lni，保证当前地图的高度表随脚本一起打包。
    if not cfg.map_lni_dir.is_dir():
        on_log("INFO", "未发现 Lni 目录，先从当前 .w3x 解包 Lni...")
        if convert_map(cfg, "lni", on_log=on_log) != 0:
            on_log("ERROR", "发布中止：解包 Lni 失败。")
            return False
    sync_static_terrain_height(cfg, on_log=on_log)

    # 步骤 2：零 LGPL 自研 MPAK v1 分离打包（框架/业务/配表 -> scripts.mpak，第三方依赖 -> 可选 resources.mpak）
    from .obfuscation_plugin import load_release_obfuscation_plugin
    from .path_sync import resolve_module_root

    runtime_mode = (getattr(meta, "script_runtime", "python314") or "python314").strip().lower()
    if runtime_mode not in ("python314", "lua551"):
        runtime_mode = "python314"

    obf_plugin = load_release_obfuscation_plugin(
        cfg.project_path,
        map_name=cfg.map_name,
        version=ver_tag,
        on_log=on_log,
    )
    src_root = resolve_module_root(cfg.project_path)
    ok_pack, scripts_dll, resources_dll = pack_release_dlls(
        cfg,
        out_dir=out_dir,
        src_root=src_root,
        on_log=on_log,
        obf_plugin=obf_plugin,
        script_runtime=runtime_mode,
    )
    if not ok_pack or scripts_dll is None:
        on_log("ERROR", "发布中止：MPAK v1 内存包打包失败。")
        return False

    # 步骤 3：发布前同步美术资源
    is_kk_platform = _is_kk_project(cfg, meta)
    effective_bc_replace = bool(bc_replace_source) and not is_kk_platform
    should_bake = (auto_bake_bc if auto_bake_bc is not None else
                   (getattr(cfg, "auto_bc_bake_on_pack", True) or bool(bc_replace_source)))
    if should_bake and not is_kk_platform:
        bake_cfg = cfg
        if auto_bake_bc is True and not getattr(cfg, "auto_bc_bake_on_pack", True):
            bake_cfg = dc_replace(cfg, auto_bc_bake_on_pack=True)
        bake = maybe_auto_bake_bc_textures(bake_cfg, on_log=on_log, force=bool(bc_replace_source))
        if isinstance(bake, dict) and bake.get("failed_count"):
            effective_bc_replace = False
    if (cfg.project_path / "assets").is_dir() or (cfg.project_path / "scripts" / "sync_assets.py").is_file():
        if run_sync_assets(cfg, on_log=on_log) != 0:
            on_log("ERROR", "发布中止：美术资源同步失败。")
            return False

    temp_lni = out_dir / "_tmp_lni"
    if temp_lni.exists():
        shutil.rmtree(temp_lni)
    shutil.copytree(cfg.map_lni_dir, temp_lni)
    _auto_ensure_hd_minimap(temp_lni, cfg.project_path / "assets", on_log=on_log)

    # 将本次发布版本号写入临时发布 Lni 的 w3i.ini / war3map.j（保留全部玩家/队伍/选项配置）
    release_meta = dc_replace(meta, version=release_version)
    on_log("INFO", apply_meta_to_lni(release_meta, temp_lni, include_version=True))

    # 清除全部旧黑盒与 LGPL 遗留物（tiara.ai / tiara.blp / _pakcrate.pyd / scripts.dll / resources.dll）
    map_dir = temp_lni / "map"
    res_dir = temp_lni / "resource"
    legacy_names = ["tiara.ai", "tiara.blp", "_pakcrate.pyd", "scripts.dll", "resources.dll"]
    for clean_dir in (map_dir, res_dir):
        for legacy_name in legacy_names:
            legacy_f = clean_dir / legacy_name
            if legacy_f.is_file():
                legacy_f.unlink(missing_ok=True)
    _prune_imp_entries(temp_lni / "table" / "imp.ini", legacy_names)

    # 写入或剔除无宿主自举文件：standalone_127a 打入 callback + mmr_boot.tga；kk_platform 严禁打入 callback 引导器
    target_platform = "kk_platform" if is_kk_platform else "standalone_127a"
    imp_additions: List[str] = []
    boot_tga_packed_path: Optional[Path] = None
    jass_boot_f = map_dir / "war3map.j"
    if target_platform == "kk_platform":
        for kk_forbid in ("callback", "mmr_boot.tga", "mmr_engine.dll"):
            for clean_dir in (map_dir, res_dir):
                (clean_dir / kk_forbid).unlink(missing_ok=True)
        _prune_imp_entries(temp_lni / "table" / "imp.ini", ["callback", "mmr_boot.tga", "mmr_engine.dll"])
        if jass_boot_f.is_file():
            j_raw = jass_boot_f.read_text(encoding="utf-8", errors="ignore")
            j_new, n_strip = _strip_jass_callback_boot_call(j_raw)
            if n_strip > 0:
                jass_boot_f.write_text(j_new, encoding="utf-8")
        on_log("INFO", "目标平台=kk_platform：已严格剔除无宿主 callback/mmr_boot.tga/mmr_engine.dll（零 RWX/零 PE 合规包）。")
    else:
        for boot_name, target_dir in (("callback", map_dir), ("mmr_boot.tga", res_dir)):
            if boot_name == "mmr_boot.tga" and (map_dir / boot_name).is_file():
                (map_dir / boot_name).unlink(missing_ok=True)
            sdk_boot = _resolve_sdk_bin_file(cfg, boot_name)
            if sdk_boot is not None:
                target_dir.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(sdk_boot, target_dir / boot_name)
                imp_additions.append(boot_name)
                if boot_name == "mmr_boot.tga":
                    boot_tga_packed_path = target_dir / boot_name
                on_log("INFO", f"已打入自有无宿主自举文件: {boot_name} ({sdk_boot.stat().st_size // 1024} KB)")
        if jass_boot_f.is_file():
            j_raw = jass_boot_f.read_text(encoding="utf-8", errors="ignore")
            j_new, n_mig = _migrate_jass_boot_call(j_raw)
            if n_mig > 0:
                jass_boot_f.write_text(j_new, encoding="utf-8")

    scripts_pkg_name = scripts_dll.name
    imp_additions.append(scripts_pkg_name)
    shutil.copy2(scripts_dll, map_dir / scripts_pkg_name)
    if resources_dll is not None and resources_dll.is_file():
        res_pkg_name = resources_dll.name
        shutil.copy2(resources_dll, map_dir / res_pkg_name)
        imp_additions.append(res_pkg_name)

    # 自动扫描并打入 src/native/*.dll（kk_platform 发布模式严禁在 .w3x 内嵌入任何 PE/DLL 载荷）
    native_dll_names: List[str] = []
    if target_platform == "kk_platform":
        on_log("INFO", "目标平台=kk_platform：已跳过内置原生 DLL 与 mmr_engine.dll（由平台宿主提供，保持零 PE 合规包）。")
    else:
        native_src_dir = src_root / "native"
        if native_src_dir.is_dir():
            for ndll in sorted(native_src_dir.glob("*.dll")):
                if ndll.is_file():
                    shutil.copy2(ndll, map_dir / ndll.name)
                    imp_additions.append(ndll.name)
                    native_dll_names.append(ndll.name)
                    on_log("INFO", f"已打入原生扩展 DLL: {ndll.name} ({ndll.stat().st_size // 1024} KB)")
        if not any(n.lower() == "mmr_engine.dll" for n in native_dll_names):
            sdk_engine = _resolve_sdk_bin_file(cfg, "mmr_engine.dll")
            if sdk_engine is not None:
                # 当 standalone_127a 已打入与 mmr_engine.dll 字节完全一致的 mmr_boot.tga 且项目支持常驻引擎直连时，避免重复打入并满足 w3pack 卫生闸门
                m22_file = src_root / "core" / "m22_native_dll.py"
                supports_resident = (runtime_mode == "lua551") or (not m22_file.is_file()) or (
                    "load_resident_engine_dll" in m22_file.read_text(encoding="utf-8", errors="ignore")
                )
                skip_dup_engine = (
                    boot_tga_packed_path is not None
                    and boot_tga_packed_path.is_file()
                    and supports_resident
                    and boot_tga_packed_path.read_bytes() == sdk_engine.read_bytes()
                )
                if skip_dup_engine:
                    on_log("INFO", "mmr_boot.tga 已常驻提供全部 mmr_engine.dll 导出，已跳过重复打入 mmr_engine.dll。")
                else:
                    shutil.copyfile(sdk_engine, map_dir / "mmr_engine.dll")
                    imp_additions.append("mmr_engine.dll")
                    native_dll_names.append("mmr_engine.dll")
                    on_log("INFO", f"已从 runtime_sdk 打入统一引擎 DLL: mmr_engine.dll ({sdk_engine.stat().st_size // 1024} KB)")

    # 发布前 UI 资产预检（校验 .ui.json 缺图 + 提示 src/assets/ 下疑似未被任何 .py/.ui.json 引用的孤儿贴图）
    preflight_check_ui_assets(cfg.project_path, src_root, on_log=on_log)

    # 仅在存在二进制美术素材（src/assets/）时打包 src_assets.zip；ui_layouts/*.ui.json 已直接内置在 scripts.mpak，消除冗余解压
    has_src_assets = False
    src_assets_dir = src_root / "assets"
    asset_files = (
        [
            p for p in sorted(src_assets_dir.rglob("*"))
            if p.is_file() and p.name not in {".gitkeep", "README.txt", "README.md"}
        ]
        if src_assets_dir.is_dir()
        else []
    )
    if asset_files:
        azip_path = map_dir / "src_assets.zip"
        with zipfile.ZipFile(azip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for af in asset_files:
                arcname = str(af.relative_to(src_assets_dir)).replace("\\", "/")
                zi = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o644 << 16
                zf.writestr(zi, af.read_bytes())
        imp_additions.append("src_assets.zip")
        has_src_assets = True
        on_log(
            "OK",
            f"已打入内置 UI 贴图/光标资源包: src_assets.zip ({len(asset_files)} 个素材, {azip_path.stat().st_size // 1024} KB；.ui.json 已由 scripts.mpak 直读)",
        )

    _ensure_imp_entries(temp_lni / "table" / "imp.ini", imp_additions)

    # 计算本次发布载荷内容短哈希（scripts.mpak/resources.mpak/native/assets），确保不可变运行目录精准防双开锁与旧缓存滞留
    _fp_hasher = hashlib.sha256()
    for _fp_file in [
        map_dir / scripts_pkg_name,
        *( [map_dir / resources_dll.name] if resources_dll is not None and (map_dir / resources_dll.name).is_file() else [] ),
        *[map_dir / n for n in native_dll_names],
        *( [map_dir / "src_assets.zip"] if has_src_assets and (map_dir / "src_assets.zip").is_file() else [] ),
    ]:
        if _fp_file.is_file():
            _fp_hasher.update(_fp_file.name.encode("utf-8"))
            _fp_hasher.update(_fp_file.read_bytes())
    build_fp = _fp_hasher.hexdigest()[:8]

    # 根据 project.toml 的 script_runtime 双向同步正式发布版脚本入口与 war3map.j（python314 <-> lua551）
    if runtime_mode == "lua551":
        (map_dir / "war3map.py").unlink(missing_ok=True)
        _prune_imp_entries(temp_lni / "table" / "imp.ini", ["war3map.py"])
        (map_dir / "war3map.lua").write_text(
            _build_release_war3map_lua(cfg.map_name, ver_tag, build_fingerprint=build_fp),
            encoding="utf-8",
        )
        _ensure_imp_entries(temp_lni / "table" / "imp.ini", ["war3map.lua"])
        _sync_jass_runtime_entry(map_dir / "war3map.j", "lua551")
        on_log("OK", "发布版已切换为 Lua 5.5.1 内存包模式 (war3map.lua + scripts.mpak)。")
    else:
        (map_dir / "war3map.lua").unlink(missing_ok=True)
        _prune_imp_entries(temp_lni / "table" / "imp.ini", ["war3map.lua"])
        temp_war3map = map_dir / "war3map.py"
        temp_war3map.write_text(
            _build_release_war3map_py(
                cfg.map_name,
                ver_tag,
                has_resources_dll=(resources_dll is not None),
                native_dlls=native_dll_names,
                has_src_assets=has_src_assets,
                build_fingerprint=build_fp,
            ),
            encoding="utf-8",
        )
        _ensure_imp_entries(temp_lni / "table" / "imp.ini", ["war3map.py"])
        _sync_jass_runtime_entry(map_dir / "war3map.j", "python314")
        on_log("OK", "发布版 war3map.py 已切换为零 LGPL MPAK v1 内存加载模式（已移除本机路径并关闭控制台与调试）。")
        for jlog in sync_jass_console(temp_lni, enable_console=True, dry_run=False):
            on_log("INFO", f"发布版 JASS 控制台引导保持开启（进入 Python 后自动关闭）: {jlog}")

    if obf_plugin is not None:
        jass_file = map_dir / "war3map.j"
        if jass_file.is_file():
            raw_jass = jass_file.read_text(encoding="utf-8", errors="replace")
            new_jass = obf_plugin.transform_jass(raw_jass)
            if new_jass != raw_jass:
                jass_file.write_text(new_jass, encoding="utf-8")
                on_log("OK", "私有混淆插件已处理发布版 war3map.j")
        obf_plugin.on_pre_pack_map(temp_lni)

    slk_out = out_dir / f"{release_base_name}.w3x"
    if cfg.w3pack_exe.is_file() and (temp_lni / "map" / "war3map.w3i").is_file():
        on_log("INFO", "使用 w3pack 高压缩精简引擎构建发布版 .w3x（启用 Python/配表感知未引用物编清理）...")
        rc = _run_w3pack_pack(
            cfg.w3pack_exe,
            temp_lni,
            slk_out,
            mode="release",
            cache_dir=cfg.w3pack_cache_dir,
            prune_objects=True,
            scan_dirs=[src_root, cfg.project_path / "tables"],
            on_log=on_log,
            bc_replace_source=effective_bc_replace,
        )
    else:
        rc = _run_w2l_to_w3x(cfg.w2l_exe, "slk", temp_lni, slk_out, on_log=on_log)
    shutil.rmtree(temp_lni, ignore_errors=True)
    if rc != 0:
        on_log("ERROR", "发布中止：发布版地图打包失败（版本号未递增）。")
        return False

    # 发布完全成功后，持久化滚动后的版本号到 project.toml
    if meta.auto_bump_version or not (cfg.project_path / "project.toml").is_file():
        save_project_meta(cfg.project_path, release_meta)
        on_log("OK", f"版本号已持久化保存至 project.toml: v{ver_tag}")

    if out_w3x_holder is not None:
        out_w3x_holder.append(slk_out)

    on_log("OK", f"=== 发布成功！产物已输出到: {out_dir} ===")
    on_log("OK", f"  - 发布版本: v{ver_tag}")
    on_log("OK", f"  - 地图文件: {slk_out.name}")
    on_log("OK", f"  - 业务脚本 DLL: {scripts_dll.name}")
    if resources_dll is not None:
        on_log("OK", f"  - 第三方库 DLL: {resources_dll.name}")
    return True


def init_new_project(
    target_dir: Path,
    map_name: str,
    template_project: Optional[Path] = None,
    cfg: Optional[StudioConfig] = None,
    custom_w3x: Optional[Path] = None,
    template_preset: str = "blank",
    on_log: LogCallback = _default_log,
    script_runtime: str = "python314",
) -> bool:
    """初始化一个新的标准魔兽地图项目骨架（支持 python314 / lua551 双运行时及空白/内置完整玩法模板）。"""
    if script_runtime not in ("python314", "lua551"):
        on_log("ERROR", f"不支持的脚本运行时: {script_runtime!r}（仅支持 python314 或 lua551）")
        return False
    if target_dir.exists() and any(target_dir.iterdir()):
        on_log("ERROR", f"目标目录非空，请选用空目录: {target_dir}")
        return False

    src_root_out = target_dir / "src"
    for sub in [
        "design/系统设计",
        "design/数值设定",
        "design/剧情与关卡",
        "tables",
        "assets/ReplaceableTextures/CommandButtons",
        "assets/Models",
        "assets/Textures",
        "assets/Sound",
        "assets/UI",
        "src/ac",
        "src/combat",
        "src/core",
        "src/data",
        "src/game_ui",
        "src/native",
        "src/assets",
        "src/tools",
        "src/trigger/初始化",
        "src/ui",
        "src/utils",
        "src/war3",
        "scripts",
        "dist/maps",
    ]:
        (target_dir / sub).mkdir(parents=True, exist_ok=True)

    # 1. 复制精简 Python 框架到 src/，.vscode / tables / assets / scripts / .gitignore 放根目录
    base_candidates = []
    tpl_root = _resolve_templates_dir(cfg)
    if tpl_root is not None and (tpl_root / "project_base").is_dir():
        base_candidates.append(tpl_root / "project_base")
    elif cfg is not None:
        bundled_base = cfg.tools_path / "templates" / "project_base"
        if bundled_base.is_dir():
            base_candidates.append(bundled_base)
    if template_project and template_project.is_dir():
        base_candidates.append(template_project)

    for src_root in base_candidates:
        if (src_root / ".gitignore").is_file():
            shutil.copy2(src_root / ".gitignore", target_dir / ".gitignore")
            break
    for root_dir_name in (".vscode", "design", "tables", "assets", "scripts"):
        for src_root in base_candidates:
            if (src_root / root_dir_name).is_dir():
                shutil.copytree(src_root / root_dir_name, target_dir / root_dir_name, dirs_exist_ok=True)
                break

    for rel in [
        "async_engine.py",
        "bootstrap.py",
        "test.py",
        "utils/id_tools.py",
        "utils/hot_update.py",
        "utils/studio_bridge.py",
    ]:
        for src_root in base_candidates:
            cand = (src_root / "src" / rel) if (src_root / "src" / rel).is_file() else (src_root / rel)
            if cand.is_file():
                shutil.copy2(cand, src_root_out / rel)
                break

    for rel_dir in ["ac", "core", "combat", "ui", "game_ui", "tools", "data", "war3", "native"]:
        for src_root in base_candidates:
            cand_dir = (src_root / "src" / rel_dir) if (src_root / "src" / rel_dir).is_dir() else (src_root / rel_dir)
            if cand_dir.is_dir():
                shutil.copytree(
                    cand_dir,
                    src_root_out / rel_dir,
                    dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(
                        "__pycache__", "*.pyc", "*.pyo", "version.py", "static_terrain_height.py",
                        "*.json", "*_new.dll",
                    ),
                )
                break

    # 通用复制运行时 UI 皮肤/图标/光标等全部 src/assets/ 子目录（不再硬编码 ui_skin，兼容 ui_skin_v2、ui_icons 等）
    for src_root in base_candidates:
        cand_src_assets = (src_root / "src" / "assets") if (src_root / "src").is_dir() else (src_root / "assets")
        if cand_src_assets.is_dir():
            shutil.copytree(cand_src_assets, src_root_out / "assets", dirs_exist_ok=True)
            break

    # 2. 在 src/ 下生成动态路径 debug.py 与干净的 trigger 入口
    from .path_sync import sync_debug_py

    (src_root_out / "debug.py").write_text("# init\n", encoding="utf-8")
    sync_debug_py(target_dir, dry_run=False)

    (src_root_out / "trigger" / "__init__.py").write_text(
        'import core\nfrom . import 初始化\n',
        encoding="utf-8",
    )
    (src_root_out / "trigger" / "初始化" / "__init__.py").write_text(
        '"""地图开局初始化入口（自动启动 6 层纯 Python 引擎框架并完成联机防异步预热）。"""\n\n'
        "from __future__ import annotations\n\n"
        "import bootstrap\n"
        "from combat import damage_pipeline\n"
        "from combat.c08_caster import skill_caster\n"
        "from combat.c09_command import command_executor\n"
        "from combat.c10_inventory import inventory_sync\n"
        "from combat.c11_loot import world_loot\n"
        "from core import Player, log_info, wait\n"
        "from core.m18_terrain import terrain\n"
        "from core.m21_diagnostics import desync_probe\n"
        "from ui.u11_sync_bridge import ui_sync\n\n"
        "# 1. 启动底层基座（war3map.py 已驱动 async_engine，传 False 避免双 Tick）\n"
        "bootstrap.start(\n"
        "    drive_async_engine=False,\n"
        "    max_move_speed=1000.0,\n"
        "    disable_auto_pause=True,\n"
        "    unlock_blp_limit=True,\n"
        ")\n"
        "damage_pipeline.install_mh_hooks()\n\n"
        "# 2. 第 0 帧预初始化 16 玩家与核心同步通道，彻底杜绝联机懒注册异步\n"
        "Player.all_players(16)\n"
        "terrain.init()\n"
        "desync_probe.init()\n"
        "skill_caster.init()\n"
        "command_executor.init()\n"
        "inventory_sync.init()\n"
        "world_loot.init()\n"
        "ui_sync.init()\n\n\n"
        "def _on_game_ready(_t=None) -> None:\n"
        "    try:\n"
        "        from data.version import MAP_VERSION\n"
        "    except Exception:\n"
        '        MAP_VERSION = "dev"\n'
        '    msg = f"|cff00ff88[正式版已进入]|r 版本: v{MAP_VERSION} | 6 层纯 Python 引擎框架已就绪！"\n'
        "    Player.local().send_message(msg, 20.0)\n"
        '    log_info(f"[Init] 地图业务逻辑已就绪 (v{MAP_VERSION})")\n\n\n'
        "wait(50, _on_game_ready)\n",
        encoding="utf-8",
    )
    (src_root_out / "data" / "version.py").write_text(
        '# Auto-generated by PY作图小助手\nMAP_VERSION = "1.0.000"\n',
        encoding="utf-8",
    )
    (target_dir / "README.md").write_text(
        f"# {map_name}\n\n"
        "基于 PY作图小助手 初始化的魔兽3 Python 地图工程。\n\n"
        "## 四大工作分区\n"
        "- **策划区 `design/`**：系统设计、数值设定、剧情与关卡、版本规划文档\n"
        "- **表格区 `tables/`**：策划数值配表（支持 `.xlsx` 和 `.csv`），解析后输出至 `src/data/`\n"
        "- **美术区 `assets/`**：模型、贴图、图标、音效、UI 等资源（按魔兽导入路径摆放，打包时自动导入）\n"
        "- **代码区 `src/`**：业务触发器（`src/trigger/`）、核心框架（`src/core/`、`src/combat/`、`src/ui/`、`src/game_ui/`、`src/tools/`）、启动引导（`src/bootstrap.py`）、配表模块（`src/data/`）\n\n"
        "## 其他目录与配置\n"
        "- `project.toml`：地图真实名称、作者、描述及四分区路径配置\n"
        "- `scripts/`：打包与解析脚本（`parse_tables.py` / `sync_assets.py` / `export_static_terrain.py`）\n"
        "- 手动导出静态地形高度表可运行 `python scripts/export_static_terrain.py [地图名]`，多图项目请指定地图名。\n"
        "- `dist/maps/`：地图 `.w3x` 与 Lni 目录\n"
        "- `.venv-3.14.3/`：32 位虚拟环境（内置 JASS 类型存根）\n",
        encoding="utf-8",
    )
    if script_runtime == "lua551" and not (src_root_out / "main.lua").is_file():
        (src_root_out / "main.lua").write_text(
            "-- MMR Engine Lua 5.5.1 Entry\nlocal M = {}\nfunction M.main()\nend\nreturn M\n",
            encoding="utf-8",
        )
    save_project_meta(target_dir, ProjectMeta(real_name=map_name, loading_title=map_name, script_runtime=script_runtime))

    # 3. 写入地图与可选完整玩法模板（defense_rpg 暗黑圣域防线 / 自定义 .w3x / 纯代码空白图）
    dest_lni = target_dir / "dist" / "maps" / map_name
    tpl_root_map = _resolve_templates_dir(cfg)
    runtime_dir = (tpl_root_map / "runtime") if tpl_root_map else ((cfg.tools_path / "templates" / "runtime") if cfg else None)
    has_map_lni = False

    preset_key = (template_preset or "blank").strip().lower()
    preset_dir: Optional[Path] = None
    if preset_key and preset_key != "blank":
        for cand_tpl in (
            (tpl_root_map / preset_key) if tpl_root_map else None,
            (cfg.tools_path / "templates" / preset_key) if cfg else None,
            find_workspace_root() / "tools" / "templates" / preset_key,
        ):
            if cand_tpl is not None and cand_tpl.is_dir():
                preset_dir = cand_tpl
                break

    if preset_dir is not None:
        on_log("INFO", f"正在合入内置完整模板 [{preset_key}]（玩法代码、触发器与地图底图）...")
        ign_p = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
        if (preset_dir / "src" / "gameplay").is_dir():
            shutil.copytree(preset_dir / "src" / "gameplay", src_root_out / "gameplay", dirs_exist_ok=True, ignore=ign_p)
        if (preset_dir / "src" / "trigger").is_dir():
            shutil.copytree(preset_dir / "src" / "trigger", src_root_out / "trigger", dirs_exist_ok=True, ignore=ign_p)
        for extra_d in ("tables", "design"):
            if (preset_dir / extra_d).is_dir():
                shutil.copytree(preset_dir / extra_d, target_dir / extra_d, dirs_exist_ok=True, ignore=ign_p)

    if custom_w3x and custom_w3x.is_file():
        if cfg and cfg.w3pack_exe.is_file():
            on_log("INFO", f"正在使用 w3pack 解包自定义底图: {custom_w3x.name} ...")
            rc = run_process_stream(
                [str(cfg.w3pack_exe), "unpack", str(custom_w3x), str(dest_lni)],
                cwd=cfg.w3pack_exe.parent,
                on_log=on_log,
            )
            has_map_lni = rc == 0 and dest_lni.is_dir()
            if not has_map_lni:
                on_log("WARN", "自定义底图解包失败，将直接复制原始 .w3x 文件。")
                shutil.copy2(custom_w3x, target_dir / "dist" / "maps" / f"{map_name}.w3x")
        elif cfg and cfg.w2l_exe.is_file():
            on_log("INFO", f"正在从自定义底图解包 Lni: {custom_w3x.name} ...")
            rc = run_process_stream(
                [str(cfg.w2l_exe), "lni", str(custom_w3x), str(dest_lni)],
                cwd=cfg.w2l_exe.parent,
                on_log=on_log,
            )
            has_map_lni = rc == 0 and dest_lni.is_dir()
            if not has_map_lni:
                on_log("WARN", "自定义底图解包 Lni 失败，将直接复制原始 .w3x 文件。")
                shutil.copy2(custom_w3x, target_dir / "dist" / "maps" / f"{map_name}.w3x")
        else:
            shutil.copy2(custom_w3x, target_dir / "dist" / "maps" / f"{map_name}.w3x")
            on_log("OK", f"已复制自定义底图: {map_name}.w3x")
    elif preset_dir is not None and (preset_dir / "map_lni").is_dir():
        shutil.copytree(preset_dir / "map_lni", dest_lni, dirs_exist_ok=True)
        if cfg is not None:
            for boot_name, sub_dir in (("callback", "map"), ("mmr_boot.tga", "resource")):
                if boot_name == "mmr_boot.tga" and (dest_lni / "map" / boot_name).is_file():
                    (dest_lni / "map" / boot_name).unlink(missing_ok=True)
                sdk_boot = _resolve_sdk_bin_file(cfg, boot_name)
                if sdk_boot is not None:
                    (dest_lni / sub_dir).mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(sdk_boot, dest_lni / sub_dir / boot_name)
        _sync_jass_runtime_entry(dest_lni / "map" / "war3map.j", script_runtime)
        if script_runtime == "lua551":
            (dest_lni / "map" / "war3map.py").unlink(missing_ok=True)
            (dest_lni / "map" / "war3map.lua").write_text(
                "-- MMR Engine Lua 5.5.1 Map Entry\nlocal M = {}\nfunction M.main()\nend\nreturn M\n",
                encoding="utf-8",
            )
            _prune_imp_entries(dest_lni / "table" / "imp.ini", ["war3map.py"])
            _ensure_imp_entries(dest_lni / "table" / "imp.ini", ["war3map.lua"])
        has_map_lni = True
        on_log("OK", f"已复制内置模板地图 Lni: {preset_key} -> {dest_lni.name}")
    elif runtime_dir and runtime_dir.is_dir():
        on_log("INFO", f"正在纯代码从零生成全新 64x64 空白地图（运行时={script_runtime}，零旧图残留）...")
        generate_blank_python_map(
            dest_lni_dir=dest_lni,
            map_name=map_name,
            project_dir=target_dir,
            runtime_assets_dir=runtime_dir,
            enable_debug=cfg.enable_debug if cfg else True,
            width=64,
            height=64,
            script_runtime=script_runtime,
        )
        has_map_lni = True
    else:
        on_log("WARN", "未找到 tools/templates/runtime 引导文件，仅创建了代码骨架。")

    if has_map_lni:
        lni_war3map = dest_lni / "map" / "war3map.py"
        if lni_war3map.is_file():
            msg = sync_war3map_file(
                lni_war3map,
                target_dir,
                enable_debug=cfg.enable_debug if cfg else True,
                enable_test=False,
                dry_run=False,
            )
            on_log("INFO", f"已同步模板地图入口: {msg}")
            shutil.copy2(lni_war3map, target_dir / "dist" / "war3map.py")

        if cfg and cfg.w3pack_exe.is_file() and (dest_lni / "map" / "war3map.w3i").is_file():
            dest_w3x = target_dir / "dist" / "maps" / f"{map_name}.w3x"
            on_log("INFO", f"正在使用 w3pack 编译地图 -> {dest_w3x.name} ...")
            rc = _run_w3pack_pack(
                cfg.w3pack_exe,
                dest_lni,
                dest_w3x,
                mode="dev",
                cache_dir=target_dir / ".w3pack_cache",
                on_log=on_log,
            )
            if rc == 0:
                on_log("OK", f"模板地图已生成: {dest_w3x}")
            else:
                on_log("WARN", "模板地图自动编译失败，但地图工程目录已就绪，可稍后手动打包。")
        elif cfg and cfg.w2l_exe.is_file():
            dest_w3x = target_dir / "dist" / "maps" / f"{map_name}.w3x"
            on_log("INFO", f"正在编译地图 -> {dest_w3x.name} ...")
            rc = _run_w2l_to_w3x(cfg.w2l_exe, "obj", dest_lni, dest_w3x, on_log=on_log)
            if rc == 0:
                on_log("OK", f"模板地图已生成: {dest_w3x}")
            else:
                on_log("WARN", "模板地图自动编译失败，但 Lni 目录已就绪，可稍后手动点「转 Obj」。")

    # 4. 自动创建 32 位 .venv-3.14.3 虚拟环境并初始化一次配表产物
    if cfg is not None:
        ensure_project_venv(target_dir, cfg, template_project=template_project, on_log=on_log)
        tmp_cfg = StudioConfig(
            project_dir=str(target_dir),
            tools_dir=cfg.tools_dir,
            map_name=map_name,
            python32_dir=cfg.python32_dir,
            war3_dir=cfg.war3_dir,
            kkwe_dir=cfg.kkwe_dir,
        )
        run_parse_tables(tmp_cfg, on_log=on_log)
        sync_static_terrain_height(tmp_cfg, on_log=on_log)
        sync_project_engine_sdk(tmp_cfg, on_log=on_log)

    on_log("OK", f"新项目骨架已创建完成: {target_dir}")
    return True
