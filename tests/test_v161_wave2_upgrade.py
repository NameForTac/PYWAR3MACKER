"""Wave 2 (v0.4.0 / Studio v1.6.1) regression tests:
- Resident mmr_w3ui preference, dark-gold scrollbar theme flattening, CJK pill width guard
- defense_rpg Wave 2 SpatialEngine v2 + VA-Guard health panel + EngineHealthMonitor
- w3pack --cache-dir probing, backward-compatible --cache fallback, path/flag injection hardening, self-healing retry
- QtRenderProfilerPanel + studio_bridge Wave 1.5/2 & Plan B telemetry (lossless 64-bit sync hash, 2GB non-LAA threshold)
- Wave 2 two-tier Python bindings (Zero-Copy 32B POD Spatial->VAT, Plan B split compare, VaVault, streaming BGM, AVX2 asset loader)
- Packaging/security gates (spec qpdf ban, Fail-Closed Defender, deterministic PYTHONHASHSEED=0 .pyc)
"""
from __future__ import annotations

import ctypes
import importlib.util
import json
import os
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

STUDIO_ROOT = Path(__file__).resolve().parents[1]
TPL_BASE = STUDIO_ROOT / "tools" / "templates" / "project_base"
TPL_DEF = STUDIO_ROOT / "tools" / "templates" / "defense_rpg" / "src"

if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))


def _load_mod(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestWave2TemplateUIAndHealth(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_path = list(sys.path)
        for p in (str(TPL_BASE), str(TPL_DEF)):
            if p not in sys.path:
                sys.path.insert(0, p)

    def tearDown(self) -> None:
        sys.path[:] = self._saved_path

    def test_cjk_pill_width_and_dark_gold_scrollbar_theme_flattening(self) -> None:
        u14 = _load_mod(TPL_BASE / "ui" / "u14_imgui_bridge.py", "test_w2_u14_bridge")
        # 1. CJK pill width estimator guarantees generous margin for CJK titles
        w_narrow = u14.estimate_cjk_pill_width("萌新速通引导")
        self.assertGreaterEqual(w_narrow, 140)
        w_badge = u14.estimate_cjk_pill_width("★ 待选天赋进化 (点击展开)", pad_x=34.0, min_width=256)
        self.assertGreaterEqual(w_badge, 256)

        # 2. set_theme injects dark-gold scrollbar colors AND flattens nested colors for v0.3.0 & v0.4.0 compatibility
        captured = {"removed": [], "cleared": 0, "shutdown": 0}

        class _ResidentMockDll:
            def mmr_engine_get_abi_version(self) -> int:
                return 1

            def w3ui_set_theme_json(self, raw: bytes) -> int:
                captured["payload"] = json.loads(raw.decode("utf-8"))
                return 1

            def w3ui_remove_window(self, wid: bytes) -> None:
                captured["removed"].append(wid.decode("utf-8"))

            def w3ui_clear_textures(self) -> None:
                captured["cleared"] += 1

            def w3ui_shutdown(self) -> None:
                captured["shutdown"] += 1

        bridge = u14.ImGuiOverlayBridge()
        bridge._dll = _ResidentMockDll()
        bridge._inited = True
        self.assertTrue(bridge.is_resident_engine)
        self.assertTrue(bridge.set_telemetry_hud(2))
        self.assertEqual(bridge.get_telemetry_hud(), 2)
        self.assertTrue(bridge.set_telemetry_hotkey(0x7A, 0))
        self.assertEqual(bridge.get_hidpi_stats()["font_px"], 18.0)
        ok = bridge.set_theme({"window_rounding": 0.0, "colors": {"window_bg": "#111318F0"}})
        self.assertTrue(ok)
        payload = captured["payload"]
        self.assertEqual(payload["window_bg"], "#111318F0")
        for sb_key in ("scrollbar_bg", "scrollbar_grab", "scrollbar_grab_hover", "scrollbar_grab_active"):
            self.assertIn(sb_key, payload)
            self.assertIn(sb_key, payload["colors"])
        # W2-ABI-B1: resident v0.3.0 mmr_engine.dll without reset export removes windows & NEVER calls w3ui_shutdown
        bridge.set_window("hud_a", {"visible": True})
        bridge._resident_cdecl_dll = types.SimpleNamespace()  # no mmr_w3ui_reset_match_state
        bridge.shutdown()
        self.assertEqual(captured["shutdown"], 0)
        self.assertEqual(captured["removed"], ["hud_a"])
        self.assertEqual(captured["cleared"], 1)

        # 3. u16_layout_loader expands left_guide_header_pill header_banner width automatically
        u16 = _load_mod(TPL_BASE / "ui" / "u16_layout_loader.py", "test_w2_u16_loader")
        doc = {
            "id": "guide_test",
            "widgets": [
                {
                    "id": "left_guide_panel",
                    "type": "panel",
                    "x": 16,
                    "y": 100,
                    "w": 300,
                    "h": 240,
                    "props": {"title": "引导"},
                },
                {
                    "id": "left_guide_header_pill",
                    "type": "header_banner",
                    "parent_id": "left_guide_panel",
                    "x": 10,
                    "y": 10,
                    "w": 90,  # intentionally too narrow for 6 CJK chars
                    "h": 30,
                    "props": {"left": "萌新速通引导", "right": ""},
                },
            ],
        }
        wins = u16.compile_layout_windows(doc, {})
        all_widgets = [w for _wid, win in wins for w in win.get("widgets", [])]
        pill = next(w for w in all_widgets if w.get("left") == "萌新速通引导")
        self.assertGreaterEqual(pill["w"], 140)

    def test_engine_health_monitor_wave15_wave2_telemetry_and_cleanup(self) -> None:
        from core.m21_diagnostics import EngineHealthMonitor

        mon = EngineHealthMonitor()
        rep = mon.collect()
        for key in (
            "va_guard_level",
            "va_guard_level_name",
            "va_is_laa",
            "low_2gb_free_mb",
            "largest_low_free_mb",
            "va_vault_active_mb",
            "py_arena_high2gb_count",
            "py_arena_active_mb",
            "gpu_vendor",
            "depth_format",
            "takeover_mode",
            "gpu_pass_us_p50",
            "gpu_pass_us_p95",
            "spatial_units",
        ):
            self.assertIn(key, rep, f"missing Wave 1.5/2 key {key} in health_monitor.collect()")
        txt = mon.format_report()
        self.assertIn("VA-Guard:", txt)
        self.assertIn("GPU/Spatial:", txt)
        clean = mon.run_cleanup(clear_gpu=True, trim_working_set=False)
        self.assertIn("va_trim", clean)
        self.assertIn("d3d9_hub", clean["va_trim"])

        from core.m21_diagnostics import DeterministicGcScheduler
        import gc

        sched = DeterministicGcScheduler(gen0_period=20, gen2_period=300)
        sched.enable()
        try:
            self.assertFalse(gc.isenabled())
            sched.on_tick(19)
            sched.on_tick(299)
            self.assertEqual(sched._gen0_runs, 1)
            self.assertEqual(sched._gen2_runs, 1)
        finally:
            sched.reset()
        self.assertTrue(gc.isenabled())

    def test_defense_rpg_wave_spawner_spatial_v2_integration(self) -> None:
        from core.m12_unit import Unit
        from gameplay.wave_spawner import DEFAULT_M1_WAVES, DefenseWaveManager, SanctuaryBase

        base_u = Unit.create(0, "htow", 0.0, -680.0, 270.0)
        base = SanctuaryBase(base_u, max_hp=20000.0)
        mgr = DefenseWaveManager(base=base, waves=DEFAULT_M1_WAVES, player_count=1)
        mgr.start()
        try:
            mob = mgr._spawn_one_mob(DEFAULT_M1_WAVES[0])
            near = mgr.query_mobs_in_radius(mob.x, mob.y, 128.0)
            self.assertIn(mob, near)
            far = mgr.query_mobs_in_radius(mob.x + 5000.0, mob.y + 5000.0, 64.0)
            self.assertEqual(far, [])
            insts = mgr.export_mob_render_instances()
            self.assertIsNotNone(insts)
        finally:
            mgr.stop()
            base_u.remove()


class TestWave2W3PackCacheAndRunner(unittest.TestCase):
    def test_detect_cache_flag_prefers_cache_dir_and_falls_back_to_cache(self) -> None:
        from war3py_studio import runner

        with tempfile.TemporaryDirectory() as td:
            fake_exe = Path(td) / "w3pack.exe"
            fake_exe.write_bytes(b"MZ_FAKE_W2")
            runner._W3PACK_CACHE_FLAG_PROBE.clear()

            # 1. Wave 2 binary advertising --cache-dir
            with mock.patch.object(
                runner.subprocess,
                "run",
                return_value=mock.Mock(stdout="Options:\n  --cache-dir <DIR>\n  --cache <CACHE>\n", stderr=""),
            ):
                self.assertEqual(runner._detect_w3pack_cache_flag(fake_exe), "--cache-dir")

            # 2. Wave 1 binary advertising only --cache
            runner._W3PACK_CACHE_FLAG_PROBE.clear()
            with mock.patch.object(
                runner.subprocess,
                "run",
                return_value=mock.Mock(stdout="Options:\n  --cache <CACHE>\n", stderr=""),
            ):
                self.assertEqual(runner._detect_w3pack_cache_flag(fake_exe), "--cache")

            # 3. Safe cache dir validation blocks flag injection & UNC, anchors relative path to project dir
            self.assertIsNone(runner._validate_safe_cache_dir(Path("--evil")))
            self.assertIsNone(runner._validate_safe_cache_dir(Path(r"\\attacker\share\cache")))
            anchored = runner._validate_safe_cache_dir(Path(".w3pack_cache"), base_dir=Path(td))
            self.assertEqual(anchored, (Path(td) / ".w3pack_cache").resolve())

            # 4. Corrupted cache triggers self-healing wipe & single retry
            src = Path(td) / "map_lni"
            (src / "objects").mkdir(parents=True)
            dst = Path(td) / "out.w3x"
            cdir = Path(td) / ".w3pack_cache"
            cdir.mkdir()
            (cdir / "corrupt.w3cb").write_bytes(b"\xFF\x00BAD")
            calls = []

            def _fake_stream(cmd, cwd=None, on_log=None):
                calls.append(list(cmd))
                return 1 if len(calls) == 1 else 0

            with mock.patch.object(runner, "_detect_w3pack_cache_flag", return_value="--cache-dir"), mock.patch.object(
                runner, "run_process_stream", side_effect=_fake_stream
            ):
                rc = runner._run_w3pack_pack(fake_exe, src, dst, mode="dev", cache_dir=cdir)
            self.assertEqual(rc, 0)
            self.assertEqual(len(calls), 2)
            self.assertIn("--cache-dir", calls[0])
            self.assertFalse((cdir / "corrupt.w3cb").exists())


class TestWave2ProfilerAndBindings(unittest.TestCase):
    def test_qt_render_profiler_panel_wave15_wave2_and_lossless_hash(self) -> None:
        from PySide6.QtWidgets import QApplication
        from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel

        _app = QApplication.instance() or QApplication([])
        panel = QtRenderProfilerPanel()
        seen = []
        panel.telemetry.connect(seen.append)

        # 64-bit hash above 2^53 must survive intact without float truncation
        exact_hash = 0x5F34D252FF991F5B
        panel.update_profiler(
            {
                "va_mb": 1620.0,
                "vram_mb": 210.5,
                "draw_calls": 48,
                "frame_ms": 6.2,
                "fps": 60.0,
                "handles": 1200,
                "audio_voices": 4,
                "gpu_vendor": "NVIDIA",
                "depth_format": "INTZ",
                "takeover_mode": "FULL_SCENE",
                "gpu_pass_us_p50": 410.0,
                "gpu_pass_us_p95": 680.0,
                "evict_managed_count": 2,
                "replaced_shader_draws": 128,
                "short_circuited_draws": 16,
                "hdr_rt_active": True,
                "va_guard_level": 1,
                "va_guard_level_name": "WARN",
                "is_laa": False,  # 2GB non-LAA: 1620 MB > 1536 MB triggers severity=2 (#F87171)
                "low_2gb_free_mb": 340.0,
                "largest_low_free_mb": 144.0,
                "va_vault_active_mb": 36.5,
                "arena_installed": True,
                "arena_high2gb_count": 23,
                "arena_active_mb": 5.5,
                "arena_peak_mb": 8.0,
                "stream_bgm_kb": 177.0,
                "trim_exec_count": 3,
                "sync_checksum": exact_hash,
            }
        )
        txt = panel.metrics.text()
        self.assertIn("GPU帧时 P50/P95 410/680us", txt)
        self.assertIn("PlanB(HDR) 替换128/短路16", txt)
        self.assertIn("VA-Guard L1(WARN) LAA=OFF", txt)
        self.assertIn("VaVault 36.5MB", txt)
        self.assertIn("高2GB Arena 23 (5.5/8.0MB)", txt)
        self.assertIn("流BGM 177KB", txt)
        self.assertIn("Sync 0x5F34D252FF991F5B", txt)
        self.assertEqual(seen[-1]["sync_checksum_hex"], "0x5F34D252FF991F5B")
        self.assertIn("#F87171", panel.metrics.styleSheet())

    def test_wave2_zero_copy_spatial_to_vat_planb_audio_asset_vavault(self) -> None:
        sp_mod = _load_mod(TPL_BASE / "utils" / "spatial_engine_client.py", "test_w2_spatial")
        ci_mod = _load_mod(TPL_BASE / "utils" / "crowd_instancing_client.py", "test_w2_crowd")
        fx_mod = _load_mod(TPL_BASE / "utils" / "modern_fx_client.py", "test_w2_modern_fx")
        au_mod = _load_mod(TPL_BASE / "utils" / "audio_client.py", "test_w2_audio")
        as_mod = _load_mod(TPL_BASE / "utils" / "asset_loader_client.py", "test_w2_asset")
        va_mod = _load_mod(TPL_BASE / "utils" / "va_guard_client.py", "test_w2_va")
        ev_mod = _load_mod(TPL_BASE / "utils" / "env_compat_client.py", "test_w2_env")

        # 1. Zero-Copy Spatial -> VAT 32B POD round-trip + archetype filter + Plan B short-circuit zone
        sp = sp_mod.SpatialEngineClient(offline=True)
        kin = sp_mod.alloc_kinematics_buffer(2)
        kin[0].entity_id = 1
        kin[0].pos_x_q16 = 100 << 16
        kin[0].scale_q16 = 1 << 16
        kin[0].archetype_id = 7
        kin[1].entity_id = 2
        kin[1].pos_x_q16 = 200 << 16
        kin[1].scale_q16 = 1 << 16
        kin[1].archetype_id = 9
        sp.step_units_kinematics_batch(kin, None)

        buf32 = bytearray(32 * 4)
        n_all = sp.export_render_instances_32b(buf32, archetype_filter=0xFFFFFFFF)
        self.assertEqual(n_all, 2)
        n_arch7 = sp.export_render_instances_32b(buf32, archetype_filter=7)
        self.assertEqual(n_arch7, 1)

        ci = ci_mod.CrowdInstancingClient(offline=True)
        ci.register_crowd_archetype(7)
        submitted = ci.submit_crowd_raw32(7, buf32, n_arch7)
        self.assertEqual(submitted, 1)
        self.assertTrue(ci.register_short_circuit_zone(1, 100.0, 0.0, 0.0, 256.0))
        ci.clear_short_circuit_zones()
        self.assertEqual(ci.submit_projectiles([(0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 0xFFFFFFFF)] * 2500), 2500)
        self.assertTrue(ci.unregister_crowd_archetype(7))

        # 2. Plan B split compare, perf telemetry & pipeline stats + exact 388B D3D9GpuProfile / 40B D3D9GpuTiming & FxPointLight
        self.assertEqual(ctypes.sizeof(fx_mod.D3D9GpuProfile), 388)
        self.assertEqual(ctypes.sizeof(fx_mod.D3D9GpuTiming), 40)
        fx = fx_mod.ModernFxClient(offline=True)
        self.assertTrue(fx.set_takeover_mode(fx_mod.MMR_D3D9_TAKEOVER_FULL_SCENE))
        self.assertTrue(fx.set_split_compare(0.5))
        self.assertFalse(fx.set_split_compare(1.5))
        self.assertFalse(fx.set_split_compare(float("nan")))
        pstats = fx.get_pipeline_stats()
        self.assertEqual(pstats["hdr_rt_active"], 1)
        self.assertAlmostEqual(pstats["split_compare_x"], 0.5, places=3)
        self.assertIn("gpu_pass_us_p95", fx.get_perf_telemetry())

        adv_mod = _load_mod(TPL_BASE / "utils" / "advanced_lighting_client.py", "test_w2_adv_light")
        self.assertEqual(ctypes.sizeof(adv_mod.FxPointLight), 40)
        self.assertEqual(adv_mod.MMR_FX_MAX_POINT_LIGHTS, 64)
        adv = adv_mod.AdvancedLightingClient(offline=True)
        pl = adv_mod.FxPointLight(1, 100.0, 200.0, 50.0, 320.0, 1.0, 0.55, 0.25, 2.5, 0)
        self.assertTrue(adv.set_point_light(pl))
        self.assertAlmostEqual(adv.point_lights[1].intensity, 2.5, places=3)
        self.assertTrue(adv.remove_point_light(0))
        self.assertEqual(len(adv.point_lights), 0)

        # 2b. Wave 2 @261..@262 VAT frame & .glb one-step bake validation
        self.assertTrue(ci.bake_vat_from_frames(88, [0.0] * 24, 3, [0, 1, 2], [0.0] * 18, 2, 1.0))
        self.assertTrue(ci.bake_glb_vat_archetype(89, b"glTF" + b"\x00" * 32, max_frames=30))
        self.assertFalse(ci.bake_glb_vat_archetype(90, b"BAD!" + b"\x00" * 32))

        # 3. Audio Wave 2 streaming BGM + 3D config/pos
        ac = au_mod.AudioClient(force_mock=True)
        self.assertEqual(ac.set_3d_config(au_mod.MMR_AUDIO_ROLLOFF_INVERSE, 1.5, 0.85), 0)
        self.assertEqual(ac.set_voice_position(1, 10.0, 20.0, 0.0), 0)
        self.assertEqual(ac.set_voice_position(0, 10.0, 20.0, 0.0), -1)
        diag = ac.get_diag()
        self.assertEqual(diag["spatial_rolloff_model"], au_mod.MMR_AUDIO_ROLLOFF_INVERSE)
        self.assertIn("streaming_bgm_resident_bytes", diag)

        # 4. AssetLoader Wave 2 40B AssetAsyncReq + alpha_bleed_rgba32 + SIMD tier
        self.assertEqual(ctypes.sizeof(as_mod.AssetAsyncReq), 40)
        al = as_mod.AssetLoaderClient(offline=True)
        al.set_simd_override(as_mod.MMR_ASSET_SIMD_FORCE_SCALAR)
        self.assertEqual(al.get_simd_tier(), 0)
        al.set_simd_override(as_mod.MMR_ASSET_SIMD_FORCE_SSE2)
        self.assertEqual(al.get_simd_tier(), 1)
        px = bytearray([200, 100, 50, 255, 0, 0, 0, 0])
        self.assertTrue(al.alpha_bleed_rgba32(px, 2, 1))
        self.assertEqual(list(px[4:8]), [200, 100, 50, 0])
        self.assertFalse(al.async_is_running())
        al.async_reset_match()

        # 5. VaVault 64-bit generation handle + EnvCompat 12 anchors + v0.3.0 3-export live + stub groups
        vc = va_mod.VaGuardClient(offline=True)
        h_match = vc.vault_put(b"wave2_match_blob", va_mod.MMR_VA_VAULT_MATCH)
        h_pers = vc.vault_put(b"wave2_pers_blob", va_mod.MMR_VA_VAULT_PERSISTENT)
        self.assertEqual(vc.vault_get_size(h_match), 16)
        self.assertEqual(vc.vault_read(h_match, 6, 5), b"match")
        vs = vc.get_vault_stats()
        self.assertEqual(vs["active_mapped_views"], 0)
        self.assertEqual(vs["active_handles"], 2)
        vc.reset_match()
        self.assertEqual(vc.vault_get_size(h_match), 0)
        self.assertEqual(vc.vault_read(h_pers), b"wave2_pers_blob")
        self.assertTrue(vc.vault_free(h_pers))
        self.assertFalse(vc.vault_free(h_pers))
        ev_off = ev_mod.EnvCompatClient(offline=True)
        ev_off._offline_flags = ev_mod.MMR_ENV_KK_PLATFORM
        self.assertEqual(ev_off.get_env_compat()["anchor_total"], 12)
        dd = ev_off.get_deep_diag()
        self.assertIn("coexistence_tier", dd)
        self.assertEqual(dd["recommended_kk_compat_mode"], ev_mod.KK_COMPAT_KK_COEXIST)
        ev_live = ev_mod.EnvCompatClient(offline=True)
        ev_live._dll = types.SimpleNamespace(
            mmr_env_detect=lambda: ev_mod.MMR_ENV_WAR3_127A_VERIFIED,
            mmr_env_get_flags=lambda: ev_mod.MMR_ENV_WAR3_127A_VERIFIED,
            mmr_env_get_compat_json=lambda buf, cap: 0,
            mmr_env_get_deep_diag_json=lambda buf, cap: 0,
        )
        ev_live._bind_exports()
        self.assertTrue(ev_live._live_env)
        self.assertTrue(ev_live.is_war3_127a_verified())
        self.assertIsNotNone(getattr(ev_live, "_mmr_env_get_deep_diag_json", None))
        from war3py_studio.core.sdk_stub_enhancer import classify_group

        self.assertEqual(classify_group("mmr_va_vault_put"), "VaVault")
        self.assertEqual(classify_group("mmr_mdx_cull_and_lod_batch"), "MdxAlgo")
        self.assertEqual(classify_group("mmr_vfx_spawn_asset"), "VfxSystem")

    def test_packaging_and_deterministic_pyc_security_gates(self) -> None:
        from war3py_studio.core.mpak_builder import _compile_sources

        spec_txt = (STUDIO_ROOT / "PY作图小助手.spec").read_text(encoding="utf-8")
        self.assertIn('"qpdf"', spec_txt)
        self.assertIn('"qt6virtualkeyboard"', spec_txt)

        bp_txt = (STUDIO_ROOT / "build_portable.ps1").read_text(encoding="utf-8")
        self.assertIn("AllowSkipDefender", bp_txt)
        self.assertIn("Fail-Closed", bp_txt)
        # PowerShell 5.1 footgun guard: never combine Get-ChildItem -LiteralPath with -Include
        for line in bp_txt.splitlines():
            s = line.lstrip()
            if s.startswith("#"):
                continue
            if "-LiteralPath" in s and "Get-ChildItem" in s:
                self.assertNotIn("-Include", s, f"PS5.1 -LiteralPath + -Include footgun: {line}")

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "det.py"
            src.write_text("S = {'alpha', 'beta', 'gamma', 'delta'}\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"PYTHONHASHSEED": "random"}):
                b1 = _compile_sources({"det.py": src}, 0, None)["det.py"]
                b2 = _compile_sources({"det.py": src}, 0, None)["det.py"]
            self.assertEqual(b1, b2)
            # Frozen PyInstaller EXE must compile in-process when target_python=None (never spawn PY作图小助手.exe -c)
            with mock.patch.object(sys, "frozen", True, create=True), mock.patch(
                "war3py_studio.core.mpak_builder.subprocess.run", side_effect=AssertionError("must not spawn frozen exe")
            ):
                bf = _compile_sources({"det.py": src}, 0, None)["det.py"]
            self.assertTrue(len(bf) > 16)

        # W2-RT09-B7: zero ASLR id(obj) fallback keys in combat sync containers
        import re

        for fname in ("c07_skill.py", "c08_caster.py", "c10_inventory.py", "c11_loot.py", "c13_mover.py"):
            src_txt = (TPL_BASE / "combat" / fname).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\bid\(", src_txt), f"ASLR id() fallback remains in {fname}")


if __name__ == "__main__":
    unittest.main()
