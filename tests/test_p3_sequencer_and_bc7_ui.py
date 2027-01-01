"""Headless P3 UI and protocol regression tests."""
import json
import math
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from threading import Event
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QThreadPool, Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from war3py_studio import runner
from war3py_studio.config import StudioConfig

from war3py_studio.qt_ui.cinematic_sequencer_widget import (
    CinematicDocument, CinematicSequencerWidget, evaluate_cinematic_track,
)
from war3py_studio.qt_ui.workbench_page import BcBakeDialog, bake_report, QtWorkbenchPage
from war3py_studio.qt_ui.scene_editor_page import QtRenderEnginePage, VOLUME_LABELS
from war3py_studio.qt_ui.vfx_workbench_page import VfxWorkbenchToolbar


class TestDocument(unittest.TestCase):
    def test_roundtrip(self):
        doc = CinematicDocument(keyframes=[dict(t=2, subtitle="开场"), dict(t=-1, audio_volume=8)])
        data = json.loads(json.dumps(doc.to_dict()))
        self.assertEqual(CinematicDocument.from_dict(data), doc)
        self.assertEqual(doc.keyframes[0]["audio_volume"], 1)
        self.assertEqual(doc.keyframes[0]["t"], 0)
        data["schema_version"] = 2
        with self.assertRaises(ValueError):
            CinematicDocument.from_dict(data)

    def test_invalid(self):
        for item in (dict(eye=[1]), dict(target=[1, 2, math.nan]), dict(t=math.inf),
                     dict(exposure=-math.inf), dict(audio_2d=1)):
            with self.assertRaises(ValueError):
                CinematicDocument(keyframes=[item])

    def test_interpolation(self):
        sample = evaluate_cinematic_track
        self.assertEqual(sample([], 0)["fov_y_deg"], 42)
        self.assertEqual(sample([dict(t=2)], 1)["t"], 2)
        keys = [dict(t=i, eye=[i*i, 0, 1]) for i in range(4)]
        self.assertAlmostEqual(sample(keys, 1.5)["eye"][0], 2.25)
        self.assertEqual(sample([{}, dict(roll_deg=3)], 0)["roll_deg"], 3)


class TestUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_transport(self):
        bridge = Mock()
        widget = CinematicSequencerWidget(bridge=bridge, camera_sampler=lambda: dict(eye=[1, 2, 3]))
        widget.capture()
        widget.duplicate()
        widget.change("eye", 9, 0)
        self.assertEqual(widget.doc.keyframes[0]["eye"], [1, 2, 3])
        widget.play()
        widget.seek(.45)
        bridge.send_sequencer_load.assert_called_once()
        bridge.send_sequencer_seek.assert_called_once_with(t=.45, keep_active=True, paused=True)
        widget.stop()
        bridge.send_sequencer_stop.assert_called_once()
        widget.remove()
        widget.remove()
        self.assertFalse(widget.panel.isEnabled())

    def test_drag_and_paint(self):
        widget = CinematicSequencerWidget(bridge=Mock())
        widget.example()
        widget.resize(820, 600)
        widget.show()
        self.app.processEvents()
        track = widget.track
        QTest.mousePress(track, Qt.LeftButton, pos=QPoint(54, 33))
        QTest.mouseMove(track, QPoint(80, 33))
        QTest.mouseRelease(track, Qt.LeftButton, pos=QPoint(80, 33))
        self.assertGreater(widget.doc.keyframes[0]["t"], 0)
        QTest.mouseClick(track, Qt.LeftButton, pos=QPoint(100, 100))
        widget.bridge.send_sequencer_seek.assert_called_once()
        widget.close()

    def test_report_and_worker(self):
        result = dict(exit_code=0, baked_count=1, uncompressed_rgba_bytes=4096, dds_bytes=1024)
        self.assertIn("75.0%", bake_report(result, 2))
        self.assertIn("无新增", bake_report(dict(result, uncompressed_rgba_bytes=0), 0))
        dialog = BcBakeDialog(Path("mock_project"))
        with patch("war3py_studio.core.bc_texture_baker.bake_project_textures", return_value=result) as bake:
            dialog.bake()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(5000))
            self.app.processEvents()
            bake.assert_called_once_with(Path("mock_project/assets"), max_dim=1024,
                                         threads=0, skip_existing=True)
        self.assertIn("75.0%", dialog.report.toPlainText())
        dialog.close()

    def test_destroy_during_bake(self):
        done = Event()
        started = Event()

        def slow(*args, **kwargs):
            started.set()
            done.wait(3)
            raise RuntimeError("mock failure")

        with patch("war3py_studio.core.bc_texture_baker.bake_project_textures", slow):
            dialog = BcBakeDialog(Path("mock_project"))
            dialog.setAttribute(Qt.WA_DeleteOnClose)
            dialog.open()
            dialog.bake()
            try:
                self.assertTrue(started.wait(2))
                dialog.close()
                QTest.qWait(10)
            finally:
                done.set()
                self.assertTrue(QThreadPool.globalInstance().waitForDone(5000))
            self.app.processEvents()

    def test_dxgi_budget_and_lru(self):
        from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel

        panel = QtRenderProfilerPanel()
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.cleanup)
        card = panel.cards["vram_mb"]
        mib = 1024**2
        legacy = dict(world_vram_bytes=8*mib, dedicated_vram_bytes=32*mib)
        panel.update_telemetry(legacy)
        self.assertIn("已用 8.0 MiB", card.text())
        self.assertIn("预算 32.0 MiB", card.text())
        panel.update_telemetry(dict(dx11=dict(legacy, vram_current_mb=10, vram_budget_mb=16,
                                             vram_pressure_level=2, lru_evictions=7)))
        panel.update_telemetry({"fps": 60})
        for part in ("已用 10.0 MiB", "预算 16.0 MiB", "L2", "LRU 淘汰 7 次"):
            self.assertIn(part, card.text())
        panel.update_telemetry(dict(legacy, vram_current_mb=math.nan, vram_usage_bytes=9*mib,
                                    vram_budget_bytes=0, lru_evictions=0, vram_pressure_level=0))
        self.assertIn("已用 9.0 MiB", card.text())
        self.assertIn("预算 0.0 MiB", card.text())
        self.assertNotIn("LRU", card.text())

    def test_bc_switches(self):
        cfg = StudioConfig()
        with (patch("war3py_studio.qt_ui.workbench_page.save_config") as save,
              patch.object(QtWorkbenchPage, "_refresh_lamps"),
              patch.object(QtWorkbenchPage, "_refresh_sdk_lamp")):
            page = QtWorkbenchPage(lambda: cfg, lambda: None)
            self.addCleanup(page.deleteLater)
            labels = [action.text() for action in page.btn_more_tools.menu().actions()]
            self.assertEqual(labels[labels.index("⚡ 一键烘焙 BC7/BC5/BC4 纹理") + 1],
                             "🧹 清理无源孤儿 .dds 缓存")
            self.assertTrue(page.bc_replace.isChecked() and page.chk_auto_bc_slim.isChecked())
            save.reset_mock()
            page.chk_auto_bc_slim.setChecked(False)
            self.assertFalse(page.bc_replace.isChecked())
            self.assertFalse(cfg.auto_bc_bake_on_pack or cfg.bc_replace_source_on_pack)
            page.bc_replace.trigger()
            self.assertTrue(page.chk_auto_bc_slim.isChecked())
            self.assertTrue(cfg.auto_bc_bake_on_pack and cfg.bc_replace_source_on_pack)
            cfg.auto_bc_bake_on_pack = cfg.bc_replace_source_on_pack = False
            page.refresh_from_cfg()
            self.assertFalse(page.bc_replace.isChecked() or page.chk_auto_bc_slim.isChecked())
            self.assertEqual(save.call_count, 2)

    def test_kk_skip(self):
        with TemporaryDirectory() as tmp:
            cfg = StudioConfig(project_dir=tmp, map_name="test")
            for platform in ("kk_platform", "standalone_127a"):
                with (patch.object(runner, "_read_project_target_platform", return_value=platform),
                      patch.object(runner, "load_project_meta", return_value=SimpleNamespace(
                          target_platform="kk_platform"))):
                    self.assertEqual(runner.maybe_auto_bake_bc_textures(cfg, Mock(), force=True),
                                     dict(skipped=True, reason="kk_platform"))

    def test_convert_bc_order(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "map").mkdir()
            (root / "map/war3map.w3i").touch()
            cfg = SimpleNamespace(map_lni_dir=root, project_path=root, w3pack_exe=root / "tool",
                                  map_w3x_path=root / "dev", map_slk_path=root / "release",
                                  w3pack_cache_dir=None)
            cfg.w3pack_exe.touch()
            calls = Mock()
            with (patch.object(runner, "maybe_auto_bake_bc_textures", calls.bake),
                  patch.object(runner, "_is_kk_project", return_value=False),
                  patch.object(runner, "_sync_baked_dds_to_lni", calls.sync),
                  patch.object(runner, "_stage_d4_assets", calls.stage),
                  patch.object(runner, "_auto_ensure_hd_minimap"),
                  patch.object(runner, "_run_w3pack_pack", calls.pack)):
                for mode in ("obj", "slk", "release"):
                    calls.reset_mock()
                    calls.bake.return_value = {}
                    runner.convert_map(cfg, mode, Mock())
                    self.assertEqual([c[0] for c in calls.mock_calls], ["bake", "sync", "stage", "pack"])
                    self.assertTrue(calls.pack.call_args.kwargs["bc_replace_source"])
                calls.bake.return_value = {"failed_count": 1}
                runner.convert_map(cfg, "obj", Mock())
                self.assertFalse(calls.pack.call_args.kwargs["bc_replace_source"])

    def test_build_release_bc_order(self):
        with TemporaryDirectory() as tmp:
            cfg = StudioConfig(project_dir=tmp, map_name="test", auto_bc_bake_on_pack=False)
            cfg.map_lni_dir.mkdir(parents=True)
            (Path(tmp) / "assets").mkdir()
            meta = SimpleNamespace(version="1", auto_bump_version=False, real_name="test",
                                   target_platform="standalone_127a")
            calls = Mock()
            calls.bake.return_value = {}
            calls.sync.return_value = 1  # Stop before native staging.
            with (patch.object(runner, "load_project_meta", return_value=meta),
                  patch.object(runner, "_auto_compile_blueprints", return_value=True),
                  patch.object(runner, "sync_static_terrain_height"),
                  patch("war3py_studio.obfuscation_plugin.load_release_obfuscation_plugin"),
                  patch("war3py_studio.path_sync.resolve_module_root", return_value=Path(tmp)),
                  patch.object(runner, "pack_release_dlls", return_value=(True, Path(tmp), None)),
                  patch.object(runner, "maybe_auto_bake_bc_textures", calls.bake),
                  patch.object(runner, "run_sync_assets", calls.sync)):
                runner.build_release(cfg, Mock(), None, True)
                self.assertEqual([c[0] for c in calls.mock_calls], ["bake", "sync"])
                self.assertTrue(calls.bake.call_args.kwargs["force"])
                calls.reset_mock()
                runner.build_release(cfg, Mock(), None, True, auto_bake_bc=False)
                meta.target_platform = "kk_platform"
                runner.build_release(cfg, Mock(), None, True)
                calls.bake.assert_not_called()
                self.assertEqual(calls.sync.call_count, 2)

    def test_release_opt_in(self):
        page = Mock()
        page._run_bg.side_effect = lambda title, fn: fn()
        options = []

        def release(cfg, on_log, out_w3x_holder, bc_replace_source=False):
            options.append(bc_replace_source)

        with patch("war3py_studio.qt_ui.workbench_page.runner.build_release", release):
            for enabled in (False, True):
                page.bc_replace.isChecked.return_value = enabled
                QtWorkbenchPage._on_release(page)
        self.assertEqual(options, [False, True])

    def test_camera_and_fields(self):
        page = Mock()
        page.world_3d.camera_state.return_value = dict(eye=[2, 3, 4], target=[0, 0, 0])
        self.assertEqual(QtRenderEnginePage.sample_camera(page)["eye"], [2, 3, 4])
        page.world_3d = SimpleNamespace(gl_view=SimpleNamespace(eye=[1, 2, 3], target=[0, 0, 0]))
        self.assertEqual(QtRenderEnginePage.sample_camera(page)["eye"], [1, 2, 3])
        for name in ("grass_enabled", "grass_density", "grass_wind_strength",
                     "grass_blade_height", "ssr_enabled", "ssr_strength"):
            self.assertIn(name, VOLUME_LABELS)

    def test_vfx_entry(self):
        toolbar = VfxWorkbenchToolbar(lambda: "project")
        with patch("war3py_studio.qt_ui.workbench_page.show_bc_bake") as show:
            toolbar.bake.click()
            show.assert_called_once_with(toolbar, "project")
