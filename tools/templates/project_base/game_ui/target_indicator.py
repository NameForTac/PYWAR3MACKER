# -*- coding: utf-8 -*-
"""
game_ui/target_indicator.py — 纯 Python 自研施法与指令指示器（指针状态 + 原生绿圈贴图 + 单位模型高亮）

设计原则（100% 零异步、零物编占位技能）：
1. **鼠标指针状态**：
   - 在 `UILayer.OVERLAY` 绘制居中跟随鼠标的 2D 准星（按模式自动切换青绿 / 攻击红 / 友军绿），
     激活时隐藏原生指针 `MHUI_GetCursorFrame()`，关闭时立即恢复；
2. **地面 AOE 范围贴图**：
   - 初始化时全客户端同步预创建 4 档魔兽原生 `SpellAreaOfEffect.blp` 地面贴图（`imageType=2`），
     严格使用 `originX=0, originY=0` + `SetImagePosition(img, mx - r, my - r, 0)` + `SetImageAboveWater`，
     彻底消除 War3 1.27a `origin` 偏移导致的地图边缘卡住/裁切问题；
3. **圈内 / 指向单位模型高亮变色**：
   - 仅在本地异步层调用 `cj.SetUnitVertexColor(gref, r, g, b, 255)`（纯渲染属性，不建句柄、不耗随机源，零异步）；
   - AOE 模式下通过纯只读 `query_units_in_circle_readonly(mx, my, radius)` 扫描（绝不污染全局同步 `spatial_grid`），单位/攻击模式下检测指针下方合法单位：
     敌方单位高亮亮红、友方单位高亮亮绿；离开范围或取消瞄准时立刻恢复 `(255, 255, 255, 255)`。
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Set

from combat.c05_group import query_units_in_circle_readonly
from core.m01_platform import cj, in_war3, japi
from core.m03_game_object import resolve_handle_id
from core.m04_object_manager import ObjectManager
from core.m10_player import Player
from ui.u04_widget import UILayer
from ui.u05_panel import Texture
from ui.u14_imgui_bridge import imgui_overlay

_AOE_TEX = r"ReplaceableTextures\Selection\SpellAreaOfEffect.blp"
_AOE_PRESET_RADII = (200, 260, 300, 360)
# 纯 DzUI 魔兽风格十字准星贴图（绝不改写原生光标帧动画，避免状态机锁死；退出即 hide() 100% 恢复）
_CURSOR_STATE_TEX: Dict[str, str] = {
    "ally": r"ui\_py_cursor_ally.tga",
    "enemy": r"ui\_py_cursor_enemy.tga",
    "neutral": r"ui\_py_cursor_neutral.tga",
}


class TargetIndicator:
    """纯 Python 模拟的 3 合 1 施法/指令指示器（准星指针 + 原生 AOE 绿圈 + 单位模型变色）。"""

    def __init__(self) -> None:
        self._inited: bool = False
        self._active: bool = False
        self._mode: str = "point"  # "aoe" | "point" | "unit" | "attack" | "move"
        self._radius: float = 0.0
        self._caster: Any = None
        self._target_filter: Any = "enemy"
        self._aoe_images: Dict[int, Any] = {}
        self._active_img: Any = None
        self._active_img_r: float = 0.0
        self._cursor_tex: Optional[Texture] = None
        self._cursor_state: str = "normal"
        self._on_ui_suspended: bool = False
        self._highlighted: Dict[int, Any] = {}  # hid -> (unit_obj, game_ref)

    @property
    def active(self) -> bool:
        return self._active

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def highlighted_ids(self) -> Set[int]:
        return set(self._highlighted.keys())

    def init(self) -> None:
        """全客户端同步初始化：预创建 4 档魔兽原生 3D 贴地 AOE 贴花与纯 DzUI 十字准星（零异步）。"""
        if self._inited:
            return
        self._inited = True
        self._init_cursor_widget()
        self._init_aoe_images()

    def _init_aoe_images(self) -> None:
        if self._aoe_images or not in_war3() or cj is None or not hasattr(cj, "CreateImage"):
            return
        for r in _AOE_PRESET_RADII:
            try:
                diam = float(r) * 2.0
                # 严格 originX=0, originY=0，配合 SetImagePosition(img, wx - r, wy - r, 0) 贴合 3D 地形/悬崖起伏且杜绝边缘裁切
                img = cj.CreateImage(_AOE_TEX, diam, diam, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 2)
                if img:
                    cj.SetImageConstantHeight(img, False, 0.0)
                    if hasattr(cj, "SetImageAboveWater"):
                        cj.SetImageAboveWater(img, True, True)
                    cj.SetImageColor(img, 90, 255, 90, 235)
                    cj.SetImageRenderAlways(img, False)
                    self._aoe_images[r] = img
            except Exception:
                pass

    def _show_aoe_image(self, wx: float, wy: float) -> None:
        if not self._aoe_images or not in_war3() or cj is None:
            return
        target_r = self._radius if self._radius > 10.0 else 260.0
        best_r = min(self._aoe_images.keys(), key=lambda k: abs(float(k) - target_r))
        img = self._aoe_images.get(best_r)
        if not img:
            return
        if self._active_img is not None and self._active_img is not img:
            try:
                cj.SetImageRenderAlways(self._active_img, False)
            except Exception:
                pass
        self._active_img = img
        self._active_img_r = float(best_r)
        try:
            cj.SetImagePosition(img, float(wx) - self._active_img_r, float(wy) - self._active_img_r, 0.0)
            cj.SetImageRenderAlways(img, True)
        except Exception:
            pass

    def _hide_aoe_image(self) -> None:
        if self._active_img is not None and in_war3() and cj is not None:
            try:
                cj.SetImageRenderAlways(self._active_img, False)
            except Exception:
                pass
        self._active_img = None
        self._active_img_r = 0.0

    def _init_cursor_widget(self) -> None:
        if imgui_overlay.is_loaded:
            return
        if self._cursor_tex is not None and not self._cursor_tex.destroyed:
            return
        tex = Texture(
            x=0,
            y=0,
            w=38,
            h=38,
            image=_CURSOR_STATE_TEX["ally"],
            alpha=1.0,
            visible=False,
            level=99,
            layer=UILayer.OVERLAY,
            name="py_target_cursor_tex",
        )
        tex.interactive = False
        tex.block_pointer = False
        self._cursor_tex = tex
        tex.follow_mouse(True, center=True, offset_x=0.0, offset_y=0.0, clamp_screen=False)

    def _set_cursor_state(self, state: str, *, force: bool = False) -> None:
        """切换准星状态：32 位实机激活常驻 mmr_engine.dll (mmr_w3ui) 时由原生 60FPS 光标接管（杜绝双准星重叠），离线/降级走 DzUI。"""
        if imgui_overlay.is_loaded:
            if self._cursor_tex is not None and not self._cursor_tex.destroyed:
                self._cursor_tex.hide()
            if not force and state == self._cursor_state:
                return
            self._cursor_state = state
            if state == "normal":
                imgui_overlay.set_cursor("normal")
            elif self._mode == "attack" or state == "enemy":
                imgui_overlay.set_cursor("attack")
            else:
                imgui_overlay.set_cursor("target")
            return

        if state == "normal":
            self._cursor_state = "normal"
            if self._cursor_tex is not None and not self._cursor_tex.destroyed:
                self._cursor_tex.hide()
            return
        if not force and state == self._cursor_state:
            return
        self._cursor_state = state
        if self._cursor_tex is not None and not self._cursor_tex.destroyed:
            tex_path = _CURSOR_STATE_TEX.get(state, _CURSOR_STATE_TEX["ally"])
            if getattr(self._cursor_tex, "image", None) != tex_path:
                self._cursor_tex.set_image(tex_path)
            from ui.u12_pointer import pointer

            mx_px, my_px = pointer.mouse_pos
            self._cursor_tex.show()
            pointer._update_single_follower(self._cursor_tex, mx_px, my_px)

    def _clear_highlights(self) -> None:
        """安全恢复所有已染色单位的原色（自动跳过已销毁/回收进池的单位，零泄漏）。"""
        if not self._highlighted:
            return
        for u_obj, gref in list(self._highlighted.values()):
            if u_obj is not None and (getattr(u_obj, "is_destroyed", False) or getattr(u_obj, "_in_pool", False)):
                continue
            self._set_unit_tint(gref, 255, 255, 255, 255)
        self._highlighted.clear()

    def show(
        self,
        mode: str,
        *,
        radius: float = 0.0,
        wx: float = 0.0,
        wy: float = 0.0,
        cursor_unit_hid: int = 0,
        caster: Any = None,
        target_filter: Any = "enemy",
    ) -> None:
        # 严格零异步：show() 绝不懒建 JASS CreateImage，仅懒建纯本地 DzUI 准星并复用开局同步预创建的 3D 贴地贴花
        self._init_cursor_widget()
        self._hide_aoe_image()
        self._clear_highlights()
        self._active = True
        self._on_ui_suspended = False
        self._mode = str(mode or "point").lower()
        self._radius = max(0.0, float(radius or 0.0))
        self._caster = caster
        self._target_filter = target_filter

        # 1. 切换魔兽原生光标帧动画为对应目标准星（绝不隐藏原生鼠标指针）
        if self._mode == "attack":
            self._set_cursor_state("enemy", force=True)
        elif self._mode == "unit":
            self._set_cursor_state("neutral", force=True)
        else:
            self._set_cursor_state("ally", force=True)

        # 2. AOE 模式显示 3D 贴地原生 SpellAreaOfEffect.blp 贴花（完美贴合悬崖起伏）
        if self._mode == "aoe":
            self._show_aoe_image(wx, wy)
        else:
            self._hide_aoe_image()

        # 3. 立即刷新一次圈内/指向单位高亮
        self.update(wx, wy, cursor_unit_hid=cursor_unit_hid)

    def update(self, wx: float, wy: float, *, cursor_unit_hid: int = 0, on_ui: bool = False) -> None:
        if not self._active:
            return
        # 光标移入底部 HUD 控制台、弹窗 UI 或移出游戏窗口时：仅在进入边沿执行一次隐藏与复位
        if on_ui:
            if not self._on_ui_suspended:
                self._on_ui_suspended = True
                self._set_cursor_state("normal", force=True)
                self._hide_aoe_image()
                self._clear_highlights()
            return

        # 从控制台移回 3D 战场：强制恢复对应瞄准准星与 3D 贴地圈
        resumed_from_ui = self._on_ui_suspended
        if resumed_from_ui:
            self._on_ui_suspended = False
            default_st = "enemy" if self._mode == "attack" else ("neutral" if self._mode == "unit" else "ally")
            self._set_cursor_state(default_st, force=True)
        # 1. 更新 3D 贴地原生 AOE 绿圈坐标
        if self._mode == "aoe":
            self._show_aoe_image(wx, wy)

        # 2. 采集需要高亮变色的单位集合
        next_targets: Dict[int, tuple[Any, bool]] = {}  # hid -> (unit_obj, is_enemy)
        try:
            local_p = Player.local()
        except Exception:
            local_p = None

        if self._mode == "aoe":
            rad = self._radius if self._radius > 10.0 else 260.0
            for u in query_units_in_circle_readonly(float(wx), float(wy), rad, sort_result=False):
                if not self._can_target_unit(u, local_p):
                    continue
                hid = int(u.get_id() if callable(getattr(u, "get_id", None)) else resolve_handle_id(getattr(u, "game_ref", 0)))
                if not hid:
                    continue
                is_enemy = self._is_enemy(local_p, u)
                next_targets[hid] = (u, is_enemy)
        elif cursor_unit_hid:
            u = ObjectManager.get(int(cursor_unit_hid))
            if self._can_target_unit(u, local_p):
                is_enemy = self._is_enemy(local_p, u)
                next_targets[int(cursor_unit_hid)] = (u, is_enemy)
                # 准星随指向合法敌友动态切换原版指针状态
                self._set_cursor_state("enemy" if is_enemy else "ally")
            else:
                self._set_cursor_state("enemy" if self._mode == "attack" else ("neutral" if self._mode == "unit" else "ally"))
        else:
            self._set_cursor_state("enemy" if self._mode == "attack" else ("neutral" if self._mode == "unit" else "ally"))

        # 3. 离开覆盖区的单位立即恢复原色（自动跳过已销毁/回收单位）
        stale = [hid for hid in self._highlighted if hid not in next_targets]
        for hid in stale:
            entry = self._highlighted.pop(hid, None)
            if entry is not None:
                u_obj, gref = entry
                if u_obj is None or (not getattr(u_obj, "is_destroyed", False) and not getattr(u_obj, "_in_pool", False)):
                    self._set_unit_tint(gref, 255, 255, 255, 255)

        # 4. 新进入覆盖区的单位施加高亮变色（敌方亮红 / 友方亮绿）
        for hid, (u, is_enemy) in next_targets.items():
            if hid in self._highlighted:
                continue
            gref = getattr(u, "game_ref", None)
            self._highlighted[hid] = (u, gref)
            if is_enemy:
                self._set_unit_tint(gref, 255, 110, 110, 255)
            else:
                self._set_unit_tint(gref, 110, 255, 110, 255)

    def hide(self) -> None:
        self._active = False
        self._on_ui_suspended = False
        self._caster = None
        self._set_cursor_state("normal", force=True)
        self._hide_aoe_image()
        self._clear_highlights()

    def destroy(self, *, destroy_images: bool = False) -> None:
        """清理本地准星控件；默认仅隐藏同步预创建的 3D 贴地 image 句柄，严防局部销毁引发联机句柄池漂移。"""
        self.hide()
        self._cursor_state = "normal"
        if self._cursor_tex is not None and not self._cursor_tex.destroyed:
            self._cursor_tex.destroy()
        self._cursor_tex = None
        if destroy_images and self._aoe_images and in_war3() and cj is not None:
            for img in list(self._aoe_images.values()):
                try:
                    cj.DestroyImage(img)
                except Exception:
                    pass
            self._aoe_images.clear()
            self._inited = False

    def _can_target_unit(self, u: Any, local_p: Any) -> bool:
        """仅当单位可被当前技能/指令作用时才允许染色与高亮。"""
        if u is None or getattr(u, "is_destroyed", False):
            return False
        if callable(getattr(u, "is_alive", None)) and not u.is_alive():
            return False
        flt = self._target_filter
        if callable(flt):
            try:
                return bool(flt(self._caster, u))
            except Exception:
                return False
        key = str(flt or "enemy").strip().lower()
        if key == "none":
            return False
        if key == "all":
            return True
        if key == "self":
            return u is self._caster
        if key == "other":
            return u is not self._caster
        is_enemy = self._is_enemy(local_p, u)
        if key == "enemy":
            return u is not self._caster and is_enemy
        if key == "ally":
            return not is_enemy
        return True

    @staticmethod
    def _is_enemy(local_p: Any, u: Any) -> bool:
        if local_p is None:
            return False
        u_owner = getattr(u, "owner", None)
        if u_owner is None:
            return False
        if callable(getattr(local_p, "is_enemy", None)):
            try:
                return bool(local_p.is_enemy(u_owner))
            except Exception:
                pass
        return u_owner != local_p

    @staticmethod
    def _set_unit_tint(gref: Any, r: int, g: int, b: int, a: int) -> None:
        if not in_war3() or cj is None or not gref:
            return
        try:
            cj.SetUnitVertexColor(gref, int(r), int(g), int(b), int(a))
        except Exception:
            pass
