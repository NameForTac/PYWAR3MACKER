# -*- coding: utf-8 -*-
"""
gameplay/ui/imgui_views.py — 《暗黑圣域防线》全套 Dear ImGui 暗黑奇幻现代 UI 视图管理器
优先挂载常驻 mmr_engine.dll (mmr_w3ui，兼容回退 war3_imgui.dll)，在魔兽 32 位进程内全面接管：
1. 顶部防守战况与多阶段 Boss 大血条 (ImGuiMatchInfoHUD)
2. 右上角常驻快捷指令栏与秘境抽屉 (ImGuiQuickActionBar)
3. 3×5 全员选英雄大厅（含属性筛选与 6 技能预览）(ImGuiHeroSelectView)
4. 圣域锻造商店（含分类页签、实时金木与槽位 0 预览、专属橙武图鉴）(ImGuiShopCraftView)
5. 三选一天赋进化面板（含稀有度色条与最小化角标）(ImGuiTalentDraftView)
6. 局末战绩结算大面板 (ImGuiSettlementView)

所有点击动作仍 100% 经由 ui_sync 广播，保证多人联机零异步。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from core import Player
from core.m01_platform import in_war3
from core.m05_timer import FrameTimer, loop as timer_loop
from gameplay.heroes import HERO_ORDERED_IDS, HERO_REGISTRY
from gameplay.match_stats import MatchStatsTracker, match_stats_tracker
from gameplay.shop_craft import BASIC_UPGRADE_OFFERS, EXCLUSIVE_WEAPONS, shop_craft_manager
from gameplay.talent_draft import TalentCard, talent_draft_manager
from ui.u01_constants import format_big_number
from ui.u11_sync_bridge import ui_sync
from ui.u14_imgui_bridge import estimate_cjk_pill_width, imgui_overlay

_ATTR_COLOR: Dict[str, str] = {
    "力量": "#E05545",
    "敏捷": "#44CC66",
    "智力": "#4499FF",
}

_RARITY_COLOR: Dict[int, str] = {
    1: "#CCCCCC",
    2: "#55AAFF",
    3: "#CC66FF",
    4: "#FF9922",
    5: "#FF5533",
}

_RARITY_LABEL: Dict[int, str] = {
    1: "普通",
    2: "精良",
    3: "史诗",
    4: "传说",
    5: "神话",
}

_HERO_SKILLS_CACHE: Dict[str, str] = {}


def _get_hero_skill_line(hero_id: str) -> str:
    cached = _HERO_SKILLS_CACHE.get(hero_id)
    if cached is not None:
        return cached
    cls = HERO_REGISTRY.get(hero_id)
    if cls is None:
        return "6技能体系: D先天 / QWE基础 / F联动 / R觉醒"
    try:
        dummy = cls.__new__(cls)
        specs = cls.build_skills(dummy)
        parts = []
        for k in ("D", "Q", "W", "E", "F", "R"):
            sp = specs.get(k)
            if sp is not None:
                parts.append(f"[{k}]{sp.name}")
        line = "  ".join(parts) if parts else "6技能体系: D先天 / QWE基础 / F联动 / R觉醒"
    except Exception:
        line = "6技能体系: D先天 / QWE基础 / F联动 / R觉醒"
    _HERO_SKILLS_CACHE[hero_id] = line
    return line


def _local_player() -> Player:
    return Player.local() if in_war3() else Player(0)


class ImGuiMatchInfoHUD:
    """Dear ImGui 版顶部防守波次、圣域水晶血条与 Boss 多阶段顶栏大血条（no_inputs 零挡鼠标）。"""

    WIN_ID = "ig_match_hud"
    BOSS_WIN_ID = "ig_boss_hud"

    def __init__(self, wave_mgr: Any, *, refresh_ms: int = 200) -> None:
        self.wave_mgr = wave_mgr
        self._destroyed = False
        self._last_sig: Optional[tuple] = None
        self._timer: Optional[FrameTimer] = timer_loop(max(120, int(refresh_ms)), self._on_tick)
        self.refresh()

    def _on_tick(self, _t: Any = None) -> None:
        self.refresh()

    def refresh(self) -> None:
        if self._destroyed or self.wave_mgr is None:
            return
        wm = self.wave_mgr
        w_no = wm.current_wave_idx + 1
        total_w = len(wm.waves)
        pause_s = wm.pause_remaining_ms // 1000
        cd_s = wm.countdown_ms // 1000
        base = wm.base
        base_hp = max(0.0, float(base.unit.life))
        base_max = max(1.0, float(base.unit.max_life))
        boss = wm.active_boss
        boss_alive = bool(boss is not None and boss.is_alive)
        boss_sig = (boss.phase, int(boss.unit.life), int(boss.unit.max_life), boss.name) if boss_alive else None

        sig = (w_no, total_w, wm.state, pause_s, cd_s, wm.alive_mob_count, int(base_hp), int(base_max), base.upgrade_level, boss_sig)
        if sig == self._last_sig:
            return
        self._last_sig = sig

        if pause_s > 0:
            st_txt = f"【圣域静滞 · 停怪 {pause_s}s】 第 {w_no}/{total_w} 波"
            st_col = "#66FFFF"
        elif wm.state == "prep":
            st_txt = f"第 {w_no}/{total_w} 波 · 备战倒计时 {cd_s}s"
            st_col = "#FFCC44"
        elif wm.state == "victory":
            st_txt = "【圣域大捷】全部 15 波防线已通关！"
            st_col = "#55FF88"
        elif wm.state == "defeat":
            st_txt = "【防线失守】圣域水晶已被摧毁"
            st_col = "#FF4444"
        else:
            st_txt = f"激战中 · 第 {w_no}/{total_w} 波"
            st_col = "#FF9944"

        hp_ratio = base_hp / base_max
        bar_col = "#28AA55" if hp_ratio > 0.5 else ("#E0A020" if hp_ratio > 0.25 else "#DD3333")
        overlay_txt = f"圣域水晶 Lv.{base.upgrade_level}   {format_big_number(base_hp)} / {format_big_number(base_max)} ({int(hp_ratio * 100)}%)"

        win_spec: Dict[str, Any] = {
            "title": "战况条",
            "x": 670, "y": 78, "w": 580, "h": 62,
            "no_titlebar": True, "no_scrollbar": True, "no_inputs": True,
            "bg_alpha": 0.84, "accent_color": "#FF3333" if hp_ratio <= 0.30 else "#D9A844", "visible": True,
            "widgets": [
                {
                    "type": "stat_row",
                    "left": st_txt, "left_color": st_col,
                    "right": f"存活敌军: {wm.alive_mob_count}", "right_color": "#E6ECF5",
                },
                {"type": "progress", "id": "base_hp_bar", "value": hp_ratio, "overlay": overlay_txt, "color": bar_col, "trail_color": "#FFFFFFCC", "h": 22},
            ],
        }
        if hp_ratio <= 0.30:
            win_spec["border_color"] = "#FF3333"
            win_spec["pulse_speed"] = 2.2
        imgui_overlay.set_window(self.WIN_ID, win_spec)

        if boss_alive and boss is not None:
            b_hp = max(0.0, float(boss.unit.life))
            b_max = max(1.0, float(boss.unit.max_life))
            b_ratio = b_hp / b_max
            imgui_overlay.set_window(self.BOSS_WIN_ID, {
                "title": "Boss血条",
                "x": 540, "y": 146, "w": 840, "h": 64,
                "no_titlebar": True, "no_scrollbar": True, "no_inputs": True,
                "bg_alpha": 0.90, "border_color": "#FF4444", "accent_color": "#FF3344", "glow_border": "#FF5544", "anim": "slide_up", "visible": True,
                "widgets": [
                    {
                        "type": "stat_row",
                        "left": f"【P{boss.phase} 阶段 · 首领降临】 {boss.name}",
                        "left_color": "#FF6666",
                        "right": f"{int(b_ratio * 100)}%",
                        "right_color": "#FFE066",
                    },
                    {
                        "type": "progress",
                        "id": "boss_hp_bar",
                        "value": b_ratio,
                        "overlay": f"{format_big_number(b_hp)} / {format_big_number(b_max)}",
                        "color": "#CC2233",
                        "trail_color": "#FFE8AAEE",
                        "h": 20,
                    },
                ],
            })
        else:
            imgui_overlay.remove_window(self.BOSS_WIN_ID)

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        if self._timer is not None:
            self._timer.remove()
            self._timer = None
        imgui_overlay.remove_window(self.WIN_ID)
        imgui_overlay.remove_window(self.BOSS_WIN_ID)


class ImGuiQuickActionBar:
    """Dear ImGui 版右上角常驻暗黑金边快捷指令栏 + 三大挑战秘境抽屉 + 实时内存/性能监控浮窗。"""

    WIN_ID = "ig_quick_bar"
    DRAWER_ID = "ig_quick_challenge"
    PERF_ID = "ig_perf_monitor"

    def __init__(
        self,
        *,
        on_toggle_shop: Optional[Callable[[], None]] = None,
        visible: bool = False,
    ) -> None:
        self._destroyed = False
        self._on_toggle_shop = on_toggle_shop
        self._visible = visible
        self._drawer_open = False
        self._perf_open = False
        self._mem_history: List[float] = []
        self._last_res: tuple[int, int] = (-1, -1)
        imgui_overlay.on_action("qb:", self._on_action)
        self._timer: Optional[FrameTimer] = timer_loop(400, self._on_res_tick)
        self._sync()

    def _on_res_tick(self, _t: Any = None) -> None:
        if self._destroyed or not self._visible:
            return
        p = _local_player()
        cur = (int(p.gold), int(p.lumber))
        if cur != self._last_res:
            self._last_res = cur
            self._sync()
        elif self._perf_open:
            self._sync_perf_window()

    def _sync_perf_window(self) -> None:
        if not self._perf_open or not self._visible or self._destroyed:
            imgui_overlay.remove_window(self.PERF_ID)
            return
        from core.m21_diagnostics import health_monitor

        r = health_monitor.collect()
        priv_mb = float(r["private_mb"])
        ws_mb = float(r["working_set_mb"])
        self._mem_history.append(round(priv_mb, 2))
        if len(self._mem_history) > 36:
            self._mem_history.pop(0)
        vals = self._mem_history if len(self._mem_history) >= 2 else [priv_mb, priv_mb]

        backend_tag = f"{r['backend']}(常驻)" if r.get("is_resident_engine") else str(r["backend"])
        va_lvl = int(r.get("va_guard_level", 0) or 0)
        va_name = str(r.get("va_guard_level_name") or "NORMAL")
        va_col = "#55EE88" if va_lvl == 0 else ("#FFCC33" if va_lvl == 1 else "#FF5555")
        laa_tag = "4GB-LAA" if r.get("va_is_laa") else "2GB"
        low2g_mb = float(r.get("low_2gb_free_mb", 0.0) or 0.0)
        arena_hi = int(r.get("py_arena_high2gb_count", 0) or 0)
        arena_mb = float(r.get("py_arena_active_mb", 0.0) or 0.0)
        gpu_v = str(r.get("gpu_vendor") or "DX9")
        gpu_d = str(r.get("depth_format") or "AUTO")
        gpu_p50 = float(r.get("gpu_pass_us_p50", 0.0) or 0.0)
        sp_u = int(r.get("spatial_units", 0) or 0)

        widgets: List[Dict[str, Any]] = [
            {
                "type": "header_banner",
                "left": f"引擎健康体检 · {r['grade']} ({r['score']}分)",
                "right": f"{backend_tag} | {r['fps']:.0f} FPS",
                "accent": r["grade_color"],
                "h": 26,
            },
            {
                "type": "stat_row",
                "left": f"渲染:{r['render_us']:.0f}us GPU:{gpu_p50:.0f}us ({gpu_v}/{gpu_d})",
                "left_color": "#66FFCC",
                "right": f"窗口:{r['window_count']} 批算:{sp_u}u",
                "right_color": "#FFE066",
            },
            {
                "type": "stat_row",
                "left": f"VA-Guard L{va_lvl}({va_name}) {laa_tag} 低2G余:{low2g_mb:.0f}MB",
                "left_color": va_col,
                "right": f"高2G Arena:{arena_hi} ({arena_mb:.1f}MB)",
                "right_color": "#88DDFF",
            },
            {
                "type": "stat_row",
                "left": f"私有内存: {priv_mb:.1f} MB ({r['delta_mb']:+.1f})",
                "left_color": "#FFCC66",
                "right": f"工作集: {ws_mb:.1f} MB",
                "right_color": "#CCCCCC",
            },
            {
                "type": "stat_row",
                "left": f"纹理: {r['tex_count']}/256 ({r['tex_vram_mb']:.1f}MB · 命中{r['tex_hit_rate']:.0f}%)",
                "left_color": "#99DDFF",
                "right": f"异步队列: {r['tex_in_flight']}",
                "right_color": "#99DDFF",
            },
            {
                "type": "stat_row",
                "left": f"3D模型: {r['mdx_models']}/24  RT槽: {r['mdx_slots']}/4 ({r['mdx_vram_mb']:.1f}MB)",
                "left_color": "#CCBBFF",
                "right": f"动画态: {r['anim_count']}",
                "right_color": "#CCBBFF",
            },
            {
                "type": "stat_row",
                "left": f"对象:{r['obj_total']} 单位:{r['unit_alive']} 定时器:{r['timer_count']}",
                "left_color": "#C8E6C9",
                "right": f"DzFrame:{r['dz_widgets']} 句柄:{r['w3_handle_max']}",
                "right_color": "#55EE88" if r["dz_widgets"] == 0 else "#FF6655",
            },
            {"type": "sparkline", "values": vals, "color": r["grade_color"], "h": 38, "overlay": f"私有内存趋势 ({priv_mb:.1f} MB)"},
        ]
        if r["warnings"]:
            widgets.append({"type": "text", "text": "告警: " + " | ".join(r["warnings"][:2]), "color": "#FF6655", "wrap": False})
        elif r["last_cleanup"]:
            widgets.append({"type": "text", "text": r["last_cleanup"], "color": "#66EE99", "wrap": False})
        widgets.append({
            "type": "button_row",
            "id": "perf_ops_row",
            "h": 26,
            "buttons": [
                {"id": "perf_clean_all", "label": "一键释放", "action": "qb:health_cleanup", "color": "#266846", "tooltip": "释放GPU纹理/3D缓存 + VA-Guard全子系统瘦身 + Python全代GC"},
                {"id": "perf_clear_tex", "label": "仅清显存", "action": "qb:clear_tex", "color": "#2A4D7A", "tooltip": "清空DX9/OpenGL纹理与MDX模型缓存（按需自动重建）"},
                {"id": "perf_dump", "label": "打印报告", "action": "qb:health_dump", "color": "#4A3C26", "tooltip": "将完整健康体检报告输出至控制台日志"},
                {"id": "perf_hide", "label": "收起", "action": "qb:perf_toggle"},
            ],
        })

        imgui_overlay.set_window(self.PERF_ID, {
            "title": "引擎健康体检",
            "x": 1486, "y": 224 if self._drawer_open else 144, "w": 420, "h": 292 if (r["warnings"] or r["last_cleanup"]) else 270,
            "no_titlebar": True, "no_scrollbar": True,
            "bg_alpha": 0.93, "border_color": r["grade_color"], "accent_color": r["grade_color"], "visible": True,
            "widgets": widgets,
        })

    def _on_action(self, ev: str) -> None:
        if self._destroyed:
            return
        if ev == "qb:shop":
            if callable(self._on_toggle_shop):
                self._on_toggle_shop()
        elif ev == "qb:challenge_toggle":
            self._drawer_open = not self._drawer_open
            self._sync()
        elif ev == "qb:perf_toggle":
            self._perf_open = not self._perf_open
            self._sync_perf_window()
        elif ev == "qb:clear_tex":
            imgui_overlay.clear_textures()
            self._sync_perf_window()
        elif ev == "qb:health_cleanup":
            from core.m21_diagnostics import health_monitor

            health_monitor.run_cleanup(clear_gpu=True, trim_working_set=True)
            self._sync_perf_window()
        elif ev == "qb:health_dump":
            from core.m21_diagnostics import health_monitor

            print(health_monitor.format_report())
        elif ev == "qb:pause":
            ui_sync.emit_click("gameplay:base_pause", {})
        elif ev == "qb:home":
            ui_sync.emit_click("gameplay:room_action", {"kind": "home"})
        elif ev == "qb:room_gold":
            ui_sync.emit_click("gameplay:room_action", {"kind": "gold"})
        elif ev == "qb:room_exp":
            ui_sync.emit_click("gameplay:room_action", {"kind": "exp"})
        elif ev == "qb:room_lumber":
            ui_sync.emit_click("gameplay:room_action", {"kind": "lumber"})
        elif ev == "qb:base_upg":
            ui_sync.emit_click("gameplay:base_upgrade", {})
        elif ev.startswith("qb:ch:"):
            kind = ev[len("qb:ch:"):]
            ui_sync.emit_click("gameplay:room_action", {"kind": kind})
            self._drawer_open = False
            self._sync()

    def _sync(self) -> None:
        if self._destroyed or not self._visible:
            imgui_overlay.remove_window(self.WIN_ID)
            imgui_overlay.remove_window(self.DRAWER_ID)
            return
        p = _local_player()
        self._last_res = (int(p.gold), int(p.lumber))
        imgui_overlay.set_window(self.WIN_ID, {
            "title": "快捷栏",
            "x": 1416, "y": 46, "w": 488, "h": 92,
            "no_titlebar": True, "no_scrollbar": True,
            "bg_alpha": 0.88, "accent_color": "#D9A844", "visible": True,
            "widgets": [
                {
                    "type": "button_row", "id": "qb_row1", "h": 32,
                    "buttons": [
                        {"id": "qb_shop", "label": "锻造商店", "action": "qb:shop", "color": "#8C631E", "tooltip": "打开圣域锻造商店：1~5阶升阶、魔核、重铸、腐化、吞噬"},
                        {"id": "qb_ch", "label": "挑战秘境 [+]" if not self._drawer_open else "挑战秘境 [-]", "action": "qb:challenge_toggle", "color": "#5E2D7A", "tooltip": "展开三大高收益挑战秘境"},
                        {"id": "qb_ps", "label": "圣域停怪", "action": "qb:pause", "color": "#1D6673", "tooltip": "开启圣域静滞，暂停怪物进攻 120 秒"},
                        {"id": "qb_hm", "label": "一键回城", "action": "qb:home", "color": "#246E3C", "tooltip": "瞬间安全传送回圣域主基地"},
                    ],
                },
                {
                    "type": "button_row", "id": "qb_row2", "h": 31,
                    "buttons": [
                        {"id": "qb_rg", "label": "金币房", "action": "qb:room_gold", "tooltip": "传送至个人专属金币练功房"},
                        {"id": "qb_re", "label": "经验房", "action": "qb:room_exp", "tooltip": "传送至个人专属经验练功房"},
                        {"id": "qb_rl", "label": "木头房", "action": "qb:room_lumber", "tooltip": "传送至个人专属木材练功房"},
                        {"id": "qb_bu", "label": "升级基地", "action": "qb:base_upg", "color": "#38527A", "tooltip": "消耗 500 金币升级圣域水晶（护甲+8，生命上限+5000）"},
                        {"id": "qb_pf", "label": "健康体检", "action": "qb:perf_toggle", "color": "#264A5E", "tooltip": "打开引擎健康体检：内存/显存/3D缓存/对象句柄检测与一键深度释放"},
                    ],
                },
            ],
        })

        if self._drawer_open:
            imgui_overlay.set_window(self.DRAWER_ID, {
                "title": "挑战秘境",
                "x": 1484, "y": 144, "w": 420, "h": 74,
                "no_titlebar": True, "no_scrollbar": True,
                "bg_alpha": 0.94, "border_color": "#AA66EE", "accent_color": "#AA66EE", "visible": True,
                "widgets": [
                    {"type": "text", "text": "选择挑战秘境（击败首领获丰厚掉落与专属橙武）：", "color": "#DDAAFF", "wrap": False},
                    {
                        "type": "button_row", "id": "qb_ch_row", "h": 32,
                        "buttons": [
                            {"id": "ch_set", "label": "套装秘境", "action": "qb:ch:set_dungeon", "color": "#384E8A", "tooltip": "掉落强力套装装备与高阶词缀"},
                            {"id": "ch_mine", "label": "词缀矿洞", "action": "qb:ch:affix_mine", "color": "#6E4B1E", "tooltip": "大量木材与词缀重铸资源"},
                            {"id": "ch_trial", "label": "专属试炼", "action": "qb:ch:exclusive_trial", "color": "#8A2B2B", "tooltip": "通关解锁本英雄独有 5 阶专属橙武！"},
                        ],
                    },
                ],
            })
        else:
            imgui_overlay.remove_window(self.DRAWER_ID)
        self._sync_perf_window()

    def show(self) -> None:
        self._visible = True
        self._sync()

    def hide(self) -> None:
        self._visible = False
        self._drawer_open = False
        self._perf_open = False
        self._sync()

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        if self._timer is not None:
            self._timer.remove()
            self._timer = None
        imgui_overlay.off_action(self._on_action)
        imgui_overlay.remove_window(self.WIN_ID)
        imgui_overlay.remove_window(self.DRAWER_ID)
        imgui_overlay.remove_window(self.PERF_ID)


class ImGuiHeroSelectView:
    """Dear ImGui 版 3×5 选英雄大厅（属性页签筛选 + 6 技能详情预览 + 专属橙武预览）。"""

    WIN_ID = "ig_hero_lobby"

    def __init__(self, *, visible: bool = False, allow_close: bool = False) -> None:
        self._visible = visible
        self._allow_close = allow_close
        self._selected_id = HERO_ORDERED_IDS[0]
        self._attr_filter = "全部"
        imgui_overlay.on_action("hero:", self._on_action)
        self._sync()

    def _on_action(self, ev: str) -> None:
        if ev.startswith("hero:select:"):
            hid = ev[len("hero:select:"):]
            if hid in HERO_REGISTRY:
                self._selected_id = hid
                self._sync()
        elif ev.startswith("hero:filter:"):
            f = ev[len("hero:filter:"):]
            if f in ("全部", "力量", "敏捷", "智力"):
                self._attr_filter = f
                self._sync()
        elif ev == "hero:lock":
            ui_sync.emit_click("gameplay:hero_select", {"hero_id": self._selected_id})
            self.hide()
        elif ev == "hero:close" and self._allow_close:
            self.hide()

    def _sync(self) -> None:
        if not self._visible:
            imgui_overlay.remove_window(self.WIN_ID)
            return

        filtered_ids = [
            hid for hid in HERO_ORDERED_IDS[:15]
            if self._attr_filter == "全部" or HERO_REGISTRY[hid].PROFILE.primary_attr == self._attr_filter
        ]
        cards = []
        for hid in filtered_ids:
            idx = HERO_ORDERED_IDS.index(hid)
            p = HERO_REGISTRY[hid].PROFILE
            sel = hid == self._selected_id
            acol = _ATTR_COLOR.get(p.primary_attr, "#D9A844")
            excl = EXCLUSIVE_WEAPONS.get(hid)
            excl_tip = f"专属橙武：{excl[0]}\n特效：{excl[3]}" if excl else ""
            cards.append({
                "id": f"hc_{hid}",
                "title": f"{idx + 1:02d}. {p.title} · {p.name}",
                "title_color": "#FFE27A" if sel else "#F5EBD6",
                "subtitle": f"[{p.primary_attr}] 血:{p.base_hp:.0f}  攻:{p.base_atk:.0f}  甲:{p.base_armor:.0f}",
                "sub_color": acol,
                "desc": f"专属: {excl[0]}" if excl else "6技能体系: D/Q/W/E/F/R",
                "btn_label": "★ 已选中" if sel else "选择",
                "action": f"hero:select:{hid}",
                "selected": sel,
                "accent_color": acol,
                "tooltip": f"{p.title}·{p.name}\n{_get_hero_skill_line(hid)}\n{excl_tip}",
                "h": 134,
            })

        sel_p = HERO_REGISTRY[self._selected_id].PROFILE
        sel_excl = EXCLUSIVE_WEAPONS.get(self._selected_id)
        excl_line = f"  |  专属橙武：{sel_excl[0]}（{sel_excl[3]}）" if sel_excl else ""
        tabs = [
            {
                "id": f"hf_{k}",
                "label": lbl,
                "active": self._attr_filter == k,
                "action": f"hero:filter:{k}",
                "w": estimate_cjk_pill_width(lbl, min_width=136),
            }
            for k, lbl in (("全部", "全部英雄 (15)"), ("力量", "力量系"), ("敏捷", "敏捷系"), ("智力", "智力系"))
        ]
        widgets: List[Dict[str, Any]] = [
            {
                "type": "header_banner",
                "left": "暗黑圣域防线 · 15 位原创 6 技能英雄殿堂",
                "right": "锁定出战后即刻开启第 1 波备战倒计时",
                "h": 34,
            },
            {"type": "tabs", "items": tabs, "h": 30},
            {"type": "separator"},
            {"type": "grid", "id": "hero_grid_3x5", "cols": 5, "cards": cards},
            {"type": "separator"},
            {
                "type": "header_banner",
                "left": f"当前预览：{sel_p.title} · {sel_p.name}（主属性：{sel_p.primary_attr}）",
                "right": f"生命 {sel_p.base_hp:.0f} / 攻击 {sel_p.base_atk:.0f} / 护甲 {sel_p.base_armor:.0f}",
                "accent": _ATTR_COLOR.get(sel_p.primary_attr, "#D9A844"),
                "h": 30,
            },
            {"type": "text", "text": f"6 技能配置：{_get_hero_skill_line(self._selected_id)}", "color": "#99EEFF"},
            {"type": "text", "text": f"专属成长线：{excl_line.lstrip('  |  ')}" if excl_line else "", "color": "#FFAA44"},
            {
                "type": "button", "id": "lock_go",
                "label": f"★ 锁定【{sel_p.title} · {sel_p.name}】出战！",
                "action": "hero:lock", "w": 390, "h": 42, "color": "#287A3E",
            },
        ]
        if self._allow_close:
            widgets.append({"type": "button", "id": "close_lobby", "label": "关闭", "action": "hero:close", "w": 110, "h": 42, "same_line": True})
        imgui_overlay.set_window(self.WIN_ID, {
            "title": "暗黑圣域防线 · 选英雄大厅",
            "x": 150, "y": 54, "w": 1620, "h": 748,
            "modal_dim": True, "accent_color": "#D9A844", "anim": "pop", "visible": True, "widgets": widgets,
        })

    def show(self) -> None:
        self._visible = True
        self._sync()

    def hide(self) -> None:
        self._visible = False
        self._sync()

    def destroy(self) -> None:
        imgui_overlay.off_action(self._on_action)
        imgui_overlay.remove_window(self.WIN_ID)


class ImGuiShopCraftView:
    """Dear ImGui 版圣域锻造商店（分类页签 + 实时金木/背包槽0状态 + 15 英雄专属图鉴）。"""

    WIN_ID = "ig_shop_craft"

    def __init__(self, *, visible: bool = False, hero_resolver: Optional[Callable[[int], Any]] = None) -> None:
        self._visible = visible
        self._tab = "all"
        self._hero_resolver = hero_resolver
        self._last_res: tuple[int, int, str] = (-1, -1, "")
        imgui_overlay.on_action("shop:", self._on_action)
        self._timer: Optional[FrameTimer] = timer_loop(350, self._on_tick)
        self._sync()

    def _slot0_label(self) -> str:
        if self._hero_resolver is None:
            return "未绑定英雄"
        p = _local_player()
        hero = self._hero_resolver(p.id)
        if hero is None or getattr(hero, "is_destroyed", False):
            return "未出战"
        inv = getattr(hero, "_inventory", None)
        st = inv.get_slot(0) if inv is not None else None
        return st.spec.name if st is not None else "空槽位"

    def _on_tick(self, _t: Any = None) -> None:
        if not self._visible:
            return
        p = _local_player()
        cur = (int(p.gold), int(p.lumber), self._slot0_label())
        if cur != self._last_res:
            self._last_res = cur
            self._sync()

    def _on_action(self, ev: str) -> None:
        if ev == "shop:close":
            self.hide()
        elif ev.startswith("shop:tab:"):
            self._tab = ev[len("shop:tab:"):]
            self._sync()
        elif ev.startswith("shop:buy:"):
            oid = ev[len("shop:buy:"):]
            shop_craft_manager.request_action("buy", offer_id=oid)

    def _sync(self) -> None:
        if not self._visible:
            imgui_overlay.remove_window(self.WIN_ID)
            return
        p = _local_player()
        slot0 = self._slot0_label()
        self._last_res = (int(p.gold), int(p.lumber), slot0)

        tabs = [
            {"id": "st_all", "label": "全部条目", "active": self._tab == "all", "action": "shop:tab:all", "w": estimate_cjk_pill_width("全部条目", min_width=126)},
            {"id": "st_wpn", "label": "武器升阶", "active": self._tab == "weapon", "action": "shop:tab:weapon", "w": estimate_cjk_pill_width("武器升阶", min_width=126)},
            {"id": "st_arm", "label": "护甲升阶", "active": self._tab == "armor", "action": "shop:tab:armor", "w": estimate_cjk_pill_width("护甲升阶", min_width=126)},
            {"id": "st_svc", "label": "魔核与洗练", "active": self._tab == "service", "action": "shop:tab:service", "w": estimate_cjk_pill_width("魔核与洗练", min_width=140)},
            {"id": "st_exc", "label": "专属橙武图鉴", "active": self._tab == "exclusive", "action": "shop:tab:exclusive", "w": estimate_cjk_pill_width("专属橙武图鉴", min_width=158)},
        ]

        cards = []
        if self._tab == "exclusive":
            for hid in HERO_ORDERED_IDS[:15]:
                entry = EXCLUSIVE_WEAPONS.get(hid)
                if not entry:
                    continue
                hp = HERO_REGISTRY[hid].PROFILE
                cards.append({
                    "id": f"ex_{hid}",
                    "title": f"{entry[0]}",
                    "title_color": "#FF9922",
                    "subtitle": f"专属英雄：{hp.title} · {hp.name}",
                    "sub_color": "#66FFCC",
                    "desc": entry[3],
                    "accent_color": "#FF7722",
                    "border_color": "#B86B22",
                    "h": 122,
                })
            grid_cols = 3
        else:
            for o in BASIC_UPGRADE_OFFERS:
                if self._tab == "weapon" and not o.offer_id.startswith("wpn_"):
                    continue
                if self._tab == "armor" and not o.offer_id.startswith("arm_"):
                    continue
                if self._tab == "service" and o.category not in ("core", "service"):
                    continue
                rcol = _RARITY_COLOR.get(o.rarity, "#D9A844")
                rlbl = _RARITY_LABEL.get(o.rarity, "普通")
                can_afford = (p.gold >= o.gold_cost) and (p.lumber >= o.lumber_cost)
                cost_str = f"[{rlbl}] 金币: {o.gold_cost}" + (f"  木材: {o.lumber_cost}" if o.lumber_cost else "")
                cards.append({
                    "id": f"sh_{o.offer_id}",
                    "title": o.name,
                    "title_color": rcol,
                    "subtitle": cost_str,
                    "sub_color": "#66FFAA" if can_afford else "#FF7777",
                    "desc": o.desc,
                    "btn_label": "购买 / 执行" if can_afford else "资源不足",
                    "btn_color": "#287A3E" if can_afford else "#553333",
                    "action": f"shop:buy:{o.offer_id}",
                    "accent_color": rcol,
                    "h": 134,
                })
            grid_cols = 3

        imgui_overlay.set_window(self.WIN_ID, {
            "title": "圣域锻造商店 · 升阶 / 共鸣魔核 / 词缀洗练 / 深渊腐化 / 圣物吞噬",
            "x": 250, "y": 72, "w": 1420, "h": 716,
            "modal_dim": True, "accent_color": "#D9A844", "anim": "pop", "visible": True,
            "widgets": [
                {
                    "type": "header_banner",
                    "left": f"当前持有：金币 {p.gold}   |   木材 {p.lumber}",
                    "right": f"背包 0 号槽（重铸/腐化/吞噬目标）：{slot0}",
                    "h": 34,
                },
                {"type": "tabs", "items": tabs, "h": 30},
                {"type": "button", "id": "sh_close", "label": "关闭商店", "action": "shop:close", "w": 110, "h": 30, "color": "#7A2828", "same_line": True},
                {"type": "separator"},
                {"type": "grid", "id": "shop_grid", "cols": grid_cols, "cards": cards},
            ],
        })

    def show(self) -> None:
        self._visible = True
        self._sync()

    def hide(self) -> None:
        self._visible = False
        self._sync()

    def toggle(self) -> None:
        self._visible = not self._visible
        self._sync()

    def destroy(self) -> None:
        if self._timer is not None:
            self._timer.remove()
            self._timer = None
        imgui_overlay.off_action(self._on_action)
        imgui_overlay.remove_window(self.WIN_ID)


class ImGuiTalentDraftView:
    """Dear ImGui 版三选一天赋进化面板（含稀有度顶部色条、免费刷新与最小化角标）。"""

    WIN_ID = "ig_talent_draft"
    BADGE_ID = "ig_talent_badge"

    def __init__(self) -> None:
        self._cards: List[TalentCard] = []
        self._reason: str = "天赋进化"
        self._visible: bool = False
        self._minimized: bool = False
        imgui_overlay.on_action("talent:", self._on_action)

    def _on_action(self, ev: str) -> None:
        if ev.startswith("talent:pick:"):
            tid = ev[len("talent:pick:"):]
            talent_draft_manager.request_pick(tid)
            self.hide_all()
        elif ev == "talent:reroll":
            talent_draft_manager.request_reroll()
        elif ev == "talent:min":
            self._minimized = True
            self._sync()
        elif ev == "talent:restore":
            self._minimized = False
            self._sync()

    def minimize(self) -> None:
        self._minimized = True
        self._sync()

    def restore(self) -> None:
        self._minimized = False
        self._sync()

    def present(self, cards: List[TalentCard], reason: str = "天赋进化") -> None:
        self._cards = list(cards[:3])
        self._reason = reason
        self._visible = True
        self._minimized = False
        self._sync()
        imgui_overlay.spawn_ui_particles(960, 420, count=36, color="#FFBB33", speed=240.0, duration=1.0, style=2)

    def _sync(self) -> None:
        if not self._visible or not self._cards:
            imgui_overlay.remove_window(self.WIN_ID)
            imgui_overlay.remove_window(self.BADGE_ID)
            return
        if self._minimized:
            imgui_overlay.remove_window(self.WIN_ID)
            badge_lbl = "★ 待选天赋进化 (点击展开)"
            btn_w = estimate_cjk_pill_width(badge_lbl, pad_x=34.0, min_width=256)
            imgui_overlay.set_window(self.BADGE_ID, {
                "title": "待选进化", "x": 16, "y": 54, "w": btn_w + 24, "h": 52,
                "no_titlebar": True, "no_scrollbar": True, "accent_color": "#FF9922", "visible": True,
                "widgets": [{"type": "button", "id": "t_res", "label": badge_lbl, "action": "talent:restore", "w": btn_w, "h": 34, "color": "#8A5A18"}],
            })
            return
        imgui_overlay.remove_window(self.BADGE_ID)
        rar_lbl = {2: "精良", 3: "史诗", 4: "传说进化"}
        rar_col = {2: "#55AAFF", 3: "#CC66FF", 4: "#FF9922"}
        cards = []
        for idx, c in enumerate(self._cards):
            rc = rar_col.get(c.rarity, "#FFE066")
            cards.append({
                "id": f"tc_{idx}",
                "title": c.name,
                "title_color": rc,
                "subtitle": f"[{rar_lbl.get(c.rarity, '普通')}] · {c.category}",
                "sub_color": "#DCE6F2",
                "desc": c.desc,
                "btn_label": f"选择此天赋 [{idx + 1}]",
                "btn_color": "#2A6B42" if c.rarity < 4 else "#945614",
                "action": f"talent:pick:{c.talent_id}",
                "border_color": rc,
                "accent_color": rc,
                "h": 320,
            })
        imgui_overlay.set_window(self.WIN_ID, {
            "title": f"{self._reason} · 三选一强化",
            "x": 360, "y": 175, "w": 1200, "h": 496,
            "modal_dim": True, "accent_color": "#FFAA33", "glow_border": "#FFBB44", "anim": "pop", "visible": True,
            "widgets": [
                {
                    "type": "header_banner",
                    "left": f"★ {self._reason} · 请任选一项永久进化",
                    "right": "选择期间英雄获得 3 秒圣域安全护盾",
                    "accent": "#FFAA33",
                    "h": 34,
                },
                {"type": "button", "id": "t_rr", "label": "免费刷新词条", "action": "talent:reroll", "w": estimate_cjk_pill_width("免费刷新词条", min_width=156), "h": 32, "color": "#2A4D7A"},
                {"type": "button", "id": "t_min", "label": "最小化至左上角", "action": "talent:min", "w": estimate_cjk_pill_width("最小化至左上角", min_width=172), "h": 32, "same_line": True},
                {"type": "separator"},
                {"type": "grid", "id": "talent_grid", "cols": 3, "cards": cards},
            ],
        })

    def hide_all(self) -> None:
        self._visible = False
        self._minimized = False
        self._sync()

    def destroy(self) -> None:
        imgui_overlay.off_action(self._on_action)
        imgui_overlay.remove_window(self.WIN_ID)
        imgui_overlay.remove_window(self.BADGE_ID)


class ImGuiSettlementView:
    """Dear ImGui 版局末战绩结算大面板（暗金/绯红横幅 + 结构化玩家战报卡片）。"""

    WIN_ID = "ig_settlement"

    def __init__(self, tracker: MatchStatsTracker = match_stats_tracker) -> None:
        self.tracker = tracker
        imgui_overlay.on_action("settle:", self._on_action)

    def _on_action(self, ev: str) -> None:
        if ev == "settle:close":
            imgui_overlay.remove_window(self.WIN_ID)

    def show_result(self, *, victory: bool, wave_reached: int) -> None:
        elapsed = self.tracker.elapsed_seconds()
        mins, secs = int(elapsed // 60), int(elapsed % 60)
        accent = "#FFD044" if victory else "#EE4444"
        cards = []
        for idx, st in enumerate(self.tracker.all_rows()):
            grade = st.build_grade()
            cards.append({
                "id": f"sr_{idx}",
                "title": f"#{idx + 1} 玩家{st.player_id + 1} · {st.hero_name}",
                "title_color": "#FFE066" if idx == 0 else "#F2EAD9",
                "subtitle": f"综合构筑评级：{grade}   |   秒伤 DPS：{format_big_number(st.dps(elapsed))}/s",
                "sub_color": "#66FFCC",
                "desc": (
                    f"总输出：{format_big_number(st.damage_dealt)}    承受伤害：{format_big_number(st.damage_taken)}\n"
                    f"击杀敌军：{st.kills}    斩杀首领：{st.boss_kills}    已选天赋：{st.talents_picked}"
                ),
                "accent_color": "#FFD044" if idx == 0 else "#5588CC",
                "h": 124,
            })

        widgets: List[Dict[str, Any]] = [
            {
                "type": "header_banner",
                "left": "★ 圣域大捷 · 15 波防线全通关！" if victory else "✕ 防线失守 · 圣域水晶陨落",
                "right": f"抵达波次：第 {wave_reached} 波   |   总时长：{mins:02d}:{secs:02d}",
                "accent": accent,
                "h": 38,
            },
            {"type": "separator"},
            {"type": "grid", "id": "settle_grid", "cols": 2 if len(cards) > 1 else 1, "cards": cards},
            {"type": "separator"},
            {"type": "button", "id": "st_close", "label": "关闭结算面板", "action": "settle:close", "w": 180, "h": 38, "color": "#6E521C"},
        ]
        imgui_overlay.set_window(self.WIN_ID, {
            "title": "【圣域大捷 · 战绩结算】" if victory else "【防线失守 · 战绩结算】",
            "x": 400, "y": 160, "w": 1120, "h": 540,
            "modal_dim": True, "accent_color": accent, "border_color": accent,
            "visible": True, "widgets": widgets,
        })
        if victory:
            imgui_overlay.spawn_ui_particles(960, 260, count=50, color="#FFD744", speed=260.0, duration=1.4, style=2)

    def destroy(self) -> None:
        imgui_overlay.off_action(self._on_action)
        imgui_overlay.remove_window(self.WIN_ID)


__all__ = [
    "ImGuiHeroSelectView",
    "ImGuiMatchInfoHUD",
    "ImGuiQuickActionBar",
    "ImGuiSettlementView",
    "ImGuiShopCraftView",
    "ImGuiTalentDraftView",
]
