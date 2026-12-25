"""魔兽3 Lni 物编 (table/*.ini) 读写引擎与 w3x2lni 原版基表检索。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# 7 大物编分类定义：(key, 中文名, ini文件名, 自动ID默认前缀, 推荐原版默认父模板)
OBJECT_CATEGORIES: Tuple[Tuple[str, str, str, str, str], ...] = (
    ("unit", "单位", "unit.ini", "h", "hfoo"),
    ("item", "物品", "item.ini", "I", "afac"),
    ("ability", "技能", "ability.ini", "A", "AHhb"),
    ("buff", "魔法效果", "buff.ini", "B", "BHds"),
    ("upgrade", "科技升级", "upgrade.ini", "R", "Rhme"),
    ("destructable", "可破坏物", "destructable.ini", "B", "LTlt"),
    ("doodad", "装饰物", "doodad.ini", "D", "LOtr"),
)

CATEGORY_BY_KEY: Dict[str, Tuple[str, str, str, str, str]] = {c[0]: c for c in OBJECT_CATEGORIES}

# 各分类常用中文字段：(Lni键名, 中文标签, 值类型 str|int|float|raw)
COMMON_FIELDS: Dict[str, List[Tuple[str, str, str]]] = {
    "unit": [
        ("Name", "名称 (Name)", "str"),
        ("Propernames", "称谓/英雄名 (Propernames)", "str"),
        ("Tip", "提示 - 基础 (Tip)", "str"),
        ("Ubertip", "提示 - 扩展 (Ubertip)", "str"),
        ("file", "模型文件 (file)", "str"),
        ("Art", "图标 - 游戏界面 (Art)", "str"),
        ("HP", "生命最大值 (HP)", "int"),
        ("regenHP", "生命回复速率 (regenHP)", "float"),
        ("manaN", "魔法最大值 (manaN)", "int"),
        ("mana0", "初始魔法 (mana0)", "int"),
        ("regenMana", "魔法回复速率 (regenMana)", "float"),
        ("def", "基础护甲 (def)", "float"),
        ("defType", "护甲类型 (defType)", "str"),
        ("dmgplus1", "攻击1 - 基础伤害 (dmgplus1)", "int"),
        ("dice1", "攻击1 - 骰子数 (dice1)", "int"),
        ("sides1", "攻击1 - 骰子面数 (sides1)", "int"),
        ("cool1", "攻击1 - 攻击间隔 (cool1)", "float"),
        ("rangeN1", "攻击1 - 攻击范围 (rangeN1)", "int"),
        ("atkType1", "攻击1 - 攻击类型 (atkType1)", "str"),
        ("spd", "移动速度 (spd)", "int"),
        ("modelScale", "模型缩放 (modelScale)", "float"),
        ("scale", "选择缩放 (scale)", "float"),
        ("collision", "碰撞体积 (collision)", "float"),
        ("abilList", "普通技能列表 (abilList)", "str"),
        ("heroAbilList", "英雄技能列表 (heroAbilList)", "str"),
        ("goldcost", "黄金消耗 (goldcost)", "int"),
        ("lumbercost", "木材消耗 (lumbercost)", "int"),
        ("STR", "初始力量 (STR)", "int"),
        ("AGI", "初始敏捷 (AGI)", "int"),
        ("INT", "初始智力 (INT)", "int"),
        ("STRplus", "每级力量 (STRplus)", "float"),
        ("AGIplus", "每级敏捷 (AGIplus)", "float"),
        ("INTplus", "每级智力 (INTplus)", "float"),
        ("Primary", "主属性 STR/AGI/INT (Primary)", "str"),
        ("race", "种族 (race)", "str"),
    ],
    "item": [
        ("Name", "名称 (Name)", "str"),
        ("Tip", "提示 - 基础 (Tip)", "str"),
        ("Ubertip", "提示 - 扩展 (Ubertip)", "str"),
        ("Description", "说明 (Description)", "str"),
        ("file", "模型文件 (file)", "str"),
        ("Art", "图标 (Art)", "str"),
        ("abilList", "物品技能列表 (abilList)", "str"),
        ("goldcost", "黄金消耗 (goldcost)", "int"),
        ("lumbercost", "木材消耗 (lumbercost)", "int"),
        ("uses", "使用次数 (uses)", "int"),
        ("usable", "可主动使用 0/1 (usable)", "int"),
        ("perishable", "使用完消失 0/1 (perishable)", "int"),
        ("droppable", "可丢弃 0/1 (droppable)", "int"),
        ("sellable", "可出售 0/1 (sellable)", "int"),
        ("class", "物品分类 (class)", "str"),
        ("Level", "物品等级 (Level)", "int"),
        ("scale", "模型缩放 (scale)", "float"),
        ("Hotkey", "快捷键 (Hotkey)", "str"),
    ],
    "ability": [
        ("Name", "名称 (Name)", "str"),
        ("Tip", "提示 - 普通 (Tip)", "raw"),
        ("Ubertip", "提示 - 扩展 (Ubertip)", "raw"),
        ("Art", "图标 - 普通 (Art)", "str"),
        ("ResearchArt", "图标 - 学习 (ResearchArt)", "str"),
        ("Hotkey", "快捷键 (Hotkey)", "str"),
        ("Buttonpos_1", "按钮位置 X (Buttonpos_1)", "int"),
        ("Buttonpos_2", "按钮位置 Y (Buttonpos_2)", "int"),
        ("levels", "技能等级数 (levels)", "int"),
        ("hero", "英雄技能 0/1 (hero)", "int"),
        ("item", "物品技能 0/1 (item)", "int"),
        ("Cool", "冷却时间 (Cool)", "raw"),
        ("Cost", "魔法消耗 (Cost)", "raw"),
        ("Rng", "施法距离 (Rng)", "raw"),
        ("Area", "影响区域 (Area)", "raw"),
        ("Dur", "持续时间-普通 (Dur)", "raw"),
        ("HeroDur", "持续时间-英雄 (HeroDur)", "raw"),
        ("targs", "允许目标 (targs)", "raw"),
        ("CasterArt", "施法者特效 (CasterArt)", "str"),
        ("TargetArt", "目标特效 (TargetArt)", "str"),
        ("EffectArt", "效果特效 (EffectArt)", "str"),
        ("DataA", "数据A (DataA)", "raw"),
        ("DataB", "数据B (DataB)", "raw"),
        ("DataC", "数据C (DataC)", "raw"),
        ("DataD", "数据D (DataD)", "raw"),
    ],
    "buff": [
        ("Bufftip", "名称提示 (Bufftip)", "str"),
        ("Buffubertip", "扩展说明 (Buffubertip)", "str"),
        ("EditorName", "编辑器名称 (EditorName)", "str"),
        ("Buffart", "图标 (Buffart)", "str"),
        ("TargetArt", "目标特效 (TargetArt)", "str"),
        ("Targetattach", "特效附加点 (Targetattach)", "str"),
        ("EffectArt", "效果特效 (EffectArt)", "str"),
        ("Missileart", "投射物图像 (Missileart)", "str"),
    ],
    "upgrade": [
        ("Name", "名称 (Name)", "raw"),
        ("Tip", "提示 (Tip)", "raw"),
        ("Ubertip", "扩展说明 (Ubertip)", "raw"),
        ("Art", "图标 (Art)", "raw"),
        ("maxlevel", "最大等级 (maxlevel)", "int"),
        ("goldbase", "基础黄金消耗 (goldbase)", "int"),
        ("goldmod", "每级黄金增量 (goldmod)", "int"),
        ("lumberbase", "基础木材消耗 (lumberbase)", "int"),
        ("lumbermod", "每级木材增量 (lumbermod)", "int"),
        ("timebase", "基础研究时间 (timebase)", "int"),
        ("Hotkey", "快捷键 (Hotkey)", "raw"),
    ],
    "destructable": [
        ("Name", "名称 (Name)", "str"),
        ("EditorSuffix", "编辑器后缀 (EditorSuffix)", "str"),
        ("category", "类别 (category)", "str"),
        ("tilesets", "适用地形 (tilesets)", "str"),
        ("tilesetSpecific", "地形专属数据 0/1 (tilesetSpecific)", "int"),
        ("UserList", "显示在用户指定列表 0/1 (UserList)", "int"),
        ("file", "模型文件 (file)", "str"),
        ("numVar", "模型变体数 (numVar)", "int"),
        ("texFile", "可替换纹理文件 (texFile)", "str"),
        ("texID", "可替换纹理 ID (texID)", "int"),
        ("portraitmodel", "头像模型 (portraitmodel)", "str"),
        ("shadow", "阴影贴图 (shadow)", "str"),
        ("minScale", "最小缩放 (minScale)", "float"),
        ("maxScale", "最大缩放 (maxScale)", "float"),
        ("canPlaceRandScale", "放置时随机缩放 0/1 (canPlaceRandScale)", "int"),
        ("fixedRot", "固定旋转角度 (fixedRot)", "float"),
        ("maxPitch", "最大俯仰角/度 (maxPitch)", "float"),
        ("maxRoll", "最大滚动角/度 (maxRoll)", "float"),
        ("colorR", "颜色染色 - 红 (colorR)", "int"),
        ("colorG", "颜色染色 - 绿 (colorG)", "int"),
        ("colorB", "颜色染色 - 蓝 (colorB)", "int"),
        ("flyH", "飞行/悬浮高度 (flyH)", "float"),
        ("occH", "视野遮挡高度 (occH)", "float"),
        ("selSize", "选择尺寸 - 编辑器 (selSize)", "float"),
        ("selcircsize", "选择圆圈 - 游戏内 (selcircsize)", "float"),
        ("lightweight", "轻量级模型 0/1 (lightweight)", "int"),
        ("useClickHelper", "显示点击辅助框 0/1 (useClickHelper)", "int"),
        ("canPlaceDead", "面板显示死亡版本 0/1 (canPlaceDead)", "int"),
        ("deathSnd", "死亡音效 (deathSnd)", "str"),
        ("HP", "生命值 (HP)", "float"),
        ("armor", "护甲类型 (armor)", "str"),
        ("targType", "作为目标类型 (targType)", "str"),
        ("selectable", "游戏内可选中 0/1 (selectable)", "int"),
        ("fogVis", "战争迷雾中可见 0/1 (fogVis)", "int"),
        ("fogRadius", "迷雾视野半径 (fogRadius)", "float"),
        ("fatLOS", "宽阔视野阻挡 0/1 (fatLOS)", "int"),
        ("radius", "放置/碰撞半径 (radius)", "float"),
        ("pathTex", "路径纹理 (pathTex)", "str"),
        ("pathTexDeath", "死亡路径纹理 (pathTexDeath)", "str"),
        ("walkable", "可行走 0/1 (walkable)", "int"),
        ("onCliffs", "可置于悬崖 0/1 (onCliffs)", "int"),
        ("onWater", "可置于水面 0/1 (onWater)", "int"),
        ("cliffHeight", "悬崖层高 (cliffHeight)", "int"),
        ("buildTime", "建造时间 (buildTime)", "int"),
        ("repairTime", "修理时间 (repairTime)", "int"),
        ("goldRep", "修理金币消耗 (goldRep)", "int"),
        ("lumberRep", "修理木材消耗 (lumberRep)", "int"),
        ("showInMM", "小地图显示 0/1 (showInMM)", "int"),
        ("useMMColor", "小地图自定义颜色 0/1 (useMMColor)", "int"),
        ("MMRed", "小地图颜色 - 红 (MMRed)", "int"),
        ("MMGreen", "小地图颜色 - 绿 (MMGreen)", "int"),
        ("MMBlue", "小地图颜色 - 蓝 (MMBlue)", "int"),
    ],
    "doodad": [
        ("Name", "名称 (Name)", "str"),
        ("category", "类别 (category)", "str"),
        ("tilesets", "适用地形 (tilesets)", "str"),
        ("tilesetSpecific", "地形专属数据 0/1 (tilesetSpecific)", "int"),
        ("UserList", "显示在用户指定列表 0/1 (UserList)", "int"),
        ("file", "模型文件 (file)", "str"),
        ("numVar", "模型变体数 (numVar)", "int"),
        ("defScale", "默认缩放 (defScale)", "float"),
        ("minScale", "最小缩放 (minScale)", "float"),
        ("maxScale", "最大缩放 (maxScale)", "float"),
        ("canPlaceRandScale", "放置时随机缩放 0/1 (canPlaceRandScale)", "int"),
        ("fixedRot", "固定旋转角度 (fixedRot)", "float"),
        ("maxPitch", "最大俯仰角/度 (maxPitch)", "float"),
        ("maxRoll", "最大滚动角/度 (maxRoll)", "float"),
        ("vertR", "变体染色 - 红 (vertR)", "raw"),
        ("vertG", "变体染色 - 绿 (vertG)", "raw"),
        ("vertB", "变体染色 - 蓝 (vertB)", "raw"),
        ("shadow", "显示阴影 0/1 (shadow)", "int"),
        ("showInFog", "战争迷雾中显示 0/1 (showInFog)", "int"),
        ("animInFog", "战争迷雾中播放动画 0/1 (animInFog)", "int"),
        ("visRadius", "可见半径 (visRadius)", "float"),
        ("selSize", "选择尺寸 (selSize)", "float"),
        ("ignoreModelClick", "忽略模型点击 0/1 (ignoreModelClick)", "int"),
        ("useClickHelper", "显示点击辅助框 0/1 (useClickHelper)", "int"),
        ("soundLoop", "循环环境音效 (soundLoop)", "str"),
        ("pathTex", "路径纹理 (pathTex)", "str"),
        ("walkable", "可行走 0/1 (walkable)", "int"),
        ("onCliffs", "可置于悬崖 0/1 (onCliffs)", "int"),
        ("onWater", "可置于水面 0/1 (onWater)", "int"),
        ("floats", "水面漂浮 0/1 (floats)", "int"),
        ("showInMM", "小地图显示 0/1 (showInMM)", "int"),
        ("useMMColor", "小地图自定义颜色 0/1 (useMMColor)", "int"),
        ("MMRed", "小地图颜色 - 红 (MMRed)", "int"),
        ("MMGreen", "小地图颜色 - 绿 (MMGreen)", "int"),
        ("MMBlue", "小地图颜色 - 蓝 (MMBlue)", "int"),
    ],
}


@dataclass
class ObjectEntry:
    """单个 Lni 物编条目（[ID] 段）。"""

    obj_id: str
    fields: Dict[str, str] = field(default_factory=dict)  # key -> 原始 Lni 右值文本

    @property
    def parent_id(self) -> str:
        return unquote_lni_value(self.fields.get("_parent", ""))

    @property
    def parent(self) -> str:
        return self.parent_id

    @parent.setter
    def parent(self, val: str) -> None:
        if val:
            self.fields["_parent"] = format_lni_value(val, "str")

    def get_raw(self, key: str) -> Optional[str]:
        if key in self.fields:
            return self.fields[key]
        kl = key.lower()
        for k, v in self.fields.items():
            if k.lower() == kl:
                return v
        return None

    def set_raw(self, key: str, raw_val: str) -> None:
        kl = key.lower()
        for k in list(self.fields.keys()):
            if k.lower() == kl and k != key:
                del self.fields[k]
        self.fields[key] = raw_val

    def delete_key(self, key: str) -> None:
        kl = key.lower()
        for k in list(self.fields.keys()):
            if k.lower() == kl:
                del self.fields[k]

    def display_name(self, base_lookup: Optional[Dict[str, Dict[str, str]]] = None) -> str:
        for k in ("Name", "EditorName", "Bufftip", "Tip"):
            raw = self.get_raw(k)
            if raw is not None:
                v = unquote_lni_value(raw)
                if v:
                    return v
        pid = self.parent_id or self.obj_id
        if base_lookup and pid in base_lookup:
            base = base_lookup[pid]
            for k in ("Name", "name", "EditorName", "editorname", "Bufftip", "bufftip"):
                if k in base and base[k]:
                    nm = str(base[k]).strip()
                    suf = str(base.get("editorsuffix", "")).strip()
                    if suf and suf not in nm:
                        return f"{nm} {suf}"
                    return nm
        return self.obj_id


def unquote_lni_value(raw: str) -> str:
    """将 Lni 右值（双引号字符串、[=[长字符串]=] 或 {1 = "..."}）转为可读文本（正确处理 \\n 与 \\\\ 转义顺序）。"""
    s = (raw or "").strip()
    if not s:
        return ""
    m_long = re.match(r"^\[(=*)\[(.*)\]\1\]$", s, re.DOTALL)
    if m_long:
        return m_long.group(2)

    def _unescape_lua_str(inner: str) -> str:
        def _repl(m: re.Match) -> str:
            ch = m.group(1)
            if ch == "n":
                return "\n"
            if ch == "r":
                return ""
            if ch == "t":
                return "\t"
            if ch == '"':
                return '"'
            if ch == "\\":
                return "\\"
            return "\\" + ch

        return re.sub(r"\\(.)", _repl, inner)

    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return _unescape_lua_str(s[1:-1])
    if s.startswith("{") and s.endswith("}"):
        m_first = re.search(r'"((?:\\.|[^"\\])*)"', s)
        if m_first:
            return _unescape_lua_str(m_first.group(1))
    return s


def normalize_number_str(val: str, vtype: str) -> str:
    """按数值类型规范化显示字符串（int 去小数；float 最多保留 4 位小数并去除多余尾零）。"""
    s = (val or "").strip()
    if not s:
        return ""
    if vtype == "int":
        try:
            return str(int(round(float(s))))
        except ValueError:
            return s
    if vtype == "float":
        try:
            f = round(float(s), 4)
            if abs(f) < 1e-9:
                return "0"
            out = f"{f:.4f}".rstrip("0").rstrip(".")
            return out or "0"
        except ValueError:
            return s
    return s


def format_lni_value(val: str, vtype: str = "str") -> str:
    """根据类型将用户输入格式化为合法的 w3x2lni Lni 右值（浮点数最多保留 4 位小数）。"""
    s = (val or "").strip()
    if vtype == "int":
        try:
            return str(int(float(s)))
        except ValueError:
            return "0"
    if vtype == "float":
        try:
            f = round(float(s), 4)
            if abs(f) < 1e-9:
                return "0"
            return f"{f:.4f}".rstrip("0").rstrip(".") or "0"
        except ValueError:
            return "0"
    if vtype == "raw":
        # 如果用户已经写了 { ... } 或 "..." 或纯数字，直接保留
        if not s:
            return '""'
        if (s.startswith("{") and s.endswith("}")) or (s.startswith('"') and s.endswith('"')) or s.startswith("[="):
            return s
        try:
            float(s)
            return s
        except ValueError:
            pass
    # 默认字符串格式
    if "\n" in val or '"' in val:
        return f"[=[\n{val}\n]=]" if "\n" in val else f"[=[{val}]=]"
    escaped = val.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _brace_delta_outside_strings(line: str) -> int:
    """Count net `{` minus `}` ignoring double-quoted string literals and `--` comments."""
    delta = 0
    in_str = False
    esc = False
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == "-" and i + 1 < n and line[i + 1] == "-":
                break
            if ch == '"':
                in_str = True
            elif ch == "{":
                delta += 1
            elif ch == "}":
                delta -= 1
        i += 1
    return delta


def parse_lni_ini(text: str) -> List[ObjectEntry]:
    """解析 w3x2lni table/*.ini（完整支持多行 [=[...]=] 与引号安全 { ... } 块）。"""
    if len(text) > 32 * 1024 * 1024:
        raise ValueError("Lni table INI exceeds 32 MiB safety limit")
    entries: List[ObjectEntry] = []
    current: Optional[ObjectEntry] = None
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    total = len(lines)

    sec_re = re.compile(r"^\s*\[([^\]]+)\]\s*$")
    kv_re = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*=\s*(.*)$")

    while i < total:
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("--") or stripped.startswith("//"):
            i += 1
            continue

        m_sec = sec_re.match(line)
        if m_sec:
            sec_id = m_sec.group(1).strip().strip('"').strip("'")
            current = ObjectEntry(obj_id=sec_id, fields={})
            entries.append(current)
            i += 1
            continue

        if current is not None:
            m_kv = kv_re.match(line)
            if m_kv:
                key = m_kv.group(1).strip()
                val = m_kv.group(2).rstrip()
                # 多行 Lua 长字符串 [=[ ... ]=]
                m_long_open = re.match(r"^\[(=*)\[", val.lstrip())
                if m_long_open:
                    eq = m_long_open.group(1)
                    close_tok = f"]{eq}]"
                    if close_tok not in val[val.find(m_long_open.group(0)) + len(m_long_open.group(0)) :]:
                        buf = [val]
                        i += 1
                        while i < total:
                            buf.append(lines[i])
                            if close_tok in lines[i]:
                                break
                            i += 1
                        val = "\n".join(buf)
                # 多行表 { ... }（引号感知括号计数，防止文案里的 { 或 } 破坏结构）
                elif val.lstrip().startswith("{") and _brace_delta_outside_strings(val) > 0:
                    depth = _brace_delta_outside_strings(val)
                    buf = [val]
                    i += 1
                    while i < total and depth > 0:
                        buf.append(lines[i])
                        depth += _brace_delta_outside_strings(lines[i])
                        i += 1
                    val = "\n".join(buf)
                    current.fields[key] = val.strip()
                    continue
                current.fields[key] = val.strip()
        i += 1

    return entries


def dump_lni_ini(entries: List[ObjectEntry]) -> str:
    """将 ObjectEntry 列表序列化为标准 w3x2lni table/*.ini 文本。"""
    blocks: List[str] = []
    for entry in entries:
        lines = [f"[{entry.obj_id}]"]
        # _parent 优先排第一行
        if "_parent" in entry.fields:
            lines.append(f"_parent = {entry.fields['_parent']}")
        for k, v in entry.fields.items():
            if k == "_parent":
                continue
            lines.append(f"{k} = {v}")
        blocks.append("\n".join(lines))
    return ("\n\n".join(blocks) + "\n") if blocks else ""


def _json_value_to_field_raw(val: Any) -> str:
    """将 JSON 物编值转为 ObjectEntry.fields 内部表示（兼容现有 UI 编辑器）。"""
    if isinstance(val, list):
        is_str = any(isinstance(x, str) for x in val if x is not None)
        return format_lni_level_array(["" if x is None else str(x) for x in val], is_str=is_str)
    if isinstance(val, dict):
        # 稀疏等级映射 {"1": v1, "3": v3}
        parts = []
        for k, v in sorted(val.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0):
            if v is None:
                continue
            fv = format_lni_value(str(v), "str" if isinstance(v, str) else "raw")
            parts.append(f"{k} = {fv}")
        return "{" + ", ".join(parts) + "}"
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int, float)):
        return str(val)
    return format_lni_value("" if val is None else str(val), "str")


def _field_raw_to_json_value(raw: str) -> Any:
    """将 ObjectEntry.fields 内部值转为原生 JSON 类型（数字、字符串、等级数组）。"""
    s = raw.strip()
    if not s:
        return ""
    if s.startswith("{") and s.endswith("}"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        # 判断是否为稀疏键值 {1 = ..., 3 = ...}
        if re.search(r"(?:^|,)\s*\d+\s*=", inner):
            out_map: Dict[str, Any] = {}
            for m in re.finditer(r"(\d+)\s*=\s*(\"[^\"]*\"|\[\=\[.*?\]\=\]|[^,}]+)", inner, re.S):
                out_map[m.group(1)] = _field_raw_to_json_value(m.group(2))
            if out_map:
                return out_map
        items = parse_lni_level_array(s)
        converted: List[Any] = []
        for it in items:
            if re.fullmatch(r"-?\d+", it):
                converted.append(int(it))
            elif re.fullmatch(r"-?\d+\.\d+", it):
                converted.append(float(it))
            else:
                converted.append(it)
        return converted
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("[=[") and s.endswith("]=]")):
        return unquote_lni_value(s)
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return unquote_lni_value(s)


def has_map_object_store(map_dir: Path) -> bool:
    """判断地图工程目录是否已包含物编目录（优先新格式 objects/，兼容旧 table/）。"""
    return (map_dir / "objects").is_dir() or (map_dir / "table").is_dir()


def load_map_objects(lni_dir: Path, category: str) -> List[ObjectEntry]:
    """读取地图工程目录中指定物编分类（优先 objects/<cat>.json，兼容旧 table/<cat>.ini）。"""
    info = CATEGORY_BY_KEY.get(category)
    if not info:
        return []
    json_path = lni_dir / "objects" / f"{category}.json"
    if json_path.is_file():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(data, dict):
                entries: List[ObjectEntry] = []
                for oid, fdict in data.items():
                    if not isinstance(fdict, dict):
                        continue
                    fields: Dict[str, str] = {}
                    for fk, fv in fdict.items():
                        fields[str(fk)] = _json_value_to_field_raw(fv)
                    entries.append(ObjectEntry(obj_id=str(oid), fields=fields))
                return entries
        except Exception:
            pass
    ini_path = lni_dir / "table" / info[2]
    if not ini_path.is_file():
        return []
    return parse_lni_ini(ini_path.read_text(encoding="utf-8", errors="ignore"))


def save_map_objects(lni_dir: Path, category: str, entries: List[ObjectEntry]) -> Path:
    """保存物编列表到地图工程目录（默认写入 objects/<cat>.json）。"""
    json_path = lni_dir / "objects" / f"{category}.json"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    payload: Dict[str, Dict[str, Any]] = {}
    for entry in entries:
        obj_dict: Dict[str, Any] = {}
        if "_parent" in entry.fields:
            obj_dict["_parent"] = unquote_lni_value(entry.fields["_parent"])
        for k, v in entry.fields.items():
            if k == "_parent":
                continue
            obj_dict[k] = _field_raw_to_json_value(v)
        payload[entry.obj_id] = obj_dict
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return json_path


def migrate_lni_table_to_json(lni_dir: Path) -> int:
    """将旧版 table/*.ini 无损迁移为 objects/*.json，返回迁移的分类数量。"""
    tbl_dir = lni_dir / "table"
    if not tbl_dir.is_dir():
        return 0
    migrated = 0
    for cat_key, _lbl, ini_name, _pref, _def_parent in OBJECT_CATEGORIES:
        ini_path = tbl_dir / ini_name
        json_path = lni_dir / "objects" / f"{cat_key}.json"
        if ini_path.is_file() and not json_path.is_file():
            entries = parse_lni_ini(ini_path.read_text(encoding="utf-8", errors="ignore"))
            if entries:
                save_map_objects(lni_dir, cat_key, entries)
                migrated += 1
    return migrated


# ── 1.27a 原版基表与中文字段词典缓存（优先 w3pack/data/*.json） ──────────────
_PREBUILT_CACHE: Dict[Tuple[str, str], Dict[str, Dict[str, str]]] = {}
_PREBUILT_JSON_ALL: Dict[str, Dict[str, Dict[str, Dict[str, str]]]] = {}
_WESTRINGS_CACHE: Dict[str, Dict[str, Any]] = {}


def _find_w3pack_data_file(tools_dir: Path, filename: str) -> Optional[Path]:
    candidates = [
        tools_dir / "w3pack" / "data" / filename,
        tools_dir.parent / "tools" / "w3pack" / "data" / filename,
        tools_dir.parent.parent / "tools" / "w3pack" / "data" / filename,
    ]
    for p in candidates:
        if p.is_file():
            return p
    return None


def _find_w3pack_prebuilt_json(tools_dir: Path) -> Optional[Path]:
    return _find_w3pack_data_file(tools_dir, "prebuilt_127a.json")


def load_field_labels(tools_dir: Path) -> Dict[str, Any]:
    """加载 1.27a 全量中文字段名与技能 DataA~DataI 词典（westrings_127a.json）。"""
    p = _find_w3pack_data_file(tools_dir, "westrings_127a.json")
    if p is None:
        return {}
    key = str(p.resolve())
    if key not in _WESTRINGS_CACHE:
        try:
            _WESTRINGS_CACHE[key] = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            _WESTRINGS_CACHE[key] = {}
    return _WESTRINGS_CACHE[key]


def get_field_chinese_label(
    tools_dir: Path,
    category: str,
    field_key: str,
    parent_id: str = "",
) -> str:
    """查询任意物编字段（含 360 种技能模板 DataA~DataI）的 1.27a 官方中文标签。"""
    data = load_field_labels(tools_dir)
    if not data:
        return ""
    fl = field_key.lower()
    if category == "ability" and parent_id:
        p2c = data.get("ability_parent_to_code", {})
        code = p2c.get(parent_id, parent_id)
        lbl = data.get("ability_codes", {}).get(code, {}).get(fl, "")
        if lbl:
            return lbl
    return data.get("categories", {}).get(category, {}).get(fl, "")


def _find_w3x2lni_prebuilt_dir(tools_dir: Path) -> Optional[Path]:
    candidates = [
        tools_dir / "w3x2lni" / "data" / "zhCN-1.24.4" / "prebuilt" / "Melee",
        tools_dir.parent / "tools" / "w3x2lni" / "data" / "zhCN-1.24.4" / "prebuilt" / "Melee",
        tools_dir.parent.parent / "tools" / "w3x2lni" / "data" / "zhCN-1.24.4" / "prebuilt" / "Melee",
    ]
    for p in candidates:
        if p.is_dir():
            return p
    return None


def load_base_templates(tools_dir: Path, category: str) -> Dict[str, Dict[str, str]]:
    """加载 1.27a 原版物编基表：优先读取 w3pack 静态 JSON，回退 w3x2lni 基表。"""
    info = CATEGORY_BY_KEY.get(category)
    if not info:
        return {}
    json_file = _find_w3pack_prebuilt_json(tools_dir)
    if json_file is not None:
        jkey = str(json_file.resolve())
        if jkey not in _PREBUILT_JSON_ALL:
            try:
                _PREBUILT_JSON_ALL[jkey] = json.loads(json_file.read_text(encoding="utf-8"))
            except Exception:
                _PREBUILT_JSON_ALL[jkey] = {}
        cat_data = _PREBUILT_JSON_ALL[jkey].get(category)
        if isinstance(cat_data, dict):
            return cat_data

    prebuilt_dir = _find_w3x2lni_prebuilt_dir(tools_dir)
    if prebuilt_dir is None:
        return {}
    cache_key = (str(prebuilt_dir.resolve()), category)
    if cache_key in _PREBUILT_CACHE:
        return _PREBUILT_CACHE[cache_key]

    src_ini = prebuilt_dir / info[2]
    result: Dict[str, Dict[str, str]] = {}
    if not src_ini.is_file():
        _PREBUILT_CACHE[cache_key] = result
        return result

    # 自动合并 7 大分类常用字段 + 预览与子分类判断字段，确保父类属性 100% 完整继承
    keep_keys = {
        "name",
        "propernames",
        "editorname",
        "bufftip",
        "tip",
        "file",
        "art",
        "buffart",
        "hp",
        "manan",
        "def",
        "dmgplus1",
        "spd",
        "race",
        "goldcost",
        "levels",
        "hero",
        "item",
        "isbldg",
        "class",
        "category",
    }
    for _cat_fields in COMMON_FIELDS.values():
        for _fk, _fl, _ft in _cat_fields:
            keep_keys.add(_fk.lower())
    cur_id = ""
    cur_map: Dict[str, str] = {}
    text = src_ini.read_text(encoding="utf-8", errors="ignore")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line[0] == "[" and line[-1] == "]":
            if cur_id:
                result[cur_id] = cur_map
            cur_id = line[1:-1].strip()
            cur_map = {}
            continue
        if cur_id and "=" in line:
            k, v = line.split("=", 1)
            kl = k.strip().lower()
            if kl in keep_keys:
                cur_map[kl] = unquote_lni_value(v.strip())
    if cur_id:
        result[cur_id] = cur_map

    _PREBUILT_CACHE[cache_key] = result
    return result


# ── 物编子分类系统 ───────────────────────────────────────────────────────────
OBJECT_SUBCATEGORIES: Dict[str, Tuple[str, ...]] = {
    "unit": ("全部", "英雄", "普通单位", "建筑", "人族", "兽族", "不死族", "暗夜精灵", "中立"),
    "item": ("全部", "永久", "可充", "能量提升", "远古", "可购买", "战役", "杂项"),
    "ability": ("全部", "英雄技能", "单位技能", "物品技能"),
    "buff": ("全部", "状态/Buff", "效果/特效"),
    "upgrade": ("全部", "人族", "兽族", "不死族", "暗夜精灵", "中立"),
    "destructable": ("全部", "树木/可破坏物", "桥/斜坡", "路径阻挡器"),
    "doodad": ("全部", "道具", "建筑/结构", "环境", "悬崖/地形", "水面", "电影/特殊"),
}

_RACE_CN_MAP: Dict[str, str] = {
    "human": "人族",
    "orc": "兽族",
    "undead": "不死族",
    "nightelf": "暗夜精灵",
}

_ITEM_CLASS_CN_MAP: Dict[str, str] = {
    "permanent": "永久",
    "charged": "可充",
    "powerup": "能量提升",
    "artifact": "远古",
    "purchasable": "可购买",
    "campaign": "战役",
    "miscellaneous": "杂项",
}


def get_object_subtags(category: str, obj_id: str, props: Dict[str, str]) -> set[str]:
    """返回某物编所属的子分类标签集合（用于快速筛选与分组展示）。"""
    tags: set[str] = {"全部"}
    oid = (obj_id or "").strip()
    if category == "unit":
        is_hero = bool(oid) and oid[0].isupper()
        is_bldg = str(props.get("isbldg", "0")).strip() == "1"
        if is_hero:
            tags.add("英雄")
        elif is_bldg:
            tags.add("建筑")
        else:
            tags.add("普通单位")
        race_raw = str(props.get("race", "")).strip().lower()
        tags.add(_RACE_CN_MAP.get(race_raw, "中立"))
    elif category == "item":
        cls_raw = str(props.get("class", "")).strip().lower()
        tags.add(_ITEM_CLASS_CN_MAP.get(cls_raw, "杂项"))
    elif category == "ability":
        if str(props.get("item", "0")).strip() == "1":
            tags.add("物品技能")
        elif str(props.get("hero", "0")).strip() == "1":
            tags.add("英雄技能")
        else:
            tags.add("单位技能")
    elif category == "buff":
        has_art = bool(props.get("buffart") or props.get("bufftip"))
        tags.add("状态/Buff" if has_art else "效果/特效")
    elif category == "upgrade":
        race_raw = str(props.get("race", "")).strip().lower()
        tags.add(_RACE_CN_MAP.get(race_raw, "中立"))
    elif category == "destructable":
        cat_raw = str(props.get("category", "")).strip().upper()
        if cat_raw == "B":
            tags.add("桥/斜坡")
        elif cat_raw == "P":
            tags.add("路径阻挡器")
        else:
            tags.add("树木/可破坏物")
    elif category == "doodad":
        cat_raw = str(props.get("category", "")).strip().upper()
        dood_cat_map = {
            "O": "道具",
            "S": "建筑/结构",
            "E": "环境",
            "Z": "悬崖/地形",
            "W": "水面",
            "C": "电影/特殊",
        }
        tags.add(dood_cat_map.get(cat_raw, "道具"))
    return tags


def get_primary_subcat_label(category: str, obj_id: str, props: Dict[str, str]) -> str:
    """获取用于表格展示的主子分类短标签。"""
    tags = get_object_subtags(category, obj_id, props)
    if category == "unit":
        kind = "英雄" if "英雄" in tags else ("建筑" if "建筑" in tags else "普通")
        race = next((r for r in ("人族", "兽族", "不死族", "暗夜精灵", "中立") if r in tags), "中立")
        return f"{race}·{kind}"
    for cand in OBJECT_SUBCATEGORIES.get(category, ()):
        if cand != "全部" and cand in tags:
            return cand
    return "-"


# ── 符合魔兽 SLK 规范的自动 ID 生成与校验 ────────────────────────────────────
def pick_slk_prefix(category: str, parent_id: str = "") -> str:
    """按魔兽 SLK 规则确定合法 4 字符 ID 首字母。

    - unit：英雄必须大写首字母（继承父模板种族首字母如 H/O/U/E/N），非英雄必须小写（h/o/u/e/n）。
    - item: I | ability: A | buff: B | upgrade: R | destructable: B | doodad: D
    """
    pid = (parent_id or "").strip()
    if category == "unit":
        if pid and pid[0].isalpha():
            ch = pid[0]
            # 魔兽英雄由首字母大写决定，普通单位/建筑由首字母小写决定
            return ch
        return "h"
    fixed_map = {
        "item": "I",
        "ability": "A",
        "buff": "B",
        "upgrade": "R",
        "destructable": "B",
        "doodad": "D",
    }
    return fixed_map.get(category, "h")


def generate_slk_object_id(
    category: str,
    existing_ids: set[str],
    parent_id: str = "",
    base_ids: Optional[set[str]] = None,
) -> str:
    """生成严格符合魔兽 SLK 规则的 4 字符 ID：

    1. 首字母遵循分类与英雄大小写规则；
    2. 后 3 位仅使用 0-9A-Z（规避 SLK 敏感字符）；
    3. 忽略大小写同时避开当前地图已有 ID 与所有原版基表 ID（防止 SLK 大小写碰撞）。
    """
    prefix = pick_slk_prefix(category, parent_id)
    used_lower = {x.lower() for x in existing_ids}
    if base_ids:
        used_lower.update(x.lower() for x in base_ids)

    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    for n in range(len(chars) ** 3):
        c1 = chars[(n // (36 * 36)) % 36]
        c2 = chars[(n // 36) % 36]
        c3 = chars[n % 36]
        cand = f"{prefix}{c1}{c2}{c3}"
        if cand.lower() not in used_lower:
            return cand
    return f"{prefix}ZZZ"


def generate_next_object_id(existing_ids: set[str], prefix: str = "h") -> str:
    """兼容旧调用：生成不冲突的 4 字符魔兽物编 ID。"""
    p = (prefix or "h")[0]
    used_lower = {x.lower() for x in existing_ids}
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    for n in range(len(chars) ** 3):
        c1 = chars[(n // (36 * 36)) % 36]
        c2 = chars[(n // 36) % 36]
        c3 = chars[n % 36]
        cand = f"{p}{c1}{c2}{c3}"
        if cand.lower() not in used_lower:
            return cand
    return f"{p}ZZZ"


def is_valid_fourcc(code: str) -> bool:
    """判断是否为合法的魔兽 SLK 安全 4 字符 ASCII 字母数字 ID。"""
    return len(code) == 4 and all(ch.isascii() and ch.isalnum() for ch in code)


def validate_slk_object_id(
    category: str,
    obj_id: str,
    parent_id: str,
    existing_ids: set[str],
    base_ids: Optional[set[str]] = None,
) -> Optional[str]:
    """校验物编 ID 是否符合魔兽 SLK 规范，返回 None 表示通过，否则返回中文错误原因。"""
    if not is_valid_fourcc(obj_id):
        return "SLK 规范要求物编 ID 必须为 4 位纯 ASCII 字母/数字（如 H000、h000、A000、I000），不可含空格或特殊符号。"
    used_lower = {x.lower() for x in existing_ids}
    if obj_id.lower() in used_lower:
        return f"物编 ID [{obj_id}] 与当前地图已有 ID 冲突（SLK 忽略大小写判重），请更换 ID。"
    if base_ids and parent_id and obj_id.lower() != parent_id.lower():
        base_lower = {x.lower() for x in base_ids}
        if obj_id.lower() in base_lower:
            return f"自定义物编 ID [{obj_id}] 与原版基表 ID 冲突（SLK 忽略大小写），请使用未占用的自定义 ID。"
    if category == "unit" and parent_id and parent_id[0].isalpha():
        if parent_id[0].isupper() and not obj_id[0].isupper():
            return f"父模板 [{parent_id}] 为英雄单位，按魔兽 SLK 规则新 ID 首字母必须大写（如 {parent_id[0]}000）！"
        if parent_id[0].islower() and not obj_id[0].islower():
            return f"父模板 [{parent_id}] 为普通单位/建筑，按魔兽 SLK 规则新 ID 首字母必须小写（如 {parent_id[0]}000）！"
    return None


# ════════════════════════════════════════════════════════════════════════════
# 现代化物编辅助元数据：字段分组、资产/富文本/关联识别、多等级数组、批量与 CSV
# ════════════════════════════════════════════════════════════════════════════

# 富文本（支持 |cAARRGGBB...|r 颜色码与 |n 换行）字段集合（小写）
RICHTEXT_FIELDS: set[str] = {
    "name",
    "tip",
    "ubertip",
    "description",
    "bufftip",
    "buffubertip",
    "researchtip",
    "researchubertip",
    "revivetip",
    "awakentip",
}

# 美术资产字段映射：lowercase_key -> "model" | "icon"
ASSET_FIELD_KIND: Dict[str, str] = {
    "file": "model",
    "portraitmodel": "model",
    "missileart": "model",
    "missileart_1": "model",
    "targetart": "model",
    "casterart": "model",
    "effectart": "model",
    "areaeffectart": "model",
    "art": "icon",
    "buffart": "icon",
    "researchart": "icon",
    "unart": "icon",
    "pathtex": "icon",
    "pathtexdeath": "icon",
    "texfile": "icon",
}

# 跨物编 ID 引用字段映射：lowercase_key -> 目标物编分类元组
REF_FIELD_TARGETS: Dict[str, Tuple[str, ...]] = {
    "abillist": ("ability",),
    "heroabillist": ("ability",),
    "buffid": ("buff",),
    "efctid": ("buff",),
    "builds": ("unit",),
    "trains": ("unit",),
    "sellunits": ("unit",),
    "sellitems": ("item",),
    "makeitems": ("item",),
    "requires": ("unit", "upgrade"),
    "upgrades": ("upgrade",),
}

# 属性分组标签（按字段名自动归类，方便折叠与选择性复制）
def get_field_group(field_key: str) -> str:
    kl = field_key.lower()
    if kl in {"name", "propernames", "tip", "ubertip", "description", "bufftip", "buffubertip", "hotkey", "researchtip", "researchubertip", "class", "race", "editorname"}:
        return "基础与提示"
    if kl in ASSET_FIELD_KIND or kl in {"modelscale", "scale", "colorr", "colorg", "colorb", "red", "green", "blue", "maxscale", "minscale", "sound"}:
        return "美术与模型"
    if kl in {"hp", "regenhp", "manan", "mana0", "regenmana", "def", "deftype", "dmgplus1", "dice1", "sides1", "cool1", "rangen1", "atktype1", "str", "agi", "int", "strplus", "agiplus", "intplus", "primary"}:
        return "战斗与属性"
    if kl in {"spd", "movetp", "turnrate", "collision", "goldcost", "lumbercost", "fused", "bountydice", "bountysides", "bountyplus", "stockmax", "stockregen", "uses", "usable", "perishable", "droppable", "sellable", "goldbase", "goldmod", "lumberbase", "lumbermod"}:
        return "移动与消耗"
    if kl in REF_FIELD_TARGETS or kl in {"levels", "cool", "cost", "area", "rng", "dur", "herodur", "cast", "dataa", "datab", "datac", "datad", "datae", "dataf", "maxlevel"}:
        return "技能、关联与等级"
    return "其他属性"


# 表格批量视图各分类默认展示列：(field_key, 列标题, 列宽)
TABLE_COLUMNS_BY_CAT: Dict[str, Tuple[Tuple[str, str, int], ...]] = {
    "unit": (
        ("HP", "生命", 72),
        ("dmgplus1", "基础攻", 68),
        ("def", "护甲", 60),
        ("spd", "移速", 60),
        ("goldcost", "金币", 64),
        ("abilList", "技能列表", 120),
        ("file", "模型", 180),
    ),
    "item": (
        ("goldcost", "金币", 66),
        ("class", "分类", 76),
        ("uses", "次数", 56),
        ("abilList", "附带技能", 120),
        ("Art", "图标", 170),
    ),
    "ability": (
        ("levels", "等级", 54),
        ("Cool", "冷却", 96),
        ("Cost", "耗蓝", 96),
        ("Rng", "施法距离", 96),
        ("DataA", "DataA", 110),
        ("BuffID", "Buff", 90),
    ),
    "buff": (
        ("Bufftip", "状态名", 110),
        ("Buffart", "图标", 160),
        ("Targetart", "目标特效", 180),
    ),
    "upgrade": (
        ("maxlevel", "最大等级", 72),
        ("goldbase", "基础金币", 76),
        ("goldmod", "每级增量", 76),
        ("lumberbase", "基础木材", 76),
    ),
    "destructable": (
        ("HP", "生命", 76),
        ("file", "模型", 190),
        ("minScale", "最小缩放", 76),
        ("maxScale", "最大缩放", 76),
    ),
    "doodad": (
        ("file", "模型", 210),
        ("minScale", "最小缩放", 76),
        ("maxScale", "最大缩放", 76),
        ("numVar", "变体数", 68),
    ),
}


def parse_lni_level_array(raw: str) -> List[str]:
    """解析 Lni 等级数组（如 `{100, 150, 200}` 或 `1 = 100`），返回各等级字符串列表。"""
    s = (raw or "").strip()
    if not s:
        return []
    if s.startswith("{") and s.endswith("}"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        out: List[str] = []
        buf: List[str] = []
        in_str = False
        esc = False
        for ch in inner:
            if in_str:
                if esc:
                    buf.append(ch)
                    esc = False
                elif ch == "\\":
                    buf.append(ch)
                    esc = True
                elif ch == '"':
                    in_str = False
                    buf.append(ch)
                else:
                    buf.append(ch)
            else:
                if ch == '"':
                    in_str = True
                    buf.append(ch)
                elif ch == ",":
                    item = "".join(buf).strip()
                    if "=" in item and item.split("=", 1)[0].strip().isdigit():
                        item = item.split("=", 1)[1].strip()
                    out.append(unquote_lni_value(item))
                    buf = []
                else:
                    buf.append(ch)
        last = "".join(buf).strip()
        if last:
            if "=" in last and last.split("=", 1)[0].strip().isdigit():
                last = last.split("=", 1)[1].strip()
            out.append(unquote_lni_value(last))
        return out
    return [unquote_lni_value(s)]


def format_lni_level_array(values: List[str], is_str: bool = False) -> str:
    """将等级列表序列化为 Lni `{v1, v2, ...}` 格式。"""
    if not values:
        return ""
    if is_str:
        parts = [format_lni_value(v, "str") for v in values]
    else:
        parts = []
        for v in values:
            sv = str(v).strip()
            if sv == "":
                parts.append("0")
            else:
                try:
                    float(sv)
                    parts.append(sv)
                except ValueError:
                    parts.append(format_lni_value(sv, "str"))
    return "{\n" + ",\n".join(parts) + ",\n}"


def scan_project_assets(project_dir: Path, lni_dir: Path, kind: str = "model") -> List[str]:
    """扫描项目 assets/ 与地图 resource/ 中的美术资源路径（返回魔兽反斜杠相对路径）。"""
    exts = {".mdx", ".mdl"} if kind == "model" else {".blp", ".tga", ".png", ".jpg", ".dds"}
    found: List[str] = []
    seen: set[str] = set()
    for base in (project_dir / "assets", lni_dir / "resource", lni_dir / "map"):
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.suffix.lower() in exts:
                rel = str(p.relative_to(base)).replace("/", "\\")
                kl = rel.lower()
                if kl not in seen:
                    seen.add(kl)
                    found.append(rel)
    return found


def export_objects_csv(
    entries: List[ObjectEntry],
    category: str,
    csv_path: Path,
    base_templates: Optional[Dict[str, Dict[str, str]]] = None,
) -> int:
    """导出当前分类物编为 UTF-8-SIG CSV（Excel 可直接打开编辑）。"""
    import csv

    cols = [fk for fk, _lbl, _w in TABLE_COLUMNS_BY_CAT.get(category, ())]
    if "Name" not in cols:
        cols = ["Name", *cols]
    headers = ["ID", "_parent", *cols]
    base_map = base_templates or {}

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for e in entries:
            pprops = base_map.get(e.parent, {})
            row = [e.obj_id, e.parent]
            for fk in cols:
                raw = e.get_raw(fk)
                if raw is not None:
                    row.append(unquote_lni_value(raw))
                else:
                    row.append(pprops.get(fk.lower(), ""))
            writer.writerow(row)
    return len(entries)


def import_objects_csv(
    entries: List[ObjectEntry],
    category: str,
    csv_path: Path,
    base_templates: Optional[Dict[str, Dict[str, str]]] = None,
) -> Tuple[int, int]:
    """从 CSV 批量导入更新或新增物编，返回 (更新条数, 新增条数)。"""
    import csv

    by_id = {e.obj_id: e for e in entries}
    field_types = {fk.lower(): ftype for fk, _lbl, ftype in COMMON_FIELDS.get(category, ())}
    base_map = base_templates or {}
    updated = 0
    created = 0

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return (0, 0)
        for row in reader:
            oid = (row.get("ID") or "").strip()
            if not is_valid_fourcc(oid):
                continue
            parent = (row.get("_parent") or "").strip()
            entry = by_id.get(oid)
            is_new = False
            if entry is None:
                entry = ObjectEntry(obj_id=oid, fields={"_parent": format_lni_value(parent or CATEGORY_BY_KEY[category][4], "str")})
                entries.append(entry)
                by_id[oid] = entry
                is_new = True
                created += 1
            elif parent:
                entry.parent = parent

            pprops = base_map.get(entry.parent, {})
            row_changed = False
            for k, v in row.items():
                if not k or k in ("ID", "_parent"):
                    continue
                val = (v or "").strip()
                if val == "":
                    continue
                # 若与父模板默认值一致且当前未覆写，则保持继承状态
                if entry.get_raw(k) is None and val == pprops.get(k.lower(), ""):
                    continue
                ftype = field_types.get(k.lower(), "str")
                entry.set_raw(k, format_lni_value(val, ftype))
                row_changed = True
            if row_changed and not is_new:
                updated += 1

    entries.sort(key=lambda e: e.obj_id)
    return (updated, created)


def batch_modify_field(
    entries: List[ObjectEntry],
    category: str,
    field_key: str,
    mode: str,
    value_str: str,
    base_templates: Optional[Dict[str, Dict[str, str]]] = None,
) -> int:
    """批量修改多条物编的指定字段：mode 为 'set' | 'add' | 'mul' | 'reset'。"""
    field_types = {fk.lower(): ftype for fk, _lbl, ftype in COMMON_FIELDS.get(category, ())}
    ftype = field_types.get(field_key.lower(), "str")
    base_map = base_templates or {}
    count = 0

    for e in entries:
        if mode == "reset":
            if e.get_raw(field_key) is not None:
                e.delete_key(field_key)
                count += 1
            continue
        if mode == "set":
            e.set_raw(field_key, format_lni_value(value_str, ftype))
            count += 1
            continue
        # add / mul 数值运算
        try:
            op_val = float(value_str)
        except ValueError:
            return 0
        raw = e.get_raw(field_key)
        cur_s = unquote_lni_value(raw) if raw is not None else base_map.get(e.parent, {}).get(field_key.lower(), "0")
        try:
            cur_num = float(cur_s or 0.0)
        except ValueError:
            continue
        new_num = (cur_num + op_val) if mode == "add" else (cur_num * op_val)
        if ftype == "int":
            new_s = str(int(round(new_num)))
        else:
            new_s = normalize_number_str(str(new_num), "float")
        e.set_raw(field_key, format_lni_value(new_s, ftype))
        count += 1
    return count

