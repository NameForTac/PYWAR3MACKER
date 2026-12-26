import json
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


class UltimatePackTests(unittest.TestCase):
    def test_all_eight_blueprints_have_required_schema(self):
        self.assertEqual(tuple(list_vfx_blueprints()), EXPECTED_NAMES)
        self.assertEqual(set(ULTIMATE_BLUEPRINTS), set(EXPECTED_NAMES))
        for name in EXPECTED_NAMES:
            blueprint = get_vfx_blueprint(name)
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
