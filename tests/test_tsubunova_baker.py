"""Offline bridge regression tests, including the installed 5.1.0 catalog."""
import io
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from war3py_studio.core import mmrfx_composer as fx
from war3py_studio.core import tsubunova_baker as baker

MOTIONS = set("beam bolt blade wave nova ground shader rock ice orbit drift burst gather "
              "vortex fountain arc rain volume surge debris fireball".split())


class BridgeTests(unittest.TestCase):
    def check_doc(self, result, low=1.2, high=2.6):
        self.assertTrue(result["ok"])
        doc = result["doc"]
        self.assertEqual(doc, fx.normalize(doc))
        validation = fx.validate_mmrfx_v2_doc(doc)
        self.assertTrue(validation.ok, validation.errors)
        self.assertEqual(result["validation"]["errors"], [])
        self.assertLess(len(json.dumps(doc, allow_nan=False, indent=2).encode()), 4*1024**2)
        safety = fx.inspect_mmrfx_safety(doc)
        self.assertLessEqual(safety["particle_count"], 100000)
        self.assertLessEqual(safety["estimated_vram_bytes"], 256*1024**2)
        self.assertTrue(1 <= len(doc["layers"]) <= 32)
        for layer in doc["layers"]:
            self.assertTrue(low <= layer["hdr_intensity"] <= high)
        for track in doc["timeline"]["tracks"]:
            a, b = track["start_time"], track["end_time"]
            self.assertTrue(0 <= a <= b <= doc["duration"])
            for key in ("color_curve", "size_curve"):
                for frame in track[key]:
                    self.assertTrue(a <= frame["time"] <= b)
        return doc

    def test_catalog(self):
        c = baker.discover_tsubunova_catalog()
        self.assertEqual([c[k+"_count"] for k in ("parts", "skills", "impacts", "flipbooks")],
                         [364, 10, 10, 88])
        search = baker.search_tsubunova_catalog
        self.assertEqual(search("雷霆 LANCE", kind="skill")[0]["id"], "thunder-lance")
        self.assertEqual(search("moon ORBIT", "recipe", "recipes", 1)[0]["kind"], "recipe")
        self.assertEqual(search("frost-mirror", "impact")[0]["name"], "Frost Mirror")
        self.assertEqual(search("moon-garden", "flipbook")[0]["frames"], 64)
        self.assertEqual(search(tsubunova_root="missing-tsubunova-test-root"), [])

    def test_skills(self):
        for identifier in ("echo-ring", "thunder-lance"):
            result = baker.bake_tsubunova_project_to_mmrfx(identifier)
            doc = self.check_doc(result)
            self.assertEqual([s["name"] for s in doc["stages"]], ["charge", "cast", "impact", "afterglow"])
            self.assertEqual(result["shader_hints"], doc["meta"]["tsubunova_shader_hints"])
            self.assertIn("return", result["shader_hints"][0]["shader"])
            self.assertEqual(doc["choreography"]["stages"], doc["stages"])

    def test_motion_types(self):
        travel = dict(x=-4, y=2, z=1, toX=6, toY=4, toZ=3, lift=8)
        sources = [dict(motion=m, travel=travel, color="#f03", endColor="#112233") for m in sorted(MOTIONS)]
        doc = self.check_doc(baker.bake_tsubunova_project_to_mmrfx(dict(layers=sources)))
        layers = {l["motion"]: l for l in doc["layers"][:21]}
        self.assertEqual(set(layers), MOTIONS)
        self.assertEqual(len(doc["layers"]), 23)
        for m, layer in layers.items():
            expected = {"beam": "beam", "bolt": "beam", "blade": "ribbon", "ice": "mesh",
                        "rock": "mesh", "shader": "mesh", "wave": "ring", "nova": "ring", "ground": "ring"}
            self.assertEqual(layer["type"], expected.get(m, "emitter"))
            self.assertEqual(layer["colors"], ["#FF0033FF", "#112233FF"])
        self.assertEqual(layers["beam"]["bezier_control_points"], [[-4, 2, 1], [1, 3, 10], [6, 4, 3]])
        self.assertGreater(layers["bolt"]["jitter"], 0)
        self.assertEqual(layers["blade"]["mode"], "blade_arc")
        self.assertTrue(layers["wave"]["polar_uv"])
        self.assertEqual(layers["ice"]["mesh_shape"], "pillar")

    def test_bounds(self):
        src = dict(motion="rain", size=[8, -5], life=[10, 1], glow=1e20, count=10**50,
                   delay=-1, height=math.nan, gravity=-math.inf, radius=-1,
                   keys=[dict(channel="scale", at=100, value=math.inf)])
        project = dict(duration=math.nan, layers=[dict(enabled=False)] + [src]*50)
        doc = self.check_doc(baker.bake_tsubunova_project_to_mmrfx(project, hdr_min=99, hdr_max=2), 2, 4.5)
        self.assertEqual(len(doc["layers"]), 32)
        self.assertEqual(doc["layers"][0]["size"], [0, 8])
        self.assertEqual(doc["layers"][0]["life"], [1, 10])
        fallback = self.check_doc(baker.bake_tsubunova_project_to_mmrfx(dict(layers=[dict(enabled=False)])))
        self.assertEqual(len(fallback["layers"]), 1)

    def test_paths(self):
        for directory in ("../escape", "x\\..\\y", "C:drive", "D:/abs", "/tmp", "\\\\server", "aux", ".. "):
            with self.subTest(directory=directory), self.assertRaises(ValueError):
                baker.bake_tsubunova_flipbook_to_mmrfx("moon-garden", ".", texture_rel_dir=directory)

    def test_sheet_metadata(self):
        header = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 2048, 2048)
        with patch.object(Path, "is_file", side_effect=[False, True]), \
                patch.object(Path, "open", return_value=io.BytesIO(header)), \
                patch.object(baker, "_copy") as copy:
            result = baker.bake_tsubunova_flipbook_to_mmrfx("Moon-Garden.png", ".", hdr_intensity=math.nan)
        doc = self.check_doc(result)
        self.assertEqual(doc["layers"][0]["flipbook"], dict(rows=8, cols=8, frames=64, fps=30))
        self.assertEqual(result["texture_rel_path"], "vfx/tsubunova/moon_garden.png")
        copy.assert_called_once_with(Path("Moon-Garden.png"), Path(result["texture_abs_path"]))

    def test_glb(self):
        obj = "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nvt 0 1\nvn 0 0 1\n"
        def convert(text):
            with patch.object(Path, "open", return_value=io.StringIO(text)), patch.object(Path, "mkdir"), \
                    patch.object(Path, "write_bytes") as write:
                baker.convert_obj_to_glb("fixture.obj", "fixture.glb", scale=2)
                return write.call_args.args[0]
        blob = convert(obj + "f -4 -3 -2 -1\nf 1/1/1 2//1 3//1\n")
        magic, version, length, n, tag = struct.unpack_from("<4sIII4s", blob)
        self.assertEqual((magic, version, length, tag, n%4), (b"glTF", 2, len(blob), b"JSON", 0))
        model = json.loads(blob[20:20+n])
        self.assertEqual(model["accessors"][0]["max"], [2, 2, 0])
        self.assertEqual(struct.unpack_from("<I4s", blob, 20+n), (9*32, b"BIN\0"))
        self.assertEqual(len(blob), 28+n+9*32)
        self.assertEqual(struct.unpack_from("<3f", blob, 28+n+12), (0, 0, 1))
        for bad in ("", obj+"f 1 2 5", obj+"f -5 1 2", obj+"f 0 2 3", "v nan 0 0\n"+obj+"f 2 3 4"):
            with self.assertRaises(ValueError):
                convert(bad)


class InstalledAssetsTests(unittest.TestCase):
    check_doc = BridgeTests.check_doc

    def test_real_batch(self):
        c = baker.discover_tsubunova_catalog()
        selected = [c["skills"][0], next(x for x in c["impacts"] if x["id"] == "frost-mirror")]
        remaining = MOTIONS.copy()
        projects = c["projects"].copy()
        while projects:
            row = max(projects, key=lambda x: len(remaining.intersection(x["motions"])))
            if not remaining.intersection(row["motions"]):
                break
            selected.append(row)
            projects.remove(row)
            remaining.difference_update(row["motions"])
        selected.extend(projects[:max(0, 20-len(selected))])
        seen = set()
        self.assertGreaterEqual(len({r["file"] for r in selected}), 20)
        for row in selected:
            with self.subTest(project=row["id"]):
                path = Path(row["abs_path"])
                raw = json.loads(path.read_text(encoding="utf-8-sig"))
                doc = self.check_doc(baker.bake_tsubunova_project_to_mmrfx(path))
                enabled = {s["motion"] for s in raw["layers"] if s.get("enabled") is not False}
                seen.update(enabled.intersection(l["motion"] for l in doc["layers"]))
        self.assertFalse(MOTIONS-seen, MOTIONS-seen)

    def test_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = baker.bake_tsubunova_flipbook_to_mmrfx("moon-garden", tmp, hdr_intensity=100)
            doc = self.check_doc(result)
            rel = "vfx/tsubunova/moon_garden.png"
            self.assertEqual(doc["textures"], [{"path": rel}])
            target = Path(tmp)/rel
            source = baker.search_tsubunova_catalog("moon-garden", "flipbook")[0]["abs_path"]
            hdr = target.read_bytes()[:24]
            self.assertEqual(hdr[:16], b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
            tw, th = struct.unpack(">II", hdr[16:24])
            self.assertLessEqual(max(tw, th), 1024)
            self.assertLess(target.stat().st_size, Path(source).stat().st_size)
            self.assertEqual(doc["layers"][0]["hdr_intensity"], 2.6)
            self.assertEqual(doc["layers"][0]["flipbook"]["frames"], 64)
            direct = baker.bake_tsubunova_flipbook_to_mmrfx(target, tmp, name="other")
            self.assertEqual(direct["meta"]["columns"], 8)
            target.with_suffix(".json").write_text('{"rows":2,"columns":4,"frames":7}', encoding="utf8")
            custom = baker.bake_tsubunova_flipbook_to_mmrfx(target, tmp, name="custom")
            self.assertEqual(custom["meta"]["frames"], 7)
            attached = baker.bake_tsubunova_project_to_mmrfx(dict(layers=[dict(motion="ice")]*32),
                                                           out_asset_dir=tmp, attach_flipbook_id="moon-garden")
            self.assertEqual(self.check_doc(attached)["layers"][-1]["texture"], rel)
            self.assertEqual(attached["textures_copied"], [rel])
