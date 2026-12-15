# -*- coding: utf-8 -*-
"""
war3py_studio/blueprint/compiler.py — 魔兽3 蓝图 → 独立可执行 Python 编译器 (v2: CFG 归约 + 作用域隔离 + 防异步静态检查)

编译器核心架构（5 阶段管线）：
1. **图规范化与 CFG 构建**：提取事件入口、构建执行流控制流图（CFG），计算后支配树（Post-Dominators）
   与汇聚点（Join Points）。
2. **结构化代码生成（零指数爆炸）**：
   - 菱形分支（如 `if/else` 后重新汇合到同一后续链路）自动识别最近公共后支配汇聚点 `J`，
     `if/else` 各自停在 `J`，随后在分支外只生成一次 `J`（真正的手写级结构化 Python）。
   - 不可规约多入口汇聚点自动提取为局部复用函数 `def _join_<id>(): ...`，彻底杜绝 $2^N$ 代码膨胀。
3. **函数提升与纯节点单次求值**：
   - 每个自定义节点（`custom_*`）自动提升为模块级独立函数 `def _cn_<type>(...):`，
     既避免多次摆放时的代码重复，又彻底杜绝自定义代码内部变量（如 `unit`/`x`）覆盖事件参数！
   - 同一条语句内被多个输入复用的纯数据节点（含 `rand_int` 等非幂等纯节点）自动提升为局部临时变量，
     保证同一次执行只求值一次，避免随机数分裂。
4. **魔兽3 专项静态分析与热重载安全**：
   - 联机异步（Desync）数据流追踪：检测 `GetLocalPlayer` 流入条件分支后触发创建单位/伤害/加金币/随机数等同步敏感动作，输出高危告警。
   - 必填对象引脚未连接检查（如 `unit`/`player` 缺失）与孤立未接入节点检查。
   - 局内热更新安全：通过 `sys.modules` 跨重载句柄表 `_war3py_bp_registry`，`importlib.reload()` 重载蓝图时自动先注销旧事件/计时器/区域再注册新版本，零残留零重复触发。
   - 原生 JASS 回调异常保护（`try/except` + `log_error`）。
5. **双向源码映射（Source Map）与 AST 验证**：
   - 精确记录每个蓝图节点 ID 对应的生成代码起止行号 `node_line_map`，点击画布节点即时高亮并滚动右侧 Python 预览；
   - 自动 `ast.parse()` 语法验证。
"""
from __future__ import annotations

import ast
import textwrap
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple

from .catalog import (
    DynamicNodeMeta,
    resolve_any_node_def,
    resolve_any_node_meta,
    strip_war3_enum_const,
)
from .schema import NODE_DEFS, normalize_blueprint_doc, sanitize_identifier


@dataclass(frozen=True)
class CompileDiagnostic:
    level: str  # "error" | "desync" | "warning"
    message: str
    node_id: Optional[str] = None


@dataclass
class CompileResult:
    code: str
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    diagnostics: List[CompileDiagnostic] = field(default_factory=list)
    event_count: int = 0
    unreachable_nodes: List[str] = field(default_factory=list)
    node_line_map: Dict[str, Tuple[int, int]] = field(default_factory=dict)  # node_id -> (start_line_1based, end_line_1based)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


# ---------------------------------------------------------------------------
# 字面量与精简类型转换助手
# ---------------------------------------------------------------------------

def _is_int_lit(expr: str) -> bool:
    s = expr.strip()
    return bool(s) and (s.isdigit() or (s[0] in "+-" and s[1:].isdigit()))


def _is_num_lit(expr: str) -> bool:
    s = expr.strip()
    if _is_int_lit(s):
        return True
    try:
        float(s)
        return any(ch.isdigit() for ch in s) and " " not in s
    except ValueError:
        return False


def _is_str_lit(expr: str) -> bool:
    s = expr.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        try:
            return isinstance(ast.literal_eval(s), str)
        except Exception:
            return False
    return False


def _as_int(expr: str) -> str:
    return expr if _is_int_lit(expr) else f"int({expr})"


def _as_float(expr: str) -> str:
    if _is_num_lit(expr):
        return expr
    if expr.endswith("[0]") or expr.endswith("[1]"):
        return expr
    return f"float({expr})"


def _as_str(expr: str) -> str:
    return expr if _is_str_lit(expr) else f"str({expr})"


def _as_bool(expr: str) -> str:
    return expr if expr.strip() in ("True", "False") else f"bool({expr})"


def _py_literal(val: Any, pin_type: str = "any") -> str:
    """将蓝图默认值安全格式化为 Python 字面量。"""
    if pin_type == "bool":
        if isinstance(val, str):
            return "True" if val.strip().lower() in ("1", "true", "yes", "on") else "False"
        return "True" if bool(val) else "False"
    if pin_type == "int":
        try:
            return str(int(float(val)))
        except (TypeError, ValueError):
            return "0"
    if pin_type == "float":
        if isinstance(val, int) and not isinstance(val, bool):
            return str(val)
        try:
            return repr(float(val))
        except (TypeError, ValueError):
            return "0.0"
    if pin_type == "str":
        return repr("" if val is None else str(val))
    if pin_type == "point":
        if isinstance(val, (list, tuple)) and len(val) >= 2:
            try:
                return f"({float(val[0])!r}, {float(val[1])!r})"
            except (TypeError, ValueError):
                return "(0.0, 0.0)"
        return "(0.0, 0.0)"
    if pin_type in ("unit", "player"):
        return "None"
    if val is None:
        return "None"
    if isinstance(val, (bool, int, float)):
        return repr(val)
    if isinstance(val, str):
        s = val.strip()
        if s == "":
            return "''"
        if s.lower() in ("true", "false"):
            return "True" if s.lower() == "true" else "False"
        if s.lower() == "none":
            return "None"
        try:
            if "." not in s and "e" not in s.lower():
                return str(int(s))
            return repr(float(s))
        except ValueError:
            return repr(val)
    return repr(val)


# ---------------------------------------------------------------------------
# 联机同步敏感动作与必填对象引脚规则
# ---------------------------------------------------------------------------

_SYNC_SENSITIVE_NODES: Set[str] = {
    "act_create_unit",
    "act_deal_damage",
    "act_heal_unit",
    "act_kill_unit",
    "act_remove_unit",
    "act_move_unit",
    "act_issue_point_order",
    "act_set_unit_attr",
    "act_add_ability",
    "act_revive_unit",
    "act_create_item",
    "act_give_item",
    "act_apply_buff",
    "act_remove_buff",
    "act_knockback_unit",
    "act_launch_missile",
    "act_add_gold",
    "act_add_lumber",
    "act_emit_event",
    "var_set",
    "flow_chance",
    "flow_delay",
}

_SYNC_SENSITIVE_WAR3_PATTERNS: Tuple[str, ...] = (
    "CreateUnit", "CreateNUnits", "CreateItem", "CreateDestructable",
    "CreateTrigger", "CreateTimer", "CreateGroup", "CreateForce",
    "CreateRegion", "CreateRect", "CreateLocation", "CreateCorpse",
    "UnitDamage", "KillUnit", "RemoveUnit", "SetUnitState", "SetUnitLife", "SetUnitMana",
    "SetUnitX", "SetUnitY", "SetUnitPosition", "SetPlayerState", "AdjustPlayerState",
    "Issue", "GetRandomInt", "GetRandomReal", "DestroyTimer", "DestroyTrigger",
    "DestroyGroup", "UnitAddAbility", "UnitRemoveAbility", "UnitAddItem", "UnitRemoveItem",
    "AddHeroXP", "SetHeroLevel", "ModifyHeroStat", "ReviveHero",
    "MHDamage_", "MHUnit_Set", "MHAbility_Set", "MHBuff_",
)

_ATTR_ALIAS_MAP: Dict[str, str] = {
    "move_speed_pct": "移速%",
    "move_speed": "移速",
    "attack": "攻击",
    "attack_pct": "攻击%",
    "armor": "护甲",
    "defence": "护甲",
    "life": "生命",
    "max_life": "生命上限",
    "mana": "魔法",
    "max_mana": "魔法上限",
    "shield": "护盾",
    "lifesteal": "吸血",
}


def _normalize_attr_name(raw: str) -> str:
    s = (raw or "").strip()
    return _ATTR_ALIAS_MAP.get(s.lower(), s)


def _is_sync_sensitive_node(ntype: str) -> bool:
    if ntype in _SYNC_SENSITIVE_NODES:
        return True
    if ntype.startswith(("war3_cj_", "war3_bj_", "war3_japi_", "war3_ai_")):
        fn = ntype.split("_", 2)[-1]
        return any(pat in fn for pat in _SYNC_SENSITIVE_WAR3_PATTERNS)
    return False


_REQUIRED_OBJECT_PINS: Dict[str, Tuple[str, ...]] = {
    "act_deal_damage": ("source", "target"),
    "act_heal_unit": ("unit",),
    "act_kill_unit": ("unit",),
    "act_remove_unit": ("unit",),
    "act_move_unit": ("unit",),
    "act_issue_point_order": ("unit",),
    "act_set_unit_attr": ("unit",),
    "act_add_ability": ("unit",),
    "act_give_item": ("unit",),
    "act_set_unit_anim": ("unit",),
    "act_revive_unit": ("unit",),
    "act_apply_buff": ("unit",),
    "act_remove_buff": ("unit",),
    "act_knockback_unit": ("unit",),
    "act_launch_missile": ("source",),
    "act_add_gold": ("player",),
    "act_add_lumber": ("player",),
    "act_floating_text": ("unit",),
    "act_play_effect_unit": ("unit",),
}

# 用于在生成代码行中携带 Source Map 标记（最终输出前剥离，不污染生成的 .py）
_SRC_TAG_PREFIX = "\x00BP:"


def _tag_lines(node_id: str, lines: List[str]) -> List[str]:
    return [f"{_SRC_TAG_PREFIX}{node_id}\x00{ln}" if not ln.startswith(_SRC_TAG_PREFIX) else ln for ln in lines]


def _indent_tagged(lines: List[str], level: int) -> List[str]:
    pad = "    " * level
    out: List[str] = []
    for ln in lines:
        if ln.startswith(_SRC_TAG_PREFIX):
            sep = ln.find("\x00", len(_SRC_TAG_PREFIX))
            tag = ln[: sep + 1]
            body = ln[sep + 1 :]
            out.append(f"{tag}{pad}{body}" if body else f"{tag}")
        else:
            out.append(f"{pad}{ln}" if ln else "")
    return out


# ---------------------------------------------------------------------------
# 核心编译器实现
# ---------------------------------------------------------------------------

class _BlueprintCompiler:
    def __init__(self, doc: Dict[str, Any], *, trace: bool = False) -> None:
        self.doc = normalize_blueprint_doc(doc)
        self.trace: bool = bool(trace)
        self.embedded_custom: Dict[str, Dict[str, Any]] = dict(self.doc.get("custom_node_defs") or {})
        self.nodes: Dict[str, Dict[str, Any]] = {n["id"]: n for n in self.doc["nodes"]}
        self.edges: List[Dict[str, Any]] = list(self.doc["edges"])

        # 索引：输入引脚 -> (from_node, from_pin, edge_id)
        self.in_data_edge: Dict[Tuple[str, str], Tuple[str, str, str]] = {}
        # 索引：执行输出引脚 -> (to_node, to_pin, edge_id)
        self.out_exec_edge: Dict[Tuple[str, str], Tuple[str, str, str]] = {}
        # 索引：节点执行入度（供 CFG 汇聚点分析）
        self.exec_in_edges: Dict[str, List[Tuple[str, str, str, str]]] = {}

        for e in self.edges:
            fn, fp, tn, tp = e["from_node"], e["from_pin"], e["to_node"], e["to_pin"]
            fdef = self._get_def(self.nodes[fn]["type"])
            if fdef is None:
                continue
            fpin = next((p for p in fdef.outputs if p.name == fp), None)
            if fpin is None:
                continue
            if fpin.pin_type == "exec":
                self.out_exec_edge[(fn, fp)] = (tn, tp, e["id"])
                self.exec_in_edges.setdefault(tn, []).append((fn, fp, tp, e["id"]))
            else:
                self.in_data_edge[(tn, tp)] = (fn, fp, e["id"])

        self.warnings: List[str] = []
        self.errors: List[str] = []
        self.diagnostics: List[CompileDiagnostic] = []

        # 按需导入收集器
        self.need_math: bool = False
        self.need_traceback: bool = False
        self.imports_core: Set[str] = set()
        self.imports_combat_damage: Set[str] = set()
        self.imports_combat_buff: Set[str] = set()
        self.imports_combat_group: Set[str] = set()
        self.imports_combat_missile: Set[str] = set()
        self.need_cj: bool = False
        self.need_bj: bool = False
        self.need_japi: bool = False
        self.need_ai: bool = False
        self.need_jvars: bool = False
        self.need_id2i: bool = False
        self.need_ui_overlay: bool = False
        self.need_ui_sync: bool = False
        self.need_ui_layout: bool = False
        self.need_ui_hide_native: bool = False
        self.need_cb_handle: bool = False
        self.need_data_table: bool = False
        self.custom_imports: List[str] = []
        self.need_once_flags: bool = False
        self.need_node_state: bool = False

        # 自定义节点函数提升表：custom_node_type -> (helper_fn_name, code_lines, origin_node_id)
        self._hoisted_custom_fns: Dict[str, Tuple[str, List[str], Optional[str]]] = {}

        self._tmp_counter: int = 0
        self._fn_counter: int = 0

        # 自定义蓝图事件名 -> 生成的函数名
        self.custom_bp_events: Dict[str, str] = {}
        for n in self.doc["nodes"]:
            if n["type"] == "event_custom_bp":
                ename = str(n.get("values", {}).get("event_name") or "MyCustomEvent").strip() or "MyCustomEvent"
                self.custom_bp_events[ename] = f"_bp_evt_{sanitize_identifier(ename, 'custom')}"

        # 作用域状态
        self._bound_outputs: Dict[Tuple[str, str], str] = {}
        self._stmt_pure_cache: Dict[Tuple[str, str], str] = {}
        self._active_exec_stack: Set[Tuple[str, str]] = set()
        self._reached_exec_nodes: Set[str] = set()
        self.var_defs: Dict[str, Dict[str, Any]] = {v["name"]: v for v in self.doc["variables"]}

        # 当前事件内部的 CFG 辅助信息（用于结构化菱形汇聚点归约与不可规约多入口复用函数提取）
        self._event_pdom: Dict[str, Optional[str]] = {}
        self._event_exec_in_count: Dict[str, int] = {}
        self._event_join_fns: Dict[Tuple[str, str], Tuple[str, List[str]]] = {}
        self._event_root_bound: Dict[Tuple[str, str], str] = {}
        self._warned_missing_pins: Set[Tuple[str, str]] = set()
        self._warned_desync_nodes: Set[str] = set()

    def _add_warning(self, message: str, *, node_id: Optional[str] = None, level: str = "warning") -> None:
        self.warnings.append(message)
        self.diagnostics.append(CompileDiagnostic(level=level, message=message, node_id=node_id))

    def _add_error(self, message: str, *, node_id: Optional[str] = None) -> None:
        self.errors.append(message)
        self.diagnostics.append(CompileDiagnostic(level="error", message=message, node_id=node_id))

    @contextmanager
    def _isolated_scope(self) -> Iterator[None]:
        saved_bound = dict(self._bound_outputs)
        saved_pure = dict(self._stmt_pure_cache)
        try:
            yield
        finally:
            self._bound_outputs = saved_bound
            self._stmt_pure_cache = saved_pure

    def _next_tmp(self, prefix: str = "v") -> str:
        self._tmp_counter += 1
        return f"_{prefix}_{self._tmp_counter}"

    def _next_fn(self, prefix: str = "handler") -> str:
        self._fn_counter += 1
        return f"_{prefix}_{self._fn_counter}"

    def _get_def(self, node_type: str) -> Any:
        return resolve_any_node_def(node_type, embedded_custom_specs=self.embedded_custom)

    def _get_meta(self, node_type: str) -> Optional[DynamicNodeMeta]:
        return resolve_any_node_meta(node_type, embedded_custom_specs=self.embedded_custom)

    def _get_pin_def(self, node_id: str, pin_name: str, *, is_input: bool) -> Any:
        nd = self._get_def(self.nodes[node_id]["type"])
        if nd is None:
            return None
        pins = nd.inputs if is_input else nd.outputs
        return next((p for p in pins if p.name == pin_name), None)

    def _get_raw_value(self, node_id: str, pin_name: str) -> Any:
        node = self.nodes[node_id]
        if pin_name in node.get("values", {}):
            return node["values"][pin_name]
        pdef = self._get_pin_def(node_id, pin_name, is_input=True)
        return pdef.default if pdef is not None else None

    def _node_label(self, node_id: str) -> str:
        n = self.nodes.get(node_id)
        if not n:
            return node_id
        nd = self._get_def(n["type"])
        return n.get("title") or (nd.title if nd else n["type"])

    # ── 阶段 1：CFG 后续执行边与后支配（Post-Dominator）分析 ─────────────────

    def _exec_successors_for_cfg(self, node_id: str) -> List[str]:
        """返回同一控制流块内的直接执行后继节点（不包含异步延迟/弹道命中回调子图）。"""
        node = self.nodes.get(node_id)
        if not node:
            return []
        ntype = node["type"]
        # 延迟与弹道回调属于独立闭包，不参与外层同步分支汇聚
        if ntype == "flow_delay":
            return []
        if ntype == "act_launch_missile":
            nxt = self.out_exec_edge.get((node_id, "then"))
            return [nxt[0]] if nxt else []
        if ntype in ("flow_for_loop", "flow_for_players", "flow_for_units_in_circle"):
            nxt = self.out_exec_edge.get((node_id, "completed"))
            return [nxt[0]] if nxt else []

        nd = self._get_def(ntype)
        if nd is None:
            return []
        succs: List[str] = []
        for p in nd.outputs:
            if p.pin_type == "exec":
                tgt = self.out_exec_edge.get((node_id, p.name))
                if tgt is not None and tgt[0] not in succs:
                    succs.append(tgt[0])
        return succs

    def _compute_post_dominators(self, entry_node_id: Optional[str]) -> Dict[str, Optional[str]]:
        """使用经典迭代数据流算法计算事件子图的 Immediate Post-Dominator，用于精准归约菱形分支汇聚点！"""
        if entry_node_id is None:
            return {}
        reachable: List[str] = []
        visited: Set[str] = set()
        q: deque[str] = deque([entry_node_id])
        while q:
            u = q.popleft()
            if u in visited:
                continue
            visited.add(u)
            reachable.append(u)
            for v in self._exec_successors_for_cfg(u):
                if v not in visited:
                    q.append(v)

        if not reachable:
            return {}

        EXIT = "__CFG_EXIT__"
        all_nodes = set(reachable) | {EXIT}
        succ_map: Dict[str, List[str]] = {}
        for u in reachable:
            s = [v for v in self._exec_successors_for_cfg(u) if v in visited]
            u_type = self.nodes[u]["type"]
            # 若分支/开关存在未连接的必经出口（如未连 else/default），控制流可直接退出，必须连向 EXIT
            has_open_exit = False
            if u_type in ("flow_branch", "flow_flipflop", "flow_cooldown", "flow_chance"):
                pin_pairs = {
                    "flow_branch": ("true", "false"),
                    "flow_flipflop": ("a", "b"),
                    "flow_cooldown": ("ready", "on_cooldown"),
                    "flow_chance": ("passed", "failed"),
                }[u_type]
                if any((u, p) not in self.out_exec_edge for p in pin_pairs):
                    has_open_exit = True
            elif u_type == "flow_switch_str":
                if (u, "default") not in self.out_exec_edge:
                    has_open_exit = True
            if has_open_exit:
                s = s + [EXIT]
            succ_map[u] = s if s else [EXIT]

        pdom: Dict[str, Set[str]] = {u: set(all_nodes) for u in reachable}
        pdom[EXIT] = {EXIT}

        changed = True
        while changed:
            changed = False
            for u in reversed(reachable):
                succs = succ_map[u]
                inter = set(pdom[succs[0]])
                for v in succs[1:]:
                    inter &= pdom[v]
                new_set = {u} | inter
                if new_set != pdom[u]:
                    pdom[u] = new_set
                    changed = True

        # 计算 Immediate Post-Dominator（严格后支配集合中离自己最近的那个）
        ipdom: Dict[str, Optional[str]] = {}
        for u in reachable:
            strict = pdom[u] - {u, EXIT}
            if not strict:
                ipdom[u] = None
                continue
            # ipdom 是被 strict 中所有其他节点后支配、且集合最大的节点
            best = max(strict, key=lambda cand: len(pdom[cand]))
            ipdom[u] = best
        # 计算事件子图内各执行节点的入度（用于识别不可规约多入口汇聚点）
        in_cnt: Dict[str, int] = {u: 0 for u in reachable}
        for u in reachable:
            for v in self._exec_successors_for_cfg(u):
                if v in in_cnt:
                    in_cnt[v] += 1
        self._event_exec_in_count = in_cnt

        return ipdom

    def _chain_uses_only_root_bindings(self, start_node_id: str) -> bool:
        """检查从 start_node_id 开始的执行子图是否仅依赖事件根绑定或纯节点（可安全提取为 _join 复用函数）。"""
        seen: Set[str] = set()
        q: deque[str] = deque([start_node_id])
        local_exec_nodes: Set[str] = set()
        while q:
            u = q.popleft()
            if u in seen:
                continue
            seen.add(u)
            local_exec_nodes.add(u)
            for v in self._exec_successors_for_cfg(u):
                if v not in seen:
                    q.append(v)

        def _check_data_deps(nid: str, vis_d: Set[str]) -> bool:
            if nid in vis_d:
                return True
            vis_d.add(nid)
            nd = self._get_def(self.nodes[nid]["type"])
            if nd is None:
                return True
            for p in nd.inputs:
                if p.pin_type == "exec":
                    continue
                edge = self.in_data_edge.get((nid, p.name))
                if edge is None:
                    continue
                src_nid, src_pin, _eid = edge
                if src_nid in local_exec_nodes:
                    continue
                if (src_nid, src_pin) in self._event_root_bound:
                    continue
                src_def = self._get_def(self.nodes[src_nid]["type"])
                if src_def is not None and src_def.pure:
                    if not _check_data_deps(src_nid, vis_d):
                        return False
                else:
                    # 依赖了某条分支内部产生的局部变量，不能提升为公共 _join 函数
                    return False
            return True

        for u in local_exec_nodes:
            if not _check_data_deps(u, set()):
                return False
        return True

    def _find_branch_join_node(self, branch_node_id: str, branch_targets: List[Optional[Tuple[str, str, str]]]) -> Optional[str]:
        """若所有可能分支均汇聚到同一个严格后支配点 J，返回 J；否则返回 None（交由 _join 局部提取）。"""
        btype = self.nodes[branch_node_id]["type"]
        if btype == "flow_switch_str":
            # Switch 只有在 default 分支也已连接时，才可能存在覆盖全部分支的结构化汇聚点
            if not branch_targets or branch_targets[-1] is None:
                return None
        else:
            if any(t is None for t in branch_targets):
                return None
        active = [t[0] for t in branch_targets if t is not None]
        if len(active) < 2:
            return None
        cand = self._event_pdom.get(branch_node_id)
        if cand is None or cand == branch_node_id:
            return None
        return cand

    # ── 阶段 2：联机异步（GetLocalPlayer Desync）与必填引脚静态检查 ─────────

    def _depends_on_local_player(self, node_id: str, pin_name: str, seen: Optional[Set[str]] = None) -> bool:
        edge = self.in_data_edge.get((node_id, pin_name))
        if edge is None:
            return False
        src_nid = edge[0]
        if seen is None:
            seen = set()
        if src_nid in seen:
            return False
        seen.add(src_nid)
        src_node = self.nodes.get(src_nid)
        if not src_node:
            return False
        if src_node["type"] in ("war3_cj_GetLocalPlayer",):
            return True
        src_def = self._get_def(src_node["type"])
        if src_def is None:
            return False
        for p in src_def.inputs:
            if p.pin_type != "exec" and self._depends_on_local_player(src_nid, p.name, seen):
                return True
        return False

    def _subtree_contains_sync_sensitive(self, start_target: Optional[Tuple[str, str, str]]) -> Optional[str]:
        if start_target is None:
            return None
        seen: Set[str] = set()
        q: deque[str] = deque([start_target[0]])
        while q:
            u = q.popleft()
            if u in seen:
                continue
            seen.add(u)
            n = self.nodes.get(u)
            if not n:
                continue
            if _is_sync_sensitive_node(n["type"]):
                return u
            for v in self._exec_successors_for_cfg(u):
                if v not in seen:
                    q.append(v)
        return None

    def _check_required_pins(self, node_id: str, ntype: str) -> None:
        req = _REQUIRED_OBJECT_PINS.get(ntype)
        if not req:
            return
        for pname in req:
            if (node_id, pname) not in self.in_data_edge:
                key = (node_id, pname)
                if key not in self._warned_missing_pins:
                    self._warned_missing_pins.add(key)
                    pdef = self._get_pin_def(node_id, pname, is_input=True)
                    plbl = pdef.label if pdef else pname
                    self._add_warning(
                        f"节点「{self._node_label(node_id)}」的必填引脚「{plbl}」未连接，运行时该动作将被跳过。",
                        node_id=node_id,
                    )

    # ── 阶段 3：纯数据节点解析与单次求值缓存 ─────────────────────────────────

    def _resolve_input(
        self,
        node_id: str,
        pin_name: str,
        stmts: List[str],
        *,
        visiting_pure: Optional[Set[str]] = None,
    ) -> str:
        edge = self.in_data_edge.get((node_id, pin_name))
        pdef = self._get_pin_def(node_id, pin_name, is_input=True)
        pin_type = pdef.pin_type if pdef is not None else "any"

        if edge is None:
            return _py_literal(self._get_raw_value(node_id, pin_name), pin_type)

        src_node_id, src_pin, edge_id = edge
        if self.trace:
            stmts.append(f"_bp_trace_edge({edge_id!r})")
        if (src_node_id, src_pin) in self._bound_outputs:
            expr = self._bound_outputs[(src_node_id, src_pin)]
        elif (src_node_id, src_pin) in self._stmt_pure_cache:
            expr = self._stmt_pure_cache[(src_node_id, src_pin)]
        else:
            src_node = self.nodes[src_node_id]
            src_def = self._get_def(src_node["type"])
            if src_def is not None and src_def.pure:
                if self.trace:
                    stmts.append(f"_bp_trace_node({src_node_id!r})")
                expr = self._eval_pure_output(src_node_id, src_pin, stmts, visiting_pure or set())
                # 同一执行语句内，缓存每个已求值纯节点，确保随机节点/复杂表达式扇出多次时只算一次！
                if (src_node_id, src_pin) not in self._stmt_pure_cache:
                    if src_node["type"] in ("math_random_int", "math_random_float", "math_angle", "math_distance"):
                        tmp = self._next_tmp("val")
                        stmts.append(f"{tmp} = {expr}")
                        self._stmt_pure_cache[(src_node_id, src_pin)] = tmp
                        expr = tmp
                    else:
                        self._stmt_pure_cache[(src_node_id, src_pin)] = expr
            else:
                self._add_warning(
                    f"节点「{self._node_label(node_id)}」的输入「{pin_name}」引用了尚未在当前分支执行的节点「{self._node_label(src_node_id)}」，已回退为 None。",
                    node_id=node_id,
                )
                return "None"

        src_pdef = self._get_pin_def(src_node_id, src_pin, is_input=False)
        if pin_type == "str" and src_pdef is not None and src_pdef.pin_type in ("int", "float", "bool"):
            return f"str({expr})"
        return expr

    def _build_war3_call_expr(
        self,
        node_id: str,
        meta: DynamicNodeMeta,
        stmts: List[str],
        visiting: Optional[Set[str]] = None,
    ) -> Tuple[str, str]:
        nd = self._get_def(self.nodes[node_id]["type"])
        assert nd is not None
        if meta.kind == "war3_common":
            self.need_cj = True
            mod_prefix = "cj"
        elif meta.kind == "war3_bj":
            self.need_bj = True
            mod_prefix = "bj"
        elif meta.kind == "war3_ai":
            self.need_ai = True
            mod_prefix = "jass_ai"
        else:
            self.need_japi = True
            mod_prefix = "japi"

        data_inputs = [p for p in nd.inputs if p.pin_type != "exec"]
        _HANDLE_JASS_TYPES = {
            "unit", "player", "widget", "item", "destructable", "handle", "agent",
            "trigger", "timer", "group", "force", "rect", "region", "effect",
        }
        arg_exprs: List[str] = []
        for idx_p, p in enumerate(data_inputs):
            raw_connected = (node_id, p.name) in self.in_data_edge
            if not raw_connected and p.picker.startswith("war3_enum:"):
                cname = strip_war3_enum_const(self._get_raw_value(node_id, p.name))
                if cname and cname.isidentifier():
                    self.need_jvars = True
                    arg_exprs.append(f"jvars.{cname}")
                    continue
            if not raw_connected and p.picker in ("unit_id", "ability_id", "item_id"):
                raw_v = self._get_raw_value(node_id, p.name)
                if isinstance(raw_v, str) and len(raw_v.strip()) == 4 and not raw_v.strip().isdigit():
                    self.need_id2i = True
                    arg_exprs.append(f"ID2I({raw_v.strip()!r})")
                    continue
            expr = self._resolve_input(node_id, p.name, stmts, visiting_pure=visiting)
            p_jass_low = (
                meta.param_jass_types[idx_p].strip().lower()
                if idx_p < len(meta.param_jass_types)
                else ""
            )
            if p.pin_type in ("unit", "player") or p_jass_low in _HANDLE_JASS_TYPES:
                expr = f"(getattr({expr}, 'game_ref', {expr}) if {expr} is not None else None)"
            elif p.pin_type == "int":
                expr = _as_int(expr)
            elif p.pin_type == "float":
                expr = _as_float(expr)
            elif p.pin_type == "bool":
                expr = _as_bool(expr)
            elif p.pin_type == "str":
                expr = _as_str(expr)
            arg_exprs.append(expr)

        call_expr = f"{mod_prefix}.{meta.func_name}({', '.join(arg_exprs)})"
        ret_j = (meta.return_jass_type or "").strip().lower()
        if ret_j == "unit":
            self.imports_core.add("Unit")
            return f"Unit.from_ref({call_expr})", "unit"
        if ret_j == "player":
            self.imports_core.add("Player")
            return f"Player.from_ref({call_expr})", "player"
        return call_expr, ret_j

    def _add_custom_imports(self, imports: Tuple[str, ...]) -> None:
        for line in imports:
            s = line.strip()
            if s and s not in self.custom_imports:
                self.custom_imports.append(s)

    def _ensure_custom_node_helper(
        self,
        ntype: str,
        nd: Any,
        meta: DynamicNodeMeta,
        *,
        origin_node_id: Optional[str] = None,
    ) -> Tuple[str, List[str], List[str]]:
        """将自定义节点提升为模块级隔离函数 `def _cn_<type>(...):`，杜绝局部变量覆盖与重复代码！"""
        in_names = [p.name for p in nd.inputs if p.pin_type != "exec"]
        out_names = [p.name for p in nd.outputs if p.pin_type != "exec"]
        if ntype in self._hoisted_custom_fns:
            return self._hoisted_custom_fns[ntype][0], in_names, out_names

        self._add_custom_imports(meta.imports)
        fn_name = f"_cn_{sanitize_identifier(ntype, 'custom')}"
        body_code = textwrap.dedent(meta.code or "pass").strip()
        fn_lines: List[str] = [f"def {fn_name}({', '.join(in_names)}):"]
        for op in out_names:
            if op not in in_names:
                fn_lines.append(f"    {op} = None")

        is_single_expr = False
        if nd.pure and len(out_names) == 1:
            try:
                ast.parse(body_code, mode="eval")
                is_single_expr = True
            except SyntaxError:
                is_single_expr = False

        if is_single_expr:
            fn_lines.append(f"    return ({body_code})")
        else:
            for ln in body_code.splitlines():
                fn_lines.append(f"    {ln}" if ln.strip() else "")
            if len(out_names) == 1:
                fn_lines.append(f"    return {out_names[0]}")
            elif len(out_names) > 1:
                fn_lines.append(f"    return ({', '.join(out_names)})")

        self._hoisted_custom_fns[ntype] = (fn_name, fn_lines, origin_node_id)
        return fn_name, in_names, out_names

    def _eval_pure_output(
        self,
        node_id: str,
        pin_name: str,
        stmts: List[str],
        visiting: Set[str],
    ) -> str:
        if (node_id, pin_name) in self._stmt_pure_cache:
            return self._stmt_pure_cache[(node_id, pin_name)]
        if node_id in visiting:
            self._add_warning(f"检测到纯数据节点循环引用：{self._node_label(node_id)}，已中断为 None。", node_id=node_id)
            return "None"

        visiting = set(visiting)
        visiting.add(node_id)
        node = self.nodes[node_id]
        ntype = node["type"]

        def inp(name: str) -> str:
            return self._resolve_input(node_id, name, stmts, visiting_pure=visiting)

        if ntype == "get_player_by_id":
            self.imports_core.add("Player")
            return f"Player.get({_as_int(inp('player_id'))})"

        if ntype == "get_unit_owner":
            u = inp("unit")
            return f"({u}.owner if {u} is not None else None)"

        if ntype == "get_unit_pos":
            u = inp("unit")
            tmp_pos = self._next_tmp("pos")
            stmts.append(f"{tmp_pos} = {u}.get_position() if {u} is not None else (0.0, 0.0)")
            self._stmt_pure_cache[(node_id, "x")] = f"{tmp_pos}[0]"
            self._stmt_pure_cache[(node_id, "y")] = f"{tmp_pos}[1]"
            self._stmt_pure_cache[(node_id, "point")] = tmp_pos
            return self._stmt_pure_cache[(node_id, pin_name)]

        if ntype == "get_unit_type":
            u = inp("unit")
            return f"({u}.type_code if {u} is not None else '')"

        if ntype == "get_unit_attr":
            u = inp("unit")
            if (node_id, "attr_name") in self.in_data_edge:
                attr = inp("attr_name")
            else:
                attr = repr(_normalize_attr_name(str(self._get_raw_value(node_id, "attr_name") or "生命")))
            return f"({u}.get({attr}) if {u} is not None else 0.0)"

        if ntype == "get_unit_alive":
            u = inp("unit")
            return f"({u} is not None and {u}.is_alive())"

        if ntype == "get_has_buff":
            self.imports_combat_buff.add("get_buffs")
            u = inp("unit")
            bid = inp("buff_id")
            return f"({u} is not None and get_buffs({u}).has({_as_str(bid)}))"

        if ntype == "get_is_enemy":
            ua = inp("unit_a")
            ub = inp("unit_b")
            return f"({ua} is not None and {ub} is not None and {ua}.owner.is_enemy({ub}.owner))"

        if ntype == "get_player_gold":
            p = inp("player")
            return f"({p}.gold if {p} is not None else 0)"

        if ntype == "get_player_name":
            p = inp("player")
            return f"({p}.get_name() if {p} is not None else '')"

        if ntype == "get_region_rect":
            self.imports_core.add("Rect")
            r_var = self._next_tmp("rect")
            stmts.append(
                f"{r_var} = Rect({_as_float(inp('min_x'))}, {_as_float(inp('min_y'))}, {_as_float(inp('max_x'))}, {_as_float(inp('max_y'))})"
            )
            self._stmt_pure_cache[(node_id, "center_x")] = f"{r_var}.center[0]"
            self._stmt_pure_cache[(node_id, "center_y")] = f"{r_var}.center[1]"
            if pin_name in ("rand_x", "rand_y"):
                rp_var = self._next_tmp("rpos")
                stmts.append(f"{rp_var} = {r_var}.random_point()")
                self._stmt_pure_cache[(node_id, "rand_x")] = f"{rp_var}[0]"
                self._stmt_pure_cache[(node_id, "rand_y")] = f"{rp_var}[1]"
            return self._stmt_pure_cache.get((node_id, pin_name), "0.0")

        if ntype == "make_point":
            return f"(float({inp('x')}), float({inp('y')}))"

        if ntype == "break_point":
            pt = inp("point")
            tmp_pt = self._next_tmp("pt")
            stmts.append(f"{tmp_pt} = {pt} if isinstance({pt}, (tuple, list)) and len({pt}) >= 2 else (0.0, 0.0)")
            self._stmt_pure_cache[(node_id, "x")] = f"float({tmp_pt}[0])"
            self._stmt_pure_cache[(node_id, "y")] = f"float({tmp_pt}[1])"
            return self._stmt_pure_cache[(node_id, pin_name)]

        if ntype == "math_op":
            a = inp("a")
            b = inp("b")
            op = str(self._get_raw_value(node_id, "op") or "+")
            if op in ("+", "-", "*"):
                return f"({a} {op} {b})"
            if op == "/":
                return f"({a} / {b} if {b} != 0 else 0.0)"
            if op == "%":
                return f"({a} % {b} if {b} != 0 else 0.0)"
            if op in ("min", "max"):
                return f"{op}({a}, {b})"
            return f"({a} + {b})"

        if ntype == "math_distance":
            self.need_math = True
            return f"math.hypot({_as_float(inp('x2'))} - {_as_float(inp('x1'))}, {_as_float(inp('y2'))} - {_as_float(inp('y1'))})"

        if ntype == "math_angle":
            self.need_math = True
            return (
                f"(math.degrees(math.atan2({_as_float(inp('y2'))} - {_as_float(inp('y1'))}, "
                f"{_as_float(inp('x2'))} - {_as_float(inp('x1'))})) % 360.0)"
            )

        if ntype == "math_random_int":
            self.imports_core.add("rand_int")
            return f"rand_int({_as_int(inp('lo'))}, {_as_int(inp('hi'))})"

        if ntype == "math_random_float":
            self.imports_core.add("rand_float")
            return f"rand_float({_as_float(inp('lo'))}, {_as_float(inp('hi'))})"

        if ntype == "logic_compare":
            a = inp("a")
            b = inp("b")
            op = str(self._get_raw_value(node_id, "op") or "==")
            if op not in ("==", "!=", ">", ">=", "<", "<="):
                op = "=="
            return f"({a} {op} {b})"

        if ntype == "logic_bool_op":
            a = inp("a")
            op = str(self._get_raw_value(node_id, "op") or "and")
            if op == "not":
                return f"(not bool({a}))"
            b = inp("b")
            if op not in ("and", "or"):
                op = "and"
            return f"(bool({a}) {op} bool({b}))"

        if ntype == "str_format":
            tpl = inp("template")
            a = inp("a")
            b = inp("b")
            return f"{_as_str(tpl)}.format(a={a}, b={b})"

        if ntype == "str_match":
            text = inp("text")
            pat = inp("pattern")
            mode = str(self._get_raw_value(node_id, "mode") or "startswith")
            if mode == "contains":
                return f"(str({pat}) in str({text}))"
            if mode == "equals":
                return f"(str({text}) == str({pat}))"
            if mode == "endswith":
                return f"str({text}).endswith(str({pat}))"
            return f"str({text}).startswith(str({pat}))"

        if ntype == "reroute_data":
            return inp("in")

        if ntype == "math_select":
            cond = inp("condition")
            a = inp("a")
            b = inp("b")
            return f"({a} if {_as_bool(cond)} else {b})"

        if ntype == "math_clamp":
            return f"max({_as_float(inp('min_val'))}, min({_as_float(inp('max_val'))}, {_as_float(inp('value'))}))"

        if ntype == "math_lerp":
            a = _as_float(inp("a"))
            b = _as_float(inp("b"))
            alpha = _as_float(inp("alpha"))
            return f"({a} + ({b} - {a}) * {alpha})"

        if ntype == "const_value":
            vtype = str(self._get_raw_value(node_id, "val_type") or "int")
            raw_v = self._get_raw_value(node_id, "value")
            return _py_literal(raw_v, vtype)

        if ntype == "war3_const":
            cname = strip_war3_enum_const(self._get_raw_value(node_id, "const_name") or "UNIT_STATE_LIFE")
            if cname and cname.isidentifier():
                self.need_jvars = True
                return f"jvars.{cname}"
            return "None"

        if ntype == "get_ui_layout_visible":
            self.need_ui_layout = True
            lid = _as_str(inp("layout_id"))
            return f"bool(getattr(_bp_ui_get({lid}, auto_load=False), '_visible', False))"

        if ntype == "get_ui_data_value":
            self.need_ui_layout = True
            lid = _as_str(inp("layout_id"))
            k_expr = _as_str(inp("key"))
            def_expr = inp("default_val")
            return f"(getattr(_bp_ui_get({lid}, auto_load=False), '_data', None) or {{}}).get({k_expr}, {def_expr})"

        if ntype == "get_data_table_value":
            self.need_data_table = True
            tname = _as_str(inp("table_name"))
            rkey = inp("row_key")
            fname = _as_str(inp("field_name"))
            def_expr = inp("default_val")
            return f"((_data_get_row({tname}, {rkey}) or {{}}).get({fname}, {def_expr}))"

        if ntype == "var_get":
            vname = sanitize_identifier(str(self._get_raw_value(node_id, "var_name") or "counter"), "counter")
            if vname not in self.var_defs:
                self.var_defs[vname] = {"name": vname, "type": "any", "default": None}
                self._add_warning(
                    f"读取了未声明的蓝图变量「{vname}」，已自动补充默认初值 None。",
                    node_id=node_id,
                )
            return f"_vars[{vname!r}]"

        # 动态魔兽原生 / BJ / JAPI / AI 纯查询节点
        meta = self._get_meta(ntype)
        if meta is not None and meta.kind in ("war3_common", "war3_bj", "war3_japi", "war3_ai"):
            call_expr, _ = self._build_war3_call_expr(node_id, meta, stmts, visiting)
            return call_expr

        # 自定义纯数据节点（调用模块级提升函数，零局部作用域污染）
        if meta is not None and meta.kind == "custom":
            nd = self._get_def(ntype)
            assert nd is not None
            fn_name, in_names, out_names = self._ensure_custom_node_helper(
                ntype, nd, meta, origin_node_id=node_id
            )
            call_args = [inp(name) for name in in_names]
            call_expr = f"{fn_name}({', '.join(call_args)})"
            if len(out_names) == 1:
                tmp_out = self._next_tmp(out_names[0])
                stmts.append(f"{tmp_out} = {call_expr}")
                self._stmt_pure_cache[(node_id, out_names[0])] = tmp_out
            elif len(out_names) > 1:
                tmp_vars = [self._next_tmp(op) for op in out_names]
                stmts.append(f"{', '.join(tmp_vars)} = {call_expr}")
                for op, tv in zip(out_names, tmp_vars):
                    self._stmt_pure_cache[(node_id, op)] = tv
            return self._stmt_pure_cache.get((node_id, pin_name), "None")

        self._add_warning(f"未知纯数据节点类型：{ntype}", node_id=node_id)
        return "None"

    # ── 阶段 4：执行流结构化编译（带后支配汇聚点 stop_at 归约） ─────────────

    def _emit_exec_chain(
        self,
        target: Optional[Tuple[str, str, str]],
        *,
        stop_at: Optional[str] = None,
    ) -> List[str]:
        lines: List[str] = []
        cur = target
        while cur is not None:
            node_id, entry_pin, edge_id = cur
            if stop_at is not None and node_id == stop_at:
                # 到达结构化公共汇聚点：仅记 trace 边，停止重复发射，交由外层统一生成一次！
                if self.trace and edge_id and edge_id != "__STRUCTURED_JOIN__":
                    lines.append(f"_bp_trace_edge({edge_id!r})")
                break
            key = (node_id, entry_pin)
            if key in self._active_exec_stack:
                self._add_warning(
                    f"检测到执行流闭环：{self._node_label(node_id)}，已自动截断防止无限递归。",
                    node_id=node_id,
                )
                break

            # 不可规约多入口汇聚点（如 Switch 中 2 个分支跳入同一共享子链，且该点不是结构化 stop_at）：
            # 自动提取为事件内局部复用函数 `def _join_<id>():`，保证任意复杂图仍为 O(N) 线性代码体积！
            ntype_cur = self.nodes[node_id]["type"]
            if (
                edge_id != "__STRUCTURED_JOIN__"
                and self._event_exec_in_count.get(node_id, 0) >= 2
                and ntype_cur not in ("reroute_exec", "flow_gate")
                and self._chain_uses_only_root_bindings(node_id)
            ):
                if key not in self._event_join_fns:
                    join_fn = f"_join_{sanitize_identifier(node_id, 'm')}"
                    # 占位防止递归重入
                    self._event_join_fns[key] = (join_fn, [])
                    saved_bound = dict(self._bound_outputs)
                    self._bound_outputs = dict(self._event_root_bound)
                    try:
                        # 以 __STRUCTURED_JOIN__ 标记展开一次，跳过再次提取
                        j_body = self._emit_exec_chain((node_id, entry_pin, "__STRUCTURED_JOIN__"), stop_at=stop_at)
                    finally:
                        self._bound_outputs = saved_bound
                    fn_lines = [f"def {join_fn}():"] + _indent_tagged(j_body or ["pass"], 1)
                    self._event_join_fns[key] = (join_fn, fn_lines)
                join_fn = self._event_join_fns[key][0]
                call_lines: List[str] = []
                if self.trace and edge_id:
                    call_lines.append(f"_bp_trace_edge({edge_id!r})")
                call_lines.append(f"{join_fn}()")
                lines.extend(_tag_lines(node_id, call_lines))
                break

            self._reached_exec_nodes.add(node_id)
            self._active_exec_stack.add(key)
            self._stmt_pure_cache = {}
            try:
                node_lines: List[str] = []
                if self.trace:
                    if edge_id and edge_id != "__STRUCTURED_JOIN__":
                        node_lines.append(f"_bp_trace_edge({edge_id!r})")
                    node_lines.append(f"_bp_trace_node({node_id!r})")
                emitted, next_target = self._emit_exec_node(node_id, entry_pin, stop_at=stop_at)
                node_lines.extend(emitted)
                lines.extend(_tag_lines(node_id, node_lines))
                cur = next_target
            finally:
                self._active_exec_stack.discard(key)
        return lines

    def _emit_exec_node(
        self,
        node_id: str,
        entry_pin: str = "exec",
        *,
        stop_at: Optional[str] = None,
    ) -> Tuple[List[str], Optional[Tuple[str, str, str]]]:
        node = self.nodes[node_id]
        ntype = node["type"]
        stmts: List[str] = []

        self._check_required_pins(node_id, ntype)

        if node.get("comment"):
            stmts.append(f"# {node['comment']}")

        def inp(name: str) -> str:
            return self._resolve_input(node_id, name, stmts)

        def next_of(pin_name: str = "then") -> Optional[Tuple[str, str, str]]:
            return self.out_exec_edge.get((node_id, pin_name))

        def join_resume(join_id: Optional[str]) -> Optional[Tuple[str, str, str]]:
            if join_id is None or join_id == stop_at:
                return None
            return (join_id, "exec", "__STRUCTURED_JOIN__")

        # ==================== UE5 中继 / 自定义事件 / 高级流控 ====================
        if ntype == "reroute_exec":
            return stmts, next_of("out")

        if ntype == "flow_flipflop":
            self.need_node_state = True
            key = f"ff_{node_id}"
            ff_var = self._next_tmp("is_a")
            t_a, t_b = next_of("a"), next_of("b")
            join_id = self._find_branch_join_node(node_id, [t_a, t_b])
            inner_stop = join_id or stop_at
            stmts.append(f"{ff_var} = not _node_state.get({key!r}, False)")
            stmts.append(f"_node_state[{key!r}] = {ff_var}")
            with self._isolated_scope():
                self._bound_outputs[(node_id, "is_a")] = ff_var
                body_a = self._emit_exec_chain(t_a, stop_at=inner_stop)
            with self._isolated_scope():
                self._bound_outputs[(node_id, "is_a")] = ff_var
                body_b = self._emit_exec_chain(t_b, stop_at=inner_stop)
            stmts.append(f"if {ff_var}:")
            stmts.extend(_indent_tagged(body_a or ["pass"], 1))
            if body_b:
                stmts.append("else:")
                stmts.extend(_indent_tagged(body_b, 1))
            self._bound_outputs[(node_id, "is_a")] = ff_var
            return stmts, join_resume(join_id)

        if ntype == "flow_gate":
            self.need_node_state = True
            key = f"gate_{node_id}"
            default_open = not bool(self._get_raw_value(node_id, "start_closed"))
            if entry_pin == "open":
                stmts.append(f"_node_state[{key!r}] = True")
                return stmts, None
            if entry_pin == "close":
                stmts.append(f"_node_state[{key!r}] = False")
                return stmts, None
            if entry_pin == "toggle":
                stmts.append(f"_node_state[{key!r}] = not _node_state.get({key!r}, {default_open!r})")
                return stmts, None
            with self._isolated_scope():
                body = self._emit_exec_chain(next_of("exit"), stop_at=stop_at)
            stmts.append(f"if _node_state.get({key!r}, {default_open!r}):")
            stmts.extend(_indent_tagged(body or ["pass"], 1))
            return stmts, None

        if ntype == "flow_cooldown":
            self.need_node_state = True
            self.imports_core.add("clock")
            key = f"cd_{node_id}"
            cd_ms = inp("cooldown_ms")
            now_var = self._next_tmp("now_ms")
            t_r, t_c = next_of("ready"), next_of("on_cooldown")
            join_id = self._find_branch_join_node(node_id, [t_r, t_c])
            inner_stop = join_id or stop_at
            with self._isolated_scope():
                ready_body = self._emit_exec_chain(t_r, stop_at=inner_stop)
            with self._isolated_scope():
                cd_body = self._emit_exec_chain(t_c, stop_at=inner_stop)
            stmts.append(f"{now_var} = clock()")
            stmts.append(f"if {now_var} - _node_state.get({key!r}, -999999999) >= {_as_int(cd_ms)}:")
            stmts.append(f"    _node_state[{key!r}] = {now_var}")
            stmts.extend(_indent_tagged(ready_body or ["pass"], 1))
            if cd_body:
                stmts.append("else:")
                stmts.extend(_indent_tagged(cd_body, 1))
            return stmts, join_resume(join_id)

        if ntype == "act_call_custom_event":
            ename = str(self._get_raw_value(node_id, "event_name") or "MyCustomEvent").strip() or "MyCustomEvent"
            fn_name = self.custom_bp_events.get(ename)
            p0 = inp("param_0")
            p1 = inp("param_1")
            if fn_name is None:
                self._add_warning(f"调用自定义事件「{ename}」未找到对应的 Custom Event 定义节点。", node_id=node_id)
                stmts.append(f"pass  # 未找到自定义蓝图事件: {ename}")
            else:
                stmts.append(f"{fn_name}({p0}, {p1})")
            return stmts, next_of("then")

        # ==================== 标准流程控制（带结构化汇聚点归约） ====================
        if ntype == "flow_branch":
            cond = inp("condition")
            t_true, t_false = next_of("true"), next_of("false")
            # 魔兽联机防异步静态检测：GetLocalPlayer 分支内严禁执行同步敏感动作！
            if node_id not in self._warned_desync_nodes and self._depends_on_local_player(node_id, "condition"):
                bad_nid = self._subtree_contains_sync_sensitive(t_true) or self._subtree_contains_sync_sensitive(t_false)
                if bad_nid is not None:
                    self._warned_desync_nodes.add(node_id)
                    self._add_warning(
                        f"🚨 联机异步风险：条件分支「{self._node_label(node_id)}」依赖 GetLocalPlayer，但其下游包含同步敏感节点「{self._node_label(bad_nid)}」，联机时会导致掉线（Desync）！",
                        node_id=bad_nid,
                        level="desync",
                    )

            join_id = self._find_branch_join_node(node_id, [t_true, t_false])
            inner_stop = join_id or stop_at
            with self._isolated_scope():
                true_body = self._emit_exec_chain(t_true, stop_at=inner_stop)
            with self._isolated_scope():
                false_body = self._emit_exec_chain(t_false, stop_at=inner_stop)
            stmts.append(f"if {cond}:")
            stmts.extend(_indent_tagged(true_body or ["pass"], 1))
            if false_body:
                stmts.append("else:")
                stmts.extend(_indent_tagged(false_body, 1))
            return stmts, join_resume(join_id)

        if ntype == "flow_switch_str":
            val_var = self._next_tmp("sw")
            stmts.append(f"{val_var} = {_as_str(inp('value'))}")
            t0, t1, t2, td = next_of("out_0"), next_of("out_1"), next_of("out_2"), next_of("default")
            join_id = self._find_branch_join_node(node_id, [t0, t1, t2, td])
            inner_stop = join_id or stop_at
            cases = [
                (inp("case_0"), t0),
                (inp("case_1"), t1),
                (inp("case_2"), t2),
            ]
            emitted_if = False
            for c_expr, target_t in cases:
                if target_t is None:
                    continue
                with self._isolated_scope():
                    body = self._emit_exec_chain(target_t, stop_at=inner_stop)
                kw = "elif" if emitted_if else "if"
                stmts.append(f"{kw} {val_var} == {_as_str(c_expr)}:")
                stmts.extend(_indent_tagged(body or ["pass"], 1))
                emitted_if = True
            with self._isolated_scope():
                def_body = self._emit_exec_chain(td, stop_at=inner_stop)
            if def_body:
                if emitted_if:
                    stmts.append("else:")
                    stmts.extend(_indent_tagged(def_body, 1))
                else:
                    stmts.extend(def_body)
            return stmts, join_resume(join_id)

        if ntype == "flow_sequence":
            for pin in ("then_0", "then_1", "then_2"):
                branch = self._emit_exec_chain(next_of(pin), stop_at=stop_at)
                stmts.extend(branch)
            return stmts, None

        if ntype == "flow_for_loop":
            s_expr = inp("start")
            e_expr = inp("end")
            idx_var = self._next_tmp("i")
            with self._isolated_scope():
                self._bound_outputs[(node_id, "index")] = idx_var
                body = self._emit_exec_chain(next_of("loop_body"))
            stmts.append(f"for {idx_var} in range({_as_int(s_expr)}, {_as_int(e_expr)} + 1):")
            stmts.extend(_indent_tagged(body or ["pass"], 1))
            return stmts, next_of("completed")

        if ntype == "flow_for_players":
            self.imports_core.add("Player")
            cnt = inp("count")
            only_user = inp("only_playing_user")
            p_var = self._next_tmp("p")
            with self._isolated_scope():
                self._bound_outputs[(node_id, "player")] = p_var
                body = self._emit_exec_chain(next_of("loop_body"))
            stmts.append(f"for {p_var} in Player.all_players({_as_int(cnt)}):")
            if only_user == "True":
                stmts.append(f"    if not ({p_var}.is_user() and {p_var}.is_playing()):")
                stmts.append("        continue")
            elif only_user != "False":
                stmts.append(f"    if {only_user} and not ({p_var}.is_user() and {p_var}.is_playing()):")
                stmts.append("        continue")
            stmts.extend(_indent_tagged(body or ["pass"], 1))
            return stmts, next_of("completed")

        if ntype == "flow_for_units_in_circle":
            self.imports_combat_group.add("units_in_circle")
            x = inp("x")
            y = inp("y")
            radius = inp("radius")
            relation = str(self._get_raw_value(node_id, "relation") or "enemy")
            ref_u = inp("ref_unit")
            has_ref = (node_id, "ref_unit") in self.in_data_edge
            grp_var = self._next_tmp("units")
            u_var = self._next_tmp("u")

            kw_args = ["alive_only=True"]
            if has_ref and relation == "enemy":
                kw_args.append(f"enemy_of=({ref_u}.owner if {ref_u} is not None else None)")
                kw_args.append(f"exclude={ref_u}")
            elif has_ref and relation == "ally":
                kw_args.append(f"ally_of=({ref_u}.owner if {ref_u} is not None else None)")
            stmts.append(f"{grp_var} = units_in_circle({_as_float(x)}, {_as_float(y)}, {_as_float(radius)}, {', '.join(kw_args)})")
            self._bound_outputs[(node_id, "count")] = f"len({grp_var})"
            with self._isolated_scope():
                self._bound_outputs[(node_id, "unit")] = u_var
                body = self._emit_exec_chain(next_of("loop_body"))
            stmts.append(f"for {u_var} in {grp_var}:")
            stmts.extend(_indent_tagged(body or ["pass"], 1))
            return stmts, next_of("completed")

        if ntype == "flow_delay":
            self.imports_core.add("wait")
            delay_ms = inp("delay_ms")
            fn_name = self._next_fn("after_delay")
            saved_pdom = self._event_pdom
            after_tgt = next_of("after")
            self._event_pdom = self._compute_post_dominators(after_tgt[0] if after_tgt else None)
            try:
                with self._isolated_scope():
                    after_body = self._emit_exec_chain(after_tgt)
            finally:
                self._event_pdom = saved_pdom
            stmts.append(f"def {fn_name}(_timer):")
            stmts.extend(_indent_tagged(after_body or ["pass"], 1))
            stmts.append(f"wait({_as_int(delay_ms)}, {fn_name})")
            return stmts, None

        if ntype == "flow_do_once":
            self.need_once_flags = True
            key = node_id
            with self._isolated_scope():
                body = self._emit_exec_chain(next_of("then"), stop_at=stop_at)
            stmts.append(f"if not _once_flags.get({key!r}, False):")
            stmts.append(f"    _once_flags[{key!r}] = True")
            stmts.extend(_indent_tagged(body or ["pass"], 1))
            return stmts, None

        if ntype == "flow_chance":
            self.imports_core.add("rand_chance")
            pct = inp("percent")
            t_p, t_f = next_of("passed"), next_of("failed")
            join_id = self._find_branch_join_node(node_id, [t_p, t_f])
            inner_stop = join_id or stop_at
            with self._isolated_scope():
                passed_body = self._emit_exec_chain(t_p, stop_at=inner_stop)
            with self._isolated_scope():
                failed_body = self._emit_exec_chain(t_f, stop_at=inner_stop)
            stmts.append(f"if rand_chance({_as_float(pct)} / 100.0):")
            stmts.extend(_indent_tagged(passed_body or ["pass"], 1))
            if failed_body:
                stmts.append("else:")
                stmts.extend(_indent_tagged(failed_body, 1))
            return stmts, join_resume(join_id)

        # ==================== 单位与战斗动作 ====================
        if ntype == "act_create_unit":
            self.imports_core.add("Unit")
            self.imports_core.add("Player")
            p_expr = inp("player")
            if (node_id, "player") not in self.in_data_edge:
                p_expr = "Player.get(0)"
            uid = inp("unit_id")
            x = inp("x")
            y = inp("y")
            facing = inp("facing")
            u_var = self._next_tmp("unit")
            stmts.append(f"{u_var} = Unit.create({p_expr}, {uid}, {_as_float(x)}, {_as_float(y)}, {_as_float(facing)})")
            self._bound_outputs[(node_id, "unit")] = u_var
            return stmts, next_of("then")

        if ntype == "act_deal_damage":
            self.imports_combat_damage.add("deal_damage")
            self.imports_combat_damage.add("DamageKind")
            src = inp("source")
            tgt = inp("target")
            amt = inp("amount")
            kind_raw = str(self._get_raw_value(node_id, "kind") or "PHYSICAL").upper()
            if kind_raw not in ("PHYSICAL", "MAGICAL", "PURE"):
                kind_raw = "PHYSICAL"
            can_crit = inp("can_crit")
            ctx_var = self._next_tmp("dmg_ctx")
            stmts.append(f"{ctx_var} = None")
            stmts.append(f"if {src} is not None and {tgt} is not None:")
            stmts.append(
                f"    {ctx_var} = deal_damage({src}, {tgt}, {_as_float(amt)}, kind=DamageKind.{kind_raw}, can_crit={_as_bool(can_crit)})"
            )
            self._bound_outputs[(node_id, "final_damage")] = f"({ctx_var}.final_damage if {ctx_var} is not None else 0.0)"
            self._bound_outputs[(node_id, "killed")] = f"({ctx_var}.killed if {ctx_var} is not None else False)"
            return stmts, next_of("then")

        if ntype == "act_apply_buff":
            self.imports_combat_buff.update({"BuffSpec", "get_buffs"})
            u = inp("unit")
            bid = inp("buff_id")
            bname = inp("buff_name")
            dur = inp("duration_ms")
            pol_raw = str(self._get_raw_value(node_id, "polarity") or "negative").strip().lower()
            pol_alias = {"buff": "positive", "positive": "positive", "debuff": "negative", "negative": "negative"}
            pol = pol_alias.get(pol_raw, "neutral")
            attr_name = _normalize_attr_name(str(self._get_raw_value(node_id, "attr_name") or ""))
            attr_val = inp("attr_val")
            fx_model = inp("effect_model")
            spec_var = self._next_tmp("buff_spec")
            mods_expr = f"{{{attr_name!r}: {_as_float(attr_val)}}}" if attr_name else "{}"
            stmts.append(f"if {u} is not None and {u}.is_alive():")
            stmts.append(
                f"    {spec_var} = BuffSpec(buff_id={_as_str(bid)}, name={_as_str(bname)}, duration_ms={_as_int(dur)}, "
                f"polarity={pol!r}, modifiers={mods_expr}, effect_model={_as_str(fx_model)})"
            )
            stmts.append(f"    get_buffs({u}).add({spec_var})")
            return stmts, next_of("then")

        if ntype == "act_remove_buff":
            self.imports_combat_buff.add("get_buffs")
            u = inp("unit")
            bid = inp("buff_id")
            stmts.append(f"if {u} is not None and not {u}.is_destroyed:")
            stmts.append(f"    get_buffs({u}).remove({_as_str(bid)})")
            return stmts, next_of("then")

        if ntype == "act_knockback_unit":
            self.imports_core.add("terrain")
            self.need_math = True
            u = inp("unit")
            ang = inp("angle_deg")
            dist = inp("distance")
            dur = inp("duration_ms")
            stmts.append(f"if {u} is not None and {u}.is_alive():")
            stmts.append(
                f"    terrain.knockback_unit({u}, math.radians({_as_float(ang)}), {_as_float(dist)}, {_as_int(dur)})"
            )
            return stmts, next_of("then")

        if ntype == "act_launch_missile":
            self.imports_combat_missile.add("Missile")
            src = inp("source")
            tx = inp("target_x")
            ty = inp("target_y")
            spd = inp("speed")
            rad = inp("radius")
            mdist = inp("max_distance")
            pierce = inp("pierce")
            model = inp("model")
            hit_next = next_of("on_hit")
            hit_cb_expr = "None"
            if hit_next is not None:
                hit_fn = self._next_fn("on_missile_hit")
                saved_pdom = self._event_pdom
                self._event_pdom = self._compute_post_dominators(hit_next[0])
                try:
                    with self._isolated_scope():
                        self._bound_outputs[(node_id, "hit_unit")] = "hit_unit"
                        hit_body = self._emit_exec_chain(hit_next)
                finally:
                    self._event_pdom = saved_pdom
                stmts.append(f"def {hit_fn}(_missile, hit_unit):")
                stmts.extend(_indent_tagged(hit_body or ["pass"], 1))
                hit_cb_expr = hit_fn
            stmts.append(f"if {src} is not None and not {src}.is_destroyed:")
            stmts.append(
                f"    Missile.launch_line({src}, {_as_float(tx)}, {_as_float(ty)}, speed={_as_float(spd)}, "
                f"radius={_as_float(rad)}, max_distance={_as_float(mdist)}, pierce={_as_int(pierce)}, "
                f"model={_as_str(model)}, on_hit={hit_cb_expr})"
            )
            return stmts, next_of("then")

        if ntype == "act_heal_unit":
            u = inp("unit")
            amt = inp("amount")
            stmts.append(f"if {u} is not None and {u}.is_alive():")
            stmts.append(f"    {u}.life = min({u}.max_life, {u}.life + {_as_float(amt)})")
            return stmts, next_of("then")

        if ntype == "act_kill_unit":
            u = inp("unit")
            killer = inp("killer")
            stmts.append(f"if {u} is not None and {u}.is_alive():")
            stmts.append(f"    {u}.kill({killer})")
            return stmts, next_of("then")

        if ntype == "act_remove_unit":
            u = inp("unit")
            stmts.append(f"if {u} is not None and not {u}.is_destroyed:")
            stmts.append(f"    {u}.remove()")
            return stmts, next_of("then")

        if ntype == "act_move_unit":
            u = inp("unit")
            x = inp("x")
            y = inp("y")
            stmts.append(f"if {u} is not None and not {u}.is_destroyed:")
            stmts.append(f"    {u}.set_xy({_as_float(x)}, {_as_float(y)})")
            return stmts, next_of("then")

        if ntype == "act_issue_point_order":
            self.imports_core.add("in_war3")
            self.need_cj = True
            u = inp("unit")
            order = inp("order")
            x = inp("x")
            y = inp("y")
            stmts.append(f"if in_war3() and {u} is not None and {u}.is_alive():")
            stmts.append(f"    cj.IssuePointOrder({u}.game_ref, {_as_str(order)}, {_as_float(x)}, {_as_float(y)})")
            return stmts, next_of("then")

        if ntype == "act_set_unit_attr":
            u = inp("unit")
            if (node_id, "attr_name") in self.in_data_edge:
                attr = inp("attr_name")
            else:
                attr = repr(_normalize_attr_name(str(self._get_raw_value(node_id, "attr_name") or "攻击")))
            mode = str(self._get_raw_value(node_id, "mode") or "add")
            val = inp("value")
            method = "set" if mode == "set" else "add"
            stmts.append(f"if {u} is not None and not {u}.is_destroyed:")
            stmts.append(f"    {u}.{method}({attr}, {_as_float(val)})")
            return stmts, next_of("then")

        if ntype == "act_add_ability":
            u = inp("unit")
            aid = inp("ability_id")
            lvl = inp("level")
            stmts.append(f"if {u} is not None and not {u}.is_destroyed:")
            stmts.append(f"    {u}.add_ability({aid})")
            stmts.append(f"    if {_as_int(lvl)} > 1:")
            stmts.append(f"        {u}.set_ability_level({aid}, {_as_int(lvl)})")
            return stmts, next_of("then")

        if ntype == "act_set_unit_anim":
            u = inp("unit")
            anim = inp("anim")
            stmts.append(f"if {u} is not None and not {u}.is_destroyed:")
            stmts.append(f"    {u}.set_animation({_as_str(anim)})")
            return stmts, next_of("then")

        if ntype == "act_revive_unit":
            u = inp("unit")
            x = inp("x")
            y = inp("y")
            ratio = inp("hp_ratio")
            stmts.append(f"if {u} is not None and not {u}.is_destroyed:")
            stmts.append(f"    {u}.revive_logic({_as_float(x)}, {_as_float(y)}, hp_ratio={_as_float(ratio)})")
            return stmts, next_of("then")

        if ntype == "act_create_item":
            self.need_cj = True
            self.need_id2i = True
            raw_iid = self._get_raw_value(node_id, "item_id")
            if (node_id, "item_id") in self.in_data_edge:
                iid_expr = f"ID2I({_as_str(inp('item_id'))})"
            else:
                iid_expr = f"ID2I({str(raw_iid or 'afac').strip()!r})"
            x = _as_float(inp("x"))
            y = _as_float(inp("y"))
            iv = self._next_tmp("item")
            stmts.append(f"{iv} = cj.CreateItem({iid_expr}, {x}, {y}) if cj is not None else None")
            self._bound_outputs[(node_id, "item")] = iv
            return stmts, next_of("then")

        if ntype == "act_give_item":
            self.need_cj = True
            self.need_id2i = True
            u = inp("unit")
            raw_iid = self._get_raw_value(node_id, "item_id")
            if (node_id, "item_id") in self.in_data_edge:
                iid_expr = f"ID2I({_as_str(inp('item_id'))})"
            else:
                iid_expr = f"ID2I({str(raw_iid or 'afac').strip()!r})"
            iv = self._next_tmp("item")
            stmts.append(
                f"{iv} = cj.UnitAddItemById(getattr({u}, 'game_ref', {u}), {iid_expr}) if ({u} is not None and cj is not None) else None"
            )
            self._bound_outputs[(node_id, "item")] = iv
            return stmts, next_of("then")

        # ==================== 玩家与视听反馈 ====================
        if ntype == "act_send_msg":
            self.imports_core.add("Player")
            text = inp("text")
            dur = inp("duration")
            if (node_id, "player") in self.in_data_edge:
                p = inp("player")
                stmts.append(f"if {p} is not None:")
                stmts.append(f"    {p}.send_message({_as_str(text)}, {_as_float(dur)})")
            else:
                stmts.append(f"Player.local().send_message({_as_str(text)}, {_as_float(dur)})")
            return stmts, next_of("then")

        if ntype == "act_add_gold":
            p = inp("player")
            delta = inp("delta")
            res_var = self._next_tmp("gold")
            stmts.append(f"{res_var} = {p}.add_gold({_as_int(delta)}) if {p} is not None else 0")
            self._bound_outputs[(node_id, "new_gold")] = res_var
            return stmts, next_of("then")

        if ntype == "act_add_lumber":
            p = inp("player")
            delta = inp("delta")
            res_var = self._next_tmp("lumber")
            stmts.append(f"{res_var} = {p}.add_lumber({_as_int(delta)}) if {p} is not None else 0")
            self._bound_outputs[(node_id, "new_lumber")] = res_var
            return stmts, next_of("then")

        if ntype == "act_floating_text":
            self.imports_core.add("floating_text")
            u = inp("unit")
            text = inp("text")
            style = inp("style")
            stmts.append(f"if {u} is not None:")
            stmts.append(f"    floating_text.spawn_on_unit({u}, {_as_str(text)}, style={_as_str(style)})")
            return stmts, next_of("then")

        if ntype == "act_play_effect":
            self.imports_core.add("Effect")
            model = inp("model")
            x = inp("x")
            y = inp("y")
            dur = inp("duration_ms")
            scale = inp("scale")
            stmts.append(
                f"Effect.play_once({_as_str(model)}, {_as_float(x)}, {_as_float(y)}, duration_ms={_as_int(dur)}, scale={_as_float(scale)})"
            )
            return stmts, next_of("then")

        if ntype == "act_play_effect_unit":
            self.imports_core.add("Effect")
            self.imports_core.add("wait")
            u = inp("unit")
            model = inp("model")
            attach = inp("attach")
            dur = inp("duration_ms")
            eff_var = self._next_tmp("eff")
            stmts.append(f"if {u} is not None and not {u}.is_destroyed:")
            stmts.append(f"    {eff_var} = Effect.create_target({_as_str(model)}, {u}, {_as_str(attach)})")
            stmts.append(f"    if {_as_int(dur)} <= 0:")
            stmts.append(f"        {eff_var}.destroy()")
            stmts.append("    else:")
            stmts.append(f"        wait({_as_int(dur)}, lambda _t, _e={eff_var}: _e.destroy())")
            return stmts, next_of("then")

        if ntype == "act_play_sound":
            self.imports_core.add("audio")
            path = inp("path")
            vol = inp("volume")
            stmts.append(f"audio.play_ui({_as_str(path)}, volume={_as_int(vol)})")
            return stmts, next_of("then")

        if ntype == "act_camera_shake":
            self.imports_core.add("camera")
            intensity = inp("intensity")
            dur = inp("duration_ms")
            stmts.append(f"camera.shake({_as_float(intensity)}, {_as_int(dur)})")
            return stmts, next_of("then")

        if ntype == "act_camera_pan":
            self.imports_core.add("camera")
            x = inp("x")
            y = inp("y")
            dur = inp("duration_ms")
            stmts.append(f"camera.smooth_to({_as_float(x)}, {_as_float(y)}, {_as_int(dur)})")
            return stmts, next_of("then")

        if ntype == "act_emit_event":
            self.imports_core.add("bus")
            ename = inp("event_name")
            raw0 = self._get_raw_value(node_id, "arg0")
            raw1 = self._get_raw_value(node_id, "arg1")
            has0 = (node_id, "arg0") in self.in_data_edge or (raw0 is not None and raw0 != "")
            has1 = (node_id, "arg1") in self.in_data_edge or (raw1 is not None and raw1 != "")
            if has1:
                stmts.append(f"bus.emit({_as_str(ename)}, {inp('arg0')}, {inp('arg1')})")
            elif has0:
                stmts.append(f"bus.emit({_as_str(ename)}, {inp('arg0')})")
            else:
                stmts.append(f"bus.emit({_as_str(ename)})")
            return stmts, next_of("then")

        if ntype == "act_log_info":
            self.imports_core.add("log_info")
            text = inp("text")
            stmts.append(f"log_info({_as_str(text)})")
            return stmts, next_of("then")

        # ==================== 🎨 界面交互 (UI 设计器联动) ====================
        if ntype == "act_ui_open_layout":
            self.need_ui_layout = True
            self.need_ui_overlay = True
            lid = _as_str(inp("layout_id"))
            vis = _as_bool(inp("visible"))
            ik_raw = self._get_raw_value(node_id, "init_key")
            has_ik = (node_id, "init_key") in self.in_data_edge or bool(str(ik_raw or "").strip())
            v_var = self._next_tmp("ui_v")
            stmts.append(f"{v_var} = _bp_ui_get({lid}, auto_load=True, visible={vis})")
            stmts.append(f"if {v_var} is not None:")
            if has_ik:
                ik = _as_str(inp("init_key"))
                iv = inp("init_val")
                stmts.append(f"    if {ik}:")
                stmts.append(f"        {v_var}.set_data(**{{{ik}: {iv}}})")
            stmts.append(f"    if {vis}:")
            stmts.append(f"        {v_var}.show()")
            stmts.append("    else:")
            stmts.append(f"        {v_var}.hide()")
            stmts.append("    imgui_overlay.flush()")
            return stmts, next_of("then")

        if ntype == "act_ui_close_layout":
            self.need_ui_layout = True
            self.need_ui_overlay = True
            lid = _as_str(inp("layout_id"))
            v_var = self._next_tmp("ui_v")
            stmts.append(f"{v_var} = _bp_ui_get({lid}, auto_load=False)")
            stmts.append(f"if {v_var} is not None:")
            stmts.append(f"    {v_var}.hide()")
            stmts.append("    imgui_overlay.flush()")
            return stmts, next_of("then")

        if ntype == "act_ui_toggle_layout":
            self.need_ui_layout = True
            self.need_ui_overlay = True
            lid = _as_str(inp("layout_id"))
            v_var = self._next_tmp("ui_v")
            open_var = self._next_tmp("ui_open")
            stmts.append(f"{v_var} = _bp_ui_get({lid}, auto_load=False)")
            stmts.append(f"if {v_var} is not None and getattr({v_var}, '_visible', False):")
            stmts.append(f"    {v_var}.hide()")
            stmts.append(f"    {open_var} = False")
            stmts.append("else:")
            stmts.append(f"    {v_var} = _bp_ui_get({lid}, auto_load=True, visible=True)")
            stmts.append(f"    if {v_var} is not None:")
            stmts.append(f"        {v_var}.show()")
            stmts.append(f"    {open_var} = ({v_var} is not None)")
            stmts.append("imgui_overlay.flush()")
            self._bound_outputs[(node_id, "is_open")] = open_var
            return stmts, next_of("then")

        if ntype == "act_ui_set_data":
            self.need_ui_layout = True
            self.need_ui_overlay = True
            lid = _as_str(inp("layout_id"))
            k_expr = _as_str(inp("key"))
            val_expr = inp("value")
            v_var = self._next_tmp("ui_v")
            stmts.append(f"{v_var} = _bp_ui_get({lid}, auto_load=True, visible=True)")
            stmts.append(f"if {v_var} is not None and {k_expr}:")
            stmts.append(f"    {v_var}.set_data(**{{{k_expr}: {val_expr}}})")
            stmts.append("    imgui_overlay.flush()")
            return stmts, next_of("then")

        if ntype == "act_ui_set_data_batch":
            self.need_ui_layout = True
            self.need_ui_overlay = True
            lid = _as_str(inp("layout_id"))
            v_var = self._next_tmp("ui_v")
            d_var = self._next_tmp("ui_d")
            stmts.append(f"{d_var} = {{}}")
            for idx_k in (1, 2, 3, 4):
                kn, vn = f"k{idx_k}", f"v{idx_k}"
                raw_k = self._get_raw_value(node_id, kn)
                if (node_id, kn) in self.in_data_edge or str(raw_k or "").strip():
                    ke = _as_str(inp(kn))
                    ve = inp(vn)
                    stmts.append(f"if {ke}:")
                    stmts.append(f"    {d_var}[{ke}] = {ve}")
            stmts.append(f"{v_var} = _bp_ui_get({lid}, auto_load=True, visible=True)")
            stmts.append(f"if {v_var} is not None and {d_var}:")
            stmts.append(f"    {v_var}.update({d_var})")
            stmts.append("    imgui_overlay.flush()")
            return stmts, next_of("then")

        if ntype == "act_ui_emit_sync_click":
            self.need_ui_sync = True
            sk = _as_str(inp("sync_key"))
            has_pay = (node_id, "payload") in self.in_data_edge or str(self._get_raw_value(node_id, "payload") or "").strip() != ""
            if has_pay:
                pay = inp("payload")
                stmts.append(f"ui_sync.emit_click({sk}, {pay})")
            else:
                stmts.append(f"ui_sync.emit_click({sk})")
            return stmts, next_of("then")

        if ntype == "act_ui_screen_flash":
            self.need_ui_overlay = True
            col = _as_str(inp("color"))
            dur = _as_float(inp("duration"))
            mode_raw = str(self._get_raw_value(node_id, "mode") or "vignette")
            mode_int = 0 if mode_raw == "flash" else 1
            stmts.append(f"imgui_overlay.screen_flash(color={col}, duration={dur}, mode={mode_int})")
            return stmts, next_of("then")

        if ntype == "act_ui_hide_native":
            self.need_ui_hide_native = True
            keep_mm = _as_bool(inp("keep_minimap"))
            stmts.append(f"hide_war3_native_ui(keep_minimap={keep_mm})")
            return stmts, next_of("then")

        if ntype == "act_custom_python":
            val_expr = inp("val")
            raw_code = textwrap.dedent(str(self._get_raw_value(node_id, "code") or "result = val"))
            fn_name = self._next_fn("inline_py")
            res_var = self._next_tmp("custom_res")
            stmts.append(f"def {fn_name}(val):")
            stmts.append("    result = None")
            for ln in raw_code.splitlines():
                stmts.append(f"    {ln}" if ln.strip() else "")
            stmts.append("    return result")
            stmts.append(f"{res_var} = {fn_name}({val_expr})")
            self._bound_outputs[(node_id, "result")] = res_var
            return stmts, next_of("then")

        # ==================== 变量写入 ====================
        if ntype == "var_set":
            vname = sanitize_identifier(str(self._get_raw_value(node_id, "var_name") or "counter"), "counter")
            if vname not in self.var_defs:
                self.var_defs[vname] = {"name": vname, "type": "any", "default": None}
            vtype = str(self.var_defs[vname].get("type") or "any")
            val_expr = inp("value")
            if vtype == "int":
                val_expr = _as_int(val_expr)
            elif vtype == "float":
                val_expr = _as_float(val_expr)
            elif vtype == "bool":
                val_expr = _as_bool(val_expr)
            elif vtype == "str":
                val_expr = _as_str(val_expr)
            stmts.append(f"_vars[{vname!r}] = {val_expr}")
            self._bound_outputs[(node_id, "out")] = f"_vars[{vname!r}]"
            return stmts, next_of("then")

        # ==================== 动态魔兽原生 / BJ / JAPI / AI / 自定义执行节点 ====================
        meta = self._get_meta(ntype)
        if meta is not None and meta.kind in ("war3_common", "war3_bj", "war3_japi", "war3_ai"):
            call_expr, ret_j = self._build_war3_call_expr(node_id, meta, stmts)
            if ret_j in ("none", "nonetype", ""):
                stmts.append(call_expr)
            else:
                res_var = self._next_tmp("res")
                stmts.append(f"{res_var} = {call_expr}")
                self._bound_outputs[(node_id, "result")] = res_var
            return stmts, next_of("then")

        if meta is not None and meta.kind == "custom":
            nd = self._get_def(ntype)
            assert nd is not None
            fn_name, in_names, out_names = self._ensure_custom_node_helper(
                ntype, nd, meta, origin_node_id=node_id
            )
            call_args = [inp(name) for name in in_names]
            call_expr = f"{fn_name}({', '.join(call_args)})"
            if not out_names:
                stmts.append(call_expr)
            elif len(out_names) == 1:
                tv = self._next_tmp(out_names[0])
                stmts.append(f"{tv} = {call_expr}")
                self._bound_outputs[(node_id, out_names[0])] = tv
            else:
                tvs = [self._next_tmp(op) for op in out_names]
                stmts.append(f"{', '.join(tvs)} = {call_expr}")
                for op, tv in zip(out_names, tvs):
                    self._bound_outputs[(node_id, op)] = tv
            return stmts, next_of("then")

        self._add_warning(f"未识别的执行节点类型：{ntype}", node_id=node_id)
        return stmts, next_of("then")

    def _emit_event_node(self, node_id: str) -> List[str]:
        node = self.nodes[node_id]
        ntype = node["type"]
        next_target = self.out_exec_edge.get((node_id, "then"))
        lines: List[str] = []
        trace_entry = [f"_bp_trace_node({node_id!r})"] if self.trace else []

        self._reached_exec_nodes.add(node_id)
        self._event_pdom = self._compute_post_dominators(next_target[0] if next_target else None)
        self._event_join_fns = {}
        self._event_root_bound = {}

        def _compile_event_body() -> List[str]:
            self._event_root_bound = dict(self._bound_outputs)
            raw_body = self._emit_exec_chain(next_target)
            join_defs: List[str] = []
            for _k, (_jfn, jlines) in self._event_join_fns.items():
                join_defs.extend(jlines)
            return trace_entry + join_defs + raw_body

        with self._isolated_scope():
            self._bound_outputs = {}
            self._stmt_pure_cache = {}

            if ntype == "event_custom_bp":
                ename = str(self._get_raw_value(node_id, "event_name") or "MyCustomEvent").strip() or "MyCustomEvent"
                fn = self.custom_bp_events.get(ename, f"_bp_evt_{sanitize_identifier(ename, 'custom')}")
                self._bound_outputs[(node_id, "param_0")] = "param_0"
                self._bound_outputs[(node_id, "param_1")] = "param_1"
                body = _compile_event_body()
                lines.append(f"def {fn}(param_0=None, param_1=None):")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"_custom_events[{ename!r}] = {fn}")

            elif ntype == "event_game_start":
                self.imports_core.update({"Events", "bus"})
                fn = self._next_fn("on_game_start")
                body = _compile_event_body()
                lines.append(f"def {fn}(*_args, **_kwargs):")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"_handles.append(bus.on(Events.GAME_START, {fn}))")

            elif ntype == "event_unit_create":
                self.imports_core.update({"Events", "bus"})
                fn = self._next_fn("on_unit_create")
                self._bound_outputs[(node_id, "unit")] = "unit"
                body = _compile_event_body()
                lines.append(f"def {fn}(unit=None, *_args, **_kwargs):")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"_handles.append(bus.on(Events.UNIT_CREATE, {fn}))")

            elif ntype == "event_unit_killed":
                self.imports_core.add("bus")
                fn = self._next_fn("on_unit_killed")
                self._bound_outputs[(node_id, "killer")] = "killer"
                self._bound_outputs[(node_id, "victim")] = "victim"
                body = _compile_event_body()
                lines.append(f"def {fn}(killer=None, victim=None, ctx=None, *_args, **_kwargs):")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"_handles.append(bus.on('combat:unit_killed', {fn}))")

            elif ntype == "event_unit_damaged":
                self.imports_core.add("bus")
                fn = self._next_fn("on_unit_damaged")
                self._bound_outputs[(node_id, "source")] = "source"
                self._bound_outputs[(node_id, "target")] = "target"
                self._bound_outputs[(node_id, "damage")] = "damage"
                self._bound_outputs[(node_id, "is_crit")] = "is_crit"
                body = _compile_event_body()
                lines.append(f"def {fn}(ctx=None, *_args, **_kwargs):")
                lines.append("    if ctx is None:")
                lines.append("        return")
                lines.append("    source = getattr(ctx, 'source', None)")
                lines.append("    target = getattr(ctx, 'target', None)")
                lines.append("    damage = float(getattr(ctx, 'final_damage', 0.0))")
                lines.append("    is_crit = bool(getattr(ctx, 'is_critical', False))")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"_handles.append(bus.on('combat:damaged', {fn}))")

            elif ntype == "event_buff_apply":
                self.imports_core.add("bus")
                fn = self._next_fn("on_buff_apply")
                self._bound_outputs[(node_id, "unit")] = "unit"
                self._bound_outputs[(node_id, "buff_id")] = "buff_id"
                body = _compile_event_body()
                lines.append(f"def {fn}(unit=None, inst=None, *_args, **_kwargs):")
                lines.append("    buff_id = str(getattr(inst, 'buff_id', '')) if inst is not None else ''")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"_handles.append(bus.on('buff:apply', {fn}))")

            elif ntype in ("event_region_enter", "event_region_leave"):
                self.imports_core.update({"Rect", "Region"})
                is_enter = ntype == "event_region_enter"
                fn = self._next_fn("on_region_enter" if is_enter else "on_region_leave")
                reg_var = self._next_tmp("region")
                rname = self._resolve_input(node_id, "region_name", lines)
                min_x = self._resolve_input(node_id, "min_x", lines)
                min_y = self._resolve_input(node_id, "min_y", lines)
                max_x = self._resolve_input(node_id, "max_x", lines)
                max_y = self._resolve_input(node_id, "max_y", lines)
                poll_ms = self._resolve_input(node_id, "poll_ms", lines)
                self._bound_outputs[(node_id, "unit")] = "unit"
                body = _compile_event_body()
                lines.append(f"def {fn}(unit=None):")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"{reg_var} = Region({_as_str(rname)})")
                lines.append(
                    f"{reg_var}.add_rect(Rect({_as_float(min_x)}, {_as_float(min_y)}, {_as_float(max_x)}, {_as_float(max_y)}))"
                )
                hook_method = "on_enter" if is_enter else "on_leave"
                lines.append(f"{reg_var}.{hook_method}({fn})")
                lines.append(f"{reg_var}.start_watch({_as_int(poll_ms)})")
                lines.append(f"_handles.append({reg_var})")

            elif ntype == "event_timer_loop":
                self.imports_core.add("loop")
                fn = self._next_fn("on_loop_timer")
                self._bound_outputs[(node_id, "timer")] = "timer"
                interval_ms = self._resolve_input(node_id, "interval_ms", lines)
                body = _compile_event_body()
                lines.append(f"def {fn}(timer):")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"_handles.append(loop({_as_int(interval_ms)}, {fn}))")

            elif ntype == "event_timer_once":
                self.imports_core.add("wait")
                fn = self._next_fn("on_once_timer")
                self._bound_outputs[(node_id, "timer")] = "timer"
                delay_ms = self._resolve_input(node_id, "delay_ms", lines)
                body = _compile_event_body()
                lines.append(f"def {fn}(timer):")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"_handles.append(wait({_as_int(delay_ms)}, {fn}))")

            elif ntype == "event_chat_cmd":
                self.imports_core.update({"Player", "Trigger", "in_war3", "log_error"})
                self.need_cj = True
                self.need_traceback = True
                fn = self._next_fn("on_chat_cmd")
                trig_var = self._next_tmp("chat_trig")
                self._bound_outputs[(node_id, "player")] = "player"
                self._bound_outputs[(node_id, "text")] = "text"
                keyword = self._resolve_input(node_id, "keyword", lines)
                exact = self._resolve_input(node_id, "exact", lines)
                body = _compile_event_body()
                lines.append(f"def {fn}():")
                lines.append("    try:")
                lines.append("        player = Player.from_ref(cj.GetTriggerPlayer())")
                lines.append("        text = str(cj.GetEventPlayerChatString() or '')")
                lines.extend(_indent_tagged(body or ["pass"], 2))
                lines.append("    except Exception:")
                lines.append("        log_error(f'[Blueprint] 聊天触发器异常:\\n{traceback.format_exc()}')")
                lines.append("if in_war3():")
                lines.append(f"    {trig_var} = Trigger()")
                lines.append("    for _pid in range(12):")
                lines.append(
                    f"        cj.TriggerRegisterPlayerChatEvent({trig_var}.game_ref, Player.get(_pid).game_ref, {_as_str(keyword)}, {_as_bool(exact)})"
                )
                lines.append(f"    {trig_var}.add_action({fn})")
                lines.append(f"    _handles.append({trig_var})")

            elif ntype == "event_bus_custom":
                self.imports_core.add("bus")
                fn = self._next_fn("on_custom_bus")
                self._bound_outputs[(node_id, "arg0")] = "arg0"
                self._bound_outputs[(node_id, "arg1")] = "arg1"
                ename = self._resolve_input(node_id, "event_name", lines)
                body = _compile_event_body()
                lines.append(f"def {fn}(*args, **_kwargs):")
                lines.append("    arg0 = args[0] if len(args) > 0 else None")
                lines.append("    arg1 = args[1] if len(args) > 1 else None")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"_handles.append(bus.on({_as_str(ename)}, {fn}))")

            elif ntype == "event_ui_sync_click":
                self.need_ui_sync = True
                self.need_cb_handle = True
                fn = self._next_fn("on_ui_sync")
                sk_raw = str(self._get_raw_value(node_id, "sync_key") or "ui:sync_click").strip() or "ui:sync_click"
                self._bound_outputs[(node_id, "player")] = "player"
                self._bound_outputs[(node_id, "data")] = "data"
                self._bound_outputs[(node_id, "key")] = repr(sk_raw)
                body = _compile_event_body()
                lines.append(f"def {fn}(player=None, _btn=None, data=None):")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"ui_sync.on({sk_raw!r}, {fn})")
                lines.append(f"_handles.append(_CbHandle(lambda _k={sk_raw!r}, _f={fn}: ui_sync.off(_k, _f)))")

            elif ntype == "event_ui_action":
                self.need_ui_overlay = True
                self.need_cb_handle = True
                fn = self._next_fn("on_ui_act")
                act_raw = str(self._get_raw_value(node_id, "action") or "ui:confirm").strip() or "ui:confirm"
                # 联机防异步静态检查：本地 ImGui 事件中不可直接执行同步游戏变更！
                bad_nid = self._subtree_contains_sync_sensitive(next_target)
                if bad_nid is not None and bad_nid not in self._warned_desync_nodes:
                    self._warned_desync_nodes.add(bad_nid)
                    msg = (
                        f"联机异步风险：节点「{self._node_label(bad_nid)}」位于本地异步 UI 事件「{act_raw}」分支下，"
                        "多人联机将掉线！请改用「UI 联机点击 (event_ui_sync_click)」并在 UI 设计器设为「联机同步点击 (sync)」。"
                    )
                    self.warnings.append(msg)
                    self.diagnostics.append(CompileDiagnostic(level="desync", message=msg, node_id=bad_nid))
                self._bound_outputs[(node_id, "action")] = "action"
                self._bound_outputs[(node_id, "value")] = "value"
                body = _compile_event_body()
                lines.append(f"def {fn}(_raw_ev=''):")
                lines.append(f"    if _raw_ev != {act_raw!r} and not _raw_ev.startswith({(act_raw + ':')!r}):")
                lines.append("        return")
                lines.append("    action = _raw_ev")
                lines.append(f"    value = _raw_ev[{len(act_raw) + 1}:] if _raw_ev.startswith({(act_raw + ':')!r}) else ''")
                lines.extend(_indent_tagged(body or ["pass"], 1))
                lines.append(f"imgui_overlay.on_action({act_raw!r}, {fn})")
                lines.append(f"_handles.append(_CbHandle(lambda _f={fn}: imgui_overlay.off_action(_f)))")

        return _tag_lines(node_id, lines)

    def compile(self) -> CompileResult:
        event_nodes = []
        for n in self.doc["nodes"]:
            nd = self._get_def(n["type"])
            if nd is not None and nd.is_event:
                event_nodes.append(n)
        event_nodes.sort(
            key=lambda n: (
                0 if n["type"] == "event_custom_bp" else 1,
                float(n.get("y", 0.0)),
                float(n.get("x", 0.0)),
                n["id"],
            )
        )

        if not event_nodes:
            self._add_warning("当前蓝图没有「事件 (Events)」入口节点，生成的代码不会自动触发任何逻辑。")

        register_blocks: List[str] = []
        for idx, ev in enumerate(event_nodes):
            ev_def = self._get_def(ev["type"])
            ev_title = ev.get("title") or (ev_def.title if ev_def else ev["type"])
            if idx > 0:
                register_blocks.append("")
            register_blocks.append(f"# --- 事件 {idx + 1}: {ev_title} ({ev['id']}) ---")
            register_blocks.extend(self._emit_event_node(ev["id"]))

        unreachable: List[str] = []
        for n in self.doc["nodes"]:
            nd = self._get_def(n["type"])
            if nd is not None and not nd.pure and not nd.is_event and n["type"] != "reroute_exec" and n["id"] not in self._reached_exec_nodes:
                unreachable.append(n["id"])
        if unreachable:
            names = "、".join(self._node_label(nid) for nid in unreachable[:3])
            suffix = f" 等 {len(unreachable)} 个节点" if len(unreachable) > 3 else ""
            self.warnings.append(f"存在未接入事件执行流的孤立节点：{names}{suffix}（不会执行）。")
            for nid in unreachable:
                self.diagnostics.append(
                    CompileDiagnostic(
                        level="warning",
                        message=f"孤立未连接节点「{self._node_label(nid)}」（点击定位）",
                        node_id=nid,
                    )
                )

        bp_id = self.doc["id"]
        header: List[str] = [
            "# -*- coding: utf-8 -*-",
            '"""',
            f"自动生成的魔兽3 Python 触发器蓝图：{self.doc['name']} ({bp_id})",
        ]
        if self.doc.get("description"):
            header.append(f"说明：{self.doc['description']}")
        header.extend([
            "",
            "本文件由 PY作图小助手「蓝图编辑器 (Compiler v2)」编译生成，支持局内热重载与独立手改。",
            '"""',
            "from __future__ import annotations",
            "",
        ])
        if self.need_math:
            header.append("import math")
        header.append("import sys")
        if self.need_traceback:
            header.append("import traceback")
        header.extend([
            "from typing import Any",
            "",
        ])

        if self.imports_core:
            names = ", ".join(sorted(self.imports_core))
            header.append(f"from core import {names}")
        if self.imports_combat_buff:
            names = ", ".join(sorted(self.imports_combat_buff))
            header.append(f"from combat.c02_buff import {names}")
        if self.imports_combat_damage:
            names = ", ".join(sorted(self.imports_combat_damage))
            header.append(f"from combat.c03_damage import {names}")
        if self.imports_combat_group:
            names = ", ".join(sorted(self.imports_combat_group))
            header.append(f"from combat.c05_group import {names}")
        if self.imports_combat_missile:
            names = ", ".join(sorted(self.imports_combat_missile))
            header.append(f"from combat.c06_missile import {names}")
        if self.need_cj:
            header.append("from core.m01_platform import cj")
        if self.need_bj:
            header.extend(["try:", "    from jass import code as bj", "except Exception:", "    bj = None  # type: ignore"])
        if self.need_japi:
            header.extend(["try:", "    from jass import japi", "except Exception:", "    japi = None  # type: ignore"])
        if self.need_ai:
            header.extend(["try:", "    from jass import ai as jass_ai", "except Exception:", "    jass_ai = None  # type: ignore"])
        if self.need_jvars:
            header.extend(["try:", "    from jass import variables as jvars", "except Exception:", "    jvars = None  # type: ignore"])
        if self.need_id2i:
            header.append("from utils.id_tools import ID2I")
        if self.need_ui_overlay:
            header.append("from ui.u14_imgui_bridge import imgui_overlay")
        if self.need_ui_sync:
            header.append("from ui.u11_sync_bridge import ui_sync")
        if self.need_ui_layout:
            header.append("from ui import u16_layout_loader as _ui_loader")
        if self.need_ui_hide_native:
            header.append("from ui import hide_war3_native_ui")
        if self.need_data_table:
            header.extend([
                "try:",
                "    from data import get_row as _data_get_row",
                "except Exception:",
                "    def _data_get_row(_name: str, _key: Any, _id_field: str = 'id') -> Any:",
                "        return None",
            ])
        for imp_line in self.custom_imports:
            header.append(imp_line)

        header.extend([
            "",
            f"_BLUEPRINT_ID: str = {bp_id!r}",
            "_REGISTERED: bool = False",
            "_handles: list[Any] = []",
        ])

        if self.need_once_flags:
            header.append("_once_flags: dict[str, bool] = {}")
        if self.need_node_state:
            header.append("_node_state: dict[str, Any] = {}")
        if self.custom_bp_events:
            header.append("_custom_events: dict[str, Any] = {}")

        if self.var_defs:
            header.append("_vars: dict[str, Any] = {")
            for vname, vdef in self.var_defs.items():
                lit = _py_literal(vdef.get("default"), str(vdef.get("type") or "any"))
                header.append(f"    {vname!r}: {lit},")
            header.append("}")
        else:
            header.append("_vars: dict[str, Any] = {}")

        # 提升到模块顶层的自定义节点隔离函数（记录起止行号以便语法错误精准回指源节点）
        hoisted_line_spans: List[Tuple[int, int, str]] = []
        if self._hoisted_custom_fns:
            header.append("")
            header.append("# === 自定义蓝图节点隔离函数 ===")
            for _ntype, (_fn_name, fn_lines, origin_nid) in self._hoisted_custom_fns.items():
                header.append("")
                start_ln = len(header) + 1
                header.extend(fn_lines)
                end_ln = len(header)
                if origin_nid:
                    hoisted_line_spans.append((start_ln, end_ln, origin_nid))

        if self.need_cb_handle:
            header.extend([
                "",
                "",
                "class _CbHandle:",
                "    def __init__(self, off_fn: Any) -> None:",
                "        self._off = off_fn",
                "",
                "    def remove(self) -> None:",
                "        try:",
                "            self._off()",
                "        except Exception:",
                "            pass",
            ])

        if self.need_ui_layout:
            header.extend([
                "",
                "",
                "def _bp_ui_get(layout_id: str, *, auto_load: bool = True, visible: bool = True) -> Any:",
                "    lid = str(layout_id or '').strip()",
                "    if not lid:",
                "        return None",
                "    views = getattr(_ui_loader, '_ACTIVE_VIEWS', None)",
                "    if isinstance(views, dict):",
                "        v = views.get(lid)",
                "        if v is not None and not getattr(v, '_destroyed', False):",
                "            return v",
                "    if not auto_load:",
                "        return None",
                "    try:",
                "        return _ui_loader.load_ui_layout(lid, visible=visible)",
                "    except Exception:",
                "        return None",
            ])

        header.extend([
            "",
            "",
            "def _cleanup_handles(handles: list[Any]) -> None:",
            "    for h in list(handles):",
            "        if hasattr(h, 'remove'):",
            "            h.remove()",
            "        elif hasattr(h, 'destroy'):",
            "            h.destroy()",
            "    handles.clear()",
            "",
            "",
            "def register() -> list[Any]:",
            '    """注册当前蓝图触发器（热重载安全：reload 时自动先清理旧版本订阅与计时器）。"""',
            "    global _REGISTERED",
            "    if _REGISTERED:",
            "        return _handles",
            "    _reg_map = getattr(sys, '_war3py_bp_registry', None)",
            "    if _reg_map is None:",
            "        _reg_map = {}",
            "        setattr(sys, '_war3py_bp_registry', _reg_map)",
            "    _old = _reg_map.get(_BLUEPRINT_ID)",
            "    if _old is not None and _old is not _handles:",
            "        _cleanup_handles(_old)",
            "    _reg_map[_BLUEPRINT_ID] = _handles",
            "    _REGISTERED = True",
        ])

        if register_blocks:
            header.extend(_indent_tagged(register_blocks, 1))
        else:
            header.append("    pass")

        header.extend([
            "    return _handles",
            "",
            "",
            "def unregister() -> None:",
            '    """注销当前蓝图已绑定的所有事件订阅、计时器、区域监听与原生触发器。"""',
            "    global _REGISTERED",
            "    _cleanup_handles(_handles)",
            "    _reg_map = getattr(sys, '_war3py_bp_registry', None)",
            "    if isinstance(_reg_map, dict) and _reg_map.get(_BLUEPRINT_ID) is _handles:",
            "        _reg_map.pop(_BLUEPRINT_ID, None)",
        ])
        if self.need_once_flags:
            header.append("    _once_flags.clear()")
        if self.need_node_state:
            header.append("    _node_state.clear()")
        if self.custom_bp_events:
            header.append("    _custom_events.clear()")
        header.extend([
            "    _REGISTERED = False",
            "",
        ])

        if self.doc.get("auto_register", True):
            header.extend([
                "",
                "register()",
                "",
            ])

        # 剥离内部 Source Map 标记，生成最终纯净代码与精确行号映射表
        clean_lines: List[str] = []
        node_line_map: Dict[str, Tuple[int, int]] = {}
        for idx, raw_ln in enumerate(header, start=1):
            if raw_ln.startswith(_SRC_TAG_PREFIX):
                sep = raw_ln.find("\x00", len(_SRC_TAG_PREFIX))
                nid = raw_ln[len(_SRC_TAG_PREFIX) : sep]
                body = raw_ln[sep + 1 :]
                clean_lines.append(body)
                if nid not in node_line_map:
                    node_line_map[nid] = (idx, idx)
                else:
                    s0, _e0 = node_line_map[nid]
                    node_line_map[nid] = (s0, idx)
            else:
                clean_lines.append(raw_ln)

        code = "\n".join(clean_lines)

        try:
            ast.parse(code)
        except SyntaxError as exc:
            err_nid: Optional[str] = None
            if exc.lineno is not None:
                # 反向定位到包含报错行号且跨度最窄的蓝图节点（精准跳到出错的内联/自定义节点！）
                best_span = 10**9
                for nid_cand, (s_ln, e_ln) in node_line_map.items():
                    if s_ln <= exc.lineno <= e_ln and (e_ln - s_ln) < best_span:
                        best_span = e_ln - s_ln
                        err_nid = nid_cand
                if err_nid is None:
                    for s_ln, e_ln, origin_nid in hoisted_line_spans:
                        if s_ln <= exc.lineno <= e_ln:
                            err_nid = origin_nid
                            break
            self._add_error(f"生成的 Python 代码存在语法错误（第 {exc.lineno} 行）：{exc.msg}", node_id=err_nid)

        return CompileResult(
            code=code,
            warnings=self.warnings,
            errors=self.errors,
            diagnostics=self.diagnostics,
            event_count=len(event_nodes),
            unreachable_nodes=unreachable,
            node_line_map=node_line_map,
        )


def compile_blueprint(doc: Dict[str, Any], *, trace: bool = False) -> CompileResult:
    """将蓝图文档编译为独立 Python 代码并进行 AST 语法检查与源码映射（trace=True 仅供试运行使用）。"""
    return _BlueprintCompiler(doc, trace=trace).compile()


def resolve_blueprint_dirs(project_root: Path) -> Tuple[Path, Path]:
    src_dir = project_root / "src"
    if src_dir.is_dir():
        return src_dir / "blueprints", src_dir / "trigger" / "blueprints"
    return project_root / "blueprints", project_root / "trigger" / "blueprints"


def resolve_trigger_init_path(project_root: Path) -> Path:
    src_dir = project_root / "src"
    if src_dir.is_dir():
        return src_dir / "trigger" / "__init__.py"
    return project_root / "trigger" / "__init__.py"


def is_trigger_init_wired(project_root: Path) -> bool:
    init_path = resolve_trigger_init_path(project_root)
    if not init_path.is_file():
        return False
    text = init_path.read_text(encoding="utf-8", errors="ignore")
    return "import blueprints" in text


def ensure_trigger_init_imports_blueprints(project_root: Path) -> Tuple[bool, Path]:
    init_path = resolve_trigger_init_path(project_root)
    init_path.parent.mkdir(parents=True, exist_ok=True)
    if init_path.is_file():
        text = init_path.read_text(encoding="utf-8", errors="ignore")
        if "import blueprints" in text:
            return False, init_path
        sep = "" if (not text or text.endswith("\n")) else "\n"
        text = text + sep + "from . import blueprints  # noqa: F401  # PY作图小助手蓝图自动接入\n"
        init_path.write_text(text, encoding="utf-8")
        return True, init_path
    init_path.write_text(
        "# -*- coding: utf-8 -*-\n"
        "from . import blueprints  # noqa: F401  # PY作图小助手蓝图自动接入\n",
        encoding="utf-8",
    )
    return True, init_path


def sync_blueprints_init(output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    modules = sorted(
        p.stem
        for p in output_dir.glob("*.py")
        if p.name != "__init__.py" and p.stem.isidentifier()
    )
    lines = [
        "# -*- coding: utf-8 -*-",
        '"""自动生成的蓝图触发器包汇总入口（由 PY作图小助手维护）。"""',
        "from __future__ import annotations",
        "",
    ]
    for mod in modules:
        lines.append(f"from . import {mod}  # noqa: F401")
    lines.extend([
        "",
        "__all__ = [",
    ])
    for mod in modules:
        lines.append(f"    {mod!r},")
    lines.append("]")
    lines.append("")

    init_path = output_dir / "__init__.py"
    init_path.write_text("\n".join(lines), encoding="utf-8")
    return init_path


def compile_and_write_blueprint(doc: Dict[str, Any], project_root: Path) -> Tuple[CompileResult, Optional[Path]]:
    norm = normalize_blueprint_doc(doc)
    res = compile_blueprint(norm)
    if not res.ok:
        return res, None
    _, out_dir = resolve_blueprint_dirs(project_root)
    out_dir.mkdir(parents=True, exist_ok=True)
    mod_name = sanitize_identifier(norm["id"], "bp_trigger")
    out_path = out_dir / f"{mod_name}.py"
    out_path.write_text(res.code, encoding="utf-8")
    sync_blueprints_init(out_dir)
    return res, out_path


def compile_all_blueprints(project_root: Path) -> Tuple[int, List[Tuple[str, List[str]]]]:
    from .schema import load_blueprint_file

    bp_dir, out_dir = resolve_blueprint_dirs(project_root)
    if not bp_dir.is_dir():
        return 0, []
    ok_count = 0
    failed: List[Tuple[str, List[str]]] = []
    for p in sorted(bp_dir.glob("*.bp.json")):
        try:
            doc = load_blueprint_file(p)
            res, out_path = compile_and_write_blueprint(doc, project_root)
            if res.ok and out_path is not None:
                ok_count += 1
            else:
                failed.append((p.name, list(res.errors)))
        except Exception as exc:
            failed.append((p.name, [str(exc)]))
    if out_dir.is_dir():
        sync_blueprints_init(out_dir)
    return ok_count, failed


# ---------------------------------------------------------------------------
# 蓝图资源依赖提取与静态缺失审计（模型 / 音效 / 贴图 / UI 布局 / 配表 / 物编）
# ---------------------------------------------------------------------------

_WAR3_MPQ_PREFIXES: Tuple[str, ...] = (
    "abilities\\",
    "units\\",
    "objects\\",
    "sound\\",
    "replaceabletextures\\",
    "ui\\",
    "textures\\",
    "doodads\\",
    "buildings\\",
    "environment\\",
    "sharedmodels\\",
    "splats\\",
)

_OBJ_PICKER_TO_CAT: Dict[str, str] = {
    "unit_id": "unit",
    "item_id": "item",
    "ability_id": "ability",
    "buff_id": "buff",
    "upgrade_id": "upgrade",
    "destructable_id": "destructable",
    "doodad_id": "doodad",
}


def extract_blueprint_resources(doc: Dict[str, Any]) -> Dict[str, Any]:
    """扫描单张蓝图引用的全部外部资源路径与对象 ID，返回结构化依赖清单。"""
    norm = normalize_blueprint_doc(doc)
    embedded = dict(norm.get("custom_node_defs") or {})
    connected_inputs: Set[Tuple[str, str]] = {
        (e["to_node"], e["to_pin"]) for e in norm.get("edges", [])
    }

    models: List[Tuple[str, str]] = []
    sounds: List[Tuple[str, str]] = []
    images: List[Tuple[str, str]] = []
    ui_layouts: List[Tuple[str, str]] = []
    data_tables: List[Tuple[str, str]] = []
    objects: Dict[str, List[Tuple[str, str]]] = {cat: [] for cat in _OBJ_PICKER_TO_CAT.values()}

    for n in norm.get("nodes", []):
        nid = str(n.get("id") or "")
        nd = resolve_any_node_def(str(n.get("type") or ""), embedded_custom_specs=embedded)
        if nd is None:
            continue
        vals = n.get("values") or {}
        for p in nd.inputs:
            if p.pin_type == "exec" or not p.picker:
                continue
            if (nid, p.name) in connected_inputs:
                continue
            raw_v = str(vals.get(p.name, p.default if p.default is not None else "") or "").strip()
            if not raw_v:
                continue
            if p.picker == "model":
                models.append((nid, raw_v))
            elif p.picker == "sound":
                sounds.append((nid, raw_v))
            elif p.picker == "image":
                images.append((nid, raw_v))
            elif p.picker == "ui_layout":
                ui_layouts.append((nid, raw_v))
            elif p.picker == "data_table":
                data_tables.append((nid, raw_v))
            elif p.picker in _OBJ_PICKER_TO_CAT:
                objects[_OBJ_PICKER_TO_CAT[p.picker]].append((nid, raw_v))

    return {
        "models": models,
        "sounds": sounds,
        "images": images,
        "ui_layouts": ui_layouts,
        "data_tables": data_tables,
        "objects": objects,
    }


def _local_asset_exists(
    rel_path: str,
    project_root: Optional[Path],
    map_lni_dir: Optional[Path],
    kind: str,
) -> bool:
    norm_rel = rel_path.replace("\\", "/").lstrip("./")
    if not norm_rel:
        return True
    p_abs = Path(rel_path)
    if p_abs.is_absolute() and p_abs.is_file():
        return True

    stripped = norm_rel
    if stripped.lower().startswith("src/assets/"):
        stripped = stripped[11:]
    elif stripped.lower().startswith("assets/"):
        stripped = stripped[7:]

    cands = [norm_rel]
    if stripped != norm_rel:
        cands.append(stripped)
    if kind == "model":
        for c in list(cands):
            low = c.lower()
            if low.endswith(".mdl"):
                cands.append(c[:-4] + ".mdx")
            elif low.endswith(".mdx"):
                cands.append(c[:-4] + ".mdl")

    roots: List[Path] = []
    if project_root is not None:
        roots.extend([project_root / "assets", project_root / "src" / "assets", project_root])
    if map_lni_dir is not None:
        roots.append(map_lni_dir / "resource")

    for r in roots:
        if not r.is_dir():
            continue
        for rel in cands:
            if (r / rel).is_file():
                return True
    return False


def audit_blueprint_resources(
    doc: Dict[str, Any],
    *,
    project_root: Optional[Path] = None,
    map_lni_dir: Optional[Path] = None,
) -> List[CompileDiagnostic]:
    """静态审计蓝图引用的自定义模型/音效/贴图、UI 布局与策划配表是否存在，返回可点击跳转的诊断项。"""
    from .catalog import scan_project_data_tables, scan_project_ui_layouts

    diags: List[CompileDiagnostic] = []
    if project_root is None:
        return diags

    refs = extract_blueprint_resources(doc)

    ui_cat = scan_project_ui_layouts(project_root)
    known_lids = {lid for lid, _ in ui_cat.layouts}
    for nid, lid in refs["ui_layouts"]:
        if lid not in known_lids:
            diags.append(
                CompileDiagnostic(
                    level="warning",
                    message=f"缺少 UI 布局文件「{lid}.ui.json」（可在 🎨 UI 设计器中新建）",
                    node_id=nid,
                )
            )

    known_tables = set(scan_project_data_tables(project_root))
    for nid, tname in refs["data_tables"]:
        if tname not in known_tables:
            diags.append(
                CompileDiagnostic(
                    level="warning",
                    message=f"未找到策划配表「{tname}」（请检查 tables/ 或 src/data/）",
                    node_id=nid,
                )
            )

    kind_labels = {"model": "模型/特效", "sound": "音效/音乐", "image": "贴图/图标"}
    for kind, key in (("model", "models"), ("sound", "sounds"), ("image", "images")):
        for nid, raw_path in refs[key]:
            norm_win = raw_path.replace("/", "\\").lstrip("\\").lower()
            if any(norm_win.startswith(pref) for pref in _WAR3_MPQ_PREFIXES):
                continue
            if not _local_asset_exists(raw_path, project_root, map_lni_dir, kind):
                diags.append(
                    CompileDiagnostic(
                        level="warning",
                        message=f"缺少本地{kind_labels[kind]}资源「{raw_path}」（点击节点可通过资源浏览器选择或导入）",
                        node_id=nid,
                    )
                )

    return diags
