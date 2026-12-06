"""PY作图小助手 — 自身 Git 校验与一键自更新弹窗。"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
from typing import Callable, Optional

from . import __app_name__, __version__
from .app_updater import (
    UpdateCheckResult,
    check_app_update,
    generate_version_manifest,
    launch_self_update_script,
    stage_app_update,
)
from .config import StudioConfig, save_config
from .live_console import apply_window_icon

BG_DARK = "#181B22"
BG_CARD = "#222733"
BG_INPUT = "#14171E"
FG_TEXT = "#E6EAF2"
FG_MUTED = "#9AA4B8"
ACCENT_BLUE = "#3B82F6"
ACCENT_GREEN = "#10B981"


def open_update_dialog(
    root: tk.Tk,
    cfg: StudioConfig,
    on_log: Callable[[str, str], None],
) -> None:
    """弹出软件自身 Git 校验与热更新窗口。"""
    win = tk.Toplevel(root)
    win.title(f"{__app_name__} v{__version__} — Git 校验与在线更新")
    win.geometry("720x500")
    win.minsize(640, 440)
    win.configure(bg=BG_DARK)
    win.transient(root)
    win.grab_set()
    apply_window_icon(win)

    outer = ttk.Frame(win, padding=12)
    outer.pack(fill="both", expand=True)

    # ── 顶部：仓库地址配置 ──────────────────────────────────────────────────
    repo_card = ttk.Frame(outer, style="Card.TFrame", padding=12)
    repo_card.pack(fill="x", pady=(0, 10))
    repo_card.columnconfigure(1, weight=1)

    v_url = tk.StringVar(value=cfg.update_repo_url)
    v_branch = tk.StringVar(value=cfg.update_branch or "main")

    ttk.Label(repo_card, text="Git 更新仓库:", style="Card.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
    tk.Entry(
        repo_card,
        textvariable=v_url,
        bg=BG_INPUT,
        fg=FG_TEXT,
        insertbackground="#FFFFFF",
        relief="flat",
        font=("Consolas", 9),
    ).grid(row=0, column=1, columnspan=2, sticky="ew", pady=4, ipady=4)

    ttk.Label(repo_card, text="分支:", style="Card.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
    tk.Entry(
        repo_card,
        textvariable=v_branch,
        width=18,
        bg=BG_INPUT,
        fg=FG_TEXT,
        insertbackground="#FFFFFF",
        relief="flat",
        font=("Consolas", 9),
    ).grid(row=1, column=1, sticky="w", pady=4, ipady=4)

    ttk.Label(repo_card, text=f"当前版本: v{__version__}", style="Section.TLabel").grid(
        row=1, column=2, sticky="e", pady=4
    )

    # ── 中部：校验结果与更新日志 ────────────────────────────────────────────
    info_card = ttk.Frame(outer, style="Card.TFrame", padding=10)
    info_card.pack(fill="both", expand=True, pady=(0, 10))

    lbl_status = tk.Label(
        info_card,
        text="● 请输入软件发布 Git 仓库地址并点击「校验远端版本」",
        bg=BG_CARD,
        fg="#93C5FD",
        font=("Microsoft YaHei UI", 9, "bold"),
    )
    lbl_status.pack(anchor="w", pady=(0, 6))

    txt = scrolledtext.ScrolledText(
        info_card,
        bg="#0F1218",
        fg=FG_TEXT,
        relief="flat",
        font=("Consolas", 9),
        state="disabled",
        wrap="word",
    )
    txt.pack(fill="both", expand=True)
    txt.tag_configure("ok", foreground="#34D399")
    txt.tag_configure("warn", foreground="#FBBF24")
    txt.tag_configure("err", foreground="#F87171")
    txt.tag_configure("head", foreground="#93C5FD", font=("Microsoft YaHei UI", 9, "bold"))
    txt.tag_configure("normal", foreground="#D1D5DB")

    def _set_lines(lines: list[tuple[str, str]]) -> None:
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        for tag, line in lines:
            txt.insert("end", line + "\n", tag)
        txt.configure(state="disabled")

    latest_result: dict[str, Optional[UpdateCheckResult]] = {"res": None}

    # ── 底部操作按钮 ────────────────────────────────────────────────────────
    btn_bar = ttk.Frame(outer)
    btn_bar.pack(fill="x")

    def _make_btn(text: str, cmd: Callable[[], None], bg: str = "#2E3648") -> tk.Button:
        return tk.Button(
            btn_bar,
            text=text,
            command=cmd,
            bg=bg,
            fg="#FFFFFF" if bg != "#2E3648" else FG_TEXT,
            activebackground=ACCENT_BLUE,
            activeforeground="#FFFFFF",
            disabledforeground="#64748B",
            relief="flat",
            bd=0,
            padx=12,
            pady=6,
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold" if bg != "#2E3648" else "normal"),
        )

    def _set_busy(busy: bool) -> None:
        st = "disabled" if busy else "normal"
        btn_check.configure(state=st)
        btn_gen.configure(state=st)
        if busy:
            btn_apply.configure(state="disabled")

    def on_check() -> None:
        url = v_url.get().strip()
        br = v_branch.get().strip() or "main"
        cfg.update_repo_url = url
        cfg.update_branch = br
        save_config(cfg)

        _set_busy(True)
        lbl_status.configure(text="● 正在从 Git 拉取并校验文件完整性...", fg="#60A5FA")

        def worker() -> None:
            res = check_app_update(url, branch=br, on_log=on_log)
            latest_result["res"] = res

            def render() -> None:
                if not win.winfo_exists():
                    return
                _set_busy(False)
                if not res.ok:
                    lbl_status.configure(text="● 校验失败", fg="#F87171")
                    _set_lines([("err", res.error)])
                    btn_apply.configure(state="disabled")
                    return

                lines: list[tuple[str, str]] = [
                    ("head", "【版本比对】"),
                    ("normal", f"  当前本地版本: v{res.local_version}"),
                    ("ok" if res.has_update else "normal", f"  远端仓库版本: v{res.remote_version}"),
                    ("normal", f"  远端最新提交: {res.remote_commit}"),
                    ("ok" if res.sha256_verified else "err", f"  完整性校验  : {res.sha256_detail}"),
                    ("normal", ""),
                    ("head", "【将同步更新的文件（自动保留 saver/ 个人记忆）】"),
                ]
                for item in res.sync_items:
                    lines.append(("normal", f"  • {item}"))
                if res.changelog:
                    lines.append(("normal", ""))
                    lines.append(("head", "【更新日志】"))
                    lines.append(("normal", f"  {res.changelog}"))

                _set_lines(lines)
                if res.has_update:
                    lbl_status.configure(text=f"● 发现新版本 / 新文件可更新 (v{res.remote_version})", fg="#34D399")
                    btn_apply.configure(state="normal")
                else:
                    lbl_status.configure(text="● 当前软件已是最新版本，无需更新", fg="#34D399")
                    btn_apply.configure(state="normal")  # 允许按需强制覆盖同步模板

            win.after(0, render)

        threading.Thread(target=worker, daemon=True).start()

    def on_apply() -> None:
        res = latest_result["res"]
        if res is None or not res.ok:
            messagebox.showwarning("请先校验", "请先点击「校验远端版本」确认文件完整后再更新。", parent=win)
            return
        if not messagebox.askyesno(
            "确认更新并重启",
            f"即将更新 {__app_name__} 到 v{res.remote_version}：\n"
            f"• {res.sha256_detail}\n"
            "• 自动保留 saver/ 中的全部开发区记忆\n"
            "• 更新完成后将自动重新启动软件\n\n是否立即更新？",
            parent=win,
        ):
            return
        try:
            staging = stage_app_update(res, on_log=on_log)
            launch_self_update_script(staging, on_log=on_log)
            win.destroy()
            root.after(100, root.destroy)
        except Exception as exc:
            messagebox.showerror("更新失败", f"准备热更新文件失败:\n{exc}", parent=win)

    def on_gen_manifest() -> None:
        try:
            out = generate_version_manifest()
            on_log("OK", f"已生成发布清单: {out}")
            messagebox.showinfo(
                "已生成 version.json",
                f"已生成校验清单文件：\n{out}\n\n将该文件与 PY作图小助手.exe、tools/templates/ 一起推送到 Git 仓库即可供全员一键校验更新。",
                parent=win,
            )
        except Exception as exc:
            messagebox.showerror("生成失败", str(exc), parent=win)

    btn_check = _make_btn("🔍 校验远端版本", on_check, bg=ACCENT_BLUE)
    btn_apply = _make_btn("⬇ 立即更新并重启", on_apply, bg=ACCENT_GREEN)
    btn_gen = _make_btn("📋 生成 version.json", on_gen_manifest)
    btn_close = _make_btn("关闭", win.destroy)

    btn_apply.configure(state="disabled")
    btn_check.pack(side="left", padx=(0, 6))
    btn_apply.pack(side="left", padx=(0, 6))
    btn_gen.pack(side="left")
    btn_close.pack(side="right")

    _set_lines(
        [
            ("head", "【使用说明】"),
            ("normal", "1. 在上方填入托管本软件的 Git 仓库地址（支持 Gitee / GitHub / 内网 Git）。"),
            ("normal", "2. 仓库内可放置 PY作图小助手.exe、tools/templates/ 及 version.json（点左下角可一键生成）。"),
            ("normal", "3. 点击「校验远端版本」将自动拉取并做 SHA-256 完整性校验；确认无误后一键热更新并自动重启。"),
            ("ok", "4. 更新过程绝不覆盖 saver/ 目录，所有已记忆的开发区与魔兽配置 100% 保留。"),
        ]
    )

    if cfg.update_repo_url.strip():
        win.after(200, on_check)
