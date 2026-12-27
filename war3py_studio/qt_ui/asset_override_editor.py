"""PySide6 editor for Studio v2.0 asset overrides.

The widget is intentionally usable in an offscreen QApplication.  Validation,
path confinement, and persistence follow the bridge contract while accepting
the renderer-pack field aliases used by Studio v2 assets.
"""

from __future__ import annotations

import copy
import json
import math
import os
import re
import tempfile
from pathlib import Path
from pathlib import PureWindowsPath
from typing import Any, Callable, Iterable, Mapping, Optional

from ..core.renderer_x64_bridge import AssetOverrideModel, RendererX64Controller

try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtWidgets import (
        QComboBox,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QProgressBar,
        QPushButton,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QWidget,
    )
except ImportError as _qt_import_error:  # pragma: no cover - exercised only on minimal headless installs
    Qt = Signal = None  # type: ignore[assignment]
    _QT_WIDGET_BASE = object
else:
    _QT_WIDGET_BASE = QWidget


BIOME_PRESETS = (
    "0: 破碎群峰雪原",
    "1: 索格伦暴雨苔原",
    "2: 暗黑大教堂",
    "3: 焦土废墟",
    "4: 暗黑圣域防线",
)

GBUFFER_CHANNELS = (
    ("Final", "Final"),
    ("Albedo", "Albedo"),
    ("Normal", "WorldNormal"),
    ("Roughness", "Roughness"),
    ("CSM", "CsmShadow"),
    ("Froxel", "FroxelFog"),
)

GPU_PASS_NAMES = (
    "CsmShadow", "TerrainGBuffer", "DoodadGBuffer", "SkinnedUnits", "WaterDecalGBuffer",
    "GtaoSscs", "ClusteredLighting", "FroxelFog", "WaterRefraction", "ForwardVfx",
    "PostProcess", "ImGuiHud", "TotalFrame",
)

GPU_PASS_TELEMETRY_KEYS = {
    "CsmShadow": "csm_shadow",
    "TerrainGBuffer": "terrain_gbuffer",
    "DoodadGBuffer": "doodad_gbuffer",
    "SkinnedUnits": "skinned_units",
    "WaterDecalGBuffer": "water_decal_gbuffer",
    "GtaoSscs": "gtao_sscs",
    "ClusteredLighting": "clustered_lighting",
    "FroxelFog": "froxel_fog",
    "WaterRefraction": "water_refraction_ssr",
    "ForwardVfx": "forward_vfx",
    "PostProcess": "post_process",
    "ImGuiHud": "imgui_hud",
    "TotalFrame": "total_frame",
}

DEFAULT_RAWCODES = (
    ("units", "Hpal", "units/Hpal.glb"),
    ("units", "Hamg", "units/Hamg.glb"),
    ("units", "hkni", "units/hkni.glb"),
    ("units", "hfoo", "units/hfoo.glb"),
    ("doodads", "hgtw", "doodads/hgtw.glb"),
    ("doodads", "B001", "doodads/B001.glb"),
)


# The renderer bridge owns the original v2 editor schema.  The x64 renderer
# pack uses a compatible v1/v2 document with different field names, however,
# so the Qt editor keeps a small compatibility model here instead of teaching
# the process bridge about UI-only aliases.  All paths remain relative to the
# configured asset root and are checked after resolving symlinks.
_EDITOR_CATEGORIES = ("units", "doodads", "terrain_tiles", "biomes")
_PATH_FIELDS = (
    "path", "glb_path", "hero_glb", "boss_glb", "albedo", "normal", "orm", "height_wet", "height_wetness",
)
_BOOL_FIELDS = ("shadow_cast", "cast_shadow", "static_shadow_caster", "enabled")
_PBR_RANGES = {
    "roughness": (0.04, 1.0),
    "metallic": (0.04, 1.0),
    "pbr_roughness": (0.04, 1.0),
    "pbr_metallic": (0.04, 1.0),
    "pbr_roughness_bias": (-0.4, 0.4),
    "pbr_metallic_bias": (-0.4, 0.4),
    "roughness_bias": (-0.4, 0.4),
    "metallic_bias": (-0.4, 0.4),
}
_FINITE_FIELDS = {
    "scale", "scale_mult", "z_offset", "yaw_offset_deg", "emissive_boost",
    "uv_tiling", "height_blend_contrast", "wetness_base", "sway_strength",
    "light_radius", "light_intensity",
}


def _editor_finite_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field} must be finite")
    return number


def _editor_confine_asset_path(value: Any, asset_root: Path) -> str:
    """Return a safe POSIX-relative asset path.

    Drive-qualified, UNC, POSIX-absolute, parent-traversal and symlink-escape
    paths are rejected before any file is opened or written.
    """

    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError("asset path must be a non-empty string without NUL bytes")
    windows_path = PureWindowsPath(value)
    if value.startswith(("/", "\\\\", "//")) or windows_path.drive or windows_path.is_absolute():
        raise ValueError("absolute or UNC asset paths are not allowed")
    parts = re.split(r"[\\/]", value)
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("asset path must not contain empty, dot, or parent components")
    root = asset_root.expanduser().resolve()
    candidate = (root.joinpath(*parts)).resolve()
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("asset path escapes the configured asset root") from exc
    return relative.as_posix()


def _editor_sanitize_nested(value: Any, asset_root: Path) -> Any:
    """Sanitize path and numeric fields in nested renderer-pack metadata."""

    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, item in value.items():
            field = str(key)
            if field in _PATH_FIELDS or field.endswith("_path") or field.endswith("_glb"):
                item = _editor_confine_asset_path(item, asset_root)
            elif field in _PBR_RANGES:
                low, high = _PBR_RANGES[field]
                item = min(high, max(low, _editor_finite_number(item, field)))
            elif field in _FINITE_FIELDS:
                item = _editor_finite_number(item, field)
            elif field in _BOOL_FIELDS and not isinstance(item, bool):
                raise ValueError(f"{field} must be a boolean")
            result[key] = _editor_sanitize_nested(item, asset_root)
        return result
    if isinstance(value, list):
        return [_editor_sanitize_nested(item, asset_root) for item in value]
    if isinstance(value, tuple):
        return [_editor_sanitize_nested(item, asset_root) for item in value]
    return value


def _editor_validate_entry(category: str, key: str, entry: Any, asset_root: Path) -> dict[str, Any]:
    if not isinstance(entry, Mapping):
        raise ValueError(f"{category}.{key} must be an object")
    clean = _editor_sanitize_nested(copy.deepcopy(dict(entry)), asset_root)
    if category != "biomes" and not any(field in clean for field in ("path", "glb_path", "albedo", "normal", "orm", "height_wetness", "height_wet")):
        raise ValueError(f"{category}.{key} requires an asset path")
    for field in _PATH_FIELDS:
        if field in clean:
            clean[field] = _editor_confine_asset_path(clean[field], asset_root)
    for field, (low, high) in _PBR_RANGES.items():
        if field in clean:
            clean[field] = min(high, max(low, _editor_finite_number(clean[field], field)))
    for field in _FINITE_FIELDS:
        if field in clean:
            clean[field] = _editor_finite_number(clean[field], field)
    if "scale" in clean:
        clean["scale"] = min(100.0, max(0.01, clean["scale"]))
    if "scale_mult" in clean:
        clean["scale_mult"] = min(100.0, max(0.01, clean["scale_mult"]))
    if "emissive_boost" in clean:
        clean["emissive_boost"] = min(100.0, max(0.0, clean["emissive_boost"]))
    for field in _BOOL_FIELDS:
        if field in clean and not isinstance(clean[field], bool):
            raise ValueError(f"{category}.{key}.{field} must be a boolean")
    if "team_color_mask" in clean:
        mask = clean["team_color_mask"]
        if isinstance(mask, bool) or not isinstance(mask, int) or not 0 <= mask <= 0xFFFFFFFF:
            raise ValueError(f"{category}.{key}.team_color_mask must be a uint32")
    if "light_emit_rgb" in clean:
        rgb = clean["light_emit_rgb"]
        if not isinstance(rgb, (list, tuple)) or len(rgb) != 3:
            raise ValueError(f"{category}.{key}.light_emit_rgb must contain three numbers")
        clean["light_emit_rgb"] = [min(1.0, max(0.0, _editor_finite_number(value, "light_emit_rgb"))) for value in rgb]
    try:
        json.dumps(clean, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{category}.{key} contains non-JSON-safe values") from exc
    return clean


class _EditorAssetOverrideModel:
    """Compatibility model for both the Studio and renderer-pack schemas."""

    CATEGORIES = _EDITOR_CATEGORIES
    SCHEMA_VERSION = 2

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
        self.data: dict[str, Any] = self.empty_data()
        self.dirty = False
        self._source_version = 2
        if data is not None:
            self.data = self.validate(data)

    @classmethod
    def empty_data(cls) -> dict[str, Any]:
        return {"version": cls.SCHEMA_VERSION, **{category: {} for category in cls.CATEGORIES}}

    @property
    def schema_version(self) -> int:
        return int(self._source_version)

    def validate(self, data: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(data, Mapping):
            raise ValueError("asset override document must be an object")
        version = data.get("version", data.get("schema_version", 1))
        if isinstance(version, bool) or not isinstance(version, int) or version not in (1, 2):
            raise ValueError("asset override version must be 1 or 2")
        if "version" in data and "schema_version" in data and data["version"] != data["schema_version"]:
            raise ValueError("version and schema_version must match")
        clean = _editor_sanitize_nested(copy.deepcopy(dict(data)), self.asset_root)
        self._source_version = int(version)
        for category in self.CATEGORIES:
            raw = data.get(category, {})
            if not isinstance(raw, Mapping):
                raise ValueError(f"{category} must be an object")
            category_clean: dict[str, Any] = {}
            for key, entry in raw.items():
                if not isinstance(key, str) or not key or "\x00" in key:
                    raise ValueError(f"{category} keys must be non-empty strings")
                category_clean[key] = _editor_validate_entry(category, key, entry, self.asset_root)
            clean[category] = category_clean
        if "version" in data:
            clean["version"] = int(version)
        elif "schema_version" not in data:
            clean["version"] = int(version)
        if "schema_version" in data:
            schema_version = data["schema_version"]
            if isinstance(schema_version, bool) or not isinstance(schema_version, int) or schema_version not in (1, 2):
                raise ValueError("schema_version must be 1 or 2")
        try:
            json.dumps(clean, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("asset override document contains non-JSON-safe values") from exc
        return clean

    def load(self, path: os.PathLike[str] | str | None = None) -> dict[str, Any]:
        if path is not None:
            previous_parent = self.path.parent
            self.path = Path(path)
            if self.asset_root == previous_parent:
                self.asset_root = self.path.parent
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError(f"invalid asset override JSON: {exc}") from exc
        self.data = self.validate(raw)
        self.dirty = False
        return self.data

    def save(self, path: os.PathLike[str] | str | None = None) -> Path:
        destination = Path(path) if path is not None else self.path
        clean = self.validate(self.data)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=destination.parent, prefix=f".{destination.name}.", suffix=".tmp", delete=False) as handle:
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
        if callable(self.on_hot_reload):
            try:
                self.on_hot_reload(destination)
            except Exception:
                pass
        return destination

    def set_override(self, category: str, rawcode: str, override: Mapping[str, Any]) -> dict[str, Any]:
        if category not in self.CATEGORIES:
            raise ValueError(f"unknown override category: {category}")
        if not isinstance(rawcode, str) or not rawcode or "\x00" in rawcode:
            raise ValueError("rawcode must be a non-empty string")
        clean = _editor_validate_entry(category, rawcode, override, self.asset_root)
        self.data.setdefault(category, {})[rawcode] = clean
        self.dirty = True
        return clean

    def remove_override(self, category: str, rawcode: str) -> bool:
        values = self.data.get(category, {})
        if not isinstance(values, dict) or rawcode not in values:
            return False
        del values[rawcode]
        self.dirty = True
        return True

    def iter_overrides(self, categories: Iterable[str] | None = None):
        for category in categories or self.CATEGORIES:
            values = self.data.get(category, {})
            if isinstance(values, Mapping):
                for rawcode, override in values.items():
                    yield category, str(rawcode), dict(override)

    validate_schema = validate
    load_file = load
    save_file = save
    atomic_save = save


def _editor_entry_path(entry: Mapping[str, Any]) -> str:
    for field in ("path", "glb_path", "albedo", "normal", "orm", "height_wetness", "height_wet"):
        value = entry.get(field)
        if isinstance(value, str):
            return value
    return ""


def _editor_set_entry_path(entry: dict[str, Any], value: str) -> None:
    for field in ("path", "glb_path", "albedo", "normal", "orm", "height_wetness", "height_wet"):
        if field in entry:
            entry[field] = value
            return
    entry["path"] = value


def _editor_entry_number(entry: Mapping[str, Any], fields: tuple[str, ...], default: float) -> float:
    for field in fields:
        if field in entry:
            return entry[field]
    return default


def _editor_set_entry_number(entry: dict[str, Any], fields: tuple[str, ...], value: float) -> None:
    for field in fields:
        if field in entry:
            entry[field] = value
            return
    entry[fields[0]] = value


if Signal is not None:

    class AssetOverrideEditorWidget(QWidget):
        """Searchable table editor with save, preview, and G-buffer actions."""

        saved = Signal(str)
        preview_requested = Signal(list)
        gbuffer_requested = Signal()
        gbuffer_channel_changed = Signal(str)
        status_changed = Signal(str)
        telemetry_updated = Signal(dict)

        COLUMNS = (
            "Rawcode", "Category", "GLB path", "Scale", "Z-offset", "Emissive boost", "Shadow cast",
            "PBR roughness", "PBR metallic", "Roughness bias", "Metallic bias",
        )

        def __init__(
            self,
            model: AssetOverrideModel | os.PathLike[str] | str | Mapping[str, Any] | None = None,
            controller: RendererX64Controller | None = None,
            parent: QWidget | None = None,
            *,
            asset_root: os.PathLike[str] | str | None = None,
            override_path: os.PathLike[str] | str | None = None,
        ) -> None:
            # Supporting ``AssetOverrideEditorWidget(parent)`` keeps the widget
            # convenient for existing Qt callers while retaining a model-first
            # constructor for headless tests.
            if model is not None and not isinstance(model, (AssetOverrideModel, str, os.PathLike, Mapping)) and parent is None:
                parent = model  # type: ignore[assignment]
                model = None
            super().__init__(parent)
            if model is None:
                destination = Path(override_path) if override_path is not None else Path.cwd() / "asset_override.json"
                self.model = _EditorAssetOverrideModel(destination, asset_root=asset_root)
                if destination.is_file():
                    self.model.load()
            elif isinstance(model, AssetOverrideModel):
                self.model = model
            elif isinstance(model, Mapping):
                destination = Path(override_path) if override_path is not None else Path.cwd() / "asset_override.json"
                self.model = _EditorAssetOverrideModel(destination, asset_root=asset_root, data=model)
            else:
                destination = Path(model)
                self.model = _EditorAssetOverrideModel(destination, asset_root=asset_root)
                if destination.is_file():
                    self.model.load()
            self.controller = controller or RendererX64Controller()
            self.is_dirty = bool(self.model.dirty)
            self._updating_table = False
            self.preview_width = 1920
            self.preview_height = 1080
            self.preview_force_tier: Optional[int] = None
            self.preview_warp = False
            self._previous_telemetry_callback = getattr(self.controller, "telemetry_callback", None)
            self._build_ui()
            self.telemetry_updated.connect(self._apply_telemetry)
            if hasattr(self.controller, "telemetry_callback"):
                self.controller.telemetry_callback = self._on_controller_telemetry
            self._ensure_default_rows()
            self.is_dirty = bool(self.model.dirty)
            self.refresh_table()
            self._apply_telemetry(getattr(self.controller, "telemetry", {}))

        def _build_ui(self) -> None:
            self.setObjectName("AssetOverrideEditorWidget")
            self.search_edit = QLineEdit(self)
            self.search_edit.setPlaceholderText("Search Rawcodes or asset paths")
            self.search_edit.textChanged.connect(self._filter_rows)

            self.biome_combo = QComboBox(self)
            self.biome_combo.addItems(list(BIOME_PRESETS))
            self.biome_combo.currentTextChanged.connect(self._biome_changed)

            self.gbuffer_combo = QComboBox(self)
            self.gbuffer_combo.addItems([display for display, _key in GBUFFER_CHANNELS])
            self.gbuffer_combo.currentTextChanged.connect(self._gbuffer_channel_changed)
            # ``channel_combo`` is a small compatibility alias used by older
            # Studio panels and makes the switcher easy to discover in tests.
            self.channel_combo = self.gbuffer_combo

            self.table = QTableWidget(0, len(self.COLUMNS), self)
            self.table.setHorizontalHeaderLabels(list(self.COLUMNS))
            self.table.setSortingEnabled(True)
            self.table.setAlternatingRowColors(True)
            self.table.setEditTriggers(QTableWidget.EditTrigger.DoubleClicked | QTableWidget.EditTrigger.EditKeyPressed)
            self.table.cellChanged.connect(self._cell_changed)

            self.status_label = QLabel("Ready", self)
            self.status_label.setObjectName("assetOverrideStatus")
            self.gbuffer_path_label = QLabel("G-buffer: Final", self)
            self.telemetry_bars: dict[str, QProgressBar] = {}
            telemetry_widget = QWidget(self)
            telemetry_layout = QVBoxLayout(telemetry_widget)
            telemetry_layout.setContentsMargins(0, 0, 0, 0)
            telemetry_layout.addWidget(QLabel("GPU pass telemetry (µs)", telemetry_widget))
            for pass_name in GPU_PASS_NAMES:
                bar = QProgressBar(telemetry_widget)
                bar.setRange(0, 1000)
                bar.setValue(0)
                bar.setFormat(f"{pass_name}: 0 µs")
                bar.setObjectName(f"gpuPass_{pass_name}")
                self.telemetry_bars[pass_name] = bar
                telemetry_layout.addWidget(bar)
            self.telemetry_widget = telemetry_widget
            self.save_button = QPushButton("Save & Hot-Reload", self)
            self.preview_button = QPushButton("Render 64-bit Preview", self)
            self.gbuffer_button = QPushButton("Inspect G-Buffer Channels", self)
            self.save_button.clicked.connect(self.save_and_hot_reload)
            self.preview_button.clicked.connect(self.render_preview)
            self.gbuffer_button.clicked.connect(self.inspect_gbuffer_channels)

            search_row = QHBoxLayout()
            search_row.addWidget(QLabel("Search", self))
            search_row.addWidget(self.search_edit, 1)
            search_row.addWidget(QLabel("Biome", self))
            search_row.addWidget(self.biome_combo)
            search_row.addWidget(QLabel("G-Buffer", self))
            search_row.addWidget(self.gbuffer_combo)
            action_row = QHBoxLayout()
            action_row.addWidget(self.save_button)
            action_row.addWidget(self.preview_button)
            action_row.addWidget(self.gbuffer_button)
            action_row.addStretch(1)
            layout = QVBoxLayout(self)
            layout.addLayout(search_row)
            layout.addWidget(self.table, 1)
            layout.addWidget(self.gbuffer_path_label)
            layout.addWidget(self.telemetry_widget)
            layout.addLayout(action_row)
            layout.addWidget(self.status_label)

        def _ensure_default_rows(self) -> None:
            if any(self.model.data.get(category) for category in ("units", "doodads")):
                return
            for category, rawcode, path in DEFAULT_RAWCODES:
                self.model.set_override(category, rawcode, {
                    "path": path,
                    "scale": 1.0,
                    "z_offset": 0.0,
                    "emissive_boost": 0.0,
                    "shadow_cast": True,
                })
            self._set_status("Default War3 Rawcodes loaded")

        def _rows(self) -> list[tuple[str, str, dict[str, Any]]]:
            return list(self.model.iter_overrides(("units", "doodads", "terrain_tiles")))

        def refresh_table(self) -> None:
            self._updating_table = True
            try:
                self.table.setSortingEnabled(False)
                self.table.setRowCount(0)
                for category, rawcode, override in self._rows():
                    row = self.table.rowCount()
                    self.table.insertRow(row)
                    values = (
                        rawcode,
                        category,
                        _editor_entry_path(override),
                        self._format_number(_editor_entry_number(override, ("scale", "scale_mult"), 1.0)),
                        self._format_number(override.get("z_offset", 0.0)),
                        self._format_number(override.get("emissive_boost", 0.0)),
                        "Yes" if override.get("shadow_cast", override.get("cast_shadow", override.get("static_shadow_caster", True))) else "No",
                        self._format_number(_editor_entry_number(override, ("roughness", "pbr_roughness"), 0.65)),
                        self._format_number(_editor_entry_number(override, ("metallic", "pbr_metallic"), 0.04)),
                        self._format_number(_editor_entry_number(override, ("pbr_roughness_bias", "roughness_bias"), 0.0)),
                        self._format_number(_editor_entry_number(override, ("pbr_metallic_bias", "metallic_bias"), 0.0)),
                    )
                    for column, value in enumerate(values):
                        item = QTableWidgetItem(value)
                        if column in (0, 1):
                            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                        if column == 6:
                            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                            item.setCheckState(Qt.CheckState.Checked if value == "Yes" else Qt.CheckState.Unchecked)
                        self.table.setItem(row, column, item)
                self.table.setSortingEnabled(True)
                self._filter_rows(self.search_edit.text())
            finally:
                self._updating_table = False

        @staticmethod
        def _format_number(value: Any) -> str:
            try:
                return f"{float(value):g}"
            except (TypeError, ValueError):
                return "0"

        def _set_status(self, message: str, error: bool = False) -> None:
            self.status_label.setText(message)
            self.status_label.setStyleSheet("color: #F87171;" if error else "")
            self.status_changed.emit(message)

        def _on_controller_telemetry(self, sample: Mapping[str, Any]) -> None:
            if callable(self._previous_telemetry_callback):
                try:
                    self._previous_telemetry_callback(dict(sample))
                except Exception:
                    pass
            self.telemetry_updated.emit(dict(sample))

        # Kept as a short public hook for headless callers and test doubles.
        _on_telemetry = _on_controller_telemetry

        def _apply_telemetry(self, sample: Mapping[str, Any]) -> None:
            if not isinstance(sample, Mapping):
                return
            gpu_passes = sample.get("gpu_pass_us", {})
            if isinstance(gpu_passes, (int, float)) and not isinstance(gpu_passes, bool):
                gpu_passes = {"TotalFrame": gpu_passes}
            if not isinstance(gpu_passes, Mapping):
                gpu_passes = {}
            values: dict[str, float] = {}
            for name in self.telemetry_bars:
                value = gpu_passes.get(name, gpu_passes.get(GPU_PASS_TELEMETRY_KEYS.get(name, ""), 0.0))
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    value = 0.0
                values[name] = max(0.0, float(value))
            maximum = max(1000.0, max(values.values(), default=0.0) * 1.2)
            for name, bar in self.telemetry_bars.items():
                value = values[name]
                bar.setMaximum(max(1, int(maximum)))
                bar.setValue(min(bar.maximum(), int(round(value))))
                bar.setFormat(f"{name}: {value:.0f} µs")
            self.latest_telemetry = dict(sample)

        @property
        def current_gbuffer_channel(self) -> str:
            index = max(0, self.gbuffer_combo.currentIndex())
            return GBUFFER_CHANNELS[index][1]

        def select_gbuffer_channel(self, channel: str) -> str:
            for index, (display, key) in enumerate(GBUFFER_CHANNELS):
                if channel == display or channel == key:
                    self.gbuffer_combo.setCurrentIndex(index)
                    return key
            raise ValueError(f"unknown G-buffer channel: {channel}")

        def _gbuffer_channel_changed(self, display: str) -> None:
            channel = next((key for label, key in GBUFFER_CHANNELS if label == display), GBUFFER_CHANNELS[0][1])
            paths = getattr(self, "preview_result", {}).get("paths", {}) if isinstance(getattr(self, "preview_result", None), Mapping) else {}
            path = paths.get(channel)
            self.gbuffer_path_label.setText(f"G-buffer: {display}" + (f" — {path}" if path else ""))
            self.gbuffer_channel_changed.emit(channel)
            self._set_status(f"G-buffer channel: {display}")

        def _filter_rows(self, text: str) -> None:
            query = (text or "").strip().casefold()
            for row in range(self.table.rowCount()):
                haystack = " ".join(
                    (self.table.item(row, column).text() if self.table.item(row, column) else "")
                    for column in range(self.table.columnCount())
                ).casefold()
                self.table.setRowHidden(row, bool(query) and query not in haystack)

        def _find_override(self, category: str, rawcode: str) -> dict[str, Any]:
            return self.model.data.setdefault(category, {}).setdefault(rawcode, {})

        def _cell_changed(self, row: int, column: int) -> None:
            if self._updating_table or row < 0:
                return
            rawcode_item, category_item = self.table.item(row, 0), self.table.item(row, 1)
            if category_item is None or rawcode_item is None:
                return
            category, rawcode = category_item.text(), rawcode_item.text()
            try:
                current = dict(self._find_override(category, rawcode))
                path_item = self.table.item(row, 2)
                if path_item is not None:
                    _editor_set_entry_path(current, path_item.text())
                scale_item = self.table.item(row, 3)
                z_offset_item = self.table.item(row, 4)
                emissive_item = self.table.item(row, 5)
                if scale_item is not None:
                    _editor_set_entry_number(current, ("scale", "scale_mult"), float(scale_item.text()))
                current["z_offset"] = float(z_offset_item.text()) if z_offset_item else current.get("z_offset", 0.0)
                current["emissive_boost"] = float(emissive_item.text()) if emissive_item else current.get("emissive_boost", 0.0)
                shadow_item = self.table.item(row, 6)
                if shadow_item is not None:
                    shadow_field = next((field for field in ("shadow_cast", "cast_shadow", "static_shadow_caster") if field in current), "shadow_cast")
                    current[shadow_field] = bool(shadow_item.checkState() == Qt.CheckState.Checked)
                if column == 7 or any(field in current for field in ("roughness", "pbr_roughness")):
                    roughness_item = self.table.item(row, 7)
                    if roughness_item is not None:
                        _editor_set_entry_number(current, ("roughness", "pbr_roughness"), float(roughness_item.text()))
                if column == 8 or any(field in current for field in ("metallic", "pbr_metallic")):
                    metallic_item = self.table.item(row, 8)
                    if metallic_item is not None:
                        _editor_set_entry_number(current, ("metallic", "pbr_metallic"), float(metallic_item.text()))
                if column == 9 or any(field in current for field in ("pbr_roughness_bias", "roughness_bias")):
                    bias_item = self.table.item(row, 9)
                    if bias_item is not None:
                        _editor_set_entry_number(current, ("pbr_roughness_bias", "roughness_bias"), float(bias_item.text()))
                if column == 10 or any(field in current for field in ("pbr_metallic_bias", "metallic_bias")):
                    bias_item = self.table.item(row, 10)
                    if bias_item is not None:
                        _editor_set_entry_number(current, ("pbr_metallic_bias", "metallic_bias"), float(bias_item.text()))
                _editor_validate_entry(category, rawcode, current, Path(self.model.asset_root))
                clean = self.model.set_override(category, rawcode, current)
                self.is_dirty = True
                self._updating_table = True
                sorting_enabled = self.table.isSortingEnabled()
                try:
                    self.table.setSortingEnabled(False)
                    display_values = (
                        (2, _editor_entry_path(clean)),
                        (3, self._format_number(_editor_entry_number(clean, ("scale", "scale_mult"), 1.0))),
                        (4, self._format_number(clean.get("z_offset", 0.0))),
                        (5, self._format_number(clean.get("emissive_boost", 0.0))),
                        (7, self._format_number(_editor_entry_number(clean, ("roughness", "pbr_roughness"), 0.65))),
                        (8, self._format_number(_editor_entry_number(clean, ("metallic", "pbr_metallic"), 0.04))),
                        (9, self._format_number(_editor_entry_number(clean, ("pbr_roughness_bias", "roughness_bias"), 0.0))),
                        (10, self._format_number(_editor_entry_number(clean, ("pbr_metallic_bias", "metallic_bias"), 0.0))),
                    )
                    for col, value in display_values:
                        item = self.table.item(row, col)
                        if item is not None:
                            item.setText(str(value))
                finally:
                    self.table.setSortingEnabled(sorting_enabled)
                    self._updating_table = False
                self._set_status(f"Edited {rawcode}")
            except (AttributeError, TypeError, ValueError) as exc:
                self._set_status(str(exc), error=True)
                self.refresh_table()

        def _biome_changed(self, biome: str) -> None:
            self._set_status(f"Biome preset: {self.biome_combo.currentIndex()} — {biome}")

        def add_override(self, category: str = "units", rawcode: str = "ABCD", override: Optional[Mapping[str, Any]] = None, **kwargs: Any) -> bool:
            if category not in self.model.CATEGORIES and isinstance(category, str) and rawcode == "ABCD":
                rawcode, category = category, "units"
            elif category not in self.model.CATEGORIES and isinstance(category, str) and isinstance(rawcode, Mapping) and override is None:
                override, rawcode, category = rawcode, category, "units"
            if isinstance(rawcode, Mapping) and override is None:
                override, rawcode = rawcode, "ABCD"
            values = dict(override) if override is not None else (dict(kwargs) if kwargs else {"path": f"{category}/{rawcode}.glb"})
            values.setdefault("scale", 1.0)
            values.setdefault("z_offset", 0.0)
            values.setdefault("emissive_boost", 0.0)
            values.setdefault("shadow_cast", True)
            values.setdefault("roughness", 0.65)
            values.setdefault("metallic", 0.04)
            values.setdefault("pbr_roughness_bias", 0.0)
            values.setdefault("pbr_metallic_bias", 0.0)
            try:
                _editor_validate_entry(category, rawcode, values, Path(self.model.asset_root))
                self.model.set_override(category, rawcode, values)
            except (TypeError, ValueError) as exc:
                self._set_status(str(exc), error=True)
                return False
            self.is_dirty = True
            self.refresh_table()
            return True

        edit_override = add_override

        set_override = add_override

        def remove_override(self, category: str, rawcode: str) -> bool:
            removed = self.model.remove_override(category, rawcode)
            self.is_dirty |= removed
            if removed:
                self.refresh_table()
                self._set_status(f"Removed {rawcode}")
            return removed

        def save_and_hot_reload(self) -> Optional[Path]:
            try:
                path = self.model.save()
            except (OSError, TypeError, ValueError) as exc:
                self._set_status(f"Save failed: {exc}", error=True)
                return None
            self.is_dirty = False
            self._set_status(f"Saved and hot-reloaded {path.name}")
            self.saved.emit(str(path))
            return path

        def render_preview(self, out_png: os.PathLike[str] | str | None = None, diag_dir: os.PathLike[str] | str | None = None) -> Any:
            output = Path(out_png) if out_png is not None else self.model.path.with_name("asset_override_preview.png")
            diagnostics = Path(diag_dir) if diag_dir is not None else self.model.path.with_name("renderer_diag")
            try:
                if self.is_dirty or not self.model.path.is_file():
                    if self.save_and_hot_reload() is None:
                        return None
                biome = self.biome_combo.currentIndex()
                live_renderer = getattr(self.controller, "render_standalone_preview", None)
                if callable(live_renderer):
                    if hasattr(self.controller, "override_json_path"):
                        self.controller.override_json_path = self.model.path
                    result = live_renderer(
                        biome,
                        int(self.preview_width),
                        int(self.preview_height),
                        diagnostics,
                        force_tier=self.preview_force_tier,
                        warp=bool(self.preview_warp),
                    )
                    command = result.get("command", []) if isinstance(result, Mapping) else []
                    self.preview_result = result
                    if isinstance(result, Mapping):
                        self._apply_telemetry(result.get("telemetry", {}))
                else:
                    command = self.controller.build_standalone_command(biome, output, diagnostics, self.model.path)
                    result = self.controller.start_standalone_preview(biome, output, diagnostics, self.model.path) if hasattr(self.controller, "start_standalone_preview") else command
                    self.preview_result = result if isinstance(result, Mapping) else {"command": command}
                self.preview_requested.emit(list(command))
                self._set_status("64-bit preview started")
                return result
            except (OSError, RuntimeError, TypeError, ValueError) as exc:
                self._set_status(f"Preview failed: {exc}", error=True)
                return None

        def inspect_gbuffer_channels(self) -> Any:
            self.gbuffer_requested.emit()
            channel = self.current_gbuffer_channel
            method = getattr(self.controller, "inspect_gbuffer_channels", None)
            if callable(method):
                try:
                    result = method(channel)
                except TypeError:
                    result = method()
            else:
                telemetry = getattr(self.controller, "telemetry", {})
                paths = getattr(self, "preview_result", {}).get("paths", {}) if isinstance(getattr(self, "preview_result", None), Mapping) else {}
                result = {
                    "channel": channel,
                    "path": paths.get(channel),
                    "gbuffer_4mrt_active": telemetry.get("gbuffer_4mrt_active", False),
                }
            self._set_status(f"G-buffer channel inspected: {channel}")
            return result

        def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
            stop = getattr(self.controller, "stop", None)
            if callable(stop):
                stop()
            if hasattr(self.controller, "telemetry_callback"):
                self.controller.telemetry_callback = self._previous_telemetry_callback
            event.accept()


else:

    class AssetOverrideEditorWidget(_QT_WIDGET_BASE):  # type: ignore[misc]
        """Import-safe placeholder when PySide6 is unavailable."""

        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            raise ImportError("PySide6 is required for AssetOverrideEditorWidget") from _qt_import_error


__all__ = ["AssetOverrideEditorWidget", "BIOME_PRESETS", "DEFAULT_RAWCODES", "GBUFFER_CHANNELS", "GPU_PASS_NAMES"]
