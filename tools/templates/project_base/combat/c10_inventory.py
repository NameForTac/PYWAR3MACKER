# -*- coding: utf-8 -*-
"""
战斗内核 10：纯 Python 解耦物品、背包与装备框架（combat.c10_inventory）

彻底摆脱魔兽原生 6 格物品栏与物编被动技能限制：
1. `ItemSpec` / `ItemRegistry` : 静态物品定义（装备/消耗品/材料/任务品、堆叠上限、属性词条、被动 Buff、附带主动技能）
2. `ItemStack`                 : 运行时物品堆叠实例（唯一自增 instance_id、逻辑时钟冷却、动态模板描述）
3. `Inventory`                 : 挂载在单位上的自定义容量背包 + 装备槽系统
   - `Inventory.of(unit)` 同步获取/创建；`Inventory.get_readonly(unit)` 零副作用只读查询（供 UI 轮询，零异步）
   - 穿戴装备自动挂载 `Attribute` 修饰器、`BuffSpec` 与 `SkillSpec`，卸下/替换自动按来源精准清理
   - 替换装备时直接与目标背包格互换，满包也能无损换装
4. `InventorySync`             : 多人联机同步通道 `"inv:op"`，校验玩家归属后同步执行使用/穿戴/卸下/换格/拆分/丢弃
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from combat.c02_buff import BuffManager, BuffSpec
from combat.c07_skill import CastContext, SkillBook, SkillInstance, SkillSpec, TargetType
from combat.c08_caster import SkillCaster
from core.m01_platform import cj, in_war3
from core.m02_event import bus
from core.m04_object_manager import ObjectManager
from core.m05_timer import FrameTimer, clock as logic_clock_ms, loop as timer_loop, wait as timer_wait
from core.m07_sync import sync
from data.registry import render_template

INVENTORY_SYNC_KEY = "inv:op"
ITEM_DROP_RANGE = 320.0
ITEM_GIVE_RANGE = 240.0


class ItemCategory(str, Enum):
    EQUIPMENT = "equipment"
    CONSUMABLE = "consumable"
    MATERIAL = "material"
    QUEST = "quest"


class EquipSlot(str, Enum):
    WEAPON = "weapon"
    ARMOR = "armor"
    HELM = "helm"
    BOOTS = "boots"
    RING = "ring"
    AMULET = "amulet"
    ACCESSORY = "accessory"


@dataclass
class ItemSpec:
    """物品静态定义。"""

    item_id: str
    name: str
    icon: str = ""
    category: ItemCategory = ItemCategory.MATERIAL
    rarity: int = 1
    max_stack: int = 1
    equip_slot: Optional[str] = None
    attrs: Dict[str, float] = field(default_factory=dict)
    passive_buffs: Tuple[BuffSpec, ...] = ()
    active_skill: Optional[SkillSpec] = None
    grant_to_skillbook: bool = False  # 默认 False：物品主动技直接由物品格/快捷键施放，不占 12 格技能栏
    consume_on_use: Optional[bool] = None  # None 时消耗品默认 True，装备默认 False
    cooldown_ms: int = 0
    cooldown_group: str = ""  # 组冷却键（默认取 item_id，扔地上再捡起也无法洗白 CD）
    sell_gold: int = 0
    droppable: bool = True
    desc: str = ""
    desc_fn: Optional[Callable[[Any, "ItemStack"], str]] = None
    on_use: Optional[Callable[[Any, "ItemStack"], bool]] = None
    on_equip: Optional[Callable[[Any, "ItemStack"], None]] = None
    on_unequip: Optional[Callable[[Any, "ItemStack"], None]] = None
    extra: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.max_stack = max(1, int(self.max_stack))
        if isinstance(self.equip_slot, EquipSlot):
            self.equip_slot = self.equip_slot.value
        if self.category == ItemCategory.EQUIPMENT:
            self.max_stack = 1
            if not self.equip_slot:
                self.equip_slot = EquipSlot.ACCESSORY.value
        if self.consume_on_use is None:
            self.consume_on_use = self.category == ItemCategory.CONSUMABLE
        if not self.cooldown_group:
            self.cooldown_group = self.item_id
        if not isinstance(self.passive_buffs, tuple):
            self.passive_buffs = tuple(self.passive_buffs)


class ItemRegistry:
    """全局物品定义注册表。"""

    def __init__(self) -> None:
        self._specs: Dict[str, ItemSpec] = {}

    def register(self, spec: ItemSpec) -> ItemSpec:
        self._specs[spec.item_id] = spec
        return spec

    def get(self, item_id: str) -> Optional[ItemSpec]:
        return self._specs.get(item_id)

    def require(self, item_id: str) -> ItemSpec:
        spec = self._specs.get(item_id)
        if spec is None:
            raise KeyError(f"未注册的物品 ID: {item_id!r}")
        return spec

    def all_specs(self) -> List[ItemSpec]:
        return list(self._specs.values())

    def clear(self) -> None:
        self._specs.clear()


item_registry = ItemRegistry()

_next_instance_id = 0


def _alloc_instance_id() -> int:
    global _next_instance_id
    _next_instance_id += 1
    return _next_instance_id


class ItemStack:
    """背包或装备槽中的物品实例（支持堆叠、冷却与动态描述渲染）。"""

    def __init__(
        self,
        spec: ItemSpec,
        count: int = 1,
        *,
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.spec: ItemSpec = spec
        self.count: int = max(1, min(spec.max_stack, int(count)))
        self.instance_id: int = _alloc_instance_id()
        self.locked: bool = False
        self.cooldown_end_ms: int = 0
        self.extra: Dict[str, Any] = dict(extra) if extra else {}

    @property
    def item_id(self) -> str:
        return self.spec.item_id

    @property
    def name(self) -> str:
        return self.spec.name

    def is_ready(self, now_ms: Optional[int] = None) -> bool:
        now = int(logic_clock_ms()) if now_ms is None else int(now_ms)
        return now >= self.cooldown_end_ms

    def cooldown_remaining_ms(self, now_ms: Optional[int] = None) -> int:
        now = int(logic_clock_ms()) if now_ms is None else int(now_ms)
        return max(0, self.cooldown_end_ms - now)

    def start_cooldown(self, cd_ms: Optional[int] = None) -> None:
        dur = self.spec.cooldown_ms if cd_ms is None else int(cd_ms)
        if dur > 0:
            self.cooldown_end_ms = int(logic_clock_ms()) + dur

    def get_description(self, unit: Any = None) -> str:
        if self.spec.desc_fn is not None:
            return str(self.spec.desc_fn(unit, self))
        return render_template(
            self.spec.desc,
            {
                "name": self.spec.name,
                "count": self.count,
                "cd": self.spec.cooldown_ms / 1000.0,
                "sell_gold": self.spec.sell_gold,
                **self.extra,
            },
            unit=unit,
        )


def _resolve_spec(spec_or_id: Union[ItemSpec, str]) -> ItemSpec:
    if isinstance(spec_or_id, ItemSpec):
        return spec_or_id
    return item_registry.require(str(spec_or_id))


class Inventory:
    """挂载在单位上的解耦物品栏 + 装备系统。

    支持两种模式：
    - `auto_equip_in_slots=True`（默认，War3 标准 6 格物品栏模式）：
      装备放进物品栏即自动穿戴生效（属性/被动 Buff/主动技能），移出/丢弃即卸载；
      左键点击带 `on_use` 的装备触发主动效果（如跳刀/BKB），纯被动装备保持在格内不消失。
    - `auto_equip_in_slots=False`（传统 RPG 背包 + 独立装备面板模式）：
      物品栏仅作背包，需调用 `equip(bag_slot)` / `unequip(equip_slot)` 穿卸到独立装备槽。
    """

    def __init__(self, unit: Any, capacity: int = 6, *, auto_equip_in_slots: bool = True) -> None:
        self.unit: Any = unit
        self.capacity: int = max(1, int(capacity))
        self.auto_equip_in_slots: bool = bool(auto_equip_in_slots)
        self._version: int = 0
        self._slots: List[Optional[ItemStack]] = [None] * self.capacity
        self._equipped: Dict[str, ItemStack] = {}
        # 记录每个生效源（装备槽或物品栏实例）挂载的修饰器 ID、被动 Buff ID 与主动技能 ID，卸下时精准清理
        self._equip_mod_ids: Dict[str, Optional[str]] = {}
        self._equip_buff_ids: Dict[str, List[str]] = {}
        self._equip_skill_ids: Dict[str, Optional[str]] = {}
        # 组冷却表（cooldown_group -> expire_ms）：绑定在单位背包上，扔地上再捡起绝不重置 CD
        self._group_cd_end_ms: Dict[str, int] = {}

        if hasattr(unit, "on"):
            unit.on("unit:destroy", self._on_unit_destroy)

    @classmethod
    def has_inventory(cls, unit: Any) -> bool:
        """判断单位是否拥有物品栏（无物品栏的普通单位禁止拾取或持有物品）。"""
        return unit is not None and getattr(unit, "_inventory", None) is not None

    @classmethod
    def of(cls, unit: Any, *, capacity: int = 6, auto_equip_in_slots: bool = True) -> "Inventory":
        """同步获取或为单位启用物品栏（仅在同步初始化/明确赋予物品栏时调用）。"""
        inv = getattr(unit, "_inventory", None)
        if inv is None:
            inv = cls(unit, capacity=capacity, auto_equip_in_slots=auto_equip_in_slots)
            setattr(unit, "_inventory", inv)
        return inv

    @classmethod
    def get_readonly(cls, unit: Any) -> Optional["Inventory"]:
        """零副作用只读获取单位背包（供本地 UI/Tooltip 轮询，绝不新建或改写单位状态）。"""
        if unit is None:
            return None
        return getattr(unit, "_inventory", None)

    def _slot_source_key(self, stack: ItemStack) -> str:
        return f"slot_item:{stack.instance_id}"

    def _on_unit_destroy(self, *_args: Any) -> None:
        for slot_name in list(self._equipped.keys()):
            self._unmount_equip_effects(slot_name, self._equipped[slot_name])
        if self.auto_equip_in_slots:
            for st in self._slots:
                if st is not None and st.spec.category == ItemCategory.EQUIPMENT:
                    self._unmount_equip_effects(self._slot_source_key(st), st)
        self._equipped.clear()
        self._equip_mod_ids.clear()
        self._equip_buff_ids.clear()
        self._equip_skill_ids.clear()
        self._slots = [None] * self.capacity

    # ------------------------------------------------------------------
    # 背包查询与增删改
    # ------------------------------------------------------------------

    def _valid_slot(self, slot: int) -> bool:
        return isinstance(slot, int) and 0 <= slot < self.capacity

    def get_slot(self, slot: int) -> Optional[ItemStack]:
        return self._slots[slot] if self._valid_slot(slot) else None

    def all_slots(self) -> List[Optional[ItemStack]]:
        return list(self._slots)

    def free_slots(self) -> int:
        return sum(1 for s in self._slots if s is None)

    def first_empty_slot(self) -> Optional[int]:
        for idx, st in enumerate(self._slots):
            if st is None:
                return idx
        return None

    def count_of(self, item_id: str) -> int:
        total = 0
        for st in self._slots:
            if st is not None and st.item_id == item_id:
                total += st.count
        return total

    def has_item(self, item_id: str, count: int = 1) -> bool:
        return self.count_of(item_id) >= int(count)

    def can_fit(
        self,
        spec_or_stack: Union[ItemStack, ItemSpec, str],
        count: int = 1,
        *,
        extra: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """只读预判物品栏是否至少能放进 1 个该物品（用于满包提前拦截，避免英雄空跑）。"""
        if isinstance(spec_or_stack, ItemStack):
            spec = spec_or_stack.spec
            extra = spec_or_stack.extra or None
        else:
            spec = _resolve_spec(spec_or_stack)
        if self.first_empty_slot() is not None:
            return True
        if spec.max_stack > 1 and not extra:
            for st in self._slots:
                if st is not None and st.item_id == spec.item_id and not st.extra and st.count < spec.max_stack:
                    return True
        return False

    def group_cooldown_remaining_ms(self, spec: ItemSpec, now_ms: Optional[int] = None) -> int:
        now = int(logic_clock_ms()) if now_ms is None else int(now_ms)
        end_ms = self._group_cd_end_ms.get(spec.cooldown_group, 0)
        return max(0, end_ms - now)

    def slot_cooldown_remaining_ms(self, slot: int, now_ms: Optional[int] = None) -> int:
        st = self.get_slot(slot)
        if st is None:
            return 0
        now = int(logic_clock_ms()) if now_ms is None else int(now_ms)
        return max(st.cooldown_remaining_ms(now), self.group_cooldown_remaining_ms(st.spec, now))

    def is_slot_ready(self, slot: int, now_ms: Optional[int] = None) -> bool:
        return self.slot_cooldown_remaining_ms(slot, now_ms) <= 0

    def start_slot_cooldown(self, stack: ItemStack, cd_ms: Optional[int] = None) -> None:
        dur = cd_ms if cd_ms is not None else (
            stack.spec.active_skill.cooldown_ms
            if (stack.spec.active_skill is not None and stack.spec.active_skill.cooldown_ms > 0)
            else stack.spec.cooldown_ms
        )
        if dur > 0:
            end_ms = int(logic_clock_ms()) + int(dur)
            stack.cooldown_end_ms = max(stack.cooldown_end_ms, end_ms)
            prev_g = self._group_cd_end_ms.get(stack.spec.cooldown_group, 0)
            if end_ms > prev_g:
                self._group_cd_end_ms[stack.spec.cooldown_group] = end_ms

    @property
    def version(self) -> int:
        return self._version

    def _emit_changed(self) -> None:
        self._version += 1
        bus.emit("inventory:changed", self.unit, self)
        if hasattr(self.unit, "emit"):
            self.unit.emit("unit:inventory_changed", self)

    def add_item(
        self,
        spec_or_id: Union[ItemSpec, str],
        count: int = 1,
        *,
        extra: Optional[Dict[str, Any]] = None,
    ) -> int:
        """向背包添加物品（自动优先堆叠同类未满格，再占用空格）。返回未能放入的溢出数量（0 表示全部放入）。"""
        spec = _resolve_spec(spec_or_id)
        remain = max(0, int(count))
        if remain <= 0:
            return 0

        added_total = 0

        # 1. 若可堆叠且无独立 extra，先合并进已有未满堆叠
        if spec.max_stack > 1 and not extra:
            for st in self._slots:
                if remain <= 0:
                    break
                if st is not None and st.item_id == spec.item_id and not st.extra and st.count < spec.max_stack:
                    can_put = min(remain, spec.max_stack - st.count)
                    st.count += can_put
                    remain -= can_put
                    added_total += can_put

        # 2. 分配新空格
        for idx in range(self.capacity):
            if remain <= 0:
                break
            if self._slots[idx] is None:
                put = min(remain, spec.max_stack)
                new_stack = ItemStack(spec, put, extra=extra)
                self._slots[idx] = new_stack
                remain -= put
                added_total += put
                if self.auto_equip_in_slots and spec.category == ItemCategory.EQUIPMENT:
                    skey = self._slot_source_key(new_stack)
                    self._mount_equip_effects(skey, new_stack)
                    bus.emit("inventory:equipped", self.unit, skey, new_stack)

        if added_total > 0:
            bus.emit("inventory:item_added", self.unit, spec, added_total)
            self._emit_changed()
        return remain

    def remove_at(self, slot: int, count: int = 1) -> Optional[ItemStack]:
        """从指定格扣除 count 个物品，返回被移除的 ItemStack 副本。"""
        if not self._valid_slot(slot):
            return None
        st = self._slots[slot]
        if st is None or st.locked:
            return None
        take = max(1, min(int(count), st.count))
        removed = ItemStack(st.spec, take, extra=st.extra)
        removed.cooldown_end_ms = max(st.cooldown_end_ms, self._group_cd_end_ms.get(st.spec.cooldown_group, 0))
        if take >= st.count:
            if self.auto_equip_in_slots and st.spec.category == ItemCategory.EQUIPMENT:
                skey = self._slot_source_key(st)
                self._unmount_equip_effects(skey, st)
                bus.emit("inventory:unequipped", self.unit, skey, st)
            self._slots[slot] = None
        else:
            st.count -= take
        bus.emit("inventory:item_removed", self.unit, st.spec, take)
        self._emit_changed()
        return removed

    def remove_item(self, item_id: str, count: int = 1) -> int:
        """按 item_id 从背包扣除最多 count 个物品，返回实际扣除数量。"""
        need = max(0, int(count))
        if need <= 0:
            return 0
        removed = 0
        for idx in range(self.capacity):
            if need <= 0:
                break
            st = self._slots[idx]
            if st is None or st.locked or st.item_id != item_id:
                continue
            take = min(need, st.count)
            st.count -= take
            need -= take
            removed += take
            if st.count <= 0:
                if self.auto_equip_in_slots and st.spec.category == ItemCategory.EQUIPMENT:
                    skey = self._slot_source_key(st)
                    self._unmount_equip_effects(skey, st)
                    bus.emit("inventory:unequipped", self.unit, skey, st)
                self._slots[idx] = None
        if removed > 0:
            spec = item_registry.get(item_id)
            bus.emit("inventory:item_removed", self.unit, spec, removed)
            self._emit_changed()
        return removed

    def move_or_swap(self, from_slot: int, to_slot: int) -> bool:
        """移动/合并/交换两个背包格。"""
        if not (self._valid_slot(from_slot) and self._valid_slot(to_slot)) or from_slot == to_slot:
            return False
        src = self._slots[from_slot]
        dst = self._slots[to_slot]
        if src is None or src.locked or (dst is not None and dst.locked):
            return False

        # 同类可堆叠且无独立 extra 时优先合并
        if (
            dst is not None
            and src.item_id == dst.item_id
            and src.spec.max_stack > 1
            and not src.extra
            and not dst.extra
            and dst.count < dst.spec.max_stack
        ):
            transfer = min(src.count, dst.spec.max_stack - dst.count)
            dst.count += transfer
            src.count -= transfer
            if src.count <= 0:
                self._slots[from_slot] = None
        else:
            self._slots[from_slot], self._slots[to_slot] = dst, src

        self._emit_changed()
        return True

    def split_stack(self, from_slot: int, to_slot: int, count: int) -> bool:
        """将 from_slot 中的堆叠拆出 count 个放到空的 to_slot。"""
        if not (self._valid_slot(from_slot) and self._valid_slot(to_slot)) or from_slot == to_slot:
            return False
        src = self._slots[from_slot]
        if src is None or src.locked or self._slots[to_slot] is not None:
            return False
        split_n = int(count)
        if split_n <= 0 or split_n >= src.count:
            return False
        src.count -= split_n
        self._slots[to_slot] = ItemStack(src.spec, split_n, extra=src.extra)
        self._emit_changed()
        return True

    # ------------------------------------------------------------------
    # 使用消耗品 & 装备穿戴/卸下
    # ------------------------------------------------------------------

    def use_slot(self, slot: int) -> bool:
        """使用指定背包格：装备自动穿戴，消耗品校验冷却并执行 on_use。"""
        if not self._valid_slot(slot):
            return False
        if getattr(self.unit, "is_destroyed", False):
            return False
        if callable(getattr(self.unit, "is_alive", None)) and not self.unit.is_alive():
            return False

        st = self._slots[slot]
        if st is None or st.locked:
            return False

        if st.spec.category == ItemCategory.EQUIPMENT:
            if self.auto_equip_in_slots:
                if st.spec.active_skill is not None and st.spec.active_skill.target_type == TargetType.INSTANT:
                    return self.cast_item_slot(slot)
                if st.spec.on_use is None or not self.is_slot_ready(slot):
                    return False
                used = bool(st.spec.on_use(self.unit, st))
                if not used:
                    return False
                self.start_slot_cooldown(st)
                bus.emit("inventory:item_used", self.unit, st.spec, st)
                self._emit_changed()
                return True
            return self.equip(slot)

        if st.spec.category != ItemCategory.CONSUMABLE:
            return False

        if not self.is_slot_ready(slot):
            return False

        if st.spec.active_skill is not None and st.spec.active_skill.target_type == TargetType.INSTANT:
            return self.cast_item_slot(slot)

        consumed = True
        if st.spec.on_use is not None:
            consumed = bool(st.spec.on_use(self.unit, st))

        if not consumed:
            return False

        self.start_slot_cooldown(st)
        if st.spec.consume_on_use:
            st.count -= 1
            if st.count <= 0:
                self._slots[slot] = None

        bus.emit("inventory:item_used", self.unit, st.spec, st)
        self._emit_changed()
        return True

    def cast_item_slot(
        self,
        slot: int,
        *,
        player: Any = None,
        tx: float = 0.0,
        ty: float = 0.0,
        target: Any = None,
    ) -> bool:
        """统一执行物品主动技能（支持 INSTANT / POINT / AOE / UNIT / TOGGLE，共享组冷却防洗 CD）。"""
        if not self._valid_slot(slot):
            return False
        if getattr(self.unit, "is_destroyed", False):
            return False
        if callable(getattr(self.unit, "is_alive", None)) and not self.unit.is_alive():
            return False

        st = self._slots[slot]
        if st is None or st.locked or not self.is_slot_ready(slot):
            return False

        sk_spec = st.spec.active_skill
        if sk_spec is None:
            return self.use_slot(slot)
        if sk_spec.target_type == TargetType.PASSIVE:
            return False

        # 校验单位目标合法性
        if sk_spec.target_type == TargetType.UNIT:
            if not sk_spec.can_target(self.unit, target):
                return False

        # 校验并扣除蓝耗
        mana_cost = float(sk_spec.mana_cost or 0.0)
        if mana_cost > 0.0:
            cur_mp = float(self.unit.get("魔法")) if callable(getattr(self.unit, "get", None)) else 0.0
            if cur_mp + 1e-6 < mana_cost:
                return False
            self.unit.set("魔法", max(0.0, cur_mp - mana_cost))

        cd_ms = sk_spec.cooldown_ms if sk_spec.cooldown_ms > 0 else st.spec.cooldown_ms
        self.start_slot_cooldown(st, cd_ms=cd_ms)

        inst = SkillInstance(self.unit, sk_spec, level=1)
        ctx = CastContext(
            caster=self.unit,
            skill=inst,
            player=player or getattr(self.unit, "owner", None),
            target=target,
            tx=float(tx),
            ty=float(ty),
        )
        if sk_spec.target_type == TargetType.TOGGLE:
            toggled = not bool(st.extra.get("_toggled", False))
            st.extra["_toggled"] = toggled
            if sk_spec.on_toggle is not None:
                sk_spec.on_toggle(ctx, toggled)
        elif sk_spec.on_cast is not None:
            sk_spec.on_cast(ctx)

        if st.spec.consume_on_use:
            st.count -= 1
            if st.count <= 0:
                self._slots[slot] = None

        bus.emit("inventory:item_used", self.unit, st.spec, st)
        self._emit_changed()
        return True

    def _source_tag(self, equip_slot: str) -> str:
        return f"equip:{equip_slot}"

    def _mount_equip_effects(self, equip_slot: str, stack: ItemStack) -> None:
        spec = stack.spec
        src_tag = self._source_tag(equip_slot)

        mod_id: Optional[str] = None
        if spec.attrs and hasattr(self.unit, "add_modifier"):
            mod_id = self.unit.add_modifier(
                dict(spec.attrs),
                source=src_tag,
                modifier_id=f"mod:{src_tag}:{stack.instance_id}",
            )
        self._equip_mod_ids[equip_slot] = mod_id

        buff_ids: List[str] = []
        if spec.passive_buffs:
            bm = BuffManager.of(self.unit)
            for bspec in spec.passive_buffs:
                bm.add(bspec, source=self.unit)
                buff_ids.append(bspec.buff_id)
        self._equip_buff_ids[equip_slot] = buff_ids

        skill_id: Optional[str] = None
        if spec.active_skill is not None and spec.grant_to_skillbook:
            book = SkillBook.of(self.unit)
            book.learn(spec.active_skill)
            skill_id = spec.active_skill.skill_id
        self._equip_skill_ids[equip_slot] = skill_id

        if spec.on_equip is not None:
            spec.on_equip(self.unit, stack)

    def _unmount_equip_effects(self, equip_slot: str, stack: ItemStack) -> None:
        src_tag = self._source_tag(equip_slot)
        mod_id = self._equip_mod_ids.pop(equip_slot, None)
        if mod_id and hasattr(self.unit, "remove_modifier"):
            self.unit.remove_modifier(mod_id)
        elif hasattr(self.unit, "remove_modifiers_by_source"):
            self.unit.remove_modifiers_by_source(src_tag)

        # 引用计数保护：同名双持装备卸掉一件时，若另一格仍持有同名 Buff/技能则不移除
        buff_ids = self._equip_buff_ids.pop(equip_slot, [])
        if buff_ids:
            bm = getattr(self.unit, "_buff_manager", None)
            if bm is not None:
                still_held_buffs = {b for blist in self._equip_buff_ids.values() for b in blist}
                for bid in buff_ids:
                    if bid not in still_held_buffs:
                        bm.remove(bid)

        skill_id = self._equip_skill_ids.pop(equip_slot, None)
        if skill_id:
            still_held_skills = set(self._equip_skill_ids.values())
            if skill_id not in still_held_skills:
                book = SkillBook.peek(self.unit)
                if book is not None:
                    book.forget(skill_id)

        if stack.spec.on_unequip is not None:
            stack.spec.on_unequip(self.unit, stack)

    def equip(self, bag_slot: int, equip_slot: Optional[Union[str, EquipSlot]] = None) -> bool:
        """将背包中的装备穿戴到装备槽（若槽位已有装备则自动与该背包格无损互换）。"""
        if not self._valid_slot(bag_slot):
            return False
        st = self._slots[bag_slot]
        if st is None or st.locked or st.spec.category != ItemCategory.EQUIPMENT:
            return False

        target_slot = (
            equip_slot.value
            if isinstance(equip_slot, EquipSlot)
            else (str(equip_slot) if equip_slot else (st.spec.equip_slot or EquipSlot.ACCESSORY.value))
        )

        old_eq = self._equipped.get(target_slot)
        if old_eq is not None:
            self._unmount_equip_effects(target_slot, old_eq)
            bus.emit("inventory:unequipped", self.unit, target_slot, old_eq)

        self._slots[bag_slot] = old_eq
        self._equipped[target_slot] = st
        self._mount_equip_effects(target_slot, st)

        bus.emit("inventory:equipped", self.unit, target_slot, st)
        self._emit_changed()
        return True

    def unequip(self, equip_slot: Union[str, EquipSlot], target_bag_slot: Optional[int] = None) -> bool:
        """卸下指定装备槽并放回背包（满包时返回 False 且不卸下）。"""
        slot_name = equip_slot.value if isinstance(equip_slot, EquipSlot) else str(equip_slot)
        eq = self._equipped.get(slot_name)
        if eq is None:
            return False

        if target_bag_slot is not None:
            if not self._valid_slot(target_bag_slot) or self._slots[target_bag_slot] is not None:
                return False
            dest_idx = target_bag_slot
        else:
            dest_idx = self.first_empty_slot()
            if dest_idx is None:
                return False

        self._unmount_equip_effects(slot_name, eq)
        del self._equipped[slot_name]
        self._slots[dest_idx] = eq

        bus.emit("inventory:unequipped", self.unit, slot_name, eq)
        self._emit_changed()
        return True

    def get_equipped(self, equip_slot: Union[str, EquipSlot]) -> Optional[ItemStack]:
        slot_name = equip_slot.value if isinstance(equip_slot, EquipSlot) else str(equip_slot)
        return self._equipped.get(slot_name)

    def all_equipped(self) -> Dict[str, ItemStack]:
        return dict(self._equipped)


# ---------------------------------------------------------------------------
# 多人联机同步控制器 InventorySync
# ---------------------------------------------------------------------------

class InventorySync:
    """背包/装备操作的多人联机同步网关（本地 UI 只发包，同步回调验权后修改状态，支持超距走近丢弃/交付）。"""

    def __init__(self) -> None:
        self._inited: bool = False
        self._pending_transfers: Dict[int, Dict[str, Any]] = {}
        self._transfer_timer: Optional[FrameTimer] = None
        self._cmd_sub: Any = None

    def init(self) -> None:
        if self._inited:
            return
        self._inited = True
        sync.on(INVENTORY_SYNC_KEY, self._on_sync_op)
        self._cmd_sub = bus.on("combat:unit_command", self._on_unit_command)

    def _on_unit_command(self, unit: Any, _cmd: str = "") -> None:
        if unit is not None:
            self.cancel_pending_transfer(unit)

    def cancel_pending_transfer(self, unit: Any) -> None:
        if unit is None:
            return
        hid = int(getattr(unit, "handle_id", 0) or getattr(unit, "_det_sync_uid", 0) or 0)
        if hid:
            self._pending_transfers.pop(hid, None)
        if not self._pending_transfers and self._transfer_timer is not None:
            self._transfer_timer.remove()
            self._transfer_timer = None

    def _ensure_transfer_timer(self) -> None:
        if self._transfer_timer is None and self._pending_transfers:
            self._transfer_timer = timer_loop(100, self._tick_transfers)

    @staticmethod
    def _stop_unit(unit: Any, pause_ms: int = 150) -> None:
        """丢弃/交付完成瞬间让单位干脆停顿一下（同步 stop + 短暂 PauseUnit，防重入、零异步）。"""
        if not in_war3() or cj is None or unit is None or getattr(unit, "game_ref", None) is None:
            return
        gref = unit.game_ref
        try:
            cj.IssueImmediateOrder(gref, "stop")
            if pause_ms > 0 and hasattr(cj, "PauseUnit"):
                tok = int(getattr(unit, "_item_pause_tok", 0)) + 1
                setattr(unit, "_item_pause_tok", tok)
                cj.PauseUnit(gref, True)

                def _unpause(_t: Any = None, _u: Any = unit, _g: Any = gref, _tok: int = tok) -> None:
                    if getattr(_u, "_item_pause_tok", 0) != _tok:
                        return
                    if getattr(_u, "is_destroyed", False):
                        return
                    from combat.c12_state import UnitState, unit_has_state

                    if unit_has_state(_u, UnitState.STUN):
                        return
                    try:
                        cj.PauseUnit(_g, False)
                    except Exception:
                        pass

                timer_wait(int(pause_ms), _unpause)
        except Exception:
            pass

    def _execute_drop_now(
        self, unit: Any, inv: Inventory, slot: int, count: int, tx: Optional[float], ty: Optional[float]
    ) -> bool:
        st = inv.get_slot(slot)
        if st is None or not st.spec.droppable:
            return False
        removed = inv.remove_at(slot, count)
        if removed is None:
            return False
        if tx is not None and ty is not None:
            removed.extra["_drop_pos"] = (float(tx), float(ty))
        self._stop_unit(unit)
        bus.emit("inventory:item_dropped", unit, removed)
        return True

    def _execute_give_now(self, unit: Any, inv: Inventory, slot: int, target: Any) -> bool:
        if (
            target is None
            or target is unit
            or getattr(target, "is_destroyed", False)
            or (callable(getattr(target, "is_alive", None)) and not target.is_alive())
            or not Inventory.has_inventory(target)
        ):
            return False
        st = inv.get_slot(slot)
        t_inv = Inventory.get_readonly(target)
        if st is None or not st.spec.droppable or t_inv is None or not t_inv.can_fit(st):
            return False
        removed = inv.remove_at(slot, st.count)
        if removed is None:
            return False
        overflow = t_inv.add_item(removed.spec, removed.count, extra=removed.extra or None)
        if overflow > 0:
            inv.add_item(removed.spec, overflow, extra=removed.extra or None)
        self._stop_unit(unit)
        bus.emit("inventory:item_given", unit, target, removed)
        return True

    def _tick_transfers(self, _t: Any = None) -> None:
        for hid in list(self._pending_transfers.keys()):
            req = self._pending_transfers.get(hid)
            if req is None:
                continue
            unit = req["unit"]
            if (
                unit is None
                or getattr(unit, "is_destroyed", False)
                or (callable(getattr(unit, "is_alive", None)) and not unit.is_alive())
            ):
                self._pending_transfers.pop(hid, None)
                continue
            inv = Inventory.get_readonly(unit)
            if inv is None:
                self._pending_transfers.pop(hid, None)
                continue
            slot = req["slot"]
            st = inv.get_slot(slot)
            if st is None or st.item_id != req["item_id"]:
                self._pending_transfers.pop(hid, None)
                continue

            if req["op"] == "drop":
                tx, ty = req["tx"], req["ty"]
                if math.hypot(tx - float(unit.x), ty - float(unit.y)) <= ITEM_DROP_RANGE:
                    self._pending_transfers.pop(hid, None)
                    self._execute_drop_now(unit, inv, slot, req["count"], tx, ty)
                else:
                    # 防止身边有敌军自动索敌打断走近丢弃，每 500ms 补发一次移动指令
                    ticks = int(req.get("ticks", 0)) + 1
                    req["ticks"] = ticks
                    if ticks % 5 == 0 and in_war3() and cj is not None and getattr(unit, "game_ref", None) is not None:
                        try:
                            cj.IssuePointOrder(unit.game_ref, "move", tx, ty)
                        except Exception:
                            pass
            elif req["op"] == "give":
                target = req["target"]
                if (
                    target is None
                    or getattr(target, "is_destroyed", False)
                    or (callable(getattr(target, "is_alive", None)) and not target.is_alive())
                ):
                    self._pending_transfers.pop(hid, None)
                    continue
                tx_now, ty_now = float(target.x), float(target.y)
                if math.hypot(tx_now - float(unit.x), ty_now - float(unit.y)) <= ITEM_GIVE_RANGE:
                    self._pending_transfers.pop(hid, None)
                    self._execute_give_now(unit, inv, slot, target)
                elif math.hypot(tx_now - float(req.get("last_tx", tx_now)), ty_now - float(req.get("last_ty", ty_now))) >= 80.0:
                    req["last_tx"] = tx_now
                    req["last_ty"] = ty_now
                    if in_war3() and cj is not None and getattr(unit, "game_ref", None) is not None:
                        try:
                            cj.IssuePointOrder(unit.game_ref, "move", tx_now, ty_now)
                        except Exception:
                            pass

        if not self._pending_transfers and self._transfer_timer is not None:
            self._transfer_timer.remove()
            self._transfer_timer = None

    def clear_pending(self) -> None:
        self._pending_transfers.clear()
        if self._transfer_timer is not None:
            self._transfer_timer.remove()
            self._transfer_timer = None
        if self._cmd_sub is not None and hasattr(self._cmd_sub, "remove"):
            self._cmd_sub.remove()
            self._cmd_sub = None
        self._inited = False

    def _send(self, op: str, unit: Any, **kwargs: Any) -> bool:
        if unit is None or getattr(unit, "is_destroyed", False):
            return False
        hid = int(getattr(unit, "handle_id", 0) or 0)
        if hid <= 0:
            return False
        payload = {"op": op, "u": hid, **kwargs}
        return bool(sync.send(INVENTORY_SYNC_KEY, payload))

    def request_use(self, unit: Any, slot: int) -> bool:
        return self._send("use", unit, s=int(slot))

    def request_equip(self, unit: Any, bag_slot: int, equip_slot: Optional[str] = None) -> bool:
        return self._send("equip", unit, s=int(bag_slot), es=equip_slot or "")

    def request_unequip(self, unit: Any, equip_slot: str, target_bag_slot: Optional[int] = None) -> bool:
        return self._send("unequip", unit, es=str(equip_slot), ts=-1 if target_bag_slot is None else int(target_bag_slot))

    def request_swap(self, unit: Any, from_slot: int, to_slot: int) -> bool:
        return self._send("swap", unit, f=int(from_slot), t=int(to_slot))

    def request_split(self, unit: Any, from_slot: int, to_slot: int, count: int) -> bool:
        return self._send("split", unit, f=int(from_slot), t=int(to_slot), n=int(count))

    def request_cast(
        self,
        unit: Any,
        slot: int,
        *,
        tx: float = 0.0,
        ty: float = 0.0,
        target_hid: int = 0,
    ) -> bool:
        return self._send("cast", unit, s=int(slot), x=round(float(tx), 1), y=round(float(ty), 1), t=int(target_hid))

    def request_drop(
        self,
        unit: Any,
        slot: int,
        count: int = 1,
        *,
        tx: Optional[float] = None,
        ty: Optional[float] = None,
    ) -> bool:
        kw: Dict[str, Any] = {"s": int(slot), "n": int(count)}
        if tx is not None and ty is not None:
            kw["x"] = round(float(tx), 1)
            kw["y"] = round(float(ty), 1)
        return self._send("drop", unit, **kw)

    def request_give(self, unit: Any, slot: int, target_unit: Any) -> bool:
        if target_unit is None or getattr(target_unit, "is_destroyed", False):
            return False
        thid = int(getattr(target_unit, "handle_id", 0) or 0)
        if thid <= 0:
            return False
        return self._send("give", unit, s=int(slot), to=thid)

    def _on_sync_op(self, sender: Any, payload: Any) -> None:
        if not isinstance(payload, dict):
            return
        hid = int(payload.get("u", 0) or 0)
        unit = ObjectManager.get(hid)
        if unit is None or getattr(unit, "is_destroyed", False):
            return
        if not SkillCaster._is_same_player(getattr(unit, "owner", None), sender):
            return
        inv = Inventory.get_readonly(unit)
        if inv is None:
            return
        op = str(payload.get("op", ""))
        if op == "use":
            inv.use_slot(int(payload.get("s", -1)))
        elif op == "cast":
            thid = int(payload.get("t", 0) or 0)
            target = ObjectManager.get(thid) if thid else None
            inv.cast_item_slot(
                int(payload.get("s", -1)),
                player=sender,
                tx=float(payload.get("x", 0.0)),
                ty=float(payload.get("y", 0.0)),
                target=target,
            )
        elif op == "equip":
            es = str(payload.get("es", "")) or None
            inv.equip(int(payload.get("s", -1)), equip_slot=es)
        elif op == "unequip":
            ts = int(payload.get("ts", -1))
            inv.unequip(str(payload.get("es", "")), target_bag_slot=None if ts < 0 else ts)
        elif op == "swap":
            inv.move_or_swap(int(payload.get("f", -1)), int(payload.get("t", -1)))
        elif op == "split":
            inv.split_stack(int(payload.get("f", -1)), int(payload.get("t", -1)), int(payload.get("n", 0)))
        elif op == "drop":
            slot = int(payload.get("s", -1))
            count = int(payload.get("n", 1))
            st = inv.get_slot(slot)
            if st is not None and st.spec.droppable:
                has_pos = "x" in payload and "y" in payload
                tx = float(payload["x"]) if has_pos else None
                ty = float(payload["y"]) if has_pos else None
                if tx is None or ty is None or math.hypot(tx - float(unit.x), ty - float(unit.y)) <= ITEM_DROP_RANGE:
                    self.cancel_pending_transfer(unit)
                    self._execute_drop_now(unit, inv, slot, count, tx, ty)
                else:
                    self._pending_transfers[hid] = {
                        "op": "drop",
                        "unit": unit,
                        "slot": slot,
                        "item_id": st.item_id,
                        "count": count,
                        "tx": tx,
                        "ty": ty,
                    }
                    self._ensure_transfer_timer()
                    if in_war3() and getattr(unit, "game_ref", None) is not None:
                        try:
                            from core.m01_platform import cj

                            if cj is not None:
                                cj.IssuePointOrder(unit.game_ref, "move", tx, ty)
                        except Exception:
                            pass
        elif op == "give":
            from core.m01_platform import cj, log_debug

            slot = int(payload.get("s", -1))
            thid = int(payload.get("to", 0) or 0)
            target = ObjectManager.get(thid) if thid else None
            st = inv.get_slot(slot)
            t_inv = Inventory.get_readonly(target) if target is not None else None
            if (
                target is not None
                and target is not unit
                and not getattr(target, "is_destroyed", False)
                and (not callable(getattr(target, "is_alive", None)) or target.is_alive())
                and st is not None
                and st.spec.droppable
                and t_inv is not None
                and t_inv.can_fit(st)
            ):
                dist = math.hypot(float(target.x) - float(unit.x), float(target.y) - float(unit.y))
                if dist <= ITEM_GIVE_RANGE:
                    self.cancel_pending_transfer(unit)
                    ok = self._execute_give_now(unit, inv, slot, target)
                    log_debug(f"[InvSync] give 即时完成: {hid}->{thid} slot={slot} dist={dist:.1f} ok={ok}")
                else:
                    tx_now, ty_now = float(target.x), float(target.y)
                    self._pending_transfers[hid] = {
                        "op": "give",
                        "unit": unit,
                        "slot": slot,
                        "item_id": st.item_id,
                        "target": target,
                        "last_tx": tx_now,
                        "last_ty": ty_now,
                    }
                    self._ensure_transfer_timer()
                    log_debug(f"[InvSync] give 超距走近: {hid}->{thid} slot={slot} dist={dist:.1f}")
                    if in_war3() and cj is not None and getattr(unit, "game_ref", None) is not None:
                        try:
                            # 使用点移动走到队友脚边（IssueTargetOrder("move") 在魔兽中是跟随，会停在 250~300 码外）
                            cj.IssuePointOrder(unit.game_ref, "move", tx_now, ty_now)
                        except Exception:
                            pass
            else:
                log_debug(
                    f"[InvSync] give 被拦截: u={hid} to={thid} slot={slot} "
                    f"target_ok={target is not None} st_ok={st is not None} t_inv_ok={t_inv is not None}"
                )


inventory_sync = InventorySync()

__all__ = [
    "EquipSlot",
    "INVENTORY_SYNC_KEY",
    "Inventory",
    "InventorySync",
    "ItemCategory",
    "ItemRegistry",
    "ItemSpec",
    "ItemStack",
    "inventory_sync",
    "item_registry",
]
