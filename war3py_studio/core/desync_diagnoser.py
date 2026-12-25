"""M3-03: Multiplayer Desync Diff Diagnoser core engine."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

_MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024
_MAX_FRAMES_PER_SNAPSHOT = 4096
_MAX_EVENTS_PER_FRAME_SCHEMA = 256


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


@dataclass
class DesyncDiffReport:
    diverged: bool
    first_diverged_tick: Optional[int]
    root_cause_category: str
    root_cause_summary_zh: str
    first_diverged_event_index: Optional[int]
    event_diff: Dict[str, Any]
    pre_divergence_context: List[Dict[str, Any]]
    peer_a_frame: Optional[Dict[str, Any]] = None
    peer_b_frame: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            "# 联机异步 Diff 诊断报告",
            "",
            f"- **是否分叉**：`{self.diverged}`",
            f"- **首个分叉帧 (Tick)**：`{self.first_diverged_tick}`",
            f"- **根因分类**：`{self.root_cause_category}`",
            f"- **中文诊断建议**：{self.root_cause_summary_zh}",
        ]
        if self.first_diverged_event_index is not None:
            lines.append(f"- **首个分叉事件序号**：`{self.first_diverged_event_index}`")
        if self.event_diff:
            lines.extend([
                "",
                "## 分叉事件对比 (Host vs Client)",
                "",
                "```json",
                json.dumps(self.event_diff, ensure_ascii=False, indent=2),
                "```",
            ])
        if self.pre_divergence_context:
            ticks = [f.get("tick") for f in self.pre_divergence_context]
            lines.extend(["", f"## 分叉前最近 {len(ticks)} 个一致帧", f"- Ticks: `{ticks}`"])
        return "\n".join(lines) + "\n"


def _validate_snapshot_schema(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("snapshot root must be a JSON object")
    frames = data.get("frames")
    if not isinstance(frames, list):
        raise ValueError("snapshot must contain a 'frames' list")
    if len(frames) > _MAX_FRAMES_PER_SNAPSHOT:
        raise ValueError(f"snapshot frame count exceeds safety cap ({_MAX_FRAMES_PER_SNAPSHOT})")
    for idx, frame in enumerate(frames):
        if not isinstance(frame, dict):
            raise ValueError(f"frame[{idx}] must be a JSON object")
        tick = frame.get("tick")
        if not _is_strict_int(tick) or tick < 0 or tick > 0xFFFFFFFF:
            raise ValueError(f"frame[{idx}].tick must be a valid uint32 integer")
        if "events" in frame:
            evs = frame["events"]
            if not isinstance(evs, list):
                raise ValueError(f"frame[{idx}].events must be a list")
            if len(evs) > _MAX_EVENTS_PER_FRAME_SCHEMA:
                raise ValueError(f"frame[{idx}].events exceeds safety cap ({_MAX_EVENTS_PER_FRAME_SCHEMA})")
            for eidx, ev in enumerate(evs):
                if not isinstance(ev, dict):
                    raise ValueError(f"frame[{idx}].events[{eidx}] must be a JSON object")
    return data


def load_snapshot_file(path: Union[str, Path]) -> Dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"snapshot path is not a regular file: {p}")
    with p.open("rb") as fp:
        raw = fp.read(_MAX_SNAPSHOT_BYTES + 1)
    if len(raw) > _MAX_SNAPSHOT_BYTES:
        raise ValueError(f"snapshot file exceeds 16 MiB budget: {p}")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid UTF-8 JSON snapshot: {exc}") from exc
    return _validate_snapshot_schema(data)


def normalize_snapshot(obj: Union[str, bytes, bytearray, Dict[str, Any]]) -> Dict[str, Any]:
    if isinstance(obj, dict):
        return _validate_snapshot_schema(obj)
    if isinstance(obj, (bytes, bytearray)):
        if len(obj) > _MAX_SNAPSHOT_BYTES:
            raise ValueError("snapshot payload exceeds 16 MiB budget")
        try:
            data = json.loads(bytes(obj).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"invalid snapshot JSON: {exc}") from exc
        return _validate_snapshot_schema(data)
    if isinstance(obj, str):
        if len(obj.encode("utf-8")) > _MAX_SNAPSHOT_BYTES:
            raise ValueError("snapshot string exceeds 16 MiB budget")
        try:
            data = json.loads(obj)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid snapshot JSON: {exc}") from exc
        return _validate_snapshot_schema(data)
    raise ValueError("snapshot must be a dict, JSON string, or UTF-8 bytes")


def _frames_match(fa: Dict[str, Any], fb: Dict[str, Any]) -> bool:
    ha = fa.get("combined_hash64")
    hb = fb.get("combined_hash64")
    if _is_strict_int(ha) and _is_strict_int(hb):
        return ha == hb
    return False


def diagnose_desync_snapshots(
    peer_a_json_or_dict: Union[str, bytes, bytearray, Dict[str, Any]],
    peer_b_json_or_dict: Union[str, bytes, bytearray, Dict[str, Any]],
) -> DesyncDiffReport:
    """Compare Host (peer_a) and Client (peer_b) sync snapshots and pinpoint the exact first diverged tick/event."""
    a = normalize_snapshot(peer_a_json_or_dict)
    b = normalize_snapshot(peer_b_json_or_dict)
    am: Dict[int, Dict[str, Any]] = {int(f["tick"]): f for f in a["frames"]}
    bm: Dict[int, Dict[str, Any]] = {int(f["tick"]): f for f in b["frames"]}
    all_ticks = sorted(set(am.keys()) | set(bm.keys()))

    # MEDIUM-01: When ring buffers are slightly shifted by RTT after 256-frame wraparound,
    # scan the overlapping tick window [lo, hi] first so true RNG/event/spatial desyncs are
    # never masked by boundary-only window-edge ticks.
    if am and bm:
        lo = max(min(am.keys()), min(bm.keys()))
        hi = min(max(am.keys()), max(bm.keys()))
        if lo <= hi:
            overlap_ticks = [t for t in all_ticks if lo <= t <= hi]
            boundary_ticks = [t for t in all_ticks if t < lo or t > hi]
            scan_order = overlap_ticks + boundary_ticks
        else:
            scan_order = all_ticks
    else:
        scan_order = all_ticks

    first_tick: Optional[int] = None
    category = "none"
    first_ev_idx: Optional[int] = None
    event_diff: Dict[str, Any] = {}
    div_fa: Optional[Dict[str, Any]] = None
    div_fb: Optional[Dict[str, Any]] = None
    matching_history: List[Dict[str, Any]] = []

    for tick in scan_order:
        fa = am.get(tick)
        fb = bm.get(tick)
        # Ring eviction at either edge is expected when RTT shifts the 256-frame
        # windows. Missing edge ticks carry no evidence of a desync.
        if (fa is None or fb is None) and len(am) >= 256 and len(bm) >= 256:
            lo = max(min(am), min(bm))
            hi = min(max(am), max(bm))
            if lo <= hi and (tick < lo or tick > hi):
                continue
        if fa is not None and fb is not None and _frames_match(fa, fb):
            matching_history.append({
                "tick": tick,
                "combined_hash64": fa.get("combined_hash64"),
                "rng_calls": fa.get("rng_calls", 0),
                "spatial_checksum64": fa.get("spatial_checksum64", 0),
            })
            continue

        first_tick = tick
        div_fa = fa
        div_fb = fb
        if fa is None or fb is None:
            category = "frame_missing_desync"
            event_diff = {"peer_a": fa, "peer_b": fb}
            break

        ae = fa.get("events") or []
        be = fb.get("events") or []
        for idx in range(max(len(ae), len(be))):
            ea = ae[idx] if idx < len(ae) else None
            eb = be[idx] if idx < len(be) else None
            if ea != eb:
                first_ev_idx = idx
                event_diff = {"peer_a": ea, "peer_b": eb, "index": idx}
                break

        rng_diff = (
            fa.get("rng_seed") != fb.get("rng_seed")
            or fa.get("rng_calls") != fb.get("rng_calls")
            or ("rng_hash64" in fa and "rng_hash64" in fb and fa.get("rng_hash64") != fb.get("rng_hash64"))
        )
        if rng_diff:
            category = "rng_stream_desync"
        elif first_ev_idx is not None:
            category = "local_event_divergence"
        elif fa.get("spatial_checksum64") != fb.get("spatial_checksum64"):
            category = "spatial_grid_desync"
        elif fa.get("game_checksum32") != fb.get("game_checksum32"):
            category = "game_checksum_desync"
        else:
            category = "combined_hash_mismatch"
        break

    summaries = {
        "none": "双端同步快照完全一致，未检测到联机异步。",
        "rng_stream_desync": (
            f"第 {first_tick} 帧检测到随机流分叉（种子/调用次数或随机值哈希不一致），"
            "优先排查 GetLocalPlayer 本地分支内误调随机数或音频/特效逻辑污染全局 RNG。"
        ),
        "local_event_divergence": (
            f"第 {first_tick} 帧第 {first_ev_idx} 号同步事件不一致，"
            "优先排查仅单端触发的 UI/悬停/本地分支误写入同步状态。"
        ),
        "spatial_grid_desync": (
            f"第 {first_tick} 帧 C 层空间网格校验和分叉（Host={div_fa.get('spatial_checksum64') if div_fa else None} "
            f"vs Client={div_fb.get('spatial_checksum64') if div_fb else None}），"
            "检查本地只读查询是否误用 sync 通道或单位位置同步顺序。"
        ),
        "game_checksum_desync": (
            f"第 {first_tick} 帧游戏核心状态校验和（MMR_GetCurrentSyncCheckSum）分叉，"
            "排查对象/Handle 生命周期或浮点非确定性写入。"
        ),
        "frame_missing_desync": (
            f"第 {first_tick} 帧仅存在于单端快照中，检查对局重置边界或帧窗口对齐。"
        ),
        "combined_hash_mismatch": f"第 {first_tick} 帧聚合哈希缺失或不一致，请核对两端事件载荷与版本。",
    }

    return DesyncDiffReport(
        diverged=(first_tick is not None),
        first_diverged_tick=first_tick,
        root_cause_category=category,
        root_cause_summary_zh=summaries[category],
        first_diverged_event_index=first_ev_idx,
        event_diff=event_diff,
        pre_divergence_context=matching_history[-5:],
        peer_a_frame=div_fa,
        peer_b_frame=div_fb,
    )
