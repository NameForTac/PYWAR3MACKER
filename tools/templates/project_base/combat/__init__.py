"""独立战斗内核包（combat）。

依赖方向严格单向：systems/ -> combat/ -> core/ -> jass
"""

from combat.c01_attribute import (
    ATTR_SPECS,
    AttrModifier,
    AttrSpec,
    AttrValue,
    UnitAttributes,
    calc_final,
    register_attr,
)
from combat.c02_buff import (
    BuffInstance,
    BuffManager,
    BuffPolarity,
    BuffSpec,
    StackPolicy,
    get_buffs,
)
from combat.c03_damage import (
    DamageContext,
    DamageKind,
    DamagePipeline,
    damage_pipeline,
    deal_damage,
)
from combat.c04_ability import Ability
from combat.c05_group import (
    SpatialGrid,
    lowest_hp_unit,
    nearest_unit,
    spatial_grid,
    units_in_circle,
)
from combat.c06_missile import Missile
from combat.c07_skill import CastContext, SkillBook, SkillInstance, SkillSpec, TargetType
from combat.c08_caster import SKILL_CAST_SYNC_KEY, SkillCaster, skill_caster
from combat.c09_command import CommandExecutor, CommandRecord, command_executor
from combat.c10_inventory import (
    INVENTORY_SYNC_KEY,
    EquipSlot,
    Inventory,
    InventorySync,
    ItemCategory,
    ItemRegistry,
    ItemSpec,
    ItemStack,
    inventory_sync,
    item_registry,
)
from combat.c11_loot import (
    DEFAULT_LOOT_MODEL,
    LOOT_PICKUP_SYNC_KEY,
    RARITY_VISUALS,
    GroundLoot,
    RarityVisual,
    WorldLootManager,
    world_loot,
)
from combat.c12_state import (
    StateManager,
    UnitState,
    unit_can_attack,
    unit_can_cast,
    unit_can_move,
    unit_has_state,
    unit_has_tag,
)
from combat.c13_mover import MotionPriority, MoverManager, MoverTask, mover_manager
from combat.c14_geometry import (
    TelegraphHandle,
    TelegraphManager,
    telegraph,
    units_in_cone,
    units_in_line,
    units_in_ring,
)

__all__ = [
    "ATTR_SPECS",
    "Ability",
    "AttrModifier",
    "AttrSpec",
    "AttrValue",
    "BuffInstance",
    "BuffManager",
    "BuffPolarity",
    "BuffSpec",
    "CommandExecutor",
    "CommandRecord",
    "DEFAULT_LOOT_MODEL",
    "DamageContext",
    "DamageKind",
    "DamagePipeline",
    "EquipSlot",
    "GroundLoot",
    "INVENTORY_SYNC_KEY",
    "Inventory",
    "InventorySync",
    "ItemCategory",
    "ItemRegistry",
    "ItemSpec",
    "ItemStack",
    "LOOT_PICKUP_SYNC_KEY",
    "Missile",
    "MotionPriority",
    "MoverManager",
    "MoverTask",
    "RARITY_VISUALS",
    "RarityVisual",
    "SKILL_CAST_SYNC_KEY",
    "SkillBook",
    "SkillCaster",
    "SkillInstance",
    "SkillSpec",
    "SpatialGrid",
    "StackPolicy",
    "StateManager",
    "TargetType",
    "TelegraphHandle",
    "TelegraphManager",
    "CastContext",
    "UnitAttributes",
    "UnitState",
    "WorldLootManager",
    "calc_final",
    "command_executor",
    "damage_pipeline",
    "deal_damage",
    "get_buffs",
    "inventory_sync",
    "item_registry",
    "lowest_hp_unit",
    "mover_manager",
    "nearest_unit",
    "register_attr",
    "skill_caster",
    "spatial_grid",
    "telegraph",
    "unit_can_attack",
    "unit_can_cast",
    "unit_can_move",
    "unit_has_state",
    "unit_has_tag",
    "units_in_circle",
    "units_in_cone",
    "units_in_line",
    "units_in_ring",
    "world_loot",
]
