import json
import os
import struct
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from war3py_studio import mcp_server as server
from war3py_studio.core.map_health_auditor import audit_project_health


def call(name, **kwargs):
    response = server.dispatch(dict(jsonrpc="2.0", id=1, method="tools/call",
                                    params=dict(name="studio_" + name, arguments=kwargs)))["result"]
    assert not response.get("isError"), response
    return json.loads(response["content"][0]["text"])


@pytest.fixture
def project(tmp_path):
    for name in ["rock.png", "wall.tga", "icons/a.png", "ui/b.blp", "d4_world_splat.png",
                 "ReplaceableTextures/CommandButtons/c.png", "tree.glb", "gate.mdx"]:
        path = tmp_path / "src/assets" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as out:
            out.truncate({"tree.glb": 10 << 20, "gate.mdx": 4 << 20}.get(name, 256 << 10))
    dds = bytearray(164)
    dds[:4] = b"DDS "
    dds[84:88] = b"DX10"
    for offset, value in [(4, 124), (12, 4), (16, 4), (76, 32), (128, 98)]:
        struct.pack_into("<I", dds, offset, value)
    (tmp_path / "src/assets/wall.DDS").write_bytes(dds)
    for name in ("level.scene.json", "fx.mmrfx", "objects.json"):
        (tmp_path / name).write_text(json.dumps({"assets": ["missing.glb", "assets\\TREE.glb"]}))
    (tmp_path / "src/game.py").write_text(
        "import time\nif GetLocalPlayer() == player:\n    CreateUnit()\ntime.time()\n"
        "units = set()\nfor u in units:\n    UnitDamageTarget(u)\n"
        "state.damage = mmr_dx11_query()\n# random.random()\n")
    return tmp_path


def test_audit(project):
    report = audit_project_health(project)
    assert report == call("map_health_audit", project_dir=str(project))
    assert report["categories"] == dict(texture=1, missing=3, model=2, desync=4)
    assert report["counts"] == dict(critical=7, warning=3, info=0)
    assert 0 <= report["score"] < 100
    assert report["savings"]["estimated_saved_bytes"] == 448 << 10
    assert [f["line"] for f in report["findings"] if f["category"] == "desync"] == [3, 4, 7, 8]
    catalog = call("p4_asset_catalog", project_dir=str(project))
    assert catalog["bc7_coverage_percent"] == 50
    assert len(catalog["assets"]) == 5


def test_dialog(project):
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication
    from war3py_studio.qt_ui.map_health_dialog import MapHealthDialog, markdown_report
    app = QApplication.instance() or QApplication([])
    dlg = MapHealthDialog(project)
    dlg.show()
    assert QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
    assert dlg.report == audit_project_health(project)
    assert not dlg.grab().isNull()
    dlg.level.setCurrentIndex(1)
    assert sum(not dlg.table.isRowHidden(i) for i in range(10)) == 7
    assert "src/game.py:3" in markdown_report(dlg.report)
    dlg.close()


def test_clean_and_scope(tmp_path):
    assert audit_project_health(tmp_path)["score"] == 100
    (tmp_path / "game.py").write_text(
        "def one():\n    units = set()\n"
        "def two(units):\n    for u in units:\n        UnitDamageTarget(u)\n"
        "if GetLocalPlayer() == player:\n    DisplayText()\n"
        "for u in sorted(set(units)):\n    UnitDamageTarget(u)\n")
    assert audit_project_health(tmp_path)["findings"] == []


def test_catalog():
    names = []
    params = {}
    for count in (30, 10, 6, 4, 4):
        page = server.dispatch(dict(jsonrpc="2.0", method="tools/list", id=1, params=params))["result"]
        assert len(page["tools"]) == count
        names.extend(t["name"] for t in page["tools"])
        params["cursor"] = page.get("nextCursor")
    assert params["cursor"] is None
    assert len(set(names)) == len(server.TOOLS) == 54


@pytest.mark.parametrize("name,args,op", [
    ("ai_director_stage", dict(climate_preset="forest_dawn"), "set_p3_config"),
    ("p4_set_environment", dict(config=dict(local_shadow_enabled=True)), "set_p4_config"),
    ("p4_sample_surface", dict(x=3, y=-4), "sample_surface_material"),
    ("p4_set_reverb", dict(preset="cavern", wet=.65), "audio_reverb_set"),
])
def test_offline(name, args, op):
    with patch.object(server, "_exchange", side_effect=ConnectionRefusedError("offline")) as send:
        preview = call(name, **args, dry_run=True)
        send.assert_not_called()
        assert preview["commands"][0]["op"] == op
        result = call(name, **args, dry_run=False)
        assert result["status"] == "degraded" and result["failed_step"] == op


def test_stage():
    args = dict(climate_preset="rainy_sanctuary", lights=[dict(id="lamp", intensity=2)],
                camera_track=dict(keyframes=[dict(time=2), dict(time=0)]),
                profile_live=True, capture_live=True, dry_run=False)
    with patch.object(server, "_command", return_value={}) as send, \
            patch("war3py_studio.core.bridge_client.StudioBridgeClient", autospec=True) as bridge, \
            patch.object(server, "_capture", return_value={"png_b64": "sample"}), \
            patch.object(server, "_profile", return_value={"gpu_pass_ms": {"local_shadow": 2, "combat_hud": 1}}):
        result = call("ai_director_stage", **args)
        assert result["status"] == "ok" and result["capture"]["png_b64"]
        assert result["profile"]["slowest_pass"] == "local_shadow"
        assert result["commands"][1]["reverb_preset"] == 2
        assert result["commands"][3]["document"]["keyframes"][0]["time"] == 0
        bridge.return_value.send_re_light_update.assert_called_once()
        assert send.call_count == 4
        send.reset_mock()
        for override in (dict(reverb_wet=.7), dict(camera_track={"keyframes": []}),
                         dict(lights=[{"id": "a", "radius": -1}])):
            with pytest.raises(ValueError):
                server._call(dict(name="studio_ai_director_stage", arguments={**args, **override}))
        send.assert_not_called()
