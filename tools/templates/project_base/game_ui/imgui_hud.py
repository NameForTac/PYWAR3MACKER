# -*- coding: utf-8 -*-
"""
game_ui/imgui_hud.py — 通用引擎框架层 Dear ImGui 魔兽重制版（Reforged）主 HUD 渲染器
当常驻 mmr_engine.dll (mmr_w3ui，兼容回退 war3_imgui.dll) 在 32 位魔兽实机激活时，由 CustomWar3HUD 自动挂载并接管：
1. 顶部居中一体化石雕顶栏（左 F9~F12 系统菜单 · 中央昼夜时钟 · 右侧金木资源条）
2. 底部居中一体化城堡石雕控制台（x=264..1656，零缝隙无缝拼接，左右两翼带城垛对称）：
   - 左翼：244×244 BLP 地形雷达小地图（含白色梯形镜头视口框 + 单位点位 + 拖拽/右键）+ 右侧 5 个竖排小地图功能键
   - 中左：透明 3D 原生动态大头像镂空石雕框 + 紧贴血/蓝条（打开模态弹窗自动隐藏防穿帮）
   - 中核：单位状态卡（名称/等级 + 紫色经验条 + 攻防三围 + Buff 图标条 / 地面掉落物预览）
   - 中右：2×3 标准方形背包物品栏（品质色框 + 传说流光 + 拖拽换格/右键拿起）
   - 右翼：4×3 标准方形技能指令栏（与左翼小地图等高对称 + 顺时针径向 CD + 快捷键角标 + 缺蓝染色）

纯通用引擎框架层（零 gameplay 业务耦合）。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from combat.c07_skill import SkillBook, TargetType
from combat.c08_caster import skill_caster
from core.m01_platform import cj, in_war3
from core.m04_object_manager import ObjectManager
from core.m05_timer import clock as logic_clock_ms
from core.m10_player import Player, get_player_message_log
from core.m12_unit import Unit
from core.m13_hero import Hero
from game_ui.war3_assets import (
    DEFAULT_BUFF_ICON,
    DEFAULT_EMPTY_SLOT_ICON,
    DEFAULT_HOTKEYS,
    WAR3_INFOCARD_ARMOR,
    WAR3_INFOCARD_ATK,
    WAR3_INFOCARD_ATTR,
    WAR3_INFOCARD_ATTR_AGI,
    WAR3_INFOCARD_ATTR_INT,
)
from game_ui.imgui_system_menus import ImGuiSystemMenusMixin, _GRAPHICS_DEFAULTS
from ui.u01_constants import format_big_number
from ui.u14_imgui_bridge import hex_to_abgr_u32, imgui_overlay

import os as _os

_WC3_COLOR_RE = re.compile(r"\|c[0-9a-fA-F]{8}|\|r")
_ENV_ASSETS_DIR = _os.environ.get("WAR3PY_ASSETS_DIR", "").strip()
_SKIN_DIR = (Path(_ENV_ASSETS_DIR) / "ui_skin") if _ENV_ASSETS_DIR else (Path(__file__).resolve().parent.parent / "assets" / "ui_skin")
_SKIN_TEX_CACHE: Dict[str, str] = {}
_SKIN_ATLAS_LOADED: bool = False
_SKIN_ATLAS_PATH: str = ""
_SKIN_ATLAS_UVS: Dict[str, List[float]] = {}


def _skin_tex(filename: str) -> str:
    cached = _SKIN_TEX_CACHE.get(filename)
    if cached is not None:
        return cached
    p = _SKIN_DIR / filename
    val = str(p) if p.is_file() else ""
    _SKIN_TEX_CACHE[filename] = val
    return val


def _skin_bg(filename: str) -> Dict[str, Any]:
    """优先返回单图集 UV（合批减少 DrawCall），图集不存在时退回单张 PNG。"""
    global _SKIN_ATLAS_LOADED, _SKIN_ATLAS_PATH, _SKIN_ATLAS_UVS
    if not _SKIN_ATLAS_LOADED:
        _SKIN_ATLAS_LOADED = True
        ap = _SKIN_DIR / "hud_skin_atlas.png"
        jp = _SKIN_DIR / "hud_skin_atlas.json"
        if ap.is_file() and jp.is_file():
            try:
                import json as _json

                data = _json.loads(jp.read_text(encoding="utf-8"))
                uvs = data.get("uvs")
                if isinstance(uvs, dict):
                    _SKIN_ATLAS_PATH = str(ap)
                    _SKIN_ATLAS_UVS = uvs
            except Exception:
                pass
    uv = _SKIN_ATLAS_UVS.get(filename)
    if _SKIN_ATLAS_PATH and uv:
        return {"bg_texture": _SKIN_ATLAS_PATH, "bg_uv": uv}
    return {"bg_texture": _skin_tex(filename)}

_RARITY_BORDER: Dict[int, str] = {
    1: "#8A8A99",
    2: "#4499FF",
    3: "#BB55FF",
    4: "#FF9922",
    5: "#FF4433",
}


def _strip_wc3_colors(text: str) -> str:
    if not text:
        return ""
    return _WC3_COLOR_RE.sub("", str(text))


class ImGuiBottomHUDRenderer(ImGuiSystemMenusMixin):
    """CustomWar3HUD 的原生 Dear ImGui 魔兽重制版主界面渲染器。"""

    WIN_TOP_MENU = "ig_hud_top_menu"
    WIN_TOP_CLOCK = "ig_hud_top_clock"
    WIN_TOP_RES = "ig_hud_top_res"
    WIN_HERO_BAR = "ig_hud_hero_bar"
    WIN_MINIMAP = "ig_hud_minimap"
    WIN_MM_BTNS = "ig_hud_mm_btns"
    WIN_PORTRAIT = "ig_hud_portrait"
    WIN_CENTER = "ig_hud_center"
    WIN_ITEMS = "ig_hud_items"
    WIN_SKILLS = "ig_hud_skills"
    WIN_SYS_MENU = "ig_sys_menu"
    WIN_SYS_CONFIRM = "ig_sys_confirm"
    WIN_MSG_LOG = "ig_msg_log"
    WIN_QUEST_LOG = "ig_quest_log"

    def __init__(self, hud: Any) -> None:
        self._hud = hud
        self._destroyed = False
        self._top_menu_sent = False
        self._minimap_win_sent = False
        self._last_minimap_widget_sig: Optional[tuple] = None
        self._mm_tick = 0
        self._top_tick = 0
        self._last_top_res_sig: Optional[tuple] = None
        self._last_clock_sec: int = -1
        self._hero_bar_units: List[Any] = []
        self._last_hero_bar_sig: Optional[tuple] = None
        self._last_center_sig: Optional[tuple] = None
        self._last_items_sig: Optional[tuple] = None
        self._last_skills_sig: Optional[tuple] = None
        self._sys_menu_open = False
        self._sys_menu_tab = "display"
        self._sys_confirm_action: Optional[str] = None
        self._last_confirm_rendered: Optional[str] = None
        self._game_paused_by_menu = False
        self._last_sys_menu_sig: Optional[tuple] = None
        self._last_quest_sig: Optional[tuple] = None
        self._last_msg_log_sig: Optional[tuple] = None
        self._cfg_reset_ver = 0
        self._cfg_cam_dist = 1650.0
        self._cfg_wheel_height = True
        self._cfg_lock_camera = False
        self._cfg_space_focus = True
        self._cfg_cast_indicator = True
        self._cfg_music_enabled = True
        self._cfg_sfx_enabled = True
        self._cfg_music_vol = 80.0
        self._cfg_sfx_vol = 100.0
        self._cfg_muted = False
        self._cfg_overhead_bars = True
        self._cfg_floating_text = True
        self._cfg_custom_cursor = True
        for key, value in _GRAPHICS_DEFAULTS.items():
            setattr(self, key, value)
        self._msg_log_open = False
        self._msg_log_filter = "鍏ㄩ儴"
        self._last_msg_log_ver = -1
        self._quest_log_open = False
        self._quest_log_tab = "goal"
        self._world_rows: List[Any] = []
        self._main_story_rows: List[Any] = []
        self._realm_story_rows: List[Any] = []
        self._world_voting = False
        self._main_story_voting = False
        self._realm_story_voting = False
        self._esc_closers: List[Any] = []
        try:
            setattr(hud, "_imgui_system_menu_dispatch", self._route_top_menu_click)
        except Exception:
            pass
        imgui_overlay.on_action("hud:", self._on_action)
        imgui_overlay.on_action("sys:", self._on_sys_action)
        try:
            self._load_user_settings()
        except Exception:
            pass
        try:
            set_wheel_capture = getattr(imgui_overlay, "set_world_wheel_capture", None)
            if callable(set_wheel_capture):
                set_wheel_capture(self._cfg_wheel_height)
            set_space_focus = getattr(imgui_overlay, "set_space_focus_enabled", None)
            if callable(set_space_focus):
                set_space_focus(self._cfg_space_focus)
            self._apply_camera_distance(self._cfg_cam_dist)
        except Exception:
            pass
        self._apply_graphics_settings()
        # 注册底部居中控制台与顶栏的 C++ WndProc 硬拦截矩形，彻底杜绝点击缝隙穿透到 3D 地面取消选人
        imgui_overlay.set_input_guard_rects([
            (264.0, 792.0, 1392.0, 288.0),
            (220.0, 0.0, 1480.0, 42.0),
        ])
        # 应用魔兽重制版（Reforged）暗灰花岗岩石雕 + 青铜锻金锐利直角主题
        imgui_overlay.set_theme({
            "window_rounding": 0.0,
            "frame_rounding": 0.0,
            "window_border": 1.0,
            "frame_border": 1.0,
            "window_padding": [8.0, 7.0],
            "frame_padding": [6.0, 4.0],
            "item_spacing": [6.0, 5.0],
            "colors": {
                "window_bg": "#111318F0",
                "child_bg": "#00000000",
                "popup_bg": "#0E1016F8",
                "border": "#8E7848D8",
                "title_bg": "#1A1712FA",
                "title_active": "#2D2414FA",
                "text": "#F2EAD9FF",
                "button": "#22242AF2",
                "button_hover": "#463820FA",
                "button_active": "#684F22FF",
                "frame_bg": "#151820F2",
                "separator": "#9E824866",
                "scrollbar_bg": "#0E1016D4",
                "scrollbar_grab": "#8A6D38E6",
                "scrollbar_grab_hover": "#B8914AF2",
                "scrollbar_grab_active": "#D9AE5CFF",
            },
        })

    def _on_action(self, ev: str) -> None:
        if self._destroyed or getattr(self._hud, "destroyed", True):
            return
        if ev.startswith("hud:skill:"):
            try:
                idx = int(ev[len("hud:skill:"):])
                self._hud._on_local_skill_btn_click(idx)
            except Exception:
                pass
        elif ev.startswith("hud:item:"):
            try:
                idx = int(ev[len("hud:item:"):])
                self._hud._on_local_item_btn_click(idx)
            except Exception:
                pass
        elif ev.startswith("hud:item_r:"):
            try:
                idx = int(ev[len("hud:item_r:"):])
                self._hud._on_local_item_right_click(idx)
            except Exception:
                pass
        elif ev.startswith("hud:item_swap:"):
            try:
                src_s, dst_s = ev[len("hud:item_swap:"):].split(",", 1)
                src_i, dst_i = int(src_s), int(dst_s)
                u = getattr(self._hud, "_active_unit", None) or getattr(self._hud, "_hero", None)
                if u is not None and src_i != dst_i and self._hud._is_owned_by_local_player(u):
                    from combat.c10_inventory import Inventory, inventory_sync

                    inv_ck = Inventory.get_readonly(u)
                    if inv_ck is not None and inv_ck.get_slot(src_i) is not None:
                        inventory_sync.request_swap(u, src_i, dst_i)
            except Exception:
                pass
        elif ev.startswith("hud:mm_click:"):
            try:
                raw = ev[len("hud:mm_click:"):]
                nx_s, ny_s = raw.split(",", 1)
                nx, ny = float(nx_s), float(ny_s)
                min_x, max_x, min_y, max_y = self._hud._map_bounds
                wx = min_x + nx * (max_x - min_x)
                wy = max_y - ny * (max_y - min_y)
                if getattr(self._hud, "_mm_ping_mode", False):
                    self._hud._mm_ping_mode = False
                    from ui.u11_sync_bridge import ui_sync

                    ui_sync.emit_click(self._hud._mm_ping_sync_key, {"x": round(wx, 1), "y": round(wy, 1)})
                    return
                if in_war3() and cj is not None:
                    cj.SetCameraPosition(wx, wy)
            except Exception:
                pass
        elif ev.startswith("hud:mm_click_r:"):
            try:
                raw = ev[len("hud:mm_click_r:"):]
                nx_s, ny_s = raw.split(",", 1)
                nx, ny = float(nx_s), float(ny_s)
                min_x, max_x, min_y, max_y = self._hud._map_bounds
                wx = min_x + nx * (max_x - min_x)
                wy = max_y - ny * (max_y - min_y)
                from ui.u11_sync_bridge import ui_sync

                ui_sync.emit_click(self._hud._mm_rclick_sync_key, {"x": round(wx, 1), "y": round(wy, 1)})
            except Exception:
                pass
        elif ev.startswith("hud:mm_btn:"):
            try:
                bidx = int(ev[len("hud:mm_btn:"):])
                h = self._hud
                if bidx == 0:
                    h._mm_ping_mode = not getattr(h, "_mm_ping_mode", False)
                elif bidx == 1:
                    h._mm_show_terrain = not getattr(h, "_mm_show_terrain", True)
                elif bidx == 2:
                    h._mm_ally_color_mode = (getattr(h, "_mm_ally_color_mode", 0) + 1) % 3
                elif bidx == 3:
                    h._mm_show_creeps = not getattr(h, "_mm_show_creeps", True)
                elif bidx == 4:
                    h._mm_formation_on = not getattr(h, "_mm_formation_on", True)
                self._minimap_win_sent = False
                self._sync_minimap()
            except Exception:
                pass
        elif ev.startswith("hud:top_menu:"):
            try:
                idx = int(ev[len("hud:top_menu:"):])
                if not self._route_top_menu_click(idx):
                    self._hud._on_top_menu_click(idx, None)
            except Exception:
                pass
        elif ev.startswith("hud:select_hero:"):
            try:
                idx = int(ev[len("hud:select_hero:"):])
                if 0 <= idx < len(self._hero_bar_units):
                    hu = self._hero_bar_units[idx]
                    if hu is not None and not getattr(hu, "is_destroyed", False):
                        cc = getattr(self._hud, "cast_controller", None)
                        if cc is not None and getattr(cc, "is_carrying_item", False):
                            cc.handle_carry_give_to_unit(hu)
                            return
                        active = getattr(self._hud, "_active_unit", None)
                        if active is hu:
                            if in_war3() and cj is not None:
                                cj.PanCameraToTimed(float(hu.x), float(hu.y), 0.16)
                        else:
                            if in_war3() and cj is not None and getattr(hu, "game_ref", None):
                                cj.SelectUnitSingle(hu.game_ref)
                            self._hud._active_unit = hu
                            self._hud._selected_units = [hu]
            except Exception:
                pass
        elif ev == "hud:build_open":
            if callable(getattr(self._hud, "open_build_menu", None)):
                self._hud.open_build_menu()
        elif ev == "hud:build_close":
            if callable(getattr(self._hud, "close_build_menu", None)):
                self._hud.close_build_menu()
        elif ev.startswith("hud:build_pick:"):
            try:
                bidx = int(ev[len("hud:build_pick:"):])
                bc = getattr(self._hud, "build_controller", None)
                u = getattr(self._hud, "_active_unit", None)
                if bc is not None and u is not None:
                    opts = bc.get_options_for_unit(u)
                    if 0 <= bidx < len(opts):
                        if hasattr(self._hud, "cast_controller"):
                            self._hud.cast_controller.cancel_targeting()
                        bc.begin_placement(opts[bidx])
            except Exception:
                pass
        elif ev == "hud:build_cancel_site":
            bc = getattr(self._hud, "build_controller", None)
            u = getattr(self._hud, "_active_unit", None)
            if bc is not None and u is not None:
                bc.request_cancel_construction(u)
        elif ev.startswith("hud:multi_sel:"):
            try:
                idx = int(ev[len("hud:multi_sel:"):])
                self._hud._on_multi_select_card_click(idx)
            except Exception:
                pass
        elif ev.startswith("hud:multi_unsel:"):
            try:
                idx = int(ev[len("hud:multi_unsel:"):])
                if callable(getattr(self._hud, "_on_multi_select_card_remove", None)):
                    self._hud._on_multi_select_card_remove(idx)
            except Exception:
                pass
        elif ev == "hud:multi_tab":
            if callable(getattr(self._hud, "cycle_selection_subgroup", None)):
                self._hud.cycle_selection_subgroup()
        elif ev == "hud:hero_focus":
            target = getattr(self._hud, "_active_unit", None) or getattr(self._hud, "_hero", None)
            if target is not None and not getattr(target, "is_destroyed", False):
                if in_war3() and cj is not None:
                    try:
                        cj.PanCameraToTimed(float(target.x), float(target.y), 0.18)
                    except Exception:
                        pass

    def _route_top_menu_click(self, index: int) -> bool:
        """Route F9/F10/F12 into the full ImGui takeover before native War3 UI."""
        actions = {0: "sys:toggle_quest", 1: "sys:toggle_menu", 3: "sys:toggle_log"}
        action = actions.get(int(index)) if isinstance(index, int) else None
        if action is None:
            return False
        self._on_sys_action(action)
        return True

    def sync(self) -> None:
        if self._destroyed:
            return
        self._sync_cursor_state()
        self._sync_top_bar()
        self._sync_hero_bar()
        self._sync_minimap()
        self._sync_center()
        self._sync_items()
        self._sync_skills()
        if self._sys_menu_open:
            self._sync_system_menu()
        if self._quest_log_open:
            self._sync_quest_log(refresh=True)
        if self._msg_log_open:
            try:
                ver, _entries = get_player_message_log()
                if ver != self._last_msg_log_ver:
                    self._sync_message_log()
            except Exception:
                pass

    def _sync_cursor_state(self) -> None:
        bc = getattr(self._hud, "build_controller", None)
        if bc is not None and getattr(bc, "is_placing", False):
            imgui_overlay.set_cursor("target" if bc.last_can_build else "disabled")
            return
        cc = getattr(self._hud, "cast_controller", None)
        if cc is not None and getattr(cc, "is_carrying_item", False):
            carried_slot = int(getattr(cc, "carried_item_slot", -1))
            items = getattr(self._hud, "_items", [])
            cfg = items[carried_slot] if 0 <= carried_slot < len(items) else None
            c_icon = getattr(cfg, "icon", "") if cfg is not None else ""
            imgui_overlay.set_cursor("carry", carry_icon=c_icon)
            return
        if cc is not None and getattr(cc, "is_targeting", False):
            ind = getattr(cc, "indicator", None)
            ind_mode = getattr(ind, "mode", "") if ind is not None else ""
            ind_st = getattr(ind, "_cursor_state", "") if ind is not None else ""
            if ind_mode == "attack" or ind_st == "enemy":
                imgui_overlay.set_cursor("attack")
            else:
                imgui_overlay.set_cursor("target")
            return

        # 常规态：若 DLL 已启用 60FPS 原生直读，由 DLL 在渲染线程零延迟自动判定友/敌悬停光标；否则回退 Python 查表
        if in_war3() and not imgui_overlay.wants_mouse and not imgui_overlay.has_native_unit_reader:
            try:
                from core.m01_platform import japi, resolve_handle_id

                tu = None
                if japi is not None and callable(getattr(japi, "DzGetUnitUnderMouse", None)):
                    tu = japi.DzGetUnitUnderMouse()
                if tu:
                    uhid = int(resolve_handle_id(tu) or 0)
                    uobj = ObjectManager.get(uhid) if uhid else None
                    if uobj is not None and not getattr(uobj, "is_destroyed", False):
                        owner = getattr(uobj, "owner", None)
                        lp = getattr(self._hud, "_local_player", None) or Player.local()
                        if owner is not None:
                            if owner == lp or lp.is_ally(owner):
                                imgui_overlay.set_cursor("ally")
                                return
                            imgui_overlay.set_cursor("enemy")
                            return
            except Exception:
                pass

        imgui_overlay.set_cursor("normal")

    def _sync_top_bar(self) -> None:
        # 1. 顶部左翼系统菜单条（居中一体化手绘石雕顶栏左侧 x=220..888）
        if not self._top_menu_sent:
            self._top_menu_sent = True
            btn_tex = _skin_tex("btn_stone.png")
            imgui_overlay.set_window(self.WIN_TOP_MENU, {
                "title": "系统菜单",
                "x": 220, "y": 0, "w": 668, "h": 38,
                "no_titlebar": True, "no_scrollbar": True, "no_background": True,
                "border_size": 0.0, "padding": [24, 6],
                **_skin_bg("top_bar_wing.png"),
                "bg_alpha": 1.0, "visible": True,
                "widgets": [
                    {
                        "type": "button_row",
                        "id": "hud_top_menu_row",
                        "h": 26,
                        "buttons": [
                            {"id": "tm_f9", "label": "任务 (F9)", "action": "hud:top_menu:0", "bg_texture": btn_tex, "tooltip": "打开任务日志 (F9)"},
                            {"id": "tm_f10", "label": "菜单 (F10)", "action": "hud:top_menu:1", "bg_texture": btn_tex, "text_color": "#FFE066", "tooltip": "打开系统设置与退出菜单 (F10)"},
                            {"id": "tm_f11", "label": "盟友 (F11)", "action": "hud:top_menu:2", "bg_texture": btn_tex, "tooltip": "打开盟友与资源共享面板 (F11)"},
                            {"id": "tm_f12", "label": "记录 (F12)", "action": "hud:top_menu:3", "bg_texture": btn_tex, "tooltip": "打开聊天与消息记录 (F12)"},
                        ],
                    }
                ],
            })

        # 2. 顶部中央日月时钟圆盘（x=880..1040，1Hz 更新）
        sec = int(logic_clock_ms() // 1000)
        if sec != self._last_clock_sec:
            self._last_clock_sec = sec
            clock_str = f"{sec // 60:02d}:{sec % 60:02d}"
            imgui_overlay.set_window(self.WIN_TOP_CLOCK, {
                "title": "昼夜时钟",
                "x": 880, "y": 0, "w": 160, "h": 74,
                "no_titlebar": True, "no_scrollbar": True, "no_inputs": True, "no_background": True,
                "border_size": 0.0, "padding": [56, 35],
                **_skin_bg("top_clock_dial.png"),
                "bg_alpha": 1.0, "visible": True,
                "widgets": [
                    {"type": "text", "text": clock_str, "color": "#FFE888", "wrap": False},
                ],
            })

        # 3. 顶部右翼资源条（x=1032..1700，手绘石雕底板）
        self._top_tick += 1
        if self._top_tick % 3 != 1 and self._last_top_res_sig is not None:
            return
        lp = getattr(self._hud, "_local_player", None) or (Player.local() if in_war3() else Player(0))
        gold = int(getattr(lp, "gold", 0) or 0) if lp is not None else 0
        lumber = int(getattr(lp, "lumber", 0) or 0) if lp is not None else 0
        sig = (gold, lumber)
        if sig == self._last_top_res_sig:
            return
        self._last_top_res_sig = sig
        imgui_overlay.set_window(self.WIN_TOP_RES, {
            "title": "资源条",
            "x": 1032, "y": 0, "w": 668, "h": 38,
            "no_titlebar": True, "no_scrollbar": True, "no_inputs": True, "no_background": True,
            "border_size": 0.0, "padding": [28, 9],
            **_skin_bg("top_bar_wing.png"),
            "bg_alpha": 1.0, "visible": True,
            "widgets": [
                {
                    "type": "stat_row",
                    "left": f"金币: {format_big_number(gold)}      木材: {format_big_number(lumber)}",
                    "left_color": "#FFE066",
                    "right": "无维护费",
                    "right_color": "#55EE88",
                }
            ],
        })

    def _sync_hero_bar(self) -> None:
        """左上角魔兽经典 F1~F6 己方英雄竖排头像栏（含血/蓝条、点击选人、再点聚焦、手持物品交付）。"""
        h = self._hud
        lp = getattr(h, "_local_player", None) or (Player.local() if in_war3() else Player(0))
        heroes: List[Any] = []
        seen_ids: set[int] = set()
        main_h = getattr(h, "_hero", None)
        if main_h is not None and not getattr(main_h, "is_destroyed", False) and h._is_owned_by_local_player(main_h):
            heroes.append(main_h)
            seen_ids.add(id(main_h))
        for hu in ObjectManager.all_of(Hero):
            if id(hu) in seen_ids or getattr(hu, "is_destroyed", False):
                continue
            if getattr(hu, "owner", None) == lp:
                heroes.append(hu)
                seen_ids.add(id(hu))
                if len(heroes) >= 6:
                    break
        self._hero_bar_units = heroes
        if not heroes:
            if self._last_hero_bar_sig != ():
                self._last_hero_bar_sig = ()
                imgui_overlay.remove_window(self.WIN_HERO_BAR)
            return

        active_u = getattr(h, "_active_unit", None)
        hb_sig = (
            id(active_u),
            tuple(
                (
                    id(hu),
                    int(getattr(hu, "life", 0.0)),
                    int(getattr(hu, "max_life", 1.0)),
                    int(getattr(hu, "mana", 0.0)),
                    int(getattr(hu, "max_mana", 0.0)),
                    int(getattr(hu, "level", 1) or 1),
                    (not callable(getattr(hu, "is_alive", None))) or bool(hu.is_alive()),
                )
                for hu in heroes
            ),
        )
        if hb_sig == self._last_hero_bar_sig:
            return
        self._last_hero_bar_sig = hb_sig
        widgets: List[Dict[str, Any]] = []
        for idx, hu in enumerate(heroes):
            try:
                icon = str(h._get_unit_visual(hu)[0] or "")
            except Exception:
                icon = ""
            alive = (not callable(getattr(hu, "is_alive", None))) or bool(hu.is_alive())
            hp = max(0.0, float(getattr(hu, "life", 0.0)))
            max_hp = max(1.0, float(getattr(hu, "max_life", 1.0)))
            mp = max(0.0, float(getattr(hu, "mana", 0.0)))
            max_mp = float(getattr(hu, "max_mana", 0.0))
            hp_ratio = min(1.0, hp / max_hp) if alive else 0.0
            hp_col = "#28AA55" if hp_ratio > 0.5 else ("#E0A020" if hp_ratio > 0.25 else "#DD3333")
            is_sel = (hu is active_u)
            uname = h._unit_display_name(hu)
            lv = int(getattr(hu, "level", 1) or 1)
            widgets.append({
                "type": "icon_slot",
                "id": f"hud_hb_{idx}",
                "path": icon,
                "w": 56, "h": 56,
                "hotkey": f"F{idx + 1}",
                "border_color": "#FFE066" if is_sel else ("#C8A04A" if alive else "#773333"),
                "glow_border": "#FFE066" if is_sel else "",
                "tint": "#FFFFFFFF" if alive else "#885555CC",
                "action": f"hud:select_hero:{idx}",
                "tooltip": f"{uname} (Lv.{lv}) [F{idx + 1}]\n生命: {format_big_number(hp)} / {format_big_number(max_hp)}\n左键选中 · 再次点击聚焦镜头",
            })
            widgets.append({
                "type": "progress",
                "id": f"hud_hb_hp_{idx}",
                "value": hp_ratio,
                "overlay": "",
                "color": hp_col,
                "h": 7,
            })
            if max_mp > 0.0:
                widgets.append({
                    "type": "progress",
                    "id": f"hud_hb_mp_{idx}",
                    "value": min(1.0, mp / max_mp) if alive else 0.0,
                    "overlay": "",
                    "color": "#2B78E4",
                    "h": 5,
                })

        total_h = len(heroes) * 86 + 14
        imgui_overlay.set_window(self.WIN_HERO_BAR, {
            "title": "己方英雄栏",
            "x": 14, "y": 48, "w": 72, "h": total_h,
            "no_titlebar": True, "no_scrollbar": True, "no_background": True,
            "border_size": 0.0, "padding": [8, 6],
            "bg_alpha": 0.0, "visible": True,
            "widgets": widgets,
        })

    def _build_mm_btn_widgets(self) -> List[Dict[str, Any]]:
        h = self._hud
        ping_on = bool(getattr(h, "_mm_ping_mode", False))
        ter_on = bool(getattr(h, "_mm_show_terrain", True))
        ally_m = int(getattr(h, "_mm_ally_color_mode", 0))
        creep_on = bool(getattr(h, "_mm_show_creeps", True))
        form_on = bool(getattr(h, "_mm_formation_on", True))
        return [
            {"type": "button", "id": "mm_b0", "label": "信", "action": "hud:mm_btn:0", "w": 28, "h": 36, "color": "#8A5E18" if ping_on else "#25272E", "tooltip": "发送小地图信号 (Alt+G)"},
            {"type": "button", "id": "mm_b1", "label": "地", "action": "hud:mm_btn:1", "w": 28, "h": 36, "color": "#2E4A36" if ter_on else "#25272E", "tooltip": "切换小地图地形显示（点击隐藏/恢复底图，Alt+T）"},
            {"type": "button", "id": "mm_b2", "label": "友", "action": "hud:mm_btn:2", "w": 28, "h": 36, "color": "#244666" if ally_m > 0 else "#25272E", "tooltip": "切换盟友/敌军颜色模式"},
            {"type": "button", "id": "mm_b3", "label": "野", "action": "hud:mm_btn:3", "w": 28, "h": 36, "color": "#4E3A1C" if creep_on else "#25272E", "tooltip": "显示/隐藏野怪点位"},
            {"type": "button", "id": "mm_b4", "label": "阵", "action": "hud:mm_btn:4", "w": 28, "h": 36, "color": "#38344A" if form_on else "#25272E", "tooltip": "切换编队阵型移动"},
        ]

    def _sync_minimap(self) -> None:
        h = self._hud
        widget_sig = (
            bool(getattr(h, "_mm_show_terrain", True)),
            bool(getattr(h, "_mm_ping_mode", False)),
            bool(getattr(h, "_mm_show_creeps", True)),
            bool(getattr(h, "_mm_formation_on", True)),
            int(getattr(h, "_mm_ally_color_mode", 0) or 0),
            str(getattr(h, "_minimap_terrain_tex", "") or ""),
        )
        if not self._minimap_win_sent or widget_sig != self._last_minimap_widget_sig:
            self._minimap_win_sent = True
            self._last_minimap_widget_sig = widget_sig
            tex_path = getattr(h, "_minimap_terrain_tex", "") if getattr(h, "_mm_show_terrain", True) else ""
            imgui_overlay.set_window(self.WIN_MINIMAP, {
                "title": "小地图",
                "x": 264, "y": 792, "w": 298, "h": 288,
                "no_titlebar": True, "no_scrollbar": True, "no_background": True,
                "border_size": 0.0, "padding": [32, 60],
                **_skin_bg("castle_wing.png"),
                "bg_alpha": 1.0, "visible": True,
                "widgets": [
                    {
                        "type": "minimap",
                        "id": "hud_mm",
                        "path": tex_path,
                        "w": 198, "h": 200,
                        "action": "hud:mm_click",
                    },
                    {
                        "type": "clip_box",
                        "id": "hud_mm_btns_col",
                        "w": 32, "h": 200,
                        "same_line": True, "scroll": False, "border": False,
                        "children": self._build_mm_btn_widgets(),
                    },
                ],
            })

        min_x, max_x, min_y, max_y = getattr(h, "_map_bounds", (-4096.0, 4096.0, -4096.0, 4096.0))
        span_x = max(1.0, float(max_x - min_x))
        span_y = max(1.0, float(max_y - min_y))

        # 实时更新小地图白色镜头视口框（每 tick 10Hz，极低开销）
        if in_war3() and cj is not None:
            try:
                cx_w = float(cj.GetCameraTargetPositionX())
                cy_w = float(cj.GetCameraTargetPositionY())
                cam_dist = 1650.0
                if callable(getattr(cj, "GetCameraField", None)):
                    d_val = float(cj.GetCameraField(0) or 0.0)  # CAMERA_FIELD_TARGET_DISTANCE = 0
                    if 400.0 <= d_val <= 6000.0:
                        cam_dist = d_val
                nx = max(0.0, min(1.0, (cx_w - min_x) / span_x))
                ny = max(0.0, min(1.0, (max_y - cy_w) / span_y))
                nw = max(0.08, min(0.65, (cam_dist * 1.25) / span_x))
                nh = max(0.06, min(0.55, (cam_dist * 0.72) / span_y))
                imgui_overlay.set_minimap_camera(nx, ny, nw, nh)
            except Exception:
                pass
        else:
            imgui_overlay.set_minimap_camera(0.5, 0.5, 0.22, 0.14)

        # 小地图敌我点位 5Hz 分频更新 + 复用 overhead_bars 单次单位扫描 + 二进制直传（0 JSON 开销）
        self._mm_tick += 1
        if self._mm_tick % 2 != 1:
            return
        lp = getattr(h, "_local_player", None) or (Player.local() if in_war3() else Player(0))
        ob = getattr(h, "overhead_bars", None)
        units = ob.last_alive_units if (ob is not None and ob.last_alive_units) else ObjectManager.all_of(Unit)

        col_self = hex_to_abgr_u32("#33FF66")
        col_ally = hex_to_abgr_u32("#33CCFF")
        col_enemy = hex_to_abgr_u32("#EE3333")
        bin_dots = []
        for u in units:
            if getattr(u, "is_destroyed", False) or getattr(u, "_in_pool", False) or getattr(u, "_is_loot_dummy", False):
                continue
            nx = max(0.0, min(1.0, (float(u.x) - min_x) / span_x))
            ny = max(0.0, min(1.0, (max_y - float(u.y)) / span_y))
            is_hero = isinstance(u, Hero)
            owner = getattr(u, "owner", None)
            if owner == lp:
                col_u32 = col_self
            elif owner is not None and lp.is_ally(owner):
                col_u32 = col_ally
            else:
                col_u32 = col_enemy
            bin_dots.append((nx, ny, 4.5 if is_hero else 2.6, col_u32, 1 if is_hero else 0))
            if len(bin_dots) >= 160:
                break
        imgui_overlay.submit_minimap_dots_bin(bin_dots)

    def _sync_center(self) -> None:
        h = self._hud
        gloot = getattr(h, "_selected_ground_loot", None)
        selected = [
            x for x in getattr(h, "_selected_units", [])
            if x is not None and not getattr(x, "is_destroyed", False)
        ][:12]
        u = getattr(h, "_active_unit", None)
        ukey = h._unit_key(u) if u is not None else None
        bc = getattr(h, "build_controller", None)
        site = bc.get_construction_site(u) if (bc is not None and u is not None and len(selected) <= 1) else None

        is_hero = h._is_hero_unit(u) if u is not None else False
        lv = int(getattr(u, "level", 1) or 1) if u is not None else 0
        hp = max(0.0, float(getattr(u, "life", 0.0))) if u is not None else 0.0
        max_hp = max(1.0, float(getattr(u, "max_life", 1.0))) if u is not None else 1.0
        mp = max(0.0, float(getattr(u, "mana", 0.0))) if u is not None else 0.0
        max_mp = float(getattr(u, "max_mana", 0.0)) if u is not None else 0.0
        hp_ratio = min(1.0, hp / max_hp) if u is not None else 0.0
        bm_pre = getattr(u, "_buff_manager", None) if (u is not None and not getattr(u, "is_destroyed", False)) else None
        buffs_pre = list(bm_pre.all()) if (bm_pre is not None and callable(getattr(bm_pre, "all", None))) else []
        buff_sig = tuple((getattr(getattr(b, "spec", None), "id", id(b)), int(float(getattr(b, "remaining_ms", 0.0)) // 1000)) for b in buffs_pre[:8])
        if gloot is not None and not getattr(gloot, "is_destroyed", False):
            c_sig: tuple = ("loot", id(gloot), int(getattr(gloot, "rarity", 1)))
        elif len(selected) >= 2:
            c_sig = (
                "multi",
                ukey,
                int(hp),
                int(max_hp),
                tuple(
                    (h._unit_key(su), int(float(getattr(su, "life", 0.0)) * 100 / max(1.0, float(getattr(su, "max_life", 1.0)))))
                    for su in selected
                ),
            )
        elif u is None or getattr(u, "is_destroyed", False):
            c_sig = ("none",)
        elif site is not None:
            c_sig = ("site", ukey, int(site.progress * 100), site.paused, int(hp), int(max_hp))
        else:
            c_sig = (
                "unit", ukey, is_hero, lv, int(hp), int(max_hp), int(mp), int(max_mp),
                int(getattr(u, "xp", 0.0) or 0.0) if is_hero else 0,
                int(h._safe_attr(u, "攻击", 0.0)),
                round(h._safe_attr(u, "护甲", 0.0), 1),
                int(h._safe_attr(u, "力量", 0.0)) if is_hero else 0,
                int(h._safe_attr(u, "敏捷", 0.0)) if is_hero else 0,
                int(h._safe_attr(u, "智力", 0.0)) if is_hero else 0,
                buff_sig,
            )
        if c_sig == self._last_center_sig:
            return
        self._last_center_sig = c_sig

        # 纯 ImGui DLL 原生 3D MDX 大头像（DX9/OpenGL2 双后端，自动三级退化：*_Portrait.mdx -> 主模型自动头肩镜头 -> 2D图标）
        u_icon, u_mdl, u_portrait = "", "", ""
        owner_pid = 0
        if u is not None and not getattr(u, "is_destroyed", False):
            try:
                u_icon, u_mdl, u_p_opt = h._get_unit_visual_ext(u)
                u_portrait = str(u_p_opt or "")
                own = getattr(u, "owner", None)
                owner_pid = int(getattr(own, "id", 0) or 0) if own is not None else 0
            except Exception:
                pass

        p_widgets: List[Dict[str, Any]] = [
            {
                "type": "model3d",
                "id": "hud_3d_portrait",
                "path": str(u_mdl or ""),
                "portrait_path": u_portrait,
                "fallback_icon": str(u_icon or ""),
                "team_color": owner_pid,
                "w": 136, "h": 146,
                "action": "hud:hero_focus",
                "border_color": "#00000000",
                "tooltip": "点击将镜头聚焦到当前选中单位",
            },
        ]
        if u is not None and not getattr(u, "is_destroyed", False):
            p_widgets.append({
                "type": "progress",
                "id": "hud_hero_hp",
                "value": hp_ratio,
                "overlay": f"{format_big_number(hp)} / {format_big_number(max_hp)}",
                "color": "#1F9E4A" if hp_ratio > 0.5 else ("#D4941A" if hp_ratio > 0.25 else "#C82A2A"),
                "trail_color": "#FFFFFFCC",
                "h": 17,
            })
            if max_mp > 0.0:
                p_widgets.append({
                    "type": "progress",
                    "id": "hud_hero_mp",
                    "value": min(1.0, mp / max_mp),
                    "overlay": f"{format_big_number(mp)} / {format_big_number(max_mp)}",
                    "color": "#1E68D8",
                    "trail_color": "#AADDFFAA",
                    "h": 15,
                })
        else:
            p_widgets.append({
                "type": "button",
                "id": "hud_focus_hero",
                "label": "定位英雄",
                "action": "hud:hero_focus",
                "w": 136, "h": 26,
                **_skin_bg("btn_stone.png"),
            })

        imgui_overlay.set_window(self.WIN_PORTRAIT, {
            "title": "3D头像框",
            "x": 562, "y": 842, "w": 172, "h": 238,
            "no_titlebar": True, "no_scrollbar": True, "no_background": True,
            "border_size": 0.0, "padding": [18, 24],
            **_skin_bg("portrait_frame.png"),
            "bg_alpha": 1.0, "visible": True,
            "widgets": p_widgets,
        })

        # 若当前选中地面掉落物，直接展示装备/物品详情卡
        if gloot is not None and not getattr(gloot, "is_destroyed", False):
            spec = gloot.stack.spec
            rarity = max(1, min(5, int(getattr(gloot, "rarity", 1))))
            rcol = _RARITY_BORDER.get(rarity, "#C8A04A")
            imgui_overlay.set_window(self.WIN_CENTER, {
                "title": "地面掉落物",
                "x": 734, "y": 848, "w": 392, "h": 232,
                "no_titlebar": True, "no_scrollbar": True, "no_background": True,
                "border_size": 0.0, "padding": [18, 22],
                **_skin_bg("center_info.png"),
                "bg_alpha": 1.0, "visible": True,
                "widgets": [
                    {"type": "header_banner", "left": f"地面掉落 · {gloot.stack.name}", "right": "右键拾取", "accent": rcol, "h": 28},
                    {"type": "icon_slot", "id": "loot_ic", "path": spec.icon or DEFAULT_EMPTY_SLOT_ICON, "w": 56, "h": 56, "border_color": rcol},
                    {"type": "text", "text": _strip_wc3_colors(gloot.stack.get_description(u) or spec.desc), "color": "#F2EAD9", "same_line": True},
                ],
            })
            return

        # 框选 2~12 个单位：经典魔兽 2×6 单位卡片网格（水平+垂直双居中、领队金框、血量色框、左键单选、右键移出、Tab 切换）
        if len(selected) >= 2:
            total_sel = min(12, len(selected))
            card_sz = 48
            card_gap = 6
            inner_w = 352
            rows_cnt = 1 if total_sel <= 6 else 2
            v_pad = 38 if rows_cnt == 1 else 12

            ms_widgets: List[Dict[str, Any]] = [
                {
                    "type": "text",
                    "text": f"已框选 {total_sel} 个单位 (左键单选/右键移出)",
                    "color": "#FFE066",
                    "wrap": False,
                },
                {
                    "type": "button",
                    "id": "hud_ms_tab",
                    "label": "Tab 切组",
                    "action": "hud:multi_tab",
                    "w": 70, "h": 22,
                    "same_line": True,
                    **_skin_bg("btn_stone.png"),
                    "tooltip": "切换当前激活子编组领队 (Tab)",
                },
                {
                    "type": "clip_box",
                    "id": "hud_ms_vpad",
                    "w": 1, "h": v_pad,
                    "scroll": False, "border": False,
                    "children": [],
                },
            ]
            for row_i in range(rows_cnt):
                row_start = row_i * 6
                row_items = selected[row_start : min(total_sel, row_start + 6)]
                if not row_items:
                    break
                row_w = len(row_items) * card_sz + max(0, len(row_items) - 1) * card_gap
                pad_x = max(0, (inner_w - row_w) // 2 - card_gap)
                if pad_x > 2:
                    ms_widgets.append({
                        "type": "clip_box",
                        "id": f"hud_ms_hpad_{row_i}",
                        "w": pad_x, "h": 1,
                        "scroll": False, "border": False,
                        "children": [],
                    })
                for col, su in enumerate(row_items):
                    idx = row_start + col
                    s_icon, _s_mdl = h._get_unit_visual(su)
                    s_name = h._unit_display_name(su)
                    s_hp = max(0.0, float(getattr(su, "life", 0.0)))
                    s_mhp = max(1.0, float(getattr(su, "max_life", 1.0)))
                    s_ratio = min(1.0, s_hp / s_mhp)
                    is_lead = h._unit_key(su) == ukey
                    bcol = "#FFE066" if is_lead else ("#38D466" if s_ratio > 0.5 else ("#E5B22A" if s_ratio > 0.25 else "#E03E3E"))
                    card: Dict[str, Any] = {
                        "type": "icon_slot",
                        "id": f"hud_ms_{idx}",
                        "path": s_icon or DEFAULT_EMPTY_SLOT_ICON,
                        "w": card_sz, "h": card_sz,
                        "same_line": (col > 0) or (pad_x > 2),
                        "border_color": bcol,
                        "charges": f"{int(s_ratio * 100)}%",
                        "action": f"hud:multi_sel:{idx}",
                        "raction": f"hud:multi_unsel:{idx}",
                        "tooltip": f"{s_name}\n生命: {format_big_number(s_hp)} / {format_big_number(s_mhp)}\n左键单选该单位 / 右键移出编组",
                    }
                    if is_lead:
                        card["glow_border"] = "#FFE066"
                    ms_widgets.append(card)
            imgui_overlay.set_window(self.WIN_CENTER, {
                "title": "多单位框选",
                "x": 734, "y": 848, "w": 392, "h": 232,
                "no_titlebar": True, "no_scrollbar": True, "no_background": True,
                "border_size": 0.0, "padding": [20, 26],
                **_skin_bg("center_info.png"),
                "bg_alpha": 1.0, "visible": True,
                "widgets": ms_widgets,
            })
            return

        if u is None or getattr(u, "is_destroyed", False):
            imgui_overlay.set_window(self.WIN_CENTER, {
                "title": "状态栏",
                "x": 734, "y": 848, "w": 392, "h": 232,
                "no_titlebar": True, "no_scrollbar": True, "no_background": True,
                "border_size": 0.0, "padding": [18, 22],
                **_skin_bg("center_info.png"),
                "bg_alpha": 1.0, "visible": True,
                "widgets": [
                    {"type": "text", "text": "未选中单位（点击或拖拽框选单位查看状态）", "color": "#AAAAAA"},
                ],
            })
            return

        # 选中施工中的建筑：展示魔兽原生风格施工进度面板 + 取消退费按钮
        if site is not None:
            is_own_site = h._is_owned_by_local_player(u)
            pct = int(site.progress * 100)
            style_label = "人力施工" if site.option.effective_style() == "human" else "自动召唤"
            status_txt = "已暂停（需建造者靠近）" if site.paused else f"施工中 ({style_label})"
            status_col = "#FF6655" if site.paused else "#FFE066"
            site_widgets: List[Dict[str, Any]] = [
                {
                    "type": "header_banner",
                    "left": f"{site.option.name}",
                    "right": status_txt,
                    "accent": status_col,
                    "h": 28,
                },
                {
                    "type": "icon_slot",
                    "id": "hud_site_ic",
                    "path": site.option.icon or u_icon or DEFAULT_EMPTY_SLOT_ICON,
                    "w": 54, "h": 54,
                    "border_color": "#D9A844",
                },
                {
                    "type": "clip_box",
                    "id": "hud_site_prog_box",
                    "w": 274, "h": 62,
                    "same_line": True, "scroll": False, "border": False,
                    "children": [
                        {
                            "type": "progress",
                            "id": "hud_build_prog",
                            "value": site.progress,
                            "overlay": f"建造进度 {pct}%   剩余 {site.remaining_sec:.1f}s",
                            "color": "#777777" if site.paused else "#D99B26",
                            "h": 24,
                        },
                        {
                            "type": "text",
                            "text": f"取消返还: 金币 +{site.refund_gold}   木材 +{site.refund_lumber}",
                            "color": "#CFC4A8",
                            "wrap": False,
                        },
                    ],
                },
            ]
            if is_own_site:
                site_widgets.append({
                    "type": "button",
                    "id": "hud_build_cancel_btn",
                    "label": "取消建造 [ESC]",
                    "action": "hud:build_cancel_site",
                    "w": 146, "h": 30,
                    **_skin_bg("btn_stone.png"),
                    "tooltip": f"取消建造并返还 {int(site.option.refund_ratio * 100)}% 资源 (金币+{site.refund_gold}, 木材+{site.refund_lumber})",
                })
            imgui_overlay.set_window(self.WIN_CENTER, {
                "title": "建筑施工中",
                "x": 734, "y": 848, "w": 392, "h": 232,
                "no_titlebar": True, "no_scrollbar": True, "no_background": True,
                "border_size": 0.0, "padding": [24, 28],
                **_skin_bg("center_info.png"),
                "bg_alpha": 1.0, "visible": True,
                "widgets": site_widgets,
            })
            return

        name = h._unit_display_name(u)
        atk = h._safe_attr(u, "攻击", 0.0)
        armor = h._safe_attr(u, "护甲", 0.0)
        str_v = h._safe_attr(u, "力量", float(u.get_strength(True)) if callable(getattr(u, "get_strength", None)) else 0.0)
        agi_v = h._safe_attr(u, "敏捷", float(u.get_agility(True)) if callable(getattr(u, "get_agility", None)) else 0.0)
        int_v = h._safe_attr(u, "智力", float(u.get_intelligence(True)) if callable(getattr(u, "get_intelligence", None)) else 0.0)
        xp_ratio = 0.0
        if is_hero:
            try:
                cur_xp = float(getattr(u, "xp", 0.0) or 0.0)
                need_xp = max(1.0, float(lv * 200))
                xp_ratio = min(1.0, (cur_xp % need_xp) / need_xp)
            except Exception:
                xp_ratio = 0.0

        # 对齐魔兽重制版/经典英雄信息卡形制：
        # 顶行英雄名 + 满宽紫色经验条 + 中部左(攻击/护甲图标与数值)右(主属性大图标+力敏智竖排) + 底部「状态:」Buff条
        primary_attr = str(getattr(u, "primary_attr", "") or getattr(u, "main_attr", "") or "").lower()
        if primary_attr in ("agi", "agility", "敏捷"):
            attr_icon = WAR3_INFOCARD_ATTR_AGI
            p_idx = 1
        elif primary_attr in ("int", "intelligence", "智力"):
            attr_icon = WAR3_INFOCARD_ATTR_INT
            p_idx = 2
        elif primary_attr in ("str", "strength", "力量"):
            attr_icon = WAR3_INFOCARD_ATTR
            p_idx = 0
        else:
            if agi_v >= str_v and agi_v >= int_v and agi_v > 0:
                attr_icon, p_idx = WAR3_INFOCARD_ATTR_AGI, 1
            elif int_v >= str_v and int_v >= agi_v and int_v > 0:
                attr_icon, p_idx = WAR3_INFOCARD_ATTR_INT, 2
            else:
                attr_icon, p_idx = WAR3_INFOCARD_ATTR, 0

        widgets: List[Dict[str, Any]] = [
            {
                "type": "text",
                "text": f"                  {name}",
                "color": "#FFFFFF",
                "wrap": False,
            },
        ]
        if is_hero:
            widgets.append({
                "type": "progress",
                "id": "hud_hero_xp",
                "value": xp_ratio,
                "overlay": f"{lv}级 英雄",
                "color": "#7326B8",
                "h": 18,
            })

        # 中部左右两栏（使用透明 clip_box 做精准魔兽两栏排版）
        left_col_children: List[Dict[str, Any]] = [
            {
                "type": "icon_slot",
                "id": "hud_ic_atk",
                "path": WAR3_INFOCARD_ATK,
                "w": 40, "h": 40,
                "border_color": "#C8A04A",
                "tooltip": f"攻击力: {format_big_number(atk)}",
            },
            {
                "type": "clip_box",
                "id": "hud_atk_txt",
                "w": 122, "h": 42,
                "same_line": True, "scroll": False, "border": False,
                "children": [
                    {"type": "text", "text": "攻击力:", "color": "#FFCC33", "wrap": False},
                    {"type": "text", "text": f"{format_big_number(atk)}", "color": "#FFFFFF", "wrap": False},
                ],
            },
            {
                "type": "icon_slot",
                "id": "hud_ic_arm",
                "path": WAR3_INFOCARD_ARMOR,
                "w": 40, "h": 40,
                "border_color": "#C8A04A",
                "tooltip": f"护甲: {armor:.1f}",
            },
            {
                "type": "clip_box",
                "id": "hud_arm_txt",
                "w": 122, "h": 42,
                "same_line": True, "scroll": False, "border": False,
                "children": [
                    {"type": "text", "text": "护甲:", "color": "#FFCC33", "wrap": False},
                    {"type": "text", "text": f"{armor:.1f}", "color": "#FFFFFF", "wrap": False},
                ],
            },
        ]
        widgets.append({
            "type": "clip_box",
            "id": "hud_col_left",
            "w": 172, "h": 92,
            "scroll": False, "border": False,
            "children": left_col_children,
        })

        if is_hero:
            right_col_children: List[Dict[str, Any]] = [
                {
                    "type": "icon_slot",
                    "id": "hud_ic_attr",
                    "path": attr_icon,
                    "w": 42, "h": 42,
                    "border_color": "#C8A04A",
                    "tooltip": f"力量: {str_v:.0f}\n敏捷: {agi_v:.0f}\n智力: {int_v:.0f}",
                },
                {
                    "type": "clip_box",
                    "id": "hud_attr_txt",
                    "w": 114, "h": 90,
                    "same_line": True, "scroll": False, "border": False,
                    "children": [
                        {"type": "text", "text": f"力量: {str_v:.0f}", "color": "#FFE066" if p_idx == 0 else "#E6DEC8", "wrap": False},
                        {"type": "text", "text": f"敏捷: {agi_v:.0f}", "color": "#FFE066" if p_idx == 1 else "#E6DEC8", "wrap": False},
                        {"type": "text", "text": f"智力: {int_v:.0f}", "color": "#FFE066" if p_idx == 2 else "#E6DEC8", "wrap": False},
                    ],
                },
            ]
            widgets.append({
                "type": "clip_box",
                "id": "hud_col_right",
                "w": 164, "h": 92,
                "same_line": True, "scroll": False, "border": False,
                "children": right_col_children,
            })

        # 底部「状态:」+ 横排 Buff 图标
        bm = getattr(u, "_buff_manager", None)
        buffs = list(bm.all()) if (bm is not None and callable(getattr(bm, "all", None))) else []
        widgets.append({"type": "text", "text": "状态:", "color": "#E6DEC8", "wrap": False})
        if buffs:
            for bi, b in enumerate(buffs[:8]):
                b_spec = getattr(b, "spec", None)
                b_icon = getattr(b_spec, "icon", "") or DEFAULT_BUFF_ICON
                b_name = getattr(b_spec, "name", "状态")
                rem = float(getattr(b, "remaining_ms", 0.0)) / 1000.0
                widgets.append({
                    "type": "icon_slot",
                    "id": f"hud_bf_{bi}",
                    "path": b_icon,
                    "w": 26, "h": 26,
                    "same_line": True,
                    "charges": f"{rem:.0f}s" if rem > 0.5 else "",
                    "border_color": "#FF5555" if getattr(b_spec, "is_debuff", False) else "#44DD88",
                    "tooltip": f"{b_name}" + (f" ({rem:.1f}s)" if rem > 0 else ""),
                })
        else:
            widgets.append({"type": "text", "text": "无", "color": "#777777", "same_line": True, "wrap": False})

        imgui_overlay.set_window(self.WIN_CENTER, {
            "title": "英雄信息",
            "x": 734, "y": 848, "w": 392, "h": 232,
            "no_titlebar": True, "no_scrollbar": True, "no_background": True,
            "border_size": 0.0, "padding": [24, 28],
            **_skin_bg("center_info.png"),
            "bg_alpha": 1.0, "visible": True,
            "widgets": widgets,
        })

    def _sync_items(self) -> None:
        h = self._hud
        u = getattr(h, "_active_unit", None)
        ukey = h._unit_key(u) if u is not None else None
        has_inv = h._unit_has_inventory(u) if u is not None else False
        is_own = h._is_owned_by_local_player(u) if u is not None else False
        items = getattr(h, "_items", [None] * 6)
        inv = getattr(u, "_inventory", None) if (u is not None and not getattr(u, "is_destroyed", False)) else None
        cc = getattr(h, "cast_controller", None)
        carried_slot = int(getattr(cc, "carried_item_slot", -1)) if cc is not None else -1
        inv_ver = getattr(inv, "version", -1) if inv is not None else -1
        it_sig = (ukey, has_inv, is_own, inv_ver, carried_slot, tuple(id(c) for c in items[:6]))
        if it_sig == self._last_items_sig:
            return
        self._last_items_sig = it_sig

        widgets: List[Dict[str, Any]] = []
        if has_inv:
            for row in range(3):
                for col in range(2):
                    idx = row * 2 + col
                    cfg = items[idx] if idx < len(items) else None
                    st = inv.get_slot(idx) if inv is not None else None
                    has_item = (cfg is not None) or (st is not None)
                    is_carried = is_own and (idx == carried_slot) and has_item
                    icon = "" if (is_carried or not has_item) else ((cfg.icon if cfg is not None else "") or (st.spec.icon if st is not None else ""))
                    rarity = int(getattr(st.spec, "rarity", 1)) if st is not None else 1
                    bcol = "#FFE066" if is_carried else (_RARITY_BORDER.get(rarity, "#776030") if has_item else "#5E4F3270")
                    tip = ""
                    if st is not None:
                        desc_clean = _strip_wc3_colors(st.get_description(u) or st.spec.desc)
                        tip = f"{st.spec.name}\n{desc_clean}"
                        if is_own:
                            tip += "\n左键使用 / 右键拿起(换格·扔地·给队友)"
                    elif cfg is not None:
                        desc_clean = _strip_wc3_colors(getattr(cfg, "desc", "") or "")
                        tip = f"{cfg.name}\n{desc_clean}" if desc_clean else cfg.name
                    charges = "" if is_carried else (str(st.count) if (st is not None and st.count > 1) else (str(cfg.charges) if (cfg and cfg.charges > 1) else ""))
                    slot_w: Dict[str, Any] = {
                        "type": "icon_slot",
                        "id": f"hud_it_{idx}",
                        "path": icon,
                        "w": 58, "h": 55,
                        "same_line": col > 0,
                        "border_color": bcol,
                        "hotkey": str(idx + 1),
                        "charges": charges,
                        "action": f"hud:item:{idx}" if is_own else "",
                        "raction": f"hud:item_r:{idx}" if is_own else "",
                        "drag_group": "inv" if (is_own and carried_slot < 0) else "",
                        "drag_payload": str(idx) if (is_own and carried_slot < 0) else "",
                        "drop_action": "hud:item_swap" if (is_own and carried_slot < 0) else "",
                        "tooltip": tip,
                    }
                    if not is_carried and rarity >= 4:
                        slot_w["glow_border"] = bcol
                    widgets.append(slot_w)

        imgui_overlay.set_window(self.WIN_ITEMS, {
            "title": "背包",
            "x": 1126, "y": 842, "w": 162, "h": 238,
            "no_titlebar": True, "no_scrollbar": True, "no_background": True,
            "border_size": 0.0, "padding": [20, 41],
            **_skin_bg("inventory_crest.png"),
            "bg_alpha": 1.0, "visible": True,
            "widgets": widgets,
        })

    def _sync_skills(self) -> None:
        h = self._hud
        u = getattr(h, "_active_unit", None)
        ukey = h._unit_key(u) if u is not None else None
        is_own = h._is_owned_by_local_player(u) if u is not None else False
        skills = getattr(h, "_skills", [None] * 12)
        cur_mp = float(getattr(u, "mana", 0.0)) if u is not None else 0.0
        book = SkillBook.peek(u) if (u is not None and not getattr(u, "is_destroyed", False)) else None
        cc = getattr(h, "cast_controller", None)
        t_slot = int(getattr(cc, "targeting_slot", -1)) if cc is not None else -1
        casting_sid = skill_caster.active_skill_id(u) if u is not None else None
        book_ver = getattr(book, "version", -1) if book is not None else -1
        bc = getattr(h, "build_controller", None)
        build_opts = bc.get_options_for_unit(u) if (bc is not None and is_own and u is not None) else []
        build_open = bool(bc is not None and bc.is_menu_open and build_opts)
        active_site = bc.get_construction_site(u) if (bc is not None and is_own and u is not None) else None
        lp = getattr(h, "_local_player", None) or (Player.local() if in_war3() else Player(0))
        cur_gold = int(getattr(lp, "gold", 0) or 0) if lp is not None else 0
        cur_lumber = int(getattr(lp, "lumber", 0) or 0) if lp is not None else 0
        cd_sig = ()
        if is_own and not build_open and active_site is None and book is not None:
            _cd_items = []
            for _i in range(12):
                _inst = book.get_slot(_i)
                if _inst is None:
                    _cd_items.append(None)
                else:
                    _rr = getattr(_inst, "cooldown_remaining_ms", 0)
                    _rm = int(_rr() if callable(_rr) else (_rr or 0))
                    _cd_items.append((_rm // 100, bool(getattr(_inst, "toggled_on", False)), int(getattr(_inst, "charges", 0)), _inst.has_enough_mana()))
            cd_sig = tuple(_cd_items)
        sk_sig = (
            ukey, is_own, build_open, active_site is not None, len(build_opts),
            cur_gold if build_open else 0, cur_lumber if build_open else 0,
            book_ver, t_slot, casting_sid, int(cur_mp), cd_sig, tuple(id(c) for c in skills[:12]),
        )
        if sk_sig == self._last_skills_sig:
            return
        self._last_skills_sig = sk_sig

        widgets: List[Dict[str, Any]] = []
        if is_own and active_site is not None:
            # 施工中建筑的指令栏：第 11 格显示经典红色「取消建造 [ESC]」按钮
            for row in range(3):
                for col in range(4):
                    idx = row * 4 + col
                    if idx == 11:
                        widgets.append({
                            "type": "icon_slot",
                            "id": "hud_bld_cancel_site",
                            "path": r"ReplaceableTextures\CommandButtons\BTNCancel.blp",
                            "w": 67, "h": 63,
                            "same_line": col > 0,
                            "border_color": "#DD4444",
                            "hotkey": "ESC",
                            "action": "hud:build_cancel_site",
                            "tooltip": f"取消建造 {active_site.option.name} [ESC]\n返还金币 +{active_site.refund_gold}  木材 +{active_site.refund_lumber}",
                        })
                    else:
                        widgets.append({
                            "type": "icon_slot",
                            "id": f"hud_bld_c_e_{idx}",
                            "path": "",
                            "w": 67, "h": 63,
                            "same_line": col > 0,
                            "border_color": "#3A383448",
                        })
        elif is_own and build_open:
            # 魔兽原生 4×3 建造子菜单（0~10 为建筑列表，11 为 [ESC] 返回）
            for row in range(3):
                for col in range(4):
                    idx = row * 4 + col
                    if idx == 11:
                        widgets.append({
                            "type": "icon_slot",
                            "id": "hud_bld_back",
                            "path": r"ReplaceableTextures\CommandButtons\BTNCancel.blp",
                            "w": 67, "h": 63,
                            "same_line": col > 0,
                            "border_color": "#CC5544",
                            "hotkey": "ESC",
                            "action": "hud:build_close",
                            "tooltip": "取消建造菜单 (ESC)",
                        })
                    elif idx < len(build_opts):
                        opt = build_opts[idx]
                        afford = (cur_gold >= opt.gold_cost) and (cur_lumber >= opt.lumber_cost)
                        cost_parts = []
                        if opt.gold_cost > 0:
                            cost_parts.append(f"金币: {opt.gold_cost}")
                        if opt.lumber_cost > 0:
                            cost_parts.append(f"木材: {opt.lumber_cost}")
                        cost_line = "   ".join(cost_parts) if cost_parts else "免费建造"
                        st_map = {"human": "人力施工", "undead": "自动召唤", "instant": "瞬建"}
                        st_txt = st_map.get(opt.effective_style(), "人力施工")
                        time_txt = f"   耗时: {opt.build_time:.0f}s" if opt.effective_style() != "instant" else ""
                        tip = f"建造 {opt.name}" + (f" [{opt.hotkey}]" if opt.hotkey else "") + f"\n{cost_line}  ({st_txt}{time_txt})"
                        if opt.desc:
                            tip += f"\n{opt.desc}"
                        widgets.append({
                            "type": "icon_slot",
                            "id": f"hud_bld_{idx}",
                            "path": opt.icon or r"ReplaceableTextures\CommandButtons\BTNHumanBuild.blp",
                            "w": 67, "h": 63,
                            "same_line": col > 0,
                            "border_color": "#D9A844" if afford else "#773333",
                            "hotkey": opt.hotkey,
                            "tint": "#FFFFFFFF" if afford else "#887777CC",
                            "action": f"hud:build_pick:{idx}",
                            "tooltip": tip,
                        })
                    else:
                        widgets.append({
                            "type": "icon_slot",
                            "id": f"hud_bld_e_{idx}",
                            "path": "",
                            "w": 67, "h": 63,
                            "same_line": col > 0,
                            "border_color": "#3A383448",
                        })
        elif is_own:
            for row in range(3):
                for col in range(4):
                    idx = row * 4 + col
                    cfg = skills[idx] if idx < len(skills) else None
                    # 若当前单位已注册建造列表且第 8 格（左下角经典 B 键位）为空，自动显示魔兽「建造 [B]」入口
                    if cfg is None and idx == 8 and build_opts:
                        widgets.append({
                            "type": "icon_slot",
                            "id": "hud_sk_build_entry",
                            "path": r"ReplaceableTextures\CommandButtons\BTNHumanBuild.blp",
                            "w": 67, "h": 63,
                            "same_line": col > 0,
                            "border_color": "#D9A844",
                            "hotkey": "B",
                            "action": "hud:build_open",
                            "tooltip": f"建造建筑 [B]\n打开建造子菜单（共 {len(build_opts)} 种建筑）",
                        })
                        continue
                    icon = (cfg.icon if cfg is not None else "") or ""
                    hotkey = (cfg.hotkey or DEFAULT_HOTKEYS[idx]) if cfg is not None else ""
                    cd_ratio = 0.0
                    cd_text = ""
                    tint = "#FFFFFFFF"
                    border_col = "#D9A844" if cfg is not None else "#3A383448"
                    glow_col = ""
                    charges_txt = ""
                    tip = ""
                    if cfg is not None:
                        cd_sec = float(getattr(cfg, "cooldown_ms", 0) or 0) / 1000.0
                        mana_c = float(getattr(cfg, "mana_cost", 0.0) or 0.0)
                        desc_s = _strip_wc3_colors(getattr(cfg, "desc", "") or "")
                        tip = f"{cfg.name}" + (f" [{hotkey}]" if hotkey else "")
                        if mana_c > 0:
                            tip += f"\n魔法消耗: {mana_c:.0f}"
                        if cd_sec > 0:
                            tip += f"   冷却: {cd_sec:.1f}s"
                        if desc_s:
                            tip += f"\n{desc_s}"
                        inst = book.get_slot(idx) if book is not None else None
                        if inst is None and book is not None and callable(getattr(book, "get", None)):
                            inst = book.get(cfg.skill_id)
                        if inst is not None:
                            rem_raw = getattr(inst, "cooldown_remaining_ms", 0)
                            rem_ms = float(rem_raw() if callable(rem_raw) else (rem_raw or 0))
                            rem_s = rem_ms / 1000.0
                            tot_s = max(0.1, float(getattr(inst.spec, "cooldown_ms", 0) or 0) / 1000.0 or cd_sec or 1.0)
                            if rem_s > 0.05:
                                cd_ratio = min(1.0, rem_s / tot_s)
                                cd_text = f"{rem_s:.1f}" if rem_s < 10.0 else f"{rem_s:.0f}"
                            if idx == t_slot:
                                glow_col = "#55FF88"
                                border_col = "#55FF88"
                            elif casting_sid is not None and inst.skill_id == casting_sid:
                                glow_col = "#44DDFF"
                                border_col = "#44DDFF"
                            elif getattr(inst, "toggled_on", False):
                                glow_col = "#FFCC33"
                                border_col = "#FFCC33"
                            if getattr(inst.spec, "max_charges", 0) > 0:
                                charges_txt = str(getattr(inst, "charges", 0))
                            is_oom = (
                                getattr(inst.spec, "target_type", None) != TargetType.PASSIVE
                                and not getattr(inst, "is_on_cooldown", False)
                                and not inst.has_enough_mana()
                            )
                            if is_oom:
                                tint = "#6699FFFF"
                        elif mana_c > 0 and cur_mp < mana_c:
                            tint = "#6699FFFF"
                    slot_w: Dict[str, Any] = {
                        "type": "icon_slot",
                        "id": f"hud_sk_{idx}",
                        "path": icon,
                        "w": 67, "h": 63,
                        "same_line": col > 0,
                        "border_color": border_col,
                        "hotkey": hotkey,
                        "charges": charges_txt,
                        "radial_cd": round(cd_ratio, 3),
                        "cd_text": cd_text,
                        "tint": tint,
                        "action": f"hud:skill:{idx}" if cfg is not None else "",
                        "tooltip": tip,
                    }
                    if glow_col:
                        slot_w["glow_border"] = glow_col
                    widgets.append(slot_w)
        else:
            widgets.append({"type": "text", "text": "非己方单位（不可操作）", "color": "#8E8470", "wrap": False})

        imgui_overlay.set_window(self.WIN_SKILLS, {
            "title": "技能栏",
            "x": 1288, "y": 792, "w": 368, "h": 288,
            "no_titlebar": True, "no_scrollbar": True, "no_background": True,
            "border_size": 0.0, "padding": [40, 60],
            **_skin_bg("castle_wing.png"),
            "bg_alpha": 1.0, "visible": True,
            "widgets": widgets,
        })

    def destroy(self) -> None:
        if self._destroyed:
            return
        if self._game_paused_by_menu:
            try:
                self._set_single_player_pause(False)
            except Exception:
                pass
        self._destroyed = True
        imgui_overlay.off_action(self._on_action)
        imgui_overlay.off_action(self._on_sys_action)
        if getattr(self._hud, "_imgui_system_menu_dispatch", None) == self._route_top_menu_click:
            try:
                delattr(self._hud, "_imgui_system_menu_dispatch")
            except Exception:
                pass
        imgui_overlay.set_input_guard_rects([])
        try:
            imgui_overlay.set_world_wheel_capture(False)
            imgui_overlay.set_space_focus_enabled(False)
            imgui_overlay.set_cursor("normal", enabled=True)
        except Exception:
            pass
        imgui_overlay.submit_minimap_dots_bin([])
        imgui_overlay.set_minimap_camera(0.0, 0.0, 0.0, 0.0)
        for wid in (
            self.WIN_TOP_MENU,
            self.WIN_TOP_CLOCK,
            self.WIN_TOP_RES,
            self.WIN_HERO_BAR,
            self.WIN_MINIMAP,
            self.WIN_MM_BTNS,
            self.WIN_PORTRAIT,
            self.WIN_CENTER,
            self.WIN_ITEMS,
            self.WIN_SKILLS,
            self.WIN_SYS_MENU,
            self.WIN_SYS_CONFIRM,
            self.WIN_MSG_LOG,
            self.WIN_QUEST_LOG,
        ):
            imgui_overlay.remove_window(wid)
        self._sys_menu_open = False
        self._msg_log_open = False
        self._quest_log_open = False
        self._sys_confirm_action = None
        self._last_confirm_rendered = None
        self._esc_closers.clear()
        self._hero_bar_units.clear()
        self._last_minimap_widget_sig = None
        self._last_sys_menu_sig = None
        self._last_quest_sig = None
        self._last_msg_log_sig = None
        imgui_overlay.flush()

    def shutdown(self) -> None:
        self.destroy()

    def reset(self) -> None:
        """Close transient UI and restore input capture without unregistering handlers."""
        if self._destroyed:
            return
        if self._game_paused_by_menu:
            self._set_single_player_pause(False)
        self._game_paused_by_menu = False
        self._sys_menu_open = False
        self._msg_log_open = False
        self._quest_log_open = False
        self._sys_confirm_action = None
        self._last_confirm_rendered = None
        self._last_sys_menu_sig = None
        self._last_quest_sig = None
        self._last_msg_log_sig = None
        try:
            imgui_overlay.set_world_wheel_capture(bool(self._cfg_wheel_height))
            imgui_overlay.set_space_focus_enabled(bool(self._cfg_space_focus))
            imgui_overlay.set_cursor("normal", enabled=bool(self._cfg_custom_cursor))
        except Exception:
            pass
        for wid in (self.WIN_SYS_MENU, self.WIN_SYS_CONFIRM, self.WIN_MSG_LOG, self.WIN_QUEST_LOG):
            imgui_overlay.remove_window(wid)
        imgui_overlay.flush()


__all__ = ["ImGuiBottomHUDRenderer"]
