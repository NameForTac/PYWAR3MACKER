from __future__ import annotations

import json
import os
import shutil
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path

from war3py_studio.core.renderer_x64_bridge import AssetOverrideModel, RendererX64Controller, validate_rawcode


@contextmanager
def workspace_tempdir():
    """Use a workspace-local fixture because the managed temp ACL is restricted."""
    parent = Path(__file__).resolve().parent / "_v200_runtime_tmp"
    parent.mkdir(exist_ok=True)
    directory = parent / uuid.uuid4().hex
    directory.mkdir()
    try:
        yield str(directory)
    finally:
        shutil.rmtree(directory, ignore_errors=True)
        try:
            parent.rmdir()
        except OSError:
            pass


class AssetOverrideModelTests(unittest.TestCase):
    def test_v2_schema_validation_and_numeric_clamping(self):
        with workspace_tempdir() as td:
            root = Path(td) / "assets"
            root.mkdir()
            path = root / "asset_override.json"
            model = AssetOverrideModel(path, asset_root=root, data={
                "version": 2,
                "units": {"Hpal": {"path": "units/Hpal.glb", "scale": 999.0, "roughness": -1.0, "metallic": 2.0}},
                "doodads": {},
                "terrain_tiles": {},
                "biomes": {"Fractured Peaks": {"path": "biomes/peaks.glb"}},
            })
            unit = model.data["units"]["Hpal"]
            self.assertEqual(unit["scale"], 100.0)
            self.assertEqual(unit["roughness"], 0.04)
            self.assertEqual(unit["metallic"], 1.0)
            self.assertEqual(model.data["version"], 2)

    def test_rawcode_is_strict_four_ascii_characters(self):
        self.assertEqual(validate_rawcode("Hpal"), "Hpal")
        for value in ("hfo", "hfooo", "hfoo ", "测试12", None, 1234, "h-oo"):
            with self.assertRaises(ValueError):
                validate_rawcode(value)

    def test_path_traversal_and_unc_are_rejected(self):
        with workspace_tempdir() as td:
            root = Path(td) / "assets"
            root.mkdir()
            path = root / "asset_override.json"
            model = AssetOverrideModel(path, asset_root=root)
            for bad in ("../outside.glb", r"..\..\Windows\win.ini", r"\\server\share\evil.glb", "C:\\evil.glb", "bad\x00.glb"):
                with self.assertRaises(ValueError, msg=bad):
                    model.set_override("units", "Hpal", {"path": bad})

    def test_atomic_round_trip_and_hot_reload_callback(self):
        with workspace_tempdir() as td:
            root = Path(td) / "assets"
            root.mkdir()
            path = root / "asset_override.json"
            reloaded = []
            model = AssetOverrideModel(path, asset_root=root, on_hot_reload=reloaded.append)
            model.set_override("units", "hfoo", {"path": "units/hfoo.glb", "scale": 1.25, "shadow_cast": True})
            saved = model.save()
            self.assertEqual(saved, path)
            self.assertEqual(reloaded, [path])
            decoded = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(decoded["units"]["hfoo"]["scale"], 1.25)
            self.assertEqual(list(root.glob("*.tmp")), [])
            loaded = AssetOverrideModel.from_file(path, asset_root=root)
            self.assertEqual(loaded.data, model.data)


class RendererX64ControllerTests(unittest.TestCase):
    def _controller(self, td: str) -> RendererX64Controller:
        exe = Path(td) / "mmr_renderer_64.exe"
        exe.write_bytes(b"placeholder")
        return RendererX64Controller(renderer_path=exe)

    def test_safe_standalone_and_attach_command_construction(self):
        with workspace_tempdir() as td:
            controller = self._controller(td)
            command = controller.build_standalone_command("Fractured Peaks", Path(td) / "out image.png", Path(td) / "diag dir", Path(td) / "override.json")
            self.assertEqual(command[1:3], ["--standalone", "--biome"])
            self.assertIn("--out-png", command)
            self.assertTrue(any("out image.png" in argument for argument in command))
            self.assertEqual(controller.build_attach_command(4242)[-2:], ["--attach-pid", "4242"])
            with self.assertRaises(ValueError):
                controller.build_attach_command(0)

    def test_telemetry_parsing(self):
        payload = '{"fps": 59.5, "gpu_pass_us": 1234, "vram_bytes": 987654, "gbuffer_4mrt_active": true}'
        self.assertEqual(RendererX64Controller.parse_telemetry(payload), {
            "fps": 59.5,
            "gpu_pass_us": 1234.0,
            "vram_bytes": 987654,
            "gbuffer_4mrt_active": True,
        })
        self.assertIsNone(RendererX64Controller.parse_telemetry("[INFO] renderer ready"))
        self.assertEqual(RendererX64Controller.parse_telemetry({"telemetry": {"fps": 60, "gbuffer_4mrt_active": "on"}}), {"fps": 60.0, "gbuffer_4mrt_active": True})
        self.assertIsNone(RendererX64Controller.parse_telemetry({"fps": float("nan")}))

    def test_stop_is_idempotent_without_a_child(self):
        controller = RendererX64Controller()
        controller.stop()
        controller.stop()
        self.assertIsNone(controller.process)


try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from war3py_studio.qt_ui.asset_override_editor import AssetOverrideEditorWidget
except ImportError:  # pragma: no cover - allows the core suite on stdlib-only CI
    QApplication = None
    AssetOverrideEditorWidget = None


@unittest.skipIf(QApplication is None, "PySide6 is not installed")
class AssetOverrideEditorQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_offscreen_widget_instantiation_editing_and_save(self):
        with workspace_tempdir() as td:
            root = Path(td) / "assets"
            root.mkdir()
            model = AssetOverrideModel(root / "asset_override.json", asset_root=root)

            class FakeController:
                telemetry = {"gbuffer_4mrt_active": True}

                def build_standalone_command(self, biome, out_png, diag_dir, override_json):
                    return ["mmr_renderer_64.exe", "--standalone", "--biome", biome, "--out-png", str(out_png), "--diag-dir", str(diag_dir), "--override-json", str(override_json)]

                def start_standalone_preview(self, *args):
                    return list(self.build_standalone_command(*args))

                def stop(self):
                    return None

            widget = AssetOverrideEditorWidget(model=model, controller=FakeController())
            try:
                self.assertGreaterEqual(widget.table.rowCount(), 6)
                widget.search_edit.setText("Hpal")
                visible = [not widget.table.isRowHidden(i) for i in range(widget.table.rowCount())]
                self.assertEqual(sum(visible), 1)
                row = next(i for i, shown in enumerate(visible) if shown)
                widget.table.item(row, 3).setText("2.5")
                widget.table.item(row, 3).setData(2, "2.5")
                widget._cell_changed(row, 3)
                self.assertEqual(model.data["units"]["Hpal"]["scale"], 2.5)
                self.assertIsNotNone(widget.render_preview())
                self.assertIsNotNone(widget.save_and_hot_reload())
                self.assertTrue((root / "asset_override.json").is_file())
            finally:
                widget.deleteLater()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
