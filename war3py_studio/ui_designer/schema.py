# -*- coding: utf-8 -*-
"""
ui_designer/schema.py — War3Py .ui.json 布局协议、9 锚点换算、内置模板与 Dear ImGui 编译器

设计原则：
1. 纯标准库实现（无 Qt 依赖），同时服务于 Studio 可视化设计器、CLI/AI 脚本与回归测试。
2. 画布基准分辨率统一为 1920×1080（与 war3_imgui.dll 原生设计坐标系一致）。
3. 支持两种容器模式：
   - layout_mode == "free"（默认）：每个控件按画布上拖拽的精确 (x, y, w, h) 渲染到 war3_imgui.dll，
     所见即所得，无需手写流式布局参数。
   - layout_mode == "flow"：面板内子控件按从上到下、同行自动 same_line 编译进单个 ImGui 窗口。
4. 支持 {{key}} 文本插值与 bind_key 动态数据绑定，业务 Python 只需更新 data 字典与注册 action 回调。
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCHEMA_VERSION = 1
CANVAS_W = 1920
CANVAS_H = 1080

ANCHOR_PRESETS: Tuple[str, ...] = (
    "top_left",
    "top_center",
    "top_right",
    "center_left",
    "center",
    "center_right",
    "bottom_left",
    "bottom_center",
    "bottom_right",
)

ANCHOR_LABELS: Dict[str, str] = {
    "top_left": "左上",
    "top_center": "上中",
    "top_right": "右上",
    "center_left": "左中",
    "center": "居中",
    "center_right": "右中",
    "bottom_left": "左下",
    "bottom_center": "下中",
    "bottom_right": "右下",
}

_ANCHOR_FACTORS: Dict[str, Tuple[float, float]] = {
    "top_left": (0.0, 0.0),
    "top_center": (0.5, 0.0),
    "top_right": (1.0, 0.0),
    "center_left": (0.0, 0.5),
    "center": (0.5, 0.5),
    "center_right": (1.0, 0.5),
    "bottom_left": (0.0, 1.0),
    "bottom_center": (0.5, 1.0),
    "bottom_right": (1.0, 1.0),
}

WIDGET_TYPE_META: Dict[str, Dict[str, Any]] = {
    "panel": {
        "label": "面板容器",
        "icon": "▭",
        "default_size": (420, 260),
        "desc": "暗黑金边或贴图背景窗口，可容纳子控件",
    },
    "header_banner": {
        "label": "标题横幅",
        "icon": "▬",
        "default_size": (380, 34),
        "desc": "带左/右标题与主题色条的横幅",
    },
    "text": {
        "label": "文本标签",
        "icon": "T",
        "default_size": (220, 28),
        "desc": "单行或多行彩色文本，支持 {{key}} 绑定",
    },
    "button": {
        "label": "按钮",
        "icon": "▣",
        "default_size": (140, 38),
        "desc": "可点击按钮，触发 action 事件与悬停提示",
    },
    "progress": {
        "label": "进度/血条",
        "icon": "▰",
        "default_size": (340, 24),
        "desc": "血条/蓝条/经验条，支持残影色与覆盖文字",
    },
    "icon_slot": {
        "label": "图标槽位",
        "icon": "◈",
        "default_size": (64, 64),
        "desc": "BLP/PNG 图标按钮，支持品质边框与角标",
    },
    "image": {
        "label": "图片贴图",
        "icon": "🖼",
        "default_size": (240, 160),
        "desc": "无边框纯展示图片/立绘/装饰框，支持透明度与鼠标穿透",
    },
    "model3d": {
        "label": "3D 模型",
        "icon": "🧊",
        "default_size": (144, 156),
        "desc": "原生 MDX 3D 模型/英雄头像视口，支持队伍色与回退图标",
    },
    "stat_row": {
        "label": "左右属性行",
        "icon": "⇄",
        "default_size": (360, 26),
        "desc": "左侧属性名 + 右侧数值的双栏行",
    },
    "separator": {
        "label": "分隔线",
        "icon": "─",
        "default_size": (360, 10),
        "desc": "金色或自定义颜色的水平分隔线",
    },
    "sparkline": {
        "label": "趋势折线",
        "icon": "∿",
        "default_size": (320, 46),
        "desc": "实时数值趋势迷你折线图",
    },
    "button_row": {
        "label": "等宽按钮组",
        "icon": "⊞",
        "default_size": (420, 36),
        "desc": "原生多按钮等宽横排（商店/快捷操作条）",
    },
    "tabs": {
        "label": "分页签栏",
        "icon": "🗂",
        "default_size": (460, 32),
        "desc": "多分类页签切换条（全部/装备/材料/专属）",
    },
    "grid": {
        "label": "多列卡片网格",
        "icon": "▦",
        "default_size": (560, 260),
        "desc": "多列英雄/商品/天赋卡片网格，支持动态数据绑定",
    },
    "minimap": {
        "label": "小地图视口",
        "icon": "🗺",
        "default_size": (220, 220),
        "desc": "魔兽雷达小地图视口，支持左键定位与右键信号",
    },
}

_TEMPLATE_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")

ACTION_MODES: Dict[str, str] = {
    "none": "无点击事件",
    "callback": "本地回调（点击触发）",
    "sync": "联机同步点击",
    "close_self": "内置：关闭当前界面",
    "toggle_panel": "内置：切换面板显隐",
}

COMMON_ACTION_PRESETS: List[Tuple[str, str, str]] = [
    ("关闭当前界面", "close_self", "ui:close"),
    ("切换指定面板显隐", "toggle_panel", ""),
    ("本地确认事件", "callback", "ui:confirm"),
    ("本地取消事件", "callback", "ui:cancel"),
    ("联机同步点击 (自定义事件)", "sync", "ui:sync_click"),
]

COMMON_DATA_KEYS: List[Tuple[str, str]] = [
    ("hp_ratio", "生命比例（0~1）"),
    ("mp_ratio", "魔法比例（0~1）"),
    ("xp_ratio", "经验/进度比例（0~1）"),
    ("gold", "金币数值"),
    ("lumber", "木材数值"),
    ("title", "标题文本"),
    ("subtitle", "副标题文本"),
    ("desc", "描述文本"),
    ("icon", "图标路径"),
    ("model_path", "3D 模型路径"),
]

COMMON_VISIBLE_KEYS: List[Tuple[str, str]] = [
    ("is_open", "界面展开时显示"),
    ("is_alive", "目标存活时显示"),
    ("is_ready", "就绪/可用时显示"),
    ("has_target", "存在目标时显示"),
    ("show_extra", "显示扩展区域"),
]

_PROJ_EVENT_RE = re.compile(
    r"""(?:ui_sync\.(?:on|register|emit_click)|imgui_overlay\.on_action|\.on)\(\s*["']([a-zA-Z0-9_:\-\.]{2,48})["']"""
)


def scan_project_ui_events(project_root: Optional[Path]) -> List[Tuple[str, str]]:
    """扫描当前项目 src/ 下真实注册的 UI 事件名（返回 [(event_name, mode_hint), ...]）。"""
    if project_root is None:
        return []
    src_dir = Path(project_root) / "src"
    if not src_dir.is_dir():
        return []
    found: Dict[str, str] = {}
    try:
        for py in src_dir.rglob("*.py"):
            if "ui_layouts" in py.parts or "__pycache__" in py.parts:
                continue
            try:
                txt = py.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if "ui_sync" not in txt and "on_action" not in txt and "load_ui_layout" not in txt:
                continue
            for m in _PROJ_EVENT_RE.finditer(txt):
                ev = m.group(1).strip()
                if not ev or ev.endswith(":"):
                    continue
                if ev not in found:
                    mode = "sync" if "ui_sync." in m.group(0) else "callback"
                    found[ev] = mode
                if len(found) >= 40:
                    break
            if len(found) >= 40:
                break
    except Exception:
        pass
    return sorted(found.items(), key=lambda kv: kv[0])

COMMON_MODEL3D_PRESETS: List[Tuple[str, str, str, str]] = [
    ("圣骑士", "units\\human\\HeroPaladin\\HeroPaladin.mdx", "units\\human\\HeroPaladin\\HeroPaladin_Portrait.mdx", "ReplaceableTextures\\CommandButtons\\BTNHeroPaladin.blp"),
    ("大法师", "units\\human\\HeroArchMage\\HeroArchMage.mdx", "units\\human\\HeroArchMage\\HeroArchMage_Portrait.mdx", "ReplaceableTextures\\CommandButtons\\BTNHeroArchMage.blp"),
    ("剑圣", "units\\orc\\HeroBladeMaster\\HeroBladeMaster.mdx", "units\\orc\\HeroBladeMaster\\HeroBladeMaster_Portrait.mdx", "ReplaceableTextures\\CommandButtons\\BTNHeroBlademaster.blp"),
    ("恶魔猎手", "units\\nightelf\\HeroDemonHunter\\HeroDemonHunter.mdx", "units\\nightelf\\HeroDemonHunter\\HeroDemonHunter_Portrait.mdx", "ReplaceableTextures\\CommandButtons\\BTNHeroDemonHunter.blp"),
    ("死亡骑士", "units\\undead\\HeroDeathKnight\\HeroDeathKnight.mdx", "units\\undead\\HeroDeathKnight\\HeroDeathKnight_Portrait.mdx", "ReplaceableTextures\\CommandButtons\\BTNHeroDeathKnight.blp"),
    ("巫妖", "units\\undead\\HeroLich\\HeroLich.mdx", "units\\undead\\HeroLich\\HeroLich_Portrait.mdx", "ReplaceableTextures\\CommandButtons\\BTNHeroLich.blp"),
]

COMMON_WAR3_ICONS: List[Tuple[str, str]] = [
    ("金币图标", "UI\\Feedback\\Resources\\ResourceGold.blp"),
    ("木材图标", "UI\\Feedback\\Resources\\ResourceLumber.blp"),
    ("人口图标", "UI\\Feedback\\Resources\\ResourceSupply.blp"),
    ("圣骑士", "ReplaceableTextures\\CommandButtons\\BTNHeroPaladin.blp"),
    ("大法师", "ReplaceableTextures\\CommandButtons\\BTNHeroArchMage.blp"),
    ("剑圣", "ReplaceableTextures\\CommandButtons\\BTNHeroBlademaster.blp"),
    ("恶魔猎手", "ReplaceableTextures\\CommandButtons\\BTNHeroDemonHunter.blp"),
    ("死亡骑士", "ReplaceableTextures\\CommandButtons\\BTNHeroDeathKnight.blp"),
    ("巫妖", "ReplaceableTextures\\CommandButtons\\BTNHeroLich.blp"),
    ("圣光术", "ReplaceableTextures\\CommandButtons\\BTNHolyBolt.blp"),
    ("无敌圣盾", "ReplaceableTextures\\CommandButtons\\BTNDivineIntervention.blp"),
    ("专注光环", "ReplaceableTextures\\CommandButtons\\BTNDevotion.blp"),
    ("复活", "ReplaceableTextures\\CommandButtons\\BTNResurrection.blp"),
    ("烈焰冲击", "ReplaceableTextures\\CommandButtons\\BTNFireForTheCannon.blp"),
    ("霜冻护甲", "ReplaceableTextures\\CommandButtons\\BTNFrostArmor.blp"),
    ("暴风雪", "ReplaceableTextures\\CommandButtons\\BTNBlizzard.blp"),
    ("闪电链", "ReplaceableTextures\\CommandButtons\\BTNChainLightning.blp"),
    ("疾风步", "ReplaceableTextures\\CommandButtons\\BTNWindWalkOn.blp"),
    ("剑刃风暴", "ReplaceableTextures\\CommandButtons\\BTNWhirlwind.blp"),
    ("攻击之爪", "ReplaceableTextures\\CommandButtons\\BTNClawsOfAttack.blp"),
    ("钢剑", "ReplaceableTextures\\CommandButtons\\BTNSteelMelee.blp"),
    ("钢盾", "ReplaceableTextures\\CommandButtons\\BTNSteelArmor.blp"),
    ("生命药水", "ReplaceableTextures\\CommandButtons\\BTNPotionGreenSmall.blp"),
    ("魔法药水", "ReplaceableTextures\\CommandButtons\\BTNPotionBlueSmall.blp"),
    ("王者之冠", "ReplaceableTextures\\CommandButtons\\BTNHelmutPurple.blp"),
    ("守护指环", "ReplaceableTextures\\CommandButtons\\BTNRingGreen.blp"),
    ("回城卷轴", "ReplaceableTextures\\CommandButtons\\BTNScrollUber.blp"),
    ("选英雄", "ReplaceableTextures\\CommandButtons\\BTNSelectHeroOn.blp"),
    ("技能升级", "ReplaceableTextures\\CommandButtons\\BTNSkillz.blp"),
    ("停止/取消", "ReplaceableTextures\\CommandButtons\\BTNCancel.blp"),
]

PREFAB_META: Dict[str, Dict[str, str]] = {
    "boss_bar": {"label": "首领血条块", "icon": "👹", "desc": "暗红边框首领面板 + 阶段属性行 + 残影血条"},
    "hero_card": {"label": "英雄3D展示卡", "icon": "🛡", "desc": "含 3D 模型视口 + 血蓝双条 + 出战按钮"},
    "skill_bar_4": {"label": "4格技能栏", "icon": "⚔", "desc": "Q/W/E/R 四格技能槽，自带快捷键角标与联机同步"},
    "item_grid_6": {"label": "2×3背包栏", "icon": "🎒", "desc": "标准 6 格方形物品槽，带品质边框"},
    "resource_bar": {"label": "金木资源条", "icon": "💰", "desc": "金币/木材双图标 + 动态金木数值绑定"},
    "talent_card": {"label": "天赋选择卡", "icon": "✨", "desc": "图标 + 标题 + 词缀说明 + 选定按钮"},
    "confirm_dialog": {"label": "确认弹窗", "icon": "💬", "desc": "模态标题栏 + 提示说明 + 确认/取消（自动关闭）"},
}


def resolve_abs_rect(
    x: float,
    y: float,
    w: float,
    h: float,
    anchor: str = "top_left",
    parent_w: float = CANVAS_W,
    parent_h: float = CANVAS_H,
) -> Tuple[float, float, float, float]:
    """将锚点相对坐标 (x, y, w, h) 换算为父容器内的绝对左上角矩形。"""
    fx, fy = _ANCHOR_FACTORS.get(anchor, (0.0, 0.0))
    ax = fx * (parent_w - w) + x
    ay = fy * (parent_h - h) + y
    return (round(ax, 1), round(ay, 1), max(4.0, round(w, 1)), max(4.0, round(h, 1)))


def abs_to_anchored(
    ax: float,
    ay: float,
    w: float,
    h: float,
    anchor: str = "top_left",
    parent_w: float = CANVAS_W,
    parent_h: float = CANVAS_H,
) -> Tuple[float, float]:
    """将父容器内绝对左上角坐标 (ax, ay) 反算为指定锚点的相对偏移 (x, y)。"""
    fx, fy = _ANCHOR_FACTORS.get(anchor, (0.0, 0.0))
    x = ax - fx * (parent_w - w)
    y = ay - fy * (parent_h - h)
    return (round(x, 1), round(y, 1))


def create_default_widget(
    wtype: str,
    widget_id: str,
    *,
    x: float = 0.0,
    y: float = 0.0,
    w: Optional[float] = None,
    h: Optional[float] = None,
    anchor: str = "top_left",
    parent_id: str = "",
) -> Dict[str, Any]:
    """创建指定类型的标准控件节点字典。"""
    wtype = wtype if wtype in WIDGET_TYPE_META else "text"
    dw, dh = WIDGET_TYPE_META[wtype]["default_size"]
    node: Dict[str, Any] = {
        "id": str(widget_id),
        "type": wtype,
        "name": f"{WIDGET_TYPE_META[wtype]['label']} ({widget_id})",
        "parent": str(parent_id or ""),
        "anchor": anchor if anchor in _ANCHOR_FACTORS else "top_left",
        "x": float(x),
        "y": float(y),
        "w": float(w if w is not None else dw),
        "h": float(h if h is not None else dh),
        "visible": True,
        "locked": False,
        "bind_key": "",
        "visible_key": "",
        "action_mode": "callback" if wtype in ("button", "icon_slot", "model3d") else "none",
        "action": "",
        "action_payload": "",
        "tooltip": "",
        "props": {},
    }
    if wtype == "panel":
        node["props"] = {
            "title": "自定义面板",
            "no_titlebar": True,
            "no_scrollbar": True,
            "no_inputs": False,
            "modal_dim": False,
            "bg_alpha": 0.90,
            "bg_color": "#111318",
            "border_color": "#D9A844",
            "accent_color": "#D9A844",
            "glow_border": "",
            "pulse_speed": 0.0,
            "border_size": 1.0,
            "padding": [10, 8],
            "bg_texture": "",
            "anim": "",
            "layout_mode": "free",
        }
    elif wtype == "header_banner":
        node["props"] = {
            "left": "面板标题",
            "right": "副标题 / 状态",
            "accent": "#D9A844",
        }
    elif wtype == "text":
        node["props"] = {
            "text": "示例文本",
            "color": "#F2EAD9",
            "font_size": 17,
            "wrap": True,
        }
    elif wtype == "button":
        node["action"] = f"ui:{widget_id}"
        node["props"] = {
            "label": "点击按钮",
            "color": "#38527A",
            "text_color": "#FFF6E0",
        }
    elif wtype == "progress":
        node["props"] = {
            "value": 0.75,
            "overlay": "750 / 1000 (75%)",
            "color": "#28AA55",
            "trail_color": "#FFFFFFCC",
        }
    elif wtype == "icon_slot":
        node["action"] = f"ui:{widget_id}"
        node["props"] = {
            "path": "ReplaceableTextures\\CommandButtons\\BTNSelectHeroOn.blp",
            "border_color": "#D9A844",
            "corner_text": "",
        }
    elif wtype == "image":
        node["action_mode"] = "none"
        node["action"] = ""
        node["props"] = {
            "path": "ReplaceableTextures\\CommandButtons\\BTNSelectHeroOn.blp",
            "alpha": 1.0,
            "border_color": "",
        }
    elif wtype == "model3d":
        node["action"] = f"ui:{widget_id}"
        node["props"] = {
            "path": "units\\human\\HeroPaladin\\HeroPaladin.mdx",
            "portrait_path": "units\\human\\HeroPaladin\\HeroPaladin_Portrait.mdx",
            "fallback_icon": "ReplaceableTextures\\CommandButtons\\BTNHeroPaladin.blp",
            "team_color": 0,
            "border_color": "#D9A844",
        }
    elif wtype == "stat_row":
        node["props"] = {
            "left": "当前波次",
            "left_color": "#FFCC44",
            "right": "第 1 / 15 波",
            "right_color": "#E6ECF5",
        }
    elif wtype == "separator":
        node["props"] = {
            "color": "#9E824888",
        }
    elif wtype == "sparkline":
        node["props"] = {
            "values": [24, 38, 31, 49, 44, 62, 58, 71],
            "color": "#66EE99",
            "overlay": "伤害趋势",
        }
    elif wtype == "button_row":
        node["action_mode"] = "callback"
        node["props"] = {
            "buttons": [
                {"id": f"{widget_id}_b1", "label": "确认", "action": f"{widget_id}:b1", "color": "#287A3E", "tooltip": ""},
                {"id": f"{widget_id}_b2", "label": "升级", "action": f"{widget_id}:b2", "color": "#38527A", "tooltip": ""},
                {"id": f"{widget_id}_b3", "label": "取消", "action": f"{widget_id}:b3", "color": "#525B6B", "tooltip": ""},
            ],
        }
    elif wtype == "tabs":
        node["action_mode"] = "callback"
        node["props"] = {
            "active_index": 0,
            "items": [
                {"id": f"{widget_id}_t0", "label": "全部", "action": f"{widget_id}:tab:0", "w": 110},
                {"id": f"{widget_id}_t1", "label": "装备", "action": f"{widget_id}:tab:1", "w": 110},
                {"id": f"{widget_id}_t2", "label": "材料", "action": f"{widget_id}:tab:2", "w": 110},
            ],
        }
    elif wtype == "grid":
        node["action_mode"] = "callback"
        node["props"] = {
            "cols": 3,
            "card_h": 116,
            "cards": [
                {"id": f"{widget_id}_c1", "title": "条目 1", "subtitle": "稀有 · Lv.1", "desc": "示例说明文本", "btn_label": "选择", "action": f"{widget_id}:pick:1", "accent_color": "#D9A844"},
                {"id": f"{widget_id}_c2", "title": "条目 2", "subtitle": "史诗 · Lv.2", "desc": "示例说明文本", "btn_label": "选择", "action": f"{widget_id}:pick:2", "accent_color": "#BB55FF"},
                {"id": f"{widget_id}_c3", "title": "条目 3", "subtitle": "传说 · Lv.3", "desc": "示例说明文本", "btn_label": "选择", "action": f"{widget_id}:pick:3", "accent_color": "#FF9922"},
            ],
        }
    elif wtype == "minimap":
        node["action_mode"] = "callback"
        node["action"] = "hud:mm_click"
        node["props"] = {
            "path": "war3mapMap.blp",
            "border_color": "#D9A844",
        }
    return node


def normalize_layout_doc(raw: Dict[str, Any], *, default_id: str = "custom_ui") -> Dict[str, Any]:
    """清洗并补齐 .ui.json 文档结构，确保兼容旧版本或 AI 手写 JSON。"""
    doc = copy.deepcopy(raw) if isinstance(raw, dict) else {}
    layout_id = str(doc.get("id") or default_id).strip() or default_id
    layout_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", layout_id)
    canvas = doc.get("canvas") if isinstance(doc.get("canvas"), dict) else {}
    cw = int(canvas.get("width", CANVAS_W) or CANVAS_W)
    ch = int(canvas.get("height", CANVAS_H) or CANVAS_H)

    out_widgets: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    raw_widgets = doc.get("widgets") if isinstance(doc.get("widgets"), list) else []
    for idx, item in enumerate(raw_widgets):
        if not isinstance(item, dict):
            continue
        wtype = str(item.get("type") or "text")
        if wtype not in WIDGET_TYPE_META:
            wtype = "text"
        wid = str(item.get("id") or f"{wtype}_{idx + 1}").strip()
        if not wid or wid in seen_ids:
            base = wid or wtype
            n = 1
            while f"{base}_{n}" in seen_ids:
                n += 1
            wid = f"{base}_{n}"
        seen_ids.add(wid)

        base_node = create_default_widget(
            wtype,
            wid,
            x=float(item.get("x", 0.0) or 0.0),
            y=float(item.get("y", 0.0) or 0.0),
            w=float(item.get("w", WIDGET_TYPE_META[wtype]["default_size"][0]) or WIDGET_TYPE_META[wtype]["default_size"][0]),
            h=float(item.get("h", WIDGET_TYPE_META[wtype]["default_size"][1]) or WIDGET_TYPE_META[wtype]["default_size"][1]),
            anchor=str(item.get("anchor") or "top_left"),
            parent_id=str(item.get("parent") or ""),
        )
        base_node["name"] = str(item.get("name") or base_node["name"])
        base_node["visible"] = bool(item.get("visible", True))
        base_node["locked"] = bool(item.get("locked", False))
        base_node["bind_key"] = str(item.get("bind_key") or "")
        base_node["visible_key"] = str(item.get("visible_key") or "")
        raw_act = str(item.get("action") if "action" in item else base_node["action"])
        base_node["action"] = raw_act
        if "action_mode" in item and str(item.get("action_mode") or "") in ACTION_MODES:
            base_node["action_mode"] = str(item["action_mode"])
        elif not raw_act:
            base_node["action_mode"] = "none"
        base_node["action_payload"] = str(item.get("action_payload") or "")
        base_node["tooltip"] = str(item.get("tooltip") or "")
        if isinstance(item.get("props"), dict):
            base_node["props"].update(item["props"])
        out_widgets.append(base_node)

    # 校验 parent 引用必须指向已存在的 panel
    valid_panels = {w["id"] for w in out_widgets if w["type"] == "panel"}
    for w in out_widgets:
        if w["parent"] and (w["parent"] not in valid_panels or w["parent"] == w["id"]):
            w["parent"] = ""

    return {
        "schema_version": SCHEMA_VERSION,
        "id": layout_id,
        "name": str(doc.get("name") or layout_id),
        "description": str(doc.get("description") or ""),
        "theme": str(doc.get("theme") or ""),
        "canvas": {"width": cw, "height": ch},
        "preview_data": dict(doc.get("preview_data")) if isinstance(doc.get("preview_data"), dict) else {},
        "widgets": out_widgets,
    }


def _render_template_str(text: str, data: Dict[str, Any]) -> str:
    if not text or "{{" not in text or not data:
        return text

    def _repl(m: re.Match[str]) -> str:
        key = m.group(1)
        if key in data:
            return str(data[key])
        return m.group(0)

    return _TEMPLATE_RE.sub(_repl, text)


def _resolve_asset_path(raw_path: str, project_root: Optional[Path]) -> str:
    p = str(raw_path or "").strip()
    if not p or project_root is None:
        return p
    low = p.lower()
    if low.startswith("replaceabletextures\\") or low.startswith("replaceabletextures/") or low.startswith("ui\\") or low.startswith("textures\\"):
        # 先检查项目 assets/ 下是否有同名覆盖文件
        cand = project_root / "assets" / p.replace("\\", "/")
        if cand.is_file():
            return str(cand)
        return p
    cand_abs = Path(p)
    if cand_abs.is_absolute():
        return str(cand_abs)
    for base in (project_root, project_root / "assets"):
        cand = base / p.replace("\\", "/")
        if cand.is_file():
            return str(cand)
    return p


def _compile_leaf_widget(
    node: Dict[str, Any],
    data: Dict[str, Any],
    *,
    project_root: Optional[Path] = None,
    same_line: bool = False,
) -> Dict[str, Any]:
    """将单个非容器控件节点编译为 war3_imgui.dll 支持的 widget 字典。"""
    wtype = node["type"]
    wid = node["id"]
    props = node.get("props") or {}
    bind_key = str(node.get("bind_key") or "").strip()
    act_mode = str(node.get("action_mode") or ("callback" if node.get("action") else "none"))
    raw_act = _render_template_str(str(node.get("action") or ""), data)
    action = "" if act_mode == "none" else (raw_act or (f"ui:close:{wid}" if act_mode == "close_self" else f"ui:{wid}"))
    tooltip = _render_template_str(str(node.get("tooltip") or ""), data)
    w = float(node.get("w", 100))
    h = float(node.get("h", 28))

    out: Dict[str, Any] = {"type": wtype, "id": wid}
    if same_line:
        out["same_line"] = True

    if wtype == "text":
        txt = str(data[bind_key]) if (bind_key and bind_key in data) else _render_template_str(str(props.get("text", "")), data)
        out["text"] = txt
        out["color"] = str(props.get("color") or "#F2EAD9")
        out["wrap"] = bool(props.get("wrap", True))
    elif wtype == "button":
        lbl = str(data[bind_key]) if (bind_key and bind_key in data) else _render_template_str(str(props.get("label", "按钮")), data)
        out["label"] = lbl
        out["action"] = action or f"ui:{wid}"
        out["w"] = w
        out["h"] = h
        if props.get("color"):
            out["color"] = str(props["color"])
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "progress":
        val = props.get("value", 0.5)
        if bind_key and bind_key in data:
            try:
                val = float(data[bind_key])
            except (TypeError, ValueError):
                pass
        val = max(0.0, min(1.0, float(val)))
        out["value"] = val
        out["overlay"] = _render_template_str(str(props.get("overlay", "")), data)
        out["color"] = str(props.get("color") or "#28AA55")
        if props.get("trail_color"):
            out["trail_color"] = str(props["trail_color"])
        out["h"] = h
    elif wtype == "icon_slot":
        raw_icon = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", ""))
        out["path"] = _resolve_asset_path(raw_icon, project_root)
        out["w"] = w
        out["h"] = h
        if action:
            out["action"] = action
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if props.get("corner_text"):
            out["corner_text"] = _render_template_str(str(props["corner_text"]), data)
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "image":
        raw_img = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", ""))
        out["type"] = "icon_slot"
        out["path"] = _resolve_asset_path(raw_img, project_root)
        out["w"] = w
        out["h"] = h
        out["border_color"] = str(props.get("border_color") or "#00000000")
        if action and str(node.get("action_mode") or "none") != "none":
            out["action"] = action
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "model3d":
        raw_mdl = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", ""))
        out["path"] = _resolve_asset_path(raw_mdl, project_root)
        if props.get("portrait_path"):
            out["portrait_path"] = _resolve_asset_path(str(props["portrait_path"]), project_root)
        if props.get("fallback_icon"):
            out["fallback_icon"] = _resolve_asset_path(str(props["fallback_icon"]), project_root)
        out["team_color"] = int(props.get("team_color", 0) or 0)
        out["w"] = w
        out["h"] = h
        if action:
            out["action"] = action
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "stat_row":
        out["left"] = _render_template_str(str(props.get("left", "")), data)
        out["left_color"] = str(props.get("left_color") or "#FFCC44")
        right_txt = str(data[bind_key]) if (bind_key and bind_key in data) else _render_template_str(str(props.get("right", "")), data)
        out["right"] = right_txt
        out["right_color"] = str(props.get("right_color") or "#E6ECF5")
    elif wtype == "header_banner":
        out["left"] = _render_template_str(str(props.get("left", "")), data)
        out["right"] = _render_template_str(str(props.get("right", "")), data)
        out["accent"] = str(props.get("accent") or "#D9A844")
        out["h"] = h
    elif wtype == "separator":
        if props.get("color"):
            out["color"] = str(props["color"])
    elif wtype == "sparkline":
        vals = props.get("values") or [0.0, 0.0]
        if bind_key and isinstance(data.get(bind_key), (list, tuple)):
            vals = [float(v) for v in data[bind_key]]
        out["values"] = [float(v) for v in vals] if vals else [0.0, 0.0]
        out["color"] = str(props.get("color") or "#66EE99")
        out["overlay"] = _render_template_str(str(props.get("overlay", "")), data)
        out["h"] = h
    elif wtype == "button_row":
        raw_btns = data[bind_key] if (bind_key and isinstance(data.get(bind_key), list)) else (props.get("buttons") or [])
        compiled_btns = []
        for idx, b in enumerate(raw_btns):
            if not isinstance(b, dict):
                continue
            cb = {
                "id": str(b.get("id") or f"{wid}_b{idx}"),
                "label": _render_template_str(str(b.get("label") or f"按钮{idx + 1}"), data),
                "action": _render_template_str(str(b.get("action") or f"{wid}:b{idx}"), data),
            }
            if b.get("color"):
                cb["color"] = str(b["color"])
            if b.get("tooltip"):
                cb["tooltip"] = _render_template_str(str(b["tooltip"]), data)
            compiled_btns.append(cb)
        out["h"] = h
        out["buttons"] = compiled_btns
    elif wtype == "tabs":
        raw_items = props.get("items") or []
        active_idx = int(data[bind_key]) if (bind_key and bind_key in data and isinstance(data[bind_key], int)) else int(props.get("active_index", 0) or 0)
        compiled_tabs = []
        for idx, it in enumerate(raw_items):
            if not isinstance(it, dict):
                continue
            compiled_tabs.append({
                "id": str(it.get("id") or f"{wid}_t{idx}"),
                "label": _render_template_str(str(it.get("label") or f"页签{idx + 1}"), data),
                "active": idx == active_idx,
                "action": _render_template_str(str(it.get("action") or f"{wid}:tab:{idx}"), data),
                "w": float(it.get("w", 110) or 110),
            })
        out["h"] = h
        out["items"] = compiled_tabs
    elif wtype == "grid":
        raw_cards = data[bind_key] if (bind_key and isinstance(data.get(bind_key), list)) else (props.get("cards") or [])
        card_h = float(props.get("card_h", 116) or 116)
        compiled_cards = []
        for idx, c in enumerate(raw_cards):
            if not isinstance(c, dict):
                continue
            cc = {
                "id": str(c.get("id") or f"{wid}_c{idx}"),
                "title": _render_template_str(str(c.get("title") or ""), data),
                "subtitle": _render_template_str(str(c.get("subtitle") or ""), data),
                "desc": _render_template_str(str(c.get("desc") or ""), data),
                "btn_label": _render_template_str(str(c.get("btn_label") or "选择"), data),
                "action": _render_template_str(str(c.get("action") or f"{wid}:pick:{idx}"), data),
                "accent_color": str(c.get("accent_color") or "#D9A844"),
                "h": float(c.get("h", card_h) or card_h),
            }
            if c.get("selected"):
                cc["selected"] = True
            if c.get("tooltip"):
                cc["tooltip"] = _render_template_str(str(c["tooltip"]), data)
            compiled_cards.append(cc)
        out["cols"] = max(1, int(props.get("cols", 3) or 3))
        out["cards"] = compiled_cards
    elif wtype == "minimap":
        raw_mm = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", "war3mapMap.blp"))
        out["path"] = _resolve_asset_path(raw_mm, project_root)
        out["w"] = w
        out["h"] = h
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if action:
            out["action"] = action
    return out


def compile_layout_to_imgui_windows(
    doc: Dict[str, Any],
    data: Optional[Dict[str, Any]] = None,
    *,
    project_root: Optional[Path] = None,
    win_prefix: str = "",
) -> List[Tuple[str, Dict[str, Any]]]:
    """
    将 .ui.json 文档编译为一组 (win_id, win_spec)，直接喂给 imgui_overlay.set_window()。

    - panel (layout_mode="flow"): 1 个 ImGui 窗口 + 按坐标排序的流式子控件。
    - panel (layout_mode="free"): 1 个背景面板窗口 + 每个子控件 1 个零边距透明定位微窗口，
      实现 1920×1080 像素级所见即所得。
    - 顶层自由控件: 1 个零边距透明定位微窗口。
    """
    norm = normalize_layout_doc(doc)
    merged_data: Dict[str, Any] = {}
    if isinstance(norm.get("preview_data"), dict):
        merged_data.update(norm["preview_data"])
    if isinstance(data, dict):
        merged_data.update(data)

    canvas = norm["canvas"]
    cw = float(canvas.get("width", CANVAS_W))
    ch = float(canvas.get("height", CANVAS_H))
    prefix = win_prefix or f"uil_{norm['id']}"

    widgets = norm["widgets"]
    panel_rects: Dict[str, Tuple[float, float, float, float]] = {}
    panel_nodes: Dict[str, Dict[str, Any]] = {}
    children_by_panel: Dict[str, List[Dict[str, Any]]] = {}
    top_leaves: List[Dict[str, Any]] = []

    def _is_visible(node: Dict[str, Any]) -> bool:
        if not node.get("visible", True):
            return False
        vkey = str(node.get("visible_key") or "").strip()
        if vkey and vkey in merged_data:
            return bool(merged_data[vkey])
        return True

    for node in widgets:
        if node["type"] == "panel":
            panel_nodes[node["id"]] = node
            children_by_panel.setdefault(node["id"], [])
            panel_rects[node["id"]] = resolve_abs_rect(
                node["x"], node["y"], node["w"], node["h"], node.get("anchor", "top_left"), cw, ch
            )

    for node in widgets:
        if node["type"] == "panel":
            continue
        pid = str(node.get("parent") or "")
        if pid and pid in panel_nodes:
            children_by_panel[pid].append(node)
        else:
            top_leaves.append(node)

    windows: List[Tuple[str, Dict[str, Any]]] = []

    def _make_free_micro_window(
        win_id: str,
        node: Dict[str, Any],
        abs_x: float,
        abs_y: float,
        w: float,
        h: float,
        *,
        force_no_inputs: bool = False,
    ) -> Tuple[str, Dict[str, Any]]:
        wtype = node["type"]
        # 非交互控件默认 no_inputs=True，避免遮挡下方点击或 3D 地面
        act_mode = str(node.get("action_mode") or "callback")
        interactive = wtype in ("button", "icon_slot", "model3d", "image", "button_row", "tabs", "grid", "minimap") and (act_mode != "none") and bool(
            node.get("action") or act_mode == "close_self" or wtype in ("button", "button_row", "tabs", "grid", "minimap")
        )
        no_inputs = True if force_no_inputs else (not interactive)
        if wtype == "image" and not interactive:
            props = node.get("props") or {}
            bind_key = str(node.get("bind_key") or "").strip()
            raw_img = str(merged_data[bind_key]) if (bind_key and bind_key in merged_data) else str(props.get("path", ""))
            bcol = str(props.get("border_color") or "").strip()
            has_border = bool(bcol and bcol.upper() != "#00000000")
            spec = {
                "title": node.get("name") or node["id"],
                "x": round(abs_x, 1),
                "y": round(abs_y, 1),
                "w": max(8.0, round(w, 1)),
                "h": max(8.0, round(h, 1)),
                "no_titlebar": True,
                "no_scrollbar": True,
                "no_inputs": True,
                "border_size": 1.0 if has_border else 0.0,
                "padding": [0, 0],
                "bg_alpha": max(0.0, min(1.0, float(props.get("alpha", 1.0)))),
                "bg_texture": _resolve_asset_path(raw_img, project_root),
                "visible": True,
                "widgets": [],
            }
            if has_border:
                spec["border_color"] = bcol
            return (win_id, spec)
        compiled = _compile_leaf_widget(node, merged_data, project_root=project_root)
        # 微窗口略微留出 2px 避免 ImGui 裁切
        spec: Dict[str, Any] = {
            "title": node.get("name") or node["id"],
            "x": round(abs_x, 1),
            "y": round(abs_y, 1),
            "w": max(16.0, round(w + 4.0, 1)),
            "h": max(16.0, round(h + 4.0, 1)),
            "no_titlebar": True,
            "no_scrollbar": True,
            "no_inputs": no_inputs,
            "border_size": 0.0,
            "padding": [2, 2],
            "bg_alpha": 0.0,
            "visible": True,
            "widgets": [compiled],
        }
        return (win_id, spec)

    # 按“顶层条目顺序（面板与顶层自由控件混排）”严格分组输出，确保上层面板完整遮盖下层面板及其所有子控件
    for node in widgets:
        if node.get("parent") and str(node["parent"]) in panel_nodes:
            continue
        if not _is_visible(node):
            continue

        if node["type"] != "panel":
            ax, ay, w, h = resolve_abs_rect(
                node["x"], node["y"], node["w"], node["h"], node.get("anchor", "top_left"), cw, ch
            )
            windows.append(_make_free_micro_window(f"{prefix}__{node['id']}", node, ax, ay, w, h))
            continue

        pid = node["id"]
        px, py, pw, ph = panel_rects[pid]
        props = node.get("props") or {}
        layout_mode = str(props.get("layout_mode") or "free")
        no_inputs = bool(props.get("no_inputs", False))

        win_spec: Dict[str, Any] = {
            "title": _render_template_str(str(props.get("title") or node.get("name") or pid), merged_data),
            "x": px,
            "y": py,
            "w": pw,
            "h": ph,
            "no_titlebar": bool(props.get("no_titlebar", True)),
            "no_scrollbar": bool(props.get("no_scrollbar", True)),
            "no_inputs": no_inputs,
            "modal_dim": bool(props.get("modal_dim", False)),
            "bg_alpha": float(props.get("bg_alpha", 0.90)),
            "border_size": float(props.get("border_size", 1.0)),
            "padding": list(props.get("padding") or [10, 8]),
            "visible": True,
            "widgets": [],
        }
        if props.get("border_color"):
            win_spec["border_color"] = str(props["border_color"])
        if props.get("accent_color"):
            win_spec["accent_color"] = str(props["accent_color"])
        if props.get("glow_border") and str(props["glow_border"]).strip().upper() != "#00000000":
            win_spec["glow_border"] = str(props["glow_border"])
        if props.get("anim"):
            win_spec["anim"] = str(props["anim"])
        if float(props.get("pulse_speed", 0.0) or 0.0) > 0:
            win_spec["pulse_speed"] = float(props["pulse_speed"])
        if props.get("bg_texture"):
            win_spec["bg_texture"] = _resolve_asset_path(str(props["bg_texture"]), project_root)

        kids = [c for c in children_by_panel.get(pid, []) if _is_visible(c)]
        if layout_mode == "flow":
            positioned = []
            for c in kids:
                cx, cy, cw_c, ch_c = resolve_abs_rect(
                    c["x"], c["y"], c["w"], c["h"], c.get("anchor", "top_left"), pw, ph
                )
                positioned.append((cy, cx, c))
            positioned.sort(key=lambda t: (round(t[0] / 8.0), t[1]))
            prev_y: Optional[float] = None
            for cy, _cx, c in positioned:
                same_line = prev_y is not None and abs(cy - prev_y) <= 10.0
                win_spec["widgets"].append(
                    _compile_leaf_widget(c, merged_data, project_root=project_root, same_line=same_line)
                )
                prev_y = cy
            windows.append((f"{prefix}__{pid}", win_spec))
        else:
            windows.append((f"{prefix}__{pid}", win_spec))
            for c in kids:
                cx, cy, cw_c, ch_c = resolve_abs_rect(
                    c["x"], c["y"], c["w"], c["h"], c.get("anchor", "top_left"), pw, ph
                )
                windows.append(
                    _make_free_micro_window(
                        f"{prefix}__{pid}__{c['id']}",
                        c,
                        px + cx,
                        py + cy,
                        cw_c,
                        ch_c,
                        force_no_inputs=no_inputs,
                    )
                )

    return windows


# ── 内置 War3 RPG 起步模板 ───────────────────────────────────────────────

BUILTIN_TEMPLATES: Dict[str, str] = {
    "blank": "空白暗黑面板",
    "hud_top_bar": "顶部战况与水晶血条",
    "quick_bar": "右上角快捷指令栏",
    "choice_modal": "三选一天赋 / 商店弹窗",
}


def create_template_doc(template_key: str, layout_id: str = "custom_ui", name: str = "") -> Dict[str, Any]:
    """根据内置模板生成开箱即用的 .ui.json 文档。"""
    key = template_key if template_key in BUILTIN_TEMPLATES else "blank"
    display_name = name or BUILTIN_TEMPLATES[key]

    if key == "hud_top_bar":
        p = create_default_widget("panel", "hud_panel", x=0, y=56, w=580, h=76, anchor="top_center")
        p["name"] = "顶部战况底板"
        p["props"].update({"title": "战况条", "no_inputs": True, "bg_alpha": 0.86, "accent_color": "#D9A844"})
        w1 = create_default_widget("stat_row", "wave_row", x=14, y=10, w=552, h=24, parent_id="hud_panel")
        w1["props"].update({
            "left": "第 {{wave}} / {{total_waves}} 波 · 备战倒计时 {{cd}}s",
            "left_color": "#FFCC44",
            "right": "存活敌军: {{alive}}",
            "right_color": "#E6ECF5",
        })
        w2 = create_default_widget("progress", "base_hp", x=14, y=40, w=552, h=24, parent_id="hud_panel")
        w2["bind_key"] = "base_hp_ratio"
        w2["props"].update({
            "value": 0.85,
            "overlay": "圣域水晶  {{base_hp}} / {{base_max_hp}}",
            "color": "#28AA55",
            "trail_color": "#FFFFFFCC",
        })
        return normalize_layout_doc({
            "id": layout_id,
            "name": display_name,
            "description": "顶部居中战况与基地血条（no_inputs 零遮挡鼠标）",
            "preview_data": {"wave": 1, "total_waves": 15, "cd": 25, "alive": 0, "base_hp": 25000, "base_max_hp": 25000, "base_hp_ratio": 1.0},
            "widgets": [p, w1, w2],
        }, default_id=layout_id)

    if key == "quick_bar":
        p = create_default_widget("panel", "quick_panel", x=-16, y=52, w=420, h=96, anchor="top_right")
        p["name"] = "快捷操作栏"
        p["props"].update({"title": "快捷栏", "bg_alpha": 0.88, "accent_color": "#D9A844"})
        btns = [
            ("btn_shop", "锻造商店", "qb:shop", "#8C631E", 12, 12),
            ("btn_challenge", "挑战秘境", "qb:challenge", "#5E2D7A", 146, 12),
            ("btn_home", "一键回城", "qb:home", "#246E3C", 280, 12),
            ("btn_gold", "金币房", "qb:room_gold", "#38527A", 12, 52),
            ("btn_exp", "经验房", "qb:room_exp", "#38527A", 146, 52),
            ("btn_pause", "圣域停怪", "qb:pause", "#1D6673", 280, 52),
        ]
        widgets: List[Dict[str, Any]] = [p]
        for bid, lbl, act, col, bx, by in btns:
            b = create_default_widget("button", bid, x=bx, y=by, w=126, h=32, parent_id="quick_panel")
            b["action"] = act
            b["props"].update({"label": lbl, "color": col})
            widgets.append(b)
        return normalize_layout_doc({
            "id": layout_id,
            "name": display_name,
            "description": "右上角常驻快捷指令栏",
            "widgets": widgets,
        }, default_id=layout_id)

    if key == "choice_modal":
        p = create_default_widget("panel", "modal_panel", x=0, y=-20, w=860, h=420, anchor="center")
        p["name"] = "三选一弹窗"
        p["props"].update({"title": "天赋觉醒 · 三选一", "modal_dim": True, "bg_alpha": 0.94, "accent_color": "#D9A844", "anim": "pop"})
        hdr = create_default_widget("header_banner", "modal_hdr", x=18, y=14, w=824, h=34, parent_id="modal_panel")
        hdr["props"].update({"left": "天赋觉醒 · 请选择一项强化", "right": "当前层数: {{tier}}", "accent": "#D9A844"})
        sep = create_default_widget("separator", "modal_sep", x=18, y=56, w=824, h=8, parent_id="modal_panel")
        widgets = [p, hdr, sep]
        card_specs = [
            ("c1", "烈焰斩击", "攻击附加 35% 范围火焰溅射伤害", "#C84A2A", "ReplaceableTextures\\CommandButtons\\BTNFireForTheCannon.blp", 26),
            ("c2", "寒霜护盾", "受击时冻结周围敌军 1.5 秒并回复生命", "#2A72B8", "ReplaceableTextures\\CommandButtons\\BTNFrostArmor.blp", 298),
            ("c3", "圣光祝福", "全属性提升 25%，技能冷却缩减 15%", "#B88C24", "ReplaceableTextures\\CommandButtons\\BTNHolyBolt.blp", 570),
        ]
        for cid, title, desc, col, icon, cx in card_specs:
            ic = create_default_widget("icon_slot", f"{cid}_icon", x=cx + 92, y=82, w=76, h=76, parent_id="modal_panel")
            ic["action"] = f"talent:pick:{cid}"
            ic["props"].update({"path": icon, "border_color": col})
            t1 = create_default_widget("text", f"{cid}_title", x=cx + 10, y=172, w=240, h=28, parent_id="modal_panel")
            t1["props"].update({"text": title, "color": "#FFE066", "font_size": 19})
            t2 = create_default_widget("text", f"{cid}_desc", x=cx + 10, y=206, w=240, h=92, parent_id="modal_panel")
            t2["props"].update({"text": desc, "color": "#DCE2EC", "font_size": 15, "wrap": True})
            btn = create_default_widget("button", f"{cid}_btn", x=cx + 22, y=322, w=216, h=42, parent_id="modal_panel")
            btn["action"] = f"talent:pick:{cid}"
            btn["props"].update({"label": f"选择 {title}", "color": col})
            widgets.extend([ic, t1, t2, btn])
        return normalize_layout_doc({
            "id": layout_id,
            "name": display_name,
            "description": "居中模态三选一天赋卡片弹窗",
            "preview_data": {"tier": 1},
            "widgets": widgets,
        }, default_id=layout_id)

    # blank
    p = create_default_widget("panel", "main_panel", x=0, y=0, w=520, h=300, anchor="center")
    p["name"] = "主面板"
    hdr = create_default_widget("header_banner", "title_bar", x=14, y=12, w=492, h=32, parent_id="main_panel")
    hdr["props"].update({"left": display_name, "right": "1920×1080 ImGui", "accent": "#D9A844"})
    txt = create_default_widget("text", "desc_text", x=16, y=62, w=488, h=48, parent_id="main_panel")
    txt["props"].update({"text": "从左侧控件库拖放或点击添加控件，开启「局内实时联调」即可在魔兽中秒看效果。", "color": "#E6ECF5"})
    btn = create_default_widget("button", "ok_btn", x=180, y=234, w=160, h=40, parent_id="main_panel")
    btn["action"] = f"{layout_id}:confirm"
    btn["props"].update({"label": "确认", "color": "#287A3E"})
    return normalize_layout_doc({
        "id": layout_id,
        "name": display_name,
        "description": "基础暗黑金边界面模板",
        "widgets": [p, hdr, txt, btn],
    }, default_id=layout_id)


def _unique_id(base: str, used: set[str]) -> str:
    if base not in used:
        used.add(base)
        return base
    n = 1
    while f"{base}_{n}" in used:
        n += 1
    out = f"{base}_{n}"
    used.add(out)
    return out


def instantiate_prefab(
    prefab_key: str,
    existing_ids: set[str],
    *,
    center_x: float = CANVAS_W / 2.0,
    center_y: float = CANVAS_H / 2.0,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    一键实例化一个 War3 RPG 预制组合控件。
    返回 (新增控件节点列表, 建议合并进 preview_data 的示例数据字典)。
    """
    used = set(existing_ids)
    nodes: List[Dict[str, Any]] = []
    sample_data: Dict[str, Any] = {}

    if prefab_key == "boss_bar":
        pid = _unique_id("boss_panel", used)
        p = create_default_widget("panel", pid, x=round(center_x - 360, 1), y=120.0, w=720, h=74)
        p["name"] = "Boss 血条块"
        p["visible_key"] = "show_boss"
        p["props"].update({
            "title": "Boss 血条", "no_inputs": True, "bg_alpha": 0.90,
            "border_color": "#FF4444", "accent_color": "#FF3344", "glow_border": "#FF5544", "anim": "slide_up",
        })
        r = create_default_widget("stat_row", _unique_id("boss_row", used), x=14, y=8, w=692, h=24, parent_id=pid)
        r["props"].update({
            "left": "【P{{boss_phase}} 首领降临】 {{boss_name}}", "left_color": "#FF6666",
            "right": "{{boss_pct}}%", "right_color": "#FFE066",
        })
        bar = create_default_widget("progress", _unique_id("boss_hp", used), x=14, y=38, w=692, h=24, parent_id=pid)
        bar["bind_key"] = "boss_hp_ratio"
        bar["props"].update({
            "value": 0.78, "overlay": "{{boss_hp}} / {{boss_max_hp}}",
            "color": "#CC2233", "trail_color": "#FFE8AAEE",
        })
        nodes = [p, r, bar]
        sample_data = {
            "show_boss": True, "boss_phase": 2, "boss_name": "深渊魔王 · 玛诺洛斯",
            "boss_pct": 78, "boss_hp": 156000, "boss_max_hp": 200000, "boss_hp_ratio": 0.78,
        }

    elif prefab_key == "hero_card":
        pid = _unique_id("hero_card", used)
        p = create_default_widget("panel", pid, x=round(center_x - 160, 1), y=round(center_y - 190, 1), w=320, h=380)
        p["name"] = "英雄 3D 展示卡"
        p["props"].update({"title": "英雄展示", "bg_alpha": 0.92, "border_color": "#D9A844", "accent_color": "#D9A844"})
        hdr = create_default_widget("header_banner", _unique_id("hero_hdr", used), x=12, y=10, w=296, h=30, parent_id=pid)
        hdr["props"].update({"left": "{{hero_name}}", "right": "Lv.{{hero_lv}}", "accent": "#D9A844"})
        m3d = create_default_widget("model3d", _unique_id("hero_m3d", used), x=72, y=50, w=176, h=176, parent_id=pid)
        m3d["bind_key"] = "hero_model"
        m3d["action"] = "hero:focus"
        m3d["tooltip"] = "点击聚焦英雄"
        hp = create_default_widget("progress", _unique_id("hero_hp", used), x=16, y=238, w=288, h=22, parent_id=pid)
        hp["bind_key"] = "hp_ratio"
        hp["props"].update({"value": 0.88, "overlay": "生命 {{hero_hp}} / {{hero_max_hp}}", "color": "#28AA55"})
        mp = create_default_widget("progress", _unique_id("hero_mp", used), x=16, y=266, w=288, h=18, parent_id=pid)
        mp["bind_key"] = "mp_ratio"
        mp["props"].update({"value": 0.65, "overlay": "魔法 {{hero_mp}} / {{hero_max_mp}}", "color": "#2A6FD6"})
        btn = create_default_widget("button", _unique_id("hero_lock_btn", used), x=36, y=312, w=248, h=42, parent_id=pid)
        btn["action_mode"] = "sync"
        btn["action"] = "gameplay:hero_select"
        btn["action_payload"] = '{"hero_id": "paladin"}'
        btn["props"].update({"label": "★ 锁定出战", "color": "#287A3E"})
        nodes = [p, hdr, m3d, hp, mp, btn]
        sample_data = {
            "hero_name": "破晓圣裁官", "hero_lv": 12,
            "hero_hp": 4400, "hero_max_hp": 5000, "hp_ratio": 0.88,
            "hero_mp": 780, "hero_max_mp": 1200, "mp_ratio": 0.65,
        }

    elif prefab_key == "skill_bar_4":
        pid = _unique_id("skill_bar", used)
        p = create_default_widget("panel", pid, x=round(center_x - 156, 1), y=round(center_y - 44, 1), w=312, h=88)
        p["name"] = "4 格技能栏"
        p["props"].update({"title": "技能栏", "bg_alpha": 0.88, "border_color": "#D9A844"})
        icons = [
            ("Q", "ReplaceableTextures\\CommandButtons\\BTNHolyBolt.blp"),
            ("W", "ReplaceableTextures\\CommandButtons\\BTNDivineIntervention.blp"),
            ("E", "ReplaceableTextures\\CommandButtons\\BTNDevotion.blp"),
            ("R", "ReplaceableTextures\\CommandButtons\\BTNResurrection.blp"),
        ]
        nodes = [p]
        for idx, (hk, ic_path) in enumerate(icons):
            s = create_default_widget("icon_slot", _unique_id(f"skill_{hk.lower()}", used), x=14 + idx * 72, y=12, w=64, h=64, parent_id=pid)
            s["name"] = f"技能槽 {hk}"
            s["action_mode"] = "sync"
            s["action"] = f"gameplay:skill_cast:{idx}"
            s["tooltip"] = f"释放技能 [{hk}]"
            s["props"].update({"path": ic_path, "border_color": "#D9A844", "corner_text": hk})
            nodes.append(s)

    elif prefab_key == "item_grid_6":
        pid = _unique_id("item_bag", used)
        p = create_default_widget("panel", pid, x=round(center_x - 114, 1), y=round(center_y - 106, 1), w=228, h=156)
        p["name"] = "2×3 背包栏"
        p["props"].update({"title": "背包", "bg_alpha": 0.88, "border_color": "#A88B4A"})
        nodes = [p]
        rarity_cols = ["#8A8A99", "#4499FF", "#BB55FF", "#FF9922", "#FF4433", "#8A8A99"]
        for i in range(6):
            row, col = divmod(i, 3)
            s = create_default_widget("icon_slot", _unique_id(f"bag_slot_{i}", used), x=14 + col * 68, y=12 + row * 68, w=60, h=60, parent_id=pid)
            s["name"] = f"物品槽 {i + 1}"
            s["action_mode"] = "sync"
            s["action"] = f"gameplay:item_use:{i}"
            s["props"].update({
                "path": "ReplaceableTextures\\CommandButtons\\BTNClawsOfAttack.blp",
                "border_color": rarity_cols[i],
                "corner_text": str(i + 1),
            })
            nodes.append(s)

    elif prefab_key == "resource_bar":
        pid = _unique_id("res_bar", used)
        p = create_default_widget("panel", pid, x=round(center_x - 170, 1), y=56.0, w=340, h=48)
        p["name"] = "金木资源条"
        p["props"].update({"title": "资源条", "no_inputs": True, "bg_alpha": 0.86, "border_color": "#D9A844"})
        ig = create_default_widget("icon_slot", _unique_id("ic_gold", used), x=12, y=8, w=32, h=32, parent_id=pid)
        ig["action_mode"] = "none"
        ig["action"] = ""
        ig["props"].update({"path": "UI\\Feedback\\Resources\\ResourceGold.blp", "border_color": "#E5B93A"})
        tg = create_default_widget("text", _unique_id("txt_gold", used), x=52, y=12, w=110, h=24, parent_id=pid)
        tg["props"].update({"text": "{{gold}}", "color": "#FFE066", "font_size": 18, "wrap": False})
        il = create_default_widget("icon_slot", _unique_id("ic_lumber", used), x=176, y=8, w=32, h=32, parent_id=pid)
        il["action_mode"] = "none"
        il["action"] = ""
        il["props"].update({"path": "UI\\Feedback\\Resources\\ResourceLumber.blp", "border_color": "#44BB66"})
        tl = create_default_widget("text", _unique_id("txt_lumber", used), x=216, y=12, w=110, h=24, parent_id=pid)
        tl["props"].update({"text": "{{lumber}}", "color": "#77EE99", "font_size": 18, "wrap": False})
        nodes = [p, ig, tg, il, tl]
        sample_data = {"gold": 12500, "lumber": 380}

    elif prefab_key == "talent_card":
        pid = _unique_id("talent_card", used)
        p = create_default_widget("panel", pid, x=round(center_x - 130, 1), y=round(center_y - 160, 1), w=260, h=320)
        p["name"] = "天赋选择卡"
        p["props"].update({"title": "天赋卡", "bg_alpha": 0.92, "border_color": "#C88A2E"})
        ic = create_default_widget("icon_slot", _unique_id("t_icon", used), x=92, y=22, w=76, h=76, parent_id=pid)
        ic["action"] = "talent:pick:card"
        ic["props"].update({"path": "ReplaceableTextures\\CommandButtons\\BTNFireForTheCannon.blp", "border_color": "#FF9922"})
        t1 = create_default_widget("text", _unique_id("t_title", used), x=16, y=112, w=228, h=28, parent_id=pid)
        t1["props"].update({"text": "烈焰斩击 · 传说", "color": "#FFE066", "font_size": 19})
        t2 = create_default_widget("text", _unique_id("t_desc", used), x=16, y=148, w=228, h=96, parent_id=pid)
        t2["props"].update({"text": "普通攻击附加 35% 范围火焰溅射伤害，暴击时点燃目标 3 秒。", "color": "#DCE2EC", "font_size": 15})
        btn = create_default_widget("button", _unique_id("t_btn", used), x=22, y=260, w=216, h=40, parent_id=pid)
        btn["action"] = "talent:pick:card"
        btn["props"].update({"label": "选择此天赋", "color": "#8C4A1E"})
        nodes = [p, ic, t1, t2, btn]

    else:  # confirm_dialog
        pid = _unique_id("confirm_dlg", used)
        p = create_default_widget("panel", pid, x=round(center_x - 220, 1), y=round(center_y - 110, 1), w=440, h=220)
        p["name"] = "确认弹窗"
        p["props"].update({"title": "操作确认", "modal_dim": True, "bg_alpha": 0.95, "border_color": "#D9A844", "anim": "pop"})
        hdr = create_default_widget("header_banner", _unique_id("dlg_hdr", used), x=12, y=10, w=416, h=32, parent_id=pid)
        hdr["props"].update({"left": "操作确认", "right": "请确认", "accent": "#D9A844"})
        txt = create_default_widget("text", _unique_id("dlg_msg", used), x=20, y=62, w=400, h=76, parent_id=pid)
        txt["props"].update({"text": "确定要消耗 500 金币执行此操作吗？", "color": "#F2EAD9", "font_size": 17})
        ok_b = create_default_widget("button", _unique_id("dlg_ok", used), x=54, y=156, w=148, h=40, parent_id=pid)
        ok_b["action"] = "dialog:confirm"
        ok_b["props"].update({"label": "确认", "color": "#287A3E"})
        ca_b = create_default_widget("button", _unique_id("dlg_cancel", used), x=238, y=156, w=148, h=40, parent_id=pid)
        ca_b["action_mode"] = "close_self"
        ca_b["action"] = "ui:close"
        ca_b["props"].update({"label": "取消", "color": "#525B6B"})
        nodes = [p, hdr, txt, ok_b, ca_b]

    return nodes, sample_data


def extract_layout_bindings(doc: Dict[str, Any]) -> Dict[str, Any]:
    """扫描当前布局，提取所有用到的点击事件、数据键、显隐键与 {{变量}} 占位符。"""
    actions: List[Dict[str, str]] = []
    data_keys: List[str] = []
    visible_keys: List[str] = []
    seen_dk: set[str] = set()
    seen_vk: set[str] = set()

    def _add_dk(k: str) -> None:
        k = k.strip()
        if k and k not in seen_dk:
            seen_dk.add(k)
            data_keys.append(k)

    for w in doc.get("widgets", []):
        if not isinstance(w, dict):
            continue
        amode = str(w.get("action_mode") or ("callback" if w.get("action") else "none"))
        act = str(w.get("action") or "").strip()
        if amode != "none" and (act or amode == "close_self"):
            actions.append({
                "id": str(w.get("id") or ""),
                "mode": amode,
                "action": act or "ui:close",
                "payload": str(w.get("action_payload") or ""),
            })
        if w.get("bind_key"):
            _add_dk(str(w["bind_key"]))
        vk = str(w.get("visible_key") or "").strip()
        if vk and vk not in seen_vk:
            seen_vk.add(vk)
            visible_keys.append(vk)
        # 扫描所有字符串字段中的 {{var}}
        for txt in (w.get("tooltip"), w.get("action")):
            if isinstance(txt, str):
                for m in _TEMPLATE_RE.findall(txt):
                    _add_dk(m)
        for pv in (w.get("props") or {}).values():
            if isinstance(pv, str):
                for m in _TEMPLATE_RE.findall(pv):
                    _add_dk(m)

    return {"actions": actions, "data_keys": data_keys, "visible_keys": visible_keys}


# ── UI 主题一键换肤、自定义预制体库与 Python View 类代码生成 ───────────────

UI_THEMES: Dict[str, Dict[str, Any]] = {
    "reforged": {
        "label": "魔兽重制版 · 石雕青铜",
        "panel_bg": "#111318",
        "border": "#8E7848",
        "accent": "#D9A844",
        "button": "#2C3545",
        "text": "#F2EAD9",
        "separator": "#9E824888",
    },
    "dark_gold": {
        "label": "暗黑圣域 · 鎏金深黑",
        "panel_bg": "#0D0E12",
        "border": "#D9A844",
        "accent": "#F5C242",
        "button": "#6E4B1E",
        "text": "#FFF4DC",
        "separator": "#D9A84488",
    },
    "xianxia": {
        "label": "仙侠秘境 · 青玉玄墨",
        "panel_bg": "#0D1A1C",
        "border": "#38B2AC",
        "accent": "#4FD1C5",
        "button": "#1D5B5E",
        "text": "#E6FFFA",
        "separator": "#38B2AC88",
    },
    "cyber_blue": {
        "label": "星际科技 · 霓虹深蓝",
        "panel_bg": "#0B1221",
        "border": "#38BDF8",
        "accent": "#60A5FA",
        "button": "#1E3A6E",
        "text": "#E0F2FE",
        "separator": "#38BDF888",
    },
}


def apply_theme_to_doc(doc: Dict[str, Any], theme_key: str) -> Dict[str, Any]:
    """将指定主题配色一键应用到当前布局的所有面板与控件。"""
    t = UI_THEMES.get(theme_key)
    if not t:
        return doc
    doc["theme"] = theme_key
    for w in doc.get("widgets", []):
        if not isinstance(w, dict):
            continue
        props = w.setdefault("props", {})
        wt = w.get("type")
        if wt == "panel":
            props["bg_color"] = t["panel_bg"]
            props["border_color"] = t["border"]
            props["accent_color"] = t["accent"]
        elif wt == "header_banner":
            props["accent"] = t["accent"]
        elif wt == "button":
            props["color"] = t["button"]
            props["text_color"] = t["text"]
        elif wt == "text":
            props["color"] = t["text"]
        elif wt == "separator":
            props["color"] = t["separator"]
        elif wt in ("icon_slot", "model3d", "minimap"):
            props["border_color"] = t["border"]
    return doc


def load_user_prefabs(prefab_dir: Path) -> Dict[str, Dict[str, Any]]:
    """从 saver/ui_prefabs/*.prefab.json 加载用户保存的自定义预制体。"""
    out: Dict[str, Dict[str, Any]] = {}
    if not prefab_dir or not prefab_dir.is_dir():
        return out
    for p in sorted(prefab_dir.glob("*.prefab.json")):
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(obj, dict) and isinstance(obj.get("widgets"), list):
                key = p.name[:-12]
                out[key] = {
                    "key": key,
                    "label": str(obj.get("label") or key),
                    "widgets": obj["widgets"],
                    "preview_data": dict(obj.get("preview_data") or {}),
                    "path": str(p),
                }
        except Exception:
            continue
    return out


def save_user_prefab(
    prefab_dir: Path,
    label: str,
    widgets: List[Dict[str, Any]],
    preview_data: Optional[Dict[str, Any]] = None,
) -> Path:
    """将选中的一组控件保存为可跨项目复用的自定义预制体。"""
    prefab_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-zA-Z0-9_\u4e00-\u9fff\-]", "_", label.strip()) or "my_prefab"
    out_path = prefab_dir / f"{slug}.prefab.json"
    payload = {
        "label": label.strip() or slug,
        "widgets": copy.deepcopy(widgets),
        "preview_data": dict(preview_data or {}),
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out_path


def delete_user_prefab(prefab_dir: Path, key: str) -> bool:
    p = prefab_dir / f"{key}.prefab.json"
    if p.is_file():
        p.unlink()
        return True
    return False


def instantiate_user_prefab(
    prefab_data: Dict[str, Any],
    existing_ids: set[str],
    *,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """实例化用户自定义预制体，自动重映射所有控件 ID 与父面板引用避免冲突。"""
    used = set(existing_ids)
    raw_nodes = copy.deepcopy(prefab_data.get("widgets") or [])
    id_map: Dict[str, str] = {}
    for w in raw_nodes:
        old_id = str(w.get("id") or w.get("type") or "w")
        id_map[old_id] = _unique_id(old_id, used)
    for w in raw_nodes:
        old_id = str(w.get("id") or "")
        w["id"] = id_map.get(old_id, old_id)
        old_p = str(w.get("parent") or "")
        if old_p in id_map:
            w["parent"] = id_map[old_p]
        else:
            w["parent"] = ""
            w["x"] = round(float(w.get("x", 0)) + offset_x, 1)
            w["y"] = round(float(w.get("y", 0)) + offset_y, 1)
    return raw_nodes, dict(prefab_data.get("preview_data") or {})


def generate_python_view_code(doc: Dict[str, Any], *, already_normalized: bool = False) -> str:
    """根据 .ui.json 自动生成可直接放入 src/gameplay/ui/ 的完整 Python View 类代码。"""
    norm = doc if already_normalized else normalize_layout_doc(doc)
    lid = norm["id"]
    cls_name = "".join(part.capitalize() for part in re.split(r"[^a-zA-Z0-9]+", lid) if part) or "Custom"
    if not cls_name.endswith("View"):
        cls_name += "View"

    bindings = extract_layout_bindings(norm)
    pdata = norm.get("preview_data") or {}
    all_keys = list(dict.fromkeys(bindings["data_keys"] + bindings["visible_keys"]))

    cb_actions: List[str] = []
    for a in bindings["actions"]:
        if a["mode"] == "callback" and a["action"] not in cb_actions:
            cb_actions.append(a["action"])
    # 同时收集 button_row / tabs / grid 内部子动作
    for w in norm["widgets"]:
        pr = w.get("props") or {}
        for sub_list_k in ("buttons", "items", "cards"):
            for sub in pr.get(sub_list_k) or []:
                if isinstance(sub, dict) and sub.get("action") and sub["action"] not in cb_actions:
                    cb_actions.append(str(sub["action"]))

    lines: List[str] = [
        "# -*- coding: utf-8 -*-",
        f'"""自动生成的 ImGui 视图类：{norm["name"]}（对应 src/ui_layouts/{lid}.ui.json）"""',
        "from __future__ import annotations",
        "",
        "from typing import Any, Dict, Optional",
        "",
        "from ui import ImGuiLayoutView, load_ui_layout",
        "",
        "",
        f"class {cls_name}:",
        f'    LAYOUT_ID = "{lid}"',
        "",
        "    def __init__(self, *, visible: bool = False, initial_data: Optional[Dict[str, Any]] = None) -> None:",
        "        default_data: Dict[str, Any] = {",
    ]
    for k in all_keys[:16]:
        lines.append(f"            {repr(k)}: {repr(pdata.get(k, 0.0 if k.endswith('_ratio') else ''))},")
    lines.extend([
        "        }",
        "        if initial_data:",
        "            default_data.update(initial_data)",
        "        self._view: ImGuiLayoutView = load_ui_layout(self.LAYOUT_ID, data=default_data, visible=visible)",
    ])
    for idx, act in enumerate(cb_actions[:12]):
        mname = f"_on_act_{idx + 1}"
        lines.append(f'        self._view.on("{act}", self.{mname})')
    lines.extend([
        "",
        "    def show(self) -> None:",
        "        self._view.show()",
        "",
        "    def hide(self) -> None:",
        "        self._view.hide()",
        "",
        "    def set_data(self, **kwargs: Any) -> None:",
        "        self._view.set_data(**kwargs)",
        "",
        "    def destroy(self) -> None:",
        "        self._view.destroy()",
    ])
    for idx, act in enumerate(cb_actions[:12]):
        mname = f"_on_act_{idx + 1}"
        lines.extend([
            "",
            f"    def {mname}(self, ev: str) -> None:",
            f'        # TODO: 处理点击事件 "{act}"',
            '        print(f"[{self.LAYOUT_ID}] 触发事件:", ev)',
        ])
    return "\n".join(lines) + "\n"


def collect_layout_asset_paths(doc: Dict[str, Any]) -> List[str]:
    """扫描单个 .ui.json 中引用的所有项目本地素材相对路径（assets/...）。"""
    found: List[str] = []
    seen: set[str] = set()
    for w in doc.get("widgets", []):
        if not isinstance(w, dict):
            continue
        props = w.get("props") or {}
        for k in ("path", "bg_texture", "portrait_path", "fallback_icon"):
            raw = str(props.get(k) or "").strip().replace("\\", "/")
            if raw.lower().startswith("assets/") and raw not in seen:
                seen.add(raw)
                found.append(raw)
    return found


def generate_ui_bundle_manager_code(docs: List[Dict[str, Any]]) -> str:
    """生成整套 UI 的统一入口管理器代码（src/gameplay/ui/ui_bundle.py）。"""
    norm_docs = [normalize_layout_doc(d) for d in docs]
    lines: List[str] = [
        "# -*- coding: utf-8 -*-",
        '"""自动生成的整套界面统一入口管理器（由 PY作图小助手 整体导出生成）"""',
        "from __future__ import annotations",
        "",
        "from typing import Any, Dict, Optional",
        "",
        "from ui import ImGuiLayoutView, load_ui_layout",
        "",
        "",
        "class UIBundleManager:",
        '    """一键加载、显隐与更新本项目全部 .ui.json 布局。"""',
        "",
        "    LAYOUT_IDS = (",
    ]
    for d in norm_docs:
        lines.append(f'        "{d["id"]}",  # {d["name"]}')
    lines.extend([
        "    )",
        "",
        "    def __init__(self, *, auto_show: tuple[str, ...] = ()) -> None:",
        "        self._views: Dict[str, ImGuiLayoutView] = {}",
        "        for lid in self.LAYOUT_IDS:",
        "            self._views[lid] = load_ui_layout(lid, visible=(lid in auto_show))",
        "",
        "    def get(self, layout_id: str) -> Optional[ImGuiLayoutView]:",
        "        return self._views.get(layout_id)",
        "",
        "    def show(self, layout_id: str, **data: Any) -> Optional[ImGuiLayoutView]:",
        "        v = self._views.get(layout_id)",
        "        if v is not None:",
        "            if data:",
        "                v.set_data(**data)",
        "            v.show()",
        "        return v",
        "",
        "    def hide(self, layout_id: str) -> None:",
        "        v = self._views.get(layout_id)",
        "        if v is not None:",
        "            v.hide()",
        "",
        "    def set_data(self, layout_id: str, **data: Any) -> None:",
        "        v = self._views.get(layout_id)",
        "        if v is not None:",
        "            v.set_data(**data)",
        "",
        "    def destroy_all(self) -> None:",
        "        for v in self._views.values():",
        "            v.destroy()",
        "        self._views.clear()",
    ])
    return "\n".join(lines) + "\n"


def export_all_views_to_project(project_root: Path) -> Dict[str, Any]:
    """将项目内所有 src/ui_layouts/*.ui.json 一键批量生成完整 *_view.py 与总控 ui_bundle.py。"""
    layouts_dir = Path(project_root) / "src" / "ui_layouts"
    out_dir = Path(project_root) / "src" / "gameplay" / "ui"
    out_dir.mkdir(parents=True, exist_ok=True)
    docs: List[Dict[str, Any]] = []
    written_files: List[str] = []
    if layouts_dir.is_dir():
        for f in sorted(layouts_dir.glob("*.ui.json")):
            doc = load_layout_file(f)
            docs.append(doc)
            vp = out_dir / f"{doc['id']}_view.py"
            vp.write_text(generate_python_view_code(doc, already_normalized=True), encoding="utf-8")
            written_files.append(f"src/gameplay/ui/{vp.name}")
    bundle_p = out_dir / "ui_bundle.py"
    bundle_p.write_text(generate_ui_bundle_manager_code(docs), encoding="utf-8")
    written_files.append("src/gameplay/ui/ui_bundle.py")
    return {"layout_count": len(docs), "files": written_files}


def export_ui_bundle_zip(
    project_root: Path,
    out_zip: Path,
    *,
    include_views: bool = True,
) -> Dict[str, Any]:
    """将项目整套 UI（全部 .ui.json + 引用到的本地 assets/ 素材 + 自动生成的视图类与 ui_bundle.py）打包导出为 .w3ui.zip。"""
    import zipfile

    proj = Path(project_root).resolve()
    layouts_dir = proj / "src" / "ui_layouts"
    docs: List[Dict[str, Any]] = []
    asset_rels: List[str] = []
    seen_assets: set[str] = set()

    out_zip = Path(out_zip)
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    layout_files = sorted(layouts_dir.glob("*.ui.json")) if layouts_dir.is_dir() else []
    view_count = 0
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for lf in layout_files:
            doc = load_layout_file(lf)
            docs.append(doc)
            zf.writestr(f"src/ui_layouts/{lf.name}", json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
            for rel in collect_layout_asset_paths(doc):
                if rel not in seen_assets:
                    seen_assets.add(rel)
                    cand = proj / rel
                    if cand.is_file():
                        zf.write(cand, arcname=rel)
                        asset_rels.append(rel)
            if include_views:
                zf.writestr(
                    f"src/gameplay/ui/{doc['id']}_view.py",
                    generate_python_view_code(doc, already_normalized=True),
                )
                view_count += 1
        if include_views:
            zf.writestr("src/gameplay/ui/ui_bundle.py", generate_ui_bundle_manager_code(docs))
            view_count += 1
        manifest = {
            "format": "war3py_ui_bundle",
            "schema_version": SCHEMA_VERSION,
            "layouts": [{"id": d["id"], "name": d["name"]} for d in docs],
            "assets": asset_rels,
            "include_views": bool(include_views),
        }
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    return {
        "zip_path": str(out_zip),
        "layout_count": len(docs),
        "asset_count": len(asset_rels),
        "view_count": view_count,
    }


def import_ui_bundle_zip(
    project_root: Path,
    zip_path: Path,
    *,
    import_views: bool = True,
) -> Dict[str, Any]:
    """将 .w3ui.zip 整套 UI 包安全解包导入到当前项目（含路径穿越防护）。"""
    import zipfile

    proj = Path(project_root).resolve()
    layout_count = 0
    asset_count = 0
    view_count = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = info.filename.replace("\\", "/").lstrip("/")
            if ".." in Path(rel).parts or rel == "manifest.json":
                continue
            allowed = False
            if rel.startswith("src/ui_layouts/") and rel.endswith(".ui.json"):
                allowed = True
                layout_count += 1
            elif rel.startswith("assets/"):
                allowed = True
                asset_count += 1
            elif import_views and rel.startswith("src/gameplay/ui/") and rel.endswith(".py"):
                allowed = True
                view_count += 1
            if not allowed:
                continue
            dst = (proj / rel).resolve()
            try:
                dst.relative_to(proj)
            except ValueError:
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(info.filename))
    return {"layout_count": layout_count, "asset_count": asset_count, "view_count": view_count}


def load_layout_file(path: Path) -> Dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    stem = path.name[:-8] if path.name.endswith(".ui.json") else path.stem
    return normalize_layout_doc(raw, default_id=stem)


def save_layout_file(path: Path, doc: Dict[str, Any]) -> Dict[str, Any]:
    stem = path.name[:-8] if path.name.endswith(".ui.json") else path.stem
    norm = normalize_layout_doc(doc, default_id=stem)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(norm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return norm
