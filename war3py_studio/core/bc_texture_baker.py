"""Offline texture cooking and header-only DDS accounting."""
from __future__ import annotations

import math
import os
from pathlib import Path
import struct
import subprocess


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


def bake_project_textures(assets_dir: Path, *, max_dim: int = 1024,
                          skip_existing: bool = True, threads: int = 0,
                          exe_path: Path | None = None, timeout_sec: float = 300.0) -> dict:
    """Count new/changed 2D DDS files, including all mip levels in the RGBA estimate."""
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
