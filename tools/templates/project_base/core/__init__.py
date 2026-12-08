"""core 框架包入口。"""

from core.m01_platform import (
    LOG_LEVEL_DEBUG,
    LOG_LEVEL_ERROR,
    LOG_LEVEL_INFO,
    LOG_LEVEL_SILENT,
    LOG_LEVEL_WARN,
    get_log_level,
    has_kk,
    has_mh,
    in_war3,
    is_debug_enabled,
    japi_call,
    kk_call,
    log_debug,
    log_error,
    log_info,
    log_warn,
    mh_call,
    rand_chance,
    rand_choice,
    rand_float,
    rand_int,
    rand_weighted,
    set_log_level,
    unlock_engine_limits,
)
from core.m02_event import Events, bus
from core.m03_game_object import GameObject
from core.m04_object_manager import ObjectManager
from core.m05_timer import clock, loop, timer as repeat, uloop, utimer, uwait, wait
from core.m06_trigger import Trigger
from core.m07_sync import sync
from core.m08_game import runtime
from core.m10_player import Player
from core.m11_item import Item
from core.m12_unit import Unit
from core.m13_hero import Hero
from core.m14_effect import Effect
from core.m15_unit_pool import UnitPool, unit_pool
from core.m16_effect_pool import EffectPool, effect_pool
from core.m17_lightning import Lightning, LightningPool, LightningType, lightning_pool
from core.m18_terrain import Rect, Region, TerrainManager, terrain
from core.m19_feedback import (
    AudioManager,
    FloatingTextPool,
    FloatingTextRecord,
    SoundPlayRecord,
    TEXT_STYLES,
    TextStyle,
    audio,
    floating_text,
)
from core.m20_camera import CameraController, camera
from core.m21_diagnostics import DESYNC_SYNC_KEY, DesyncProbe, TickProfiler, desync_probe, profiler
from core.m22_native_dll import find_native_dll, get_native_search_dirs, list_native_dlls, load_native_dll
from core.m23_animator import (
    AnimBlackboard,
    AnimClip,
    AnimContext,
    AnimGraph,
    AnimNotify,
    AnimState,
    AnimTarget,
    AnimTransition,
    Animator,
    AnimatorManager,
    DummyAnimTarget,
    EffectAnimTarget,
    SpriteFrameAnimTarget,
    UnitAnimTarget,
    animator_manager,
    as_anim_target,
    create_full_action_graph,
    create_hybrid_graph,
)

# 兼容原有魔兽启动时的自动注册（离线单元测试不强依赖 jass 运行时）
if in_war3():
    import core.m06_trigger  # noqa: F401
    import core.m12_unit  # noqa: F401

__all__ = [
    "AnimBlackboard",
    "AnimClip",
    "AnimContext",
    "AnimGraph",
    "AnimNotify",
    "AnimState",
    "AnimTarget",
    "AnimTransition",
    "Animator",
    "AnimatorManager",
    "AudioManager",
    "CameraController",
    "DESYNC_SYNC_KEY",
    "DesyncProbe",
    "DummyAnimTarget",
    "Effect",
    "EffectAnimTarget",
    "EffectPool",
    "Events",
    "FloatingTextPool",
    "FloatingTextRecord",
    "GameObject",
    "Hero",
    "Item",
    "Lightning",
    "LightningPool",
    "LightningType",
    "LOG_LEVEL_DEBUG",
    "LOG_LEVEL_ERROR",
    "LOG_LEVEL_INFO",
    "LOG_LEVEL_SILENT",
    "LOG_LEVEL_WARN",
    "ObjectManager",
    "Player",
    "Rect",
    "Region",
    "SoundPlayRecord",
    "SpriteFrameAnimTarget",
    "TEXT_STYLES",
    "TerrainManager",
    "TextStyle",
    "TickProfiler",
    "Trigger",
    "Unit",
    "UnitAnimTarget",
    "UnitPool",
    "animator_manager",
    "as_anim_target",
    "audio",
    "bus",
    "camera",
    "create_full_action_graph",
    "create_hybrid_graph",
    "desync_probe",
    "effect_pool",
    "find_native_dll",
    "floating_text",
    "get_log_level",
    "get_native_search_dirs",
    "has_kk",
    "has_mh",
    "in_war3",
    "is_debug_enabled",
    "japi_call",
    "kk_call",
    "lightning_pool",
    "list_native_dlls",
    "load_native_dll",
    "log_debug",
    "log_error",
    "log_info",
    "log_warn",
    "mh_call",
    "profiler",
    "rand_chance",
    "set_log_level",
    "rand_choice",
    "rand_float",
    "rand_int",
    "rand_weighted",
    "runtime",
    "sync",
    "terrain",
    "unit_pool",
    "unlock_engine_limits",
]
