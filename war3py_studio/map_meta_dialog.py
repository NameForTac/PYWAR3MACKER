"""地图完整信息与属性配置弹窗（说明与版本 / 选项与环境 / 载入画面 / 玩家属性 / 队伍 / 游戏界面）。"""

from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser, messagebox, simpledialog, ttk
from typing import Callable, Dict, List, Tuple

from .config import StudioConfig
from .live_console import apply_window_icon
from .project_meta import (
    CAMPAIGN_LOADING_SCREENS,
    CONTROLLER_LABELS,
    CONTROLLER_NAME_TO_ID,
    DEFAULT_SKIN_ENTRIES,
    FOG_STYLE_LABELS,
    FOG_STYLE_NAME_TO_ID,
    GAME_DATA_SET_LABELS,
    GAME_DATA_SET_NAME_TO_ID,
    LIGHTING_PRESETS,
    RACE_LABELS,
    RACE_NAME_TO_ID,
    SOUND_ENV_PRESETS,
    WAR3_PLAYER_COLORS,
    WEATHER_PRESETS,
    PlayerSlot,
    ProjectMeta,
    TeamSlot,
    default_player_slots,
    load_project_meta,
)
from .runner import sync_map_meta

BG_DARK = "#181B22"
BG_CARD = "#222733"
BG_INPUT = "#14171E"
FG_TEXT = "#E6EAF2"
FG_MUTED = "#9AA4B8"
ACCENT_BLUE = "#3B82F6"
ACCENT_GREEN = "#10B981"


def _rgba_to_hex(rgba: Tuple[int, int, int, int]) -> str:
    r = max(0, min(255, int(rgba[0])))
    g = max(0, min(255, int(rgba[1])))
    b = max(0, min(255, int(rgba[2])))
    return f"#{r:02X}{g:02X}{b:02X}"


def _make_btn(
    parent: tk.Widget,
    text: str,
    command: Callable[[], None],
    bg: str = "#2E3648",
    fg: str = FG_TEXT,
    padx: int = 10,
    pady: int = 5,
) -> tk.Button:
    return tk.Button(
        parent,
        text=text,
        command=command,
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


def _entry(parent: tk.Widget, var: tk.StringVar, width: int = 0) -> tk.Entry:
    kw = dict(
        textvariable=var,
        bg=BG_INPUT,
        fg=FG_TEXT,
        insertbackground="#FFFFFF",
        relief="flat",
        font=("Microsoft YaHei UI", 9),
    )
    if width:
        kw["width"] = width
    return tk.Entry(parent, **kw)


def _scan_imported_loading_files(cfg: StudioConfig) -> List[str]:
    files: List[str] = []
    for base in (cfg.project_path / "assets", cfg.map_lni_dir / "resource", cfg.map_lni_dir / "map"):
        if base.is_dir():
            for p in base.rglob("*"):
                if p.is_file() and p.suffix.lower() in {".mdx", ".mdl", ".blp", ".tga"}:
                    rel = str(p.relative_to(base)).replace("/", "\\")
                    if rel not in files:
                        files.append(rel)
    return sorted(files)


def open_map_meta_dialog(
    root: tk.Tk,
    cfg: StudioConfig,
    on_log: Callable[[str, str], None],
) -> None:
    """弹出 6 标签页地图信息与属性设置窗口。"""
    meta = load_project_meta(cfg.project_path, cfg.map_lni_dir, default_name=cfg.map_name)

    win = tk.Toplevel(root)
    win.title("地图信息与属性设置 (project.toml / w3i.ini / war3map.j / war3mapSkin.txt)")
    win.geometry("840x640")
    win.minsize(780, 580)
    win.configure(bg=BG_DARK)
    win.transient(root)
    win.grab_set()
    apply_window_icon(win)

    style = ttk.Style(win)
    style.configure(
        "Skin.Treeview",
        background=BG_INPUT,
        fieldbackground=BG_INPUT,
        foreground=FG_TEXT,
        rowheight=24,
        font=("Consolas", 9),
    )
    style.configure(
        "Skin.Treeview.Heading",
        background="#2A3244",
        foreground="#FFFFFF",
        font=("Microsoft YaHei UI", 9, "bold"),
    )
    style.map("Skin.Treeview", background=[("selected", ACCENT_BLUE)])

    outer = ttk.Frame(win, padding=12)
    outer.pack(fill="both", expand=True)

    nb = ttk.Notebook(outer)
    nb.pack(fill="both", expand=True)

    # ════════════════════════════════════════════════════════════════════════
    # Tab 1: 说明与版本
    # ════════════════════════════════════════════════════════════════════════
    tab_desc = ttk.Frame(nb, style="Card.TFrame", padding=14)
    nb.add(tab_desc, text=" 说明与版本 ")
    tab_desc.columnconfigure(1, weight=1)
    tab_desc.columnconfigure(3, weight=1)

    v_name = tk.StringVar(value=meta.real_name)
    v_version = tk.StringVar(value=meta.version or "1.0.0")
    v_auto_bump = tk.BooleanVar(value=meta.auto_bump_version)
    v_author = tk.StringVar(value=meta.author)
    v_players = tk.StringVar(value=meta.players)

    ttk.Label(tab_desc, text="真实地图名称:", style="Card.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=5)
    _entry(tab_desc, v_name).grid(row=0, column=1, sticky="ew", pady=5, ipady=4)
    ttk.Label(tab_desc, text="当前版本号:", style="Card.TLabel").grid(row=0, column=2, sticky="w", padx=(14, 8), pady=5)
    _entry(tab_desc, v_version).grid(row=0, column=3, sticky="ew", pady=5, ipady=4)

    ttk.Label(tab_desc, text="作者名称:", style="Card.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=5)
    _entry(tab_desc, v_author).grid(row=1, column=1, sticky="ew", pady=5, ipady=4)
    ttk.Label(tab_desc, text="推荐玩家:", style="Card.TLabel").grid(row=1, column=2, sticky="w", padx=(14, 8), pady=5)
    _entry(tab_desc, v_players).grid(row=1, column=3, sticky="ew", pady=5, ipady=4)

    ttk.Checkbutton(
        tab_desc,
        text="一键发布时自动滚动版本号（1.0.0 → 1.0.1，仅发布成功后递增）",
        variable=v_auto_bump,
        style="Card.TCheckbutton",
    ).grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 8))

    ttk.Label(tab_desc, text="地图描述:", style="Card.TLabel").grid(row=3, column=0, sticky="nw", padx=(0, 8), pady=5)
    txt_desc = tk.Text(
        tab_desc,
        height=10,
        bg=BG_INPUT,
        fg=FG_TEXT,
        insertbackground="#FFFFFF",
        relief="flat",
        font=("Microsoft YaHei UI", 9),
        wrap="word",
    )
    txt_desc.grid(row=3, column=1, columnspan=3, sticky="nsew", pady=5)
    txt_desc.insert("1.0", meta.description)
    tab_desc.rowconfigure(3, weight=1)

    # ════════════════════════════════════════════════════════════════════════
    # Tab 2: 选项与环境（完全对应地图属性 -> 选项）
    # ════════════════════════════════════════════════════════════════════════
    tab_opt = ttk.Frame(nb, style="Card.TFrame", padding=14)
    nb.add(tab_opt, text=" 选项与环境 ")
    tab_opt.columnconfigure(0, weight=1)
    tab_opt.columnconfigure(1, weight=1)

    v_opt_hide_mm = tk.BooleanVar(value=meta.hide_minimap)
    v_opt_fog_mm = tk.BooleanVar(value=meta.masked_areas_partially_visible)
    v_opt_cliff = tk.BooleanVar(value=meta.show_water_waves_cliff)
    v_opt_rolling = tk.BooleanVar(value=meta.show_water_waves_rolling)
    v_opt_item_cls = tk.BooleanVar(value=meta.use_item_classification)
    v_opt_forces = tk.BooleanVar(value=meta.custom_forces)
    v_opt_fixed = tk.BooleanVar(value=meta.fixed_player_settings)
    v_gds = tk.StringVar(value=GAME_DATA_SET_LABELS.get(meta.game_data_set, GAME_DATA_SET_LABELS[2]))

    v_use_fog = tk.BooleanVar(value=meta.use_terrain_fog)
    v_fog_style = tk.StringVar(value=FOG_STYLE_LABELS.get(meta.fog_style, "直线"))
    v_fog_z1 = tk.StringVar(value=f"{meta.fog_z_start:.2f}")
    v_fog_z2 = tk.StringVar(value=f"{meta.fog_z_end:.2f}")
    v_fog_den = tk.StringVar(value=f"{meta.fog_density:.2f}")
    fog_rgba = list(meta.fog_color)

    v_use_weather = tk.BooleanVar(value=meta.use_global_weather)
    weather_map = {f"{name} ({code})": code for code, name in WEATHER_PRESETS}
    weather_rev = {code: f"{name} ({code})" for code, name in WEATHER_PRESETS}
    v_weather = tk.StringVar(value=weather_rev.get(meta.global_weather, list(weather_map.keys())[0]))

    v_use_sound = tk.BooleanVar(value=meta.use_custom_sound_env)
    v_sound = tk.StringVar(value=meta.sound_env or "山峰")

    v_use_light = tk.BooleanVar(value=meta.use_custom_light_env)
    light_map = {f"{name} ({code})": code for code, name in LIGHTING_PRESETS}
    light_rev = {code: f"{name} ({code})" for code, name in LIGHTING_PRESETS}
    v_light = tk.StringVar(value=light_rev.get(meta.light_env, list(light_map.keys())[0]))

    v_use_water = tk.BooleanVar(value=meta.use_water_color)
    water_rgba = list(meta.water_color)

    # 左列：地图选项复选框
    left_opt = ttk.Frame(tab_opt, style="Card.TFrame")
    left_opt.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
    ttk.Label(left_opt, text="地图选项", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
    for lbl, var in (
        ("关闭预览图", v_opt_hide_mm),
        ("显示小地图地形（迷雾区域显示地形）", v_opt_fog_mm),
        ("显示悬崖水波", v_opt_cliff),
        ("显示海岸水波", v_opt_rolling),
        ("使用物品分类系统", v_opt_item_cls),
        ("使用自定义队伍", v_opt_forces),
        ("固定玩家设置", v_opt_fixed),
    ):
        ttk.Checkbutton(left_opt, text=lbl, variable=var, style="Card.TCheckbutton").pack(anchor="w", pady=3)

    gds_row = ttk.Frame(left_opt, style="Card.TFrame")
    gds_row.pack(fill="x", pady=(12, 0))
    ttk.Label(gds_row, text="游戏数据设置:", style="Card.TLabel").pack(side="left", padx=(0, 6))
    ttk.Combobox(
        gds_row,
        textvariable=v_gds,
        values=list(GAME_DATA_SET_LABELS.values()),
        state="readonly",
        style="Dark.TCombobox",
    ).pack(side="left", fill="x", expand=True)

    # 右列：地形迷雾
    right_fog = ttk.Frame(tab_opt, style="Card.TFrame")
    right_fog.grid(row=0, column=1, sticky="nsew")
    right_fog.columnconfigure(1, weight=1)
    ttk.Checkbutton(right_fog, text="使用地形迷雾", variable=v_use_fog, style="Card.TCheckbutton").grid(
        row=0, column=0, columnspan=2, sticky="w", pady=(0, 6)
    )
    ttk.Label(right_fog, text="样式:", style="Card.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=3)
    ttk.Combobox(
        right_fog,
        textvariable=v_fog_style,
        values=list(FOG_STYLE_LABELS.values()),
        state="readonly",
        style="Dark.TCombobox",
    ).grid(row=1, column=1, sticky="ew", pady=3)

    for r_idx, (lbl, var) in enumerate((("Z轴始:", v_fog_z1), ("Z轴末:", v_fog_z2), ("密度:", v_fog_den)), start=2):
        ttk.Label(right_fog, text=lbl, style="Card.TLabel").grid(row=r_idx, column=0, sticky="w", padx=(0, 8), pady=3)
        _entry(right_fog, var).grid(row=r_idx, column=1, sticky="ew", pady=3, ipady=3)

    ttk.Label(right_fog, text="迷雾颜色:", style="Card.TLabel").grid(row=5, column=0, sticky="w", padx=(0, 8), pady=4)
    fog_color_box = ttk.Frame(right_fog, style="Card.TFrame")
    fog_color_box.grid(row=5, column=1, sticky="ew", pady=4)
    lbl_fog_swatch = tk.Label(fog_color_box, text="", bg=_rgba_to_hex(tuple(fog_rgba)), width=6, relief="solid", bd=1)
    lbl_fog_swatch.pack(side="left", padx=(0, 8))

    def pick_fog_color() -> None:
        rgb, hex_c = colorchooser.askcolor(color=_rgba_to_hex(tuple(fog_rgba)), parent=win, title="选择地形迷雾颜色")
        if rgb and hex_c:
            fog_rgba[0], fog_rgba[1], fog_rgba[2] = int(rgb[0]), int(rgb[1]), int(rgb[2])
            lbl_fog_swatch.configure(bg=hex_c)

    _make_btn(fog_color_box, "设置颜色", pick_fog_color, padx=10, pady=3).pack(side="left")

    # 下半区：气候 / 音效 / 光照 / 水色
    env_box = ttk.Frame(tab_opt, style="Card.TFrame")
    env_box.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(14, 0))
    env_box.columnconfigure(1, weight=1)

    ttk.Label(env_box, text="环境与气候设置", style="Section.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

    ttk.Checkbutton(env_box, text="使用全球气候", variable=v_use_weather, style="Card.TCheckbutton").grid(
        row=1, column=0, sticky="w", padx=(0, 12), pady=4
    )
    ttk.Combobox(env_box, textvariable=v_weather, values=list(weather_map.keys()), style="Dark.TCombobox").grid(
        row=1, column=1, sticky="ew", pady=4
    )

    ttk.Checkbutton(env_box, text="自定义环境音效", variable=v_use_sound, style="Card.TCheckbutton").grid(
        row=2, column=0, sticky="w", padx=(0, 12), pady=4
    )
    ttk.Combobox(env_box, textvariable=v_sound, values=list(SOUND_ENV_PRESETS), style="Dark.TCombobox").grid(
        row=2, column=1, sticky="ew", pady=4
    )

    ttk.Checkbutton(env_box, text="自定义光照环境", variable=v_use_light, style="Card.TCheckbutton").grid(
        row=3, column=0, sticky="w", padx=(0, 12), pady=4
    )
    ttk.Combobox(
        env_box, textvariable=v_light, values=list(light_map.keys()), state="readonly", style="Dark.TCombobox"
    ).grid(row=3, column=1, sticky="ew", pady=4)

    ttk.Checkbutton(env_box, text="设置水颜色", variable=v_use_water, style="Card.TCheckbutton").grid(
        row=4, column=0, sticky="w", padx=(0, 12), pady=4
    )
    water_color_box = ttk.Frame(env_box, style="Card.TFrame")
    water_color_box.grid(row=4, column=1, sticky="w", pady=4)
    lbl_water_swatch = tk.Label(water_color_box, text="", bg=_rgba_to_hex(tuple(water_rgba)), width=6, relief="solid", bd=1)
    lbl_water_swatch.pack(side="left", padx=(0, 8))

    def pick_water_color() -> None:
        rgb, hex_c = colorchooser.askcolor(color=_rgba_to_hex(tuple(water_rgba)), parent=win, title="选择水面颜色")
        if rgb and hex_c:
            water_rgba[0], water_rgba[1], water_rgba[2] = int(rgb[0]), int(rgb[1]), int(rgb[2])
            lbl_water_swatch.configure(bg=hex_c)

    _make_btn(water_color_box, "设置颜色", pick_water_color, padx=10, pady=3).pack(side="left")

    def reset_options_default() -> None:
        v_opt_hide_mm.set(False)
        v_opt_fog_mm.set(True)
        v_opt_cliff.set(True)
        v_opt_rolling.set(True)
        v_opt_item_cls.set(False)
        v_gds.set(GAME_DATA_SET_LABELS[2])
        v_use_fog.set(False)
        v_fog_style.set("直线")
        v_fog_z1.set("3000.00")
        v_fog_z2.set("5000.00")
        v_fog_den.set("0.50")
        fog_rgba[:] = [0, 0, 0, 255]
        lbl_fog_swatch.configure(bg="#000000")
        v_use_weather.set(False)
        v_use_sound.set(False)
        v_use_light.set(False)
        v_use_water.set(False)
        water_rgba[:] = [255, 255, 255, 255]
        lbl_water_swatch.configure(bg="#FFFFFF")

    _make_btn(tab_opt, "重设为默认选项", reset_options_default, padx=10, pady=5).grid(
        row=2, column=0, sticky="w", pady=(14, 0)
    )

    # ════════════════════════════════════════════════════════════════════════
    # Tab 3: 载入画面（完全对应地图属性 -> 载入画面）
    # ════════════════════════════════════════════════════════════════════════
    tab_load = ttk.Frame(nb, style="Card.TFrame", padding=14)
    nb.add(tab_load, text=" 载入画面 ")
    tab_load.columnconfigure(1, weight=1)

    v_lmode = tk.StringVar(value=meta.loading_mode or "default")
    camp_map = {label: idx for idx, label in CAMPAIGN_LOADING_SCREENS}
    camp_rev = {idx: label for idx, label in CAMPAIGN_LOADING_SCREENS}
    v_lcamp = tk.StringVar(value=camp_rev.get(meta.loading_index, "教程01"))
    v_lpath = tk.StringVar(value=meta.loading_path)
    v_ltitle = tk.StringVar(value=meta.loading_title or meta.real_name)
    v_lsub = tk.StringVar(value=meta.loading_subtitle)

    ttk.Label(tab_load, text="地图载入画面背景", style="Section.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

    tk.Radiobutton(
        tab_load, text="使用默认背景", variable=v_lmode, value="default",
        bg=BG_CARD, fg=FG_TEXT, selectcolor=BG_INPUT, activebackground=BG_CARD, activeforeground="#FFFFFF",
    ).grid(row=1, column=0, sticky="w", pady=3)

    tk.Radiobutton(
        tab_load, text="使用战役背景", variable=v_lmode, value="campaign",
        bg=BG_CARD, fg=FG_TEXT, selectcolor=BG_INPUT, activebackground=BG_CARD, activeforeground="#FFFFFF",
    ).grid(row=2, column=0, sticky="w", pady=3)
    ttk.Combobox(
        tab_load, textvariable=v_lcamp, values=list(camp_map.keys()), state="readonly", style="Dark.TCombobox"
    ).grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=3)

    tk.Radiobutton(
        tab_load, text="使用导入文件", variable=v_lmode, value="custom",
        bg=BG_CARD, fg=FG_TEXT, selectcolor=BG_INPUT, activebackground=BG_CARD, activeforeground="#FFFFFF",
    ).grid(row=3, column=0, sticky="w", pady=3)
    imported_files = _scan_imported_loading_files(cfg)
    ttk.Combobox(tab_load, textvariable=v_lpath, values=imported_files, style="Dark.TCombobox").grid(
        row=3, column=1, sticky="ew", padx=(8, 0), pady=3
    )

    ttk.Label(tab_load, text="载入画面标题:", style="Card.TLabel").grid(row=4, column=0, sticky="w", pady=(10, 4))
    _entry(tab_load, v_ltitle).grid(row=4, column=1, sticky="ew", padx=(8, 0), pady=(10, 4), ipady=4)

    ttk.Label(tab_load, text="载入画面子标题:", style="Card.TLabel").grid(row=5, column=0, sticky="w", pady=4)
    _entry(tab_load, v_lsub).grid(row=5, column=1, sticky="ew", padx=(8, 0), pady=4, ipady=4)

    ttk.Label(tab_load, text="载入画面文本说明:", style="Card.TLabel").grid(row=6, column=0, sticky="nw", pady=4)
    txt_ltext = tk.Text(
        tab_load,
        height=8,
        bg=BG_INPUT,
        fg=FG_TEXT,
        insertbackground="#FFFFFF",
        relief="flat",
        font=("Microsoft YaHei UI", 9),
        wrap="word",
    )
    txt_ltext.grid(row=6, column=1, sticky="nsew", padx=(8, 0), pady=4)
    txt_ltext.insert("1.0", meta.loading_text)
    tab_load.rowconfigure(6, weight=1)

    def reset_loading_default() -> None:
        v_lmode.set("default")
        v_lcamp.set("教程01")
        v_lpath.set("")
        v_ltitle.set(v_name.get().strip() or cfg.map_name)
        v_lsub.set("")
        txt_ltext.delete("1.0", "end")

    _make_btn(tab_load, "重设为默认值载入画面", reset_loading_default, padx=10, pady=5).grid(
        row=7, column=0, sticky="w", pady=(10, 0)
    )

    # ════════════════════════════════════════════════════════════════════════
    # Tab 4: 玩家属性 (1~12)
    # ════════════════════════════════════════════════════════════════════════
    tab_players = ttk.Frame(nb, style="Card.TFrame", padding=12)
    nb.add(tab_players, text=" 玩家属性 (1~12) ")
    tab_players.columnconfigure(1, weight=2)
    tab_players.columnconfigure(3, weight=1)
    tab_players.columnconfigure(4, weight=1)

    for text, col in (("#", 0), ("玩家名字", 1), ("颜色", 2), ("种族", 3), ("控制者", 4), ("固定开始点", 5)):
        ttk.Label(tab_players, text=text, style="Section.TLabel").grid(
            row=0, column=col, sticky="w" if col in (0, 1) else "", padx=6, pady=(0, 6)
        )

    race_choices = [RACE_LABELS[k] for k in (1, 2, 3, 4, 0)]
    ctrl_choices = [CONTROLLER_LABELS[k] for k in (0, 1, 2, 3, 4)]
    player_vars: List[Tuple[tk.StringVar, tk.StringVar, tk.StringVar, tk.BooleanVar, float, float]] = []
    slots = meta.player_slots if len(meta.player_slots) == 12 else default_player_slots()

    for idx, p in enumerate(slots):
        r = idx + 1
        ttk.Label(tab_players, text=str(idx + 1), style="Card.TLabel").grid(row=r, column=0, padx=6, pady=2)
        vn = tk.StringVar(value=p.name or f"玩家 {idx + 1}")
        vr = tk.StringVar(value=RACE_LABELS.get(p.race, "人族"))
        vc = tk.StringVar(value=CONTROLLER_LABELS.get(p.controller, "没有"))
        vf = tk.BooleanVar(value=p.fixed_start)

        _entry(tab_players, vn).grid(row=r, column=1, sticky="ew", padx=4, pady=2, ipady=2)
        tk.Label(tab_players, text="", bg=WAR3_PLAYER_COLORS[idx], width=5, height=1, relief="solid", bd=1).grid(
            row=r, column=2, padx=6, pady=2
        )
        ttk.Combobox(tab_players, textvariable=vr, values=race_choices, state="readonly", style="Dark.TCombobox", width=11).grid(
            row=r, column=3, sticky="ew", padx=4, pady=2
        )
        ttk.Combobox(tab_players, textvariable=vc, values=ctrl_choices, state="readonly", style="Dark.TCombobox", width=9).grid(
            row=r, column=4, sticky="ew", padx=4, pady=2
        )
        ttk.Checkbutton(tab_players, variable=vf, style="Card.TCheckbutton").grid(row=r, column=5, padx=6, pady=2)
        player_vars.append((vn, vr, vc, vf, p.start_x, p.start_y))

    def reset_players_default() -> None:
        for i, dp in enumerate(default_player_slots()):
            vn, vr, vc, vf, _, _ = player_vars[i]
            vn.set(dp.name)
            vr.set(RACE_LABELS[dp.race])
            vc.set(CONTROLLER_LABELS[dp.controller])
            vf.set(dp.fixed_start)

    def preset_4p_coop() -> None:
        for i in range(12):
            vn, vr, vc, vf, _, _ = player_vars[i]
            if i < 4:
                vn.set(f"玩家 {i + 1}")
                vr.set("人族")
                vc.set("用户")
                vf.set(True)
            elif i == 11:
                vn.set("进攻怪物")
                vr.set("不死族")
                vc.set("电脑")
                vf.set(True)
            else:
                vc.set("没有")
                vf.set(False)
        _apply_preset_coop_vs_ai()

    p_btn_bar = ttk.Frame(tab_players, style="Card.TFrame")
    p_btn_bar.grid(row=13, column=0, columnspan=6, sticky="ew", pady=(10, 0))
    _make_btn(p_btn_bar, "重设玩家到默认设置", reset_players_default).pack(side="left", padx=(0, 8))
    _make_btn(p_btn_bar, "预设: 4人合作 + 12楼敌人电脑", preset_4p_coop).pack(side="left")

    # ════════════════════════════════════════════════════════════════════════
    # Tab 5: 队伍设置（动态增删/排序 1~12 队 + 严格互斥 + 与玩家属性联动 + WE 同盟级联）
    # ════════════════════════════════════════════════════════════════════════
    tab_teams = ttk.Frame(nb, style="Card.TFrame", padding=12)
    nb.add(tab_teams, text=" 队伍设置 ")

    team_top_bar = ttk.Frame(tab_teams, style="Card.TFrame")
    team_top_bar.pack(fill="x", pady=(0, 6))
    ttk.Checkbutton(
        team_top_bar,
        text="使用自定义队伍",
        variable=v_opt_forces,
        style="Card.TCheckbutton",
    ).pack(side="left", padx=(0, 12))
    chk_fixed_players = ttk.Checkbutton(
        team_top_bar,
        text="固定玩家设置（房间锁定队伍/颜色/种族）",
        variable=v_opt_fixed,
        style="Card.TCheckbutton",
    )
    chk_fixed_players.pack(side="left")

    team_hint_bar = ttk.Frame(tab_teams, style="Card.TFrame")
    team_hint_bar.pack(fill="x", pady=(0, 6))
    lbl_team_count = ttk.Label(
        team_hint_bar,
        text="当前 1 / 12 个队伍（每个已启用玩家仅属 1 队，支持自由新增、删除与上下排序）",
        style="Muted.TLabel",
    )
    lbl_team_count.pack(side="left")

    # 可滚动队伍卡片列表容器
    team_scroll_wrap = ttk.Frame(tab_teams, style="Card.TFrame")
    team_scroll_wrap.pack(fill="both", expand=True)
    team_canvas = tk.Canvas(team_scroll_wrap, bg=BG_CARD, highlightthickness=0, bd=0)
    team_ysb = ttk.Scrollbar(team_scroll_wrap, orient="vertical", command=team_canvas.yview)
    team_list_inner = ttk.Frame(team_canvas, style="Card.TFrame")
    team_canvas_win = team_canvas.create_window((0, 0), window=team_list_inner, anchor="nw")
    team_canvas.configure(yscrollcommand=team_ysb.set)
    team_canvas.pack(side="left", fill="both", expand=True)
    team_ysb.pack(side="right", fill="y")

    def _on_team_inner_cfg(_e=None) -> None:
        team_canvas.configure(scrollregion=team_canvas.bbox("all"))

    def _on_team_canvas_cfg(e) -> None:
        team_canvas.itemconfigure(team_canvas_win, width=e.width)

    team_list_inner.bind("<Configure>", _on_team_inner_cfg)
    team_canvas.bind("<Configure>", _on_team_canvas_cfg)

    def _on_team_mousewheel(e) -> None:
        if nb.select() == str(tab_teams):
            team_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")

    team_canvas.bind_all("<MouseWheel>", _on_team_mousewheel, add="+")

    team_vars: List[Tuple[tk.StringVar, List[tk.BooleanVar], tk.BooleanVar, tk.BooleanVar, tk.BooleanVar, tk.BooleanVar, tk.BooleanVar]] = []
    team_widget_groups: List[Dict[str, object]] = []

    def _get_active_player_nums() -> List[int]:
        nums: List[int] = []
        for idx, (_vn, _vr, vc, _vf, _sx, _sy) in enumerate(player_vars, start=1):
            if CONTROLLER_NAME_TO_ID.get(vc.get(), 0) != 0:
                nums.append(idx)
        return nums or [1]

    def _snapshot_teams() -> List[TeamSlot]:
        snaps: List[TeamSlot] = []
        for idx, (vt_name, mvars, vt_allied, vt_vic, vt_vis, vt_ctrl, vt_adv) in enumerate(team_vars):
            members = [p_num for p_num, mv in enumerate(mvars, start=1) if mv.get()]
            snaps.append(
                TeamSlot(
                    name=vt_name.get().strip() or f"队伍 {idx + 1}",
                    players=members,
                    allied=bool(vt_allied.get()),
                    allied_victory=bool(vt_vic.get()),
                    share_vision=bool(vt_vis.get()),
                    share_unit_control=bool(vt_ctrl.get()),
                    share_adv_control=bool(vt_adv.get()),
                )
            )
        return snaps

    def _refresh_team_ui_states(*_args) -> None:
        custom_on = bool(v_opt_forces.get())
        chk_fixed_players.configure(state="normal" if custom_on else "disabled")
        btn_add_team.configure(state="normal" if (custom_on and len(team_vars) < 12) else "disabled")
        lbl_team_count.configure(
            text=f"当前 {len(team_vars)} / 12 个队伍（每个已启用玩家仅属 1 队，未在「玩家属性」启用的槽位自动灰显锁定）"
        )
        active_set = set(_get_active_player_nums())

        if team_vars:
            seen: set[int] = set()
            for _vt_name, mvars, *_rest in team_vars:
                for p_num, mv in enumerate(mvars, start=1):
                    if p_num not in active_set:
                        if mv.get():
                            mv.set(False)
                    elif mv.get():
                        if p_num in seen:
                            mv.set(False)
                        else:
                            seen.add(p_num)
            for p_num in sorted(active_set - seen):
                team_vars[0][1][p_num - 1].set(True)

        total = len(team_widget_groups)
        for t_idx, grp in enumerate(team_widget_groups):
            _vt_name, _mvars, vt_allied, vt_vic, vt_vis, vt_ctrl, vt_adv = team_vars[t_idx]
            ent_name: tk.Entry = grp["ent_name"]  # type: ignore[assignment]
            chk_allied: ttk.Checkbutton = grp["chk_allied"]  # type: ignore[assignment]
            chk_vic: ttk.Checkbutton = grp["chk_vic"]  # type: ignore[assignment]
            chk_vis: ttk.Checkbutton = grp["chk_vis"]  # type: ignore[assignment]
            chk_ctrl: ttk.Checkbutton = grp["chk_ctrl"]  # type: ignore[assignment]
            chk_adv: ttk.Checkbutton = grp["chk_adv"]  # type: ignore[assignment]
            mem_chks: List[ttk.Checkbutton] = grp["mem_chks"]  # type: ignore[assignment]
            btn_up: tk.Button = grp["btn_up"]  # type: ignore[assignment]
            btn_dn: tk.Button = grp["btn_dn"]  # type: ignore[assignment]
            btn_del: tk.Button = grp["btn_del"]  # type: ignore[assignment]

            ent_name.configure(state="normal" if custom_on else "disabled")
            chk_allied.configure(state="normal" if custom_on else "disabled")
            btn_up.configure(state="normal" if (custom_on and t_idx > 0) else "disabled")
            btn_dn.configure(state="normal" if (custom_on and t_idx < total - 1) else "disabled")
            btn_del.configure(state="normal" if (custom_on and total > 1) else "disabled")

            allied_on = custom_on and bool(vt_allied.get())
            if not vt_allied.get():
                if vt_vic.get():
                    vt_vic.set(False)
                if vt_vis.get():
                    vt_vis.set(False)
                if vt_ctrl.get():
                    vt_ctrl.set(False)
                if vt_adv.get():
                    vt_adv.set(False)
            ctrl_on = allied_on and bool(vt_ctrl.get())
            if not vt_ctrl.get() and vt_adv.get():
                vt_adv.set(False)

            chk_vic.configure(state="normal" if allied_on else "disabled")
            chk_vis.configure(state="normal" if allied_on else "disabled")
            chk_ctrl.configure(state="normal" if allied_on else "disabled")
            chk_adv.configure(state="normal" if ctrl_on else "disabled")

            for p_num, cb in enumerate(mem_chks, start=1):
                is_active = p_num in active_set
                cb.configure(state="normal" if (custom_on and is_active) else "disabled")

    def _on_toggle_member(target_team: int, p_num: int) -> None:
        mv = team_vars[target_team][1][p_num - 1]
        if mv.get():
            for other_idx in range(len(team_vars)):
                if other_idx != target_team:
                    team_vars[other_idx][1][p_num - 1].set(False)
        else:
            if not any(team_vars[i][1][p_num - 1].get() for i in range(len(team_vars))):
                mv.set(True)

    def _rebuild_team_cards(slots_list: List[TeamSlot]) -> None:
        for child in team_list_inner.winfo_children():
            child.destroy()
        team_vars.clear()
        team_widget_groups.clear()

        if not slots_list:
            slots_list = [TeamSlot(name="队伍 1", players=_get_active_player_nums())]
        slots_list = slots_list[:12]

        assigned: set[int] = set()
        for t_idx, t_obj in enumerate(slots_list):
            card = ttk.Frame(team_list_inner, style="TFrame", padding=8)
            card.pack(fill="x", pady=4)

            top_row = ttk.Frame(card)
            top_row.pack(fill="x", pady=(0, 6))
            ttk.Label(top_row, text=f"队伍 {t_idx + 1}:", style="TLabel").pack(side="left", padx=(0, 6))
            vt_name = tk.StringVar(value=t_obj.name or f"队伍 {t_idx + 1}")
            ent_name = _entry(top_row, vt_name)
            ent_name.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=2)

            vt_allied = tk.BooleanVar(value=t_obj.allied)
            vt_vic = tk.BooleanVar(value=t_obj.allied_victory if t_obj.allied else False)
            vt_vis = tk.BooleanVar(value=t_obj.share_vision if t_obj.allied else False)
            vt_ctrl = tk.BooleanVar(value=t_obj.share_unit_control if t_obj.allied else False)
            vt_adv = tk.BooleanVar(value=t_obj.share_adv_control if (t_obj.allied and t_obj.share_unit_control) else False)

            chk_allied = ttk.Checkbutton(
                top_row, text="结盟", variable=vt_allied, style="Card.TCheckbutton", command=_refresh_team_ui_states
            )
            chk_vic = ttk.Checkbutton(top_row, text="结盟胜利", variable=vt_vic, style="Card.TCheckbutton")
            chk_vis = ttk.Checkbutton(top_row, text="共享视野", variable=vt_vis, style="Card.TCheckbutton")
            chk_ctrl = ttk.Checkbutton(
                top_row, text="共享控制", variable=vt_ctrl, style="Card.TCheckbutton", command=_refresh_team_ui_states
            )
            chk_adv = ttk.Checkbutton(top_row, text="高级共享", variable=vt_adv, style="Card.TCheckbutton")
            for cb in (chk_allied, chk_vic, chk_vis, chk_ctrl, chk_adv):
                cb.pack(side="left", padx=3)

            btn_del = _make_btn(
                top_row, "删除", lambda i=t_idx: _delete_team(i), bg="#7F1D1D", fg="#FCA5A5", padx=6, pady=2
            )
            btn_dn = _make_btn(top_row, "↓", lambda i=t_idx: _move_team(i, 1), padx=5, pady=2)
            btn_up = _make_btn(top_row, "↑", lambda i=t_idx: _move_team(i, -1), padx=5, pady=2)
            btn_del.pack(side="right", padx=(4, 0))
            btn_dn.pack(side="right", padx=(2, 0))
            btn_up.pack(side="right", padx=(6, 0))

            mem_row = ttk.Frame(card)
            mem_row.pack(fill="x")
            ttk.Label(mem_row, text="成员:", style="TLabel").pack(side="left", padx=(0, 6))
            mem_set = set()
            for p_num in t_obj.players:
                if 1 <= p_num <= 12 and p_num not in assigned:
                    mem_set.add(p_num)
                    assigned.add(p_num)

            mvars: List[tk.BooleanVar] = []
            mem_chks: List[ttk.Checkbutton] = []
            for p_num in range(1, 13):
                p_cell = ttk.Frame(mem_row)
                p_cell.pack(side="left", padx=2)
                tk.Label(p_cell, text="", bg=WAR3_PLAYER_COLORS[p_num - 1], width=1, height=1).pack(
                    side="left", padx=(0, 1)
                )
                mv = tk.BooleanVar(value=(p_num in mem_set))
                cb = ttk.Checkbutton(
                    p_cell,
                    text=str(p_num),
                    variable=mv,
                    style="Card.TCheckbutton",
                    command=lambda ti=t_idx, pn=p_num: _on_toggle_member(ti, pn),
                )
                cb.pack(side="left")
                mvars.append(mv)
                mem_chks.append(cb)

            team_vars.append((vt_name, mvars, vt_allied, vt_vic, vt_vis, vt_ctrl, vt_adv))
            team_widget_groups.append(
                {
                    "ent_name": ent_name,
                    "chk_allied": chk_allied,
                    "chk_vic": chk_vic,
                    "chk_vis": chk_vis,
                    "chk_ctrl": chk_ctrl,
                    "chk_adv": chk_adv,
                    "mem_chks": mem_chks,
                    "btn_up": btn_up,
                    "btn_dn": btn_dn,
                    "btn_del": btn_del,
                }
            )

        _refresh_team_ui_states()
        team_canvas.update_idletasks()
        team_canvas.configure(scrollregion=team_canvas.bbox("all"))

    def _add_team() -> None:
        snaps = _snapshot_teams()
        if len(snaps) >= 12:
            return
        v_opt_forces.set(True)
        snaps.append(TeamSlot(name=f"队伍 {len(snaps) + 1}", players=[]))
        _rebuild_team_cards(snaps)
        team_canvas.yview_moveto(1.0)

    def _delete_team(idx: int) -> None:
        snaps = _snapshot_teams()
        if len(snaps) <= 1 or not (0 <= idx < len(snaps)):
            return
        removed = snaps.pop(idx)
        if removed.players:
            snaps[0].players = sorted(set(snaps[0].players) | set(removed.players))
        _rebuild_team_cards(snaps)

    def _move_team(idx: int, delta: int) -> None:
        snaps = _snapshot_teams()
        target = idx + delta
        if not (0 <= idx < len(snaps) and 0 <= target < len(snaps)):
            return
        snaps[idx], snaps[target] = snaps[target], snaps[idx]
        _rebuild_team_cards(snaps)

    def _apply_preset_coop_vs_ai() -> None:
        v_opt_forces.set(True)
        v_opt_fixed.set(True)
        users: List[int] = []
        ais: List[int] = []
        for idx, (_vn, _vr, vc, _vf, _sx, _sy) in enumerate(player_vars, start=1):
            cid = CONTROLLER_NAME_TO_ID.get(vc.get(), 0)
            if cid == 1:
                users.append(idx)
            elif cid != 0:
                ais.append(idx)
        preset_teams: List[TeamSlot] = []
        if users:
            preset_teams.append(
                TeamSlot(
                    name="玩家阵营",
                    players=users,
                    allied=True,
                    allied_victory=True,
                    share_vision=True,
                )
            )
        if ais:
            preset_teams.append(
                TeamSlot(
                    name="敌方电脑",
                    players=ais,
                    allied=True,
                    share_vision=True,
                )
            )
        if not preset_teams:
            preset_teams.append(TeamSlot(name="队伍 1", players=_get_active_player_nums(), allied=True, allied_victory=True, share_vision=True))
        _rebuild_team_cards(preset_teams)

    def _apply_preset_all_team1() -> None:
        v_opt_forces.set(True)
        _rebuild_team_cards(
            [
                TeamSlot(
                    name="队伍 1",
                    players=_get_active_player_nums(),
                    allied=True,
                    allied_victory=True,
                    share_vision=True,
                )
            ]
        )

    _make_btn(team_top_bar, "全部归入队伍 1", _apply_preset_all_team1, padx=8, pady=3).pack(side="right", padx=(4, 0))
    _make_btn(team_top_bar, "预设: 玩家同盟 vs 电脑", _apply_preset_coop_vs_ai, bg=ACCENT_BLUE, padx=8, pady=3).pack(
        side="right", padx=(4, 0)
    )
    btn_add_team = _make_btn(team_top_bar, "＋ 新增队伍", _add_team, bg=ACCENT_GREEN, padx=8, pady=3)
    btn_add_team.pack(side="right")

    initial_teams = list(meta.team_slots) or [TeamSlot(name="队伍 1", players=_get_active_player_nums())]
    _rebuild_team_cards(initial_teams)

    v_opt_forces.trace_add("write", _refresh_team_ui_states)
    nb.bind("<<NotebookTabChanged>>", _refresh_team_ui_states)

    # ════════════════════════════════════════════════════════════════════════
    # Tab 6: 游戏界面 (war3mapSkin.txt)
    # ════════════════════════════════════════════════════════════════════════
    tab_skin = ttk.Frame(nb, style="Card.TFrame", padding=12)
    nb.add(tab_skin, text=" 游戏界面 (Skin) ")

    v_use_skin = tk.BooleanVar(value=meta.use_custom_skin)
    v_skin_search = tk.StringVar(value="")
    default_skin_dict: Dict[str, str] = dict(DEFAULT_SKIN_ENTRIES)
    custom_skin_dict: Dict[str, str] = dict(meta.custom_skin)

    skin_top = ttk.Frame(tab_skin, style="Card.TFrame")
    skin_top.pack(fill="x", pady=(0, 6))
    ttk.Checkbutton(
        skin_top, text="使用自定义游戏界面 (war3mapSkin.txt)", variable=v_use_skin, style="Card.TCheckbutton"
    ).pack(side="left")
    ttk.Label(skin_top, text="筛选:", style="Card.TLabel").pack(side="right", padx=(8, 4))
    ent_search = _entry(skin_top, v_skin_search, width=22)
    ent_search.pack(side="right", ipady=2)

    tree_box = ttk.Frame(tab_skin, style="Card.TFrame")
    tree_box.pack(fill="both", expand=True)
    skin_tree = ttk.Treeview(
        tree_box, columns=("key", "val", "state"), show="headings", style="Skin.Treeview", selectmode="browse"
    )
    skin_tree.heading("key", text="名字 (原始键)")
    skin_tree.heading("val", text="值")
    skin_tree.heading("state", text="状态")
    skin_tree.column("key", width=210, anchor="w")
    skin_tree.column("val", width=460, anchor="w")
    skin_tree.column("state", width=80, anchor="center")
    ysb = ttk.Scrollbar(tree_box, orient="vertical", command=skin_tree.yview)
    skin_tree.configure(yscrollcommand=ysb.set)
    skin_tree.pack(side="left", fill="both", expand=True)
    ysb.pack(side="right", fill="y")

    def refresh_skin_tree(*_args) -> None:
        skin_tree.delete(*skin_tree.get_children())
        kw = v_skin_search.get().strip().lower()
        all_keys = list(default_skin_dict.keys())
        for k in sorted(custom_skin_dict.keys()):
            if k not in default_skin_dict:
                all_keys.append(k)
        for k in all_keys:
            is_mod = k in custom_skin_dict
            val = custom_skin_dict[k] if is_mod else default_skin_dict.get(k, "")
            if kw and (kw not in k.lower() and kw not in val.lower()):
                continue
            skin_tree.insert("", "end", iid=k, values=(k, val, "已修改" if is_mod else "默认"))

    v_skin_search.trace_add("write", refresh_skin_tree)

    def edit_selected_skin(_e=None) -> None:
        sel = skin_tree.selection()
        if not sel:
            return
        key = sel[0]
        cur_val = custom_skin_dict.get(key, default_skin_dict.get(key, ""))
        new_val = simpledialog.askstring("编辑游戏界面值", f"键名: {key}\n请输入新值:", initialvalue=cur_val, parent=win)
        if new_val is None:
            return
        v_use_skin.set(True)
        if new_val == default_skin_dict.get(key):
            custom_skin_dict.pop(key, None)
        else:
            custom_skin_dict[key] = new_val
        refresh_skin_tree()

    def add_custom_skin() -> None:
        key = simpledialog.askstring("新增游戏界面键", "请输入原始键名（如 CustomKey 或 Frame 名称）:", parent=win)
        if not key or not key.strip():
            return
        key = key.strip()
        val = simpledialog.askstring("设置键值", f"请输入 {key} 的值:", initialvalue=custom_skin_dict.get(key, ""), parent=win)
        if val is None:
            return
        v_use_skin.set(True)
        custom_skin_dict[key] = val
        refresh_skin_tree()

    def reset_selected_skin() -> None:
        sel = skin_tree.selection()
        if not sel:
            return
        custom_skin_dict.pop(sel[0], None)
        refresh_skin_tree()

    def clear_all_skin() -> None:
        if messagebox.askyesno("确认重设", "确定重设所有自定义游戏界面项为默认值？", parent=win):
            custom_skin_dict.clear()
            refresh_skin_tree()

    skin_tree.bind("<Double-Button-1>", edit_selected_skin)
    skin_btns = ttk.Frame(tab_skin, style="Card.TFrame")
    skin_btns.pack(fill="x", pady=(8, 0))
    _make_btn(skin_btns, "编辑值", edit_selected_skin, bg=ACCENT_BLUE).pack(side="left", padx=(0, 6))
    _make_btn(skin_btns, "新增自定义项...", add_custom_skin).pack(side="left", padx=(0, 6))
    _make_btn(skin_btns, "重设选中值", reset_selected_skin).pack(side="left", padx=(0, 6))
    _make_btn(skin_btns, "全部重设默认", clear_all_skin).pack(side="right")

    refresh_skin_tree()

    # ════════════════════════════════════════════════════════════════════════
    # 底部保存 / 取消
    # ════════════════════════════════════════════════════════════════════════
    def _safe_float(val: str, default: float) -> float:
        try:
            return float(val.strip())
        except Exception:
            return default

    def on_save() -> None:
        new_players: List[PlayerSlot] = []
        for i, (vn, vr, vc, vf, sx, sy) in enumerate(player_vars):
            new_players.append(
                PlayerSlot(
                    slot=i,
                    name=vn.get().strip() or f"玩家 {i + 1}",
                    race=RACE_NAME_TO_ID.get(vr.get(), 1),
                    controller=CONTROLLER_NAME_TO_ID.get(vc.get(), 0),
                    fixed_start=bool(vf.get()),
                    start_x=sx,
                    start_y=sy,
                )
            )
        if all(p.controller == 0 for p in new_players):
            messagebox.showwarning("玩家配置无效", "至少需要启用 1 个玩家（控制者不能全为「没有」）。", parent=win)
            return

        new_teams: List[TeamSlot] = []
        for vt_name, mvars, vt_allied, vt_vic, vt_vis, vt_ctrl, vt_adv in team_vars:
            members = [p_num for p_num, mv in enumerate(mvars, start=1) if mv.get()]
            if members:
                new_teams.append(
                    TeamSlot(
                        name=vt_name.get().strip() or f"队伍 {len(new_teams) + 1}",
                        players=members,
                        allied=bool(vt_allied.get()),
                        allied_victory=bool(vt_vic.get()),
                        share_vision=bool(vt_vis.get()),
                        share_unit_control=bool(vt_ctrl.get()),
                        share_adv_control=bool(vt_adv.get()),
                    )
                )

        w_sel = v_weather.get().strip()
        w_code = weather_map.get(w_sel, w_sel[:4] if len(w_sel) >= 4 else "RAhr")
        l_sel = v_light.get().strip()
        l_code = light_map.get(l_sel, l_sel[:1] if l_sel else "L")

        new_meta = ProjectMeta(
            real_name=v_name.get().strip() or cfg.map_name,
            version=v_version.get().strip() or "1.0.0",
            auto_bump_version=bool(v_auto_bump.get()),
            author=v_author.get().strip(),
            players=v_players.get().strip() or "1-4",
            description=txt_desc.get("1.0", "end").strip(),
            loading_mode=v_lmode.get(),
            loading_index=camp_map.get(v_lcamp.get(), -1) if v_lmode.get() == "campaign" else -1,
            loading_title=v_ltitle.get().strip() or v_name.get().strip() or cfg.map_name,
            loading_subtitle=v_lsub.get().strip(),
            loading_text=txt_ltext.get("1.0", "end").strip(),
            loading_path=v_lpath.get().strip(),
            custom_forces=bool(v_opt_forces.get()),
            fixed_player_settings=bool(v_opt_fixed.get()),
            hide_minimap=bool(v_opt_hide_mm.get()),
            masked_areas_partially_visible=bool(v_opt_fog_mm.get()),
            show_water_waves_cliff=bool(v_opt_cliff.get()),
            show_water_waves_rolling=bool(v_opt_rolling.get()),
            use_item_classification=bool(v_opt_item_cls.get()),
            game_data_set=GAME_DATA_SET_NAME_TO_ID.get(v_gds.get(), 2),
            use_terrain_fog=bool(v_use_fog.get()),
            fog_style=FOG_STYLE_NAME_TO_ID.get(v_fog_style.get(), 0),
            fog_z_start=_safe_float(v_fog_z1.get(), 3000.0),
            fog_z_end=_safe_float(v_fog_z2.get(), 5000.0),
            fog_density=_safe_float(v_fog_den.get(), 0.5),
            fog_color=(fog_rgba[0], fog_rgba[1], fog_rgba[2], fog_rgba[3]),
            use_global_weather=bool(v_use_weather.get()),
            global_weather=w_code,
            use_custom_sound_env=bool(v_use_sound.get()),
            sound_env=v_sound.get().strip(),
            use_custom_light_env=bool(v_use_light.get()),
            light_env=l_code,
            use_water_color=bool(v_use_water.get()),
            water_color=(water_rgba[0], water_rgba[1], water_rgba[2], water_rgba[3]),
            player_slots=new_players,
            team_slots=new_teams
            or [TeamSlot(name="队伍 1", players=[p.slot + 1 for p in new_players if p.controller != 0])],
            use_custom_skin=bool(v_use_skin.get()),
            custom_skin=dict(custom_skin_dict),
        )
        sync_map_meta(cfg, new_meta, on_log=on_log)
        win.destroy()

    btn_bar = ttk.Frame(outer)
    btn_bar.pack(fill="x", pady=(10, 0))
    _make_btn(
        btn_bar,
        "保存并同步到地图 (project.toml + w3i.ini + war3map.j + war3mapSkin.txt)",
        on_save,
        bg=ACCENT_GREEN,
        padx=14,
        pady=7,
    ).pack(side="left")
    _make_btn(btn_bar, "取消", win.destroy, padx=14, pady=7).pack(side="right")
