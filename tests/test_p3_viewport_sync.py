import math
import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from war3py_studio.core.bridge_client import StudioBridgeClient, dx11_fields
from war3py_studio.core.render_scene_doc import VOLUME_DEFAULTS, volume_value


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.client = StudioBridgeClient()
        self.sent = []
        self.client.send = lambda msg: self.sent.append(msg) or True

    def test_commands(self):
        c = self.client
        self.assertTrue(c.send_p3_config({"grass": True, "grass_height": .35}))
        self.assertTrue(c.send_depth_decal(1, (1, 2, 3), (4, 5, 6), shape=2))
        self.assertTrue(c.send_camera_sync(eye=[1, 2, 3], target=[0]*3))
        self.assertEqual(self.sent[-1]["cmd"]["up"], [0, 0, 1])
        self.assertTrue(c.send_camera_sync(active=False))
        self.assertTrue(c.request_camera_sync())
        self.assertTrue(c.send_sequencer_load({"keyframes": [{"t": 0}]}))
        self.assertTrue(c.send_sequencer_play(from_t=0, loop=False))
        self.assertTrue(c.send_sequencer_pause(False))
        self.assertTrue(c.send_sequencer_seek(1.5))
        self.assertTrue(c.send_sequencer_stop())
        self.assertTrue(c.request_sequencer_status())
        self.assertTrue(all(m["type"] == "re_exec_json" for m in self.sent))
        self.assertEqual([m["cmd"]["op"] for m in self.sent], [
            "set_p3_config", "upsert_depth_decal", "camera_sync_set", "camera_sync_set",
            "camera_sync_get", "sequencer_load", "sequencer_play", "sequencer_pause",
            "sequencer_seek", "sequencer_stop", "sequencer_status"])

    def test_invalid(self):
        c = self.client
        cyclic = {"op": "test"}
        cyclic["child"] = cyclic
        for cmd in (cyclic, {}, {"op": " "}, {"op": "x", "v": [math.inf, math.nan]}):
            self.assertFalse(c.send_re_exec_json(cmd))
        self.assertFalse(c.send_camera_sync(eye=[0]*3, target=[1]*3, fov_y_deg=111))
        self.assertFalse(c.send_depth_decal(0, [0]*3, [1]*3))
        self.assertFalse(c.send_p3_config({"grass_density": 1.1}))
        self.assertFalse(c.send_sequencer_seek(math.nan))
        self.assertFalse(self.sent)

    def test_ack(self):
        c = self.client
        for op in ("camera_sync_get", "sequencer_status"):
            c._dispatch_msg(dict(type="re_exec_json_ack", op=op, ok=True, error="", result={"t": 1}))
        self.assertEqual(c.get_last_re_exec_result()["op"], "sequencer_status")
        c.get_last_re_exec_result("camera_sync_get")["result"].clear()
        self.assertEqual(c.get_last_re_exec_result("camera_sync_get")["result"], {"t": 1})

    def test_stats(self):
        dx = dict(terrain_tris_visible=100, cliff_tris_visible=20, terrain_chunks_total=11,
                  terrain_chunks_culled=2, crowd_lod_units=6, crowd_pose_hits=4, grass_blade_total=2**40,
                  grass_bender_count=5, grass_active=True, ssr_active=False, sequencer_playing=True,
                  cam_eye=[-2, 3, 4], cam_focus=[0]*3, gpu_pass_us={"grass": 45})
        self.client._dispatch_msg({"type": "re_stats", "stats": {"dx11": dx}})
        row = self.client.fetch_v060_telemetry()
        for k, v in dx.items():
            self.assertEqual(row[k], v)
        self.assertNotIn("cam_eye", dx11_fields({"cam_eye": [1, 2, math.nan]}))

    def test_volume(self):
        for k, default, high in (("grass_enabled", 1, 1), ("ssr_enabled", 1, 1),
                                 ("grass_density", .75, 1), ("grass_wind_strength", 1, 3),
                                 ("grass_blade_height", 1, 2.2), ("ssr_strength", .75, 2)):
            self.assertEqual(VOLUME_DEFAULTS[k], default)
            self.assertEqual(volume_value(k, math.nan), default)
            self.assertEqual(volume_value(k, 99), high)


class ViewportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_ray(self):
        from war3py_studio.qt_ui.studio_viewport_core import screen_uv_to_world_pos as pick
        eye, focus = (0, -10, 10), (0, 0, 0)
        self.assertAlmostEqual(pick(.5, .5, eye, focus, 42, 1)[1], 0)
        self.assertAlmostEqual(pick(.5, .5, eye, focus, 42, 1, lambda x, y: 3)[1], -3)
        self.assertGreater(pick(.75, .5, eye, focus, 42, 1)[0], 0)
        for target in (eye, (0, 0, 10), (0, 0, 11), (0, math.inf, 0)):
            self.assertIsNone(pick(.5, .5, eye, target, 42, 1))
        self.assertIsNone(pick(math.nan, .5, eye, focus, 42, 1))
        self.assertIsNone(pick(.5, .5, eye, focus, 42, 0))

    def test_pick_drag_camera(self):
        from PySide6.QtGui import QPixmap
        from war3py_studio.qt_ui.studio_viewport_core import Dx11LivePreviewHost
        bridge = Mock(connected=True)
        bridge.get_re_stats.return_value = {"dx11": {"cam_eye": [0, -10, 10], "cam_focus": [0]*3}}
        setter = Mock()
        host = Dx11LivePreviewHost(lambda: bridge, set_camera=setter,
                                   get_camera=lambda: ([1]*3, [0]*3, 42))
        self.addCleanup(host.shutdown)
        host.push_camera()
        host.pull_camera()
        setter.assert_called_once_with((0, -10, 10), (0, 0, 0), 42)
        host.release_camera()
        bridge.send_camera_sync.assert_called_with(active=False)
        host._pixmap = QPixmap(320, 180)
        events = []
        host.world_picked.connect(lambda *args: events.append(args))
        for index in (1, 2, 3):
            host.tool_mode.setCurrentIndex(index)
            host._pick_world(.5, .5, False)
            host._pick_world(.6, .5, True)
        self.assertEqual(len(events), 6)
        self.assertTrue(events[-1][-1])
        calls = bridge.send_depth_decal.call_args_list
        self.assertEqual(calls[0].args[0], calls[1].args[0])
        self.assertEqual(bridge.send_re_light_update.call_count, 2)
        self.assertEqual(bridge.send_re_mmrfx_reload.call_count, 2)

    def test_orbit_roundtrip(self):
        from PySide6.QtWidgets import QWidget
        from war3py_studio.qt_ui.studio_viewport_core import (
            Dx11LivePreviewHost, StudioWorld3DPreviewHost, terrain)
        parent = QWidget()
        self.addCleanup(parent.deleteLater)
        world = StudioWorld3DPreviewHost(lambda: None, parent=parent)
        world._view = terrain.TerrainGLWidget(world)
        host = Dx11LivePreviewHost(lambda: None, parent=parent)
        self.addCleanup(host.shutdown)
        host._position_studio((40, -70, 85), (5, 15, 10), 48.)
        eye, focus, fov = host._studio_camera()
        self.assertLess(math.dist(eye, (40, -70, 85)), .001)
        self.assertEqual(focus, [5, 15, 10])
        self.assertEqual(fov, 48.)

    def test_panel(self):
        from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel
        panel = QtRenderProfilerPanel()
        self.addCleanup(panel.cleanup)
        passes = {str(i): i for i in range(14)}
        passes["grass"] = 75
        panel.update_telemetry(dict(gpu_pass_us=passes, ssr_active=True, grass_blade_total=900))
        self.assertEqual(len(panel.pass_bar.timings), 15)
        self.assertIn("GPU草地", panel.cards["passes"].text())
        self.assertIn("SSR 开", panel.cards["stats"].text())
