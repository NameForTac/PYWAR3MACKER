import ctypes
import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def _make_shim_modules():
    core_pkg = ModuleType("core")
    core_pkg.__path__ = []
    platform_mod = ModuleType("core.m01_platform")
    platform_mod.cj = SimpleNamespace(EnableDragSelect=lambda *a, **k: None)
    platform_mod.japi = None
    platform_mod.jass_ai = SimpleNamespace()
    platform_mod.kk_call = lambda *a, **k: None
    platform_mod.mh_call = lambda *a, **k: None
    platform_mod.has_mh = lambda *a, **k: False
    platform_mod.in_war3 = lambda: False
    platform_mod.log_info = lambda *a, **k: None
    platform_mod.log_warn = lambda *a, **k: None
    timer_mod = ModuleType("core.m05_timer")
    timer_mod.FrameTimer = object
    timer_mod.loop = lambda *a, **k: None
    timer_mod.wait = lambda *a, **k: None
    return {
        "core": core_pkg,
        "core.m01_platform": platform_mod,
        "core.m05_timer": timer_mod,
    }


def _load_isolated(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class FakeExport:
    def __init__(self, result=1):
        self.argtypes = None
        self.restype = "UNSET"
        self.result = result
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        return self.result


class FakeDll:
    def __init__(self, names):
        self._exports = {name: FakeExport() for name in names}

    def __getattr__(self, name):
        if name in self._exports:
            return self._exports[name]
        raise AttributeError(name)


W3UI_EXPORTS = [
    "w3ui_init", "w3ui_shutdown", "w3ui_is_ready", "w3ui_get_backend", "w3ui_wants_mouse",
    "w3ui_submit_scene", "w3ui_poll_event", "w3ui_set_input_rects", "w3ui_clear_textures",
    "w3ui_get_perf_stats", "w3ui_decode_image_test", "w3ui_submit_world_bars", "w3ui_has_native_unit_reader",
    "w3ui_set_tracked_units", "w3ui_submit_minimap_dots", "w3ui_upsert_window", "w3ui_remove_window",
    "w3ui_set_cursor_json", "w3ui_set_cursor_pack_json", "w3ui_spawn_floating_text", "w3ui_trigger_shake",
    "w3ui_spawn_ui_particles", "w3ui_set_style_rounding", "w3ui_set_theme_json", "w3ui_set_font",
    "w3ui_set_world_bar_style", "w3ui_screen_flash", "w3ui_set_minimap_camera",
]


class EngineMigrationTests(unittest.TestCase):
    def setUp(self):
        self._shims = _make_shim_modules()
        self._mod_patch = patch.dict(sys.modules, self._shims)
        self._mod_patch.start()
        self.addCleanup(self._mod_patch.stop)
        self.m22 = _load_isolated("core.m22_native_dll", "tools/templates/project_base/core/m22_native_dll.py")
        self.addCleanup(lambda: sys.modules.pop("core.m22_native_dll", None))

    def test_anim_hook_prefers_engine_with_cdecl(self):
        backend = _load_isolated("test_m01_backend", "tools/templates/project_base/core/m01_backend.py")
        self.addCleanup(lambda: sys.modules.pop("test_m01_backend", None))
        names = [
            "anim_hook_init", "anim_hook_install_127a", "anim_hook_get_game_base", "anim_hook_is_active",
            "anim_hook_get_blocked_count", "anim_hook_get_passed_count", "anim_hook_install_rvas",
            "anim_hook_begin_bypass", "anim_hook_end_bypass", "anim_hook_set_managed_handle",
        ]
        dll = FakeDll(names)
        with patch.object(backend, "in_war3", return_value=True), patch.object(
            self.m22, "load_first_native_dll", return_value=(dll, Path("mmr_engine.dll"))
        ) as loader:
            obj = object.__new__(backend.War3Backend)
            self.assertIs(obj._get_anim_hook_dll(), dll)
            self.assertEqual(loader.call_args.args[0], ("mmr_engine.dll", "war3_anim_hook.dll"))
            self.assertEqual(loader.call_args.kwargs.get("calling_convention"), "cdecl")
            self.assertEqual(dll.anim_hook_get_game_base.restype, ctypes.c_uint32)
            self.assertEqual(dll.anim_hook_get_blocked_count.restype, ctypes.c_uint32)
            self.assertEqual(dll.anim_hook_get_passed_count.restype, ctypes.c_uint32)
            self.assertEqual(dll.anim_hook_set_managed_handle.argtypes, [ctypes.c_uint32, ctypes.c_int])

    def test_load_first_native_dll_fallback_on_missing_export(self):
        partial_engine = FakeDll(["mmr_engine_init"])
        legacy_ui = FakeDll(["w3ui_init"])
        with patch.object(
            self.m22, "find_native_dll", side_effect=lambda name: Path(f"C:/fake/{name}")
        ), patch.object(
            self.m22,
            "load_native_dll",
            side_effect=lambda name, **kw: partial_engine if name == "mmr_engine.dll" else legacy_ui,
        ):
            dll, path = self.m22.load_first_native_dll(
                ("mmr_engine.dll", "war3_imgui.dll"),
                calling_convention="stdcall",
                force=True,
                required_exports=("w3ui_init",),
            )
            self.assertIs(dll, legacy_ui)
            self.assertEqual(path.name, "war3_imgui.dll")

    def test_sdk_search_dir(self):
        with patch.dict(os.environ, {"WAR3PY_RUNTIME_SDK_DIR": str(ROOT / "tools" / "runtime_sdk")}, clear=False), patch.object(
            Path, "is_dir", new=lambda self: str(self).replace("\\", "/").endswith("tools/runtime_sdk/bin")
        ):
            dirs = self.m22.get_native_search_dirs()
            self.assertTrue(any(str(p).replace("\\", "/").endswith("tools/runtime_sdk/bin") for p in dirs))

    def test_legacy_blackbox_dlls_deleted_from_template(self):
        native_dir = ROOT / "tools" / "templates" / "project_base" / "native"
        self.assertFalse((native_dir / "war3_anim_hook.dll").exists())
        self.assertFalse((native_dir / "war3_imgui.dll").exists())

    def test_binary_layouts(self):
        ui = _load_isolated("test_u14_layouts", "tools/templates/project_base/ui/u14_imgui_bridge.py")
        self.addCleanup(lambda: sys.modules.pop("test_u14_layouts", None))
        self.assertEqual(ctypes.sizeof(ui.WorldBarBin), 32)
        self.assertEqual(ctypes.sizeof(ui.MinimapDotBin), 20)
        self.assertEqual(ctypes.sizeof(ui.TrackedUnitBin), 16)

    def test_imgui_prefers_engine_with_stdcall_and_binds_28_exports(self):
        ui = _load_isolated("test_u14_bridge", "tools/templates/project_base/ui/u14_imgui_bridge.py")
        self.addCleanup(lambda: sys.modules.pop("test_u14_bridge", None))
        dll = FakeDll(W3UI_EXPORTS)
        with patch.object(ui, "load_first_native_dll", return_value=(dll, Path("mmr_engine.dll"))) as loader, \
             patch.object(ui, "timer_loop", return_value=None), patch.object(ui, "in_war3", return_value=True):
            bridge = ui.ImGuiOverlayBridge()
            self.assertTrue(bridge.init(force=True))
            self.assertEqual(loader.call_args.args[0], ("mmr_engine.dll", "war3_imgui.dll"))
            self.assertEqual(loader.call_args.kwargs.get("calling_convention"), "stdcall")
            self.assertEqual(loader.call_args.kwargs.get("required_exports"), ("w3ui_init",))
            for name in W3UI_EXPORTS:
                exp = getattr(dll, name)
                self.assertIsNotNone(exp.argtypes, f"{name}.argtypes not bound")
                self.assertNotEqual(exp.restype, "UNSET", f"{name}.restype not bound")
            self.assertEqual(dll.w3ui_submit_scene.argtypes, [ctypes.c_char_p])
            self.assertEqual(dll.w3ui_submit_world_bars.argtypes, [ctypes.POINTER(ui.WorldBarBin), ctypes.c_int])
            self.assertEqual(dll.w3ui_submit_minimap_dots.argtypes, [ctypes.POINTER(ui.MinimapDotBin), ctypes.c_int])
            self.assertEqual(dll.w3ui_set_tracked_units.argtypes, [ctypes.POINTER(ui.TrackedUnitBin), ctypes.c_int])

    def test_imgui_force_retry_and_shutdown_state_reset(self):
        ui = _load_isolated("test_u14_lifecycle", "tools/templates/project_base/ui/u14_imgui_bridge.py")
        self.addCleanup(lambda: sys.modules.pop("test_u14_lifecycle", None))
        dll = FakeDll(W3UI_EXPORTS)
        drag_calls = []
        fake_cj = SimpleNamespace(EnableDragSelect=lambda a, b: drag_calls.append((a, b)))
        with patch.object(ui, "cj", fake_cj), patch.object(ui, "in_war3", return_value=True), \
             patch.object(ui, "timer_loop", return_value=None):
            bridge = ui.ImGuiOverlayBridge()
            with patch.object(ui, "load_first_native_dll", return_value=(None, None)):
                self.assertFalse(bridge.init(force=True))
            with patch.object(ui, "load_first_native_dll", return_value=(dll, Path("mmr_engine.dll"))):
                self.assertTrue(bridge.init(force=True))
            bridge.set_window("shop", {"visible": True, "modal_dim": True})
            self.assertTrue(bridge._modal_select_blocked)
            bridge.shutdown()
            self.assertFalse(bridge.is_loaded)
            self.assertFalse(bridge._modal_select_blocked)
            self.assertEqual(bridge._backend_mask, 0)
            self.assertFalse(bridge._has_native_unit_reader)
            self.assertEqual(drag_calls[-1], (True, True))
            self.assertEqual(len(dll.w3ui_shutdown.calls), 1)

    def test_bootstrap_stage1_imgui_order_idempotency_and_reset(self):
        order = []
        async_mod = ModuleType("async_engine")
        async_mod.engine = SimpleNamespace(running=False, start=lambda: order.append("async_start"),
                                           shutdown=lambda: order.append("async_shutdown"))
        event_mod = ModuleType("core.m02_event")
        event_mod.Events = SimpleNamespace(GAME_START="GAME_START")
        event_mod.bus = SimpleNamespace(emit=lambda ev: order.append(f"emit:{ev}"), clear=lambda: order.append("bus_clear"))
        game_mod = ModuleType("core.m08_game")
        game_mod.runtime = SimpleNamespace(init=lambda **kw: order.append("runtime_init"),
                                           reset=lambda: order.append("runtime_reset"))
        data_mod = ModuleType("data")
        data_mod.TABLE_NAMES = ()
        combat_mod = ModuleType("combat")
        trigger_mod = ModuleType("trigger")
        ui_pkg = ModuleType("ui")
        ui_pkg.__path__ = []
        ui_pkg.init_ui = lambda: order.append("ui_init_ui")
        overlay_mod = ModuleType("ui.u14_imgui_bridge")
        overlay_mod.imgui_overlay = SimpleNamespace(init=lambda: order.append("imgui_init"),
                                                    shutdown=lambda: order.append("imgui_shutdown"))
        extra = {
            "async_engine": async_mod,
            "core.m02_event": event_mod,
            "core.m08_game": game_mod,
            "data": data_mod,
            "combat": combat_mod,
            "trigger": trigger_mod,
            "ui": ui_pkg,
            "ui.u14_imgui_bridge": overlay_mod,
        }
        with patch.dict(sys.modules, extra):
            boot = _load_isolated("test_bootstrap_p1a", "tools/templates/project_base/bootstrap.py")
            self.addCleanup(lambda: sys.modules.pop("test_bootstrap_p1a", None))
            with patch.object(boot, "in_war3", return_value=True):
                boot.start()
                boot.start()  # idempotent
            self.assertEqual(order.count("imgui_init"), 1)
            self.assertLess(order.index("runtime_init"), order.index("imgui_init"))
            self.assertLess(order.index("imgui_init"), order.index("ui_init_ui"))
            boot.reset_runtime()
            self.assertIn("imgui_shutdown", order)
            self.assertIn("runtime_reset", order)
            # Offline path skips imgui_init
            order.clear()
            with patch.object(boot, "in_war3", return_value=False):
                boot.start()
            self.assertNotIn("imgui_init", order)
            self.assertIn("emit:GAME_START", order)

    def test_runtime_sdk_manifest_calling_conventions_and_stubs_sync(self):
        from war3py_studio.core.runtime_sdk_manifest import load_runtime_sdk_manifest, validate_runtime_sdk_manifest
        manifest_path = ROOT / "tools" / "runtime_sdk" / "abi_manifest.json"
        report = validate_runtime_sdk_manifest(manifest_path)
        self.assertTrue(report.ok, f"manifest errors: {report.errors}")
        manifest = load_runtime_sdk_manifest(manifest_path)
        self.assertGreaterEqual(len(manifest.exports), 72)
        self.assertIn("anim_hook", manifest.capabilities)
        self.assertIn("imgui_overlay", manifest.capabilities)
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        for exp in raw["exports"]:
            expected_cc = "stdcall" if exp["name"].startswith("w3ui_") else "cdecl"
            self.assertEqual(exp.get("calling_convention"), expected_cc, exp["name"])
        stubs_dir = ROOT / "tools" / "runtime_sdk" / "stubs"
        pyi = (stubs_dir / "mmr_engine.pyi").read_text(encoding="utf-8")
        lua = (stubs_dir / "mmr_engine.lua").read_text(encoding="utf-8")
        jass = (stubs_dir / "mmr_engine.j").read_text(encoding="utf-8")
        for exp in raw["exports"]:
            self.assertIn(exp["name"], pyi)
            self.assertIn(exp["name"], lua)
            self.assertIn(exp["name"], jass)


if __name__ == "__main__":
    unittest.main()
