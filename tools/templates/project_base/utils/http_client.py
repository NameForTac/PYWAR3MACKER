"""通用异步 HTTPS 客户端。每帧调用 client.pump()，回调应快速返回。

开局由指定端 GET 拉取云端数据，成功后经 0x6B 联机广播。
所有端仅在收到同一广播并校验后应用数据。结算时异步 POST 或 PUT，
同一次结算重试沿用相同的 Idempotency-Key。令牌只用于 Authorization: Bearer。

    client = HttpClient(allowed_hosts=["api.example.org"])
    client.set_bearer_token(token)
    client.get(url, on_done=lambda r: broadcast_0x6b(r.body) if r.ok else None)
    client.post(url, body=data, idempotency_key=operation_id)
"""
from __future__ import annotations

import base64
import ctypes as ct
import json
import math
import os
import re
import tempfile
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from types import MethodType
from typing import Any, Dict, List, Optional, Union
from urllib.parse import urlsplit

MMR_HTTP_OK = 0
MMR_HTTP_ERR_INVALID_ARG = -1
MMR_HTTP_ERR_SCHEME_FORBIDDEN = -2
MMR_HTTP_ERR_HOST_NOT_ALLOWED = -3
MMR_HTTP_ERR_INVALID_HEADER = -4
MMR_HTTP_ERR_RATE_LIMITED = -5
MMR_HTTP_ERR_QUEUE_FULL = -6
MMR_HTTP_ERR_BODY_TOO_LARGE = -7
MMR_HTTP_ERR_NOT_AVAILABLE = -8
MMR_HTTP_ERR_TIMEOUT = -9
MMR_HTTP_ERR_NETWORK = -10
MMR_HTTP_ERR_TLS = -11
MMR_HTTP_ERR_CANCELLED = -12
MMR_HTTP_ERR_RESPONSE_TOO_LARGE = -13
MMR_HTTP_ERR_INTERNAL = -14

MMR_HTTP_STATE_NOT_FOUND = 0
MMR_HTTP_STATE_PENDING = 1
MMR_HTTP_STATE_COMPLETED = 2
MMR_HTTP_STATE_CANCELLED = 3

MMR_HTTP_FLAG_NONE = 0
MMR_HTTP_FLAG_NO_RETRY = 1 << 0
MMR_HTTP_FLAG_RETRY_UNSAFE = 1 << 1
MMR_HTTP_FLAG_FOLLOW_REDIRECTS = 1 << 2
MMR_HTTP_FLAG_CRITICAL_FLUSH = 1 << 3
MMR_HTTP_SEC_NONE = 0
MMR_HTTP_SEC_ALLOW_HTTP_LOCALHOST = 1 << 0
MMR_HTTP_SEC_ALLOW_INSECURE_TLS_LOCALHOST = 1 << 1

_U, _I, _S, _P = ct.c_uint32, ct.c_int32, ct.c_char_p, ct.c_void_p


class MmrHttpConfig(ct.Structure):
    _fields_ = [(name, _U) for name in (
        "struct_size", "worker_count", "max_in_flight", "max_pending_results",
        "default_timeout_ms", "max_retries", "retry_base_delay_ms",
        "rate_limit_rps_x100", "rate_limit_burst", "max_request_bytes",
        "max_response_bytes", "security_flags",
    )]

    def __init__(self, **kwargs):
        super().__init__(48, 2, 8, 64, 10000, 2, 300, 1000, 20, 524288, 1048576, 0)
        for name, value in kwargs.items():
            if name not in dict(self._fields_) or not _uint(value):
                raise ValueError(name)
            setattr(self, name, value)


class MmrHttpResponseMeta(ct.Structure):
    _fields_ = [
        ("struct_size", _U), ("req_id", _U), ("state", _I), ("http_status", _I),
        ("err_code", _I), ("win32_error", _U), ("retries_used", _U),
        ("elapsed_ms", _U), ("body_len", _U), ("headers_len", _U),
        ("truncated", _U), ("reserved", _U),
    ]


_SIGNATURES = {
    "init": (_I, [ct.POINTER(MmrHttpConfig)]),
    "shutdown": (None, []),
    "reset_match": (None, []),
    "set_config": (_I, [ct.POINTER(MmrHttpConfig)]),
    "set_allowed_hosts": (_I, [_S]),
    "submit": (_I, [_S, _S, _S, _P, _U, _U, _U]),
    "cancel": (_I, [_U]),
    "poll_ready": (_I, [ct.POINTER(_U)]),
    "get_status": (_I, [_U, ct.POINTER(MmrHttpResponseMeta)]),
    "read_response_body": (_I, [_U, _P, _U]),
    "read_response_headers": (_I, [_U, _S, _U]),
    "release": (_I, [_U]),
    "get_stats_json": (_I, [_S, _I]),
    "flush": (_I, [_U]),
}


@dataclass
class HttpResponse:
    req_id: int
    ok: bool
    http_status: int
    err_code: int
    win32_error: int
    retries_used: int
    elapsed_ms: int
    body: bytes
    headers: Dict[str, str]
    truncated: bool

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.body)


_TOKEN = re.compile(r"[!#$%&'*+.^_\x60|~0-9A-Za-z-]+")


def _uint(value):
    return isinstance(value, int) and 0 <= value <= 0xffffffff


def _merge(*sources):
    result = {}
    for source in sources:
        for name, value in source.items():
            if (not isinstance(name, str) or not _TOKEN.fullmatch(name)
                    or not isinstance(value, str) or re.search(r"[\x00-\x1f\x7f]", value)):
                raise ValueError("Invalid HTTP header")
            if name.lower() == "idempotency-key" and not value.strip():
                raise ValueError("Empty Idempotency-Key")
            result[name.lower()] = (name, value)
    return dict(result.values())


def _load(path):
    if ct.sizeof(_P) != 4:
        return None
    try:
        if path is not None:
            return ct.CDLL(path)
        from core.m22_native_dll import load_first_native_dll

        dll, _ = load_first_native_dll(
            ("mmr_engine.dll",), calling_convention="cdecl",
            required_exports=("mmr_http_submit",),
        )
        return dll
    except (ImportError, OSError, AttributeError):
        return None


class HttpClient:
    """Single game-loop owner. Requests return positive IDs or negative errors.

    An empty allowlist denies all hosts. Offline handlers run during polling
    and must be nonblocking. No network traffic is generated in offline mode.
    """

    def __init__(self, dll_path=None, offline=False, *, fake_dll=None,
                 config=None, allowed_hosts=None, clock=time.monotonic):
        self._dll = None if offline else (fake_dll if fake_dll is not None else _load(dll_path))
        self._config = MmrHttpConfig()
        self._hosts = set()
        self._defaults = {}
        self._auth = {}
        self._api = {}
        self._callbacks = {}
        self._pending = OrderedDict()
        self._handler = None
        self._closed = False
        self._next = 1
        self._clock = clock
        if self._dll is not None:
            try:
                for name, (result, args) in _SIGNATURES.items():
                    if name == "flush" and not hasattr(self._dll, "mmr_http_flush"):
                        continue
                    fn = getattr(self._dll, "mmr_http_" + name)
                    if not isinstance(fn, MethodType):
                        fn.restype, fn.argtypes = result, args
            except AttributeError:
                if fake_dll is not None:
                    raise
                self._dll = None
        self.offline = self._dll is None
        rc = self._configure(config if config is not None else self._config, init=True)
        if rc < 0:
            raise RuntimeError("HTTP initialization failed", rc)
        if allowed_hosts is not None:
            try:
                if self.set_allowed_hosts(allowed_hosts) < 0:
                    raise ValueError("Invalid HTTP allowlist")
            except Exception:
                self.shutdown()
                raise

    def _configure(self, config, init=False):
        if self._closed:
            return MMR_HTTP_ERR_NOT_AVAILABLE
        if not isinstance(config, MmrHttpConfig) or config.struct_size != 48:
            return MMR_HTTP_ERR_INVALID_ARG
        cfg = MmrHttpConfig.from_buffer_copy(config)
        if not self.offline:
            fn = self._dll.mmr_http_init if init else self._dll.mmr_http_set_config
            rc = fn(ct.pointer(cfg))
            if rc < 0:
                return rc
        self._config = cfg
        self._tokens = cfg.rate_limit_burst
        self._last = self._clock()
        return MMR_HTTP_OK

    def set_config(self, config):
        return self._configure(config)

    def set_allowed_hosts(self, hosts):
        if self._closed:
            return MMR_HTTP_ERR_NOT_AVAILABLE
        if isinstance(hosts, str):
            hosts = [x.strip() for x in hosts.split(",") if x.strip()] if hosts else []
        try:
            names = sorted({host.strip().lower() for host in hosts if host.strip()})
            for h in names:
                if h == "::1":
                    continue
                target = h[2:] if h.startswith("*.") else h
                if not target or not re.fullmatch(r"[a-z0-9.-]+", target) or target.startswith(".") or target.endswith("."):
                    return MMR_HTTP_ERR_INVALID_ARG
        except (AttributeError, TypeError):
            return MMR_HTTP_ERR_INVALID_ARG
        if not self.offline:
            rc = self._dll.mmr_http_set_allowed_hosts(",".join(names).encode("ascii"))
            if rc < 0:
                return rc
        self._hosts = set(names)
        return MMR_HTTP_OK

    def _host_allowed(self, host: Optional[str]) -> bool:
        if not host:
            return False
        h = host.lower()
        if h in self._hosts:
            return True
        for pattern in self._hosts:
            if pattern.startswith("*."):
                suffix = pattern[1:]
                if len(h) > len(suffix) and h.endswith(suffix):
                    return True
        return False

    def set_mock_handler(self, fn):
        """fn(method, url, headers, body_bytes) -> (status, headers, body)."""
        self._handler = fn

    def set_default_headers(self, headers):
        self._defaults = _merge(headers)

    def set_bearer_token(self, token):
        self._auth = _merge({"Authorization": "Bearer " + token}) if token else {}

    def set_api_key(self, key, header_name="X-API-Key"):
        self._api = _merge({header_name: key}) if key else {}

    def _prepare(self, method, url, *, headers=None, body=None, json_body=None,
                 timeout_ms=0, flags=0, idempotency_key=None, on_done=None, session=True):
        if self._closed:
            return MMR_HTTP_ERR_NOT_AVAILABLE
        if (not isinstance(method, str) or not _TOKEN.fullmatch(method)
                or not isinstance(url, str) or re.search(r"[\x00-\x20\\\x7f]", url)
                or not _uint(timeout_ms) or not _uint(flags)
                or (on_done is not None and not callable(on_done))
                or (body is not None and json_body is not None)):
            return MMR_HTTP_ERR_INVALID_ARG
        method = method.upper()
        cfg = self._config
        try:
            parts = urlsplit(url)
            host = parts.hostname
            if parts.username is not None or parts.port == 0:
                return MMR_HTTP_ERR_INVALID_ARG
            url_bytes = url.encode()
        except ValueError:
            return MMR_HTTP_ERR_INVALID_ARG
        if parts.scheme != "https" and not (
            parts.scheme == "http" and host in ("localhost", "127.0.0.1", "::1")
            and cfg.security_flags & MMR_HTTP_SEC_ALLOW_HTTP_LOCALHOST
        ):
            return MMR_HTTP_ERR_SCHEME_FORBIDDEN
        if not self._host_allowed(host):
            return MMR_HTTP_ERR_HOST_NOT_ALLOWED
        try:
            content = {"Content-Type": "application/json"} if json_body is not None else {}
            key = {"Idempotency-Key": idempotency_key} if idempotency_key is not None else {}
            defaults = (self._defaults, self._auth, self._api) if session else ()
            merged = _merge(content, *defaults,
                            {} if headers is None else headers, key)
            wire = "".join(f"{k}: {v}\r\n" for k, v in merged.items()).encode()
        except (AttributeError, ValueError, TypeError):
            return MMR_HTTP_ERR_INVALID_HEADER
        if (flags & MMR_HTTP_FLAG_RETRY_UNSAFE and method in ("POST", "PATCH")
                and "idempotency-key" not in {k.lower() for k in merged}):
            return MMR_HTTP_ERR_INVALID_ARG
        try:
            if json_body is not None:
                body = json.dumps(json_body, ensure_ascii=False, allow_nan=False)
            if isinstance(body, str):
                body = body.encode()
            if body is not None and not isinstance(body, (bytes, bytearray, memoryview)):
                return MMR_HTTP_ERR_INVALID_ARG
            data = bytes(body) if body is not None else b""
        except (ValueError, TypeError, RecursionError, OverflowError):
            return MMR_HTTP_ERR_INVALID_ARG
        if len(data) > cfg.max_request_bytes:
            return MMR_HTTP_ERR_BODY_TOO_LARGE
        return method, url_bytes, merged, wire, data

    def request(self, method, url, *, headers=None, body=None, json_body=None,
                timeout_ms=0, flags=0, idempotency_key=None, on_done=None,
                critical: bool = False) -> int:
        prepared = self._prepare(method, url, headers=headers, body=body, json_body=json_body,
                                 timeout_ms=timeout_ms, flags=flags, idempotency_key=idempotency_key,
                                 on_done=on_done)
        if isinstance(prepared, int):
            return prepared
        method, url_bytes, merged, wire, data = prepared
        if critical:
            flags |= MMR_HTTP_FLAG_CRITICAL_FLUSH
        cfg = self._config
        if self.offline:
            if len(self._pending) >= min(cfg.max_in_flight, cfg.max_pending_results):
                return MMR_HTTP_ERR_QUEUE_FULL
            if cfg.rate_limit_rps_x100:
                now = self._clock()
                self._tokens = min(cfg.rate_limit_burst, self._tokens +
                                   max(0, now - self._last) * cfg.rate_limit_rps_x100 / 100)
                self._last = now
                if self._tokens < 1:
                    return MMR_HTTP_ERR_RATE_LIMITED
                self._tokens -= 1
            rid = self._next
            self._next += 1
            self._pending[rid] = (method, url, merged, data)
        else:
            rid = self._dll.mmr_http_submit(method.encode(), url_bytes, wire, data or None,
                                            len(data), timeout_ms, flags)
        if rid > 0 and on_done is not None:
            self._callbacks[rid] = on_done
        return rid

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, *, critical: bool = False, **kwargs):
        return self.request("POST", url, critical=critical, **kwargs)

    def put(self, url, *, critical: bool = False, **kwargs):
        return self.request("PUT", url, critical=critical, **kwargs)

    def delete(self, url, **kwargs):
        return self.request("DELETE", url, **kwargs)

    def patch(self, url, **kwargs):
        return self.request("PATCH", url, **kwargs)

    def cancel(self, req_id):
        if self._closed:
            return MMR_HTTP_ERR_NOT_AVAILABLE
        if not _uint(req_id) or not req_id:
            return MMR_HTTP_ERR_INVALID_ARG
        if not self.offline:
            return self._dll.mmr_http_cancel(req_id)
        if req_id not in self._pending:
            return MMR_HTTP_ERR_INVALID_ARG
        self._pending[req_id] = None
        return MMR_HTTP_OK

    def _mock_response(self, rid, request):
        if request is None:
            return _error(rid, MMR_HTTP_ERR_CANCELLED)
        if self._handler is None:
            return _error(rid, MMR_HTTP_ERR_NOT_AVAILABLE)
        status, headers, body = self._handler(*request)
        data = body.encode() if isinstance(body, str) else memoryview(body).tobytes()
        limit = self._config.max_response_bytes
        truncated = len(data) > limit
        err = MMR_HTTP_ERR_RESPONSE_TOO_LARGE if truncated else 0
        return HttpResponse(rid, not err and 200 <= status < 300, status, err,
                            0, 0, 0, data[:limit], dict(headers), truncated)

    def _native_response(self, rid):
        dll = self._dll
        meta = MmrHttpResponseMeta(struct_size=48)
        rc = dll.mmr_http_get_status(rid, ct.pointer(meta))
        if rc < 0:
            return _error(rid, rc)
        if meta.body_len > self._config.max_response_bytes or meta.headers_len > 1048576:
            return _error(rid, MMR_HTTP_ERR_RESPONSE_TOO_LARGE)
        body = b""
        headers = {}
        if meta.body_len:
            buf = ct.create_string_buffer(meta.body_len)
            n = dll.mmr_http_read_response_body(rid, buf, len(buf))
            if n < 0:
                return _error(rid, n)
            if n not in (0, meta.body_len):
                return _error(rid, MMR_HTTP_ERR_INTERNAL)
            body = buf.raw
        if meta.headers_len:
            buf = ct.create_string_buffer(meta.headers_len + 1)
            n = dll.mmr_http_read_response_headers(rid, buf, len(buf))
            if n < 0:
                return _error(rid, n)
            for line in buf.value.decode("utf-8", "replace").splitlines():
                name, sep, value = line.partition(":")
                if sep and _TOKEN.fullmatch(name):
                    headers[name] = value.strip()
        err = meta.err_code
        if meta.state == MMR_HTTP_STATE_CANCELLED:
            err = MMR_HTTP_ERR_CANCELLED
        ok = not err and not meta.truncated and 200 <= meta.http_status < 300
        return HttpResponse(rid, ok, meta.http_status, err, meta.win32_error,
                            meta.retries_used, meta.elapsed_ms, body, headers, bool(meta.truncated))

    def poll_once(self) -> Optional[HttpResponse]:
        if self._closed:
            return None
        if self.offline:
            if not self._pending:
                return None
            rid, request = self._pending.popitem(last=False)
        else:
            out = _U()
            try:
                ready = self._dll.mmr_http_poll_ready(ct.pointer(out))
            except Exception:
                return None
            if ready < 0 or not out.value:
                return None
            rid = out.value
        callback = self._callbacks.pop(rid, None)
        try:
            if self.offline:
                response = self._mock_response(rid, request)
            else:
                try:
                    response = self._native_response(rid)
                finally:
                    self._dll.mmr_http_release(rid)
        except Exception:
            response = _error(rid, MMR_HTTP_ERR_INTERNAL)
        if callback is not None:
            try:
                callback(response)
            except Exception:
                pass
        return response

    def pump(self, max_events=16) -> List[HttpResponse]:
        events = []
        for _ in range(max_events):
            response = self.poll_once()
            if response is None:
                break
            events.append(response)
        return events

    def flush(self, max_wait_ms: int = 1500) -> int:
        """Bounded native wait for shutdown only. Older engines return NOT_AVAILABLE."""
        if self.offline:
            return len(self._pending)
        flush = getattr(self._dll, "mmr_http_flush", None)
        if self._closed or flush is None:
            return MMR_HTTP_ERR_NOT_AVAILABLE
        return flush(min(max(0, int(max_wait_ms)), 5000))

    def reset_match(self):
        if self._closed:
            return
        if not self.offline:
            self._dll.mmr_http_reset_match()
        self._pending.clear()
        self._callbacks.clear()
        self._tokens = self._config.rate_limit_burst
        self._last = self._clock()

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self._pending.clear()
        self._callbacks.clear()
        self._auth.clear()
        self._api.clear()
        self._defaults.clear()
        if not self.offline:
            self._dll.mmr_http_shutdown()

    def get_stats(self) -> Dict[str, Any]:
        if self._closed:
            return {}
        if self.offline:
            return {"offline": True, "pending": len(self._pending)}
        buf = ct.create_string_buffer(65536)
        if self._dll.mmr_http_get_stats_json(buf, len(buf)) < 0:
            return {}
        try:
            stats = json.loads(buf.value)
            return stats if isinstance(stats, dict) else {}
        except ValueError:
            return {}


def _error(rid, code):
    return HttpResponse(rid, False, 0, code, 0, 0, 0, b"", {}, False)


class DurableOutbox:
    """One game-loop owner per WAL. Replay starts on pump, after session setup.

    Delivery is at least once. The server must deduplicate by Idempotency-Key.
    Keep secrets out of URLs, payloads, keys and application metadata. Base64
    is not encryption. Callbacks and monotonic deadlines are process-local.
    """

    _FIELDS = {"id", "method", "url", "headers", "body_b64", "idempotency_key",
               "attempts", "max_attempts", "created_ts"}
    _PRIVATE = {"authorization", "x-api-key", "cookie", "proxy-authorization",
                "idempotency-key"}

    def __init__(self, client: HttpClient, wal_path: Union[str, Path], *,
                 max_entries: int = 64, base_backoff_sec: float = 1.0,
                 max_backoff_sec: float = 30.0, clock=time.monotonic):
        if (type(max_entries) is not int or max_entries < 1
                or not all(math.isfinite(x) and x >= 0
                           for x in (base_backoff_sec, max_backoff_sec))):
            raise ValueError("Invalid outbox limits")
        self._client = client
        self._path = Path(wal_path)
        self._limit = max_entries
        self._base = base_backoff_sec
        self._cap = max_backoff_sec
        self._clock = clock
        self._entries = {}
        self._due = {}
        self._inflight = {}
        self._results = {}
        self._callbacks = {}
        self._dead = 0
        self._read_failed = False
        self._load()

    @property
    def pending_count(self) -> int:
        return len(self._entries)

    @property
    def dead_letter_count(self) -> int:
        """Malformed records and terminal failures in this process, excluding 409."""
        return self._dead

    def _public_headers(self, headers):
        private = self._PRIVATE.union(k.lower() for k in self._client._api)
        return {k: v for k, v in _merge(headers).items() if k.lower() not in private}

    def _load(self):
        try:
            rows = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(rows, list):
                raise ValueError
        except FileNotFoundError:
            return
        except OSError:
            # Never overwrite a WAL whose contents could not be read.
            self._read_failed = True
            self._dead += 1
            return
        except (ValueError, RecursionError):
            self._dead += 1
            return
        for row in rows:
            try:
                if not isinstance(row, dict) or row.keys() != self._FIELDS:
                    raise ValueError
                uid = row["id"]
                if (not isinstance(uid, str) or not uid or uid in self._entries
                        or not _TOKEN.fullmatch(row["method"])
                        or not isinstance(row["url"], str)
                        or urlsplit(row["url"]).username is not None
                        or type(row["attempts"]) is not int or type(row["max_attempts"]) is not int
                        or not 0 <= row["attempts"] < row["max_attempts"]
                        or not math.isfinite(row["created_ts"])):
                    raise ValueError
                _merge({"Idempotency-Key": row["idempotency_key"]})
                base64.b64decode(row["body_b64"], validate=True)
                row["headers"] = self._public_headers(row["headers"])
                self._entries[uid] = row
            except (ValueError, TypeError, AttributeError, OverflowError):
                self._dead += 1

    def _save(self, entries):
        tmp = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                             dir=self._path.parent) as stream:
                tmp = stream.name
                json.dump(list(entries.values()), stream, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, self._path)
            return True
        except OSError:
            if tmp is not None:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            return False

    def enqueue(self, method, url, *, json_body=None, body=None, headers=None,
                idempotency_key=None, max_attempts=6, on_delivered=None) -> Optional[str]:
        """Return the durable key, or None on invalid input, full queue or WAL failure."""
        if (self._read_failed or self.pending_count >= self._limit
                or type(max_attempts) is not int or not 1 <= max_attempts <= 0xffffffff
                or (on_delivered is not None and not callable(on_delivered))):
            return None
        key = uuid.uuid4().hex if idempotency_key is None else idempotency_key
        prepared = self._client._prepare(method, url, headers=headers, body=body,
                                         json_body=json_body, idempotency_key=key, session=False)
        if isinstance(prepared, int):
            return None
        method, _, merged, _, data = prepared
        uid = uuid.uuid4().hex
        row = dict(id=uid, method=method, url=url, headers=self._public_headers(merged),
                   body_b64=base64.b64encode(data).decode("ascii"), idempotency_key=key,
                   attempts=0, max_attempts=max_attempts, created_ts=time.time())
        if not self._save({**self._entries, uid: row}):
            return None
        self._entries[uid] = row
        if on_delivered is not None:
            self._callbacks[uid] = on_delivered
        self._send(uid)
        return key

    def _send(self, uid):
        def completed(response):
            self._results[uid] = response

        row = self._entries[uid]
        rid = self._client.request(
            row["method"], row["url"], headers=self._public_headers(row["headers"]),
            body=base64.b64decode(row["body_b64"]), critical=True,
            idempotency_key=row["idempotency_key"],
            on_done=completed,
        )
        if rid > 0:
            self._inflight[uid] = (rid, completed)
        elif rid in (MMR_HTTP_ERR_QUEUE_FULL, MMR_HTTP_ERR_RATE_LIMITED,
                     MMR_HTTP_ERR_NOT_AVAILABLE):
            # Local backpressure did not make a delivery attempt.
            self._due[uid] = self._clock() + min(self._base, self._cap)
        else:
            self._results[uid] = _error(0, rid)

    def _commit_results(self):
        if not self._results:
            return
        updated = self._entries.copy()
        finished = []
        retries = {}
        for uid, response in self._results.items():
            row = updated[uid]
            status = response.http_status
            attempts = row["attempts"] + 1
            if (response.ok or (400 <= status < 500 and status not in (401, 408, 429))
                    or attempts >= row["max_attempts"]):
                del updated[uid]
                finished.append((uid, row["idempotency_key"], response))
            else:
                updated[uid] = dict(row, attempts=attempts)
                delay = min(self._cap, self._base * 2.0 ** min(1023, attempts - 1))
                retries[uid] = self._clock() + delay
        # Keep completed responses staged on write failure. Do not resubmit
        # or notify the caller until the new snapshot has committed.
        if not self._save(updated):
            return
        self._entries = updated
        for uid in self._results:
            self._inflight.pop(uid, None)
            self._due.pop(uid, None)
        self._results.clear()
        self._due.update(retries)
        for uid, key, response in finished:
            if not response.ok and response.http_status != 409:
                self._dead += 1
            callback = self._callbacks.pop(uid, None)
            if callback is not None:
                try:
                    callback(key, response)
                except Exception:
                    pass

    def pump(self, max_events: int = 16) -> List[HttpResponse]:
        events = self._client.pump(max_events)
        self._commit_results()
        now = self._clock()
        for uid in list(self._entries):
            if uid in self._results or self._due.get(uid, -math.inf) > now:
                continue
            # IDs may be reused after a match reset. Check callback identity too.
            if uid in self._inflight:
                rid, callback = self._inflight[uid]
                if self._client._callbacks.get(rid) is callback:
                    continue
                del self._inflight[uid]
            self._send(uid)
        return events

    def flush(self, max_wait_ms: int = 1500) -> int:
        self.pump()
        self._client.flush(max_wait_ms)
        self.pump()
        return self.pending_count
