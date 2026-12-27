"""Zero-LGPL MPAK v1 script & resource archive builder/parser (byte-compatible with C mmr_mpak & Rust w3pack).

Binary layout (little-endian):
  [0..24)                       Header: magic='MPAK', version=1, flags=0, entry_count, toc_offset, toc_size
  [24..toc_offset)              Payload bytes (concatenated raw or zlib-compressed entries)
  [toc_offset..toc_offset+size) TOC entries (<HBBIIII + UTF-8 path), strictly lexicographically sorted by path
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import marshal
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
import struct
import zlib
import importlib
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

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

_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)

_IGNORED_DIRS = {"__pycache__", ".git", ".tmp", ".pytest_cache", ".mypy_cache"}
_IGNORED_FILES = {".DS_Store", ".tmp", ".tables_manifest.json"}
ASSET_BUNDLE_BUDGET_BYTES = 16 * 1024 * 1024
_ASSET_SUFFIXES = (".pbr.png", ".lut", ".mmrfx", ".blp", ".mdx")


@dataclass(frozen=True)
class AssetBundleIntegritySummary:
    """Deterministic integrity and size information for a render asset bundle."""

    entries: tuple[str, ...]
    counts: dict[str, int]
    total_raw_bytes: int
    total_compressed_bytes: int
    compression_ratio: float
    archive_size_bytes: int
    budget_bytes: int = ASSET_BUNDLE_BUDGET_BYTES
    budget_warning: bool = False

    @property
    def entry_count(self) -> int:
        return len(self.entries)

    @property
    def total_stored_bytes(self) -> int:
        return self.total_compressed_bytes

    @property
    def over_budget(self) -> bool:
        return self.budget_warning

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["entries"] = list(self.entries)
        result["entry_count"] = self.entry_count
        result["total_stored_bytes"] = self.total_stored_bytes
        result["over_budget"] = self.over_budget
        return result

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.to_dict().get(key, default)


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
        # Windows treats these names as device paths even when an extension is
        # present.  Trailing dots/spaces are also normalized away by Win32 and
        # could therefore alias a different archive entry on extraction.
        if part != part.rstrip(". "):
            raise ValueError(f"unsafe Windows path segment: {path!r}")
        device_name = part.rstrip(". ").split(".", 1)[0].upper()
        if device_name in _WINDOWS_RESERVED_NAMES:
            raise ValueError(f"reserved Windows path segment: {path!r}")
    return path


def _asset_counts(entries: Iterable[str]) -> dict[str, int]:
    counts = {suffix: 0 for suffix in _ASSET_SUFFIXES}
    for name in entries:
        low = name.lower()
        for suffix in _ASSET_SUFFIXES:
            if low.endswith(suffix):
                counts[suffix] += 1
                break
    return counts


def _mpak_stored_sizes(blob: bytes) -> tuple[dict[str, int], int]:
    """Read stored sizes from a validated MPAK without changing parse_mpak's API."""
    if len(blob) < HEADER.size:
        raise ValueError("truncated MPAK header")
    magic, version, flags, count, toc_offset, toc_size = HEADER.unpack_from(blob)
    if magic != MAGIC or version != VERSION or flags != 0:
        raise ValueError("invalid MPAK header")
    if toc_offset < HEADER.size or toc_offset > len(blob) or toc_size > len(blob) - toc_offset:
        raise ValueError("invalid TOC bounds")
    end = toc_offset + toc_size
    if end != len(blob):
        raise ValueError("trailing bytes after MPAK TOC")
    pos = toc_offset
    sizes: dict[str, int] = {}
    for _ in range(count):
        if end - pos < TOC.size:
            raise ValueError("truncated TOC entry")
        plen, _method, _kind_value, _offset, csz, _rsz, _crc = TOC.unpack_from(blob, pos)
        pos += TOC.size
        if plen == 0 or plen > MAX_PATH_LEN or end - pos < plen:
            raise ValueError("truncated or invalid path length")
        name = validate_mpak_path(blob[pos : pos + plen].decode("utf-8"))
        pos += plen
        if name in sizes:
            raise ValueError(f"duplicate MPAK path: {name!r}")
        sizes[name] = csz
    if pos != end:
        raise ValueError("TOC size mismatch")
    return sizes, len(blob)


def summarize_asset_bundle(
    bundle: Mapping[str, bytes] | bytes | bytearray | memoryview | str | os.PathLike[str],
    *,
    archive: bytes | bytearray | memoryview | None = None,
    budget_bytes: int = ASSET_BUNDLE_BUDGET_BYTES,
) -> AssetBundleIntegritySummary:
    """Return deterministic counts and compression information for render assets.

    ``bundle`` may be a path-to-bytes mapping, an MPAK buffer, or a path to an
    MPAK file.  When a mapping is supplied, ``archive`` can provide the finished
    MPAK buffer so the stored-size ratio is reported instead of ``1.0``.
    """
    if isinstance(bundle, Mapping):
        raw_by_name: dict[str, bytes] = {}
        for name, raw in bundle.items():
            normalized = validate_mpak_path(name)
            if normalized in raw_by_name:
                raise ValueError(f"duplicate MPAK path: {normalized!r}")
            value = bytes(raw)
            if len(value) > MAX_ENTRY_RAW_SIZE:
                raise ValueError(f"entry exceeds 64 MiB limit: {normalized!r}")
            raw_by_name[normalized] = value
        entries = tuple(sorted(raw_by_name, key=lambda item: item.encode("utf-8")))
        total_raw = sum(len(raw_by_name[name]) for name in entries)
        if total_raw > MAX_TOTAL_RAW_SIZE:
            raise ValueError("MPAK total raw size exceeds 256 MiB limit")
        if archive is None:
            total_compressed = total_raw
            archive_size = total_raw
        else:
            blob = bytes(archive)
            parsed = parse_mpak(blob)
            if set(parsed) != set(raw_by_name):
                raise ValueError("archive entries do not match asset bundle mapping")
            stored_sizes, archive_size = _mpak_stored_sizes(blob)
            total_compressed = sum(stored_sizes[name] for name in entries)
    else:
        if isinstance(bundle, (str, os.PathLike)):
            blob = Path(bundle).read_bytes()
        else:
            blob = bytes(bundle)
        parsed = parse_mpak(blob)
        entries = tuple(sorted(parsed, key=lambda item: item.encode("utf-8")))
        stored_sizes, archive_size = _mpak_stored_sizes(blob)
        total_raw = sum(len(parsed[name]) for name in entries)
        total_compressed = sum(stored_sizes[name] for name in entries)

    if budget_bytes < 0:
        raise ValueError("budget_bytes must be non-negative")
    ratio = total_compressed / total_raw if total_raw else 1.0
    return AssetBundleIntegritySummary(
        entries=entries,
        counts=_asset_counts(entries),
        total_raw_bytes=total_raw,
        total_compressed_bytes=total_compressed,
        compression_ratio=ratio,
        archive_size_bytes=archive_size,
        budget_bytes=budget_bytes,
        budget_warning=archive_size > budget_bytes,
    )


def asset_bundle_integrity_summary(
    bundle: Mapping[str, bytes] | bytes | bytearray | memoryview | str | os.PathLike[str],
    *,
    archive: bytes | bytearray | memoryview | None = None,
    budget_bytes: int = ASSET_BUNDLE_BUDGET_BYTES,
) -> AssetBundleIntegritySummary:
    """Compatibility alias for :func:`summarize_asset_bundle`."""
    return summarize_asset_bundle(bundle, archive=archive, budget_bytes=budget_bytes)


summarize_mpak = summarize_asset_bundle


_BATCH_COMPILER = """
import importlib.util, json, marshal, sys
from pathlib import Path
directory, optimize, sources = json.loads(sys.stdin.buffer.read())
for i, (source, name) in enumerate(sources):
    code = compile(Path(source).read_bytes(), '<mpak>/' + name, 'exec',
                   dont_inherit=True, optimize=optimize)
    (Path(directory) / str(i)).write_bytes(importlib.util.MAGIC_NUMBER + bytes(12) + marshal.dumps(code))
"""


def _compile_sources(sources: dict[str, Path], optimize: int, target_python: Path | None):
    if not sources:
        return {}
    is_frozen = bool(getattr(sys, "frozen", False))
    same_interp = target_python is None or Path(target_python).resolve() == Path(sys.executable).resolve()
    if same_interp and (os.environ.get("PYTHONHASHSEED") == "0" or is_frozen):
        return {name: _pyc_bytes(path, name, optimize) for name, path in sources.items()}
    # Always compile under PYTHONHASHSEED=0 so frozenset / dict constant order in .pyc is 100% deterministic (DS-M4 / W2-RT09-B6).
    interp = Path(sys.executable) if same_interp else Path(target_python)  # type: ignore[arg-type]
    with tempfile.TemporaryDirectory() as directory:
        request = [directory, optimize, [(str(path), name) for name, path in sources.items()]]
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = "0"
        subprocess.run(
            [str(interp), "-s", "-S", "-B", "-c", _BATCH_COMPILER],
            input=json.dumps(request).encode(),
            env=env,
            check=True,
        )
        return {name: (Path(directory) / str(i)).read_bytes() for i, name in enumerate(sources)}


def _pyc_bytes(path: Path, rel_name: str, optimize: int = 0, target_python: Path | None = None) -> bytes:
    if target_python is not None:
        return _compile_sources({rel_name: path}, optimize, target_python)[rel_name]
    code = compile(path.read_bytes(), f"<mpak>/{rel_name}", "exec", dont_inherit=True, optimize=optimize)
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


def _zstd_compress(data: bytes, level: int = 3, *, backend=None) -> bytes:
    if backend is None:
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
            get_fp = getattr(backend, "get_frame_parameters", None)
            if callable(get_fp):
                fp = get_fp(data)
                if getattr(fp, "window_size", 0) > (1 << MAX_ZSTD_WINDOW_LOG):
                    raise ValueError("zstd window size exceeds 16 MiB cap")
                csize = getattr(fp, "content_size", None)
                if isinstance(csize, int) and csize >= 0 and csize != expected_raw_size:
                    raise ValueError("zstd content size mismatch")
                dobj = zd.decompressobj()
                try:
                    raw = dobj.decompress(data, max_length=expected_raw_size + 1)
                except TypeError:
                    # Keep compatibility with older zstandard wheels while
                    # retaining the same output bound and strict frame-boundary check.
                    with zd.stream_reader(io.BytesIO(data), read_across_frames=False) as sr:
                        raw = sr.read(expected_raw_size + 1)
                    if len(raw) != expected_raw_size:
                        raise ValueError("zstd size mismatch")
                    # Re-validate exact single-frame EOF and zero trailing bytes (bounded by raw size).
                    verify_dobj = zd.decompressobj()
                    verify_raw = verify_dobj.decompress(data)
                    if (
                        len(verify_raw) != expected_raw_size
                        or not verify_dobj.eof
                        or verify_dobj.unused_data
                        or verify_dobj.unconsumed_tail
                    ):
                        raise ValueError("incomplete Zstd frame or trailing garbage")
                else:
                    if not dobj.eof or dobj.unused_data or dobj.unconsumed_tail:
                        raise ValueError("incomplete Zstd frame or trailing garbage")
            else:
                # Older zstandard wheels do not expose frame parameters. Keep
                # this fallback bounded as well.
                with zd.stream_reader(io.BytesIO(data), read_across_frames=False) as sr:
                    raw = sr.read(expected_raw_size + 1)
                if len(raw) != expected_raw_size:
                    raise ValueError("zstd size mismatch")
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
    if compression == "raw":
        compression = "none"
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

    body = bytearray(HEADER.size)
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

    backend = _zstd_backend() if compress and compression == "zstd" and total_raw_size else None
    if compress and compression == "zstd" and total_raw_size and backend is None and not fallback_zlib:
        raise RuntimeError("Zstd support requires Python 3.14 compression.zstd or the zstandard package")

    def encode(name):
        raw = normalized[name]
        if compress and raw and compression != "none":
            comp = _zstd_compress(raw, backend=backend) if backend else zlib.compress(raw, 6)
            if len(comp) < len(raw):
                return (METHOD_ZSTD if backend else METHOD_ZLIB), comp
        return METHOD_RAW, raw

    if compress and compression != "none" and total_raw_size >= 1024 * 1024 and len(sorted_keys) >= 4:
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
            results = pool.map(encode, sorted_keys)
    else:
        results = map(encode, sorted_keys)
    for name, (method, stored) in zip(sorted_keys, results):
        raw = normalized[name]
        crc = zlib.crc32(raw) & 0xFFFFFFFF
        nb = name.encode("utf-8")
        if data_offset + len(stored) > 0xFFFFFFFF:
            raise ValueError("MPAK exceeds 4 GiB")
        toc += TOC.pack(len(nb), method, _kind(name), data_offset, len(stored), len(raw), crc) + nb
        body += stored
        data_offset += len(stored)

    toc_offset = len(body)
    toc_size = len(toc)
    if toc_offset + toc_size > 0xFFFFFFFF:
        raise ValueError("MPAK exceeds 4 GiB")

    HEADER.pack_into(body, 0, MAGIC, VERSION, 0, len(sorted_keys), toc_offset, toc_size)
    body += toc
    blob = bytes(body)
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
    target_python: Path | None = None,
    exclude_files: Optional[Iterable[str]] = None,
) -> bytes:
    """Compile and package a source directory into deterministic MPAK v1 bytes."""
    root = Path(source_dir)
    try:
        root_resolved = root.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"invalid MPAK source directory: {source_dir!r}") from exc
    if not root_resolved.is_dir():
        raise ValueError(f"MPAK source is not a directory: {source_dir!r}")
    excl = {s.lower() for s in (exclude_files or ())}
    files: dict[str, bytes] = {}
    pyd_meta: dict[str, bytes] = {}
    sources: dict[str, Path] = {}

    candidates = []
    for candidate in root.rglob("*"):
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise ValueError(f"broken source path: {candidate}") from exc
        try:
            resolved.relative_to(root_resolved)
        except ValueError as exc:
            raise ValueError(f"source path escapes source directory: {candidate}") from exc
        if candidate.is_file():
            candidates.append(candidate)
    for path in sorted(candidates, key=lambda p: p.relative_to(root).as_posix().encode("utf-8")):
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
                sources[rel] = path
            if include_source or not compile_py:
                files[rel] = path.read_bytes()
        elif low.endswith(".pyd"):
            raw_pyd = path.read_bytes()
            full_sha = hashlib.sha256(raw_pyd).hexdigest()
            digest = full_sha[:8]
            target = f"pyd_{digest}/{path.name}"
            files[target] = raw_pyd
            mod_name = re.sub(r"\.cp\d+t?-[\w-]+$", "", rel[:-4], flags=re.I).replace("/", ".")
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

    for name, raw in _compile_sources(sources, optimize, target_python).items():
        files[name[:-3] + ".pyc"] = raw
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
    if end != len(b):
        raise ValueError("trailing bytes after MPAK TOC")
    spans = []
    out: dict[str, bytes] = {}
    entries = []
    total_raw = 0
    previous_name_bytes: bytes | None = None
    for _ in range(count):
        if end - pos < TOC.size:
            raise ValueError("truncated TOC entry")
        plen, method, kind, off, csz, rsz, crc = TOC.unpack_from(b, pos)
        pos += TOC.size
        if plen == 0 or plen > MAX_PATH_LEN or end - pos < plen:
            raise ValueError("truncated or invalid path length")
        name = validate_mpak_path(b[pos : pos + plen].decode("utf-8"))
        pos += plen
        name_bytes = name.encode("utf-8")
        if previous_name_bytes is not None and name_bytes <= previous_name_bytes:
            raise ValueError("MPAK TOC paths are not strictly sorted")
        previous_name_bytes = name_bytes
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
        if csz:
            spans.append((off, off + csz))
        out[name] = b""
        entries.append((name, method, off, csz, rsz, crc))

    if pos != end:
        raise ValueError("TOC size mismatch")
    spans.sort()
    if any(right[0] < left[1] for left, right in zip(spans, spans[1:])):
        raise ValueError("overlapping MPAK payload spans")
    for name, method, off, csz, rsz, crc in entries:
        chunk = b[off : off + csz]
        if method == METHOD_ZLIB:
            dec = zlib.decompressobj()
            raw = dec.decompress(chunk, rsz + 1)
            if not dec.eof or dec.unconsumed_tail or dec.unused_data or len(raw) != rsz:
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

    return out


def read_mpak(path: str | os.PathLike[str]) -> dict[str, bytes]:
    return parse_mpak(Path(path).read_bytes())


__all__ = [
    "build_mpak",
    "build_mpak_from_mapping",
    "pack",
    "parse_mpak",
    "read_mpak",
    "summarize_asset_bundle",
    "asset_bundle_integrity_summary",
    "summarize_mpak",
    "AssetBundleIntegritySummary",
    "validate_mpak_path",
    "MAGIC",
    "VERSION",
    "METHOD_RAW",
    "METHOD_ZLIB",
    "METHOD_ZSTD",
    "ASSET_BUNDLE_BUDGET_BYTES",
    "_zstd_compress",
    "_zstd_decompress_bounded",
]
