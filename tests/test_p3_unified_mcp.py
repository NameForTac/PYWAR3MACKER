import base64
import json
from pathlib import Path
import socket
import socketserver
import struct
import tempfile
import threading
import unittest
from unittest.mock import patch

from war3py_studio import mcp_server as server


PATH = "assets/cinematics/open.cinematic.json"
DOC = {"duration": 2, "keyframes": [{"time": 1, "roll": 0}, {"time": 0, "fov": 60}]}
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


def rpc(method, **params):
    return server.dispatch(dict(jsonrpc="2.0", id=1, method=method, params=params))["result"]


class Bridge(socketserver.StreamRequestHandler):
    def handle(self):
        msg = json.loads(self.rfile.readline())
        self.server.messages.append(msg)
        if msg["type"] == "re_stats_request":
            self.server.sample += 1
            passes = {"grass": self.server.sample * 1000, **{str(i): 500 for i in range(14)}}
            dx = dict(gpu_pass_us=passes, va_guard_level=2, va_used_mb=600, va_avail_mb=200,
                      va_largest_low_mb=80, terrain_tris_visible=123, cliff_tris_visible=12,
                      terrain_chunks_culled=4, crowd_lod_units=4, crowd_pose_hits=3,
                      grass_active=True, grass_blade_total=75, ssr_active=True,
                      cam_eye=[1, 2, 3], cam_focus=[0, 0, 0])
            reply = dict(type="re_stats", ok=True, stats=dict(dx11=dx))
        elif msg["type"] == "re_dx11_preview_capture":
            reply = dict(type="re_dx11_preview_frame", width=1, height=1, ts_ms=3.5, png_b64=PNG)
        else:
            op = msg["cmd"]["op"]
            reply = dict(type="re_exec_json_ack", op=op, ok=not self.server.fail,
                         error="rejected" if self.server.fail else "", result={"received": op})
        self.wfile.write(b'{"type":"log"}\n' + json.dumps(reply).encode() + b"\n")


class UnifiedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def call(self, tool, error=False, **kwargs):
        result = rpc("tools/call", name="studio_" + tool,
                     arguments=dict(project_dir=str(self.root), **kwargs))
        self.assertEqual(bool(result.get("isError")), error, result)
        text = result["content"][0]["text"]
        return text if error else json.loads(text)

    def test_catalog(self):
        page = rpc("tools/list")
        tools = list(page["tools"])
        while "nextCursor" in page:
            page = rpc("tools/list", cursor=page["nextCursor"])
            tools.extend(page["tools"])
        names = {t["name"] for t in tools}
        self.assertEqual(len(names), 54)
        self.assertEqual(len(page["tools"]), 4)
        self.assertEqual(names, {n for group in server.get_mcp_server_catalog().values() for n in group})
        for t in tools:
            schema = t["inputSchema"]
            self.assertFalse(schema["additionalProperties"])
            self.assertTrue(set(schema["required"]) <= schema["properties"].keys())
        for tool, args in [
            ("live_profiler", {"samples": 6}), ("live_capture", {"host": "192.0.2.1"}),
            ("camera_sync", {"action": "exec"}), ("bc7_bake", {"skip_existing": 1}),
            ("pack_map", {"mode": "dev", "bc_replace_source": 1}),
            ("p3_environment", {"config": {"nested": [float("nan")]}}),
            ("p3_environment", {"config": {"op": "exec"}}),
            ("sequencer_live", {"action": "load", "path": PATH, "document": DOC}),
        ]:
            self.call(tool, error=True, **args)

    def test_pack(self):
        from subprocess import CompletedProcess
        from war3py_studio.config import StudioConfig

        cfg = StudioConfig()
        cfg.project_dir = str(self.root)
        cfg.map_name = "Demo"
        cfg.map_lni_dir.mkdir(parents=True)
        with patch("war3py_studio.runner.convert_map", autospec=True, return_value=True) as convert:
            for mode in ("lni", "obj", "slk"):
                self.call("pack_map", mode=mode, bc_replace_source=True, map_name="Demo")
                self.assertEqual(convert.call_args.args[1], mode)
                self.assertEqual(convert.call_args.kwargs, {})

        def pack(cmd, **options):
            output = Path(cmd[cmd.index("--output") + 1])
            self.assertTrue(output.is_relative_to(options["cwd"]))
            output.write_bytes(b"map")
            return CompletedProcess(cmd, 0, "", "")

        with patch("subprocess.run", side_effect=pack) as run:
            for mode, replace in (("dev", True), ("release", False), ("release", True)):
                self.call("pack_map", mode=mode, bc_replace_source=replace, map_name="Demo")
                cmd = run.call_args.args[0]
                self.assertEqual(cmd[cmd.index("--mode") + 1], mode)
                self.assertEqual("--bc-replace-source" in cmd, mode == "release" and replace)
                self.assertEqual(cfg.map_w3x_path.read_bytes(), b"map")
        for code in (0, 1):
            with patch("subprocess.run", return_value=CompletedProcess([], code, "", "")):
                self.call("pack_map", mode="release", map_name="Demo", error=True)
                self.assertEqual(cfg.map_w3x_path.read_bytes(), b"map")

    def test_sequence(self):
        saved = self.call("sequencer_edit", path=PATH, document=DOC)
        self.assertEqual(saved["document"]["keyframes"][0]["time"], 0)
        for field, value in (("time", 0), ("time", -1), ("fov", 180), ("roll", 181),
                             ("exposure", -1), ("eye", [1, float("inf"), 3])):
            doc = {"keyframes": [{"time": 0}, {"time": 1, field: value}]}
            self.call("sequencer_edit", error=True, path=PATH, document=doc)
        self.assertEqual(saved, self.call("sequencer_inspect", path=PATH))
        (self.root / PATH).write_text(json.dumps(DOC), encoding="utf8")
        self.call("sequencer_inspect", path=PATH, error=True)

    def test_paths(self):
        for path in ("../x", r"..\x", "assets/cinematics/../x.cinematic.json",
                     "assets/other.cinematic.json", "C:/x", "assets/cinematics/file.json"):
            self.call("sequencer_edit", error=True, path=path, document=DOC)
        with patch.object(socket, "create_connection") as connect:
            for path in ("../x.png", "src/x.png", "captures/x.exe", "captures/../x.png"):
                self.call("live_capture", error=True, path=path)
            connect.assert_not_called()
        self.call("bc7_bake", subdir="../src", error=True)
        self.call("bc7_inspect", path="../x.dds", error=True)
        with patch.object(Path, "is_symlink", return_value=True):
            self.call("sequencer_edit", error=True, path=PATH, document=DOC)

    def test_bc(self):
        folder = self.root / "assets/vfx"
        folder.mkdir(parents=True)
        header = bytearray(148)
        header[:4], header[84:88] = b"DDS ", b"DX10"
        for offset, value in [(4, 124), (12, 64), (16, 64), (76, 32), (128, 98)]:
            struct.pack_into("<I", header, offset, value)
        (folder / "x.dds").write_bytes(header + bytes(4096))
        (folder / "bad.dds").write_bytes(b"DDS")
        info = self.call("bc7_inspect", path="assets/vfx/x.dds")
        self.assertEqual(info["files"][0]["dxgi_format"], 98)
        report = self.call("bc7_inspect")
        self.assertEqual(len(report["invalid_dds"]), 1)
        self.assertAlmostEqual(report["compression_ratio"], 16384 / 4244)
        with patch("war3py_studio.core.bc_texture_baker.bake_project_textures",
                   return_value=dict(exit_code=0, dds_bytes=4244, uncompressed_rgba_bytes=16384,
                                     compression_ratio=16384 / 4244, baked_count=1)) as bake:
            data = self.call("bc7_bake", subdir="vfx", max_dim=512, skip_existing=False, threads=3)
            bake.assert_called_once_with(folder, max_dim=512, skip_existing=False, threads=3)
            self.assertEqual(data["estimated_vram_saved_bytes"], 12140)

    def test_loopback(self):
        tcp = socketserver.TCPServer(("127.0.0.1", 0), Bridge)
        self.addCleanup(tcp.server_close)
        tcp.messages, tcp.sample, tcp.fail = [], 0, False
        thread = threading.Thread(target=tcp.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(tcp.shutdown)
        connect = socket.create_connection

        def loopback(addr, timeout):
            self.assertEqual(addr, ("127.0.0.1", 15679))
            return connect(tcp.server_address, timeout)

        with patch.object(socket, "create_connection", loopback):
            for tool, op, args, fields in [
                ("p3_environment", "set_p3_config", {"config": {"grass_density": 2}}, {"grass_density": 2}),
                ("depth_decal", "upsert_depth_decal", dict(action="upsert", decal={"id": "d"}), {"id": "d"}),
                ("depth_decal", "remove_depth_decal", dict(action="remove", id="d"), {"id": "d"}),
                ("depth_decal", "clear_depth_decals", dict(action="clear"), {}),
                ("camera_sync", "camera_sync_set", dict(action="set", camera={"enabled": True}), {"enabled": True}),
                ("camera_sync", "camera_sync_get", dict(action="get"), {}),
                ("camera_sync", "camera_sync_set", dict(action="release"), {"enabled": False}),
            ]:
                self.assertEqual(self.call(tool, host="localhost", **args)["received"], op)
                self.assertEqual(tcp.messages[-1], dict(type="re_exec_json", cmd=dict(op=op, **fields)))
            saved = self.call("sequencer_edit", path=PATH, document=DOC)
            for source in (dict(path=PATH), dict(document=DOC)):
                self.call("sequencer_live", action="load", **source)
                self.assertEqual(tcp.messages[-1]["cmd"], dict(op="sequencer_load", document=saved["document"]))
            for action in ("play", "pause", "seek", "stop", "status"):
                extra = {"time": 0.25} if action == "seek" else {}
                self.call("sequencer_live", action=action, **extra)
                self.assertEqual(tcp.messages[-1]["cmd"], dict(op="sequencer_" + action, **extra))
            stats = self.call("live_profiler", samples=2)
            self.assertEqual(len(stats["gpu_pass_ms"]), 15)
            self.assertEqual(stats["gpu_pass_ms"]["grass"], 1.5)
            self.assertEqual(stats["crowd_pose_hit_rate"], 0.75)
            self.assertEqual(stats["va_guard_level"], 2)
            self.assertEqual(self.call("live_capture", width=1, height=1)["png_b64"], PNG)
            self.assertEqual(tcp.messages[-1], dict(type="re_dx11_preview_capture", width=1,
                                                    height=1, async_encode=False))
            capture = self.call("live_capture", path="captures/a.png")
            self.assertNotIn("png_b64", capture)
            self.assertEqual((self.root / capture["path"]).read_bytes(), base64.b64decode(PNG))
            tcp.fail = True
            self.assertIn("rejected", self.call("camera_sync", action="get", error=True))
