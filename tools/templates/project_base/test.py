"""开发期测试脚本（在 PY作图小助手 勾选「启用 test.py」时生效，正式发布时自动剔除）。"""

from __future__ import annotations

from datetime import datetime

from jass import common as cj

print("[Test] 测试脚本 test.py 已开启！")


def _get_map_version() -> str:
    try:
        from data.version import MAP_VERSION

        return str(MAP_VERSION)
    except Exception:
        return "1.0.000"


def _report_enter_game() -> None:
    ver = _get_map_version()
    now_hms = datetime.now().strftime("%H:%M:%S")
    msg = f"[测试模式] 已进入游戏 | 版本: v{ver} | 时间: {now_hms}"
    print(msg)
    try:
        for i in range(12):
            cj.DisplayTimedTextToPlayer(cj.Player(i), 0.0, 0.0, 15.0, msg)
    except Exception:
        pass


# 延迟 0.5 秒播报，确保游戏画面完全载入后清晰可见
try:
    _t = cj.CreateTimer()
    cj.TimerStart(_t, 0.5, False, _report_enter_game)
except Exception:
    _report_enter_game()
