"""M2-05: 1,000-unit + 500-projectile + decals + floating-text benchmark map generator & ABBA harness."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import gc
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import random
import sys
import time
import tracemalloc
from typing import Any, Dict, List, Optional, Tuple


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
        if (
            self.unit_count <= 0
            or self.projectile_count <= 0
            or self.decal_count < 0
            or self.floating_text_count < 0
            or self.archetype_count <= 0
            or self.ticks <= 0
            or not math.isfinite(self.dt)
            or self.dt <= 0.0
            or not math.isfinite(self.world_size)
            or self.world_size <= 0.0
            or not math.isfinite(self.cell_size)
            or self.cell_size <= 0.0
            or not math.isfinite(self.hit_radius)
            or self.hit_radius < 0.0
        ):
            raise ValueError("invalid Benchmark1000Spec parameters")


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
            f"(heap delta `{self.long_run_mem_growth_kb:.1f} KB`)\n"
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
    units: List[List[float]] = []
    for i in range(spec.unit_count):
        ang = ru.uniform(0.0, 2.0 * math.pi)
        spd = ru.uniform(60.0, 180.0)
        units.append([
            float(10000 + i),
            ru.uniform(0.0, spec.world_size),
            ru.uniform(0.0, spec.world_size),
            math.cos(ang) * spd,
            math.sin(ang) * spd,
        ])
    projs: List[List[float]] = []
    for i in range(spec.projectile_count):
        ang = rp.uniform(0.0, 2.0 * math.pi)
        spd = 520.0
        projs.append([
            float(50000 + i),
            rp.uniform(0.0, spec.world_size),
            rp.uniform(0.0, spec.world_size),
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
            u[1] = (u[1] + u[3] * dt) % w
            u[2] = (u[2] + u[4] * dt) % w
        for p in projs:
            p[1] = (p[1] + p[3] * dt) % w
            p[2] = (p[2] + p[4] * dt) % w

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
    p95_ms = ordered[min(n - 1, int(0.95 * n))] if n else 0.0
    p99_ms = ordered[min(n - 1, int(0.99 * n))] if n else 0.0
    return avg_ms, p95_ms, p99_ms, total_hits, digest.hexdigest(), peak_slots


def _measure_real_clients_and_long_run(
    spec: Benchmark1000Spec,
    cycles: int = 5,
    churn_ticks_per_cycle: int = 12,
) -> Tuple[int, bool, float]:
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
            return 0, False, float("inf")

    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()

    measured_opt_dc = 0
    cycle_checksums: List[int] = []
    mem_after_warmup = 0
    mem_after_final = 0
    clean_resets = True

    try:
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
                fx.add_decal(id=200 + i, shape=i % 5, x=float(i * 10), y=0.0, radius=180.0, progress=0.5, duration=3.0)

            next_text_id = 10000
            for t in range(churn_ticks_per_cycle):
                hits = spatial.step_projectiles(spec.dt)
                for ev in hits[:max(1, spec.floating_text_count // max(1, churn_ticks_per_cycle))]:
                    fx.add_floating_text(id=next_text_id, x=ev.hit_x, y=ev.hit_y, z=ev.hit_z, value=125.0, style=0, lifetime=0.8)
                    next_text_id += 1
                # Churn: remove & respawn 10 transient units/projectiles each tick
                for k in range(10):
                    uid = 900000 + t * 10 + k
                    spatial.upsert_unit(uid, float(k * 5), float(t * 5), 0.0, 20.0, 2)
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
    return measured_opt_dc, leak_free, growth_kb


def run_abba_benchmark(
    spec: Optional[Benchmark1000Spec] = None,
    *,
    long_run_ticks: int = 300,
) -> AbbaBenchmarkReport:
    """Execute strict A1 -> B1 -> B2 -> A2 ABBA benchmark + dual-peer desync & real client leak checks."""
    s = spec or Benchmark1000Spec()
    baseline_dc = s.unit_count + s.projectile_count + s.decal_count + s.floating_text_count
    optimized_dc, long_run_leak_free, growth_kb = _measure_real_clients_and_long_run(
        s, cycles=5, churn_ticks_per_cycle=max(5, min(20, long_run_ticks // 15)),
    )

    phases: List[AbbaPhaseMetrics] = []
    results: Dict[str, Tuple[float, float, float, int, str, int]] = {}
    for name, opt in (("A1", False), ("B1", True), ("B2", True), ("A2", False)):
        m = _simulate_phase(s, opt)
        results[name] = m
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
    passed = bool(
        checksum_match
        and dual_peer_zero_desync
        and long_run_leak_free
        and optimized_dc > 0
        and speedup >= 2.0
        and dc_reduction >= 50.0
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
    )


def generate_benchmark_1000_project(
    out_dir: Path,
    spec: Optional[Benchmark1000Spec] = None,
) -> Dict[str, object]:
    """Generate a self-contained runnable War3Py 1,000-unit + 500-projectile benchmark map project."""
    s = spec or Benchmark1000Spec()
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
WORLD_SIZE = {s.world_size}

_NEXT_TEXT_ID = 1000
_PROJ_STATE = []


def run_benchmark_tick(spatial, crowd, fx, dt: float = {s.dt}):
    """Execute one deterministic tick across spatial grid, VAT instancing, decals & HUD."""
    global _NEXT_TEXT_ID
    hits = spatial.step_projectiles(dt)
    if _PROJ_STATE:
        updated = []
        for x, y, z, vx, vy, vz, scale, color in _PROJ_STATE:
            updated.append((x + vx * dt, y + vy * dt, z + vz * dt, vx, vy, vz, scale, color))
        _PROJ_STATE[:] = updated
        crowd.submit_projectiles(_PROJ_STATE)
    for idx, ev in enumerate(hits[:FLOATING_TEXT_COUNT]):
        fx.add_floating_text(
            id=_NEXT_TEXT_ID, x=ev.hit_x, y=ev.hit_y, z=ev.hit_z,
            value=125.0, style=1 if (idx % 5 == 0) else 0, lifetime=0.8,
        )
        _NEXT_TEXT_ID += 1
    return len(hits), spatial.get_sync_checksum(), crowd.get_stats()


def bootstrap_benchmark(spatial, crowd, fx):
    """Populate fixed-seed 1,000 units, 500 projectiles, 50 decals & 4 crowd archetypes."""
    global _NEXT_TEXT_ID
    _NEXT_TEXT_ID = 1000
    _PROJ_STATE.clear()
    rng = random.Random(SEED)
    for aid in range(1, ARCHETYPE_COUNT + 1):
        crowd.register_crowd_archetype(aid, bone_count=24, frame_count=8)
    per_arch = {{a: [] for a in range(1, ARCHETYPE_COUNT + 1)}}
    for i in range(UNIT_COUNT):
        ux = rng.uniform(-WORLD_SIZE * 0.5, WORLD_SIZE * 0.5)
        uy = rng.uniform(-WORLD_SIZE * 0.5, WORLD_SIZE * 0.5)
        spatial.upsert_unit(10000 + i, ux, uy, 0.0, 32.0, (i & 1) + 1)
        aid = (i % ARCHETYPE_COUNT) + 1
        per_arch[aid].append((ux, uy, 0.0, 0.0, 1.0, float(i % 8), 0xFF00CCFF, 0))
    for aid, insts in per_arch.items():
        crowd.submit_crowd(aid, insts)
    for i in range(PROJECTILE_COUNT):
        ang = rng.uniform(0.0, 2.0 * math.pi)
        px = rng.uniform(-WORLD_SIZE * 0.4, WORLD_SIZE * 0.4)
        py = rng.uniform(-WORLD_SIZE * 0.4, WORLD_SIZE * 0.4)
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
            x=rng.uniform(-2000.0, 2000.0), y=rng.uniform(-2000.0, 2000.0),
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
    manifest_path.write_text(
        json.dumps({"spec": asdict(s), "files": files}, sort_keys=True, indent=2),
        encoding="utf-8",
    )
    return {
        "spec": asdict(s),
        "files": files,
        "project_toml": str(toml_path),
        "war3map_py": str(entry_path),
        "benchmark_manifest": str(manifest_path),
    }
