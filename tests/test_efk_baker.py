import json
import base64
import struct
import sys
import unittest
from pathlib import Path


CORE = Path(__file__).resolve().parents[1] / "war3py_studio" / "core"
sys.path.insert(0, str(CORE))
import efk_baker  # noqa: E402


VFX_DIR = Path(__file__).resolve().parents[1] / "tools" / "templates" / "project_base" / "assets" / "vfx"
EXAMPLES = (
    "meteor_burst_v2.mmrfx",
    "chain_storm_v2.mmrfx",
    "frost_nova_ring_v2.mmrfx",
    "blade_distortion_v2.mmrfx",
    "sacred_polar_circle_v2.mmrfx",
    "toxic_sorted_mist_v2.mmrfx",
)


class EfkBakerTests(unittest.TestCase):
    def test_bounded_embedded_textures_and_v2_glow_ranges(self):
        one_texture = base64.b64encode(b"x" * efk_baker.MAX_EMBED_TEXTURE_BYTES).decode("ascii")
        base = {"schema_version": 2, "name": "bounded", "duration": 1.0, "layers": [{"type": "emitter"}]}
        too_many = dict(base, textures=[{"path": f"vfx/{i}.png", "data_base64": "eA=="} for i in range(efk_baker.MAX_EMBED_TEXTURE_COUNT + 1)])
        self.assertTrue(any("count exceeds" in error for error in efk_baker.validate_mmrfx_v2(too_many)))
        too_large_total = dict(base, textures=[{"path": f"vfx/{i}.png", "data_base64": one_texture} for i in range(9)])
        self.assertTrue(any("total exceeds" in error for error in efk_baker.validate_mmrfx_v2(too_large_total)))

        for field, value in (("hdr_intensity", 0.09), ("hdr_intensity", 4.51), ("dissolve_edge_glow", -0.01), ("dissolve_edge_glow", 4.51)):
            asset = dict(base, vfx_version="0.6.0", layers=[{"type": "emitter", field: value}])
            self.assertTrue(any(field in error for error in efk_baker.validate_mmrfx_v2(asset)))
        legacy = dict(base, layers=[{"type": "emitter", "hdr_intensity": 12.01, "dissolve_edge_glow": 12.01}])
        errors = efk_baker.validate_mmrfx_v2(legacy)
        self.assertTrue(any("hdr_intensity" in error for error in errors))
        self.assertTrue(any("dissolve_edge_glow" in error for error in errors))

    def test_skfe_bake_and_schema(self):
        result = efk_baker.bake_efk_bytes_to_mmrfx(
            efk_baker.build_test_efk_bytes({"name": "sprite", "layers": [{"type": "Sprite", "burst": 3}]})
        )
        self.assertEqual(result["schema_version"], 2)
        self.assertEqual(efk_baker.validate_mmrfx_v2(result), [])

    def test_efkefc_bin_chunk_bake(self):
        result = efk_baker.bake_efk_bytes_to_mmrfx(
            efk_baker.build_test_efkefc_bytes({"name": "ring", "layers": [{"type": "Ring", "segments": 32}]})
        )
        self.assertEqual(result["layers"][0]["type"], "ring")
        self.assertEqual(efk_baker.validate_mmrfx_v2(result), [])

    def test_json_recipe_and_fcurve_sampling(self):
        recipe = {"name": "curve", "duration": 1.0, "layers": [{"type": "Track", "fcurve": [[0, 0], [1, 10]]}]}
        result = efk_baker.bake_efk_bytes_to_mmrfx(json.dumps(recipe).encode("utf-8"))
        self.assertEqual(result["layers"][0]["type"], "ribbon")
        self.assertEqual(efk_baker.sample_fcurve([[0, 0], [1, 10]], 3), [0.0, 5.0, 10.0])

    def test_malformed_container_and_oversize(self):
        with self.assertRaises(efk_baker.EFKError):
            efk_baker.bake_efk_bytes_to_mmrfx(b"EFKEBIN_")
        with self.assertRaises(efk_baker.EFKError):
            efk_baker.bake_efk_bytes_to_mmrfx(b"EFKEBIN_" + struct.pack("<I", 0))
        with self.assertRaises(efk_baker.EFKError):
            efk_baker.bake_efk_bytes_to_mmrfx(b"SKFE" + b"x" * (efk_baker.MAX_ASSET_BYTES + 1))

    def test_security_limits_for_json_and_embedded_base64(self):
        nested = {"layers": [{"type": "Sprite"}]}
        for _ in range(efk_baker.MAX_JSON_DEPTH + 1):
            nested = {"nested": nested}
        with self.assertRaises(efk_baker.EFKError):
            efk_baker.bake_efk_bytes_to_mmrfx(json.dumps(nested).encode("utf-8"))

        oversized = "A" * (efk_baker._MAX_EMBED_BASE64_CHARS + 1)
        asset = {"layers": [{"type": "Sprite"}], "embedded_textures": {"vfx/a.png": oversized}}
        with self.assertRaises(efk_baker.EFKError):
            efk_baker.bake_efk_bytes_to_mmrfx(json.dumps(asset).encode("utf-8"))
        validated = {"schema_version": 2, "name": "x", "duration": 1.0, "layers": [{"type": "emitter"}], "textures": [{"path": "vfx/a.png", "data_base64": oversized}]}
        self.assertTrue(efk_baker.validate_mmrfx_v2(validated))

    def test_texture_path_traversal_defense(self):
        with self.assertRaises(efk_baker.EFKError):
            efk_baker._safe_texture_path(".")
        recipe = {"layers": [{"type": "Sprite", "texture": "../escape.png"}]}
        with self.assertRaises(efk_baker.EFKError):
            efk_baker.bake_efk_bytes_to_mmrfx(json.dumps(recipe).encode("utf-8"))
        recipe["layers"][0]["texture"] = "C:/escape.png"
        with self.assertRaises(efk_baker.EFKError):
            efk_baker.bake_efk_bytes_to_mmrfx(json.dumps(recipe).encode("utf-8"))

    def test_deterministic_malformed_fuzz_seeds(self):
        seeds = [b"", b"SK", b"EFKE", b"EFKEBIN_\x01\x00\x00\x00", b"SKFE\xff\xfe\xfd"]
        seeds += [bytes([value]) * (value % 17) for value in range(32)]
        for seed in seeds:
            with self.subTest(seed=seed):
                if seed.startswith((b"SKFE", b"EFKE")) or seed in (b"",):
                    with self.assertRaises(efk_baker.EFKError):
                        efk_baker.bake_efk_bytes_to_mmrfx(seed)

    def test_all_commercial_examples_schema_and_ranges(self):
        for filename in EXAMPLES:
            with self.subTest(filename=filename):
                data = json.loads((VFX_DIR / filename).read_text(encoding="utf-8"))
                self.assertEqual(efk_baker.validate_mmrfx_v2(data), [])
                self.assertEqual(data["schema_version"], 2)
                self.assertGreater(data["duration"], 0.0)
                for layer in data["layers"]:
                    self.assertGreaterEqual(layer["delay"], 0.0)
                    self.assertGreaterEqual(layer["duration"], 0.0)
                    self.assertGreaterEqual(layer.get("hdr_intensity", 1.0), 0.1)
                    self.assertLessEqual(layer.get("hdr_intensity", 1.0), 12.0)
                    if layer["type"] == "ring":
                        self.assertGreaterEqual(layer["segments"], 12)
                        self.assertLessEqual(layer["segments"], 64)

    def test_v2_templates_are_fully_validated(self):
        for filename in EXAMPLES:
            with self.subTest(filename=filename):
                data = json.loads((VFX_DIR / filename).read_text(encoding="utf-8"))
                self.assertEqual(efk_baker.validate_mmrfx_v2(data), [])
                self.assertLessEqual(len(data["layers"]), efk_baker.MAX_LAYER_COUNT)
                for layer in data["layers"]:
                    if layer["type"] == "emitter" and "bounce_restitution" in layer:
                        self.assertIn("bounce_enable", layer)
                        self.assertGreaterEqual(layer["bounce_restitution"], 0.0)
                        self.assertLessEqual(layer["bounce_restitution"], 0.95)
                    for color in layer.get("colors", []):
                        self.assertRegex(color, r"^#[0-9A-Fa-f]{8}$")
                    light = layer.get("light")
                    if isinstance(light, dict) and "color" in light:
                        self.assertRegex(light["color"], r"^#[0-9A-Fa-f]{8}$")


if __name__ == "__main__":
    unittest.main()
