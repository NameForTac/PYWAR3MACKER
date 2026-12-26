import json
import math
import unittest

from war3py_studio.core.vfx_ultimate_pack import (
    QUALITY_TIERS,
    ULTIMATE_BLUEPRINTS,
    export_vfx_blueprint_json,
    get_vfx_blueprint,
    import_vfx_blueprint_json,
    list_vfx_blueprints,
    profile_vfx_blueprint,
    scale_blueprint_for_tier,
    validate_vfx_blueprint,
)


EXPECTED_NAMES = (
    "apocalypse_meteor_cataclysm",
    "thunder_god_judgment",
    "glacial_epoch_shatter",
    "solar_archangel_ascension",
    "void_singularity_collapse",
    "crimson_blade_tempest",
    "emerald_world_tree_bloom",
    "abyssal_dragon_breath",
)


def _assert_finite_tree(testcase: unittest.TestCase, value: object, path: str = "blueprint") -> None:
    if isinstance(value, bool) or isinstance(value, str) or value is None:
        return
    if isinstance(value, (int, float)):
        testcase.assertTrue(math.isfinite(float(value)), path)
    elif isinstance(value, dict):
        for key, child in value.items():
            _assert_finite_tree(testcase, child, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _assert_finite_tree(testcase, child, f"{path}[{index}]")


class UltimatePackTests(unittest.TestCase):
    def test_all_eight_blueprints_have_required_schema(self):
        self.assertEqual(tuple(list_vfx_blueprints()), EXPECTED_NAMES)
        self.assertEqual(set(ULTIMATE_BLUEPRINTS), set(EXPECTED_NAMES))
        for name in EXPECTED_NAMES:
            blueprint = get_vfx_blueprint(name)
            _assert_finite_tree(self, blueprint, name)
            result = validate_vfx_blueprint(blueprint)
            self.assertTrue(result.ok, result.errors)
            self.assertEqual(blueprint["schema_version"], 2)
            self.assertEqual([item["cue"] for item in blueprint["timeline"]], ["telegraph", "charge", "impact", "aftermath"])
            self.assertEqual(blueprint["meta"]["phases"], blueprint["timeline"])
            self.assertEqual({item["type"] for item in blueprint["layers"]}, {"emitter", "ribbon", "beam", "ring"})
            self.assertEqual({item["type"] for item in blueprint["force_fields"]}, {"vortex", "radial_impulse", "turbulence"})
            self.assertEqual({item["type"] for item in blueprint["procedural_meshes"]}, {"energy_pillar", "shield_dome", "cyclone_funnel", "slash_crescent"})
            self.assertTrue(blueprint["ground_runes"])
            self.assertTrue(blueprint["light_envelopes"])
            for layer in blueprint["layers"]:
                self.assertTrue(math.isfinite(float(layer["hdr_intensity"])))
                self.assertLessEqual(layer["hdr_intensity"], 4.5)
            for light in blueprint["lights"]:
                self.assertFalse(light["fullscreen"])
                self.assertTrue(math.isfinite(float(light["intensity"])))
                self.assertLessEqual(light["intensity"], 4.5)
            for envelope in blueprint["light_envelopes"]:
                for intensity in envelope["intensity"]:
                    self.assertTrue(math.isfinite(float(intensity)))
                    self.assertLessEqual(intensity, 4.5)

    def test_profiles_are_budgeted_and_gradeable(self):
        for name in EXPECTED_NAMES:
            profile = profile_vfx_blueprint(name)
            self.assertGreater(profile.peak_simultaneous_particles, 0)
            self.assertGreater(profile.peak_vertex_count, 0)
            self.assertGreaterEqual(profile.estimated_overdraw_factor, 1.0)
            self.assertGreater(profile.peak_dynamic_lights, 0)
            self.assertLessEqual(profile.serialized_memory_bytes, 4 * 1024 * 1024)
            self.assertIn(profile.performance_grade, {"S", "A", "B", "C"})

    def test_tier_scaling_is_monotonic(self):
        for name in EXPECTED_NAMES:
            profiles = [profile_vfx_blueprint(scale_blueprint_for_tier(name, tier)) for tier in QUALITY_TIERS]
            for low, high in zip(profiles, profiles[1:]):
                self.assertLessEqual(low.peak_simultaneous_particles, high.peak_simultaneous_particles)
                self.assertLessEqual(low.peak_vertex_count, high.peak_vertex_count)
                self.assertLessEqual(low.estimated_overdraw_factor, high.estimated_overdraw_factor)
                self.assertLessEqual(low.peak_dynamic_lights, high.peak_dynamic_lights)

    def test_tier_scaling_preserves_hdr_cap_and_light_budget(self):
        for name in EXPECTED_NAMES:
            for tier in QUALITY_TIERS:
                scaled = scale_blueprint_for_tier(name, tier)
                self.assertTrue(validate_vfx_blueprint(scaled).ok)
                self.assertLessEqual(profile_vfx_blueprint(scaled).peak_dynamic_lights, 4)
                for layer in scaled["layers"]:
                    self.assertLessEqual(layer["hdr_intensity"], 4.5)
                for collection_name in ("lights", "light_envelopes", "dynamic_lights"):
                    for item in scaled[collection_name]:
                        values = item["intensity"]
                        values = values if isinstance(values, list) else [values]
                        self.assertTrue(all(float(value) <= 4.5 for value in values))

    def test_hdr_intensity_above_cap_is_rejected(self):
        for path in (("layers", 0, "hdr_intensity"), ("lights", 0, "intensity"),
                     ("light_envelopes", 0, "intensity")):
            blueprint = get_vfx_blueprint(EXPECTED_NAMES[0])
            collection, index, key = path
            blueprint[collection][index][key] = [0.0, 4.6, 0.0] if collection == "light_envelopes" else 4.6
            result = validate_vfx_blueprint(blueprint)
            self.assertFalse(result.ok)
            self.assertTrue(any(collection in error and "4.5" in error for error in result.errors))

    def test_json_export_round_trip(self):
        for name in EXPECTED_NAMES:
            original = get_vfx_blueprint(name)
            payload = export_vfx_blueprint_json(original)
            restored = import_vfx_blueprint_json(payload)
            self.assertEqual(restored, original)
            self.assertEqual(json.loads(payload), original)

    def test_nan_and_infinity_are_rejected(self):
        blueprint = get_vfx_blueprint(EXPECTED_NAMES[0])
        blueprint["timeline"][0]["weight"] = float("nan")
        self.assertFalse(validate_vfx_blueprint(blueprint).ok)
        with self.assertRaises(ValueError):
            export_vfx_blueprint_json(blueprint)
        with self.assertRaises(ValueError):
            import_vfx_blueprint_json('{"schema_version": 2, "value": NaN}')


if __name__ == "__main__":
    unittest.main(verbosity=2)
