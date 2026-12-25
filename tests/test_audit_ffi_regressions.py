import ctypes
import importlib
import importlib.util
import math
import sys
import types
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "tools" / "templates" / "project_base"


def load(name, rel):
    path = BASE / rel
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class AuditRegressionTests(unittest.TestCase):
    def test_event_bus_clear_and_timer_reset(self):
        sys.path.insert(0, str(BASE))
        try:
            event = importlib.import_module("core.m02_event")
            seen = []
            event.bus.on("audit", lambda: seen.append(1))
            event.bus.clear()
            event.bus.emit("audit")
            self.assertEqual(seen, [])
            timer = importlib.import_module("core.m05_timer")
            timer.reset_for_test()
            self.assertIsNone(timer._jtimer)
        finally:
            if sys.path and sys.path[0] == str(BASE):
                sys.path.pop(0)

    def test_audio_client_passes_null_config_ptr_and_skips_init_on_partial_bind(self):
        mod = load("audit_audio_client", "utils/audio_client.py")

        class _FakeFn:
            def __init__(self, ret=0):
                self.ret = ret
                self.argtypes = None
                self.restype = None
                self.calls = []

            def __call__(self, *args):
                self.calls.append(args)
                return self.ret

        # 1. Full DLL exports -> mmr_audio_init receives (None,) with argtypes=[c_void_p]
        full_dll = types.SimpleNamespace(
            mmr_audio_set_bus_volume=_FakeFn(0),
            mmr_audio_get_bus_volume=_FakeFn(1.0),
            mmr_audio_set_bus_mute=_FakeFn(0),
            mmr_audio_set_bus_lowpass=_FakeFn(0),
            mmr_audio_bgm_play=_FakeFn(0),
            mmr_audio_bgm_stop=_FakeFn(None),
            mmr_audio_play_2d=_FakeFn(1),
            mmr_audio_set_listener=_FakeFn(0),
            mmr_audio_play_3d=_FakeFn(2),
            mmr_audio_stop_voice=_FakeFn(0),
            mmr_audio_reset_match=_FakeFn(None),
            mmr_audio_get_stats=_FakeFn(None),
            mmr_audio_init=_FakeFn(0),
        )
        c = mod.AudioClient.__new__(mod.AudioClient)
        c._mock = False
        c._dll = full_dll
        c._impl = mod.MockAudioClient()
        c._bind_exports()
        self.assertTrue(c.is_native)
        self.assertEqual(full_dll.mmr_audio_init.argtypes, [ctypes.c_void_p])
        self.assertEqual(full_dll.mmr_audio_init.calls, [(None,)])

        # 2. Partial exports -> falls back to mock WITHOUT calling mmr_audio_init
        partial_init = _FakeFn(0)
        partial_dll = types.SimpleNamespace(mmr_audio_init=partial_init)
        c2 = mod.AudioClient.__new__(mod.AudioClient)
        c2._mock = False
        c2._dll = partial_dll
        c2._impl = mod.MockAudioClient()
        c2._bind_exports()
        self.assertFalse(c2.is_native)
        self.assertEqual(partial_init.calls, [])

    def test_modern_fx_zero_param_and_native_failure_rollback(self):
        mod = load("audit_modern_fx", "utils/modern_fx_client.py")
        client = mod.ModernFxClient(offline=True)
        self.assertFalse(client.is_native)
        self.assertFalse(client.set_unit_bar(unit="bad", hp=1))
        self.assertFalse(client.set_unit_bar(unit=1, hp=math.nan))
        # Valid 0.0 value must return True, not False!
        self.assertTrue(client.set_param("bloom_intensity", 0.0))
        self.assertEqual(client.get_render_param("bloom_intensity"), 0.0)
        # Native failure must roll back self.params and return False.
        client.set_param("bloom_intensity", 0.5)
        client._mmr_fx_set_param = lambda k, v: 0
        self.assertFalse(client.set_param("bloom_intensity", 1.2))
        self.assertEqual(client.params["bloom_intensity"], 0.5)

    def test_bridge_poll_coalesces_and_dispatches_render_param_set_batch(self):
        bridge = load("audit_studio_bridge", "utils/studio_bridge.py")
        calls = []
        fake = types.ModuleType("utils.modern_fx_client")
        fake.get_client = lambda: types.SimpleNamespace(set_render_param=lambda k, v: calls.append((k, v)) or v)
        old = sys.modules.get("utils.modern_fx_client")
        sys.modules["utils.modern_fx_client"] = fake
        try:
            bridge._cmd_queue.put_nowait({"type": "render_param_set_batch", "params": {"bloom_intensity": 0.4}})
            bridge._cmd_queue.put_nowait({"type": "render_param_set_batch", "params": {"bloom_intensity": 1.5, "vignette_intensity": 0.2}})
            bridge.poll(max_per_tick=8)
            self.assertEqual(calls, [("bloom_intensity", 1.5), ("vignette_intensity", 0.2)])
        finally:
            if old is None:
                sys.modules.pop("utils.modern_fx_client", None)
            else:
                sys.modules["utils.modern_fx_client"] = old

    def test_advanced_lighting_native_bad_json_falls_back(self):
        mod = load("audit_adv", "utils/advanced_lighting_client.py")
        c = mod.AdvancedLightingClient(offline=True)
        # Exercise the REAL native JSON-parse fallback path via self._funcs.
        seen = []

        def _bad_json(buf, cap):
            seen.append("json")
            raw = b"{not-valid-json"
            ctypes.memmove(buf, raw, len(raw))
            return len(raw)

        def _fake_struct(ptr):
            seen.append("struct")
            ptr._obj.active_depth_tier = 2

        c._funcs = {
            "mmr_fx_adv_get_stats_json": _bad_json,
            "mmr_fx_adv_get_stats": _fake_struct,
        }
        stats = c.get_stats()
        self.assertEqual(seen, ["json", "struct"])
        self.assertIsInstance(stats, dict)
        self.assertEqual(stats.get("active_depth_tier"), 2)

    def test_spatial_step_projectiles_guards_bool_negative_and_closed(self):
        mod = load("audit_spatial", "utils/spatial_engine_client.py")
        sp = mod.SpatialEngineClient(offline=True)
        self.assertEqual(sp.step_projectiles(0.05, max_hits=True), [])
        self.assertEqual(sp.step_projectiles(0.05, max_hits=-5), [])
        sp.shutdown()
        self.assertEqual(sp.step_projectiles(0.05, max_hits="not-an-int"), [])

    def test_backend_exposes_anim_hook_clear_and_shutdown(self):
        sys.path.insert(0, str(BASE))
        try:
            m01 = importlib.import_module("core.m01_backend")
            self.assertTrue(hasattr(m01.War3Backend, "anim_hook_clear_all"))
            self.assertTrue(hasattr(m01.War3Backend, "anim_hook_shutdown"))
            self.assertTrue(hasattr(m01.MockBackend, "anim_hook_clear_all"))
            self.assertTrue(hasattr(m01.MockBackend, "anim_hook_shutdown"))
        finally:
            if sys.path and sys.path[0] == str(BASE):
                sys.path.pop(0)

    def test_imgui_world_bars_routes_binary(self):
        mod = load("audit_imgui", "ui/u14_imgui_bridge.py")
        bridge = mod.ImGuiOverlayBridge()
        calls = []
        bridge.submit_world_bars_bin = lambda bars: calls.append(bars) or len(bars)
        bridge.set_world_bars([{"id": 1, "x": 1, "y": 2, "z": 3, "ratio": 0.5}])
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
