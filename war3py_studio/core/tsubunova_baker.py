"""Offline TsubuNova catalog, MMRFX and static mesh conversion. Never execute shaders."""
from __future__ import annotations

import json
import math
import re
import shutil
import struct
import tempfile
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import mmrfx_composer as fx

def _default_tsubunova_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        for cand in (parent / "tsubunova", parent / "tools" / "tsubunova"):
            if cand.is_dir():
                return cand
    return Path(r"D:\魔兽内置\tsubunova")


DEFAULT_TSUBUNOVA_ROOT = _default_tsubunova_root()
_GROUPS = ("projects", "skills", "impacts", "flipbooks")


def _num(value, default=0., low=0., high=100000.):
    try:
        n = float(value)
    except (ValueError, TypeError, OverflowError):
        n = default
    return min(high, max(low, n if math.isfinite(n) else default))


def _pair(value, default):
    if isinstance(value, (list, tuple)) and value:
        return sorted((_num(value[0], default), _num(value[-1], default)))
    return [_num(value, default)] * 2


def _json(path):
    if path.resolve().suffix.lower() != ".json":
        raise ValueError("Expected JSON file")
    with path.open(encoding="utf-8-sig") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    return data


def _relative(value):
    parts = str(value).replace("\\", "/").split("/")
    for part in parts:
        if (not part or part.endswith((" ", ".")) or re.search(r'[<>:"|?*\x00-\x1f]', part)
                or re.match(r"(?i)^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]) *(?:\.|$)", part)):
            raise ValueError("Unsafe relative asset path")
    return Path(*parts)


def _catalog_dir(root, label):
    base = root / label.lower()
    preferred = base / f"TsubuNova-5.1.0-{label}"
    try:
        for folder in (preferred, base, root, *sorted(base.glob(f"TsubuNova-*-{label}"), reverse=True)):
            manifest = folder / "manifest.json"
            if manifest.is_file() and manifest.resolve().is_relative_to(root):
                data = _json(manifest)
                if ("sheets" in data) == (label == "Flipbooks"):
                    return folder, data
    except (OSError, ValueError, RuntimeError):
        pass
    return base, {}


def discover_tsubunova_catalog(tsubunova_root: Path | str | None = None) -> dict[str, Any]:
    root = Path(tsubunova_root or DEFAULT_TSUBUNOVA_ROOT).resolve()
    parts, projects = _catalog_dir(root, "Parts")
    sheets, atlas = _catalog_dir(root, "Flipbooks")
    result = dict(root=str(root), parts_dir=str(parts), flipbooks_dir=str(sheets))
    for key in _GROUPS:
        book = key == "flipbooks"
        rows = atlas.get("sheets") if book else projects.get(key)
        entries = []
        for row in rows if isinstance(rows, list) else ():
            if not isinstance(row, dict) or not row.get("id"):
                continue
            try:
                file = _relative(row.get("file", ""))
            except ValueError:
                continue
            group = row.get("group") or key
            kind = key[:-1]
            if key == "projects":
                kind = "recipe" if group == "recipes" else "part"
            names = row.get("names") or {}
            name = row.get("name") or names.get("en") or row["id"]
            entry = dict(row, name=name, names=names, group=group, kind=kind,
                         file=file.as_posix(), abs_path=str((sheets if book else parts) / file))
            if not book:
                entry.setdefault("motions", [])
            entries.append(entry)
        result[key] = entries
    result["parts_count"] = sum(len(result[k]) for k in _GROUPS[:3])
    for k in _GROUPS[1:]:
        result[k + "_count"] = len(result[k])
    return result


def search_tsubunova_catalog(query: str = "", kind: str = "all", group: str = "", limit: int = 30,
                             tsubunova_root: Path | str | None = None) -> list[dict[str, Any]]:
    catalog = discover_tsubunova_catalog(tsubunova_root)
    words = query.casefold().split()
    matches = []
    for key in _GROUPS:
        for row in catalog[key]:
            if kind.casefold() not in ("all", row["kind"]):
                continue
            if group and group.casefold() != row["group"].casefold():
                continue
            fields = [row["id"], row["name"], row["group"], *row["names"].values(), *row.get("motions", [])]
            haystack = " ".join(map(str, fields)).casefold()
            if all(w in haystack for w in words):
                matches.append(row)
    return matches[:max(0, int(limit))]


def _lookup(identifier, root, book=False):
    catalog = discover_tsubunova_catalog(root)
    for key in (("flipbooks",) if book else _GROUPS[:3]):
        for row in catalog[key]:
            if str(identifier).casefold() == row["id"].casefold():
                path = Path(row["abs_path"]).resolve()
                base = Path(catalog["flipbooks_dir" if book else "parts_dir"]).resolve()
                if not path.is_relative_to(base) or path.suffix.lower() != (".png" if book else ".json"):
                    raise ValueError("Invalid catalog asset path")
                return path, row
    raise ValueError(f"Unknown TsubuNova ID {identifier!r}")


def _finish(doc):
    tracks = []
    for i, layer in enumerate(doc["layers"]):
        start = layer["delay"]
        end = min(doc["duration"], start + layer["duration"])
        tracks.append(dict(track_id=f"layer_{i}", layer_index=i, name=layer["name"],
                           start_time=start, end_time=end, hdr_intensity=layer["hdr_intensity"],
                           burst=layer.get("burst", 0), particle_rate=layer.get("rate", 0),
                           size_curve=layer.pop("size_curve", []),
                           color_curve=[dict(time=start, value=layer["color_start"]),
                                        dict(time=end, value=layer["color_end"])]))
    doc.update(version=2, schema_version=2, timeline=dict(duration=doc["duration"], tracks=tracks))
    doc = fx.normalize(doc)
    validation = fx.validate_mmrfx_v2_doc(doc)
    if not validation.ok or validation.errors:
        raise ValueError(validation.errors)
    if len(json.dumps(doc, indent=2, allow_nan=False).encode()) >= fx.MMRFX_MAX_ASSET_BYTES:
        raise ValueError("MMRFX asset too large")
    return dict(ok=True, doc=doc, validation=asdict(validation))


def _sheet(source, output, directory, root, hdr, scale=1., blend="additive", name=None):
    folder = _relative(directory)
    path = Path(source)
    if path.suffix.lower() == ".png":
        sidecar = path.with_suffix(".json")
        meta = _json(sidecar) if sidecar.is_file() else {}
        identifier = path.stem
    else:
        path, meta = _lookup(source, root, True)
        identifier = meta["id"]
    if not path.is_file() or path.resolve().suffix.lower() != ".png":
        raise ValueError("Expected a local PNG")
    with path.open("rb") as f:
        header = f.read(24)
    if len(header) != 24 or header[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR":
        raise ValueError("Invalid PNG header")
    width, height = struct.unpack(">II", header[16:])
    if not width or not height or width * height * 4 > 240 * 1024**2:
        raise ValueError("Invalid or oversized PNG")
    tile = int(_num(meta.get("tile"), max(1, min(width, height) // 8), 1))
    cols = int(_num(meta.get("columns", meta.get("cols")), width // tile, 1, min(width, 1024)))
    rows = int(_num(meta.get("rows"), height // tile, 1, min(height, 1024)))
    frames = int(_num(meta.get("frames"), cols * rows, 1, cols * rows))
    seconds = _num(meta.get("secondsPerFrame"), 1 / _num(meta.get("fps"), 30, .01, 1000), .001, 100)
    duration = frames * seconds
    slug = re.sub(r"[^\w]+", "_", str(name or identifier).lower()).strip("_")[:96] or "sheet"
    rel = folder / _relative(slug + ".png")
    base = Path(output).resolve()
    target = base / rel
    if target.resolve() != target or target.is_symlink():
        raise ValueError("Texture escapes asset directory")
    size = tile * _num(scale, 1., .001, 100)
    layer = dict(type="emitter", name=str(name or identifier), texture=rel.as_posix(),
                 flipbook=dict(rows=rows, cols=cols, frames=frames, fps=1 / seconds),
                 soft_depth=True, hdr_intensity=hdr, blend=blend, delay=0., duration=duration,
                 burst=1, rate=0., size=[size, size], life=[duration, duration],
                 color_start="#FFFFFFFF", color_end="#FFFFFFFF")
    return layer, path, target, dict(meta, columns=cols, rows=rows, frames=frames,
                                     secondsPerFrame=seconds, tile=tile, width=width, height=height)


def _copy(source, target, max_dim: int = 1024):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=target.suffix or ".png") as tmp:
        temp = Path(tmp.name)
    try:
        resized = False
        if max_dim > 0 and Path(source).suffix.lower() == ".png":
            try:
                from PIL import Image

                with Image.open(source) as im:
                    w, h = im.size
                    if w > max_dim or h > max_dim:
                        scale = min(max_dim / float(w), max_dim / float(h))
                        nw = max(1, int(round(w * scale)))
                        nh = max(1, int(round(h * scale)))
                        im.convert("RGBA").resize((nw, nh), Image.Resampling.LANCZOS).save(
                            temp, format="PNG", optimize=True
                        )
                        resized = True
            except Exception:
                resized = False
        if not resized:
            shutil.copyfile(source, temp)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def bake_tsubunova_flipbook_to_mmrfx(sheet_id_or_png: str | Path, out_asset_dir: str | Path, *,
        name: str | None = None, texture_rel_dir: str = "vfx/tsubunova", hdr_intensity: float = 2.0,
        scale: float = 1.0, blend: str = "additive", loop: bool = False,
        tsubunova_root: Path | str | None = None) -> dict[str, Any]:
    main, source, target, meta = _sheet(sheet_id_or_png, out_asset_dir, texture_rel_dir, tsubunova_root,
                                        _num(hdr_intensity, 2., 1.2, 2.6), scale, blend, name)
    duration = main["duration"]
    size = main["size"][0]
    glow = dict(type="emitter", name="Glow", burst=1, rate=0., delay=0., duration=duration,
                life=[duration, duration], size=[size * .08, size * .2], blend="additive",
                color_start="#FFFFFF60", color_end="#FFFFFF00", soft_depth=True, hdr_intensity=1.2)
    result = _finish(dict(name=main["name"], duration=duration, loop=bool(loop),
                          textures=[dict(path=main["texture"])], layers=[main, glow]))
    _copy(source, target)
    return dict(result, texture_rel_path=main["texture"], texture_abs_path=str(target), meta=meta)


def _color(value, fallback):
    raw = str(value).strip().lstrip("#").upper()
    if re.fullmatch("[0-9A-F]{3,4}", raw):
        raw = "".join(x * 2 for x in raw)
    if len(raw) == 6:
        raw += "FF"
    return "#" + raw if re.fullmatch("[0-9A-F]{8}", raw) else fallback


def _stages(project, duration):
    times = {}
    for marker in project.get("markers") or []:
        if isinstance(marker, Mapping):
            cue = marker.get("cue") or {}
            key = str(cue.get("id") or marker.get("name")).lower()
            times[key] = _num(marker.get("time"), 0, 0, duration)
            if key == "hit" and "end" in cue:
                times["afterglow"] = _num(cue["end"], duration, 0, duration)
    skill = project.get("skill")
    seconds = skill.get("seconds") if isinstance(skill, Mapping) else None
    cast = times.get("cast", times.get("release", _num(seconds, duration*.25, 0, duration)))
    impact = max(cast, times.get("impact", times.get("hit", duration*.45)))
    fade = max(impact, times.get("afterglow", duration*.7))
    bounds = [0., cast, impact, fade, duration]
    return [dict(name=n, start=bounds[i], duration=bounds[i+1]-bounds[i])
            for i, n in enumerate(("charge", "cast", "impact", "afterglow"))]


def _shape(surface, radius, height):
    if surface in fx.MMRFX_MESH_SHAPES and surface:
        return surface
    for words, shape in (("shell sphere dome ball", "dome_shock"), ("cone vortex cylinder", "vortex_cone"),
                         ("torus ring band", "torus_ring"), ("plane ground floor disc disk", "plane_decal"),
                         ("blade crescent arc", "crescent_arc")):
        if surface in words.split():
            return shape
    return "vortex_cone" if height > radius else "dome_shock" if height else "plane_decal"


def _layer(src, duration, stages, limits, hints):
    motion = str(src.get("motion", "burst")).lower()
    group = str(src.get("group") or src.get("castRole")).lower()
    base = 0.
    if stages:
        if group in ("release", "cast", "flight", "trail"):
            base = stages[1]["start"]
        elif group in ("hit", "impact", "guard", "ground", "cancel", "afterglow"):
            base = stages[3 if group == "afterglow" else 2]["start"]
    start = min(duration, base + _num(src.get("delay")))
    life = _pair(src.get("life"), duration)
    span = min(duration-start, _num(src.get("duration"), life[1]))
    size = _pair(src.get("size"), 4.)
    radius = _pair(src.get("radius"), 32.)[1]
    height = _num(src.get("height"))
    color = _color(src.get("color"), "#FFFFFFFF")
    end = _color(src.get("endColor"), color[:7]+"00")
    travel = src.get("travel")
    travel = travel if isinstance(travel, Mapping) else {}
    origin = [_num(travel.get(k), 0, -100000) for k in "xyz"]
    layer = dict(name=str(src.get("name") or motion), motion=motion, delay=start, duration=span,
                 life=life, size=size, radius=radius, height=height, offset=origin,
                 color_start=color, color_end=end, colors=[color, end], soft_depth=True,
                 hdr_intensity=_num(src.get("hdr_intensity", src.get("glow")), 2., *limits),
                 blend="additive")
    keys = [dict(time=min(duration, start + span*_num(k.get("at"), 0, 0, 1)),
                 value=size[1]*_num(k.get("value"), 1))
            for k in src.get("keys") or [] if isinstance(k, Mapping) and k.get("channel") == "scale"]
    layer["size_curve"] = sorted(keys, key=lambda k: k["time"])
    if motion in ("beam", "bolt"):
        dest = [_num(travel.get("to"+k), fallback, -100000)
                for k, fallback in zip("XYZ", (origin[0]+radius, origin[1], origin[2]+height))]
        midpoint = [(a+b)/2 for a, b in zip(origin, dest)]
        midpoint[2] += _num(travel.get("lift"), 0, -100000)
        layer.update(type="beam", end_offset=dest, width=size[1],
                     bezier_control_points=[origin, midpoint, dest],
                     jitter=max(1., size[1]) if motion == "bolt" else 0.)
    elif motion == "blade":
        layer.update(type="ribbon", mode="blade_arc", width=size[1])
    elif motion in ("wave", "nova", "ground"):
        layer.update(type="ring", polar_uv=True, inner_radius=[radius*.35, radius*.75],
                     outer_radius=[radius*.8, radius], segments=48)
    elif motion in ("shader", "ice", "rock"):
        surface = str(src.get("surface", "")).lower()
        shape = {"ice": "pillar_beam", "rock": "dome_shock"}.get(motion, _shape(surface, radius, height))
        layer.update(type="mesh", mesh_shape=shape)
        if motion == "shader":
            hints.append(dict(name=layer["name"], surface=surface, color=color, endColor=end,
                              shader=str(src.get("shader", ""))))
    else:
        # Reserve a full equal share for every possible layer, including auxiliaries.
        count = int(_num(src.get("count"), 12, 0, fx.MMRFX_MAX_PARTICLES // fx.MMRFX_MAX_LAYERS))
        continuous = motion in ("orbit", "drift", "vortex", "fountain", "rain", "volume")
        burst = min(1, count) if continuous else count
        speed = math.hypot(radius, height) / max(.01, life[1])
        smoke = motion in ("volume", "drift")
        # Round down so summing floating point rates cannot exceed the hard cap.
        rate = math.floor((count-burst)/max(.01, span)*10000)/10000
        layer.update(type="emitter", burst=burst, rate=rate,
                     gravity=_num(src.get("gravity"), 0, -100000),
                     spread_deg=_num(src.get("spread"), .5, 0, 1)*180,
                     speed=[speed*.5, speed], dir=[0, 0, -1 if motion == "rain" else 1],
                     vortex=_num(src.get("turns"), 1, -100)*math.tau if motion in ("orbit", "vortex", "gather") else 0.,
                     curl_strength=speed*.1 if smoke or motion == "vortex" else 0.,
                     lit_smoke=smoke, blend="alpha" if smoke else "additive")
    return layer


def bake_tsubunova_project_to_mmrfx(project_or_path: Mapping[str, Any] | str | Path, *,
        out_asset_dir: str | Path | None = None, name: str | None = None, hdr_min: float = 1.2,
        hdr_max: float = 2.6, attach_flipbook_id: str | None = None, texture_rel_dir: str = "vfx/tsubunova",
        tsubunova_root: Path | str | None = None) -> dict[str, Any]:
    project = project_or_path
    if not isinstance(project, Mapping):
        path = Path(project)
        if not path.name.lower().endswith(".tsubunova.json"):
            path, _ = _lookup(project, tsubunova_root)
        if path.resolve().suffix.lower() != ".json":
            raise ValueError("Invalid project file")
        project = _json(path)
    duration = _num(project.get("duration"), 1., .01, 3600)
    limits = sorted((_num(hdr_min, 1.2, 0, 4.5), _num(hdr_max, 2.6, 0, 4.5)))
    attach = bool(attach_flipbook_id and out_asset_dir is not None)
    budget = fx.MMRFX_MAX_LAYERS - int(attach)
    sources = []
    for item in project.get("layers") or []:
        if isinstance(item, Mapping) and item.get("enabled") is not False:
            sources.append(item)
            if len(sources) == budget:
                break
    staged = any(k in project for k in ("markers", "skill", "castRole")) or any("castRole" in s for s in sources)
    stages = _stages(project, duration) if staged else []
    hints = []
    layers = [_layer(s, duration, stages, limits, hints) for s in sources or [{}]]
    for s in sources:
        if len(layers) < budget and s.get("motion") in ("rock", "ice"):
            debris = dict(s, name="Fragments", motion="debris", count=12, size=[1, 4])
            layers.append(_layer(debris, duration, stages, limits, hints))
    doc = dict(name=str(name or project.get("name") or project.get("effectId") or "TsubuNova"),
               duration=duration, loop=bool(project.get("loop")), layers=layers, textures=[],
               meta=dict(tsubunova_shader_hints=hints))
    if stages:
        doc.update(stages=stages, choreography=dict(stages=stages))
    copied = []
    if attach:
        main, source, target, _ = _sheet(attach_flipbook_id, out_asset_dir, texture_rel_dir,
                                         tsubunova_root, _num(2., 2., *limits))
        main["duration"] = min(duration, main["duration"])
        layers.append(main)
        doc["textures"].append(dict(path=main["texture"]))
        copied.append(main["texture"])
    result = _finish(doc)
    if attach:
        _copy(source, target)
    return dict(result, shader_hints=hints, textures_copied=copied)


def _unit(vector):
    length = math.hypot(*vector)
    if not length:
        raise ValueError("Degenerate face or normal")
    return tuple(x/length for x in vector)


def _obj_triangles(path, scale):
    arrays = {"v": [], "vt": [], "vn": []}

    def index(token, key):
        i = int(token)
        pool = arrays[key]
        if i == 0 or not -len(pool) <= i <= len(pool):
            raise ValueError(f"Invalid {key} index {i}")
        return pool[i-1 if i > 0 else i]

    def corner(token):
        fields = token.split("/")
        if len(fields) > 3:
            raise ValueError("Invalid OBJ face")
        v, vt, vn = fields + [""] * (3-len(fields))
        return index(v, "v"), index(vt, "vt") if vt else (0., 0.), index(vn, "vn") if vn else None

    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            tokens = line.partition("#")[0].split()
            if not tokens:
                continue
            key, *values = tokens
            if key in arrays:
                n = 2 if key == "vt" else 3
                vec = tuple(float(x)*(scale if key == "v" else 1.) for x in values[:n])
                if len(vec) != n or not all(abs(x) <= 3.4028234e38 for x in vec):
                    raise ValueError("Invalid OBJ coordinate")
                arrays[key].append(_unit(vec) if key == "vn" else vec)
            elif key == "f":
                face = [corner(x) for x in values]
                if len(face) < 3:
                    raise ValueError("Incomplete face")
                for i in range(1, len(face)-1):
                    tri = (face[0], face[i], face[i+1])
                    a, b, c = (v[0] for v in tri)
                    x, y, z = (q-p for p, q in zip(a, b))
                    u, v, w = (q-p for p, q in zip(a, c))
                    normal = _unit((y*w-z*v, z*u-x*w, x*v-y*u))
                    for pos, uv, authored in tri:
                        yield pos + (authored or normal) + uv


def convert_obj_to_glb(obj_path: str | Path, glb_path: str | Path, *, scale: float = 1.0) -> dict[str, Any]:
    """Write non-indexed TRIANGLES with interleaved FLOAT attributes and flat fallback normals."""
    source, dest = Path(obj_path), Path(glb_path)
    if source.suffix.lower() != ".obj" or source.resolve().suffix.lower() != ".obj" or dest.suffix.lower() != ".glb":
        raise ValueError("Expected .obj input and .glb output")
    if not math.isfinite(scale) or scale <= 0 or dest.is_symlink():
        raise ValueError("Invalid scale or destination")
    data = bytearray()
    lower, upper = [math.inf]*3, [-math.inf]*3
    for vertex in _obj_triangles(source, scale):
        data.extend(struct.pack("<8f", *vertex))
        for j, component in enumerate(struct.unpack_from("<3f", data, len(data)-32)):
            lower[j] = min(lower[j], component)
            upper[j] = max(upper[j], component)
    if not data:
        raise ValueError("Empty OBJ mesh")
    count = len(data)//32
    accessors = [dict(bufferView=0, byteOffset=offset, componentType=5126, count=count, type=kind)
                 for offset, kind in ((0, "VEC3"), (12, "VEC3"), (24, "VEC2"))]
    accessors[0].update(min=lower, max=upper)
    primitive = dict(attributes=dict(POSITION=0, NORMAL=1, TEXCOORD_0=2), mode=4)
    gltf = dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)],
                meshes=[dict(primitives=[primitive])], buffers=[dict(byteLength=len(data))],
                bufferViews=[dict(buffer=0, byteLength=len(data), byteStride=32, target=34962)],
                accessors=accessors)
    raw = json.dumps(gltf, allow_nan=False, separators=(",", ":")).encode()
    raw += b" " * (-len(raw) % 4)
    total = 28 + len(raw) + len(data)  # 32-byte stride already aligns BIN.
    header = struct.pack("<4sIII4s", b"glTF", 2, total, len(raw), b"JSON")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(header + raw + struct.pack("<I4s", len(data), b"BIN\0") + data)
    return dict(ok=True, glb_path=str(dest), vertices=count, triangles=count//3, bytes=total)
