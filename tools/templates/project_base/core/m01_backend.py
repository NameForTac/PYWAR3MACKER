"""引擎后端抽象层（HAL — Hardware/Engine Abstraction Layer）。

核心设计原则：
- 全框架只有本文件（与 m01_platform）直接接触魔兽原生 cj / ai / MHAPI / KKAPI。
- 上层核心对象（Player / Item / Unit / Hero / Effect）与战斗内核（Attribute / Buff / Damage / Group / Missile）
  全部只面向 EngineBackend 接口编程，彻底消除分散在业务类中的 `if in_war3(): ... else: self._mock_...`。
- 运行在魔兽内自动激活 War3Backend；离线单元测试/无头模拟器自动激活 MockBackend。
"""

from __future__ import annotations

import math
from typing import Any, Optional

from core.m01_platform import cj, has_mh, in_war3, japi, jass_ai, kk_call, mh_call

_PS_GOLD = 1
_PS_LUMBER = 2
_US_LIFE = 0
_US_MAX_LIFE = 1
_US_MANA = 2
_US_MAX_MANA = 3


class EngineBackend:
    """引擎底层操作接口基类。"""

    name: str = "base"

    # --- 玩家 ---
    def get_player_refs(self) -> tuple[Any, ...]: raise NotImplementedError
    def get_local_player_ref(self) -> Any: raise NotImplementedError
    def get_player_name(self, pref: Any) -> str: raise NotImplementedError
    def set_player_name(self, pref: Any, name: str) -> None: raise NotImplementedError
    def get_player_state(self, pref: Any, state_id: int) -> int: raise NotImplementedError
    def set_player_state(self, pref: Any, state_id: int, value: int) -> None: raise NotImplementedError
    def is_player_user(self, pref: Any) -> bool: raise NotImplementedError
    def is_player_playing(self, pref: Any) -> bool: raise NotImplementedError
    def is_player_ally(self, pref_a: Any, pref_b: Any) -> bool: raise NotImplementedError
    def is_player_enemy(self, pref_a: Any, pref_b: Any) -> bool: raise NotImplementedError
    def get_player_tech(self, pref: Any, tech_id: int) -> int: raise NotImplementedError
    def set_player_tech(self, pref: Any, tech_id: int, level: int) -> None: raise NotImplementedError
    def display_text(self, pref: Any, text: str, duration: float, x: float = 0.0, y: float = 0.0) -> None: raise NotImplementedError

    # --- 物品 ---
    def create_item(self, item_id: int, x: float, y: float) -> Any: raise NotImplementedError
    def remove_item(self, iref: Any) -> None: raise NotImplementedError
    def get_item_type_id(self, iref: Any) -> int: raise NotImplementedError
    def get_item_name(self, iref: Any) -> str: raise NotImplementedError
    def get_item_pos(self, iref: Any) -> tuple[float, float]: raise NotImplementedError
    def set_item_pos(self, iref: Any, x: float, y: float) -> None: raise NotImplementedError
    def get_item_charges(self, iref: Any) -> int: raise NotImplementedError
    def set_item_charges(self, iref: Any, charges: int) -> None: raise NotImplementedError
    def is_item_visible(self, iref: Any) -> bool: raise NotImplementedError
    def set_item_visible(self, iref: Any, visible: bool) -> None: raise NotImplementedError
    def set_item_invulnerable(self, iref: Any, flag: bool) -> None: raise NotImplementedError
    def set_item_droppable(self, iref: Any, flag: bool) -> None: raise NotImplementedError
    def set_item_pawnable(self, iref: Any, flag: bool) -> None: raise NotImplementedError
    def get_item_level(self, iref: Any) -> int: raise NotImplementedError

    # --- 单位与英雄 ---
    def create_unit(self, pref: Any, unit_id: int, x: float, y: float, facing: float) -> Any: raise NotImplementedError
    def remove_unit(self, uref: Any) -> None: raise NotImplementedError
    def kill_unit(self, uref: Any, killer_ref: Any = None) -> None: raise NotImplementedError
    def get_unit_owner_ref(self, uref: Any) -> Any: raise NotImplementedError
    def get_unit_type_id(self, uref: Any) -> int: raise NotImplementedError
    def get_unit_pos(self, uref: Any) -> tuple[float, float]: raise NotImplementedError
    def set_unit_pos(self, uref: Any, x: float, y: float) -> None: raise NotImplementedError
    def set_unit_xy(self, uref: Any, x: float, y: float) -> None: raise NotImplementedError
    def get_unit_facing(self, uref: Any) -> float: raise NotImplementedError
    def set_unit_facing(self, uref: Any, facing: float) -> None: raise NotImplementedError
    def is_unit_alive(self, uref: Any) -> bool: raise NotImplementedError
    def get_unit_life(self, uref: Any) -> float: raise NotImplementedError
    def set_unit_life(self, uref: Any, value: float) -> None: raise NotImplementedError
    def get_unit_max_life(self, uref: Any) -> float: raise NotImplementedError
    def set_unit_max_life(self, uref: Any, value: float) -> None: raise NotImplementedError
    def get_unit_mana(self, uref: Any) -> float: raise NotImplementedError
    def set_unit_mana(self, uref: Any, value: float) -> None: raise NotImplementedError
    def get_unit_max_mana(self, uref: Any) -> float: raise NotImplementedError
    def set_unit_max_mana(self, uref: Any, value: float) -> None: raise NotImplementedError
    def get_unit_attack(self, uref: Any) -> float: raise NotImplementedError
    def set_unit_attack(self, uref: Any, value: float) -> None: raise NotImplementedError
    def get_unit_armor(self, uref: Any) -> float: raise NotImplementedError
    def set_unit_armor(self, uref: Any, value: float) -> None: raise NotImplementedError
    def set_unit_invulnerable(self, uref: Any, flag: bool) -> None: raise NotImplementedError
    def is_unit_invulnerable(self, uref: Any) -> bool: raise NotImplementedError
    def pause_unit(self, uref: Any, flag: bool) -> None: raise NotImplementedError
    def show_unit(self, uref: Any, show: bool) -> None: raise NotImplementedError
    def set_unit_owner(self, uref: Any, pref: Any, change_color: bool = True) -> None: raise NotImplementedError
    def set_unit_pathing(self, uref: Any, flag: bool) -> None: raise NotImplementedError
    def set_unit_animation(self, uref: Any, anim: str) -> None: raise NotImplementedError
    def set_unit_animation_by_index(self, uref: Any, index: int) -> None: raise NotImplementedError
    def queue_unit_animation(self, uref: Any, anim: str) -> None: raise NotImplementedError
    def reset_unit_animation(self, uref: Any) -> None: raise NotImplementedError
    def set_unit_time_scale(self, uref: Any, scale: float) -> None: raise NotImplementedError
    def set_unit_blend_time(self, uref: Any, blend_time: float) -> None: raise NotImplementedError
    def add_unit_animation_properties(self, uref: Any, props: str, add: bool) -> None: raise NotImplementedError
    def get_unit_animation_progress(self, uref: Any) -> Optional[float]: raise NotImplementedError
    def set_unit_animation_progress(self, uref: Any, progress: float) -> bool: raise NotImplementedError
    def set_unit_anim_managed(self, uref: Any, managed: bool) -> bool: raise NotImplementedError
    def set_unit_move_disabled(self, uref: Any, disabled: bool) -> bool: raise NotImplementedError
    def issue_unit_stop(self, uref: Any) -> None: raise NotImplementedError
    def get_anim_hook_status(self) -> dict[str, Any]: raise NotImplementedError
    def apply_timed_life(self, uref: Any, buff_id: int, duration: float) -> None: raise NotImplementedError
    def unit_add_item(self, uref: Any, iref: Any) -> bool: raise NotImplementedError
    def unit_remove_item(self, uref: Any, iref: Any) -> None: raise NotImplementedError
    def unit_has_item(self, uref: Any, iref: Any) -> bool: raise NotImplementedError
    def unit_item_in_slot(self, uref: Any, slot: int) -> Any: raise NotImplementedError
    def unit_inventory_size(self, uref: Any) -> int: raise NotImplementedError
    def unit_add_ability(self, uref: Any, aid: int) -> bool: raise NotImplementedError
    def unit_remove_ability(self, uref: Any, aid: int) -> bool: raise NotImplementedError
    def unit_get_ability_level(self, uref: Any, aid: int) -> int: raise NotImplementedError
    def unit_set_ability_level(self, uref: Any, aid: int, level: int) -> int: raise NotImplementedError
    def deal_direct_damage(self, src_ref: Any, tgt_ref: Any, amount: float, is_physical: bool) -> None: raise NotImplementedError
    def register_damage_hook(self, callback: Any) -> bool: raise NotImplementedError

    # --- 英雄 ---
    def get_hero_str(self, uref: Any, include_bonuses: bool) -> int: raise NotImplementedError
    def set_hero_str(self, uref: Any, value: int, permanent: bool) -> None: raise NotImplementedError
    def get_hero_agi(self, uref: Any, include_bonuses: bool) -> int: raise NotImplementedError
    def set_hero_agi(self, uref: Any, value: int, permanent: bool) -> None: raise NotImplementedError
    def get_hero_int(self, uref: Any, include_bonuses: bool) -> int: raise NotImplementedError
    def set_hero_int(self, uref: Any, value: int, permanent: bool) -> None: raise NotImplementedError
    def get_hero_level(self, uref: Any) -> int: raise NotImplementedError
    def set_hero_level(self, uref: Any, level: int, eye_candy: bool) -> None: raise NotImplementedError
    def get_hero_xp(self, uref: Any) -> int: raise NotImplementedError
    def add_hero_xp(self, uref: Any, xp: int, eye_candy: bool) -> None: raise NotImplementedError
    def revive_hero(self, uref: Any, x: float, y: float, eye_candy: bool) -> bool: raise NotImplementedError
    def select_hero_skill(self, uref: Any, aid: int) -> None: raise NotImplementedError
    def get_hero_skill_points(self, uref: Any) -> int: raise NotImplementedError
    def modify_hero_skill_points(self, uref: Any, delta: int) -> bool: raise NotImplementedError

    # --- 特效与闪电 ---
    def create_effect(self, model: str, x: float, y: float) -> Any: raise NotImplementedError
    def create_effect_target(self, model: str, target_ref: Any, attach: str) -> Any: raise NotImplementedError
    def destroy_effect(self, eref: Any) -> None: raise NotImplementedError
    def set_effect_animation(self, eref: Any, anim: str, link: str = "") -> None: raise NotImplementedError
    def set_effect_animation_by_index(self, eref: Any, index: int, rarity: int = 0) -> None: raise NotImplementedError
    def set_effect_time_scale(self, eref: Any, scale: float) -> None: raise NotImplementedError
    def get_effect_animation_progress(self, eref: Any) -> Optional[float]: raise NotImplementedError
    def set_effect_animation_progress(self, eref: Any, progress: float) -> bool: raise NotImplementedError
    def create_lightning(self, code: str, check_vis: bool, x1: float, y1: float, z1: float, x2: float, y2: float, z2: float) -> Any: raise NotImplementedError
    def move_lightning(self, lref: Any, check_vis: bool, x1: float, y1: float, z1: float, x2: float, y2: float, z2: float) -> bool: raise NotImplementedError
    def set_lightning_color(self, lref: Any, r: float, g: float, b: float, a: float) -> bool: raise NotImplementedError
    def destroy_lightning(self, lref: Any) -> bool: raise NotImplementedError


class War3Backend(EngineBackend):
    """魔兽 1.27a + MHAPI + KKAPI 真实引擎后端（唯一直接碰 cj/ai/japi 的实现）。"""

    name = "war3"

    def get_player_refs(self) -> tuple[Any, ...]:
        return tuple(cj.Player(i) for i in range(16))

    def get_local_player_ref(self) -> Any:
        return cj.GetLocalPlayer()

    def get_player_name(self, pref: Any) -> str:
        return str(cj.GetPlayerName(pref))

    def set_player_name(self, pref: Any, name: str) -> None:
        cj.SetPlayerName(pref, name)

    def get_player_state(self, pref: Any, state_id: int) -> int:
        return int(cj.GetPlayerState(pref, cj.ConvertPlayerState(state_id)))

    def set_player_state(self, pref: Any, state_id: int, value: int) -> None:
        cj.SetPlayerState(pref, cj.ConvertPlayerState(state_id), max(0, int(value)))

    def is_player_user(self, pref: Any) -> bool:
        return cj.GetPlayerController(pref) == cj.ConvertMapControl(0)

    def is_player_playing(self, pref: Any) -> bool:
        return cj.GetPlayerSlotState(pref) == cj.ConvertPlayerSlotState(1)

    def is_player_ally(self, pref_a: Any, pref_b: Any) -> bool:
        return bool(cj.IsPlayerAlly(pref_a, pref_b))

    def is_player_enemy(self, pref_a: Any, pref_b: Any) -> bool:
        return bool(cj.IsPlayerEnemy(pref_a, pref_b))

    def get_player_tech(self, pref: Any, tech_id: int) -> int:
        return int(cj.GetPlayerTechCount(pref, tech_id, True))

    def set_player_tech(self, pref: Any, tech_id: int, level: int) -> None:
        cj.SetPlayerTechResearched(pref, tech_id, int(level))

    def display_text(self, pref: Any, text: str, duration: float, x: float = 0.0, y: float = 0.0) -> None:
        cj.DisplayTimedTextToPlayer(pref, x, y, duration, text)

    # --- 物品 ---
    def create_item(self, item_id: int, x: float, y: float) -> Any:
        return cj.CreateItem(item_id, float(x), float(y))

    def remove_item(self, iref: Any) -> None:
        cj.RemoveItem(iref)

    def get_item_type_id(self, iref: Any) -> int:
        return int(cj.GetItemTypeId(iref))

    def get_item_name(self, iref: Any) -> str:
        return str(cj.GetItemName(iref))

    def get_item_pos(self, iref: Any) -> tuple[float, float]:
        return (float(cj.GetItemX(iref)), float(cj.GetItemY(iref)))

    def set_item_pos(self, iref: Any, x: float, y: float) -> None:
        cj.SetItemPosition(iref, float(x), float(y))

    def get_item_charges(self, iref: Any) -> int:
        return int(cj.GetItemCharges(iref))

    def set_item_charges(self, iref: Any, charges: int) -> None:
        cj.SetItemCharges(iref, max(0, int(charges)))

    def is_item_visible(self, iref: Any) -> bool:
        return bool(cj.IsItemVisible(iref))

    def set_item_visible(self, iref: Any, visible: bool) -> None:
        cj.SetItemVisible(iref, bool(visible))

    def set_item_invulnerable(self, iref: Any, flag: bool) -> None:
        cj.SetItemInvulnerable(iref, bool(flag))

    def set_item_droppable(self, iref: Any, flag: bool) -> None:
        cj.SetItemDroppable(iref, bool(flag))

    def set_item_pawnable(self, iref: Any, flag: bool) -> None:
        cj.SetItemPawnable(iref, bool(flag))

    def get_item_level(self, iref: Any) -> int:
        return int(cj.GetItemLevel(iref))

    # --- 单位 ---
    def create_unit(self, pref: Any, unit_id: int, x: float, y: float, facing: float) -> Any:
        return cj.CreateUnit(pref, unit_id, float(x), float(y), float(facing))

    def remove_unit(self, uref: Any) -> None:
        cj.RemoveUnit(uref)

    def kill_unit(self, uref: Any, killer_ref: Any = None) -> None:
        if killer_ref is not None and has_mh("MHUnit_Kill"):
            mh_call("MHUnit_Kill", uref, killer_ref)
        else:
            cj.KillUnit(uref)

    def get_unit_owner_ref(self, uref: Any) -> Any:
        return cj.GetOwningPlayer(uref)

    def get_unit_type_id(self, uref: Any) -> int:
        return int(cj.GetUnitTypeId(uref))

    def get_unit_pos(self, uref: Any) -> tuple[float, float]:
        return (float(cj.GetUnitX(uref)), float(cj.GetUnitY(uref)))

    def set_unit_pos(self, uref: Any, x: float, y: float) -> None:
        cj.SetUnitPosition(uref, float(x), float(y))

    def set_unit_xy(self, uref: Any, x: float, y: float) -> None:
        cj.SetUnitX(uref, float(x))
        cj.SetUnitY(uref, float(y))

    def get_unit_facing(self, uref: Any) -> float:
        return float(cj.GetUnitFacing(uref))

    def set_unit_facing(self, uref: Any, facing: float) -> None:
        cj.SetUnitFacing(uref, float(facing))

    def is_unit_alive(self, uref: Any) -> bool:
        if jass_ai is not None and hasattr(jass_ai, "UnitAlive"):
            return bool(jass_ai.UnitAlive(uref))
        return self.get_unit_life(uref) > 0.405

    def get_unit_life(self, uref: Any) -> float:
        return float(cj.GetWidgetLife(uref))

    def set_unit_life(self, uref: Any, value: float) -> None:
        cj.SetWidgetLife(uref, float(value) if value > 1.0 else 1.0)

    def get_unit_max_life(self, uref: Any) -> float:
        return float(cj.GetUnitState(uref, cj.ConvertUnitState(_US_MAX_LIFE)))

    def set_unit_max_life(self, uref: Any, value: float) -> None:
        japi.SetUnitState(uref, cj.ConvertUnitState(_US_MAX_LIFE), max(1.0, float(value)))

    def get_unit_mana(self, uref: Any) -> float:
        return float(cj.GetUnitState(uref, cj.ConvertUnitState(_US_MANA)))

    def set_unit_mana(self, uref: Any, value: float) -> None:
        cj.SetUnitState(uref, cj.ConvertUnitState(_US_MANA), max(0.0, float(math.ceil(value))))

    def get_unit_max_mana(self, uref: Any) -> float:
        return float(cj.GetUnitState(uref, cj.ConvertUnitState(_US_MAX_MANA)))

    def set_unit_max_mana(self, uref: Any, value: float) -> None:
        japi.SetUnitState(uref, cj.ConvertUnitState(_US_MAX_MANA), max(0.0, float(value)))

    def get_unit_attack(self, uref: Any) -> float:
        # 严禁在 Getter 中调用 SetUnitState！本地 HUD/悬停读取攻击力时单端改 0x10/0x11 会直接引发联机异步
        base = float(japi.GetUnitState(uref, 0x12))
        dice = float(japi.GetUnitState(uref, 0x10))
        return base + (dice if dice > 0.0 else 1.0)

    def set_unit_attack(self, uref: Any, value: float) -> None:
        japi.SetUnitState(uref, 0x10, 1)
        japi.SetUnitState(uref, 0x11, 1)
        japi.SetUnitState(uref, 0x12, float(value) - 1.0)

    def get_unit_armor(self, uref: Any) -> float:
        return float(japi.GetUnitState(uref, 0x20))

    def set_unit_armor(self, uref: Any, value: float) -> None:
        japi.SetUnitState(uref, 0x20, float(value))

    def set_unit_invulnerable(self, uref: Any, flag: bool) -> None:
        cj.SetUnitInvulnerable(uref, bool(flag))

    def is_unit_invulnerable(self, uref: Any) -> bool:
        return bool(mh_call("MHUnit_IsInvulnerable", uref, default=False))

    def pause_unit(self, uref: Any, flag: bool) -> None:
        cj.PauseUnit(uref, bool(flag))

    def show_unit(self, uref: Any, show: bool) -> None:
        cj.ShowUnit(uref, bool(show))

    def set_unit_owner(self, uref: Any, pref: Any, change_color: bool = True) -> None:
        cj.SetUnitOwner(uref, pref, bool(change_color))

    def set_unit_pathing(self, uref: Any, flag: bool) -> None:
        cj.SetUnitPathing(uref, bool(flag))

    def _get_anim_hook_dll(self) -> Any:
        dll = getattr(self, "_anim_hook_dll", None)
        if dll is False:
            return None
        if dll is not None:
            return dll
        try:
            from core.m22_native_dll import load_first_native_dll

            loaded, loaded_path = load_first_native_dll(
                ("mmr_engine.dll", "war3_anim_hook.dll"),
                calling_convention="cdecl",
                required_exports=(
                    "anim_hook_init",
                    "anim_hook_install_127a",
                    "anim_hook_install_rvas",
                    "anim_hook_is_active",
                    "anim_hook_get_game_base",
                    "anim_hook_get_blocked_count",
                    "anim_hook_get_passed_count",
                    "anim_hook_begin_bypass",
                    "anim_hook_end_bypass",
                    "anim_hook_set_managed_handle",
                ),
            )
            if loaded is None or loaded_path is None:
                raise RuntimeError("no compatible animation hook DLL")
            import ctypes
            loaded.anim_hook_init.argtypes = []
            loaded.anim_hook_init.restype = ctypes.c_int
            loaded.anim_hook_install_127a.argtypes = []
            loaded.anim_hook_install_127a.restype = ctypes.c_int
            loaded.anim_hook_install_rvas.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
            loaded.anim_hook_install_rvas.restype = ctypes.c_int
            loaded.anim_hook_is_active.argtypes = []
            loaded.anim_hook_is_active.restype = ctypes.c_int
            loaded.anim_hook_get_game_base.argtypes = []
            loaded.anim_hook_get_game_base.restype = ctypes.c_uint32
            loaded.anim_hook_get_blocked_count.argtypes = []
            loaded.anim_hook_get_blocked_count.restype = ctypes.c_uint32
            loaded.anim_hook_get_passed_count.argtypes = []
            loaded.anim_hook_get_passed_count.restype = ctypes.c_uint32
            loaded.anim_hook_begin_bypass.argtypes = []
            loaded.anim_hook_begin_bypass.restype = None
            loaded.anim_hook_end_bypass.argtypes = []
            loaded.anim_hook_end_bypass.restype = None
            loaded.anim_hook_set_managed_handle.argtypes = [ctypes.c_uint32, ctypes.c_int]
            loaded.anim_hook_set_managed_handle.restype = ctypes.c_int
            for opt_name in ("anim_hook_clear_all", "anim_hook_shutdown"):
                opt_fn = getattr(loaded, opt_name, None)
                if opt_fn is not None:
                    opt_fn.argtypes = []
                    opt_fn.restype = None
            from core.m01_platform import log_info, log_warn

            dll_name = loaded_path.name
            installed = 0
            try:
                loaded.anim_hook_init()
                installed = int(loaded.anim_hook_install_127a())
            except Exception as exc:
                log_warn(f"[AnimHook] {dll_name} 安装异常: {exc}")
            self._anim_hook_installed = installed
            if installed > 0:
                gbase = int(loaded.anim_hook_get_game_base())
                log_info(
                    f"[AnimHook] {dll_name} 已激活 "
                    f"(Game.dll=0x{gbase:08X}, hooks={installed}/2, 1.27a 特征码校验通过)"
                )
            else:
                log_warn(
                    f"[AnimHook] {dll_name} 已加载但未挂载 Hook "
                    "(非 1.27a Game.dll 或特征码不匹配，自动降级为 SoftLock)"
                )
            self._anim_hook_dll = loaded
            return loaded
        except Exception as exc:
            try:
                from core.m01_platform import log_warn
                log_warn(f"[AnimHook] 加载失败: {exc}")
            except Exception:
                pass
        self._anim_hook_installed = 0
        self._anim_hook_dll = False
        return None

    def get_anim_hook_status(self) -> dict[str, Any]:
        dll = self._get_anim_hook_dll()
        if dll is None:
            return {"loaded": False, "active": False, "hooks": 0, "game_base": "0x00000000", "blocked": 0, "passed": 0}
        try:
            active = bool(dll.anim_hook_is_active())
            gbase = int(dll.anim_hook_get_game_base())
            blocked = int(dll.anim_hook_get_blocked_count())
            passed = int(dll.anim_hook_get_passed_count())
            hooks = int(getattr(self, "_anim_hook_installed", 2 if active else 0))
            return {
                "loaded": True,
                "active": active,
                "hooks": hooks,
                "game_base": f"0x{gbase:08X}",
                "blocked": blocked,
                "passed": passed,
            }
        except Exception:
            return {"loaded": True, "active": False, "hooks": 0, "game_base": "0x00000000", "blocked": 0, "passed": 0}

    def anim_hook_clear_all(self) -> None:
        dll = getattr(self, "_anim_hook_dll", None)
        if dll and dll is not False:
            fn = getattr(dll, "anim_hook_clear_all", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass

    def anim_hook_shutdown(self) -> None:
        dll = getattr(self, "_anim_hook_dll", None)
        if dll and dll is not False:
            fn = getattr(dll, "anim_hook_shutdown", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass
            self._anim_hook_installed = 0

    def install_anim_hook_rvas(
        self,
        rva_set_anim_idx: int,
        rva_set_anim_tag: int = 0,
        rva_handle_to_unit: int = 0,
        sprite_offset: int = 0x28,
    ) -> int:
        """为 mmr_engine.dll 绑定自定义 Game.dll RVA 偏移（返回成功挂载的 Hook 数）。"""
        dll = self._get_anim_hook_dll()
        if dll is None:
            return 0
        installed = int(
            dll.anim_hook_install_rvas(
                int(rva_set_anim_idx) & 0xFFFFFFFF,
                int(rva_set_anim_tag) & 0xFFFFFFFF,
                int(rva_handle_to_unit) & 0xFFFFFFFF,
                int(sprite_offset) & 0xFFFFFFFF,
            )
        )
        self._anim_hook_installed = installed
        return installed

    def _with_anim_bypass(self, fn: Any) -> None:
        dll = self._get_anim_hook_dll()
        if dll is not None:
            dll.anim_hook_begin_bypass()
            try:
                fn()
            finally:
                dll.anim_hook_end_bypass()
        else:
            fn()

    def set_unit_animation(self, uref: Any, anim: str) -> None:
        self._with_anim_bypass(lambda: cj.SetUnitAnimation(uref, anim))

    def set_unit_animation_by_index(self, uref: Any, index: int) -> None:
        self._with_anim_bypass(lambda: cj.SetUnitAnimationByIndex(uref, int(index)))

    def queue_unit_animation(self, uref: Any, anim: str) -> None:
        self._with_anim_bypass(lambda: cj.QueueUnitAnimation(uref, anim))

    def reset_unit_animation(self, uref: Any) -> None:
        def _do() -> None:
            cj.SetUnitAnimation(uref, "stand")
            cj.QueueUnitAnimation(uref, "stand")

        self._with_anim_bypass(_do)

    def set_unit_time_scale(self, uref: Any, scale: float) -> None:
        cj.SetUnitTimeScale(uref, float(scale))

    def set_unit_blend_time(self, uref: Any, blend_time: float) -> None:
        cj.SetUnitBlendTime(uref, float(blend_time))

    def add_unit_animation_properties(self, uref: Any, props: str, add: bool) -> None:
        cj.AddUnitAnimationProperties(uref, str(props), bool(add))

    def get_unit_animation_progress(self, uref: Any) -> Optional[float]:
        if not has_mh():
            return None
        val = mh_call("MHUnit_GetAnimationProgress", uref, default=None)
        return None if val is None else float(val)

    def set_unit_animation_progress(self, uref: Any, progress: float) -> bool:
        if not has_mh():
            return False
        return bool(mh_call("MHUnit_SetAnimationProgress", uref, float(progress), default=False))

    def set_unit_anim_managed(self, uref: Any, managed: bool) -> bool:
        dll = self._get_anim_hook_dll()
        if dll is None:
            return False
        try:
            if not dll.anim_hook_is_active():
                return False
            hid = int(cj.GetHandleId(uref)) if not isinstance(uref, int) else int(uref)
            return bool(dll.anim_hook_set_managed_handle(hid & 0xFFFFFFFF, 1 if managed else 0))
        except Exception:
            return False

    def set_unit_move_disabled(self, uref: Any, disabled: bool) -> bool:
        if not has_mh():
            return False
        return bool(mh_call("MHUnit_DisableMove", uref, bool(disabled), default=False))

    def issue_unit_stop(self, uref: Any) -> None:
        cj.IssueImmediateOrder(uref, "stop")

    def apply_timed_life(self, uref: Any, buff_id: int, duration: float) -> None:
        cj.UnitApplyTimedLife(uref, buff_id, float(duration))

    def unit_add_item(self, uref: Any, iref: Any) -> bool:
        return bool(cj.UnitAddItem(uref, iref))

    def unit_remove_item(self, uref: Any, iref: Any) -> None:
        cj.UnitRemoveItem(uref, iref)

    def unit_has_item(self, uref: Any, iref: Any) -> bool:
        return bool(cj.UnitHasItem(uref, iref))

    def unit_item_in_slot(self, uref: Any, slot: int) -> Any:
        return cj.UnitItemInSlot(uref, int(slot))

    def unit_inventory_size(self, uref: Any) -> int:
        return int(cj.UnitInventorySize(uref))

    def unit_add_ability(self, uref: Any, aid: int) -> bool:
        return bool(cj.UnitAddAbility(uref, aid))

    def unit_remove_ability(self, uref: Any, aid: int) -> bool:
        return bool(cj.UnitRemoveAbility(uref, aid))

    def unit_get_ability_level(self, uref: Any, aid: int) -> int:
        return int(cj.GetUnitAbilityLevel(uref, aid))

    def unit_set_ability_level(self, uref: Any, aid: int, level: int) -> int:
        return int(cj.SetUnitAbilityLevel(uref, aid, int(level)))

    def deal_direct_damage(self, src_ref: Any, tgt_ref: Any, amount: float, is_physical: bool) -> None:
        if amount <= 0.0:
            return
        mh_call(
            "MHDamage_DamageTarget",
            src_ref,
            tgt_ref,
            float(amount),
            cj.ConvertAttackType(5),
            cj.ConvertDamageType(26),
            bool(is_physical),
            0,
        )

    def register_damage_hook(self, callback: Any) -> bool:
        """挂接魔兽 MHAPI 伤害前事件；callback(src_ref, tgt_ref, raw_dmg, is_physical, is_attack) -> Optional[float]。"""
        if not has_mh("MHDamagingEvent_Register"):
            return False
        if not hasattr(self, "_damage_triggers"):
            self._damage_triggers: list[Any] = []
        trig = cj.CreateTrigger()

        def _on_damaging() -> None:
            src_ref = mh_call("MHDamagingEvent_GetSource")
            tgt_ref = mh_call("MHEvent_GetUnit")
            raw = float(mh_call("MHDamagingEvent_GetDamage", default=0.0))
            if not src_ref or not tgt_ref:
                return
            flag = int(mh_call("MHDamagingEvent_GetFlag", default=0))
            is_atk = bool(flag & 0x100)
            is_phy = bool(mh_call("MHDamagingEvent_IsPhysical", default=True))
            new_dmg = callback(src_ref, tgt_ref, raw, is_phy, is_atk)
            if new_dmg is not None:
                mh_call("MHDamagingEvent_SetDamage", max(0.0, float(new_dmg)))

        cj.TriggerAddAction(trig, _on_damaging)
        mh_call("MHDamagingEvent_Register", trig)
        self._damage_triggers.append(trig)
        return True

    # --- 英雄 ---
    def get_hero_str(self, uref: Any, include_bonuses: bool) -> int:
        return int(cj.GetHeroStr(uref, bool(include_bonuses)))

    def set_hero_str(self, uref: Any, value: int, permanent: bool) -> None:
        cj.SetHeroStr(uref, max(0, int(value)), bool(permanent))

    def get_hero_agi(self, uref: Any, include_bonuses: bool) -> int:
        return int(cj.GetHeroAgi(uref, bool(include_bonuses)))

    def set_hero_agi(self, uref: Any, value: int, permanent: bool) -> None:
        cj.SetHeroAgi(uref, max(0, int(value)), bool(permanent))

    def get_hero_int(self, uref: Any, include_bonuses: bool) -> int:
        return int(cj.GetHeroInt(uref, bool(include_bonuses)))

    def set_hero_int(self, uref: Any, value: int, permanent: bool) -> None:
        cj.SetHeroInt(uref, max(0, int(value)), bool(permanent))

    def get_hero_level(self, uref: Any) -> int:
        return int(cj.GetHeroLevel(uref))

    def set_hero_level(self, uref: Any, level: int, eye_candy: bool) -> None:
        cj.SetHeroLevel(uref, max(1, int(level)), bool(eye_candy))

    def get_hero_xp(self, uref: Any) -> int:
        return int(cj.GetHeroXP(uref))

    def add_hero_xp(self, uref: Any, xp: int, eye_candy: bool) -> None:
        cj.AddHeroXP(uref, int(xp), bool(eye_candy))

    def revive_hero(self, uref: Any, x: float, y: float, eye_candy: bool) -> bool:
        return bool(cj.ReviveHero(uref, float(x), float(y), bool(eye_candy)))

    def select_hero_skill(self, uref: Any, aid: int) -> None:
        cj.SelectHeroSkill(uref, aid)

    def get_hero_skill_points(self, uref: Any) -> int:
        return int(cj.GetHeroSkillPoints(uref))

    def modify_hero_skill_points(self, uref: Any, delta: int) -> bool:
        return bool(cj.UnitModifySkillPoints(uref, int(delta)))

    # --- 特效 ---
    def create_effect(self, model: str, x: float, y: float) -> Any:
        return cj.AddSpecialEffect(model, float(x), float(y))

    def create_effect_target(self, model: str, target_ref: Any, attach: str) -> Any:
        return cj.AddSpecialEffectTarget(model, target_ref, attach)

    def destroy_effect(self, eref: Any) -> None:
        cj.DestroyEffect(eref)

    def set_effect_animation(self, eref: Any, anim: str, link: str = "") -> None:
        if has_mh():
            res = mh_call("MHEffect_SetAnimationByName", eref, str(anim), str(link), default=None)
            if res is not None:
                return
        kk_call("DzPlayEffectAnimation", eref, str(anim), str(link))

    def set_effect_animation_by_index(self, eref: Any, index: int, rarity: int = 0) -> None:
        if has_mh():
            res = mh_call("MHEffect_SetAnimation", eref, int(index), int(rarity), default=None)
            if res is not None:
                return
        kk_call("DzSetEffectAnimation", eref, int(index), int(rarity))

    def set_effect_time_scale(self, eref: Any, scale: float) -> None:
        mh_call("MHEffect_SetTimeScale", eref, float(scale))

    def get_effect_animation_progress(self, eref: Any) -> Optional[float]:
        if not has_mh():
            return None
        val = mh_call("MHEffect_GetAnimationProgress", eref, default=None)
        return None if val is None else float(val)

    def set_effect_animation_progress(self, eref: Any, progress: float) -> bool:
        if not has_mh():
            return False
        return bool(mh_call("MHEffect_SetAnimationProgress", eref, float(progress), default=False))

    def create_lightning(self, code: str, check_vis: bool, x1: float, y1: float, z1: float, x2: float, y2: float, z2: float) -> Any:
        return cj.AddLightningEx(code, bool(check_vis), float(x1), float(y1), float(z1), float(x2), float(y2), float(z2))

    def move_lightning(self, lref: Any, check_vis: bool, x1: float, y1: float, z1: float, x2: float, y2: float, z2: float) -> bool:
        return bool(cj.MoveLightningEx(lref, bool(check_vis), float(x1), float(y1), float(z1), float(x2), float(y2), float(z2)))

    def set_lightning_color(self, lref: Any, r: float, g: float, b: float, a: float) -> bool:
        return bool(cj.SetLightningColor(lref, float(r), float(g), float(b), float(a)))

    def destroy_lightning(self, lref: Any) -> bool:
        return bool(cj.DestroyLightning(lref))


class MockBackend(EngineBackend):
    """纯 Python 内存后端（用于离线单元测试与无头战斗仿真，零魔兽依赖）。"""

    name = "mock"

    def __init__(self) -> None:
        self._seq = 200000
        self._players: dict[int, dict[str, Any]] = {
            100000 + i: {"id": i, "name": f"Player{i + 1}", "states": {}, "tech": {}}
            for i in range(16)
        }
        self._units: dict[int, dict[str, Any]] = {}
        self._items: dict[int, dict[str, Any]] = {}
        self._effects: dict[int, dict[str, Any]] = {}
        self._lightnings: dict[int, dict[str, Any]] = {}

    def _next_id(self) -> int:
        self._seq += 1
        return self._seq

    def reset(self) -> None:
        self.__init__()

    # --- 玩家 ---
    def get_player_refs(self) -> tuple[Any, ...]:
        return tuple(100000 + i for i in range(16))

    def get_local_player_ref(self) -> Any:
        return 100000

    def get_player_name(self, pref: Any) -> str:
        return self._players[pref]["name"]

    def set_player_name(self, pref: Any, name: str) -> None:
        self._players[pref]["name"] = name

    def get_player_state(self, pref: Any, state_id: int) -> int:
        return int(self._players[pref]["states"].get(state_id, 0))

    def set_player_state(self, pref: Any, state_id: int, value: int) -> None:
        self._players[pref]["states"][state_id] = max(0, int(value))

    def is_player_user(self, pref: Any) -> bool:
        return self._players[pref]["id"] < 12

    def is_player_playing(self, pref: Any) -> bool:
        return True

    def is_player_ally(self, pref_a: Any, pref_b: Any) -> bool:
        return pref_a == pref_b

    def is_player_enemy(self, pref_a: Any, pref_b: Any) -> bool:
        return pref_a != pref_b

    def get_player_tech(self, pref: Any, tech_id: int) -> int:
        return int(self._players[pref]["tech"].get(tech_id, 0))

    def set_player_tech(self, pref: Any, tech_id: int, level: int) -> None:
        self._players[pref]["tech"][tech_id] = int(level)

    def display_text(self, pref: Any, text: str, duration: float, x: float = 0.0, y: float = 0.0) -> None:
        pass

    # --- 物品 ---
    def create_item(self, item_id: int, x: float, y: float) -> Any:
        hid = self._next_id()
        self._items[hid] = {
            "type_id": item_id, "name": str(item_id), "x": float(x), "y": float(y),
            "charges": 0, "visible": True, "invul": False, "droppable": True, "pawnable": True, "level": 1,
        }
        return hid

    def remove_item(self, iref: Any) -> None:
        self._items.pop(iref, None)

    def get_item_type_id(self, iref: Any) -> int:
        return self._items.get(iref, {}).get("type_id", 0)

    def get_item_name(self, iref: Any) -> str:
        return self._items.get(iref, {}).get("name", "")

    def get_item_pos(self, iref: Any) -> tuple[float, float]:
        d = self._items.get(iref, {})
        return (d.get("x", 0.0), d.get("y", 0.0))

    def set_item_pos(self, iref: Any, x: float, y: float) -> None:
        if iref in self._items:
            self._items[iref]["x"], self._items[iref]["y"] = float(x), float(y)

    def get_item_charges(self, iref: Any) -> int:
        return self._items.get(iref, {}).get("charges", 0)

    def set_item_charges(self, iref: Any, charges: int) -> None:
        if iref in self._items:
            self._items[iref]["charges"] = max(0, int(charges))

    def is_item_visible(self, iref: Any) -> bool:
        return self._items.get(iref, {}).get("visible", False)

    def set_item_visible(self, iref: Any, visible: bool) -> None:
        if iref in self._items:
            self._items[iref]["visible"] = bool(visible)

    def set_item_invulnerable(self, iref: Any, flag: bool) -> None:
        if iref in self._items:
            self._items[iref]["invul"] = bool(flag)

    def set_item_droppable(self, iref: Any, flag: bool) -> None:
        if iref in self._items:
            self._items[iref]["droppable"] = bool(flag)

    def set_item_pawnable(self, iref: Any, flag: bool) -> None:
        if iref in self._items:
            self._items[iref]["pawnable"] = bool(flag)

    def get_item_level(self, iref: Any) -> int:
        return self._items.get(iref, {}).get("level", 0)

    # --- 单位与英雄 ---
    def create_unit(self, pref: Any, unit_id: int, x: float, y: float, facing: float) -> Any:
        hid = self._next_id()
        self._units[hid] = {
            "owner": pref, "type_id": unit_id, "x": float(x), "y": float(y), "facing": float(facing),
            "alive": True, "life": 100.0, "max_life": 100.0, "mana": 0.0, "max_mana": 0.0,
            "attack": 20.0, "armor": 0.0, "invul": False, "paused": False,
            "items": [], "abilities": {},
            "str": 10, "agi": 10, "int": 10, "level": 1, "xp": 0, "sp": 0,
        }
        return hid

    def remove_unit(self, uref: Any) -> None:
        self._units.pop(uref, None)

    def kill_unit(self, uref: Any, killer_ref: Any = None) -> None:
        if uref in self._units:
            self._units[uref]["alive"] = False
            self._units[uref]["life"] = 0.0

    def get_unit_owner_ref(self, uref: Any) -> Any:
        return self._units.get(uref, {}).get("owner", 100000)

    def get_unit_type_id(self, uref: Any) -> int:
        return self._units.get(uref, {}).get("type_id", 0)

    def get_unit_pos(self, uref: Any) -> tuple[float, float]:
        d = self._units.get(uref, {})
        return (d.get("x", 0.0), d.get("y", 0.0))

    def set_unit_pos(self, uref: Any, x: float, y: float) -> None:
        if uref in self._units:
            self._units[uref]["x"], self._units[uref]["y"] = float(x), float(y)

    def set_unit_xy(self, uref: Any, x: float, y: float) -> None:
        self.set_unit_pos(uref, x, y)

    def get_unit_facing(self, uref: Any) -> float:
        return self._units.get(uref, {}).get("facing", 270.0)

    def set_unit_facing(self, uref: Any, facing: float) -> None:
        if uref in self._units:
            self._units[uref]["facing"] = float(facing)

    def is_unit_alive(self, uref: Any) -> bool:
        return self._units.get(uref, {}).get("alive", False)

    def get_unit_life(self, uref: Any) -> float:
        return self._units.get(uref, {}).get("life", 0.0)

    def set_unit_life(self, uref: Any, value: float) -> None:
        if uref in self._units:
            self._units[uref]["life"] = max(0.0, float(value))

    def get_unit_max_life(self, uref: Any) -> float:
        return self._units.get(uref, {}).get("max_life", 100.0)

    def set_unit_max_life(self, uref: Any, value: float) -> None:
        if uref in self._units:
            self._units[uref]["max_life"] = max(1.0, float(value))

    def get_unit_mana(self, uref: Any) -> float:
        return self._units.get(uref, {}).get("mana", 0.0)

    def set_unit_mana(self, uref: Any, value: float) -> None:
        if uref in self._units:
            self._units[uref]["mana"] = max(0.0, float(value))

    def get_unit_max_mana(self, uref: Any) -> float:
        return self._units.get(uref, {}).get("max_mana", 0.0)

    def set_unit_max_mana(self, uref: Any, value: float) -> None:
        if uref in self._units:
            self._units[uref]["max_mana"] = max(0.0, float(value))

    def get_unit_attack(self, uref: Any) -> float:
        return self._units.get(uref, {}).get("attack", 20.0)

    def set_unit_attack(self, uref: Any, value: float) -> None:
        if uref in self._units:
            self._units[uref]["attack"] = float(value)

    def get_unit_armor(self, uref: Any) -> float:
        return self._units.get(uref, {}).get("armor", 0.0)

    def set_unit_armor(self, uref: Any, value: float) -> None:
        if uref in self._units:
            self._units[uref]["armor"] = float(value)

    def set_unit_invulnerable(self, uref: Any, flag: bool) -> None:
        if uref in self._units:
            self._units[uref]["invul"] = bool(flag)

    def is_unit_invulnerable(self, uref: Any) -> bool:
        return self._units.get(uref, {}).get("invul", False)

    def pause_unit(self, uref: Any, flag: bool) -> None:
        if uref in self._units:
            self._units[uref]["paused"] = bool(flag)

    def show_unit(self, uref: Any, show: bool) -> None:
        if uref in self._units:
            self._units[uref]["visible"] = bool(show)

    def set_unit_owner(self, uref: Any, pref: Any, change_color: bool = True) -> None:
        if uref in self._units:
            self._units[uref]["owner"] = pref

    def set_unit_pathing(self, uref: Any, flag: bool) -> None:
        if uref in self._units:
            self._units[uref]["pathing"] = bool(flag)

    def set_unit_animation(self, uref: Any, anim: str) -> None:
        if uref in self._units:
            d = self._units[uref]
            d["anim"] = str(anim)
            d["anim_index"] = None
            d["anim_progress"] = 0.0
            d.setdefault("anim_history", []).append(("name", str(anim)))

    def set_unit_animation_by_index(self, uref: Any, index: int) -> None:
        if uref in self._units:
            d = self._units[uref]
            d["anim_index"] = int(index)
            d["anim"] = f"#{int(index)}"
            d["anim_progress"] = 0.0
            d.setdefault("anim_history", []).append(("index", int(index)))

    def queue_unit_animation(self, uref: Any, anim: str) -> None:
        if uref in self._units:
            self._units[uref].setdefault("anim_queue", []).append(str(anim))

    def reset_unit_animation(self, uref: Any) -> None:
        if uref in self._units:
            d = self._units[uref]
            d["anim"] = "stand"
            d["anim_index"] = None
            d["anim_progress"] = 0.0
            d.setdefault("anim_queue", []).clear()
            d.setdefault("anim_history", []).append(("reset", "stand"))

    def set_unit_time_scale(self, uref: Any, scale: float) -> None:
        if uref in self._units:
            self._units[uref]["time_scale"] = float(scale)

    def set_unit_blend_time(self, uref: Any, blend_time: float) -> None:
        if uref in self._units:
            self._units[uref]["blend_time"] = float(blend_time)

    def add_unit_animation_properties(self, uref: Any, props: str, add: bool) -> None:
        if uref in self._units:
            tags: set[str] = self._units[uref].setdefault("anim_tags", set())
            key = str(props)
            if add:
                tags.add(key)
            else:
                tags.discard(key)

    def get_unit_animation_progress(self, uref: Any) -> Optional[float]:
        if uref in self._units:
            return float(self._units[uref].get("anim_progress", 0.0))
        return None

    def set_unit_animation_progress(self, uref: Any, progress: float) -> bool:
        if uref in self._units:
            self._units[uref]["anim_progress"] = float(progress)
            return True
        return False

    def set_unit_anim_managed(self, uref: Any, managed: bool) -> bool:
        if uref in self._units:
            self._units[uref]["anim_managed"] = bool(managed)
            return True
        return False

    def set_unit_move_disabled(self, uref: Any, disabled: bool) -> bool:
        if uref in self._units:
            self._units[uref]["move_disabled"] = bool(disabled)
            return True
        return False

    def issue_unit_stop(self, uref: Any) -> None:
        if uref in self._units:
            self._units[uref]["stop_count"] = self._units[uref].get("stop_count", 0) + 1

    def get_anim_hook_status(self) -> dict[str, Any]:
        return {"loaded": False, "active": False, "hooks": 0, "game_base": "0x00000000", "blocked": 0, "passed": 0}

    def apply_timed_life(self, uref: Any, buff_id: int, duration: float) -> None:
        pass

    def unit_add_item(self, uref: Any, iref: Any) -> bool:
        if uref in self._units and len(self._units[uref]["items"]) < 6:
            self._units[uref]["items"].append(iref)
            return True
        return False

    def unit_remove_item(self, uref: Any, iref: Any) -> None:
        if uref in self._units and iref in self._units[uref]["items"]:
            self._units[uref]["items"].remove(iref)

    def unit_has_item(self, uref: Any, iref: Any) -> bool:
        return uref in self._units and iref in self._units[uref]["items"]

    def unit_item_in_slot(self, uref: Any, slot: int) -> Any:
        items = self._units.get(uref, {}).get("items", [])
        return items[slot] if 0 <= slot < len(items) else None

    def unit_inventory_size(self, uref: Any) -> int:
        return 6

    def unit_add_ability(self, uref: Any, aid: int) -> bool:
        if uref in self._units:
            self._units[uref]["abilities"][aid] = 1
            return True
        return False

    def unit_remove_ability(self, uref: Any, aid: int) -> bool:
        if uref in self._units and aid in self._units[uref]["abilities"]:
            del self._units[uref]["abilities"][aid]
            return True
        return False

    def unit_get_ability_level(self, uref: Any, aid: int) -> int:
        return self._units.get(uref, {}).get("abilities", {}).get(aid, 0)

    def unit_set_ability_level(self, uref: Any, aid: int, level: int) -> int:
        if uref in self._units:
            self._units[uref]["abilities"][aid] = int(level)
            return int(level)
        return 0

    def deal_direct_damage(self, src_ref: Any, tgt_ref: Any, amount: float, is_physical: bool) -> None:
        if tgt_ref not in self._units or amount <= 0.0:
            return
        d = self._units[tgt_ref]
        d["life"] = d["life"] - float(amount)
        if d["life"] <= 0.0:
            d["life"] = 0.0
            d["alive"] = False

    def register_damage_hook(self, callback: Any) -> bool:
        self._damage_hook = callback
        return True

    def simulate_engine_damage(
        self, src_ref: Any, tgt_ref: Any, raw_dmg: float, *, is_physical: bool = True, is_attack: bool = True
    ) -> float:
        """离线测试辅助：模拟引擎触发一次原生伤害，返回写回引擎的伤害值（全拦截时应为 0.0）。"""
        hook = getattr(self, "_damage_hook", None)
        engine_dmg = float(raw_dmg)
        if hook is not None:
            res = hook(src_ref, tgt_ref, engine_dmg, is_physical, is_attack)
            if res is not None:
                engine_dmg = max(0.0, float(res))
        if engine_dmg > 0.0:
            self.deal_direct_damage(src_ref, tgt_ref, engine_dmg, is_physical)
        return engine_dmg

    # --- 英雄 ---
    def get_hero_str(self, uref: Any, include_bonuses: bool) -> int:
        return self._units.get(uref, {}).get("str", 0)

    def set_hero_str(self, uref: Any, value: int, permanent: bool) -> None:
        if uref in self._units:
            self._units[uref]["str"] = max(0, int(value))

    def get_hero_agi(self, uref: Any, include_bonuses: bool) -> int:
        return self._units.get(uref, {}).get("agi", 0)

    def set_hero_agi(self, uref: Any, value: int, permanent: bool) -> None:
        if uref in self._units:
            self._units[uref]["agi"] = max(0, int(value))

    def get_hero_int(self, uref: Any, include_bonuses: bool) -> int:
        return self._units.get(uref, {}).get("int", 0)

    def set_hero_int(self, uref: Any, value: int, permanent: bool) -> None:
        if uref in self._units:
            self._units[uref]["int"] = max(0, int(value))

    def get_hero_level(self, uref: Any) -> int:
        return self._units.get(uref, {}).get("level", 1)

    def set_hero_level(self, uref: Any, level: int, eye_candy: bool) -> None:
        if uref in self._units:
            self._units[uref]["level"] = max(1, int(level))

    def get_hero_xp(self, uref: Any) -> int:
        return self._units.get(uref, {}).get("xp", 0)

    def add_hero_xp(self, uref: Any, xp: int, eye_candy: bool) -> None:
        if uref in self._units:
            self._units[uref]["xp"] = max(0, self._units[uref]["xp"] + int(xp))

    def revive_hero(self, uref: Any, x: float, y: float, eye_candy: bool) -> bool:
        if uref in self._units:
            d = self._units[uref]
            d["alive"] = True
            d["life"] = d["max_life"]
            d["x"], d["y"] = float(x), float(y)
            return True
        return False

    def select_hero_skill(self, uref: Any, aid: int) -> None:
        self.unit_add_ability(uref, aid)

    def get_hero_skill_points(self, uref: Any) -> int:
        return self._units.get(uref, {}).get("sp", 0)

    def modify_hero_skill_points(self, uref: Any, delta: int) -> bool:
        if uref in self._units:
            self._units[uref]["sp"] = max(0, self._units[uref]["sp"] + int(delta))
            return True
        return False

    # --- 特效 ---
    def create_effect(self, model: str, x: float, y: float) -> Any:
        hid = self._next_id()
        self._effects[hid] = {"model": model, "x": float(x), "y": float(y)}
        return hid

    def create_effect_target(self, model: str, target_ref: Any, attach: str) -> Any:
        hid = self._next_id()
        self._effects[hid] = {"model": model, "target": target_ref, "attach": attach}
        return hid

    def destroy_effect(self, eref: Any) -> None:
        self._effects.pop(eref, None)

    def set_effect_animation(self, eref: Any, anim: str, link: str = "") -> None:
        if eref in self._effects:
            d = self._effects[eref]
            d["anim"] = str(anim)
            d["anim_link"] = str(link)
            d["anim_index"] = None
            d["anim_progress"] = 0.0
            d.setdefault("anim_history", []).append(("name", str(anim), str(link)))

    def set_effect_animation_by_index(self, eref: Any, index: int, rarity: int = 0) -> None:
        if eref in self._effects:
            d = self._effects[eref]
            d["anim_index"] = int(index)
            d["anim"] = f"#{int(index)}"
            d["anim_progress"] = 0.0
            d.setdefault("anim_history", []).append(("index", int(index), int(rarity)))

    def set_effect_time_scale(self, eref: Any, scale: float) -> None:
        if eref in self._effects:
            self._effects[eref]["time_scale"] = float(scale)

    def get_effect_animation_progress(self, eref: Any) -> Optional[float]:
        if eref in self._effects:
            return float(self._effects[eref].get("anim_progress", 0.0))
        return None

    def set_effect_animation_progress(self, eref: Any, progress: float) -> bool:
        if eref in self._effects:
            self._effects[eref]["anim_progress"] = float(progress)
            return True
        return False

    def create_lightning(self, code: str, check_vis: bool, x1: float, y1: float, z1: float, x2: float, y2: float, z2: float) -> Any:
        hid = self._next_id()
        self._lightnings[hid] = {
            "code": code, "vis": bool(check_vis),
            "p1": (float(x1), float(y1), float(z1)),
            "p2": (float(x2), float(y2), float(z2)),
            "color": (1.0, 1.0, 1.0, 1.0),
        }
        return hid

    def move_lightning(self, lref: Any, check_vis: bool, x1: float, y1: float, z1: float, x2: float, y2: float, z2: float) -> bool:
        if lref not in self._lightnings:
            return False
        self._lightnings[lref]["p1"] = (float(x1), float(y1), float(z1))
        self._lightnings[lref]["p2"] = (float(x2), float(y2), float(z2))
        return True

    def set_lightning_color(self, lref: Any, r: float, g: float, b: float, a: float) -> bool:
        if lref not in self._lightnings:
            return False
        self._lightnings[lref]["color"] = (float(r), float(g), float(b), float(a))
        return True

    def destroy_lightning(self, lref: Any) -> bool:
        return self._lightnings.pop(lref, None) is not None

    def anim_hook_clear_all(self) -> None:
        return None

    def anim_hook_shutdown(self) -> None:
        return None


_BACKEND: Optional[EngineBackend] = None


def get_backend() -> EngineBackend:
    """获取当前活跃引擎后端（魔兽内为 War3Backend，离线自动为 MockBackend）。"""
    global _BACKEND
    if _BACKEND is None:
        _BACKEND = War3Backend() if in_war3() else MockBackend()
    return _BACKEND


def set_backend(backend: EngineBackend) -> None:
    """手动替换引擎后端（适合测试或未来移植到其他引擎）。"""
    global _BACKEND
    _BACKEND = backend


def anim_hook_clear_all() -> None:
    fn = getattr(get_backend(), "anim_hook_clear_all", None)
    if callable(fn):
        try: fn()
        except Exception: pass


def anim_hook_shutdown() -> None:
    fn = getattr(get_backend(), "anim_hook_shutdown", None)
    if callable(fn):
        try: fn()
        except Exception: pass


__all__ = ["EngineBackend", "MockBackend", "War3Backend", "get_backend", "set_backend", "anim_hook_clear_all", "anim_hook_shutdown"]
