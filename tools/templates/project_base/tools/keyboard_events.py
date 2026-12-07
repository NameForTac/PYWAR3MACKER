# -*- coding: utf-8 -*-
"""
tools/keyboard_events.py — Tools 组全局 Windows 键盘事件中心（KeyboardEventHub / keyboard_events）

与鼠标事件保持完全一致的 4 步安全判定管线：
1. 统一经 Windows `GetAsyncKeyState(vk)` 读取物理按键状态（零 JASS 闭包触发器、零原生热键冲突）；
2. 先校验魔兽窗口是否未最小化且处于前台（`backend.is_window_active()`），最小化或切屏时立即清空按住态并屏蔽所有按键；
3. 自动校验文本输入态（魔兽原生聊天框 `is_chat_open()` 或任意获焦且可见的自研 `Edit` 输入框），打字时不误触快捷键；
4. 按 UI 控件归属与 Z-Order 层级（`UILayer` 顺序 + `effective_level()`）检查上层是否存在阻断遮挡 UI：
   - 顶层弹窗（如 `UILayer.MODAL` 或更高 `level` 的非交互 `block_pointer` 面板）会阻断下层 HUD/技能快捷键；
   - 弹窗自身挂载的快捷键（如 `ESC` 关闭、`ENTER` 确认）仍按从顶层到底层顺序优先响应并支持消费拦截。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from core.m01_platform import in_war3, log_error
from core.m05_timer import FrameTimer, loop as timer_loop
from tools.win32_input import KEY_NAME_TO_VK, resolve_vk, win32_input

_backend_provider: Optional[Callable[[], Any]] = None
_widgets_provider: Optional[Callable[[], Iterable[Any]]] = None


def set_ui_hooks(
    *,
    get_backend: Optional[Callable[[], Any]] = None,
    get_all_widgets: Optional[Callable[[], Iterable[Any]]] = None,
) -> None:
    """由上层 UI 框架注入后端与控件树查询回调，确保 tools 层零反向依赖 ui 层。"""
    global _backend_provider, _widgets_provider
    if get_backend is not None:
        _backend_provider = get_backend
    if get_all_widgets is not None:
        _widgets_provider = get_all_widgets


def _get_backend() -> Any:
    if _backend_provider is not None:
        return _backend_provider()
    return win32_input

_LAYER_RANK: Dict[str, int] = {
    "world": 0,
    "hud": 1,
    "window": 2,
    "modal": 3,
    "overlay": 4,
}


def _widget_layer_rank(w: Optional[Any]) -> int:
    """沿父链解析控件所属 UILayer 排序权重（world=0 < hud=1 < window=2 < modal=3 < overlay=4）。"""
    cur = w
    while cur is not None:
        layer = getattr(cur, "_layer", None)
        if layer in _LAYER_RANK:
            return _LAYER_RANK[layer]
        cur = getattr(cur, "parent", None)
    return _LAYER_RANK["hud"]


def _is_same_or_related(a: Optional["Widget"], b: Optional["Widget"]) -> bool:
    """判断两个控件是否相同或存在祖先/子孙关系。"""
    if a is None or b is None:
        return False
    if a is b:
        return True
    cur = a.parent
    while cur is not None:
        if cur is b:
            return True
        cur = cur.parent
    cur = b.parent
    while cur is not None:
        if cur is a:
            return True
        cur = cur.parent
    return False


@dataclass
class _KeyBinding:
    bind_id: int
    vk: int
    on_down: Optional[Callable[[int], Any]] = None
    on_up: Optional[Callable[[int], Any]] = None
    owner: Optional["Widget"] = None
    priority: int = 0
    consume: bool = True
    allow_in_input: bool = False


class KeyboardEventHub:
    """Tools 组全局 Windows 键盘状态机、焦点保护与 Z-Order 快捷键路由器"""

    def __init__(self) -> None:
        self._running: bool = False
        self._timer: Optional[FrameTimer] = None
        self._next_bind_id: int = 1
        self._bindings: Dict[int, _KeyBinding] = {}
        self._down_vks: Set[int] = set()
        self._focused_edit: Optional["Widget"] = None

    @property
    def focused_edit(self) -> Optional["Widget"]:
        ed = self._focused_edit
        if ed is not None and (ed.destroyed or not ed.is_actually_visible()):
            self._focused_edit = None
            return None
        return ed

    def set_focused_edit(self, edit: Optional["Widget"]) -> None:
        if edit is None or edit.destroyed:
            self._focused_edit = None
        else:
            self._focused_edit = edit

    def start(self, interval_ms: int = 20) -> None:
        """启动全局键盘轮询（默认 20ms，仅在 War3 实机自动启动；离线测试可直接调用 poll/press_key）"""
        if self._running:
            return
        self._running = True
        if in_war3():
            self._timer = timer_loop(max(10, int(interval_ms)), self.poll)

    def stop(self) -> None:
        self._running = False
        if self._timer is not None:
            self._timer.remove()
            self._timer = None
        self._down_vks.clear()
        self._focused_edit = None

    def reset(self) -> None:
        self.stop()
        self._bindings.clear()
        self._next_bind_id = 1

    # ------------------------------------------------------------------
    # 状态查询（统一走 Win32 窗口校验 + 文本输入保护 + 上层遮挡判定）
    # ------------------------------------------------------------------
    def is_down(self, key: int | str) -> bool:
        vk = resolve_vk(key)
        if not vk:
            return False
        backend = _get_backend()
        if not backend.is_window_active():
            return False
        return bool(backend.is_key_down(vk))

    def is_text_input_active(self) -> bool:
        """当前是否正在魔兽聊天框或自研 Edit 输入框内打字"""
        be = _get_backend()
        is_chat = getattr(be, "is_chat_open", None)
        if callable(is_chat) and is_chat():
            return True
        return self.focused_edit is not None

    def has_blocking_ui_above(self, owner: Optional[Any] = None) -> bool:
        """
        判断当前是否存在位于 `owner` 上层的可见阻断 UI（如更高层级/弹窗层的 `block_pointer` 面板）。
        - 若 `owner` 已销毁或不可见，直接返回 True（禁止响应）；
        - 同层级兄弟 HUD 面板（如技能栏与英雄信息卡同在 HUD 层 level=0）不会互相阻断；
        - 任意处于更高 UILayer（如 MODAL 盖在 HUD 上）或更高 `effective_level()` 的可见阻断面板都会拦截下层键盘。
        """
        if owner is not None and (owner.destroyed or not owner.is_actually_visible()):
            return True
        if _widgets_provider is None:
            return False

        owner_rank = _widget_layer_rank(owner) if owner is not None else _LAYER_RANK["hud"]
        owner_level = owner.effective_level() if owner is not None else 0

        for w in list(_widgets_provider()):
            if w.destroyed or not w.is_actually_visible():
                continue
            w_rank = _widget_layer_rank(w)
            is_kb_blocker = bool(
                getattr(w, "block_keyboard", False)
                or (w.block_pointer and (not w.interactive or w_rank >= _LAYER_RANK["modal"]))
            )
            if not is_kb_blocker:
                continue
            if owner is not None and _is_same_or_related(owner, w):
                continue
            w_level = w.effective_level()
            if (w_rank, w_level) > (owner_rank, owner_level):
                return True
        return False

    # ------------------------------------------------------------------
    # 快捷键绑定与解绑
    # ------------------------------------------------------------------
    def bind(
        self,
        key: int | str,
        on_down: Optional[Callable[[int], Any]] = None,
        *,
        on_up: Optional[Callable[[int], Any]] = None,
        owner: Optional["Widget"] = None,
        priority: int = 0,
        consume: bool = True,
        allow_in_input: bool = False,
    ) -> int:
        vk = resolve_vk(key)
        if not vk:
            raise ValueError(f"无法识别的按键: {key!r}")
        bid = self._next_bind_id
        self._next_bind_id += 1
        self._bindings[bid] = _KeyBinding(
            bind_id=bid,
            vk=vk,
            on_down=on_down,
            on_up=on_up,
            owner=owner,
            priority=int(priority),
            consume=bool(consume),
            allow_in_input=bool(allow_in_input),
        )
        return bid

    def unbind(self, bind_id: int) -> None:
        self._bindings.pop(int(bind_id), None)

    def unbind_owner(self, owner: "Widget") -> None:
        stale = [bid for bid, b in self._bindings.items() if b.owner is owner]
        for bid in stale:
            self._bindings.pop(bid, None)

    def notify_widget_destroyed(self, widget: "Widget") -> None:
        if self._focused_edit is widget:
            self._focused_edit = None
        self.unbind_owner(widget)

    # ------------------------------------------------------------------
    # 轮询与派发
    # ------------------------------------------------------------------
    def _handle_window_inactive(self) -> None:
        """魔兽最小化或切出前台时，静默清空所有按键按住态，不触发新按下事件。"""
        if self._down_vks:
            self._down_vks.clear()

    def _sorted_bindings_for_vk(self, vk: int) -> List[_KeyBinding]:
        items: List[Tuple[Tuple[int, int, int, int], _KeyBinding]] = []
        for b in list(self._bindings.values()):
            if b.vk != vk:
                continue
            if b.owner is not None and (b.owner.destroyed or not b.owner.is_actually_visible()):
                continue
            rank = _widget_layer_rank(b.owner) if b.owner is not None else _LAYER_RANK["hud"]
            lv = b.owner.effective_level() if b.owner is not None else 0
            items.append(((rank, lv, b.priority, b.bind_id), b))
        items.sort(key=lambda pair: pair[0], reverse=True)
        return [b for _, b in items]

    def _dispatch_key_down(self, vk: int) -> bool:
        if not _get_backend().is_window_active():
            return False
        in_input = self.is_text_input_active()
        handled = False
        for b in self._sorted_bindings_for_vk(vk):
            if in_input and not b.allow_in_input:
                continue
            if self.has_blocking_ui_above(b.owner):
                continue
            if b.on_down is not None:
                try:
                    res = b.on_down(vk)
                except Exception as exc:
                    log_error(f"[Tools.KeyboardEvents] 按键回调异常 (vk=0x{vk:02X}): {exc}")
                    res = False
                handled = True
                if b.consume or res is True:
                    break
        return handled

    def _dispatch_key_up(self, vk: int) -> None:
        if not _get_backend().is_window_active():
            return
        for b in self._sorted_bindings_for_vk(vk):
            if b.on_up is not None:
                try:
                    b.on_up(vk)
                except Exception as exc:
                    log_error(f"[Tools.KeyboardEvents] 按键抬起回调异常 (vk=0x{vk:02X}): {exc}")

    def poll(self, _t: Optional[FrameTimer] = None) -> None:
        if not self._bindings and not self._down_vks:
            return
        try:
            backend = _get_backend()
            # 1. 先校验魔兽窗口是否未最小化且处于前台
            if not backend.is_window_active():
                self._handle_window_inactive()
                return

            # 2. 仅轮询当前已注册监听的 VK 集合（零多余系统调用）
            watched_vks = {b.vk for b in self._bindings.values()} | set(self._down_vks)
            for vk in watched_vks:
                cur_down = backend.is_key_down(vk)
                was_down = vk in self._down_vks
                if cur_down and not was_down:
                    self._down_vks.add(vk)
                    self._dispatch_key_down(vk)
                elif not cur_down and was_down:
                    self._down_vks.discard(vk)
                    self._dispatch_key_up(vk)
        except Exception as exc:
            log_error(f"[Tools.KeyboardEvents] 键盘轮询异常: {exc}")

    # --- 便捷模拟接口（离线单元测试 & 调试） ---
    def press_key(self, key: int | str) -> bool:
        vk = resolve_vk(key)
        if not vk or not _get_backend().is_window_active():
            return False
        self._down_vks.add(vk)
        return self._dispatch_key_down(vk)

    def release_key(self, key: int | str) -> None:
        vk = resolve_vk(key)
        if not vk:
            return
        self._down_vks.discard(vk)
        self._dispatch_key_up(vk)


# 兼容别名与全局单例
KeyboardManager = KeyboardEventHub
keyboard_events = KeyboardEventHub()
keyboard = keyboard_events
