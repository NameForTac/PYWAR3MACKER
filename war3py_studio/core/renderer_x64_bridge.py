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
import sys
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
MAX_TELEMETRY_FILE_BYTES = 8 * 1024 * 1024
MAX_TELEMETRY_HISTORY = 256
DIAGNOSTIC_VIEWS = ("Final", "Albedo", "WorldNormal", "Roughness", "CsmShadow", "FroxelFog")
TELEMETRY_GPU_PASS_FIELDS = (
    "csm_shadow", "terrain_gbuffer", "doodad_gbuffer", "skinned_units",
    "water_decal_gbuffer", "gtao_sscs", "clustered_lighting", "froxel_fog",
    "water_refraction_ssr", "forward_vfx", "post_process", "imgui_hud", "total_frame",
)
_UINT32_MAX = (1 << 32) - 1
_BIOME_NAME_TO_ID = {
    "fractured peaks": 0,
    "fractured_peaks": 0,
    "scosglen marsh": 1,
    "scosglen_marsh": 1,
    "dark cathedral": 2,
    "dark_cathedral": 2,
    "hawezar mire": 3,
    "hawezar_mire": 3,
    "blood abyss": 4,
    "blood_abyss": 4,
}
_TELEMETRY_NUMERIC_FIELDS = (
    "fps", "frame_ms", "vram_bytes", "quality_tier", "csm_casters", "units_rendered",
    "doodads_rendered", "lights_active", "bypass_mode", "frame_index", "map_generation",
)
_TELEMETRY_BOOLEAN_FIELDS = ("gbuffer_4mrt_active", "standalone", "attached", "map_assets_loaded")


def _workspace_roots() -> tuple[Path, Path]:
    """Return the Studio and repository roots without depending on cwd."""

    studio_root = Path(__file__).resolve().parents[2]
    return studio_root, studio_root.parent


def _default_renderer_roots() -> tuple[Path, ...]:
    studio_root, workspace_root = _workspace_roots()
    return (
        studio_root / "tools" / "runtime_sdk" / "x64_renderer",
        workspace_root / "wenhao-reconstruction" / "DLL制作打包区" / "renderer_x64" / "out",
    )


def _default_override_candidates() -> tuple[Path, ...]:
    studio_root, workspace_root = _workspace_roots()
    renderer_root = workspace_root / "wenhao-reconstruction" / "DLL制作打包区" / "renderer_x64"
    return (
        studio_root / "assets" / "glb_pack" / "asset_override.json",
        workspace_root / "assets" / "glb_pack" / "asset_override.json",
        renderer_root / "assets" / "glb_pack" / "asset_override.json",
    )


def _clamp_number(name: str, value: Any) -> float:
    """Return a finite, bounded number for one of the material fields."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    low, high = NUMERIC_RANGES[name]
    return min(high, max(low, number))


def _coerce_uint32(value: Any, name: str, *, allow_zero: bool = True) -> int:
    """Match the renderer CLI's unsigned 32-bit decimal argument contract."""

    if isinstance(value, bool):
        raise ValueError(f"{name} must be an unsigned 32-bit integer")
    if isinstance(value, int):
        parsed = value
    elif isinstance(value, str):
        text = value.lstrip()
        text = text[1:] if text.startswith("+") else text
        if not text or any(character < "0" or character > "9" for character in text):
            raise ValueError(f"{name} must be an unsigned 32-bit integer")
        parsed = int(text, 10)
    else:
        raise ValueError(f"{name} must be an unsigned 32-bit integer")
    if parsed < 0 or parsed > _UINT32_MAX or (not allow_zero and parsed == 0):
        raise ValueError(f"{name} is outside the unsigned 32-bit range")
    return parsed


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


_LEGACY_TERRAIN_ALIAS_TO_PBR_STEM = {
    "ash": "blood_abyss_scorched_earth",
    "moss": "scosglen_wet_moss_mud",
    "snow": "fractured_peaks_snow_rock",
    "blood": "dark_cathedral_obsidian_brick",
}


def resolve_override_asset_path(
    value: Any,
    asset_root: os.PathLike[str] | str,
    *,
    assets_dir: os.PathLike[str] | str | None = None,
) -> Path:
    """Resolve an override asset path confined to ``asset_root`` or sibling ``assets/pbr_pack``."""

    root = Path(asset_root).expanduser().resolve()
    normalized = _confine_asset_path(value, root)
    parts = normalized.split("/")
    direct = (root / Path(*parts)).resolve()
    direct.relative_to(root)
    if direct.is_file():
        return direct

    shared_assets = (
        Path(assets_dir).expanduser().resolve()
        if assets_dir is not None
        else (root.parent if root.name.lower() == "glb_pack" else root)
    )
    if parts[0].lower() in {"pbr_pack", "glb_pack"}:
        shared_candidate = (shared_assets / Path(*parts)).resolve()
        try:
            shared_candidate.relative_to(shared_assets)
        except ValueError as exc:
            raise ValueError("asset path escapes the configured assets root") from exc
        return shared_candidate

    if len(parts) == 2 and parts[0].lower() == "w27_pbr_terrain":
        pbr_root = (shared_assets / "pbr_pack").resolve()
        if pbr_root.is_dir():
            filename = parts[1]
            candidates = [filename]
            for alias, canonical_stem in _LEGACY_TERRAIN_ALIAS_TO_PBR_STEM.items():
                prefix = f"{alias}_"
                if filename.lower().startswith(prefix):
                    candidates.append(f"{canonical_stem}_{filename[len(prefix):]}")
                    break
            for candidate_name in candidates:
                resolved = (pbr_root / candidate_name).resolve()
                try:
                    resolved.relative_to(pbr_root)
                except ValueError:
                    continue
                if resolved.is_file():
                    return resolved

    return direct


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
        # Terrain packs also contain names such as ``slot_0``.  Units and
        # doodads use the four-character rawcode contract.
        return category in {"units", "doodads"}

    @classmethod
    def _validate_entry(cls, category: str, key: Any, entry: Any, asset_root: Path) -> Dict[str, Any]:
        if not isinstance(entry, Mapping):
            raise ValueError(f"{category}.{key!s} must be an object")
        clean = dict(entry)
        path_fields = [
            name for name in ("path", "glb_path", "albedo", "normal", "orm", "height_wetness")
            if name in clean
        ]
        for path_name in path_fields:
            clean[path_name] = _confine_asset_path(clean[path_name], asset_root)
        if not path_fields and category != "biomes":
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
        try:
            json.dumps(clean, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{category}.{key!s} contains non-JSON-safe values") from exc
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
            previous_parent = self.path.parent
            destination = Path(path)
            if self.asset_root == previous_parent or self.asset_root is None:
                self.asset_root = destination.parent
            self.path = destination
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
        elif not isinstance(rawcode, str) or not rawcode.strip() or "\x00" in rawcode:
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

    def resolve_asset_path(
        self,
        value: Any,
        *,
        assets_dir: os.PathLike[str] | str | None = None,
    ) -> Path:
        return resolve_override_asset_path(value, self.asset_root, assets_dir=assets_dir)


class RendererX64Controller:
    """Safe subprocess controller for ``mmr_renderer_64.exe``."""

    def __init__(
        self,
        renderer_path: os.PathLike[str] | str | None = None,
        search_roots: Sequence[os.PathLike[str] | str] | None = None,
        telemetry_callback: Callable[[Dict[str, Any]], Any] | None = None,
        override_json: os.PathLike[str] | str | None = None,
    ) -> None:
        self.renderer_path = Path(renderer_path) if renderer_path is not None else None
        self.search_roots = [Path(root) for root in (search_roots or ())]
        self.telemetry_callback = telemetry_callback
        self.override_json_path = Path(override_json) if override_json is not None else None
        self.process: Optional[subprocess.Popen[str]] = None
        self._reader_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self.telemetry: Dict[str, Any] = {}
        self.telemetry_history: List[Dict[str, Any]] = []
        self._lock = threading.RLock()
        self._lifecycle_lock = threading.RLock()

    @staticmethod
    def _path_arg(value: os.PathLike[str] | str, name: str) -> str:
        if value is None:
            raise ValueError(f"{name} is required")
        text = os.fspath(value)
        if isinstance(text, bytes):
            text = os.fsdecode(text)
        if not isinstance(text, str) or not text.strip() or any(character in text for character in "\x00\r\n"):
            raise ValueError(f"{name} must be a valid path")
        # Commands are always passed as an argv list with shell=False.  Keep
        # the path as one argument so spaces and quotes are handled by the
        # subprocess API instead of manual shell quoting.
        return text

    def locate_renderer(self) -> Path:
        candidates: List[Path] = []
        if self.renderer_path is not None:
            candidates.append(self.renderer_path)
        for root in self.search_roots:
            candidates.extend((
                root / "mmr_renderer_64.exe",
                root / "renderer_x64" / "mmr_renderer_64.exe",
                root / "tools" / "runtime_sdk" / "x64_renderer" / "mmr_renderer_64.exe",
                root / "out" / "mmr_renderer_64.exe",
            ))
        candidates.extend(
            candidate
            for root in _default_renderer_roots()
            for candidate in (root / "mmr_renderer_64.exe", root / "renderer_x64" / "mmr_renderer_64.exe")
        )
        module_root, _workspace_root = _workspace_roots()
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

    def locate_override_json(self) -> Path:
        """Find the shared GLB-pack override document used by standalone mode."""

        candidates: List[Path] = []
        if self.override_json_path is not None:
            candidates.append(self.override_json_path)
        if self.renderer_path is not None:
            candidates.extend((
                self.renderer_path.parent / "asset_override.json",
                self.renderer_path.parent / "assets" / "glb_pack" / "asset_override.json",
                self.renderer_path.parent.parent / "assets" / "glb_pack" / "asset_override.json",
            ))
        for root in self.search_roots:
            candidates.extend((root / "asset_override.json", root / "assets" / "glb_pack" / "asset_override.json"))
        candidates.extend(_default_override_candidates())
        for candidate in candidates:
            try:
                resolved = candidate.expanduser().resolve()
            except OSError:
                continue
            if resolved.is_file() and resolved.name.lower() == "asset_override.json":
                self.override_json_path = resolved
                return resolved
        raise FileNotFoundError("assets/glb_pack/asset_override.json was not found")

    locate_asset_override = locate_override_json

    def locate_assets_dir(self) -> Path:
        """Find an assets root suitable for the renderer's map and GLB loaders."""

        candidates: List[Path] = []
        if self.renderer_path is not None:
            candidates.extend((self.renderer_path.parent / "assets", self.renderer_path.parent.parent / "assets"))
        for root in self.search_roots:
            candidates.extend((root / "assets", root.parent / "assets"))
        _studio_root, workspace_root = _workspace_roots()
        candidates.append(workspace_root / "wenhao-reconstruction" / "DLL制作打包区" / "renderer_x64" / "assets")
        for candidate in candidates:
            try:
                resolved = candidate.expanduser().resolve()
            except OSError:
                continue
            if resolved.is_dir():
                return resolved
        raise FileNotFoundError("renderer assets directory was not found")

    locate_assets = locate_assets_dir

    def _executable(self) -> str:
        return str(self.locate_renderer())

    def build_standalone_command(
        self,
        biome: int | str,
        out_png: os.PathLike[str] | str,
        diag_dir: os.PathLike[str] | str,
        override_json: os.PathLike[str] | str | None = None,
        *,
        width: int | None = None,
        height: int | None = None,
        telemetry_json: os.PathLike[str] | str | None = None,
        assets_dir: os.PathLike[str] | str | None = None,
        force_tier: int | None = None,
        warp: bool = False,
        frames: int | None = None,
        map_dir: os.PathLike[str] | str | None = None,
    ) -> List[str]:
        if isinstance(biome, bool):
            raise ValueError("biome must be an integer in the range 0..4")
        if isinstance(biome, int):
            if biome < 0 or biome > 4:
                raise ValueError("biome must be an integer in the range 0..4")
            biome_arg = str(biome)
        elif isinstance(biome, str) and biome.strip() and "\x00" not in biome:
            try:
                numeric_biome = _coerce_uint32(biome, "biome")
            except ValueError:
                numeric_biome = None
            if numeric_biome is not None:
                if numeric_biome > 4:
                    raise ValueError("biome must be an integer in the range 0..4")
                biome_arg = str(numeric_biome)
            else:
                biome_key = " ".join(biome.strip().lower().replace("-", " ").split())
                biome_key = biome_key.replace(" ", "_") if biome_key not in _BIOME_NAME_TO_ID else biome_key
                if biome_key not in _BIOME_NAME_TO_ID:
                    biome_key = " ".join(biome.strip().lower().split())
                if biome_key not in _BIOME_NAME_TO_ID:
                    raise ValueError("biome must be an integer in the range 0..4")
                biome_arg = str(_BIOME_NAME_TO_ID[biome_key])
        else:
            raise ValueError("biome must be a non-empty string or an integer in the range 0..4")

        def positive_dimension(value: int | str | None, name: str) -> str | None:
            if value is None:
                return None
            try:
                parsed = _coerce_uint32(value, name, allow_zero=False)
            except ValueError as exc:
                raise ValueError(f"{name} must be a positive unsigned 32-bit integer") from exc
            return str(parsed)

        width_arg = positive_dimension(width, "width")
        height_arg = positive_dimension(height, "height")
        if force_tier is not None and (isinstance(force_tier, bool) or not isinstance(force_tier, int) or not 0 <= force_tier <= 4):
            raise ValueError("force_tier must be an integer in the range 0..4")
        if not isinstance(warp, bool):
            raise ValueError("warp must be a boolean")
        frames_arg = None if frames is None else str(_coerce_uint32(frames, "frames"))

        command = [self._executable(), "--standalone", "--biome", biome_arg]
        if width_arg is not None:
            command.extend(("--width", width_arg))
        if height_arg is not None:
            command.extend(("--height", height_arg))
        if frames_arg is not None:
            command.extend(("--frames", frames_arg))
        command.extend(("--out-png", self._path_arg(out_png, "out_png"), "--diag-dir", self._path_arg(diag_dir, "diag_dir")))
        if telemetry_json is not None:
            command.extend(("--telemetry-json", self._path_arg(telemetry_json, "telemetry_json")))
        if assets_dir is not None:
            command.extend(("--assets-dir", self._path_arg(assets_dir, "assets_dir")))
        if map_dir is not None:
            command.extend(("--map-dir", self._path_arg(map_dir, "map_dir")))
        if override_json is None:
            try:
                override_json = self.locate_override_json()
            except FileNotFoundError:
                override_json = None
        if override_json is not None:
            command.extend(("--override-json", self._path_arg(override_json, "override_json")))
        if force_tier is not None:
            command.extend(("--force-tier", str(force_tier)))
        if warp:
            command.append("--warp")
        return command

    build_preview_command = build_standalone_command
    build_standalone_preview_command = build_standalone_command

    def build_attach_command(self, attach_pid: int | str) -> List[str]:
        if isinstance(attach_pid, bool):
            raise ValueError("attach_pid must be a positive process id")
        try:
            pid = _coerce_uint32(attach_pid, "attach_pid", allow_zero=False)
        except ValueError as exc:
            raise ValueError("attach_pid must be a positive process id") from exc
        return [self._executable(), "--attach-pid", str(pid)]

    def _start(self, command: Sequence[str]) -> subprocess.Popen[str]:
        with self._lifecycle_lock:
            self.stop()
            self._stop_event.clear()
            try:
                process = subprocess.Popen(
                    list(command), shell=False, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    encoding="utf-8", errors="replace", bufsize=1,
                )
            except BaseException:
                self._stop_event.set()
                raise
            reader = threading.Thread(target=self._read_output, args=(process,), daemon=True)
            with self._lock:
                self.process = process
                self._reader_thread = reader
            try:
                reader.start()
            except BaseException:
                self.stop()
                raise
            return process

    def start_standalone_preview(
        self,
        biome: int | str,
        out_png: os.PathLike[str] | str,
        diag_dir: os.PathLike[str] | str,
        override_json: os.PathLike[str] | str | None = None,
        **options: Any,
    ) -> subprocess.Popen[str]:
        return self._start(self.build_standalone_command(biome, out_png, diag_dir, override_json, **options))

    start_preview = start_standalone_preview

    def attach(self, attach_pid: int | str) -> subprocess.Popen[str]:
        return self._start(self.build_attach_command(attach_pid))

    start_attach = attach

    @staticmethod
    def _resolve_diagnostic_paths(diag_dir: Path, out_png: Path) -> Dict[str, Path]:
        aliases = {
            "Final": ("frame_*_Final.png", "final.png"),
            "Albedo": ("diag_albedo.png", "frame_*_Albedo.png"),
            "WorldNormal": ("diag_normal.png", "frame_*_WorldNormal.png"),
            "Roughness": ("diag_roughness.png", "frame_*_Roughness.png"),
            "CsmShadow": ("diag_csm.png", "frame_*_CsmShadow.png"),
            "FroxelFog": ("diag_froxel.png", "frame_*_FroxelFog.png"),
        }
        paths: Dict[str, Path] = {}
        resolved_out_png = out_png if out_png.is_absolute() else diag_dir / out_png
        for view, patterns in aliases.items():
            candidates: List[Path] = []
            if view == "Final":
                candidates.append(resolved_out_png)
            for pattern in patterns:
                if "*" in pattern:
                    candidates.extend(sorted(diag_dir.glob(pattern), key=lambda path: path.stat().st_mtime_ns if path.exists() else 0, reverse=True))
                else:
                    candidates.append(diag_dir / pattern)
            existing = next((candidate for candidate in candidates if candidate.is_file()), None)
            paths[view] = (existing or candidates[0]).expanduser().resolve()
        return paths

    def render_standalone_preview(
        self,
        biome: int,
        width: int,
        height: int,
        diag_dir: Path,
        force_tier: int | None = None,
        warp: bool = False,
        timeout_s: float = 30.0,
        frames: int | None = None,
        map_dir: os.PathLike[str] | str | None = None,
    ) -> Dict[str, Any]:
        """Render one real x64 frame and collect telemetry and diagnostic views."""

        if isinstance(biome, bool) or not isinstance(biome, int) or not 0 <= biome <= 4:
            raise ValueError("biome must be an integer in the range 0..4")
        if isinstance(width, bool) or not isinstance(width, int) or width <= 0 or width > _UINT32_MAX:
            raise ValueError("width must be a positive integer")
        if isinstance(height, bool) or not isinstance(height, int) or height <= 0 or height > _UINT32_MAX:
            raise ValueError("height must be a positive integer")
        if force_tier is not None and (isinstance(force_tier, bool) or not isinstance(force_tier, int) or not 0 <= force_tier <= 4):
            raise ValueError("force_tier must be an integer in the range 0..4")
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or not math.isfinite(float(timeout_s)) or timeout_s <= 0:
            raise ValueError("timeout_s must be a positive finite number")

        diagnostics = Path(diag_dir).expanduser().resolve()
        diagnostics.mkdir(parents=True, exist_ok=True)
        telemetry_path = diagnostics / "telemetry.json"
        final_path = diagnostics / "final.png"
        self._cleanup_renderer_temporary_files(diagnostics, telemetry_path)
        telemetry_path_available = True
        try:
            telemetry_path.unlink(missing_ok=True)
        except OSError:
            # Do not consume an old readable file if it could not be removed.
            telemetry_path_available = False
        with self._lock:
            self.telemetry = {}
        try:
            override_json = self.locate_override_json()
        except FileNotFoundError:
            # The renderer accepts an omitted override document.  Discovery is
            # preferred, while a clean empty install remains renderable.
            override_json = None
        try:
            assets_dir = self.locate_assets_dir()
        except FileNotFoundError:
            assets_dir = None
        command = self.build_standalone_command(
            biome,
            final_path,
            diagnostics,
            override_json,
            width=width,
            height=height,
            telemetry_json=telemetry_path,
            assets_dir=assets_dir,
            force_tier=force_tier,
            warp=warp,
            frames=frames,
            map_dir=map_dir,
        )
        executable_parent = Path(command[0]).resolve().parent
        try:
            completed = subprocess.run(
                command,
                shell=False,
                cwd=str(executable_parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=float(timeout_s),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            self._cleanup_renderer_temporary_files(diagnostics, telemetry_path, remove_telemetry=True)
            raise TimeoutError(f"mmr_renderer_64 preview timed out after {timeout_s:g}s") from exc
        except BaseException:
            self._cleanup_renderer_temporary_files(diagnostics, telemetry_path, remove_telemetry=True)
            raise

        returncode = int(getattr(completed, "returncode", 0) or 0)
        if returncode != 0:
            self._cleanup_renderer_temporary_files(diagnostics, telemetry_path, remove_telemetry=True)
            stderr = str(getattr(completed, "stderr", "") or "").strip()
            detail = stderr.splitlines()[-1] if stderr else f"exit code {returncode}"
            raise RuntimeError(f"mmr_renderer_64 preview failed: {detail}")

        stdout = getattr(completed, "stdout", "") or ""
        for line in str(stdout).splitlines():
            if len(line) <= 1024 * 1024:
                self._record_telemetry(line)

        telemetry_from_file = self.parse_telemetry_json(telemetry_path) if telemetry_path_available else None
        telemetry = dict(self.telemetry)
        if telemetry_from_file:
            telemetry.update(telemetry_from_file)
            self._record_telemetry(telemetry_from_file)
        paths = self._resolve_diagnostic_paths(diagnostics, final_path)
        result: Dict[str, Any] = {
            "telemetry": telemetry,
            "paths": paths,
            "telemetry_path": telemetry_path.resolve(),
            "command": command,
            "returncode": returncode,
        }
        result.update(paths)
        return result

    @staticmethod
    def _cleanup_renderer_temporary_files(
        diag_dir: Path,
        telemetry_path: Path,
        *,
        remove_telemetry: bool = False,
    ) -> None:
        """Remove C++ atomic-telemetry leftovers after an interrupted run."""

        try:
            for temporary in telemetry_path.parent.glob(f"{telemetry_path.name}.tmp.*"):
                if temporary.is_file() or temporary.is_symlink():
                    temporary.unlink(missing_ok=True)
            if remove_telemetry:
                telemetry_path.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass

    @staticmethod
    def parse_telemetry(payload: Any) -> Optional[Dict[str, Any]]:
        if isinstance(payload, bytes):
            payload = payload.decode("utf-8", "replace")
        if isinstance(payload, os.PathLike):
            try:
                path = Path(payload)
                if not path.is_file() or path.stat().st_size > MAX_TELEMETRY_FILE_BYTES:
                    return None
                payload = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError, ValueError):
                return None
        if isinstance(payload, str):
            payload = payload.strip()
            if not payload:
                return None
            try:
                candidate_path = Path(payload)
                is_file = "\n" not in payload and "\r" not in payload and candidate_path.is_file()
            except (OSError, ValueError, RecursionError):
                candidate_path = None
                is_file = False
            if is_file and candidate_path is not None:
                try:
                    if candidate_path.stat().st_size > MAX_TELEMETRY_FILE_BYTES:
                        return None
                    payload = candidate_path.read_text(encoding="utf-8")
                except (OSError, UnicodeError, ValueError):
                    return None
                payload = payload.strip()
                if not payload:
                    return None
            try:
                payload = json.loads(payload)
            except (TypeError, ValueError, json.JSONDecodeError, RecursionError):
                return None
        if not isinstance(payload, Mapping):
            return None
        source: Mapping[str, Any] = payload
        nested = payload.get("telemetry")
        if isinstance(nested, Mapping):
            source = nested
        clean: Dict[str, Any] = {}
        for field in _TELEMETRY_NUMERIC_FIELDS:
            if field not in source:
                continue
            value = source[field]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            number = float(value)
            if not math.isfinite(number) or number < 0:
                continue
            integer_fields = {"vram_bytes", "quality_tier", "csm_casters", "units_rendered", "doodads_rendered", "lights_active", "bypass_mode", "frame_index", "map_generation"}
            if field in integer_fields and not number.is_integer():
                continue
            clean[field] = int(number) if field in integer_fields and number.is_integer() else number
        if "gpu_pass_us" in source:
            value = source["gpu_pass_us"]
            if isinstance(value, Mapping):
                passes: Dict[str, float] = {}
                for name, pass_value in value.items():
                    if not isinstance(name, str) or isinstance(pass_value, bool) or not isinstance(pass_value, (int, float)):
                        continue
                    canonical_name = name
                    if canonical_name not in TELEMETRY_GPU_PASS_FIELDS:
                        canonical_name = re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()
                    if canonical_name not in TELEMETRY_GPU_PASS_FIELDS:
                        continue
                    number = float(pass_value)
                    if math.isfinite(number) and number >= 0:
                        passes[canonical_name] = number
                if passes:
                    clean["gpu_pass_us"] = passes
            elif not isinstance(value, bool) and isinstance(value, (int, float)):
                number = float(value)
                if math.isfinite(number) and number >= 0:
                    clean["gpu_pass_us"] = number
        for field in _TELEMETRY_BOOLEAN_FIELDS:
            if field not in source:
                continue
            value = source[field]
            if isinstance(value, bool):
                clean[field] = value
            elif isinstance(value, (int, float)) and math.isfinite(float(value)):
                clean[field] = bool(value)
            elif isinstance(value, str) and value.strip().lower() in {"true", "1", "yes", "on", "active"}:
                clean[field] = True
            elif isinstance(value, str) and value.strip().lower() in {"false", "0", "no", "off", "inactive"}:
                clean[field] = False
        if isinstance(source.get("last_error"), str):
            clean["last_error"] = source["last_error"]
        return clean or None

    parse_telemetry_json = parse_telemetry

    def _record_telemetry(self, payload: Any) -> None:
        parsed = self.parse_telemetry(payload)
        if not parsed:
            return
        with self._lock:
            self.telemetry.update(parsed)
            self.telemetry_history.append(dict(parsed))
            if len(self.telemetry_history) > MAX_TELEMETRY_HISTORY:
                del self.telemetry_history[: len(self.telemetry_history) - MAX_TELEMETRY_HISTORY]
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
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(float(timeout)) or timeout < 0:
            raise ValueError("timeout must be a finite non-negative number")
        timeout_value = float(timeout)
        with self._lifecycle_lock:
            deadline = time.monotonic() + timeout_value
            self._stop_event.set()
            with self._lock:
                process, self.process = self.process, None
                thread, self._reader_thread = self._reader_thread, None
            if process is not None:
                try:
                    try:
                        running = process.poll() is None
                    except (OSError, TypeError, ValueError):
                        running = True
                    if running:
                        try:
                            process.terminate()
                        except (OSError, TypeError, ValueError):
                            pass
                        remaining = max(0.0, deadline - time.monotonic())
                        try:
                            process.wait(timeout=remaining)
                        except (subprocess.TimeoutExpired, OSError, TypeError, ValueError):
                            try:
                                process.kill()
                            except (OSError, TypeError, ValueError):
                                pass
                            remaining = max(0.0, deadline - time.monotonic())
                            try:
                                process.wait(timeout=remaining)
                            except (subprocess.TimeoutExpired, OSError, TypeError, ValueError):
                                pass
                finally:
                    for stream in (
                        getattr(process, "stdin", None),
                        getattr(process, "stdout", None),
                        getattr(process, "stderr", None),
                    ):
                        try:
                            if stream is not None:
                                stream.close()
                        except (OSError, ValueError):
                            pass
            if thread is not None and thread is not threading.current_thread():
                thread.join(timeout=max(0.0, deadline - time.monotonic()))

    terminate = stop
    shutdown = stop

    def __enter__(self) -> "RendererX64Controller":
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.stop()

    def __del__(self) -> None:
        try:
            if sys.is_finalizing():
                return
            self.stop(timeout=0.1)
        except Exception:
            pass


def render_standalone_preview(
    biome: int,
    width: int,
    height: int,
    diag_dir: Path,
    force_tier: int | None = None,
    warp: bool = False,
    timeout_s: float = 30.0,
    frames: int | None = None,
    map_dir: os.PathLike[str] | str | None = None,
) -> Dict[str, Any]:
    """Convenience wrapper using the repository's auto-discovered renderer."""

    return RendererX64Controller().render_standalone_preview(
        biome, width, height, diag_dir, force_tier=force_tier, warp=warp, timeout_s=timeout_s,
        frames=frames, map_dir=map_dir,
    )


__all__ = [
    "AssetOverrideModel", "RendererX64Controller", "RAWCODE_RE", "SCHEMA_VERSION",
    "OVERRIDE_CATEGORIES", "DIAGNOSTIC_VIEWS", "TELEMETRY_GPU_PASS_FIELDS",
    "validate_rawcode", "resolve_override_asset_path", "render_standalone_preview",
]
