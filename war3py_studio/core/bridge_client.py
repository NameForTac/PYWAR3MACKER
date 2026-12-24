from __future__ import annotations

import json
import math
import queue
import select
import socket
import threading
from typing import Any, Callable, Dict, List, Optional

_MAX_LINE_BYTES = 1024 * 1024  # 1 MiB safety cap per NDJSON line
_MAX_RENDER_PARAMS = 128


class StudioBridgeClient:
    """共享的非阻塞 15679 NDJSON 客户端（连接与收发均在后台线程执行，零阻塞 Qt UI）。"""

    def __init__(self, host: str = "127.0.0.1", port: int = 15679) -> None:
        self.host, self.port = host, int(port)
        self._sock: Optional[socket.socket] = None
        self._stop = threading.Event()
        self._out: "queue.Queue[bytes]" = queue.Queue(maxsize=256)
        self._listeners: List[Callable[[Dict[str, Any]], None]] = []
        self._state_listeners: List[Callable[[bool], None]] = []
        self._lock = threading.Lock()
        self._param_lock = threading.Lock()
        self._params: Dict[str, float] = {}
        self._thread: Optional[threading.Thread] = None
        self._connecting = False
        self._gen = 0
        self.connected = False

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
            self._gen += 1
            my_gen = self._gen
        try:
            sock = socket.create_connection((self.host, self.port), timeout=timeout)
            sock.settimeout(0.05)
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
            self._thread = threading.Thread(target=self._io_loop, args=(my_gen,), daemon=True)
            self._thread.start()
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
        self._set_state(False, cur_gen)

    disconnect = close

    def send(self, payload: Dict[str, Any]) -> bool:
        if not self.connected:
            return False
        try:
            raw = (json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
            self._out.put_nowait(raw)
            return True
        except (queue.Full, TypeError, ValueError):
            return False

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
            self._params[key] = fval
        return self.send({"type": "render_param_set", "key": key, "value": fval})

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
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(msg)
            except Exception:
                pass

    def _io_loop(self, my_gen: int) -> None:
        buf = b""
        while not self._stop.is_set():
            with self._lock:
                sock = self._sock if self._gen == my_gen else None
            if sock is None:
                break
            try:
                while True:
                    raw = self._out.get_nowait()
                    sock.sendall(raw)
            except queue.Empty:
                pass
            except OSError:
                break
            try:
                rlist, _, _ = select.select([sock], [], [], 0.025)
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
                        msg = json.loads(line.decode("utf-8", "replace"))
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
        if sock:
            try:
                sock.close()
            except OSError:
                pass
        self._set_state(False, my_gen)
