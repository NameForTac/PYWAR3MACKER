"""Offline texture cooking and header-only DDS accounting."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
from tempfile import NamedTemporaryFile


def resolve_tex_cook_exe(sdk_dir=None) -> Path | None:
    if sdk_dir is None:
        sdk_dir = os.environ.get("WAR3PY_RUNTIME_SDK_DIR")
    if sdk_dir is None:
        sdk_dir = Path(__file__).resolve().parents[2] / "tools" / "runtime_sdk"
    if not str(sdk_dir).strip():
        return None
    exe = Path(sdk_dir) / "bin" / "mmr_tex_cook.exe"
    return exe.resolve() if exe.is_file() else None


_LEGACY = {
    b"DXT1": 71, b"DXT2": 74, b"DXT3": 74, b"DXT4": 77, b"DXT5": 77,
    b"ATI1": 80, b"BC4U": 80, b"BC4S": 81, b"ATI2": 83, b"BC5U": 83, b"BC5S": 84,
}
_FORMATS = {
    base + offset: name
    for base, name in ((70, "BC1"), (73, "BC2"), (76, "BC3"), (79, "BC4"),
                       (82, "BC5"), (94, "BC6H"), (97, "BC7"))
    for offset in range(3)
}
_FORMATS.update({28: "RGBA8", 87: "BGRA8"})


def inspect_dds_header(path: Path) -> dict:
    with Path(path).open("rb") as stream:
        header = stream.read(148)
        size = stream.seek(0, os.SEEK_END)
    if len(header) < 128 or header[:4] != b"DDS ":
        raise ValueError("Invalid or truncated DDS header")
    if struct.unpack_from("<I", header, 4)[0] != 124 or struct.unpack_from("<I", header, 76)[0] != 32:
        raise ValueError("Invalid DDS structure sizes")
    height, width = struct.unpack_from("<II", header, 12)
    mips = struct.unpack_from("<I", header, 28)[0] or 1
    if not width or not height or mips > max(width, height).bit_length():
        raise ValueError("Invalid DDS dimensions or mip count")
    code = header[84:88]
    if code == b"DX10":
        if len(header) < 148:
            raise ValueError("Truncated DDS DX10 extension")
        dxgi = struct.unpack_from("<I", header, 128)[0]
    else:
        dxgi = _LEGACY.get(code, 0)
        if code == bytes(4) and struct.unpack_from("<I", header, 88)[0] == 32:
            masks = struct.unpack_from("<4I", header, 92)
            dxgi = {(255, 65280, 16711680, 4278190080): 28,
                    (16711680, 65280, 255, 4278190080): 87}.get(masks, 0)
    rgba = sum(max(1, width >> i) * max(1, height >> i) * 4 for i in range(mips))
    return dict(width=width, height=height, mip_count=mips, dxgi_format=dxgi,
                format_name=_FORMATS.get(dxgi, "UNKNOWN"), file_bytes=size,
                uncompressed_rgba_bytes=rgba, compression_ratio=rgba / size)


def _snapshot(root):
    files = {}
    for path in root.rglob("*"):
        if path.suffix.lower() == ".dds" and path.is_file() and not path.is_symlink():
            stat = path.stat()
            files[path] = (stat.st_mtime_ns, stat.st_size)
    return files


def _validate_root(assets_dir, max_dim, threads, skip_existing, timeout_sec):
    if type(max_dim) is not int or not 1 <= max_dim <= 16384:
        raise ValueError("max_dim must be an integer in 1..16384")
    if type(threads) is not int or not 0 <= threads <= 1024:
        raise ValueError("threads must be an integer in 0..1024")
    if type(skip_existing) is not bool:
        raise ValueError("skip_existing must be boolean")
    if type(timeout_sec) not in (int, float) or not 0 < timeout_sec < math.inf:
        raise ValueError("timeout_sec must be finite and positive")
    root = Path(assets_dir).resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)
    return root


def bake_project_textures(assets_dir: Path, *, max_dim: int = 1024,
                          skip_existing: bool = True, threads: int = 0,
                          exe_path: Path | None = None, timeout_sec: float = 300.0) -> dict:
    """Count new/changed 2D DDS files, including all mip levels in the RGBA estimate."""
    root = _validate_root(assets_dir, max_dim, threads, skip_existing, timeout_sec)
    exe = Path(exe_path).resolve() if exe_path is not None else resolve_tex_cook_exe()
    if exe is None or not exe.is_file():
        raise FileNotFoundError(exe or "mmr_tex_cook.exe")
    args = [str(exe), "--dir", str(root), "--max-dim", str(max_dim)]
    if skip_existing:
        args.append("--skip-existing")
    if threads:
        args.extend(["--threads", str(threads)])
    before = _snapshot(root)
    result = subprocess.run(args, shell=False, timeout=timeout_sec, capture_output=True,
                            text=True, encoding="utf-8", errors="replace", check=False)
    count = total = rgba = 0
    invalid = []
    for path, stamp in _snapshot(root).items():
        if before.get(path) == stamp:
            continue
        try:
            info = inspect_dds_header(path)
        except (ValueError, OSError) as exc:
            invalid.append(f"{path.name}: {exc}")
            continue
        count += 1
        total += info["file_bytes"]
        rgba += info["uncompressed_rgba_bytes"]
    return dict(exit_code=result.returncode, baked_count=count, dds_bytes=total,
                uncompressed_rgba_bytes=rgba, compression_ratio=rgba / total if total else 0.0,
                log_summary=(result.stdout + "\n" + result.stderr).strip()[-4096:],
                invalid_dds=invalid)


def is_protected_bc_source(rel_path: str | Path) -> bool:
    path = Path(str(rel_path).replace("\\", "/").lower()).as_posix()
    name = path.rsplit("/", 1)[-1]
    return ("/ui/" in "/" + path
            or "/replaceabletextures/commandbuttons" in "/" + path
            or name in {"d4_world_splat.png", "mmr_boot.tga"}
            or name.startswith(("war3map", "loadingscreen")))


_IMAGES = {".png", ".jpg", ".jpeg", ".tga", ".blp"}


def _read_entries(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, RecursionError):
        return {}
    if (not isinstance(data, dict) or type(data.get("schema_version")) is not int
            or data["schema_version"] != 1
            or not isinstance(data.get("entries"), dict)):
        return {}
    return data["entries"]


def _write_entries(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with temp:
            json.dump(dict(schema_version=1, entries=entries), temp, sort_keys=True)
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def _safe_path(root, rel):
    if (not isinstance(rel, str) or rel != rel.lower() or "\\" in rel or ":" in rel
            or any(not part or part.endswith((" ", ".")) or (os.name == "nt" and os.path.isreserved(part))
                   for part in rel.split("/"))):
        raise ValueError("Invalid BC manifest path")
    path = root
    for part in rel.split("/"):
        path = path / part
        if path.is_symlink() or path.is_junction():
            raise ValueError("Linked BC path")
    if not path.resolve().is_relative_to(root):
        raise ValueError("BC path outside root")
    return path


def _missing(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


def _manifest_file(root, path):
    path = Path(path)
    if path.is_symlink() or path.resolve().is_relative_to(root):
        raise ValueError("BC manifest must be outside assets")
    return path


def prune_orphan_baked_dds(assets_dir: Path, manifest_path: Path, *,
                           resource_dir: Path | None = None, dry_run: bool = False) -> dict:
    result = dict(orphans=[], removed_count=0, freed_bytes=0, manifest_updated=False)
    roots = [Path(assets_dir)]
    if resource_dir is not None:
        roots.append(Path(resource_dir))
    if not roots[0].is_dir() or any(p.is_symlink() or p.is_junction() for p in roots):
        return result
    roots = list(dict.fromkeys(p.resolve() for p in roots))
    root = roots[0]
    manifest = _manifest_file(root, manifest_path)
    entries = _read_entries(manifest)
    for rel, source in list(entries.items()):
        try:
            src = _safe_path(root, source)
            targets = [_safe_path(base, rel) for base in roots]
            dst = targets[0]
            if (dst.suffix != ".dds" or dst.parent != src.parent
                    or is_protected_bc_source(source) or not _missing(src)):
                continue
            if src.suffix == ".glb":
                if not re.fullmatch(re.escape(src.stem) + r"_img[0-9]+", dst.stem):
                    continue
            elif src.suffix not in _IMAGES or dst.stem != src.stem:
                continue
            alternatives = [dst.with_suffix(ext) for ext in _IMAGES]
            model = re.fullmatch(r"(.+)_img[0-9]+", dst.stem)
            if model:
                alternatives.append(dst.with_name(model[1] + ".glb"))
            if any(not _missing(p) for p in alternatives):
                continue
            files = [p for p in targets if not _missing(p)]
            if any(not p.is_file() for p in files):
                continue
            result["orphans"].append(rel)
            if dry_run:
                continue
            for p in reversed(files):
                size = p.stat().st_size
                p.unlink()
                result["removed_count"] += 1
                result["freed_bytes"] += size
            del entries[rel]
            result["manifest_updated"] = True
        except (ValueError, OSError, RuntimeError):
            # Unknown or inaccessible paths never establish that a source is gone.
            continue
    if result["manifest_updated"]:
        _write_entries(manifest, entries)
    return result


def _outputs(src: Path) -> list[Path]:
    if src.suffix.lower() != ".glb":
        return [src.with_suffix(".dds")]
    # Literal prefix: brackets in model names must not become glob patterns.
    prefix = src.stem.lower() + "_img"
    return [p for p in src.parent.iterdir()
            if p.stem.lower().startswith(prefix) and p.suffix.lower() == ".dds"
            and re.fullmatch("[0-9]+", p.stem[len(prefix):])]


def _current_dds(path, modified):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_mtime_ns < modified:
            return False
        inspect_dds_header(path)
        return True
    except (ValueError, OSError):
        return False


def auto_bake_project_textures_incremental(
    assets_dir: Path, *, max_dim: int = 1024, threads: int = 0,
    exe_path: Path | None = None, timeout_sec: float = 300.0,
    manifest_path: Path | None = None, prune_orphans: bool = False,
    resource_dir: Path | None = None,
) -> dict:
    """Count unchanged sources separately from newly cooked DDS outputs."""
    root = _validate_root(assets_dir, max_dim, threads, True, timeout_sec)
    manifest = _manifest_file(root, manifest_path) if manifest_path is not None else None
    cleanup = {}
    if manifest and prune_orphans:
        cleanup = prune_orphan_baked_dds(assets_dir, manifest, resource_dir=resource_dir)
    entries = _read_entries(manifest) if manifest else {}
    expected = {}
    for rel, source in entries.items():
        if (isinstance(source, str) and source.endswith(".glb")
                and re.fullmatch(re.escape(source[:-4]) + r"_img[0-9]+\.dds", rel)):
            expected.setdefault(source, set()).add(rel)
    recooked = set()
    updates = {}
    pending = {}
    current = protected = 0
    for src in root.rglob("*"):
        if src.suffix.lower() not in _IMAGES and src.suffix.lower() != ".glb":
            continue
        if src.is_symlink() or not src.is_file():
            continue
        if is_protected_bc_source(src.relative_to(root)):
            protected += 1
            continue
        outputs = _outputs(src)
        modified = src.stat().st_mtime_ns
        required = expected.get(src.relative_to(root).as_posix().lower())
        complete = not required or required.issubset(
            p.relative_to(root).as_posix().lower() for p in outputs)
        if complete and outputs and all(_current_dds(p, modified) for p in outputs):
            current += 1
            updates.update(dict.fromkeys(outputs, src))
        else:
            # GLB output indices are unknown until cooking. Share the model's
            # queue with any image that can write one of its companions.
            key = src.as_posix().lower()
            if src.suffix.lower() != ".glb":
                key = re.sub(r"_img[0-9]+\.dds$", ".glb", outputs[0].as_posix().lower())
            pending.setdefault(key, []).append(src)

    report = dict(exit_code=0, baked_count=0, up_to_date_count=current,
                  protected_skipped=protected, failed_count=0, dds_bytes=0,
                  uncompressed_rgba_bytes=0, compression_ratio=0.0,
                  invalid_dds=[], skipped_no_work=not pending,
                  orphans_removed=cleanup.get("removed_count", 0),
                  orphans_freed_bytes=cleanup.get("freed_bytes", 0))
    if pending:
        exe = Path(exe_path).resolve() if exe_path is not None else resolve_tex_cook_exe()
        if exe is None or not exe.is_file():
            raise FileNotFoundError(exe or "mmr_tex_cook.exe")
        workers = min(len(pending), threads or min(8, os.cpu_count() or 4))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            jobs = [pool.submit(_cook_group, group, root, exe, max_dim, timeout_sec)
                    for group in pending.values()]
            for job in jobs:
                stats, pairs, models = job.result()
                recooked.update(models)
                updates.update(pairs)
                for key in ("baked_count", "failed_count", "dds_bytes", "uncompressed_rgba_bytes"):
                    report[key] += stats[key]
                report["invalid_dds"].extend(stats["invalid_dds"])
                report["exit_code"] = report["exit_code"] or stats["exit_code"]
    if manifest and (updates or recooked):
        pairs = {p.relative_to(root).as_posix().lower(): src.relative_to(root).as_posix().lower()
                 for p, src in updates.items() if p.is_file() and not p.is_symlink()}
        revised = entries.copy()
        for model in recooked:
            for rel in expected.get(model, ()):
                revised.pop(rel, None)
        revised.update(pairs)
        if revised != entries:
            _write_entries(manifest, revised)
    if report["failed_count"]:
        report["exit_code"] = report["exit_code"] or 1
    if report["dds_bytes"]:
        report["compression_ratio"] = report["uncompressed_rgba_bytes"] / report["dds_bytes"]
    return report


def _cook_group(pending, root, exe, max_dim, timeout_sec):
    report = dict(exit_code=0, baked_count=0, failed_count=0, dds_bytes=0,
                  uncompressed_rgba_bytes=0, invalid_dds=[])
    pairs = {}
    models = set()
    for src in pending:
        old = _outputs(src)
        if any(p.is_symlink() or (p.exists() and not p.is_file()) for p in old):
            report["failed_count"] += 1
            continue
        glb = src.suffix.lower() == ".glb"
        args = (["--glb", str(src), "--out-dir", str(src.parent)] if glb else
                ["--in", str(src), "--out", str(old[0])])
        try:
            for p in old:
                p.unlink(missing_ok=True)
            proc = subprocess.run([str(exe), *args, "--max-dim", str(max_dim)],
                                  shell=False, timeout=timeout_sec, capture_output=True, check=False)
            code = proc.returncode
        except (OSError, subprocess.TimeoutExpired):
            code = 1
        outputs = [p for p in _outputs(src) if not p.is_symlink() and p.is_file()]
        valid = []
        for p in outputs:
            try:
                valid.append((p, inspect_dds_header(p)))
            except (ValueError, OSError):
                p.unlink(missing_ok=True)
                report["invalid_dds"].append(p.relative_to(root).as_posix())
                report["failed_count"] += 1
        # A partial GLB set would incorrectly pass the next freshness check.
        if code or (not glb and not outputs) or len(valid) != len(outputs):
            report["exit_code"] = report["exit_code"] or code or 1
            if len(valid) == len(outputs):
                report["failed_count"] += 1
            for p, _ in valid:
                p.unlink(missing_ok=True)
            continue
        if glb:
            models.add(src.relative_to(root).as_posix().lower())
        for path, info in valid:
            pairs[path] = src
            report["baked_count"] += 1
            report["dds_bytes"] += info["file_bytes"]
            report["uncompressed_rgba_bytes"] += info["uncompressed_rgba_bytes"]
    return report, pairs, models
