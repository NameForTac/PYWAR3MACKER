# -*- coding: utf-8 -*-
"""
game_ui/cast_carry_mixin.py — 魔兽式右键手持物品搬运（换格/扔地/给队友）与源头点选拦截 Mixin

纯本地 UI 交互 + 同步通道发包（零异步）：
- 手持期间调用 EnableSelect(False, True) + EnableDragSelect(False, False) 从源头阻止左键切选队友；
- 图标预创建于 UILayer.OVERLAY，左上角跟随鼠标（offset_x=-46, offset_y=-46）；
- 支持 3D 战场点击队友、左上角 F1~F6 队友头像点击、物品栏换格与定点扔地。
"""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Optional

from combat.c10_inventory import Inventory, ItemStack, inventory_sync
from core.m01_platform import cj, in_war3
from ui.u03_backend import get_ui_backend
from ui.u12_pointer import pointer

_VK_LBUTTON = 0x01
_VK_RBUTTON = 0x02


@dataclass
class _CarriedItem:
    caster_hid: int
    slot: int
    stack: ItemStack


class ItemCarryMixin:
    """管理右键拿起物品、跟随图标、源头原生点选拦截、换格、头像交付与 3D 交付/丢弃。"""

    def _set_native_select_enabled(self, enabled: bool, *, hold_unit: Any = None) -> None:
        """源头控制魔兽原生 3D 点选/框选（纯本地 UI 标志，零异步，不影响 DzGetUnitUnderMouse/Terrain）。"""
        want_blocked = not bool(enabled)
        if want_blocked and hold_unit is not None and callable(self._on_hold_selection):
            try:
                self._on_hold_selection(hold_unit, 60000.0)
            except Exception:
                pass
        elif (
            not want_blocked
            and self._native_select_blocked
            and self._restore_select_unit is None
            and callable(self._on_hold_selection)
        ):
            try:
                self._on_hold_selection(None, 0.0)
            except Exception:
                pass
        if want_blocked == self._native_select_blocked:
            return
        self._native_select_blocked = want_blocked
        if not in_war3() or cj is None:
            return
        try:
            # 切勿调用 cj.EnableSelect(False, True)：魔兽 1.27a 会在 Game.dll 内部直接清空玩家当前选区！
            # 底部控制台点击已由常驻 mmr_engine.dll (mmr_w3ui) 的 HookedWndProc 硬拦截，仅需关闭框选即可。
            if hasattr(cj, "EnableDragSelect"):
                cj.EnableDragSelect(bool(enabled), bool(enabled))
        except Exception:
            pass

    def _init_carry_icon_widget(self) -> None:
        """纯 ImGui 托管光标模式，无需创建旧版 DzUI 跟随图标。"""
        return

    def _show_carry_icon(self, icon_path: str) -> None:
        from ui.u14_imgui_bridge import imgui_overlay

        imgui_overlay.set_cursor("carry", carry_icon=icon_path)

    def _hide_carry_icon(self) -> None:
        from ui.u14_imgui_bridge import imgui_overlay

        imgui_overlay.set_cursor("normal")

    def begin_carry_item(self, slot: int, *, from_ui_click: bool = True) -> bool:
        """魔兽式右键拿起物品：进入手持态，随后点另一格=换格、点空地=扔地、点友军=交付、右键/ESC=取消。"""
        u = self._get_active_unit()
        if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
            return False
        inv = Inventory.get_readonly(u)
        if inv is None:
            return False
        st = inv.get_slot(int(slot))
        if st is None or st.locked:
            return False
        caster_hid = int(getattr(u, "handle_id", 0) or 0)
        self.cancel_targeting()
        self._carried_item = _CarriedItem(caster_hid=caster_hid, slot=int(slot), stack=st)
        self._unblock_select_on_lmb_up = False
        self._set_native_select_enabled(False, hold_unit=u)
        self._prev_down[_VK_LBUTTON] = bool(from_ui_click or get_ui_backend().is_key_down(_VK_LBUTTON))
        self._prev_down[_VK_RBUTTON] = bool(get_ui_backend().is_key_down(_VK_RBUTTON))
        icon_path = st.spec.icon or r"ReplaceableTextures\CommandButtons\BTNChestOfGold.blp"
        self._show_carry_icon(icon_path)
        self._notify_state_change()
        self._log(f"[ItemCarry] 拿起物品: 槽位 {slot} [{st.name}]（点另一格换格 / 点空地丢弃 / 点友军交付 / 右键取消）")
        return True

    def handle_carry_drop_on_slot(self, target_slot: int) -> bool:
        """手持物品时点击目标物品格：同步交换/合并槽位并退出手持态（保持当前英雄选区不丢失）。"""
        from core.m04_object_manager import ObjectManager

        carried = self._carried_item
        if carried is None:
            return False
        u = ObjectManager.get(carried.caster_hid) if carried.caster_hid else None
        if u is None:
            u = self._get_active_unit()
        self._carried_item = None
        self._hide_carry_icon()
        self.indicator.hide()
        # 延迟到鼠标完全松手后再恢复原生 3D 点选，防止点击穿透到地面取消选中当前英雄
        self._unblock_select_on_lmb_up = True
        self._notify_state_change()
        if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
            return False
        if carried.slot == int(target_slot):
            return True
        self._log(f"[ItemCarry] 换格/合并: 槽位 {carried.slot} -> {target_slot}")
        return inventory_sync.request_swap(u, carried.slot, int(target_slot))

    def handle_carry_give_to_unit(self, target_unit: Any) -> bool:
        """手持物品时点击队友头像（F1~F6）：直接交付（超距自动走过去）并保持原英雄选中。"""
        from core.m04_object_manager import ObjectManager

        carried = self._carried_item
        if carried is None:
            return False
        u = ObjectManager.get(carried.caster_hid) if carried.caster_hid else None
        if u is None:
            u = self._get_active_unit()
        self._carried_item = None
        self._hide_carry_icon()
        self.indicator.hide()
        self._unblock_select_on_lmb_up = True
        self._notify_state_change()
        if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
            return False
        if target_unit is None or target_unit is u or getattr(target_unit, "is_destroyed", False):
            return False
        if not Inventory.has_inventory(target_unit):
            return False
        self._log(f"[ItemCarry] 头像交付物品 [{carried.stack.name}] -> {getattr(target_unit, 'name', target_unit)}")
        return inventory_sync.request_give(u, carried.slot, target_unit)

    def _confirm_carried_item(
        self,
        *,
        tx: Optional[float] = None,
        ty: Optional[float] = None,
        target_hid: Optional[int] = None,
    ) -> bool:
        from core.m04_object_manager import ObjectManager

        carried = self._carried_item
        if carried is None:
            return False
        u = ObjectManager.get(carried.caster_hid) if carried.caster_hid else None
        if u is None:
            u = self._get_active_unit()
        def _is_ally_receiver(target_u: Any, caster: Any) -> bool:
            if target_u is None or target_u is caster or not Inventory.has_inventory(target_u):
                return False
            c_own = getattr(caster, "owner", None)
            t_own = getattr(target_u, "owner", None)
            if c_own is None or t_own is None:
                return False
            return c_own == t_own or bool(callable(getattr(c_own, "is_ally", None)) and c_own.is_ally(t_own))

        if tx is None or ty is None or target_hid is None:
            ctx_x, ctx_y, ctx_thid = self._read_cursor_world(
                exclude_hid=carried.caster_hid,
                unit_filter=lambda target_u, c=u: _is_ally_receiver(target_u, c),
            )
            tx = ctx_x if tx is None else float(tx)
            ty = ctx_y if ty is None else float(ty)
            target_hid = ctx_thid if target_hid is None else int(target_hid)
        self._carried_item = None
        self._hide_carry_icon()
        self.indicator.hide()
        self._unblock_select_on_lmb_up = True
        self._notify_state_change()
        if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
            return False
        if callable(getattr(u, "is_alive", None)) and not u.is_alive():
            return False
        if int(target_hid or 0):
            t_obj = ObjectManager.get(int(target_hid))
            if _is_ally_receiver(t_obj, u):
                self._log(f"[ItemCarry] 交付物品 [{carried.stack.name}] -> {getattr(t_obj, 'name', target_hid)}")
                return inventory_sync.request_give(u, carried.slot, t_obj)
        self._log(f"[ItemCarry] 定点丢弃 [{carried.stack.name}] -> ({float(tx):.1f}, {float(ty):.1f})")
        return inventory_sync.request_drop(u, carried.slot, carried.stack.count, tx=float(tx), ty=float(ty))
