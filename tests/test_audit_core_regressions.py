import json
import socket
import tempfile
import threading
import tomllib
import unittest
from pathlib import Path

from PIL import Image

from war3py_studio.cli import run_cli
from war3py_studio.core.bridge_client import StudioBridgeClient
from war3py_studio.core.desync_diagnoser import diagnose_desync_snapshots
from war3py_studio.core.disbtn_fallback import ensure_missing_disbtn_icons, make_disbtn_rgba
from war3py_studio.core.mmr_importer import MmrMpakFinder
from war3py_studio.core.mpak_builder import build_mpak, build_mpak_from_mapping, parse_mpak
from war3py_studio.core.runtime_sdk_manifest import load_runtime_sdk_manifest
from war3py_studio.project_meta import ProjectMeta, _toml_escape, save_project_meta


class AuditCoreRegressionTests(unittest.TestCase):
    def test_mpak_roundtrip_and_pyd_abi_name(self):
        self.assertEqual(parse_mpak(build_mpak_from_mapping({"x": b"abc"}))["x"], b"abc")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "pkg.cp314-win32.pyd"
            p.write_bytes(b"native")
            entries = parse_mpak(build_mpak(td, compile_py=False))
            meta = [v for k, v in entries.items() if k.endswith(".meta.json")][0]
            self.assertEqual(json.loads(meta)["module"], "pkg")

    def test_pyc_magic_mismatch_is_clear(self):
        finder = MmrMpakFinder(build_mpak_from_mapping({"bad.pyc": b"BAD!" + bytes(12) + b"x"}))
        with self.assertRaises(ImportError):
            finder.find_spec("bad").loader.exec_module(type("M", (), {"__dict__": {}})())

    def test_project_meta_preserves_root_keys_and_array_tables_across_saves(self):
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            toml_path = proj / "project.toml"
            toml_path.write_text(
                'mpak_compression = "zstd"\n\n'
                "[map]\nreal_name = \"Demo\"\n\n"
                "[engine]\ncustom_flag = true\n\n"
                "[[custom_item]]\nid = \"A001\"\n\n"
                "[[player]]\nslot = 0\nname = \"P1\"\n",
                encoding="utf-8",
            )
            meta = ProjectMeta(real_name="Demo2")
            save_project_meta(proj, meta)
            save_project_meta(proj, meta)
            text = toml_path.read_text(encoding="utf-8")
            parsed = tomllib.loads(text)
            self.assertEqual(parsed.get("mpak_compression"), "zstd")
            self.assertEqual(parsed.get("engine", {}).get("custom_flag"), True)
            self.assertEqual(parsed.get("custom_item"), [{"id": "A001"}])
            self.assertEqual(len(parsed.get("player", [])), len(meta.player_slots))

    def test_escape_desync_rtt_and_disjoint_windows(self):
        self.assertIn("\\n", _toml_escape("a\nb"))
        frames_a = [{"tick": i, "combined_hash64": i} for i in range(256)]
        frames_b = frames_a[1:] + [{"tick": 256, "combined_hash64": 256}]
        self.assertFalse(diagnose_desync_snapshots({"frames": frames_a}, {"frames": frames_b}).diverged)

        # Disjoint 256-frame windows must NOT be reported as synced.
        frames_disjoint = [{"tick": 500 + i, "combined_hash64": 500 + i} for i in range(256)]
        rep = diagnose_desync_snapshots({"frames": frames_a}, {"frames": frames_disjoint})
        self.assertTrue(rep.diverged)

        with self.assertRaises(ValueError):
            make_disbtn_rgba(b"", 0, 1)

    def test_disbtn_preserves_nested_replaceable_textures_directory(self):
        with tempfile.TemporaryDirectory() as td:
            assets = Path(td) / "assets"
            nested = assets / "ReplaceableTextures" / "CommandButtons"
            nested.mkdir(parents=True)
            Image.new("RGBA", (8, 8), (200, 100, 50, 255)).save(nested / "BTNSword.png")
            generated = ensure_missing_disbtn_icons(assets)
            expected = assets / "ReplaceableTextures" / "CommandButtonsDisabled" / "DISBTNSword.png"
            self.assertEqual(generated, [expected])
            self.assertTrue(expected.is_file())
            # Second pass must recognize existing nested DISBTN icon.
            self.assertEqual(ensure_missing_disbtn_icons(assets), [])

    def test_cli_desync_diff_executes_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            p_a = Path(td) / "host.json"
            p_b = Path(td) / "client.json"
            p_c = Path(td) / "bad.json"
            p_a.write_text(json.dumps({"frames": [{"tick": 1, "combined_hash64": 11}]}), encoding="utf-8")
            p_b.write_text(json.dumps({"frames": [{"tick": 1, "combined_hash64": 11}]}), encoding="utf-8")
            p_c.write_text(json.dumps({"frames": [{"tick": 1, "combined_hash64": 99}]}), encoding="utf-8")
            self.assertEqual(run_cli(["desync-diff", str(p_a), str(p_b)]), 0)
            self.assertEqual(run_cli(["desync-diff", str(p_a), str(p_c)]), 2)

    def test_bridge_client_restores_params_on_failure_and_sends_batch(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.listen(1)
        received = []

        def _accept():
            conn, _ = srv.accept()
            conn.settimeout(2.0)
            try:
                data = conn.recv(4096)
                received.append(data)
            finally:
                conn.close()
                srv.close()

        t = threading.Thread(target=_accept, daemon=True)
        t.start()
        client = StudioBridgeClient("127.0.0.1", port)
        try:
            self.assertTrue(client.connect(timeout=1.0))
            self.assertTrue(client.send_render_params_batch({"bloom_intensity": 0.5}))
            t.join(timeout=2.0)
            self.assertTrue(received and b"render_param_set_batch" in received[0])
            client.close()
            # Failed send after disconnect must preserve existing cached param value.
            self.assertFalse(client.send_render_param("bloom_intensity", 0.9))
            self.assertEqual(client._params.get("bloom_intensity"), 0.5)
        finally:
            client.destroy()

    def test_manifest_root_type(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "m.json"
            p.write_text("[]", encoding="utf8")
            with self.assertRaises(ValueError):
                load_runtime_sdk_manifest(p)


if __name__ == "__main__":
    unittest.main()
