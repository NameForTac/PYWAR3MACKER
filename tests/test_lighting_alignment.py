import inspect
import math
import os
import unittest
from types import SimpleNamespace

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QOffscreenSurface, QOpenGLContext
from PySide6.QtWidgets import QApplication
from war3py_studio.qt_ui import terrain_gl as gl, terrain_gl_pipeline as pipeline


class Preview:
    apply_re_scene_document = gl.TerrainGLWidget.apply_re_scene_document
    set_re_scene_gizmos = gl.TerrainGLWidget.set_re_scene_gizmos
    _re_ground_preview = None
    _visible_units = _doodads = ()
    cam = SimpleNamespace(target_x=0, target_y=0, target_z=0)

    def _preview_animating(self):
        return False

    def update(self):
        pass

    def environment(self):
        return pipeline.resolve_scene_volume_environment(
            self._re_scene_gizmos, (0, 0, 0), None, None, None)


class LightingAlignment(unittest.TestCase):
    def setUp(self):
        self.view = Preview()

    def check_vector(self, actual, expected):
        self.assertEqual(len(actual), len(expected))
        for a, b in zip(actual, expected):
            self.assertAlmostEqual(a, b, places=10)

    def test_scene_defaults(self):
        self.view.apply_re_scene_document({"name": "test.scene.json"})
        env = self.view.environment()
        sun = (-.56, -.62, .55)
        self.check_vector(env["main_light_direction"], tuple(c/math.hypot(*sun) for c in sun))
        self.assertEqual(env["main_light_color"], (1.16, 1.04, .88))
        self.assertEqual(env["main_light_intensity"], 1.66)
        self.assertEqual(env["sky_ambient"], (.122, .130, .144))
        self.assertEqual(env["ground_ambient"], (.088, .076, .064))
        self.assertEqual(env["fog_color"][:3], (.048, .056, .068))
        self.assertEqual(env["fog_density"], .00017)
        self.assertEqual(env["fog_start"], 920.)

    def test_modern_noon_and_legacy_night(self):
        view = SimpleNamespace(_current_fog_params=lambda: None, _light_preset="noon")
        lighting = (None, (.2,)*3, (.5,)*3, (0., .6, .8, 0.), (.1,)*4, 100., 200.)
        resolve = gl.TerrainGLWidget._resolve_d4_environment
        self.check_vector(resolve(view, lighting)["main_light_direction"], pipeline.DX11_SUN)
        view._light_preset = "night"
        self.check_vector(resolve(view, lighting)["main_light_direction"], (0., .6, .8))

    def test_directional_order_and_rotation(self):
        sun = dict(type="directional", intensity=3, color=[1, .2, .1])
        other = dict(sun, direction=[0, 0, -1])
        objects = [dict(active=False, light=other), dict(light=dict(other, enabled=False)),
                   dict(transform=dict(rot_euler_deg=[120, 0, 90]), light=sun), dict(light=other)]
        doc = dict(scene_name="preview", game_objects=objects, lights=[other])
        for load in (self.view.apply_re_scene_document, self.view.set_re_scene_gizmos):
            load(doc)
            env = self.view.environment()
            self.check_vector(env["main_light_direction"], (-math.sqrt(.75), 0., .5))
            self.assertEqual(env["main_light_intensity"], 3.)
            self.assertEqual(env["main_light_color"], (1., .2, .1))
        sun["direction"] = [0, 3, -4]
        self.view.apply_re_scene_document(doc)
        self.check_vector(self.view.environment()["main_light_direction"], (0., -.6, .8))
        sun["direction"] = [1, 0, 0]
        self.view.apply_re_scene_document(doc)
        self.assertAlmostEqual(self.view.environment()["main_light_direction"][2], .16/math.hypot(1, .16))

    def test_volume_overrides_and_tint(self):
        profile = dict(main_light_direction=[0, 0, 2], main_light_color=[.2, .4, .6],
                       main_light_intensity=4, color_tint=[.5, 1., 2.])
        self.view.apply_re_scene_document(dict(
            game_objects=[dict(light=dict(type="directional", direction=[1, 0, -1], intensity=2))],
            volumes=[dict(profile=profile)]))
        env = self.view.environment()
        self.check_vector(env["main_light_direction"], (0, 0, 1))
        self.check_vector(env["main_light_color"], (.1, .4, 1.2))
        self.assertEqual(env["main_light_intensity"], 4)
        self.check_vector(env["sky_ambient"], (.061, .130, .288))
        self.check_vector(env["ground_ambient"], (.044, .076, .128))
        self.assertNotIn("u_color_tint", pipeline.GRADE)

    def test_quaternion_priority_and_fallback(self):
        expected = pipeline.directional_sun(dict(rot_euler_deg=[120, 0, 0]))
        quat = [math.sqrt(3), 0, 0, 1]
        light = dict(type="directional")
        obj = dict(transform=dict(rot_quat=quat, rot_euler_deg=[0, 0, 0]), light=light)
        for load in (self.view.apply_re_scene_document, self.view.set_re_scene_gizmos):
            load(dict(scene_name="test", game_objects=[obj]))
            self.check_vector(self.view.environment()["main_light_direction"], expected)
        self.check_vector(pipeline.directional_sun(dict(rot_quat=quat, direction=[0, 0, -1])),
                          (0, 0, 1))
        for invalid in ([0]*4, [1, 2, 3], [0, math.inf, 0, 1], [math.nan, 0, 1, 0]):
            self.check_vector(pipeline.directional_sun(dict(rot_quat=invalid, rot_euler_deg=[120, 0, 0])),
                              expected)

    def test_doodad_lights_use_world_radius(self):
        view = self.view
        view._re_scene_gizmos = None
        view.cam = SimpleNamespace(target_x=100, target_y=-100, target_z=0)
        view._doodad_meta_map = dict(c=dict(file="FroST_void_fire"), v=dict(file="VoID_Lamp"),
                                     t=dict(file="CandelABRa"), wall=dict(file="stone"))
        view._doodads = [SimpleNamespace(type_id=k, creation_id=i+10 if i != 4 else 0)
                         for i, k in enumerate(("c", "v", "t", "t", "c", "t", "v", "wall"))]
        view._hidden_scene_keys = {"doodad:13", "doodad:5"}
        # All points are offscreen. The first is inside in XY but outside in 3D.
        xyz = np.array([(2499, -100, 800), (100, -200, 10), (300, -100, 20),
                        (101, -100, 0), (102, -100, 0), (2500, -100, 0),
                        (1900, 1700, 0), (103, -100, 0)], dtype=np.float32)
        view._ensure_doodad_xyz = lambda: xyz
        view._project_world_batch = lambda _: self.fail("Light collection must not project to screen")
        gl.TerrainGLWidget._collect_d4_lights(view)
        pos, col = view._d4_lights
        np.testing.assert_allclose(pos, [[100, -200, 130, 440], [300, -100, 140, 440],
                                         [2499, -100, 932, 460]])
        np.testing.assert_allclose(col, [[.44, .26, .82, 1], [.86, .46, .18, 1], [.20, .62, .86, 1]])

    def test_point_buffer_and_frame_order(self):
        self.view._re_scene_gizmos = dict(lights=[None, {}, dict(type="directional"), dict(active=False)])
        gl.TerrainGLWidget._collect_d4_lights(self.view)
        pos, col = self.view._d4_lights
        self.assertEqual(pos.tolist(), [[0., 0., 0., 256.]])
        self.assertEqual(col.tolist(), [[1., 1., 1., 1.]])
        paint = inspect.getsource(gl.TerrainGLWidget.paintGL)
        self.assertLess(paint.index("_collect_visible_units("), paint.index("_collect_d4_lights("))
        self.assertLess(paint.index("_collect_d4_lights("), paint.index("_render_world("))

    def test_shader_contract(self):
        self.assertIn("(1.0 + 2.8 * x)", gl._D4_LIGHTING)
        source = " ".join(gl._D4_LIGHTING.split())
        self.assertIn("ggx(n, v, sun, color, rough, metal, 1.0, 1.0)", source)
        self.assertIn("metal, 1.75, mix(0.80, 1.75, 1.0 - rough)", source)
        self.assertIn("mix(u_ground_ambient, u_sky_ambient, 0.52) * vec3(1.06, 1.0, 0.93)", source)
        self.assertIn("smoothstep(0.0, 1.0, abs(n.z))", source)
        self.assertIn("color * (1.0 - metal) * ambient * ao", source)
        self.assertIn("0.11 * clamp(0.35 + 0.65 * dot(n, sun), 0.0, 1.0)", source)
        self.assertIn("mix(0.55, 1.0, clamp(ao, 0.0, 1.0))", source)
        self.assertIn("pointFalloff(length(delta)", gl._DIABLO4_WATER_FRAGMENT_SHADER)

    def test_compile_world_shaders(self):
        self.app = QApplication.instance() or QApplication([])
        ctx = QOpenGLContext()
        if not ctx.create():
            self.skipTest("No offscreen OpenGL context")
        surface = QOffscreenSurface()
        surface.setFormat(ctx.format())
        surface.create()
        self.addCleanup(surface.destroy)
        if not ctx.makeCurrent(surface):
            self.skipTest("Offscreen surface unavailable")
        self.addCleanup(ctx.doneCurrent)
        compile_shader = gl.TerrainGLWidget._compile_d4_shader
        for name in ("TERRAIN", "WATER", "GLB"):
            with self.subTest(shader=name):
                prefix = "_DIABLO4_" + name
                program, uniforms = compile_shader(getattr(gl, prefix + "_VERTEX_SHADER"),
                                                   getattr(gl, prefix + "_FRAGMENT_SHADER"),
                                                   gl._D4_ENV_UNIFORMS)
                self.assertTrue(program)
                self.addCleanup(gl.GL.glDeleteProgram, program)
                self.assertGreaterEqual(uniforms["u_sun_dir"], 0)
        mdx = pipeline.MdxLitShader()
        self.addCleanup(mdx.release)
        mdx.initialize(compile_shader, gl._DIABLO4_GLB_VERTEX_SHADER, gl._D4_LIGHTING,
                       gl._UNIT_EFFECTS, gl._D4_ENV_UNIFORMS)
        self.assertTrue(mdx.program)
        self.assertGreaterEqual(mdx.u["u_sun_dir"], 0)
        self.assertGreaterEqual(mdx.u["u_blend_mode"], 0)
        post, uniforms = compile_shader(pipeline._SCREEN, pipeline._POST, pipeline.GRADE_NAMES)
        self.assertTrue(post)
        self.addCleanup(gl.GL.glDeleteProgram, post)
        self.assertGreaterEqual(uniforms["u_mapper"], 0)

    def test_map_light_and_volume(self):
        resolve = pipeline.resolve_scene_volume_environment
        env = resolve({}, (0, 0, 0), None, None, None)
        self.assertEqual(env["fog_color"], (.058, .078, .105, 1.))
        self.assertEqual((env["fog_start"], env["fog_end"], env["fog_density"]), (900., 0., .00024))
        self.assertEqual(env["mist_density"], .44)
        self.assertEqual(env["tone_mapper"], "d4_neutral")
        self.assertEqual(env["exposure"], 1.12)
        view = SimpleNamespace(_current_fog_params=lambda: None, _light_preset="noon")
        lighting = (None, (.2,)*3, (.5,)*3, (0., .6, .8, 0.), (.1,)*4, 100., 200.)
        noon = gl.TerrainGLWidget._resolve_d4_environment(view, lighting)
        self.assertEqual(noon["fog_density"], .00024)
        self.assertEqual(noon["tone_mapper"], "d4_neutral")
        profile = dict(tone_mapper="aces", bloom_intensity=0., exposure=2.)
        scene = dict(scene_name="custom", volumes=[dict(profile=profile)])
        env = resolve(scene, (0, 0, 0), None, None, None)
        for key, value in profile.items():
            self.assertEqual(env[key], value)

    def test_camera_fov(self):
        from war3py_studio.terrain_editor.camera import WECamera
        cam = WECamera()
        self.assertEqual(cam.fov_y_deg, 55.4)
        start = cam.target_x
        cam.pan_screen_delta(10, 0, 960, 640)
        self.assertAlmostEqual(abs(cam.target_x - start), 20 * cam.distance * math.tan(math.radians(27.7)) / 640)

    def test_terrain_page_map_light(self):
        from pathlib import Path
        from unittest.mock import patch
        from PySide6.QtWidgets import QComboBox
        from war3py_studio.qt_ui.terrain_page import QtTerrainEditorPage
        self.app = QApplication.instance() or QApplication([])
        selected = []
        cfg = SimpleNamespace(project_dir=".", project_path=Path("."), map_name="")
        page = SimpleNamespace(get_cfg=lambda: cfg,
                               cmb_re_scene=QComboBox(), _re_root=None, _engine_scene=False,
                               _select_re_scene=selected.append)
        with patch.object(Path, "glob", return_value=[Path("preset_dark_gothic.scene.json")]):
            QtTerrainEditorPage._reload_re_scenes(page)
            self.assertEqual(page.cmb_re_scene.currentData(), "")
            page.cmb_re_scene.setCurrentIndex(1)
            QtTerrainEditorPage._reload_re_scenes(page)
        self.assertEqual(selected, [0, 1])

    def test_scene_editor_map_light_until_volume_or_save(self):
        from unittest.mock import Mock
        from war3py_studio.qt_ui.scene_editor_page import QtRenderEnginePage
        doc = Mock(file_path=None, data={"name": "Untitled"})
        page = SimpleNamespace(doc=doc, selection=("", ""), world_3d=Mock(),
                               _ground_preview=None, _unit_fx_preview=None)
        for path, volumes, expected in [(None, [], ""), (None, [{"id": "v"}], "Untitled"),
                                        ("saved.scene.json", [], "saved")]:
            doc.file_path = path
            doc.build_gizmo_snapshot.return_value = {"name": "Untitled", "volumes": volumes}
            doc.find_item.return_value = {}
            snapshot = QtRenderEnginePage.get_gizmo_snapshot(page)
            QtRenderEnginePage._apply_world(page, snapshot)
            call = page.world_3d.apply_scene.call_args
            self.assertEqual(snapshot["scene_name"], expected)
            self.assertEqual(call.kwargs["scene_name"], expected)
            if not expected:
                self.assertFalse(call.args[0].data.get("name"))
                self.assertNotIn("name", snapshot)
            self.assertEqual(doc.data["name"], "Untitled")

    def test_scene_editor_page_startup(self):
        from unittest.mock import MagicMock, patch
        from war3py_studio.qt_ui import scene_editor_page as editor
        page = MagicMock(doc=None, ide=None)
        page.cfg.return_value.project_path = "."
        page.view_modes.checkedId.return_value = 0
        page._matches_bridge.return_value = False
        names = ["preset_anime_cel.scene.json", "preset_dark_gothic.scene.json"]
        page.files.itemText.side_effect = names.__getitem__
        page.files.count.side_effect = names.__len__
        with patch.object(editor, "ShaderMaterialEditorWidget"):
            for extra, index in [(None, None), ("sanctuary.scene.json", 2), ("default.scene.json", 3)]:
                if extra:
                    names.append(extra)
                page.doc = page.ide = None
                page.load_file.reset_mock()
                editor.QtRenderEnginePage.reload(page)
                if index is None:
                    page.load_file.assert_not_called()
                    page.reset_doc.assert_called_once_with(page.doc)
                    self.assertFalse(editor.QtRenderEnginePage.is_dirty(page))
                else:
                    page.load_file.assert_called_once_with(index, initial=True)
