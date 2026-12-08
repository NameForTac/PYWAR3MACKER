# -*- coding: utf-8 -*-
"""
gameplay/loot_affix.py — M1 装备花样内核（随机词缀 / 传奇机制 / 2x3相邻共鸣 / 吞噬圣物 / 词缀萃取与深渊腐化 / 套装羁绊 / 权重掉落表）

严格零异步：所有随机抽取均通过 core.m01_platform.rand_int / rand_float（同步 RNG），
所有事件与属性变更均在同步战斗逻辑层完成。
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Callable, Dict, List, Optional, Tuple

from combat.c01_attribute import register_attr
from combat.c03_damage import DamageContext, DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c06_missile import Missile
from combat.c10_inventory import Inventory, ItemCategory, ItemSpec, ItemStack
from combat.c11_loot import GroundLoot, world_loot
from combat.c13_mover import MotionPriority, mover_manager
from core.m01_platform import log_info, rand_float, rand_int
from core.m02_event import bus
from core.m05_timer import clock as logic_clock_ms
from core.m16_effect_pool import effect_pool
from core.m17_lightning import lightning_pool

# ==============================================================================
# 1. 词缀池与品质倍率
# ==============================================================================

# 注册 RPG 常用英雄三围与攻速扩展属性（幂等）
for _extra_attr in ("力量", "敏捷", "智力", "攻速"):
    register_attr(_extra_attr, default=0.0)

RARITY_ATTR_MULT: Dict[int, float] = {
    1: 1.0,
    2: 1.4,
    3: 2.0,
    4: 3.2,
    5: 5.0,
}

RARITY_AFFIX_COUNT: Dict[int, Tuple[int, int]] = {
    1: (0, 1),
    2: (1, 2),
    3: (2, 2),
    4: (3, 3),
    5: (3, 4),
}


@dataclass(frozen=True)
class AffixDef:
    affix_id: str
    attr: str
    min_val: float
    max_val: float
    weight: int = 10
    is_percent: bool = False
    corrupt_only: bool = False
    label: str = ""

    def roll(self, scale: float = 1.0) -> Tuple[str, float]:
        raw = rand_float(self.min_val, self.max_val) * float(scale)
        val = round(raw, 3) if self.is_percent else round(raw, 1)
        return (self.attr, val)


DEFAULT_AFFIX_POOL: Tuple[AffixDef, ...] = (
    AffixDef("atk_flat", "攻击", 18.0, 55.0, weight=16),
    AffixDef("str_flat", "力量", 8.0, 26.0, weight=12),
    AffixDef("agi_flat", "敏捷", 8.0, 26.0, weight=12),
    AffixDef("int_flat", "智力", 8.0, 26.0, weight=12),
    AffixDef("crit_rate", "物理暴击率", 0.04, 0.14, weight=11, is_percent=True),
    AffixDef("crit_dmg", "物理暴击伤害", 0.15, 0.45, weight=10, is_percent=True),
    AffixDef("armor_pen", "护甲穿透", 3.0, 12.0, weight=9),
    AffixDef("hp_flat", "生命上限", 250.0, 900.0, weight=14),
    AffixDef("armor_flat", "护甲", 4.0, 14.0, weight=11),
    AffixDef("lifesteal", "吸血", 0.03, 0.10, weight=9, is_percent=True),
    AffixDef("reflect", "反伤", 0.05, 0.16, weight=8, is_percent=True),
    AffixDef("move_spd", "移速", 15.0, 45.0, weight=8),
)

CORRUPT_SUPER_AFFIXES: Tuple[AffixDef, ...] = (
    AffixDef("corrupt_crit_dmg", "物理暴击伤害", 0.80, 1.40, weight=10, is_percent=True, corrupt_only=True, label="腐化·毁灭暴伤"),
    AffixDef("corrupt_pen", "护甲穿透", 25.0, 45.0, weight=10, corrupt_only=True, label="腐化·破甲穿心"),
    AffixDef("corrupt_spd", "移速", 120.0, 200.0, weight=10, corrupt_only=True, label="腐化·疾风破限"),
    AffixDef("corrupt_lifesteal", "吸血", 0.18, 0.30, weight=10, is_percent=True, corrupt_only=True, label="腐化·血神眷顾"),
)

# ==============================================================================
# 2. 6 大传奇机制特效与 4 大套装定义
# ==============================================================================

LEGENDARY_EFFECT_DESCS: Dict[str, str] = {
    "thunder_wrath": "【雷神之怒】每触发 5 次伤害自动向周围 4 敌发射追踪闪电链(1.5×攻击)",
    "abyss_core": "【深渊引力核】施放 R 大招时先将 500 码内敌人强力牵引至目标中心",
    "chrono_hourglass": "【时空沙漏】受到致命伤害时免疫死亡并回溯至 60% 生命(内置 45s CD)",
    "blood_reaper": "【血月收割者】击杀敌人 20% 概率触发血爆(260 码造成 12% 目标最大生命伤害)",
    "gambler_dice": "【狂徒赌徒骰】每次暴击时额外在 50%~380% 之间随机浮动暴击倍率",
    "thorn_crown": "【荆棘皇冠】获得护盾时向周围发射 6 枚穿透荆棘弹幕",
}

SET_BONUS_TABLE: Dict[str, Dict[int, Dict[str, Any]]] = {
    "holy_bastion": {
        2: {"name": "圣光壁垒(2)", "attrs": {"生命上限": 1200.0, "反伤": 0.20}},
        4: {"name": "圣光壁垒(4)", "attrs": {"护甲": 25.0, "反伤": 0.35}, "desc": "强力护盾与反伤共鸣"},
    },
    "star_storm": {
        2: {"name": "星辰风暴(2)", "attrs": {"智力": 45.0, "魔法伤害加成": 0.30}},
        4: {"name": "星辰风暴(4)", "attrs": {"智力": 90.0, "魔法暴击率": 0.25}, "desc": "法强爆发共鸣"},
    },
    "blood_fury": {
        2: {"name": "嗜血狂刃(2)", "attrs": {"物理暴击率": 0.20, "吸血": 0.15}},
        4: {"name": "嗜血狂刃(4)", "attrs": {"物理暴击伤害": 0.80, "攻击": 260.0}, "desc": "暴击斩杀共鸣"},
    },
    "abyss_reaper": {
        2: {"name": "深渊收割(2)", "attrs": {"护甲穿透": 15.0, "攻击": 140.0}},
        4: {"name": "深渊收割(4)", "attrs": {"物理伤害加成": 0.35, "魔法伤害加成": 0.35}, "desc": "全伤增幅共鸣"},
    },
}

_NEXT_ROLLED_ID: int = 1


def _pick_weighted(items: Tuple[AffixDef, ...] | List[Any], weight_fn: Callable[[Any], int]) -> Any:
    total = sum(max(1, int(weight_fn(x))) for x in items)
    r = rand_int(1, max(1, total))
    acc = 0
    for x in items:
        acc += max(1, int(weight_fn(x)))
        if r <= acc:
            return x
    return items[-1]


def roll_equipment(
    *,
    name: str,
    rarity: int = 3,
    base_attrs: Optional[Dict[str, float]] = None,
    icon: str = "",
    equip_slot: str = "weapon",
    set_id: str = "",
    legendary_effect: str = "",
    resonance_bonus: float = 0.0,
    tier: int = 1,
    affix_pool: Tuple[AffixDef, ...] = DEFAULT_AFFIX_POOL,
) -> ItemSpec:
    """生成带随机词缀、品质倍率、套装与传奇机制特效的独立 ItemSpec 实例（100% 同步确定性）。"""
    global _NEXT_ROLLED_ID
    rid = _NEXT_ROLLED_ID
    _NEXT_ROLLED_ID += 1

    rar = max(1, min(5, int(rarity)))
    mult = RARITY_ATTR_MULT.get(rar, 1.0) * (1.0 + 0.35 * max(0, int(tier) - 1))
    attrs: Dict[str, float] = {}
    for k, v in (base_attrs or {}).items():
        attrs[str(k)] = round(float(v) * mult, 3)

    lo, hi = RARITY_AFFIX_COUNT.get(rar, (1, 2))
    affix_n = rand_int(lo, hi) if hi > lo else lo
    rolled_affixes: List[Tuple[str, float]] = []
    used_attrs = set()
    for _ in range(affix_n):
        candidates = [a for a in affix_pool if a.attr not in used_attrs]
        if not candidates:
            break
        picked: AffixDef = _pick_weighted(candidates, lambda a: a.weight)
        used_attrs.add(picked.attr)
        ak, av = picked.roll(scale=1.0 + 0.25 * (rar - 1) + 0.25 * max(0, int(tier) - 1))
        rolled_affixes.append((ak, av))
        attrs[ak] = round(attrs.get(ak, 0.0) + av, 3)

    extra: Dict[str, Any] = {
        "rolled_affixes": rolled_affixes,
        "set_id": str(set_id or ""),
        "legendary_effect": str(legendary_effect or ""),
        "resonance_bonus": float(resonance_bonus or 0.0),
        "tier": int(tier),
        "corrupted": False,
        "corrupt_note": "",
    }
    desc_parts: List[str] = []
    if set_id and set_id in SET_BONUS_TABLE:
        desc_parts.append(f"|cff66ccff[套装] {SET_BONUS_TABLE[set_id][2]['name'].split('(')[0]}|r")
    if resonance_bonus > 0.0:
        desc_parts.append(f"|cff00ffcc[2×3 相邻共鸣] 上下左右相邻格装备全属性 +{int(resonance_bonus * 100)}%|r")
    if legendary_effect and legendary_effect in LEGENDARY_EFFECT_DESCS:
        desc_parts.append(f"|cffffaa00{LEGENDARY_EFFECT_DESCS[legendary_effect]}|r")

    return ItemSpec(
        item_id=f"eq_{rid}",
        name=name,
        category=ItemCategory.EQUIPMENT,
        rarity=rar,
        icon=icon or r"ReplaceableTextures\CommandButtons\BTNFrostmourne.blp",
        equip_slot=equip_slot,
        attrs=attrs,
        desc="\n".join(desc_parts),
        extra=extra,
    )


def create_resonance_core(name: str = "炽焰共鸣魔核", bonus: float = 0.35, rarity: int = 4) -> ItemSpec:
    """创建用于 2×3 背包相邻共鸣的特殊魔核装备。"""
    return roll_equipment(
        name=name,
        rarity=rarity,
        base_attrs={"攻击": 35.0, "生命上限": 350.0},
        icon=r"ReplaceableTextures\CommandButtons\BTNOrbOfFire.blp",
        equip_slot="accessory",
        resonance_bonus=bonus,
    )


# ==============================================================================
# 3. 词缀萃取转移 & 深渊腐化仪式
# ==============================================================================


def extract_affix_from_item(spec: ItemSpec, affix_index: int = 0) -> Optional[Tuple[str, float]]:
    """从装备上萃取指定下标的随机词缀作为词缀符文 (attr, val)。"""
    affixes = list(spec.extra.get("rolled_affixes") or [])
    if not (0 <= affix_index < len(affixes)):
        return None
    return (str(affixes[affix_index][0]), float(affixes[affix_index][1]))


def transfer_affix_to_item(target_spec: ItemSpec, affix: Tuple[str, float]) -> ItemSpec:
    """将萃取出的词缀符文打入目标装备，返回更新后的新 ItemSpec（不可变替换，便于刷新修饰器）。"""
    ak, av = str(affix[0]), float(affix[1])
    new_attrs = dict(target_spec.attrs)
    new_attrs[ak] = round(new_attrs.get(ak, 0.0) + av, 3)
    new_extra = dict(target_spec.extra)
    affixes = list(new_extra.get("rolled_affixes") or [])
    affixes.append((ak, av))
    new_extra["rolled_affixes"] = affixes
    return ItemSpec(
        item_id=f"{target_spec.item_id}_t",
        name=target_spec.name,
        category=target_spec.category,
        rarity=target_spec.rarity,
        icon=target_spec.icon,
        equip_slot=target_spec.equip_slot,
        attrs=new_attrs,
        desc=target_spec.desc,
        extra=new_extra,
    )


def corrupt_equipment(spec: ItemSpec, *, force_outcome: Optional[str] = None) -> Tuple[ItemSpec, str]:
    """
    深渊腐化仪式（每件装备限 1 次，不可逆）：
    - 'ascend' (35%): 额外新增 1 条腐化超模词缀
    - 'surge'  (25%): 现有全部属性放大 1.3x ~ 1.8x
    - 'mutate' (25%): 附加一条随机传奇特效
    - 'curse'  (15%): 攻击/主属性翻倍 (2.0x)，但护甲 -15（双刃剑）
    """
    if spec.extra.get("corrupted"):
        return (spec, "already_corrupted")

    if force_outcome in ("ascend", "surge", "mutate", "curse"):
        outcome = force_outcome
    else:
        r = rand_int(1, 100)
        if r <= 35:
            outcome = "ascend"
        elif r <= 60:
            outcome = "surge"
        elif r <= 85:
            outcome = "mutate"
        else:
            outcome = "curse"

    new_attrs = dict(spec.attrs)
    new_extra = dict(spec.extra)
    new_extra["corrupted"] = True
    desc_line = ""

    if outcome == "ascend":
        picked: AffixDef = _pick_weighted(CORRUPT_SUPER_AFFIXES, lambda a: a.weight)
        ak, av = picked.roll(1.0)
        new_attrs[ak] = round(new_attrs.get(ak, 0.0) + av, 3)
        desc_line = f"|cffff44ff[深渊升华] 附加超模词条 {ak} +{av:g}|r"
    elif outcome == "surge":
        mult = round(rand_float(1.30, 1.80), 2)
        for k in list(new_attrs.keys()):
            new_attrs[k] = round(new_attrs[k] * mult, 3)
        desc_line = f"|cffff44ff[深渊狂飙] 全属性放大 {mult:.2f}x|r"
    elif outcome == "mutate":
        eff_keys = list(LEGENDARY_EFFECT_DESCS.keys())
        eff_id = eff_keys[rand_int(0, len(eff_keys) - 1)]
        new_extra["legendary_effect"] = eff_id
        desc_line = f"|cffff44ff[深渊异变] 觉醒 {LEGENDARY_EFFECT_DESCS[eff_id]}|r"
    else:
        for k in ("攻击", "力量", "敏捷", "智力"):
            if k in new_attrs:
                new_attrs[k] = round(new_attrs[k] * 2.0, 2)
        new_attrs["护甲"] = round(new_attrs.get("护甲", 0.0) - 15.0, 1)
        desc_line = "|cffff2255[深渊诅咒] 进攻属性 2.0x，但护甲 -15|r"

    new_extra["corrupt_note"] = desc_line
    new_desc = f"{spec.desc}\n{desc_line}".strip()
    out_spec = ItemSpec(
        item_id=f"{spec.item_id}_corrupt",
        name=f"[腐化]{spec.name}",
        category=spec.category,
        rarity=spec.rarity,
        icon=spec.icon,
        equip_slot=spec.equip_slot,
        attrs=new_attrs,
        desc=new_desc,
        extra=new_extra,
    )
    return (out_spec, outcome)


# ==============================================================================
# 4. 装备花样运行时系统（吞噬圣物 + 2x3 相邻共鸣 + 套装羁绊 + 6 大传奇特效）
# ==============================================================================

# 2x3 网格（槽位 0..5）：行0=[0,1,2]，行1=[3,4,5] 的上下左右正相邻关系
_ADJACENT_SLOTS: Dict[int, Tuple[int, ...]] = {
    0: (1, 3),
    1: (0, 2, 4),
    2: (1, 5),
    3: (0, 4),
    4: (1, 3, 5),
    5: (2, 4),
}


class HeroEquipmentSystem:
    """挂载于单位实例的装备花样运行时（吞噬、2×3 共鸣、套装、传奇特效）。"""

    MAX_DEVOUR = 8

    def __init__(self, unit: Any) -> None:
        self.unit = unit
        self.devoured: List[ItemSpec] = []
        self._hit_counter: int = 0
        self._chrono_ready_ms: int = 0
        self._active_effects: set[str] = set()
        self._active_sets: Dict[str, int] = {}

    @classmethod
    def of(cls, unit: Any) -> "HeroEquipmentSystem":
        sys_obj = getattr(unit, "_equip_flower_sys", None)
        if sys_obj is None:
            sys_obj = cls(unit)
            setattr(unit, "_equip_flower_sys", sys_obj)
        return sys_obj

    @classmethod
    def get_readonly(cls, unit: Any) -> Optional["HeroEquipmentSystem"]:
        return getattr(unit, "_equip_flower_sys", None)

    def devour_slot(self, slot_idx: int) -> Optional[ItemSpec]:
        """将 6 格背包中指定槽位的紫/橙装吞噬为体内圣物（保留 60% 属性 + 100% 传奇特效）。"""
        if len(self.devoured) >= self.MAX_DEVOUR:
            return None
        inv = Inventory.of(self.unit)
        st = inv.get_slot(slot_idx)
        if st is None or st.spec.rarity < 3:
            return None
        spec = st.spec
        inv.remove_at(slot_idx, 1)
        self.devoured.append(spec)
        self.recompute_all()
        log_info(f"[Equip] {getattr(self.unit, 'name', '英雄')} 吞噬圣物 [{spec.name}] ({len(self.devoured)}/{self.MAX_DEVOUR})")
        return spec

    def corrupt_slot(self, slot_idx: int, *, force_outcome: Optional[str] = None) -> Tuple[bool, str]:
        """对背包指定槽位装备执行深渊腐化仪式并即时刷新修饰器。"""
        inv = Inventory.of(self.unit)
        st = inv.get_slot(slot_idx)
        if st is None or st.spec.extra.get("corrupted"):
            return (False, "invalid_or_corrupted")
        new_spec, outcome = corrupt_equipment(st.spec, force_outcome=force_outcome)
        inv.remove_at(slot_idx, 1)
        inv.add_item(new_spec, 1)
        self.recompute_all()
        return (True, outcome)

    def recompute_all(self) -> None:
        """重算：1) 吞噬圣物 60% 属性；2) 2×3 魔核相邻 +35% 共鸣；3) 套装 2/4 件羁绊；4) 传奇特效表。"""
        u = self.unit
        if u is None or getattr(u, "is_destroyed", False):
            return

        # 清理旧修饰器
        if hasattr(u, "_attr_ctx"):
            ctx = u._attr_ctx()
            ctx.remove_modifiers_by_source("equip:devour")
            ctx.remove_modifiers_by_source("equip:resonance")
            ctx.remove_modifiers_by_source("equip:set_bonus")

        devour_attrs: Dict[str, float] = {}
        res_attrs: Dict[str, float] = {}
        set_counts: Dict[str, int] = {}
        effects: set[str] = set()

        # 1. 统计已吞噬圣物（60% 基础属性 + 100% 传奇特效 + 计入套装件数）
        for sp in self.devoured:
            for ak, av in sp.attrs.items():
                devour_attrs[ak] = round(devour_attrs.get(ak, 0.0) + float(av) * 0.60, 3)
            sid = sp.extra.get("set_id")
            if sid:
                set_counts[sid] = set_counts.get(sid, 0) + 1
            eff = sp.extra.get("legendary_effect")
            if eff:
                effects.add(eff)

        # 2. 扫描 2×3 背包：收集套装/传奇特效 + 计算魔核相邻共鸣
        inv = Inventory.get_readonly(u)
        if inv is not None:
            slots = [inv.get_slot(i) for i in range(6)]
            for i, st in enumerate(slots):
                if st is None:
                    continue
                sp = st.spec
                sid = sp.extra.get("set_id")
                if sid:
                    set_counts[sid] = set_counts.get(sid, 0) + 1
                eff = sp.extra.get("legendary_effect")
                if eff:
                    effects.add(eff)
                rb = float(sp.extra.get("resonance_bonus", 0.0) or 0.0)
                if rb > 0.0:
                    for nb in _ADJACENT_SLOTS.get(i, ()):
                        nb_st = slots[nb]
                        if nb_st is None:
                            continue
                        for ak, av in nb_st.spec.attrs.items():
                            res_attrs[ak] = round(res_attrs.get(ak, 0.0) + float(av) * rb, 3)

        # 3. 计算套装 2/4 件羁绊属性
        set_attrs: Dict[str, float] = {}
        for sid, cnt in set_counts.items():
            tiers = SET_BONUS_TABLE.get(sid)
            if not tiers:
                continue
            for req_n, cfg in tiers.items():
                if cnt >= req_n:
                    for ak, av in cfg.get("attrs", {}).items():
                        set_attrs[ak] = round(set_attrs.get(ak, 0.0) + float(av), 3)

        if devour_attrs and hasattr(u, "add_modifier"):
            u.add_modifier(devour_attrs, source="equip:devour")
        if res_attrs and hasattr(u, "add_modifier"):
            u.add_modifier(res_attrs, source="equip:resonance")
        if set_attrs and hasattr(u, "add_modifier"):
            u.add_modifier(set_attrs, source="equip:set_bonus")

        self._active_effects = effects
        self._active_sets = set_counts

    def has_effect(self, effect_id: str) -> bool:
        return effect_id in self._active_effects

    def active_sets_summary(self) -> Dict[str, int]:
        return dict(self._active_sets)


class EquipmentFlowerRuntime:
    """全局装备花样事件总线桥接（监听背包变更、伤害、击杀、R 施法自动触发传奇特效）。"""

    def __init__(self) -> None:
        self._inited: bool = False

    def init(self) -> None:
        if self._inited:
            return
        self._inited = True
        bus.on("inventory:changed", self._on_inv_changed)
        bus.on("combat:damaging", self._on_damaging)
        bus.on("combat:damaged", self._on_damaged)
        bus.on("combat:unit_killed", self._on_unit_killed)
        bus.on("gameplay:ultimate_cast", self._on_ultimate_cast)

    def _on_inv_changed(self, unit: Any, _inv: Any = None) -> None:
        if unit is not None and not getattr(unit, "is_destroyed", False):
            HeroEquipmentSystem.of(unit).recompute_all()

    def _on_damaging(self, ctx: DamageContext) -> None:
        # 1. 狂徒赌徒骰：暴击倍率随机浮动 50%~380%
        src = ctx.source
        if src is not None and ctx.is_critical:
            sys_src = HeroEquipmentSystem.get_readonly(src)
            if sys_src is not None and sys_src.has_effect("gambler_dice"):
                ctx.final_damage *= rand_float(0.50, 3.80)

        # 2. 时空沙漏：致命伤害免死回溯至 60% 生命 (45s CD)
        tgt = ctx.target
        est_dmg = float(ctx.final_damage if ctx.final_damage > 0.0 else getattr(ctx, "raw_damage", 0.0))
        if tgt is not None and not ctx.cancelled and est_dmg >= float(getattr(tgt, "life", 0.0)):
            sys_tgt = HeroEquipmentSystem.get_readonly(tgt)
            now = logic_clock_ms()
            if sys_tgt is not None and sys_tgt.has_effect("chrono_hourglass") and now >= sys_tgt._chrono_ready_ms:
                sys_tgt._chrono_ready_ms = now + 45000
                ctx.cancelled = True
                ctx.final_damage = 0.0
                if hasattr(tgt, "set") and hasattr(tgt, "max_life"):
                    tgt.set("生命", max(1.0, float(tgt.max_life) * 0.60))
                effect_pool.play_once(r"Abilities\Spells\Human\Resurrect\ResurrectTarget.mdl", tgt.x, tgt.y, duration_ms=600)

    def _on_damaged(self, ctx: DamageContext) -> None:
        # 雷神之怒：每 5 次命中自动发 4 跳追踪闪电链
        src = ctx.source
        if src is None or ctx.cancelled or ctx.final_damage <= 0.0 or ctx.extra.get("from_equip_fx"):
            return
        sys_src = HeroEquipmentSystem.get_readonly(src)
        if sys_src is not None and sys_src.has_effect("thunder_wrath"):
            sys_src._hit_counter += 1
            if sys_src._hit_counter >= 5:
                sys_src._hit_counter = 0
                cands = units_in_circle(ctx.target.x, ctx.target.y, 460.0, enemy_of=src.owner)
                dmg_val = max(20.0, float(src.get("攻击")) * 1.5)
                for enemy in cands[:4]:
                    lightning_pool.acquire_between("CLPB", src, enemy, duration_ms=260)
                    deal_damage(src, enemy, dmg_val, kind=DamageKind.MAGICAL, extra={"from_equip_fx": True})

    def _on_unit_killed(self, killer: Any, victim: Any = None, *_args: Any) -> None:
        # 血月收割者：击杀 20% 概率触发 12% 目标最大生命范围血爆
        if killer is None or victim is None:
            return
        sys_k = HeroEquipmentSystem.get_readonly(killer)
        if sys_k is not None and sys_k.has_effect("blood_reaper"):
            if rand_int(1, 100) <= 20:
                boom = max(40.0, float(getattr(victim, "max_life", 100.0)) * 0.12)
                effect_pool.play_once(r"Objects\Spawnmodels\Human\HumanLargeDeathExplode\HumanLargeDeathExplode.mdl", victim.x, victim.y, duration_ms=500)
                for e in units_in_circle(victim.x, victim.y, 260.0, enemy_of=killer.owner):
                    deal_damage(killer, e, boom, kind=DamageKind.MAGICAL, extra={"from_equip_fx": True})

    def _on_ultimate_cast(self, caster: Any, tx: float, ty: float) -> None:
        # 深渊引力核：放 R 大招时先把 500 码敌人拉到中心
        if caster is None:
            return
        sys_c = HeroEquipmentSystem.get_readonly(caster)
        if sys_c is not None and sys_c.has_effect("abyss_core"):
            for e in units_in_circle(tx, ty, 500.0, enemy_of=caster.owner):
                mover_manager.pull(e, tx, ty, speed=520.0, duration_ms=280, stop_radius=90.0, priority=MotionPriority.NORMAL, involuntary=True)


# ==============================================================================
# 5. 权重掉落表（LootTable）
# ==============================================================================


@dataclass(frozen=True)
class LootEntry:
    weight: int
    factory: Callable[[int], ItemSpec]  # fn(tier) -> ItemSpec


class LootTable:
    """按权重抽取并直接生成地面光柱掉落物。"""

    def __init__(self, entries: Optional[List[LootEntry]] = None) -> None:
        self._entries: List[LootEntry] = list(entries or [])

    def add(self, weight: int, factory: Callable[[int], ItemSpec]) -> "LootTable":
        self._entries.append(LootEntry(weight=max(1, int(weight)), factory=factory))
        return self

    def roll_spec(self, tier: int = 1) -> Optional[ItemSpec]:
        if not self._entries:
            return None
        entry: LootEntry = _pick_weighted(self._entries, lambda e: e.weight)
        return entry.factory(tier)

    def drop_at(self, x: float, y: float, *, tier: int = 1, count: int = 1) -> List[GroundLoot]:
        out: List[GroundLoot] = []
        for i in range(max(1, int(count))):
            sp = self.roll_spec(tier=tier)
            if sp is None:
                continue
            ang = rand_float(0.0, math.tau)
            dist = 40.0 + i * 28.0
            gl = world_loot.spawn(ItemStack(sp, 1), x + math.cos(ang) * dist, y + math.sin(ang) * dist)
            if gl is not None:
                out.append(gl)
        return out


def build_default_boss_loot_table() -> LootTable:
    """M1 默认 Boss 掉落表（含套装、共鸣魔核、6 大传奇机制神装）。"""
    tbl = LootTable()
    tbl.add(25, lambda t: roll_equipment(name="圣光壁垒战甲", rarity=4, tier=t, base_attrs={"生命上限": 800, "护甲": 12}, set_id="holy_bastion", equip_slot="armor"))
    tbl.add(25, lambda t: roll_equipment(name="嗜血狂刃大剑", rarity=4, tier=t, base_attrs={"攻击": 95, "物理暴击率": 0.10}, set_id="blood_fury", equip_slot="weapon"))
    tbl.add(20, lambda t: create_resonance_core("炽焰共鸣魔核", bonus=0.35, rarity=4))
    tbl.add(15, lambda t: roll_equipment(name="雷神之怒", rarity=5, tier=t, base_attrs={"攻击": 140, "攻速": 0.35}, legendary_effect="thunder_wrath", set_id="star_storm"))
    tbl.add(10, lambda t: roll_equipment(name="时空沙漏", rarity=5, tier=t, base_attrs={"生命上限": 1000, "护甲": 15}, legendary_effect="chrono_hourglass", equip_slot="accessory"))
    tbl.add(10, lambda t: roll_equipment(name="狂徒赌徒骰", rarity=5, tier=t, base_attrs={"攻击": 110, "物理暴击率": 0.18}, legendary_effect="gambler_dice", equip_slot="accessory"))
    tbl.add(10, lambda t: roll_equipment(name="深渊引力核", rarity=5, tier=t, base_attrs={"智力": 55, "魔法伤害加成": 0.25}, legendary_effect="abyss_core", set_id="abyss_reaper", equip_slot="accessory"))
    return tbl


equip_flower_runtime = EquipmentFlowerRuntime()
default_boss_loot_table = build_default_boss_loot_table()

__all__ = [
    "AffixDef",
    "CORRUPT_SUPER_AFFIXES",
    "DEFAULT_AFFIX_POOL",
    "EquipmentFlowerRuntime",
    "HeroEquipmentSystem",
    "LEGENDARY_EFFECT_DESCS",
    "LootEntry",
    "LootTable",
    "SET_BONUS_TABLE",
    "build_default_boss_loot_table",
    "corrupt_equipment",
    "create_resonance_core",
    "default_boss_loot_table",
    "equip_flower_runtime",
    "extract_affix_from_item",
    "roll_equipment",
    "transfer_affix_to_item",
]
