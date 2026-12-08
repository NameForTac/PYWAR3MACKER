"""War3Py Studio 统一入口：无参数启动桌面 GUI，带参数走 CLI。"""

from __future__ import annotations

import sys

from war3py_studio.cli import run_cli
from war3py_studio.qt_ui import launch_qt_gui


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    args = sys.argv[1:] if argv is None else argv
    if args:
        return run_cli(args)
    return launch_qt_gui()


if __name__ == "__main__":
    raise SystemExit(main())
