"""War3Py Studio 桌面 GUI v1.1（纯标准库 tkinter + ttk，高 DPI 适配，深色主题）。"""

from __future__ import annotations

import ctypes
import queue
import socket
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Callable, Dict, List, Tuple

from . import __app_name__, __version__
from .checker import CheckItem, run_env_check, run_gg_check
from .config import StudioConfig, load_config, save_config, scan_project_maps
from .live_console import LiveConsoleWindow, apply_window_icon
from .map_meta_dialog import open_map_meta_dialog
from .update_dialog import open_update_dialog
from .path_sync import sync_all_paths
from .project_meta import ensure_project_zones, resolve_zone_dir
from .runner import (
    build_release,
    convert_map,
    init_new_project,
    kill_war3,
    launch_w3x_with_kkwe,
    open_folder,
    open_in_vscode,
    open_ydwe,
    open_ydwe_config,
    pack_venv_dll,
    run_parse_tables,
    run_sync_assets,
    smart_run_map,
    sync_map_meta,
    verify_pakcrate,
)

# ── 深色主题配色 ────────────────────────────────────────────────────────────
BG_DARK = "#181B22"
BG_CARD = "#222733"
BG_INPUT = "#14171E"
FG_TEXT = "#E6EAF2"
FG_MUTED = "#9AA4B8"
ACCENT_BLUE = "#3B82F6"
ACCENT_GREEN = "#10B981"
ACCENT_PURPLE = "#8B5CF6"
ACCENT_AMBER = "#F59E0B"
ACCENT_RED = "#EF4444"

LAMP_COLORS = {
    "OK": "#34D399",
    "WARN": "#FBBF24",
    "ERROR": "#F87171",
    "INIT": "#64748B",
}


def _enable_high_dpi() -> None:
    """开启 Windows 高 DPI 清晰渲染。"""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _hide_own_console_if_standalone() -> None:
    """在打包成 exe 且双击独立启动 GUI 时隐藏自带控制台黑框。"""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    try:
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        hwnd = kernel32.GetConsoleWindow()
        if not hwnd:
            return
        pid_buf = (ctypes.c_uint32 * 4)()
        count = kernel32.GetConsoleProcessList(pid_buf, 4)
        if count <= 1:
            user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


class War3PyStudioApp:
    """主窗口应用。"""

    def __init__(self, root: tk.Tk, cfg: StudioConfig | None = None) -> None:
        self.root = root
        self.cfg = cfg or load_config()
        self._log_queue: queue.Queue[Tuple[str, str]] = queue.Queue()
        self._log_records: List[Tuple[str, str, str]] = []  # (ts, level, msg)
        self._busy = False
        self._action_buttons: list[tk.Button] = []
        self._lamps: Dict[str, tk.Button] = {}
        self._live_console: LiveConsoleWindow | None = None
        self._bridge_was_online = False
        self._debugpy_was_online = False
        self._probe_in_flight = False
        self._save_timer_id: str | None = None
        self._suppress_autosave = True

        self._setup_window()
        self._init_vars()
        self._build_ui()
        self._bind_shortcuts()
        self._refresh_project_dropdowns()
        self._suppress_autosave = False
        self._poll_log_queue()

        self.log("INFO", f"{__app_name__} v{__version__} 已就绪（快捷键: F5 单人测试 / Shift+F5 多人测试 / Ctrl+L 清空日志）。")
        self.log("INFO", f"当前项目: {self.cfg.project_dir}")
        self.root.after(200, self._silent_health_refresh)
        self.root.after(1000, self._schedule_debug_probe)

    def _setup_window(self) -> None:
        self.root.title(f"{__app_name__} v{__version__} — 魔兽3 Python 作图工具箱")
        self.root.geometry("1080x790")
        self.root.minsize(940, 680)
        self.root.configure(bg=BG_DARK)

        if sys.platform == "win32":
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                    f"War3Py.PYZuoTuHelper.{__version__}"
                )
            except Exception:
                pass

        apply_window_icon(self.root)

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TNotebook", background=BG_DARK, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background="#262D3D",
            foreground=FG_MUTED,
            padding=(14, 6),
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", BG_CARD)],
            foreground=[("selected", "#FFFFFF")],
        )
        style.configure("TFrame", background=BG_DARK)
        style.configure("Card.TFrame", background=BG_CARD)
        style.configure("TLabel", background=BG_DARK, foreground=FG_TEXT, font=("Microsoft YaHei UI", 9))
        style.configure("Card.TLabel", background=BG_CARD, foreground=FG_TEXT, font=("Microsoft YaHei UI", 9))
        style.configure("Muted.TLabel", background=BG_CARD, foreground=FG_MUTED, font=("Microsoft YaHei UI", 8))
        style.configure(
            "Section.TLabel",
            background=BG_CARD,
            foreground="#93C5FD",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        style.configure(
            "Card.TCheckbutton",
            background=BG_CARD,
            foreground=FG_TEXT,
            font=("Microsoft YaHei UI", 9),
        )
        style.map("Card.TCheckbutton", background=[("active", BG_CARD)])
        style.configure(
            "Dark.TCombobox",
            fieldbackground=BG_INPUT,
            background="#2E3648",
            foreground=FG_TEXT,
            arrowcolor=FG_TEXT,
            borderwidth=0,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            foreground=[("readonly", FG_TEXT)],
        )

    def _init_vars(self) -> None:
        self.var_project = tk.StringVar(value=self.cfg.project_dir)
        self.var_tools = tk.StringVar(value=self.cfg.tools_dir)
        self.var_war3 = tk.StringVar(value=self.cfg.war3_dir)
        self.var_map = tk.StringVar(value=self.cfg.map_name)
        self.var_py32 = tk.StringVar(value=self.cfg.python32_dir)
        self.var_debug = tk.BooleanVar(value=self.cfg.enable_debug)
        self.var_test = tk.BooleanVar(value=self.cfg.enable_test)
        self.var_auto_obj = tk.BooleanVar(value=self.cfg.auto_obj_before_run)
        mp_default = max(2, min(12, int(getattr(self.cfg, "multiplayer_count", 2) or 2)))
        self.var_mp_count = tk.StringVar(value=f"{mp_default}人")
        self.var_only_warn_err = tk.BooleanVar(value=False)
        self.var_status = tk.StringVar(value="就绪")

        for var in (
            self.var_project,
            self.var_war3,
            self.var_map,
            self.var_py32,
            self.var_debug,
            self.var_test,
            self.var_auto_obj,
            self.var_mp_count,
        ):
            var.trace_add("write", lambda *_args: self._schedule_autosave())

    def _bind_shortcuts(self) -> None:
        self.root.bind("<F5>", lambda _e: self._on_run_map())
        self.root.bind("<Shift-F5>", lambda _e: self._on_run_multiplayer_map())
        self.root.bind("<Control-l>", lambda _e: self._clear_log())
        self.root.bind("<Control-L>", lambda _e: self._clear_log())

    def _get_multiplayer_count(self) -> int:
        raw = self.var_mp_count.get().strip().replace("人", "")
        try:
            return max(2, min(12, int(raw)))
        except ValueError:
            return 2

    def _sync_vars_to_cfg(self) -> StudioConfig:
        self.cfg.project_dir = self.var_project.get().strip()
        self.cfg.tools_dir = self.var_tools.get().strip()
        self.cfg.war3_dir = self.var_war3.get().strip()
        self.cfg.map_name = self.var_map.get().strip() or "pyprawn"
        self.cfg.python32_dir = self.var_py32.get().strip()
        self.cfg.enable_debug = bool(self.var_debug.get())
        self.cfg.enable_test = bool(self.var_test.get())
        self.cfg.auto_obj_before_run = bool(self.var_auto_obj.get())
        self.cfg.multiplayer_count = self._get_multiplayer_count()
        return self.cfg

    def _schedule_autosave(self) -> None:
        if self._suppress_autosave:
            return
        if self._save_timer_id is not None:
            self.root.after_cancel(self._save_timer_id)
        self._save_timer_id = self.root.after(450, self._perform_autosave)

    def _perform_autosave(self) -> None:
        self._save_timer_id = None
        cfg = self._sync_vars_to_cfg()
        try:
            save_config(cfg)
            self._refresh_project_dropdowns()
        except Exception:
            pass

    def _make_btn(
        self,
        parent: tk.Widget,
        text: str,
        command: Callable[[], None],
        bg: str = "#2E3648",
        fg: str = FG_TEXT,
        track_busy: bool = True,
        padx: int = 12,
        pady: int = 7,
    ) -> tk.Button:
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=ACCENT_BLUE,
            activeforeground="#FFFFFF",
            disabledforeground="#64748B",
            relief="flat",
            bd=0,
            padx=padx,
            pady=pady,
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold" if bg != "#2E3648" else "normal"),
        )
        if track_busy:
            self._action_buttons.append(btn)
        return btn

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=14)
        container.pack(fill="both", expand=True)

        # ── 顶部标题栏 + 快捷工具条 ─────────────────────────────────────────
        header = ttk.Frame(container)
        header.pack(fill="x", pady=(0, 8))

        title_box = ttk.Frame(header)
        title_box.pack(side="left")
        tk.Label(
            title_box,
            text=__app_name__,
            bg=BG_DARK,
            fg="#FFFFFF",
            font=("Microsoft YaHei UI", 15, "bold"),
        ).pack(side="left")
        tk.Label(
            title_box,
            text=f"  v{__version__}",
            bg=BG_DARK,
            fg="#60A5FA",
            font=("Microsoft YaHei UI", 9, "bold"),
        ).pack(side="left", pady=(5, 0))

        # 快捷操作按钮组
        quick_bar = ttk.Frame(header)
        quick_bar.pack(side="right")
        self.btn_live_console = self._make_btn(
            quick_bar,
            "🔌 实时调试终端",
            self._on_open_live_console,
            bg=ACCENT_PURPLE,
            fg="#FFFFFF",
            padx=10,
            pady=5,
            track_busy=False,
        )
        self.btn_live_console.pack(side="left", padx=(0, 6))
        self._make_btn(quick_bar, "🔄 检查更新", self._on_check_app_update, padx=10, pady=5, track_busy=False).pack(
            side="left", padx=3
        )
        self._make_btn(quick_bar, "用 VSCode 打开", self._on_open_vscode, padx=10, pady=5, track_busy=False).pack(
            side="left", padx=3
        )
        self._make_btn(quick_bar, "打开项目目录", self._on_open_project_dir, padx=10, pady=5, track_busy=False).pack(
            side="left", padx=3
        )
        self._make_btn(quick_bar, "打开发布目录", self._on_open_release_dir, padx=10, pady=5, track_busy=False).pack(
            side="left", padx=3
        )
        self._make_btn(
            quick_bar,
            "⚡ 强制结束 War3",
            self._on_kill_war3,
            bg=ACCENT_RED,
            fg="#FFFFFF",
            padx=10,
            pady=5,
            track_busy=False,
        ).pack(side="left", padx=(6, 0))

        # ── 环境红绿灯状态条 ────────────────────────────────────────────────
        lamp_bar = ttk.Frame(container, style="Card.TFrame", padding=(12, 7))
        lamp_bar.pack(fill="x", pady=(0, 10))
        ttk.Label(lamp_bar, text="环境状态（点击可快速修复）:", style="Muted.TLabel").pack(side="left", padx=(0, 10))

        lamp_defs = [
            ("工具链", self._on_env_check),
            ("地图", self._on_lamp_map),
            ("32位Python", self._on_lamp_py32),
            ("路径同步", lambda: self._on_sync_paths(True)),
        ]
        for key, handler in lamp_defs:
            btn = tk.Button(
                lamp_bar,
                text=f"● {key}",
                command=handler,
                bg=BG_INPUT,
                fg=LAMP_COLORS["INIT"],
                activebackground="#2E3648",
                activeforeground="#FFFFFF",
                relief="flat",
                bd=0,
                padx=10,
                pady=3,
                cursor="hand2",
                font=("Microsoft YaHei UI", 8, "bold"),
            )
            btn.pack(side="left", padx=4)
            self._lamps[key] = btn

        self._make_btn(
            lamp_bar,
            "刷新体检",
            self._silent_health_refresh,
            bg="#2E3648",
            padx=8,
            pady=3,
            track_busy=False,
        ).pack(side="right")

        # ── 配置卡片（自动保存 + 下拉历史）──────────────────────────────────
        cfg_card = ttk.Frame(container, style="Card.TFrame", padding=12)
        cfg_card.pack(fill="x", pady=(0, 10))
        cfg_card.columnconfigure(1, weight=3)
        cfg_card.columnconfigure(4, weight=1)

        # 第 1 行：项目目录（持久化历史下拉 + 浏览 + 管理） + 地图名称（自动扫描下拉）
        ttk.Label(cfg_card, text="项目目录:", style="Card.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 6), pady=4
        )
        self.combo_project = ttk.Combobox(
            cfg_card,
            textvariable=self.var_project,
            style="Dark.TCombobox",
            font=("Consolas", 9),
        )
        self.combo_project.grid(row=0, column=1, sticky="ew", pady=4, ipady=3)
        self.combo_project.bind("<<ComboboxSelected>>", self._on_project_selected)

        proj_btn_box = ttk.Frame(cfg_card, style="Card.TFrame")
        proj_btn_box.grid(row=0, column=2, padx=(6, 0), pady=4)
        self._make_btn(proj_btn_box, "浏览", self._browse_project, padx=9, pady=6, track_busy=False).pack(
            side="left", padx=(0, 4)
        )
        self._make_btn(proj_btn_box, "管理", self._on_manage_workspaces, padx=9, pady=6, track_busy=False).pack(
            side="left"
        )

        ttk.Label(cfg_card, text="地图名称:", style="Card.TLabel").grid(
            row=0, column=3, sticky="w", padx=(14, 6), pady=4
        )
        self.combo_map = ttk.Combobox(
            cfg_card,
            textvariable=self.var_map,
            style="Dark.TCombobox",
            font=("Consolas", 9),
        )
        self.combo_map.grid(row=0, column=4, sticky="ew", pady=4, ipady=3)
        self._make_btn(cfg_card, "地图信息", self._on_edit_map_meta, padx=9, pady=6, track_busy=False).grid(
            row=0, column=5, padx=(6, 0), pady=4
        )

        # 第 2 行：魔兽目录（通栏，自动从注册表识别）
        ttk.Label(cfg_card, text="魔兽目录:", style="Card.TLabel").grid(
            row=1, column=0, sticky="w", padx=(0, 6), pady=4
        )
        tk.Entry(
            cfg_card,
            textvariable=self.var_war3,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground="#FFFFFF",
            relief="flat",
            font=("Consolas", 9),
        ).grid(row=1, column=1, columnspan=4, sticky="ew", pady=4, ipady=4)
        self._make_btn(cfg_card, "浏览", self._browse_war3, track_busy=False).grid(
            row=1, column=5, padx=(6, 0), pady=4
        )

        # 开关行 + 固定内置环境提示
        opt_bar = ttk.Frame(cfg_card, style="Card.TFrame")
        opt_bar.grid(row=2, column=0, columnspan=6, sticky="ew", pady=(8, 0))
        ttk.Checkbutton(
            opt_bar,
            text="启用 debugpy 调试 (启动自动联动)",
            variable=self.var_debug,
            style="Card.TCheckbutton",
            command=self._on_toggle_run_switches,
        ).pack(side="left", padx=(0, 16))
        ttk.Checkbutton(
            opt_bar,
            text="启用 test.py",
            variable=self.var_test,
            style="Card.TCheckbutton",
            command=self._on_toggle_run_switches,
        ).pack(side="left", padx=(0, 16))
        ttk.Checkbutton(
            opt_bar,
            text="启动前自动同步开关并编译 Obj",
            variable=self.var_auto_obj,
            style="Card.TCheckbutton",
        ).pack(side="left")
        py_state = "Py3.14(32位)已内置" if self.cfg.python32_dir else "未内置Py3.14"
        ttk.Label(
            opt_bar,
            text=f"内置环境已锁定: tools + {py_state}",
            style="Muted.TLabel",
        ).pack(side="right")

        # 第 4 行：项目四大工作分区快捷入口（策划区 / 表格区 / 美术区 / 代码区）
        zone_bar = ttk.Frame(cfg_card, style="Card.TFrame")
        zone_bar.grid(row=3, column=0, columnspan=6, sticky="ew", pady=(10, 0))
        ttk.Label(zone_bar, text="项目分区:", style="Card.TLabel").pack(side="left", padx=(0, 8))
        zone_buttons = [
            ("📝 策划区 (design)", "design"),
            ("📊 表格区 (tables)", "tables"),
            ("🎨 美术区 (assets)", "assets"),
            ("💻 代码区 (src)", "code"),
        ]
        for label, zkey in zone_buttons:
            self._make_btn(
                zone_bar,
                label,
                lambda k=zkey: self._on_open_zone(k),
                bg="#2A3244",
                padx=10,
                pady=5,
                track_busy=False,
            ).pack(side="left", padx=(0, 6))
        self._make_btn(
            zone_bar,
            "一键补全四分区",
            self._on_ensure_all_zones,
            bg="#1F3A5F",
            fg="#93C5FD",
            padx=10,
            pady=5,
            track_busy=False,
        ).pack(side="right")

        # ── 操作按钮三分区 ──────────────────────────────────────────────────
        actions = ttk.Frame(container)
        actions.pack(fill="x", pady=(0, 10))
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        actions.columnconfigure(2, weight=1)

        # 卡片 1：体检、同步与新建
        c1 = ttk.Frame(actions, style="Card.TFrame", padding=12)
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        ttk.Label(c1, text="1. 体检与项目管理", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        self._make_btn(c1, "一键环境体检（详细报告）", self._on_env_check, bg=ACCENT_BLUE).pack(fill="x", pady=3)
        self._make_btn(c1, "检查 .gg_* 预放置变量", self._on_gg_check).pack(fill="x", pady=3)
        row1 = ttk.Frame(c1, style="Card.TFrame")
        row1.pack(fill="x", pady=3)
        self._make_btn(row1, "预览路径同步", lambda: self._on_sync_paths(True)).pack(
            side="left", fill="x", expand=True, padx=(0, 4)
        )
        self._make_btn(row1, "执行路径同步", lambda: self._on_sync_paths(False), bg=ACCENT_AMBER, fg="#111827").pack(
            side="left", fill="x", expand=True
        )
        self._make_btn(c1, "新建标准项目骨架（含模板图）...", self._on_init_project).pack(fill="x", pady=3)

        # 卡片 2：地图编辑与启动测试
        c2 = ttk.Frame(actions, style="Card.TFrame", padding=12)
        c2.grid(row=0, column=1, sticky="nsew", padx=4)
        ttk.Label(c2, text="2. 地图编辑与启动测试", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        self._make_btn(c2, "▶ KKWE 智能启动测试 (F5)", self._on_run_map, bg=ACCENT_GREEN).pack(fill="x", pady=4)
        mp_row = ttk.Frame(c2, style="Card.TFrame")
        mp_row.pack(fill="x", pady=4)
        ttk.Combobox(
            mp_row,
            textvariable=self.var_mp_count,
            values=["2人", "3人", "4人", "5人", "6人", "8人"],
            state="readonly",
            width=5,
            style="Dark.TCombobox",
            font=("Microsoft YaHei UI", 9),
        ).pack(side="left", padx=(0, 6), ipady=3)
        self._make_btn(
            mp_row,
            "👥 KKWE 本机多人测试 (Shift+F5)",
            self._on_run_multiplayer_map,
            bg=ACCENT_BLUE,
        ).pack(side="left", fill="x", expand=True)
        self._make_btn(c2, "YDWE 编辑地图", lambda: self._on_open_ydwe(True)).pack(fill="x", pady=4)
        self._make_btn(c2, "打开空 YDWE 编辑器", lambda: self._on_open_ydwe(False)).pack(fill="x", pady=4)

        # 卡片 3：表格、资源与一键发布
        c3 = ttk.Frame(actions, style="Card.TFrame", padding=12)
        c3.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
        ttk.Label(c3, text="3. 数据资源与一键发布", style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        self._make_btn(c3, "🚀 一键发布流水线 (全自动)", self._on_release, bg=ACCENT_PURPLE).pack(
            fill="x", pady=3
        )
        row3a = ttk.Frame(c3, style="Card.TFrame")
        row3a.pack(fill="x", pady=3)
        self._make_btn(row3a, "解析表格 (xlsx/csv)", self._on_parse_tables).pack(
            side="left", fill="x", expand=True, padx=(0, 4)
        )
        self._make_btn(row3a, "同步美术资源", self._on_sync_assets).pack(
            side="left", fill="x", expand=True
        )
        row3b = ttk.Frame(c3, style="Card.TFrame")
        row3b.pack(fill="x", pady=3)
        self._make_btn(row3b, "打包 resources.dll", self._on_pack_dll).pack(
            side="left", fill="x", expand=True, padx=(0, 4)
        )
        self._make_btn(row3b, "校验 PakCrate", self._on_verify_pack).pack(
            side="left", fill="x", expand=True
        )
        ttk.Label(
            c3,
            text="一键发布自动执行：同步地图名 -> 解析表格 -> 同步美术 -> 打包 DLL -> 关闭控制台编译 SLK。",
            style="Muted.TLabel",
            wraplength=280,
            justify="left",
        ).pack(anchor="w", pady=(6, 0))

        # ── 实时彩色日志区 ──────────────────────────────────────────────────
        log_card = ttk.Frame(container, style="Card.TFrame", padding=10)
        log_card.pack(fill="both", expand=True)

        log_header = ttk.Frame(log_card, style="Card.TFrame")
        log_header.pack(fill="x", pady=(0, 6))
        ttk.Label(log_header, text="实时执行日志", style="Section.TLabel").pack(side="left")
        ttk.Label(log_header, textvariable=self.var_status, style="Muted.TLabel").pack(side="left", padx=12)

        self._make_btn(
            log_header,
            "清空 (Ctrl+L)",
            self._clear_log,
            bg="#2E3648",
            padx=9,
            pady=3,
            track_busy=False,
        ).pack(side="right", padx=(4, 0))
        self._make_btn(
            log_header,
            "复制日志",
            self._copy_log,
            bg="#2E3648",
            padx=9,
            pady=3,
            track_busy=False,
        ).pack(side="right", padx=4)
        ttk.Checkbutton(
            log_header,
            text="仅看警告/错误",
            variable=self.var_only_warn_err,
            command=self._rerender_log,
            style="Card.TCheckbutton",
        ).pack(side="right", padx=8)

        self.log_text = scrolledtext.ScrolledText(
            log_card,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground="#FFFFFF",
            relief="flat",
            font=("Consolas", 9),
            state="disabled",
            wrap="word",
        )
        self.log_text.pack(fill="both", expand=True)

        self.log_text.tag_config("OK", foreground="#34D399")
        self.log_text.tag_config("INFO", foreground="#60A5FA")
        self.log_text.tag_config("WARN", foreground="#FBBF24")
        self.log_text.tag_config("ERROR", foreground="#F87171")
        self.log_text.tag_config("CMD", foreground="#22D3EE")
        self.log_text.tag_config("OUT", foreground="#CBD5E1")

    def _add_path_row(
        self,
        parent: ttk.Frame,
        row: int,
        col_offset: int,
        label: str,
        var: tk.StringVar,
        browse_cmd: Callable[[], None],
    ) -> None:
        padx_l = (14, 6) if col_offset > 0 else (0, 6)
        ttk.Label(parent, text=label, style="Card.TLabel").grid(
            row=row, column=col_offset, sticky="w", padx=padx_l, pady=4
        )
        tk.Entry(
            parent,
            textvariable=var,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground="#FFFFFF",
            relief="flat",
            font=("Consolas", 9),
        ).grid(row=row, column=col_offset + 1, sticky="ew", pady=4, ipady=4)
        self._make_btn(parent, "浏览", browse_cmd, track_busy=False).grid(
            row=row, column=col_offset + 2, padx=(6, 0), pady=4
        )

    # ── 红绿灯健康状态更新 ──────────────────────────────────────────────────

    def _apply_lamp_states(self, items: List[CheckItem]) -> None:
        cat_map = {
            "工具链": ["工具链"],
            "地图": ["地图文件"],
            "32位Python": ["Python 运行时", "虚拟环境"],
            "路径同步": ["路径规范", "路径同步"],
        }
        rank = {"OK": 0, "WARN": 1, "ERROR": 2}
        for lamp_key, categories in cat_map.items():
            worst = "OK"
            for it in items:
                if it.category in categories and rank[it.level] > rank[worst]:
                    worst = it.level
            btn = self._lamps.get(lamp_key)
            if btn is not None:
                btn.configure(fg=LAMP_COLORS[worst])

    def _silent_health_refresh(self) -> None:
        cfg = self._sync_vars_to_cfg()

        def worker() -> None:
            items = run_env_check(cfg)
            self.root.after(0, lambda: self._apply_lamp_states(items))

        threading.Thread(target=worker, daemon=True).start()

    def _on_lamp_map(self) -> None:
        cfg = self._sync_vars_to_cfg()
        if not cfg.map_lni_dir.is_dir() and cfg.map_w3x_path.is_file():
            if messagebox.askyesno("地图提示", "当前地图尚未解包 Lni 目录，是否立即执行「转 Lni」？"):
                self._on_convert("lni")
                return
        self._on_env_check()

    def _on_lamp_py32(self) -> None:
        cfg = self._sync_vars_to_cfg()
        installer = cfg.tools_path / "installers" / "python-3.14.3.exe"
        if not cfg.python32_dir and installer.is_file():
            ans = messagebox.askyesnocancel(
                "32位 Python 配置",
                "尚未配置 32 位 Python 3.14.3。\n\n"
                "• 点「是」：浏览选择本机已安装的 32 位 Python 目录\n"
                "• 点「否」：启动内置安装包 python-3.14.3.exe",
            )
            if ans is True:
                self._browse_py32()
            elif ans is False:
                open_folder(installer.parent, on_log=self.log)
            return
        self._browse_py32()

    # ── 下拉列表与项目切换 ──────────────────────────────────────────────────

    def _refresh_project_dropdowns(self) -> None:
        self.combo_project["values"] = self.cfg.recent_projects
        proj_str = self.var_project.get().strip()
        maps = scan_project_maps(Path(proj_str))
        self.combo_map["values"] = maps
        remembered = self.cfg.get_remembered_map(proj_str)
        if remembered and (not maps or remembered in maps):
            if self.var_map.get().strip() != remembered:
                self.var_map.set(remembered)
        elif maps and self.var_map.get().strip() not in maps:
            self.var_map.set(maps[0])

    def _on_project_selected(self, _event=None) -> None:
        self._sync_vars_to_cfg()
        self._refresh_project_dropdowns()
        self._perform_autosave()
        self._silent_health_refresh()
        self.log("INFO", f"已切换并记忆开发区: {self.cfg.project_dir} (地图: {self.cfg.map_name})")

    def _on_manage_workspaces(self) -> None:
        """弹出已记忆开发区管理窗口：查看、双击切换、添加、移除或清理失效目录。"""
        win = tk.Toplevel(self.root)
        win.title("已记忆的开发区管理")
        win.geometry("680x420")
        win.configure(bg=BG_DARK)
        win.transient(self.root)
        win.grab_set()
        apply_window_icon(win)

        frame = ttk.Frame(win, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text="所有开发区记录持久化保存在软件包内的 saver\\workspaces.toml（完全绿色自包含）。双击可快速切换：",
            style="TLabel",
            wraplength=640,
        ).pack(anchor="w", pady=(0, 8))

        lb = tk.Listbox(
            frame,
            bg=BG_INPUT,
            fg=FG_TEXT,
            selectbackground=ACCENT_BLUE,
            selectforeground="#FFFFFF",
            relief="flat",
            font=("Consolas", 9),
        )
        lb.pack(fill="both", expand=True, pady=(0, 10))

        def refresh_list() -> None:
            lb.delete(0, "end")
            for p in self.cfg.recent_projects:
                exists = Path(p).is_dir()
                status = "正常" if exists else "失效"
                m = self.cfg.get_remembered_map(p) or "-"
                lb.insert("end", f"[{status}] {p}    (地图: {m})")

        def get_selected_path() -> str:
            sel = lb.curselection()
            if not sel:
                return ""
            idx = sel[0]
            if 0 <= idx < len(self.cfg.recent_projects):
                return self.cfg.recent_projects[idx]
            return ""

        def switch_selected(_e=None) -> None:
            p = get_selected_path()
            if not p:
                return
            self.var_project.set(p)
            self._on_project_selected()
            win.destroy()

        def add_workspace() -> None:
            p = filedialog.askdirectory(parent=win, title="选择要加入记忆的开发区目录")
            if not p:
                return
            maps = scan_project_maps(Path(p))
            self.cfg.record_recent_project(p, maps[0] if maps else None)
            save_config(self.cfg)
            self._refresh_project_dropdowns()
            refresh_list()
            self.log("OK", f"已将开发区加入持久化记忆: {p}")

        def remove_selected() -> None:
            p = get_selected_path()
            if not p:
                return
            self.cfg.remove_recent_project(p)
            save_config(self.cfg)
            self._refresh_project_dropdowns()
            refresh_list()
            self.log("INFO", f"已从记忆列表移除开发区: {p}")

        def prune_missing() -> None:
            removed = self.cfg.prune_missing_projects()
            save_config(self.cfg)
            self._refresh_project_dropdowns()
            refresh_list()
            self.log("OK", f"已清理 {removed} 个不存在的失效开发区记录。")

        lb.bind("<Double-Button-1>", switch_selected)

        btn_bar = ttk.Frame(frame)
        btn_bar.pack(fill="x")
        self._make_btn(btn_bar, "切换到选中", switch_selected, bg=ACCENT_BLUE, track_busy=False).pack(
            side="left", padx=(0, 6)
        )
        self._make_btn(btn_bar, "添加开发区...", add_workspace, track_busy=False).pack(side="left", padx=(0, 6))
        self._make_btn(btn_bar, "移除选中", remove_selected, track_busy=False).pack(side="left", padx=(0, 6))
        self._make_btn(btn_bar, "清理失效路径", prune_missing, track_busy=False).pack(side="left")
        self._make_btn(btn_bar, "关闭", win.destroy, track_busy=False).pack(side="right")

        refresh_list()

    # ── 日志与后台任务调度 ──────────────────────────────────────────────────

    def log(self, level: str, msg: str) -> None:
        self._log_queue.put((level, msg))

    def _append_log_line(self, ts: str, level: str, msg: str) -> None:
        if self.var_only_warn_err.get() and level not in {"WARN", "ERROR"}:
            return
        tag = level if level in {"OK", "INFO", "WARN", "ERROR", "CMD", "OUT"} else "OUT"
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{ts}] [{level:<5}] {msg}\n", tag)
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _poll_log_queue(self) -> None:
        try:
            while True:
                level, msg = self._log_queue.get_nowait()
                ts = datetime.now().strftime("%H:%M:%S")
                self._log_records.append((ts, level, msg))
                if len(self._log_records) > 2000:
                    self._log_records = self._log_records[-1500:]
                self._append_log_line(ts, level, msg)
        except queue.Empty:
            pass
        self.root.after(80, self._poll_log_queue)

    def _rerender_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")
        for ts, level, msg in self._log_records:
            self._append_log_line(ts, level, msg)

    def _clear_log(self) -> None:
        self._log_records.clear()
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _copy_log(self) -> None:
        text = self.log_text.get("1.0", "end").strip()
        if not text:
            self.log("INFO", "当前日志为空。")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.log("OK", "已复制当前显示日志到剪贴板。")

    def _set_busy(self, busy: bool, status_text: str = "就绪") -> None:
        self._busy = busy
        self.var_status.set(status_text)
        state = "disabled" if busy else "normal"
        for btn in self._action_buttons:
            btn.configure(state=state)

    def _run_in_bg(self, task_name: str, fn: Callable[[], None], refresh_health: bool = False) -> None:
        if self._busy:
            self.log("WARN", "已有任务正在运行，请等待当前任务完成。")
            return
        self._set_busy(True, f"正在执行: {task_name}...")

        def worker() -> None:
            try:
                fn()
            except Exception as exc:
                err_msg = f"{task_name} 执行异常:\n{exc}"
                self.log("ERROR", err_msg)
                self.root.after(0, lambda m=err_msg: messagebox.showerror(f"{task_name}失败", m))
            finally:
                def done() -> None:
                    self._set_busy(False, "就绪")
                    if refresh_health:
                        self._silent_health_refresh()

                self.root.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    # ── 目录选择与快捷操作 ──────────────────────────────────────────────────

    def _browse_project(self) -> None:
        p = filedialog.askdirectory(initialdir=self.var_project.get() or None, title="选择主项目目录")
        if p:
            self.var_project.set(p)
            self._on_project_selected()

    def _browse_war3(self) -> None:
        p = filedialog.askdirectory(initialdir=self.var_war3.get() or None, title="选择魔兽争霸3 (1.27a) 安装目录")
        if p:
            self.var_war3.set(p)
            self._perform_autosave()
            self._silent_health_refresh()

    def _browse_py32(self) -> None:
        p = filedialog.askdirectory(initialdir=self.var_py32.get() or None, title="选择 32 位 Python 安装目录")
        if p:
            self.var_py32.set(p)
            self._perform_autosave()
            self._silent_health_refresh()

    def _schedule_debug_probe(self) -> None:
        """每 1 秒后台静默探测魔兽调试桥 (15679) 与 debugpy (5679)，上线时自动新开调试终端面板。"""
        if not self._probe_in_flight:
            self._probe_in_flight = True

            def probe_worker() -> None:
                def _port_open(port: int) -> bool:
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                            return True
                    except Exception:
                        return False

                bridge_on = _port_open(15679)
                debugpy_on = _port_open(5679)
                self.root.after(0, lambda: self._on_debug_probe_result(bridge_on, debugpy_on))

            threading.Thread(target=probe_worker, daemon=True).start()
        self.root.after(1000, self._schedule_debug_probe)

    def _on_debug_probe_result(self, bridge_on: bool, debugpy_on: bool) -> None:
        self._probe_in_flight = False
        # 更新顶部快捷按钮状态指示
        if bridge_on or debugpy_on:
            self.btn_live_console.configure(bg=ACCENT_GREEN, text="🔌 实时调试终端 (在线)")
        else:
            self.btn_live_console.configure(bg=ACCENT_PURPLE, text="🔌 实时调试终端")

        # 仅在“离线 -> 上线”瞬间自动新开带输入框的调试面板（同一局手动关闭后不反复打扰）
        just_online = (bridge_on and not self._bridge_was_online) or (debugpy_on and not self._debugpy_was_online)
        self._bridge_was_online = bridge_on
        self._debugpy_was_online = debugpy_on

        if just_online:
            self._on_open_live_console()
            if debugpy_on and self._live_console is not None and self._live_console.win.winfo_exists():
                self._live_console._append(
                    "sys",
                    "检测到魔兽 debugpy (127.0.0.1:5679) 已开启！可在下方直接发 Python 指令，或在 VSCode 按 F5 断点附加。",
                )

    def _on_open_live_console(self) -> None:
        if self._live_console is not None and self._live_console.win.winfo_exists():
            self._live_console.focus()
            return
        self._live_console = LiveConsoleWindow(
            self.root,
            on_parse_tables=self._on_parse_tables,
        )

    def _on_check_app_update(self) -> None:
        cfg = self._sync_vars_to_cfg()
        open_update_dialog(self.root, cfg, on_log=self.log)

    def _on_open_vscode(self) -> None:
        cfg = self._sync_vars_to_cfg()
        open_in_vscode(cfg.project_path, on_log=self.log)

    def _on_open_project_dir(self) -> None:
        cfg = self._sync_vars_to_cfg()
        open_folder(cfg.project_path, on_log=self.log)

    def _on_open_release_dir(self) -> None:
        cfg = self._sync_vars_to_cfg()
        open_folder(cfg.release_dir, create_if_missing=True, on_log=self.log)

    def _on_kill_war3(self) -> None:
        def worker() -> None:
            try:
                kill_war3(on_log=self.log)
            except Exception as exc:
                self.log("ERROR", f"强制结束 War3 异常: {exc}")
                self.root.after(0, lambda m=str(exc): messagebox.showerror("强制结束 War3 失败", m))

        threading.Thread(target=worker, daemon=True).start()

    # ── 各功能按钮回调 ──────────────────────────────────────────────────────

    def _on_env_check(self) -> None:
        cfg = self._sync_vars_to_cfg()

        def job() -> None:
            self.log("INFO", "=== 开始环境与工具链体检 ===")
            items = run_env_check(cfg)
            self.root.after(0, lambda: self._apply_lamp_states(items))
            errs = warns = 0
            for item in items:
                if item.level == "ERROR":
                    errs += 1
                elif item.level == "WARN":
                    warns += 1
                self.log(item.level, f"({item.category}) {item.title}: {item.detail}")
                if item.hint:
                    self.log("INFO", f"   -> 建议: {item.hint}")
            summary = f"体检完成: {len(items) - errs - warns} 通过, {warns} 警告, {errs} 错误"
            self.log("ERROR" if errs else ("WARN" if warns else "OK"), summary)

        self._run_in_bg("环境体检", job)

    def _on_open_zone(self, zone_key: str) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=True):
            return
        tpl_base = cfg.tools_path / "templates" / "project_base"
        created = ensure_project_zones(cfg.project_path, zone_keys=[zone_key], template_base=tpl_base)
        target = resolve_zone_dir(cfg.project_path, zone_key)
        if created:
            self.log("OK", f"已自动补建分区目录: {', '.join(created)}")
        open_folder(target, create_if_missing=True, on_log=self.log)

    def _on_ensure_all_zones(self) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=True):
            return
        tpl_base = cfg.tools_path / "templates" / "project_base"
        created = ensure_project_zones(cfg.project_path, template_base=tpl_base)
        if created:
            msg = f"已为当前项目补全缺失分区:\n" + "\n".join(f"• {c}" for c in created)
            self.log("OK", f"已补全分区: {', '.join(created)}")
            messagebox.showinfo("分区补全完成", msg)
        else:
            self.log("INFO", "当前项目已完整包含 策划区(design) / 表格区(tables) / 美术区(assets) / 代码区(src)。")
            messagebox.showinfo("分区检查", "当前项目四大分区已齐全，无需补建。")

    def _on_gg_check(self) -> None:
        cfg = self._sync_vars_to_cfg()

        def job() -> None:
            self.log("INFO", "=== 开始扫描 .gg_* 预放置变量 ===")
            rep = run_gg_check(cfg)
            self.log("INFO", f"trigger/ 中共引用 {len(rep.referenced_vars)} 个 .gg_* 变量。")
            if not rep.lni_available:
                self.log("WARN", "尚未生成 Lni 目录，无法与地图定义比对。请先点「转 Lni」。")
                return
            self.log("OK", f"已匹配定义: {len(rep.defined_vars)} 个 | 疑似缺失/未引用: {len(rep.missing_vars)} 个")
            for v in rep.missing_vars:
                self.log("WARN", f"  疑似未引用: {v}")

        self._run_in_bg(".gg_* 变量检查", job)

    def _on_sync_paths(self, dry_run: bool) -> None:
        cfg = self._sync_vars_to_cfg()
        if not dry_run:
            ok = messagebox.askyesno(
                "确认同步路径",
                "将更新项目中的 pyvenv.cfg、debug.py 及 war3map.py 的路径与调试开关。\n是否继续？",
            )
            if not ok:
                return

        def job() -> None:
            tag = "预览路径同步 (dry-run)" if dry_run else "执行路径同步"
            self.log("INFO", f"=== {tag} ===")
            for line in sync_all_paths(cfg, dry_run=dry_run):
                self.log("OK" if "[已更新]" in line else "INFO", line)
            if not dry_run:
                save_config(cfg)
                self.log("OK", "配置已同步并保存。")

        self._run_in_bg("路径同步", job, refresh_health=not dry_run)

    def _on_init_project(self) -> None:
        cfg = self._sync_vars_to_cfg()
        target = filedialog.askdirectory(title="选择一个空目录用于创建新项目骨架")
        if not target:
            return
        target_path = Path(target)
        map_name = target_path.name or "new_map"

        choice = messagebox.askyesnocancel(
            "选择地图底图",
            "请选择新项目使用的地图：\n\n"
            "• 点「是」：纯代码从零生成全新 64x64 空白 Python 地图（推荐，零旧图残留）\n"
            "• 点「否」：选择本地任意 .w3x 地图作为底图",
        )
        if choice is None:
            return
        custom_w3x: Path | None = None
        if choice is False:
            picked = filedialog.askopenfilename(
                title="选择作为模板的 .w3x 地图文件",
                filetypes=[("Warcraft III Map", "*.w3x"), ("All Files", "*.*")],
            )
            if not picked:
                return
            custom_w3x = Path(picked)

        def job() -> None:
            ok = init_new_project(
                target_path,
                map_name,
                cfg.project_path,
                cfg=cfg,
                custom_w3x=custom_w3x,
                on_log=self.log,
            )
            if ok:
                def ask_switch() -> None:
                    if messagebox.askyesno(
                        "新项目已创建",
                        f"已生成项目骨架与地图 {map_name}.w3x！\n\n是否立即切换当前工作项目为：\n{target_path}？",
                    ):
                        self.var_project.set(str(target_path))
                        self.var_map.set(map_name)
                        self._on_project_selected()

                self.root.after(0, ask_switch)

        self._run_in_bg("新建项目骨架", job)

    def _guard_prereqs(
        self,
        cfg: StudioConfig,
        *,
        need_project: bool = False,
        need_map: bool = False,
        need_war3: bool = False,
        need_ydwe: bool = False,
        need_kkwe: bool = False,
        need_w2l: bool = False,
        need_pakcrate: bool = False,
    ) -> bool:
        """统一的前置环境与路径弹窗报错守卫。"""
        if need_project:
            if not cfg.project_dir or not cfg.project_path.is_dir():
                self.log("ERROR", "未选择有效的项目目录。")
                if messagebox.askyesno(
                    "未选择项目目录",
                    "当前未选择有效的项目目录！\n\n是否现在浏览选择一个已有项目目录？\n（若要创建新图，请点「否」后使用「新建标准项目骨架」）",
                ):
                    self._browse_project()
                return False

        if need_map:
            if not cfg.map_name or not cfg.map_w3x_path.is_file():
                self.log("ERROR", f"未找到地图文件: {cfg.map_w3x_path}")
                messagebox.showerror(
                    "未找到地图文件",
                    f"未找到目标地图文件：\n{cfg.map_w3x_path}\n\n请检查顶部的「项目目录」与「地图名称」是否正确。",
                )
                return False

        if need_war3:
            if not cfg.war3_dir or not Path(cfg.war3_dir).is_dir():
                self.log("ERROR", "未找到魔兽争霸3 (1.27a) 安装目录。")
                if messagebox.askyesno(
                    "未找到魔兽路径",
                    "未检测到魔兽争霸3 (1.27a) 安装目录，无法将测试地图复制到 Maps\\PyTest\\TestMap.w3x！\n\n是否现在手动选择你的魔兽 1.27a 根目录？",
                ):
                    self._browse_war3()
                    cfg = self._sync_vars_to_cfg()
                    if cfg.war3_dir and Path(cfg.war3_dir).is_dir():
                        return self._guard_prereqs(
                            cfg,
                            need_ydwe=need_ydwe,
                            need_kkwe=need_kkwe,
                            need_w2l=need_w2l,
                            need_pakcrate=need_pakcrate,
                        )
                return False

        if need_ydwe:
            if not cfg.ydwe_exe.is_file():
                self.log("ERROR", f"未找到内置 YDWE 编辑器: {cfg.ydwe_exe}")
                messagebox.showerror(
                    "未找到 YDWE 编辑器",
                    f"未找到内置 YDWE 编辑器：\n{cfg.ydwe_exe}\n\n请检查软件包内 tools\\ydwe\\ 目录是否完整（切勿删除内置 tools 文件夹）。",
                )
                return False

        if need_kkwe:
            cfg.kkwe_dir = ""
            if not cfg.kkwe_launch_exe.is_file():
                self.log("ERROR", "未在系统注册表中找到 KKWE！已阻止启动测试。")
                messagebox.showwarning(
                    "未检测到 KKWE",
                    "未在系统注册表中找到 KKWE！\n\n"
                    "「启动测试」需要使用系统中的 KKWE 启动器，请先安装并至少运行一次 KKWE 后再试。",
                )
                return False

        if need_w2l:
            if not cfg.w2l_exe.is_file():
                self.log("ERROR", f"未找到 w3x2lni: {cfg.w2l_exe}")
                messagebox.showerror(
                    "缺少 w3x2lni 工具",
                    f"未找到内置 w3x2lni 转码器：\n{cfg.w2l_exe}\n\n请检查 tools\\w3x2lni\\ 目录是否完整。",
                )
                return False

        if need_pakcrate:
            if not cfg.pakcrate_exe.is_file() or not cfg.pakcrate_deps_dll.is_file():
                self.log("ERROR", f"缺少 PakCrate 打包组件: {cfg.pakcrate_exe}")
                messagebox.showerror(
                    "缺少 PakCrate 打包组件",
                    f"未找到完整的 PakCrate 组件：\n{cfg.pakcrate_exe}\n\n请检查 tools\\pakcrate\\ 目录是否完整。",
                )
                return False

        return True

    def _on_ydwe_config(self) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_ydwe=True):
            return
        self._run_in_bg("打开 YDWE 配置", lambda: open_ydwe_config(cfg, on_log=self.log))

    def _on_open_ydwe(self, with_map: bool) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=with_map, need_map=with_map, need_ydwe=True):
            return
        self._run_in_bg("打开 YDWE", lambda: open_ydwe(cfg, with_map=with_map, on_log=self.log))

    def _on_convert(self, mode: str) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=True, need_w2l=True, need_map=(mode == "lni")):
            return
        if mode == "lni" and cfg.map_lni_dir.is_dir():
            if not messagebox.askyesno("覆盖确认", f"Lni 目录已存在：\n{cfg.map_lni_dir}\n继续转换会覆盖现有内容，是否继续？"):
                return
        self._run_in_bg(f"地图转 {mode.upper()}", lambda: convert_map(cfg, mode, on_log=self.log), refresh_health=True)

    def _on_toggle_run_switches(self) -> None:
        """勾选/取消 debugpy 或 test.py 开关时立即同步 war3map.py 与 debug.py，给出明确日志反馈。"""
        cfg = self._sync_vars_to_cfg()
        try:
            save_config(cfg)
        except Exception:
            pass
        if not cfg.project_dir or not cfg.project_path.is_dir():
            return
        from .path_sync import sync_debug_py, sync_war3map_file

        if cfg.enable_debug:
            dbg_msg = sync_debug_py(cfg.project_path, dry_run=False, create_if_missing=True)
            if "[已更新]" in dbg_msg:
                self.log("OK", f"已补齐/同步 debug.py: {dbg_msg}")
        lni_war3map = cfg.map_lni_dir / "map" / "war3map.py"
        dist_war3map = cfg.project_path / "dist" / "war3map.py"
        updated_any = False
        for target in (lni_war3map, dist_war3map):
            if target.is_file():
                msg = sync_war3map_file(
                    target,
                    cfg.project_path,
                    enable_debug=cfg.enable_debug,
                    enable_test=cfg.enable_test,
                    dry_run=False,
                )
                if "[已更新]" in msg:
                    updated_any = True
        state_dbg = "开启" if cfg.enable_debug else "关闭"
        state_test = "开启" if cfg.enable_test else "关闭"
        if lni_war3map.is_file():
            self.log(
                "OK" if updated_any else "INFO",
                f"已切换开关：debugpy={state_dbg}，test.py={state_test}（已同步 war3map.py，下次启动自动编译生效）。",
            )
        else:
            self.log(
                "WARN",
                f"已切换开关：debugpy={state_dbg}，test.py={state_test}；但当前缺少 Lni 入口 {lni_war3map}，请先执行「地图转 Lni」使开关写入地图。",
            )

    def _on_run_map(self) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=True, need_map=True, need_war3=True, need_kkwe=True):
            return
        self._run_in_bg("KKWE 启动地图测试", lambda: smart_run_map(cfg, on_log=self.log))

    def _on_run_multiplayer_map(self) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=True, need_map=True, need_war3=True, need_kkwe=True):
            return
        n = self._get_multiplayer_count()
        self._run_in_bg(
            f"KKWE 本机 {n} 人测试",
            lambda players=n: smart_run_map(cfg, on_log=self.log, player_count=players),
        )

    def _on_edit_map_meta(self) -> None:
        """弹出地图完整信息配置窗口（说明/选项与环境/载入画面/玩家/队伍/游戏界面）。"""
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=True):
            return
        open_map_meta_dialog(self.root, cfg, on_log=self.log)

    def _on_parse_tables(self) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=True):
            return
        self._run_in_bg("解析表格 (xlsx/csv)", lambda: run_parse_tables(cfg, on_log=self.log))

    def _on_sync_assets(self) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=True):
            return
        self._run_in_bg("同步美术资源", lambda: run_sync_assets(cfg, on_log=self.log))

    def _on_verify_pack(self) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_pakcrate=True):
            return
        self._run_in_bg("校验 PakCrate", lambda: verify_pakcrate(cfg, on_log=self.log))

    def _on_pack_dll(self) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=True, need_pakcrate=True):
            return
        self._run_in_bg("打包 resources.dll", lambda: pack_venv_dll(cfg, on_log=self.log))

    def _on_release(self) -> None:
        cfg = self._sync_vars_to_cfg()
        if not self._guard_prereqs(cfg, need_project=True, need_map=True, need_w2l=True, need_pakcrate=True):
            return
        if not messagebox.askyesno(
            "一键发布确认",
            "将依次执行：\n1. 自动滚动版本号 & 解析表格 & 同步美术资源\n2. 打包业务脚本 (src/) 与 .venv 依赖进地图内部\n3. 关闭调试与控制台，输出 <真实地图名>_v<版本>_<时间戳>.w3x\n4. 发布完成后可一键启动该发布版进入魔兽验货\n\n是否开始？",
        ):
            return

        def job() -> None:
            holder: List[Path] = []
            ok = build_release(cfg, on_log=self.log, out_w3x_holder=holder)
            if ok and holder:
                rel_w3x = holder[0]

                def ask_launch() -> None:
                    if messagebox.askyesno(
                        "发布成功 — 进魔兽验货",
                        f"正式发布版地图已生成：\n{rel_w3x.name}\n\n"
                        f"输出目录：{rel_w3x.parent}\n\n"
                        "是否立即使用 KKWE 启动该发布版地图进入魔兽确认没问题？",
                    ):
                        if self._guard_prereqs(cfg, need_war3=True, need_kkwe=True):
                            self._run_in_bg(
                                "KKWE 启动发布版验货",
                                lambda p=rel_w3x: launch_w3x_with_kkwe(p, cfg, on_log=self.log),
                            )

                self.root.after(150, ask_launch)

        self._run_in_bg("一键发布流水线", job)


def launch_gui() -> int:
    """启动桌面 GUI 窗口。"""
    _hide_own_console_if_standalone()
    _enable_high_dpi()
    root = tk.Tk()
    War3PyStudioApp(root)
    root.mainloop()
    return 0
