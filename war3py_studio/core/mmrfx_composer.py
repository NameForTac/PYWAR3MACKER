"""Parametric composer and validator for MMRFX v2 JSON assets.

The canonical render data remains the same ``layers`` array emitted by
``efk_baker``.  The composer also preserves optional authoring collections for
distortions, sub-emitters, lights, and metadata so tools can round-trip those
tracks without introducing absolute paths or non-JSON values.
"""

from __future__ import annotations

import json
import math
import re
import struct
from functools import lru_cache
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence, Union


MMRFX_SCHEMA_VERSION = 2
MMRFX_MAX_LAYERS = 32
MMRFX_MESH_SHAPES = ("", "crescent_arc", "shockwave_cone", "dome", "vortex_funnel", "pillar",
                     "icicle", "rock_chunk", "crystal_shard", "ember_shard", "debris_plate")
_MESH_ALIASES = {"dome_shock": "dome", "torus_ring": "shockwave_cone", "vortex_cone": "vortex_funnel",
                 "pillar_beam": "pillar", "plane_decal": "dome"}
MMRFX_MAX_ASSET_BYTES = 4 * 1024 * 1024

_BLEND_MODES = {"additive", "alpha", "multiply", "premultiplied", "alpha_additive"}
_RENDER_MODES = {"billboard", "stretched", "horizontal", "vertical", "mesh_quad", "mesh", "mesh_3d"}
_TRACK_TYPES = ("emitter", "ribbon", "beam", "ring")
_NON_NEGATIVE_PARTS = ("duration", "delay", "radius", "size", "width", "life")
_TEXTURE_KEYS = {"path", "file", "uri", "texture", "texture_path", "dissolve_texture"}
VFX_V2_VERSION = "0.6.0"
VFX_V2_HDR_MAX = 4.5
MMRFX_MAX_PARTICLES = 100_000
MMRFX_MAX_VRAM_BYTES = 256 * 1024 * 1024
MMRFX_PARTICLE_MEMORY_BYTES = 64


def _finite_number(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


def _clamp_number(value: Any, low: float, high: float, default: float = 0.0) -> float:
    return max(low, min(high, _finite_number(value, default)))


def _sanitize_json_value(value: Any) -> Any:
    """Return JSON-safe data with non-finite numbers replaced deterministically."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        number = _finite_number(value, 0.0)
        return int(number) if isinstance(value, int) and not isinstance(value, bool) else number
    if isinstance(value, Mapping):
        return {str(key): _sanitize_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        items = [_sanitize_json_value(item) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return str(value)


_LIGHT_LISTS = ("lights", "dynamic_lights", "transient_dynamic_lights")
_DECAL_LISTS = ("decals", "ground_decals")


def _effects(doc: Mapping[str, Any], single: str, collections: Sequence[str]) -> Iterator[dict]:
    item = doc.get(single)
    if isinstance(item, dict):
        yield item
    for key in collections:
        items = doc.get(key)
        if isinstance(items, list):
            yield from (item for item in items if isinstance(item, dict))


def _safety_lights(doc: dict, layers: list) -> Iterator[dict]:
    yield from _effects(doc, "dynamic_light", _LIGHT_LISTS)
    for layer in layers:
        if isinstance(layer, dict) and isinstance(layer.get("light"), dict):
            yield layer["light"]


def _sanitize_vfx_v2_layer(layer: Mapping[str, Any]) -> dict[str, Any]:
    """Sanitize one v0.6.0 layer while preserving its authored fields."""
    result = _sanitize_json_value(layer)
    kind = result.get("type") if isinstance(result, dict) else None
    if not isinstance(result, dict):
        return {"type": "emitter"}
    result["delay"] = _clamp_number(result.get("delay", 0.0), 0.0, 1_000_000.0)
    result["duration"] = _clamp_number(result.get("duration", 0.001), 0.001, 1_000_000.0, 0.001)
    result["hdr_intensity"] = _clamp_number(result.get("hdr_intensity", 1.0), 0.1, VFX_V2_HDR_MAX, 1.0)
    if kind == "emitter":
        result["soft_range"] = _clamp_number(result.get("soft_range", result.get("soft_depth_fade_range", 40.0)), 0.0, 1_000_000.0, 40.0)
        result["soft_depth_fade_range"] = result["soft_range"]
        result["soft_depth_fade"] = result["soft_range"]
        result["soft_depth"] = bool(result.get("soft_depth", True))
        result["dissolve_edge_width"] = _clamp_number(result.get("dissolve_edge_width", 0.0), 0.0, 0.35)
        result["dissolve_edge_glow"] = _clamp_number(result.get("dissolve_edge_glow", result.get("edge_glow", 0.0)), 0.0, VFX_V2_HDR_MAX)
        result["edge_glow"] = result["dissolve_edge_glow"]
        result["curl_strength"] = _clamp_number(result.get("curl_strength", result.get("curl_turbulence", 0.0)), 0.0, 4096.0)
        result["curl_turbulence"] = result["curl_strength"]
        result["curl_freq"] = _clamp_number(result.get("curl_freq", 0.02), 0.0001, 10.0, 0.02)
        result["bounce_restitution"] = _clamp_number(result.get("bounce_restitution", 0.0), 0.0, 0.95)
        result["bounce_enable"] = bool(result.get("bounce_enable", result.get("ground_bounce", False)))
        result["ground_bounce"] = result["bounce_enable"]
        result["ground_bounce_height"] = _clamp_number(result.get("ground_bounce_height", 0.0), 0.0, 1_000_000.0)
    return result


def _sanitize_vfx_v2_doc(doc: Mapping[str, Any]) -> dict[str, Any]:
    result = _sanitize_json_value(doc)
    result["vfx_version"] = VFX_V2_VERSION
    result["layers"] = [_sanitize_vfx_v2_layer(layer) for layer in result.get("layers", []) if isinstance(layer, Mapping)]
    result["duration"] = _clamp_number(result.get("duration", 1.0), 0.001, 1_000_000.0, 1.0)
    return result


@dataclass
class ValidationResult:
    ok: bool
    errors: List[str]
    warnings: List[str]
    estimated_bytes: int
    track_counts: Dict[str, int]


def _timeline_float(value: Any, default: float = 0.0, low: float = -1_000_000.0, high: float = 1_000_000.0) -> float:
    return _clamp_number(value, low, high, default)


def _timeline_color(value: Any, default: str = "#FFFFFFFF") -> str:
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("#") and len(text) in (7, 9):
            try:
                int(text[1:], 16)
                return text.upper()
            except ValueError:
                pass
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        channels: list[int] = []
        for channel in value[:4]:
            raw_number = _finite_number(channel, 1.0)
            number = raw_number / 255.0 if raw_number > 1.0 else raw_number
            number = max(0.0, min(1.0, number))
            channels.append(int(round(number * 255.0)))
        if len(channels) == 3:
            channels.append(255)
        return "#" + "".join(f"{channel:02X}" for channel in channels)
    return default


def _color_channels(value: Any) -> tuple[float, float, float, float]:
    text = _timeline_color(value)
    try:
        raw = text[1:]
        if len(raw) == 6:
            raw += "FF"
        return tuple(int(raw[index:index + 2], 16) / 255.0 for index in range(0, 8, 2))  # type: ignore[return-value]
    except (ValueError, TypeError):
        return (1.0, 1.0, 1.0, 1.0)


def _interpolate_value(left: Any, right: Any, fraction: float, *, color: bool = False) -> Any:
    if color:
        a = _color_channels(left)
        b = _color_channels(right)
        channels = [a[index] + (b[index] - a[index]) * fraction for index in range(4)]
        return _timeline_color(channels)
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        size = min(len(left), len(right))
        return [
            _timeline_float(left[index]) + (_timeline_float(right[index]) - _timeline_float(left[index])) * fraction
            for index in range(size)
        ]
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return float(left) + (float(right) - float(left)) * fraction
    return left if fraction < 0.5 else right


def _timeline_keyframes(value: Any, fallback: Any, duration: float, *, color: bool = False) -> list[dict[str, Any]]:
    if isinstance(value, Mapping):
        value = value.get("keyframes", value.get("keys", value.get("points", [])))
    result: list[dict[str, Any]] = []
    if isinstance(value, (list, tuple)):
        for item in value[:64]:
            if isinstance(item, Mapping):
                time = item.get("time", item.get("t", item.get("at", 0.0)))
                point_value = item.get("value", item.get("v", item.get("color", item.get("thermal", item.get("intensity", item.get("size", fallback))))))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                time, point_value = item[0], item[1]
            else:
                continue
            result.append({"time": _timeline_float(time, 0.0, 0.0, max(duration, 0.001)), "value": _timeline_color(point_value) if color else _sanitize_json_value(point_value)})
    if not result:
        result = [{"time": 0.0, "value": _sanitize_json_value(fallback)}, {"time": max(duration, 0.001), "value": _sanitize_json_value(fallback)}]
    result.sort(key=lambda point: point["time"])
    return result


def _sample_timeline_curve(curve: Any, time: float, fallback: Any, *, color: bool = False) -> Any:
    points = curve if isinstance(curve, list) else []
    if not points:
        return fallback
    if time <= _timeline_float(points[0].get("time", 0.0)):
        return points[0].get("value", fallback)
    for left, right in zip(points, points[1:]):
        left_time = _timeline_float(left.get("time", 0.0))
        right_time = _timeline_float(right.get("time", left_time))
        if time <= right_time:
            span = max(right_time - left_time, 1e-9)
            fraction = max(0.0, min(1.0, (time - left_time) / span))
            return _interpolate_value(left.get("value", fallback), right.get("value", fallback), fraction, color=color)
    return points[-1].get("value", fallback)


@dataclass
class EmitterTrack:
    """Authoring track for one emitter and its associated node-graph links.

    The class accepts ordinary mappings through :meth:`from_mapping`, so callers
    can keep using legacy layer dictionaries while gaining deterministic sampling.
    """

    track_id: str = "emitter_1"
    name: str = "Emitter"
    start_time: float = 0.0
    end_time: float = 1.0
    size_curve: list[dict[str, Any]] = field(default_factory=list)
    color_curve: list[dict[str, Any]] = field(default_factory=list)
    thermal_curve: list[dict[str, Any]] = field(default_factory=list)
    sub_emitter_events: list[dict[str, Any]] = field(default_factory=list)
    light_track: Any = None
    decal_track: Any = None
    particle_rate: float = 0.0
    burst: float = 0.0
    particle_memory_bytes: int = MMRFX_PARTICLE_MEMORY_BYTES
    data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any], index: int = 0, duration: float = 1.0) -> "EmitterTrack":
        source = dict(value)
        keyframes = source.get("keyframes", {}) if isinstance(source.get("keyframes", {}), Mapping) else {}
        start = _timeline_float(source.get("start_time", source.get("start", source.get("delay", 0.0))), 0.0, 0.0, max(duration, 0.001))
        default_end = max(start + 0.001, _timeline_float(source.get("duration", duration), duration, 0.001, 1_000_000.0) + start)
        end = _timeline_float(source.get("end_time", source.get("end", default_end)), default_end, start + 0.001, max(duration, default_end, 0.001))
        size_default = source.get("size", 1.0)
        color_default = source.get("color", (source.get("colors") or ["#FFFFFFFF"])[0] if isinstance(source.get("colors"), list) else "#FFFFFFFF")
        thermal_default = source.get("thermal_intensity", source.get("hdr_intensity", 1.0))
        size_value = source.get("size_curve", source.get("size_keyframes", keyframes.get("size", keyframes.get("dimensions", []))))
        color_value = source.get("color_curve", source.get("color_keyframes", keyframes.get("color", keyframes.get("colors", []))))
        thermal_value = source.get("thermal_curve", source.get("thermal_intensity_curve", source.get("thermal_keyframes", keyframes.get("thermal", keyframes.get("intensity", [])))))
        events = source.get("sub_emitter_events", source.get("events", []))
        return cls(
            track_id=str(source.get("track_id", source.get("id", f"emitter_{index + 1}"))),
            name=str(source.get("name", source.get("label", f"Emitter {index + 1}"))),
            start_time=start,
            end_time=end,
            size_curve=_timeline_keyframes(size_value, size_default, max(end - start, 0.001)),
            color_curve=_timeline_keyframes(color_value, color_default, max(end - start, 0.001), color=True),
            thermal_curve=_timeline_keyframes(thermal_value, thermal_default, max(end - start, 0.001)),
            sub_emitter_events=[dict(item) for item in events if isinstance(item, Mapping)][:64] if isinstance(events, list) else [],
            light_track=source.get("light_track", source.get("light")),
            decal_track=source.get("decal_track", source.get("decal")),
            particle_rate=max(0.0, _timeline_float(source.get("rate", source.get("particle_rate", 0.0)))),
            burst=max(0.0, _timeline_float(source.get("burst", 0.0))),
            particle_memory_bytes=max(16, int(_timeline_float(source.get("particle_memory_bytes", MMRFX_PARTICLE_MEMORY_BYTES), MMRFX_PARTICLE_MEMORY_BYTES, 16, 4096))),
            data=source,
        )

    def to_mapping(self) -> dict[str, Any]:
        result = dict(self.data)
        result.update({
            "track_id": self.track_id,
            "name": self.name,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "size_curve": _sanitize_json_value(self.size_curve),
            "color_curve": _sanitize_json_value(self.color_curve),
            "thermal_curve": _sanitize_json_value(self.thermal_curve),
            "sub_emitter_events": _sanitize_json_value(self.sub_emitter_events),
        })
        if self.light_track is not None:
            result["light_track"] = _sanitize_json_value(self.light_track)
        if self.decal_track is not None:
            result["decal_track"] = _sanitize_json_value(self.decal_track)
        return result

    @property
    def start(self) -> float:
        return self.start_time

    @property
    def end(self) -> float:
        return self.end_time

    def set_keyframe(self, channel: str, time: float, value: Any) -> dict[str, Any]:
        curve_name = {"size": "size_curve", "color": "color_curve", "thermal": "thermal_curve", "intensity": "thermal_curve"}.get(str(channel).lower(), str(channel))
        if curve_name not in {"size_curve", "color_curve", "thermal_curve"}:
            raise ValueError("unsupported emitter curve")
        points = getattr(self, curve_name)
        point = {"time": _timeline_float(time, 0.0, 0.0, max(self.end_time - self.start_time, 0.001)), "value": _timeline_color(value) if curve_name == "color_curve" else _sanitize_json_value(value)}
        points.append(point)
        points.sort(key=lambda item: item["time"])
        return point

    @property
    def keyframes(self) -> dict[str, list[dict[str, Any]]]:
        return {"size": self.size_curve, "color": self.color_curve, "thermal": self.thermal_curve}

    def evaluate(self, time: float) -> dict[str, Any]:
        now = _timeline_float(time, self.start_time)
        active = self.start_time <= now <= self.end_time
        local_time = max(0.0, min(self.end_time - self.start_time, now - self.start_time))
        emitted = self.burst + self.particle_rate * local_time if active else 0.0
        events = []
        for event in self.sub_emitter_events:
            event_time = _timeline_float(event.get("time", event.get("at", 0.0)), 0.0, 0.0) + self.start_time
            if active and event_time <= now:
                events.append(dict(event))
        thermal_value = _sample_timeline_curve(self.thermal_curve, local_time, self.data.get("hdr_intensity", 1.0))
        return {
            "id": self.track_id,
            "name": self.name,
            "active": active,
            "local_time": local_time,
            "progress": local_time / max(self.end_time - self.start_time, 1e-9),
            "size": _sample_timeline_curve(self.size_curve, local_time, self.data.get("size", 1.0)),
            "color": _sample_timeline_curve(self.color_curve, local_time, "#FFFFFFFF", color=True),
            "thermal_intensity": thermal_value,
            "thermal": thermal_value,
            "intensity": thermal_value,
            "particle_count": max(0.0, emitted),
            "sub_emitter_events": events,
            "light": _sanitize_json_value(self.light_track) if active else None,
            "point_light": _sanitize_json_value(self.light_track) if active else None,
            "decal": _sanitize_json_value(self.decal_track) if active else None,
            "ground_decal": _sanitize_json_value(self.decal_track) if active else None,
        }


@dataclass
class MMRFXTimeline:
    """Multi-emitter timeline and lightweight node graph backend."""

    duration: float = 1.0
    tracks: list[EmitterTrack] = field(default_factory=list)
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    light_tracks: list[dict[str, Any]] = field(default_factory=list)
    decal_tracks: list[dict[str, Any]] = field(default_factory=list)
    sub_emitter_events: list[dict[str, Any]] = field(default_factory=list)

    @property
    def emitter_tracks(self) -> list[EmitterTrack]:
        return self.tracks

    @classmethod
    def from_document(cls, document: Mapping[str, Any]) -> "MMRFXTimeline":
        duration = _timeline_float(document.get("duration", 1.0), 1.0, 0.001, 1_000_000.0)
        authored = document.get("timeline") if isinstance(document.get("timeline"), Mapping) else {}
        raw_tracks = authored.get("tracks", []) if isinstance(authored, Mapping) else []
        if not isinstance(raw_tracks, list) or not raw_tracks:
            raw_tracks = [layer for layer in document.get("layers", []) if isinstance(layer, Mapping)]
        tracks = [EmitterTrack.from_mapping(item, index, duration) for index, item in enumerate(raw_tracks) if isinstance(item, Mapping)]
        graph = authored.get("node_graph", {}) if isinstance(authored, Mapping) and isinstance(authored.get("node_graph", {}), Mapping) else document.get("node_graph", {})
        graph = graph if isinstance(graph, Mapping) else {}
        raw_nodes = graph.get("nodes", []) if isinstance(graph.get("nodes", []), list) else []
        raw_edges = graph.get("edges", []) if isinstance(graph.get("edges", []), list) else []
        events = authored.get("sub_emitter_events", document.get("sub_emitter_events", [])) if isinstance(authored, Mapping) else document.get("sub_emitter_events", [])
        return cls(
            duration=duration,
            tracks=tracks,
            nodes=[dict(item) for item in raw_nodes if isinstance(item, Mapping)],
            edges=[dict(item) for item in raw_edges if isinstance(item, Mapping)],
            light_tracks=[dict(item) for item in _effects(document, "dynamic_light", _LIGHT_LISTS)],
            decal_tracks=[dict(item) for item in _effects(document, "ground_decal", _DECAL_LISTS)],
            sub_emitter_events=[dict(item) for item in events if isinstance(item, Mapping)] if isinstance(events, list) else [],
        )

    def add_track(self, track: EmitterTrack | Mapping[str, Any]) -> EmitterTrack:
        result = track if isinstance(track, EmitterTrack) else EmitterTrack.from_mapping(track, len(self.tracks), self.duration)
        if any(existing.track_id == result.track_id for existing in self.tracks):
            raise ValueError(f"duplicate track id: {result.track_id}")
        self.tracks.append(result)
        return result

    def add_node(self, node_id: str, node_type: str = "emitter", **properties: Any) -> dict[str, Any]:
        node = {"id": str(node_id), "type": str(node_type)}
        node.update(_sanitize_json_value(properties))
        self.nodes = [item for item in self.nodes if str(item.get("id")) != str(node_id)]
        self.nodes.append(node)
        return node

    def connect_nodes(self, source: str, target: str, event: str = "") -> dict[str, Any]:
        source_id, target_id = str(source), str(target)
        if not source_id or not target_id:
            raise ValueError("node edge endpoints must be non-empty")
        if source_id == target_id:
            raise ValueError("node graph contains a self-cycle")
        adjacency: dict[str, set[str]] = {}
        for item in self.edges:
            if isinstance(item, Mapping):
                left, right = str(item.get("source", "")), str(item.get("target", ""))
                if left and right:
                    adjacency.setdefault(left, set()).add(right)
        adjacency.setdefault(source_id, set()).add(target_id)
        pending = [target_id]
        visited: set[str] = set()
        while pending:
            node = pending.pop()
            if node == source_id:
                raise ValueError("node graph contains a cycle")
            if node in visited:
                continue
            visited.add(node)
            pending.extend(adjacency.get(node, ()))
        edge = {"source": source_id, "target": target_id}
        if event:
            edge["event"] = str(event)
        if not any(item.get("source") == edge["source"] and item.get("target") == edge["target"] and item.get("event", "") == edge.get("event", "") for item in self.edges):
            self.edges.append(edge)
        return edge

    @property
    def node_graph(self) -> dict[str, Any]:
        return {"nodes": self.nodes, "edges": self.edges}

    def evaluate_timeline(self, time: float) -> dict[str, Any]:
        now = _timeline_float(time, 0.0, 0.0, max(self.duration, 0.001))
        evaluated = [track.evaluate(now) for track in self.tracks]
        active = [item for item in evaluated if item["active"]]
        events = [dict(item) for item in self.sub_emitter_events if _timeline_float(item.get("time", item.get("at", 0.0)), 0.0, 0.0) <= now]
        thermal_peak = max([_timeline_float(item.get("thermal_intensity", 0.0)) for item in active] + [0.0])
        return {
            "time": now,
            "duration": self.duration,
            "tracks": evaluated,
            "active_tracks": active,
            "emitters": active,
            "lights": [dict(item) for item in self.light_tracks],
            "decals": [dict(item) for item in self.decal_tracks],
            "sub_emitter_events": events + [event for item in active for event in item.get("sub_emitter_events", [])],
            "thermal_peak": thermal_peak,
            "particle_count": sum(_timeline_float(item.get("particle_count", 0.0)) for item in active),
        }

    sample = evaluate_timeline

    def to_mapping(self) -> dict[str, Any]:
        return {
            "duration": self.duration,
            "tracks": [track.to_mapping() for track in self.tracks],
            "node_graph": {"nodes": _sanitize_json_value(self.nodes), "edges": _sanitize_json_value(self.edges)},
            "lights": _sanitize_json_value(self.light_tracks),
            "decals": _sanitize_json_value(self.decal_tracks),
            "sub_emitter_events": _sanitize_json_value(self.sub_emitter_events),
        }

    def safety_check(self, document: Optional[Mapping[str, Any]] = None, **kwargs: Any) -> dict[str, Any]:
        return inspect_mmrfx_safety(document if document is not None else self, **kwargs)

    def repair_safety(self, document: Optional[Mapping[str, Any]] = None, **kwargs: Any) -> dict[str, Any]:
        return repair_mmrfx_safety(document if document is not None else self, **kwargs)

    def export_mmrfx_v2(self, document: Optional[Mapping[str, Any]] = None, **kwargs: Any) -> bytes:
        return export_mmrfx_v2(document if document is not None else self, **kwargs)

    def export_x64_vfx_event_json(self, document: Optional[Mapping[str, Any]] = None, **kwargs: Any) -> bytes:
        return export_x64_vfx_event_json(document if document is not None else self, **kwargs)


class MMRFXComposer:
    """Stateful facade used by editors that want a document-backed composer."""

    def __init__(self, document: Optional[Mapping[str, Any]] = None, *, duration: float = 1.0) -> None:
        total = _timeline_float(duration, 1.0, 0.001, 1_000_000.0)
        self.document: dict[str, Any] = _sanitize_json_value(dict(document)) if isinstance(document, Mapping) else {
            "schema_version": MMRFX_SCHEMA_VERSION,
            "name": "untitled_vfx",
            "duration": total,
            "layers": [],
        }
        self.timeline = MMRFXTimeline.from_document(self.document)

    def load_document(self, document: Mapping[str, Any]) -> "MMRFXComposer":
        self.document = _sanitize_json_value(dict(document))
        self.timeline = MMRFXTimeline.from_document(self.document)
        return self

    def evaluate_timeline(self, time: float) -> dict[str, Any]:
        return self.timeline.evaluate_timeline(time)

    def safety_check(self, **kwargs: Any) -> dict[str, Any]:
        return inspect_mmrfx_safety(self.document, **kwargs)

    def repair_safety(self, **kwargs: Any) -> dict[str, Any]:
        self.document = repair_mmrfx_safety(self.document, **kwargs)
        self.timeline = MMRFXTimeline.from_document(self.document)
        return self.document

    def export_mmrfx_v2(self, **kwargs: Any) -> bytes:
        return export_mmrfx_v2(self.document, **kwargs)

    def export_runtime_mmrfx_v3(self, *, tag: str = "") -> dict:
        return export_runtime_mmrfx_v3(self.document, tag=tag)

    def export_x64_vfx_event_json(self, **kwargs: Any) -> bytes:
        return export_x64_vfx_event_json(self.document, **kwargs)


MMRFXComposerModel = MMRFXComposer


def evaluate_timeline(document_or_timeline: Mapping[str, Any] | MMRFXTimeline | float = 0.0, time: Optional[float] = None) -> dict[str, Any]:
    if time is None:
        time = _timeline_float(document_or_timeline, 0.0) if isinstance(document_or_timeline, (int, float)) else 0.0
        document_or_timeline = MMRFXTimeline()
    timeline = document_or_timeline if isinstance(document_or_timeline, MMRFXTimeline) else MMRFXTimeline.from_document(document_or_timeline)
    return timeline.evaluate_timeline(time)


def _timeline_documents(document_or_timeline: Mapping[str, Any] | MMRFXTimeline) -> tuple[dict[str, Any], MMRFXTimeline]:
    if isinstance(document_or_timeline, MMRFXTimeline):
        layers = []
        for track in document_or_timeline.tracks:
            layer = track.to_mapping()
            layer.setdefault("type", str(track.data.get("type", "emitter")))
            layers.append(layer)
        return {"schema_version": MMRFX_SCHEMA_VERSION, "name": "timeline", "duration": document_or_timeline.duration, "layers": layers, "timeline": document_or_timeline.to_mapping()}, document_or_timeline
    document = _sanitize_json_value(document_or_timeline)
    return document if isinstance(document, dict) else {}, MMRFXTimeline.from_document(document if isinstance(document, Mapping) else {})


def inspect_mmrfx_safety(document_or_timeline: Mapping[str, Any] | MMRFXTimeline, *, max_particles: int = MMRFX_MAX_PARTICLES, max_vram_bytes: int = MMRFX_MAX_VRAM_BYTES, thermal_limit: float = VFX_V2_HDR_MAX) -> dict[str, Any]:
    document, timeline = _timeline_documents(document_or_timeline)
    max_particles = max(0, int(max_particles))
    max_vram_bytes = max(0, int(max_vram_bytes))
    thermal_limit = max(0.0, _timeline_float(thermal_limit, VFX_V2_HDR_MAX, 0.0, 1_000_000.0))
    issues: list[str] = []
    issue_details: list[dict[str, Any]] = []
    thermal_peak = 0.0
    particle_count = 0.0
    raw_layers = document.get("layers", [])
    if not isinstance(raw_layers, list):
        raw_layers = []
    particle_memory_bytes = MMRFX_PARTICLE_MEMORY_BYTES
    for layer in raw_layers:
        if not isinstance(layer, Mapping):
            continue
        thermal_peak = max(thermal_peak, _timeline_float(layer.get("hdr_intensity", 1.0)), _timeline_float(layer.get("thermal_intensity", 0.0)))
        duration = _timeline_float(layer.get("duration", document.get("duration", 1.0)), 0.0, 0.0, 1_000_000.0)
        emitted = max(0.0, _timeline_float(layer.get("burst", 0.0))) + max(0.0, _timeline_float(layer.get("rate", 0.0))) * duration
        authored_counts = [
            max(0.0, _timeline_float(layer.get(key, 0.0)))
            for key in ("particle_count", "particles", "max_particles")
            if key in layer
        ]
        particle_count += max([emitted] + authored_counts)
        particle_memory_bytes = max(
            particle_memory_bytes,
            int(_timeline_float(layer.get("particle_memory_bytes", MMRFX_PARTICLE_MEMORY_BYTES), MMRFX_PARTICLE_MEMORY_BYTES, 16.0, 4096.0)),
        )
    for light in _safety_lights(document, raw_layers):
        thermal_peak = max(thermal_peak, _timeline_float(light.get("intensity", light.get("thermal_intensity", 0.0))))
    sampled_peak = 0.0
    for track in timeline.tracks:
        sampled_peak = max(sampled_peak, _timeline_float(track.evaluate(track.end_time).get("thermal_intensity", 0.0)))
        sampled_values = [_timeline_float(point.get("value", 0.0)) for point in track.thermal_curve]
        sampled_peak = max([sampled_peak] + sampled_values)
        particle_memory_bytes = max(particle_memory_bytes, int(_timeline_float(track.particle_memory_bytes, MMRFX_PARTICLE_MEMORY_BYTES, 16.0, 4096.0)))
    thermal_peak = max(thermal_peak, sampled_peak)
    particle_count = max(particle_count, sum(max(0.0, track.burst) + max(0.0, track.particle_rate) * max(0.0, track.end_time - track.start_time) for track in timeline.tracks))
    estimated_bytes = estimate_mmrfx_memory_bytes(document) + int(particle_count * particle_memory_bytes)
    if thermal_peak > thermal_limit:
        issues.append(f"thermal overexposure {thermal_peak:.3f} exceeds {thermal_limit:.3f}")
        issue_details.append({"code": "thermal_overexposure", "value": thermal_peak, "limit": thermal_limit})
    if particle_count > max_particles:
        issues.append(f"particle budget {particle_count:.0f} exceeds {max_particles}")
        issue_details.append({"code": "particle_budget", "value": particle_count, "limit": max_particles})
    if estimated_bytes > max_vram_bytes:
        issues.append(f"VRAM budget {estimated_bytes} exceeds {max_vram_bytes}")
        issue_details.append({"code": "vram_budget", "value": estimated_bytes, "limit": max_vram_bytes})
    return {"safe": not issues, "ok": not issues, "valid": not issues, "issues": issues, "issue_details": issue_details, "thermal_peak": thermal_peak, "particle_count": particle_count, "estimated_vram_bytes": estimated_bytes, "max_particles": max_particles, "max_vram_bytes": max_vram_bytes, "thermal_limit": thermal_limit}


def repair_mmrfx_safety(document_or_timeline: Mapping[str, Any] | MMRFXTimeline, *, max_particles: int = MMRFX_MAX_PARTICLES, max_vram_bytes: int = MMRFX_MAX_VRAM_BYTES, thermal_limit: float = VFX_V2_HDR_MAX) -> dict[str, Any]:
    max_particles = max(0, int(max_particles))
    max_vram_bytes = max(0, int(max_vram_bytes))
    thermal_limit = max(0.0, _timeline_float(thermal_limit, VFX_V2_HDR_MAX, 0.0, 1_000_000.0))
    document, _timeline = _timeline_documents(document_or_timeline)
    repaired = _sanitize_json_value(document)
    if not isinstance(repaired, dict):
        repaired = {"schema_version": MMRFX_SCHEMA_VERSION, "name": "untitled_vfx", "duration": 1.0, "layers": []}
    layers = repaired.get("layers", [])
    if not isinstance(layers, list):
        layers = []
        repaired["layers"] = layers
    for layer in layers:
        if not isinstance(layer, dict):
            continue
        layer["hdr_intensity"] = _clamp_number(layer.get("hdr_intensity", 1.0), 0.1, thermal_limit, 1.0)
        if "thermal_intensity" in layer:
            layer["thermal_intensity"] = _clamp_number(layer.get("thermal_intensity"), 0.0, thermal_limit, 1.0)
        for key in ("dissolve_edge_glow", "edge_glow"):
            if key in layer:
                layer[key] = _clamp_number(layer.get(key), 0.0, thermal_limit)
        for key in ("particle_count", "particles", "max_particles"):
            if key in layer:
                layer[key] = max(0.0, _timeline_float(layer.get(key), 0.0, 0.0, float(max_particles)))
    timeline = repaired.get("timeline")
    if isinstance(timeline, dict) and isinstance(timeline.get("tracks"), list) and not layers:
        for track in timeline["tracks"]:
            if isinstance(track, dict):
                layer = dict(track)
                layer.setdefault("type", "emitter")
                layer["hdr_intensity"] = _clamp_number(layer.get("hdr_intensity", 1.0), 0.1, thermal_limit, 1.0)
                if "thermal_intensity" in layer:
                    layer["thermal_intensity"] = _clamp_number(layer.get("thermal_intensity"), 0.0, thermal_limit, 1.0)
                for key in ("dissolve_edge_glow", "edge_glow"):
                    if key in layer:
                        layer[key] = _clamp_number(layer.get(key), 0.0, thermal_limit)
                layers.append(layer)
    for light in _safety_lights(repaired, layers):
        if "intensity" in light:
            light["intensity"] = _clamp_number(light["intensity"], 0.0, thermal_limit, 1.0)
    report = inspect_mmrfx_safety(repaired, max_particles=max_particles, max_vram_bytes=max_vram_bytes, thermal_limit=thermal_limit)
    if report["particle_count"] > max_particles:
        scale = max_particles / max(report["particle_count"], 1.0)
        for layer in layers:
            if not isinstance(layer, dict):
                continue
            if "burst" in layer:
                layer["burst"] = max(0.0, _timeline_float(layer.get("burst")) * scale)
            if "rate" in layer:
                layer["rate"] = max(0.0, _timeline_float(layer.get("rate")) * scale)
            if "particle_rate" in layer:
                layer["particle_rate"] = max(0.0, _timeline_float(layer.get("particle_rate")) * scale)
            for key in ("particle_count", "particles", "max_particles"):
                if key in layer:
                    layer[key] = max(0.0, _timeline_float(layer.get(key)) * scale)
    if isinstance(timeline, dict) and isinstance(timeline.get("tracks"), list):
        post_layer_report = inspect_mmrfx_safety(repaired, max_particles=max_particles, max_vram_bytes=max_vram_bytes, thermal_limit=thermal_limit)
        track_scale = max_particles / max(post_layer_report["particle_count"], 1.0) if post_layer_report["particle_count"] > max_particles else 1.0
        for track in timeline["tracks"]:
            if isinstance(track, dict):
                if "burst" in track:
                    track["burst"] = max(0.0, _timeline_float(track.get("burst")) * track_scale)
                if "rate" in track:
                    track["rate"] = max(0.0, _timeline_float(track.get("rate")) * track_scale)
                if "particle_rate" in track:
                    track["particle_rate"] = max(0.0, _timeline_float(track.get("particle_rate")) * track_scale)
                for key in ("particle_count", "particles", "max_particles"):
                    if key in track:
                        track[key] = max(0.0, _timeline_float(track.get(key)) * track_scale)
                track["thermal_curve"] = _timeline_keyframes(track.get("thermal_curve", []), 1.0, _timeline_float(repaired.get("duration", 1.0), 1.0),)
                for point in track["thermal_curve"]:
                    point["value"] = _clamp_number(point.get("value"), 0.0, thermal_limit, 1.0)
    post_report = inspect_mmrfx_safety(repaired, max_particles=max_particles, max_vram_bytes=max_vram_bytes, thermal_limit=thermal_limit)
    if post_report["estimated_vram_bytes"] > max_vram_bytes and post_report["particle_count"] > 0.0:
        effective_particle_bytes = MMRFX_PARTICLE_MEMORY_BYTES
        for collection in (layers, timeline.get("tracks", []) if isinstance(timeline, dict) else []):
            for item in collection:
                if isinstance(item, Mapping):
                    effective_particle_bytes = max(effective_particle_bytes, int(_timeline_float(item.get("particle_memory_bytes", MMRFX_PARTICLE_MEMORY_BYTES), MMRFX_PARTICLE_MEMORY_BYTES, 16.0, 4096.0)))
        collections = (layers, repaired.get("timeline", {}).get("tracks", []) if isinstance(repaired.get("timeline"), dict) else [])
        for _ in range(4):
            post_report = inspect_mmrfx_safety(repaired, max_particles=max_particles, max_vram_bytes=max_vram_bytes, thermal_limit=thermal_limit)
            if post_report["estimated_vram_bytes"] <= max_vram_bytes or post_report["particle_count"] <= 0.0:
                break
            scale = max(0.0, min(1.0, (max_vram_bytes - estimate_mmrfx_memory_bytes(repaired)) / max(post_report["particle_count"] * effective_particle_bytes, 1.0)))
            for collection in collections:
                for item in collection:
                    if not isinstance(item, dict):
                        continue
                    for key in ("burst", "rate", "particle_count", "particles", "max_particles", "particle_rate"):
                        if key in item:
                            item[key] = round(max(0.0, _timeline_float(item.get(key)) * scale), 6)
    return repaired


def safety_check_mmrfx_v2(document: Mapping[str, Any], **kwargs: Any) -> dict[str, Any]:
    return inspect_mmrfx_safety(document, **kwargs)


def preflight_mmrfx_v2(document: Mapping[str, Any], **kwargs: Any) -> dict[str, Any]:
    return inspect_mmrfx_safety(document, **kwargs)


def repair_mmrfx_v2(document: Mapping[str, Any], **kwargs: Any) -> dict[str, Any]:
    return repair_mmrfx_safety(document, **kwargs)


def export_mmrfx_v2(document: Mapping[str, Any], *, repair: bool = True, indent: int = 2) -> bytes:
    candidate = repair_mmrfx_safety(document) if repair else dict(document)
    return serialize_mmrfx_v2(candidate, indent=indent)


def _x64_finite(value: Any, default: float = 0.0) -> float:
    return _finite_number(value, default) if math.isfinite(_finite_number(value, default)) else default


def _x64_u32(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        return int(value) & 0xFFFFFFFF
    except (TypeError, ValueError, OverflowError):
        return default


def _x64_vec3(value: Any, default: Sequence[float]) -> list[float]:
    if isinstance(value, Mapping):
        values = (value.get("x"), value.get("y"), value.get("z"))
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        values = tuple(value[:3])
    else:
        values = ()
    if len(values) < 3:
        values = tuple(default)
    return [_x64_finite(component, float(default[index])) for index, component in enumerate(values[:3])]


def _x64_max_component(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return max(0.0, _x64_finite(value, default))
    if isinstance(value, Mapping):
        return max((_x64_max_component(item, default) for item in value.values()), default=default)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return max((_x64_max_component(item, default) for item in value), default=default)
    return default


def _x64_color_hex(value: Any, default: str = "#FFFFFFFF") -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        packed = int(value) & 0xFFFFFFFF
        return f"#{packed & 0xFF:02X}{(packed >> 8) & 0xFF:02X}{(packed >> 16) & 0xFF:02X}{(packed >> 24) & 0xFF:02X}"
    if isinstance(value, str):
        text = value.strip().upper()
        if text.startswith("#"):
            text = text[1:]
        if len(text) in (3, 4):
            text = "".join(character * 2 for character in text)
        if len(text) == 6:
            text += "FF"
        if len(text) == 8:
            try:
                int(text, 16)
                return "#" + text
            except ValueError:
                pass
    if isinstance(value, Mapping):
        value = (value.get("r", 1.0), value.get("g", 1.0), value.get("b", 1.0), value.get("a", 1.0))
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)) and len(value) >= 3:
        channels: list[int] = []
        for channel in value[:4]:
            number = max(0.0, min(255.0, _x64_finite(channel, 1.0)))
            if number <= 1.0:
                number *= 255.0
            channels.append(int(round(number)))
        if len(channels) == 3:
            channels.append(255)
        return "#" + "".join(f"{channel:02X}" for channel in channels[:4])
    return default


def _x64_curve(value: Any, fallback: Any, thermal_limit: float, *, color: bool = False) -> list[dict[str, Any]]:
    points = value if isinstance(value, list) else []
    result: list[dict[str, Any]] = []
    for point in points[:64]:
        if not isinstance(point, Mapping):
            continue
        time = max(0.0, _x64_finite(point.get("time", point.get("t", 0.0))))
        raw_value = point.get("value", point.get("v", fallback))
        if color:
            normalized = _x64_color_hex(raw_value)
        elif isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
            normalized = max(0.0, min(thermal_limit, _x64_finite(raw_value)))
        else:
            normalized = _sanitize_json_value(raw_value)
        result.append({"time": time, "value": normalized})
    if not result:
        result.append({"time": 0.0, "value": _x64_color_hex(fallback) if color else max(0.0, min(thermal_limit, _x64_finite(fallback, 1.0)))})
    result.sort(key=lambda item: item["time"])
    return result


def _x64_clamp_hdr_fields(value: Any, thermal_limit: float) -> None:
    if not isinstance(value, dict):
        return
    for key in ("hdr_intensity", "thermal_intensity", "intensity", "thermal_brightness", "emissive_brightness", "emission_intensity", "dissolve_edge_glow", "edge_glow"):
        if key in value:
            value[key] = max(0.0, min(thermal_limit, _x64_finite(value.get(key), 0.0)))
    for curve_name in ("thermal_curve", "thermal_intensity_curve", "thermal_keyframes"):
        curve = value.get(curve_name)
        if isinstance(curve, list):
            for point in curve:
                if isinstance(point, dict) and "value" in point and isinstance(point.get("value"), (int, float)):
                    point["value"] = max(0.0, min(thermal_limit, _x64_finite(point.get("value"), 0.0)))


def _x64_clamp_hdr_tree(value: Any, thermal_limit: float) -> None:
    if isinstance(value, dict):
        _x64_clamp_hdr_fields(value, thermal_limit)
        for child in value.values():
            _x64_clamp_hdr_tree(child, thermal_limit)
    elif isinstance(value, list):
        for child in value:
            _x64_clamp_hdr_tree(child, thermal_limit)


def _x64_prepare_document(document: Mapping[str, Any], *, repair: bool, thermal_limit: float) -> tuple[dict[str, Any], dict[str, Any], bool]:
    source = _sanitize_json_value(document)
    if not isinstance(source, dict):
        raise TypeError("document must be a mapping, MMRFXTimeline, or MMRFXComposer")
    before = inspect_mmrfx_safety(source, thermal_limit=thermal_limit)
    if not repair and float(before.get("thermal_peak", 0.0)) > thermal_limit:
        raise ValueError(f"linear HDR thermal peak exceeds {thermal_limit:.3f}")
    candidate = repair_mmrfx_safety(source, thermal_limit=thermal_limit) if repair else source
    if not isinstance(candidate, dict):
        candidate = source
    candidate = _sanitize_json_value(candidate)
    if not isinstance(candidate, dict):
        raise TypeError("document must be JSON-compatible")
    for collection_name in ("layers", "lights", "light_envelopes", "dynamic_lights", "transient_dynamic_lights", "dynamic_light_descriptors", "distortions", "sub_emitters"):
        collection = candidate.get(collection_name)
        if isinstance(collection, list):
            for item in collection:
                _x64_clamp_hdr_fields(item, thermal_limit)
    timeline = candidate.get("timeline")
    if isinstance(timeline, dict):
        for item in (timeline.get("tracks"), timeline.get("lights"), timeline.get("light_tracks")):
            if isinstance(item, list):
                for entry in item:
                    _x64_clamp_hdr_fields(entry, thermal_limit)
    for event_key in ("x64_event", "vfx_event", "event"):
        event = candidate.get(event_key)
        if isinstance(event, dict):
            _x64_clamp_hdr_fields(event, thermal_limit)
    _x64_clamp_hdr_tree(candidate, thermal_limit)
    after = inspect_mmrfx_safety(candidate, thermal_limit=thermal_limit)
    return candidate, after, bool(repair and float(before.get("thermal_peak", 0.0)) > thermal_limit)


def _x64_event_fallback(document: Mapping[str, Any], pos: Sequence[float], direction: Sequence[float], duration: float, thermal_limit: float) -> dict[str, Any]:
    name = str(document.get("name", "untitled_vfx"))
    lowered = name.lower()
    asset_hash = 2166136261
    for byte in lowered.encode("utf-8"):
        asset_hash = ((asset_hash ^ byte) * 16777619) & 0xFFFFFFFF
    kind = 0
    for layer in document.get("layers", []):
        if isinstance(layer, Mapping):
            kind |= {"emitter": 1, "beam": 2, "ribbon": 8, "ring": 32}.get(str(layer.get("type", "")).lower(), 128)
    if document.get("distortions"):
        kind |= 16
    if not kind:
        kind = 128
    layers = document.get("layers", []) if isinstance(document.get("layers", []), list) else []
    intensity = max((max(0.0, min(thermal_limit, _x64_finite(item.get("hdr_intensity", 1.0)))) for item in layers if isinstance(item, Mapping)), default=1.0)
    first_color = "#FFFFFFFF"
    for layer in layers:
        if isinstance(layer, Mapping):
            first_color = _x64_color_hex(layer.get("color_core", layer.get("color_head", (layer.get("colors") or [first_color])[0] if isinstance(layer.get("colors"), list) else first_color)))
            break
    channels = [int(first_color[index:index + 2], 16) for index in (1, 3, 5, 7)]
    return {"event_id": _x64_u32(document.get("event_id", 0)), "kind": kind, "asset_hash": asset_hash, "flags": _x64_u32(document.get("flags", 0)), "x": pos[0], "y": pos[1], "z": pos[2], "dir_x": direction[0], "dir_y": direction[1], "dir_z": direction[2], "radius": max(0.25, min(512.0, _x64_max_component(document.get("radius", 2.0), 2.0))), "intensity": intensity, "duration_sec": max(0.05, min(30.0, duration)), "color_rgba": channels[0] | (channels[1] << 8) | (channels[2] << 16) | (channels[3] << 24), "reserved0": 0, "reserved1": 0}


def _x64_transient_lights(document: Mapping[str, Any], timeline: MMRFXTimeline, event: Mapping[str, Any], thermal_limit: float) -> list[dict[str, Any]]:
    candidates: list[Mapping[str, Any]] = []
    for collection_name in ("transient_dynamic_lights", "dynamic_light_descriptors", "dynamic_lights", "lights", "light_envelopes"):
        collection = document.get(collection_name)
        if isinstance(collection, list):
            candidates.extend(item for item in collection if isinstance(item, Mapping))
    # Timeline tracks also mirror root lights, including unnamed ones.
    if not candidates:
        if isinstance(document.get("dynamic_light"), dict):
            candidates.append(document["dynamic_light"])
        else:
            candidates.extend(item for item in timeline.light_tracks if isinstance(item, Mapping))
    for track in timeline.tracks:
        if isinstance(track.light_track, Mapping):
            candidates.append(track.light_track)
    lights: list[dict[str, Any]] = []
    names: set[str] = set()
    for index, source in enumerate(candidates):
        name = str(source.get("name", f"{document.get('name', 'vfx')}_light_{index + 1}"))
        if name in names:
            continue
        names.add(name)
        duration = max(0.001, _x64_finite(source.get("duration", source.get("duration_sec", event.get("duration_sec", 1.0))), 1.0))
        color = source.get("color", source.get("color_rgba", source.get("colors", "#FFFFFFFF")))
        if isinstance(color, list):
            color = color[0] if color else "#FFFFFFFF"
        lights.append({"name": name, "type": "point", "mode": "world_3d", "transient": True, "position": _x64_vec3(source.get("position", source.get("offset")), (0.0, 0.0, 0.0)), "delay": max(0.0, _x64_finite(source.get("delay", source.get("start_time", 0.0)))), "duration": duration, "radius": max(0.25, min(512.0, _x64_max_component(source.get("radius", source.get("outer_radius", event.get("radius", 2.0))), 2.0))), "intensity": max(0.0, min(thermal_limit, _x64_finite(source.get("intensity", source.get("hdr_intensity", source.get("thermal_intensity", event.get("intensity", 1.0)))), 1.0))), "color": _x64_color_hex(color), "falloff": str(source.get("falloff", "inverse_square"))})
    return lights


def export_x64_vfx_event_json(
    document: Mapping[str, Any] | MMRFXTimeline | MMRFXComposer,
    pos: Sequence[float] | Mapping[str, Any] = (0.0, 0.0, 0.0),
    direction: Sequence[float] | Mapping[str, Any] = (0.0, 0.0, 1.0),
    *,
    position: Sequence[float] | Mapping[str, Any] | None = None,
    repair: bool = True,
    indent: Optional[int] = 2,
    thermal_limit: float = VFX_V2_HDR_MAX,
) -> bytes:
    """Serialize an MMRFX v2 graph as a renderer_x64 ``MmrVfxEvent`` payload.

    The event keeps the packed renderer ABI fields while ``emitters`` retains
    every authored track in deterministic order.  Light aliases mirror the
    renderer's existing transient dynamic-light descriptor names.  All linear
    HDR values are clamped to the hard 4.5 hot-core limit before serialization.
    """
    if indent is not None and (not isinstance(indent, int) or isinstance(indent, bool) or indent < 0):
        raise ValueError("indent must be a non-negative integer or None")
    limit = max(0.0, min(VFX_V2_HDR_MAX, _x64_finite(thermal_limit, VFX_V2_HDR_MAX)))
    if isinstance(document, MMRFXComposer):
        source, timeline = _timeline_documents(document.document)
    elif isinstance(document, MMRFXTimeline):
        source, timeline = _timeline_documents(document)
    elif isinstance(document, Mapping):
        source, timeline = _timeline_documents(document)
    else:
        raise TypeError("document must be a mapping, MMRFXTimeline, or MMRFXComposer")
    candidate, safety, clamped = _x64_prepare_document(source, repair=repair, thermal_limit=limit)
    if position is not None:
        pos = position
    safe_position = _x64_vec3(pos, (0.0, 0.0, 0.0))
    safe_direction = _x64_vec3(direction, (0.0, 0.0, 1.0))
    try:
        from .vfx_engine import export_to_x64_vfx_event
        event = export_to_x64_vfx_event(candidate, safe_position, safe_direction)
    except (ImportError, TypeError, ValueError, KeyError):
        event = _x64_event_fallback(candidate, safe_position, safe_direction, _x64_finite(candidate.get("duration", 1.0), 1.0), limit)
    event = _sanitize_json_value(event)
    if not isinstance(event, dict):
        raise ValueError("renderer_x64 event exporter returned an invalid payload")
    event["intensity"] = max(0.0, min(limit, _x64_finite(event.get("intensity", 1.0), 1.0)))
    emitters: list[dict[str, Any]] = []
    for track in timeline.tracks:
        item = _sanitize_json_value(track.to_mapping())
        if not isinstance(item, dict):
            continue
        item["track_id"] = str(item.get("track_id", track.track_id))
        item["name"] = str(item.get("name", track.name))
        item["type"] = str(item.get("type", track.data.get("type", "emitter"))).lower()
        item["start_time"] = max(0.0, _x64_finite(item.get("start_time", track.start_time)))
        item["end_time"] = max(item["start_time"], _x64_finite(item.get("end_time", track.end_time), track.end_time))
        item["delay"] = max(0.0, _x64_finite(item.get("delay", 0.0)))
        item["duration"] = max(0.001, _x64_finite(item.get("duration", item["end_time"] - item["start_time"]), 1.0))
        item["burst"] = max(0.0, _x64_finite(item.get("burst", track.burst)))
        item["rate"] = max(0.0, _x64_finite(item.get("rate", track.particle_rate)))
        item["hdr_intensity"] = max(0.0, min(limit, _x64_finite(item.get("hdr_intensity", 1.0), 1.0)))
        item["thermal_intensity"] = max(0.0, min(limit, _x64_finite(item.get("thermal_intensity", item["hdr_intensity"]), item["hdr_intensity"])))
        item["size_curve"] = _x64_curve(item.get("size_curve"), item.get("size", 1.0), limit)
        item["color_curve"] = _x64_curve(item.get("color_curve"), (item.get("colors") or ["#FFFFFFFF"])[0] if isinstance(item.get("colors"), list) else "#FFFFFFFF", limit, color=True)
        item["thermal_curve"] = _x64_curve(item.get("thermal_curve"), item["thermal_intensity"], limit)
        _x64_clamp_hdr_tree(item, limit)
        emitters.append(item)
    lights = _x64_transient_lights(candidate, timeline, event, limit)
    graph = candidate.get("node_graph") if isinstance(candidate.get("node_graph"), Mapping) else timeline.node_graph
    payload: dict[str, Any] = {
        "schema": "renderer_x64.vfx_event",
        "renderer": "renderer_x64",
        "schema_version": MMRFX_SCHEMA_VERSION,
        "abi": "MmrVfxEvent",
        "x64_version": "2.0",
        "name": str(candidate.get("name", "untitled_vfx")),
        "linear_hdr_limit": limit,
        "linear_hdr": {"safe": bool(safety.get("safe", True)), "thermal_peak": min(limit, _x64_finite(safety.get("thermal_peak", 0.0))), "clamped": clamped},
        "event": event,
        "x64_event": event,
        "emitters": emitters,
        "transient_lights": lights,
        "transient_dynamic_lights": lights,
        "dynamic_light_descriptors": lights,
        "node_graph": _sanitize_json_value(graph),
        "sub_emitter_events": _sanitize_json_value(timeline.sub_emitter_events),
        "safety": {"safe": bool(safety.get("safe", True)), "thermal_peak": min(limit, _x64_finite(safety.get("thermal_peak", 0.0))), "particle_count": _x64_finite(safety.get("particle_count", 0.0)), "estimated_vram_bytes": int(max(0.0, _x64_finite(safety.get("estimated_vram_bytes", 0.0)))), "max_particles": int(max(0.0, _x64_finite(safety.get("max_particles", MMRFX_MAX_PARTICLES), MMRFX_MAX_PARTICLES))), "max_vram_bytes": int(max(0.0, _x64_finite(safety.get("max_vram_bytes", MMRFX_MAX_VRAM_BYTES), MMRFX_MAX_VRAM_BYTES)))},
    }
    try:
        return (json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=indent, sort_keys=True) + "\n").encode("utf-8")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"unable to serialize renderer_x64 VFX event: {exc}") from exc


def _copy_track(item: Mapping[str, Any], kind: str, duration: float) -> dict[str, Any]:
    result = dict(item)
    result["type"] = kind
    result.setdefault("blend", "additive")
    result.setdefault("delay", 0.0)
    result.setdefault("duration", max(0.0, float(duration)))
    if kind == "emitter":
        result.setdefault("render_mode", "billboard")
        result.setdefault("burst", 1)
        result.setdefault("rate", 0.0)
        result.setdefault("spread_deg", 180.0)
        result.setdefault("speed", [0.0, 0.0])
        result.setdefault("life", [0.3, 0.8])
        result.setdefault("size", [8.0, 8.0])
        result.setdefault("gravity", 0.0)
        result.setdefault("drag", 0.0)
        result.setdefault("hdr_intensity", 1.0)
        result.setdefault("offset", [0.0, 0.0, 0.0])
        result.setdefault("dir", [0.0, 0.0, 1.0])
        result.setdefault("colors", ["#FFFFFFFF", "#FFFFFF00"])
    elif kind == "ribbon":
        result.setdefault("mode", "projectile")
        result.setdefault("life", 0.4)
        result.setdefault("width", 8.0)
        result.setdefault("width_tail", 4.0)
        result.setdefault("uv_scroll", 0.0)
        result.setdefault("hdr_intensity", 1.0)
        result.setdefault("subdiv", 3)
        result.setdefault("offset", [0.0, 0.0, 0.0])
        result.setdefault("color_head", "#FFFFFFFF")
        result.setdefault("color_tail", "#FFFFFF00")
    elif kind == "beam":
        result.setdefault("mode", "lightning")
        result.setdefault("width", 8.0)
        result.setdefault("jitter", 0.0)
        result.setdefault("jitter_hz", 0.0)
        result.setdefault("uv_scroll", 0.0)
        result.setdefault("hdr_intensity", 1.0)
        result.setdefault("segments", 8)
        result.setdefault("branches", 0)
        result.setdefault("offset", [0.0, 0.0, 0.0])
        result.setdefault("end_offset", [100.0, 0.0, 0.0])
        result.setdefault("color_core", "#FFFFFFFF")
        result.setdefault("color_glow", "#68C4FFAA")
    elif kind == "ring":
        result.setdefault("inner_radius", [0.0, 0.0])
        result.setdefault("outer_radius", [8.0, 32.0])
        result.setdefault("segments", 32)
        result.setdefault("uv_scroll", [0.0, 0.0])
        result.setdefault("hdr_intensity", 1.0)
        result.setdefault("distortion_strength", 0.0)
        result.setdefault("dissolve_edge_width", 0.0)
        result.setdefault("polar_uv", False)
        result.setdefault("offset", [0.0, 0.0, 0.0])
        result.setdefault("colors", ["#FFFFFFFF", "#FFFFFF00"])
    return result


def build_mmrfx_v2_doc(
    name: str,
    *,
    duration: float = 2.0,
    emitters: Sequence[dict] = (),
    ribbons: Sequence[dict] = (),
    beams: Sequence[dict] = (),
    rings: Sequence[dict] = (),
    distortions: Sequence[dict] = (),
    sub_emitters: Sequence[dict] = (),
    lights: Sequence[dict] = (),
    meta: Optional[dict] = None,
    timeline: Optional[Mapping[str, Any] | MMRFXTimeline] = None,
    version: int = 2,
    tag: str = "",
    ground_decal=None,
    dynamic_light=None,
) -> Dict[str, Any]:
    """Build a canonical MMRFX v2 document from typed track collections."""
    layers: list[dict[str, Any]] = []
    for kind, tracks in (("emitter", emitters), ("ribbon", ribbons), ("beam", beams), ("ring", rings)):
        for item in tracks:
            if not isinstance(item, Mapping):
                raise TypeError(f"{kind} tracks must be mappings")
            layers.append(_copy_track(item, kind, duration))

    doc: dict[str, Any] = {
        "schema_version": MMRFX_SCHEMA_VERSION,
        "name": str(name),
        "duration": duration,
        "loop": False,
        "textures": [],
        "layers": layers,
    }
    if type(version) is not int or version not in (2, 3):
        raise ValueError("Unsupported MMRFX version")
    if version == 3 or tag:
        doc.update(version=version, tag=tag or name)
    for key, value in (("ground_decal", ground_decal), ("dynamic_light", dynamic_light)):
        if value is not None:
            doc[key] = _sanitize_json_value(value)
    if distortions:
        doc["distortions"] = [dict(item) for item in distortions]
    if sub_emitters:
        doc["sub_emitters"] = [dict(item) for item in sub_emitters]
    if lights:
        doc["lights"] = [dict(item) for item in lights]
    if meta is not None:
        doc["meta"] = dict(meta)
    if timeline is not None:
        doc["timeline"] = timeline.to_mapping() if isinstance(timeline, MMRFXTimeline) else _sanitize_json_value(timeline)

    # Keep texture references in the canonical top-level collection.  Explicit
    # metadata is not interpreted as a filesystem path.
    textures: list[dict[str, str]] = []
    seen: set[str] = set()
    for value in layers + list(doc.get("distortions", [])):
        if not isinstance(value, Mapping):
            continue
        for key in _TEXTURE_KEYS:
            candidate = value.get(key)
            if isinstance(candidate, str):
                if candidate not in seen:
                    seen.add(candidate)
                    textures.append({"path": candidate})
    decal = doc.get("ground_decal")
    if isinstance(decal, dict):
        path = decal.get("texture")
        if isinstance(path, str) and path.strip() and path not in seen and _relative_texture_path(path):
            textures.append({"path": path})
    doc["textures"] = textures
    return doc


def _format_version(doc, default=None):
    schema = doc.get("schema_version", default)
    version = doc.get("version", schema)
    # Legacy blueprints put the authoring release in the runtime version slot.
    if version == VFX_V2_VERSION and schema == 2:
        version = 2
    if "schema_version" in doc and (type(schema) is not int or schema not in (2, 3)):
        return None
    return version if type(version) is int and version in (2, 3) else None


def canonical_mesh_shape(shape: Any) -> str:
    if shape is None or shape == "":
        return "dome"
    if isinstance(shape, str):
        shape = _MESH_ALIASES.get(shape, shape)
        if shape in MMRFX_MESH_SHAPES:
            return shape
    raise ValueError("Unsupported mesh_shape")


def validate_emitter(layer):
    mode = layer.get("render_mode", "billboard")
    if mode == "mesh" and (layer.get("mesh_shape") or layer.get("mesh_path")):
        mode = "mesh_3d"
    if not isinstance(mode, str) or mode not in _RENDER_MODES or mode == "mesh":
        raise ValueError("Invalid render_mode")
    if layer.get("mesh_shape", "") not in (*MMRFX_MESH_SHAPES, *_MESH_ALIASES):
        raise ValueError("Invalid mesh_shape")
    path = layer.get("mesh_path", "")
    if not isinstance(path, str) or path and (
        ".." in path or path.startswith(("/", "\\")) or re.search(r'[:<>"|?*\x00-\x1f\x7f-\x9f]', path)
        or Path(path).suffix.lower() not in (".glb", ".mdx")
        or any(part.endswith((" ", ".")) and part != "." for part in path.replace("\\", "/").split("/"))
    ):
        raise ValueError("Invalid mesh_path")
    if not isinstance(layer.get("mesh_align_velocity", False), bool):
        raise ValueError("Invalid mesh_align_velocity")
    if layer.get("emit_shape", "box") not in ("point", "box", "sphere", "ring", "cone"):
        raise ValueError("Invalid emit_shape")
    for key, limit in (("shape_radius", 4096), ("shape_inner_radius", 4096), ("stretch_scale", 16)):
        value = layer.get(key, 0)
        if type(value) not in (float, int) or not 0 <= value <= limit:
            raise ValueError(f"Invalid {key}")
    return mode


def ring_fbm(angle, time):
    # Periodic gradient noise, four octaves with halving amplitude.
    total = 0.
    for octave in range(4):
        period = 7 << octave
        x = angle/math.tau*period + time*(1+octave)
        i = math.floor(x)
        f = x-i
        w = f*f*(3-2*f)
        total += ((1-w)*f*math.sin((i % period)*45.31)
                  + w*(f-1)*math.sin(((i+1) % period)*45.31))/(1 << octave)
    return total


def radial_emission(layer, angle, seed):
    shape = layer.get("emit_shape", "box")
    if shape in ("point", "box"):
        return None
    outer = layer.get("shape_radius", 0)
    inner = min(outer, layer.get("shape_inner_radius", 0))
    u = (seed*137.73+.31) % 1
    power = 3 if shape == "sphere" else 2
    r = (inner**power + u*(outer**power-inner**power))**(1/power)
    z = 2*((seed*83.19+.39) % 1)-1 if shape == "sphere" else 0
    xy = math.sqrt(1-z*z)
    x, y = xy*math.cos(angle), xy*math.sin(angle)
    direction = (x*.6, y*.6, .8) if shape == "cone" else (x, y, z)
    return (x*r, y*r, z*r), direction


@lru_cache(maxsize=16)
def particle_mesh(shape):
    """Local Z is the forward axis. Faces carry optional GLB normals."""
    if shape in ("crescent_arc", "shockwave_cone", "dome", "vortex_funnel", "pillar", "icicle"):
        def point(i, j):
            u, v = i/10, j/3
            a = math.tau*u
            if shape == "crescent_arc":
                a = (u-.5)*4
                r, z = .7+.35*v*math.sin(math.pi*u), .25*v
            elif shape == "shockwave_cone":
                r, z = .15+.85*v, .55*(1-v)
            elif shape == "dome":
                r, z = math.cos(v*math.pi/2), math.sin(v*math.pi/2)
            elif shape == "vortex_funnel":
                a += 2*v
                r, z = .14+.8*v*v, 2*v-1
            else:
                r, z = (.31 if shape == "pillar" else .38*(1-v)), 2*v-1
            return r*math.cos(a), r*math.sin(a), z
        return tuple(((point(i,j), point(i+1,j), point(i+1,j+1), point(i,j+1)), ())
                     for i in range(10) for j in range(3))
    n, width, depth, height, tip = {
        "crystal_shard": (6, .39, .39, .58, 1.25),
        "ember_shard": (3, .34, .18, .2, 1.45),
        "debris_plate": (5, 1., .68, .08, .12),
        "rock_chunk": (7, .88, .79, .4, .84),
    }[shape or "rock_chunk"]

    def vertex(i, side):
        a = math.tau*i/n
        irregular = shape != "crystal_shard"
        r = 1+.22*math.sin(17*i+side) if irregular else 1
        return width*r*math.cos(a), depth*r*math.sin(a), side*height*r

    faces = []
    for i in range(n):
        j = (i+1) % n
        faces.append(((vertex(i,-1), vertex(j,-1), vertex(j,1), vertex(i,1)), ()))
        for side in (-1, 1):
            a, b = (i,j) if side > 0 else (j,i)
            faces.append(((vertex(a,side), vertex(b,side), (.24 if n == 3 else 0, 0, side*tip)), ()))
    return tuple(faces)


def particle_frame(velocity, align, phase):
    """Orthonormal local axes expressed in world coordinates."""
    if align and math.hypot(*velocity) > 1e-6:
        x, y, z = velocity
        yaw, pitch, roll = math.atan2(y,x), math.atan2(math.hypot(x,y),z), 0
    else:
        yaw, pitch, roll = phase, phase*.73, phase*1.37
    a, b = math.cos(yaw), math.sin(yaw)
    c, d = math.cos(pitch), math.sin(pitch)
    e, f = math.cos(roll), math.sin(roll)
    return ((a*c*e-b*f, b*c*e+a*f, -d*e),
            (-a*c*f-b*e, -b*c*f+a*e, d*f), (a*d, b*d, c))


def parse_particle_glb(data):
    """Decode the first static triangle primitive in a self-contained GLB 2."""
    def require(condition):
        if not condition:
            raise ValueError("Invalid particle GLB")

    require(28 <= len(data) <= 16*1024*1024)
    magic, version, length, size, tag = struct.unpack_from("<4sIII4s", data)
    require((magic, version, length, tag) == (b"glTF", 2, len(data), b"JSON"))
    require(size % 4 == 0 and size <= 1024*1024 and 28+size <= length)
    doc = json.loads(data[20:20+size])
    require(doc["asset"]["version"] == "2.0")
    count, tag = struct.unpack_from("<I4s", data, 20+size)
    require(tag == b"BIN\0" and count+28+size == length)
    binary = memoryview(data)[28+size:]
    buffer = doc["buffers"][0]
    require("uri" not in buffer and 0 < buffer["byteLength"] <= count)
    primitive = doc["meshes"][0]["primitives"][0]
    require(primitive.get("mode", 4) == 4)

    def read(index, vector=True):
        require(type(index) is int and index >= 0)
        acc = doc["accessors"][index]
        require("sparse" not in acc and acc["bufferView"] >= 0)
        view = doc["bufferViews"][acc["bufferView"]]
        require(view["buffer"] == 0 and acc["type"] == ("VEC3" if vector else "SCALAR"))
        fmt = ({5126: "3f"} if vector else {5121: "B", 5123: "H", 5125: "I"})[acc["componentType"]]
        unpack = struct.Struct("<"+fmt)
        stride = view.get("byteStride", unpack.size)
        offset, start = acc.get("byteOffset", 0), view.get("byteOffset", 0)
        n = acc["count"]
        require(0 < n <= 12288 and unpack.size <= stride <= 252 and min(start, offset) >= 0)
        require(offset+(n-1)*stride+unpack.size <= view["byteLength"] <= buffer["byteLength"]-start)
        result = [unpack.unpack_from(binary, start+offset+i*stride) for i in range(n)]
        require(all(math.isfinite(x) for row in result for x in row))
        return [(x,-z,y) for x,y,z in result] if vector else [row[0] for row in result]

    attrs = primitive["attributes"]
    points = read(attrs["POSITION"])
    normals = read(attrs["NORMAL"]) if "NORMAL" in attrs else []
    require(all(.99 <= math.hypot(*normal) <= 1.01 for normal in normals))
    indices = read(primitive["indices"], False) if "indices" in primitive else range(len(points))
    require(len(indices)%3 == 0 and max(indices) < len(points) and (not normals or len(normals)==len(points)))
    center = [(max(axis)+min(axis))/2 for axis in zip(*points)]
    scale = max(math.dist(p, center) for p in points)
    require(scale > 0)
    points = [tuple((v-c)/scale for v,c in zip(point, center)) for point in points]
    return tuple((tuple(points[k] for k in tri), tuple(normals[k] for k in tri) if normals else ())
                 for tri in (indices[i:i+3] for i in range(0,len(indices),3)))


@lru_cache(maxsize=4)
def _read_particle_glb(path, modified):
    with path.open("rb") as source:
        data = source.read(16*1024*1024+1)
    try:
        return parse_particle_glb(data)
    except (ValueError, LookupError, TypeError, AttributeError, OverflowError, RecursionError, struct.error):
        # Cache failed decodes until the asset changes, too.
        return particle_mesh("rock_chunk")


def preview_mesh(layer, roots):
    name = layer.get("mesh_path")
    try:
        if not name:
            return particle_mesh(canonical_mesh_shape(layer.get("mesh_shape") or "rock_chunk"))
        validate_emitter(layer)
        if name.lower().endswith(".glb"):
            for root in roots:
                root = Path(root).resolve()
                path = (root/name.replace("\\", "/")).resolve()
                if path.is_relative_to(root) and path.suffix.lower() == ".glb" and path.is_file():
                    return _read_particle_glb(path, path.stat().st_mtime_ns)
    except (OSError, RuntimeError, ValueError, TypeError, AttributeError):
        pass
    return particle_mesh("rock_chunk")


def normalize(doc: Mapping[str, Any]) -> dict:
    """Copy v2 authoring or v2/v3 runtime data without stripping layer extensions."""
    version = _format_version(doc, 2)
    if version is None:
        raise ValueError("Unsupported MMRFX version")
    layers = doc.get("layers")
    if not isinstance(layers, (list, tuple)) or not all(isinstance(layer, Mapping) for layer in layers):
        raise ValueError("Expected MMRFX layer objects")
    if len(layers) > MMRFX_MAX_LAYERS:
        raise ValueError("Too many layers")
    result = _sanitize_json_value(doc)
    result["version"] = version
    result.setdefault("name", result.get("tag") or "untitled_vfx")
    result.setdefault("duration", 1.0)
    for raw, layer in zip(layers, result["layers"]):
        layer.setdefault("type", "emitter")
        if layer["type"] == "emitter":
            # Check the original numbers before sanitization can hide NaN/Inf.
            mode = validate_emitter(raw)
            if "render_mode" in layer:
                layer["render_mode"] = mode
        if layer["type"] in ("mesh", "mesh_fx"):
            layer["type"] = "mesh"
            layer["mesh_shape"] = canonical_mesh_shape(layer.get("mesh_shape"))
        elif "mesh_shape" in layer and layer["mesh_shape"] != "":
            layer["mesh_shape"] = canonical_mesh_shape(layer["mesh_shape"])
    return result


def layer_color_stops(layer: Mapping[str, Any]) -> list:
    return [layer.get("color_start", layer.get("color_core", layer.get("color", "#FFFFFFFF"))),
            layer.get("color_end", layer.get("color_glow", "#FFFFFF00"))]


def _fold_distortions(doc: dict) -> None:
    layers = doc["layers"]
    sources = doc.get("distortions")
    if not isinstance(sources, list):
        return
    names = {layer["name"] for layer in layers if isinstance(layer.get("name"), str)}
    for index, source in enumerate(sources, 1):
        if not isinstance(source, dict):
            continue
        strength = _clamp_number(source.get("strength"), 0.0, 10.0)
        name = str(source.get("name") or f"distortion_{index}")
        if not strength or name in names:
            continue
        names.add(name)
        if len(layers) >= MMRFX_MAX_LAYERS:
            # Preserve the strongest contribution without accumulating on re-export.
            for layer in layers:
                if layer["type"] in ("ring", "mesh", "emitter"):
                    strength = max(strength, _clamp_number(layer.get("heat_distortion"), 0.0, 10.0),
                                   _clamp_number(layer.get("distortion_strength"), 0.0, 10.0))
                    layer["heat_distortion"] = layer["distortion_strength"] = strength
                    break
            continue
        radius = max(0.0, _finite_number(source.get("radius"), 128.0))
        layers.append({
            "type": "ring", "name": name,
            "delay": max(0.0, _finite_number(source.get("delay"))),
            "duration": max(0.001, _finite_number(source.get("duration"), _finite_number(doc["duration"], 1.0))),
            "inner_r": [0.0, radius * 0.65], "outer_r": [max(8.0, radius * 0.2), radius],
            "segments": 32, "blend": "alpha", "soft_depth": True, "hdr_intensity": 0.1,
            "distortion_strength": strength, "heat_distortion": strength,
            "color_start": "#FFFFFF00", "color_end": "#FFFFFF00",
        })


def _fold_runtime_effects(doc: dict) -> None:
    _fold_distortions(doc)
    layers = doc["layers"]
    light = next(_effects(doc, "dynamic_light", _LIGHT_LISTS), None)
    if light is not None and not any("light" in layer for layer in layers):
        for layer in layers:
            if layer["type"] in ("emitter", "mesh", "beam", "chain", "chain_lightning"):
                layer["light"] = {
                    "enable": True,
                    "radius": _clamp_number(light.get("radius"), 10.0, 2048.0, 128.0),
                    "intensity": _clamp_number(light.get("intensity"), 0.0, 20.0, 1.0),
                    "color": _x64_color_hex(light.get("color")),
                }
                break
    decal = next(_effects(doc, "ground_decal", _DECAL_LISTS), None)
    if decal is not None and not any("ground_decal" in layer for layer in layers):
        targets = [layer for layer in layers if layer["type"] in ("ring", "mesh", "emitter")]
        if targets:
            texture = decal.get("texture")
            target = next((layer for layer in targets if texture and layer.get("texture") == texture), targets[0])
            target["ground_decal"] = {
                "enabled": True,
                "radius": _clamp_number(decal.get("radius"), 0.0, 65536.0, 128.0),
                "opacity": _clamp_number(decal.get("opacity"), 0.0, 1.0, 1.0),
            }


def export_runtime_mmrfx_v3(doc: dict, *, tag: str = "") -> dict:
    """Translate authoring aliases to the v3 wire format, keeping authored VFX extensions."""
    result = normalize(doc)
    result.pop("schema_version", None)
    result.pop("vfx_version", None)
    tag = tag or result.get("tag") or result["name"]
    if not isinstance(tag, str) or not tag.strip() or len(tag.encode("utf-8")) >= 64:
        raise ValueError("Invalid VFX tag")
    result.update(version=3, tag=tag)
    _fold_runtime_effects(result)
    if not 1 <= len(result["layers"]) <= MMRFX_MAX_LAYERS:
        raise ValueError("Expected 1 to 32 layers")
    for layer in result["layers"]:
        if layer["type"] not in (*_TRACK_TYPES, "mesh", "chain", "chain_lightning"):
            raise ValueError("Unknown VFX layer type")
        layer.setdefault("polar", layer.pop("polar_uv", False))
        layer.setdefault("colors", layer_color_stops(layer))
        width = layer.pop("dissolve_edge_width", 0.)
        layer.setdefault("dissolve_width", _clamp_number(width, 0., .35))
        layer.setdefault("dissolve_color", layer.pop("dissolve_edge_color", "#FFFFFFFF"))
        layer.setdefault("blackbody", False)
        layer.setdefault("lit_smoke", False)
        layer.setdefault("soft_depth", True)
        if layer["type"] == "mesh":
            layer["mesh_shape"] = canonical_mesh_shape(layer.get("mesh_shape"))
        elif layer["type"] != "emitter" and layer.get("mesh_shape", "") == "":
            layer.pop("mesh_shape", None)
        layer.setdefault("heat_distortion", layer.get("distortion_strength", 0.))
        for key, alias in (("soft_range", "soft_depth_fade_range"), ("curl_strength", "curl_turbulence"),
                           ("bounce_enable", "ground_bounce")):
            if alias in layer:
                layer.setdefault(key, layer[alias])
        for key in ("speed", "rot_speed"):
            if _format_version(doc) != 3 and type(layer.get(key)) in (int, float):
                layer[key] = [layer[key], layer[key]]
    if len(json.dumps(result, allow_nan=False, ensure_ascii=False).encode("utf-8")) > MMRFX_MAX_ASSET_BYTES:
        raise ValueError("MMRFX asset too large")
    return result


def _walk_numbers(value: Any, path: str, errors: list[str]) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        try:
            finite = math.isfinite(float(value))
        except (OverflowError, ValueError):
            finite = False
        if not finite:
            errors.append(f"{path} must be finite")
    if isinstance(value, Mapping):
        for key, item in value.items():
            _walk_numbers(item, f"{path}.{key}", errors)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _walk_numbers(item, f"{path}[{index}]", errors)


def _walk_constraints(value: Any, path: str, errors: list[str]) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_text = str(key)
            lower = key_text.lower()
            item_path = f"{path}.{key_text}"
            if lower in _NON_NEGATIVE_PARTS:
                for number in _numeric_values(item):
                    if number < 0:
                        errors.append(f"{item_path} must be non-negative")
                        break
            if "bezier" in lower or "control_point" in lower or "controlpoints" in lower:
                if isinstance(item, (list, tuple)) and len(item) > 16:
                    errors.append(f"{item_path} exceeds 16 Bezier control points")
            if lower in {"blend", "blend_mode"} and isinstance(item, str) and item.lower() not in _BLEND_MODES:
                errors.append(f"{item_path} has invalid blend mode")
            if lower in {"render", "render_mode"} and isinstance(item, str) and item.lower() not in _RENDER_MODES:
                errors.append(f"{item_path} has invalid render mode")
            _walk_constraints(item, item_path, errors)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _walk_constraints(item, f"{path}[{index}]", errors)


def _numeric_values(value: Any) -> list[float]:
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        try:
            return [float(value)]
        except (OverflowError, ValueError):
            return []
    if isinstance(value, (list, tuple)):
        result: list[float] = []
        for item in value:
            result.extend(_numeric_values(item))
        return result
    return []


def _reference_names(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        for key in ("name", "id", "tag", "ref", "target"):
            candidate = value.get(key)
            if isinstance(candidate, str):
                return [candidate]
        return []
    if isinstance(value, (list, tuple)):
        result: list[str] = []
        for item in value:
            result.extend(_reference_names(item))
        return result
    return []


def _validate_node_graph(graph: Any, path: str, errors: list[str]) -> None:
    if graph is None:
        return
    if not isinstance(graph, Mapping):
        errors.append(f"{path} must be an object")
        return
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    if not isinstance(nodes, list):
        errors.append(f"{path}.nodes must be an array")
        nodes = []
    if not isinstance(edges, list):
        errors.append(f"{path}.edges must be an array")
        edges = []
    node_ids: set[str] = set()
    for index, node in enumerate(nodes):
        if not isinstance(node, Mapping):
            errors.append(f"{path}.nodes[{index}] must be an object")
            continue
        node_id = node.get("id")
        if node_id is None or isinstance(node_id, bool) or not str(node_id):
            errors.append(f"{path}.nodes[{index}] needs a non-empty id")
            continue
        node_text = str(node_id)
        if node_text in node_ids:
            errors.append(f"{path}.nodes[{index}] duplicates node id {node_text}")
        node_ids.add(node_text)
    adjacency: dict[str, set[str]] = {node_id: set() for node_id in node_ids}
    for index, edge in enumerate(edges):
        if not isinstance(edge, Mapping):
            errors.append(f"{path}.edges[{index}] must be an object")
            continue
        source, target = edge.get("source"), edge.get("target")
        if source is None or target is None or not str(source) or not str(target):
            errors.append(f"{path}.edges[{index}] needs source and target")
            continue
        source_text, target_text = str(source), str(target)
        if source_text not in node_ids or target_text not in node_ids:
            errors.append(f"{path}.edges[{index}] references an unknown node")
            continue
        if source_text == target_text:
            errors.append(f"{path}.edges[{index}] contains a self-cycle")
        adjacency[source_text].add(target_text)

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> None:
        if node in visiting:
            errors.append(f"{path}.edges contains a cycle")
            return
        if node in visited:
            return
        visiting.add(node)
        for child in adjacency.get(node, ()):
            visit(child)
        visiting.remove(node)
        visited.add(node)

    for node_id in node_ids:
        visit(node_id)


def _validate_keyframe_times(value: Any, path: str, duration: float, errors: list[str]) -> None:
    def validate_points(points: Any, points_path: str) -> None:
        if not isinstance(points, (list, tuple)):
            errors.append(f"{points_path} must be an array")
            return
        for index, point in enumerate(points):
            point_path = f"{points_path}[{index}]"
            raw_time = point.get("time", point.get("t", point.get("at", 0.0))) if isinstance(point, Mapping) else point[0] if isinstance(point, (list, tuple)) and point else 0.0
            try:
                numeric_time = float(raw_time)
                valid_time = not isinstance(raw_time, bool) and isinstance(raw_time, (int, float)) and math.isfinite(numeric_time) and 0.0 <= numeric_time <= duration
            except (OverflowError, ValueError, TypeError):
                valid_time = False
            if not valid_time:
                errors.append(f"{point_path} has an invalid non-negative time")

    if isinstance(value, Mapping):
        for key, item in value.items():
            item_path = f"{path}.{key}"
            lower = str(key).lower()
            if lower == "keyframes" and isinstance(item, Mapping):
                for channel, points in item.items():
                    validate_points(points, f"{item_path}.{channel}")
            elif lower in {"keyframes", "size_curve", "color_curve", "thermal_curve", "position_keyframes", "size_keyframes", "color_keyframes", "intensity_keyframes"}:
                validate_points(item, item_path)
            _validate_keyframe_times(item, item_path, duration, errors)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _validate_keyframe_times(item, f"{path}[{index}]", duration, errors)


def _validate_range_pairs(value: Any, path: str, errors: list[str]) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            item_path = f"{path}.{key}"
            if str(key).lower() in {"life", "size", "speed", "inner_radius", "outer_radius"} and isinstance(item, (list, tuple)) and len(item) >= 2:
                numbers = _numeric_values(item[:2])
                if len(numbers) >= 2 and numbers[0] > numbers[1]:
                    errors.append(f"{item_path} range is inverted")
            _validate_range_pairs(item, item_path, errors)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _validate_range_pairs(item, f"{path}[{index}]", errors)


def _validate_sub_emitter_graph(doc: Mapping[str, Any], errors: list[str]) -> None:
    entries = doc.get("sub_emitters", [])
    if entries is None:
        return
    if not isinstance(entries, list):
        errors.append("sub_emitters must be an array")
        return
    graph: dict[str, list[str]] = {}

    def register(entry: Mapping[str, Any], location: str) -> None:
        name = entry.get("name", entry.get("id", entry.get("tag")))
        if not isinstance(name, str) or not name:
            errors.append(f"{location} needs a name")
            return
        refs: list[str] = []
        for key in ("sub_emitter", "sub_emitters", "children", "emitters", "ref", "target"):
            if key in entry:
                refs.extend(_reference_names(entry[key]))
                nested = entry[key]
                if isinstance(nested, Mapping):
                    register(nested, f"{location}.{key}")
                elif isinstance(nested, list):
                    for nested_index, nested_item in enumerate(nested):
                        if isinstance(nested_item, Mapping):
                            register(nested_item, f"{location}.{key}[{nested_index}]")
        if name in graph:
            errors.append(f"{location} duplicates sub_emitter name {name}")
            return
        graph[name] = refs

    for index, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            errors.append(f"sub_emitters[{index}] must be an object")
            continue
        register(entry, f"sub_emitters[{index}]")
    visiting: set[str] = set()
    memo: dict[str, int] = {}

    def visit(node: str) -> int:
        if node in visiting:
            errors.append("sub_emitters contains a cycle")
            return 0
        if node in memo:
            return memo[node]
        visiting.add(node)
        deepest = 0
        for child in graph.get(node, []):
            if child in graph:
                deepest = max(deepest, 1 + visit(child))
        visiting.remove(node)
        memo[node] = deepest
        if deepest > 2:
            errors.append("sub_emitters depth exceeds 2")
        return deepest

    for node in graph:
        visit(node)
        for child in graph[node]:
            if child not in graph:
                errors.append(f"sub_emitters.{node} references unknown child {child}")


def _relative_texture_path(path: str) -> bool:
    normalized = path.replace("\\", "/")
    return bool(path) and "\x00" not in path and not (
        normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized) or ".." in normalized.split("/")
    )


def _validate_texture_paths(doc: Mapping[str, Any], errors: list[str]) -> None:
    textures = doc.get("textures", [])
    if not isinstance(textures, list):
        errors.append("textures must be an array")
        return
    for index, item in enumerate(textures):
        path = item.get("path") if isinstance(item, Mapping) else item
        if not isinstance(path, str) or not path or "\x00" in path:
            errors.append(f"textures[{index}] must have a relative path")
            continue
        if not _relative_texture_path(path):
            errors.append(f"textures[{index}] must not contain an absolute or traversing path")

    def walk(value: Any, path: str) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                key_text = str(key).lower()
                item_path = f"{path}.{key}"
                if key_text in _TEXTURE_KEYS and isinstance(item, str) and item:
                    if not _relative_texture_path(item):
                        errors.append(f"{item_path} must not contain an absolute or traversing path")
                walk(item, item_path)
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]")

    walk(doc, "$")


def estimate_mmrfx_memory_bytes(doc: Mapping[str, Any]) -> int:
    """Return the compact UTF-8 JSON size used for the hard asset limit."""
    try:
        raw = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, OverflowError):
        return MMRFX_MAX_ASSET_BYTES + 1
    return len(raw)


def validate_mmrfx_v2_doc(doc: Mapping[str, Any]) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []
    counts = {"emitter": 0, "ribbon": 0, "beam": 0, "ring": 0, "distortion": 0, "sub_emitter": 0, "light": 0}
    if not isinstance(doc, Mapping):
        return ValidationResult(False, ["document must be an object"], warnings, 0, counts)

    _walk_numbers(doc, "$", errors)
    _walk_constraints(doc, "$", errors)
    _validate_range_pairs(doc, "$", errors)
    try:
        json.dumps(doc, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, OverflowError):
        errors.append("document contains a non-JSON value")
    if _format_version(doc) is None:
        errors.append("Expected MMRFX version 2 or 3")
    if not isinstance(doc.get("name"), str) or not doc.get("name"):
        errors.append("name must be a non-empty string")
    duration = doc.get("duration")
    try:
        duration_valid = isinstance(duration, (int, float)) and not isinstance(duration, bool) and math.isfinite(float(duration)) and float(duration) >= 0
    except (OverflowError, ValueError):
        duration_valid = False
    if not duration_valid:
        errors.append("duration must be a non-negative number")
    document_duration = float(duration) if duration_valid else 0.0
    layers = doc.get("layers")
    if not isinstance(layers, list) or not layers:
        errors.append("layers must be a non-empty array")
        layers = []
    if len(layers) > MMRFX_MAX_LAYERS:
        errors.append("Too many layers")
    for index, layer in enumerate(layers):
        if not isinstance(layer, Mapping):
            errors.append(f"layers[{index}] must be an object")
            continue
        kind = layer.get("type")
        if kind == "emitter":
            try:
                validate_emitter(layer)
            except ValueError as exc:
                errors.append(f"layers[{index}] {exc}")
        elif layer.get("mesh_shape", "") not in (*MMRFX_MESH_SHAPES, *_MESH_ALIASES):
            errors.append(f"layers[{index}] has unsupported mesh_shape")
        if kind not in (*_TRACK_TYPES, 'mesh', 'mesh_fx'):
            errors.append(f"layers[{index}] has unsupported type")
        elif kind in counts:
            counts[kind] += 1
    for key, count_key in (("distortions", "distortion"), ("sub_emitters", "sub_emitter"), ("lights", "light")):
        value = doc.get(key, [])
        if value is not None and not isinstance(value, list):
            errors.append(f"{key} must be an array")
        elif isinstance(value, list):
            counts[count_key] = len(value)
    for key in ("ground_decal", "dynamic_light"):
        if doc.get(key) is not None and not isinstance(doc[key], dict):
            errors.append(f"{key} must be an object")
    if doc.get("transient_dynamic_lights") is not None and not isinstance(doc["transient_dynamic_lights"], list):
        errors.append("transient_dynamic_lights must be an array")
    _validate_texture_paths(doc, errors)
    _validate_sub_emitter_graph(doc, errors)
    _validate_node_graph(doc.get("node_graph"), "node_graph", errors)
    timeline = doc.get("timeline")
    if timeline is not None:
        if not isinstance(timeline, Mapping):
            errors.append("timeline must be an object")
        else:
            tracks = timeline.get("tracks", [])
            if not isinstance(tracks, list):
                errors.append("timeline.tracks must be an array")
            else:
                track_ids: set[str] = set()
                for index, track in enumerate(tracks):
                    if not isinstance(track, Mapping):
                        errors.append(f"timeline.tracks[{index}] must be an object")
                        continue
                    track_id = track.get("track_id", track.get("id"))
                    if track_id is not None:
                        track_text = str(track_id)
                        if not track_text:
                            errors.append(f"timeline.tracks[{index}] needs a non-empty track_id")
                        elif track_text in track_ids:
                            errors.append(f"timeline.tracks[{index}] duplicates track_id {track_text}")
                        track_ids.add(track_text)
                    raw_start = track.get("start_time", track.get("start", 0.0))
                    raw_end = track.get("end_time", track.get("end", raw_start))
                    start_valid = isinstance(raw_start, (int, float)) and not isinstance(raw_start, bool) and math.isfinite(float(raw_start))
                    end_valid = isinstance(raw_end, (int, float)) and not isinstance(raw_end, bool) and math.isfinite(float(raw_end))
                    start = float(raw_start) if start_valid else 0.0
                    end = float(raw_end) if end_valid else start
                    if not start_valid or not end_valid or start < 0 or end < start or end > document_duration:
                        errors.append(f"timeline.tracks[{index}] has invalid time range")
                    for curve_name in ("size_curve", "color_curve", "thermal_curve"):
                        curve = track.get(curve_name)
                        if curve is not None and not isinstance(curve, list):
                            errors.append(f"timeline.tracks[{index}].{curve_name} must be an array")
                _validate_node_graph(timeline.get("node_graph"), "timeline.node_graph", errors)
    _validate_keyframe_times(doc, "$", max(0.0, document_duration), errors)
    safety = inspect_mmrfx_safety(doc)
    if safety["particle_count"] > MMRFX_MAX_PARTICLES:
        errors.append("particle budget exceeds 100000")
    if safety["estimated_vram_bytes"] > MMRFX_MAX_VRAM_BYTES:
        errors.append("estimated VRAM exceeds 256 MiB")
    estimated = estimate_mmrfx_memory_bytes(doc)
    if estimated > MMRFX_MAX_ASSET_BYTES:
        errors.append("serialized asset exceeds 4 MiB")
    return ValidationResult(not errors, errors, warnings, estimated, counts)


def serialize_mmrfx_v2(doc: Mapping[str, Any], *, indent: int = 2) -> bytes:
    """Serialize a valid document, raising ``ValueError`` for invalid input."""
    result = validate_mmrfx_v2_doc(doc)
    if not result.ok:
        raise ValueError("invalid MMRFX v2 document: " + "; ".join(result.errors))
    if not isinstance(indent, int) or isinstance(indent, bool) or indent < 0:
        raise ValueError("indent must be a non-negative integer")
    try:
        raw = json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=indent, sort_keys=True).encode("utf-8") + b"\n"
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"unable to serialize MMRFX v2 document: {exc}") from exc
    if len(raw) > MMRFX_MAX_ASSET_BYTES:
        compact = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True).encode("utf-8") + b"\n"
        if len(compact) > MMRFX_MAX_ASSET_BYTES:
            raise ValueError("serialized asset exceeds 4 MiB")
        raw = compact
    return raw


def _recipe(name: str, *, duration: float, textures: Sequence[str], emitters: Sequence[dict] = (), ribbons: Sequence[dict] = (), beams: Sequence[dict] = (), rings: Sequence[dict] = (), distortions: Sequence[dict] = (), sub_emitters: Sequence[dict] = (), lights: Sequence[dict] = (), meta: Optional[dict] = None) -> dict[str, Any]:
    doc = build_mmrfx_v2_doc(name, duration=duration, emitters=emitters, ribbons=ribbons, beams=beams, rings=rings, distortions=distortions, sub_emitters=sub_emitters, lights=lights, meta=meta)
    doc["textures"] = [{"path": path} for path in textures]
    return doc


def _sanctuary_nova_v2() -> dict[str, Any]:
    return _recipe("sanctuary_nova_v2", duration=2.6, textures=("vfx/sanctuary_rune.png", "vfx/holy_spark.png"), rings=({"delay": 0.0, "duration": 1.0, "inner_radius": [12.0, 170.0], "outer_radius": [28.0, 210.0], "segments": 64, "uv_scroll": [0.8, -1.2], "hdr_intensity": 4.2, "polar_uv": True, "colors": ["#FFF5C8FF", "#6B35C000"]},), emitters=({"delay": 0.05, "duration": 1.8, "render_mode": "billboard", "burst": 52, "rate": 18.0, "speed": [18.0, 86.0], "life": [0.7, 1.7], "size": [12.0, 34.0], "gravity": 8.0, "vortex": 18.0, "hdr_intensity": 3.8, "colors": ["#FFF8D8FF", "#B78BFFFF", "#26104B00"]},), lights=({"name": "sanctuary_flash", "radius": 180.0, "intensity": 4.5, "color": "#FFE9A8FF"},), meta={"school": "holy", "hero_ultimate": True})


def _abyss_meteor_storm_v2() -> dict[str, Any]:
    return _recipe("abyss_meteor_storm_v2", duration=3.2, textures=("vfx/abyss_meteor.png", "vfx/ember_noise.png"), emitters=({"delay": 0.0, "duration": 0.7, "render_mode": "stretched", "burst": 28, "speed": [300.0, 600.0], "life": [0.45, 0.9], "size": [11.0, 46.0], "gravity": -360.0, "drag": 0.4, "hdr_intensity": 6.0, "offset": [0.0, 0.0, 420.0], "dir": [0.0, 0.0, -1.0], "colors": ["#FFF3C8FF", "#C82E16DD", "#16020800"]}, {"delay": 0.7, "duration": 2.2, "blend": "alpha", "burst": 34, "rate": 14.0, "speed": [6.0, 24.0], "life": [1.0, 2.4], "size": [72.0, 180.0], "hdr_intensity": 0.65, "soft_range": 80.0, "colors": ["#47232FC0", "#09060D00"]}), rings=({"delay": 0.72, "duration": 0.8, "inner_radius": [8.0, 100.0], "outer_radius": [22.0, 160.0], "segments": 48, "distortion_strength": 0.7, "hdr_intensity": 4.4, "polar_uv": True, "colors": ["#FFB347FF", "#2B071000"]},), lights=({"name": "abyss_impact", "radius": 220.0, "intensity": 5.5, "color": "#FF6A32FF"},), meta={"school": "abyss", "hero_ultimate": True})


def _celestial_judgment_beam_v2() -> dict[str, Any]:
    return _recipe("celestial_judgment_beam_v2", duration=2.4, textures=("vfx/celestial_beam.png", "vfx/star_glint.png"), beams=({"delay": 0.15, "duration": 1.5, "mode": "energy", "width": 18.0, "jitter": 3.0, "jitter_hz": 4.0, "segments": 12, "hdr_intensity": 7.0, "offset": [0.0, 0.0, 240.0], "end_offset": [0.0, 0.0, -120.0], "color_core": "#FFFFFFFF", "color_glow": "#B4C8FFFF", "bezier_control_points": [[0, 240, 0], [0, 80, 0], [0, -40, 0]]},), emitters=({"delay": 0.0, "duration": 0.5, "burst": 1, "speed": [0.0, 0.0], "life": [0.45, 0.45], "size": [2.0, 2.0], "hdr_intensity": 6.2, "colors": ["#FFFFFFFF", "#B4C8FF00"]},), meta={"school": "celestial", "hero_ultimate": True})


def _blood_moon_cleave_v2() -> dict[str, Any]:
    return _recipe("blood_moon_cleave_v2", duration=1.35, textures=("vfx/blood_moon_arc.png", "vfx/red_spark.png"), ribbons=({"delay": 0.0, "duration": 0.58, "mode": "blade_arc", "life": 0.45, "width": 58.0, "width_tail": 4.0, "uv_scroll": 6.0, "hdr_intensity": 7.4, "subdiv": 4, "offset": [0.0, 0.0, 48.0], "color_head": "#FFF0D0FF", "color_tail": "#C21F3900"},), emitters=({"delay": 0.04, "duration": 0.6, "render_mode": "stretched", "burst": 38, "speed": [120.0, 340.0], "life": [0.2, 0.55], "size": [4.0, 18.0], "gravity": -90.0, "hdr_intensity": 5.1, "colors": ["#FFE4C7FF", "#D52A46A0", "#25030B00"]},), rings=({"delay": 0.1, "duration": 0.45, "inner_radius": [8.0, 38.0], "outer_radius": [16.0, 64.0], "segments": 40, "hdr_intensity": 3.8, "colors": ["#FFB0A8FF", "#37061000"]},), meta={"school": "blood", "hero_ultimate": True})


def _void_vortex_portal_v2() -> dict[str, Any]:
    return _recipe("void_vortex_portal_v2", duration=3.0, textures=("vfx/void_portal.png", "vfx/void_noise.png"), rings=({"delay": 0.0, "duration": 2.8, "inner_radius": [18.0, 70.0], "outer_radius": [92.0, 168.0], "segments": 64, "uv_scroll": [-1.4, 1.8], "hdr_intensity": 3.6, "distortion_strength": 1.0, "polar_uv": True, "colors": ["#B48CFFFF", "#10062200"]},), emitters=({"delay": 0.0, "duration": 2.7, "burst": 60, "rate": 22.0, "speed": [8.0, 44.0], "life": [0.8, 2.2], "size": [10.0, 34.0], "vortex": -42.0, "drag": 0.6, "hdr_intensity": 2.8, "colors": ["#D5B8FFFF", "#5D2A9C80", "#07030E00"]},), distortions=({"name": "void_ripple", "strength": 0.42, "duration": 2.6, "radius": 150.0},), sub_emitters=({"name": "void_sparks", "children": []},), meta={"school": "void", "hero_ultimate": True})


def _phoenix_rebirth_aura_v2() -> dict[str, Any]:
    return _recipe("phoenix_rebirth_aura_v2", duration=3.4, textures=("vfx/phoenix_flame.png", "vfx/ember_glow.png"), emitters=({"delay": 0.0, "duration": 2.7, "burst": 74, "rate": 26.0, "speed": [20.0, 100.0], "life": [0.65, 1.8], "size": [14.0, 44.0], "gravity": -26.0, "drag": 0.35, "vortex": 24.0, "hdr_intensity": 5.3, "offset": [0.0, 0.0, 20.0], "colors": ["#FFF5B8FF", "#FF7C24E0", "#C52A1780", "#21040A00"]}, {"delay": 1.0, "duration": 2.1, "blend": "alpha", "burst": 32, "rate": 10.0, "speed": [4.0, 20.0], "life": [1.0, 2.2], "size": [80.0, 180.0], "hdr_intensity": 0.6, "soft_range": 88.0, "colors": ["#FFB24B55", "#4A151500"]}), rings=({"delay": 0.0, "duration": 1.2, "inner_radius": [10.0, 190.0], "outer_radius": [26.0, 236.0], "segments": 56, "uv_scroll": [1.2, -0.8], "hdr_intensity": 4.8, "polar_uv": True, "colors": ["#FFD56FFF", "#6B170000"]},), lights=({"name": "phoenix_core", "radius": 240.0, "intensity": 6.0, "color": "#FF9A3DFF"},), meta={"school": "fire", "hero_ultimate": True})


def build_ultimate_4stage_template(
    name: str = "ultimate_4stage_v2",
    *,
    duration: float = 4.0,
    stages: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build a deterministic four-stage v0.6.0 ultimate choreography asset."""
    total = _clamp_number(duration, 0.001, 1_000_000.0, 4.0)
    default_stages = (
        {"name": "charge", "start": 0.0, "duration": total * 0.2, "intensity": 1.0},
        {"name": "cast", "start": total * 0.2, "duration": total * 0.25, "intensity": 2.5},
        {"name": "impact", "start": total * 0.45, "duration": total * 0.2, "intensity": 4.5},
        {"name": "afterglow", "start": total * 0.65, "duration": total * 0.35, "intensity": 1.5},
    )
    authored = list(stages) if stages is not None else list(default_stages)
    sanitized_stages: list[dict[str, Any]] = []
    for index in range(4):
        stage = authored[index] if index < len(authored) and isinstance(authored[index], Mapping) else default_stages[index]
        value = _sanitize_json_value(stage)
        value["name"] = str(value.get("name", default_stages[index]["name"]))
        value["start"] = _clamp_number(value.get("start", default_stages[index]["start"]), 0.0, total, default_stages[index]["start"])
        value["duration"] = _clamp_number(value.get("duration", default_stages[index]["duration"]), 0.001, total, default_stages[index]["duration"])
        value["intensity"] = _clamp_number(value.get("intensity", 1.0), 0.0, VFX_V2_HDR_MAX, 1.0)
        sanitized_stages.append(value)
    doc = _recipe(
        str(name),
        duration=total,
        textures=("vfx/ultimate_core.png", "vfx/ultimate_dissolve.png", "vfx/ultimate_noise.png"),
        emitters=(
            {"delay": 0.0, "duration": total * 0.5, "burst": 48, "rate": 24.0, "hdr_intensity": 3.0, "soft_depth": True, "soft_depth_fade_range": 48.0, "curl_strength": 18.0, "curl_freq": 0.8, "ground_bounce": True, "bounce_restitution": 0.45, "texture": "vfx/ultimate_core.png", "dissolve_texture": "vfx/ultimate_dissolve.png", "dissolve_edge_width": 0.18, "dissolve_edge_glow": 4.5},
            {"delay": total * 0.45, "duration": total * 0.25, "burst": 64, "rate": 0.0, "hdr_intensity": 4.5, "soft_depth": True, "soft_depth_fade_range": 72.0, "curl_strength": 32.0, "curl_freq": 1.2, "ground_bounce": True, "bounce_restitution": 0.6, "texture": "vfx/ultimate_noise.png", "dissolve_texture": "vfx/ultimate_dissolve.png", "dissolve_edge_width": 0.24, "dissolve_edge_glow": 4.5},
        ),
        rings=({"delay": total * 0.45, "duration": total * 0.25, "segments": 48, "hdr_intensity": 4.5, "dissolve_texture": "vfx/ultimate_dissolve.png", "dissolve_edge_width": 0.2, "dissolve_edge_glow": 4.5},),
        meta={"vfx_version": VFX_V2_VERSION, "template": "ultimate_4stage"},
    )
    doc["vfx_version"] = VFX_V2_VERSION
    doc["stages"] = sanitized_stages
    doc["choreography"] = {"stages": sanitized_stages}
    return _sanitize_vfx_v2_doc(doc)


def build_boss_aura_template(
    name: str = "boss_aura_v2",
    *,
    duration: float = 6.0,
    radius: float = 220.0,
) -> Dict[str, Any]:
    """Build a looping-safe boss aura with soft depth, curl, dissolve, and bounce."""
    total = _clamp_number(duration, 0.001, 1_000_000.0, 6.0)
    aura_radius = _clamp_number(radius, 0.0, 1_000_000.0, 220.0)
    doc = _recipe(
        str(name),
        duration=total,
        textures=("vfx/boss_aura.png", "vfx/boss_dissolve.png"),
        emitters=({"duration": total, "burst": 96, "rate": 36.0, "size": [24.0, 96.0], "hdr_intensity": 4.5, "soft_depth": True, "soft_depth_fade_range": aura_radius * 0.45, "curl_strength": 42.0, "curl_freq": 0.55, "ground_bounce": True, "bounce_restitution": 0.35, "texture": "vfx/boss_aura.png", "dissolve_texture": "vfx/boss_dissolve.png", "dissolve_edge_width": 0.2, "dissolve_edge_glow": 4.5},),
        rings=({"duration": total, "inner_radius": [aura_radius * 0.55, aura_radius * 0.8], "outer_radius": [aura_radius * 0.7, aura_radius], "segments": 64, "hdr_intensity": 4.5, "dissolve_texture": "vfx/boss_dissolve.png", "dissolve_edge_width": 0.18, "dissolve_edge_glow": 4.5},),
        lights=({"name": "boss_aura_core", "radius": aura_radius, "intensity": 4.5, "color": "#B48CFFFF"},),
        meta={"vfx_version": VFX_V2_VERSION, "template": "boss_aura"},
    )
    doc["vfx_version"] = VFX_V2_VERSION
    return _sanitize_vfx_v2_doc(doc)


def build_frost_nova_template(
    name: str = "frost_nova_v2",
    *,
    duration: float = 2.4,
    radius: float = 180.0,
) -> Dict[str, Any]:
    """Build a frost nova preset using the v0.6.0 dissolve and ground response."""
    total = _clamp_number(duration, 0.001, 1_000_000.0, 2.4)
    nova_radius = _clamp_number(radius, 0.0, 1_000_000.0, 180.0)
    doc = _recipe(
        str(name),
        duration=total,
        textures=("vfx/frost_nova.png", "vfx/frost_dissolve.png"),
        emitters=({"duration": total * 0.8, "burst": 72, "rate": 18.0, "speed": [28.0, 120.0], "size": [10.0, 44.0], "hdr_intensity": 4.5, "soft_depth": True, "soft_depth_fade_range": 36.0, "curl_strength": 12.0, "curl_freq": 1.0, "ground_bounce": True, "bounce_restitution": 0.25, "texture": "vfx/frost_nova.png", "dissolve_texture": "vfx/frost_dissolve.png", "dissolve_edge_width": 0.16, "dissolve_edge_glow": 4.5, "dissolve_edge_color": "#BDE9FFFF"},),
        rings=({"duration": total * 0.7, "inner_radius": [0.0, nova_radius * 0.8], "outer_radius": [12.0, nova_radius], "segments": 64, "hdr_intensity": 4.5, "dissolve_texture": "vfx/frost_dissolve.png", "dissolve_edge_width": 0.22, "dissolve_edge_glow": 4.5, "colors": ["#D8F6FFFF", "#4B9DD000"]},),
        meta={"vfx_version": VFX_V2_VERSION, "template": "frost_nova"},
    )
    doc["vfx_version"] = VFX_V2_VERSION
    return _sanitize_vfx_v2_doc(doc)


BUILTIN_ULTIMATE_V2_RECIPES: Dict[str, Callable[[], Dict[str, Any]]] = {
    "sanctuary_nova_v2": _sanctuary_nova_v2,
    "abyss_meteor_storm_v2": _abyss_meteor_storm_v2,
    "celestial_judgment_beam_v2": _celestial_judgment_beam_v2,
    "blood_moon_cleave_v2": _blood_moon_cleave_v2,
    "void_vortex_portal_v2": _void_vortex_portal_v2,
    "phoenix_rebirth_aura_v2": _phoenix_rebirth_aura_v2,
}


def write_builtin_ultimate_assets(out_dir: Union[str, Path]) -> List[Path]:
    """Write all six built-in recipes and return their paths in recipe order."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for name, recipe in BUILTIN_ULTIMATE_V2_RECIPES.items():
        doc = recipe()
        result = validate_mmrfx_v2_doc(doc)
        if not result.ok or result.warnings:
            details = result.errors + result.warnings
            raise ValueError(f"built-in recipe {name} is invalid: {'; '.join(details)}")
        path = root / f"{name}.mmrfx"
        path.write_bytes(serialize_mmrfx_v2(doc))
        paths.append(path)
    return paths


__all__ = [
    "MMRFX_MAX_LAYERS",
    "MMRFX_MESH_SHAPES",
    "normalize",
    "export_runtime_mmrfx_v3",
    "MMRFX_SCHEMA_VERSION",
    "MMRFX_MAX_ASSET_BYTES",
    "VFX_V2_VERSION",
    "VFX_V2_HDR_MAX",
    "MMRFX_MAX_PARTICLES",
    "MMRFX_MAX_VRAM_BYTES",
    "MMRFX_PARTICLE_MEMORY_BYTES",
    "ValidationResult",
    "EmitterTrack",
    "MMRFXTimeline",
    "MMRFXComposer",
    "MMRFXComposerModel",
    "evaluate_timeline",
    "inspect_mmrfx_safety",
    "safety_check_mmrfx_v2",
    "preflight_mmrfx_v2",
    "repair_mmrfx_safety",
    "repair_mmrfx_v2",
    "export_mmrfx_v2",
    "export_x64_vfx_event_json",
    "build_mmrfx_v2_doc",
    "validate_mmrfx_v2_doc",
    "estimate_mmrfx_memory_bytes",
    "serialize_mmrfx_v2",
    "BUILTIN_ULTIMATE_V2_RECIPES",
    "write_builtin_ultimate_assets",
    "build_ultimate_4stage_template",
    "build_boss_aura_template",
    "build_frost_nova_template",
]
