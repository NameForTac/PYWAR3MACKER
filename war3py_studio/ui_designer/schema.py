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
        "desc": "暗黑金边或九宫格贴图背景窗口，支持嵌套子容器与任意子控件",
    },
    "clip_box": {
        "label": "裁切滚动框",
        "icon": "⬚",
        "default_size": (380, 220),
        "desc": "带滚动条与边界裁切的子容器，可嵌套于面板或顶层画布",
    },
    "header_banner": {
        "label": "标题横幅",
        "icon": "▬",
        "default_size": (380, 34),
        "desc": "带左/右标题、图标、横幅贴图与主题色条的横幅",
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
        "desc": "可点击按钮，支持九宫格皮肤贴图、图标与悬停提示",
    },
    "checkbox": {
        "label": "复选框",
        "icon": "☑",
        "default_size": (180, 28),
        "desc": "原生开关复选框，勾选/取消触发 action:1 / action:0",
    },
    "slider": {
        "label": "数值滑块",
        "icon": "━",
        "default_size": (260, 28),
        "desc": "原生拖动数值滑块，支持最小/最大值与格式化显示",
    },
    "combo": {
        "label": "Combo",
        "icon": "C",
        "default_size": (260, 30),
        "desc": "Dropdown selection control",
    },
    "input_text": {
        "label": "文本输入框",
        "icon": "⌨",
        "default_size": (240, 32),
        "desc": "原生单行输入框，支持占位提示与最大长度限制",
    },
    "progress": {
        "label": "进度/血条",
        "icon": "▰",
        "default_size": (340, 24),
        "desc": "血条/蓝条/经验条，支持底框/填充贴图、残影色与覆盖文字",
    },
    "icon_slot": {
        "label": "图标槽位",
        "icon": "◈",
        "default_size": (64, 64),
        "desc": "BLP/PNG 图标按钮，支持底槽+外框双层贴图、品质边框与角标",
    },
    "image": {
        "label": "图片贴图",
        "icon": "🖼",
        "default_size": (240, 160),
        "desc": "无边框纯展示图片/立绘/九宫格装饰框，支持透明度与鼠标穿透",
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
        "desc": "原生多按钮等宽横排，支持统一或单按钮皮肤贴图与图标",
    },
    "tabs": {
        "label": "分页签栏",
        "icon": "🗂",
        "default_size": (460, 32),
        "desc": "多分类页签切换条，支持常驻/激活双态贴图与图标",
    },
    "grid": {
        "label": "多列卡片网格",
        "icon": "▦",
        "default_size": (560, 260),
        "desc": "多列英雄/商品/天赋卡片网格，支持卡底/横幅/图标/按钮贴图",
    },
    "minimap": {
        "label": "小地图视口",
        "icon": "🗺",
        "default_size": (220, 220),
        "desc": "魔兽雷达小地图视口，支持左键定位与右键信号",
    },
}

CONTAINER_TYPES: Tuple[str, ...] = ("panel", "clip_box")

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
    # 同时扫描蓝图源文件 src/blueprints/*.bp.json 中的 UI 事件节点（未编译也能即时发现）
    try:
        bp_dir = src_dir / "blueprints"
        if bp_dir.is_dir():
            for bp in sorted(bp_dir.glob("*.bp.json")):
                try:
                    bdoc = json.loads(bp.read_text(encoding="utf-8"))
                except Exception:
                    continue
                for n in (bdoc.get("nodes") or []) if isinstance(bdoc, dict) else []:
                    if not isinstance(n, dict):
                        continue
                    nt = str(n.get("type") or "")
                    vals = n.get("values") if isinstance(n.get("values"), dict) else {}
                    if nt == "event_ui_sync_click":
                        ev = str(vals.get("sync_key") or "").strip()
                        if ev and ev not in found:
                            found[ev] = "sync"
                    elif nt == "event_ui_action":
                        ev = str(vals.get("action") or "").strip()
                        if ev and ev not in found:
                            found[ev] = "callback"
                    if len(found) >= 60:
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


def parse_slice_insets(
    bg_slice: Any,
    bg_slice_px: Any,
    src_w: float,
    src_h: float,
) -> Tuple[float, float, float, float]:
    """解析 bg_slice_px（源图像素）或 bg_slice（0~0.5 归一化比例，或 >1 时兼容像素），返回 (left, top, right, bottom) 源图像素切边。"""
    if src_w <= 0 or src_h <= 0:
        return (0.0, 0.0, 0.0, 0.0)

    def _to_4(val: Any) -> Optional[Tuple[float, float, float, float]]:
        if val is None or val == "" or val is False:
            return None
        if isinstance(val, (int, float)):
            v = max(0.0, float(val))
            return (v, v, v, v) if v > 0 else None
        if isinstance(val, str):
            parts = [p.strip() for p in val.replace("，", ",").split(",") if p.strip()]
            try:
                nums = [max(0.0, float(p)) for p in parts]
            except ValueError:
                return None
            val = nums
        if isinstance(val, (list, tuple)):
            try:
                nums = [max(0.0, float(x)) for x in val]
            except (TypeError, ValueError):
                return None
            if len(nums) == 1 and nums[0] > 0:
                return (nums[0], nums[0], nums[0], nums[0])
            if len(nums) == 2 and any(x > 0 for x in nums):
                return (nums[0], nums[1], nums[0], nums[1])
            if len(nums) >= 4 and any(x > 0 for x in nums[:4]):
                return (nums[0], nums[1], nums[2], nums[3])
        return None

    px = _to_4(bg_slice_px)
    if px is not None:
        sl, st, sr, sb = px
    else:
        rel = _to_4(bg_slice)
        if rel is None:
            return (0.0, 0.0, 0.0, 0.0)
        if max(rel) <= 0.5:
            sl, st, sr, sb = rel[0] * src_w, rel[1] * src_h, rel[2] * src_w, rel[3] * src_h
        else:
            sl, st, sr, sb = rel

    # 防止切边之和超过源图尺寸导致倒置
    if sl + sr > src_w - 1.0 and (sl + sr) > 0:
        k = (src_w - 1.0) / (sl + sr)
        sl *= k
        sr *= k
    if st + sb > src_h - 1.0 and (st + sb) > 0:
        k = (src_h - 1.0) / (st + sb)
        st *= k
        sb *= k
    return (max(0.0, sl), max(0.0, st), max(0.0, sr), max(0.0, sb))


def _norm_slice_field(val: Any) -> List[float]:
    if val is None or val == "" or val is False:
        return []
    if isinstance(val, (int, float)):
        v = max(0.0, float(val))
        return [v, v, v, v] if v > 0 else []
    if isinstance(val, str):
        parts = [p.strip() for p in val.replace("，", ",").split(",") if p.strip()]
        try:
            val = [max(0.0, float(p)) for p in parts]
        except ValueError:
            return []
    if isinstance(val, (list, tuple)):
        try:
            nums = [max(0.0, float(x)) for x in val]
        except (TypeError, ValueError):
            return []
        if len(nums) == 1 and nums[0] > 0:
            return [nums[0], nums[0], nums[0], nums[0]]
        if len(nums) == 2 and any(x > 0 for x in nums):
            return [nums[0], nums[1], nums[0], nums[1]]
        if len(nums) >= 4 and any(x > 0 for x in nums[:4]):
            return [nums[0], nums[1], nums[2], nums[3]]
    return []


def compute_all_abs_rects(
    widgets: List[Dict[str, Any]],
    canvas_w: float = CANVAS_W,
    canvas_h: float = CANVAS_H,
) -> Dict[str, Tuple[float, float, float, float]]:
    """递归计算所有控件（支持任意类型控件多层父子嵌套）在画布上的绝对矩形 (x, y, w, h)。"""
    by_id: Dict[str, Dict[str, Any]] = {str(w.get("id") or ""): w for w in widgets if isinstance(w, dict) and w.get("id")}
    resolved: Dict[str, Tuple[float, float, float, float]] = {}

    def _get(wid: str, visiting: set[str]) -> Tuple[float, float, float, float]:
        if wid in resolved:
            return resolved[wid]
        node = by_id[wid]
        pid = str(node.get("parent") or "")
        if pid and pid in by_id and pid != wid and pid not in visiting:
            visiting.add(wid)
            px, py, pw, ph = _get(pid, visiting)
            visiting.discard(wid)
            cx, cy, cw_n, ch_n = resolve_abs_rect(
                float(node.get("x", 0.0)), float(node.get("y", 0.0)),
                float(node.get("w", 100.0)), float(node.get("h", 28.0)),
                str(node.get("anchor") or "top_left"), pw, ph,
            )
            rect = (round(px + cx, 1), round(py + cy, 1), cw_n, ch_n)
        else:
            rect = resolve_abs_rect(
                float(node.get("x", 0.0)), float(node.get("y", 0.0)),
                float(node.get("w", 100.0)), float(node.get("h", 28.0)),
                str(node.get("anchor") or "top_left"), canvas_w, canvas_h,
            )
        resolved[wid] = rect
        return rect

    for wid in by_id:
        _get(wid, set())
    return resolved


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
        "action_mode": "callback" if wtype in ("button", "icon_slot", "model3d", "checkbox", "slider", "combo", "input_text") else "none",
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
            "bg_uv": [],
            "bg_slice": [],
            "bg_slice_px": [0, 0, 0, 0],
            "anim": "",
            "layout_mode": "free",
        }
    elif wtype == "clip_box":
        node["props"] = {
            "scroll": True,
            "border": True,
            "bg_alpha": 0.72,
            "bg_color": "#0E1117",
            "border_color": "#64748B",
            "border_size": 1.0,
            "padding": [6, 6],
            "bg_texture": "",
            "bg_uv": [],
            "bg_slice": [],
            "bg_slice_px": [0, 0, 0, 0],
            "layout_mode": "free",
        }
    elif wtype == "header_banner":
        node["props"] = {
            "left": "面板标题",
            "right": "副标题 / 状态",
            "accent": "#D9A844",
            "bg_left": "#2B2112EE",
            "bg_right": "#151520DD",
            "bg_texture": "",
            "banner": "",
            "icon": "",
            "bg_uv": [],
            "bg_slice": [],
            "bg_slice_px": [0, 0, 0, 0],
        }
    elif wtype == "text":
        node["props"] = {
            "text": "示例文本",
            "color": "#F2EAD9",
            "font_size": 17,
            "wrap": True,
            "align": "left",
            "valign": "top",
        }
    elif wtype == "button":
        node["action"] = f"ui:{widget_id}"
        node["props"] = {
            "label": "点击按钮",
            "color": "#38527A",
            "text_color": "#FFF6E0",
            "border_color": "",
            "bg_texture": "",
            "icon": "",
            "bg_uv": [],
            "bg_slice": [],
            "bg_slice_px": [0, 0, 0, 0],
            "disabled": False,
        }
    elif wtype == "checkbox":
        node["action"] = f"ui:{widget_id}"
        node["props"] = {
            "label": "启用选项",
            "checked": True,
            "color": "#D9A844",
            "text_color": "#F2EAD9",
            "disabled": False,
        }
    elif wtype == "slider":
        node["action"] = f"ui:{widget_id}"
        node["props"] = {
            "label": "数值滑块",
            "value": 0.5,
            "min": 0.0,
            "max": 1.0,
            "format": "%.2f",
            "color": "#D9A844",
            "text_color": "#F2EAD9",
            "disabled": False,
        }
    elif wtype == "combo":
        node["action"] = f"ui:{widget_id}"
        node["props"] = {
            "label": "Select option",
            "value": 0,
            "items": ["Option 1", "Option 2", "Option 3"],
            "color": "#D9A844",
            "text_color": "#F2EAD2",
            "disabled": False,
        }
    elif wtype == "input_text":
        node["action"] = f"ui:{widget_id}"
        node["props"] = {
            "label": "",
            "value": "",
            "hint": "请输入内容...",
            "max_len": 128,
            "bg_color": "#141821",
            "border_color": "#64748B",
            "text_color": "#F2EAD9",
            "disabled": False,
        }
    elif wtype == "progress":
        node["props"] = {
            "value": 0.75,
            "overlay": "750 / 1000 (75%)",
            "color": "#28AA55",
            "trail_color": "#FFFFFFCC",
            "border_color": "",
            "bg_texture": "",
            "fill_texture": "",
            "bg_slice": [],
            "bg_slice_px": [0, 0, 0, 0],
        }
    elif wtype == "icon_slot":
        node["action"] = f"ui:{widget_id}"
        node["props"] = {
            "path": "ReplaceableTextures\\CommandButtons\\BTNSelectHeroOn.blp",
            "bg_texture": "",
            "frame_texture": "",
            "bg_slice": [],
            "bg_slice_px": [0, 0, 0, 0],
            "border_color": "#D9A844",
            "glow_border": "",
            "corner_text": "",
            "hotkey": "",
            "charges": "",
            "circle_mask": False,
        }
    elif wtype == "image":
        node["action_mode"] = "none"
        node["action"] = ""
        node["props"] = {
            "path": "ReplaceableTextures\\CommandButtons\\BTNSelectHeroOn.blp",
            "alpha": 1.0,
            "border_color": "",
            "bg_uv": [],
            "bg_slice": [],
            "bg_slice_px": [0, 0, 0, 0],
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
            "left_font_size": 15,
            "right": "第 1 / 15 波",
            "right_color": "#E6ECF5",
            "right_font_size": 15,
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
            "bg_texture": "",
            "bg_slice": [],
            "bg_slice_px": [0, 0, 0, 0],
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
            "bg_texture": "",
            "active_bg_texture": "",
            "bg_slice": [],
            "bg_slice_px": [0, 0, 0, 0],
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
            "card_bg_texture": "",
            "card_bg_slice": [],
            "card_bg_slice_px": [0, 0, 0, 0],
            "btn_bg_texture": "",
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

    # 校验 parent 引用必须指向已存在的控件且无环（支持任意类型控件自由组合父子级）
    valid_ids = {w["id"] for w in out_widgets}
    parent_map = {w["id"]: w["parent"] for w in out_widgets}
    for w in out_widgets:
        pid = w["parent"]
        if not pid:
            continue
        if pid not in valid_ids or pid == w["id"]:
            w["parent"] = ""
            parent_map[w["id"]] = ""
            continue
        # 环检测
        cur = pid
        seen_chain = {w["id"]}
        while cur:
            if cur in seen_chain:
                w["parent"] = ""
                parent_map[w["id"]] = ""
                break
            seen_chain.add(cur)
            cur = parent_map.get(cur, "")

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
    norm_p = p.replace("\\", "/")
    low = norm_p.lower()
    if low.startswith(("replaceabletextures/", "ui/", "textures/")):
        for base in (project_root / "assets", project_root / "src" / "assets"):
            cand = base / norm_p
            if cand.is_file():
                return str(cand)
        return p
    cand_abs = Path(p)
    if cand_abs.is_absolute():
        return str(cand_abs)
    for base in (project_root, project_root / "assets", project_root / "src", project_root / "src" / "assets"):
        cand = base / norm_p
        if cand.is_file():
            return str(cand)
    return p


def _attach_slice_and_uv(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
    uv = src.get("bg_uv")
    if isinstance(uv, (list, tuple)) and len(uv) == 4:
        dst["bg_uv"] = [float(v) for v in uv]
    s_rel = _norm_slice_field(src.get("bg_slice"))
    if s_rel:
        dst["bg_slice"] = s_rel
    s_px = _norm_slice_field(src.get("bg_slice_px"))
    if s_px:
        dst["bg_slice_px"] = s_px


def _estimate_text_size(txt: str, font_size: float, max_w: float, wrap: bool) -> Tuple[float, float]:
    """估算 ImGui 文本实际占用像素宽高（区分中日韩全角与 ASCII 半角），供对齐折算使用。"""
    fs = max(8.0, float(font_size or 17.0))
    line_h = fs * 1.25
    raw_lines = str(txt or "").rstrip("\r\n").split("\n") or [""]
    avail_w = max(fs, float(max_w) - 4.0) if (wrap and max_w > 8.0) else 1e9
    total_lines = 0
    widest = 0.0
    for ln in raw_lines:
        cur_w = 0.0
        for ch in ln:
            cw_ch = fs * 0.96 if ord(ch) > 127 else (fs * 0.35 if ch == " " else fs * 0.54)
            if wrap and cur_w > 0.0 and (cur_w + cw_ch) > avail_w:
                widest = max(widest, cur_w)
                total_lines += 1
                cur_w = cw_ch
            else:
                cur_w += cw_ch
        widest = max(widest, cur_w)
        total_lines += 1
    est_w = min(float(max_w), widest) if max_w > 0.0 else widest
    est_h = max(1, total_lines) * line_h
    return (round(est_w, 1), round(est_h, 1))


def _compile_leaf_widget(
    node: Dict[str, Any],
    data: Dict[str, Any],
    *,
    project_root: Optional[Path] = None,
    same_line: bool = False,
    pos: Optional[Tuple[float, float]] = None,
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
    if pos is not None:
        out["pos"] = [round(float(pos[0]), 1), round(float(pos[1]), 1)]
    elif same_line:
        out["same_line"] = True

    if wtype == "text":
        txt = str(data[bind_key]) if (bind_key and bind_key in data) else _render_template_str(str(props.get("text", "")), data)
        align = str(props.get("align") or "left").lower()
        if align not in ("left", "center", "right"):
            align = "left"
        valign = str(props.get("valign") or "top").lower()
        if valign not in ("top", "center", "bottom"):
            valign = "top"
        wrap_on = bool(props.get("wrap", True))
        fsize = float(props.get("font_size", 17) or 17)
        out["text"] = txt
        out["color"] = str(props.get("color") or "#F2EAD9")
        out["wrap"] = wrap_on
        out["align"] = align
        out["valign"] = valign
        out["w"] = w
        out["h"] = h
        if props.get("font_size"):
            fscale = round(max(0.4, min(6.0, fsize / 17.0)), 2)
            if abs(fscale - 1.0) > 0.01:
                out["font_scale"] = fscale
        # 兼容当前 war3_imgui.dll：在自由定位模式下按文本度量自动折算对齐偏移，让居中/右对齐/垂直居中局内直出一致
        if pos is not None and (align != "left" or valign != "top"):
            est_tw, est_th = _estimate_text_size(txt, fsize, w, wrap_on)
            dx = max(0.0, (w - est_tw) * 0.5) if align == "center" else (max(0.0, w - est_tw) if align == "right" else 0.0)
            dy = max(0.0, (h - est_th) * 0.5) if valign == "center" else (max(0.0, h - est_th) if valign == "bottom" else 0.0)
            out["pos"] = [round(float(pos[0]) + dx, 1), round(float(pos[1]) + dy, 1)]
            if dx > 0.0 and wrap_on:
                out["w"] = max(16.0, round(w - dx + 2.0, 1))
    elif wtype == "button":
        lbl = str(data[bind_key]) if (bind_key and bind_key in data) else _render_template_str(str(props.get("label", "按钮")), data)
        out["label"] = lbl
        out["action"] = action or f"ui:{wid}"
        out["w"] = w
        out["h"] = h
        if props.get("color"):
            out["color"] = str(props["color"])
        if props.get("text_color"):
            out["text_color"] = str(props["text_color"])
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if props.get("bg_texture"):
            out["bg_texture"] = _resolve_asset_path(str(props["bg_texture"]), project_root)
            _attach_slice_and_uv(out, props)
        if props.get("icon"):
            out["icon"] = _resolve_asset_path(str(props["icon"]), project_root)
        if props.get("disabled"):
            out["disabled"] = True
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "checkbox":
        chk_val = bool(data[bind_key]) if (bind_key and bind_key in data) else bool(props.get("checked", True))
        out["label"] = _render_template_str(str(props.get("label", "启用选项")), data)
        out["checked"] = chk_val
        out["action"] = action or f"ui:{wid}"
        if props.get("color"):
            out["color"] = str(props["color"])
        if props.get("text_color"):
            out["text_color"] = str(props["text_color"])
        if props.get("disabled"):
            out["disabled"] = True
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "slider":
        s_min = float(props.get("min", 0.0) or 0.0)
        s_max = float(props.get("max", 1.0) if props.get("max") is not None else 1.0)
        if s_max <= s_min:
            s_max = s_min + 1.0
        raw_v = data[bind_key] if (bind_key and bind_key in data) else props.get("value", s_min)
        try:
            s_val = float(raw_v)
        except (TypeError, ValueError):
            s_val = s_min
        out["label"] = _render_template_str(str(props.get("label", "")), data)
        out["value"] = max(s_min, min(s_max, s_val))
        out["min"] = s_min
        out["max"] = s_max
        out["format"] = str(props.get("format") or "%.2f")
        out["w"] = w
        out["action"] = action or f"ui:{wid}"
        if props.get("color"):
            out["color"] = str(props["color"])
        if props.get("disabled"):
            out["disabled"] = True
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "combo":
        raw_items = props.get("items") or props.get("options") or []
        items = [str(item) for item in raw_items if item is not None]
        if not items:
            items = ["Select option"]
        raw_value = data[bind_key] if (bind_key and bind_key in data) else props.get("value", 0)
        try:
            value = int(raw_value)
        except (TypeError, ValueError):
            value = 0
        value = max(0, min(len(items) - 1, value))
        out["label"] = _render_template_str(str(props.get("label", "")), data)
        out["items"] = items
        out["value"] = value
        out["action"] = action or f"ui:{wid}"
        out["w"] = w
        if props.get("color"):
            out["color"] = str(props["color"])
        if props.get("text_color"):
            out["text_color"] = str(props["text_color"])
        if props.get("disabled"):
            out["disabled"] = True
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "input_text":
        val_txt = str(data[bind_key]) if (bind_key and bind_key in data) else _render_template_str(str(props.get("value", "")), data)
        out["label"] = _render_template_str(str(props.get("label", "")), data)
        out["value"] = val_txt
        out["hint"] = _render_template_str(str(props.get("hint", "")), data)
        out["max_len"] = max(8, int(props.get("max_len", 128) or 128))
        out["w"] = w
        out["action"] = action or f"ui:{wid}"
        if props.get("disabled"):
            out["disabled"] = True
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
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if props.get("bg_texture"):
            out["bg_texture"] = _resolve_asset_path(str(props["bg_texture"]), project_root)
            _attach_slice_and_uv(out, props)
        if props.get("fill_texture"):
            out["fill_texture"] = _resolve_asset_path(str(props["fill_texture"]), project_root)
        out["w"] = w
        out["h"] = h
    elif wtype == "icon_slot":
        raw_icon = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", ""))
        out["path"] = _resolve_asset_path(raw_icon, project_root)
        out["w"] = w
        out["h"] = h
        if action:
            out["action"] = action
        if props.get("bg_texture"):
            out["bg_texture"] = _resolve_asset_path(str(props["bg_texture"]), project_root)
            _attach_slice_and_uv(out, props)
        if props.get("frame_texture"):
            out["frame_texture"] = _resolve_asset_path(str(props["frame_texture"]), project_root)
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if props.get("glow_border"):
            out["glow_border"] = str(props["glow_border"])
        if props.get("corner_text"):
            out["corner_text"] = _render_template_str(str(props["corner_text"]), data)
        if props.get("hotkey"):
            out["hotkey"] = _render_template_str(str(props["hotkey"]), data)
        if props.get("charges"):
            out["charges"] = _render_template_str(str(props["charges"]), data)
        if props.get("circle_mask"):
            out["circle_mask"] = True
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "image":
        raw_img = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", ""))
        out["type"] = "image"
        out["path"] = _resolve_asset_path(raw_img, project_root)
        out["w"] = w
        out["h"] = h
        out["alpha"] = max(0.0, min(1.0, float(props.get("alpha", 1.0))))
        if props.get("border_color") and str(props["border_color"]).strip().upper() != "#00000000":
            out["border_color"] = str(props["border_color"])
        _attach_slice_and_uv(out, props)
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
        out["w"] = w
        out["h"] = h
        lfs = float(props.get("left_font_size", 15) or 15)
        rfs = float(props.get("right_font_size", 15) or 15)
        lscale = round(max(0.4, min(6.0, lfs / 17.0)), 2)
        rscale = round(max(0.4, min(6.0, rfs / 17.0)), 2)
        out["left_font_size"] = int(round(lfs))
        out["right_font_size"] = int(round(rfs))
        out["left_font_scale"] = lscale
        out["right_font_scale"] = rscale
        if abs(lscale - rscale) <= 0.01 and abs(lscale - 1.0) > 0.01:
            out["font_scale"] = lscale
    elif wtype == "header_banner":
        out["left"] = _render_template_str(str(props.get("left", "")), data)
        out["right"] = _render_template_str(str(props.get("right", "")), data)
        out["accent"] = str(props.get("accent") or "#D9A844")
        if props.get("bg_left"):
            out["bg_left"] = str(props["bg_left"])
        if props.get("bg_right"):
            out["bg_right"] = str(props["bg_right"])
        banner_tex = str(props.get("bg_texture") or props.get("banner") or "").strip()
        if banner_tex:
            out["bg_texture"] = _resolve_asset_path(banner_tex, project_root)
            _attach_slice_and_uv(out, props)
        if props.get("icon"):
            out["icon"] = _resolve_asset_path(str(props["icon"]), project_root)
        out["w"] = w
        out["h"] = h
    elif wtype == "separator":
        if props.get("color"):
            out["color"] = str(props["color"])
        out["w"] = w
    elif wtype == "sparkline":
        vals = props.get("values") or [0.0, 0.0]
        if bind_key and isinstance(data.get(bind_key), (list, tuple)):
            vals = [float(v) for v in data[bind_key]]
        out["values"] = [float(v) for v in vals] if vals else [0.0, 0.0]
        out["color"] = str(props.get("color") or "#66EE99")
        out["overlay"] = _render_template_str(str(props.get("overlay", "")), data)
        out["w"] = w
        out["h"] = h
    elif wtype == "button_row":
        raw_btns = data[bind_key] if (bind_key and isinstance(data.get(bind_key), list)) else (props.get("buttons") or [])
        default_bg = str(props.get("bg_texture") or "").strip()
        compiled_btns = []
        for idx, b in enumerate(raw_btns):
            if not isinstance(b, dict):
                continue
            cb: Dict[str, Any] = {
                "id": str(b.get("id") or f"{wid}_b{idx}"),
                "label": _render_template_str(str(b.get("label") or f"按钮{idx + 1}"), data),
                "action": _render_template_str(str(b.get("action") or f"{wid}:b{idx}"), data),
            }
            if b.get("color"):
                cb["color"] = str(b["color"])
            if b.get("text_color"):
                cb["text_color"] = str(b["text_color"])
            b_tex = str(b.get("bg_texture") or default_bg).strip()
            if b_tex:
                cb["bg_texture"] = _resolve_asset_path(b_tex, project_root)
                _attach_slice_and_uv(cb, b if b.get("bg_texture") else props)
            if b.get("icon"):
                cb["icon"] = _resolve_asset_path(str(b["icon"]), project_root)
            if b.get("tooltip"):
                cb["tooltip"] = _render_template_str(str(b["tooltip"]), data)
            compiled_btns.append(cb)
        out["w"] = w
        out["h"] = h
        out["buttons"] = compiled_btns
    elif wtype == "tabs":
        raw_items = props.get("items") or []
        active_idx = int(data[bind_key]) if (bind_key and bind_key in data and isinstance(data[bind_key], int)) else int(props.get("active_index", 0) or 0)
        def_bg = str(props.get("bg_texture") or "").strip()
        def_act_bg = str(props.get("active_bg_texture") or "").strip()
        compiled_tabs = []
        for idx, it in enumerate(raw_items):
            if not isinstance(it, dict):
                continue
            is_act = idx == active_idx
            ct: Dict[str, Any] = {
                "id": str(it.get("id") or f"{wid}_t{idx}"),
                "label": _render_template_str(str(it.get("label") or f"页签{idx + 1}"), data),
                "active": is_act,
                "action": _render_template_str(str(it.get("action") or f"{wid}:tab:{idx}"), data),
                "w": float(it.get("w", 110) or 110),
            }
            t_tex = str((it.get("active_bg_texture") or def_act_bg) if is_act else (it.get("bg_texture") or def_bg)).strip()
            if not t_tex:
                t_tex = str(it.get("bg_texture") or def_bg).strip()
            if t_tex:
                ct["bg_texture"] = _resolve_asset_path(t_tex, project_root)
                _attach_slice_and_uv(ct, it if (it.get("bg_texture") or it.get("active_bg_texture")) else props)
            if it.get("icon"):
                ct["icon"] = _resolve_asset_path(str(it["icon"]), project_root)
            compiled_tabs.append(ct)
        out["w"] = w
        out["h"] = h
        out["items"] = compiled_tabs
    elif wtype == "grid":
        raw_cards = data[bind_key] if (bind_key and isinstance(data.get(bind_key), list)) else (props.get("cards") or [])
        card_h = float(props.get("card_h", 116) or 116)
        def_cbg = str(props.get("card_bg_texture") or "").strip()
        def_bbg = str(props.get("btn_bg_texture") or "").strip()
        compiled_cards = []
        for idx, c in enumerate(raw_cards):
            if not isinstance(c, dict):
                continue
            cc: Dict[str, Any] = {
                "id": str(c.get("id") or f"{wid}_c{idx}"),
                "title": _render_template_str(str(c.get("title") or ""), data),
                "subtitle": _render_template_str(str(c.get("subtitle") or ""), data),
                "desc": _render_template_str(str(c.get("desc") or ""), data),
                "btn_label": _render_template_str(str(c.get("btn_label") or "选择"), data),
                "action": _render_template_str(str(c.get("action") or f"{wid}:pick:{idx}"), data),
                "accent_color": str(c.get("accent_color") or "#D9A844"),
                "h": float(c.get("h", card_h) or card_h),
            }
            c_tex = str(c.get("bg_texture") or def_cbg).strip()
            if c_tex:
                cc["bg_texture"] = _resolve_asset_path(c_tex, project_root)
                _attach_slice_and_uv(
                    cc,
                    c if c.get("bg_texture") else {"bg_slice": props.get("card_bg_slice"), "bg_slice_px": props.get("card_bg_slice_px")},
                )
            if c.get("banner"):
                cc["banner"] = _resolve_asset_path(str(c["banner"]), project_root)
            if c.get("icon"):
                cc["icon"] = _resolve_asset_path(str(c["icon"]), project_root)
            cb_tex = str(c.get("btn_bg_texture") or def_bbg).strip()
            if cb_tex:
                cc["btn_bg_texture"] = _resolve_asset_path(cb_tex, project_root)
            for opt_ck in ("title_color", "sub_color", "btn_color", "border_color"):
                if c.get(opt_ck):
                    cc[opt_ck] = str(c[opt_ck])
            if c.get("selected"):
                cc["selected"] = True
            if c.get("tooltip"):
                cc["tooltip"] = _render_template_str(str(c["tooltip"]), data)
            compiled_cards.append(cc)
        out["w"] = w
        out["h"] = h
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

    - 顶层 panel / clip_box（layout_mode="free"）：编译为**单个 ImGui 窗口**，所有子控件以内联
      绝对坐标 `pos: [x, y]` 精准定位（嵌套 panel / clip_box 递归编译为 `clip_box` 子容器），
      彻底避免拆成 60~80 个微窗口的性能与 Z-Order 开销。
    - 顶层 panel / clip_box（layout_mode="flow"）：编译为单个 ImGui 流式窗口，同行自动 same_line。
    - 顶层自由控件（无父容器）：相邻顶层控件自动合入单个透明覆盖窗口（单张无框展示图则直接作为
      bg_texture 窗口），确保顶层 Z 序严格一致。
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
    valid_ids = {w["id"] for w in widgets}
    children_by_parent: Dict[str, List[Dict[str, Any]]] = {wid: [] for wid in valid_ids}
    top_nodes: List[Dict[str, Any]] = []
    all_rects = compute_all_abs_rects(widgets, cw, ch)

    def _is_visible(node: Dict[str, Any]) -> bool:
        if not node.get("visible", True):
            return False
        vkey = str(node.get("visible_key") or "").strip()
        if vkey and vkey in merged_data:
            return bool(merged_data[vkey])
        return True

    for node in widgets:
        pid = str(node.get("parent") or "")
        if pid and pid in valid_ids and pid != node["id"]:
            children_by_parent[pid].append(node)
        else:
            top_nodes.append(node)

    def _append_leaf(target_list: List[Dict[str, Any]], wdict: Dict[str, Any]) -> None:
        """若左右属性行在自由定位模式下设置了不同的左右字号，自动拆分为左右独立 font_scale 的文本项以兼容原生 war3_imgui.dll。"""
        if (
            wdict.get("type") == "stat_row"
            and isinstance(wdict.get("pos"), list)
            and abs(float(wdict.get("left_font_scale", 1.0)) - float(wdict.get("right_font_scale", 1.0))) > 0.01
        ):
            px, py = float(wdict["pos"][0]), float(wdict["pos"][1])
            sw = float(wdict.get("w", 240.0))
            sh = float(wdict.get("h", 26.0))
            lfs = float(wdict.get("left_font_size", 15.0))
            rfs = float(wdict.get("right_font_size", 15.0))
            ltxt = str(wdict.get("left", ""))
            rtxt = str(wdict.get("right", ""))
            _lw, lh = _estimate_text_size(ltxt, lfs, sw, False)
            rw, rh = _estimate_text_size(rtxt, rfs, sw, False)
            ldy = max(0.0, (sh - lh) * 0.5)
            rdy = max(0.0, (sh - rh) * 0.5)
            rdx = max(0.0, sw - rw)
            left_w: Dict[str, Any] = {
                "type": "text",
                "id": f"{wdict.get('id', 'stat')}_left",
                "text": ltxt,
                "color": str(wdict.get("left_color") or "#FFCC44"),
                "wrap": False,
                "align": "left",
                "valign": "center",
                "pos": [round(px, 1), round(py + ldy, 1)],
                "w": sw,
                "h": sh,
            }
            if abs(float(wdict["left_font_scale"]) - 1.0) > 0.01:
                left_w["font_scale"] = float(wdict["left_font_scale"])
            right_w: Dict[str, Any] = {
                "type": "text",
                "id": f"{wdict.get('id', 'stat')}_right",
                "text": rtxt,
                "color": str(wdict.get("right_color") or "#E6ECF5"),
                "wrap": False,
                "align": "right",
                "valign": "center",
                "pos": [round(px + rdx, 1), round(py + rdy, 1)],
                "w": sw,
                "h": sh,
            }
            if abs(float(wdict["right_font_scale"]) - 1.0) > 0.01:
                right_w["font_scale"] = float(wdict["right_font_scale"])
            target_list.append(left_w)
            target_list.append(right_w)
            return
        target_list.append(wdict)

    def _compile_children(
        parent_node: Dict[str, Any],
        pw: float,
        ph: float,
        *,
        offset: Tuple[float, float] = (0.0, 0.0),
        force_mode: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        pid = parent_node["id"]
        props = parent_node.get("props") or {}
        mode = force_mode or str(props.get("layout_mode") or "free")
        kids = [c for c in children_by_parent.get(pid, []) if _is_visible(c)]
        compiled: List[Dict[str, Any]] = []

        if mode == "flow":
            positioned = []
            for c in kids:
                cx, cy, cw_c, ch_c = resolve_abs_rect(
                    c["x"], c["y"], c["w"], c["h"], c.get("anchor", "top_left"), pw, ph
                )
                positioned.append((cy, cx, cw_c, ch_c, c))
            positioned.sort(key=lambda t: (round(t[0] / 8.0), t[1]))
            prev_y: Optional[float] = None
            for cy, _cx, cw_c, ch_c, c in positioned:
                same_line = prev_y is not None and abs(cy - prev_y) <= 10.0
                if c["type"] in CONTAINER_TYPES:
                    compiled.append(_compile_nested_container(c, cw_c, ch_c, same_line=same_line, pos=None))
                else:
                    compiled.append(_compile_leaf_widget(c, merged_data, project_root=project_root, same_line=same_line))
                    if children_by_parent.get(c["id"]):
                        compiled.extend(_compile_children(c, cw_c, ch_c, force_mode="flow"))
                prev_y = cy
        else:
            ox, oy = offset
            for c in kids:
                cx, cy, cw_c, ch_c = resolve_abs_rect(
                    c["x"], c["y"], c["w"], c["h"], c.get("anchor", "top_left"), pw, ph
                )
                acx, acy = round(ox + cx, 1), round(oy + cy, 1)
                if c["type"] in CONTAINER_TYPES:
                    compiled.append(_compile_nested_container(c, cw_c, ch_c, same_line=False, pos=(acx, acy)))
                else:
                    _append_leaf(compiled, _compile_leaf_widget(c, merged_data, project_root=project_root, pos=(acx, acy)))
                    if children_by_parent.get(c["id"]):
                        compiled.extend(_compile_children(c, cw_c, ch_c, offset=(acx, acy), force_mode="free"))
        return compiled

    def _compile_nested_container(
        node: Dict[str, Any],
        w: float,
        h: float,
        *,
        same_line: bool,
        pos: Optional[Tuple[float, float]],
    ) -> Dict[str, Any]:
        props = node.get("props") or {}
        is_clip = node["type"] == "clip_box"
        out: Dict[str, Any] = {
            "type": "clip_box",
            "id": node["id"],
            "w": round(w, 1),
            "h": round(h, 1),
            "scroll": bool(props.get("scroll", True)) if is_clip else (not bool(props.get("no_scrollbar", True))),
            "border": bool(props.get("border", True)) if is_clip else (float(props.get("border_size", 1.0)) > 0),
            "layout_mode": str(props.get("layout_mode") or "free"),
            "children": _compile_children(node, w, h),
        }
        if pos is not None:
            out["pos"] = [round(float(pos[0]), 1), round(float(pos[1]), 1)]
        elif same_line:
            out["same_line"] = True
        if props.get("bg_color"):
            out["bg_color"] = str(props["bg_color"])
        if "bg_alpha" in props:
            out["bg_alpha"] = float(props.get("bg_alpha", 0.72))
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if props.get("bg_texture"):
            out["bg_texture"] = _resolve_asset_path(str(props["bg_texture"]), project_root)
            _attach_slice_and_uv(out, props)
        return out

    windows: List[Tuple[str, Dict[str, Any]]] = []
    leaf_run: List[Tuple[Dict[str, Any], Tuple[float, float, float, float]]] = []
    run_idx = 0

    def _collect_top_leaf_subtree(cur: Dict[str, Any]) -> None:
        if not _is_visible(cur):
            return
        r = all_rects.get(cur["id"]) or resolve_abs_rect(
            cur["x"], cur["y"], cur["w"], cur["h"], cur.get("anchor", "top_left"), cw, ch
        )
        leaf_run.append((cur, r))
        if cur["type"] in CONTAINER_TYPES:
            # 嵌套 panel/clip_box 的子项由 _compile_nested_container 自行编译
            return
        for ch_node in children_by_parent.get(cur["id"], []):
            _collect_top_leaf_subtree(ch_node)

    def _flush_leaf_run() -> None:
        nonlocal leaf_run, run_idx
        if not leaf_run:
            return
        run_idx += 1
        # 单张无交互展示图（且无子控件）编译为轻量透明贴图窗口（带九宫格支持）
        if len(leaf_run) == 1 and leaf_run[0][0]["type"] == "image":
            node, (ax, ay, w, h) = leaf_run[0]
            act_mode = str(node.get("action_mode") or "none")
            if act_mode == "none" or not node.get("action"):
                props = node.get("props") or {}
                bk = str(node.get("bind_key") or "").strip()
                raw_img = str(merged_data[bk]) if (bk and bk in merged_data) else str(props.get("path", ""))
                bcol = str(props.get("border_color") or "").strip()
                has_border = bool(bcol and bcol.upper() != "#00000000")
                spec_img: Dict[str, Any] = {
                    "title": node.get("name") or node["id"],
                    "x": ax, "y": ay, "w": max(8.0, w), "h": max(8.0, h),
                    "no_titlebar": True, "no_scrollbar": True, "no_inputs": True,
                    "border_size": 1.0 if has_border else 0.0,
                    "padding": [0, 0],
                    "bg_alpha": max(0.0, min(1.0, float(props.get("alpha", 1.0)))),
                    "bg_texture": _resolve_asset_path(raw_img, project_root),
                    "visible": True,
                    "widgets": [],
                }
                _attach_slice_and_uv(spec_img, props)
                if has_border:
                    spec_img["border_color"] = bcol
                windows.append((f"{prefix}__{node['id']}", spec_img))
                leaf_run = []
                return

        rects = leaf_run
        min_x = min(r[0] for _, r in rects)
        min_y = min(r[1] for _, r in rects)
        max_x = max(r[0] + r[2] for _, r in rects)
        max_y = max(r[1] + r[3] for _, r in rects)
        any_interactive = any(
            (n["type"] in CONTAINER_TYPES)
            or (n["type"] in ("button", "icon_slot", "model3d", "image", "button_row", "tabs", "grid", "minimap", "checkbox", "slider", "input_text")
                and str(n.get("action_mode") or "callback") != "none")
            for n, _ in rects
        )
        compiled_w: List[Dict[str, Any]] = []
        for n, r in rects:
            rel_pos = (r[0] - min_x, r[1] - min_y)
            if n["type"] in CONTAINER_TYPES:
                compiled_w.append(_compile_nested_container(n, r[2], r[3], same_line=False, pos=rel_pos))
            else:
                _append_leaf(compiled_w, _compile_leaf_widget(n, merged_data, project_root=project_root, pos=rel_pos))
        wid = f"{prefix}__{leaf_run[0][0]['id']}" if len(leaf_run) == 1 else f"{prefix}__layer_{run_idx}"
        windows.append((wid, {
            "title": leaf_run[0][0].get("name") or wid,
            "x": round(min_x, 1),
            "y": round(min_y, 1),
            "w": max(16.0, round(max_x - min_x + 2.0, 1)),
            "h": max(16.0, round(max_y - min_y + 2.0, 1)),
            "no_titlebar": True,
            "no_scrollbar": True,
            "no_inputs": not any_interactive,
            "border_size": 0.0,
            "padding": [0, 0],
            "bg_alpha": 0.0,
            "layout_mode": "free",
            "visible": True,
            "widgets": compiled_w,
        }))
        leaf_run = []

    for node in top_nodes:
        if not _is_visible(node):
            continue
        if node["type"] not in CONTAINER_TYPES:
            _collect_top_leaf_subtree(node)
            continue
        _flush_leaf_run()

        pid = node["id"]
        px, py, pw, ph = resolve_abs_rect(
            node["x"], node["y"], node["w"], node["h"], node.get("anchor", "top_left"), cw, ch
        )
        props = node.get("props") or {}
        is_clip = node["type"] == "clip_box"
        layout_mode = str(props.get("layout_mode") or "free")
        no_inputs = bool(props.get("no_inputs", False))

        win_spec: Dict[str, Any] = {
            "title": _render_template_str(str(props.get("title") or node.get("name") or pid), merged_data),
            "x": px,
            "y": py,
            "w": pw,
            "h": ph,
            "no_titlebar": True if is_clip else bool(props.get("no_titlebar", True)),
            "no_scrollbar": (not bool(props.get("scroll", True))) if is_clip else bool(props.get("no_scrollbar", True)),
            "no_inputs": no_inputs,
            "modal_dim": False if is_clip else bool(props.get("modal_dim", False)),
            "bg_alpha": float(props.get("bg_alpha", 0.72 if is_clip else 0.90)),
            "border_size": (1.0 if props.get("border", True) else 0.0) if is_clip else float(props.get("border_size", 1.0)),
            "padding": [0, 0] if layout_mode == "free" else list(props.get("padding") or [10, 8]),
            "layout_mode": layout_mode,
            "visible": True,
            "widgets": _compile_children(node, pw, ph),
        }
        if props.get("bg_color"):
            win_spec["bg_color"] = str(props["bg_color"])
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
            _attach_slice_and_uv(win_spec, props)

        windows.append((f"{prefix}__{pid}", win_spec))

    _flush_leaf_run()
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


_ASSET_PROP_KEYS = (
    "path",
    "bg_texture",
    "frame_texture",
    "fill_texture",
    "banner",
    "icon",
    "active_bg_texture",
    "card_bg_texture",
    "btn_bg_texture",
    "portrait_path",
    "fallback_icon",
)


def collect_layout_asset_paths(doc: Dict[str, Any]) -> List[str]:
    """扫描单个 .ui.json 中引用的所有项目本地素材相对路径（同时兼容 assets/... 与 src/assets/...）。"""
    found: List[str] = []
    seen: set[str] = set()

    def _check(val: Any) -> None:
        raw = str(val or "").strip().replace("\\", "/")
        low = raw.lower()
        if (low.startswith("assets/") or low.startswith("src/assets/")) and raw not in seen:
            seen.add(raw)
            found.append(raw)

    for w in doc.get("widgets", []):
        if not isinstance(w, dict):
            continue
        props = w.get("props") or {}
        for k in _ASSET_PROP_KEYS:
            _check(props.get(k))
        for list_k in ("buttons", "items", "cards"):
            sub_list = props.get(list_k)
            if isinstance(sub_list, list):
                for item in sub_list:
                    if isinstance(item, dict):
                        for sk in _ASSET_PROP_KEYS:
                            _check(item.get(sk))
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
    import_views: bool = False,
) -> Dict[str, Any]:
    """将 .w3ui.zip 整套 UI 包安全解包导入到当前项目（含路径穿越、符号链接、Zip-Bomb 与扩展名白名单防护）。"""
    import zipfile

    _MAX_ENTRIES = 1024
    _MAX_FILE_BYTES = 16 * 1024 * 1024
    _MAX_TOTAL_BYTES = 64 * 1024 * 1024
    _SAFE_ASSET_EXTS = {".png", ".tga", ".blp", ".dds", ".webp", ".jpg", ".jpeg", ".bmp", ".ttf", ".otf", ".json"}

    proj = Path(project_root).resolve()
    layout_count = 0
    asset_count = 0
    view_count = 0
    total_bytes = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > _MAX_ENTRIES:
            raise ValueError(f"UI bundle exceeds max entry count ({_MAX_ENTRIES})")
        for info in infos:
            if info.is_dir():
                continue
            if ((info.external_attr >> 16) & 0o170000) == 0o120000 or (info.external_attr & 0x0400) != 0:
                raise ValueError(f"symlink entry rejected in UI bundle: {info.filename}")
            rel = info.filename.replace("\\", "/").lstrip("/")
            if ":" in rel or ".." in Path(rel).parts or rel == "manifest.json":
                continue
            ext = Path(rel).suffix.lower()
            allowed = False
            if rel.startswith("src/ui_layouts/") and rel.endswith(".ui.json"):
                allowed = True
                layout_count += 1
            elif (rel.startswith("assets/") or rel.startswith("src/assets/")) and ext in _SAFE_ASSET_EXTS:
                allowed = True
                asset_count += 1
            elif import_views and rel.startswith("src/gameplay/ui/") and ext == ".py":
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
            file_written = 0
            chunks: List[bytes] = []
            with zf.open(info, "r") as src:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    file_written += len(chunk)
                    total_bytes += len(chunk)
                    if file_written > _MAX_FILE_BYTES or total_bytes > _MAX_TOTAL_BYTES:
                        raise ValueError("UI bundle exceeds decompression size limit (Zip-Bomb protection)")
                    chunks.append(chunk)
            dst.write_bytes(b"".join(chunks))
    return {"layout_count": layout_count, "asset_count": asset_count, "view_count": view_count}


def _to_project_rel_asset(raw: Any, project_root: Optional[Path]) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    if project_root is not None:
        try:
            p = Path(s)
            if p.is_absolute():
                rel = p.resolve().relative_to(Path(project_root).resolve())
                return str(rel).replace("\\", "/")
        except Exception:
            pass
    return s


def convert_imgui_windows_to_layout_doc(
    windows: Any,
    *,
    layout_id: str = "live_captured",
    name: str = "局内抓取界面",
    project_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    将魔兽局内 `imgui_overlay._windows`（dict 或 list[win_spec]）直接反转为可编辑的 `.ui.json` 文档。
    自动还原：
    - 顶层窗口 → panel 容器（保留位置、尺寸、透明度、边框、bg_texture / bg_uv / bg_slice / bg_slice_px 等）
    - 窗口内带 `pos: [x, y]` 的控件 → 按绝对局部坐标精准落位
    - 流式窗口内无 `pos` 的控件 → 自动模拟 ImGui 流式排版（含 same_line）估算 (x, y, w, h)
    - 嵌套 `clip_box` → 递归展开为嵌套 `clip_box` 容器与其子控件
    """
    win_list: List[Tuple[str, Dict[str, Any]]] = []
    if isinstance(windows, dict):
        for wid, spec in windows.items():
            if isinstance(spec, dict):
                win_list.append((str(wid), spec))
    elif isinstance(windows, list):
        for idx, spec in enumerate(windows):
            if isinstance(spec, dict):
                win_list.append((str(spec.get("id") or f"win_{idx + 1}"), spec))

    used_ids: set[str] = set()
    out_widgets: List[Dict[str, Any]] = []

    def _safe_id(raw_id: Any, fallback: str) -> str:
        cleaned = re.sub(r"[^a-zA-Z0-9_\-]", "_", str(raw_id or "").strip()) or fallback
        return _unique_id(cleaned, used_ids)

    def _convert_children(
        raw_list: List[Any],
        parent_id: str,
        parent_w: float,
        parent_h: float,
        padding: Tuple[float, float],
    ) -> None:
        pad_x, pad_y = padding
        inner_w = max(40.0, parent_w - pad_x * 2.0)
        cur_x = pad_x
        cur_y = pad_y
        prev_y = pad_y
        row_h = 0.0
        spacing_x, spacing_y = 8.0, 6.0

        for idx, raw_w in enumerate(raw_list):
            if not isinstance(raw_w, dict):
                continue
            wt = str(raw_w.get("type") or "text")
            if wt not in WIDGET_TYPE_META:
                wt = "text"
            wid = _safe_id(raw_w.get("id"), f"{parent_id}_{wt}_{idx + 1}")
            dw, dh = WIDGET_TYPE_META[wt]["default_size"]

            # 估算子控件宽高
            if "w" in raw_w and float(raw_w.get("w") or 0) > 0:
                w_val = float(raw_w["w"])
            elif wt in ("header_banner", "stat_row", "progress", "separator", "sparkline", "button_row", "tabs", "grid", "text", "clip_box"):
                w_val = inner_w
            else:
                w_val = float(dw)

            if "h" in raw_w and float(raw_w.get("h") or 0) > 0:
                h_val = float(raw_w["h"])
            elif wt == "grid":
                cols = max(1, int(raw_w.get("cols", 3) or 3))
                cards = raw_w.get("cards") if isinstance(raw_w.get("cards"), list) else []
                rows = max(1, (len(cards) + cols - 1) // cols)
                ch0 = float((cards[0].get("h", 116) if cards and isinstance(cards[0], dict) else 116) or 116)
                h_val = rows * (ch0 + 8.0)
            else:
                h_val = float(dh)

            pos = raw_w.get("pos")
            if isinstance(pos, (list, tuple)) and len(pos) >= 2:
                wx, wy = float(pos[0]), float(pos[1])
            else:
                if raw_w.get("same_line"):
                    wx = cur_x
                    wy = prev_y
                    cur_x = wx + w_val + spacing_x
                    row_h = max(row_h, h_val)
                    cur_y = max(cur_y, prev_y + row_h + spacing_y)
                else:
                    wx = pad_x
                    wy = cur_y
                    prev_y = wy
                    row_h = h_val
                    cur_x = wx + w_val + spacing_x
                    cur_y = wy + h_val + spacing_y

            node = create_default_widget(wt, wid, x=round(wx, 1), y=round(wy, 1), w=round(w_val, 1), h=round(h_val, 1), parent_id=parent_id)
            node["name"] = str(raw_w.get("title") or raw_w.get("label") or raw_w.get("left") or f"{WIDGET_TYPE_META[wt]['label']} ({wid})")
            if raw_w.get("action"):
                node["action"] = str(raw_w["action"])
                node["action_mode"] = "callback"
            if raw_w.get("tooltip"):
                node["tooltip"] = str(raw_w["tooltip"])

            props = node["props"]
            for k in (
                "text", "label", "color", "text_color", "border_color", "accent_color", "accent",
                "glow_border", "left", "right", "left_color", "right_color", "bg_left", "bg_right",
                "overlay", "trail_color", "corner_text", "hotkey", "charges", "hint", "format",
                "bg_color", "wrap", "disabled", "checked", "circle_mask", "scroll", "border",
                "value", "min", "max", "max_len", "alpha", "bg_alpha", "team_color", "cols",
                "values", "bg_uv", "bg_slice", "bg_slice_px", "layout_mode",
            ):
                if k in raw_w:
                    props[k] = copy.deepcopy(raw_w[k])

            for pk in ("path", "bg_texture", "frame_texture", "fill_texture", "banner", "icon", "portrait_path", "fallback_icon"):
                if raw_w.get(pk):
                    props[pk] = _to_project_rel_asset(raw_w[pk], project_root)

            if wt == "button_row" and isinstance(raw_w.get("buttons"), list):
                new_btns = []
                for bi, b in enumerate(raw_w["buttons"]):
                    if isinstance(b, dict):
                        nb = copy.deepcopy(b)
                        for bk in ("bg_texture", "icon"):
                            if nb.get(bk):
                                nb[bk] = _to_project_rel_asset(nb[bk], project_root)
                        new_btns.append(nb)
                props["buttons"] = new_btns
            elif wt == "tabs" and isinstance(raw_w.get("items"), list):
                new_tabs = []
                act_idx = 0
                for ti, it in enumerate(raw_w["items"]):
                    if isinstance(it, dict):
                        nt = copy.deepcopy(it)
                        if nt.get("active"):
                            act_idx = ti
                        for tk in ("bg_texture", "active_bg_texture", "icon"):
                            if nt.get(tk):
                                nt[tk] = _to_project_rel_asset(nt[tk], project_root)
                        new_tabs.append(nt)
                props["items"] = new_tabs
                props["active_index"] = act_idx
            elif wt == "grid" and isinstance(raw_w.get("cards"), list):
                new_cards = []
                for ci, c in enumerate(raw_w["cards"]):
                    if isinstance(c, dict):
                        nc = copy.deepcopy(c)
                        for ck in ("bg_texture", "banner", "icon", "btn_bg_texture"):
                            if nc.get(ck):
                                nc[ck] = _to_project_rel_asset(nc[ck], project_root)
                        new_cards.append(nc)
                props["cards"] = new_cards
                if new_cards and new_cards[0].get("h"):
                    props["card_h"] = float(new_cards[0]["h"])

            out_widgets.append(node)
            if wt == "clip_box" and isinstance(raw_w.get("children"), list):
                _convert_children(raw_w["children"], wid, w_val, h_val, (6.0, 6.0))

    for wid_raw, spec in win_list:
        pid = _safe_id(wid_raw, "win_panel")
        px = float(spec.get("x", 0.0) or 0.0)
        py = float(spec.get("y", 0.0) or 0.0)
        pw = max(16.0, float(spec.get("w", 320.0) or 320.0))
        ph = max(16.0, float(spec.get("h", 180.0) or 180.0))
        p_node = create_default_widget("panel", pid, x=round(px, 1), y=round(py, 1), w=round(pw, 1), h=round(ph, 1))
        p_node["name"] = str(spec.get("title") or wid_raw)
        p_node["visible"] = bool(spec.get("visible", True))
        pp = p_node["props"]
        for k in (
            "title", "no_titlebar", "no_scrollbar", "no_inputs", "modal_dim",
            "bg_alpha", "bg_color", "border_color", "accent_color", "glow_border",
            "pulse_speed", "border_size", "padding", "anim", "bg_uv", "bg_slice", "bg_slice_px",
        ):
            if k in spec:
                pp[k] = copy.deepcopy(spec[k])
        if spec.get("bg_texture"):
            pp["bg_texture"] = _to_project_rel_asset(spec["bg_texture"], project_root)
        raw_kids = spec.get("widgets") if isinstance(spec.get("widgets"), list) else []
        has_pos = any(isinstance(w, dict) and isinstance(w.get("pos"), (list, tuple)) for w in raw_kids)
        pp["layout_mode"] = str(spec.get("layout_mode") or ("free" if has_pos or not raw_kids else "flow"))
        pad = spec.get("padding")
        pad_xy = (float(pad[0]), float(pad[1])) if (isinstance(pad, (list, tuple)) and len(pad) >= 2) else (10.0, 8.0)
        if not bool(spec.get("no_titlebar", True)):
            pad_xy = (pad_xy[0], pad_xy[1] + 26.0)
        out_widgets.append(p_node)
        _convert_children(raw_kids, pid, pw, ph, pad_xy)

    return normalize_layout_doc({
        "id": layout_id,
        "name": name,
        "description": f"从魔兽 15679 实时抓回（共 {len(win_list)} 个窗口）",
        "widgets": out_widgets,
    }, default_id=layout_id)


def audit_layout_geometry(
    doc: Dict[str, Any],
    *,
    ref_docs: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    一键审计布局几何健康度，检测：
    1. out_of_bounds：可见控件超出 1920×1080 画布边界；
    2. parent_overflow：子控件超出父面板 / 裁切框边界（可滚动 clip_box 允许纵向向下延伸，仅报横向越界）；
    3. overlap：同级可见控件矩形发生碰撞重叠（面积 > 4px²）；
    4. ref_overlap：与启用的参考叠层布局（如主 HUD / Boss 条）发生遮挡重叠。
    """
    norm = normalize_layout_doc(doc)
    cw = float(norm["canvas"].get("width", CANVAS_W))
    ch = float(norm["canvas"].get("height", CANVAS_H))
    widgets = norm["widgets"]
    rects = compute_all_abs_rects(widgets, cw, ch)
    by_id = {w["id"]: w for w in widgets}

    # 判断某个控件（含其祖先）是否实际可见
    def _effective_visible(wid: str) -> bool:
        cur = wid
        seen: set[str] = set()
        while cur and cur in by_id and cur not in seen:
            seen.add(cur)
            if not by_id[cur].get("visible", True):
                return False
            cur = str(by_id[cur].get("parent") or "")
        return True

    vis_widgets = [w for w in widgets if _effective_visible(w["id"])]
    issues: List[Dict[str, Any]] = []

    def _intersect(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> Optional[Tuple[float, float, float, float]]:
        ix1 = max(a[0], b[0])
        iy1 = max(a[1], b[1])
        ix2 = min(a[0] + a[2], b[0] + b[2])
        iy2 = min(a[1] + a[3], b[1] + b[3])
        iw = ix2 - ix1
        ih = iy2 - iy1
        if iw > 1.5 and ih > 1.5 and (iw * ih) > 4.0:
            return (round(ix1, 1), round(iy1, 1), round(iw, 1), round(ih, 1))
        return None

    # 1. 画布越界 & 2. 父容器越界
    for w in vis_widgets:
        wid = w["id"]
        x, y, rw, rh = rects[wid]
        if x < -0.5 or y < -0.5 or (x + rw) > cw + 0.5 or (y + rh) > ch + 0.5:
            issues.append({
                "kind": "out_of_bounds",
                "widget_id": wid,
                "other_id": "",
                "rect": [x, y, rw, rh],
                "message": f"[{w.get('name') or wid}] 超出画布 ({int(cw)}×{int(ch)})",
            })
        pid = str(w.get("parent") or "")
        if pid and pid in rects and pid in by_id:
            px, py, pw, ph = rects[pid]
            pnode = by_id[pid]
            allow_bottom = (pnode.get("type") == "clip_box" and bool((pnode.get("props") or {}).get("scroll", True)))
            overflow = (x < px - 0.5) or (y < py - 0.5) or (x + rw > px + pw + 0.5) or ((not allow_bottom) and (y + rh > py + ph + 0.5))
            if overflow:
                issues.append({
                    "kind": "parent_overflow",
                    "widget_id": wid,
                    "other_id": pid,
                    "rect": [x, y, rw, rh],
                    "message": f"[{w.get('name') or wid}] 超出父容器 [{pnode.get('name') or pid}]",
                })

    # 3. 同级兄弟控件碰撞重叠
    by_parent: Dict[str, List[Dict[str, Any]]] = {}
    for w in vis_widgets:
        by_parent.setdefault(str(w.get("parent") or ""), []).append(w)

    for _pid, siblings in by_parent.items():
        n = len(siblings)
        for i in range(n):
            wa = siblings[i]
            # 跳过纯装饰背景图（无点击事件的 image），避免把贴图背景误判为遮挡碰撞
            if wa["type"] == "image" and str(wa.get("action_mode") or "none") == "none":
                continue
            ra = rects[wa["id"]]
            for j in range(i + 1, n):
                wb = siblings[j]
                if wb["type"] == "image" and str(wb.get("action_mode") or "none") == "none":
                    continue
                # 模态全屏弹窗允许叠加在底板上方，但同为普通面板/同级控件时检测重叠
                if wa["type"] == "panel" and wb["type"] == "panel":
                    if (wa.get("props") or {}).get("modal_dim") or (wb.get("props") or {}).get("modal_dim"):
                        continue
                rb = rects[wb["id"]]
                inter = _intersect(ra, rb)
                if inter is not None:
                    issues.append({
                        "kind": "overlap",
                        "widget_id": wa["id"],
                        "other_id": wb["id"],
                        "rect": list(inter),
                        "message": f"[{wa.get('name') or wa['id']}] 与 [{wb.get('name') or wb['id']}] 重叠",
                    })

    # 4. 跨布局参考叠层遮挡审计
    if ref_docs:
        top_active = [w for w in vis_widgets if not str(w.get("parent") or "")]
        for rdoc in ref_docs:
            rnorm = normalize_layout_doc(rdoc)
            rlid = rnorm["id"]
            rname = rnorm.get("name") or rlid
            r_widgets = [rw for rw in rnorm["widgets"] if rw.get("visible", True)]
            r_rects = compute_all_abs_rects(r_widgets, cw, ch)
            r_tops = [rw for rw in r_widgets if not str(rw.get("parent") or "")]
            for aw in top_active:
                ar = rects[aw["id"]]
                for rw in r_tops:
                    rr = r_rects[rw["id"]]
                    inter = _intersect(ar, rr)
                    if inter is not None:
                        issues.append({
                            "kind": "ref_overlap",
                            "widget_id": aw["id"],
                            "other_id": f"{rlid}:{rw['id']}",
                            "rect": list(inter),
                            "message": f"[{aw.get('name') or aw['id']}] 遮挡参考层 [{rname}/{rw.get('name') or rw['id']}]",
                        })

    return issues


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
