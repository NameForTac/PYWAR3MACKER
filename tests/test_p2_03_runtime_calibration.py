from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parents[1]
PROJECT_BASE = STUDIO_ROOT / "tools" / "templates" / "project_base"


def _load_module(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, str(file_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class P203RuntimeCalibrationTests(unittest.TestCase):
    def test_async_engine_default_tick_is_10ms_and_reset(self) -> None:
        mod = _load_module("_test_p203_async_engine", PROJECT_BASE / "async_engine.py")
        try:
            self.assertAlmostEqual(mod.engine.tick_interval, 0.01, places=6)
            eng = mod.GameAsyncEngine()
            self.assertAlmostEqual(eng.tick_interval, 0.01, places=6)
            # Before start(), tick() is a no-op
            eng.tick()
            self.assertAlmostEqual(eng.game_time, 0.0, places=6)
            eng.start()
            eng.tick()
            self.assertAlmostEqual(eng.game_time, 0.01, places=6)
            self.assertEqual(eng.stats["tick_count"], 1)
            eng.tick(0.025)
            self.assertAlmostEqual(eng.game_time, 0.035, places=6)
            self.assertEqual(eng.stats["tick_count"], 2)
            eng.reset()
            self.assertAlmostEqual(eng.game_time, 0.0, places=6)
            self.assertEqual(eng.stats["tick_count"], 0)
        finally:
            sys.modules.pop("_test_p203_async_engine", None)

    def test_game_runtime_and_bootstrap_10ms_alignment(self) -> None:
        pb_str = str(PROJECT_BASE)
        inserted = pb_str not in sys.path
        if inserted:
            sys.path.insert(0, pb_str)
        try:
            import bootstrap
            from async_engine import engine as async_engine
            import core.m05_timer as core_timer
            from core.m08_game import runtime

            bootstrap.reset_runtime()
            runtime.reset()
            bootstrap.start(drive_async_engine=True)
            self.assertEqual(runtime._tick_step_ms, 10)
            self.assertAlmostEqual(async_engine.tick_interval, 0.01, places=6)
            t0_ms = core_timer.clock()
            t0_s = async_engine.game_time
            runtime.on_tick()
            self.assertEqual(core_timer.clock() - t0_ms, 10)
            self.assertAlmostEqual(async_engine.game_time - t0_s, 0.01, places=6)
            # Resetting runtime must restore default _tick_step_ms to 10
            runtime._tick_step_ms = 5
            runtime.reset_for_test()
            self.assertEqual(runtime._tick_step_ms, 10)
            bootstrap.reset_runtime()
        finally:
            if inserted and pb_str in sys.path:
                sys.path.remove(pb_str)

    def test_studio_bridge_poll_reentry_and_exception_recovery(self) -> None:
        mod = _load_module("_test_p203_studio_bridge", PROJECT_BASE / "utils" / "studio_bridge.py")
        try:
            self.assertFalse(mod._POLLING)
            calls: list[str] = []
            orig_exec = mod._exec_in_main_thread

            def _reentrant_exec(code: str) -> None:
                calls.append(code)
                mod.poll()

            mod._exec_in_main_thread = _reentrant_exec
            try:
                mod._cmd_queue.put({"type": "exec", "code": "first"})
                mod._cmd_queue.put({"type": "exec", "code": "second"})
                mod.poll()
            finally:
                mod._exec_in_main_thread = orig_exec
            self.assertEqual(calls, ["first", "second"])
            self.assertFalse(mod._POLLING)

            # Exception inside poll() must still reset _POLLING via finally
            def _raising_exec(code: str) -> None:
                raise RuntimeError("boom")

            mod._exec_in_main_thread = _raising_exec
            try:
                mod._cmd_queue.put({"type": "exec", "code": "explode"})
                with self.assertRaises(RuntimeError):
                    mod.poll()
                self.assertFalse(mod._POLLING)
            finally:
                mod._exec_in_main_thread = orig_exec
        finally:
            sys.modules.pop("_test_p203_studio_bridge", None)


if __name__ == "__main__":
    unittest.main()
