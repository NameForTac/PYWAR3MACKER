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
from pathlib import Path
from typing import Iterable, Mapping, Optional

HEADER = struct.Struct("<4sIIIII")
TOC = struct.Struct("<HBBIIII")
MAGIC = b"MPAK"
VERSION = 1
MAX_ENTRIES = 65536
MAX_PATH_LEN = 512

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


def build_mpak_from_mapping(
    files: Mapping[str, bytes],
    output: str | os.PathLike[str] | None = None,
    *,
    compress: bool = True,
) -> bytes:
    """Serialize a path->raw_bytes mapping into deterministic MPAK v1 ([Header][Payload][TOC])."""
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

    for name in sorted_keys:
        raw = normalized[name]
        method = 0
        stored = raw
        if compress and raw:
            comp = zlib.compress(raw, 6)
            if len(comp) < len(raw):
                method = 1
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
    return build_mpak_from_mapping(files, output=output, compress=compress)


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
        if method not in (0, 1) or kind > 3:
            raise ValueError("invalid MPAK method or kind")
        if off < HEADER.size or off > toc_offset or csz > toc_offset - off:
            raise ValueError("invalid entry payload bounds")
        if method == 0 and csz != rsz:
            raise ValueError("RAW entry size mismatch")
        chunk = b[off : off + csz]
        if method == 1:
            if rsz > 64 * 1024 * 1024:
                raise ValueError(f"entry exceeds 64 MiB limit: {name!r}")
            dec = zlib.decompressobj()
            raw = dec.decompress(chunk, rsz + 1)
            if not dec.eof or dec.unconsumed_tail or len(raw) != rsz:
                raise ValueError(f"zlib size mismatch for {name!r}")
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
]
