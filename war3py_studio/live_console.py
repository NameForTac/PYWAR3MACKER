"""PY作图小助手 — 魔兽 Python 实时调试终端与模块热重载面板。"""

from __future__ import annotations

import json
import queue
import socket
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import scrolledtext, ttk
from typing import Any, Callable, Dict, List, Optional


def apply_window_icon(win: tk.Misc) -> None:
    """为任意 Tk / Toplevel 窗口统一应用猫娘 app.ico + app_icon.png 图标。"""
    meipass = getattr(sys, "_MEIPASS", None)
    base_dirs = [Path(meipass)] if meipass else []
    base_dirs.append(Path(__file__).resolve().parent.parent)

    for bdir in base_dirs:
        ico_cand = bdir / "app.ico"
        if ico_cand.is_file():
            try:
                win.iconbitmap(str(ico_cand))  # type: ignore[attr-defined]
            except Exception:
                pass
            break

    for bdir in base_dirs:
        png_cand = bdir / "app_icon.png"
        if png_cand.is_file():
            try:
                photo = tk.PhotoImage(file=str(png_cand))
                win._app_icon_photo = photo  # type: ignore[attr-defined]
                win.iconphoto(False, photo)  # type: ignore[attr-defined]
            except Exception:
                pass
            break

BG_DARK = "#181B22"
BG_CARD = "#222733"
BG_INPUT = "#14171E"
FG_TEXT = "#E6EAF2"
FG_MUTED = "#9AA4B8"
ACCENT_BLUE = "#3B82F6"
ACCENT_GREEN = "#10B981"
ACCENT_PURPLE = "#8B5CF6"
ACCENT_RED = "#EF4444"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 15679


class LiveConsoleWindow:
    """直连魔兽内置 studio_bridge (127.0.0.1:15679) 的实时调试终端窗口。"""

    def __init__(self, root: tk.Tk, on_parse_tables: Optional[Callable[[], None]] = None) -> None:
        self.root = root
        self.on_parse_tables = on_parse_tables
        self._sock: Optional[socket.socket] = None
        self._connected = False
        self._connecting = False
        self._closing = False
        self._msg_queue: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self._history: List[str] = []
        self._hist_idx = -1

        self.win = tk.Toplevel(root)
        self.win.title("实时调试终端 / 热重载面板 (127.0.0.1:15679)")
        self.win.geometry("860x620")
        self.win.minsize(720, 500)
        self.win.configure(bg=BG_DARK)
        self.win.protocol("WM_DELETE_WINDOW", self._on_close)
        apply_window_icon(self.win)

        self._build_ui()
        self._poll_queue()
        self._connect_async(silent=True)
        self._schedule_auto_reconnect()

    def _make_btn(
        self,
        parent: tk.Widget,
        text: str,
        cmd: Callable[[], None],
        bg: str = "#2E3648",
        fg: str = FG_TEXT,
        padx: int = 10,
        pady: int = 5,
    ) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=bg,
            fg=fg,
            activebackground=ACCENT_BLUE,
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            padx=padx,
            pady=pady,
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold" if bg != "#2E3648" else "normal"),
        )

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.win, padding=12)
        outer.pack(fill="both", expand=True)

        # ── 顶部连接栏 ──────────────────────────────────────────────────────
        top = ttk.Frame(outer, style="Card.TFrame", padding=(10, 8))
        top.pack(fill="x", pady=(0, 8))

        self.lbl_state = tk.Label(
            top,
            text="● 未连接魔兽",
            bg=BG_CARD,
            fg="#F87171",
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        self.lbl_state.pack(side="left", padx=(0, 12))

        ttk.Label(top, text="实例端口:", style="Card.TLabel").pack(side="left", padx=(0, 4))
        self.var_port = tk.StringVar(value=str(DEFAULT_PORT))
        self.combo_port = ttk.Combobox(
            top,
            textvariable=self.var_port,
            values=[str(DEFAULT_PORT)],
            width=8,
            style="Dark.TCombobox",
            font=("Consolas", 9),
        )
        self.combo_port.pack(side="left", padx=(0, 6), ipady=2)
        self.combo_port.bind("<<ComboboxSelected>>", lambda _e: self._connect_async(silent=False))

        self._make_btn(top, "扫描实例", self._on_scan_ports, padx=8, pady=5).pack(side="left", padx=(0, 6))
        self._make_btn(top, "连接 / 重连", lambda: self._connect_async(silent=False), bg=ACCENT_BLUE).pack(
            side="left", padx=(0, 6)
        )
        self._make_btn(top, "断开", self._on_manual_disconnect).pack(side="left", padx=(0, 10))
        self.var_auto_reconnect = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            top,
            text="自动重连 (1s)",
            variable=self.var_auto_reconnect,
            style="Card.TCheckbutton",
        ).pack(side="left")
        self._make_btn(top, "复制日志", self._copy_log).pack(side="right")
        self._make_btn(top, "清空日志", self._clear_log).pack(side="right", padx=(0, 6))

        # ── 快捷热重载栏 ────────────────────────────────────────────────────
        hot = ttk.Frame(outer, style="Card.TFrame", padding=(10, 8))
        hot.pack(fill="x", pady=(0, 8))

        ttk.Label(hot, text="模块热重载:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.var_mod = tk.StringVar(value="trigger.初始化")
        self.combo_mod = ttk.Combobox(
            hot,
            textvariable=self.var_mod,
            values=["trigger", "trigger.初始化", "data", "core", "combat", "ui", "game_ui", "tools"],
            style="Dark.TCombobox",
            width=26,
            font=("Consolas", 9),
        )
        self.combo_mod.pack(side="left", padx=(0, 6), ipady=2)

        self._make_btn(hot, "🔄 热重载模块", self._on_reload_module, bg=ACCENT_PURPLE).pack(side="left", padx=(0, 6))
        self._make_btn(hot, "刷新模块列表", self._on_list_modules).pack(side="left", padx=(0, 6))
        self._make_btn(hot, "重载配表 (data)", self._on_reload_data, bg=ACCENT_GREEN).pack(side="left", padx=(0, 6))
        self._make_btn(
            hot,
            "查运行状态",
            lambda: self._send_exec('import sys; print("Python:", sys.version.split()[0], "模块数:", len(sys.modules))'),
        ).pack(side="right")

        # ── 中部：实时日志输出区 ────────────────────────────────────────────
        log_frame = ttk.Frame(outer, style="Card.TFrame", padding=8)
        log_frame.pack(fill="both", expand=True, pady=(0, 8))

        self.log_text = scrolledtext.ScrolledText(
            log_frame,
            bg="#0F1218",
            fg=FG_TEXT,
            insertbackground="#FFFFFF",
            relief="flat",
            font=("Consolas", 9),
            state="disabled",
            wrap="word",
        )
        self.log_text.pack(fill="both", expand=True)
        self.log_text.tag_configure("stdout", foreground="#D1D5DB")
        self.log_text.tag_configure("stderr", foreground="#F87171")
        self.log_text.tag_configure("result", foreground="#34D399")
        self.log_text.tag_configure("cmd", foreground="#60A5FA")
        self.log_text.tag_configure("sys", foreground="#FBBF24")

        # ── 底部：Python 指令输入区 ─────────────────────────────────────────
        inp_card = ttk.Frame(outer, style="Card.TFrame", padding=8)
        inp_card.pack(fill="x")

        hint_bar = ttk.Frame(inp_card, style="Card.TFrame")
        hint_bar.pack(fill="x", pady=(0, 4))
        ttk.Label(
            hint_bar,
            text="实时 Python 指令（在魔兽主线程安全执行，内置 cj / japi；Ctrl+Enter 发送，↑/↓ 翻历史）:",
            style="Muted.TLabel",
        ).pack(side="left")

        inp_row = ttk.Frame(inp_card, style="Card.TFrame")
        inp_row.pack(fill="x")
        self.txt_code = tk.Text(
            inp_row,
            height=3,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground="#FFFFFF",
            relief="flat",
            font=("Consolas", 10),
            wrap="word",
        )
        self.txt_code.pack(side="left", fill="both", expand=True, padx=(0, 8))
        self.txt_code.bind("<Control-Return>", lambda _e: (self._on_send_input(), "break")[1])
        self.txt_code.bind("<Up>", self._on_hist_up)
        self.txt_code.bind("<Down>", self._on_hist_down)

        self._make_btn(inp_row, "▶ 发送执行\n(Ctrl+Enter)", self._on_send_input, bg=ACCENT_BLUE, padx=14, pady=10).pack(
            side="right", fill="y"
        )

        self._append("sys", "提示：启动魔兽进图后，本窗口会自动连接到 127.0.0.1:15679，可实时看日志、发指令、热重载模块。")

    def _append(self, tag: str, text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{ts}] {text}\n", tag)
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _copy_log(self) -> None:
        txt = self.log_text.get("1.0", "end").strip()
        if txt:
            self.win.clipboard_clear()
            self.win.clipboard_append(txt)
            self._append("sys", "已复制调试日志到剪贴板。")

    def _set_connected(self, ok: bool, detail: str = "") -> None:
        self._connected = ok
        if ok:
            self.lbl_state.configure(text=f"● 已连接魔兽 {detail}".strip(), fg="#34D399")
        else:
            self.lbl_state.configure(text="● 未连接魔兽", fg="#F87171")

    def _disconnect(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        self._set_connected(False)

    def _on_scan_ports(self) -> None:
        """后台扫描本机 15679~15690 所有在线魔兽调试桥实例，便于多开切换。"""
        def worker() -> None:
            found: List[str] = []
            for p in range(DEFAULT_PORT, DEFAULT_PORT + 12):
                try:
                    with socket.create_connection((DEFAULT_HOST, p), timeout=0.12):
                        found.append(str(p))
                except OSError:
                    continue
            self._msg_queue.put({"type": "_scan_result", "ports": found})

        threading.Thread(target=worker, daemon=True).start()

    def _on_manual_disconnect(self) -> None:
        self.var_auto_reconnect.set(False)
        self._disconnect()
        self._append("sys", "已手动断开连接（已暂停自动重连，如需恢复请勾选「自动重连」或点「连接 / 重连」）。")

    def _schedule_auto_reconnect(self) -> None:
        if self._closing:
            return
        if self.var_auto_reconnect.get() and not self._connected and not self._connecting:
            self._connect_async(silent=True)
        self.win.after(1000, self._schedule_auto_reconnect)

    def _connect_async(self, silent: bool = False) -> None:
        if self._connecting:
            return
        self._disconnect()
        self._connecting = True
        try:
            port = int(self.var_port.get().strip())
        except ValueError:
            port = DEFAULT_PORT

        def worker() -> None:
            try:
                s = socket.create_connection((DEFAULT_HOST, port), timeout=0.8)
                s.settimeout(None)
                self._sock = s
                self._connecting = False
                self._msg_queue.put({"type": "_connected"})
                buf = b""
                while not self._closing:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        raw_line, buf = buf.split(b"\n", 1)
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        try:
                            self._msg_queue.put(json.loads(line))
                        except Exception:
                            self._msg_queue.put({"type": "log", "stream": "stdout", "text": line})
            except Exception as exc:
                if not silent:
                    self._msg_queue.put({"type": "_connect_fail", "text": str(exc)})
            finally:
                self._connecting = False
                self._msg_queue.put({"type": "_disconnected"})

        threading.Thread(target=worker, daemon=True).start()

    def _send_json(self, payload: Dict[str, Any]) -> bool:
        if not self._connected or self._sock is None:
            self._append("stderr", "尚未连接到魔兽（请先启动魔兽进图，再点「连接 / 重连」）。")
            return False
        try:
            raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self._sock.sendall(raw)
            return True
        except Exception as exc:
            self._append("stderr", f"发送指令失败: {exc}")
            self._disconnect()
            return False

    def _send_exec(self, code: str) -> None:
        code = code.strip()
        if not code:
            return
        self._append("cmd", f">>> {code}")
        self._send_json({"type": "exec", "code": code})

    def _on_send_input(self) -> None:
        code = self.txt_code.get("1.0", "end").strip()
        if not code:
            return
        self._history.append(code)
        self._hist_idx = len(self._history)
        self.txt_code.delete("1.0", "end")
        self._send_exec(code)

    def _on_hist_up(self, _e=None):
        if not self._history or self.txt_code.index("insert").split(".")[0] != "1":
            return None
        self._hist_idx = max(0, self._hist_idx - 1)
        self.txt_code.delete("1.0", "end")
        self.txt_code.insert("1.0", self._history[self._hist_idx])
        return "break"

    def _on_hist_down(self, _e=None):
        if not self._history:
            return None
        if self._hist_idx < len(self._history) - 1:
            self._hist_idx += 1
            self.txt_code.delete("1.0", "end")
            self.txt_code.insert("1.0", self._history[self._hist_idx])
        else:
            self._hist_idx = len(self._history)
            self.txt_code.delete("1.0", "end")
        return "break"

    def _on_reload_module(self) -> None:
        mod = self.var_mod.get().strip()
        if not mod:
            return
        self._append("cmd", f"[热重载] {mod}")
        self._send_json({"type": "reload", "module": mod})

    def _on_reload_data(self) -> None:
        if self.on_parse_tables:
            self.on_parse_tables()
        self._append("cmd", "[热重载] data (重新读取配表 JSON)")
        self._send_json({"type": "reload", "module": "data"})

    def _on_list_modules(self) -> None:
        self._send_json({"type": "list_modules"})

    def _poll_queue(self) -> None:
        if self._closing:
            return
        try:
            while True:
                msg = self._msg_queue.get_nowait()
                mtype = msg.get("type", "")
                if mtype == "_connected":
                    self._set_connected(True)
                    self._append("sys", "已成功连接到魔兽 Python 实时调试桥！")
                    self._send_json({"type": "list_modules"})
                elif mtype == "_connect_fail":
                    self._set_connected(False)
                    self._append("sys", f"暂未连接到魔兽 ({msg.get('text', '')})；请先启动魔兽进图后点「连接 / 重连」。")
                elif mtype == "_disconnected":
                    if self._connected:
                        self._set_connected(False)
                        self._append("sys", "与魔兽调试桥的连接已断开。")
                elif mtype == "hello":
                    role = str(msg.get("role", "")).strip()
                    pid = msg.get("pid")
                    port = msg.get("port") or self.var_port.get().strip()
                    pyver = msg.get("python", "")
                    parts = [p for p in [role, f"PID={pid}" if pid else "", f":{port}" if port else "", f"Py{pyver}" if pyver else ""] if p]
                    detail = f"[{' '.join(parts)}]" if parts else ""
                    self._set_connected(True, detail)
                    self.win.title(f"实时调试终端 / 热重载面板 {detail} (127.0.0.1:{port})")
                elif mtype == "_scan_result":
                    ports = msg.get("ports", [])
                    if ports:
                        self.combo_port["values"] = ports
                        self._append("sys", f"扫描到 {len(ports)} 个在线魔兽调试实例端口: {', '.join(ports)}（可在左上角下拉切换）")
                    else:
                        self.combo_port["values"] = [str(DEFAULT_PORT)]
                        self._append("sys", "未扫描到在线的魔兽调试实例 (15679~15690)。")
                elif mtype == "log":
                    stream = msg.get("stream", "stdout")
                    self._append("stderr" if stream == "stderr" else "stdout", str(msg.get("text", "")))
                elif mtype == "result":
                    self._append("result", f"=> {msg.get('text', '')}")
                elif mtype == "error":
                    self._append("stderr", str(msg.get("text", "")))
                elif mtype == "modules":
                    items = msg.get("items", [])
                    if isinstance(items, list) and items:
                        self.combo_mod["values"] = items
                        self._append("sys", f"已同步 {len(items)} 个可热重载模块。")
        except queue.Empty:
            pass
        if not self._closing:
            self.win.after(60, self._poll_queue)

    def _on_close(self) -> None:
        self._closing = True
        self._disconnect()
        self.win.destroy()

    def focus(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
