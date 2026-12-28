"""Tests for the v2.0 x64 renderer SDK packager."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


STUDIO_ROOT = Path(__file__).resolve().parents[1]
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

from war3py_studio.core.v200_renderer_packager import (  # noqa: E402
    MANIFEST_NAME,
    REQUIRED_SHADERS,
    stage_x64_renderer_sdk,
    verify_x64_renderer_sdk,
)
from war3py_studio.core import renderer_x64_bridge as bridge  # noqa: E402
from war3py_studio.core.renderer_x64_bridge import RendererX64Controller  # noqa: E402


class V200RendererPackagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = TemporaryDirectory()
        self.root = Path(self.temporary_directory.name) / "renderer_root"
        self.destination = Path(self.temporary_directory.name) / "sdk"
        (self.root / "out").mkdir(parents=True)
        (self.root / "shaders").mkdir(parents=True)
        (self.root / "assets" / "glb_pack").mkdir(parents=True)
        (self.root / "assets" / "pbr_pack").mkdir(parents=True)

        # This is a small fixture payload.  No real executable is opened or
        # inspected by the tests.
        (self.root / "out" / "mmr_renderer_64.exe").write_bytes(b"renderer fixture payload")
        for shader_name in REQUIRED_SHADERS:
            (self.root / "shaders" / shader_name).write_bytes(
                f"// fixture {shader_name}\n// SM5.0\n".encode("ascii")
            )
        override = {
            "schema_version": 2,
            "units": {},
            "doodads": {},
            "terrain_tiles": {},
            "biomes": {},
        }
        (self.root / "assets" / "glb_pack" / "asset_override.json").write_text(
            json.dumps(override), encoding="utf-8"
        )
        (self.root / "assets" / "glb_pack" / "fixture.glb").write_bytes(b"glb fixture")
        (self.root / "assets" / "glb_pack" / "second.glb").write_bytes(b"second glb")
        (self.root / "assets" / "pbr_pack" / "pbr_pack_manifest.json").write_text(
            json.dumps({"version": 1, "materials": []}), encoding="utf-8"
        )
        (self.root / "assets" / "pbr_pack" / "fixture.png").write_bytes(b"png fixture")
        (self.root / "assets" / "pbr_pack" / "second.png").write_bytes(b"second png")

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def _stage(self) -> tuple[Path, dict[str, object]]:
        result = stage_x64_renderer_sdk(self.root, self.destination)
        return self.destination / "x64_renderer", result

    def test_full_stage_writes_manifest_and_all_payloads(self) -> None:
        sdk_root, result = self._stage()
        self.assertTrue(result["ok"])
        self.assertEqual(Path(result["sdk_root"]).resolve(), sdk_root.resolve())
        self.assertEqual(Path(result["sdk_x64_dir"]).resolve(), sdk_root.resolve())
        self.assertTrue(Path(result["manifest_path"]).is_file())
        self.assertEqual(result["version"], "2.0.0")
        self.assertEqual(result["shader_count"], 11)
        self.assertEqual(result["file_count"], 18)

        manifest_path = sdk_root / MANIFEST_NAME
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(document["version"], "2.0.0")
        self.assertEqual(document["file_count"], result["file_count"])
        self.assertEqual(document["total_bytes"], result["total_bytes"])
        self.assertEqual(len(document["files"]), result["file_count"])
        for entry in document["files"]:
            self.assertEqual(len(entry["sha256"]), 64)
            self.assertGreater(entry["size_bytes"], 0)
            self.assertTrue((sdk_root / Path(entry["path"])).is_file())

    def test_verify_passes_for_a_complete_stage(self) -> None:
        sdk_root, staged = self._stage()
        report = verify_x64_renderer_sdk(sdk_root)
        self.assertTrue(report["ok"])
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["corrupted"], [])
        self.assertEqual(report["shader_count"], 11)
        self.assertEqual(report["total_bytes"], staged["total_bytes"])
        self.assertGreater(report["total_bytes"], 0)

    def test_verify_full_sdk_contract_counts_all_82_artifacts(self) -> None:
        (self.root / "out" / "mmr_engine.dll").write_bytes(b"engine fixture payload")
        for index in range(3, 59):
            (self.root / "assets" / "pbr_pack" / f"texture_{index:02d}.png").write_bytes(
                f"texture fixture {index}".encode("ascii")
            )
        for index in range(3, 12):
            (self.root / "assets" / "glb_pack" / f"asset_{index:02d}.glb").write_bytes(
                f"glb fixture {index}".encode("ascii")
            )

        sdk_root, staged = self._stage()
        self.assertEqual(staged["artifact_count"], 82)
        self.assertEqual(staged["file_count"], 84)
        manifest = json.loads((sdk_root / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(manifest["artifact_count"], 82)
        self.assertEqual(manifest["components"]["pbr_texture_count"], 58)
        self.assertEqual(manifest["components"]["glb_asset_count"], 11)

        report = verify_x64_renderer_sdk(sdk_root)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["renderer_count"], 1)
        self.assertEqual(report["engine_count"], 1)
        self.assertEqual(report["shader_count"], 11)
        self.assertEqual(report["pbr_texture_count"], 58)
        self.assertEqual(report["glb_asset_count"], 11)
        self.assertEqual(report["pbr_file_count"], 58)
        self.assertEqual(report["glb_file_count"], 11)
        self.assertEqual(report["artifact_count"], 82)
        self.assertEqual(report["warnings"], [])

    def test_verify_accepts_case_insensitive_asset_extensions(self) -> None:
        (self.root / "assets" / "glb_pack" / "fixture.glb").rename(
            self.root / "assets" / "glb_pack" / "fixture.GLB"
        )
        (self.root / "assets" / "pbr_pack" / "fixture.png").rename(
            self.root / "assets" / "pbr_pack" / "fixture.PNG"
        )

        sdk_root, _ = self._stage()

        report = verify_x64_renderer_sdk(sdk_root)
        self.assertTrue(report["ok"], report)

    def test_verify_detects_tampered_bytes(self) -> None:
        sdk_root, _ = self._stage()
        target = sdk_root / "shaders" / REQUIRED_SHADERS[0]
        target.write_bytes(b"tampered shader fixture")

        report = verify_x64_renderer_sdk(sdk_root)
        self.assertFalse(report["ok"])
        self.assertIn(f"shaders/{REQUIRED_SHADERS[0]}", report["corrupted"])
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["shader_count"], 11)

    def test_verify_detects_missing_shader(self) -> None:
        sdk_root, _ = self._stage()
        missing_name = REQUIRED_SHADERS[-1]
        (sdk_root / "shaders" / missing_name).unlink()

        report = verify_x64_renderer_sdk(sdk_root)
        self.assertFalse(report["ok"])
        self.assertIn(f"shaders/{missing_name}", report["missing"])
        self.assertNotIn(f"shaders/{missing_name}", report["corrupted"])
        self.assertEqual(report["shader_count"], 10)

    def test_stage_rejects_zero_byte_shader(self) -> None:
        (self.root / "shaders" / REQUIRED_SHADERS[0]).write_bytes(b"")
        with self.assertRaises(ValueError):
            stage_x64_renderer_sdk(self.root, self.destination)

    def test_stage_rejects_parent_path_components(self) -> None:
        traversal_root = self.root.parent / "renderer_root" / ".." / "renderer_root"
        with self.assertRaises(ValueError):
            stage_x64_renderer_sdk(traversal_root, self.destination)

    def test_verify_rejects_manifest_path_traversal(self) -> None:
        sdk_root, _ = self._stage()
        manifest_path = sdk_root / MANIFEST_NAME
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
        document["files"][0]["path"] = "../outside.bin"
        manifest_path.write_text(json.dumps(document), encoding="utf-8")

        report = verify_x64_renderer_sdk(sdk_root)
        self.assertFalse(report["ok"])
        self.assertIn(MANIFEST_NAME, report["corrupted"])

    def test_stage_counts_engine_and_ignores_transient_outputs(self) -> None:
        engine = self.root / "out" / "mmr_engine.dll"
        engine.write_bytes(b"engine fixture payload")
        transient = self.root / "out" / "_verify_tmp" / "oversized_test_artifact.bin"
        transient.parent.mkdir()
        transient.write_bytes(b"must not be staged")
        extra_shader = self.root / "shaders" / "debug_test.hlsl"
        extra_shader.write_bytes(b"must not be staged")

        sdk_root, result = self._stage()

        self.assertEqual(result["engine_count"], 1)
        self.assertIn("mmr_engine.dll", result["files"])
        self.assertFalse((sdk_root / transient.name).exists())
        self.assertNotIn("shaders/debug_test.hlsl", result["files"])
        manifest = json.loads((sdk_root / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(
            next(entry["sha256"] for entry in manifest["files"] if entry["path"] == "mmr_engine.dll"),
            __import__("hashlib").sha256(engine.read_bytes()).hexdigest(),
        )
        self.assertTrue(verify_x64_renderer_sdk(sdk_root)["ok"])

    def test_optional_pack_flags_verify_without_optional_directories(self) -> None:
        result = stage_x64_renderer_sdk(
            self.root,
            self.destination,
            include_pbr_pack=False,
            include_glb_pack=False,
        )

        report = verify_x64_renderer_sdk(self.destination / "x64_renderer")
        self.assertTrue(result["ok"])
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["pbr_file_count"], 0)
        self.assertEqual(report["glb_file_count"], 0)
        self.assertEqual(report["warnings"], [])

    def test_failed_stage_preserves_the_previous_sdk(self) -> None:
        sdk_root, _ = self._stage()
        sentinel = sdk_root / "sentinel.txt"
        sentinel.write_text("keep", encoding="utf-8")
        (self.root / "shaders" / REQUIRED_SHADERS[-1]).unlink()

        with self.assertRaises(FileNotFoundError):
            stage_x64_renderer_sdk(self.root, self.destination)

        self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
        self.assertTrue((sdk_root / MANIFEST_NAME).is_file())

    def test_timeout_removes_cpp_atomic_telemetry_temporary_files(self) -> None:
        diagnostics = self.destination / "timeout-diagnostics"
        diagnostics.mkdir(parents=True)
        temporary = diagnostics / "telemetry.json.tmp.123.456"
        temporary.write_text("partial", encoding="utf-8")
        controller = RendererX64Controller(renderer_path=self.root / "out" / "mmr_renderer_64.exe")

        with patch.object(
            bridge.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired(["mmr_renderer_64.exe"], 0.01),
        ):
            with self.assertRaises(TimeoutError):
                controller.render_standalone_preview(0, 320, 200, diagnostics, timeout_s=0.01)

        self.assertFalse(temporary.exists())

    def test_bridge_emits_all_supported_standalone_cli_options(self) -> None:
        controller = RendererX64Controller(renderer_path=self.root / "out" / "mmr_renderer_64.exe")
        command = controller.build_standalone_command(
            "0",
            self.destination / "final.png",
            self.destination / "diagnostics",
            self.root / "assets" / "glb_pack" / "asset_override.json",
            width=640,
            height=480,
            frames=3,
            telemetry_json=self.destination / "telemetry.json",
            assets_dir=self.root / "assets",
            map_dir=self.destination / "maps",
            force_tier=2,
            warp=True,
        )

        self.assertEqual(command[1:4], ["--standalone", "--biome", "0"])
        for option, value in (
            ("--width", "640"),
            ("--height", "480"),
            ("--frames", "3"),
            ("--telemetry-json", str(self.destination / "telemetry.json")),
            ("--assets-dir", str(self.root / "assets")),
            ("--map-dir", str(self.destination / "maps")),
            ("--override-json", str(self.root / "assets" / "glb_pack" / "asset_override.json")),
            ("--force-tier", "2"),
        ):
            index = command.index(option)
            self.assertEqual(command[index + 1], value)
        self.assertIn("--warp", command)
        self.assertNotIn("--map", command)

    def test_bridge_normalizes_biome_ids_at_the_v200_bounds(self) -> None:
        controller = RendererX64Controller(renderer_path=self.root / "out" / "mmr_renderer_64.exe")
        for biome in range(5):
            command = controller.build_standalone_command(
                biome,
                self.destination / "final.png",
                self.destination / "diagnostics",
            )
            self.assertEqual(command[command.index("--biome") + 1], str(biome))

        for invalid_biome in (-1, 5, True):
            with self.assertRaises(ValueError):
                controller.build_standalone_command(
                    invalid_biome,
                    self.destination / "final.png",
                    self.destination / "diagnostics",
                )

    def test_bridge_rejects_values_outside_cpp_uint32_contract(self) -> None:
        controller = RendererX64Controller(renderer_path=self.root / "out" / "mmr_renderer_64.exe")
        with self.assertRaises(ValueError):
            controller.build_attach_command(2**32)
        with self.assertRaises(ValueError):
            controller.build_standalone_command(
                0,
                self.destination / "final.png",
                self.destination / "diagnostics",
                width=2**32,
            )

    def test_bridge_does_not_reuse_stale_telemetry_after_a_new_run(self) -> None:
        diagnostics = self.destination / "telemetry-diagnostics"
        diagnostics.mkdir(parents=True)
        for name in ("final.png", "diag_albedo.png", "diag_normal.png", "diag_roughness.png", "diag_csm.png", "diag_froxel.png"):
            (diagnostics / name).write_bytes(b"png fixture")
        (diagnostics / "telemetry.json").write_text(json.dumps({"fps": 1.0}), encoding="utf-8")
        controller = RendererX64Controller(renderer_path=self.root / "out" / "mmr_renderer_64.exe")
        controller.telemetry = {"fps": 1.0}

        with patch.object(
            bridge.subprocess,
            "run",
            return_value=subprocess.CompletedProcess([], 0, stdout="", stderr=""),
        ):
            result = controller.render_standalone_preview(0, 320, 200, diagnostics)

        self.assertEqual(result["telemetry"], {})

    def test_bridge_accepts_the_cpp_telemetry_contract(self) -> None:
        payload = {
            "fps": 60.0,
            "frame_ms": 16.6,
            "gpu_pass_us": {name: index + 0.5 for index, name in enumerate(bridge.TELEMETRY_GPU_PASS_FIELDS)},
            "vram_bytes": 4096,
            "quality_tier": 3,
            "csm_casters": 2,
            "units_rendered": 10,
            "doodads_rendered": 11,
            "lights_active": 12,
            "gbuffer_4mrt_active": True,
            "bypass_mode": 3,
            "frame_index": 7,
            "map_generation": 1,
            "standalone": True,
            "attached": False,
            "map_assets_loaded": True,
            "last_error": "",
        }
        parsed = RendererX64Controller.parse_telemetry(payload)

        self.assertIsNotNone(parsed)
        self.assertEqual(set(parsed["gpu_pass_us"]), set(bridge.TELEMETRY_GPU_PASS_FIELDS))
        self.assertEqual(parsed["quality_tier"], 3)
        self.assertTrue(parsed["standalone"])

    def test_stage_deduplicates_engine_against_sibling_sdk_bin_and_verifies(self) -> None:
        engine_bytes = b"canonical 32-bit mmr_engine.dll payload"
        (self.root / "out" / "mmr_engine.dll").write_bytes(engine_bytes)
        sibling_bin = self.destination / "bin" / "mmr_engine.dll"
        sibling_bin.parent.mkdir(parents=True, exist_ok=True)
        sibling_bin.write_bytes(engine_bytes)
        for index in range(3, 58):
            (self.root / "assets" / "pbr_pack" / f"texture_{index:02d}.png").write_bytes(
                f"texture fixture {index}".encode("ascii")
            )
        for index in range(3, 11):
            (self.root / "assets" / "glb_pack" / f"asset_{index:02d}.glb").write_bytes(
                f"glb fixture {index}".encode("ascii")
            )

        sdk_root, staged = self._stage()
        self.assertTrue(staged["ok"])
        self.assertTrue(staged["shared_engine"])
        self.assertEqual(staged["engine_count"], 1)
        self.assertEqual(staged["artifact_count"], 80)
        self.assertFalse((sdk_root / "mmr_engine.dll").exists())
        self.assertNotIn("mmr_engine.dll", staged["files"])

        report = verify_x64_renderer_sdk(sdk_root, require_full_sdk=True)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["engine_count"], 1)
        self.assertEqual(report["artifact_count"], 80)

        sibling_bin.write_bytes(b"tampered engine payload")
        tampered = verify_x64_renderer_sdk(sdk_root, require_full_sdk=True)
        self.assertFalse(tampered["ok"])
        self.assertIn("mmr_engine.dll", tampered["corrupted"])
        self.assertEqual(tampered["missing"], [])

        sibling_bin.unlink()
        missing = verify_x64_renderer_sdk(sdk_root, require_full_sdk=True)
        self.assertFalse(missing["ok"])
        self.assertIn("mmr_engine.dll", missing["missing"])

    def test_stage_deduplicates_w27_pbr_terrain_and_rewrites_override_paths(self) -> None:
        albedo_bytes = b"canonical scorched earth albedo png"
        (self.root / "assets" / "pbr_pack" / "blood_abyss_scorched_earth_albedo.png").write_bytes(albedo_bytes)
        w27_dir = self.root / "assets" / "glb_pack" / "w27_pbr_terrain"
        w27_dir.mkdir(parents=True)
        (w27_dir / "ash_albedo.png").write_bytes(albedo_bytes)
        (w27_dir / "blood_abyss_scorched_earth_albedo.png").write_bytes(albedo_bytes)
        (w27_dir / "unique_custom_overlay.png").write_bytes(b"unique non-duplicate terrain overlay")
        override = {
            "version": 2,
            "units": {},
            "doodads": {},
            "terrain_tiles": {
                "Ldrt": {
                    "albedo": "w27_pbr_terrain/ash_albedo.png",
                    "normal": "w27_pbr_terrain/unique_custom_overlay.png",
                }
            },
            "biomes": {},
        }
        (self.root / "assets" / "glb_pack" / "asset_override.json").write_text(
            json.dumps(override), encoding="utf-8"
        )

        sdk_root, staged = self._stage()
        self.assertTrue(staged["ok"])
        self.assertEqual(staged["deduplicated_terrain_textures"], 2)
        self.assertFalse((sdk_root / "assets" / "glb_pack" / "w27_pbr_terrain" / "ash_albedo.png").exists())
        self.assertFalse(
            (sdk_root / "assets" / "glb_pack" / "w27_pbr_terrain" / "blood_abyss_scorched_earth_albedo.png").exists()
        )
        self.assertTrue(
            (sdk_root / "assets" / "glb_pack" / "w27_pbr_terrain" / "unique_custom_overlay.png").is_file()
        )

        staged_override_path = sdk_root / "assets" / "glb_pack" / "asset_override.json"
        staged_override = json.loads(staged_override_path.read_text(encoding="utf-8"))
        self.assertEqual(
            staged_override["terrain_tiles"]["Ldrt"]["albedo"],
            "pbr_pack/blood_abyss_scorched_earth_albedo.png",
        )
        self.assertEqual(
            staged_override["terrain_tiles"]["Ldrt"]["normal"],
            "w27_pbr_terrain/unique_custom_overlay.png",
        )

        model = bridge.AssetOverrideModel.from_file(
            staged_override_path,
            asset_root=sdk_root / "assets" / "glb_pack",
        )
        self.assertTrue(
            model.resolve_asset_path("pbr_pack/blood_abyss_scorched_earth_albedo.png").is_file()
        )
        self.assertTrue(
            model.resolve_asset_path("w27_pbr_terrain/ash_albedo.png").is_file()
        )
        self.assertTrue(verify_x64_renderer_sdk(sdk_root)["ok"])


if __name__ == "__main__":
    unittest.main()
