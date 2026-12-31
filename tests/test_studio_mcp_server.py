import base64
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from war3py_studio import mcp_server as server


def request(method, **params):
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}


class StudioTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def call(self, tool, error=False, **args):
        args["project_dir"] = str(self.root)
        result = server.dispatch(request("tools/call", name="studio_" + tool, arguments=args))["result"]
        self.assertEqual(bool(result.get("isError")), error, str(result)[:500])
        part = result["content"][0]
        if part["type"] == "image":
            return base64.b64decode(part["data"])
        return part["text"] if error else json.loads(part["text"])

    def test_protocol(self):
        for version in server.VERSIONS:
            reply = server.dispatch(request("initialize", protocolVersion=version))
            self.assertEqual(reply["result"]["protocolVersion"], version)
        tools = server.dispatch(request("tools/list"))["result"]["tools"]
        self.assertEqual(len({t["domain"] for t in tools}), 7)
        self.assertEqual(len({t["name"] for t in tools}), 30)
        self.assertTrue(all(not t["inputSchema"]["additionalProperties"] for t in tools))
        self.assertIsNone(server.dispatch({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_headless(self):
        data = json.dumps(request("ping")).encode()
        code = ("import sys,main; assert main.main()==0; "
                "assert not any(k.startswith('PySide6') for k in sys.modules)")
        proc = subprocess.run([sys.executable, "-B", "-c", code, "--mcp"], timeout=10,
                              input=data+b"\nContent-Length: %d\r\n\r\n"%len(data)+data,
                              capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        line, framed = proc.stdout.split(b"\n", 1)
        header, body = framed.split(b"\r\n\r\n")
        self.assertEqual(header, b"Content-Length: %d"%len(body))
        self.assertEqual(json.loads(line)["result"], {})
        self.assertEqual(json.loads(body), json.loads(line))

    def test_workspace(self):
        self.assertEqual(self.call("workspace_info", map_name="demo")["map_name"], "demo")
        output = io.StringIO()
        with contextlib.redirect_stdout(output), patch.object(server, "_run", side_effect=lambda *_: print("noise")):
            self.call("workspace_info")
        self.assertEqual(output.getvalue(), "")

    def test_objects(self):
        args = dict(kind="unit", id="hfoo")
        self.call("objects_edit", **args, fields={"hp": 5})
        self.call("objects_edit", **args, fields={"name": "步兵"})
        with patch.object(os, "replace", side_effect=PermissionError):
            self.call("objects_edit", **args, fields={"hp": 7}, error=True)
        self.assertEqual(self.call("objects_query", **args), {"hp": 5, "name": "步兵"})
        self.assertEqual(len(list((self.root / "objects").iterdir())), 1)

    def test_limits(self):
        for path in ("../x.glb", r"\\server\share\x.glb", "x\0.glb", "C:/x.glb", "x:ads.glb"):
            self.call("assets_import", path=path, error=True)
        with patch.object(server.socket, "create_connection") as connect:
            for args in [{"host": "example.org"}, {"timeout_sec": 31}, {"timeout_sec": .1},
                         {"timeout_sec": float("nan")}]:
                self.call("live_exec", error=True, **args)
            connect.assert_not_called()

    def test_terrain(self):
        from war3py_studio.terrain_editor.ai_ops import W3eMap
        from war3py_studio.terrain_editor.ai_bridge import save_w3e, load_w3e
        folder = self.root / "dist/maps/demo/map"
        folder.mkdir(parents=True)
        terrain = W3eMap(11, b"L", 0, ["Ldrt"], ["CLdi"], 33, 33, -2048, -2048,
                         *[[v]*1089 for v in (8192, 0, 0, 0, 2)])
        save_w3e(folder / "war3map.w3e", terrain)
        self.assertTrue(self.call("terrain_inspect", map_name="demo"))
        self.call("terrain_edit", map_name="demo", ops=[
            dict(op="sculpt_height", mode="raise", x=0, y=0, radius=256, delta=32)])
        self.assertGreater(load_w3e(folder / "war3map.w3e").ground_heights[544], 8192)
        self.assertTrue(self.call("terrain_audit", map_name="demo"))
        self.assertTrue(self.call("terrain_render_topdown", map_name="demo").startswith(b"\x89PNG"))

    def test_frozen(self):
        with patch.object(sys, "frozen", True, create=True):
            config = tomllib.loads(server.build_mcp_client_config("codex"))
            entry = config["mcp_servers"]["war3py-studio"]
            self.assertEqual(entry, {"command": sys.executable, "args": ["--mcp"]})

    def test_vfx(self):
        import types
        fake = types.ModuleType("mmrfx_mcp.server")
        def delegate(req):
            return {"result": {"content": [{"type": "text", "text": json.dumps(req["params"])}]}}
        fake.dispatch = delegate
        with patch.dict(sys.modules, {"mmrfx_mcp.server": fake}):
            self.assertEqual(self.call("vfx_catalog", limit=1)["name"], "mmrfx_catalog")
        with patch.dict(sys.modules, {"mmrfx_mcp.server": None}):
            self.assertIn("mmrfx_mcp.server", self.call("vfx_catalog", error=True))

    def test_documents(self):
        from war3py_studio.core.render_scene_doc import RenderSceneDocument
        from war3py_studio.core.unit_timeline_doc import UnitTimelineDocument
        for kind, path, doc in [
            ("scene", "assets/scenes/test.scene.json", json.loads(RenderSceneDocument().to_json_str())),
            ("timeline", "assets/timelines/test.unit_timeline.json", UnitTimelineDocument.new_for_unit("hfoo").to_dict()),
            ("ui", "assets/ui/demo.json", {"widgets": []})]:
            with self.subTest(kind=kind):
                saved = self.call(kind+"_edit", path=path, document=doc)
                self.assertEqual(self.call(kind+"_inspect", path=path), saved)
                if kind == "ui":
                    self.assertIsInstance(self.call("ui_audit", path=path), list)

    def test_assets(self):
        from PIL import Image
        (self.root / "test.fbx").write_bytes(b"fixture")
        self.call("assets_import", path="test.fbx")
        self.assertIn("assets/models/test.fbx", self.call("assets_list"))
        Image.new("RGB", (10, 7)).save(self.root / "assets/a.png")
        self.assertEqual(self.call("assets_inspect", path="assets/a.png")["height"], 7)

    def test_settings(self):
        from PySide6.QtWidgets import QApplication, QMessageBox
        from war3py_studio.config import StudioConfig
        from war3py_studio.qt_ui.main_window import War3PyMainWindow, QtSettingsDialog
        app = QApplication.instance() or QApplication([])
        cfg = StudioConfig()
        cfg.project_dir = str(self.root)
        window = War3PyMainWindow(cfg)
        seen = []
        with patch.object(QtSettingsDialog, "exec", lambda dlg: seen.append(dlg)):
            window.mcp_button.click()
        dlg = seen[0]
        self.assertEqual(dlg.tabs.currentWidget(), dlg.mcp_tab)
        for i in range(4):
            dlg.mcp_client.setCurrentIndex(i)
            text = dlg.mcp_preview.toPlainText()
            self.assertTrue(tomllib.loads(text) if i == 1 else json.loads(text))
        dlg._test_mcp()
        self.assertIn("自检通过", dlg.mcp_status.text())
        path = self.root / ".gemini/antigravity/mcp_config.json"
        path.parent.mkdir(parents=True)
        path.write_bytes(b'{"other":1}')
        with patch.object(Path, "home", return_value=self.root), patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            dlg._write_mcp()
        self.assertEqual(json.loads(path.read_bytes())["other"], 1)
        self.assertIn("war3py-studio", json.loads(path.read_bytes())["mcpServers"])
        self.assertEqual(next(path.parent.glob("*.bak")).read_bytes(), b'{"other":1}')
        dlg.deleteLater()
        window.deleteLater()


if __name__ == "__main__":
    unittest.main()
