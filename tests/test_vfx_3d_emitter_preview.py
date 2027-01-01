import json
import math
import struct
import unittest
from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QApplication
from war3py_studio.core import mmrfx_composer as fx
from war3py_studio.qt_ui import vfx_composer_widget as ui


def document(**fields):
    layer = dict(type="emitter", burst=2, rate=0, duration=1, render_mode="mesh_3d",
                 mesh_shape="rock_chunk", life=[1, 1], hdr_intensity=4)
    layer.update(fields)
    return dict(version=2, name="shards", duration=1, layers=[layer])


class ParticleTests(unittest.TestCase):
    def test_contract(self):
        for alias, shape in (("dome_shock", "dome"), ("torus_ring", "shockwave_cone"),
                             ("pillar_beam", "pillar"), ("plane_decal", "dome"),
                             ("vortex_cone", "vortex_funnel")):
            doc = document(mesh_shape=alias, render_mode="mesh", mesh_path="models/ice.glb",
                           mesh_align_velocity=True, emit_shape="ring", shape_radius=4096,
                           shape_inner_radius=25, stretch_scale=16)
            self.assertTrue(fx.validate_mmrfx_v2_doc(doc).ok)
            wire = fx.export_runtime_mmrfx_v3(doc)
            expected = dict(doc["layers"][0], render_mode="mesh_3d", mesh_shape=shape)
            self.assertEqual({k: wire["layers"][0][k] for k in expected}, expected)
            self.assertEqual(wire, fx.normalize(wire))

    def test_invalid(self):
        for field, values in dict(mesh_path=["../a.glb", "C:a.mdx", "//x/a.glb", "\\x.glb",
                                            "a\0.glb", "a\n.mdx", "x.png", 5],
                                  render_mode=["triangle", 5], mesh_shape=["alien", None],
                                  emit_shape=["oval"], mesh_align_velocity=[1], shape_radius=[-1, math.nan],
                                  shape_inner_radius=[4097], stretch_scale=[True, 17]).items():
            for value in values:
                with self.subTest(field=field, value=value):
                    doc = document(**{field: value})
                    with self.assertRaises(ValueError):
                        fx.export_runtime_mmrfx_v3(doc)
                    self.assertFalse(fx.validate_mmrfx_v2_doc(doc).ok)

    def test_glb(self):
        binary = struct.pack("<18f3H2x", 0,0,0, 1,0,0, 0,1,0, *([0,0,1]*3), 2,0,1)
        doc = dict(asset={"version": "2.0"}, buffers=[dict(byteLength=len(binary))],
                   meshes=[dict(primitives=[dict(attributes=dict(POSITION=0, NORMAL=1), indices=2)])],
                   bufferViews=[dict(buffer=0, byteLength=len(binary))],
                   accessors=[dict(bufferView=0, byteOffset=i*36, count=3, componentType=5126 if i<2 else 5123,
                                   type="VEC3" if i<2 else "SCALAR") for i in range(3)])
        raw = json.dumps(doc).encode()
        raw += b" "*(-len(raw)%4)
        data = (struct.pack("<4sIII4s", b"glTF", 2, 28+len(raw)+len(binary), len(raw), b"JSON")
                + raw + struct.pack("<I4s", len(binary), b"BIN\0") + binary)
        (points, normals), = fx.parse_particle_glb(data)
        self.assertGreater(points[0][2], 0)
        self.assertEqual(normals[0], (0,-1,0))
        for invalid in (data[:-1], data[:-8]+b"\xff\xff"+data[-6:]):
            with self.assertRaises(ValueError):
                fx.parse_particle_glb(invalid)
        self.assertEqual(fx.preview_mesh({"mesh_path":"missing.glb"}, []), fx.particle_mesh("rock_chunk"))

    def test_motion(self):
        for shape in ("sphere", "ring", "cone"):
            origin, axis = fx.radial_emission(dict(emit_shape=shape, shape_radius=12, shape_inner_radius=7), .3, .8)
            self.assertTrue(7 <= math.hypot(*origin) <= 12)
            self.assertAlmostEqual(math.hypot(*axis), 1)
            self.assertAlmostEqual(math.dist(fx.particle_frame(axis, True, 4)[2], axis), 0)
        self.assertAlmostEqual(fx.ring_fbm(0, .3), fx.ring_fbm(math.tau, .3))
        self.assertNotEqual(fx.ring_fbm(.4, .3), fx.ring_fbm(0, .3))


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_scene(self):
        canvas = ui.VfxPreviewCanvas()
        canvas.set_time(.2)
        self.assertEqual(len(fx.MMRFX_MESH_SHAPES), 11)
        for shape in fx.MMRFX_MESH_SHAPES[1:]:
            canvas.set_document(document(mesh_shape=shape, emit_shape="sphere", shape_radius=50))
            scene = ui._Scene(canvas, hdr=True)
            self.assertEqual(len(scene.surfaces), 2*len(fx.particle_mesh(shape)))
            self.assertGreater(max(max(face[2][:3]) for face in scene.surfaces), 1)
        canvas.set_document(document(render_mode="stretched", stretch_scale=12, speed=[120,120]))
        vertices = ui._Scene(canvas).surfaces[0][1]
        self.assertGreater((vertices[2]-vertices[1]).length(), (vertices[0]-vertices[1]).length())
        canvas.close()

    def test_point_flipbook_and_linear_hdr(self):
        canvas = ui.VfxPreviewCanvas()
        self.addCleanup(canvas.close)
        canvas.set_time(.26)
        with patch.object(canvas, "resolve_texture", return_value="core"):
            for fields in ({}, {"emit_shape": "point"}):
                canvas.document = document(render_mode="billboard", texture="core", size=[210,310],
                                           colors=["#808080FF"], offset=[3,4,5], speed=[0,0], **fields)
                scene = ui._Scene(canvas, hdr=True)
                self.assertEqual(len(scene.surfaces), 2)
                for _, vertices, tint, *_ in scene.surfaces:
                    center = (vertices[0]+vertices[2])*.5
                    self.assertLess(math.dist(center.toTuple(), (3,4,5)), 1e-4)
                    self.assertAlmostEqual(tint[0], (128/255)**2.2*4/1.56, places=4)

    def test_polar_ring_strip(self):
        canvas = ui.VfxPreviewCanvas()
        self.addCleanup(canvas.close)
        canvas.set_time(.28)
        for fire in (False, True):
            canvas.document = document(type="ring", inner_r=[50,50], outer_r=[90,90], blackbody=fire)
            faces = sorted(ui._Scene(canvas, hdr=True).surfaces, key=lambda f: f[6])
            self.assertEqual(len(faces), 64)
            for i, face in enumerate(faces):
                self.assertEqual(face[3], 4 if fire else 3)
                self.assertEqual(face[6], (i/64, 0., (i+1)/64, 1.))
                self.assertAlmostEqual(face[1][0].length(), 50, places=4)
                self.assertAlmostEqual(face[1][1].length(), 90, places=4)

    def test_energy_mesh_shared_edges(self):
        canvas = ui.VfxPreviewCanvas()
        self.addCleanup(canvas.close)
        canvas.set_time(.5)
        for shape in ("dome", "pillar", "vortex_funnel", "shockwave_cone", "crescent_arc", "icicle"):
            with self.subTest(shape=shape):
                fire = shape == "pillar"
                canvas.document = document(type="mesh", mesh_shape=shape, dissolve=True,
                                           uv_scroll=[.75, 0], blackbody=fire, heat_distortion=1.)
                faces = sorted(ui._Scene(canvas).surfaces, key=lambda f: (f[6][1], f[6][0]))
                self.assertEqual(len(faces), 48*16)
                corners = {}
                for k, face in enumerate(faces):
                    j, i = divmod(k, 48)
                    self.assertEqual(face[3], 6.5 if fire else 5.5)
                    self.assertEqual(face[6], (i/48-.375, j/16, (i+1)/48-.375, (j+1)/16))
                    uv = ui._surface_uv(face[3], *face[6])
                    self.assertLess(uv[0][0], uv[1][0])
                    self.assertLess(uv[0][1], uv[3][1])
                    for key, vertex, coord in zip(((i,j), (i+1,j), (i+1,j+1), (i,j+1)), face[1], uv):
                        self.assertEqual(corners.setdefault(key, (vertex, coord)), (vertex, coord))
                if shape != "crescent_arc":
                    for j in range(17):
                        self.assertEqual(corners[0,j][0], corners[48,j][0])
                if shape in ("dome", "icicle"):
                    self.assertEqual(len({corners[i,16][0].toTuple() for i in range(49)}), 1)

    def test_continuous_beams(self):
        canvas = ui.VfxPreviewCanvas()
        self.addCleanup(canvas.close)
        canvas.set_time(.35)
        for kind in ("beam", "ribbon", "chain", "chain_lightning"):
            canvas.document = document(type=kind)
            faces = sorted(ui._Scene(canvas).surfaces, key=lambda f: f[6])
            self.assertEqual(len(faces), 32)
            for i, face in enumerate(faces):
                self.assertEqual(face[3], 2.25)
                self.assertEqual(face[6], (i/32, 0., (i+1)/32, 1.))
                uv = ui._surface_uv(face[3], *face[6])
                self.assertEqual(uv, ((i/32, 1.), ((i+1)/32, 1.), ((i+1)/32, 0.), (i/32, 0.)))
                if i:
                    self.assertEqual(faces[i-1][1][1:3], (face[1][0], face[1][3]))

    def test_painter_energy_fallback(self):
        canvas = ui.VfxPreviewCanvas()
        self.addCleanup(canvas.close)
        canvas.render_backend = "painter"
        canvas.document = document(type="mesh", mesh_shape="dome", dissolve=True)
        canvas.document["layers"].append(dict(type="beam"))
        canvas.set_time(.35)
        self.assertFalse(canvas.grab().isNull())

    def _scene_sources(self):
        widget = MagicMock()
        with patch.object(ui, "GL") as gl, patch.object(ui, "_attach_shader") as attach:
            ui.Vfx3DPreviewGLWidget.initializeGL(widget)
            widget.canvas.fallback.assert_not_called()
            sources = {call.args[1]: call.args[2] for call in attach.call_args_list}
            return sources[gl.GL_VERTEX_SHADER], sources[gl.GL_FRAGMENT_SHADER]

    def test_scene_shader_sources(self):
        vertex, fragment = self._scene_sources()
        for source in (vertex, fragment):
            self.assertTrue(source.startswith("#version 330 core"))
        self.assertIn("meshEnergy(coord,", fragment)
        self.assertIn("beamEnergy(coord)", fragment)
        self.assertIn("mod(i.x,period)", fragment)

    def test_scene_shader_link(self):
        from PySide6.QtGui import QOffscreenSurface, QOpenGLContext, QSurfaceFormat
        from PySide6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram
        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setProfile(QSurfaceFormat.CoreProfile)
        ctx = QOpenGLContext()
        ctx.setFormat(fmt)
        if not ctx.create() or ctx.isOpenGLES() or ctx.format().profile() != QSurfaceFormat.CoreProfile:
            self.skipTest("Desktop OpenGL Core context unavailable")
        if (ctx.format().majorVersion(), ctx.format().minorVersion()) < (3, 3):
            self.skipTest("OpenGL 3.3 unavailable")
        surface = QOffscreenSurface()
        surface.setFormat(ctx.format())
        surface.create()
        self.addCleanup(surface.destroy)
        if not surface.isValid() or not ctx.makeCurrent(surface):
            self.skipTest("Offscreen GL surface unavailable")
        self.addCleanup(ctx.doneCurrent)
        vertex, fragment = self._scene_sources()
        program = QOpenGLShaderProgram()
        self.assertTrue(program.addShaderFromSourceCode(QOpenGLShader.Vertex, vertex), program.log())
        self.assertTrue(program.addShaderFromSourceCode(QOpenGLShader.Fragment, fragment), program.log())
        self.assertTrue(program.link(), program.log())

    def test_stage_defaults(self):
        from war3py_studio.qt_ui.studio_viewport_core import StudioStageRenderer, DX11_SUN
        env = StudioStageRenderer().resolve_stage_env()
        self.assertAlmostEqual(env["main_light_intensity"], 1.66)
        self.assertLess(math.dist(env["main_light_direction"], DX11_SUN), 1e-5)
        self.assertAlmostEqual(env["bloom_threshold"], 1.18)
        self.assertEqual(env["tone_mapper"], "d4_neutral")

    def test_editor(self):
        editor = ui.QtVfxComposerWidget()
        self.addCleanup(editor.close)
        self.assertTrue(editor.load_document(document()))
        editor.show()
        for w,h in ((1280,760), (1440,860)):
            editor.resize(w,h)
            self.app.processEvents()
            self.assertLessEqual(editor.width(), w)
            self.assertLessEqual(editor.height(), h)
            self.assertLess(editor.memory_badge.geometry().bottom(), h)
        widgets = editor._parameter_widgets
        self.assertEqual(widgets["mesh_shape"].count(), 11)
        widgets["mesh_shape"].setCurrentText("crystal_shard")
        widgets["mesh_align_velocity"].setChecked(True)
        layer = editor.export_document()["layers"][0]
        self.assertEqual(layer["type"], "emitter")
        self.assertEqual(layer["mesh_shape"], "crystal_shard")
        self.assertTrue(layer["mesh_align_velocity"])

    def test_hdr_passes_and_cleanup(self):
        widget = MagicMock(_extent=None, _targets=[], _colors=[], _post=0)
        cls = ui.Vfx3DPreviewGLWidget
        with patch.object(ui, "GL") as gl:
            gl.glGenFramebuffers.side_effect = [2,3,4]
            gl.glGenTextures.side_effect = [5,6,7]
            gl.glCheckFramebufferStatus.return_value = gl.GL_FRAMEBUFFER_COMPLETE
            cls._prepare_hdr(widget, 801, 601)
            cls._composite(widget, 1, 801, 601)
            self.assertEqual(gl.glDrawArrays.call_count, 3)
            self.assertEqual([c.args[3:5] for c in gl.glTexImage2D.call_args_list],
                             [(801,601), (400,300), (400,300)])
            cls._release_hdr(widget)
            cls._release_hdr(widget)
            gl.glDeleteTextures.assert_called_once()
            gl.glDeleteFramebuffers.assert_called_once()
            gl.glDeleteProgram.assert_called_once()
            gl.glRenderbufferStorage.assert_called_once_with(gl.GL_RENDERBUFFER, gl.GL_DEPTH_COMPONENT24, 801, 601)
            gl.glDeleteRenderbuffers.assert_called_once()

    def test_hdr_failure_redraws(self):
        widget = MagicMock(_hdr_failed=False, hdr_active=False)
        widget.canvas.render_backend = "opengl"
        widget._prepare_hdr.side_effect = RuntimeError("incomplete")
        widget.devicePixelRatioF.return_value = 1.
        widget.width.return_value = widget.height.return_value = 200
        with patch.object(ui, "GL"), patch.object(ui, "_Scene"):
            ui.Vfx3DPreviewGLWidget.paintGL(widget)
            widget._draw_scene.assert_called_once()
            widget.canvas.fallback.assert_not_called()
            self.assertTrue(widget._hdr_failed)
