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

    disconnect = close

    def send(self, payload: Dict[str, Any]) -> bool:
        with self._lock:
            if not self.connected:
                return False
        try:
            raw = (json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
            self._out.put_nowait(raw)
            try:
                self._wake_w.send(b"w")
            except OSError:
                pass
            return True
        except (queue.Full, TypeError, ValueError):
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
            if not send_buf and not self._out.empty():
                continue
            try:
                wlist_in = [sock] if send_buf else []
                rlist, wlist, _ = select.select([sock, self._wake_r], wlist_in, [])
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
