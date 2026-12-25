# -*- coding: utf-8 -*-
"""
game_ui/hud_overhead_bars.py — 通用自研单位头顶血条/蓝条管理器（C++ 级 bind_unit 零每帧投影开销 + 对象池复用）

设计特点：
1. 纯通用引擎框架层组件（零游戏业务耦合），通过 `Widget.bind_unit(u)` 调用 `DzFrameBindWidget` / `MHFrame_BindToUnit`
   直接将血条锚定到单位头顶，避免每帧在 Python 侧做世界投影；
2. 惰性对象池（默认上限 80 条），死亡/销毁/回池单位立即解绑隐藏并回收复用，300 怪同屏依然稳锁 60 FPS；
3. 自动区分敌我染色（己方绿 `#33DD55` / 友军青 `#33CCFF` / 敌军红 `#EE3333`），英雄自动额外显示蓝条（`#3388FF`）；
4. 脏检查缓存：血蓝比例变化 ≥ 0.4% 才刷新进度条，极大降低 JAPI 调用次数。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.m04_object_manager import ObjectManager
from core.m10_player import Player
from core.m12_unit import Unit
from core.m13_hero import Hero
from ui.u04_widget import UILayer
from ui.u05_panel import Panel
from ui.u08_progress import Progress
from ui.u14_imgui_bridge import hex_to_abgr_u32, imgui_overlay

COLOR_SELF = "#33DD55"
COLOR_ALLY = "#33CCFF"
COLOR_ENEMY = "#EE3333"
COLOR_MANA = "#3388FF"


class _PooledUnitBar:
    """单个可复用的头顶血条/蓝条控件组（全部鼠标穿透，绝不拦截点击）。"""

    def __init__(self, idx: int) -> None:
        self.root = Panel(
            x=0,
            y=0,
            w=76,
            h=10,
            alpha=0.78,
            level=-1,
            layer=UILayer.WORLD,
            visible=False,
            block_pointer=False,
            name=f"overhead_bar_{idx}",
        )
        self.root.interactive = False
        self.root.block_pointer = False

        self.hp_bar = Progress(
            x=2,
            y=2,
            w=72,
            h=6,
            value=100.0,
            max_value=100.0,
            bar_color=COLOR_ENEMY,
            show_text=False,
            padding=0.0,
            parent=self.root,
            name=f"overhead_hp_{idx}",
        )
        self.hp_bar.interactive = False
        self.hp_bar.block_pointer = False

        self.mp_bar = Progress(
            x=2,
            y=9,
            w=72,
            h=3,
            value=100.0,
            max_value=100.0,
            bar_color=COLOR_MANA,
            show_text=False,
            padding=0.0,
            parent=self.root,
            visible=False,
            name=f"overhead_mp_{idx}",
        )
        self.mp_bar.interactive = False
        self.mp_bar.block_pointer = False

        self.bound_unit_id: int = 0
        self.last_hp_ratio: float = -1.0
        self.last_mp_ratio: float = -1.0
        self.last_color: str = COLOR_ENEMY
        self.last_is_hero: bool = False

    def attach(self, unit: Unit, *, is_hero: bool, color: str) -> None:
        uid = id(unit)
        if self.last_is_hero != is_hero:
            self.last_is_hero = is_hero
            if is_hero:
                self.root.set_size(96, 15)
                self.hp_bar.set_size(92, 7)
                self.mp_bar.set_size(92, 4)
                self.mp_bar.show()
            else:
                self.root.set_size(76, 10)
                self.hp_bar.set_size(72, 6)
                self.mp_bar.hide()
        if self.bound_unit_id != uid:
            self.root.unbind_unit()
            self.root.bind_unit(unit)
            self.bound_unit_id = uid
            self.last_hp_ratio = -1.0
            self.last_mp_ratio = -1.0
        if self.last_color != color:
            self.last_color = color
            if hasattr(self.hp_bar, "set_bar_color"):
                self.hp_bar.set_bar_color(color)
        if not self.root.visible:
            self.root.show()

    def update_values(self, hp: float, max_hp: float, mp: float, max_mp: float, *, show_mp: bool) -> None:
        mhp = max(1.0, float(max_hp))
        hr = max(0.0, min(1.0, float(hp) / mhp))
        if abs(hr - self.last_hp_ratio) >= 0.004:
            self.last_hp_ratio = hr
            self.hp_bar.set_value(hr * 100.0, 100.0)
        if show_mp and max_mp > 0.0:
            mr = max(0.0, min(1.0, float(mp) / float(max_mp)))
            if abs(mr - self.last_mp_ratio) >= 0.004:
                self.last_mp_ratio = mr
                self.mp_bar.set_value(mr * 100.0, 100.0)
            if not self.mp_bar.visible:
                self.mp_bar.show()
        elif self.mp_bar.visible:
            self.mp_bar.hide()

    def detach(self) -> None:
        if self.bound_unit_id != 0:
            self.root.unbind_unit()
            self.bound_unit_id = 0
        self.last_hp_ratio = -1.0
        self.last_mp_ratio = -1.0
        if self.root.visible:
            self.root.hide()

    def destroy(self) -> None:
        self.detach()
        if not self.root.destroyed:
            self.root.destroy()


class UnitOverheadBarManager:
    """全局单位头顶血条对象池管理器（英雄优先 + 敌我染色 + 零每帧投影开销）。"""

    def __init__(self, *, max_bars: int = 80) -> None:
        self.max_bars = max(8, int(max_bars))
        self._destroyed = False
        self._active: Dict[int, _PooledUnitBar] = {}  # id(unit) -> bar
        self._free: List[_PooledUnitBar] = []
        self._created_count: int = 0
        self._imgui_active_count: int = 0
        self._imgui_candidates: List[tuple[Any, int, bool, int]] = []
        self.last_alive_units: List[Unit] = []

    @property
    def active_count(self) -> int:
        if imgui_overlay.is_loaded:
            return self._imgui_active_count
        return len(self._active)

    def _acquire_bar(self) -> Optional[_PooledUnitBar]:
        if self._free:
            return self._free.pop()
        if self._created_count >= self.max_bars:
            return None
        bar = _PooledUnitBar(self._created_count)
        self._created_count += 1
        return bar

    def _release_bar(self, uid: int) -> None:
        bar = self._active.pop(uid, None)
        if bar is not None:
            bar.detach()
            self._free.append(bar)

    @staticmethod
    def _is_eligible(u: Any) -> bool:
        if getattr(u, "is_destroyed", False) or getattr(u, "_in_pool", False):
            return False
        if getattr(u, "_is_loot_dummy", False):
            return False
        if callable(getattr(u, "is_alive", None)) and not u.is_alive():
            return False
        return float(getattr(u, "max_life", 0.0)) > 0.0

    @staticmethod
    def _color_for(u: Unit, local_player: Player) -> str:
        owner = getattr(u, "owner", None)
        if owner is None:
            return COLOR_ENEMY
        if owner == local_player:
            return COLOR_SELF
        if local_player.is_ally(owner):
            return COLOR_ALLY
        return COLOR_ENEMY

    def refresh(self, local_player: Optional[Player] = None) -> None:
        if self._destroyed:
            return
        lp = local_player or Player.get(0)

        # 收集当前存活合法单位（英雄优先，其次已受伤单位，其余按顺序截断至 max_bars）
        all_alive: List[Unit] = [u for u in ObjectManager.all_of(Unit) if self._is_eligible(u)]
        self.last_alive_units = all_alive
        candidates = all_alive
        if len(candidates) > self.max_bars:
            candidates = sorted(
                all_alive,
                key=lambda u: (
                    0 if isinstance(u, Hero) else 1,
                    0 if float(u.life) < float(u.max_life) else 1,
                ),
            )[: self.max_bars]

        wanted_ids = {id(u) for u in candidates}

        # 32 位魔兽实机启用常驻 mmr_engine.dll (mmr_w3ui) 时：
        # 优先走「Python 10Hz 推白名单 + DLL 每帧 60FPS 原生直读坐标/血蓝/悬停阵营」（支持 512 单位，Python 零高频轮询）
        if imgui_overlay.is_loaded:
            if imgui_overlay.has_native_unit_reader:
                tracked = []
                for u in candidates:
                    hid = int(u.get_id()) if callable(getattr(u, "get_id", None)) else 0
                    if not hid:
                        continue
                    is_hero = isinstance(u, Hero)
                    owner = getattr(u, "owner", None)
                    is_ally = (owner == lp) or (owner is not None and lp.is_ally(owner))
                    flags = (1 if is_hero else 0) | (2 if is_hero else 0) | (4 if is_ally else 8)
                    tracked.append((
                        hid,
                        hex_to_abgr_u32(self._color_for(u, lp)),
                        185.0 if is_hero else 145.0,
                        flags,
                    ))
                self._imgui_active_count = len(tracked)
                imgui_overlay.submit_tracked_units_bin(tracked)
                return

            self._imgui_candidates = [
                (
                    u,
                    id(u) & 0xFFFFFFFF,
                    isinstance(u, Hero),
                    hex_to_abgr_u32(self._color_for(u, lp)),
                    4 if (getattr(u, "owner", None) == lp or (getattr(u, "owner", None) is not None and lp.is_ally(getattr(u, "owner", None)))) else 8,
                )
                for u in candidates
            ]
            self.refresh_fast()
            return

        # 先回收已死亡/离屏/超出配额的旧血条
        for old_uid in list(self._active.keys()):
            if old_uid not in wanted_ids:
                self._release_bar(old_uid)

        # 挂载并刷新血蓝值
        for u in candidates:
            uid = id(u)
            bar = self._active.get(uid)
            if bar is None:
                bar = self._acquire_bar()
                if bar is None:
                    break
                self._active[uid] = bar
            is_hero = isinstance(u, Hero)
            color = self._color_for(u, lp)
            bar.attach(u, is_hero=is_hero, color=color)
            max_mp = float(getattr(u, "max_mana", 0.0)) if is_hero else 0.0
            cur_mp = float(getattr(u, "mana", 0.0)) if is_hero else 0.0
            bar.update_values(float(u.life), float(u.max_life), cur_mp, max_mp, show_mp=is_hero and max_mp > 0.0)

    def refresh_fast(self) -> None:
        """60Hz 极速位置与血蓝同步（复用 10Hz 已过滤的候选单位列表，零扫描、零排序、零 JSON）。"""
        if self._destroyed or not imgui_overlay.is_loaded:
            return
        cands = self._imgui_candidates
        if not cands:
            if self._imgui_active_count > 0:
                self._imgui_active_count = 0
                imgui_overlay.submit_world_bars_bin([])
            return
        bin_bars = []
        for u, uid_u32, is_hero, col_u32, faction_bit in cands:
            if getattr(u, "is_destroyed", False) or getattr(u, "_in_pool", False):
                continue
            life = float(u.life)
            if life <= 0.0:
                continue
            mhp = float(u.max_life)
            if mhp <= 0.0:
                continue
            hr = life / mhp
            if hr > 1.0:
                hr = 1.0
            if is_hero:
                max_mp = float(getattr(u, "max_mana", 0.0))
                mp_ratio = min(1.0, max(0.0, float(getattr(u, "mana", 0.0)) / max_mp)) if max_mp > 0.0 else -1.0
                wz = float(getattr(u, "fly_height", 0.0) or 0.0) + 185.0
                flags = 1 | faction_bit
            else:
                mp_ratio = -1.0
                wz = float(getattr(u, "fly_height", 0.0) or 0.0) + 145.0
                flags = faction_bit
            bin_bars.append((uid_u32, float(u.x), float(u.y), wz, hr, mp_ratio, col_u32, flags))
        self._imgui_active_count = len(bin_bars)
        imgui_overlay.submit_world_bars_bin(bin_bars)

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        self._imgui_active_count = 0
        self._imgui_candidates.clear()
        self.last_alive_units = []
        if imgui_overlay.is_loaded:
            imgui_overlay.submit_tracked_units_bin([])
            imgui_overlay.submit_world_bars_bin([])
        for bar in list(self._active.values()):
            bar.destroy()
        self._active.clear()
        for bar in self._free:
            bar.destroy()
        self._free.clear()


__all__ = ["UnitOverheadBarManager"]
