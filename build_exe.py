"""PyInstaller 打包脚本：通过受控 .spec 生成无 GPLv3 VirtualKeyboard、关闭 UPX 的 PY作图小助手.exe。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_EXE_NAME = "PY作图小助手"
SPEC_FILE = ROOT / f"{APP_EXE_NAME}.spec"

# 蓝图编辑器、AI 地形设计器及 GPLv3-only / 未使用的 Qt 模块必须被显式排除（等价 --exclude-module）
REQUIRED_EXCLUDED_MODULES = (
    "war3py_studio.blueprint",
    "war3py_studio.qt_ui.blueprint_page",
    "war3py_studio.qt_ui.blueprint_custom_node_dialog",
    "war3py_studio.ai_terrain",
    "war3py_studio.qt_ui.ai_terrain_page",
    "PySide6.QtVirtualKeyboard",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "PySide6.QtPdf",
)


def _build_cli_fallback_cmd() -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--noupx",
        "--onefile",
        "--windowed",
        "--icon",
        "app.ico",
        "--version-file",
        "version_info.txt",
    ]
    for mod in REQUIRED_EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])
    cmd.extend(["--name", APP_EXE_NAME, "main.py"])
    return cmd


def main() -> int:
    os.chdir(ROOT)
    if SPEC_FILE.is_file():
        spec_text = SPEC_FILE.read_text(encoding="utf-8")
        for mod in REQUIRED_EXCLUDED_MODULES:
            if mod not in spec_text:
                print(f"[ERROR] {SPEC_FILE.name} missing required exclusion: {mod}")
                return 1
        if "upx=False" not in spec_text:
            print(f"[ERROR] {SPEC_FILE.name} must keep upx=False to avoid Defender high-entropy false positives")
            return 1
        cmd = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            str(SPEC_FILE),
        ]
        print(f"[PY作图小助手] Building {APP_EXE_NAME}.exe via {SPEC_FILE.name} (upx=False, zero-GPLv3-VK)...")
        return subprocess.call(cmd)
    print(f"[PY作图小助手] Spec missing, building {APP_EXE_NAME}.exe via CLI fallback (--noupx)...")
    return subprocess.call(_build_cli_fallback_cmd())


if __name__ == "__main__":
    raise SystemExit(main())
