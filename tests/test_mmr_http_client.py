import ctypes as ct
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

_HTTP_CLIENT_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools" / "templates" / "project_base" / "utils" / "http_client.py"
)
_SPEC = importlib.util.spec_from_file_location("mmr_test_http_client", _HTTP_CLIENT_PATH)
h = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
sys.modules[_SPEC.name] = h
_SPEC.loader.exec_module(h)


HOST = "api.example.org"
URL = "https://" + HOST + "/data"


class FakeDLL:
    body = b"a\0b"
    headers = b"HTTP/1.1 201 Created\r\nX-Result: a:b\r\n"

    def __init__(self):
        self.events = []
        self.pending = []
        self.serial = 0
        for name in ("init", "shutdown", "reset_match", "set_config", "set_allowed_hosts",
                     "submit", "cancel", "poll_ready", "get_status", "read_response_body",
                     "read_response_headers", "release", "get_stats_json", "flush"):
            def call(*args, op=name):
                self.events.append(op)
                return getattr(self, op, lambda *args: 0)(*args)
            setattr(self, "mmr_http_" + name, Mock(side_effect=call))

    def submit(self, method, url, headers, body, size, timeout, flags):
        self.last = method, url, headers, ct.string_at(body, size), timeout, flags
        self.serial += 1
        self.pending.append(self.serial)
        return self.serial

    def poll_ready(self, out):
        if not self.pending:
            return 0
        out[0] = self.pending.pop(0)
        return 1

    def get_status(self, rid, out):
        meta = out.contents
        self.meta_size = meta.struct_size
        meta.req_id = rid
        meta.state = 2
        meta.http_status = 201
        meta.elapsed_ms = 37
        meta.retries_used = 1
        meta.body_len = len(self.body)
        meta.headers_len = len(self.headers)
        return 0

    @staticmethod
    def write(buf, cap, data):
        if cap < len(data):
            raise BufferError
        ct.memmove(buf, data, len(data))
        return len(data)

    def read_response_body(self, rid, buf, cap):
        return self.write(buf, cap, self.body)

    def read_response_headers(self, rid, buf, cap):
        return self.write(buf, cap, self.headers)

    def get_stats_json(self, buf, cap):
        return self.write(buf, cap, b'{"requests":1}')

    def reset_match(self):
        self.pending.clear()

    def flush(self, wait):
        return len(self.pending)


class NativeTests(unittest.TestCase):
    def test_critical_flush(self):
        dll = FakeDLL()
        client = h.HttpClient(fake_dll=dll, allowed_hosts=["*.example.org"])
        self.assertEqual(h.MMR_HTTP_FLAG_CRITICAL_FLUSH, 8)
        self.assertEqual(dll.mmr_http_flush.argtypes, [ct.c_uint32])
        self.assertIs(dll.mmr_http_flush.restype, ct.c_int32)
        for submit in (client.post, client.put):
            submit(URL, critical=True, flags=1)
            self.assertEqual(dll.last[-1], 9)
        client.request("PATCH", URL, critical=True)
        self.assertEqual(dll.last[-1], 8)
        self.assertEqual(client.flush(), 3)
        dll.mmr_http_flush.assert_called_once_with(1500)
        for wait, expected in [(-5, 0), (12.9, 12), (9999, 5000)]:
            client.flush(wait)
            dll.mmr_http_flush.assert_called_with(expected)
        self.assertEqual(client.get("https://example.org"), -3)
        self.assertEqual(client.get("https://badexample.org"), -3)
        self.assertGreater(client.get("https://a.b.example.org"), 0)

    def test_legacy_and_offline_flush(self):
        dll = FakeDLL()
        del dll.mmr_http_flush
        client = h.HttpClient(fake_dll=dll, allowed_hosts=[HOST])
        self.assertFalse(client.offline)
        self.assertGreater(client.get(URL), 0)
        self.assertEqual(client.flush(), h.MMR_HTTP_ERR_NOT_AVAILABLE)
        client = h.HttpClient(offline=True, allowed_hosts=[HOST])
        client.post(URL, critical=True)
        self.assertEqual(client.flush(), 1)
        client.pump()
        self.assertEqual(client.flush(), 0)

    def test_layout(self):
        config = h.MmrHttpConfig()
        names = ("struct_size worker_count max_in_flight max_pending_results default_timeout_ms "
                 "max_retries retry_base_delay_ms rate_limit_rps_x100 rate_limit_burst "
                 "max_request_bytes max_response_bytes security_flags").split()
        meta = ("struct_size req_id state http_status err_code win32_error retries_used "
                "elapsed_ms body_len headers_len truncated reserved").split()
        for cls, fields in [(h.MmrHttpConfig, names), (h.MmrHttpResponseMeta, meta)]:
            self.assertEqual(ct.sizeof(cls), 48)
            for i, field in enumerate(fields):
                self.assertEqual(getattr(cls, field).offset, i * 4)
                signed = field in ("state", "http_status", "err_code")
                self.assertIs(cls._fields_[i][1], ct.c_int32 if signed else ct.c_uint32)
        self.assertEqual([getattr(config, k) for k in names],
                         [48, 2, 8, 64, 10000, 2, 300, 1000, 20, 524288, 1048576, 0])

    def test_lifecycle(self):
        dll = FakeDLL()
        client = h.HttpClient(fake_dll=dll, allowed_hosts=[HOST])
        self.assertFalse(client.offline)
        self.assertEqual(dll.mmr_http_init.call_args.args[0].contents.struct_size, 48)
        dll.mmr_http_set_allowed_hosts.assert_called_once_with(HOST.encode())
        self.assertEqual(client.set_config(h.MmrHttpConfig(worker_count=3)), 0)
        self.assertEqual(dll.mmr_http_set_config.call_args.args[0].contents.worker_count, 3)
        self.assertEqual(dll.mmr_http_submit.argtypes,
                         [ct.c_char_p] * 3 + [ct.c_void_p] + [ct.c_uint32] * 3)
        self.assertIsNone(dll.mmr_http_shutdown.restype)
        seen = []

        def done(response):
            seen.append((response, dll.events[-1]))

        rid = client.put(URL, body=b"\0x", timeout_ms=321, flags=1,
                         idempotency_key="abc", on_done=done)
        self.assertEqual(dll.last, (b"PUT", URL.encode(), b"Idempotency-Key: abc\r\n",
                                    b"\0x", 321, 1))
        self.assertFalse(seen)
        response, = client.pump(1)
        self.assertEqual(dll.events[-6:], ["submit", "poll_ready", "get_status",
                                          "read_response_body", "read_response_headers", "release"])
        self.assertEqual(dll.meta_size, 48)
        self.assertEqual(seen, [(response, "release")])
        self.assertEqual(response, h.HttpResponse(rid, True, 201, 0, 0, 1, 37,
                                                  dll.body, {"X-Result": "a:b"}, False))
        dll.mmr_http_release.assert_called_once_with(rid)
        self.assertIsNone(client.poll_once())
        self.assertEqual(client.get_stats(), {"requests": 1})
        second = client.delete(URL)
        self.assertEqual(client.cancel(second), 0)
        dll.mmr_http_cancel.assert_called_once_with(second)
        client.reset_match()
        self.assertFalse(client.pump())
        client.shutdown()
        client.shutdown()
        dll.mmr_http_reset_match.assert_called_once_with()
        dll.mmr_http_shutdown.assert_called_once_with()

    def test_release_on_failure(self):
        dll = FakeDLL()
        client = h.HttpClient(fake_dll=dll, allowed_hosts=[HOST])
        dll.mmr_http_read_response_body.side_effect = RuntimeError
        rid = client.get(URL)
        self.assertEqual(client.poll_once().err_code, h.MMR_HTTP_ERR_INTERNAL)
        dll.mmr_http_release.assert_called_once_with(rid)
        dll.mmr_http_get_status.side_effect = lambda *_: -10
        rid = client.get(URL)
        self.assertEqual(client.poll_once().err_code, -10)
        dll.mmr_http_release.assert_called_with(rid)
        self.assertEqual(dll.mmr_http_release.call_count, 2)


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.client = h.HttpClient(offline=True, allowed_hosts=[HOST])
        self.handler = Mock(return_value=(200, {}, '{"ok":true}'))
        self.client.set_mock_handler(self.handler)

    def test_policy(self):
        c = self.client
        self.assertEqual(c.get("http://" + HOST), h.MMR_HTTP_ERR_SCHEME_FORBIDDEN)
        self.assertEqual(c.get(URL + "\n"), -1)
        self.assertEqual(c.get("https://" + HOST + ".invalid"), -3)
        self.assertEqual(c.get("https://user@" + HOST), -1)
        self.assertEqual(c.get(URL, timeout_ms=2**32), -1)
        self.assertEqual(c.set_allowed_hosts(["localhost"]), 0)
        self.assertEqual(c.get(URL), -3)
        self.assertEqual(c.get("http://localhost"), -2)
        c.set_config(h.MmrHttpConfig(security_flags=h.MMR_HTTP_SEC_ALLOW_HTTP_LOCALHOST))
        self.assertGreater(c.get("http://localhost"), 0)
        self.assertEqual(c.get("ftp://localhost"), -2)
        self.assertEqual(c.set_allowed_hosts(["*.example.org"]), 0)
        self.assertGreater(c.get(URL), 0)
        self.assertEqual(c.get("https://example.org/data"), -3)
        self.assertEqual(c.get("https://evil-example.org/data"), -3)

    def test_headers(self):
        c = self.client
        c.set_bearer_token("token")
        c.set_api_key("key")
        c.set_default_headers({"X-Test": "old"})
        rid = c.post(URL, headers={"x-test": "new"}, json_body={"a": 1},
                     flags=h.MMR_HTTP_FLAG_RETRY_UNSAFE, idempotency_key="unique")
        self.handler.assert_not_called()
        response = c.poll_once()
        self.assertEqual(response.req_id, rid)
        self.assertTrue(response.ok)
        self.assertEqual(response.text, '{"ok":true}')
        self.assertEqual(response.json(), {"ok": True})
        method, url, headers, data = self.handler.call_args.args
        self.assertEqual((method, url, json.loads(data)), ("POST", URL, {"a": 1}))
        self.assertEqual(headers, {"x-test": "new", "Authorization": "Bearer token",
                                   "X-API-Key": "key", "Content-Type": "application/json",
                                   "Idempotency-Key": "unique"})
        c.patch(URL, headers={"authorization": "override"})
        c.pump()
        headers = self.handler.call_args.args[2]
        self.assertEqual(headers["authorization"], "override")
        self.assertNotIn("Authorization", headers)
        self.assertNotIn("Idempotency-Key", headers)
        self.assertEqual(c.post(URL, flags=h.MMR_HTTP_FLAG_RETRY_UNSAFE), -1)

    def test_injection(self):
        c = self.client
        for bad in ["a\rX", "a\nX", "a\r\nX", "a\0X"]:
            with self.assertRaises(ValueError):
                c.set_bearer_token(bad)
            with self.assertRaises(ValueError):
                c.set_api_key("abc", bad)
            with self.assertRaises(ValueError):
                c.set_default_headers({"X": bad})
            self.assertEqual(c.get(URL, headers={"X": bad}), -4)
            self.assertEqual(c.post(URL, idempotency_key=bad), -4)
        self.assertEqual(c.post(URL, idempotency_key=" "), -4)
        self.assertEqual(c.post(URL, body=b"", json_body={}), -1)
        self.assertFalse(c.pump())

    def test_limits(self):
        clock = Mock(return_value=0)
        cfg = h.MmrHttpConfig(max_in_flight=1, rate_limit_burst=1, rate_limit_rps_x100=100,
                              max_request_bytes=2, max_response_bytes=3)
        c = h.HttpClient(offline=True, config=cfg, clock=clock, allowed_hosts=[HOST])
        c.set_mock_handler(self.handler)
        self.assertEqual(c.post(URL, body=b"123"), -7)
        self.assertGreater(c.get(URL), 0)
        self.assertEqual(c.get(URL), -6)
        result = c.poll_once()
        self.assertEqual((result.err_code, result.truncated, len(result.body)), (-13, True, 3))
        self.assertEqual(c.get(URL), -5)
        clock.return_value = 1
        self.assertGreater(c.get(URL), 0)

    def test_cancel_reset_and_callback_isolation(self):
        c = self.client
        done = Mock(side_effect=RuntimeError)
        rid = c.get(URL, on_done=done)
        self.assertEqual(c.cancel(rid), 0)
        c.get(URL)
        cancelled, success = c.pump()
        done.assert_called_once_with(cancelled)
        self.assertEqual(cancelled.err_code, -12)
        self.assertTrue(success.ok)
        self.handler.assert_called_once()
        c.get(URL, on_done=done)
        c.reset_match()
        self.assertEqual(c.get_stats()["pending"], 0)
        self.assertFalse(c.pump())
        self.assertEqual(done.call_count, 1)
        c.shutdown()
        self.assertEqual(c.get(URL), -8)


class OutboxTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "queue.json"
        self.clock = Mock(return_value=0)
        self.client = h.HttpClient(offline=True, allowed_hosts=[HOST])
        self.handler = Mock(return_value=(200, {}, b""))
        self.client.set_mock_handler(self.handler)
        self.box = h.DurableOutbox(self.client, self.path, clock=self.clock)

    def rows(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_restart_credentials_and_replay(self):
        self.client.set_bearer_token("old-token")
        self.client.set_api_key("old-key")
        headers = {"aUtHoRiZaTiOn": "Bearer secret-token", "X-Api-Key": "secret-key",
                   "COOKIE": "secret-cookie", "Proxy-authorization": "secret-proxy",
                   "X-Trace": "trace"}
        key = self.box.enqueue("POST", URL, headers=headers, json_body={"a": 1})
        self.assertTrue(key)
        raw = self.path.read_text(encoding="utf-8").lower()
        for secret in ("bearer", "old-token", "old-key", "secret-", "authorization",
                       "x-api-key", "cookie"):
            self.assertNotIn(secret, raw)
        row, = self.rows()
        self.assertEqual(set(row), {"id", "method", "url", "headers", "body_b64",
                                    "idempotency_key", "attempts", "max_attempts", "created_ts"})
        self.assertEqual(row["idempotency_key"], key)
        dll = FakeDLL()
        client = h.HttpClient(fake_dll=dll, allowed_hosts=[HOST])
        client.set_bearer_token("fresh-token")
        client.set_api_key("fresh-key")
        recovered = h.DurableOutbox(client, self.path)
        self.assertEqual(recovered.pending_count, 1)
        self.assertEqual(recovered.flush(42), 0)
        dll.mmr_http_flush.assert_called_once_with(42)
        self.assertLess(dll.events.index("submit"), dll.events.index("flush"))
        method, url, wire, data, _, flags = dll.last
        self.assertEqual((method, url, flags), (b"POST", URL.encode(), 8))
        self.assertEqual(json.loads(data), {"a": 1})
        for line in ("Idempotency-Key: " + key, "Authorization: Bearer fresh-token",
                     "X-API-Key: fresh-key", "X-Trace: trace", "Content-Type: application/json"):
            self.assertIn(line.encode(), wire.splitlines())
        self.assertEqual(self.rows(), [])

    def test_backoff_and_success(self):
        self.handler.side_effect = [(503, {}, b""), (401, {}, b""), (429, {}, b""), (200, {}, b"")]
        done = Mock()
        key = self.box.enqueue("PUT", URL, body=b"\x00a", on_delivered=done)
        self.box.pump()
        self.assertEqual(self.rows()[0]["attempts"], 1)
        for now, calls in [(0.9, 1), (1, 2), (2.9, 2), (3, 3), (6.9, 3), (7, 4)]:
            self.clock.return_value = now
            self.box.flush()
            self.assertEqual(self.handler.call_count, calls)
        for call in self.handler.call_args_list:
            self.assertEqual(call.args[2]["Idempotency-Key"], key)
            self.assertEqual(call.args[3], b"\x00a")
        done.assert_called_once()
        self.assertEqual(done.call_args.args[0], key)
        self.assertTrue(done.call_args.args[1].ok)
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.box.dead_letter_count, 0)

    def test_terminal_results(self):
        for status in (400, 409, 408, 503):
            self.handler.return_value = (status, {}, b"")
            done = Mock(side_effect=RuntimeError)
            key = self.box.enqueue("POST", URL, max_attempts=1 if status >= 408 and status != 409 else 6,
                                   on_delivered=done)
            response, = self.box.pump()
            done.assert_called_once_with(key, response)
            self.assertEqual(self.box.flush(), 0)
        self.assertEqual(self.handler.call_count, 4)
        self.assertEqual(self.box.dead_letter_count, 3)

    def test_corruption_and_limits(self):
        for raw in (b"\xff", b"[{", b'[{},null]'):
            self.path.write_bytes(raw)
            box = h.DurableOutbox(self.client, self.path, max_entries=1)
            self.assertGreater(box.dead_letter_count, 0)
            self.assertEqual(box.pending_count, 0)
        self.assertIsNone(box.enqueue("POST", URL, body=b"a", json_body={}))
        self.assertIsNone(box.enqueue("POST", URL, headers={"X": "bad\n"}))
        self.assertIsNone(box.enqueue("POST", "http://" + HOST))
        self.assertIsNone(box.enqueue("POST", URL, max_attempts=0))
        self.assertEqual(box.enqueue("POST", URL, idempotency_key="one"), "one")
        self.assertIsNone(box.enqueue("POST", URL))
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.client.flush(), 1)

    def test_atomic_write_failure(self):
        done = Mock()
        with patch.object(h.os, "replace", side_effect=OSError):
            self.assertIsNone(self.box.enqueue("POST", URL))
            self.assertEqual(self.client.flush(), 0)
            self.assertEqual(list(self.path.parent.iterdir()), [])
        self.box.enqueue("POST", URL, on_delivered=done)
        with patch.object(h.os, "replace", side_effect=OSError):
            self.box.pump()
            self.assertEqual(len(self.rows()), 1)
            done.assert_not_called()
        self.assertEqual(self.box.flush(), 0)
        self.handler.assert_called_once()
        done.assert_called_once()

    def test_cancel_and_reset(self):
        self.box.enqueue("PUT", URL)
        self.client.cancel(1)
        self.box.pump()
        self.assertEqual(self.rows()[0]["attempts"], 1)
        self.clock.return_value = 1
        self.box.pump()
        self.client.reset_match()
        self.assertEqual(self.box.flush(), 0)
        self.handler.assert_called_once()
