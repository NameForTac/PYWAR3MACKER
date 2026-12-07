# -*- coding: utf-8 -*-
"""
game_ui/cast_loot_mixin.py — 地面掉落物悬停提示、闪色呼吸、左键选中与右键拾取光圈 Mixin

所有方法均在本地异步层运行，除开局 install() 对称预创建 1 个 SelectionCircleSmall.blp Image 外，
绝不懒建/懒毁任何 JASS 句柄，100% 零联机异步。
"""
from __future__ import annotations

import math
import time
from typing import Any, Optional

from combat.c10_inventory import ItemCategory
from combat.c11_loot import RARITY_VISUALS, GroundLoot, world_loot
from core.m01_platform import cj, in_war3


class LootInteractionMixin:
    """管理地面掉落物悬停 Tooltip、宝箱闪色、贴地选中光圈与走近拾取常驻绿圈。"""

    @staticmethod
    def _format_loot_tooltip(loot: GroundLoot, active_unit: Any = None) -> tuple[str, str]:
        vis = RARITY_VISUALS.get(max(1, min(5, int(loot.rarity))), RARITY_VISUALS[1])
        r, g, b, _ = vis.color_rgba
        hex_color = f"|cff{r:02x}{g:02x}{b:02x}"
        qty = f" x{loot.stack.count}" if loot.stack.count > 1 else ""
        title = f"{hex_color}[{vis.label}] {loot.stack.name}{qty}|r"

        spec = loot.stack.spec
        cat_map = {
            ItemCategory.EQUIPMENT: "装备",
            ItemCategory.CONSUMABLE: "消耗品",
            ItemCategory.MATERIAL: "材料",
            ItemCategory.QUEST: "任务物品",
        }
        slot_map = {
            "weapon": "武器",
            "armor": "护甲",
            "helm": "头盔",
            "boots": "靴子",
            "ring": "戒指",
            "amulet": "项链",
            "accessory": "饰品",
        }
        cat_txt = cat_map.get(spec.category, "物品")
        if spec.category == ItemCategory.EQUIPMENT and spec.equip_slot:
            cat_txt = f"{cat_txt} · {slot_map.get(spec.equip_slot, spec.equip_slot)}"
        lines = [f"|cffcccccc{cat_txt}|r"]

        if spec.attrs:
            attr_parts = []
            for k, v in spec.attrs.items():
                if k.endswith("%") or ("率" in k and abs(v) <= 1.0):
                    val_str = f"+{v * 100:.0f}%" if ("率" in k and abs(v) <= 1.0 and not k.endswith("%")) else f"+{v:g}%"
                else:
                    val_str = f"+{v:g}"
                attr_parts.append(f"|cff66ff99{k} {val_str}|r")
            lines.append("  ".join(attr_parts))

        desc = loot.stack.get_description(active_unit)
        if desc:
            lines.append(desc)

        if loot.owner_player is not None and loot.protect_until_ms > 0:
            from core.m05_timer import clock as logic_clock_ms

            rem_s = (loot.protect_until_ms - int(logic_clock_ms())) / 1000.0
            if rem_s > 0.1:
                lines.append(f"|cffffcc66归属保护中（剩余 {rem_s:.0f}s）|r")

        lines.append("|cff999999左键选中查看 · 右键走过去拾取|r")
        return title, "\n".join(lines)

    def _clear_hovered_loot_visual(self) -> None:
        if not self._hovered_loot_id:
            return
        old = world_loot.get(self._hovered_loot_id)
        self._hovered_loot_id = 0
        if old is not None and not old.is_destroyed and old.model_effect is not None:
            try:
                old.model_effect.set_color(255, 255, 255, 255)
            except Exception:
                pass
        self._refresh_loot_ring_visual()

    def _update_hovered_loot_visual(self, loot: Optional[GroundLoot]) -> None:
        """鼠标悬停地面物品时让宝箱模型周期呼吸闪色（100% 本地视觉，零异步）。"""
        if loot is None or loot.is_destroyed:
            self._clear_hovered_loot_visual()
            return
        if self._hovered_loot_id and self._hovered_loot_id != loot.loot_id:
            self._clear_hovered_loot_visual()
        self._hovered_loot_id = loot.loot_id

        phase = 0.5 + 0.5 * math.sin(time.monotonic() * 11.0)
        vis = RARITY_VISUALS.get(max(1, min(5, int(loot.rarity))), RARITY_VISUALS[1])
        tr, tg, tb = (120, 255, 140) if loot.rarity <= 1 else (vis.color_rgba[0], vis.color_rgba[1], vis.color_rgba[2])
        r = int(round(255 + (tr - 255) * phase))
        g = int(round(255 + (tg - 255) * phase))
        b = int(round(255 + (tb - 255) * phase))
        if loot.model_effect is not None and not loot.model_effect.is_destroyed:
            try:
                loot.model_effect.set_color(r, g, b, 255)
            except Exception:
                pass
        if not self._picking_loot_id and not self._selected_loot_id and in_war3() and self._loot_ring_img is not None:
            try:
                alpha = int(round(115 + 125 * phase))
                cj.SetImagePosition(self._loot_ring_img, loot.x - 32.0, loot.y - 32.0, 0.0)
                cj.SetImageColor(self._loot_ring_img, tr, tg, tb, alpha)
                cj.ShowImage(self._loot_ring_img, True)
            except Exception:
                pass

    def _resolve_world_loot_hover(self, wx: float, wy: float) -> Optional[tuple[Any, str, str]]:
        """供 PointerManager 调用的只读地面掉落物悬停解析器（零副作用、零异步）。"""
        if self.is_targeting:
            self._clear_hovered_loot_visual()
            return None
        loot = world_loot.find_at_readonly(float(wx), float(wy), radius=56.0)
        if loot is None or loot.is_destroyed:
            self._clear_hovered_loot_visual()
            return None
        self._update_hovered_loot_visual(loot)
        title, body = self._format_loot_tooltip(loot, self._get_active_unit())
        return (f"loot:{loot.loot_id}", title, body)

    def _init_loot_selection_visuals(self) -> None:
        """开局对称预创建 1 个贴地选中光圈 Image，避免本地点击时懒分配句柄导致异步。"""
        if in_war3() and self._loot_ring_img is None:
            try:
                img = cj.CreateImage(
                    r"ReplaceableTextures\Selection\SelectionCircleSmall.blp",
                    64.0,
                    64.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    2,
                )
                if img:
                    cj.SetImageAboveWater(img, True, True)
                    cj.SetImageConstantHeight(img, False, 0.0)
                    cj.SetImageRenderAlways(img, True)
                    cj.ShowImage(img, False)
                    self._loot_ring_img = img
            except Exception:
                self._loot_ring_img = None

        self._init_carry_icon_widget()

    def _refresh_loot_ring_visual(self) -> None:
        """统一渲染地面光圈：优先显示正在走近拾取的绿色光圈，其次显示左键选中的品质光圈，否则隐藏。"""
        if not in_war3() or self._loot_ring_img is None:
            return
        pick_loot = world_loot.get(self._picking_loot_id) if self._picking_loot_id else None
        if pick_loot is not None and not pick_loot.is_destroyed:
            try:
                cj.SetImagePosition(self._loot_ring_img, pick_loot.x - 32.0, pick_loot.y - 32.0, 0.0)
                cj.SetImageColor(self._loot_ring_img, 80, 255, 80, 255)
                cj.ShowImage(self._loot_ring_img, True)
            except Exception:
                pass
            return
        sel = self.selected_loot
        if sel is not None:
            vis = RARITY_VISUALS.get(max(1, min(5, int(sel.rarity))), RARITY_VISUALS[1])
            try:
                cj.SetImagePosition(self._loot_ring_img, sel.x - 32.0, sel.y - 32.0, 0.0)
                cj.SetImageColor(self._loot_ring_img, vis.color_rgba[0], vis.color_rgba[1], vis.color_rgba[2], 255)
                cj.ShowImage(self._loot_ring_img, True)
            except Exception:
                pass
            return
        try:
            cj.ShowImage(self._loot_ring_img, False)
        except Exception:
            pass

    def set_picking_loot_ring(self, loot: GroundLoot) -> None:
        """右键走近拾取期间持续在物品脚下显示绿色光圈，直到拾取完成、失败或改发其他指令才清除。"""
        if loot is None or loot.is_destroyed:
            self.clear_picking_loot_ring()
            return
        self._picking_loot_id = loot.loot_id
        self._refresh_loot_ring_visual()

    def clear_picking_loot_ring(self) -> None:
        if not self._picking_loot_id:
            return
        self._picking_loot_id = 0
        self._refresh_loot_ring_visual()

    def _on_loot_pickup_done(self, _unit: Any, loot: Any, *_args: Any) -> None:
        if self._picking_loot_id and getattr(loot, "loot_id", 0) == self._picking_loot_id:
            self.clear_picking_loot_ring()

    def _on_loot_pickup_failed(self, _unit: Any, loot: Any, *_args: Any) -> None:
        if self._picking_loot_id and getattr(loot, "loot_id", 0) == self._picking_loot_id:
            self.clear_picking_loot_ring()

    def _on_unit_command_cancel_ring(self, unit: Any, _cmd: str = "") -> None:
        if self._picking_loot_id and unit is self._get_active_unit():
            self.clear_picking_loot_ring()

    @property
    def selected_loot(self) -> Optional[GroundLoot]:
        if not self._selected_loot_id:
            return None
        loot = world_loot.get(self._selected_loot_id)
        if loot is None or loot.is_destroyed:
            return None
        return loot

    def select_ground_loot(self, loot_or_id: GroundLoot | int) -> bool:
        """纯本地左键选中地面掉落物：显示贴地品质选圈并通知底部 HUD 切换至物品信息（零异步）。"""
        loot = loot_or_id if isinstance(loot_or_id, GroundLoot) else world_loot.get(int(loot_or_id))
        if loot is None or loot.is_destroyed:
            self.clear_selected_loot()
            return False

        self._selected_loot_id = loot.loot_id
        self._refresh_loot_ring_visual()

        if self._on_loot_selected is not None:
            try:
                self._on_loot_selected(loot)
            except Exception:
                pass
        return True

    def clear_selected_loot(self) -> None:
        if not self._selected_loot_id:
            return
        self._selected_loot_id = 0
        self._refresh_loot_ring_visual()
        if self._on_loot_selected is not None:
            try:
                self._on_loot_selected(None)
            except Exception:
                pass
