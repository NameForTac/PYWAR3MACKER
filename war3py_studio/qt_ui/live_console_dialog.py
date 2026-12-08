"""Qt6 原生魔兽 Python 实时调试终端与模块热重载面板（直连 studio_bridge 127.0.0.1:15679）。"""

from __future__ import annotations

import json
import socket
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .theme import get_app_qicon


class QtLiveConsoleDialog(QDialog):
    sig_msg = Signal(dict)

    def __init__(
        self,
        parent: Optional[QWidget],
        port: int = 15679,
        on_parse_tables: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(parent)
        self._port = int(port or 15679)
        self.on_parse_tables = on_parse_tables
        self._sock: Optional[socket.socket] = None
        self._connected = False
        self._connecting = False
        self._closing = False
        self._history: List[str] = []
        self._hist_idx = -1

        self.setWindowTitle(f"实时调试终端 / 热重载面板 (127.0.0.1:{self._port})")
        self.setWindowIcon(get_app_qicon())
        self.resize(860, 580)
        self.setModal(False)

        self.sig_msg.connect(self._handle_msg)
        self._build_ui()

        self._reconn_timer = QTimer(self)
        self._reconn_timer.setInterval(2500)
        self._reconn_timer.timeout.connect(self._auto_reconnect_tick)
        self._reconn_timer.start()
        self._connect_async(silent=True)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        # 顶部连接栏
        top = QFrame()
        top.setObjectName("Card")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(10, 7, 10, 7)
        tl.setSpacing(8)

        self.lbl_state = QLabel(f"● 未连接 (127.0.0.1:{self._port})")
        self.lbl_state.setStyleSheet("color:#F59E0B; font-weight:700;")
        btn_conn = QPushButton("🔌 连接 / 重连")
        btn_conn.setProperty("accent", "primary")
        btn_conn.clicked.connect(lambda: self._connect_async(silent=False))
        btn_disc = QPushButton("断开")
        btn_disc.clicked.connect(self._disconnect)
        btn_clr = QPushButton("清空输出")
        btn_clr.clicked.connect(lambda: self.txt_out.clear())

        tl.addWidget(self.lbl_state, 1)
        tl.addWidget(btn_conn)
        tl.addWidget(btn_disc)
        tl.addWidget(btn_clr)
        root.addWidget(top)

        # 热重载快捷栏
        rl_bar = QFrame()
        rl_bar.setObjectName("Card")
        rl = QHBoxLayout(rl_bar)
        rl.setContentsMargins(10, 7, 10, 7)
        rl.setSpacing(6)

        rl.addWidget(QLabel("模块:"))
        self.cmb_mod = QComboBox()
        self.cmb_mod.setEditable(True)
        self.cmb_mod.setMinimumWidth(220)
        self.cmb_mod.addItems(["src.main", "data"])
        b_reload = QPushButton("⚡ 热重载模块")
        b_reload.setProperty("accent", "green")
        b_reload.clicked.connect(self._on_reload_module)
        b_rdata = QPushButton("📊 解析并重载配表")
        b_rdata.setProperty("accent", "amber")
        b_rdata.clicked.connect(self._on_reload_data)
        b_list = QPushButton("刷新模块列表")
        b_list.clicked.connect(lambda: self._send_json({"type": "list_modules"}))

        rl.addWidget(self.cmb_mod, 1)
        rl.addWidget(b_reload)
        rl.addWidget(b_rdata)
        rl.addWidget(b_list)
        root.addWidget(rl_bar)

        # 输出区
        self.txt_out = QPlainTextEdit()
        self.txt_out.setReadOnly(True)
        self.txt_out.setMaximumBlockCount(4000)
        self.txt_out.setFont(QFont("Consolas", 10))
        root.addWidget(self.txt_out, 1)

        # 代码执行输入栏
        in_row = QHBoxLayout()
        self.ed_cmd = QLineEdit()
        self.ed_cmd.setFont(QFont("Consolas", 10))
        self.ed_cmd.setPlaceholderText("输入 Python 表达式或代码（回车执行）...")
        self.ed_cmd.returnPressed.connect(self._on_send_input)
        btn_run = QPushButton("▶ 执行")
        btn_run.setProperty("accent", "primary")
        btn_run.clicked.connect(self._on_send_input)
        in_row.addWidget(self.ed_cmd, 1)
        in_row.addWidget(btn_run)
        root.addLayout(in_row)

    def _append(self, kind: str, text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        col_map = {
            "stdout": "#E2E8F0",
            "stderr": "#F87171",
            "cmd": "#60A5FA",
            "sys": "#34D399",
        }
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(col_map.get(kind, "#E2E8F0")))
        cur = self.txt_out.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        cur.insertText(f"[{ts}] {text}\n", fmt)
        self.txt_out.setTextCursor(cur)
        self.txt_out.ensureCursorVisible()

    def _set_connected(self, ok: bool) -> None:
        self._connected = ok
        if ok:
            self.lbl_state.setText(f"● 已连接到魔兽 (127.0.0.1:{self._port})")
            self.lbl_state.setStyleSheet("color:#10B981; font-weight:700;")
        else:
            self.lbl_state.setText(f"● 等待魔兽连接 (127.0.0.1:{self._port})")
            self.lbl_state.setStyleSheet("color:#F59E0B; font-weight:700;")

    def _auto_reconnect_tick(self) -> None:
        if not self._closing and not self._connected and not self._connecting:
            self._connect_async(silent=True)

    def _connect_async(self, silent: bool = False) -> None:
        if self._connected or self._connecting:
            return
        self._connecting = True

        def worker() -> None:
            try:
                s = socket.create_connection(("127.0.0.1", self._port), timeout=0.7)
                s.settimeout(None)
                self._sock = s
                self._connecting = False
                self.sig_msg.emit({"type": "_connected"})
                buf = b""
                while not self._closing:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        raw_line, buf = buf.split(b"\n", 1)
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        try:
                            self.sig_msg.emit(json.loads(line))
                        except Exception:
                            self.sig_msg.emit({"type": "log", "stream": "stdout", "text": line})
            except Exception as exc:
                if not silent:
                    self.sig_msg.emit({"type": "_connect_fail", "text": str(exc)})
            finally:
                self._connecting = False
                self.sig_msg.emit({"type": "_disconnected"})

        threading.Thread(target=worker, daemon=True).start()

    def _disconnect(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        self._set_connected(False)

    def _send_json(self, payload: Dict[str, Any]) -> bool:
        if not self._connected or self._sock is None:
            self._append("stderr", "尚未连接到魔兽（请先启动魔兽进图，系统会自动重连）。")
            return False
        try:
            self._sock.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
            return True
        except Exception as exc:
            self._append("stderr", f"发送失败: {exc}")
            self._disconnect()
            return False

    def _on_send_input(self) -> None:
        code = self.ed_cmd.text().strip()
        if not code:
            return
        self._history.append(code)
        self._hist_idx = len(self._history)
        self.ed_cmd.clear()
        self._append("cmd", f">>> {code}")
        self._send_json({"type": "exec", "code": code})

    def _on_reload_module(self) -> None:
        mod = self.cmb_mod.currentText().strip()
        if mod:
            self._append("cmd", f"[热重载] {mod}")
            self._send_json({"type": "reload", "module": mod})

    def _on_reload_data(self) -> None:
        if self.on_parse_tables:
            self.on_parse_tables()
        self._append("cmd", "[热重载] data (重新读取配表 JSON)")
        self._send_json({"type": "reload", "module": "data"})

    def _handle_msg(self, msg: Dict[str, Any]) -> None:
        mtype = msg.get("type", "")
        if mtype == "_connected":
            self._set_connected(True)
            self._append("sys", "已成功连接到魔兽 Python 实时调试桥！")
            self._send_json({"type": "list_modules"})
        elif mtype == "_connect_fail":
            self._set_connected(False)
            self._append("stderr", f"连接失败: {msg.get('text', '')}")
        elif mtype == "_disconnected":
            if self._connected:
                self._set_connected(False)
                self._append("sys", "连接已断开，等待重新连接...")
        elif mtype == "modules":
            mods = msg.get("modules", [])
            if isinstance(mods, list) and mods:
                cur = self.cmb_mod.currentText()
                self.cmb_mod.clear()
                self.cmb_mod.addItems([str(m) for m in mods])
                if cur:
                    self.cmb_mod.setCurrentText(cur)
        elif mtype == "log":
            self._append(str(msg.get("stream", "stdout")), str(msg.get("text", "")))
        elif mtype == "error":
            self._append("stderr", str(msg.get("text", msg)))
        else:
            txt = msg.get("text") or msg.get("result") or json.dumps(msg, ensure_ascii=False)
            self._append("stdout", str(txt))

    def closeEvent(self, e) -> None:
        self._closing = True
        self._reconn_timer.stop()
        self._disconnect()
        super().closeEvent(e)
