import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from war3py_studio.core.render_scene_doc import RenderSceneDocument, VOLUME_FIELDS, volume_value
from war3py_studio.qt_ui import terrain_gl_pipeline as gl


def resolve(*volumes):
    return gl.resolve_scene_volume_environment(
        {"scene_name": "test", "volumes": volumes}, (0., 0., 0.), None, None, {})


@pytest.mark.parametrize("code,name,shader", [(0, "d4_neutral", 3.), (1, "agx", 0.), (2, "aces", 2.)])
def test_volume_mapper_roundtrip(code, name, shader):
    for value in (code, float(code), name):
        v = {"id": "v", "profile": {"tone_mapper": value}}
        doc = RenderSceneDocument()
        assert doc.load_json_str(json.dumps({"volumes": [v]})) == (True, "")
        mode = json.loads(doc.to_json_str())["volumes"][0]["profile"]["tone_mapper"]
        assert type(mode) is float and mode == code
        env = resolve(v)
        assert env["tone_mapper"] == name
        with patch.object(gl.GL, "glUniform1f") as upload:
            gl.upload_grade({k: i for i, k in enumerate(gl.GRADE_NAMES)}, env)
            upload.assert_any_call(0, shader)


def test_volume_defaults_bounds_and_legacy():
    defaults = dict(temperature=0., tone_mapper=0., lut_preset=0., lut_strength=0.,
                    cas_sharpness=.32, radial_blur=0., csm_shadow_strength=1., aa_mode=3.)
    profile = RenderSceneDocument().add_item("volumes")["profile"]
    assert resolve({"profile": profile})["aa_explicit"]
    legacy = RenderSceneDocument({"volumes": [{"id": "old", "profile": {"exposure": 1.}}]})
    assert not resolve(*legacy.build_gizmo_snapshot()["volumes"])["aa_explicit"]
    assert json.loads(legacy.to_json_str())["volumes"][0]["profile"] == {"exposure": 1.}
    for key, default in defaults.items():
        assert type(profile[key]) is float and profile[key] == default
        for bad in (float("nan"), float("inf"), -float("inf"), True, None, {}):
            assert volume_value(key, bad) == default
        assert volume_value(key, -999) == VOLUME_FIELDS[key][1]
        assert volume_value(key, 999) == VOLUME_FIELDS[key][2]


def test_volume_weighted_overrides():
    doc = RenderSceneDocument()
    doc.add_item("volumes", weight=.25, profile=dict(temperature=-2, aa_mode=0, lut_preset=4,
                                                     csm_shadow_strength=0, radial_blur=2))
    env = resolve(*doc.build_gizmo_snapshot()["volumes"])
    assert (env["temperature"], env["csm_shadow_strength"], env["radial_blur"]) == (-.25, .75, .25)
    assert (env["aa_mode"], env["lut_preset"]) == (3., 0.)


def test_scene_editor_volume_controls_and_push(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QWidget, QFormLayout, QComboBox, QDoubleSpinBox
    from war3py_studio.qt_ui.scene_editor_page import QtRenderEnginePage as Page

    app = QApplication.instance() or QApplication([])
    owner = QWidget()
    form = QFormLayout(owner)
    doc = RenderSceneDocument()
    profile = doc.add_item("volumes", id="v")["profile"]
    sel = ("volumes", "v")
    page = SimpleNamespace(doc=doc, selection=sel, fields=form, options={}, number=Page.number,
                           scroll=Mock(widget=lambda: owner), nodes={sel: Mock()}, node_label=str,
                           changed=Mock(), queue=Mock(), send=Mock(), pending={sel: {"profile"}},
                           cancel_pending=Mock(), root=".")
    page.current = lambda: Page.current(page)
    page.edit = lambda path, value: Page.edit(page, path, value)
    for key, value in zip(VOLUME_FIELDS, [-.6, 2, 4, .7, .9, .3, .4, 1]):
        Page.control(page, form, ("profile", key), profile[key])
        widget = owner.findChild(QWidget, "volume_" + key)
        if isinstance(widget, QComboBox):
            widget.setCurrentIndex(value)
            widget.activated.emit(value)
        else:
            assert isinstance(widget, QDoubleSpinBox)
            assert (widget.minimum(), widget.maximum()) == VOLUME_FIELDS[key][1:]
            widget.setValue(value)
        assert page.current()["profile"][key] == value
    assert page.changed.call_count == 8
    page.queue.assert_called_with("profile")
    assert doc.undo() and page.current()["profile"]["aa_mode"] == 3.
    assert doc.redo() and page.current()["profile"]["aa_mode"] == 1.
    Page.flush(page)
    payload = page.send.call_args.kwargs["profile"]
    assert all(type(payload[k]) is float for k in VOLUME_FIELDS)
    Page.push(page)
    assert page.send.call_args.args[1]["volumes"][0]["profile"] == payload
