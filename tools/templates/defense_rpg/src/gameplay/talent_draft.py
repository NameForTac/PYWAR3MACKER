# -*- coding: utf-8 -*-
"""
gameplay/talent_draft.py — 局内三选一天赋与技能进化引擎（20 张天赋卡 + 联机同步选择 + 自动触发节点）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from combat.c02_buff import BuffManager, BuffSpec
from combat.c03_damage import DamageContext, DamageKind, deal_damage
from combat.c05_group import units_in_circle
from combat.c07_skill import SkillBook
from combat.c13_mover import mover_manager
from core import Player, Unit, bus, lightning_pool, log_info
from core.m01_platform import rand_float, rand_int
from ui.u11_sync_bridge import ui_sync


@dataclass(frozen=True)
class TalentCard:
    """单张局内三选一天赋/进化卡定义。"""

    talent_id: str
    name: str
    category: str  # "evolution" | "growth" | "synergy"
    rarity: int  # 2=蓝 3=紫 4=橙
    desc: str
    attrs: Dict[str, float] = field(default_factory=dict)
    hook_tag: str = ""
    max_stacks: int = 3


# 首批 20 张核心天赋与技能形态进化卡
TALENT_POOL: List[TalentCard] = [
    # --- A. 技能形态进化（橙/紫） ---
    TalentCard("evo_multishot", "多重弹幕", "evolution", 4, "直线/弹道技能额外增加 2 枚扇形齐射，攻击 +18%", {"攻击": 180.0}, "multishot", 2),
    TalentCard("evo_chain_lightning", "雷霆连锁", "evolution", 4, "任意暴击有 30% 概率触发 4 跳追踪闪电链", {"物理暴击率": 0.08}, "chain_lightning", 2),
    TalentCard("evo_earthshatter", "天崩地裂", "evolution", 4, "技能爆发范围 +35%，附加额外力量/智力冲击伤害", {"力量": 120.0, "智力": 120.0}, "earthshatter", 2),
    TalentCard("evo_gravity_well", "引力黑洞", "evolution", 4, "施放大招时先将 450 码内所有敌人强行牵引至中心", {"技能增强": 0.25}, "gravity_well", 1),
    TalentCard("evo_haste_cast", "极速施法", "evolution", 3, "全技能冷却缩减 15%，攻速 +30%", {"攻速": 0.30}, "haste_cast", 3),
    TalentCard("evo_shatter_strike", "破灭重击", "evolution", 3, "暴击伤害 +65%，攻击穿透目标 20% 护甲", {"物理暴击伤害": 0.65}, "shatter_strike", 3),
    # --- B. 成长与经济祝福（蓝/绿/紫） ---
    TalentCard("gro_slaughter_feast", "杀戮盛宴", "growth", 3, "每击杀 1 名敌人永久获得 +15 攻击力", {"攻击": 100.0}, "slaughter_feast", 3),
    TalentCard("gro_golden_hand", "黄金之手", "growth", 2, "击杀怪物额外获得 +40% 金币收益", {}, "golden_hand", 3),
    TalentCard("gro_lucky_beam", "幸运光柱", "growth", 3, "装备掉落品质权重提升，史诗/传说掉率翻倍", {}, "lucky_beam", 2),
    TalentCard("gro_sanctuary_guard", "圣域守护", "growth", 2, "英雄与基地护甲 +25，最大生命 +2500", {"护甲": 25.0, "生命上限": 2500.0}, "", 3),
    TalentCard("gro_berserk_blood", "嗜血狂战", "growth", 3, "攻击 +320，吸血 +12%，攻速 +25%", {"攻击": 320.0, "吸血": 0.12, "攻速": 0.25}, "", 3),
    TalentCard("gro_titan_body", "巨人之躯", "growth", 2, "力量 +160，生命上限 +4000，生命恢复 +80/s", {"力量": 160.0, "生命上限": 4000.0, "生命恢复": 80.0}, "", 3),
    TalentCard("gro_arcane_surge", "秘法涌流", "growth", 2, "智力 +180，技能增强 +28%，魔法恢复 +20/s", {"智力": 180.0, "技能增强": 0.28}, "", 3),
    # --- C. 羁绊共鸣（紫/橙） ---
    TalentCard("syn_crit_cdr", "暴击减CD", "synergy", 4, "每次暴击立即减少全部技能剩余冷却 0.3 秒", {"物理暴击率": 0.10}, "crit_cdr", 2),
    TalentCard("syn_overheal_shield", "溢血化盾", "synergy", 3, "吸血与治疗溢出部分 100% 转化为护盾", {"吸血": 0.10}, "overheal_shield", 2),
    TalentCard("syn_executioner", "处决大师", "synergy", 3, "对生命低于 35% 的敌人造成伤害额外 +45%", {"攻击": 200.0}, "executioner", 2),
    TalentCard("syn_unyielding", "坚韧不屈", "synergy", 3, "护甲 +40，减伤 +12%，受致命压制时大幅减缓", {"护甲": 40.0, "减伤": 0.12}, "", 2),
    TalentCard("syn_fury_resonance", "狂暴共鸣", "synergy", 3, "物理暴击率 +18%，物理暴击伤害 +45%", {"物理暴击率": 0.18, "物理暴击伤害": 0.45}, "", 3),
    TalentCard("syn_mana_feedback", "魔力反哺", "synergy", 2, "法术暴击率 +20%，技能增强 +32%", {"法术暴击率": 0.20, "技能增强": 0.32}, "", 3),
    TalentCard("syn_wind_tempest", "疾风骤雨", "synergy", 3, "敏捷 +180，移速 +120，攻速 +40%", {"敏捷": 180.0, "移速": 120.0, "攻速": 0.40}, "", 3),
]

TALENT_MAP: Dict[str, TalentCard] = {c.talent_id: c for c in TALENT_POOL}
LEVEL_TRIGGER_NODES: Tuple[int, ...] = (5, 10, 15, 20, 25)


class HeroTalentState:
    """挂载在单个英雄上的天赋构筑状态与被动联动执行器。"""

    _INSTANCES: Dict[int, "HeroTalentState"] = {}

    def __init__(self, hero: Unit) -> None:
        self.hero = hero
        self.picked: Dict[str, int] = {}  # talent_id -> stacks
        self.pending_choices: List[TalentCard] = []
        self.free_reroll_left: int = 0
        self.triggered_levels: Set[int] = set()
        self.slaughter_bonus: float = 0.0

    @classmethod
    def of(cls, hero: Unit) -> "HeroTalentState":
        hid = id(hero)
        inst = cls._INSTANCES.get(hid)
        if inst is None:
            inst = cls(hero)
            cls._INSTANCES[hid] = inst
        return inst

    @classmethod
    def get_readonly(cls, hero: Unit) -> Optional["HeroTalentState"]:
        return cls._INSTANCES.get(id(hero))

    @classmethod
    def clear_for(cls, hero: Unit) -> None:
        cls._INSTANCES.pop(id(hero), None)

    def stacks_of(self, talent_id: str) -> int:
        return self.picked.get(talent_id, 0)

    def has_hook(self, hook_tag: str) -> int:
        total = 0
        for tid, st in self.picked.items():
            card = TALENT_MAP.get(tid)
            if card is not None and card.hook_tag == hook_tag:
                total += st
        return total

    def apply_card(self, talent_id: str) -> Optional[TalentCard]:
        card = TALENT_MAP.get(talent_id)
        if card is None:
            return None
        cur = self.picked.get(talent_id, 0)
        if cur >= card.max_stacks:
            return None
        self.picked[talent_id] = cur + 1
        if card.attrs:
            self.hero.add_modifier(dict(card.attrs), source=f"talent:{talent_id}:{cur + 1}")
        self.pending_choices.clear()
        self.free_reroll_left = 0
        bus.emit("gameplay:talent_picked", self.hero, card)
        log_info(f"[Talent] {getattr(self.hero, 'name', '英雄')} 选择天赋 [{card.name}] ({cur + 1}/{card.max_stacks})")
        return card


class TalentDraftManager:
    """全局三选一天赋控制器（同步抽卡 + 联机广播选择 + 战斗联动钩子）。"""

    def __init__(self) -> None:
        self._inited = False
        self._hero_resolver: Optional[Callable[[int], Optional[Unit]]] = None

    def bind_hero_resolver(self, resolver: Callable[[int], Optional[Unit]]) -> None:
        self._hero_resolver = resolver

    def init(self) -> None:
        if self._inited:
            return
        self._inited = True
        ui_sync.on("gameplay:talent_pick", self._on_sync_pick)
        ui_sync.on("gameplay:talent_reroll", self._on_sync_reroll)
        bus.on("combat:damaging", self._on_damaging)
        bus.on("combat:damaged", self._on_damaged)
        bus.on("combat:unit_killed", self._on_unit_killed)
        bus.on("gameplay:ultimate_cast", self._on_ultimate_cast)
        bus.on("combat:healed", self._on_healed)

    def offer_draft(self, hero: Unit, *, min_rarity: int = 2, reason: str = "升级进化") -> List[TalentCard]:
        """为指定英雄同步抽取 3 张不重复且未满层的天赋卡，并赋予 3 秒安全护盾。"""
        state = HeroTalentState.of(hero)
        candidates = [
            c for c in TALENT_POOL if c.rarity >= min_rarity and state.stacks_of(c.talent_id) < c.max_stacks
        ]
        if len(candidates) < 3:
            candidates = [c for c in TALENT_POOL if state.stacks_of(c.talent_id) < c.max_stacks]
        pool = list(candidates)
        chosen: List[TalentCard] = []
        while pool and len(chosen) < 3:
            idx = rand_int(0, len(pool) - 1)
            chosen.append(pool.pop(idx))
        state.pending_choices = chosen
        state.free_reroll_left = 1

        # 选卡防暴毙保护：3 秒安全护盾
        shield_val = max(300.0, float(hero.max_life) * 0.25)
        BuffManager.of(hero).add(
            BuffSpec(buff_id="talent_pick_shield", name="进化庇护", duration_ms=3000, modifiers={"护盾": shield_val}),
            source=hero,
        )
        bus.emit("gameplay:talent_offered", hero, chosen, reason)
        return chosen

    def check_level_trigger(self, hero: Unit, level: int) -> Optional[List[TalentCard]]:
        """检查英雄等级节点（5/10/15/20/25），到达即触发三选一。"""
        state = HeroTalentState.of(hero)
        for node in LEVEL_TRIGGER_NODES:
            if level >= node and node not in state.triggered_levels:
                state.triggered_levels.add(node)
                return self.offer_draft(hero, min_rarity=3 if node >= 15 else 2, reason=f"Lv.{node} 突破")
        return None

    def pick_talent(self, hero: Unit, talent_id: str) -> Optional[TalentCard]:
        state = HeroTalentState.of(hero)
        valid_ids = {c.talent_id for c in state.pending_choices}
        if valid_ids and talent_id not in valid_ids:
            return None
        return state.apply_card(talent_id)

    def reroll_draft(self, hero: Unit) -> List[TalentCard]:
        state = HeroTalentState.of(hero)
        if state.free_reroll_left <= 0:
            return state.pending_choices
        state.free_reroll_left -= 1
        old_ids = {c.talent_id for c in state.pending_choices}
        candidates = [
            c for c in TALENT_POOL if c.talent_id not in old_ids and state.stacks_of(c.talent_id) < c.max_stacks
        ]
        if len(candidates) < 3:
            candidates = [c for c in TALENT_POOL if state.stacks_of(c.talent_id) < c.max_stacks]
        pool = list(candidates)
        chosen: List[TalentCard] = []
        while pool and len(chosen) < 3:
            chosen.append(pool.pop(rand_int(0, len(pool) - 1)))
        state.pending_choices = chosen
        bus.emit("gameplay:talent_offered", hero, chosen, "免费刷新")
        return chosen

    def request_pick(self, talent_id: str) -> None:
        ui_sync.emit_click("gameplay:talent_pick", {"talent_id": talent_id})

    def request_reroll(self) -> None:
        ui_sync.emit_click("gameplay:talent_reroll", {})

    def _on_sync_pick(self, player: Any, _btn: Any = None, payload: Any = None) -> None:
        if not isinstance(payload, dict) or not self._hero_resolver:
            return
        pid = int(getattr(player, "id", player))
        hero = self._hero_resolver(pid)
        if hero is not None:
            self.pick_talent(hero, str(payload.get("talent_id", "")))

    def _on_sync_reroll(self, player: Any, _btn: Any = None, _payload: Any = None) -> None:
        if not self._hero_resolver:
            return
        pid = int(getattr(player, "id", player))
        hero = self._hero_resolver(pid)
        if hero is not None:
            self.reroll_draft(hero)

    # ---- 天赋实时战斗联动钩子 ----
    def _on_damaging(self, ctx: DamageContext) -> None:
        src = ctx.source
        tgt = ctx.target
        if src is None or tgt is None:
            return
        st = HeroTalentState.get_readonly(src)
        if st is None:
            return
        # 处决大师：目标生命 < 35% 增伤 +45%/层
        exec_st = st.has_hook("executioner")
        if exec_st > 0 and float(tgt.max_life) > 0.0 and (float(tgt.life) / float(tgt.max_life)) < 0.35:
            ctx.damage_mult *= 1.0 + 0.45 * exec_st

    def _on_damaged(self, ctx: DamageContext) -> None:
        src = ctx.source
        tgt = ctx.target
        if src is None or tgt is None or ctx.cancelled or ctx.final_damage <= 0.0 or ctx.extra.get("from_talent_fx"):
            return
        st = HeroTalentState.get_readonly(src)
        if st is None:
            return
        if ctx.is_critical:
            # 雷霆连锁：暴击 30% 触发 4 跳闪电链
            chain_st = st.has_hook("chain_lightning")
            if chain_st > 0 and rand_float(0.0, 1.0) <= 0.30 * chain_st:
                cands = units_in_circle(tgt.x, tgt.y, 440.0, enemy_of=src.owner)
                dmg_v = max(25.0, float(src.get("攻击")) * 1.2 * chain_st)
                for e in cands[:4]:
                    lightning_pool.acquire_between("CLPB", src, e, duration_ms=260)
                    deal_damage(src, e, dmg_v, kind=DamageKind.MAGICAL, can_crit=False, extra={"from_talent_fx": True})
            # 暴击减CD：每次暴击全技能冷却 -0.3s
            cdr_st = st.has_hook("crit_cdr")
            if cdr_st > 0:
                for sk in SkillBook.of(src).all_skills():
                    sk.reduce_cooldown(300 * cdr_st)

    def _on_unit_killed(self, killer: Any, victim: Any = None, *_args: Any) -> None:
        if killer is None:
            return
        st = HeroTalentState.get_readonly(killer)
        if st is None:
            return
        # 杀戮盛宴：每杀 1 怪永久 +15 攻击/层
        feast = st.has_hook("slaughter_feast")
        if feast > 0:
            st.slaughter_bonus += 15.0 * feast
            killer.add_modifier({"攻击": st.slaughter_bonus}, source="talent:slaughter_feast_acc")
        # 黄金之手：击杀额外 +40% 金币/层
        gold_st = st.has_hook("golden_hand")
        if gold_st > 0:
            killer.owner.gold += int(12 * gold_st)

    def _on_ultimate_cast(self, caster: Unit, *_args: Any) -> None:
        st = HeroTalentState.get_readonly(caster)
        if st is None:
            return
        # 引力黑洞：大招先将 450 码敌人拉向中心
        if st.has_hook("gravity_well") > 0:
            for e in units_in_circle(caster.x, caster.y, 450.0, enemy_of=caster.owner):
                mover_manager.pull(e, caster.x, caster.y, speed=720.0, duration_ms=320)

    def _on_healed(self, _src: Any, target: Unit, amount: float) -> None:
        st = HeroTalentState.get_readonly(target)
        if st is None or st.has_hook("overheal_shield") <= 0:
            return
        overflow = max(0.0, (float(target.life) + float(amount)) - float(target.max_life))
        if overflow > 1.0:
            cap = float(target.max_life) * 0.60
            BuffManager.of(target).add(
                BuffSpec(buff_id="talent_overheal_shield", name="溢血护盾", duration_ms=6000, shield=min(cap, overflow)),
                source=target,
            )


talent_draft_manager = TalentDraftManager()

__all__ = [
    "HeroTalentState",
    "LEVEL_TRIGGER_NODES",
    "TALENT_MAP",
    "TALENT_POOL",
    "TalentCard",
    "TalentDraftManager",
    "talent_draft_manager",
]
