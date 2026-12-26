import math
import shutil
import unittest
from pathlib import Path

from war3py_studio.core.pbr_texture_baker import (
    PbrBakeConfig,
    bake_pbr_from_image_file,
    bake_pbr_from_rgba,
)


def _rgba_from_gray(values, width, height):
    data = bytearray()
    for value in values:
        data.extend((value, value, value, 255))
    return bytes(data)


class PbrTextureBakerTests(unittest.TestCase):
    def test_flat_surface_is_unit_up_normal(self):
        result = bake_pbr_from_rgba(_rgba_from_gray([96] * 16, 4, 4), 4, 4)
        self.assertEqual(result.normal_rgba[:4], bytes((128, 128, 255, 255)))
        self.assertTrue(all(result.normal_rgba[i + 3] == 255 for i in range(0, len(result.normal_rgba), 4)))
        self.assertAlmostEqual(result.mean_roughness, 0.65, places=6)

    def test_ramp_points_normal_against_increasing_height(self):
        values = []
        for _ in range(4):
            values.extend([0, 64, 128, 192])
        result = bake_pbr_from_rgba(_rgba_from_gray(values, 4, 4), 4, 4)
        # A positive x height slope produces a negative tangent-space x normal.
        self.assertLess(result.normal_rgba[4], 128)
        self.assertEqual(result.normal_rgba[5], 128)

    def test_wrap_sampling_keeps_periodic_seam_consistent(self):
        values = []
        for _ in range(4):
            values.extend([0, 255, 0, 255])
        result = bake_pbr_from_rgba(_rgba_from_gray(values, 4, 4), 4, 4)
        left = result.normal_rgba[0:4]
        repeated_left = result.normal_rgba[8:12]
        self.assertEqual(left, repeated_left)
        self.assertTrue(all(math.isfinite(value) for value in (result.mean_roughness, result.mean_ao)))

    def test_all_material_profiles_are_supported(self):
        rgba = _rgba_from_gray([80, 120, 160, 200], 2, 2)
        for profile in ("terrain_grass", "stone_brick", "metal_armor", "wood_bark", "water_ice", "generic"):
            with self.subTest(profile=profile):
                result = bake_pbr_from_rgba(rgba, 2, 2, PbrBakeConfig(material_profile=profile))
                self.assertEqual(len(result.normal_rgba), 16)
                self.assertEqual(len(result.orm_rgba), 16)
                self.assertEqual(len(result.height_u8), 4)
                self.assertGreaterEqual(result.mean_roughness, 0.0)
                self.assertLessEqual(result.mean_roughness, 1.0)

    def test_png_export(self):
        try:
            from PIL import Image
        except Exception:
            Image = None
        root = Path(__file__).resolve().parent / ".pbr_texture_baker_tmp"
        if root.exists():
            shutil.rmtree(root)
        root.mkdir(parents=True)
        try:
            source = root / "brick.png"
            if Image is not None:
                Image.new("RGBA", (3, 2), (100, 120, 140, 255)).save(source)
            else:
                # Exercise the public path without requiring Pillow in the test environment.
                from war3py_studio.core.pbr_texture_baker import _write_png
                _write_png(source, 3, 2, _rgba_from_gray([100] * 6, 3, 2), 4)
            outputs = bake_pbr_from_image_file(source, root / "out")
            self.assertEqual(set(outputs), {"normal", "orm", "height"})
            for path in outputs.values():
                self.assertTrue(path.is_file())
                self.assertGreater(path.stat().st_size, 16)
            if Image is not None:
                with Image.open(outputs["normal"]) as image:
                    self.assertEqual(image.size, (3, 2))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            bake_pbr_from_rgba(b"\x00" * 3, 1, 1)
        with self.assertRaises(ValueError):
            bake_pbr_from_rgba(b"\x00" * 4, 0, 1)
        with self.assertRaises(ValueError):
            bake_pbr_from_rgba(b"\x00" * 4, 1, 1, PbrBakeConfig(normal_strength=float("nan")))
        with self.assertRaises(ValueError):
            bake_pbr_from_rgba(b"\x00" * 4, 1, 1, PbrBakeConfig(material_profile="unknown"))


if __name__ == "__main__":
    unittest.main()
