# -*- coding: utf-8 -*-
"""
战斗内核 11：纯 Python 地面掉落物系统（combat.c11_loot）

采用方案 A（完全脱离魔兽原生 Item 句柄与 AInv 6 格物品栏限制）：
1. 地面表现层：
   - 3D 掉落物模型（默认宝箱，可通过 `ItemSpec.extra["world_model"]` 自定义）+ 按品质（1~5）分色光柱特效；
   - 可选常驻地面名称标签（`[史诗] 霜之哀伤 x1`，按品质染色，拾取/过期自动销毁）；
   - 落点自动走 `terrain.find_safe_point()`，绝不掉进墙里、悬崖内或地图边界外。
2. 交互与拾取：
   - 接通 `inventory:item_dropped` 事件：背包丢弃物品自动落到地面；
   - 右键点击地面掉落物 → 通过同步通道 `"loot:pickup"` 验权后自动走近并拾取（支持满包保留/部分堆叠拾取）；
   - 支持一键拾取周围（`pickup_nearby` / `request_pickup_nearby`）与自动吸取标记（`auto_pickup=True`）；
   - 支持掉落归属保护期（`protect_ms`）、超时自动清理（`expire_ms`）与最大同屏数量上限（`max_loots`）。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Union

from combat.c08_caster import SkillCaster
from combat.c10_inventory import Inventory, ItemSpec, ItemStack, item_registry
from core.m01_platform import cj, in_war3, rand_float
from core.m02_event import bus
from core.m04_object_manager import ObjectManager
from core.m05_timer import FrameTimer, clock as logic_clock_ms, loop as timer_loop, wait as timer_wait
from core.m07_sync import sync
from core.m12_unit import Unit
from core.m14_effect import Effect
from core.m18_terrain import terrain
from core.m19_feedback import floating_text

LOOT_PICKUP_SYNC_KEY = "loot:pickup"
DEFAULT_LOOT_MODEL = "Objects\\InventoryItems\\TreasureChest\\treasurechest.mdl"


@dataclass(frozen=True)
class RarityVisual:
    """装备/物品品质视觉预设。"""

    label: str
    color_rgba: Tuple[int, int, int, int]
    beam_model: str = ""
    font_size: float = 0.021


RARITY_VISUALS: Dict[int, RarityVisual] = {
    1: RarityVisual("普通", (255, 255, 255, 255), beam_model=""),
    2: RarityVisual("优秀", (80, 255, 110, 255), beam_model="Abilities\\Spells\\NightElf\\Tranquility\\TranquilityTarget.mdl"),
    3: RarityVisual("精良", (80, 170, 255, 255), beam_model="Abilities\\Spells\\Human\\Resurrect\\ResurrectTarget.mdl"),
    4: RarityVisual("史诗", (200, 90, 255, 255), beam_model="Abilities\\Spells\\Undead\\DarkRitual\\DarkRitualTarget.mdl"),
    5: RarityVisual("传说", (255, 165, 30, 255), beam_model="Abilities\\Spells\\Human\\HolyBolt\\HolyBoltSpecialArt.mdl"),
}


def _get_rarity_visual(rarity: int) -> RarityVisual:
    r = max(1, min(5, int(rarity or 1)))
    return RARITY_VISUALS.get(r, RARITY_VISUALS[1])


class GroundLoot:
    """大世界地面上的单个掉落物实体（纯 Python 托管，零原生 Item 依赖）。"""

    def __init__(
        self,
        loot_id: int,
        stack: ItemStack,
        x: float,
        y: float,
        *,
        owner_player: Any = None,
        protect_until_ms: int = 0,
        expire_at_ms: int = 0,
        auto_pickup: bool = False,
        pickup_radius: float = 160.0,
        show_label: bool = True,
    ) -> None:
        self.loot_id: int = int(loot_id)
        self.stack: ItemStack = stack
        self.x: float = float(x)
        self.y: float = float(y)
        self.owner_player: Any = owner_player
        self.protect_until_ms: int = int(protect_until_ms)
        self.expire_at_ms: int = int(expire_at_ms)
        self.created_ms: int = int(logic_clock_ms())
        self.auto_pickup: bool = bool(auto_pickup)
        self.pickup_radius: float = max(32.0, float(pickup_radius))
        self.show_label: bool = bool(show_label)
        self.is_destroyed: bool = False

        self.model_effect: Optional[Effect] = None
        self.beam_effect: Optional[Effect] = None
        self._label_tag: Any = None

        self._create_visuals()

    @property
    def item_id(self) -> str:
        return self.stack.item_id

    @property
    def rarity(self) -> int:
        return int(self.stack.spec.rarity)

    def format_label(self) -> str:
        vis = _get_rarity_visual(self.rarity)
        suffix = f" x{self.stack.count}" if self.stack.count > 1 else ""
        if self.rarity >= 2:
            return f"[{vis.label}] {self.stack.name}{suffix}"
        return f"{self.stack.name}{suffix}"

    def _create_visuals(self) -> None:
        vis = _get_rarity_visual(self.rarity)
        world_model = str(self.stack.spec.extra.get("world_model") or DEFAULT_LOOT_MODEL)
        beam_model = str(self.stack.spec.extra.get("beam_model", vis.beam_model) or "")

        try:
            self.model_effect = Effect.create(world_model, self.x, self.y)
        except Exception:
            self.model_effect = None

        if beam_model:
            try:
                self.beam_effect = Effect.create(beam_model, self.x, self.y)
            except Exception:
                self.beam_effect = None

        if self.show_label and in_war3():
            self._create_or_update_label()

    def _create_or_update_label(self) -> None:
        if not in_war3() or self.is_destroyed:
            return
        try:
            from war3 import common_jass as cj  # type: ignore

            vis = _get_rarity_visual(self.rarity)
            if self._label_tag is None:
                self._label_tag = cj.CreateTextTag()
                if not self._label_tag:
                    return
                cj.SetTextTagPermanent(self._label_tag, True)
                cj.SetTextTagPos(self._label_tag, self.x, self.y, 40.0)
                cj.SetTextTagColor(
                    self._label_tag,
                    vis.color_rgba[0],
                    vis.color_rgba[1],
                    vis.color_rgba[2],
                    vis.color_rgba[3],
                )
            cj.SetTextTagText(self._label_tag, self.format_label(), vis.font_size)
            cj.SetTextTagVisibility(self._label_tag, True)
        except Exception:
            pass

    def refresh_label(self) -> None:
        if self.show_label and in_war3():
            self._create_or_update_label()

    def distance_to(self, x: float, y: float) -> float:
        return math.hypot(self.x - float(x), self.y - float(y))

    def is_expired(self, now_ms: Optional[int] = None) -> bool:
        if self.expire_at_ms <= 0:
            return False
        now = int(logic_clock_ms()) if now_ms is None else int(now_ms)
        return now >= self.expire_at_ms

    def can_be_picked_by(self, unit: Any, now_ms: Optional[int] = None) -> bool:
        if self.is_destroyed or unit is None or getattr(unit, "is_destroyed", False):
            return False
        if not Inventory.has_inventory(unit):
            return False
        if callable(getattr(unit, "is_alive", None)) and not unit.is_alive():
            return False
        if self.owner_player is not None and self.protect_until_ms > 0:
            now = int(logic_clock_ms()) if now_ms is None else int(now_ms)
            if now < self.protect_until_ms:
                if not SkillCaster._is_same_player(self.owner_player, getattr(unit, "owner", None)):
                    return False
        return True

    def destroy(self) -> None:
        if self.is_destroyed:
            return
        self.is_destroyed = True
        if self.model_effect is not None:
            try:
                self.model_effect.destroy()
            except Exception:
                pass
            self.model_effect = None
        if self.beam_effect is not None:
            try:
                self.beam_effect.destroy()
            except Exception:
                pass
            self.beam_effect = None
        if self._label_tag is not None and in_war3():
            try:
                from war3 import common_jass as cj  # type: ignore

                cj.DestroyTextTag(self._label_tag)
            except Exception:
                pass
            self._label_tag = None


class WorldLootManager:
    """全局地面掉落物管理器（确定性保序、上限回收、走近拾取、同步通道验权）。"""

    def __init__(self, max_loots: int = 128) -> None:
        self.max_loots: int = max(8, int(max_loots))
        self._next_id: int = 0
        self._loots: Dict[int, GroundLoot] = {}
        # 走近拾取追踪：unit_hid -> (unit, loot_id)
        self._approaches: Dict[int, Tuple[Any, int]] = {}
        self._inited: bool = False
        self._drop_sub: Any = None
        self._cmd_sub: Any = None
        self._tick_timer: Optional[FrameTimer] = None

    def init(
        self,
        *,
        enable_drop_bridge: bool = True,
        enable_tick: bool = True,
        tick_interval_ms: int = 200,
    ) -> None:
        """初始化同步通道、背包丢弃自动落桥接与定时维护循环。"""
        if self._inited:
            return
        self._inited = True
        sync.on(LOOT_PICKUP_SYNC_KEY, self._on_sync_pickup)
        self._cmd_sub = bus.on("combat:unit_command", lambda u, _cmd: self.cancel_approach(u))

        if enable_drop_bridge:
            self._drop_sub = bus.on("inventory:item_dropped", self._on_inventory_dropped)
        if enable_tick:
            self._tick_timer = timer_loop(max(50, int(tick_interval_ms)), self._on_tick)

    def _on_inventory_dropped(self, unit: Any, stack: ItemStack) -> None:
        if unit is None or stack is None:
            return
        drop_pos = stack.extra.pop("_drop_pos", None) if isinstance(stack.extra, dict) else None
        if isinstance(drop_pos, (tuple, list)) and len(drop_pos) == 2:
            # 定点丢弃：钳制在单位周围 260 码内并走防卡墙安全落点
            ux, uy = float(unit.x), float(unit.y)
            dx, dy = float(drop_pos[0]) - ux, float(drop_pos[1]) - uy
            d = math.hypot(dx, dy)
            if d > 260.0 and d > 1e-6:
                scale = 260.0 / d
                tx, ty = ux + dx * scale, uy + dy * scale
            else:
                tx, ty = float(drop_pos[0]), float(drop_pos[1])
            self.spawn(stack, tx, ty, expire_ms=120000, safe_landing=True)
            return
        self.spawn_from_drop(unit, stack)

    def _alloc_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def _evict_if_full(self) -> None:
        while len(self._loots) >= self.max_loots:
            oldest_id = next(iter(self._loots))
            old = self._loots.pop(oldest_id)
            old.destroy()
            bus.emit("loot:expired", old)

    def spawn(
        self,
        stack_or_spec: Union[ItemStack, ItemSpec, str],
        x: float,
        y: float,
        *,
        count: int = 1,
        owner_player: Any = None,
        protect_ms: int = 15000,
        expire_ms: int = 120000,
        auto_pickup: bool = False,
        pickup_radius: float = 160.0,
        show_label: bool = True,
        safe_landing: bool = True,
    ) -> GroundLoot:
        """在指定坐标生成地面掉落物（自动防卡墙安全落点）。"""
        if isinstance(stack_or_spec, ItemStack):
            stack = stack_or_spec
        elif isinstance(stack_or_spec, ItemSpec):
            stack = ItemStack(stack_or_spec, count=count)
        else:
            stack = ItemStack(item_registry.require(str(stack_or_spec)), count=count)

        lx, ly = float(x), float(y)
        if safe_landing:
            sx, sy, found = terrain.find_safe_point(lx, ly, max_radius=256.0, step=32.0)
            if found:
                lx, ly = sx, sy

        self._evict_if_full()
        now_ms = int(logic_clock_ms())
        loot = GroundLoot(
            loot_id=self._alloc_id(),
            stack=stack,
            x=lx,
            y=ly,
            owner_player=owner_player,
            protect_until_ms=(now_ms + int(protect_ms)) if (owner_player is not None and protect_ms > 0) else 0,
            expire_at_ms=(now_ms + int(expire_ms)) if expire_ms > 0 else 0,
            auto_pickup=auto_pickup,
            pickup_radius=pickup_radius,
            show_label=show_label,
        )
        self._loots[loot.loot_id] = loot
        bus.emit("loot:spawned", loot)
        return loot

    def spawn_from_drop(
        self,
        unit: Any,
        stack: ItemStack,
        *,
        scatter_radius: float = 75.0,
        protect_ms: int = 0,
        expire_ms: int = 120000,
        auto_pickup: bool = False,
        show_label: bool = True,
    ) -> GroundLoot:
        """从单位脚边随机散落一个掉落物（走同步随机数 + 防卡墙落点）。"""
        ang = rand_float(0.0, 2.0 * math.pi)
        dist = rand_float(scatter_radius * 0.45, scatter_radius) if scatter_radius > 0 else 0.0
        tx = float(unit.x) + math.cos(ang) * dist
        ty = float(unit.y) + math.sin(ang) * dist
        return self.spawn(
            stack,
            tx,
            ty,
            owner_player=getattr(unit, "owner", None) if protect_ms > 0 else None,
            protect_ms=protect_ms,
            expire_ms=expire_ms,
            auto_pickup=auto_pickup,
            show_label=show_label,
            safe_landing=True,
        )

    def get(self, loot_id: int) -> Optional[GroundLoot]:
        return self._loots.get(int(loot_id))

    def remove(self, loot_id: int) -> Optional[GroundLoot]:
        loot = self._loots.pop(int(loot_id), None)
        if loot is not None:
            loot.destroy()
        return loot

    # ------------------------------------------------------------------
    # 只读查询（供本地 UI / 鼠标右键点击命中测试使用，零副作用、零异步）
    # ------------------------------------------------------------------

    def all_loots_readonly(self) -> List[GroundLoot]:
        return list(self._loots.values())

    def find_at_readonly(self, wx: float, wy: float, *, radius: float = 95.0) -> Optional[GroundLoot]:
        """在世界坐标 `(wx, wy)` 附近查找最近的地面掉落物（只读，不修改任何状态）。"""
        best: Optional[GroundLoot] = None
        best_d = float(radius)
        for loot in self._loots.values():
            if loot.is_destroyed:
                continue
            d = loot.distance_to(wx, wy)
            if d <= best_d:
                best = loot
                best_d = d
        return best

    # ------------------------------------------------------------------
    # 同步拾取与走近拾取逻辑
    # ------------------------------------------------------------------

    def try_pickup(self, unit: Any, loot_id: int, *, check_distance: bool = True) -> bool:
        """同步尝试拾取指定掉落物：校验存活、归属保护、距离与背包空间。"""
        loot = self._loots.get(int(loot_id))
        if loot is None or not loot.can_be_picked_by(unit):
            return False
        if check_distance and loot.distance_to(unit.x, unit.y) > loot.pickup_radius:
            return False

        inv = Inventory.get_readonly(unit)
        if inv is None:
            return False
        orig_count = loot.stack.count
        overflow = inv.add_item(loot.stack.spec, orig_count, extra=loot.stack.extra or None)
        if overflow >= orig_count:
            floating_text.spawn_on_unit(
                unit,
                "物品栏已满!",
                style="info",
                visible_to=getattr(unit, "owner", None),
            )
            bus.emit("loot:pickup_failed", unit, loot, "bag_full")
            return False

        if overflow > 0:
            # 部分堆叠拾取成功：地上保留剩余数量，英雄停顿一下
            loot.stack.count = overflow
            loot.refresh_label()
            self._stop_unit(unit)
            bus.emit("loot:picked_up", unit, loot, orig_count - overflow)
            return True

        # 全部拾取完成：移除地面掉落物与特效，英雄停顿一下
        self._loots.pop(loot.loot_id, None)
        loot.destroy()
        self._stop_unit(unit)
        bus.emit("loot:picked_up", unit, loot, orig_count)
        return True

    @staticmethod
    def _stop_unit(unit: Any, pause_ms: int = 150) -> None:
        """拾取完成瞬间让英雄干脆停顿一下（同步 stop + 短暂 PauseUnit，防重入、零异步）。"""
        if not in_war3() or cj is None or unit is None or getattr(unit, "game_ref", None) is None:
            return
        gref = unit.game_ref
        try:
            cj.IssueImmediateOrder(gref, "stop")
            if pause_ms > 0 and hasattr(cj, "PauseUnit"):
                tok = int(getattr(unit, "_item_pause_tok", 0)) + 1
                setattr(unit, "_item_pause_tok", tok)
                cj.PauseUnit(gref, True)

                def _unpause(_t: Any = None, _u: Any = unit, _g: Any = gref, _tok: int = tok) -> None:
                    if getattr(_u, "_item_pause_tok", 0) != _tok:
                        return
                    if getattr(_u, "is_destroyed", False):
                        return
                    from combat.c12_state import UnitState, unit_has_state

                    if unit_has_state(_u, UnitState.STUN):
                        return
                    try:
                        cj.PauseUnit(_g, False)
                    except Exception:
                        pass

                timer_wait(int(pause_ms), _unpause)
        except Exception:
            pass

    def order_pickup(self, unit: Any, loot_id: int) -> bool:
        """同步指令单位拾取掉落物：满包提前拦截并飘字提示，在范围内立刻拾取，否则走过去自动拾取。"""
        loot = self._loots.get(int(loot_id))
        if loot is None or not loot.can_be_picked_by(unit):
            return False
        inv = Inventory.get_readonly(unit)
        if inv is None or not inv.can_fit(loot.stack):
            floating_text.spawn_on_unit(
                unit,
                "物品栏已满!",
                style="info",
                visible_to=getattr(unit, "owner", None),
            )
            bus.emit("loot:pickup_failed", unit, loot, "bag_full")
            return False
        if loot.distance_to(unit.x, unit.y) <= loot.pickup_radius:
            self.cancel_approach(unit)
            return self.try_pickup(unit, loot_id, check_distance=False)

        hid = int(getattr(unit, "handle_id", 0) or getattr(unit, "_det_sync_uid", 0) or 0)
        if not hid:
            self._det_approach_seq = getattr(self, "_det_approach_seq", 0) + 1
            hid = -self._det_approach_seq
            try:
                setattr(unit, "_det_sync_uid", hid)
            except Exception:
                pass
        self._approaches[hid] = (unit, loot.loot_id)
        if in_war3() and getattr(unit, "game_ref", None) is not None:
            try:
                from war3 import common_jass as cj  # type: ignore

                cj.IssuePointOrder(unit.game_ref, "move", loot.x, loot.y)
            except Exception:
                pass
        return True

    def cancel_approach(self, unit: Any) -> None:
        if unit is None:
            return
        hid = int(getattr(unit, "handle_id", 0) or getattr(unit, "_det_sync_uid", 0) or 0)
        if hid:
            self._approaches.pop(hid, None)

    def pickup_nearby(self, unit: Any, *, radius: float = 260.0) -> List[GroundLoot]:
        """一键拾取单位周围所有合法掉落物（按距离由近及远）。"""
        if unit is None or getattr(unit, "is_destroyed", False):
            return []
        if callable(getattr(unit, "is_alive", None)) and not unit.is_alive():
            return []

        candidates: List[Tuple[float, GroundLoot]] = []
        for loot in self._loots.values():
            if not loot.can_be_picked_by(unit):
                continue
            d = loot.distance_to(unit.x, unit.y)
            if d <= float(radius):
                candidates.append((d, loot))
        candidates.sort(key=lambda item: (item[0], item[1].loot_id))

        picked: List[GroundLoot] = []
        for _d, loot in candidates:
            if self.try_pickup(unit, loot.loot_id, check_distance=False):
                picked.append(loot)
        return picked

    def step(self) -> None:
        """执行一次定时维护：过期清理、走近拾取结算、自动吸取判定。"""
        now_ms = int(logic_clock_ms())

        # 1. 超时清理
        for lid in list(self._loots.keys()):
            loot = self._loots.get(lid)
            if loot is not None and loot.is_expired(now_ms):
                self._loots.pop(lid, None)
                loot.destroy()
                bus.emit("loot:expired", loot)

        # 2. 走近拾取结算
        for hid in list(self._approaches.keys()):
            unit, lid = self._approaches[hid]
            loot = self._loots.get(lid)
            if (
                loot is None
                or loot.is_destroyed
                or unit is None
                or getattr(unit, "is_destroyed", False)
                or (callable(getattr(unit, "is_alive", None)) and not unit.is_alive())
            ):
                self._approaches.pop(hid, None)
                continue
            if loot.distance_to(unit.x, unit.y) <= loot.pickup_radius:
                self._approaches.pop(hid, None)
                self.try_pickup(unit, lid, check_distance=False)

        # 3. 自动吸取（仅对标记 auto_pickup=True 的掉落物）
        auto_loots = [l for l in self._loots.values() if l.auto_pickup and not l.is_destroyed]
        if auto_loots:
            units = ObjectManager.all_of(Unit)
            for loot in auto_loots:
                if loot.is_destroyed or loot.loot_id not in self._loots:
                    continue
                for u in units:
                    if getattr(u, "_inventory", None) is None:
                        continue
                    if not loot.can_be_picked_by(u, now_ms):
                        continue
                    if loot.distance_to(u.x, u.y) <= loot.pickup_radius:
                        if self.try_pickup(u, loot.loot_id, check_distance=False):
                            break

    def _on_tick(self, _t: FrameTimer) -> None:
        self.step()

    # ------------------------------------------------------------------
    # 多人联机同步入口（本地 UI / 右键点击调用）
    # ------------------------------------------------------------------

    def request_pickup(self, unit: Any, loot_id: int) -> bool:
        if unit is None or getattr(unit, "is_destroyed", False):
            return False
        hid = int(getattr(unit, "handle_id", 0) or 0)
        if hid <= 0:
            return False
        return bool(sync.send(LOOT_PICKUP_SYNC_KEY, {"op": "one", "u": hid, "l": int(loot_id)}))

    def request_pickup_nearby(self, unit: Any, *, radius: float = 260.0) -> bool:
        if unit is None or getattr(unit, "is_destroyed", False):
            return False
        hid = int(getattr(unit, "handle_id", 0) or 0)
        if hid <= 0:
            return False
        return bool(sync.send(LOOT_PICKUP_SYNC_KEY, {"op": "near", "u": hid, "r": float(radius)}))

    def _on_sync_pickup(self, sender: Any, payload: Any) -> None:
        if not isinstance(payload, dict):
            return
        hid = int(payload.get("u", 0) or 0)
        unit = ObjectManager.get(hid)
        if unit is None or getattr(unit, "is_destroyed", False):
            return
        if not SkillCaster._is_same_player(getattr(unit, "owner", None), sender):
            return

        op = str(payload.get("op", ""))
        if op == "one":
            self.order_pickup(unit, int(payload.get("l", 0) or 0))
        elif op == "near":
            self.pickup_nearby(unit, radius=float(payload.get("r", 260.0)))

    def clear(self) -> None:
        for loot in list(self._loots.values()):
            loot.destroy()
        self._loots.clear()
        self._approaches.clear()
        self._next_id = 0
        if self._drop_sub is not None and hasattr(self._drop_sub, "remove"):
            self._drop_sub.remove()
            self._drop_sub = None
        if self._cmd_sub is not None and hasattr(self._cmd_sub, "remove"):
            self._cmd_sub.remove()
            self._cmd_sub = None
        if self._tick_timer is not None:
            self._tick_timer.remove()
            self._tick_timer = None
        self._inited = False


world_loot = WorldLootManager()

__all__ = [
    "DEFAULT_LOOT_MODEL",
    "GroundLoot",
    "LOOT_PICKUP_SYNC_KEY",
    "RARITY_VISUALS",
    "RarityVisual",
    "WorldLootManager",
    "world_loot",
]
