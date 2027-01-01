import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton, QSlider, QSpinBox

from war3py_studio.core.render_scene_doc import (
    P5_FIELDS, P6_FIELDS, RenderSceneDocument, VOLUME_FIELDS, volume_value,
)
from war3py_studio.qt_ui import terrain_gl_pipeline as gl
from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel, _sample
from war3py_studio.qt_ui.scene_editor_page import SceneEditorPage


class P6StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_volume(self):
        self.assertEqual(tuple(VOLUME_FIELDS)[-3:], ("footprint_decals", *P6_FIELDS))
        self.assertEqual(tuple(VOLUME_FIELDS)[23:30], tuple(P5_FIELDS))
        doc = RenderSceneDocument.from_preset("empty")
        item = doc.add_item("volumes")
        for key in P6_FIELDS:
            self.assertEqual(item["profile"][key], 1.)
            for bad in (float("nan"), float("inf"), -float("inf")):
                self.assertEqual(volume_value(key, bad), 1.)
        item["profile"].update(render_scale=-1., fsr_enabled=False)
        copy = RenderSceneDocument.from_preset("empty")
        self.assertTrue(copy.load_json_str(doc.to_json_str())[0])
        profile = copy.list_items("volumes")[0]["profile"]
        self.assertEqual((profile["render_scale"], profile["fsr_enabled"]), (.65, 0.))
        self.assertEqual(volume_value("render_scale", 2.), 1.)

    def test_post(self):
        for source in (gl._SCREEN, gl._POST):
            self.assertTrue(source.startswith("#version"))
            self.assertEqual(source.count("void main("), 1)
            self.assertEqual(source.count("{"), source.count("}"))
        for name in (*P6_FIELDS, "fsr_sharpness", "chromatic_aberration", "flash_rgba"):
            self.assertGreaterEqual(gl._POST.count("u_" + name), 2)
        self.assertIn("1.-u_render_scale", gl._POST)
        self.assertIn("uv+shift", gl._POST)

    def test_post_link(self):
        from PySide6.QtGui import QOffscreenSurface, QOpenGLContext, QSurfaceFormat
        from PySide6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram

        fmt = QSurfaceFormat()
        fmt.setVersion(4, 6)
        fmt.setProfile(QSurfaceFormat.CompatibilityProfile)
        fmt.setOption(QSurfaceFormat.DeprecatedFunctions)
        context = QOpenGLContext()
        context.setFormat(fmt)
        if not context.create() or context.isOpenGLES():
            self.skipTest("No desktop OpenGL context")
        surface = QOffscreenSurface()
        surface.setFormat(context.format())
        surface.create()
        self.addCleanup(surface.destroy)
        if not context.makeCurrent(surface):
            self.skipTest("No current desktop OpenGL surface")
        self.addCleanup(context.doneCurrent)
        program = QOpenGLShaderProgram()
        for stage, source in ((QOpenGLShader.Vertex, gl._SCREEN), (QOpenGLShader.Fragment, gl._POST)):
            self.assertTrue(program.addShaderFromSourceCode(stage, source), program.log())
            self.assertNotIn("warning", program.log().lower())
        self.assertTrue(program.link(), program.log())
        self.assertNotIn("warning", program.log().lower())
        for key in P6_FIELDS:
            self.assertGreaterEqual(program.uniformLocation("u_" + key), 0)

    def test_controls(self):
        sent = []
        with tempfile.TemporaryDirectory() as root:
            page = SceneEditorPage(lambda: SimpleNamespace(project_path=root, tools_path=Path(root)))
            try:
                item = page.doc.add_item("volumes")
                page.refresh()
                page.select("volumes", item["id"])
                form = page.scroll.widget()
                slider = form.findChild(QSlider, "slider_render_scale")
                slider.setValue(14)
                self.assertEqual(page.current()["profile"]["render_scale"], .7)
                page.client = SimpleNamespace(send_re_exec_json=lambda data: sent.append(data) or True)
                page.connected = True
                slider.setValue(15)
                form.findChild(QCheckBox, "volume_fsr_enabled").click()
                self.assertEqual(sent[-1], dict(op="set_p6_config", render_scale=.75, fsr_enabled=False))
                form.findChild(QSpinBox, "p6_layer_id").setValue(3)
                buttons = {b.text(): b for b in form.findChildren(QPushButton)}
                for title in ("镜头脉冲测试", "视觉时缓测试", "折射壳体预览", "清除折射壳体",
                              "GPU 运动体预览", "清除 GPU 运动体", "渐变增益", "停止轨道"):
                    buttons[title].click()
                self.assertEqual([p["op"] for p in sent[2:]], [
                    "camera_impulse", "post_pulse", "visual_time_dilation", "upsert_refract_shells",
                    "clear_refract_shells", "spawn_gpu_movers", "clear_gpu_movers",
                    "audio_layer_fade", "audio_layer_stop"])
                self.assertEqual(sent[4], dict(op="visual_time_dilation", scale=.35, duration_sec=1.5))
                self.assertEqual(sent[-2]["layer_id"], 3)
            finally:
                page.connected = False
                page.client = None
                page.shutdown()
                page.deleteLater()

    def test_profiler(self):
        names = ("shadow local_shadow forward_cull terrain doodads grass decals units water vfx "
                 "refract_shell gpu_movers distortion froxel gtao bloom tonemap_smaa float_text "
                 "combat_hud imgui").split()
        timings = dict.fromkeys(reversed(names), 100)
        timings["frame_total"] = 2400
        panel = QtRenderProfilerPanel()
        self.addCleanup(panel.deleteLater)
        for key in ("pass_timings_us", "gpu_pass_us"):
            dx = dict(render_width=960, render_height=540, render_scale=.75, fsr_enabled=True,
                      refract_shell_count=2, gpu_mover_count=6, visual_time_scale=.35,
                      audio_layer_gains=[1, .5, .25, 0])
            dx[key] = timings.copy()
            packet = dict(type="re_stats", stats=dict(dx11=dx))
            self.assertEqual(_sample(packet)["gpu_total_us"], 2400)
            panel.update_telemetry(packet)
            self.assertEqual(list(panel.pass_bar.timings), names)
            self.assertEqual(list(panel.pass_bar.COLORS), names)
            self.assertFalse(panel.pass_bar.grab().isNull())
            for part in ("960×540 (0.75x) FSR", "折射壳体 2", "GPU 运动体 6", "0.35x",
                         "1.00 / 0.50 / 0.25 / 0.00"):
                self.assertIn(part, panel.p6_status.text())
