# -*- coding: utf-8 -*-
"""
game_ui/war3_hud.py — 魔兽争霸 III 局内全量替代 HUD（CustomWar3HUD）

基于 `src/ui` 纯框架层构建的局内业务界面，与底层 UI 框架彻底解耦：
1. 顶部 4 枚菜单按钮（F9~F12）+ 右侧资源栏（金/木/人口/维修费）+ 局内时钟
2. 左上角 F1~F6 多英雄快捷头像栏（技能点脉冲闪光、选中常亮、阵亡置灰、按住锁屏跟随）
3. 左下角自研雷达小地图 + 右侧 5 个功能按钮
4. 底部原生 3D 大头像 + ConsoleUI 圆弧石雕层 + 64 位千亿血蓝条
5. 中央单选信息卡（名称/经验条/攻防/三围悬停反馈与动态 Tooltip + Buff 栏）与 2×6 多选网格
6. 6 格物品栏 + 12 格技能栏（按选中单位独立切换 + 联机同步点击）
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

from combat.c07_skill import CastContext, SkillBook, SkillInstance, TargetType
from combat.c08_caster import skill_caster
from core.m02_event import bus
from core.m05_timer import FrameTimer, clock as logic_clock_ms, loop as timer_loop, wait as timer_wait
from core.m10_player import Player
from core.m21_diagnostics import profiler
from game_ui.build_controller import BuildController, BuildingOption
from game_ui.cast_controller import CastController
from game_ui.hud_action_bar import HUDActionBarMixin
from game_ui.hud_minimap import HUDMinimapMixin
from game_ui.hud_models import ItemSlotConfig, SkillSlotConfig, War3UnitProxy
from game_ui.hud_overhead_bars import UnitOverheadBarManager
from game_ui.hud_portrait_info import HUDPortraitInfoMixin
from game_ui.imgui_hud import ImGuiBottomHUDRenderer
from game_ui.war3_assets import (
    BUILTIN_UNIT_VISUALS,
    DEFAULT_BUFF_ICON,
    DEFAULT_EMPTY_SLOT_ICON,
    DEFAULT_HERO_ICON,
    DEFAULT_HERO_MODEL,
    DEFAULT_HERO_PORTRAIT_MODEL,
    DEFAULT_HOTKEYS,
    DEFAULT_UNIT_ICON,
    DEFAULT_UNIT_MODEL,
    WAR3_BLACK_BG,
    WAR3_BOX_BG,
    WAR3_CONSOLE_TILE_01,
    WAR3_CONSOLE_TILE_02,
    WAR3_CONSOLE_TILE_03,
    WAR3_CONSOLE_TILE_04,
    WAR3_INVENTORY_COVER,
    WAR3_FORMATION_OFF,
    WAR3_FORMATION_ON,
    WAR3_FRAME_BG,
    WAR3_GOLD_GLOW_TEX,
    WAR3_GOLD_ICON,
    WAR3_INFOCARD_ARMOR,
    WAR3_INFOCARD_ATK,
    WAR3_INFOCARD_ATTR,
    WAR3_INFOCARD_ATTR_AGI,
    WAR3_INFOCARD_ATTR_INT,
    WAR3_LUMBER_ICON,
    WAR3_MINIMAP_BTNS,
    WAR3_MINIMAP_HERO_ICON,
    WAR3_MINIMAP_PING_RING,
    WAR3_MINIMAP_TERRAIN,
    WAR3_MM_ALLY_ACTIVE,
    WAR3_MM_ALLY_OFF,
    WAR3_MM_ALLY_ON,
    WAR3_MM_CREEP_OFF,
    WAR3_MM_CREEP_ON,
    WAR3_MM_TERRAIN_OFF,
    WAR3_MM_TERRAIN_ON,
    WAR3_OOM_BLUE_TEX,
    WAR3_READONLY_GRAY_TEX,
    WAR3_SUPPLY_ICON,
    WAR3_TIME_ARCH,
    WAR3_TOP_BTN_DISABLED_BG,
    WAR3_TOP_BTN_DOWN,
    WAR3_TOP_BTN_HIGHLIGHT,
    WAR3_TOP_BTN_UP,
    WAR3_WHITE_TEX,
    WAR3_XP_BORDER,
    WAR3_XP_FILL,
    to_disabled_icon,
)
from ui.u01_constants import format_big_number, px_to_war3_pos, px_to_war3_size
from ui.u02_fdf import DEFAULT_DARK_TEX
from ui.u03_backend import get_ui_backend
from ui.u04_widget import UILayer, Widget
from ui.u05_panel import Panel, Texture
from ui.u06_text import Text
from ui.u07_button import Button
from ui.u08_progress import Progress
from ui.u09_model_edit import Model
from ui.u11_sync_bridge import ui_sync
from ui.u14_imgui_bridge import imgui_overlay
from ui.u14_mdx_camera import normalize_mdx_path, resolve_unit_portrait


def hide_war3_native_ui(*, keep_minimap: bool = False) -> None:
    """一键隐藏魔兽全部原生 UI 并消除上下黑边"""
    get_ui_backend().hide_native_ui(keep_minimap=keep_minimap)


class CustomWar3HUD(HUDPortraitInfoMixin, HUDMinimapMixin, HUDActionBarMixin):
    """全量替代魔兽原生界面的现代 Python HUD（由头像/信息卡、小地图、技能物品栏三大子模块装配而成）"""

    def __init__(
        self,
        *,
        hide_native: bool = True,
        embed_native_minimap: bool = True,
        minimap_texture: str = WAR3_MINIMAP_TERRAIN,
        refresh_ms: int = 100,
        sync_prefix: str = "hud",
        show_overhead_bars: bool = True,
    ) -> None:
        self._sync_prefix = str(sync_prefix)
        self._minimap_terrain_tex: str = str(minimap_texture or WAR3_MINIMAP_TERRAIN)
        self._destroyed: bool = False
        self.overhead_bars: Optional[UnitOverheadBarManager] = (
            UnitOverheadBarManager(max_bars=80) if show_overhead_bars else None
        )
        self._hero: Any = None
        self._active_unit: Any = None
        self._selected_units: List[Any] = []
        self._manual_selection_override: bool = False
        self._last_sel_signature: tuple[Any, ...] = ()
        self._sel_poll_timer: Optional[FrameTimer] = None
        self._current_portrait_key: tuple[str, int] = ("", -1)
        self._current_portrait_model: str = DEFAULT_HERO_PORTRAIT_MODEL
        self._unit_visuals: Dict[str, tuple[str, str, Optional[str]]] = {}
        self._slk_visual_cache: Dict[str, tuple[str, str, Optional[str]]] = {}
        self._unit_portrait_cameras: Dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {}
        self._local_player: Optional[Player] = None
        self._skills: List[Optional[SkillSlotConfig]] = [None] * 12
        self._items: List[Optional[ItemSlotConfig]] = [None] * 6
        self._unit_skills: Dict[Any, List[Optional[SkillSlotConfig]]] = {}
        self._unit_items: Dict[Any, List[Optional[ItemSlotConfig]]] = {}
        self._type_skills: Dict[str, List[Optional[SkillSlotConfig]]] = {}
        self._displayed_bar_unit_key: Any = None
        self._refresh_timer: Optional[FrameTimer] = None
        self._world_bars_timer: Optional[FrameTimer] = None
        self._camera_locked_hero: bool = False
        self._minimap_dragging: bool = False
        self._minimap_last_cam: Optional[tuple[float, float]] = None
        self._mm_rclick_sync_key: str = f"{self._sync_prefix}:mm_rclick"
        self._mm_ping_sync_key: str = f"{self._sync_prefix}:mm_ping"
        self._select_unit_sync_key: str = f"{self._sync_prefix}:select_unit"
        self._mm_ping_timer: Optional[FrameTimer] = None
        self._mm_signal_timer: Optional[FrameTimer] = None
        self._last_minimap_order: Optional[tuple[Any, float, float]] = None
        self._last_minimap_signal: Optional[tuple[Any, float, float]] = None
        # 小地图 5 项原生功能状态
        self._mm_ping_mode: bool = False
        self._mm_ally_color_mode: int = 0  # 0=默认, 1=仅分自己/友/敌, 2=敌我高亮
        self._mm_show_terrain: bool = True
        self._mm_show_creeps: bool = True
        self._mm_formation_on: bool = True
        self._active_sel_idx: int = 0
        self._hk_prev_down: Dict[int, bool] = {}
        self._sel_group: Any = None
        try:
            from core.m01_platform import cj as _cj_g, in_war3 as _in_w3_g

            if _in_w3_g() and _cj_g is not None and callable(getattr(_cj_g, "CreateGroup", None)):
                self._sel_group = _cj_g.CreateGroup()
        except Exception:
            self._sel_group = None
        self.build_controller: BuildController = BuildController(
            get_active_unit=lambda: self._active_unit or self._hero,
            is_own_unit=self._is_owned_by_local_player,
            on_state_change=self._on_build_state_change,
        )
        ui_sync.on(self._mm_rclick_sync_key, self._on_sync_minimap_right_click)
        ui_sync.on(self._mm_ping_sync_key, self._on_sync_minimap_signal)
        ui_sync.on(self._select_unit_sync_key, self._on_sync_select_unit)

        if hide_native:
            hide_war3_native_ui(keep_minimap=False)

        # =====================================================================
        # 纯 Dear ImGui 模式（32 位魔兽实机）：从源头彻底跳过全部 100+ 旧版 DzFrame 创建，
        # 零 DzFrame 句柄消耗、零隐藏控件幽灵占位、零进图卡顿闪烁！
        # =====================================================================
        if imgui_overlay.is_loaded:
            self._use_native_portrait: bool = False
            self._native_portrait_fid: int = 0
            self._native_arch_mask_fid: int = 0
            self._top_menu_handlers: Dict[int, Callable[[Any], None]] = {}
            self._selected_ground_loot: Any = None
            self._map_bounds = self._read_map_bounds()
            self._displayed_skillbook_ver: int = -1
            self.hero_bar_slots: List[Dict[str, Any]] = []
            self.cast_controller = CastController(
                get_active_unit=lambda: self._active_unit or self._hero,
                is_own_unit=self._is_owned_by_local_player,
                get_selected_units=lambda: list(self._selected_units),
                owner_widget=None,
                on_state_change=self._refresh_skill_bar_states,
            )
            self._selection_hold_unit: Any = None
            self._selection_hold_until_ms: float = 0.0
            self.cast_controller.install()
            self.cast_controller._on_loot_selected = self._on_ground_loot_selected
            self.cast_controller._on_restore_selection = self._request_sync_select_unit
            self.cast_controller._on_hold_selection = self.hold_selection_display
            skill_caster.set_cast_hook(self._on_skill_caster_executed)
            self._inv_change_sub = bus.on("inventory:changed", self._on_inventory_changed)
            self._imgui_hud: Optional[ImGuiBottomHUDRenderer] = ImGuiBottomHUDRenderer(self)
            self._nuke_war3_native_ui()
            if refresh_ms > 0:
                self._refresh_timer = timer_loop(max(50, int(refresh_ms)), lambda _t=None: self.refresh())
                self._sel_poll_timer = timer_loop(35, self._tick_fast_selection)
                if not imgui_overlay.has_native_unit_reader and self.overhead_bars is not None:
                    self._world_bars_timer = timer_loop(16, self._tick_fast_world_bars)
            self._imgui_hud.sync()
            imgui_overlay.flush()
            return

        # =====================================================================
        # 严格按魔兽 1.27a 创建顺序分层（同属 UILayer.HUD 且统一 level=0，确保 Z 轴 100% 确定）：
        #   第 0 层（纯黑底板）：垫在底部控制台/小地图/头像/信息卡/技能格最底，隔绝绿色草地透出
        #   第 1 层（石雕后方）：3D 立体头像（由 HumanUITile02 金色拱门自然裁切顶部圆角）
        #   第 2 层（石雕底板）：HumanUITile01~04.blp（开启 DzFrameSetClip 裁掉顶部黑杠）
        #   第 3 层（石雕上方）：小地图 / 2×3 物品栏 / 4×3 技能栏 / 中央信息卡与文字 / 顶栏 / F1 头像
        # =====================================================================

        # --- 第 0 层：魔兽原生底部纯黑背景垫层 + 3D 战场防穿透遮罩（在头像拱门 514..696, 866..1022 处镂空，避免遮挡原生 DzFrameGetPortrait 导致黑脸） ---
        self.console_black_bg = Panel(
            x=0, y=810, w=1920, h=270, image="", alpha=0.0, level=0, layer=UILayer.HUD, block_pointer=True, name="hud_console_black_bg"
        )
        self.console_black_bg.add_texture(WAR3_BLACK_BG, x=0, y=42, w=514, h=228, alpha=1.0, level=0, name="hud_blk_left")
        self.console_black_bg.add_texture(WAR3_BLACK_BG, x=696, y=42, w=1224, h=228, alpha=1.0, level=0, name="hud_blk_right")
        self.console_black_bg.add_texture(WAR3_BLACK_BG, x=514, y=212, w=182, h=58, alpha=1.0, level=0, name="hud_blk_portrait_bot")
        self.console_black_bg.add_click_blocker(x=0, y=42, w=514, h=228, level=0, name="hud_block_left")
        self.console_black_bg.add_click_blocker(x=696, y=42, w=1224, h=228, level=0, name="hud_block_right")
        # 左侧小地图与按钮区纯黑背景与防穿透遮罩（彻底拦截点击小地图穿透到 3D 战场）
        self.console_black_bg.add_texture(WAR3_BLACK_BG, x=14, y=2, w=416, h=268, alpha=1.0, level=0, name="hud_blk_mm")
        self.console_black_bg.add_click_blocker(x=14, y=2, w=416, h=268, level=0, name="hud_block_mm")
        # 右侧 4×3 技能栏纯黑背景与防穿透遮罩
        self.console_black_bg.add_texture(WAR3_BLACK_BG, x=1468, y=14, w=432, h=256, alpha=1.0, level=0, name="hud_blk_skill")
        self.console_black_bg.add_click_blocker(x=1468, y=14, w=432, h=256, level=0, name="hud_block_skill")

        # --- 第 1 层：3D 立体动态大头像（魔兽实机优先使用原生 DzFrameGetPortrait + SIMPLEFRAME 圆弧遮罩实现 1:1 原版效果；离线模式保留 Model2 占位） ---
        self._use_native_portrait: bool = False
        self._native_portrait_fid: int = 0
        self._native_arch_mask_fid: int = 0
        self.portrait_bg = Panel(
            x=514,
            y=866,
            w=182,
            h=156,
            image="",
            alpha=0.0,
            level=0,
            layer=UILayer.HUD,
            name="hud_portrait_bg",
        )
        self.portrait_bg.set_clip(True)
        self.portrait_glow = self.portrait_bg.add_texture(
            r"ReplaceableTextures\TeamGlow\TeamGlow00.blp",
            x=0,
            y=0,
            w=182,
            h=156,
            alpha=0.58,
            level=0,
            name="hud_portrait_glow",
        )
        _init_p = resolve_unit_portrait(DEFAULT_HERO_MODEL)
        self.portrait_model = self.portrait_bg.add_model(
            _init_p.model_path or DEFAULT_HERO_PORTRAIT_MODEL,
            x=0,
            y=0,
            w=182,
            h=156,
            camera_source=_init_p.camera_source,
            camera_target=_init_p.camera_target,
            scale_xyz=(_init_p.model_scale, _init_p.model_scale, _init_p.model_scale),
            animation=_init_p.animation,
            level=0,
        )
        self._current_portrait_key = (_init_p.model_path or DEFAULT_HERO_PORTRAIT_MODEL, 0)
        if not imgui_overlay.is_loaded:
            self._init_native_portrait_and_arch_mask()

        # --- 第 2 层：底部 4 块魔兽原生人族石雕底板（HumanUITile01~04.blp，硬件裁剪 y=776..1080） ---
        self.console_root = Panel(x=0, y=776.0, w=1920, h=304.0, image="", alpha=0.0, level=0, layer=UILayer.HUD, name="hud_console_root")
        self.console_root.set_clip(True)
        # 血蓝条区域不透明纯黑底（贴齐 y=1018 金色横杠，位于 portrait_model 之上、石雕金框与血蓝文字之下）
        self.console_root.add_texture(WAR3_BLACK_BG, x=512.0, y=242.0, w=190.0, h=62.0, level=0, name="hud_portrait_hpmp_mask")
        self.console_root.add_texture(WAR3_CONSOLE_TILE_01, x=0.0, y=-156.8, w=614.4, h=460.8, level=0, name="hud_tile_01")
        self.console_root.add_texture(WAR3_CONSOLE_TILE_02, x=614.4, y=-156.8, w=614.4, h=460.8, level=0, name="hud_tile_02")
        self.console_root.add_texture(WAR3_CONSOLE_TILE_03, x=1228.8, y=-156.8, w=614.4, h=460.8, level=0, name="hud_tile_03")
        self.console_root.add_texture(WAR3_CONSOLE_TILE_04, x=1843.2, y=-156.8, w=76.8, h=460.8, level=0, name="hud_tile_04")
        # 无物品栏单位 / 未选中单位时盖住物品栏整块区域（与 HumanUITile01~04 同基准比例，自动受 console_root 裁剪）
        self.item_cover = self.console_root.add_texture(
            WAR3_INVENTORY_COVER,
            x=1134.0,
            y=-156.8,
            w=307.2,
            h=460.8,
            visible=False,
            level=0,
            name="hud_item_cover",
        )

        # --- 第 3 层：石雕上方的交互区与信息卡 ---
        # 3a. 左下角自研雷达小地图（按像素扫描精确内嵌于银框 x=23..355, y=816..1067）
        self._map_bounds = self._read_map_bounds()
        self.minimap_box = Panel(
            x=23,
            y=816,
            w=332,
            h=251,
            image="",
            alpha=0.0,
            level=0,
            layer=UILayer.HUD,
            name="hud_minimap_box",
        )
        self.minimap_canvas = self.minimap_box.add_button(
            x=0,
            y=0,
            w=332,
            h=251,
            normal_image=self._minimap_terrain_tex,
            alpha=1.0,
            hover_scale=1.0,
            level=0,
            name="hud_minimap_canvas",
        )
        self.minimap_canvas.on("down", self._on_minimap_down)
        self.minimap_canvas.on("hold_move", self._on_minimap_drag)
        self.minimap_canvas.on("up", self._on_minimap_up)
        self.minimap_canvas.on("right_click", self._on_minimap_right_click)
        self._blip_pool: List[Texture] = []
        for bi in range(40):
            dot = self.minimap_canvas.add_texture(
                r"ReplaceableTextures\TeamColor\TeamColor00.blp",
                x=0,
                y=0,
                w=6,
                h=6,
                visible=False,
                level=0,
                name=f"hud_mm_dot_{bi}",
            )
            self._blip_pool.append(dot)
        # 右键寻路目标闪烁标记点 & 信号标记点
        self._mm_ping_dot = self.minimap_canvas.add_texture(
            r"ReplaceableTextures\TeamColor\TeamColor06.blp",
            x=0,
            y=0,
            w=10,
            h=10,
            visible=False,
            level=0,
            name="hud_mm_ping_dot",
        )
        self._mm_signal_dot = self.minimap_canvas.add_texture(
            WAR3_MINIMAP_PING_RING,
            x=0,
            y=0,
            w=48,
            h=36,
            visible=False,
            level=0,
            name="hud_mm_signal_dot",
        )
        # 实时白色镜头视口框（4 条 1.5px 白色边线，随镜头位置与视距实时移动缩放）
        self._cam_box_top = self.minimap_canvas.add_texture(WAR3_WHITE_TEX, x=0, y=0, w=40, h=1.5, alpha=0.88, level=0, name="hud_mm_cam_t")
        self._cam_box_bot = self.minimap_canvas.add_texture(WAR3_WHITE_TEX, x=0, y=0, w=40, h=1.5, alpha=0.88, level=0, name="hud_mm_cam_b")
        self._cam_box_left = self.minimap_canvas.add_texture(WAR3_WHITE_TEX, x=0, y=0, w=1.5, h=30, alpha=0.88, level=0, name="hud_mm_cam_l")
        self._cam_box_right = self.minimap_canvas.add_texture(WAR3_WHITE_TEX, x=0, y=0, w=1.5, h=30, alpha=0.88, level=0, name="hud_mm_cam_r")
        if embed_native_minimap and not hide_native:
            wx, wy = px_to_war3_pos(18, 814)
            ww, wh = px_to_war3_size(342, 254)
            get_ui_backend().place_native_minimap(wx, wy, ww, wh)

        # 3b. 中右 6 格物品栏（四边严格对称居中于 2×3 金框：单格 76×54，x=1239/1334, y=880/949/1018）
        self.item_panel = Panel(
            x=1239, y=880, w=178, h=196, image="", alpha=0.0, level=0, layer=UILayer.HUD, block_pointer=True, name="hud_item_panel"
        )
        self.item_panel.add_text("物品栏", x=-7, y=-34, w=190, h=20, font_size=12, align="center", color="#FFCC00", level=0)
        self.item_buttons: List[Button] = []
        self.item_readonly_overlays: List[Texture] = []
        self.item_charge_labels: List[Text] = []
        for idx in range(6):
            col = idx % 2
            row = idx // 2
            ix = col * 95
            iy = row * 69
            btn = self.item_panel.add_button(
                x=ix,
                y=iy,
                w=76,
                h=54,
                normal_image=DEFAULT_EMPTY_SLOT_ICON,
                hover_scale=1.03,
                level=0,
                sync_key=f"{self._sync_prefix}:item:{idx}",
                sync_data={"slot": idx},
                on_sync_click=self._on_sync_item_click,
                name=f"hud_item_{idx}",
            )
            btn.on("click", lambda _b, s=idx: self._on_local_item_btn_click(s))
            btn.on("right_click", lambda _b, s=idx: self._on_local_item_right_click(s))
            btn.set_alpha(0.0)
            ro_ov = btn.add_texture(
                WAR3_READONLY_GRAY_TEX,
                x=0,
                y=0,
                w=76,
                h=54,
                alpha=1.0,
                visible=False,
                level=1,
                name=f"hud_item_ro_{idx}",
            )
            chg = btn.add_text("", x=40, y=34, w=32, h=18, font_size=12, align="right", color="#FFFFFF", level=2)
            self.item_buttons.append(btn)
            self.item_readonly_overlays.append(ro_ov)
            self.item_charge_labels.append(chg)

        # 3c. 右下 12 格技能/指令栏（比银框略小 3px 严格居中，完整露出四边银框：x=1470..1577..1682..1786..1890, y=835..914..992..1070）
        self.skill_panel = Panel(
            x=1477, y=839, w=416, h=230, image="", alpha=0.0, level=0, layer=UILayer.HUD, block_pointer=True, name="hud_skill_panel"
        )
        self.skill_buttons: List[Button] = []
        self.skill_hotkey_labels: List[Text] = []
        self.skill_oom_overlays: List[Texture] = []
        self.skill_state_overlays: List[Texture] = []
        self.skill_charge_labels: List[Text] = []
        self._skill_visual_cache: List[tuple[str, bool, str]] = [("", False, "") for _ in range(12)]
        for idx in range(12):
            col = idx % 4
            row = idx // 4
            sx = col * 105
            sy = row * 78
            btn = self.skill_panel.add_button(
                x=sx,
                y=sy,
                w=99,
                h=72,
                normal_image=DEFAULT_EMPTY_SLOT_ICON,
                alpha=0.18,
                hover_scale=1.0,
                level=0,
                sync_key=f"{self._sync_prefix}:skill:{idx}",
                sync_data={"slot": idx},
                on_sync_click=self._on_sync_skill_click,
                name=f"hud_skill_{idx}",
            )
            btn.on("click", lambda _b, s=idx: self._on_local_skill_btn_click(s))
            # 缺蓝半透明深蓝遮罩（32-bit Alpha TGA，贴图本身 47% 透明，清晰透出底下技能图标）
            oom_ov = btn.add_texture(
                WAR3_OOM_BLUE_TEX,
                x=0,
                y=0,
                w=99,
                h=72,
                alpha=1.0,
                visible=False,
                level=1,
                name=f"hud_skill_oom_{idx}",
            )
            # 状态高亮框（瞄准态=亮绿金 / 引导态=亮青 / 开关开启=暖金）
            glow = btn.add_texture(
                WAR3_GOLD_GLOW_TEX,
                x=0,
                y=0,
                w=99,
                h=72,
                alpha=0.82,
                visible=False,
                level=1,
                name=f"hud_skill_glow_{idx}",
            )
            hk_lbl = btn.add_text("", x=6, y=4, w=26, h=18, font_size=11, align="left", color="#FFDD55", level=2)
            chg_lbl = btn.add_text("", x=64, y=50, w=30, h=18, font_size=12, align="right", color="#66FFCC", level=2)
            self.skill_buttons.append(btn)
            self.skill_hotkey_labels.append(hk_lbl)
            self.skill_oom_overlays.append(oom_ov)
            self.skill_state_overlays.append(glow)
            self.skill_charge_labels.append(chg_lbl)

        # 3d. 中下方英雄信息卡（位于石雕上方，永不被石雕遮挡）
        self.hero_panel = Panel(
            x=504, y=840, w=700, h=236, image="", alpha=0.0, level=0, layer=UILayer.HUD, block_pointer=True, name="hud_hero_panel"
        )

        # 头像正下方原生绿字生命值 / 蓝字法力值（严格居中于上下两个金色横框，互不压线）
        hp_fmt = lambda cur, mx, _pct: f"|cff00ff00{format_big_number(cur)} / {format_big_number(mx)}|r"
        mp_fmt = lambda cur, mx, _pct: f"|cff55bbff{format_big_number(cur)} / {format_big_number(mx)}|r"
        self.hp_bar = self.hero_panel.add_progress(
            x=12, y=186, w=180, h=22, value=100, max_value=100, bar_color="#33CC55", font_size=14, text_format=hp_fmt, alpha=0.0, level=0
        )
        self.hp_bar._bar.set_alpha(0.0)
        self.mp_bar = self.hero_panel.add_progress(
            x=12, y=215, w=180, h=22, value=100, max_value=100, bar_color="#3399FF", font_size=14, text_format=mp_fmt, alpha=0.0, level=0
        )
        self.mp_bar._bar.set_alpha(0.0)

        # 中央信息卡（1:1 对齐魔兽原生排版与字号比例，居中于黑拱门内）
        self.hero_name_text = self.hero_panel.add_text("未选择单位", x=244, y=36, w=420, h=22, font_size=13.5, align="center", color="#FFFFFF", level=0)
        self._exp_bar_label: str = "等级 1"
        self.exp_bar = self.hero_panel.add_progress(
            x=248,
            y=60,
            w=412,
            h=24,
            bg_image=WAR3_FRAME_BG,
            bar_image=WAR3_XP_FILL,
            value=35,
            max_value=100,
            font_size=11.0,
            text_format=lambda _c, _m, _p: self._exp_bar_label,
            padding=2.5,
            level=0,
        )
        self.exp_bar.add_texture(WAR3_XP_BORDER, x=0, y=0, w=412, h=24, level=0, name="hud_xp_border")

        # 左侧：攻击图标 (58×46) + 攻击力两行文本；护甲图标 (58×46) + 护甲两行文本
        self.atk_icon = self.hero_panel.add_texture(WAR3_INFOCARD_ATK, x=248, y=94, w=58, h=46, level=0, name="hud_icon_atk")
        self.attr_lines = self.hero_panel.add_text(
            "|cffffcc00攻击力:|r\n  0",
            x=314,
            y=98,
            w=136,
            h=42,
            font_size=11.5,
            align="topleft",
            color="#FFFFFF",
            level=0,
        )
        self.armor_icon = self.hero_panel.add_texture(WAR3_INFOCARD_ARMOR, x=248, y=148, w=58, h=46, level=0, name="hud_icon_armor")
        self.armor_lines = self.hero_panel.add_text(
            "|cffffcc00护甲:|r\n  0.0",
            x=314,
            y=152,
            w=136,
            h=42,
            font_size=11.5,
            align="topleft",
            color="#FFFFFF",
            level=0,
        )

        # 右侧：英雄主属性图标 (58×46，垂直居中于攻防两行之间) + 力量/敏捷度/智力三围
        self.attr_icon = self.hero_panel.add_texture(WAR3_INFOCARD_ATTR, x=462, y=121, w=58, h=46, level=0, name="hud_icon_attr")
        self.hero_stats_text = self.hero_panel.add_text(
            "|cffffcc00力量:|r\n  20\n|cffffcc00敏捷度:|r\n  15\n|cffffcc00智力:|r\n  15",
            x=528,
            y=94,
            w=132,
            h=106,
            font_size=11.0,
            align="topleft",
            color="#FFFFFF",
            level=0,
        )
        # 底部「状态:」紧凑位于「护甲:」正下方
        self.hero_sub_text = self.hero_panel.add_text("状态:", x=314, y=200, w=52, h=20, font_size=11.0, align="left", color="#FFCC00", level=0)

        # 中央信息卡实时动态 Tooltip 热区（名称 / 经验条 / 攻击力 / 护甲 / 英雄三围，无悬停高亮框）
        def _make_info_hover(
            x: float,
            y: float,
            w: float,
            h: float,
            name: str,
            tip_fn: Callable[[], tuple[str, str, str]],
        ) -> Button:
            hb = self.hero_panel.add_button(
                x=x,
                y=y,
                w=w,
                h=h,
                normal_image="",
                alpha=0.0,
                level=0,
                name=name,
            )

            def _on_enter(_w: Any) -> None:
                if getattr(hb, "_tooltip_cfg", None) is not None:
                    hb._tooltip_cfg["icon"] = tip_fn()[2]

            hb.on("enter", _on_enter)
            hb.set_tooltip(
                lambda _w: tip_fn()[1],
                title=lambda _w: tip_fn()[0],
                icon="",
                width=310,
                follow_mouse=True,
                refresh_ms=250,
            )
            return hb

        self.name_hover_btn = _make_info_hover(244, 34, 420, 24, "hud_hover_name", self._build_info_name_tooltip)
        self.exp_hover_btn = _make_info_hover(248, 60, 412, 24, "hud_hover_exp", self._build_info_exp_tooltip)
        self.atk_hover_btn = _make_info_hover(246, 92, 204, 50, "hud_hover_atk", self._build_info_atk_tooltip)
        self.armor_hover_btn = _make_info_hover(246, 146, 204, 50, "hud_hover_armor", self._build_info_armor_tooltip)
        self.attr_hover_btn = _make_info_hover(460, 92, 200, 106, "hud_hover_attr", self._build_info_attr_tooltip)

        self.buff_slots: List[Button] = []
        self.buff_stack_labels: List[Text] = []
        for i in range(8):
            bx = 368 + i * 32
            by = 196
            b_btn = self.hero_panel.add_button(
                x=bx,
                y=by,
                w=28,
                h=28,
                normal_image=DEFAULT_BUFF_ICON,
                visible=False,
                level=0,
                name=f"hud_buff_{i}",
            )
            st = b_btn.add_text("", x=12, y=18, w=20, h=16, font_size=11, align="right", color="#FFFF66", level=0)
            self.buff_slots.append(b_btn)
            self.buff_stack_labels.append(st)

        # 框选多单位 2×6（最多 12 格）魔兽原生风格卡片网格（严格水平+垂直居中于黑拱门内，与单选信息卡互斥）
        self.multi_select_panel = self.hero_panel.add_panel(
            x=250, y=52, w=412, h=164, image="", alpha=0.0, visible=False, level=0, name="hud_multi_select_panel"
        )
        # 地面物品选中信息面板（左键点地上掉落物时，底部 HUD 直接切到该面板展示物品详情）
        self.loot_hud_panel = self.hero_panel.add_panel(
            x=244, y=32, w=424, h=190, image="", alpha=0.0, visible=False, level=0, name="hud_loot_info_panel"
        )
        self._loot_hud_title = self.loot_hud_panel.add_text(
            "", x=8, y=4, w=408, h=24, font_size=14, align="center", color="#FFFFFF", level=0
        )
        self._loot_hud_icon = self.loot_hud_panel.add_texture(
            DEFAULT_EMPTY_SLOT_ICON, x=14, y=38, w=62, h=62, level=0, name="hud_loot_icon"
        )
        self._loot_hud_cat = self.loot_hud_panel.add_text(
            "", x=88, y=38, w=324, h=20, font_size=12, align="left", color="#CCCCCC", level=0
        )
        self._loot_hud_attrs = self.loot_hud_panel.add_text(
            "", x=88, y=62, w=324, h=40, font_size=12, align="left", color="#66FF99", level=0
        )
        self._loot_hud_desc = self.loot_hud_panel.add_text(
            "", x=14, y=108, w=396, h=76, font_size=11.5, align="left", color="#DDDDDD", level=0
        )
        self._selected_ground_loot: Any = None
        self.multi_select_cards: List[Panel] = []
        self.multi_select_btns: List[Button] = []
        self.multi_select_hp_bars: List[Progress] = []
        self.multi_select_mp_bars: List[Progress] = []
        for m_idx in range(12):
            mr, mc = divmod(m_idx, 6)
            card = self.multi_select_panel.add_panel(
                x=mc * 70,
                y=mr * 86,
                w=60,
                h=76,
                image=WAR3_FRAME_BG,
                alpha=0.88,
                visible=False,
                level=0,
                name=f"hud_ms_card_{m_idx}",
            )
            c_btn = card.add_button(
                x=2,
                y=2,
                w=56,
                h=50,
                normal_image=DEFAULT_UNIT_ICON,
                hover_scale=1.04,
                on_click=lambda _b, i=m_idx: self._on_multi_select_card_click(i),
                level=0,
                name=f"hud_ms_btn_{m_idx}",
            )
            c_hp = card.add_progress(
                x=2, y=54, w=56, h=8, value=100, max_value=100, bar_color="#00EE00", show_text=False, padding=1.0, level=0
            )
            c_mp = card.add_progress(
                x=2, y=64, w=56, h=8, value=100, max_value=100, bar_color="#2288FF", show_text=False, padding=1.0, level=0
            )
            self.multi_select_cards.append(card)
            self.multi_select_btns.append(c_btn)
            self.multi_select_hp_bars.append(c_hp)
            self.multi_select_mp_bars.append(c_mp)

        # 3b. 小地图右侧 5 个功能小按钮（按像素扫描精确落入 4 个方金框 y=824/865/906/947 与底部椭圆槽 y=994）
        self.minimap_side_btns: List[Button] = []
        _mm_side_slots = ((-16, 34), (25, 34), (66, 34), (107, 34), (154, 30))
        _mm_side_handlers = (
            self._on_mm_btn_ping,
            self._on_mm_btn_ally_color,
            self._on_mm_btn_terrain,
            self._on_mm_btn_creeps,
            self._on_mm_btn_formation,
        )
        for sbi, (sb_tex, sb_tip) in enumerate(WAR3_MINIMAP_BTNS):
            sy, sh = _mm_side_slots[sbi]
            sbtn = self.hero_panel.add_button(
                x=-128,
                y=sy,
                w=46,
                h=sh,
                normal_image=sb_tex,
                hover_scale=1.05,
                on_click=_mm_side_handlers[sbi],
                level=0,
                name=f"hud_mm_side_{sbi}",
            )
            sbtn.set_tooltip(sb_tip, title="|cffffcc00小地图功能|r", width=200, follow_mouse=True)
            self.minimap_side_btns.append(sbtn)

        # 3c. 顶部原生石雕菜单与资源栏（复用 HumanUITile01~04.blp 顶部石雕，用 DzFrameSetClip 仅保留 y=0..120）
        self.top_bar = Panel(x=0, y=0, w=1920, h=120, image="", alpha=0.0, level=0, layer=UILayer.HUD, name="hud_top_bar")
        self.top_bar.set_clip(True)
        # 顶栏背后垫纯黑底与防穿透遮罩（覆盖 8 个凹槽与中央时钟环内部，防止草地透出与点击穿透）
        self.top_bar.add_texture(WAR3_BLACK_BG, x=0, y=0, w=1920, h=36, alpha=1.0, level=0, name="hud_top_blk_strip")
        self.top_bar.add_click_blocker(x=0, y=0, w=1920, h=38, level=0, name="hud_block_top")
        self.top_bar.add_texture(WAR3_BLACK_BG, x=906, y=10, w=108, h=58, alpha=1.0, level=0, name="hud_top_blk_clock")
        # 铺 4 块原生石雕贴图（y=0..460.8，超出 y=120 的底部控制台部分自动被 DzFrameSetClip 裁掉）
        self.top_bar.add_texture(WAR3_CONSOLE_TILE_01, x=0.0, y=0.0, w=614.4, h=460.8, level=0, name="hud_top_tile_01")
        self.top_bar.add_texture(WAR3_CONSOLE_TILE_02, x=614.4, y=0.0, w=614.4, h=460.8, level=0, name="hud_top_tile_02")
        self.top_bar.add_texture(WAR3_CONSOLE_TILE_03, x=1228.8, y=0.0, w=614.4, h=460.8, level=0, name="hud_top_tile_03")
        self.top_bar.add_texture(WAR3_CONSOLE_TILE_04, x=1843.2, y=0.0, w=76.8, h=460.8, level=0, name="hud_top_tile_04")

        # 左侧 4 个原版石槽菜单按钮（人族皇家蓝底 + 禁用灰底 + 悬停/按下高亮层 + 九宫格边框）
        self.top_menu_buttons: List[Button] = []
        self._top_menu_labels: List[str] = ["任务 (F9)", "菜单 (F10)", "盟友 (F11)", "记录 (F12)"]
        self._top_menu_disabled_overlays: List[Texture] = []
        self._top_menu_highlight_overlays: List[Texture] = []
        self._top_menu_handlers: Dict[int, Callable[[Button], None]] = {}
        _top_menu_slots = (
            (2, 206, "任务 (F9)"),
            (206, 206, "菜单 (F10)"),
            (410, 206, "盟友 (F11)"),
            (614, 206, "记录 (F12)"),
        )
        for mi, (mx, mw, raw_label) in enumerate(_top_menu_slots):
            mbtn = self.top_bar.add_button(
                x=mx,
                y=-1,
                w=mw,
                h=38,
                normal_image="",
                template="py_top_btn",
                alpha=1.0,
                text=f"|cffffcc00{raw_label}|r",
                font_size=13.0,
                text_color="#FFCC00",
                hover_scale=1.0,
                on_click=lambda b, i=mi: self._on_top_menu_click(i, b),
                level=0,
                name=f"hud_top_menu_{mi}",
            )
            dis_ov = mbtn.add_texture(
                WAR3_TOP_BTN_DISABLED_BG, x=4, y=4, w=mw - 8, h=30, alpha=0.95, visible=False, level=0, name=f"hud_tm_dis_{mi}"
            )
            hl_ov = mbtn.add_texture(
                WAR3_TOP_BTN_HIGHLIGHT, x=4, y=4, w=mw - 8, h=30, alpha=0.55, visible=False, level=0, name=f"hud_tm_hl_{mi}"
            )
            mbtn.on(
                "enter",
                lambda b, ov=hl_ov, lbl=raw_label: (ov.set_alpha(0.65), ov.show(), b.set_text(f"|cfffff4bb{lbl}|r")) if b.enabled else None,
            )
            mbtn.on(
                "leave",
                lambda b, ov=hl_ov, lbl=raw_label: (ov.hide(), b.set_text(f"|cffffcc00{lbl}|r") if b.enabled else None),
            )
            mbtn.on(
                "down",
                lambda b, ov=hl_ov: (ov.set_alpha(0.95), ov.show()) if b.enabled else None,
            )
            mbtn.on(
                "up",
                lambda b, ov=hl_ov: ov.set_alpha(0.65) if b.enabled else ov.hide(),
            )
            self.top_menu_buttons.append(mbtn)
            self._top_menu_disabled_overlays.append(dis_ov)
            self._top_menu_highlight_overlays.append(hl_ov)

        # 中央石雕时钟环内时间显示 + 悬停实时局内时间 Tooltip
        self.clock_text = self.top_bar.add_text("00:00", x=896, y=26, w=128, h=24, font_size=13, align="center", color="#FFDD55", level=0)
        self.clock_tip_zone = self.top_bar.add_panel(
            x=896, y=6, w=128, h=48, image="", alpha=0.0, interactive=True, level=0, name="hud_tip_clock"
        )
        self.clock_tip_zone.set_tooltip(
            lambda _w: f"已进行时间: |cffffdd55{self.clock_text.text}|r",
            title="|cffffcc00游戏时钟|r",
            width=200,
            follow_mouse=True,
            refresh_ms=500,
        )

        # 右侧 4 个原版石槽资源区（金币 / 木材 / 人口波次 / 维修费用）+ 实时动态悬停 Tooltip
        self.top_bar.add_texture(WAR3_GOLD_ICON, x=1112, y=6, w=24, h=24, level=0)
        self.gold_text = self.top_bar.add_text("0", x=1142, y=5, w=142, h=26, font_size=14, align="right", color="#FFFFFF", level=0)
        self.gold_tip_zone = self.top_bar.add_panel(
            x=1104, y=4, w=194, h=28, image="", alpha=0.0, interactive=True, level=0, name="hud_tip_gold"
        )
        self.gold_tip_zone.set_tooltip(
            lambda _w: (
                f"当前黄金: |cffffcc00{int(getattr(self._local_player, 'gold', 0) or 0):,}|r\n"
                f"用于训练单位、购买物品与升级科技。"
            ),
            title="|cffffcc00黄金|r",
            icon=WAR3_GOLD_ICON,
            width=240,
            follow_mouse=True,
            refresh_ms=200,
        )

        self.top_bar.add_texture(WAR3_LUMBER_ICON, x=1320, y=6, w=24, h=24, level=0)
        self.lumber_text = self.top_bar.add_text("0", x=1350, y=5, w=142, h=26, font_size=14, align="right", color="#FFFFFF", level=0)
        self.lumber_tip_zone = self.top_bar.add_panel(
            x=1312, y=4, w=194, h=28, image="", alpha=0.0, interactive=True, level=0, name="hud_tip_lumber"
        )
        self.lumber_tip_zone.set_tooltip(
            lambda _w: (
                f"当前木材: |cff66ff99{int(getattr(self._local_player, 'lumber', 0) or 0):,}|r\n"
                f"用于建造建筑、合成高阶装备与研究科技。"
            ),
            title="|cff66ff99木材|r",
            icon=WAR3_LUMBER_ICON,
            width=240,
            follow_mouse=True,
            refresh_ms=200,
        )

        self.top_bar.add_texture(WAR3_SUPPLY_ICON, x=1528, y=6, w=24, h=24, level=0)
        self.extra_res_text = self.top_bar.add_text("第 1 波", x=1556, y=5, w=144, h=26, font_size=12, align="right", color="#FFFFFF", level=0)
        self.supply_tip_zone = self.top_bar.add_panel(
            x=1520, y=4, w=194, h=28, image="", alpha=0.0, interactive=True, level=0, name="hud_tip_supply"
        )
        self.supply_tip_zone.set_tooltip(
            lambda _w: f"当前状态: {self.extra_res_text.text}\n实时显示当前波次、杀敌与人口上限。",
            title="|cff66ccff战况与人口|r",
            icon=WAR3_SUPPLY_ICON,
            width=240,
            follow_mouse=True,
            refresh_ms=250,
        )

        self.upkeep_text = self.top_bar.add_text(
            "|cff00ff00无维修费用|r", x=1734, y=5, w=180, h=26, font_size=13, align="center", color="#00FF00", level=0
        )
        self.upkeep_tip_zone = self.top_bar.add_panel(
            x=1726, y=4, w=186, h=28, image="", alpha=0.0, interactive=True, level=0, name="hud_tip_upkeep"
        )
        self.upkeep_tip_zone.set_tooltip(
            "当前状态: |cff00ff00无维修费用|r\n黄金采集效率: |cffffcc00100%|r\n（0-50 人口无维修费）",
            title="|cff00ff00维修费用|r",
            width=240,
            follow_mouse=True,
        )

        # 3d. 左上角魔兽原生风格己方多英雄头像栏（最多 6 个 F1~F6 纵向排列，附带外围闪光框与死亡置灰）
        self._hero_bar_units: List[Any] = [None] * 6
        self._hero_bar_forced_glow: Dict[Any, bool] = {}
        self._camera_locked_unit: Any = None
        self.hero_bar_slots: List[Dict[str, Any]] = []
        for h_idx in range(6):
            hp_panel = Panel(
                x=16,
                y=54 + h_idx * 104,
                w=80,
                h=100,
                image="",
                alpha=0.0,
                visible=(h_idx == 0),
                level=0,
                layer=UILayer.HUD,
                name=f"hud_hero_bar_{h_idx}",
            )
            hp_panel.add_click_blocker(x=0, y=0, w=78, h=96, level=0, name=f"hud_block_hero_bar_{h_idx}")
            hb_btn = hp_panel.add_button(
                x=2,
                y=2,
                w=72,
                h=72,
                normal_image=DEFAULT_HERO_ICON,
                hover_scale=1.03,
                level=0,
                name=f"hud_hero_bar_btn_{h_idx}",
            )
            hb_btn.on("down", lambda _b, i=h_idx: self._on_hero_slot_down(i))
            hb_btn.on("up", lambda _b, i=h_idx: self._on_hero_slot_up(i))
            hb_lv = hb_btn.add_text("1", x=44, y=52, w=24, h=18, font_size=12, align="right", color="#FFDD55", level=0)
            # 外围金色闪光框（4 边拼接，支持选中常亮与技能点/受击脉冲闪烁）
            gt = 3.0
            glow_edges = (
                hp_panel.add_texture(WAR3_GOLD_GLOW_TEX, x=0, y=0, w=76, h=gt, visible=False, level=0, name=f"hud_hb_gt_{h_idx}"),
                hp_panel.add_texture(WAR3_GOLD_GLOW_TEX, x=0, y=73, w=76, h=gt, visible=False, level=0, name=f"hud_hb_gb_{h_idx}"),
                hp_panel.add_texture(WAR3_GOLD_GLOW_TEX, x=0, y=0, w=gt, h=76, visible=False, level=0, name=f"hud_hb_gl_{h_idx}"),
                hp_panel.add_texture(WAR3_GOLD_GLOW_TEX, x=73, y=0, w=gt, h=76, visible=False, level=0, name=f"hud_hb_gr_{h_idx}"),
            )
            hb_hp = hp_panel.add_progress(
                x=2, y=76, w=72, h=8, value=100, max_value=100, bar_color="#00EE00", show_text=False, padding=1.0, level=0
            )
            hb_mp = hp_panel.add_progress(
                x=2, y=86, w=72, h=8, value=100, max_value=100, bar_color="#2288FF", show_text=False, padding=1.0, level=0
            )
            self.hero_bar_slots.append(
                {"panel": hp_panel, "btn": hb_btn, "lv": hb_lv, "hp": hb_hp, "mp": hb_mp, "glow": glow_edges}
            )
        self.hero_bar_panel = self.hero_bar_slots[0]["panel"]
        self.hero_bar_btn = self.hero_bar_slots[0]["btn"]
        self.hero_bar_lv = self.hero_bar_slots[0]["lv"]
        self.hero_bar_hp = self.hero_bar_slots[0]["hp"]
        self.hero_bar_mp = self.hero_bar_slots[0]["mp"]

        # 安装纯本地异步瞄准控制器（原生技能指示器 + 热键 + 同步施法钩子）
        self._displayed_skillbook_ver: int = -1
        self.cast_controller = CastController(
            get_active_unit=lambda: self._active_unit or self._hero,
            is_own_unit=self._is_owned_by_local_player,
            get_selected_units=lambda: list(self._selected_units),
            owner_widget=self.skill_panel,
            on_state_change=self._refresh_skill_bar_states,
        )
        self._selection_hold_unit: Any = None
        self._selection_hold_until_ms: float = 0.0
        self.cast_controller.install()
        self.cast_controller._on_loot_selected = self._on_ground_loot_selected
        self.cast_controller._on_restore_selection = self._request_sync_select_unit
        self.cast_controller._on_hold_selection = self.hold_selection_display
        skill_caster.set_cast_hook(self._on_skill_caster_executed)
        self._inv_change_sub = bus.on("inventory:changed", self._on_inventory_changed)

        # 若 32 位魔兽内常驻 mmr_engine.dll (mmr_w3ui) 已激活，彻底清除魔兽原生 UI 与上下黑边，全量切换为 Dear ImGui 主 HUD
        self._imgui_hud: Optional[ImGuiBottomHUDRenderer] = None
        if imgui_overlay.is_loaded:
            self._imgui_hud = ImGuiBottomHUDRenderer(self)
            self._imgui_hud.hide_legacy_dz_frames()
            self._nuke_war3_native_ui()

        # 启动定期刷新（主刷新 100ms + 35ms 选区响应；若 DLL 支持原生 60FPS 单位直读则免去 Python 16ms 高频定时器）
        if refresh_ms > 0:
            self._refresh_timer = timer_loop(max(50, int(refresh_ms)), lambda _t=None: self.refresh())
            self._sel_poll_timer = timer_loop(35, self._tick_fast_selection)
            if imgui_overlay.is_loaded and not imgui_overlay.has_native_unit_reader and self.overhead_bars is not None:
                self._world_bars_timer = timer_loop(16, self._tick_fast_world_bars)

    @property
    def destroyed(self) -> bool:
        return self._destroyed

    @property
    def hero(self) -> Any:
        return self._hero

    # ------------------------------------------------------------------
    # 数据绑定 API
    # ------------------------------------------------------------------
    def bind_hero(
        self,
        unit_obj: Any,
        *,
        model_path: Optional[str] = None,
        portrait_model: Optional[str] = None,
        icon_path: Optional[str] = None,
        player: Optional[Player] = None,
    ) -> "CustomWar3HUD":
        self._hero = unit_obj
        self._local_player = player or getattr(unit_obj, "owner", None) or Player.get(0)
        tid = self._unit_type_id_str(unit_obj)
        if tid and (model_path or portrait_model or icon_path):
            cur_icon, cur_model, cur_portrait = self._get_unit_visual_ext(unit_obj)
            self._unit_visuals[tid] = (
                icon_path or cur_icon,
                model_path or cur_model,
                portrait_model if portrait_model is not None else cur_portrait,
            )
        if (model_path or portrait_model) and getattr(self, "_imgui_hud", None) is None:
            owner_pid = int(getattr(self._local_player, "id", 0) or 0) if self._local_player is not None else 0
            self._apply_portrait_model(
                model_path or DEFAULT_HERO_MODEL,
                type_code=tid,
                owner_pid=owner_pid,
                explicit_portrait=portrait_model,
            )
        if icon_path and getattr(self, "hero_bar_btn", None) is not None:
            self.hero_bar_btn.normal_image = icon_path
            self.hero_bar_btn.set_image(icon_path)
        self.refresh()
        return self

    def register_unit_visual(
        self,
        type_id: str,
        *,
        icon: Optional[str] = None,
        model: Optional[str] = None,
        portrait_model: Optional[str] = None,
        portrait_camera: Optional[tuple[tuple[float, float, float], tuple[float, float, float]]] = None,
    ) -> "CustomWar3HUD":
        """注册自定义单位类型 ID 对应的图标、本体模型、大头像模型与可选摄像机参数（无大头像时自动回退本体模型）"""
        base_icon, base_model = BUILTIN_UNIT_VISUALS.get(type_id, (DEFAULT_UNIT_ICON, DEFAULT_UNIT_MODEL))
        old_icon, old_model, old_portrait = self._unit_visuals.get(type_id, (base_icon, base_model, None))
        self._unit_visuals[str(type_id)] = (
            icon or old_icon,
            model or old_model,
            portrait_model if portrait_model is not None else old_portrait,
        )
        if portrait_camera is not None:
            self._unit_portrait_cameras[str(type_id)] = portrait_camera
        return self

    def _on_build_state_change(self) -> None:
        if self._destroyed:
            return
        if getattr(self, "_imgui_hud", None) is not None:
            self._imgui_hud._last_skills_sig = None
            self._imgui_hud.sync()

    def register_build_menu(self, unit_or_type: Any, options: List[BuildingOption]) -> "CustomWar3HUD":
        """为单位实例或 4 字符物编类型（如 'hpea'）注册纯 ImGui 建造子菜单。"""
        if isinstance(unit_or_type, str):
            self.build_controller.register_for_type(unit_or_type, options)
        else:
            self.build_controller.register_for_unit(unit_or_type, options)
        self._on_build_state_change()
        return self

    def open_build_menu(self) -> bool:
        if hasattr(self, "cast_controller"):
            self.cast_controller.cancel_targeting()
        return self.build_controller.open_menu()

    def close_build_menu(self) -> None:
        self.build_controller.close_menu()

    def set_selected_units(self, units: List[Any]) -> "CustomWar3HUD":
        """手动设置当前选中单位列表（支持单选、多选 2~12 个、空选），并立即刷新底部 HUD"""
        self._selected_units = [u for u in units if u is not None and not getattr(u, "is_destroyed", False)][:12]
        self._manual_selection_override = True
        get_ui_backend().hide_native_command_bar()
        self.refresh()
        return self

    @staticmethod
    def _unit_type_id_str(u: Any) -> str:
        tc = getattr(u, "type_code", None)
        if isinstance(tc, str) and tc:
            return tc
        for attr in ("unit_type_id", "type_id"):
            tid = getattr(u, attr, None)
            if isinstance(tid, str) and tid:
                return tid
            if isinstance(tid, int) and tid > 0:
                try:
                    return tid.to_bytes(4, "big").decode("ascii")
                except Exception:
                    continue
        return ""

    def _get_unit_visual_ext(self, u: Any) -> tuple[str, str, Optional[str]]:
        tid = self._unit_type_id_str(u)
        if tid in self._unit_visuals:
            return self._unit_visuals[tid]
        if tid and tid in self._slk_visual_cache:
            return self._slk_visual_cache[tid]
        # 魔兽运行时优先查通用物编解析器（jass.slk + Storm MPQ war3map.w3u/UnitUI.slk/*UnitFunc.txt + MHSlk_GetStr）
        if tid and len(tid) == 4:
            try:
                from game_ui.unit_visual_resolver import unit_visual_resolver

                slk_art, slk_mdl = unit_visual_resolver.resolve(tid)
                if slk_art or slk_mdl:
                    icon = slk_art or (DEFAULT_HERO_ICON if self._is_hero_unit(u) else DEFAULT_UNIT_ICON)
                    mdl = slk_mdl or (DEFAULT_HERO_MODEL if self._is_hero_unit(u) else DEFAULT_UNIT_MODEL)
                    res = (icon, mdl, None)
                    self._slk_visual_cache[tid] = res
                    return res
            except Exception:
                pass
        if tid in BUILTIN_UNIT_VISUALS:
            icon, mdl = BUILTIN_UNIT_VISUALS[tid]
            return (icon, mdl, None)
        if self._is_hero_unit(u):
            return (DEFAULT_HERO_ICON, DEFAULT_HERO_MODEL, None)
        return (DEFAULT_UNIT_ICON, DEFAULT_UNIT_MODEL, None)

    def _get_unit_visual(self, u: Any) -> tuple[str, str]:
        icon, mdl, _portrait = self._get_unit_visual_ext(u)
        return (icon, mdl)

    @staticmethod
    def _is_hero_unit(u: Any) -> bool:
        if u is None:
            return False
        if getattr(u, "is_hero", None) is True:
            return True
        try:
            from core.m13_hero import Hero

            if isinstance(u, Hero):
                return True
        except Exception:
            pass
        checker = getattr(u, "is_hero_unit", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:
                pass
        return callable(getattr(u, "get_strength", None)) and callable(getattr(u, "get_experience", None))

    def _is_owned_by_local_player(self, u: Any) -> bool:
        if u is None:
            return False
        lp = self._local_player
        if lp is None:
            return True
        owner = getattr(u, "owner", None)
        if owner is None:
            return False
        if owner == lp:
            return True
        return getattr(owner, "id", -1) == getattr(lp, "id", -2)

    @staticmethod
    def _unit_display_name(u: Any) -> str:
        name = (
            getattr(u, "proper_name", None)
            or (u.get_proper_name() if callable(getattr(u, "get_proper_name", None)) else None)
            or getattr(u, "name", None)
        )
        if name:
            return str(name)
        gref = getattr(u, "game_ref", None)
        if gref:
            try:
                from core.m01_platform import cj, in_war3

                if in_war3() and hasattr(cj, "GetUnitName"):
                    uname = cj.GetUnitName(gref)
                    if uname:
                        return str(uname)
            except Exception:
                pass
        tc = CustomWar3HUD._unit_type_id_str(u)
        _fallback_names = {
            "Hpal": "圣骑士",
            "Hamg": "大法师",
            "Hmkg": "山丘之王",
            "Hblm": "血魔法师",
            "hfoo": "步兵",
            "hkni": "骑士",
            "hrif": "火枪手",
            "hpea": "农民",
            "ugho": "食尸鬼",
            "ogru": "兽族步兵",
        }
        return _fallback_names.get(tc, str(u))

    def _tick_fast_world_bars(self, _t: Any = None) -> None:
        """16ms (60Hz) 头顶血条二进制极速刷新（复用已过滤候选列表，丝滑跟手）。"""
        if self._destroyed or self.overhead_bars is None:
            return
        self.overhead_bars.refresh_fast()

    def _tick_fast_selection(self, _t: Any = None) -> None:
        """35ms O(1) 轻量本地选区变动 + 光标阵营状态检测"""
        if self._destroyed:
            return
        if self._imgui_hud is not None:
            self._imgui_hud._sync_cursor_state()
        if self._is_selection_held():
            return
        from core.m01_platform import in_war3, japi

        if not in_war3() or japi is None:
            return
        self._poll_hud_hotkeys()
        raw_handles = self._read_selected_handles_fast()
        if raw_handles != self._last_sel_signature:
            self._last_sel_signature = raw_handles
            self._poll_selected_units(raw_handles)
            self.refresh()

    def _hk_just_pressed(self, vk: int) -> bool:
        try:
            down = bool(get_ui_backend().is_key_down(vk))
        except Exception:
            down = False
        was = self._hk_prev_down.get(vk, False)
        self._hk_prev_down[vk] = down
        return down and not was

    def _poll_hud_hotkeys(self) -> None:
        """本地 HUD 快捷热键（Tab 框选切组 / B 打开建造菜单 / 建造子菜单热键 / ESC 取消施工）。"""
        bc = getattr(self, "build_controller", None)
        cc = getattr(self, "cast_controller", None)
        if bc is not None and bc.is_placing:
            return
        if cc is not None and getattr(cc, "is_targeting", False):
            return
        # Tab (0x09)：多单位框选时循环切换激活子编组领队
        if len(self._selected_units) >= 2 and self._hk_just_pressed(0x09):
            self.cycle_selection_subgroup()
            return
        u = self._active_unit
        if u is None or getattr(u, "is_destroyed", False) or not self._is_owned_by_local_player(u):
            return
        if bc is None:
            return
        # ESC (0x1B)：关闭建造子菜单，或取消当前选中建筑的施工
        if self._hk_just_pressed(0x1B):
            if bc.is_menu_open:
                self.close_build_menu()
            elif bc.get_construction_site(u) is not None:
                bc.request_cancel_construction(u)
            return
        # 建造子菜单打开时：按各建筑配置热键（如 T/F/B）直接进入选址
        if bc.is_menu_open:
            for opt in bc.get_options_for_unit(u):
                hk = (opt.hotkey or "").strip().upper()
                if len(hk) == 1 and "A" <= hk <= "Z" and self._hk_just_pressed(ord(hk)):
                    bc.begin_placement(opt)
                    return
            return
        # B (0x42)：普通态下快速打开建造子菜单
        if bc.get_options_for_unit(u) and self._hk_just_pressed(0x42):
            self.open_build_menu()

    def _read_selected_handles_fast(self) -> tuple[Any, ...]:
        """纯 O(1) 读取当前本地选区原始句柄元组（支持 12 单位框选，零全图遍历）。"""
        from core.m01_platform import cj, japi

        if japi is not None and callable(getattr(japi, "DzGetLocalSelectUnitCount", None)) and callable(
            getattr(japi, "DzGetLocalSelectUnit", None)
        ):
            cnt = min(12, max(0, int(japi.DzGetLocalSelectUnitCount() or 0)))
            if cnt == 0:
                return ()
            first_h = japi.DzGetLocalSelectUnit(0)
            start_idx = 0 if first_h else 1
            out: List[Any] = []
            seen: set[Any] = set()
            for i in range(start_idx, start_idx + cnt):
                h = first_h if (i == 0 and start_idx == 0) else japi.DzGetLocalSelectUnit(i)
                if h and h not in seen:
                    seen.add(h)
                    out.append(h)
            return tuple(out)
        # 无 Dz 多选接口时使用预分配复用的本地 Group 读取完整 12 单位框选（零句柄泄漏）
        if (
            self._sel_group is not None
            and cj is not None
            and callable(getattr(cj, "GroupEnumUnitsSelected", None))
            and callable(getattr(cj, "FirstOfGroup", None))
        ):
            try:
                cj.GroupClear(self._sel_group)
                cj.GroupEnumUnitsSelected(self._sel_group, cj.GetLocalPlayer(), None)
                out_g: List[Any] = []
                while len(out_g) < 12:
                    u_h = cj.FirstOfGroup(self._sel_group)
                    if not u_h:
                        break
                    cj.GroupRemoveUnit(self._sel_group, u_h)
                    out_g.append(u_h)
                if out_g:
                    return tuple(out_g)
            except Exception:
                pass
        lead_h = None
        if japi is not None and callable(getattr(japi, "MHPlayer_GetSelectUnit", None)):
            lead_h = japi.MHPlayer_GetSelectUnit()
        elif japi is not None and callable(getattr(japi, "DzGetSelectedLeaderUnit", None)):
            lead_h = japi.DzGetSelectedLeaderUnit()
        return (lead_h,) if lead_h else ()

    def hold_selection_display(self, unit: Any, duration_ms: float = 280.0) -> None:
        """短暂锁定本地 HUD 选区展示（传 unit=None 立即解除锁定；纯本地防闪烁，零异步）。"""
        if unit is None or getattr(unit, "is_destroyed", False) or float(duration_ms) <= 0.0:
            self._selection_hold_unit = None
            self._selection_hold_until_ms = 0.0
            return
        self._selection_hold_unit = unit
        self._selection_hold_until_ms = time.monotonic() * 1000.0 + float(duration_ms)

    def _is_selection_held(self) -> bool:
        hu = getattr(self, "_selection_hold_unit", None)
        if hu is None or getattr(hu, "is_destroyed", False):
            self._selection_hold_unit = None
            return False
        if time.monotonic() * 1000.0 >= getattr(self, "_selection_hold_until_ms", 0.0):
            self._selection_hold_unit = None
            return False
        return True

    def _poll_selected_units(self, raw_handles: Optional[tuple[Any, ...]] = None) -> List[Any]:
        """O(1) 将本地选区句柄解析为 Unit / War3UnitProxy 列表（零全图单位遍历）。"""
        try:
            if self._is_selection_held():
                hu = self._selection_hold_unit
                self._selected_units = [hu]
                return [hu]

            from core.m01_platform import in_war3, japi

            if not in_war3() or japi is None:
                return list(self._selected_units)

            from core.m03_game_object import resolve_handle_id
            from core.m04_object_manager import ObjectManager

            handles = raw_handles if raw_handles is not None else self._read_selected_handles_fast()
            if not handles:
                self._selected_units = []
                return []
            picked: List[Any] = []
            for h in handles:
                hid = resolve_handle_id(h)
                obj = ObjectManager.get(hid) if hid else None
                if obj is not None and not getattr(obj, "is_destroyed", False) and not getattr(obj, "_in_pool", False):
                    picked.append(obj)
                else:
                    picked.append(War3UnitProxy(h))
            self._selected_units = picked
            return picked
        except Exception:
            return list(self._selected_units)

    def _request_sync_select_unit(self, u: Any) -> None:
        """通过同步通道请求为本地玩家单选指定单位（严格遵循 War3 SelectUnitForPlayerSingle 零异步范式）。"""
        if u is None or getattr(u, "is_destroyed", False):
            return
        from core.m01_platform import in_war3
        from core.m03_game_object import resolve_handle_id

        if not in_war3():
            return
        hid = int(u.get_id() if callable(getattr(u, "get_id", None)) else resolve_handle_id(getattr(u, "game_ref", 0)))
        if hid:
            ui_sync.emit_click(self._select_unit_sync_key, {"u": hid})

    def _request_sync_clear_selection(self) -> None:
        """通过同步通道清空本地玩家当前选中的所有单位（零异步）。"""
        from core.m01_platform import in_war3

        if not in_war3():
            return
        ui_sync.emit_click(self._select_unit_sync_key, {"u": 0, "clear": True})

    def _on_sync_select_unit(self, player: Any, _btn: Optional[Button], data: Any) -> None:
        """同步回调内仅对触发玩家执行 ClearSelection (+ SelectUnit)，彻底杜绝本地直接调选区引发异步。"""
        if self._destroyed or not isinstance(data, dict):
            return
        from core.m01_platform import cj, in_war3
        from core.m03_game_object import resolve_handle_id
        from core.m04_object_manager import ObjectManager

        if not in_war3() or cj is None:
            return
        try:
            p_ref = getattr(player, "game_ref", player)
            is_local = resolve_handle_id(cj.GetLocalPlayer()) == resolve_handle_id(p_ref)
            if data.get("clear") and not int(data.get("u", 0) or 0):
                if is_local:
                    cj.ClearSelection()
                return
            u_hid = int(data.get("u", 0) or 0)
            if not u_hid:
                return
            obj = ObjectManager.get(u_hid)
            gref = getattr(obj, "game_ref", None) if obj is not None and not getattr(obj, "is_destroyed", False) else None
            if not gref:
                return
            if is_local:
                if data.get("remove"):
                    cj.SelectUnit(gref, False)
                else:
                    cj.ClearSelection()
                    cj.SelectUnit(gref, True)
        except Exception:
            pass

    def _on_multi_select_card_click(self, idx: int) -> None:
        """点击多选网格中的第 idx 张单位卡片 -> 通过同步选区通道切换为单选该单位"""
        if not (0 <= idx < len(self._selected_units)):
            return
        u = self._selected_units[idx]
        if u is None or getattr(u, "is_destroyed", False):
            return
        self._active_sel_idx = 0
        self._request_sync_select_unit(u)
        self._last_sel_signature = (getattr(u, "game_ref", id(u)),)
        self.set_selected_units([u])

    def _on_multi_select_card_remove(self, idx: int) -> None:
        """右键点击多选网格中的第 idx 张单位卡片 -> 将其移出当前框选编组。"""
        if not (0 <= idx < len(self._selected_units)):
            return
        u = self._selected_units[idx]
        remaining = [x for i, x in enumerate(self._selected_units) if i != idx and x is not None and not getattr(x, "is_destroyed", False)]
        if u is not None and not getattr(u, "is_destroyed", False):
            from core.m01_platform import in_war3
            from core.m03_game_object import resolve_handle_id

            if in_war3():
                hid = int(u.get_id() if callable(getattr(u, "get_id", None)) else resolve_handle_id(getattr(u, "game_ref", 0)))
                if hid:
                    ui_sync.emit_click(self._select_unit_sync_key, {"u": hid, "remove": True})
        self._active_sel_idx = 0
        self.set_selected_units(remaining)

    def cycle_selection_subgroup(self) -> Optional[Any]:
        """魔兽原生 Tab 切组：在当前框选的 2~12 个单位中循环切换激活领队（优先切换不同单位类型，同类型则轮换下一只）。"""
        sel = [x for x in self._selected_units if x is not None and not getattr(x, "is_destroyed", False)][:12]
        if len(sel) < 2:
            return self._active_unit
        cur = self._active_unit
        cur_idx = 0
        if cur is not None:
            cur_k = self._unit_key(cur)
            for i, su in enumerate(sel):
                if self._unit_key(su) == cur_k:
                    cur_idx = i
                    break
        cur_tc = self._unit_type_id_str(sel[cur_idx])
        # 优先跳到下一个不同单位类型的首位（经典魔兽 Tab 子编组体验）
        next_idx = -1
        for step in range(1, len(sel)):
            cand = (cur_idx + step) % len(sel)
            if self._unit_type_id_str(sel[cand]) != cur_tc:
                next_idx = cand
                break
        if next_idx < 0:
            next_idx = (cur_idx + 1) % len(sel)
        self._active_sel_idx = next_idx
        self._active_unit = sel[next_idx]
        if hasattr(self, "build_controller"):
            self.build_controller.close_menu()
        self.refresh()
        return self._active_unit

    # ------------------------------------------------------------------
    # 定时刷新（资源 / 64 位血蓝 / 战斗属性 / Buff 栏 / 局内时间）
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        if self._destroyed:
            return
        _prof_t0 = time.perf_counter() if profiler.enabled else 0.0
        try:
            self._refresh_body()
        finally:
            if _prof_t0:
                profiler.record("hud.refresh", (time.perf_counter() - _prof_t0) * 1000.0)

    def _refresh_body(self) -> None:
        # 0. Dear ImGui 纯净快路径：彻底跳过全部旧 DzFrame 刷新与 .show()（0 旧界面回弹、0 多余 JAPI 开销）
        if self._imgui_hud is not None:
            if self.overhead_bars is not None:
                self.overhead_bars.refresh(self._local_player)
            from core.m01_platform import in_war3

            if in_war3():
                selected = self._poll_selected_units()
            elif self._manual_selection_override:
                selected = [x for x in self._selected_units if x is not None and not getattr(x, "is_destroyed", False)][:12]
                self._selected_units = selected
            elif self._hero is not None and not getattr(self._hero, "is_destroyed", False):
                selected = [self._hero]
                self._selected_units = selected
            else:
                selected = []
                self._selected_units = []

            gloot = self._selected_ground_loot
            if gloot is not None and getattr(gloot, "is_destroyed", False):
                self._selected_ground_loot = None
                gloot = None

            if gloot is None:
                if not selected:
                    self._active_unit = None
                    self._active_sel_idx = 0
                else:
                    # 保留 Tab 切组选中的领队（只要仍在当前框选列表中）
                    cur_active = self._active_unit
                    chosen = None
                    if cur_active is not None:
                        cur_k = self._unit_key(cur_active)
                        for si, su in enumerate(selected):
                            if self._unit_key(su) == cur_k:
                                chosen = su
                                self._active_sel_idx = si
                                break
                    if chosen is None:
                        self._active_sel_idx = 0
                        chosen = selected[0]
                    self._active_unit = chosen
                    if self._is_owned_by_local_player(chosen):
                        self._sync_action_bars_for_unit(chosen)
                    else:
                        self._sync_items_only_for_unit(chosen)
            self._imgui_hud.sync()
            return

        # 1. 局内时钟、单位头顶血条与自研小地图雷达点（War3 实机雷达点 5Hz 降频，镜头视口框仍保持 10Hz 丝滑刷新）
        sec = int(logic_clock_ms() // 1000)
        self.clock_text.set_text(f"{sec // 60:02d}:{sec % 60:02d}")
        if self.overhead_bars is not None:
            self.overhead_bars.refresh(self._local_player)
        from core.m01_platform import in_war3 as _in_w3_mm

        mm_tick = getattr(self, "_mm_blip_tick", 0)
        self._mm_blip_tick = mm_tick + 1
        if (not _in_w3_mm()) or (mm_tick % 2 == 0):
            _mm_t0 = time.perf_counter() if profiler.enabled else 0.0
            try:
                self._refresh_minimap_blips()
            finally:
                if _mm_t0:
                    profiler.record("hud.minimap_blips", (time.perf_counter() - _mm_t0) * 1000.0)
        else:
            self._refresh_minimap_camera_box()

        # 2. 玩家资源
        p = self._local_player
        if p is not None:
            try:
                self.gold_text.set_text(f"|cffffcc00{format_big_number(p.gold)}|r")
                self.lumber_text.set_text(f"|cff66ff99{format_big_number(p.lumber)}|r")
            except Exception:
                pass

        # 3. 始终刷新左上角全部己方英雄头像栏（F1~F6，自动发现本地玩家全部英雄）
        hero_u = self._hero
        own_heroes: List[Any] = []
        if hero_u is not None and not getattr(hero_u, "is_destroyed", False) and self._is_owned_by_local_player(hero_u):
            own_heroes.append(hero_u)
        try:
            from core.m04_object_manager import ObjectManager
            from core.m13_hero import Hero

            for h_obj in ObjectManager.all_of(Hero):
                if h_obj is hero_u or h_obj.is_destroyed or getattr(h_obj, "_in_pool", False):
                    continue
                if self._is_owned_by_local_player(h_obj):
                    own_heroes.append(h_obj)
                    if len(own_heroes) >= len(self.hero_bar_slots):
                        break
        except Exception:
            pass

        sel_keys = {self._unit_key(su) for su in self._selected_units if su is not None}
        pulse_phase = abs(((int(logic_clock_ms()) % 1000) / 500.0) - 1.0)  # 0.0 -> 1.0 -> 0.0 呼吸波形
        pulse_alpha = 0.35 + 0.65 * pulse_phase

        for h_idx, slot in enumerate(self.hero_bar_slots):
            if h_idx < len(own_heroes):
                hu = own_heroes[h_idx]
                self._hero_bar_units[h_idx] = hu
                slot["panel"].show()
                h_alive = bool(hu.is_alive()) if callable(getattr(hu, "is_alive", None)) else True
                base_icon, _h_model = self._get_unit_visual(hu)
                disp_icon = base_icon if h_alive else to_disabled_icon(base_icon)
                hb_btn = slot["btn"]
                if hb_btn.normal_image != disp_icon:
                    hb_btn.normal_image = disp_icon
                    hb_btn.set_image(disp_icon)
                hb_btn.set_alpha(1.0 if h_alive else 0.72)
                h_name = self._unit_display_name(hu)
                slot["hp"].set_value(hu.life if h_alive else 0.0, max(1.0, hu.max_life))
                slot["mp"].set_value(hu.mana if h_alive else 0.0, max(1.0, hu.max_mana))
                if callable(getattr(hu, "get_level", None)):
                    h_lv = int(hu.get_level() or 1)
                else:
                    h_lv_raw = getattr(hu, "level", 1)
                    h_lv = int(h_lv_raw() if callable(h_lv_raw) else (h_lv_raw or 1))
                slot["lv"].set_text(str(h_lv))

                # 外围金色闪光框：阵亡隐藏；有未分配技能点或手动告警时呼吸脉冲闪烁；选中时常亮高亮
                h_key = self._unit_key(hu)
                sp_cnt = self._hero_unspent_skill_points(hu) if h_alive else 0
                is_pulsing = h_alive and (sp_cnt > 0 or bool(self._hero_bar_forced_glow.get(h_key)))
                is_selected_h = h_alive and (h_key in sel_keys)
                for edge in slot["glow"]:
                    if is_pulsing:
                        edge.set_alpha(pulse_alpha)
                        edge.show()
                    elif is_selected_h:
                        edge.set_alpha(0.92)
                        edge.show()
                    else:
                        edge.hide()

                h_alive_str = "存活" if h_alive else "|cffff4444阵亡|r"
                sp_line = f"\n|cffffcc00可分配技能点: {sp_cnt}|r" if sp_cnt > 0 else ""
                hb_btn.set_tooltip(
                    f"等级: {h_lv} | 状态: {h_alive_str}{sp_line}\n"
                    f"生命: {format_big_number(hu.life)} / {format_big_number(max(1.0, hu.max_life))}\n"
                    f"法力: {format_big_number(hu.mana)} / {format_big_number(max(1.0, hu.max_mana))}\n"
                    f"|cff88ff88按住锁定跟随英雄镜头|r",
                    title=f"|cffffcc00{h_name}|r (F{h_idx + 1})",
                    icon=disp_icon,
                    width=280,
                    follow_mouse=True,
                )
            else:
                self._hero_bar_units[h_idx] = None
                slot["panel"].hide()

        # 4. 获取当前选中单位列表（魔兽内实时枚举，离线支持 set_selected_units 或默认绑定英雄）
        from core.m01_platform import in_war3

        if in_war3():
            selected = self._poll_selected_units()
        elif self._manual_selection_override:
            selected = [x for x in self._selected_units if x is not None and not getattr(x, "is_destroyed", False)][:12]
            self._selected_units = selected
        elif hero_u is not None and not getattr(hero_u, "is_destroyed", False):
            selected = [hero_u]
            self._selected_units = selected
        else:
            selected = []
            self._selected_units = []

        # 4a-0. 若当前左键选中了地面掉落物：底部 HUD 直接切换展示该物品信息（魔兽原生选中地上物品体验）
        gloot = self._selected_ground_loot
        if gloot is not None:
            if getattr(gloot, "is_destroyed", False):
                self._selected_ground_loot = None
                self.loot_hud_panel.hide()
            else:
                self._render_selected_ground_loot_hud(gloot)
                return

        # 4a. 未选中任何单位：清空底部头像、信息卡、多选网格与操作栏
        if not selected:
            self._active_unit = None
            self._set_portrait_visible(False)
            self.hp_bar.hide()
            self.mp_bar.hide()
            self.multi_select_panel.hide()
            self._set_single_info_visible(False)
            self._set_inventory_visible(False)
            self.skill_panel.hide()
            if self._imgui_hud is not None:
                self._imgui_hud.sync()
            return

        # 4b. 框选 2~12 个单位：底部中央切换为魔兽 2×6 单位卡片网格，左侧头像显示领队单位
        if len(selected) >= 2:
            lead = selected[0]
            self._active_unit = lead
            self._sync_portrait_model(lead)
            self._set_portrait_visible(True)
            self.hp_bar.show()
            self.hp_bar.set_value(lead.life, max(1.0, lead.max_life))
            if getattr(lead, "max_mana", 0.0) > 0.0:
                self.mp_bar.show()
                self.mp_bar.set_value(lead.mana, max(1.0, lead.max_mana))
            else:
                self.mp_bar.hide()
            self._set_single_info_visible(False)
            self.multi_select_panel.show()
            for idx in range(12):
                card = self.multi_select_cards[idx]
                if idx < len(selected):
                    su = selected[idx]
                    s_icon, _s_model = self._get_unit_visual(su)
                    c_btn = self.multi_select_btns[idx]
                    if c_btn.normal_image != s_icon:
                        c_btn.normal_image = s_icon
                        c_btn.set_image(s_icon)
                    s_name = self._unit_display_name(su)
                    c_hp = self.multi_select_hp_bars[idx]
                    c_mp = self.multi_select_mp_bars[idx]
                    c_hp.set_value(su.life, max(1.0, su.max_life))
                    if getattr(su, "max_mana", 0.0) > 0.0:
                        c_mp.show()
                        c_mp.set_value(su.mana, max(1.0, su.max_mana))
                    else:
                        c_mp.hide()
                    c_btn.set_tooltip(
                        f"生命: {format_big_number(su.life)} / {format_big_number(max(1.0, su.max_life))}\n"
                        f"|cff88ff88左键点击切换为单选该单位|r",
                        title=f"|cffffcc00{s_name}|r",
                        icon=s_icon,
                        width=240,
                        follow_mouse=True,
                    )
                    card.show()
                else:
                    card.hide()
            own_lead = self._is_owned_by_local_player(lead)
            has_items = self._unit_has_inventory(lead)
            if own_lead:
                self._sync_action_bars_for_unit(lead)
                self._refresh_skill_bar_states()
                for idx_i, ib in enumerate(self.item_buttons):
                    ib.set_enabled(True)
                    self.item_readonly_overlays[idx_i].hide()
                self._set_inventory_visible(has_items)
                self.skill_panel.show()
            else:
                if hasattr(self, "cast_controller") and self.cast_controller.is_targeting:
                    self.cast_controller.cancel_targeting()
                self._sync_items_only_for_unit(lead)
                for idx_i, ib in enumerate(self.item_buttons):
                    ib.set_enabled(False)
                    if self._items[idx_i] is not None:
                        self.item_readonly_overlays[idx_i].show()
                    else:
                        self.item_readonly_overlays[idx_i].hide()
                self._set_inventory_visible(has_items)
                self.skill_panel.hide()
            return

        # 4c. 单选 1 个单位：切换 3D 头像、属性卡、英雄/普通单位区分、敌我操作栏区分
        u = selected[0]
        self._active_unit = u
        is_hero = self._is_hero_unit(u)
        is_own = self._is_owned_by_local_player(u)
        self.loot_hud_panel.hide()
        self.multi_select_panel.hide()
        self._sync_portrait_model(u)
        self._set_portrait_visible(True)
        self.hp_bar.show()
        self.hp_bar.set_value(u.life, max(1.0, u.max_life))
        if getattr(u, "max_mana", 0.0) > 0.0:
            self.mp_bar.show()
            self.mp_bar.set_value(u.mana, max(1.0, u.max_mana))
        else:
            self.mp_bar.hide()
        self._set_single_info_visible(True, is_hero=is_hero)
        has_items = self._unit_has_inventory(u)
        if is_own:
            self._sync_action_bars_for_unit(u)
            self._refresh_skill_bar_states()
            for idx_i, ib in enumerate(self.item_buttons):
                ib.set_enabled(True)
                self.item_readonly_overlays[idx_i].hide()
            self._set_inventory_visible(has_items)
            self.skill_panel.show()
        else:
            if hasattr(self, "cast_controller") and self.cast_controller.is_targeting:
                self.cast_controller.cancel_targeting()
            self._sync_items_only_for_unit(u)
            for idx_i, ib in enumerate(self.item_buttons):
                ib.set_enabled(False)
                if self._items[idx_i] is not None:
                    self.item_readonly_overlays[idx_i].show()
                else:
                    self.item_readonly_overlays[idx_i].hide()
            self._set_inventory_visible(has_items)
            self.skill_panel.hide()

        name = self._unit_display_name(u)
        self.hero_name_text.set_text(name)

        # 等级与经验条（仅英雄显示）
        if is_hero:
            if callable(getattr(u, "get_level", None)):
                lv = int(u.get_level() or 1)
            else:
                lv_raw = getattr(u, "level", 1)
                lv = int(lv_raw() if callable(lv_raw) else (lv_raw or 1))
            self._exp_bar_label = f"等级 {lv}"
            exp_cur = float(u.get_experience() if callable(getattr(u, "get_experience", None)) else (getattr(u, "exp", 0) or 0))
            exp_max = float(u.get_max_exp(lv) if callable(getattr(u, "get_max_exp", None)) else 0)
            if exp_max <= 0.0:
                exp_max = max(200.0, float(lv) * 200.0)
            self.exp_bar.set_value(exp_cur % exp_max if exp_cur >= exp_max else exp_cur, exp_max)
        alive_str = "存活" if (u.is_alive() if callable(getattr(u, "is_alive", None)) else True) else "|cffff4444阵亡|r"
        self.hero_sub_text.set_text("状态:" if alive_str == "存活" else "|cffff4444阵亡|r")

        # 战斗属性与三围（1:1 魔兽原版信息卡文字格式）
        atk = self._safe_attr(u, "攻击", 0.0)
        armor = self._safe_attr(u, "护甲", 0.0)
        self.attr_lines.set_text(
            f"|cffffcc00攻击力:|r\n"
            f"  {format_big_number(atk)}"
        )
        self.armor_lines.set_text(
            f"|cffffcc00护甲:|r\n"
            f"  {armor:.1f}"
        )
        if is_hero:
            base_str = float(u.get_strength(True) if callable(getattr(u, "get_strength", None)) else 0)
            base_agi = float(u.get_agility(True) if callable(getattr(u, "get_agility", None)) else 0)
            base_int = float(u.get_intelligence(True) if callable(getattr(u, "get_intelligence", None)) else 0)
            str_v = self._safe_attr(u, "力量", base_str) or base_str
            agi_v = self._safe_attr(u, "敏捷", base_agi) or base_agi
            int_v = self._safe_attr(u, "智力", base_int) or base_int
            if int_v >= str_v and int_v >= agi_v:
                attr_tex = WAR3_INFOCARD_ATTR_INT
            elif agi_v >= str_v and agi_v >= int_v:
                attr_tex = WAR3_INFOCARD_ATTR_AGI
            else:
                attr_tex = WAR3_INFOCARD_ATTR
            if getattr(self.attr_icon, "image", None) != attr_tex:
                self.attr_icon.set_image(attr_tex)
            self.hero_stats_text.set_text(
                f"|cffffcc00力量:|r\n"
                f"  {format_big_number(str_v)}\n"
                f"|cffffcc00敏捷度:|r\n"
                f"  {format_big_number(agi_v)}\n"
                f"|cffffcc00智力:|r\n"
                f"  {format_big_number(int_v)}"
            )

        # 动态 Buff 栏（严格只读，绝不在本地 HUD 刷新时懒创建同步 BuffManager）
        buffs: List[Any] = []
        try:
            bm = getattr(u, "_buff_manager", None)
            if bm is not None and callable(getattr(bm, "all", None)):
                buffs = list(bm.all())
        except Exception:
            buffs = []

        for i in range(8):
            btn = self.buff_slots[i]
            st_lbl = self.buff_stack_labels[i]
            if i < len(buffs):
                bf = buffs[i]
                spec = bf.spec
                btn.show()
                stacks = getattr(bf, "stacks", 1)
                st_lbl.set_text(str(stacks) if stacks > 1 else "")
                rem_s = max(0.0, getattr(bf, "remaining_ms", 0) / 1000.0)
                btn.set_tooltip(
                    f"层数: {stacks} | 剩余: {rem_s:.1f} 秒",
                    title=str(getattr(spec, "name", getattr(spec, "buff_id", "Buff"))),
                    width=260,
                    follow_mouse=True,
                )
            else:
                btn.hide()

        self._refresh_skill_bar_states()
        if self._imgui_hud is not None:
            self._imgui_hud.sync()

    @staticmethod
    def _safe_attr(u: Any, name: str, default: float = 0.0) -> float:
        getter = getattr(u, "get_readonly", None) or getattr(u, "get", None)
        if callable(getter):
            try:
                return float(getter(name))
            except Exception:
                pass
        return default

    # ------------------------------------------------------------------
    # 彻底销毁（零句柄/计时器泄漏）
    # ------------------------------------------------------------------
    def _on_ground_loot_selected(self, loot: Any) -> None:
        """左键选中/取消选中地面掉落物时：选中物品先同步清空英雄及所有单位选区，再切换底部 HUD。"""
        if self._destroyed:
            return
        self._selected_ground_loot = loot
        if loot is None or getattr(loot, "is_destroyed", False):
            self._selected_ground_loot = None
            lp = getattr(self, "loot_hud_panel", None)
            if lp is not None and not getattr(lp, "destroyed", True):
                lp.hide()
            self.refresh()
        else:
            self._selected_units = []
            self._active_unit = None
            self._last_sel_signature = ()
            self._request_sync_clear_selection()
            self._render_selected_ground_loot_hud(loot)

    def _render_selected_ground_loot_hud(self, loot: Any) -> None:
        from combat.c10_inventory import ItemCategory
        from combat.c11_loot import RARITY_VISUALS

        self.multi_select_panel.hide()
        self._set_portrait_visible(False)
        self.hp_bar.hide()
        self.mp_bar.hide()
        self._set_single_info_visible(False, is_hero=False)
        self._set_inventory_visible(False)
        self.skill_panel.hide()

        spec = loot.stack.spec
        vis = RARITY_VISUALS.get(max(1, min(5, int(loot.rarity))), RARITY_VISUALS[1])
        r, g, b, _ = vis.color_rgba
        qty = f" x{loot.stack.count}" if loot.stack.count > 1 else ""
        self._loot_hud_title.set_text(f"|cff{r:02x}{g:02x}{b:02x}[{vis.label}] {loot.stack.name}{qty}|r")
        self._loot_hud_icon.set_image(spec.icon or r"ReplaceableTextures\CommandButtons\BTNChestOfGold.blp")

        cat_map = {
            ItemCategory.EQUIPMENT: "装备",
            ItemCategory.CONSUMABLE: "消耗品",
            ItemCategory.MATERIAL: "材料",
            ItemCategory.QUEST: "任务物品",
        }
        slot_map = {
            "weapon": "武器",
            "armor": "护甲",
            "helm": "头盔",
            "boots": "靴子",
            "ring": "戒指",
            "amulet": "项链",
            "accessory": "饰品",
        }
        cat_txt = cat_map.get(spec.category, "物品")
        if spec.category == ItemCategory.EQUIPMENT and spec.equip_slot:
            cat_txt = f"{cat_txt} · {slot_map.get(spec.equip_slot, spec.equip_slot)}"
        self._loot_hud_cat.set_text(cat_txt)

        if spec.attrs:
            parts = []
            for k, v in spec.attrs.items():
                if k.endswith("%") or ("率" in k and abs(v) <= 1.0):
                    val_str = f"+{v * 100:.0f}%" if ("率" in k and abs(v) <= 1.0 and not k.endswith("%")) else f"+{v:g}%"
                else:
                    val_str = f"+{v:g}"
                parts.append(f"{k} {val_str}")
            self._loot_hud_attrs.set_text("  ".join(parts))
        else:
            self._loot_hud_attrs.set_text("")

        desc = loot.stack.get_description(self._active_unit or self._hero)
        footer = "|cff999999右键走过去拾取 · 点单位/空地/ESC 返回|r"
        self._loot_hud_desc.set_text(f"{desc}\n{footer}" if desc else footer)
        self.loot_hud_panel.show()

    def _unit_has_inventory(self, u: Any) -> bool:
        """判断单位是否拥有物品栏（纯 Python Inventory、英雄或手动配置静态物品）。"""
        if u is None:
            return False
        from combat.c10_inventory import Inventory

        if Inventory.has_inventory(u):
            return True
        return self._is_hero_unit(u) or self._unit_key(u) in self._unit_items

    def _nuke_war3_native_ui(self) -> None:
        """消除魔兽原生上下黑边，仅保留定位到暗金头像框内的原生 3D 动态大头像。"""
        try:
            from core.m01_platform import japi, log_info

            if japi is None:
                return
            log_info("[HUD] 开始执行 _nuke_war3_native_ui")
            if callable(getattr(japi, "DzFrameEditBlackBorders", None)):
                japi.DzFrameEditBlackBorders(0.0, 0.0)
            if callable(getattr(japi, "DzFrameHideInterface", None)):
                japi.DzFrameHideInterface()
            get_ui_backend().hide_native_command_bar()
            if callable(getattr(japi, "DzFrameGetPortrait", None)) and callable(getattr(japi, "DzFrameShow", None)):
                try:
                    pfid = int(japi.DzFrameGetPortrait() or 0)
                    if pfid:
                        self._native_portrait_fid = pfid
                        self._use_native_portrait = False
                        japi.DzFrameShow(pfid, False)
                except Exception:
                    pass
            log_info("[HUD] ImGui 纯净主界面初始化完成（魔兽原生界面已彻底隐藏）")
        except Exception:
            pass

    def _set_inventory_visible(self, has_inventory: bool) -> None:
        """有物品栏显示 6 个透明格子，无物品栏用魔兽原生一整张遮盖图盖住该区域。"""
        if getattr(self, "_imgui_hud", None) is not None:
            return
        if has_inventory:
            self.item_cover.hide()
            self.item_panel.show()
        else:
            self.item_panel.hide()
            self.item_cover.show()

    def _on_inventory_changed(self, unit: Any, _inv: Any = None) -> None:
        """背包/装备变更时零延迟刷新当前选中单位的 6 格物品栏。"""
        if self._destroyed or unit is None:
            return
        active = self._active_unit or self._hero
        if active is None or self._unit_key(unit) != self._unit_key(active):
            return
        if self._is_owned_by_local_player(active):
            self._sync_action_bars_for_unit(active)
        else:
            self._sync_items_only_for_unit(active)
        if getattr(self, "_imgui_hud", None) is not None:
            self._imgui_hud.sync()
        else:
            self.item_panel.show()

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        if self._camera_locked_hero and getattr(self, "hero_bar_btn", None) is not None:
            self._on_hero_bar_up(self.hero_bar_btn)
        if self._minimap_dragging and getattr(self, "minimap_canvas", None) is not None:
            self._on_minimap_up(self.minimap_canvas)
        ui_sync.off(self._mm_rclick_sync_key, self._on_sync_minimap_right_click)
        ui_sync.off(self._mm_ping_sync_key, self._on_sync_minimap_signal)
        ui_sync.off(self._select_unit_sync_key, self._on_sync_select_unit)
        if self._mm_ping_timer is not None:
            self._mm_ping_timer.remove()
            self._mm_ping_timer = None
        if self._mm_signal_timer is not None:
            self._mm_signal_timer.remove()
            self._mm_signal_timer = None
        if getattr(self, "_inv_change_sub", None) is not None:
            try:
                self._inv_change_sub.remove()
            except Exception:
                pass
            self._inv_change_sub = None
        if self._refresh_timer is not None:
            self._refresh_timer.remove()
            self._refresh_timer = None
        if self._sel_poll_timer is not None:
            self._sel_poll_timer.remove()
            self._sel_poll_timer = None
        if self._world_bars_timer is not None:
            self._world_bars_timer.remove()
            self._world_bars_timer = None
        if getattr(self, "_imgui_hud", None) is not None:
            self._imgui_hud.destroy()
            self._imgui_hud = None
        if getattr(self, "overhead_bars", None) is not None:
            self.overhead_bars.destroy()
            self.overhead_bars = None
        if getattr(self, "_sel_group", None) is not None:
            try:
                from core.m01_platform import cj as _cj_d, in_war3 as _in_w3_d

                if _in_w3_d() and _cj_d is not None and callable(getattr(_cj_d, "DestroyGroup", None)):
                    _cj_d.DestroyGroup(self._sel_group)
            except Exception:
                pass
            self._sel_group = None
        if getattr(self, "build_controller", None) is not None:
            self.build_controller.destroy()
        if getattr(self, "cast_controller", None) is not None:
            self.cast_controller.destroy()
        skill_caster.set_cast_hook(None)
        if self._native_arch_mask_fid:
            try:
                from core.m01_platform import japi

                if japi is not None and callable(getattr(japi, "DzDestroyFrame", None)):
                    japi.DzDestroyFrame(int(self._native_arch_mask_fid))
            except Exception:
                pass
            self._native_arch_mask_fid = 0
        for root in (
            getattr(self, "console_black_bg", None),
            getattr(self, "top_bar", None),
            *(slot["panel"] for slot in getattr(self, "hero_bar_slots", ())),
            getattr(self, "console_root", None),
            getattr(self, "minimap_box", None),
            getattr(self, "portrait_bg", None),
            getattr(self, "portrait_model", None),
            getattr(self, "hero_panel", None),
            getattr(self, "item_panel", None),
            getattr(self, "skill_panel", None),
        ):
            if root is not None and not getattr(root, "destroyed", True):
                root.destroy()
