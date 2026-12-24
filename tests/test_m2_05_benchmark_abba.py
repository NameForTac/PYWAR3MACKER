import ctypes
import importlib.util
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parents[1]
UTILS_DIR = STUDIO_ROOT / "tools" / "templates" / "project_base" / "utils"
CROWD_PATH = UTILS_DIR / "crowd_instancing_client.py"
SPATIAL_PATH = UTILS_DIR / "spatial_engine_client.py"
FX_PATH = UTILS_DIR / "modern_fx_client.py"
BENCH_PATH = STUDIO_ROOT / "war3py_studio" / "core" / "benchmark_1000_map.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class Benchmark1000AndCrowdTests(unittest.TestCase):
    def test_crowd_instancing_abi_and_takeover_safety_gate(self):
        mod = _load("crowd_instancing_m205", CROWD_PATH)
        self.assertEqual(ctypes.sizeof(mod.TakeoverPolicy), 16)
        self.assertEqual(ctypes.sizeof(mod.CrowdInstance), 32)
        self.assertEqual(ctypes.sizeof(mod.ProjectileInstance), 32)
        self.assertEqual(ctypes.sizeof(mod.SkinVertex), 56)

        c = mod.CrowdInstancingClient(offline=True)
        # Unregistered archetype MUST be rejected (mirrors C mmr_inst_submit_crowd)
        self.assertEqual(c.submit_crowd(1, [(0, 0, 0, 0, 1, 0, 0xFFFFFFFF, 0)]), 0)
        # Reject short/overlong vat_matrices & out-of-range/65536 indices BEFORE native FFI call
        self.assertFalse(c.register_crowd_archetype(9, bone_count=4, frame_count=8, vat_matrices=[0.0]))
        self.assertFalse(c.register_crowd_archetype(9, bone_count=1, frame_count=1, vat_matrices=[0.0] * 13))
        v3 = [
            mod.SkinVertex(0, 0, 0, 0, 0, 1, 0, 0, (0, 0, 0, 0), (1, 0, 0, 0)),
            mod.SkinVertex(1, 0, 0, 0, 0, 1, 1, 0, (0, 0, 0, 0), (1, 0, 0, 0)),
            mod.SkinVertex(0, 1, 0, 0, 0, 1, 0, 1, (0, 0, 0, 0), (1, 0, 0, 0)),
        ]
        self.assertFalse(c.register_crowd_archetype(9, vertices=v3, indices=[65536, 0, 1], bone_count=1, frame_count=1))
        self.assertFalse(c.register_crowd_archetype(9, vertices=v3, indices=[3, 0, 1], bone_count=1, frame_count=1))
        self.assertTrue(c.register_crowd_archetype(1, bone_count=24, frame_count=64))

        # Takeover safety redline
        c.set_takeover_policy(shadow_consumers_open=1, picking_consumers_open=0, takeover_tier=2, allow_native_short_circuit=True)
        self.assertFalse(c.can_short_circuit_native())
        c.set_takeover_policy(shadow_consumers_open=0, picking_consumers_open=1, takeover_tier=2, allow_native_short_circuit=True)
        self.assertFalse(c.can_short_circuit_native())
        c.set_takeover_policy(shadow_consumers_open=0, picking_consumers_open=0, takeover_tier=2, allow_native_short_circuit=False)
        self.assertFalse(c.can_short_circuit_native())
        c.set_takeover_policy(shadow_consumers_open=0, picking_consumers_open=0, takeover_tier=2, allow_native_short_circuit=True)
        self.assertTrue(c.can_short_circuit_native())

        # VAT vs legacy fallback DrawCall modeling (64 frames quantized to <=16 buckets)
        insts = [(float(i), 0.0, 0.0, 0.0, 1.0, float(i % 64), 0xFFFFFFFF, 0) for i in range(128)]
        self.assertEqual(c.submit_crowd(1, insts), 128)
        self.assertEqual(c.submit_projectiles([(0.0, 0.0, 10.0, 1.0, 0.0, 0.0, 8.0, 0xFFFF00FF)] * 50), 50)
        st_vat = c.get_stats()
        self.assertEqual(set(st_vat.keys()), {
            "vtf_supported", "active_mode", "crowd_instances", "projectile_instances",
            "draw_calls", "chunks_created", "compiled_shaders", "reset_count", "short_circuit_allowed",
        })
        self.assertEqual(st_vat["active_mode"], 1)
        self.assertEqual(st_vat["draw_calls"], 2)

        c.set_force_legacy_fallback(True)
        st_leg = c.get_stats()
        self.assertEqual(st_leg["active_mode"], 2)
        self.assertEqual(st_leg["draw_calls"], 17)  # 16 quantized buckets + 1 projectile batch

        # Reject NaN / bool / float-in-u32 inputs
        with self.assertRaises(ValueError):
            c.submit_crowd(1, [(math.nan, 0, 0, 0, 1, 0, 0, 0)])
        with self.assertRaises(TypeError):
            c.submit_crowd(1.9, [])  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            c.set_force_legacy_fallback(1)  # type: ignore[arg-type]

        for _ in range(5):
            c.reset_match()
        self.assertEqual(c.get_stats()["crowd_instances"], 0)
        self.assertEqual(c.get_stats()["projectile_instances"], 0)

    def test_generate_execute_benchmark_map_and_run_abba_harness(self):
        bench = _load("benchmark_1000_map_m205", BENCH_PATH)
        spatial_mod = _load("spatial_m205", SPATIAL_PATH)
        crowd_mod = _load("crowd_m205", CROWD_PATH)
        fx_mod = _load("fx_m205", FX_PATH)

        with self.assertRaises(ValueError):
            bench.Benchmark1000Spec(cell_size=0.0)
        with self.assertRaises(ValueError):
            bench.Benchmark1000Spec(archetype_count=0)

        with tempfile.TemporaryDirectory() as td:
            out = bench.generate_benchmark_1000_project(Path(td))
            war3map_path = Path(out["war3map_py"])
            manifest = json.loads(Path(out["benchmark_manifest"]).read_text(encoding="utf-8"))
            self.assertIn("project.toml", manifest["files"])
            self.assertIn("src/war3map.py", manifest["files"])

            # ACTUALLY EXECUTE generated war3map.py (HIGH-2)
            gen = _load("generated_war3map_m205", war3map_path)
            sp = spatial_mod.SpatialEngineClient(offline=True)
            cr = crowd_mod.CrowdInstancingClient(offline=True)
            fx = fx_mod.ModernFxClient(offline=True)
            gen.bootstrap_benchmark(sp, cr, fx)
            self.assertEqual(cr.get_stats()["crowd_instances"], 1000)
            self.assertEqual(cr.get_stats()["projectile_instances"], 500)
            self.assertEqual(fx.get_stats()["decals"], 50)
            total_hits = 0
            for _ in range(10):
                hc, _, cstats = gen.run_benchmark_tick(sp, cr, fx)
                total_hits += hc
                self.assertEqual(cstats["projectile_instances"], 500)
            # Monotonic text IDs: active texts must match total hits (no tick-to-tick ID overwrite!)
            self.assertGreater(total_hits, 0)
            self.assertEqual(fx.get_stats()["texts"], total_hits)

        report = bench.run_abba_benchmark(long_run_ticks=150)
        self.assertEqual([p.phase for p in report.phases], ["A1", "B1", "B2", "A2"])
        self.assertTrue(report.checksum_match)
        self.assertTrue(report.dual_peer_zero_desync)
        self.assertTrue(report.long_run_leak_free)
        self.assertLess(report.long_run_mem_growth_kb, 512.0)
        self.assertTrue(report.passed)
        self.assertGreaterEqual(report.speedup_ratio, 5.0)
        self.assertGreaterEqual(report.draw_call_reduction_ratio, 50.0)
        for p in report.phases:
            self.assertGreaterEqual(p.p99_1pct_low_ms, p.p95_frame_ms)
        self.assertTrue(report.to_markdown().startswith("# ABBA Benchmark Report"))
        json.dumps(report.to_dict())


if __name__ == "__main__":
    unittest.main()
