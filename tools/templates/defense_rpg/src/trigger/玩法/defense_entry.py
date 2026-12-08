# -*- coding: utf-8 -*-
"""
trigger/玩法/defense_entry.py — 《暗黑圣域防线》正式对局启动入口（纯净无测试代码）
"""
from __future__ import annotations

from typing import Optional

from core import Player, log_info
from core.m01_backend import get_backend
from core.m01_platform import in_war3
from gameplay import GameMatchSession
from ui import imgui_overlay, init_ui

_active_session: Optional[GameMatchSession] = None


def _count_human_players() -> int:
    if not in_war3():
        return 1
    cnt = sum(1 for i in range(4) if Player(i).is_user() and Player(i).is_playing())
    return max(1, cnt)


def start_formal_match() -> GameMatchSession:
    """正式进入《暗黑圣域防线》：init_ui 自动加载 ImGui DLL，拉起自研 HUD 并弹出选英雄大厅。"""
    global _active_session
    init_ui(load_fdf=True)

    if _active_session is not None:
        _active_session.stop()

    player_count = _count_human_players()
    _active_session = GameMatchSession(full_15_waves=True, player_count=player_count)
    _active_session.start(
        open_lobby=True,
        wait_for_hero_pick=True,
        attach_war3_hud=True,
    )

    try:
        from data.version import MAP_VERSION
    except Exception:
        MAP_VERSION = "1.0.0"

    hs = get_backend().get_anim_hook_status()
    anim_tag = f"DLL-Hook {hs['hooks']}/2" if hs["active"] else "SoftLock"
    ui_tag = f"Dear ImGui ({imgui_overlay.backend_name})" if imgui_overlay.is_loaded else "DzUI"
    Player.local().send_message(
        f"|cff00ff88【暗黑圣域防线 v{MAP_VERSION}】|r |cff66ccff[UI: {ui_tag} | Anim: {anim_tag}]|r 请在选英雄大厅中选择你的英雄并点击「锁定出战」！",
        18.0,
    )
    log_info(f"[DefenseEntry] 正式对局已启动 (玩家数={player_count}, UI={ui_tag}, Anim={anim_tag})")
    return _active_session


def get_active_session() -> Optional[GameMatchSession]:
    return _active_session
