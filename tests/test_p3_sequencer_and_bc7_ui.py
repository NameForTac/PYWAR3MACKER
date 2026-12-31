"""Headless P3 UI and protocol regression tests."""
import json
import math
import unittest
from types import SimpleNamespace
from threading import Event
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QThreadPool, Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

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
