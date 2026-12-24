"""Zero-LGPL MPAK v1 script & resource archive builder/parser (byte-compatible with C mmr_mpak & Rust w3pack).

Binary layout (little-endian):
  [0..24)                       Header: magic='MPAK', version=1, flags=0, entry_count, toc_offset, toc_size
  [24..toc_offset)              Payload bytes (concatenated raw or zlib-compressed entries)
  [toc_offset..toc_offset+size) TOC entries (<HBBIIII + UTF-8 path), strictly lexicographically sorted by path
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import marshal
import os
import struct
import zlib
import importlib
from pathlib import Path
from typing import Iterable, Mapping, Optional

HEADER = struct.Struct("<4sIIIII")
TOC = struct.Struct("<HBBIIII")
MAGIC = b"MPAK"
VERSION = 1
MAX_ENTRIES = 65536
MAX_PATH_LEN = 512
MAX_ENTRY_RAW_SIZE = 64 * 1024 * 1024
MAX_TOTAL_RAW_SIZE = 256 * 1024 * 1024
METHOD_RAW = 0
METHOD_ZLIB = 1
METHOD_ZSTD = 2
MAX_ZSTD_WINDOW_LOG = 24  # 16 MiB cap: matches C MMR_ZSTD_MAX_WIN_LOG, blocks 128 MiB 32-bit VA bombs

_IGNORED_DIRS = {"__pycache__", ".git", ".tmp", ".pytest_cache", ".mypy_cache"}
_IGNORED_FILES = {".DS_Store", ".tmp", ".tables_manifest.json"}


def validate_mpak_path(path: str) -> str:
    """Validate and normalize an MPAK forward-slash relative path matching mmr_mpak_validate_path."""
    if not isinstance(path, str) or not path:
        raise ValueError(f"unsafe path: {path!r}")
    if "\\" in path or ":" in path or path.startswith("/") or path.endswith("/"):
        raise ValueError(f"unsafe path: {path!r}")
    raw = path.encode("utf-8")
    if len(raw) > MAX_PATH_LEN:
        raise ValueError(f"path too long: {path!r}")
    if any(b < 0x20 or b == 0x7F for b in raw):
        raise ValueError(f"control char in path: {path!r}")
    parts = path.split("/")
    for part in parts:
        if not part or part in (".", ".."):
            raise ValueError(f"unsafe path segment: {path!r}")
    return path


def _pyc_bytes(path: Path, rel_name: str, optimize: int = 0) -> bytes:
    src = path.read_text(encoding="utf-8")
    code = compile(src, f"<mpak>/{rel_name}", "exec", optimize=optimize)
    return importlib.util.MAGIC_NUMBER + b"\x00" * 12 + marshal.dumps(code)


def _kind(path: str) -> int:
    low = path.lower()
    if low.endswith(".pyc"):
        return 1
    if low.endswith(".py"):
        return 2
    if low.endswith(".pyd"):
        return 3
    return 0


def _zstd_backend():
    """Return the stdlib or optional zstandard backend, or None."""
    try:
        return importlib.import_module("compression.zstd")
    except ImportError:
        try:
            return importlib.import_module("zstandard")
        except ImportError:
            return None


def _zstd_compress(data: bytes, level: int = 3) -> bytes:
    backend = _zstd_backend()
    if backend is None:
        raise RuntimeError("Zstd support requires Python 3.14 compression.zstd or the zstandard package")
    if backend.__name__ == "compression.zstd":
        return bytes(backend.compress(data, level=level))
    return bytes(backend.ZstdCompressor(level=level).compress(data))


def _zstd_decompress_bounded(data: bytes, expected_raw_size: int) -> bytes:
    if expected_raw_size < 0 or expected_raw_size > MAX_ENTRY_RAW_SIZE:
        raise ValueError("entry exceeds 64 MiB limit")
    backend = _zstd_backend()
    if backend is None:
        raise RuntimeError("Zstd support requires Python 3.14 compression.zstd or the zstandard package")
    try:
        if backend.__name__ == "compression.zstd":
            zd = backend.ZstdDecompressor(
                options={backend.DecompressionParameter.window_log_max: MAX_ZSTD_WINDOW_LOG}
            )
            raw = zd.decompress(data, max_length=expected_raw_size + 1)
            if not zd.eof or zd.unused_data:
                raise ValueError("incomplete Zstd frame or trailing garbage")
        else:
            zd = backend.ZstdDecompressor(max_window_size=1 << MAX_ZSTD_WINDOW_LOG)
            raw = zd.decompress(data, max_output_size=expected_raw_size + 1)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("invalid or oversized Zstd payload") from exc
    raw = bytes(raw)
    if len(raw) != expected_raw_size:
        raise ValueError("zstd size mismatch")
    return raw


def build_mpak_from_mapping(
    files: Mapping[str, bytes],
    output: str | os.PathLike[str] | None = None,
    *,
    compress: bool = True,
    compression: str = "zlib",
    fallback_zlib: bool = False,
) -> bytes:
    """Serialize a path->raw_bytes mapping into deterministic MPAK v1 ([Header][Payload][TOC])."""
    if compression not in {"none", "zlib", "zstd"}:
        raise ValueError("compression must be 'none', 'zlib', or 'zstd'")
    normalized: dict[str, bytes] = {}
    for k, v in files.items():
        nk = validate_mpak_path(k)
        if nk in normalized:
            raise ValueError(f"duplicate MPAK path: {nk!r}")
        normalized[nk] = bytes(v)

    if len(normalized) > MAX_ENTRIES:
        raise ValueError(f"too many MPAK entries: {len(normalized)}")

    # Strictly UTF-8 byte-order sort (matches C memcmp and Rust BTreeMap<String, _>)
    sorted_keys = sorted(normalized.keys(), key=lambda s: s.encode("utf-8"))

    body = bytearray()
    toc = bytearray()
    data_offset = HEADER.size
    total_raw_size = 0

    for name in sorted_keys:
        raw = normalized[name]
        if len(raw) > MAX_ENTRY_RAW_SIZE:
            raise ValueError(f"entry exceeds 64 MiB limit: {name!r}")
        total_raw_size += len(raw)
        if total_raw_size > MAX_TOTAL_RAW_SIZE:
            raise ValueError("MPAK total raw size exceeds 256 MiB limit")
        method = METHOD_RAW
        stored = raw
        if compress and raw and compression != "none":
            if compression == "zstd":
                try:
                    comp = _zstd_compress(raw, 3)
                except RuntimeError:
                    if fallback_zlib:
                        compression_for_entry = "zlib"
                    else:
                        raise
                else:
                    compression_for_entry = "zstd"
            else:
                compression_for_entry = "zlib"
            if compression_for_entry == "zstd":
                if len(comp) < len(raw):
                    method = METHOD_ZSTD
                    stored = comp
            else:
                comp = zlib.compress(raw, 6)
                if len(comp) < len(raw):
                    method = METHOD_ZLIB
                    stored = comp
        crc = zlib.crc32(raw) & 0xFFFFFFFF
        nb = name.encode("utf-8")
        if data_offset + len(stored) > 0xFFFFFFFF:
            raise ValueError("MPAK exceeds 4 GiB")
        toc += TOC.pack(len(nb), method, _kind(name), data_offset, len(stored), len(raw), crc) + nb
        body += stored
        data_offset += len(stored)

    toc_offset = HEADER.size + len(body)
    toc_size = len(toc)
    if toc_offset + toc_size > 0xFFFFFFFF:
        raise ValueError("MPAK exceeds 4 GiB")

    header = HEADER.pack(MAGIC, VERSION, 0, len(sorted_keys), toc_offset, toc_size)
    blob = bytes(header + body + toc)
    if output is not None:
        out_path = Path(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(blob)
    return blob


def build_mpak(
    source_dir: str | os.PathLike[str],
    output: str | os.PathLike[str] | None = None,
    *,
    optimize: int = 0,
    compress: bool = True,
    compression: str = "zlib",
    fallback_zlib: bool = False,
    include_source: bool = False,
    compile_py: bool = True,
    exclude_files: Optional[Iterable[str]] = None,
) -> bytes:
    """Compile and package a source directory into deterministic MPAK v1 bytes."""
    root = Path(source_dir)
    excl = {s.lower() for s in (exclude_files or ())}
    files: dict[str, bytes] = {}
    pyd_meta: dict[str, bytes] = {}

    for path in sorted((p for p in root.rglob("*") if p.is_file()), key=lambda p: p.relative_to(root).as_posix()):
        rel_parts = path.relative_to(root).parts
        if any(part in _IGNORED_DIRS for part in rel_parts):
            continue
        if path.name in _IGNORED_FILES:
            continue
        if len(rel_parts) == 1 and path.name.lower() in excl:
            continue
        rel = validate_mpak_path(path.relative_to(root).as_posix())
        low = rel.lower()
        if low.endswith(".pyo"):
            continue
        if low.endswith(".py"):
            if compile_py:
                files[rel[:-3] + ".pyc"] = _pyc_bytes(path, rel, optimize)
            if include_source or not compile_py:
                files[rel] = path.read_bytes()
        elif low.endswith(".pyd"):
            raw_pyd = path.read_bytes()
            full_sha = hashlib.sha256(raw_pyd).hexdigest()
            digest = full_sha[:8]
            target = f"pyd_{digest}/{path.name}"
            files[target] = raw_pyd
            mod_name = rel[:-4].replace("/", ".")
            meta_obj = {
                "module": mod_name,
                "sha256": full_sha,
                "source": rel,
                "target": target,
            }
            pyd_meta[target + ".meta.json"] = json.dumps(
                meta_obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        else:
            files[rel] = path.read_bytes()

    files.update(pyd_meta)
    return build_mpak_from_mapping(
        files, output=output, compress=compress, compression=compression, fallback_zlib=fallback_zlib
    )


pack = build_mpak


def parse_mpak(data: bytes | bytearray | memoryview, *, verify_crc: bool = True) -> dict[str, bytes]:
    """Parse and strictly verify an MPAK v1 archive buffer."""
    b = bytes(data)
    if len(b) < HEADER.size:
        raise ValueError("truncated MPAK header")
    magic, version, flags, count, toc_offset, toc_size = HEADER.unpack_from(b)
    if magic != MAGIC or version != VERSION or flags != 0:
        raise ValueError("invalid MPAK header")
    if count > MAX_ENTRIES:
        raise ValueError("MPAK entry count exceeds limit")
    if toc_offset < HEADER.size or toc_offset > len(b) or toc_size > len(b) - toc_offset:
        raise ValueError("invalid TOC bounds")

    pos = toc_offset
    end = toc_offset + toc_size
    out: dict[str, bytes] = {}
    total_raw = 0
    for _ in range(count):
        if end - pos < TOC.size:
            raise ValueError("truncated TOC entry")
        plen, method, kind, off, csz, rsz, crc = TOC.unpack_from(b, pos)
        pos += TOC.size
        if plen == 0 or plen > MAX_PATH_LEN or end - pos < plen:
            raise ValueError("truncated or invalid path length")
        name = validate_mpak_path(b[pos : pos + plen].decode("utf-8"))
        pos += plen
        if name in out:
            raise ValueError(f"duplicate MPAK path: {name!r}")
        if method not in (METHOD_RAW, METHOD_ZLIB, METHOD_ZSTD) or kind > 3:
            raise ValueError("invalid MPAK method or kind")
        if off < HEADER.size or off > toc_offset or csz > toc_offset - off:
            raise ValueError("invalid entry payload bounds")
        if method == METHOD_RAW and csz != rsz:
            raise ValueError("RAW entry size mismatch")
        if rsz > MAX_ENTRY_RAW_SIZE:
            raise ValueError(f"entry exceeds 64 MiB limit: {name!r}")
        total_raw += rsz
        if total_raw > MAX_TOTAL_RAW_SIZE:
            raise ValueError("MPAK total raw size exceeds 256 MiB limit")
        chunk = b[off : off + csz]
        if method == METHOD_ZLIB:
            dec = zlib.decompressobj()
            raw = dec.decompress(chunk, rsz + 1)
            if not dec.eof or dec.unconsumed_tail or len(raw) != rsz:
                raise ValueError(f"zlib size mismatch for {name!r}")
        elif method == METHOD_ZSTD:
            raw = _zstd_decompress_bounded(chunk, rsz)
        else:
            raw = chunk
        if len(raw) != rsz:
            raise ValueError(f"size mismatch for {name!r}")
        if verify_crc and (zlib.crc32(raw) & 0xFFFFFFFF) != crc:
            raise ValueError(f"CRC mismatch: {name!r}")
        out[name] = raw

    if pos != end:
        raise ValueError("TOC size mismatch")
    return out


def read_mpak(path: str | os.PathLike[str]) -> dict[str, bytes]:
    return parse_mpak(Path(path).read_bytes())


__all__ = [
    "build_mpak",
    "build_mpak_from_mapping",
    "pack",
    "parse_mpak",
    "read_mpak",
    "validate_mpak_path",
    "MAGIC",
    "VERSION",
    "METHOD_RAW",
    "METHOD_ZLIB",
    "METHOD_ZSTD",
    "_zstd_compress",
    "_zstd_decompress_bounded",
]
