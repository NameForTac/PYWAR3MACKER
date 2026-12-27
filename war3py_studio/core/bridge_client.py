from __future__ import annotations

import json
import math
import queue
import select
import socket
import threading
from typing import Any, Callable, Dict, List, Optional

_MAX_LINE_BYTES = 1024 * 1024  # 1 MiB safety cap per NDJSON line
_MAX_RENDER_PARAMS = 256
_V060_RENDER_RANGES = {
    "csm_shadow_strength": (0.0, 100.0),
    "pbr_strength": (0.0, 100.0),
    "aa_mode": (0.0, 3.0),
    "grass_density": (0.0, 100.0),
    "volumetric_light": (0.0, 100.0),
    "water_reflection": (0.0, 100.0),
}
_V060_RENDER_KEYS = frozenset((*_V060_RENDER_RANGES, "agx_tonemap"))
_V060_TELEMETRY_KEYS = (
    "csm_active",
    "csm_casters",
    "pbr_stage1_ready",
    "aa_mode",
    "grass_instances",
)
_V20_TELEMETRY64_KEYS = (
    "timestamp_ns",
    "frame_id",
    "cpu_time_ns",
    "gpu_time_ns",
    "gpu_memory_bytes",
)
_UINT64_MAX = (1 << 64) - 1


def _reject_nonfinite_json_constant(token: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


class StudioBridgeClient:
    """共享的非阻塞 15679 NDJSON 客户端（连接与收发均在后台线程执行，零阻塞 Qt UI）。"""

    def __init__(self, host: str = "127.0.0.1", port: int = 15679) -> None:
        self.host, self.port = host, int(port)
        self._sock: Optional[socket.socket] = None
        self._wake_r, self._wake_w = socket.socketpair()
        self._wake_r.setblocking(False)
        self._wake_w.setblocking(False)
        self._stop = threading.Event()
        self._out: "queue.Queue[bytes]" = queue.Queue(maxsize=256)
        self._listeners: List[Callable[[Dict[str, Any]], None]] = []
        self._state_listeners: List[Callable[[bool], None]] = []
        self._lock = threading.Lock()
        self._param_lock = threading.Lock()
        self._params: Dict[str, float] = {}
        self._telemetry_lock = threading.Lock()
        self._v060_telemetry: Dict[str, Any] = {}
        self._v20_telemetry64: Dict[str, int] = {}
        self._thread: Optional[threading.Thread] = None
        self._connecting = False
        self._gen = 0
        self._wake_close_requested = False
        self.connected = False

    def _ensure_wake_pair_locked(self) -> None:
        if self._wake_r.fileno() >= 0 and self._wake_w.fileno() >= 0:
            return
        for ws in (self._wake_r, self._wake_w):
            try:
                ws.close()
            except OSError:
                pass
        self._wake_r, self._wake_w = socket.socketpair()
        self._wake_r.setblocking(False)
        self._wake_w.setblocking(False)

    def _close_wake_pair_locked(self) -> None:
        for ws in (self._wake_r, self._wake_w):
            try:
                ws.close()
            except OSError:
                pass

    def add_listener(self, fn: Callable[[Dict[str, Any]], None]) -> None:
        if not callable(fn):
            return
        with self._lock:
            if fn not in self._listeners:
                self._listeners.append(fn)

    def remove_listener(self, fn: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            if fn in self._listeners:
                self._listeners.remove(fn)

    def add_state_listener(self, fn: Callable[[bool], None]) -> None:
        if not callable(fn):
            return
        with self._lock:
            if fn not in self._state_listeners:
                self._state_listeners.append(fn)

    def remove_state_listener(self, fn: Callable[[bool], None]) -> None:
        with self._lock:
            if fn in self._state_listeners:
                self._state_listeners.remove(fn)

    def _clear_out_queue(self) -> None:
        while True:
            try:
                self._out.get_nowait()
            except queue.Empty:
                break

    def connect(self, timeout: float = 0.7) -> bool:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return self.connected
            self._stop.clear()
            self._ensure_wake_pair_locked()
            self._wake_close_requested = False
            self._gen += 1
            my_gen = self._gen
        try:
            sock = socket.create_connection((self.host, self.port), timeout=timeout)
            sock.setblocking(False)
        except OSError:
            self._set_state(False, my_gen)
            return False
        with self._lock:
            if self._stop.is_set() or self._gen != my_gen:
                try:
                    sock.close()
                except OSError:
                    pass
                return False
            self._clear_out_queue()
            self._sock = sock
            self.connected = True
            state_listeners = list(self._state_listeners)
            thread = threading.Thread(target=self._io_loop, args=(my_gen,), daemon=True)
            self._thread = thread
            try:
                thread.start()
            except Exception:
                self._thread = None
                self._sock = None
                self.connected = False
                self._stop.set()
                try:
                    sock.close()
                except OSError:
                    pass
                state_listeners = []
                start_failed = True
            else:
                start_failed = False
        if start_failed:
            self._set_state(False, my_gen)
            return False
        for fn in state_listeners:
            try:
                fn(True)
            except Exception:
                pass
        return True

    def connect_async(
        self,
        timeout: float = 0.5,
        on_fail: Optional[Callable[[str], None]] = None,
    ) -> None:
        with self._lock:
            if self.connected or self._connecting or (self._thread and self._thread.is_alive()):
                return
            self._connecting = True

        def _worker() -> None:
            try:
                ok = self.connect(timeout=timeout)
                if not ok and callable(on_fail):
                    try:
                        on_fail(f"无法连接到 {self.host}:{self.port}")
                    except Exception:
                        pass
            finally:
                with self._lock:
                    self._connecting = False

        threading.Thread(target=_worker, daemon=True).start()

    def close(self) -> None:
        self._stop.set()
        with self._lock:
            self._gen += 1
            self._wake_close_requested = True
            cur_gen = self._gen
            sock, self._sock = self._sock, None
            self._clear_out_queue()
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        try:
            self._wake_w.send(b"w")
        except OSError:
            pass
        self._set_state(False, cur_gen)
        thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=0.2)
        with self._lock:
            if self._thread is thread and thread and not thread.is_alive():
                self._thread = None
            if thread is None or not thread.is_alive():
                self._close_wake_pair_locked()

    disconnect = close

    def send(self, payload: Dict[str, Any]) -> bool:
        with self._lock:
            if not self.connected:
                return False
        try:
            raw = (json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
            if len(raw) > _MAX_LINE_BYTES:
                return False
            self._out.put_nowait(raw)
            try:
                self._wake_w.send(b"w")
            except OSError:
                pass
            return True
        except (queue.Full, TypeError, ValueError, UnicodeError):
            return False

    def send_command(self, cmd: Any, payload: Optional[Dict[str, Any]] = None) -> bool:
        """Send a named command using the same NDJSON transport as ``send``."""
        if isinstance(cmd, dict) and payload is None:
            message = dict(cmd)
        elif isinstance(cmd, str) and cmd and (payload is None or isinstance(payload, dict)):
            message = {"type": cmd}
            if payload:
                message.update(payload)
        else:
            return False
        return self.send(message)

    def send_render_param(self, key: str, value: Any) -> bool:
        if not isinstance(key, str) or not key or len(key) > 64:
            return False
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        try:
            fval = float(value)
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(fval):
            return False
        with self._param_lock:
            if key not in self._params and len(self._params) >= _MAX_RENDER_PARAMS:
                return False
            had_prev = key in self._params
            prev_val = self._params.get(key)
            self._params[key] = fval
        ok = self.send({"type": "render_param_set", "key": key, "value": fval})
        if not ok:
            with self._param_lock:
                if had_prev and prev_val is not None:
                    self._params[key] = prev_val
                else:
                    self._params.pop(key, None)
        return ok

    def send_render_params_batch(self, params: Dict[str, float]) -> bool:
        if not isinstance(params, dict) or not params or len(params) > _MAX_RENDER_PARAMS:
            return False
        clean: Dict[str, float] = {}
        for key, value in params.items():
            if not isinstance(key, str) or not key or len(key) > 64 or isinstance(value, bool) or not isinstance(value, (int, float)):
                return False
            try:
                val = float(value)
            except (TypeError, ValueError, OverflowError):
                return False
            if not math.isfinite(val):
                return False
            clean[key] = val
        with self._param_lock:
            if len(set(self._params) | set(clean)) > _MAX_RENDER_PARAMS:
                return False
            prev_snapshot = {k: self._params[k] for k in clean if k in self._params}
            self._params.update(clean)
        if self.send({"type": "render_param_set_batch", "params": clean}):
            return True
        with self._param_lock:
            for key in clean:
                if key in prev_snapshot:
                    self._params[key] = prev_snapshot[key]
                else:
                    self._params.pop(key, None)
        return False

    def push_v060_render_knobs(self, knobs: dict) -> bool:
        """Validate and push the v0.6.0 live render knob block.

        The payload is additive to the existing NDJSON protocol. Values are
        kept in the same percentage units as the v0.6 preset/config schema.
        """
        if not isinstance(knobs, dict) or not knobs or len(knobs) > len(_V060_RENDER_KEYS):
            return False
        clean: Dict[str, Any] = {}
        for key, value in knobs.items():
            if key not in _V060_RENDER_KEYS:
                return False
            if key == "agx_tonemap":
                if not isinstance(value, bool):
                    return False
                clean[key] = value
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return False
            try:
                numeric = float(value)
            except (TypeError, ValueError, OverflowError):
                return False
            lo, hi = _V060_RENDER_RANGES[key]
            if not math.isfinite(numeric) or not lo <= numeric <= hi:
                return False
            if key == "aa_mode" and not numeric.is_integer():
                return False
            clean[key] = int(numeric) if key == "aa_mode" else numeric

        # Keep the generic cache in sync for callers that inspect current knobs.
        numeric_clean = {key: float(value) for key, value in clean.items()
                         if key != "agx_tonemap"}
        with self._param_lock:
            if len(set(self._params) | set(numeric_clean)) > _MAX_RENDER_PARAMS:
                return False
            previous = {key: self._params[key] for key in numeric_clean if key in self._params}
            self._params.update(numeric_clean)
        payload = {"type": "render_param_set_batch", "version": "0.6.0", "params": clean}
        if self.send(payload):
            return True
        with self._param_lock:
            for key in numeric_clean:
                if key in previous:
                    self._params[key] = previous[key]
                else:
                    self._params.pop(key, None)
        return False

    @staticmethod
    def _safe_v060_bool(value: Any) -> bool:
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on", "active", "ready", "enabled"}
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            try:
                return math.isfinite(float(value)) and float(value) != 0.0
            except (TypeError, ValueError, OverflowError):
                return False
        return False

    @staticmethod
    def _safe_v060_uint(value: Any, maximum: int = 100_000_000) -> int:
        if isinstance(value, bool):
            return int(value)
        try:
            numeric = float(value)
        except (TypeError, ValueError, OverflowError):
            return 0
        if not math.isfinite(numeric) or numeric <= 0.0:
            return 0
        return min(maximum, int(numeric))

    @staticmethod
    def _safe_uint64(value: Any) -> int:
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return max(0, min(_UINT64_MAX, value))
        if isinstance(value, str):
            try:
                return max(0, min(_UINT64_MAX, int(value.strip(), 10)))
            except (TypeError, ValueError, OverflowError):
                pass
        try:
            numeric = float(value)
        except (TypeError, ValueError, OverflowError):
            return 0
        if not math.isfinite(numeric) or numeric <= 0.0:
            return 0
        return max(0, min(_UINT64_MAX, int(numeric)))

    def _parse_v060_telemetry(self, value: Any) -> Dict[str, Any]:
        source = value if isinstance(value, dict) else {}
        return {
            "csm_active": self._safe_v060_bool(source.get("csm_active", False)),
            "csm_casters": self._safe_v060_uint(source.get("csm_casters", 0)),
            "pbr_stage1_ready": self._safe_v060_bool(source.get("pbr_stage1_ready", False)),
            "aa_mode": max(0, min(3, self._safe_v060_uint(source.get("aa_mode", 0), 3))),
            "grass_instances": self._safe_v060_uint(source.get("grass_instances", 0)),
        }

    def _parse_v20_telemetry64(self, value: Any) -> Dict[str, int]:
        source = value if isinstance(value, dict) else {}
        return {
            key: self._safe_uint64(source.get(key, 0)) for key in _V20_TELEMETRY64_KEYS
        }

    def fetch_v20_telemetry64(self) -> Dict[str, int]:
        """Request a v2.0 snapshot and return a bounded unsigned 64-bit shape."""
        self.send({"type": "telemetry_request", "version": "2.0.0"})
        with self._telemetry_lock:
            current = dict(self._v20_telemetry64)
        return self._parse_v20_telemetry64(current)

    def fetch_v060_telemetry(self) -> Dict[str, Any]:
        """Request a v0.6.0 snapshot and return the latest safe snapshot.

        The request is asynchronous. An empty or offline client still returns
        a stable zero-valued shape so UI callers can degrade gracefully.
        """
        self.send({"type": "telemetry_request", "version": "0.6.0"})
        with self._telemetry_lock:
            current = dict(self._v060_telemetry)
        return self._parse_v060_telemetry(current)

    def destroy(self) -> None:
        self.close()
        for ws in (self._wake_r, self._wake_w):
            try:
                ws.close()
            except OSError:
                pass

    def __del__(self) -> None:
        for ws in (getattr(self, "_wake_r", None), getattr(self, "_wake_w", None)):
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass

    def _set_state(self, state: bool, expected_gen: Optional[int] = None) -> None:
        with self._lock:
            if expected_gen is not None and self._gen != expected_gen:
                return
            if self.connected == state:
                return
            self.connected = state
            listeners = list(self._state_listeners)
        for fn in listeners:
            try:
                fn(state)
            except Exception:
                pass

    def _dispatch_msg(self, msg: Dict[str, Any]) -> None:
        telemetry: Any = None
        for field in ("v060_telemetry", "telemetry", "data"):
            candidate = msg.get(field)
            if isinstance(candidate, dict):
                telemetry = candidate
                break
            if isinstance(candidate, str) and candidate.strip():
                try:
                    decoded = json.loads(candidate, parse_constant=_reject_nonfinite_json_constant)
                except (TypeError, ValueError):
                    decoded = None
                if isinstance(decoded, dict):
                    telemetry = decoded
                    break
        if not isinstance(telemetry, dict) and any(
            key in msg for key in (*_V060_TELEMETRY_KEYS, *_V20_TELEMETRY64_KEYS)
        ):
            telemetry = msg
        if isinstance(telemetry, dict):
            with self._telemetry_lock:
                merged = dict(self._v060_telemetry)
                merged.update(telemetry)
                parsed = self._parse_v060_telemetry(merged)
                self._v060_telemetry = parsed
                if any(key in telemetry for key in _V20_TELEMETRY64_KEYS):
                    merged64 = dict(self._v20_telemetry64)
                    merged64.update(telemetry)
                    self._v20_telemetry64 = self._parse_v20_telemetry64(merged64)
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(msg)
            except Exception:
                pass

    def _io_loop(self, my_gen: int) -> None:
        buf = b""
        send_buf = bytearray()
        while not self._stop.is_set():
            with self._lock:
                sock = self._sock if self._gen == my_gen else None
            if sock is None:
                break
            while len(send_buf) < 65536:
                try:
                    send_buf.extend(self._out.get_nowait())
                except queue.Empty:
                    break
            if send_buf:
                try:
                    sent = sock.send(send_buf)
                    if sent <= 0:
                        break
                    del send_buf[:sent]
                except BlockingIOError:
                    pass
                except OSError:
                    break
            try:
                wlist_in = [sock] if (send_buf or not self._out.empty()) else []
                rlist, wlist, _ = select.select([sock, self._wake_r], wlist_in, [], 0.2)
                if self._wake_r in rlist:
                    try:
                        while self._wake_r.recv(4096):
                            pass
                    except (BlockingIOError, OSError):
                        pass
                    rlist.remove(self._wake_r)
                if sock in wlist and send_buf:
                    try:
                        sent = sock.send(send_buf)
                        if sent <= 0:
                            break
                        del send_buf[:sent]
                    except BlockingIOError:
                        pass
                    except OSError:
                        break
                if not rlist:
                    continue
                chunk = sock.recv(8192)
                if not chunk:
                    break
                buf += chunk
                if len(buf) > _MAX_LINE_BYTES and b"\n" not in buf:
                    break
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if len(line) > _MAX_LINE_BYTES:
                        continue
                    try:
                        msg = json.loads(
                            line.decode("utf-8", "replace"),
                            parse_constant=_reject_nonfinite_json_constant,
                        )
                    except Exception:
                        continue
                    if isinstance(msg, dict):
                        self._dispatch_msg(msg)
            except (socket.timeout, BlockingIOError):
                continue
            except (OSError, ValueError):
                break
        with self._lock:
            sock = self._sock if self._gen == my_gen else None
            if sock is not None:
                self._sock = None
            self._clear_out_queue()
            if self._wake_close_requested and self._thread is threading.current_thread():
                self._close_wake_pair_locked()
                self._thread = None
        if sock:
            try:
                sock.close()
            except OSError:
                pass
        self._set_state(False, my_gen)
