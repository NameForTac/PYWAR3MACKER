"""War3 实机性能遥测与报告。"""

from __future__ import annotations

import importlib.util
from collections import deque
import json
import math
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, Signal, QThread
from PySide6.QtGui import QColor, QPainter
from war3py_studio.core.bridge_client import dx11_fields, profiler_fields
from PySide6.QtWidgets import (
    QFileDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
    QVBoxLayout, QWidget,
)


def _load_telemetry_charts_class():
    try:
        from .render_telemetry_charts import QtRenderTelemetryCharts
        return QtRenderTelemetryCharts
    except ImportError:
        pass
    try:
        path = Path(__file__).with_name("render_telemetry_charts.py")
        spec = importlib.util.spec_from_file_location("_render_telemetry_charts", path)
        if spec is not None and spec.loader is not None:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return getattr(mod, "QtRenderTelemetryCharts", None)
    except (ImportError, OSError, AttributeError, TypeError):
        pass
    return None


QtRenderTelemetryCharts = _load_telemetry_charts_class()


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and 0 <= value <= 2**63 else None


PASS_COLORS = {
    "shadow": "#64748b", "local_shadow": "#818cf8", "forward_cull": "#0284c7",
    "terrain": "#a3a36b", "doodads": "#16a34a", "grass": "#84cc16",
    "decals": "#f97316", "units": "#ef4444", "water": "#2563eb", "vfx": "#ec4899",
    "refract_shell": "#22d3ee", "gpu_movers": "#facc15", "distortion": "#a855f7",
    "froxel": "#94a3b8", "gtao": "#6366f1", "bloom": "#fda4af",
    "tonemap_smaa": "#2dd4bf", "float_text": "#f59e0b", "combat_hud": "#e879f9",
    "imgui": "#60a5fa",
}
PASS_ORDER = tuple(PASS_COLORS)


def _p6_fields(data):
    result = {}
    for key, aliases in {
        "render_width": ("render_w", "internal_width"),
        "render_height": ("render_h", "internal_height"),
        "render_scale": (),
        "refract_shell_count": ("refract_shell_active_count", "active_refract_shells",
                                "refract_shells_active", "refract_shell_active"),
        "gpu_mover_count": ("gpu_movers_count", "gpu_mover_active_count", "active_gpu_movers",
                            "gpu_movers_active", "gpu_movers_active_count", "gpu_mover_active"),
        "visual_time_scale": ("visual_time_dilation", "visual_time_multiplier"),
    }.items():
        for name in (key, *aliases):
            value = _number(data.get(name))
            if value is not None:
                result[key] = value
                break
    fsr = data.get("fsr_enabled", data.get("fsr_active"))
    if isinstance(fsr, bool) or _number(fsr) in (0, 1):
        result["fsr_enabled"] = bool(float(fsr))
    gains = data.get("audio_layer_gains", data.get("audio_layers", data.get("audio_layer_gain")))
    if isinstance(gains, (list, tuple)) and len(gains) == 4:
        values = [_number(g.get("gain") if isinstance(g, dict) else g) for g in gains]
        if None not in values:
            result["audio_layer_gains"] = values
    return result


def _p6_summary(row):
    parts = []
    if "render_width" in row and "render_height" in row:
        parts.append(f"{int(row['render_width'])}×{int(row['render_height'])}")
    if "render_scale" in row:
        parts.append(f"({row['render_scale']:.2f}x)")
    if "fsr_enabled" in row:
        parts.append("FSR" if row["fsr_enabled"] else "FSR 关")
    for key, label in (("refract_shell_count", "折射壳体"), ("gpu_mover_count", "GPU 运动体")):
        if key in row:
            parts.append(f"{label} {int(row[key])}")
    if "visual_time_scale" in row:
        parts.append(f"视觉时间 {row['visual_time_scale']:.2f}x")
    if "audio_layer_gains" in row:
        parts.append("4 轨增益 " + " / ".join(f"{v:.2f}" for v in row["audio_layer_gains"]))
    return " ".join(parts)


def _sample(payload):
    data = dict(payload)
    if payload.get("type") == "re_stats":
        stats = payload.get("stats")
        dx11 = stats.get("dx11") if isinstance(stats, dict) else None
        if isinstance(dx11, dict):
            data.update(dx11_fields(dx11))
            data["dx11"] = dx11
    for key in ("data", "payload", "snapshot", "metrics", "render", "telemetry", "v060_telemetry"):
        child = data.get(key)
        if isinstance(child, str):
            try:
                child = json.loads(child)
            except (ValueError, RecursionError):
                continue
        if isinstance(child, dict):
            data.update(child)

    row = profiler_fields(data)
    raw_dx = data.get("dx11")
    if isinstance(raw_dx, dict):
        data.update(raw_dx)
    row.update(_p6_fields(data))
    for key in ("csm_casters", "grass_instances", "render_mutation_violations", "gpu_pass_us",
                "gpu_pass_us_p50", "gpu_pass_us_p95", "gpu_pass_us_p99",
                "vfx_active_count"):
        value = _number(data.get(key))
        if value is not None:
            row[key] = value
    if "active_particles" not in row and "vfx_active_count" in row:
        row["active_particles"] = row["vfx_active_count"]
    raw_sync = data.get("sync_checksum")
    if isinstance(raw_sync, int) and not isinstance(raw_sync, bool) and raw_sync >= 0:
        row["sync_checksum"] = raw_sync
        row["sync_checksum_hex"] = f"0x{raw_sync:016X}"
    elif isinstance(data.get("sync_checksum_hex"), str) and data["sync_checksum_hex"].strip():
        row["sync_checksum_hex"] = data["sync_checksum_hex"].strip()
    for field, keys in (
        ("vram_mb", ("dx11_vram_usage_mb", "vram_current_mb", "vram_usage_bytes", "vram_mb",
                     "world_vram_bytes", "gpu_memory_mb", "vram_used_mb", "vram_bytes")),
        ("vram_budget_mb", ("dx11_vram_budget_mb", "vram_budget_mb", "vram_budget_bytes",
                            "dedicated_vram_bytes")),
    ):
        fallback = _number(row.pop(field, None))
        for key in keys:
            value = _number(data.get(key))
            if value is not None and (value > 0 or not key.startswith("dx11_vram_")):
                row[field] = value / 1048576 if key.endswith("_bytes") else value
                break
        else:
            if fallback is not None:
                row[field] = fallback
    for key in ("vram_pressure_level", "lru_evictions"):
        value = _number(data.get(key, row.pop(key, None)))
        if value is not None:
            row[key] = min(3, int(value)) if key == "vram_pressure_level" else int(value)
    if "fps" not in row and row.get("frame_ms", 0) >= 0.001:
        row["fps"] = 1000 / row["frame_ms"]
    if "frame_ms" not in row and row.get("fps", 0) >= 0.001:
        row["frame_ms"] = 1000 / row["fps"]

    passes = dict(row.get("pass_timings_us", {}))
    for key in ("pass_timings_us", "pass_timings", "gpu_pass_timings", "gpu_pass_us"):
        raw = data.get(key)
        if isinstance(raw, (list, tuple)) and len(raw) in (20, 21):
            raw = dict(zip(PASS_ORDER + ("frame_total",), raw))
        elif isinstance(raw, (list, tuple)):
            raw = dict(zip(("stage1", "csm", "grass", "ssao", "ssr", "volumetric",
                            "vfx", "bloom", "resolve", "aa"), raw))
        if isinstance(raw, dict):
            for name, duration in raw.items():
                if isinstance(duration, dict):
                    duration = duration.get("us", duration.get("duration_us"))
                value = _number(duration)
                if value is not None:
                    passes.setdefault(str(name)[:48], value)
                if len(passes) >= 32:
                    break
    if passes:
        # Earlier snapshots use producer order, including unnamed stages.
        if "refract_shell" in passes or "gpu_movers" in passes:
            passes = {k: passes[k] for k in PASS_ORDER if k in passes} | passes
        row["pass_timings_us"] = passes
    if "gpu_total_us" in passes:
        row.setdefault("gpu_total_us", passes.pop("gpu_total_us"))
    if "frame_total" in passes:
        row.setdefault("gpu_total_us", passes.pop("frame_total"))
    return row


def _va_warning(row):
    return (row.get("va_guard_level", 0) >= 1 or row.get("va_avail_mb", 650) < 650
            or row.get("va_largest_low_mb", 192) < 192)


class _PassBar(QWidget):
    COLORS = PASS_COLORS

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedHeight(12)
        self.timings = {}

    def paintEvent(self, event):
        total = sum(self.timings.values())
        if total <= 0:
            return
        with QPainter(self) as painter:
            left = 0
            elapsed = 0.
            for i, (name, us) in enumerate(self.timings.items()):
                elapsed += us
                right = round(self.width() * elapsed / total)
                color = QColor(self.COLORS[name]) if name in self.COLORS else QColor.fromHsv(180 + i*47 % 170, 155, 225)
                painter.fillRect(left, 0, right-left, self.height(), color)
                left = right


class QtRenderProfilerPanel(QWidget):
    _incoming = Signal(dict)
    telemetry = Signal(dict)
    bridge_status = Signal(str)

    def __init__(self, bridge=None, parent=None):
        super().__init__(parent)
        self.history = deque(maxlen=300)
        self._resources = {}
        self._closed = False
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.status = QLabel()
        top.addWidget(self.status, 1)
        self.refresh_button = QPushButton("刷新遥测")
        self.refresh_button.clicked.connect(self.refresh_telemetry)
        top.addWidget(self.refresh_button)
        self.export_button = QPushButton("导出遥测报告")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._choose_export)
        top.addWidget(self.export_button)
        layout.addLayout(top)

        grid = QGridLayout()
        self._incoming.connect(self.update_telemetry, Qt.QueuedConnection)
        self.cards = {}
        for i, (key, title) in enumerate((
            ("fps", "FPS"), ("frame_ms", "帧耗时"), ("draw_calls", "DrawCall"),
            ("stats", "实机渲染统计"), ("vram_mb", "显存 VRAM / BC7"), ("shm", "1B 共享内存"),
            ("va", "32 位 VA-Guard"), ("passes", "GPU Pass 耗时"),
        )):
            box = QGroupBox(title)
            value = QLabel("—")
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            QVBoxLayout(box).addWidget(value)
            self.cards[key] = value
            if key == "passes":
                self.pass_bar = _PassBar(box)
                box.layout().insertWidget(0, self.pass_bar)
                grid.addWidget(box, 0, 2, 4, 1)
            elif key == "va":
                grid.addWidget(box, 3, 0, 1, 2)
            else:
                grid.addWidget(box, i // 2, i % 2)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        layout.addLayout(grid)
        self.metrics = QLabel("等待实机数据")
        self.metrics.setWordWrap(True)
        self.metrics.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.metrics)
        self.p6_status = QLabel()
        self.p6_status.setWordWrap(True)
        layout.addWidget(self.p6_status)
        self.telemetry_charts = QtRenderTelemetryCharts(self) if QtRenderTelemetryCharts else None
        if self.telemetry_charts is not None:
            layout.addWidget(self.telemetry_charts, 1)
        else:
            layout.addWidget(QLabel("实时曲线组件不可用，仍可导出遥测报告。"))
            layout.addStretch()
        self.set_bridge(bridge)

    def set_bridge(self, bridge):
        self.bridge = bridge
        self.set_connected(bool(getattr(bridge, "connected", False)))

    def set_connected(self, connected):
        if not connected:
            self._resources.clear()
            self.p6_status.clear()
        self.status.setText("● 实机已连接" if connected else "○ 实机未连接")
        self.refresh_button.setEnabled(bool(connected and self.bridge is not None))

    def refresh_telemetry(self):
        if self._closed or not self.refresh_button.isEnabled():
            return
        try:
            fetch = getattr(self.bridge, "fetch_v060_telemetry", None)
            if callable(fetch):
                result = fetch()
                if isinstance(result, dict):
                    self.update_telemetry(result)
            else:
                result = self.bridge.send({"type": "get_telemetry"})
            if result is False:
                self.bridge_status.emit("遥测请求发送失败")
        except Exception as exc:
            self.bridge_status.emit(f"读取遥测失败 · {exc}")

    def update_telemetry(self, payload):
        if self._closed or not isinstance(payload, dict):
            return
        if QThread.currentThread() != self.thread():
            self._incoming.emit(payload)
            return
        row = _sample(payload)
        if not row:
            return
        # Resource counters and frame timings may arrive in separate packets.
        self._resources.update({key: value for key, value in row.items()
                                if key.startswith(("va_", "vram_", "bc_", "live_shm_"))
                                or key == "lru_evictions"})
        row.update(self._resources)
        self.history.append(row)
        self.export_button.setEnabled(True)
        for key, fmt in (("fps", ".1f"), ("frame_ms", ".2f"), ("draw_calls", ",.0f")):
            if key in row:
                suffix = " ms" if key == "frame_ms" else ""
                self.cards[key].setText(format(row[key], fmt) + suffix)
        memory = [f"{label} {row[key]:.1f} MiB" for key, label in (
            ("vram_mb", "已用"), ("vram_budget_mb", "预算"), ("bc_vram_mb", "BC7"),
            ("bc_vram_saved_mb", "节省")) if key in row]
        if "bc_tex_count" in row:
            memory.append(f"BC7 纹理 {row['bc_tex_count']}")
        if row.get("vram_pressure_level") or row.get("lru_evictions"):
            memory.append(f"压力 L{row.get('vram_pressure_level', 0)} · "
                          f"LRU 淘汰 {row.get('lru_evictions', 0)} 次")
        if memory:
            self.cards["vram_mb"].setText(" · ".join(memory))
        va = [f"{label} {row[key]:.1f} MiB" for key, label in (
            ("va_mb", "已用"), ("va_avail_mb", "可用"), ("va_largest_low_mb", "低 2GB 最大连续块"))
            if key in row]
        if "va_guard_level" in row:
            va.insert(0, ("NORMAL", "WARN", "HIGH", "CRITICAL")[row["va_guard_level"]])
        if va:
            va.append("警戒线：可用 < 650 MiB 或连续块 < 192 MiB")
            self.cards["va"].setText(" · ".join(va))
            self.cards["va"].setStyleSheet("color: #F87171; font-weight: bold;" if _va_warning(row) else "")
        shm = []
        if "live_shm_active" in row:
            shm.append("传输中" if row["live_shm_active"] else "未启用")
        if "live_shm_seq" in row:
            shm.append(f"帧 #{row['live_shm_seq']}")
        if "live_shm_fps" in row:
            shm.append(f"{row['live_shm_fps']:.1f} FPS")
        if shm:
            self.cards["shm"].setText(" · ".join(shm))
        stats = [f"{title} {row[key]:,.0f}" for key, title in (
            ("units_rendered", "单位"), ("triangles", "三角形"), ("lights_active", "灯光"),
            ("csm_casters", "投影体"), ("grass_instances", "草地实例"), ("va_mb", "VA (MB)"),
            ("terrain_tris_visible", "地形可见面"), ("cliff_tris_visible", "悬崖可见面"),
            ("terrain_chunks_culled", "裁剪地块"), ("terrain_chunks_total", "总地块"),
            ("crowd_lod_units", "群体 LOD 单位"), ("crowd_pose_hits", "姿态命中"),
            ("grass_blade_total", "GPU草地株数"), ("grass_bender_count", "草地扰动源"),
            ("local_shadow_lights", "局部阴影灯"), ("gpu_combat_hud_count", "GPU 血条"),
            ("footprint_count", "脚印"), ("spring_bone_units", "弹簧骨骼单位"),
            ("floating_text_active", "战斗飘字"), ("distortion_active_count", "屏幕扭曲"),
            ("unit_fx_active_count", "单位状态"), ("grass_near_count", "草丛近 LOD"),
            ("grass_far_count", "草丛远 LOD"),
        ) if key in row]
        for key, title in (("rain_puddle_strength", "雨水积水"), ("snow_cover_strength", "积雪")):
            if key in row:
                stats.append(f"{title} {row[key]:.0%}")
        if "reverb_preset" in row:
            preset = row["reverb_preset"]
            names = ("none", "open_field", "cathedral", "cavern", "forest")
            stats.append("混响 " + (names[int(preset)] if preset in range(5) else "未知"))
        for key, title in (("ssgi_active", "SSGI"), ("cloud_shadow_active", "云影"),
                           ("ssr_active", "SSR"), ("grass_active", "GPU草地"), ("sequencer_playing", "序列播放")):
            if key in row:
                stats.append(title + (" 开" if row[key] else " 关"))
        if stats:
            self.cards["stats"].setText(" · ".join(stats))
        summary = _p6_summary(row)
        if summary:
            self.p6_status.setText(summary)
        passes = row.get("pass_timings_us", {})
        if "pass_timings_us" in row or row.get("gpu_timer_valid") is False:
            self.pass_bar.timings = {} if row.get("gpu_timer_valid") is False else passes
            self.pass_bar.update()
        labels = {"grass": "GPU草地 (grass)", "local_shadow": "局部阴影 (local_shadow)",
                  "combat_hud": "GPU 血条 (combat_hud)", "float_text": "战斗飘字 (float_text)",
                  "refract_shell": "折射壳体 (refract_shell)", "gpu_movers": "GPU 运动体 (gpu_movers)",
                  "distortion": "屏幕扭曲 (distortion)"}
        details = [f"{labels.get(name, name)} {us / 1000:.3f} ms" for name, us in passes.items()]
        if row.get("gpu_timer_valid") is False:
            details = ["GPU 计时无效"]
        elif details or "gpu_total_us" in row or "gpu_pass_us" in row:
            fallback = sum(passes.values()) if "pass_timings_us" in row else row.get("gpu_pass_us", 0)
            total = row.get("gpu_total_us", fallback)
            details.insert(0, f"GPU 合计 {total / 1000:.3f} ms")
        if details or "pass_timings_us" in row:
            self.cards["passes"].setText("\n".join(details) or "—")
            self.cards["passes"].setToolTip("\n".join(details))
        diag = self.performance_diagnostics()
        summary_parts = [f"最近 {len(self.history)} 次采样"]
        if "gpu_pass_us_p50" in row and "gpu_pass_us_p95" in row:
            summary_parts.append(f"GPU帧时 P50/P95 {row['gpu_pass_us_p50']:.0f}/{row['gpu_pass_us_p95']:.0f}us")
        if "va_mb" in row:
            summary_parts.append(f"VA {row['va_mb']:.1f} MB")
        if "sync_checksum_hex" in row:
            summary_parts.append(f"Sync {row['sync_checksum_hex']}")
        summary_parts.extend(diag["alerts"])
        self.metrics.setText(" · ".join(summary_parts))
        if diag["severity"] >= 2:
            self.metrics.setStyleSheet("color: #F87171; font-weight: 600;")
        else:
            self.metrics.setStyleSheet("")
        if self.telemetry_charts is not None and (
            any(key in row for key in ("frame_ms", "pass_timings_us", "gpu_timer_valid",
                                       "gpu_total_us", "gpu_pass_us_p50", "active_particles"))
        ):
            self.telemetry_charts.push_sample(row)
        self.telemetry.emit(row)

    update_profiler = update_telemetry

    def performance_diagnostics(self):
        row = self.history[-1] if self.history else {}
        timings = row.get("pass_timings_us", {})
        if row.get("gpu_timer_valid") is False:
            timings = {}
        alerts = []
        if row.get("vram_budget_mb") and row.get("vram_mb", 0) > row["vram_budget_mb"]:
            alerts.append("显存超出预算")
        if _va_warning(row):
            alerts.append("VA-Guard 虚拟地址空间不足")
        if row.get("render_mutation_violations"):
            alerts.append("渲染期间检测到逻辑状态写入")
        return {"top_pass": max(timings, key=timings.get, default=None),
                "severity": 2 if alerts else 0, "alerts": alerts}

    def build_performance_audit(self) -> Dict[str, Any]:
        diagnostics = self.performance_diagnostics()
        samples = list(self.history)
        resolution_metrics = QtRenderTelemetryCharts.resolution_metrics(samples) if QtRenderTelemetryCharts is not None else {}
        return {"schema": "studio.render_performance_audit.v1", "sample_count": len(samples),
                "diagnostics": diagnostics, "resolution_metrics": resolution_metrics,
                "latest": dict(samples[-1]) if samples else {}, "samples": samples}

    def export_performance_audit(self, path: str, fmt: Optional[str] = None) -> bool:
        target = Path(path)
        format_name = (fmt or target.suffix.lstrip(".") or "json").lower()
        audit = self.build_performance_audit()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if format_name in {"md", "markdown"}:
                diagnostics = audit["diagnostics"]
                lines = ["# 实机性能报告", "", f"- 采样数: {audit['sample_count']}", f"- 告警等级: {diagnostics['severity']}",
                         f"- 最耗时阶段: {diagnostics.get('top_pass') or '无'}", "", "## 告警"]
                lines.extend(f"- {alert}" for alert in diagnostics["alerts"] or ["无告警"])
                lines.extend(["", "## 分辨率统计", "", "| 分辨率 | P50 ms | P95 ms | P99 ms | FPS 样本数 |", "|---|---:|---:|---:|---:|"])
                for label, metrics in audit["resolution_metrics"].items():
                    lines.append(f"| {label} | {metrics['p50_ms']:.3f} | {metrics['p95_ms']:.3f} | {metrics['p99_ms']:.3f} | {len(metrics['fps'])} |")
                target.write_text("\n".join(lines) + "\n", encoding="utf-8")
            else:
                target.write_text(json.dumps(audit, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
            return True
        except (OSError, TypeError, ValueError):
            return False

    def save_performance_audit_json(self, path: str) -> bool:
        return self.export_performance_audit(path, "json")

    def save_performance_audit_markdown(self, path: str) -> bool:
        return self.export_performance_audit(path, "markdown")

    def _choose_export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "导出遥测报告", "telemetry.json", "JSON (*.json);;Markdown (*.md)")
        if path and not self.export_performance_audit(path):
            self.bridge_status.emit("遥测报告导出失败，请检查路径和写入权限。")

    def cleanup(self):
        if self._closed:
            return
        self._closed = True
        self.set_bridge(None)
        cleanup = getattr(self.telemetry_charts, "cleanup", None)
        if callable(cleanup):
            cleanup()

    stop_timers = cleanup
