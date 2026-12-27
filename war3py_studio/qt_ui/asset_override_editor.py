"""PySide6 editor for Studio v2.0 asset overrides.

The widget is intentionally usable in an offscreen QApplication.  Validation,
path confinement, and persistence are delegated to :mod:`renderer_x64_bridge`.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping, Optional

from ..core.renderer_x64_bridge import AssetOverrideModel, RendererX64Controller

try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtWidgets import (
        QComboBox,
        QHBoxLayout,
        QLabel,
        QLineEdit,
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
    "Fractured Peaks",
    "Scosglen Marsh",
    "Dark Cathedral",
    "Hawezar Mire",
    "Blood Abyss",
)

DEFAULT_RAWCODES = (
    ("units", "Hpal", "units/Hpal.glb"),
    ("units", "Hamg", "units/Hamg.glb"),
    ("units", "hkni", "units/hkni.glb"),
    ("units", "hfoo", "units/hfoo.glb"),
    ("doodads", "hgtw", "doodads/hgtw.glb"),
    ("doodads", "B001", "doodads/B001.glb"),
)


if Signal is not None:

    class AssetOverrideEditorWidget(QWidget):
        """Searchable table editor with save, preview, and G-buffer actions."""

        saved = Signal(str)
        preview_requested = Signal(list)
        gbuffer_requested = Signal()
        status_changed = Signal(str)

        COLUMNS = ("Rawcode", "Category", "GLB path", "Scale", "Z-offset", "Emissive boost", "Shadow cast")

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
                self.model = AssetOverrideModel(destination, asset_root=asset_root)
            elif isinstance(model, AssetOverrideModel):
                self.model = model
            elif isinstance(model, Mapping):
                destination = Path(override_path) if override_path is not None else Path.cwd() / "asset_override.json"
                self.model = AssetOverrideModel(destination, asset_root=asset_root, data=model)
            else:
                destination = Path(model)
                self.model = AssetOverrideModel(destination, asset_root=asset_root)
                if destination.is_file():
                    self.model.load()
            self.controller = controller or RendererX64Controller()
            self.is_dirty = bool(self.model.dirty)
            self._updating_table = False
            self._build_ui()
            self._ensure_default_rows()
            self.refresh_table()

        def _build_ui(self) -> None:
            self.setObjectName("AssetOverrideEditorWidget")
            self.search_edit = QLineEdit(self)
            self.search_edit.setPlaceholderText("Search Rawcodes or asset paths")
            self.search_edit.textChanged.connect(self._filter_rows)

            self.biome_combo = QComboBox(self)
            self.biome_combo.addItems(list(BIOME_PRESETS))
            self.biome_combo.currentTextChanged.connect(self._biome_changed)

            self.table = QTableWidget(0, len(self.COLUMNS), self)
            self.table.setHorizontalHeaderLabels(list(self.COLUMNS))
            self.table.setSortingEnabled(True)
            self.table.setAlternatingRowColors(True)
            self.table.setEditTriggers(QTableWidget.EditTrigger.DoubleClicked | QTableWidget.EditTrigger.EditKeyPressed)
            self.table.cellChanged.connect(self._cell_changed)

            self.status_label = QLabel("Ready", self)
            self.status_label.setObjectName("assetOverrideStatus")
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
            action_row = QHBoxLayout()
            action_row.addWidget(self.save_button)
            action_row.addWidget(self.preview_button)
            action_row.addWidget(self.gbuffer_button)
            action_row.addStretch(1)
            layout = QVBoxLayout(self)
            layout.addLayout(search_row)
            layout.addWidget(self.table, 1)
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
                        str(override.get("path", "")),
                        self._format_number(override.get("scale", 1.0)),
                        self._format_number(override.get("z_offset", 0.0)),
                        self._format_number(override.get("emissive_boost", 0.0)),
                        "Yes" if override.get("shadow_cast", override.get("cast_shadow", True)) else "No",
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
                current["path"] = path_item.text() if path_item else current.get("path", "")
                current["scale"] = float(self.table.item(row, 3).text())
                current["z_offset"] = float(self.table.item(row, 4).text())
                current["emissive_boost"] = float(self.table.item(row, 5).text())
                shadow_item = self.table.item(row, 6)
                current["shadow_cast"] = bool(shadow_item and shadow_item.checkState() == Qt.CheckState.Checked) or (shadow_item is not None and shadow_item.text().strip().casefold() in {"yes", "true", "1", "on"})
                clean = self.model.set_override(category, rawcode, current)
                self.is_dirty = True
                self._updating_table = True
                try:
                    for col, value in ((2, clean.get("path", "")), (3, self._format_number(clean.get("scale", 1.0))), (4, self._format_number(clean.get("z_offset", 0.0))), (5, self._format_number(clean.get("emissive_boost", 0.0)))):
                        self.table.item(row, col).setText(str(value))
                finally:
                    self._updating_table = False
                self._set_status(f"Edited {rawcode}")
            except (TypeError, ValueError) as exc:
                self._set_status(str(exc), error=True)
                self.refresh_table()

        def _biome_changed(self, biome: str) -> None:
            self._set_status(f"Biome preset: {biome}")

        def add_override(self, category: str = "units", rawcode: str = "ABCD", override: Optional[Mapping[str, Any]] = None, **kwargs: Any) -> bool:
            if category not in self.model.CATEGORIES and isinstance(category, str) and rawcode == "ABCD":
                rawcode, category = category, "units"
            if isinstance(rawcode, Mapping) and override is None:
                override, rawcode = rawcode, "ABCD"
            values = dict(override or kwargs or {"path": f"{category}/{rawcode}.glb"})
            values.setdefault("scale", 1.0)
            values.setdefault("z_offset", 0.0)
            values.setdefault("emissive_boost", 0.0)
            values.setdefault("shadow_cast", True)
            try:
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
                command = self.controller.build_standalone_command(self.biome_combo.currentText(), output, diagnostics, self.model.path)
                self.preview_requested.emit(list(command))
                result = self.controller.start_standalone_preview(self.biome_combo.currentText(), output, diagnostics, self.model.path) if hasattr(self.controller, "start_standalone_preview") else command
                self._set_status("64-bit preview started")
                return result
            except (OSError, TypeError, ValueError) as exc:
                self._set_status(f"Preview failed: {exc}", error=True)
                return None

        def inspect_gbuffer_channels(self) -> Any:
            self.gbuffer_requested.emit()
            method = getattr(self.controller, "inspect_gbuffer_channels", None)
            if callable(method):
                result = method()
            else:
                result = {"gbuffer_4mrt_active": self.controller.telemetry.get("gbuffer_4mrt_active", False)}
            self._set_status("G-buffer channels inspected")
            return result

        def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt naming
            stop = getattr(self.controller, "stop", None)
            if callable(stop):
                stop()
            event.accept()


else:

    class AssetOverrideEditorWidget(_QT_WIDGET_BASE):  # type: ignore[misc]
        """Import-safe placeholder when PySide6 is unavailable."""

        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            raise ImportError("PySide6 is required for AssetOverrideEditorWidget") from _qt_import_error


__all__ = ["AssetOverrideEditorWidget", "BIOME_PRESETS", "DEFAULT_RAWCODES"]
