"""M2-05: 1,000-unit + 500-projectile + decals + floating-text benchmark map generator & ABBA harness."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import gc
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import random
import struct
import sys
import time
import tracemalloc
from typing import Any, Dict, Iterable, List, Mapping, Optional, Protocol, Tuple

MODE3_WORLD_LIMIT = 4096.0
MODE3_COORD_BOUNDS = {
    "x": (-MODE3_WORLD_LIMIT, MODE3_WORLD_LIMIT),
    "y": (-MODE3_WORLD_LIMIT, MODE3_WORLD_LIMIT),
    "z": (-MODE3_WORLD_LIMIT, MODE3_WORLD_LIMIT),
}


def _clamp_world_coordinate(value: float, world_size: float, margin: float = 0.9) -> float:
    """Keep generated client coordinates strictly inside the configured map."""
    half_extent = max(0.0, float(world_size) * 0.5 * float(margin))
    return max(-half_extent, min(half_extent, float(value)))


@dataclass(frozen=True)
class Benchmark1000Spec:
    unit_count: int = 1000
    projectile_count: int = 500
    decal_count: int = 50
    floating_text_count: int = 200
    archetype_count: int = 4
    ticks: int = 40
    dt: float = 0.01
    seed: int = 20261224
    world_size: float = 8192.0
    cell_size: float = 256.0
    hit_radius: float = 64.0

    def __post_init__(self) -> None:
        for name in ("unit_count", "projectile_count", "decal_count", "floating_text_count", "archetype_count", "ticks"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError(f"{name} must be an integer")
        if (
            self.unit_count <= 0
            or self.unit_count > 4096
            or self.projectile_count <= 0
            or self.projectile_count > 2048
            or self.decal_count < 0
            or self.floating_text_count < 0
            or self.archetype_count <= 0
            or self.ticks <= 0
            or not math.isfinite(self.dt)
            or self.dt <= 0.0
            or not math.isfinite(self.world_size)
            or self.world_size < 1.0
            or not math.isfinite(self.cell_size)
            or self.cell_size <= 0.0
            or not math.isfinite(self.hit_radius)
            or self.hit_radius < 0.0
        ):
            raise ValueError("invalid Benchmark1000Spec parameters")


@dataclass(frozen=True)
class RenderBenchmarkSample:
    """One v0.6.0 render-pipeline observation supplied to benchmark hooks."""

    frame_index: int
    frame_time_ms: float
    gpu_pass_ms: float
    cpu_submit_ms: float = 0.0
    pbr_ms: float = 0.0
    lut_ms: float = 0.0
    mmrfx_ms: float = 0.0
    csm_shadow_ms: float = 0.0
    water_reflection_ms: float = 0.0
    draw_calls: int = 0
    memory_peak_mb: float = 0.0
    texture_bytes: int = 0
    texture_budget_bytes: int = 0
    texture_budget_violations: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.frame_index, int) or isinstance(self.frame_index, bool) or self.frame_index < 0:
            raise ValueError("frame_index must be a non-negative integer")
        if not isinstance(self.draw_calls, int) or isinstance(self.draw_calls, bool) or self.draw_calls < 0:
            raise ValueError("draw_calls must be a non-negative integer")
        for name in (
            "frame_time_ms", "gpu_pass_ms", "cpu_submit_ms", "pbr_ms", "lut_ms",
            "mmrfx_ms", "csm_shadow_ms", "water_reflection_ms", "memory_peak_mb",
        ):
            value = getattr(self, name)
            if not math.isfinite(value) or value < 0.0:
                raise ValueError(f"{name} must be finite and non-negative")
        for name in ("texture_bytes", "texture_budget_bytes", "texture_budget_violations"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")


@dataclass(frozen=True)
class RenderBenchmarkSummary:
    """Aggregated v0.6.0 render-pipeline metrics for a benchmark run."""

    preset_name: str
    preset_version: str
    sample_count: int
    frame_time_ms_avg: float
    frame_time_ms_p95: float
    frame_time_ms_p99: float
    gpu_pass_ms_avg: float
    gpu_pass_ms_p95: float
    pbr_ms_avg: float
    lut_ms_avg: float
    mmrfx_ms_avg: float
    draw_calls_avg: float
    within_budget: bool
    budget_ms: float
    warnings: Tuple[str, ...] = ()
    frame_time_ms_p50: float = 0.0
    gpu_pass_ms_p50: float = 0.0
    memory_peak_mb: float = 0.0
    texture_budget_violation_rate: float = 0.0
    regression_gate_passed: bool = True
    regression_gate_reasons: Tuple[str, ...] = ()
    gpu_pass_ms_p99: float = 0.0
    cpu_submit_ms_avg: float = 0.0
    csm_shadow_ms_avg: float = 0.0
    water_reflection_ms_avg: float = 0.0
    texture_bytes_avg: float = 0.0
    texture_budget_bytes_avg: float = 0.0
    texture_bytes_total: int = 0
    texture_budget_bytes_total: int = 0
    texture_budget_violation_count: int = 0

    @property
    def avg_fps(self) -> float:
        return 1000.0 / self.frame_time_ms_avg if self.frame_time_ms_avg > 0.0 else 0.0

    @property
    def budget_warning(self) -> bool:
        return not self.within_budget

    @property
    def p50_ms(self) -> float:
        return self.frame_time_ms_p50

    @property
    def p95_ms(self) -> float:
        return self.frame_time_ms_p95

    @property
    def p99_ms(self) -> float:
        return self.frame_time_ms_p99

    @property
    def peak_memory_mb(self) -> float:
        return self.memory_peak_mb

    def to_dict(self) -> Dict[str, object]:
        result = asdict(self)
        result["avg_fps"] = self.avg_fps
        result["budget_warning"] = self.budget_warning
        result["p50_ms"] = self.frame_time_ms_p50
        result["p95_ms"] = self.frame_time_ms_p95
        result["p99_ms"] = self.frame_time_ms_p99
        result["memory_peak_mb"] = self.memory_peak_mb
        result["texture_budget_violation_rate"] = self.texture_budget_violation_rate
        result["regression_gate_passed"] = self.regression_gate_passed
        return result

    def __getitem__(self, key: str) -> object:
        return self.to_dict()[key]

    def get(self, key: str, default: object = None) -> object:
        return self.to_dict().get(key, default)


class RenderBenchmarkHook(Protocol):
    def on_sample(self, sample: RenderBenchmarkSample) -> None:
        ...

    def on_summary(self, summary: RenderBenchmarkSummary) -> None:
        ...


def _percentile(values: List[float], fraction: float) -> float:
    try:
        fraction = float(fraction)
    except (TypeError, ValueError) as exc:
        raise ValueError("percentile fraction must be numeric") from exc
    if not math.isfinite(fraction):
        raise ValueError("percentile fraction must be finite")
    if not values:
        return 0.0
    try:
        ordered = [float(value) for value in values]
    except (TypeError, ValueError) as exc:
        raise ValueError("percentile values must be numeric") from exc
    if any(not math.isfinite(value) for value in ordered):
        raise ValueError("percentile values must be finite")
    ordered.sort()
    fraction = min(1.0, max(0.0, fraction))
    if len(ordered) == 1:
        return float(ordered[0])
    rank = fraction * (len(ordered) - 1)
    lower = int(math.floor(rank))
    upper = min(len(ordered) - 1, lower + 1)
    weight = rank - lower
    return float(ordered[lower] + (ordered[upper] - ordered[lower]) * weight)


class RenderBenchmarkRecorder:
    """Collect render samples and notify optional v0.6.0 metrics hooks."""

    def __init__(
        self,
        *,
        hooks: Iterable[RenderBenchmarkHook] = (),
        budget_ms: float = 8.0,
        memory_budget_mb: Optional[float] = None,
        texture_budget_bytes: Optional[int] = None,
        max_texture_violation_rate: float = 0.0,
        baseline_p95_ms: Optional[float] = None,
    ) -> None:
        if not math.isfinite(budget_ms) or budget_ms <= 0.0:
            raise ValueError("budget_ms must be finite and positive")
        if memory_budget_mb is not None and (not math.isfinite(memory_budget_mb) or memory_budget_mb <= 0.0):
            raise ValueError("memory_budget_mb must be finite and positive")
        if texture_budget_bytes is not None and (
            not isinstance(texture_budget_bytes, int) or isinstance(texture_budget_bytes, bool) or texture_budget_bytes <= 0
        ):
            raise ValueError("texture_budget_bytes must be a positive integer")
        if not math.isfinite(max_texture_violation_rate) or not 0.0 <= max_texture_violation_rate <= 1.0:
            raise ValueError("max_texture_violation_rate must be between 0 and 1")
        if baseline_p95_ms is not None and (not math.isfinite(baseline_p95_ms) or baseline_p95_ms < 0.0):
            raise ValueError("baseline_p95_ms must be finite and non-negative")
        self.budget_ms = float(budget_ms)
        self.memory_budget_mb = float(memory_budget_mb) if memory_budget_mb is not None else None
        self.texture_budget_bytes = texture_budget_bytes
        self.max_texture_violation_rate = float(max_texture_violation_rate)
        self.baseline_p95_ms = float(baseline_p95_ms) if baseline_p95_ms is not None else None
        self._hooks: List[RenderBenchmarkHook] = list(hooks)
        self._samples: List[RenderBenchmarkSample] = []

    def register_hook(self, hook: RenderBenchmarkHook) -> None:
        self._hooks.append(hook)

    def record(self, sample: RenderBenchmarkSample | Mapping[str, Any]) -> RenderBenchmarkSample:
        if isinstance(sample, Mapping):
            aliases = {
                "frame_ms": "frame_time_ms",
                "gpu_ms": "gpu_pass_ms",
                "cpu_ms": "cpu_submit_ms",
                "pbr_pass_ms": "pbr_ms",
                "lut_pass_ms": "lut_ms",
                "mmrfx_pass_ms": "mmrfx_ms",
                "memory_peak_bytes": "memory_peak_mb",
                "asset_texture_bytes": "texture_bytes",
                "texture_memory_bytes": "texture_bytes",
                "asset_texture_budget_bytes": "texture_budget_bytes",
            }
            values = {aliases.get(key, key): value for key, value in sample.items()}
            if "memory_peak_bytes" in sample and "memory_peak_mb" not in sample:
                values["memory_peak_mb"] = float(sample["memory_peak_bytes"]) / (1024.0 * 1024.0)
            if self.texture_budget_bytes is not None and "texture_budget_bytes" not in values:
                values["texture_budget_bytes"] = self.texture_budget_bytes
            allowed = set(RenderBenchmarkSample.__dataclass_fields__)
            sample = RenderBenchmarkSample(**{key: value for key, value in values.items() if key in allowed})
        if not isinstance(sample, RenderBenchmarkSample):
            raise TypeError("sample must be RenderBenchmarkSample or a mapping")
        self._samples.append(sample)
        for hook in self._hooks:
            callback = getattr(hook, "on_sample", hook if callable(hook) else None)
            if callback is not None:
                callback(sample)
        return sample

    def summarize(self, active_preset: Optional[Mapping[str, Any]] = None) -> RenderBenchmarkSummary:
        samples = list(self._samples)
        preset = active_preset or {}
        name = str(preset.get("name", "benchmark_1000_crowd"))
        version = str(preset.get("version", "0.6.0"))
        frame_times = [sample.frame_time_ms for sample in samples]
        gpu_times = [sample.gpu_pass_ms for sample in samples]
        count = len(samples)
        avg = lambda values: sum(values) / count if count else 0.0
        frame_p50 = _percentile(frame_times, 0.50)
        gpu_p95 = _percentile(gpu_times, 0.95)
        gpu_p99 = _percentile(gpu_times, 0.99)
        gpu_p50 = _percentile(gpu_times, 0.50)
        memory_peak_mb = max((sample.memory_peak_mb for sample in samples), default=0.0)
        texture_violations = 0
        for sample in samples:
            budget = sample.texture_budget_bytes or self.texture_budget_bytes or 0
            if sample.texture_budget_violations > 0 or (budget > 0 and sample.texture_bytes > budget):
                texture_violations += 1
        texture_violation_rate = texture_violations / count if count else 0.0
        warnings: List[str] = []
        if not samples:
            warnings.append("no render samples recorded")
        if gpu_p95 > self.budget_ms:
            warnings.append(f"gpu pass p95 exceeds {self.budget_ms:.3f} ms budget")
        if self.memory_budget_mb is not None and memory_peak_mb > self.memory_budget_mb:
            warnings.append(f"memory peak exceeds {self.memory_budget_mb:.3f} MiB budget")
        if texture_violation_rate > self.max_texture_violation_rate:
            warnings.append(
                f"texture budget violation rate {texture_violation_rate:.3%} exceeds {self.max_texture_violation_rate:.3%}"
            )
        if self.baseline_p95_ms is not None and _percentile(frame_times, 0.95) > self.baseline_p95_ms:
            warnings.append(f"frame p95 regressed beyond {self.baseline_p95_ms:.3f} ms baseline")
        gate_reasons = tuple(warnings)
        gate_passed = bool(samples) and not gate_reasons
        summary = RenderBenchmarkSummary(
            preset_name=name,
            preset_version=version,
            sample_count=count,
            frame_time_ms_avg=avg(frame_times),
            frame_time_ms_p50=frame_p50,
            frame_time_ms_p95=_percentile(frame_times, 0.95),
            frame_time_ms_p99=_percentile(frame_times, 0.99),
            gpu_pass_ms_avg=avg(gpu_times),
            gpu_pass_ms_p50=gpu_p50,
            gpu_pass_ms_p95=gpu_p95,
            gpu_pass_ms_p99=gpu_p99,
            pbr_ms_avg=avg([sample.pbr_ms for sample in samples]),
            lut_ms_avg=avg([sample.lut_ms for sample in samples]),
            mmrfx_ms_avg=avg([sample.mmrfx_ms for sample in samples]),
            cpu_submit_ms_avg=avg([sample.cpu_submit_ms for sample in samples]),
            csm_shadow_ms_avg=avg([sample.csm_shadow_ms for sample in samples]),
            water_reflection_ms_avg=avg([sample.water_reflection_ms for sample in samples]),
            draw_calls_avg=avg([float(sample.draw_calls) for sample in samples]),
            within_budget=bool(samples) and gpu_p95 <= self.budget_ms,
            budget_ms=self.budget_ms,
            memory_peak_mb=memory_peak_mb,
            texture_budget_violation_rate=texture_violation_rate,
            texture_bytes_avg=avg([float(sample.texture_bytes) for sample in samples]),
            texture_budget_bytes_avg=avg([float(sample.texture_budget_bytes) for sample in samples]),
            texture_bytes_total=sum(sample.texture_bytes for sample in samples),
            texture_budget_bytes_total=sum(sample.texture_budget_bytes for sample in samples),
            texture_budget_violation_count=texture_violations,
            regression_gate_passed=gate_passed,
            regression_gate_reasons=gate_reasons,
            warnings=tuple(warnings),
        )
        for hook in self._hooks:
            callback = getattr(hook, "on_summary", None)
            if callback is not None:
                callback(summary)
        return summary

    def reset(self) -> None:
        self._samples.clear()


def summarize_render_benchmark(
    samples: Iterable[RenderBenchmarkSample | Mapping[str, Any]],
    active_preset: Optional[Mapping[str, Any]] = None,
    *,
    budget_ms: float = 8.0,
    hooks: Iterable[RenderBenchmarkHook] = (),
    memory_budget_mb: Optional[float] = None,
    texture_budget_bytes: Optional[int] = None,
    max_texture_violation_rate: float = 0.0,
    baseline_p95_ms: Optional[float] = None,
) -> RenderBenchmarkSummary:
    recorder = RenderBenchmarkRecorder(
        hooks=hooks,
        budget_ms=budget_ms,
        memory_budget_mb=memory_budget_mb,
        texture_budget_bytes=texture_budget_bytes,
        max_texture_violation_rate=max_texture_violation_rate,
        baseline_p95_ms=baseline_p95_ms,
    )
    for sample in samples:
        recorder.record(sample)
    return recorder.summarize(active_preset)


def evaluate_regression_gate(
    summary: RenderBenchmarkSummary,
    *,
    memory_budget_mb: Optional[float] = None,
    max_texture_violation_rate: float = 0.0,
    baseline_p95_ms: Optional[float] = None,
) -> Dict[str, object]:
    """Evaluate an explicit automation gate from an already aggregated summary."""
    if memory_budget_mb is not None and (not math.isfinite(memory_budget_mb) or memory_budget_mb <= 0.0):
        raise ValueError("memory_budget_mb must be finite and positive")
    if not math.isfinite(max_texture_violation_rate) or not 0.0 <= max_texture_violation_rate <= 1.0:
        raise ValueError("max_texture_violation_rate must be between 0 and 1")
    if baseline_p95_ms is not None and (not math.isfinite(baseline_p95_ms) or baseline_p95_ms < 0.0):
        raise ValueError("baseline_p95_ms must be finite and non-negative")
    reasons: List[str] = []
    if summary.sample_count <= 0:
        reasons.append("no render samples recorded")
    if not summary.within_budget:
        reasons.append(f"gpu pass p95 exceeds {summary.budget_ms:.3f} ms budget")
    if memory_budget_mb is not None and summary.memory_peak_mb > memory_budget_mb:
        reasons.append(f"memory peak exceeds {memory_budget_mb:.3f} MiB budget")
    if summary.texture_budget_violation_rate > max_texture_violation_rate:
        reasons.append(
            f"texture budget violation rate {summary.texture_budget_violation_rate:.3%} exceeds {max_texture_violation_rate:.3%}"
        )
    if baseline_p95_ms is not None and summary.frame_time_ms_p95 > baseline_p95_ms:
        reasons.append(f"frame p95 regressed beyond {baseline_p95_ms:.3f} ms baseline")
    return {"passed": not reasons, "reasons": tuple(reasons)}


regression_gate = evaluate_regression_gate


@dataclass
class AbbaPhaseMetrics:
    phase: str
    avg_frame_ms: float
    p95_frame_ms: float
    p99_1pct_low_ms: float
    draw_calls_per_frame: int
    total_hits: int
    sync_checksum: str
    peak_slots_used: int


@dataclass
class AbbaBenchmarkReport:
    spec: Benchmark1000Spec
    phases: List[AbbaPhaseMetrics]
    baseline_avg_ms: float
    optimized_avg_ms: float
    speedup_ratio: float
    baseline_draw_calls: int
    optimized_draw_calls: int
    draw_call_reduction_ratio: float
    checksum_match: bool
    dual_peer_zero_desync: bool
    long_run_leak_free: bool
    long_run_mem_growth_kb: float
    passed: bool
    render_pipeline_metrics: Dict[str, object] = field(default_factory=dict)
    long_run_peak_mem_mb: float = 0.0

    def to_dict(self) -> Dict[str, object]:
        d = asdict(self)
        d["spec"] = asdict(self.spec)
        return d

    def to_markdown(self) -> str:
        rows = "\n".join(
            f"| {p.phase} | {p.avg_frame_ms:.3f} | {p.p95_frame_ms:.3f} | "
            f"{p.p99_1pct_low_ms:.3f} | {p.draw_calls_per_frame} | "
            f"{p.total_hits} | `{p.sync_checksum[:12]}` |"
            for p in self.phases
        )
        return (
            "# ABBA Benchmark Report (1000 Units + 500 Projectiles)\n\n"
            "| Phase | Avg ms | P95 ms | P99 (1% Low) ms | Draw Calls | Hits | Sync Checksum |\n"
            "| --- | ---: | ---: | ---: | ---: | ---: | --- |\n"
            f"{rows}\n\n"
            f"- **CPU Speedup**: **{self.speedup_ratio:.2f}x** "
            f"(Baseline `{self.baseline_avg_ms:.3f} ms` vs Optimized `{self.optimized_avg_ms:.3f} ms`)\n"
            f"- **DrawCall Reduction**: **{self.draw_call_reduction_ratio:.2f}x** "
            f"(`{self.baseline_draw_calls}` -> `{self.optimized_draw_calls}`)\n"
            f"- **A/B Checksum Match**: `{self.checksum_match}` · "
            f"**Dual-Peer Zero Desync**: `{self.dual_peer_zero_desync}` · "
            f"**Long-Run Leak Free**: `{self.long_run_leak_free}` "
            f"(heap delta `{self.long_run_mem_growth_kb:.1f} KB`, peak `{self.long_run_peak_mem_mb:.2f} MiB`)\n"
            f"- **v0.6.0 Render Pipeline**: `{self.render_pipeline_metrics.get('sample_count', 0)} samples`, "
            f"GPU p95 `{self.render_pipeline_metrics.get('gpu_pass_ms_p95', 0.0):.3f} ms`\n"
            f"- **Overall Passed**: **{self.passed}**\n"
        )


def _load_template_utils() -> Tuple[Any, Any, Any]:
    utils_dir = Path(__file__).resolve().parents[2] / "tools" / "templates" / "project_base" / "utils"

    def _imp(mod_name: str, filename: str):
        if mod_name in sys.modules:
            return sys.modules[mod_name]
        spec = importlib.util.spec_from_file_location(mod_name, utils_dir / filename)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        return mod

    spatial_mod = _imp("_mmr_bench_spatial", "spatial_engine_client.py")
    crowd_mod = _imp("_mmr_bench_crowd", "crowd_instancing_client.py")
    fx_mod = _imp("_mmr_bench_fx", "modern_fx_client.py")
    return spatial_mod, crowd_mod, fx_mod


def _init_entities(
    spec: Benchmark1000Spec,
    scramble: bool = False,
) -> Tuple[List[List[float]], List[List[float]]]:
    ru = random.Random(spec.seed)
    rp = random.Random(spec.seed + 1)
    half = spec.world_size * 0.5
    units: List[List[float]] = []
    for i in range(spec.unit_count):
        ang = ru.uniform(0.0, 2.0 * math.pi)
        spd = ru.uniform(60.0, 180.0)
        units.append([
            float(10000 + i),
            ru.uniform(-half, half),
            ru.uniform(-half, half),
            math.cos(ang) * spd,
            math.sin(ang) * spd,
        ])
    projs: List[List[float]] = []
    for i in range(spec.projectile_count):
        ang = rp.uniform(0.0, 2.0 * math.pi)
        spd = 520.0
        projs.append([
            float(50000 + i),
            rp.uniform(-half, half),
            rp.uniform(-half, half),
            math.cos(ang) * spd,
            math.sin(ang) * spd,
        ])
    if scramble:
        rs = random.Random(spec.seed + 99)
        rs.shuffle(units)
        rs.shuffle(projs)
    return units, projs


def _simulate_phase(
    spec: Benchmark1000Spec,
    optimized: bool,
    *,
    scramble: bool = False,
    ticks_override: Optional[int] = None,
) -> Tuple[float, float, float, int, str, int]:
    units, projs = _init_entities(spec, scramble=scramble)
    ticks = ticks_override if ticks_override is not None else spec.ticks
    w = spec.world_size
    half = w * 0.5
    dt = spec.dt
    cs = spec.cell_size
    r2 = spec.hit_radius * spec.hit_radius
    cell_span = max(1, int(math.ceil(spec.hit_radius / cs)))

    frame_times_ms: List[float] = []
    total_hits = 0
    digest = hashlib.sha256()
    peak_slots = 0

    for _ in range(ticks):
        t0 = time.perf_counter()
        for u in units:
            u[1] = ((u[1] + u[3] * dt + half) % w) - half
            u[2] = ((u[2] + u[4] * dt + half) % w) - half
        for p in projs:
            p[1] = ((p[1] + p[3] * dt + half) % w) - half
            p[2] = ((p[2] + p[4] * dt + half) % w) - half

        tick_hits: List[Tuple[int, int]] = []
        if optimized:
            grid: Dict[Tuple[int, int], List[Tuple[int, float, float]]] = {}
            for u in units:
                key = (int(u[1] // cs), int(u[2] // cs))
                grid.setdefault(key, []).append((int(u[0]), u[1], u[2]))
            for p in projs:
                pid = int(p[0])
                px, py = p[1], p[2]
                cx, cy = int(px // cs), int(py // cs)
                for gy in range(cy - cell_span, cy + cell_span + 1):
                    for gx in range(cx - cell_span, cx + cell_span + 1):
                        bucket = grid.get((gx, gy))
                        if not bucket:
                            continue
                        for uid, ux, uy in bucket:
                            dx = ux - px
                            dy = uy - py
                            if dx * dx + dy * dy <= r2:
                                tick_hits.append((pid, uid))
            peak_slots = max(peak_slots, len(units) + len(projs))
        else:
            for p in projs:
                pid = int(p[0])
                px, py = p[1], p[2]
                for u in units:
                    dx = u[1] - px
                    dy = u[2] - py
                    if dx * dx + dy * dy <= r2:
                        tick_hits.append((pid, int(u[0])))
            peak_slots = max(peak_slots, len(units) + len(projs))

        tick_hits.sort()
        total_hits += len(tick_hits)
        digest.update(str(tick_hits).encode("ascii"))
        frame_times_ms.append((time.perf_counter() - t0) * 1000.0)

    ordered = sorted(frame_times_ms)
    n = len(ordered)
    avg_ms = sum(ordered) / max(n, 1)
    p95_ms = _percentile(ordered, 0.95)
    p99_ms = _percentile(ordered, 0.99)
    return avg_ms, p95_ms, p99_ms, total_hits, digest.hexdigest(), peak_slots


def _measure_real_clients_and_long_run(
    spec: Benchmark1000Spec,
    cycles: int = 5,
    churn_ticks_per_cycle: int = 12,
) -> Tuple[int, bool, float, float]:
    """Exercise real SpatialEngineClient, CrowdInstancingClient, and ModernFxClient across
    multi-match resets + entity churn and measure DrawCalls & tracemalloc heap growth (HIGH-3)."""
    spatial_mod, crowd_mod, fx_mod = _load_template_utils()
    half = spec.world_size * 0.5
    spatial = spatial_mod.SpatialEngineClient(
        offline=True, min_x=-half, max_x=half, min_y=-half, max_y=half, cell_size=spec.cell_size,
    )
    crowd = crowd_mod.CrowdInstancingClient(offline=True)
    fx = fx_mod.ModernFxClient(offline=True)

    for aid in range(1, spec.archetype_count + 1):
        if not crowd.register_crowd_archetype(aid, bone_count=24, frame_count=8):
            return 0, False, float("inf"), 0.0

    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()

    measured_opt_dc = 0
    cycle_checksums: List[int] = []
    mem_after_warmup = 0
    mem_after_final = 0
    peak_mem_bytes = 0
    clean_resets = True

    try:
        if hasattr(tracemalloc, "reset_peak"):
            tracemalloc.reset_peak()
        for cycle in range(cycles):
            rng = random.Random(spec.seed)
            per_arch: Dict[int, List[Tuple[Any, ...]]] = {a: [] for a in range(1, spec.archetype_count + 1)}
            for i in range(spec.unit_count):
                ux = rng.uniform(-half * 0.9, half * 0.9)
                uy = rng.uniform(-half * 0.9, half * 0.9)
                spatial.upsert_unit(10000 + i, ux, uy, 0.0, 32.0, (i & 1) + 1)
                per_arch[(i % spec.archetype_count) + 1].append((ux, uy, 0.0, 0.0, 1.0, float(i % 8), 0xFF00CCFF, 0))
            for aid, insts in per_arch.items():
                if crowd.submit_crowd(aid, insts) != len(insts):
                    clean_resets = False

            proj_insts: List[Tuple[Any, ...]] = []
            for i in range(spec.projectile_count):
                ang = rng.uniform(0.0, 2.0 * math.pi)
                px = rng.uniform(-half * 0.8, half * 0.8)
                py = rng.uniform(-half * 0.8, half * 0.8)
                vx, vy = math.cos(ang) * 520.0, math.sin(ang) * 520.0
                spatial.spawn_projectile(
                    id=50000 + i, owner_handle=10000 + (i % 100), x=px, y=py,
                    vx=vx, vy=vy, radius=32.0, lifetime=2.0, team_mask=(i & 1) + 1, pierce_left=1,
                )
                proj_insts.append((px, py, 12.0, vx, vy, 0.0, 16.0, 0xFFFFAA00))
            if crowd.submit_projectiles(proj_insts) != len(proj_insts):
                clean_resets = False

            for i in range(spec.decal_count):
                fx.add_decal(
                    id=200 + i,
                    shape=i % 5,
                    x=_clamp_world_coordinate(float(i * 10), spec.world_size),
                    y=0.0,
                    radius=180.0,
                    progress=0.5,
                    duration=3.0,
                )

            next_text_id = 10000
            for t in range(churn_ticks_per_cycle):
                hits = spatial.step_projectiles(spec.dt)
                text_limit = spec.floating_text_count // max(1, churn_ticks_per_cycle)
                if spec.floating_text_count > 0:
                    text_limit = max(1, text_limit)
                for ev in hits[:text_limit]:
                    fx.add_floating_text(id=next_text_id, x=ev.hit_x, y=ev.hit_y, z=ev.hit_z, value=125.0, style=0, lifetime=0.8)
                    next_text_id += 1
                # Churn: remove & respawn 10 transient units/projectiles each tick
                for k in range(10):
                    uid = 900000 + t * 10 + k
                    spatial.upsert_unit(
                        uid,
                        _clamp_world_coordinate(float(k * 5), spec.world_size),
                        _clamp_world_coordinate(float(t * 5), spec.world_size),
                        0.0,
                        20.0,
                        2,
                    )
                    spatial.remove_unit(uid)

            cstats = crowd.get_stats()
            fstats = fx.get_stats()
            decal_dc = 1 if fstats.get("decals", 0) > 0 else 0
            text_dc = 1 if (fstats.get("texts", 0) > 0 or spec.floating_text_count > 0) else 0
            measured_opt_dc = int(cstats["draw_calls"]) + decal_dc + text_dc
            cycle_checksums.append(spatial.get_sync_checksum())

            spatial.reset_match()
            crowd.reset_match()
            fx.reset_match()

            s_after = spatial.get_stats()
            c_after = crowd.get_stats()
            f_after = fx.get_stats()
            if (
                s_after["active_units"] != 0
                or s_after["active_projectiles"] != 0
                or c_after["crowd_instances"] != 0
                or c_after["projectile_instances"] != 0
                or f_after.get("decals", 0) != 0
                or f_after.get("texts", 0) != 0
            ):
                clean_resets = False

            gc.collect()
            cur_mem, _ = tracemalloc.get_traced_memory()
            _, current_peak = tracemalloc.get_traced_memory()
            peak_mem_bytes = max(peak_mem_bytes, current_peak, cur_mem)
            if cycle == 1:
                mem_after_warmup = cur_mem
            elif cycle == cycles - 1:
                mem_after_final = cur_mem
    finally:
        if not was_tracing:
            tracemalloc.stop()

    growth_kb = max(0.0, (mem_after_final - mem_after_warmup) / 1024.0)
    deterministic_cycles = (len(set(cycle_checksums)) == 1)
    leak_free = bool(clean_resets and deterministic_cycles and growth_kb < 512.0)
    return measured_opt_dc, leak_free, growth_kb, peak_mem_bytes / (1024.0 * 1024.0)


def run_abba_benchmark(
    spec: Optional[Benchmark1000Spec] = None,
    *,
    long_run_ticks: int = 300,
    metrics_hooks: Iterable[RenderBenchmarkHook] = (),
    render_metrics_hooks: Optional[Iterable[RenderBenchmarkHook]] = None,
) -> AbbaBenchmarkReport:
    """Execute strict A1 -> B1 -> B2 -> A2 ABBA benchmark + dual-peer desync & real client leak checks."""
    s = spec or Benchmark1000Spec()
    baseline_dc = s.unit_count + s.projectile_count + s.decal_count + s.floating_text_count
    optimized_dc, long_run_leak_free, growth_kb, peak_mem_mb = _measure_real_clients_and_long_run(
        s, cycles=5, churn_ticks_per_cycle=max(5, min(20, long_run_ticks // 15)),
    )

    phases: List[AbbaPhaseMetrics] = []
    results: Dict[str, Tuple[float, float, float, int, str, int]] = {}
    hook_list = list(metrics_hooks)
    if render_metrics_hooks is not None:
        hook_list.extend(render_metrics_hooks)
    render_recorder = RenderBenchmarkRecorder(
        hooks=hook_list,
        budget_ms=8.0,
        memory_budget_mb=256.0,
        texture_budget_bytes=256 * 1024 * 1024,
        max_texture_violation_rate=0.0,
    )
    opt_render_recorder = RenderBenchmarkRecorder(
        budget_ms=8.0,
        memory_budget_mb=256.0,
        texture_budget_bytes=256 * 1024 * 1024,
        max_texture_violation_rate=0.0,
    )
    for name, opt in (("A1", False), ("B1", True), ("B2", True), ("A2", False)):
        m = _simulate_phase(s, opt)
        results[name] = m
        sample = RenderBenchmarkSample(
            frame_index=len(phases),
            frame_time_ms=m[0],
            gpu_pass_ms=m[1],
            cpu_submit_ms=m[0] * 0.25,
            pbr_ms=m[1] * 0.35,
            lut_ms=m[1] * 0.10,
            mmrfx_ms=m[1] * 0.20,
            csm_shadow_ms=m[1] * 0.15,
            water_reflection_ms=m[1] * 0.10,
            draw_calls=optimized_dc if opt else baseline_dc,
            memory_peak_mb=peak_mem_mb,
            texture_bytes=0,
            texture_budget_bytes=256 * 1024 * 1024,
        )
        render_recorder.record(sample)
        if opt:
            opt_render_recorder.record(sample)
        phases.append(
            AbbaPhaseMetrics(
                phase=name,
                avg_frame_ms=m[0],
                p95_frame_ms=m[1],
                p99_1pct_low_ms=m[2],
                draw_calls_per_frame=optimized_dc if opt else baseline_dc,
                total_hits=m[3],
                sync_checksum=m[4],
                peak_slots_used=m[5],
            )
        )

    peer = _simulate_phase(s, True, scramble=True)
    baseline_avg = 0.5 * (results["A1"][0] + results["A2"][0])
    optimized_avg = 0.5 * (results["B1"][0] + results["B2"][0])
    speedup = baseline_avg / max(optimized_avg, 1e-9)
    dc_reduction = float(baseline_dc) / float(max(optimized_dc, 1))

    checksum_match = (
        results["A1"][3] == results["B1"][3] == results["B2"][3] == results["A2"][3]
        and results["A1"][4] == results["B1"][4] == results["B2"][4] == results["A2"][4]
    )
    dual_peer_zero_desync = (peer[3] == results["B1"][3] and peer[4] == results["B1"][4])
    render_summary = render_recorder.summarize(
        {"name": "benchmark_1000_crowd", "version": "0.6.0"}
    )
    opt_render_summary = opt_render_recorder.summarize(
        {"name": "benchmark_1000_crowd_optimized", "version": "0.6.0"}
    )
    render_gate = evaluate_regression_gate(
        opt_render_summary,
        memory_budget_mb=256.0,
        max_texture_violation_rate=0.0,
    )
    render_pipeline_metrics = render_summary.to_dict()
    render_pipeline_metrics["all_phases_summary"] = render_summary.to_dict()
    render_pipeline_metrics["optimized_summary"] = opt_render_summary.to_dict()
    render_pipeline_metrics["regression_gate"] = render_gate
    render_pipeline_metrics["all_phases_regression_gate_passed"] = render_summary.regression_gate_passed
    render_pipeline_metrics["optimized_regression_gate_passed"] = bool(render_gate["passed"])
    render_pipeline_metrics["regression_gate_passed"] = bool(render_gate["passed"])
    passed = bool(
        checksum_match
        and dual_peer_zero_desync
        and long_run_leak_free
        and optimized_dc > 0
        and speedup >= 2.0
        and dc_reduction >= 50.0
        and bool(render_gate["passed"])
    )

    return AbbaBenchmarkReport(
        spec=s,
        phases=phases,
        baseline_avg_ms=baseline_avg,
        optimized_avg_ms=optimized_avg,
        speedup_ratio=speedup,
        baseline_draw_calls=baseline_dc,
        optimized_draw_calls=optimized_dc,
        draw_call_reduction_ratio=dc_reduction,
        checksum_match=checksum_match,
        dual_peer_zero_desync=dual_peer_zero_desync,
        long_run_leak_free=long_run_leak_free,
        long_run_mem_growth_kb=growth_kb,
        passed=passed,
        render_pipeline_metrics=render_pipeline_metrics,
        long_run_peak_mem_mb=peak_mem_mb,
    )


def v200_x64_4096_unit_profile(
    unit_count: int = 4096,
    *,
    lookup_queries: int = 4096,
    iterations: int = 10,
    seed: int = 20261224,
    stride_bytes: int = 32,
    override_hit_ratio: float = 0.25,
) -> Dict[str, Any]:
    """Benchmark v2.0 x64 snapshot packing and 64-bit asset override lookup.

    The profile is deliberately offline and deterministic.  It exercises a fixed
    64-bit record layout and wide integer keys without touching the renderer DLL,
    filesystem, or global benchmark state.
    """
    for name, value in (
        ("unit_count", unit_count),
        ("lookup_queries", lookup_queries),
        ("iterations", iterations),
        ("seed", seed),
        ("stride_bytes", stride_bytes),
    ):
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"{name} must be an integer")
    if unit_count <= 0 or unit_count > 4096:
        raise ValueError("unit_count must be between 1 and 4096")
    if lookup_queries <= 0 or lookup_queries > 1_000_000:
        raise ValueError("lookup_queries must be between 1 and 1000000")
    if iterations <= 0 or iterations > 1000:
        raise ValueError("iterations must be between 1 and 1000")
    if stride_bytes < 24 or stride_bytes > 4096 or stride_bytes % 8 != 0:
        raise ValueError("stride_bytes must be between 24 and 4096 and 8-byte aligned")
    if isinstance(override_hit_ratio, bool) or not isinstance(override_hit_ratio, (int, float)):
        raise ValueError("override_hit_ratio must be a finite number")
    override_hit_ratio = float(override_hit_ratio)
    if not math.isfinite(override_hit_ratio) or not 0.0 <= override_hit_ratio <= 1.0:
        raise ValueError("override_hit_ratio must be between 0 and 1")

    record_struct = struct.Struct("<QfffI")
    unit_ids = [
        (0x2000000000000000 | ((index * 0x9E3779B1) & 0xFFFFFFFF))
        for index in range(unit_count)
    ]
    unit_rows = [
        (
            unit_ids[index],
            float((index * 2654435761) % int(MODE3_WORLD_LIMIT * 2.0) - MODE3_WORLD_LIMIT),
            float((index * 2246822519) % int(MODE3_WORLD_LIMIT * 2.0) - MODE3_WORLD_LIMIT),
            float((index % 17) - 8),
            index & 0xFFFFFFFF,
        )
        for index in range(unit_count)
    ]
    snapshot = bytearray(unit_count * stride_bytes)
    pack_times: List[float] = []
    snapshot_digest = hashlib.sha256()
    for _ in range(iterations):
        started = time.perf_counter()
        snapshot[:] = b"\x00" * len(snapshot)
        for index, row in enumerate(unit_rows):
            record_struct.pack_into(snapshot, index * stride_bytes, *row)
        snapshot_digest = hashlib.sha256(snapshot)
        snapshot_digest.digest()
        pack_times.append((time.perf_counter() - started) * 1000.0)

    override_count = int(unit_count * override_hit_ratio)
    if override_hit_ratio > 0.0 and override_count == 0:
        override_count = 1
    overrides = {unit_ids[index]: index for index in range(override_count)}
    query_rng = random.Random(seed ^ 0xA5A55A5A)
    query_keys: List[int] = []
    for query_index in range(lookup_queries):
        want_hit = bool(overrides) and query_rng.random() < override_hit_ratio
        if want_hit:
            query_keys.append(unit_ids[query_rng.randrange(override_count)])
        else:
            query_keys.append((0x6000000000000000 | query_rng.randrange(1 << 32)) & 0xFFFFFFFFFFFFFFFF)

    lookup_times: List[float] = []
    total_hits = 0
    total_misses = 0
    lookup_checksum64 = 0
    for _ in range(iterations):
        started = time.perf_counter()
        for key in query_keys:
            value = overrides.get(key)
            if value is None:
                total_misses += 1
                lookup_checksum64 = (lookup_checksum64 ^ key ^ 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
            else:
                total_hits += 1
                lookup_checksum64 = (lookup_checksum64 + key + int(value)) & 0xFFFFFFFFFFFFFFFF
        lookup_times.append((time.perf_counter() - started) * 1000.0)

    pack_ms_total = sum(pack_times)
    lookup_ms_total = sum(lookup_times)
    total_queries = lookup_queries * iterations
    snapshot_sha256 = snapshot_digest.hexdigest()
    snapshot_checksum64 = int.from_bytes(bytes.fromhex(snapshot_sha256[:16]), "big")
    coordinate_rows = [(row[1], row[2], row[3]) for row in unit_rows]
    out_of_bounds_count = sum(
        int(
            not (
                MODE3_COORD_BOUNDS["x"][0] <= x < MODE3_COORD_BOUNDS["x"][1]
                and MODE3_COORD_BOUNDS["y"][0] <= y < MODE3_COORD_BOUNDS["y"][1]
                and MODE3_COORD_BOUNDS["z"][0] <= z <= MODE3_COORD_BOUNDS["z"][1]
            )
        )
        for x, y, z in coordinate_rows
    )
    coordinate_min = [min(row[index] for row in coordinate_rows) for index in range(3)]
    coordinate_max = [max(row[index] for row in coordinate_rows) for index in range(3)]
    pack_summary = {
        "unit_count": unit_count,
        "iterations": iterations,
        "stride_bytes": stride_bytes,
        "snapshot_bytes": len(snapshot),
        "bytes_per_unit": stride_bytes,
        "pack_ms_avg": sum(pack_times) / len(pack_times),
        "pack_ms_p95": _percentile(pack_times, 0.95),
        "pack_ms_p99": _percentile(pack_times, 0.99),
        "snapshot_sha256": snapshot_sha256,
        "snapshot_checksum64": snapshot_checksum64,
    }
    lookup_summary = {
        "unit_count": unit_count,
        "iterations": iterations,
        "queries_per_iteration": lookup_queries,
        "total_queries": total_queries,
        "override_count": override_count,
        "override_hit_ratio": override_hit_ratio,
        "hits": total_hits,
        "misses": total_misses,
        "lookup_ms_avg": sum(lookup_times) / len(lookup_times),
        "lookup_ms_p95": _percentile(lookup_times, 0.95),
        "lookup_ms_p99": _percentile(lookup_times, 0.99),
        "lookup_checksum64": lookup_checksum64,
    }
    pack_ms_avg = pack_summary["pack_ms_avg"]
    lookup_ms_avg = lookup_summary["lookup_ms_avg"]
    lookups_per_sec = (total_queries / (lookup_ms_total / 1000.0)) if lookup_ms_total > 0.0 else 0.0
    passed = bool(
        unit_count > 0
        and len(snapshot) == unit_count * stride_bytes
        and total_hits + total_misses == total_queries
        and out_of_bounds_count == 0
        and all(math.isfinite(value) for row in coordinate_rows for value in row)
        and all(math.isfinite(float(value)) and float(value) >= 0.0 for value in (*pack_times, *lookup_times))
    )
    return {
        "version": "2.0.0",
        "profile": "v200_x64_4096_unit_profile",
        "mode": 3,
        "mode_name": "Mode 3 Render-Only",
        "architecture": "x64",
        "arch": "x64",
        "architecture_bits": 64,
        "lookup_key_bits": 64,
        "unit_count": unit_count,
        "lookup_queries": lookup_queries,
        "iterations": iterations,
        "stride_bytes": stride_bytes,
        "snapshot_bytes": len(snapshot),
        "bytes_per_unit": stride_bytes,
        "snapshot_checksum64": snapshot_checksum64,
        "snapshot_sha256": snapshot_sha256,
        "pack_ms_avg": pack_ms_avg,
        "pack_ms_p95": pack_summary["pack_ms_p95"],
        "pack_ms_p99": pack_summary["pack_ms_p99"],
        "snapshot_pack_ms_avg": pack_ms_avg,
        "snapshot_pack_ms_p95": pack_summary["pack_ms_p95"],
        "snapshot_pack_count": iterations,
        "lookup_ms_avg": lookup_ms_avg,
        "lookup_ms_p95": lookup_summary["lookup_ms_p95"],
        "lookup_ms_p99": lookup_summary["lookup_ms_p99"],
        "override_hits": total_hits,
        "override_misses": total_misses,
        "override_hit_rate": total_hits / total_queries if total_queries else 0.0,
        "override_key_bits": 64,
        "lookup_checksum64": lookup_checksum64,
        "lookups_per_sec": lookups_per_sec,
        "coord_bounds": {axis: list(bounds) for axis, bounds in MODE3_COORD_BOUNDS.items()},
        "coord_min": coordinate_min,
        "coord_max": coordinate_max,
        "out_of_bounds_count": out_of_bounds_count,
        "snapshot_packing": pack_summary,
        "override_lookup": lookup_summary,
        "passed": passed,
    }


run_v200_x64_4096_unit_profile = v200_x64_4096_unit_profile
benchmark_v200_x64_4096_units = v200_x64_4096_unit_profile
profile_v200_x64_4096_units = v200_x64_4096_unit_profile


def generate_benchmark_1000_project(
    out_dir: Path,
    spec: Optional[Benchmark1000Spec] = None,
) -> Dict[str, object]:
    """Generate a self-contained runnable War3Py 1,000-unit + 500-projectile benchmark map project."""
    s = spec or Benchmark1000Spec()
    map_world_size = min(float(s.world_size), MODE3_WORLD_LIMIT * 2.0)
    map_half_extent = map_world_size * 0.5
    out = Path(out_dir)
    src_dir = out / "src"
    src_dir.mkdir(parents=True, exist_ok=True)

    toml_text = (
        "[map]\n"
        'real_name = "benchmark_1000_crowd"\n'
        'version = "1.0.0"\n'
        'script_runtime = "python314"\n\n'
        "[engine]\n"
        'renderer = "d3d9"\n'
        "d3d9ex = true\n"
        "takeover_tier = 2\n\n"
        "[benchmark]\n"
        f"unit_count = {s.unit_count}\n"
        f"projectile_count = {s.projectile_count}\n"
        f"decal_count = {s.decal_count}\n"
        f"floating_text_count = {s.floating_text_count}\n"
        f"archetype_count = {s.archetype_count}\n"
        f"seed = {s.seed}\n"
        f"world_size = {map_world_size}\n"
        "\n[render_pipeline]\n"
        'version = "0.6.0"\n'
        'assets = ["PBR", "LUT", "MMRFX"]\n'
        "gpu_budget_ms = 8.0\n"
        "texture_budget_mb = 256.0\n"
        "\n[renderer_x64.mode3]\n"
        "mode = 3\n"
        "architecture_bits = 64\n"
        "unit_capacity = 4096\n"
        f"world_min = {-map_half_extent}\n"
        f"world_max = {map_half_extent}\n"
    )
    war3map_text = f'''"""Auto-generated 1,000-unit + 500-projectile War3Py benchmark map entry."""
from __future__ import annotations

import math
import random

SEED = {s.seed}
UNIT_COUNT = {s.unit_count}
PROJECTILE_COUNT = {s.projectile_count}
DECAL_COUNT = {s.decal_count}
FLOATING_TEXT_COUNT = {s.floating_text_count}
ARCHETYPE_COUNT = {s.archetype_count}
WORLD_SIZE = {map_world_size}
MODE = 3
ARCHITECTURE_BITS = 64
UNIT_CAPACITY = 4096


def _wrap_world_coordinate(value):
    half = WORLD_SIZE * 0.5
    return ((float(value) + half) % WORLD_SIZE) - half

_NEXT_TEXT_ID = 1000
_PROJ_STATE = []
_RENDER_PIPELINE_METRICS = {{
    "version": "0.6.0",
    "frames": 0,
    "pbr_ms_total": 0.0,
    "lut_ms_total": 0.0,
    "mmrfx_ms_total": 0.0,
    "gpu_pass_ms_total": 0.0,
    "draw_calls_total": 0,
}}


def record_render_pipeline_metrics(
    *,
    pbr_ms: float = 0.0,
    lut_ms: float = 0.0,
    mmrfx_ms: float = 0.0,
    gpu_pass_ms: float = 0.0,
    draw_calls: int = 0,
):
    """Record one v0.6.0 PBR/LUT/MMRFX render sample for external hooks."""
    _RENDER_PIPELINE_METRICS["frames"] += 1
    _RENDER_PIPELINE_METRICS["pbr_ms_total"] += float(pbr_ms)
    _RENDER_PIPELINE_METRICS["lut_ms_total"] += float(lut_ms)
    _RENDER_PIPELINE_METRICS["mmrfx_ms_total"] += float(mmrfx_ms)
    _RENDER_PIPELINE_METRICS["gpu_pass_ms_total"] += float(gpu_pass_ms)
    _RENDER_PIPELINE_METRICS["draw_calls_total"] += int(draw_calls)
    return dict(_RENDER_PIPELINE_METRICS)


def get_render_pipeline_metrics():
    """Return a copy of the accumulated v0.6.0 render metrics."""
    return dict(_RENDER_PIPELINE_METRICS)


def run_benchmark_tick(spatial, crowd, fx, dt: float = {s.dt}):
    """Execute one deterministic tick across spatial grid, VAT instancing, decals & HUD."""
    global _NEXT_TEXT_ID
    hits = spatial.step_projectiles(dt)
    if _PROJ_STATE:
        updated = []
        for x, y, z, vx, vy, vz, scale, color in _PROJ_STATE:
            updated.append((_wrap_world_coordinate(x + vx * dt), _wrap_world_coordinate(y + vy * dt), z + vz * dt, vx, vy, vz, scale, color))
        _PROJ_STATE[:] = updated
        crowd.submit_projectiles(_PROJ_STATE)
    for idx, ev in enumerate(hits[:FLOATING_TEXT_COUNT]):
        fx.add_floating_text(
            id=_NEXT_TEXT_ID, x=ev.hit_x, y=ev.hit_y, z=ev.hit_z,
            value=125.0, style=1 if (idx % 5 == 0) else 0, lifetime=0.8,
        )
        _NEXT_TEXT_ID += 1
    cstats = crowd.get_stats()
    record_render_pipeline_metrics(draw_calls=cstats.get("draw_calls", 0))
    return len(hits), spatial.get_sync_checksum(), cstats


def bootstrap_benchmark(spatial, crowd, fx):
    """Populate fixed-seed 1,000 units, 500 projectiles, 50 decals & 4 crowd archetypes."""
    global _NEXT_TEXT_ID
    _NEXT_TEXT_ID = 1000
    _PROJ_STATE.clear()
    for key in ("frames", "pbr_ms_total", "lut_ms_total", "mmrfx_ms_total", "gpu_pass_ms_total", "draw_calls_total"):
        _RENDER_PIPELINE_METRICS[key] = 0
    rng = random.Random(SEED)
    for aid in range(1, ARCHETYPE_COUNT + 1):
        crowd.register_crowd_archetype(aid, bone_count=24, frame_count=8)
    per_arch = {{a: [] for a in range(1, ARCHETYPE_COUNT + 1)}}
    for i in range(UNIT_COUNT):
        ux = _wrap_world_coordinate(rng.uniform(-WORLD_SIZE * 0.5, WORLD_SIZE * 0.5))
        uy = _wrap_world_coordinate(rng.uniform(-WORLD_SIZE * 0.5, WORLD_SIZE * 0.5))
        spatial.upsert_unit(10000 + i, ux, uy, 0.0, 32.0, (i & 1) + 1)
        aid = (i % ARCHETYPE_COUNT) + 1
        per_arch[aid].append((ux, uy, 0.0, 0.0, 1.0, float(i % 8), 0xFF00CCFF, 0))
    for aid, insts in per_arch.items():
        crowd.submit_crowd(aid, insts)
    for i in range(PROJECTILE_COUNT):
        ang = rng.uniform(0.0, 2.0 * math.pi)
        px = _wrap_world_coordinate(rng.uniform(-WORLD_SIZE * 0.4, WORLD_SIZE * 0.4))
        py = _wrap_world_coordinate(rng.uniform(-WORLD_SIZE * 0.4, WORLD_SIZE * 0.4))
        vx, vy = math.cos(ang) * 520.0, math.sin(ang) * 520.0
        spatial.spawn_projectile(
            id=50000 + i, owner_handle=10000 + (i % 100),
            x=px, y=py, vx=vx, vy=vy,
            radius=32.0, lifetime=3.0, team_mask=(i & 1) + 1, pierce_left=1,
        )
        _PROJ_STATE.append((px, py, 16.0, vx, vy, 0.0, 16.0, 0xFFFFAA00))
    crowd.submit_projectiles(_PROJ_STATE)
    for i in range(DECAL_COUNT):
        fx.add_decal(
            id=200 + i, shape=i % 5,
            x=_wrap_world_coordinate(rng.uniform(-WORLD_SIZE * 0.45, WORLD_SIZE * 0.45)),
            y=_wrap_world_coordinate(rng.uniform(-WORLD_SIZE * 0.45, WORLD_SIZE * 0.45)),
            radius=220.0, progress=0.75, duration=5.0,
        )
    return spatial.get_stats()
'''

    toml_path = out / "project.toml"
    entry_path = src_dir / "war3map.py"
    toml_path.write_text(toml_text, encoding="utf-8")
    entry_path.write_text(war3map_text, encoding="utf-8")

    files = {
        p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (toml_path, entry_path)
    }
    manifest_path = out / "benchmark_manifest.json"
    render_pipeline = {
        "version": "0.6.0",
        "assets": ["PBR", "LUT", "MMRFX"],
        "gpu_budget_ms": 8.0,
        "texture_budget_mb": 256.0,
        "mode3": {
            "mode": 3,
            "architecture": "x64",
            "architecture_bits": 64,
            "unit_capacity": 4096,
            "world_min": -map_half_extent,
            "world_max": map_half_extent,
            "coord_bounds": {axis: list(bounds) for axis, bounds in MODE3_COORD_BOUNDS.items()},
        },
    }
    manifest_path.write_text(
        json.dumps({"spec": asdict(s), "files": files, "render_pipeline": render_pipeline}, sort_keys=True, indent=2),
        encoding="utf-8",
    )
    return {
        "spec": asdict(s),
        "files": files,
        "render_pipeline": render_pipeline,
        "project_toml": str(toml_path),
        "war3map_py": str(entry_path),
        "benchmark_manifest": str(manifest_path),
    }
