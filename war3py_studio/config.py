"""配置管理与路径自动发现。"""

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Dict, List, Optional


def get_app_base_dir() -> Path:
    """获取程序基准目录（兼容 PyInstaller 单文件与源码运行）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def find_workspace_root(start: Optional[Path] = None) -> Path:
    """向上查找包含 tools/ 目录的工作区根目录。"""
    cur = (start or get_app_base_dir()).resolve()
    for candidate in [cur, *cur.parents]:
        if (candidate / "tools").is_dir() and (
            (candidate / "tools" / "ydwe").is_dir()
            or (candidate / "tools" / "w3x2lni").is_dir()
        ):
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
    """从 Windows 注册表自动探测 YDWEConfig 配置的魔兽争霸3 安装目录。"""
    if sys.platform != "win32":
        return ""
    try:
        import winreg
    except Exception:
        return ""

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
                        if p.is_dir() and ((p / "war3.exe").is_file() or (p / "Maps").is_dir() or (p / "Map").is_dir()):
                            return str(p)
                    except OSError:
                        continue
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
    """始终定位到软件固定自带的 tools 目录（优先同级 tools/，其次工作区 tools/）。"""
    app_dir = get_app_base_dir()
    if (app_dir / "tools").is_dir():
        return app_dir / "tools"
    ws = find_workspace_root()
    if (ws / "tools").is_dir():
        return ws / "tools"
    return app_dir.parent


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
        if d.is_dir() and (d / ".w3x").is_file() and d.name not in seen:
            seen.add(d.name)
            names.append(d.name)
    return names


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
    update_repo_url: str = "https://github.com/NameForTac/PYWAR3MACKER.git"
    update_branch: str = "main"
    recent_projects: List[str] = field(default_factory=list)
    workspace_maps: Dict[str, str] = field(default_factory=dict)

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
        """从注册表获取 KKWE 启动器（仅用于启动测试，不回退到自带 YDWE）。"""
        kp = self.kkwe_path
        return (kp / "bin" / "YDWEConfig.exe") if kp else Path("__MISSING_KKWE_LAUNCHER__.exe")

    @property
    def ydwe_exe(self) -> Path:
        """软件自带的 MemoryHack YDWE 编辑器。"""
        return self.tools_path / "ydwe" / "YDWE.exe"

    @property
    def ydwe_config_exe(self) -> Path:
        """软件自带的 YDWE 路径配置工具。"""
        return self.tools_path / "ydwe" / "bin" / "YDWEConfig.exe"

    @property
    def w2l_exe(self) -> Path:
        return self.tools_path / "w3x2lni" / "w2l.exe"

    @property
    def pakcrate_exe(self) -> Path:
        return self.tools_path / "pakcrate" / "pakcrate-runner.exe"

    @property
    def pakcrate_deps_dll(self) -> Path:
        return self.tools_path / "pakcrate" / "packer_deps.dll"

    @property
    def pakcrate_verify_py(self) -> Path:
        return self.tools_path / "pakcrate" / "verify_dist.py"

    @property
    def venv_path(self) -> Path:
        return self.project_path / ".venv-3.14.3"

    @property
    def map_w3x_path(self) -> Path:
        return self.project_path / "dist" / "maps" / f"{self.map_name}.w3x"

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


def get_config_file_path() -> Path:
    """持久化配置保存在软件包体内的 saver/ 文件夹（完全绿色自包含）。"""
    saver_dir = get_app_base_dir() / "saver"
    saver_dir.mkdir(parents=True, exist_ok=True)
    return saver_dir / "workspaces.toml"


def _toml_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def save_config(cfg: StudioConfig, path: Optional[Path] = None) -> Path:
    target = path or get_config_file_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    cfg.record_recent_project(cfg.project_dir, cfg.map_name)
    recent_toml = ",\n".join(f'    "{_toml_escape(p)}"' for p in cfg.recent_projects)
    lines = [
        "# War3Py Studio 持久化配置文件（含全部已记忆开发区）",
        f'project_dir = "{_toml_escape(cfg.project_dir)}"',
        f'tools_dir = "{_toml_escape(cfg.tools_dir)}"',
        f'map_name = "{_toml_escape(cfg.map_name)}"',
        f'python32_dir = "{_toml_escape(cfg.python32_dir)}"',
        f'war3_dir = "{_toml_escape(cfg.war3_dir)}"',
        f"enable_debug = {'true' if cfg.enable_debug else 'false'}",
        f"enable_test = {'true' if cfg.enable_test else 'false'}",
        f"auto_obj_before_run = {'true' if cfg.auto_obj_before_run else 'false'}",
        f"multiplayer_count = {max(2, min(12, int(cfg.multiplayer_count or 2)))}",
        f'update_repo_url = "{_toml_escape(cfg.update_repo_url)}"',
        f'update_branch = "{_toml_escape(cfg.update_branch or "main")}"',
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
    target.write_text("\n".join(lines), encoding="utf-8")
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
        if not isinstance(merged.get("workspace_maps"), dict):
            merged["workspace_maps"] = {}
        cfg = StudioConfig(**merged)
        # 始终自动矫正到当前软件固定自带的 tools 与内置 32位 Python 目录，避免搬家后读取旧路径
        bundled = resolve_bundled_tools_dir()
        if bundled.is_dir():
            cfg.tools_dir = str(bundled)
            bundled_py = bundled / "python314-32"
            if (bundled_py / "python.exe").is_file():
                cfg.python32_dir = str(bundled_py)
        if not cfg.war3_dir or not Path(cfg.war3_dir).is_dir():
            detected_war3 = detect_war3_dir()
            if detected_war3:
                cfg.war3_dir = detected_war3
        # KKWE 始终从系统注册表探测，不使用项目自带 YDWE
        cfg.kkwe_dir = detect_kkwe_dir()
        if source == legacy and not target.is_file():
            save_config(cfg, target)
        return cfg
    except Exception:
        return base
