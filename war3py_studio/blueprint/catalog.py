# -*- coding: utf-8 -*-
"""
war3py_studio/blueprint/catalog.py — 魔兽3 全量原生 JASS / JAPI 函数节点索引器与自定义节点仓库

核心职责：
1. 自动解析项目或内置模板中的 `stubs/jass/common/__init__.pyi`（1100+ 魔兽原生函数）与
   `stubs/jass/japi/__init__.pyi`（1500+ MHAPI/KKAPI/DzAPI/EX 函数），保留中文文档与类型标注，
   一键转为标准蓝图 `NodeDef`（支持内存缓存，解析耗时 < 100ms）。
2. 管理项目级自定义节点仓库（`custom_nodes.json`）：创建、编辑、删除、序列化以及从任意
   Python 函数定义自动解析签名生成自定义蓝图节点。
"""
from __future__ import annotations

import ast
import copy
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .schema import NodeDef, PinDef, PIN_TYPE_META, sanitize_identifier

# ---------------------------------------------------------------------------
# 扩展节点元信息（附加在 NodeDef 之外的编译/分组信息）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DynamicNodeMeta:
    kind: str  # "war3_common", "war3_bj", "war3_japi", "war3_ai", "custom"
    func_name: str = ""  # 原生/BJ/JAPI/AI 函数名
    sub_category: str = ""  # 子分组标签
    return_jass_type: str = "None"  # 原始返回类型（如 unit / player / int / None）
    param_jass_types: Tuple[str, ...] = ()  # 各参数原始类型（用于 unit/player game_ref 拆包与 FourCC/枚举识别）
    # 自定义节点专用字段
    color: str = "#DB2777"
    imports: Tuple[str, ...] = ()
    code: str = ""


# 全局缓存：按 stubs 根目录缓存已解析的魔兽函数节点与原生枚举常量
_WAR3_CACHE_KEY: str = ""
_WAR3_NODE_DEFS: Dict[str, NodeDef] = {}
_WAR3_NODE_META: Dict[str, DynamicNodeMeta] = {}
# jass_type (lowercase) -> Tuple[(const_name, display_label), ...]
_WAR3_ENUMS_BY_TYPE: Dict[str, Tuple[Tuple[str, str], ...]] = {}
# 所有魔兽枚举常量总表（供 war3_const 节点检索）
_WAR3_ALL_ENUMS: Tuple[Tuple[str, str], ...] = ()
_WAR3_ENUM_VALID_SET: set[str] = set()

# 项目级自定义节点注册表（随项目切换热刷新）
_CUSTOM_NODE_DEFS: Dict[str, NodeDef] = {}
_CUSTOM_NODE_META: Dict[str, DynamicNodeMeta] = {}
_CUSTOM_NODE_RAW: Dict[str, Dict[str, Any]] = {}


# ---------------------------------------------------------------------------
# JASS/Stub 类型 → 蓝图引脚类型映射 & 智能分类
# ---------------------------------------------------------------------------

_PURE_PREFIXES = (
    "Get", "Is", "Convert", "OrderId", "UnitId", "AbilityId", "String", "SubString",
    "I2", "R2", "S2", "Deg2Rad", "Rad2Deg", "Sin", "Cos", "Tan", "Asin", "Acos", "Atan",
    "Pow", "SquareRoot", "Modulo", "B2", "FourCC", "MHAbility_Get", "MHAbility_Is",
    "MHUnit_Get", "MHUnit_Is", "MHBuff_Get", "MHBuff_Is", "MHItem_Get", "MHItem_Is",
    "MHEffect_Get", "MHPlayer_Get", "MHPlayer_Is", "MHPlayer_Check", "MHEvent_Get",
    "MHGame_Get", "MHGame_Is", "MHUI_Get", "MHFrame_Get", "DzGet", "DzIs", "DzFrameGet",
    "EXGet", "YDWEGet",
)

_ID_PARAM_HINTS = (
    "unitid", "abilcode", "abilid", "abilityid", "itemid", "techid", "upgradeid",
    "buffid", "objectid", "destructableid", "doodadid", "aid", "uid", "bid", "rawcode",
)


def _annotation_to_str(ann: Optional[ast.AST]) -> str:
    if ann is None:
        return "Any"
    try:
        return ast.unparse(ann).strip()
    except Exception:
        return "Any"


def _jass_type_to_pin_type(type_str: str) -> str:
    t = (type_str or "").strip().lower()
    # 去掉 Optional[...] / Union[..., None]
    if "optional[" in t:
        t = t.replace("optional[", "").rstrip("]")
    if "|" in t:
        parts = [p.strip() for p in t.split("|") if p.strip() != "none"]
        t = parts[0] if parts else "any"
    if "." in t:
        t = t.rsplit(".", 1)[-1]
    if t in ("bool", "boolean"):
        return "bool"
    if t in ("int", "integer"):
        return "int"
    if t in ("float", "real"):
        return "float"
    if t in ("str", "string"):
        return "str"
    if t == "unit":
        return "unit"
    if t == "player":
        return "player"
    return "any"


def _default_for_pin(pin_type: str, param_name: str = "") -> Any:
    low = (param_name or "").strip().lower()
    if pin_type == "bool":
        return False
    if pin_type == "int":
        if any(k in low for k in ("red", "green", "blue", "alpha")):
            return 255
        if low in ("volume", "vol"):
            return 127
        if any(k in low for k in ("count", "qty", "level", "charges", "amount")):
            return 1
        return 0
    if pin_type == "float":
        if "scale" in low or "multiplier" in low or "factor" in low:
            return 1.0
        if any(k in low for k in ("red", "green", "blue", "alpha")):
            return 100.0
        if any(k in low for k in ("timeout", "duration", "delay")):
            return 1.0
        if any(k in low for k in ("radius", "range", "distance")):
            return 300.0
        return 0.0
    if pin_type == "str":
        return ""
    return None


def _classify_common_subcat(fn_name: str) -> str:
    n = fn_name
    if "Unit" in n or "Hero" in n or "Issue" in n:
        return "单位与英雄 (Unit)"
    if "Player" in n or "Force" in n or "Alliance" in n:
        return "玩家与联盟 (Player)"
    if "Ability" in n or "Spell" in n or "Tech" in n:
        return "技能与科技 (Ability)"
    if "Item" in n:
        return "物品 (Item)"
    if "Effect" in n or "Lightning" in n or "Image" in n or "Ubersplat" in n or "TextTag" in n:
        return "特效/闪电/飘字 (FX)"
    if "Camera" in n or "Cine" in n:
        return "镜头与电影 (Camera)"
    if "Sound" in n or "Music" in n or "Volume" in n:
        return "音效与音乐 (Sound)"
    if "Trigger" in n or "Condition" in n or "Filter" in n:
        return "触发器 (Trigger)"
    if "Timer" in n:
        return "计时器 (Timer)"
    if "Rect" in n or "Region" in n or "Location" in n or "Terrain" in n or "Pathing" in n or "Fog" in n or "Weather" in n:
        return "区域/地形/环境 (Map)"
    if "Group" in n:
        return "单位组 (Group)"
    if "Dialog" in n or "Multiboard" in n or "Leaderboard" in n or "Quest" in n or "Display" in n:
        return "界面/多面板/任务 (UI)"
    if "Destructable" in n or "Doodad" in n or "Widget" in n:
        return "可破坏物/装饰物"
    if "Hashtable" in n or "GameCache" in n:
        return "哈希表与缓存"
    if n.startswith(("Convert", "Sin", "Cos", "Tan", "Atan", "Asin", "Acos", "Pow", "SquareRoot", "GetRandom", "Modulo", "I2", "R2", "S2", "SubString", "String")):
        return "数学/字符串/类型转换"
    return "其他原生函数"


def _classify_japi_subcat(fn_name: str) -> str:
    n = fn_name
    for prefix, label in (
        ("MHUnit", "MH 单位扩展 (MHUnit)"),
        ("MHAbility", "MH 技能扩展 (MHAbility)"),
        ("MHBuff", "MH Buff 扩展 (MHBuff)"),
        ("MHDamage", "MH 伤害扩展 (MHDamage)"),
        ("MHEffect", "MH 特效扩展 (MHEffect)"),
        ("MHMissile", "MH 弹道扩展 (MHMissile)"),
        ("MHItem", "MH 物品扩展 (MHItem)"),
        ("MHPlayer", "MH 玩家扩展 (MHPlayer)"),
        ("MHUI", "MH 界面扩展 (MHUI)"),
        ("MHFrame", "MH Frame 扩展 (MHFrame)"),
        ("MHEvent", "MH 事件数据 (MHEvent)"),
        ("MHGame", "MH 游戏内核 (MHGame)"),
        ("MH", "MH 其他扩展"),
        ("DzFrame", "KK/Dz 界面控件 (DzFrame)"),
        ("Dz", "KK/Dz 平台扩展 (Dz)"),
        ("EX", "EX 原生扩展 (EX)"),
        ("YD", "YDWE 扩展 (YD)"),
    ):
        if n.startswith(prefix):
            return label
    return "其他 JAPI 函数"


def _classify_ai_subcat(fn_name: str) -> str:
    n = fn_name
    if "Captain" in n or "Assault" in n or "Attack" in n or "Defender" in n or "Guard" in n:
        return "AI 进攻与防守 (Combat)"
    if "Hero" in n or "Skill" in n or "Item" in n:
        return "AI 英雄与物品 (Hero)"
    if "Gold" in n or "Wood" in n or "Harvest" in n or "Peon" in n or "Town" in n or "Build" in n or "Upgrade" in n or "Expand" in n:
        return "AI 经济与建造 (Economy)"
    if "Creep" in n or "Unit" in n or "Player" in n or "Group" in n or "Enemy" in n or "Ally" in n:
        return "AI 情报与探测 (Intel)"
    return "AI 通用控制 (AI Core)"


def _resolve_ydwe_ui_dir(project_root: Optional[Path] = None, tools_root: Optional[Path] = None) -> Optional[Path]:
    import sys

    candidates: List[Path] = []
    if tools_root is not None:
        candidates.append(tools_root / "ydwe" / "ui")
    if project_root is not None:
        candidates.append(project_root / "tools" / "ydwe" / "ui")
    roots_to_walk = [Path(__file__).resolve()]
    if getattr(sys, "frozen", False):
        roots_to_walk.insert(0, Path(sys.executable).resolve())
    for base in roots_to_walk:
        for p in base.parents:
            candidates.append(p / "ydwe" / "ui")
            candidates.append(p / "tools" / "ydwe" / "ui")
    for c in candidates:
        if (c / "ydwe" / "action.txt").is_file():
            return c
    return None


def _load_ydwe_cn_docs(ydwe_ui_dir: Optional[Path]) -> Dict[str, Tuple[str, str, Tuple[str, ...]]]:
    """解析 YDWE 官方中文触发器定义，获取 (中文标题, 中文说明, 中文参数名列表)。"""
    result: Dict[str, Tuple[str, str, Tuple[str, ...]]] = {}
    if ydwe_ui_dir is None or not ydwe_ui_dir.is_dir():
        return result

    param_re = re.compile(r"\$\{([^}]+)\}")
    kv_re = re.compile(r'^(title|description|comment)\s*=\s*"(.*)"\s*$')

    for sub in ("ydwe", "memory_hack", "japi"):
        for fname in ("action.txt", "call.txt", "event.txt"):
            fpath = ydwe_ui_dir / sub / fname
            if not fpath.is_file():
                continue
            cur_fn: Optional[str] = None
            cur_title = ""
            cur_desc = ""
            cur_comment = ""

            def _flush() -> None:
                if not cur_fn or cur_fn in result:
                    return
                if not (cur_title or cur_desc):
                    return
                clean_title = re.sub(r"\s*\[[^\]]+\]\s*$", "", cur_title).strip()
                params = tuple(m.group(1).strip() for m in param_re.finditer(cur_desc))
                full_parts = [p for p in (clean_title, cur_desc, cur_comment) if p]
                result[cur_fn] = (clean_title, "\n".join(full_parts[:3]), params)

            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("[") and s.endswith("]") and not s.startswith("[["):
                    _flush()
                    cur_fn = s[1:-1].strip()
                    cur_title = ""
                    cur_desc = ""
                    cur_comment = ""
                elif cur_fn:
                    m = kv_re.match(s)
                    if m:
                        k, v = m.group(1), m.group(2).strip()
                        if k == "title":
                            cur_title = v
                        elif k == "description":
                            cur_desc = v
                        elif k == "comment":
                            cur_comment = v
            _flush()
    return result


def _load_enum_cn_labels(stubs_dir: Path) -> Dict[str, str]:
    """从项目模板 core/game_enum.py 解析魔兽原生枚举常量的官方中文释义。"""
    labels: Dict[str, str] = {}
    candidates = [
        stubs_dir.parent / "core" / "game_enum.py",
        stubs_dir.parent / "src" / "core" / "game_enum.py",
    ]
    game_enum_path = next((c for c in candidates if c.is_file()), None)
    if game_enum_path is None:
        return labels
    try:
        tree = ast.parse(game_enum_path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return labels
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        body = node.body
        for idx, stmt in enumerate(body):
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                cname = stmt.targets[0].id
                if idx + 1 < len(body) and isinstance(body[idx + 1], ast.Expr):
                    val = body[idx + 1].value
                    if isinstance(val, ast.Constant) and isinstance(val.value, str):
                        cn = val.value.strip()
                        if cn:
                            labels[cname] = cn
    return labels


def _parse_war3_enums(stubs_dir: Path) -> Tuple[Dict[str, Tuple[Tuple[str, str], ...]], Tuple[Tuple[str, str], ...], set[str]]:
    """解析 stubs/jass/variables/__init__.pyi 中的全部魔兽原生枚举常量，并附加中文释义。"""
    var_pyi = stubs_dir / "jass" / "variables" / "__init__.pyi"
    if not var_pyi.is_file():
        return {}, (), set()
    cn_map = _load_enum_cn_labels(stubs_dir)
    try:
        tree = ast.parse(var_pyi.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return {}, (), set()

    # 排除非枚举类型的普通变量
    skip_types = {
        "bool", "int", "float", "str", "unit", "player", "group", "force", "rect", "region",
        "location", "trigger", "timer", "hashtable", "effect", "item", "destructable",
        "sound", "dialog", "button", "quest", "leaderboard", "multiboard", "boolexpr",
        "lightning", "texttag", "image", "ubersplat", "camerasetup", "any",
    }
    by_type: Dict[str, List[Tuple[str, str]]] = {}
    all_list: List[Tuple[str, str]] = []
    valid_set: set[str] = set()

    for stmt in tree.body:
        if not isinstance(stmt, ast.AnnAssign) or not isinstance(stmt.target, ast.Name):
            continue
        cname = stmt.target.id
        if cname.startswith(("LIBRARY_", "udg_", "yd_", "AUI", "zMHInit", "MEMHACK_")):
            continue
        t_raw = _annotation_to_str(stmt.annotation).strip().lower()
        if "[" in t_raw or "." in t_raw or t_raw in skip_types:
            continue
        # 保留全大写 JASS 枚举常量（如 UNIT_STATE_LIFE / ATTACK_TYPE_HERO / EVENT_PLAYER_UNIT_DEATH）
        if not cname.isupper():
            continue
        cn = cn_map.get(cname, "")
        disp = f"{cname} · {cn}" if cn else cname
        by_type.setdefault(t_raw, []).append((cname, disp))
        all_list.append((cname, disp))
        valid_set.add(cname)

    # 补充常用数值型原生常量（中立玩家索引等）
    extra_ints = [
        ("PLAYER_NEUTRAL_AGGRESSIVE", "PLAYER_NEUTRAL_AGGRESSIVE · 中立敌对玩家"),
        ("PLAYER_NEUTRAL_PASSIVE", "PLAYER_NEUTRAL_PASSIVE · 中立被动玩家"),
        ("bj_PLAYER_NEUTRAL_VICTIM", "bj_PLAYER_NEUTRAL_VICTIM · 中立受害玩家"),
        ("bj_PLAYER_NEUTRAL_EXTRA", "bj_PLAYER_NEUTRAL_EXTRA · 中立额外玩家"),
        ("bj_MAX_PLAYERS", "bj_MAX_PLAYERS · 最大玩家数 (12)"),
        ("bj_PI", "bj_PI · 圆周率 π"),
        ("bj_DEGTORAD", "bj_DEGTORAD · 角度转弧度系数"),
        ("bj_RADTODEG", "bj_RADTODEG · 弧度转角度系数"),
    ]
    for cname, disp in extra_ints:
        if cname not in valid_set:
            all_list.append((cname, disp))
            valid_set.add(cname)

    frozen_by_type = {k: tuple(v) for k, v in by_type.items()}
    return frozen_by_type, tuple(all_list), valid_set


def strip_war3_enum_const(raw_val: Any) -> str:
    """从 `'UNIT_STATE_LIFE · 单位属性 生命值'` 中提取干净的常量标识符 `'UNIT_STATE_LIFE'`。"""
    s = str(raw_val or "").strip()
    if "·" in s:
        s = s.split("·", 1)[0].strip()
    if " " in s:
        s = s.split(" ", 1)[0].strip()
    return s


def get_war3_enum_choices(jass_type: str) -> Tuple[Tuple[str, str], ...]:
    """获取指定 JASS 枚举类型的全部 `(常量名, 显示标签)` 列表；传 `'all'` 返回全部魔兽常量。"""
    if not _WAR3_NODE_DEFS:
        ensure_war3_api_loaded()
    key = (jass_type or "").strip().lower()
    if key in ("", "all"):
        return _WAR3_ALL_ENUMS
    return _WAR3_ENUMS_BY_TYPE.get(key, ())


def is_valid_war3_enum_const(name: str) -> bool:
    if not _WAR3_NODE_DEFS:
        ensure_war3_api_loaded()
    return strip_war3_enum_const(name) in _WAR3_ENUM_VALID_SET


def _extract_short_cn_doc(docstring: Optional[str]) -> Tuple[str, str]:
    if not docstring:
        return "", ""
    lines = [ln.strip() for ln in docstring.strip().splitlines() if ln.strip()]
    if not lines:
        return "", ""
    first = lines[0]
    short = first if len(first) <= 20 else first[:19] + "…"
    full = "\n".join(lines[:6])
    return short, full


def _parse_stub_file(
    stub_path: Path,
    *,
    kind: str,
    ydwe_docs: Optional[Dict[str, Tuple[str, str, Tuple[str, ...]]]] = None,
    enums_by_type: Optional[Dict[str, Tuple[Tuple[str, str], ...]]] = None,
) -> Tuple[Dict[str, NodeDef], Dict[str, DynamicNodeMeta]]:
    defs: Dict[str, NodeDef] = {}
    metas: Dict[str, DynamicNodeMeta] = {}
    if not stub_path.is_file():
        return defs, metas
    try:
        tree = ast.parse(stub_path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return defs, metas

    prefix_map = {
        "war3_common": "war3_cj_",
        "war3_bj": "war3_bj_",
        "war3_japi": "war3_japi_",
        "war3_ai": "war3_ai_",
    }
    kind_cn_map = {
        "war3_common": "原生 common.j",
        "war3_bj": "BJ (blizzard.j)",
        "war3_japi": "JAPI / MH / KK",
        "war3_ai": "AI (common.ai)",
    }
    prefix = prefix_map[kind]
    cat_key = kind
    ydwe_docs = ydwe_docs or {}
    enums_by_type = enums_by_type or {}

    for stmt in tree.body:
        if not isinstance(stmt, ast.FunctionDef):
            continue
        fn_name = stmt.name
        if fn_name.startswith("_") or fn_name in ("print",):
            continue
        if stmt.args.vararg is not None or stmt.args.kwarg is not None:
            continue

        ret_raw = _annotation_to_str(stmt.returns)
        ret_pin_type = "None" if ret_raw in ("None", "NoneType") else _jass_type_to_pin_type(ret_raw)
        is_pure = (ret_pin_type != "None") and fn_name.startswith(_PURE_PREFIXES)

        short_doc, full_doc = _extract_short_cn_doc(ast.get_docstring(stmt))
        yd = ydwe_docs.get(fn_name)
        yd_params: Tuple[str, ...] = ()
        if yd is not None:
            yd_title, yd_full, yd_params = yd
            if not short_doc and yd_title:
                short_doc = yd_title if len(yd_title) <= 22 else yd_title[:21] + "…"
            if not full_doc and yd_full:
                full_doc = yd_full
            elif yd_full and yd_title and yd_title not in full_doc:
                full_doc = f"{yd_title}\n{full_doc}"

        title = f"{short_doc} ({fn_name})" if short_doc else fn_name
        desc = full_doc or f"魔兽3 {kind_cn_map[kind]} 函数 `{fn_name}`"

        in_pins: List[PinDef] = []
        param_jass_types: List[str] = []
        if not is_pure:
            in_pins.append(PinDef("exec", "", "exec"))

        for arg_idx, arg in enumerate(stmt.args.args):
            pname = arg.arg
            p_raw = _annotation_to_str(arg.annotation)
            p_raw_low = p_raw.strip().lower()
            p_type = _jass_type_to_pin_type(p_raw)
            param_jass_types.append(p_raw)

            low_p = pname.lower()
            picker = ""
            pin_default = _default_for_pin(p_type, pname)
            pin_choices: Tuple[str, ...] = ()

            # 1) 魔兽原生枚举参数：自动绑定中文下拉选择框与合法默认值！
            if p_raw_low in enums_by_type:
                enum_opts = enums_by_type[p_raw_low]
                picker = f"war3_enum:{p_raw_low}"
                pin_default = enum_opts[0][0]
                pin_choices = tuple(disp for _cname, disp in enum_opts)
            # 2) 四字码物编 ID 参数：自动绑定全 7 类物编搜索弹窗
            elif p_type == "int" and any(h in low_p for h in _ID_PARAM_HINTS):
                fn_low = fn_name.lower()
                if "buff" in low_p or low_p == "bid":
                    picker = "buff_id"
                elif "tech" in low_p or "upgrade" in low_p:
                    picker = "upgrade_id"
                elif "destruct" in low_p or ("objectid" in low_p and "destruct" in fn_low):
                    picker = "destructable_id"
                elif "doodad" in low_p:
                    picker = "doodad_id"
                elif "abil" in low_p or low_p == "aid":
                    picker = "ability_id"
                elif "item" in low_p:
                    picker = "item_id"
                elif "unit" in low_p or low_p == "uid":
                    picker = "unit_id"
            # 3) 字符串资源路径参数：自动绑定模型 / 音效 / 贴图资源浏览器！
            elif p_type == "str":
                fn_low = fn_name.lower()
                if low_p in ("modelname", "modelfile", "mdlpath", "modelpath", "effectpath", "model") or (
                    "model" in low_p and "effect" in fn_low
                ):
                    picker = "model"
                elif low_p in ("soundname", "musicname", "soundpath", "musicpath") or (
                    low_p in ("filename", "file") and any(k in fn_low for k in ("sound", "music", "audio"))
                ):
                    picker = "sound"
                elif low_p in ("texturepath", "iconpath", "imagepath", "texpath", "texture") or (
                    low_p in ("filename", "file") and any(k in fn_low for k in ("image", "texture", "cinefilter", "ubersplat", "frame"))
                ):
                    picker = "image"

            cn_param = yd_params[arg_idx] if arg_idx < len(yd_params) and len(yd_params) == len(stmt.args.args) else ""
            if cn_param and cn_param.lower() != pname.lower() and len(cn_param) <= 12:
                label = f"{cn_param} ({pname})"
            elif p_type != "any" or p_raw == "Any":
                label = pname
            else:
                label = f"{pname} ({p_raw})"

            in_pins.append(
                PinDef(
                    name=pname,
                    label=label,
                    pin_type=p_type,
                    default=pin_default,
                    choices=pin_choices,
                    picker=picker,
                )
            )

        out_pins: List[PinDef] = []
        if not is_pure:
            out_pins.append(PinDef("then", "", "exec"))
        if ret_pin_type != "None":
            ret_label = "结果" if ret_raw in ("int", "float", "bool", "str", "Any") else f"结果 ({ret_raw})"
            out_pins.append(PinDef("result", ret_label, ret_pin_type))

        ntype = f"{prefix}{fn_name}"
        if kind in ("war3_common", "war3_bj"):
            subcat = _classify_common_subcat(fn_name)
        elif kind == "war3_japi":
            subcat = _classify_japi_subcat(fn_name)
        else:
            subcat = _classify_ai_subcat(fn_name)

        defs[ntype] = NodeDef(
            node_type=ntype,
            title=title,
            category=cat_key,
            description=desc,
            inputs=tuple(in_pins),
            outputs=tuple(out_pins),
            pure=is_pure,
            is_event=False,
        )
        metas[ntype] = DynamicNodeMeta(
            kind=kind,
            func_name=fn_name,
            sub_category=subcat,
            return_jass_type=ret_raw,
            param_jass_types=tuple(param_jass_types),
        )

    return defs, metas


def resolve_stubs_dir(project_root: Optional[Path] = None, tools_root: Optional[Path] = None) -> Optional[Path]:
    """定位包含 `jass/common/__init__.pyi` 的 stubs 目录（项目优先，回退模板目录与便携版目录）。"""
    import sys

    candidates: List[Path] = []
    if project_root is not None:
        candidates.append(project_root / "stubs")
        candidates.append(project_root / "src" / "stubs")
    if tools_root is not None:
        candidates.append(tools_root / "templates" / "project_base" / "stubs")

    roots_to_walk = [Path(__file__).resolve()]
    if getattr(sys, "frozen", False):
        roots_to_walk.insert(0, Path(sys.executable).resolve())
    for base in roots_to_walk:
        for p in base.parents:
            candidates.append(p / "templates" / "project_base" / "stubs")
            candidates.append(p / "tools" / "templates" / "project_base" / "stubs")

    for c in candidates:
        if (c / "jass" / "common" / "__init__.pyi").is_file():
            return c
    return None


def ensure_war3_api_loaded(
    project_root: Optional[Path] = None,
    tools_root: Optional[Path] = None,
    *,
    force: bool = False,
) -> Tuple[Dict[str, NodeDef], Dict[str, DynamicNodeMeta]]:
    """懒加载并缓存全部魔兽3 函数（common.j + blizzard.j BJ + JAPI/MH/KK + common.ai）与原生枚举常量。"""
    global _WAR3_CACHE_KEY, _WAR3_NODE_DEFS, _WAR3_NODE_META
    global _WAR3_ENUMS_BY_TYPE, _WAR3_ALL_ENUMS, _WAR3_ENUM_VALID_SET

    stubs_dir = resolve_stubs_dir(project_root, tools_root)
    if stubs_dir is None:
        return _WAR3_NODE_DEFS, _WAR3_NODE_META
    key = str(stubs_dir.resolve())
    if not force and key == _WAR3_CACHE_KEY and _WAR3_NODE_DEFS:
        return _WAR3_NODE_DEFS, _WAR3_NODE_META

    ydwe_ui_dir = _resolve_ydwe_ui_dir(project_root, tools_root)
    ydwe_docs = _load_ydwe_cn_docs(ydwe_ui_dir)
    enums_by_type, all_enums, valid_set = _parse_war3_enums(stubs_dir)

    c_defs, c_meta = _parse_stub_file(
        stubs_dir / "jass" / "common" / "__init__.pyi",
        kind="war3_common",
        ydwe_docs=ydwe_docs,
        enums_by_type=enums_by_type,
    )
    b_defs, b_meta = _parse_stub_file(
        stubs_dir / "jass" / "code" / "__init__.pyi",
        kind="war3_bj",
        ydwe_docs=ydwe_docs,
        enums_by_type=enums_by_type,
    )
    j_defs, j_meta = _parse_stub_file(
        stubs_dir / "jass" / "japi" / "__init__.pyi",
        kind="war3_japi",
        ydwe_docs=ydwe_docs,
        enums_by_type=enums_by_type,
    )
    a_defs, a_meta = _parse_stub_file(
        stubs_dir / "jass" / "ai" / "__init__.pyi",
        kind="war3_ai",
        ydwe_docs=ydwe_docs,
        enums_by_type=enums_by_type,
    )

    _WAR3_NODE_DEFS = {**c_defs, **b_defs, **j_defs, **a_defs}
    _WAR3_NODE_META = {**c_meta, **b_meta, **j_meta, **a_meta}
    _WAR3_ENUMS_BY_TYPE = enums_by_type
    _WAR3_ALL_ENUMS = all_enums
    _WAR3_ENUM_VALID_SET = valid_set
    _WAR3_CACHE_KEY = key
    return _WAR3_NODE_DEFS, _WAR3_NODE_META


def get_war3_api_counts() -> Dict[str, int]:
    """返回各魔兽函数库的已加载数量统计。"""
    defs = get_war3_node_defs()
    counts = {"war3_common": 0, "war3_bj": 0, "war3_japi": 0, "war3_ai": 0, "enums": len(_WAR3_ALL_ENUMS)}
    for nd in defs.values():
        if nd.category in counts:
            counts[nd.category] += 1
    return counts


def match_node_keywords(nd: NodeDef, query: str, meta: Optional[DynamicNodeMeta] = None) -> int:
    """多词智能搜索打分（支持空格分隔中英文乱序检索，返回 -1 表示不匹配，越小越相关）。"""
    q = (query or "").strip().lower()
    if not q:
        return 0
    tokens = [t for t in q.split() if t]
    if not tokens:
        return 0

    title_l = nd.title.lower()
    type_l = nd.node_type.lower()
    fn_l = (meta.func_name.lower() if meta and meta.func_name else "")
    sub_l = (meta.sub_category.lower() if meta and meta.sub_category else "")
    desc_l = nd.description.lower()

    # 单关键词精确/前缀优先
    if len(tokens) == 1:
        tok = tokens[0]
        if fn_l == tok or title_l == tok or type_l == tok:
            return 0
        if fn_l.startswith(tok) or title_l.startswith(tok):
            return 1
        if tok in title_l or tok in fn_l or tok in type_l:
            return 2
        if tok in sub_l:
            return 4
        if tok in desc_l:
            return 6
        return -1

    # 多关键词（如 "单位 生命" / "set unit x"）：所有词均须命中标题/函数名/分组/说明
    primary = f"{title_l} {fn_l} {type_l} {sub_l}"
    full = f"{primary} {desc_l}"
    if all(t in primary for t in tokens):
        return 2 if tokens[0] in title_l or tokens[0] in fn_l else 3
    if all(t in full for t in tokens):
        return 5
    return -1


def get_war3_node_defs() -> Dict[str, NodeDef]:
    if not _WAR3_NODE_DEFS:
        ensure_war3_api_loaded()
    return _WAR3_NODE_DEFS


def get_war3_node_meta(node_type: str) -> Optional[DynamicNodeMeta]:
    if not _WAR3_NODE_META:
        ensure_war3_api_loaded()
    return _WAR3_NODE_META.get(node_type)


# ---------------------------------------------------------------------------
# 自定义节点（Custom Nodes）注册表与持久化
# ---------------------------------------------------------------------------

def custom_node_spec_to_def(spec: Dict[str, Any]) -> Tuple[NodeDef, DynamicNodeMeta, Dict[str, Any]]:
    """将自定义节点字典规范转换为 (NodeDef, DynamicNodeMeta, 规范化spec)。"""
    raw_id = str(spec.get("node_type") or spec.get("id") or "custom_node")
    if not raw_id.startswith("custom_"):
        raw_id = f"custom_{raw_id}"
    ntype = sanitize_identifier(raw_id, "custom_node")
    if not ntype.startswith("custom_"):
        ntype = f"custom_{ntype}"

    title = str(spec.get("title") or ntype).strip() or ntype
    desc = str(spec.get("description") or "用户自定义蓝图节点")
    pure = bool(spec.get("pure", False))
    color = str(spec.get("color") or "#DB2777")
    imports_raw = spec.get("imports") or []
    imports = tuple(str(x).strip() for x in imports_raw if str(x).strip())
    code = str(spec.get("code") or "pass")

    in_pins: List[PinDef] = []
    norm_inputs: List[Dict[str, Any]] = []
    if not pure:
        in_pins.append(PinDef("exec", "", "exec"))
    seen_in: set[str] = {"exec"}
    for p in spec.get("inputs") or []:
        if not isinstance(p, dict):
            continue
        pname = sanitize_identifier(str(p.get("name") or ""), "")
        if not pname or pname in seen_in:
            continue
        seen_in.add(pname)
        ptype = str(p.get("pin_type") or p.get("type") or "any")
        if ptype not in PIN_TYPE_META or ptype == "exec":
            ptype = "any"
        plabel = str(p.get("label") or pname)
        pdef_val = p.get("default")
        if pdef_val is None and ptype in ("int", "float", "bool", "str"):
            pdef_val = _default_for_pin(ptype)
        in_pins.append(PinDef(pname, plabel, ptype, default=pdef_val))
        norm_inputs.append({"name": pname, "label": plabel, "pin_type": ptype, "default": pdef_val})

    out_pins: List[PinDef] = []
    norm_outputs: List[Dict[str, Any]] = []
    if not pure:
        out_pins.append(PinDef("then", "", "exec"))
    seen_out: set[str] = {"then"}
    for p in spec.get("outputs") or []:
        if not isinstance(p, dict):
            continue
        pname = sanitize_identifier(str(p.get("name") or ""), "")
        if not pname or pname in seen_out:
            continue
        seen_out.add(pname)
        ptype = str(p.get("pin_type") or p.get("type") or "any")
        if ptype not in PIN_TYPE_META or ptype == "exec":
            ptype = "any"
        plabel = str(p.get("label") or pname)
        out_pins.append(PinDef(pname, plabel, ptype))
        norm_outputs.append({"name": pname, "label": plabel, "pin_type": ptype})

    if pure and not out_pins:
        out_pins.append(PinDef("result", "输出", "any"))
        norm_outputs.append({"name": "result", "label": "输出", "pin_type": "any"})

    norm_spec = {
        "node_type": ntype,
        "title": title,
        "description": desc,
        "pure": pure,
        "color": color,
        "imports": list(imports),
        "inputs": norm_inputs,
        "outputs": norm_outputs,
        "code": code,
    }
    nd = NodeDef(
        node_type=ntype,
        title=title,
        category="custom",
        description=desc,
        inputs=tuple(in_pins),
        outputs=tuple(out_pins),
        pure=pure,
        is_event=False,
    )
    meta = DynamicNodeMeta(
        kind="custom",
        func_name=ntype,
        sub_category="自定义节点",
        color=color,
        imports=imports,
        code=code,
    )
    return nd, meta, norm_spec


def resolve_custom_nodes_path(project_root: Path) -> Path:
    src_dir = project_root / "src"
    if src_dir.is_dir():
        return src_dir / "blueprints" / "custom_nodes.json"
    return project_root / "blueprints" / "custom_nodes.json"


def register_custom_node(spec: Dict[str, Any]) -> Tuple[NodeDef, Dict[str, Any]]:
    nd, meta, norm = custom_node_spec_to_def(spec)
    _CUSTOM_NODE_DEFS[nd.node_type] = nd
    _CUSTOM_NODE_META[nd.node_type] = meta
    _CUSTOM_NODE_RAW[nd.node_type] = norm
    return nd, norm


def unregister_custom_node(node_type: str) -> bool:
    existed = node_type in _CUSTOM_NODE_DEFS
    _CUSTOM_NODE_DEFS.pop(node_type, None)
    _CUSTOM_NODE_META.pop(node_type, None)
    _CUSTOM_NODE_RAW.pop(node_type, None)
    return existed


def clear_custom_nodes() -> None:
    _CUSTOM_NODE_DEFS.clear()
    _CUSTOM_NODE_META.clear()
    _CUSTOM_NODE_RAW.clear()


def get_custom_node_defs() -> Dict[str, NodeDef]:
    return dict(_CUSTOM_NODE_DEFS)


def get_custom_node_specs() -> List[Dict[str, Any]]:
    return [copy.deepcopy(_CUSTOM_NODE_RAW[k]) for k in sorted(_CUSTOM_NODE_RAW.keys())]


def get_custom_node_spec(node_type: str) -> Optional[Dict[str, Any]]:
    raw = _CUSTOM_NODE_RAW.get(node_type)
    return copy.deepcopy(raw) if raw is not None else None


def get_custom_node_meta(node_type: str) -> Optional[DynamicNodeMeta]:
    return _CUSTOM_NODE_META.get(node_type)


def load_custom_nodes_for_project(project_root: Optional[Path]) -> List[Dict[str, Any]]:
    clear_custom_nodes()
    if project_root is None:
        return []
    path = resolve_custom_nodes_path(project_root)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw.get("nodes", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        for spec in items:
            if isinstance(spec, dict):
                register_custom_node(spec)
    except Exception:
        pass
    return get_custom_node_specs()


def save_custom_nodes_for_project(project_root: Path) -> Path:
    path = resolve_custom_nodes_path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "nodes": get_custom_node_specs(),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def import_python_function_as_custom_node(
    source_code: str,
    *,
    module_import_path: str = "",
    func_name: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """从 Python 函数源码自动解析签名与文档，一键生成自定义节点规范。"""
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return None

    target_fn: Optional[ast.FunctionDef] = None
    for stmt in tree.body:
        if isinstance(stmt, ast.FunctionDef):
            if func_name is None or stmt.name == func_name:
                target_fn = stmt
                break
    if target_fn is None:
        return None

    fn = target_fn.name
    short_doc, full_doc = _extract_short_cn_doc(ast.get_docstring(target_fn))
    ret_raw = _annotation_to_str(target_fn.returns)
    ret_pin = "None" if ret_raw in ("None", "NoneType") else _jass_type_to_pin_type(ret_raw)

    args = list(target_fn.args.args)
    defaults = list(target_fn.args.defaults)
    pad = len(args) - len(defaults)
    inputs: List[Dict[str, Any]] = []
    call_args: List[str] = []
    for idx, arg in enumerate(args):
        if arg.arg in ("self", "cls"):
            continue
        ptype = _jass_type_to_pin_type(_annotation_to_str(arg.annotation))
        def_val = _default_for_pin(ptype)
        if idx >= pad:
            try:
                def_val = ast.literal_eval(defaults[idx - pad])
            except Exception:
                pass
        inputs.append({"name": arg.arg, "label": arg.arg, "pin_type": ptype, "default": def_val})
        call_args.append(arg.arg)

    outputs: List[Dict[str, Any]] = []
    if ret_pin != "None":
        outputs.append({"name": "result", "label": "返回值", "pin_type": ret_pin})

    imports: List[str] = []
    if module_import_path.strip():
        imports.append(f"from {module_import_path.strip()} import {fn}")
        call_expr = f"{fn}({', '.join(call_args)})"
        body = f"result = {call_expr}" if outputs else call_expr
    else:
        # 直接内嵌函数源码并调用
        body = source_code.strip() + "\n" + (f"result = {fn}({', '.join(call_args)})" if outputs else f"{fn}({', '.join(call_args)})")

    _, _, norm = custom_node_spec_to_def({
        "node_type": f"custom_{fn}",
        "title": f"{short_doc} ({fn})" if short_doc else f"自定义: {fn}",
        "description": full_doc or f"导入自 Python 函数 `{fn}`",
        "pure": False,
        "color": "#DB2777",
        "imports": imports,
        "inputs": inputs,
        "outputs": outputs,
        "code": body,
    })
    return norm


# ---------------------------------------------------------------------------
# 统一动态节点解析接口（内置 + 自定义 + 魔兽原生 + JAPI）
# ---------------------------------------------------------------------------

def resolve_any_node_def(
    node_type: str,
    *,
    embedded_custom_specs: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Optional[NodeDef]:
    from .schema import NODE_DEFS

    nd = NODE_DEFS.get(node_type)
    if nd is not None:
        return nd
    nd = _CUSTOM_NODE_DEFS.get(node_type)
    if nd is not None:
        return nd
    if embedded_custom_specs and node_type in embedded_custom_specs:
        nd_emb, _, _ = custom_node_spec_to_def(embedded_custom_specs[node_type])
        return nd_emb
    if node_type.startswith(("war3_cj_", "war3_bj_", "war3_japi_", "war3_ai_")):
        return get_war3_node_defs().get(node_type)
    return None


def resolve_any_node_meta(
    node_type: str,
    *,
    embedded_custom_specs: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Optional[DynamicNodeMeta]:
    meta = _CUSTOM_NODE_META.get(node_type)
    if meta is not None:
        return meta
    if embedded_custom_specs and node_type in embedded_custom_specs:
        _, m_emb, _ = custom_node_spec_to_def(embedded_custom_specs[node_type])
        return m_emb
    if node_type.startswith(("war3_cj_", "war3_bj_", "war3_japi_", "war3_ai_")):
        return get_war3_node_meta(node_type)
    return None


# ---------------------------------------------------------------------------
# UI 设计器 (.ui.json) 联动扫描：自动提取项目布局 ID / 交互事件 / 绑定数据键
# ---------------------------------------------------------------------------

_UI_TPL_KEY_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")


@dataclass
class ProjectUICatalog:
    layouts: List[Tuple[str, str]]  # (layout_id, display_name)
    actions: List[Tuple[str, str, str, str]]  # (action_name, mode, layout_id, widget_label)
    data_keys: List[Tuple[str, str, str]]  # (data_key, layout_id, hint)
    layout_files: Dict[str, Path]  # layout_id -> .ui.json path


def scan_project_ui_layouts(project_root: Optional[Path]) -> ProjectUICatalog:
    """扫描项目 src/ui_layouts/*.ui.json，为蓝图编辑器提供布局 ID、按钮事件与绑定数据键智能下拉。"""
    layouts: List[Tuple[str, str]] = []
    actions: List[Tuple[str, str, str, str]] = []
    data_keys: List[Tuple[str, str, str]] = []
    layout_files: Dict[str, Path] = {}

    if project_root is None:
        return ProjectUICatalog(layouts=layouts, actions=actions, data_keys=data_keys, layout_files=layout_files)

    cand_dirs = [project_root / "src" / "ui_layouts", project_root / "ui_layouts"]
    ui_dir = next((d for d in cand_dirs if d.is_dir()), None)
    if ui_dir is None:
        return ProjectUICatalog(layouts=layouts, actions=actions, data_keys=data_keys, layout_files=layout_files)

    seen_actions: set[Tuple[str, str]] = set()
    seen_keys: set[Tuple[str, str]] = set()

    for p in sorted(ui_dir.glob("*.ui.json")):
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        fallback_id = p.name[:-8] if p.name.endswith(".ui.json") else p.stem
        lid = str(doc.get("id") or fallback_id).strip() or fallback_id
        lname = str(doc.get("name") or lid).strip() or lid
        layouts.append((lid, lname))
        layout_files[lid] = p

        pdata = doc.get("preview_data")
        if isinstance(pdata, dict):
            for k in sorted(pdata.keys()):
                ks = str(k).strip()
                if ks and (lid, ks) not in seen_keys:
                    seen_keys.add((lid, ks))
                    data_keys.append((ks, lid, "preview_data"))

        for w in doc.get("widgets") or []:
            if not isinstance(w, dict):
                continue
            props = w.get("props") if isinstance(w.get("props"), dict) else {}
            wid = str(w.get("id") or w.get("type") or "").strip()
            wlbl = str(w.get("name") or props.get("text") or props.get("title") or w.get("text") or w.get("title") or wid).strip()
            raw_act = str(w.get("action") or "").strip()
            amode = str(w.get("action_mode") or ("callback" if raw_act else "none")).strip()
            if amode in ("callback", "sync"):
                act_name = raw_act or f"ui:{wid}"
                if act_name and (act_name, amode) not in seen_actions:
                    seen_actions.add((act_name, amode))
                    actions.append((act_name, amode, lid, wlbl))

            # 提取 button_row / tabs / grid 内部动作（兼容 props 内嵌与顶层）
            for container in (props, w):
                for list_field in ("buttons", "items", "tabs"):
                    sub_items = container.get(list_field)
                    if isinstance(sub_items, list):
                        for si in sub_items:
                            if isinstance(si, dict):
                                sact = str(si.get("action") or "").strip()
                                smode = str(si.get("action_mode") or amode or "callback").strip()
                                if smode == "none":
                                    smode = "callback"
                                slbl = str(si.get("label") or si.get("title") or sact).strip()
                                if sact and (sact, smode) not in seen_actions:
                                    seen_actions.add((sact, smode))
                                    actions.append((sact, smode, lid, slbl))

            for kfield, khint in (("bind_key", "bind_key"), ("visible_key", "visible_key")):
                kv = str(w.get(kfield) or "").strip()
                if kv and (lid, kv) not in seen_keys:
                    seen_keys.add((lid, kv))
                    data_keys.append((kv, lid, f"{wlbl} · {khint}"))

            for container in (props, w):
                for tfield in ("text", "title", "right_text", "overlay", "value", "tooltip", "action_payload", "icon", "model_path", "label"):
                    tv = container.get(tfield)
                    if isinstance(tv, str) and "{{" in tv:
                        for m in _UI_TPL_KEY_RE.finditer(tv):
                            kv = m.group(1).strip()
                            if kv and (lid, kv) not in seen_keys:
                                seen_keys.add((lid, kv))
                                data_keys.append((kv, lid, f"{wlbl} · {{{{{kv}}}}}"))

    return ProjectUICatalog(layouts=layouts, actions=actions, data_keys=data_keys, layout_files=layout_files)


# ---------------------------------------------------------------------------
# 全链路资源浏览器目录：项目 assets/ + 地图 resource/ + 魔兽原版精选 MPQ 预设 + 策划配表
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AssetEntry:
    path: str           # 写入蓝图节点的规范路径（魔兽反斜杠或相对路径）
    label: str          # 中文/可读显示名
    source: str         # "project" | "map" | "war3"
    kind: str           # "model" | "sound" | "image"
    size_bytes: int = 0
    disk_path: str = ""  # 若存在于本地磁盘则记录绝对路径（供试听/缩略图预览）


BUILTIN_WAR3_MODELS: Tuple[Tuple[str, str], ...] = (
    (r"Abilities\Spells\Human\HolyBolt\HolyBoltSpecialArt.mdl", "圣光术光柱"),
    (r"Abilities\Spells\Human\Resurrect\ResurrectTarget.mdl", "复活圣光柱"),
    (r"Abilities\Spells\Human\ReviveHuman\ReviveHuman.mdl", "英雄复活圣光"),
    (r"Abilities\Spells\Human\ThunderClap\ThunderClapCaster.mdl", "雷霆一击震地"),
    (r"Abilities\Spells\Human\FlameStrike\FlameStrike1.mdl", "烈焰风暴火柱"),
    (r"Abilities\Spells\Human\Blizzard\BlizzardTarget.mdl", "暴风雪冰柱"),
    (r"Abilities\Spells\Human\MassTeleport\MassTeleportCaster.mdl", "群体传送法阵"),
    (r"Abilities\Spells\Human\Heal\HealTarget.mdl", "治疗星光"),
    (r"Abilities\Spells\Human\Avatar\AvatarCaster.mdl", "天神下凡光爆"),
    (r"Abilities\Spells\Human\DivineShield\DivineShieldTarget.mdl", "圣盾光罩"),
    (r"Abilities\Spells\Undead\FrostNova\FrostNovaTarget.mdl", "霜冻新星冰爆"),
    (r"Abilities\Spells\Undead\DeathCoil\DeathCoilSpecialArt.mdl", "死亡缠绕黑爆"),
    (r"Abilities\Spells\Undead\AnimateDead\AnimateDeadTarget.mdl", "操纵死尸紫光"),
    (r"Abilities\Spells\Undead\DarkRitual\DarkRitualTarget.mdl", "黑暗仪式暗影"),
    (r"Abilities\Spells\Undead\DeathandDecay\DeathandDecayTarget.mdl", "死亡凋零黑雾"),
    (r"Abilities\Spells\Orc\WarStomp\WarStompCaster.mdl", "战争践踏震波"),
    (r"Abilities\Spells\Orc\FeralSpirit\feralspiritdone.mdl", "野性幽魂召唤烟"),
    (r"Abilities\Spells\Orc\Bloodlust\BloodlustTarget.mdl", "嗜血术红光"),
    (r"Abilities\Spells\Orc\MirrorImage\MirrorImageCaster.mdl", "镜像烟雾"),
    (r"Abilities\Spells\NightElf\Starfall\StarfallTarget.mdl", "群星坠落星光"),
    (r"Abilities\Spells\NightElf\Blink\BlinkCaster.mdl", "闪烁残影"),
    (r"Abilities\Spells\NightElf\Tranquility\TranquilityTarget.mdl", "宁静绿雨"),
    (r"Abilities\Spells\NightElf\EntanglingRoots\EntanglingRootsTarget.mdl", "纠缠根须"),
    (r"Abilities\Spells\Other\Levelup\LevelupCaster.mdl", "英雄升级金光"),
    (r"Abilities\Spells\Other\Incinerate\FireLordDeathExplode.mdl", "烈焰大爆炸"),
    (r"Abilities\Spells\Other\Doom\DoomDeath.mdl", "末日审判爆裂"),
    (r"Abilities\Spells\Other\Monsoon\MonsoonBoltTarget.mdl", "季风落雷闪电"),
    (r"Abilities\Spells\Other\Stampede\StampedeMissileDeath.mdl", "血爆冲击"),
    (r"Abilities\Spells\Items\AIlm\AIlmTarget.mdl", "强化升级闪光"),
    (r"Abilities\Spells\Items\AIre\AIreTarget.mdl", "生命恢复绿光"),
    (r"Abilities\Spells\Items\AIma\AImaTarget.mdl", "魔法恢复蓝光"),
    (r"Abilities\Weapons\FireBallMissile\FireBallMissile.mdl", "弹道 · 烈焰火球"),
    (r"Abilities\Weapons\LichMissile\LichMissile.mdl", "弹道 · 冰霜法球"),
    (r"Abilities\Weapons\NecromancerMissile\NecromancerMissile.mdl", "弹道 · 暗影箭"),
    (r"Abilities\Weapons\PhoenixMissile\Phoenix_Missile.mdl", "弹道 · 凤凰火球"),
    (r"Objects\Spawnmodels\Other\NeutralBuildingExplosion\NeutralBuildingExplosion.mdl", "建筑大爆炸"),
)

BUILTIN_WAR3_SOUNDS: Tuple[Tuple[str, str], ...] = (
    (r"Sound\Interface\GoodJob.wav", "任务完成 / 成功提示"),
    (r"Sound\Interface\QuestCompleted.wav", "主线完成号角"),
    (r"Sound\Interface\QuestNew.wav", "新任务提示音"),
    (r"Sound\Interface\SecretFound.wav", "发现宝藏 / 里程碑"),
    (r"Sound\Interface\Warning.wav", "警报提示音"),
    (r"Sound\Interface\Error.wav", "错误 / 金币不足"),
    (r"Sound\Interface\MouseClick1.wav", "按钮点击音"),
    (r"Sound\Interface\HeroDropItem1.wav", "拾取 / 装备物品"),
    (r"Sound\Interface\ItemReceived.wav", "获得道具"),
    (r"Sound\Interface\ReceiveGold.wav", "获得金币叮当"),
    (r"Sound\Interface\HeroLevelUp1.wav", "英雄升级音效"),
    (r"Sound\Interface\ClanInvitation.wav", "Boss 预警号角"),
    (r"Sound\Interface\Hint.wav", "系统消息轻提示"),
    (r"Sound\Interface\BattleNetTick.wav", "倒计时滴答"),
    (r"Sound\Interface\ArrangeTeams.wav", "波次开战鼓点"),
    (r"Abilities\Spells\Human\HolyBolt\HolyBolt.wav", "技能 · 圣光术"),
    (r"Abilities\Spells\Human\ThunderClap\ThunderClapCaster.wav", "技能 · 雷霆一击"),
    (r"Abilities\Spells\Undead\FrostNova\FrostNovaTarget1.wav", "技能 · 霜冻新星"),
    (r"Abilities\Spells\Human\FlameStrike\FlameStrikeTargetWave1.wav", "技能 · 烈焰风暴"),
    (r"Sound\Music\mp3Music\Human1.mp3", "BGM · 人族主旋律"),
    (r"Sound\Music\mp3Music\Orc1.mp3", "BGM · 兽族战鼓"),
    (r"Sound\Music\mp3Music\Undead1.mp3", "BGM · 亡灵史诗"),
)

BUILTIN_WAR3_IMAGES: Tuple[Tuple[str, str], ...] = (
    (r"ReplaceableTextures\CommandButtons\BTNHeroPaladin.blp", "图标 · 圣骑士"),
    (r"ReplaceableTextures\CommandButtons\BTNHeroArchMage.blp", "图标 · 大法师"),
    (r"ReplaceableTextures\CommandButtons\BTNHeroBlademaster.blp", "图标 · 剑圣"),
    (r"ReplaceableTextures\CommandButtons\BTNHeroDemonHunter.blp", "图标 · 恶魔猎手"),
    (r"ReplaceableTextures\CommandButtons\BTNHeroDeathKnight.blp", "图标 · 死亡骑士"),
    (r"ReplaceableTextures\CommandButtons\BTNHeroLich.blp", "图标 · 巫妖"),
    (r"ReplaceableTextures\CommandButtons\BTNHolyBolt.blp", "图标 · 圣光术"),
    (r"ReplaceableTextures\CommandButtons\BTNDivineIntervention.blp", "图标 · 圣盾无敌"),
    (r"ReplaceableTextures\CommandButtons\BTNThunderClap.blp", "图标 · 雷霆一击"),
    (r"ReplaceableTextures\CommandButtons\BTNBlizzard.blp", "图标 · 暴风雪"),
    (r"ReplaceableTextures\CommandButtons\BTNWallOfFire.blp", "图标 · 烈焰风暴"),
    (r"ReplaceableTextures\CommandButtons\BTNGlacier.blp", "图标 · 霜冻新星"),
    (r"ReplaceableTextures\CommandButtons\BTNCriticalStrike.blp", "图标 · 致命一击"),
    (r"ReplaceableTextures\CommandButtons\BTNSteelMelee.blp", "图标 · 圣剑强化"),
    (r"ReplaceableTextures\CommandButtons\BTNHumanArmorUpOne.blp", "图标 · 圣盾护甲"),
    (r"ReplaceableTextures\CommandButtons\BTNBootsOfSpeed.blp", "图标 · 速度之靴"),
    (r"ReplaceableTextures\CommandButtons\BTNPotionGreenSmall.blp", "图标 · 生命药水"),
    (r"ReplaceableTextures\CommandButtons\BTNPotionBlueSmall.blp", "图标 · 魔法药水"),
    (r"ReplaceableTextures\CommandButtons\BTNChestOfGold.blp", "图标 · 金币宝箱"),
    (r"ReplaceableTextures\CommandButtons\BTNSkull.blp", "图标 · Boss 骷髅"),
    (r"UI\Feedback\Resources\ResourceGold.blp", "界面 · 金币图标"),
    (r"UI\Feedback\Resources\ResourceLumber.blp", "界面 · 木材图标"),
    (r"UI\Feedback\Resources\ResourceSupply.blp", "界面 · 人口图标"),
    (r"ReplaceableTextures\CameraMasks\White_mask.blp", "滤镜 · 白色全屏遮罩"),
)

_ASSET_EXTS_BY_KIND: Dict[str, Tuple[str, ...]] = {
    "model": (".mdx", ".mdl"),
    "sound": (".wav", ".mp3", ".flac", ".ogg"),
    "image": (".blp", ".png", ".jpg", ".jpeg", ".tga", ".dds"),
}

_ASSET_SUBDIR_BY_KIND: Dict[str, str] = {
    "model": "models",
    "sound": "sounds",
    "image": "textures",
}


def scan_project_assets(
    project_root: Optional[Path],
    map_lni_dir: Optional[Path] = None,
    kind: str = "model",
) -> List[AssetEntry]:
    """扫描项目 assets/、src/assets/、地图 resource/ 与魔兽原版精选库，返回统一资源条目。"""
    exts = _ASSET_EXTS_BY_KIND.get(kind, _ASSET_EXTS_BY_KIND["model"])
    entries: List[AssetEntry] = []
    seen_low: set[str] = set()

    def _scan_dir(base_dir: Optional[Path], source: str) -> None:
        if base_dir is None or not base_dir.is_dir():
            return
        try:
            for p in sorted(base_dir.rglob("*")):
                if not p.is_file() or p.suffix.lower() not in exts:
                    continue
                rel = str(p.relative_to(base_dir)).replace("/", "\\")
                key = rel.lower()
                if key in seen_low:
                    continue
                seen_low.add(key)
                try:
                    sz = p.stat().st_size
                except OSError:
                    sz = 0
                entries.append(
                    AssetEntry(
                        path=rel,
                        label=p.stem,
                        source=source,
                        kind=kind,
                        size_bytes=sz,
                        disk_path=str(p),
                    )
                )
        except Exception:
            pass

    if project_root is not None:
        _scan_dir(Path(project_root) / "assets", "project")
        _scan_dir(Path(project_root) / "src" / "assets", "project")
    if map_lni_dir is not None:
        _scan_dir(Path(map_lni_dir) / "resource", "map")

    presets = {
        "model": BUILTIN_WAR3_MODELS,
        "sound": BUILTIN_WAR3_SOUNDS,
        "image": BUILTIN_WAR3_IMAGES,
    }.get(kind, ())
    for p_str, lbl in presets:
        key = p_str.lower()
        if key not in seen_low:
            seen_low.add(key)
            entries.append(AssetEntry(path=p_str, label=lbl, source="war3", kind=kind))

    return entries


def import_external_asset_to_project(
    src_file: Path,
    project_root: Path,
    kind: str = "model",
) -> str:
    """将外部模型/音效/贴图归档复制到项目 assets/{models|sounds|textures}/，返回魔兽地图可用的相对路径。"""
    src = Path(src_file).resolve()
    assets_root = (Path(project_root) / "assets").resolve()
    src_assets_root = (Path(project_root) / "src" / "assets").resolve()

    # 若已在项目 assets/ 或 src/assets/ 内，直接返回规范相对路径，不重复拷贝
    for root in (assets_root, src_assets_root):
        try:
            rel = src.relative_to(root)
            return str(rel).replace("/", "\\")
        except ValueError:
            pass

    sub = _ASSET_SUBDIR_BY_KIND.get(kind, "misc")
    dst_dir = assets_root / sub
    dst_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9._\-\u4e00-\u9fff]", "_", src.name)
    dst = dst_dir / safe_name
    if dst.exists() and dst.resolve() != src:
        stem, suf = dst.stem, dst.suffix
        idx = 2
        while (dst_dir / f"{stem}_{idx}{suf}").exists():
            idx += 1
        dst = dst_dir / f"{stem}_{idx}{suf}"
    shutil.copy2(src, dst)
    return str(dst.relative_to(assets_root)).replace("/", "\\")


def scan_project_data_tables(project_root: Optional[Path]) -> List[str]:
    """扫描项目 tables/ 与 src/data/ 中可用的策划配表名称列表。"""
    if project_root is None:
        return []
    names: set[str] = set()
    p = Path(project_root)
    tables_dir = p / "tables"
    if tables_dir.is_dir():
        for f in tables_dir.rglob("*"):
            if f.is_file() and f.suffix.lower() in (".xlsx", ".csv") and not f.name.startswith("~$"):
                names.add(f.stem)
    data_dir = p / "src" / "data"
    if data_dir.is_dir():
        for f in data_dir.glob("*.json"):
            if not f.name.startswith("."):
                names.add(f.stem)
        for f in data_dir.glob("*.py"):
            if f.stem not in ("__init__", "version") and not f.name.startswith("_"):
                names.add(f.stem)
    return sorted(names)
