from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Literal, overload


DamStateFloatKey = Literal[
    "damage_rate",
    "armor",
    "最终伤害",
    "物理伤害加成",
    "魔法伤害加成",
    "物理暴击率",
    "物理暴击伤害",
    "魔法暴击率",
    "魔法暴击伤害",
    "物理抗性",
    "魔法抗性",
]
DamStateBoolKey = Literal[
    "is_critical",
    "is_evaded",
    "cancelled",
    "is_immune",
]
DamStateKnownKey = DamStateFloatKey | DamStateBoolKey


@dataclass
class DamState:
    """伤害预算状态（阶段一产出，可传递到阶段二）。"""

    damage_rate: float = 1.0
    armor: float = 0.0
    最终伤害: float = 0.0
    物理伤害加成: float = 0.0
    魔法伤害加成: float = 0.0
    物理暴击率: float = 0.0
    物理暴击伤害: float = 0.0
    魔法暴击率: float = 0.0
    魔法暴击伤害: float = 0.0
    物理抗性: float = 0.0
    魔法抗性: float = 0.0

    is_critical: bool = False
    is_evaded: bool = False
    cancelled: bool = False
    is_immune: bool = False

    extra: dict[str, Any] = field(default_factory=dict)

    @overload
    def get(self, key: DamStateFloatKey, default: float | None = None) -> float | None:
        ...

    @overload
    def get(self, key: DamStateBoolKey, default: bool | None = None) -> bool | None:
        ...

    @overload
    def get(self, key: str, default: Any = None) -> Any:
        ...

    def get(self, key: str, default: Any = None) -> Any:
        if key in self.__dataclass_fields__ and key != "extra":
            return getattr(self, key)
        return self.extra.get(key, default)

    @overload
    def set(self, key: DamStateFloatKey, value: float) -> None:
        ...

    @overload
    def set(self, key: DamStateBoolKey, value: bool) -> None:
        ...

    @overload
    def set(self, key: str, value: Any) -> None:
        ...

    def set(self, key: str, value: Any) -> None:
        if key in self.__dataclass_fields__ and key != "extra":
            setattr(self, key, value)
            return
        self.extra[key] = value

    @overload
    def __getitem__(self, key: DamStateFloatKey) -> float:
        ...

    @overload
    def __getitem__(self, key: DamStateBoolKey) -> bool:
        ...

    @overload
    def __getitem__(self, key: str) -> Any:
        ...

    def __getitem__(self, key: str) -> Any:
        return self.get(key)

    @overload
    def __setitem__(self, key: DamStateFloatKey, value: float) -> None:
        ...

    @overload
    def __setitem__(self, key: DamStateBoolKey, value: bool) -> None:
        ...

    @overload
    def __setitem__(self, key: str, value: Any) -> None:
        ...

    def __setitem__(self, key: str, value: Any) -> None:
        self.set(key, value)

    def clone(self) -> "DamState":
        return deepcopy(self)
