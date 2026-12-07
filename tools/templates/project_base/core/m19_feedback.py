# -*- coding: utf-8 -*-
"""
核心层 19：飘字对象池与音效管理器（core.m19_feedback）

提供 100% 联机安全（零 Desync）的战斗与 UI 视听反馈基础设施：
1. `FloatingTextPool` (`floating_text`)
   - 内置常用战斗飘字预设（物理/魔法/真伤/暴击/治疗/护盾/闪避/金币/信息）；
   - 严格受控上限（默认 64，低于魔兽原生 100 TextTag 硬件上限），超限时自动淘汰最早条目；
   - 支持单玩家可见过滤（`SetTextTagVisibility` 本地安全）与自动对接 `combat:damaged` / `combat:damaging` 事件。
2. `AudioManager` (`audio`)
   - 支持 2D UI 音效、3D 空间音效、BGM 播放与停止；
   - 同路径节流（`throttle_ms`，防止多单位同时命中炸音）；
   - 零异步设计：War3 下 `CreateSound` 绝不在 `if GetLocalPlayer()` 分支内按需分配句柄，
     改为对称创建/预加载缓存 + 对非目标玩家置音量为 0。
"""
from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

from core.m01_platform import in_war3
from core.m02_event import bus
from core.m05_timer import clock as logic_clock_ms


# ---------------------------------------------------------------------------
# 1. 飘字样式与飘字池 FloatingTextPool
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TextStyle:
    """单类飘字的视觉预设。"""

    color_rgba: Tuple[int, int, int, int] = (255, 255, 255, 255)
    font_size: float = 0.024
    speed: float = 0.032
    angle_deg: float = 90.0
    lifespan: float = 1.1
    fadepoint: float = 0.6
    prefix: str = ""
    suffix: str = ""


TEXT_STYLES: Dict[str, TextStyle] = {
    "physical": TextStyle((255, 230, 180, 255), font_size=0.023, speed=0.032, lifespan=1.0, fadepoint=0.55),
    "magical": TextStyle((120, 190, 255, 255), font_size=0.023, speed=0.032, lifespan=1.0, fadepoint=0.55),
    "pure": TextStyle((255, 255, 255, 255), font_size=0.024, speed=0.034, lifespan=1.05, fadepoint=0.6),
    "crit": TextStyle((255, 70, 50, 255), font_size=0.031, speed=0.042, lifespan=1.35, fadepoint=0.75, prefix="暴击 ", suffix="!"),
    "heal": TextStyle((80, 255, 110, 255), font_size=0.024, speed=0.030, lifespan=1.1, fadepoint=0.6, prefix="+"),
    "shield": TextStyle((160, 235, 255, 255), font_size=0.021, speed=0.028, lifespan=0.95, fadepoint=0.5, prefix="吸收 "),
    "evade": TextStyle((210, 210, 210, 255), font_size=0.023, speed=0.030, lifespan=0.95, fadepoint=0.5),
    "gold": TextStyle((255, 215, 0, 255), font_size=0.024, speed=0.030, lifespan=1.3, fadepoint=0.75, prefix="+", suffix="g"),
    "lumber": TextStyle((50, 220, 130, 255), font_size=0.024, speed=0.030, lifespan=1.3, fadepoint=0.75, prefix="+"),
    "info": TextStyle((255, 255, 200, 255), font_size=0.024, speed=0.026, lifespan=1.4, fadepoint=0.8),
}


@dataclass
class FloatingTextRecord:
    """飘字运行时记录（同时用于上限淘汰与离线测试断言）。"""

    text: str
    x: float
    y: float
    z_offset: float
    style: str
    color_rgba: Tuple[int, int, int, int]
    expire_ms: int
    handle: Any = None
    visible_to: Any = None


def _is_local_player_match(target_player: Any) -> bool:
    """判断 target_player 是否匹配当前本地玩家（None 表示对所有玩家可见）。"""
    if target_player is None:
        return True
    if not in_war3():
        return True
    try:
        from war3 import common_jass as cj  # type: ignore

        local_p = cj.GetLocalPlayer()
        t_ref = getattr(target_player, "game_ref", target_player)
        return local_p == t_ref
    except Exception:
        return True


def _format_num(val: float) -> str:
    n = float(val)
    if abs(n) >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if abs(n) >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if abs(n) >= 10_000:
        return f"{n / 1_000:.1f}K"
    return str(int(round(n)))


class FloatingTextPool:
    """受控上限的飘字池（低于魔兽 100 TextTag 硬件限制，零泄漏、零异步）。"""

    def __init__(self, max_active: int = 64, history_size: int = 128) -> None:
        self.max_active: int = max(1, min(96, int(max_active)))
        self._active: Deque[FloatingTextRecord] = deque()
        self._history: Deque[FloatingTextRecord] = deque(maxlen=max(16, int(history_size)))
        self._styles: Dict[str, TextStyle] = dict(TEXT_STYLES)
        self._combat_unsubs: List[Callable[[], None]] = []

    def register_style(self, name: str, style: TextStyle) -> None:
        self._styles[str(name)] = style

    def _prune_expired(self, now_ms: int) -> None:
        while self._active and self._active[0].expire_ms <= now_ms:
            self._active.popleft()

    def _destroy_tag_handle(self, handle: Any) -> None:
        if handle is None or not in_war3():
            return
        try:
            from war3 import common_jass as cj  # type: ignore

            cj.DestroyTextTag(handle)
        except Exception:
            pass

    def spawn(
        self,
        text: str,
        x: float,
        y: float,
        *,
        z_offset: float = 35.0,
        style: str = "info",
        color: Optional[Tuple[int, int, int, int]] = None,
        font_size: Optional[float] = None,
        lifespan: Optional[float] = None,
        visible_to: Any = None,
    ) -> FloatingTextRecord:
        """在世界坐标 `(x, y)` 生成一条飘字。"""
        st = self._styles.get(style, self._styles["info"])
        final_text = f"{st.prefix}{text}{st.suffix}"
        rgba = color if color is not None else st.color_rgba
        size = float(font_size) if font_size is not None else st.font_size
        life = max(0.1, float(lifespan) if lifespan is not None else st.lifespan)
        fade = min(life, st.fadepoint)

        now_ms = int(logic_clock_ms())
        self._prune_expired(now_ms)

        # 超出池容量时淘汰最早的活跃飘字，避免触碰魔兽 100 上限
        while len(self._active) >= self.max_active:
            oldest = self._active.popleft()
            self._destroy_tag_handle(oldest.handle)

        tag_handle: Any = None
        if in_war3():
            try:
                from war3 import common_jass as cj  # type: ignore

                tag_handle = cj.CreateTextTag()
                if tag_handle:
                    cj.SetTextTagText(tag_handle, final_text, size)
                    cj.SetTextTagPos(tag_handle, float(x), float(y), float(z_offset))
                    cj.SetTextTagColor(tag_handle, int(rgba[0]), int(rgba[1]), int(rgba[2]), int(rgba[3]))
                    rad = math.radians(st.angle_deg)
                    cj.SetTextTagVelocity(tag_handle, st.speed * math.cos(rad), st.speed * math.sin(rad))
                    cj.SetTextTagPermanent(tag_handle, False)
                    cj.SetTextTagFadepoint(tag_handle, fade)
                    cj.SetTextTagLifespan(tag_handle, life)
                    cj.SetTextTagVisibility(tag_handle, _is_local_player_match(visible_to))
            except Exception:
                tag_handle = None

        rec = FloatingTextRecord(
            text=final_text,
            x=float(x),
            y=float(y),
            z_offset=float(z_offset),
            style=style,
            color_rgba=rgba,
            expire_ms=now_ms + int(round(life * 1000)),
            handle=tag_handle,
            visible_to=visible_to,
        )
        self._active.append(rec)
        self._history.append(rec)
        return rec

    def spawn_on_unit(self, unit: Any, text: str, **kwargs: Any) -> Optional[FloatingTextRecord]:
        if unit is None or getattr(unit, "is_destroyed", False):
            return None
        return self.spawn(text, float(unit.x), float(unit.y), **kwargs)

    @property
    def active_count(self) -> int:
        self._prune_expired(int(logic_clock_ms()))
        return len(self._active)

    @property
    def history(self) -> List[FloatingTextRecord]:
        return list(self._history)

    def clear(self) -> None:
        while self._active:
            rec = self._active.popleft()
            self._destroy_tag_handle(rec.handle)
        self._history.clear()

    # ------------------------------------------------------------------
    # 与 combat 伤害管线的可选事件桥接（零反向依赖）
    # ------------------------------------------------------------------

    def enable_combat_bridge(self) -> None:
        """订阅 `combat:damaged`、`combat:damaging`（闪避）与 `combat:healed` 自动弹战斗飘字。"""
        if self._combat_unsubs:
            return

        def _on_damaging_post(ctx: Any) -> None:
            if getattr(ctx, "is_evaded", False):
                tgt = getattr(ctx, "target", None)
                if tgt is not None:
                    self.spawn_on_unit(tgt, "闪避", style="evade")

        def _on_damaged(ctx: Any) -> None:
            tgt = getattr(ctx, "target", None)
            if tgt is None:
                return
            absorbed = float(getattr(ctx, "shield_absorbed", 0.0) or 0.0)
            if absorbed >= 1.0:
                self.spawn_on_unit(tgt, _format_num(absorbed), style="shield", z_offset=52.0)

            dmg = float(getattr(ctx, "final_damage", 0.0) or 0.0)
            if dmg < 0.5:
                return
            if getattr(ctx, "is_critical", False):
                style = "crit"
            else:
                kind = getattr(ctx, "kind", None)
                kind_val = getattr(kind, "value", str(kind or "physical")).lower()
                style = kind_val if kind_val in ("physical", "magical", "pure") else "physical"
            self.spawn_on_unit(tgt, _format_num(dmg), style=style)

        def _on_healed(*args: Any) -> None:
            # 兼容 (target, amount) 或 (source, target, amount)
            if len(args) == 2:
                tgt, amount = args
            elif len(args) >= 3:
                _, tgt, amount = args[0], args[1], args[2]
            else:
                return
            if float(amount) >= 0.5:
                self.spawn_on_unit(tgt, _format_num(float(amount)), style="heal")

        self._combat_unsubs = [
            bus.on("combat:damaging", _on_damaging_post, priority=-1000),
            bus.on("combat:damaged", _on_damaged, priority=-100),
            bus.on("combat:healed", _on_healed, priority=-100),
        ]

    def disable_combat_bridge(self) -> None:
        for sub in self._combat_unsubs:
            if hasattr(sub, "remove"):
                sub.remove()
            elif callable(sub):
                sub()
        self._combat_unsubs.clear()


# ---------------------------------------------------------------------------
# 2. 音效管理器 AudioManager
# ---------------------------------------------------------------------------

@dataclass
class SoundPlayRecord:
    """音效播放记录（用于节流与离线测试校验）。"""

    path: str
    kind: str  # "ui" | "3d" | "bgm"
    volume: int
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    target_player: Any = None
    timestamp_ms: int = 0


class AudioManager:
    """联机安全音效管理器（2D UI / 3D 空间 / BGM / 同路径节流 / 预加载缓存）。"""

    def __init__(self, history_size: int = 128) -> None:
        self._master_volume: float = 1.0
        self._sfx_volume: float = 1.0
        self._bgm_volume: float = 1.0
        self._muted: bool = False
        self._current_bgm: str = ""
        # 预加载或对称创建的音效句柄缓存：(path, is_3d) -> sound_handle
        self._sound_cache: Dict[Tuple[str, bool], Any] = {}
        # 节流记录：path -> last_play_ms
        self._last_play_ms: Dict[str, int] = {}
        self._history: Deque[SoundPlayRecord] = deque(maxlen=max(16, int(history_size)))

    def _now_ms(self) -> int:
        # 优先用逻辑时钟保证离线单测可控；若逻辑时钟尚未推进则回退单调时钟
        lc = int(logic_clock_ms())
        if lc > 0:
            return lc
        return int(time.monotonic() * 1000)

    def set_volume(
        self,
        *,
        master: Optional[float] = None,
        sfx: Optional[float] = None,
        bgm: Optional[float] = None,
    ) -> None:
        if master is not None:
            self._master_volume = max(0.0, min(1.0, float(master)))
        if sfx is not None:
            self._sfx_volume = max(0.0, min(1.0, float(sfx)))
        if bgm is not None:
            self._bgm_volume = max(0.0, min(1.0, float(bgm)))
            if in_war3():
                try:
                    from war3 import common_jass as cj  # type: ignore

                    cj.SetMusicVolume(self._effective_volume(100, is_bgm=True))
                except Exception:
                    pass

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)

    @property
    def muted(self) -> bool:
        return self._muted

    @property
    def current_bgm(self) -> str:
        return self._current_bgm

    def _effective_volume(self, base_volume: int, *, is_bgm: bool = False) -> int:
        if self._muted:
            return 0
        scale = self._master_volume * (self._bgm_volume if is_bgm else self._sfx_volume)
        return max(0, min(127, int(round(max(0, min(127, int(base_volume))) * scale))))

    def _is_throttled(self, path: str, throttle_ms: int, now_ms: int) -> bool:
        if throttle_ms <= 0:
            return False
        last = self._last_play_ms.get(path)
        if last is not None and (now_ms - last) < throttle_ms:
            return True
        return False

    def preload(self, path: str, *, is_3d: bool = False, cutoff: float = 2200.0) -> Any:
        """在同步初始化阶段预创建音效句柄（本地 UI 点击播放预加载音效时 100% 零句柄分配、零异步）。"""
        key = (str(path), bool(is_3d))
        if key in self._sound_cache:
            return self._sound_cache[key]
        handle: Any = None
        if in_war3():
            try:
                from war3 import common_jass as cj  # type: ignore

                handle = cj.CreateSound(str(path), False, bool(is_3d), True, 10, 10, "DefaultEAXON")
                if handle and is_3d:
                    cj.SetSoundDistances(handle, 600.0, float(cutoff))
                    cj.SetSoundDistanceCutoff(handle, float(cutoff))
            except Exception:
                handle = None
        self._sound_cache[key] = handle
        return handle

    def play_ui(
        self,
        path: str,
        *,
        volume: int = 100,
        target_player: Any = None,
        throttle_ms: int = 60,
        local_only_cached: bool = False,
    ) -> bool:
        """播放 2D UI 音效。

        联机安全规则：
        - 同步上下文调用（`local_only_cached=False`）：对称缓存句柄，对非目标玩家静音（volume=0）；
        - 纯本地 UI 点击（`local_only_cached=True`）：仅复用已 `preload()` 的句柄，绝不在本地新建句柄。
        """
        if not path:
            return False

        # 关键零异步保证：同步上下文调用时，必须先于节流完成对称句柄缓存，
        # 绝不能因本地节流差异导致某端跳过 CreateSound 引起句柄 ID 偏移！
        key = (str(path), False)
        snd: Any = None
        if in_war3():
            snd = self._sound_cache.get(key)
            if snd is None and not local_only_cached:
                snd = self.preload(path, is_3d=False)

        now_ms = self._now_ms()
        if self._is_throttled(path, throttle_ms, now_ms):
            return False

        eff_vol = self._effective_volume(volume, is_bgm=False)
        self._last_play_ms[path] = now_ms

        if in_war3() and snd is not None:
            try:
                from war3 import common_jass as cj  # type: ignore

                local_vol = eff_vol if _is_local_player_match(target_player) else 0
                cj.SetSoundVolume(snd, local_vol)
                cj.StartSound(snd)
            except Exception:
                pass

        self._history.append(
            SoundPlayRecord(
                path=str(path),
                kind="ui",
                volume=eff_vol,
                target_player=target_player,
                timestamp_ms=now_ms,
            )
        )
        return True

    def play_3d(
        self,
        path: str,
        x: float,
        y: float,
        z: float = 0.0,
        *,
        volume: int = 100,
        cutoff: float = 2200.0,
        target_player: Any = None,
        throttle_ms: int = 80,
    ) -> bool:
        """在世界坐标 `(x, y, z)` 播放 3D 空间音效（同步上下文调用，自动同路径节流）。"""
        if not path:
            return False

        # 先对称缓存 3D 音效句柄，再判节流（节流仅跳过 StartSound，零句柄差异）
        snd: Any = self.preload(path, is_3d=True, cutoff=cutoff) if in_war3() else None

        now_ms = self._now_ms()
        if self._is_throttled(path, throttle_ms, now_ms):
            return False

        eff_vol = self._effective_volume(volume, is_bgm=False)
        self._last_play_ms[path] = now_ms

        if in_war3() and snd is not None:
            try:
                from war3 import common_jass as cj  # type: ignore

                local_vol = eff_vol if _is_local_player_match(target_player) else 0
                cj.SetSoundPosition(snd, float(x), float(y), float(z))
                cj.SetSoundVolume(snd, local_vol)
                cj.StartSound(snd)
            except Exception:
                pass

        self._history.append(
            SoundPlayRecord(
                path=str(path),
                kind="3d",
                volume=eff_vol,
                x=float(x),
                y=float(y),
                z=float(z),
                target_player=target_player,
                timestamp_ms=now_ms,
            )
        )
        return True

    def play_bgm(self, path: str, *, volume: int = 100, target_player: Any = None) -> None:
        """切换背景音乐（对非目标玩家不打断）。"""
        self._current_bgm = str(path)
        eff_vol = self._effective_volume(volume, is_bgm=True)
        if in_war3() and _is_local_player_match(target_player):
            try:
                from war3 import common_jass as cj  # type: ignore

                cj.StopMusic(False)
                cj.SetMusicVolume(eff_vol)
                cj.PlayMusic(str(path))
            except Exception:
                pass
        self._history.append(
            SoundPlayRecord(
                path=str(path),
                kind="bgm",
                volume=eff_vol,
                target_player=target_player,
                timestamp_ms=self._now_ms(),
            )
        )

    def stop_bgm(self, *, fade_out: bool = True, target_player: Any = None) -> None:
        self._current_bgm = ""
        if in_war3() and _is_local_player_match(target_player):
            try:
                from war3 import common_jass as cj  # type: ignore

                cj.StopMusic(bool(fade_out))
            except Exception:
                pass

    @property
    def history(self) -> List[SoundPlayRecord]:
        return list(self._history)

    def clear_history(self) -> None:
        self._history.clear()
        self._last_play_ms.clear()


floating_text = FloatingTextPool()
audio = AudioManager()

__all__ = [
    "AudioManager",
    "FloatingTextPool",
    "FloatingTextRecord",
    "SoundPlayRecord",
    "TEXT_STYLES",
    "TextStyle",
    "audio",
    "floating_text",
]
