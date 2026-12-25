import importlib
import sys


HOT_RELOAD_MODULES = [
    "combat.c03_dam_state",
    "combat.c03_damage",
]


def hot_reload_modules(module_names=None):
    """按顺序热重载模块。"""
    names = module_names or HOT_RELOAD_MODULES
    reloaded = []
    failed = []

    for name in names:
        try:
            if name in sys.modules:
                importlib.reload(sys.modules[name])
            else:
                importlib.import_module(name)
            reloaded.append(name)
        except Exception as exc:
            failed.append((name, str(exc)))

    return {
        "ok": reloaded,
        "failed": failed,
    }


def hot_reload_damage():
    """只重载 core.damage 系统层实现。"""
    return hot_reload_modules(["combat.c03_dam_state", "combat.c03_damage"])
