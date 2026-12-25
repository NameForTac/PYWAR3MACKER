"""Comprehensive regression tests for v1.6.0 SDK upgrade, Stage 2 bindings, and ADR/QA hardening."""
from __future__ import annotations

import ctypes
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parents[1]
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

PROJECT_BASE = STUDIO_ROOT / "tools" / "templates" / "project_base"


def _load_mod(rel_path: str, name: str):
    path = PROJECT_BASE / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestModernFxAndD3D9Takeover(unittest.TestCase):
    def test_render_instance_abi_alignment_and_takeover_modes(self) -> None:
        fx_mod = _load_mod("utils/modern_fx_client.py", "test_v160_modern_fx")
        sp_mod = _load_mod("utils/spatial_engine_client.py", "test_v160_spatial_align")
        cr_mod = _load_mod("utils/crowd_instancing_client.py", "test_v160_crowd_align")

        # ADR-08: 32-byte RenderInstance exact cross-module alignment (+24 team_color_abgr, +28 flags)
        for cls in (fx_mod.D3D9RenderInstance, sp_mod.RenderInstance, cr_mod.CrowdInstance):
            self.assertEqual(ctypes.sizeof(cls), 32)
            self.assertEqual(cls.team_color_abgr.offset, 24)
            self.assertEqual(cls.flags.offset, 28)

        # CrowdInstancingClient v2 optional unregister_crowd_archetype parity
        cc = cr_mod.CrowdInstancingClient(offline=True)
        self.assertTrue(cc.register_crowd_archetype(7))
        self.assertTrue(cc.unregister_crowd_archetype(7))
        self.assertFalse(cc.unregister_crowd_archetype(7))

        c = fx_mod.ModernFxClient(offline=True)
        self.assertFalse(c.is_native)
        self.assertFalse(c.has_d3d9_hub)
        self.assertEqual(c.get_takeover_mode(), 0)

        for mode in (0, 1, 2):
            self.assertTrue(c.set_takeover_mode(mode))
            self.assertEqual(c.get_takeover_mode(), mode)
            prof = c.get_gpu_profile()
            self.assertEqual(prof["takeover_mode"], mode)
            self.assertIn("vendor", prof)
            self.assertIn("selected_depth_format", prof)

        # Reject invalid modes & booleans
        for bad in (-1, 3, 99, True, False, "bad"):
            self.assertFalse(c.set_takeover_mode(bad))
        self.assertEqual(c.get_takeover_mode(), 2)

        # reset_match restores mode to PASSTHROUGH (0)
        c.reset_match()
        self.assertEqual(c.get_takeover_mode(), 0)

    def test_two_tier_v1_and_v2_d3d9_hub_binding(self) -> None:
        fx_mod = _load_mod("utils/modern_fx_client.py", "test_v160_modern_fx_bind")

        class _V1OnlyDll:
            def __init__(self) -> None:
                for name in (
                    "mmr_fx_init", "mmr_fx_install_127a", "mmr_fx_add_decal", "mmr_fx_remove_decal",
                    "mmr_fx_add_text", "mmr_fx_step_texts", "mmr_fx_set_bar", "mmr_fx_remove_bar",
                    "mmr_fx_step_bars", "mmr_fx_bind_shader", "mmr_fx_set_shader_effect",
                    "mmr_fx_remove_shader", "mmr_fx_set_param", "mmr_fx_get_param",
                    "mmr_fx_get_stats_json", "mmr_fx_reset_match",
                ):
                    setattr(self, name, lambda *a, **kw: 1)

        c1 = fx_mod.ModernFxClient(offline=True)
        c1._dll = _V1OnlyDll()
        c1._bind_exports()
        self.assertTrue(c1.is_native)
        self.assertFalse(c1.has_d3d9_hub)
        self.assertTrue(c1.set_takeover_mode(1))
        self.assertEqual(c1.get_takeover_mode(), 1)
        self.assertEqual(c1.get_gpu_profile()["vendor"], "SOFTWARE")

        class _V2HubDll(_V1OnlyDll):
            def __init__(self) -> None:
                super().__init__()
                self.mode = 1
                self.hub_resets = 0

                def _get_prof(buf, cap):
                    payload = json.dumps({"vendor": "AMD", "selected_depth_format": "INTZ", "is_d3d9ex": 1}).encode("utf-8")
                    buf.value = payload
                    return len(payload)

                def _set_mode(m):
                    self.mode = int(m)
                    return 1

                def _get_mode():
                    return self.mode

                def _hub_reset():
                    self.hub_resets += 1
                    self.mode = 0

                self.mmr_d3d9_get_gpu_profile_json = _get_prof
                self.mmr_d3d9_set_takeover_mode = _set_mode
                self.mmr_d3d9_get_takeover_mode = _get_mode
                self.mmr_d3d9_hub_reset_match = _hub_reset

        c2 = fx_mod.ModernFxClient(offline=True)
        c2._dll = _V2HubDll()
        c2._bind_exports()
        self.assertTrue(c2.is_native)
        self.assertTrue(c2.has_d3d9_hub)
        self.assertEqual(c2.get_gpu_profile()["vendor"], "AMD")
        self.assertTrue(c2.set_takeover_mode(2))
        self.assertEqual(c2.get_takeover_mode(), 2)
        c2.reset_match()
        self.assertEqual(c2._dll.hub_resets, 1)
        self.assertEqual(c2.get_takeover_mode(), 0)


class TestEnvCompatClient(unittest.TestCase):
    def test_env_compat_offline_and_kk_modes(self) -> None:
        env_mod = _load_mod("utils/env_compat_client.py", "test_v160_env_compat")
        c = env_mod.EnvCompatClient(offline=True)
        self.assertFalse(c.is_native)
        self.assertEqual(c.get_kk_compat_mode(), env_mod.KK_COMPAT_AUTO)
        self.assertFalse(c.is_kk_coexist_effective())
        self.assertFalse(c.should_defer_to_kk("DzFrameShow"))

        # Valid mode transitions (0=AUTO, 1=FORCE_STANDALONE, 2=KK_COEXIST)
        self.assertTrue(c.set_kk_compat_mode(env_mod.KK_COMPAT_KK_COEXIST))
        self.assertEqual(c.get_kk_compat_mode(), env_mod.KK_COMPAT_KK_COEXIST)
        self.assertTrue(c.is_kk_coexist_effective())
        self.assertTrue(c.should_defer_to_kk("DzFrameShow"))

        self.assertTrue(c.set_kk_compat_mode(env_mod.KK_COMPAT_FORCE_STANDALONE))
        self.assertFalse(c.is_kk_coexist_effective())
        self.assertFalse(c.should_defer_to_kk("DzFrameShow"))

        for bad in (-1, 3, True, False, "auto"):
            self.assertFalse(c.set_kk_compat_mode(bad))

        compat = c.get_env_compat()
        self.assertIn("war3_127a_verified", compat)
        self.assertIn("kk_platform", compat)
        self.assertIn("safe_rva_hooks", compat)
        self.assertEqual(c.get_kk_compat_mode(), env_mod.KK_COMPAT_FORCE_STANDALONE)


class TestSpatialEngineV2ZeroCopy(unittest.TestCase):
    def test_v2_ctypes_struct_sizes_match_c_header(self) -> None:
        mod = _load_mod("utils/spatial_engine_client.py", "test_v160_spatial_sizes")
        self.assertEqual(ctypes.sizeof(mod.UnitKinematics), 64)
        self.assertEqual(ctypes.sizeof(mod.KinematicsParams), 40)
        self.assertEqual(ctypes.sizeof(mod.RadiusQuery), 24)
        self.assertEqual(ctypes.sizeof(mod.RadiusHit), 16)
        self.assertEqual(ctypes.sizeof(mod.ProjBatch), 72)
        self.assertEqual(ctypes.sizeof(mod.ProjHitQ16), 24)
        self.assertEqual(ctypes.sizeof(mod.RenderInstance), 32)
        self.assertEqual(ctypes.sizeof(mod.SpatialPerfStats), 96)

    def test_live_memoryview_casts_to_canonical_unsigned_byte_format_B(self) -> None:
        """Regression test for #86 (sim-lab-4) / ADR-10: 32-bit Py3.14 '<B' write NotImplementedError."""
        mod = _load_mod("utils/spatial_engine_client.py", "test_v160_spatial_mv")
        backing = (ctypes.c_ubyte * 128)()
        addr = ctypes.addressof(backing)

        c = mod.SpatialEngineClient(offline=True)
        c._live = True

        def _fake_get_buf(out_ptr, out_stride, out_cap):
            out_ptr._obj.value = addr
            out_stride._obj.value = 32
            out_cap._obj.value = 4
            return 1

        c._mmr_spatial_get_unit_buffer = _fake_get_buf
        mv = c.get_unit_memoryview()
        self.assertEqual(mv.format, "B")
        self.assertFalse(mv.readonly)
        self.assertEqual(len(mv), 128)
        mv[0] = 0x5A
        mv[127] = 0xA5
        self.assertEqual(backing[0], 0x5A)
        self.assertEqual(backing[127], 0xA5)

    def test_v2_kinematics_determinism_symmetric_separation_and_duplicate_id_rejection(self) -> None:
        mod = _load_mod("utils/spatial_engine_client.py", "test_v160_spatial_kin")
        q16 = mod.to_q16
        params = mod.KinematicsParams(
            dt_q16=q16(0.05),
            separation_weight_q16=q16(0.5),
            max_push_q16=q16(32.0),
            min_x_q16=q16(-4096.0),
            max_x_q16=q16(4096.0),
            min_y_q16=q16(-4096.0),
            max_y_q16=q16(4096.0),
            anim_rate_q16=q16(1.0),
            flags=mod.KIN_FLAG_SEPARATION | mod.KIN_FLAG_CLAMP_BOUNDS,
            reserved=0,
        )

        # 1. Newton's 3rd law symmetric separation: net center-of-mass stays 0
        c = mod.SpatialEngineClient(offline=True)
        buf = mod.alloc_kinematics_buffer(2)
        buf[0].entity_id, buf[0].x_q16, buf[0].y_q16, buf[0].radius_q16, buf[0].scale_q16 = 10, q16(-5.0), 0, q16(20.0), q16(1.0)
        buf[1].entity_id, buf[1].x_q16, buf[1].y_q16, buf[1].radius_q16, buf[1].scale_q16 = 20, q16(5.0), 0, q16(20.0), q16(1.0)
        cnt, h1 = c.step_units_kinematics_batch(buf, params)
        self.assertEqual(cnt, 2)
        self.assertGreater(h1, 0)
        self.assertLess(buf[0].x_q16, q16(-5.0))
        self.assertGreater(buf[1].x_q16, q16(5.0))
        self.assertEqual(buf[0].x_q16 + buf[1].x_q16, 0)

        # 2. Scrambled order determinism (forward vs reversed input yields bit-identical state_hash)
        a = mod.SpatialEngineClient(offline=True)
        b = mod.SpatialEngineClient(offline=True)
        ba = mod.alloc_kinematics_buffer(16)
        bb = mod.alloc_kinematics_buffer(16)
        for i in range(16):
            for dst, idx in ((ba[i], i), (bb[15 - i], i)):
                dst.entity_id = 100 + idx
                dst.x_q16 = q16((idx % 4) * 18.0 - 27.0)
                dst.y_q16 = q16((idx // 4) * 18.0 - 27.0)
                dst.vx_q16 = q16((idx - 8) * 10.0)
                dst.vy_q16 = q16((4 - idx) * 8.0)
                dst.radius_q16 = q16(16.0)
                dst.scale_q16 = q16(1.0)
                dst.team_mask = (idx & 1) + 1
                dst.color_abgr = 0xFF00FF00
        for _ in range(5):
            ca, ha = a.step_units_kinematics_batch(ba, params)
            cb, hb = b.step_units_kinematics_batch(bb, params)
            self.assertEqual((ca, ha), (cb, hb))

        # 3. Duplicate entity_id must be rejected cleanly
        dup = mod.alloc_kinematics_buffer(2)
        dup[0].entity_id = 777
        dup[1].entity_id = 777
        self.assertEqual(a.step_units_kinematics_batch(dup, params), (0, 0))

    def test_v2_radius_batch_swept_projectiles_and_readonly_render_export(self) -> None:
        mod = _load_mod("utils/spatial_engine_client.py", "test_v160_spatial_batch")
        q16 = mod.to_q16
        c = mod.SpatialEngineClient(offline=True)
        u_buf = mod.alloc_kinematics_buffer(3)
        u_buf[0].entity_id, u_buf[0].x_q16, u_buf[0].y_q16, u_buf[0].radius_q16, u_buf[0].team_mask = 30, q16(500.0), 0, q16(20.0), 2
        u_buf[1].entity_id, u_buf[1].x_q16, u_buf[1].y_q16, u_buf[1].radius_q16, u_buf[1].team_mask = 10, q16(100.0), 0, q16(20.0), 1
        u_buf[2].entity_id, u_buf[2].x_q16, u_buf[2].y_q16, u_buf[2].radius_q16, u_buf[2].team_mask = 20, q16(120.0), 0, q16(20.0), 2
        cnt, _ = c.step_units_kinematics_batch(u_buf, mod.KinematicsParams(dt_q16=0))
        self.assertEqual(cnt, 3)

        # Radius batch: both unpacked list and zero-copy in-place RadiusHit buffer
        q_buf = mod.alloc_radius_query_buffer(2)
        q_buf[0].x_q16, q_buf[0].y_q16, q_buf[0].radius_q16, q_buf[0].team_mask = q16(110.0), 0, q16(50.0), 0
        q_buf[1].x_q16, q_buf[1].y_q16, q_buf[1].radius_q16, q_buf[1].team_mask, q_buf[1].exclude_entity = q16(110.0), 0, q16(50.0), 2, 0
        hits_list = c.query_radius_batch(q_buf)
        self.assertEqual([(q, e) for q, e, _ in hits_list], [(0, 10), (0, 20), (1, 20)])

        out_rhits = mod.alloc_radius_hit_buffer(16)
        hit_n = c.query_radius_batch(q_buf, out_hits=out_rhits)
        self.assertEqual(hit_n, 3)
        self.assertEqual((out_rhits[0].query_idx, out_rhits[0].entity_id), (0, 10))
        self.assertEqual((out_rhits[2].query_idx, out_rhits[2].entity_id), (1, 20))

        # High-speed swept-segment projectile collision: travels x=0 -> x=1000 in 1 tick through unit 30 @ x=500!
        p_buf = mod.alloc_projectile_batch_buffer(2)
        # Projectile 1: non-homing fast arrow (target_id set but PROJ_FLAG_HOMING NOT set -> flies straight)
        p_buf[0].proj_id, p_buf[0].owner_id, p_buf[0].target_id = 1, 999, 10
        p_buf[0].x_q16, p_buf[0].y_q16, p_buf[0].vx_q16 = 0, 0, q16(1000.0)
        p_buf[0].radius_q16, p_buf[0].speed_q16, p_buf[0].lifetime_q16 = q16(8.0), q16(1000.0), q16(5.0)
        p_buf[0].team_mask, p_buf[0].pierce_left, p_buf[0].flags = 1, 0, mod.PROJ_FLAG_ACTIVE
        # Projectile 2: homing projectile (PROJ_FLAG_HOMING set + target_id=30 -> turns toward x=500, y=0)
        p_buf[1].proj_id, p_buf[1].owner_id, p_buf[1].target_id = 2, 999, 30
        p_buf[1].x_q16, p_buf[1].y_q16, p_buf[1].vx_q16, p_buf[1].vy_q16 = q16(500.0), q16(400.0), q16(100.0), 0
        p_buf[1].radius_q16, p_buf[1].speed_q16, p_buf[1].lifetime_q16 = q16(8.0), q16(200.0), q16(5.0)
        p_buf[1].team_mask, p_buf[1].pierce_left, p_buf[1].flags = 1, 0, mod.PROJ_FLAG_ACTIVE | mod.PROJ_FLAG_HOMING

        phits, phash = c.step_projectiles_batch(p_buf, q16(1.0))
        self.assertGreater(phash, 0)
        # Projectile 1 MUST hit unit 20 (team 2 @ x=120) or unit 30 (team 2 @ x=500) along segment without tunneling!
        hit_pairs = [(h[0], h[1]) for h in phits]
        self.assertIn((1, 20), hit_pairs)
        # Projectile 2 MUST have homed downward toward target 30 (vy < 0)
        self.assertLess(p_buf[1].vy_q16, 0)

        # Strictly read-only render export invariance
        ck_before = c.get_sync_checksum()
        st_before = c.get_perf_stats()["state_hash"]
        out_inst = mod.alloc_render_instance_buffer(8)
        for _ in range(20):
            exp_n = c.export_render_instances(out_inst)
            self.assertEqual(exp_n, 3)
            mv, mv_n, mv_stride = c.get_render_instance_memoryview()
            self.assertTrue(mv.readonly)
            self.assertEqual(mv.format, "B")
            self.assertEqual((mv_n, mv_stride), (3, 32))
            with self.assertRaises(TypeError):
                mv[0] = 1
        self.assertEqual(c.get_sync_checksum(), ck_before)
        self.assertEqual(c.get_perf_stats()["state_hash"], st_before)
        self.assertAlmostEqual(out_inst[0].x, 100.0, places=3)  # sorted by entity_id: 10, 20, 30
        self.assertAlmostEqual(out_inst[2].x, 500.0, places=3)

        # SIMD mode & perf stats
        self.assertFalse(c.set_simd_mode(False))
        self.assertFalse(c.get_simd_mode())
        self.assertTrue(c.set_simd_mode(True))
        self.assertEqual(c.get_perf_stats()["simd_enabled"], 1)


class TestSyncDiagV2AndDesyncDiagnoser(unittest.TestCase):
    def test_fpu_guard_render_thread_isolation_and_stats_ex(self) -> None:
        mod = _load_mod("utils/sync_diag_client.py", "test_v160_sync_diag")
        self.assertEqual(ctypes.sizeof(mod.FpuGuard), 24)
        self.assertEqual(ctypes.sizeof(mod.SyncDiagStatsV1), 32)
        self.assertEqual(ctypes.sizeof(mod.SyncDiagStatsEx), 56)

        c = mod.SyncDiagClient(offline=True)
        self.assertTrue(c.begin_frame(1, 42))
        c.simulate_fpu_drift(fpu_cw=0x007F, mxcsr=0x9F80)
        with c.det_tick_scope() as g:
            self.assertEqual(g.valid, 1)
            self.assertEqual(g.drift_flags, mod.MMR_SYNC_FPU_DRIFT_X87_CW | mod.MMR_SYNC_FPU_DRIFT_MXCSR)
            self.assertEqual(g.active_fpu_cw, mod.MMR_SYNC_X87_CW_CANONICAL)
            self.assertEqual(g.active_mxcsr, mod.MMR_SYNC_MXCSR_CANONICAL)
        self.assertEqual(c.get_stats()["fpu_drift_count"], 1)

        # TLS render-phase isolation
        self.assertTrue(c.assert_sim_thread("normal_write"))
        c.set_render_thread_phase(True)
        other_thread_flag = []
        t = threading.Thread(target=lambda: other_thread_flag.append(c.is_render_thread_phase()))
        t.start()
        t.join()
        self.assertEqual(other_thread_flag, [False])
        self.assertFalse(c.assert_sim_thread("illegal_render_write"))
        c.set_render_thread_phase(False)
        self.assertTrue(c.end_frame(1, 2) > 0)

        ex = c.get_stats_ex()
        self.assertEqual(ex.fpu_drift_count, 1)
        self.assertEqual(ex.render_mutation_violations, 1)
        self.assertEqual(ex.root_cause, mod.MMR_SYNC_CAUSE_RENDER_THREAD_MUTATION)

        c.reset_match()
        self.assertEqual(c.get_stats_ex().fpu_drift_count, 0)
        self.assertEqual(c.get_stats_ex().render_mutation_violations, 0)

    def test_desync_diagnoser_fpu_drift_and_render_thread_mutation(self) -> None:
        from war3py_studio.core.desync_diagnoser import diagnose_desync_snapshots

        # 1. Active FPU_CW_DRIFT classification & Chinese summary
        snap_a = {
            "fpu_cw": 0x027F,
            "mxcsr": 0x1F80,
            "fpu_drift_count": 0,
            "render_mutation_violations": 0,
            "frames": [
                {"tick": 10, "rng_calls": 1, "rng_hash64": 100, "spatial_checksum64": 200, "game_checksum32": 300, "combined_hash64": 1000, "fpu_cw": 0x027F, "mxcsr": 0x1F80},
                {"tick": 11, "rng_calls": 1, "rng_hash64": 100, "spatial_checksum64": 201, "game_checksum32": 300, "combined_hash64": 1001, "fpu_cw": 0x007F, "mxcsr": 0x9F80, "fpu_drift_count": 1},
            ],
        }
        snap_b = {
            "fpu_cw": 0x027F,
            "mxcsr": 0x1F80,
            "fpu_drift_count": 0,
            "render_mutation_violations": 0,
            "frames": [
                {"tick": 10, "rng_calls": 1, "rng_hash64": 100, "spatial_checksum64": 200, "game_checksum32": 300, "combined_hash64": 1000, "fpu_cw": 0x027F, "mxcsr": 0x1F80},
                {"tick": 11, "rng_calls": 1, "rng_hash64": 100, "spatial_checksum64": 200, "game_checksum32": 300, "combined_hash64": 1002, "fpu_cw": 0x027F, "mxcsr": 0x1F80, "fpu_drift_count": 0},
            ],
        }
        rep_fpu = diagnose_desync_snapshots(snap_a, snap_b)
        self.assertTrue(rep_fpu.diverged)
        self.assertEqual(rep_fpu.first_diverged_tick, 11)
        self.assertEqual(rep_fpu.root_cause_category, "FPU_CW_DRIFT")
        md_fpu = rep_fpu.to_markdown()
        self.assertIn("FPU", md_fpu)
        self.assertIn("MXCSR", md_fpu)

        # 2. RENDER_THREAD_MUTATION takes top priority over FPU_CW_DRIFT and RNG desync
        snap_r = {
            "render_mutation_violations": 2,
            "diag_events": [{"tick": 11, "cause": "RENDER_THREAD_MUTATION", "op": "upsert_unit"}],
            "frames": [
                {"tick": 10, "rng_calls": 1, "rng_hash64": 100, "combined_hash64": 1000},
                {"tick": 11, "rng_calls": 9, "rng_hash64": 999, "combined_hash64": 9999, "fpu_cw": 0x007F, "render_mutation_violations": 1},
            ],
        }
        rep_ren = diagnose_desync_snapshots(snap_r, snap_b)
        self.assertTrue(rep_ren.diverged)
        self.assertEqual(rep_ren.root_cause_category, "RENDER_THREAD_MUTATION")
        self.assertIn("渲染线程", rep_ren.to_markdown())

        # 3. Malformed diag_events rejected
        with self.assertRaises(ValueError):
            diagnose_desync_snapshots({"frames": [], "diag_events": ["not-a-dict"]}, {"frames": []})


class TestAudioAssetAndQAHardening(unittest.TestCase):
    def test_audio_diag_and_asset_format_negotiation(self) -> None:
        aud_mod = _load_mod("utils/audio_client.py", "test_v160_audio")
        c_aud = aud_mod.AudioClient(force_mock=True)
        diag = c_aud.get_diag()
        self.assertIn("backend", diag)
        self.assertIn("ring_drops", diag)
        self.assertIn("device_lost", diag)

        ast_mod = _load_mod("utils/asset_loader_client.py", "test_v160_asset")
        c_ast = ast_mod.AssetLoaderClient(offline=True)
        self.assertEqual(
            c_ast.select_gpu_format(ast_mod.MMR_GPU_VENDOR_AMD, ast_mod.MMR_GPU_CAP_DXT5, ast_mod.MMR_GPU_FMT_DXT5),
            ast_mod.MMR_GPU_FMT_DXT5,
        )
        self.assertEqual(
            c_ast.select_gpu_format(ast_mod.MMR_GPU_VENDOR_MSFT, ast_mod.MMR_GPU_CAP_FORCE_SW_DECODE, ast_mod.MMR_GPU_FMT_DXT5),
            ast_mod.MMR_GPU_FMT_A8R8G8B8,
        )
        st = c_ast.get_perf_stats()
        self.assertIn("format_negotiations", st)
        self.assertEqual(st["format_negotiations"], 2)
        c_ast.reset_perf_stats()
        self.assertEqual(c_ast.get_perf_stats()["format_negotiations"], 0)

    def test_resident_imgui_shutdown_uses_reset_match_state(self) -> None:
        ui_mod = _load_mod("ui/u14_imgui_bridge.py", "test_v160_u14_bridge")
        bridge = ui_mod.ImGuiOverlayBridge()

        class _ResidentEngineDll:
            def __init__(self) -> None:
                self.reset_calls = 0
                self.shutdown_calls = 0

            def mmr_engine_get_abi_version(self) -> int:
                return 1

            def w3ui_reset_match_state(self) -> None:
                self.reset_calls += 1

            def w3ui_shutdown(self) -> None:
                self.shutdown_calls += 1

        dll = _ResidentEngineDll()
        bridge._dll = dll
        bridge._inited = True
        bridge.shutdown()
        self.assertEqual(dll.reset_calls, 1)
        self.assertEqual(dll.shutdown_calls, 0)

    def test_app_updater_abi_range_and_kk_platform_and_runner_guards(self) -> None:
        from war3py_studio.app_updater import check_sdk_package_update
        from war3py_studio.blank_map import generate_blank_python_map
        from war3py_studio.project_meta import load_project_meta, save_project_meta
        from war3py_studio.runner import _build_release_war3map_py, _read_project_mpak_compression

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. app_updater ABI range check (abi_version=2, min_studio_abi=1 compatible with expected_abi=1)
            mpath = root / "sdk_index.json"
            mpath.write_text(json.dumps({
                "sdk_version": "0.3.0",
                "abi_version": 2,
                "min_studio_abi": 1,
                "archive_url": "pkg.zip",
                "archive_sha256": "a" * 64,
            }), encoding="utf-8")
            spec = check_sdk_package_update(mpath.as_uri(), expected_abi=1)
            self.assertEqual(spec.abi_version, 2)

            mpath.write_text(json.dumps({
                "sdk_version": "0.4.0",
                "abi_version": 2,
                "min_studio_abi": 2,
                "archive_url": "pkg.zip",
                "archive_sha256": "a" * 64,
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                check_sdk_package_update(mpath.as_uri(), expected_abi=1)

            # 2. kk_platform blank map omits hostless callback & mmr_boot.tga
            lni_kk = root / "kk_map_lni"
            generate_blank_python_map(
                lni_kk,
                "KKTest",
                root,
                runtime_assets_dir=STUDIO_ROOT / "tools" / "runtime_sdk" / "bin",
                target_platform="kk_platform",
            )
            self.assertFalse((lni_kk / "map" / "callback").exists())
            self.assertFalse((lni_kk / "resource" / "mmr_boot.tga").exists())
            jass_txt = (lni_kk / "map" / "war3map.j").read_text(encoding="utf-8")
            self.assertNotIn('"callback"', jass_txt)
            self.assertNotIn('"tiara.ai"', jass_txt)

            # 3. project_meta preserves unknown [map] keys & _read_project_mpak_compression reads [map]
            proj = root / "proj"
            proj.mkdir()
            (proj / "project.toml").write_text('[map]\nreal_name = "Test"\nmpak_compression = "zstd"\ncustom_flag = 123\n', encoding="utf-8")
            self.assertEqual(_read_project_mpak_compression(proj), "zstd")
            meta = load_project_meta(proj)
            save_project_meta(proj, meta)
            saved_txt = (proj / "project.toml").read_text(encoding="utf-8")
            self.assertIn('mpak_compression = "zstd"', saved_txt)
            self.assertIn("custom_flag = 123", saved_txt)

        # 4. Release war3map.py hardening markers
        rel = _build_release_war3map_py("DemoMap", "1.0.001")
        self.assertIn("_war3py_mpak_finder", rel)
        self.assertIn("_mmr_importer", rel)
        self.assertIn("MAGIC_NUMBER", rel)
        self.assertIn("overlapping MPAK payload spans", rel)
        self.assertIn("unused_data", rel)

    def test_project_base_desync_fixes(self) -> None:
        if str(PROJECT_BASE) not in sys.path:
            sys.path.insert(0, str(PROJECT_BASE))
        from core.m03_game_object import GameObject
        from core.m04_object_manager import ObjectManager
        from core.m19_feedback import AudioManager

        # 1. DS-H2: ObjectManager.all_of() returns strictly ascending handle_id order
        ObjectManager.clear()
        for hid in (300, 100, 200):
            ObjectManager.register(GameObject(hid))
        ids = [o.get_id() for o in ObjectManager.all_of(GameObject)]
        self.assertEqual(ids, [100, 200, 300])
        ObjectManager.clear()

        # 2. DS-M1: AudioManager._now_ms() never mixes host uptime at t=0
        am = AudioManager()
        self.assertEqual(am._now_ms(), 0)

        # 3. ABI-C3: Storm 1.27a fallback ordinals must be 288 / 279 / 280 (never legacy 162 / 171 / 192)
        for rel_cam in (
            STUDIO_ROOT / "tools" / "templates" / "project_base" / "ui" / "u14_mdx_camera.py",
            STUDIO_ROOT / "examples" / "blueprint_arena_minigame" / "src" / "ui" / "u14_mdx_camera.py",
        ):
            src = rel_cam.read_text(encoding="utf-8")
            self.assertIn('"?FileExists@SFile@@SGHPBD@Z", 288', src)
            self.assertIn('"?LoadFile@SFile@@SGKPBDPAPAXPAKKPAUSOVERLAPPED@@@Z", 279', src)
            self.assertIn('"?Unload@SFile@@SGHPAX@Z", 280', src)

        # 4. F5: Q16.16 negative velocity truncates symmetrically toward zero
        sp_mod = _load_mod("utils/spatial_engine_client.py", "test_v160_spatial_trunc")
        self.assertEqual(sp_mod._q16_mul_trunc(-1, 1), 0)
        self.assertEqual(sp_mod._q16_mul_trunc(1, 1), 0)
        self.assertEqual(sp_mod._q16_mul_trunc(-sp_mod.Q16_ONE - 1, sp_mod.Q16_ONE // 2), -(sp_mod.Q16_ONE // 2))

    def test_rt_stu_security_hardening_gates(self) -> None:
        import zipfile
        from war3py_studio.app_updater import check_sdk_package_update
        from war3py_studio.core.mmr_importer import _extract_atomic_bytes_once
        from war3py_studio.core.runtime_sdk_manifest import validate_runtime_sdk_manifest
        from war3py_studio.object_editor.store import parse_lni_ini
        from war3py_studio.obfuscation_plugin import load_release_obfuscation_plugin
        from war3py_studio.ui_designer.schema import import_ui_bundle_zip

        # 1. PY作图小助手.spec strips GPLv3 VirtualKeyboard & disables UPX
        spec_txt = (STUDIO_ROOT / "PY作图小助手.spec").read_text(encoding="utf-8")
        self.assertIn("upx=False", spec_txt)
        self.assertIn("qt6virtualkeyboard", spec_txt)
        self.assertTrue((STUDIO_ROOT / "THIRD_PARTY_NOTICES.md").is_file())

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 2. runtime_sdk_manifest rejects non-dict entries and empty artifacts when require_binaries=True
            bad_m = root / "bad_manifest.json"
            bad_m.write_text(json.dumps({"schema_version": 1, "abi_version": 1, "min_studio_abi": 1, "artifacts": ["bad"]}), encoding="utf-8")
            self.assertFalse(validate_runtime_sdk_manifest(bad_m).ok)
            empty_m = root / "empty_manifest.json"
            empty_m.write_text(json.dumps({"schema_version": 1, "abi_version": 1, "min_studio_abi": 1, "artifacts": []}), encoding="utf-8")
            self.assertFalse(validate_runtime_sdk_manifest(empty_m, require_binaries=True).ok)

            # 3. app_updater rejects SDK downgrade & escaping local archive_url
            idx = root / "sdk_index.json"
            idx.write_text(json.dumps({
                "sdk_version": "0.2.0", "abi_version": 1, "min_studio_abi": 1,
                "archive_url": "pkg.zip", "archive_sha256": "a" * 64,
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "downgrade"):
                check_sdk_package_update(idx.as_uri(), current_sdk_version="0.3.0")
            idx.write_text(json.dumps({
                "sdk_version": "0.3.0", "abi_version": 1, "min_studio_abi": 1,
                "archive_url": "../outside.zip", "archive_sha256": "a" * 64,
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "escapes"):
                check_sdk_package_update(idx.as_uri())

            # 4. obfuscation_plugin blocks implicit auto-run & path escape outside project_dir
            proj = root / "proj"
            proj.mkdir()
            (proj / "obfuscate_plugin.py").write_text("X = 1\n", encoding="utf-8")
            self.assertIsNone(load_release_obfuscation_plugin(proj))
            (root / "evil_plugin.py").write_text("X = 1\n", encoding="utf-8")
            (proj / "project.toml").write_text('[release.obfuscation]\nplugin = "../evil_plugin.py"\n', encoding="utf-8")
            self.assertIsNone(load_release_obfuscation_plugin(proj))

            # 5. import_ui_bundle_zip defaults import_views=False & blocks symlinks and .exe assets
            zpath = root / "bundle.w3ui.zip"
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("src/gameplay/ui/view_x.py", "print('x')\n")
                zf.writestr("assets/ui/bad.exe", b"MZ")
                zf.writestr("assets/ui/ok.png", b"\x89PNG\r\n\x1a\n")
            imp = import_ui_bundle_zip(proj, zpath)
            self.assertEqual(imp["view_count"], 0)
            self.assertEqual(imp["asset_count"], 1)
            self.assertFalse((proj / "assets" / "ui" / "bad.exe").exists())

            # 6. mmr_importer _extract_atomic_bytes_once detects same-size tampered .pyd via SHA-256
            pyd_dst = root / "cache" / "mod.pyd"
            _extract_atomic_bytes_once(pyd_dst, b"AAAA")
            pyd_dst.write_bytes(b"BBBB")  # same size, tampered content
            _extract_atomic_bytes_once(pyd_dst, b"AAAA")
            self.assertEqual(pyd_dst.read_bytes(), b"AAAA")

        # 7. object_editor.store parse_lni_ini handles braces inside quoted strings safely
        parsed = parse_lni_ini('[hfoo]\nUbertip = {\n"deals {100} damage",\n"bonus {200}",\n}\nName = "Footman"\n')
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].fields["Name"], '"Footman"')

        # 8. Wave 1.5 VaGuardClient offline parity & sdk_stub_enhancer VAGuard/PyHost/ImGui prefix coverage
        va_mod = _load_mod("utils/va_guard_client.py", "test_v160_va_guard")
        vc = va_mod.VaGuardClient(offline=True)
        self.assertEqual(vc.get_level(), va_mod.MMR_VA_LEVEL_NORMAL)
        self.assertEqual(vc.tick_fast(), va_mod.MMR_VA_LEVEL_NORMAL)
        trim_res = vc.request_trim(va_mod.MMR_VA_LEVEL_HIGH)
        self.assertEqual(vc.get_level(), va_mod.MMR_VA_LEVEL_HIGH)
        self.assertIn("d3d9_hub", trim_res)
        st_va = vc.get_stats()
        self.assertEqual(st_va["level_name"], "HIGH")
        self.assertEqual(st_va["trim_dispatch_count"], 1)
        py_mem = vc.get_py_mem_stats()
        self.assertIn("arena_high2gb_count", py_mem)
        self.assertIn("trim_exec_count", py_mem)
        self.assertEqual(vc.get_evict_managed_count(), 0)
        vc.reset_match()
        self.assertEqual(vc.get_level(), va_mod.MMR_VA_LEVEL_NORMAL)

        from war3py_studio.core.sdk_stub_enhancer import classify_group
        self.assertEqual(classify_group("mmr_va_guard_get_stats_json"), "VAGuard")
        self.assertEqual(classify_group("mmr_py_host_trim_memory"), "PyHost")
        self.assertEqual(classify_group("mmr_w3ui_trim_memory"), "ImGui")
        self.assertEqual(classify_group("mmr_inst_unregister_crowd_archetype"), "Instancing")
        self.assertEqual(classify_group("mmr_inline_hook_get_chained_install_count"), "InlineHook")
        self.assertEqual(classify_group("mmr_inline_hook_get_non_lifo_bypass_count"), "InlineHook")
        self.assertEqual(classify_group("mmr_vfx_spawn_asset"), "VfxSystem")

    def test_vfx_system_client_and_mmrfx_sample_assets(self) -> None:
        vfx_mod = _load_mod("utils/vfx_system_client.py", "test_v160_vfx_system")

        # 1. Exact x86-32 POD struct sizes locked against mmr_vfx_system.h
        self.assertEqual(ctypes.sizeof(vfx_mod.VfxEmitterDesc), 140)
        self.assertEqual(ctypes.sizeof(vfx_mod.VfxRibbonDesc), 52)
        self.assertEqual(ctypes.sizeof(vfx_mod.VfxBeamDesc), 76)

        # 2. All 3 built-in composite .mmrfx showcase assets exist, validate & spawn cleanly
        client = vfx_mod.VfxSystemClient(offline=True)
        for sample_name in ("fireball_explosion.mmrfx", "chain_lightning.mmrfx", "blade_slash_trail.mmrfx"):
            sample_path = PROJECT_BASE / "assets" / "vfx" / sample_name
            self.assertTrue(sample_path.is_file(), f"missing sample asset: {sample_path}")
            doc = json.loads(sample_path.read_text(encoding="utf-8"))
            self.assertTrue(doc.get("name"))
            self.assertGreater(float(doc.get("duration", 0.0)), 0.0)
            self.assertGreaterEqual(len(doc.get("layers", [])), 3)
            aid = client.load_builtin_sample(sample_name)
            self.assertGreater(aid, 0)
            iid = client.spawn_asset(aid, 100.0, 200.0, 32.0, yaw=0.5, scale=1.0)
            self.assertGreater(iid, 0)

        # 3. Emitter, Blade-Arc Ribbon, Fractal Lightning Beam, Effekseer SKFE/EFKE & Fuzz guard
        eid = client.spawn_emitter(vfx_mod.make_emitter_desc((10.0, 20.0, 30.0), initial_burst=24))
        self.assertGreater(eid, 0)
        rid = client.create_ribbon(vfx_mod.make_ribbon_desc(mode=vfx_mod.MMR_VFX_RIBBON_BLADE_ARC))
        self.assertGreater(rid, 0)
        self.assertTrue(client.push_ribbon_blade(rid, 0.0, 0.0, 40.0, 80.0, 0.0, 60.0))
        bid = client.spawn_beam(vfx_mod.make_beam_desc((0.0, 0.0, 50.0), (300.0, 0.0, 50.0)))
        self.assertGreater(bid, 0)
        efk_id = client.load_asset_memory("test_efk", b"SKFE\x00\x00\x00\x00")
        self.assertGreater(efk_id, 0)
        self.assertEqual(client.load_asset_memory("bad_traversal", b'{"layers":[{"type":"emitter","texture":"../evil.png"}]}'), 0)
        self.assertEqual(client.load_asset_memory("bad_json", b"{not_json"), 0)

        st = client.get_stats()
        self.assertTrue(st["render_only_isolated"])
        self.assertEqual(st["loaded_mmrfx_assets"], 3)
        self.assertEqual(st["loaded_efk_assets"], 1)
        self.assertEqual(st["active_emitters"], 1)
        self.assertEqual(st["active_ribbons"], 1)
        self.assertEqual(st["active_beams"], 1)
        self.assertGreater(client.trim_memory(vfx_mod.MMR_VFX_PRESSURE_L3), 0)
        self.assertTrue(client.stop_emitter(eid))
        self.assertTrue(client.destroy_ribbon(rid))
        self.assertTrue(client.stop_beam(bid))
        self.assertTrue(client.unload_asset(efk_id))
        client.clear_all()
        self.assertEqual(client.get_stats()["active_asset_instances"], 0)

        # 4. All 13 @268..@280 exports bind natively when present on CDLL mock
        import types

        live = vfx_mod.VfxSystemClient(offline=True)
        live._dll = types.SimpleNamespace(
            mmr_vfx_spawn_emitter=lambda p: 11,
            mmr_vfx_stop_emitter=lambda i: 1,
            mmr_vfx_ribbon_create=lambda p: 22,
            mmr_vfx_ribbon_push_sample=lambda i, ax, ay, az, bx, by, bz, w: 1,
            mmr_vfx_ribbon_destroy=lambda i: 1,
            mmr_vfx_spawn_beam=lambda p: 33,
            mmr_vfx_stop_beam=lambda i: 1,
            mmr_vfx_load_asset_memory=lambda t, b, n: 44,
            mmr_vfx_unload_asset=lambda i: 1,
            mmr_vfx_spawn_asset=lambda i, x, y, z, yaw, s: 55,
            mmr_vfx_trim_memory=lambda lvl: 128,
            mmr_vfx_get_stats_json=lambda buf, cap: 0,
            mmr_vfx_clear_all=lambda: None,
        )
        live._bind_exports()
        self.assertTrue(live.is_native)
        self.assertEqual(live.spawn_emitter(vfx_mod.make_emitter_desc()), 11)
        self.assertEqual(live.create_ribbon(vfx_mod.make_ribbon_desc()), 22)
        self.assertEqual(live.spawn_beam(vfx_mod.make_beam_desc()), 33)
        self.assertEqual(live.trim_memory(2), 128)


if __name__ == "__main__":
    unittest.main()
