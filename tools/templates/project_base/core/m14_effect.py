"""特效核心对象（m14_effect，已完全解耦底层引擎）。"""

from __future__ import annotations

from typing import Any, Optional

from core.m01_backend import get_backend
from core.m01_platform import kk_call, mh_call
from core.m03_game_object import GameObject
from core.m04_object_manager import ObjectManager
from core.m05_timer import wait as timer_wait


class Effect(GameObject):
    """特效对象封装（零 cj / in_war3 硬编码，全部委托 EngineBackend）。"""

    def __init__(self, effect_ref: Any, model_name: str = "", x: float = 0.0, y: float = 0.0) -> None:
        super().__init__(effect_ref)
        self.model_name: str = model_name
        self.x: float = x
        self.y: float = y
        ObjectManager.register(self)

    @classmethod
    def create(
        cls,
        model_name: str,
        x: float,
        y: float,
        *,
        z: Optional[float] = None,
        scale: Optional[float] = None,
    ) -> "Effect":
        ref = get_backend().create_effect(model_name, x, y)
        eff = cls(ref, model_name=model_name, x=float(x), y=float(y))
        if z is not None:
            eff.set_z(z)
        if scale is not None:
            eff.set_scale(scale)
        return eff

    @classmethod
    def create_target(cls, model_name: str, target: Any, attach_point: str = "origin") -> "Effect":
        target_ref = getattr(target, "game_ref", target)
        ref = get_backend().create_effect_target(model_name, target_ref, attach_point)
        return cls(ref, model_name=model_name)

    @classmethod
    def play_once(
        cls,
        model_name: str,
        x: float,
        y: float,
        *,
        duration_ms: int = 0,
        z: Optional[float] = None,
        scale: Optional[float] = None,
    ) -> "Effect":
        eff = cls.create(model_name, x, y, z=z, scale=scale)
        if duration_ms <= 0:
            eff.destroy()
        else:
            timer_wait(duration_ms, lambda _: eff.destroy())
        return eff

    def set_position(self, x: float, y: float, z: float = 0.0) -> None:
        self.x, self.y = float(x), float(y)
        if not self.is_destroyed:
            mh_call("MHEffect_SetPosition", self.game_ref, self.x, self.y, float(z))

    def get_position(self) -> tuple[float, float, float]:
        if self.is_destroyed:
            return (self.x, self.y, 0.0)
        x = float(mh_call("MHEffect_GetX", self.game_ref, default=self.x))
        y = float(mh_call("MHEffect_GetY", self.game_ref, default=self.y))
        z = float(mh_call("MHEffect_GetZ", self.game_ref, default=0.0))
        return (x, y, z)

    def set_z(self, z: float) -> None:
        if not self.is_destroyed:
            mh_call("MHEffect_SetZ", self.game_ref, float(z))

    def set_scale(self, scale: float) -> None:
        if not self.is_destroyed:
            mh_call("MHEffect_SetScale", self.game_ref, float(scale))

    def set_scale_xyz(self, sx: float, sy: float, sz: float) -> None:
        if not self.is_destroyed:
            mh_call("MHEffect_SetScaleEx", self.game_ref, float(sx), float(sy), float(sz))

    def set_rotation(self, yaw: float = 0.0, pitch: float = 0.0, roll: float = 0.0) -> None:
        if self.is_destroyed:
            return
        mh_call("MHEffect_SetYaw", self.game_ref, float(yaw))
        mh_call("MHEffect_SetPitch", self.game_ref, float(pitch))
        mh_call("MHEffect_SetRoll", self.game_ref, float(roll))

    def set_color(self, red: int, green: int, blue: int, alpha: int = 255) -> None:
        if not self.is_destroyed:
            mh_call("MHEffect_SetColorEx", self.game_ref, int(alpha), int(red), int(green), int(blue))

    def set_alpha(self, alpha: int) -> None:
        if not self.is_destroyed:
            mh_call("MHEffect_SetAlpha", self.game_ref, int(alpha))

    def set_hidden(self, hidden: bool) -> None:
        if not self.is_destroyed:
            mh_call("MHEffect_Hide", self.game_ref, bool(hidden))

    def set_model(self, model_name: str) -> None:
        self.model_name = model_name
        if not self.is_destroyed:
            kk_call("DzSetEffectModel", self.game_ref, model_name)

    def play_animation(self, anim_name: str, link: str = "") -> None:
        if not self.is_destroyed:
            get_backend().set_effect_animation(self.game_ref, anim_name, link)

    def play_animation_by_index(self, index: int, rarity: int = 0) -> None:
        if not self.is_destroyed:
            get_backend().set_effect_animation_by_index(self.game_ref, index, rarity)

    def set_time_scale(self, scale: float) -> None:
        if not self.is_destroyed:
            get_backend().set_effect_time_scale(self.game_ref, scale)

    def get_animation_progress(self) -> Optional[float]:
        if self.is_destroyed:
            return None
        return get_backend().get_effect_animation_progress(self.game_ref)

    def set_animation_progress(self, progress: float) -> bool:
        if self.is_destroyed:
            return False
        return get_backend().set_effect_animation_progress(self.game_ref, progress)

    @property
    def animator(self) -> Any:
        return getattr(self, "_animator", None)

    def bind_animator(self, graph: Any = None, *, takeover_mode: str = "hybrid", **kwargs: Any) -> Any:
        from core.m23_animator import Animator

        old = getattr(self, "_animator", None)
        if old is not None and not old.is_destroyed:
            old.destroy()
        anim = Animator(self, graph=graph, takeover_mode=takeover_mode, **kwargs)  # type: ignore[arg-type]
        self._animator = anim
        return anim

    def bind_to(self, parent: Any, attach_point: str = "origin") -> None:
        if not self.is_destroyed:
            parent_ref = getattr(parent, "game_ref", parent)
            kk_call("DzBindEffect", parent_ref, attach_point, self.game_ref)

    def unbind(self) -> None:
        if not self.is_destroyed:
            kk_call("DzUnbindEffect", self.game_ref)

    @staticmethod
    def clear_model_cache(model_path: Optional[str] = None) -> None:
        if model_path is None:
            kk_call("DzModelRemoveAllFromCache")
        else:
            kk_call("DzModelRemoveFromCache", model_path)

    def _on_destroy(self) -> None:
        anim = getattr(self, "_animator", None)
        if anim is not None:
            anim.destroy()
            self._animator = None
        get_backend().destroy_effect(self.game_ref)
