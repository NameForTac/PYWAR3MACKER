# -*- coding: utf-8 -*-
"""
战斗内核 08：严格多人同步施法状态机（combat.c08_caster）

核心同步铁律（彻底杜绝联机异步）：
1. 本地 UI / 指示器 / 键盘热键层只负责收集整数 handle_id 与目标坐标，经 `core.m07_sync.sync` 发送 `"skill:cast"`；
2. 所有状态校验、走近、前摇、扣蓝、进冷却、触发 `on_cast`、引导与打断 100% 在同步回调中由 `FrameTimer` 确定性驱动；
3. 严禁任何本地异步层直接扣蓝、改 CD、创单位或触发伤害。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from combat.c07_skill import CastContext, SkillBook, SkillInstance, TargetType
from core.m01_platform import cj, in_war3
from core.m03_game_object import resolve_handle_id
from core.m04_object_manager import ObjectManager
from core.m05_timer import FrameTimer, loop as timer_loop, wait as timer_wait
from core.m07_sync import sync

SKILL_CAST_SYNC_KEY = "skill:cast"


@dataclass
class _ActiveCast:
    ctx: CastContext
    stage: str  # "approach" | "cast_point" | "channel"
    timer: Optional[FrameTimer] = None
    channel_elapsed_ms: int = 0


class SkillCaster:
    """全局同步施法调度器与 4 阶段施法状态机。"""

    def __init__(self) -> None:
        self._installed: bool = False
        self._active: Dict[int, _ActiveCast] = {}
        self._on_cast_executed: Optional[Callable[[CastContext], None]] = None

    def init(self) -> None:
        if self._installed:
            return
        self._installed = True
        sync.on(SKILL_CAST_SYNC_KEY, self._on_sync_cast)

    def reset(self) -> None:
        for uid in list(self._active.keys()):
            self._stop_active(uid, interrupted=False)
        self._active.clear()
        self._installed = False
        self._on_cast_executed = None

    def set_cast_hook(self, fn: Optional[Callable[[CastContext], None]]) -> None:
        """供 HUD 监听：当某单位成功释放技能进入冷却时刷新对应技能格 CD 动画。"""
        self._on_cast_executed = fn

    _det_seq: int = 0

    @classmethod
    def _uid(cls, unit: Any) -> int:
        get_id = getattr(unit, "get_id", None)
        if callable(get_id):
            uid = int(get_id() or 0)
            if uid:
                return uid
        hid = int(getattr(unit, "handle_id", 0) or 0)
        if hid:
            return hid
        det = int(getattr(unit, "_det_sync_uid", 0) or 0)
        if not det:
            cls._det_seq += 1
            det = -cls._det_seq
            try:
                setattr(unit, "_det_sync_uid", det)
            except Exception:
                pass
        return det

    def emit_local_cast(
        self,
        caster_hid: int,
        skill_id: str,
        *,
        tx: float = 0.0,
        ty: float = 0.0,
        target_hid: int = 0,
    ) -> None:
        """本地异步层唯一允许调用的出口：只打包纯基础类型经同步通道广播，零本地状态修改。"""
        self.init()
        sync.send(
            SKILL_CAST_SYNC_KEY,
            {
                "u": int(caster_hid),
                "sid": str(skill_id),
                "tx": round(float(tx), 1),
                "ty": round(float(ty), 1),
                "t": int(target_hid),
            },
        )

    def _on_sync_cast(self, player: Any, data: Any) -> None:
        if not isinstance(data, dict):
            return
        try:
            u_hid = int(data.get("u", 0) or 0)
            skill_id = str(data.get("sid", "") or "")
            tx = float(data.get("tx", 0.0) or 0.0)
            ty = float(data.get("ty", 0.0) or 0.0)
            t_hid = int(data.get("t", 0) or 0)
        except (TypeError, ValueError):
            return
        if not u_hid or not skill_id:
            return
        caster = ObjectManager.get(u_hid)
        if caster is None or getattr(caster, "is_destroyed", False):
            return
        target = ObjectManager.get(t_hid) if t_hid else None
        self.execute_cast(player, caster, skill_id, tx=tx, ty=ty, target=target)

    def execute_cast(
        self,
        player: Any,
        caster: Any,
        skill_id: str,
        *,
        tx: float = 0.0,
        ty: float = 0.0,
        target: Optional[Any] = None,
    ) -> bool:
        """同步层施法入口（可直接用于离线单元测试或同步回调）。"""
        if caster is None or getattr(caster, "is_destroyed", False):
            return False
        alive = caster.is_alive() if callable(getattr(caster, "is_alive", None)) else True
        if not alive:
            return False
        # 多人防作弊归属校验（兼容 Player 对象与魔兽原生 player 句柄）
        owner = getattr(caster, "owner", None)
        if not self._is_same_player(owner, player):
            return False

        book = SkillBook.peek(caster)
        if book is None:
            return False
        inst = book.get(skill_id)
        if inst is None or not inst.is_ready():
            return False
        from combat.c12_state import unit_can_cast

        if self._is_controlled(caster) or not unit_can_cast(caster):
            return False

        # 开关技能：直接同步切换开关状态
        if inst.spec.target_type == TargetType.TOGGLE:
            new_state = not inst.toggled_on
            if new_state and not inst.has_enough_mana():
                return False
            if new_state:
                inst.consume_mana()
            inst.toggled_on = new_state
            inst.start_cooldown()
            ctx = CastContext(caster=caster, skill=inst, player=player, target=target, tx=tx, ty=ty)
            if inst.spec.on_toggle is not None:
                inst.spec.on_toggle(ctx, new_state)
            elif inst.spec.on_cast is not None:
                inst.spec.on_cast(ctx)
            if self._on_cast_executed is not None:
                self._on_cast_executed(ctx)
            return True

        if not inst.has_enough_mana():
            return False

        # 同步层二次校验单位目标合法性（防止网络延迟期间目标死亡/阵营变化或伪造包）
        if inst.spec.target_type == TargetType.UNIT:
            if target is None or not inst.spec.can_target(caster, target):
                return False

        # 单位目标优先取目标当前坐标
        if target is not None and not getattr(target, "is_destroyed", False):
            tx = float(getattr(target, "x", tx))
            ty = float(getattr(target, "y", ty))
        elif inst.spec.target_type == TargetType.INSTANT:
            tx = float(getattr(caster, "x", tx))
            ty = float(getattr(caster, "y", ty))

        ctx = CastContext(caster=caster, skill=inst, player=player, target=target, tx=tx, ty=ty)
        uid = self._uid(caster)
        # 发起新施法时自动打断旧的走近/前摇/引导
        self._stop_active(uid, interrupted=True)

        # 判断是否需要先走近射程
        need_range = inst.spec.target_type in (TargetType.POINT, TargetType.AOE, TargetType.UNIT)
        if need_range and inst.spec.cast_range > 0.0:
            dist = self._dist_to(caster, tx, ty)
            if dist > inst.spec.cast_range:
                self._start_approach(uid, ctx)
                return True

        self._begin_cast_point(uid, ctx)
        return True

    def interrupt(self, caster: Any) -> bool:
        """同步打断指定单位当前的走近/前摇/引导动作。"""
        if caster is None:
            return False
        return self._stop_active(self._uid(caster), interrupted=True)

    def is_casting(self, caster: Any) -> bool:
        return self._uid(caster) in self._active

    def active_skill_id(self, caster: Any) -> Optional[str]:
        """返回单位当前正在前摇或持续引导中的技能 ID（无则返回 None）。"""
        if caster is None:
            return None
        act = self._active.get(self._uid(caster))
        return act.ctx.skill.skill_id if act is not None else None

    def _stop_active(self, uid: int, *, interrupted: bool) -> bool:
        act = self._active.pop(uid, None)
        if act is None:
            return False
        if act.timer is not None:
            act.timer.remove()
            act.timer = None
        if interrupted and act.ctx.skill.spec.on_interrupt is not None:
            try:
                act.ctx.skill.spec.on_interrupt(act.ctx)
            except Exception:
                pass
        return True

    @staticmethod
    def _is_same_player(owner: Any, player: Any) -> bool:
        """兼容 Player 封装对象与魔兽原生 player 句柄的归属比对。"""
        if player is None or owner is None:
            return True
        if owner == player:
            return True
        o_hid = resolve_handle_id(getattr(owner, "game_ref", owner))
        p_hid = resolve_handle_id(getattr(player, "game_ref", player))
        if o_hid and p_hid and o_hid == p_hid:
            return True
        o_id = getattr(owner, "id", None)
        p_id = getattr(player, "id", None)
        if o_id is not None and p_id is not None:
            return o_id == p_id
        return False

    @staticmethod
    def _dist_to(caster: Any, tx: float, ty: float) -> float:
        cx = float(getattr(caster, "x", 0.0) or 0.0)
        cy = float(getattr(caster, "y", 0.0) or 0.0)
        return math.hypot(tx - cx, ty - cy)

    @staticmethod
    def _is_controlled(caster: Any) -> bool:
        try:
            from combat.c02_buff import BuffManager

            bm = BuffManager.of(caster)
            for bf in bm.all():
                tags = getattr(bf.spec, "tags", ()) or ()
                if "stun" in tags or "silence" in tags:
                    return True
        except Exception:
            pass
        return False

    def _start_approach(self, uid: int, ctx: CastContext) -> None:
        act = _ActiveCast(ctx=ctx, stage="approach")
        self._active[uid] = act
        if in_war3() and getattr(ctx.caster, "game_ref", None):
            try:
                t_ref = getattr(ctx.target, "game_ref", None) if ctx.target is not None else None
                if t_ref:
                    cj.IssueTargetOrder(ctx.caster.game_ref, "move", t_ref)
                else:
                    cj.IssuePointOrder(ctx.caster.game_ref, "move", float(ctx.tx), float(ctx.ty))
            except Exception:
                pass

        def _poll(_t: Any = None) -> None:
            if self._active.get(uid) is not act:
                return
            u = ctx.caster
            if u.is_destroyed or not (u.is_alive() if callable(getattr(u, "is_alive", None)) else True):
                self._stop_active(uid, interrupted=True)
                return
            if self._is_controlled(u):
                self._stop_active(uid, interrupted=True)
                return
            if ctx.target is not None:
                if getattr(ctx.target, "is_destroyed", False) or (
                    ctx.skill.spec.target_type == TargetType.UNIT
                    and not ctx.skill.spec.can_target(u, ctx.target)
                ):
                    self._stop_active(uid, interrupted=True)
                    return
                ctx.tx = float(getattr(ctx.target, "x", ctx.tx))
                ctx.ty = float(getattr(ctx.target, "y", ctx.ty))
            if self._dist_to(u, ctx.tx, ctx.ty) <= ctx.skill.spec.cast_range:
                if act.timer is not None:
                    act.timer.remove()
                    act.timer = None
                self._active.pop(uid, None)
                self._begin_cast_point(uid, ctx)

        act.timer = timer_loop(50, _poll)

    def _begin_cast_point(self, uid: int, ctx: CastContext) -> None:
        u = ctx.caster
        spec = ctx.skill.spec
        if in_war3() and getattr(u, "game_ref", None):
            try:
                if spec.target_type in (TargetType.POINT, TargetType.AOE, TargetType.UNIT):
                    cx = float(getattr(u, "x", 0.0) or 0.0)
                    cy = float(getattr(u, "y", 0.0) or 0.0)
                    deg = math.degrees(math.atan2(ctx.ty - cy, ctx.tx - cx))
                    cj.SetUnitFacing(u.game_ref, deg)
                if spec.cast_point_ms > 0 or spec.channel_ms > 0:
                    cj.IssueImmediateOrder(u.game_ref, "stop")
            except Exception:
                pass

        if spec.animation:
            anim = getattr(u, "animator", None)
            if anim is None and callable(getattr(u, "ensure_animator", None)):
                anim = u.ensure_animator()
            if anim is not None and not getattr(anim, "is_destroyed", True):
                from core.m23_animator import AnimClip

                dur_ms = max(300, int(spec.cast_point_ms or 0) + int(spec.channel_ms or 0))
                anim.play_oneshot(
                    AnimClip(name=str(spec.animation), duration_ms=dur_ms, loop=False, queue_next="stand"),
                    priority=30,
                )

        if spec.cast_point_ms <= 0:
            self._fire_effect(uid, ctx)
            return

        act = _ActiveCast(ctx=ctx, stage="cast_point")
        self._active[uid] = act

        def _on_ready(_t: Any = None) -> None:
            if self._active.get(uid) is not act:
                return
            self._active.pop(uid, None)
            if u.is_destroyed or not (u.is_alive() if callable(getattr(u, "is_alive", None)) else True):
                return
            if self._is_controlled(u):
                if spec.on_interrupt is not None:
                    spec.on_interrupt(ctx)
                return
            if spec.target_type == TargetType.UNIT and (
                ctx.target is None or not spec.can_target(u, ctx.target)
            ):
                if spec.on_interrupt is not None:
                    spec.on_interrupt(ctx)
                return
            self._fire_effect(uid, ctx)

        act.timer = timer_wait(int(spec.cast_point_ms), _on_ready)

    def _fire_effect(self, uid: int, ctx: CastContext) -> None:
        inst = ctx.skill
        spec = inst.spec
        if not inst.is_ready() or not inst.has_enough_mana():
            return
        inst.consume_mana()
        inst.start_cooldown()
        from core.m01_platform import log_debug

        log_debug(
            f"[SkillExec] 同步生效: [{spec.name}] ({spec.target_type.value}) "
            f"tx={ctx.tx:.1f} ty={ctx.ty:.1f} target={'有' if ctx.target is not None else '无'}"
        )
        if spec.on_cast is not None:
            spec.on_cast(ctx)
        if self._on_cast_executed is not None:
            self._on_cast_executed(ctx)

        if spec.channel_ms > 0:
            act = _ActiveCast(ctx=ctx, stage="channel", channel_elapsed_ms=0)
            self._active[uid] = act
            tick_ms = max(50, int(spec.channel_tick_ms or 250))

            def _on_tick(_t: Any = None) -> None:
                if self._active.get(uid) is not act:
                    return
                u = ctx.caster
                if u.is_destroyed or not (u.is_alive() if callable(getattr(u, "is_alive", None)) else True) or self._is_controlled(u):
                    self._stop_active(uid, interrupted=True)
                    return
                act.channel_elapsed_ms += tick_ms
                if spec.on_channel_tick is not None:
                    spec.on_channel_tick(ctx)
                if act.channel_elapsed_ms >= spec.channel_ms:
                    self._stop_active(uid, interrupted=False)

            act.timer = timer_loop(tick_ms, _on_tick)


# 全局单例
skill_caster = SkillCaster()
