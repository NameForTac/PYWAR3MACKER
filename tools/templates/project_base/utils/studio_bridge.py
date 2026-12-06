"""魔兽3 Python 实时调试桥（供 PY作图小助手 实时调试终端直连，纯标准库零依赖）。

安全设计：
- 仅监听本机 127.0.0.1:15679，不暴露到局域网/公网；
- 后台线程仅负责收发 JSON 行消息，所有 Python 代码执行与模块热重载均在
  魔兽主线程 Tick 的 `poll()` 中执行，避免跨线程调用 JASS/JAPI 引发崩溃；
- 正式发布（一键发布）时会自动剔除本文件，线上地图零调试残留。
"""

from __future__ import annotations

import ctypes
import importlib
import io
import json
import os
import queue
import socket
import sys
import threading
import traceback
from typing import Any, Dict, List, Optional

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 15679
MAX_PORT_SCAN = 12

_cmd_queue: "queue.Queue[Dict[str, Any]]" = queue.Queue()
_clients_lock = threading.Lock()
_clients: List[socket.socket] = []
_started = False
_bound_port: int = DEFAULT_PORT
_instance_role: str = "单人"
_repl_globals: Dict[str, Any] = {}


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
    raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8", errors="replace")
    dead: List[socket.socket] = []
    with _clients_lock:
        for sock in _clients:
            try:
                sock.sendall(raw)
            except Exception:
                dead.append(sock)
        for sock in dead:
            try:
                _clients.remove(sock)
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
    buf = b""
    try:
        while True:
            chunk = conn.recv(4096)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                raw_line, buf = buf.split(b"\n", 1)
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                    if isinstance(msg, dict):
                        _cmd_queue.put(msg)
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
    global _bound_port, _instance_role
    _instance_role = _detect_instance_role()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif sys.platform != "win32":
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((host, port))
        srv.listen(4)
    except OSError as exc:
        try:
            srv.close()
        except Exception:
            pass
        print(f"[StudioBridge] 监听 {host}:{port} 失败（已有实例占用）: {exc}")
        return
    _bound_port = port
    print(f"[StudioBridge] 实时调试桥已就绪 [{_instance_role} PID={os.getpid()}] ({host}:{_bound_port})，可在 PY作图小助手 中直连。")
    while True:
        try:
            conn, _addr = srv.accept()
            threading.Thread(target=_handle_client, args=(conn,), daemon=True).start()
        except Exception:
            break


def start(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, repl_globals: Optional[Dict[str, Any]] = None) -> bool:
    """启动调试桥监听线程与 stdout/stderr 实时镜像（多开加入端 -join 自动跳过）。"""
    global _started, _instance_role
    if _started:
        return True
    _instance_role = _detect_instance_role()
    if _instance_role == "加入端":
        print("[StudioBridge] 加入端 (-join) 自动跳过调试桥监听（仅主机开启 15679）。")
        return False
    _started = True
    if repl_globals is not None:
        _repl_globals.update(repl_globals)

    if not isinstance(sys.stdout, _TeeStream):
        sys.stdout = _TeeStream(sys.stdout, "stdout")  # type: ignore[assignment]
    if not isinstance(sys.stderr, _TeeStream):
        sys.stderr = _TeeStream(sys.stderr, "stderr")  # type: ignore[assignment]

    threading.Thread(target=_server_loop, args=(host, port), daemon=True).start()
    return True


def _list_project_modules() -> List[str]:
    prefixes = ("trigger", "core", "ac", "data", "utils", "war3", "async_engine")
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


def _reload_module_in_main_thread(mod_name: str) -> None:
    mod_name = (mod_name or "").strip()
    if not mod_name:
        _broadcast({"type": "error", "text": "请指定要热重载的模块名（例如 trigger.初始化 或 data）。"})
        return
    try:
        # 优先刷新 data 缓存（若重载 data 模块）
        if mod_name in sys.modules and sys.modules[mod_name] is not None:
            mod = importlib.reload(sys.modules[mod_name])
        else:
            mod = importlib.import_module(mod_name)
        if hasattr(mod, "clear_cache") and callable(mod.clear_cache):
            mod.clear_cache()
        _broadcast({"type": "result", "text": f"热重载成功: {mod_name}"})
    except Exception:
        _broadcast({"type": "error", "text": f"热重载 {mod_name} 失败:\n{traceback.format_exc()}"})


def poll(max_per_tick: int = 8) -> None:
    """在魔兽主线程 Tick 中调用，安全消费并执行待处理调试指令。"""
    if _cmd_queue.empty():
        return
    for _ in range(max_per_tick):
        try:
            msg = _cmd_queue.get_nowait()
        except queue.Empty:
            break
        mtype = msg.get("type", "")
        if mtype == "ping":
            _broadcast({"type": "pong"})
        elif mtype == "exec":
            _exec_in_main_thread(str(msg.get("code", "")))
        elif mtype == "reload":
            _reload_module_in_main_thread(str(msg.get("module", "")))
        elif mtype == "list_modules":
            _broadcast({"type": "modules", "items": _list_project_modules()})
        else:
            _broadcast({"type": "error", "text": f"未知调试指令类型: {mtype}"})
