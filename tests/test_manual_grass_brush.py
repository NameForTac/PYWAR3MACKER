import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from war3py_studio.terrain_editor.grass_patch_store import (
    GrassPatchStore, FILENAME, KIND_DEFAULT_COLORS, PRESETS, VEG_KINDS,
)


def test_empty_and_roundtrip(tmp_path):
    store = GrassPatchStore.discover_and_load(tmp_path)
    store.save()
    assert not list(tmp_path.iterdir())
    assert store.to_re_exec_cmd() == {"op": "clear_grass_patches"}
    assert store.paint(-1800, -3000, 180, 1.2)
    store.save()
    data = json.loads((tmp_path / "assets" / "d4_pbr" / FILENAME).read_text())
    assert data == {"version": 2, "patches": [dict(x=-1800, y=-3000, radius=180,
                    density=1.2, height=1, color=[.22, .34, .19], kind=0, ground_blend=.35, jitter=.35)]}
    loaded = GrassPatchStore.discover_and_load(tmp_path)
    assert loaded.snapshot() == store.snapshot()
    assert loaded.clear()
    loaded.save()
    assert not GrassPatchStore.discover_and_load(tmp_path).patches


def test_map_fallback_and_mirror(tmp_path):
    local = tmp_path / "map"
    store = GrassPatchStore.discover_and_load(None, local)
    store.paint(0, 0, 100)
    store.save()
    loaded = GrassPatchStore.discover_and_load(tmp_path, local)
    assert loaded.snapshot() == store.snapshot()
    loaded.paint(100, 0, 100)
    loaded.save()
    assert loaded.path.read_text() == store.path.read_text()


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), None])
def test_numeric_guards(bad):
    store = GrassPatchStore()
    assert not store.paint(bad, 0, 50)
    assert not store.paint(0, 0, 50, color=[0, 0, bad])
    assert store.paint(0, 1, -1, 5, 0, [-1, 2, .2])
    assert not store.erase(0, 1, bad)
    assert store.patches[0].as_dict() == dict(x=0, y=1, radius=16, density=4,
                                               height=.3, color=[0, 1, .2], kind=0,
                                               ground_blend=.35, jitter=.35)


def test_v1_upgrade_and_v2_kinds(tmp_path):
    path = GrassPatchStore.discover_and_load(tmp_path).path
    path.parent.mkdir(parents=True)
    row = dict(x=1, y=2, radius=80, density=1, height=1, color=[.4, .5, .6])
    path.write_text(json.dumps({"version": 1, "patches": [row]}))
    store = GrassPatchStore.discover_and_load(tmp_path)
    assert store.patches[0].as_dict() == dict(row, kind=0, ground_blend=.35, jitter=.35)
    for kind in range(5):
        assert store.paint(1, 2, 80, kind=kind, ground_blend=.72, jitter=.08)
        assert store.patches[-1].color == KIND_DEFAULT_COLORS[kind]
    store.save()
    doc = json.loads(path.read_text())
    assert doc["version"] == 2
    loaded = GrassPatchStore.discover_and_load(tmp_path)
    assert loaded.snapshot() == store.snapshot()
    assert loaded.to_re_exec_cmd() == {"op": "set_grass_patches", "patches": doc["patches"]}


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), None, False, "1", []])
def test_vegetation_guards(bad):
    store = GrassPatchStore()
    for field in ("kind", "ground_blend", "jitter"):
        assert not store.paint(1, 2, 80, **{field: bad})
    assert not store.dirty


def test_vegetation_spacing_and_clamps():
    store = GrassPatchStore()
    assert not store.paint(0, 0, 80, kind=1.5)
    params = dict(kind=-3, color=(.1, .2, .3), ground_blend=-1, jitter=3)
    assert store.paint(0, 0, 80, **params)
    p = store.patches[-1]
    assert (p.kind, p.ground_blend, p.jitter) == (0, 0, 1)
    for key, value in (("kind", 6), ("ground_blend", .01), ("jitter", .99)):
        params[key] = value
        assert store.paint(0, 0, 80, **params)
        assert not store.paint(0, 0, 80, **params)
    assert store.patches[-1].kind == 4


def test_spacing_erase_and_limit():
    store = GrassPatchStore()
    assert store.paint(0, 0, 100)
    assert not store.paint(34, 0, 100)
    assert store.paint(35, 0, 100)
    assert store.paint(35, 0, 100, color=PRESETS["霜原寒草"])
    before = store.snapshot()
    assert store.erase(-165, 0, 100)
    assert len(store.patches) == 2
    store.restore(before)
    assert store.snapshot() == before
    for i in range(2100):
        store.paint(i * 100, 0, 100)
    assert len(store.patches) == 2048


def test_invalid_document(tmp_path):
    store = GrassPatchStore.discover_and_load(tmp_path)
    store.path.parent.mkdir(parents=True)
    for data in ("{", '{"version":3,"patches":[]}', '{"version":1,"patches":[null]}'):
        store.path.write_text(data)
        with pytest.raises(ValueError):
            GrassPatchStore.discover_and_load(tmp_path)
        assert store.path.read_text() == data


def test_save_retry(tmp_path):
    store = GrassPatchStore.discover_and_load(tmp_path)
    store.paint(1, 2, 100)
    store.save()
    store.clear()
    with patch.object(Path, "replace", side_effect=PermissionError):
        with pytest.raises(PermissionError):
            store.save()
    assert store.dirty and list(store.path.parent.iterdir()) == [store.path]
    assert GrassPatchStore.discover_and_load(tmp_path).patches
    store.save()
    assert not store.dirty


def test_offscreen_brush(tmp_path):
    from PySide6.QtWidgets import QApplication, QComboBox, QSlider
    from war3py_studio.qt_ui import terrain_page, terrain_gl

    app = QApplication.instance() or QApplication([])
    bridge = SimpleNamespace(connected=True, send=Mock())
    cfg = terrain_page.StudioConfig()
    page = terrain_page.QtTerrainEditorPage(lambda: cfg, bridge=bridge)
    page._tool_btns["grass"].click()
    kinds = page.findChild(QComboBox, "_grass_kind")
    assert [kinds.itemText(i) for i in range(kinds.count())] == list(VEG_KINDS.values())
    for i in range(5):
        kinds.setCurrentIndex(i)
        assert page._grass_kind == i
    for field, value in (("_grass_ground_blend", 61), ("_grass_jitter", 83)):
        slider = page.findChild(QSlider, field)
        assert slider.value() == 35
        slider.setValue(value)
    page._on_left_down(1, 1)
    page._clear_grass()
    bridge.send.assert_not_called()
    page._w3e = SimpleNamespace(grid_w=32, grid_h=32,
                                grid_to_world=lambda x, y: (x*128, y*128),
                                world_to_grid=lambda x, y: (x/128, y/128))
    page._push_grass()
    bridge.send.assert_not_called()
    page._grass = GrassPatchStore.discover_and_load(tmp_path)
    page._schedule_autosync = Mock()
    page._on_left_down(2, 2)
    page._on_left_drag(4, 2)
    page._on_left_drag(float("nan"), 0)
    bridge.send.assert_not_called()
    page._on_left_up()
    bridge.send.assert_called_once_with({"type": "re_exec_json", "cmd": page._grass.to_re_exec_cmd()})
    assert page._grass.to_re_exec_cmd()["op"] == "set_grass_patches"
    before = page._grass.snapshot()
    assert all((p.kind, p.color, p.ground_blend, p.jitter) ==
               (4, KIND_DEFAULT_COLORS[4], .61, .83) for p in before)
    assert len(before) > 1 and page.gl_view._grass_patches == before
    view = page.gl_view
    view._w3e = page._w3e
    view._gw = view._gh = 32
    np = terrain_gl.np
    view._Z_grid = np.indices((32, 32))[0].astype(float)
    from dataclasses import replace

    sample = replace(before[0], radius=100, jitter=0, ground_blend=0)
    meshes = [view._build_grass_mesh(replace(sample, kind=k)) for k in VEG_KINDS]
    assert len({mesh[2, 5] for mesh in meshes}) == 5
    scattered = view._build_grass_mesh(replace(sample, jitter=1))
    assert not np.array_equal(scattered[:, 3:5], meshes[4][:, 3:5])
    view._grass_ground = (np.zeros((32, 32), dtype=int), [(.5, .25, .1)])
    blended = view._build_grass_mesh(replace(sample, ground_blend=1))
    np.testing.assert_allclose(blended[0, :3], np.array([.5, .25, .1]) * .68)
    view._invalidate_grass_mesh()
    with patch.object(terrain_gl, "GL") as gl:
        view._draw_grass_patches()
        batch = gl.glInterleavedArrays.call_args.args[2]
        assert batch.dtype == np.float32 and batch.flags.c_contiguous
        assert len(batch) > 0 and len(batch) % 9 == 0
        root_y = (batch[::3, 4] + batch[1::3, 4]) / 2
        np.testing.assert_allclose(batch[::3, 5], root_y / 128, atol=1e-5)
        assert np.all(batch[2::3, 5] > batch[::3, 5])
        assert np.any(np.all(np.isclose(batch[:, :3], [.55, .19, .64]), axis=1))
        gl.glEnable.assert_any_call(gl.GL_DEPTH_TEST)
        gl.glDrawArrays.assert_called_once_with(gl.GL_TRIANGLES, 0, len(batch))
        gl.glPopClientAttrib.assert_called_once()
        gl.glPopAttrib.assert_called_once()
        view._draw_grass_patches()
        assert view._grass_batch is batch
        view._invalidate_grass_mesh()
        view._draw_grass_patches()
        assert view._grass_batch is not batch
        np.testing.assert_array_equal(view._grass_batch, batch)
        view._Z_grid += 10
        view.mark_terrain_dirty(False)
        view._draw_grass_patches()
        np.testing.assert_allclose(view._grass_batch[:, 5], batch[:, 5] + 10, atol=1e-5)
    page.undo()
    assert not view._grass_meshes and view._grass_batch is None
    assert not page._grass.patches
    page.redo()
    assert page._grass.snapshot() == before
    page._grass_mode = "擦除"
    page._on_left_down(2, 2)
    page._on_left_up()
    assert len(page._grass.patches) < len(before)
    page.undo()
    page._clear_grass()
    bridge.send.assert_called_with({"type": "re_exec_json", "cmd": {"op": "clear_grass_patches"}})
    bridge.connected = False
    bridge.send.reset_mock()
    page.undo()
    assert page._grass.snapshot() == before
    bridge.send.assert_not_called()
    page.deleteLater()
    assert app is not None
