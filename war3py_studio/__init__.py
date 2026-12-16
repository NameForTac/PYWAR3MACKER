"""PY作图小助手 — 魔兽3 Python 作图一键化工具箱。"""

import os

__app_name__ = "PY作图小助手"
__version__ = "1.5.027"


def is_blueprint_enabled() -> bool:
    """蓝图编辑器当前处于封存状态，默认关闭且不随发版打包；仅在显式设置 WAR3PY_ENABLE_BLUEPRINT=1 时启用。"""
    return os.environ.get("WAR3PY_ENABLE_BLUEPRINT", "").strip() == "1"


def is_ai_terrain_enabled() -> bool:
    """AI 地形设计器当前处于静默封存状态，默认关闭且不随发版打包；仅在显式设置 WAR3PY_ENABLE_AI_TERRAIN=1 时启用。"""
    return os.environ.get("WAR3PY_ENABLE_AI_TERRAIN", "").strip() == "1"
