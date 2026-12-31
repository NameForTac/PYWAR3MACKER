"""自动同步本机路径与调试开关（支持 dry-run 预览）。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List

from .config import StudioConfig


def _toggle_import_line(content: str, module_name: str, enabled: bool) -> str:
    """开启或注释 `import <module_name>` 语句。"""
    pattern = re.compile(
        rf"^([ \t]*)(#\s*)?(import\s+{re.escape(module_name)}\b.*)$",
        re.MULTILINE,
    )

    def repl(match: re.Match) -> str:
        indent = match.group(1)
        stmt = match.group(3)
        return f"{indent}{stmt}" if enabled else f"{indent}# {stmt}"

    return pattern.sub(repl, content, count=1)


def resolve_module_root(project_dir: Path) -> Path:
    """新结构优先使用 <project>/src 作为 Python 模块根，旧结构兼容使用 <project>。"""
    src_dir = project_dir / "src"
    if src_dir.is_dir():
        return src_dir
    return project_dir


def sync_war3map_file(
    file_path: Path,
    project_dir: Path,
    enable_debug: bool,
    enable_test: bool,
    enable_console: bool | None = None,
    dry_run: bool = False,
) -> str:
    """更新单个 war3map.py 中的 module_dir、import debug/test 与控制台开关。"""
    if not file_path.is_file():
        return f"[跳过] 不存在: {file_path}"

    old_text = file_path.read_text(encoding="utf-8", errors="ignore")
    mod_root = resolve_module_root(project_dir)
    posix_dir = str(mod_root.resolve()).replace("\\", "/")

    new_text = re.sub(
        r'^([ \t]*module_dir\s*=\s*)["\'][^"\']*["\']',
        rf'\1"{posix_dir}"',
        old_text,
        count=1,
        flags=re.MULTILINE,
    )
    new_text = _toggle_import_line(new_text, "debug", enable_debug)
    new_text = _toggle_import_line(new_text, "test", enable_test)

    if enable_console is not None:
        val_str = "True" if enable_console else "False"
        console_pat = re.compile(
            r'^([ \t]*)(#\s*)?(japi\.MHDebug_EnableConsole\s*\(\s*)(?:True|False)(\s*\))',
            re.MULTILINE,
        )
        if console_pat.search(new_text):
            new_text = console_pat.sub(rf"\1\3{val_str}\4", new_text)

    if new_text == old_text:
        return f"[无需修改] {file_path}"
    if not dry_run:
        file_path.write_text(new_text, encoding="utf-8")
    tag = "[预览]" if dry_run else "[已更新]"
    c_info = f", console={enable_console}" if enable_console is not None else ""
    return f"{tag} {file_path} -> module_dir={posix_dir}, debug={enable_debug}, test={enable_test}{c_info}"


def sync_jass_console(lni_dir: Path, enable_console: bool, dry_run: bool = False) -> List[str]:
    """同步 Lni 目录中 trigger/code.j 与 map/war3map.j 的 MHDebug_EnableConsole(true/false)。"""
    val = "true" if enable_console else "false"
    pat = re.compile(r"(MHDebug_EnableConsole\s*\(\s*)(?:true|false)(\s*\))", re.IGNORECASE)
    logs: List[str] = []
    for rel in ("trigger/code.j", "map/war3map.j"):
        fp = lni_dir / rel
        if not fp.is_file():
            continue
        old = fp.read_text(encoding="utf-8", errors="ignore")
        new = pat.sub(rf"\1{val}\2", old)
        if new != old:
            if not dry_run:
                fp.write_text(new, encoding="utf-8")
            logs.append(f"[{'预览' if dry_run else '已更新'}] {rel} -> MHDebug_EnableConsole({val})")
    return logs


def sync_debug_py(project_dir: Path, dry_run: bool = False, create_if_missing: bool = False) -> str:
    """将 debug.py 改为基于 __file__ 动态定位 .venv-3.14.3（兼容 src/debug.py 与根目录 debug.py）。"""
    if (project_dir / "src" / "debug.py").is_file():
        debug_py = project_dir / "src" / "debug.py"
    elif (project_dir / "debug.py").is_file():
        debug_py = project_dir / "debug.py"
    elif create_if_missing:
        debug_py = resolve_module_root(project_dir) / "debug.py"
    else:
        return f"[跳过] 不存在: {project_dir / 'debug.py'}"

    old_text = debug_py.read_text(encoding="utf-8", errors="ignore") if debug_py.is_file() else ""
    dynamic_code = '''import ctypes
import os
import socket
import sys
import traceback

# 调试器设置（自动定位当前项目或上级的 .venv-3.14.3，并支持本机多开防端口冲突/防阻塞）
_CUR_DIR = os.path.dirname(os.path.abspath(__file__))
_VENV_DIR = os.path.join(_CUR_DIR, ".venv-3.14.3")
if not os.path.exists(_VENV_DIR):
    _VENV_DIR = os.path.join(os.path.dirname(_CUR_DIR), ".venv-3.14.3")
_SITE_DIR = os.path.join(_VENV_DIR, "Lib", "site-packages")

for _p in (_VENV_DIR, _SITE_DIR):
    if not os.path.exists(_p):
        print(f"警告: 模块目录 {_p} 不存在, 请检查路径是否正确")
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _detect_war3_role() -> str:
    cmdline = ""
    if sys.platform == "win32":
        try:
            k32 = ctypes.windll.kernel32
            k32.GetCommandLineW.restype = ctypes.c_wchar_p
            cmdline = str(k32.GetCommandLineW() or "").lower()
        except Exception:
            cmdline = ""
    if " -host" in cmdline:
        return "host"
    if " -join" in cmdline:
        return "join"
    return "single"


def _is_port_free(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        try:
            s.close()
        except Exception:
            pass


_role = _detect_war3_role()
if getattr(sys, "_mmr_debugpy_initialized", False):
    print("[Debug] 检测到同进程跨局重入，复用现有 debugpy 会话，跳过重复监听。")
elif _role in ("host", "join"):
    print("[Debug] 多人测试模式已禁用 debugpy (5679)，请使用 PY作图小助手实时调试终端查看主机日志。")
else:
    try:
        import debugpy
    except ImportError:
        print("[Debug] 未安装 debugpy，已跳过远程调试监听（如需断点调试请先安装 debugpy）。")
    else:
        try:
            if hasattr(debugpy, "is_client_connected") and debugpy.is_client_connected():
                sys._mmr_debugpy_initialized = True
                print("[Debug] debugpy 远程调试器已处于连接状态，跳过重复监听。")
            elif not _is_port_free(5679):
                print("[Debug] 127.0.0.1:5679 已被占用，跳过本次监听。")
            else:
                debugpy.listen(("127.0.0.1", 5679), in_process_debug_adapter=True)
                sys._mmr_debugpy_initialized = True
                _wait_flag = str(os.environ.get("MMR_DEBUGPY_WAIT", "")).strip().lower()
                if _wait_flag in ("1", "true", "yes", "on"):
                    print("[Debug] debugpy 远程调试已开启 (127.0.0.1:5679，阻塞等待模式)，请在 VSCode 中按 F5 附加连接...")
                    debugpy.wait_for_client()
                    print("[Debug] debugpy 远程调试器已连接成功！")
                else:
                    print("[Debug] debugpy 远程调试已开启 (127.0.0.1:5679，非阻塞模式)，游戏正常继续运行；可随时在 VSCode 中按 F5 附加。")
        except Exception:
            print("[Debug] debugpy 调试器启动失败:", traceback.format_exc())
'''
    if old_text.strip() == dynamic_code.strip():
        return f"[无需修改] {debug_py}"
    if not dry_run:
        debug_py.parent.mkdir(parents=True, exist_ok=True)
        debug_py.write_text(dynamic_code, encoding="utf-8")
    tag = "[预览]" if dry_run else "[已更新]"
    return f"{tag} {debug_py} -> 已更新为动态定位 .venv 与多开防冲突策略"


def sync_pyvenv_cfg(cfg: StudioConfig, dry_run: bool = False) -> str:
    """同步 .venv-3.14.3/pyvenv.cfg 到本机 32 位 Python 路径。"""
    pyvenv_cfg = cfg.venv_path / "pyvenv.cfg"
    if not pyvenv_cfg.is_file():
        return f"[跳过] 不存在: {pyvenv_cfg}"
    if not cfg.python32_dir or not (Path(cfg.python32_dir) / "python.exe").is_file():
        return "[跳过] 未配置有效的 32 位 Python 路径，未修改 pyvenv.cfg"

    py_home = str(Path(cfg.python32_dir).resolve())
    py_exe = str((Path(cfg.python32_dir) / "python.exe").resolve())
    venv_abs = str(cfg.venv_path.resolve())

    new_text = "\n".join(
        [
            f"home = {py_home}",
            "include-system-site-packages = false",
            "version = 3.14.3",
            f"executable = {py_exe}",
            f"command = {py_exe} -m venv {venv_abs}",
            "",
        ]
    )
    old_text = pyvenv_cfg.read_text(encoding="utf-8", errors="ignore")
    if old_text.strip() == new_text.strip():
        return f"[无需修改] {pyvenv_cfg}"
    if not dry_run:
        pyvenv_cfg.write_text(new_text, encoding="utf-8")
    tag = "[预览]" if dry_run else "[已更新]"
    return f"{tag} {pyvenv_cfg} -> home={py_home}"


def sync_all_paths(cfg: StudioConfig, dry_run: bool = False) -> List[str]:
    """一键同步全部路径与开关配置。"""
    results: List[str] = []
    results.append(sync_pyvenv_cfg(cfg, dry_run=dry_run))
    results.append(sync_debug_py(cfg.project_path, dry_run=dry_run))
    results.append(
        sync_war3map_file(
            cfg.project_path / "dist" / "war3map.py",
            cfg.project_path,
            cfg.enable_debug,
            cfg.enable_test,
            dry_run=dry_run,
        )
    )
    lni_war3map = cfg.map_lni_dir / "map" / "war3map.py"
    if lni_war3map.is_file():
        results.append(
            sync_war3map_file(
                lni_war3map,
                cfg.project_path,
                cfg.enable_debug,
                cfg.enable_test,
                dry_run=dry_run,
            )
        )
    return results
