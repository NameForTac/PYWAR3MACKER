import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

# Windows needs native WGL even when the surface itself is offscreen.
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if os.name == "nt" else "offscreen")

from PySide6.QtGui import QOffscreenSurface, QOpenGLContext, QSurfaceFormat
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QFormLayout, QWidget
from war3py_studio.core.bridge_client import StudioBridgeClient, dx11_fields
from war3py_studio.core.render_scene_doc import RenderSceneDocument, VOLUME_FIELDS, volume_value
from war3py_studio.qt_ui import terrain_gl_pipeline as gl
from war3py_studio.qt_ui.scene_editor_page import QtRenderEnginePage
from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel


FIELDS = {
    "cloud_shadow_strength": (.32, 0., 1.),
    "cloud_shadow_scale": (.00055, .0001, .003),
    "cloud_shadow_speed": (.025, 0., .25),
    "ssgi_strength": (.38, 0., 1.5),
    "water_caustics_strength": (.55, 0., 1.5),
    "water_ripple_strength": (.75, 0., 2.),
    "distortion_strength": (1., 0., 2.5),
}


class P5Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.client = StudioBridgeClient()
        self.messages = []
        self.client.send = lambda msg: self.messages.append(msg) is None

    def test_volume_export(self):
        profile = dict.fromkeys(FIELDS, float("nan"))
        profile["reverb_preset"] = "forest"
        doc = RenderSceneDocument({"volumes": [{"id": "global", "profile": profile}]})
        result = json.loads(json.dumps(doc.export_data(), allow_nan=False))["volumes"][0]["profile"]
        self.assertEqual(result["reverb_preset"], 4.)
        for key, (default, low, high) in FIELDS.items():
            self.assertEqual(VOLUME_FIELDS[key], FIELDS[key])
            self.assertIs(type(result[key]), float)
            self.assertEqual(result[key], default)
            self.assertEqual(volume_value(key, float("inf")), default)
            self.assertEqual(volume_value(key, -1), low)
            self.assertEqual(volume_value(key, 10), high)
        for i, name in enumerate(("none", "open_field", "cathedral", "cavern", "forest")):
            self.assertEqual(volume_value("reverb_preset", name), float(i))
            self.assertEqual(volume_value("reverb_preset", i), float(i))

    def test_bridge(self):
        c = self.client
        items = [dict(x=1, y=2, z=3, text="-85")]
        self.assertTrue(c.set_p5_config({"ssgi_strength": .8}, cloud_shadow_speed=.1))
        self.assertTrue(c.send_re_spawn_floating_texts(items))
        self.assertTrue(c.send_re_clear_floating_texts())
        self.assertTrue(c.send_re_spawn_distortion_wave(1, 2, 3))
        self.assertTrue(c.send_re_clear_distortions())
        self.assertTrue(c.send_re_set_unit_visual_fx(unit_id=7, strength=.7))
        self.assertTrue(c.send_re_clear_unit_visual_fx())
        expected = [
            dict(op="set_p5_config", ssgi_strength=.8, cloud_shadow_speed=.1),
            dict(op="spawn_floating_texts", items=items), dict(op="clear_floating_texts"),
            dict(op="spawn_distortion_wave", x=1, y=2, z=3, radius=240., strength=1.,
                 duration=.9, kind="shockwave"),
            dict(op="clear_distortions"), dict(op="set_unit_visual_fx", unit_id=7, strength=.7),
            dict(op="clear_unit_visual_fx"),
        ]
        self.assertEqual(self.messages, [dict(type="re_exec_json", cmd=cmd) for cmd in expected])

    def test_invalid_commands(self):
        c = self.client
        for key, (_, low, high) in FIELDS.items():
            for bad in (low-1, high+1, float("nan"), float("inf"), True):
                self.assertFalse(c.set_p5_config({key: bad}))
        self.assertFalse(c.set_p5_config())
        self.assertFalse(c.set_p4_config(reverb_wet=.66))
        for items in (None, [], [{}], [{"text": " "}], [{"x": float("inf")}]):
            self.assertFalse(c.send_re_spawn_floating_texts(items))
        for kw in (dict(radius=0), dict(kind=" "), dict(duration=-1), dict(strength=float("nan"))):
            self.assertFalse(c.send_re_spawn_distortion_wave(1, 2, 3, **kw))
        self.assertFalse(c.send_re_set_unit_visual_fx())
        self.assertFalse(c.send_re_set_unit_visual_fx(op="other"))
        self.assertFalse(c.send_re_set_unit_visual_fx(color=[float("inf")]))
        self.assertFalse(self.messages)

    def test_inspector_and_flat_push(self):
        owner = QWidget()
        form = QFormLayout(owner)
        page = SimpleNamespace(selection=("volumes", "global"), current=lambda: {"profile": {}},
                               fields=form, options={}, number=QtRenderEnginePage.number,
                               connected=True, client=self.client, edit=Mock(), inspect_item=Mock())
        page.send = QtRenderEnginePage.send.__get__(page)
        for key in (*FIELDS, "reverb_wet"):
            default, low, high = VOLUME_FIELDS[key]
            QtRenderEnginePage.control(page, form, ("profile", key), default)
            spin = owner.findChild(QDoubleSpinBox, "volume_" + key)
            self.assertEqual((spin.value(), spin.minimum(), spin.maximum()), (default, low, high))
        QtRenderEnginePage._push_workshop(page, dict(ssgi_strength=.7, reverb_wet=.9))
        self.assertEqual([m["cmd"] for m in self.messages], [
            dict(op="set_p4_config", reverb_wet=.65), dict(op="set_p5_config", ssgi_strength=.7)])

    def test_combat_actions(self):
        page = SimpleNamespace(connected=True, client=self.client, _test_position=lambda: (1., 2., 80.))
        page.send = QtRenderEnginePage.send.__get__(page)
        QtRenderEnginePage._test_floating_text(page)
        QtRenderEnginePage._clear_p5(page)
        self.assertEqual(self.messages[0]["cmd"]["items"], [dict(text="-128", x=1., y=2., z=80.)])
        self.assertEqual([m["cmd"]["op"] for m in self.messages[1:]],
                         ["clear_floating_texts", "clear_distortions", "clear_unit_visual_fx"])

    def test_profiler(self):
        passes = dict.fromkeys([f"pass{i}" for i in range(17)] + ["float_text", "distortion"], 100)
        fields = dict(floating_text_active=8, distortion_active_count=3, unit_fx_active_count=7,
                      grass_near_count=12, grass_far_count=34, ssgi_active=True, cloud_shadow_active=False)
        data = dict(fields, gpu_pass_us=passes, gpu_timer_valid=True)
        result = dx11_fields(data)
        self.assertEqual(result["gpu_pass_us"], passes)
        self.assertEqual({k: result[k] for k in fields}, fields)
        panel = QtRenderProfilerPanel()
        self.addCleanup(panel.close)
        panel.update_telemetry(dict(type="re_stats", stats=dict(dx11=data)))
        self.assertEqual(panel.pass_bar.timings, passes)
        for name in passes:
            self.assertIn(name, panel.cards["passes"].text())
        for token in ("飘字 8", "扭曲 3", "单位状态 7", "近 LOD 12", "远 LOD 34", "SSGI 开", "云影 关"):
            self.assertIn(token, panel.cards["stats"].text())
        panel.pass_bar.resize(380, 12)
        image = panel.pass_bar.grab().toImage()
        for i, color in ((17, "#f59e0b"), (18, "#a855f7")):
            self.assertEqual(image.pixelColor(int((i+.5)*image.width()/19), 2).name(), color)

    def test_shader_source(self):
        self.assertTrue(gl._POST.startswith("#version 120"))
        self.assertIn(gl.P4_SURFACE, gl._POST)
        self.assertNotIn("1.08-p.y", gl._POST)
        self.assertIn("waterMask", gl._POST)
        self.assertIn("puddleMask", gl._POST)
        for key in FIELDS:
            self.assertRegex(gl._POST, rf"uniform float [^;]*\bu_{key}\b")
            self.assertGreater(gl._POST.count("u_"+key), 1)

    def test_shader_link(self):
        from PySide6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram
        fmt = QSurfaceFormat()
        fmt.setVersion(4, 6)
        fmt.setProfile(QSurfaceFormat.CompatibilityProfile)
        fmt.setOption(QSurfaceFormat.DeprecatedFunctions)
        ctx = QOpenGLContext()
        ctx.setFormat(fmt)
        if not ctx.create():
            self.skipTest("No desktop OpenGL context")
        surface = QOffscreenSurface()
        surface.setFormat(ctx.format())
        surface.create()
        if not ctx.makeCurrent(surface):
            self.skipTest("Cannot activate offscreen surface")
        try:
            program = QOpenGLShaderProgram()
            for stage, src in ((QOpenGLShader.Vertex, gl._SCREEN), (QOpenGLShader.Fragment, gl._POST)):
                self.assertTrue(program.addShaderFromSourceCode(stage, src), program.log())
            self.assertTrue(program.link(), program.log())
            for key in (*FIELDS, "ssr_enabled", "ssr_strength"):
                self.assertGreaterEqual(program.uniformLocation("u_"+key), 0)
            del program
        finally:
            ctx.doneCurrent()
            surface.destroy()
