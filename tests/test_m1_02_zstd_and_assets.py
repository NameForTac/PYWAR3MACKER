import tempfile
import unittest
from pathlib import Path

from war3py_studio.core.disbtn_fallback import (
    derive_btn_from_disbtn,
    derive_disbtn_from_btn,
    ensure_missing_disbtn_icons,
    make_disbtn_rgba,
)
from war3py_studio.core.mpak_builder import (
    METHOD_RAW,
    METHOD_ZLIB,
    METHOD_ZSTD,
    _zstd_compress,
    _zstd_decompress_bounded,
    build_mpak_from_mapping,
    parse_mpak,
)


class M1ZstdAndAssetsTests(unittest.TestCase):
    def test_method_constants_and_zlib_roundtrip(self):
        self.assertEqual((METHOD_RAW, METHOD_ZLIB, METHOD_ZSTD), (0, 1, 2))
        blob = build_mpak_from_mapping({"x.bin": b"A" * 4096})
        self.assertEqual(parse_mpak(blob)["x.bin"], b"A" * 4096)

    def test_zstd_roundtrip_and_security_guards_when_backend_exists(self):
        try:
            blob = build_mpak_from_mapping({"x.bin": b"A" * 4096}, compression="zstd")
        except RuntimeError:
            self.skipTest("no Zstd backend")
        self.assertEqual(parse_mpak(blob)["x.bin"], b"A" * 4096)

        # HIGH-3 regression: 9-byte Zstd frame requesting windowLog=27 (128 MiB) must be rejected by window_log_max=24
        zstd_win27_bomb = bytes([0x28, 0xB5, 0x2F, 0xFD, 0x00, 0x88, 0x01, 0x00, 0x00])
        with self.assertRaises(ValueError):
            _zstd_decompress_bounded(zstd_win27_bomb, 0)

        # MEDIUM-1 regression: trailing garbage and truncated frame must both be rejected
        comp = _zstd_compress(b"B" * 2048, 3)
        with self.assertRaises(ValueError):
            _zstd_decompress_bounded(comp + b"\x00\xFF", 2048)
        with self.assertRaises(ValueError):
            _zstd_decompress_bounded(comp[:-2], 2048)
        # Anti-bomb cap: expected_raw_size smaller than actual output must fail
        with self.assertRaises(ValueError):
            _zstd_decompress_bounded(comp, 64)

    def test_path_derivation_variants_match_c_loader(self):
        self.assertEqual(
            derive_btn_from_disbtn(r"ReplaceableTextures\CommandButtonsDisabled\DISBTNHero.blp"),
            r"ReplaceableTextures\CommandButtons\BTNHero.blp",
        )
        self.assertEqual(
            derive_btn_from_disbtn(r"ReplaceableTextures\CommandButtonsDisabled\dispasBTNFoo.WEBP"),
            r"ReplaceableTextures\CommandButtons\PASBTNFoo.WEBP",
        )
        self.assertEqual(
            derive_btn_from_disbtn("ReplaceableTextures/CommandButtonsDisabled/DISPASShield.tga"),
            "ReplaceableTextures/CommandButtons/PASShield.tga",
        )
        self.assertEqual(
            derive_btn_from_disbtn("ReplaceableTextures/CommandButtonsDisabled/DISATCSlow.dds"),
            "ReplaceableTextures/CommandButtons/ATCSlow.dds",
        )
        self.assertEqual(
            derive_disbtn_from_btn("ReplaceableTextures/CommandButtons/bTnFoo.PNG"),
            "ReplaceableTextures/CommandButtonsDisabled/DISBTNFoo.PNG",
        )
        self.assertEqual(
            derive_disbtn_from_btn("ReplaceableTextures/CommandButtons/PASBTNAura.blp"),
            "ReplaceableTextures/CommandButtonsDisabled/DISPASBTNAura.blp",
        )

    def test_grayscale_and_bevel_exact_c_parity(self):
        # 4x1: no bevel (height < 4)
        rgba = bytes((255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 255, 255, 255, 255))
        out = make_disbtn_rgba(rgba, 4, 1)
        self.assertEqual(list(out[0:4]), [30, 30, 30, 255])
        self.assertEqual(list(out[4:8]), [100, 100, 100, 255])
        self.assertEqual(list(out[8:12]), [10, 10, 10, 255])
        self.assertEqual(list(out[12:16]), [140, 140, 140, 255])

        # 4x4 pure green: edge=0 -> (100*96+128)>>8 = 38; edge=1 -> (100*168+128)>>8 = 66 (matches C test_mmr_asset_loader)
        rgba4 = bytes((0, 255, 0, 255)) * 16
        out4 = make_disbtn_rgba(rgba4, 4, 4)
        self.assertEqual(list(out4[0:4]), [38, 38, 38, 255])
        self.assertEqual(list(out4[(1 * 4 + 1) * 4 : (1 * 4 + 1) * 4 + 4]), [66, 66, 66, 255])

        # 6x6 pure green: interior (2,2) has edge=2 -> untouched dark=100
        rgba6 = bytes((0, 255, 0, 255)) * 36
        out6 = make_disbtn_rgba(rgba6, 6, 6)
        self.assertEqual(list(out6[(2 * 6 + 2) * 4 : (2 * 6 + 2) * 4 + 4]), [100, 100, 100, 255])

    def test_generate_missing_icons(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed in this Python runtime")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            srcdir = root / "CommandButtons"
            srcdir.mkdir()
            image = Image.new("RGBA", (4, 4), (0, 255, 0, 255))
            image.save(srcdir / "BTNTest.png")
            image.save(srcdir / "PASBTNAura.png")
            made = ensure_missing_disbtn_icons(root)
            self.assertEqual(sorted(p.name for p in made), ["DISBTNTest.png", "DISPASBTNAura.png"])
            with Image.open(root / "CommandButtonsDisabled" / "DISBTNTest.png") as disabled:
                self.assertEqual(disabled.size, (4, 4))
                raw = disabled.convert("RGBA").tobytes()
                self.assertEqual(list(raw[0:4]), [38, 38, 38, 255])
                self.assertEqual(list(raw[(1 * 4 + 1) * 4 : (1 * 4 + 1) * 4 + 4]), [66, 66, 66, 255])


if __name__ == "__main__":
    unittest.main()
