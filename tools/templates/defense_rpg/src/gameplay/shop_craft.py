# -*- coding: utf-8 -*-
"""
gameplay/shop_craft.py — 商店、基础装备升阶树、词缀重铸、15 英雄专属橙武与联机同步
（纯游戏逻辑层，所有联网操作通过 ui_sync 广播，杜绝联机分叉）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from combat.c10_inventory import EquipSlot, Inventory, ItemCategory, ItemSpec, item_registry
from core import Player, Unit, bus, log_info
from core.m01_platform import rand_int
from gameplay.loot_affix import (
    HeroEquipmentSystem,
    corrupt_equipment,
    create_resonance_core,
    extract_affix_from_item,
    roll_equipment,
    transfer_affix_to_item,
)
from ui.u11_sync_bridge import ui_sync


@dataclass(frozen=True)
class ShopOffer:
    """商店可购/可升阶条目。"""

    offer_id: str
    name: str
    category: str  # "gear" | "consumable" | "service" | "core"
    gold_cost: int = 0
    lumber_cost: int = 0
    tier: int = 1
    slot: EquipSlot = EquipSlot.WEAPON
    rarity: int = 2
    base_attrs: Dict[str, float] = field(default_factory=dict)
    desc: str = ""
    upgrade_from: str = ""


# 基础升阶装备线（1~5 阶，经典防守清晰成长路线）
BASIC_UPGRADE_OFFERS: List[ShopOffer] = [
    ShopOffer(
        "wpn_t1", "精钢长剑 (1阶)", "gear", gold_cost=400, tier=1, slot=EquipSlot.WEAPON, rarity=1,
        base_attrs={"攻击": 65.0, "攻速": 0.12}, desc="基础武器 1 阶：攻击 +65，攻速 +12%",
    ),
    ShopOffer(
        "wpn_t2", "圣银战刃 (2阶)", "gear", gold_cost=1200, lumber_cost=2, tier=2, slot=EquipSlot.WEAPON, rarity=2,
        base_attrs={"攻击": 220.0, "攻速": 0.22, "物理暴击率": 0.08}, upgrade_from="wpn_t1",
        desc="由精钢长剑升阶：攻击 +220，攻速 +22%，暴击 +8%",
    ),
    ShopOffer(
        "wpn_t3", "暗金斩魂剑 (3阶)", "gear", gold_cost=3500, lumber_cost=8, tier=3, slot=EquipSlot.WEAPON, rarity=3,
        base_attrs={"攻击": 720.0, "攻速": 0.35, "物理暴击率": 0.15, "吸血": 0.08}, upgrade_from="wpn_t2",
        desc="由圣银战刃升阶：攻击 +720，攻速 +35%，暴击 +15%，吸血 +8%",
    ),
    ShopOffer(
        "wpn_t4", "深渊裁决巨剑 (4阶)", "gear", gold_cost=9000, lumber_cost=25, tier=4, slot=EquipSlot.WEAPON, rarity=4,
        base_attrs={"攻击": 2200.0, "攻速": 0.50, "物理暴击率": 0.22, "物理暴击伤害": 0.45, "吸血": 0.14}, upgrade_from="wpn_t3",
        desc="史诗武器 4 阶：攻击 +2200，暴击 +22%，暴伤 +45%，吸血 +14%",
    ),
    ShopOffer(
        "wpn_t5", "创世圣域神刃 (5阶)", "gear", gold_cost=24000, lumber_cost=60, tier=5, slot=EquipSlot.WEAPON, rarity=5,
        base_attrs={"攻击": 6800.0, "攻速": 0.70, "物理暴击率": 0.30, "物理暴击伤害": 0.85, "吸血": 0.22}, upgrade_from="wpn_t4",
        desc="传说武器 5 阶：攻击 +6800，全战斗属性拉满，可附带随机神级词缀",
    ),
    ShopOffer(
        "arm_t1", "锁子护甲 (1阶)", "gear", gold_cost=350, tier=1, slot=EquipSlot.ARMOR, rarity=1,
        base_attrs={"护甲": 14.0, "生命上限": 600.0}, desc="基础防具 1 阶：护甲 +14，生命 +600",
    ),
    ShopOffer(
        "arm_t2", "圣殿板甲 (2阶)", "gear", gold_cost=1100, lumber_cost=2, tier=2, slot=EquipSlot.ARMOR, rarity=2,
        base_attrs={"护甲": 36.0, "生命上限": 2200.0, "生命恢复": 25.0}, upgrade_from="arm_t1",
        desc="由锁子护甲升阶：护甲 +36，生命 +2200，回血 +25",
    ),
    ShopOffer(
        "arm_t3", "龙鳞战铠 (3阶)", "gear", gold_cost=3200, lumber_cost=8, tier=3, slot=EquipSlot.ARMOR, rarity=3,
        base_attrs={"护甲": 85.0, "生命上限": 7500.0, "减伤": 0.10}, upgrade_from="arm_t2",
        desc="由圣殿板甲升阶：护甲 +85，生命 +7500，减伤 +10%",
    ),
    ShopOffer(
        "core_basic", "炽焰共鸣魔核", "core", gold_cost=2500, lumber_cost=6, tier=2, slot=EquipSlot.ACCESSORY, rarity=4,
        base_attrs={"攻击": 180.0}, desc="2×3 邻格共鸣核心：令背包上下左右相邻装备全属性 +35%",
    ),
    ShopOffer(
        "svc_reforge", "词缀重铸石（洗练槽0）", "service", gold_cost=800, lumber_cost=3, tier=1,
        desc="保留装备品阶与基础属性，重新随机所有词缀与传奇特效",
    ),
    ShopOffer(
        "svc_corrupt", "深渊腐化祭坛（赌槽0）", "service", gold_cost=1500, lumber_cost=5, tier=2,
        desc="高风险高回报：升阶 / 词缀暴走 / 异变传奇特效 / 诅咒（+25%攻但-15%血）",
    ),
    ShopOffer(
        "svc_devour", "圣物吞噬仪式（吞槽0）", "service", gold_cost=1200, lumber_cost=4, tier=2,
        desc="将 3 星以上装备吞噬为体内圣物（保留 60% 属性 + 100% 传奇特效，上限 8 件）",
    ),
]

SHOP_OFFER_MAP: Dict[str, ShopOffer] = {o.offer_id: o for o in BASIC_UPGRADE_OFFERS}


# 15 位英雄专属橙武注册表（通关专属试炼房解锁，随击杀/等级成长）
EXCLUSIVE_WEAPONS: Dict[str, Tuple[str, Dict[str, float], str, str]] = {
    "h01_paladin": ("破晓圣裁大剑", {"攻击": 3200.0, "力量": 450.0, "护甲": 45.0}, "immortal_aegis", "圣焰熔炉上限+100%，R 核爆范围+150"),
    "h02_archmage": ("星轨万象权杖", {"智力": 520.0, "技能增强": 0.55, "魔法上限": 1500.0}, "endless_echo", "星轨信标上限+2，Q 射线额外齐射 1 道"),
    "h03_blademaster": ("猩红饮血妖刀", {"攻击": 3600.0, "敏捷": 480.0, "物理暴击率": 0.30, "吸血": 0.25}, "blood_core", "血怒上限提升至 30 层，R 斩击+4 段"),
    "h04_frostlord": ("永冬霜狱之哀", {"力量": 350.0, "智力": 450.0, "护甲": 35.0}, "chrono_hourglass", "霜魂获取效率翻倍，碎冰溅射范围+100"),
    "h05_alchemist": ("贤者黄金圣杯", {"攻击": 2800.0, "力量": 420.0, "攻速": 0.45}, "gambler_dice", "黄金战力上限提升至 +400%，E 点金冷却-4s"),
    "h06_forgemaster": ("泰坦雷霆神锤", {"攻击": 3100.0, "力量": 500.0, "物理暴击伤害": 0.60}, "thunder_wrath", "雷霆铁砧强化上限提升至 20 次"),
    "h07_demonhunter": ("双生暗影埃辛诺斯", {"攻击": 3400.0, "敏捷": 520.0, "物理暴击率": 0.28}, "blood_core", "双形态切换额外获得 2 秒 100% 暴击"),
    "h08_necromancer": ("天灾蚀骨法典", {"智力": 540.0, "技能增强": 0.50, "生命上限": 5000.0}, "endless_echo", "骷髅上限提升至 24 只，尸爆伤害+40%"),
    "h09_windranger": ("苍穹追风神弓", {"攻击": 3300.0, "敏捷": 500.0, "移速": 180.0}, "thunder_wrath", "风神律动最高解锁 12 支分裂箭"),
    "h10_earthshaker": ("裂地创世图腾", {"攻击": 3000.0, "力量": 560.0, "生命上限": 6500.0}, "immortal_aegis", "W 巨力图腾增幅提升至 750% 攻击"),
    "h11_shadowassassin": ("绝影月轮双刃", {"攻击": 3500.0, "敏捷": 540.0, "物理暴击伤害": 0.90}, "gambler_dice", "暗影残像上限+2，残像继承 90% 攻击"),
    "h12_pyromancer": ("焚世不朽火羽", {"智力": 560.0, "技能增强": 0.65, "法术暴击率": 0.25}, "endless_echo", "焚世余烬每层伤害翻倍，凤凰复活冷却减半"),
    "h13_starwarden": ("星界月华长弓", {"攻击": 3100.0, "敏捷": 420.0, "智力": 420.0}, "thunder_wrath", "环绕月刃增至 6 把且攻速加成翻倍"),
    "h14_tinker": ("机械领主核心矩阵", {"攻击": 3200.0, "敏捷": 400.0, "智力": 400.0}, "endless_echo", "炮台上限提升至 8 座，超载持续+4秒"),
    "h15_pitlord": ("深渊灭世魔戟", {"攻击": 3600.0, "力量": 580.0, "生命上限": 8000.0}, "blood_core", "深渊吞噬顺劈上限提升至 600 码"),
}


def grant_exclusive_weapon(hero_unit: Unit, hero_id: str) -> Optional[ItemSpec]:
    """为指定英雄铸造并交付其专属橙武（通关专属试炼房调用）。"""
    entry = EXCLUSIVE_WEAPONS.get(hero_id)
    if entry is None:
        return None
    name, attrs, fx_id, special_desc = entry
    item_id = f"excl_{hero_id}_{rand_int(1000, 9999)}"
    spec = ItemSpec(
        item_id=item_id,
        name=f"[专属]{name}",
        category=ItemCategory.EQUIPMENT,
        equip_slot=EquipSlot.WEAPON,
        rarity=5,
        attrs=dict(attrs),
        desc=f"|cffff8800专属橙武|r · {special_desc}",
        extra={
            "exclusive_hero": hero_id,
            "legendary_effect": fx_id,
            "tier": 5,
            "affixes": [{"id": "excl_growth", "name": "专属成长", "attr": "攻击", "value": 500.0}],
        },
    )
    item_registry.register(spec)
    inv = Inventory.of(hero_unit, capacity=6)
    inv.add_item(spec, 1)
    HeroEquipmentSystem.of(hero_unit).recompute_all()
    log_info(f"[ShopCraft] {getattr(hero_unit, 'name', '英雄')} 解锁专属橙武 [{spec.name}]")
    return spec


class ShopCraftManager:
    """商店、升阶、重铸、腐化、吞噬与词缀转移的权威逻辑控制器（全联机同步）。"""

    def __init__(self) -> None:
        self._hero_resolver: Optional[Callable[[int], Optional[Unit]]] = None
        self._sync_registered: bool = False

    def bind_hero_resolver(self, resolver: Callable[[int], Optional[Unit]]) -> None:
        self._hero_resolver = resolver

    def init_sync(self) -> None:
        if self._sync_registered:
            return
        self._sync_registered = True
        ui_sync.on("gameplay:shop_action", self._on_sync_action)

    def _on_sync_action(self, player: Any, _btn: Any = None, payload: Any = None) -> None:
        if not isinstance(payload, dict):
            return
        pid = int(getattr(player, "id", player))
        hero = self._hero_resolver(pid) if self._hero_resolver else None
        if hero is None or getattr(hero, "is_destroyed", False):
            return
        action = str(payload.get("action", ""))
        ok, msg = False, ""
        if action == "buy":
            ok, msg = self.buy_offer(hero, str(payload.get("offer_id", "")))
        elif action == "reforge":
            ok, msg = self.reforge_slot(hero, int(payload.get("slot", 0)))
        elif action == "corrupt":
            ok, msg = self.corrupt_slot(hero, int(payload.get("slot", 0)))
        elif action == "devour":
            ok, msg = self.devour_slot(hero, int(payload.get("slot", 0)))
        elif action == "transfer":
            ok, msg = self.transfer_affix(hero, int(payload.get("src_slot", 0)), int(payload.get("dst_slot", 1)))
        if msg:
            color = "|cff00ff88" if ok else "|cffff5555"
            Player(pid).send_message(f"{color}[锻造商店]|r {msg}", 8.0)

    def request_action(self, action: str, **kwargs: Any) -> None:
        """客户端 UI 按钮调用入口：经 ui_sync 安全广播到全部客户端执行。"""
        payload = {"action": action, **kwargs}
        ui_sync.emit_click("gameplay:shop_action", payload)

    @staticmethod
    def _spend(player: Player, gold: int, lumber: int) -> bool:
        if gold > 0 and player.gold < gold:
            return False
        if lumber > 0 and player.lumber < lumber:
            return False
        if gold > 0:
            player.gold -= gold
        if lumber > 0:
            player.lumber -= lumber
        return True

    def buy_offer(self, hero: Unit, offer_id: str) -> Tuple[bool, str]:
        offer = SHOP_OFFER_MAP.get(offer_id)
        if offer is None:
            return False, "未知商店条目"
        player = hero.owner
        inv = Inventory.of(hero, capacity=6)

        if offer.category == "service":
            if offer.offer_id == "svc_reforge":
                return self.reforge_slot(hero, 0, gold_cost=offer.gold_cost, lumber_cost=offer.lumber_cost)
            if offer.offer_id == "svc_corrupt":
                return self.corrupt_slot(hero, 0, gold_cost=offer.gold_cost, lumber_cost=offer.lumber_cost)
            if offer.offer_id == "svc_devour":
                return self.devour_slot(hero, 0, gold_cost=offer.gold_cost, lumber_cost=offer.lumber_cost)
            return False, "未知服务"

        # 升阶检查：需要背包中存在前置装备
        upgrade_slot: Optional[int] = None
        if offer.upgrade_from:
            for idx, st in enumerate(inv.all_slots()):
                if st is not None and st.spec.extra.get("offer_id") == offer.upgrade_from:
                    upgrade_slot = idx
                    break
            if upgrade_slot is None:
                return False, f"缺少前置装备: {offer.upgrade_from}"

        if not self._spend(player, offer.gold_cost, offer.lumber_cost):
            return False, "金币或木材不足"

        if upgrade_slot is not None:
            inv.remove_at(upgrade_slot, 1)

        if offer.category == "core":
            spec = create_resonance_core(offer.name, 0.35, rarity=offer.rarity)
        else:
            spec = roll_equipment(
                name=offer.name,
                equip_slot=offer.slot.value if hasattr(offer.slot, "value") else str(offer.slot),
                rarity=offer.rarity,
                tier=offer.tier,
                base_attrs=dict(offer.base_attrs),
            )
        spec.extra["offer_id"] = offer.offer_id
        inv.add_item(spec, 1)
        HeroEquipmentSystem.of(hero).recompute_all()
        bus.emit("gameplay:shop_purchased", hero, offer_id, spec)
        return True, f"成功获得 [{spec.name}]"

    def reforge_slot(self, hero: Unit, slot_idx: int, *, gold_cost: int = 800, lumber_cost: int = 3) -> Tuple[bool, str]:
        inv = Inventory.of(hero, capacity=6)
        st = inv.get_slot(slot_idx)
        if st is None or st.spec.category != ItemCategory.EQUIPMENT:
            return False, "目标槽位无装备"
        player = hero.owner
        if not self._spend(player, gold_cost, lumber_cost):
            return False, "重铸资源不足"
        old = st.spec
        tier = int(old.extra.get("tier", 1))
        base_attrs = {k: float(v) for k, v in old.attrs.items() if k in ("攻击", "护甲", "生命上限", "攻速", "移速")}
        new_spec = roll_equipment(
            name=old.name.split(" · ")[0],
            equip_slot=(old.equip_slot.value if hasattr(old.equip_slot, "value") else str(old.equip_slot or "weapon")),
            rarity=old.rarity,
            tier=tier,
            base_attrs=base_attrs or {"攻击": 100.0 * tier},
            set_id=str(old.extra.get("set_id", "")),
        )
        if "offer_id" in old.extra:
            new_spec.extra["offer_id"] = old.extra["offer_id"]
        inv.remove_at(slot_idx, 1)
        inv.add_item(new_spec, 1)
        HeroEquipmentSystem.of(hero).recompute_all()
        bus.emit("gameplay:item_reforged", hero, new_spec)
        return True, f"词缀重铸完成: [{new_spec.name}]"

    def corrupt_slot(self, hero: Unit, slot_idx: int, *, gold_cost: int = 1500, lumber_cost: int = 5) -> Tuple[bool, str]:
        player = hero.owner
        if not self._spend(player, gold_cost, lumber_cost):
            return False, "腐化资源不足"
        ok, outcome = HeroEquipmentSystem.of(hero).corrupt_slot(slot_idx)
        return ok, outcome

    def devour_slot(self, hero: Unit, slot_idx: int, *, gold_cost: int = 1200, lumber_cost: int = 4) -> Tuple[bool, str]:
        player = hero.owner
        if not self._spend(player, gold_cost, lumber_cost):
            return False, "吞噬仪式资源不足"
        sp = HeroEquipmentSystem.of(hero).devour_slot(slot_idx)
        if sp is None:
            return False, "仅 3 星及以上装备可吞噬（或已达 8 件上限）"
        return True, f"成功吞噬圣物 [{sp.name}]"

    def transfer_affix(
        self, hero: Unit, src_slot: int, dst_slot: int, *, gold_cost: int = 1000, lumber_cost: int = 4
    ) -> Tuple[bool, str]:
        inv = Inventory.of(hero, capacity=6)
        src_st = inv.get_slot(src_slot)
        dst_st = inv.get_slot(dst_slot)
        if src_st is None or dst_st is None or src_slot == dst_slot:
            return False, "需要两个不同槽位的装备"
        player = hero.owner
        if not self._spend(player, gold_cost, lumber_cost):
            return False, "词缀转移资源不足"
        affix = extract_affix_from_item(src_st.spec)
        if affix is None:
            return False, "源装备无可萃取词缀"
        inv.remove_at(src_slot, 1)
        transfer_affix_to_item(dst_st.spec, affix)
        HeroEquipmentSystem.of(hero).recompute_all()
        return True, f"成功将词缀 [{affix.get('name', '词缀')}] 转移至 [{dst_st.name}]"


shop_craft_manager = ShopCraftManager()

__all__ = [
    "BASIC_UPGRADE_OFFERS",
    "EXCLUSIVE_WEAPONS",
    "SHOP_OFFER_MAP",
    "ShopCraftManager",
    "ShopOffer",
    "grant_exclusive_weapon",
    "shop_craft_manager",
]
