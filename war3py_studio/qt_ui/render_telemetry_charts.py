from __future__ import annotations

import math
import json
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
    PASS_TIMING_KEYS = ("stage1", "csm", "grass", "ssao", "ssr", "volumetric", "vfx", "bloom", "resolve", "aa")
    VRAM_TIER_BUDGETS_MB = {0: 0.0, 1: 8.0, 2: 24.0, 3: 48.0, 4: 80.0}
    VRAM_BUDGET_LEVELS_MB = (80.0, 48.0, 24.0, 8.0, 0.0)
    RESOLUTION_LABELS = ("900p", "1080p", "2K", "4K")
    _PASS_COLORS = ("#22D3EE", "#60A5FA", "#A78BFA", "#22C55E", "#F59E0B", "#F97316", "#F472B6", "#EAB308", "#94A3B8", "#EF4444")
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
                number = cls._number(sample.get(key), -1.0)
                if number >= 0.0:
                    return number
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
        if isinstance(raw, bool):
            return 0
        try:
            numeric = float(raw)
            level = int(numeric) if math.isfinite(numeric) else 0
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
        raw = raw.replace("\u8113", "x").replace("\ufffd", "x").replace("×", "x")
        parts = raw.lower().replace("×", "x").split("x")
        if len(parts) == 2 and all(part.isdigit() for part in parts):
            width, height = (int(part) for part in parts)
            if 1 <= width <= 16384 and 1 <= height <= 16384:
                return f"{width}×{height}"
        return cls.V060_BUDGET_RESOLUTION

    @classmethod
    def resolution_label(cls, value: Any) -> str:
        """Return a stable bucket name for common render resolutions."""
        raw = str(value).strip().lower().replace("��", "x").replace("脳", "x").replace("�", "x").replace("×", "x")
        compact = raw.replace(" ", "")
        aliases = {
            "900p": "900p", "1600x900": "900p", "1600*900": "900p",
            "1080p": "1080p", "1920x1080": "1080p", "1920*1080": "1080p",
            "2k": "2K", "1440p": "2K", "2560x1440": "2K", "2560*1440": "2K",
            "4k": "4K", "2160p": "4K", "3840x2160": "4K", "3840*2160": "4K",
        }
        if compact in aliases:
            return aliases[compact]
        if "x" in compact:
            try:
                width, height = (int(part) for part in compact.split("x", 1))
            except (TypeError, ValueError, OverflowError):
                return "unknown"
            if width <= 0 or height <= 0:
                return "unknown"
            pixels = width * height
            if pixels <= 1600 * 900:
                return "900p"
            if pixels <= 1920 * 1080:
                return "1080p"
            if pixels <= 2560 * 1440:
                return "2K"
            if pixels <= 3840 * 2160:
                return "4K"
        return "unknown"

    @classmethod
    def _nested_value(cls, value: Any, keys: tuple[str, ...], depth: int = 0) -> Any:
        if depth > 8 or value is None:
            return None
        if isinstance(value, dict):
            for key in keys:
                if key in value:
                    return value[key]
            for child in value.values():
                found = cls._nested_value(child, keys, depth + 1)
                if found is not None:
                    return found
        elif isinstance(value, (list, tuple)):
            for child in value:
                found = cls._nested_value(child, keys, depth + 1)
                if found is not None:
                    return found
        return None

    @classmethod
    def normalize_pass_timings(cls, value: Any) -> Dict[str, float]:
        if isinstance(value, str):
            try:
                value = json.loads(value[:65536])
            except (TypeError, ValueError, json.JSONDecodeError):
                value = {}
        if isinstance(value, dict) and not any(key in value for key in cls.PASS_TIMING_KEYS):
            value = cls._nested_value(value, ("pass_timings_us", "pass_timings", "gpu_pass_timings"))
        if not isinstance(value, dict):
            value = cls._nested_value(value, ("pass_timings_us", "pass_timings", "gpu_pass_timings"))
        source = value if isinstance(value, dict) else {}
        return {key: cls._number(source.get(key, 0.0)) for key in cls.PASS_TIMING_KEYS}

    @classmethod
    def pass_timing_percentages(cls, value: Any) -> Dict[str, float]:
        timings = cls.normalize_pass_timings(value)
        total = sum(timings.values())
        return {key: (timings[key] * 100.0 / total if total > 0.0 else 0.0) for key in cls.PASS_TIMING_KEYS}

    @classmethod
    def pass_flame_summary(cls, value: Any) -> Dict[str, Any]:
        """Build the data model used by the horizontal 10-pass flame bar."""
        timings = cls.normalize_pass_timings(value)
        total = sum(timings.values())
        top_key = max(cls.PASS_TIMING_KEYS, key=lambda key: timings[key]) if total > 0.0 else None
        segments = []
        for index, key in enumerate(cls.PASS_TIMING_KEYS):
            duration = timings[key]
            segments.append({
                "key": key,
                "us": duration,
                "pct": duration * 100.0 / total if total > 0.0 else 0.0,
                "zero": duration <= 0.0,
                "label": "0 us (no water)" if key == "ssr" and duration <= 0.0 else f"{duration:.0f} us",
                "bottleneck": key == top_key and duration > 0.0,
                "color": cls._PASS_COLORS[index],
            })
        return {"total_us": total, "top_pass": top_key, "segments": segments}

    @classmethod
    def vram_budget_dashboard(cls, used_mb: Any, tier: Any = 0, budget_mb: Any = None) -> Dict[str, Any]:
        """Return five redline states in descending budget order."""
        used = cls._number(used_mb)
        active = cls.vram_budget_summary(used, tier, budget_mb)
        redlines = []
        for budget in cls.VRAM_BUDGET_LEVELS_MB:
            pct = used * 100.0 / budget if budget > 0.0 else (100.0 if used > 0.0 else 0.0)
            redlines.append({
                "budget_mb": budget,
                "usage_pct": pct,
                "over": used > budget if budget > 0.0 else used > 0.0,
                "active": abs(float(active["vram_budget_mb"]) - budget) < 1e-6,
                "label": f"{budget:.0f} MiB" if budget else "0 MiB",
            })
        return {"used_mb": used, "active": active, "redlines": redlines}

    @classmethod
    def _percentile(cls, values: list[float], percentile: float) -> float:
        clean = []
        for value in values:
            number = cls._number(value, -1.0)
            if number >= 0.0:
                clean.append(number)
        clean.sort()
        if not clean:
            return 0.0
        position = (len(clean) - 1) * max(0.0, min(100.0, percentile)) / 100.0
        lower = int(position)
        upper = min(lower + 1, len(clean) - 1)
        return clean[lower] + (clean[upper] - clean[lower]) * (position - lower)

    @classmethod
    def resolution_metrics(cls, samples: Any) -> Dict[str, Dict[str, Any]]:
        """Aggregate FPS/frame-time series and filtered P50/P95/P99 histograms."""
        buckets = {label: {"fps": [], "frame_ms": [], "histogram": []} for label in cls.RESOLUTION_LABELS}

        def add(row: Any, inherited_resolution: Any = None, depth: int = 0) -> None:
            if depth > 8:
                return
            if isinstance(row, (list, tuple, deque)):
                for child in row:
                    add(child, inherited_resolution, depth + 1)
                return
            if not isinstance(row, dict):
                return
            resolution = row.get("resolution", row.get("render_resolution", row.get("budget_resolution", inherited_resolution)))
            if resolution is None and "width" in row and "height" in row:
                resolution = f"{row.get('width')}x{row.get('height')}"
            if resolution is None and len(row) == 1:
                only_key, only_value = next(iter(row.items()))
                if cls.resolution_label(only_key) != "unknown":
                    add(only_value, only_key, depth + 1)
                    return
            label = cls.resolution_label(resolution)
            if label not in buckets:
                nested = row.get("samples", row.get("frames", row.get("metrics")))
                if nested is not None:
                    add(nested, resolution, depth + 1)
                for key, value in row.items():
                    if isinstance(value, (dict, list)):
                        add(value, key if cls.resolution_label(key) != "unknown" else inherited_resolution, depth + 1)
                return
            bucket = buckets[label]
            for key in ("fps", "frame_fps"):
                if key in row:
                    values = row.get(key)
                    values = values if isinstance(values, (list, tuple)) else (values,)
                    for value in values:
                        number = cls._number(value, -1.0)
                        if number >= 0.0:
                            bucket["fps"].append(number)
                    break
            for key in ("frame_ms", "frame_time_ms", "frametime_ms", "gpu_frame_ms"):
                if key in row:
                    values = row.get(key)
                    values = values if isinstance(values, (list, tuple)) else (values,)
                    for value in values:
                        number = cls._number(value, -1.0)
                        if number >= 0.0:
                            bucket["frame_ms"].append(number)
                    break
            for key in ("p50_ms", "frame_time_p50_ms", "p50"):
                if key in row:
                    number = cls._number(row.get(key), -1.0)
                    if number >= 0.0:
                        bucket.setdefault("precomputed", {})["p50"] = number
                    break
            for key in ("p95_ms", "frame_time_p95_ms", "p95"):
                if key in row:
                    number = cls._number(row.get(key), -1.0)
                    if number >= 0.0:
                        bucket.setdefault("precomputed", {})["p95"] = number
                    break
            for key in ("p99_ms", "frame_time_p99_ms", "p99"):
                if key in row:
                    number = cls._number(row.get(key), -1.0)
                    if number >= 0.0:
                        bucket.setdefault("precomputed", {})["p99"] = number
                    break
            for key, value in row.items():
                if isinstance(value, (dict, list)) and key not in {"samples", "frames", "metrics"}:
                    add(value, label, depth + 1)

        add(samples)
        result = {}
        for label, bucket in buckets.items():
            frame_values = bucket["frame_ms"]
            precomputed = bucket.get("precomputed", {})
            p50 = cls._percentile(frame_values, 50.0) if frame_values else precomputed.get("p50", 0.0)
            p95 = cls._percentile(frame_values, 95.0) if frame_values else precomputed.get("p95", 0.0)
            p99 = cls._percentile(frame_values, 99.0) if frame_values else precomputed.get("p99", 0.0)
            if frame_values:
                low = min(frame_values)
                high = max(frame_values)
                span = max(0.001, high - low)
                bins = [{"lo": low + span * index / 8.0, "hi": low + span * (index + 1) / 8.0, "count": 0} for index in range(8)]
                for value in frame_values:
                    index = min(7, int((value - low) / span * 8.0))
                    bins[index]["count"] += 1
            else:
                bins = []
            fps_values = list(bucket["fps"])
            result[label] = {"fps": fps_values, "fps_avg": (sum(fps_values) / len(fps_values) if fps_values else 0.0),
                             "fps_p50": cls._percentile(fps_values, 50.0), "frame_ms": frame_values,
                             "p50_ms": p50, "p95_ms": p95, "p99_ms": p99, "histogram": bins}
        return result

    @classmethod
    def vram_budget_summary(cls, used_mb: Any, tier: Any = 0, budget_mb: Any = None) -> Dict[str, Any]:
        used = cls._number(used_mb)
        if isinstance(tier, bool):
            tier = 0
        try:
            numeric_tier = float(tier)
            parsed_tier = int(numeric_tier) if math.isfinite(numeric_tier) else 0
        except (TypeError, ValueError, OverflowError):
            parsed_tier = 0
        parsed_tier = max(0, min(4, parsed_tier))
        explicit = cls._number(budget_mb, -1.0) if budget_mb is not None else -1.0
        budget = explicit if explicit >= 0.0 else cls.VRAM_TIER_BUDGETS_MB[parsed_tier]
        over = used > budget if budget > 0.0 else used > 0.0
        usage_pct = (used * 100.0 / budget) if budget > 0.0 else (100.0 if used > 0.0 else 0.0)
        return {"active_hw_tier": parsed_tier, "vram_budget_mb": budget, "vram_usage_pct": usage_pct,
                "vram_over_budget": over, "vram_alert_level": 2 if over else (1 if budget > 0.0 and usage_pct >= 80.0 else 0)}

    @classmethod
    def budget_alerts(cls, p50_us: Any, p95_us: Any, evictions: Any) -> Dict[str, bool]:
        p50, p95, evict = cls._number(p50_us), cls._number(p95_us), cls._number(evictions)
        return {"p50_over": p50 > 3500.0, "p95_over": p95 > 6500.0, "evictions": evict > 0.0,
                "alert": p50 > 3500.0 or p95 > 6500.0 or evict > 0.0}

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
        raw_pass_timings = sample.get("pass_timings_us")
        if raw_pass_timings is None:
            raw_pass_timings = self._nested_value(sample, ("pass_timings_us", "pass_timings", "gpu_pass_timings"))
        pass_timings = self.normalize_pass_timings(raw_pass_timings or {})
        flame = self.pass_flame_summary(pass_timings)
        tier = sample.get("active_hw_tier", sample.get("force_hw_tier", sample.get("hw_tier", 0)))
        vram_budget = sample.get("vram_budget_mb", sample.get("vram_budget_mib"))
        vram_info = self.vram_budget_summary(self._first_number(sample, ("vram_mb", "gpu_memory_mb", "vram_used_mb")), tier, vram_budget)
        alerts = self.budget_alerts(sample.get("gpu_pass_us_p50"), sample.get("gpu_pass_us_p95"), sample.get("trim_evictions_delta", 0))
        normalized = {
            "frame_ms": frame_ms,
            "fps": fps,
            "gpu_pass_us_p50": self._number(sample.get("gpu_pass_us_p50")),
            "gpu_pass_us_p95": self._number(sample.get("gpu_pass_us_p95")),
            "gpu_pass_us_p99": self._number(sample.get("gpu_pass_us_p99")),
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
            "resolution": self.resolution_label(sample.get("resolution", sample.get("budget_resolution", self.V060_BUDGET_RESOLUTION))),
            "pass_timings_us": pass_timings,
            "pass_timing_percentages": self.pass_timing_percentages(pass_timings),
            "pass_top_bottleneck": flame["top_pass"],
            **vram_info,
            "trim_evictions_delta": int(self._number(sample.get("trim_evictions_delta"))),
            "p50_over_budget": alerts["p50_over"], "p95_over_budget": alerts["p95_over"],
            "eviction_alert": alerts["evictions"], "budget_alert": alerts["alert"],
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
                "gpu_pass_us_p99": 0.0,
                "gpu_pass_ms_p50": 0.0,
                "gpu_pass_ms_p95": 0.0,
                "gpu_pass_ms_p99": 0.0,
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
                "resolution": "900p",
                "pass_top_bottleneck": None,
                "pass_timings_us": {key: 0.0 for key in self.PASS_TIMING_KEYS},
                "pass_timing_percentages": {key: 0.0 for key in self.PASS_TIMING_KEYS},
                "active_hw_tier": 0, "vram_budget_mb": 0.0, "vram_usage_pct": 0.0,
                "vram_over_budget": False, "vram_alert_level": 0, "trim_evictions_delta": 0,
                "p50_over_budget": False, "p95_over_budget": False, "eviction_alert": False, "budget_alert": False,
            }
        summary = dict(self.history[-1])
        summary["sample_count"] = len(self.history)
        use_ms = max(summary["gpu_pass_us_p50"], summary["gpu_pass_us_p95"]) >= 1000.0
        summary["gpu_pass_unit"] = "ms" if use_ms else "us"
        summary["gpu_pass_ms_p50"] = summary["gpu_pass_us_p50"] / 1000.0
        summary["gpu_pass_ms_p95"] = summary["gpu_pass_us_p95"] / 1000.0
        summary["gpu_pass_ms_p99"] = summary.get("gpu_pass_us_p99", 0.0) / 1000.0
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
            y = rect.top() + 8 + index * 14
            width = total_width * min(1.0, max(0.0, value) / capacity if capacity else 0.0)
            painter.fillRect(QRectF(rect.left(), y, width, 10), color)
            painter.setPen(QPen(self._GRID, 1))
            painter.drawRect(QRectF(rect.left(), y, total_width, 10))
            if width > 34:
                self._draw_text(painter, rect.left() + 4, y + 9, f"{label} {int(value)}/{int(capacity)}", QColor("#0F172A"))
        vram = latest["vram_mb"]
        cpu = latest["cpu_mb"]
        gauge_max = max(1.0, vram, cpu)
        self._draw_text(painter, rect.left(), rect.top() + 74, f"VRAM {vram:.0f} MB", self._TEXT)
        budget = latest.get("vram_budget_mb", 0.0)
        vram_color = self._RED if latest.get("vram_over_budget") else (self._AMBER if latest.get("vram_alert_level") else self._CYAN)
        painter.fillRect(QRectF(rect.left() + 72, rect.top() + 62, (rect.width() - 78) * min(1.0, vram / max(gauge_max, budget, 1.0)), 10), vram_color)
        self._draw_text(painter, rect.left(), rect.top() + 94, f"CPU  {cpu:.0f} MB", self._TEXT)
        painter.fillRect(QRectF(rect.left() + 72, rect.top() + 82, (rect.width() - 78) * min(1.0, cpu / gauge_max), 10), self._AMBER)

    def _draw_pass_flame(self, painter: QPainter, rect: QRectF, latest: Dict[str, Any]) -> None:
        summary = self.pass_flame_summary(latest.get("pass_timings_us", {}))
        self._draw_text(painter, rect.left(), rect.top() - 4, "10-Pass GPU Flame  ·  Top-1 bottleneck", self._TEXT)
        bar = QRectF(rect.left(), rect.top() + 4, rect.width(), 14.0)
        painter.setPen(QPen(self._GRID, 1))
        painter.drawRect(bar)
        cursor = bar.left()
        for segment in summary["segments"]:
            width = bar.width() * segment["pct"] / 100.0
            if width <= 0.0:
                continue
            color = QColor(segment["color"])
            painter.fillRect(QRectF(cursor, bar.top(), width, bar.height()), color)
            if segment["bottleneck"]:
                painter.setPen(QPen(self._TEXT, 2))
                painter.drawRect(QRectF(cursor, bar.top(), width, bar.height()))
            cursor += width
        labels = []
        for segment in summary["segments"]:
            if segment["zero"] and segment["key"] == "ssr":
                labels.append(f"{segment['key']}:0 us (no water)")
            elif segment["bottleneck"]:
                labels.append(f"{segment['key']}:{segment['us']:.0f} us TOP-1")
        self._draw_text(painter, rect.left(), bar.bottom() + 13.0, "  ".join(labels)[:180], self._AMBER if labels else self._MUTED)

    def _draw_vram_budget_dashboard(self, painter: QPainter, rect: QRectF, latest: Dict[str, Any]) -> None:
        dashboard = self.vram_budget_dashboard(latest.get("vram_mb", 0.0), latest.get("active_hw_tier", 0), latest.get("vram_budget_mb"))
        self._draw_text(painter, rect.left(), rect.top() - 3, "VRAM redlines", self._TEXT)
        row_height = max(10.0, min(13.0, (rect.height() - 8.0) / 5.0))
        for index, item in enumerate(dashboard["redlines"]):
            y = rect.top() + index * row_height
            width = rect.width() * min(1.0, item["usage_pct"] / 100.0)
            color = self._RED if item["over"] else (self._AMBER if item["active"] else self._CYAN)
            painter.fillRect(QRectF(rect.left(), y, width, row_height - 1.0), color)
            painter.setPen(QPen(self._GRID, 1))
            painter.drawRect(QRectF(rect.left(), y, rect.width(), row_height - 1.0))
            self._draw_text(painter, rect.left() + 4, y + row_height - 2.0, item["label"], QColor("#0F172A") if width > 38 else self._MUTED)

    def _draw_resolution_metrics(self, painter: QPainter, rect: QRectF) -> None:
        metrics = self.resolution_metrics(list(self.history))
        self._draw_text(painter, rect.left(), rect.top() - 3, "Resolution FPS / P50 P95 P99 (ms)", self._TEXT)
        row_height = max(10.0, rect.height() / 4.0)
        for index, label in enumerate(self.RESOLUTION_LABELS):
            item = metrics[label]
            y = rect.top() + index * row_height
            self._draw_text(painter, rect.left(), y + row_height - 2.0, f"{label} {item['p50_ms']:.1f}/{item['p95_ms']:.1f}/{item['p99_ms']:.1f}", self._MUTED)
            histogram = item["histogram"]
            if histogram:
                total = max(1, sum(bin_item["count"] for bin_item in histogram))
                x = rect.left() + min(92.0, rect.width() * 0.48)
                for bin_item in histogram:
                    width = (rect.width() - (x - rect.left())) * bin_item["count"] / total
                    painter.fillRect(QRectF(x, y + 2.0, max(1.0, width), max(3.0, row_height - 5.0)), self._GREEN)
                    x += width

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), self._PANEL)
        painter.setFont(QFont("Consolas", 9))
        margin = 14.0
        top = 28.0
        width = max(1.0, float(self.width()) - margin * 2.0)
        latency_height = max(100.0, float(self.height()) * 0.34)
        latency = QRectF(margin, top + 14.0, width, latency_height)
        self._draw_latency(painter, latency)
        latest = self.latest_summary()
        load = QRectF(margin, latency.bottom() + 34.0, width * 0.58, max(96.0, float(self.height()) - latency.bottom() - 48.0))
        self._draw_load_and_memory(painter, load, latest)
        if self.height() >= 400:
            dashboard_height = 64.0
            self._draw_vram_budget_dashboard(
                painter,
                QRectF(load.left(), load.bottom() - dashboard_height - 2.0, load.width(), dashboard_height),
                latest,
            )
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
        if self.height() >= 420:
            details_left = max(badge_x, pillar_x)
            self._draw_resolution_metrics(painter, QRectF(details_left, max(load.top(), float(self.height()) - 96.0), max(80.0, width - details_left), 54.0))
        flame_top = max(load.bottom() + 4.0, float(self.height()) - 52.0)
        self._draw_pass_flame(painter, QRectF(margin, flame_top, width, 34.0), latest)
        pass_x, pass_y, pass_w = margin, float(self.height()) - 12.0, width
        pass_colors = (self._CYAN, self._GREEN, self._AMBER, QColor("#A78BFA"), self._ORANGE, self._YELLOW, QColor("#F472B6"), QColor("#60A5FA"), self._MUTED, self._RED)
        cursor = pass_x
        for index, key in enumerate(self.PASS_TIMING_KEYS):
            segment = pass_w * latest.get("pass_timing_percentages", {}).get(key, 0.0) / 100.0
            if segment > 0.0:
                painter.fillRect(QRectF(cursor, pass_y, segment, 8), pass_colors[index])
                cursor += segment
        pass_text = " ".join(f"{key}:{value:.0f}%" for key, value in latest.get("pass_timing_percentages", {}).items())
        self._draw_text(painter, margin, float(self.height()) - 2.0, f"Pass {pass_text}", self._RED if latest.get("budget_alert") else self._MUTED)
        painter.end()
