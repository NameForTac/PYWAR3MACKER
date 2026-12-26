from __future__ import annotations

import math
from collections import deque
from typing import Any, Dict

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class QtRenderTelemetryCharts(QWidget):
    """Compact, allocation-bounded render telemetry canvas."""

    MAX_SAMPLES = 120
    V060_AA_MODES = ("Off", "FXAA", "SMAA 1x", "SMAA+TAA")
    V060_BUDGET_TARGET_MS = 3.5
    V060_BUDGET_RESOLUTION = "1600×900"
    _CYAN = QColor("#22D3EE")
    _AMBER = QColor("#F59E0B")
    _MUTED = QColor("#94A3B8")
    _TEXT = QColor("#E2E8F0")
    _PANEL = QColor("#111827")
    _GRID = QColor(148, 163, 184, 42)
    _GREEN = QColor("#22C55E")
    _YELLOW = QColor("#EAB308")
    _ORANGE = QColor("#F97316")
    _RED = QColor("#EF4444")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.history: deque[Dict[str, Any]] = deque(maxlen=self.MAX_SAMPLES)
        self.setMinimumHeight(340)
        self.setMinimumWidth(640)

    @staticmethod
    def _number(value: Any, default: float = 0.0) -> float:
        if isinstance(value, bool):
            return default
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return default
        if not math.isfinite(number) or number < 0.0:
            return default
        return number

    @classmethod
    def _first_number(cls, sample: Dict[str, Any], keys: tuple[str, ...], default: float = 0.0) -> float:
        for key in keys:
            if key in sample:
                return cls._number(sample.get(key), default)
        return default

    @staticmethod
    def _boolean(sample: Dict[str, Any], *keys: str) -> bool:
        for key in keys:
            if key in sample:
                value = sample.get(key)
                if isinstance(value, str):
                    return value.strip().lower() in {"1", "true", "yes", "on", "active", "enabled"}
                if isinstance(value, (int, float)):
                    return math.isfinite(float(value)) and value != 0
                return bool(value)
        return False

    @classmethod
    def _level(cls, sample: Dict[str, Any]) -> int:
        raw = sample.get("va_guard_level", sample.get("va_guard_pressure_level", 0))
        try:
            level = int(float(raw))
        except (TypeError, ValueError, OverflowError):
            level = 0
        return max(0, min(3, level))

    @classmethod
    def _aa_mode(cls, value: Any) -> str:
        mode = str(value).strip() if value is not None else "Off"
        return mode if mode in cls.V060_AA_MODES else "Off"

    @classmethod
    def _resolution(cls, value: Any) -> str:
        raw = str(value).strip() if value is not None else cls.V060_BUDGET_RESOLUTION
        parts = raw.lower().replace("×", "x").split("x")
        if len(parts) == 2 and all(part.isdigit() for part in parts):
            width, height = (int(part) for part in parts)
            if 1 <= width <= 16384 and 1 <= height <= 16384:
                return f"{width}×{height}"
        return cls.V060_BUDGET_RESOLUTION

    def push_sample(self, sample: Dict[str, Any]) -> None:
        if not isinstance(sample, dict):
            return
        depth_format = str(sample.get("depth_format", "")).upper()
        hdr_format = str(sample.get("hdr_format", sample.get("render_target_format", ""))).upper()
        level = self._level(sample)
        reduction_keys = (
            "stateguard_reduction_pct",
            "state_guard_reduction_pct",
            "stateguard_reduction_percent",
            "state_guard_reduction_percent",
            "stateguard_reduction",
            "state_guard_reduction",
        )
        reduction = self._first_number(
            sample,
            reduction_keys,
        )
        has_percent_field = any(key in sample for key in reduction_keys[:4])
        if not has_percent_field and ("stateguard_reduction" in sample or "state_guard_reduction" in sample):
            reduction = reduction * 100.0 if reduction <= 1.0 else reduction
        frame_ms = self._number(sample.get("frame_ms"))
        fps = self._number(sample.get("fps"))
        budget_target_ms = self._number(sample.get("budget_target_ms"), self.V060_BUDGET_TARGET_MS)
        if budget_target_ms <= 0.0:
            budget_target_ms = self.V060_BUDGET_TARGET_MS
        normalized = {
            "frame_ms": frame_ms,
            "fps": fps,
            "gpu_pass_us_p50": self._number(sample.get("gpu_pass_us_p50")),
            "gpu_pass_us_p95": self._number(sample.get("gpu_pass_us_p95")),
            "active_particles": self._first_number(sample, ("active_particles", "vfx_active_particles", "vfx_active_count")),
            "ribbons": self._first_number(sample, ("ribbons", "vfx_ribbons", "vfx_ribbon_count")),
            "beams": self._first_number(sample, ("beams", "vfx_beams", "vfx_beam_count")),
            "rings": self._first_number(sample, ("rings", "vfx_rings", "vfx_ring_count")),
            "vram_mb": self._first_number(sample, ("vram_mb", "gpu_memory_mb", "vram_used_mb")),
            "cpu_mb": self._first_number(sample, ("cpu_mb", "cpu_memory_mb", "process_cpu_mb", "ram_mb")),
            "hdr_fp16": self._boolean(sample, "hdr_fp16", "hdr_rt_active") or hdr_format == "A16B16G16R16F",
            "depth_capture_active": self._boolean(sample, "depth_capture_active", "depth_real") or depth_format == "INTZ",
            "stateguard_reduction_pct": min(100.0, reduction),
            "va_guard_level": level,
            "csm_casters_drawn": int(self._first_number(sample, ("csm_casters_drawn",))),
            "csm_shadow_res": int(self._first_number(sample, ("csm_shadow_res",))),
            "pbr_cache_hits": int(self._first_number(sample, ("pbr_cache_hits",))),
            "pbr_synthesized_total": int(self._first_number(sample, ("pbr_synthesized_total",))),
            "pbr_gpu_kb": self._first_number(sample, ("pbr_gpu_kb",)),
            "aa_mode": self._aa_mode(sample.get("aa_mode", "Off")),
            "taa_history_valid": self._boolean(sample, "taa_history_valid"),
            "grass_instances": int(self._first_number(sample, ("grass_instances",))),
            "grass_draw_calls": int(self._first_number(sample, ("grass_draw_calls",))),
            "budget_target_ms": budget_target_ms,
            "budget_resolution": self._resolution(sample.get("budget_resolution", self.V060_BUDGET_RESOLUTION)),
            "budget_within_target": frame_ms > 0.0 and frame_ms <= budget_target_ms,
            "budget_headroom_fps": max(0.0, fps - 144.0),
            "budget_headroom_fps_60": max(0.0, fps - 60.0),
            "budget_headroom_fps_144": max(0.0, fps - 144.0),
        }
        self.history.append(normalized)
        self.update()

    def clear(self) -> None:
        self.history.clear()
        self.update()

    def sample_count(self) -> int:
        return len(self.history)

    def latest_summary(self) -> Dict[str, Any]:
        if not self.history:
            return {
                "sample_count": 0,
                "gpu_pass_us_p50": 0.0,
                "gpu_pass_us_p95": 0.0,
                "gpu_pass_ms_p50": 0.0,
                "gpu_pass_ms_p95": 0.0,
                "gpu_pass_unit": "us",
                "active_particles": 0.0,
                "ribbons": 0.0,
                "beams": 0.0,
                "rings": 0.0,
                "vram_mb": 0.0,
                "cpu_mb": 0.0,
                "hdr_fp16": False,
                "depth_capture_active": False,
                "stateguard_reduction_pct": 0.0,
                "va_guard_level": 0,
                "frame_ms": 0.0,
                "fps": 0.0,
                "csm_casters_drawn": 0,
                "csm_shadow_res": 0,
                "pbr_cache_hits": 0,
                "pbr_synthesized_total": 0,
                "pbr_gpu_kb": 0.0,
                "aa_mode": "Off",
                "taa_history_valid": False,
                "grass_instances": 0,
                "grass_draw_calls": 0,
                "budget_target_ms": self.V060_BUDGET_TARGET_MS,
                "budget_resolution": self.V060_BUDGET_RESOLUTION,
                "budget_within_target": False,
                "budget_headroom_fps": 0.0,
                "budget_headroom_fps_60": 0.0,
                "budget_headroom_fps_144": 0.0,
            }
        summary = dict(self.history[-1])
        summary["sample_count"] = len(self.history)
        use_ms = max(summary["gpu_pass_us_p50"], summary["gpu_pass_us_p95"]) >= 1000.0
        summary["gpu_pass_unit"] = "ms" if use_ms else "us"
        summary["gpu_pass_ms_p50"] = summary["gpu_pass_us_p50"] / 1000.0
        summary["gpu_pass_ms_p95"] = summary["gpu_pass_us_p95"] / 1000.0
        return summary

    @staticmethod
    def _scaled_latency(value_us: float, maximum_us: float) -> float:
        return max(0.0, min(1.0, value_us / maximum_us if maximum_us > 0.0 else 0.0))

    def _draw_text(self, painter: QPainter, x: float, y: float, text: str, color: QColor | None = None) -> None:
        painter.setPen(color or self._TEXT)
        painter.drawText(int(x), int(y), text)

    def _draw_badge(self, painter: QPainter, x: float, y: float, label: str, enabled: bool, color: QColor) -> float:
        width = max(86, len(label) * 7 + 20)
        painter.setPen(QPen(color if enabled else self._MUTED, 1))
        painter.setBrush(QColor(color.red(), color.green(), color.blue(), 48 if enabled else 18))
        painter.drawRoundedRect(QRectF(x, y - 15, width, 22), 8, 8)
        self._draw_text(painter, x + 8, y, label, color if enabled else self._MUTED)
        return width + 7

    def _draw_latency(self, painter: QPainter, rect: QRectF) -> None:
        painter.setPen(QPen(self._GRID, 1))
        for index in range(1, 4):
            y = rect.top() + rect.height() * index / 4.0
            painter.drawLine(int(rect.left()), int(y), int(rect.right()), int(y))
        maximum = max(16600.0, *(max(row["gpu_pass_us_p50"], row["gpu_pass_us_p95"]) for row in self.history)) if self.history else 16600.0
        reference_y = rect.bottom() - rect.height() * self._scaled_latency(16600.0, maximum)
        painter.setPen(QPen(self._MUTED, 1, Qt.PenStyle.DashLine))
        painter.drawLine(int(rect.left()), int(reference_y), int(rect.right()), int(reference_y))
        self._draw_text(painter, rect.left(), rect.top() - 5, "GPU Pass Latency  (16.6ms / 60 FPS)", self._TEXT)
        unit = "ms" if maximum >= 1000.0 else "us"
        self._draw_text(painter, rect.right() - 55, rect.top() - 5, unit, self._MUTED)
        if len(self.history) < 1:
            return
        width = rect.width() / max(1, self.MAX_SAMPLES - 1)
        p50 = QPen(self._CYAN, 2)
        p95 = QPen(self._AMBER, 2, Qt.PenStyle.DashLine)
        painter.setPen(p50)
        previous = None
        for index, row in enumerate(self.history):
            point = (rect.left() + index * width, rect.bottom() - rect.height() * self._scaled_latency(row["gpu_pass_us_p50"], maximum))
            if previous is not None:
                painter.drawLine(int(previous[0]), int(previous[1]), int(point[0]), int(point[1]))
            previous = point
        painter.setPen(p95)
        previous = None
        for index, row in enumerate(self.history):
            point = (rect.left() + index * width, rect.bottom() - rect.height() * self._scaled_latency(row["gpu_pass_us_p95"], maximum))
            if previous is not None:
                painter.drawLine(int(previous[0]), int(previous[1]), int(point[0]), int(point[1]))
            previous = point

    def _draw_load_and_memory(self, painter: QPainter, rect: QRectF, latest: Dict[str, Any]) -> None:
        self._draw_text(painter, rect.left(), rect.top() - 5, "VFX Entity Load", self._TEXT)
        values = (("Particles", latest["active_particles"], 8192.0, self._CYAN), ("Ribbons", latest["ribbons"], 256.0, self._GREEN), ("Beams", latest["beams"], 128.0, self._AMBER), ("Rings", latest["rings"], 128.0, QColor("#A78BFA")))
        total_width = rect.width()
        for index, (label, value, capacity, color) in enumerate(values):
            y = rect.top() + 8 + index * 18
            width = total_width * min(1.0, max(0.0, value) / capacity if capacity else 0.0)
            painter.fillRect(QRectF(rect.left(), y, width, 12), color)
            painter.setPen(QPen(self._GRID, 1))
            painter.drawRect(QRectF(rect.left(), y, total_width, 12))
            if width > 34:
                self._draw_text(painter, rect.left() + 4, y + 10, f"{label} {int(value)}/{int(capacity)}", QColor("#0F172A"))
        vram = latest["vram_mb"]
        cpu = latest["cpu_mb"]
        gauge_max = max(1.0, vram, cpu)
        self._draw_text(painter, rect.left(), rect.top() + 87, f"VRAM {vram:.0f} MB", self._TEXT)
        painter.fillRect(QRectF(rect.left() + 72, rect.top() + 74, (rect.width() - 78) * min(1.0, vram / gauge_max), 10), self._CYAN)
        self._draw_text(painter, rect.left(), rect.top() + 108, f"CPU  {cpu:.0f} MB", self._TEXT)
        painter.fillRect(QRectF(rect.left() + 72, rect.top() + 95, (rect.width() - 78) * min(1.0, cpu / gauge_max), 10), self._AMBER)

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), self._PANEL)
        painter.setFont(QFont("Consolas", 9))
        margin = 14.0
        top = 28.0
        width = max(1.0, float(self.width()) - margin * 2.0)
        latency_height = max(100.0, float(self.height()) * 0.46)
        latency = QRectF(margin, top + 14.0, width, latency_height)
        self._draw_latency(painter, latency)
        latest = self.latest_summary()
        load = QRectF(margin, latency.bottom() + 34.0, width * 0.58, max(96.0, float(self.height()) - latency.bottom() - 48.0))
        self._draw_load_and_memory(painter, load, latest)
        badge_x = load.right() + 16.0
        badge_y = load.top() + 18.0
        step = 24.0
        self._draw_badge(painter, badge_x, badge_y, "HDR FP16", latest["hdr_fp16"], self._CYAN)
        self._draw_badge(painter, badge_x, badge_y + step, "INTZ Scene Depth", latest["depth_capture_active"], self._GREEN)
        self._draw_badge(painter, badge_x, badge_y + step * 2.0, f"StateGuard -{latest['stateguard_reduction_pct']:.0f}%", latest["stateguard_reduction_pct"] > 0.0, self._AMBER)
        level = latest["va_guard_level"]
        colors = (self._GREEN, self._YELLOW, self._ORANGE, self._RED)
        self._draw_badge(painter, badge_x, badge_y + step * 3.0, f"VA-Guard Pressure L{level}", True, colors[level])
        pillar_x = badge_x + 118.0
        self._draw_badge(painter, pillar_x, badge_y, f"CSM 阴影 {latest['csm_casters_drawn']}/{latest['csm_shadow_res']}", latest["csm_casters_drawn"] > 0, self._CYAN)
        self._draw_badge(painter, pillar_x, badge_y + step, f"PBR 缓存 {latest['pbr_cache_hits']}/{latest['pbr_synthesized_total']}", latest["pbr_cache_hits"] > 0, self._AMBER)
        self._draw_badge(painter, pillar_x, badge_y + step * 2.0, f"抗锯齿 {latest['aa_mode']}", latest["aa_mode"] != "Off", self._GREEN)
        self._draw_badge(painter, pillar_x, badge_y + step * 3.0, f"草地实例 {latest['grass_instances']}/{latest['grass_draw_calls']}", latest["grass_instances"] > 0, QColor("#A78BFA"))
        budget_color = self._GREEN if latest["budget_within_target"] else self._RED
        self._draw_badge(painter, pillar_x, badge_y + step * 4.0, f"预算≤{latest['budget_target_ms']:.1f}ms {latest['budget_resolution']}", latest["budget_within_target"], budget_color)
        painter.end()
