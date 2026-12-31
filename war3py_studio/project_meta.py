"""项目级地图完整信息（project.toml）管理与 w3i.ini / war3map.j 双向同步。"""

from __future__ import annotations

import re
import shutil
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# 项目四大标准工作分区：(key, 中文名称, 默认相对路径, 说明)
PROJECT_ZONES: Tuple[Tuple[str, str, str, str], ...] = (
    ("design", "策划区", "design", "策划文档、系统设计、数值公式与版本规划"),
    ("tables", "表格区", "tables", "策划数值配表（支持 .xlsx / .csv，解析后输出到 src/data）"),
    ("assets", "美术区", "assets", "模型、贴图、图标、音效与 UI 资源（按魔兽导入路径摆放）"),
    ("code", "代码区", "src", "Python 触发器、核心框架与业务逻辑代码"),
)

ZONE_SUBDIRS: Dict[str, Tuple[str, ...]] = {
    "design": ("系统设计", "数值设定", "剧情与关卡"),
    "tables": (),
    "assets": ("ReplaceableTextures/CommandButtons", "Models", "Textures", "Sound", "UI"),
    "code": ("trigger/初始化", "data"),
}

# 魔兽争霸3 经典 12 玩家颜色 (slot 0..11)
WAR3_PLAYER_COLORS: Tuple[str, ...] = (
    "#FF0303",  # 1 红
    "#0042FF",  # 2 蓝
    "#1CE6B9",  # 3 青
    "#540081",  # 4 紫
    "#FFFC00",  # 5 黄
    "#FE8A0E",  # 6 橙
    "#20C000",  # 7 绿
    "#E55BB0",  # 8 粉
    "#959697",  # 9 灰
    "#7EBFF1",  # 10 浅蓝
    "#106246",  # 11 深绿
    "#4E2A04",  # 12 棕
)

RACE_LABELS: Dict[int, str] = {
    1: "人族",
    2: "兽族",
    3: "不死族",
    4: "暗夜精灵族",
    0: "可选",
}
RACE_NAME_TO_ID: Dict[str, int] = {v: k for k, v in RACE_LABELS.items()}

CONTROLLER_LABELS: Dict[int, str] = {
    0: "没有",
    1: "用户",
    2: "电脑",
    3: "中立",
    4: "可营救",
}
CONTROLLER_NAME_TO_ID: Dict[str, int] = {v: k for k, v in CONTROLLER_LABELS.items()}

FOG_STYLE_LABELS: Dict[int, str] = {
    0: "直线",
    1: "指数 1",
    2: "指数 2",
}
FOG_STYLE_NAME_TO_ID: Dict[str, int] = {v: k for k, v in FOG_STYLE_LABELS.items()}

GAME_DATA_SET_LABELS: Dict[int, str] = {
    0: "默认",
    1: "自定义 (混乱之治)",
    2: "对战地图 (冰封王座)",
}
GAME_DATA_SET_NAME_TO_ID: Dict[str, int] = {v: k for k, v in GAME_DATA_SET_LABELS.items()}

WEATHER_PRESETS: Tuple[Tuple[str, str], ...] = (
    ("RAhr", "白杨谷大雨"),
    ("RAlr", "白杨谷小雨"),
    ("RLhr", "洛丹伦大雨"),
    ("RLlr", "洛丹伦小雨"),
    ("SNbs", "诺森德暴雪"),
    ("SNhs", "诺森德大雪"),
    ("SNls", "诺森德小雪"),
    ("MEds", "达拉然护盾"),
    ("FDgh", "地下城绿雾(浓)"),
    ("FDrh", "地下城红雾(浓)"),
    ("FDwh", "地下城白雾(浓)"),
    ("WOcw", "外域寒风"),
    ("LRaa", "阳光射线"),
)

LIGHTING_PRESETS: Tuple[Tuple[str, str], ...] = (
    ("L", "洛丹伦(夏)"),
    ("F", "洛丹伦(秋)"),
    ("W", "洛丹伦(冬)"),
    ("A", "灰谷"),
    ("B", "贫瘠之地"),
    ("Y", "城市"),
    ("X", "达拉然"),
    ("D", "地下城"),
    ("C", "费伍德"),
    ("I", "冰冠冰川"),
    ("O", "外域"),
    ("Z", "沉没废墟"),
    ("V", "村庄"),
)

SOUND_ENV_PRESETS: Tuple[str, ...] = (
    "Default",
    "山峰",
    "城市",
    "森林",
    "地下城",
    "冰川",
    "洛丹伦",
)

CAMPAIGN_LOADING_SCREENS: Tuple[Tuple[int, str], ...] = (
    (0, "教程01"),
    (1, "教程02"),
    (2, "人族01"),
    (3, "人族02"),
    (4, "人族03"),
    (5, "人族04"),
    (6, "不死01"),
    (7, "不死02"),
    (8, "不死03"),
    (9, "兽族01"),
    (10, "兽族02"),
    (11, "兽族03"),
    (12, "暗夜01"),
    (13, "暗夜02"),
    (14, "暗夜03"),
)

DEFAULT_SKIN_ENTRIES: Tuple[Tuple[str, str], ...] = (
    ("MapLoadBtn", r"UI\BTNTest.mdl"),
    ("MapLoadBg", r"UI\Glues\MapLoadScreen\MapLoadScreen.mdl"),
    ("LoadingProgressBar", r"UI\Glues\Loading\LoadBar\LoadBar.mdl"),
    ("LoadingMeleeBackground", r"UI\Glues\Loading\Multiplayer\Load-Multiplayer-Random.mdl"),
    ("BountyArt", r"UI\Feedback\GoldCredit\GoldCredit.mdl"),
    ("RallyIndicatorDst", r"UI\Feedback\RallyPoint\RallyPoint.mdl"),
    ("ScoreScreenVictory_V1", r"UI\Glues\ScoreScreen\ScoreScreen-HumanVictoryExpansion\ScoreScreen-HumanVictoryExpansion.mdl"),
    ("ScoreScreenDefeat", r"UI\Glues\ScoreScreen\ScoreScreen-Defeat\ScoreScreen-Defeat.mdl"),
    ("BuildTimeIndicator", r"UI\Feedback\BuildProgressBar\BuildProgressBar.mdl"),
    ("ProgressBarConsole", r"UI\Feedback\ProgressBar\TimerBar.mdl"),
    ("XpBarConsole", r"UI\Feedback\XpBar\XpBarConsole.mdl"),
    ("ManaBarConsole", r"UI\Feedback\ManaBarConsole\ManaBarConsole.mdl"),
    ("ManaBarConsoleSmall", r"UI\Feedback\ManaBarConsoleSmall\ManaBarConsoleSmall.mdl"),
    ("HpBarConsole", r"UI\Feedback\HpBarConsole\HpBarConsole.mdl"),
    ("HpBarConsoleSmall", r"UI\Feedback\HpBarConsoleSmall\HPBarConsoleSmall.mdl"),
    ("AllyDialogButton", r"UI\Buttons\UI_Human_AllyButton\UI_Human_AllyButton.mdl"),
    ("AllyDialogBackground", r"UI\Menu\UI_Human_AllyBack\UI_Human_AllyBack.mdl"),
    ("AllyDialogCheckbox", r"UI\Buttons\UI_Human_AllyCheckbox\UI_Human_AllyCheckbox.mdl"),
    ("WaypointIndicator", r"UI\Feedback\RallyPoint\RallyPoint.mdl"),
    ("CommandButtonMDL", r"UI\Buttons\BTNCommand\BTNCommand.mdl"),
    ("CommandButtonCooldown", r"UI\Feedback\Cooldown\UI-Cooldown-Indicator.mdl"),
    ("CommandButtonAutocast", r"UI\Feedback\Autocast\UI-ModalButtonOn.mdl"),
    ("TargetUnitConfirm", r"UI\Feedback\Target\Target.mdl"),
    ("TargetPointConfirm", r"UI\Feedback\Confirmation\Confirmation.mdl"),
    ("TargetPreSelect", r"UI\Feedback\TargetPreSelected\TargetPreSelected.mdl"),
    ("QuestChangedParticles", r"UI\Feedback\QuestButton\UI-QuestButtonOn.mdl"),
    ("MinimapSprite", r"UI\MiniMap\MiniMapIcon\MinimapUnitIcon.mdl"),
    ("MinimapWaypoint", r"UI\Minimap\Minimap-Waypoint.mdl"),
    ("MinimapItem", r"UI\Minimap\Minimap-Item.mdl"),
    ("MinimapHero", r"UI\Minimap\Minimap-Hero.mdl"),
    ("MinimapIndicator", r"UI\Minimap\Minimap-Ping.mdl"),
    ("ConsoleInventoryCoverTexture", r"UI\Console\Human\HumanUITile-InventoryCover.blp"),
    ("Cursor", r"UI\Cursor\HumanCursor.blp"),
    ("GoldIcon", r"UI\Feedback\Resources\ResourceGold.blp"),
    ("LumberIcon", r"UI\Feedback\Resources\ResourceLumber.blp"),
    ("SupplyIcon", r"UI\Feedback\Resources\ResourceSupply.blp"),
)


@dataclass
class PlayerSlot:
    """单个玩家槽位（slot 为 0..11，对应玩家 1..12）。"""

    slot: int
    name: str = ""
    race: int = 1
    controller: int = 0
    fixed_start: bool = False
    start_x: float = 0.0
    start_y: float = 0.0

    def __post_init__(self) -> None:
        if not self.name:
            self.name = f"玩家 {self.slot + 1}"


@dataclass
class TeamSlot:
    """单个队伍定义（players 为 1-based 玩家编号列表 1..12）。"""

    name: str = "队伍 1"
    players: List[int] = field(default_factory=list)
    allied: bool = False
    allied_victory: bool = False
    share_vision: bool = False
    share_unit_control: bool = False
    share_adv_control: bool = False


def default_player_slots() -> List[PlayerSlot]:
    """默认 12 玩家槽位（与魔兽世界编辑器新建地图默认设置一致）。"""
    default_races = (1, 2, 3, 4, 1, 2, 3, 4, 1, 2, 3, 4)
    return [
        PlayerSlot(
            slot=i,
            name=f"玩家 {i + 1}",
            race=default_races[i],
            controller=1 if i == 0 else 0,
            fixed_start=False,
        )
        for i in range(12)
    ]


def default_team_slots() -> List[TeamSlot]:
    return [TeamSlot(name="队伍 1", players=[1])]


def resolve_zone_dir(project_dir: Path, zone_key: str) -> Path:
    """解析项目指定分区目录路径（兼容老项目的根目录代码布局）。"""
    default_rel = dict((k, rel) for k, _, rel, _ in PROJECT_ZONES).get(zone_key, zone_key)
    toml_path = project_dir / "project.toml"
    if toml_path.is_file():
        try:
            data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
            zones = data.get("zones", {})
            if isinstance(zones, dict) and zone_key in zones and str(zones[zone_key]).strip():
                return project_dir / str(zones[zone_key]).strip()
        except Exception:
            pass
    if zone_key == "code" and not (project_dir / "src").is_dir() and (project_dir / "trigger").is_dir():
        return project_dir
    return project_dir / default_rel


def ensure_project_zones(
    project_dir: Path,
    zone_keys: Optional[List[str]] = None,
    template_base: Optional[Path] = None,
) -> List[str]:
    """确保项目具备四大标准工作分区及基础子目录，返回本次新建的目录列表。"""
    created: List[str] = []
    targets = zone_keys or [k for k, _, _, _ in PROJECT_ZONES]
    for key in targets:
        zdir = resolve_zone_dir(project_dir, key)
        if not zdir.is_dir():
            zdir.mkdir(parents=True, exist_ok=True)
            created.append(str(zdir.relative_to(project_dir)))
        for sub in ZONE_SUBDIRS.get(key, ()):
            sdir = zdir / sub
            if not sdir.is_dir():
                sdir.mkdir(parents=True, exist_ok=True)
        if template_base and template_base.is_dir():
            tpl_zone = template_base / key
            if tpl_zone.is_dir():
                for doc_name in ("README.md", "README.txt", "版本规划.md"):
                    src_doc = tpl_zone / doc_name
                    dst_doc = zdir / doc_name
                    if src_doc.is_file() and not dst_doc.is_file():
                        shutil.copy2(src_doc, dst_doc)
    return created


@dataclass
class ProjectMeta:
    """单个地图项目的完整配置信息（基本信息、版本号、载入图、地图选项、迷雾环境、12玩家属性、队伍与游戏界面）。"""

    real_name: str = "War3Py Map"
    version: str = "1.0.000"
    auto_bump_version: bool = True
    author: str = "War3Py Studio"
    players: str = "1-4"
    description: str = ""
    script_runtime: str = "python314"
    target_platform: str = "standalone_127a"  # standalone_127a | kk_platform
    # 载入画面
    loading_mode: str = "default"  # default | campaign | custom
    loading_index: int = -1
    loading_title: str = ""
    loading_subtitle: str = ""
    loading_text: str = ""
    loading_path: str = ""
    # 地图常用选项
    custom_forces: bool = False
    fixed_player_settings: bool = False
    hide_minimap: bool = False
    masked_areas_partially_visible: bool = True
    show_water_waves_cliff: bool = True
    show_water_waves_rolling: bool = True
    use_item_classification: bool = False
    game_data_set: int = 2
    # 地形迷雾
    use_terrain_fog: bool = False
    fog_style: int = 0
    fog_z_start: float = 3000.0
    fog_z_end: float = 5000.0
    fog_density: float = 0.5
    fog_color: Tuple[int, int, int, int] = (0, 0, 0, 255)
    # 环境（气候 / 音效 / 光照 / 水色）
    use_global_weather: bool = False
    global_weather: str = "RAhr"
    use_custom_sound_env: bool = False
    sound_env: str = ""
    use_custom_light_env: bool = False
    light_env: str = "L"
    use_water_color: bool = False
    water_color: Tuple[int, int, int, int] = (255, 255, 255, 255)
    # 玩家与队伍
    player_slots: List[PlayerSlot] = field(default_factory=default_player_slots)
    team_slots: List[TeamSlot] = field(default_factory=default_team_slots)
    # 游戏界面 (war3mapSkin.txt)
    use_custom_skin: bool = False
    custom_skin: Dict[str, str] = field(default_factory=dict)
    engine_sdk_version: str = ""
    engine_sdk_sha256: str = ""

    def __post_init__(self) -> None:
        if self.script_runtime not in ("python314", "lua551"):
            raise ValueError("script_runtime must be python314 or lua551")
        if self.target_platform not in ("standalone_127a", "kk_platform"):
            raise ValueError("target_platform must be standalone_127a or kk_platform")


def bump_version(version: str, part: str = "patch") -> str:
    """自动滚动语义化版本号，保留前导零宽度（例如 1.0.000 -> 1.0.001，v1.0.009 -> v1.0.010）。"""
    raw = (version or "").strip()
    if not raw:
        return "1.0.001"
    prefix = ""
    if raw[0] in ("v", "V"):
        prefix, raw = raw[0], raw[1:]
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?(.*)$", raw)
    if not m:
        return f"{prefix}1.0.001"
    major = int(m.group(1))
    minor_s, patch_s, suffix = m.group(2), m.group(3), m.group(4) or ""
    minor_w = len(minor_s) if minor_s is not None else 0
    patch_w = len(patch_s) if patch_s is not None else 0

    if part == "major":
        major += 1
        minor = 0 if minor_s is not None else None
        patch = 0 if patch_s is not None else None
    elif part == "minor":
        minor = (int(minor_s) if minor_s is not None else 0) + 1
        patch = 0 if patch_s is not None else None
    else:
        if patch_s is not None:
            minor = int(minor_s or 0)
            patch = int(patch_s) + 1
        elif minor_s is not None:
            minor = int(minor_s) + 1
            patch = None
        else:
            major += 1
            minor = None
            patch = None

    parts = [str(major)]
    if minor is not None:
        parts.append(f"{minor:0{minor_w}d}" if minor_w > 1 else str(minor))
    if patch is not None:
        parts.append(f"{patch:0{patch_w}d}" if patch_w > 1 else str(patch))
    return f"{prefix}{'.'.join(parts)}{suffix}"


def format_versioned_name(real_name: str, version: str) -> str:
    """将版本号拼接到地图展示名末尾（若已有 vX.Y.Z 则替换，避免重复叠加）。"""
    ver = (version or "").strip().lstrip("vV")
    if not ver:
        return real_name
    cleaned = re.sub(r"\s+[vV]\d+(?:\.\d+)*\s*$", "", real_name).strip()
    return f"{cleaned} v{ver}"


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


def _ini_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\r\n", "\\n").replace("\n", "\\n")
    return f'"{escaped}"'


def _read_w3i_section(w3i_text: str, section: str) -> str:
    sec_pat = re.compile(rf"\[{re.escape(section)}\](.*?)(?=\n\[|\Z)", re.DOTALL)
    m = sec_pat.search(w3i_text)
    return m.group(1) if m else ""


def _read_w3i_field(w3i_text: str, section: str, key: str) -> str:
    body = _read_w3i_section(w3i_text, section)
    if not body:
        return ""
    m_key = re.search(rf'(?m)^\s*{re.escape(key)}\s*=\s*"([^"]*)"', body)
    return m_key.group(1) if m_key else ""


def _read_w3i_int(w3i_text: str, section: str, key: str, default: int = 0) -> int:
    body = _read_w3i_section(w3i_text, section)
    if not body:
        return default
    m_key = re.search(rf"(?m)^\s*{re.escape(key)}\s*=\s*(-?\d+)", body)
    return int(m_key.group(1)) if m_key else default


def _read_w3i_int_list(w3i_text: str, section: str, key: str) -> List[int]:
    body = _read_w3i_section(w3i_text, section)
    if not body:
        return []
    m_key = re.search(rf"(?m)^\s*{re.escape(key)}\s*=\s*\{{([^}}]*)\}}", body)
    if not m_key:
        return []
    return [int(x) for x in re.findall(r"-?\d+", m_key.group(1))]


def _read_w3i_float_pair(w3i_text: str, section: str, key: str) -> Tuple[float, float]:
    body = _read_w3i_section(w3i_text, section)
    if not body:
        return (0.0, 0.0)
    m_key = re.search(rf"(?m)^\s*{re.escape(key)}\s*=\s*\{{([^}}]*)\}}", body)
    if not m_key:
        return (0.0, 0.0)
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", m_key.group(1))]
    return (nums[0], nums[1]) if len(nums) >= 2 else (0.0, 0.0)


def _replace_w3i_field(w3i_text: str, section: str, key: str, value: str, quoted_val: bool = True) -> str:
    sec_pat = re.compile(rf"(\[{re.escape(section)}\])(.*?)(?=\n\[|\Z)", re.DOTALL)
    m_sec = sec_pat.search(w3i_text)
    if not m_sec:
        return w3i_text
    head, body = m_sec.group(1), m_sec.group(2)
    key_pat = re.compile(rf"(?m)^([ \t]*{re.escape(key)}\s*=\s*).*$")
    rendered = _ini_quote(value) if quoted_val else value
    if key_pat.search(body):
        new_body = key_pat.sub(lambda m: f"{m.group(1)}{rendered}", body, count=1)
    else:
        new_body = body.rstrip("\r\n") + f"\n{key} = {rendered}\n"
    return w3i_text[: m_sec.start()] + head + new_body + w3i_text[m_sec.end() :]


def _read_w3i_float(w3i_text: str, section: str, key: str, default: float = 0.0) -> float:
    body = _read_w3i_section(w3i_text, section)
    if not body:
        return default
    m_key = re.search(rf"(?m)^\s*{re.escape(key)}\s*=\s*(-?\d+(?:\.\d+)?)", body)
    return float(m_key.group(1)) if m_key else default


def _read_w3i_rgba(w3i_text: str, section: str, key: str, default: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
    vals = _read_w3i_int_list(w3i_text, section, key)
    if len(vals) >= 4:
        return (vals[0], vals[1], vals[2], vals[3])
    if len(vals) == 3:
        return (vals[0], vals[1], vals[2], 255)
    return default


def _parse_skin_txt(skin_path: Path) -> Dict[str, str]:
    """读取 Lni 目录 map/war3mapSkin.txt 中的键值对。"""
    if not skin_path.is_file():
        return {}
    result: Dict[str, str] = {}
    for line in skin_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("[") or s.startswith("//") or s.startswith(";"):
            continue
        if "=" in s:
            k, v = s.split("=", 1)
            k = k.strip()
            if k:
                result[k] = v.strip()
    return result


def _write_skin_txt(skin_path: Path, use_custom_skin: bool, entries: Dict[str, str]) -> str:
    if not use_custom_skin or not entries:
        if skin_path.is_file():
            skin_path.unlink()
            return "已移除自定义游戏界面 war3mapSkin.txt"
        return ""
    lines = ["[CustomSkin]"]
    for k in sorted(entries.keys()):
        lines.append(f"{k}={entries[k]}")
    skin_path.parent.mkdir(parents=True, exist_ok=True)
    skin_path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return f"已同步 {len(entries)} 项自定义游戏界面至 war3mapSkin.txt"


def _parse_w3i_players_and_teams(w3i_text: str) -> Tuple[List[PlayerSlot], List[TeamSlot]]:
    slots = default_player_slots()
    # 先全设为未启用，再按 w3i 中实际存在的玩家填充
    for s in slots:
        s.controller = 0

    count = _read_w3i_int(w3i_text, "玩家", "玩家数量", 0)
    for idx in range(1, count + 1):
        sec = f"玩家{idx}"
        if not _read_w3i_section(w3i_text, sec):
            continue
        p_id = _read_w3i_int(w3i_text, sec, "玩家", idx - 1)
        if 0 <= p_id < 12:
            sx, sy = _read_w3i_float_pair(w3i_text, sec, "出生点")
            slots[p_id] = PlayerSlot(
                slot=p_id,
                name=_read_w3i_field(w3i_text, sec, "名字") or f"玩家 {p_id + 1}",
                race=_read_w3i_int(w3i_text, sec, "种族", 1),
                controller=_read_w3i_int(w3i_text, sec, "类型", 1),
                fixed_start=bool(_read_w3i_int(w3i_text, sec, "修正出生点", 0)),
                start_x=sx,
                start_y=sy,
            )
    if all(s.controller == 0 for s in slots):
        slots[0].controller = 1

    teams: List[TeamSlot] = []
    t_count = _read_w3i_int(w3i_text, "队伍", "队伍数量", 0)
    for idx in range(1, t_count + 1):
        sec = f"队伍{idx}"
        if not _read_w3i_section(w3i_text, sec):
            continue
        teams.append(
            TeamSlot(
                name=_read_w3i_field(w3i_text, sec, "队伍名称") or f"队伍 {idx}",
                players=_read_w3i_int_list(w3i_text, sec, "玩家列表"),
                allied=bool(_read_w3i_int(w3i_text, sec, "结盟", 0)),
                allied_victory=bool(_read_w3i_int(w3i_text, sec, "结盟胜利", 0)),
                share_vision=bool(_read_w3i_int(w3i_text, sec, "共享视野", 0)),
                share_unit_control=bool(_read_w3i_int(w3i_text, sec, "共享单位控制", 0)),
                share_adv_control=bool(_read_w3i_int(w3i_text, sec, "共享高级单位设置", 0)),
            )
        )
    if not teams:
        teams = default_team_slots()
    return slots, teams


def load_project_meta(project_dir: Path, lni_dir: Optional[Path] = None, default_name: str = "War3Py Map") -> ProjectMeta:
    """读取项目 project.toml，并与 Lni 的 w3i.ini / war3mapSkin.txt 互补缺省字段。"""
    w3i_text = ""
    skin_from_lni: Dict[str, str] = {}
    if lni_dir:
        if (lni_dir / "table" / "w3i.ini").is_file():
            w3i_text = (lni_dir / "table" / "w3i.ini").read_text(encoding="utf-8", errors="ignore")
        elif (lni_dir / "map" / "war3map.w3i").is_file():
            try:
                from .w3i_binary import load_w3i
                wi = load_w3i(lni_dir / "map" / "war3map.w3i")
                w3i_text = "[地图]\n地图名称 = \"" + wi.map_name + "\"\n作者名字 = \"" + wi.author + "\"\n推荐玩家 = \"" + wi.recommended_players + "\"\n地图描述 = \"" + wi.description + "\"\n"
            except Exception:
                w3i_text = ""
        for cand_name in ("war3mapSkin.txt", "war3mapskin.txt"):
            sp = lni_dir / "map" / cand_name
            if sp.is_file():
                skin_from_lni = _parse_skin_txt(sp)
                break

    w3i_players, w3i_teams = _parse_w3i_players_and_teams(w3i_text) if w3i_text else (
        default_player_slots(),
        default_team_slots(),
    )

    def _rgba_from_list(raw: object, default: Tuple[int, int, int, int]) -> Tuple[int, int, int, int]:
        if isinstance(raw, list) and len(raw) >= 3:
            return (int(raw[0]), int(raw[1]), int(raw[2]), int(raw[3]) if len(raw) >= 4 else 255)
        return default

    w3i_load_idx = _read_w3i_int(w3i_text, "载入图", "序号", -1) if w3i_text else -1
    w3i_load_path = _read_w3i_field(w3i_text, "载入图", "路径") if w3i_text else ""
    default_load_mode = "custom" if w3i_load_path else ("campaign" if w3i_load_idx >= 0 else "default")
    w3i_weather = _read_w3i_field(w3i_text, "环境", "天气") if w3i_text else ""
    w3i_weather_clean = "" if w3i_weather in ("", r"\0\0\0\0", "\x00\x00\x00\x00") else w3i_weather
    w3i_sound = _read_w3i_field(w3i_text, "环境", "音效") if w3i_text else ""
    w3i_light = _read_w3i_field(w3i_text, "环境", "光照") if w3i_text else ""
    w3i_light_clean = "" if w3i_light in ("", r"\0", "\x00") else w3i_light
    w3i_fog_color = _read_w3i_rgba(w3i_text, "迷雾", "颜色", (0, 0, 0, 255)) if w3i_text else (0, 0, 0, 255)
    w3i_water_color = _read_w3i_rgba(w3i_text, "环境", "水面颜色", (255, 255, 255, 255)) if w3i_text else (255, 255, 255, 255)

    toml_path = project_dir / "project.toml"
    if toml_path.is_file():
        try:
            data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
            map_sec = data.get("map", data)
            load_sec = data.get("loading", {})
            opt_sec = data.get("options", {})
            fog_sec = data.get("fog", {})
            env_sec = data.get("environment", {})
            skin_sec = data.get("skin", {})

            raw_players = data.get("player")
            if isinstance(raw_players, list) and raw_players:
                slots = default_player_slots()
                for s in slots:
                    s.controller = 0
                for item in raw_players:
                    slot = int(item.get("slot", -1))
                    if 0 <= slot < 12:
                        slots[slot] = PlayerSlot(
                            slot=slot,
                            name=str(item.get("name", f"玩家 {slot + 1}")),
                            race=int(item.get("race", 1)),
                            controller=int(item.get("controller", 0)),
                            fixed_start=bool(item.get("fixed_start", False)),
                            start_x=float(item.get("start_x", 0.0)),
                            start_y=float(item.get("start_y", 0.0)),
                        )
            else:
                slots = w3i_players

            raw_teams = data.get("team")
            if isinstance(raw_teams, list) and raw_teams:
                teams = [
                    TeamSlot(
                        name=str(t.get("name", f"队伍 {i + 1}")),
                        players=[int(x) for x in t.get("players", [])],
                        allied=bool(t.get("allied", False)),
                        allied_victory=bool(t.get("allied_victory", False)),
                        share_vision=bool(t.get("share_vision", False)),
                        share_unit_control=bool(t.get("share_unit_control", False)),
                        share_adv_control=bool(t.get("share_adv_control", False)),
                    )
                    for i, t in enumerate(raw_teams)
                ]
            else:
                teams = w3i_teams

            skin_entries_raw = skin_sec.get("entries", {})
            skin_entries = (
                {str(k): str(v) for k, v in skin_entries_raw.items()}
                if isinstance(skin_entries_raw, dict) and skin_entries_raw
                else dict(skin_from_lni)
            )
            use_skin = bool(skin_sec.get("enabled", bool(skin_entries)))

            raw_rt = str(map_sec.get("script_runtime", "python314") or "python314").strip().lower()
            safe_rt = raw_rt if raw_rt in ("python314", "lua551") else "python314"
            raw_tp = str(map_sec.get("target_platform", data.get("target_platform", "standalone_127a")) or "standalone_127a").strip().lower()
            safe_tp = raw_tp if raw_tp in ("standalone_127a", "kk_platform") else "standalone_127a"

            engine = data.get("engine")
            if not isinstance(engine, dict):
                engine = {}
            return ProjectMeta(
                engine_sdk_version=str(engine.get("sdk_version", "")),
                engine_sdk_sha256=str(engine.get("sdk_sha256", "")),
                real_name=str(map_sec.get("real_name", default_name)),
                version=str(map_sec.get("version", "1.0.000")),
                auto_bump_version=bool(map_sec.get("auto_bump_version", True)),
                author=str(map_sec.get("author", "War3Py Studio")),
                players=str(map_sec.get("players", "1-4")),
                description=str(map_sec.get("description", "")),
                script_runtime=safe_rt,
                target_platform=safe_tp,
                loading_mode=str(load_sec.get("mode", default_load_mode)),
                loading_index=int(load_sec.get("index", w3i_load_idx)),
                loading_title=str(load_sec.get("title", map_sec.get("loading_title", ""))),
                loading_subtitle=str(load_sec.get("subtitle", "")),
                loading_text=str(load_sec.get("text", "")),
                loading_path=str(load_sec.get("path", w3i_load_path)),
                custom_forces=bool(
                    opt_sec.get("custom_forces", bool(_read_w3i_int(w3i_text, "选项", "自定义队伍", 0)))
                ),
                fixed_player_settings=bool(
                    opt_sec.get("fixed_player_settings", bool(_read_w3i_int(w3i_text, "选项", "自定义玩家分组", 0)))
                ),
                hide_minimap=bool(
                    opt_sec.get("hide_minimap", bool(_read_w3i_int(w3i_text, "选项", "关闭预览图", 0)))
                ),
                masked_areas_partially_visible=bool(
                    opt_sec.get(
                        "masked_areas_partially_visible",
                        bool(_read_w3i_int(w3i_text, "选项", "迷雾区域显示地形", 1)),
                    )
                ),
                show_water_waves_cliff=bool(
                    opt_sec.get(
                        "show_water_waves_cliff",
                        bool(_read_w3i_int(w3i_text, "选项", "地形悬崖显示水波", 1)),
                    )
                ),
                show_water_waves_rolling=bool(
                    opt_sec.get(
                        "show_water_waves_rolling",
                        bool(_read_w3i_int(w3i_text, "选项", "地形起伏显示水波", 1)),
                    )
                ),
                use_item_classification=bool(
                    opt_sec.get(
                        "use_item_classification",
                        bool(_read_w3i_int(w3i_text, "选项", "地图菜单标记", 0)),
                    )
                ),
                game_data_set=int(
                    opt_sec.get("game_data_set", _read_w3i_int(w3i_text, "选项", "使用的游戏数据设置", 2))
                ),
                use_terrain_fog=bool(fog_sec.get("enabled", False)),
                fog_style=int(fog_sec.get("style", _read_w3i_int(w3i_text, "迷雾", "类型", 0))),
                fog_z_start=float(fog_sec.get("z_start", _read_w3i_float(w3i_text, "迷雾", "z轴起点", 3000.0))),
                fog_z_end=float(fog_sec.get("z_end", _read_w3i_float(w3i_text, "迷雾", "z轴终点", 5000.0))),
                fog_density=float(fog_sec.get("density", _read_w3i_float(w3i_text, "迷雾", "密度", 0.5))),
                fog_color=_rgba_from_list(fog_sec.get("color"), w3i_fog_color),
                use_global_weather=bool(env_sec.get("use_weather", bool(w3i_weather_clean))),
                global_weather=str(env_sec.get("weather", w3i_weather_clean or "RAhr")),
                use_custom_sound_env=bool(env_sec.get("use_sound", bool(w3i_sound))),
                sound_env=str(env_sec.get("sound", w3i_sound or "山峰")),
                use_custom_light_env=bool(env_sec.get("use_light", bool(w3i_light_clean))),
                light_env=str(env_sec.get("light", w3i_light_clean or "L")),
                use_water_color=bool(env_sec.get("use_water_color", w3i_water_color != (255, 255, 255, 255))),
                water_color=_rgba_from_list(env_sec.get("water_color"), w3i_water_color),
                player_slots=slots,
                team_slots=teams,
                use_custom_skin=use_skin,
                custom_skin=skin_entries,
            )
        except Exception:
            pass

    if w3i_text:
        real_name = _read_w3i_field(w3i_text, "地图", "地图名称") or default_name
        return ProjectMeta(
            real_name=real_name,
            author=_read_w3i_field(w3i_text, "地图", "作者名字") or "War3Py Studio",
            players=_read_w3i_field(w3i_text, "地图", "推荐玩家") or "1-4",
            description=_read_w3i_field(w3i_text, "地图", "地图描述"),
            loading_mode=default_load_mode,
            loading_index=w3i_load_idx,
            loading_title=_read_w3i_field(w3i_text, "载入图", "标题") or real_name,
            loading_subtitle=_read_w3i_field(w3i_text, "载入图", "子标题"),
            loading_text=_read_w3i_field(w3i_text, "载入图", "文本"),
            loading_path=w3i_load_path,
            custom_forces=bool(_read_w3i_int(w3i_text, "选项", "自定义队伍", 0)),
            fixed_player_settings=bool(_read_w3i_int(w3i_text, "选项", "自定义玩家分组", 0)),
            hide_minimap=bool(_read_w3i_int(w3i_text, "选项", "关闭预览图", 0)),
            masked_areas_partially_visible=bool(_read_w3i_int(w3i_text, "选项", "迷雾区域显示地形", 1)),
            show_water_waves_cliff=bool(_read_w3i_int(w3i_text, "选项", "地形悬崖显示水波", 1)),
            show_water_waves_rolling=bool(_read_w3i_int(w3i_text, "选项", "地形起伏显示水波", 1)),
            use_item_classification=bool(_read_w3i_int(w3i_text, "选项", "地图菜单标记", 0)),
            game_data_set=_read_w3i_int(w3i_text, "选项", "使用的游戏数据设置", 2),
            fog_style=_read_w3i_int(w3i_text, "迷雾", "类型", 0),
            fog_z_start=_read_w3i_float(w3i_text, "迷雾", "z轴起点", 3000.0),
            fog_z_end=_read_w3i_float(w3i_text, "迷雾", "z轴终点", 5000.0),
            fog_density=_read_w3i_float(w3i_text, "迷雾", "密度", 0.5),
            fog_color=w3i_fog_color,
            use_global_weather=bool(w3i_weather_clean),
            global_weather=w3i_weather_clean or "RAhr",
            use_custom_sound_env=bool(w3i_sound),
            sound_env=w3i_sound or "山峰",
            use_custom_light_env=bool(w3i_light_clean),
            light_env=w3i_light_clean or "L",
            use_water_color=(w3i_water_color != (255, 255, 255, 255)),
            water_color=w3i_water_color,
            player_slots=w3i_players,
            team_slots=w3i_teams,
            use_custom_skin=bool(skin_from_lni),
            custom_skin=skin_from_lni,
        )

    return ProjectMeta(real_name=default_name, loading_title=default_name)


def save_project_meta(project_dir: Path, meta: ProjectMeta) -> Path:
    """保存地图完整信息到项目根目录 project.toml。"""
    toml_path = project_dir / "project.toml"
    lines = [
        "# 地图项目元信息（真实地图名称、版本号、作者、玩家与队伍属性等）",
        "[map]",
        f'real_name = "{_toml_escape(meta.real_name)}"',
        f'version = "{_toml_escape(meta.version or "1.0.000")}"',
        f"auto_bump_version = {'true' if meta.auto_bump_version else 'false'}",
        f'author = "{_toml_escape(meta.author)}"',
        f'players = "{_toml_escape(meta.players)}"',
        f'description = "{_toml_escape(meta.description)}"',
        f'script_runtime = "{_toml_escape(meta.script_runtime)}"',
        f'target_platform = "{_toml_escape(meta.target_platform)}"',
        f'loading_title = "{_toml_escape(meta.loading_title or meta.real_name)}"',
        "",
        "[engine]",
        f'sdk_version = "{_toml_escape(meta.engine_sdk_version)}"',
        f'sdk_sha256 = "{_toml_escape(meta.engine_sdk_sha256)}"',
        "",
        "[loading]",
        f'mode = "{_toml_escape(meta.loading_mode)}"',
        f"index = {meta.loading_index}",
        f'title = "{_toml_escape(meta.loading_title or meta.real_name)}"',
        f'subtitle = "{_toml_escape(meta.loading_subtitle)}"',
        f'text = "{_toml_escape(meta.loading_text)}"',
        f'path = "{_toml_escape(meta.loading_path)}"',
        "",
        "[options]",
        f"custom_forces = {'true' if meta.custom_forces else 'false'}",
        f"fixed_player_settings = {'true' if meta.fixed_player_settings else 'false'}",
        f"hide_minimap = {'true' if meta.hide_minimap else 'false'}",
        f"masked_areas_partially_visible = {'true' if meta.masked_areas_partially_visible else 'false'}",
        f"show_water_waves_cliff = {'true' if meta.show_water_waves_cliff else 'false'}",
        f"show_water_waves_rolling = {'true' if meta.show_water_waves_rolling else 'false'}",
        f"use_item_classification = {'true' if meta.use_item_classification else 'false'}",
        f"game_data_set = {meta.game_data_set}",
        "",
        "[fog]",
        f"enabled = {'true' if meta.use_terrain_fog else 'false'}",
        f"style = {meta.fog_style}",
        f"z_start = {meta.fog_z_start:.2f}",
        f"z_end = {meta.fog_z_end:.2f}",
        f"density = {meta.fog_density:.2f}",
        f"color = [{meta.fog_color[0]}, {meta.fog_color[1]}, {meta.fog_color[2]}, {meta.fog_color[3]}]",
        "",
        "[environment]",
        f"use_weather = {'true' if meta.use_global_weather else 'false'}",
        f'weather = "{_toml_escape(meta.global_weather)}"',
        f"use_sound = {'true' if meta.use_custom_sound_env else 'false'}",
        f'sound = "{_toml_escape(meta.sound_env)}"',
        f"use_light = {'true' if meta.use_custom_light_env else 'false'}",
        f'light = "{_toml_escape(meta.light_env)}"',
        f"use_water_color = {'true' if meta.use_water_color else 'false'}",
        f"water_color = [{meta.water_color[0]}, {meta.water_color[1]}, {meta.water_color[2]}, {meta.water_color[3]}]",
        "",
        "[skin]",
        f"enabled = {'true' if meta.use_custom_skin else 'false'}",
        "",
        "[skin.entries]",
        *[f'"{_toml_escape(k)}" = "{_toml_escape(v)}"' for k, v in sorted(meta.custom_skin.items())],
        "",
        "# 项目四大工作分区路径（相对于项目根目录）",
        "[zones]",
        'design = "design"',
        'tables = "tables"',
        'assets = "assets"',
        'code = "src"',
        "",
    ]

    for p in meta.player_slots:
        lines.extend(
            [
                "[[player]]",
                f"slot = {p.slot}",
                f'name = "{_toml_escape(p.name)}"',
                f"race = {p.race}",
                f"controller = {p.controller}",
                f"fixed_start = {'true' if p.fixed_start else 'false'}",
                f"start_x = {p.start_x:.4f}",
                f"start_y = {p.start_y:.4f}",
                "",
            ]
        )

    for t in meta.team_slots:
        plist = ", ".join(str(x) for x in sorted(set(t.players)))
        lines.extend(
            [
                "[[team]]",
                f'name = "{_toml_escape(t.name)}"',
                f"players = [{plist}]",
                f"allied = {'true' if t.allied else 'false'}",
                f"allied_victory = {'true' if t.allied_victory else 'false'}",
                f"share_vision = {'true' if t.share_vision else 'false'}",
                f"share_unit_control = {'true' if t.share_unit_control else 'false'}",
                f"share_adv_control = {'true' if t.share_adv_control else 'false'}",
                "",
            ]
        )

    # Keep extension tables and root keys owned by other tooling.  The generated
    # sections above remain canonical while unknown TOML content is carried over.
    if toml_path.is_file():
        old = toml_path.read_text(encoding="utf-8", errors="ignore")
        known = {"map", "loading", "options", "fog", "environment", "skin", "skin.entries", "zones", "player", "team"}
        known_map_keys = {
            "real_name", "version", "auto_bump_version", "author",
            "players", "description", "script_runtime", "target_platform", "loading_title",
        }
        preserved_root: List[str] = []
        preserved_map_keys: List[str] = []
        preserved_engine_keys: List[str] = []
        preserved_tables: List[str] = []
        current: Optional[str] = None
        for line in old.splitlines():
            stripped = line.strip()
            m = re.match(r"^\[\[?([^\]]+)\]\]?$", stripped)
            if m:
                current = m.group(1).strip()
            if current is None:
                if stripped and not stripped.startswith("#") and "=" in stripped:
                    preserved_root.append(line)
            elif current in ("map", "engine"):
                if stripped and not stripped.startswith("#") and not stripped.startswith("[") and "=" in stripped:
                    k_name = stripped.split("=", 1)[0].strip()
                    if current == "map" and k_name not in known_map_keys:
                        preserved_map_keys.append(line)
                    elif current == "engine" and k_name not in {"sdk_version", "sdk_sha256"}:
                        preserved_engine_keys.append(line)
            elif current not in known:
                preserved_tables.append(line)
        for header, keys in (("[engine]", preserved_map_keys), ("[loading]", preserved_engine_keys)):
            if keys:
                offset = lines.index(header) - 1
                lines[offset:offset] = keys
        if preserved_root:
            # Root-level keys must appear before the first [table] header in TOML.
            insert_at = next((idx for idx, ln in enumerate(lines) if ln.strip().startswith("[")), len(lines))
            lines[insert_at:insert_at] = [*preserved_root, ""]
        if preserved_tables:
            lines.extend(["", "# Preserved project extensions", *preserved_tables])
    toml_path.write_text("\n".join(lines), encoding="utf-8")
    return toml_path


def _normalize_teams(meta: ProjectMeta) -> Tuple[List[PlayerSlot], List[TeamSlot]]:
    """规范化有效玩家与队伍归属：保证每个已启用玩家有且仅属于 1 个队伍，避免重复或漏分配。"""
    active_players = [p for p in meta.player_slots if p.controller != 0]
    if not active_players:
        active_players = [meta.player_slots[0]]
        active_players[0].controller = 1

    active_nums = {p.slot + 1 for p in active_players}
    assigned: set[int] = set()
    valid_teams: List[TeamSlot] = []

    for t in meta.team_slots:
        members: List[int] = []
        for n in sorted(set(t.players)):
            if n in active_nums and n not in assigned:
                members.append(n)
                assigned.add(n)
        if members:
            allied = bool(t.allied)
            share_ctrl = bool(t.share_unit_control) if allied else False
            valid_teams.append(
                TeamSlot(
                    name=t.name or f"队伍 {len(valid_teams) + 1}",
                    players=members,
                    allied=allied,
                    allied_victory=bool(t.allied_victory) if allied else False,
                    share_vision=bool(t.share_vision) if allied else False,
                    share_unit_control=share_ctrl,
                    share_adv_control=bool(t.share_adv_control) if share_ctrl else False,
                )
            )

    unassigned = sorted(active_nums - assigned)
    if not valid_teams:
        valid_teams = [TeamSlot(name="队伍 1", players=sorted(active_nums))]
    elif unassigned:
        valid_teams[0].players = sorted(set(valid_teams[0].players) | set(unassigned))

    return active_players, valid_teams


def _build_w3i_players_and_teams_block(meta: ProjectMeta) -> str:
    active_players, valid_teams = _normalize_teams(meta)

    blocks: List[str] = [f"[玩家]\n玩家数量 = {len(active_players)}\n"]
    for idx, p in enumerate(active_players, start=1):
        blocks.append(
            f"[玩家{idx}]\n"
            f"玩家 = {p.slot}\n"
            f"类型 = {p.controller}\n"
            f"种族 = {p.race}\n"
            f"修正出生点 = {1 if p.fixed_start else 0}\n"
            f"名字 = {_ini_quote(p.name)}\n"
            f"出生点 = {{{p.start_x:.4f}, {p.start_y:.4f}}}\n"
            "低结盟优先权标记 = {}\n"
            "高结盟优先权标记 = {}\n"
        )

    blocks.append(f"[队伍]\n队伍数量 = {len(valid_teams)}\n")
    for idx, t in enumerate(valid_teams, start=1):
        plist = ", ".join(str(x) for x in t.players)
        blocks.append(
            f"[队伍{idx}]\n"
            f"结盟 = {1 if t.allied else 0}\n"
            f"结盟胜利 = {1 if t.allied_victory else 0}\n"
            f"共享视野 = {1 if t.share_vision else 0}\n"
            f"共享单位控制 = {1 if t.share_unit_control else 0}\n"
            f"共享高级单位设置 = {1 if t.share_adv_control else 0}\n"
            f"玩家列表 = {{{plist}}}\n"
            f"队伍名称 = {_ini_quote(t.name)}\n"
        )
    return "\n".join(blocks)


def _replace_w3i_players_and_teams(w3i_text: str, new_block: str) -> str:
    """替换 w3i.ini 中的 [玩家]/[玩家N]/[队伍]/[队伍N] 段，完整保留其他段（如 [升级*]）。"""
    # 按节拆分
    parts = re.split(r"(?m)(?=^\[[^\]]+\]\s*$)", w3i_text.replace("\r\n", "\n"))
    kept_before: List[str] = []
    kept_after: List[str] = []
    seen_player_or_team = False
    sec_re = re.compile(r"^\[([^\]]+)\]")
    drop_re = re.compile(r"^(?:玩家|队伍)\d*$")

    for part in parts:
        if not part.strip():
            continue
        m = sec_re.match(part)
        if m and drop_re.match(m.group(1)):
            seen_player_or_team = True
            continue
        if not seen_player_or_team:
            kept_before.append(part.rstrip("\n"))
        else:
            kept_after.append(part.rstrip("\n"))

    out_parts = kept_before + [new_block.rstrip("\n")] + kept_after
    return "\n\n".join(out_parts) + "\n"


def _build_war3map_j_config_func(meta: ProjectMeta, display_name: str) -> str:
    active_players, valid_teams = _normalize_teams(meta)

    race_const = {
        1: "RACE_PREF_HUMAN",
        2: "RACE_PREF_ORC",
        3: "RACE_PREF_UNDEAD",
        4: "RACE_PREF_NIGHTELF",
        0: "RACE_PREF_RANDOM",
    }
    ctrl_const = {
        1: "MAP_CONTROL_USER",
        2: "MAP_CONTROL_COMPUTER",
        3: "MAP_CONTROL_NEUTRAL",
        4: "MAP_CONTROL_RESCUABLE",
    }

    safe_name = display_name.replace("\\", "\\\\").replace('"', '\\"')
    safe_desc = meta.description.replace("\\", "\\\\").replace('"', '\\"').replace("\r\n", "\\n").replace("\n", "\\n")

    player_to_team: Dict[int, int] = {}
    for team_idx, t in enumerate(valid_teams):
        for n in t.players:
            player_to_team[n] = team_idx
    team_count = len(valid_teams)

    lines = [
        "function config takes nothing returns nothing",
        f'    call SetMapName("{safe_name}")',
        f'    call SetMapDescription("{safe_desc}")',
        f"    call SetPlayers({len(active_players)})",
        f"    call SetTeams({team_count})",
        "    call SetGamePlacement(MAP_PLACEMENT_USE_MAP_SETTINGS)",
    ]
    for loc_idx, p in enumerate(active_players):
        lines.append(f"    call DefineStartLocation({loc_idx}, {p.start_x:.1f}, {p.start_y:.1f})")

    for loc_idx, p in enumerate(active_players):
        rc = race_const.get(p.race, "RACE_PREF_HUMAN")
        cc = ctrl_const.get(p.controller, "MAP_CONTROL_USER")
        selectable = "true" if p.race == 0 else "false"
        team_idx = player_to_team.get(p.slot + 1, 0)
        lines.extend(
            [
                f"    call SetPlayerStartLocation(Player({p.slot}), {loc_idx})",
                f"    call SetPlayerColor(Player({p.slot}), ConvertPlayerColor({p.slot}))",
                f"    call SetPlayerRacePreference(Player({p.slot}), {rc})",
                f"    call SetPlayerRaceSelectable(Player({p.slot}), {selectable})",
                f"    call SetPlayerController(Player({p.slot}), {cc})",
                f"    call SetPlayerTeam(Player({p.slot}), {team_idx})",
            ]
        )
        if p.fixed_start:
            lines.append(f"    call ForcePlayerStartLocation(Player({p.slot}), {loc_idx})")

    lines.append("endfunction")
    return "\n".join(lines)


def _build_war3map_j_custom_teams_func(meta: ProjectMeta) -> str:
    """生成标准 InitCustomTeams()，让队伍结盟/共享视野/共享控制在进入游戏后真实生效。"""
    _, valid_teams = _normalize_teams(meta)
    lines = ["function InitCustomTeams takes nothing returns nothing"]
    if meta.custom_forces:
        for team_idx, t in enumerate(valid_teams):
            for p_num in t.players:
                lines.append(f"    call SetPlayerTeam(Player({p_num - 1}), {team_idx})")
            if t.allied and len(t.players) >= 2:
                for a in t.players:
                    for b in t.players:
                        if a == b:
                            continue
                        pa, pb = a - 1, b - 1
                        lines.append(f"    call SetPlayerAllianceStateAllyBJ(Player({pa}), Player({pb}), true)")
                        if t.share_vision:
                            lines.append(f"    call SetPlayerAllianceStateVisionBJ(Player({pa}), Player({pb}), true)")
                        if t.share_unit_control:
                            lines.append(f"    call SetPlayerAllianceStateControlBJ(Player({pa}), Player({pb}), true)")
                        if t.share_adv_control:
                            lines.append(f"    call SetPlayerAllianceStateFullControlBJ(Player({pa}), Player({pb}), true)")
    lines.append("endfunction")
    return "\n".join(lines)


def _sync_war3map_j_custom_teams(jtext: str, meta: ProjectMeta) -> str:
    """在 war3map.j 中同步或注入 InitCustomTeams() 及 main() 中的调用。"""
    func_code = _build_war3map_j_custom_teams_func(meta)
    pat_func = re.compile(r"function\s+InitCustomTeams\s+takes\s+nothing\s+returns\s+nothing.*?endfunction", re.DOTALL)
    if pat_func.search(jtext):
        jtext = pat_func.sub(lambda _m: func_code, jtext, count=1)
    else:
        pat_main = re.compile(r"(?=function\s+main\s+takes\s+nothing\s+returns\s+nothing)")
        if pat_main.search(jtext):
            jtext = pat_main.sub(func_code + "\n\n", jtext, count=1)

    if "call InitCustomTeams()" not in jtext:
        pat_blizz = re.compile(r"([ \t]*call\s+InitBlizzard\(\)\s*\r?\n)")
        if pat_blizz.search(jtext):
            jtext = pat_blizz.sub(r"\1    call InitCustomTeams()\n", jtext, count=1)
    return jtext


def _apply_meta_to_w3i_binary(
    meta: ProjectMeta,
    w3i_bin_path: Path,
    display_name: str,
    display_title: str,
) -> None:
    """将 ProjectMeta 直接写入 1.27a 二进制 map/war3map.w3i（保留原有镜头边界与尾部随机/科技表）。"""
    from .w3i_binary import W3iForce, W3iPlayer, create_blank_w3i, load_w3i, save_w3i

    if w3i_bin_path.is_file():
        try:
            w3i = load_w3i(w3i_bin_path)
        except Exception:
            w3i = create_blank_w3i(display_name)
    else:
        w3i = create_blank_w3i(display_name)

    w3i.map_name = display_name
    w3i.author = meta.author
    w3i.description = meta.description
    w3i.recommended_players = meta.players

    if meta.loading_mode == "campaign":
        w3i.loading_screen_index = meta.loading_index if meta.loading_index >= 0 else 0
        w3i.loading_screen_model = ""
    elif meta.loading_mode == "custom":
        w3i.loading_screen_index = -1
        w3i.loading_screen_model = meta.loading_path
    else:
        w3i.loading_screen_index = -1
        w3i.loading_screen_model = ""
    w3i.loading_screen_title = display_title
    w3i.loading_screen_subtitle = meta.loading_subtitle
    w3i.loading_screen_text = meta.loading_text

    # 更新 flags 位（保留未知/扩展标志位，如 0x0008 / 0x4000 / 0x0400）
    flag_bits = [
        (0x0001, meta.hide_minimap),
        (0x0010, meta.masked_areas_partially_visible),
        (0x0020, meta.fixed_player_settings),
        (0x0040, meta.custom_forces),
        (0x0800, meta.show_water_waves_cliff),
        (0x1000, meta.show_water_waves_rolling),
        (0x2000, meta.use_terrain_fog),
        (0x8000, meta.use_item_classification),
    ]
    flags = w3i.flags | 0x4000  # 1.27a TFT 扩展标记
    for bit, enabled in flag_bits:
        if enabled:
            flags |= bit
        else:
            flags &= ~bit
    w3i.flags = flags
    w3i.game_data_set = int(meta.game_data_set)

    w3i.fog_style = int(meta.fog_style if meta.use_terrain_fog else 0)
    w3i.fog_z_start = float(meta.fog_z_start)
    w3i.fog_z_end = float(meta.fog_z_end)
    w3i.fog_density = float(meta.fog_density)
    fc = meta.fog_color
    w3i.fog_color = (int(fc[0]) & 0xFF, int(fc[1]) & 0xFF, int(fc[2]) & 0xFF, int(fc[3]) & 0xFF)

    if meta.use_global_weather and meta.global_weather and len(meta.global_weather) == 4:
        w3i.global_weather = meta.global_weather.encode("ascii", errors="ignore").ljust(4, b"\x00")[:4]
    else:
        w3i.global_weather = b"\x00\x00\x00\x00"
    w3i.sound_env = meta.sound_env if meta.use_custom_sound_env else ""
    if meta.use_custom_light_env and meta.light_env:
        w3i.light_env = meta.light_env[0].encode("ascii", errors="ignore") or b"\x00"
    else:
        w3i.light_env = b"\x00"
    wc = meta.water_color if meta.use_water_color else (255, 255, 255, 255)
    w3i.water_color = (int(wc[0]) & 0xFF, int(wc[1]) & 0xFF, int(wc[2]) & 0xFF, int(wc[3]) & 0xFF)

    # 同步启用玩家与规范化队伍，确保二进制 force mask 与 war3map.j 一致
    active_players, normalized_teams = _normalize_teams(meta)
    if not active_players:
        active_players = [PlayerSlot(slot=0, name="玩家 1", race=1, controller=1)]
    w3i.players = [
        W3iPlayer(
            number=int(p.slot),
            controller=int(p.controller),
            race=int(p.race),
            fixed_start=1 if p.fixed_start else 0,
            name=p.name or f"玩家 {p.slot + 1}",
            start_x=float(p.start_x),
            start_y=float(p.start_y),
        )
        for p in active_players
    ]

    # 同步队伍
    teams = normalized_teams
    forces: List[W3iForce] = []
    for t in teams:
        ff = 0
        if t.allied:
            ff |= 0x01
        if t.allied_victory:
            ff |= 0x02
        if t.share_vision:
            ff |= 0x08
        if t.share_unit_control:
            ff |= 0x10
        if t.share_adv_control:
            ff |= 0x20
        pmask = 0
        for p1 in t.players:
            if 1 <= int(p1) <= 12:
                pmask |= 1 << (int(p1) - 1)
        if pmask == 0 and len(teams) == 1:
            pmask = 0xFFFF_FFFF
        forces.append(W3iForce(flags=ff, player_mask=pmask, name=t.name or "队伍 1"))
    w3i.forces = forces

    save_w3i(w3i_bin_path, w3i)


def apply_meta_to_lni(meta: ProjectMeta, lni_dir: Path, include_version: bool = False) -> str:
    """将 ProjectMeta 同步写入二进制 map/war3map.w3i、map/war3map.j（若存在旧 table/w3i.ini 也一并同步）。"""
    w3i_bin_path = lni_dir / "map" / "war3map.w3i"
    w3i_path = lni_dir / "table" / "w3i.ini"
    if not w3i_bin_path.is_file() and not w3i_path.is_file():
        return f"[跳过] 未找到 {w3i_bin_path} 或 {w3i_path}（请先执行解包地图）"

    display_name = format_versioned_name(meta.real_name, meta.version) if include_version else meta.real_name
    display_title = (
        format_versioned_name(meta.loading_title or meta.real_name, meta.version)
        if include_version
        else (meta.loading_title or meta.real_name)
    )

    # 1. 直接同步 1.27a 二进制 map/war3map.w3i（w3pack 打包直接生效）
    if w3i_bin_path.is_file() or (lni_dir / "map").is_dir():
        _apply_meta_to_w3i_binary(meta, w3i_bin_path, display_name, display_title)

    # 2. 若仍存在旧版 table/w3i.ini，同步保持兼容
    if w3i_path.is_file():
        text = w3i_path.read_text(encoding="utf-8", errors="ignore")
        text = _replace_w3i_field(text, "地图", "地图名称", display_name)
        text = _replace_w3i_field(text, "地图", "作者名字", meta.author)
        text = _replace_w3i_field(text, "地图", "推荐玩家", meta.players)
        text = _replace_w3i_field(text, "地图", "地图描述", meta.description)

        if meta.loading_mode == "campaign":
            eff_idx = meta.loading_index if meta.loading_index >= 0 else 0
            eff_path = ""
        elif meta.loading_mode == "custom":
            eff_idx = -1
            eff_path = meta.loading_path
        else:
            eff_idx = -1
            eff_path = ""
        text = _replace_w3i_field(text, "载入图", "序号", str(eff_idx), quoted_val=False)
        text = _replace_w3i_field(text, "载入图", "标题", display_title)
        text = _replace_w3i_field(text, "载入图", "子标题", meta.loading_subtitle)
        text = _replace_w3i_field(text, "载入图", "文本", meta.loading_text)
        text = _replace_w3i_field(text, "载入图", "路径", eff_path)

        text = _replace_w3i_field(text, "选项", "使用的游戏数据设置", str(meta.game_data_set), quoted_val=False)
        text = _replace_w3i_field(text, "选项", "自定义队伍", "1" if meta.custom_forces else "0", quoted_val=False)
        text = _replace_w3i_field(
            text, "选项", "自定义玩家分组", "1" if meta.fixed_player_settings else "0", quoted_val=False
        )
        text = _replace_w3i_field(text, "选项", "关闭预览图", "1" if meta.hide_minimap else "0", quoted_val=False)
        text = _replace_w3i_field(
            text, "选项", "迷雾区域显示地形", "1" if meta.masked_areas_partially_visible else "0", quoted_val=False
        )
        text = _replace_w3i_field(
            text, "选项", "地形悬崖显示水波", "1" if meta.show_water_waves_cliff else "0", quoted_val=False
        )
        text = _replace_w3i_field(
            text, "选项", "地形起伏显示水波", "1" if meta.show_water_waves_rolling else "0", quoted_val=False
        )
        text = _replace_w3i_field(
            text, "选项", "地图菜单标记", "1" if meta.use_item_classification else "0", quoted_val=False
        )

        text = _replace_w3i_field(
            text, "迷雾", "类型", str(meta.fog_style if meta.use_terrain_fog else 0), quoted_val=False
        )
        text = _replace_w3i_field(text, "迷雾", "z轴起点", f"{meta.fog_z_start:.4f}", quoted_val=False)
        text = _replace_w3i_field(text, "迷雾", "z轴终点", f"{meta.fog_z_end:.4f}", quoted_val=False)
        text = _replace_w3i_field(text, "迷雾", "密度", f"{meta.fog_density:.4f}", quoted_val=False)
        fc = meta.fog_color
        text = _replace_w3i_field(text, "迷雾", "颜色", f"{{{fc[0]}, {fc[1]}, {fc[2]}, {fc[3]}}}", quoted_val=False)

        weather_raw = _ini_quote(meta.global_weather) if (meta.use_global_weather and meta.global_weather) else '"\\0\\0\\0\\0"'
        light_raw = _ini_quote(meta.light_env) if (meta.use_custom_light_env and meta.light_env) else '"\\0"'
        sound_val = meta.sound_env if meta.use_custom_sound_env else ""
        wc = meta.water_color if meta.use_water_color else (255, 255, 255, 255)
        text = _replace_w3i_field(text, "环境", "天气", weather_raw, quoted_val=False)
        text = _replace_w3i_field(text, "环境", "音效", sound_val)
        text = _replace_w3i_field(text, "环境", "光照", light_raw, quoted_val=False)
        text = _replace_w3i_field(
            text, "环境", "水面颜色", f"{{{wc[0]}, {wc[1]}, {wc[2]}, {wc[3]}}}", quoted_val=False
        )

        text = _replace_w3i_players_and_teams(text, _build_w3i_players_and_teams_block(meta))
        w3i_path.write_text(text, encoding="utf-8")

    # 同步游戏界面 war3mapSkin.txt
    skin_msg = _write_skin_txt(lni_dir / "map" / "war3mapSkin.txt", meta.use_custom_skin, meta.custom_skin)

    # 同步更新 war3map.j 中的 function config 与 InitCustomTeams（名称、描述、玩家槽位、队伍与结盟）
    map_j = lni_dir / "map" / "war3map.j"
    if map_j.is_file():
        jtext = map_j.read_text(encoding="utf-8", errors="ignore")
        cfg_pat = re.compile(r"function\s+config\s+takes\s+nothing\s+returns\s+nothing.*?endfunction", re.DOTALL)
        if cfg_pat.search(jtext):
            new_cfg = _build_war3map_j_config_func(meta, display_name)
            jtext = cfg_pat.sub(lambda _m: new_cfg, jtext, count=1)
        jtext = _sync_war3map_j_custom_teams(jtext, meta)
        map_j.write_text(jtext, encoding="utf-8")

    active_cnt = sum(1 for p in meta.player_slots if p.controller != 0) or 1
    extra = f"；{skin_msg}" if skin_msg else ""
    return f"[已更新] 地图信息已同步至 war3map.w3i 与 war3map.j: {display_name}（启用玩家: {active_cnt}）{extra}"
