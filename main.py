"""War3Py Studio 统一入口：无参数启动桌面 GUI，带参数走 CLI。"""

from __future__ import annotations

import sys


def launch_qt_gui() -> int:
    from war3py_studio.qt_ui import launch_qt_gui as _launch_qt_gui
    return _launch_qt_gui()


def run_cli(argv: list[str] | None = None) -> int:
    from war3py_studio.cli import run_cli as _run_cli
    return _run_cli(argv)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args in (["--mcp"], ["mcp"]):
        from war3py_studio.mcp_server import main as serve
        return serve()

    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    if len(args) == 1 and not args[0].startswith("-") and args[0].lower().endswith((".w3x", ".toml")):
        from war3py_studio.config import load_config, resolve_open_target, save_config

        target = resolve_open_target(args[0])
        if target is not None:
            project, name = target
            cfg = load_config()
            cfg.project_dir = str(project)
            cfg.map_name = name
            save_config(cfg)
            return launch_qt_gui()
    if args:
        return run_cli(args)
    return launch_qt_gui()


if __name__ == "__main__":
    raise SystemExit(main())
