"""环境体检与 .gg_* 预放置变量检查。"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import List, Literal, Optional, Set, Tuple

from .config import StudioConfig

Level = Literal["OK", "WARN", "ERROR"]


@dataclass
class CheckItem:
    level: Level
    category: str
    title: str
    detail: str
    hint: str = ""


def detect_pe_bits(exe_path: Path) -> Optional[int]:
    """通过读取 PE 头精准判断 Windows 可执行文件位数（32 / 64）。"""
    if not exe_path.is_file():
        return None
    try:
        with exe_path.open("rb") as f:
            if f.read(2) != b"MZ":
                return None
            f.seek(0x3C)
            pe_offset = struct.unpack("<I", f.read(4))[0]
            f.seek(pe_offset)
            if f.read(4) != b"PE\x00\x00":
                return None
            machine = struct.unpack("<H", f.read(2))[0]
            if machine == 0x014C:
                return 32
            if machine in (0x8664, 0xAA64):
                return 64
    except Exception:
        return None
    return None


def _has_non_ascii_or_space(p: str) -> Tuple[bool, bool]:
    has_non_ascii = any(ord(ch) > 127 for ch in p)
    has_space = " " in p
    return has_non_ascii, has_space


def run_env_check(cfg: StudioConfig) -> List[CheckItem]:
    """执行完整环境与配置体检。"""
    items: List[CheckItem] = []

    # 1. 项目目录与路径规范
    if cfg.project_path.is_dir():
        non_ascii, has_space = _has_non_ascii_or_space(str(cfg.project_path))
        if non_ascii or has_space:
            items.append(
                CheckItem(
                    "WARN",
                    "路径规范",
                    "项目路径包含中文或空格",
                    str(cfg.project_path),
                    "MemoryHack/YDWE 强烈建议将项目迁移至纯英文且无空格路径（如 D:\\war3_py\\project）",
                )
            )
        else:
            items.append(CheckItem("OK", "路径规范", "项目路径符合纯英文无空格要求", str(cfg.project_path)))
    else:
        items.append(
            CheckItem("ERROR", "路径规范", "项目目录不存在", str(cfg.project_path), "请在顶部重新选择正确的项目目录")
        )

    # 2. 启动测试用 KKWE（注册表）与内置工具链存在性
    if cfg.kkwe_launch_exe.is_file():
        items.append(CheckItem("OK", "工具链", "KKWE 启动器 就绪（注册表，用于启动测试）", str(cfg.kkwe_launch_exe)))
    else:
        items.append(
            CheckItem(
                "ERROR",
                "工具链",
                "未在注册表中检测到 KKWE（启动测试必需）",
                "(未找到 KKWE)",
                "请先安装并至少运行一次 KKWE 编辑器后再使用「一键智能启动测试」",
            )
        )

    tool_checks = [
        ("内置 YDWE 编辑器", cfg.ydwe_exe),
        ("内置 YDWE 配置器", cfg.ydwe_config_exe),
        ("w3pack 高速打包内核", cfg.w3pack_exe),
        ("PakCrate Runner", cfg.pakcrate_exe),
        ("PakCrate 打包依赖 DLL", cfg.pakcrate_deps_dll),
    ]
    for label, path in tool_checks:
        if path.is_file():
            items.append(CheckItem("OK", "工具链", f"{label} 就绪", str(path)))
        else:
            items.append(
                CheckItem("ERROR", "工具链", f"缺少 {label}", str(path), "请检查顶部 tools 目录是否正确")
            )

    # 3. 魔兽争霸3目录与地图文件
    if cfg.war3_dir and Path(cfg.war3_dir).is_dir():
        items.append(CheckItem("OK", "地图文件", "魔兽争霸3目录就绪（测试时自动同步至 Maps\\PyTest\\TestMap.w3x）", cfg.war3_dir))
    else:
        items.append(
            CheckItem(
                "WARN",
                "地图文件",
                "未配置有效的魔兽争霸3目录",
                cfg.war3_dir or "(空)",
                "请在顶部设置「魔兽目录」或点击「YDWE 路径配置」关联魔兽 1.27a",
            )
        )

    if cfg.map_w3x_path.is_file():
        size_mb = cfg.map_w3x_path.stat().st_size / (1024 * 1024)
        items.append(CheckItem("OK", "地图文件", f"地图 {cfg.map_w3x_path.name} 存在", f"{size_mb:.2f} MB"))
    else:
        items.append(
            CheckItem("ERROR", "地图文件", f"未找到地图 {cfg.map_w3x_path.name}", str(cfg.map_w3x_path))
        )

    if cfg.map_lni_dir.is_dir():
        items.append(CheckItem("OK", "地图文件", "Lni 解包目录存在", str(cfg.map_lni_dir)))
    else:
        items.append(
            CheckItem(
                "WARN",
                "地图文件",
                "尚未生成 Lni 解包目录",
                str(cfg.map_lni_dir),
                "如需使用 Obj/Slk 编译或文本化管理，请先点一次「地图转 Lni」",
            )
        )

    # 4. 32 位 Python 3.14.3 检测
    py_exe = Path(cfg.python32_dir) / "python.exe" if cfg.python32_dir else Path()
    if cfg.python32_dir and py_exe.is_file():
        bits = detect_pe_bits(py_exe)
        if bits == 32:
            items.append(CheckItem("OK", "Python 运行时", "已检测到 32 位 Python", str(py_exe)))
        else:
            items.append(
                CheckItem(
                    "ERROR",
                    "Python 运行时",
                    f"所选 Python 架构为 {bits or '未知'}-bit（必须为 32-bit）",
                    str(py_exe),
                    "请运行 tools\\installers\\python-3.14.3.exe 安装 Win32 版本",
                )
            )
    else:
        items.append(
            CheckItem(
                "WARN",
                "Python 运行时",
                "未配置有效的 32 位 Python 3.14.3 路径",
                cfg.python32_dir or "(空)",
                "如已安装，请在配置中指定目录；未安装可运行 tools\\installers\\python-3.14.3.exe",
            )
        )

    # 5. 虚拟环境与 pyvenv.cfg 检查
    pyvenv_cfg = cfg.venv_path / "pyvenv.cfg"
    if pyvenv_cfg.is_file():
        text = pyvenv_cfg.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"^\s*home\s*=\s*(.+)$", text, re.MULTILINE)
        home_dir = m.group(1).strip() if m else ""
        if home_dir and Path(home_dir).is_dir():
            items.append(CheckItem("OK", "虚拟环境", "pyvenv.cfg 指向有效目录", home_dir))
        else:
            items.append(
                CheckItem(
                    "WARN",
                    "虚拟环境",
                    "pyvenv.cfg 中的 home 路径在本机不存在",
                    home_dir or "(未找到 home 字段)",
                    "配置好 32 位 Python 路径后，点击「一键同步路径」即可修复",
                )
            )
    else:
        items.append(
            CheckItem("WARN", "虚拟环境", "未找到 .venv-3.14.3/pyvenv.cfg", str(pyvenv_cfg))
        )

    # 6. debug.py 与 war3map.py 路径一致性检查（兼容 src/ 与根目录两种布局）
    mod_root = (cfg.project_path / "src") if (cfg.project_path / "src").is_dir() else cfg.project_path
    expected_norm = str(mod_root).replace("\\", "/").rstrip("/").lower()
    debug_py = (cfg.project_path / "src" / "debug.py") if (cfg.project_path / "src" / "debug.py").is_file() else (cfg.project_path / "debug.py")
    if debug_py.is_file():
        dtext = debug_py.read_text(encoding="utf-8", errors="ignore")
        if "__file__" in dtext:
            items.append(CheckItem("OK", "路径同步", "debug.py 已采用动态路径", str(debug_py)))
        elif expected_norm in dtext.replace("\\", "/").lower():
            items.append(CheckItem("OK", "路径同步", "debug.py 路径与当前项目一致", str(debug_py)))
        else:
            items.append(
                CheckItem(
                    "WARN",
                    "路径同步",
                    "debug.py 中存在旧的硬编码路径",
                    str(debug_py),
                    "点击「一键同步路径」自动更新为动态相对路径",
                )
            )

    for label, wp in [
        ("dist/war3map.py", cfg.project_path / "dist" / "war3map.py"),
        ("Lni war3map.py", cfg.map_lni_dir / "map" / "war3map.py"),
    ]:
        if not wp.is_file():
            continue
        wtext = wp.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'^\s*module_dir\s*=\s*["\']([^"\']+)["\']', wtext, re.MULTILINE)
        if m:
            cur_dir = m.group(1).replace("\\", "/").rstrip("/").lower()
            if cur_dir == expected_norm:
                items.append(CheckItem("OK", "路径同步", f"{label} 的 module_dir 已匹配", m.group(1)))
            else:
                items.append(
                    CheckItem(
                        "WARN",
                        "路径同步",
                        f"{label} 的 module_dir 仍为旧路径",
                        m.group(1),
                        "点击「一键同步路径」自动更新（并在 YDWE 触发器内同步或经 Lni->Obj 重建）",
                    )
                )

    return items


@dataclass
class GgCheckReport:
    referenced_vars: List[str]
    defined_vars: List[str]
    missing_vars: List[str]
    lni_available: bool


def run_gg_check(cfg: StudioConfig) -> GgCheckReport:
    """扫描 trigger/ 中所有 .gg_* 变量并与 Lni 地图定义比对。"""
    pattern = re.compile(r"\.(gg_[a-zA-Z0-9_]+)")
    referenced: Set[str] = set()
    trigger_dir = (cfg.project_path / "src" / "trigger") if (cfg.project_path / "src" / "trigger").is_dir() else (cfg.project_path / "trigger")
    if trigger_dir.is_dir():
        for py_file in trigger_dir.rglob("*.py"):
            if "__pycache__" in py_file.parts:
                continue
            text = py_file.read_text(encoding="utf-8", errors="ignore")
            referenced.update(pattern.findall(text))

    defined: Set[str] = set()
    lni_available = cfg.map_lni_dir.is_dir()
    if lni_available:
        def_pattern = re.compile(r"\b(gg_[a-zA-Z0-9_]+)\b")
        for sub in [cfg.map_lni_dir / "map", cfg.map_lni_dir / "trigger"]:
            if not sub.is_dir():
                continue
            for f in sub.rglob("*"):
                if f.is_file() and f.suffix.lower() in {".j", ".txt", ".lml", ".ini"}:
                    text = f.read_text(encoding="utf-8", errors="ignore")
                    defined.update(def_pattern.findall(text))

    missing = sorted(referenced - defined) if lni_available else []
    return GgCheckReport(
        referenced_vars=sorted(referenced),
        defined_vars=sorted(defined & referenced),
        missing_vars=missing,
        lni_available=lni_available,
    )
