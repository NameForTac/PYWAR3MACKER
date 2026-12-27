"""Zero-LGPL PEP 451 / TraversableResources / pyd_<sha8> / PyCapsule importer for MPAK v1."""

from __future__ import annotations

import ctypes
import hashlib
import importlib.abc
import importlib.machinery
import importlib.util
import io
import json
import marshal
import os
import sys
import tempfile
import re
import shutil
from importlib.resources.abc import ResourceReader, Traversable
from pathlib import Path
from typing import Any, Iterator, Optional

from .mpak_builder import parse_mpak, validate_mpak_path


class MmrMpakTraversable(Traversable):
    def __init__(self, entries: dict[str, bytes], path: str = "") -> None:
        self._entries = entries
        raw_path = str(path)
        if raw_path in ("", "/"):
            self._path = ""
        else:
            self._path = validate_mpak_path(raw_path)

    @property
    def name(self) -> str:
        return self._path.rsplit("/", 1)[-1] if self._path else ""

    def _full(self, name: str = "") -> str:
        child = str(name)
        if child in ("", "/"):
            candidate = self._path
        else:
            candidate = "/".join(x for x in (self._path, child) if x)
        return validate_mpak_path(candidate) if candidate else ""

    def iterdir(self) -> Iterator["MmrMpakTraversable"]:
        prefix = self._path + "/" if self._path else ""
        seen: set[str] = set()
        for key in sorted(self._entries, key=lambda item: item.encode("utf-8")):
            if not key.startswith(prefix):
                continue
            rest = key[len(prefix) :]
            head = rest.split("/", 1)[0]
            if head and head not in seen:
                seen.add(head)
                yield MmrMpakTraversable(self._entries, f"{prefix}{head}" if prefix else head)

    def is_dir(self) -> bool:
        if not self._path:
            return True
        prefix = self._path + "/"
        return any(k.startswith(prefix) for k in self._entries)

    def is_file(self) -> bool:
        return self._path in self._entries

    def open(self, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if not self.is_file():
            raise FileNotFoundError(self._path)
        data = self._entries[self._path]
        if "b" in mode:
            return io.BytesIO(data)
        encoding = kwargs.get("encoding") or "utf-8"
        errors = kwargs.get("errors") or "strict"
        return io.StringIO(data.decode(encoding, errors))

    def read_bytes(self) -> bytes:
        if not self.is_file():
            raise FileNotFoundError(self._path)
        return self._entries[self._path]

    def read_text(self, encoding: str = "utf-8", errors: str = "strict") -> str:
        return self.read_bytes().decode(encoding, errors)

    def joinpath(self, *desc: Any) -> "MmrMpakTraversable":
        cur = self
        for d in desc:
            cur = MmrMpakTraversable(self._entries, cur._full(str(d)))
        return cur

    def __truediv__(self, child: Any) -> "MmrMpakTraversable":
        return self.joinpath(child)


class MmrMpakResourceReader(ResourceReader):
    def __init__(self, entries: dict[str, bytes], package: str) -> None:
        self.root = MmrMpakTraversable(entries, package.replace(".", "/"))

    def files(self) -> MmrMpakTraversable:
        return self.root

    def open_resource(self, resource: str) -> Any:
        return self.root.joinpath(resource).open("rb")

    def resource_path(self, resource: str) -> str:
        raise FileNotFoundError(resource)

    def is_resource(self, name: str) -> bool:
        return self.root.joinpath(name).is_file()

    def contents(self) -> Iterator[str]:
        return (x.name for x in self.root.iterdir())


class MmrMpakLoader(importlib.abc.InspectLoader):
    def __init__(self, finder: "MmrMpakFinder", fullname: str, path: str, is_package: bool) -> None:
        self.finder = finder
        self.fullname = fullname
        self.path = path
        self._is_package = is_package

    def create_module(self, spec: Any) -> None:
        return None

    def exec_module(self, module: Any) -> None:
        module.__file__ = f"<mpak>/{self.path}" if self.path else f"<mpak>/{self.fullname.replace('.', '/')}"
        if self._is_package:
            pkg_rel = self.fullname.replace(".", "/")
            module.__path__ = [f"<mpak>/{pkg_rel}"]
            module.__package__ = self.fullname
        if not self.path:
            # Resource-only / namespace package (e.g. ui_layouts/)
            return
        code = self.get_code(self.fullname)
        if code is not None:
            exec(code, module.__dict__)

    def get_filename(self, fullname: str) -> str:
        return f"<mpak>/{self.path}" if self.path else f"<mpak>/{fullname.replace('.', '/')}"

    def get_source(self, fullname: str) -> Optional[str]:
        if not self.path:
            return None
        p = self.path[:-4] + ".py" if self.path.endswith(".pyc") else self.path
        raw = self.finder.entries.get(p)
        return raw.decode("utf-8") if raw is not None else None

    def is_package(self, fullname: str) -> bool:
        return self._is_package

    def get_code(self, fullname: str) -> Any:
        if not self.path:
            return compile("", self.get_filename(fullname), "exec")
        data = self.finder.entries.get(self.path)
        if data is None:
            raise ImportError(f"MPAK entry missing: {self.path}")
        if self.path.endswith(".pyc"):
            if len(data) < 16:
                raise ImportError(f"Truncated .pyc header: {self.path}")
            if data[:4] != importlib.util.MAGIC_NUMBER:
                raise ImportError(f"bytecode version mismatch for {self.path}")
            return marshal.loads(data[16:])
        if self.path.endswith(".py"):
            return compile(data.decode("utf-8"), self.get_filename(fullname), "exec")
        return compile("", self.get_filename(fullname), "exec")

    def get_resource_reader(self, fullname: str) -> Optional[MmrMpakResourceReader]:
        return MmrMpakResourceReader(self.finder.entries, fullname) if self._is_package else None


def _extract_atomic_bytes_once(dst: Path, data: bytes) -> Path:
    """Content-addressed immutable atomic write verified by SHA-256: safe under dual-instance War3 processes."""
    import hashlib

    want_sha = hashlib.sha256(data).digest()
    if dst.is_file() and dst.stat().st_size == len(data):
        try:
            if hashlib.sha256(dst.read_bytes()).digest() == want_sha:
                return dst
        except OSError:
            pass
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f"{dst.name}.tmp.{os.getpid()}")
    try:
        tmp.write_bytes(data)
        try:
            os.replace(tmp, dst)
        except OSError:
            if dst.is_file() and dst.stat().st_size == len(data):
                try:
                    if hashlib.sha256(dst.read_bytes()).digest() == want_sha:
                        return dst
                except OSError:
                    pass
            raise
        return dst
    finally:
        if tmp.is_file():
            try:
                tmp.unlink()
            except OSError:
                pass


class MmrMpakFinder(importlib.abc.MetaPathFinder):
    def __init__(
        self,
        mpak: bytes | bytearray | memoryview | str | os.PathLike[str],
        pyd_cache_dir: Optional[str | os.PathLike[str]] = None,
    ) -> None:
        if isinstance(mpak, (str, os.PathLike)):
            self.entries = parse_mpak(Path(mpak).read_bytes())
        else:
            self.entries = parse_mpak(mpak)
        self._pyd_cache_dir = Path(pyd_cache_dir) if pyd_cache_dir is not None else None
        self._pyd_index: dict[str, str] = {}
        self._dir_prefixes: frozenset[str] = frozenset()
        self._build_pyd_index()

    def _build_pyd_index(self) -> None:
        for key in sorted(self.entries, key=lambda item: item.encode("utf-8")):
            if key.startswith("pyd_") and key.endswith(".pyd.meta.json"):
                try:
                    meta = json.loads(self.entries[key].decode("utf-8"))
                    mod = re.sub(r"\.cp\d+t?-[\w-]+$", "", str(meta.get("module") or "").strip(), flags=re.I)
                    expected_target = key[:-10]
                    target = str(meta.get("target") or expected_target).strip()
                    expected_prefix = key.split("/", 1)[0]
                    meta_sha = str(meta.get("sha256") or "").strip().lower()
                    target_sha = hashlib.sha256(self.entries[target]).hexdigest() if target in self.entries else ""
                    if (
                        mod
                        and target == expected_target
                        and target in self.entries
                        and re.fullmatch(r"pyd_[0-9a-f]{8}", expected_prefix, flags=re.I)
                        and re.fullmatch(r"[0-9a-f]{64}", meta_sha)
                        and target_sha == meta_sha
                        and expected_prefix == f"pyd_{meta_sha[:8]}"
                    ):
                        self._pyd_index[mod] = target
                except Exception:
                    continue
        for key in sorted(self.entries, key=lambda item: item.encode("utf-8")):
            if key.startswith("pyd_") and key.endswith(".pyd"):
                prefix, _, filename = key.partition("/")
                if not re.fullmatch(r"pyd_[0-9a-f]{8}", prefix, flags=re.I):
                    continue
                digest = hashlib.sha256(self.entries[key]).hexdigest()
                if prefix.lower() != f"pyd_{digest[:8]}":
                    continue
                stem = re.sub(r"\.cp\d+t?-[\w-]+$", "", Path(filename).name[:-4], flags=re.I)
                self._pyd_index.setdefault(stem, key)
        prefixes = set()
        for key in self.entries:
            parts = key.split("/")[:-1]
            for i in range(1, len(parts) + 1):
                prefixes.add(".".join(parts[:i]))
        self._dir_prefixes = frozenset(prefixes)

    def resolve_pyd_path(self, fullname: str) -> Optional[Path]:
        target = self._pyd_index.get(fullname)
        if target is None:
            return None
        validate_mpak_path(target)
        cache_root = self._pyd_cache_dir or (Path(tempfile.gettempdir()) / "War3PyRuntime" / "pyd_cache")
        dst = cache_root / target
        return _extract_atomic_bytes_once(dst, self.entries[target])

    def find_spec(self, fullname: str, path: Any = None, target: Any = None) -> Any:
        rel = fullname.replace(".", "/")
        for candidate, pkg in (
            (rel + "/__init__.pyc", True),
            (rel + "/__init__.py", True),
            (rel + ".pyc", False),
            (rel + ".py", False),
        ):
            if candidate in self.entries:
                loader = MmrMpakLoader(self, fullname, candidate, pkg)
                return importlib.util.spec_from_loader(fullname, loader, is_package=pkg)

        if fullname in self._pyd_index:
            pyd_path = self.resolve_pyd_path(fullname)
            if pyd_path is not None:
                ext_loader = importlib.machinery.ExtensionFileLoader(fullname, str(pyd_path))
                return importlib.util.spec_from_file_location(fullname, str(pyd_path), loader=ext_loader)

        if fullname in self._dir_prefixes or any(m.startswith(fullname + ".") for m in self._pyd_index):
            loader = MmrMpakLoader(self, fullname, "", True)
            return importlib.util.spec_from_loader(fullname, loader, is_package=True)
        return None

    def uninstall(self) -> None:
        while self in sys.meta_path:
            sys.meta_path.remove(self)
        if self._pyd_cache_dir is not None:
            shutil.rmtree(self._pyd_cache_dir, ignore_errors=True)
        self.entries.clear()
        self._pyd_index.clear()


_capsules: dict[str, Any] = {}
_capsule_names: list[bytes] = []


def export_pycapsule_table(entries: dict[str, int]) -> dict[str, Any]:
    """Export named native C pointers as PEP-compliant PyCapsule objects for Cython cimports."""
    table: dict[str, Any] = {}
    api = ctypes.pythonapi
    api.PyCapsule_New.restype = ctypes.py_object
    api.PyCapsule_New.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
    for name, ptr in entries.items():
        value = int(ptr)
        max_pointer = (1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1
        if value <= 0 or value > max_pointer:
            raise ValueError(f"PyCapsule pointer for {name!r} must be non-null")
        # Keep the encoded C-string alive for the lifetime of the capsule.
        cname = name.encode("utf-8")
        _capsule_names.append(cname)
        table[name] = api.PyCapsule_New(ctypes.c_void_p(value), cname, None)
    _capsules.update(table)
    return table


__all__ = [
    "MmrMpakTraversable",
    "MmrMpakResourceReader",
    "MmrMpakLoader",
    "MmrMpakFinder",
    "export_pycapsule_table",
]
