from __future__ import annotations

import math
from collections import deque
from typing import Any, Dict

from PySide6.QtCore import QTimer, Signal, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)


class QtRenderProfilerPanel(QWidget):
    telemetry = Signal(dict)
    DEFAULTS = {
        "bloom_intensity": 0.65,
        "bloom_threshold": 0.80,
        "exposure": 1.0,
        "contrast": 1.0,
        "saturation": 1.0,
        "temperature": 0.0,
        "vignette": 0.15,
        "radial_blur": 0.0,
    }
    PRESETS = {
        "标准": DEFAULTS,
        "暗黑史诗": {**DEFAULTS, "exposure": 0.75, "contrast": 1.15, "saturation": 0.80, "vignette": 0.35},
        "霓虹高对比": {**DEFAULTS, "bloom_intensity": 1.60, "contrast": 1.40, "saturation": 1.35},
    }
    # Slider integer ranges (scaled x100 for 0.01 precision; aligned with modern_fx_client.PARAM_RANGES)
    _RANGES = {
        "bloom_intensity": (0, 400),
        "bloom_threshold": (0, 400),
        "exposure": (10, 400),
        "contrast": (20, 300),
        "saturation": (0, 300),
        "temperature": (-100, 100),
        "vignette": (0, 100),
        "radial_blur": (0, 100),
    }

    def __init__(self, bridge: Any = None, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.bridge = bridge
        self.history = deque(maxlen=60)
        self.sliders: Dict[str, QSlider] = {}
        self.values: Dict[str, float] = dict(self.DEFAULTS)
        self._pending: Dict[str, float] = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._flush_params)

        root = QVBoxLayout(self)
        group = QGroupBox("实时画质调参 (15679 节流推送)")
        form = QFormLayout(group)
        for key, (lo, hi) in self._RANGES.items():
            s = QSlider()
            s.setOrientation(Qt.Orientation.Horizontal)
            s.setRange(lo, hi)
            s.setValue(int(round(self.DEFAULTS.get(key, 1.0) * 100.0)))
            s.valueChanged.connect(lambda v, k=key: self._changed(k, v))
            self.sliders[key] = s
            form.addRow(QLabel(key), s)

        row = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.addItems(list(self.PRESETS.keys()))
        self.preset.currentTextChanged.connect(self.apply_preset)
        reset = QPushButton("重置默认")
        reset.clicked.connect(lambda: self.apply_preset("标准", force_send=True))
        row.addWidget(self.preset)
        row.addWidget(reset)

        root.addWidget(group)
        root.addLayout(row)
        self.metrics = QLabel("Profiler 等待数据…")
        self.metrics.setTextFormat(Qt.PlainText)
        self.metrics.setMinimumHeight(90)
        self._last_va_warn: bool | None = None
        root.addWidget(self.metrics)

    def stop_timers(self) -> None:
        self._timer.stop()
        self._pending.clear()

    def _changed(self, key: str, raw: int) -> None:
        value = round(float(raw) / 100.0, 4)
        self.values[key] = value
        self._pending[key] = value
        # True 40ms throttle (25Hz continuous live streaming while dragging)
        if not self._timer.isActive():
            self._timer.start()

    def _flush_params(self) -> None:
        pending, self._pending = self._pending, {}
        if not pending:
            return
        if self.bridge and hasattr(self.bridge, "send_render_params_batch"):
            self.bridge.send_render_params_batch(pending)
        elif self.bridge and hasattr(self.bridge, "send_render_param"):
            for key, value in pending.items():
                self.bridge.send_render_param(key, value)

    def apply_preset(self, name: str, *, force_send: bool = False) -> None:
        preset = self.PRESETS.get(name, self.DEFAULTS)
        if self.preset.currentText() != name and name in self.PRESETS:
            self.preset.blockSignals(True)
            self.preset.setCurrentText(name)
            self.preset.blockSignals(False)
        for key, value in preset.items():
            if key in self.sliders:
                target = int(round(float(value) * 100.0))
                if self.sliders[key].value() != target:
                    self.sliders[key].setValue(target)
                elif force_send:
                    self._changed(key, target)

    @staticmethod
    def _num(sample: Dict[str, Any], key: str, default: float = 0.0, *, lo: float = 0.0, hi: float = 1e9) -> float:
        raw = sample.get(key, default)
        if isinstance(raw, bool):
            return default
        try:
            v = float(raw)
        except (TypeError, ValueError, OverflowError):
            return default
        if not math.isfinite(v):
            return default
        return max(lo, min(hi, v))

    def update_profiler(self, sample: Dict[str, Any]) -> None:
        if not isinstance(sample, dict):
            return
        va = self._num(sample, "va_mb", hi=65536.0)
        vram = self._num(sample, "vram_mb", hi=65536.0)
        frame_ms = self._num(sample, "frame_ms", hi=10000.0)
        fps = self._num(sample, "fps", hi=10000.0)
        draw_calls = int(self._num(sample, "draw_calls", hi=1000000.0))
        handles = int(self._num(sample, "handles", hi=10000000.0))
        audio_voices = int(self._num(sample, "audio_voices", hi=4096.0))
        fpu_drifts = int(self._num(sample, "fpu_drift_count", hi=10000000.0))
        render_mut = int(self._num(sample, "render_mutation_violations", hi=10000000.0))
        cleaned: Dict[str, Any] = {
            "va_mb": va,
            "vram_mb": vram,
            "draw_calls": draw_calls,
            "frame_ms": frame_ms,
            "fps": fps,
            "handles": handles,
            "audio_voices": audio_voices,
        }
        if "fpu_drift_count" in sample:
            cleaned["fpu_drift_count"] = fpu_drifts
        if "render_mutation_violations" in sample:
            cleaned["render_mutation_violations"] = render_mut
        for str_key in ("gpu_vendor", "depth_format", "takeover_mode"):
            if str_key in sample and sample[str_key] is not None:
                cleaned[str_key] = str(sample[str_key])[:32]
        self.history.append(cleaned)
        self.telemetry.emit(cleaned)
        va_warn = va > 3072.0 or render_mut > 0
        if self._last_va_warn is not va_warn:
            self._last_va_warn = va_warn
            color = "#F87171" if va_warn else "#E2E8F0"
            self.metrics.setStyleSheet(f"color: {color}")
        line1 = (
            f"VA {va:.1f} MB | VRAM {vram:.1f} MB | DrawCall {draw_calls} "
            f"| {frame_ms:.2f} ms / {fps:.1f} FPS | Handles {handles} "
            f"| Audio {audio_voices}"
        )
        extras = []
        if "gpu_vendor" in cleaned:
            extras.append(f"GPU {cleaned['gpu_vendor']}")
        if "depth_format" in cleaned:
            extras.append(f"Depth {cleaned['depth_format']}")
        if "takeover_mode" in cleaned:
            extras.append(f"Takeover {cleaned['takeover_mode']}")
        if "fpu_drift_count" in cleaned or "render_mutation_violations" in cleaned:
            extras.append(f"FPU漂移 {fpu_drifts} | 渲染越界 {render_mut}")
        self.metrics.setText(line1 + ("\n" + " | ".join(extras) if extras else ""))
