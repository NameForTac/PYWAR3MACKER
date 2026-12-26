# -*- coding: utf-8 -*-
"""
game_ui/imgui_system_menus.py — 自研 F9 任务指南 / F10 系统设置与退出菜单 / F12 消息记录 Mixin
与 gameplay 零耦合（外部弹窗通过 register_esc_closer 挂载 ESC 关闭回调）。
"""
from __future__ import annotations

import os as _os
import re
import math
import time
from typing import Any, Callable, Dict, List, Optional

from core.m01_platform import cj, in_war3
from core.m10_player import Player, clear_player_message_log, get_player_message_log
from core.m20_camera import camera
from ui.u14_imgui_bridge import ImGuiLayer, imgui_overlay

try:
    from ui.u17_ui_assets import btn_skin_props, skin_props as _skin_props
except Exception:
    # Skin helpers are optional in the project template.  The overlay remains
    # usable with its built-in theme when a skin package is not installed.
    def btn_skin_props(_variant: str = "secondary") -> Dict[str, Any]:
        return {}

    def _skin_props(_variant: str) -> Dict[str, Any]:
        return {}

_QUEST_GUIDE_REGISTRY: Dict[str, Any] = {}

_GRAPHICS_DEFAULTS: Dict[str, Any] = {
    "_cfg_render_mode": 2,
    "_cfg_lut_preset": 4,
    "_cfg_lut_strength": 28,
    "_cfg_aa_mode": 1,
    "_cfg_aa_strength": 50,
    "_cfg_shadow_quality": 2,
    "_cfg_csm_shadow": 78,
    "_cfg_pbr_strength": 75,
    "_cfg_grass_density": 85,
    "_cfg_volumetric_light": 50,
    "_cfg_water_reflection": 50,
    "_cfg_agx_tonemap": True,
    "_cfg_split_compare": 0.0,
    "_cfg_ssao_on": True,
    "_cfg_ssao_strength": 45,
    "_cfg_bloom_intensity": 42,
    "_cfg_cas_sharpness": 50,
    "_cfg_water_on": False,
    "_cfg_terrain2_on": False,
    "_cfg_hfog_on": False,
    "_cfg_distort_on": True,
    "_cfg_vfx_tier": 2,
}
_GRAPHICS_APPLIERS: List[Callable[[Dict[str, Any]], Any]] = []
_CAMERA_MIN_DISTANCE = float(getattr(camera, "MIN_DISTANCE", 500.0))
_CAMERA_MAX_DISTANCE = float(getattr(camera, "MAX_DISTANCE", 4000.0))
_CAMERA_DEFAULT_DISTANCE = float(getattr(camera, "DEFAULT_DISTANCE", 1650.0))


def _finite_clamp(value: Any, low: float, high: float, default: float) -> float:
    """Return a finite value inside an inclusive range."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)
    if not math.isfinite(number):
        return float(default)
    return max(float(low), min(float(high), number))


def _finite_int(value: Any, low: int, high: int, default: int) -> int:
    """Parse a finite slider value and clamp it to an integer range."""
    number = _finite_clamp(value, low, high, default)
    return max(low, min(high, int(round(number))))


def register_graphics_applier(fn: Callable[[Dict[str, Any]], Any]) -> None:
    """Register an optional Render-Only v0.5.0 graphics applier."""
    if callable(fn) and fn not in _GRAPHICS_APPLIERS:
        _GRAPHICS_APPLIERS.append(fn)


def register_help_rows(rows: List[Dict[str, Any]]) -> None:
    """由业务玩法层注入 F10 帮助页的自定义快捷键与玩法操作说明。"""
    _QUEST_GUIDE_REGISTRY["help_rows"] = list(rows)


def register_quest_guide(
    tabs: List[tuple[str, str]],
    sections_map: Dict[str, List[tuple[str, str, str, List[str]]]],
    *,
    default_open_ids: Optional[set[str]] = None,
    world_entries: Optional[Callable[[int], list]] = None,
    main_story_entries: Optional[Callable[[int], list]] = None,
    realm_story_entries: Optional[Callable[[int], list]] = None,
    vote_open: Optional[Callable[[], bool]] = None,
) -> None:
    """由业务玩法层注入 F9 任务与攻略手册内容，避免通用框架层硬编码具体地图文案。"""
    _QUEST_GUIDE_REGISTRY["tabs"] = list(tabs)
    _QUEST_GUIDE_REGISTRY["sections"] = dict(sections_map)
    _QUEST_GUIDE_REGISTRY["world_entries"] = world_entries
    _QUEST_GUIDE_REGISTRY["main_story_entries"] = main_story_entries
    _QUEST_GUIDE_REGISTRY["realm_story_entries"] = realm_story_entries
    _QUEST_GUIDE_REGISTRY["vote_open"] = vote_open
    if default_open_ids is not None:
        _QUEST_GUIDE_REGISTRY["default_open"] = set(default_open_ids)

_WC3_COLOR_RE = re.compile(r"\|c[0-9a-fA-F]{8}|\|r")
_WC3_FIRST_COLOR_RE = re.compile(r"\|c[0-9a-fA-F]{2}([0-9a-fA-F]{6})")


def _strip_wc3_colors(text: str) -> str:
    if not text:
        return ""
    return _WC3_COLOR_RE.sub("", str(text))


def _canonical_log_category(value: Any) -> str:
    raw = str(value or "")
    if raw in ("\u5168\u90e8", "\u934f\u3129\u5134", "all"):
        return "\u5168\u90e8"
    if raw in ("\u6218\u51b5", "battle"):
        return "\u6218\u51b5"
    if raw in ("\u7cfb\u7edf", "system"):
        return "\u7cfb\u7edf"
    if raw in ("\u804a\u5929", "chat"):
        return "\u804a\u5929"
    return raw


class ImGuiSystemMenusMixin:
    """承载 F9 任务、F10 系统菜单与魔兽原生音频同步设置、F12 消息记录及统一 ESC 关闭。"""

    def _on_sys_action(self, ev: str) -> None:
        if self._destroyed or getattr(self._hud, "destroyed", True):
            return
        if getattr(self, "_sys_confirm_action", None) and ev not in {
            "sys:confirm_cancel", "sys:confirm_ok", "sys:esc_close"
        }:
            return
        if ev == "sys:toggle_menu":
            self.toggle_system_menu()
        elif ev == "sys:toggle_quest":
            self.toggle_quest_log()
        elif ev == "sys:open_menu":
            if self._msg_log_open:
                self.set_message_log_open(False)
            if self._quest_log_open:
                self.set_quest_log_open(False)
            self._sys_menu_tab = "display"
            if self._sys_menu_open:
                self._sync_system_menu()
            else:
                self.set_system_menu_open(True)
        elif ev == "sys:toggle_log":
            self.toggle_message_log()
        elif ev == "sys:esc_close":
            self._handle_esc_close()
        elif ev == "sys:confirm_cancel":
            self._cancel_system_confirmation()
        elif ev == "sys:confirm_ok":
            self._accept_system_confirmation()
        elif ev == "sys:space_focus":
            if self._cfg_space_focus:
                self._focus_local_hero()
        elif ev.startswith("sys:cam_wheel:"):
            if getattr(self, "_cfg_wheel_height", True):
                try:
                    steps = int(ev[len("sys:cam_wheel:"):])
                except Exception:
                    steps = 0
                if steps != 0:
                    adjust = getattr(camera, "adjust_height_by_wheel", None)
                    if callable(adjust):
                        self._cfg_cam_dist = adjust(
                            steps,
                            current_dist=self._cfg_cam_dist,
                            min_dist=_CAMERA_MIN_DISTANCE,
                            max_dist=_CAMERA_MAX_DISTANCE,
                        )
                    else:
                        self._cfg_cam_dist = _finite_clamp(
                            self._cfg_cam_dist - steps * 100.0,
                            _CAMERA_MIN_DISTANCE,
                            _CAMERA_MAX_DISTANCE,
                            _CAMERA_DEFAULT_DISTANCE,
                        )
                    self._cfg_reset_ver += 1
                    if self._sys_menu_open:
                        self._sync_system_menu()
        elif ev == "sys:close_menu" or ev == "sys:resume":
            self.set_system_menu_open(False)
            self.set_message_log_open(False)
            self.set_quest_log_open(False)
        elif ev == "sys:toggle_pause":
            self._toggle_single_player_pause()
        elif ev == "sys:quest_close":
            self.set_quest_log_open(False)
        elif ev.startswith("sys:quest_tab:"):
            qt = ev[len("sys:quest_tab:"):]
            valid_tabs = {str(item[0]) for item in (_QUEST_GUIDE_REGISTRY.get("tabs") or ())}
            if qt in valid_tabs or qt in ("goal", "waves", "growth", "world", "main_story", "realm_story"):
                self._quest_log_tab = qt
                self._sync_quest_log()
        elif ev in ("sys:quest_vote:light", "sys:quest_vote:dark"):
            from ui.u11_sync_bridge import ui_sync
            ui_sync.emit_click("gameplay:quest_choice", {"option": ev.rsplit(":", 1)[1]})
        elif ev.startswith("sys:quest_acc:"):
            aid = ev[len("sys:quest_acc:"):]
            opened = getattr(self, "_quest_open_ids", None)
            if opened is None:
                opened = {"g0", "w1", "w3", "k0"}
                self._quest_open_ids = opened
            if aid in opened:
                opened.remove(aid)
            else:
                opened.add(aid)
            self._sync_quest_log()
        elif ev == "sys:quest_expand_all":
            self._quest_open_ids = {"g0", "g1", "g2", "w0", "w1", "w2", "w3", "w4", "w5", "k0", "k1"}
            self._quest_open_ids.update(row[0] for row in getattr(self, "_world_rows", []))
            self._quest_open_ids.update(row[0] for row in getattr(self, "_main_story_rows", []))
            self._quest_open_ids.update(row[0] for row in getattr(self, "_realm_story_rows", []))
            self._sync_quest_log()
        elif ev == "sys:quest_collapse_all":
            self._quest_open_ids = set()
            self._sync_quest_log()
        elif ev == "sys:log_close":
            self.set_message_log_open(False)
        elif ev == "sys:log_clear":
            clear_player_message_log()
            self._sync_message_log()
        elif ev.startswith("sys:log_filter:"):
            f = ev[len("sys:log_filter:"):]
            f = _canonical_log_category(f)
            if f in ("\u5168\u90e8", "\u6218\u51b5", "\u7cfb\u7edf", "\u804a\u5929"):
                self._msg_log_filter = f
                self._sync_message_log()
        elif ev == "sys:leave_match":
            self._request_system_confirmation("leave_match")
        elif ev == "sys:quit_war3":
            self._request_system_confirmation("quit_war3")
        elif ev.startswith("sys:tab:"):
            tab = ev[len("sys:tab:"):]
            if tab in ("main", "settings"):
                tab = "display"
            if tab in ("display", "audio", "assist", "help"):
                self._sys_menu_tab = tab
                self._sync_system_menu()
        elif ev == "sys:open_log":
            self.set_system_menu_open(False)
            self.set_message_log_open(True)
        elif ev == "sys:open_quest":
            self.set_system_menu_open(False)
            self.set_quest_log_open(True)
        elif ev.startswith("sys:cfg_cam:"):
            try:
                val = _finite_clamp(ev[len("sys:cfg_cam:"):], _CAMERA_MIN_DISTANCE, _CAMERA_MAX_DISTANCE, self._cfg_cam_dist)
                self._cfg_cam_dist = val
                self._apply_camera_distance(val)
            except Exception:
                pass
        elif ev.startswith("sys:cfg_wheel_cam:"):
            self._cfg_wheel_height = ev.endswith(":1")
            imgui_overlay.set_world_wheel_capture(self._cfg_wheel_height)
        elif ev.startswith("sys:cfg_music_on:"):
            self._cfg_music_enabled = ev.endswith(":1")
            self._apply_audio_settings(sync_registry=True)
        elif ev.startswith("sys:cfg_sfx_on:"):
            self._cfg_sfx_enabled = ev.endswith(":1")
            self._apply_audio_settings(sync_registry=True)
        elif ev.startswith("sys:cfg_music:"):
            try:
                val = _finite_clamp(ev[len("sys:cfg_music:"):], 0.0, 100.0, self._cfg_music_vol)
                self._cfg_music_vol = val
                self._apply_audio_settings(sync_registry=True)
            except Exception:
                pass
        elif ev.startswith("sys:cfg_sfx:"):
            try:
                val = _finite_clamp(ev[len("sys:cfg_sfx:"):], 0.0, 100.0, self._cfg_sfx_vol)
                self._cfg_sfx_vol = val
                self._apply_audio_settings(sync_registry=True)
            except Exception:
                pass
        elif ev.startswith("sys:cfg_mute:"):
            self._cfg_muted = ev.endswith(":1")
            self._apply_audio_settings(sync_registry=True)
        elif ev.startswith("sys:cfg_bars:"):
            self._cfg_overhead_bars = ev.endswith(":1")
            self._apply_display_settings()
        elif ev.startswith("sys:cfg_ftext:"):
            self._cfg_floating_text = ev.endswith(":1")
            self._apply_display_settings()
        elif ev.startswith("sys:cfg_cursor:"):
            self._cfg_custom_cursor = ev.endswith(":1")
            self._apply_display_settings()
        elif ev.startswith("sys:cfg_lock_cam:"):
            self._cfg_lock_camera = ev.endswith(":1")
            self._apply_camera_lock()
        elif ev.startswith("sys:cfg_space:"):
            self._cfg_space_focus = ev.endswith(":1")
            imgui_overlay.set_space_focus_enabled(self._cfg_space_focus)
        elif ev.startswith("sys:cfg_ind:"):
            self._cfg_cast_indicator = ev.endswith(":1")
            self._apply_display_settings()
        elif ev.startswith("sys:cfg_render_mode:"):
            self._cfg_render_mode = _finite_int(ev[len("sys:cfg_render_mode:"):], 0, 2, self._cfg_render_mode)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_lut_preset:"):
            self._cfg_lut_preset = _finite_int(ev[len("sys:cfg_lut_preset:"):], 0, 4, self._cfg_lut_preset)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_lut_strength:"):
            self._cfg_lut_strength = _finite_int(ev[len("sys:cfg_lut_strength:"):], 0, 100, self._cfg_lut_strength)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_aa_mode:") or ev.startswith("sys:cfg_antialiasing:"):
            prefix = "sys:cfg_aa_mode:" if ev.startswith("sys:cfg_aa_mode:") else "sys:cfg_antialiasing:"
            self._cfg_aa_mode = _finite_int(ev[len(prefix):], 0, 3, self._cfg_aa_mode)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_aa_strength:") or ev.startswith("sys:cfg_aa:"):
            prefix = "sys:cfg_aa_strength:" if ev.startswith("sys:cfg_aa_strength:") else "sys:cfg_aa:"
            self._cfg_aa_strength = _finite_int(ev[len(prefix):], 0, 100, self._cfg_aa_strength)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_shadow_quality:") or ev.startswith("sys:cfg_shadow:"):
            prefix = "sys:cfg_shadow_quality:" if ev.startswith("sys:cfg_shadow_quality:") else "sys:cfg_shadow:"
            self._cfg_shadow_quality = _finite_int(ev[len(prefix):], 0, 3, self._cfg_shadow_quality)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_csm_shadow:"):
            self._cfg_csm_shadow = _finite_int(ev[len("sys:cfg_csm_shadow:"):], 0, 100, self._cfg_csm_shadow)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_pbr_strength:"):
            self._cfg_pbr_strength = _finite_int(ev[len("sys:cfg_pbr_strength:"):], 0, 100, self._cfg_pbr_strength)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_grass_density:"):
            self._cfg_grass_density = _finite_int(ev[len("sys:cfg_grass_density:"):], 0, 100, self._cfg_grass_density)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_volumetric_light:") or ev.startswith("sys:cfg_volume_light:"):
            prefix = "sys:cfg_volumetric_light:" if ev.startswith("sys:cfg_volumetric_light:") else "sys:cfg_volume_light:"
            self._cfg_volumetric_light = _finite_int(ev[len(prefix):], 0, 100, self._cfg_volumetric_light)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_water_reflection:") or ev.startswith("sys:cfg_water_reflect:"):
            prefix = "sys:cfg_water_reflection:" if ev.startswith("sys:cfg_water_reflection:") else "sys:cfg_water_reflect:"
            self._cfg_water_reflection = _finite_int(ev[len(prefix):], 0, 100, self._cfg_water_reflection)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_agx:") or ev.startswith("sys:cfg_agx_tonemap:"):
            self._cfg_agx_tonemap = ev.endswith(":1")
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_split_compare:") or ev.startswith("sys:cfg_split:"):
            prefix = "sys:cfg_split_compare:" if ev.startswith("sys:cfg_split_compare:") else "sys:cfg_split:"
            self._cfg_split_compare = _finite_clamp(ev[len(prefix):], 0.0, 1.0, self._cfg_split_compare)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_ssao_on:"):
            self._cfg_ssao_on = ev.endswith(":1")
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_ssao_strength:"):
            self._cfg_ssao_strength = _finite_int(ev[len("sys:cfg_ssao_strength:"):], 0, 150, self._cfg_ssao_strength)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_bloom_intensity:"):
            self._cfg_bloom_intensity = _finite_int(ev[len("sys:cfg_bloom_intensity:"):], 0, 200, self._cfg_bloom_intensity)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_cas_sharpness:"):
            self._cfg_cas_sharpness = _finite_int(ev[len("sys:cfg_cas_sharpness:"):], 0, 100, self._cfg_cas_sharpness)
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_water_on:"):
            self._cfg_water_on = ev.endswith(":1")
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_terrain2_on:"):
            self._cfg_terrain2_on = ev.endswith(":1")
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_hfog_on:"):
            self._cfg_hfog_on = ev.endswith(":1")
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_distort_on:"):
            self._cfg_distort_on = ev.endswith(":1")
            self._apply_graphics_settings()
        elif ev.startswith("sys:cfg_vfx_tier:"):
            self._cfg_vfx_tier = _finite_int(ev[len("sys:cfg_vfx_tier:"):], 0, 2, self._cfg_vfx_tier)
            self._apply_graphics_settings()
        elif ev == "sys:cfg_reset":
            self._cfg_reset_ver += 1
            self._cfg_cam_dist = _CAMERA_DEFAULT_DISTANCE
            self._cfg_wheel_height = True
            self._cfg_lock_camera = False
            self._cfg_space_focus = True
            imgui_overlay.set_space_focus_enabled(True)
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
            imgui_overlay.set_world_wheel_capture(True)
            self._apply_camera_distance(self._cfg_cam_dist)
            self._apply_camera_lock()
            self._apply_audio_settings(sync_registry=True)
            self._apply_display_settings()
            self._apply_graphics_settings()
            self._sync_system_menu()

    def toggle_system_menu(self) -> None:
        if getattr(self, "_sys_confirm_action", None):
            return
        if not self._sys_menu_open:
            if self._msg_log_open:
                self.set_message_log_open(False)
            if self._quest_log_open:
                self.set_quest_log_open(False)
        self.set_system_menu_open(not self._sys_menu_open)

    def toggle_message_log(self) -> None:
        if getattr(self, "_sys_confirm_action", None):
            return
        if not self._msg_log_open:
            if self._sys_menu_open:
                self.set_system_menu_open(False)
            if self._quest_log_open:
                self.set_quest_log_open(False)
        self.set_message_log_open(not self._msg_log_open)

    def toggle_quest_log(self) -> None:
        if getattr(self, "_sys_confirm_action", None):
            return
        if not self._quest_log_open:
            if self._sys_menu_open:
                self.set_system_menu_open(False)
            if self._msg_log_open:
                self.set_message_log_open(False)
        self.set_quest_log_open(not self._quest_log_open)

    def set_quest_log_open(self, opened: bool) -> None:
        want = bool(opened)
        if want and getattr(self, "_sys_confirm_action", None):
            return
        if want:
            if self._sys_menu_open:
                self.set_system_menu_open(False)
            if self._msg_log_open:
                self.set_message_log_open(False)
        if self._quest_log_open == want:
            return
        self._quest_log_open = want
        if not want:
            self._last_quest_sig = None
            imgui_overlay.remove_window(self.WIN_QUEST_LOG)
            imgui_overlay.flush()
            return
        self._sync_quest_log()

    def _sync_quest_log(self, *, refresh: bool = False) -> None:
        if not self._quest_log_open or self._destroyed:
            return
        tab = self._quest_log_tab
        voting = False
        if tab in ("world", "main_story", "realm_story"):
            provider = _QUEST_GUIDE_REGISTRY.get(f"{tab}_entries")
            vote_open = _QUEST_GUIDE_REGISTRY.get("vote_open")
            try:
                local = Player.local()
                rows = provider(getattr(local, "id", 0)) if provider else []
            except Exception:
                rows = []
            try:
                voting = bool(tab != "realm_story" and vote_open and vote_open())
            except Exception:
                voting = False
            setattr(self, f"_{tab}_rows", rows)
            setattr(self, f"_{tab}_voting", voting)
        opened = getattr(self, "_quest_open_ids", None)
        if opened is None:
            opened = set(_QUEST_GUIDE_REGISTRY.get("default_open") or {"g0", "w1", "w3", "k0"})
            self._quest_open_ids = opened

        reg_tabs = _QUEST_GUIDE_REGISTRY.get("tabs") or [
            ("goal", "当前目标"),
            ("waves", "进程指南"),
            ("growth", "快捷操作"),
        ]
        tabs = [
            {
                "id": f"ql_t_{tid}",
                "label": tlbl,
                "active": tab == tid,
                "action": f"sys:quest_tab:{tid}",
                "w": 116 if len(reg_tabs) >= 6 else (108 if len(reg_tabs) >= 5 else 130),
                **btn_skin_props("tab_active" if tab == tid else "secondary"),
            }
            for tid, tlbl in reg_tabs
        ]

        sections_map = _QUEST_GUIDE_REGISTRY.get("sections") or {
            "goal": [
                ("g0", "当前对局任务指南", "#E8CF96", [
                    "· 本面板支持由地图玩法层通过 register_quest_guide() 注入自定义任务、首领机制与快捷键攻略。",
                ]),
            ],
            "waves": [
                ("w0", "进程说明", "#8BBBE8", [
                    "· 暂未注册波次与首领机制说明。",
                ]),
            ],
            "growth": [
                ("k0", "通用快捷键", "#7FD1A2", [
                    "· F1 选中英雄 · F9 任务指南 · F10 系统设置 · F12 战况记录 · ESC 关闭弹窗。",
                ]),
            ],
        }

        sig = (tab, repr(reg_tabs), repr(sections_map), repr(rows) if tab in ("world", "main_story", "realm_story") else "", voting, tuple(sorted(opened)))
        if sig == getattr(self, "_last_quest_sig", None):
            return
        self._last_quest_sig = sig

        acc_children: List[Dict[str, Any]] = []
        if tab in ("world", "main_story", "realm_story"):
            sections_map = {tab: rows}
            if voting:
                prompt = "#05 命运抉择" if tab == "main_story" else "#05 投票"
                acc_children.append({
                    "type": "button_row", "id": "ql_vote", "h": 36,
                    "buttons": [
                        {"id": f"ql_{option}", "label": f"{prompt} · {label}",
                         "action": f"sys:quest_vote:{option}", **btn_skin_props("primary")}
                        for option, label in (("light", "光明"), ("dark", "黑暗"))
                    ],
                })
        first_tab_key = reg_tabs[0][0] if reg_tabs else "goal"
        for aid, title, col, lines in sections_map.get(tab, sections_map.get(first_tab_key, [])):
            is_open = aid in opened
            arrow = "－" if is_open else "＋"
            acc_children.append({
                "type": "button",
                "id": f"ql_acc_{aid}",
                "label": f"{arrow}  {title}",
                "action": f"sys:quest_acc:{aid}",
                "w": 752,
                "h": 34,
                "text_color": "#F0E6D2" if is_open else "#C8BCA6",
                **btn_skin_props("tab_active" if is_open else "secondary"),
            })
            if is_open:
                for ln in lines:
                    acc_children.append({"type": "text", "text": f"    {ln}", "color": "#DDD3C0", "wrap": True})

        widgets: List[Dict[str, Any]] = [
            {
                "type": "header_banner",
                "left": "任务与玩法指南 (F9)",
                "right": "点击条目展开或收起",
                "accent": "#C5A56A",
                "h": 36,
                **_skin_props("header_banner"),
            },
            {"type": "tabs", "items": tabs, "h": 30},
            {"type": "separator"},
            {
                "type": "clip_box",
                "id": "ql_scroll_box",
                "w": 0,
                "h": 368,
                "border": False,
                "scroll": True,
                "children": acc_children,
            },
            {"type": "separator"},
            {
                "type": "button_row",
                "id": "ql_footer_row",
                "h": 36,
                "buttons": [
                    {"id": "ql_exp", "label": "全部展开", "action": "sys:quest_expand_all", **btn_skin_props("secondary")},
                    {"id": "ql_col", "label": "全部折叠", "action": "sys:quest_collapse_all", **btn_skin_props("secondary")},
                    {"id": "ql_close_btn", "label": "关闭", "action": "sys:quest_close", **btn_skin_props("secondary")},
                ],
            },
        ]
        imgui_overlay.set_window(self.WIN_QUEST_LOG, {
            "title": "任务与玩法指南 (F9)",
            "layer": int(ImGuiLayer.SYSTEM),
            "x": 560, "y": 120, "w": 800, "h": 576,
            "padding": [24, 20],
            "no_titlebar": True,
            "modal_dim": True,
            "topmost": True,
            "closable": True,
            "border_size": 0.0,
            "bg_alpha": 0.96,
            "no_scrollbar": True,
            "anim": "scale_in",
            **_skin_props("modal"),
            "visible": True,
            "widgets": widgets,
        })
        imgui_overlay.flush()

    def register_esc_closer(self, cb: Any) -> None:
        closers = getattr(self, "_esc_closers", None)
        if closers is None:
            self._esc_closers = [cb]
        elif cb not in closers:
            closers.append(cb)

    def unregister_esc_closer(self, cb: Any) -> None:
        closers = getattr(self, "_esc_closers", None)
        if closers is not None and cb in closers:
            closers.remove(cb)

    def _request_system_confirmation(self, action: str) -> None:
        if action not in ("leave_match", "quit_war3") or self._destroyed:
            return
        self._sys_confirm_action = action
        if not self._sys_menu_open:
            self.set_system_menu_open(True)
        else:
            self._sync_system_menu()

    def _cancel_system_confirmation(self) -> None:
        if not getattr(self, "_sys_confirm_action", None):
            return
        self._sys_confirm_action = None
        self._last_confirm_rendered = None
        imgui_overlay.remove_window(self.WIN_SYS_CONFIRM)
        imgui_overlay.flush()

    def _accept_system_confirmation(self) -> None:
        action = getattr(self, "_sys_confirm_action", None)
        if action not in ("leave_match", "quit_war3"):
            return
        self._sys_confirm_action = None
        self.set_system_menu_open(False)
        if action == "leave_match":
            self._leave_current_match()
        else:
            self._quit_war3_process()

    def _handle_esc_close(self) -> None:
        if getattr(self, "_sys_confirm_action", None):
            self._cancel_system_confirmation()
            return
        if self._sys_menu_open:
            self.set_system_menu_open(False)
            return
        if self._msg_log_open:
            self.set_message_log_open(False)
            return
        if self._quest_log_open:
            self.set_quest_log_open(False)
            return
        build = getattr(self._hud, "build_controller", None)
        if build is not None:
            if getattr(build, "is_placing", False):
                cancel = getattr(build, "request_cancel_construction", None)
                unit = getattr(self._hud, "_active_unit", None)
                if callable(cancel) and unit is not None:
                    cancel(unit)
                return
            if getattr(build, "is_menu_open", False):
                close = getattr(self._hud, "close_build_menu", None)
                if callable(close):
                    close()
                return
        cast = getattr(self._hud, "cast_controller", None)
        if cast is not None and (getattr(cast, "is_targeting", False) or getattr(cast, "is_carrying_item", False)):
            cancel = getattr(cast, "cancel_targeting", None)
            if callable(cancel):
                cancel()
            return
        for cb in reversed(list(getattr(self, "_esc_closers", ()))):
            try:
                if cb():
                    return
            except Exception:
                pass

    @staticmethod
    def _is_single_player() -> bool:
        if not in_war3() or cj is None:
            return True
        try:
            cnt = sum(1 for i in range(12) if Player(i).is_user() and Player(i).is_playing())
            return cnt <= 1
        except Exception:
            return True

    def _set_single_player_pause(self, paused: bool) -> None:
        if not in_war3() or cj is None:
            self._game_paused_by_menu = bool(paused)
            return
        if not self._is_single_player():
            self._game_paused_by_menu = False
            return
        try:
            if callable(getattr(cj, "PauseGame", None)):
                cj.PauseGame(bool(paused))
                self._game_paused_by_menu = bool(paused)
        except Exception:
            pass

    def _toggle_single_player_pause(self) -> None:
        self._set_single_player_pause(not self._game_paused_by_menu)
        self._sync_system_menu()

    def _focus_local_hero(self) -> None:
        cc = getattr(self._hud, "cast_controller", None)
        if cc is not None and getattr(cc, "_selected_loot_id", 0):
            cc.clear_selected_loot()
        hero = getattr(self._hud, "_hero", None)
        if hero is None or getattr(hero, "is_destroyed", False):
            return
        if in_war3() and cj is not None:
            try:
                cj.PanCameraToTimed(float(hero.x), float(hero.y), 0.12)
            except Exception:
                pass

    def _apply_camera_lock(self) -> None:
        self._hud._camera_locked_hero = bool(self._cfg_lock_camera)
        if not in_war3() or cj is None:
            return
        try:
            if self._cfg_lock_camera:
                hero = getattr(self._hud, "_hero", None)
                if hero is not None and not getattr(hero, "is_destroyed", False) and getattr(hero, "game_ref", None):
                    if callable(getattr(cj, "SetCameraTargetController", None)):
                        cj.SetCameraTargetController(hero.game_ref, 0.0, 0.0, False)
            else:
                if callable(getattr(cj, "ResetToGameCamera", None)):
                    cj.ResetToGameCamera(0.0)
                    self._apply_camera_distance(self._cfg_cam_dist)
        except Exception:
            pass

    def set_message_log_open(self, opened: bool) -> None:
        want = bool(opened)
        if want and getattr(self, "_sys_confirm_action", None):
            return
        if want:
            if self._sys_menu_open:
                self.set_system_menu_open(False)
            if self._quest_log_open:
                self.set_quest_log_open(False)
        if self._msg_log_open == want:
            return
        self._msg_log_open = want
        if not want:
            self._last_msg_log_sig = None
            imgui_overlay.remove_window(self.WIN_MSG_LOG)
            imgui_overlay.flush()
            return
        self._sync_message_log()

    def _sync_message_log(self) -> None:
        if not self._msg_log_open or self._destroyed:
            return
        try:
            ver, raw_entries = get_player_message_log()
        except Exception:
            ver, raw_entries = 0, []
        entries = []
        for entry in raw_entries or ():
            if not isinstance(entry, (tuple, list)) or len(entry) < 3:
                continue
            try:
                ts = int(entry[0])
            except (TypeError, ValueError, OverflowError):
                ts = 0
            entries.append((ts, _canonical_log_category(entry[1]), str(entry[2] or "")))
        self._last_msg_log_ver = ver
        flt = _canonical_log_category(getattr(self, "_msg_log_filter", "\u5168\u90e8"))
        log_sig = (ver, flt, tuple(entries[-80:]))
        if log_sig == getattr(self, "_last_msg_log_sig", None):
            return
        self._last_msg_log_sig = log_sig
        filtered = [e for e in entries if flt == "\u5168\u90e8" or _canonical_log_category(e[1]) == flt]

        cat_colors = {
            "\u6218\u51b5": "#E8C67D",
            "\u7cfb\u7edf": "#C9B99B",
            "\u804a\u5929": "#D6C5A2",
        }
        cat_bg = {
            "\u6218\u51b5": "#1A1410",
            "\u7cfb\u7edf": "#171310",
            "\u804a\u5929": "#171410",
        }
        cnt_battle = sum(1 for e in entries if e[1] == "\u6218\u51b5")
        cnt_sys = sum(1 for e in entries if e[1] == "\u7cfb\u7edf")
        cnt_chat = sum(1 for e in entries if e[1] == "\u804a\u5929")
        tabs = [
            {
                "id": f"ml_tab_{k}", "label": lbl, "active": flt == k, "action": f"sys:log_filter:{k}", "w": 116,
                **btn_skin_props("tab_active" if flt == k else "secondary"),
            }
            for k, lbl in (
                ("\u5168\u90e8", f"\u5168\u90e8 ({len(entries)})"),
                ("\u6218\u51b5", f"\u6218\u51b5 ({cnt_battle})"),
                ("\u7cfb\u7edf", f"\u7cfb\u7edf ({cnt_sys})"),
                ("\u804a\u5929", f"\u804a\u5929 ({cnt_chat})"),
            )
        ]
        log_children: List[Dict[str, Any]] = []
        if not filtered:
            log_children.append({
                "type": "clip_box",
                "id": "ml_empty_card",
                "w": 0,
                "h": 56,
                "border": True,
                "scroll": False,
                "bg_color": "#16120F",
                "border_color": "#3A2E23",
                "children": [
                    {"type": "text", "text": "暂无此类消息记录。", "color": "#948570"},
                ],
            })
        else:
            for idx, (ts_ms, cat, raw_text) in enumerate(reversed(filtered[-80:])):
                sec = max(0, int(ts_ms) // 1000)
                t_str = f"{sec // 60:02d}:{sec % 60:02d}"
                clean = _strip_wc3_colors(raw_text).strip()
                m = _WC3_FIRST_COLOR_RE.search(raw_text)
                cat_col = cat_colors.get(cat, "#DEC89A")
                raw_hex = m.group(1).upper() if m else ""
                # 将魔兽老式荧光绿/电光青收敛为暗黑3羊皮骨白或古金，仅保留告警暗红与暖金
                if raw_hex in ("FF4444", "FF5555", "FF6655", "FF3333", "D44B3E", "E06055"):
                    txt_col = "#DF6B60"
                elif raw_hex in ("FFD700", "FFE066", "FFCC44", "E8C67D", "FFAA44"):
                    txt_col = "#E8C67D"
                else:
                    txt_col = "#ECE2CE"
                est_lines = max(1, (len(clean) + 28) // 29)
                card_h = 46 + est_lines * 24 + 14
                log_children.append({
                    "type": "clip_box",
                    "id": f"ml_entry_{idx}",
                    "w": 0,
                    "h": card_h,
                    "border": True,
                    "scroll": False,
                    "bg_color": cat_bg.get(cat, "#181310"),
                    "border_color": "#3D3125",
                    **_skin_props("card_normal"),
                    "children": [
                        {
                            "type": "stat_row",
                            "id": f"ml_hdr_{idx}",
                            "left": cat,
                            "left_color": cat_col,
                            "right": t_str,
                            "right_color": "#948570",
                        },
                        {
                            "type": "text",
                            "id": f"ml_txt_{idx}",
                            "text": clean,
                            "color": txt_col,
                            "wrap": True,
                        },
                    ],
                })
        widgets: List[Dict[str, Any]] = [
            {
                "type": "header_banner",
                "left": "消息与战况记录 (F12)",
                "right": f"共 {len(filtered)} 条 · 最新置顶",
                "accent": "#B8A27A",
                "h": 34,
                **_skin_props("header_banner"),
            },
            {"type": "tabs", "items": tabs, "h": 30},
            {"type": "separator"},
            {
                "type": "clip_box",
                "id": "ml_scroll_box",
                "w": 0,
                "h": 388,
                "border": True,
                "scroll": True,
                "children": log_children,
            },
            {"type": "separator"},
            {
                "type": "button_row",
                "id": "ml_footer_btns",
                "h": 36,
                "buttons": [
                    {"id": "ml_clear", "label": "清空记录", "action": "sys:log_clear", **btn_skin_props("danger")},
                    {"id": "ml_close", "label": "关闭", "action": "sys:log_close", **btn_skin_props("secondary")},
                ],
            },
        ]

        imgui_overlay.set_window(self.WIN_MSG_LOG, {
            "title": "消息与战况记录 (F12)",
            "layer": int(ImGuiLayer.SYSTEM),
            "x": 560, "y": 114, "w": 800, "h": 594,
            "padding": [24, 20],
            "no_titlebar": True,
            "modal_dim": True,
            "topmost": True,
            "closable": True,
            "border_size": 0.0,
            "bg_alpha": 0.96,
            "no_scrollbar": True,
            "anim": "scale_in",
            **_skin_props("modal"),
            "visible": True,
            "widgets": widgets,
        })
        imgui_overlay.flush()

    def set_system_menu_open(self, opened: bool) -> None:
        want = bool(opened)
        if want:
            if self._msg_log_open:
                self.set_message_log_open(False)
            if self._quest_log_open:
                self.set_quest_log_open(False)
        if self._sys_menu_open == want and want:
            return
        self._sys_menu_open = want
        if not want:
            self._sys_confirm_action = None
            self._last_confirm_rendered = None
            self._last_sys_menu_sig = None
            if self._game_paused_by_menu:
                self._set_single_player_pause(False)
            imgui_overlay.remove_window(self.WIN_SYS_MENU)
            imgui_overlay.remove_window(self.WIN_SYS_CONFIRM)
            imgui_overlay.flush()
            return
        if self._is_single_player():
            self._set_single_player_pause(True)
        self._sync_system_menu()

    def _sync_system_menu(self) -> None:
        if not self._sys_menu_open or self._destroyed:
            return
        try:
            from data.version import MAP_VERSION
        except Exception:
            MAP_VERSION = "0.0.1"

        perf = imgui_overlay.get_perf_stats() if imgui_overlay.is_loaded else {}
        fps = _finite_clamp(perf.get("fps", 0.0), 0.0, 1000.0, 0.0)
        mem_mb = _finite_clamp(perf.get("working_set_kb", 0), 0.0, 1048576.0, 0.0) / 1024.0
        status_right = f"v{MAP_VERSION}" + (f" · {fps:.0f} FPS" if fps > 0 else "")

        tab = self._sys_menu_tab
        if tab in ("main", "settings", ""):
            tab = "display"
        cfg = self._graphics_config()
        for key in ("render_mode", "lut_preset", "lut_strength", "aa_mode", "aa_strength",
                    "shadow_quality", "volumetric_light", "water_reflection", "vfx_tier"):
            setattr(self, f"_cfg_{key}", cfg[key])
        self._cfg_csm_shadow = cfg["csm_shadow"]
        self._cfg_pbr_strength = cfg["pbr_strength"]
        self._cfg_grass_density = cfg["grass_density"]
        self._cfg_split_compare = cfg["split_compare"]
        graphics_sig = tuple(getattr(self, key, None) for key in _GRAPHICS_DEFAULTS)
        menu_sig = (tab, self._cfg_reset_ver, self._game_paused_by_menu, self._cfg_cam_dist,
                    self._cfg_music_enabled, self._cfg_sfx_enabled, self._cfg_music_vol,
                    self._cfg_sfx_vol, self._cfg_muted, self._cfg_overhead_bars,
                    self._cfg_floating_text, self._cfg_custom_cursor, self._cfg_lock_camera,
                    self._cfg_space_focus, self._cfg_cast_indicator, graphics_sig)
        telemetry_sig = (round(fps, 1), round(mem_mb, 1))
        now_ms = time.monotonic() * 1000.0
        telemetry_changed = telemetry_sig != getattr(self, "_last_sys_telemetry_sig", None)
        telemetry_due = now_ms - float(getattr(self, "_last_sys_telemetry_ms", 0.0)) >= 100.0
        if menu_sig == getattr(self, "_last_sys_menu_sig", None) and not (telemetry_changed and telemetry_due):
            self._sync_system_confirmation()
            return
        self._last_sys_menu_sig = menu_sig
        self._last_sys_telemetry_sig = telemetry_sig
        self._last_sys_telemetry_ms = now_ms
        self._sys_menu_tab = tab

        tabs = [
            {"id": "sys_t_disp", "label": "画面与镜头", "active": tab == "display", "action": "sys:tab:display", "w": 108, **btn_skin_props("tab_active" if tab == "display" else "secondary")},
            {"id": "sys_t_audio", "label": "音频设置", "active": tab == "audio", "action": "sys:tab:audio", "w": 96, **btn_skin_props("tab_active" if tab == "audio" else "secondary")},
            {"id": "sys_t_assist", "label": "操作辅助", "active": tab == "assist", "action": "sys:tab:assist", "w": 96, **btn_skin_props("tab_active" if tab == "assist" else "secondary")},
            {"id": "sys_t_help", "label": "操作说明", "active": tab == "help", "action": "sys:tab:help", "w": 96, **btn_skin_props("tab_active" if tab == "help" else "secondary")},
        ]
        pause_tag = "单人已自动暂停" if self._game_paused_by_menu else "ESC 返回游戏"
        widgets: List[Dict[str, Any]] = [
            {
                "type": "header_banner",
                "left": "系统菜单与设置 (F10)",
                "right": f"{status_right}  ·  {pause_tag}",
                "accent": "#C5A56A",
                "h": 36,
                **_skin_props("header_banner"),
            },
            {"type": "tabs", "items": tabs, "h": 30},
            {"type": "button", "id": "sys_cfg_rst", "label": "恢复默认", "action": "sys:cfg_reset", "w": 90, "h": 30, "same_line": True, **btn_skin_props("secondary")},
            {"type": "separator"},
        ]

        v = self._cfg_reset_ver
        body_widgets: List[Dict[str, Any]] = []
        if tab == "audio":
            body_widgets.extend([
                {
                    "type": "clip_box",
                    "id": "sys_card_bgm",
                    "w": 0,
                    "h": 112,
                    "border": True,
                    "scroll": False,
                    "bg_color": "#181310",
                    "border_color": "#3D3125",
                    **_skin_props("card_normal"),
                    "children": [
                        {"type": "text", "text": "背景音乐", "color": "#E8C67D", "font_size": 14},
                        {
                            "type": "checkbox",
                            "id": f"cfg_music_on_{v}",
                            "label": "启用背景音乐",
                            "action": "sys:cfg_music_on",
                            "checked": self._cfg_music_enabled,
                        },
                        {
                            "type": "slider",
                            "id": f"cfg_music_{v}",
                            "label": "背景音乐音量",
                            "action": "sys:cfg_music",
                            "value": self._cfg_music_vol,
                            "min": 0.0,
                            "max": 100.0,
                            "format": "%.0f%%",
                            "w": 340,
                        },
                    ],
                },
                {
                    "type": "clip_box",
                    "id": "sys_card_sfx",
                    "w": 0,
                    "h": 112,
                    "border": True,
                    "scroll": False,
                    "bg_color": "#181310",
                    "border_color": "#3D3125",
                    **_skin_props("card_normal"),
                    "children": [
                        {"type": "text", "text": "技能与战斗音效", "color": "#E8C67D", "font_size": 14},
                        {
                            "type": "checkbox",
                            "id": f"cfg_sfx_on_{v}",
                            "label": "启用技能与战斗音效",
                            "action": "sys:cfg_sfx_on",
                            "checked": self._cfg_sfx_enabled,
                        },
                        {
                            "type": "slider",
                            "id": f"cfg_sfx_{v}",
                            "label": "战斗音效音量",
                            "action": "sys:cfg_sfx",
                            "value": self._cfg_sfx_vol,
                            "min": 0.0,
                            "max": 100.0,
                            "format": "%.0f%%",
                            "w": 340,
                        },
                    ],
                },
                {
                    "type": "clip_box",
                    "id": "sys_card_mute",
                    "w": 0,
                    "h": 54,
                    "border": True,
                    "scroll": False,
                    "bg_color": "#1F1413",
                    "border_color": "#54322C",
                    **_skin_props("card_normal"),
                    "children": [
                        {
                            "type": "checkbox",
                            "id": f"cfg_mute_{v}",
                            "label": "一键静音全部音乐与音效",
                            "action": "sys:cfg_mute",
                            "checked": self._cfg_muted,
                        },
                    ],
                },
            ])
        elif tab == "assist":
            body_widgets.extend([
                {
                    "type": "clip_box",
                    "id": "sys_card_cast_assist",
                    "w": 0,
                    "h": 114,
                    "border": True,
                    "scroll": False,
                    "bg_color": "#181310",
                    "border_color": "#3D3125",
                    **_skin_props("card_normal"),
                    "children": [
                        {"type": "text", "text": "施法与光标辅助", "color": "#E8C67D", "font_size": 14},
                        {
                            "type": "checkbox",
                            "id": f"cfg_ind_{v}",
                            "label": "技能施法范围指示器（地面光圈与方向线）",
                            "action": "sys:cfg_ind",
                            "checked": self._cfg_cast_indicator,
                        },
                        {
                            "type": "checkbox",
                            "id": f"cfg_cursor_{v}",
                            "label": "暗黑高清光标（施法 / 攻击时自动变色）",
                            "action": "sys:cfg_cursor",
                            "checked": self._cfg_custom_cursor,
                        },
                    ],
                },
                {
                    "type": "clip_box",
                    "id": "sys_card_cam_assist",
                    "w": 0,
                    "h": 146,
                    "border": True,
                    "scroll": False,
                    "bg_color": "#181310",
                    "border_color": "#3D3125",
                    **_skin_props("card_normal"),
                    "children": [
                        {"type": "text", "text": "镜头与视野控制", "color": "#E8C67D", "font_size": 14},
                        {
                            "type": "checkbox",
                            "id": f"cfg_space_{v}",
                            "label": "按空格键 (Space) 快速拉回主英雄视野",
                            "action": "sys:cfg_space",
                            "checked": self._cfg_space_focus,
                        },
                        {
                            "type": "checkbox",
                            "id": f"cfg_lock_cam_{v}",
                            "label": "锁定镜头始终跟随当前英雄移动",
                            "action": "sys:cfg_lock_cam",
                            "checked": self._cfg_lock_camera,
                        },
                        {
                            "type": "checkbox",
                            "id": f"cfg_wheel_cam_{v}",
                            "label": "鼠标滚轮调整镜头视距高低",
                            "action": "sys:cfg_wheel_cam",
                            "checked": getattr(self, "_cfg_wheel_height", True),
                        },
                    ],
                },
            ])
        elif tab == "help":
            custom_help = _QUEST_GUIDE_REGISTRY.get("help_rows")
            if custom_help:
                body_widgets.extend(custom_help)
            else:
                body_widgets.extend([
                    {"type": "text", "text": "通用快捷键与操作", "color": "#E8C67D", "font_size": 14},
                    {"type": "stat_row", "left": "F9 / F10 / F12", "left_color": "#E2BA68", "right": "任务指南 / 系统菜单 / 消息战况记录", "right_color": "#ECE2CE"},
                    {"type": "stat_row", "left": "F1 / Space / ESC", "left_color": "#E2BA68", "right": "选中英雄 / 聚焦英雄 / 关闭弹窗或取消施法", "right_color": "#ECE2CE"},
                    {"type": "stat_row", "left": "鼠标滚轮", "left_color": "#E2BA68", "right": "调整镜头视距高低", "right_color": "#ECE2CE"},
                    {"type": "stat_row", "left": "2×3 背包左/右键", "left_color": "#E2BA68", "right": "左键使用 · 右键丢弃或交付 · 拖拽换格", "right_color": "#ECE2CE"},
                ])
        else:
            body_widgets.extend([
                {
                    "type": "clip_box",
                    "id": "sys_card_camera",
                    "w": 0,
                    "h": 148,
                    "border": True,
                    "scroll": False,
                    "bg_color": "#181310",
                    "border_color": "#3D3125",
                    **_skin_props("card_normal"),
                    "children": [
                        {
                            "type": "stat_row",
                            "left": "镜头视距与视野",
                            "left_color": "#E8C67D",
                            "right": f"当前视距 {int(self._cfg_cam_dist)}（推荐 1650 ~ 2100）",
                            "right_color": "#CEC2AA",
                        },
                        {
                            "type": "slider",
                            "id": f"cfg_cam_{v}",
                            "label": "默认镜头高度",
                            "action": "sys:cfg_cam",
                            "value": self._cfg_cam_dist,
                            "min": _CAMERA_MIN_DISTANCE,
                            "max": _CAMERA_MAX_DISTANCE,
                            "format": "%.0f",
                            "w": 360,
                            "tooltip": "支持鼠标滚轮直接调整镜头视距高低；推荐 1650 ~ 2100 宽视野防守",
                        },
                        {
                            "type": "checkbox",
                            "id": f"cfg_lock_cam_{v}",
                            "label": "锁定英雄镜头（始终跟随英雄移动）",
                            "action": "sys:cfg_lock_cam",
                            "checked": self._cfg_lock_camera,
                        },
                        {
                            "type": "checkbox",
                            "id": f"cfg_space_{v}",
                            "label": "按空格键 (Space) 瞬间聚焦英雄",
                            "action": "sys:cfg_space",
                            "checked": self._cfg_space_focus,
                        },
                    ],
                },
                {
                    "type": "clip_box",
                    "id": "sys_card_visuals",
                    "w": 0,
                    "h": 114,
                    "border": True,
                    "scroll": False,
                    "bg_color": "#181310",
                    "border_color": "#3D3125",
                    **_skin_props("card_normal"),
                    "children": [
                        {"type": "text", "text": "战斗画面与性能", "color": "#E8C67D", "font_size": 14},
                        {
                            "type": "checkbox",
                            "id": f"cfg_bars_{v}",
                            "label": "显示单位头顶血条（团战卡顿时可关闭）",
                            "action": "sys:cfg_bars",
                            "checked": self._cfg_overhead_bars,
                        },
                        {
                            "type": "checkbox",
                            "id": f"cfg_ftext_{v}",
                            "label": "显示战斗伤害与暴击飘字",
                            "action": "sys:cfg_ftext",
                            "checked": self._cfg_floating_text,
                        },
                    ],
                },
                {
                    "type": "clip_box",
                    "id": "sys_card_render_vfx",
                    "w": 0,
                    "h": 450,
                    "border": True,
                    "scroll": True,
                    "bg_color": "#181310",
                    "border_color": "#3D3125",
                    **_skin_props("card_normal"),
                    "children": [
                        {"type": "text", "text": "渲染与特效 v0.6.0", "color": "#E8C67D", "font_size": 14},
                        {"type": "slider", "id": f"cfg_render_mode_{v}", "label": "渲染模式（0-2）", "action": "sys:cfg_render_mode", "value": self._cfg_render_mode, "min": 0, "max": 2, "format": "%.0f", "w": 300},
                        {"type": "slider", "id": f"cfg_lut_preset_{v}", "label": "色调预设", "action": "sys:cfg_lut_preset", "value": self._cfg_lut_preset, "min": 0, "max": 4, "format": "%.0f", "w": 300},
                        {"type": "slider", "id": f"cfg_lut_strength_{v}", "label": "色调强度", "action": "sys:cfg_lut_strength", "value": self._cfg_lut_strength, "min": 0, "max": 100, "format": "%.0f%%", "w": 300},
                        {"type": "slider", "id": f"cfg_aa_mode_{v}", "label": "抗锯齿模式", "action": "sys:cfg_aa_mode", "value": self._cfg_aa_mode, "min": 0, "max": 3, "format": "%.0f", "w": 300},
                        {"type": "slider", "id": f"cfg_aa_strength_{v}", "label": "抗锯齿强度", "action": "sys:cfg_aa_strength", "value": self._cfg_aa_strength, "min": 0, "max": 100, "format": "%.0f%%", "w": 300},
                        {"type": "slider", "id": f"cfg_shadow_quality_{v}", "label": "阴影质量", "action": "sys:cfg_shadow_quality", "value": self._cfg_shadow_quality, "min": 0, "max": 3, "format": "%.0f", "w": 300},
                        {"type": "slider", "id": f"cfg_csm_shadow_{v}", "label": "级联阴影强度", "action": "sys:cfg_csm_shadow", "value": self._cfg_csm_shadow, "min": 0, "max": 100, "format": "%.0f%%", "w": 300},
                        {"type": "slider", "id": f"cfg_pbr_strength_{v}", "label": "物理材质强度", "action": "sys:cfg_pbr_strength", "value": self._cfg_pbr_strength, "min": 0, "max": 100, "format": "%.0f%%", "w": 300},
                        {"type": "slider", "id": f"cfg_grass_density_{v}", "label": "草地密度", "action": "sys:cfg_grass_density", "value": self._cfg_grass_density, "min": 0, "max": 100, "format": "%.0f%%", "w": 300},
                        {"type": "slider", "id": f"cfg_volumetric_light_{v}", "label": "体积光强度", "action": "sys:cfg_volumetric_light", "value": self._cfg_volumetric_light, "min": 0, "max": 100, "format": "%.0f%%", "w": 300},
                        {"type": "slider", "id": f"cfg_water_reflection_{v}", "label": "水面反射", "action": "sys:cfg_water_reflection", "value": self._cfg_water_reflection, "min": 0, "max": 100, "format": "%.0f%%", "w": 300},
                        {"type": "checkbox", "id": f"cfg_agx_{v}", "label": "色调映射", "action": "sys:cfg_agx", "checked": self._cfg_agx_tonemap},
                        {"type": "slider", "id": f"cfg_split_compare_{v}", "label": "分屏对比", "action": "sys:cfg_split_compare", "value": self._cfg_split_compare, "min": 0.0, "max": 1.0, "format": "%.2f", "w": 300},
                        {"type": "slider", "id": f"cfg_ssao_strength_{v}", "label": "环境遮蔽强度", "action": "sys:cfg_ssao_strength", "value": self._cfg_ssao_strength, "min": 0, "max": 150, "format": "%.0f", "w": 300},
                        {"type": "slider", "id": f"cfg_bloom_intensity_{v}", "label": "泛光强度", "action": "sys:cfg_bloom_intensity", "value": self._cfg_bloom_intensity, "min": 0, "max": 200, "format": "%.0f", "w": 300},
                        {"type": "slider", "id": f"cfg_cas_sharpness_{v}", "label": "锐化强度", "action": "sys:cfg_cas_sharpness", "value": self._cfg_cas_sharpness, "min": 0, "max": 100, "format": "%.0f%%", "w": 300},
                        {"type": "checkbox", "id": f"cfg_ssao_on_{v}", "label": "环境遮蔽", "action": "sys:cfg_ssao_on", "checked": self._cfg_ssao_on},
                        {"type": "checkbox", "id": f"cfg_water_on_{v}", "label": "水面增强", "action": "sys:cfg_water_on", "checked": self._cfg_water_on},
                        {"type": "checkbox", "id": f"cfg_terrain2_on_{v}", "label": "地形双阶段", "action": "sys:cfg_terrain2_on", "checked": self._cfg_terrain2_on},
                        {"type": "checkbox", "id": f"cfg_hfog_on_{v}", "label": "高度雾", "action": "sys:cfg_hfog_on", "checked": self._cfg_hfog_on},
                        {"type": "checkbox", "id": f"cfg_distort_on_{v}", "label": "画面畸变", "action": "sys:cfg_distort_on", "checked": self._cfg_distort_on},
                        {"type": "slider", "id": f"cfg_vfx_tier_{v}", "label": "特效等级", "action": "sys:cfg_vfx_tier", "value": self._cfg_vfx_tier, "min": 0, "max": 2, "format": "%.0f", "w": 300},
                    ],
                },
            ])

        widgets.append({
            "type": "clip_box",
            "id": "sys_body_box",
            "w": 0,
            "h": 318,
            "border": True,
            "scroll": tab in ("display", "help"),
            "bg_color": "#0D0A08",
            "border_color": "#332920",
            "children": body_widgets,
        })
        widgets.append({"type": "separator"})

        sub_btns: List[Dict[str, Any]] = []
        if self._is_single_player():
            sub_btns.append({
                "id": "sys_btn_pause",
                "label": "取消暂停" if self._game_paused_by_menu else "暂停战局",
                "action": "sys:toggle_pause",
                **btn_skin_props("tab_active" if self._game_paused_by_menu else "secondary"),
            })
        sub_btns.extend([
            {"id": "sys_btn_quest", "label": "任务 (F9)", "action": "sys:open_quest", **btn_skin_props("secondary")},
            {"id": "sys_btn_log", "label": "记录 (F12)", "action": "sys:open_log", **btn_skin_props("secondary")},
            {"id": "sys_btn_leave", "label": "退出对局", "action": "sys:leave_match", **btn_skin_props("danger")},
            {"id": "sys_btn_quit", "label": "退出魔兽", "action": "sys:quit_war3", **btn_skin_props("danger")},
        ])
        widgets.append({
            "type": "button_row",
            "id": "sys_footer_sub",
            "h": 34,
            "buttons": sub_btns,
        })
        widgets.append({
            "type": "button_row",
            "id": "sys_footer_primary",
            "h": 38,
            "buttons": [
                {"id": "sys_btn_resume", "label": "继续游戏", "action": "sys:resume", **btn_skin_props("primary")},
            ],
        })

        imgui_overlay.set_window(self.WIN_SYS_MENU, {
            "title": "系统菜单与设置 (F10)",
            "layer": int(ImGuiLayer.SYSTEM),
            "x": 580, "y": 140, "w": 760, "h": 566,
            "padding": [24, 20],
            "no_titlebar": True,
            "modal_dim": True,
            "topmost": True,
            "closable": True,
            "border_size": 0.0,
            "bg_alpha": 0.96,
            "no_scrollbar": True,
            "anim": "scale_in",
            **_skin_props("modal"),
            "visible": True,
            "widgets": widgets,
        })
        self._sync_system_confirmation()
        imgui_overlay.flush()

    def _sync_system_confirmation(self) -> None:
        action = getattr(self, "_sys_confirm_action", None)
        if not action or not self._sys_menu_open or self._destroyed:
            if getattr(self, "_last_confirm_rendered", None) is not None:
                imgui_overlay.remove_window(self.WIN_SYS_CONFIRM)
                self._last_confirm_rendered = None
            return
        if action == getattr(self, "_last_confirm_rendered", None):
            return
        label = "退出当前对局" if action == "leave_match" else "退出魔兽"
        imgui_overlay.set_window(self.WIN_SYS_CONFIRM, {
            "title": "确认操作",
            "layer": int(ImGuiLayer.SYSTEM) + 1,
            "x": 720, "y": 390, "w": 480, "h": 188,
            "no_titlebar": True,
            "modal_dim": True,
            "topmost": True,
            "closable": False,
            "visible": True,
            "widgets": [
                {"type": "text", "text": f"确定要{label}吗？此操作无法撤销。", "wrap": True},
                {"type": "button_row", "id": "sys_confirm_buttons", "h": 38, "buttons": [
                    {"id": "sys_confirm_ok", "label": "确认", "action": "sys:confirm_ok", **btn_skin_props("danger")},
                    {"id": "sys_confirm_cancel", "label": "取消", "action": "sys:confirm_cancel", **btn_skin_props("secondary")},
                ]},
            ],
        })
        self._last_confirm_rendered = action

    def reset(self) -> None:
        if getattr(self, "_destroyed", False):
            return
        if getattr(self, "_game_paused_by_menu", False):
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
        for wid in (self.WIN_SYS_MENU, self.WIN_SYS_CONFIRM, self.WIN_MSG_LOG, self.WIN_QUEST_LOG):
            imgui_overlay.remove_window(wid)
        imgui_overlay.flush()

    def shutdown(self) -> None:
        destroy = getattr(self, "destroy", None)
        if callable(destroy):
            destroy()
        else:
            self.reset()
            self._destroyed = True

    def _load_user_settings(self) -> None:
        """实机启动时直接从魔兽注册表读取原版声音配置（不写额外本地配置文件）。"""
        if not in_war3():
            return
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Blizzard Entertainment\Warcraft III\Sound") as k:
                try:
                    self._cfg_music_enabled = bool(int(winreg.QueryValueEx(k, "music")[0]))
                except Exception:
                    pass
                try:
                    self._cfg_sfx_enabled = bool(int(winreg.QueryValueEx(k, "sfx")[0]))
                except Exception:
                    pass
                try:
                    self._cfg_music_vol = max(0.0, min(100.0, float(winreg.QueryValueEx(k, "musicvolume")[0])))
                except Exception:
                    pass
                try:
                    self._cfg_sfx_vol = max(0.0, min(100.0, float(winreg.QueryValueEx(k, "sfxvolume")[0])))
                except Exception:
                    pass
        except Exception:
            pass
        self._apply_audio_settings(sync_registry=False)

    @staticmethod
    def _apply_camera_distance(dist: float) -> None:
        setter = getattr(camera, "set_height", None)
        if callable(setter):
            setter(
                _finite_clamp(dist, _CAMERA_MIN_DISTANCE, _CAMERA_MAX_DISTANCE, _CAMERA_DEFAULT_DISTANCE),
                duration=0.15,
                min_dist=_CAMERA_MIN_DISTANCE,
                max_dist=_CAMERA_MAX_DISTANCE,
                lock_angles=True,
            )

    def _apply_audio_settings(self, *, sync_registry: bool = False) -> None:
        if not in_war3() or cj is None:
            return
        self._cfg_music_vol = _finite_clamp(self._cfg_music_vol, 0.0, 100.0, 80.0)
        self._cfg_sfx_vol = _finite_clamp(self._cfg_sfx_vol, 0.0, 100.0, 100.0)
        music_on = (not self._cfg_muted) and self._cfg_music_enabled
        sfx_on = (not self._cfg_muted) and self._cfg_sfx_enabled
        m_ratio = max(0.0, min(1.0, self._cfg_music_vol / 100.0)) if music_on else 0.0
        s_ratio = max(0.0, min(1.0, self._cfg_sfx_vol / 100.0)) if sfx_on else 0.0
        try:
            if callable(getattr(cj, "SetMusicVolume", None)):
                cj.SetMusicVolume(int(round(m_ratio * 127.0)))
            if music_on and m_ratio > 0.0:
                if callable(getattr(cj, "ResumeMusic", None)):
                    cj.ResumeMusic()
            else:
                if callable(getattr(cj, "StopMusic", None)):
                    cj.StopMusic(False)
        except Exception:
            pass
        try:
            if callable(getattr(cj, "VolumeGroupSetVolume", None)) and callable(getattr(cj, "ConvertVolumeGroup", None)):
                for gid in range(8):
                    # 5 = SOUND_VOLUMEGROUP_MUSIC，其余 0..4,6,7 为单位/战斗/技能/UI/环境/火焰音效通道
                    v = m_ratio if gid == 5 else s_ratio
                    cj.VolumeGroupSetVolume(cj.ConvertVolumeGroup(gid), float(v))
        except Exception:
            pass
        if sync_registry:
            try:
                import winreg  # type: ignore

                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Blizzard Entertainment\Warcraft III\Sound") as k:
                    winreg.SetValueEx(k, "music", 0, winreg.REG_DWORD, 1 if music_on else 0)
                    winreg.SetValueEx(k, "sfx", 0, winreg.REG_DWORD, 1 if sfx_on else 0)
                    winreg.SetValueEx(k, "musicvolume", 0, winreg.REG_DWORD, int(round(self._cfg_music_vol)))
                    winreg.SetValueEx(k, "sfxvolume", 0, winreg.REG_DWORD, int(round(self._cfg_sfx_vol)))
            except Exception:
                pass

    def _apply_display_settings(self) -> None:
        ob = getattr(self._hud, "overhead_bars", None)
        if ob is not None:
            ob.enabled = bool(self._cfg_overhead_bars)
            try:
                ob.refresh()
            except Exception:
                pass
        try:
            from core.m19_feedback import floating_text

            floating_text.enabled = bool(self._cfg_floating_text)
        except Exception:
            pass
        cc = getattr(self._hud, "cast_controller", None)
        ind = getattr(cc, "indicator", None) if cc is not None else None
        if ind is not None:
            ind.enabled = bool(self._cfg_cast_indicator)
            if not ind.enabled:
                ind.hide()
        imgui_overlay.set_cursor("normal", enabled=bool(self._cfg_custom_cursor))
        imgui_overlay.flush()

    def _graphics_config(self) -> Dict[str, Any]:
        """Return the generic v0.5.0 graphics settings in UI and normalized forms."""
        lut_strength = _finite_int(getattr(self, "_cfg_lut_strength", 0), 0, 100, 0)
        ssao_strength = _finite_int(getattr(self, "_cfg_ssao_strength", 0), 0, 150, 0)
        bloom_intensity = _finite_int(getattr(self, "_cfg_bloom_intensity", 0), 0, 200, 0)
        cas_sharpness = _finite_int(getattr(self, "_cfg_cas_sharpness", 0), 0, 100, 0)
        csm_shadow = _finite_int(getattr(self, "_cfg_csm_shadow", 78), 0, 100, 78)
        pbr_strength = _finite_int(getattr(self, "_cfg_pbr_strength", 75), 0, 100, 75)
        grass_density = _finite_int(getattr(self, "_cfg_grass_density", 85), 0, 100, 85)
        return {
            "render_mode": _finite_int(getattr(self, "_cfg_render_mode", 2), 0, 2, 2),
            "lut_preset": _finite_int(getattr(self, "_cfg_lut_preset", 0), 0, 4, 0),
            "lut_strength": lut_strength,
            "lut_strength_normalized": lut_strength / 100.0,
            "aa_mode": _finite_int(getattr(self, "_cfg_aa_mode", 1), 0, 3, 1),
            "aa_strength": _finite_int(getattr(self, "_cfg_aa_strength", 50), 0, 100, 50),
            "aa_strength_normalized": _finite_int(getattr(self, "_cfg_aa_strength", 50), 0, 100, 50) / 100.0,
            "shadow_quality": _finite_int(getattr(self, "_cfg_shadow_quality", 2), 0, 3, 2),
            "csm_shadow": csm_shadow,
            "csm_shadow_strength": csm_shadow / 100.0,
            "pbr_strength": pbr_strength,
            "pbr_strength_normalized": pbr_strength / 100.0,
            "grass_density": grass_density,
            "grass_density_normalized": grass_density / 100.0,
            "volumetric_light": _finite_int(getattr(self, "_cfg_volumetric_light", 50), 0, 100, 50),
            "volumetric_light_normalized": _finite_int(getattr(self, "_cfg_volumetric_light", 50), 0, 100, 50) / 100.0,
            "water_reflection": _finite_int(getattr(self, "_cfg_water_reflection", 50), 0, 100, 50),
            "water_reflection_normalized": _finite_int(getattr(self, "_cfg_water_reflection", 50), 0, 100, 50) / 100.0,
            "agx_tonemap": bool(getattr(self, "_cfg_agx_tonemap", True)),
            "split_compare": _finite_clamp(getattr(self, "_cfg_split_compare", 0.0), 0.0, 1.0, 0.0),
            "ssao_on": bool(getattr(self, "_cfg_ssao_on", True)),
            "ssao_strength": ssao_strength,
            "ssao_strength_normalized": ssao_strength / 100.0,
            "bloom_intensity": bloom_intensity,
            "bloom_intensity_normalized": bloom_intensity / 50.0,
            "cas_sharpness": cas_sharpness,
            "cas_sharpness_normalized": cas_sharpness / 100.0,
            "water_on": bool(getattr(self, "_cfg_water_on", False)),
            "terrain2_on": bool(getattr(self, "_cfg_terrain2_on", False)),
            "hfog_on": bool(getattr(self, "_cfg_hfog_on", False)),
            "distort_on": bool(getattr(self, "_cfg_distort_on", True)),
            "vfx_tier": _finite_int(getattr(self, "_cfg_vfx_tier", 2), 0, 2, 2),
        }

    def _apply_graphics_settings(self) -> None:
        """Apply Render & VFX settings through gameplay hooks or the safe client fallback."""
        cfg = self._graphics_config()
        payload = dict(cfg)
        payload.update({f"_cfg_{key}": value for key, value in cfg.items() if key in {
            "render_mode", "lut_preset", "lut_strength", "aa_mode", "aa_strength",
            "shadow_quality", "csm_shadow", "pbr_strength", "grass_density",
            "volumetric_light", "water_reflection", "agx_tonemap", "split_compare",
            "ssao_on", "ssao_strength",
            "bloom_intensity", "cas_sharpness", "water_on", "terrain2_on", "hfog_on",
            "distort_on", "vfx_tier",
        }})
        if _GRAPHICS_APPLIERS:
            for applier in tuple(_GRAPHICS_APPLIERS):
                try:
                    applier(dict(payload))
                except Exception:
                    pass
            return
        try:
            from utils import modern_fx_client

            fx = modern_fx_client.get_client()
            try:
                fx.set_takeover_mode(cfg["render_mode"])
            except Exception:
                pass
            try:
                tier = cfg["vfx_tier"]
                builder = getattr(modern_fx_client, "make_v050_render_config", None)
                if not callable(builder):
                    raise RuntimeError("v0.5.0 config builder unavailable")
                v050 = builder(
                    bloom_levels=max(1, min(4, 1 + tier)),
                    bloom_radius=1.0,
                    bloom_karis_enable=1 if tier > 0 else 0,
                    ssao_enable=1 if cfg["ssao_on"] else 0,
                    ssao_strength=cfg["ssao_strength_normalized"],
                    cas_sharpness=cfg["cas_sharpness_normalized"],
                    lut_preset=cfg["lut_preset"],
                    lut_strength=cfg["lut_strength_normalized"],
                    water_enhance_enable=1 if cfg["water_on"] else 0,
                    terrain_2stage_enable=1 if cfg["terrain2_on"] else 0,
                    height_fog_enable=1 if cfg["hfog_on"] else 0,
                    height_fog_density=0.35 if cfg["hfog_on"] else 0.0,
                    distortion_enable=1 if cfg["distort_on"] else 0,
                )
                if not bool(fx.set_v050_config(v050)):
                    raise RuntimeError("set_v050_config rejected the bounded configuration")
            except Exception:
                pass
            params = {
                "lut_preset": float(cfg["lut_preset"]),
                "lut_strength": float(cfg["lut_strength_normalized"]),
                "aa_mode": float(cfg["aa_mode"]),
                "aa_strength": float(cfg["aa_strength"] / 100.0),
                "shadow_quality": float(cfg["shadow_quality"]),
                "csm_shadow_strength": float(cfg["csm_shadow_strength"]),
                "pbr_strength": float(cfg["pbr_strength_normalized"]),
                "grass_density": float(cfg["grass_density_normalized"]),
                "volumetric_light": float(cfg["volumetric_light_normalized"]),
                "water_reflection": float(cfg["water_reflection_normalized"]),
                "agx_tonemap": 1.0 if cfg["agx_tonemap"] else 0.0,
                "split_compare_x": float(cfg["split_compare"]),
                "ssao_strength": float(cfg["ssao_strength_normalized"]),
                "bloom_intensity": float(cfg["bloom_intensity_normalized"]),
                "cas_sharpness": float(cfg["cas_sharpness_normalized"]),
                "water_enhance": 1.0 if cfg["water_on"] else 0.0,
                "terrain_2stage": 1.0 if cfg["terrain2_on"] else 0.0,
                "height_fog_density": 0.35 if cfg["hfog_on"] else 0.0,
                "distortion_enable": 1.0 if cfg["distort_on"] else 0.0,
            }
            setter = getattr(fx, "set_render_param", None)
            if not callable(setter):
                setter = getattr(fx, "set_param", None)
            if callable(setter):
                for key, value in params.items():
                    try:
                        setter(key, value)
                    except Exception:
                        pass
        except Exception:
            pass

    @staticmethod
    def _leave_current_match() -> None:
        if not in_war3() or cj is None:
            return
        try:
            # 仅调用本地安全的 EndGame(False) 离开对局，绝不在本地异步回调里调用 CustomDefeatBJ
            if callable(getattr(cj, "EndGame", None)):
                cj.EndGame(False)
        except Exception:
            pass

    @staticmethod
    def _quit_war3_process() -> None:
        if not in_war3():
            return
        try:
            imgui_overlay.shutdown()
        except Exception:
            pass
        try:
            import ctypes as _ct

            k32 = _ct.windll.kernel32
            k32.TerminateProcess(k32.GetCurrentProcess(), 0)
        except Exception:
            _os._exit(0)


__all__ = [
    "ImGuiSystemMenusMixin",
    "register_graphics_applier",
    "register_help_rows",
    "register_quest_guide",
]
