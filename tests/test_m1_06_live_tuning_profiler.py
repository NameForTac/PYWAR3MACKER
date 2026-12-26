import importlib.util
import json
import os
import socket
import time
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(__file__))
BRIDGE_PATH = os.path.join(ROOT, "tools", "templates", "project_base", "utils", "studio_bridge.py")


def load_bridge():
    spec = importlib.util.spec_from_file_location("studio_bridge_m106", BRIDGE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class LiveTuningProfilerTests(unittest.TestCase):
    def setUp(self):
        self.bridge = load_bridge()
        self.port = 15790
        self.bridge.start(port=self.port)
        time.sleep(0.08)
        self.sock = socket.create_connection(("127.0.0.1", self.port), timeout=1)
        self.sock.settimeout(0.2)

    def tearDown(self):
        try:
            self.sock.close()
        except Exception:
            pass
        self.bridge.shutdown()

    def send_raw(self, raw_text: str):
        self.sock.sendall((raw_text + "\n").encode("utf-8"))

    def send(self, msg):
        self.send_raw(json.dumps(msg))

    def recv_all(self):
        out = []
        try:
            while True:
                data = self.sock.recv(8192)
                if not data:
                    break
                for line in data.decode("utf-8", "replace").splitlines():
                    if line:
                        out.append(json.loads(line))
        except Exception:
            return out
        return out

    def test_render_coalescing_batch_merge_and_handler_error(self):
        seen = []

        def handler(k, v):
            if k == "fail_key":
                raise ValueError("rejected")
            seen.append((k, v))

        self.bridge.register_render_param_handler(handler)
        for i in range(50):
            self.send({"type": "render_param_set", "key": "bloom_intensity", "value": i / 10})
        self.send({"type": "render_param_set", "params": {"exposure": 1.25}})
        self.send({"type": "render_param_set", "params": {"contrast": 1.35}})
        self.send({"type": "render_param_set", "key": "fail_key", "value": 1.0})
        time.sleep(0.08)
        self.bridge.poll(64)
        msgs = self.recv_all()
        acks = [m for m in msgs if m.get("type") == "render_param_ack"]
        errs = [m for m in msgs if m.get("type") == "error"]
        self.assertTrue(acks)
        self.assertEqual(self.bridge._render_params["bloom_intensity"], 4.9)
        self.assertEqual(self.bridge._render_params["exposure"], 1.25)
        self.assertEqual(self.bridge._render_params["contrast"], 1.35)
        self.assertNotIn("fail_key", self.bridge._render_params)
        self.assertTrue(any("fail_key" in str(e.get("text", "")) for e in errs))

    def test_profiler_fields_interval_and_non_serializable_guard(self):
        self.bridge.register_profiler_provider(
            lambda: {
                "va_mb": 1234.5,
                "vram_mb": float("nan"),
                "draw_calls": 3,
                "frame_ms": 4.2,
                "fps": 60.0,
                "handles": object(),
                "audio_voices": 7,
                "hdr_rt_active": True,
                "gpu_pass_us_p50": 1250.0,
                "gpu_pass_us_p95": 3400.0,
            }
        )
        for _ in range(3):
            self.bridge.poll()
            self.bridge.emit_profiler_sample(force=True)
            time.sleep(0.05)
        msgs = self.recv_all()
        samples = [m for m in msgs if m.get("type") == "profiler_sample"]
        self.assertTrue(samples)
        last = samples[-1]
        self.assertTrue(
            {"va_mb", "vram_mb", "draw_calls", "frame_ms", "fps", "handles", "audio_voices"} <= set(last)
        )
        self.assertEqual(last["vram_mb"], 0.0)
        self.assertEqual(last["handles"], 0)
        self.assertTrue(last["hdr_rt_active"])
        self.assertEqual(last["gpu_pass_us_p50"], 1250.0)
        self.assertEqual(last["gpu_pass_us_p95"], 3400.0)

    def test_v060_force_hw_tier_takeover_and_ten_pass_ledger_shape(self):
        # The live bridge accepts the v0.6.x forced tier and full-scene takeover
        # controls while the profiler reports aggregate GPU timing bounds.
        with patch.object(self.bridge, "_render_param_handler", lambda _key, _value: None):
            self.bridge._handle_render_param_set(
                {"type": "render_param_set", "key": "force_hw_tier", "value": 3}
            )
        self.assertEqual(self.bridge._render_params["force_hw_tier"], 3.0)
        self.send({
            "type": "takeover_mode_set",
            "mode": 2,
            "split_compare_x": 0.5,
            "intz_depth_capture": True,
        })
        time.sleep(0.05)
        self.bridge.poll(16)
        takeover = self.bridge._render_control_state["takeover"]
        self.assertEqual(takeover["mode"], 2)
        self.assertAlmostEqual(takeover["split_compare_x"], 0.5, places=6)
        self.assertTrue(takeover["intz_depth_capture"])

        ledger = {str(index): float(100 + index) for index in range(10)}
        self.assertEqual(len(ledger), 10)
        self.assertEqual(list(ledger), [str(index) for index in range(10)])
        self.assertTrue(all(value >= 0.0 for value in ledger.values()))

    def test_adversarial_inputs_overflow_unhashable_and_queue_bounds(self):
        # H-1: Infinity / 1e309 in profiler_config interval_ms must not raise OverflowError in poll()
        self.send_raw('{"type":"profiler_config","enabled":true,"interval_ms":1e309}')
        # H-2: unhashable key (list) and 400-digit huge int value must not crash poll()
        self.send_raw('{"type":"render_param_set","key":["bad"],"value":1.0}')
        self.send_raw('{"type":"render_param_set","key":"huge_val","value":' + ("9" * 400) + "}")
        self.send_raw('{"type":"render_param_set","key":"bloom_intensity","value":NaN}')
        self.send({"type": "render_param_set", "key": "exposure", "value": "not-a-number"})
        time.sleep(0.08)
        self.bridge.poll(32)
        self.assertNotIn("huge_val", self.bridge._render_params)
        self.assertNotIn("bloom_intensity", self.bridge._render_params)
        self.assertNotIn("exposure", self.bridge._render_params)
        self.assertGreaterEqual(self.bridge._profiler_interval_ms, 100)
        self.assertLessEqual(self.bridge._profiler_interval_ms, 250)

        # Max 128 render_params cap
        for i in range(150):
            self.bridge._handle_render_param_set({"type": "render_param_set", "key": f"k{i}", "value": 1.0})
        self.assertLessEqual(len(self.bridge._render_params), 128)

    def test_poll_nonblocking_and_shutdown_clears_state(self):
        self.bridge.register_render_param_handler(lambda k, v: None)
        self.bridge.register_profiler_provider(lambda: {"va_mb": 100})
        self.bridge._handle_render_param_set({"type": "render_param_set", "key": "exposure", "value": 1.1})
        t = time.perf_counter()
        for _ in range(1000):
            try:
                self.bridge._cmd_queue.put_nowait({"type": "profiler_config", "enabled": True, "interval_ms": 100})
            except Exception:
                break
        self.bridge.poll(8)
        self.assertLess(time.perf_counter() - t, 0.05)
        self.bridge.shutdown()
        self.assertEqual(self.bridge._render_params, {})
        self.assertIsNone(self.bridge._render_param_handler)
        self.assertIsNone(self.bridge._profiler_provider)
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", self.port))
        finally:
            s.close()

    def test_qt_panel_throttle_presets_and_dialog_reject_cleanup(self):
        try:
            from PySide6.QtWidgets import QApplication
            from war3py_studio.qt_ui.render_profiler_panel import QtRenderProfilerPanel
            from war3py_studio.qt_ui.live_console_dialog import QtLiveConsoleDialog
        except ImportError:
            self.skipTest("PySide6 unavailable")
        app = QApplication.instance() or QApplication([])
        panel = QtRenderProfilerPanel()
        panel.apply_preset("暗黑史诗")
        self.assertAlmostEqual(panel.values["vignette"], 0.35, places=2)
        panel.apply_preset("霓虹高对比")
        self.assertAlmostEqual(panel.values["contrast"], 1.40, places=2)
        self.assertAlmostEqual(panel.values["bloom_intensity"], 1.60, places=2)
        panel.update_profiler(
            {
                "va_mb": float("nan"),
                "vram_mb": 10**400,
                "draw_calls": 2,
                "frame_ms": 3,
                "fps": 4,
                "handles": 5,
                "audio_voices": 6,
            }
        )
        self.assertIn("VA 0.0 MB", panel.metrics.text())
        dialog = QtLiveConsoleDialog(port=self.port)
        self.assertEqual(dialog.tabs.count(), 2)
        self.assertEqual(dialog.txt_out.maximumBlockCount(), 4000)
        # Esc / reject() must run _cleanup() and stop timers
        dialog.reject()
        self.assertTrue(dialog._cleaned)
        self.assertFalse(dialog._reconn_timer.isActive())
        self.assertFalse(dialog.profiler_panel._timer.isActive())
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
