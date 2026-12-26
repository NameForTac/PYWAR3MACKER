# -*- coding: utf-8 -*-
"""
game_ui/hud_action_bar.py — HUD 顶部菜单栏、12 格技能栏（SkillBook 联动）与 6 格物品栏
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from combat.c07_skill import CastContext, SkillBook, SkillInstance, TargetType
from combat.c08_caster import skill_caster
from combat.c10_inventory import Inventory, ItemCategory, ItemStack, inventory_sync
from game_ui.hud_models import ItemSlotConfig, SkillSlotConfig
from game_ui.war3_assets import DEFAULT_EMPTY_SLOT_ICON, DEFAULT_HOTKEYS
from ui.u07_button import Button


class HUDActionBarMixin:
    """负责顶部菜单（F9~F12）、自定义资源文本、12 格技能栏与 6 格物品栏渲染及同步触发。"""

    def set_extra_resource(self, text: str) -> Any:
        if not self._destroyed:
            self.extra_res_text.set_text(text)
        return self

    def set_top_menu_handler(self, index: int, handler: Optional[Callable[[Button], None]]) -> Any:
        """绑定顶部 4 个菜单按钮（0=任务F9, 1=菜单F10, 2=盟友F11, 3=记录F12）的点击回调"""
        if 0 <= index < 4:
            if handler is None:
                self._top_menu_handlers.pop(index, None)
            else:
                self._top_menu_handlers[index] = handler
        return self

    def set_top_menu_enabled(self, index: int, enabled: bool) -> Any:
        """设置顶部菜单按钮可用/禁用状态（可用=人族蓝底金字+高亮，禁用=灰底灰字）"""
        if not (0 <= index < 4) or self._destroyed:
            return self
        btn = self.top_menu_buttons[index]
        btn.set_enabled(bool(enabled))
        raw = self._top_menu_labels[index]
        if enabled:
            self._top_menu_disabled_overlays[index].hide()
            btn.set_text(f"|cffffcc00{raw}|r")
        else:
            self._top_menu_highlight_overlays[index].hide()
            self._top_menu_disabled_overlays[index].show()
            btn.set_text(f"|cff888888{raw}|r")
        return self

    def _on_top_menu_click(self, index: int, btn: Button) -> None:
        takeover_router = getattr(self, "_imgui_system_menu_dispatch", None)
        if callable(takeover_router):
            try:
                if takeover_router(index):
                    return
            except Exception:
                pass
        handlers = getattr(self, "_top_menu_handlers", None)
        handler = handlers.get(index) if isinstance(handlers, dict) else None
        if handler is not None:
            handler(btn)
            return
        _vk_map = (0x78, 0x79, 0x7A, 0x7B)
        if 0 <= index < 4:
            vk = _vk_map[index]
            sent = False
            try:
                from core.m01_platform import cj, in_war3, japi

                if in_war3() and japi is not None:
                    lp = cj.GetLocalPlayer()
                    if callable(getattr(japi, "DzForceUiKeyboard", None)):
                        japi.DzForceUiKeyboard(lp, vk, 1)
                        japi.DzForceUiKeyboard(lp, vk, 0)
                        sent = True
                    elif callable(getattr(japi, "DzSendKeyboard", None)):
                        japi.DzSendKeyboard(lp, vk, 1)
                        japi.DzSendKeyboard(lp, vk, 0)
                        sent = True
                if in_war3() and not sent:
                    import ctypes

                    u32 = ctypes.windll.user32
                    hwnd = u32.GetActiveWindow() or u32.GetForegroundWindow()
                    if hwnd:
                        sc = int(u32.MapVirtualKeyW(vk, 0) or 0)
                        lp_down = (sc << 16) | 1
                        lp_up = (sc << 16) | 0xC0000001
                        u32.PostMessageW(hwnd, 0x0100, vk, lp_down)  # WM_KEYDOWN
                        u32.PostMessageW(hwnd, 0x0101, vk, lp_up)    # WM_KEYUP
            except Exception:
                pass
        try:
            from core.m02_event import bus

            bus.emit("hud:top_menu_click", index=index, hud=self)
        except Exception:
            pass

    def set_skill(self, slot: int, cfg: Optional[SkillSlotConfig], *, unit: Any = None) -> Any:
        if not (0 <= slot < 12) or self._destroyed:
            return self
        target = unit if unit is not None else self._hero
        if target is not None:
            ukey = self._unit_key(target)
            arr = self._unit_skills.setdefault(ukey, [None] * 12)
            arr[slot] = cfg
        else:
            self._skills[slot] = cfg
        active = self._active_unit or self._hero
        if target is None or active is None or self._unit_key(target) == self._unit_key(active):
            self._skills[slot] = cfg
            self._apply_skill_slot_ui(slot, cfg)
        return self

    def set_type_skills(self, type_code: str, slots: Dict[int, Optional[SkillSlotConfig]]) -> Any:
        """为单位类型（如 'hfoo'/'Hamg'）注册默认技能栏配置"""
        arr = self._type_skills.setdefault(str(type_code), [None] * 12)
        for slot, cfg in slots.items():
            if 0 <= slot < 12:
                arr[slot] = cfg
        self._displayed_bar_unit_key = None
        return self

    def set_item(self, slot: int, cfg: Optional[ItemSlotConfig], *, unit: Any = None) -> Any:
        if not (0 <= slot < 6) or self._destroyed:
            return self
        target = unit if unit is not None else self._hero
        if target is not None:
            ukey = self._unit_key(target)
            arr = self._unit_items.setdefault(ukey, [None] * 6)
            arr[slot] = cfg
        else:
            self._items[slot] = cfg
        active = self._active_unit or self._hero
        if target is None or active is None or self._unit_key(target) == self._unit_key(active):
            self._items[slot] = cfg
            self._apply_item_slot_ui(slot, cfg)
        return self

    @staticmethod
    def _unit_key(u: Any) -> Any:
        if u is None:
            return None
        gref = getattr(u, "game_ref", None)
        if gref:
            return ("ref", gref)
        return ("id", id(u))

    def _default_skills_for_unit(self, u: Any) -> List[Optional[SkillSlotConfig]]:
        """纯净 12 格技能栏：彻底移除 A/S/H/M 原生基础指令，仅显示已注册的自定义技能"""
        tc = self._unit_type_id_str(u)
        if tc in self._type_skills:
            return list(self._type_skills[tc])
        return [None] * 12

    @staticmethod
    def _skill_instance_to_slot_cfg(inst: SkillInstance, slot: int) -> SkillSlotConfig:
        spec = inst.spec
        target_labels = {
            TargetType.INSTANT: "瞬发",
            TargetType.POINT: "点目标",
            TargetType.AOE: f"范围 ({spec.aoe_radius:.0f})",
            TargetType.UNIT: "单位目标",
            TargetType.PASSIVE: "被动",
            TargetType.TOGGLE: "开关（已开启）" if inst.toggled_on else "开关（未开启）",
        }
        t_lbl = target_labels.get(spec.target_type, "")
        charge_str = f"  充能: {inst.charges}/{spec.max_charges}" if spec.max_charges > 0 else ""
        range_str = f"  射程: {spec.cast_range:.0f}" if spec.target_type in (TargetType.POINT, TargetType.AOE, TargetType.UNIT) else ""
        desc_text = f"|cffaaaaaa类型: {t_lbl}{range_str}{charge_str}|r\n{inst.get_desc()}"
        return SkillSlotConfig(
            skill_id=inst.skill_id,
            name=f"{spec.name} (Lv.{inst.level})",
            icon=spec.icon,
            hotkey=spec.hotkey or DEFAULT_HOTKEYS[slot],
            mana_cost=0.0 if spec.target_type == TargetType.PASSIVE else spec.mana_cost,
            cooldown_ms=0 if spec.target_type == TargetType.PASSIVE else spec.cooldown_ms,
            desc=desc_text,
        )

    def _apply_skill_slot_ui(self, slot: int, cfg: Optional[SkillSlotConfig]) -> None:
        if getattr(self, "_imgui_hud", None) is not None:
            return
        btn = self.skill_buttons[slot]
        hk_lbl = self.skill_hotkey_labels[slot]
        if cfg is None:
            btn.normal_image = DEFAULT_EMPTY_SLOT_ICON
            btn.set_image(DEFAULT_EMPTY_SLOT_ICON)
            btn.set_alpha(0.25)
            btn.set_text("")
            btn.clear_tooltip()
            hk_lbl.set_text("")
            return

        btn.normal_image = cfg.icon
        btn.set_image(cfg.icon)
        btn.set_alpha(1.0)
        hk = cfg.hotkey or DEFAULT_HOTKEYS[slot]
        hk_lbl.set_text(hk)
        mana_line = f"|cff66ccff法力消耗: {cfg.mana_cost:.0f}|r" if cfg.mana_cost > 0 else "|cff88ff88无消耗|r"
        cd_line = f"冷却: {cfg.cooldown_ms / 1000.0:.1f} 秒" if cfg.cooldown_ms > 0 else "无冷却"
        btn.set_tooltip(
            f"{mana_line}   {cd_line}\n{cfg.desc}",
            title=f"|cffffcc00{cfg.name}|r [{hk}]",
            icon=cfg.icon,
            width=320,
            follow_mouse=True,
        )

    def _apply_item_slot_ui(self, slot: int, cfg: Optional[ItemSlotConfig], *, readonly: bool = False) -> None:
        if getattr(self, "_imgui_hud", None) is not None:
            return
        btn = self.item_buttons[slot]
        chg_lbl = self.item_charge_labels[slot]
        carried_slot = self.cast_controller.carried_item_slot if hasattr(self, "cast_controller") else -1
        if cfg is None:
            btn.normal_image = DEFAULT_EMPTY_SLOT_ICON
            btn.set_image(DEFAULT_EMPTY_SLOT_ICON)
            btn.set_alpha(0.0)
            btn.set_text("")
            btn.clear_tooltip()
            chg_lbl.set_text("")
            chg_lbl.set_visible(False)
            return

        btn.normal_image = cfg.icon
        btn.set_image(cfg.icon)
        is_carried = (not readonly) and (slot == carried_slot)
        btn.set_alpha(0.0 if is_carried else 1.0)
        chg_lbl.set_text(str(cfg.charges) if cfg.charges > 1 else "")
        chg_lbl.set_visible(not is_carried)
        if readonly:
            tip_body = f"{cfg.desc}\n|cffaaaaaa仅查看（他人单位物品）|r" if cfg.desc else "|cffaaaaaa仅查看（他人单位物品）|r"
        elif "|cff88ff88" in (cfg.desc or ""):
            tip_body = cfg.desc
        else:
            tip_body = f"{cfg.desc}\n|cff88ff88左键使用 / 右键拿起(换格·扔地·给队友)|r"
        btn.set_tooltip(
            tip_body,
            title=f"|cffffcc00{cfg.name}|r",
            icon=cfg.icon,
            width=300,
            follow_mouse=True,
        )

    @staticmethod
    def _inventory_stack_to_slot_cfg(stack: ItemStack, unit: Any, *, readonly: bool = False) -> ItemSlotConfig:
        icon = stack.spec.icon or r"ReplaceableTextures\CommandButtons\BTNChestOfGold.blp"
        desc = stack.get_description(unit)
        inv = Inventory.get_readonly(unit)
        auto_eq = inv.auto_equip_in_slots if inv is not None else True
        has_active = stack.spec.active_skill is not None or stack.spec.on_use is not None
        if readonly:
            full_desc = desc or ""
        else:
            if stack.spec.category == ItemCategory.EQUIPMENT:
                if auto_eq:
                    hint = "已装备生效 · 左键施放主动 / 右键拿起(换格·扔地·给队友)" if has_active else "已装备生效 · 右键拿起(换格·扔地·给队友)"
                else:
                    hint = "左键穿戴装备 / 右键拿起(换格·扔地·给队友)"
            else:
                hint = "左键使用 / 右键拿起(换格·扔地·给队友)"
            full_desc = f"{desc}\n|cff88ff88{hint}|r" if desc else f"|cff88ff88{hint}|r"
        cd_ms = (
            stack.spec.active_skill.cooldown_ms
            if (stack.spec.active_skill is not None and stack.spec.active_skill.cooldown_ms > 0)
            else stack.spec.cooldown_ms
        )
        return ItemSlotConfig(
            item_id=stack.item_id,
            name=stack.name,
            icon=icon,
            desc=full_desc,
            charges=stack.count,
            cooldown_ms=cd_ms,
        )

    def _refresh_items_from_inventory_or_static(self, u: Any, ukey: Any, *, readonly: bool = False) -> None:
        inv = Inventory.get_readonly(u)
        has_dz_items = getattr(self, "_imgui_hud", None) is None and hasattr(self, "item_buttons")
        if inv is not None:
            for i in range(6):
                st = inv.get_slot(i)
                cfg = self._inventory_stack_to_slot_cfg(st, u, readonly=readonly) if st is not None else None
                self._items[i] = cfg
                self._apply_item_slot_ui(i, cfg, readonly=readonly)
                if has_dz_items:
                    rem_ms = inv.slot_cooldown_remaining_ms(i) if st is not None else 0
                    if st is not None and rem_ms > 0:
                        total_cd = max(cfg.cooldown_ms if cfg else 0, rem_ms)
                        self.item_buttons[i].start_cd(total_cd, remaining_ms=rem_ms)
                    else:
                        self.item_buttons[i].clear_cd()
            return

        unit_it = self._unit_items.get(ukey)
        for i in range(6):
            cfg = unit_it[i] if unit_it is not None else None
            self._items[i] = cfg
            self._apply_item_slot_ui(i, cfg, readonly=readonly)

    def _sync_items_only_for_unit(self, u: Any) -> None:
        """只读同步非己方单位的 6 格物品栏（供其他玩家查看装备图标与 Tooltip，但不开放使用）。"""
        ukey = self._unit_key(u)
        inv = Inventory.get_readonly(u)
        inv_ver = inv.version if inv is not None else -1
        if inv is not None:
            if ukey == getattr(self, "_displayed_ro_inv_key", None) and inv_ver == getattr(self, "_displayed_ro_inv_ver", -2):
                return
            self._displayed_ro_inv_key = ukey
            self._displayed_ro_inv_ver = inv_ver
            self._refresh_items_from_inventory_or_static(u, ukey, readonly=True)
            return

        unit_it = self._unit_items.get(ukey)
        for i in range(6):
            cfg = unit_it[i] if unit_it is not None else None
            if cfg is not self._items[i]:
                self._items[i] = cfg
                self._apply_item_slot_ui(i, cfg, readonly=True)

    def _sync_action_bars_for_unit(self, u: Any) -> None:
        """按当前选中单位实时切换 12 格技能栏（优先读取纯 Python SkillBook）与 6 格物品栏（优先读取纯 Python Inventory）"""
        ukey = self._unit_key(u)
        book = SkillBook.peek(u)
        book_ver = book.version if book is not None else -1
        inv = Inventory.get_readonly(u)
        inv_ver = inv.version if inv is not None else -1
        if (
            ukey == self._displayed_bar_unit_key
            and book_ver == self._displayed_skillbook_ver
            and inv_ver == getattr(self, "_displayed_inventory_ver", -2)
        ):
            return
        self._displayed_bar_unit_key = ukey
        self._displayed_skillbook_ver = book_ver
        self._displayed_inventory_ver = inv_ver

        from core.m03_game_object import resolve_handle_id

        u_hid = int(u.get_id() if callable(getattr(u, "get_id", None)) else resolve_handle_id(getattr(u, "game_ref", 0))) if u is not None else 0
        has_dz_btns = getattr(self, "_imgui_hud", None) is None and hasattr(self, "skill_buttons")
        if has_dz_btns:
            for i in range(12):
                if isinstance(self.skill_buttons[i].sync_data, dict):
                    self.skill_buttons[i].sync_data["u"] = u_hid
            for i in range(6):
                if isinstance(self.item_buttons[i].sync_data, dict):
                    self.item_buttons[i].sync_data["u"] = u_hid

        if book is not None:
            slots = book.all_slots()
            for i in range(12):
                inst = slots[i]
                cfg = self._skill_instance_to_slot_cfg(inst, i) if inst is not None else None
                self._skills[i] = cfg
                self._apply_skill_slot_ui(i, cfg)
                if has_dz_btns:
                    if inst is not None and inst.cooldown_remaining_ms > 0:
                        self.skill_buttons[i].start_cd(
                            max(inst.spec.cooldown_ms, inst.cooldown_remaining_ms),
                            remaining_ms=inst.cooldown_remaining_ms,
                        )
                    else:
                        self.skill_buttons[i].clear_cd()
        else:
            unit_sk = self._unit_skills.get(ukey)
            if unit_sk is None:
                unit_sk = self._default_skills_for_unit(u)
            for i in range(12):
                self._skills[i] = unit_sk[i]
                self._apply_skill_slot_ui(i, unit_sk[i])
                if has_dz_btns:
                    self.skill_buttons[i].clear_cd()

        self._skill_visual_cache = [("", False, "") for _ in range(12)]
        self._refresh_skill_bar_states()
        self._refresh_items_from_inventory_or_static(u, ukey)

    def _refresh_skill_bar_states(self) -> None:
        """
        实时同步 12 格技能栏视觉状态（带脏缓存，零多余 C++ 调用）：
        - 瞄准中：亮绿金边框高亮
        - 引导/前摇施法中：亮青边框高亮
        - 开关技能已开启：暖金边框常亮
        - 法力不足：图标蓝暗化 (#5577CC)
        - 充能数：右下角实时显示剩余充能
        """
        if self._destroyed or getattr(self, "_imgui_hud", None) is not None:
            return
        u = self._active_unit or self._hero
        book = SkillBook.peek(u) if u is not None else None
        t_slot = self.cast_controller.targeting_slot if hasattr(self, "cast_controller") else -1
        casting_sid = skill_caster.active_skill_id(u) if u is not None else None
        slots = book.all_slots() if book is not None else [None] * 12

        for i in range(12):
            btn = self.skill_buttons[i]
            oom_ov = self.skill_oom_overlays[i] if i < len(self.skill_oom_overlays) else None
            hk_lbl = self.skill_hotkey_labels[i] if i < len(self.skill_hotkey_labels) else None
            glow = self.skill_state_overlays[i]
            chg_lbl = self.skill_charge_labels[i]
            inst = slots[i]

            if inst is None:
                glow_col = ""
                oom = False
                chg_txt = ""
            else:
                if i == t_slot:
                    glow_col = "#55FF88"  # 瞄准中
                elif casting_sid is not None and inst.skill_id == casting_sid:
                    glow_col = "#44DDFF"  # 引导/前摇施法中
                elif inst.toggled_on:
                    glow_col = "#FFCC33"  # 开关技能已开启
                else:
                    glow_col = ""
                oom = (
                    inst.spec.target_type != TargetType.PASSIVE
                    and not inst.is_on_cooldown
                    and not inst.has_enough_mana()
                )
                chg_txt = str(inst.charges) if inst.spec.max_charges > 0 else ""

            state = (glow_col, oom, chg_txt)
            if state == self._skill_visual_cache[i]:
                continue
            self._skill_visual_cache[i] = state

            if glow_col:
                glow.set_color(glow_col)
                glow.show()
            else:
                glow.hide()

            if oom_ov is not None:
                if oom:
                    oom_ov.show()
                else:
                    oom_ov.hide()
            if hk_lbl is not None:
                hk_lbl.set_color("#6688CC" if oom else "#FFDD55")
            chg_lbl.set_text(chg_txt)

        # 空格子或手持物品期间将对应格子置为纯透明（透出底板 6 个空格框），放下/取消后立刻恢复
        carried_slot = self.cast_controller.carried_item_slot if hasattr(self, "cast_controller") else -1
        for idx_i, ib in enumerate(self.item_buttons):
            is_empty = self._items[idx_i] is None
            is_carried = idx_i == carried_slot
            ib.set_alpha(0.0 if (is_empty or is_carried) else 1.0)
            if idx_i < len(self.item_charge_labels):
                self.item_charge_labels[idx_i].set_visible(not is_empty and not is_carried)

    # ------------------------------------------------------------------
    # 技能与物品的联机同步触发回调
    # ------------------------------------------------------------------
    def _on_local_skill_btn_click(self, slot: int) -> None:
        """本地点击技能按钮：仅己方单位且非手持物品态时允许触发纯 Python SkillBook 施法。"""
        if self._destroyed or not (0 <= slot < 12):
            return
        if hasattr(self, "cast_controller") and self.cast_controller.is_carrying_item:
            return
        u = self._active_unit or self._hero
        if u is None or not self._is_owned_by_local_player(u):
            return
        book = SkillBook.peek(u)
        if book is not None and book.get_slot(slot) is not None:
            self.cast_controller.trigger_slot(slot, from_ui_click=True)

    def _on_skill_caster_executed(self, ctx: CastContext) -> None:
        """同步施法生效后刷新当前选中单位对应技能格的冷却遮罩与开关描述"""
        if self._destroyed or getattr(self, "_imgui_hud", None) is not None:
            return
        active = self._active_unit or self._hero
        if active is None or self._unit_key(active) != self._unit_key(ctx.caster):
            return
        book = SkillBook.peek(active)
        if book is None:
            return
        slot = book.slot_of(ctx.skill.skill_id)
        if 0 <= slot < 12:
            if ctx.skill.cooldown_remaining_ms > 0:
                self.skill_buttons[slot].start_cd(
                    max(ctx.skill.spec.cooldown_ms, ctx.skill.cooldown_remaining_ms),
                    remaining_ms=ctx.skill.cooldown_remaining_ms,
                )
            cfg = self._skill_instance_to_slot_cfg(ctx.skill, slot)
            self._skills[slot] = cfg
            self._apply_skill_slot_ui(slot, cfg)
            self._refresh_skill_bar_states()

    def _on_sync_skill_click(self, player: Any, btn: Optional[Button], data: Any) -> None:
        if self._destroyed or not isinstance(data, dict):
            return
        slot = int(data.get("slot", -1))
        if not (0 <= slot < 12):
            return
        from combat.c08_caster import SkillCaster
        from core.m04_object_manager import ObjectManager

        u_hid = int(data.get("u", 0) or 0)
        target_u = ObjectManager.get(u_hid) if u_hid else self._hero
        if target_u is None or getattr(target_u, "is_destroyed", False):
            return
        if not SkillCaster._is_same_player(getattr(target_u, "owner", None), player):
            return
        book = SkillBook.peek(target_u)
        if book is not None and book.get_slot(slot) is not None:
            return
        ukey = self._unit_key(target_u)
        u_arr = self._unit_skills.get(ukey)
        cfg = u_arr[slot] if u_arr is not None else self._skills[slot]
        if cfg is None:
            return
        if cfg.cooldown_ms > 0 and btn is not None and not btn.destroyed:
            active = self._active_unit or self._hero
            if active is target_u:
                btn.start_cd(cfg.cooldown_ms)
        if cfg.on_cast is not None:
            cfg.on_cast(player, target_u, cfg)

    def _on_sync_item_click(self, player: Any, btn: Optional[Button], data: Any) -> None:
        if self._destroyed or not isinstance(data, dict):
            return
        slot = int(data.get("slot", -1))
        if not (0 <= slot < 6):
            return
        from combat.c08_caster import SkillCaster
        from core.m04_object_manager import ObjectManager

        u_hid = int(data.get("u", 0) or 0)
        target_u = ObjectManager.get(u_hid) if u_hid else self._hero
        if target_u is None or getattr(target_u, "is_destroyed", False):
            return
        if not SkillCaster._is_same_player(getattr(target_u, "owner", None), player):
            return
        inv = Inventory.get_readonly(target_u)
        if inv is not None and inv.get_slot(slot) is not None:
            # 纯 Python Inventory 槽位已由 _on_local_item_btn_click -> cast_controller -> inv:op 统一处理，此处不重复触发
            return
        ukey = self._unit_key(target_u)
        u_arr = self._unit_items.get(ukey)
        cfg = u_arr[slot] if u_arr is not None else self._items[slot]
        if cfg is None:
            return
        if cfg.cooldown_ms > 0 and btn is not None and not btn.destroyed:
            active = self._active_unit or self._hero
            if active is target_u:
                btn.start_cd(cfg.cooldown_ms)
        if cfg.on_use is not None:
            cfg.on_use(player, target_u, cfg)

    def _on_local_item_btn_click(self, slot: int) -> None:
        """本地左键点击物品格：若正处于右键拿起态则换格/合并，否则触发物品主动技能/使用。"""
        if self._destroyed or not (0 <= slot < 6):
            return
        u = self._active_unit or self._hero
        if u is None or not self._is_owned_by_local_player(u):
            return
        if hasattr(self, "cast_controller") and self.cast_controller.is_carrying_item:
            self.cast_controller.handle_carry_drop_on_slot(slot)
            return
        inv = Inventory.get_readonly(u)
        if inv is not None and inv.get_slot(slot) is not None:
            self.cast_controller.trigger_item_slot(slot, from_ui_click=True)

    def _on_local_item_right_click(self, slot: int) -> None:
        """本地右键点击物品格：魔兽式拿起物品（再点另一格换格、点空地丢弃、点友军交付、右键/ESC取消）。"""
        u = self._active_unit or self._hero
        if u is None or not self._is_owned_by_local_player(u):
            return
        inv = Inventory.get_readonly(u)
        if inv is not None:
            if hasattr(self, "cast_controller") and self.cast_controller.is_carrying_item:
                self.cast_controller.cancel_targeting(reason="右键取消手持物品")
                return
            st = inv.get_slot(slot)
            if st is not None:
                self.cast_controller.begin_carry_item(slot, from_ui_click=True)
                return
        cfg = self._items[slot]
        if cfg is not None and cfg.on_right_click is not None:
            cfg.on_right_click(self, slot, cfg)
