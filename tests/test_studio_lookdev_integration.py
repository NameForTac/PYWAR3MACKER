import json
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from war3py_studio.core import render_preset_library
from war3py_studio.qt_ui.live_console_dialog import QtLiveConsoleDialog
from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel


class _Bridge:
    def __init__(self, connected=True):
        self.connected = connected
        self.calls = []

    def send_command(self, command, payload):
        self.calls.append((command, payload))
        return True


class StudioLookdevIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.bridge = _Bridge()
        self.panel = QtRenderProfilerPanel(self.bridge)

    def tearDown(self):
        self.panel.deleteLater()
        self.app.processEvents()

    def _load_modern(self):
        self.panel.tabs.setCurrentIndex(self.panel.tabs.count() - 1)
        self.app.processEvents()
        return self.panel._optional_tab_widgets["modern_lookdev"]

    def test_all_subtabs_and_modern_signal_forwarding(self):
        titles = [self.panel.tabs.tabText(i) for i in range(self.panel.tabs.count())]
        self.assertIn("Telemetry / Overview", titles)
        self.assertIn("Plan B v0.5.0", titles)
        self.assertIn("VFX v2", titles)
        self.assertIn("Next-gen LookDev", titles)
        modern = self._load_modern()
        received = []
        self.panel.lookdev_config_applied.connect(received.append)
        modern.apply_mood("frost_citadel")
        modern.set_split_compare(0.73)
        self.assertTrue(received)
        self.assertEqual(received[-1]["mood_id"], "frost_citadel")
        self.assertAlmostEqual(self.panel.split_compare_x, 0.73)
        self.assertEqual(self.bridge.calls[-1][0], "render.set_split_compare")

    def test_diablo4_lookdev_signal_carries_v060_and_hardware_contract(self):
        modern = self._load_modern()
        received = []
        self.panel.lookdev_config_applied.connect(received.append)
        config = modern.apply_mood("Diablo4_FracturedPeaks")
        self.assertTrue(received)
        self.assertEqual(received[-1], config)
        self.assertEqual(config["mood_id"], "Diablo4_FracturedPeaks")
        self.assertEqual(config["force_hw_tier"], 3)
        self.assertTrue(config["agx_tonemap"])
        for field in (
            "csm_shadow_strength", "pbr_strength", "aa_mode", "grass_density",
            "volumetric_light", "water_reflection",
        ):
            self.assertIn(field, config)
            self.assertTrue(isinstance(config[field], (int, float)))
        self.assertGreaterEqual(
            render_preset_library.get_preset("Diablo4_FracturedPeaks")["render_params"]["bloom_threshold"],
            1.25,
        )
        json.dumps(config, ensure_ascii=False, allow_nan=False)
        self.assertEqual(self.bridge.calls[-1][0], "render.apply_nextgen_lookdev")

    def test_pbr_bake_round_trip_dispatch(self):
        self._load_modern()
        result = self.panel.bake_pbr_texture(bytes((128, 128, 128, 255)), 1, 1)
        self.assertEqual((result.width, result.height), (1, 1))
        self.assertEqual(len(result.normal_rgba), 4)
        self.assertEqual(self.bridge.calls[-1][0], "render.pbr_bake_completed")
        self.assertEqual(self.bridge.calls[-1][1]["width"], 1)

    def test_eight_ultimate_vfx_preview_and_export(self):
        self._load_modern()
        names = [self.panel.ultimate_vfx_combo.itemText(i) for i in range(self.panel.ultimate_vfx_combo.count())]
        self.assertEqual(len(names), 8)
        for name in names:
            blueprint = self.panel.preview_vfx_pack(name)
            encoded = self.panel.export_vfx_pack(name)
            self.assertEqual(blueprint["name"], name)
            self.assertEqual(json.loads(encoded)["name"], name)
        self.assertEqual(self.bridge.calls[-1][0], "vfx.ultimate_export")

    def test_disconnected_console_degrades_and_cleans_up(self):
        dialog = QtLiveConsoleDialog(port=1)
        self.addCleanup(dialog.deleteLater)
        dialog._on_manual_disconnect()
        self.assertFalse(dialog.send_lookdev_command("render.apply_nextgen_lookdev", {"mood_id": "vanilla_mode_0"}))
        dialog._cleanup()
        dialog._cleanup()
        self.assertTrue(dialog._cleaned)
        self.assertFalse(dialog._reconn_timer.isActive())


if __name__ == "__main__":
    unittest.main(verbosity=2)
