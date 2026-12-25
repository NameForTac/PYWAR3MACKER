"""对象与句柄管理器（底层基座 3/5）。

职责：
1. 维护 handleId -> GameObject 唯一映射，支持 get_or_create / all_of / count。
2. 在魔兽环境中挂接 MHUnitRemoveEvent / MHItemRemoveEvent，当单位或物品被引擎移除时，
   自动清理对应 Python 对象的事件订阅与绑定计时器并注销，彻底防止幽灵句柄泄漏。
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Type, TypeVar

from core.m02_event import Events, bus
from core.m03_game_object import GameObject, resolve_handle_id
from core.m01_platform import cj, has_mh, in_war3, log_info, mh_call

T = TypeVar("T", bound=GameObject)


class ObjectManager:
    """全局游戏对象注册表。"""

    _instances: dict[int, GameObject] = {}
    _by_type: dict[type, dict[int, GameObject]] = {}
    _sorted_cache: dict[type, list[GameObject]] = {}
    _cleanup_installed: bool = False
    _cleanup_triggers: list[Any] = []

    @classmethod
    def _index_add(cls, obj_id: int, obj: GameObject) -> None:
        by_type = cls._by_type
        sorted_cache = cls._sorted_cache
        for t in type(obj).__mro__:
            if t is object:
                break
            bucket = by_type.get(t)
            if bucket is None:
                bucket = {}
                by_type[t] = bucket
            bucket[obj_id] = obj
            sorted_cache.pop(t, None)

    @classmethod
    def _index_remove(cls, obj_id: int, obj: GameObject) -> None:
        by_type = cls._by_type
        sorted_cache = cls._sorted_cache
        for t in type(obj).__mro__:
            if t is object:
                break
            bucket = by_type.get(t)
            if bucket is not None and bucket.get(obj_id) is obj:
                del bucket[obj_id]
                sorted_cache.pop(t, None)

    @classmethod
    def register(cls, obj: GameObject) -> None:
        """注册对象实例；若 handleId 被魔兽复用，先自动清理旧幽灵对象。"""
        obj_id = obj.get_id()
        if not obj_id:
            return
        old = cls._instances.get(obj_id)
        if old is not None and old is not obj:
            cls._index_remove(obj_id, old)
            old._destroyed = True
            old._cleanup_attachments()
        cls._instances[obj_id] = obj
        cls._index_add(obj_id, obj)

    @classmethod
    def unregister(cls, obj: GameObject) -> None:
        """注销对象实例。"""
        obj_id = obj.get_id()
        existing = cls._instances.get(obj_id)
        if existing is obj:
            del cls._instances[obj_id]
            cls._index_remove(obj_id, obj)

    @classmethod
    def unregister_by_id(cls, obj_id: int) -> Optional[GameObject]:
        """按 handleId 注销并返回被移除的对象。"""
        old = cls._instances.pop(obj_id, None)
        if old is not None:
            cls._index_remove(obj_id, old)
        return old

    @classmethod
    def get(cls, obj_id_or_handle: Any) -> Optional[GameObject]:
        """按 handleId 或原生句柄获取托管对象实例。"""
        obj_id = (
            obj_id_or_handle
            if isinstance(obj_id_or_handle, int)
            else resolve_handle_id(obj_id_or_handle)
        )
        return cls._instances.get(obj_id)

    @classmethod
    def get_or_create(
        cls,
        game_ref: Any,
        factory: Callable[[Any], T],
        *,
        expected_type: Optional[Type[T]] = None,
    ) -> T:
        """若句柄已托管且存活（且类型匹配）则返回现有实例，否则清理残留并重建。"""
        obj_id = resolve_handle_id(game_ref)
        existing = cls._instances.get(obj_id)
        if existing is not None:
            type_ok = expected_type is None or isinstance(existing, expected_type)
            if not existing.is_destroyed and type_ok:
                return existing  # type: ignore[return-value]
            # 句柄复用或已销毁：清理旧幽灵实例
            cls._index_remove(obj_id, existing)
            existing._destroyed = True
            existing._cleanup_attachments()
            cls._instances.pop(obj_id, None)
        obj = factory(game_ref)
        cls.register(obj)
        return obj

    @classmethod
    def all_of(cls, obj_type: Type[T]) -> list[T]:
        """返回指定类型的所有存活托管对象确定性快照（严格按 handle_id 升序，杜绝插入序异步）。"""
        cached = cls._sorted_cache.get(obj_type)
        if cached is None:
            bucket = cls._by_type.get(obj_type)
            if not bucket:
                return []
            cached = [bucket[k] for k in sorted(bucket.keys())]
            cls._sorted_cache[obj_type] = cached
        return [o for o in cached if not o._destroyed]  # type: ignore[misc]

    @classmethod
    def count(cls, obj_type: Optional[Type[GameObject]] = None) -> int:
        """统计托管对象总数或指定类型数量（O(1)）。"""
        if obj_type is None:
            return len(cls._instances)
        bucket = cls._by_type.get(obj_type)
        return len(bucket) if bucket is not None else 0

    @classmethod
    def mark_removed_by_handle(cls, game_ref: Any) -> Optional[GameObject]:
        """响应引擎底层移除通知：清理对象挂载资源并注销（不重复调引擎销毁函数）。"""
        obj_id = resolve_handle_id(game_ref)
        obj = cls._instances.pop(obj_id, None)
        if obj is not None:
            cls._index_remove(obj_id, obj)
            if not obj.is_destroyed:
                obj._destroyed = True
                obj._cleanup_attachments()
        return obj

    @classmethod
    def clear(cls) -> None:
        """清空全部托管对象（主要用于测试或退局重置）。"""
        for obj in tuple(cls._instances.values()):
            obj._destroyed = True
            obj._cleanup_attachments()
        cls._instances.clear()
        cls._by_type.clear()
        cls._sorted_cache.clear()

    @classmethod
    def reset_all(cls) -> None:
        """退局级完整重置：清空对象表并复位自动回收事件挂接标志。"""
        cls.clear()
        for trigger in tuple(cls._cleanup_triggers):
            try:
                destroy = getattr(cj, "DestroyTrigger", None)
                if destroy is not None:
                    destroy(trigger)
            except Exception:
                pass
        cls._cleanup_triggers.clear()
        cls._cleanup_installed = False

    @classmethod
    def install_auto_cleanup(cls) -> bool:
        """挂接 MHAPI 单位/物品移除事件，实现引擎删除对象时自动回收 Python 侧引用。"""
        if cls._cleanup_installed:
            return True
        if not in_war3() or not has_mh("MHUnitRemoveEvent_Register"):
            return False

        # 单位创建事件（转发至全局总线）
        if has_mh("MHUnitCreateEvent_Register"):
            t_create = cj.CreateTrigger()

            def _on_unit_create() -> None:
                u = mh_call("MHEvent_GetUnit")
                bus.emit(Events.UNIT_CREATE, u)

            cj.TriggerAddAction(t_create, _on_unit_create)
            mh_call("MHUnitCreateEvent_Register", t_create)
            cls._cleanup_triggers.append(t_create)

        # 单位移除事件（自动注销 + 广播）
        t_unit_rm = cj.CreateTrigger()

        def _on_unit_remove() -> None:
            u = mh_call("MHEvent_GetUnit")
            obj = cls.mark_removed_by_handle(u)
            bus.emit(Events.UNIT_REMOVE, u, obj)

        cj.TriggerAddAction(t_unit_rm, _on_unit_remove)
        mh_call("MHUnitRemoveEvent_Register", t_unit_rm)
        cls._cleanup_triggers.append(t_unit_rm)

        # 物品移除事件（自动注销 + 广播）
        if has_mh("MHItemRemoveEvent_Register"):
            t_item_rm = cj.CreateTrigger()

            def _on_item_remove() -> None:
                it = mh_call("MHEvent_GetItem")
                obj = cls.mark_removed_by_handle(it)
                bus.emit(Events.ITEM_REMOVE, it, obj)

            cj.TriggerAddAction(t_item_rm, _on_item_remove)
            mh_call("MHItemRemoveEvent_Register", t_item_rm)
            cls._cleanup_triggers.append(t_item_rm)

        cls._cleanup_installed = True
        log_info("[ObjectManager] 已挂载单位/物品引擎自动回收钩子")
        return True
