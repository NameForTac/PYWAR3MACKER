"""物品核心对象（m11_item，已完全解耦底层引擎）。"""

from __future__ import annotations

from typing import Any, Optional

from core.m01_backend import get_backend
from core.m01_platform import kk_call, mh_call
from core.m03_game_object import GameObject, resolve_handle_id
from core.m04_object_manager import ObjectManager
from utils.id_tools import I2ID, ID2I


class Item(GameObject):
    """物品对象封装（通过 EngineBackend 与魔兽底层解耦）。"""

    def __new__(cls, item_ref: Any):
        hid = resolve_handle_id(item_ref)
        existing = ObjectManager.get(hid)
        if isinstance(existing, cls) and not existing.is_destroyed:
            return existing
        return super().__new__(cls)

    def __init__(self, item_ref: Any) -> None:
        if getattr(self, "_initialized", False):
            return
        super().__init__(item_ref)
        self.item_type_id: int = get_backend().get_item_type_id(item_ref)
        ObjectManager.register(self)
        self._initialized = True

    @classmethod
    def from_ref(cls, item_ref: Any) -> Optional["Item"]:
        if not item_ref:
            return None
        return ObjectManager.get_or_create(item_ref, cls, expected_type=cls)

    @classmethod
    def create(cls, item_id: int | str, x: float, y: float) -> "Item":
        iid = ID2I(item_id) if isinstance(item_id, str) else int(item_id)
        item_ref = get_backend().create_item(iid, float(x), float(y))
        obj = cls(item_ref)
        obj.item_type_id = iid
        return obj

    @property
    def type_code(self) -> str:
        return I2ID(self.item_type_id) if self.item_type_id else ""

    def get_name(self) -> str:
        return get_backend().get_item_name(self.game_ref)

    def set_position(self, x: float, y: float) -> None:
        if not self.is_destroyed:
            get_backend().set_item_pos(self.game_ref, x, y)

    def get_position(self) -> tuple[float, float]:
        return (0.0, 0.0) if self.is_destroyed else get_backend().get_item_pos(self.game_ref)

    @property
    def charges(self) -> int:
        return 0 if self.is_destroyed else get_backend().get_item_charges(self.game_ref)

    @charges.setter
    def charges(self, value: int) -> None:
        if not self.is_destroyed:
            get_backend().set_item_charges(self.game_ref, value)

    def set_charges(self, charges: int) -> None:
        self.charges = charges

    def get_charges(self) -> int:
        return self.charges

    def set_visible(self, visible: bool) -> None:
        if not self.is_destroyed:
            get_backend().set_item_visible(self.game_ref, visible)

    def is_visible(self) -> bool:
        return False if self.is_destroyed else get_backend().is_item_visible(self.game_ref)

    def set_invulnerable(self, flag: bool) -> None:
        if not self.is_destroyed:
            get_backend().set_item_invulnerable(self.game_ref, flag)

    def set_droppable(self, flag: bool) -> None:
        if not self.is_destroyed:
            get_backend().set_item_droppable(self.game_ref, flag)

    def set_pawnable(self, flag: bool) -> None:
        if not self.is_destroyed:
            get_backend().set_item_pawnable(self.game_ref, flag)

    def get_level(self) -> int:
        return 0 if self.is_destroyed else get_backend().get_item_level(self.game_ref)

    def get_ability_id(self, index: int = 0) -> int:
        return int(mh_call("MHItem_GetAbilityId", self.game_ref, int(index), default=0))

    def set_scale(self, scale: float) -> None:
        if not self.is_destroyed:
            kk_call("DzSetWidgetSpriteScale", self.game_ref, float(scale))

    def _on_destroy(self) -> None:
        get_backend().remove_item(self.game_ref)

    def remove(self) -> None:
        self.destroy()
