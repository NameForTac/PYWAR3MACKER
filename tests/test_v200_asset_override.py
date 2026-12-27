from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import unittest
import uuid
from contextlib import contextmanager
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from war3py_studio.core import renderer_x64_bridge as bridge
from war3py_studio.core import v200_renderer_packager as packager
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

    def test_live_standalone_command_options_and_output_resolution(self):
        with workspace_tempdir() as td:
            root = Path(td)
            exe = root / "mmr_renderer_64.exe"
            exe.write_bytes(b"placeholder")
            override = root / "asset_override.json"
            override.write_text("{}", encoding="utf-8")
            diag = root / "diag"
            diag.mkdir()
            for name in (
                "frame_000001_Final.png", "diag_albedo.png", "diag_normal.png",
                "diag_roughness.png", "diag_csm.png", "diag_froxel.png",
            ):
                (diag / name).write_bytes(b"png")
            (diag / "telemetry.json").write_text(json.dumps({
                "fps": 1.0,
                "gpu_pass_us": {"post_process": 1},
                "gbuffer_4mrt_active": False,
            }), encoding="utf-8")
            controller = RendererX64Controller(renderer_path=exe, override_json=override)
            completed = subprocess.CompletedProcess(
                [],
                0,
                stdout=json.dumps({
                    "fps": 60.0,
                    "gpu_pass_us": {"csm_shadow": 12.5, "post_process": 42},
                    "gbuffer_4mrt_active": True,
                }),
                stderr="",
            )
            with patch.object(bridge.subprocess, "run", return_value=completed) as run:
                result = controller.render_standalone_preview(2, 640, 360, diag, force_tier=3, warp=True, timeout_s=1.5)
            command = run.call_args.args[0]
            self.assertIn("--width", command)
            self.assertEqual(command[command.index("--width") + 1], "640")
            self.assertEqual(command[command.index("--height") + 1], "360")
            self.assertEqual(command[command.index("--force-tier") + 1], "3")
            self.assertIn("--warp", command)
            self.assertEqual(result["telemetry"]["gpu_pass_us"]["post_process"], 42.0)
            self.assertEqual(result["paths"]["Albedo"].name, "diag_albedo.png")
            self.assertEqual(result["paths"]["Final"].name, "frame_000001_Final.png")

    def test_malformed_override_validation(self):
        with workspace_tempdir() as td:
            root = Path(td) / "assets"
            root.mkdir()
            model = AssetOverrideModel(root / "asset_override.json", asset_root=root)
            with self.assertRaises(ValueError):
                model.validate({"version": 2, "units": {"Hpal": {"path": "unit.glb", "scale": "large"}}})
            with self.assertRaises(ValueError):
                model.set_override("biomes", "bad\x00biome", {"path": "biome.glb"})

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

    def test_malformed_and_empty_telemetry_output_is_ignored(self):
        self.assertIsNone(RendererX64Controller.parse_telemetry(""))
        self.assertIsNone(RendererX64Controller.parse_telemetry(b"\x00"))
        self.assertIsNone(RendererX64Controller.parse_telemetry("{"))

    def test_timeout_and_nonzero_renderer_runs_clean_up_telemetry(self):
        with workspace_tempdir() as td:
            root = Path(td)
            exe = root / "mmr renderer 64.exe"
            exe.write_bytes(b"placeholder")
            diagnostics = root / "diagnostics with spaces"
            diagnostics.mkdir()
            controller = RendererX64Controller(renderer_path=exe)

            def timed_out(*_args, **_kwargs):
                (diagnostics / "telemetry.json.tmp.1.2").write_text("partial", encoding="utf-8")
                (diagnostics / "telemetry.json").write_text("{", encoding="utf-8")
                raise subprocess.TimeoutExpired([str(exe)], 0.01)

            with patch.object(bridge.subprocess, "run", side_effect=timed_out):
                with self.assertRaises(TimeoutError):
                    controller.render_standalone_preview(0, 320, 200, diagnostics, timeout_s=0.01)
            self.assertFalse((diagnostics / "telemetry.json.tmp.1.2").exists())
            self.assertFalse((diagnostics / "telemetry.json").exists())

            def failed(*_args, **_kwargs):
                (diagnostics / "telemetry.json").write_text('{"fps": 1}', encoding="utf-8")
                return subprocess.CompletedProcess([], 7, stdout="", stderr="renderer failed")

            with patch.object(bridge.subprocess, "run", side_effect=failed):
                with self.assertRaisesRegex(RuntimeError, "renderer failed"):
                    controller.render_standalone_preview(0, 320, 200, diagnostics)
            self.assertFalse((diagnostics / "telemetry.json").exists())

    def test_success_with_empty_or_malformed_output_returns_empty_telemetry(self):
        with workspace_tempdir() as td:
            root = Path(td)
            exe = root / "mmr_renderer_64.exe"
            exe.write_bytes(b"placeholder")
            diagnostics = root / "diagnostics"
            diagnostics.mkdir()
            controller = RendererX64Controller(renderer_path=exe)
            completed = subprocess.CompletedProcess([], 0, stdout="\nnot-json\n", stderr="")
            with patch.object(bridge.subprocess, "run", return_value=completed):
                result = controller.render_standalone_preview(0, 320, 200, diagnostics)
            self.assertEqual(result["telemetry"], {})


class V200PackagerRoundTripTests(unittest.TestCase):
    @staticmethod
    def _renderer_fixture(root: Path) -> Path:
        renderer_root = root / "renderer root with spaces"
        (renderer_root / "out").mkdir(parents=True)
        (renderer_root / "shaders").mkdir()
        glb_dir = renderer_root / "assets" / "glb_pack"
        pbr_dir = renderer_root / "assets" / "pbr_pack"
        glb_dir.mkdir(parents=True)
        pbr_dir.mkdir()
        (renderer_root / "out" / "mmr_renderer_64.exe").write_bytes(b"renderer fixture")
        (renderer_root / "out" / "mmr_engine.dll").write_bytes(b"engine fixture")
        for shader_name in packager.REQUIRED_SHADERS:
            (renderer_root / "shaders" / shader_name).write_bytes(shader_name.encode("ascii"))
        (glb_dir / "asset_override.json").write_text(
            json.dumps({"version": 2, "units": {}, "doodads": {}, "terrain_tiles": {}, "biomes": {}}),
            encoding="utf-8",
        )
        for index in range(10):
            (glb_dir / f"asset_{index:02d}.glb").write_bytes(f"glb {index}".encode("ascii"))
        (pbr_dir / "pbr_pack_manifest.json").write_text(json.dumps({"version": 1, "materials": []}), encoding="utf-8")
        for index in range(57):
            (pbr_dir / f"texture_{index:02d}.png").write_bytes(f"png {index}".encode("ascii"))
        return renderer_root

    @staticmethod
    def _run_packager(*argv: str) -> tuple[int, dict[str, object]]:
        output = io.StringIO()
        with redirect_stdout(output):
            code = packager._main(list(argv))
        return code, json.loads(output.getvalue())

    def test_stage_then_cli_verify_require_full_sdk_round_trip(self):
        with workspace_tempdir() as td:
            root = Path(td)
            renderer_root = self._renderer_fixture(root)
            destination = root / "sdk destination"

            stage_code, staged = self._run_packager("--stage", str(renderer_root), str(destination))
            self.assertEqual(stage_code, 0)
            self.assertTrue(staged["ok"])

            verify_code, report = self._run_packager(
                "--verify", str(destination / "x64_renderer"), "--require-full-sdk"
            )
            self.assertEqual(verify_code, 0, report)
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["missing"], [])
            self.assertEqual(report["corrupted"], [])
            self.assertEqual(report["glb_asset_count"], 10)
            self.assertEqual(report["pbr_texture_count"], 57)

    def test_corrupted_manifest_hash_reports_file_without_missing_pack(self):
        with workspace_tempdir() as td:
            root = Path(td)
            renderer_root = self._renderer_fixture(root)
            destination = root / "sdk"
            stage_code, _staged = self._run_packager("--stage", str(renderer_root), str(destination))
            self.assertEqual(stage_code, 0)

            sdk_root = destination / "x64_renderer"
            manifest_path = sdk_root / packager.MANIFEST_NAME
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            target_relative = "assets/pbr_pack/texture_00.png"
            target_entry = next(entry for entry in manifest["files"] if entry["path"] == target_relative)
            target_entry["sha256"] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            report = packager.verify_x64_renderer_sdk(sdk_root, require_full_sdk=True)
            self.assertFalse(report["ok"])
            self.assertIn(target_relative, report["corrupted"])
            self.assertNotIn("assets/pbr_pack", report["missing"])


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
                self.assertEqual(widget.select_gbuffer_channel("Roughness"), "Roughness")
                widget._on_telemetry({"gpu_pass_us": {"PostProcess": 321.5}})
                self.assertEqual(widget.telemetry_bars["PostProcess"].value(), 322)
                self.assertIsNotNone(widget.render_preview())
                self.assertIsNotNone(widget.save_and_hot_reload())
                self.assertTrue((root / "asset_override.json").is_file())
            finally:
                widget.deleteLater()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
