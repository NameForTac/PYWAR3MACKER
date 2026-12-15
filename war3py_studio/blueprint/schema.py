# -*- coding: utf-8 -*-
"""
war3py_studio/blueprint/schema.py — 魔兽3 Python 触发器蓝图节点注册表、类型系统与文档序列化

核心职责：
1. 定义引脚数据类型（exec/bool/int/float/str/unit/player/point/any）与配色、类型兼容矩阵。
2. 注册面向 War3Py Studio (`core` / `combat`) 的完整通用触发器节点库：
   事件 / 流程控制 / 单位与战斗 / 玩家与视听 / 属性与空间查询 / 数学与逻辑 / 蓝图变量。
3. 提供 `.bp.json` 文档规范化、读写接口与内置多场景实用蓝图模板。
"""
from __future__ import annotations

import copy
import json
import keyword
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BLUEPRINT_SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# 引脚类型与视觉配色
# ---------------------------------------------------------------------------

PIN_TYPE_META: Dict[str, Dict[str, str]] = {
    "exec": {"label": "执行流", "color": "#F8FAFC"},
    "bool": {"label": "布尔", "color": "#EF4444"},
    "int": {"label": "整数", "color": "#06B6D4"},
    "float": {"label": "实数", "color": "#22C55E"},
    "str": {"label": "字符串", "color": "#EC4899"},
    "unit": {"label": "单位", "color": "#3B82F6"},
    "player": {"label": "玩家", "color": "#F59E0B"},
    "point": {"label": "坐标", "color": "#A855F7"},
    "any": {"label": "任意", "color": "#94A3B8"},
}

CATEGORY_META: Dict[str, Dict[str, str]] = {
    "event": {"label": "⚡ 事件 (Events)", "color": "#B91C1C"},
    "flow": {"label": "🔀 流程控制 (Flow)", "color": "#4338CA"},
    "unit": {"label": "⚔ 单位与战斗 (Combat)", "color": "#1D4ED8"},
    "player": {"label": "👑 玩家与视听 (Feedback)", "color": "#B45309"},
    "ui": {"label": "🎨 界面交互 (UI)", "color": "#E11D48"},
    "query": {"label": "🔍 属性与查询 (Query)", "color": "#0F766E"},
    "math": {"label": "🧮 数学与逻辑 (Math)", "color": "#047857"},
    "variable": {"label": "📦 变量 (Variables)", "color": "#6D28D9"},
    "custom": {"label": "🧩 自定义节点 (Custom)", "color": "#DB2777"},
    "war3_common": {"label": "🛡 魔兽原生 (common.j)", "color": "#0369A1"},
    "war3_bj": {"label": "📘 魔兽 BJ (blizzard.j)", "color": "#0284C7"},
    "war3_japi": {"label": "⚡ 魔兽 JAPI / MH / KK", "color": "#9333EA"},
    "war3_ai": {"label": "🤖 魔兽 AI (common.ai)", "color": "#4F46E5"},
}

CATEGORY_ORDER: Tuple[str, ...] = (
    "event",
    "flow",
    "unit",
    "player",
    "ui",
    "query",
    "math",
    "variable",
)

COMMENT_COLOR_PRESETS: Tuple[Tuple[str, str], ...] = (
    ("深空蓝", "#3B82F6"),
    ("翡翠绿", "#10B981"),
    ("琥珀金", "#F59E0B"),
    ("赤红警", "#EF4444"),
    ("星光紫", "#8B5CF6"),
    ("冰晶青", "#06B6D4"),
    ("石墨灰", "#64748B"),
)

VAR_TYPE_CHOICES: Tuple[Tuple[str, str], ...] = (
    ("int", "整数 (int)"),
    ("float", "实数 (float)"),
    ("str", "字符串 (str)"),
    ("bool", "布尔 (bool)"),
    ("unit", "单位 (Unit)"),
    ("player", "玩家 (Player)"),
    ("point", "坐标 (x, y)"),
    ("any", "任意 (Any)"),
)


def pin_color(pin_type: str) -> str:
    return PIN_TYPE_META.get(pin_type, PIN_TYPE_META["any"])["color"]


def pin_type_label(pin_type: str) -> str:
    return PIN_TYPE_META.get(pin_type, PIN_TYPE_META["any"])["label"]


def is_pin_type_compatible(out_type: str, in_type: str) -> bool:
    """检查输出引脚类型是否可以连接到输入引脚类型。"""
    if out_type == "exec" or in_type == "exec":
        return out_type == "exec" and in_type == "exec"
    if out_type == in_type:
        return True
    if out_type == "any" or in_type == "any":
        return True
    if out_type in ("int", "float") and in_type in ("int", "float"):
        return True
    if in_type == "str" and out_type in ("int", "float", "bool"):
        return True
    return False


# ---------------------------------------------------------------------------
# 节点与引脚定义
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PinDef:
    name: str
    label: str
    pin_type: str
    default: Any = None
    choices: Tuple[str, ...] = ()
    picker: str = ""  # "", "unit_id", "ability_id", "item_id", "region", "variable", "multiline"


@dataclass(frozen=True)
class NodeDef:
    node_type: str
    title: str
    category: str
    description: str
    inputs: Tuple[PinDef, ...] = ()
    outputs: Tuple[PinDef, ...] = ()
    pure: bool = False  # 纯数据节点（无 exec 引脚）
    is_event: bool = False  # 入口事件节点


def _exec_in(name: str = "exec", label: str = "") -> PinDef:
    return PinDef(name=name, label=label, pin_type="exec")


def _exec_out(name: str = "then", label: str = "") -> PinDef:
    return PinDef(name=name, label=label, pin_type="exec")


NODE_DEFS_LIST: Tuple[NodeDef, ...] = (
    # ==================== ⚡ 事件 (Events) ====================
    NodeDef(
        node_type="event_game_start",
        title="地图开始 (Game Start)",
        category="event",
        description="订阅 Events.GAME_START，对局初始化完成后触发。",
        outputs=(_exec_out("then", "执行"),),
        is_event=True,
    ),
    NodeDef(
        node_type="event_unit_create",
        title="单位创建 (Unit Create)",
        category="event",
        description="订阅 Events.UNIT_CREATE，任意单位出生时触发。",
        outputs=(
            _exec_out("then", "执行"),
            PinDef("unit", "创建单位", "unit"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_unit_killed",
        title="单位被击杀 (Unit Killed)",
        category="event",
        description="订阅 combat:unit_killed（托管伤害管线击杀事件）。",
        outputs=(
            _exec_out("then", "执行"),
            PinDef("killer", "击杀者", "unit"),
            PinDef("victim", "死亡单位", "unit"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_unit_damaged",
        title="单位受到伤害 (Damaged)",
        category="event",
        description="订阅 combat:damaged（托管伤害结算后触发）。",
        outputs=(
            _exec_out("then", "执行"),
            PinDef("source", "伤害来源", "unit"),
            PinDef("target", "受伤目标", "unit"),
            PinDef("damage", "最终伤害", "float"),
            PinDef("is_crit", "是否暴击", "bool"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_buff_apply",
        title="单位获得 Buff (Buff Apply)",
        category="event",
        description="订阅 buff:apply，当任意单位被施加 Buff 时触发。",
        outputs=(
            _exec_out("then", "执行"),
            PinDef("unit", "目标单位", "unit"),
            PinDef("buff_id", "Buff ID", "str"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_region_enter",
        title="单位进入区域 (Region Enter)",
        category="event",
        description="监听矩形区域（支持直接从 war3map.w3r 选择区域），单位踏入时触发。",
        inputs=(
            PinDef("region_name", "区域名", "str", default="trap_zone", picker="region"),
            PinDef("min_x", "最小 X", "float", default=-256.0),
            PinDef("min_y", "最小 Y", "float", default=-256.0),
            PinDef("max_x", "最大 X", "float", default=256.0),
            PinDef("max_y", "最大 Y", "float", default=256.0),
            PinDef("poll_ms", "检测间隔(ms)", "int", default=100),
        ),
        outputs=(
            _exec_out("then", "进入时"),
            PinDef("unit", "进入单位", "unit"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_region_leave",
        title="单位离开区域 (Region Leave)",
        category="event",
        description="监听矩形区域（支持从 war3map.w3r 选择区域），单位离开时触发。",
        inputs=(
            PinDef("region_name", "区域名", "str", default="safe_zone", picker="region"),
            PinDef("min_x", "最小 X", "float", default=-256.0),
            PinDef("min_y", "最小 Y", "float", default=-256.0),
            PinDef("max_x", "最大 X", "float", default=256.0),
            PinDef("max_y", "最大 Y", "float", default=256.0),
            PinDef("poll_ms", "检测间隔(ms)", "int", default=100),
        ),
        outputs=(
            _exec_out("then", "离开时"),
            PinDef("unit", "离开单位", "unit"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_timer_loop",
        title="周期计时器 (Loop Timer)",
        category="event",
        description="按指定毫秒间隔循环触发（基于 core.loop 帧轮盘）。",
        inputs=(
            PinDef("interval_ms", "间隔(ms)", "int", default=5000),
        ),
        outputs=(
            _exec_out("then", "每次触发"),
            PinDef("timer", "计时器", "any"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_timer_once",
        title="开局延迟触发 (Once Timer)",
        category="event",
        description="注册后等待指定毫秒触发一次（基于 core.wait 帧轮盘）。",
        inputs=(
            PinDef("delay_ms", "延迟(ms)", "int", default=3000),
        ),
        outputs=(
            _exec_out("then", "触发"),
            PinDef("timer", "计时器", "any"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_chat_cmd",
        title="玩家聊天命令 (Chat Command)",
        category="event",
        description="监听 1~12 号玩家输入指定前缀或精确聊天文本。",
        inputs=(
            PinDef("keyword", "匹配文本", "str", default="-gold"),
            PinDef("exact", "精确匹配", "bool", default=False),
        ),
        outputs=(
            _exec_out("then", "执行"),
            PinDef("player", "触发玩家", "player"),
            PinDef("text", "完整消息", "str"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_bus_custom",
        title="自定义总线事件 (Bus On)",
        category="event",
        description="监听 core.bus 上的任意自定义事件名（可带 2 个参数）。",
        inputs=(
            PinDef("event_name", "事件名", "str", default="custom:event"),
        ),
        outputs=(
            _exec_out("then", "执行"),
            PinDef("arg0", "参数 0", "any"),
            PinDef("arg1", "参数 1", "any"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_custom_bp",
        title="自定义蓝图事件 (Custom Event)",
        category="event",
        description="UE5 风格自定义事件入口，可被「调用自定义事件」节点从蓝图任意位置复用调用。",
        inputs=(
            PinDef("event_name", "事件名称", "str", default="MyCustomEvent"),
        ),
        outputs=(
            _exec_out("then", "执行"),
            PinDef("param_0", "参数 0", "any"),
            PinDef("param_1", "参数 1", "any"),
        ),
        is_event=True,
    ),

    # ==================== 🔀 流程控制 (Flow) ====================
    NodeDef(
        node_type="flow_branch",
        title="条件分支 (If / Else)",
        category="flow",
        description="根据布尔条件分流执行 True 或 False 分支。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("condition", "条件", "bool", default=True),
        ),
        outputs=(
            _exec_out("true", "True"),
            _exec_out("false", "False"),
        ),
    ),
    NodeDef(
        node_type="flow_switch_str",
        title="文本多路分支 (Switch)",
        category="flow",
        description="将输入文本依次比对 3 个目标值，命中对应分支否则走默认分支。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("value", "输入文本", "str", default=""),
            PinDef("case_0", "分支 1 值", "str", default="-gold"),
            PinDef("case_1", "分支 2 值", "str", default="-heal"),
            PinDef("case_2", "分支 3 值", "str", default="-boss"),
        ),
        outputs=(
            _exec_out("out_0", "匹配 1"),
            _exec_out("out_1", "匹配 2"),
            _exec_out("out_2", "匹配 3"),
            _exec_out("default", "默认"),
        ),
    ),
    NodeDef(
        node_type="flow_sequence",
        title="顺序执行 (Sequence)",
        category="flow",
        description="按从上到下顺序依次执行多条分支。",
        inputs=(_exec_in("exec", ""),),
        outputs=(
            _exec_out("then_0", "步骤 1"),
            _exec_out("then_1", "步骤 2"),
            _exec_out("then_2", "步骤 3"),
        ),
    ),
    NodeDef(
        node_type="flow_for_loop",
        title="次数循环 (For Loop)",
        category="flow",
        description="从起始值遍历到结束值（含端点），每次执行循环体。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("start", "起始", "int", default=1),
            PinDef("end", "结束", "int", default=5),
        ),
        outputs=(
            _exec_out("loop_body", "循环体"),
            PinDef("index", "当前索引", "int"),
            _exec_out("completed", "完成后"),
        ),
    ),
    NodeDef(
        node_type="flow_for_players",
        title="遍历玩家 (For Each Player)",
        category="flow",
        description="遍历 0 ~ (count-1) 号玩家，可选择仅遍历在线真人玩家。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("count", "玩家上限", "int", default=4),
            PinDef("only_playing_user", "仅在线真人", "bool", default=True),
        ),
        outputs=(
            _exec_out("loop_body", "循环体"),
            PinDef("player", "当前玩家", "player"),
            _exec_out("completed", "完成后"),
        ),
    ),
    NodeDef(
        node_type="flow_for_units_in_circle",
        title="范围选取单位 (Units In Circle)",
        category="flow",
        description="调用 combat.c05_group.units_in_circle 选取圆形范围内的单位并逐个执行循环体。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("x", "圆心 X", "float", default=0.0),
            PinDef("y", "圆心 Y", "float", default=0.0),
            PinDef("radius", "半径", "float", default=450.0),
            PinDef("relation", "阵营过滤", "str", default="enemy", choices=("all", "enemy", "ally")),
            PinDef("ref_unit", "参考单位(过滤用)", "unit"),
        ),
        outputs=(
            _exec_out("loop_body", "每个单位"),
            PinDef("unit", "当前单位", "unit"),
            PinDef("count", "命中总数", "int"),
            _exec_out("completed", "完成后"),
        ),
    ),
    NodeDef(
        node_type="flow_delay",
        title="延迟执行 (Delay)",
        category="flow",
        description="使用 core.wait 非阻塞延迟指定毫秒后继续执行后续节点。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("delay_ms", "延迟(ms)", "int", default=1000),
        ),
        outputs=(
            _exec_out("after", "延迟后"),
        ),
    ),
    NodeDef(
        node_type="flow_do_once",
        title="仅执行一次 (Do Once)",
        category="flow",
        description="整局内只放行第一次执行，后续调用自动忽略。",
        inputs=(_exec_in("exec", ""),),
        outputs=(_exec_out("then", "首次执行"),),
    ),
    NodeDef(
        node_type="flow_chance",
        title="概率分支 (Random Chance)",
        category="flow",
        description="按百分比概率（0~100）使用同步随机数 rand_chance 分流。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("percent", "概率(%)", "float", default=25.0),
        ),
        outputs=(
            _exec_out("passed", "命中"),
            _exec_out("failed", "未命中"),
        ),
    ),
    NodeDef(
        node_type="flow_flipflop",
        title="交替切换 (FlipFlop)",
        category="flow",
        description="UE5 经典节点：第 1 次执行 A，第 2 次执行 B，如此交替循环。",
        inputs=(_exec_in("exec", ""),),
        outputs=(
            _exec_out("a", "A"),
            _exec_out("b", "B"),
            PinDef("is_a", "是否A", "bool"),
        ),
    ),
    NodeDef(
        node_type="flow_gate",
        title="门控开关 (Gate)",
        category="flow",
        description="UE5 经典门控：开启状态下放行 Enter，可通过 Open/Close/Toggle 动态开关。",
        inputs=(
            _exec_in("enter", "进入"),
            _exec_in("open", "开启"),
            _exec_in("close", "关闭"),
            _exec_in("toggle", "切换"),
            PinDef("start_closed", "初始关闭", "bool", default=False),
        ),
        outputs=(_exec_out("exit", "放行"),),
    ),
    NodeDef(
        node_type="flow_cooldown",
        title="冷却节流 (Cooldown)",
        category="flow",
        description="基于核心逻辑时钟 core.clock() 的内置冷却门，防止高频事件刷屏触发。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("cooldown_ms", "冷却(ms)", "int", default=1000),
        ),
        outputs=(
            _exec_out("ready", "冷却就绪"),
            _exec_out("on_cooldown", "冷却中"),
        ),
    ),
    NodeDef(
        node_type="act_call_custom_event",
        title="调用自定义事件 (Call Event)",
        category="flow",
        description="直接调用当前蓝图中定义的「自定义蓝图事件 (Custom Event)」，实现子流程复用。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("event_name", "事件名称", "str", default="MyCustomEvent"),
            PinDef("param_0", "参数 0", "any"),
            PinDef("param_1", "参数 1", "any"),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="reroute_exec",
        title="中继点 (Exec Reroute)",
        category="flow",
        description="UE5 连线中继转折点（双击执行流连线自动插入，不产生任何运行时代码）。",
        inputs=(_exec_in("in", ""),),
        outputs=(_exec_out("out", ""),),
    ),
    NodeDef(
        node_type="reroute_data",
        title="数据中继点 (Data Reroute)",
        category="flow",
        description="UE5 数据连线中继转折点（双击数据连线自动插入，零开销透传）。",
        inputs=(PinDef("in", "", "any"),),
        outputs=(PinDef("out", "", "any"),),
        pure=True,
    ),

    # ==================== ⚔ 单位与战斗 (Unit & Combat) ====================
    NodeDef(
        node_type="act_create_unit",
        title="创建单位 (Create Unit)",
        category="unit",
        description="调用 Unit.create 为指定玩家在坐标 (x, y) 创建单位。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("player", "所属玩家", "player"),
            PinDef("unit_id", "单位ID", "str", default="hfoo", picker="unit_id"),
            PinDef("x", "X 坐标", "float", default=0.0),
            PinDef("y", "Y 坐标", "float", default=0.0),
            PinDef("facing", "朝向角度", "float", default=270.0),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("unit", "新单位", "unit"),
        ),
    ),
    NodeDef(
        node_type="act_deal_damage",
        title="造成托管伤害 (Deal Damage)",
        category="unit",
        description="调用 combat.c03_damage.deal_damage 结算物理/魔法/真实伤害。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("source", "来源单位", "unit"),
            PinDef("target", "目标单位", "unit"),
            PinDef("amount", "伤害数值", "float", default=100.0),
            PinDef("kind", "伤害类型", "str", default="PHYSICAL", choices=("PHYSICAL", "MAGICAL", "PURE")),
            PinDef("can_crit", "允许暴击", "bool", default=True),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("final_damage", "实际伤害", "float"),
            PinDef("killed", "是否击杀", "bool"),
        ),
    ),
    NodeDef(
        node_type="act_apply_buff",
        title="施加 Buff (Apply Buff)",
        category="unit",
        description="使用 combat.c02_buff 为单位施加可带属性词条与持续时间的 Buff。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("buff_id", "Buff ID", "str", default="bp_slow"),
            PinDef("buff_name", "显示名称", "str", default="寒冰减速"),
            PinDef("duration_ms", "持续(ms)", "int", default=3000),
            PinDef("polarity", "正负面", "str", default="negative", choices=("positive", "negative", "neutral")),
            PinDef(
                "attr_name",
                "词条属性(可选)",
                "str",
                default="移速%",
                choices=(
                    "移速%", "移速", "攻击", "攻击%", "护甲", "护甲%", "生命上限", "魔法上限",
                    "物理暴击率", "魔法暴击率", "物理伤害加成", "魔法伤害加成",
                    "物理抗性", "魔法抗性", "吸血", "反伤", "护盾", "护甲穿透", "冷却缩减", "",
                ),
            ),
            PinDef("attr_val", "词条数值", "float", default=-35.0),
            PinDef("effect_model", "特效(可选)", "str", default="", picker="model"),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_remove_buff",
        title="移除 Buff (Remove Buff)",
        category="unit",
        description="从单位身上移除指定 buff_id 的 Buff。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("buff_id", "Buff ID", "str", default="bp_slow"),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_knockback_unit",
        title="击退/冲锋位移 (Knockback)",
        category="unit",
        description="调用 core.terrain.knockback_unit 安全平滑击退单位（撞墙自动停止）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("angle_deg", "方向角度(度)", "float", default=0.0),
            PinDef("distance", "位移距离", "float", default=280.0),
            PinDef("duration_ms", "耗时(ms)", "int", default=300),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_launch_missile",
        title="发射直线弹道 (Launch Missile)",
        category="unit",
        description="发射直线飞行投射物，命中敌方单位时自动执行「命中时」分支。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("source", "发射单位", "unit"),
            PinDef("target_x", "目标 X", "float", default=0.0),
            PinDef("target_y", "目标 Y", "float", default=0.0),
            PinDef("speed", "飞行速度", "float", default=900.0),
            PinDef("radius", "碰撞半径", "float", default=85.0),
            PinDef("max_distance", "最大射程", "float", default=900.0),
            PinDef("pierce", "穿透数量", "int", default=1),
            PinDef("model", "弹道模型", "str", default=r"Abilities\Weapons\FireBallMissile\FireBallMissile.mdl", picker="model"),
        ),
        outputs=(
            _exec_out("then", "发射后"),
            _exec_out("on_hit", "命中单位时"),
            PinDef("hit_unit", "命中单位", "unit"),
        ),
    ),
    NodeDef(
        node_type="act_heal_unit",
        title="治疗单位 (Heal Unit)",
        category="unit",
        description="恢复单位生命值（不超过生命上限）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("amount", "治疗量", "float", default=100.0),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_kill_unit",
        title="击杀单位 (Kill Unit)",
        category="unit",
        description="调用 unit.kill(killer) 触发逻辑/原生击杀。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("killer", "击杀者(可选)", "unit"),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_remove_unit",
        title="移除单位 (Remove Unit)",
        category="unit",
        description="直接销毁并移除单位（不触发死亡动画）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_move_unit",
        title="移动单位坐标 (Move Unit)",
        category="unit",
        description="瞬间移动单位到 (x, y) 坐标。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("x", "X 坐标", "float", default=0.0),
            PinDef("y", "Y 坐标", "float", default=0.0),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_issue_point_order",
        title="命令移动/进攻 (Point Order)",
        category="unit",
        description="向单位下达移动、攻击移动或巡逻到目标坐标的命令。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("order", "命令", "str", default="attack", choices=("attack", "move", "patrol")),
            PinDef("x", "目标 X", "float", default=0.0),
            PinDef("y", "目标 Y", "float", default=0.0),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_set_unit_attr",
        title="修改单位属性 (Modify Attr)",
        category="unit",
        description="增加或直接设置单位统一属性（如 攻击、护甲、生命上限、暴击率 等）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef(
                "attr_name",
                "属性名",
                "str",
                default="攻击",
                choices=(
                    "攻击", "护甲", "移速", "生命", "生命上限", "魔法", "魔法上限",
                    "物理暴击率", "魔法暴击率", "物理伤害加成", "魔法伤害加成",
                    "物理抗性", "魔法抗性", "吸血", "反伤", "护盾", "护甲穿透", "冷却缩减",
                ),
            ),
            PinDef("mode", "模式", "str", default="add", choices=("add", "set")),
            PinDef("value", "数值", "float", default=10.0),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_add_ability",
        title="添加技能 (Add Ability)",
        category="unit",
        description="为单位添加指定四字码技能并可设置等级。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("ability_id", "技能ID", "str", default="A000", picker="ability_id"),
            PinDef("level", "等级", "int", default=1),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_set_unit_anim",
        title="播放单位动画 (Play Anim)",
        category="unit",
        description="让单位播放指定动作名（如 attack / spell / stand / death）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("anim", "动画名", "str", default="spell"),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_revive_unit",
        title="逻辑复活单位 (Revive Unit)",
        category="unit",
        description="从假死状态恢复单位存活并传送到指定位置。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("x", "X 坐标", "float", default=0.0),
            PinDef("y", "Y 坐标", "float", default=0.0),
            PinDef("hp_ratio", "血量比例", "float", default=1.0),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_create_item",
        title="坐标创建物品 (Create Item)",
        category="unit",
        description="在指定坐标 (x, y) 掉落一件四字码物品（支持从地图物品物编选取）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("item_id", "物品 ID", "str", default="afac", picker="item_id"),
            PinDef("x", "X 坐标", "float", default=0.0),
            PinDef("y", "Y 坐标", "float", default=0.0),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("item", "物品句柄", "any"),
        ),
    ),
    NodeDef(
        node_type="act_give_item",
        title="给予单位物品 (Give Item)",
        category="unit",
        description="直接为单位（英雄）添加一件四字码物品到背包。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("item_id", "物品 ID", "str", default="afac", picker="item_id"),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("item", "物品句柄", "any"),
        ),
    ),

    # ==================== 👑 玩家与视听反馈 (Player & Feedback) ====================
    NodeDef(
        node_type="act_send_msg",
        title="发送屏幕消息 (Send Message)",
        category="player",
        description="向指定玩家（未连接则向本地玩家）显示屏幕提示消息。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("player", "目标玩家(空=本地)", "player"),
            PinDef("text", "消息内容", "str", default="欢迎来到魔兽 Python 地图！"),
            PinDef("duration", "持续秒数", "float", default=8.0),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_add_gold",
        title="增减玩家金币 (Add Gold)",
        category="player",
        description="为指定玩家增加或扣除金币（负数表示扣除）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("player", "目标玩家", "player"),
            PinDef("delta", "金币变化", "int", default=100),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("new_gold", "当前金币", "int"),
        ),
    ),
    NodeDef(
        node_type="act_add_lumber",
        title="增减玩家木材 (Add Lumber)",
        category="player",
        description="为指定玩家增加或扣除木材（负数表示扣除）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("player", "目标玩家", "player"),
            PinDef("delta", "木材变化", "int", default=10),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("new_lumber", "当前木材", "int"),
        ),
    ),
    NodeDef(
        node_type="act_floating_text",
        title="单位头顶飘字 (Floating Text)",
        category="player",
        description="使用 core.floating_text 在单位头顶生成联机安全的飘字。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("text", "文本", "str", default="+100g"),
            PinDef(
                "style",
                "样式",
                "str",
                default="gold",
                choices=("gold", "info", "heal", "crit", "physical", "magical", "pure", "lumber"),
            ),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_play_effect",
        title="坐标播放特效 (Play Effect)",
        category="player",
        description="在坐标 (x, y) 播放一次特效并自动销毁。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("model", "特效路径", "str", default=r"Abilities\Spells\Human\ThunderClap\ThunderClapCaster.mdl", picker="model"),
            PinDef("x", "X 坐标", "float", default=0.0),
            PinDef("y", "Y 坐标", "float", default=0.0),
            PinDef("duration_ms", "持续(ms)", "int", default=1200),
            PinDef("scale", "缩放", "float", default=1.0),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_play_effect_unit",
        title="单位绑定特效 (Effect On Unit)",
        category="player",
        description="在单位挂点上播放特效并自动释放。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("unit", "目标单位", "unit"),
            PinDef("model", "特效路径", "str", default=r"Abilities\Spells\Items\AIlm\AIlmTarget.mdl", picker="model"),
            PinDef("attach", "挂点", "str", default="origin", choices=("origin", "overhead", "chest", "head", "hand left", "hand right", "weapon")),
            PinDef("duration_ms", "持续(ms)", "int", default=1200),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_play_sound",
        title="播放音效 (Play Sound)",
        category="player",
        description="使用 core.audio 播放 2D 界面音效。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("path", "音效路径", "str", default=r"Sound\Interface\GoodJob.wav", picker="sound"),
            PinDef("volume", "音量(0-127)", "int", default=100),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_camera_shake",
        title="屏幕震动 (Camera Shake)",
        category="player",
        description="使用 core.camera.shake 触发本地安全屏幕震动。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("intensity", "震幅", "float", default=16.0),
            PinDef("duration_ms", "持续(ms)", "int", default=400),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_camera_pan",
        title="平滑运镜 (Camera Pan)",
        category="player",
        description="使用 core.camera.smooth_to 将镜头平滑移动到目标坐标。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("x", "目标 X", "float", default=0.0),
            PinDef("y", "目标 Y", "float", default=0.0),
            PinDef("duration_ms", "时长(ms)", "int", default=600),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_emit_event",
        title="广播自定义事件 (Bus Emit)",
        category="player",
        description="向全局事件总线 core.bus 广播自定义事件。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("event_name", "事件名", "str", default="custom:event"),
            PinDef("arg0", "参数 0", "any"),
            PinDef("arg1", "参数 1", "any"),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_log_info",
        title="输出日志 (Log Info)",
        category="player",
        description="使用 core.log_info 打印调试信息。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("text", "日志内容", "str", default="触发器已执行"),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_custom_python",
        title="自定义 Python 代码",
        category="player",
        description="内嵌任意 Python 语句（可用变量 val 读取输入，给 result 赋值输出）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("val", "输入 val", "any"),
            PinDef("code", "Python 代码", "str", default="result = val", picker="multiline"),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("result", "输出 result", "any"),
        ),
    ),

    # ==================== 🔍 属性与空间查询 (Query / Pure) ====================
    NodeDef(
        node_type="get_player_by_id",
        title="获取玩家 (Player.get)",
        category="query",
        description="按槽位编号（0 = 玩家1/红）获取 Player 对象。",
        inputs=(PinDef("player_id", "玩家编号(0-15)", "int", default=0),),
        outputs=(PinDef("player", "玩家", "player"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_unit_owner",
        title="单位所属玩家 (Unit Owner)",
        category="query",
        description="获取单位的归属玩家 unit.owner。",
        inputs=(PinDef("unit", "单位", "unit"),),
        outputs=(PinDef("player", "所属玩家", "player"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_unit_pos",
        title="单位坐标 (Unit Position)",
        category="query",
        description="获取单位当前 X、Y 与 (x, y) 坐标元组。",
        inputs=(PinDef("unit", "单位", "unit"),),
        outputs=(
            PinDef("x", "X", "float"),
            PinDef("y", "Y", "float"),
            PinDef("point", "坐标", "point"),
        ),
        pure=True,
    ),
    NodeDef(
        node_type="get_unit_type",
        title="单位四字码 (Unit Type)",
        category="query",
        description="读取单位物编四字码字符串（如 'hfoo'）。",
        inputs=(PinDef("unit", "单位", "unit"),),
        outputs=(PinDef("type_code", "四字码", "str"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_unit_attr",
        title="读取单位属性 (Get Attr)",
        category="query",
        description="读取单位统一属性数值（生命、生命上限、攻击、护甲等）。",
        inputs=(
            PinDef("unit", "单位", "unit"),
            PinDef(
                "attr_name",
                "属性名",
                "str",
                default="生命",
                choices=(
                    "生命", "生命上限", "魔法", "魔法上限", "攻击", "护甲", "移速",
                    "物理暴击率", "魔法暴击率", "物理伤害加成", "魔法伤害加成",
                    "物理抗性", "魔法抗性", "吸血", "反伤", "护盾", "护甲穿透", "冷却缩减",
                ),
            ),
        ),
        outputs=(PinDef("value", "属性值", "float"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_unit_alive",
        title="单位是否存活 (Is Alive)",
        category="query",
        description="判断单位非空且处于逻辑存活状态。",
        inputs=(PinDef("unit", "单位", "unit"),),
        outputs=(PinDef("alive", "存活", "bool"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_has_buff",
        title="是否拥有 Buff (Has Buff)",
        category="query",
        description="检查单位当前是否挂载了指定 buff_id。",
        inputs=(
            PinDef("unit", "单位", "unit"),
            PinDef("buff_id", "Buff ID", "str", default="bp_slow"),
        ),
        outputs=(PinDef("has", "拥有", "bool"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_is_enemy",
        title="判断敌我 (Is Enemy)",
        category="query",
        description="判断单位 A 与单位 B 是否为敌对关系。",
        inputs=(
            PinDef("unit_a", "单位 A", "unit"),
            PinDef("unit_b", "单位 B", "unit"),
        ),
        outputs=(PinDef("is_enemy", "是敌人", "bool"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_player_gold",
        title="玩家金币 (Player Gold)",
        category="query",
        description="读取玩家当前金币数。",
        inputs=(PinDef("player", "玩家", "player"),),
        outputs=(PinDef("gold", "金币", "int"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_player_name",
        title="玩家名称 (Player Name)",
        category="query",
        description="读取玩家显示名称。",
        inputs=(PinDef("player", "玩家", "player"),),
        outputs=(PinDef("name", "名称", "str"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_region_rect",
        title="地图区域坐标 (Map Region)",
        category="query",
        description="输出地图区域的中心点与同步随机点（支持从 war3map.w3r 选择）。",
        inputs=(
            PinDef("region_name", "区域名", "str", default="spawn_area", picker="region"),
            PinDef("min_x", "最小 X", "float", default=-256.0),
            PinDef("min_y", "最小 Y", "float", default=-256.0),
            PinDef("max_x", "最大 X", "float", default=256.0),
            PinDef("max_y", "最大 Y", "float", default=256.0),
        ),
        outputs=(
            PinDef("center_x", "中心 X", "float"),
            PinDef("center_y", "中心 Y", "float"),
            PinDef("rand_x", "随机 X", "float"),
            PinDef("rand_y", "随机 Y", "float"),
        ),
        pure=True,
    ),
    NodeDef(
        node_type="make_point",
        title="构造坐标 (Make Point)",
        category="query",
        description="将 X、Y 数值组合为坐标元组 (x, y)。",
        inputs=(
            PinDef("x", "X", "float", default=0.0),
            PinDef("y", "Y", "float", default=0.0),
        ),
        outputs=(PinDef("point", "坐标", "point"),),
        pure=True,
    ),
    NodeDef(
        node_type="break_point",
        title="拆分坐标 (Break Point)",
        category="query",
        description="将坐标元组 (x, y) 拆分为 X 与 Y。",
        inputs=(PinDef("point", "坐标", "point"),),
        outputs=(
            PinDef("x", "X", "float"),
            PinDef("y", "Y", "float"),
        ),
        pure=True,
    ),

    # ==================== 🧮 数学与逻辑 (Math & Logic / Pure) ====================
    NodeDef(
        node_type="math_op",
        title="数学运算 (Math Op)",
        category="math",
        description="对 A 和 B 执行加减乘除/取模/最大最小值运算。",
        inputs=(
            PinDef("a", "A", "float", default=0.0),
            PinDef("op", "运算符", "str", default="+", choices=("+", "-", "*", "/", "%", "min", "max")),
            PinDef("b", "B", "float", default=1.0),
        ),
        outputs=(PinDef("result", "结果", "float"),),
        pure=True,
    ),
    NodeDef(
        node_type="math_distance",
        title="两点距离 (Distance)",
        category="math",
        description="计算 (x1, y1) 到 (x2, y2) 的欧几里得距离。",
        inputs=(
            PinDef("x1", "X1", "float", default=0.0),
            PinDef("y1", "Y1", "float", default=0.0),
            PinDef("x2", "X2", "float", default=0.0),
            PinDef("y2", "Y2", "float", default=0.0),
        ),
        outputs=(PinDef("dist", "距离", "float"),),
        pure=True,
    ),
    NodeDef(
        node_type="math_angle",
        title="两点夹角 (Angle Deg)",
        category="math",
        description="计算从 (x1, y1) 指向 (x2, y2) 的角度（0~360 度，适用于击退/朝向）。",
        inputs=(
            PinDef("x1", "起点 X", "float", default=0.0),
            PinDef("y1", "起点 Y", "float", default=0.0),
            PinDef("x2", "终点 X", "float", default=100.0),
            PinDef("y2", "终点 Y", "float", default=0.0),
        ),
        outputs=(PinDef("angle_deg", "角度(度)", "float"),),
        pure=True,
    ),
    NodeDef(
        node_type="math_random_int",
        title="随机整数 (Rand Int)",
        category="math",
        description="联机同步随机整数 core.rand_int(lo, hi)。",
        inputs=(
            PinDef("lo", "最小值", "int", default=1),
            PinDef("hi", "最大值", "int", default=100),
        ),
        outputs=(PinDef("value", "随机值", "int"),),
        pure=True,
    ),
    NodeDef(
        node_type="math_random_float",
        title="随机实数 (Rand Float)",
        category="math",
        description="联机同步随机实数 core.rand_float(lo, hi)。",
        inputs=(
            PinDef("lo", "最小值", "float", default=0.0),
            PinDef("hi", "最大值", "float", default=1.0),
        ),
        outputs=(PinDef("value", "随机值", "float"),),
        pure=True,
    ),
    NodeDef(
        node_type="logic_compare",
        title="值比较 (Compare)",
        category="math",
        description="比较 A 与 B（支持 ==, !=, >, >=, <, <=）。",
        inputs=(
            PinDef("a", "A", "any", default=0),
            PinDef("op", "比较符", "str", default="==", choices=("==", "!=", ">", ">=", "<", "<=")),
            PinDef("b", "B", "any", default=0),
        ),
        outputs=(PinDef("result", "结果", "bool"),),
        pure=True,
    ),
    NodeDef(
        node_type="logic_bool_op",
        title="布尔逻辑 (And / Or / Not)",
        category="math",
        description="对布尔值执行与(and)、或(or)、非(not)运算。",
        inputs=(
            PinDef("a", "A", "bool", default=True),
            PinDef("op", "逻辑符", "str", default="and", choices=("and", "or", "not")),
            PinDef("b", "B", "bool", default=True),
        ),
        outputs=(PinDef("result", "结果", "bool"),),
        pure=True,
    ),
    NodeDef(
        node_type="str_format",
        title="文本格式化 (Format String)",
        category="math",
        description="用模板字符串格式化文本（使用 {a}、{b} 占位符）。",
        inputs=(
            PinDef("template", "模板", "str", default="{a}: {b}"),
            PinDef("a", "参数 a", "any", default=""),
            PinDef("b", "参数 b", "any", default=""),
        ),
        outputs=(PinDef("text", "结果文本", "str"),),
        pure=True,
    ),
    NodeDef(
        node_type="str_match",
        title="字符串匹配 (String Match)",
        category="math",
        description="检查文本是否包含、以指定前缀开头或完全等于子串。",
        inputs=(
            PinDef("text", "原文本", "str", default=""),
            PinDef("mode", "模式", "str", default="startswith", choices=("startswith", "contains", "equals", "endswith")),
            PinDef("pattern", "目标子串", "str", default="-gold"),
        ),
        outputs=(PinDef("matched", "是否匹配", "bool"),),
        pure=True,
    ),
    NodeDef(
        node_type="const_value",
        title="常量 (Constant)",
        category="math",
        description="提供一个固定常量值，便于多处复用。",
        inputs=(
            PinDef("val_type", "类型", "str", default="int", choices=("int", "float", "str", "bool")),
            PinDef("value", "值", "str", default="100"),
        ),
        outputs=(PinDef("out", "值", "any"),),
        pure=True,
    ),
    NodeDef(
        node_type="war3_const",
        title="🏷 魔兽原生常量 / 枚举",
        category="query",
        description="选择任意魔兽3原生 JASS 常量或枚举值（如 UNIT_STATE_LIFE / ATTACK_TYPE_HERO / DAMAGE_TYPE_MAGIC / PLAYER_STATE_RESOURCE_GOLD），编译为 jvars.<常量>。",
        inputs=(
            PinDef("const_name", "常量名", "any", default="UNIT_STATE_LIFE", picker="war3_enum:all"),
        ),
        outputs=(PinDef("value", "常量值", "any"),),
        pure=True,
    ),
    NodeDef(
        node_type="math_select",
        title="条件选择 (Select)",
        category="math",
        description="UE5 三元选择：条件为 True 输出值 A，否则输出值 B。",
        inputs=(
            PinDef("condition", "条件", "bool", default=True),
            PinDef("a", "True 值", "any", default=1),
            PinDef("b", "False 值", "any", default=0),
        ),
        outputs=(PinDef("result", "输出", "any"),),
        pure=True,
    ),
    NodeDef(
        node_type="math_clamp",
        title="数值钳制 (Clamp)",
        category="math",
        description="将数值限制在 [最小值, 最大值] 区间内。",
        inputs=(
            PinDef("value", "输入值", "float", default=50.0),
            PinDef("min_val", "最小值", "float", default=0.0),
            PinDef("max_val", "最大值", "float", default=100.0),
        ),
        outputs=(PinDef("result", "结果", "float"),),
        pure=True,
    ),
    NodeDef(
        node_type="math_lerp",
        title="线性插值 (Lerp)",
        category="math",
        description="按比例 alpha (0~1) 在 A 与 B 之间线性插值。",
        inputs=(
            PinDef("a", "起点 A", "float", default=0.0),
            PinDef("b", "终点 B", "float", default=100.0),
            PinDef("alpha", "比例 Alpha", "float", default=0.5),
        ),
        outputs=(PinDef("result", "结果", "float"),),
        pure=True,
    ),

    # ==================== 🎨 界面交互 (UI 设计器联动) ====================
    NodeDef(
        node_type="event_ui_sync_click",
        title="UI 联机点击 (UI Sync Click)",
        category="event",
        description="监听 UI 设计器中设为「联机同步点击 (sync)」的按钮点击事件，自动经 ui_sync 广播，全员同步防掉线。",
        inputs=(
            PinDef("sync_key", "同步事件键", "str", default="ui:sync_click", picker="ui_sync_action"),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("player", "点击玩家", "player"),
            PinDef("data", "附带参数", "any"),
            PinDef("key", "事件键", "str"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="event_ui_action",
        title="UI 本地交互 (UI Local Action)",
        category="event",
        description="监听 UI 设计器按钮/滑块/复选框/输入框的本地 ImGui 事件（仅限本地界面切换/音效等纯表现；修改同步游戏状态请用「UI 联机点击」）。",
        inputs=(
            PinDef("action", "交互事件名", "str", default="ui:confirm", picker="ui_action"),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("action", "实际事件", "str"),
            PinDef("value", "附带值", "str"),
        ),
        is_event=True,
    ),
    NodeDef(
        node_type="act_ui_open_layout",
        title="显示/加载 UI 布局 (Open UI)",
        category="ui",
        description="加载并显示 UI 设计器制作的 .ui.json 布局（自动复用同名存活实例，支持 15679 局内热刷新）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("layout_id", "UI 布局 ID", "str", default="hud", picker="ui_layout"),
            PinDef("visible", "立即显示", "bool", default=True),
            PinDef("init_key", "初始数据键(可选)", "str", default="", picker="ui_data_key"),
            PinDef("init_val", "初始数据值", "any", default=""),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_ui_close_layout",
        title="隐藏 UI 布局 (Close UI)",
        category="ui",
        description="隐藏指定 ID 的 .ui.json 界面（保留数据与回调，可随时再次显示）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("layout_id", "UI 布局 ID", "str", default="hud", picker="ui_layout"),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_ui_toggle_layout",
        title="切换 UI 显隐 (Toggle UI)",
        category="ui",
        description="若指定 UI 布局当前显示则隐藏，否则自动加载并显示；输出切换后的可见状态。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("layout_id", "UI 布局 ID", "str", default="shop", picker="ui_layout"),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("is_open", "是否打开", "bool"),
        ),
    ),
    NodeDef(
        node_type="act_ui_set_data",
        title="更新 UI 数据 (Set UI Data)",
        category="ui",
        description="更新 .ui.json 中 {{key}} 文本、血条/进度条 bind_key、贴图或 visible_key 显隐数据并立即刷新。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("layout_id", "UI 布局 ID", "str", default="hud", picker="ui_layout"),
            PinDef("key", "数据键", "str", default="title", picker="ui_data_key"),
            PinDef("value", "数值/文本", "any", default=""),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_ui_set_data_batch",
        title="批量更新 UI 数据 (Batch UI Data)",
        category="ui",
        description="单次合并更新最多 4 个 UI 绑定键并一次性刷新渲染，适合波次/血量/金币等高频 HUD 同步。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("layout_id", "UI 布局 ID", "str", default="hud", picker="ui_layout"),
            PinDef("k1", "键 1", "str", default="", picker="ui_data_key"),
            PinDef("v1", "值 1", "any", default=""),
            PinDef("k2", "键 2", "str", default="", picker="ui_data_key"),
            PinDef("v2", "值 2", "any", default=""),
            PinDef("k3", "键 3", "str", default="", picker="ui_data_key"),
            PinDef("v3", "值 3", "any", default=""),
            PinDef("k4", "键 4", "str", default="", picker="ui_data_key"),
            PinDef("v4", "值 4", "any", default=""),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_ui_emit_sync_click",
        title="广播 UI 联机点击 (Emit UI Sync)",
        category="ui",
        description="主动向全员广播一次 ui_sync.emit_click 同步事件（适合把本地按钮/快捷键转为联机安全操作）。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("sync_key", "同步事件键", "str", default="ui:sync_click", picker="ui_sync_action"),
            PinDef("payload", "附带参数", "any", default=""),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_ui_screen_flash",
        title="UI 屏幕闪光/预警 (Screen Flash)",
        category="ui",
        description="调用 war3_imgui 触发全屏闪光 (flash) 或四边红框预警暗角 (vignette)。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("color", "RGBA 颜色", "str", default="#FF303088"),
            PinDef("duration", "持续秒数", "float", default=0.45),
            PinDef("mode", "特效模式", "str", default="vignette", choices=("vignette", "flash")),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="act_ui_hide_native",
        title="隐藏魔兽原生界面 (Hide Native UI)",
        category="ui",
        description="隐藏魔兽 3 原生底部黑框/菜单栏，为自定义 ImGui HUD 腾出全屏空间。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("keep_minimap", "保留小地图", "bool", default=True),
        ),
        outputs=(_exec_out("then", ""),),
    ),
    NodeDef(
        node_type="get_ui_layout_visible",
        title="UI 布局是否显示 (Is UI Open)",
        category="ui",
        description="查询指定 ID 的 .ui.json 界面当前是否处于可见状态。",
        inputs=(
            PinDef("layout_id", "UI 布局 ID", "str", default="hud", picker="ui_layout"),
        ),
        outputs=(PinDef("visible", "是否显示", "bool"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_ui_data_value",
        title="读取 UI 绑定数据 (Get UI Data)",
        category="ui",
        description="读取指定 UI 布局当前保存的某个数据键的值。",
        inputs=(
            PinDef("layout_id", "UI 布局 ID", "str", default="hud", picker="ui_layout"),
            PinDef("key", "数据键", "str", default="title", picker="ui_data_key"),
            PinDef("default_val", "默认值", "any", default=""),
        ),
        outputs=(PinDef("value", "当前值", "any"),),
        pure=True,
    ),
    NodeDef(
        node_type="get_data_table_value",
        title="读取策划配表 (Read Data Table)",
        category="query",
        description="从项目 tables/ 编译生成的 src/data 配表中按键与列名读取数值/文本。",
        inputs=(
            PinDef("table_name", "配表名", "str", default="units", picker="data_table"),
            PinDef("row_key", "主键 ID", "str", default="1"),
            PinDef("field_name", "列名", "str", default="name"),
            PinDef("default_val", "默认值", "any", default=""),
        ),
        outputs=(PinDef("value", "字段值", "any"),),
        pure=True,
    ),

    # ==================== 📦 变量 (Variables) ====================
    NodeDef(
        node_type="var_get",
        title="读取变量 (Get Var)",
        category="variable",
        description="读取当前蓝图定义的模块级变量。",
        inputs=(PinDef("var_name", "变量名", "str", default="counter", picker="variable"),),
        outputs=(PinDef("value", "值", "any"),),
        pure=True,
    ),
    NodeDef(
        node_type="var_set",
        title="设置变量 (Set Var)",
        category="variable",
        description="修改当前蓝图定义的模块级变量并输出新值。",
        inputs=(
            _exec_in("exec", ""),
            PinDef("var_name", "变量名", "str", default="counter", picker="variable"),
            PinDef("value", "新值", "any", default=0),
        ),
        outputs=(
            _exec_out("then", ""),
            PinDef("out", "当前值", "any"),
        ),
    ),
)

NODE_DEFS: Dict[str, NodeDef] = {nd.node_type: nd for nd in NODE_DEFS_LIST}


def get_node_def(
    node_type: str,
    *,
    embedded_custom_specs: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Optional[NodeDef]:
    nd = NODE_DEFS.get(node_type)
    if nd is not None:
        return nd
    from .catalog import resolve_any_node_def

    return resolve_any_node_def(node_type, embedded_custom_specs=embedded_custom_specs)


def get_nodes_by_category() -> Dict[str, List[NodeDef]]:
    groups: Dict[str, List[NodeDef]] = {k: [] for k in CATEGORY_ORDER}
    for nd in NODE_DEFS_LIST:
        groups.setdefault(nd.category, []).append(nd)
    return groups


def find_compatible_pin(node_def: NodeDef, *, source_pin_type: str, source_is_input: bool) -> Optional[PinDef]:
    """根据拖出引脚的方向与类型，在目标节点中寻找首个可自动连接的兼容引脚。"""
    candidates = node_def.outputs if source_is_input else node_def.inputs
    for p in candidates:
        if source_is_input:
            if is_pin_type_compatible(p.pin_type, source_pin_type):
                return p
        else:
            if is_pin_type_compatible(source_pin_type, p.pin_type):
                return p
    return None


def new_uid(prefix: str = "n") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def make_node_instance(
    node_type: str,
    x: float = 0.0,
    y: float = 0.0,
    *,
    node_id: Optional[str] = None,
    values: Optional[Dict[str, Any]] = None,
    title: str = "",
    comment: str = "",
    embedded_custom_specs: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    nd = get_node_def(node_type, embedded_custom_specs=embedded_custom_specs)
    defaults: Dict[str, Any] = {}
    if nd is not None:
        for p in nd.inputs:
            if p.pin_type != "exec" and p.default is not None:
                defaults[p.name] = copy.deepcopy(p.default)
    if values:
        defaults.update(copy.deepcopy(values))
    return {
        "id": node_id or new_uid("n"),
        "type": node_type,
        "x": round(float(x), 1),
        "y": round(float(y), 1),
        "title": title,
        "comment": comment,
        "values": defaults,
    }


def make_edge_instance(
    from_node: str,
    from_pin: str,
    to_node: str,
    to_pin: str,
    *,
    edge_id: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "id": edge_id or new_uid("e"),
        "from_node": from_node,
        "from_pin": from_pin,
        "to_node": to_node,
        "to_pin": to_pin,
    }


def make_comment_instance(
    title: str = "逻辑分组",
    x: float = 0.0,
    y: float = 0.0,
    w: float = 420.0,
    h: float = 260.0,
    *,
    color: str = "#3B82F6",
    comment_id: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "id": comment_id or new_uid("c"),
        "title": str(title or "逻辑分组"),
        "x": round(float(x), 1),
        "y": round(float(y), 1),
        "w": max(160.0, round(float(w), 1)),
        "h": max(100.0, round(float(h), 1)),
        "color": str(color or "#3B82F6"),
    }


# ---------------------------------------------------------------------------
# 内置蓝图模板
# ---------------------------------------------------------------------------

BUILTIN_BLUEPRINT_TEMPLATES: Dict[str, Dict[str, str]] = {
    "blank": {
        "name": "空白触发器",
        "desc": "仅包含「地图开始」事件节点，自由搭建逻辑。",
    },
    "kill_reward": {
        "name": "击杀奖励触发器",
        "desc": "单位被击杀 → 判断击杀者存活 → 给所属玩家加 50 金币 + 头顶飘字。",
    },
    "wave_spawn": {
        "name": "定时波次刷怪",
        "desc": "每 10 秒波次 +1 → 循环创建 3 只步兵 → 播报波次信息。",
    },
    "aoe_frost_nova": {
        "name": "AOE 技能：寒冰新星",
        "desc": "自定义技能事件 → 屏幕震动 + 范围特效 → 选取 450 范围内敌军 → 魔法伤害 + 减速 Buff + 击退。",
    },
    "region_trap": {
        "name": "区域爆炸陷阱",
        "desc": "单位进入矩形区域 → 播放特效 + 扣血治疗/伤害 + 头顶警告飘字。",
    },
    "chat_gold": {
        "name": "聊天命令测试 (-gold)",
        "desc": "玩家输入 -gold → 增加 1000 金币并发送屏幕提示。",
    },
    "ui_hud_shop": {
        "name": "UI 联动：HUD 与联机商店按钮",
        "desc": "开局显示 HUD 布局 → 监听 UI 设计器联机按钮点击 → 发金币并实时刷新 HUD 数据。",
    },
}


def create_blueprint_template(
    template_key: str,
    bp_id: str = "my_trigger",
    name: str = "新建蓝图触发器",
) -> Dict[str, Any]:
    base: Dict[str, Any] = {
        "schema_version": BLUEPRINT_SCHEMA_VERSION,
        "id": bp_id,
        "name": name,
        "description": "",
        "auto_register": True,
        "variables": [],
        "nodes": [],
        "edges": [],
        "comments": [],
    }

    if template_key == "kill_reward":
        base["description"] = "击杀敌人奖励金币并显示头顶飘字"
        base["variables"] = [
            {"name": "reward_gold", "type": "int", "default": 50},
        ]
        n_evt = make_node_instance("event_unit_killed", 40, 120, node_id="n_evt")
        n_alive = make_node_instance("get_unit_alive", 300, 260, node_id="n_alive")
        n_branch = make_node_instance("flow_branch", 540, 120, node_id="n_branch")
        n_owner = make_node_instance("get_unit_owner", 540, 310, node_id="n_owner")
        n_var = make_node_instance("var_get", 540, 440, node_id="n_var", values={"var_name": "reward_gold"})
        n_gold = make_node_instance("act_add_gold", 820, 110, node_id="n_gold")
        n_fmt = make_node_instance("str_format", 820, 340, node_id="n_fmt", values={"template": "+{a}g"})
        n_ft = make_node_instance("act_floating_text", 1120, 110, node_id="n_ft", values={"style": "gold"})
        base["nodes"] = [n_evt, n_alive, n_branch, n_owner, n_var, n_gold, n_fmt, n_ft]
        base["edges"] = [
            make_edge_instance("n_evt", "then", "n_branch", "exec"),
            make_edge_instance("n_evt", "killer", "n_alive", "unit"),
            make_edge_instance("n_alive", "alive", "n_branch", "condition"),
            make_edge_instance("n_evt", "killer", "n_owner", "unit"),
            make_edge_instance("n_branch", "true", "n_gold", "exec"),
            make_edge_instance("n_owner", "player", "n_gold", "player"),
            make_edge_instance("n_var", "value", "n_gold", "delta"),
            make_edge_instance("n_gold", "then", "n_ft", "exec"),
            make_edge_instance("n_evt", "victim", "n_ft", "unit"),
            make_edge_instance("n_var", "value", "n_fmt", "a"),
            make_edge_instance("n_fmt", "text", "n_ft", "text"),
        ]
        return normalize_blueprint_doc(base)

    if template_key == "wave_spawn":
        base["description"] = "每 10 秒刷出一波小怪并递增波次计数"
        base["variables"] = [
            {"name": "wave_no", "type": "int", "default": 0},
        ]
        n_timer = make_node_instance("event_timer_loop", 40, 120, node_id="n_timer", values={"interval_ms": 10000})
        n_get = make_node_instance("var_get", 40, 310, node_id="n_get", values={"var_name": "wave_no"})
        n_add = make_node_instance("math_op", 260, 310, node_id="n_add", values={"op": "+", "b": 1})
        n_set = make_node_instance("var_set", 320, 120, node_id="n_set", values={"var_name": "wave_no"})
        n_loop = make_node_instance("flow_for_loop", 600, 120, node_id="n_loop", values={"start": 1, "end": 3})
        n_p = make_node_instance("get_player_by_id", 600, 350, node_id="n_p", values={"player_id": 11})
        n_spawn = make_node_instance("act_create_unit", 900, 80, node_id="n_spawn", values={"unit_id": "hfoo", "x": 0.0, "y": 0.0})
        n_fmt = make_node_instance("str_format", 900, 370, node_id="n_fmt", values={"template": "|cffffcc00第 {a} 波敌人已来袭！|r"})
        n_msg = make_node_instance("act_send_msg", 1200, 260, node_id="n_msg", values={"duration": 6.0})
        base["nodes"] = [n_timer, n_get, n_add, n_set, n_loop, n_p, n_spawn, n_fmt, n_msg]
        base["edges"] = [
            make_edge_instance("n_timer", "then", "n_set", "exec"),
            make_edge_instance("n_get", "value", "n_add", "a"),
            make_edge_instance("n_add", "result", "n_set", "value"),
            make_edge_instance("n_set", "then", "n_loop", "exec"),
            make_edge_instance("n_loop", "loop_body", "n_spawn", "exec"),
            make_edge_instance("n_p", "player", "n_spawn", "player"),
            make_edge_instance("n_loop", "completed", "n_msg", "exec"),
            make_edge_instance("n_set", "out", "n_fmt", "a"),
            make_edge_instance("n_fmt", "text", "n_msg", "text"),
        ]
        return normalize_blueprint_doc(base)

    if template_key == "aoe_frost_nova":
        base["description"] = "监听 skill:frost_nova(caster) 事件，范围震屏+魔法伤害+减速Buff+击退"
        n_evt = make_node_instance("event_bus_custom", 40, 120, node_id="n_evt", values={"event_name": "skill:frost_nova"})
        n_cpos = make_node_instance("get_unit_pos", 40, 310, node_id="n_cpos")
        n_shake = make_node_instance("act_camera_shake", 320, 100, node_id="n_shake", values={"intensity": 14.0, "duration_ms": 320})
        n_fx = make_node_instance(
            "act_play_effect",
            600,
            100,
            node_id="n_fx",
            values={"model": r"Abilities\Spells\Undead\FrostNova\FrostNovaTarget.mdl", "duration_ms": 1200, "scale": 1.6},
        )
        n_aoe = make_node_instance(
            "flow_for_units_in_circle",
            900,
            100,
            node_id="n_aoe",
            values={"radius": 450.0, "relation": "enemy"},
        )
        n_dmg = make_node_instance(
            "act_deal_damage",
            1220,
            60,
            node_id="n_dmg",
            values={"amount": 220.0, "kind": "MAGICAL", "can_crit": True},
        )
        n_buff = make_node_instance(
            "act_apply_buff",
            1520,
            60,
            node_id="n_buff",
            values={"buff_id": "frost_slow", "buff_name": "寒冰减速", "duration_ms": 3000, "polarity": "negative", "attr_name": "移速", "attr_val": -90.0},
        )
        n_tpos = make_node_instance("get_unit_pos", 1220, 320, node_id="n_tpos")
        n_ang = make_node_instance("math_angle", 1520, 360, node_id="n_ang")
        n_kb = make_node_instance("act_knockback_unit", 1820, 120, node_id="n_kb", values={"distance": 240.0, "duration_ms": 280})
        base["nodes"] = [n_evt, n_cpos, n_shake, n_fx, n_aoe, n_dmg, n_buff, n_tpos, n_ang, n_kb]
        base["comments"] = [
            make_comment_instance("① 施法前奏：震屏与寒冰特效", 12, 48, 840, 380, color="#06B6D4"),
            make_comment_instance("② 范围结算：选敌 → 伤害 → 减速 → 击退", 876, 12, 1200, 480, color="#3B82F6"),
        ]
        base["edges"] = [
            make_edge_instance("n_evt", "then", "n_shake", "exec"),
            make_edge_instance("n_evt", "arg0", "n_cpos", "unit"),
            make_edge_instance("n_shake", "then", "n_fx", "exec"),
            make_edge_instance("n_cpos", "x", "n_fx", "x"),
            make_edge_instance("n_cpos", "y", "n_fx", "y"),
            make_edge_instance("n_fx", "then", "n_aoe", "exec"),
            make_edge_instance("n_cpos", "x", "n_aoe", "x"),
            make_edge_instance("n_cpos", "y", "n_aoe", "y"),
            make_edge_instance("n_evt", "arg0", "n_aoe", "ref_unit"),
            make_edge_instance("n_aoe", "loop_body", "n_dmg", "exec"),
            make_edge_instance("n_evt", "arg0", "n_dmg", "source"),
            make_edge_instance("n_aoe", "unit", "n_dmg", "target"),
            make_edge_instance("n_dmg", "then", "n_buff", "exec"),
            make_edge_instance("n_aoe", "unit", "n_buff", "unit"),
            make_edge_instance("n_buff", "then", "n_kb", "exec"),
            make_edge_instance("n_aoe", "unit", "n_kb", "unit"),
            make_edge_instance("n_aoe", "unit", "n_tpos", "unit"),
            make_edge_instance("n_cpos", "x", "n_ang", "x1"),
            make_edge_instance("n_cpos", "y", "n_ang", "y1"),
            make_edge_instance("n_tpos", "x", "n_ang", "x2"),
            make_edge_instance("n_tpos", "y", "n_ang", "y2"),
            make_edge_instance("n_ang", "angle_deg", "n_kb", "angle_deg"),
        ]
        return normalize_blueprint_doc(base)

    if template_key == "region_trap":
        base["description"] = "单位踏入陷阱区域时爆炸并提示警告"
        n_reg = make_node_instance(
            "event_region_enter",
            40,
            120,
            node_id="n_reg",
            values={"region_name": "flame_trap", "min_x": -200.0, "min_y": -200.0, "max_x": 200.0, "max_y": 200.0, "poll_ms": 100},
        )
        n_pos = make_node_instance("get_unit_pos", 340, 320, node_id="n_pos")
        n_fx = make_node_instance(
            "act_play_effect",
            360,
            100,
            node_id="n_fx",
            values={"model": r"Objects\Spawnmodels\Other\NeutralBuildingExplosion\NeutralBuildingExplosion.mdl", "duration_ms": 1000, "scale": 1.2},
        )
        n_dmg = make_node_instance("act_deal_damage", 680, 100, node_id="n_dmg", values={"amount": 150.0, "kind": "PURE", "can_crit": False})
        n_ft = make_node_instance("act_floating_text", 980, 100, node_id="n_ft", values={"text": "触发火焰陷阱！", "style": "crit"})
        base["nodes"] = [n_reg, n_pos, n_fx, n_dmg, n_ft]
        base["edges"] = [
            make_edge_instance("n_reg", "then", "n_fx", "exec"),
            make_edge_instance("n_reg", "unit", "n_pos", "unit"),
            make_edge_instance("n_pos", "x", "n_fx", "x"),
            make_edge_instance("n_pos", "y", "n_fx", "y"),
            make_edge_instance("n_fx", "then", "n_dmg", "exec"),
            make_edge_instance("n_reg", "unit", "n_dmg", "source"),
            make_edge_instance("n_reg", "unit", "n_dmg", "target"),
            make_edge_instance("n_dmg", "then", "n_ft", "exec"),
            make_edge_instance("n_reg", "unit", "n_ft", "unit"),
        ]
        return normalize_blueprint_doc(base)

    if template_key == "chat_gold":
        base["description"] = "输入 -gold 获得测试金币"
        n_chat = make_node_instance("event_chat_cmd", 60, 140, node_id="n_chat", values={"keyword": "-gold", "exact": True})
        n_gold = make_node_instance("act_add_gold", 380, 140, node_id="n_gold", values={"delta": 1000})
        n_msg = make_node_instance("act_send_msg", 700, 140, node_id="n_msg", values={"text": "|cff00ff88已发放 1000 测试金币！|r", "duration": 6.0})
        base["nodes"] = [n_chat, n_gold, n_msg]
        base["edges"] = [
            make_edge_instance("n_chat", "then", "n_gold", "exec"),
            make_edge_instance("n_chat", "player", "n_gold", "player"),
            make_edge_instance("n_gold", "then", "n_msg", "exec"),
            make_edge_instance("n_chat", "player", "n_msg", "player"),
        ]
        return normalize_blueprint_doc(base)

    if template_key == "ui_hud_shop":
        base["description"] = "与 UI 设计器 (.ui.json) 双向联动：开局显示 HUD，点击联机按钮后奖励金币并实时刷新界面数据"
        base["variables"] = [
            {"name": "click_count", "type": "int", "default": 0},
        ]
        n_start = make_node_instance("event_game_start", 60, 80, node_id="n_start")
        n_open = make_node_instance(
            "act_ui_open_layout",
            340,
            80,
            node_id="n_open",
            values={"layout_id": "arena_hud", "visible": True, "init_key": "wave", "init_val": 1},
        )
        n_click = make_node_instance(
            "event_ui_sync_click",
            60,
            340,
            node_id="n_click",
            values={"sync_key": "ui:claim_bonus"},
        )
        n_var = make_node_instance("var_get", 120, 560, node_id="n_var", values={"var_name": "click_count"})
        n_add = make_node_instance("math_op", 360, 560, node_id="n_add", values={"op": "+", "b": 1})
        n_setv = make_node_instance("var_set", 380, 340, node_id="n_setv", values={"var_name": "click_count"})
        n_gold = make_node_instance("act_add_gold", 680, 340, node_id="n_gold", values={"delta": 100})
        n_upd = make_node_instance(
            "act_ui_set_data",
            980,
            340,
            node_id="n_upd",
            values={"layout_id": "arena_hud", "key": "kills"},
        )
        base["nodes"] = [n_start, n_open, n_click, n_var, n_add, n_setv, n_gold, n_upd]
        base["edges"] = [
            make_edge_instance("n_start", "then", "n_open", "exec"),
            make_edge_instance("n_click", "then", "n_setv", "exec"),
            make_edge_instance("n_var", "value", "n_add", "a"),
            make_edge_instance("n_add", "result", "n_setv", "value"),
            make_edge_instance("n_setv", "then", "n_gold", "exec"),
            make_edge_instance("n_click", "player", "n_gold", "player"),
            make_edge_instance("n_gold", "then", "n_upd", "exec"),
            make_edge_instance("n_setv", "out", "n_upd", "value"),
        ]
        return normalize_blueprint_doc(base)

    # blank
    n_start = make_node_instance("event_game_start", 80, 140, node_id="n_start")
    n_log = make_node_instance("act_log_info", 380, 140, node_id="n_log", values={"text": f"[蓝图] {name} 已启动"})
    base["nodes"] = [n_start, n_log]
    base["edges"] = [make_edge_instance("n_start", "then", "n_log", "exec")]
    return normalize_blueprint_doc(base)


# ---------------------------------------------------------------------------
# 文档规范化与读写
# ---------------------------------------------------------------------------

def sanitize_identifier(raw: str, fallback: str = "bp_trigger") -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in (raw or "").strip())
    cleaned = cleaned.strip("_")
    if not cleaned:
        return fallback
    if cleaned[0].isdigit():
        cleaned = f"bp_{cleaned}"
    if keyword.iskeyword(cleaned):
        cleaned = f"{cleaned}_val"
    return cleaned


def normalize_blueprint_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(doc if isinstance(doc, dict) else {})
    out["schema_version"] = BLUEPRINT_SCHEMA_VERSION
    out["id"] = sanitize_identifier(str(out.get("id") or "my_trigger"), "my_trigger")
    out["name"] = str(out.get("name") or out["id"]).strip() or out["id"]
    out["description"] = str(out.get("description") or "")
    out["auto_register"] = bool(out.get("auto_register", True))

    raw_vars = out.get("variables")
    norm_vars: List[Dict[str, Any]] = []
    seen_vars: set[str] = set()
    if isinstance(raw_vars, list):
        for v in raw_vars:
            if not isinstance(v, dict):
                continue
            vname = sanitize_identifier(str(v.get("name") or ""), "")
            if not vname or vname in seen_vars:
                continue
            seen_vars.add(vname)
            vtype = str(v.get("type") or "any")
            if vtype not in PIN_TYPE_META or vtype == "exec":
                vtype = "any"
            norm_vars.append({
                "name": vname,
                "type": vtype,
                "default": v.get("default"),
            })
    out["variables"] = norm_vars

    from .catalog import custom_node_spec_to_def, get_custom_node_spec

    embedded_custom: Dict[str, Dict[str, Any]] = {}
    raw_embedded = out.get("custom_node_defs")
    if isinstance(raw_embedded, dict):
        for k, sp in raw_embedded.items():
            if isinstance(sp, dict):
                _, _, norm_sp = custom_node_spec_to_def(sp)
                embedded_custom[norm_sp["node_type"]] = norm_sp

    raw_nodes = out.get("nodes")
    norm_nodes: List[Dict[str, Any]] = []
    valid_node_ids: set[str] = set()
    used_custom_types: set[str] = set()
    if isinstance(raw_nodes, list):
        for n in raw_nodes:
            if not isinstance(n, dict):
                continue
            ntype = str(n.get("type") or "")
            nd = get_node_def(ntype, embedded_custom_specs=embedded_custom)
            if nd is None:
                continue
            if ntype.startswith("custom_"):
                used_custom_types.add(ntype)
                live_sp = get_custom_node_spec(ntype)
                if live_sp is not None:
                    embedded_custom[ntype] = live_sp
            nid = str(n.get("id") or "").strip() or new_uid("n")
            if nid in valid_node_ids:
                nid = new_uid("n")
            valid_node_ids.add(nid)
            inst = make_node_instance(
                ntype,
                float(n.get("x", 0.0)),
                float(n.get("y", 0.0)),
                node_id=nid,
                values=n.get("values") if isinstance(n.get("values"), dict) else None,
                title=str(n.get("title") or ""),
                comment=str(n.get("comment") or ""),
                embedded_custom_specs=embedded_custom,
            )
            norm_nodes.append(inst)
    out["nodes"] = norm_nodes
    out["custom_node_defs"] = {k: v for k, v in embedded_custom.items() if k in used_custom_types}

    node_map = {n["id"]: n for n in norm_nodes}
    raw_edges = out.get("edges")
    norm_edges: List[Dict[str, Any]] = []
    seen_edge_keys: set[Tuple[str, str, str, str]] = set()
    if isinstance(raw_edges, list):
        for e in raw_edges:
            if not isinstance(e, dict):
                continue
            fn = str(e.get("from_node") or "")
            fp = str(e.get("from_pin") or "")
            tn = str(e.get("to_node") or "")
            tp = str(e.get("to_pin") or "")
            if fn not in node_map or tn not in node_map or fn == tn:
                continue
            key = (fn, fp, tn, tp)
            if key in seen_edge_keys:
                continue
            fdef = get_node_def(node_map[fn]["type"], embedded_custom_specs=embedded_custom)
            tdef = get_node_def(node_map[tn]["type"], embedded_custom_specs=embedded_custom)
            if fdef is None or tdef is None:
                continue
            fpin = next((p for p in fdef.outputs if p.name == fp), None)
            tpin = next((p for p in tdef.inputs if p.name == tp), None)
            if fpin is None or tpin is None:
                continue
            if not is_pin_type_compatible(fpin.pin_type, tpin.pin_type):
                continue
            seen_edge_keys.add(key)
            norm_edges.append(make_edge_instance(fn, fp, tn, tp, edge_id=str(e.get("id") or "") or None))
    out["edges"] = norm_edges

    raw_comments = out.get("comments")
    norm_comments: List[Dict[str, Any]] = []
    seen_cids: set[str] = set()
    if isinstance(raw_comments, list):
        for c in raw_comments:
            if not isinstance(c, dict):
                continue
            cid = str(c.get("id") or "").strip() or new_uid("c")
            if cid in seen_cids:
                cid = new_uid("c")
            seen_cids.add(cid)
            norm_comments.append(
                make_comment_instance(
                    title=str(c.get("title") or "逻辑分组"),
                    x=float(c.get("x", 0.0)),
                    y=float(c.get("y", 0.0)),
                    w=float(c.get("w", 420.0)),
                    h=float(c.get("h", 260.0)),
                    color=str(c.get("color") or "#3B82F6"),
                    comment_id=cid,
                )
            )
    out["comments"] = norm_comments
    return out


def load_blueprint_file(path: Path) -> Dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return normalize_blueprint_doc(raw)


def save_blueprint_file(path: Path, doc: Dict[str, Any]) -> Dict[str, Any]:
    norm = normalize_blueprint_doc(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(norm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return norm
