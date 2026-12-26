from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.bridge_client import StudioBridgeClient
from .render_profiler_panel import QtRenderProfilerPanel


class QtLiveConsoleDialog(QDialog):
    sig_msg = Signal(dict)
    lookdev_config_applied = Signal(dict)
    lookdev_split_compare_changed = Signal(float)

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        port: int = 15679,
        on_parse_tables: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(parent)
        self._port = int(port or 15679)
        self.on_parse_tables = on_parse_tables
        self._closing = False
        self._cleaned = False
        self._reload_busy = False
        self._manual_disconnect = False
        self._connected = False
        self._history: List[str] = []
        self._hist_idx = -1

        self.setWindowTitle(f"实时调试终端 / 热重载面板 (127.0.0.1:{self._port})")
        self.resize(860, 580)
        self.setModal(False)

        self.bridge = StudioBridgeClient(port=self._port)
        self.bridge.add_listener(self._on_bridge_msg)
        self.bridge.add_state_listener(self._state_changed)
        self.sig_msg.connect(self._handle_msg)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._build_ui()

        self._reconn_timer = QTimer(self)
        self._reconn_timer.setInterval(2500)
        self._reconn_timer.timeout.connect(self._auto_reconnect_tick)
        self._reconn_timer.start()
        self._connect_async(True)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)

        console = QWidget()
        lay = QVBoxLayout(console)
        top = QHBoxLayout()
        self.lbl_state = QLabel("未连接")
        btn_conn = QPushButton("连接")
        btn_conn.clicked.connect(self._on_manual_connect)
        btn_disc = QPushButton("断开")
        btn_disc.clicked.connect(self._on_manual_disconnect)
        btn_clr = QPushButton("清空")
        btn_clr.clicked.connect(lambda: self.txt_out.clear())
        top.addWidget(self.lbl_state)
        top.addWidget(btn_conn)
        top.addWidget(btn_disc)
        top.addWidget(btn_clr)
        lay.addLayout(top)

        rr = QHBoxLayout()
        self.cmb_mod = QComboBox()
        self.cmb_mod.addItems(["src.main", "data"])
        btn_rel = QPushButton("热重载模块")
        btn_rel.clicked.connect(self._on_reload_module)
        btn_data = QPushButton("解析并重载配表")
        btn_data.clicked.connect(self._on_reload_data)
        btn_diff = QPushButton("联机异步 Diff 诊断")
        btn_diff.clicked.connect(self._on_open_desync_diff)
        rr.addWidget(self.cmb_mod)
        rr.addWidget(btn_rel)
        rr.addWidget(btn_data)
        rr.addWidget(btn_diff)
        lay.addLayout(rr)

        self.txt_out = QPlainTextEdit()
        self.txt_out.setReadOnly(True)
        self.txt_out.setMaximumBlockCount(4000)
        lay.addWidget(self.txt_out)
        self.ed_cmd = QLineEdit()
        self.ed_cmd.returnPressed.connect(self._on_send_input)
        lay.addWidget(self.ed_cmd)

        self.tabs.addTab(console, "终端与热重载")
        self.profiler_panel = QtRenderProfilerPanel(self.bridge)
        self.profiler_panel.lookdev_config_applied.connect(self._on_lookdev_config_applied)
        self.profiler_panel.lookdev_split_compare_changed.connect(self._on_lookdev_split_compare_changed)
        self.profiler_panel.bridge_status.connect(self._on_profiler_bridge_status)
        self.tabs.addTab(self.profiler_panel, "画质调参与 Profiler")

    def _on_lookdev_config_applied(self, config: Dict[str, Any]) -> None:
        if not self._closing:
            self.lookdev_config_applied.emit(dict(config))

    def _on_lookdev_split_compare_changed(self, value: float) -> None:
        if not self._closing:
            self.lookdev_split_compare_changed.emit(float(value))

    def _on_profiler_bridge_status(self, text: str) -> None:
        if not self._closing:
            self._append("stderr", str(text))

    def get_cfg(self) -> Any:
        return type("Cfg", (), {"theme_palette": {}})()

    def _emit_safe(self, msg: Dict[str, Any]) -> None:
        if self._closing:
            return
        try:
            self.sig_msg.emit(msg)
        except RuntimeError:
            pass

    def _on_bridge_msg(self, msg: Dict[str, Any]) -> None:
        self._emit_safe(msg)

    def _state_changed(self, state: bool) -> None:
        self._emit_safe({"type": "_connected" if state else "_disconnected"})

    def _on_manual_connect(self) -> None:
        self._manual_disconnect = False
        if not self._reconn_timer.isActive():
            self._reconn_timer.start()
        self._connect_async(False)

    def _on_manual_disconnect(self) -> None:
        self._manual_disconnect = True
        self._reconn_timer.stop()
        self.bridge.destroy()

    def _connect_async(self, silent: bool = False) -> None:
        if self._closing or self.bridge.connected:
            return
        on_fail = None if silent else (lambda text: self._emit_safe({"type": "_connect_fail", "text": text}))
        self.bridge.connect_async(timeout=0.5, on_fail=on_fail)

    def _disconnect(self) -> None:
        self.bridge.close()

    def _auto_reconnect_tick(self) -> None:
        if not self._closing and not self._manual_disconnect and not self.bridge.connected:
            self._connect_async(True)

    def _send_json(self, payload: Dict[str, Any]) -> bool:
        if self._closing or not isinstance(payload, dict):
            return False
        try:
            if not bool(getattr(self.bridge, "connected", False)):
                self._append("stderr", "未连接到 War3 实时桥接，命令未下发")
                return False
            return bool(self.bridge.send(payload))
        except Exception as exc:
            self._append("stderr", f"桥接下发失败: {exc}")
            return False

    def send_lookdev_command(self, command: str, payload: Optional[Dict[str, Any]] = None) -> bool:
        """Forward a named LookDev command, degrading to a status message offline."""
        body = dict(payload or {})
        body["type"] = str(command)
        return self._send_json(body)

    _send_lookdev_command = send_lookdev_command

    def _on_send_input(self) -> None:
        code = self.ed_cmd.text().strip()
        if code:
            self._history.append(code)
            self._hist_idx = len(self._history)
            self._send_json({"type": "exec", "code": code})
            self.ed_cmd.clear()

    def _on_reload_module(self) -> None:
        self._send_json({"type": "reload", "module": self.cmb_mod.currentText()})

    def _on_reload_data(self) -> None:
        if self._closing or self._reload_busy:
            return
        self._reload_busy = True
        try:
            if self.on_parse_tables:
                try:
                    self.on_parse_tables()
                except Exception as exc:
                    self._append("stderr", str(exc))
            if not self._closing:
                self._send_json({"type": "reload", "module": "data"})
        finally:
            self._reload_busy = False

    def _on_open_desync_diff(self) -> None:
        from .desync_diff_dialog import QtDesyncDiffDialog

        dlg = QtDesyncDiffDialog(self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dlg.show()

    def _set_connected(self, state: bool) -> None:
        self._connected = state
        self.lbl_state.setText("已连接" if state else "未连接")

    def _append(self, kind: str, text: str) -> None:
        self.txt_out.appendPlainText(f"[{kind}] {text}")

    def _handle_msg(self, msg: Dict[str, Any]) -> None:
        if self._closing:
            return
        typ = msg.get("type", "")
        if typ == "_connected":
            self._set_connected(True)
            self._send_json({"type": "list_modules"})
        elif typ in ("_connect_fail", "_disconnected"):
            self._set_connected(False)
            self._append("stderr", str(msg.get("text", "连接已断开")))
        elif typ == "modules":
            items = msg.get("items", msg.get("modules", []))
            if isinstance(items, list):
                self.cmb_mod.clear()
                self.cmb_mod.addItems([str(x) for x in items])
        elif typ == "profiler_sample":
            self.profiler_panel.update_profiler(msg)
        elif typ == "render_param_ack":
            return
        elif typ == "log":
            self._append(str(msg.get("stream", "stdout")), str(msg.get("text", "")))
        elif typ == "error":
            self._append("stderr", str(msg.get("text", msg)))
        else:
            self._append("stdout", str(msg.get("text") or msg.get("result") or json.dumps(msg, ensure_ascii=False)))

    def _cleanup(self, *_args) -> None:
        if self._cleaned:
            return
        self._cleaned = True
        self._closing = True
        try:
            self._reconn_timer.stop()
        except RuntimeError:
            pass
        try:
            self.profiler_panel.stop_timers()
        except RuntimeError:
            pass
        self.bridge.remove_listener(self._on_bridge_msg)
        self.bridge.remove_state_listener(self._state_changed)
        self.bridge.destroy()

    def done(self, result: int) -> None:
        self._cleanup()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._cleanup()
        super().closeEvent(event)
