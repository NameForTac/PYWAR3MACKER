# -*- coding: utf-8 -*-
"""
game_ui/cast_controller.py — 纯本地异步瞄准控制器 + 魔兽原生技能指示器桥接

联机零异步保证（严守读写隔离）：
1. 本模块全部在本地异步层运行，**绝不**修改任何单位生命/法力/冷却、**绝不**创建同步句柄、**绝不**消耗同步随机源；
2. 键鼠输入全部采用 Win32 `GetAsyncKeyState(vk)` 20ms 边沿轮询（零 JASS 闭包触发器风险）：
   - 自动检测 `is_text_input_active()` 屏蔽聊天打字误触；
   - 由 `TargetIndicator` 驱动纯 DzUI 黑边十字准星 + 开局同步预创建的 3D 贴地 `SpellAreaOfEffect.blp` 贴花 + 合法目标染色；
   - `DzGetMouseTerrainX/Y` + `DzGetUnitUnderMouse` + 只读 `query_units_in_circle_readonly` 三级采集本地落点与目标整数 `handle_id`；
3. 确认施法时，唯一出口是 `skill_caster.emit_local_cast(...)`，通过 `core.m07_sync.sync` 广播给全客户端同步执行。
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Any, Callable, Dict, List, Optional

from combat.c07_skill import SkillBook, SkillInstance, SkillSpec, TargetType
from combat.c08_caster import skill_caster
from combat.c09_command import command_executor
from combat.c10_inventory import Inventory, ItemCategory, ItemStack, inventory_sync
from combat.c11_loot import RARITY_VISUALS, GroundLoot, world_loot
from core.m01_platform import cj, in_war3, japi
from core.m02_event import bus
from core.m03_game_object import resolve_handle_id
from core.m05_timer import FrameTimer, loop as timer_loop
from game_ui.cast_carry_mixin import ItemCarryMixin, _CarriedItem
from game_ui.cast_loot_mixin import LootInteractionMixin
from game_ui.target_indicator import TargetIndicator
from tools import keyboard, resolve_vk
from ui.u03_backend import get_ui_backend
from ui.u12_pointer import pointer

# 支持的技能热键字母 -> Windows 虚拟键码
_KEY_TO_VK: Dict[str, int] = {
    "Q": 0x51,
    "W": 0x57,
    "E": 0x45,
    "R": 0x52,
    "T": 0x54,
    "A": 0x41,
    "S": 0x53,
    "D": 0x44,
    "F": 0x46,
    "G": 0x47,
    "H": 0x48,
    "M": 0x4D,
    "Z": 0x5A,
    "X": 0x58,
    "C": 0x43,
    "V": 0x56,
}
_VK_LBUTTON = 0x01
_VK_RBUTTON = 0x02
_VK_ESC = 0x1B

_BASIC_CMD_KEYS: tuple[tuple[str, int, str, str], ...] = (
    ("A", 0x41, "attack", "攻击"),
    ("S", 0x53, "stop", "停止"),
    ("H", 0x48, "hold", "保持原位"),
    ("M", 0x4D, "move", "移动"),
)

# 魔兽标准 6 格物品栏小键盘快捷键：槽位 0..5 -> Num7 / Num8 / Num4 / Num5 / Num1 / Num2
_ITEM_SLOT_HOTKEYS: tuple[tuple[int, str, int], ...] = (
    (0, "Num7", 0x67),
    (1, "Num8", 0x68),
    (2, "Num4", 0x64),
    (3, "Num5", 0x65),
    (4, "Num1", 0x61),
    (5, "Num2", 0x62),
)


@dataclass
class _PendingTarget:
    caster_hid: int
    slot: int
    skill: SkillInstance


@dataclass
class _PendingItemCast:
    caster_hid: int
    slot: int
    stack: ItemStack
    skill_spec: SkillSpec


@dataclass
class _PendingCommand:
    cmd: str
    unit_hids: List[int]


class CastController(LootInteractionMixin, ItemCarryMixin):
    """魔兽局内技能热键、模拟 A/S/H/M 指令与原生目标指示器控制器（纯本地输入 -> sync 广播）。"""

    def __init__(
        self,
        get_active_unit: Callable[[], Optional[Any]],
        is_own_unit: Callable[[Any], bool],
        *,
        get_selected_units: Optional[Callable[[], List[Any]]] = None,
        quick_cast: bool = False,
        owner_widget: Optional[Any] = None,
        on_state_change: Optional[Callable[[], None]] = None,
        debug_log: bool = False,
    ) -> None:
        self._get_active_unit = get_active_unit
        self._is_own_unit = is_own_unit
        self._get_selected_units = get_selected_units
        self.quick_cast: bool = bool(quick_cast)
        self._owner_widget: Optional[Any] = owner_widget
        self._on_state_change: Optional[Callable[[], None]] = on_state_change
        self.debug_log: bool = bool(debug_log)
        self._pending: Optional[_PendingTarget] = None
        self._pending_item: Optional[_PendingItemCast] = None
        self._carried_item: Optional[_CarriedItem] = None
        self._pending_cmd: Optional[_PendingCommand] = None
        self.indicator: TargetIndicator = TargetIndicator()
        self._last_ind_state: tuple[float, float, int] = (-999999.0, -999999.0, -1)
        self._poll_timer: Optional[FrameTimer] = None
        self._prev_down: Dict[int, bool] = {}
        self._installed: bool = False
        self._on_loot_selected: Optional[Callable[[Optional[GroundLoot]], None]] = None
        self._selected_loot_id: int = 0
        self._picking_loot_id: int = 0
        self._hovered_loot_id: int = 0
        self._loot_ring_img: Any = None
        self._loot_ring_subs: List[Any] = []
        self._carry_icon_tex: Any = None
        self._on_restore_selection: Optional[Callable[[Any], None]] = None
        self._on_hold_selection: Optional[Callable[[Any, float], None]] = None
        self._restore_select_unit: Any = None
        self._restore_select_after_ms: float = 0.0
        self._restore_select_until_ms: float = 0.0
        self._native_select_blocked: bool = False
        self._unblock_select_on_lmb_up: bool = False

    def _log(self, msg: str) -> None:
        from core.m01_platform import is_debug_enabled, log_debug

        if self.debug_log or is_debug_enabled():
            if self.debug_log and not is_debug_enabled():
                print(f"[DEBUG] {msg}")
            else:
                log_debug(msg)

    @property
    def is_targeting(self) -> bool:
        return (
            self._pending is not None
            or self._pending_item is not None
            or self._carried_item is not None
            or self._pending_cmd is not None
        )

    @property
    def is_carrying_item(self) -> bool:
        return self._carried_item is not None

    @property
    def carried_item_slot(self) -> int:
        return self._carried_item.slot if self._carried_item is not None else -1

    @property
    def targeting_slot(self) -> int:
        return self._pending.slot if self._pending is not None else -1

    def _notify_state_change(self) -> None:
        if callable(self._on_state_change):
            try:
                self._on_state_change()
            except Exception:
                pass

    def install(self) -> None:
        """启动本地 15ms Windows 键鼠边沿轮询（仅在魔兽实机中运行，离线测试可直接调用 trigger_slot / confirm_targeting）。"""
        if self._installed:
            return
        self._installed = True
        skill_caster.init()
        command_executor.init()
        self.indicator.init()
        pointer.set_world_hover_resolver(self._resolve_world_loot_hover)
        backend = get_ui_backend()
        if callable(getattr(backend, "set_cursor_unit_fallback_resolver", None)):
            backend.set_cursor_unit_fallback_resolver(self._resolve_cursor_unit_fallback)
        self._init_loot_selection_visuals()
        self._loot_ring_subs = [
            bus.on("loot:picked_up", self._on_loot_pickup_done),
            bus.on("loot:pickup_failed", self._on_loot_pickup_failed),
            bus.on("combat:unit_command", self._on_unit_command_cancel_ring),
        ]
        if not in_war3():
            return
        self._poll_timer = timer_loop(20, self._poll_local_input)

    def destroy(self, *, destroy_images: bool = False) -> None:
        self.cancel_targeting()
        self._clear_hovered_loot_visual()
        self.clear_selected_loot()
        self.clear_picking_loot_ring()
        for sub in self._loot_ring_subs:
            if hasattr(sub, "remove"):
                sub.remove()
        self._loot_ring_subs.clear()
        if getattr(pointer, "_world_hover_resolver", None) == self._resolve_world_loot_hover:
            pointer.set_world_hover_resolver(None)
        backend = get_ui_backend()
        if getattr(backend, "_cursor_unit_fallback", None) == self._resolve_cursor_unit_fallback:
            backend.set_cursor_unit_fallback_resolver(None)
        if self._poll_timer is not None:
            self._poll_timer.remove()
            self._poll_timer = None
        if self._loot_ring_img is not None and in_war3():
            try:
                if destroy_images:
                    cj.DestroyImage(self._loot_ring_img)
                    self._loot_ring_img = None
                else:
                    cj.ShowImage(self._loot_ring_img, False)
            except Exception:
                pass
        if self._carry_icon_tex is not None:
            try:
                self._carry_icon_tex.follow_mouse(False)
                self._carry_icon_tex.destroy()
            except Exception:
                pass
            self._carry_icon_tex = None
        self.indicator.destroy()
        self._prev_down.clear()
        self._restore_select_unit = None
        self._unblock_select_on_lmb_up = False
        self._set_native_select_enabled(True)
        self._installed = False

    @staticmethod
    def _resolve_cursor_unit_fallback(mx: float, my: float) -> Any:
        """供 UI 后端调用的纯只读 3D 坐标→最近单位兜底解析器（由 game_ui 注入，保持 ui/ 零 combat 依赖）。"""
        from combat.c05_group import nearest_unit, query_units_in_circle_readonly

        cands = query_units_in_circle_readonly(float(mx), float(my), 85.0, sort_result=False)
        uobj = nearest_unit(float(mx), float(my), cands) if cands else None
        if uobj is not None and not uobj.is_destroyed:
            return uobj.game_ref
        return None

    @staticmethod
    def _is_chat_open() -> bool:
        return keyboard.is_text_input_active()

    def _is_key_just_pressed(self, vk: int) -> bool:
        try:
            down = bool(get_ui_backend().is_key_down(int(vk)))
        except Exception:
            down = False
        was = self._prev_down.get(vk, False)
        self._prev_down[vk] = down
        return down and not was

    @staticmethod
    def _has_modal_popup_open() -> bool:
        """检测是否存在真正的模态弹窗（UILayer.MODAL 及以上或显式 block_keyboard=True）。"""
        from ui.u04_widget import UILayer, Widget

        for w in Widget._all_widgets.values():
            if w.destroyed or not w.is_actually_visible():
                continue
            if getattr(w, "block_keyboard", False):
                return True
            if getattr(w, "_layer", None) == UILayer.MODAL and getattr(w, "block_pointer", False):
                return True
        return False

    def _validate_targeting_alive(self) -> bool:
        """校验当前瞄准态（技能/物品技能/手持物品/指令）是否仍然有效；失效则立即自动取消并复位鼠标。"""
        if not self.is_targeting:
            return False
        if self._is_chat_open():
            self.cancel_targeting(reason="聊天框/输入框获焦")
            return False
        if self._has_modal_popup_open():
            self.cancel_targeting(reason="上层弹出模态UI")
            return False

        if self._pending is not None:
            u = self._get_active_unit()
            if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
                self.cancel_targeting(reason="施法单位失效或已切换")
                return False
            if callable(getattr(u, "is_alive", None)) and not u.is_alive():
                self.cancel_targeting(reason="施法单位阵亡")
                return False
            cur_hid = int(u.get_id() if callable(getattr(u, "get_id", None)) else resolve_handle_id(getattr(u, "game_ref", 0)))
            if cur_hid != self._pending.caster_hid:
                self.cancel_targeting(reason="已切换选中单位")
                return False
            inst = self._pending.skill
            if not inst.is_ready() or (inst.spec.target_type != TargetType.TOGGLE and not inst.has_enough_mana()):
                self.cancel_targeting(reason="技能冷却或法力不足")
                return False
            return True

        if self._pending_item is not None:
            u = self._get_active_unit()
            if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
                self.cancel_targeting(reason="物品施法单位失效或已切换")
                return False
            if callable(getattr(u, "is_alive", None)) and not u.is_alive():
                self.cancel_targeting(reason="施法单位阵亡")
                return False
            cur_hid = int(u.get_id() if callable(getattr(u, "get_id", None)) else resolve_handle_id(getattr(u, "game_ref", 0)))
            if cur_hid != self._pending_item.caster_hid:
                self.cancel_targeting(reason="已切换选中单位")
                return False
            inv = Inventory.get_readonly(u)
            if inv is None or inv.get_slot(self._pending_item.slot) is None or not inv.is_slot_ready(self._pending_item.slot):
                self.cancel_targeting(reason="物品已移除或冷却中")
                return False
            return True

        if self._carried_item is not None:
            from core.m04_object_manager import ObjectManager

            u = ObjectManager.get(self._carried_item.caster_hid) if self._carried_item.caster_hid else None
            if u is None:
                u = self._get_active_unit()
            if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
                self.cancel_targeting(reason="手持物品单位失效或已切换")
                return False
            if callable(getattr(u, "is_alive", None)) and not u.is_alive():
                self.cancel_targeting(reason="单位阵亡")
                return False
            if not self._native_select_blocked:
                act_u = self._get_active_unit()
                cur_hid = (
                    int(act_u.get_id() if callable(getattr(act_u, "get_id", None)) else resolve_handle_id(getattr(act_u, "game_ref", 0)))
                    if act_u is not None
                    else 0
                )
                if cur_hid != self._carried_item.caster_hid:
                    self.cancel_targeting(reason="已切换选中单位")
                    return False
            inv = Inventory.get_readonly(u)
            if inv is None or inv.get_slot(self._carried_item.slot) is None:
                self.cancel_targeting(reason="手持物品已不存在")
                return False
            return True

        if self._pending_cmd is not None:
            alive_hids = self._collect_controllable_hids()
            if not alive_hids:
                self.cancel_targeting(reason="无可控存活单位")
                return False
            return True
        return False

    def _poll_local_input(self, _t: Any = None) -> None:
        backend = get_ui_backend()
        # 0. 先通过 Windows API 校验魔兽是否未最小化且处于前台；切屏/最小化时立即取消瞄准并复位鼠标
        if not backend.is_window_active():
            if self.is_targeting:
                self.cancel_targeting(reason="窗口切屏或最小化")
            self._prev_down.clear()
            self._restore_select_unit = None
            self._unblock_select_on_lmb_up = False
            self._set_native_select_enabled(True)
            return

        # 0.4 手持物品确认左键松手后立即恢复原生点选/框选
        if self._unblock_select_on_lmb_up and not backend.is_key_down(_VK_LBUTTON):
            self._unblock_select_on_lmb_up = False
            if self._carried_item is None:
                self._set_native_select_enabled(True)

        # 0.5 手持物品交付/丢弃后，等错开至少 45ms 且左键松手瞬间再同步选回原英雄（抵消魔兽原生松手选人）
        if self._restore_select_unit is not None:
            now_ms = time.monotonic() * 1000.0
            if now_ms > self._restore_select_until_ms:
                self._restore_select_unit = None
            elif now_ms >= self._restore_select_after_ms and not backend.is_key_down(_VK_LBUTTON):
                u_restore = self._restore_select_unit
                self._restore_select_unit = None
                self._request_restore_selection(u_restore)

        # 1. 瞄准态下先抢占处理左键确认（防止魔兽原生点击选人抢先切走选区触发误取消），再做有效性守卫
        if self.is_targeting:
            in_win = backend.is_cursor_in_window() if callable(getattr(backend, "is_cursor_in_window", None)) else True
            on_ui = (not in_win) or pointer.is_point_on_ui(*pointer.mouse_pos)
            lmb_just = self._is_key_just_pressed(_VK_LBUTTON)
            if lmb_just:
                if not on_ui:
                    self.confirm_targeting()
                return
            if not self._validate_targeting_alive():
                return
            if self.indicator.active:
                excl = (
                    self._pending.caster_hid
                    if self._pending is not None
                    else (
                        self._pending_item.caster_hid
                        if self._pending_item is not None
                        else (self._carried_item.caster_hid if self._carried_item is not None else 0)
                    )
                )
                cand_filter = None
                if self._pending is not None:
                    caster_obj = self._get_active_unit()
                    spec_fn = self._pending.skill.spec.can_target
                    cand_filter = lambda u, c=caster_obj, fn=spec_fn: fn(c, u)
                elif self._pending_item is not None:
                    caster_obj = self._get_active_unit()
                    spec_fn = self._pending_item.skill_spec.can_target
                    cand_filter = lambda u, c=caster_obj, fn=spec_fn: fn(c, u)
                elif self._carried_item is not None:
                    caster_obj = self._get_active_unit()
                    cand_filter = lambda u, c=caster_obj: (
                        u is not c and Inventory.has_inventory(u)
                    )
                elif self._pending_cmd is not None and self._pending_cmd.cmd == "attack":
                    caster_obj = self._get_active_unit()
                    cand_filter = lambda u, c=caster_obj: (
                        u is not c and getattr(c, "owner", None) != getattr(u, "owner", None)
                    )
                tx, ty, thid = self._read_cursor_world(exclude_hid=excl, unit_filter=cand_filter)
                lx, ly, lhid = self._last_ind_state
                need_ui_transition = on_ui != self.indicator._on_ui_suspended
                if need_ui_transition or (not on_ui and (abs(tx - lx) >= 4.0 or abs(ty - ly) >= 4.0 or thid != lhid)):
                    self._last_ind_state = (tx, ty, thid)
                    self.indicator.update(tx, ty, cursor_unit_hid=thid, on_ui=on_ui)
            if self._is_key_just_pressed(_VK_ESC) or (self._is_key_just_pressed(_VK_RBUTTON) and not (self._carried_item is not None and on_ui)):
                self.cancel_targeting(reason="用户ESC/右键取消")
                return
            # 手持物品期间不响应任何技能/指令/物品快捷键，防止误施法
            if self._carried_item is not None:
                return
        else:
            # 非瞄准态兜底守卫：若指示器意外残留非普通态，立即复位
            if self.indicator.active or self.indicator._cursor_state != "normal":
                self.indicator.hide()
            # 非瞄准态：维护选中地面掉落物存活，处理左键选中掉落物 & 右键智能移动/攻击/拾取
            if self._hovered_loot_id and pointer.is_point_on_ui(*pointer.mouse_pos):
                self._clear_hovered_loot_visual()
            if self._selected_loot_id:
                cur_loot = world_loot.get(self._selected_loot_id)
                if cur_loot is None or cur_loot.is_destroyed:
                    self.clear_selected_loot()
            if self._picking_loot_id:
                pk_loot = world_loot.get(self._picking_loot_id)
                if pk_loot is None or pk_loot.is_destroyed:
                    self.clear_picking_loot_ring()

            lmb_pressed = self._is_key_just_pressed(_VK_LBUTTON)
            esc_pressed = self._is_key_just_pressed(_VK_ESC)
            if esc_pressed and self._selected_loot_id:
                self.clear_selected_loot()
            if lmb_pressed and not pointer.is_point_on_ui(*pointer.mouse_pos):
                active_u = self._get_active_unit()
                active_hid = int(getattr(active_u, "handle_id", 0) or 0) if active_u is not None else 0
                tx, ty, thid = self._read_cursor_world(exclude_hid=active_hid)
                if int(thid) == 0:
                    hit_loot = world_loot.find_at_readonly(float(tx), float(ty), radius=56.0)
                    if hit_loot is not None:
                        self.select_ground_loot(hit_loot)
                    elif self._selected_loot_id:
                        self.clear_selected_loot()
                elif self._selected_loot_id:
                    self.clear_selected_loot()

            if self._is_key_just_pressed(_VK_RBUTTON):
                if not pointer.is_point_on_ui(*pointer.mouse_pos):
                    self.trigger_smart_right_click()
                return

        # 1.5 采集 6 格物品栏快捷键（Num7/8/4/5/1/2）
        u_item = self._get_active_unit()
        inv_local = Inventory.get_readonly(u_item) if (u_item is not None and self._is_own_unit(u_item)) else None
        if inv_local is not None:
            for i_slot, _hk_name, vk_code in _ITEM_SLOT_HOTKEYS:
                if not self._is_key_just_pressed(vk_code):
                    continue
                if blocked_by_modal:
                    continue
                if inv_local.get_slot(i_slot) is not None:
                    self.trigger_item_slot(i_slot)
                    return

        # 2. 统一采集 Q/W/E/R 及当前单位 SkillBook 已配置的快捷键上升沿，并输出清晰捕捉日志
        u = self._get_active_unit()
        valid_u = u is not None and not getattr(u, "is_destroyed", False) and self._is_own_unit(u)
        book = SkillBook.peek(u) if valid_u else None

        vk_to_slot: Dict[int, tuple[str, int, SkillInstance]] = {}
        watch_keys: list[tuple[str, int]] = [("Q", 0x51), ("W", 0x57), ("E", 0x45), ("R", 0x52)]
        watched_vks = {0x51, 0x57, 0x45, 0x52}
        if book is not None:
            for slot, inst in enumerate(book.all_slots()):
                if inst is None or inst.spec.target_type == TargetType.PASSIVE:
                    continue
                hk = str(inst.spec.hotkey or "").strip().upper()
                vk = _KEY_TO_VK.get(hk) or resolve_vk(hk)
                if vk:
                    vk_to_slot[vk] = (hk, slot, inst)
                    if vk not in watched_vks:
                        watched_vks.add(vk)
                        watch_keys.append((hk, vk))

        # 懒计算聊天/模态拦截（仅在真正检测到按键上升沿时才扫描，空转帧 0 开销！）
        in_chat: Optional[bool] = None
        blocked_by_modal: Optional[bool] = None

        for hk, vk in watch_keys:
            if not self._is_key_just_pressed(vk):
                continue
            if in_chat is None:
                in_chat = self._is_chat_open()
            if in_chat:
                self._log(f"[SkillKey] 捕捉按键 {hk} (vk=0x{vk:02X}) -> 已拦截(聊天框/输入框获焦)")
                continue
            if blocked_by_modal is None:
                blocked_by_modal = keyboard.has_blocking_ui_above(self._owner_widget)
            if blocked_by_modal:
                self._log(f"[SkillKey] 捕捉按键 {hk} (vk=0x{vk:02X}) -> 已拦截(上层存在模态阻断UI)")
                continue
            hit = vk_to_slot.get(vk)
            if hit is None:
                uname = getattr(u, "proper_name", None) or getattr(u, "name", None) or "无"
                self._log(f"[SkillKey] 捕捉按键 {hk} (vk=0x{vk:02X}) -> 当前单位({uname})未绑定技能")
                continue
            _hk, slot, inst = hit
            self._log(
                f"[SkillKey] 捕捉按键 {hk} (vk=0x{vk:02X}) -> 槽位 {slot} [{inst.spec.name}] "
                f"(type={inst.spec.target_type.value}, ready={inst.is_ready()}, mana_ok={inst.has_enough_mana()})"
            )
            self.trigger_slot(slot, from_ui_click=False)
            return

        # 3. 模拟 A / S / H / M 基础指令（仅当对应按键未被当前单位 SkillBook 占用时响应，适用于英雄/小兵/多选单位）
        for hk, vk, cmd_name, cn_label in _BASIC_CMD_KEYS:
            if vk in vk_to_slot:
                continue
            if not self._is_key_just_pressed(vk):
                continue
            if in_chat is None:
                in_chat = self._is_chat_open()
            if in_chat:
                self._log(f"[CmdKey] 捕捉指令 {hk} ({cn_label}) -> 已拦截(聊天框/输入框获焦)")
                continue
            if blocked_by_modal is None:
                blocked_by_modal = keyboard.has_blocking_ui_above(self._owner_widget)
            if blocked_by_modal:
                self._log(f"[CmdKey] 捕捉指令 {hk} ({cn_label}) -> 已拦截(上层存在模态阻断UI)")
                continue
            self.trigger_basic_command(cmd_name)
            break

    @staticmethod
    def _read_cursor_world(
        *, exclude_hid: int = 0, unit_filter: Optional[Callable[[Any], bool]] = None
    ) -> tuple[float, float, int]:
        """读取鼠标当前指向的 3D 地形坐标与目标单位 handle_id（DzGetUnitUnderMouse -> MHMsg_GetCursorUnit -> SpatialGrid 三级拾取）。"""
        tx, ty, thid = 0.0, 0.0, 0
        if not in_war3() or japi is None:
            return tx, ty, thid
        try:
            if callable(getattr(japi, "DzGetMouseTerrainX", None)):
                tx = float(japi.DzGetMouseTerrainX() or 0.0)
            if callable(getattr(japi, "DzGetMouseTerrainY", None)):
                ty = float(japi.DzGetMouseTerrainY() or 0.0)
            if tx == 0.0 and ty == 0.0:
                if callable(getattr(japi, "MHMsg_GetMouseX", None)):
                    tx = float(japi.MHMsg_GetMouseX() or 0.0)
                if callable(getattr(japi, "MHMsg_GetMouseY", None)):
                    ty = float(japi.MHMsg_GetMouseY() or 0.0)

            tu = None
            if callable(getattr(japi, "DzGetUnitUnderMouse", None)):
                tu = japi.DzGetUnitUnderMouse()
            if not tu and callable(getattr(japi, "MHMsg_GetCursorUnit", None)):
                tu = japi.MHMsg_GetCursorUnit()
            if tu:
                cand_hid = int(resolve_handle_id(tu) or 0)
                if cand_hid and cand_hid != exclude_hid:
                    if unit_filter is None:
                        thid = cand_hid
                    else:
                        from core.m04_object_manager import ObjectManager

                        uobj = ObjectManager.get(cand_hid)
                        if uobj is not None and unit_filter(uobj):
                            thid = cand_hid

            # 兜底：若预选 UI 被禁用导致引擎未返回指针单位，从只读空间扫描查 150 码内最近合法存活单位（绝不污染全局同步 spatial_grid）
            if not thid:
                from combat.c05_group import query_units_in_circle_readonly

                best_d2 = 150.0 * 150.0
                for u in query_units_in_circle_readonly(tx, ty, 150.0, sort_result=False):
                    if u is None or getattr(u, "is_destroyed", False):
                        continue
                    if callable(getattr(u, "is_alive", None)) and not u.is_alive():
                        continue
                    uhid = int(u.get_id() if callable(getattr(u, "get_id", None)) else resolve_handle_id(getattr(u, "game_ref", 0)))
                    if not uhid or uhid == exclude_hid:
                        continue
                    if unit_filter is not None and not unit_filter(u):
                        continue
                    dx = float(getattr(u, "x", 0.0)) - tx
                    dy = float(getattr(u, "y", 0.0)) - ty
                    d2 = dx * dx + dy * dy
                    if d2 < best_d2:
                        best_d2 = d2
                        thid = uhid
        except Exception:
            pass
        return tx, ty, thid

    def trigger_slot(self, slot: int, *, from_ui_click: bool = False) -> bool:
        """由快捷键或点击技能栏第 slot 格触发（纯本地入口）。"""
        u = self._get_active_unit()
        if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
            return False
        book = SkillBook.peek(u)
        if book is None:
            return False
        inst = book.get_slot(slot)
        if inst is None:
            return False
        spec = inst.spec
        if spec.target_type == TargetType.PASSIVE:
            return False
        if not inst.is_ready() or (spec.target_type != TargetType.TOGGLE and not inst.has_enough_mana()):
            return False

        caster_hid = int(u.get_id() if callable(getattr(u, "get_id", None)) else resolve_handle_id(getattr(u, "game_ref", 0)))
        if not caster_hid:
            return False

        # 1. 瞬发 / 开关：直接发同步包
        if spec.target_type in (TargetType.INSTANT, TargetType.TOGGLE):
            self.cancel_targeting()
            skill_caster.emit_local_cast(caster_hid, inst.skill_id)
            return True

        # 2. 智能施法（Quick Cast）：直接取当前鼠标世界坐标/合法目标单位发同步包
        if self.quick_cast and not from_ui_click:
            self.cancel_targeting()
            tx, ty, thid = self._read_cursor_world(
                exclude_hid=caster_hid,
                unit_filter=lambda target_u, c=u, fn=spec.can_target: fn(c, target_u),
            )
            if spec.target_type == TargetType.UNIT and not thid:
                self._log(f"[SkillCast] 智能施法 [{spec.name}] 未指向可作用目标单位，已跳过")
                return False
            skill_caster.emit_local_cast(caster_hid, inst.skill_id, tx=tx, ty=ty, target_hid=thid)
            return True

        # 3. 常规选目标态：启动纯 Python 自研指示器（准星指针 + 原生 AOE 绿圈 + 圈内单位高亮）
        self.cancel_targeting()
        self._pending = _PendingTarget(caster_hid=caster_hid, slot=slot, skill=inst)
        # 同步当前左键状态，防止刚点完技能按钮或刚按下瞬间误触发
        self._prev_down[_VK_LBUTTON] = bool(from_ui_click or get_ui_backend().is_key_down(_VK_LBUTTON))
        tx, ty, thid = self._read_cursor_world(
            exclude_hid=caster_hid,
            unit_filter=lambda target_u, c=u, fn=spec.can_target: fn(c, target_u),
        )
        self.indicator.show(
            spec.target_type.value,
            radius=spec.aoe_radius,
            wx=tx,
            wy=ty,
            cursor_unit_hid=thid,
            caster=u,
            target_filter=spec.can_target,
        )
        self._notify_state_change()
        self._log(f"[SkillCast] 进入瞄准态: 槽位 {slot} [{spec.name}] (type={spec.target_type.value}, rad={spec.aoe_radius:.0f})")
        return True

    def _collect_controllable_hids(self) -> List[int]:
        """收集当前选中的全部己方存活单位 handle_id（支持多选，若未提供选区回调则回退到当前主控单位）。"""
        units: List[Any] = []
        if callable(self._get_selected_units):
            try:
                units = list(self._get_selected_units() or [])
            except Exception:
                units = []
        if not units:
            u = self._get_active_unit()
            if u is not None:
                units = [u]
        hids: List[int] = []
        seen: set[int] = set()
        for u in units:
            if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
                continue
            if callable(getattr(u, "is_alive", None)) and not u.is_alive():
                continue
            hid = int(u.get_id() if callable(getattr(u, "get_id", None)) else resolve_handle_id(getattr(u, "game_ref", 0)))
            if hid and hid not in seen:
                seen.add(hid)
                hids.append(hid)
        return hids

    def trigger_basic_command(self, cmd: str) -> bool:
        """触发纯 Python 模拟的 A(attack) / S(stop) / H(hold) / M(move) 指令（全单位通用）。"""
        c = str(cmd or "").strip().lower()
        hids = self._collect_controllable_hids()
        if not hids:
            self._log(f"[CmdKey] 指令 {c} -> 无可控选中单位")
            return False

        if c in ("stop", "hold"):
            self.cancel_targeting()
            self._log(f"[CmdKey] 执行即时指令 {c} -> 广播同步 ({len(hids)} 个单位)")
            command_executor.emit_local_command(c, hids)
            return True

        if c in ("attack", "move"):
            self.cancel_targeting()
            self._pending_cmd = _PendingCommand(cmd=c, unit_hids=hids)
            self._prev_down[_VK_LBUTTON] = bool(get_ui_backend().is_key_down(_VK_LBUTTON))
            caster_u = self._get_active_unit()
            cmd_filter = "enemy" if c == "attack" else "other"
            tx, ty, thid = self._read_cursor_world()
            self.indicator.show(c, wx=tx, wy=ty, cursor_unit_hid=thid, caster=caster_u, target_filter=cmd_filter)
            self._log(f"[CmdKey] 指令 {c} -> 进入瞄准态 ({len(hids)} 个单位)")
            return True
        return False

    def trigger_smart_right_click(
        self, *, tx: Optional[float] = None, ty: Optional[float] = None, target_hid: Optional[int] = None
    ) -> bool:
        """非瞄准态右键点击 3D 战场：为当前选中的己方单位广播同步智能指令（空地移动 / 敌军攻击 / 友军跟随）。"""
        hids = self._collect_controllable_hids()
        if not hids:
            return False
        active_u = self._get_active_unit()
        active_hid = int(getattr(active_u, "handle_id", 0) or 0) if active_u is not None else 0
        if tx is None or ty is None or target_hid is None:
            ctx_x, ctx_y, ctx_thid = self._read_cursor_world(exclude_hid=active_hid)
            tx = ctx_x if tx is None else float(tx)
            ty = ctx_y if ty is None else float(ty)
            target_hid = ctx_thid if target_hid is None else int(target_hid)
        # 若未指向其他单位且命中地面掉落物：仅拥有物品栏的单位才触发同步拾取，普通小兵走正常移动指令
        if int(target_hid) == 0 or int(target_hid) == active_hid:
            loot = world_loot.find_at_readonly(float(tx), float(ty), radius=56.0)
            if loot is not None:
                picker = active_u
                if picker is None or not self._is_own_unit(picker):
                    from core.m04_object_manager import ObjectManager

                    picker = ObjectManager.get(int(hids[0]))
                if picker is not None and Inventory.has_inventory(picker):
                    self._log(
                        f"[Loot] 右键拾取地面掉落物: [{loot.stack.name}] id={loot.loot_id} "
                        f"({loot.x:.1f}, {loot.y:.1f})"
                    )
                    self.set_picking_loot_ring(loot)
                    return world_loot.request_pickup(picker, loot.loot_id)
        self._log(
            f"[CmdExec] 右键智能指令: tx={float(tx):.1f} ty={float(ty):.1f} target_hid={int(target_hid)} ({len(hids)} 个单位)"
        )
        command_executor.emit_local_command(
            "smart",
            hids,
            tx=float(tx),
            ty=float(ty),
            target_hid=int(target_hid),
        )
        return True

    # ------------------------------------------------------------------
    # 物品主动技能瞄准 & 魔兽右键拿起/换格/扔地/给队友
    # ------------------------------------------------------------------

    def trigger_item_slot(self, slot: int, *, from_ui_click: bool = False) -> bool:
        """触发当前己方单位第 slot 格物品（支持 INSTANT/POINT/AOE/UNIT/TOGGLE 主动技能与普通消耗品）。"""
        u = self._get_active_unit()
        if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
            return False
        inv = Inventory.get_readonly(u)
        if inv is None:
            return False
        st = inv.get_slot(int(slot))
        if st is None or st.locked or not inv.is_slot_ready(int(slot)):
            return False

        sk = st.spec.active_skill
        if sk is not None:
            if sk.target_type == TargetType.PASSIVE:
                return False
            mana_cost = float(sk.mana_cost or 0.0)
            if mana_cost > 0.0:
                cur_mp = (
                    float(u.get_readonly("魔法"))
                    if callable(getattr(u, "get_readonly", None))
                    else float(getattr(u, "mana", 0.0))
                )
                if cur_mp + 1e-6 < mana_cost:
                    self._log(f"[ItemCast] [{st.name}] 法力不足 ({cur_mp:.0f}/{mana_cost:.0f})")
                    return False

            if sk.target_type in (TargetType.INSTANT, TargetType.TOGGLE):
                self.cancel_targeting()
                self._log(f"[ItemCast] 瞬发物品技能: 槽位 {slot} [{st.name}]")
                return inventory_sync.request_cast(u, int(slot))

            # POINT / AOE / UNIT -> 复用 CastController + TargetIndicator 进入瞄准态
            caster_hid = int(getattr(u, "handle_id", 0) or 0)
            if self.quick_cast and not from_ui_click:
                tx, ty, thid = self._read_cursor_world(
                    exclude_hid=caster_hid,
                    unit_filter=lambda target_u, c=u, fn=sk.can_target: fn(c, target_u),
                )
                return inventory_sync.request_cast(u, int(slot), tx=tx, ty=ty, target_hid=thid)

            self.cancel_targeting()
            self._pending_item = _PendingItemCast(caster_hid=caster_hid, slot=int(slot), stack=st, skill_spec=sk)
            self._prev_down[_VK_LBUTTON] = bool(from_ui_click or get_ui_backend().is_key_down(_VK_LBUTTON))
            tx, ty, thid = self._read_cursor_world(
                exclude_hid=caster_hid,
                unit_filter=lambda target_u, c=u, fn=sk.can_target: fn(c, target_u),
            )
            self.indicator.show(
                sk.target_type.value,
                radius=sk.aoe_radius,
                wx=tx,
                wy=ty,
                cursor_unit_hid=thid,
                caster=u,
                target_filter=sk.can_target,
            )
            self._notify_state_change()
            self._log(f"[ItemCast] 进入物品瞄准态: 槽位 {slot} [{st.name}] (type={sk.target_type.value})")
            return True

        # 无 active_skill 时走常规消耗品 / on_use / 非自动穿戴装备逻辑
        if st.spec.on_use is not None or st.spec.category == ItemCategory.CONSUMABLE or not inv.auto_equip_in_slots:
            self.cancel_targeting()
            return inventory_sync.request_use(u, int(slot))
        return False

    def confirm_targeting(self, *, tx: Optional[float] = None, ty: Optional[float] = None, target_hid: Optional[int] = None) -> bool:
        """确认当前瞄准并广播同步施法/指令/物品操作包（离线测试可直接传入 tx/ty/target_hid）。"""
        if self._carried_item is not None:
            return self._confirm_carried_item(tx=tx, ty=ty, target_hid=target_hid)

        if self._pending_item is not None:
            pi = self._pending_item
            caster_u = self._get_active_unit()
            if tx is None or ty is None or target_hid is None:
                ctx_x, ctx_y, ctx_thid = self._read_cursor_world(
                    exclude_hid=pi.caster_hid,
                    unit_filter=lambda target_u, c=caster_u, fn=pi.skill_spec.can_target: fn(c, target_u),
                )
                tx = ctx_x if tx is None else float(tx)
                ty = ctx_y if ty is None else float(ty)
                target_hid = ctx_thid if target_hid is None else int(target_hid)
            if pi.skill_spec.target_type == TargetType.UNIT:
                from core.m04_object_manager import ObjectManager

                t_obj = ObjectManager.get(int(target_hid or 0)) if int(target_hid or 0) else None
                if t_obj is None or not pi.skill_spec.can_target(caster_u, t_obj):
                    self._log(f"[ItemCast] [{pi.stack.name}] 未指向合法目标单位")
                    return False
            self._pending_item = None
            self.indicator.hide()
            self._notify_state_change()
            if caster_u is None or getattr(caster_u, "is_destroyed", False):
                return False
            self._log(
                f"[ItemCast] 确认物品技能: [{pi.stack.name}] tx={float(tx):.1f} ty={float(ty):.1f} target_hid={int(target_hid)}"
            )
            return inventory_sync.request_cast(
                caster_u,
                pi.slot,
                tx=float(tx),
                ty=float(ty),
                target_hid=int(target_hid),
            )

        if self._pending_cmd is not None:
            pc = self._pending_cmd
            self._pending_cmd = None
            self.indicator.hide()
            if tx is None or ty is None or target_hid is None:
                ctx_x, ctx_y, ctx_thid = self._read_cursor_world()
                tx = ctx_x if tx is None else float(tx)
                ty = ctx_y if ty is None else float(ty)
                target_hid = ctx_thid if target_hid is None else int(target_hid)
            self._log(
                f"[CmdExec] 确认指令 {pc.cmd}: tx={float(tx):.1f} ty={float(ty):.1f} "
                f"target_hid={int(target_hid)} ({len(pc.unit_hids)} 个单位)"
            )
            command_executor.emit_local_command(
                pc.cmd,
                pc.unit_hids,
                tx=float(tx),
                ty=float(ty),
                target_hid=int(target_hid),
            )
            return True

        pending = self._pending
        if pending is None:
            return False
        caster_u = self._get_active_unit()
        if tx is None or ty is None or target_hid is None:
            ctx_x, ctx_y, ctx_thid = self._read_cursor_world(
                exclude_hid=pending.caster_hid,
                unit_filter=lambda target_u, c=caster_u, fn=pending.skill.spec.can_target: fn(c, target_u),
            )
            tx = ctx_x if tx is None else float(tx)
            ty = ctx_y if ty is None else float(ty)
            target_hid = ctx_thid if target_hid is None else int(target_hid)
        # 单位锁定技能未指向合法目标单位时，保持瞄准态不误消耗
        if pending.skill.spec.target_type == TargetType.UNIT:
            from core.m04_object_manager import ObjectManager

            t_obj = ObjectManager.get(int(target_hid or 0)) if int(target_hid or 0) else None
            if t_obj is None or not pending.skill.spec.can_target(caster_u, t_obj):
                self._log(f"[SkillCast] [{pending.skill.spec.name}] 未指向可作用目标单位，请点击合法目标")
                return False
        self._pending = None
        self.indicator.hide()
        self._notify_state_change()
        self._log(
            f"[SkillCast] 确认施法: [{pending.skill.spec.name}] tx={float(tx):.1f} ty={float(ty):.1f} target_hid={int(target_hid)}"
        )
        skill_caster.emit_local_cast(
            pending.caster_hid,
            pending.skill.skill_id,
            tx=float(tx),
            ty=float(ty),
            target_hid=int(target_hid),
        )
        return True

    def cancel_targeting(self, *, reason: str = "") -> None:
        changed = False
        tag = f" ({reason})" if reason else ""
        if self._pending_cmd is not None:
            cname = self._pending_cmd.cmd
            self._pending_cmd = None
            changed = True
            self._log(f"[CmdExec] 取消指令瞄准: {cname}{tag}")
        if self._pending_item is not None:
            iname = self._pending_item.stack.name
            self._pending_item = None
            changed = True
            self._log(f"[ItemCast] 取消物品瞄准: [{iname}]{tag}")
        if self._carried_item is not None:
            iname = self._carried_item.stack.name
            self._carried_item = None
            self._hide_carry_icon()
            self._unblock_select_on_lmb_up = False
            self._set_native_select_enabled(True)
            changed = True
            self._log(f"[ItemCarry] 取消手持物品: [{iname}]{tag}")
        if self._pending is not None:
            sk_name = self._pending.skill.spec.name
            self._pending = None
            changed = True
            self._log(f"[SkillCast] 取消瞄准: [{sk_name}]{tag}")
        # 无论内部状态如何，总是确保指示器与原生鼠标指针彻底复位
        if changed or self.indicator.active or self.indicator._cursor_state != "normal":
            self.indicator.hide()
        if changed:
            self._notify_state_change()
