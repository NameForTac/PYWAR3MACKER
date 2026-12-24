"""MMR Engine 官方 5 分钟现代引擎综合起步 Demo（32 位真 DLL / 64 位 Studio 离线同构）。"""
from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path
from typing import Any, Dict, List


def _load_util(module_name: str, filename: str) -> Any:
    if module_name in sys.modules:
        return sys.modules[module_name]
    try:
        mod = importlib.import_module(f"utils.{module_name}")
        sys.modules[module_name] = mod
        return mod
    except ModuleNotFoundError:
        pass
    path = Path(__file__).resolve().parents[3] / "tools" / "templates" / "project_base" / "utils" / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载工具模块: {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


_fx = _load_util("modern_fx_client", "modern_fx_client.py")
_adv = _load_util("advanced_lighting_client", "advanced_lighting_client.py")
_audio = _load_util("audio_client", "audio_client.py")
_spatial = _load_util("spatial_engine_client", "spatial_engine_client.py")
_crowd = _load_util("crowd_instancing_client", "crowd_instancing_client.py")
_sync = _load_util("sync_diag_client", "sync_diag_client.py")

_demo: Dict[str, Any] = {}


def init_demo(
    spatial: Any = None,
    crowd: Any = None,
    fx: Any = None,
    audio: Any = None,
    lighting: Any = None,
    sync_diag: Any = None,
    offline: bool = False,
) -> Dict[str, Any]:
    """初始化现代引擎全栈子系统（offline=False 时 32 位 War3 自动绑定 mmr_engine.dll，64 位 Studio 自动离线兜底）。"""
    spatial = spatial or _spatial.SpatialEngineClient(offline=offline)
    crowd = crowd or _crowd.CrowdInstancingClient(offline=offline)
    fx = fx or _fx.ModernFxClient(offline=offline)
    audio = audio or _audio.AudioClient(force_mock=offline)
    lighting = lighting or _adv.AdvancedLightingClient(offline=offline)
    sync_diag = sync_diag or _sync.SyncDiagClient(offline=offline)

    # 1. 现代地表预警 Decal、合批战斗飘字与多段护盾血条
    fx.add_decal(
        id=1,
        shape=1,
        x=0.0,
        y=0.0,
        radius=96.0,
        duration=3.0,
        inner_color=0xFF66CCFF,
        outer_color=0x883399FF,
    )
    fx.add_floating_text(
        id=1,
        x=0.0,
        y=0.0,
        z=90.0,
        value=256.0,
        style=1,
        color=0xFFFFFFFF,
        lifetime=2.0,
    )
    fx.set_unit_bar(
        unit=1001,
        hp=100.0,
        max_hp=100.0,
        shield_white=30.0,
        mp=50.0,
        max_mp=100.0,
    )

    # 2. 高级光影：分级景深 DoF、热浪发射器与正午昼夜光雾
    lighting.init()
    lighting.add_heat_emitter(_adv.HeatEmitter(1, 0.0, 0.0, 96.0, 0.45, 2.5, 5.0))
    day_state = lighting.eval_day_night(12.0)

    # 3. 5 轨现代流式音频
    audio.set_bus_volume(_audio.BUS_SFX, 0.85)
    audio.play_bgm("music/demo.ogg", 250, 0, 0)
    audio.play_2d(_audio.BUS_SFX, "fx/spawn.ogg")

    # 4. C 层确定性空间单位与零 Handle 弹幕
    spatial.upsert_unit(1001, 64.0, 0.0, radius=24.0, team_mask=1)
    spatial.spawn_projectile(
        id=1,
        x=-64.0,
        y=0.0,
        z=8.0,
        vx=1280.0,
        vy=0.0,
        vz=0.0,
        radius=8.0,
        lifetime=2.0,
        team_mask=2,
    )

    # 5. D3D9Ex SM3 千怪 VAT 硬件实例化原型与首批实例
    crowd.register_crowd_archetype(1, frame_count=8)
    crowd.submit_crowd(1, [(0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0xFFFFFFFF, 0)])

    # 6. 联机异步 Diff 诊断仪启用
    sync_diag.set_enabled(True)

    _demo.clear()
    _demo.update(
        spatial=spatial,
        crowd=crowd,
        fx=fx,
        audio=audio,
        lighting=lighting,
        sync_diag=sync_diag,
        day_state=day_state,
        ticks=0,
        hits=[],
        local_hover=[],
        hot_reload_count=0,
        last_fx_decals=0,
        last_audio_voices=0,
    )
    return _demo


def tick_demo(
    spatial: Any,
    crowd: Any,
    fx: Any,
    audio: Any,
    dt: float = 0.01,
) -> List[Any]:
    """推进单帧确定性弹幕模拟、只读悬停查询、实例化批次与同步校验记录。"""
    tick = int(_demo.get("ticks", 0)) + 1
    sync_diag = _demo.get("sync_diag")
    if sync_diag is not None:
        sync_diag.begin_frame(tick, 0x12345678 + tick)

    hits = spatial.step_projectiles(dt)
    # 示范：本地 UI 悬停查询必须走 local_readonly 分道，绝不污染同步校验和
    hover = spatial.query_local_readonly(64.0, 0.0, 64.0)
    crowd.submit_crowd(1, crowd.crowd.get(1, []))

    fx_stats = fx.get_stats() if hasattr(fx, "get_stats") else {}
    audio_stats = audio.get_stats() if hasattr(audio, "get_stats") else None

    if sync_diag is not None:
        if hits:
            sync_diag.record_event("projectile_hit", len(hits), tick, 0)
        sync_diag.end_frame(0xA5A50000 ^ tick, int(spatial.get_sync_checksum()))

    _demo.setdefault("hits", []).extend(hits)
    _demo["local_hover"] = hover
    _demo["ticks"] = tick
    _demo["last_fx_decals"] = int(fx_stats.get("decals", 0)) if isinstance(fx_stats, dict) else 0
    _demo["last_audio_voices"] = int(getattr(audio_stats, "active_voices", 0)) if audio_stats is not None else 0
    return hits


def on_hot_reload() -> bool:
    """Studio 15679 端口热重载回调，保留当前运行状态并累加计数。"""
    if _demo:
        _demo["hot_reload_count"] = int(_demo.get("hot_reload_count", 0)) + 1
    return True


def reset_demo() -> bool:
    """对局结束时统一清理所有子系统状态，确保跨局零残留。"""
    if not _demo:
        return False
    for key in ("spatial", "crowd", "fx", "audio", "lighting", "sync_diag"):
        client = _demo.get(key)
        if client is not None and hasattr(client, "reset_match"):
            client.reset_match()
    _demo["hits"] = []
    _demo["local_hover"] = []
    _demo["ticks"] = 0
    _demo["hot_reload_count"] = 0
    _demo["last_fx_decals"] = 0
    _demo["last_audio_voices"] = 0
    return True


if __name__ == "__main__":
    state = init_demo()
    for _ in range(10):
        tick_demo(state["spatial"], state["crowd"], state["fx"], state["audio"], 0.01)
    assert state["hits"], "预期 10 帧内弹幕命中目标单位 1001"
    on_hot_reload()
    reset_demo()
