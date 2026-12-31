import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from war3py_studio.terrain_editor.grass_patch_store import GrassPatchStore, FILENAME, PRESETS


def test_empty_and_roundtrip(tmp_path):
    store = GrassPatchStore.discover_and_load(tmp_path)
    store.save()
    assert not list(tmp_path.iterdir())
    assert store.to_re_exec_cmd() == {"op": "clear_grass_patches"}
    assert store.paint(-1800, -3000, 180, 1.2)
    store.save()
    data = json.loads((tmp_path / "assets" / "d4_pbr" / FILENAME).read_text())
    assert data == {"version": 1, "patches": [dict(x=-1800, y=-3000, radius=180,
                    density=1.2, height=1, color=[.22, .34, .19])]}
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
                                               height=.3, color=[0, 1, .2])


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
    for data in ("{", '{"version":2,"patches":[]}', '{"version":1,"patches":[null]}'):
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
    from PySide6.QtWidgets import QApplication
    from war3py_studio.qt_ui import terrain_page, terrain_gl

    app = QApplication.instance() or QApplication([])
    bridge = SimpleNamespace(connected=True, send=Mock())
    cfg = terrain_page.StudioConfig()
    page = terrain_page.QtTerrainEditorPage(lambda: cfg, bridge=bridge)
    page._tool_btns["grass"].click()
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
    assert len(before) > 1 and page.gl_view._grass_patches == before
    view = page.gl_view
    view._w3e = page._w3e
    view._gw = view._gh = 32
    view._Z_grid = terrain_gl.np.zeros((32, 32))
    with patch.object(terrain_gl, "GL") as gl:
        view._draw_grass_patches()
        assert gl.glVertex3f.call_count == len(before) * 17
        gl.glPopAttrib.assert_called_once()
    page.undo()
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
