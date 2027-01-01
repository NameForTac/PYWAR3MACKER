"""M3-04 回归验收：对外 SDK 文档、5 分钟起步 Demo 与中文三端存根增强器。"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parents[1]
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]+)?\)")
JASS_NATIVE_RE = re.compile(r"^native ([A-Za-z_][A-Za-z0-9_]*) takes (.+) returns ([A-Za-z_][A-Za-z0-9_]*)$")
LUA_FN_RE = re.compile(r"^function mmr_engine\.([A-Za-z_][A-Za-z0-9_]*)\(([A-Za-z0-9_, ]*)\) end$")
LUA_CALL_RE = re.compile(r"mmr_engine\.([A-Za-z_][A-Za-z0-9_]*)\(([^)]*)\)")


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestM304SdkDocsTemplates(unittest.TestCase):
    def test_docs_utf8_no_bom_no_mojibake_and_valid_links(self) -> None:
        all_files = [
            STUDIO_ROOT / "README.md",
            STUDIO_ROOT / "docs" / "ENGINE_SDK_GUIDE.md",
            STUDIO_ROOT / "docs" / "QUICKSTART_5MIN.md",
            STUDIO_ROOT / "docs" / "reference" / "C_API_REFERENCE.md",
            STUDIO_ROOT / "examples" / "modern_engine_demo" / "README.md",
            STUDIO_ROOT / "examples" / "modern_engine_demo" / "project.toml",
            STUDIO_ROOT / "examples" / "modern_engine_demo" / "src" / "war3map.py",
            STUDIO_ROOT / "examples" / "modern_engine_demo" / "src" / "lua_entry.lua",
            STUDIO_ROOT / "war3py_studio" / "core" / "sdk_stub_enhancer.py",
            STUDIO_ROOT / "war3py_studio" / "core" / "sdk_api_metadata.py",
            STUDIO_ROOT / ".gitignore",
            STUDIO_ROOT / "tools" / "runtime_sdk" / "stubs_zh" / "mmr_engine.pyi",
            STUDIO_ROOT / "tools" / "runtime_sdk" / "stubs_zh" / "mmr_engine.lua",
            STUDIO_ROOT / "tools" / "runtime_sdk" / "stubs_zh" / "mmr_engine.j",
        ]
        for p in all_files:
            self.assertTrue(p.exists(), f"missing file: {p}")
            raw = p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM detected in {p}")
            text = raw.decode("utf-8")
            self.assertNotIn("????", text, f"mojibake detected in {p}")
            self.assertNotIn("\ufffd", text, f"UTF-8 replacement char detected in {p}")

        for md in (
            STUDIO_ROOT / "README.md",
            STUDIO_ROOT / "docs" / "ENGINE_SDK_GUIDE.md",
            STUDIO_ROOT / "docs" / "QUICKSTART_5MIN.md",
            STUDIO_ROOT / "docs" / "reference" / "C_API_REFERENCE.md",
            STUDIO_ROOT / "examples" / "modern_engine_demo" / "README.md",
        ):
            text = md.read_text(encoding="utf-8")
            for raw_link in LINK_RE.findall(text):
                if raw_link.startswith(("http://", "https://", "mailto:")):
                    continue
                target = (md.parent / raw_link).resolve()
                self.assertTrue(target.exists(), f"broken markdown link {raw_link} in {md}")

        for md in (
            STUDIO_ROOT / "docs" / "ENGINE_SDK_GUIDE.md",
            STUDIO_ROOT / "docs" / "QUICKSTART_5MIN.md",
        ):
            text = md.read_text(encoding="utf-8")
            self.assertGreater(len(text), 1000)
            for kw in (
                "ModernFxClient",
                "AdvancedLightingClient",
                "AudioClient",
                "SpatialEngineClient",
                "CrowdInstancingClient",
                "SyncDiagClient",
                "w3ui",
                "Zstd",
                "15679",
                "local_readonly",
            ):
                self.assertIn(kw, text, f"{kw} missing in {md.name}")

    def test_demo_execution_subprocess_readonly_sync_and_clean_reset(self) -> None:
        demo_path = STUDIO_ROOT / "examples" / "modern_engine_demo" / "src" / "war3map.py"
        # Subprocess end-to-end execution exactly as a user runs it
        proc = subprocess.run([sys.executable, str(demo_path)], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, f"war3map.py subprocess failed: {proc.stderr}")

        demo = _load_module(demo_path, "m304_demo")
        state = demo.init_demo()
        self.assertTrue(state["fx"].decals)
        self.assertTrue(state["fx"].texts)
        self.assertTrue(state["fx"].bars)
        self.assertEqual(state["lighting"].get_stats()["heat_emitters"], 1)
        self.assertTrue(state["crowd"].crowd[1])
        self.assertGreater(state["audio"].get_stats().active_voices, 0)

        for _ in range(10):
            demo.tick_demo(state["spatial"], state["crowd"], state["fx"], state["audio"], 0.01)

        # Verify query_local_readonly never mutates sync checksum
        ck_before = state["spatial"].get_sync_checksum()
        hover_res = state["spatial"].query_local_readonly(64.0, 0.0, 64.0)
        ck_after = state["spatial"].get_sync_checksum()
        self.assertEqual(ck_before, ck_after)
        self.assertIn(1001, hover_res)

        self.assertTrue(state["hits"], "expected projectile hit within 10 ticks")
        self.assertEqual(state["sync_diag"].get_stats()["frames_recorded"], 10)
        self.assertTrue(demo.on_hot_reload())
        self.assertEqual(state["hot_reload_count"], 1)

        self.assertTrue(demo.reset_demo())
        self.assertEqual(state["hot_reload_count"], 0)
        self.assertEqual(state["spatial"].get_stats()["active_projectiles"], 0)
        self.assertEqual(state["crowd"].get_stats()["crowd_instances"], 0)
        self.assertEqual(state["fx"].get_stats()["decals"], 0)
        self.assertEqual(state["fx"].get_stats()["texts"], 0)
        self.assertEqual(state["fx"].get_stats()["bars"], 0)
        self.assertEqual(state["lighting"].get_stats()["heat_emitters"], 0)
        self.assertEqual(state["audio"].get_stats().active_voices, 0)
        self.assertEqual(state["sync_diag"].get_stats()["frames_recorded"], 0)

    def test_project_toml_lua_abi_and_chinese_stub_enhancer_security(self) -> None:
        cfg = tomllib.loads((STUDIO_ROOT / "examples" / "modern_engine_demo" / "project.toml").read_text(encoding="utf-8"))
        self.assertEqual(cfg["real_name"], "modern_engine_demo")
        self.assertEqual(cfg["script_runtime"], "python314")
        self.assertTrue(cfg["d3d9ex"])
        self.assertEqual(cfg["mpak_compression"], "zstd")
        self.assertEqual(cfg["hot_reload_port"], 15679)

        # Verify war3py_studio.project_meta.load_project_meta reads top-level fields & honors lua551 switch!
        if str(STUDIO_ROOT) not in sys.path:
            sys.path.insert(0, str(STUDIO_ROOT))
        from war3py_studio.project_meta import load_project_meta

        demo_dir = STUDIO_ROOT / "examples" / "modern_engine_demo"
        meta = load_project_meta(demo_dir)
        self.assertEqual(meta.real_name, "modern_engine_demo")
        self.assertEqual(meta.version, "1.0.0")
        self.assertEqual(meta.script_runtime, "python314")
        with tempfile.TemporaryDirectory() as tmp_proj:
            tmp_toml = Path(tmp_proj) / "project.toml"
            tmp_toml.write_text(
                (demo_dir / "project.toml").read_text(encoding="utf-8").replace(
                    'script_runtime = "python314"', 'script_runtime = "lua551"'
                ),
                encoding="utf-8",
            )
            lua_meta = load_project_meta(Path(tmp_proj))
            self.assertEqual(lua_meta.script_runtime, "lua551")
            self.assertEqual(lua_meta.real_name, "modern_engine_demo")
            self.assertEqual(lua_meta.version, "1.0.0")

        manifest_path = STUDIO_ROOT / "tools" / "runtime_sdk" / "abi_manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        exports_by_name = {e["name"]: e for e in manifest["exports"]}
        self.assertGreaterEqual(len(exports_by_name), 167, "expected >= 167 public exports (+ 2 hostless)")

        # Validate lua_entry.lua is executable (NOT ---@meta, NOT shadowing mmr_engine = {}) & every call matches ABI!
        lua_src = (STUDIO_ROOT / "examples" / "modern_engine_demo" / "src" / "lua_entry.lua").read_text(encoding="utf-8")
        self.assertNotIn("---@meta", lua_src)
        self.assertNotIn("local mmr_engine = {}", lua_src)
        self.assertIn("local_readonly", lua_src)
        calls = LUA_CALL_RE.findall(lua_src)
        self.assertGreaterEqual(len(calls), 6)
        for fn_name, raw_args in calls:
            self.assertIn(fn_name, exports_by_name, f"unknown ABI export called in lua_entry.lua: {fn_name}")
            arg_count = 0 if not raw_args.strip() else len([a for a in raw_args.split(",") if a.strip()])
            self.assertEqual(
                arg_count,
                len(exports_by_name[fn_name].get("parameters", [])),
                f"ABI arity mismatch in lua_entry.lua for {fn_name}",
            )

        # Verify the EXACT documented CLI command passes --check against checked-in tools/runtime_sdk/stubs_zh and docs/reference/C_API_REFERENCE.md!
        cli = subprocess.run(
            [
                sys.executable,
                "-m",
                "war3py_studio.core.sdk_stub_enhancer",
                "--manifest",
                "tools/runtime_sdk/abi_manifest.json",
                "--out-dir",
                "tools/runtime_sdk/stubs_zh",
                "--doc-out",
                "docs/reference/C_API_REFERENCE.md",
                "--check",
            ],
            cwd=str(STUDIO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cli.returncode, 0, f"documented CLI --check failed: {cli.stderr}")
        api_ref_text = (STUDIO_ROOT / "docs" / "reference" / "C_API_REFERENCE.md").read_text(encoding="utf-8")
        self.assertNotIn("C-ABI.", api_ref_text, "placeholder C-ABI doc leaked into C_API_REFERENCE.md")
        for fn_name in ("mmr_re_shader_create_from_mmrs", "mmr_re_feature_create", "mmr_http_submit", "mmr_japi_sync_send_bytes", "mmr_spatial_step_projectiles_ccd"):
            self.assertIn(fn_name, api_ref_text)
        eng_guide = (STUDIO_ROOT / "docs" / "ENGINE_SDK_GUIDE.md").read_text(encoding="utf-8")
        self.assertNotIn("0x1380A0", eng_guide, "internal offset leaked into public ENGINE_SDK_GUIDE.md")

        enh = _load_module(STUDIO_ROOT / "war3py_studio" / "core" / "sdk_stub_enhancer.py", "m304_enhancer")
        # Every single one of the 167 live exports MUST map to a real subsystem group (ZERO in "Other")!
        for name in exports_by_name:
            self.assertNotEqual(enh.classify_group(name), "Other", f"{name} fell into 'Other'")
        self.assertEqual(enh.classify_group("mmr_engine_d3d9_get_device"), "D3D9Hub")
        self.assertEqual(enh.classify_group("mmr_engine_jass_reset_match"), "JASS")
        self.assertEqual(enh.classify_group("mmr_engine_py_init"), "PyHost")
        self.assertEqual(enh.classify_group("mmr_engine_japi_api_count"), "MmrJapi")
        self.assertEqual(enh.classify_group("mmr_engine_init"), "Core")
        self.assertEqual(enh.classify_group("mmr_fx_adv_init"), "AdvancedLighting")
        self.assertEqual(enh.classify_group("mmr_fx_add_decal"), "ModernFX")
        self.assertEqual(enh.classify_group("mmr_sync_diag_init"), "SyncDiag")

        with tempfile.TemporaryDirectory() as td:
            out = enh.write_chinese_stubs(manifest_path, td)
            pyi_path = Path(td) / "mmr_engine.pyi"
            lua_path = Path(td) / "mmr_engine.lua"
            jass_path = Path(td) / "mmr_engine.j"
            pyi_text = pyi_path.read_text(encoding="utf-8")
            lua_text = lua_path.read_text(encoding="utf-8")
            jass_text = jass_path.read_text(encoding="utf-8")

            # Use compile() (not just ast.parse) to catch duplicate parameter SyntaxErrors!
            compile(pyi_text, "mmr_engine.pyi", "exec")
            self.assertNotIn("????", pyi_text + lua_text + jass_text)
            self.assertNotIn("(...)", lua_text)

            # Validate every single JASS native line and Lua function line syntax
            jass_natives = [ln for ln in jass_text.splitlines() if ln.startswith("native ")]
            lua_fns = [ln for ln in lua_text.splitlines() if ln.startswith("function mmr_engine.")]
            self.assertEqual(len(jass_natives), len(exports_by_name))
            self.assertEqual(len(lua_fns), len(exports_by_name))
            for ln in jass_natives:
                self.assertRegex(ln, JASS_NATIVE_RE)
            self.assertIn("integer p_loop", jass_text)
            for ln in lua_fns:
                self.assertRegex(ln, LUA_FN_RE)

            # Positive byte-level determinism check
            enh.write_chinese_stubs(manifest_path, td, check_only=True)

            # Negative --check tests: CRLF drift AND tampered content MUST fail!
            pyi_path.write_bytes(pyi_path.read_bytes().replace(b"\n", b"\r\n"))
            with self.assertRaises(ValueError):
                enh.write_chinese_stubs(manifest_path, td, check_only=True)
            pyi_path.write_bytes(out["mmr_engine.pyi"].encode("utf-8"))
            lua_path.write_bytes(lua_path.read_bytes() + b"\n-- tampered\n")
            with self.assertRaises(ValueError):
                enh.write_chinese_stubs(manifest_path, td, check_only=True)

        # Adversarial stub inputs: newline breakout injection, dup params, trailing quote, non-ASCII ident, bad export name
        adv_manifest = {
            "sdk_version": "0.2.0\nevil()",
            "abi_version": 1,
            "capabilities": ["cap_a\nbad"],
            "exports": [
                {
                    "name": "mmr_engine_adv_test",
                    "return_type": "void",
                    "jass_return": "nothing",
                    "calling_convention": "cdecl\nbreak",
                    "doc": 'Line1\nos.execute("pwn") ends with quote"',
                    "parameters": [
                        {"name": "from", "type": "int32"},
                        {"name": "p_from", "type": "int32"},
                        {"name": "a²", "type": "int32"},
                        {"name": "loop", "type": "int32"},
                        {"name": "p_loop", "type": "int32"},
                    ],
                }
            ],
        }
        adv_out = enh.generate_chinese_stubs(adv_manifest)
        compile(adv_out["mmr_engine.pyi"], "adv.pyi", "exec")
        # Ensure ZERO un-commented lines start with injected code in Lua or JASS
        for ln in adv_out["mmr_engine.lua"].splitlines():
            self.assertFalse(ln.lstrip().startswith("os.execute"), f"Lua injection breakout: {ln}")
        for ln in adv_out["mmr_engine.j"].splitlines():
            self.assertFalse(ln.lstrip().startswith("os.execute"), f"JASS injection breakout: {ln}")
        self.assertNotIn("²", adv_out["mmr_engine.pyi"] + adv_out["mmr_engine.lua"] + adv_out["mmr_engine.j"])

        with self.assertRaises(ValueError):
            enh.generate_chinese_stubs({"exports": [{"name": "bad;inject", "return_type": "void"}]})
        with self.assertRaises(ValueError):
            enh.generate_chinese_stubs({"exports": [{"name": "from", "return_type": "void"}]})


if __name__ == "__main__":
    unittest.main()
