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
    # Slider integer ranges (scaled x100 for 0.01 precision)
    _RANGES = {
        "bloom_intensity": (0, 300),
        "bloom_threshold": (0, 300),
        "exposure": (10, 300),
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
    def _num(sample: Dict[str, Any], key: str, default: float = 0.0) -> float:
        raw = sample.get(key, default)
        if isinstance(raw, bool):
            return default
        try:
            v = float(raw)
        except (TypeError, ValueError, OverflowError):
            return default
        return v if math.isfinite(v) else default

    def update_profiler(self, sample: Dict[str, Any]) -> None:
        if not isinstance(sample, dict):
            return
        va = self._num(sample, "va_mb")
        vram = self._num(sample, "vram_mb")
        frame_ms = self._num(sample, "frame_ms")
        fps = self._num(sample, "fps")
        draw_calls = int(self._num(sample, "draw_calls"))
        handles = int(self._num(sample, "handles"))
        audio_voices = int(self._num(sample, "audio_voices"))
        cleaned = {
            "va_mb": va,
            "vram_mb": vram,
            "draw_calls": draw_calls,
            "frame_ms": frame_ms,
            "fps": fps,
            "handles": handles,
            "audio_voices": audio_voices,
        }
        self.history.append(cleaned)
        self.telemetry.emit(cleaned)
        color = "#F87171" if va > 3072.0 else "#E2E8F0"
        self.metrics.setStyleSheet(f"color: {color}")
        self.metrics.setText(
            f"VA {va:.1f} MB | VRAM {vram:.1f} MB | DrawCall {draw_calls} "
            f"| {frame_ms:.2f} ms / {fps:.1f} FPS | Handles {handles} "
            f"| Audio {audio_voices}"
        )
