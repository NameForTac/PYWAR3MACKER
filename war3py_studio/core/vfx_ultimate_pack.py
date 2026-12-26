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


QUALITY_TIERS = ("low", "medium", "high", "ultra")
TIER_SCALE_FACTORS = {"low": 0.40, "medium": 0.70, "high": 1.00, "ultra": 1.25}
_TIER_LIGHT_FACTORS = {"low": 0.40, "medium": 0.70, "high": 1.00, "ultra": 1.00}
_PHASE_CUES = ("telegraph", "charge", "impact", "aftermath")
_HDR_CORE_MAX = 4.5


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


ULTIMATE_BLUEPRINTS = {name: _build_blueprint(name, spec) for name, spec in _SPECS.items()}
BUILTIN_ULTIMATE_BLUEPRINTS = ULTIMATE_BLUEPRINTS
VFX_ULTIMATE_BLUEPRINTS = ULTIMATE_BLUEPRINTS


def list_vfx_blueprints() -> list[str]:
    return list(_SPECS)


def get_vfx_blueprint(name: str) -> dict[str, Any]:
    if not isinstance(name, str):
        raise TypeError("blueprint name must be a string")
    key = name[:-3] if name.endswith("_v2") else name
    if key not in ULTIMATE_BLUEPRINTS:
        raise KeyError(f"unknown VFX blueprint: {name}")
    return copy.deepcopy(ULTIMATE_BLUEPRINTS[key])


def _coerce_blueprint(blueprint: str | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(blueprint, str):
        return get_vfx_blueprint(blueprint)
    if isinstance(blueprint, Mapping):
        return copy.deepcopy(dict(blueprint))
    raise TypeError("blueprint must be a name or mapping")


def validate_vfx_blueprint(blueprint: Mapping[str, Any]) -> ValidationResult:
    errors: list[str] = []
    result = validate_mmrfx_v2_doc(blueprint)
    errors.extend(result.errors)
    if not isinstance(blueprint, Mapping):
        return ValidationResult(False, ["blueprint must be an object"], result.warnings, result.estimated_bytes, result.track_counts)
    timeline = blueprint.get("timeline")
    if not isinstance(timeline, list) or [item.get("cue") for item in timeline if isinstance(item, Mapping)] != list(_PHASE_CUES):
        errors.append("timeline must contain telegraph, charge, impact, aftermath cues in order")
    if isinstance(timeline, list):
        for index, item in enumerate(timeline):
            if not isinstance(item, Mapping) or not all(_finite_number(item.get(key)) for key in ("start", "duration")):
                errors.append(f"timeline[{index}] needs finite start and duration")
    for index, layer in enumerate(blueprint.get("layers", [])):
        if isinstance(layer, Mapping) and _finite_number(layer.get("hdr_intensity")) and float(layer["hdr_intensity"]) > _HDR_CORE_MAX:
            errors.append(f"layers[{index}].hdr_intensity exceeds {_HDR_CORE_MAX}")
    for index, light in enumerate(blueprint.get("lights", [])):
        if isinstance(light, Mapping) and _finite_number(light.get("intensity")) and float(light["intensity"]) > _HDR_CORE_MAX:
            errors.append(f"lights[{index}].intensity exceeds {_HDR_CORE_MAX}")
    for index, envelope in enumerate(blueprint.get("light_envelopes", [])):
        if isinstance(envelope, Mapping):
            values = envelope.get("intensity")
            candidates = values if isinstance(values, (list, tuple)) else (values,)
            if any(_finite_number(value) and float(value) > _HDR_CORE_MAX for value in candidates):
                errors.append(f"light_envelopes[{index}].intensity exceeds {_HDR_CORE_MAX}")
    for key in ("force_fields", "procedural_meshes", "ground_runes", "light_envelopes"):
        if not isinstance(blueprint.get(key), list) or not blueprint[key]:
            errors.append(f"{key} must be a non-empty array")
    if blueprint.get("phases") != timeline:
        errors.append("phases must mirror timeline")
    if not isinstance(blueprint.get("meta"), Mapping) or blueprint["meta"].get("phases") != timeline:
        errors.append("meta.phases must mirror timeline")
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
                layer[key] = round(min(_HDR_CORE_MAX, scaled), 4) if key == "hdr_intensity" else round(scaled, 4)
    for collection_name in ("lights", "light_envelopes", "dynamic_lights"):
        for item in doc.get(collection_name, []):
            if not isinstance(item, dict) or "intensity" not in item:
                continue
            values = item["intensity"]
            if isinstance(values, list):
                item["intensity"] = [round(min(_HDR_CORE_MAX, float(value)), 4) if _finite_number(value) else value for value in values]
            elif _finite_number(values):
                item["intensity"] = round(min(_HDR_CORE_MAX, float(values)), 4)
    envelopes = doc.get("light_envelopes", [])
    keep = max(1, min(len(envelopes), int(round(len(envelopes) * _TIER_LIGHT_FACTORS[tier_name])))) if envelopes else 0
    if envelopes:
        doc["light_envelopes"] = envelopes[:keep]
        names = {item.get("name") for item in doc["light_envelopes"]}
        doc["lights"] = [item for item in doc.get("lights", []) if item.get("name") in names]
        doc["dynamic_lights"] = [item for item in doc.get("dynamic_lights", []) if item.get("name") in names]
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
        payload = json.dumps(blueprint, ensure_ascii=False, allow_nan=False, indent=indent) + "\n"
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
]
