"""Eight multi-phase War3PyStudio ultimate VFX blueprints.

The pack keeps render tracks compatible with :mod:`mmrfx_composer` and stores
authoring-only simulation data beside them.  All calculations are deterministic
and use only the Python standard library.
"""

from __future__ import annotations

import copy
import json
import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .mmrfx_composer import (
    MMRFX_MAX_ASSET_BYTES,
    ValidationResult,
    build_mmrfx_v2_doc,
    estimate_mmrfx_memory_bytes,
    validate_mmrfx_v2_doc,
)
from .vfx_engine import (
    clamp_hdr_thermal_core,
    clamp_linear_hdr_safety,
    export_to_x64_vfx_event,
    LINEAR_HDR_SAFETY_MIN,
    LINEAR_HDR_SAFETY_MAX,
    MAX_PARTICLES,
    validate_hdr_thermal_core,
    validate_linear_hdr_vfx,
)


QUALITY_TIERS = ("low", "medium", "high", "ultra")
TIER_SCALE_FACTORS = {"low": 0.40, "medium": 0.70, "high": 1.00, "ultra": 1.25}
_TIER_LIGHT_FACTORS = {"low": 0.40, "medium": 0.70, "high": 1.00, "ultra": 1.00}
_PHASE_CUES = ("telegraph", "charge", "impact", "aftermath")
_HDR_CORE_MAX = 4.5
_DARK4_HDR_CORE_MIN = LINEAR_HDR_SAFETY_MIN
_DARK4_HDR_CORE_MAX = LINEAR_HDR_SAFETY_MAX
_DIABLO4_HERO_CLASSES = (
    "barbarian", "sorcerer", "rogue", "druid", "necromancer", "spiritborn",
    "paladin", "monk", "crusader", "demon_hunter", "blood_knight", "rune_master",
    "witch_doctor", "assassin", "amazon",
)
_BOSS_CALAMITIES = ("ashava_plague", "duriel_rot", "andariel_torment")


@dataclass(frozen=True)
class BlueprintProfile:
    """Performance estimates for one blueprint.

    ``__getitem__`` and ``to_dict`` make the result convenient for both Python
    callers and JSON-oriented tooling.
    """

    name: str
    peak_simultaneous_particles: int
    peak_vertex_count: int
    estimated_overdraw_factor: float
    peak_dynamic_lights: int
    serialized_memory_bytes: int
    performance_grade: str

    @property
    def estimated_particles(self) -> int:
        return self.peak_simultaneous_particles

    @property
    def estimated_bytes(self) -> int:
        return self.serialized_memory_bytes

    @property
    def peak_particles(self) -> int:
        return self.peak_simultaneous_particles

    @property
    def peak_vertices(self) -> int:
        return self.peak_vertex_count

    @property
    def overdraw_factor(self) -> float:
        return self.estimated_overdraw_factor

    @property
    def peak_overdraw(self) -> float:
        return self.estimated_overdraw_factor

    @property
    def peak_lights(self) -> int:
        return self.peak_dynamic_lights

    @property
    def memory_bytes(self) -> int:
        return self.serialized_memory_bytes

    @property
    def grade(self) -> str:
        return self.performance_grade

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "peak_simultaneous_particles": self.peak_simultaneous_particles,
            "estimated_particles": self.estimated_particles,
            "peak_particles": self.peak_particles,
            "peak_vertex_count": self.peak_vertex_count,
            "peak_vertices": self.peak_vertices,
            "estimated_overdraw_factor": self.estimated_overdraw_factor,
            "peak_overdraw": self.estimated_overdraw_factor,
            "overdraw_factor": self.overdraw_factor,
            "peak_dynamic_lights": self.peak_dynamic_lights,
            "peak_lights": self.peak_lights,
            "serialized_memory_bytes": self.serialized_memory_bytes,
            "estimated_bytes": self.estimated_bytes,
            "memory_bytes": self.memory_bytes,
            "performance_grade": self.performance_grade,
            "grade": self.grade,
        }

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.to_dict().get(key, default)


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _phase_timeline() -> list[dict[str, Any]]:
    windows = ((0.0, 0.75), (0.75, 1.25), (2.0, 0.45), (2.45, 2.0))
    return [
        {"cue": cue, "start": start, "duration": duration, "weight": 1.0}
        for cue, (start, duration) in zip(_PHASE_CUES, windows)
    ]


def _track_layers(spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Create all four MMRFX track kinds with deliberate phase windows."""
    primary, glow, accent = spec["colors"]
    return [
        {
            "delay": 0.0, "duration": 0.75, "phase": "telegraph", "burst": 18,
            "rate": 12.0, "life": [0.30, 0.65], "size": [8.0, 18.0],
            "speed": [8.0, 26.0], "hdr_intensity": 2.2, "particle_count": 72,
            "vertex_count": 288, "overdraw_factor": 1.35, "colors": [primary, glow, accent],
        },
        {
            "delay": 0.75, "duration": 1.70, "phase": "charge", "burst": 54,
            "rate": 28.0, "life": [0.45, 1.25], "size": [10.0, 32.0],
            "speed": [18.0, 82.0], "vortex": 24.0, "hdr_intensity": 3.7,
            "particle_count": 260, "vertex_count": 1040, "overdraw_factor": 1.70,
            "colors": [primary, glow, accent],
        },
        {
            "delay": 2.0, "duration": 0.45, "phase": "impact", "burst": 96,
            "rate": 42.0, "life": [0.25, 0.80], "size": [14.0, 46.0],
            "speed": [90.0, 320.0], "spread_deg": 360.0, "hdr_intensity": 4.5,
            "particle_count": 240, "vertex_count": 960, "overdraw_factor": 2.45,
            "colors": [primary, glow, accent],
        },
        {
            "delay": 2.45, "duration": 2.0, "phase": "aftermath", "burst": 34,
            "rate": 14.0, "life": [0.80, 2.10], "size": [12.0, 36.0],
            "speed": [4.0, 22.0], "gravity": 4.0, "hdr_intensity": 1.8,
            "particle_count": 120, "vertex_count": 480, "overdraw_factor": 1.20,
            "colors": [primary, glow, accent],
        },
        {
            "delay": 0.75, "duration": 1.65, "phase": "charge", "mode": "projectile",
            "life": 0.8, "width": 28.0, "width_tail": 7.0, "subdiv": 6,
            "hdr_intensity": 4.0, "vertex_count": 768, "overdraw_factor": 1.25,
            "color_head": primary, "color_tail": accent, "offset": [0.0, 0.0, 22.0],
            "type_hint": "ribbon",
        },
        {
            "delay": 2.0, "duration": 0.45, "phase": "impact", "mode": "energy",
            "width": 18.0, "segments": 14, "branches": 3, "jitter": 4.0,
            "jitter_hz": 5.0, "hdr_intensity": 4.5, "vertex_count": 1190,
            "overdraw_factor": 2.1, "color_core": primary, "color_glow": glow,
            "end_offset": [0.0, 0.0, 320.0], "type_hint": "beam",
        },
        {
            "delay": 2.0, "duration": 0.9, "phase": "impact", "inner_radius": [12.0, 150.0],
            "outer_radius": [26.0, 190.0], "segments": 64, "hdr_intensity": 4.25,
            "distortion_strength": 0.55, "dissolve_edge_width": 0.08, "polar_uv": True,
            "vertex_count": 128, "overdraw_factor": 1.9, "colors": [primary, accent],
            "type_hint": "ring",
        },
        {
            "delay": 2.45, "duration": 1.7, "phase": "aftermath", "inner_radius": [24.0, 180.0],
            "outer_radius": [42.0, 230.0], "segments": 56, "hdr_intensity": 2.4,
            "distortion_strength": 0.28, "vertex_count": 112, "overdraw_factor": 1.35,
            "colors": [glow, accent], "type_hint": "ring",
        },
    ]


def _build_blueprint(name: str, spec: Mapping[str, Any]) -> dict[str, Any]:
    layers = _track_layers(spec)
    for index, layer in enumerate(layers):
        delay = float(layer.get("delay", 0.0))
        duration = float(layer.get("duration", 0.001))
        layer["emission_delay"] = delay
        layer["keyframes"] = [
            {"time": delay, "value": 0.0, "curve": "ease_in", "interpolation": "ease_in"},
            {"time": delay + duration * 0.45, "value": 1.0, "curve": "smooth", "interpolation": "smooth"},
            {"time": delay + duration, "value": 0.0, "curve": "ease_out", "interpolation": "ease_out"},
        ]
        layer["track_index"] = index
    emitters = [dict(item) for item in layers[:4]]
    ribbons = [dict(layers[4])]
    beams = [dict(layers[5])]
    rings = [dict(layers[6]), dict(layers[7])]
    for item in ribbons + beams + rings:
        item.pop("type_hint", None)
    duration = 4.45
    phase_data = _phase_timeline()
    lights = [
        {"name": f"{name}_telegraph", "type": "point", "position": [0.0, 0.0, 0.0], "delay": 0.0, "duration": 0.75, "radius": 180.0, "intensity": 2.4, "color": spec["colors"][0], "fullscreen": False},
        {"name": f"{name}_impact", "type": "point", "position": [0.0, 0.0, 0.0], "delay": 2.0, "duration": 0.65, "radius": 220.0, "intensity": 4.5, "color": spec["colors"][1], "fullscreen": False},
        {"name": f"{name}_aftermath", "type": "point", "position": [0.0, 0.0, 0.0], "delay": 2.45, "duration": 1.9, "radius": 240.0, "intensity": 3.0, "color": spec["colors"][2], "fullscreen": False},
    ]
    doc = build_mmrfx_v2_doc(
        name,
        duration=duration,
        emitters=emitters,
        ribbons=ribbons,
        beams=beams,
        rings=rings,
        distortions=[
            {"name": "shockwave_distortion", "delay": 2.0, "duration": 0.8, "radius": 320.0, "strength": 0.62},
            {"name": "heat_haze_distortion", "delay": 2.45, "duration": 1.6, "radius": 260.0, "strength": 0.25},
        ],
        sub_emitters=[
            {"name": "impact_sparks", "children": []},
            {"name": "afterglow_motes", "children": []},
        ],
        lights=lights,
        meta={
            "school": spec["school"],
            "hero_ultimate": True,
            "phases": copy.deepcopy(phase_data),
            "gpu_budget": {"target_fps": 60, "max_overdraw": 8.0},
        },
    )
    doc["preset_id"] = name
    doc["version"] = "0.6.0"
    doc["vfx_version"] = "0.6.0"
    doc["timeline"] = copy.deepcopy(phase_data)
    doc["phases"] = copy.deepcopy(phase_data)
    doc["force_fields"] = [
        {"type": "vortex", "phase": "charge", "strength": 36.0, "radius": 220.0, "axis": [0.0, 0.0, 1.0]},
        {"type": "radial_impulse", "phase": "impact", "strength": 420.0, "radius": 330.0, "axis": [0.0, 0.0, 1.0]},
        {"type": "turbulence", "phase": "aftermath", "strength": 18.0, "radius": 280.0, "frequency": 2.5},
    ]
    doc["procedural_meshes"] = [
        {"type": "energy_pillar", "phase": "impact", "height": 420.0, "radius": 42.0, "segments": 24, "vertex_count": 576},
        {"type": "shield_dome", "phase": "telegraph", "radius": 220.0, "segments": 32, "vertex_count": 1024},
        {"type": "cyclone_funnel", "phase": "charge", "height": 260.0, "radius": 150.0, "segments": 28, "vertex_count": 840},
        {"type": "slash_crescent", "phase": "impact", "radius": 260.0, "segments": 20, "vertex_count": 400},
    ]
    doc["ground_runes"] = [
        {"name": "telegraph_rune", "phase": "telegraph", "delay": 0.0, "duration": 2.1, "radius": 170.0, "animated": True, "rotation_speed": 1.4, "opacity": [0.0, 1.0, 0.0]},
        {"name": "aftermath_rune", "phase": "aftermath", "delay": 2.45, "duration": 2.0, "radius": 260.0, "animated": True, "rotation_speed": -0.8, "opacity": [0.0, 0.75, 0.0]},
    ]
    doc["light_envelopes"] = [
        {"name": light["name"], "type": "point", "position": [0.0, 0.0, 0.0], "delay": light["delay"], "duration": light["duration"], "radius": light["radius"], "intensity": [0.0, light["intensity"], 0.0], "color": light["color"]}
        for light in lights
    ]
    doc["meshes"] = copy.deepcopy(doc["procedural_meshes"])
    doc["rune_decals"] = copy.deepcopy(doc["ground_runes"])
    doc["dynamic_lights"] = copy.deepcopy(doc["light_envelopes"])
    doc["light_bindings"] = [
        {
            "name": f"{name}_light_bind",
            "type": "point_light",
            "mode": "world_3d",
            "source": "layers[2]",
            "target": "lights[1]",
            "position": [0.0, 0.0, 0.0],
            "keyframes": [
                {"time": 2.0, "value": [0.0, 0.0, 0.0], "curve": "smooth"},
                {"time": 2.45, "value": [0.0, 0.0, 18.0], "curve": "ease_out"},
            ],
        }
    ]
    doc["dynamic_point_lights"] = copy.deepcopy(doc["light_bindings"])
    doc["decal_bindings"] = [
        {
            "name": f"{name}_ground_decal_bind",
            "type": "ground_decal",
            "mode": "ground_projected",
            "source": "layers[6]",
            "target": "ground_runes[1]",
            "normal": [0.0, 0.0, 1.0],
            "height_offset": 0.02,
            "keyframes": [
                {"time": 2.0, "value": 0.0, "curve": "ease_in"},
                {"time": 2.45, "value": 1.0, "curve": "smooth"},
                {"time": 4.45, "value": 0.0, "curve": "ease_out"},
            ],
        }
    ]
    doc["ground_decal_bindings"] = copy.deepcopy(doc["decal_bindings"])
    return doc


_SPECS = {
    "apocalypse_meteor_cataclysm": {"school": "fire_abyss", "colors": ("#FFF2C2FF", "#FF5428FF", "#2A0810FF")},
    "thunder_god_judgment": {"school": "storm", "colors": ("#D7EEFFFF", "#5AA8FFFF", "#24185CFF")},
    "glacial_epoch_shatter": {"school": "frost", "colors": ("#E8FFFFFF", "#72D9FFFF", "#193A78FF")},
    "solar_archangel_ascension": {"school": "solar_holy", "colors": ("#FFF0B8FF", "#FFD36AFF", "#B54AFFFF")},
    "void_singularity_collapse": {"school": "void", "colors": ("#E5C8FFFF", "#8E4DFFFF", "#080311FF")},
    "crimson_blade_tempest": {"school": "blood_wind", "colors": ("#FFE5C7FF", "#E42E52FF", "#3D0614FF")},
    "emerald_world_tree_bloom": {"school": "nature", "colors": ("#E9FFD8FF", "#48E48AFF", "#125C3AFF")},
    "abyssal_dragon_breath": {"school": "dragon_abyss", "colors": ("#FFF0C2FF", "#FF6C35FF", "#350719FF")},
}

# Diablo IV inspired, deliberately restrained linear-HDR library.  These names
# are additive to the original ultimate pack so existing callers keep their
# historical eight-blueprint ordering.
_DARK4_SPECS = {
    "blood_moon_cleave": {"school": "blood_wind", "hero_class": "barbarian", "colors": ("#D9A08AFF", "#9A2438FF", "#260711FF")},
    "frost_nova_ring": {"school": "frost", "hero_class": "sorcerer", "colors": ("#B9D8E8FF", "#4E8FA8FF", "#13283AFF")},
    "abyss_meteor_storm": {"school": "fire_abyss", "hero_class": "demon_hunter", "colors": ("#D8B28AFF", "#C0442FFF", "#260A0EFF")},
    "celestial_judgment_beam": {"school": "solar_holy", "hero_class": "paladin", "colors": ("#E5D7A8FF", "#B99A4AFF", "#30264AFF")},
    "void_vortex_portal": {"school": "void", "hero_class": "witch_doctor", "colors": ("#B7A3CFFF", "#68439AFF", "#100A1CFF")},
    "chain_storm": {"school": "storm", "hero_class": "monk", "colors": ("#A9C4D8FF", "#527EA0FF", "#17263FFF")},
    "scorch_ground_decal": {"school": "fire_abyss", "hero_class": "rogue", "colors": ("#B78762FF", "#6B3020FF", "#1A0D0AFF")},
    "holy_judgment_pillar": {"school": "solar_holy", "hero_class": "crusader", "colors": ("#E8D8A8FF", "#D1A84EFF", "#33243FFF")},
    "shadow_vortex": {"school": "shadow", "hero_class": "assassin", "colors": ("#B19AC8FF", "#5C3B83FF", "#110B1AFF")},
    "chain_lightning_storm": {"school": "storm", "hero_class": "rune_master", "colors": ("#B9E5FFFF", "#589DFFFF", "#1B2858FF")},
    "toxic_marsh_fog": {"school": "poison", "hero_class": "witch_doctor", "colors": ("#B7D68AFF", "#5C973CFF", "#142614FF")},
    "frost_crack_decal": {"school": "frost", "hero_class": "druid", "colors": ("#D8F3FFFF", "#6DBBD0FF", "#152C45FF")},
    "temple_brazier_warmth": {"school": "sanctuary_fire", "hero_class": "blood_knight", "colors": ("#F0C38AFF", "#B8623AFF", "#2B120CFF")},
    "soul_siphon_beam": {"school": "soul_void", "hero_class": "necromancer", "colors": ("#C5B4E8FF", "#8060B5FF", "#1A102BFF")},
    "necromancer_bone_spear": {"school": "bone", "hero_class": "necromancer", "colors": ("#E5D6B5FF", "#B99C6DFF", "#281E16FF")},
    "druid_earthen_cataclysm": {"school": "nature_earth", "hero_class": "druid", "colors": ("#D6C79DFF", "#8C6A3DFF", "#1B1710FF")},
    "spiritborn_quill_volley": {"school": "spirit", "hero_class": "spiritborn", "colors": ("#C5E7C0FF", "#6EA979FF", "#142B1CFF")},
    "boss_ashava_plague": {"school": "boss_poison", "hero_class": "boss", "boss_calamity": "ashava_plague", "colors": ("#B5C184FF", "#54733CFF", "#111C14FF")},
    "boss_duriel_rot": {"school": "boss_rot", "hero_class": "boss", "boss_calamity": "duriel_rot", "colors": ("#D1B07CFF", "#8F552FFF", "#24130DFF")},
    "boss_andariel_torment": {"school": "boss_torment", "hero_class": "boss", "boss_calamity": "andariel_torment", "colors": ("#D8A0B8FF", "#8C3E68FF", "#230F1BFF")},
}

_DIABLO4_X64_SPECS = {
    "brazier_embers_x64": {
        "school": "sanctuary_fire", "hero_class": "blood_knight",
        "colors": ("#FFD19AFF", "#D9824CFF", "#2B0F0AFF"),
        "x64_event": {"kind": 65, "flags": 8, "archetype": "brazier_fire", "radius": 3.5, "intensity": 2.6, "duration_sec": 3.2, "color_rgba": "#FFD19AFF"},
        "x64_dynamic_light": {"radius": 5.5, "intensity": 1.8, "duration": 2.8, "color": "#FFD19AFF"},
    },
    "arcane_chain_lightning_x64": {
        "school": "storm", "hero_class": "sorcerer",
        "colors": ("#C9E8FFFF", "#6EA5FFFF", "#17256FFF"),
        "x64_event": {"kind": 3, "flags": 2, "archetype": "chain_lightning", "radius": 8.0, "intensity": 3.6, "duration_sec": 1.6, "color_rgba": "#C9E8FFFF"},
        "x64_dynamic_light": {"radius": 8.0, "intensity": 2.4, "duration": 0.7, "color": "#6EA5FFFF"},
    },
    "inferno_meteor_x64": {
        "school": "fire_abyss", "hero_class": "demon_hunter",
        "colors": ("#FFE0A3FF", "#FF5B2EFF", "#3B0A06FF"),
        "x64_event": {"kind": 17, "flags": 1, "archetype": "meteor", "radius": 10.0, "intensity": 3.6, "duration_sec": 2.4, "color_rgba": "#FFE0A3FF"},
        "x64_dynamic_light": {"radius": 12.0, "intensity": 3.6, "duration": 1.2, "color": "#FF5B2EFF"},
    },
    "frost_nova_shards_x64": {
        "school": "frost", "hero_class": "sorcerer",
        "colors": ("#E8FFFFFF", "#76D9FFFF", "#1D4E7CFF"),
        "x64_event": {"kind": 33, "flags": 4, "archetype": "frost_nova", "radius": 7.0, "intensity": 3.2, "duration_sec": 1.8, "color_rgba": "#E8FFFFFF"},
        "x64_dynamic_light": {"radius": 9.0, "intensity": 2.4, "duration": 0.9, "color": "#76D9FFFF"},
    },
    "crimson_blood_mist_x64": {
        "school": "blood_wind", "hero_class": "necromancer",
        "colors": ("#FFD0C8FF", "#D92745FF", "#410612FF"),
        "x64_event": {"kind": 65, "flags": 6, "archetype": "blood_slash", "radius": 6.0, "intensity": 2.8, "duration_sec": 3.4, "color_rgba": "#D92745FF"},
        "x64_dynamic_light": {"radius": 8.0, "intensity": 1.4, "duration": 2.2, "color": "#D92745FF"},
    },
    "sanctuary_holy_pillar_x64": {
        "school": "solar_holy", "hero_class": "paladin",
        "colors": ("#FFF5C7FF", "#F2C35EFF", "#6A3BA0FF"),
        "x64_event": {"kind": 97, "flags": 9, "archetype": "holy_sanctuary", "radius": 5.0, "intensity": 3.6, "duration_sec": 2.8, "color_rgba": "#FFF5C7FF"},
        "x64_dynamic_light": {"radius": 7.0, "intensity": 2.8, "duration": 2.0, "color": "#F2C35EFF"},
    },
}
_DARK4_SPECS.update(_DIABLO4_X64_SPECS)


ULTIMATE_BLUEPRINTS = {name: _build_blueprint(name, spec) for name, spec in _SPECS.items()}
BUILTIN_ULTIMATE_BLUEPRINTS = ULTIMATE_BLUEPRINTS
VFX_ULTIMATE_BLUEPRINTS = ULTIMATE_BLUEPRINTS


_DARK4_ARCHETYPE_PROFILES: dict[str, dict[str, Any]] = {
    "blood_moon_cleave": {"id": "blood_moon_cleave", "geometry": "blood_slash_arc", "telegraph": "crescent", "avoid_solid_column": True},
    "frost_nova_ring": {"id": "frost_nova_ring", "geometry": "radial_ice_shards", "telegraph": "frost_ring", "avoid_solid_column": True},
    "abyss_meteor_storm": {"id": "abyss_meteor_storm", "geometry": "falling_meteor_core", "telegraph": "impact_crater", "avoid_solid_column": True},
    "celestial_judgment_beam": {"id": "celestial_judgment_beam", "geometry": "soft_light_beam", "telegraph": "sanctuary_rune", "avoid_solid_column": True},
    "holy_judgment_pillar": {"id": "holy_judgment_pillar", "geometry": "segmented_light_column", "telegraph": "pillar_rune", "avoid_solid_column": True},
    "shadow_vortex": {"id": "shadow_vortex", "geometry": "spiral_void_funnel", "telegraph": "ground_vortex", "avoid_solid_column": True},
    "chain_lightning_storm": {"id": "chain_lightning_storm", "geometry": "branching_arc_chain", "telegraph": "storm_nodes", "avoid_solid_column": True},
    "temple_brazier_warmth": {"id": "temple_brazier_warmth", "geometry": "gothic_brazier_flame", "telegraph": "warm_embers", "avoid_solid_column": True},
    "scorch_ground_decal": {"id": "scorch_ground_decal", "geometry": "ground_burn_decal", "telegraph": "heat_cracks", "avoid_solid_column": True},
}


def _build_dark4_blueprint(name: str, spec: Mapping[str, Any]) -> dict[str, Any]:
    document = _build_blueprint(name, spec)
    document = clamp_linear_hdr_safety(document)
    for index, layer in enumerate(document.get("layers", [])):
        if isinstance(layer, dict):
            layer["particle_area_ratio"] = min(0.22, 0.08 + index * 0.018)
            layer["thermal_brightness"] = max(_DARK4_HDR_CORE_MIN, min(_DARK4_HDR_CORE_MAX, float(layer.get("hdr_intensity", _DARK4_HDR_CORE_MIN))))
            layer["thermal_blend_mode"] = layer.get("blend", "additive")
    meta = document.setdefault("meta", {})
    meta["style"] = "diablo4_dark"
    meta["linear_hdr_safety_max"] = _DARK4_HDR_CORE_MAX
    meta["hero_class"] = spec.get("hero_class", "universal")
    meta["hero_classes"] = list(_DIABLO4_HERO_CLASSES)
    meta["boss_calamities"] = list(_BOSS_CALAMITIES)
    meta["boss_linkage"] = {
        "enabled": bool(spec.get("boss_calamity")),
        "calamity": spec.get("boss_calamity"),
        "target": "meta.boss_calamity",
    }
    document["boss_linkage"] = copy.deepcopy(meta["boss_linkage"])
    document["hero_linkage"] = {"classes": list(_DIABLO4_HERO_CLASSES), "active_class": meta["hero_class"]}
    document["thermal_core"] = {
        "brightness": _DARK4_HDR_CORE_MAX,
        "brightness_min": _DARK4_HDR_CORE_MIN,
        "brightness_max": _DARK4_HDR_CORE_MAX,
        "blend_mode": "premultiplied",
        "particle_area_ratio": 0.22,
        "safety": "linear_hdr",
    }
    document = clamp_hdr_thermal_core(document)
    thermal = validate_hdr_thermal_core(document)
    document["meta"]["thermal_core_safe"] = bool(thermal["valid"])
    if isinstance(spec.get("x64_event"), Mapping):
        x64_event = copy.deepcopy(dict(spec["x64_event"]))
        if "intensity" in x64_event:
            x64_event["intensity"] = max(_DARK4_HDR_CORE_MIN, min(_DARK4_HDR_CORE_MAX, float(x64_event["intensity"])))
        document["x64_event"] = x64_event
        document["meta"]["x64_event"] = copy.deepcopy(x64_event)
        document["meta"]["x64_abi"] = "MmrVfxEvent"
        document["meta"]["x64_version"] = "2.0"
        light_spec = spec.get("x64_dynamic_light", {})
        light_values = dict(light_spec) if isinstance(light_spec, Mapping) else {}
        descriptor = {
            "name": f"{name}_transient_light",
            "type": "point",
            "mode": "world_3d",
            "transient": True,
            "position": [0.0, 0.0, 0.0],
            "delay": max(0.0, float(light_values.get("delay", 0.0))),
            "duration": max(0.001, float(light_values.get("duration", x64_event.get("duration_sec", 1.0)))),
            "radius": max(0.0, float(light_values.get("radius", x64_event.get("radius", 2.0)))),
            "intensity": max(_DARK4_HDR_CORE_MIN, min(_DARK4_HDR_CORE_MAX, float(light_values.get("intensity", x64_event.get("intensity", _DARK4_HDR_CORE_MIN))))),
            "color": light_values.get("color", x64_event.get("color_rgba", spec["colors"][0])),
            "falloff": "inverse_square",
        }
        document["dynamic_light_descriptors"] = [descriptor]
        document["transient_dynamic_lights"] = copy.deepcopy(document["dynamic_light_descriptors"])
        document["paired_dynamic_light"] = copy.deepcopy(descriptor)
        for collection_name in ("lights", "light_envelopes", "dynamic_lights"):
            for light in document.get(collection_name, []):
                if isinstance(light, dict):
                    light["transient"] = True
                    light["descriptor_kind"] = "dynamic_point_light"
    profile = copy.deepcopy(_DARK4_ARCHETYPE_PROFILES.get(name, {"id": name, "geometry": "dark4_layered_vfx", "telegraph": "ground_rune", "avoid_solid_column": True}))
    document["archetype_profile"] = profile
    document["meta"]["archetype"] = profile["id"]
    document["meta"]["avoid_solid_plastic_column"] = True
    document["meta"]["allow_full_white_emission"] = False
    document["linear_hdr_safety"] = {"min": _DARK4_HDR_CORE_MIN, "max": _DARK4_HDR_CORE_MAX, "space": "linear"}
    archetype_meshes = {
        "blood_moon_cleave": [{"type": "slash_crescent", "phase": "impact", "radius": 260.0, "segments": 20, "solid_fill": False}],
        "frost_nova_ring": [{"type": "frost_shard_ring", "phase": "impact", "inner_radius": 24.0, "outer_radius": 170.0, "segments": 48, "solid_fill": False}],
        "abyss_meteor_storm": [{"type": "meteor_core", "phase": "impact", "radius": 92.0, "falloff": "soft", "solid_fill": False}],
        "celestial_judgment_beam": [{"type": "soft_light_beam", "phase": "impact", "height": 360.0, "radius": 28.0, "edge_fade": 0.72, "solid_fill": False}],
        "holy_judgment_pillar": [{"type": "segmented_light_pillar", "phase": "impact", "height": 320.0, "radius": 34.0, "segments": 18, "solid_fill": False}],
        "shadow_vortex": [{"type": "void_funnel", "phase": "charge", "height": 180.0, "radius": 150.0, "solid_fill": False}],
        "chain_lightning_storm": [{"type": "branching_lightning", "phase": "impact", "branches": 6, "arc_width": 0.12, "solid_fill": False}],
        "temple_brazier_warmth": [{"type": "flame_ribbon", "phase": "charge", "height": 3.2, "radius": 0.8, "sway": 0.46, "solid_fill": False}, {"type": "ember_cluster", "phase": "aftermath", "particle_count": 96, "solid_fill": False}],
        "scorch_ground_decal": [{"type": "ground_burn_decal", "phase": "aftermath", "radius": 170.0, "terrain_anchor": True, "vertical_projection": False}],
    }
    if name in archetype_meshes:
        document["procedural_meshes"] = copy.deepcopy(archetype_meshes[name])
        document["meshes"] = copy.deepcopy(document["procedural_meshes"])
    if name == "temple_brazier_warmth":
        document["flame_tongues"] = [
            {"shape": "swaying_ribbon", "phase": "charge", "intensity": 1.8, "width": 0.22, "noise": 0.46},
            {"shape": "swaying_ribbon", "phase": "aftermath", "intensity": 1.45, "width": 0.16, "noise": 0.62},
        ]
        document["ember_sparks"] = {"particle_count": 96, "burst": 48, "size": [0.04, 0.16], "speed": [0.8, 2.6], "intensity": 1.35, "gravity": -0.4}
    elif name == "scorch_ground_decal":
        document["ground_burn_decal"] = {
            "type": "decal", "anchor": "terrain", "blend": "premultiplied", "opacity": [0.0, 0.82, 0.0],
            "radius": 170.0, "roughness": 0.78, "emission": 1.2, "avoid_vertical_geometry": True,
        }
    elif name == "chain_lightning_storm":
        document["chain_segments"] = {"count": 6, "branch_probability": 0.34, "arc_width": 0.12, "intensity": 2.2}
    elif name == "frost_nova_ring":
        document["frost_shards"] = {"count": 18, "inner_radius": 26.0, "outer_radius": 160.0, "intensity": 2.0, "shatter": True}
    elif name == "abyss_meteor_storm":
        document["meteor_core"] = {"trail": "ember_dust", "impact_radius": 92.0, "intensity": 2.4, "crater_decal": True}
    elif name in {"holy_judgment_pillar", "celestial_judgment_beam"}:
        document["sanctuary_beam"] = {"segments": 5, "soft_edges": True, "core_intensity": 2.3, "column_fill": 0.34}
    elif name == "shadow_vortex":
        document["void_funnel"] = {"turns": 2.5, "inner_radius": 16.0, "outer_radius": 190.0, "intensity": 2.1, "solid_fill": False}
    elif name == "blood_moon_cleave":
        document["blood_slash_arc"] = {"segments": 12, "width": 0.42, "trail": "dissolve", "intensity": 2.4, "solid_fill": False}
    return document


DARK4_VFX_TEMPLATES = {name: _build_dark4_blueprint(name, spec) for name, spec in _DARK4_SPECS.items()}
_DARK4_TEMPLATE_ALIASES = {
    "blood_moon_slash": "blood_moon_cleave",
    "frost_nova": "frost_nova_ring",
    "hell_meteor": "abyss_meteor_storm",
    "holy_judgment": "celestial_judgment_beam",
    "holy_judgment_column": "holy_judgment_pillar",
    "shadow_vortex_portal": "shadow_vortex",
    "chain_lightning": "chain_lightning_storm",
    "toxic_swamp_fog": "toxic_marsh_fog",
    "frost_cracks_decal": "frost_crack_decal",
    "templar_brazier": "temple_brazier_warmth",
    "soul_siphon": "soul_siphon_beam",
    "bone_spear": "necromancer_bone_spear",
}
for _alias, _target in _DARK4_TEMPLATE_ALIASES.items():
    _aliased = copy.deepcopy(DARK4_VFX_TEMPLATES[_target])
    _aliased["name"] = _alias
    _aliased.setdefault("meta", {})["alias_of"] = _target
    DARK4_VFX_TEMPLATES[_alias] = _aliased
DIABLO4_VFX_TEMPLATES = DARK4_VFX_TEMPLATES
DIABLO4_X64_VFX_TEMPLATES = {
    name: template for name, template in DARK4_VFX_TEMPLATES.items() if name.endswith("_x64")
}


def list_vfx_blueprints() -> list[str]:
    return list(_SPECS)


def get_vfx_blueprint(name: str) -> dict[str, Any]:
    if not isinstance(name, str):
        raise TypeError("blueprint name must be a string")
    key = name[:-3] if name.endswith("_v2") else name
    if key in DARK4_VFX_TEMPLATES:
        return copy.deepcopy(DARK4_VFX_TEMPLATES[key])
    if key not in ULTIMATE_BLUEPRINTS:
        raise KeyError(f"unknown VFX blueprint: {name}")
    return copy.deepcopy(ULTIMATE_BLUEPRINTS[key])


def list_dark4_vfx_templates() -> list[str]:
    return list(DARK4_VFX_TEMPLATES)


def list_diablo4_x64_vfx_templates() -> list[str]:
    return list(DIABLO4_X64_VFX_TEMPLATES)


def validate_linear_hdr_blueprint(blueprint: Mapping[str, Any]) -> dict[str, Any]:
    return validate_linear_hdr_vfx(blueprint)


def clamp_linear_hdr_blueprint(blueprint: Mapping[str, Any]) -> dict[str, Any]:
    return clamp_linear_hdr_safety(blueprint)


def _coerce_blueprint(blueprint: str | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(blueprint, str):
        return get_vfx_blueprint(blueprint)
    if isinstance(blueprint, Mapping):
        return copy.deepcopy(dict(blueprint))
    raise TypeError("blueprint must be a name or mapping")


def validate_vfx_blueprint(blueprint: Mapping[str, Any]) -> ValidationResult:
    errors: list[str] = []
    # ``timeline`` is a Studio authoring list.  The shared composer validator
    # reserves that key for its optional object form, so validate the canonical
    # v2 tracks without feeding the authoring-only list into that check.
    canonical_doc = dict(blueprint) if isinstance(blueprint, Mapping) else blueprint
    if isinstance(canonical_doc, dict):
        canonical_doc.pop("timeline", None)
    result = validate_mmrfx_v2_doc(canonical_doc)
    errors.extend(result.errors)
    if not isinstance(blueprint, Mapping):
        return ValidationResult(False, ["blueprint must be an object"], result.warnings, result.estimated_bytes, result.track_counts)
    timeline = blueprint.get("timeline")
    if not isinstance(timeline, list) or [item.get("cue") for item in timeline if isinstance(item, Mapping)] != list(_PHASE_CUES):
        errors.append("timeline must contain telegraph, charge, impact, aftermath cues in order")
    if isinstance(timeline, list):
        document_duration = float(blueprint.get("duration", 0.0)) if _finite_number(blueprint.get("duration")) else 0.0
        for index, item in enumerate(timeline):
            if not isinstance(item, Mapping) or not all(_finite_number(item.get(key)) for key in ("start", "duration")):
                errors.append(f"timeline[{index}] needs finite start and duration")
            elif float(item["start"]) < 0.0 or float(item["duration"]) < 0.0 or float(item["start"]) + float(item["duration"]) > document_duration:
                errors.append(f"timeline[{index}] has an invalid interval")
    hdr_limit = _DARK4_HDR_CORE_MAX if isinstance(blueprint.get("meta"), Mapping) and blueprint["meta"].get("style") == "diablo4_dark" else _HDR_CORE_MAX
    for index, layer in enumerate(blueprint.get("layers", [])):
        if isinstance(layer, Mapping) and _finite_number(layer.get("hdr_intensity")) and float(layer["hdr_intensity"]) > hdr_limit:
            errors.append(f"layers[{index}].hdr_intensity exceeds {hdr_limit}")
    for index, light in enumerate(blueprint.get("lights", [])):
        if isinstance(light, Mapping) and _finite_number(light.get("intensity")) and float(light["intensity"]) > hdr_limit:
            errors.append(f"lights[{index}].intensity exceeds {hdr_limit}")
    for index, light in enumerate(blueprint.get("dynamic_lights", [])):
        if isinstance(light, Mapping):
            values = light.get("intensity")
            candidates = values if isinstance(values, (list, tuple)) else (values,)
            if any(_finite_number(value) and float(value) > hdr_limit for value in candidates):
                errors.append(f"dynamic_lights[{index}].intensity exceeds {hdr_limit}")
    for collection_name in ("dynamic_light_descriptors", "transient_dynamic_lights"):
        for index, light in enumerate(blueprint.get(collection_name, [])):
            if isinstance(light, Mapping) and _finite_number(light.get("intensity")) and float(light["intensity"]) > hdr_limit:
                errors.append(f"{collection_name}[{index}].intensity exceeds {hdr_limit}")
    for index, envelope in enumerate(blueprint.get("light_envelopes", [])):
        if isinstance(envelope, Mapping):
            values = envelope.get("intensity")
            candidates = values if isinstance(values, (list, tuple)) else (values,)
            if any(_finite_number(value) and float(value) > hdr_limit for value in candidates):
                errors.append(f"light_envelopes[{index}].intensity exceeds {hdr_limit}")
    for key in ("force_fields", "procedural_meshes", "ground_runes", "light_envelopes"):
        if not isinstance(blueprint.get(key), list) or not blueprint[key]:
            errors.append(f"{key} must be a non-empty array")
    if blueprint.get("phases") != timeline:
        errors.append("phases must mirror timeline")
    if not isinstance(blueprint.get("meta"), Mapping) or blueprint["meta"].get("phases") != timeline:
        errors.append("meta.phases must mirror timeline")
    if isinstance(blueprint.get("meta"), Mapping) and blueprint["meta"].get("style") == "diablo4_dark":
        thermal = validate_hdr_thermal_core(blueprint)
        if not thermal["valid"]:
            errors.extend(f"thermal_core: {item['path']} {item['message']}" for item in thermal["warnings"] if isinstance(item, Mapping) and item.get("path"))
    try:
        raw = json.dumps(blueprint, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        estimated = len(raw)
    except (TypeError, ValueError, OverflowError):
        estimated = 0
        errors.append("blueprint contains a non-JSON value")
    if estimated > MMRFX_MAX_ASSET_BYTES:
        errors.append("serialized blueprint exceeds 4 MiB")
    return ValidationResult(not errors, errors, result.warnings, estimated, result.track_counts)


def _active_sum(items: Sequence[Mapping[str, Any]], time: float, value_fn: Any) -> float:
    total = 0.0
    for item in items:
        start = float(item.get("delay", 0.0))
        duration = float(item.get("duration", 0.0))
        if start <= time < start + duration:
            total += float(value_fn(item))
    return total


def _profile_grade(particles: int, vertices: int, overdraw: float, lights: int, memory: int) -> str:
    if particles <= 600 and vertices <= 6000 and overdraw <= 4.0 and lights <= 4 and memory <= 1024 * 1024:
        return "S"
    if particles <= 1200 and vertices <= 12000 and overdraw <= 8.0 and lights <= 8 and memory <= 2 * 1024 * 1024:
        return "A"
    if particles <= 2400 and vertices <= 24000 and overdraw <= 14.0 and lights <= 12:
        return "B"
    return "C"


def profile_vfx_blueprint(blueprint: str | Mapping[str, Any]) -> BlueprintProfile:
    doc = _coerce_blueprint(blueprint)
    validation = validate_vfx_blueprint(doc)
    if not validation.ok:
        raise ValueError("invalid VFX blueprint: " + "; ".join(validation.errors))
    layers = doc["layers"]
    emitters = [item for item in layers if item.get("type") == "emitter"]
    lights = doc.get("light_envelopes", [])
    points = {0.0, float(doc["duration"])}
    for item in layers + list(lights):
        start = float(item.get("delay", item.get("start", 0.0)))
        duration = float(item.get("duration", 0.0))
        points.update((start, start + duration))
    peak_particles = 0
    peak_vertices = 0
    peak_lights = 0
    peak_overdraw = 0.0
    for point in sorted(points):
        def particle_value(item: Mapping[str, Any]) -> float:
            life = item.get("life", [0.0, 0.0])
            if isinstance(life, (list, tuple)):
                life_value = max((float(value) for value in life), default=0.0)
            else:
                life_value = float(life or 0.0)
            return float(item.get("burst", 0.0)) + float(item.get("rate", 0.0)) * max(0.0, life_value)

        particles = _active_sum(emitters, point, particle_value)
        vertices = _active_sum(layers, point, lambda item: float(item.get("vertex_count", 0.0)))
        active_emitters = [item for item in emitters if float(item.get("delay", 0.0)) <= point < float(item.get("delay", 0.0)) + float(item.get("duration", 0.0))]
        overdraw = sum(
            float(item.get("overdraw_factor", 1.0))
            * max(1.0, float(item.get("burst", 0.0)) + float(item.get("rate", 0.0)))
            for item in layers
            if float(item.get("delay", 0.0)) <= point < float(item.get("delay", 0.0)) + float(item.get("duration", 0.0))
        ) / 100.0
        peak_particles = max(peak_particles, math.ceil(particles))
        peak_vertices = max(peak_vertices, math.ceil(vertices))
        peak_lights = max(peak_lights, math.ceil(_active_sum(lights, point, lambda item: 1.0)))
        peak_overdraw = max(peak_overdraw, overdraw)
    memory = estimate_mmrfx_memory_bytes(doc)
    return BlueprintProfile(doc["name"], peak_particles, peak_vertices, round(peak_overdraw, 4), peak_lights, memory, _profile_grade(peak_particles, peak_vertices, peak_overdraw, peak_lights, memory))


def _tier_name(tier: str | int) -> str:
    if isinstance(tier, int) and not isinstance(tier, bool):
        if 0 <= tier < len(QUALITY_TIERS):
            return QUALITY_TIERS[tier]
        if 1 <= tier <= len(QUALITY_TIERS):
            return QUALITY_TIERS[tier - 1]
    if isinstance(tier, str) and tier.lower() in QUALITY_TIERS:
        return tier.lower()
    raise ValueError("tier must be Low, Medium, High, or Ultra")


def scale_blueprint_for_tier(blueprint: str | Mapping[str, Any], tier: str | int) -> dict[str, Any]:
    tier_name = _tier_name(tier)
    doc = _coerce_blueprint(blueprint)
    factor = TIER_SCALE_FACTORS[tier_name]
    hdr_limit = _DARK4_HDR_CORE_MAX if isinstance(doc.get("meta"), Mapping) and doc["meta"].get("style") == "diablo4_dark" else _HDR_CORE_MAX
    for layer in doc.get("layers", []):
        for key in ("burst", "rate", "particle_count"):
            if key in layer and _finite_number(layer[key]):
                layer[key] = max(0, int(round(float(layer[key]) * factor))) if key != "rate" else max(0.0, round(float(layer[key]) * factor, 4))
        for key in ("segments", "subdiv", "branches", "vertex_count"):
            if key in layer and _finite_number(layer[key]):
                original = int(round(float(layer[key])))
                layer[key] = max(1, int(round(original * factor))) if original > 0 else 0
        for key in ("hdr_intensity", "overdraw_factor"):
            if key in layer and _finite_number(layer[key]):
                scaled = float(layer[key]) * (0.85 + 0.15 * factor)
                layer[key] = round(min(hdr_limit, scaled), 4) if key == "hdr_intensity" else round(scaled, 4)
                if key == "hdr_intensity" and "thermal_brightness" in layer:
                    layer["thermal_brightness"] = round(min(hdr_limit, layer[key]), 4)
    if isinstance(doc.get("meta"), Mapping) and doc["meta"].get("style") == "diablo4_dark":
        for layer in doc.get("layers", []):
            if not isinstance(layer, dict):
                continue
            if _finite_number(layer.get("particle_count")):
                count = float(layer.get("particle_count", 0.0))
            elif _finite_number(layer.get("burst")):
                count = float(layer.get("burst", 0.0))
            else:
                count = 0.0
            size = layer.get("size", [0.0, 0.0])
            width = float(size[0]) if isinstance(size, (list, tuple)) and len(size) > 0 and _finite_number(size[0]) else 0.0
            height = float(size[1]) if isinstance(size, (list, tuple)) and len(size) > 1 and _finite_number(size[1]) else width
            derived_area = max(0.0, count) * max(0.0, width) * max(0.0, height) / 1_000_000.0
            layer["particle_area_ratio"] = round(min(0.22, derived_area), 6)
            if "thermal_brightness" in layer:
                layer["thermal_brightness"] = round(max(_DARK4_HDR_CORE_MIN, min(_DARK4_HDR_CORE_MAX, float(layer.get("hdr_intensity", _DARK4_HDR_CORE_MIN)))), 4)
        thermal = doc.get("thermal_core")
        if isinstance(thermal, dict):
            thermal["brightness"] = _DARK4_HDR_CORE_MAX
            thermal["brightness_min"] = _DARK4_HDR_CORE_MIN
            thermal["brightness_max"] = _DARK4_HDR_CORE_MAX
            thermal["particle_area_ratio"] = min(0.22, max(0.0, float(thermal.get("particle_area_ratio", 0.22))))
        for event_key in ("x64_event", "paired_dynamic_light"):
            event = doc.get(event_key)
            if isinstance(event, dict) and _finite_number(event.get("intensity")):
                event["intensity"] = round(max(_DARK4_HDR_CORE_MIN, min(_DARK4_HDR_CORE_MAX, float(event["intensity"]))), 4)
        for collection_name in ("dynamic_light_descriptors", "transient_dynamic_lights"):
            for light in doc.get(collection_name, []):
                if isinstance(light, dict) and _finite_number(light.get("intensity")):
                    light["intensity"] = round(max(_DARK4_HDR_CORE_MIN, min(_DARK4_HDR_CORE_MAX, float(light["intensity"]))), 4)
    for collection_name in ("lights", "light_envelopes", "dynamic_lights"):
        for item in doc.get(collection_name, []):
            if not isinstance(item, dict) or "intensity" not in item:
                continue
            values = item["intensity"]
            if isinstance(values, list):
                item["intensity"] = [round(min(hdr_limit, float(value)), 4) if _finite_number(value) else value for value in values]
            elif _finite_number(values):
                item["intensity"] = round(min(hdr_limit, float(values)), 4)
    envelopes = doc.get("light_envelopes", [])
    keep = max(1, min(len(envelopes), int(round(len(envelopes) * _TIER_LIGHT_FACTORS[tier_name])))) if envelopes else 0
    if envelopes:
        doc["light_envelopes"] = envelopes[:keep]
        names = {item.get("name") for item in doc["light_envelopes"]}
        doc["lights"] = [item for item in doc.get("lights", []) if item.get("name") in names]
        doc["dynamic_lights"] = [item for item in doc.get("dynamic_lights", []) if item.get("name") in names]
        light_count = len(doc.get("lights", []))
        for binding_key in ("light_bindings", "dynamic_point_lights"):
            bindings = doc.get(binding_key)
            if not isinstance(bindings, list):
                continue
            for binding in bindings:
                if not isinstance(binding, dict):
                    continue
                target = binding.get("target")
                if not isinstance(target, str) or not target.startswith("lights[") or light_count <= 0:
                    continue
                try:
                    index_text = target[len("lights["):].split("]", 1)[0]
                    index = int(index_text)
                except (TypeError, ValueError):
                    index = 0
                if index < 0 or index >= light_count:
                    binding["target"] = "lights[0]"
    doc.setdefault("meta", {})["quality_tier"] = tier_name
    doc["meta"]["scale_factor"] = factor
    validation = validate_vfx_blueprint(doc)
    if not validation.ok:
        raise ValueError("scaled blueprint is invalid: " + "; ".join(validation.errors))
    serialized = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(serialized) > MMRFX_MAX_ASSET_BYTES:
        raise ValueError("scaled blueprint exceeds 4 MiB")
    return doc


def export_vfx_blueprint_json(blueprint: Mapping[str, Any], *, indent: int = 2) -> str:
    validation = validate_vfx_blueprint(blueprint)
    if not validation.ok:
        raise ValueError("invalid VFX blueprint: " + "; ".join(validation.errors))
    if not isinstance(indent, int) or isinstance(indent, bool) or indent < 0:
        raise ValueError("indent must be a non-negative integer")
    try:
        payload = json.dumps(blueprint, ensure_ascii=False, allow_nan=False, indent=indent, sort_keys=True) + "\n"
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"unable to serialize VFX blueprint: {exc}") from exc
    if len(payload.encode("utf-8")) > MMRFX_MAX_ASSET_BYTES:
        raise ValueError("serialized blueprint exceeds 4 MiB")
    return payload


def import_vfx_blueprint_json(payload: str | bytes | bytearray) -> dict[str, Any]:
    if isinstance(payload, str):
        raw = payload.encode("utf-8")
    elif isinstance(payload, (bytes, bytearray)):
        raw = bytes(payload)
    else:
        raise TypeError("payload must be str or bytes")
    if len(raw) > MMRFX_MAX_ASSET_BYTES:
        raise ValueError("serialized blueprint exceeds 4 MiB")
    def reject_constant(value: str) -> Any:
        raise ValueError(f"non-finite JSON constant: {value}")
    try:
        doc = json.loads(raw.decode("utf-8"), parse_constant=reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"invalid VFX blueprint JSON: {exc}") from exc
    if not isinstance(doc, dict):
        raise ValueError("VFX blueprint JSON must contain an object")
    validation = validate_vfx_blueprint(doc)
    if not validation.ok:
        raise ValueError("invalid VFX blueprint: " + "; ".join(validation.errors))
    return doc


serialize_vfx_blueprint = export_vfx_blueprint_json
deserialize_vfx_blueprint = import_vfx_blueprint_json
export_blueprint_json = export_vfx_blueprint_json
import_blueprint_json = import_vfx_blueprint_json
build_vfx_blueprint = get_vfx_blueprint
get_blueprint = get_vfx_blueprint
BLUEPRINTS = ULTIMATE_BLUEPRINTS


__all__ = [
    "QUALITY_TIERS", "TIER_SCALE_FACTORS", "BlueprintProfile", "ULTIMATE_BLUEPRINTS",
    "BUILTIN_ULTIMATE_BLUEPRINTS", "VFX_ULTIMATE_BLUEPRINTS", "list_vfx_blueprints",
    "get_vfx_blueprint", "validate_vfx_blueprint", "profile_vfx_blueprint",
    "scale_blueprint_for_tier", "export_vfx_blueprint_json", "import_vfx_blueprint_json",
    "serialize_vfx_blueprint", "deserialize_vfx_blueprint", "export_blueprint_json",
    "import_blueprint_json", "build_vfx_blueprint", "get_blueprint", "BLUEPRINTS",
    "DARK4_VFX_TEMPLATES", "DIABLO4_VFX_TEMPLATES", "list_dark4_vfx_templates",
    "DIABLO4_X64_VFX_TEMPLATES", "list_diablo4_x64_vfx_templates", "export_to_x64_vfx_event",
    "validate_linear_hdr_blueprint", "clamp_linear_hdr_blueprint",
]
