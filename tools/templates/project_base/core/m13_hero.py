"""英雄核心对象（m13_hero，已完全解耦底层引擎）。"""

from __future__ import annotations

from typing import Optional

from core.m01_backend import get_backend
from core.m01_platform import kk_call, mh_call
from core.m12_unit import Unit
from utils.id_tools import ID2I


class Hero(Unit):
    """英雄单位封装（全部委托 EngineBackend）。"""

    def get_strength(self, include_bonuses: bool = True) -> int:
        return 0 if self.is_destroyed else get_backend().get_hero_str(self.game_ref, include_bonuses)

    def set_strength(self, value: int, permanent: bool = True) -> None:
        if not self.is_destroyed:
            get_backend().set_hero_str(self.game_ref, value, permanent)

    def add_strength(self, delta: int, permanent: bool = True) -> int:
        new_val = max(0, self.get_strength(include_bonuses=False) + int(delta))
        self.set_strength(new_val, permanent=permanent)
        return new_val

    def get_agility(self, include_bonuses: bool = True) -> int:
        return 0 if self.is_destroyed else get_backend().get_hero_agi(self.game_ref, include_bonuses)

    def set_agility(self, value: int, permanent: bool = True) -> None:
        if not self.is_destroyed:
            get_backend().set_hero_agi(self.game_ref, value, permanent)

    def add_agility(self, delta: int, permanent: bool = True) -> int:
        new_val = max(0, self.get_agility(include_bonuses=False) + int(delta))
        self.set_agility(new_val, permanent=permanent)
        return new_val

    def get_intelligence(self, include_bonuses: bool = True) -> int:
        return 0 if self.is_destroyed else get_backend().get_hero_int(self.game_ref, include_bonuses)

    def set_intelligence(self, value: int, permanent: bool = True) -> None:
        if not self.is_destroyed:
            get_backend().set_hero_int(self.game_ref, value, permanent)

    def add_intelligence(self, delta: int, permanent: bool = True) -> int:
        new_val = max(0, self.get_intelligence(include_bonuses=False) + int(delta))
        self.set_intelligence(new_val, permanent=permanent)
        return new_val

    def get_level(self) -> int:
        return 1 if self.is_destroyed else get_backend().get_hero_level(self.game_ref)

    def set_level(self, level: int, show_eye_candy: bool = True) -> None:
        if not self.is_destroyed:
            get_backend().set_hero_level(self.game_ref, level, show_eye_candy)

    def get_experience(self) -> int:
        return 0 if self.is_destroyed else get_backend().get_hero_xp(self.game_ref)

    def add_experience(self, xp: int, show_eye_candy: bool = True) -> None:
        if not self.is_destroyed:
            get_backend().add_hero_xp(self.game_ref, xp, show_eye_candy)

    def get_max_exp(self, level: Optional[int] = None) -> int:
        lvl = self.get_level() if level is None else int(level)
        return int(mh_call("MHHero_GetMaxExp", self.game_ref, lvl, default=0))

    def get_needed_exp(self, level: Optional[int] = None) -> int:
        lvl = self.get_level() if level is None else int(level)
        return int(mh_call("MHHero_GetNeededExp", self.game_ref, lvl, default=0))

    def revive(self, x: float, y: float, do_eye_candy: bool = True) -> bool:
        if self.is_destroyed:
            return False
        if self.pseudo_death and get_backend().is_unit_alive(self.game_ref):
            self.revive_logic(x, y, hp_ratio=1.0)
            return True
        self._logic_alive = True
        return get_backend().revive_hero(self.game_ref, x, y, do_eye_candy)

    def learn_skill(self, ability_id: int | str) -> None:
        if not self.is_destroyed:
            aid = ID2I(ability_id) if isinstance(ability_id, str) else int(ability_id)
            get_backend().select_hero_skill(self.game_ref, aid)

    def get_skill_points(self) -> int:
        return 0 if self.is_destroyed else get_backend().get_hero_skill_points(self.game_ref)

    def add_skill_points(self, delta: int) -> bool:
        return False if self.is_destroyed else get_backend().modify_hero_skill_points(self.game_ref, delta)

    def get_primary_attr(self) -> int:
        return int(mh_call("MHHero_GetPrimaryAttr", self.game_ref, default=0))

    def set_primary_attr(self, attr: int) -> None:
        if not self.is_destroyed:
            mh_call("MHHero_SetPrimaryAttr", self.game_ref, int(attr))

    def replace_hero_ability(self, old_id: int | str, new_id: int | str) -> bool:
        if self.is_destroyed:
            return False
        oid = ID2I(old_id) if isinstance(old_id, str) else int(old_id)
        nid = ID2I(new_id) if isinstance(new_id, str) else int(new_id)
        return bool(mh_call("MHHero_ModifyAbility", self.game_ref, oid, nid, default=False))

    def set_proper_name(self, name: str) -> None:
        if not self.is_destroyed:
            self.proper_name = str(name)
            kk_call("DzSetUnitProperName", self.game_ref, name)
