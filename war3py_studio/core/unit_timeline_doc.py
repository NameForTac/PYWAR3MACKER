"""Headless unit timelines. Times are local milliseconds and positions are model-space XYZ."""
from __future__ import annotations

import configparser
import json
import math
import os
import pprint
import re
import tempfile
from copy import deepcopy
from pathlib import Path

from .render_scene_doc import UNIT_SHADER_FX_MODES

UNIT_TIMELINE_SCHEMA_VERSION = 1
TIMELINE_TRACKS = ("damage", "spawn_attach", "launch_detach", "slash_window", "vfx_event", "impact_feel")
QUICK_SOCKETS = ("Weapon Right", "Weapon Left", "Hand Right", "Hand Left", "Overhead", "Chest", "Origin")
_CATEGORIES = ("player", "enemy", "boss")


def _preset(kind, name, **changes):
    card = dict(id=kind, kind=kind, name=name, enabled=True, trigger="on_hit", damage_ratio=1.,
                search_radius=360., max_bounces=0, per_hop_decay=.2, decay_curve="mul",
                min_ratio=.1, custom_ratios=[], missile_speed=1200., arc_height=80.,
                cone_angle_deg=60., split_count=1, allow_repeat_bounce=False,
                exclude_prev_target=True, damage_basis="base", max_depth=1,
                affect_buildings=False, trigger_reflect=False, cast_vfx="", proj_vfx="",
                hit_vfx="", decal_vfx="", proj_scale=1., hit_scale=1., hit_duration=.6,
                yaw_offset_deg=0.)
    card.update(changes)
    return card


ATTACK_MODE_PRESETS = {m["kind"]: m for m in (
    _preset("cleave", "近战顺劈", cone_angle_deg=120., damage_ratio=.7, arc_height=0.),
    _preset("fireball_splash", "火球溅射", trigger="on_cast", search_radius=220., arc_height=145.),
    _preset("cone_spray", "锥形喷射", trigger="on_cast", search_radius=600., arc_height=0.),
    _preset("chain_bounce", "雷电弹射", max_bounces=4, missile_speed=1800.),
    _preset("pierce_arrow", "穿云箭", trigger="on_launch", missile_speed=2200., arc_height=12.),
    _preset("split_volley", "分裂齐射", trigger="on_launch", split_count=5, damage_ratio=.55),
    _preset("instant_chain", "瞬发连锁", trigger="on_cast", max_bounces=5, arc_height=0.),
    _preset("fission_shrapnel", "裂变弹片", split_count=8, cone_angle_deg=360., damage_ratio=.35),
)}
_MARKER = dict(id="", sequence="Attack 1", track="damage", time_ms=0., duration_ms=0., norm_p=0.,
               socket_name="Origin", vfx_path="", scale=1., offset_xyz=[0., 0., 0.],
               hitstop_ms=0., shake_amp=0., unit_pbr_fx="none", note="")
_RANGES = dict(damage_ratio=(0, 5), search_radius=(0, 2400), max_bounces=(0, 16),
               per_hop_decay=(0, 1), min_ratio=(0, 1), missile_speed=(100, 6000),
               arc_height=(0, 800), cone_angle_deg=(10, 360), split_count=(1, 12),
               max_depth=(0, 4), proj_scale=(.1, 5), hit_scale=(.1, 5), hit_duration=(0, 10),
               yaw_offset_deg=(-180, 180), time_ms=(0, 3.4e38), duration_ms=(0, 3.4e38),
               norm_p=(0, 1), hitstop_ms=(0, 200), shake_amp=(0, 2))
_ENUMS = dict(track=TIMELINE_TRACKS, unit_pbr_fx=UNIT_SHADER_FX_MODES,
              trigger=("on_cast", "on_hit", "on_launch"), decay_curve=("mul", "linear", "custom"),
              damage_basis=("base", "final"), category=_CATEGORIES)


def _finite(value, default, low=-3.4e38, high=3.4e38):
    try:
        number = float(value) if not isinstance(value, bool) else default
    except (ValueError, TypeError, OverflowError):
        return default
    return max(low, min(high, number)) if math.isfinite(number) else default


def _category(code):
    return "boss" if str(code).strip().lower().startswith("b") else "player"


def _number(v, lo=-3.4e38, hi=3.4e38):
    return type(v) in (int, float) and lo <= v <= hi


def _invalid(key, value, default):
    if isinstance(default, bool):
        return type(value) is not bool
    if isinstance(default, str):
        if not isinstance(value, str) or "\0" in value:
            return True
        if key in ("id", "unit_code", "sequence") and not value.strip():
            return True
        if key.endswith("_vfx") or key == "vfx_path":
            return bool(value) and not value.lower().endswith((".mmrfx", ".mdx"))
        return key in _ENUMS and value not in _ENUMS[key]
    if key == "offset_xyz":
        return not isinstance(value, list) or len(value) != 3 or not all(_number(n) for n in value)
    if key == "custom_ratios":
        return not isinstance(value, list) or not all(_number(n, 0, 5) for n in value)
    if type(default) is int and type(value) is not int:
        return True
    if key == "scale":
        return not _number(value) or value <= 0
    return not _number(value, *_RANGES.get(key, (-3.4e38, 3.4e38)))


def _lua(value, level=0):
    if isinstance(value, (dict, list)):
        items = (value.items() if isinstance(value, dict) else enumerate(value, 1))
        rows = ["  " * (level + 1) + "[" + _lua(k) + "] = " + _lua(v, level + 1) + ","
                for k, v in items]
        return "{\n" + "\n".join(rows) + "\n" + "  " * level + "}" if rows else "{}"
    if value is None:
        return "nil"
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return '"' + re.sub(r"[\x00-\x1f]", lambda m: "\\%03d" % ord(m[0]), escaped) + '"'
    return json.dumps(value, allow_nan=False)


class UnitTimelineDocument:
    """Edit by stable row ID. CRUD returns detached rows, and reordering uses a zero-based index."""

    def __init__(self, data):
        self.data = deepcopy(data)
        self.file_path = None
        self._undo, self._redo = [], []

    @classmethod
    def new_for_unit(cls, unit_code, name="", category=None, model_path="", scale=1.0):
        return cls(dict(schema_version=UNIT_TIMELINE_SCHEMA_VERSION, unit_code=unit_code,
                        name=name, category=category or _category(unit_code), model_path=model_path, scale=scale,
                        markers=[], attack_modes=[]))

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("Expected a timeline object")
        doc = cls.new_for_unit(data.get("unit_code", ""))
        doc.data.update(deepcopy(data))
        doc.data["scale"] = _finite(doc.data.get("scale"), 1., .000001)
        for group in ("markers", "attack_modes"):
            rows = doc.data[group]
            if not isinstance(rows, list):
                if rows is None:
                    doc.data[group] = []
                continue
            used = {r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)}
            for i, row in enumerate(rows):
                if isinstance(row, dict):
                    base = _MARKER if group == "markers" else ATTACK_MODE_PRESETS.get(str(row.get("kind")), {})
                    supplied_id = row.get("id")
                    row = rows[i] = {**deepcopy(base), **row}
                    if not isinstance(supplied_id, str) or not supplied_id.strip():
                        ident = f"{group}_{i+1}"
                        while ident in used:
                            ident += "_"
                        row["id"] = ident
                        used.add(ident)
                    numeric = base or next(iter(ATTACK_MODE_PRESETS.values()))
                    for key, default in numeric.items():
                        if key in row and type(default) in (int, float):
                            bounds = _RANGES.get(key, (.000001, 3.4e38) if key == "scale" else (-3.4e38, 3.4e38))
                            row[key] = type(default)(_finite(row[key], default, *bounds))
                    if group == "markers":
                        xyz = row["offset_xyz"]
                        row["offset_xyz"] = [_finite(v, 0.) for v in xyz] if isinstance(xyz, list) and len(xyz) == 3 else [0.] * 3
                    elif "custom_ratios" in row:
                        ratios = row["custom_ratios"]
                        row["custom_ratios"] = [_finite(v, 0., 0., 5.) for v in ratios] if isinstance(ratios, list) else []
        return doc

    @classmethod
    def from_file(cls, path):
        doc = cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8-sig")))
        doc.file_path = Path(path)
        return doc

    @property
    def markers(self):
        return self.data["markers"]

    @property
    def attack_modes(self):
        return self.data["attack_modes"]

    def to_dict(self):
        return deepcopy(self.data)

    def validate(self) -> list[str]:
        errors = []
        try:
            json.dumps(self.data, allow_nan=False, ensure_ascii=False).encode("utf-8")
        except (TypeError, ValueError, RecursionError, OverflowError) as exc:
            errors.append(str(exc))
        if type(self.data.get("schema_version")) is not int or self.data["schema_version"] != UNIT_TIMELINE_SCHEMA_VERSION:
            errors.append("Unsupported schema_version")
        for key, default in dict(unit_code="", name="", category="", model_path="", scale=1.).items():
            if _invalid(key, self.data.get(key), default):
                errors.append(key)
        for group in ("markers", "attack_modes"):
            rows = self.data.get(group)
            if not isinstance(rows, list):
                errors.append(group)
                continue
            seen = set()
            for i, row in enumerate(rows):
                prefix = f"{group}[{i}]"
                if not isinstance(row, dict):
                    errors.append(prefix)
                    continue
                base = _MARKER if group == "markers" else ATTACK_MODE_PRESETS.get(str(row.get("kind")))
                if base is None:
                    errors.append(prefix + ".kind")
                    continue
                for key, default in base.items():
                    if _invalid(key, row.get(key), default):
                        errors.append(prefix + "." + key)
                if isinstance(row.get("id"), str):
                    if row["id"] in seen:
                        errors.append(prefix + ".id duplicate")
                    seen.add(row["id"])
        return errors

    def _check(self):
        errors = self.validate()
        if errors:
            raise ValueError(", ".join(errors))

    def push_undo(self, label=""):
        self._undo.append(self.to_dict())
        del self._undo[:-100]
        self._redo.clear()

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def _restore(self, source, destination):
        if not source:
            return False
        destination.append(self.to_dict())
        self.data = source.pop()
        return True

    def undo(self):
        return self._restore(self._undo, self._redo)

    def redo(self):
        return self._restore(self._redo, self._undo)

    @staticmethod
    def _index(rows, key):
        for i, row in enumerate(rows):
            if row["id"] == key:
                return i
        raise KeyError(key)

    def _add(self, rows, row, prefix):
        used = {r["id"] for r in rows}
        if not row.get("id"):
            row["id"] = next(f"{prefix}_{n}" for n in range(1, len(rows)+2) if f"{prefix}_{n}" not in used)
        if row["id"] in used:
            raise ValueError("Duplicate ID")
        self.push_undo()
        rows.append(deepcopy(row))
        return deepcopy(row)

    def _change(self, rows, key, patch):
        i = self._index(rows, key)
        if patch is not None and "id" in patch and patch["id"] != key:
            raise ValueError("IDs are immutable")
        changes = deepcopy(patch)
        self.push_undo()
        if changes is None:
            return rows.pop(i)
        rows[i].update(changes)
        return deepcopy(rows[i])

    def add_marker(self, sequence="Attack 1", track="damage", time_ms=0., **fields):
        return self._add(self.markers, dict(_MARKER, sequence=sequence, track=track,
                                            time_ms=time_ms, **fields), "marker")

    def update_marker(self, marker_id, patch=None, **fields):
        return self._change(self.markers, marker_id, {**(patch or {}), **fields})

    def delete_marker(self, marker_id):
        return self._change(self.markers, marker_id, None)

    def add_attack_mode(self, preset_kind):
        if preset_kind not in ATTACK_MODE_PRESETS:
            raise ValueError("Unknown attack preset")
        return self._add(self.attack_modes, dict(ATTACK_MODE_PRESETS[preset_kind], id=""), preset_kind)

    def update_attack_mode(self, mode_id, patch=None, **fields):
        return self._change(self.attack_modes, mode_id, {**(patch or {}), **fields})

    def delete_attack_mode(self, mode_id):
        return self._change(self.attack_modes, mode_id, None)

    def reorder_attack_mode(self, mode_id, new_index):
        rows = self.attack_modes
        old = self._index(rows, mode_id)
        if type(new_index) is not int or not 0 <= new_index < len(rows):
            raise IndexError(new_index)
        if old != new_index:
            self.push_undo()
            rows.insert(new_index, rows.pop(old))
        return deepcopy(rows[new_index])

    def save(self, path) -> Path:
        self._check()
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as out:
                temp = Path(out.name)
                json.dump(self.data, out, ensure_ascii=False, allow_nan=False, indent=2)
                out.write("\n")
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        self.file_path = path
        return path

    def export_python_snippet(self) -> str:
        self._check()
        return "UNIT_TIMELINE = " + pprint.pformat(self.data, sort_dicts=False, width=100) + "\n"

    def export_lua_config(self) -> str:
        self._check()
        return "return " + _lua(self.data) + "\n"

    def simulate_attack_preview(self, target_dist: float = 460.0) -> dict:
        """Return XYZ polylines and sectors in unit-local space. +X points toward the target."""
        self._check()
        if not _number(target_dist, 0, 3.4e38):
            raise ValueError("Invalid target distance")
        origin, target = (0., 0., 0.), (float(target_dist), 0., 0.)
        arcs, nodes, sectors = [], [], []
        result = dict(origin=origin, main_target=target, arcs=arcs, bounce_nodes=nodes, sectors=sectors)

        def point(start, radius, angle):
            a = math.radians(angle)
            return (start[0] + radius * math.cos(a), start[1] + radius * math.sin(a), 0.)

        def arc(mode, start, end, ratio):
            height = mode["arc_height"]
            points = []
            for i in range(25):
                t = i / 24
                points.append((start[0]*(1-t) + end[0]*t, start[1]*(1-t) + end[1]*t, 4*height*t*(1-t)))
            travel = 0. if mode["kind"] == "instant_chain" else math.dist(start, end) / mode["missile_speed"]
            arcs.append(dict(mode_id=mode["id"], kind=mode["kind"], points=points,
                             duration_ms=travel*1000, damage_pct=ratio*100))

        for mode in self.attack_modes:
            if not mode["enabled"]:
                continue
            kind, yaw, angle = mode["kind"], mode["yaw_offset_deg"], mode["cone_angle_deg"]
            radius, ratio = mode["search_radius"], mode["damage_ratio"]
            end = point(origin, target_dist, yaw)
            if kind in ("cleave", "cone_spray", "fireball_splash"):
                center = end if kind == "fireball_splash" else origin
                span = 360. if kind == "fireball_splash" else angle
                rim = [point(center, radius, yaw + span*(i/48 - .5)) for i in range(49)]
                sectors.append(dict(mode_id=mode["id"], kind=kind, center=center, radius=radius,
                                    angle_deg=span, dir_deg=yaw, points=[center, *rim, center],
                                    damage_pct=ratio*100))
                if kind == "cleave" or (kind == "cone_spray" and mode["split_count"] == 1):
                    continue
            if kind not in ("split_volley", "cone_spray"):
                arc(mode, origin, end, ratio)
            if kind in ("split_volley", "fission_shrapnel", "cone_spray"):
                count = mode["split_count"]
                start = end if kind == "fission_shrapnel" else origin
                distance = target_dist if kind == "split_volley" else radius
                for i in range(count):
                    delta = 0 if count == 1 else angle*(i/(count if angle == 360 else count-1) - .5)
                    arc(mode, start, point(start, distance, yaw + delta), ratio)
            if kind in ("chain_bounce", "instant_chain"):
                previous = end
                custom = mode["custom_ratios"]
                for hop in range(1, mode["max_bounces"] + 1):
                    if mode["decay_curve"] == "custom" and custom:
                        damage = custom[min(hop, len(custom))-1]
                    elif mode["decay_curve"] == "linear":
                        damage = ratio - mode["per_hop_decay"]*hop
                    else:
                        damage = ratio*(1-mode["per_hop_decay"])**hop
                    damage = max(mode["min_ratio"], damage)
                    pos = point(previous, radius*.7, yaw + (55 if hop % 2 else -55))
                    nodes.append(dict(mode_id=mode["id"], label=f"#{hop+1}", pos=pos,
                                      damage_pct=damage*100))
                    arc(mode, previous, pos, damage)
                    previous = pos
        return result


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return None


def _installed_war3_dir():
    if os.environ.get("WAR3_DIR"):
        return os.environ["WAR3_DIR"]
    if os.name == "nt":
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r"Software\Blizzard Entertainment\Warcraft III",
                                    0, winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as key:
                    path, _ = winreg.QueryValueEx(key, "InstallPath")
                    if isinstance(path, str) and path:
                        return path
            except OSError:
                continue
    return None


def _native_models(root, map_dir, war3_dir):
    """Read only the unit UI table when the LNI inherits native models."""
    try:
        from ..terrain_editor.mdx_renderer import War3AssetLoader
        loader = War3AssetLoader()
        loader.configure(war3_dir or _installed_war3_dir(), map_dir, root)
        return loader.unit_model_paths()
    except (ImportError, OSError, ValueError):
        return {}


def scan_map_units_catalog(project_dir, map_lni_dir=None, timelines_dir=None, *, war3_dir=None) -> list[dict]:
    """Merge by rawcode, giving timeline metadata precedence over table and placement data."""
    root = Path(project_dir or ".")
    folder = Path(timelines_dir) if timelines_dir else root / "assets" / "timelines"
    records = {}
    explicit_categories = set()
    hostile_codes = set()
    parents = {}

    def merge(code, data, path=None):
        if not isinstance(code, str) or not code.strip() or not isinstance(data, dict):
            return
        code = code.strip()
        row = records.setdefault(code, dict(unit_code=code, name=code, category="player",
                                           model_path="", scale=1., timeline_path="", marker_count=0,
                                           attack_mode_count=0, has_timeline=False))
        fields = {str(k).lower(): v for k, v in data.items()}
        for key, aliases in (("name", ("name", "unit_name")),
                             ("model_path", ("model_path", "file", "model"))):
            for alias in aliases:
                value = fields.get(alias)
                if isinstance(value, str) and value.strip():
                    row[key] = value.strip()
                    break
        if fields.get("category") in _CATEGORIES:
            row["category"] = fields["category"]
            explicit_categories.add(code)
        if fields.get("hostile") in (1, "1", True, "true") or fields.get("race") == "creeps":
            hostile_codes.add(code)
        try:
            scale = float(fields.get("modelscale", fields.get("scale", row["scale"])))
            if _number(scale) and scale > 0:
                row["scale"] = scale
        except (ValueError, TypeError, OverflowError):
            pass
        if path:
            row.update(timeline_path=str(path), has_timeline=True)
            for key in ("marker", "attack_mode"):
                items = data.get(key + "s")
                row[key + "_count"] = len(items) if isinstance(items, list) else 0

    placed = _read_json(root / "src" / "data" / "placed_units.json")
    if isinstance(placed, dict):
        placed = placed.get("units", placed.get("placed_units", placed))
    if isinstance(placed, (dict, list)):
        for key, unit in (placed.items() if isinstance(placed, dict) else enumerate(placed)):
            if isinstance(unit, dict):
                code = next((unit[k] for k in ("unit_code", "rawcode", "type_id", "unit_id", "id", "code")
                             if isinstance(unit.get(k), str)), key)
                merge(code, unit)
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",),
                                       comment_prefixes=(";", "#", "//"), allow_no_value=True)
    try:
        table = Path(map_lni_dir or root) / "table" / "unit.ini"
        if not map_lni_dir or not table.is_file():
            candidates = (p for p in (root / "dist" / "maps").glob("*/table/unit.ini") if p.is_file())
            table = max(candidates, key=lambda p: (p.stat().st_mtime_ns, str(p)), default=table)
        parser.read(table, encoding="utf-8-sig")
        for section in parser.sections():
            fields = {}
            for key, value in parser.items(section):
                if value:
                    try:
                        fields[key] = json.loads(value)
                    except (ValueError, RecursionError):
                        fields[key] = value.strip('"')
            code = section.strip('"').strip()
            if isinstance(fields.get("_parent"), str):
                parents[code] = fields["_parent"].strip()
            merge(code, fields)
    except (configparser.Error, OSError, ValueError):
        pass
    try:
        for path in sorted(folder.glob("*.unit_timeline.json")):
            data = _read_json(path)
            if isinstance(data, dict):
                merge(data.get("unit_code", path.name.removesuffix(".unit_timeline.json")), data, path)
    except OSError:
        pass
    native = None
    for code, row in records.items():
        if code not in explicit_categories and not code.startswith("H"):
            name = row["name"].casefold()
            if code[0] in "Bb" or any(word in name for word in ("boss", "首领", "魔王", "领主", "泰坦")):
                row["category"] = "boss"
            elif (code in hostile_codes or code[0] in "cCrReEmM"
                  or any(word in name for word in ("怪", "守卫", "巨像", "镜像", "卫队"))):
                row["category"] = "enemy"
        visited = set()
        while not row["model_path"] and code in parents and code not in visited:
            visited.add(code)
            code = parents[code]
            row["model_path"] = records.get(code, {}).get("model_path", "")
        if visited and not row["model_path"]:
            if native is None:
                native = _native_models(root, table.parent.parent, war3_dir)
            row["model_path"] = native.get(code, "")
    return sorted(records.values(), key=lambda row: row["unit_code"])
