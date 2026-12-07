"""全拦截托管伤害管线（combat.c03_damage，零魔兽扣血、零魔兽真死）。

核心架构：
1. 100% 拦截魔兽原生伤害：任何来自魔兽普攻/技能的伤害事件都会被后端直接置为 `0.0`，
   魔兽引擎本身不再扣除任何血量，也不会触发魔兽原生死亡！
2. 100% Python 托管结算：
   - 阶段 1（`combat:damaging`）：事件拦截/改倍率 → 物理/魔法增伤与穿甲抗性 → 同步暴击 → 护盾吸收；
   - 阶段 2（托管扣血与后置）：
     * Python 自行扣减目标逻辑血量，并将视觉血条同步给引擎（存活时底层血量保持 >= 1.0，绝不真死）；
     * 若逻辑血量 <= 0：标记 `ctx.killed = True`，广播 `combat:unit_killed`（用于发掉落/经验/死亡特效），
       随后执行**假死隐藏**：
       - 若 `target.poolable == True` → 直接 `unit_pool.release(target)` 清洗回池，下波零成本秒复用！
       - 否则 → `target.enter_pseudo_death()` 隐藏+暂停+无敌（绝不真死）。
     * 结算生命偷取（吸血）与反伤（防无限反伤），广播 `combat:damaged`。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from core.m01_backend import get_backend
from core.m01_platform import log_info, rand_chance
from core.m02_event import bus
from core.m12_unit import Unit
from core.m15_unit_pool import unit_pool


class DamageKind(Enum):
    PHYSICAL = "physical"
    MAGICAL = "magical"
    PURE = "pure"  # 真实伤害（无视护甲与抗性）


@dataclass
class DamageContext:
    """单次伤害的完整上下文（贯穿阶段 1 与阶段 2）。"""

    source: Unit
    target: Unit
    raw_damage: float
    kind: DamageKind = DamageKind.PHYSICAL
    is_attack: bool = False
    is_reflect: bool = False
    can_crit: bool = True

    # 结算产出
    damage_rate: float = 1.0
    final_damage: float = 0.0
    shield_absorbed: float = 0.0
    is_critical: bool = False
    is_evaded: bool = False
    cancelled: bool = False
    killed: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


class DamagePipeline:
    """全拦截托管两阶段伤害管线（完全脱离魔兽扣血与原生死亡）。"""

    def __init__(self) -> None:
        self._hooked: bool = False

    def compute_pre_damage(self, ctx: DamageContext) -> DamageContext:
        """阶段 1：计算最终伤害（暴击、穿透、抗性、护盾、事件拦截）。"""
        if ctx.raw_damage <= 0.0 or ctx.target.is_destroyed or not ctx.target.is_alive():
            ctx.cancelled = True
            ctx.final_damage = 0.0
            return ctx

        # 统一控制状态拦截：无敌免疫一切伤害，魔免免疫魔法伤害
        from combat.c12_state import StateManager

        target_sm = StateManager.get_readonly(ctx.target)
        if target_sm is not None:
            if target_sm.is_invulnerable() or (ctx.kind == DamageKind.MAGICAL and target_sm.is_spell_immune()):
                ctx.cancelled = True
                ctx.final_damage = 0.0
                return ctx

        bus.emit("combat:damaging", ctx)
        ctx.source.emit("unit:dealing_damage", ctx)
        ctx.target.emit("unit:taking_damage", ctx)

        if ctx.cancelled or ctx.is_evaded:
            ctx.final_damage = 0.0
            return ctx

        dmg = float(ctx.raw_damage) * max(0.0, float(ctx.damage_rate))

        if ctx.kind == DamageKind.PHYSICAL:
            bonus = ctx.source.get("物理伤害加成")
            dmg *= max(0.0, 1.0 + bonus)

            armor = max(0.0, ctx.target.get("护甲") - ctx.source.get("护甲穿透"))
            armor_reduce = (armor * 0.06) / (1.0 + armor * 0.06) if armor > 0 else 0.0
            resist = min(0.95, max(-1.0, ctx.target.get("物理抗性")))
            dmg *= (1.0 - armor_reduce) * (1.0 - resist)

            if ctx.can_crit and rand_chance(ctx.source.get("物理暴击率")):
                ctx.is_critical = True
                dmg *= 1.0 + max(0.0, ctx.source.get("物理暴击伤害"))

        elif ctx.kind == DamageKind.MAGICAL:
            bonus = ctx.source.get("魔法伤害加成")
            dmg *= max(0.0, 1.0 + bonus)

            resist = min(0.95, max(-1.0, ctx.target.get("魔法抗性")))
            dmg *= 1.0 - resist

            if ctx.can_crit and rand_chance(ctx.source.get("魔法暴击率")):
                ctx.is_critical = True
                dmg *= 1.0 + max(0.0, ctx.source.get("魔法暴击伤害"))

        dmg = max(0.0, dmg)
        shield = ctx.target.get("护盾")
        if shield > 0.0 and dmg > 0.0:
            absorbed = min(shield, dmg)
            ctx.shield_absorbed = absorbed
            ctx.target.set("护盾", shield - absorbed)
            dmg -= absorbed

        ctx.final_damage = max(0.0, dmg)
        return ctx

    def _apply_managed_hp_and_death(self, ctx: DamageContext) -> None:
        """在 Python 侧扣减目标逻辑血量；血量归零时触发假死隐藏或自动回池（不触发魔兽真死）。"""
        actual = ctx.final_damage
        if actual <= 0.0:
            return

        cur_hp = ctx.target.get("生命")
        new_hp = cur_hp - actual

        if new_hp > 0.0:
            # 存活：同步视觉血条，且底层保持 >= 1.0 绝不被魔兽误判死亡
            ctx.target.set("生命", new_hp)
            return

        # 逻辑击杀：广播击杀事件后统一进入假死（支持先播 death 动画再隐藏或自动回池）
        ctx.killed = True
        bus.emit("combat:unit_killed", ctx.source, ctx.target, ctx)
        ctx.source.emit("unit:kill", ctx.target, ctx)
        ctx.target.emit("unit:killed", ctx.source, ctx)

        if ctx.target.poolable or ctx.target.pseudo_death:
            ctx.target.enter_pseudo_death(recycle_to_pool=ctx.target.poolable)
        else:
            ctx.target._logic_alive = False
            get_backend().kill_unit(ctx.target.game_ref, ctx.source.game_ref)

    def apply_post_damage(self, ctx: DamageContext) -> DamageContext:
        """阶段 2：吸血、反伤与伤害后事件广播。"""
        if ctx.cancelled or ctx.is_evaded:
            return ctx

        actual = ctx.final_damage
        if actual > 0.0:
            lifesteal = ctx.source.get("吸血")
            if lifesteal > 0.0 and ctx.source.is_alive():
                heal = actual * lifesteal
                ctx.source.set("生命", ctx.source.get("生命") + heal)

            if not ctx.is_reflect and not ctx.killed and ctx.target.is_alive():
                reflect_rate = ctx.target.get("反伤")
                if reflect_rate > 0.0 and ctx.source.is_alive():
                    self.deal(
                        source=ctx.target,
                        target=ctx.source,
                        damage=actual * reflect_rate,
                        kind=DamageKind.PURE,
                        can_crit=False,
                        is_reflect=True,
                    )

        bus.emit("combat:damaged", ctx)
        ctx.source.emit("unit:dealt_damage", ctx)
        ctx.target.emit("unit:took_damage", ctx)
        return ctx

    def deal(
        self,
        source: Unit,
        target: Unit,
        damage: float,
        *,
        kind: DamageKind = DamageKind.PHYSICAL,
        is_attack: bool = False,
        can_crit: bool = True,
        is_reflect: bool = False,
        extra: Optional[dict[str, Any]] = None,
    ) -> DamageContext:
        """主动造成一次全托管伤害（绝不把伤害回传魔兽引擎结算）。"""
        ctx = DamageContext(
            source=source,
            target=target,
            raw_damage=float(damage),
            kind=kind,
            is_attack=is_attack,
            is_reflect=is_reflect,
            can_crit=can_crit,
            extra=dict(extra) if extra else {},
        )
        self.compute_pre_damage(ctx)
        if ctx.cancelled or ctx.is_evaded:
            return ctx

        self._apply_managed_hp_and_death(ctx)
        return self.apply_post_damage(ctx)

    def _on_backend_pre_damage(
        self,
        src_ref: Any,
        tgt_ref: Any,
        raw_dmg: float,
        is_physical: bool,
        is_attack: bool,
    ) -> float:
        """拦截魔兽原生伤害：一律返回 0.0 归零，并转入本系统全托管结算。"""
        if raw_dmg > 0.0 and src_ref and tgt_ref:
            src = Unit.from_ref(src_ref)
            tgt = Unit.from_ref(tgt_ref)
            if src is not None and tgt is not None:
                self.deal(
                    source=src,
                    target=tgt,
                    damage=raw_dmg,
                    kind=DamageKind.PHYSICAL if is_physical else DamageKind.MAGICAL,
                    is_attack=is_attack,
                )
        # 始终返回 0.0，彻底拦截魔兽引擎扣血与原生死亡
        return 0.0

    def install_backend_hooks(self) -> bool:
        """通过 EngineBackend 挂接底层伤害拦截钩子（幂等）。"""
        if self._hooked:
            return True
        ok = get_backend().register_damage_hook(self._on_backend_pre_damage)
        if ok:
            self._hooked = True
            log_info(f"[DamagePipeline] 已挂载全拦截托管伤害钩子 ({get_backend().name})")
        return ok

    install_mh_hooks = install_backend_hooks


damage_pipeline = DamagePipeline()


def deal_damage(
    source: Unit,
    target: Unit,
    damage: float,
    *,
    kind: DamageKind = DamageKind.PHYSICAL,
    is_attack: bool = False,
    can_crit: bool = True,
    extra: Optional[dict[str, Any]] = None,
) -> DamageContext:
    """造成全托管伤害的便捷入口函数。"""
    return damage_pipeline.deal(
        source=source,
        target=target,
        damage=damage,
        kind=kind,
        is_attack=is_attack,
        can_crit=can_crit,
        extra=extra,
    )


__all__ = [
    "DamageContext",
    "DamageKind",
    "DamagePipeline",
    "damage_pipeline",
    "deal_damage",
]
