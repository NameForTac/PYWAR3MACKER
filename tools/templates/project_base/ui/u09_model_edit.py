# -*- coding: utf-8 -*-
"""
u09_model_edit.py — 3D 模型控件 Model 与输入框控件 Edit

- `Model` (SPRITE)：在 UI 界面中渲染 3D 模型、旋转、XYZ 缩放、动画与颜色。
- `Edit` (EDITBOX)：文本输入框，支持读取/设置文本、最大长度限制与焦点切换。
"""
from __future__ import annotations

from typing import Optional, Tuple

from ui.u01_constants import Anchor, pack_argb, parse_color
from ui.u02_fdf import DEFAULT_DARK_TEX
from ui.u04_widget import Widget
from ui.u05_panel import Panel


class Model(Widget):
    """UI 3D 立体空间模型控件（优先 KKAPI DzFrameAddModel，带透视相机、三轴旋转与挂载特效）"""

    _FRAME_TYPE = "MODEL3D"
    _FDF_TEMPLATE = ""

    def __init__(
        self,
        parent: Optional[Widget] = None,
        model_path: str = "",
        x: float = 0.0,
        y: float = 0.0,
        w: float = 128.0,
        h: float = 128.0,
        *,
        team_color: int = 0,
        use_sprite: bool = False,
        camera_source: Tuple[float, float, float] = (220.0, 0.0, 95.0),
        camera_target: Tuple[float, float, float] = (0.0, 0.0, 55.0),
        model_pos: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        scale_xyz: Tuple[float, float, float] = (1.0, 1.0, 1.0),
        rotation: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        animation: str = "",
        color: Optional[int | str | Tuple[int, ...]] = None,
        name: Optional[str] = None,
        visible: bool = True,
        alpha: float = 1.0,
        level: int = 2,
        anchor: int | str = Anchor.TOPLEFT,
        template: Optional[str] = None,
    ) -> None:
        self._model_path: str = str(model_path or "")
        self._team_color: int = int(team_color)
        self._use_sprite: bool = bool(use_sprite)
        self._camera_source = camera_source
        self._camera_target = camera_target
        self._model_pos = model_pos
        self._scale_xyz = scale_xyz
        self._rotation = rotation

        super().__init__(
            parent=parent,
            x=x,
            y=y,
            w=w,
            h=h,
            name=name,
            visible=visible,
            alpha=alpha,
            level=level,
            anchor=anchor,
            template=template,
            _auto_create=False,
        )
        self._create_model_native()

        # 模型层默认鼠标穿透，避免挡住周围按钮
        self.backend.set_layer_style(self._frame_id, 0x2)
        if self._model_path:
            self.set_model(self._model_path, team_color=self._team_color)
        if not self._use_sprite:
            self.set_camera(camera_source, camera_target)
            if model_pos != (0.0, 0.0, 0.0):
                self.set_model_position(*model_pos)
            self.set_scale_xyz(*scale_xyz)
            if rotation != (0.0, 0.0, 0.0):
                self.set_rotation(*rotation)
        if animation:
            self.set_animation(animation)
        if color is not None:
            self.set_color(color)

    def _create_model_native(self) -> None:
        parent_fid = self.parent.frame_id if self.parent is not None else self.backend.get_game_ui()
        if self._use_sprite:
            try:
                self._frame_id = self.backend.create_model_frame(self.name, parent_fid, self._level, use_sprite=True)
            except TypeError:
                self._frame_id = self.backend.create_model_frame(self.name, parent_fid, self._level)
        else:
            self._frame_id = self.backend.create_model_frame(self.name, parent_fid, self._level)
        if self._frame_id:
            Widget._all_widgets[self._frame_id] = self
        if self.parent is not None and self not in self.parent.children:
            self.parent.children.append(self)
        self._apply_layout()
        self.backend.set_alpha(self._frame_id, int(round(self._alpha * 255)))
        if not self._visible:
            self.backend.set_visible(self._frame_id, False)

    @property
    def model_path(self) -> str:
        return self._model_path

    def set_camera(
        self,
        source: Tuple[float, float, float],
        target: Tuple[float, float, float] = (0.0, 0.0, 55.0),
    ) -> "Model":
        self._camera_source = (float(source[0]), float(source[1]), float(source[2]))
        self._camera_target = (float(target[0]), float(target[1]), float(target[2]))
        if self._frame_id and not self._destroyed:
            self.backend.set_model_camera(self._frame_id, self._camera_source, self._camera_target)
        return self

    def set_model_position(self, x: float, y: float, z: float) -> "Model":
        self._model_pos = (float(x), float(y), float(z))
        if self._frame_id and not self._destroyed:
            self.backend.set_model_position(self._frame_id, x, y, z)
        return self

    def add_effect(self, attach_point: str, effect_path: str) -> int:
        """在 3D 模型的指定绑点（如 'weapon' / 'chest' / 'origin'）挂载特效"""
        if self._frame_id and not self._destroyed:
            return self.backend.add_model_effect(self._frame_id, attach_point, effect_path)
        return 0

    def set_model(self, path: str, team_color: int = 0, flag: int = 0) -> "Model":
        self._model_path = str(path or "")
        self._team_color = int(team_color)
        if self._frame_id and not self._destroyed and self._model_path:
            self.backend.set_model(self._frame_id, self._model_path, self._team_color, flag)
            self.set_camera(self._camera_source, self._camera_target)
            self.set_scale_xyz(*self._scale_xyz)
        return self

    def set_scale_xyz(self, sx: float, sy: float, sz: float) -> "Model":
        self._scale_xyz = (float(sx), float(sy), float(sz))
        if self._frame_id and not self._destroyed:
            self.backend.set_sprite_scale(self._frame_id, sx, sy, sz)
        return self

    def set_rotation(self, roll: float = 0.0, pitch: float = 0.0, yaw: float = 0.0) -> "Model":
        self._rotation = (float(roll), float(pitch), float(yaw))
        if self._frame_id and not self._destroyed:
            self.backend.set_sprite_rotation(self._frame_id, roll, pitch, yaw)
        return self

    def set_animation(self, anim: str, attach: str = "") -> "Model":
        if self._frame_id and not self._destroyed:
            self.backend.set_sprite_animation(self._frame_id, anim, attach)
        return self

    def set_progress(self, progress: float) -> "Model":
        if self._frame_id and not self._destroyed:
            self.backend.set_sprite_progress(self._frame_id, progress)
        return self

    def set_color(self, color: int | str | Tuple[int, ...]) -> "Model":
        a, r, g, b = parse_color(color)
        if self._frame_id and not self._destroyed:
            self.backend.set_sprite_color(self._frame_id, pack_argb(a, r, g, b))
        return self


class Edit(Panel):
    """输入框控件（底层背景 Panel + 顶层 EDITBOX）"""

    def __init__(
        self,
        parent: Optional[Widget] = None,
        text: str = "",
        x: float = 0.0,
        y: float = 0.0,
        w: float = 220.0,
        h: float = 36.0,
        *,
        bg_image: str = DEFAULT_DARK_TEX,
        max_length: int = 64,
        name: Optional[str] = None,
        visible: bool = True,
        alpha: float = 1.0,
        level: int = 1,
        anchor: int | str = Anchor.TOPLEFT,
    ) -> None:
        super().__init__(
            parent=parent,
            x=x,
            y=y,
            w=w,
            h=h,
            image=bg_image,
            name=name,
            visible=visible,
            alpha=alpha,
            level=level,
            anchor=anchor,
        )
        self._edit_box = Widget(
            parent=self,
            x=6.0,
            y=4.0,
            w=max(10.0, w - 12.0),
            h=max(10.0, h - 8.0),
            name=f"{self.name}_edit",
            level=level + 1,
            frame_type="EDITBOX",
            template="py_edit",
        )
        if max_length > 0:
            self.set_max_length(max_length)
        if text:
            self.set_text(text)

    @property
    def edit_frame_id(self) -> int:
        return self._edit_box.frame_id

    def set_text(self, text: str) -> "Edit":
        if self._edit_box.frame_id and not self._destroyed:
            self.backend.set_text(self._edit_box.frame_id, str(text))
        return self

    def get_text(self) -> str:
        if not self._edit_box.frame_id or self._destroyed:
            return ""
        return self.backend.get_text(self._edit_box.frame_id)

    def set_max_length(self, max_len: int) -> "Edit":
        if self._edit_box.frame_id and not self._destroyed:
            self.backend.set_text_limit(self._edit_box.frame_id, max(1, int(max_len)))
        return self

    def set_focus(self, focused: bool = True) -> "Edit":
        if self._edit_box.frame_id and not self._destroyed:
            self.backend.set_focus(self._edit_box.frame_id, focused)
            try:
                from tools.keyboard_events import keyboard

                if focused:
                    keyboard.set_focused_edit(self)
                elif keyboard.focused_edit is self:
                    keyboard.set_focused_edit(None)
            except Exception:
                pass
        return self
