import base64
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication

from war3py_studio.core import bridge_client, mmrfx_composer, render_preset_library, vfx_ultimate_pack
from war3py_studio.qt_ui import render_profiler_panel, render_telemetry_charts, vfx_composer_widget
from war3py_studio.qt_ui.live_console_dialog import QtLiveConsoleDialog


class StudioRedTeamFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_bridge_command_adapter_and_destroy(self):
        client = bridge_client.StudioBridgeClient()
        sent = []
        client.connected = True
        client.send = lambda payload: sent.append(payload) or True
        self.assertTrue(client.send_command("render.test", {"value": 3}))
        self.assertEqual(sent, [{"type": "render.test", "value": 3}])
        wake_r, wake_w = client._wake_r, client._wake_w
        client.destroy()
        self.assertTrue(wake_r.fileno() < 0)
        self.assertTrue(wake_w.fileno() < 0)

    def test_render_preset_recursive_validation_merge_and_unique_temp(self):
        preset = json.loads(json.dumps(render_preset_library.PRESET_LIBRARY["EmeraldForest"]))
        preset["day_night"]["nested"] = {"weights": [0.1, 0.2]}
        valid, errors = render_preset_library.validate_preset(preset)
        self.assertTrue(valid, errors)
        preset["day_night"]["nested"]["weights"][1] = math.nan
        self.assertFalse(render_preset_library.validate_preset(preset)[0])
        base = render_preset_library.get_preset("EmeraldForest")
        merged = render_preset_library.merge_preset_diff(base, {"day_night": {"nested": {"phase": 2}}})
        self.assertEqual(merged["day_night"]["nested"]["phase"], 2)
        with tempfile.TemporaryDirectory() as directory:
            path = render_preset_library.save_user_preset(base, directory, "redteam")
            self.assertTrue(path.exists())
            self.assertFalse(list(Path(directory).glob("*.tmp")))

    def test_mmrfx_exact_constraints_depth_and_serialization(self):
        doc = mmrfx_composer.build_mmrfx_v2_doc("redteam", emitters=[{}], meta={"size_hint": -1})
        result = mmrfx_composer.validate_mmrfx_v2_doc(doc)
        self.assertTrue(result.ok, result.errors)
        doc["sub_emitters"] = [
            {"name": "a", "children": ["b"]},
            {"name": "b", "children": ["c"]},
            {"name": "c", "children": []},
        ]
        self.assertTrue(mmrfx_composer.validate_mmrfx_v2_doc(doc).ok)
        doc["sub_emitters"].append({"name": "d", "children": ["a"]})
        doc["sub_emitters"][0]["children"] = ["b", "d"]
        self.assertFalse(mmrfx_composer.validate_mmrfx_v2_doc(doc).ok)
        doc["sub_emitters"] = [{"name": "a", "children": []}]
        self.assertLessEqual(len(mmrfx_composer.serialize_mmrfx_v2(doc, indent=0)), mmrfx_composer.MMRFX_MAX_ASSET_BYTES)

    def test_vfx_peak_overdraw_includes_non_emitters(self):
        doc = vfx_ultimate_pack.get_vfx_blueprint("apocalypse_meteor_cataclysm")
        for layer in doc["layers"]:
            if layer.get("type") in {"ribbon", "beam", "ring"}:
                layer["overdraw_factor"] = 100.0
        profile = vfx_ultimate_pack.profile_vfx_blueprint(doc)
        self.assertGreater(profile.peak_overdraw, 1.0)
        scaled = vfx_ultimate_pack.scale_blueprint_for_tier(doc, "low")
        self.assertEqual(len(scaled["dynamic_lights"]), len(scaled["light_envelopes"]))

    def test_telemetry_percentage_ms_and_bounded_load_data(self):
        chart = render_telemetry_charts.QtRenderTelemetryCharts()
        chart.push_sample({"stateguard_reduction_pct": 0.5, "gpu_pass_us_p50": 1200, "gpu_pass_us_p95": 2400})
        summary = chart.latest_summary()
        self.assertEqual(summary["stateguard_reduction_pct"], 0.5)
        self.assertEqual(summary["gpu_pass_unit"], "ms")
        self.assertAlmostEqual(summary["gpu_pass_ms_p95"], 2.4)
        chart.deleteLater()

    def test_vfx_ranges_and_builtin_recipe_loading(self):
        widget = vfx_composer_widget.QtVfxComposerWidget()
        widget._set_layer_value("speed", 12.0)
        self.assertIsInstance(widget.export_document()["layers"][0]["speed"], list)
        self.assertEqual(len(widget.export_document()["layers"][0]["speed"]), 2)
        self.assertTrue(widget.load_builtin_template())
        widget.deleteLater()

    def test_profiler_export_audit_and_cleanup(self):
        panel = render_profiler_panel.QtRenderProfilerPanel()
        panel.update_telemetry({"fps": 120.0, "frame_ms": 8.33, "vram_mb": 42.0, "pass_timings_us": {"vfx": 450.0}})
        with tempfile.TemporaryDirectory() as directory:
            out_json = Path(directory) / "audit.json"
            out_md = Path(directory) / "audit.md"
            self.assertTrue(panel.save_performance_audit_json(str(out_json)))
            self.assertTrue(panel.save_performance_audit_markdown(str(out_md)))
            self.assertEqual(json.loads(out_json.read_text(encoding="utf-8"))["sample_count"], 1)
        panel.cleanup()
        panel.deleteLater()

    def test_live_console_cleanup_destroys_bridge(self):
        dialog = QtLiveConsoleDialog(port=1)
        dialog.bridge.destroy = Mock(wraps=dialog.bridge.destroy)
        dialog._cleanup()
        dialog.bridge.destroy.assert_called_once_with()
        dialog.deleteLater()

    def test_five_hardware_tiers_contract(self):
        profiles = render_preset_library.HARDWARE_TIERS
        numbered = {name: profile for name, profile in profiles.items() if name != "auto"}
        self.assertEqual([numbered[name]["value"] for name in (
            "tier0_nogpu_safe", "tier1_sm2", "tier2_low_igpu", "tier3_high", "tier4_ultra",
        )], [0, 1, 2, 3, 4])
        self.assertEqual(numbered["tier0_nogpu_safe"]["vram_budget_mib"], 0)
        self.assertEqual(numbered["tier4_ultra"]["vram_budget_mib"], 80)

    def test_opengl_fallback_banner_is_noninteractive(self):
        with patch.object(render_profiler_panel, "QtRenderTelemetryCharts", None):
            panel = render_profiler_panel.QtRenderProfilerPanel()
            self.assertIsNone(panel.telemetry_charts)
            labels = [lbl.text() for lbl in panel.findChildren(render_profiler_panel.QLabel)]
            self.assertTrue(any("不可用" in t for t in labels))
            panel.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)
