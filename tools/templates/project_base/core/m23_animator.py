# -*- coding: utf-8 -*-
"""
core/m23_animator.py — 现代抽象动画状态机（Data-Driven FSM）

设计原则：
1. 作用对象完全抽象：通过 `AnimTarget` 协议解耦具体载体，内置 `UnitAnimTarget`、
   `EffectAnimTarget`、`SpriteFrameAnimTarget`、`DummyAnimTarget`，可挂载到任意对象。
2. 零魔兽硬编码：全部底层操作委托 `core.m01_backend.get_backend()`，离线 Mock 与 War3 1.27a
   行为一致，支持纯 Python 无头单元测试。
3. 混合接管（hybrid，默认）与全接管（full，可选）双模式：
   - hybrid：空闲时处于 `passthrough` 托管态，不干扰 War3 原生待机/寻路/普攻；
     一旦触发技能、连招、硬直、假死或自定义动作，立即接管并在结束后平滑归还原生。
   - full：自动采样目标运动状态写入黑板（speed / is_moving / is_alive），由状态机全权驱动。
4. 现代动作游戏核心能力：
   - 声明式 `AnimGraph` 蓝图（多实例共享，零冗余内存）；
   - 黑板参数（Bool / Float / Int / Trigger）与条件转换 + AnyState 全局抢占；
   - 优先级仲裁 + 前摇锁定 / 后摇取消窗口（`cancel_after`）；
   - 归一化进度事件帧（`AnimNotify`，如 0.35 帧出刀判定、0.70 帧可取消）；
   - 顿帧（Hitstop）与引用计数动画标签（Tag RefCount，防多源误解）；
   - 一次性动态覆盖播放（`play_oneshot`），便于技能系统无需预注册即可复用状态机。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Literal, Optional, Protocol, Sequence, Set, Tuple, Union

from core.m01_backend import get_backend
from core.m02_event import bus
from core.m05_timer import FrameTimer, loop as timer_loop

TakeoverMode = Literal["hybrid", "full"]
LockMode = Literal["none", "managed", "soft", "hard"]
ActionPhase = Literal["IDLE", "STARTUP", "ACTIVE", "CANCELABLE", "RECOVERY"]
SpeedValue = Union[float, Callable[["AnimContext"], float]]
ConditionFn = Callable[["AnimBlackboard", "AnimContext"], bool]
HookFn = Callable[["AnimContext"], None]
StateChangeFn = Callable[["AnimContext", Optional[str], str], None]
HitstopHookFn = Callable[[bool, float], None]

# 10ms 单时钟对齐与分层过渡混合时长（秒）
ANIM_TICK_INTERVAL_MS: int = 10
BLEND_ENTER_ACTION: float = 0.04
BLEND_CANCEL_COMBO: float = 0.03
BLEND_RETURN_IDLE: float = 0.15


def resolve_phase_lock_mode(phase: str, *, can_move_during_startup: bool = False) -> LockMode:
    """四阶段防抢占控制锁映射（全链路禁用 hard/PauseUnit，CANCELABLE 降级为 managed）。"""
    key = str(phase or "IDLE").strip().upper()
    if key == "IDLE":
        return "none"
    if key in ("STARTUP", "WINDUP", "ACTIVE", "RELEASE"):
        return "managed" if can_move_during_startup else "soft"
    if key in ("CANCELABLE", "BACKSWING", "RECOVERY"):
        return "managed"
    return "managed"


# =============================================================================
# 1. 不可变数据层：AnimNotify / AnimClip / AnimState / AnimTransition / AnimGraph
# =============================================================================

@dataclass(frozen=True, slots=True)
class AnimNotify:
    """归一化进度事件帧（at ∈ [0.0, 1.0]）。"""

    at: float
    event: str
    payload: Any = None

    def __post_init__(self) -> None:
        clamped = max(0.0, min(1.0, float(self.at)))
        object.__setattr__(self, "at", clamped)
        object.__setattr__(self, "event", str(self.event))


@dataclass(frozen=True, slots=True)
class AnimClip:
    """单个动画片段的声明式描述。"""

    name: Optional[str] = None
    index: Optional[int] = None
    link: str = ""
    duration_ms: int = 1000
    loop: bool = False
    speed: SpeedValue = 1.0
    blend_time: Optional[float] = None
    queue_next: Optional[str] = None
    start_progress: float = 0.0
    rarity: int = 0
    notifies: Tuple[AnimNotify, ...] = ()
    tags: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "duration_ms", max(1, int(self.duration_ms)))
        object.__setattr__(self, "start_progress", max(0.0, min(1.0, float(self.start_progress))))
        if self.notifies:
            ordered = tuple(sorted(self.notifies, key=lambda n: n.at))
            object.__setattr__(self, "notifies", ordered)
        if self.tags:
            object.__setattr__(self, "tags", tuple(str(t) for t in self.tags if str(t)))


@dataclass(slots=True)
class AnimState:
    """状态机节点定义。"""

    name: str
    clip: Optional[AnimClip] = None
    priority: int = 0
    interruptible: bool = True
    cancel_after: Optional[float] = None
    passthrough: bool = False
    lock_mode: Optional[LockMode] = None
    on_enter: Optional[HookFn] = None
    on_update: Optional[HookFn] = None
    on_exit: Optional[HookFn] = None

    def __post_init__(self) -> None:
        if self.clip is None and not self.passthrough:
            self.passthrough = True
        if self.lock_mode is None:
            self.lock_mode = "none" if self.passthrough else "managed"
        if self.cancel_after is not None:
            self.cancel_after = max(0.0, min(1.0, float(self.cancel_after)))


@dataclass(frozen=True, slots=True)
class AnimTransition:
    """状态转换边定义。src='*' 表示 AnyState 全局转换。"""

    src: str
    dst: str
    when: Optional[ConditionFn] = None
    trigger: Optional[str] = None
    has_exit_time: bool = False
    exit_time: float = 1.0
    priority: int = 0
    blend_time: Optional[float] = None
    force: bool = False
    allow_self: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "exit_time", max(0.0, min(1.0, float(self.exit_time))))


class AnimGraph:
    """声明式动画状态图蓝图（可被大量 Animator 实例共享）。"""

    def __init__(self, name: str = "AnimGraph", initial_state: Optional[str] = None) -> None:
        self.name: str = str(name)
        self._states: Dict[str, AnimState] = {}
        self._transitions: Dict[str, List[AnimTransition]] = {}
        self._any_transitions: List[AnimTransition] = []
        self._initial_state: Optional[str] = initial_state

    @property
    def initial_state(self) -> Optional[str]:
        if self._initial_state is not None:
            return self._initial_state
        if self._states:
            return next(iter(self._states))
        return None

    @property
    def states(self) -> Dict[str, AnimState]:
        return self._states

    def initial(self, state_name: str) -> "AnimGraph":
        self._initial_state = str(state_name)
        return self

    def state(
        self,
        name: str,
        *,
        clip: Optional[AnimClip] = None,
        priority: int = 0,
        interruptible: bool = True,
        cancel_after: Optional[float] = None,
        passthrough: bool = False,
        lock_mode: Optional[LockMode] = None,
        on_enter: Optional[HookFn] = None,
        on_update: Optional[HookFn] = None,
        on_exit: Optional[HookFn] = None,
    ) -> "AnimGraph":
        st = AnimState(
            name=str(name),
            clip=clip,
            priority=int(priority),
            interruptible=bool(interruptible),
            cancel_after=cancel_after,
            passthrough=bool(passthrough or clip is None),
            lock_mode=lock_mode,
            on_enter=on_enter,
            on_update=on_update,
            on_exit=on_exit,
        )
        self._states[st.name] = st
        if self._initial_state is None:
            self._initial_state = st.name
        return self

    def add_state(self, state: AnimState) -> "AnimGraph":
        self._states[state.name] = state
        if self._initial_state is None:
            self._initial_state = state.name
        return self

    def transition(
        self,
        src: str,
        dst: str,
        *,
        when: Optional[ConditionFn] = None,
        trigger: Optional[str] = None,
        has_exit_time: bool = False,
        exit_time: float = 1.0,
        priority: int = 0,
        blend_time: Optional[float] = None,
        force: bool = False,
        allow_self: bool = False,
    ) -> "AnimGraph":
        tr = AnimTransition(
            src=str(src),
            dst=str(dst),
            when=when,
            trigger=trigger,
            has_exit_time=bool(has_exit_time),
            exit_time=exit_time,
            priority=int(priority),
            blend_time=blend_time,
            force=bool(force),
            allow_self=bool(allow_self),
        )
        if tr.src == "*":
            self._any_transitions.append(tr)
            self._any_transitions.sort(key=lambda t: t.priority, reverse=True)
        else:
            bucket = self._transitions.setdefault(tr.src, [])
            bucket.append(tr)
            bucket.sort(key=lambda t: t.priority, reverse=True)
        return self

    def any_transition(
        self,
        dst: str,
        *,
        when: Optional[ConditionFn] = None,
        trigger: Optional[str] = None,
        priority: int = 0,
        blend_time: Optional[float] = None,
        force: bool = False,
        allow_self: bool = False,
    ) -> "AnimGraph":
        return self.transition(
            "*",
            dst,
            when=when,
            trigger=trigger,
            has_exit_time=False,
            priority=priority,
            blend_time=blend_time,
            force=force,
            allow_self=allow_self,
        )

    def get_state(self, name: str) -> Optional[AnimState]:
        return self._states.get(name)

    def get_transitions(self, src: str) -> Tuple[AnimTransition, ...]:
        return tuple(self._transitions.get(src, ()))

    def get_any_transitions(self) -> Tuple[AnimTransition, ...]:
        return tuple(self._any_transitions)

    def clone(self, new_name: Optional[str] = None) -> "AnimGraph":
        g = AnimGraph(new_name or f"{self.name}_copy", initial_state=self._initial_state)
        g._states = dict(self._states)
        g._transitions = {k: list(v) for k, v in self._transitions.items()}
        g._any_transitions = list(self._any_transitions)
        return g


# =============================================================================
# 2. 抽象作用对象协议（AnimTarget）及内置适配器
# =============================================================================

class AnimTarget(Protocol):
    """动画状态机驱动的抽象目标协议。"""

    @property
    def target_id(self) -> Any: ...

    @property
    def raw_object(self) -> Any: ...

    def is_valid(self) -> bool: ...
    def play_clip(self, clip: AnimClip) -> None: ...
    def queue_animation(self, name: str) -> None: ...
    def reset_animation(self) -> None: ...
    def set_time_scale(self, scale: float) -> None: ...
    def set_blend_time(self, seconds: float) -> None: ...
    def get_progress(self) -> Optional[float]: ...
    def set_progress(self, progress: float) -> bool: ...
    def set_tag(self, tag: str, enabled: bool) -> None: ...
    def set_control_lock(self, mode: LockMode) -> None: ...
    def reset_for_pool(self, entity_id: Optional[int] = None) -> None: ...
    def release_native_resources(self) -> None: ...
    def sample_motion(self, dt_ms: int) -> Optional[Dict[str, Any]]: ...


class UnitAnimTarget:
    """`core.m12_unit.Unit` 适配器（全部委托 EngineBackend，使用 __slots__ 降低内存占用）。"""

    __slots__ = ("_unit", "_game_ref", "_target_id", "_last_pos", "_active_lock")

    def __init__(self, unit: Any) -> None:
        self._unit = unit
        self._game_ref = getattr(unit, "game_ref", None)
        self._target_id = getattr(unit, "handle_id", None)
        self._last_pos: Optional[Tuple[float, float]] = None
        self._active_lock: LockMode = "none"

    @property
    def target_id(self) -> Any:
        return self._target_id if self._target_id is not None else id(self)

    @property
    def raw_object(self) -> Any:
        return self._unit

    def is_valid(self) -> bool:
        return self._unit is not None and not getattr(self._unit, "is_destroyed", False)

    def play_clip(self, clip: AnimClip) -> None:
        if not self.is_valid():
            return
        backend = get_backend()
        uref = self._unit.game_ref
        if clip.blend_time is not None:
            backend.set_unit_blend_time(uref, clip.blend_time)
        if clip.index is not None:
            backend.set_unit_animation_by_index(uref, clip.index)
        elif clip.name:
            backend.set_unit_animation(uref, clip.name)
        if clip.start_progress > 0.0:
            backend.set_unit_animation_progress(uref, clip.start_progress)
        if clip.queue_next:
            backend.queue_unit_animation(uref, clip.queue_next)

    def queue_animation(self, name: str) -> None:
        if self.is_valid():
            get_backend().queue_unit_animation(self._unit.game_ref, str(name))

    def reset_animation(self) -> None:
        if self.is_valid():
            get_backend().reset_unit_animation(self._unit.game_ref)

    def set_time_scale(self, scale: float) -> None:
        if self.is_valid():
            get_backend().set_unit_time_scale(self._unit.game_ref, float(scale))

    def set_blend_time(self, seconds: float) -> None:
        if self.is_valid():
            get_backend().set_unit_blend_time(self._unit.game_ref, float(seconds))

    def get_progress(self) -> Optional[float]:
        if not self.is_valid():
            return None
        return get_backend().get_unit_animation_progress(self._unit.game_ref)

    def set_progress(self, progress: float) -> bool:
        if not self.is_valid():
            return False
        return get_backend().set_unit_animation_progress(self._unit.game_ref, float(progress))

    def set_tag(self, tag: str, enabled: bool) -> None:
        if self.is_valid():
            get_backend().add_unit_animation_properties(self._unit.game_ref, str(tag), bool(enabled))

    def set_control_lock(self, mode: LockMode) -> None:
        """同步防抢占控制锁切换（F8 规范：禁用 PauseUnit 硬锁，hard 自动降级为 soft，确保成对释放）。"""
        effective: LockMode = "soft" if mode == "hard" else mode
        if effective == self._active_lock:
            return
        prev = self._active_lock
        self._active_lock = effective
        if not self.is_valid():
            return
        backend = get_backend()
        uref = self._unit.game_ref

        # 释放旧锁
        if prev == "soft" and effective != "soft":
            backend.set_unit_move_disabled(uref, False)

        # 开关底层纯视觉拦截阀门（managed / soft 均开启，none 关闭）
        need_managed = effective != "none"
        was_managed = prev != "none"
        if need_managed != was_managed:
            backend.set_unit_anim_managed(uref, need_managed)

        # 施加新锁
        if effective == "soft":
            backend.issue_unit_stop(uref)
            backend.set_unit_move_disabled(uref, True)

    def reset_for_pool(self, entity_id: Optional[int] = None) -> None:
        """对象池回收入池原子清态：成对释放 managed 锁、禁移动与底层视觉插值槽位。"""
        _ = entity_id
        prev = self._active_lock
        self._active_lock = "none"
        self._last_pos = None
        if not self.is_valid():
            return
        backend = get_backend()
        uref = self._unit.game_ref
        if prev == "soft":
            backend.set_unit_move_disabled(uref, False)
        if prev != "none":
            backend.set_unit_anim_managed(uref, False)
        reset_fn = getattr(backend, "reset_unit_anim_for_pool", None)
        if callable(reset_fn):
            try:
                reset_fn(uref)
            except Exception:
                pass
        backend.set_unit_time_scale(uref, 1.0)
        backend.reset_unit_animation(uref)

    def release_native_resources(self) -> None:
        """销毁期无条件清理底层托管白名单并断开强引用，杜绝脏指针与循环引用泄漏。"""
        uref = self._game_ref
        prev = self._active_lock
        self._active_lock = "none"
        if uref is not None and prev != "none":
            backend = get_backend()
            backend.set_unit_anim_managed(uref, False)
            if self._unit is not None and not getattr(self._unit, "is_destroyed", True):
                if prev == "soft":
                    backend.set_unit_move_disabled(uref, False)
        self._unit = None
        self._game_ref = None
        self._last_pos = None

    def sample_motion(self, dt_ms: int) -> Optional[Dict[str, Any]]:
        if not self.is_valid():
            return None
        alive = bool(self._unit.is_alive()) if callable(getattr(self._unit, "is_alive", None)) else True
        pos = self._unit.get_position() if callable(getattr(self._unit, "get_position", None)) else (0.0, 0.0)
        speed = 0.0
        if self._last_pos is not None and dt_ms > 0:
            dx = float(pos[0]) - self._last_pos[0]
            dy = float(pos[1]) - self._last_pos[1]
            speed = math.hypot(dx, dy) / (float(dt_ms) / 1000.0)
        self._last_pos = (float(pos[0]), float(pos[1]))
        return {
            "is_alive": alive,
            "speed": speed,
            "is_moving": alive and speed > 5.0,
        }


class EffectAnimTarget:
    """`core.m14_effect.Effect` 适配器（全部委托 EngineBackend）。"""

    __slots__ = ("_effect", "_target_id", "_last_pos")

    def __init__(self, effect: Any) -> None:
        self._effect = effect
        self._target_id = getattr(effect, "handle_id", None)
        self._last_pos: Optional[Tuple[float, float]] = None

    @property
    def target_id(self) -> Any:
        return self._target_id if self._target_id is not None else id(self)

    @property
    def raw_object(self) -> Any:
        return self._effect

    def is_valid(self) -> bool:
        return self._effect is not None and not getattr(self._effect, "is_destroyed", False)

    def play_clip(self, clip: AnimClip) -> None:
        if not self.is_valid():
            return
        backend = get_backend()
        eref = self._effect.game_ref
        if clip.index is not None:
            backend.set_effect_animation_by_index(eref, clip.index, clip.rarity)
        elif clip.name:
            backend.set_effect_animation(eref, clip.name, clip.link)
        if clip.start_progress > 0.0:
            backend.set_effect_animation_progress(eref, clip.start_progress)

    def queue_animation(self, name: str) -> None:
        # War3 特效无原生 queue 接口，由状态机自身的 has_exit_time 转换接续
        pass

    def reset_animation(self) -> None:
        if self.is_valid():
            get_backend().set_effect_animation(self._effect.game_ref, "stand", "")

    def set_time_scale(self, scale: float) -> None:
        if self.is_valid():
            get_backend().set_effect_time_scale(self._effect.game_ref, float(scale))

    def set_blend_time(self, seconds: float) -> None:
        # War3 特效不支持 blend_time，静默忽略
        pass

    def get_progress(self) -> Optional[float]:
        if not self.is_valid():
            return None
        return get_backend().get_effect_animation_progress(self._effect.game_ref)

    def set_progress(self, progress: float) -> bool:
        if not self.is_valid():
            return False
        return get_backend().set_effect_animation_progress(self._effect.game_ref, float(progress))

    def set_tag(self, tag: str, enabled: bool) -> None:
        pass

    def set_control_lock(self, mode: LockMode) -> None:
        # 特效无魔兽单位逻辑抢占，无需加锁
        pass

    def reset_for_pool(self, entity_id: Optional[int] = None) -> None:
        _ = entity_id
        self._last_pos = None
        if self.is_valid():
            self.set_time_scale(1.0)
            self.reset_animation()

    def release_native_resources(self) -> None:
        self._effect = None
        self._last_pos = None

    def sample_motion(self, dt_ms: int) -> Optional[Dict[str, Any]]:
        if not self.is_valid():
            return None
        x = float(getattr(self._effect, "x", 0.0))
        y = float(getattr(self._effect, "y", 0.0))
        speed = 0.0
        if self._last_pos is not None and dt_ms > 0:
            speed = math.hypot(x - self._last_pos[0], y - self._last_pos[1]) / (float(dt_ms) / 1000.0)
        self._last_pos = (x, y)
        return {"is_alive": True, "speed": speed, "is_moving": speed > 5.0}


class SpriteFrameAnimTarget:
    """UI 3D 模型控件适配器（兼容 `ui.u09_model_edit` / `ui.u03_backend`）。"""

    def __init__(self, widget: Any) -> None:
        self._widget = widget

    @property
    def target_id(self) -> Any:
        return getattr(self._widget, "frame_id", id(self._widget))

    @property
    def raw_object(self) -> Any:
        return self._widget

    def is_valid(self) -> bool:
        return self._widget is not None and not getattr(self._widget, "is_destroyed", False)

    def play_clip(self, clip: AnimClip) -> None:
        if not self.is_valid():
            return
        if clip.index is not None and callable(getattr(self._widget, "set_animation_by_index", None)):
            self._widget.set_animation_by_index(clip.index)
        elif clip.name and callable(getattr(self._widget, "set_animation", None)):
            self._widget.set_animation(clip.name)

    def queue_animation(self, name: str) -> None:
        pass

    def reset_animation(self) -> None:
        if self.is_valid() and callable(getattr(self._widget, "set_animation", None)):
            self._widget.set_animation("stand")

    def set_time_scale(self, scale: float) -> None:
        if self.is_valid() and callable(getattr(self._widget, "set_speed", None)):
            self._widget.set_speed(float(scale))

    def set_blend_time(self, seconds: float) -> None:
        pass

    def get_progress(self) -> Optional[float]:
        return None

    def set_progress(self, progress: float) -> bool:
        return False

    def set_tag(self, tag: str, enabled: bool) -> None:
        pass

    def set_control_lock(self, mode: LockMode) -> None:
        # UI 模型控件无逻辑抢占，无需加锁
        pass

    def reset_for_pool(self, entity_id: Optional[int] = None) -> None:
        _ = entity_id
        if self.is_valid():
            self.set_time_scale(1.0)
            self.reset_animation()

    def release_native_resources(self) -> None:
        self._widget = None

    def sample_motion(self, dt_ms: int) -> Optional[Dict[str, Any]]:
        return None


class DummyAnimTarget:
    """纯内存抽象目标（用于自定义逻辑实体、无头仿真与单元测试）。"""

    def __init__(self, target_id: Any = None, raw_object: Any = None) -> None:
        self._target_id = target_id if target_id is not None else id(self)
        self._raw = raw_object if raw_object is not None else self
        self.valid: bool = True
        self.current_clip: Optional[AnimClip] = None
        self.time_scale: float = 1.0
        self.blend_time: float = 0.15
        self.progress: float = 0.0
        self.tags: Set[str] = set()
        self.control_lock: LockMode = "none"
        self.queued: List[str] = []
        self.history: List[Tuple[str, Any]] = []
        self.motion: Dict[str, Any] = {"is_alive": True, "speed": 0.0, "is_moving": False}

    @property
    def target_id(self) -> Any:
        return self._target_id

    @property
    def raw_object(self) -> Any:
        return self._raw

    def is_valid(self) -> bool:
        return self.valid

    def play_clip(self, clip: AnimClip) -> None:
        self.current_clip = clip
        self.progress = clip.start_progress
        if clip.blend_time is not None:
            self.blend_time = clip.blend_time
        self.history.append(("play", clip.index if clip.index is not None else clip.name))
        if clip.queue_next:
            self.queue_animation(clip.queue_next)

    def queue_animation(self, name: str) -> None:
        self.queued.append(str(name))
        self.history.append(("queue", str(name)))

    def reset_animation(self) -> None:
        self.current_clip = None
        self.progress = 0.0
        self.queued.clear()
        self.history.append(("reset", "stand"))

    def set_time_scale(self, scale: float) -> None:
        self.time_scale = float(scale)
        self.history.append(("time_scale", float(scale)))

    def set_blend_time(self, seconds: float) -> None:
        self.blend_time = float(seconds)
        self.history.append(("blend_time", float(seconds)))

    def get_progress(self) -> Optional[float]:
        return self.progress

    def set_progress(self, progress: float) -> bool:
        self.progress = float(progress)
        self.history.append(("progress", float(progress)))
        return True

    def set_tag(self, tag: str, enabled: bool) -> None:
        if enabled:
            self.tags.add(tag)
        else:
            self.tags.discard(tag)
        self.history.append(("tag", (tag, bool(enabled))))

    def set_control_lock(self, mode: LockMode) -> None:
        effective: LockMode = "soft" if mode == "hard" else mode
        if effective != self.control_lock:
            self.control_lock = effective
            self.history.append(("lock", effective))

    def reset_for_pool(self, entity_id: Optional[int] = None) -> None:
        eid = entity_id if entity_id is not None else self._target_id
        self.tags.clear()
        self.set_control_lock("none")
        self.set_time_scale(1.0)
        self.reset_animation()
        self.history.append(("reset_for_pool", eid))

    def release_native_resources(self) -> None:
        if self.control_lock != "none":
            self.set_control_lock("none")
        self._raw = None

    def sample_motion(self, dt_ms: int) -> Optional[Dict[str, Any]]:
        return dict(self.motion)


def as_anim_target(obj: Any) -> AnimTarget:
    """将 Unit / Effect / UI Widget / 自定义 AnimTarget 统一包装为 AnimTarget。"""
    if isinstance(obj, (UnitAnimTarget, EffectAnimTarget, SpriteFrameAnimTarget, DummyAnimTarget)):
        return obj
    # 鸭子类型：已实现 AnimTarget 协议的自定义对象
    if callable(getattr(obj, "play_clip", None)) and callable(getattr(obj, "set_time_scale", None)):
        return obj

    cls_name = type(obj).__name__
    if cls_name in ("Unit", "Hero") or hasattr(obj, "unit_type_id"):
        return UnitAnimTarget(obj)
    if cls_name == "Effect" or hasattr(obj, "model_name"):
        return EffectAnimTarget(obj)
    if callable(getattr(obj, "set_animation", None)):
        return SpriteFrameAnimTarget(obj)
    raise TypeError(f"无法将类型 {cls_name!r} 自动适配为 AnimTarget，请实现 AnimTarget 协议或使用 DummyAnimTarget")


# =============================================================================
# 3. 黑板参数与运行时上下文
# =============================================================================

class AnimBlackboard:
    """状态机参数黑板（持续参数 + 一次性 Trigger）。"""

    __slots__ = ("_values", "_triggers", "version")

    def __init__(self, initial: Optional[Dict[str, Any]] = None) -> None:
        self._values: Dict[str, Any] = dict(initial) if initial else {}
        self._triggers: Set[str] = set()
        self.version: int = 1

    def set(self, key: str, value: Any) -> None:
        k = str(key)
        if self._values.get(k) != value or k not in self._values:
            self._values[k] = value
            self.version += 1

    def get(self, key: str, default: Any = None) -> Any:
        return self._values.get(str(key), default)

    def set_bool(self, key: str, value: bool) -> None:
        self.set(key, bool(value))

    def set_float(self, key: str, value: float) -> None:
        self.set(key, float(value))

    def set_int(self, key: str, value: int) -> None:
        self.set(key, int(value))

    def set_trigger(self, name: str) -> None:
        self._triggers.add(str(name))
        self.version += 1

    def has_trigger(self, name: str) -> bool:
        return str(name) in self._triggers

    def consume_trigger(self, name: str) -> bool:
        key = str(name)
        if key in self._triggers:
            self._triggers.remove(key)
            return True
        return False

    def reset_trigger(self, name: str) -> None:
        self._triggers.discard(str(name))

    def clear_triggers(self) -> None:
        self._triggers.clear()

    def snapshot(self) -> Dict[str, Any]:
        return {
            "values": dict(self._values),
            "triggers": sorted(self._triggers),
        }


@dataclass(slots=True)
class AnimContext:
    """回调执行上下文（传给 on_enter / on_update / on_exit / notify / condition）。"""

    animator: "Animator"
    target: AnimTarget
    raw: Any
    state: str
    prev_state: Optional[str]
    params: AnimBlackboard
    elapsed_ms: float
    duration_ms: int
    progress: float
    dt_ms: int = 0
    notify: Optional[AnimNotify] = None


# =============================================================================
# 4. 核心运行时：Animator（混合/全接管 + Notify + 顿帧 + Tag 引用计数）
# =============================================================================

_ONESHOT_STATE_NAME = "__oneshot__"


class Animator:
    """挂载到任意抽象目标上的现代动画状态机实例（使用 __slots__ 严格控内存）。"""

    __slots__ = (
        "target",
        "takeover_mode",
        "deterministic",
        "sync_progress_from_target",
        "emit_bus_events",
        "graph",
        "params",
        "_seq_id",
        "_current_state",
        "_prev_state_name",
        "_elapsed_ms",
        "_progress",
        "_fired_notifies",
        "_active_speed",
        "_global_speed",
        "_paused",
        "_destroyed",
        "_last_eval_version",
        "_oneshot_state",
        "_oneshot_return_state",
        "_hitstop_remaining_ms",
        "_hitstop_scale",
        "_effective_lock_mode",
        "_visual_port",
        "_entity_id",
        "_tags",
        "_notify_listeners",
        "_any_notify_listeners",
        "_state_listeners",
        "_hitstop_listeners",
        "__weakref__",
    )

    def __init__(
        self,
        target: Any,
        graph: Optional[AnimGraph] = None,
        *,
        takeover_mode: TakeoverMode = "hybrid",
        auto_register: bool = True,
        deterministic: bool = True,
        sync_progress_from_target: bool = False,
        emit_bus_events: bool = True,
        visual_port: Any = None,
        entity_id: Optional[int] = None,
    ) -> None:
        if not deterministic or sync_progress_from_target:
            raise ValueError(
                "联机同步保护：动画机永久锁定确定性 10ms 单时钟（deterministic=True, "
                "sync_progress_from_target=False），严禁从本地渲染帧回读进度以杜绝 Desync。"
            )
        self.target: AnimTarget = as_anim_target(target)
        self.takeover_mode: TakeoverMode = takeover_mode
        self.deterministic: bool = True
        self.sync_progress_from_target: bool = False
        self.emit_bus_events: bool = bool(emit_bus_events)

        if graph is None:
            graph = create_hybrid_graph() if takeover_mode == "hybrid" else create_full_action_graph()
        self.graph: AnimGraph = graph
        self.params: AnimBlackboard = AnimBlackboard({"is_alive": True, "is_moving": False, "speed": 0.0})

        self._current_state: Optional[AnimState] = None
        self._prev_state_name: Optional[str] = None
        self._elapsed_ms: float = 0.0
        self._progress: float = 0.0
        self._fired_notifies: Set[int] = set()
        self._active_speed: float = 1.0
        self._global_speed: float = 1.0
        self._paused: bool = False
        self._destroyed: bool = False
        self._last_eval_version: int = -1
        self._seq_id: int = 0

        # 一次性覆盖状态（play_oneshot）
        self._oneshot_state: Optional[AnimState] = None
        self._oneshot_return_state: Optional[str] = None

        # 顿帧（Hitstop）与阶段锁状态
        self._hitstop_remaining_ms: float = 0.0
        self._hitstop_scale: float = 0.0
        self._effective_lock_mode: LockMode = "none"
        self._visual_port: Any = visual_port
        self._entity_id: Optional[int] = entity_id

        # 引用计数 Tag：tag -> {source: count}
        self._tags: Dict[str, Dict[str, int]] = {}

        # 本地监听器
        self._notify_listeners: Dict[str, List[HookFn]] = {}
        self._any_notify_listeners: List[HookFn] = []
        self._state_listeners: List[StateChangeFn] = []
        self._hitstop_listeners: List[HitstopHookFn] = []

        init_name = self.graph.initial_state
        if init_name is not None:
            init_st = self.graph.get_state(init_name)
            if init_st is not None:
                self._enter_state(init_st, blend_override=None, is_initial=True)
        self._last_eval_version = self.params.version

        if auto_register:
            animator_manager.register(self)

    # ------------------------------------------------------------------
    # 状态查询属性
    # ------------------------------------------------------------------

    @property
    def state_name(self) -> str:
        return self._current_state.name if self._current_state is not None else ""

    @property
    def current_state(self) -> Optional[AnimState]:
        return self._current_state

    @property
    def prev_state_name(self) -> Optional[str]:
        return self._prev_state_name

    @property
    def progress(self) -> float:
        return self._progress

    @property
    def elapsed_ms(self) -> float:
        return self._elapsed_ms

    @property
    def is_passthrough(self) -> bool:
        return self._current_state is not None and self._current_state.passthrough

    @property
    def is_in_hitstop(self) -> bool:
        return self._hitstop_remaining_ms > 0.0

    @property
    def current_lock_mode(self) -> LockMode:
        return self._effective_lock_mode

    @property
    def is_cancelable(self) -> bool:
        st = self._current_state
        if st is None or st.passthrough:
            return True
        if not st.interruptible:
            return False
        if st.cancel_after is not None:
            return self._progress >= st.cancel_after
        return True

    def bind_visual_port(self, visual_port: Any, *, entity_id: Optional[int] = None) -> None:
        """绑定可选 DX11 / 抽象视觉镜像端口（兼容 `IAnimVisualPort`）。"""
        self._visual_port = visual_port
        if entity_id is not None:
            self._entity_id = int(entity_id)

    def _resolve_visual_entity_id(self, override: Optional[int] = None) -> int:
        if override is not None:
            return int(override)
        if self._entity_id is not None:
            return int(self._entity_id)
        tid = self.target.target_id
        return int(tid) if isinstance(tid, int) else id(self.target)

    @property
    def is_sleeping(self) -> bool:
        return not animator_manager.is_awake(self)

    def can_sleep(self) -> bool:
        """hybrid 托管态且无顿帧、无 on_update、黑板无待处理变更时可进入零开销休眠。"""
        st = self._current_state
        return (
            not self._destroyed
            and self.takeover_mode == "hybrid"
            and st is not None
            and st.passthrough
            and st.on_update is None
            and self._hitstop_remaining_ms <= 0.0
            and self.params.version == self._last_eval_version
        )

    @property
    def is_destroyed(self) -> bool:
        return self._destroyed or not self.target.is_valid()

    @property
    def effective_time_scale(self) -> float:
        if self._paused:
            return 0.0
        if self._hitstop_remaining_ms > 0.0:
            return self._hitstop_scale
        return max(0.0, self._active_speed * self._global_speed)

    # ------------------------------------------------------------------
    # 黑板便捷入口
    # ------------------------------------------------------------------

    def set_param(self, key: str, value: Any) -> None:
        prev = self.params.version
        self.params.set(key, value)
        if self.params.version != prev:
            animator_manager.wake(self)

    def get_param(self, key: str, default: Any = None) -> Any:
        return self.params.get(key, default)

    def set_bool(self, key: str, value: bool) -> None:
        self.set_param(key, bool(value))

    def set_float(self, key: str, value: float) -> None:
        self.set_param(key, float(value))

    def set_trigger(self, name: str, *, evaluate_now: bool = False) -> None:
        self.params.set_trigger(name)
        animator_manager.wake(self)
        if evaluate_now and not self.is_destroyed:
            self._last_eval_version = self.params.version
            self._evaluate_transitions()
            if self.can_sleep():
                animator_manager.sleep(self)

    def reset_trigger(self, name: str) -> None:
        self.params.reset_trigger(name)

    # ------------------------------------------------------------------
    # 显式播放、一次性覆盖、顿帧与倍速
    # ------------------------------------------------------------------

    def play(
        self,
        state_name: str,
        *,
        force: bool = False,
        blend_time: Optional[float] = None,
        restart: bool = False,
    ) -> bool:
        """按图内状态名切换状态（遵守优先级与前摇锁定，除非 force=True）。"""
        if self.is_destroyed:
            return False
        target_st = self.graph.get_state(state_name)
        if target_st is None:
            return False
        if not restart and self._current_state is target_st:
            return False
        if not force and not self._can_preempt(target_st.priority):
            return False
        self._oneshot_state = None
        self._oneshot_return_state = None
        self._enter_state(target_st, blend_override=blend_time)
        if self.can_sleep():
            animator_manager.sleep(self)
        else:
            animator_manager.wake(self)
        return True

    def play_oneshot(
        self,
        clip: AnimClip,
        *,
        priority: int = 30,
        interruptible: bool = True,
        cancel_after: Optional[float] = None,
        return_to: Optional[str] = None,
        lock_mode: LockMode = "managed",
        force: bool = False,
        on_enter: Optional[HookFn] = None,
        on_exit: Optional[HookFn] = None,
    ) -> bool:
        """无需预注册状态，直接播放一个临时覆盖片段，播完自动归还基态。"""
        if self.is_destroyed:
            return False
        if not force and not self._can_preempt(int(priority)):
            return False
        ret = return_to or self.graph.initial_state
        st = AnimState(
            name=_ONESHOT_STATE_NAME,
            clip=clip,
            priority=int(priority),
            interruptible=bool(interruptible),
            cancel_after=cancel_after,
            passthrough=False,
            lock_mode=lock_mode,
            on_enter=on_enter,
            on_exit=on_exit,
        )
        self._oneshot_state = st
        self._oneshot_return_state = ret
        self._enter_state(st, blend_override=clip.blend_time)
        animator_manager.wake(self)
        return True

    def return_to_base(
        self,
        *,
        force: bool = True,
        blend_time: Optional[float] = BLEND_RETURN_IDLE,
    ) -> bool:
        """立即返回初始基态（hybrid 模式下为 native 托管态并重置原生动画）。"""
        init_name = self.graph.initial_state
        if init_name is None:
            return False
        return self.play(init_name, force=force, blend_time=blend_time, restart=True)

    def set_action_phase(self, phase: str, *, can_move_during_startup: bool = False) -> LockMode:
        """按动作四阶段切换控制锁（IDLE->none, 定身STARTUP->soft, 移动STARTUP/CANCELABLE->managed）。"""
        mode = resolve_phase_lock_mode(phase, can_move_during_startup=can_move_during_startup)
        if mode != self._effective_lock_mode:
            self._effective_lock_mode = mode
            if not self.is_destroyed:
                self.target.set_control_lock(mode)
        return mode

    def enter_cancelable_window(self) -> LockMode:
        """进入后摇取消窗（CANCELABLE）：立即从 soft 降级为 managed，放行移动并续播收刀动画。"""
        prev = self._effective_lock_mode
        mode = self.set_action_phase("CANCELABLE")
        if prev != mode and self.emit_bus_events:
            bus.emit("anim:cancelable", self.target.raw_object, self._make_ctx())
        return mode

    def cancel_for_move(self, *, blend_time: float = BLEND_CANCEL_COMBO) -> bool:
        """走 A / 移动取消后摇：处于 CANCELABLE 窗口时瞬间回切基态（或 full 模式 move）。"""
        if self.is_destroyed or not self.is_cancelable:
            return False
        if self.takeover_mode == "full" and self.graph.get_state("move") is not None:
            self.params.set_bool("is_moving", True)
            return self.play("move", force=True, blend_time=blend_time)
        return self.return_to_base(force=True, blend_time=blend_time)

    def interrupt_to_base(self, *, blend_time: float = BLEND_ENTER_ACTION) -> bool:
        """受控/打断强制回滚动画机并释放所有软锁。"""
        if self.is_destroyed:
            return False
        self._oneshot_state = None
        self._oneshot_return_state = None
        return self.return_to_base(force=True, blend_time=blend_time)

    def set_active_speed(self, speed: float) -> None:
        """动态攻速变轨：保持当前归一化进度连续，仅即时刷新播放速率与镜像端口。"""
        new_spd = max(0.0, float(speed))
        if abs(new_spd - self._active_speed) > 1e-4:
            self._active_speed = new_spd
            self._apply_time_scale()

    def hitstop(self, duration_ms: int, *, time_scale: float = 0.0) -> None:
        """触发打击顿帧（叠加时取最大剩余时长，联动时间轴与视觉镜像同步冻结/恢复）。"""
        dur = max(0, int(duration_ms))
        if dur <= 0 or self.is_destroyed:
            return
        was_active = self._hitstop_remaining_ms > 0.0
        self._hitstop_remaining_ms = max(self._hitstop_remaining_ms, float(dur))
        self._hitstop_scale = max(0.0, float(time_scale))
        self._apply_time_scale()
        if not was_active:
            self._mirror_visual_hitstop(True)
            self._notify_hitstop(True, self._hitstop_remaining_ms)
        animator_manager.wake(self)

    def clear_hitstop(self) -> None:
        if self._hitstop_remaining_ms > 0.0:
            self._hitstop_remaining_ms = 0.0
            self._apply_time_scale()
            self._mirror_visual_hitstop(False)
            self._notify_hitstop(False, 0.0)

    def on_hitstop_change(self, callback: HitstopHookFn) -> Callable[[], None]:
        """监听顿帧冻结/恢复事件 `callback(frozen, remaining_ms)`，用于联锁时间轴。"""
        self._hitstop_listeners.append(callback)
        return lambda: self._hitstop_listeners.remove(callback) if callback in self._hitstop_listeners else None

    def attach_timeline_interlock(
        self,
        timeline_or_freeze_cb: Any,
        resume_cb: Optional[Callable[[], None]] = None,
    ) -> Callable[[], None]:
        """挂载时间轴/战斗计时器顿帧联锁器（支持传入对象或 `(freeze_cb, resume_cb)` 回调对）。"""
        def _on_hitstop(frozen: bool, _rem: float) -> None:
            if resume_cb is not None and callable(timeline_or_freeze_cb):
                if frozen:
                    timeline_or_freeze_cb()
                else:
                    resume_cb()
                return
            set_hs = getattr(timeline_or_freeze_cb, "set_hitstop", None)
            if callable(set_hs):
                set_hs(bool(frozen))
                return
            if frozen:
                fn = getattr(timeline_or_freeze_cb, "freeze", None) or getattr(timeline_or_freeze_cb, "pause", None)
                if callable(fn):
                    try:
                        fn(True)
                    except TypeError:
                        fn()
            else:
                fn = getattr(timeline_or_freeze_cb, "resume", None) or getattr(timeline_or_freeze_cb, "pause", None)
                if callable(fn):
                    try:
                        fn(False)
                    except TypeError:
                        fn()

        return self.on_hitstop_change(_on_hitstop)

    def _notify_hitstop(self, frozen: bool, remaining_ms: float) -> None:
        for fn in list(self._hitstop_listeners):
            try:
                fn(bool(frozen), float(remaining_ms))
            except Exception:
                pass
        if self.emit_bus_events:
            bus.emit("anim:hitstop", self.target.raw_object, bool(frozen), int(round(remaining_ms)))

    def _mirror_visual_hitstop(self, frozen: bool) -> None:
        port = self._visual_port
        if port is None:
            return
        eid = self._resolve_visual_entity_id()
        set_hs = getattr(port, "set_hitstop", None)
        if callable(set_hs):
            try:
                set_hs(eid, bool(frozen))
            except Exception:
                pass
        set_spd = getattr(port, "set_speed", None)
        if callable(set_spd):
            try:
                set_spd(eid, float(self.effective_time_scale))
            except Exception:
                pass

    def set_global_speed(self, speed: float) -> None:
        self._global_speed = max(0.0, float(speed))
        self._apply_time_scale()

    def pause(self, flag: bool = True) -> None:
        self._paused = bool(flag)
        self._apply_time_scale()

    def seek(self, progress: float) -> None:
        """精准跳转到指定归一化进度 [0.0, 1.0]。"""
        if self.is_destroyed or self._current_state is None or self._current_state.clip is None:
            return
        p = max(0.0, min(1.0, float(progress)))
        self._progress = p
        self._elapsed_ms = p * float(self._current_state.clip.duration_ms)
        self.target.set_progress(p)

    # ------------------------------------------------------------------
    # 引用计数动画标签（Tag）
    # ------------------------------------------------------------------

    def push_tag(self, tag: str, *, source: str = "default") -> None:
        key = str(tag).strip()
        if not key or self.is_destroyed:
            return
        src = str(source or "default")
        bucket = self._tags.setdefault(key, {})
        was_active = bool(bucket)
        bucket[src] = bucket.get(src, 0) + 1
        if not was_active:
            self.target.set_tag(key, True)

    def pop_tag(self, tag: str, *, source: str = "default", remove_all_from_source: bool = False) -> None:
        key = str(tag).strip()
        bucket = self._tags.get(key)
        if not bucket:
            return
        src = str(source or "default")
        if src not in bucket:
            return
        if remove_all_from_source or bucket[src] <= 1:
            bucket.pop(src, None)
        else:
            bucket[src] -= 1
        if not bucket:
            self._tags.pop(key, None)
            if not self.is_destroyed:
                self.target.set_tag(key, False)

    def has_tag(self, tag: str) -> bool:
        return bool(self._tags.get(str(tag).strip()))

    # ------------------------------------------------------------------
    # 监听注册
    # ------------------------------------------------------------------

    def on_notify(self, event: str, callback: HookFn) -> Callable[[], None]:
        """监听指定事件帧（event='*' 监听所有事件帧），返回取消订阅函数。"""
        if event == "*":
            self._any_notify_listeners.append(callback)
            return lambda: self._any_notify_listeners.remove(callback) if callback in self._any_notify_listeners else None
        bucket = self._notify_listeners.setdefault(str(event), [])
        bucket.append(callback)
        return lambda: bucket.remove(callback) if callback in bucket else None

    def on_state_change(self, callback: StateChangeFn) -> Callable[[], None]:
        self._state_listeners.append(callback)
        return lambda: self._state_listeners.remove(callback) if callback in self._state_listeners else None

    # ------------------------------------------------------------------
    # 帧推进（由 AnimatorManager 或单元测试手动调用）
    # ------------------------------------------------------------------

    def update(self, dt_ms: int) -> None:
        if self._destroyed:
            return
        if not self.target.is_valid():
            self.destroy()
            return

        dt = max(0, int(dt_ms))
        st = self._current_state

        # 空闲快路径：hybrid 托管态且无顿帧、无 on_update、黑板未变化时直接跳过评估（~0.2us）
        if (
            self.takeover_mode == "hybrid"
            and st is not None
            and st.passthrough
            and st.on_update is None
            and self._hitstop_remaining_ms <= 0.0
            and self.params.version == self._last_eval_version
        ):
            return

        # 1. 全接管模式下自动采样目标运动状态写入黑板
        if self.takeover_mode == "full":
            motion = self.target.sample_motion(dt)
            if motion:
                for k, v in motion.items():
                    self.params.set(k, v)

        # 2. 拆算顿帧覆盖时长与常规时长，确保 N 毫秒顿帧在 10ms 步进下精确冻结 N 毫秒
        hitstop_dt = 0.0
        normal_dt = float(dt)
        hitstop_expired = False
        hitstop_scale_used = self._hitstop_scale
        if self._hitstop_remaining_ms > 0.0 and not self._paused:
            hitstop_dt = min(float(dt), self._hitstop_remaining_ms)
            normal_dt = max(0.0, float(dt) - hitstop_dt)
            self._hitstop_remaining_ms = max(0.0, self._hitstop_remaining_ms - hitstop_dt)
            hitstop_expired = self._hitstop_remaining_ms <= 0.0

        # 3. 推进当前状态进度并触发 Notify 事件帧
        if st is not None and not st.passthrough and st.clip is not None:
            clip = st.clip
            # 动态倍速刷新（变轨时保持 _progress 连续）
            if callable(clip.speed):
                new_spd = max(0.0, float(clip.speed(self._make_ctx(dt_ms=dt))))
                if abs(new_spd - self._active_speed) > 1e-4:
                    self._active_speed = new_spd
                    self._apply_time_scale()

            prev_progress = self._progress
            if not self._paused:
                if hitstop_dt > 0.0 and hitstop_scale_used > 0.0:
                    self._advance_local_clock(hitstop_dt, hitstop_scale_used, clip)
                if normal_dt > 0.0:
                    base_scale = max(0.0, self._active_speed * self._global_speed)
                    self._advance_local_clock(normal_dt, base_scale, clip)

            # 进入后摇取消窗（CANCELABLE）：自动将 soft 锁降级为 managed，立解禁移动
            if (
                st.cancel_after is not None
                and self._progress >= st.cancel_after
                and self._effective_lock_mode == "soft"
            ):
                self.enter_cancelable_window()

            self._dispatch_notifies(clip, prev_progress, self._progress, dt)

            if st.on_update is not None:
                st.on_update(self._make_ctx(dt_ms=dt))

            # 顿帧到期时同步恢复速度、视觉镜像与时间轴联锁
            if hitstop_expired:
                self._apply_time_scale()
                self._mirror_visual_hitstop(False)
                self._notify_hitstop(False, 0.0)

            # 一次性覆盖片段播完自动归还基态
            if self._oneshot_state is st and not clip.loop and self._progress >= 1.0:
                ret = self._oneshot_return_state or self.graph.initial_state
                self._oneshot_state = None
                self._oneshot_return_state = None
                if ret and self.graph.get_state(ret) is not None:
                    self._enter_state(self.graph.get_state(ret), blend_override=None)  # type: ignore[arg-type]
                    return
        else:
            if st is not None and st.on_update is not None:
                st.on_update(self._make_ctx(dt_ms=dt))
            if hitstop_expired:
                self._apply_time_scale()
                self._mirror_visual_hitstop(False)
                self._notify_hitstop(False, 0.0)

        # 4. 评估状态转换（AnyState + 当前状态出边）
        self._last_eval_version = self.params.version
        self._evaluate_transitions()

    def _advance_local_clock(self, dt_ms: float, scale: float, clip: AnimClip) -> None:
        if dt_ms <= 0.0 or scale <= 0.0:
            return
        self._elapsed_ms += float(dt_ms) * scale
        dur = float(clip.duration_ms)
        if clip.loop:
            if self._elapsed_ms >= dur:
                # 循环绕回：先触发尾部剩余 notify，再重置本轮触发记录
                self._dispatch_notifies(clip, self._progress, 1.0, int(round(dt_ms)))
                self._elapsed_ms = self._elapsed_ms % dur
                self._fired_notifies.clear()
                self._progress = self._elapsed_ms / dur
            else:
                self._progress = self._elapsed_ms / dur
        else:
            self._progress = min(1.0, self._elapsed_ms / dur)

    def _dispatch_notifies(self, clip: AnimClip, prev_p: float, curr_p: float, dt_ms: int) -> None:
        if not clip.notifies:
            return
        for idx, notify in enumerate(clip.notifies):
            if idx in self._fired_notifies:
                continue
            if notify.at <= curr_p and (notify.at >= prev_p or prev_p == 0.0):
                self._fired_notifies.add(idx)
                ctx = self._make_ctx(dt_ms=dt_ms, notify=notify)
                for fn in list(self._notify_listeners.get(notify.event, ())):
                    fn(ctx)
                for fn in list(self._any_notify_listeners):
                    fn(ctx)
                if self.emit_bus_events:
                    bus.emit("anim:notify", self.target.raw_object, notify.event, ctx)

    def _can_preempt(self, incoming_priority: int) -> bool:
        st = self._current_state
        if st is None or st.passthrough:
            return True
        # 高优先级始终可以抢占低优先级
        if incoming_priority > st.priority:
            return True
        if not st.interruptible:
            return False
        # 若设置了 cancel_after：前摇阶段禁止同级/低级打断；进入后摇取消窗口后开放取消
        if st.cancel_after is not None:
            return self._progress >= st.cancel_after
        return incoming_priority >= st.priority

    def _evaluate_transitions(self) -> None:
        if self._current_state is None:
            return
        ctx = self._make_ctx()
        cur_name = self._current_state.name

        # 先评估 AnyState，再评估当前状态出边
        candidates: List[AnimTransition] = list(self.graph.get_any_transitions())
        candidates.extend(self.graph.get_transitions(cur_name))

        for tr in candidates:
            if not tr.allow_self and tr.dst == cur_name:
                continue
            dst_state = self.graph.get_state(tr.dst)
            if dst_state is None:
                continue
            if tr.has_exit_time and self._progress < tr.exit_time:
                continue
            if tr.trigger is not None and not self.params.has_trigger(tr.trigger):
                continue
            if tr.when is not None and not tr.when(self.params, ctx):
                continue
            if not tr.force and not tr.has_exit_time and not self._can_preempt(dst_state.priority):
                continue

            if tr.trigger is not None:
                self.params.consume_trigger(tr.trigger)
            self._oneshot_state = None
            self._oneshot_return_state = None
            self._enter_state(dst_state, blend_override=tr.blend_time)
            return

    def _enter_state(
        self,
        new_state: AnimState,
        *,
        blend_override: Optional[float],
        is_initial: bool = False,
    ) -> None:
        old_state = self._current_state
        old_name = old_state.name if old_state is not None else None

        # 退出旧状态
        if old_state is not None:
            if old_state.on_exit is not None:
                old_state.on_exit(self._make_ctx())
            if old_state.clip and old_state.clip.tags:
                tag_src = f"state:{old_state.name}"
                for t in old_state.clip.tags:
                    self.pop_tag(t, source=tag_src, remove_all_from_source=True)

        self._prev_state_name = old_name
        self._current_state = new_state
        self._elapsed_ms = 0.0
        self._progress = 0.0
        self._fired_notifies.clear()

        # 同步切换防抢占控制锁（禁用 hard/PauseUnit，先开阀门再播动作，切回 passthrough 时自动释放）
        raw_lock: LockMode = new_state.lock_mode or "none"
        eff_lock: LockMode = "soft" if raw_lock == "hard" else raw_lock
        self._effective_lock_mode = eff_lock
        self.target.set_control_lock(eff_lock)

        if new_state.passthrough or new_state.clip is None:
            self._active_speed = 1.0
            if not is_initial:
                idle_blend = blend_override if blend_override is not None else BLEND_RETURN_IDLE
                self.target.set_blend_time(idle_blend)
                self._apply_time_scale()
                self.target.reset_animation()
                if self._visual_port is not None:
                    ret_fn = getattr(self._visual_port, "return_to_base", None)
                    if callable(ret_fn):
                        try:
                            ret_fn(self._resolve_visual_entity_id(), True, float(idle_blend))
                        except Exception:
                            pass
        else:
            clip = new_state.clip
            self._progress = clip.start_progress
            self._elapsed_ms = self._progress * float(clip.duration_ms)
            if clip.tags:
                tag_src = f"state:{new_state.name}"
                for t in clip.tags:
                    self.push_tag(t, source=tag_src)

            eff_blend = (
                blend_override
                if blend_override is not None
                else (clip.blend_time if clip.blend_time is not None else BLEND_ENTER_ACTION)
            )
            self.target.set_blend_time(eff_blend)

            self.target.play_clip(clip)

            if callable(clip.speed):
                self._active_speed = max(0.0, float(clip.speed(self._make_ctx())))
            else:
                self._active_speed = max(0.0, float(clip.speed))
            self._apply_time_scale()

            if self._visual_port is not None:
                play_fn = getattr(self._visual_port, "play_anim", None)
                if callable(play_fn):
                    try:
                        play_fn(
                            self._resolve_visual_entity_id(),
                            str(clip.name or ""),
                            int(clip.index if clip.index is not None else -1),
                            float(self.effective_time_scale),
                            float(eff_blend),
                            eff_lock,
                        )
                    except Exception:
                        pass

            # 若起始进度已落入 CANCELABLE 取消窗，立刻将 soft 降级为 managed
            if (
                new_state.cancel_after is not None
                and self._progress >= new_state.cancel_after
                and self._effective_lock_mode == "soft"
            ):
                self.enter_cancelable_window()

            # 若存在 at == 0.0 的事件帧，在进入瞬间即刻触发
            self._dispatch_notifies(clip, 0.0, self._progress, 0)

        enter_ctx = self._make_ctx()
        if new_state.on_enter is not None:
            new_state.on_enter(enter_ctx)

        if not is_initial:
            for fn in list(self._state_listeners):
                fn(enter_ctx, old_name, new_state.name)
            if self.emit_bus_events:
                bus.emit("anim:state_changed", self.target.raw_object, old_name, new_state.name, enter_ctx)

    def _apply_time_scale(self) -> None:
        if not self.is_destroyed:
            eff = self.effective_time_scale
            self.target.set_time_scale(eff)
            if self._visual_port is not None:
                set_spd = getattr(self._visual_port, "set_speed", None)
                if callable(set_spd):
                    try:
                        set_spd(self._resolve_visual_entity_id(), float(eff))
                    except Exception:
                        pass

    def _make_ctx(self, *, dt_ms: int = 0, notify: Optional[AnimNotify] = None) -> AnimContext:
        st = self._current_state
        dur = st.clip.duration_ms if (st is not None and st.clip is not None) else 0
        return AnimContext(
            animator=self,
            target=self.target,
            raw=self.target.raw_object,
            state=st.name if st is not None else "",
            prev_state=self._prev_state_name,
            params=self.params,
            elapsed_ms=self._elapsed_ms,
            duration_ms=dur,
            progress=self._progress,
            dt_ms=dt_ms,
            notify=notify,
        )

    def reset_for_pool(self, entity_id: Optional[int] = None) -> None:
        """单位回收到对象池时原子清洗全部状态并立即休眠（成对清理 managed 与视觉插值，防脏指针）。"""
        if self._destroyed:
            return
        was_hitstop = self._hitstop_remaining_ms > 0.0
        self._hitstop_remaining_ms = 0.0
        self._hitstop_scale = 0.0
        self._paused = False
        self._global_speed = 1.0
        self._active_speed = 1.0
        self._effective_lock_mode = "none"
        self._oneshot_state = None
        self._oneshot_return_state = None
        self.params.clear_triggers()
        self.params.set("is_alive", True)
        self.params.set("is_stunned", False)
        self.params.set("is_moving", False)
        self.params.set("speed", 0.0)
        eid = self._resolve_visual_entity_id(entity_id)
        if self.target.is_valid():
            for tag in list(self._tags.keys()):
                self.target.set_tag(tag, False)
            reset_fn = getattr(self.target, "reset_for_pool", None)
            if callable(reset_fn):
                reset_fn(eid)
            else:
                self.target.set_control_lock("none")
                self.target.set_time_scale(1.0)
        self._tags.clear()
        if self._visual_port is not None:
            clear_fn = getattr(self._visual_port, "clear_unit_visual_state", None)
            if callable(clear_fn):
                try:
                    clear_fn(eid)
                except Exception:
                    pass
        if was_hitstop:
            self._notify_hitstop(False, 0.0)
        init_name = self.graph.initial_state
        if init_name is not None:
            init_st = self.graph.get_state(init_name)
            if init_st is not None:
                self._current_state = init_st
                self._prev_state_name = None
                self._elapsed_ms = 0.0
                self._progress = 0.0
                self._fired_notifies.clear()
                self._active_speed = 1.0
        self._last_eval_version = self.params.version
        animator_manager.sleep(self)

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        # 无论 target.is_valid() 是否已为 False，必须无条件清理底层托管白名单与强引用
        if self.target.is_valid():
            for tag in list(self._tags.keys()):
                self.target.set_tag(tag, False)
            if self._hitstop_remaining_ms > 0.0 or self._paused:
                self.target.set_time_scale(1.0)
        if self._visual_port is not None:
            clear_fn = getattr(self._visual_port, "clear_unit_visual_state", None)
            if callable(clear_fn):
                try:
                    clear_fn(self._resolve_visual_entity_id())
                except Exception:
                    pass
        if hasattr(self.target, "release_native_resources"):
            self.target.release_native_resources()
        self._tags.clear()
        self._notify_listeners.clear()
        self._any_notify_listeners.clear()
        self._state_listeners.clear()
        self._hitstop_listeners.clear()
        self._current_state = None
        self._oneshot_state = None
        self._oneshot_return_state = None
        self._visual_port = None
        self.params.clear_triggers()
        animator_manager.unregister(self)


# =============================================================================
# 5. 全局统一驱动器：AnimatorManager（单一 100Hz / 10ms 帧轮盘驱动，零额外计时器句柄）
# =============================================================================

class AnimatorManager:
    """全局动画状态机调度器（10ms 单时钟对齐，支持 Sleep-on-Passthrough 休眠与确定性排序）。"""

    def __init__(self, tick_interval_ms: int = ANIM_TICK_INTERVAL_MS, sweep_interval_ms: int = 5000) -> None:
        self.tick_interval_ms: int = max(5, int(tick_interval_ms))
        self.sweep_interval_ms: int = max(500, int(sweep_interval_ms))
        self._seq: int = 0
        self._animators: Dict[Any, Animator] = {}
        self._awake: Dict[Any, Animator] = {}
        self._timer: Optional[FrameTimer] = None
        self._sweep_accum_ms: int = 0
        self._total_created: int = 0
        self._total_destroyed: int = 0
        self._total_swept: int = 0

    @property
    def active_count(self) -> int:
        """已注册的动画状态机总数（含休眠）。"""
        return len(self._animators)

    @property
    def awake_count(self) -> int:
        """当前处于唤醒活跃态、参与每帧 Tick 的状态机数量。"""
        return len(self._awake)

    def stats(self) -> Dict[str, int]:
        """返回内存与生命周期监控快照（可接入 m21_diagnostics）。"""
        reg = len(self._animators)
        awk = len(self._awake)
        return {
            "registered": reg,
            "awake": awk,
            "sleeping": max(0, reg - awk),
            "total_created": self._total_created,
            "total_destroyed": self._total_destroyed,
            "total_swept": self._total_swept,
        }

    def is_awake(self, animator: Animator) -> bool:
        return self._awake.get(animator.target.target_id) is animator

    def register(self, animator: Animator) -> None:
        tid = animator.target.target_id
        old = self._animators.get(tid)
        if old is not None and old is not animator:
            old.destroy()
        self._seq += 1
        animator._seq_id = self._seq
        self._total_created += 1
        self._animators[tid] = animator
        if not animator.can_sleep():
            self._awake[tid] = animator
            self._ensure_driver()

    def unregister(self, animator: Animator) -> None:
        tid = animator.target.target_id
        removed = False
        if self._animators.get(tid) is animator:
            self._animators.pop(tid, None)
            removed = True
        if self._awake.get(tid) is animator:
            self._awake.pop(tid, None)
        if removed:
            self._total_destroyed += 1
        self._stop_driver_if_idle()

    def wake(self, animator: Animator) -> None:
        if animator.is_destroyed:
            return
        tid = animator.target.target_id
        if self._animators.get(tid) is not animator:
            return
        if tid not in self._awake:
            self._awake[tid] = animator
            self._ensure_driver()

    def sleep(self, animator: Animator) -> None:
        tid = animator.target.target_id
        if self._awake.get(tid) is animator:
            self._awake.pop(tid, None)
            self._stop_driver_if_idle()

    def sweep_dead(self) -> int:
        """确定性清理所有已失效的休眠/僵尸状态机，防止外部原生销毁导致内存泄漏。"""
        dead = [anim for anim in self._animators.values() if anim.is_destroyed]
        for anim in dead:
            anim.destroy()
            self.unregister(anim)
        self._total_swept += len(dead)
        return len(dead)

    def get(self, target_or_id: Any) -> Optional[Animator]:
        tid = getattr(target_or_id, "handle_id", getattr(target_or_id, "target_id", target_or_id))
        return self._animators.get(tid)

    def reset_for_pool(self, target_or_id: Any) -> bool:
        """按目标或 entity_id 清洗已注册动画机并立即休眠（供对象池复用调用）。"""
        anim = self.get(target_or_id)
        if anim is None or anim.is_destroyed:
            return False
        eid = target_or_id if isinstance(target_or_id, int) else None
        anim.reset_for_pool(entity_id=eid)
        return True

    def _ensure_driver(self) -> None:
        if self._timer is None and self._awake:
            self._timer = timer_loop(self.tick_interval_ms, lambda _t: self.tick(self.tick_interval_ms))

    def _stop_driver_if_idle(self) -> None:
        if not self._awake and self._timer is not None:
            self._timer.remove()
            self._timer = None

    def tick(self, dt_ms: int) -> None:
        # 严格按确定性 _seq_id 顺序推进，杜绝任何客户端间遍历顺序差异
        batch = sorted(self._awake.values(), key=lambda a: a._seq_id)
        for anim in batch:
            if anim.is_destroyed:
                anim.destroy()
                self.unregister(anim)
                continue
            anim.update(dt_ms)
            if anim.can_sleep():
                self.sleep(anim)

        self._sweep_accum_ms += max(0, int(dt_ms))
        if self._sweep_accum_ms >= self.sweep_interval_ms:
            self._sweep_accum_ms = 0
            self.sweep_dead()

    def clear(self) -> None:
        for anim in list(self._animators.values()):
            anim._destroyed = True
            if hasattr(anim.target, "release_native_resources"):
                anim.target.release_native_resources()
        self._animators.clear()
        self._awake.clear()
        self._sweep_accum_ms = 0
        if self._timer is not None:
            self._timer.remove()
            self._timer = None


animator_manager = AnimatorManager(tick_interval_ms=ANIM_TICK_INTERVAL_MS)
_DEFAULT_UNIT_GRAPH: Optional[AnimGraph] = None


def get_default_unit_graph() -> AnimGraph:
    """获取全单位共享的默认 hybrid 不可变蓝图（零重复内存开销）。"""
    global _DEFAULT_UNIT_GRAPH
    if _DEFAULT_UNIT_GRAPH is None:
        _DEFAULT_UNIT_GRAPH = create_hybrid_graph(name="DefaultUnitHybridGraph")
    return _DEFAULT_UNIT_GRAPH


# =============================================================================
# 6. 开箱即用预置蓝图工厂（混合接管 & 全接管）
# =============================================================================

def create_hybrid_graph(
    *,
    name: str = "HybridUnitGraph",
    attack_clip: Optional[AnimClip] = None,
    cast_clip: Optional[AnimClip] = None,
    stun_clip: Optional[AnimClip] = None,
    death_clip: Optional[AnimClip] = None,
) -> AnimGraph:
    """混合接管默认蓝图：平时交由原生引擎，攻击/施法前摇 soft、后摇 CANCELABLE 自动降级 managed。"""
    g = AnimGraph(name, initial_state="native")
    g.state("native", clip=None, priority=0, passthrough=True, lock_mode="none")
    g.state(
        "attack",
        clip=attack_clip
        or AnimClip(
            name="attack",
            duration_ms=650,
            loop=False,
            blend_time=BLEND_ENTER_ACTION,
            queue_next="stand",
        ),
        priority=20,
        cancel_after=0.65,
        lock_mode="soft",
    )
    g.state(
        "cast",
        clip=cast_clip
        or AnimClip(
            name="spell",
            duration_ms=700,
            loop=False,
            blend_time=BLEND_ENTER_ACTION,
            queue_next="stand",
        ),
        priority=30,
        cancel_after=0.75,
        lock_mode="soft",
    )
    g.state(
        "stun",
        clip=stun_clip or AnimClip(name="stand", duration_ms=1000, loop=True, blend_time=BLEND_ENTER_ACTION),
        priority=50,
        interruptible=False,
        lock_mode="managed",
    )
    g.state(
        "death",
        clip=death_clip or AnimClip(name="death", duration_ms=1500, loop=False, blend_time=BLEND_ENTER_ACTION),
        priority=100,
        interruptible=False,
        lock_mode="managed",
    )

    # 业务触发进入覆盖态
    g.any_transition("attack", trigger="attack", priority=20, allow_self=True)
    g.any_transition("cast", trigger="cast", priority=30, allow_self=True)
    g.any_transition("stun", when=lambda p, _: bool(p.get("is_stunned", False)), priority=50)
    g.any_transition("death", when=lambda p, _: not bool(p.get("is_alive", True)), priority=100, force=True)

    # 结束自动归还原生
    g.transition("attack", "native", has_exit_time=True, exit_time=1.0)
    g.transition("cast", "native", has_exit_time=True, exit_time=1.0)
    g.transition("stun", "native", when=lambda p, _: not bool(p.get("is_stunned", False)), force=True)
    g.transition("death", "native", when=lambda p, _: bool(p.get("is_alive", True)), force=True)
    return g


def create_full_action_graph(
    *,
    name: str = "FullActionGraph",
    idle_clip: Optional[AnimClip] = None,
    move_clip: Optional[AnimClip] = None,
    attack_clip: Optional[AnimClip] = None,
    cast_clip: Optional[AnimClip] = None,
    death_clip: Optional[AnimClip] = None,
) -> AnimGraph:
    """全接管动作蓝图：idle/move/attack/cast/death 全部由状态机驱动。"""
    g = AnimGraph(name, initial_state="idle")
    g.state("idle", clip=idle_clip or AnimClip(name="stand", duration_ms=1000, loop=True), priority=0)
    g.state("move", clip=move_clip or AnimClip(name="walk", duration_ms=800, loop=True), priority=10)
    g.state(
        "attack",
        clip=attack_clip or AnimClip(name="attack", duration_ms=650, loop=False),
        priority=20,
        cancel_after=0.65,
    )
    g.state(
        "cast",
        clip=cast_clip or AnimClip(name="spell", duration_ms=700, loop=False),
        priority=30,
        cancel_after=0.75,
    )
    g.state(
        "death",
        clip=death_clip or AnimClip(name="death", duration_ms=1500, loop=False),
        priority=100,
        interruptible=False,
    )

    g.transition("idle", "move", when=lambda p, _: bool(p.get("is_moving", False)))
    g.transition("move", "idle", when=lambda p, _: not bool(p.get("is_moving", False)))
    g.any_transition("attack", trigger="attack", priority=20, allow_self=True)
    g.any_transition("cast", trigger="cast", priority=30, allow_self=True)
    g.any_transition("death", when=lambda p, _: not bool(p.get("is_alive", True)), priority=100, force=True)

    # 后摇取消或自然播完回到 idle/move
    g.transition("attack", "move", when=lambda p, _: bool(p.get("is_moving", False)), priority=10)
    g.transition("attack", "idle", has_exit_time=True, exit_time=1.0)
    g.transition("cast", "move", when=lambda p, _: bool(p.get("is_moving", False)), priority=10)
    g.transition("cast", "idle", has_exit_time=True, exit_time=1.0)
    g.transition("death", "idle", when=lambda p, _: bool(p.get("is_alive", True)), force=True)
    return g


__all__ = [
    "ANIM_TICK_INTERVAL_MS",
    "ActionPhase",
    "AnimBlackboard",
    "AnimClip",
    "AnimContext",
    "AnimGraph",
    "AnimNotify",
    "AnimState",
    "AnimTarget",
    "AnimTransition",
    "Animator",
    "AnimatorManager",
    "BLEND_CANCEL_COMBO",
    "BLEND_ENTER_ACTION",
    "BLEND_RETURN_IDLE",
    "DummyAnimTarget",
    "EffectAnimTarget",
    "HitstopHookFn",
    "LockMode",
    "SpriteFrameAnimTarget",
    "TakeoverMode",
    "UnitAnimTarget",
    "animator_manager",
    "as_anim_target",
    "create_full_action_graph",
    "create_hybrid_graph",
    "get_default_unit_graph",
    "resolve_phase_lock_mode",
]
