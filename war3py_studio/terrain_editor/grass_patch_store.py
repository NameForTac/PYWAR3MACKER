"""Manual grass patches shared by the terrain editor and the live renderer."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
from tempfile import NamedTemporaryFile

MAX_PATCHES = 2048
FILENAME = "d4_grass_patches.json"
PRESETS = {
    "索格伦深苔": (0.22, 0.34, 0.19),
    "枯黄荒草": (0.36, 0.32, 0.18),
    "迷雾水芦": (0.20, 0.31, 0.28),
    "霜原寒草": (0.32, 0.40, 0.38),
}
VEG_KINDS = {0: "短苔草", 1: "高荒草", 2: "沼泽芦苇", 3: "林地蕨类", 4: "暗黑野花"}
KIND_DEFAULT_COLORS = {
    0: PRESETS["索格伦深苔"],
    1: PRESETS["枯黄荒草"],
    2: PRESETS["迷雾水芦"],
    3: (0.17, 0.33, 0.17),
    4: (0.23, 0.34, 0.20),
}
_DEFAULT_COLOR = object()


def brush_radius(tiles):
    return min(2048.0, max(48.0, tiles * 64.0))


def _number(value, low=-math.inf, high=math.inf):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Invalid grass parameter")
    return float(min(high, max(low, value)))


@dataclass(frozen=True, slots=True)
class GrassPatch:
    x: float
    y: float
    radius: float
    density: float
    height: float
    color: tuple[float, float, float]
    kind: int = 0
    ground_blend: float = .35
    jitter: float = .35

    def __post_init__(self):
        if type(self.kind) is not int:
            raise ValueError("Invalid grass kind")
        kind = min(4, max(0, self.kind))
        color = KIND_DEFAULT_COLORS[kind] if self.color is _DEFAULT_COLOR else self.color
        if not isinstance(color, (list, tuple)) or len(color) != 3:
            raise ValueError("Invalid grass color")
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "color", tuple(_number(c, 0, 1) for c in color))
        object.__setattr__(self, "x", _number(self.x))
        object.__setattr__(self, "y", _number(self.y))
        object.__setattr__(self, "radius", _number(self.radius, 16, 2048))
        object.__setattr__(self, "density", _number(self.density, .05, 4))
        object.__setattr__(self, "height", _number(self.height, .3, 2.5))
        object.__setattr__(self, "ground_blend", _number(self.ground_blend, 0, 1))
        object.__setattr__(self, "jitter", _number(self.jitter, 0, 1))

    @classmethod
    def make(cls, x, y, radius, density, height, color=_DEFAULT_COLOR,
             kind=0, ground_blend=.35, jitter=.35):
        return cls(x, y, radius, density, height, color, kind, ground_blend, jitter)

    def as_dict(self):
        return dict(x=self.x, y=self.y, radius=self.radius, density=self.density,
                    height=self.height, color=list(self.color), kind=self.kind,
                    ground_blend=self.ground_blend, jitter=self.jitter)


class GrassPatchStore:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self._mirror = None
        self.patches = []
        self.dirty = False

    @classmethod
    def discover_and_load(cls, project_root=None, map_dir=None):
        primary = Path(project_root) / "assets" / "d4_pbr" / FILENAME if project_root else None
        local = Path(map_dir) / "resource" / "d4_pbr" / FILENAME if map_dir else None
        store = cls(primary or local)
        if local and local.parent.is_dir() and primary:
            store._mirror = local
        source = primary if primary and primary.is_file() else local
        if source and source.is_file():
            doc = json.loads(source.read_text(encoding="utf-8-sig"))
            if (not isinstance(doc, dict) or type(doc.get("version")) is not int
                    or doc["version"] not in (1, 2) or not isinstance(doc.get("patches"), list)):
                raise ValueError("Invalid grass document")
            for row in doc["patches"]:
                if len(store.patches) >= MAX_PATCHES:
                    break
                try:
                    store.patches.append(GrassPatch.make(**row))
                except (ValueError, TypeError, OverflowError):
                    continue
            if doc["patches"] and not store.patches:
                raise ValueError("No valid grass patches")
        return store

    def snapshot(self):
        return tuple(self.patches)

    def restore(self, snapshot):
        self.patches = list(snapshot[:MAX_PATCHES])
        self.dirty = True

    def paint(self, x, y, radius, density=1.0, height=1.0, color=_DEFAULT_COLOR,
              kind=0, ground_blend=.35, jitter=.35):
        if len(self.patches) >= MAX_PATCHES:
            return False
        try:
            p = GrassPatch.make(x, y, radius, density, height, color, kind, ground_blend, jitter)
        except (ValueError, TypeError, OverflowError):
            return False
        if self.patches:
            last = self.patches[-1]
            if (math.hypot(last.x - p.x, last.y - p.y) < p.radius * .35
                    and last.kind == p.kind and last.ground_blend == p.ground_blend
                    and last.jitter == p.jitter
                    and math.isclose(last.radius, p.radius, rel_tol=.02)
                    and abs(last.height - p.height) < .05 and abs(last.density - p.density) < .05
                    and math.dist(last.color, p.color) < .02):
                return False
        self.patches.append(p)
        self.dirty = True
        return True

    def erase(self, x, y, radius):
        try:
            x, y, radius = _number(x), _number(y), _number(radius, 16, 2048)
        except (ValueError, TypeError, OverflowError):
            return False
        kept = [p for p in self.patches if math.hypot(x - p.x, y - p.y) > radius + p.radius * .65]
        if len(kept) == len(self.patches):
            return False
        self.restore(kept)
        return True

    def clear(self):
        if not self.patches:
            return False
        self.restore(())
        return True

    def to_re_exec_cmd(self):
        if not self.patches:
            return {"op": "clear_grass_patches"}
        return {"op": "set_grass_patches", "patches": [p.as_dict() for p in self.patches]}

    def save(self):
        if not self.dirty or not self.path:
            return
        data = json.dumps({"version": 2, "patches": [p.as_dict() for p in self.patches]},
                          allow_nan=False, indent=2)
        for path in (self._mirror, self.path):
            if path is None:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            f = NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8")
            tmp = Path(f.name)
            try:
                with f:
                    f.write(data)
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
        self.dirty = False
