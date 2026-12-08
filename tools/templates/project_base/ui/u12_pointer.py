# -*- coding: utf-8 -*-
"""
u12_pointer.py — 全局指针路由、窗口缩放自适应与 Z-Order 命中/穿透引擎

核心思想（借鉴 NZ Lua `base/detail/game.lua` 并针对 1.27a 零崩图优化）：
1. 不再为每个按钮注册魔兽底层 C++ Frame 回调（彻底消除野指针闪退与 FDF/热区失效问题）。
2. 全局仅通过单一 20ms 定时器轮询：
   - 鼠标当前位置（自动适配窗口大小与宽屏缩放，统一换算至 1920×1080 虚拟像素坐标）；
   - 鼠标左键 (`VK_LBUTTON=0x01`) / 右键 (`VK_RBUTTON=0x02`) 的按下/抬起边沿。
3. 按控件层级 (`level` 降序 + 创建次序降序) 从顶层向下执行纯 Python 矩形命中测试：
   - `interactive=True` 的控件（如 Button、带 Tooltip 的控件）接收 `enter / leave / down / up / click / right_click`；
   - `block_pointer=True` 的控件（如模态弹窗遮罩）会阻断事件继续向下层穿透；
   - 普通装饰 Panel / Text 默认穿透，永不误挡按钮！
"""
from __future__ import annotations

import time
from typing import Any, List, Optional, Tuple, TYPE_CHECKING

from core.m01_platform import in_war3, log_error
from core.m05_timer import FrameTimer, loop as timer_loop
from core.m21_diagnostics import profiler
from tools.mouse_events import mouse_events
from tools.win32_input import VK_LBUTTON, VK_RBUTTON
from ui.u01_constants import (
    DESIGN_HEIGHT,
    DESIGN_WIDTH,
    FrameEvent,
    war3_to_px_pos,
)
from ui.u03_backend import get_ui_backend

if TYPE_CHECKING:
    from ui.u04_widget import Widget


class PointerManager:
    """全局指针与 Z-Order 命中/穿透管理器"""

    def __init__(self) -> None:
        self._running: bool = False
        self._timer: Optional[FrameTimer] = None
        self._mouse_px: Tuple[float, float] = (0.0, 0.0)
        self._left_down: bool = False
        self._right_down: bool = False
        self._hovered: Optional["Widget"] = None
        self._pressed_left: Optional["Widget"] = None
        self._pressed_right: Optional["Widget"] = None
        self._followers: List["Widget"] = []
        self._hovered_unit_ref: Any = None
        self._unit_tooltip_enabled: bool = True
        self._unit_tooltip_formatter: Optional[Any] = None
        self._world_hover_resolver: Optional[Any] = None
        self._unit_hover_tick: int = 0
        self._idle_hit_tick: int = 0
        self._last_on_ui: bool = False
        self._sorted_hit_widgets: List["Widget"] = []
        self._hit_cache_key: Tuple[int, int] = (-1, -1)

    @property
    def mouse_pos(self) -> Tuple[float, float]:
        return self._mouse_px

    @property
    def hovered_widget(self) -> Optional["Widget"]:
        return self._hovered

    def start(self, interval_ms: int = 16) -> None:
        """启动全局指针轮询（默认 16ms/60Hz 与魔兽渲染帧同步；离线测试可直接调用 move_to/click_at）"""
        if self._running:
            return
        self._running = True
        if in_war3():
            self._timer = timer_loop(max(8, int(interval_ms)), self._poll_war3)

    def stop(self) -> None:
        self._running = False
        if self._timer is not None:
            self._timer.remove()
            self._timer = None
        self._hovered = None
        self._pressed_left = None
        self._pressed_right = None
        self._followers.clear()
        self._left_down = False
        self._right_down = False

    def reset(self) -> None:
        self.stop()
        self._mouse_px = (0.0, 0.0)

    # ------------------------------------------------------------------
    # 坐标获取（自动处理魔兽窗口缩放与宽屏比例）
    # ------------------------------------------------------------------
    def _read_war3_mouse_px(self) -> Tuple[float, float]:
        backend = get_ui_backend()
        # 1. 优先用后端已归一化的窗口相对坐标（0~1 映射到 1920x1080，完美适配任意窗口缩放）
        norm = backend.get_cursor_pos_px()
        if norm is not None:
            return norm
        # 2. 兜底使用 War3 0.8x0.6 屏幕坐标换算
        wx, wy = backend.get_cursor_pos_war3()
        return war3_to_px_pos(wx, wy)

    def set_unit_tooltip_enabled(self, enabled: bool) -> None:
        self._unit_tooltip_enabled = bool(enabled)
        if not enabled and self._hovered_unit_ref is not None:
            self._clear_unit_hover()

    def set_unit_tooltip_formatter(self, formatter: Any) -> None:
        """自定义世界单位悬停提示格式化函数: fn(unit) -> (title, body_text)"""
        self._unit_tooltip_formatter = formatter

    def set_world_hover_resolver(self, resolver: Any) -> None:
        """注册大世界非单位对象（如地面掉落物）的只读悬停解析器: fn(wx, wy) -> (owner_key, title, body) | None"""
        self._world_hover_resolver = resolver

    def _clear_unit_hover(self) -> None:
        if self._hovered_unit_ref is not None:
            from ui.u10_tooltip import tooltip

            tooltip.hide_if_owner(self._hovered_unit_ref)
            self._hovered_unit_ref = None

    def _poll_world_unit_hover(self) -> None:
        if not self._unit_tooltip_enabled:
            return
        if self._hovered is not None:
            self._clear_unit_hover()
            return
        backend = get_ui_backend()
        uref = backend.get_cursor_unit()
        if not uref:
            if self._world_hover_resolver is not None:
                try:
                    wx, wy = backend.get_mouse_world_pos()
                    resolved = self._world_hover_resolver(float(wx), float(wy))
                except Exception:
                    resolved = None
                if resolved is not None:
                    from ui.u10_tooltip import tooltip

                    owner_key, title, body = resolved
                    if self._hovered_unit_ref != owner_key:
                        self._clear_unit_hover()
                        self._hovered_unit_ref = owner_key
                        backend.hide_native_unit_tip()
                        tooltip.show_custom(owner_key, title=title, text=body, width=280)
                    else:
                        backend.hide_native_unit_tip()
                        tooltip.update_text(body, title=title)
                    return
            self._clear_unit_hover()
            return

        from core.m03_game_object import resolve_handle_id
        from core.m04_object_manager import ObjectManager
        from core.m10_player import Player
        from ui.u01_constants import format_big_number
        from ui.u10_tooltip import tooltip

        # 严格零异步：本地鼠标悬停绝不调用 ObjectManager.get_or_create 污染全局同步单位表！
        hid = resolve_handle_id(uref)
        u = ObjectManager.get(hid) if hid else None
        if u is None or getattr(u, "is_destroyed", False):
            self._clear_unit_hover()
            return

        if self._unit_tooltip_formatter is not None:
            title, body = self._unit_tooltip_formatter(u)
        else:
            name = (
                getattr(u, "proper_name", None)
                or (u.get_proper_name() if callable(getattr(u, "get_proper_name", None)) else None)
                or getattr(u, "name", None)
            )
            if not name:
                gref = getattr(u, "game_ref", None) or uref
                if gref:
                    try:
                        from core.m01_platform import cj, in_war3

                        if in_war3():
                            if hasattr(cj, "GetHeroProperName"):
                                pname = cj.GetHeroProperName(gref)
                                if pname:
                                    name = str(pname)
                            if not name and hasattr(cj, "GetUnitName"):
                                uname = cj.GetUnitName(gref)
                                if uname:
                                    name = str(uname)
                    except Exception:
                        pass
            name = str(name) if name else "单位"
            is_enemy = False
            try:
                is_enemy = Player.local().is_enemy(u.owner)
            except Exception:
                pass
            color_tag = "|cffff5555" if is_enemy else "|cff66ff99"
            title = f"{color_tag}{name}|r"
            if callable(getattr(u, "get_readonly", None)):
                atk = u.get_readonly("攻击")
                armor = u.get_readonly("护甲")
                hp_v = u.get_readonly("生命")
                hp_m = max(1.0, u.get_readonly("生命上限"))
                mp_v = u.get_readonly("魔法")
                mp_m = float(u.get_readonly("魔法上限") or 0.0)
            else:
                atk = u.get("攻击") if callable(getattr(u, "get", None)) else 0.0
                armor = u.get("护甲") if callable(getattr(u, "get", None)) else 0.0
                hp_v = u.life
                hp_m = max(1.0, u.max_life)
                mp_v = u.mana
                mp_m = float(getattr(u, "max_mana", 0.0) or 0.0)
            lines = [f"生命: {format_big_number(hp_v)} / {format_big_number(hp_m)}"]
            if mp_m > 0.0:
                lines.append(f"法力: {format_big_number(mp_v)} / {format_big_number(mp_m)}")
            lines.append(f"攻击: {format_big_number(atk)}   护甲: {armor:.1f}")
            body = "\n".join(lines)

        if self._hovered_unit_ref != uref:
            self._clear_unit_hover()
            self._hovered_unit_ref = uref
            backend.hide_native_unit_tip()
            tooltip.show_custom(uref, title=title, text=body, width=260)
        else:
            backend.hide_native_unit_tip()
            tooltip.update_text(body, title=title)

    def _handle_window_inactive(self) -> None:
        """魔兽窗口最小化或失去焦点时，立即清理悬停/按压态且不触发 click，并通知 Tools 组 mouse_events。"""
        if self._pressed_left is not None and not self._pressed_left.destroyed:
            self._pressed_left._emit_pointer_event(FrameEvent.MOUSE_UP)
        self._left_down = False
        self._right_down = False
        self._pressed_left = None
        self._pressed_right = None
        if self._hovered is not None:
            old = self._hovered
            self._hovered = None
            if not old.destroyed:
                old._emit_pointer_event(FrameEvent.MOUSE_LEAVE)
        self._clear_unit_hover()
        mouse_events.emit("window_inactive", x=self._mouse_px[0], y=self._mouse_px[1], target=None, on_ui=False)

    def _poll_war3(self, _t: Optional[FrameTimer] = None) -> None:
        _prof_t0 = time.perf_counter() if profiler.enabled else 0.0
        try:
            backend = get_ui_backend()
            # 1. 先通过 Windows API 校验魔兽是否处于前台且未最小化
            if not backend.is_window_active():
                self._handle_window_inactive()
                return

            # 2. 读取光标坐标；纯 ImGui 模式下短路旧版 DzFrame Z-Order 命中遍历，零多余开销
            px, py = self._read_war3_mouse_px()
            from ui.u14_imgui_bridge import imgui_overlay as _ig

            if _ig.is_loaded:
                self._mouse_px = (px, py)
            else:
                self.update_pointer(px, py, allow_idle_skip=True)

            # 拖拽/长按期间跳过世界单位悬停查询，常规状态每 3 帧（30ms）查询一次降低开销
            if not self._left_down and not self._right_down:
                self._unit_hover_tick += 1
                if self._unit_hover_tick >= 3:
                    self._unit_hover_tick = 0
                    self._poll_world_unit_hover()

            # 3. 通过 Windows GetAsyncKeyState 读取鼠标左/右键边沿并按 Z-Order 派发
            cur_left = backend.is_key_down(VK_LBUTTON)
            cur_right = backend.is_key_down(VK_RBUTTON)

            # 若 ImGui 正在接管鼠标焦点（如选英雄大厅/锻造商店/天赋三选一），让渡事件避免双系统抢鼠标
            from ui.u14_imgui_bridge import imgui_overlay as _ig

            if _ig.wants_mouse:
                self._left_down = cur_left
                self._right_down = cur_right
                self._clear_unit_hover()
                return

            if cur_left and not self._left_down:
                self.press_left()
            elif not cur_left and self._left_down:
                self.release_left()

            if cur_right and not self._right_down:
                self.press_right()
            elif not cur_right and self._right_down:
                self.release_right()
        except Exception as exc:
            log_error(f"[UI.Pointer] 指针轮询异常: {exc}")
        finally:
            if _prof_t0:
                profiler.record("ui.pointer_poll", (time.perf_counter() - _prof_t0) * 1000.0)

    # ------------------------------------------------------------------
    # 顶层 Z-Order 命中测试（预排序交互控件缓存 + 首次命中即短路，60Hz 零拷贝零排序）
    # ------------------------------------------------------------------
    def _get_sorted_hit_widgets(self) -> List["Widget"]:
        from ui.u04_widget import Widget

        key = (Widget._hit_cache_ver, len(Widget._all_widgets))
        if key != self._hit_cache_key:
            self._hit_cache_key = key
            hits = [
                w
                for w in Widget._all_widgets.values()
                if not w._destroyed and (w.interactive or w.block_pointer)
            ]
            hits.sort(key=lambda w: (w.effective_level(), w._uid), reverse=True)
            self._sorted_hit_widgets = hits
        return self._sorted_hit_widgets

    def collect_hit_stack(self, px: float, py: float) -> List["Widget"]:
        """
        收集坐标 (px, py) 下所有可见且可交互 (`interactive`) 或阻断穿透 (`block_pointer`) 的控件，
        按 `(effective_level(), _uid)` 从顶层到底层降序排列。
        """
        candidates: List[Widget] = []
        for w in self._get_sorted_hit_widgets():
            if w._destroyed or not (w.interactive or w.block_pointer):
                continue
            if not w.is_actually_visible():
                continue
            if w.contains_point(px, py):
                candidates.append(w)
        return candidates

    def hit_test(self, px: float, py: float) -> Optional["Widget"]:
        """
        按 4 步命中规则返回最顶层可点击控件（预排序直接短路，零列表分配、零排序）：
        1. 筛选坐标位于其矩形内且可见的控件；
        2. 按 Z-Order 从顶层向下遍历；
        3. 若上层存在 `interactive` 控件则由上层独占命中；
        4. 若上层存在 `block_pointer` 遮挡层则阻断向下穿透返回 None。
        """
        for w in self._get_sorted_hit_widgets():
            if w._destroyed or not (w.interactive or w.block_pointer):
                continue
            if not w.is_actually_visible():
                continue
            if w.contains_point(px, py):
                if w.interactive:
                    return w
                if w.block_pointer:
                    return None
        return None

    def has_clickable_above(self, widget: "Widget", px: float, py: float) -> bool:
        """
        判断在坐标 (px, py) 处，指定控件 `widget` 上层是否存在其他可点击或阻断穿透的 UI。
        若 `widget` 不包含该点或不可见，也返回 True（不可命中）。
        """
        if widget.destroyed or not widget.is_actually_visible() or not widget.contains_point(px, py):
            return True
        for w in self._get_sorted_hit_widgets():
            if w._destroyed or not (w.interactive or w.block_pointer):
                continue
            if not w.is_actually_visible() or not w.contains_point(px, py):
                continue
            if w is widget:
                return False
            return True
        return False

    def is_point_on_ui(self, px: float, py: float) -> bool:
        """判断坐标 (px, py) 是否命中任意可见的交互控件或阻断穿透面板（预排序首次命中即短路）。"""
        for w in self._get_sorted_hit_widgets():
            if w._destroyed or not (w.interactive or w.block_pointer):
                continue
            if not w.is_actually_visible():
                continue
            if w.contains_point(px, py):
                return True
        return False

    def add_follower(self, widget: "Widget") -> None:
        if widget not in self._followers:
            self._followers.append(widget)
        self._update_single_follower(widget, self._mouse_px[0], self._mouse_px[1])

    def remove_follower(self, widget: "Widget") -> None:
        if widget in self._followers:
            self._followers.remove(widget)

    def _update_single_follower(self, w: "Widget", px: float, py: float) -> None:
        if w.destroyed or not w.visible:
            return
        cfg = getattr(w, "_follow_cfg", None)
        if not cfg:
            return
        ox = float(cfg.get("offset_x", 16.0))
        oy = float(cfg.get("offset_y", 16.0))
        margin = float(cfg.get("margin", 8.0))
        if cfg.get("center", False):
            tx = px - w.w * 0.5 + ox
            ty = py - w.h * 0.5 + oy
        else:
            tx = px + ox
            ty = py + oy
            if cfg.get("clamp_screen", True):
                if tx + w.w > DESIGN_WIDTH - margin:
                    tx = max(margin, px - w.w - abs(ox))
                if ty + w.h > DESIGN_HEIGHT - margin:
                    ty = max(margin, py - w.h - abs(oy))
        if cfg.get("clamp_screen", True):
            tx = max(margin, min(DESIGN_WIDTH - w.w - margin, tx))
            ty = max(margin, min(DESIGN_HEIGHT - w.h - margin, ty))
        w.set_pos(tx, ty)
        cb = cfg.get("on_move")
        if callable(cb):
            try:
                cb(w, px, py)
            except Exception as exc:
                log_error(f"[UI.Pointer] 跟随回调异常: {exc}")

    # ------------------------------------------------------------------
    # 状态机驱动（实机轮询 & 离线测试共用同一套逻辑）
    # ------------------------------------------------------------------
    def update_pointer(self, px: float, py: float, *, allow_idle_skip: bool = False) -> Optional["Widget"]:
        px = max(0.0, min(DESIGN_WIDTH, float(px)))
        py = max(0.0, min(DESIGN_HEIGHT, float(py)))
        old_px, old_py = self._mouse_px
        moved = abs(px - old_px) >= 0.5 or abs(py - old_py) >= 0.5
        self._mouse_px = (px, py)

        # 仅在鼠标实际移动时更新跟随控件（避免静止时每帧重复发 DzFrameSetAbsolutePoint）
        if moved and self._followers:
            alive_followers: List[Widget] = []
            for fw in list(self._followers):
                if not fw.destroyed:
                    alive_followers.append(fw)
                    self._update_single_follower(fw, px, py)
            self._followers = alive_followers

        # 左键按住拖动/持续按住期间，向被按住的控件派发 hold_move 事件（用于小地图拖拽切镜头/长按跟屏）
        if self._left_down and self._pressed_left is not None:
            if self._pressed_left.destroyed:
                self._pressed_left = None
            else:
                self._pressed_left._emit_named_event("hold_move")

        # 实机轮询下鼠标静止时降低命中扫描频率（每 4 帧检一次），避免空转反复遍历全部控件
        if allow_idle_skip and not moved and self._hovered is not None and not self._hovered.destroyed:
            self._idle_hit_tick += 1
            if self._idle_hit_tick < 4:
                return self._hovered
        self._idle_hit_tick = 0

        # 单次收集命中栈，同时得到顶层交互控件 target 与 on_ui（消除原双倍 collect_hit_stack 扫描）
        stack = self.collect_hit_stack(px, py)
        on_ui = bool(stack)
        self._last_on_ui = on_ui
        target: Optional[Widget] = None
        for top in stack:
            if top.interactive:
                target = top
                break
            if top.block_pointer:
                break

        if self._hovered is not None and self._hovered.destroyed:
            self._hovered = None

        if target is not self._hovered:
            old = self._hovered
            self._hovered = target
            if old is not None and not old.destroyed:
                old._emit_pointer_event(FrameEvent.MOUSE_LEAVE)
            if target is not None and not target.destroyed:
                target._emit_pointer_event(FrameEvent.MOUSE_ENTER)
        if moved:
            mouse_events.emit("move", x=px, y=py, target=target, on_ui=on_ui)
        return target

    def press_left(self) -> Optional["Widget"]:
        if not get_ui_backend().is_window_active():
            self._handle_window_inactive()
            return None
        self._left_down = True
        px, py = self._mouse_px
        target = self.hit_test(px, py)
        on_ui = self.is_point_on_ui(px, py)
        self._pressed_left = target
        if target is not None and not target.destroyed:
            target._emit_pointer_event(FrameEvent.MOUSE_DOWN)
        mouse_events.emit("left_down", x=px, y=py, target=target, on_ui=on_ui)
        return target

    def release_left(self) -> Optional["Widget"]:
        self._left_down = False
        pressed = self._pressed_left
        self._pressed_left = None
        px, py = self._mouse_px
        if not get_ui_backend().is_window_active():
            if pressed is not None and not pressed.destroyed:
                pressed._emit_pointer_event(FrameEvent.MOUSE_UP)
            return None
        target = self.hit_test(px, py)
        on_ui = self.is_point_on_ui(px, py)
        mouse_events.emit("left_up", x=px, y=py, target=target, on_ui=on_ui)

        if pressed is not None and not pressed.destroyed:
            pressed._emit_pointer_event(FrameEvent.MOUSE_UP)
            # 按下与抬起在同一个控件上 -> 触发完整 click
            if target is pressed and not pressed.destroyed:
                pressed._emit_pointer_event(FrameEvent.MOUSE_CLICK)
                mouse_events.emit("left_click", x=px, y=py, target=target, on_ui=on_ui)
        elif pressed is None and not on_ui:
            mouse_events.emit("left_click", x=px, y=py, target=None, on_ui=False)
        return target

    def press_right(self) -> Optional["Widget"]:
        if not get_ui_backend().is_window_active():
            self._handle_window_inactive()
            return None
        self._right_down = True
        px, py = self._mouse_px
        target = self.hit_test(px, py)
        on_ui = self.is_point_on_ui(px, py)
        self._pressed_right = target
        mouse_events.emit("right_down", x=px, y=py, target=target, on_ui=on_ui)
        return target

    def release_right(self) -> Optional["Widget"]:
        self._right_down = False
        pressed = self._pressed_right
        self._pressed_right = None
        px, py = self._mouse_px
        if not get_ui_backend().is_window_active():
            return None
        target = self.hit_test(px, py)
        on_ui = self.is_point_on_ui(px, py)
        mouse_events.emit("right_up", x=px, y=py, target=target, on_ui=on_ui)
        if pressed is not None and target is pressed and not pressed.destroyed:
            pressed._emit_named_event("right_click")
            mouse_events.emit("right_click", x=px, y=py, target=target, on_ui=on_ui)
        elif pressed is None and not on_ui:
            mouse_events.emit("right_click", x=px, y=py, target=None, on_ui=False)
        return target

    # --- 便捷模拟接口（离线单元测试 & 调试） ---
    def move_to(self, px: float, py: float) -> Optional["Widget"]:
        return self.update_pointer(px, py)

    def click_at(self, px: float, py: float) -> Optional["Widget"]:
        self.update_pointer(px, py)
        self.press_left()
        return self.release_left()

    def notify_widget_destroyed(self, widget: "Widget") -> None:
        if self._hovered is widget:
            self._hovered = None
        if self._pressed_left is widget:
            self._pressed_left = None
        if self._pressed_right is widget:
            self._pressed_right = None
        if widget in self._followers:
            self._followers.remove(widget)


# 全局指针管理器单例
pointer = PointerManager()
