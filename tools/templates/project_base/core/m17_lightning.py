"""闪电效果核心对象（core.m17_lightning，零底层耦合）。

功能：
- 内置常用魔兽 1.27a 闪电代码常量 LightningType（闪电链、死亡一指、叉状闪电、生命汲取、医疗波、灵魂锁链等）。
- 支持静态两点闪电 Lightning.create(...) 与限时自动销毁。
- 支持双单位实时追踪闪电 Lightning.create_between(code, unit_a, unit_b, duration_ms=..., follow=True)，
  任一单位假死/销毁或到期自动清理。
- 支持 set_color(r, g, b, a) 与平滑淡出 fade_out(duration_ms)。
"""

from __future__ import annotations

from typing import Any, Optional

from core.m01_backend import get_backend
from core.m03_game_object import GameObject
from core.m04_object_manager import ObjectManager
from core.m05_timer import FrameTimer, loop as timer_loop, wait as timer_wait


class LightningType:
    """魔兽 1.27a 常用闪电四字码常量。"""

    CHAIN_PRIMARY = "CLPB"    # 闪电链（主）
    CHAIN_SECONDARY = "CLSB"  # 闪电链（次）
    DRAIN = "DRAB"            # 吸取（生命+魔法）
    DRAIN_LIFE = "DRAL"       # 生命汲取
    DRAIN_MANA = "DRAM"       # 魔法汲取
    FINGER_OF_DEATH = "AFOD"  # 死亡一指
    FORKED = "FORK"           # 叉状闪电
    HEALING_WAVE_PRIMARY = "HWPB"    # 医疗波（主）
    HEALING_WAVE_SECONDARY = "HWSB"  # 医疗波（次）
    MAGIC_LEASH = "LEAS"      # 魔法枷锁
    MANA_BURN = "MBUR"        # 法力燃烧
    MANA_FLARE = "MFPB"       # 魔法火焰
    SPIRIT_LINK = "SPLK"      # 灵魂锁链


class Lightning(GameObject):
    """闪电效果对象封装（托管至 ObjectManager，幂等 destroy）。"""

    def __init__(self, lightning_ref: Any, code: str, check_visibility: bool = True) -> None:
        super().__init__(lightning_ref)
        self.code: str = code
        self.check_visibility: bool = bool(check_visibility)
        self._color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
        self._follow_timer: Optional[FrameTimer] = None
        self._expire_timer: Optional[FrameTimer] = None
        self._fade_timer: Optional[FrameTimer] = None
        ObjectManager.register(self)

    @classmethod
    def create(
        cls,
        code: str,
        x1: float,
        y1: float,
        z1: float,
        x2: float,
        y2: float,
        z2: float,
        *,
        check_visibility: bool = True,
        duration_ms: int = 0,
    ) -> "Lightning":
        """在三维坐标 (x1,y1,z1) 与 (x2,y2,z2) 之间创建闪电；duration_ms > 0 时到期自动销毁。"""
        ref = get_backend().create_lightning(code, check_visibility, x1, y1, z1, x2, y2, z2)
        obj = cls(ref, code=code, check_visibility=check_visibility)
        if duration_ms > 0:
            obj._expire_timer = timer_wait(duration_ms, lambda _: obj.destroy())
        return obj

    @classmethod
    def create_between(
        cls,
        code: str,
        unit_a: Any,
        unit_b: Any,
        *,
        z_offset_a: float = 60.0,
        z_offset_b: float = 60.0,
        duration_ms: int = 500,
        follow: bool = True,
        tick_ms: int = 30,
        check_visibility: bool = True,
    ) -> "Lightning":
        """在两个单位之间创建闪电，可选实时跟随移动并在任一方死亡/销毁或到期时自动清理。"""
        x1, y1 = unit_a.get_position()
        x2, y2 = unit_b.get_position()
        obj = cls.create(
            code,
            x1, y1, z_offset_a,
            x2, y2, z_offset_b,
            check_visibility=check_visibility,
            duration_ms=duration_ms,
        )

        if follow:
            def _sync_pos(_: FrameTimer) -> None:
                if obj.is_destroyed:
                    return
                if unit_a.is_destroyed or unit_b.is_destroyed or not unit_a.is_alive() or not unit_b.is_alive():
                    obj.destroy()
                    return
                ax, ay = unit_a.get_position()
                bx, by = unit_b.get_position()
                obj.move(ax, ay, z_offset_a, bx, by, z_offset_b)

            obj._follow_timer = timer_loop(max(10, int(tick_ms)), _sync_pos)

        return obj

    def move(self, x1: float, y1: float, z1: float, x2: float, y2: float, z2: float) -> bool:
        if self.is_destroyed:
            return False
        return get_backend().move_lightning(self.game_ref, self.check_visibility, x1, y1, z1, x2, y2, z2)

    def set_color(self, r: float, g: float, b: float, a: float = 1.0) -> bool:
        """设置闪电 RGBA 颜色（各分量取值 0.0 ~ 1.0）。"""
        if self.is_destroyed:
            return False
        self._color = (float(r), float(g), float(b), float(a))
        return get_backend().set_lightning_color(self.game_ref, r, g, b, a)

    def fade_out(self, duration_ms: int = 300, *, step_ms: int = 30) -> None:
        """在 duration_ms 毫秒内将闪电透明度平滑渐变至 0 后自动销毁。"""
        if self.is_destroyed:
            return
        dur = max(10, int(duration_ms))
        step = max(10, int(step_ms))
        r, g, b, start_a = self._color
        elapsed = {"ms": 0}

        if self._fade_timer is not None:
            self._fade_timer.remove()

        def _tick(_: FrameTimer) -> None:
            if self.is_destroyed:
                return
            elapsed["ms"] += step
            remain = max(0.0, 1.0 - elapsed["ms"] / dur)
            self.set_color(r, g, b, start_a * remain)
            if elapsed["ms"] >= dur:
                self.destroy()

        self._fade_timer = timer_loop(step, _tick)

    def _cancel_timers(self) -> None:
        if self._follow_timer is not None:
            self._follow_timer.remove()
            self._follow_timer = None
        if self._expire_timer is not None:
            self._expire_timer.remove()
            self._expire_timer = None
        if self._fade_timer is not None:
            self._fade_timer.remove()
            self._fade_timer = None

    def _on_destroy(self) -> None:
        self._cancel_timers()
        get_backend().destroy_lightning(self.game_ref)


class LightningPool:
    """按闪电四字码（CLPB/AFOD/FORK 等）分桶的闪电对象池与并发限流器。"""

    def __init__(
        self,
        *,
        max_per_type: int = 24,
        max_active: int = 64,
        park_x: float = 0.0,
        park_y: float = 0.0,
        park_z: float = -500.0,
    ) -> None:
        self.max_per_type: int = max(1, int(max_per_type))
        self.max_active: int = max(1, int(max_active))
        self.park_x: float = float(park_x)
        self.park_y: float = float(park_y)
        self.park_z: float = float(park_z)

        self._buckets: dict[str, list[Lightning]] = {}
        self._active_ids: set[int] = set()
        self._hits: int = 0
        self._misses: int = 0
        self._recycled: int = 0
        self._discarded: int = 0
        self._throttled: int = 0

    def acquire(
        self,
        code: str,
        x1: float,
        y1: float,
        z1: float,
        x2: float,
        y2: float,
        z2: float,
        *,
        duration_ms: int = 0,
        color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
        force: bool = False,
    ) -> Optional[Lightning]:
        """从池中获取闪电（到期后自动回池而非销毁；触发上限时返回 None）。"""
        if not force and len(self._active_ids) >= self.max_active:
            self._throttled += 1
            return None

        bucket = self._buckets.get(code)
        obj: Optional[Lightning] = None
        while bucket:
            cand = bucket.pop()
            if cand.is_destroyed:
                self._discarded += 1
                continue
            cand._in_pool = False  # type: ignore[attr-defined]
            cand.move(x1, y1, z1, x2, y2, z2)
            cand.set_color(*color)
            obj = cand
            self._hits += 1
            break

        if obj is None:
            obj = Lightning.create(code, x1, y1, z1, x2, y2, z2, duration_ms=0)
            obj._in_pool = False  # type: ignore[attr-defined]
            obj.set_color(*color)
            self._misses += 1

        self._active_ids.add(obj.handle_id)
        if duration_ms > 0:
            obj._expire_timer = timer_wait(duration_ms, lambda _: self.release(obj))
        return obj

    def acquire_between(
        self,
        code: str,
        unit_a: Any,
        unit_b: Any,
        *,
        z_offset_a: float = 60.0,
        z_offset_b: float = 60.0,
        duration_ms: int = 400,
        follow: bool = True,
        tick_ms: int = 30,
        color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
        force: bool = False,
    ) -> Optional[Lightning]:
        """池化创建双单位追踪闪电（闪电链/汲取/锁链），任一方死亡或到期自动回池。"""
        x1, y1 = unit_a.get_position()
        x2, y2 = unit_b.get_position()
        obj = self.acquire(
            code,
            x1, y1, z_offset_a,
            x2, y2, z_offset_b,
            duration_ms=duration_ms,
            color=color,
            force=force,
        )
        if obj is None:
            return None

        if follow:
            def _sync_pos(_: FrameTimer) -> None:
                if obj.is_destroyed or getattr(obj, "_in_pool", False):
                    return
                if unit_a.is_destroyed or unit_b.is_destroyed or not unit_a.is_alive() or not unit_b.is_alive():
                    self.release(obj)
                    return
                ax, ay = unit_a.get_position()
                bx, by = unit_b.get_position()
                obj.move(ax, ay, z_offset_a, bx, by, z_offset_b)

            obj._follow_timer = timer_loop(max(10, int(tick_ms)), _sync_pos)
        return obj

    def release(self, obj: Optional[Lightning]) -> bool:
        """清洗计时器、透明度置 0 并停泊回池；超出容量上限时销毁。"""
        if obj is None or obj.is_destroyed:
            return False
        self._active_ids.discard(obj.handle_id)
        if getattr(obj, "_in_pool", False):
            return True

        obj._cancel_timers()
        bucket = self._buckets.setdefault(obj.code, [])
        if len(bucket) >= self.max_per_type:
            self._discarded += 1
            obj.destroy()
            return False

        obj._in_pool = True  # type: ignore[attr-defined]
        obj.set_color(1.0, 1.0, 1.0, 0.0)
        obj.move(self.park_x, self.park_y, self.park_z, self.park_x, self.park_y, self.park_z)
        bucket.append(obj)
        self._recycled += 1
        return True

    def pooled_count(self, code: Optional[str] = None) -> int:
        if code is not None:
            return len(self._buckets.get(code, ()))
        return sum(len(b) for b in self._buckets.values())

    def drain(self, code: Optional[str] = None) -> int:
        removed = 0
        if code is not None:
            for obj in self._buckets.pop(code, []):
                obj._in_pool = False  # type: ignore[attr-defined]
                obj.destroy()
                removed += 1
            return removed
        for c in list(self._buckets.keys()):
            for obj in self._buckets.pop(c, []):
                obj._in_pool = False  # type: ignore[attr-defined]
                obj.destroy()
                removed += 1
        return removed

    def get_stats(self) -> dict[str, int | float]:
        total = self._hits + self._misses
        return {
            "active": len(self._active_ids),
            "pooled": self.pooled_count(),
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": round(self._hits / total, 4) if total > 0 else 0.0,
            "recycled": self._recycled,
            "discarded": self._discarded,
            "throttled": self._throttled,
        }

    def reset_for_test(self) -> None:
        self._buckets.clear()
        self._active_ids.clear()
        self._hits = 0
        self._misses = 0
        self._recycled = 0
        self._discarded = 0
        self._throttled = 0


lightning_pool = LightningPool(max_per_type=24, max_active=64)

__all__ = ["Lightning", "LightningPool", "LightningType", "lightning_pool"]
