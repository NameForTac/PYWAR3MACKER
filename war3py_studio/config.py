"""配置管理与路径自动发现。"""

from __future__ import annotations

import os
import re
import sys
import tomllib
import uuid
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def get_app_base_dir() -> Path:
    """获取程序基准目录（兼容 PyInstaller 单文件与源码运行）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def local_data_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "War3PyStudio"


def directory_writable(directory: Path) -> bool:
    try:
        if not os.access(directory, os.W_OK):
            return False
        # A single exclusive create avoids tempfile's Windows permission retries.
        probe = directory / f".war3py-{uuid.uuid4().hex}"
        with probe.open("xb"):
            pass
        probe.unlink()
        return True
    except OSError:
        return False


def is_installed_mode(app_dir: Optional[Path] = None) -> bool:
    base = app_dir or get_app_base_dir()
    return (base / ".installed").is_file() or not directory_writable(base)


def get_user_data_dir(app_dir: Optional[Path] = None) -> Path:
    base = app_dir or get_app_base_dir()
    saver = base / "saver"
    try:
        if not (base / ".use_appdata").exists() and directory_writable(base):
            saver.mkdir(exist_ok=True)
            if directory_writable(saver):
                return saver
    except OSError:
        pass
    saver = local_data_root() / "saver"
    saver.mkdir(parents=True, exist_ok=True)
    return saver


def find_workspace_root(start: Optional[Path] = None) -> Path:
    """定位包含完整运行工具链（python314-32 / runtime_sdk / w3pack）的根目录。"""
    cur = (start or get_app_base_dir()).resolve()
    for candidate in (cur, *cur.parents):
        if any((candidate / "tools" / name).is_dir() for name in ("python314-32", "runtime_sdk", "w3pack")):
            return candidate
    return cur


def detect_default_project(workspace: Path) -> Path:
    """在工作区中自动探测主项目目录。"""
    for child in sorted(workspace.iterdir()):
        if not child.is_dir():
            continue
        if child.name.lower() in {"tools", "archive", ".git", ".vscode"}:
            continue
        if (child / "dist").is_dir() or (child / "trigger").is_dir():
            return child
    return workspace


def detect_war3_dir() -> str:
    """自动探测魔兽争霸3 安装目录：优先环境变量/注册表，其次扫描常见绿色版盘符路径。"""
    def _is_valid_war3_dir(p: Path) -> bool:
        try:
            return p.is_dir() and (
                (p / "war3.exe").is_file()
                or (p / "War3.mpq").is_file()
                or (p / "War3x.mpq").is_file()
                or (p / "Maps").is_dir()
                or (p / "Map").is_dir()
            )
        except OSError:
            return False

    for env_key in ("WAR3_DIR", "WAR3PY_WAR3_DIR", "WARCRAFT3_DIR"):
        raw_env = os.environ.get(env_key, "").strip().strip('"')
        if raw_env:
            p_env = Path(raw_env)
            if _is_valid_war3_dir(p_env):
                return str(p_env)

    if sys.platform != "win32":
        return ""
    try:
        import winreg
    except Exception:
        winreg = None  # type: ignore[assignment]

    if winreg is not None:
        keys = [
            (winreg.HKEY_CURRENT_USER, r"Software\Blizzard Entertainment\Warcraft III"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Blizzard Entertainment\Warcraft III"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Blizzard Entertainment\Warcraft III"),
        ]
        for hive, subkey in keys:
            try:
                with winreg.OpenKey(hive, subkey) as k:
                    for val_name in ("InstallPath", "InstallPathX"):
                        try:
                            raw, _ = winreg.QueryValueEx(k, val_name)
                            p = Path(str(raw).strip())
                            if _is_valid_war3_dir(p):
                                return str(p)
                        except OSError:
                            continue
            except OSError:
                continue

    # 常见绿色版目录回退探测（仅检查浅层 1~2 级已知目录名，毫秒级完成）
    portable_hints = (
        Path(r"G:\War3_1.27a\Warcraft III Frozen Throne 1.27a publish"),
        Path(r"G:\War3_1.27a"),
        Path(r"D:\Warcraft III"),
        Path(r"E:\Warcraft III"),
        Path(r"F:\Warcraft III"),
        Path(r"G:\Warcraft III"),
        Path(r"C:\Warcraft III"),
        Path(r"C:\Program Files (x86)\Warcraft III"),
    )
    for cand in portable_hints:
        if _is_valid_war3_dir(cand):
            return str(cand)
        if cand.is_dir():
            try:
                for sub in cand.iterdir():
                    if sub.is_dir() and (sub / "War3x.mpq").is_file():
                        return str(sub)
            except OSError:
                continue
    return ""


def detect_python32_dir(tools_dir: Optional[Path] = None) -> str:
    """优先使用软件内置 tools/python314-32，其次回退探测本机 32 位 Python 3.14。"""
    bundled_root = tools_dir or resolve_bundled_tools_dir()
    bundled_py = bundled_root / "python314-32"
    if (bundled_py / "python.exe").is_file():
        return str(bundled_py)

    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(r"C:\Python\python-3.14.3-win32"),
        Path(r"C:\Python314-32"),
        Path(local_app) / "Programs" / "Python" / "Python314-32" if local_app else Path(),
        Path(r"C:\Program Files (x86)\Python314-32"),
    ]
    for c in candidates:
        if c and (c / "python.exe").is_file():
            return str(c)
    return ""


def detect_kkwe_dir() -> str:
    """从 Windows 注册表探测 KKWE 安装目录（仅返回存在 KKWE.exe 的有效目录，不回退到自带 YDWE）。"""
    if sys.platform != "win32":
        return ""
    try:
        import winreg
    except ImportError:
        return ""

    def _valid_kkwe_dir(candidate: Path) -> Optional[str]:
        try:
            if candidate.is_file() and candidate.name.lower() == "kkwe.exe":
                return str(candidate.parent)
            if candidate.is_dir() and (candidate / "KKWE.exe").is_file():
                return str(candidate)
        except OSError:
            return None
        return None

    def _extract_path_from_text(text: str) -> Optional[str]:
        s = text.strip().strip('"')
        low = s.lower()
        idx = low.find("kkwe.exe")
        if idx != -1:
            p = Path(s[: idx + len("kkwe.exe")].strip().strip('"'))
            return _valid_kkwe_dir(p)
        return _valid_kkwe_dir(Path(s))

    # 1. 常见 KKWE 注册表项
    direct_keys = [
        (winreg.HKEY_CURRENT_USER, r"Software\KKWE"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\KKWE"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\KKWE"),
    ]
    for hive, subkey in direct_keys:
        try:
            with winreg.OpenKey(hive, subkey) as k:
                for val_name in ("", "InstallPath", "InstallDir", "Path", "ExePath"):
                    try:
                        val, _ = winreg.QueryValueEx(k, val_name)
                        found = _extract_path_from_text(str(val))
                        if found:
                            return found
                    except OSError:
                        continue
        except OSError:
            continue

    # 2. 卸载信息 Uninstall 列表
    uninstall_roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, root_sub in uninstall_roots:
        try:
            with winreg.OpenKey(hive, root_sub) as rk:
                idx = 0
                while True:
                    try:
                        name = winreg.EnumKey(rk, idx)
                        idx += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(rk, name) as sk:
                            for field in ("InstallLocation", "DisplayIcon", "UninstallString"):
                                try:
                                    val, _ = winreg.QueryValueEx(sk, field)
                                    if "kkwe" in str(val).lower():
                                        found = _extract_path_from_text(str(val))
                                        if found:
                                            return found
                                except OSError:
                                    continue
                    except OSError:
                        continue
        except OSError:
            continue

    # 3. MuiCache / AppSwitched 运行记录（精确匹配真实存在的 KKWE.exe）
    cache_keys = [
        (winreg.HKEY_CURRENT_USER, r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache"),
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\FeatureUsage\AppSwitched"),
    ]
    for hive, subkey in cache_keys:
        try:
            with winreg.OpenKey(hive, subkey) as k:
                idx = 0
                while True:
                    try:
                        val_name, _val, _typ = winreg.EnumValue(k, idx)
                        idx += 1
                    except OSError:
                        break
                    if "kkwe.exe" in val_name.lower():
                        found = _extract_path_from_text(val_name)
                        if found:
                            return found
        except OSError:
            continue

    return ""


def resolve_bundled_tools_dir() -> Path:
    app_dir = get_app_base_dir()
    if getattr(sys, "frozen", False) and (app_dir / "tools").is_dir():
        return app_dir / "tools"
    return find_workspace_root(app_dir) / "tools"


def scan_project_maps(project_dir: Path) -> List[str]:
    """扫描项目 dist/maps 下可用的地图名（不含 .w3x 后缀与 _slk 产物）。"""
    maps_dir = project_dir / "dist" / "maps"
    names: List[str] = []
    if not maps_dir.is_dir():
        return names
    seen = set()
    for f in sorted(maps_dir.glob("*.w3x")):
        stem = f.stem
        if stem.endswith("_slk") or stem in seen:
            continue
        seen.add(stem)
        names.append(stem)
    for d in sorted(maps_dir.iterdir()):
        if d.is_dir() and (
            (d / ".w3pack.json").is_file()
            or (d / ".w3x").is_file()
            or (d / "map" / "war3map.w3e").is_file()
        ) and d.name not in seen:
            seen.add(d.name)
            names.append(d.name)
    return names


def resolve_open_target(raw_path: str | Path) -> Optional[Tuple[Path, str]]:
    if not str(raw_path).strip() or str(raw_path).replace("\\", "/").startswith("//"):
        return None
    try:
        path = Path(raw_path).resolve(strict=True)
        if path.as_posix().startswith("//"):
            return None
        if path.is_file():
            if path.suffix.lower() == ".w3x":
                parent = path.parent
                if parent.name.lower() == "maps" and parent.parent.name.lower() == "dist":
                    parent = parent.parent.parent
                return parent, path.stem
            if path.name.lower() != "project.toml":
                return None
            path = path.parent
        elif not path.is_dir() or not (
            (path / "project.toml").is_file() or (path / "dist" / "maps").is_dir()
        ):
            return None
        maps = scan_project_maps(path)
        return path, maps[0] if maps else ""
    except (OSError, RuntimeError, ValueError):
        return None


def _preferred_sdk(bundled: Path) -> Path:
    user = local_data_root() / "runtime_sdk"
    manifest = user / "abi_manifest.json"
    if not manifest.is_file():
        return bundled
    from .core.runtime_sdk_manifest import load_runtime_sdk_manifest, validate_runtime_sdk_manifest

    def version(value: str) -> tuple[int, ...]:
        if not re.fullmatch(r"v?[0-9]+(?:\.[0-9]+)*", value):
            raise ValueError("invalid SDK version")
        parts = list(map(int, value.lstrip("v").split(".")))
        while len(parts) > 1 and parts[-1] == 0:
            parts.pop()
        return tuple(parts)

    try:
        base = load_runtime_sdk_manifest(bundled / "abi_manifest.json")
        candidate = load_runtime_sdk_manifest(manifest)
        if version(candidate.sdk_version) <= version(base.sdk_version):
            return bundled
        report = validate_runtime_sdk_manifest(
            manifest, expected_abi=base.abi_version, require_binaries=True, verify_hashes=True
        )
        if report.ok and candidate.min_studio_abi <= base.abi_version:
            return user
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        pass
    return bundled


# 全局可自定义快捷键定义：(action_key, 中文名称, 默认组合键, 说明)
SHORTCUT_DEFS: Tuple[Tuple[str, str, str, str], ...] = (
    ("run_single", "单人启动测试", "F5", "使用 KKWE 启动当前地图进行单人测试"),
    ("run_multi", "本机多人测试", "Shift+F5", "启动本机多人联机房间测试"),
    ("save_page", "保存当前页", "Ctrl+S", "在物编编辑器或地形编辑器中保存修改到地图"),
    ("undo", "撤销操作", "Ctrl+Z", "撤销物编或地形编辑器的上一步改动"),
    ("redo", "重做操作", "Ctrl+Y", "重做已撤销的改动"),
    ("global_search", "物编全局秒搜", "Ctrl+P", "在物编页跨 7 大分类模糊搜索并跳转"),
    ("clear_log", "清空执行日志", "Ctrl+L", "清空项目工作台的实时执行日志"),
    ("open_settings", "打开系统设置", "Ctrl+,", "从任意界面快速打开系统设置中心"),
    ("delete_unit", "删除选中单位", "Delete", "在地形画布中删除当前选中的摆放单位"),
)

DEFAULT_SHORTCUTS: Dict[str, str] = {k: default for k, _lbl, default, _desc in SHORTCUT_DEFS}

_SPECIAL_KEY_TO_TK: Dict[str, str] = {
    ",": "comma",
    ".": "period",
    "/": "slash",
    ";": "semicolon",
    "'": "apostrophe",
    "[": "bracketleft",
    "]": "bracketright",
    "-": "minus",
    "=": "equal",
    "`": "grave",
    "\\": "backslash",
    "SPACE": "space",
    "ENTER": "Return",
    "RETURN": "Return",
    "ESC": "Escape",
    "ESCAPE": "Escape",
    "TAB": "Tab",
    "BACKSPACE": "BackSpace",
    "DELETE": "Delete",
    "DEL": "Delete",
    "INSERT": "Insert",
    "HOME": "Home",
    "END": "End",
    "PAGEUP": "Prior",
    "PAGEDOWN": "Next",
    "UP": "Up",
    "DOWN": "Down",
    "LEFT": "Left",
    "RIGHT": "Right",
}


def shortcut_to_tk_sequences(combo: str) -> List[str]:
    """将可读快捷键（如 `Ctrl+Shift+S`、`F5`、`Ctrl+,`）转为 Tk bind 事件序列列表。"""
    s = (combo or "").strip()
    if not s:
        return []
    parts = [p.strip() for p in s.split("+") if p.strip()]
    if not parts:
        return []
    mods: List[str] = []
    key_raw = parts[-1]
    for m in parts[:-1]:
        ml = m.lower()
        if ml in ("ctrl", "control"):
            if "Control" not in mods:
                mods.append("Control")
        elif ml == "shift":
            if "Shift" not in mods:
                mods.append("Shift")
        elif ml == "alt":
            if "Alt" not in mods:
                mods.append("Alt")

    ku = key_raw.upper()
    if ku in _SPECIAL_KEY_TO_TK:
        tk_keys = [_SPECIAL_KEY_TO_TK[ku]]
    elif len(key_raw) == 1 and key_raw.isalpha():
        # 同时绑定大小写以兼容 CapsLock 状态
        tk_keys = [key_raw.lower(), key_raw.upper()]
    elif ku.startswith("F") and ku[1:].isdigit():
        tk_keys = [ku]
    else:
        tk_keys = [key_raw]

    seqs: List[str] = []
    for k in tk_keys:
        seq = "<" + "-".join([*mods, k]) + ">"
        if seq not in seqs:
            seqs.append(seq)
    return seqs


@dataclass
class StudioConfig:
    """工具箱项目配置。"""

    project_dir: str = ""
    tools_dir: str = ""
    map_name: str = ""
    python32_dir: str = ""
    war3_dir: str = ""
    kkwe_dir: str = ""
    enable_debug: bool = True
    enable_test: bool = True
    auto_obj_before_run: bool = True
    multiplayer_count: int = 2
    auto_open_live_console: bool = True
    debug_bridge_port: int = 15679
    theme_palette: str = "blue"
    show_catgirl_bg: bool = True
    catgirl_opacity: float = 0.34
    custom_bg_workbench: str = ""
    custom_bg_objects: str = ""
    custom_bg_terrain: str = ""
    update_repo_url: str = "https://github.com/NameForTac/PYWAR3MACKER.git"
    update_branch: str = "main"
    recent_projects: List[str] = field(default_factory=list)
    workspace_maps: Dict[str, str] = field(default_factory=dict)
    shortcuts: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SHORTCUTS))
    extra_settings: Dict[str, Any] = field(default_factory=dict)
    sdk_update_url: str = ""
    release_manifest_url: str = "https://github.com/NameForTac/PYWAR3MACKER/releases/latest/download/latest.json"
    release_mirror_prefixes: List[str] = field(default_factory=lambda: [
        "https://ghfast.top/", "https://gh-proxy.com/",
    ])
    auto_check_updates: bool = True
    auto_bc_bake_on_pack: bool = True
    bc_replace_source_on_pack: bool = True

    @classmethod
    def default(cls) -> "StudioConfig":
        """首次启动默认保持项目目录与开发区列表为空，由用户选择或新建。"""
        tools = resolve_bundled_tools_dir()
        return cls(
            project_dir="",
            tools_dir=str(tools),
            map_name="",
            python32_dir=detect_python32_dir(tools),
            war3_dir=detect_war3_dir(),
            kkwe_dir=detect_kkwe_dir(),
            recent_projects=[],
            workspace_maps={},
        )

    def record_recent_project(self, path_str: str, map_name: Optional[str] = None) -> None:
        """持久化记忆所有开发区（不截断数量），自动忽略空路径或软件自身目录。"""
        cleaned = path_str.strip()
        if not cleaned:
            return
        try:
            p_res = Path(cleaned).resolve()
            app_res = get_app_base_dir().resolve()
            if p_res == app_res and not (p_res / "dist" / "maps").is_dir():
                return
        except OSError:
            pass
        items = [p for p in self.recent_projects if p.lower() != cleaned.lower()]
        items.insert(0, cleaned)
        self.recent_projects = items
        if map_name:
            for old_k in list(self.workspace_maps.keys()):
                if old_k.lower() == cleaned.lower() and old_k != cleaned:
                    del self.workspace_maps[old_k]
            self.workspace_maps[cleaned] = map_name.strip()

    def get_remembered_map(self, path_str: str) -> str:
        cleaned = path_str.strip().lower()
        for k, v in self.workspace_maps.items():
            if k.lower() == cleaned and v:
                return v
        return ""

    def remove_recent_project(self, path_str: str) -> None:
        cleaned = path_str.strip().lower()
        self.recent_projects = [p for p in self.recent_projects if p.lower() != cleaned]
        for k in list(self.workspace_maps.keys()):
            if k.lower() == cleaned:
                del self.workspace_maps[k]

    def prune_missing_projects(self) -> int:
        before = len(self.recent_projects)
        kept = [p for p in self.recent_projects if Path(p).is_dir()]
        kept_low = {p.lower() for p in kept}
        self.recent_projects = kept
        for k in list(self.workspace_maps.keys()):
            if k.lower() not in kept_low:
                del self.workspace_maps[k]
        return before - len(kept)

    @property
    def project_path(self) -> Path:
        return Path(self.project_dir)

    @property
    def tools_path(self) -> Path:
        return Path(self.tools_dir)

    @property
    def kkwe_path(self) -> Optional[Path]:
        if self.kkwe_dir and Path(self.kkwe_dir).is_dir():
            return Path(self.kkwe_dir)
        detected = detect_kkwe_dir()
        if detected:
            self.kkwe_dir = detected
            return Path(detected)
        return None

    @property
    def kkwe_launch_exe(self) -> Path:
        """从注册表获取本机 KKWE 启动器（仅用于启动测试）。"""
        kp = self.kkwe_path
        return (kp / "bin" / "YDWEConfig.exe") if kp else Path("__MISSING_KKWE_LAUNCHER__.exe")

    @property
    def w3pack_exe(self) -> Path:
        exe = self.tools_path / "w3pack" / "w3pack.exe"
        return exe if exe.is_file() else get_app_base_dir() / "tools" / "w3pack" / "w3pack.exe"

    @property
    def templates_dir(self) -> Path:
        local = get_app_base_dir() / "tools" / "templates"
        return local if local.is_dir() else self.tools_path / "templates"

    @property
    def w3pack_cache_dir(self) -> Path:
        return self.project_path / ".w3pack_cache"

    @property
    def w2l_exe(self) -> Path:
        return self.tools_path / "w3x2lni" / "w2l.exe"

    @property
    def runtime_sdk_dir(self) -> Path:
        env_dir = os.environ.get("WAR3PY_RUNTIME_SDK_DIR", "").strip()
        if env_dir:
            return Path(env_dir)
        sdk = self.tools_path / "runtime_sdk"
        if not (sdk / "abi_manifest.json").is_file() and not (sdk / "bin").is_dir():
            local = get_app_base_dir() / "tools" / "runtime_sdk"
            if (local / "abi_manifest.json").is_file():
                sdk = local
        return _preferred_sdk(sdk)

    @property
    def mmr_shader_cook_exe(self) -> Path:
        return self.runtime_sdk_dir / "bin" / "mmr_shader_cook.exe"

    @property
    def mmr_render_py(self) -> Path:
        return self.runtime_sdk_dir / "sdk" / "python" / "mmr_render.py"

    @property
    def runtime_sdk_manifest(self) -> Path:
        return self.runtime_sdk_dir / "abi_manifest.json"

    @property
    def mmr_engine_dll(self) -> Path:
        return self.runtime_sdk_dir / "bin" / "mmr_engine.dll"

    @property
    def mmr_boot_tga(self) -> Path:
        return self.runtime_sdk_dir / "bin" / "mmr_boot.tga"

    @property
    def mmr_boot_callback(self) -> Path:
        return self.runtime_sdk_dir / "bin" / "callback"

    @property
    def venv_path(self) -> Path:
        return self.project_path / ".venv-3.14.3"

    @property
    def map_w3x_path(self) -> Path:
        maps = self.project_path / "dist" / "maps"
        standalone = self.project_path / f"{self.map_name}.w3x"
        if not (maps / standalone.name).exists() and standalone.is_file():
            return standalone
        return maps / f"{self.map_name}.w3x"

    @property
    def map_slk_path(self) -> Path:
        return self.project_path / "dist" / "maps" / f"{self.map_name}_slk.w3x"

    @property
    def map_lni_dir(self) -> Path:
        return self.project_path / "dist" / "maps" / self.map_name

    @property
    def resources_dll_path(self) -> Path:
        return self.project_path / "dist" / "resources.dll"

    @property
    def release_dir(self) -> Path:
        return self.project_path / "release"


def get_writable_runtime_sdk_dir(cfg_or_dir: StudioConfig | Path) -> Path:
    override = os.environ.get("WAR3PY_RUNTIME_SDK_DIR", "").strip()
    if override:
        return Path(override)
    sdk = cfg_or_dir.runtime_sdk_dir if isinstance(cfg_or_dir, StudioConfig) else Path(cfg_or_dir)
    if directory_writable(sdk.parent) and (not sdk.exists() or directory_writable(sdk)):
        return sdk
    return local_data_root() / "runtime_sdk"


def get_config_file_path() -> Path:
    return get_user_data_dir() / "workspaces.toml"


def _toml_escape(value: str) -> str:
    out = []
    for ch in str(value):
        code = ord(ch)
        if ch == "\\": out.append("\\\\")
        elif ch == '"': out.append('\\"')
        elif ch == "\n": out.append("\\n")
        elif ch == "\r": out.append("\\r")
        elif ch == "\t": out.append("\\t")
        elif ch == "\b": out.append("\\b")
        elif ch == "\f": out.append("\\f")
        elif code < 0x20: out.append(f"\\u{code:04x}")
        else: out.append(ch)
    return "".join(out)


def save_config(cfg: StudioConfig, path: Optional[Path] = None) -> Path:
    target = path or get_config_file_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    cfg.record_recent_project(cfg.project_dir, cfg.map_name)
    recent_toml = ",\n".join(f'    "{_toml_escape(p)}"' for p in cfg.recent_projects)
    mirrors = ", ".join(f'"{_toml_escape(p)}"' for p in cfg.release_mirror_prefixes)
    lines = [
        "# War3Py Studio 持久化配置文件（含全部已记忆开发区）",
        f'project_dir = "{_toml_escape(cfg.project_dir)}"',
        f'tools_dir = "{_toml_escape(cfg.tools_dir)}"',
        f'map_name = "{_toml_escape(cfg.map_name)}"',
        f'python32_dir = "{_toml_escape(cfg.python32_dir)}"',
        f'war3_dir = "{_toml_escape(cfg.war3_dir)}"',
        f'kkwe_dir = "{_toml_escape(cfg.kkwe_dir)}"',
        f"enable_debug = {'true' if cfg.enable_debug else 'false'}",
        f"enable_test = {'true' if cfg.enable_test else 'false'}",
        f"auto_obj_before_run = {'true' if cfg.auto_obj_before_run else 'false'}",
        f"auto_bc_bake_on_pack = {'true' if cfg.auto_bc_bake_on_pack else 'false'}",
        f"bc_replace_source_on_pack = {'true' if cfg.bc_replace_source_on_pack else 'false'}",
        f"multiplayer_count = {max(2, min(12, int(cfg.multiplayer_count or 2)))}",
        f"auto_open_live_console = {'true' if cfg.auto_open_live_console else 'false'}",
        f"debug_bridge_port = {max(1024, min(65535, int(cfg.debug_bridge_port or 15679)))}",
        f'theme_palette = "{_toml_escape(cfg.theme_palette or "blue")}"',
        f"show_catgirl_bg = {'true' if cfg.show_catgirl_bg else 'false'}",
        f"catgirl_opacity = {max(0.08, min(0.75, float(cfg.catgirl_opacity or 0.34))):.2f}",
        f'custom_bg_workbench = "{_toml_escape(cfg.custom_bg_workbench)}"',
        f'custom_bg_objects = "{_toml_escape(cfg.custom_bg_objects)}"',
        f'custom_bg_terrain = "{_toml_escape(cfg.custom_bg_terrain)}"',
        f'update_repo_url = "{_toml_escape(cfg.update_repo_url)}"',
        f'update_branch = "{_toml_escape(cfg.update_branch or "main")}"',
        f'sdk_update_url = "{_toml_escape(cfg.sdk_update_url)}"',
        f'release_manifest_url = "{_toml_escape(cfg.release_manifest_url)}"',
        f"release_mirror_prefixes = [{mirrors}]",
        f"auto_check_updates = {str(cfg.auto_check_updates).lower()}",
        "recent_projects = [",
        recent_toml,
        "]",
        "",
        "[workspace_maps]",
    ]
    for ws_path, m_name in cfg.workspace_maps.items():
        if ws_path and m_name:
            lines.append(f'"{_toml_escape(ws_path)}" = "{_toml_escape(m_name)}"')
    lines.append("")
    lines.append("[shortcuts]")
    merged_sc = dict(DEFAULT_SHORTCUTS)
    merged_sc.update(cfg.shortcuts or {})
    for sk, sv in merged_sc.items():
        if sk:
            lines.append(f'"{_toml_escape(str(sk))}" = "{_toml_escape(str(sv))}"')
    lines.append("")
    lines.append("[extra_settings]")
    for ek, ev in (cfg.extra_settings or {}).items():
        if not ek:
            continue
        k_esc = _toml_escape(str(ek))
        if isinstance(ev, bool):
            lines.append(f'"{k_esc}" = {"true" if ev else "false"}')
        elif isinstance(ev, (int, float)):
            lines.append(f'"{k_esc}" = {ev}')
        else:
            lines.append(f'"{k_esc}" = "{_toml_escape(str(ev))}"')
    lines.append("")
    tmp_target = target.with_suffix(target.suffix + ".tmp")
    tmp_target.write_text("\n".join(lines), encoding="utf-8")
    tmp_target.replace(target)
    return target


def load_config(path: Optional[Path] = None) -> StudioConfig:
    target = path or get_config_file_path()
    legacy = get_app_base_dir() / "war3py.toml"
    base = StudioConfig.default()

    # 若持久化目录尚无配置，尝试从旧版程序同级目录迁移
    source = target if target.is_file() else (legacy if legacy.is_file() else None)
    if source is None:
        return base
    try:
        data = tomllib.loads(source.read_text(encoding="utf-8"))
        valid_keys = asdict(base).keys()
        merged = {k: data.get(k, getattr(base, k)) for k in valid_keys}
        for key in ("auto_bc_bake_on_pack", "bc_replace_source_on_pack"):
            if not isinstance(merged[key], bool):
                merged[key] = getattr(base, key)
        prefixes = merged["release_mirror_prefixes"]
        if not isinstance(prefixes, list) or not all(isinstance(p, str) for p in prefixes):
            merged["release_mirror_prefixes"] = base.release_mirror_prefixes
        if not isinstance(merged["release_manifest_url"], str):
            merged["release_manifest_url"] = base.release_manifest_url
        if not isinstance(merged["auto_check_updates"], bool):
            merged["auto_check_updates"] = base.auto_check_updates
        if not isinstance(merged.get("workspace_maps"), dict):
            merged["workspace_maps"] = {}
        raw_sc = merged.get("shortcuts")
        sc_clean = dict(DEFAULT_SHORTCUTS)
        if isinstance(raw_sc, dict):
            for k, v in raw_sc.items():
                if isinstance(k, str) and isinstance(v, str):
                    sc_clean[k] = v.strip()
        merged["shortcuts"] = sc_clean
        if not isinstance(merged.get("extra_settings"), dict):
            merged["extra_settings"] = {}
        cfg = StudioConfig(**merged)
        # 始终自动矫正到当前软件固定自带的 tools 与内置 32位 Python 目录，避免搬家后读取旧路径
        bundled = resolve_bundled_tools_dir()
        if bundled.is_dir():
            cfg.tools_dir = str(bundled)
            bundled_py = bundled / "python314-32"
            if (not cfg.python32_dir or not (Path(cfg.python32_dir) / "python.exe").is_file()) and (
                bundled_py / "python.exe"
            ).is_file():
                cfg.python32_dir = str(bundled_py)
        if not cfg.war3_dir or not Path(cfg.war3_dir).is_dir():
            detected_war3 = detect_war3_dir()
            if detected_war3:
                cfg.war3_dir = detected_war3
        # KKWE 优先保留用户手动配置的有效目录，否则从系统注册表探测
        if not cfg.kkwe_dir or not (Path(cfg.kkwe_dir) / "KKWE.exe").is_file():
            cfg.kkwe_dir = detect_kkwe_dir()
        if source == legacy and not target.is_file():
            save_config(cfg, target)
        return cfg
    except Exception:
        return base
