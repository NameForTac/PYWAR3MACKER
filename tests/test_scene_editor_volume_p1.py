import json
import re
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from war3py_studio.core.render_scene_doc import RenderSceneDocument, VOLUME_FIELDS, volume_value
from war3py_studio.qt_ui import terrain_gl_pipeline as gl


FOG = {
    "volumetric_fog_strength": (.35, 0., 2.),
    "volumetric_fog_density": (1., 0., 5.),
    "volumetric_fog_anisotropy": (.62, -.8, .95),
    "volumetric_fog_height_falloff": (.0022, .0001, .05),
    "volumetric_fog_scatter_gain": (1., 0., 4.),
}
SWITCHES = ("forward_plus_enabled", "depth_decals_enabled", "froxel_fog_enabled", "gpu_particles_enabled")
FIELDS = {**FOG, **dict.fromkeys(SWITCHES, (1., 0., 1.))}


def resolve(*volumes):
    return gl.resolve_scene_volume_environment(
        {"scene_name": "test", "volumes": volumes}, (0., 0., 0.), None, None, {})


@pytest.mark.parametrize("key", FIELDS)
def test_field_contract(key):
    default, low, high = FIELDS[key]
    assert VOLUME_FIELDS[key] == FIELDS[key]
    value = RenderSceneDocument().add_item("volumes")["profile"][key]
    assert type(value) is float and value == default
    assert volume_value(key, -999) == low
    assert volume_value(key, 999) == high
    for bad in (float("nan"), float("inf"), -float("inf"), None, "1", {}):
        assert volume_value(key, bad) == default
    for flag in (False, True):
        result = volume_value(key, flag)
        assert type(result) is float
        assert result == (float(flag) if key in SWITCHES else default)
    if key in SWITCHES:
        assert volume_value(key, .49) == 0.
        assert volume_value(key, .5) == 1.


def test_sparse_json_and_inheritance():
    doc = RenderSceneDocument()
    legacy = {"id": "old", "profile": {"exposure": 1.}}
    assert doc.load_json_str(json.dumps({"volumes": [legacy]})) == (True, "")
    assert json.loads(doc.to_json_str())["volumes"][0]["profile"] == legacy["profile"]
    env = resolve(*doc.build_gizmo_snapshot()["volumes"])
    assert all(env[k] == spec[0] for k, spec in FIELDS.items())
    base = {"profile": {**dict.fromkeys(SWITCHES, False), "volumetric_fog_strength": 1.}}
    top = {"priority": 10, "weight": .25,
           "profile": {**dict.fromkeys(SWITCHES, True), "volumetric_fog_strength": 2.}}
    env = resolve(base, legacy, top)
    assert env["volumetric_fog_strength"] == 1.25
    assert all(env[k] == 0. for k in SWITCHES)
    top["weight"] = .5
    env = resolve(base, top)
    assert all(env[k] == 1. for k in SWITCHES)


@pytest.fixture
def app(monkeypatch):
    # Windows needs its native Qt platform for WGL, even with an offscreen surface.
    if sys.platform != "win32":
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_inspector_preview_and_push(app):
    from PySide6.QtWidgets import QWidget, QFormLayout, QDoubleSpinBox, QCheckBox
    from war3py_studio.qt_ui.scene_editor_page import QtRenderEnginePage as Page

    owner = QWidget()
    form = QFormLayout(owner)
    doc = RenderSceneDocument()
    profile = doc.add_item("volumes", id="v")["profile"]
    sel = ("volumes", "v")
    page = SimpleNamespace(
        doc=doc, selection=sel, fields=form, options={}, number=Page.number,
        scroll=Mock(widget=lambda: owner), nodes={sel: Mock()}, node_label=str,
        queue=Mock(), send=Mock(), pending={sel: {"profile"}}, cancel_pending=Mock(),
        is_dirty=lambda: True, dirty=Mock(text=lambda: "● 有未保存修改"),
        back=Mock(), forward=Mock(), get_gizmo_snapshot=doc.build_gizmo_snapshot,
        canvas=Mock(), _world_ready=True, _apply_world=Mock(), notify=None,
        tabs=Mock(), tab_changed=Mock())
    page.current = lambda: Page.current(page)
    page.edit = lambda path, value: Page.edit(page, path, value)
    page.changed = lambda: Page.changed(page)
    for key, (default, low, high) in FIELDS.items():
        Page.control(page, form, ("profile", key), profile[key])
        if key in SWITCHES:
            check = owner.findChild(QCheckBox, "volume_" + key)
            assert check.isChecked()
            check.click()
        else:
            spin = owner.findChild(QDoubleSpinBox, "volume_" + key)
            assert (spin.value(), spin.minimum(), spin.maximum()) == (default, low, high)
            spin.setValue(low)
        assert page.current()["profile"][key] == low
        assert page._apply_world.call_args.args[0]["volumes"][0]["profile"][key] == low
    assert page._apply_world.call_count == page.queue.call_count == len(FIELDS)
    page.queue.assert_called_with("profile")
    Page.flush(page)
    page.send.assert_called_once_with("volume_update", "v", profile=page.current()["profile"])
    payload = page.send.call_args.kwargs["profile"]
    assert all(type(payload[k]) is float for k in FIELDS)


def test_post_compile_arguments_and_upload():
    pipeline = gl.HdrPostProcessPipeline()
    compile_shader = Mock(return_value=(1, {}))
    with patch.object(pipeline, "scene_target", return_value=(1, 2)), \
            patch.object(pipeline, "target", return_value=3), patch.object(gl.GL, "glBindFramebuffer"):
        assert pipeline.prepare(0, (32, 32), False, compile_shader)
    vertex, fragment, names = compile_shader.call_args.args
    assert all(s.startswith("#version 120\n") for s in (vertex, fragment))
    declared = {name.strip() for group in re.findall(r"uniform\s+\w+\s+([^;]+);", fragment)
                for name in group.split(",")}
    assert declared == set(names) and len(names) == len(declared)
    assert "u_froxel_fog_enabled < .5 || u_volumetric_fog_strength <= 0." in fragment
    locations = {name: i for i, name in enumerate(names)}
    env = resolve({"profile": {"froxel_fog_enabled": False, "volumetric_fog_strength": 0.}})
    with patch.object(gl.GL, "glUniform1f") as upload:
        gl.upload_grade(locations, env)
        for key in (*FOG, "froxel_fog_enabled"):
            uniform = "u_" + key
            assert fragment.count(uniform) >= 2
            upload.assert_any_call(locations[uniform], env[key])


def test_post_driver_link(app):
    from PySide6.QtGui import QOffscreenSurface, QOpenGLContext, QSurfaceFormat
    from PySide6.QtOpenGL import QOpenGLShader, QOpenGLShaderProgram

    fmt = QSurfaceFormat()
    fmt.setVersion(4, 6)
    fmt.setProfile(QSurfaceFormat.CompatibilityProfile)
    fmt.setOption(QSurfaceFormat.DeprecatedFunctions)
    ctx = QOpenGLContext()
    ctx.setFormat(fmt)
    if not ctx.create() or ctx.format().version() < (4, 6) or ctx.format().profile() != QSurfaceFormat.CompatibilityProfile:
        pytest.skip("OpenGL 4.6 compatibility context unavailable")
    surface = QOffscreenSurface()
    surface.setFormat(ctx.format())
    surface.create()
    if not ctx.makeCurrent(surface):
        pytest.skip("Offscreen surface unavailable")
    try:
        program = QOpenGLShaderProgram()
        assert program.addShaderFromSourceCode(QOpenGLShader.Vertex, gl._SCREEN), program.log()
        assert program.addShaderFromSourceCode(QOpenGLShader.Fragment, gl._POST), program.log()
        assert program.link(), program.log()
        for key in (*FOG, "froxel_fog_enabled"):
            assert program.uniformLocation("u_" + key) >= 0
    finally:
        ctx.doneCurrent()
