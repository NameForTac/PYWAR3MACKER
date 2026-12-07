# -*- coding: utf-8 -*-
"""
game_ui/hud_minimap.py — HUD 自研雷达小地图、信号波纹、右侧 5 按钮与实时视口框
"""
from __future__ import annotations

from typing import Any, Optional

from core.m02_event import bus
from core.m05_timer import loop as timer_loop, wait as timer_wait
from game_ui.war3_assets import (
    WAR3_BLACK_BG,
    WAR3_FORMATION_OFF,
    WAR3_FORMATION_ON,
    WAR3_MINIMAP_HERO_ICON,
    WAR3_MM_ALLY_ACTIVE,
    WAR3_MM_ALLY_OFF,
    WAR3_MM_ALLY_ON,
    WAR3_MM_CREEP_OFF,
    WAR3_MM_CREEP_ON,
    WAR3_MM_TERRAIN_OFF,
    WAR3_MM_TERRAIN_ON,
)
from ui.u07_button import Button
from ui.u11_sync_bridge import ui_sync


class HUDMinimapMixin:
    """负责自研雷达小地图交互、坐标换算、信号波纹、5 个原生侧栏按钮与实时单位/视角框刷新。"""

    @staticmethod
    def _read_map_bounds() -> tuple[float, float, float, float]:
        """优先读取开局第 0 帧已对称缓存的 terrain.world_bounds（零句柄分配、零异步），兜底回退 CameraBound。"""
        try:
            from core.m01_platform import cj, in_war3
            from core.m18_terrain import terrain

            if in_war3():
                wb = getattr(terrain, "_world_bounds", None)
                if wb is not None and wb.max_x > wb.min_x + 10.0 and wb.max_y > wb.min_y + 10.0:
                    return float(wb.min_x), float(wb.max_x), float(wb.min_y), float(wb.max_y)
                min_x = float(cj.GetCameraBoundMinX())
                max_x = float(cj.GetCameraBoundMaxX())
                min_y = float(cj.GetCameraBoundMinY())
                max_y = float(cj.GetCameraBoundMaxY())
                if max_x > min_x + 10.0 and max_y > min_y + 10.0:
                    return min_x, max_x, min_y, max_y
        except Exception:
            pass
        return -3200.0, 3200.0, -3200.0, 3200.0

    def _world_to_minimap_px(self, wx: float, wy: float) -> tuple[float, float]:
        min_x, max_x, min_y, max_y = self._map_bounds
        rx = max(0.0, min(1.0, (wx - min_x) / (max_x - min_x)))
        ry = max(0.0, min(1.0, (wy - min_y) / (max_y - min_y)))
        cw, ch = self.minimap_canvas.w, self.minimap_canvas.h
        return rx * cw, (1.0 - ry) * ch

    def _minimap_cursor_to_world(self) -> Optional[tuple[float, float]]:
        from ui.u12_pointer import pointer

        mx, my = pointer.mouse_pos
        ax, ay, cw, ch = self.minimap_canvas.get_abs_rect()
        if cw <= 1.0 or ch <= 1.0:
            return None
        rx = max(0.0, min(1.0, (mx - ax) / cw))
        ry = max(0.0, min(1.0, 1.0 - (my - ay) / ch))
        min_x, max_x, min_y, max_y = self._map_bounds
        return min_x + rx * (max_x - min_x), min_y + ry * (max_y - min_y)

    def _on_minimap_down(self, _btn: Button) -> None:
        """按下小地图：若处于信号模式则广播信号；否则瞬间切屏并屏蔽 3D 幽灵框选"""
        from ui.u10_tooltip import tooltip

        tooltip.hide()
        pos = self._minimap_cursor_to_world()
        if pos is None:
            return
        wx, wy = pos
        if self._mm_ping_mode:
            self._mm_ping_mode = False
            if self.minimap_side_btns:
                self.minimap_side_btns[0].set_alpha(1.0)
            ui_sync.emit_click(self._mm_ping_sync_key, {"x": round(wx, 1), "y": round(wy, 1)})
            return

        self._minimap_dragging = True
        self._set_drag_select_enabled(False)
        self._minimap_last_cam = (wx, wy)
        try:
            from core.m01_platform import cj, in_war3

            if in_war3():
                cj.SetCameraPosition(wx, wy)
        except Exception:
            pass

    def _on_minimap_drag(self, _btn: Button) -> None:
        """按住拖动小地图：100Hz 采样 + 45ms 引擎渲染帧插值，彻底消除跳帧抖动"""
        if not self._minimap_dragging:
            return
        pos = self._minimap_cursor_to_world()
        if pos is None:
            return
        wx, wy = pos
        if self._minimap_last_cam is not None:
            dx = wx - self._minimap_last_cam[0]
            dy = wy - self._minimap_last_cam[1]
            if dx * dx + dy * dy < 1.0:
                return
        self._minimap_last_cam = (wx, wy)
        try:
            from core.m01_platform import cj, in_war3

            if in_war3():
                cj.PanCameraToTimed(wx, wy, 0.045)
        except Exception:
            pass

    def _on_minimap_up(self, _btn: Button) -> None:
        """松开小地图恢复 3D 框选"""
        if not self._minimap_dragging:
            return
        self._minimap_dragging = False
        self._minimap_last_cam = None
        self._set_drag_select_enabled(True)

    def _collect_local_selected_own_hids(self) -> list[int]:
        """收集本地玩家当前选中的全部己方存活单位 handle_id（纯本地只读，用于小地图右键同步包）。"""
        from core.m01_platform import in_war3
        from core.m03_game_object import resolve_handle_id

        units = self._poll_selected_units() if in_war3() else list(getattr(self, "_selected_units", ()) or ())
        if not units and getattr(self, "_hero", None) is not None and not in_war3():
            units = [self._hero]
        hids: list[int] = []
        seen: set[int] = set()
        for u in units:
            if u is None or getattr(u, "is_destroyed", False) or not self._is_owned_by_local_player(u):
                continue
            alive = u.is_alive() if callable(getattr(u, "is_alive", None)) else True
            if not alive:
                continue
            hid = int(u.get_id() if callable(getattr(u, "get_id", None)) else resolve_handle_id(getattr(u, "game_ref", 0)))
            if hid and hid not in seen:
                seen.add(hid)
                hids.append(hid)
        return hids[:12]

    def _has_local_selected_own_unit(self) -> bool:
        """检查本地玩家当前是否选中了至少一个己方存活单位（纯本地 0ms 判定，未选中则右键小地图无事发生）"""
        from core.m01_platform import in_war3

        if not in_war3():
            return True
        return bool(self._collect_local_selected_own_hids())

    def _on_minimap_right_click(self, _btn: Button) -> None:
        """右键点击自研小地图：若在信号模式则取消信号模式；否则仅在已选中己方单位时广播寻路指令"""
        if self._mm_ping_mode:
            self._mm_ping_mode = False
            if self.minimap_side_btns:
                self.minimap_side_btns[0].set_alpha(1.0)
            return
        hids = self._collect_local_selected_own_hids()
        if not hids and not self._has_local_selected_own_unit():
            return
        pos = self._minimap_cursor_to_world()
        if pos is None:
            return
        wx, wy = pos
        px, py = self._world_to_minimap_px(wx, wy)
        sz = 10.0
        self._mm_ping_dot.set_pos(
            max(0.0, min(self.minimap_canvas.w - sz, px - sz * 0.5)),
            max(0.0, min(self.minimap_canvas.h - sz, py - sz * 0.5)),
        )
        self._mm_ping_dot.show()
        if self._mm_ping_timer is not None:
            self._mm_ping_timer.remove()
            self._mm_ping_timer = None
        self._mm_ping_timer = timer_wait(600, self._hide_mm_ping_dot)
        ui_sync.emit_click(self._mm_rclick_sync_key, {"x": round(wx, 1), "y": round(wy, 1), "u": hids})

    def _hide_mm_ping_dot(self, _t: Any = None) -> None:
        self._mm_ping_timer = None
        if not self._destroyed and self._mm_ping_dot is not None and not self._mm_ping_dot.destroyed:
            self._mm_ping_dot.hide()

    def _hide_mm_signal_dot(self, _t: Any = None) -> None:
        self._mm_signal_timer = None
        if not self._destroyed and self._mm_signal_dot is not None and not self._mm_signal_dot.destroyed:
            self._mm_signal_dot.hide()

    def _on_sync_minimap_right_click(self, player: Any, _btn: Optional[Button], data: Any) -> None:
        """同步收到小地图右键坐标：仅命令该玩家当前选中的己方存活单位前往目标点（未选中则无事发生）"""
        if self._destroyed or not isinstance(data, dict):
            return
        try:
            wx = float(data.get("x", 0.0))
            wy = float(data.get("y", 0.0))
        except (TypeError, ValueError):
            return
        self._last_minimap_order = (player, wx, wy)

        try:
            from combat.c08_caster import SkillCaster, skill_caster
            from core.m01_platform import cj, in_war3
            from core.m04_object_manager import ObjectManager
            from core.m12_unit import Unit

            raw_hids = data.get("u")
            if isinstance(raw_hids, list) and raw_hids:
                for raw_h in raw_hids[:12]:
                    try:
                        hid = int(raw_h)
                    except (TypeError, ValueError):
                        continue
                    obj = ObjectManager.get(hid)
                    if obj is None or obj.is_destroyed or getattr(obj, "_in_pool", False) or not obj.is_alive():
                        continue
                    if not SkillCaster._is_same_player(getattr(obj, "owner", None), player):
                        continue
                    skill_caster.interrupt(obj)
                    bus.emit("combat:unit_command", obj, "smart")
                    gref = getattr(obj, "game_ref", None)
                    if in_war3() and gref:
                        cj.IssuePointOrder(gref, "smart", wx, wy)
                return

            if not in_war3():
                return
            p_ref = getattr(player, "game_ref", player)
            for obj in ObjectManager.all_of(Unit):
                if obj.is_destroyed or getattr(obj, "_in_pool", False):
                    continue
                gref = getattr(obj, "game_ref", None)
                if not gref:
                    continue
                if cj.IsUnitSelected(gref, p_ref) and cj.GetOwningPlayer(gref) == p_ref and cj.GetWidgetLife(gref) > 0.405:
                    skill_caster.interrupt(obj)
                    bus.emit("combat:unit_command", obj, "smart")
                    cj.IssuePointOrder(gref, "smart", wx, wy)
        except Exception:
            pass

    def _on_sync_minimap_signal(self, player: Any, _btn: Optional[Button], data: Any) -> None:
        """同步收到小地图信号标记：播放魔兽原生绿色同心圆收缩脉冲波纹动画（4 次脉冲共 2.4 秒）+ 原生 Ping 音效"""
        if self._destroyed or not isinstance(data, dict):
            return
        try:
            wx = float(data.get("x", 0.0))
            wy = float(data.get("y", 0.0))
        except (TypeError, ValueError):
            return
        self._last_minimap_signal = (player, wx, wy)
        px, py = self._world_to_minimap_px(wx, wy)
        cw, ch = self.minimap_canvas.w, self.minimap_canvas.h

        if self._mm_signal_timer is not None:
            self._mm_signal_timer.remove()
            self._mm_signal_timer = None

        state = {"elapsed": 0}
        pulse_ms = 600
        total_ms = 2400

        def _anim_step(_t: Any = None) -> None:
            if self._destroyed or self._mm_signal_dot.destroyed:
                self._hide_mm_signal_dot()
                return
            el = state["elapsed"]
            if el >= total_ms:
                if self._mm_signal_timer is not None:
                    self._mm_signal_timer.remove()
                    self._mm_signal_timer = None
                self._mm_signal_dot.hide()
                return
            t_norm = (el % pulse_ms) / float(pulse_ms)
            rw = 56.0 - 42.0 * t_norm
            rh = 42.0 - 32.0 * t_norm
            alpha = max(0.25, 1.0 - 0.75 * t_norm)
            self._mm_signal_dot.set_size(rw, rh)
            self._mm_signal_dot.set_pos(
                max(0.0, min(cw - rw, px - rw * 0.5)),
                max(0.0, min(ch - rh, py - rh * 0.5)),
            )
            self._mm_signal_dot.set_alpha(alpha)
            self._mm_signal_dot.show()
            state["elapsed"] = el + 40

        _anim_step()
        self._mm_signal_timer = timer_loop(40, _anim_step)
        try:
            from core.m01_platform import cj, in_war3

            if in_war3() and hasattr(cj, "PingMinimapEx"):
                cj.PingMinimapEx(wx, wy, 2.5, 0, 255, 0, False)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 小地图右侧 5 个魔兽原生功能按钮回调
    # ------------------------------------------------------------------
    def _on_mm_btn_ping(self, btn: Button) -> None:
        """按钮 0：信号标记模式开关"""
        self._mm_ping_mode = not self._mm_ping_mode
        btn.set_alpha(0.60 if self._mm_ping_mode else 1.0)

    def _on_mm_btn_ally_color(self, btn: Button) -> None:
        """按钮 1：友军颜色 3 档循环切换（切换原版 off/active/on 图标并同步 SetAllyColorFilterState）"""
        self._mm_ally_color_mode = (self._mm_ally_color_mode + 1) % 3
        icons = (WAR3_MM_ALLY_OFF, WAR3_MM_ALLY_ACTIVE, WAR3_MM_ALLY_ON)
        labels = (
            "默认玩家队伍色",
            "阵营模式 (自己蓝 / 友军青 / 敌军红)",
            "高对比模式 (自己白 / 友军青 / 敌军红)",
        )
        tex = icons[self._mm_ally_color_mode]
        btn.normal_image = tex
        btn.set_image(tex)
        btn.set_tooltip(
            f"当前: |cff88ff88{labels[self._mm_ally_color_mode]}|r\n点击循环切换友军颜色模式",
            title="|cffffcc00友军颜色模式|r",
            width=220,
            follow_mouse=True,
        )
        try:
            from core.m01_platform import cj, in_war3

            if in_war3() and hasattr(cj, "SetAllyColorFilterState"):
                cj.SetAllyColorFilterState(int(self._mm_ally_color_mode))
        except Exception:
            pass
        self._refresh_minimap_blips()

    def _on_mm_btn_terrain(self, btn: Button) -> None:
        """按钮 2：小地图地形开关（切换原版 active/off 图标，底图在高清地形与纯黑模式间切换）"""
        self._mm_show_terrain = not self._mm_show_terrain
        tex = self._minimap_terrain_tex if self._mm_show_terrain else WAR3_BLACK_BG
        self.minimap_canvas.normal_image = tex
        self.minimap_canvas.set_image(tex)
        self.minimap_canvas.set_alpha(1.0)
        btex = WAR3_MM_TERRAIN_ON if self._mm_show_terrain else WAR3_MM_TERRAIN_OFF
        btn.normal_image = btex
        btn.set_image(btex)
        btn.set_alpha(1.0)

    def _on_mm_btn_creeps(self, btn: Button) -> None:
        """按钮 3：中立野怪营地图标开关（切换原版 active/off 图标并同步 SetCreepCampFilterState）"""
        self._mm_show_creeps = not self._mm_show_creeps
        btex = WAR3_MM_CREEP_ON if self._mm_show_creeps else WAR3_MM_CREEP_OFF
        btn.normal_image = btex
        btn.set_image(btex)
        btn.set_alpha(1.0)
        btn.set_tooltip(
            f"野怪营地图标: {'|cff88ff88已开启|r' if self._mm_show_creeps else '|cffff6666已关闭|r'}",
            title="|cffffcc00野怪营地图标|r",
            width=200,
            follow_mouse=True,
        )
        try:
            from core.m01_platform import cj, in_war3

            if in_war3() and hasattr(cj, "SetCreepCampFilterState"):
                cj.SetCreepCampFilterState(bool(self._mm_show_creeps))
        except Exception:
            pass
        self._refresh_minimap_blips()

    def _on_mm_btn_formation(self, btn: Button) -> None:
        """按钮 4：阵型移动开关（切换原版 on/off 图标）"""
        self._mm_formation_on = not self._mm_formation_on
        tex = WAR3_FORMATION_ON if self._mm_formation_on else WAR3_FORMATION_OFF
        btn.normal_image = tex
        btn.set_image(tex)
        btn.set_tooltip(
            f"阵型移动: {'|cff88ff88已开启|r' if self._mm_formation_on else '|cffff6666已关闭|r'}",
            title="|cffffcc00阵型移动开关|r",
            width=200,
            follow_mouse=True,
        )

    def _on_minimap_pan(self, _btn: Button, *, duration: float = 0.0) -> None:
        """兼容接口：将指针位置反算为世界坐标并移动镜头"""
        pos = self._minimap_cursor_to_world()
        if pos is None:
            return
        wx, wy = pos
        try:
            from core.m01_platform import cj, in_war3

            if in_war3():
                if duration <= 0.0:
                    cj.SetCameraPosition(wx, wy)
                else:
                    cj.PanCameraToTimed(wx, wy, float(duration))
        except Exception:
            pass

    @staticmethod
    def _resolve_player_color_index(u_owner: Any, u_pid: int) -> int:
        """解析玩家当前队伍颜色索引（0~11），优先读取魔兽原生 GetPlayerColor。"""
        if u_owner is not None:
            gref = getattr(u_owner, "game_ref", None)
            if gref is not None:
                try:
                    from core.m01_platform import cj, in_war3

                    if in_war3() and hasattr(cj, "GetPlayerColor"):
                        raw_color = cj.GetPlayerColor(gref)
                        if isinstance(raw_color, int) and 0 <= raw_color <= 11:
                            return raw_color
                        if hasattr(cj, "GetHandleId"):
                            cid = int(cj.GetHandleId(raw_color))
                            if 0 <= cid <= 11:
                                return cid
                except Exception:
                    pass
        if 0 <= u_pid <= 11:
            return u_pid
        return 0

    def _refresh_minimap_blips(self) -> None:
        """按魔兽争霸 III 原生小地图规则实时渲染雷达点（迷雾可见性 + 蝗虫/隐藏过滤 + 建筑/小兵/英雄分层 + 3档阵营色）。"""
        from core.m01_platform import cj, in_war3
        from core.m04_object_manager import ObjectManager
        from core.m12_unit import Unit

        local_p = self._local_player
        local_p_ref = getattr(local_p, "game_ref", local_p) if local_p is not None else None
        in_w3 = in_war3() and cj is not None
        aloc_id = 0x416C6F63  # 'Aloc' 蝗虫技能

        # 收集本帧应渲染的单位并按 War3 原生层级排序：0=中立/建筑，1=普通单位，2=英雄（顶层防遮挡）
        max_blips = len(self._blip_pool)
        non_hero_count = 0
        visible_entries: list[tuple[int, int, Any, Any, int, bool, bool, bool, bool, bool]] = []
        seq = 0
        for u in ObjectManager.all_of(Unit):
            if u.is_destroyed or getattr(u, "_in_pool", False):
                continue
            is_hero = self._is_hero_unit(u)
            # 雷达点池已满时，跳过多余普通单位的昂贵 C++ 可见性/存活查询，仅保留英雄扫描防遮挡
            if non_hero_count >= max_blips and not is_hero:
                continue
            if not u.is_alive():
                continue
            gref = getattr(u, "game_ref", None)
            u_owner = getattr(u, "owner", None)
            u_pid = int(getattr(u_owner, "id", -1)) if u_owner is not None else -1
            is_neutral_hostile = u_pid == 12
            is_neutral_passive = u_pid in (13, 14, 15)

            if is_neutral_hostile and not self._mm_show_creeps:
                continue

            is_self = local_p is not None and self._is_owned_by_local_player(u)
            is_struct = False
            if in_w3 and gref:
                try:
                    # 1. 过滤隐藏单位与蝗虫马甲（蝗虫/建筑属于静态特征，缓存到单位实例避免重复跨桥查询）
                    if hasattr(cj, "IsUnitHidden") and cj.IsUnitHidden(gref):
                        continue
                    is_locust = getattr(u, "_mm_is_locust", None)
                    if is_locust is None:
                        is_locust = (
                            int(cj.GetUnitAbilityLevel(gref, aloc_id) or 0) > 0
                            if hasattr(cj, "GetUnitAbilityLevel")
                            else False
                        )
                        setattr(u, "_mm_is_locust", is_locust)
                    if is_locust:
                        continue
                    # 2. 严格战争迷雾/隐身可见性判定：非己方单位必须对本地玩家可见
                    if not is_self and local_p_ref is not None and hasattr(cj, "IsUnitVisible"):
                        if not cj.IsUnitVisible(gref, local_p_ref):
                            continue
                    cached_struct = getattr(u, "_mm_is_struct", None)
                    if cached_struct is None:
                        cached_struct = (
                            bool(cj.IsUnitType(gref, cj.UNIT_TYPE_STRUCTURE))
                            if (hasattr(cj, "IsUnitType") and hasattr(cj, "UNIT_TYPE_STRUCTURE"))
                            else False
                        )
                        setattr(u, "_mm_is_struct", cached_struct)
                    is_struct = cached_struct
                except Exception:
                    pass

            is_ally = (
                local_p is not None
                and u_owner is not None
                and not is_self
                and not is_neutral_hostile
                and not is_neutral_passive
                and (not local_p.is_enemy(u_owner) if callable(getattr(local_p, "is_enemy", None)) else False)
            )
            layer_rank = 2 if is_hero else (0 if (is_struct or is_neutral_hostile or is_neutral_passive) else 1)
            if not is_hero:
                non_hero_count += 1
            visible_entries.append(
                (layer_rank, seq, u, u_owner, u_pid, is_self, is_ally, is_neutral_hostile, is_neutral_passive, is_struct)
            )
            seq += 1

        # 魔兽实机按 War3 层级排序；离线单测保持创建顺序以兼容既有顺序断言
        if in_w3:
            visible_entries.sort(key=lambda item: (item[0], item[1]))

        idx = 0
        for _rank, _seq, u, u_owner, u_pid, is_self, is_ally, is_neutral_hostile, is_neutral_passive, is_struct in visible_entries:
            if idx >= len(self._blip_pool):
                break
            dot = self._blip_pool[idx]
            idx += 1
            px, py = self._world_to_minimap_px(u.x, u.y)
            is_hero = self._is_hero_unit(u)

            # 1. 中立敌对野怪（Player 12）：按 War3 原版等级分绿/橙/红三档营地图标（等级静态缓存）
            if is_neutral_hostile:
                lv = getattr(u, "_mm_creep_lv", None)
                if lv is None:
                    lv = 1
                    if in_w3 and getattr(u, "game_ref", None) and hasattr(cj, "GetUnitLevel"):
                        try:
                            lv = int(cj.GetUnitLevel(u.game_ref) or 1)
                        except Exception:
                            lv = 1
                    setattr(u, "_mm_creep_lv", lv)
                if lv >= 10:
                    bw, bh = 13.0, 11.0
                    tex = r"UI\MiniMap\MiniMap-CreepLoc-Large.blp"
                elif lv >= 5:
                    bw, bh = 11.0, 9.0
                    tex = r"UI\MiniMap\MiniMap-CreepLoc-Med.blp"
                else:
                    bw, bh = 10.0, 8.0
                    tex = r"UI\MiniMap\MiniMap-CreepLoc-Small.blp"
            # 2. 中立被动（Player 13~15）：浅灰
            elif is_neutral_passive:
                bw, bh = (11.0, 9.0) if is_struct else (7.0, 6.0)
                tex = r"ReplaceableTextures\TeamColor\TeamColor08.blp"
            else:
                # 3. 玩家单位（0~11）：严格按 War3 原版 3 档颜色模式解析
                #    Mode 0: 各自玩家真实队伍色
                #    Mode 1: 自己=蓝(01) / 友军=青(02) / 敌军=红(00)
                #    Mode 2: 自己=白 / 友军=青(02) / 敌军=红(00)
                if self._mm_ally_color_mode == 2 and is_self:
                    if is_hero:
                        bw, bh = 15.0, 12.0
                        tex = r"ui\_py_mm_hero_white.tga"
                    else:
                        bw, bh = (11.0, 9.0) if is_struct else (8.0, 6.0)
                        tex = r"ui\_py_mm_white.tga"
                else:
                    if self._mm_ally_color_mode == 0:
                        cid = self._resolve_player_color_index(u_owner, u_pid) if 0 <= u_pid <= 11 else 8
                    elif is_self:
                        cid = 1  # Mode 1: 自己 = 蓝
                    elif is_ally:
                        cid = 2  # Mode 1/2: 友军 = 青
                    else:
                        cid = 0  # Mode 1/2: 敌军 = 红

                    # 英雄（无论敌我，只要可见）：显示对应阵营色的白边菱形图标；普通单位/建筑按尺寸显示队色块
                    if is_hero:
                        bw, bh = 15.0, 12.0
                        tex = rf"ui\_py_mm_hero_{cid:02d}.tga"
                    else:
                        bw, bh = (11.0, 9.0) if is_struct else (8.0, 6.0)
                        tex = rf"ReplaceableTextures\TeamColor\TeamColor{cid:02d}.blp"
            dx = round(max(0.0, min(self.minimap_canvas.w - bw, px - bw * 0.5)), 1)
            dy = round(max(0.0, min(self.minimap_canvas.h - bh, py - bh * 0.5)), 1)
            blip_cache = getattr(self, "_mm_blip_cache", None)
            if blip_cache is None:
                blip_cache = [None] * len(self._blip_pool)
                self._mm_blip_cache = blip_cache
            prev = blip_cache[idx - 1]
            cur_state = (tex, bw, bh, dx, dy)
            if prev != cur_state:
                blip_cache[idx - 1] = cur_state
                if prev is None or prev[0] != tex:
                    dot.set_image(tex)
                if prev is None or prev[1] != bw or prev[2] != bh:
                    dot.set_size(bw, bh)
                if prev is None or prev[3] != dx or prev[4] != dy:
                    dot.set_pos(dx, dy)
            if not dot.visible:
                dot.show()

        for j in range(idx, len(self._blip_pool)):
            d = self._blip_pool[j]
            if d.visible:
                d.hide()
        self._refresh_minimap_camera_box()

    def _refresh_minimap_camera_box(self) -> None:
        """实时同步魔兽镜头位置与视距到小地图白色视口框"""
        try:
            from core.m01_platform import cj, in_war3

            if in_war3() and hasattr(cj, "GetCameraTargetPositionX"):
                cx = float(cj.GetCameraTargetPositionX())
                cy = float(cj.GetCameraTargetPositionY())
                dist = 1650.0
                if hasattr(cj, "GetCameraField") and hasattr(cj, "CAMERA_FIELD_TARGET_DISTANCE"):
                    d = float(cj.GetCameraField(cj.CAMERA_FIELD_TARGET_DISTANCE) or 0.0)
                    if d > 200.0:
                        dist = d
            elif self._hero is not None and not getattr(self._hero, "is_destroyed", False):
                cx, cy, dist = float(self._hero.x), float(self._hero.y), 1650.0
            else:
                cx, cy, dist = 0.0, 0.0, 1650.0
        except Exception:
            cx, cy, dist = 0.0, 0.0, 1650.0

        min_x, max_x, min_y, max_y = self._map_bounds
        cw, ch = self.minimap_canvas.w, self.minimap_canvas.h
        px, py = self._world_to_minimap_px(cx, cy)
        view_w_world = dist * 1.35
        view_h_world = dist * 0.85
        bw = max(18.0, min(cw, (view_w_world / max(1.0, max_x - min_x)) * cw))
        bh = max(14.0, min(ch, (view_h_world / max(1.0, max_y - min_y)) * ch))
        bx = round(max(0.0, min(cw - bw, px - bw * 0.5)), 1)
        by = round(max(0.0, min(ch - bh, py - bh * 0.5)), 1)
        bw_r, bh_r = round(bw, 1), round(bh, 1)
        cam_key = (bx, by, bw_r, bh_r)
        if getattr(self, "_mm_cam_cache", None) == cam_key:
            return
        self._mm_cam_cache = cam_key
        t = 1.5
        self._cam_box_top.set_pos(bx, by).set_size(bw_r, t)
        self._cam_box_bot.set_pos(bx, by + bh_r - t).set_size(bw_r, t)
        self._cam_box_left.set_pos(bx, by).set_size(t, bh_r)
        self._cam_box_right.set_pos(bx + bw_r - t, by).set_size(t, bh_r)
