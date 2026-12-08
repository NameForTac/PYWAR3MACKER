# -*- coding: utf-8 -*-
"""
gameplay/match_session.py — 《暗黑圣域防线》正式单局全流程编排器
流程：进图隐藏原生 UI & 建圣域基地 → 弹出 3×5 选英雄大厅 → 锁定英雄自动绑定通用 HUD 并开启第 1 波
      → 右上角常驻快捷栏（商店/练功房/秘境/回城/停怪/升级基地）→ 自动三选一天赋 → 15 波 Boss → 局末结算。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from combat.c10_inventory import Inventory
from combat.c11_loot import world_loot
from core import Player, Unit, bus, log_info, wait as timer_wait
from core.m01_platform import cj, in_war3
from core.m05_timer import FrameTimer, loop as timer_loop
from game_ui import CustomWar3HUD
from gameplay.heroes import HERO_ORDERED_IDS, HeroController, spawn_hero_by_id
from gameplay.loot_affix import create_resonance_core, default_boss_loot_table, equip_flower_runtime
from gameplay.match_stats import match_stats_tracker
from gameplay.rooms import room_arena_manager
from gameplay.shop_craft import shop_craft_manager
from gameplay.talent_draft import talent_draft_manager
from gameplay.ui.imgui_views import (
    ImGuiHeroSelectView,
    ImGuiMatchInfoHUD,
    ImGuiQuickActionBar,
    ImGuiSettlementView,
    ImGuiShopCraftView,
    ImGuiTalentDraftView,
)
from gameplay.wave_spawner import DEFAULT_15_WAVES, DEFAULT_M1_WAVES, DefenseWaveManager, SanctuaryBase
from ui.u11_sync_bridge import ui_sync
from ui.u14_imgui_bridge import imgui_overlay


class GameMatchSession:
    """《暗黑圣域防线》完整对局生命周期管理器（支持 1~4 人联机同步）。"""

    def __init__(self, *, full_15_waves: bool = True, player_count: int = 1) -> None:
        self.full_15_waves = full_15_waves
        self.player_count = max(1, min(4, int(player_count)))
        self.heroes: Dict[int, HeroController] = {}
        self.base: Optional[SanctuaryBase] = None
        self.wave_mgr: Optional[DefenseWaveManager] = None
        self.war3_hud: Optional[CustomWar3HUD] = None

        self.match_hud: Optional[MatchInfoHUD] = None
        self.quick_bar: Optional[QuickActionBar] = None
        self.shop_panel: Optional[ShopCraftPanel] = None
        self.talent_panel: Optional[TalentDraftPanel] = None
        self.hero_lobby: Optional[HeroSelectLobbyPanel] = None
        self.settlement_panel: Optional[SettlementPanel] = None

        self._subs = []
        self._heartbeat_timer: Optional[FrameTimer] = None
        self._reviving_pids: set[int] = set()
        self._running = False
        self._waves_started = False

    def hero_unit_of(self, player_id: int) -> Optional[Unit]:
        hc = self.heroes.get(player_id)
        return hc.unit if hc is not None else None

    def start(
        self,
        *,
        default_hero_id: str = "h01_paladin",
        open_lobby: bool = True,
        wait_for_hero_pick: bool = False,
        attach_war3_hud: bool = False,
    ) -> None:
        if self._running:
            self.stop()
        self._running = True
        self._waves_started = False

        # 1. 启动所有玩法子系统与联机同步通道
        equip_flower_runtime.init()
        match_stats_tracker.init()
        match_stats_tracker.reset()
        room_arena_manager.init()
        shop_craft_manager.bind_hero_resolver(self.hero_unit_of)
        shop_craft_manager.init_sync()
        talent_draft_manager.bind_hero_resolver(self.hero_unit_of)
        talent_draft_manager.init()
        ui_sync.on("gameplay:hero_select", self._on_sync_hero_select)
        ui_sync.on("gameplay:room_action", self._on_sync_room_action)
        ui_sync.on("gameplay:base_pause", self._on_sync_base_pause)
        ui_sync.on("gameplay:base_upgrade", self._on_sync_base_upgrade)

        # 2. 创建圣域水晶主基地与通用自研 HUD
        base_unit = Unit.create(0, "htow", 0.0, -680.0, 270.0)
        self.base = SanctuaryBase(base_unit, max_hp=25000.0)
        if attach_war3_hud:
            self.war3_hud = CustomWar3HUD(hide_native=True, embed_native_minimap=False, refresh_ms=100)
            local_p = Player.local() if in_war3() else Player(0)
            self.war3_hud.bind_hero(None, player=local_p)

        # 3. 准备波次管理器（正式模式等玩家锁英雄后再开第 1 波）
        waves = DEFAULT_15_WAVES if self.full_15_waves else DEFAULT_M1_WAVES
        self.wave_mgr = DefenseWaveManager(
            base=self.base,
            spawn_points=[(0.0, 620.0), (-360.0, 560.0), (360.0, 560.0)],
            waves=waves,
            player_count=self.player_count,
        )

        # 4. 构建全部纯 Dear ImGui 游戏专属 UI 面板
        self.match_hud = ImGuiMatchInfoHUD(self.wave_mgr)
        self.shop_panel = ImGuiShopCraftView(visible=False, hero_resolver=self.hero_unit_of)
        self.quick_bar = ImGuiQuickActionBar(
            on_toggle_shop=lambda: self.shop_panel.toggle() if self.shop_panel else None,
            visible=not wait_for_hero_pick,
        )
        self.talent_panel = ImGuiTalentDraftView()
        self.hero_lobby = ImGuiHeroSelectView(
            visible=open_lobby or wait_for_hero_pick,
            allow_close=not wait_for_hero_pick,
        )
        self.settlement_panel = ImGuiSettlementView(match_stats_tracker)

        # 5. 串联关键对局事件（英雄阵亡复活、等级触发三选一、Boss 击杀发紫/橙三选一、胜负结算）
        self._subs = [
            bus.on("combat:unit_killed", self._on_unit_killed_check_revive),
            bus.on("gameplay:talent_offered", self._on_talent_offered),
            bus.on("game:boss_killed", self._on_boss_killed),
            bus.on("game:victory", self._on_victory),
            bus.on("game:defeat", self._on_defeat),
        ]
        self._heartbeat_timer = timer_loop(500, self._on_session_heartbeat)

        # 6. 非等待选人模式则直接生成默认英雄并开波
        if not wait_for_hero_pick:
            self.select_hero(0, default_hero_id)
            self._begin_waves_if_needed()

        if in_war3() and cj is not None:
            try:
                cj.PanCameraToTimed(0.0, -420.0, 0.25)
            except Exception:
                pass
        if imgui_overlay.is_loaded:
            imgui_overlay.flush()
        log_info(f"[MatchSession] 对局已就绪 (波次={len(waves)}, 人数={self.player_count}, 等待选人={wait_for_hero_pick})")

    def _begin_waves_if_needed(self) -> None:
        if self._waves_started or self.wave_mgr is None:
            return
        self._waves_started = True
        self.wave_mgr.start()
        if self.quick_bar is not None:
            self.quick_bar.show()

    def select_hero(self, player_id: int, hero_id: str) -> HeroController:
        first_pick = player_id not in self.heroes
        old = self.heroes.pop(player_id, None)
        if old is not None:
            old.destroy()
            if not old.unit.is_destroyed:
                old.unit.remove()
        hc = spawn_hero_by_id(hero_id, player_id, 0.0, -360.0, 90.0)
        self.heroes[player_id] = hc
        match_stats_tracker.register_player(player_id, f"{hc.PROFILE.title}·{hc.PROFILE.name}")

        if first_pick:
            p = Player(player_id)
            p.gold = max(p.gold, 1500)
            p.lumber = max(p.lumber, 10)
            Inventory.of(hc.unit, capacity=6).add_item(create_resonance_core("炽焰共鸣魔核", 0.35, rarity=4), 1)
            default_boss_loot_table.drop_at(0.0, -240.0, tier=1, count=2)

        # 本地玩家英雄自动绑定至通用自研 HUD（头像 + 6 技能栏 + 6 格背包）
        local_pid = Player.local().id if in_war3() else 0
        if self.war3_hud is not None and player_id == local_pid:
            self.war3_hud.bind_hero(hc.unit, player=Player(player_id))

        self._begin_waves_if_needed()
        return hc

    def _on_sync_hero_select(self, player: Any, _btn: Any = None, payload: Any = None) -> None:
        if not self._running or not isinstance(payload, dict):
            return
        pid = int(getattr(player, "id", player))
        hid = str(payload.get("hero_id", ""))
        if hid in HERO_ORDERED_IDS:
            hc = self.select_hero(pid, hid)
            Player(pid).send_message(
                f"|cff00ff88[圣域出战]|r 已锁定 {hc.PROFILE.title}·{hc.PROFILE.name}，第 1 波备战倒计时开始！",
                12.0,
            )

    @staticmethod
    def _pan_camera_for(player_id: int, x: float, y: float, duration: float = 0.25) -> None:
        """纯本地镜头平移（仅本地玩家生效，100% 联机零异步）。"""
        if in_war3() and cj is not None and Player.local().id == player_id:
            try:
                cj.PanCameraToTimed(float(x), float(y), float(duration))
            except Exception:
                pass

    def _on_session_heartbeat(self, _t: Any = None) -> None:
        if not self._running:
            return
        # 1. 自动检测英雄等级节点 (5/10/15/20/25) 触发三选一天赋进化
        for hc in list(self.heroes.values()):
            u = hc.unit
            if u.is_destroyed or not u.is_alive():
                continue
            lv = int(getattr(u, "level", 1) or 1)
            if lv >= 5:
                talent_draft_manager.check_level_trigger(u, lv)

    def _on_unit_killed_check_revive(self, _killer: Any, victim: Any = None, *_args: Any) -> None:
        if not self._running or victim is None:
            return
        for pid, hc in list(self.heroes.items()):
            if hc.unit is victim and pid not in self._reviving_pids:
                self._reviving_pids.add(pid)
                Player(pid).send_message("|cffff5555[英雄阵亡]|r 你已阵亡，6 秒后将在圣域水晶处满血复活！", 8.0)

                def _do_revive(_t: Any = None, _pid: int = pid, _u: Unit = victim) -> None:
                    self._reviving_pids.discard(_pid)
                    if not self._running or _u.is_destroyed:
                        return
                    rx, ry = 0.0, -480.0
                    if hasattr(_u, "revive"):
                        _u.revive(rx, ry)
                    _u._logic_alive = True
                    _u.set("生命", float(_u.max_life))
                    if float(getattr(_u, "max_mana", 0.0)) > 0.0:
                        _u.set("魔法", float(_u.max_mana))
                    self._pan_camera_for(_pid, rx, ry, 0.25)
                    Player(_pid).send_message("|cff00ff88[圣域复活]|r 英雄已满血复活，重返战场！", 8.0)

                timer_wait(6000, _do_revive)
                break

    def _on_sync_room_action(self, player: Any, _btn: Any = None, payload: Any = None) -> None:
        if not self._running or not isinstance(payload, dict):
            return
        pid = int(getattr(player, "id", player))
        hero = self.hero_unit_of(pid)
        if hero is None or hero.is_destroyed or not hero.is_alive():
            return
        kind = str(payload.get("kind", ""))
        if kind in ("gold", "exp", "lumber"):
            cx, cy = room_arena_manager.enter_training_room(hero, mode=kind, tier=1)
            self._pan_camera_for(pid, cx, cy)
            Player(pid).send_message(f"|cff00ccff[练功房]|r 已传送至 {pid + 1} 号练功房（模式={kind}）", 6.0)
        elif kind in ("set_dungeon", "affix_mine", "exclusive_trial"):
            hc = self.heroes.get(pid)
            hid = hc.PROFILE.hero_id if hc else "h01_paladin"
            boss = room_arena_manager.enter_challenge(hero, kind, tier=1, hero_id=hid)
            if boss is not None:
                self._pan_camera_for(pid, hero.x, hero.y)
                Player(pid).send_message(f"|cffffaa00[挑战秘境]|r 已进入 [{kind}]，击败 Boss 赢取丰厚奖励！", 8.0)
        elif kind == "home":
            hx, hy = room_arena_manager.return_home(hero)
            self._pan_camera_for(pid, hx, hy)
            Player(pid).send_message("|cff00ff88[回城]|r 已安全传回圣域基地", 5.0)

    def _on_sync_base_pause(self, player: Any, _btn: Any = None, _payload: Any = None) -> None:
        if not self._running or self.wave_mgr is None:
            return
        pid = int(getattr(player, "id", player))
        if self.wave_mgr.trigger_pause_wave(120_000):
            Player(pid).send_message("|cff00ffcc[圣域静滞]|r 停怪已开启，暂停进攻 120 秒！", 10.0)
        else:
            Player(pid).send_message("|cffff6666[圣域静滞]|r 本局停怪次数已用完或尚未开波", 8.0)

    def _on_sync_base_upgrade(self, player: Any, _btn: Any = None, _payload: Any = None) -> None:
        if not self._running or self.base is None:
            return
        pid = int(getattr(player, "id", player))
        p = Player(pid)
        if p.gold < 500:
            p.send_message("|cffff6666[基地升级]|r 金币不足（需要 500 金币）", 6.0)
            return
        p.gold -= 500
        lv = self.base.upgrade()
        p.send_message(f"|cff00ff88[基地升级]|r 圣域水晶已升至 Lv.{lv}（护甲 +8，生命上限 +5000）", 8.0)

    def _on_talent_offered(self, hero: Unit, cards: Any, reason: str = "天赋进化") -> None:
        local_pid = Player.local().id if in_war3() else 0
        if self.talent_panel is not None and hero is self.hero_unit_of(local_pid):
            self.talent_panel.present(cards, reason=reason)

    def _on_boss_killed(self, boss: Any, *_args: Any) -> None:
        for hc in self.heroes.values():
            if not hc.unit.is_destroyed and hc.unit.is_alive():
                talent_draft_manager.offer_draft(hc.unit, min_rarity=3, reason=f"斩杀 {boss.name}")

    def _on_victory(self, _wm: Any) -> None:
        if self.settlement_panel is not None and self.wave_mgr is not None:
            self.settlement_panel.show_result(victory=True, wave_reached=len(self.wave_mgr.waves))

    def _on_defeat(self, _wm: Any) -> None:
        if self.settlement_panel is not None and self.wave_mgr is not None:
            self.settlement_panel.show_result(victory=False, wave_reached=self.wave_mgr.current_wave_idx + 1)

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self._waves_started = False
        self._reviving_pids.clear()
        if self._heartbeat_timer is not None:
            self._heartbeat_timer.remove()
            self._heartbeat_timer = None
        for sub in self._subs:
            sub.remove()
        self._subs.clear()

        if self.wave_mgr is not None:
            self.wave_mgr.stop()
            self.wave_mgr = None
        room_arena_manager.stop()

        for panel in (
            self.match_hud,
            self.quick_bar,
            self.shop_panel,
            self.talent_panel,
            self.hero_lobby,
            self.settlement_panel,
            self.war3_hud,
        ):
            if panel is not None:
                panel.destroy()
        self.match_hud = self.quick_bar = self.shop_panel = None
        self.talent_panel = self.hero_lobby = self.settlement_panel = self.war3_hud = None

        for hc in list(self.heroes.values()):
            hc.destroy()
            if not hc.unit.is_destroyed:
                hc.unit.remove()
        self.heroes.clear()
        if self.base is not None and not self.base.unit.is_destroyed:
            self.base.unit.remove()
        self.base = None
        world_loot.clear()


__all__ = ["GameMatchSession"]
