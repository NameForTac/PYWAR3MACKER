import ctypes
import importlib.util
import math
import random
import time
import unittest
from pathlib import Path

MOD_PATH = Path(__file__).resolve().parents[1] / "tools" / "templates" / "project_base" / "utils" / "spatial_engine_client.py"


def _load_mod():
    spec = importlib.util.spec_from_file_location("spatial_engine_client_m201", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SpatialEngineClientTests(unittest.TestCase):
    def test_ctypes_abi_sizes_match_c_header(self):
        mod = _load_mod()
        self.assertEqual(ctypes.sizeof(mod.Unit), 32)
        self.assertEqual(ctypes.sizeof(mod.Projectile), 72)
        self.assertEqual(ctypes.sizeof(mod.HitEvent), 24)
        self.assertEqual(ctypes.sizeof(mod.SpatialStats), 40)

    def test_config_validation_bulk_sync_and_pierce_over_16(self):
        mod = _load_mod()
        with self.assertRaises(ValueError):
            mod.SpatialEngineClient(offline=True, cell_size=0.0)
        with self.assertRaises(ValueError):
            mod.SpatialEngineClient(offline=True, min_x=100.0, max_x=100.0)
        with self.assertRaises(ValueError):
            mod.SpatialEngineClient(offline=True, max_units=mod.MAX_UNITS + 1)

        c = mod.SpatialEngineClient(offline=True)
        # Reject out-of-range uint32 or bool handles
        self.assertFalse(c.upsert_unit(True, 0.0, 0.0))
        self.assertFalse(c.upsert_unit(0, 0.0, 0.0))
        self.assertFalse(c.upsert_unit(0x1_0000_0000, 0.0, 0.0))
        self.assertTrue(c.bulk_sync_units([{"handle_id": 10, "x": 1.0, "y": 2.0, "radius": 5.0}]))
        # Transactional duplicate rejection preserves previous unit 10
        self.assertFalse(c.bulk_sync_units([{"handle_id": 99, "x": 0.0, "y": 0.0}, {"handle_id": 99, "x": 1.0, "y": 1.0}]))
        self.assertEqual(c.query_circle_sync(1.0, 2.0, 10.0), [10])
        c.rebuild_grid()
        self.assertEqual(c.query_cone_sync(1.0, 2.0, 50.0, 1e9, 1.5), [10])

        # Pierce=30 across 32 units over 20 ticks -> zero double-hit!
        c.reset_match()
        line = [{"handle_id": 2000 + i, "x": float(i * 2), "y": 0.0, "radius": 20.0, "team_mask": 2} for i in range(32)]
        self.assertTrue(c.bulk_sync_units(line))
        self.assertTrue(c.spawn_projectile(id=1, owner_handle=999, x=0.0, y=0.0, vx=20.0, vy=0.0, radius=150.0, lifetime=2.0, team_mask=1, pierce_left=30))
        counts = {}
        for _ in range(20):
            self.assertTrue(c.bulk_sync_units(line))
            for ev in c.step_projectiles(0.01):
                counts[ev.unit_handle] = counts.get(ev.unit_handle, 0) + 1
        self.assertEqual(len(counts), 31)
        self.assertTrue(all(v == 1 for v in counts.values()))
        c.shutdown()
        self.assertFalse(c.upsert_unit(55, 0.0, 0.0))

    def test_scrambled_insertion_determinism_and_pierce_dedup(self):
        mod = _load_mod()
        rng = random.Random(20261224)
        units = [(1000 + i, rng.uniform(-2000, 2000), rng.uniform(-2000, 2000), 32.0, (i & 1) + 1) for i in range(400)]
        projs = [
            dict(
                id=5000 + i, owner_handle=1000 + (i % 40), x=rng.uniform(-1800, 1800), y=rng.uniform(-1800, 1800),
                vx=rng.uniform(-400, 400), vy=rng.uniform(-400, 400), radius=36.0, lifetime=1.5,
                team_mask=(i & 1) + 1, pierce_left=i % 3,
            )
            for i in range(150)
        ]

        a = mod.SpatialEngineClient(offline=True)
        b = mod.SpatialEngineClient(offline=True)
        for u in units:
            self.assertTrue(a.upsert_unit(u[0], u[1], u[2], radius=u[3], team_mask=u[4]))
        for u in reversed(units):
            self.assertTrue(b.upsert_unit(u[0], u[1], u[2], radius=u[3], team_mask=u[4]))
        for p in projs:
            self.assertTrue(a.spawn_projectile(**p))
        for p in reversed(projs):
            self.assertTrue(b.spawn_projectile(**p))

        self.assertEqual(a.query_circle_sync(0.0, 0.0, 800.0), b.query_circle_sync(0.0, 0.0, 800.0))
        self.assertEqual(a.query_rect_sync(-500.0, -500.0, 500.0, 500.0), b.query_rect_sync(-500.0, -500.0, 500.0, 500.0))
        self.assertEqual(a.query_cone_sync(0.0, 0.0, 900.0, 0.5, 1.2), b.query_cone_sync(0.0, 0.0, 900.0, 0.5, 1.2))

        hits_a, hits_b = 0, 0
        for _ in range(30):
            hits_a += len(a.step_projectiles(0.01))
            hits_b += len(b.step_projectiles(0.01))
        self.assertEqual(hits_a, hits_b)
        self.assertEqual(a.get_sync_checksum(), b.get_sync_checksum())

    def test_local_readonly_invariance_memoryview_and_backend_binding(self):
        mod = _load_mod()
        class DummyBackend:
            pass
        be = DummyBackend()
        c = mod.bind_to_backend(be, offline=True)
        self.assertIs(be.spatial_engine, c)
        self.assertFalse(c.upsert_unit(1, math.nan, 0.0))
        self.assertTrue(c.upsert_unit(10, 5.0, 5.0, radius=10.0))
        ck0 = c.get_sync_checksum()
        st0 = c.get_stats()
        for _ in range(50):
            self.assertEqual(c.query_local_readonly(5.0, 5.0, 20.0), [10])
            self.assertEqual(c.pick_nearest_local(5.0, 5.0), 10)
        self.assertEqual(c.get_sync_checksum(), ck0)
        self.assertEqual(c.get_stats(), st0)

        mv = c.get_unit_memoryview()
        self.assertEqual(len(mv), 4096 * 32)
        mv[0] = 0x5A
        self.assertEqual(c.get_unit_memoryview()[0], 0x5A)
        self.assertEqual(c.get_pycapsule_address(), 0)
        self.assertIsNone(c.get_pycapsule())

    def test_spatial_grid_speedup_vs_naive_1000x500(self):
        mod = _load_mod()
        rng = random.Random(42)
        c = mod.SpatialEngineClient(offline=True, cell_size=128.0)
        raw_units = []
        for i in range(1000):
            ux, uy = rng.uniform(-4000, 4000), rng.uniform(-4000, 4000)
            c.upsert_unit(1000 + i, ux, uy, radius=24.0, team_mask=2)
            raw_units.append((1000 + i, ux, uy, 24.0))
        c.query_circle_sync(0.0, 0.0, 10.0)
        queries = [(rng.uniform(-3800, 3800), rng.uniform(-3800, 3800), 32.0) for _ in range(500)]

        t0 = time.perf_counter()
        grid_hits = [c.query_circle_sync(qx, qy, qr) for qx, qy, qr in queries]
        t1 = time.perf_counter()
        naive_hits = []
        for qx, qy, qr in queries:
            h = [uid for uid, ux, uy, ur in raw_units if (ux - qx) ** 2 + (uy - qy) ** 2 <= (qr + ur) ** 2]
            h.sort()
            naive_hits.append(h)
        t2 = time.perf_counter()

        self.assertEqual(grid_hits, naive_hits)
        speedup = (t2 - t1) / max(t1 - t0, 1e-9)
        self.assertGreater(speedup, 10.0, f"expected >10x speedup, got {speedup:.2f}x")


if __name__ == "__main__":
    unittest.main()
