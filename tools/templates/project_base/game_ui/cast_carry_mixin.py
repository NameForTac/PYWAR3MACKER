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
            if hasattr(cj, "EnableSelect"):
                cj.EnableSelect(bool(enabled), True)
            if hasattr(cj, "EnableDragSelect"):
                cj.EnableDragSelect(bool(enabled), bool(enabled))
        except Exception:
            pass

    def _request_restore_selection(self, u: Any) -> None:
        """通过宿主 HUD 的零异步同步通道将选区还原回原英雄。"""
        if u is None or getattr(u, "is_destroyed", False):
            return
        if callable(getattr(u, "is_alive", None)) and not u.is_alive():
            return
        fn = self._on_restore_selection or getattr(self._owner_widget, "_request_sync_select_unit", None)
        if callable(fn):
            try:
                fn(u)
            except Exception:
                pass

    def _arm_restore_selection(self, u: Any) -> None:
        """在左键点击目标交付/丢弃后，先短暂锁定本地 HUD 展示防闪烁，再于左键松手且错开 45ms 后同步选回原英雄。"""
        if u is None or getattr(u, "is_destroyed", False):
            return
        if callable(self._on_hold_selection):
            try:
                self._on_hold_selection(u, 280.0)
            except Exception:
                pass
        now_ms = time.monotonic() * 1000.0
        self._restore_select_unit = u
        self._restore_select_after_ms = now_ms + 45.0
        self._restore_select_until_ms = now_ms + 320.0

    def _init_carry_icon_widget(self) -> None:
        """纯本地 DzUI 跟随鼠标的手持物品图标（不创建任何 JASS 同步句柄，零异步）。"""
        if self._carry_icon_tex is None or getattr(self._carry_icon_tex, "destroyed", False):
            try:
                from ui.u04_widget import UILayer
                from ui.u05_panel import Texture

                tex = Texture(
                    x=0,
                    y=0,
                    w=42,
                    h=42,
                    image=r"ReplaceableTextures\CommandButtons\BTNChestOfGold.blp",
                    alpha=0.96,
                    visible=False,
                    level=100,
                    layer=UILayer.OVERLAY,
                    name="cast_carry_item_icon",
                )
                tex.interactive = False
                tex.block_pointer = False
                tex.follow_mouse(True, center=False, offset_x=-46.0, offset_y=-46.0, clamp_screen=True)
                self._carry_icon_tex = tex
            except Exception as exc:
                self._log(f"[ItemCarry] 预创建跟随图标异常: {exc}")

    def _show_carry_icon(self, icon_path: str) -> None:
        if self._carry_icon_tex is None or getattr(self._carry_icon_tex, "destroyed", False):
            self._init_carry_icon_widget()
        tex = self._carry_icon_tex
        if tex is None:
            return
        try:
            if getattr(tex, "image", None) != icon_path:
                tex.set_image(icon_path)
            tex.show()
            if tex.frame_id:
                tex.backend.bring_to_front(tex.frame_id, priority=0)
            mx_px, my_px = pointer.mouse_pos
            pointer._update_single_follower(tex, mx_px, my_px)
        except Exception as exc:
            self._log(f"[ItemCarry] 跟随图标显示异常: {exc}")

    def _hide_carry_icon(self) -> None:
        if self._carry_icon_tex is not None and not getattr(self._carry_icon_tex, "destroyed", False):
            try:
                self._carry_icon_tex.hide()
            except Exception:
                pass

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
        """手持物品时点击目标物品格：同步交换/合并槽位并退出手持态。"""
        carried = self._carried_item
        if carried is None:
            return False
        u = self._get_active_unit()
        self._carried_item = None
        self._hide_carry_icon()
        self.indicator.hide()
        self._unblock_select_on_lmb_up = False
        self._set_native_select_enabled(True)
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
        self._unblock_select_on_lmb_up = False
        self._set_native_select_enabled(True)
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
        if tx is None or ty is None or target_hid is None:
            ctx_x, ctx_y, ctx_thid = self._read_cursor_world(
                exclude_hid=carried.caster_hid,
                unit_filter=lambda target_u, c=u: target_u is not c and Inventory.has_inventory(target_u),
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
            if t_obj is not None and t_obj is not u and Inventory.has_inventory(t_obj):
                self._log(f"[ItemCarry] 交付物品 [{carried.stack.name}] -> {getattr(t_obj, 'name', target_hid)}")
                ok = inventory_sync.request_give(u, carried.slot, t_obj)
                self._arm_restore_selection(u)
                return ok
        self._log(f"[ItemCarry] 定点丢弃 [{carried.stack.name}] -> ({float(tx):.1f}, {float(ty):.1f})")
        ok = inventory_sync.request_drop(u, carried.slot, carried.stack.count, tx=float(tx), ty=float(ty))
        self._arm_restore_selection(u)
        return ok
