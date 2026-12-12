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
        "--name",
        APP_EXE_NAME,
        "main.py",
    ]
    print(f"[PY作图小助手] Building {APP_EXE_NAME}.exe ...")
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
