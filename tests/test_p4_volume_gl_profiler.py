import os
from unittest.mock import Mock, call, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from war3py_studio.core.bridge_client import StudioBridgeClient
from war3py_studio.core.render_scene_doc import RenderSceneDocument, VOLUME_DEFAULTS
from war3py_studio.qt_ui import terrain_gl_pipeline as pipeline
from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel


DEFAULTS = dict(local_shadow_enabled=1., local_shadow_strength=.85,
                rain_puddle_strength=0., snow_cover_strength=0., footprint_decals=1.,
                sscs_strength=.62, reverb_preset=0., reverb_wet=0.)
TIMINGS = {key: i * 10 for i, key in enumerate((
    "shadow", "forward_cull", "terrain", "doodads", "decals", "units", "water",
    "vfx", "froxel", "gtao", "bloom", "tonemap_smaa", "imgui", "grass",
    "local_shadow", "combat_hud"), 1)}
P4 = dict(local_shadow_lights=4, local_shadow_active=True, gpu_combat_hud_active=False,
          gpu_combat_hud_count=12, rain_puddle_strength=.25, snow_cover_strength=.75,
          footprint_count=17, sscs_strength=.4, spring_bone_units=6, reverb_preset=2,
          reverb_wet=.35)


def test_profile_roundtrip():
    assert DEFAULTS.items() <= VOLUME_DEFAULTS.items()
    doc = RenderSceneDocument()
    doc.add_item("volumes", "global", id="env", profile=dict(
        local_shadow_enabled=False, local_shadow_strength=2, rain_puddle_strength=-1,
        snow_cover_strength=.75, footprint_decals=True, sscs_strength=float("nan"),
        reverb_preset=8, reverb_wet=.9))
    expected = dict(DEFAULTS, local_shadow_enabled=0., local_shadow_strength=1.,
                    snow_cover_strength=.75, reverb_preset=4., reverb_wet=.65)
    copy = RenderSceneDocument()
    assert copy.load_json_str(doc.to_json_str())[0]
    assert not copy.validate()
    profile = copy.build_gizmo_snapshot()["volumes"][0]["profile"]
    assert expected.items() <= profile.items()
    assert copy.to_engine_ops() == [dict(op="volume_set_profile", id="env", profile=profile)]
    old = RenderSceneDocument({"volumes": [{"id": "old", "profile": {"exposure": 2}}]})
    assert old.export_data()["volumes"][0]["profile"] == {"exposure": 2}


def test_bridge():
    client = StudioBridgeClient.__new__(StudioBridgeClient)
    for key in ("gpu_pass_us", "pass_timings_us"):
        row = client._parse_v060_telemetry({**P4, key: dict(TIMINGS, gpu_total_us=2500)})
        assert row["pass_timings_us"] == TIMINGS
        assert row["gpu_total_us"] == 2500
        assert {k: row[k] for k in P4} == P4
    client._send_bounded = Mock(return_value=True)
    assert client.set_p4_config({"rain_puddle_strength": .2})
    assert client.sample_surface_material(-1, 2)
    assert client.set_audio_reverb(3, .5)
    assert not client.set_audio_reverb(5, .3)
    assert not client.sample_surface_material(float("inf"), 0)
    assert not client.set_p4_config(op="other")
    assert client._send_bounded.call_args_list == [
        call(dict(type="re_exec_json", cmd=cmd)) for cmd in (
            dict(op="set_p4_config", rain_puddle_strength=.2),
            dict(op="sample_surface_material", x=-1, y=2),
            dict(op="audio_reverb_set", preset=3, wet=.5))]


def test_panel():
    app = QApplication.instance() or QApplication([])
    panel = QtRenderProfilerPanel()
    try:
        panel.update_telemetry(dict(P4, pass_timings_us=TIMINGS, gpu_total_us=2500))
        app.processEvents()
        assert panel.pass_bar.timings == TIMINGS
        assert not panel.pass_bar.grab().isNull()
        lines = panel.cards["passes"].text().splitlines()
        assert len(lines) == 17 and "2.500 ms" in lines[0]
        assert all(label in "\n".join(lines) for label in ("局部阴影", "GPU 血条"))
        for label in ("局部阴影灯 4", "GPU 血条 12", "25%", "75%", "脚印 17",
                      "弹簧骨骼单位 6", "cathedral"):
            assert label in panel.cards["stats"].text()
    finally:
        panel.cleanup()
        panel.close()


def test_weather_shader():
    shader = pipeline._POST
    assert shader.count("{") == shader.count("}")
    for token in ("cross(dx,dy)", "n.z", "glint", "p4Surface(c,pos,dx,dy)"):
        assert token in shader
    keys = ("rain_puddle_strength", "snow_cover_strength", "sscs_strength", "local_shadow_strength")
    env = pipeline.resolve_scene_volume_environment({}, (0, 0, 0), None, None, P4)
    locations = {"u_" + k: i for i, k in enumerate(keys)}
    assert all(shader.count(name) >= 2 for name in locations)
    locations.update(u_mapper=7, u_exposure=8, u_contrast=9, u_local_shadow_enabled=-1,
                     u_footprint_decals=None)
    with patch.object(pipeline.GL, "glUniform1f") as upload:
        pipeline.upload_grade(locations, env)
        for i, value in enumerate((.25, .75, .4, .85)):
            upload.assert_any_call(i, value)
        assert all(c.args[0] >= 0 for c in upload.call_args_list)
