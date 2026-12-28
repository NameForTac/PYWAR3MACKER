"""Studio v2.0 end-to-end integration and regression fortress.

The tests exercise the Python-facing v2.0 contracts and real JSON/asset packs.
They intentionally never start War3 or the renderer executable.  Renderer
subprocess calls are mocked where the controller's complete result path is
covered.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest.mock import patch


STUDIO_ROOT = Path(__file__).resolve().parents[1]
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))


@contextmanager
def workspace_tempdir():
    """Create a removable fixture directory under the writable workspace."""

    parent = Path(__file__).resolve().parent / "_v200_runtime_tmp"
    parent.mkdir(exist_ok=True)
    directory = parent / uuid.uuid4().hex
    directory.mkdir()
    try:
        yield directory
    finally:
        shutil.rmtree(directory, ignore_errors=True)
        try:
            parent.rmdir()
        except OSError:
            pass


def _reject_json_constant(token: str) -> object:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def _load_json(path: Path) -> object:
    return json.loads(
        path.read_text(encoding="utf-8"),
        parse_constant=_reject_json_constant,
    )


def _renderer_root() -> Path:
    candidates = (
        STUDIO_ROOT / "renderer_x64",
        STUDIO_ROOT / "tools" / "runtime_sdk" / "x64_renderer",
        STUDIO_ROOT.parent / "wenhao-reconstruction" / "DLL制作打包区" / "renderer_x64",
    )
    for candidate in candidates:
        if (candidate / "assets" / "glb_pack" / "asset_override.json").is_file():
            return candidate
    raise FileNotFoundError("the real renderer_x64 asset pack was not found")


def _py0001_override_path() -> Path:
    candidates = (
        STUDIO_ROOT.parents[1] / "PY\u9879\u76ee0001" / "assets" / "py0001_x64_asset_override.json",
        STUDIO_ROOT.parent / "PY项目0001" / "assets" / "py0001_x64_asset_override.json",
        STUDIO_ROOT / "assets" / "py0001_x64_asset_override.json",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("the real PY0001 x64 asset override was not found")


def _assert_finite_json(testcase: unittest.TestCase, value: object) -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        testcase.assertTrue(math.isfinite(float(value)))
        return
    if isinstance(value, list):
        for item in value:
            _assert_finite_json(testcase, item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            testcase.assertIsInstance(key, str)
            _assert_finite_json(testcase, item)
        return
    testcase.fail(f"unsupported JSON value type: {type(value).__name__}")


def _named_paths(value: object, names: set[str]):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in names and isinstance(child, str):
                yield child
            yield from _named_paths(child, names)
    elif isinstance(value, list):
        for child in value:
            yield from _named_paths(child, names)


def _assert_confined_asset_path(
    testcase: unittest.TestCase,
    raw: object,
    root: Path,
    *,
    assets_root: Path | None = None,
) -> Path:
    from war3py_studio.core.renderer_x64_bridge import resolve_override_asset_path

    testcase.assertIsInstance(raw, str)
    value = str(raw)
    testcase.assertTrue(value)
    testcase.assertNotIn("\x00", value)
    testcase.assertFalse(PurePosixPath(value.replace("\\", "/")).is_absolute())
    testcase.assertFalse(PureWindowsPath(value).is_absolute())
    testcase.assertFalse(PureWindowsPath(value).drive)
    parts = tuple(part for part in re.split(r"[\\/]", value) if part)
    testcase.assertNotIn("..", parts)
    if assets_root is not None:
        try:
            target = resolve_override_asset_path(value, root, assets_dir=assets_root)
        except ValueError as exc:
            testcase.fail(f"asset path escapes its root: {value} ({exc})")
    else:
        target = (root / Path(*parts)).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            testcase.fail(f"asset path escapes its root: {value}")
    testcase.assertTrue(target.is_file(), f"missing referenced asset: {value}")
    testcase.assertGreater(target.stat().st_size, 0, f"empty referenced asset: {value}")
    return target


class V200E2EAssetFortressTests(unittest.TestCase):
    def test_all_five_biome_presets_are_exportable_and_finite(self):
        from war3py_studio.core import render_preset_library as presets

        self.assertEqual(set(presets.X64_BIOME_PRESETS), set(range(5)))
        expected_fields = set(presets.X64_BIOME_CONFIG_FIELDS)
        self.assertGreaterEqual(len(expected_fields), 7)
        for biome_id in range(5):
            exported = presets.export_x64_biome_config(biome_id)
            self.assertEqual(set(exported), expected_fields)
            self.assertEqual(len(exported["ambient_rgb"]), 3)
            for value in exported["ambient_rgb"]:
                self.assertTrue(math.isfinite(float(value)))
                self.assertGreaterEqual(float(value), 0.0)
                self.assertLessEqual(float(value), 1.0)
            for name, value in exported.items():
                if name != "ambient_rgb":
                    self.assertTrue(math.isfinite(float(value)), name)
            self.assertEqual(exported, json.loads(json.dumps(exported, allow_nan=False)))
            exported["ambient_rgb"][0] = 0.0
            self.assertNotEqual(exported["ambient_rgb"], presets.X64_BIOME_PRESETS[biome_id]["ambient_rgb"])

        with self.assertRaises((TypeError, ValueError)):
            presets.export_x64_biome_config(True)
        with self.assertRaises((TypeError, ValueError, KeyError)):
            presets.export_x64_biome_config(5)

    def test_real_gothic_override_has_schema_and_exactly_ten_glbs(self):
        renderer_root = _renderer_root()
        glb_root = renderer_root / "assets" / "glb_pack"
        override_path = glb_root / "asset_override.json"
        document = _load_json(override_path)

        self.assertIsInstance(document, dict)
        assert isinstance(document, dict)
        self.assertEqual(document.get("version"), 2)
        self.assertEqual(document.get("schema_version"), 2)
        for category in ("units", "doodads", "terrain_tiles", "biomes"):
            self.assertIsInstance(document.get(category), dict)
        self.assertEqual(len(document.get("terrain_slots", [])), 16)
        self.assertEqual(len(document["biomes"]), 5)
        self.assertIsInstance(document.get("legacy_rawcodes"), dict)
        _assert_finite_json(self, document)

        glb_files = {path.name for path in glb_root.glob("*.glb")}
        self.assertEqual(len(glb_files), 10)
        self.assertTrue(all(path.stat().st_size > 0 for path in glb_root.glob("*.glb")))
        referenced_glbs = set()
        for raw_path in _named_paths(document, {"glb_path", "hero_glb", "boss_glb"}):
            target = _assert_confined_asset_path(self, raw_path, glb_root)
            self.assertEqual(target.suffix.lower(), ".glb")
            referenced_glbs.add(target.name)
        self.assertEqual(referenced_glbs, glb_files)

        units = document["units"]
        doodads = document["doodads"]
        self.assertGreaterEqual(len(units), 1)
        self.assertGreaterEqual(len(doodads), 1)
        for category in (units, doodads):
            for rawcode, entry in category.items():
                self.assertRegex(rawcode, r"^[A-Za-z0-9_]{4}$")
                self.assertIsInstance(entry, dict)
                self.assertIn("glb_path", entry)
                self.assertIsInstance(entry.get("cast_shadow", entry.get("static_shadow_caster", True)), bool)

        assets_root = renderer_root / "assets"
        terrain_tiles = document["terrain_tiles"]
        self.assertGreaterEqual(len(terrain_tiles), 4)
        for entry in terrain_tiles.values():
            self.assertIsInstance(entry, dict)
            for field in ("albedo", "normal", "orm", "height_wetness"):
                self.assertIn(field, entry)
                target = _assert_confined_asset_path(
                    self, entry[field], glb_root, assets_root=assets_root
                )
                self.assertEqual(target.suffix.lower(), ".png")
        for raw_path in _named_paths(document, {"albedo", "normal", "orm", "height_wetness"}):
            _assert_confined_asset_path(self, raw_path, glb_root, assets_root=assets_root)

    def test_real_pbr_manifest_has_twelve_materials_and_forty_eight_hashed_textures(self):
        renderer_root = _renderer_root()
        pbr_root = renderer_root / "assets" / "pbr_pack"
        manifest_path = pbr_root / "pbr_pack_manifest.json"
        document = _load_json(manifest_path)

        self.assertIsInstance(document, dict)
        assert isinstance(document, dict)
        self.assertEqual(document.get("version"), 2)
        self.assertEqual(document.get("size"), 1024)
        self.assertEqual(document.get("normal_convention"), "tangent_space_directx_plus_z")
        materials = document.get("materials")
        self.assertIsInstance(materials, list)
        assert isinstance(materials, list)
        self.assertEqual(len(materials), 12)
        self.assertEqual(len({material.get("name") for material in materials}), 12)

        texture_count = 0
        seen_files: set[str] = set()
        expected_maps = {"albedo", "normal", "orm", "height_wetness"}
        for material in materials:
            self.assertIsInstance(material, dict)
            assert isinstance(material, dict)
            self.assertIsInstance(material.get("pbr_profile"), dict)
            textures = material.get("textures")
            self.assertIsInstance(textures, list)
            assert isinstance(textures, list)
            self.assertEqual(len(textures), 4, material.get("name"))
            self.assertEqual({texture.get("map") for texture in textures}, expected_maps)
            for texture in textures:
                self.assertIsInstance(texture, dict)
                assert isinstance(texture, dict)
                filename = texture.get("file")
                target = _assert_confined_asset_path(self, filename, pbr_root)
                self.assertEqual(target.suffix.lower(), ".png")
                self.assertNotIn(filename, seen_files)
                seen_files.add(filename)
                self.assertEqual(texture.get("dimensions"), [1024, 1024])
                self.assertIn(texture.get("channels"), ("RGB", "RGBA"))
                digest = texture.get("sha256")
                self.assertIsInstance(digest, str)
                self.assertRegex(digest, r"^[0-9a-fA-F]{64}$")
                self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), digest.lower())
                texture_count += 1
        self.assertEqual(texture_count, 48)
        self.assertEqual(len(seen_files), 48)
        _assert_finite_json(self, document)

    def test_real_py0001_override_has_fifteen_heroes_and_five_calamity_bosses(self):
        renderer_root = _renderer_root()
        glb_root = renderer_root / "assets" / "glb_pack"
        document = _load_json(_py0001_override_path())

        self.assertIsInstance(document, dict)
        assert isinstance(document, dict)
        self.assertEqual(document.get("schema_version"), 2)
        self.assertIsInstance(document.get("units"), dict)
        units = document["units"]
        hero_keys = {f"H{index:03d}" for index in range(1, 16)}
        self.assertEqual({key for key in units if key in hero_keys}, hero_keys)
        boss_keys = set(units) - hero_keys
        self.assertEqual(len(units), 20)
        self.assertEqual(len(boss_keys), 5)
        self.assertTrue(all(re.fullmatch(r"[BbCc]\d{3}", key) for key in boss_keys))
        self.assertEqual(len(document.get("terrain_slots", [])), 16)
        self.assertEqual(len(document.get("biomes", {})), 20)
        _assert_finite_json(self, document)

        for key, entry in units.items():
            self.assertRegex(key, r"^[A-Za-z0-9_]{4}$")
            self.assertIsInstance(entry, dict)
            self.assertIn("glb_path", entry)
            target = _assert_confined_asset_path(self, entry["glb_path"], glb_root)
            self.assertEqual(target.suffix.lower(), ".glb")
            self.assertIsInstance(entry.get("cast_shadow"), bool)

        assets_root = renderer_root / "assets"
        for raw_path in _named_paths(document, {"glb_path", "albedo", "normal", "orm", "height_wetness", "hero_glb", "boss_glb"}):
            _assert_confined_asset_path(self, raw_path, glb_root, assets_root=assets_root)


class V200E2EPackagerFortressTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = workspace_tempdir()
        self.temporary_root = self.temporary_directory.__enter__()
        self.addCleanup(self.temporary_directory.__exit__, None, None, None)
        self.root = self.temporary_root / "renderer_root"
        self.destination = self.temporary_root / "sdk"
        (self.root / "out").mkdir(parents=True)
        (self.root / "shaders").mkdir(parents=True)
        (self.root / "assets" / "glb_pack").mkdir(parents=True)
        (self.root / "assets" / "pbr_pack").mkdir(parents=True)
        (self.root / "out" / "mmr_renderer_64.exe").write_bytes(b"renderer fixture payload")

        from war3py_studio.core.v200_renderer_packager import REQUIRED_SHADERS

        self.required_shaders = REQUIRED_SHADERS
        for shader_name in REQUIRED_SHADERS:
            (self.root / "shaders" / shader_name).write_text(
                f"// fortress fixture {shader_name}\n// SM5.0\n", encoding="ascii"
            )
        (self.root / "assets" / "glb_pack" / "asset_override.json").write_text(
            json.dumps({"version": 2, "units": {}, "doodads": {}, "terrain_tiles": {}, "biomes": {}}),
            encoding="utf-8",
        )
        (self.root / "assets" / "glb_pack" / "fixture.glb").write_bytes(b"glb fixture")
        (self.root / "assets" / "pbr_pack" / "pbr_pack_manifest.json").write_text(
            json.dumps({"version": 2, "materials": []}), encoding="utf-8"
        )
        (self.root / "assets" / "pbr_pack" / "fixture.png").write_bytes(b"png fixture")

    def _stage(self) -> tuple[Path, dict[str, object]]:
        from war3py_studio.core.v200_renderer_packager import stage_x64_renderer_sdk

        result = stage_x64_renderer_sdk(self.root, self.destination)
        return self.destination / "x64_renderer", result

    def test_stage_manifest_hashes_verify_and_tamper_is_detected(self):
        from war3py_studio.core.v200_renderer_packager import MANIFEST_NAME, verify_x64_renderer_sdk

        sdk_root, staged = self._stage()
        self.assertTrue(staged["ok"])
        manifest_path = sdk_root / MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "2.0.0")
        self.assertEqual(manifest["file_count"], len(manifest["files"]))
        self.assertGreater(manifest["file_count"], 0)
        for entry in manifest["files"]:
            target = sdk_root / Path(entry["path"])
            self.assertTrue(target.is_file())
            self.assertEqual(entry["size_bytes"], target.stat().st_size)
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), entry["sha256"])

        clean_report = verify_x64_renderer_sdk(sdk_root)
        self.assertTrue(clean_report["ok"], clean_report)
        self.assertEqual(clean_report["corrupted"], [])
        self.assertEqual(clean_report["missing"], [])

        tampered = sdk_root / "shaders" / self.required_shaders[0]
        tampered.write_text("// tampered\n", encoding="ascii")
        tampered_report = verify_x64_renderer_sdk(sdk_root)
        self.assertFalse(tampered_report["ok"])
        self.assertIn(f"shaders/{self.required_shaders[0]}", tampered_report["corrupted"])

    def test_packager_rejects_source_asset_and_manifest_path_traversal(self):
        from war3py_studio.core.v200_renderer_packager import MANIFEST_NAME, stage_x64_renderer_sdk, verify_x64_renderer_sdk

        override_path = self.root / "assets" / "glb_pack" / "asset_override.json"
        override_path.write_text(
            json.dumps({
                "version": 2,
                "units": {"Hpal": {"glb_path": "../outside.glb"}},
                "doodads": {},
                "terrain_tiles": {},
                "biomes": {},
            }),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            stage_x64_renderer_sdk(self.root, self.destination)

        override_path.write_text(
            json.dumps({"version": 2, "units": {}, "doodads": {}, "terrain_tiles": {}, "biomes": {}}),
            encoding="utf-8",
        )
        sdk_root, _ = self._stage()
        manifest_path = sdk_root / MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"][0]["path"] = "../outside.bin"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        report = verify_x64_renderer_sdk(sdk_root)
        self.assertFalse(report["ok"])
        self.assertIn(MANIFEST_NAME, report["corrupted"])

        traversal_root = self.root.parent / "renderer_root" / ".." / "renderer_root"
        with self.assertRaises(ValueError):
            stage_x64_renderer_sdk(traversal_root, self.destination.parent / "other_sdk")


class V200E2EBridgeFortressTests(unittest.TestCase):
    def test_cli_construction_covers_all_biomes_and_rejects_bad_bounds(self):
        from war3py_studio.core.renderer_x64_bridge import RendererX64Controller

        with workspace_tempdir() as root:
            executable = root / "mmr_renderer_64.exe"
            executable.write_bytes(b"placeholder executable fixture")
            controller = RendererX64Controller(renderer_path=executable)
            for biome in range(5):
                command = controller.build_standalone_command(
                    biome,
                    root / "out image.png",
                    root / "diag dir",
                    root / "asset_override.json",
                    width=1920,
                    height=1080,
                    telemetry_json=root / "telemetry.json",
                    assets_dir=root / "assets",
                    force_tier=4,
                    warp=True,
                )
                self.assertEqual(command[0], str(executable.resolve()))
                self.assertEqual(command[1:4], ["--standalone", "--biome", str(biome)])
                for flag, expected in (
                    ("--width", "1920"),
                    ("--height", "1080"),
                    ("--force-tier", "4"),
                ):
                    self.assertEqual(command[command.index(flag) + 1], expected)
                for flag in ("--out-png", "--diag-dir", "--telemetry-json", "--assets-dir", "--override-json", "--warp"):
                    self.assertIn(flag, command)
            self.assertEqual(controller.build_attach_command(4242)[-2:], ["--attach-pid", "4242"])

            for bad_biome in (-1, 5, True, None, ""):
                with self.assertRaises((TypeError, ValueError)):
                    controller.build_standalone_command(bad_biome, root / "out.png", root / "diag")
            for bad_value in (0, -1, True, "bad"):
                with self.assertRaises((TypeError, ValueError)):
                    controller.build_attach_command(bad_value)

    def test_telemetry_json_and_twelve_pass_gpu_profile_are_normalized(self):
        from war3py_studio.core.renderer_x64_bridge import RendererX64Controller
        from war3py_studio.qt_ui.render_telemetry_charts import QtRenderTelemetryCharts

        pass_keys = tuple(QtRenderTelemetryCharts.V2_PASS_TIMING_KEYS)
        self.assertEqual(len(pass_keys), 12)
        pass_timings = {key: float(index + 1) for index, key in enumerate(pass_keys)}
        payload = {
            "telemetry": {
                "fps": 59.5,
                "gpu_pass_us": pass_timings,
                "vram_bytes": 987654,
                "gbuffer_4mrt_active": "on",
                "bypass_mode": 3,
                "frame_index": 17,
            }
        }
        parsed = RendererX64Controller.parse_telemetry(json.dumps(payload))
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(set(parsed["gpu_pass_us"]), set(pass_keys))
        self.assertEqual(parsed["gpu_pass_us"]["imgui_hud"], 12.0)
        self.assertEqual(parsed["bypass_mode"], 3)
        self.assertTrue(parsed["gbuffer_4mrt_active"])

        profile = {"pipeline_version": "x64_v2", "pass_timings_us": pass_timings}
        normalized = QtRenderTelemetryCharts.normalize_pass_timings(profile)
        self.assertEqual(tuple(normalized), pass_keys)
        self.assertTrue(all(math.isfinite(value) and value >= 0.0 for value in normalized.values()))
        percentages = QtRenderTelemetryCharts.pass_timing_percentages(json.dumps(profile))
        self.assertEqual(tuple(percentages), pass_keys)
        self.assertAlmostEqual(sum(percentages.values()), 100.0, places=6)

        self.assertIsNone(RendererX64Controller.parse_telemetry({"fps": float("nan")}))
        self.assertEqual(
            RendererX64Controller.parse_telemetry({"telemetry": {"fps": 60, "gbuffer_4mrt_active": "inactive"}}),
            {"fps": 60.0, "gbuffer_4mrt_active": False},
        )

    def test_mocked_controller_result_parses_telemetry_without_launching_renderer(self):
        from war3py_studio.core import renderer_x64_bridge as bridge
        from war3py_studio.core.renderer_x64_bridge import RendererX64Controller
        from war3py_studio.qt_ui.render_telemetry_charts import QtRenderTelemetryCharts

        with workspace_tempdir() as root:
            executable = root / "mmr_renderer_64.exe"
            executable.write_bytes(b"placeholder executable fixture")
            override = root / "asset_override.json"
            override.write_text("{}", encoding="utf-8")
            diagnostics = root / "diagnostics"
            diagnostics.mkdir()
            (diagnostics / "final.png").write_bytes(b"png fixture")
            for name in ("diag_albedo.png", "diag_normal.png", "diag_roughness.png", "diag_csm.png", "diag_froxel.png"):
                (diagnostics / name).write_bytes(b"png fixture")
            pass_timings = {key: index + 1 for index, key in enumerate(QtRenderTelemetryCharts.V2_PASS_TIMING_KEYS)}
            (diagnostics / "telemetry.json").write_text(
                json.dumps({"fps": 1, "gpu_pass_us": {"post_process": 1}, "gbuffer_4mrt_active": False}),
                encoding="utf-8",
            )
            controller = RendererX64Controller(renderer_path=executable, override_json=override)
            completed = subprocess.CompletedProcess(
                [],
                0,
                stdout=json.dumps({"fps": 60, "gpu_pass_us": pass_timings, "gbuffer_4mrt_active": True}),
                stderr="",
            )
            with patch.object(bridge.subprocess, "run", return_value=completed) as mocked_run:
                result = controller.render_standalone_preview(2, 1280, 720, diagnostics, force_tier=3, warp=True, timeout_s=1.0)
            mocked_run.assert_called_once()
            command = mocked_run.call_args.args[0]
            self.assertIn("--standalone", command)
            self.assertIn("--warp", command)
            self.assertEqual(result["telemetry"]["fps"], 60.0)
            self.assertEqual(set(result["telemetry"]["gpu_pass_us"]), set(QtRenderTelemetryCharts.V2_PASS_TIMING_KEYS))
            self.assertTrue(result["paths"]["Final"].is_file())

    def test_real_glb_override_is_accepted_by_bridge_and_discovered_from_renderer_root(self):
        from war3py_studio.core.renderer_x64_bridge import AssetOverrideModel, RendererX64Controller

        renderer_root = _renderer_root()
        glb_root = renderer_root / "assets" / "glb_pack"
        override_path = glb_root / "asset_override.json"

        model = AssetOverrideModel.from_file(override_path, asset_root=glb_root)
        self.assertEqual(model.path.resolve(), override_path.resolve())
        self.assertEqual(model.asset_root.resolve(), glb_root.resolve())
        self.assertEqual(model.data["version"], 2)
        self.assertEqual(len(model.data["units"]), 6)
        self.assertEqual(len(model.data["doodads"]), 7)
        self.assertEqual(len(model.data["terrain_tiles"]), 20)
        self.assertEqual(len(model.data["biomes"]), 5)
        self.assertEqual(
            len(tuple(model.iter_overrides(("units", "doodads", "terrain_tiles", "biomes")))),
            38,
        )
        for category in ("units", "doodads"):
            for entry in model.data[category].values():
                self.assertTrue((glb_root / entry["glb_path"]).is_file())
        for entry in model.data["terrain_tiles"].values():
            for field in ("albedo", "normal", "orm", "height_wetness"):
                self.assertTrue(model.resolve_asset_path(entry[field]).is_file())

        controller = RendererX64Controller(
            renderer_path=renderer_root / "out" / "mmr_renderer_64.exe",
            override_json=override_path,
        )
        self.assertEqual(controller.locate_override_json(), override_path.resolve())
        self.assertEqual(controller.locate_assets_dir(), (renderer_root / "assets").resolve())


class V200E2EDesyncFortressTests(unittest.TestCase):
    @staticmethod
    def _mode3_payload(logic_state_writes: int = 0) -> dict[str, object]:
        return {
            "mode3": {
                "bypass_mode": 3,
                "logic_state_writes": logic_state_writes,
                "shm_frames_published": 8,
                "simulation_mutation": 0,
                "simulation_state_hash_before": "abc123",
                "simulation_state_hash_after": "abc123",
            }
        }

    def test_mode3_render_only_passes_with_zero_logic_writes_and_shared_frames(self):
        from war3py_studio.core.desync_diagnoser import audit_v200_mode3_render_only

        report = audit_v200_mode3_render_only(self._mode3_payload())
        self.assertTrue(report["observed"])
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["mode"], 3)
        self.assertEqual(report["logic_state_writes"], 0)
        self.assertGreater(report["shm_frames_published"], 0)
        self.assertEqual(report["badge"], "MODE3_RENDER_ONLY_OK")
        self.assertTrue(all(component["ok"] for component in report["components"].values()))

        peer_report = audit_v200_mode3_render_only(self._mode3_payload(), self._mode3_payload())
        self.assertTrue(peer_report["ok"], peer_report)
        self.assertEqual(peer_report["logic_state_writes"], {"peer_a": 0, "peer_b": 0})

    def test_mode3_render_only_rejects_any_logic_state_write(self):
        from war3py_studio.core.desync_diagnoser import audit_v200_mode3_render_only

        report = audit_v200_mode3_render_only(json.dumps(self._mode3_payload(logic_state_writes=1)))
        self.assertFalse(report["ok"])
        self.assertEqual(report["logic_state_writes"], 1)
        self.assertTrue(any("logic_state_writes=1" in violation for violation in report["violations"]))


if __name__ == "__main__":
    unittest.main()
