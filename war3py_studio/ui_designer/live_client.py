# -*- coding: utf-8 -*-
"""
ui_designer/live_client.py — 15679 端口局内 UI 实时联调 TCP 客户端

后台守护线程维持与运行中魔兽 `studio_bridge (127.0.0.1:15679)` 的非阻塞连接，
永远不阻塞 Qt 主线程；支持推送 `ui_live_update`、`ui_live_remove` 与心跳状态回调。
"""
from __future__ import annotations

import json
import queue
import socket
import threading
from typing import Any, Callable, Dict, Optional

DEFAULT_BRIDGE_HOST = "127.0.0.1"
DEFAULT_BRIDGE_PORT = 15679


class UILiveBridgeClient:
    """非阻塞 15679 TCP 客户端，用于 UI 设计器向局内魔兽推送实时布局更新。"""

    def __init__(
        self,
        host: str = DEFAULT_BRIDGE_HOST,
        port: int = DEFAULT_BRIDGE_PORT,
        *,
        on_status: Optional[Callable[[bool, str], None]] = None,
        on_ack: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.host = host
        self.port = int(port)
        self._on_status = on_status
        self._on_ack = on_ack
        self._connected = False
        self._stop = threading.Event()
        self._send_q: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue()
        self._sock: Optional[socket.socket] = None
        self._recv_buf: str = ""
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None

    @property
    def is_connected(self) -> bool:
        return self._connected

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._worker_loop, name="War3UILiveBridge", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._send_q.put_nowait(None)
        except Exception:
            pass
        self._close_sock()
        self._set_status(False, "未连接")

    def push_layout(self, layout_id: str, doc: Dict[str, Any], data: Optional[Dict[str, Any]] = None) -> None:
        """将当前布局入队发送（若队列已有未发出的同类更新则合并覆盖，避免积压）。"""
        self.start()
        payload: Dict[str, Any] = {
            "type": "ui_live_update",
            "layout_id": str(layout_id),
            "doc": doc,
        }
        if isinstance(data, dict) and data:
            payload["data"] = data
        # 丢弃队列中积压的旧 ui_live_update，只保留最新一帧
        kept = []
        while True:
            try:
                item = self._send_q.get_nowait()
                if item is None or item.get("type") != "ui_live_update":
                    kept.append(item)
            except queue.Empty:
                break
        for it in kept:
            self._send_q.put_nowait(it)
        self._send_q.put_nowait(payload)

    def remove_preview(self, layout_id: str = "") -> None:
        self.start()
        self._send_q.put_nowait({"type": "ui_live_remove", "layout_id": str(layout_id)})

    def pull_game_data(self) -> None:
        """向运行中的魔兽请求抓取本地玩家与主力英雄实时数据。"""
        self.start()
        self._send_q.put_nowait({"type": "ui_pull_game_data"})

    def pull_live_scene(self) -> None:
        """向运行中的魔兽请求抓取当前 imgui_overlay._windows 全部实时界面。"""
        self.start()
        self._send_q.put_nowait({"type": "ui_pull_live_scene"})

    def ping(self) -> None:
        self.start()
        self._send_q.put_nowait({"type": "ping"})

    def _set_status(self, connected: bool, msg: str) -> None:
        changed = connected != self._connected
        self._connected = connected
        if self._on_status is not None and (changed or msg):
            try:
                self._on_status(connected, msg)
            except Exception:
                pass

    def _close_sock(self) -> None:
        with self._lock:
            s = self._sock
            self._sock = None
            self._recv_buf = ""
        if s is not None:
            try:
                s.close()
            except Exception:
                pass

    def _ensure_connected(self) -> Optional[socket.socket]:
        with self._lock:
            if self._sock is not None:
                return self._sock
        try:
            s = socket.create_connection((self.host, self.port), timeout=0.6)
            s.settimeout(0.35)
            with self._lock:
                self._sock = s
            self._set_status(True, f"已连接 {self.port}")
            return s
        except OSError:
            self._set_status(False, f"未检测到运行中的魔兽 ({self.port})")
            return None

    def _drain_acks(self, sock: socket.socket) -> None:
        try:
            for _ in range(16):
                raw = sock.recv(65536)
                if not raw:
                    self._close_sock()
                    self._set_status(False, "魔兽连接已断开")
                    return
                self._recv_buf += raw.decode("utf-8", errors="ignore")
                while "\n" in self._recv_buf:
                    line, self._recv_buf = self._recv_buf.split("\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if isinstance(obj, dict) and self._on_ack is not None:
                        self._on_ack(obj)
                if len(raw) < 65536 and not self._recv_buf:
                    break
        except socket.timeout:
            return
        except OSError:
            self._close_sock()
            self._set_status(False, "魔兽连接已断开")

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            try:
                msg = self._send_q.get(timeout=0.35)
            except queue.Empty:
                with self._lock:
                    s = self._sock
                if s is not None:
                    self._drain_acks(s)
                continue
            if msg is None or self._stop.is_set():
                break
            sock = self._ensure_connected()
            if sock is None:
                continue
            try:
                line = (json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
                sock.sendall(line)
                self._drain_acks(sock)
            except OSError:
                self._close_sock()
                self._set_status(False, f"推送失败（请先 F5 启动魔兽）")
