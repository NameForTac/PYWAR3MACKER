import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GEN = Path(__file__).parents[2] / "scripts" / "generate_sdk_stubs.py"
try:
    from war3py_studio.core.runtime_sdk_manifest import (
        ABI_V1_EXPORT_COUNT,
        V060_FX_PARAM_KEYS,
        V060_SDK_VERSION,
        V060_TELEMETRY_KEYS,
        has_capability,
        validate_runtime_sdk_manifest,
    )
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).parents[1]))
    from war3py_studio.core.runtime_sdk_manifest import (
        ABI_V1_EXPORT_COUNT,
        V060_FX_PARAM_KEYS,
        V060_SDK_VERSION,
        V060_TELEMETRY_KEYS,
        has_capability,
        validate_runtime_sdk_manifest,
    )


class RuntimeSdkManifestTests(unittest.TestCase):
    def manifest(self, root, **changes):
        data = {"schema_version": 1, "sdk_version": "0.1.0", "abi_version": 1, "min_studio_abi": 1, "generated_at_utc": "2026-01-01T00:00:00Z", "capabilities": ["process_mutex", "d3d9_hub"], "artifacts": [{"path": "bin/mmr_engine.dll", "sha256": "", "size_bytes": 0}], "exports": [{"name": "mmr_engine_init", "return_type": "int32", "parameters": [], "doc": "init"}]}
        data.update(changes)
        path = root / "abi_manifest.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_load_capability_and_required_binary(self):
        with tempfile.TemporaryDirectory() as td:
            p = self.manifest(Path(td))
            report = validate_runtime_sdk_manifest(p, require_binaries=False)
            self.assertTrue(report.ok)
            self.assertTrue(has_capability(report.manifest, "d3d9_hub"))
            self.assertFalse(validate_runtime_sdk_manifest(p, require_binaries=True).ok)

    def test_hash_match_and_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); binary = root / "bin" / "mmr_engine.dll"; binary.parent.mkdir(); binary.write_bytes(b"abc")
            digest = hashlib.sha256(b"abc").hexdigest()
            p = self.manifest(root, artifacts=[{"path": "bin/mmr_engine.dll", "sha256": digest, "size_bytes": 3}])
            self.assertTrue(validate_runtime_sdk_manifest(p).ok)
            binary.write_bytes(b"xbc")
            self.assertFalse(validate_runtime_sdk_manifest(p).ok)

    def test_abi_and_paths_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertFalse(validate_runtime_sdk_manifest(self.manifest(root, abi_version=0)).ok)
            self.assertFalse(validate_runtime_sdk_manifest(self.manifest(root, min_studio_abi=2)).ok)
            self.assertFalse(validate_runtime_sdk_manifest(self.manifest(root, artifacts=[{"path": "../evil.dll"}])).ok)
            self.assertFalse(validate_runtime_sdk_manifest(self.manifest(root, artifacts=[{"path": "bin/leak.pdb"}])).ok)
            self.assertFalse(validate_runtime_sdk_manifest(self.manifest(root, artifacts=[{"path": "bin/src.cpp"}])).ok)

    def test_v060_abi_v1_manifest_has_352_exports_and_linear_hdr_contract(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            exports = [
                {"name": f"mmr_export_{index:03d}", "return_type": "int32", "parameters": []}
                for index in range(ABI_V1_EXPORT_COUNT)
            ]
            p = self.manifest(
                root,
                sdk_version=V060_SDK_VERSION,
                abi_version=1,
                min_studio_abi=1,
                capabilities=["linear_hdr", "abi_v1"],
                exports=exports,
            )
            report = validate_runtime_sdk_manifest(p, require_binaries=False)
            self.assertTrue(report.ok, report.errors)
            self.assertEqual(report.manifest.sdk_version, "0.6.0")
            self.assertEqual(report.manifest.abi_version, 1)
            self.assertEqual(len(report.manifest.exports), 352)
            self.assertEqual(ABI_V1_EXPORT_COUNT, 352)
            self.assertIn("agx_tonemap", V060_FX_PARAM_KEYS)
            self.assertIn("aa_mode", V060_FX_PARAM_KEYS)
            self.assertEqual(len(V060_TELEMETRY_KEYS), 5)

    def test_stub_generation_and_check(self):
        if not GEN.is_file():
            self.skipTest(f"stub generator is unavailable: {GEN}")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); p = self.manifest(root, capabilities=["z", "a"], exports=[{"name": "zeta", "return_type": "void", "parameters": [{"name": "x", "type": "int32"}], "doc": "中文"}, {"name": "alpha", "return_type": "bool", "parameters": []}])
            out = root / "stubs"
            subprocess.check_call([sys.executable, str(GEN), "--manifest", str(p), "--out-dir", str(out)])
            first = {x.name: x.read_text(encoding="utf-8") for x in out.iterdir()}
            self.assertIn("zeta", first["mmr_engine.pyi"]); self.assertIn("a", first["mmr_engine.lua"]); self.assertIn("alpha", first["mmr_engine.j"])
            self.assertIn("function mmr_engine.zeta(x) end", first["mmr_engine.lua"])
            self.assertIn("native alpha takes nothing returns bool", first["mmr_engine.j"])
            subprocess.check_call([sys.executable, str(GEN), "--manifest", str(p), "--out-dir", str(out), "--check"])
            (out / "mmr_engine.lua").write_text(first["mmr_engine.lua"] + "x", encoding="utf-8")
            self.assertNotEqual(subprocess.call([sys.executable, str(GEN), "--manifest", str(p), "--out-dir", str(out), "--check"]), 0)


if __name__ == "__main__":
    unittest.main()
