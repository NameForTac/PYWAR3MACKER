"""特效对象池与同屏节流器（core.m16_effect_pool，零底层耦合）。

设计目标：
1. 按模型路径分桶复用 Effect（acquire / release），入池时隐藏并移至地下停泊点，避免高频创建/销毁句柄抖动。
2. 同屏并发上限（max_active）与单模型短时节流（min_interval_ms）：
   在 300 怪弹幕同时爆炸等极端场景下优雅限流，防止 D3D9 粒子渲染过载掉帧。
3. 全部基于逻辑时钟 core.m05_timer.clock()，100% 联机确定性。
"""

from __future__ import annotations

from typing import Optional

from core.m05_timer import clock as game_clock_ms, wait as timer_wait
from core.m14_effect import Effect


class EffectPool:
    """按模型路径分桶的特效对象池与节流器。"""

    def __init__(
        self,
        *,
        max_per_model: int = 32,
        max_active: int = 120,
        default_min_interval_ms: int = 0,
        park_x: float = 0.0,
        park_y: float = 0.0,
        park_z: float = -500.0,
    ) -> None:
        self.max_per_model: int = max(1, int(max_per_model))
        self.max_active: int = max(1, int(max_active))
        self.default_min_interval_ms: int = max(0, int(default_min_interval_ms))
        self.park_x: float = float(park_x)
        self.park_y: float = float(park_y)
        self.park_z: float = float(park_z)

        self._buckets: dict[str, list[Effect]] = {}
        self._active_ids: set[int] = set()
        self._last_play_ms: dict[str, int] = {}

        self._hits: int = 0
        self._misses: int = 0
        self._recycled: int = 0
        self._discarded: int = 0
        self._throttled: int = 0

    def _can_spawn(self, model: str, *, min_interval_ms: Optional[int], force: bool) -> bool:
        if force:
            return True
        if len(self._active_ids) >= self.max_active:
            self._throttled += 1
            return False
        interval = self.default_min_interval_ms if min_interval_ms is None else int(min_interval_ms)
        if interval > 0:
            now = game_clock_ms()
            last = self._last_play_ms.get(model, -999999)
            if (now - last) < interval:
                self._throttled += 1
                return False
            self._last_play_ms[model] = now
        return True

    def acquire(
        self,
        model: str,
        x: float,
        y: float,
        *,
        z: float = 0.0,
        scale: float = 1.0,
        yaw: float = 0.0,
        min_interval_ms: Optional[int] = None,
        force: bool = False,
    ) -> Optional[Effect]:
        """从池中获取特效（命中节流/上限时返回 None；传 force=True 可跳过节流）。"""
        if not model or not self._can_spawn(model, min_interval_ms=min_interval_ms, force=force):
            return None

        bucket = self._buckets.get(model)
        while bucket:
            eff = bucket.pop()
            if eff.is_destroyed:
                self._discarded += 1
                continue
            eff._in_pool = False  # type: ignore[attr-defined]
            eff.set_position(x, y, z)
            eff.set_scale(scale)
            if yaw != 0.0:
                eff.set_rotation(yaw=yaw)
            eff.set_hidden(False)
            eff.play_animation("birth")
            self._active_ids.add(eff.handle_id)
            self._hits += 1
            return eff

        eff = Effect.create(model, x, y, z=z, scale=scale)
        eff._in_pool = False  # type: ignore[attr-defined]
        if yaw != 0.0:
            eff.set_rotation(yaw=yaw)
        self._active_ids.add(eff.handle_id)
        self._misses += 1
        return eff

    def release(self, eff: Optional[Effect]) -> bool:
        """归还特效到池中；已销毁或超出单模型容量上限时安全销毁。"""
        if eff is None or eff.is_destroyed:
            return False
        self._active_ids.discard(eff.handle_id)
        if getattr(eff, "_in_pool", False):
            return True

        model = eff.model_name
        bucket = self._buckets.setdefault(model, [])
        if not model or len(bucket) >= self.max_per_model:
            self._discarded += 1
            eff.destroy()
            return False

        eff._in_pool = True  # type: ignore[attr-defined]
        eff.set_hidden(True)
        eff.set_scale(0.01)
        eff.set_position(self.park_x, self.park_y, self.park_z)
        bucket.append(eff)
        self._recycled += 1
        return True

    def play_once(
        self,
        model: str,
        x: float,
        y: float,
        *,
        duration_ms: int = 500,
        z: float = 0.0,
        scale: float = 1.0,
        min_interval_ms: Optional[int] = None,
        force: bool = False,
    ) -> Optional[Effect]:
        """池化播放一次性特效：受同屏上限与短时节流保护，到期自动归还入池。"""
        eff = self.acquire(
            model, x, y,
            z=z, scale=scale,
            min_interval_ms=min_interval_ms,
            force=force,
        )
        if eff is None:
            return None
        dur = max(20, int(duration_ms))
        timer_wait(dur, lambda _: self.release(eff))
        return eff

    def prewarm(self, model: str, count: int) -> int:
        """预先创建指定数量特效停泊入池。"""
        bucket = self._buckets.setdefault(model, [])
        need = min(max(0, int(count)), self.max_per_model - len(bucket))
        created = 0
        for _ in range(need):
            eff = Effect.create(model, self.park_x, self.park_y, z=self.park_z, scale=0.01)
            if self.release(eff):
                created += 1
        return created

    def pooled_count(self, model: Optional[str] = None) -> int:
        if model is not None:
            return len(self._buckets.get(model, ()))
        return sum(len(b) for b in self._buckets.values())

    @property
    def active_count(self) -> int:
        return len(self._active_ids)

    def drain(self, model: Optional[str] = None) -> int:
        """销毁池内休眠特效，释放原生句柄。"""
        removed = 0
        if model is not None:
            for eff in self._buckets.pop(model, []):
                eff._in_pool = False  # type: ignore[attr-defined]
                eff.destroy()
                removed += 1
            return removed
        for m in list(self._buckets.keys()):
            for eff in self._buckets.pop(m, []):
                eff._in_pool = False  # type: ignore[attr-defined]
                eff.destroy()
                removed += 1
        return removed

    def get_stats(self) -> dict[str, int | float]:
        total = self._hits + self._misses
        return {
            "active": len(self._active_ids),
            "pooled": self.pooled_count(),
            "buckets": len(self._buckets),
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
        self._last_play_ms.clear()
        self._hits = 0
        self._misses = 0
        self._recycled = 0
        self._discarded = 0
        self._throttled = 0


effect_pool = EffectPool(max_per_model=32, max_active=120, default_min_interval_ms=0)

__all__ = ["EffectPool", "effect_pool"]
