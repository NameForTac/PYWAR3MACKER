"""PyInstaller 打包脚本：生成带标准多尺寸图标与版本资源的 PY作图小助手.exe。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_EXE_NAME = "PY作图小助手"


def main() -> int:
    os.chdir(ROOT)
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--icon",
        "app.ico",
        "--version-file",
        "version_info.txt",
        "--add-data",
        "app.ico;.",
        "--add-data",
        "app_icon.png;.",
        "--add-data",
        "bg_catgirl.png;.",
        "--add-data",
        "bg_catgirl_objects.png;.",
        "--add-data",
        "bg_catgirl_terrain.png;.",
        "--hidden-import",
        "PIL.Image",
        "--hidden-import",
        "PIL.ImageDraw",
        # 蓝图编辑器与 AI 地形设计器当前静默封存：打包显式排除，避免打入 PY作图小助手.exe
        "--exclude-module",
        "war3py_studio.blueprint",
        "--exclude-module",
        "war3py_studio.qt_ui.blueprint_page",
        "--exclude-module",
        "war3py_studio.qt_ui.blueprint_custom_node_dialog",
        "--exclude-module",
        "war3py_studio.ai_terrain",
        "--exclude-module",
        "war3py_studio.qt_ui.ai_terrain_page",
        "--name",
        APP_EXE_NAME,
        "main.py",
    ]
    print(f"[PY作图小助手] Building {APP_EXE_NAME}.exe ...")
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
