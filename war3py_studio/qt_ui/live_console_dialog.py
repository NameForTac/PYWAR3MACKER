from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QSlider,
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

        quick = QGroupBox("v0.6.0 \u5feb\u901f\u9065\u6d4b\u4e0e\u6e32\u67d3\u53c2\u6570")
        quick_lay = QVBoxLayout(quick)
        knob_row = QHBoxLayout()
        self._v060_knob_sliders: Dict[str, QSlider] = {}
        self._v060_knob_values: Dict[str, QLabel] = {}
        knob_specs = (
            ("CSM \u9634\u5f71", "csm_shadow_strength"),
            ("PBR \u6750\u8d28", "pbr_strength"),
            ("\u8349\u5730", "grass_density"),
            ("\u4f53\u79ef\u5149", "volumetric_light"),
            ("\u6c34\u9762", "water_reflection"),
        )
        for label_text, key in knob_specs:
            holder = QVBoxLayout()
            holder.addWidget(QLabel(label_text))
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, 100)
            slider.setValue(50)
            slider.setToolTip(f"{label_text} (0-100)")
            value_label = QLabel("50")
            value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            slider.valueChanged.connect(lambda value, k=key: self._on_v060_knob_changed(k, value))
            self._v060_knob_sliders[key] = slider
            self._v060_knob_values[key] = value_label
            holder.addWidget(slider)
            holder.addWidget(value_label)
            knob_row.addLayout(holder)

        aa_holder = QVBoxLayout()
        aa_holder.addWidget(QLabel("AA \u6a21\u5f0f"))
        self._v060_aa_combo = QComboBox()
        self._v060_aa_combo.addItems(["\u5173\u95ed", "FXAA", "SMAA 1x", "SMAA+TAA"])
        self._v060_aa_combo.currentIndexChanged.connect(
            lambda value: self._on_v060_knob_changed("aa_mode", value)
        )
        aa_holder.addWidget(self._v060_aa_combo)
        aa_holder.addStretch(1)
        knob_row.addLayout(aa_holder)

        self._v060_agx_toggle = QCheckBox("AgX")
        self._v060_agx_toggle.setToolTip("AgX \u7535\u5f71\u8272\u8c03\u6620\u5c04")
        self._v060_agx_toggle.toggled.connect(
            lambda value: self._on_v060_knob_changed("agx_tonemap", bool(value))
        )
        knob_row.addWidget(self._v060_agx_toggle)
        quick_lay.addLayout(knob_row)

        telemetry_row = QHBoxLayout()
        self._v060_telemetry_label = QLabel("\u9065\u6d4b\uff1a\u79bb\u7ebf\uff0c\u7b49\u5f85 War3 \u8fde\u63a5")
        self._v060_telemetry_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._v060_telemetry_refresh = QPushButton("\u5237\u65b0\u9065\u6d4b")
        self._v060_telemetry_refresh.clicked.connect(self._request_v060_telemetry)
        telemetry_row.addWidget(self._v060_telemetry_label, 1)
        telemetry_row.addWidget(self._v060_telemetry_refresh)
        quick_lay.addLayout(telemetry_row)
        lay.addWidget(quick)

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

    def _v060_knob_snapshot(self) -> Dict[str, Any]:
        values = {key: slider.value() for key, slider in self._v060_knob_sliders.items()}
        values["aa_mode"] = self._v060_aa_combo.currentIndex()
        values["agx_tonemap"] = self._v060_agx_toggle.isChecked()
        return values

    def _on_v060_knob_changed(self, key: str, value: Any) -> None:
        if key in self._v060_knob_values:
            self._v060_knob_values[key].setText(str(int(value)))
        if self._closing:
            return
        if not self._connected or not bool(getattr(self.bridge, "connected", False)):
            self._v060_telemetry_label.setText("\u9065\u6d4b\uff1a\u79bb\u7ebf\uff0c\u53c2\u6570\u5c06\u5728\u8fde\u63a5\u540e\u63a8\u9001")
            return
        try:
            ok = bool(self.bridge.push_v060_render_knobs(self._v060_knob_snapshot()))
        except Exception as exc:
            ok = False
            self._append("stderr", f"v0.6 \u53c2\u6570\u4e0b\u53d1\u5931\u8d25: {exc}")
        if ok:
            self._v060_telemetry_label.setText("\u9065\u6d4b\uff1av0.6 \u53c2\u6570\u5df2\u63a8\u9001\uff0c\u7b49\u5f85\u56de\u62a5")

    @staticmethod
    def _v060_bool(value: Any) -> bool:
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on", "active", "ready", "enabled"}
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            try:
                return bool(value) and value == value and abs(float(value)) != float("inf")
            except (TypeError, ValueError, OverflowError):
                return False
        return False

    @staticmethod
    def _v060_count(value: Any) -> int:
        try:
            numeric = float(value)
            if numeric != numeric or abs(numeric) == float("inf") or numeric <= 0:
                return 0
            return min(100_000_000, int(numeric))
        except (TypeError, ValueError, OverflowError):
            return 0

    def _update_v060_telemetry(self, sample: Any) -> None:
        if not isinstance(sample, dict):
            return
        nested = sample.get("v060_telemetry")
        data = nested if isinstance(nested, dict) else sample
        aa_mode = max(0, min(3, self._v060_count(data.get("aa_mode", 0))))
        aa_names = ("\u5173\u95ed", "FXAA", "SMAA 1x", "SMAA+TAA")
        summary = (
            f"CSM {'ON' if self._v060_bool(data.get('csm_active')) else 'OFF'} "
            f"({self._v060_count(data.get('csm_casters'))}) | "
            f"PBR {'Ready' if self._v060_bool(data.get('pbr_stage1_ready')) else '\u7b49\u5f85'} | "
            f"AA {aa_names[aa_mode]} | \u8349\u5730 {self._v060_count(data.get('grass_instances'))}"
        )
        mode3 = sample.get("mode3_telemetry", sample.get("v20_telemetry"))
        if not isinstance(mode3, dict):
            for container_key in ("payload", "telemetry", "data"):
                container = sample.get(container_key)
                if isinstance(container, dict):
                    candidate = container.get("mode3_telemetry", container.get("v20_telemetry", container))
                    if isinstance(candidate, dict):
                        mode3 = candidate
                        break
        if not isinstance(mode3, dict):
            mode3 = data if any(
                key in data
                for key in (
                    "bypass_mode",
                    "logic_state_writes",
                    "shm_frames_published",
                    "simulation_mutation",
                    "badge",
                )
            ) else None
        if isinstance(mode3, dict):
            badge = str(mode3.get("badge") or mode3.get("bypass_mode") or "Mode 3")
            writes = self._v060_count(mode3.get("logic_state_writes"))
            frames = self._v060_count(mode3.get("shm_frames_published"))
            mutated = self._v060_bool(mode3.get("simulation_mutation"))
            mutation_text = "\u662f" if mutated else "\u5426"
            summary += f" | Mode 3 {badge} | \u5199\u5165 {writes} | SHM \u5e27 {frames} | \u4eff\u771f\u53d8\u66f4 {mutation_text}"
        self._v060_telemetry_label.setText(summary)

    def _request_v060_telemetry(self) -> None:
        if self._closing:
            return
        if not self._connected or not bool(getattr(self.bridge, "connected", False)):
            self._v060_telemetry_label.setText("\u9065\u6d4b\uff1a\u79bb\u7ebf\uff0c\u5f53\u524d\u65e0\u6cd5\u8bfb\u53d6")
            return
        try:
            self._update_v060_telemetry(self.bridge.fetch_v060_telemetry())
        except Exception as exc:
            self._v060_telemetry_label.setText("\u9065\u6d4b\uff1a\u8bfb\u53d6\u5931\u8d25")
            self._append("stderr", f"v0.6 \u9065\u6d4b\u8bfb\u53d6\u5931\u8d25: {exc}")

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
        if not state and hasattr(self, "_v060_telemetry_label"):
            self._v060_telemetry_label.setText("\u9065\u6d4b\uff1a\u79bb\u7ebf\uff0c\u7b49\u5f85 War3 \u8fde\u63a5")
        self.lbl_state.setText("已连接" if state else "未连接")

    def _append(self, kind: str, text: str) -> None:
        rendered = str(text)
        if len(rendered) > 8192:
            rendered = rendered[:8192] + "\n... [truncated]"
        self.txt_out.appendPlainText(f"[{kind}] {rendered}")

    def _handle_msg(self, msg: Dict[str, Any]) -> None:
        if self._closing or not isinstance(msg, dict):
            return
        typ = msg.get("type", "")
        if typ == "_connected":
            self._set_connected(True)
            self._send_json({"type": "list_modules"})
            self._request_v060_telemetry()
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
            self._update_v060_telemetry(msg)
        elif typ in ("v060_telemetry", "v20_telemetry", "mode3_telemetry", "telemetry", "telemetry_sample"):
            self._update_v060_telemetry(msg)
        elif typ == "render_param_ack":
            return
        elif typ == "log":
            self._append(str(msg.get("stream", "stdout")), str(msg.get("text", "")))
        elif typ == "error":
            self._append("stderr", str(msg.get("text", msg)))
        else:
            text = msg.get("text") or msg.get("result")
            if text is None:
                try:
                    text = json.dumps(msg, ensure_ascii=False, default=str)
                except (TypeError, ValueError, OverflowError):
                    text = repr(msg)
            self._append("stdout", str(text))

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
