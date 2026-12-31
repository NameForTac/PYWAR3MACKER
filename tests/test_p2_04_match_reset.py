from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parents[1]
PROJECT_BASE = STUDIO_ROOT / "tools" / "templates" / "project_base"


class P204MatchResetTests(unittest.TestCase):
    def test_bootstrap_5_consecutive_match_resets_exception_and_ui_cleanup(self) -> None:
        pb_str = str(PROJECT_BASE)
        inserted = pb_str not in sys.path
        if inserted:
            sys.path.insert(0, pb_str)
        try:
            import bootstrap
            from async_engine import engine as async_engine
            from core.m08_game import runtime

            for _ in range(5):
                bootstrap.reset_runtime()
                bootstrap.start(drive_async_engine=True)
                self.assertTrue(bootstrap._BOOTSTRAPPED)
                runtime.on_tick()
                self.assertAlmostEqual(async_engine.game_time, 0.01, places=6)
                bootstrap.reset_runtime()
                self.assertFalse(bootstrap._BOOTSTRAPPED)
                self.assertFalse(bootstrap._RESETTING)
                self.assertAlmostEqual(async_engine.game_time, 0.0, places=6)
                self.assertEqual(async_engine.stats["tick_count"], 0)

            # Verify u03_backend instance cleanup, u16 _LIVE_ECHO_HOOKED reset, and UILayer.reset()
            fake_u3 = types.ModuleType("ui.u03_backend")
            fake_inst = types.SimpleNamespace(
                _kept_handlers=[1],
                _callbacks={1: "cb"},
                _event_triggers=[2],
                _registered_pairs={(1, 2)},
            )
            fake_u3._ui_backend = fake_inst
            fake_ll = types.ModuleType("ui.u16_layout_loader")
            fake_ll._ACTIVE_VIEWS = {"hud": object()}
            fake_ll._LIVE_ECHO_HOOKED = True
            layer_resets: list[int] = []
            fake_u4 = types.ModuleType("ui.u04_widget")
            fake_u4.UILayer = types.SimpleNamespace(reset=lambda: layer_resets.append(1))

            saved_mods = {
                k: sys.modules.get(k)
                for k in ("ui.u03_backend", "ui.u16_layout_loader", "ui.u04_widget")
            }
            sys.modules["ui.u03_backend"] = fake_u3
            sys.modules["ui.u16_layout_loader"] = fake_ll
            sys.modules["ui.u04_widget"] = fake_u4
            try:
                bootstrap._BOOTSTRAPPED = True
                # Also simulate runtime.reset() raising an error to prove exception isolation
                orig_reset = runtime.reset
                orig_rft = runtime.reset_for_test
                reentered: list[int] = []

                def _bad_reset() -> None:
                    reentered.append(1)
                    bootstrap.reset_runtime()  # reentrant call must be ignored
                    raise RuntimeError("simulated reset failure")

                def _bad_rft() -> None:
                    raise RuntimeError("simulated fallback failure")

                runtime.reset = _bad_reset
                runtime.reset_for_test = _bad_rft
                try:
                    bootstrap.reset_runtime()
                finally:
                    runtime.reset = orig_reset
                    runtime.reset_for_test = orig_rft

                self.assertEqual(len(reentered), 1)
                self.assertFalse(bootstrap._BOOTSTRAPPED)
                self.assertFalse(bootstrap._RESETTING)
                self.assertEqual(fake_inst._kept_handlers, [])
                self.assertEqual(fake_inst._callbacks, {})
                self.assertEqual(fake_inst._event_triggers, [])
                self.assertEqual(fake_inst._registered_pairs, set())
                self.assertEqual(fake_ll._ACTIVE_VIEWS, {})
                self.assertFalse(fake_ll._LIVE_ECHO_HOOKED)
                self.assertEqual(len(layer_resets), 1)
            finally:
                for k, v in saved_mods.items():
                    if v is None:
                        sys.modules.pop(k, None)
                    else:
                        sys.modules[k] = v
                bootstrap.reset_runtime()
        finally:
            if inserted and pb_str in sys.path:
                sys.path.remove(pb_str)

    def test_sync_debug_py_has_process_reentry_sentinel(self) -> None:
        from war3py_studio.path_sync import sync_debug_py

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "src").mkdir()
            msg = sync_debug_py(proj, create_if_missing=True)
            self.assertIn("已更新", msg)
            debug_py = proj / "src" / "debug.py"
            text = debug_py.read_text(encoding="utf-8")
            self.assertIn("_mmr_debugpy_initialized", text)
            self.assertIn("is_client_connected", text)

            listen_calls: list[tuple] = []
            wait_calls: list[int] = []
            fake_debugpy = types.ModuleType("debugpy")
            fake_debugpy.listen = lambda *a, **kw: listen_calls.append(a)
            fake_debugpy.wait_for_client = lambda: wait_calls.append(1)
            fake_debugpy.is_client_connected = lambda: False

            old_debugpy = sys.modules.get("debugpy")
            old_flag = getattr(sys, "_mmr_debugpy_initialized", None)
            old_wait_env = os.environ.get("MMR_DEBUGPY_WAIT")
            old_sys_path = list(sys.path)
            sys.modules["debugpy"] = fake_debugpy
            os.environ.pop("MMR_DEBUGPY_WAIT", None)
            if hasattr(sys, "_mmr_debugpy_initialized"):
                delattr(sys, "_mmr_debugpy_initialized")
            try:
                # 1) Default mode: non-blocking listen (must NOT block War3 startup on wait_for_client)
                for run in range(2):
                    spec = importlib.util.spec_from_file_location(f"_test_dbg_{run}", str(debug_py))
                    assert spec is not None and spec.loader is not None
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                self.assertEqual(len(listen_calls), 1)
                self.assertEqual(len(wait_calls), 0)
                self.assertTrue(getattr(sys, "_mmr_debugpy_initialized", False))

                # 2) Explicit opt-in MMR_DEBUGPY_WAIT=1: calls wait_for_client once on first init, skips on re-entry
                listen_calls.clear()
                wait_calls.clear()
                delattr(sys, "_mmr_debugpy_initialized")
                os.environ["MMR_DEBUGPY_WAIT"] = "1"
                for run in range(2):
                    spec = importlib.util.spec_from_file_location(f"_test_dbg_wait_{run}", str(debug_py))
                    assert spec is not None and spec.loader is not None
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                self.assertEqual(len(listen_calls), 1)
                self.assertEqual(len(wait_calls), 1)
                self.assertTrue(getattr(sys, "_mmr_debugpy_initialized", False))
            finally:
                sys.path[:] = old_sys_path
                if old_wait_env is None:
                    os.environ.pop("MMR_DEBUGPY_WAIT", None)
                else:
                    os.environ["MMR_DEBUGPY_WAIT"] = old_wait_env
                if old_debugpy is None:
                    sys.modules.pop("debugpy", None)
                else:
                    sys.modules["debugpy"] = old_debugpy
                if old_flag is None:
                    if hasattr(sys, "_mmr_debugpy_initialized"):
                        delattr(sys, "_mmr_debugpy_initialized")
                else:
                    sys._mmr_debugpy_initialized = old_flag


if __name__ == "__main__":
    unittest.main()
