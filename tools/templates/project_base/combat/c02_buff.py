"""战斗内核 02：Buff / 状态系统（combat.c02_buff）。

设计要点：
- 基于 core.m05_timer 的 uwait / uloop 驱动，单位销毁时自动清理，零泄漏、100% 联机同步。
- 支持叠层（max_stacks）、三种叠加策略：
  * "refresh"：叠加层数并刷新持续时间
  * "replace"：重置层数并覆盖持续时间
  * "keep"：已存在时不刷新时长（可选仍叠层）
- 支持按层数自动乘算属性修饰器（modifiers），通过 combat.c01_attribute 挂载，Buff 结束精准扣回。
- 支持周期触发（interval_ms + on_tick，用于 DOT/HOT）、自动挂接/销毁绑定 Effect、正负面驱散（dispel）。
- 完全剥离底层平台原生 Buff 硬绑定，图标与剩余时间提示统一通过可选 `IFeedbackUIPort.update_buff_icon` 输出。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Literal, Optional

from core.m02_event import bus
from core.m05_timer import FrameTimer, clock as game_clock_ms, uloop, uwait
from core.m14_effect import Effect

if TYPE_CHECKING:
    from core.m12_unit import Unit

BuffPolarity = Literal["positive", "negative", "neutral"]
StackPolicy = Literal["refresh", "replace", "keep"]

_DEFAULT_FEEDBACK_PORT: Any = None


def set_default_feedback_port(port: Any) -> None:
    """设置全局默认 Buff 图标反馈端口（兼容 `IFeedbackUIPort.update_buff_icon`）。"""
    global _DEFAULT_FEEDBACK_PORT
    _DEFAULT_FEEDBACK_PORT = port


def get_default_feedback_port() -> Any:
    """获取当前全局默认 Buff 图标反馈端口。"""
    return _DEFAULT_FEEDBACK_PORT


def _resolve_entity_id(unit: Any) -> int:
    for attr in ("entity_id", "handle_id"):
        val = getattr(unit, attr, None)
        if isinstance(val, int) and val != 0:
            return val
    return id(unit)


@dataclass
class BuffSpec:
    """Buff 模板定义。"""

    buff_id: str
    name: str = ""
    duration_ms: int = 0  # <= 0 表示永久 Buff
    polarity: BuffPolarity = "neutral"
    max_stacks: int = 1
    stack_policy: StackPolicy = "refresh"
    interval_ms: int = 0  # > 0 时按周期调用 on_tick
    modifiers: dict[str, float] = field(default_factory=dict)  # 每层提供的属性词条
    states: tuple[str, ...] = ()  # 挂载的控制状态（如 UnitState.STUN / SILENCE / UNSTOPPABLE）
    tags: tuple[str, ...] = ()    # 挂载的通用标签（如 "boss", "burning"）
    effect_model: str = ""
    attach_point: str = "origin"

    on_apply: Optional[Callable[["BuffInstance"], None]] = None
    on_tick: Optional[Callable[["BuffInstance"], None]] = None
    on_stack_change: Optional[Callable[["BuffInstance", int, int], None]] = None
    on_remove: Optional[Callable[["BuffInstance"], None]] = None


class BuffInstance:
    """挂载在具体单位上的 Buff 运行时实例。"""

    def __init__(
        self,
        unit: "Unit",
        spec: BuffSpec,
        *,
        source: Optional["Unit"] = None,
        stacks: int = 1,
        duration_ms: Optional[int] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> None:
        self.unit = unit
        self.spec = spec
        self.source = source
        self.stacks: int = max(1, min(spec.max_stacks, int(stacks)))
        self.duration_ms: int = spec.duration_ms if duration_ms is None else int(duration_ms)
        self.extra: dict[str, Any] = dict(extra) if extra else {}
        self.start_ms: int = game_clock_ms()
        self.removed: bool = False

        self._modifier_id: Optional[str] = None
        self._effect: Optional[Effect] = None
        self._expire_timer: Optional[FrameTimer] = None
        self._tick_timer: Optional[FrameTimer] = None
        self._states_mounted: bool = False

    @property
    def buff_id(self) -> str:
        return self.spec.buff_id

    @property
    def target(self) -> "Unit":
        """目标单位别名（与 self.unit 等价）。"""
        return self.unit

    @property
    def remaining_ms(self) -> int:
        if self.removed:
            return 0
        if self.duration_ms <= 0:
            return -1
        if self._expire_timer is not None:
            return self._expire_timer.get_remaining()
        return max(0, (self.start_ms + self.duration_ms) - game_clock_ms())

    def _apply_modifiers(self) -> None:
        if self.spec.modifiers:
            scaled = {k: v * self.stacks for k, v in self.spec.modifiers.items()}
            self._modifier_id = self.unit.add_modifier(
                scaled,
                source=f"buff:{self.buff_id}",
                modifier_id=self._modifier_id,
            )
        if (self.spec.states or self.spec.tags) and not self._states_mounted:
            from combat.c12_state import StateManager

            sm = StateManager.of(self.unit)
            src_key = f"buff:{self.buff_id}"
            for st in self.spec.states:
                sm.add_state(st, source=src_key)
            for tg in self.spec.tags:
                sm.add_tag(tg, source=src_key)
            self._states_mounted = True

    def _clear_modifiers(self) -> None:
        if self._modifier_id is not None:
            self.unit.remove_modifier(self._modifier_id)
            self._modifier_id = None
        if self._states_mounted:
            from combat.c12_state import StateManager

            sm = StateManager.get_readonly(self.unit)
            if sm is not None:
                sm.remove_by_source(f"buff:{self.buff_id}")
            self._states_mounted = False

    def _start_timers(self, manager: "BuffManager") -> None:
        if self.duration_ms > 0:
            if self._expire_timer is not None:
                self._expire_timer.remove()
            self.start_ms = game_clock_ms()
            self._expire_timer = uwait(self.unit, self.duration_ms, lambda _: manager.remove(self.buff_id))

        if self.spec.interval_ms > 0 and self.spec.on_tick is not None and self._tick_timer is None:
            self._tick_timer = uloop(self.unit, self.spec.interval_ms, lambda _: self._do_tick(manager))

    def _do_tick(self, manager: Optional["BuffManager"] = None) -> None:
        if self.removed or self.unit.is_destroyed:
            return
        if self.spec.on_tick is not None:
            self.spec.on_tick(self)
        if manager is not None and not self.removed:
            manager._emit_buff_icon(self.buff_id, self.remaining_ms, self.stacks)

    def _attach_visual(self) -> None:
        if self.spec.effect_model and self._effect is None:
            self._effect = Effect.create_target(
                self.spec.effect_model,
                self.unit,
                self.spec.attach_point,
            )

    def _cleanup(self) -> None:
        if self._expire_timer is not None:
            self._expire_timer.remove()
            self._expire_timer = None
        if self._tick_timer is not None:
            self._tick_timer.remove()
            self._tick_timer = None
        if self._effect is not None:
            self._effect.destroy()
            self._effect = None
        self._clear_modifiers()


class BuffManager:
    """挂载在单位上的 Buff 管理器。"""

    def __init__(self, unit: "Unit", *, feedback_port: Any = None) -> None:
        self.unit = unit
        self._feedback_port: Any = feedback_port
        self._buffs: dict[str, BuffInstance] = {}

    def set_feedback_port(self, port: Any) -> None:
        """绑定可选 UI 反馈端口（兼容 `IFeedbackUIPort.update_buff_icon`）。"""
        self._feedback_port = port

    def _emit_buff_icon(self, buff_id: str, remaining_ms: int, stacks: int) -> None:
        port = self._feedback_port if self._feedback_port is not None else _DEFAULT_FEEDBACK_PORT
        if port is None:
            return
        fn = getattr(port, "update_buff_icon", None)
        if not callable(fn):
            return
        try:
            fn(_resolve_entity_id(self.unit), str(buff_id), int(remaining_ms), int(stacks))
        except Exception:
            pass

    def add(
        self,
        spec: BuffSpec,
        *,
        source: Optional["Unit"] = None,
        stacks: int = 1,
        duration_ms: Optional[int] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> Optional[BuffInstance]:
        if self.unit.is_destroyed:
            return None

        existing = self._buffs.get(spec.buff_id)
        if existing is not None and not existing.removed:
            old_stacks = existing.stacks
            if spec.stack_policy == "replace":
                new_stacks = max(1, min(spec.max_stacks, int(stacks)))
                existing.duration_ms = spec.duration_ms if duration_ms is None else int(duration_ms)
                existing._start_timers(self)
            elif spec.stack_policy == "refresh":
                new_stacks = min(spec.max_stacks, old_stacks + max(1, int(stacks)))
                if duration_ms is not None:
                    existing.duration_ms = int(duration_ms)
                existing._start_timers(self)
            else:  # "keep"
                new_stacks = min(spec.max_stacks, old_stacks + max(1, int(stacks)))

            if source is not None:
                existing.source = source
            if extra:
                existing.extra.update(extra)
            if new_stacks != old_stacks:
                existing.stacks = new_stacks
                existing._apply_modifiers()
                if spec.on_stack_change is not None:
                    spec.on_stack_change(existing, old_stacks, new_stacks)
            self._emit_buff_icon(existing.buff_id, existing.remaining_ms, existing.stacks)
            return existing

        inst = BuffInstance(
            self.unit,
            spec,
            source=source,
            stacks=stacks,
            duration_ms=duration_ms,
            extra=extra,
        )
        self._buffs[spec.buff_id] = inst
        inst._apply_modifiers()
        inst._attach_visual()
        inst._start_timers(self)
        self._emit_buff_icon(inst.buff_id, inst.remaining_ms, inst.stacks)

        if spec.on_apply is not None:
            spec.on_apply(inst)
        bus.emit("buff:apply", self.unit, inst)
        return inst

    def remove(self, buff_id: str) -> bool:
        inst = self._buffs.pop(buff_id, None)
        if inst is None or inst.removed:
            return False
        inst.removed = True
        inst._cleanup()
        self._emit_buff_icon(inst.buff_id, 0, 0)
        if inst.spec.on_remove is not None:
            inst.spec.on_remove(inst)
        bus.emit("buff:remove", self.unit, inst)
        return True

    def get(self, buff_id: str) -> Optional[BuffInstance]:
        inst = self._buffs.get(buff_id)
        return None if (inst is None or inst.removed) else inst

    def has(self, buff_id: str) -> bool:
        return self.get(buff_id) is not None

    def get_stacks(self, buff_id: str) -> int:
        inst = self.get(buff_id)
        return inst.stacks if inst is not None else 0

    def all(self) -> list[BuffInstance]:
        return [b for b in self._buffs.values() if not b.removed]

    def dispel(self, polarity: BuffPolarity = "negative", count: int = 0) -> int:
        """驱散指定极性的 Buff；count <= 0 表示驱散全部匹配项，返回驱散数量。"""
        targets = [bid for bid, b in self._buffs.items() if not b.removed and b.spec.polarity == polarity]
        if count > 0:
            targets = targets[:count]
        removed = 0
        for bid in targets:
            if self.remove(bid):
                removed += 1
        return removed

    def clear(self) -> int:
        """清空单位身上的全部 Buff（单位死亡/销毁时调用）。"""
        ids = list(self._buffs.keys())
        removed = 0
        for bid in ids:
            if self.remove(bid):
                removed += 1
        return removed


def get_buffs(unit: "Unit") -> BuffManager:
    """获取或初始化单位的 BuffManager。"""
    mgr = getattr(unit, "_buff_manager", None)
    if mgr is None:
        mgr = BuffManager(unit)
        unit._buff_manager = mgr
    return mgr


BuffManager.of = staticmethod(get_buffs)  # type: ignore[attr-defined]

__all__ = [
    "BuffInstance",
    "BuffManager",
    "BuffPolarity",
    "BuffSpec",
    "StackPolicy",
    "get_buffs",
    "get_default_feedback_port",
    "set_default_feedback_port",
]
