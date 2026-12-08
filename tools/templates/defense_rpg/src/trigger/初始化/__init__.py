# -*- coding: utf-8 -*-
"""
trigger/初始化/__init__.py — 《暗黑圣域防线》纯净正式启动入口
流程：第 0 帧启动 6 层纯 Python 引擎基座并隐藏魔兽原生 UI → 50ms 后进入正式对局（3×5 选英雄大厅）。
"""
from __future__ import annotations

import bootstrap
from combat import damage_pipeline
from combat.c08_caster import skill_caster
from combat.c09_command import command_executor
from combat.c10_inventory import inventory_sync
from combat.c11_loot import world_loot
from core import Player, floating_text, wait
from core.m01_platform import cj, in_war3
from core.m18_terrain import terrain
from core.m21_diagnostics import desync_probe
from trigger.玩法 import start_formal_match
from ui import hide_war3_native_ui
from ui.u11_sync_bridge import ui_sync

# 1. 启动底层基座（war3map.py 已驱动 async_engine，传 False 防止双 Tick）
bootstrap.start(
    drive_async_engine=False,
    max_move_speed=1000.0,
    disable_auto_pause=True,
    unlock_blp_limit=True,
)
damage_pipeline.install_mh_hooks()

# 2. 开局第 0 帧预初始化全部 16 个玩家对象与同步通道，保证联机确定性
Player.all_players(16)
terrain.init()
desync_probe.init()
skill_caster.init()
command_executor.init()
inventory_sync.init()
world_loot.init()
ui_sync.init()
floating_text.enable_combat_bridge()

# 3. 第 0 帧隐藏原生 UI 与战争迷雾（零闪烁、零残留）
if in_war3():
    hide_war3_native_ui(keep_minimap=False)
    try:
        cj.FogEnable(False)
        cj.FogMaskEnable(False)
    except Exception:
        pass


def _boot_game(_t=None) -> None:
    start_formal_match()


# 开局 50ms 启动正式对局与 3×5 选英雄大厅
wait(50, _boot_game)
