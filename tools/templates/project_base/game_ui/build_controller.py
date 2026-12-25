# -*- coding: utf-8 -*-
"""
game_ui/build_controller.py — 通用纯 Python 全流程建造控制器（引擎框架层，零业务逻辑）

特性：
1. 100% 纯 Python 全流程模拟为唯一机制（零物编 Builds 科技树依赖、零 IssuePointOrderById 兜底）：
   - 寻路靠近（PendingBuildOrder）：下单后指令建造者走向目标网格边缘；中途被拉走或阵亡自动取消。
   - 落地施工（ConstructionSite）：抵达后二次校验资源与占位并扣费，生成地基（10% 初始血量、暂停攻击/技能、播放 birth 动画）。
   - 施工推进（50ms 确定性逻辑帧）：
     * build_style="human"（默认）：建造者需在工地旁敲击施工（stand work），离开或阵亡则自动暂停进度；
     * build_style="undead"：抵达启动召唤后建造者可脱手离开，建筑自动完成；
     * build_style="instant"：TD 瞬建模式，原地立刻完工。
   - 血量线性成长（叠加增量，保留施工期间承伤）、完工解冻切回 stand 动画并触发回调与事件。
   - 施工中取消（sync 同步）：移除未完工地基，按 refund_ratio（默认 75%）返还金币与木材。
2. 64 码魔兽标准网格对齐 + 逐格绿/红地形通行性与单位占位预览 + 3D 染色建筑虚影（纯本地渲染，零异步）。
3. 完整联机确定性安全：仅同步建造下单（hud_build）与取消施工（hud_build_cancel），全部权威校验在 sync 回调内执行。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.m01_platform import cj, in_war3, japi, log_info, log_warn
from core.m02_event import bus
from core.m04_object_manager import ObjectManager
from core.m05_timer import FrameTimer, loop as timer_loop
from core.m07_sync import sync
from core.m10_player import Player
from ui.u03_backend import get_ui_backend

BUILD_SYNC_KEY = "hud_build"
BUILD_CANCEL_SYNC_KEY = "hud_build_cancel"

_GRID_STEP = 64.0
_MAX_GRID_CELLS = 25  # 最多支持 5x5 建筑占位网格
_SIM_TICK_MS = 50
_TILE_TEX = r"ReplaceableTextures\Splats\AuraRune9b.blp"
_SCAFFOLD_FX = r"Abilities\Spells\Human\Build\HumanBuild.mdl"

_VK_LBUTTON = 0x01
_VK_RBUTTON = 0x02
_VK_ESC = 0x1B


def snap_to_build_grid(x: float, y: float, grid_size: int = 2) -> Tuple[float, float]:
    """按魔兽 64 码建造网格对齐中心坐标（偶数格对齐 64k，奇数格对齐 64k+32）。"""
    gs = max(1, int(grid_size))
    if gs % 2 == 0:
        return (round(x / _GRID_STEP) * _GRID_STEP, round(y / _GRID_STEP) * _GRID_STEP)
    return (
        math.floor(x / _GRID_STEP) * _GRID_STEP + _GRID_STEP * 0.5,
        math.floor(y / _GRID_STEP) * _GRID_STEP + _GRID_STEP * 0.5,
    )


def build_grid_cell_centers(cx: float, cy: float, grid_size: int = 2) -> List[Tuple[float, float]]:
    """返回 grid_size × grid_size 每个 64×64 单元的中心坐标列表。"""
    gs = max(1, min(5, int(grid_size)))
    half = (gs - 1) * 0.5
    out: List[Tuple[float, float]] = []
    for row in range(gs):
        for col in range(gs):
            out.append((cx + (col - half) * _GRID_STEP, cy + (row - half) * _GRID_STEP))
    return out


@dataclass
class BuildingOption:
    """可建造建筑配置项（纯数据，引擎层通用）。"""

    building_id: str  # 4 字符单位/建筑 ID，如 'hgtw' / 'hbar'
    name: str
    icon: str = ""
    model: str = ""  # 3D 虚影模型路径（留空则自动从 SLK 查询）
    hotkey: str = ""  # 如 'T' / 'B' / 'F'
    desc: str = ""
    gold_cost: int = 0
    lumber_cost: int = 0
    grid_size: int = 2  # 占地格数：2=2x2(128码)，3=3x3(192码)，4=4x4(256码)
    build_time: float = 8.0  # 建造耗时（秒）；<=0 或 build_style='instant' 表示瞬建
    build_style: str = "human"  # 'human' 人力施工(离开暂停) | 'undead' 召唤自动建 | 'instant' 瞬建
    refund_ratio: float = 0.75  # 施工中取消退费比例（魔兽默认 75%）
    max_life: float = 0.0  # 可选覆写最大生命值（<=0 则使用单位默认生命）
    instant: bool = False  # 便捷开关：True 等价于 build_style='instant'
    on_started: Optional[Callable[[Any, Any, float, float, "BuildingOption"], None]] = None
    on_built: Optional[Callable[[Any, Any, float, float, "BuildingOption"], None]] = None
    on_cancelled: Optional[Callable[[Any, Any, "BuildingOption"], None]] = None

    def effective_style(self) -> str:
        if self.instant or self.build_time <= 0.0:
            return "instant"
        st = (self.build_style or "human").strip().lower()
        return st if st in ("human", "undead", "instant") else "human"


@dataclass
class PendingBuildOrder:
    """建造者正在前往目标工地的待施工指令（纯 Python 状态机第 1 阶段）。"""

    owner_id: int
    builder_hid: int
    option: BuildingOption
    gx: float
    gy: float
    last_dist: float = 0.0


@dataclass
class ConstructionSite:
    """施工中的建筑工地（纯 Python 状态机第 2 阶段）。"""

    building_hid: int
    building: Any
    owner_id: int
    builder_hid: int
    option: BuildingOption
    gx: float
    gy: float
    build_time: float
    elapsed: float = 0.0
    progress: float = 0.0
    paused: bool = False
    scaffold_fx: Any = None

    @property
    def remaining_sec(self) -> float:
        return max(0.0, self.build_time * (1.0 - self.progress))

    @property
    def refund_gold(self) -> int:
        return int(round(self.option.gold_cost * max(0.0, min(1.0, self.option.refund_ratio))))

    @property
    def refund_lumber(self) -> int:
        return int(round(self.option.lumber_cost * max(0.0, min(1.0, self.option.refund_ratio))))


def _resolve_sender_player_id(sender: Any) -> int:
    if sender is None:
        return -2
    try:
        return int(Player(sender).id)
    except Exception:
        return int(sender) if isinstance(sender, int) else getattr(sender, "id", -2)


def _unit_pos(u: Any) -> Tuple[float, float]:
    return (float(getattr(u, "x", 0.0) or 0.0), float(getattr(u, "y", 0.0) or 0.0))


def _dist_xy(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.hypot(x2 - x1, y2 - y1)


class BuildController:
    """纯 Python 全流程建造控制器：4×3 建造菜单 + 64 码逐格绿/红预览 + 寻路/施工/取消退费状态机。"""

    def __init__(
        self,
        *,
        get_active_unit: Callable[[], Any],
        is_own_unit: Callable[[Any], bool],
        on_state_change: Optional[Callable[[], None]] = None,
    ) -> None:
        self._get_active_unit = get_active_unit
        self._is_own_unit = is_own_unit
        self._on_state_change = on_state_change

        self._unit_menus: Dict[Any, List[BuildingOption]] = {}
        self._type_menus: Dict[str, List[BuildingOption]] = {}
        self._option_by_id: Dict[str, BuildingOption] = {}
        self._menu_open: bool = False
        self._placing_option: Optional[BuildingOption] = None
        self._placing_builder_hid: int = 0
        self._last_grid_pos: Tuple[float, float] = (0.0, 0.0)
        self._last_can_build: bool = False
        self._last_cell_states: List[bool] = []

        # 纯 Python 建造全流程状态机（全客户端同步确定性）
        self._pending_orders: Dict[int, PendingBuildOrder] = {}  # builder_hid -> order
        self._sites: Dict[int, ConstructionSite] = {}  # building_hid -> site
        self._sim_timer: Optional[FrameTimer] = None

        # 3D 预览资源（纯本地视觉：开局对称预建池，禁止在本地悬停路径懒分配 JASS 句柄，防 DS-C3）
        self._tile_images: List[Any] = []
        self._ghost_fx: Any = None
        self._ghost_fx_model: str = ""
        self._poll_timer: Optional[FrameTimer] = None
        self._prev_down: Dict[int, bool] = {}
        self._sync_registered: bool = False
        self._destroyed: bool = False
        if in_war3():
            self._ensure_sync()
            self._ensure_tile_pool(_MAX_GRID_CELLS)

    # ------------------------------------------------------------------
    # 注册与查询 API
    # ------------------------------------------------------------------
    def register_for_type(self, type_code: str, options: List[BuildingOption]) -> None:
        """为指定 4 字符单位类型（如 'hpea'/'Hpal'）注册可建造建筑列表。"""
        resolved = [self._fill_slk_visuals(o) for o in options[:11]]
        self._type_menus[str(type_code)] = resolved
        for o in resolved:
            self._option_by_id[o.building_id] = o
        self._ensure_sync()

    def register_for_unit(self, unit: Any, options: List[BuildingOption]) -> None:
        """为指定单位实例注册可建造建筑列表。"""
        if unit is None:
            return
        ukey = int(getattr(unit, "handle_id", 0) or id(unit))
        resolved = [self._fill_slk_visuals(o) for o in options[:11]]
        self._unit_menus[ukey] = resolved
        for o in resolved:
            self._option_by_id[o.building_id] = o
        self._ensure_sync()

    def get_options_for_unit(self, unit: Any) -> List[BuildingOption]:
        if unit is None or getattr(unit, "is_destroyed", False):
            return []
        ukey = int(getattr(unit, "handle_id", 0) or id(unit))
        if ukey in self._unit_menus:
            return self._unit_menus[ukey]
        tc = getattr(unit, "type_code", None)
        if not tc:
            tid = getattr(unit, "type_id", 0)
            if isinstance(tid, int) and tid > 0:
                try:
                    tc = tid.to_bytes(4, "big").decode("ascii")
                except Exception:
                    tc = ""
        if tc and str(tc) in self._type_menus:
            return self._type_menus[str(tc)]
        return []

    def get_construction_site(self, unit: Any) -> Optional[ConstructionSite]:
        """查询某单位是否正处于纯 Python 施工状态。"""
        if unit is None or getattr(unit, "is_destroyed", False):
            return None
        hid = int(getattr(unit, "handle_id", 0) or 0)
        if hid and hid in self._sites:
            return self._sites[hid]
        site = getattr(unit, "_construction_site", None)
        if isinstance(site, ConstructionSite) and site.building_hid in self._sites:
            return site
        return None

    def active_sites(self) -> List[ConstructionSite]:
        return list(self._sites.values())

    def pending_orders(self) -> List[PendingBuildOrder]:
        return list(self._pending_orders.values())

    @staticmethod
    def _fill_slk_visuals(opt: BuildingOption) -> BuildingOption:
        if opt.icon and opt.model:
            return opt
        try:
            from game_ui.unit_visual_resolver import unit_visual_resolver

            art, mdl = unit_visual_resolver.resolve(opt.building_id)
            if not opt.icon and art:
                opt.icon = art
            if not opt.model and mdl:
                opt.model = mdl
        except Exception:
            pass
        return opt

    @property
    def is_menu_open(self) -> bool:
        return self._menu_open

    @property
    def is_placing(self) -> bool:
        return self._placing_option is not None

    @property
    def placing_option(self) -> Optional[BuildingOption]:
        return self._placing_option

    @property
    def last_can_build(self) -> bool:
        return self._last_can_build

    # ------------------------------------------------------------------
    # 建造子菜单 & 选址态控制（纯本地 UI）
    # ------------------------------------------------------------------
    def open_menu(self) -> bool:
        u = self._get_active_unit()
        if u is None or not self._is_own_unit(u) or not self.get_options_for_unit(u):
            return False
        self.cancel_placement()
        self._menu_open = True
        self._notify()
        return True

    def close_menu(self) -> None:
        changed = self._menu_open or (self._placing_option is not None)
        self.cancel_placement()
        self._menu_open = False
        if changed:
            self._notify()

    def begin_placement(self, option: BuildingOption) -> bool:
        u = self._get_active_unit()
        if u is None or getattr(u, "is_destroyed", False) or not self._is_own_unit(u):
            return False
        owner = getattr(u, "owner", None)
        if owner is not None:
            if option.gold_cost > 0 and int(getattr(owner, "gold", 0) or 0) < option.gold_cost:
                log_warn(f"[Build] 金币不足，建造 [{option.name}] 需要 {option.gold_cost} 金币")
                return False
            if option.lumber_cost > 0 and int(getattr(owner, "lumber", 0) or 0) < option.lumber_cost:
                log_warn(f"[Build] 木材不足，建造 [{option.name}] 需要 {option.lumber_cost} 木材")
                return False
        self._option_by_id[option.building_id] = option
        self._ensure_sync()
        self._placing_option = option
        self._placing_builder_hid = int(getattr(u, "handle_id", 0) or 0)
        self._prev_down[_VK_LBUTTON] = True  # 防止点击按钮这一帧直接误判落建筑
        self._prev_down[_VK_RBUTTON] = False
        self._prev_down[_VK_ESC] = False
        self._start_poll_timer()
        self._notify()
        log_info(f"[Build] 进入建造选址态: [{option.name}] ({option.building_id}, {option.grid_size}x{option.grid_size})")
        return True

    def cancel_placement(self) -> None:
        if self._placing_option is None and self._ghost_fx is None:
            return
        self._placing_option = None
        self._placing_builder_hid = 0
        self._hide_preview_visuals()
        self._stop_poll_timer()
        try:
            from ui.u14_imgui_bridge import imgui_overlay

            if imgui_overlay.is_loaded:
                imgui_overlay.set_cursor("normal")
        except Exception:
            pass
        self._notify()

    # ------------------------------------------------------------------
    # 逐格绿/红通行性判定 & 确认下单 / 取消施工
    # ------------------------------------------------------------------
    def evaluate_placement(
        self,
        wx: float,
        wy: float,
        option: BuildingOption,
        *,
        builder: Any = None,
        sync_mode: bool = False,
    ) -> Tuple[float, float, bool, List[bool]]:
        """返回 (snapped_x, snapped_y, all_ok, per_cell_ok_list)。

        - `sync_mode=False`: 本地选址预览，使用只读空间缓存加速；
        - `sync_mode=True`: 联机同步落地校验，严格使用实时确定性坐标（禁止读取 time.monotonic 墙钟缓存，防 DS-C4）。
        """
        gx, gy = snap_to_build_grid(wx, wy, option.grid_size)
        cells = build_grid_cell_centers(gx, gy, option.grid_size)
        cell_ok: List[bool] = []
        all_ok = True

        from combat.c05_group import query_units_in_circle_readonly
        from core.m12_unit import Unit

        sync_units: Optional[List[Any]] = ObjectManager.all_of(Unit) if sync_mode else None
        builder_hid = int(getattr(builder, "handle_id", 0) or 0) if builder is not None else self._placing_builder_hid
        check_r2 = 42.0 * 42.0
        for cx, cy in cells:
            ok = True
            # 1. 地形建造通行性（IsTerrainPathable 返回 True 表示不可建造）
            if in_war3() and cj is not None and callable(getattr(cj, "IsTerrainPathable", None)):
                try:
                    ptype = getattr(cj, "PATHING_TYPE_BUILDABILITY", None)
                    if ptype is not None and bool(cj.IsTerrainPathable(cx, cy, ptype)):
                        ok = False
                except Exception:
                    pass
            # 2. 周围活体单位/建筑占位检测（排除建造者自身）
            if ok:
                if sync_mode and sync_units is not None:
                    nearby = sync_units
                else:
                    nearby = query_units_in_circle_readonly(cx, cy, 42.0, sort_result=False)
                for nu in nearby:
                    if getattr(nu, "is_destroyed", False) or getattr(nu, "_is_loot_dummy", False):
                        continue
                    if int(getattr(nu, "handle_id", 0) or 0) == builder_hid:
                        continue
                    if callable(getattr(nu, "is_alive", None)) and not nu.is_alive():
                        continue
                    if sync_mode:
                        ux, uy = _unit_pos(nu)
                        if (ux - cx) * (ux - cx) + (uy - cy) * (uy - cy) > check_r2:
                            continue
                    ok = False
                    break
            cell_ok.append(ok)
            if not ok:
                all_ok = False
        return gx, gy, all_ok, cell_ok

    def confirm_placement(self, *, tx: Optional[float] = None, ty: Optional[float] = None) -> bool:
        opt = self._placing_option
        if opt is None:
            return False
        builder = ObjectManager.get(self._placing_builder_hid) if self._placing_builder_hid else self._get_active_unit()
        if builder is None or getattr(builder, "is_destroyed", False) or not self._is_own_unit(builder):
            self.cancel_placement()
            return False

        if tx is None or ty is None:
            tx, ty = self._read_cursor_terrain()
        gx, gy, can_build, _states = self.evaluate_placement(tx, ty, opt, builder=builder)
        if not can_build:
            log_warn(f"[Build] 位置 ({gx:.0f}, {gy:.0f}) 不可建造 [{opt.name}]")
            return False

        self.cancel_placement()
        self._menu_open = False
        self._notify()

        hid = int(getattr(builder, "handle_id", 0) or 0)
        payload = {
            "u": hid,
            "bid": opt.building_id,
            "x": round(gx, 1),
            "y": round(gy, 1),
        }
        lp = getattr(builder, "owner", None) or Player.local()
        return bool(sync.send(BUILD_SYNC_KEY, payload, local_player=lp))

    def request_cancel_construction(self, building: Any) -> bool:
        """请求取消某施工中的建筑（经 sync 广播全员确定性退费并销毁地基）。"""
        site = self.get_construction_site(building)
        if site is None:
            return False
        owner = getattr(building, "owner", None) or Player.local()
        return bool(sync.send(BUILD_CANCEL_SYNC_KEY, {"b": site.building_hid}, local_player=owner))

    # ------------------------------------------------------------------
    # 纯 Python 全流程同步执行（零 IssuePointOrderById 兜底，全客户端确定性）
    # ------------------------------------------------------------------
    def _ensure_sync(self) -> None:
        if self._sync_registered:
            return
        self._sync_registered = True
        sync.on(BUILD_SYNC_KEY, self._on_sync_build)
        sync.on(BUILD_CANCEL_SYNC_KEY, self._on_sync_cancel_construction)

    def _on_sync_build(self, sender: Any, payload: Any) -> None:
        if self._destroyed or not isinstance(payload, dict):
            return
        hid = int(payload.get("u", 0) or 0)
        bid = str(payload.get("bid", "") or "")
        gx = float(payload.get("x", 0.0))
        gy = float(payload.get("y", 0.0))
        builder = ObjectManager.get(hid) if hid else None
        if builder is None or getattr(builder, "is_destroyed", False):
            return
        if callable(getattr(builder, "is_alive", None)) and not builder.is_alive():
            return
        owner = getattr(builder, "owner", None)
        owner_id = getattr(owner, "id", -1) if owner is not None else -1
        sender_id = _resolve_sender_player_id(sender)
        if owner is None or owner_id != sender_id:
            return
        opt = self._option_by_id.get(bid)
        if opt is None:
            return

        # 二次校验资源（权威防作弊）
        if opt.gold_cost > 0 and int(getattr(owner, "gold", 0) or 0) < opt.gold_cost:
            return
        if opt.lumber_cost > 0 and int(getattr(owner, "lumber", 0) or 0) < opt.lumber_cost:
            return

        style = opt.effective_style()
        if style == "instant":
            self._finish_instant_build(owner, builder, opt, gx, gy)
            return

        # 纯 Python 全流程第 1 阶段：若已在工地施工半径内直接开工，否则令建造者寻路前往
        bx, by = _unit_pos(builder)
        dist = _dist_xy(bx, by, gx, gy)
        reach = opt.grid_size * 32.0 + 140.0
        self._pending_orders.pop(hid, None)
        if dist <= reach:
            self._start_construction_site(owner, builder, opt, gx, gy)
        else:
            order = PendingBuildOrder(
                owner_id=owner_id,
                builder_hid=hid,
                option=opt,
                gx=gx,
                gy=gy,
                last_dist=dist,
            )
            self._pending_orders[hid] = order
            if callable(getattr(builder, "move_to", None)):
                try:
                    builder.move_to(gx, gy)
                except Exception:
                    pass
            self._ensure_sim_timer()
            log_info(f"[Build] 建造者前往工地: [{opt.name}] @ ({gx:.0f}, {gy:.0f}), 距离={dist:.0f}")
            bus.emit("build:approaching", owner=owner, builder=builder, option=opt, x=gx, y=gy)

    def _finish_instant_build(self, owner: Any, builder: Any, opt: BuildingOption, gx: float, gy: float) -> None:
        if opt.gold_cost > 0:
            owner.gold = max(0, int(owner.gold) - opt.gold_cost)
        if opt.lumber_cost > 0:
            owner.lumber = max(0, int(owner.lumber) - opt.lumber_cost)
        from core.m12_unit import Unit

        bld = Unit.create(owner.id, opt.building_id, gx, gy, 270.0)
        if opt.max_life > 0.0:
            bld.max_life = opt.max_life
            bld.life = opt.max_life
        log_info(f"[Build] 瞬建完成: [{opt.name}] ({opt.building_id}) @ ({gx:.0f}, {gy:.0f})")
        if opt.on_started is not None:
            try:
                opt.on_started(owner, bld, gx, gy, opt)
            except Exception:
                pass
        if opt.on_built is not None:
            try:
                opt.on_built(owner, bld, gx, gy, opt)
            except Exception:
                pass
        bus.emit("build:completed", owner=owner, builder=builder, building=bld, option=opt, x=gx, y=gy)
        self._notify()

    def _start_construction_site(self, owner: Any, builder: Any, opt: BuildingOption, gx: float, gy: float) -> Optional[ConstructionSite]:
        # 抵达后再次校验资源与占位
        if opt.gold_cost > 0 and int(getattr(owner, "gold", 0) or 0) < opt.gold_cost:
            return None
        if opt.lumber_cost > 0 and int(getattr(owner, "lumber", 0) or 0) < opt.lumber_cost:
            return None
        _sx, _sy, ok, _cells = self.evaluate_placement(gx, gy, opt, builder=builder, sync_mode=True)
        if not ok:
            log_warn(f"[Build] 抵达工地 ({gx:.0f}, {gy:.0f}) 时位置已被占用，取消施工 [{opt.name}]")
            return None

        if opt.gold_cost > 0:
            owner.gold = max(0, int(owner.gold) - opt.gold_cost)
        if opt.lumber_cost > 0:
            owner.lumber = max(0, int(owner.lumber) - opt.lumber_cost)

        from core.m12_unit import Unit

        bld = Unit.create(owner.id, opt.building_id, gx, gy, 270.0)
        if opt.max_life > 0.0:
            bld.max_life = opt.max_life
        max_hp = max(10.0, float(getattr(bld, "max_life", 100.0) or 100.0))
        bld.life = max(1.0, max_hp * 0.10)

        bld_hid = int(getattr(bld, "handle_id", 0) or id(bld))
        builder_hid = int(getattr(builder, "handle_id", 0) or 0)
        btime = max(0.1, float(opt.build_time))
        scaffold_fx: Any = None
        if in_war3() and cj is not None:
            bref = getattr(bld, "game_ref", None)
            if bref is not None:
                try:
                    if callable(getattr(cj, "PauseUnit", None)):
                        cj.PauseUnit(bref, True)
                except Exception:
                    pass
            bld_anim = getattr(bld, "animator", None)
            if bld_anim is not None and not getattr(bld_anim, "is_destroyed", True):
                from core.m23_animator import AnimClip

                bld_anim.play_oneshot(
                    AnimClip(
                        name="birth",
                        duration_ms=max(1000, int(btime * 1000)),
                        loop=False,
                        speed=max(0.15, 2.0 / max(1.0, btime)),
                    ),
                    priority=40,
                    force=True,
                )
            try:
                scaffold_fx = cj.AddSpecialEffect(_SCAFFOLD_FX, gx, gy)
            except Exception:
                scaffold_fx = None
            wref = getattr(builder, "game_ref", None)
            if wref is not None and opt.effective_style() == "human":
                try:
                    bx, by = _unit_pos(builder)
                    ang = math.degrees(math.atan2(gy - by, gx - bx))
                    if callable(getattr(cj, "SetUnitFacing", None)):
                        cj.SetUnitFacing(wref, ang)
                except Exception:
                    pass
                w_anim = getattr(builder, "animator", None)
                if w_anim is not None and not getattr(w_anim, "is_destroyed", True):
                    from core.m23_animator import AnimClip

                    w_anim.play_oneshot(
                        AnimClip(name="stand work", duration_ms=max(1000, int(btime * 1000)), loop=True),
                        priority=25,
                        force=True,
                    )

        site = ConstructionSite(
            building_hid=bld_hid,
            building=bld,
            owner_id=int(getattr(owner, "id", 0)),
            builder_hid=builder_hid,
            option=opt,
            gx=gx,
            gy=gy,
            build_time=btime,
            elapsed=0.0,
            progress=0.0,
            paused=False,
            scaffold_fx=scaffold_fx,
        )
        setattr(bld, "_under_construction", True)
        setattr(bld, "_construction_site", site)
        self._sites[bld_hid] = site
        self._ensure_sim_timer()

        log_info(f"[Build] 开始纯 Python 施工: [{opt.name}] ({opt.building_id}) @ ({gx:.0f}, {gy:.0f}), 耗时={btime:.1f}s")
        if opt.on_started is not None:
            try:
                opt.on_started(owner, bld, gx, gy, opt)
            except Exception:
                pass
        bus.emit("build:started", owner=owner, builder=builder, building=bld, option=opt, x=gx, y=gy)
        self._notify()
        return site

    def _complete_construction_site(self, site: ConstructionSite) -> None:
        self._sites.pop(site.building_hid, None)
        self._destroy_scaffold_fx(site)
        bld = site.building
        if bld is not None and not getattr(bld, "is_destroyed", False):
            setattr(bld, "_under_construction", False)
            setattr(bld, "_construction_site", None)
            if in_war3() and cj is not None and getattr(bld, "game_ref", None) is not None:
                bref = bld.game_ref
                try:
                    if callable(getattr(cj, "PauseUnit", None)):
                        cj.PauseUnit(bref, False)
                except Exception:
                    pass
            bld_anim = getattr(bld, "animator", None)
            if bld_anim is not None and not getattr(bld_anim, "is_destroyed", True):
                bld_anim.return_to_base(force=True)
        builder = ObjectManager.get(site.builder_hid) if site.builder_hid else None
        if builder is not None and not getattr(builder, "is_destroyed", False) and site.option.effective_style() == "human":
            w_anim = getattr(builder, "animator", None)
            if w_anim is not None and not getattr(w_anim, "is_destroyed", True):
                w_anim.return_to_base(force=True)
        owner = Player.get(site.owner_id)
        log_info(f"[Build] 施工完成: [{site.option.name}] ({site.option.building_id}) @ ({site.gx:.0f}, {site.gy:.0f})")
        if site.option.on_built is not None:
            try:
                site.option.on_built(owner, bld, site.gx, site.gy, site.option)
            except Exception:
                pass
        bus.emit("build:completed", owner=owner, builder=builder, building=bld, option=site.option, x=site.gx, y=site.gy)
        self._notify()

    def _on_sync_cancel_construction(self, sender: Any, payload: Any) -> None:
        if self._destroyed or not isinstance(payload, dict):
            return
        bhid = int(payload.get("b", 0) or 0)
        site = self._sites.get(bhid)
        if site is None:
            return
        sender_id = _resolve_sender_player_id(sender)
        if sender_id != site.owner_id:
            return

        self._sites.pop(bhid, None)
        self._destroy_scaffold_fx(site)
        owner = Player.get(site.owner_id)
        rg = site.refund_gold
        rl = site.refund_lumber
        if rg > 0:
            owner.gold = int(owner.gold) + rg
        if rl > 0:
            owner.lumber = int(owner.lumber) + rl

        bld = site.building
        if bld is not None and not getattr(bld, "is_destroyed", False):
            setattr(bld, "_under_construction", False)
            setattr(bld, "_construction_site", None)
            if callable(getattr(bld, "remove", None)):
                try:
                    bld.remove()
                except Exception:
                    pass

        log_info(f"[Build] 已取消施工 [{site.option.name}]，返还金币 +{rg} 木材 +{rl}")
        if site.option.on_cancelled is not None:
            try:
                site.option.on_cancelled(owner, bld, site.option)
            except Exception:
                pass
        bus.emit("build:cancelled", owner=owner, building=bld, option=site.option, refund_gold=rg, refund_lumber=rl)
        self._notify()

    # ------------------------------------------------------------------
    # 确定性施工推进时钟（50ms / 支持单测直接调用 tick_simulation(dt)）
    # ------------------------------------------------------------------
    def _ensure_sim_timer(self) -> None:
        if self._sim_timer is None:
            self._sim_timer = timer_loop(_SIM_TICK_MS, self._on_sim_tick)

    def _stop_sim_timer(self) -> None:
        if self._sim_timer is not None:
            self._sim_timer.remove()
            self._sim_timer = None

    def _on_sim_tick(self, _t: Any = None) -> None:
        self.tick_simulation(_SIM_TICK_MS / 1000.0)

    def tick_simulation(self, dt_sec: float) -> None:
        """推进所有待抵达建造指令与施工工地（确定性，可由定时器和单元测试共同调用）。"""
        if self._destroyed:
            self._stop_sim_timer()
            return
        dt = max(0.0, float(dt_sec))

        # 1. 推进待前往工地的建造者
        for bhid in list(self._pending_orders.keys()):
            order = self._pending_orders.get(bhid)
            if order is None:
                continue
            builder = ObjectManager.get(bhid)
            if (
                builder is None
                or getattr(builder, "is_destroyed", False)
                or (callable(getattr(builder, "is_alive", None)) and not builder.is_alive())
            ):
                self._pending_orders.pop(bhid, None)
                continue
            bx, by = _unit_pos(builder)
            dist = _dist_xy(bx, by, order.gx, order.gy)
            reach = order.option.grid_size * 32.0 + 140.0
            if dist <= reach:
                self._pending_orders.pop(bhid, None)
                owner = Player.get(order.owner_id)
                self._start_construction_site(owner, builder, order.option, order.gx, order.gy)
            elif dist > order.last_dist + 96.0:
                # 建造者被玩家拉走转向其他方向，自动取消前往
                self._pending_orders.pop(bhid, None)
                log_info(f"[Build] 建造者偏离路线，取消前往施工 [{order.option.name}]")
            else:
                if dist < order.last_dist:
                    order.last_dist = dist

        # 2. 推进所有施工中的建筑工地
        for bhid in list(self._sites.keys()):
            site = self._sites.get(bhid)
            if site is None:
                continue
            bld = site.building
            if (
                bld is None
                or getattr(bld, "is_destroyed", False)
                or (callable(getattr(bld, "is_alive", None)) and not bld.is_alive())
            ):
                self._sites.pop(bhid, None)
                self._destroy_scaffold_fx(site)
                bus.emit("build:destroyed", building=bld, option=site.option)
                self._notify()
                continue

            style = site.option.effective_style()
            if style == "human":
                builder = ObjectManager.get(site.builder_hid) if site.builder_hid else None
                work_range = site.option.grid_size * 32.0 + 180.0
                worker_ok = (
                    builder is not None
                    and not getattr(builder, "is_destroyed", False)
                    and (not callable(getattr(builder, "is_alive", None)) or builder.is_alive())
                    and _dist_xy(*_unit_pos(builder), site.gx, site.gy) <= work_range
                )
                site.paused = not worker_ok
            else:
                site.paused = False

            if not site.paused and dt > 0.0:
                step = min(1.0 - site.progress, dt / max(0.05, site.build_time))
                site.progress = min(1.0, site.progress + step)
                site.elapsed += dt
                max_hp = max(10.0, float(getattr(bld, "max_life", 100.0) or 100.0))
                cur_hp = float(getattr(bld, "life", 1.0) or 1.0)
                bld.life = min(max_hp, cur_hp + max_hp * 0.90 * step)
                if site.progress >= 1.0 - 1e-6:
                    self._complete_construction_site(site)

        if not self._pending_orders and not self._sites:
            self._stop_sim_timer()

    @staticmethod
    def _destroy_scaffold_fx(site: ConstructionSite) -> None:
        if site.scaffold_fx is not None and in_war3() and cj is not None:
            try:
                cj.DestroyEffect(site.scaffold_fx)
            except Exception:
                pass
        site.scaffold_fx = None

    # ------------------------------------------------------------------
    # 选址轮询与 3D 逐格绿/红预览渲染（纯本地）
    # ------------------------------------------------------------------
    def _start_poll_timer(self) -> None:
        if self._poll_timer is None:
            self._poll_timer = timer_loop(25, self._on_poll)

    def _stop_poll_timer(self) -> None:
        if self._poll_timer is not None:
            self._poll_timer.remove()
            self._poll_timer = None

    @staticmethod
    def _read_cursor_terrain() -> Tuple[float, float]:
        if not in_war3() or japi is None:
            return (0.0, 0.0)
        try:
            tx = float(japi.DzGetMouseTerrainX() or 0.0) if callable(getattr(japi, "DzGetMouseTerrainX", None)) else 0.0
            ty = float(japi.DzGetMouseTerrainY() or 0.0) if callable(getattr(japi, "DzGetMouseTerrainY", None)) else 0.0
            return (tx, ty)
        except Exception:
            return (0.0, 0.0)

    def _just_pressed(self, vk: int) -> bool:
        try:
            down = bool(get_ui_backend().is_key_down(vk))
        except Exception:
            down = False
        was = self._prev_down.get(vk, False)
        self._prev_down[vk] = down
        return down and not was

    def _on_poll(self, _t: Any = None) -> None:
        opt = self._placing_option
        if opt is None or self._destroyed:
            self._stop_poll_timer()
            return
        if self._just_pressed(_VK_ESC) or self._just_pressed(_VK_RBUTTON):
            self.cancel_placement()
            return

        from ui.u14_imgui_bridge import imgui_overlay

        on_ui = bool(imgui_overlay.wants_mouse) if imgui_overlay.is_loaded else False
        if self._just_pressed(_VK_LBUTTON):
            if not on_ui:
                self.confirm_placement()
            return

        tx, ty = self._read_cursor_terrain()
        gx, gy, can_build, cell_states = self.evaluate_placement(tx, ty, opt)
        self._last_grid_pos = (gx, gy)
        self._last_can_build = can_build
        self._last_cell_states = cell_states
        self._update_preview_visuals(gx, gy, opt, can_build, cell_states)
        if imgui_overlay.is_loaded:
            imgui_overlay.set_cursor("target" if can_build else "disabled")

    def _ensure_tile_pool(self, needed: int) -> None:
        if not in_war3() or cj is None or not hasattr(cj, "CreateImage"):
            return
        while len(self._tile_images) < min(_MAX_GRID_CELLS, needed):
            try:
                img = cj.CreateImage(_TILE_TEX, _GRID_STEP, _GRID_STEP, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 2)
                if img:
                    cj.SetImageConstantHeight(img, False, 0.0)
                    cj.SetImageRenderAlways(img, False)
                    self._tile_images.append(img)
                else:
                    break
            except Exception:
                break

    def _update_preview_visuals(
        self, gx: float, gy: float, opt: BuildingOption, can_build: bool, cell_states: List[bool]
    ) -> None:
        if not in_war3() or cj is None:
            return
        cells = build_grid_cell_centers(gx, gy, opt.grid_size)
        # 严格复用开局对称预建的 _tile_images，绝不在本地悬停路径懒调 CreateImage / AddSpecialEffect（防 DS-C3 偏移全局 JASS 句柄池）
        for i, img in enumerate(self._tile_images):
            try:
                if i < len(cells):
                    cx, cy = cells[i]
                    ok = cell_states[i] if i < len(cell_states) else can_build
                    cj.SetImagePosition(img, cx - _GRID_STEP * 0.5, cy - _GRID_STEP * 0.5, 0.0)
                    if ok:
                        cj.SetImageColor(img, 70, 255, 90, 210)
                    else:
                        cj.SetImageColor(img, 255, 65, 65, 225)
                    cj.ShowImage(img, True)
                else:
                    cj.ShowImage(img, False)
            except Exception:
                pass

    def _destroy_ghost_fx(self) -> None:
        if self._ghost_fx is not None and in_war3() and cj is not None:
            try:
                cj.DestroyEffect(self._ghost_fx)
            except Exception:
                pass
        self._ghost_fx = None
        self._ghost_fx_model = ""

    def _hide_preview_visuals(self) -> None:
        if in_war3() and cj is not None:
            for img in self._tile_images:
                try:
                    cj.ShowImage(img, False)
                except Exception:
                    pass
        self._destroy_ghost_fx()

    def _notify(self) -> None:
        if callable(self._on_state_change):
            try:
                self._on_state_change()
            except Exception:
                pass

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        self.cancel_placement()
        self._stop_sim_timer()
        for site in list(self._sites.values()):
            self._destroy_scaffold_fx(site)
        self._sites.clear()
        self._pending_orders.clear()
        if in_war3() and cj is not None:
            for img in self._tile_images:
                try:
                    cj.DestroyImage(img)
                except Exception:
                    pass
        self._tile_images.clear()
        if self._sync_registered:
            sync.off(BUILD_SYNC_KEY, self._on_sync_build)
            sync.off(BUILD_CANCEL_SYNC_KEY, self._on_sync_cancel_construction)
            self._sync_registered = False
        self._unit_menus.clear()
        self._type_menus.clear()
        self._option_by_id.clear()


__all__ = [
    "BUILD_CANCEL_SYNC_KEY",
    "BUILD_SYNC_KEY",
    "BuildingOption",
    "BuildController",
    "ConstructionSite",
    "PendingBuildOrder",
    "build_grid_cell_centers",
    "snap_to_build_grid",
]
