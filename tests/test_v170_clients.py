"""Unit tests for W16 Studio v0.5.0 4 clients and sdk_stub_enhancer."""
from __future__ import annotations

import ctypes
import math
from pathlib import Path
import sys
import unittest

_STUDIO_ROOT = Path(__file__).resolve().parent.parent
_UTILS_DIR = _STUDIO_ROOT / "tools" / "templates" / "project_base" / "utils"
_CORE_DIR = _STUDIO_ROOT / "war3py_studio" / "core"

for _p in (str(_UTILS_DIR), str(_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import advanced_lighting_client as adv  # noqa: E402
import crowd_instancing_client as crowd  # noqa: E402
import modern_fx_client as mfx  # noqa: E402
import sdk_stub_enhancer as stubs  # noqa: E402
import vfx_system_client as vfx  # noqa: E402


class TestStructSizes(unittest.TestCase):
    def test_vfx_struct_sizes_and_fields(self) -> None:
        self.assertEqual(ctypes.sizeof(vfx.MmrVfxEmitterExt), 116)
        self.assertEqual(ctypes.sizeof(vfx.MmrVfxChainLightningDesc), 92)
        self.assertEqual(ctypes.sizeof(vfx.MmrVfxRingDesc), 96)
        self.assertEqual(
            [f[0] for f in vfx.MmrVfxEmitterExt._fields_],
            [
                "struct_size", "emitter_id", "render_mode", "emit_shape",
                "shape_radius", "shape_inner_radius", "stretch_scale",
                "curl_strength", "curl_freq", "attractor_pos",
                "attractor_strength", "bounce_restitution", "bounce_enable",
                "dissolve_tex_id", "dissolve_edge_color", "dissolve_edge_width",
                "uv_scroll_u", "uv_scroll_v", "polar_enable",
                "distortion_strength", "light_enable", "light_radius",
                "light_intensity", "light_color_rgba", "sub_emitter_asset_id",
                "sub_trigger_flags", "wrap_mode",
            ],
        )
        self.assertEqual(
            [f[0] for f in vfx.MmrVfxChainLightningDesc._fields_],
            [
                "struct_size", "blend_mode", "tex_id", "color_core", "color_glow",
                "points_xyz", "point_count", "width", "taper_end", "duration",
                "jitter_amp", "jitter_hz", "ghost_fade_sec", "curve_bend",
                "uv_scroll_speed", "hdr_intensity", "segments_per_hop",
                "branch_count", "impact_spark_count", "light_enable",
                "light_radius", "light_intensity", "reserved",
            ],
        )
        self.assertEqual(
            [f[0] for f in vfx.MmrVfxRingDesc._fields_],
            [
                "struct_size", "pos", "normal", "inner_r_start", "inner_r_end",
                "outer_r_start", "outer_r_end", "duration", "segments",
                "color_start", "color_end", "tex_id", "dissolve_tex_id",
                "blend_mode", "uv_scroll_u", "uv_scroll_v", "hdr_intensity",
                "distortion_strength", "dissolve_edge_width", "flags",
            ],
        )

    def test_modern_fx_and_adv_struct_sizes_and_fields(self) -> None:
        self.assertEqual(ctypes.sizeof(mfx.MmrFxV050RenderConfig), 68)
        self.assertEqual(ctypes.sizeof(mfx.MmrFxDecalStyle), 32)
        self.assertEqual(ctypes.sizeof(adv.MmrFxV050RenderConfig), 68)
        self.assertEqual(ctypes.sizeof(adv.MmrFxDecalStyle), 32)
        self.assertIs(adv.MmrFxV050RenderConfig, mfx.MmrFxV050RenderConfig)
        self.assertIs(adv.MmrFxDecalStyle, mfx.MmrFxDecalStyle)
        self.assertEqual(
            [f[0] for f in mfx.MmrFxV050RenderConfig._fields_],
            [
                "struct_size", "bloom_levels", "bloom_radius", "bloom_karis_enable",
                "ssao_enable", "ssao_strength", "ssao_radius", "ssao_bias",
                "cas_sharpness", "lut_preset", "lut_strength",
                "water_enhance_enable", "terrain_2stage_enable",
                "height_fog_enable", "height_fog_base_z", "height_fog_density",
                "distortion_enable",
            ],
        )
        self.assertEqual(
            [f[0] for f in mfx.MmrFxDecalStyle._fields_],
            [
                "id", "tex_id", "soft_edge", "pulse_speed", "pulse_amp",
                "uv_rotate_speed", "hdr_glow", "flags",
            ],
        )

    def test_crowd_instancing_struct_sizes_and_fields(self) -> None:
        self.assertEqual(ctypes.sizeof(crowd.MmrInstMaterialDesc), 48)
        self.assertEqual(ctypes.sizeof(crowd.MmrInstAnimClipDesc), 20)
        self.assertEqual(ctypes.sizeof(crowd.MmrInstProjStyle), 28)
        self.assertEqual(ctypes.sizeof(crowd.MmrInstScSignature), 24)
        self.assertEqual(
            [f[0] for f in crowd.MmrInstMaterialDesc._fields_],
            [
                "struct_size", "archetype_id", "diffuse_tex_id", "normal_tex_id",
                "emissive_tex_id", "team_mask_mode", "roughness", "metallic",
                "rim_strength", "hdr_emissive_gain", "contact_shadow_radius",
                "flags",
            ],
        )
        self.assertEqual(
            [f[0] for f in crowd.MmrInstAnimClipDesc._fields_],
            ["clip_id", "start_frame", "frame_count", "fps", "loop_flags"],
        )
        self.assertEqual(
            [f[0] for f in crowd.MmrInstProjStyle._fields_],
            [
                "tex_id", "blend_mode", "flipbook_cols", "flipbook_rows",
                "stretch_factor", "hdr_intensity", "flags",
            ],
        )
        self.assertEqual(
            [f[0] for f in crowd.MmrInstScSignature._fields_],
            ["sig_id", "min_verts", "max_verts", "min_prims", "max_prims", "flags"],
        )


class TestVfxSystemClientV050(unittest.TestCase):
    def test_offline_mock_round_trip(self) -> None:
        client = vfx.VfxSystemClient(offline=True)
        self.assertFalse(client.is_native)

        tex_rgba = bytes([255, 128, 64, 255] * 4)
        tex_id = client.register_texture_memory("spark", tex_rgba, 2, 2)
        self.assertGreater(tex_id, 0)
        tex_png = client.register_texture("png_tex", b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
        self.assertGreater(tex_png, 0)

        em_desc = vfx.make_emitter_desc(pos=(10.0, 20.0, 30.0), tex_id=tex_id)
        em_ext = vfx.make_emitter_ext(
            emit_shape=1,
            shape_radius=12.0,
            curl_strength=5.0,
            light_enable=True,
        )
        eid = client.spawn_emitter_ext(em_desc, em_ext)
        self.assertGreater(eid, 0)
        self.assertTrue(client.emitter_set_transform(eid, 50.0, 60.0, 70.0, yaw=1.0, scale=1.5))
        self.assertTrue(client.set_emitter_transform(eid, 55.0, 65.0, 75.0, yaw=0.5, scale=1.2))
        self.assertTrue(client.emitter_burst(eid, 16))
        self.assertEqual(
            client.spawn_particles(eid, [(1.0, 2.0, 3.0), (4.0, 5.0, 6.0)], [(0.0, 0.0, 10.0), (0.0, 0.0, 20.0)]),
            2,
        )
        self.assertTrue(client.emitter_set_ext(eid, em_ext))
        self.assertTrue(client.set_emitter_ext(eid, em_ext))

        rid = client.create_ribbon(vfx.make_ribbon_desc())
        self.assertGreater(rid, 0)
        self.assertTrue(client.ribbon_push_point(rid, 1.0, 2.0, 3.0, 12.0))
        self.assertTrue(client.push_ribbon_point(rid, 2.0, 3.0, 4.0, 10.0))
        self.assertTrue(client.ribbon_push_blade(rid, 0.0, 0.0, 0.0, 0.0, 0.0, 40.0))
        self.assertTrue(client.push_ribbon_blade(rid, 1.0, 0.0, 0.0, 1.0, 0.0, 40.0))

        bid = client.spawn_beam(vfx.make_beam_desc())
        self.assertGreater(bid, 0)
        self.assertTrue(client.beam_update_endpoints(bid, (1.0, 2.0, 3.0), (100.0, 200.0, 50.0)))
        self.assertTrue(client.set_beam_endpoints(bid, (2.0, 3.0, 4.0), (100.0, 200.0, 50.0)))
        self.assertTrue(client.beam_set_bezier(bid, [(0.0, 0.0, 0.0), (50.0, 0.0, 40.0), (100.0, 0.0, 0.0)]))

        bez_id = client.spawn_beam_bezier(vfx.make_beam_desc(), [(0.0, 0.0, 0.0), (50.0, 0.0, 80.0), (100.0, 0.0, 0.0)])
        self.assertGreater(bez_id, 0)

        chain_id = client.spawn_chain_lightning(
            vfx.make_chain_lightning_desc(),
            [(0.0, 0.0, 10.0), (100.0, 20.0, 10.0), (200.0, -10.0, 10.0)],
        )
        self.assertGreater(chain_id, 0)
        pre_chain = vfx.make_chain_lightning_desc()
        pre_chain.point_count = 2
        if ctypes.sizeof(ctypes.c_void_p) == 4:
            pts_arr = (ctypes.c_float * 6)(0.0, 0.0, 0.0, 100.0, 0.0, 0.0)
            pre_chain.points_xyz = pts_arr
        else:
            pre_chain.points_xyz = 1
        self.assertGreater(client.spawn_chain_lightning(pre_chain), 0)

        ring_id = client.spawn_ring(vfx.make_ring_desc())
        self.assertGreater(ring_id, 0)

        asset_id = client.load_asset_memory("test_fx", b'{"layers": [{"texture": "glow.blp"}]}')
        self.assertGreater(asset_id, 0)
        inst_id = client.spawn_asset(asset_id, 10.0, 20.0, 0.0)
        self.assertGreater(inst_id, 0)

        self.assertTrue(client.set_terrain_height_enabled(True, 4.0))
        self.assertTrue(client.set_terrain_config(True, 2.0))
        self.assertTrue(client.set_auto_light_enabled(True, 1.5, 1.25))
        self.assertTrue(client.set_auto_light_config(True, 1.5, 1.25))
        self.assertTrue(client.set_distortion_enabled(True, 2.0))
        self.assertTrue(client.set_distortion_config(True, 2.0))

        stats = client.get_stats()
        self.assertEqual(stats["active_emitters"], 1)
        self.assertEqual(stats["active_ribbons"], 1)
        self.assertEqual(stats["active_beams"], 2)
        self.assertEqual(stats["active_rings"], 1)
        self.assertEqual(stats["active_chain_lightnings"], 2)
        self.assertEqual(stats["loaded_textures"], 2)
        self.assertTrue(stats["terrain_enabled"])
        self.assertTrue(stats["auto_light_enabled"])
        self.assertTrue(stats["distortion_enabled"])

        self.assertTrue(client.stop_asset_instance(inst_id))
        self.assertFalse(client.stop_asset(inst_id))
        self.assertTrue(client.stop_ring(ring_id))
        self.assertTrue(client.stop_beam(bid))
        self.assertTrue(client.destroy_ribbon(rid))
        self.assertTrue(client.stop_emitter(eid))
        self.assertTrue(client.unregister_texture(tex_id))
        self.assertTrue(client.unload_asset(asset_id))
        client.reset_match()

    def test_exact_public_methods_and_opt_specs(self) -> None:
        expected_methods = [
            "register_texture_memory",
            "unregister_texture",
            "emitter_set_transform",
            "emitter_burst",
            "spawn_particles",
            "ribbon_push_point",
            "ribbon_push_blade",
            "beam_update_endpoints",
            "stop_asset_instance",
            "emitter_set_ext",
            "spawn_chain_lightning",
            "beam_set_bezier",
            "spawn_ring",
            "stop_ring",
            "set_terrain_height_enabled",
            "set_auto_light_enabled",
            "set_distortion_enabled",
        ]
        legacy_aliases = [
            "register_texture",
            "set_emitter_transform",
            "push_ribbon_point",
            "push_ribbon_blade",
            "set_beam_endpoints",
            "stop_asset",
            "set_emitter_ext",
            "spawn_emitter_ext",
            "spawn_beam_bezier",
            "set_terrain_config",
            "set_auto_light_config",
            "set_distortion_config",
        ]
        client = vfx.VfxSystemClient(offline=True)
        for m in expected_methods + legacy_aliases:
            self.assertTrue(callable(getattr(client, m, None)), f"missing VfxSystemClient.{m}")

        expected_opt_symbols = {
            "mmr_vfx_register_texture_memory",
            "mmr_vfx_unregister_texture",
            "mmr_vfx_emitter_set_transform",
            "mmr_vfx_emitter_burst",
            "mmr_vfx_spawn_particles",
            "mmr_vfx_ribbon_push_point",
            "mmr_vfx_ribbon_push_blade",
            "mmr_vfx_beam_update_endpoints",
            "mmr_vfx_stop_asset_instance",
            "mmr_vfx_emitter_set_ext",
            "mmr_vfx_spawn_chain_lightning",
            "mmr_vfx_beam_set_bezier",
            "mmr_vfx_spawn_ring",
            "mmr_vfx_stop_ring",
            "mmr_vfx_set_terrain_height_enabled",
            "mmr_vfx_set_auto_light_enabled",
            "mmr_vfx_set_distortion_enabled",
        }
        stale_symbols = {
            "mmr_vfx_register_texture",
            "mmr_vfx_set_emitter_transform",
            "mmr_vfx_set_beam_endpoints",
            "mmr_vfx_stop_asset",
            "mmr_vfx_spawn_emitter_ext",
            "mmr_vfx_set_emitter_ext",
            "mmr_vfx_spawn_beam_bezier",
            "mmr_vfx_set_terrain_enabled",
        }

        class _CaptureVfxDll:
            def __init__(self) -> None:
                self.queried: list[str] = []

            def __getattr__(self, name: str):
                self.queried.append(name)
                return lambda *args: 1

        dll = _CaptureVfxDll()
        client._dll = dll  # type: ignore[assignment]
        client._bind_exports()
        for sym in expected_opt_symbols:
            self.assertIn(sym, dll.queried)
            self.assertIsNotNone(getattr(client, "_" + sym, None))
        for sym in stale_symbols:
            self.assertNotIn(sym, dll.queried)
            self.assertIsNone(getattr(client, "_" + sym, None))

    def test_validation_guards(self) -> None:
        client = vfx.VfxSystemClient(offline=True)
        eid = client.spawn_emitter(vfx.make_emitter_desc())
        rid = client.create_ribbon(vfx.make_ribbon_desc())
        bid = client.spawn_beam(vfx.make_beam_desc())

        self.assertEqual(client.register_texture_memory("empty", b""), 0)
        self.assertEqual(client.register_texture_memory("bad_rgba", b"\x00" * 10, 2, 2), 0)
        self.assertEqual(client.register_texture_memory("bad_dim", b"\x00" * 4, True, 1), 0)  # type: ignore[arg-type]
        self.assertFalse(client.unregister_texture(True))  # type: ignore[arg-type]
        self.assertFalse(client.unregister_texture(0))

        self.assertFalse(client.emitter_set_transform(eid, math.nan, 0.0, 0.0))
        self.assertFalse(client.emitter_set_transform(eid, 0.0, 0.0, 0.0, scale=0.0))
        self.assertFalse(client.emitter_burst(eid, 0))
        self.assertFalse(client.emitter_burst(eid, True))  # type: ignore[arg-type]
        self.assertEqual(client.spawn_particles(eid, []), 0)
        self.assertEqual(client.spawn_particles(eid, [(math.inf, 0.0, 0.0)]), 0)
        self.assertEqual(client.spawn_particles(eid, [(0.0, 0.0, 0.0)], [(0.0, 0.0, 1.0), (0.0, 0.0, 2.0)]), 0)

        bad_ext_size = vfx.make_emitter_ext()
        bad_ext_size.struct_size = 999
        self.assertFalse(client.emitter_set_ext(eid, bad_ext_size))
        self.assertFalse(client.emitter_set_ext(eid, vfx.make_emitter_ext(dissolve_edge_width=1.5)))
        self.assertFalse(client.emitter_set_ext(eid, vfx.make_emitter_ext(bounce_restitution=-0.1)))

        self.assertFalse(client.ribbon_push_point(rid, math.nan, 0.0, 0.0))
        self.assertFalse(client.ribbon_push_point(rid, 0.0, 0.0, 0.0, -1.0))
        self.assertFalse(client.ribbon_push_blade(rid, 0.0, 0.0, math.inf, 1.0, 1.0, 1.0))
        self.assertFalse(client.beam_update_endpoints(bid, (0.0, 0.0, math.nan), (1.0, 1.0, 1.0)))
        self.assertFalse(client.beam_set_bezier(bid, []))
        self.assertFalse(client.beam_set_bezier(bid, [(math.nan, 0.0, 0.0)]))
        self.assertFalse(client.beam_set_bezier(99999, [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)]))

        self.assertEqual(client.spawn_chain_lightning(vfx.make_chain_lightning_desc(), [(0.0, 0.0, 0.0)]), 0)
        self.assertEqual(client.spawn_chain_lightning(vfx.make_chain_lightning_desc(), [(0.0, 0.0, 0.0), (1.0, math.nan, 0.0)]), 0)
        self.assertEqual(client.spawn_chain_lightning(vfx.make_chain_lightning_desc()), 0)
        self.assertEqual(client.spawn_chain_lightning(vfx.make_chain_lightning_desc(taper_end=-0.5), [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0)]), 0)
        self.assertEqual(client.spawn_beam_bezier(vfx.make_beam_desc(), [(0.0, 0.0, 0.0)]), 0)
        self.assertEqual(client.spawn_ring(vfx.make_ring_desc(duration=-1.0)), 0)
        self.assertEqual(client.spawn_ring(vfx.make_ring_desc(outer_r_end=math.inf)), 0)
        self.assertEqual(client.spawn_ring(vfx.make_ring_desc(dissolve_edge_width=1.5)), 0)
        bad_ring_lo = vfx.make_ring_desc()
        bad_ring_lo.segments = 3
        self.assertEqual(client.spawn_ring(bad_ring_lo), 0)
        bad_ring_hi = vfx.make_ring_desc()
        bad_ring_hi.segments = 129
        self.assertEqual(client.spawn_ring(bad_ring_hi), 0)
        ok_ring_lo = vfx.make_ring_desc()
        ok_ring_lo.segments = 4
        self.assertGreater(client.spawn_ring(ok_ring_lo), 0)
        ok_ring_hi = vfx.make_ring_desc()
        ok_ring_hi.segments = 128
        self.assertGreater(client.spawn_ring(ok_ring_hi), 0)

        self.assertFalse(client.set_terrain_height_enabled(True, math.nan))
        self.assertFalse(client.set_auto_light_enabled(True, -1.0, 1.0))
        self.assertFalse(client.set_distortion_enabled(True, 99.0))

    def test_old_dll_compatibility(self) -> None:
        class _OldVfxDll:
            def __getattr__(self, name: str):
                old_names = {
                    "mmr_vfx_spawn_emitter",
                    "mmr_vfx_stop_emitter",
                    "mmr_vfx_ribbon_create",
                    "mmr_vfx_ribbon_push_sample",
                    "mmr_vfx_ribbon_destroy",
                    "mmr_vfx_spawn_beam",
                    "mmr_vfx_stop_beam",
                    "mmr_vfx_load_asset_memory",
                    "mmr_vfx_unload_asset",
                    "mmr_vfx_spawn_asset",
                    "mmr_vfx_trim_memory",
                    "mmr_vfx_get_stats_json",
                    "mmr_vfx_clear_all",
                }
                if name in old_names:
                    return lambda *args: 1
                raise AttributeError(name)

        client = vfx.VfxSystemClient(offline=True)
        client._dll = _OldVfxDll()  # type: ignore[assignment]
        client._bind_exports()
        self.assertTrue(client.is_native)
        self.assertEqual(client.spawn_emitter(vfx.make_emitter_desc()), 1)
        self.assertTrue(client.push_ribbon_point(1, 1.0, 2.0, 3.0))
        self.assertFalse(client.set_terrain_height_enabled(True, 4.0))
        self.assertFalse(client.set_terrain_config(True, 4.0))
        self.assertFalse(client.set_auto_light_enabled(True, 1.5, 1.25))
        self.assertFalse(client.set_auto_light_config(True, 1.5, 1.25))
        self.assertFalse(client.set_distortion_enabled(True, 2.0))
        self.assertFalse(client.set_distortion_config(True, 2.0))
        self.assertFalse(client._terrain_enabled)
        self.assertFalse(client._auto_light_enabled)
        self.assertFalse(client._distortion_enabled)

        # Native export present but returns 0 -> returns False and does not mutate local state
        client._mmr_vfx_set_terrain_height_enabled = lambda *_args: 0  # type: ignore[attr-defined]
        client._mmr_vfx_set_auto_light_enabled = lambda *_args: 0  # type: ignore[attr-defined]
        client._mmr_vfx_set_distortion_enabled = lambda *_args: 0  # type: ignore[attr-defined]
        self.assertFalse(client.set_terrain_height_enabled(True, 4.0))
        self.assertFalse(client.set_auto_light_enabled(True, 1.5, 1.25))
        self.assertFalse(client.set_distortion_enabled(True, 2.0))
        self.assertFalse(client._terrain_enabled)
        self.assertFalse(client._auto_light_enabled)
        self.assertFalse(client._distortion_enabled)


class TestModernFxAndAdvClientsV050(unittest.TestCase):
    def test_modern_fx_round_trip_and_params(self) -> None:
        client = mfx.ModernFxClient(offline=True)
        self.assertTrue(client.set_depth_capture_enabled(True))
        self.assertEqual(client.get_depth_capture_stats()["enabled"], 1)

        cfg = mfx.make_v050_render_config(
            cas_sharpness=0.6,
            ssao_strength=1.2,
            bloom_radius=1.8,
            lut_preset=3,
            lut_strength=0.75,
            water_enhance_enable=1,
            terrain_2stage_enable=1,
            height_fog_density=0.25,
            distortion_enable=1,
        )
        self.assertTrue(client.set_v050_config(cfg))
        got = client.get_v050_config()
        self.assertAlmostEqual(got.cas_sharpness, 0.6, places=5)
        self.assertAlmostEqual(got.ssao_strength, 1.2, places=5)
        self.assertAlmostEqual(got.bloom_radius, 1.8, places=5)
        self.assertEqual(got.lut_preset, 3)
        self.assertAlmostEqual(got.lut_strength, 0.75, places=5)
        self.assertEqual(got.water_enhance_enable, 1)
        self.assertEqual(got.terrain_2stage_enable, 1)
        self.assertAlmostEqual(got.height_fog_density, 0.25, places=5)
        self.assertEqual(got.distortion_enable, 1)

        lut_id = client.load_lut_strip_memory("warm", b"\x01\x02\x03\x04" * 16)
        self.assertGreater(lut_id, 0)
        tex_id = client.register_decal_texture_memory("ring", b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
        self.assertGreater(tex_id, 0)
        style = mfx.MmrFxDecalStyle(1, tex_id, 0.2, 0.5, 0.15, -0.25, 2.0, 1)
        self.assertTrue(client.set_decal_style(style))
        self.assertTrue(client.submit_distortion_quad(10.0, 20.0, 5.0, 64.0, 1.2, 0.4, 1))
        self.assertTrue(client.set_active_unit_context(1001, 2, 0))

        new_keys = {
            "cas_sharpness": 0.5,
            "ssao_strength": 1.1,
            "bloom_radius": 2.5,
            "lut_preset": 4.0,
            "lut_strength": 0.9,
            "water_enhance": 1.0,
            "terrain_2stage": 1.0,
            "height_fog_density": 0.4,
            "distortion_enable": 1.0,
        }
        for k, v in new_keys.items():
            clamped = client.set_render_param(k, v)
            self.assertAlmostEqual(clamped, v, places=5)
            self.assertAlmostEqual(client.get_render_param(k), v, places=5)

        self.assertAlmostEqual(client.set_render_param("cas_sharpness", 99.0), 1.0, places=5)
        self.assertAlmostEqual(client.set_render_param("bloom_radius", 0.01), 0.25, places=5)
        with self.assertRaises(ValueError):
            client.set_render_param("cas_sharpness", math.nan)
        with self.assertRaises(ValueError):
            client.set_render_param("ssao_strength", True)  # type: ignore[arg-type]

        v050_stats = client.get_v050_stats()
        self.assertEqual(v050_stats["loaded_luts"], 1)
        self.assertEqual(v050_stats["decal_styles"], 1)
        self.assertEqual(v050_stats["decal_textures"], 1)
        self.assertEqual(v050_stats["distortion_quads"], 1)
        self.assertEqual(v050_stats["active_unit_id"], 1001)
        self.assertEqual(client.get_v050_stats_json(), v050_stats)

        mock = mfx.MockModernFxClient()
        self.assertEqual(mock.get_v050_stats_json(), mock.get_v050_stats())

    def test_v060_linear_hdr_params_have_expected_ranges_and_defaults(self) -> None:
        expected = {
            "csm_shadow_strength": ((0.0, 1.0), 0.78),
            "pbr_strength": ((0.0, 1.0), 0.75),
            "aa_mode": ((0.0, 3.0), 3.0),
            "aa_strength": ((0.0, 1.0), 0.75),
            "shadow_quality": ((0.0, 3.0), 2.0),
            "grass_density": ((0.0, 1.0), 0.85),
            "volumetric_light": ((0.0, 1.0), 0.35),
            "water_reflection": ((0.0, 1.0), 0.45),
            "agx_tonemap": ((0.0, 1.0), 1.0),
        }
        for client in (mfx.MockModernFxClient(), mfx.ModernFxClient(offline=True)):
            for key, (bounds, default) in expected.items():
                self.assertEqual(mfx.PARAM_RANGES[key], bounds)
                self.assertAlmostEqual(client.get_render_param(key), default, places=5)
                self.assertAlmostEqual(client.set_render_param(key, -99.0), bounds[0], places=5)
                self.assertAlmostEqual(client.set_render_param(key, 99.0), bounds[1], places=5)

    def test_modern_fx_render_param_v050_config_roundtrip(self) -> None:
        for client in (mfx.MockModernFxClient(), mfx.ModernFxClient(offline=True)):
            client.set_render_param("cas_sharpness", 0.45)
            client.set_render_param("ssao_strength", 1.25)
            client.set_render_param("bloom_radius", 2.25)
            client.set_render_param("lut_preset", 5.0)
            client.set_render_param("lut_strength", 0.85)
            client.set_render_param("water_enhance", 1.0)
            client.set_render_param("terrain_2stage", 1.0)
            client.set_render_param("height_fog_density", 0.35)
            client.set_render_param("distortion_enable", 1.0)

            cfg = client.get_v050_config()
            self.assertAlmostEqual(cfg.cas_sharpness, 0.45, places=5)
            self.assertEqual(cfg.ssao_enable, 1)
            self.assertAlmostEqual(cfg.ssao_strength, 1.25, places=5)
            self.assertAlmostEqual(cfg.bloom_radius, 2.25, places=5)
            self.assertEqual(cfg.lut_preset, 5)
            self.assertAlmostEqual(cfg.lut_strength, 0.85, places=5)
            self.assertEqual(cfg.water_enhance_enable, 1)
            self.assertEqual(cfg.terrain_2stage_enable, 1)
            self.assertEqual(cfg.height_fog_enable, 1)
            self.assertAlmostEqual(cfg.height_fog_density, 0.35, places=5)
            self.assertEqual(cfg.distortion_enable, 1)

            client.set_render_param("ssao_strength", 0.0)
            client.set_render_param("height_fog_density", 0.0)
            client.set_render_param("water_enhance", 0.0)
            client.set_render_param("terrain_2stage", 0.0)
            client.set_render_param("distortion_enable", 0.0)
            cfg_off = client.get_v050_config()
            self.assertEqual(cfg_off.ssao_enable, 0)
            self.assertEqual(cfg_off.height_fog_enable, 0)
            self.assertEqual(cfg_off.water_enhance_enable, 0)
            self.assertEqual(cfg_off.terrain_2stage_enable, 0)
            self.assertEqual(cfg_off.distortion_enable, 0)

        # Native failure in set_render_param rolls back _v050_config as well as params
        live_fail = mfx.ModernFxClient(offline=True)
        live_fail.set_render_param("ssao_strength", 0.8)
        live_fail._mmr_fx_set_param = lambda _k, _v: 0  # type: ignore[attr-defined]
        with self.assertRaises(RuntimeError):
            live_fail.set_render_param("ssao_strength", 0.0)
        self.assertAlmostEqual(live_fail.get_render_param("ssao_strength"), 0.8, places=5)
        self.assertAlmostEqual(live_fail.get_v050_config().ssao_strength, 0.8, places=5)
        self.assertEqual(live_fail.get_v050_config().ssao_enable, 1)

    def test_modern_and_adv_10_symbol_capture_and_aliases(self) -> None:
        v050_symbols = {
            "mmr_d3d9_hub_set_depth_capture_enabled",
            "mmr_d3d9_hub_get_depth_capture_stats",
            "mmr_fx_set_v050_config",
            "mmr_fx_get_v050_config",
            "mmr_fx_load_lut_strip_memory",
            "mmr_fx_set_decal_style",
            "mmr_fx_register_decal_texture_memory",
            "mmr_fx_submit_distortion_quad",
            "mmr_fx_set_active_unit_context",
            "mmr_fx_get_v050_stats_json",
        }
        v050_public = [
            "set_depth_capture_enabled",
            "get_depth_capture_stats",
            "set_v050_config",
            "get_v050_config",
            "load_lut_strip_memory",
            "set_decal_style",
            "register_decal_texture_memory",
            "submit_distortion_quad",
            "set_active_unit_context",
            "get_v050_stats",
            "get_v050_stats_json",
        ]
        for cls in (mfx.MockModernFxClient, mfx.ModernFxClient, adv.AdvancedLightingClient):
            for m in v050_public:
                self.assertTrue(callable(getattr(cls, m, None)), f"missing {cls.__name__}.{m}")

        class _CaptureDll:
            def __init__(self) -> None:
                self.queried: list[str] = []

            def __getattr__(self, name: str):
                self.queried.append(name)
                return lambda *args: 1

        m_client = mfx.ModernFxClient(offline=True)
        m_dll = _CaptureDll()
        m_client._dll = m_dll  # type: ignore[assignment]
        m_client._bind_exports()
        self.assertTrue(m_client.is_native)
        for sym in v050_symbols:
            self.assertIn(sym, m_dll.queried)
            self.assertIsNotNone(getattr(m_client, "_" + sym, None))

        a_client = adv.AdvancedLightingClient(offline=True)
        a_dll = _CaptureDll()
        a_client._dll = a_dll  # type: ignore[assignment]
        a_client._bind()
        self.assertTrue(a_client.is_native)
        for sym in v050_symbols:
            self.assertIn(sym, a_dll.queried)
            self.assertIn(sym, a_client._opt_funcs)
        self.assertEqual(a_client.load_lut_strip_memory("lut", b"\x01\x02\x03\x04"), 0)
        self.assertEqual(a_client.load_lut_strip_memory("lut", bytes(256 * 16 * 4)), 1)
        self.assertEqual(a_client.register_decal_texture_memory("tex", b"\x01\x02\x03\x04"), 1)
        self.assertTrue(a_client.submit_distortion_quad(1.0, 2.0, 3.0, 16.0, 1.0))
        self.assertTrue(a_client.set_active_unit_context(55, 1, 0))
        self.assertEqual(a_client._active_unit_context, (55, 1, 0))

    def test_modern_and_adv_old_dll_optional_missing_compatibility(self) -> None:
        class _OldModernDll:
            def __getattr__(self, name: str):
                base = {
                    "mmr_fx_init", "mmr_fx_install_127a", "mmr_fx_add_decal",
                    "mmr_fx_remove_decal", "mmr_fx_add_text", "mmr_fx_step_texts",
                    "mmr_fx_set_bar", "mmr_fx_remove_bar", "mmr_fx_step_bars",
                    "mmr_fx_bind_shader", "mmr_fx_set_shader_effect", "mmr_fx_remove_shader",
                    "mmr_fx_set_param", "mmr_fx_get_param", "mmr_fx_get_stats_json",
                    "mmr_fx_reset_match",
                }
                if name in base:
                    return lambda *args: 1
                raise AttributeError(name)

        class _OldAdvDll:
            def __getattr__(self, name: str):
                base = {
                    "mmr_fx_adv_init", "mmr_fx_adv_shutdown", "mmr_fx_adv_reset_match",
                    "mmr_fx_adv_set_config", "mmr_fx_adv_get_config",
                    "mmr_fx_adv_probe_depth_tier", "mmr_fx_adv_set_force_depth_tier",
                    "mmr_fx_adv_add_heat_emitter", "mmr_fx_adv_remove_heat_emitter",
                    "mmr_fx_adv_eval_day_night", "mmr_fx_adv_get_stats",
                    "mmr_fx_adv_get_stats_json",
                }
                if name in base:
                    return lambda *args: 1
                raise AttributeError(name)

        mc = mfx.ModernFxClient(offline=True)
        mc._dll = _OldModernDll()  # type: ignore[assignment]
        mc._bind_exports()
        self.assertTrue(mc.is_native)
        self.assertTrue(mc.add_decal(id=1, shape=0, x=1.0, y=2.0, radius=10.0))
        mc.set_render_param("cas_sharpness", 0.55)
        self.assertAlmostEqual(mc.get_v050_config().cas_sharpness, 0.55, places=5)
        self.assertTrue(mc.set_depth_capture_enabled(True))
        self.assertEqual(mc.get_depth_capture_stats()["enabled"], 1)
        self.assertGreater(mc.load_lut_strip_memory("lut", b"\x01\x02\x03\x04"), 0)
        self.assertGreater(mc.register_decal_texture_memory("tex", b"\x01\x02\x03\x04"), 0)
        self.assertTrue(mc.submit_distortion_quad(1.0, 2.0, 3.0, 16.0, 1.0))
        self.assertTrue(mc.set_active_unit_context(42, 1, 0))
        self.assertEqual(mc.get_v050_stats_json()["active_unit_id"], 42)

        ac = adv.AdvancedLightingClient(offline=True)
        ac._dll = _OldAdvDll()  # type: ignore[assignment]
        ac._bind()
        self.assertTrue(ac.is_native)
        self.assertTrue(ac.init())
        self.assertTrue(ac.set_v050_config(mfx.make_v050_render_config(cas_sharpness=0.35)))
        self.assertAlmostEqual(ac.get_v050_config().cas_sharpness, 0.35, places=5)
        self.assertTrue(ac.set_depth_capture_enabled(True))
        dc_stats = ac.get_depth_capture_stats()
        self.assertIn("depth_format", dc_stats)
        self.assertIn("active_depth_tier", dc_stats)
        self.assertGreater(ac.load_lut_strip_memory("lut", b"\x01\x02\x03\x04"), 0)
        self.assertGreater(ac.register_decal_texture_memory("tex", b"\x01\x02\x03\x04"), 0)
        self.assertTrue(ac.submit_distortion_quad(1.0, 2.0, 3.0, 16.0, 1.0))
        self.assertTrue(ac.set_active_unit_context(99, 1, 0))
        self.assertEqual(ac.get_v050_stats_json()["active_unit_id"], 99)

    def test_modern_fx_validation(self) -> None:
        client = mfx.ModernFxClient(offline=True)
        self.assertFalse(client.set_depth_capture_enabled(1))  # type: ignore[arg-type]
        self.assertFalse(client.set_v050_config(mfx.make_v050_render_config(cas_sharpness=math.nan)))
        self.assertFalse(client.set_v050_config(mfx.make_v050_render_config(bloom_radius=0.1)))
        self.assertFalse(client.set_v050_config(mfx.make_v050_render_config(ssao_bias=1.5)))
        self.assertFalse(client.set_v050_config(mfx.make_v050_render_config(bloom_levels=32)))
        self.assertEqual(client.load_lut_strip_memory("empty", b""), 0)
        self.assertEqual(client.register_decal_texture_memory("empty", b""), 0)
        self.assertFalse(client.set_decal_style(mfx.MmrFxDecalStyle(0, 1, 0.1, 0.0, 0.0, 0.0, 1.0, 0)))
        self.assertFalse(client.set_decal_style(mfx.MmrFxDecalStyle(1, 1, math.inf, 0.0, 0.0, 0.0, 1.0, 0)))
        self.assertFalse(client.set_decal_style(mfx.MmrFxDecalStyle(1, 1, 1.5, 0.0, 0.0, 0.0, 1.0, 0)))
        self.assertFalse(client.submit_distortion_quad(0.0, 0.0, 0.0, -5.0, 1.0))
        self.assertFalse(client.submit_distortion_quad(math.nan, 0.0, 0.0, 10.0, 1.0))
        self.assertFalse(client.set_active_unit_context(-1, 0, 0))
        self.assertFalse(client.set_active_unit_context(True, 0, 0))  # type: ignore[arg-type]

    def test_advanced_lighting_v050_and_legacy(self) -> None:
        client = adv.AdvancedLightingClient(offline=True)
        self.assertTrue(client.init())
        self.assertTrue(client.set_depth_capture_enabled(True))
        dc_stats = client.get_depth_capture_stats()
        self.assertEqual(dc_stats["enabled"], 1)
        self.assertEqual(dc_stats["depth_format"], "APPROX")
        self.assertEqual(dc_stats["active_depth_tier"], adv.DEPTH_APPROX)

        cfg = mfx.make_v050_render_config(cas_sharpness=0.4, ssao_strength=0.8, height_fog_density=0.3)
        self.assertTrue(client.set_v050_config(cfg))
        got = client.get_v050_config()
        self.assertAlmostEqual(got.cas_sharpness, 0.4, places=5)
        self.assertAlmostEqual(got.ssao_strength, 0.8, places=5)

        lut_id = client.load_lut_strip_memory("warm", b"\x01\x02\x03\x04" * 8)
        self.assertGreater(lut_id, 0)
        tex_id = client.register_decal_texture_memory("ring", b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
        self.assertGreater(tex_id, 0)
        self.assertTrue(client.set_decal_style(adv.MmrFxDecalStyle(2, tex_id, 0.5, 0.0, 0.0, 0.0, 1.5, 0)))
        self.assertTrue(client.submit_distortion_quad(5.0, 10.0, 2.0, 32.0, 1.2, 0.5, 1))
        self.assertTrue(client.set_active_unit_context(777, 1, 0))

        v050_stats = client.get_v050_stats()
        self.assertEqual(v050_stats["loaded_luts"], 1)
        self.assertEqual(v050_stats["decal_styles"], 1)
        self.assertEqual(v050_stats["decal_textures"], 1)
        self.assertEqual(v050_stats["distortion_quads"], 1)
        self.assertEqual(v050_stats["active_unit_id"], 777)
        self.assertEqual(client.get_v050_stats_json(), v050_stats)

        self.assertFalse(client.set_v050_config(mfx.make_v050_render_config(ssao_strength=math.nan)))
        self.assertEqual(client.load_lut_strip_memory("empty", b""), 0)
        self.assertEqual(client.register_decal_texture_memory("empty", b""), 0)
        self.assertFalse(client.submit_distortion_quad(0.0, 0.0, 0.0, -1.0, 1.0))
        self.assertFalse(client.set_active_unit_context(-1, 0, 0))

        # Legacy API compatibility
        self.assertTrue(client.set_config(adv.AdvConfig(1, 12.0, 6.0, 1.5, 1, 0.4, 1, 1024, 0.002, 0.8, 1, 14.0, 0.05)))
        self.assertTrue(client.set_point_light(adv.FxPointLight(1, 0.0, 0.0, 10.0, 200.0, 1.0, 0.5, 0.2, 1.5, 0)))
        self.assertEqual(client.get_stats()["shadow_active"], 1)
        dn = client.eval_day_night(12.0)
        self.assertAlmostEqual(dn.time_of_day, 12.0, places=5)
        self.assertEqual(client.stats()["shadow_active"], 1)


class TestCrowdInstancingClientV050(unittest.TestCase):
    def test_offline_mock_round_trip(self) -> None:
        client = crowd.CrowdInstancingClient(offline=True)
        tid = client.register_texture_memory("footman_diffuse", bytes([255] * 16), 2, 2)
        self.assertGreater(tid, 0)
        tid2 = client.register_texture("footman_norm", bytes([128] * 16), 2, 2)
        self.assertGreater(tid2, 0)

        self.assertTrue(client.register_crowd_archetype(101, bone_count=2, frame_count=30))
        mat = crowd.MmrInstMaterialDesc(48, 101, tid, tid2, 0, 1, 0.5, 0.1, 0.3, 1.2, 24.0, 0)
        self.assertTrue(client.set_archetype_material(101, mat))

        clips = [
            crowd.MmrInstAnimClipDesc(1, 0, 15, 30.0, 1),
            crowd.MmrInstAnimClipDesc(2, 15, 15, 24.0, 1),
        ]
        self.assertTrue(client.set_archetype_clips(101, clips))

        lod_verts = [
            crowd.SkinVertex(0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, (0, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)),
            crowd.SkinVertex(1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0, (0, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)),
            crowd.SkinVertex(0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0, (0, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)),
        ]
        self.assertTrue(client.set_archetype_lod_mesh(101, 1, lod_verts, [0, 1, 2]))
        self.assertTrue(client.set_cull_lod_config(True, 900.0, 1800.0, 2400.0, 3000.0))
        self.assertTrue(client.set_projectile_style(crowd.MmrInstProjStyle(tid, 1, 1, 1, 1.5, 2.0, 0)))
        self.assertTrue(client.register_short_circuit_sig(crowd.MmrInstScSignature(1, 32, 256, 16, 128, 0)))
        self.assertEqual(len(client.short_circuit_sigs), 1)
        client.clear_short_circuit_sigs()
        self.assertEqual(len(client.short_circuit_sigs), 0)

        self.assertTrue(client.bake_glb_vat_multi_clip(102, b"glTF" + b"\x02\x00\x00\x00" + b"\x10\x00\x00\x00"))
        self.assertIn(102, client.archetype_frames)
        self.assertTrue(client.mdx_bake_multi_clip_bone_vat(104, bone_count=2, frame_count=30, clips=clips))
        self.assertIn(104, client.archetype_frames)
        self.assertTrue(client.bake_multi_clip_bone_vat(105, bone_count=1, frame_count=20))
        self.assertIn(105, client.archetype_frames)

        mock = crowd.MockCrowdInstancingClient()
        self.assertTrue(mock.bake_glb_vat_multi_clip(201, b"glTF" + b"\x02\x00\x00\x00" + b"\x10\x00\x00\x00"))
        self.assertIn(201, mock.archetype_frames)
        self.assertGreater(mock.register_texture_memory("mock_tex", bytes([255] * 16), 2, 2), 0)
        self.assertTrue(mock.mdx_bake_multi_clip_bone_vat(202, bone_count=1, frame_count=30, clips=clips))
        self.assertEqual(mock.mdx_get_stats_json()["registered_lods"], 0)

        planes = [
            1.0, 0.0, 0.0, 100.0,
            -1.0, 0.0, 0.0, 100.0,
            0.0, 1.0, 0.0, 100.0,
            0.0, -1.0, 0.0, 100.0,
            0.0, 0.0, 1.0, 100.0,
            0.0, 0.0, -1.0, 100.0,
        ]
        vis = client.mdx_batch_frustum_cull([(0.0, 0.0, 0.0, 10.0), (500.0, 0.0, 0.0, 10.0)], planes)
        self.assertEqual(vis, [True, False])
        lods = client.mdx_eval_lod_levels([100.0, 1000.0, 2500.0], 800.0, 1500.0)
        self.assertEqual(lods, [0, 1, 2])
        self.assertEqual(client.get_mdx_stats()["registered_lods"], 1)
        self.assertEqual(client.mdx_get_stats_json()["registered_lods"], 1)

        # Legacy submit/stats compatibility
        self.assertEqual(client.submit_crowd(101, [(0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0xFFFFFFFF, 0)]), 1)
        self.assertEqual(client.get_stats()["crowd_instances"], 1)
        self.assertTrue(client.unregister_texture(tid))
        self.assertTrue(client.unregister_texture(tid2))
        self.assertTrue(client.unregister_crowd_archetype(101))
        self.assertNotIn(101, client.archetype_materials)
        self.assertNotIn(101, client.archetype_clips)
        self.assertEqual(client.get_mdx_stats()["registered_lods"], 0)

    def test_crowd_live_rollback_and_native_fast_path(self) -> None:
        client = crowd.CrowdInstancingClient(offline=True)
        client._live = True
        orig_cfg = client.cull_lod_config
        client._mmr_inst_set_cull_lod_config = lambda *_args: 0  # type: ignore[attr-defined]
        self.assertFalse(client.set_cull_lod_config(False, 1200.0, 2400.0, 3600.0, 5000.0))
        self.assertEqual(client.cull_lod_config, orig_cfg)

        sig1 = crowd.MmrInstScSignature(1, 32, 256, 16, 128, 0)
        client.short_circuit_sigs[1] = sig1
        client._mmr_inst_register_short_circuit_sig = lambda *_args: 0  # type: ignore[attr-defined]
        self.assertFalse(client.register_short_circuit_sig(crowd.MmrInstScSignature(2, 10, 20, 5, 10, 0)))
        self.assertNotIn(2, client.short_circuit_sigs)
        self.assertFalse(client.register_short_circuit_sig(crowd.MmrInstScSignature(1, 64, 128, 8, 64, 1)))
        self.assertEqual(client.short_circuit_sigs[1].min_verts, 32)

        # Live unregister_crowd_archetype purges material/clips/lods when native succeeds
        client.archetype_frames[501] = 10
        client.crowd[501] = []
        client.archetype_materials[501] = crowd.MmrInstMaterialDesc()
        client.archetype_clips[501] = [crowd.MmrInstAnimClipDesc(1, 0, 5, 30.0, 1)]
        client.archetype_lods[(501, 1)] = (3, 3)
        client._mmr_inst_unregister_crowd_archetype = lambda _aid: 0  # type: ignore[attr-defined]
        self.assertFalse(client.unregister_crowd_archetype(501))
        self.assertIn(501, client.archetype_materials)
        client._mmr_inst_unregister_crowd_archetype = lambda _aid: 1  # type: ignore[attr-defined]
        self.assertTrue(client.unregister_crowd_archetype(501))
        self.assertNotIn(501, client.archetype_materials)
        self.assertNotIn(501, client.archetype_clips)
        self.assertNotIn((501, 1), client.archetype_lods)

        # live+fn must call native directly without calling Python mock calculation
        planes = [0.0] * 24
        native_cull_calls = 0

        def _native_cull(_p, _b, cnt, out_arr):
            nonlocal native_cull_calls
            native_cull_calls += 1
            for i in range(cnt):
                out_arr[i] = 1 if i % 2 == 0 else 0
            return cnt

        client._mmr_mdx_test_frustum_aabb_batch = _native_cull  # type: ignore[attr-defined]
        orig_mock_cull = crowd.MockCrowdInstancingClient.mdx_batch_frustum_cull
        try:
            def _fail_if_called(*_a, **_kw):
                raise AssertionError("Python fallback math should not run in live+fn mode")

            crowd.MockCrowdInstancingClient.mdx_batch_frustum_cull = _fail_if_called  # type: ignore[method-assign]
            vis = client.mdx_batch_frustum_cull([(0.0, 0.0, 0.0, 5.0), (1.0, 0.0, 0.0, 5.0)], planes)
            self.assertEqual(vis, [True, False])
            self.assertEqual(native_cull_calls, 1)
            self.assertEqual(client.mdx_eval_lod_levels([10.0, 20.0], 50.0, 100.0), [0, 0])
        finally:
            crowd.MockCrowdInstancingClient.mdx_batch_frustum_cull = orig_mock_cull  # type: ignore[method-assign]

        # Old DLL compatibility for CrowdInstancingClient (optional exports missing)
        class _OldCrowdDll:
            def __getattr__(self, name: str):
                base = {
                    "mmr_inst_init", "mmr_inst_shutdown", "mmr_inst_reset_match",
                    "mmr_inst_probe_vtf_support", "mmr_inst_register_crowd_archetype",
                    "mmr_inst_set_takeover_policy", "mmr_inst_can_short_circuit_native",
                    "mmr_inst_set_force_legacy_fallback", "mmr_inst_submit_projectiles",
                    "mmr_inst_submit_crowd", "mmr_inst_get_stats_json",
                }
                if name in base:
                    return lambda *args: 1
                raise AttributeError(name)

        old_crowd = crowd.CrowdInstancingClient(offline=True)
        old_crowd._dll = _OldCrowdDll()  # type: ignore[assignment]
        old_crowd._bind_exports()
        self.assertTrue(old_crowd.is_native)
        self.assertTrue(old_crowd.register_crowd_archetype(301, bone_count=1, frame_count=8))
        self.assertEqual(old_crowd.mdx_eval_lod_levels([10.0, 900.0, 2000.0], 800.0, 1500.0), [0, 1, 2])

    def test_ffi_signatures_and_boundary_guards(self) -> None:
        client = crowd.CrowdInstancingClient(offline=True)
        client._live = True

        class _Fn:
            def __call__(self, *args):
                return 1

        class _CaptureDll:
            def __getattr__(self, _name: str):
                return _Fn()

        client._dll = _CaptureDll()  # type: ignore[assignment]
        client._bind_exports()
        self.assertEqual(client._mmr_inst_register_texture_memory.argtypes, [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t])
        self.assertIs(client._mmr_inst_register_texture_memory.restype, ctypes.c_uint32)
        self.assertEqual(client._mmr_inst_set_archetype_material.argtypes, [ctypes.POINTER(crowd.MmrInstMaterialDesc)])
        self.assertIs(client._mmr_inst_set_archetype_material.restype, ctypes.c_int)
        self.assertEqual(client._mmr_inst_set_cull_lod_config.argtypes, [ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float])
        self.assertEqual(client._mmr_mdx_bake_multi_clip_bone_vat.argtypes, [
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint32, ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_float), ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
        ])
        self.assertIs(client._mmr_mdx_bake_multi_clip_bone_vat.restype, ctypes.c_int)
        self.assertEqual(client._mmr_engine_bake_glb_vat_multi_clip.argtypes, [
            ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
        ])
        self.assertIs(client._mmr_engine_bake_glb_vat_multi_clip.restype, ctypes.c_int32)
        self.assertEqual(len(client._mmr_mdx_get_merged_mesh_geometry.argtypes), 8)
        self.assertEqual(len(client._mmr_mdx_get_material_textures.argtypes), 6)

        client._mmr_inst_submit_crowd_raw32 = lambda *_args: (_ for _ in ()).throw(AssertionError("zero-count C call"))  # type: ignore[attr-defined]
        self.assertEqual(client.submit_crowd_raw32(1, None, 0), 0)

        client.archetype_frames[7] = 8
        material_calls = []
        client._mmr_inst_set_archetype_material = lambda *args: material_calls.append(args) or 1  # type: ignore[attr-defined]
        self.assertTrue(client.set_archetype_material(7, crowd.MmrInstMaterialDesc()))
        self.assertEqual(len(material_calls), 1)
        material = ctypes.cast(material_calls[0][0], ctypes.POINTER(crowd.MmrInstMaterialDesc)).contents
        self.assertEqual((material.struct_size, material.archetype_id), (48, 7))

        texture_calls = []
        client._mmr_inst_register_texture_memory = lambda *args: texture_calls.append(args) or 9  # type: ignore[attr-defined]
        self.assertEqual(client.register_texture_memory("tex", b"\x00" * 16, 2, 2), 9)
        self.assertEqual(len(texture_calls[0]), 3)

        cull_calls = []
        client._mmr_inst_set_cull_lod_config = lambda *args: cull_calls.append(args) or 1  # type: ignore[attr-defined]
        self.assertTrue(client.set_cull_lod_config(True, 10.0, 20.0, 30.0, 40.0))
        self.assertEqual(cull_calls[0], (1, 10.0, 20.0, 30.0, 40.0))

        mdx_calls = []
        client._mmr_mdx_bake_multi_clip_bone_vat = lambda *args: mdx_calls.append(args) or 1  # type: ignore[attr-defined]
        self.assertTrue(client.mdx_bake_multi_clip_bone_vat(12, bone_count=2, frame_count=4))
        self.assertEqual(len(mdx_calls[0]), 8)

        self.assertFalse(client.bake_vat_from_frames(8, [math.nan] * 8, 1, [0, 1, 2], [0.0, 0.0, 0.0], 1))
        self.assertFalse(client.bake_vat_from_frames(8, [0.0] * 8, 1, [0, 1, 2, 3], [0.0, 0.0, 0.0], 1))
        class _Zeros:
            def __init__(self, length: int) -> None:
                self.length = length

            def __len__(self) -> int:
                return self.length

            def __iter__(self):
                return (0.0 for _ in range(self.length))

            def __getitem__(self, item):
                if isinstance(item, slice):
                    return _Zeros(len(range(*item.indices(self.length))))
                if item < 0 or item >= self.length:
                    raise IndexError(item)
                return 0.0

        self.assertFalse(
            client.bake_vat_from_frames(
                8, _Zeros(65535 * 8), 65535, [0, 1, 2], _Zeros(20 * 65535 * 3), 20
            )
        )
        self.assertFalse(client.bake_glb_vat_archetype(8, b"glTF" + b"\x00" * (16 * 1024 * 1024)))

    def test_exact_public_methods_and_opt_specs(self) -> None:
        required_public = [
            "register_texture_memory",
            "register_texture",
            "unregister_texture",
            "set_archetype_material",
            "set_archetype_clips",
            "set_archetype_lod_mesh",
            "set_cull_lod_config",
            "set_projectile_style",
            "register_short_circuit_sig",
            "clear_short_circuit_sigs",
            "bake_glb_vat_multi_clip",
            "mdx_batch_frustum_cull",
            "mdx_eval_lod_levels",
            "get_mdx_stats",
            "mdx_get_stats_json",
            "mdx_bake_multi_clip_bone_vat",
            "bake_multi_clip_bone_vat",
        ]
        for cls in (crowd.MockCrowdInstancingClient, crowd.CrowdInstancingClient):
            for name in required_public:
                self.assertTrue(callable(getattr(cls, name, None)), f"missing {cls.__name__}.{name}")

        expected_opt = {
            "mmr_inst_register_texture_memory",
            "mmr_inst_unregister_texture",
            "mmr_inst_set_archetype_material",
            "mmr_inst_set_archetype_clips",
            "mmr_inst_set_archetype_lod_mesh",
            "mmr_inst_set_cull_lod_config",
            "mmr_inst_set_projectile_style",
            "mmr_inst_register_short_circuit_sig",
            "mmr_inst_clear_short_circuit_sigs",
            "mmr_engine_bake_glb_vat_multi_clip",
            "mmr_inst_bake_glb_vat_multi_clip",
            "mmr_mdx_get_merged_mesh_geometry",
            "mmr_mdx_get_material_textures",
            "mmr_mdx_test_frustum_aabb_batch",
            "mmr_mdx_cull_and_lod_batch",
            "mmr_mdx_bake_multi_clip_bone_vat",
        }

        class _CaptureCrowdDll:
            def __init__(self) -> None:
                self.queried: list[str] = []

            def __getattr__(self, name: str):
                self.queried.append(name)
                return lambda *args: 1

        client = crowd.CrowdInstancingClient(offline=True)
        dll = _CaptureCrowdDll()
        client._dll = dll  # type: ignore[assignment]
        client._bind_exports()
        self.assertTrue(client.is_native)
        for sym in expected_opt:
            self.assertIn(sym, dll.queried)
            self.assertIsNotNone(getattr(client, "_" + sym, None))
        for old_sym in ("mmr_mdx_batch_frustum_cull", "mmr_mdx_eval_lod_levels", "mmr_mdx_get_stats_json"):
            self.assertNotIn(old_sym, dll.queried)
        self.assertNotIn("mmr_inst_register_texture", dll.queried)
        self.assertIsNone(getattr(client, "_mmr_inst_register_texture", None))

    def test_validation_guards(self) -> None:
        client = crowd.CrowdInstancingClient(offline=True)
        client.register_crowd_archetype(101, bone_count=1, frame_count=10)

        self.assertEqual(client.register_texture_memory("empty", b""), 0)
        self.assertEqual(client.register_texture_memory("mismatch", b"\x00" * 8, 2, 2), 0)
        self.assertFalse(client.set_archetype_material(999, crowd.MmrInstMaterialDesc()))
        self.assertFalse(client.set_archetype_material(101, crowd.MmrInstMaterialDesc(roughness=math.nan)))
        self.assertFalse(client.set_archetype_material(101, crowd.MmrInstMaterialDesc(roughness=1.5)))
        self.assertFalse(client.set_archetype_material(101, crowd.MmrInstMaterialDesc(struct_size=999)))
        self.assertFalse(client.set_archetype_clips(101, []))
        self.assertFalse(client.set_archetype_clips(101, [crowd.MmrInstAnimClipDesc(1, 0, 10, math.inf, 0)]))
        self.assertFalse(client.set_archetype_lod_mesh(101, 4, [], []))
        self.assertFalse(client.set_cull_lod_config(True, 900.0, 500.0, 800.0, 1000.0))
        self.assertFalse(client.set_cull_lod_config(True, math.nan, 100.0, 200.0, 1000.0))
        self.assertFalse(client.set_projectile_style(crowd.MmrInstProjStyle(0, 0, 1, 1, 1.0, 1.0, 0)))
        self.assertFalse(client.set_projectile_style(crowd.MmrInstProjStyle(1, 0, 1, 1, 0.0, 1.0, 0)))
        self.assertFalse(client.set_projectile_style(crowd.MmrInstProjStyle(1, 0, 0, 1, 1.0, 1.0, 0)))
        self.assertFalse(client.register_short_circuit_sig(crowd.MmrInstScSignature(0, 32, 64, 1, 16, 0)))
        self.assertFalse(client.register_short_circuit_sig(crowd.MmrInstScSignature(1, 64, 32, 1, 16, 0)))
        self.assertFalse(client.register_short_circuit_sig(crowd.MmrInstScSignature(1, 0, 0, 0, 0, 0)))
        self.assertFalse(client.bake_glb_vat_multi_clip(103, b"BAD!" + b"\x00" * 16))
        self.assertFalse(client.bake_glb_vat_multi_clip(103, b"glTF" + b"\x00" * 12, sample_fps=math.nan))
        self.assertFalse(
            client.mdx_bake_multi_clip_bone_vat(
                106,
                bone_count=1,
                frame_count=10,
                clips=[crowd.MmrInstAnimClipDesc(1, 5, 10, 30.0, 1)],
            )
        )
        self.assertFalse(client.mdx_bake_multi_clip_bone_vat(106, bone_count=0, frame_count=10))
        with self.assertRaises(ValueError):
            client.mdx_batch_frustum_cull([(0.0, 0.0, 0.0, 1.0)], [0.0] * 12)
        with self.assertRaises(ValueError):
            client.mdx_eval_lod_levels([-1.0], 100.0, 200.0)


class TestSdkStubEnhancerV050(unittest.TestCase):
    def test_v050_prefixes_and_all_prefix_groups_never_other(self) -> None:
        samples = {
            "mmr_engine_d3d9_init": "D3D9Hub",
            "mmr_d3d9_hub_set_depth_capture_enabled": "D3D9Hub",
            "mmr_d3d9_hub_get_depth_capture_stats": "D3D9Hub",
            "mmr_d3d9_set_takeover_mode": "D3D9Hub",
            "mmr_engine_jass_call": "JASS",
            "mmr_engine_py_eval": "PyHost",
            "mmr_py_host_init": "PyHost",
            "mmr_engine_japi_install_127a": "MmrJapi",
            "mmr_japi_set_host_policy": "MmrJapi",
            "mmr_inline_hook_install": "InlineHook",
            "mmr_env_probe": "EnvCompat",
            "mmr_va_vault_alloc": "VaVault",
            "mmr_va_guard_check": "VAGuard",
            "mmr_mdx_test_frustum_aabb_batch": "MdxAlgo",
            "mmr_mdx_cull_and_lod_batch": "MdxAlgo",
            "mmr_mdx_get_merged_mesh_geometry": "MdxAlgo",
            "mmr_mdx_get_material_textures": "MdxAlgo",
            "mmr_mdx_bake_multi_clip_bone_vat": "MdxAlgo",
            "mmr_vfx_register_texture_memory": "VfxSystem",
            "mmr_vfx_emitter_set_ext": "VfxSystem",
            "mmr_vfx_spawn_chain_lightning": "VfxSystem",
            "mmr_vfx_beam_set_bezier": "VfxSystem",
            "mmr_vfx_spawn_ring": "VfxSystem",
            "mmr_vfx_stop_asset_instance": "VfxSystem",
            "mmr_vfx_set_terrain_height_enabled": "VfxSystem",
            "mmr_fx_adv_set_point_light": "AdvancedLighting",
            "mmr_sync_diag_check": "SyncDiag",
            "mmr_sync_beacon_encode": "SyncDiag",
            "mmr_sync_hash": "SyncDiag",
            "mmr_japi_sync_send_bytes": "MmrJapi",
            "mmr_japi_snapshot_collect_units": "MmrJapi",
            "mmr_spatial_query": "Spatial",
            "mmr_spatial_step_projectiles_ccd": "Spatial",
            "anim_hook_reset_unit_for_pool": "AnimHook",
            "mmr_audio_play": "Audio",
            "mmr_asset_load": "AssetLoader",
            "mmr_inst_register_texture_memory": "Instancing",
            "mmr_inst_set_archetype_material": "Instancing",
            "mmr_inst_set_archetype_clips": "Instancing",
            "mmr_inst_set_archetype_lod_mesh": "Instancing",
            "mmr_inst_set_cull_lod_config": "Instancing",
            "mmr_inst_set_projectile_style": "Instancing",
            "mmr_inst_register_short_circuit_sig": "Instancing",
            "mmr_inst_clear_short_circuit_sigs": "Instancing",
            "mmr_skin_init": "Instancing",
            "anim_hook_install": "AnimHook",
            "mmr_engine_bake_glb_vat_multi_clip": "Core",
            "mmr_fx_set_v050_config": "ModernFX",
            "mmr_fx_get_v050_config": "ModernFX",
            "mmr_fx_load_lut_strip_memory": "ModernFX",
            "mmr_fx_set_decal_style": "ModernFX",
            "mmr_fx_register_decal_texture_memory": "ModernFX",
            "mmr_fx_submit_distortion_quad": "ModernFX",
            "mmr_fx_set_active_unit_context": "ModernFX",
            "mmr_fx_get_v050_stats_json": "ModernFX",
            "mmr_w3ui_render": "ImGui",
            "w3ui_draw": "ImGui",
        }
        covered_prefixes = set()
        for prefix, expected_group in stubs.PREFIX_GROUPS:
            rep = prefix + "sample"
            self.assertEqual(stubs.classify_group(rep), expected_group)
            covered_prefixes.add(prefix)
        self.assertEqual(len(covered_prefixes), len(stubs.PREFIX_GROUPS))

        for name, expected_group in samples.items():
            grp = stubs.classify_group(name)
            self.assertNotEqual(grp, "Other", f"{name} classified as Other")
            self.assertEqual(grp, expected_group)

    def test_fixed_width_integer_mappings(self) -> None:
        manifest = {
            "sdk_version": "0.5.0",
            "abi_version": 5,
            "capabilities": ["v0.5.0"],
            "exports": [
                {
                    "name": "mmr_fx_set_active_unit_context",
                    "return_type": "int32_t",
                    "calling_convention": "cdecl",
                    "parameters": [
                        {"name": "unit_id", "type": "uint32_t"},
                        {"name": "team_id", "type": "uint16_t"},
                        {"name": "lod", "type": "uint8_t"},
                        {"name": "bias", "type": "int8_t"},
                        {"name": "tag_ptr", "type": "uintptr_t"},
                    ],
                }
            ],
        }
        rendered = stubs.generate_chinese_stubs(manifest)
        self.assertIn("def mmr_fx_set_active_unit_context(unit_id: int, team_id: int, lod: int, bias: int, tag_ptr: int) -> int:", rendered["mmr_engine.pyi"])
        self.assertIn("---@param unit_id integer", rendered["mmr_engine.lua"])
        self.assertIn("---@return integer", rendered["mmr_engine.lua"])
        self.assertIn("native mmr_fx_set_active_unit_context takes integer unit_id, integer team_id, integer lod, integer bias, integer tag_ptr returns integer", rendered["mmr_engine.j"])


if __name__ == "__main__":
    unittest.main()
