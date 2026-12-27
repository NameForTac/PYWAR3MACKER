from __future__ import annotations

import json
import shutil
import unittest
import uuid
from pathlib import Path

from war3py_studio.core.pbr_texture_baker import (
    generate_mip_pyramid,
    validate_seamless_edges,
)
from war3py_studio.qt_ui.asset_override_editor import _EditorAssetOverrideModel


class AssetOverrideEditorCompatibilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.parent = Path(__file__).resolve().parent / "_asset_override_editor_tmp"
        self.root = self.parent / uuid.uuid4().hex
        self.root.mkdir(parents=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)
        try:
            self.parent.rmdir()
        except OSError:
            pass

    def test_renderer_pack_v2_aliases_round_trip_atomically(self):
        path = self.root / "asset_override.json"
        source = {
            "version": 2,
            "schema_version": 2,
            "units": {"Hpal": {
                "glb_path": "units/Hpal.glb",
                "scale_mult": 1.0,
                "pbr_roughness_bias": -0.05,
                "pbr_metallic_bias": 0.18,
                "cast_shadow": True,
            }},
            "doodads": {},
            "terrain_tiles": {"slot_0": {
                "albedo": "terrain/ash_albedo.png",
                "normal": "terrain/ash_normal.png",
                "orm": "terrain/ash_orm.png",
                "height_wetness": "terrain/ash_height_wetness.png",
            }},
            "terrain_slots": [{"albedo": "terrain/ash_albedo.png"}],
            "legacy_rawcodes": {"units": {"S17": {"hero_glb": "units/hero.glb"}}},
        }
        path.write_text(json.dumps(source), encoding="utf-8")
        model = _EditorAssetOverrideModel(path, asset_root=self.root)
        model.load()
        self.assertEqual(model.data["units"]["Hpal"]["glb_path"], "units/Hpal.glb")
        model.set_override("units", "Hpal", {**model.data["units"]["Hpal"], "pbr_roughness_bias": 0.4})
        model.save()
        decoded = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(decoded["units"]["Hpal"]["pbr_roughness_bias"], 0.4)
        self.assertEqual(decoded["terrain_slots"][0]["albedo"], "terrain/ash_albedo.png")
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_v1_and_physical_ranges_are_supported(self):
        model = _EditorAssetOverrideModel(self.root / "v1.json", asset_root=self.root, data={
            "version": 1,
            "units": {"hfoo": {
                "path": "units/hfoo.glb", "roughness": 0.0, "metallic": 2.0,
                "roughness_bias": -1.0, "metallic_bias": 1.0,
            }},
            "doodads": {}, "terrain_tiles": {}, "biomes": {},
        })
        entry = model.data["units"]["hfoo"]
        self.assertEqual(entry["roughness"], 0.04)
        self.assertEqual(entry["metallic"], 1.0)
        self.assertEqual(entry["roughness_bias"], -0.4)
        self.assertEqual(entry["metallic_bias"], 0.4)

    def test_nested_path_traversal_and_absolute_paths_are_rejected(self):
        for bad in ("../outside.glb", r"..\outside.glb", r"C:\outside.glb", r"\\server\share\evil.glb"):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                _EditorAssetOverrideModel(self.root / "bad.json", asset_root=self.root, data={
                    "version": 2,
                    "units": {}, "doodads": {}, "terrain_tiles": {},
                    "terrain_slots": [{"albedo": bad}],
                })

    def test_seam_validation_and_mip_bool_guard(self):
        rgba = bytes((128, 128, 128, 255)) * 16
        self.assertTrue(validate_seamless_edges(rgba, 4, 4))
        with self.assertRaises(ValueError):
            generate_mip_pyramid(rgba, 4, 4, max_levels=True)

    def test_schema_versions_must_agree_and_load_tracks_default_root(self):
        with self.assertRaises(ValueError):
            _EditorAssetOverrideModel(self.root / "bad.json", asset_root=self.root, data={
                "version": 2, "schema_version": 1,
                "units": {}, "doodads": {}, "terrain_tiles": {},
            })
        second = self.root / "second"
        second.mkdir()
        path = second / "asset_override.json"
        path.write_text(json.dumps({
            "version": 2,
            "units": {"hfoo": {"path": "units/hfoo.glb"}},
            "doodads": {}, "terrain_tiles": {},
        }), encoding="utf-8")
        model = _EditorAssetOverrideModel(self.root / "first.json")
        model.load(path)
        self.assertEqual(model.asset_root, second)


if __name__ == "__main__":
    unittest.main()
