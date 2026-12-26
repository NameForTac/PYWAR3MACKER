# -*- coding: utf-8 -*-
"""
ui/u16_world_overlay.py — 通用 3D 世界空间悬浮 UI 统一门面（WorldOverlay）

纯框架层（仅依赖 core 与 ui.u14_imgui_bridge，零 combat / gameplay 依赖），提供跨地图复用的 3D 世界 UI 抽象：
1. 3D 世界铭牌（WorldPinHandle）：支持固定坐标、跟随移动单位、左侧小图标、自定义底板图片、防重叠排版、悬停高亮与左键点击回调；
2. 3D 高清飘字（float_text / float_on_unit）：统一转发至 60FPS DX9 飘字通道并支持单条覆写缩放/重力/发光色；
3. 一站式主题配置（set_pin_style / set_floating_text_style / set_bar_style）：换风格/换底图全由 Python 参数驱动，零 C++ 硬编码。
"""
from __future__ import annotations

import math
import threading
from typing import Any, Callable, Dict, Optional

from core.m05_timer import FrameTimer, loop as timer_loop
from ui.u14_imgui_bridge import imgui_overlay

PinClickCallback = Callable[["WorldPinHandle"], None]


def _finite_float(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def _bridge_call(name: str, *args: Any, **kwargs: Any) -> Any:
    bridge = imgui_overlay
    fn = getattr(bridge, name, None) if bridge is not None else None
    if not callable(fn):
        return None
    try:
        return fn(*args, **kwargs)
    except Exception:
        return None


class WorldPinHandle:
    """单个 3D 世界空间铭牌的面向对象句柄，支持动态更新、移动与安全销毁。"""

    def __init__(
        self,
        overlay: "WorldOverlay",
        pin_id: int,
        x: float,
        y: float,
        z: float,
        text: str,
        *,
        icon: str = "",
        bg_texture: str = "",
        text_color: str = "#E8CF96",
        border_color: str = "#C5A56AD2",
        scale: float = 0.0,
        on_click: Optional[PinClickCallback] = None,
        unit: Any = None,
        z_offset: float = 0.0,
        group: str = "default",
    ) -> None:
        self._overlay = overlay
        self.pin_id: int = int(pin_id)
        self.x: float = _finite_float(x)
        self.y: float = _finite_float(y)
        self.z: float = _finite_float(z)
        self.text: str = str(text)
        self.icon: str = str(icon or "")
        self.bg_texture: str = str(bg_texture or "")
        self.text_color: str = str(text_color)
        self.border_color: str = str(border_color)
        self.scale: float = max(0.0, _finite_float(scale))
        self.on_click: Optional[PinClickCallback] = on_click
        self._unit: Any = unit
        self._z_offset: float = _finite_float(z_offset)
        self.group: str = str(group or "default")
        self.destroyed: bool = False
        self._last_push: Optional[tuple[Any, ...]] = None
        self._push()

    @property
    def action_id(self) -> str:
        return f"wpin:{self.pin_id}" if self.on_click is not None else ""

    def _push(self, *, force: bool = False) -> None:
        if self.destroyed:
            return
        with self._overlay._state_lock:
            state = (
                self.pin_id, self.x, self.y, self.z, self.text, self.bg_texture,
                self.icon, self.action_id, self.text_color, self.border_color, self.scale,
            )
            if not force and state == self._last_push:
                self._overlay._dirty_skips += 1
                return
            self._last_push = state
            self._overlay._push_count += 1
            _bridge_call(
                "upsert_world_pin",
                self.pin_id,
                self.x,
                self.y,
                self.z,
                self.text,
                bg_texture=self.bg_texture,
                icon_texture=self.icon,
                action=self.action_id,
                text_color=self.text_color,
                border_color=self.border_color,
                scale=self.scale,
            )

    def move(self, x: float, y: float, z: Optional[float] = None) -> "WorldPinHandle":
        if self.destroyed:
            return self
        nx, ny = _finite_float(x, self.x), _finite_float(y, self.y)
        nz = self.z if z is None else _finite_float(z, self.z)
        if abs(nx - self.x) < 0.25 and abs(ny - self.y) < 0.25 and abs(nz - self.z) < 0.25:
            self._overlay._dirty_skips += 1
            return self
        self.x, self.y, self.z = nx, ny, nz
        self._push()
        return self

    def update(
        self,
        *,
        text: Optional[str] = None,
        icon: Optional[str] = None,
        bg_texture: Optional[str] = None,
        text_color: Optional[str] = None,
        border_color: Optional[str] = None,
        scale: Optional[float] = None,
        on_click: Any = ...,
    ) -> "WorldPinHandle":
        if self.destroyed:
            return self
        if text is not None:
            self.text = str(text)
        if icon is not None:
            self.icon = str(icon)
        if bg_texture is not None:
            self.bg_texture = str(bg_texture)
        if text_color is not None:
            self.text_color = str(text_color)
        if border_color is not None:
            self.border_color = str(border_color)
        if scale is not None:
            self.scale = max(0.0, _finite_float(scale, self.scale))
        if on_click is not ...:
            self.on_click = on_click
        self._push()
        return self

    def destroy(self) -> None:
        if self.destroyed:
            return
        self.destroyed = True
        self._unit = None
        self.on_click = None
        self._overlay._unregister_pin(self.pin_id)


class WorldOverlay:
    """通用 3D 世界空间 UI 管理器（跨地图可复用单例 `world_overlay`）。"""

    def __init__(self) -> None:
        # 自动分配从高位 0x10000000 起步，彻底隔离掉落物等低位业务 ID (1..N)
        self._next_pin_id: int = 0x10000000
        self._pins: Dict[int, WorldPinHandle] = {}
        self._follow_pins: Dict[int, WorldPinHandle] = {}
        self._follow_timer: Optional[FrameTimer] = None
        self._action_bound: bool = False
        self._state_lock = threading.RLock()
        self._push_count: int = 0
        self._dirty_skips: int = 0

    @property
    def push_count(self) -> int:
        return self._push_count

    @property
    def dirty_skip_count(self) -> int:
        return self._dirty_skips

    def _ensure_action_bound(self) -> None:
        if not self._action_bound:
            bridge = imgui_overlay
            if callable(getattr(bridge, "on_action", None)):
                _bridge_call("on_action", "wpin:", self._on_pin_action)
                self._action_bound = True

    def _on_pin_action(self, ev: str) -> None:
        if not isinstance(ev, str) or not ev.startswith("wpin:"):
            return
        try:
            pid = int(ev[5:])
        except ValueError:
            return
        handle = self._pins.get(pid)
        if handle is not None and not handle.destroyed and callable(handle.on_click):
            try:
                handle.on_click(handle)
            except Exception:
                pass

    def _ensure_follow_timer(self) -> None:
        if self._follow_pins and self._follow_timer is None:
            self._follow_timer = timer_loop(50, self._tick_follow)

    def _stop_follow_timer_if_idle(self) -> None:
        if not self._follow_pins and self._follow_timer is not None:
            self._follow_timer.remove()
            self._follow_timer = None

    def _tick_follow(self, _t: Optional[FrameTimer] = None) -> None:
        for pid in list(self._follow_pins.keys()):
            h = self._follow_pins.get(pid)
            if h is None or h.destroyed:
                self._follow_pins.pop(pid, None)
                continue
            u = h._unit
            if u is None or getattr(u, "is_destroyed", False) or (callable(getattr(u, "is_alive", None)) and not u.is_alive()):
                h.destroy()
                continue
            ux_f = _finite_float(getattr(u, "x", 0.0))
            uy_f = _finite_float(getattr(u, "y", 0.0))
            try:
                from core.m18_terrain import terrain
                terrain_z = _finite_float(terrain.get_terrain_z(ux_f, uy_f))
            except Exception:
                terrain_z = 0.0
            fz = terrain_z + _finite_float(getattr(u, "fly_height", 0.0)) + _finite_float(h._z_offset)
            h.move(ux_f, uy_f, fz)
        self._stop_follow_timer_if_idle()

    def _alloc_id(self, pin_id: Optional[int]) -> int:
        try:
            requested = int(pin_id) if pin_id is not None else 0
        except (TypeError, ValueError, OverflowError):
            requested = 0
        if requested > 0:
            return requested
        while self._next_pin_id in self._pins:
            self._next_pin_id += 1
        pid = self._next_pin_id
        self._next_pin_id += 1
        return pid

    def _unregister_pin(self, pin_id: int) -> None:
        self._pins.pop(pin_id, None)
        self._follow_pins.pop(pin_id, None)
        self._stop_follow_timer_if_idle()
        _bridge_call("remove_world_pin", pin_id)

    # ------------------------------------------------------------------
    # 公共 API：3D 世界铭牌
    # ------------------------------------------------------------------

    def pin_at(
        self,
        x: float,
        y: float,
        z: float,
        text: str,
        *,
        pin_id: Optional[int] = None,
        icon: str = "",
        bg_texture: str = "",
        text_color: str = "#E8CF96",
        border_color: str = "#C5A56AD2",
        scale: float = 0.0,
        on_click: Optional[PinClickCallback] = None,
        group: str = "default",
    ) -> WorldPinHandle:
        """在指定 3D 世界坐标创建/更新一枚高清底板铭牌（支持分组管理、小图标、自定义底图与点击回调）。"""
        self._ensure_action_bound()
        pid = self._alloc_id(pin_id)
        old = self._pins.get(pid)
        if old is not None and not old.destroyed:
            old.group = str(group or old.group)
            self._follow_pins.pop(pid, None)
            old._unit = None
            old.x = _finite_float(x, old.x)
            old.y = _finite_float(y, old.y)
            old.z = _finite_float(z, old.z)
            old.update(
                text=text, icon=icon, bg_texture=bg_texture,
                text_color=text_color, border_color=border_color,
                scale=scale, on_click=on_click,
            )
            self._stop_follow_timer_if_idle()
            return old
        h = WorldPinHandle(
            self, pid, x, y, z, text,
            icon=icon, bg_texture=bg_texture,
            text_color=text_color, border_color=border_color,
            scale=scale, on_click=on_click, group=group,
        )
        self._pins[pid] = h
        return h

    def pin_on_unit(
        self,
        unit: Any,
        text: str,
        *,
        z_offset: float = 175.0,
        follow: bool = False,
        pin_id: Optional[int] = None,
        icon: str = "",
        bg_texture: str = "",
        text_color: str = "#E8CF96",
        border_color: str = "#C5A56AD2",
        scale: float = 0.0,
        on_click: Optional[PinClickCallback] = None,
        group: str = "default",
    ) -> Optional[WorldPinHandle]:
        """在指定单位（建筑/NPC/移动单位）头顶挂载 3D 铭牌；follow=True 时自动跟踪移动并在死亡时回收。"""
        if unit is None or getattr(unit, "is_destroyed", False):
            return None
        self._ensure_action_bound()
        pid = self._alloc_id(pin_id)
        # 若覆盖同 pin_id，先安全失效旧句柄并摘除旧 follow，杜绝幽灵跟随与误删
        old = self._pins.get(pid)
        if old is not None and not old.destroyed:
            old.destroyed = True
            old._unit = None
            old.on_click = None
            self._follow_pins.pop(pid, None)
        ux = _finite_float(getattr(unit, "x", 0.0))
        uy = _finite_float(getattr(unit, "y", 0.0))
        try:
            from core.m18_terrain import terrain
            terrain_z = _finite_float(terrain.get_terrain_z(ux, uy))
        except Exception:
            terrain_z = 0.0
        uz = terrain_z + _finite_float(getattr(unit, "fly_height", 0.0)) + _finite_float(z_offset)
        h = WorldPinHandle(
            self, pid, ux, uy, uz, text,
            icon=icon, bg_texture=bg_texture,
            text_color=text_color, border_color=border_color,
            scale=scale, on_click=on_click,
            unit=unit if follow else None, z_offset=z_offset,
            group=group,
        )
        self._pins[pid] = h
        if follow:
            self._follow_pins[pid] = h
            self._ensure_follow_timer()
        else:
            self._stop_follow_timer_if_idle()
        return h

    def get_pin(self, pin_id: int) -> Optional[WorldPinHandle]:
        try:
            key = int(pin_id)
        except (TypeError, ValueError, OverflowError):
            return None
        return self._pins.get(key)

    def remove_pin(self, pin_id: int) -> None:
        try:
            key = int(pin_id)
        except (TypeError, ValueError, OverflowError):
            return
        h = self._pins.get(key)
        if h is not None:
            h.destroy()
        else:
            _bridge_call("remove_world_pin", key)

    @property
    def pin_count(self) -> int:
        return len(self._pins)

    # ------------------------------------------------------------------
    # 公共 API：3D 高清飘字与一站式全局主题风格
    # ------------------------------------------------------------------

    def float_text(
        self,
        x: float,
        y: float,
        z: float,
        text: str,
        *,
        color: str = "#FFE066",
        duration: float = 0.95,
        crit: bool = False,
        minor: bool = False,
        scale: float = 0.0,
        vx: Optional[float] = None,
        vy: Optional[float] = None,
        vz: Optional[float] = None,
        gravity: float = -1.0,
        glow_color: str = "",
    ) -> bool:
        x = _finite_float(x)
        y = _finite_float(y)
        z = _finite_float(z)
        duration = max(0.0, _finite_float(duration, 0.95))
        scale = max(0.0, _finite_float(scale))
        flags = (1 if crit else 0) | (2 if minor else 0)
        result = _bridge_call("spawn_floating_text",
            x, y, z, text,
            color=color, duration=duration, flags=flags,
            scale=scale, vx=vx, vy=vy, vz=vz, gravity=gravity, glow_color=glow_color,
        )
        return bool(result)

    def float_on_unit(
        self,
        unit: Any,
        text: str,
        *,
        z_offset: float = 115.0,
        **kwargs: Any,
    ) -> bool:
        if unit is None or getattr(unit, "is_destroyed", False):
            return False
        ux = _finite_float(getattr(unit, "x", 0.0))
        uy = _finite_float(getattr(unit, "y", 0.0))
        try:
            from core.m18_terrain import terrain
            terrain_z = _finite_float(terrain.get_terrain_z(ux, uy))
        except Exception:
            terrain_z = 0.0
        uz = terrain_z + _finite_float(getattr(unit, "fly_height", 0.0)) + _finite_float(z_offset)
        return self.float_text(ux, uy, uz, text, **kwargs)

    def set_pin_style(self, **kwargs: Any) -> None:
        _bridge_call("set_world_pin_style", **kwargs)

    def set_floating_text_style(self, **kwargs: Any) -> None:
        _bridge_call("set_floating_text_style", **kwargs)

    def set_bar_style(self, **kwargs: Any) -> None:
        _bridge_call("set_world_bar_style", **kwargs)

    def clear_group(self, group: str) -> int:
        """按分组清理 3D 世界铭牌（如 clear_group('loot') 绝不误删建筑/任务铭牌）。"""
        g = str(group or "default")
        targets = [h for h in self._pins.values() if h.group == g]
        for h in targets:
            h.destroy()
        return len(targets)

    def resync_all(self) -> int:
        """将当前所有存活铭牌重新同步到原生 DLL（用于 DLL 晚于业务对象初始化时兜底补推）。"""
        if not self._pins:
            return 0
        self._ensure_action_bound()
        n = 0
        for h in list(self._pins.values()):
            if not h.destroyed:
                h._push(force=True)
                n += 1
        return n

    def clear_pins(self) -> None:
        for h in list(self._pins.values()):
            h.destroyed = True
            h._unit = None
            h.on_click = None
        self._pins.clear()
        self._follow_pins.clear()
        self._stop_follow_timer_if_idle()
        _bridge_call("clear_world_pins")

    def clear_floating_texts(self) -> None:
        _bridge_call("clear_floating_texts")

    def clear_all(self) -> None:
        self.clear_pins()
        self.clear_floating_texts()

    def reset(self) -> None:
        """Clear overlay state after a match or bridge/backend reset."""
        self.clear_all()
        self._next_pin_id = 0x10000000
        self._action_bound = False
        self._push_count = 0
        self._dirty_skips = 0


world_overlay = WorldOverlay()

__all__ = ["PinClickCallback", "WorldOverlay", "WorldPinHandle", "world_overlay"]
