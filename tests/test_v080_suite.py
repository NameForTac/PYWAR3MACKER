"""v0.8.0 contract, boundary, and offscreen smoke tests.

The suite deliberately exercises public contracts and data-shape invariants.  It does
not reach into private state from the parallel W19-W25 work streams.
"""
from __future__ import annotations

import json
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
        json.dumps(report.to_dict())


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
        finally:
            for widget in widgets:
                stop = getattr(widget, "stop_timers", None)
                if callable(stop):
                    stop()
                widget.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
