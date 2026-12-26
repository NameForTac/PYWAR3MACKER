import tempfile
import unittest
from pathlib import Path

from war3py_studio.core.lut_baker import (
    BUILTIN_LUT_NAMES,
    LUT_RGBA_BYTES,
    apply_lut_rgba_to_rgb,
    export_cube_text,
    export_lut_strip_png,
    generate_parametric_lut_rgba,
    get_builtin_lut_rgba,
    pack_lut_256x16_rgba,
    parse_cube_text,
    resample_lut_3d_to_16,
    unpack_lut_256x16_rgba,
)


class LutBakerTests(unittest.TestCase):
    def test_cube_parse_resample_identity(self):
        rows = []
        for b in range(2):
            for g in range(2):
                for r in range(2):
                    rows.append(f"{r} {g} {b}")
        lut = parse_cube_text('TITLE "Identity"\nLUT_3D_SIZE 2\n' + "\n".join(rows))
        grid = resample_lut_3d_to_16(lut)
        self.assertEqual(len(grid), 4096)
        self.assertEqual(grid[0], (0.0, 0.0, 0.0))
        self.assertEqual(grid[-1], (1.0, 1.0, 1.0))

    def test_cube_comments_and_rejections(self):
        rows = "\n".join("0 0 0" for _ in range(8))
        lut = parse_cube_text('TITLE "A # LUT" # trailing comment\nLUT_3D_SIZE 2\n' + rows)
        self.assertEqual(lut.title, "A # LUT")
        with self.assertRaises(ValueError):
            parse_cube_text("LUT_1D_SIZE 2\n0 0 0\n")

    def test_pack_apply_and_round_trip(self):
        rgba = get_builtin_lut_rgba("Identity")
        self.assertEqual(len(rgba), LUT_RGBA_BYTES)
        self.assertEqual(apply_lut_rgba_to_rgb(rgba, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        self.assertEqual(apply_lut_rgba_to_rgb(rgba, 1.0, 1.0, 1.0), (1.0, 1.0, 1.0))
        self.assertEqual(pack_lut_256x16_rgba(unpack_lut_256x16_rgba(rgba)), rgba)

    def test_fow_guard_and_builtins(self):
        guarded = generate_parametric_lut_rgba(lift=(0.2, 0.2, 0.2), fow_guard=True)
        unguarded = generate_parametric_lut_rgba(lift=(0.2, 0.2, 0.2), fow_guard=False)
        self.assertEqual(guarded[:4], b"\x00\x00\x00\xff")
        self.assertNotEqual(unguarded[:4], guarded[:4])
        for name in BUILTIN_LUT_NAMES:
            self.assertEqual(len(get_builtin_lut_rgba(name)), LUT_RGBA_BYTES)

    def test_diablo_luts_restrain_green_chroma(self):
        for name in ("EmeraldMeadow", "DarkSanctuary"):
            with self.subTest(name=name):
                output = apply_lut_rgba_to_rgb(get_builtin_lut_rgba(name), 0.0, 1.0, 0.0)
                green_dominance = output[1] - max(output[0], output[2])
                self.assertLess(green_dominance, 0.9)
                self.assertLess(output[1], 0.98)

    def test_agx_dark_toe_is_non_crushed_and_monotonic(self):
        lut = generate_parametric_lut_rgba(
            agx=True,
            shadow_saturation=0.85,
            shadow_contrast=0.95,
            fow_guard=True,
        )
        self.assertEqual(apply_lut_rgba_to_rgb(lut, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        toe = [apply_lut_rgba_to_rgb(lut, value, value, value)[0] for value in (0.01, 0.08, 0.15)]
        self.assertTrue(all(value > 0.0 for value in toe))
        self.assertEqual(toe, sorted(toe))

    def test_cube_export_and_png_export(self):
        rgba = get_builtin_lut_rgba("Identity")
        cube = export_cube_text(unpack_lut_256x16_rgba(rgba))
        self.assertIn("LUT_3D_SIZE 16", cube)
        self.assertEqual(len(parse_cube_text(cube).table), 4096)
        with tempfile.TemporaryDirectory() as directory:
            path = export_lut_strip_png(rgba, Path(directory) / "lut.png")
            self.assertTrue(path.is_file())
            self.assertEqual(path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
