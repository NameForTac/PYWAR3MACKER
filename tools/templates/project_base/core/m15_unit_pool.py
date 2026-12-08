"""单位对象池（core.m15_unit_pool，已完全解耦底层引擎）。

设计目标：
- 消除长局 RPG 频繁 CreateUnit / RemoveUnit 导致的魔兽 1.27a 原生内存碎片与句柄抖动。
- 按单位类型 ID（unit_type_id）分桶复用，LIFO 出池，支持按类型设置容量上限（max_per_type）与预热（prewarm）。
- 入池（release）时执行彻底的状态清洗：
  1. 若单位已销毁或已死亡（魔兽普通死亡单位无法复活），直接销毁兜底，绝不把死尸放进池里；
  2. 清理该单位身上的全部 Buff（若有）、属性修饰器、绑定计时器与对象级事件；
  3. 标记 `_in_pool = True`（空间网格与选敌自动跳过）、隐藏、暂停、设为无敌并停泊至安全坐标。
- 出池（acquire）时恢复归属、显形、解除暂停与无敌、满血满蓝、瞬间归位与朝向。
"""

from __future__ import annotations

from typing import Optional

from core.m01_backend import get_backend
from core.m02_event import event_off_all
from core.m05_timer import clear_object_timers
from core.m10_player import Player
from core.m12_unit import Unit
from utils.id_tools import ID2I


class UnitPool:
    """按 unit_type_id 分桶的单位对象池。"""

    def __init__(
        self,
        *,
        max_per_type: int = 64,
        park_x: float = 0.0,
        park_y: float = 0.0,
    ) -> None:
        self.max_per_type: int = max(1, int(max_per_type))
        self.park_x: float = float(park_x)
        self.park_y: float = float(park_y)
        self._buckets: dict[int, list[Unit]] = {}
        self._hits: int = 0
        self._misses: int = 0
        self._recycled: int = 0
        self._discarded: int = 0

    @staticmethod
    def _to_uid(unit_id: int | str) -> int:
        return ID2I(unit_id) if isinstance(unit_id, str) else int(unit_id)

    def acquire(
        self,
        player: Player | int,
        unit_id: int | str,
        x: float,
        y: float,
        facing: float = 270.0,
    ) -> Unit:
        """从对象池获取一个可用单位；池空时自动新建。"""
        uid = self._to_uid(unit_id)
        owner = Player(player)
        backend = get_backend()
        bucket = self._buckets.get(uid)

        while bucket:
            u = bucket.pop()
            if u.is_destroyed or not backend.is_unit_alive(u.game_ref):
                self._discarded += 1
                continue
            # 激活复用单位
            u._death_seq += 1
            u._in_pool = False  # type: ignore[attr-defined]
            u._logic_alive = True
            u.poolable = True
            u.player = owner.game_ref
            backend.set_unit_owner(u.game_ref, owner.game_ref, True)
            backend.set_unit_pathing(u.game_ref, True)
            backend.show_unit(u.game_ref, True)
            backend.pause_unit(u.game_ref, False)
            backend.set_unit_invulnerable(u.game_ref, False)
            backend.reset_unit_animation(u.game_ref)
            anim = getattr(u, "_animator", None)
            if anim is not None and not anim.is_destroyed:
                anim.reset_for_pool()
            u.set_hp_bar_visible(True)
            # 恢复满血满蓝（自动按 10000 固定血蓝条同步 100%）
            u.set("生命", u.get("生命上限"))
            if u.get("魔法上限") > 0.0:
                u.set("魔法", u.get("魔法上限"))
            else:
                backend.set_unit_life(u.game_ref, 10000.0)
            backend.set_unit_xy(u.game_ref, float(x), float(y))
            backend.set_unit_facing(u.game_ref, float(facing))
            self._hits += 1
            return u

        self._misses += 1
        u = Unit.create(owner, uid, x, y, facing)
        u._in_pool = False  # type: ignore[attr-defined]
        u._logic_alive = True
        u.poolable = True
        return u

    def release(self, unit: Unit) -> bool:
        """将存活单位彻底清洗后回收到池中；已死/已销毁/超上限时安全销毁并返回 False。"""
        if unit is None or unit.is_destroyed:
            return False
        if getattr(unit, "_in_pool", False):
            return True

        # 仅当魔兽底层真的死亡时才无法入池；逻辑假死单位底层仍存活，可直接 100% 回收复用！
        backend = get_backend()
        if not backend.is_unit_alive(unit.game_ref):
            self._discarded += 1
            unit.remove()
            return False

        uid = unit.unit_type_id
        bucket = self._buckets.setdefault(uid, [])
        if len(bucket) >= self.max_per_type:
            self._discarded += 1
            unit.remove()
            return False

        # 1. 清理战斗 Buff 与控制状态机/标签（弱耦合，不强制依赖 combat）
        buff_mgr = getattr(unit, "_buff_manager", None)
        if buff_mgr is not None and hasattr(buff_mgr, "clear"):
            buff_mgr.clear()
        state_mgr = getattr(unit, "_state_manager", None)
        if state_mgr is not None and hasattr(state_mgr, "clear"):
            state_mgr.clear()

        # 2. 清理全部属性修饰器并刷新基础状态
        attr_ctx = getattr(unit, "_unit_attr_ctx", None)
        if attr_ctx is not None and getattr(attr_ctx, "modifiers", None):
            for mid in list(attr_ctx.modifiers.keys()):
                attr_ctx.remove_modifier(mid)

        # 3. 清理对象绑定的计时器与事件监听，并将动画状态机重置休眠以供复用
        clear_object_timers(unit)
        event_off_all(unit)
        anim = getattr(unit, "_animator", None)
        if anim is not None and not anim.is_destroyed:
            anim.reset_for_pool()

        # 4. 停泊休眠（标记非存活 + 隐藏 + 暂停 + 无敌 + 移到停泊点）
        unit._logic_alive = False
        unit._in_pool = True  # type: ignore[attr-defined]
        backend.pause_unit(unit.game_ref, True)
        backend.set_unit_invulnerable(unit.game_ref, True)
        backend.show_unit(unit.game_ref, False)
        backend.set_unit_xy(unit.game_ref, self.park_x, self.park_y)

        bucket.append(unit)
        self._recycled += 1
        return True

    def prewarm(self, unit_id: int | str, count: int, *, player: Player | int = 12) -> int:
        """提前预热指定数量单位到池中，消除大波次刷怪时的瞬时卡顿。"""
        uid = self._to_uid(unit_id)
        bucket = self._buckets.setdefault(uid, [])
        need = min(max(0, int(count)), self.max_per_type - len(bucket))
        created = 0
        for _ in range(need):
            u = Unit.create(player, uid, self.park_x, self.park_y, 270.0)
            if self.release(u):
                created += 1
        return created

    def pooled_count(self, unit_id: Optional[int | str] = None) -> int:
        """查询池内休眠单位数量（传 None 返回全部桶总数）。"""
        if unit_id is not None:
            return len(self._buckets.get(self._to_uid(unit_id), ()))
        return sum(len(b) for b in self._buckets.values())

    def drain(self, unit_id: Optional[int | str] = None) -> int:
        """彻底销毁池内休眠单位，释放原生句柄（适合关卡切换后瘦身）。"""
        removed = 0
        if unit_id is not None:
            uid = self._to_uid(unit_id)
            bucket = self._buckets.pop(uid, [])
            for u in bucket:
                u._in_pool = False  # type: ignore[attr-defined]
                u.remove()
                removed += 1
            return removed

        for uid in list(self._buckets.keys()):
            bucket = self._buckets.pop(uid, [])
            for u in bucket:
                u._in_pool = False  # type: ignore[attr-defined]
                u.remove()
                removed += 1
        return removed

    def get_stats(self) -> dict[str, int | float]:
        total = self._hits + self._misses
        hit_rate = (self._hits / total) if total > 0 else 0.0
        return {
            "pooled": self.pooled_count(),
            "buckets": len(self._buckets),
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": round(hit_rate, 4),
            "recycled": self._recycled,
            "discarded": self._discarded,
        }

    def reset_for_test(self) -> None:
        self._buckets.clear()
        self._hits = 0
        self._misses = 0
        self._recycled = 0
        self._discarded = 0


unit_pool = UnitPool(max_per_type=64)

__all__ = ["UnitPool", "unit_pool"]
