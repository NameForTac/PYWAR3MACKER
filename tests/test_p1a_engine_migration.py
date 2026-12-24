import ctypes
import importlib.util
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
    platform_mod.cj = SimpleNamespace()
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
        self.restype = None
        self.result = result

    def __call__(self, *args):
        return self.result


class FakeDll:
    def __init__(self, names):
        self._exports = {name: FakeExport() for name in names}

    def __getattr__(self, name):
        if name in self._exports:
            return self._exports[name]
        raise AttributeError(name)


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

    def test_war3_anim_hook_dll_deleted_from_template(self):
        self.assertFalse((ROOT / "tools" / "templates" / "project_base" / "native" / "war3_anim_hook.dll").exists())


if __name__ == "__main__":
    unittest.main()
