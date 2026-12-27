"""LookDev panel integration for the built-in Diablo 4 cinematic presets."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any, Optional

from ..core.modern_fx_presets import DIABLO4_PRESETS, DIABLO4_PRESET_NAMES, get_preset
from ..core import render_preset_library
from .modern_lookdev_panel import BIOME_MOODS, MOODS, QtModernLookdevPanel

try:
    from PySide6.QtWidgets import QComboBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
except ImportError:  # pragma: no cover - the base panel has the same optional runtime dependency
    QComboBox = QGroupBox = QHBoxLayout = QLabel = QPushButton = QVBoxLayout = None


_PRESET_LABELS = {
    "diablo4_sanctuary_crypt": "Diablo 4 · Sanctuary Crypt",
    "diablo4_scosglen_moor": "Diablo 4 · Scosglen Moor",
    "diablo4_fractured_peaks": "Diablo 4 · Fractured Peaks",
    "diablo4_helltide_bloodmoon": "Diablo 4 · Helltide Blood Moon",
}
_UNSET = object()


def _config_from_preset(preset_id: str) -> dict[str, Any]:
    aliases = getattr(render_preset_library, "BIOME_PRESET_ALIASES", {})
    if isinstance(aliases, Mapping):
        preset_id = aliases.get(preset_id, preset_id)
    if preset_id in BIOME_MOODS:
        return copy.deepcopy(BIOME_MOODS[preset_id])
    preset = get_preset(preset_id)
    render = preset["render_params"]
    v060 = preset["v060_config"]
    base = copy.deepcopy(MOODS["diablo_iv_gothic"])
    base.update(
        {
            "mood_id": "diablo_iv_gothic",
            "tone_mapper": "AgX",
            "fxaa": {"enabled": int(v060["aa_mode"]) >= 1, "subpixel": 0.75},
            "sscs": {
                "enabled": True,
                "strength": float(v060["csm_shadow_strength"]) / 100.0,
                "sun_angle": 45.0,
            },
            "hbao": {"enabled": True, "strength": min(1.0, float(render["ssao_strength"]) / 2.0)},
            "god_rays": {
                "enabled": int(v060["volumetric_light"]) > 0,
                "intensity": float(v060["volumetric_light"]) / 100.0,
            },
            "ssr": {
                "enabled": int(v060["water_reflection"]) > 0,
                "strength": float(v060["water_reflection"]) / 100.0,
            },
            "csm_shadow_strength": int(v060["csm_shadow_strength"]),
            "pbr_strength": int(v060["pbr_strength"]),
            "aa_mode": int(v060["aa_mode"]),
            "grass_density": int(v060["grass_density"]),
            "volumetric_light": int(v060["volumetric_light"]),
            "water_reflection": int(v060["water_reflection"]),
            "agx_tonemap": bool(v060["agx_tonemap"]),
            "lut": f"diablo4_{preset_id.rsplit('_', 1)[-1]}",
            "cas": float(render["cas_sharpness"]),
            "bloom": "cinematic",
            "volumetric": "amber" if float(v060["volumetric_light"]) < 85 else "blood",
            "lighting_profile": preset_id,
            "passthrough": False,
            "split_compare": 0.5,
        }
    )
    return base


class QtSceneLookdevPanel(QtModernLookdevPanel):
    """QtModernLookdevPanel with Diablo 4 preset selection and shortcuts."""

    diablo4_presets = DIABLO4_PRESETS
    preset_names = DIABLO4_PRESET_NAMES
    biome_presets = render_preset_library.BIOME_PRESETS
    biome_preset_names = render_preset_library.BIOME_PRESET_NAMES
    x64_biome_presets = getattr(render_preset_library, "X64_BIOME_PRESETS", {})

    def __init__(
        self,
        *args: Any,
        bridge: Any = _UNSET,
        parent: Optional[Any] = None,
    ) -> None:
        # Accept both the base-panel order ``(bridge, parent)`` and the host
        # loader order ``(parent, bridge=...)`` used by optional UI tabs.
        if len(args) > 2:
            raise TypeError("QtSceneLookdevPanel accepts at most two positional arguments")
        if len(args) == 2:
            if bridge is not _UNSET or parent is not None:
                raise TypeError("positional and keyword panel arguments overlap")
            bridge, parent = args
        elif len(args) == 1:
            if bridge is _UNSET and parent is None:
                bridge = args[0]
            elif bridge is _UNSET:
                bridge = args[0]
            elif parent is None:
                parent = args[0]
            else:
                raise TypeError("positional parent overlaps the parent keyword")
        if bridge is _UNSET:
            bridge = None
        super().__init__(bridge=bridge, parent=parent)
        self._selected_preset_id = DIABLO4_PRESET_NAMES[0] if DIABLO4_PRESET_NAMES else ""
        self.preset_combo = None
        self.diablo4_preset_combo = None
        self.preset_buttons: dict[str, Any] = {}
        self._build_diablo4_controls()

    def _build_diablo4_controls(self) -> None:
        if QGroupBox is None or self.preset_combo is not None:
            return
        group = QGroupBox("Diablo 4 cinematic presets", self)
        group_layout = QVBoxLayout(group)
        row = QHBoxLayout()
        row.addWidget(QLabel("Preset", group))
        combo = QComboBox(group)
        for preset_id in DIABLO4_PRESET_NAMES:
            combo.addItem(_PRESET_LABELS.get(preset_id, preset_id), preset_id)
        combo.currentIndexChanged.connect(self._on_preset_index_changed)
        row.addWidget(combo, 1)
        apply_button = QPushButton("Apply", group)
        apply_button.clicked.connect(self._apply_selected_preset)
        row.addWidget(apply_button)
        group_layout.addLayout(row)
        shortcuts = QHBoxLayout()
        for preset_id in DIABLO4_PRESET_NAMES:
            label = _PRESET_LABELS.get(preset_id, preset_id)
            button = QPushButton(label, group)
            button.setToolTip(label)
            button.setProperty("preset_id", preset_id)
            button.clicked.connect(self._on_shortcut_clicked)
            shortcuts.addWidget(button)
            self.preset_buttons[preset_id] = button
        group_layout.addLayout(shortcuts)
        self.preset_combo = combo
        self.diablo4_preset_combo = combo
        root_layout = self.layout()
        if root_layout is not None:
            root_layout.insertWidget(max(0, root_layout.count() - 1), group)
        else:
            group.setParent(self)

    def _on_shortcut_clicked(self, _checked: bool = False) -> None:
        button = self.sender()
        preset_id = button.property("preset_id") if button is not None else None
        if isinstance(preset_id, str):
            self.apply_preset(preset_id)

    def _on_preset_index_changed(self, index: int) -> None:
        if self.preset_combo is not None and index >= 0:
            value = self.preset_combo.itemData(index)
            if isinstance(value, str) and value in DIABLO4_PRESETS:
                self._selected_preset_id = value

    def _apply_selected_preset(self) -> dict[str, Any]:
        return self.apply_preset(self._selected_preset_id)

    def apply_preset(self, preset_id: str, *, dispatch: bool = True) -> dict[str, Any]:
        if isinstance(preset_id, int) and not isinstance(preset_id, bool):
            return self.apply_x64_biome_preset(preset_id, dispatch=dispatch)
        aliases = getattr(render_preset_library, "BIOME_PRESET_ALIASES", {})
        if isinstance(preset_id, str) and isinstance(aliases, Mapping):
            preset_id = aliases.get(preset_id, preset_id)
        if preset_id in BIOME_MOODS:
            return self.apply_biome_preset(preset_id, dispatch=dispatch)
        if preset_id not in DIABLO4_PRESETS:
            raise KeyError(preset_id)
        config = _config_from_preset(preset_id)
        for card in getattr(self, "biome_cards", {}).values():
            block_signals = getattr(card, "blockSignals", None)
            previous_blocked = block_signals(True) if callable(block_signals) else None
            try:
                card.setChecked(False)
            finally:
                if callable(block_signals):
                    block_signals(bool(previous_blocked))
        result = self._apply_config(config, dispatch=dispatch)
        self._selected_preset_id = preset_id
        if self.preset_combo is not None:
            index = self.preset_combo.findData(preset_id)
            if index >= 0 and self.preset_combo.currentIndex() != index:
                self.preset_combo.blockSignals(True)
                try:
                    self.preset_combo.setCurrentIndex(index)
                finally:
                    self.preset_combo.blockSignals(False)
        return result if isinstance(result, dict) else self.export_config()

    def apply_biome_preset(self, preset_id: str, *, dispatch: bool = True) -> dict[str, Any]:
        """Apply a v0.7.0 biome preset through the shared modern panel controls."""
        return super().apply_biome_preset(preset_id, dispatch=dispatch)

    export_map_render_config = QtModernLookdevPanel.export_map_render_config
    export_x64_lookdev_preset = QtModernLookdevPanel.export_x64_lookdev_preset
    export_x64_lookdev_preset_to_directory = QtModernLookdevPanel.export_x64_lookdev_preset_to_directory
    apply_x64_biome_preset = QtModernLookdevPanel.apply_x64_biome_preset

    load_preset = apply_preset
    apply_diablo4_preset = apply_preset

    def load_config(self, cfg: Mapping[str, Any]) -> dict[str, Any]:
        if isinstance(cfg, Mapping) and (
            "x64_lookdev" in cfg or "x64_config" in cfg or
            cfg.get("takeover_mode") == 3 or "sun_elevation_deg" in cfg
        ):
            return super().load_config(cfg)
        if isinstance(cfg, Mapping) and "preset_id" in cfg:
            preset_id = cfg["preset_id"]
            if not isinstance(preset_id, str):
                return super().load_config(cfg)
            aliases = getattr(render_preset_library, "BIOME_PRESET_ALIASES", {})
            if isinstance(aliases, Mapping):
                preset_id = aliases.get(preset_id, preset_id)
            merged = _config_from_preset(preset_id)
            merged.update({key: copy.deepcopy(value) for key, value in cfg.items() if key != "preset_id"})
            result = super().load_config(merged)
            self._selected_preset_id = preset_id
            if self.preset_combo is not None:
                index = self.preset_combo.findData(preset_id)
                if index >= 0 and self.preset_combo.currentIndex() != index:
                    self.preset_combo.blockSignals(True)
                    try:
                        self.preset_combo.setCurrentIndex(index)
                    finally:
                        self.preset_combo.blockSignals(False)
            return result
        return super().load_config(cfg)


SceneLookdevPanel = QtSceneLookdevPanel
QtModernSceneLookdevPanel = QtSceneLookdevPanel


__all__ = [
    "DIABLO4_PRESETS",
    "DIABLO4_PRESET_NAMES",
    "QtSceneLookdevPanel",
    "QtModernSceneLookdevPanel",
    "SceneLookdevPanel",
]
