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
        self.metrics.setMinimumHeight(116)
        self._last_va_severity: int | None = None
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
        va_level = int(self._num(sample, "va_guard_level", hi=3.0))
        low_2gb_free_mb = self._num(sample, "low_2gb_free_mb", hi=65536.0)
        largest_low_free_mb = self._num(sample, "largest_low_free_mb", hi=65536.0)
        va_vault_active_mb = self._num(sample, "va_vault_active_mb", hi=65536.0)
        arena_high2gb = int(self._num(sample, "arena_high2gb_count", hi=10000000.0))
        arena_active_mb = self._num(sample, "arena_active_mb", hi=65536.0)
        arena_peak_mb = self._num(sample, "arena_peak_mb", hi=65536.0)
        trim_exec = int(self._num(sample, "trim_exec_count", hi=10000000.0))
        gpu_p50 = self._num(sample, "gpu_pass_us_p50", hi=10000000.0)
        gpu_p95 = self._num(sample, "gpu_pass_us_p95", hi=10000000.0)
        evict_cnt = int(self._num(sample, "evict_managed_count", hi=10000000.0))
        spatial_units = int(self._num(sample, "spatial_units", hi=10000000.0))
        stream_bgm_kb = self._num(sample, "stream_bgm_kb", hi=1048576.0)
        replaced_draws = int(self._num(sample, "replaced_shader_draws", hi=10000000.0))
        short_circuited = int(self._num(sample, "short_circuited_draws", hi=10000000.0))
        split_compare_x = self._num(sample, "split_compare_x", hi=1.0)
        cleaned: Dict[str, Any] = {
            "va_mb": va,
            "vram_mb": vram,
            "draw_calls": draw_calls,
            "frame_ms": frame_ms,
            "fps": fps,
            "handles": handles,
            "audio_voices": audio_voices,
        }
        opt_vals = {
            "fpu_drift_count": fpu_drifts,
            "render_mutation_violations": render_mut,
            "va_guard_level": va_level,
            "low_2gb_free_mb": low_2gb_free_mb,
            "largest_low_free_mb": largest_low_free_mb,
            "va_vault_active_mb": va_vault_active_mb,
            "arena_high2gb_count": arena_high2gb,
            "arena_active_mb": arena_active_mb,
            "arena_peak_mb": arena_peak_mb,
            "trim_exec_count": trim_exec,
            "gpu_pass_us_p50": gpu_p50,
            "gpu_pass_us_p95": gpu_p95,
            "evict_managed_count": evict_cnt,
            "spatial_units": spatial_units,
            "stream_bgm_kb": stream_bgm_kb,
            "replaced_shader_draws": replaced_draws,
            "short_circuited_draws": short_circuited,
            "split_compare_x": split_compare_x,
        }
        for k, val in opt_vals.items():
            if k in sample:
                cleaned[k] = val
        for bkey in ("is_laa", "arena_installed", "hdr_rt_active"):
            if bkey in sample:
                cleaned[bkey] = bool(sample[bkey])
        # 64-bit sync checksum MUST stay lossless hex string (never coerced via IEEE-754 float)
        raw_chk = sample.get("sync_checksum_hex")
        if raw_chk is None and "sync_checksum" in sample:
            raw_i = sample.get("sync_checksum")
            if isinstance(raw_i, int) and not isinstance(raw_i, bool):
                raw_chk = f"0x{raw_i & 0xFFFFFFFFFFFFFFFF:016X}"
            elif isinstance(raw_i, str) and raw_i.strip():
                raw_chk = raw_i.strip()
        if raw_chk is not None:
            cleaned["sync_checksum_hex"] = str(raw_chk)[:24]
        for str_key in ("gpu_vendor", "depth_format", "takeover_mode", "va_guard_level_name"):
            if str_key in sample and sample[str_key] is not None:
                cleaned[str_key] = str(sample[str_key])[:32]
        self.history.append(cleaned)
        self.telemetry.emit(cleaned)
        va_limit = 1536.0 if (cleaned.get("is_laa") is False) else 3072.0
        low_2gb_crit = "low_2gb_free_mb" in cleaned and low_2gb_free_mb < 128.0
        severity = 2 if (va > va_limit or render_mut > 0 or va_level >= 2 or low_2gb_crit) else (1 if va_level == 1 else 0)
        if self._last_va_severity != severity:
            self._last_va_severity = severity
            color = "#F87171" if severity == 2 else ("#FBBF24" if severity == 1 else "#E2E8F0")
            self.metrics.setStyleSheet(f"color: {color}")
        line1 = (
            f"VA {va:.1f} MB | VRAM {vram:.1f} MB | DrawCall {draw_calls} "
            f"| {frame_ms:.2f} ms / {fps:.1f} FPS | Handles {handles} "
            f"| Audio {audio_voices}"
        )
        gpu_parts = []
        if "gpu_vendor" in cleaned:
            gpu_parts.append(f"GPU {cleaned['gpu_vendor']}")
        if "depth_format" in cleaned:
            gpu_parts.append(f"Depth {cleaned['depth_format']}")
        if "takeover_mode" in cleaned:
            gpu_parts.append(f"Takeover {cleaned['takeover_mode']}")
        if "gpu_pass_us_p50" in cleaned or "gpu_pass_us_p95" in cleaned:
            gpu_parts.append(f"GPU帧时 P50/P95 {gpu_p50:.0f}/{gpu_p95:.0f}us")
        if "replaced_shader_draws" in cleaned or "short_circuited_draws" in cleaned or "hdr_rt_active" in cleaned:
            hdr_tag = "HDR" if cleaned.get("hdr_rt_active") else "LDR"
            gpu_parts.append(f"PlanB({hdr_tag}) 替换{replaced_draws}/短路{short_circuited}")
        if "evict_managed_count" in cleaned:
            gpu_parts.append(f"Evict {evict_cnt}")
        if "spatial_units" in cleaned:
            gpu_parts.append(f"Spatial {spatial_units}u")
        if "fpu_drift_count" in cleaned or "render_mutation_violations" in cleaned:
            gpu_parts.append(f"FPU漂移 {fpu_drifts} | 渲染越界 {render_mut}")
        if "sync_checksum_hex" in cleaned:
            gpu_parts.append(f"Sync {cleaned['sync_checksum_hex']}")

        mem_parts = []
        if "va_guard_level" in cleaned or "va_guard_level_name" in cleaned:
            lvl_lbl = cleaned.get("va_guard_level_name") or ("NORMAL", "WARN", "HIGH", "CRITICAL")[max(0, min(3, va_level))]
            laa_tag = f" LAA={'ON' if cleaned['is_laa'] else 'OFF'}" if "is_laa" in cleaned else ""
            mem_parts.append(f"VA-Guard L{va_level}({lvl_lbl}){laa_tag}")
        if "low_2gb_free_mb" in cleaned:
            blk = f" (最大块 {largest_low_free_mb:.0f}MB)" if "largest_low_free_mb" in cleaned else ""
            mem_parts.append(f"低2GB空闲 {low_2gb_free_mb:.0f}MB{blk}")
        if "va_vault_active_mb" in cleaned:
            mem_parts.append(f"VaVault {va_vault_active_mb:.1f}MB")
        if "arena_high2gb_count" in cleaned or "arena_active_mb" in cleaned:
            pk = f"/{arena_peak_mb:.1f}MB" if "arena_peak_mb" in cleaned else "MB"
            mem_parts.append(f"高2GB Arena {arena_high2gb} ({arena_active_mb:.1f}{pk})")
        if "stream_bgm_kb" in cleaned:
            mem_parts.append(f"流BGM {stream_bgm_kb:.0f}KB")
        if "trim_exec_count" in cleaned:
            mem_parts.append(f"Trim {trim_exec}")

        lines = [line1]
        if gpu_parts:
            lines.append(" | ".join(gpu_parts))
        if mem_parts:
            lines.append(" | ".join(mem_parts))
        self.metrics.setText("\n".join(lines))
