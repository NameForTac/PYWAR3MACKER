"""M3-03: Multiplayer Desync Diff Diagnoser core engine."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

_MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024
_MAX_FRAMES_PER_SNAPSHOT = 4096
_MAX_EVENTS_PER_FRAME_SCHEMA = 256
_MAX_DIAG_EVENTS_SCHEMA = 1024
_MXCSR_CTRL_MASK = 0xFFC0
_RENDER_ONLY_COMPONENTS = ("vfx", "modernfx", "csm", "grass")
_HASH_CHAIN_ALGORITHM = "sha256-canonical-frame-v1"


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _json_safe(val: Any) -> Any:
    if isinstance(val, float):
        if val != val:
            return "NaN"
        if val == float("inf"):
            return "Infinity"
        if val == float("-inf"):
            return "-Infinity"
        return val
    if isinstance(val, dict):
        return {str(k): _json_safe(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_json_safe(v) for v in val]
    if isinstance(val, (str, int, bool)) or val is None:
        return val
    return str(val)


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
    render_only_isolation: Dict[str, Any] = field(default_factory=dict)
    timeline_diff: List[Dict[str, Any]] = field(default_factory=list)
    binary_search_first_diverged_tick: Optional[int] = None
    hash_chain_comparison: Dict[str, Any] = field(default_factory=dict)
    automatic_attribution: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_json(self, *, indent: Optional[int] = 2) -> str:
        """Return a stable JSON root-cause report for CLI and artifact uploaders."""
        return json.dumps(_json_safe(self.to_dict()), ensure_ascii=False, sort_keys=True, indent=indent, allow_nan=False)

    @property
    def first_diverged_tick_binary(self) -> Optional[int]:
        """Compatibility alias for callers that use the shorter binary-search name."""
        return self.binary_search_first_diverged_tick

    @property
    def root_cause_attribution(self) -> Dict[str, Any]:
        return self.automatic_attribution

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
        if self.render_only_isolation:
            lines.extend([
                "",
                "## v0.6.0 渲染侧隔离验证",
                f"- **结果**：`{self.render_only_isolation.get('badge', 'RENDER_ONLY_UNVERIFIED')}`",
                f"- **说明**：{self.render_only_isolation.get('summary_zh') or self.render_only_isolation.get('peer_a', {}).get('summary_zh', '')}",
            ])
            for hint in self.render_only_isolation.get("remediation_hints_zh", []):
                lines.append(f"- **处理建议**：{hint}")
        if self.timeline_diff:
            category_counts: Dict[str, int] = {}
            for entry in self.timeline_diff:
                category = str(entry.get("category", "unknown"))
                category_counts[category] = category_counts.get(category, 0) + 1
            lines.extend(["", "## 时间线分类", "", "```json", json.dumps(category_counts, ensure_ascii=False, indent=2), "```"])
        if self.event_diff:
            lines.extend([
                "",
                "## 分叉事件对比 (Host vs Client)",
                "",
                "```json",
                json.dumps(_json_safe(self.event_diff), ensure_ascii=False, indent=2, allow_nan=False),
                "```",
            ])
        if self.pre_divergence_context:
            ticks = [f.get("tick") for f in self.pre_divergence_context]
            lines.extend(["", f"## 分叉前最近 {len(ticks)} 个一致帧", f"- Ticks: `{ticks}`"])
        if self.binary_search_first_diverged_tick is not None:
            lines.extend([
                "",
                "## Deterministic hash-chain audit",
                f"- Binary-search first divergent tick: `{self.binary_search_first_diverged_tick}`",
                f"- Algorithm: `{self.hash_chain_comparison.get('algorithm', _HASH_CHAIN_ALGORITHM)}`",
            ])
        if self.automatic_attribution.get("detected"):
            lines.extend([
                "",
                "## Automatic root-cause attribution",
                f"- Category: `{self.automatic_attribution.get('category')}`",
                f"- Evidence: `{self.automatic_attribution.get('evidence', [])}`",
            ])
        return "\n".join(lines) + "\n"


def _validate_snapshot_schema(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("snapshot root must be a JSON object")
    frames = data.get("frames")
    if not isinstance(frames, list):
        raise ValueError("snapshot must contain a 'frames' list")
    if len(frames) > _MAX_FRAMES_PER_SNAPSHOT:
        raise ValueError(f"snapshot frame count exceeds safety cap ({_MAX_FRAMES_PER_SNAPSHOT})")
    if "diag_events" in data:
        devs = data["diag_events"]
        if not isinstance(devs, list):
            raise ValueError("snapshot 'diag_events' must be a list")
        if len(devs) > _MAX_DIAG_EVENTS_SCHEMA:
            raise ValueError(f"snapshot diag_events exceeds safety cap ({_MAX_DIAG_EVENTS_SCHEMA})")
        for didx, dev in enumerate(devs):
            if not isinstance(dev, dict):
                raise ValueError(f"diag_events[{didx}] must be a JSON object")
    seen_ticks = set()
    for idx, frame in enumerate(frames):
        if not isinstance(frame, dict):
            raise ValueError(f"frame[{idx}] must be a JSON object")
        tick = frame.get("tick")
        if not _is_strict_int(tick) or tick < 0 or tick > 0xFFFFFFFF:
            raise ValueError(f"frame[{idx}].tick must be a valid uint32 integer")
        if tick in seen_ticks:
            raise ValueError(f"frame[{idx}].tick duplicates an earlier frame")
        seen_ticks.add(tick)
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


def _reject_nonfinite_json_constant(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant is not allowed: {token}")


def load_snapshot_file(path: Union[str, Path]) -> Dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"snapshot path is not a regular file: {p}")
    with p.open("rb") as fp:
        raw = fp.read(_MAX_SNAPSHOT_BYTES + 1)
    if len(raw) > _MAX_SNAPSHOT_BYTES:
        raise ValueError(f"snapshot file exceeds 16 MiB budget: {p}")
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=_reject_nonfinite_json_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"invalid UTF-8 JSON snapshot: {exc}") from exc
    return _validate_snapshot_schema(data)


def normalize_snapshot(obj: Union[str, bytes, bytearray, Dict[str, Any]]) -> Dict[str, Any]:
    if isinstance(obj, dict):
        return _validate_snapshot_schema(obj)
    if isinstance(obj, (bytes, bytearray)):
        if len(obj) > _MAX_SNAPSHOT_BYTES:
            raise ValueError("snapshot payload exceeds 16 MiB budget")
        try:
            data = json.loads(bytes(obj).decode("utf-8"), parse_constant=_reject_nonfinite_json_constant)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"invalid snapshot JSON: {exc}") from exc
        return _validate_snapshot_schema(data)
    if isinstance(obj, str):
        if len(obj.encode("utf-8")) > _MAX_SNAPSHOT_BYTES:
            raise ValueError("snapshot string exceeds 16 MiB budget")
        try:
            data = json.loads(obj, parse_constant=_reject_nonfinite_json_constant)
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"invalid snapshot JSON: {exc}") from exc
        return _validate_snapshot_schema(data)
    raise ValueError("snapshot must be a dict, JSON string, or UTF-8 bytes")


def _frames_match(fa: Dict[str, Any], fb: Dict[str, Any]) -> bool:
    ha = fa.get("combined_hash64")
    hb = fb.get("combined_hash64")
    if _is_strict_int(ha) and _is_strict_int(hb):
        return ha == hb
    return False


def _canonical_json(value: Any) -> str:
    """Serialize telemetry deterministically, including nested dict ordering."""
    # Normalize extension objects and non-finite floats before hashing.  This keeps
    # in-process diagnostics deterministic while guaranteeing a standards-compliant
    # canonical JSON representation.
    return json.dumps(
        _json_safe(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _frame_digest(frame: Dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(frame).encode("utf-8")).hexdigest()


def _coerce_frames(value: Any) -> List[Dict[str, Any]]:
    if isinstance(value, dict):
        return list(normalize_snapshot(value).get("frames", []))
    if isinstance(value, (str, bytes, bytearray)):
        return list(normalize_snapshot(value).get("frames", []))
    if isinstance(value, (list, tuple)):
        frames = list(value)
        return list(_validate_snapshot_schema({"frames": frames}).get("frames", []))
    raise ValueError("hash-chain input must be a snapshot or frame sequence")


def build_deterministic_hash_chain(
    snapshot_or_frames: Union[str, bytes, bytearray, Dict[str, Any], List[Dict[str, Any]], Tuple[Dict[str, Any], ...]],
) -> Dict[str, Any]:
    """Build a reproducible SHA-256 chain over frames ordered by Tick.

    Each entry contains both the independent frame digest and the cumulative chain
    digest.  The compact shape is safe to include in a JSON diagnostic artifact.
    """
    frames = sorted(_coerce_frames(snapshot_or_frames), key=lambda frame: int(frame.get("tick", 0)))
    previous = ""
    entries: List[Dict[str, Any]] = []
    for frame in frames:
        frame_hash = _frame_digest(frame)
        chain_hash = hashlib.sha256((previous + str(frame.get("tick")) + ":" + frame_hash).encode("ascii")).hexdigest()
        entries.append({"tick": frame.get("tick"), "frame_hash": frame_hash, "chain_hash": chain_hash})
        previous = chain_hash
    return {
        "algorithm": _HASH_CHAIN_ALGORITHM,
        "count": len(entries),
        "root_hash": previous,
        "entries": entries,
    }


def compute_deterministic_hash_chain(
    snapshot_or_frames: Union[str, bytes, bytearray, Dict[str, Any], List[Dict[str, Any]], Tuple[Dict[str, Any], ...]],
) -> List[str]:
    """Return only cumulative hashes for callers that need a compact list."""
    return [entry["chain_hash"] for entry in build_deterministic_hash_chain(snapshot_or_frames)["entries"]]


def compare_deterministic_hash_chains(
    peer_a: Union[str, bytes, bytearray, Dict[str, Any], List[Dict[str, Any]], Tuple[Dict[str, Any], ...]],
    peer_b: Union[str, bytes, bytearray, Dict[str, Any], List[Dict[str, Any]], Tuple[Dict[str, Any], ...]],
) -> Dict[str, Any]:
    """Compare aligned Tick prefixes and locate their first mismatch by binary search."""
    frames_a = {int(frame["tick"]): frame for frame in _coerce_frames(peer_a)}
    frames_b = {int(frame["tick"]): frame for frame in _coerce_frames(peer_b)}
    common_ticks = sorted(set(frames_a) & set(frames_b))
    chain_a: List[Dict[str, Any]] = []
    chain_b: List[Dict[str, Any]] = []
    previous_a = previous_b = ""
    for tick in common_ticks:
        digest_a = _frame_digest(frames_a[tick])
        digest_b = _frame_digest(frames_b[tick])
        previous_a = hashlib.sha256((previous_a + str(tick) + ":" + digest_a).encode("ascii")).hexdigest()
        previous_b = hashlib.sha256((previous_b + str(tick) + ":" + digest_b).encode("ascii")).hexdigest()
        chain_a.append({"tick": tick, "chain_hash": previous_a, "frame_hash": digest_a})
        chain_b.append({"tick": tick, "chain_hash": previous_b, "frame_hash": digest_b})

    def prefix_equal(index: int) -> bool:
        return chain_a[index]["chain_hash"] == chain_b[index]["chain_hash"]

    first_index: Optional[int] = None
    binary_steps = 0
    if chain_a and not prefix_equal(len(chain_a) - 1):
        lo, hi = 0, len(chain_a) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            binary_steps += 1
            if prefix_equal(mid):
                lo = mid + 1
            else:
                hi = mid
        first_index = lo
        binary_steps += 1
    missing_ticks = sorted((set(frames_a) ^ set(frames_b)))
    candidate_ticks: List[int] = []
    if first_index is not None:
        candidate_ticks.append(common_ticks[first_index])
    if missing_ticks:
        candidate_ticks.append(missing_ticks[0])
    first_tick = min(candidate_ticks) if candidate_ticks else None
    return {
        "algorithm": _HASH_CHAIN_ALGORITHM,
        "equal": first_tick is None,
        "first_diverged_tick": first_tick,
        "binary_search_steps": binary_steps,
        "common_tick_count": len(common_ticks),
        "missing_ticks": missing_ticks[:_MAX_FRAMES_PER_SNAPSHOT * 2],
        "peer_a_root_hash": chain_a[-1]["chain_hash"] if chain_a else "",
        "peer_b_root_hash": chain_b[-1]["chain_hash"] if chain_b else "",
        "peer_a_chain": chain_a,
        "peer_b_chain": chain_b,
    }


def locate_first_divergence_binary(
    peer_a: Union[str, bytes, bytearray, Dict[str, Any], List[Dict[str, Any]], Tuple[Dict[str, Any], ...]],
    peer_b: Union[str, bytes, bytearray, Dict[str, Any], List[Dict[str, Any]], Tuple[Dict[str, Any], ...]],
) -> Optional[int]:
    return compare_deterministic_hash_chains(peer_a, peer_b)["first_diverged_tick"]


# Short aliases keep the helper discoverable for older integrations and scripts.
compare_hash_chains = compare_deterministic_hash_chains
build_hash_chain = build_deterministic_hash_chain
deterministic_hash_chain = build_deterministic_hash_chain
find_first_divergence_binary = locate_first_divergence_binary


def _frame_has_cause(frame: Optional[Dict[str, Any]], cause: str) -> bool:
    if not frame:
        return False
    if str(frame.get("root_cause", "")).upper() == cause:
        return True
    if cause == "RENDER_THREAD_MUTATION":
        v = frame.get("render_mutation_violations", 0)
        if _is_strict_int(v) and v > 0:
            return True
    elif cause == "FPU_CW_DRIFT":
        v = frame.get("fpu_drift_count", 0)
        if _is_strict_int(v) and v > 0:
            return True
    for ev in frame.get("events") or ():
        if str(ev.get("tag", "")).upper() == cause or str(ev.get("cause", "")).upper() == cause:
            return True
    return False


def _diag_events_for_tick(snap: Dict[str, Any], tick: Optional[int], cause: str) -> List[Dict[str, Any]]:
    hits: List[Dict[str, Any]] = []
    for ev in snap.get("diag_events") or ():
        if str(ev.get("cause", "")).upper() != cause:
            continue
        if tick is None or ev.get("tick") == tick:
            hits.append(ev)
    return hits


def _fpu_state_differs(fa: Optional[Dict[str, Any]], fb: Optional[Dict[str, Any]]) -> bool:
    if not fa or not fb:
        return False
    if "fpu_cw" in fa and "fpu_cw" in fb and _is_strict_int(fa["fpu_cw"]) and _is_strict_int(fb["fpu_cw"]):
        if int(fa["fpu_cw"]) != int(fb["fpu_cw"]):
            return True
    if "mxcsr" in fa and "mxcsr" in fb and _is_strict_int(fa["mxcsr"]) and _is_strict_int(fb["mxcsr"]):
        if (int(fa["mxcsr"]) & _MXCSR_CTRL_MASK) != (int(fb["mxcsr"]) & _MXCSR_CTRL_MASK):
            return True
    return False


def _first_int(payload: Dict[str, Any], keys: Tuple[str, ...]) -> Optional[int]:
    for key in keys:
        value = payload.get(key)
        if _is_strict_int(value):
            return int(value)
    return None


def _component_payload(payload: Dict[str, Any], component: str) -> Dict[str, Any]:
    """Find component telemetry while accepting v0.6 flat and nested schemas."""
    aliases = {
        "vfx": ("vfx",),
        "modernfx": ("modernfx", "modern_fx"),
        "csm": ("csm",),
        "grass": ("grass",),
    }[component]
    result: Dict[str, Any] = {}
    stack: List[Tuple[Dict[str, Any], int]] = [(payload, 0)]
    while stack:
        current, depth = stack.pop()
        for key, value in current.items():
            normalized = str(key).lower().replace("-", "_")
            if normalized in aliases:
                if isinstance(value, dict):
                    result.update(value)
                elif isinstance(value, bool):
                    result["render_only_isolated"] = value
                elif _is_strict_int(value):
                    result["logic_state_writes"] = value
            for alias in aliases:
                if normalized in {
                    f"{alias}_logic_state_writes",
                    f"{alias}_state_writes",
                    f"{alias}_render_only_isolated",
                    f"{alias}_pure_render_side",
                    f"{alias}_render_side_only",
                }:
                    result[normalized[len(alias) + 1 :]] = value
                elif depth < 3 and normalized.startswith(alias + "_") and isinstance(value, dict):
                    result.update(value)
            if depth < 3 and isinstance(value, dict) and normalized not in aliases:
                stack.append((value, depth + 1))
    if not result:
        # A single aggregate isolation record is valid for older v0.6 snapshots.
        for key in (
            "logic_state_writes",
            "render_only_isolated",
            "pure_render_side",
            "render_side_only",
        ):
            if key in payload:
                result[key] = payload[key]
    return result


def _audit_render_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    writes = _first_int(payload, ("logic_state_writes", "state_writes", "sync_state_writes"))
    write_keys = ("logic_state_writes", "state_writes", "sync_state_writes")
    invalid_write_type = any(key in payload and not _is_strict_int(payload[key]) for key in write_keys)
    isolated = next(
        (payload[key] for key in ("render_only_isolated", "pure_render_side", "render_side_only")
         if isinstance(payload.get(key), bool)),
        None,
    )
    isolation_keys = ("render_only_isolated", "pure_render_side", "render_side_only")
    invalid_isolation_type = any(key in payload and not isinstance(payload[key], bool) for key in isolation_keys)
    observed = writes is not None or isolated is not None or invalid_write_type or invalid_isolation_type
    violations: List[str] = []
    if invalid_write_type:
        violations.append("logic_state_writes must be an integer")
    if invalid_isolation_type:
        violations.append("render_only_isolated must be a boolean")
    if writes is not None and writes != 0:
        violations.append(f"logic_state_writes={writes}")
    if isolated is False:
        violations.append("render_only_isolated=false")
    return {
        "observed": observed,
        "ok": observed and not violations and (writes is None or writes == 0) and isolated is not False,
        "logic_state_writes": writes,
        "render_only_isolated": isolated,
        "violations": violations,
    }


_MODE3_MUTATION_KEYS = {
    "simulation_mutated",
    "sim_mutated",
    "simulation_mutations",
    "simulation_mutation",
    "simulation_mutation_count",
    "simulation_state_mutations",
    "simulation_state_mutation_count",
    "simulation_state_writes",
    "simulation_writes",
    "render_mutation_violations",
}
_MODE3_LOGIC_WRITE_KEYS = {"logic_state_writes", "state_writes", "sync_state_writes"}
_MODE3_SHM_KEYS = {
    "shm_frames_published", "shared_memory_frames_published", "shm_frame_count",
    "shm_frames_published_count", "shared_memory_frames",
}
_MODE3_NESTED_KEYS = {"renderer", "bridge", "mode3", "telemetry", "render_only", "x64"}
_MODE3_MAX_DEPTH = 8
_MODE3_MAX_PAYLOADS = 8192
_MODE3_LOCAL_SIDE_EFFECT_KEYS = {
    "local_player_side_effect", "local_player_side_effects", "local_player_writes",
    "local_state_writes", "getlocalplayer_writes", "getlocalplayer_calls",
    "local_branch_calls", "local_player_branch_calls", "local_only_branch_calls",
    "local_branch_side_effects", "local_branch_invocations", "local_side_effect",
}
_MODE3_SHM_READONLY_KEYS = {
    "shm_read_only", "shared_memory_read_only", "renderer_shm_read_only",
    "shared_memory_readonly", "shm_readonly", "shm_readonly_verified",
    "shared_memory_readonly_verified", "shm_mode_read_only",
}
_MODE3_SHM_WRITE_KEYS = {
    "shm_write_attempts", "shared_memory_writes", "shm_consumer_writes",
    "shared_memory_write_attempts", "shm_readonly_violations", "shm_write_count",
}


def _mode3_key(value: Any) -> str:
    return str(value).lower().replace("-", "_")


def _mode3_compact_key(value: Any) -> str:
    return "".join(character for character in _mode3_key(value) if character.isalnum())


def _mode3_key_matches(value: Any, keys: set[str]) -> bool:
    normalized = _mode3_key(value)
    compact = _mode3_compact_key(value)
    return normalized in keys or any(compact == _mode3_compact_key(key) for key in keys)


def _coerce_mode3_input(value: Union[str, bytes, bytearray, Dict[str, Any]]) -> Dict[str, Any]:
    """Parse a Mode 3 telemetry object without requiring a full snapshot schema."""
    if isinstance(value, dict):
        data = value
    elif isinstance(value, (bytes, bytearray)):
        if len(value) > _MAX_SNAPSHOT_BYTES:
            raise ValueError("Mode 3 telemetry exceeds 16 MiB budget")
        try:
            data = json.loads(bytes(value).decode("utf-8"), parse_constant=_reject_nonfinite_json_constant)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"invalid Mode 3 telemetry JSON: {exc}") from exc
    elif isinstance(value, str):
        try:
            encoded = value.encode("utf-8")
        except UnicodeError as exc:
            raise ValueError("invalid Mode 3 telemetry text encoding") from exc
        if len(encoded) > _MAX_SNAPSHOT_BYTES:
            raise ValueError("Mode 3 telemetry exceeds 16 MiB budget")
        try:
            data = json.loads(value, parse_constant=_reject_nonfinite_json_constant)
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"invalid Mode 3 telemetry JSON: {exc}") from exc
    else:
        raise ValueError("Mode 3 telemetry must be a dict, JSON string, or UTF-8 bytes")
    if not isinstance(data, dict):
        raise ValueError("Mode 3 telemetry root must be a JSON object")
    if "frames" in data:
        _validate_snapshot_schema(data)
    return data


def _iter_mode3_payloads(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    payloads: List[Dict[str, Any]] = []
    stack: List[Tuple[Dict[str, Any], int]] = [(data, 0)]
    seen: set[int] = set()
    while stack and len(payloads) < _MODE3_MAX_PAYLOADS:
        current, depth = stack.pop()
        marker = id(current)
        if marker in seen:
            continue
        seen.add(marker)
        payloads.append(current)
        if depth >= _MODE3_MAX_DEPTH:
            continue
        for key, value in current.items():
            if isinstance(value, dict):
                stack.append((value, depth + 1))
            elif isinstance(value, (list, tuple)):
                for child in value[:_MAX_FRAMES_PER_SNAPSHOT]:
                    if isinstance(child, dict):
                        stack.append((child, depth + 1))
    return payloads


def _mode3_values(payloads: List[Dict[str, Any]], keys: set[str]) -> Tuple[List[Any], bool]:
    values: List[Any] = []
    present = False
    for payload in payloads:
        for raw_key, value in payload.items():
            if _mode3_key_matches(raw_key, keys):
                values.append(value)
                present = True
    return values, present


def _mode3_hash_pairs(payloads: List[Dict[str, Any]]) -> List[Tuple[Any, Any]]:
    pairs: List[Tuple[Any, Any]] = []
    aliases = (
        ("pre_simulation_hash", "post_simulation_hash"),
        ("simulation_hash_before", "simulation_hash_after"),
        ("simulation_state_hash_before", "simulation_state_hash_after"),
    )
    compact_aliases = tuple((_mode3_compact_key(before), _mode3_compact_key(after)) for before, after in aliases)
    for payload in payloads:
        normalized = {_mode3_compact_key(raw_key): value for raw_key, value in payload.items()}
        for before, after in compact_aliases:
            if before in normalized or after in normalized:
                pairs.append((normalized.get(before), normalized.get(after)))
    return pairs


def _mode3_telemetry_present(value: Any) -> bool:
    if isinstance(value, (str, bytes, bytearray)):
        try:
            value = _coerce_mode3_input(value)
        except ValueError:
            return False
    if not isinstance(value, dict):
        return False
    for payload in _iter_mode3_payloads(value):
        for raw_key, bypass in payload.items():
            if _mode3_key_matches(raw_key, {"bypass_mode"}) and _is_strict_int(bypass) and bypass == 3:
                return True
    return False


def _mode3_hash_value_valid(value: Any) -> bool:
    if _is_strict_int(value):
        return True
    return isinstance(value, str) and bool(value.strip())


def _mode3_local_side_effect_values(payloads: List[Dict[str, Any]]) -> Tuple[List[Any], bool]:
    values: List[Any] = []
    event_marker = False
    marker_tokens = ("localplayer", "getlocalplayer", "localbranch")
    for payload in payloads:
        for raw_key, value in payload.items():
            compact = _mode3_compact_key(raw_key)
            if _mode3_key_matches(raw_key, _MODE3_LOCAL_SIDE_EFFECT_KEYS):
                values.append(value)
            elif any(token in compact for token in marker_tokens) and any(
                token in compact for token in ("call", "write", "branch", "sideeffect", "mutation", "invoke")
            ):
                values.append(value)
            if compact in {"events", "diagevents"} and isinstance(value, (list, tuple)):
                for event in value[:_MAX_EVENTS_PER_FRAME_SCHEMA]:
                    if not isinstance(event, dict):
                        continue
                    event_text = " ".join(str(event.get(key, "")).lower() for key in ("tag", "cause", "type", "name", "event"))
                    if any(token in event_text.replace("_", "").replace("-", "") for token in marker_tokens):
                        event_marker = True
    return values, event_marker


def audit_v200_mode3_render_only(
    snapshot_or_frame: Union[str, bytes, bytearray, Dict[str, Any]],
    peer_b: Optional[Union[str, bytes, bytearray, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Audit v2.0 x64 full-bypass Mode 3 Render-Only telemetry.

    Mode 3 is considered verified only when the bypass is explicitly enabled,
    no synchronized logic state was written, at least one frame was published to
    shared memory, and simulation mutation telemetry proves a zero delta.
    """
    if peer_b is not None:
        left = audit_v200_mode3_render_only(snapshot_or_frame)
        right = audit_v200_mode3_render_only(peer_b)
        violations = [f"peer_a:{item}" for item in left["violations"]]
        violations.extend(f"peer_b:{item}" for item in right["violations"])
        ok = bool(left["ok"] and right["ok"])
        return {
            "version": "2.0.0",
            "mode": 3,
            "observed": bool(left["observed"] and right["observed"]),
            "ok": ok,
            "badge": "MODE3_RENDER_ONLY_OK" if ok else (
                "MODE3_RENDER_ONLY_VIOLATION" if violations else "MODE3_RENDER_ONLY_UNVERIFIED"
            ),
            "bypass_mode": {"peer_a": left["bypass_mode"], "peer_b": right["bypass_mode"]},
            "logic_state_writes": {
                "peer_a": left["logic_state_writes"], "peer_b": right["logic_state_writes"],
            },
            "shm_frames_published": {
                "peer_a": left["shm_frames_published"], "peer_b": right["shm_frames_published"],
            },
            "simulation_mutated": bool(left["simulation_mutated"] or right["simulation_mutated"]),
            "simulation_mutation": {
                "peer_a": left["simulation_mutation"], "peer_b": right["simulation_mutation"],
            },
            "simulation_mutation_count": {
                "peer_a": left["simulation_mutation_count"], "peer_b": right["simulation_mutation_count"],
            },
            "simulation_mutations": {
                "peer_a": left["simulation_mutations"], "peer_b": right["simulation_mutations"],
            },
            "zero_simulation_mutation": bool(left["zero_simulation_mutation"] and right["zero_simulation_mutation"]),
            "shared_memory_read_only": {
                "peer_a": left.get("shared_memory_read_only"), "peer_b": right.get("shared_memory_read_only"),
            },
            "shared_memory_write_attempts": {
                "peer_a": left.get("shared_memory_write_attempts", []),
                "peer_b": right.get("shared_memory_write_attempts", []),
            },
            "local_branch_calls_detected": bool(left.get("local_branch_calls_detected") or right.get("local_branch_calls_detected")),
            "components": {
                name: {
                    "ok": bool(left["components"][name]["ok"] and right["components"][name]["ok"]),
                    "peer_a": left["components"][name],
                    "peer_b": right["components"][name],
                }
                for name in _RENDER_ONLY_COMPONENTS
            },
            "violations": violations,
            "remediation_hints_zh": sorted(set(
                left.get("remediation_hints_zh", []) + right.get("remediation_hints_zh", [])
            )),
            "peer_a": left,
            "peer_b": right,
            "summary_zh": "双端 v2.0 Mode 3 全旁路渲染隔离验证通过。" if ok else "至少一端未通过 v2.0 Mode 3 全旁路渲染隔离验证。",
        }

    data = _coerce_mode3_input(snapshot_or_frame)
    payloads = _iter_mode3_payloads(data)
    bypass_values, bypass_present = _mode3_values(payloads, {"bypass_mode"})
    logic_values, logic_present = _mode3_values(payloads, _MODE3_LOGIC_WRITE_KEYS)
    shm_values, shm_present = _mode3_values(payloads, _MODE3_SHM_KEYS)
    mutation_values, mutation_present = _mode3_values(payloads, _MODE3_MUTATION_KEYS)
    hash_pairs = _mode3_hash_pairs(payloads)
    local_side_effect_values, local_event_marker = _mode3_local_side_effect_values(payloads)
    shm_readonly_values, shm_readonly_present = _mode3_values(payloads, _MODE3_SHM_READONLY_KEYS)
    shm_write_values, shm_write_present = _mode3_values(payloads, _MODE3_SHM_WRITE_KEYS)
    violations: List[str] = []

    valid_bypass = [value for value in bypass_values if _is_strict_int(value)]
    if not bypass_present:
        violations.append("bypass_mode telemetry is missing")
    elif len(valid_bypass) != len(bypass_values):
        violations.append("bypass_mode must be an integer")
    elif any(value != 3 for value in valid_bypass):
        violations.append("bypass_mode must equal 3 for full x64 bypass")

    valid_logic = [value for value in logic_values if _is_strict_int(value)]
    if not logic_present:
        violations.append("logic_state_writes telemetry is missing")
    elif len(valid_logic) != len(logic_values):
        violations.append("logic_state_writes must be an integer")
    elif any(value != 0 for value in valid_logic):
        violations.append(f"logic_state_writes={next(value for value in valid_logic if value != 0)}")

    valid_shm = [value for value in shm_values if _is_strict_int(value)]
    if not shm_present:
        violations.append("shm_frames_published telemetry is missing")
    elif len(valid_shm) != len(shm_values):
        violations.append("shm_frames_published must be an integer")
    elif any(value < 0 for value in valid_shm):
        violations.append("shm_frames_published cannot be negative")
    elif any(value > 0xFFFFFFFF for value in valid_shm):
        violations.append("shm_frames_published exceeds uint32 bounds")
    elif any(value <= 0 for value in valid_shm):
        violations.append("shm_frames_published must be greater than zero")

    if shm_readonly_present:
        invalid_readonly_type = any(not isinstance(value, bool) for value in shm_readonly_values)
        if invalid_readonly_type:
            violations.append("shared memory read-only telemetry must be boolean")
        elif any(value is not True for value in shm_readonly_values):
            violations.append("shared memory must remain read-only under Mode 3")
    if shm_write_present:
        invalid_write_type = any(
            not isinstance(value, bool)
            and not _is_strict_int(value)
            and not (isinstance(value, (list, tuple, set, dict)) and not value)
            for value in shm_write_values
        )
        if invalid_write_type:
            violations.append("shared memory write telemetry must be boolean, integer, or an empty event list")
        elif any(
            (value is True)
            or (_is_strict_int(value) and value != 0)
            or (isinstance(value, (list, tuple, set, dict)) and bool(value))
            for value in shm_write_values
        ):
            violations.append("shared memory write attempt detected under Mode 3")

    if local_event_marker:
        violations.append("local player or local branch call detected under Mode 3")
    local_side_effect_bad = False
    for value in local_side_effect_values:
        if isinstance(value, bool):
            local_bad = value
        elif _is_strict_int(value):
            local_bad = value != 0
        elif isinstance(value, (list, tuple, set, dict)):
            local_bad = bool(value)
        else:
            local_bad = True
        if local_bad:
            local_side_effect_bad = True
            violations.append("local player or local branch side effect detected under Mode 3")
            break

    mutation_bad = False
    if not mutation_present and not hash_pairs:
        violations.append("simulation mutation telemetry is missing")
    for value in mutation_values:
        if isinstance(value, bool):
            mutation_bad |= value
        elif _is_strict_int(value):
            mutation_bad |= value != 0
        else:
            mutation_bad = True
            violations.append("simulation mutation telemetry must be boolean or integer")
    if mutation_bad:
        violations.append("simulation mutation must remain zero under Mode 3")
    for before, after in hash_pairs:
        if not _mode3_hash_value_valid(before) or not _mode3_hash_value_valid(after):
            mutation_bad = True
            violations.append("simulation state hash pair is incomplete under Mode 3")
        elif before != after:
            mutation_bad = True
            violations.append("simulation state hash changed during Mode 3")

    observed = bool(bypass_present or logic_present or shm_present or mutation_present or hash_pairs)
    bypass_mode = valid_bypass[0] if valid_bypass else None
    logic_state_writes = valid_logic[0] if valid_logic else None
    shm_frames_published = max(valid_shm) if valid_shm else None
    mutation_counts = [value for value in mutation_values if _is_strict_int(value) and not isinstance(value, bool)]
    simulation_mutation_count = max((value for value in mutation_counts if value >= 0), default=1 if mutation_bad else 0 if mutation_present else None)
    zero_mutation = bool((mutation_present or hash_pairs) and not mutation_bad)
    ok = bool(observed and not violations and bypass_mode == 3 and logic_state_writes == 0 and shm_frames_published is not None and shm_frames_published > 0 and zero_mutation)
    component_result = {
        name: {"observed": observed, "ok": ok, "violations": list(violations)}
        for name in _RENDER_ONLY_COMPONENTS
    }
    return {
        "version": "2.0.0",
        "mode": 3,
        "observed": observed,
        "ok": ok,
        "badge": "MODE3_RENDER_ONLY_OK" if ok else (
            "MODE3_RENDER_ONLY_VIOLATION" if violations else "MODE3_RENDER_ONLY_UNVERIFIED"
        ),
        "bypass_mode": bypass_mode,
        "logic_state_writes": logic_state_writes,
        "shm_frames_published": shm_frames_published,
        "simulation_mutated": bool(mutation_bad),
        "simulation_mutation": simulation_mutation_count,
        "simulation_mutation_count": simulation_mutation_count,
        "simulation_mutations": simulation_mutation_count,
        "zero_simulation_mutation": zero_mutation,
        "shared_memory_read_only": all(value is True for value in shm_readonly_values) if shm_readonly_present else None,
        "shared_memory_write_attempts": list(shm_write_values) if shm_write_present else [],
        "local_branch_calls_detected": bool(local_event_marker or local_side_effect_bad),
        "violations": violations,
        "components": component_result,
        "remediation_hints_zh": [] if ok else [
            "确认 bypass_mode == 3、logic_state_writes == 0，并持续发布共享内存帧。",
            "确认全旁路期间 simulation_mutation 与 simulation_state_writes 保持为 0。",
        ],
        "summary_zh": "v2.0 Mode 3 全旁路渲染隔离验证通过。" if ok else "v2.0 Mode 3 全旁路渲染隔离验证未通过。",
    }


verify_v200_mode3_render_only = audit_v200_mode3_render_only
verify_mode3_render_only = audit_v200_mode3_render_only
audit_mode3_render_only = audit_v200_mode3_render_only
verify_bypass_mode3_isolation = audit_v200_mode3_render_only
verify_v2_mode3_render_only = audit_v200_mode3_render_only
verify_mode3_render_only_isolation = audit_v200_mode3_render_only


def verify_render_only_isolation(
    snapshot_or_frame: Union[str, bytes, bytearray, Dict[str, Any]],
    peer_b: Optional[Union[str, bytes, bytearray, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Audit v0.6.0 render-only telemetry without mutating the supplied snapshot.

    The result is deliberately JSON-shaped so it can be displayed by the Qt panel and
    consumed by the CLI. Missing telemetry is reported as ``observed=False`` rather
    than silently advertised as isolated.
    """
    if isinstance(snapshot_or_frame, (str, bytes, bytearray)):
        snapshot_or_frame = _coerce_mode3_input(snapshot_or_frame)
    if isinstance(peer_b, (str, bytes, bytearray)):
        peer_b = _coerce_mode3_input(peer_b)
    if _mode3_telemetry_present(snapshot_or_frame) or _mode3_telemetry_present(peer_b):
        return audit_v200_mode3_render_only(snapshot_or_frame, peer_b)
    if peer_b is not None:
        left = verify_render_only_isolation(snapshot_or_frame)
        right = verify_render_only_isolation(peer_b)
        return {
            "version": "0.6.0",
            "observed": bool(left["observed"] and right["observed"]),
            "ok": bool(left["ok"] and right["ok"]),
            "badge": "RENDER_ONLY_OK" if left["ok"] and right["ok"] else "RENDER_ONLY_REVIEW",
            "summary_zh": "双端渲染侧隔离验证通过。" if left["ok"] and right["ok"] else "至少一端未通过渲染侧隔离验证。",
            "logic_state_writes": {
                "peer_a": left["logic_state_writes"],
                "peer_b": right["logic_state_writes"],
            },
            "components": {
                name: {
                    "ok": bool(left["components"][name]["ok"] and right["components"][name]["ok"]),
                    "peer_a": left["components"][name],
                    "peer_b": right["components"][name],
                }
                for name in _RENDER_ONLY_COMPONENTS
            },
            "peer_a": left,
            "peer_b": right,
            "remediation_hints_zh": sorted(set(
                left["remediation_hints_zh"] + right["remediation_hints_zh"]
            )),
        }
    if not isinstance(snapshot_or_frame, dict):
        raise ValueError("render-only isolation input must be a JSON object")
    root = _audit_render_payload(snapshot_or_frame)
    components: Dict[str, Dict[str, Any]] = {}
    for component in _RENDER_ONLY_COMPONENTS:
        components[component] = _audit_render_payload(_component_payload(snapshot_or_frame, component))

    frames = snapshot_or_frame.get("frames")
    frame_results: List[Dict[str, Any]] = []
    if isinstance(frames, list):
        for frame in frames[:_MAX_FRAMES_PER_SNAPSHOT]:
            if isinstance(frame, dict):
                frame_results.append(_audit_render_payload(frame))
    violations = list(root["violations"])
    for component, result in components.items():
        for violation in result["violations"]:
            violations.append(f"{component}:{violation}")
    for index, result in enumerate(frame_results):
        for violation in result["violations"]:
            violations.append(f"frame[{index}]:{violation}")
    observed = bool(root["observed"] or any(r["observed"] for r in components.values())
                    or any(r["observed"] for r in frame_results))
    components_complete = all(result["observed"] for result in components.values())
    ok = observed and components_complete and not violations and all(
        result["ok"] for result in components.values()
    ) and all(result["ok"] for result in frame_results if result["observed"])
    if ok:
        summary = "渲染侧隔离验证通过：logic_state_writes 为 0，VFX、ModernFX、CSM、Grass 均未写入同步逻辑状态。"
        hints: List[str] = []
    elif violations:
        summary = "渲染侧隔离验证失败：检测到渲染路径写入同步逻辑状态。"
        hints = [
            "将 VFX/ModernFX/CSM/Grass 的更新限制在渲染线程和只读快照，确保 logic_state_writes == 0。",
            "移除渲染回调中的单位、句柄、玩家或同步事件写入，并把变更排队到确定性 Tick 入口。",
        ]
    else:
        summary = "未提供完整的 v0.6.0 渲染隔离遥测，无法确认纯渲染侧安全。"
        hints = [
            "重新采集包含 logic_state_writes、render_only_isolated 以及 VFX/ModernFX/CSM/Grass 分项遥测的快照。",
        ]
    return {
        "version": "0.6.0",
        "observed": observed,
        "ok": ok,
        "badge": "RENDER_ONLY_OK" if ok else ("RENDER_ONLY_VIOLATION" if violations else "RENDER_ONLY_UNVERIFIED"),
        "logic_state_writes": root["logic_state_writes"],
        "render_only_isolated": root["render_only_isolated"],
        "components": components,
        "violations": violations,
        "remediation_hints_zh": hints,
        "summary_zh": summary,
    }


def _handle_signature(frame: Optional[Dict[str, Any]]) -> Any:
    if not frame:
        return None
    values: List[Any] = []
    keys = {"handle_id", "handle_ids", "unit_handle", "unit_handles", "target_handle", "owner_handle", "handles"}
    stack: List[Tuple[Any, int]] = [(frame, 0)]
    while stack:
        current, depth = stack.pop()
        if depth > 3:
            continue
        if isinstance(current, dict):
            for key, value in current.items():
                normalized = str(key).lower().replace("-", "_")
                if normalized in keys or ("handle" in normalized and normalized.endswith(("id", "ids", "list"))):
                    values.append((normalized, value))
                elif depth < 3 and isinstance(value, (dict, list, tuple)):
                    stack.append((value, depth + 1))
        elif isinstance(current, (list, tuple)) and depth < 3:
            stack.extend((value, depth + 1) for value in current[:64])
    return values or None


def _has_local_player_side_effect(frame: Optional[Dict[str, Any]]) -> bool:
    if not frame:
        return False
    for key in ("local_player_side_effects", "local_player_writes", "local_state_writes", "getlocalplayer_writes"):
        value = frame.get(key)
        if (_is_strict_int(value) and value > 0) or value is True:
            return True
    for event in frame.get("events") or ():
        marker = f"{event.get('tag', '')} {event.get('cause', '')}".lower()
        if "local_player" in marker or "getlocalplayer" in marker:
            return True
    return False


def _automatic_attribution(
    frame_a: Optional[Dict[str, Any]],
    frame_b: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Infer common local-only causes from explicit telemetry markers.

    The detector is intentionally marker based.  A camera or UI value can differ
    legitimately between peers, so it is only promoted when the producer labels the
    value as a local/simulation-side write or an event carries a matching tag.
    """
    frames = [frame for frame in (frame_a, frame_b) if isinstance(frame, dict)]
    evidence: List[str] = []
    camera = ui = floating_random = handle_writeback = False
    marker_keys = {
        "camera": ("camera", "local_camera", "camera_state", "camera_write", "camera_writes"),
        "ui": ("ui", "local_ui", "ui_state", "ui_write", "cursor", "selection"),
        "floating_random": (
            "float_random", "floating_random", "floating_rng", "random_float", "float_rng",
            "fp_random", "random_fp", "rng_float_calls", "rng_float_state",
        ),
        "handle_writeback": (
            "handle_writeback", "handle_write_back", "unsynced_handle", "simulation_handle",
            "handle_state_writeback", "handle_writeback_count",
        ),
    }

    def key_has_marker(key: str, marker: str) -> bool:
        if marker in {"ui", "camera"}:
            return key == marker or key.startswith(marker + "_") or key.endswith("_" + marker) or f"_{marker}_" in key
        return marker in key

    for frame in frames:
        stack: List[Tuple[Any, int, str]] = [(frame, 0, "frame")]
        while stack:
            current, depth, path = stack.pop()
            if depth > 4:
                continue
            if isinstance(current, dict):
                for raw_key, value in current.items():
                    key = str(raw_key).lower().replace("-", "_")
                    location = f"{path}.{key}"
                    if any(key_has_marker(key, token) for token in marker_keys["camera"]):
                        camera = True
                        evidence.append(location)
                    if any(key_has_marker(key, token) for token in marker_keys["ui"]):
                        ui = True
                        evidence.append(location)
                    if any(key_has_marker(key, token) for token in marker_keys["floating_random"]):
                        floating_random = True
                        evidence.append(location)
                    if any(key_has_marker(key, token) for token in marker_keys["handle_writeback"]):
                        handle_writeback = True
                        evidence.append(location)
                    if depth < 4 and isinstance(value, (dict, list, tuple)):
                        stack.append((value, depth + 1, location))
            elif isinstance(current, (list, tuple)):
                for index, value in enumerate(current[:64]):
                    if isinstance(value, (dict, list, tuple)):
                        stack.append((value, depth + 1, f"{path}[{index}]"))

        for event in frame.get("events") or ():
            if not isinstance(event, dict):
                continue
            marker = " ".join(str(event.get(key, "")) for key in ("tag", "cause", "type", "name")).lower()
            if "camera" in marker:
                camera = True
                evidence.append("event:camera")
            if any(token in marker for token in ("ui", "cursor", "selection", "local_player")):
                ui = True
                evidence.append("event:ui")
            if any(token in marker for token in ("float_random", "floating_rng", "random_float", "fp_random")):
                floating_random = True
                evidence.append("event:floating_random")
            if any(token in marker for token in ("handle_writeback", "unsynced_handle", "simulation_handle")):
                handle_writeback = True
                evidence.append("event:handle_writeback")

    if handle_writeback:
        category = "unsynchronized_handle_writeback"
    elif floating_random:
        category = "floating_point_random_desync"
    elif camera and ui:
        category = "local_camera_ui_side_effect"
    elif camera:
        category = "local_camera_side_effect"
    elif ui:
        category = "local_ui_side_effect"
    else:
        category = None
    return {
        "detected": category is not None,
        "category": category,
        "evidence": sorted(set(evidence))[:32],
    }


def _timeline_category(fa: Optional[Dict[str, Any]], fb: Optional[Dict[str, Any]], render_only_ok: bool) -> str:
    if fa is None or fb is None:
        return "frame_missing"
    rng_diff = (
        fa.get("rng_seed") != fb.get("rng_seed")
        or fa.get("rng_calls") != fb.get("rng_calls")
        or ("rng_hash64" in fa and "rng_hash64" in fb and fa.get("rng_hash64") != fb.get("rng_hash64"))
    )
    if rng_diff:
        return "rng_drift"
    handle_a = _handle_signature(fa)
    handle_b = _handle_signature(fb)
    if handle_a != handle_b and (handle_a or handle_b):
        return "handle_mismatch"
    if _has_local_player_side_effect(fa) or _has_local_player_side_effect(fb):
        return "local_player_side_effect"
    if _frames_match(fa, fb) and render_only_ok:
        return "render_only_ok"
    return "state_hash_mismatch" if not _frames_match(fa, fb) else "sync_ok"


def _timeline_frame_summary(frame: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if frame is None:
        return None
    return {
        key: frame[key]
        for key in (
            "tick", "combined_hash64", "rng_seed", "rng_calls", "rng_hash64",
            "spatial_checksum64", "game_checksum32",
        )
        if key in frame
    }


def diagnose_desync_snapshots(
    peer_a_json_or_dict: Union[str, bytes, bytearray, Dict[str, Any]],
    peer_b_json_or_dict: Union[str, bytes, bytearray, Dict[str, Any]],
) -> DesyncDiffReport:
    """Compare Host (peer_a) and Client (peer_b) sync snapshots and pinpoint the exact first diverged tick/event."""
    a = normalize_snapshot(peer_a_json_or_dict)
    b = normalize_snapshot(peer_b_json_or_dict)
    hash_chain_comparison = compare_deterministic_hash_chains(a, b)
    binary_first_tick = hash_chain_comparison.get("first_diverged_tick")
    isolation_a = verify_render_only_isolation(a)
    isolation_b = verify_render_only_isolation(b)
    mode3_active = bool(isolation_a.get("mode") == 3 or isolation_b.get("mode") == 3)
    render_only_isolation = {
        "version": "2.0.0" if mode3_active else "0.6.0",
        "mode": 3 if mode3_active else None,
        "ok": bool(isolation_a["ok"] and isolation_b["ok"]),
        "badge": (
            "MODE3_RENDER_ONLY_OK" if mode3_active and isolation_a["ok"] and isolation_b["ok"]
            else "MODE3_RENDER_ONLY_REVIEW" if mode3_active else
            "RENDER_ONLY_OK" if isolation_a["ok"] and isolation_b["ok"] else "RENDER_ONLY_REVIEW"
        ),
        "summary_zh": "双端渲染侧隔离验证通过。" if isolation_a["ok"] and isolation_b["ok"] else "至少一端未通过渲染侧隔离验证。",
        "logic_state_writes": {
            "peer_a": isolation_a["logic_state_writes"],
            "peer_b": isolation_b["logic_state_writes"],
        },
        "components": {
            name: {
                "ok": bool(isolation_a["components"][name]["ok"] and isolation_b["components"][name]["ok"]),
                "peer_a": isolation_a["components"][name],
                "peer_b": isolation_b["components"][name],
            }
            for name in _RENDER_ONLY_COMPONENTS
        },
        "peer_a": isolation_a,
        "peer_b": isolation_b,
        "remediation_hints_zh": sorted(set(
            isolation_a["remediation_hints_zh"] + isolation_b["remediation_hints_zh"]
        )),
    }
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
    automatic_attribution: Dict[str, Any] = {"detected": False, "category": None, "evidence": []}
    div_fa: Optional[Dict[str, Any]] = None
    div_fb: Optional[Dict[str, Any]] = None
    matching_history: List[Dict[str, Any]] = []
    isolation_violation_tick: Optional[int] = None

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

        render_mut_tick = (
            _frame_has_cause(fa, "RENDER_THREAD_MUTATION")
            or _frame_has_cause(fb, "RENDER_THREAD_MUTATION")
            or bool(_diag_events_for_tick(a, tick, "RENDER_THREAD_MUTATION"))
            or bool(_diag_events_for_tick(b, tick, "RENDER_THREAD_MUTATION"))
        )
        frame_iso_a = verify_render_only_isolation(fa) if fa is not None else {"violations": []}
        frame_iso_b = verify_render_only_isolation(fb) if fb is not None else {"violations": []}
        render_only_violation = bool(frame_iso_a["violations"] or frame_iso_b["violations"])
        common_keys = (set(fa.keys()) & set(fb.keys())) if (fa is not None and fb is not None) else set()
        frame_payload_diff = bool(
            fa is not None and fb is not None
            and _frame_digest({k: fa[k] for k in common_keys}) != _frame_digest({k: fb[k] for k in common_keys})
        )
        semantic_rng_diff = bool(
            fa is not None and fb is not None and (
                fa.get("rng_seed") != fb.get("rng_seed")
                or fa.get("rng_calls") != fb.get("rng_calls")
                or ("rng_hash64" in fa and "rng_hash64" in fb and fa.get("rng_hash64") != fb.get("rng_hash64"))
            )
        )
        handle_diff = bool(
            fa is not None and fb is not None
            and _handle_signature(fa) != _handle_signature(fb)
            and (_handle_signature(fa) or _handle_signature(fb))
        )
        local_side_effect = _has_local_player_side_effect(fa) or _has_local_player_side_effect(fb)
        frame_attribution = _automatic_attribution(fa, fb)
        if frame_attribution["detected"]:
            automatic_attribution = frame_attribution
        if render_only_violation and isolation_violation_tick is None:
            isolation_violation_tick = tick
        if (
            fa is not None and fb is not None and _frames_match(fa, fb)
            and not frame_payload_diff
            and not render_mut_tick and not render_only_violation
            and not _fpu_state_differs(fa, fb)
            and not semantic_rng_diff and not handle_diff and not local_side_effect
        ):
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

        fpu_active_diff = _fpu_state_differs(fa, fb)
        fpu_drift_flagged = (
            fpu_active_diff
            or _frame_has_cause(fa, "FPU_CW_DRIFT")
            or _frame_has_cause(fb, "FPU_CW_DRIFT")
            or bool(_diag_events_for_tick(a, tick, "FPU_CW_DRIFT"))
            or bool(_diag_events_for_tick(b, tick, "FPU_CW_DRIFT"))
        )
        rng_diff = semantic_rng_diff
        if render_mut_tick:
            category = "RENDER_THREAD_MUTATION"
            event_diff = {
                **event_diff,
                "peer_a_violations": fa.get("render_mutation_violations", a.get("render_mutation_violations", 0)),
                "peer_b_violations": fb.get("render_mutation_violations", b.get("render_mutation_violations", 0)),
                "peer_a_diag_events": _diag_events_for_tick(a, tick, "RENDER_THREAD_MUTATION"),
                "peer_b_diag_events": _diag_events_for_tick(b, tick, "RENDER_THREAD_MUTATION"),
            }
        elif render_only_violation:
            category = "render_only_isolation_violation"
            event_diff = {
                **event_diff,
                "peer_a_isolation": frame_iso_a,
                "peer_b_isolation": frame_iso_b,
            }
        elif fpu_active_diff:
            category = "FPU_CW_DRIFT"
            event_diff = {
                **event_diff,
                "peer_a_fpu_cw": hex(int(fa["fpu_cw"])) if _is_strict_int(fa.get("fpu_cw")) else None,
                "peer_b_fpu_cw": hex(int(fb["fpu_cw"])) if _is_strict_int(fb.get("fpu_cw")) else None,
                "peer_a_mxcsr": hex(int(fa["mxcsr"])) if _is_strict_int(fa.get("mxcsr")) else None,
                "peer_b_mxcsr": hex(int(fb["mxcsr"])) if _is_strict_int(fb.get("mxcsr")) else None,
                "peer_a_fpu_drift_count": fa.get("fpu_drift_count", a.get("fpu_drift_count", 0)),
                "peer_b_fpu_drift_count": fb.get("fpu_drift_count", b.get("fpu_drift_count", 0)),
                "peer_a_diag_events": _diag_events_for_tick(a, tick, "FPU_CW_DRIFT"),
                "peer_b_diag_events": _diag_events_for_tick(b, tick, "FPU_CW_DRIFT"),
            }
        elif frame_attribution["detected"]:
            category = str(frame_attribution["category"])
            event_diff = {**event_diff, "automatic_attribution": frame_attribution}
        elif rng_diff:
            category = "rng_stream_desync"
        elif handle_diff:
            category = "handle_mismatch"
        elif local_side_effect:
            category = "local_player_side_effect"
        elif first_ev_idx is not None:
            category = "local_event_divergence"
        elif fa.get("spatial_checksum64") != fb.get("spatial_checksum64"):
            category = "spatial_grid_desync"
        elif fa.get("game_checksum32") != fb.get("game_checksum32"):
            category = "game_checksum_desync"
        elif fpu_drift_flagged:
            category = "FPU_CW_DRIFT"
            event_diff = {
                **event_diff,
                "peer_a_fpu_cw": hex(int(fa["fpu_cw"])) if _is_strict_int(fa.get("fpu_cw")) else None,
                "peer_b_fpu_cw": hex(int(fb["fpu_cw"])) if _is_strict_int(fb.get("fpu_cw")) else None,
                "peer_a_mxcsr": hex(int(fa["mxcsr"])) if _is_strict_int(fa.get("mxcsr")) else None,
                "peer_b_mxcsr": hex(int(fb["mxcsr"])) if _is_strict_int(fb.get("mxcsr")) else None,
                "peer_a_fpu_drift_count": fa.get("fpu_drift_count", a.get("fpu_drift_count", 0)),
                "peer_b_fpu_drift_count": fb.get("fpu_drift_count", b.get("fpu_drift_count", 0)),
                "peer_a_diag_events": _diag_events_for_tick(a, tick, "FPU_CW_DRIFT"),
                "peer_b_diag_events": _diag_events_for_tick(b, tick, "FPU_CW_DRIFT"),
            }
        else:
            category = "combined_hash_mismatch"
        break

    # Top-level watchdog check when no individual frame diverged
    if first_tick is None:
        if isolation_a["violations"] or isolation_b["violations"]:
            first_tick = isolation_violation_tick if isolation_violation_tick is not None else (all_ticks[0] if all_ticks else 0)
            category = "render_only_isolation_violation"
            div_fa = am.get(first_tick)
            div_fb = bm.get(first_tick)
            event_diff = {
                "peer_a_isolation": isolation_a,
                "peer_b_isolation": isolation_b,
            }
        a_rm = int(a.get("render_mutation_violations", 0)) if _is_strict_int(a.get("render_mutation_violations")) else 0
        b_rm = int(b.get("render_mutation_violations", 0)) if _is_strict_int(b.get("render_mutation_violations")) else 0
        a_rm_evs = _diag_events_for_tick(a, None, "RENDER_THREAD_MUTATION")
        b_rm_evs = _diag_events_for_tick(b, None, "RENDER_THREAD_MUTATION")
        if first_tick is None and (
            a_rm > 0
            or b_rm > 0
            or str(a.get("root_cause", "")).upper() == "RENDER_THREAD_MUTATION"
            or str(b.get("root_cause", "")).upper() == "RENDER_THREAD_MUTATION"
            or a_rm_evs
            or b_rm_evs
        ):
            ev_ticks = [int(e["tick"]) for e in (a_rm_evs + b_rm_evs) if _is_strict_int(e.get("tick"))]
            first_tick = min(ev_ticks) if ev_ticks else (all_ticks[0] if all_ticks else 0)
            category = "RENDER_THREAD_MUTATION"
            div_fa = am.get(first_tick)
            div_fb = bm.get(first_tick)
            event_diff = {
                "peer_a_violations": a_rm,
                "peer_b_violations": b_rm,
                "peer_a_diag_events": a_rm_evs,
                "peer_b_diag_events": b_rm_evs,
            }
        elif first_tick is None and (_fpu_state_differs(a, b) or (
            str(a.get("root_cause", "")).upper() == "FPU_CW_DRIFT"
            and str(b.get("root_cause", "")).upper() != "FPU_CW_DRIFT"
        ) or (
            str(b.get("root_cause", "")).upper() == "FPU_CW_DRIFT"
            and str(a.get("root_cause", "")).upper() != "FPU_CW_DRIFT"
        )):
            a_fpu_evs = _diag_events_for_tick(a, None, "FPU_CW_DRIFT")
            b_fpu_evs = _diag_events_for_tick(b, None, "FPU_CW_DRIFT")
            ev_ticks = [int(e["tick"]) for e in (a_fpu_evs + b_fpu_evs) if _is_strict_int(e.get("tick"))]
            first_tick = min(ev_ticks) if ev_ticks else (all_ticks[0] if all_ticks else 0)
            category = "FPU_CW_DRIFT"
            div_fa = am.get(first_tick)
            div_fb = bm.get(first_tick)
            event_diff = {
                "peer_a_fpu_cw": hex(int(a["fpu_cw"])) if _is_strict_int(a.get("fpu_cw")) else None,
                "peer_b_fpu_cw": hex(int(b["fpu_cw"])) if _is_strict_int(b.get("fpu_cw")) else None,
                "peer_a_mxcsr": hex(int(a["mxcsr"])) if _is_strict_int(a.get("mxcsr")) else None,
                "peer_b_mxcsr": hex(int(b["mxcsr"])) if _is_strict_int(b.get("mxcsr")) else None,
                "peer_a_fpu_drift_count": a.get("fpu_drift_count", 0),
                "peer_b_fpu_drift_count": b.get("fpu_drift_count", 0),
                "peer_a_diag_events": a_fpu_evs,
                "peer_b_diag_events": b_fpu_evs,
            }

    timeline_diff: List[Dict[str, Any]] = []
    timeline_render_ok = bool(isolation_a["ok"] and isolation_b["ok"])
    for tick in all_ticks[: _MAX_FRAMES_PER_SNAPSHOT * 2]:
        fa = am.get(tick)
        fb = bm.get(tick)
        timeline_diff.append({
            "tick": tick,
            "category": _timeline_category(fa, fb, timeline_render_ok),
            "peer_a": _timeline_frame_summary(fa),
            "peer_b": _timeline_frame_summary(fb),
        })

    summaries = {
        "none": "双端同步快照完全一致，未检测到联机异步。",
        "render_only_isolation_violation": (
            f"第 {first_tick} 帧未通过 v0.6.0 渲染侧隔离检查：logic_state_writes 必须为 0。"
            "请把 VFX、ModernFX、CSM、Grass 的写操作移到确定性 Tick，并让渲染回调只读快照。"
        ),
        "handle_mismatch": (
            f"第 {first_tick} 帧的单位或对象句柄不一致。请检查句柄生命周期、销毁/复用顺序，"
            "并在同步 Tick 内传递稳定的 handle_id，渲染侧只读取句柄。"
        ),
        "local_player_side_effect": (
            f"第 {first_tick} 帧检测到本地玩家副作用。请把 GetLocalPlayer/UI/输入结果限制在本地渲染层，"
            "不要写入同步状态或触发同步事件。"
        ),
        "RENDER_THREAD_MUTATION": (
            f"第 {first_tick} 帧检测到渲染线程违规修改逻辑状态（RENDER_THREAD_MUTATION），"
            "渲染接管/ImGui/后处理回调必须严格只读双缓冲快照，严禁在渲染阶段反向写入模拟状态或调用同步写接口！"
        ),
        "FPU_CW_DRIFT": (
            f"第 {first_tick} 帧检测到 x87 FPU 控制字或 SSE MXCSR 浮点环境漂移（FPU_CW_DRIFT），"
            "常见于 D3D9 驱动未设 D3DCREATE_FPU_PRESERVE 将 x87 降为 24-bit 或跨厂商 FTZ/DAZ 差异；"
            "请确认模拟 Tick 入口已包裹 mmr_sync_enter_det_tick / mmr_sync_leave_det_tick 锁帧守卫。"
        ),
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

    summaries.update({
        "unsynchronized_handle_writeback": f"Tick {first_tick}: unsynchronized handle write-back mutated simulation state.",
        "floating_point_random_desync": f"Tick {first_tick}: floating-point random stream diverged between peers.",
        "local_camera_side_effect": f"Tick {first_tick}: local camera state leaked into synchronized simulation.",
        "local_ui_side_effect": f"Tick {first_tick}: local UI state leaked into synchronized simulation.",
        "local_camera_ui_side_effect": f"Tick {first_tick}: local camera/UI state leaked into synchronized simulation.",
    })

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
        render_only_isolation=render_only_isolation,
        timeline_diff=timeline_diff,
        binary_search_first_diverged_tick=binary_first_tick,
        hash_chain_comparison=hash_chain_comparison,
        automatic_attribution=automatic_attribution,
    )
