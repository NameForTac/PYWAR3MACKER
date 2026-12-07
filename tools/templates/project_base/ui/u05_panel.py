# -*- coding: utf-8 -*-
"""
u05_panel.py — 容器面板 Panel 与贴图控件 Texture

特色：
- `Panel` 支持背景贴图、平铺模式、链式子控件工厂 (`add_panel`, `add_texture`, `add_text`, `add_button`, `add_progress`, `add_model`, `add_edit`)。
- 支持声明式嵌套字典构建 `Panel.build(schema)`（参考 NZ Lua 的 `builder` 风格，写复杂界面极其清爽）。
- `Texture` 支持序列帧播放 `play_animation(pattern, count, interval_ms=33, loop=True)`。
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple, TYPE_CHECKING

from core.m05_timer import FrameTimer, loop as timer_loop
from ui.u01_constants import Anchor, parse_color
from ui.u02_fdf import DEFAULT_PANEL_TEX
from ui.u04_widget import Widget

if TYPE_CHECKING:
    from ui.u06_text import Text
    from ui.u07_button import Button
    from ui.u08_progress import Progress
    from ui.u09_model_edit import Edit, Model


class Panel(Widget):
    """背景容器面板（BACKDROP）"""

    _FRAME_TYPE = "BACKDROP"
    _FDF_TEMPLATE = "py_panel"

    def __init__(
        self,
        parent: Optional[Widget] = None,
        x: float = 0.0,
        y: float = 0.0,
        w: float = 200.0,
        h: float = 150.0,
        *,
        image: str = DEFAULT_PANEL_TEX,
        tile: bool = False,
        color: Optional[int | str | Tuple[int, ...]] = None,
        name: Optional[str] = None,
        visible: bool = True,
        alpha: float = 1.0,
        level: int = 0,
        layer: Optional[str] = None,
        scale: float = 1.0,
        interactive: bool = False,
        block_pointer: bool = False,
        anchor: int | str = Anchor.TOPLEFT,
        template: Optional[str] = None,
    ) -> None:
        self._image: str = str(image or "")
        self._tile: bool = bool(tile)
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
            layer=layer,
            scale=scale,
            interactive=interactive,
            block_pointer=block_pointer,
            anchor=anchor,
            template=template,
        )
        if self._image:
            self.set_image(self._image, tile=self._tile)
        if color is not None:
            self.set_color(color)

    @property
    def image(self) -> str:
        return self._image

    def set_image(self, path: str, *, tile: Optional[bool] = None) -> "Panel":
        self._image = str(path or "")
        if tile is not None:
            self._tile = bool(tile)
        if self._frame_id and not self._destroyed and self._image:
            self.backend.set_texture(self._frame_id, self._image, self._tile)
        return self

    def set_color(self, color: int | str | Tuple[int, ...]) -> "Panel":
        a, r, g, b = parse_color(color)
        if self._frame_id and not self._destroyed:
            self.backend.set_color(self._frame_id, a, r, g, b)
        return self

    # ------------------------------------------------------------------
    # 子控件便捷工厂方法
    # ------------------------------------------------------------------
    def add_panel(self, x: float = 0, y: float = 0, w: float = 100, h: float = 100, **kwargs: Any) -> "Panel":
        return Panel(parent=self, x=x, y=y, w=w, h=h, **kwargs)

    def add_texture(
        self, image: str = "", x: float = 0, y: float = 0, w: float = 64, h: float = 64, **kwargs: Any
    ) -> "Texture":
        return Texture(parent=self, image=image, x=x, y=y, w=w, h=h, **kwargs)

    def add_text(
        self, text: str = "", x: float = 0, y: float = 0, w: float = 200, h: float = 32, **kwargs: Any
    ) -> "Text":
        from ui.u06_text import Text

        return Text(parent=self, text=text, x=x, y=y, w=w, h=h, **kwargs)

    def add_button(
        self, x: float = 0, y: float = 0, w: float = 120, h: float = 40, **kwargs: Any
    ) -> "Button":
        from ui.u07_button import Button

        return Button(parent=self, x=x, y=y, w=w, h=h, **kwargs)

    def add_progress(
        self, x: float = 0, y: float = 0, w: float = 240, h: float = 24, **kwargs: Any
    ) -> "Progress":
        from ui.u08_progress import Progress

        return Progress(parent=self, x=x, y=y, w=w, h=h, **kwargs)

    def add_model(
        self, model_path: str = "", x: float = 0, y: float = 0, w: float = 128, h: float = 128, **kwargs: Any
    ) -> "Model":
        from ui.u09_model_edit import Model

        return Model(parent=self, model_path=model_path, x=x, y=y, w=w, h=h, **kwargs)

    def add_edit(
        self, text: str = "", x: float = 0, y: float = 0, w: float = 200, h: float = 36, **kwargs: Any
    ) -> "Edit":
        from ui.u09_model_edit import Edit

        return Edit(parent=self, text=text, x=x, y=y, w=w, h=h, **kwargs)

    def add_click_blocker(
        self, x: float = 0, y: float = 0, w: float = 200, h: float = 150, **kwargs: Any
    ) -> "ClickBlocker":
        """添加透明防 3D 战场点击穿透遮罩（不注册 C++ 回调，零闪退，不影响纯 Python 指针命中）"""
        return ClickBlocker(parent=self, x=x, y=y, w=w, h=h, **kwargs)

    # ------------------------------------------------------------------
    # 声明式嵌套字典构建器（类似 NZ builder）
    # ------------------------------------------------------------------
    @classmethod
    def build(cls, schema: Dict[str, Any], parent: Optional[Widget] = None) -> Widget:
        """
        根据声明式配置树一次性创建整套界面：
        ```python
        root = Panel.build({
            "type": "panel", "x": 100, "y": 100, "w": 400, "h": 300,
            "children": {
                "title": {"type": "text", "text": "商城", "x": 20, "y": 12, "w": 360, "h": 32, "align": "center"},
                "buy_btn": {"type": "button", "text": "购买", "x": 140, "y": 220, "w": 120, "h": 44},
            }
        })
        # 子控件会自动挂载为 root.refs["title"] / root.refs["buy_btn"]
        ```
        """
        from ui.u06_text import Text
        from ui.u07_button import Button
        from ui.u08_progress import Progress
        from ui.u09_model_edit import Edit, Model

        registry = {
            "panel": Panel,
            "texture": Texture,
            "text": Text,
            "button": Button,
            "progress": Progress,
            "model": Model,
            "edit": Edit,
        }
        cfg = dict(schema)
        kind = str(cfg.pop("type", "panel")).lower()
        children_spec = cfg.pop("children", None)
        tooltip_spec = cfg.pop("tooltip", None)
        target_cls = registry.get(kind, Panel)

        if parent is not None and "parent" not in cfg:
            cfg["parent"] = parent

        widget: Widget = target_cls(**cfg)
        refs: Dict[str, Widget] = {}
        setattr(widget, "refs", refs)

        if tooltip_spec:
            if isinstance(tooltip_spec, str):
                widget.set_tooltip(tooltip_spec)
            elif isinstance(tooltip_spec, dict):
                widget.set_tooltip(**tooltip_spec)

        if isinstance(children_spec, dict):
            # 按 level 排序确保层级确定性
            items = sorted(
                children_spec.items(),
                key=lambda kv: int(kv[1].get("level", 0)) if isinstance(kv[1], dict) else 0,
            )
            for ref_name, child_cfg in items:
                if not isinstance(child_cfg, dict):
                    continue
                child = cls.build(child_cfg, parent=widget)
                refs[ref_name] = child
                # 同时聚合子节点的 refs（若不冲突）
                child_refs = getattr(child, "refs", None)
                if isinstance(child_refs, dict):
                    for ck, cv in child_refs.items():
                        if ck not in refs:
                            refs[ck] = cv
        elif isinstance(children_spec, list):
            for idx, child_cfg in enumerate(children_spec):
                if isinstance(child_cfg, dict):
                    child = cls.build(child_cfg, parent=widget)
                    refs[child_cfg.get("name", f"child_{idx}")] = child

        return widget


class Texture(Panel):
    """纯图像控件，支持序列帧动画"""

    def __init__(
        self,
        parent: Optional[Widget] = None,
        image: str = DEFAULT_PANEL_TEX,
        x: float = 0.0,
        y: float = 0.0,
        w: float = 64.0,
        h: float = 64.0,
        **kwargs: Any,
    ) -> None:
        self._anim_timer: Optional[FrameTimer] = None
        super().__init__(parent=parent, x=x, y=y, w=w, h=h, image=image, **kwargs)

    def play_animation(
        self,
        path_pattern: str,
        frame_count: int,
        *,
        interval_ms: int = 33,
        loop: bool = True,
        start_index: int = 1,
    ) -> "Texture":
        """
        播放序列帧贴图动画。
        `path_pattern` 示例: `"war3mapImported\\fx\\0_%05d.blp"` 或 `"fx/frame_{:04d}.blp"`。
        """
        self.stop_animation()
        if frame_count <= 0:
            return self
        state = {"idx": start_index - 1}

        def _step(_t: Any = None) -> None:
            if self._destroyed:
                self.stop_animation()
                return
            state["idx"] += 1
            if state["idx"] >= start_index + frame_count:
                if loop:
                    state["idx"] = start_index
                else:
                    self.stop_animation()
                    return
            idx = state["idx"]
            tex = path_pattern % idx if "%" in path_pattern else path_pattern.format(idx)
            self.set_image(tex)

        _step()
        self._anim_timer = timer_loop(max(16, int(interval_ms)), _step)
        return self

    def stop_animation(self) -> "Texture":
        if self._anim_timer is not None:
            self._anim_timer.remove()
            self._anim_timer = None
        return self

    def destroy(self) -> None:
        self.stop_animation()
        super().destroy()


class ClickBlocker(Widget):
    """
    纯透明 3D 战场防穿透遮罩（GLUETEXTBUTTON + py_button + IgnoreTrackEvents=False）。
    - 不注册任何魔兽 C++ 回调，零闪退风险；
    - 拦截魔兽引擎底层的左键/右键/框选穿透到 3D 地面；
    - 在纯 Python PointerManager 中 `interactive=False, block_pointer=False`，不影响自定义 UI 按钮与拖拽交互。
    """

    _FRAME_TYPE = "GLUETEXTBUTTON"
    _FDF_TEMPLATE = "py_button"

    def __init__(
        self,
        parent: Optional[Widget] = None,
        x: float = 0.0,
        y: float = 0.0,
        w: float = 200.0,
        h: float = 150.0,
        *,
        name: Optional[str] = None,
        visible: bool = True,
        level: int = 0,
        layer: Optional[str] = None,
        anchor: int | str = Anchor.TOPLEFT,
    ) -> None:
        super().__init__(
            parent=parent,
            x=x,
            y=y,
            w=w,
            h=h,
            name=name,
            visible=visible,
            alpha=0.0,
            level=level,
            layer=layer,
            interactive=False,
            block_pointer=False,
            anchor=anchor,
        )
        if self._frame_id and not self._destroyed:
            self.backend.set_layer_style(self._frame_id, 0)
