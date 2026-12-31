"""Way B terrain data. PNG rows increase with world Y, including on GL upload."""
from __future__ import annotations

import json
import logging
import math
import struct
from dataclasses import dataclass, fields
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from PIL import Image


def decode_dds_rgba(raw_bytes, max_dim=256):
    """Decode the closest stored BC1/BC3 mip without decompressing larger levels."""
    if len(raw_bytes) < 128 or raw_bytes[:4] != b"DDS " or max_dim <= 0:
        raise ValueError("Invalid DDS or target size")
    header, _, h, w, _, _, levels = struct.unpack_from("<7I", raw_bytes, 4)
    codec = raw_bytes[84:88]
    if header != 124 or not w or not h or codec not in (b"DXT1", b"DXT5"):
        raise ValueError("Expected a standard BC1 or BC3 DDS")
    stride = 8 if codec == b"DXT1" else 16
    offset = 128
    for level in range(max(1, levels)):
        nx, ny = (w + 3) // 4, (h + 3) // 4
        end = offset + nx * ny * stride
        if end > len(raw_bytes):
            raise ValueError("Truncated DDS mip")
        size = max(w, h)
        if size == 1 or abs(size - max_dim) <= abs(size // 2 - max_dim) or level + 1 >= levels:
            break
        offset, w, h = end, max(1, w // 2), max(1, h // 2)

    blocks = np.frombuffer(raw_bytes, np.uint8, end - offset, offset).reshape(-1, stride)
    colors = blocks[:, -8:-4].view("<u2")
    rgb = np.stack((colors >> 11, (colors >> 5) & 63, colors & 31), axis=-1)
    rgb = (rgb << [3, 2, 3]) | (rgb >> [2, 4, 2])
    palette = np.full((len(blocks), 4, 4), 255, np.uint8)
    palette[:, :2, :3] = rgb
    a, b = rgb[:, 0], rgb[:, 1]
    palette[:, 2, :3] = (2 * a + b) // 3
    palette[:, 3, :3] = (a + 2 * b) // 3
    if stride == 8:
        transparent = colors[:, 0] <= colors[:, 1]
        palette[transparent, 2, :3] = (a[transparent] + b[transparent]) // 2
        palette[transparent, 3] = 0
    rows = np.arange(len(blocks))[:, None]
    indices = blocks[:, -4:].view("<u4") >> np.arange(0, 32, 2, dtype=np.uint32)
    pixels = palette[rows, indices & 3]
    if stride == 16:
        a, b = blocks[:, :2].astype(np.uint16).T
        alpha = np.empty((len(blocks), 8), np.uint8)
        alpha[:, :2] = blocks[:, :2]
        for i in range(1, 7):
            short = ((5 - i) * a + i * b) // 5 if i < 5 else (0 if i == 5 else 255)
            alpha[:, i + 1] = np.where(a > b, ((7 - i) * a + i * b) // 7, short)
        indices = blocks[:, :8].view("<u8") >> np.arange(16, 64, 3, dtype=np.uint64)
        pixels[:, :, 3] = alpha[rows, indices & 7]
    image = pixels.reshape(ny, nx, 4, 4, 4).transpose(0, 2, 1, 3, 4)
    return w, h, image.reshape(ny * 4, nx * 4, 4)[:h, :w].copy()


@dataclass(frozen=True)
class D4BiomeEntry:
    slice: int
    id: str
    name_zh: str
    albedo_dds: str
    nh_dds: str = ""
    orm_dds: str = ""
    scale: float = 420.0
    pom_depth: float = 0.0
    wetness: float = 1.0
    emissive_mode: int = 0
    tint_rgb: tuple = (1., 1., 1.)
    ridge_contrast: float = 0.
    preview_rgb: tuple = (128, 128, 128)
    organic: bool = False
    cliff_slice: int = -1
    cliff_style: int = 0


def _relative(name):
    path = Path(name.replace("\\", "/"))
    if path.anchor or ".." in path.parts or path.parts[:1] != ("d4_pbr",):
        raise ValueError("Expected a d4_pbr relative path")
    return path


class D4SplatBundle:
    @classmethod
    def discover_and_load(cls, project_dir, map_lni_dir):
        roots = tuple(Path(base) / sub for base, sub in
                      ((project_dir, "assets"), (map_lni_dir, "resource")) if base)
        for root in roots:
            manifest = root / "d4_pbr/d4_biomes.json"
            if manifest.is_file():
                try:
                    return cls(root, roots, json.loads(manifest.read_text(encoding="utf-8-sig")))
                except (ValueError, TypeError, KeyError, OSError, AttributeError, OverflowError):
                    logging.exception("Cannot load D4 terrain from %s", manifest)
        return None

    def __init__(self, root, roots, data):
        self.root = root
        self.map_bounds = tuple(map(float, data["map_bounds"]))
        x, y, right, top = self.map_bounds
        if not all(map(math.isfinite, self.map_bounds)) or right <= x or top <= y:
            raise ValueError("Invalid terrain bounds")
        self.cliff_slices = dict(data.get("cliff_slices", {}))
        keys = {f.name for f in fields(D4BiomeEntry)}
        self.biomes = sorted((D4BiomeEntry(**{k: v for k, v in row.items() if k in keys})
                              for row in data["biomes"]), key=lambda entry: entry.slice)
        self._ids = {e.slice for e in self.biomes}
        if (not self._ids or len(self._ids) != len(self.biomes)
                or not self._ids <= set(range(64))
                or not set(self.cliff_slices.values()) <= self._ids):
            raise ValueError("Invalid biome slices")
        for e in self.biomes:
            _relative(e.albedo_dds)
            if (type(e.slice) is not int or not 0 < e.scale < math.inf
                    or len(e.tint_rgb) != 3 or len(e.preview_rgb) != 3
                    or not all(map(math.isfinite, (*e.tint_rgb, e.wetness, e.emissive_mode)))
                    or not all(0 <= c <= 255 for c in e.preview_rgb)):
                raise ValueError("Invalid biome metadata")
        rel = _relative(data["splatmap"])
        if rel != Path("d4_pbr/d4_world_splat.png"):
            raise ValueError("Unexpected splat target")
        self._targets = [base / rel for base in roots if (base / rel).parent.is_dir()]
        with Image.open(root / rel) as image:
            if image.mode != "RGBA" or image.size != (data["splat_size"],) * 2:
                raise ValueError("Expected RGBA splat matching manifest")
            self.splat = np.array(image, dtype=np.uint8)
        self.dirty = False

    def build_biome_atlas(self, tile_px=256):
        grid = 4 if max(self._ids) < 16 else 8
        atlas = np.zeros((grid * tile_px, grid * tile_px, 4), np.uint8)
        inv_scales = np.ones(64, np.float32)
        tints = np.ones((64, 3), np.float32)
        modes = np.zeros(64, np.float32)
        for e in self.biomes:
            i = e.slice
            inv_scales[i], tints[i], modes[i] = 1 / e.scale, e.tint_rgb, e.emissive_mode
            y, x = divmod(i, grid)
            tile = atlas[y*tile_px:(y+1)*tile_px, x*tile_px:(x+1)*tile_px]
            try:
                w, h, pixels = decode_dds_rgba((self.root / _relative(e.albedo_dds)).read_bytes(), tile_px)
                if (w, h) != (tile_px, tile_px):
                    pixels = Image.fromarray(pixels).resize((tile_px, tile_px), Image.Resampling.BILINEAR)
                tile[:] = pixels
            except (OSError, ValueError):
                tile[:] = (*e.preview_rgb, 255)
        return atlas, (grid, grid), inv_scales, tints, modes

    def build_biome_pom_depths(self) -> np.ndarray:
        depths = np.zeros(64, np.float32)
        for entry in self.biomes:
            try:
                depth = float(entry.pom_depth)
            except (ValueError, TypeError, OverflowError):
                continue
            if math.isfinite(depth) and 0 <= entry.slice < 64:
                depths[entry.slice] = min(0.12, max(0.0, depth))
        return depths

    def build_biome_pbr_atlases(self, tile_px=512):
        alb, grid, scales, tints, modes = self.build_biome_atlas(tile_px)
        nh, orm = np.empty_like(alb), np.empty_like(alb)
        nh[:] = (128, 128, 255, 128)
        orm[:] = (255, 185, 0, 128)
        wetness, ridge = np.ones(64, np.float32), np.zeros(64, np.float32)
        for e in self.biomes:
            wetness[e.slice], ridge[e.slice] = e.wetness, e.ridge_contrast
            y, x = divmod(e.slice, grid[0])
            for atlas, name in ((nh, e.nh_dds), (orm, e.orm_dds)):
                if not name:
                    continue
                try:
                    w, h, data = decode_dds_rgba((self.root / _relative(name)).read_bytes(), tile_px)
                    if (w, h) != (tile_px, tile_px):
                        # Independent data channels, never premultiply by height/wetness.
                        data = np.stack([np.asarray(Image.fromarray(ch).resize(
                            (tile_px, tile_px), Image.Resampling.BILINEAR))
                            for ch in data.transpose(2, 0, 1)], axis=-1)
                    atlas[y*tile_px:(y+1)*tile_px, x*tile_px:(x+1)*tile_px] = data
                except (OSError, ValueError):
                    continue
        return alb, nh, orm, grid, scales, tints, modes, wetness, ridge

    def _smooth_pixels(self, pos, amount):
        # Diffuse weights, never numeric IDs. Bound scratch space to 8192 x 64.
        h, w = self.splat.shape[:2]
        old = self.splat[pos]
        result = old.copy()
        for start in range(0, len(old), 8192):
            sl = slice(start, start + 8192)
            y, x = pos[0][sl], pos[1][sl]
            rows = np.arange(len(y))
            scores = np.zeros((len(y), 64), np.float32)
            for dy, dx, k in ((0, 0, 4), (-1, 0, 1), (1, 0, 1), (0, -1, 1), (0, 1, 1)):
                p, q, weight, _ = self.splat[(y+dy).clip(0,h-1), (x+dx).clip(0,w-1)].T
                factor = amount[sl] * (k / 8)
                if k == 4:
                    factor += 1 - amount[sl]
                scores[rows, p.clip(0,63)] += (255-weight)*factor
                scores[rows, q.clip(0,63)] += weight*factor
            p = scores.argmax(1)
            first = scores[rows, p]
            scores[rows, p] = 0
            q = scores.argmax(1)
            second = scores[rows, q]
            weight = np.rint(255 * second / (first+second)).astype(np.uint8)
            result[sl, :3] = np.column_stack((p, np.where(weight, q, p), weight))
        if np.array_equal(result, old):
            return False
        self.splat[pos] = result
        self.dirty = True
        return True

    def smooth_all_transitions(self, passes=1):
        pos = np.indices(self.splat.shape[:2]).reshape(2, -1)
        changed = False
        for _ in range(passes):
            if not self._smooth_pixels(tuple(pos), np.ones(pos.shape[1], np.float32)):
                break
            changed = True
        return changed

    def paint_biome(self, world_x, world_y, radius_world, biome_slice, strength=0.85,
                    detail_delta=0.0, mode="replace", feather=0.55):
        if (mode not in ("replace", "blend", "wetness") or
                (mode == "replace" and biome_slice not in self._ids) or radius_world <= 0 or not all(map(
                math.isfinite, (world_x, world_y, radius_world, strength, detail_delta, feather)))):
            return False
        x, y, right, top = self.map_bounds
        h, w = self.splat.shape[:2]
        dx, dy = (right - x) / w, (top - y) / h
        xs = (np.arange(w) + .5) * dx + x - world_x
        ys = (np.arange(h) + .5) * dy + y - world_y
        iy, ix = np.ix_(abs(ys) < radius_world, abs(xs) < radius_world)
        distance = np.hypot(xs[ix], ys[iy]) / radius_world
        inside = distance < 1
        if not inside.any():
            return False
        rows, cols = np.nonzero(inside)
        pos = iy[rows, 0], ix[0, cols]
        old = self.splat[pos]
        p, q, weight, detail = old.T
        t = np.minimum(1, (1-distance[inside]) / max(0.05, min(1., feather)))
        falloff = t*t*(3 - 2*t)
        amount = np.clip(strength, 0, 1) * falloff
        if mode == "blend":
            return self._smooth_pixels(pos, amount) if amount.any() else False
        if mode == "wetness":
            delta = detail_delta or 96 * np.clip(strength, -1, 1)
            alpha = np.clip(np.rint(detail + delta * falloff), 0, 255)
            if np.array_equal(alpha, detail):
                return False
            self.splat[pos[0], pos[1], 3] = alpha
            self.dirty = True
            return True
        # Retain the strongest other layer. Transfer any discarded third layer
        # to it so repeated dabs accumulate even at the feathered edge.
        other = np.where((p == biome_slice) | ((q != biome_slice) & (weight > 127)), q, p)
        current = np.where(p == biome_slice, 255 - weight, 0) + np.where(q == biome_slice, weight, 0)
        target = np.rint(current + (255 - current) * amount).astype(np.uint8)
        new = old.copy()
        primary = target >= 128
        new[:, 0] = np.where(primary, biome_slice, other)
        new[:, 1] = np.where(primary, other, biome_slice)
        new[:, 2] = np.where(primary, 255 - target, target)
        solid = new[:, 2] == 0
        new[solid, 1] = new[solid, 0]
        new[target == current, :3] = old[target == current, :3]
        new[:, 3] = np.clip(np.rint(detail + detail_delta * falloff), 0, 255)
        if np.array_equal(old, new):
            return False
        self.splat[pos] = new
        self.dirty = True
        return True

    def save(self):
        image = Image.fromarray(self.splat)
        for path in self._targets:
            with NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as stream:
                temp = Path(stream.name)
            try:
                image.save(temp, format="PNG")
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
        self.dirty = False


@dataclass(frozen=True)
class D4GlbOverrideEntry:
    match: str
    glb: str
    name_zh: str = ""
    scale: float = 1.0
    z_offset: float = 0.0
    yaw_deg: float = 0.0
    y_up_to_z_up: bool = True
    portrait_cam_dist: float = 0.0
    portrait_focus_z: float = 0.0
    idle_spin_dps: float = 0.0
    bob_amp: float = 0.0


def _model_key(path):
    key = (path or "").strip().lower().replace("/", "\\")
    return key[:-4] if key.endswith((".mdx", ".mdl")) else key


class D4GlbOverrideStore:
    manifest = Path("d4_pbr/d4_glb_overrides.json")

    @classmethod
    def discover_and_load(cls, project_dir, map_lni_dir, *, include_disabled=False):
        roots = [Path(base) / sub for base, sub in
                 ((project_dir, "assets"), (map_lni_dir, "resource")) if base]
        for root in roots:
            path = root / cls.manifest
            if not path.is_file():
                continue
            try:
                store = cls(root, roots, json.loads(path.read_text(encoding="utf-8-sig")))
                return store if store.enabled or include_disabled else None
            except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError):
                logging.exception("Invalid GLB overrides in %s", path)
        return None

    def __init__(self, root, roots, data):
        if data.get("version") != 1 or not isinstance(data.get("enabled"), bool):
            raise ValueError("Invalid GLB manifest")
        self.root = root
        self._targets = [base / self.manifest for base in roots if base.parent.is_dir()]
        self._data = data
        self.enabled = data["enabled"]
        self.dirty = False
        keys = {f.name for f in fields(D4GlbOverrideEntry)}
        self._models = {}
        for row in data["overrides"]:
            entry = D4GlbOverrideEntry(**{k: v for k, v in row.items() if k in keys})
            key = _model_key(entry.match)
            if (not key or not isinstance(entry.name_zh, str) or _relative(entry.glb).suffix.lower() != ".glb"
                    or not isinstance(entry.y_up_to_z_up, bool)
                    or entry.scale <= 0 or not all(map(math.isfinite, (
                        entry.scale, entry.z_offset, entry.yaw_deg, entry.idle_spin_dps, entry.bob_amp,
                        entry.portrait_cam_dist, entry.portrait_focus_z)))):
                raise ValueError("Invalid GLB override")
            self._models[key] = entry
        self.overrides = tuple(self._models.values())

    def match_model_path(self, model_path: str) -> D4GlbOverrideEntry | None:
        return self._models.get(_model_key(model_path)) if self.enabled else None

    def set_enabled(self, enabled: bool):
        self.enabled = bool(enabled)
        self.dirty = self.enabled != self._data["enabled"]

    def save(self):
        data = dict(self._data, enabled=self.enabled)
        payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        for path in self._targets:
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as stream:
                temp = Path(stream.name)
            try:
                temp.write_bytes(payload)
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
        self._data = data
        self.dirty = False


def _mesh_instances(doc, transforms=None, matrices=None):
    """Walk the default scene in bind pose, including parent transforms."""
    nodes = doc.get("nodes", [])
    if not nodes:
        for mesh in doc["meshes"]:
            yield mesh, np.eye(4), None
        return
    if doc.get("scenes"):
        roots = doc["scenes"][doc.get("scene", 0)].get("nodes", [])
    else:
        children = {c for node in nodes for c in node.get("children", [])}
        roots = [i for i in range(len(nodes)) if i not in children]
    stack = [(i, np.eye(4)) for i in roots]
    seen = set()
    while stack:
        i, parent = stack.pop()
        if i in seen or not 0 <= i < len(nodes):
            raise ValueError("Invalid GLB node tree")
        seen.add(i)
        node = nodes[i] if transforms is None else {**nodes[i], **transforms.get(i, {})}
        if "matrix" in node:
            local = np.asarray(node["matrix"], float).reshape(4, 4).T
        else:
            local = np.eye(4)
            x, y, z, w = node.get("rotation", (0, 0, 0, 1))
            skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]], float)
            rotation = np.eye(3) + 2 * (w * skew + skew @ skew)
            local[:3, :3] = rotation * node.get("scale", (1, 1, 1))
            local[:3, 3] = node.get("translation", (0, 0, 0))
        world = parent @ local
        if matrices is not None:
            matrices[i] = world
        if "mesh" in node:
            yield doc["meshes"][node["mesh"]], world, node.get("skin")
        stack.extend((child, world) for child in node.get("children", []))


def load_glb_preview_submeshes(glb_path, entry, max_tris=240000, *, pbr=False):
    """Return expanded (positions, normals, UVs, RGBA8) with optional normal, MR and factors."""
    raw = memoryview(Path(glb_path).read_bytes())
    magic, version, size, length, kind = struct.unpack_from("<4sIII4s", raw)
    if (magic, version, size, kind) != (b"glTF", 2, len(raw), b"JSON") or max_tris < 1:
        raise ValueError("Invalid GLB header or triangle budget")
    end = 20 + length
    length, kind = struct.unpack_from("<I4s", raw, end)
    if kind != b"BIN\0" or end + 8 + length > size:
        raise ValueError("Expected embedded GLB buffer")
    doc = json.loads(bytes(raw[20:end]))
    binary = raw[end+8:end+8+length]

    def view(index):
        v = doc["bufferViews"][index]
        start, n = v.get("byteOffset", 0), v["byteLength"]
        compressed = v.get("extensions", {}).get("EXT_meshopt_compression")
        if compressed and v.get("buffer", 0):
            offset = compressed.get("byteOffset", 0)
            if offset + compressed["byteLength"] > len(binary):
                raise ValueError(f"Meshopt view {index} starts at {offset}, length "
                                 f"{compressed['byteLength']}, BIN size {len(binary)}")
            raise ValueError("Meshopt-only GLB requires an uncompressed export")
        if v.get("buffer", 0) or min(start, n) < 0 or start + n > len(binary):
            raise ValueError("Invalid GLB buffer view")
        return binary[start:start+n], v.get("byteStride")

    def accessor(index, width):
        a = doc["accessors"][index]
        if a["type"] != {1: "SCALAR", 16: "MAT4"}.get(width, f"VEC{width}") or "sparse" in a:
            raise ValueError("Unsupported GLB accessor")
        dtype = np.dtype({5120:"i1", 5121:"u1", 5122:"<i2", 5123:"<u2",
                          5125:"<u4", 5126:"<f4"}[a["componentType"]])
        data, stride = view(a["bufferView"])
        stride = stride or width * dtype.itemsize
        if stride < width * dtype.itemsize or a["count"] <= 0 or a.get("byteOffset", 0) < 0:
            raise ValueError("Invalid GLB stride or range")
        array = np.ndarray((a["count"], width), dtype, data, a.get("byteOffset", 0),
                           strides=(stride, dtype.itemsize))
        if width == 1:
            if dtype.kind != "u":
                raise ValueError("Invalid GLB indices")
            return array[:, 0]
        if a.get("normalized") and dtype.kind != "f":
            return np.maximum(-1., array.astype(np.float32) / np.iinfo(dtype).max)
        return array

    textures = {}

    def embedded(info, default):
        if not info:
            return np.array([[default]], np.uint8)
        index = doc["textures"][info["index"]]["source"]
        if index not in textures:
            data, _ = view(doc["images"][index]["bufferView"])
            with Image.open(BytesIO(data)) as image:
                image.thumbnail((512, 512), Image.Resampling.BILINEAR)
                textures[index] = np.array(image.convert("RGBA"))
        return textures[index]

    def stand_pose():
        clip = next((a for a in doc.get("animations", [])
                     if any(k in a.get("name", "").lower() for k in ("stand", "idle"))), None)
        if not clip or not doc.get("skins"):
            return {}
        transforms, matrices = {}, {}
        for channel in clip["channels"]:
            target = channel["target"]
            key = target["path"]
            if key not in ("rotation", "translation", "scale"):
                continue
            sampler = clip["samplers"][channel["sampler"]]
            # glTF key times are nonnegative. At zero use the first key,
            # skipping the incoming tangent for cubic spline tracks.
            values = accessor(sampler["output"], 4 if key == "rotation" else 3)
            value = values[int(sampler.get("interpolation") == "CUBICSPLINE")].astype(float)
            if key == "rotation":
                value /= max(np.linalg.norm(value), 1e-12)
            transforms.setdefault(target["node"], {})[key] = value
        list(_mesh_instances(doc, transforms, matrices))
        return matrices

    try:
        pose = stand_pose()
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, OverflowError):
        pose = {}

    def skin_vertices(skin_id, attrs, positions, normals):
        skin = doc["skins"][skin_id]
        joints = np.stack([pose[i] for i in skin["joints"]])
        if "inverseBindMatrices" in skin:
            inverse = accessor(skin["inverseBindMatrices"], 16).reshape(-1, 4, 4)
            joints = joints @ inverse.transpose(0, 2, 1)
        ids = accessor(attrs["JOINTS_0"], 4)
        weights = accessor(attrs["WEIGHTS_0"], 4).astype(np.float32)
        if len(ids) != len(positions) or len(weights) != len(ids) or np.any(weights.sum(1) <= 0):
            raise ValueError("Invalid skin weights")
        weights /= weights.sum(1, keepdims=True)
        joint_rows = joints[:, :3].astype(np.float32)
        blended = sum(joint_rows[ids[:, k]] * weights[:, k, None, None] for k in range(4))
        if not np.isfinite(blended).all():
            raise ValueError("Invalid pose")
        xyz = np.einsum("nij,nj->ni", blended[:, :, :3], positions) + blended[:, :, 3]
        if normals is not None:
            normals = np.einsum("nij,nj->ni", blended[:, :, :3], normals)
        return xyz, normals

    angle = math.radians(entry.yaw_deg)
    c, s = math.cos(angle), math.sin(angle)
    basis = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    if entry.y_up_to_z_up:
        basis = basis @ np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
    parts = []
    total = 0
    for mesh, world, skin_id in _mesh_instances(doc):
        for primitive in mesh["primitives"]:
            if primitive.get("mode", 4) != 4:
                continue
            attrs = primitive["attributes"]
            pos = accessor(attrs["POSITION"], 3)
            ids = accessor(primitive["indices"], 1) if "indices" in primitive else np.arange(len(pos))
            if ids.size % 3 or ids.max() >= len(pos):
                raise ValueError("Invalid GLB triangle indices")
            normals = accessor(attrs["NORMAL"], 3) if "NORMAL" in attrs else None
            transform = world
            if pose and skin_id is not None:
                try:
                    pos, normals = skin_vertices(skin_id, attrs, pos, normals)
                    transform = np.eye(4)
                except (KeyError, IndexError, TypeError, ValueError, OverflowError):
                    logging.warning("Invalid Stand skin, using bind pose")
            parts.append((transform, primitive, pos, normals, ids.reshape(-1, 3)))
            total += ids.size // 3

    result = []
    step = max(1, math.ceil(total / max_tris))
    offset = 0
    for world, primitive, pos, source_normals, triangles in parts:
        ids = triangles[(-offset) % step::step].reshape(-1)
        offset += len(triangles)
        if not len(ids):
            continue
        attrs = primitive["attributes"]
        linear = (basis @ world[:3, :3]).astype(np.float32)
        vertices = pos[ids].astype(np.float32) @ linear.T
        vertices += basis @ world[:3, 3]
        vertices *= entry.scale
        vertices[:, 2] += entry.z_offset
        if source_normals is not None:
            normals = source_normals[ids].astype(np.float32) @ np.linalg.inv(linear)
        else:
            a, b, c = vertices.reshape(-1, 3, 3).transpose(1, 0, 2)
            normals = np.repeat(np.cross(b-a, c-a), 3, axis=0)
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-8)
        source_uv = accessor(attrs["TEXCOORD_0"], 2) if "TEXCOORD_0" in attrs else None
        uv = (source_uv[ids].astype(np.float32) if source_uv is not None
              else np.zeros((len(ids), 2), np.float32))
        if not all(np.isfinite(a).all() for a in (vertices, normals, uv)):
            raise ValueError("Nonfinite GLB geometry")
        mat = doc["materials"][primitive["material"]] if "material" in primitive else {}
        mr = mat.get("pbrMetallicRoughness", {})
        base = embedded(mr.get("baseColorTexture"), (255, 255, 255, 255))
        if base.shape[:2] != (1, 1) and np.all(np.ptp(uv, axis=0) < 1e-5):
            # Decimation can leave a constant subset of an otherwise valid primitive.
            if source_uv is None or np.all(np.ptp(source_uv[triangles.ravel()], axis=0) < 1e-5):
                raise ValueError("Degenerate constant GLB UVs")
        part = (vertices, normals, uv, base)
        if pbr:
            part += (embedded(mat.get("normalTexture"), (128, 128, 255, 255)),
                     embedded(mr.get("metallicRoughnessTexture"), (255, 255, 255, 255)),
                     (float(mr.get("roughnessFactor", 1)), float(mr.get("metallicFactor", 1))))
        result.append(part)
    if not result:
        raise ValueError("No GLB triangle meshes")
    return result
