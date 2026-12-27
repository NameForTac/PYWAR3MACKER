"""Pure-Python bridge for the Studio v2.0 asset override workflow.

The module deliberately contains no Qt or third-party imports.  It owns the
JSON schema and process lifecycle so a headless Studio client can use the same
validation rules as the Qt editor.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path, PureWindowsPath
from typing import Any, Callable, Dict, Iterable, List, Mapping, MutableMapping, Optional, Sequence


RAWCODE_RE = re.compile(r"^[A-Za-z0-9_]{4}$", re.ASCII)
SCHEMA_VERSION = 2
OVERRIDE_CATEGORIES = ("units", "doodads", "terrain_tiles", "biomes")
NUMERIC_RANGES = {
    "roughness": (0.04, 1.0),
    "metallic": (0.0, 1.0),
    "scale": (0.01, 100.0),
}
TELEMETRY_FIELDS = ("fps", "gpu_pass_us", "vram_bytes", "gbuffer_4mrt_active")


def _clamp_number(name: str, value: Any) -> float:
    """Return a finite, bounded number for one of the material fields."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    low, high = NUMERIC_RANGES[name]
    return min(high, max(low, number))


def validate_rawcode(rawcode: Any) -> str:
    """Validate a War3 four-character rawcode and preserve its case."""

    if not isinstance(rawcode, str) or RAWCODE_RE.fullmatch(rawcode) is None:
        raise ValueError("rawcode must contain exactly four ASCII letters, digits, or underscores")
    return rawcode


def _path_has_parent_component(value: str) -> bool:
    return any(part == ".." for part in re.split(r"[\\/]", value))


def _confine_asset_path(value: Any, asset_root: Path) -> str:
    """Validate and normalize an asset path relative to ``asset_root``.

    Windows drive paths and UNC paths are checked explicitly even when this
    code is imported by a non-Windows Python process.  Symlink escapes are
    rejected by resolving both the root and candidate before comparison.
    """

    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError("asset path must be a non-empty string without NUL bytes")
    if _path_has_parent_component(value):
        raise ValueError("asset path traversal is not allowed")
    if value.startswith(("\\\\", "//")):
        raise ValueError("UNC asset paths are not allowed")
    windows_path = PureWindowsPath(value)
    if windows_path.drive:
        # A Windows drive path cannot be interpreted portably by the bridge.
        # Requiring asset-relative paths also prevents a drive-qualified path
        # from being mistaken for a relative POSIX path on another host.
        raise ValueError("drive-qualified asset paths are not allowed")

    root = asset_root.expanduser().resolve()
    candidate_input = Path(value)
    if candidate_input.is_absolute() or windows_path.is_absolute():
        candidate = candidate_input.resolve()
    else:
        candidate = (root / Path(*re.split(r"[\\/]", value))).resolve()
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("asset path escapes the configured asset root") from exc
    return relative.as_posix()


class AssetOverrideModel:
    """Validated in-memory representation of ``asset_override.json`` v2."""

    SCHEMA_VERSION = SCHEMA_VERSION
    CATEGORIES = OVERRIDE_CATEGORIES
    NUMERIC_RANGES = NUMERIC_RANGES

    def __init__(
        self,
        path: os.PathLike[str] | str,
        asset_root: os.PathLike[str] | str | None = None,
        data: Mapping[str, Any] | None = None,
        on_hot_reload: Callable[[Path], Any] | None = None,
    ) -> None:
        self.path = Path(path)
        self.asset_root = Path(asset_root) if asset_root is not None else self.path.parent
        self.on_hot_reload = on_hot_reload
        self.data: Dict[str, Any] = self.empty_data()
        self.last_error: Optional[str] = None
        self.dirty = False
        if data is not None:
            self.data = self.validate(data)

    @classmethod
    def empty_data(cls) -> Dict[str, Any]:
        return {"version": cls.SCHEMA_VERSION, **{category: {} for category in cls.CATEGORIES}}

    @property
    def overrides(self) -> Dict[str, Any]:
        return self.data

    @property
    def schema_version(self) -> int:
        return self.SCHEMA_VERSION

    @classmethod
    def _category_is_rawcode_map(cls, category: str) -> bool:
        return category in {"units", "doodads", "terrain_tiles"}

    @classmethod
    def _validate_entry(cls, category: str, key: Any, entry: Any, asset_root: Path) -> Dict[str, Any]:
        if not isinstance(entry, Mapping):
            raise ValueError(f"{category}.{key!s} must be an object")
        clean = dict(entry)
        if "path" in clean:
            clean["path"] = _confine_asset_path(clean["path"], asset_root)
        elif category != "biomes":
            raise ValueError(f"{category}.{key!s} requires an asset path")
        for name in NUMERIC_RANGES:
            if name in clean:
                clean[name] = _clamp_number(name, clean[name])
        if "z_offset" in clean:
            if isinstance(clean["z_offset"], bool) or not isinstance(clean["z_offset"], (int, float)):
                raise ValueError(f"{category}.{key!s}.z_offset must be a finite number")
            clean["z_offset"] = float(clean["z_offset"])
            if not math.isfinite(clean["z_offset"]):
                raise ValueError(f"{category}.{key!s}.z_offset must be finite")
        if "emissive_boost" in clean:
            if isinstance(clean["emissive_boost"], bool) or not isinstance(clean["emissive_boost"], (int, float)):
                raise ValueError(f"{category}.{key!s}.emissive_boost must be a finite number")
            emissive_boost = float(clean["emissive_boost"])
            if not math.isfinite(emissive_boost):
                raise ValueError(f"{category}.{key!s}.emissive_boost must be finite")
            clean["emissive_boost"] = max(0.0, min(100.0, emissive_boost))
        for boolean_name in ("shadow_cast", "cast_shadow", "enabled"):
            if boolean_name in clean and not isinstance(clean[boolean_name], bool):
                raise ValueError(f"{category}.{key!s}.{boolean_name} must be a boolean")
        return clean

    def validate(self, data: Mapping[str, Any]) -> Dict[str, Any]:
        if not isinstance(data, Mapping):
            raise ValueError("asset override document must be an object")
        version = data.get("version", data.get("schema_version"))
        if version != self.SCHEMA_VERSION:
            raise ValueError(f"asset override version must be {self.SCHEMA_VERSION}")
        clean: Dict[str, Any] = {"version": self.SCHEMA_VERSION}
        for category in self.CATEGORIES:
            raw = data.get(category, {})
            if not isinstance(raw, Mapping):
                raise ValueError(f"{category} must be an object")
            category_clean: Dict[str, Any] = {}
            for key, entry in raw.items():
                if self._category_is_rawcode_map(category):
                    validate_rawcode(key)
                elif not isinstance(key, str) or not key.strip() or "\x00" in key:
                    raise ValueError(f"{category} keys must be non-empty strings")
                category_clean[str(key)] = self._validate_entry(category, key, entry, self.asset_root)
            clean[category] = category_clean
        # Preserve explicitly supplied, JSON-safe metadata without allowing a
        # second version field to change the schema contract.
        for key, value in data.items():
            if key not in clean and key not in {"schema_version"}:
                try:
                    json.dumps(value, allow_nan=False)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"metadata field {key!r} is not JSON-safe") from exc
                clean[key] = value
        return clean

    def load(self, path: os.PathLike[str] | str | None = None) -> Dict[str, Any]:
        if path is not None:
            self.path = Path(path)
            if self.asset_root == self.path.parent or self.asset_root is None:
                self.asset_root = self.path.parent
        with self.path.open("r", encoding="utf-8") as handle:
            try:
                raw = json.load(handle)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise ValueError(f"invalid asset override JSON: {exc}") from exc
        self.data = self.validate(raw)
        self.dirty = False
        self.last_error = None
        return self.data

    @classmethod
    def from_file(
        cls,
        path: os.PathLike[str] | str,
        asset_root: os.PathLike[str] | str | None = None,
        on_hot_reload: Callable[[Path], Any] | None = None,
    ) -> "AssetOverrideModel":
        model = cls(path, asset_root=asset_root, on_hot_reload=on_hot_reload)
        model.load()
        return model

    def save(self, path: os.PathLike[str] | str | None = None) -> Path:
        destination = Path(path) if path is not None else self.path
        clean = self.validate(self.data)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", dir=destination.parent,
                prefix=f".{destination.name}.", suffix=".tmp", delete=False,
            ) as handle:
                temporary = Path(handle.name)
                json.dump(clean, handle, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, destination)
        except Exception:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        self.path = destination
        self.data = clean
        self.dirty = False
        self.last_error = None
        if callable(self.on_hot_reload):
            try:
                self.on_hot_reload(destination)
            except Exception:
                # Persistence succeeded.  A watcher callback must not make a
                # successful save appear to have failed.
                pass
        return destination

    validate_schema = validate
    load_file = load
    save_file = save
    atomic_save = save

    def set_override(self, category: str, rawcode: str, override: Mapping[str, Any]) -> Dict[str, Any]:
        if category not in self.CATEGORIES:
            raise ValueError(f"unknown override category: {category}")
        if self._category_is_rawcode_map(category):
            validate_rawcode(rawcode)
        elif not isinstance(rawcode, str) or not rawcode.strip():
            raise ValueError("biome name must be a non-empty string")
        clean = self._validate_entry(category, rawcode, override, self.asset_root)
        self.data.setdefault(category, {})[rawcode] = clean
        self.dirty = True
        return clean

    def remove_override(self, category: str, key: str) -> bool:
        if category not in self.CATEGORIES:
            raise ValueError(f"unknown override category: {category}")
        removed = self.data.setdefault(category, {}).pop(key, None) is not None
        self.dirty |= removed
        return removed

    def iter_overrides(self, categories: Iterable[str] | None = None) -> Iterable[tuple[str, str, Dict[str, Any]]]:
        for category in categories or self.CATEGORIES:
            for key, value in self.data.get(category, {}).items():
                yield category, key, value


class RendererX64Controller:
    """Safe subprocess controller for ``mmr_renderer_64.exe``."""

    def __init__(
        self,
        renderer_path: os.PathLike[str] | str | None = None,
        search_roots: Sequence[os.PathLike[str] | str] | None = None,
        telemetry_callback: Callable[[Dict[str, Any]], Any] | None = None,
    ) -> None:
        self.renderer_path = Path(renderer_path) if renderer_path is not None else None
        self.search_roots = [Path(root) for root in (search_roots or ())]
        self.telemetry_callback = telemetry_callback
        self.process: Optional[subprocess.Popen[str]] = None
        self._reader_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self.telemetry: Dict[str, Any] = {}
        self.telemetry_history: List[Dict[str, Any]] = []
        self._lock = threading.RLock()

    @staticmethod
    def _path_arg(value: os.PathLike[str] | str, name: str) -> str:
        if value is None:
            raise ValueError(f"{name} is required")
        text = os.fspath(value)
        if not text or "\x00" in text:
            raise ValueError(f"{name} must be a valid path")
        return text

    def locate_renderer(self) -> Path:
        candidates: List[Path] = []
        if self.renderer_path is not None:
            candidates.append(self.renderer_path)
        for root in self.search_roots:
            candidates.extend((root / "mmr_renderer_64.exe", root / "renderer_x64" / "mmr_renderer_64.exe"))
        module_root = Path(__file__).resolve().parents[2]
        candidates.extend((Path.cwd() / "mmr_renderer_64.exe", module_root / "mmr_renderer_64.exe", module_root / "renderer_x64" / "mmr_renderer_64.exe"))
        found = shutil.which("mmr_renderer_64.exe")
        if found:
            candidates.append(Path(found))
        for candidate in candidates:
            try:
                resolved = candidate.expanduser().resolve()
            except OSError:
                continue
            if resolved.is_file() and resolved.name.lower() == "mmr_renderer_64.exe":
                self.renderer_path = resolved
                return resolved
        raise FileNotFoundError("mmr_renderer_64.exe was not found")

    def _executable(self) -> str:
        return str(self.locate_renderer())

    def build_standalone_command(
        self,
        biome: str,
        out_png: os.PathLike[str] | str,
        diag_dir: os.PathLike[str] | str,
        override_json: os.PathLike[str] | str,
    ) -> List[str]:
        if not isinstance(biome, str) or not biome.strip() or "\x00" in biome:
            raise ValueError("biome must be a non-empty string")
        return [
            self._executable(), "--standalone", "--biome", biome,
            "--out-png", self._path_arg(out_png, "out_png"),
            "--diag-dir", self._path_arg(diag_dir, "diag_dir"),
            "--override-json", self._path_arg(override_json, "override_json"),
        ]

    build_preview_command = build_standalone_command
    build_standalone_preview_command = build_standalone_command

    def build_attach_command(self, attach_pid: int | str) -> List[str]:
        if isinstance(attach_pid, bool):
            raise ValueError("attach_pid must be a positive process id")
        try:
            pid = int(attach_pid)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("attach_pid must be a positive process id") from exc
        if pid <= 0:
            raise ValueError("attach_pid must be a positive process id")
        return [self._executable(), "--attach-pid", str(pid)]

    def _start(self, command: Sequence[str]) -> subprocess.Popen[str]:
        self.stop()
        self._stop_event.clear()
        process = subprocess.Popen(
            list(command), shell=False, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", bufsize=1,
        )
        with self._lock:
            self.process = process
        self._reader_thread = threading.Thread(target=self._read_output, args=(process,), daemon=True)
        self._reader_thread.start()
        return process

    def start_standalone_preview(self, biome: str, out_png: os.PathLike[str] | str, diag_dir: os.PathLike[str] | str, override_json: os.PathLike[str] | str) -> subprocess.Popen[str]:
        return self._start(self.build_standalone_command(biome, out_png, diag_dir, override_json))

    start_preview = start_standalone_preview

    def attach(self, attach_pid: int | str) -> subprocess.Popen[str]:
        return self._start(self.build_attach_command(attach_pid))

    start_attach = attach

    @staticmethod
    def parse_telemetry(payload: Any) -> Optional[Dict[str, Any]]:
        if isinstance(payload, bytes):
            payload = payload.decode("utf-8", "replace")
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except (TypeError, ValueError, json.JSONDecodeError):
                return None
        if not isinstance(payload, Mapping):
            return None
        source: Mapping[str, Any] = payload
        nested = payload.get("telemetry")
        if isinstance(nested, Mapping):
            source = nested
        clean: Dict[str, Any] = {}
        for field in ("fps", "gpu_pass_us", "vram_bytes"):
            if field not in source:
                continue
            value = source[field]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            number = float(value)
            if not math.isfinite(number) or number < 0:
                continue
            clean[field] = int(number) if field == "vram_bytes" and number.is_integer() else number
        if "gbuffer_4mrt_active" in source:
            value = source["gbuffer_4mrt_active"]
            if isinstance(value, bool):
                clean["gbuffer_4mrt_active"] = value
            elif isinstance(value, (int, float)) and math.isfinite(float(value)):
                clean["gbuffer_4mrt_active"] = bool(value)
            elif isinstance(value, str) and value.strip().lower() in {"true", "1", "yes", "on", "active"}:
                clean["gbuffer_4mrt_active"] = True
            elif isinstance(value, str) and value.strip().lower() in {"false", "0", "no", "off", "inactive"}:
                clean["gbuffer_4mrt_active"] = False
        return clean or None

    parse_telemetry_json = parse_telemetry

    def _record_telemetry(self, payload: Any) -> None:
        parsed = self.parse_telemetry(payload)
        if not parsed:
            return
        with self._lock:
            self.telemetry = dict(parsed)
            self.telemetry_history.append(dict(parsed))
        if callable(self.telemetry_callback):
            try:
                self.telemetry_callback(dict(parsed))
            except Exception:
                pass

    def _read_output(self, process: subprocess.Popen[str]) -> None:
        stdout = process.stdout
        if stdout is None:
            return
        try:
            for line in stdout:
                if self._stop_event.is_set():
                    break
                if len(line) <= 1024 * 1024:
                    self._record_telemetry(line)
        except (OSError, ValueError):
            pass

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        with self._lock:
            process, self.process = self.process, None
        if process is not None:
            try:
                if process.poll() is None:
                    try:
                        if process.stdin is not None:
                            process.stdin.write("{\"command\":\"shutdown\"}\n")
                            process.stdin.flush()
                    except (OSError, TypeError, ValueError):
                        pass
                    try:
                        process.terminate()
                    except (OSError, TypeError, ValueError):
                        pass
                    try:
                        process.wait(timeout=max(0.0, float(timeout)))
                    except (subprocess.TimeoutExpired, OSError, TypeError, ValueError):
                        try:
                            process.kill()
                        except (OSError, TypeError, ValueError):
                            pass
                        try:
                            process.wait(timeout=max(0.1, float(timeout)))
                        except (subprocess.TimeoutExpired, OSError, TypeError, ValueError):
                            pass
            finally:
                for stream in (process.stdin, process.stdout, process.stderr):
                    try:
                        if stream is not None:
                            stream.close()
                    except (OSError, ValueError):
                        pass
        thread = self._reader_thread
        self._reader_thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=max(0.1, float(timeout)))

    terminate = stop
    shutdown = stop

    def __enter__(self) -> "RendererX64Controller":
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.stop()

    def __del__(self) -> None:
        try:
            self.stop(timeout=0.1)
        except Exception:
            pass


__all__ = [
    "AssetOverrideModel", "RendererX64Controller", "RAWCODE_RE", "SCHEMA_VERSION",
    "OVERRIDE_CATEGORIES", "validate_rawcode",
]
