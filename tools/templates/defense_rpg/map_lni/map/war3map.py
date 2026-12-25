"""魔兽3 MemoryHack Python 地图启动入口（由 PY作图小助手 生成与维护）。"""

import os
import sys
import traceback
import types

os.environ["PYDEVD_USE_CYTHON"] = "NO"

from jass import common as cj
from jass import japi

# 开发期默认打开控制台并禁止切屏自动暂停（一键发布时自动关闭控制台）
japi.MHDebug_EnableConsole(True)
japi.MHGame_DisablePause(True)

# Python 3.14 嵌入环境兼容垫片
if "_suggestions" not in sys.modules:
    _m = types.ModuleType("_suggestions")
    _m._generate_suggestions = lambda *args, **kwargs: []
    sys.modules["_suggestions"] = _m

module_dir = os.path.abspath("./src")
if module_dir not in sys.path:
    sys.path.insert(0, module_dir)

try:
    # import debug
    import test
    _bridge_poll = None
    try:
        from utils import studio_bridge as _studio_bridge

        _studio_bridge.start(repl_globals={"cj": cj, "japi": japi})
        _bridge_poll = _studio_bridge.poll
    except Exception:
        pass

    from async_engine import engine

    engine.start()
    _tick_trigger = cj.CreateTrigger()

    def _on_game_tick() -> None:
        if _bridge_poll is not None:
            _bridge_poll()
        engine.tick()

    cj.TriggerAddAction(_tick_trigger, _on_game_tick)
    japi.MHGameTickEvent_Register(_tick_trigger)
    print(f"[Init] Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} 引擎已就绪 (tick={engine.tick_interval * 1000:.0f}ms)")

    import trigger
except Exception as _exc:
    print(f"[Error] 启动异常:\n{traceback.format_exc()}")
    raise _exc
