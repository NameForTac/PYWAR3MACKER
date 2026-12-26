from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

from war3py_studio.core.mmrfx_composer import (
    BUILTIN_ULTIMATE_V2_RECIPES,
    MMRFX_MAX_ASSET_BYTES,
    MMRFX_SCHEMA_VERSION,
    build_mmrfx_v2_doc,
    estimate_mmrfx_memory_bytes,
    serialize_mmrfx_v2,
    validate_mmrfx_v2_doc,
    write_builtin_ultimate_assets,
)
from war3py_studio.core.mmrfx_presets import HDR_EMISSIVE_MAX, PRESET_LIBRARY


class MMRFXComposerTests(unittest.TestCase):
    @staticmethod
    def _assert_finite_tree(value) -> None:
        if isinstance(value, bool) or value is None or isinstance(value, str):
            return
        if isinstance(value, (int, float)):
            if not math.isfinite(float(value)):
                raise AssertionError(f"non-finite value: {value!r}")
            return
        if isinstance(value, dict):
            for item in value.values():
                MMRFXComposerTests._assert_finite_tree(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                MMRFXComposerTests._assert_finite_tree(item)

    def test_updated_preset_hdr_bounds_and_finite_serialization(self) -> None:
        self.assertTrue(PRESET_LIBRARY)
        for name, document in PRESET_LIBRARY.items():
            self._assert_finite_tree(document)
            self.assertEqual(document["schema_version"], 2, name)
            self.assertLessEqual(document["hdr_emissive_gain"], HDR_EMISSIVE_MAX, name)
            for layer in document["layers"]:
                self.assertGreaterEqual(layer["hdr_intensity"], 0.0, name)
                self.assertLessEqual(layer["hdr_intensity"], HDR_EMISSIVE_MAX, name)
            for light in document.get("lights", []):
                self.assertLessEqual(light["intensity"], HDR_EMISSIVE_MAX, name)
            payload = serialize_mmrfx_v2(document)
            self.assertNotRegex(payload.decode("utf-8"), r"(?:NaN|Infinity|-Infinity)")
            self.assertIsInstance(json.loads(payload), dict)

    def test_build_and_serialize_canonical_document(self) -> None:
        doc = build_mmrfx_v2_doc(
            "test_effect",
            duration=1.5,
            emitters=({"burst": 3},),
            beams=({"mode": "energy", "end_offset": [20.0, 0.0, 0.0]},),
            sub_emitters=({"name": "spark", "children": []},),
            lights=({"name": "flash", "radius": 12.0},),
            meta={"hero_ultimate": True},
        )
        result = validate_mmrfx_v2_doc(doc)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(result.warnings, [])
        self.assertEqual(result.track_counts["emitter"], 1)
        self.assertEqual(result.track_counts["beam"], 1)
        self.assertEqual(result.track_counts["sub_emitter"], 1)
        payload = serialize_mmrfx_v2(doc)
        self.assertLessEqual(len(payload), MMRFX_MAX_ASSET_BYTES)
        self.assertEqual(json.loads(payload), doc)
        self.assertEqual(estimate_mmrfx_memory_bytes(doc), len(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")))

    def test_validator_rejects_non_finite_and_invalid_modes(self) -> None:
        doc = build_mmrfx_v2_doc("invalid", emitters=({"size": [float("nan"), 1.0], "blend": "nope", "render_mode": "nope"},))
        result = validate_mmrfx_v2_doc(doc)
        self.assertFalse(result.ok)
        self.assertTrue(any("finite" in error for error in result.errors))
        self.assertTrue(any("blend mode" in error for error in result.errors))
        self.assertTrue(any("render mode" in error for error in result.errors))
        for non_finite in (float("nan"), float("inf"), float("-inf")):
            invalid = build_mmrfx_v2_doc("non_finite", emitters=({"size": [non_finite, 1.0]},))
            with self.assertRaises(ValueError):
                serialize_mmrfx_v2(invalid)

    def test_validator_rejects_negative_size_bezier_overflow_and_sub_cycles(self) -> None:
        doc = build_mmrfx_v2_doc(
            "invalid_ranges",
            beams=({"bezier_control_points": [[0, 0, 0]] * 17},),
            emitters=({"size": [-1.0, 2.0]},),
            sub_emitters=({"name": "a", "children": ["b"]}, {"name": "b", "children": ["a"]}),
        )
        result = validate_mmrfx_v2_doc(doc)
        self.assertFalse(result.ok)
        self.assertTrue(any("non-negative" in error for error in result.errors))
        self.assertTrue(any("Bezier" in error for error in result.errors))
        self.assertTrue(any("cycle" in error for error in result.errors))

    def test_builtin_recipes_and_writer(self) -> None:
        self.assertEqual(set(BUILTIN_ULTIMATE_V2_RECIPES), {
            "sanctuary_nova_v2",
            "abyss_meteor_storm_v2",
            "celestial_judgment_beam_v2",
            "blood_moon_cleave_v2",
            "void_vortex_portal_v2",
            "phoenix_rebirth_aura_v2",
        })
        self.assertEqual(MMRFX_SCHEMA_VERSION, 2)
        with tempfile.TemporaryDirectory() as temporary:
            paths = write_builtin_ultimate_assets(Path(temporary))
            self.assertEqual(len(paths), 6)
            for path in paths:
                self.assertTrue(path.is_file())
                doc = json.loads(path.read_text(encoding="utf-8"))
                result = validate_mmrfx_v2_doc(doc)
                self.assertTrue(result.ok, f"{path.name}: {result.errors}")
                self.assertEqual(result.warnings, [])
                self.assertNotIn(str(Path(temporary)), path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
