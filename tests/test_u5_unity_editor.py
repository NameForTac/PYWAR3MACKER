# -*- coding: utf-8 -*-
"""Phase U5 Unity Render Engine Editor, AOT Shader Cook & Live Link regression tests."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from war3py_studio.core.bridge_client import StudioBridgeClient
from war3py_studio.core.render_scene_doc import (
    BUILTIN_HLSL_TEMPLATES,
    RenderSceneDocument,
    ShaderCookService,
    parse_mmrs02_bytes,
)
from war3py_studio.core.runtime_sdk_manifest import (
    resolve_render_sdk_paths,
    resolve_shader_cook_exe,
)


class TestU5RenderSceneDocAndCook(unittest.TestCase):
    def test_01_sdk_locators_find_cook_exe_and_sdks(self) -> None:
        exe = resolve_shader_cook_exe()
        self.assertIsNotNone(exe)
        self.assertTrue(exe.is_file())
        paths = resolve_render_sdk_paths()
        self.assertIsNotNone(paths["shader_cook"])
        self.assertIsNotNone(paths["python"])
        self.assertIsNotNone(paths["lua"])
        self.assertIsNotNone(paths["engine_dll"])

    def test_02_scene_document_presets_undo_redo_and_cycle_validation(self) -> None:
        for preset in ("empty", "dark_gothic", "anime_cel", "xianxia_jade"):
            doc = RenderSceneDocument.from_preset(preset)
            self.assertEqual(doc.validate(), [], f"preset {preset} failed validate")
            snap = doc.build_gizmo_snapshot("volumes", "environment")
            self.assertIn("volumes", snap)
            self.assertIn("lights", snap)
            self.assertIn("objects", snap)

        doc = RenderSceneDocument.from_preset("empty")
        a = doc.add_item("game_objects", "mesh", id="obj_a")
        b = doc.add_item("game_objects", "point_light", id="obj_b", parent="obj_a")
        self.assertEqual(a["id"], "obj_a")
        self.assertEqual(b["parent"], "obj_a")
        self.assertEqual(doc.validate(), [])

        # Introduce parent cycle and ensure validate detects it
        doc.update_item("game_objects", "obj_a", {"parent": "obj_b"})
        errs = doc.validate()
        self.assertTrue(any("cycle" in e.lower() for e in errs), errs)

        # Undo restores valid acyclic state
        self.assertTrue(doc.can_undo())
        self.assertTrue(doc.undo())
        self.assertEqual(doc.validate(), [])

        # Delete parent clears dangling parent ref on child
        self.assertTrue(doc.delete_item("game_objects", "obj_a"))
        child = doc.find_item("game_objects", "obj_b")
        self.assertIsNotNone(child)
        self.assertFalse(child.get("parent"))

    def test_03_real_aot_cook_and_mmrs02_reflection_all_templates(self) -> None:
        svc = ShaderCookService()
        with tempfile.TemporaryDirectory(prefix="u5_test_cook_") as td:
            for name, src in BUILTIN_HLSL_TEMPLATES.items():
                out_mmrs = Path(td) / f"{name}.mmrs"
                res = svc.cook_source_temp(src, out_mmrs, shader_name=f"{name}.hlsl")
                self.assertTrue(res.ok, f"{name} failed: {res.stdout}\n{res.stderr}")
                self.assertGreater(len(res.mmrs_bytes), 64)
                self.assertIsNotNone(res.reflection)
                self.assertEqual(res.reflection.magic, "MMRS02")
                self.assertGreater(len(res.reflection.properties), 0)

        # Truncated MMRS02 bytes must fail safely without exceptions
        self.assertIsNone(parse_mmrs02_bytes(b""))
        self.assertIsNone(parse_mmrs02_bytes(b"BADMAGIC" + b"\x00" * 64))
        self.assertIsNone(parse_mmrs02_bytes(b"MMRS02\x00\x00" + b"\x00" * 20))

    def test_04_bridge_client_re_methods_and_stats_cache(self) -> None:
        cli = StudioBridgeClient("127.0.0.1", 15679)
        sent = []
        cli.send = lambda payload: (sent.append(payload) or True)  # type: ignore[method-assign]
        self.assertTrue(cli.send_re_scene_apply({"volumes": []}, scene_key="k1"))
        self.assertTrue(cli.send_re_volume_update("v1", profile={"exposure": 1.25}, weight=0.9, scene_key="k1"))
        self.assertTrue(cli.send_re_material_update("m1", floats={"_Roughness": 0.3}, colors={"_BaseColor": [1, 1, 1, 1]}))
        self.assertTrue(cli.send_re_transform_update("o1", pos=[1, 2, 3], scale=[2, 2, 2]))
        self.assertTrue(cli.send_re_shader_hot_reload("s1", mmrs_b64="TU1SUzAy"))
        self.assertTrue(cli.request_re_stats())
        self.assertTrue(cli.send_re_scene_unload("k1"))
        self.assertEqual(len(sent), 7)

        cli._dispatch_msg({"type": "re_stats", "ok": True, "stats": {"dx11": {"live_fps": 60.0}}})
        self.assertEqual(cli.get_re_stats().get("dx11", {}).get("live_fps"), 60.0)

    def test_05_qt_render_engine_page_headless_smoke(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from war3py_studio.config import StudioConfig
        from war3py_studio.qt_ui.scene_editor_page import QtRenderEnginePage

        app = QApplication.instance() or QApplication([])
        cfg = StudioConfig()
        gizmos_seen = []
        page = QtRenderEnginePage(lambda: cfg, on_gizmos_changed=gizmos_seen.append)
        page.new_scene("dark_gothic")
        page.select_item("volumes", "environment")
        app.processEvents()
        self.assertTrue(len(gizmos_seen) >= 1)
        page.show_stats({"dx11": {"live_fps": 59.9, "render_ms_avg": 2.1, "prewarm_done": True}, "shader_compiles": 0})
        self.assertIn("FPS=59.9", page.stats.text())
        self.assertIn("D3DCompile=0", page.stats.text())
        page.shutdown()
        page.deleteLater()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
