# -*- coding: utf-8 -*-
"""
game_ui/hud_portrait_info.py — HUD 3D 头像、原生拱门遮罩、中央信息卡动态提示与左上角英雄栏交互
"""
from __future__ import annotations

from typing import Any, Optional

from game_ui.war3_assets import (
    WAR3_INFOCARD_ARMOR,
    WAR3_INFOCARD_ATK,
    WAR3_INFOCARD_ATTR,
    WAR3_INFOCARD_ATTR_AGI,
    WAR3_INFOCARD_ATTR_INT,
)
from ui.u01_constants import format_big_number, px_to_war3_pos, px_to_war3_size
from ui.u07_button import Button
from ui.u14_mdx_camera import resolve_unit_portrait


class HUDPortraitInfoMixin:
    """负责 3D 头像渲染/拱门遮罩、中央信息卡动态 Tooltip 及左上角英雄栏锁屏交互。"""

    def _build_info_name_tooltip(self) -> tuple[str, str, str]:
        u = self._active_unit or self._hero
        if u is None:
            return ("|cffffcc00单位信息|r", "当前未选中单位", "")
        name = self._unit_display_name(u)
        icon, _mdl = self._get_unit_visual(u)
        is_hero = self._is_hero_unit(u)
        is_own = self._is_owned_by_local_player(u)
        side = "|cff66ff88己方单位|r" if is_own else "|cffff6666敌方/中立单位|r"
        alive = "|cff88ff88存活|r" if (u.is_alive() if callable(getattr(u, "is_alive", None)) else True) else "|cffff4444阵亡|r"
        hp_line = f"生命值: |cff00ff00{format_big_number(u.life)} / {format_big_number(max(1.0, u.max_life))}|r"
        mp_max = float(getattr(u, "max_mana", 0.0) or 0.0)
        mp_line = f"\n法力值: |cff55bbff{format_big_number(u.mana)} / {format_big_number(mp_max)}|r" if mp_max > 0.0 else ""
        ms = self._safe_attr(u, "移速", 0.0)
        ms_line = f"\n移动速度: |cffffffff{ms:.0f}|r" if ms > 0.0 else ""
        kind = "英雄" if is_hero else "普通单位"
        return (f"|cffffcc00{name}|r", f"类型: {kind} ({side}) | 状态: {alive}\n{hp_line}{mp_line}{ms_line}", icon)

    def _build_info_exp_tooltip(self) -> tuple[str, str, str]:
        u = self._active_unit or self._hero
        if u is None:
            return ("|cffffcc00英雄经验值|r", "", "")
        if callable(getattr(u, "get_level", None)):
            lv = int(u.get_level() or 1)
        else:
            lv_raw = getattr(u, "level", 1)
            lv = int(lv_raw() if callable(lv_raw) else (lv_raw or 1))
        exp_cur = float(u.get_experience() if callable(getattr(u, "get_experience", None)) else (getattr(u, "exp", 0) or 0))
        exp_max = float(u.get_max_exp(lv) if callable(getattr(u, "get_max_exp", None)) else 0)
        if exp_max <= 0.0:
            exp_max = max(200.0, float(lv) * 200.0)
        cur_in_lv = exp_cur % exp_max if exp_cur >= exp_max else exp_cur
        pct = min(100.0, max(0.0, cur_in_lv / max(1.0, exp_max) * 100.0))
        sp = self._hero_unspent_skill_points(u)
        sp_line = f"\n|cffffcc00可分配技能点: {sp}|r" if sp > 0 else ""
        body = (
            f"当前等级: |cffffcc00{lv}|r\n"
            f"经验进度: |cff88ccff{format_big_number(cur_in_lv)} / {format_big_number(exp_max)}|r ({pct:.1f}%)\n"
            f"击杀敌方单位可获得经验，升级将提升三围属性与生命/法力上限。{sp_line}"
        )
        return ("|cffffcc00英雄经验值|r", body, "")

    def _build_info_atk_tooltip(self) -> tuple[str, str, str]:
        u = self._active_unit or self._hero
        if u is None:
            return ("|cffffcc00攻击力|r", "", WAR3_INFOCARD_ATK)
        atk = self._safe_attr(u, "攻击", 0.0)
        crit_r = self._safe_attr(u, "暴击率", 0.0)
        crit_d = self._safe_attr(u, "暴击伤害", 0.0)
        is_hero = self._is_hero_unit(u)
        atk_type = "英雄攻击" if is_hero else "普通攻击"
        extra = ""
        if crit_r > 0.0:
            pct = crit_r * 100.0 if crit_r <= 1.0 else crit_r
            extra += f"\n暴击几率: |cffff8866{pct:.1f}%|r"
        if crit_d > 0.0:
            mult = crit_d * 100.0 if crit_d <= 10.0 else crit_d
            extra += f"  暴击倍率: |cffff8866{mult:.0f}%|r"
        body = (
            f"当前攻击力: |cffffffff{format_big_number(atk)}|r\n"
            f"攻击类型: |cffffcc00{atk_type}|r{extra}\n"
            f"|cffaaaaaa英雄攻击对城甲造成 50% 伤害，对其他护甲造成全额伤害。|r"
            if is_hero
            else f"当前攻击力: |cffffffff{format_big_number(atk)}|r\n"
            f"攻击类型: |cffffcc00{atk_type}|r{extra}\n"
            f"|cffaaaaaa普通攻击对中甲造成额外伤害，对城甲伤害降低。|r"
        )
        return ("|cffffcc00攻击力|r", body, WAR3_INFOCARD_ATK)

    def _build_info_armor_tooltip(self) -> tuple[str, str, str]:
        u = self._active_unit or self._hero
        if u is None:
            return ("|cffffcc00护甲|r", "", WAR3_INFOCARD_ARMOR)
        armor = self._safe_attr(u, "护甲", 0.0)
        # 魔兽争霸 III 原版护甲减伤公式: (0.06 * A) / (1 + 0.06 * |A|)
        red_pct = (0.06 * armor) / (1.0 + 0.06 * abs(armor)) * 100.0
        if armor >= 0.0:
            red_line = f"物理伤害减免: |cff66ff88{red_pct:.1f}%|r"
        else:
            red_line = f"物理伤害加深: |cffff6666+{abs(red_pct):.1f}%|r"
        ms = self._safe_attr(u, "移速", 0.0)
        ms_line = f"\n移动速度: |cffffffff{ms:.0f}|r" if ms > 0.0 else ""
        armor_type = "英雄护甲" if self._is_hero_unit(u) else "重型/中型护甲"
        body = (
            f"当前护甲: |cffffffff{armor:.1f}|r\n"
            f"护甲类型: |cffffcc00{armor_type}|r\n"
            f"{red_line}{ms_line}\n"
            f"|cffaaaaaa护甲越高，受到的物理普通攻击伤害越低。|r"
        )
        return ("|cffffcc00护甲|r", body, WAR3_INFOCARD_ARMOR)

    def _build_info_attr_tooltip(self) -> tuple[str, str, str]:
        u = self._active_unit or self._hero
        if u is None:
            return ("|cffffcc00英雄属性|r", "", WAR3_INFOCARD_ATTR)
        base_str = float(u.get_strength(True) if callable(getattr(u, "get_strength", None)) else 0)
        base_agi = float(u.get_agility(True) if callable(getattr(u, "get_agility", None)) else 0)
        base_int = float(u.get_intelligence(True) if callable(getattr(u, "get_intelligence", None)) else 0)
        str_v = self._safe_attr(u, "力量", base_str) or base_str
        agi_v = self._safe_attr(u, "敏捷", base_agi) or base_agi
        int_v = self._safe_attr(u, "智力", base_int) or base_int
        if int_v >= str_v and int_v >= agi_v:
            pri_name, pri_icon = "智力", WAR3_INFOCARD_ATTR_INT
        elif agi_v >= str_v and agi_v >= int_v:
            pri_name, pri_icon = "敏捷度", WAR3_INFOCARD_ATTR_AGI
        else:
            pri_name, pri_icon = "力量", WAR3_INFOCARD_ATTR
        body = (
            f"主属性: |cffffcc00{pri_name}|r（每点主属性 +1 攻击力）\n"
            f"|cffff8866力量: {format_big_number(str_v)}|r  每点 +25 生命上限 / +0.05 生命恢复\n"
            f"|cff66ff88敏捷度: {format_big_number(agi_v)}|r  每点 +0.3 护甲 / +2% 攻击速度\n"
            f"|cff66ccff智力: {format_big_number(int_v)}|r  每点 +15 法力上限 / +0.05 法力恢复"
        )
        return ("|cffffcc00英雄属性|r", body, pri_icon)

    def _set_single_info_visible(self, visible: bool, *, is_hero: bool = True) -> None:
        for w in (
            self.hero_name_text,
            self.atk_icon,
            self.attr_lines,
            self.armor_icon,
            self.armor_lines,
            self.hero_sub_text,
            self.name_hover_btn,
            self.atk_hover_btn,
            self.armor_hover_btn,
        ):
            if visible:
                w.show()
            else:
                w.hide()
        for w in (self.exp_bar, self.attr_icon, self.hero_stats_text, self.exp_hover_btn, self.attr_hover_btn):
            if visible and is_hero:
                w.show()
            else:
                w.hide()
        if not visible:
            for b in self.buff_slots:
                b.hide()

    def _init_native_portrait_and_arch_mask(self) -> None:
        """魔兽实机下启用原生 DzFrameGetPortrait() + SIMPLEFRAME 圆弧石雕遮罩（1:1 原版头像且圆弧无方框）"""
        from core.m01_platform import in_war3, japi, log_info, log_warn

        if not in_war3() or japi is None or not callable(getattr(japi, "DzFrameGetPortrait", None)):
            return
        try:
            pf = int(japi.DzFrameGetPortrait() or 0)
            if not pf:
                log_warn("[HUD.Portrait] DzFrameGetPortrait 返回 0，回退 Model2")
                return
            self._native_portrait_fid = pf
            self._use_native_portrait = True
            self.portrait_bg.hide()
            wx, wy = px_to_war3_pos(514.0, 866.0)
            ww, wh = px_to_war3_size(182.0, 156.0)
            if callable(getattr(japi, "DzFrameClearAllPoints", None)):
                japi.DzFrameClearAllPoints(pf)
            if callable(getattr(japi, "DzFrameSetSize", None)):
                japi.DzFrameSetSize(pf, ww, wh)
            if callable(getattr(japi, "DzFrameSetAbsolutePoint", None)):
                japi.DzFrameSetAbsolutePoint(pf, 0, wx, wy)
            if callable(getattr(japi, "DzFrameShow", None)):
                japi.DzFrameShow(pf, True)
            log_info(f"[HUD.Portrait] 已启用原生 DzFrameGetPortrait (fid={pf})")
        except Exception as exc:
            log_warn(f"[HUD.Portrait] 启用原生大头像失败，回退 Model2: {exc}")
            self._use_native_portrait = False
            return

        # 复用魔兽引擎自带的原生 ConsoleUI（CSimpleFrame）底部 4 块石雕（序号 6~9）压住原生 3D 头像方角，同时隐藏顶部 5 条（序号 1~5）
        try:
            if callable(getattr(japi, "MHUI_GetConsoleUI", None)):
                cui = int(japi.MHUI_GetConsoleUI() or 0)
                if cui:
                    if callable(getattr(japi, "DzFrameSetAllPoints", None)) and callable(getattr(japi, "DzGetGameUI", None)):
                        gui = int(japi.DzGetGameUI() or 0)
                        if gui:
                            japi.DzFrameSetAllPoints(cui, gui)
                    if callable(getattr(japi, "DzFrameShow", None)):
                        japi.DzFrameShow(cui, True)
                    if callable(getattr(japi, "MHUI_GetConsoleTexture", None)) and callable(
                        getattr(japi, "MHFrame_SetAlpha", None)
                    ):
                        for idx in (1, 2, 3, 4, 5):
                            tex = int(japi.MHUI_GetConsoleTexture(idx) or 0)
                            if tex:
                                japi.MHFrame_SetAlpha(tex, 0)
                        for idx in (6, 7, 8, 9):
                            tex = int(japi.MHUI_GetConsoleTexture(idx) or 0)
                            if tex:
                                japi.MHFrame_SetAlpha(tex, 255)
                    log_info(f"[HUD.Portrait] 已启用原生 ConsoleUI 底部圆弧石雕层 (cui={cui})")
            # 恢复 ConsoleUI 后再次将魔兽原生 Tooltip 移出屏幕，彻底杜绝双提示框重叠
            if callable(getattr(japi, "DzFrameGetTooltip", None)):
                tf = int(japi.DzFrameGetTooltip() or 0)
                if tf:
                    if callable(getattr(japi, "DzFrameClearAllPoints", None)):
                        japi.DzFrameClearAllPoints(tf)
                    if callable(getattr(japi, "DzFrameSetAbsolutePoint", None)):
                        japi.DzFrameSetAbsolutePoint(tf, 0, -2.0, -2.0)
                    if callable(getattr(japi, "DzFrameShow", None)):
                        japi.DzFrameShow(tf, False)
            # 恢复 ConsoleUI 后再次强制移出并禁用原生 12 格 CommandBar，杜绝 A/S/H/M 按钮回弹
            from ui.u03_backend import get_ui_backend

            get_ui_backend().hide_native_command_bar()
        except Exception as exc:
            print(f"[WARN] [HUD.Portrait] 恢复原生 ConsoleUI 底部石雕异常: {exc}")

    def _set_portrait_visible(self, visible: bool) -> None:
        if self._use_native_portrait and self._native_portrait_fid:
            try:
                from core.m01_platform import japi

                if japi is not None and callable(getattr(japi, "DzFrameShow", None)):
                    japi.DzFrameShow(int(self._native_portrait_fid), bool(visible))
            except Exception:
                pass
            return
        if visible:
            self.portrait_bg.show()
        else:
            self.portrait_bg.hide()

    def _apply_portrait_model(
        self,
        model_path: str,
        *,
        type_code: str = "",
        mounted: bool = False,
        owner_pid: int = 0,
        explicit_portrait: Optional[str] = None,
    ) -> None:
        if self._use_native_portrait:
            return
        custom_cam = self._unit_portrait_cameras.get(type_code)
        rp = resolve_unit_portrait(model_path, explicit_portrait)
        resolved = rp.model_path
        if not resolved:
            return
        if custom_cam is not None:
            src_cam, tgt_cam = custom_cam
            model_scale = 1.0
            anim_name = rp.animation
        else:
            src_cam, tgt_cam = rp.camera_source, rp.camera_target
            model_scale = rp.model_scale
            anim_name = rp.animation
        team_col = max(0, min(15, int(owner_pid)))
        key = (resolved, team_col)
        if key == self._current_portrait_key:
            return
        self._current_portrait_key = key
        self._current_portrait_model = resolved
        glow_tex = rf"ReplaceableTextures\TeamGlow\TeamGlow{min(11, team_col):02d}.blp"
        if getattr(self.portrait_glow, "image", None) != glow_tex:
            self.portrait_glow.set_image(glow_tex)
        self.portrait_model._scale_xyz = (model_scale, model_scale, model_scale)
        self.portrait_model.set_model(resolved, team_color=team_col)
        self.portrait_model.set_camera(src_cam, tgt_cam)
        self.portrait_model.set_animation(anim_name)

    def _sync_portrait_model(self, u: Any) -> None:
        _icon, base_model, explicit_portrait = self._get_unit_visual_ext(u)
        tc = self._unit_type_id_str(u)
        owner = getattr(u, "owner", None)
        owner_pid = int(getattr(owner, "id", 0) or 0) if owner is not None else 0
        self._apply_portrait_model(
            base_model,
            type_code=tc,
            owner_pid=owner_pid,
            explicit_portrait=explicit_portrait,
        )

    def _set_drag_select_enabled(self, enabled: bool) -> None:
        try:
            from core.m01_platform import cj, in_war3

            if in_war3() and hasattr(cj, "EnableDragSelect"):
                cj.EnableDragSelect(bool(enabled), bool(enabled))
        except Exception:
            pass

    def _on_hero_slot_down(self, idx: int) -> None:
        """按下左上角第 idx 个己方英雄头像：若正在手持物品则直接交付给该英雄，否则选中并锁屏跟随。"""
        u = self._hero_bar_units[idx] if 0 <= idx < len(self._hero_bar_units) else self._hero
        if u is None or getattr(u, "is_destroyed", False):
            return
        if hasattr(self, "cast_controller") and self.cast_controller.is_carrying_item:
            self.cast_controller.handle_carry_give_to_unit(u)
            return
        from ui.u10_tooltip import tooltip

        tooltip.hide()
        self._camera_locked_hero = True
        self._camera_locked_unit = u
        self._set_drag_select_enabled(False)
        try:
            from core.m01_platform import cj, in_war3

            if in_war3():
                self._request_sync_select_unit(u)
                if hasattr(cj, "SetCameraTargetController"):
                    cj.SetCameraTargetController(u.game_ref, 0.0, 0.0, False)
                else:
                    cj.SetCameraPosition(float(u.x), float(u.y))
        except Exception:
            pass
        self._last_sel_signature = (getattr(u, "game_ref", id(u)),)
        self.set_selected_units([u])

    def _on_hero_slot_up(self, _idx: int) -> None:
        """松开左上角英雄头像：解除锁屏（保留当前视距/镜头角度）并恢复 3D 框选"""
        if not self._camera_locked_hero:
            return
        self._camera_locked_hero = False
        locked_u = self._camera_locked_unit or self._hero
        self._camera_locked_unit = None
        self._set_drag_select_enabled(True)
        try:
            from core.m01_platform import cj, in_war3

            if in_war3():
                cx = float(cj.GetCameraTargetPositionX()) if hasattr(cj, "GetCameraTargetPositionX") else float(getattr(locked_u, "x", 0.0))
                cy = float(cj.GetCameraTargetPositionY()) if hasattr(cj, "GetCameraTargetPositionY") else float(getattr(locked_u, "y", 0.0))
                cj.SetCameraPosition(cx, cy)
        except Exception:
            pass

    def _on_hero_bar_down(self, _btn: Button) -> None:
        self._on_hero_slot_down(0)

    def _on_hero_bar_up(self, _btn: Button) -> None:
        self._on_hero_slot_up(0)

    def _focus_hero_camera(self, *, select: bool = True, duration: float = 0.05) -> None:
        """兼容接口：将本地镜头切到英雄位置"""
        u = self._hero
        if u is None or getattr(u, "is_destroyed", False):
            return
        try:
            from core.m01_platform import cj, in_war3

            if in_war3():
                if duration <= 0.0:
                    cj.SetCameraPosition(float(u.x), float(u.y))
                else:
                    cj.PanCameraToTimed(float(u.x), float(u.y), float(duration))
                if select:
                    self._request_sync_select_unit(u)
        except Exception:
            pass

    def set_hero_bar_glow(self, hero_or_idx: Any, active: bool) -> Any:
        """手动开启或关闭左上角英雄头像外围脉冲闪光（如受击告警/待分配技能点）"""
        if isinstance(hero_or_idx, int):
            u = self._hero_bar_units[hero_or_idx] if 0 <= hero_or_idx < len(self._hero_bar_units) else None
        else:
            u = hero_or_idx
        if u is not None:
            key = self._unit_key(u)
            if active:
                self._hero_bar_forced_glow[key] = True
            else:
                self._hero_bar_forced_glow.pop(key, None)
        return self

    @staticmethod
    def _hero_unspent_skill_points(u: Any) -> int:
        sp = getattr(u, "skill_points", None)
        if isinstance(sp, int) and sp > 0:
            return sp
        gref = getattr(u, "game_ref", None)
        if gref:
            try:
                from core.m01_platform import cj, in_war3

                if in_war3() and hasattr(cj, "GetHeroSkillPoints"):
                    return int(cj.GetHeroSkillPoints(gref) or 0)
            except Exception:
                pass
        return 0
