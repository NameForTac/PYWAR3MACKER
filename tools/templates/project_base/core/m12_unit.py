"""单位核心对象（m12_unit，已完全解耦底层引擎）。"""

from __future__ import annotations

from typing import Any, Iterator, Optional

from core.m01_backend import get_backend
from core.m01_platform import in_war3, kk_call, mh_call
from core.m03_game_object import GameObject, resolve_handle_id
from core.m04_object_manager import ObjectManager
from core.m10_player import Player
from core.m11_item import Item
from utils.id_tools import I2ID, ID2I


class Unit(GameObject):
    """单位核心对象封装（零 cj / in_war3 硬编码，全部委托 EngineBackend）。"""

    def __new__(cls, ref: Any):
        hid = resolve_handle_id(ref)
        existing = ObjectManager.get(hid)
        if isinstance(existing, cls) and not existing.is_destroyed:
            return existing
        return super().__new__(cls)

    def __init__(self, unit_ref: Any) -> None:
        if getattr(self, "_initialized", False):
            return
        super().__init__(unit_ref)
        backend = get_backend()
        self.player: Any = backend.get_unit_owner_ref(unit_ref)
        self.unit_type_id: int = backend.get_unit_type_id(unit_ref)
        # 出生前先采样物编初始最大生命/魔法作为 Python 真实初始值，再把引擎血蓝条锁死为 10000
        self._init_max_life: float = max(1.0, backend.get_unit_max_life(unit_ref))
        self._init_max_mana: float = max(0.0, backend.get_unit_max_mana(unit_ref))
        self._attributes: dict[str, Any] = {}
        self._logic_alive: bool = True
        self._death_seq: int = 0
        self.poolable: bool = False      # 为 True 时假死后自动回收到 unit_pool
        self.pseudo_death: bool = True   # 为 True 时逻辑死亡只隐藏暂停，不触发魔兽真死亡
        self.death_anim_ms: int = 1500   # 默认 1500ms：先播 "death" 动画，延迟该毫秒后再隐藏/回池（设为 0 立即隐藏）
        self._lock_engine_bars()
        ObjectManager.register(self)
        # 全单位默认绑定共享蓝图的 hybrid 状态机（常态自动休眠，0 开销）
        from core.m23_animator import get_default_unit_graph

        self.bind_animator(get_default_unit_graph(), takeover_mode="hybrid")
        self._initialized = True

    def _lock_engine_bars(self) -> None:
        """出生时将魔兽底层最大生命/最大魔法固定为 10000，后续只按真实百分比同步显示。"""
        backend = get_backend()
        backend.set_unit_max_life(self.game_ref, 10000.0)
        backend.set_unit_life(self.game_ref, 10000.0)
        if self._init_max_mana > 0.0:
            backend.set_unit_max_mana(self.game_ref, 10000.0)
            backend.set_unit_mana(self.game_ref, 10000.0)

    @classmethod
    def from_ref(cls, unit_ref: Any) -> Optional["Unit"]:
        if not unit_ref:
            return None
        return ObjectManager.get_or_create(unit_ref, cls, expected_type=cls)

    @classmethod
    def create(
        cls,
        player: Player | int,
        unit_id: int | str,
        x: float,
        y: float,
        facing: float = 270.0,
    ) -> "Unit":
        owner = Player(player)
        uid = ID2I(unit_id) if isinstance(unit_id, str) else int(unit_id)
        unit_ref = get_backend().create_unit(owner.game_ref, uid, float(x), float(y), float(facing))
        obj = cls(unit_ref)
        obj.player = owner.game_ref
        obj.unit_type_id = uid
        return obj

    @property
    def owner(self) -> Player:
        return Player.from_ref(get_backend().get_unit_owner_ref(self.game_ref))

    @property
    def type_code(self) -> str:
        return I2ID(self.unit_type_id) if self.unit_type_id else ""

    # --- 位置与朝向 ---

    def set_position(self, x: float, y: float) -> None:
        if not self.is_destroyed:
            get_backend().set_unit_pos(self.game_ref, x, y)
            Unit._pos_epoch = getattr(Unit, "_pos_epoch", 0) + 1

    def set_xy(self, x: float, y: float) -> None:
        if not self.is_destroyed:
            get_backend().set_unit_xy(self.game_ref, x, y)
            Unit._pos_epoch = getattr(Unit, "_pos_epoch", 0) + 1

    def get_position(self) -> tuple[float, float]:
        return (0.0, 0.0) if self.is_destroyed else get_backend().get_unit_pos(self.game_ref)

    @property
    def x(self) -> float:
        return self.get_position()[0]

    @property
    def y(self) -> float:
        return self.get_position()[1]

    def set_facing(self, facing: float) -> None:
        if not self.is_destroyed:
            get_backend().set_unit_facing(self.game_ref, facing)

    def get_facing(self) -> float:
        return 0.0 if self.is_destroyed else get_backend().get_unit_facing(self.game_ref)

    # --- 存活、假死、血蓝与状态 ---

    def is_alive(self) -> bool:
        if self.is_destroyed or not self._logic_alive or getattr(self, "_in_pool", False):
            return False
        return get_backend().is_unit_alive(self.game_ref)

    def set_animation(self, anim: str) -> None:
        if not self.is_destroyed:
            get_backend().set_unit_animation(self.game_ref, anim)

    def set_animation_by_index(self, index: int) -> None:
        if not self.is_destroyed:
            get_backend().set_unit_animation_by_index(self.game_ref, index)

    def queue_animation(self, anim: str) -> None:
        if not self.is_destroyed:
            get_backend().queue_unit_animation(self.game_ref, anim)

    def reset_animation(self) -> None:
        if not self.is_destroyed:
            get_backend().reset_unit_animation(self.game_ref)

    def set_time_scale(self, scale: float) -> None:
        if not self.is_destroyed:
            get_backend().set_unit_time_scale(self.game_ref, scale)

    def set_blend_time(self, blend_time: float) -> None:
        if not self.is_destroyed:
            get_backend().set_unit_blend_time(self.game_ref, blend_time)

    def add_animation_properties(self, props: str, add: bool = True) -> None:
        if not self.is_destroyed:
            get_backend().add_unit_animation_properties(self.game_ref, props, add)

    def get_animation_progress(self) -> Optional[float]:
        if self.is_destroyed:
            return None
        return get_backend().get_unit_animation_progress(self.game_ref)

    def set_animation_progress(self, progress: float) -> bool:
        if self.is_destroyed:
            return False
        return get_backend().set_unit_animation_progress(self.game_ref, progress)

    @property
    def animator(self) -> Any:
        """获取已绑定的现代动画状态机实例（未绑定返回 None）。"""
        return getattr(self, "_animator", None)

    def bind_animator(self, graph: Any = None, *, takeover_mode: str = "hybrid", **kwargs: Any) -> Any:
        """为单位绑定（或替换）现代动画状态机。"""
        from core.m23_animator import Animator

        old = getattr(self, "_animator", None)
        if old is not None and not old.is_destroyed:
            old.destroy()
        anim = Animator(self, graph=graph, takeover_mode=takeover_mode, **kwargs)  # type: ignore[arg-type]
        self._animator = anim
        return anim

    def ensure_animator(self, graph: Any = None, *, takeover_mode: str = "hybrid", **kwargs: Any) -> Any:
        """懒加载获取动画状态机（已绑定则直接复用）。"""
        existing = getattr(self, "_animator", None)
        if existing is not None and not existing.is_destroyed:
            return existing
        return self.bind_animator(graph=graph, takeover_mode=takeover_mode, **kwargs)

    def enter_pseudo_death(self, *, recycle_to_pool: bool = False) -> None:
        """进入逻辑假死：不触发魔兽原生死亡；支持先播 death 动画再延迟隐藏/回池。"""
        if self.is_destroyed or not self._logic_alive:
            return
        self._logic_alive = False
        self._death_seq += 1
        seq = self._death_seq

        buff_mgr = getattr(self, "_buff_manager", None)
        if buff_mgr is not None and hasattr(buff_mgr, "clear"):
            buff_mgr.clear()

        backend = get_backend()
        backend.pause_unit(self.game_ref, True)
        backend.set_unit_invulnerable(self.game_ref, True)
        backend.set_unit_pathing(self.game_ref, False)
        self.set_hp_bar_visible(False)

        def _finalize() -> None:
            if self.is_destroyed or self._death_seq != seq or self._logic_alive:
                return
            if recycle_to_pool:
                from core.m15_unit_pool import unit_pool

                unit_pool.release(self)
            else:
                backend.show_unit(self.game_ref, False)

        if self.death_anim_ms > 0:
            from core.m05_timer import wait as timer_wait

            anim = getattr(self, "_animator", None)
            if anim is not None and not anim.is_destroyed:
                anim.set_bool("is_alive", False)
                if not anim.play("death", force=True):
                    backend.set_unit_animation(self.game_ref, "death")
            else:
                backend.set_unit_animation(self.game_ref, "death")
            timer_wait(self.death_anim_ms, lambda _: _finalize())
        else:
            anim = getattr(self, "_animator", None)
            if anim is not None and not anim.is_destroyed:
                anim.set_bool("is_alive", False)
            _finalize()

    def revive_logic(self, x: Optional[float] = None, y: Optional[float] = None, hp_ratio: float = 1.0) -> None:
        """从假死状态恢复存活（无需魔兽原生复活，自动恢复站立动画、碰撞与血条）。"""
        if self.is_destroyed:
            return
        backend = get_backend()
        self._death_seq += 1
        self._logic_alive = True
        self._in_pool = False  # type: ignore[attr-defined]
        if x is not None and y is not None:
            backend.set_unit_xy(self.game_ref, float(x), float(y))
        max_hp = max(1.0, self.get("生命上限"))
        target_hp = max(1.0, max_hp * max(0.01, min(1.0, float(hp_ratio))))
        self.set("生命", target_hp)
        backend.set_unit_pathing(self.game_ref, True)
        backend.show_unit(self.game_ref, True)
        backend.pause_unit(self.game_ref, False)
        backend.set_unit_invulnerable(self.game_ref, False)
        backend.reset_unit_animation(self.game_ref)
        anim = getattr(self, "_animator", None)
        if anim is not None and not anim.is_destroyed:
            anim.set_bool("is_alive", True)
            anim.return_to_base(force=True)
        self.set_hp_bar_visible(True)

    def kill(self, killer: Optional["Unit"] = None) -> None:
        """触发单位死亡：pseudo_death=True 时仅假死隐藏（不触发魔兽真死亡）。"""
        if self.is_destroyed:
            return
        if self.pseudo_death:
            self.enter_pseudo_death()
        else:
            self._logic_alive = False
            get_backend().kill_unit(self.game_ref, killer.game_ref if killer is not None else None)

    @property
    def life(self) -> float:
        return 0.0 if self.is_destroyed else self.get_readonly("生命")

    @life.setter
    def life(self, value: float) -> None:
        if not self.is_destroyed:
            self.set("生命", float(value))

    @property
    def max_life(self) -> float:
        return 0.0 if self.is_destroyed else self.get_readonly("生命上限")

    @max_life.setter
    def max_life(self, value: float) -> None:
        if not self.is_destroyed:
            self.set("生命上限", max(1.0, float(value)))

    @property
    def mana(self) -> float:
        return 0.0 if self.is_destroyed else self.get_readonly("魔法")

    @mana.setter
    def mana(self, value: float) -> None:
        if not self.is_destroyed:
            self.set("魔法", max(0.0, float(value)))

    @property
    def max_mana(self) -> float:
        return 0.0 if self.is_destroyed else self.get_readonly("魔法上限")

    @max_mana.setter
    def max_mana(self, value: float) -> None:
        if not self.is_destroyed:
            self.set("魔法上限", max(0.0, float(value)))

    def set_invulnerable(self, invulnerable: bool) -> None:
        if not self.is_destroyed:
            get_backend().set_unit_invulnerable(self.game_ref, invulnerable)

    def is_invulnerable(self) -> bool:
        return False if self.is_destroyed else get_backend().is_unit_invulnerable(self.game_ref)

    def pause(self, flag: bool) -> None:
        if not self.is_destroyed:
            get_backend().pause_unit(self.game_ref, flag)

    def silence(self, flag: bool) -> None:
        if not self.is_destroyed:
            mh_call("MHUnit_Silence", self.game_ref, bool(flag))

    def apply_timed_life(self, duration: float, buff_id: int | str = "BTLF") -> None:
        if not self.is_destroyed:
            bid = ID2I(buff_id) if isinstance(buff_id, str) else int(buff_id)
            get_backend().apply_timed_life(self.game_ref, bid, duration)

    # --- 物品栏 ---

    def add_item(self, item: Item) -> bool:
        if self.is_destroyed or item.is_destroyed:
            return False
        return get_backend().unit_add_item(self.game_ref, item.game_ref)

    def remove_item(self, item: Item) -> None:
        if not self.is_destroyed and not item.is_destroyed:
            get_backend().unit_remove_item(self.game_ref, item.game_ref)

    def has_item(self, item: Item) -> bool:
        if self.is_destroyed or item.is_destroyed:
            return False
        return get_backend().unit_has_item(self.game_ref, item.game_ref)

    def get_item_in_slot(self, slot: int) -> Optional[Item]:
        if self.is_destroyed:
            return None
        iref = get_backend().unit_item_in_slot(self.game_ref, slot)
        return Item.from_ref(iref) if iref else None

    def get_inventory_size(self) -> int:
        return 0 if self.is_destroyed else get_backend().unit_inventory_size(self.game_ref)

    def iter_items(self) -> Iterator[tuple[int, Item]]:
        for slot in range(self.get_inventory_size()):
            it = self.get_item_in_slot(slot)
            if it is not None:
                yield slot, it

    # --- 技能基础 ---

    def add_ability(self, ability_id: int | str) -> bool:
        if self.is_destroyed:
            return False
        aid = ID2I(ability_id) if isinstance(ability_id, str) else int(ability_id)
        return get_backend().unit_add_ability(self.game_ref, aid)

    def remove_ability(self, ability_id: int | str) -> bool:
        if self.is_destroyed:
            return False
        aid = ID2I(ability_id) if isinstance(ability_id, str) else int(ability_id)
        return get_backend().unit_remove_ability(self.game_ref, aid)

    def get_ability_level(self, ability_id: int | str) -> int:
        if self.is_destroyed:
            return 0
        aid = ID2I(ability_id) if isinstance(ability_id, str) else int(ability_id)
        return get_backend().unit_get_ability_level(self.game_ref, aid)

    def set_ability_level(self, ability_id: int | str, level: int) -> int:
        if self.is_destroyed:
            return 0
        aid = ID2I(ability_id) if isinstance(ability_id, str) else int(ability_id)
        return get_backend().unit_set_ability_level(self.game_ref, aid, level)

    # --- KKAPI 外观与命令队列扩展 ---

    def set_name(self, name: str) -> None:
        if not self.is_destroyed:
            kk_call("DzSetUnitName", self.game_ref, name)

    def set_portrait(self, model_path: str) -> None:
        if not self.is_destroyed:
            kk_call("DzSetUnitPortrait", self.game_ref, model_path)

    def set_description(self, desc: str) -> None:
        if not self.is_destroyed:
            kk_call("DzSetUnitDescription", self.game_ref, desc)

    def set_hp_bar_visible(self, visible: bool) -> None:
        if not self.is_destroyed:
            kk_call("DzSetUnitPreselectUIVisible", self.game_ref, bool(visible))

    def queue_point_order_id(self, order_id: int, x: float, y: float) -> bool:
        if self.is_destroyed:
            return False
        return bool(kk_call("DzQueueIssuePointOrderById", self.game_ref, int(order_id), float(x), float(y), default=False))

    # --- 统一属性系统桥接 ---

    def _attr_ctx(self):
        ctx = getattr(self, "_unit_attr_ctx", None)
        if ctx is None:
            from combat.c01_attribute import UnitAttributes

            ctx = UnitAttributes(unit=self)
            self._unit_attr_ctx = ctx
        return ctx

    def add(self, name: str, value: float) -> None:
        self._attr_ctx().add(name, value)

    def set(self, name: str, value: float) -> None:
        self._attr_ctx().set(name, value)

    def get_readonly(self, name: str) -> float:
        """纯只读属性查询（零写入副作用，供本地 UI/悬停使用，严防联机异步）。"""
        if self.is_destroyed:
            return 0.0
        return self._attr_ctx().get_readonly(name)

    def get(self, name: str) -> float:
        return self._attr_ctx().get(name)

    def get_real(self, name: str) -> float:
        return self._attr_ctx().get(name, real=True)

    def add_modifier(
        self,
        values: dict[str, float],
        source: Optional[str] = None,
        modifier_id: Optional[str] = None,
    ) -> str:
        return self._attr_ctx().add_modifier(values=values, source=source, modifier_id=modifier_id)

    def remove_modifier(self, modifier_id: str) -> bool:
        return self._attr_ctx().remove_modifier(modifier_id)

    def _on_destroy(self) -> None:
        anim = getattr(self, "_animator", None)
        if anim is not None:
            anim.destroy()
            self._animator = None
        get_backend().remove_unit(self.game_ref)

    def remove(self) -> None:
        self.destroy()
