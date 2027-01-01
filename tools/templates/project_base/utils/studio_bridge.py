"""魔兽3 Python 实时调试桥（供 PY作图小助手 实时调试终端直连，纯标准库零依赖）。

安全设计：
- 仅监听本机 127.0.0.1:15679，不暴露到局域网/公网；
- 后台线程仅负责收发 JSON 行消息，所有 Python 代码执行与模块热重载均在
  魔兽主线程 Tick 的 `poll()` 中执行，避免跨线程调用 JASS/JAPI 引发崩溃；
- 正式发布（一键发布）时会自动剔除本文件，线上地图零调试残留。
"""

from __future__ import annotations

import ast
import collections
import ctypes
import importlib
import io
import json
import keyword
import os
import queue
import socket
import sys
import threading
import time
import tokenize
import traceback
import types
from typing import Any, Deque, Dict, List, Optional, Tuple

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 15679
MAX_PORT_SCAN = 12
MAX_SEND_QUEUE = 256
MAX_CMD_QUEUE = 512
MAX_LINE_BYTES = 1024 * 1024
MAX_RENDER_PARAMS = 128
MAX_BATCH_PARAMS = 128

_cmd_queue: "queue.Queue[Dict[str, Any]]" = queue.Queue(maxsize=MAX_CMD_QUEUE)
_send_cond = threading.Condition()
_send_queue: "Deque[bytes]" = collections.deque(maxlen=MAX_SEND_QUEUE)
_clients_lock = threading.Lock()
_clients: List[socket.socket] = []
_stop_event = threading.Event()
_server_sock: Optional[socket.socket] = None
_server_thread: Optional[threading.Thread] = None
_sender_thread: Optional[threading.Thread] = None
_orig_stdout: Any = None
_orig_stderr: Any = None
_started = False
_bound_port: int = DEFAULT_PORT
_instance_role: str = "单人"
_repl_globals: Dict[str, Any] = {}
_POLLING = False
_render_params: Dict[str, Any] = {}
_render_param_handler: Any = None
_profiler_provider: Any = None
_render_control_state: Dict[str, Any] = {}
_profiler_enabled = True
_profiler_interval_ms = 150
_profiler_last_ms = 0.0

_VFX_TEST_PRESETS = frozenset(
    {
        "meteor_burst_v2",
        "chain_storm_v2",
        "frost_nova_ring_v2",
        "blade_distortion_v2",
        "sacred_polar_circle_v2",
        "toxic_sorted_mist_v2",
        "clear_all",
    }
)
_V050_FLOAT_RANGES = {
    "bloom_radius": (0.25, 3.0),
    "ssao_strength": (0.0, 2.0),
    "ssao_radius": (4.0, 160.0),
    "ssao_bias": (0.0001, 0.05),
    "cas_sharpness": (0.0, 1.0),
    "lut_strength": (0.0, 1.0),
    "height_fog_base_z": (-100000.0, 100000.0),
    "height_fog_density": (0.0, 1.0),
}
_V050_BOOL_FIELDS = frozenset(
    {
        "bloom_karis_enable",
        "ssao_enable",
        "water_enhance_enable",
        "terrain_2stage_enable",
        "height_fog_enable",
        "distortion_enable",
    }
)


def _runtime_functions(*names: str) -> List[Any]:
    """Return known engine callbacks, importing only the project-base clients."""
    funcs: List[Any] = []
    module_names = (
        "mmr_engine",
        "utils.modern_fx_client",
        "modern_fx_client",
        "utils.vfx_system_client",
        "vfx_system_client",
        "utils.advanced_lighting_client",
        "advanced_lighting_client",
    )
    modules = []
    for module_name in module_names:
        mod = sys.modules.get(module_name)
        if mod is None:
            try:
                mod = importlib.import_module(module_name)
            except Exception:
                mod = None
        if mod is not None and mod not in modules:
            modules.append(mod)
    for mod in modules:
        for name in names:
            fn = getattr(mod, name, None)
            if callable(fn) and fn not in funcs:
                funcs.append(fn)
        for getter_name in ("get_client", "get_vfx_client"):
            getter = getattr(mod, getter_name, None)
            if callable(getter):
                try:
                    client = getter()
                except Exception:
                    client = None
                if client is not None:
                    for name in names:
                        fn = getattr(client, name, None)
                        if callable(fn) and fn not in funcs:
                            funcs.append(fn)
    return funcs


def _call_runtime(names: Tuple[str, ...], payload: Any, *, spread: bool = False) -> bool:
    """Best-effort main-thread dispatch. Missing engine bindings are harmless."""
    for fn in _runtime_functions(*names):
        try:
            if payload is None:
                fn()
            elif spread and isinstance(payload, dict):
                try:
                    fn(**payload)
                except TypeError:
                    fn(payload)
            else:
                fn(payload)
            return True
        except Exception as exc:
            _broadcast({"type": "error", "text": f"runtime 渲染命令失败: {exc}"})
            return False
    return False


def _finite_bool(value: Any, default: Optional[bool] = None) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    return default


def _handle_takeover_mode_set(msg: Dict[str, Any]) -> None:
    raw_mode = msg.get("mode")
    if isinstance(raw_mode, bool) or not isinstance(raw_mode, int) or raw_mode not in (0, 1, 2):
        _broadcast({"type": "error", "text": "takeover_mode_set.mode must be 0, 1 or 2"})
        return
    split = _finite_float(msg.get("split_compare_x"), None) if "split_compare_x" in msg else None
    if split is not None:
        split = max(0.0, min(1.0, split))
    intz = _finite_bool(msg.get("intz_depth_capture", msg.get("intz_depth")), None)
    state: Dict[str, Any] = {"mode": raw_mode}
    if split is not None:
        state["split_compare_x"] = split
    if intz is not None:
        state["intz_depth_capture"] = intz
    _render_control_state["takeover"] = state
    results = [_call_runtime(("set_takeover_mode", "mmr_fx_set_takeover_mode", "set_render_takeover_mode"), raw_mode)]
    if split is not None:
        # ModernFxClient reserves 1.0 as the disabled sentinel. Preserve the
        # wire value in the acknowledgement while applying the nearest valid value.
        results.append(_call_runtime(("set_split_compare", "mmr_d3d9_set_split_compare"), min(split, 0.999999)))
    if intz is not None:
        results.append(_call_runtime(("set_depth_capture_enabled", "mmr_d3d9_hub_set_depth_capture_enabled"), intz))
    _broadcast({"type": "takeover_mode_ack", **state, "runtime": all(results)})


def _handle_v050_render_config_set(msg: Dict[str, Any]) -> None:
    raw = msg.get("config") if isinstance(msg.get("config"), dict) else msg
    if not isinstance(raw, dict):
        _broadcast({"type": "error", "text": "v050_render_config_set.config must be an object"})
        return
    raw = dict(raw)
    for alias, canonical in {
        "ssao_enabled": "ssao_enable", "water_enabled": "water_enhance_enable",
        "terrain_enabled": "terrain_2stage_enable", "fog_enabled": "height_fog_enable",
        "distortion_enabled": "distortion_enable",
    }.items():
        if alias in raw and canonical not in raw:
            raw[canonical] = raw[alias]
    previous = dict(_render_control_state.get("v050") or {})
    cfg: Dict[str, Any] = {"struct_size": 68, **previous}
    valid_update = False
    for key, (lo, hi) in _V050_FLOAT_RANGES.items():
        if key in raw:
            value = _finite_float(raw.get(key), None)
            if value is not None:
                cfg[key] = max(lo, min(hi, value))
                valid_update = True
    for key in _V050_BOOL_FIELDS:
        if key in raw:
            value = _finite_bool(raw.get(key), None)
            if value is not None:
                cfg[key] = int(value)
                valid_update = True
    if "bloom_levels" in raw and isinstance(raw.get("bloom_levels"), int) and not isinstance(raw.get("bloom_levels"), bool):
        cfg["bloom_levels"] = max(1, min(4, int(raw["bloom_levels"])))
        valid_update = True
    if "lut_preset" in raw and isinstance(raw.get("lut_preset"), int) and not isinstance(raw.get("lut_preset"), bool):
        cfg["lut_preset"] = max(0, min(5, int(raw["lut_preset"])))
        valid_update = True
    if not valid_update:
        _broadcast({"type": "error", "text": "v050_render_config_set has no valid fields"})
        return
    _render_control_state["v050"] = dict(cfg)
    runtime_ok = False
    try:
        mod = sys.modules.get("utils.modern_fx_client") or importlib.import_module("utils.modern_fx_client")
        builder = getattr(mod, "make_v050_render_config", None)
        if callable(builder):
            struct_cfg = builder(**{k: v for k, v in cfg.items() if k != "struct_size"})
            runtime_ok = _call_runtime(("set_v050_config", "mmr_fx_set_v050_config", "set_v050_render_config"), struct_cfg)
    except Exception:
        runtime_ok = False
    _broadcast({"type": "v050_render_config_ack", "config": dict(cfg), "runtime": bool(runtime_ok)})


def _handle_day_night_set(msg: Dict[str, Any]) -> None:
    enabled = _finite_bool(msg.get("enabled"), None)
    time_of_day = _finite_float(msg.get("time_of_day"), None)
    fog_density = _finite_float(msg.get("fog_density"), None)
    if enabled is None or time_of_day is None or fog_density is None:
        _broadcast({"type": "error", "text": "day_night_set 需要 enabled、time_of_day、fog_density"})
        return
    state = {
        "enabled": enabled,
        "time_of_day": max(0.0, min(24.0, time_of_day)),
        "fog_density": max(0.0, min(1.0, fog_density)),
    }
    _render_control_state["day_night"] = state
    runtime_state = dict(state)
    if runtime_state["time_of_day"] >= 24.0:
        runtime_state["time_of_day"] = 23.999
    runtime_ok = _call_runtime(("set_day_night", "mmr_fx_set_day_night", "apply_day_night"), runtime_state, spread=True)
    _broadcast({"type": "day_night_ack", **state, "runtime": bool(runtime_ok)})


def _handle_vfx_test_trigger(msg: Dict[str, Any]) -> None:
    preset = msg.get("preset") or msg.get("preset_name") or msg.get("name")
    if not isinstance(preset, str) or preset not in _VFX_TEST_PRESETS or len(preset) > 64:
        _broadcast({"type": "error", "text": "不支持的 vfx_test_trigger preset"})
        return
    _render_control_state["vfx_last_preset"] = preset
    if preset == "clear_all":
        ok = _call_runtime(("clear_all_vfx", "mmr_vfx_clear_all", "vfx_clear_all"), None)
    else:
        ok = _call_runtime(("trigger_vfx_test", "vfx_test_trigger", "mmr_vfx_test_trigger"), preset)
    _broadcast({"type": "vfx_test_ack", "preset": preset, "runtime": bool(ok)})



def _handle_render_vfx_command(msg: Dict[str, Any]) -> None:
    """Dispatch Studio's namespaced render/vfx protocol to project-base clients."""
    mtype = str(msg.get("type", "")).lower()
    payload = msg.get("payload") if isinstance(msg.get("payload"), dict) else msg
    if mtype.startswith("render.lut."):
        cfg = dict(payload)
        if "preset" in cfg and "lut_preset" not in cfg:
            cfg["lut_preset"] = cfg["preset"]
        _handle_v050_render_config_set({"config": cfg})
        return
    if mtype.startswith("render.lookdev."):
        params = payload.get("params") if isinstance(payload, dict) else None
        if isinstance(params, dict):
            _handle_render_param_set({"params": params})
        else:
            _handle_v050_render_config_set({"config": payload})
        return
    if mtype.startswith("render.preset."):
        params = payload.get("params") if isinstance(payload, dict) else None
        if isinstance(params, dict):
            _handle_render_param_set({"params": params})
        config = payload.get("config") if isinstance(payload, dict) else None
        if isinstance(config, dict):
            _handle_v050_render_config_set({"config": config})
        if not isinstance(params, dict) and not isinstance(config, dict):
            _broadcast({"type": f"{mtype}.ack", "runtime": False})
        return
    if mtype == "vfx.preview" or mtype == "vfx.test":
        _handle_vfx_test_trigger({"preset": payload.get("preset") or payload.get("name")})
        return
    if mtype in ("vfx.clear", "vfx.clear_all", "vfx.composer.clear_all"):
        ok = _call_runtime(("clear_all", "clear_all_vfx", "mmr_vfx_clear_all", "vfx_clear_all"), None)
        _broadcast({"type": f"{mtype}.ack", "runtime": bool(ok)})
        return
    if mtype.startswith("vfx.composer."):
        suffix = mtype[len("vfx.composer."):].replace(".", "_")
        candidates = (f"vfx_composer_{suffix}", f"composer_{suffix}", suffix)
        ok = _call_runtime(candidates, payload)
        _broadcast({"type": f"{mtype}.ack", "runtime": bool(ok)})
        return
    _broadcast({"type": f"{mtype}.ack", "runtime": False})

def register_render_param_handler(fn: Any) -> None:
    global _render_param_handler
    _render_param_handler = fn if callable(fn) else None


def register_profiler_provider(fn: Any) -> None:
    global _profiler_provider
    _profiler_provider = fn if callable(fn) else None


def _finite_float(val: Any, default: Optional[float] = None) -> Optional[float]:
    import math

    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return default
    try:
        f = float(val)
    except (TypeError, ValueError, OverflowError):
        return default
    return f if math.isfinite(f) else default


def _handle_render_param_set(msg: Dict[str, Any]) -> None:
    raw_params = msg.get("params")
    if isinstance(raw_params, dict):
        pairs = list(raw_params.items())[:MAX_BATCH_PARAMS]
    else:
        pairs = [(msg.get("key"), msg.get("value"))]
    for key, value in pairs:
        if not isinstance(key, str) or not key or len(key) > 64:
            continue
        fval = _finite_float(value)
        if fval is None:
            continue
        if key not in _render_params and len(_render_params) >= MAX_RENDER_PARAMS:
            continue
        try:
            if callable(_render_param_handler):
                _render_param_handler(key, fval)
            else:
                mmr = sys.modules.get("mmr_engine")
                fn = getattr(mmr, "set_render_param", None) if mmr else None
                if callable(fn):
                    fn(key, fval)
                else:
                    fx_mod = sys.modules.get("utils.modern_fx_client") or sys.modules.get("modern_fx_client")
                    if fx_mod is None:
                        try:
                            fx_mod = importlib.import_module("utils.modern_fx_client")
                        except Exception:
                            fx_mod = None
                    get_cli = getattr(fx_mod, "get_client", None) if fx_mod else None
                    if callable(get_cli):
                        get_cli().set_render_param(key, fval)
        except Exception as exc:
            _broadcast({"type": "error", "text": f"设置画质参数失败 ({key}): {exc}"})
            continue
        _render_params[key] = fval
        _broadcast({"type": "render_param_ack", "key": key, "value": fval, "ts_ms": int(time.time() * 1000)})


def emit_profiler_sample(force: bool = False) -> None:
    global _profiler_last_ms
    now = time.monotonic() * 1000
    if not _profiler_enabled or (not force and now - _profiler_last_ms < _profiler_interval_ms):
        return
    _profiler_last_ms = now
    raw_sample: Dict[str, Any] = {}
    try:
        if callable(_profiler_provider):
            res = _profiler_provider()
            if isinstance(res, dict):
                raw_sample = dict(res)
    except Exception:
        raw_sample = {}
    fields = ("va_mb", "vram_mb", "draw_calls", "frame_ms", "fps", "handles", "audio_voices")
    int_fields = {
        "draw_calls",
        "handles",
        "audio_voices",
        "fpu_drift_count",
        "render_mutation_violations",
        "va_guard_level",
        "arena_high2gb_count",
        "trim_exec_count",
        "evict_managed_count",
        "spatial_units",
        "spatial_projectiles",
        "replaced_shader_draws",
        "short_circuited_draws",
        "bloom_levels",
        "vfx_active_count",
        "auto_point_lights",
    }
    opt_num_fields = (
        "fpu_drift_count",
        "render_mutation_violations",
        "va_guard_level",
        "low_2gb_free_mb",
        "largest_low_free_mb",
        "va_vault_active_mb",
        "arena_high2gb_count",
        "arena_active_mb",
        "arena_peak_mb",
        "trim_exec_count",
        "gpu_pass_us_p50",
        "gpu_pass_us_p95",
        "evict_managed_count",
        "spatial_units",
        "spatial_projectiles",
        "spatial_ops_per_sec",
        "stream_bgm_kb",
        "split_compare_x",
        "ssao_strength",
        "bloom_radius",
        "cas_sharpness",
        "lut_strength",
        "vfx_active_count",
        "auto_point_lights",
    )
    opt_bool_fields = ("is_laa", "arena_installed", "hdr_rt_active", "depth_real", "distortion_active")
    opt_str_fields = ("gpu_vendor", "depth_format", "takeover_mode", "va_guard_level_name", "sync_checksum_hex")
    cleaned: Dict[str, Any] = {"type": "profiler_sample", "ts_ms": int(time.time() * 1000)}
    for k in fields:
        v = _finite_float(raw_sample.get(k, 0), 0.0)
        cleaned[k] = int(v) if k in int_fields and v is not None else (v if v is not None else 0.0)
    for k in opt_num_fields:
        if k in raw_sample:
            v = _finite_float(raw_sample.get(k), 0.0)
            cleaned[k] = int(v) if k in int_fields and v is not None else (v if v is not None else 0.0)
    for k in opt_bool_fields:
        if k in raw_sample:
            cleaned[k] = bool(raw_sample.get(k))
    for k in opt_str_fields:
        if k in raw_sample and raw_sample[k] is not None:
            cleaned[k] = str(raw_sample[k])[:32]
    _broadcast(cleaned)


def _detect_instance_role() -> str:
    """通过当前魔兽进程命令行识别多开身份（主机 / 加入端 / 单人）。"""
    cmdline = ""
    if sys.platform == "win32":
        try:
            k32 = ctypes.windll.kernel32
            k32.GetCommandLineW.restype = ctypes.c_wchar_p
            cmdline = str(k32.GetCommandLineW() or "").lower()
        except Exception:
            cmdline = ""
    if " -host" in cmdline:
        return "主机"
    if " -join" in cmdline:
        return "加入端"
    return "单人"


def _broadcast(payload: Dict[str, Any]) -> None:
    """非阻塞入队广播：由独立发送线程异步写出，防止 TCP 阻塞或序列化异常拖死魔兽主线程。"""
    try:
        raw = (json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8", errors="replace")
    except (TypeError, ValueError, OverflowError):
        return
    with _send_cond:
        _send_queue.append(raw)  # deque(maxlen=MAX_SEND_QUEUE) 自动丢弃最旧日志保活
        _send_cond.notify()


def _sender_loop() -> None:
    while not _stop_event.is_set():
        batch: List[bytes] = []
        with _send_cond:
            if not _send_queue and not _stop_event.is_set():
                _send_cond.wait(timeout=0.2)
            while _send_queue:
                batch.append(_send_queue.popleft())
        if not batch:
            continue
        blob = b"".join(batch)
        with _clients_lock:
            targets = list(_clients)
        if not targets:
            continue
        dead: List[socket.socket] = []
        for sock in targets:
            try:
                sock.settimeout(0.5)
                sock.sendall(blob)
            except Exception:
                dead.append(sock)
        if dead:
            with _clients_lock:
                for sock in dead:
                    if sock in _clients:
                        _clients.remove(sock)
                    try:
                        sock.close()
                    except Exception:
                        pass


class _TeeStream(io.TextIOBase):
    """同时输出到原控制台并实时镜像推送到已连接的 PY作图小助手。"""

    def __init__(self, orig: Any, stream_name: str) -> None:
        self._orig = orig
        self._stream_name = stream_name
        self._buf = ""

    def write(self, s: str) -> int:
        if not s:
            return 0
        try:
            if self._orig is not None:
                self._orig.write(s)
                self._orig.flush()
        except Exception:
            pass
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            _broadcast({"type": "log", "stream": self._stream_name, "text": line})
        return len(s)

    def flush(self) -> None:
        try:
            if self._orig is not None:
                self._orig.flush()
        except Exception:
            pass
        if self._buf:
            _broadcast({"type": "log", "stream": self._stream_name, "text": self._buf})
            self._buf = ""


def _handle_client(conn: socket.socket) -> None:
    with _clients_lock:
        _clients.append(conn)
    _broadcast(
        {
            "type": "hello",
            "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            "pid": os.getpid(),
            "port": _bound_port,
            "role": _instance_role,
        }
    )
    buf = bytearray()
    conn.settimeout(0.5)
    try:
        while not _stop_event.is_set():
            try:
                chunk = conn.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > MAX_LINE_BYTES and b"\n" not in buf:
                break
            while b"\n" in buf:
                idx = buf.index(10)
                raw_line = bytes(buf[:idx])
                del buf[: idx + 1]
                if len(raw_line) > MAX_LINE_BYTES:
                    continue
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                    if isinstance(msg, dict):
                        try:
                            _cmd_queue.put_nowait(msg)
                        except queue.Full:
                            pass
                except Exception as exc:
                    _broadcast({"type": "error", "text": f"指令 JSON 解析失败: {exc}"})
    except Exception:
        pass
    finally:
        with _clients_lock:
            if conn in _clients:
                _clients.remove(conn)
        try:
            conn.close()
        except Exception:
            pass


def _server_loop(host: str, port: int) -> None:
    global _bound_port, _instance_role, _server_sock
    _instance_role = _detect_instance_role()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif sys.platform != "win32":
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((host, port))
        srv.listen(4)
        srv.settimeout(0.25)
    except OSError as exc:
        try:
            srv.close()
        except Exception:
            pass
        print(f"[StudioBridge] 监听 {host}:{port} 失败（已有实例占用）: {exc}")
        return
    _server_sock = srv
    _bound_port = port
    print(f"[StudioBridge] 实时调试桥已就绪 [{_instance_role} PID={os.getpid()}] ({host}:{_bound_port})，可在 PY作图小助手 中直连。")
    try:
        while not _stop_event.is_set():
            try:
                conn, _addr = srv.accept()
                threading.Thread(target=_handle_client, args=(conn,), daemon=True).start()
            except socket.timeout:
                continue
            except OSError:
                break
            except Exception:
                break
    finally:
        try:
            srv.close()
        except Exception:
            pass
        if _server_sock is srv:
            _server_sock = None


def start(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, repl_globals: Optional[Dict[str, Any]] = None) -> bool:
    """启动调试桥监听线程与 stdout/stderr 实时镜像（多开加入端 -join 自动跳过）。"""
    global _started, _instance_role, _orig_stdout, _orig_stderr, _server_thread, _sender_thread
    if _started:
        return True
    _instance_role = _detect_instance_role()
    if _instance_role == "加入端":
        print("[StudioBridge] 加入端 (-join) 自动跳过调试桥监听（仅主机开启 15679）。")
        return False
    _stop_event.clear()
    _started = True
    if repl_globals is not None:
        _repl_globals.update(repl_globals)

    if not isinstance(sys.stdout, _TeeStream):
        _orig_stdout = sys.stdout
        sys.stdout = _TeeStream(_orig_stdout, "stdout")  # type: ignore[assignment]
    if not isinstance(sys.stderr, _TeeStream):
        _orig_stderr = sys.stderr
        sys.stderr = _TeeStream(_orig_stderr, "stderr")  # type: ignore[assignment]

    _sender_thread = threading.Thread(target=_sender_loop, daemon=True)
    _sender_thread.start()
    _server_thread = threading.Thread(target=_server_loop, args=(host, port), daemon=True)
    _server_thread.start()
    return True


def shutdown() -> None:
    """优雅停服：释放 15679 端口、断开客户端、恢复 stdout/stderr 并清空跨局残留状态。"""
    global _started, _server_sock, _server_thread, _sender_thread, _orig_stdout, _orig_stderr, _render_param_handler, _profiler_provider, _profiler_enabled, _profiler_interval_ms, _profiler_last_ms, _render_control_state
    _stop_event.set()
    with _send_cond:
        _send_queue.clear()
        _send_cond.notify_all()
    srv = _server_sock
    _server_sock = None
    if srv is not None:
        try:
            srv.close()
        except Exception:
            pass
    with _clients_lock:
        for sock in list(_clients):
            try:
                sock.close()
            except Exception:
                pass
        _clients.clear()
    if _server_thread is not None and _server_thread.is_alive():
        _server_thread.join(timeout=0.6)
    if _sender_thread is not None and _sender_thread.is_alive():
        _sender_thread.join(timeout=0.6)
    _server_thread = None
    _sender_thread = None
    if isinstance(sys.stdout, _TeeStream) and _orig_stdout is not None:
        sys.stdout = _orig_stdout
    if isinstance(sys.stderr, _TeeStream) and _orig_stderr is not None:
        sys.stderr = _orig_stderr
    _orig_stdout = None
    _orig_stderr = None
    while True:
        try:
            _cmd_queue.get_nowait()
        except queue.Empty:
            break
    _repl_globals.clear()
    _render_params.clear()
    _render_control_state.clear()
    _render_param_handler = None
    _profiler_provider = None
    _profiler_enabled = True
    _profiler_interval_ms = 150
    _profiler_last_ms = 0.0
    _started = False


def _list_project_modules() -> List[str]:
    prefixes = ("trigger", "core", "combat", "ui", "data", "utils", "war3", "async_engine")
    mods = [
        name
        for name, mod in sys.modules.items()
        if mod is not None and (name in prefixes or any(name.startswith(p + ".") for p in prefixes))
    ]
    return sorted(mods)


def _exec_in_main_thread(code_str: str) -> None:
    code_str = code_str.strip()
    if not code_str:
        return
    # 确保常用模块在 REPL 命名空间中开箱可用
    if "cj" not in _repl_globals:
        try:
            from jass import common as cj, japi

            _repl_globals["cj"] = cj
            _repl_globals["japi"] = japi
        except Exception:
            pass
    try:
        try:
            compiled = compile(code_str, "<studio-repl>", "eval")
            val = eval(compiled, _repl_globals)
            _broadcast({"type": "result", "text": repr(val) if val is not None else "OK"})
        except SyntaxError:
            compiled = compile(code_str, "<studio-repl>", "exec")
            exec(compiled, _repl_globals)
            _broadcast({"type": "result", "text": "OK"})
    except Exception:
        _broadcast({"type": "error", "text": traceback.format_exc()})


_SKIP_CLASS_ATTRS = frozenset(
    {
        "__dict__",
        "__weakref__",
        "__module__",
        "__qualname__",
        "__slots__",
        "__mro__",
        "__bases__",
        "__base__",
        "__class__",
        "__subclasses__",
    }
)


def _rebind_super_cells(func: Any, new_cls: type, old_cls: type) -> None:
    """修正新方法闭包中无参 super() 引用的 __class__ cell，使其指向 old_cls。"""
    closure = getattr(func, "__closure__", None)
    if not closure:
        return
    for cell in closure:
        try:
            if cell.cell_contents is new_cls:
                cell.cell_contents = old_cls
        except ValueError:
            pass


def _is_callable_descriptor(val: Any) -> bool:
    return isinstance(val, (types.FunctionType, classmethod, staticmethod, property))


def _patch_class_inplace(old_cls: type, new_cls: type) -> None:
    """将 new_cls 的方法与描述符原地补丁到 old_cls，保留旧类身份以兼容所有子类与存活实例。"""
    # 1. 写入/更新新类的方法与属性（保留旧类上可能存在的运行期静态容器，如 _all_widgets）
    for attr, val in new_cls.__dict__.items():
        if attr in _SKIP_CLASS_ATTRS:
            continue
        if isinstance(val, types.FunctionType):
            _rebind_super_cells(val, new_cls, old_cls)
        elif isinstance(val, (classmethod, staticmethod)):
            _rebind_super_cells(val.__func__, new_cls, old_cls)
        elif isinstance(val, property):
            for fn in (val.fget, val.fset, val.fdel):
                if fn is not None:
                    _rebind_super_cells(fn, new_cls, old_cls)
        else:
            # 若旧类已有可变运行期容器（dict/list/set）且新类是同类空容器，保留旧容器避免丢失存活对象表
            if attr in old_cls.__dict__:
                old_val = old_cls.__dict__[attr]
                if isinstance(old_val, (dict, list, set)) and type(old_val) is type(val) and len(val) == 0:
                    continue
        try:
            setattr(old_cls, attr, val)
        except (AttributeError, TypeError):
            pass

    # 2. 清理新类中已删除的方法/描述符（不动数据字段）
    for attr in list(old_cls.__dict__.keys()):
        if attr in _SKIP_CLASS_ATTRS or attr in new_cls.__dict__:
            continue
        if _is_callable_descriptor(old_cls.__dict__[attr]):
            try:
                delattr(old_cls, attr)
            except (AttributeError, TypeError):
                pass


def _patch_func_inplace(old_fn: types.FunctionType, new_fn: types.FunctionType) -> bool:
    """原地更新顶层函数的字节码与默认参数，使外部已持有的函数引用立即生效。"""
    old_c = old_fn.__closure__ or ()
    new_c = new_fn.__closure__ or ()
    if len(old_c) != len(new_c):
        return False
    try:
        old_fn.__code__ = new_fn.__code__
        old_fn.__defaults__ = new_fn.__defaults__
        old_fn.__kwdefaults__ = new_fn.__kwdefaults__
        old_fn.__doc__ = new_fn.__doc__
        old_fn.__annotations__ = new_fn.__annotations__
        return True
    except Exception:
        return False


def hot_reload_module(mod_name: str) -> Tuple[Any, int, int]:
    """
    智能热重载模块（支持父类/子类/已有实例方法原地热更新 + 保留静态注册表 + on_hot_reload 钩子）。
    返回: (module, patched_class_count, patched_func_count)
    """
    mod = sys.modules.get(mod_name)
    if mod is None:
        return importlib.import_module(mod_name), 0, 0

    # 重载前快照本模块定义的类与顶层函数
    old_classes: Dict[str, type] = {}
    old_funcs: Dict[str, types.FunctionType] = {}
    for name, obj in list(mod.__dict__.items()):
        if getattr(obj, "__module__", None) != mod_name:
            continue
        if isinstance(obj, type) and not hasattr(obj, "__members__"):
            old_classes[name] = obj
        elif isinstance(obj, types.FunctionType):
            old_funcs[name] = obj

    # 清理同名 .pyc 缓存，避免 Windows 秒级 mtime 精度导致 1 秒内等长修改命中旧字节码
    src_file = getattr(mod, "__file__", None)
    if src_file and src_file.endswith(".py"):
        try:
            pyc = importlib.util.cache_from_source(src_file)
            if os.path.exists(pyc):
                os.remove(pyc)
        except Exception:
            pass
    importlib.invalidate_caches()

    mod = importlib.reload(mod)

    patched_cls = 0
    for name, old_cls in old_classes.items():
        new_cls = mod.__dict__.get(name)
        if isinstance(new_cls, type) and new_cls is not old_cls:
            _patch_class_inplace(old_cls, new_cls)
            setattr(mod, name, old_cls)
            patched_cls += 1

    patched_fn = 0
    for name, old_fn in old_funcs.items():
        new_fn = mod.__dict__.get(name)
        if isinstance(new_fn, types.FunctionType) and new_fn is not old_fn:
            if _patch_func_inplace(old_fn, new_fn):
                setattr(mod, name, old_fn)
                patched_fn += 1

    # 优先刷新 data 缓存（若重载 data 模块）
    if hasattr(mod, "clear_cache") and callable(mod.clear_cache):
        mod.clear_cache()

    # 可选模块级热重载钩子（如 UI 面板重建排版）
    hook = getattr(mod, "on_hot_reload", None)
    if callable(hook):
        hook()

    return mod, patched_cls, patched_fn


def _reload_module_in_main_thread(mod_name: str) -> None:
    mod_name = (mod_name or "").strip()
    if not mod_name:
        _broadcast({"type": "error", "text": "请指定要热重载的模块名（例如 trigger.初始化 或 data）。"})
        return
    try:
        _mod, n_cls, n_fn = hot_reload_module(mod_name)
        detail = f" (原地更新 {n_cls} 个类, {n_fn} 个函数)" if (n_cls or n_fn) else ""
        _broadcast({"type": "result", "text": f"热重载成功: {mod_name}{detail}"})
    except Exception:
        _broadcast({"type": "error", "text": f"热重载 {mod_name} 失败:\n{traceback.format_exc()}"})


def _handle_ui_live_update(msg: Dict[str, Any]) -> None:
    """15679 局内 UI 实时联调：将设计器传来的 .ui.json 文档即时渲染到常驻 mmr_engine.dll (mmr_w3ui)，并开启点击回显。"""
    try:
        from ui.u16_layout_loader import apply_live_preview, set_live_event_echo

        set_live_event_echo(lambda ev: _broadcast({"type": "ui_live_event", "action": str(ev)}))
        layout_id = str(msg.get("layout_id") or "")
        doc = msg.get("doc")
        if not isinstance(doc, dict):
            _broadcast({"type": "error", "text": "ui_live_update 缺少有效的 doc 对象"})
            return
        data = msg.get("data") if isinstance(msg.get("data"), dict) else None
        count = apply_live_preview(layout_id, doc, data=data)
        _broadcast({"type": "ui_live_ack", "layout_id": layout_id or str(doc.get("id") or ""), "windows": count})
    except Exception:
        _broadcast({"type": "error", "text": f"UI 实时联调更新失败:\n{traceback.format_exc()}"})


def _handle_ui_live_remove(msg: Dict[str, Any]) -> None:
    """清除 15679 局内 UI 实时联调预览层。"""
    try:
        from ui.u16_layout_loader import remove_live_preview

        layout_id = str(msg.get("layout_id") or "")
        removed = remove_live_preview(layout_id)
        _broadcast({"type": "ui_live_removed", "layout_id": layout_id, "removed": removed})
    except Exception:
        _broadcast({"type": "error", "text": f"清除 UI 实时预览失败:\n{traceback.format_exc()}"})


def _handle_ui_pull_game_data() -> None:
    """15679 双向联调：抓取当前运行中魔兽的本地玩家金木与主力英雄实时数据回传至设计器。"""
    snapshot: Dict[str, Any] = {}
    try:
        from core.m10_player import Player

        p = Player.local() if hasattr(Player, "local") else Player(0)
        pid = int(getattr(p, "id", 0))
        snapshot["gold"] = int(getattr(p, "gold", 0))
        snapshot["lumber"] = int(getattr(p, "lumber", 0))
        # 查找本地玩家第一个存活英雄（同时兼容 ObjectManager.all_of(Unit) 与 get_all_units()）
        from core.m04_object_manager import ObjectManager

        units: List[Any] = []
        if hasattr(ObjectManager, "all_of"):
            unit_cls: Any = None
            try:
                from core.m12_unit import Unit as unit_cls  # type: ignore[no-redef]
            except Exception:
                try:
                    from core import Unit as unit_cls  # type: ignore[no-redef]
                except Exception:
                    unit_cls = None
            if unit_cls is not None:
                units = list(ObjectManager.all_of(unit_cls))
        if not units and hasattr(ObjectManager, "get_all_units"):
            units = list(ObjectManager.get_all_units())

        def _owner_id(u: Any) -> int:
            oid = getattr(u, "owner_id", None)
            if oid is not None:
                return int(oid)
            ow = getattr(u, "owner", None)
            return int(getattr(ow, "id", -1)) if ow is not None else -1

        heroes = [
            u for u in units
            if _owner_id(u) == pid and getattr(u, "is_hero", False) and not getattr(u, "is_destroyed", False)
        ]
        if heroes:
            h = heroes[0]
            hp = max(0.0, float(getattr(h, "life", 0.0)))
            mhp = max(1.0, float(getattr(h, "max_life", 1.0)))
            mp = max(0.0, float(getattr(h, "mana", 0.0)))
            mmp = max(1.0, float(getattr(h, "max_mana", 1.0)))
            snapshot["hero_name"] = str(getattr(h, "name", "") or "英雄")
            snapshot["hero_lv"] = int(getattr(h, "level", 1) or 1)
            snapshot["hero_hp"] = int(round(hp))
            snapshot["hero_max_hp"] = int(round(mhp))
            snapshot["hp_ratio"] = round(hp / mhp, 3)
            snapshot["hero_mp"] = int(round(mp))
            snapshot["hero_max_mp"] = int(round(mmp))
            snapshot["mp_ratio"] = round(mp / mmp, 3)
            snapshot["is_alive"] = hp > 0.0
    except Exception:
        pass
    _broadcast({"type": "ui_game_data", "data": snapshot})


def _module_name(name):
    return (isinstance(name, str) and 1 <= len(name) <= 256
            and all(part.isidentifier() and not keyword.iskeyword(part) for part in name.split(".")))


def _reload_request(modules, call_hook):
    return (type(call_hook) is bool and isinstance(modules, list)
            and 1 <= len(modules) <= 64 and all(map(_module_name, modules)))


def _number(value):
    return type(value) in (float, int) and -3.4028235e38 <= value <= 3.4028235e38


def _nonnegative(value):
    return _number(value) and value >= 0


def _positive(value):
    return _number(value) and value > 0


def _unit(value):
    return _number(value) and 0 <= value <= 1


def _vec(size, check=_number):
    return lambda v: isinstance(v, list) and len(v) == size and all(map(check, v))


def _mode(value):
    return type(value) is int and 0 <= value <= 2


def _layer(value):
    return type(value) is int and 0 <= value <= 3


def _boolean(value):
    return type(value) is bool


def _text(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable() and bool(value.strip())


def _records(schema):
    def valid(rows):
        return (isinstance(rows, list) and 1 <= len(rows) <= 4096
                and all(isinstance(row, dict) and row.keys() == schema.keys()
                        and all(check(row[k]) for k, check in schema.items()) for row in rows))
    return valid


# Shared wire schema, kept local because the runtime template ships independently.
_P6 = {
    "set_p6_config": {
        "render_scale": lambda v: _number(v) and .65 <= v <= 1,
        "fsr_enabled": _boolean, "refract_shells": _boolean, "gpu_movers": _boolean,
        "camera_impulses": _boolean, "clear_p6_override": _boolean,
    },
    "camera_impulse": dict(dir=_vec(3), amplitude=_nonnegative, frequency=_nonnegative,
                           decay_sec=_positive, roll_amp=_number),
    "visual_time_dilation": dict(scale=lambda v: _number(v) and .05 <= v <= 1, duration_sec=_positive),
    "post_pulse": dict(chromatic_aberration=_unit, radial_blur=_unit, flash_rgb=_vec(3, _nonnegative),
                       flash_alpha=_unit, decay_sec=_positive),
    "upsert_refract_shells": dict(shells=_records({
        "id": lambda v: _text(v, 256) or (type(v) is int and 0 <= v <= 0xffffffff),
        "pos": _vec(3), "scale": _vec(3, _positive), "shape": _mode,
        "base_tint": _vec(4, _nonnegative), "rim_color": _vec(3, _nonnegative),
        "fresnel_power": _nonnegative, "ior_strength": _nonnegative, "pattern_mode": _mode,
        "pulse_origin": _vec(3), "pulse_phase": _number,
    })),
    "clear_refract_shells": {},
    "spawn_gpu_movers": dict(items=_records(dict(
        pos=_vec(3), vel=_vec(3), accel=_vec(3), duration=_positive, radius=_positive,
        stretch=_nonnegative, head_rgb=_vec(3, _nonnegative), tail_rgb=_vec(3, _nonnegative),
        glow=_nonnegative, shape=_mode))),
    "clear_gpu_movers": {},
    "audio_layer_play": dict(layer_id=_layer, path=lambda v: _text(v, 4096), loop=_boolean, init_gain=_unit),
    "audio_layer_fade": dict(layer_id=_layer, target_gain=_unit, fade_sec=_nonnegative),
    "audio_layer_stop": dict(layer_id=_layer, fade_sec=_nonnegative),
}


def _valid_p6(cmd):
    op = cmd["op"]
    schema = _P6[op]
    if len(cmd) > len(schema) + 1:
        return False
    keys = cmd.keys() - {"op"}
    if op == "set_p6_config":
        if not keys or not keys <= schema.keys():
            return False
    elif keys != schema.keys():
        return False
    return all(schema[k](cmd[k]) for k in keys)


def _handle_hot_reload_modules(msg):
    started = time.perf_counter()
    modules = msg.get("modules")
    call_hook = msg.get("call_hook", True)
    reloaded, skipped, errors = [], [], []
    if not _reload_request(modules, call_hook):
        errors.append(dict(module="", stage="validation", error="Invalid modules or call_hook"))
        modules = []

    for name in modules:
        mod = sys.modules.get(name)
        if not isinstance(mod, types.ModuleType):
            skipped.append(dict(module=name, reason="not_loaded"))
            continue
        stage = "syntax"
        snapshot = None
        try:
            path = getattr(mod, "__file__", None)
            if path and os.fsdecode(path).lower().endswith(".py") and os.path.isfile(path):
                with tokenize.open(path) as source:
                    ast.parse(source.read(), filename=os.fsdecode(path))
            stage = "reload"
            namespace = vars(mod)
            snapshot = namespace.copy()
            current = importlib.reload(mod)
            reloaded.append(name)
            stage = "hook"
            if call_hook:
                hook = getattr(current, "on_hot_reload", None)
                if callable(hook):
                    hook()
        except BaseException as exc:
            # Even SystemExit from user code must not terminate the host loop.
            if stage == "reload" and snapshot is not None:
                sys.modules[name] = mod
                namespace.clear()
                namespace.update(snapshot)
            elif stage == "hook":
                sys.modules[name] = mod
            try:
                detail = str(exc)
            except BaseException:
                detail = type(exc).__name__
            errors.append(dict(module=name, stage=stage,
                               error=detail[:1024].encode("utf-8", "replace").decode("utf-8")))

    _broadcast(dict(type="hot_reload_ack", ok=not errors, reloaded=reloaded,
                    skipped=skipped, errors=errors,
                    elapsed_ms=round((time.perf_counter() - started) * 1000, 3)))


def _handle_re_exec_json(msg: Dict[str, Any]) -> None:
    """透传白名单内的 RenderEngine exec_json 指令（手工草地热推 / P1-P4 环境开关等）。"""
    req_id = msg.get("req_id")
    ack: Dict[str, Any] = {"type": "re_exec_json_ack", "ok": False, "error": ""}
    if req_id is not None:
        ack["req_id"] = req_id
    try:
        cmd = msg.get("cmd")
        if not isinstance(cmd, dict) or not isinstance(cmd.get("op"), str) or not cmd["op"].strip():
            raise ValueError("re_exec_json requires dict cmd with non-empty op")
        op = cmd["op"].strip()
        allowed_ops = {
            *_P6,
            "set_p1_config", "set_p3_config", "set_p4_config",
            "set_p5_config", "spawn_floating_texts", "clear_floating_texts",
            "spawn_distortion_wave", "clear_distortions",
            "set_unit_visual_fx", "clear_unit_visual_fx",
            "sample_surface_material", "audio_reverb_set",
            "upsert_depth_decal", "remove_depth_decal", "clear_depth_decals",
            "set_grass_patches", "clear_grass_patches",
            "set_gpu_particle_emitter", "spawn_gpu_particles", "clear_gpu_particles",
            "sequencer_load", "sequencer_play", "sequencer_pause",
            "sequencer_seek", "sequencer_stop", "sequencer_status",
            "camera_sync_set", "camera_sync_get",
        }
        if op not in allowed_ops:
            raise ValueError(f"unsupported re_exec_json op: {op}")
        if op in _P6 and (cmd["op"] != op or not _valid_p6(cmd)):
            raise ValueError("Invalid P6 command")
        from utils import mmr_render as _re_mod

        ack["op"] = op
        ack["result"] = _re_mod.RenderEngine.exec_json(cmd)
        ack["ok"] = True
    except Exception as exc:
        ack["error"] = str(exc) or type(exc).__name__
    _broadcast(ack)


def _handle_ui_pull_live_scene() -> None:
    """15679 双向联调：抓取当前魔兽 imgui_overlay._windows 全部实时窗口回传至设计器。"""
    try:
        from ui.u14_imgui_bridge import imgui_overlay

        raw_wins = getattr(imgui_overlay, "_windows", {})
        if not isinstance(raw_wins, dict):
            raw_wins = {}
        safe_wins = json.loads(json.dumps(raw_wins, ensure_ascii=False, default=str))
        _broadcast({"type": "ui_live_scene", "windows": safe_wins, "count": len(safe_wins)})
    except Exception:
        _broadcast({"type": "error", "text": f"抓取局内 ImGui 场景失败:\n{traceback.format_exc()}"})


def poll(max_per_tick: int = 8) -> None:
    """在魔兽主线程 Tick 中调用，按同类键合并高频更新并按单帧耗时预算消费指令。"""
    global _POLLING
    if _POLLING:
        return
    with _clients_lock:
        if not _clients and _cmd_queue.empty():
            return
    _POLLING = True
    try:
        emit_profiler_sample()
        if _cmd_queue.empty():
            return
        # 先抽取并按同类键合并高频覆写指令（last-write-wins），防止高频拖拽积压阻塞
        pending: List[Dict[str, Any]] = []
        coalesce_idx: Dict[Tuple[str, str], int] = {}
        drain_limit = max(32, max_per_tick * 8)
        for _ in range(drain_limit):
            try:
                msg = _cmd_queue.get_nowait()
            except queue.Empty:
                break
            mtype = str(msg.get("type", ""))
            if mtype == "ui_live_update":
                ckey = (mtype, str(msg.get("win_id") or msg.get("layout_id") or msg.get("preset_id") or ""))
                if ckey in coalesce_idx:
                    pending[coalesce_idx[ckey]] = msg
                    continue
                coalesce_idx[ckey] = len(pending)
            elif mtype in ("render_param_set", "render_param_set_batch", "render_params_batch"):
                raw_params = msg.get("params")
                if isinstance(raw_params, dict):
                    ckey = ("render_param_set_batch", "__batch__")
                    if ckey in coalesce_idx:
                        prev = pending[coalesce_idx[ckey]].get("params")
                        if isinstance(prev, dict):
                            for pk, pv in list(raw_params.items())[:MAX_BATCH_PARAMS]:
                                if isinstance(pk, str) and (pk in prev or len(prev) < MAX_BATCH_PARAMS):
                                    prev[pk] = pv
                            continue
                    else:
                        msg = {"type": "render_param_set_batch", "params": dict(list(raw_params.items())[:MAX_BATCH_PARAMS])}
                        coalesce_idx[ckey] = len(pending)
                else:
                    kraw = msg.get("key")
                    ckey = ("render_param_set", kraw if isinstance(kraw, str) else "__invalid__")
                    if ckey in coalesce_idx:
                        pending[coalesce_idx[ckey]] = msg
                        continue
                    coalesce_idx[ckey] = len(pending)
            elif mtype in ("takeover_mode_set", "v050_render_config_set", "day_night_set"):
                ckey = (mtype, "__control__")
                if ckey in coalesce_idx:
                    pending[coalesce_idx[ckey]] = msg
                    continue
                coalesce_idx[ckey] = len(pending)
            pending.append(msg)

        t0 = time.perf_counter()
        executed = 0
        for idx, msg in enumerate(pending):
            if executed >= max_per_tick or (executed > 0 and (time.perf_counter() - t0) > 0.004):
                for rest in pending[idx:]:
                    try:
                        _cmd_queue.put_nowait(rest)
                    except queue.Full:
                        break
                break
            executed += 1
            mtype = msg.get("type", "")
            if mtype == "ping":
                _broadcast({"type": "pong"})
            elif mtype == "exec":
                _exec_in_main_thread(str(msg.get("code", "")))
            elif mtype == "reload":
                _reload_module_in_main_thread(str(msg.get("module", "")))
            elif mtype == "hot_reload_modules":
                _handle_hot_reload_modules(msg)
            elif mtype == "list_modules":
                _broadcast({"type": "modules", "items": _list_project_modules()})
            elif mtype == "ui_live_update":
                _handle_ui_live_update(msg)
            elif mtype in ("render_param_set", "render_param_set_batch", "render_params_batch"):
                _handle_render_param_set(msg)
            elif mtype == "takeover_mode_set":
                _handle_takeover_mode_set(msg)
            elif mtype == "v050_render_config_set":
                _handle_v050_render_config_set(msg)
            elif mtype == "day_night_set":
                _handle_day_night_set(msg)
            elif mtype == "vfx_test_trigger":
                _handle_vfx_test_trigger(msg)
            elif isinstance(mtype, str) and (mtype.startswith("render.") or mtype.startswith("vfx.")):
                _handle_render_vfx_command(msg)
            elif mtype == "profiler_config":
                global _profiler_enabled, _profiler_interval_ms
                _profiler_enabled = bool(msg.get("enabled", True))
                req_f = _finite_float(msg.get("interval_ms", 150), 150.0)
                req_ms = int(req_f) if req_f is not None else 150
                _profiler_interval_ms = max(100, min(250, req_ms))
                if msg.get("enabled") is False:
                    continue
                emit_profiler_sample(force=True)
            elif mtype == "ui_live_remove":
                _handle_ui_live_remove(msg)
            elif mtype == "ui_pull_game_data":
                _handle_ui_pull_game_data()
            elif mtype == "re_exec_json":
                _handle_re_exec_json(msg)
            elif mtype == "ui_pull_live_scene":
                _handle_ui_pull_live_scene()
            else:
                _broadcast({"type": "error", "text": f"未知调试指令类型: {mtype}"})
    finally:
        _POLLING = False
