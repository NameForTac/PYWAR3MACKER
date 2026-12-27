"""v0.8.0 contract, boundary, and offscreen smoke tests.

The suite deliberately exercises public contracts and data-shape invariants.  It does
not reach into private state from the parallel W19-W25 work streams.
"""
from __future__ import annotations

import json
import importlib
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest


STUDIO_ROOT = Path(__file__).resolve().parents[1]
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class V080BiomeAndLutTests(unittest.TestCase):
    def test_six_biomes_share_vram_budget_contract_and_five_tiers(self):
        from war3py_studio.core import render_preset_library as presets

        self.assertEqual(len(presets.list_biome_presets()), 6)
        self.assertEqual(set(presets.HARDWARE_TIER_VALUES.values()) - {-1}, set(range(5)))
        self.assertEqual(set(presets.VRAM_BUDGETS_MIB.values()), {0, 8, 24, 48, 80})
        for preset_id in presets.BIOME_PRESET_NAMES:
            preset = presets.get_preset(preset_id)
            self.assertEqual(preset["v080_config"]["hardware_budget_mib"], presets.VRAM_BUDGETS_MIB)
            for tier in range(5):
                exported = presets.export_map_render_config(preset_id, tier)
                self.assertEqual(exported["force_hw_tier"], tier)
                self.assertEqual(exported["vram_budget_mb"], presets.VRAM_BUDGETS_MIB[exported["hardware_tier"]])
        with self.assertRaises(ValueError):
            presets.export_map_render_config(presets.BIOME_PRESET_NAMES[0], True)
        with self.assertRaises(ValueError):
            presets.export_map_render_config(presets.BIOME_PRESET_NAMES[0], 5)

    def test_lut_identity_range_and_png_export(self):
        from war3py_studio.core import lut_baker as lut

        for name in lut.BUILTIN_LUT_NAMES:
            rgba = lut.get_builtin_lut_rgba(name)
            self.assertEqual(len(rgba), lut.LUT_RGBA_BYTES)
            for channel in lut.apply_lut_rgba_to_rgb(rgba, 0.0, 0.0, 0.0):
                self.assertGreaterEqual(channel, 0.0)
                self.assertLessEqual(channel, 1.0)

        cube_rows = [
            "TITLE \"identity\"",
            "LUT_3D_SIZE 2",
            "DOMAIN_MIN 0 0 0",
            "DOMAIN_MAX 1 1 1",
            "0 0 0", "0 0 1", "0 1 0", "0 1 1",
            "1 0 0", "1 0 1", "1 1 0", "1 1 1",
        ]
        grid = lut.resample_lut_3d_to_16(lut.parse_cube_text("\n".join(cube_rows)))
        packed = lut.pack_lut_256x16_rgba(grid)
        self.assertEqual(len(packed), lut.LUT_RGBA_BYTES)
        unpacked = lut.unpack_lut_256x16_rgba(packed)
        self.assertEqual(len(unpacked), 16 * 16 * 16)
        self.assertEqual(lut.apply_lut_rgba_to_rgb(packed, 0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        for agx in (False, True):
            generated = lut.generate_parametric_lut_rgba(agx=agx, fow_guard=True)
            sample = lut.apply_lut_rgba_to_rgb(generated, 0.37, 0.52, 0.81)
            self.assertTrue(all(math.isfinite(value) and 0.0 <= value <= 1.0 for value in sample))
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "identity.png"
            lut.export_lut_strip_png(packed, output)
            raw = output.read_bytes()
            self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertIn(b"IHDR", raw[:32])

    def test_biome_and_lut_reject_empty_nan_and_corrupt_inputs(self):
        from war3py_studio.core import lut_baker as lut
        from war3py_studio.core import render_preset_library as presets

        for preset_id in ("", "missing", None):
            with self.assertRaises((AttributeError, KeyError, TypeError, ValueError)):
                presets.get_preset(preset_id)
        for tier in (-2, -1, None, float("nan"), "0", True):
            with self.assertRaises((TypeError, ValueError, KeyError)):
                presets.export_map_render_config(presets.BIOME_PRESET_NAMES[0], tier)

        for cube_text in (
            "",
            "LUT_3D_SIZE 0",
            "LUT_3D_SIZE 2\n0 0 NaN",
            "LUT_3D_SIZE 2\n0 0 0\n0 0 1",
        ):
            with self.assertRaises((TypeError, ValueError)):
                lut.parse_cube_text(cube_text)
        with self.assertRaises((TypeError, ValueError, IndexError)):
            lut.unpack_lut_256x16_rgba(b"")
        with self.assertRaises((TypeError, ValueError, IndexError)):
            lut.apply_lut_rgba_to_rgb(b"", float("nan"), 0.0, 0.0)
        with self.assertRaises((KeyError, TypeError, ValueError)):
            lut.get_builtin_lut_rgba("")


class V080MmrfxAndAssetTests(unittest.TestCase):
    @staticmethod
    def _pack_glb(document: dict, blob: bytes = b"\x00\x00\x00\x00") -> bytes:
        blob = blob + b"\0" * ((4 - len(blob) % 4) % 4)
        raw = json.dumps(document, separators=(",", ":")).encode("utf-8")
        raw = raw + b" " * ((4 - len(raw) % 4) % 4)
        total = 12 + 8 + len(raw) + 8 + len(blob)
        return (
            b"glTF" + struct.pack("<II", 2, total)
            + struct.pack("<II", len(raw), 0x4E4F534A) + raw
            + struct.pack("<II", len(blob), 0x004E4942) + blob
        )

    def test_mmrfx_v2_json_and_hdr_boundary(self):
        from war3py_studio.core import mmrfx_composer as mmrfx

        document = mmrfx.build_mmrfx_v2_doc(
            "boundary",
            emitters=({"burst": 2, "rate": 1.0, "hdr_intensity": 4.5},),
        )
        self.assertEqual(document["schema_version"], 2)
        self.assertTrue(document["layers"])
        result = mmrfx.validate_mmrfx_v2_doc(document)
        self.assertTrue(result.ok, result.errors)
        from war3py_studio.core import efk_baker
        validate_mmrfx_v2 = efk_baker.validate_mmrfx_v2
        efk_document = {**document, "vfx_version": efk_baker.VFX_V2_VERSION}
        self.assertEqual(validate_mmrfx_v2(efk_document), [])
        serialized = mmrfx.serialize_mmrfx_v2(document)
        self.assertEqual(json.loads(serialized)["schema_version"], 2)
        self.assertLessEqual(mmrfx.estimate_mmrfx_memory_bytes(document), mmrfx.MMRFX_MAX_ASSET_BYTES)
        invalid = json.loads(serialized)
        invalid["layers"][0]["hdr_intensity"] = 4.5001
        invalid["vfx_version"] = efk_baker.VFX_V2_VERSION
        self.assertTrue(any("hdr_intensity" in error for error in validate_mmrfx_v2(invalid)))
        invalid["textures"] = [{"path": "../escape.png"}]
        self.assertTrue(any("path" in error for error in mmrfx.validate_mmrfx_v2_doc(invalid).errors))

    def test_glb_pbr_texture_shapes_and_dxt_boundary_contract(self):
        from war3py_studio.core.gltf_importer import extract_pbr_material_descriptors, inspect_glb_bytes
        from war3py_studio.core.pbr_texture_baker import bake_pbr_from_rgba

        asset = {
            "asset": {"version": "2.0"},
            "buffers": [{"byteLength": 4}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 4}],
            "accessors": [],
            "textures": [{"source": 0}],
            "images": [{"bufferView": 0, "mimeType": "image/png"}],
            "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        }
        summary = inspect_glb_bytes(self._pack_glb(asset))
        self.assertEqual(summary.embedded_textures, 1)
        slots = extract_pbr_material_descriptors(asset)[0]
        self.assertTrue({"albedo", "normal", "metallic_roughness", "emissive"}.issubset(slots))
        baked = bake_pbr_from_rgba(bytes([128, 128, 128, 255]) * 16, 4, 4)
        self.assertEqual(len(baked.normal_rgba), 4 * 4 * 4)
        self.assertEqual(len(baked.orm_rgba), 4 * 4 * 4)
        self.assertTrue(0.0 <= baked.mean_roughness <= 1.0)
        self.assertTrue(0.0 <= baked.mean_ao <= 1.0)
        with self.assertRaises(ValueError):
            inspect_glb_bytes(self._pack_glb({**asset, "images": [{"uri": "../escape.png"}]}))

    def test_gltf_y_up_pbr_physical_bounds_and_malformed_glb_contract(self):
        from war3py_studio.core.gltf_importer import (
            extract_pbr_material_descriptors,
            inspect_glb_bytes,
            validate_for_x64_renderer,
        )

        descriptor = extract_pbr_material_descriptors({
            "materials": [{
                "pbrMetallicRoughness": {
                    "metallicFactor": 0.0,
                    "roughnessFactor": -1.0,
                },
            }],
            "textures": [],
        })[0]
        metallic_roughness = descriptor["metallic_roughness"]
        self.assertGreaterEqual(metallic_roughness["metallic_factor"], 0.0)
        self.assertLessEqual(metallic_roughness["metallic_factor"], 1.0)
        self.assertGreaterEqual(metallic_roughness["roughness_factor"], 0.0)
        self.assertLessEqual(metallic_roughness["roughness_factor"], 1.0)
        self.assertEqual(descriptor["up_axis"], "Y")

        positions = struct.pack(
            "<9f",
            0.0, 2.0, -10.0,
            1.0, 2.0, -10.0,
            0.0, 4.0, -10.0,
        )
        y_up_asset = {
            "asset": {"version": "2.0"},
            "buffers": [{"byteLength": len(positions)}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(positions)}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        }
        y_up_glb = self._pack_glb(y_up_asset, positions)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "y_up.glb"
            path.write_bytes(y_up_glb)
            report = validate_for_x64_renderer(path)
            self.assertEqual(report["grounding"]["source_up_axis"], "Y")
            self.assertAlmostEqual(report["grounding"]["source_min_y"], 2.0)
            self.assertAlmostEqual(report["grounding_offset"], -2.0)

            for malformed in (
                b"",
                b"glTF\x02\x00\x00\x00\x14\x00\x00\x00",
                y_up_glb[:-1],
                self._pack_glb({"asset": {"version": "2.0"}, "animations": [{"channels": None}]}),
            ):
                with self.assertRaises(ValueError):
                    inspect_glb_bytes(malformed)
                bad_path = Path(td) / "malformed.glb"
                bad_path.write_bytes(malformed)
                bounded_report = validate_for_x64_renderer(bad_path)
                self.assertFalse(bounded_report["passed"])
                self.assertTrue(bounded_report["errors"])

    def test_vfx_and_bcn_bakers_reject_nan_empty_and_corrupt_payloads(self):
        from war3py_studio.core import efk_baker, mmrfx_composer as mmrfx
        from war3py_studio.core.pbr_texture_baker import bake_pbr_from_rgba

        document = mmrfx.build_mmrfx_v2_doc(
            "adversarial",
            emitters=({"burst": 1, "rate": 1.0, "hdr_intensity": 1.0},),
        )
        document["layers"][0]["hdr_intensity"] = float("nan")
        self.assertTrue(mmrfx.validate_mmrfx_v2_doc(document).errors)
        valid_document = mmrfx.build_mmrfx_v2_doc(
            "version-boundary",
            emitters=({"burst": 1, "rate": 1.0, "hdr_intensity": 1.0},),
        )
        invalid_version = {**valid_document, "vfx_version": efk_baker.VFX_V2_VERSION, "schema_version": 99}
        self.assertTrue(efk_baker.validate_mmrfx_v2(invalid_version))

        for rgba, width, height in ((b"", 1, 1), (b"\0" * 3, 1, 1), (b"\0" * 16, 3, 3)):
            with self.assertRaises((TypeError, ValueError, IndexError)):
                bake_pbr_from_rgba(rgba, width, height)
        with self.assertRaises((TypeError, ValueError)):
            bake_pbr_from_rgba(b"\0" * 4, 0, 0)


class V080ProfilerAndDesyncTests(unittest.TestCase):
    def test_profiler_normalizes_nested_ten_pass_json_and_malformed_values(self):
        from war3py_studio.qt_ui.render_telemetry_charts import QtRenderTelemetryCharts as charts

        self.assertEqual(len(charts.PASS_TIMING_KEYS), 10)
        nested = {"telemetry": {"pass_timings_us": {key: index + 1 for index, key in enumerate(charts.PASS_TIMING_KEYS)}}}
        normalized = charts.normalize_pass_timings(nested)
        self.assertEqual(list(normalized), list(charts.PASS_TIMING_KEYS))
        percentages = charts.pass_timing_percentages(json.dumps(nested))
        self.assertAlmostEqual(sum(percentages.values()), 100.0, places=6)
        malformed = charts.normalize_pass_timings('{"pass_timings_us":{"csm":-3,"grass":NaN}}')
        self.assertTrue(all(value >= 0.0 and math.isfinite(value) for value in malformed.values()))
        alerts = charts.budget_alerts(3600.0, 7000.0, 1)
        self.assertTrue(alerts["alert"])
        self.assertTrue(alerts["evictions"])

    def test_profiler_handles_empty_zero_and_corrupt_payloads(self):
        from war3py_studio.qt_ui.render_telemetry_charts import QtRenderTelemetryCharts as charts

        empty = charts.normalize_pass_timings({})
        self.assertEqual(set(empty), set(charts.PASS_TIMING_KEYS))
        self.assertTrue(all(value == 0.0 for value in empty.values()))
        zero_json = json.dumps({"pass_timings_us": {key: 0.0 for key in charts.PASS_TIMING_KEYS}})
        percentages = charts.pass_timing_percentages(zero_json)
        self.assertTrue(all(math.isfinite(value) and value >= 0.0 for value in percentages.values()))
        for payload in (None, [], {"pass_timings_us": []}, "{bad"):
            normalized = charts.normalize_pass_timings(payload)
            self.assertTrue(all(math.isfinite(value) and value >= 0.0 for value in normalized.values()))

    def _snapshot_pair(self):
        frames_a = []
        frames_b = []
        for tick in range(12):
            base = {"tick": tick, "combined_hash64": 1000 + tick, "rng_seed": 7, "rng_calls": tick}
            frames_a.append(base)
            changed = dict(base)
            if tick >= 6:
                changed["combined_hash64"] += 99
            frames_b.append(changed)
        frames_b[6]["float_random_state"] = {"calls": 1}
        return {"frames": frames_a}, {"frames": frames_b}

    def test_desync_binary_hash_chain_and_common_cause_report(self):
        from war3py_studio.core.desync_diagnoser import (
            compare_deterministic_hash_chains,
            diagnose_desync_snapshots,
        )

        peer_a, peer_b = self._snapshot_pair()
        comparison = compare_deterministic_hash_chains(peer_a, peer_b)
        self.assertFalse(comparison["equal"])
        self.assertEqual(comparison["first_diverged_tick"], 6)
        self.assertGreaterEqual(comparison["binary_search_steps"], 1)
        report = diagnose_desync_snapshots(peer_a, peer_b)
        self.assertEqual(report.first_diverged_tick, 6)
        self.assertEqual(report.binary_search_first_diverged_tick, 6)
        self.assertEqual(report.root_cause_category, "floating_point_random_desync")
        self.assertTrue(report.automatic_attribution["detected"])
        self.assertIn("floating_point_random_desync", report.to_json())
        self.assertIn("hash-chain", report.to_markdown())

    def test_desync_attribution_for_camera_ui_and_handle_writeback(self):
        from war3py_studio.core.desync_diagnoser import diagnose_desync_snapshots

        def pair(marker):
            a = {"frames": [{"tick": 0, "combined_hash64": 1}]}
            b_frame = {"tick": 0, "combined_hash64": 2, marker: True}
            return a, {"frames": [b_frame]}

        camera_report = diagnose_desync_snapshots(*pair("local_camera_write"))
        self.assertEqual(camera_report.root_cause_category, "local_camera_side_effect")
        ui_report = diagnose_desync_snapshots(*pair("ui_state_write"))
        self.assertEqual(ui_report.root_cause_category, "local_ui_side_effect")
        handle_report = diagnose_desync_snapshots(*pair("handle_writeback"))
        self.assertEqual(handle_report.root_cause_category, "unsynchronized_handle_writeback")

    def test_desync_empty_single_mismatched_nan_and_corrupt_inputs(self):
        from war3py_studio.core.desync_diagnoser import compare_deterministic_hash_chains, diagnose_desync_snapshots

        empty = {"frames": []}
        self.assertTrue(compare_deterministic_hash_chains(empty, empty)["equal"])
        single = {"frames": [{"tick": 3, "combined_hash64": 1}]}
        self.assertEqual(compare_deterministic_hash_chains(empty, single)["first_diverged_tick"], 3)
        self.assertTrue(compare_deterministic_hash_chains(single, single)["equal"])
        earlier_missing = {"frames": [{"tick": 0, "combined_hash64": 1}, {"tick": 1, "combined_hash64": 2}, {"tick": 2, "combined_hash64": 3}]}
        later_diverged = {"frames": [{"tick": 0, "combined_hash64": 1}, {"tick": 2, "combined_hash64": 99}]}
        self.assertEqual(compare_deterministic_hash_chains(earlier_missing, later_diverged)["first_diverged_tick"], 1)
        with self.assertRaises(ValueError):
            compare_deterministic_hash_chains(
                [{"tick": 0, "combined_hash64": 1}, {"tick": 0, "combined_hash64": 2}],
                [{"tick": 0, "combined_hash64": 1}],
            )
        nan_a = {"frames": [{"tick": 0, "combined_hash64": 1, "telemetry": float("nan")}]}
        nan_b = {"frames": [{"tick": 0, "combined_hash64": 1, "telemetry": 0.0}]}
        report = diagnose_desync_snapshots(nan_a, nan_b)
        self.assertTrue(report.diverged)
        json.loads(report.to_json())
        with self.assertRaises(ValueError):
            compare_deterministic_hash_chains(
                '{"frames":[{"tick":0,"combined_hash64":1,"telemetry":NaN}]}',
                '{"frames":[{"tick":0,"combined_hash64":1,"telemetry":0}]}',
            )


class V080BenchmarkTests(unittest.TestCase):
    def test_percentile_precision_memory_peak_texture_rate_and_gate(self):
        from war3py_studio.core.benchmark_1000_map import (
            evaluate_regression_gate,
            summarize_render_benchmark,
        )

        samples = [
            {"frame_index": i, "frame_ms": value, "gpu_ms": value / 2, "memory_peak_mb": 10 + i, "texture_bytes": 100, "texture_budget_bytes": 120}
            for i, value in enumerate((1.0, 2.0, 3.0, 4.0))
        ]
        samples[-1]["texture_bytes"] = 200
        summary = summarize_render_benchmark(samples, budget_ms=8.0, memory_budget_mb=32.0)
        self.assertAlmostEqual(summary.frame_time_ms_p50, 2.5)
        self.assertAlmostEqual(summary.frame_time_ms_p95, 3.85)
        self.assertAlmostEqual(summary.frame_time_ms_p99, 3.97)
        self.assertEqual(summary.memory_peak_mb, 13.0)
        self.assertAlmostEqual(summary.texture_budget_violation_rate, 0.25)
        self.assertFalse(summary.regression_gate_passed)
        gate = evaluate_regression_gate(summary, memory_budget_mb=32.0, max_texture_violation_rate=0.0)
        self.assertFalse(gate["passed"])
        self.assertTrue(gate["reasons"])

    def test_benchmark_empty_single_nan_and_metric_export_edges(self):
        from war3py_studio.core.benchmark_1000_map import (
            Benchmark1000Spec,
            RenderBenchmarkRecorder,
            summarize_render_benchmark,
        )

        empty = summarize_render_benchmark([])
        self.assertFalse(empty.regression_gate_passed)
        self.assertEqual(empty.sample_count, 0)
        single = summarize_render_benchmark([{"frame_index": 0, "frame_ms": 2.0, "gpu_ms": 1.0, "cpu_ms": 0.5, "csm_shadow_ms": 0.25, "water_reflection_ms": 0.1, "texture_bytes": 8, "texture_budget_bytes": 16}])
        self.assertEqual(single.gpu_pass_ms_p99, 1.0)
        self.assertEqual(single.cpu_submit_ms_avg, 0.5)
        self.assertEqual(single.texture_bytes_avg, 8.0)
        self.assertEqual(single.texture_budget_violation_count, 0)
        self.assertIn("gpu_pass_ms_p99", single.to_dict())
        for bad in (float("nan"), float("inf"), -1.0):
            with self.assertRaises((TypeError, ValueError)):
                summarize_render_benchmark([{"frame_index": 0, "frame_ms": bad, "gpu_ms": 1.0}])
        with self.assertRaises(ValueError):
            RenderBenchmarkRecorder(budget_ms=float("nan"))
        with self.assertRaises(ValueError):
            Benchmark1000Spec(unit_count=True)

    def test_small_abba_run_exposes_gate_and_percentiles(self):
        from war3py_studio.core.benchmark_1000_map import Benchmark1000Spec, run_abba_benchmark

        report = run_abba_benchmark(
            Benchmark1000Spec(unit_count=32, projectile_count=16, decal_count=2, floating_text_count=4, ticks=4),
            long_run_ticks=30,
        )
        self.assertEqual([phase.phase for phase in report.phases], ["A1", "B1", "B2", "A2"])
        self.assertTrue(all(phase.p99_1pct_low_ms >= phase.p95_frame_ms for phase in report.phases))
        self.assertIn("regression_gate", report.render_pipeline_metrics)
        self.assertGreaterEqual(report.long_run_peak_mem_mb, 0.0)
        self.assertIn("optimized_summary", report.render_pipeline_metrics)
        self.assertEqual(
            report.render_pipeline_metrics["regression_gate_passed"],
            report.render_pipeline_metrics["regression_gate"]["passed"],
        )
        json.dumps(report.to_dict())

    def test_mode3_x64_4096_profile_is_deterministic_and_in_bounds(self):
        from war3py_studio.core.benchmark_1000_map import v200_x64_4096_unit_profile

        profile = v200_x64_4096_unit_profile(unit_count=4096, lookup_queries=64, iterations=1)
        self.assertEqual(profile["mode"], 3)
        self.assertEqual(profile["architecture"], "x64")
        self.assertEqual(profile["architecture_bits"], 64)
        self.assertEqual(profile["lookup_key_bits"], 64)
        self.assertEqual(profile["unit_count"], 4096)
        self.assertEqual(profile["out_of_bounds_count"], 0)
        self.assertEqual(profile["snapshot_bytes"], 4096 * profile["stride_bytes"])
        self.assertTrue(profile["passed"])
        self.assertLess(profile["coord_min"][0], profile["coord_bounds"]["x"][1])
        self.assertLess(profile["coord_max"][1], profile["coord_bounds"]["y"][1])
        with self.assertRaises(ValueError):
            v200_x64_4096_unit_profile(unit_count=8, stride_bytes=25)


class V080QtOffscreenSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtWidgets import QApplication
        except Exception as exc:  # pragma: no cover - environment-dependent
            cls.qt_error = exc
            cls.app = None
            return
        cls.qt_error = None
        cls.app = QApplication.instance() or QApplication([])

    @unittest.skipUnless(True, "runtime skip is handled in setUpClass")
    def test_core_panels_construct_offscreen_and_grab(self):
        if self.app is None:
            self.skipTest(f"PySide6 unavailable: {self.qt_error}")
        from war3py_studio.qt_ui.lut_editor_widget import QtLutEditorWidget
        from war3py_studio.qt_ui.modern_lookdev_panel import QtModernLookdevPanel
        from war3py_studio.qt_ui.scene_lookdev_panel import QtSceneLookdevPanel
        from war3py_studio.qt_ui.vfx_composer_widget import QtVfxComposerWidget
        from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel

        class Bridge:
            def send_command(self, *_args, **_kwargs):
                return True

            def send_render_params_batch(self, *_args, **_kwargs):
                return True

        widgets = [
            QtLutEditorWidget(Bridge()),
            QtModernLookdevPanel(Bridge()),
            QtSceneLookdevPanel(Bridge()),
            QtVfxComposerWidget(Bridge()),
            QtRenderProfilerPanel(Bridge()),
        ]
        try:
            for widget in widgets:
                widget.show()
                self.app.processEvents()
                image = widget.grab()
                self.assertGreater(image.width(), 0)
                self.assertGreater(image.height(), 0)
            profiler = widgets[-1]
            profiler.update_profiler({"pass_timings_us": {"csm": 12.0, "aa": 3.0}, "vram_mb": 24.0})
            self.assertEqual(profiler.telemetry_charts.sample_count(), 1)
            vfx_widget = widgets[3]
            for method_name in ("load_document", "set_document", "load_timeline", "set_timeline"):
                method = getattr(vfx_widget, method_name, None)
                if callable(method):
                    for payload in ({}, {"layers": []}, {"layers": [{"timeline": [{"time": float("nan")}]}]}):
                        try:
                            method(payload)
                        except (TypeError, ValueError, RuntimeError, KeyError):
                            pass
            vfx_image = vfx_widget.grab()
            self.assertGreater(vfx_image.width(), 0)
            self.assertGreater(vfx_image.height(), 0)
        finally:
            for widget in widgets:
                stop = getattr(widget, "stop_timers", None)
                if callable(stop):
                    stop()
                widget.deleteLater()
            self.app.processEvents()

    def test_terrain_gl_offscreen_adversarial_smoke(self):
        if self.app is None:
            self.skipTest(f"PySide6 unavailable: {self.qt_error}")

        terrain_type = None
        for module_name, class_name in (
            ("war3py_studio.qt_ui.terrain_gl_widget", "QtTerrainGLWidget"),
            ("war3py_studio.qt_ui.terrain_gl_view", "QtTerrainGLView"),
            ("war3py_studio.qt_ui.terrain_viewport", "QtTerrainViewport"),
        ):
            try:
                module = importlib.import_module(module_name)
            except (ImportError, OSError):
                continue
            candidate = getattr(module, class_name, None)
            if candidate is not None:
                terrain_type = candidate
                break
        if terrain_type is None:
            self.skipTest("terrain GL widget is not available in this build")

        try:
            widget = terrain_type()
        except (RuntimeError, TypeError) as exc:
            self.skipTest(f"terrain GL widget requires unavailable constructor arguments: {exc}")
        try:
            resize = getattr(widget, "resize", None)
            if callable(resize):
                resize(64, 64)
            widget.show()
            self.app.processEvents()
            try:
                image = widget.grab()
            except RuntimeError as exc:
                self.skipTest(f"terrain GL offscreen context unavailable: {exc}")
            self.assertGreater(image.width(), 0)
            self.assertGreater(image.height(), 0)
            if callable(resize):
                resize(0, 0)
                self.app.processEvents()
            for method_name, payload in (
                ("set_heightmap", b""),
                ("set_terrain_data", {"heights": [float("nan"), float("inf")]}),
                ("update_terrain", None),
            ):
                method = getattr(widget, method_name, None)
                if callable(method):
                    try:
                        method(payload)
                    except (TypeError, ValueError, RuntimeError):
                        pass
        finally:
            stop = getattr(widget, "stop_timers", None)
            if callable(stop):
                stop()
            delete_later = getattr(widget, "deleteLater", None)
            if callable(delete_later):
                delete_later()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
