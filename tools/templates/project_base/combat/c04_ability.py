"""战斗内核 04：技能系统（combat.c04_ability）。

整合原生 JASS + MHAPI（冷却/充能/前后摇/隐藏禁用/主动释放/自定义数据）+ KKAPI（动态提示等）。
支持传四字码字符串（如 'A001'）或整数 ID。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from core.m01_platform import cj, in_war3, mh_call
from utils.id_tools import I2ID, ID2I

if TYPE_CHECKING:
    from core.m12_unit import Unit


def _to_aid(ability_id: int | str) -> int:
    return ID2I(ability_id) if isinstance(ability_id, str) else int(ability_id)


class Ability:
    """绑定到具体单位与技能 ID 的技能操作句柄。"""

    def __init__(self, unit: "Unit", ability_id: int | str) -> None:
        self.unit = unit
        self.ability_id: int = _to_aid(ability_id)

    @property
    def type_code(self) -> str:
        return I2ID(self.ability_id) if self.ability_id else ""

    def add(self) -> bool:
        return self.unit.add_ability(self.ability_id)

    def remove(self) -> bool:
        return self.unit.remove_ability(self.ability_id)

    @property
    def level(self) -> int:
        return self.unit.get_ability_level(self.ability_id)

    @level.setter
    def level(self, value: int) -> None:
        self.unit.set_ability_level(self.ability_id, max(1, int(value)))

    def has(self) -> bool:
        return self.level > 0

    # --- MHAPI 冷却与充能 ---

    def is_on_cooldown(self) -> bool:
        return bool(mh_call("MHAbility_IsOnCooldown", self.unit.game_ref, self.ability_id, default=False))

    @property
    def cooldown(self) -> float:
        return float(mh_call("MHAbility_GetCooldown", self.unit.game_ref, self.ability_id, default=0.0))

    @cooldown.setter
    def cooldown(self, seconds: float) -> None:
        mh_call("MHAbility_SetCooldown", self.unit.game_ref, self.ability_id, max(0.0, float(seconds)))

    def reset_cooldown(self) -> None:
        self.cooldown = 0.0

    @property
    def charges(self) -> int:
        return int(mh_call("MHAbility_GetChargeCount", self.unit.game_ref, self.ability_id, default=0))

    @charges.setter
    def charges(self, value: int) -> None:
        mh_call("MHAbility_SetChargeState", self.unit.game_ref, self.ability_id, True)
        mh_call("MHAbility_SetChargeCount", self.unit.game_ref, self.ability_id, max(0, int(value)))

    def set_charge_text(self, text: str) -> None:
        mh_call("MHAbility_SetChargeText", self.unit.game_ref, self.ability_id, str(text))

    # --- MHAPI 显隐、禁用、前后摇与强制施法 ---

    def set_hidden(self, hidden: bool) -> None:
        mh_call("MHAbility_Hide", self.unit.game_ref, self.ability_id, bool(hidden))

    def set_disabled(self, disabled: bool, hide: bool = False) -> None:
        mh_call("MHAbility_Disable", self.unit.game_ref, self.ability_id, bool(disabled), bool(hide))

    def set_castpoint(self, seconds: float) -> None:
        mh_call("MHAbility_SetCastpoint", self.unit.game_ref, self.ability_id, max(0.0, float(seconds)))

    def set_backswing(self, seconds: float) -> None:
        mh_call("MHAbility_SetBackswing", self.unit.game_ref, self.ability_id, max(0.0, float(seconds)))

    def cast(
        self,
        *,
        target: Optional[Any] = None,
        x: float = 0.0,
        y: float = 0.0,
    ) -> bool:
        """强制单位释放该技能（MHAPI）。"""
        if self.unit.is_destroyed:
            return False
        t_ref = getattr(target, "game_ref", target)
        return bool(
            mh_call(
                "MHAbility_Cast",
                self.unit.game_ref,
                t_ref,
                float(x),
                float(y),
                self.ability_id,
                default=False,
            )
        )

    def make_permanent(self, flag: bool = True) -> bool:
        """设为永久技能（变身不丢失）。"""
        if self.unit.is_destroyed or not in_war3():
            return False
        return bool(cj.UnitMakeAbilityPermanent(self.unit.game_ref, bool(flag), self.ability_id))


__all__ = ["Ability"]
