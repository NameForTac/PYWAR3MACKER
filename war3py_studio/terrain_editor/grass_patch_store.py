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

    @classmethod
    def make(cls, x, y, radius, density, height, color):
        if not isinstance(color, (list, tuple)) or len(color) != 3:
            raise ValueError("Invalid grass color")
        return cls(_number(x), _number(y), _number(radius, 16, 2048),
                   _number(density, .05, 4), _number(height, .3, 2.5),
                   tuple(_number(c, 0, 1) for c in color))

    def as_dict(self):
        return dict(x=self.x, y=self.y, radius=self.radius, density=self.density,
                    height=self.height, color=list(self.color))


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
            if not isinstance(doc, dict) or doc.get("version") != 1 or not isinstance(doc.get("patches"), list):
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

    def paint(self, x, y, radius, density=1.0, height=1.0, color=PRESETS["索格伦深苔"]):
        if len(self.patches) >= MAX_PATCHES:
            return False
        try:
            p = GrassPatch.make(x, y, radius, density, height, color)
        except (ValueError, TypeError, OverflowError):
            return False
        if self.patches:
            last = self.patches[-1]
            if (math.hypot(last.x - p.x, last.y - p.y) < p.radius * .35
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
        data = json.dumps({"version": 1, "patches": [p.as_dict() for p in self.patches]},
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
