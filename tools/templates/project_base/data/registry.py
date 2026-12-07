# -*- coding: utf-8 -*-
"""
数据配置表与动态模板渲染中心（data.registry）

独立于自动生成的 `data/__init__.py`，提供完整的静态配表管理与富文本模板渲染：
1. `FieldRule` / `ConfigSchema` : 字段类型、必填、默认值、区间/枚举校验与标准化
2. `TableView`                  : 只读索引视图（主键 O(1) 查询、多二级索引、条件过滤）
3. `ConfigRegistry`             : 统一配置表注册、自动从 `data.load_table` 加载或内存注册、热重载回调
4. `render_template`            : 安全 AST 白名单公式与富文本模板引擎（支持 `{unit.攻击}` 与 `{level * 50 + unit.智力 * 1.5:.0f}`）
   - 读取单位属性强制走 `get_readonly()`，在本地 UI/Tooltip 渲染中 100% 零异步风险。
"""
from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple, Type

from data import load_table as _raw_load_table, reload_tables as _raw_reload_tables


# ---------------------------------------------------------------------------
# 1. Schema 定义与校验
# ---------------------------------------------------------------------------

class ConfigValidationError(ValueError):
    """配表校验失败异常。"""


@dataclass(frozen=True)
class FieldRule:
    """单字段校验规则。"""

    field_type: Optional[Type[Any] | Tuple[Type[Any], ...]] = None
    required: bool = False
    default: Any = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    choices: Optional[Sequence[Any]] = None
    validator: Optional[Callable[[Any], bool]] = None

    def validate(self, table_name: str, row_key: Any, field_name: str, value: Any) -> Any:
        if value is None:
            if self.required:
                raise ConfigValidationError(
                    f"[{table_name}#{row_key}] 缺少必填字段 '{field_name}'"
                )
            return self.default

        # 兼容 int -> float 隐式提升
        if self.field_type is not None:
            if self.field_type is float and isinstance(value, (int, float)) and not isinstance(value, bool):
                value = float(value)
            elif not isinstance(value, self.field_type) or (
                isinstance(value, bool) and self.field_type in (int, float)
            ):
                raise ConfigValidationError(
                    f"[{table_name}#{row_key}] 字段 '{field_name}' 类型错误: "
                    f"期望 {self.field_type}, 实际 {type(value).__name__} ({value!r})"
                )

        if self.min_value is not None and value < self.min_value:
            raise ConfigValidationError(
                f"[{table_name}#{row_key}] 字段 '{field_name}' 值 {value} 小于下限 {self.min_value}"
            )
        if self.max_value is not None and value > self.max_value:
            raise ConfigValidationError(
                f"[{table_name}#{row_key}] 字段 '{field_name}' 值 {value} 大于上限 {self.max_value}"
            )
        if self.choices is not None and value not in self.choices:
            raise ConfigValidationError(
                f"[{table_name}#{row_key}] 字段 '{field_name}' 值 {value!r} 不在允许集合 {list(self.choices)} 中"
            )
        if self.validator is not None and not self.validator(value):
            raise ConfigValidationError(
                f"[{table_name}#{row_key}] 字段 '{field_name}' 未通过自定义校验 ({value!r})"
            )
        return value


@dataclass
class ConfigSchema:
    """整表 Schema 定义。"""

    fields: Dict[str, FieldRule] = field(default_factory=dict)
    allow_extra: bool = True

    def validate_row(self, table_name: str, row: Dict[str, Any], id_field: str = "id") -> Dict[str, Any]:
        if not isinstance(row, dict):
            raise ConfigValidationError(f"[{table_name}] 行数据必须为 dict，实际为 {type(row).__name__}")
        row_key = row.get(id_field, "<unknown>")
        out: Dict[str, Any] = {}
        for fname, rule in self.fields.items():
            raw_val = row.get(fname, None)
            out[fname] = rule.validate(table_name, row_key, fname, raw_val)
        for k, v in row.items():
            if k not in self.fields:
                if not self.allow_extra:
                    raise ConfigValidationError(f"[{table_name}#{row_key}] 存在未声明字段 '{k}'")
                out[k] = v
        return out


# ---------------------------------------------------------------------------
# 2. 只读索引视图 TableView
# ---------------------------------------------------------------------------

class TableView:
    """单张配置表的只读索引视图（确定性顺序、O(1) 主键与二级索引查询）。"""

    def __init__(
        self,
        name: str,
        rows: Sequence[Dict[str, Any]],
        *,
        id_field: str = "id",
        schema: Optional[ConfigSchema] = None,
        indexes: Sequence[str] = (),
    ) -> None:
        self.name: str = str(name)
        self.id_field: str = str(id_field)
        self.schema: Optional[ConfigSchema] = schema

        validated: List[Dict[str, Any]] = []
        primary: Dict[Any, Dict[str, Any]] = {}
        for idx, raw in enumerate(rows):
            row = schema.validate_row(self.name, raw, id_field=self.id_field) if schema else dict(raw)
            if self.id_field not in row:
                raise ConfigValidationError(f"[{self.name}] 第 {idx} 行缺少主键字段 '{self.id_field}'")
            key = row[self.id_field]
            if key in primary:
                raise ConfigValidationError(f"[{self.name}] 主键重复: {key!r}")
            primary[key] = row
            validated.append(row)

        self._rows: Tuple[Dict[str, Any], ...] = tuple(validated)
        self._primary: Dict[Any, Dict[str, Any]] = primary
        self._indexes: Dict[str, Dict[Any, Tuple[Dict[str, Any], ...]]] = {}
        for field_name in indexes:
            self.build_index(field_name)

    def __len__(self) -> int:
        return len(self._rows)

    def __contains__(self, key: Any) -> bool:
        return key in self._primary

    def all(self) -> Tuple[Dict[str, Any], ...]:
        """返回按表顺序排列的全部行（只读元组）。"""
        return self._rows

    def keys(self) -> List[Any]:
        return list(self._primary.keys())

    def get(self, key: Any, default: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        return self._primary.get(key, default)

    def require(self, key: Any) -> Dict[str, Any]:
        row = self._primary.get(key)
        if row is None:
            raise KeyError(f"[{self.name}] 未找到主键 {key!r}")
        return row

    def build_index(self, field_name: str) -> None:
        """为指定字段建立二级索引（按表顺序保序）。"""
        buckets: Dict[Any, List[Dict[str, Any]]] = {}
        for row in self._rows:
            val = row.get(field_name)
            buckets.setdefault(val, []).append(row)
        self._indexes[field_name] = {k: tuple(v) for k, v in buckets.items()}

    def find_by(self, field_name: str, value: Any) -> Tuple[Dict[str, Any], ...]:
        """按二级索引字段 O(1) 查询所有匹配行（若未建索引则自动惰性构建）。"""
        if field_name not in self._indexes:
            self.build_index(field_name)
        return self._indexes[field_name].get(value, ())

    def filter(self, predicate: Callable[[Dict[str, Any]], bool]) -> List[Dict[str, Any]]:
        return [r for r in self._rows if predicate(r)]


# ---------------------------------------------------------------------------
# 3. ConfigRegistry 配置注册中心
# ---------------------------------------------------------------------------

@dataclass
class _TableEntry:
    name: str
    id_field: str
    schema: Optional[ConfigSchema]
    indexes: Tuple[str, ...]
    loader: Callable[[], Sequence[Dict[str, Any]]]
    view: Optional[TableView] = None


class ConfigRegistry:
    """全局配置表注册与热重载中心。"""

    def __init__(self) -> None:
        self._entries: Dict[str, _TableEntry] = {}
        self._reload_hooks: List[Callable[[Optional[str]], None]] = []

    def register_table(
        self,
        name: str,
        rows: Optional[Sequence[Dict[str, Any]]] = None,
        *,
        id_field: str = "id",
        schema: Optional[ConfigSchema] = None,
        indexes: Sequence[str] = (),
        loader: Optional[Callable[[], Sequence[Dict[str, Any]]]] = None,
        eager: bool = True,
    ) -> TableView:
        """注册一张配置表。

        - 若提供 `rows`，使用该静态内存列表（适合代码定义表或单元测试）；
        - 若提供 `loader`，热重载时重新调用 `loader()`；
        - 两者都省略时，自动绑定 `data.load_table(name, force_reload=True)`。
        """
        if loader is not None:
            actual_loader = loader
        elif rows is not None:
            frozen_rows = [dict(r) for r in rows]
            actual_loader = lambda _r=frozen_rows: _r  # noqa: E731
        else:
            actual_loader = lambda _n=name: _raw_load_table(_n, force_reload=True)  # noqa: E731

        entry = _TableEntry(
            name=str(name),
            id_field=str(id_field),
            schema=schema,
            indexes=tuple(indexes),
            loader=actual_loader,
        )
        self._entries[entry.name] = entry
        if eager:
            return self._build_view(entry)
        return TableView(entry.name, (), id_field=entry.id_field, schema=entry.schema, indexes=entry.indexes)

    def _build_view(self, entry: _TableEntry) -> TableView:
        raw_rows = entry.loader()
        entry.view = TableView(
            entry.name,
            raw_rows,
            id_field=entry.id_field,
            schema=entry.schema,
            indexes=entry.indexes,
        )
        return entry.view

    def table(self, name: str) -> TableView:
        """获取指定表的 TableView；若未显式注册，则尝试按默认主键自动加载 JSON 表。"""
        entry = self._entries.get(name)
        if entry is None:
            return self.register_table(name, eager=True)
        if entry.view is None:
            return self._build_view(entry)
        return entry.view

    def get(self, table_name: str, key: Any, default: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        return self.table(table_name).get(key, default)

    def require(self, table_name: str, key: Any) -> Dict[str, Any]:
        return self.table(table_name).require(key)

    def has_table(self, name: str) -> bool:
        return name in self._entries

    def table_names(self) -> List[str]:
        return list(self._entries.keys())

    def on_reload(self, callback: Callable[[Optional[str]], None]) -> Callable[[], None]:
        """订阅配置热重载回调，返回取消订阅函数。"""
        self._reload_hooks.append(callback)

        def _unsub() -> None:
            if callback in self._reload_hooks:
                self._reload_hooks.remove(callback)

        return _unsub

    def reload(self, table_name: Optional[str] = None) -> None:
        """热重载单张表或全部已注册表，并通知所有订阅者。"""
        _raw_reload_tables()
        if table_name is not None:
            entry = self._entries.get(table_name)
            if entry is not None:
                self._build_view(entry)
        else:
            for entry in self._entries.values():
                self._build_view(entry)
        for cb in list(self._reload_hooks):
            cb(table_name)

    def clear(self) -> None:
        self._entries.clear()
        self._reload_hooks.clear()


config_registry = ConfigRegistry()


# ---------------------------------------------------------------------------
# 4. 安全 AST 表达式与动态 Tooltip 模板引擎
# ---------------------------------------------------------------------------

_PLACEHOLDER_RE = re.compile(r"\{([^{}]+)\}")

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_SAFE_FUNCS: Dict[str, Callable[..., Any]] = {
    "abs": abs,
    "min": min,
    "max": max,
    "round": round,
    "int": int,
    "float": float,
}


class _UnitReadonlyProxy:
    """只读单位属性代理：模板中 `{unit.攻击}` 或 `{unit.生命上限}` 强制走 `get_readonly()`，绝不改脏缓存。"""

    def __init__(self, unit: Any) -> None:
        self._unit = unit

    def __getattr__(self, name: str) -> Any:
        u = self._unit
        if u is None:
            return 0.0
        if name == "level":
            return getattr(u, "level", 1)
        if name == "name":
            return getattr(u, "name", "")
        attr_ctx = getattr(u, "_attributes", None)
        if attr_ctx is not None and hasattr(attr_ctx, "get_readonly"):
            return float(attr_ctx.get_readonly(name))
        if hasattr(u, "get_readonly"):
            return float(u.get_readonly(name))
        return getattr(u, name, 0.0)


def _eval_ast(node: ast.AST, env: Dict[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body, env)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float, str, bool)):
            return node.value
        raise ValueError(f"不支持的常量类型: {type(node.value).__name__}")
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        raise KeyError(f"模板变量未定义: {node.id}")
    if isinstance(node, ast.Attribute):
        if node.attr.startswith("_"):
            raise ValueError(f"禁止访问私有属性: {node.attr}")
        obj = _eval_ast(node.value, env)
        if isinstance(obj, dict):
            return obj[node.attr]
        return getattr(obj, node.attr)
    if isinstance(node, ast.Subscript):
        obj = _eval_ast(node.value, env)
        key = _eval_ast(node.slice, env)
        return obj[key]
    if isinstance(node, ast.BinOp):
        op_fn = _BIN_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError(f"不支持的二元运算符: {type(node.op).__name__}")
        return op_fn(_eval_ast(node.left, env), _eval_ast(node.right, env))
    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError(f"不支持的一元运算符: {type(node.op).__name__}")
        return op_fn(_eval_ast(node.operand, env))
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_FUNCS:
            raise ValueError("模板仅允许调用白名单数学函数 (abs/min/max/round/int/float)")
        fn = _SAFE_FUNCS[node.func.id]
        args = [_eval_ast(a, env) for a in node.args]
        return fn(*args)
    raise ValueError(f"不支持的模板表达式节点: {type(node).__name__}")


def _split_expr_and_format(token: str) -> Tuple[str, str]:
    """拆分 `{expr:fmt}`，忽略括号内的冒号。"""
    depth = 0
    for i, ch in enumerate(token):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif ch == ":" and depth == 0:
            return token[:i].strip(), token[i + 1 :].strip()
    return token.strip(), ""


def eval_formula(expr: str, context: Optional[Dict[str, Any]] = None, *, unit: Any = None) -> Any:
    """安全求值纯数值/变量公式（不使用 eval，仅允许 AST 白名单）。"""
    env: Dict[str, Any] = dict(context) if context else {}
    if unit is not None and "unit" not in env:
        env["unit"] = _UnitReadonlyProxy(unit)
    tree = ast.parse(expr, mode="eval")
    return _eval_ast(tree, env)


def render_template(
    template: str,
    context: Optional[Dict[str, Any]] = None,
    *,
    unit: Any = None,
    strict: bool = False,
) -> str:
    """渲染动态文本/Tooltip 模板。

    示例:
        render_template(
            "造成 |cffffcc00{base + level * 40 + unit.智力 * 1.5:.0f}|r 点伤害（冷却 {cd:.1f}s）",
            {"base": 100, "level": 2, "cd": 6.0},
            unit=hero,
        )
    """
    if not template or "{" not in template:
        return template or ""

    env: Dict[str, Any] = dict(context) if context else {}
    if unit is not None and "unit" not in env:
        env["unit"] = _UnitReadonlyProxy(unit)

    def _replace(match: re.Match[str]) -> str:
        raw_token = match.group(1)
        expr, fmt = _split_expr_and_format(raw_token)
        if not expr:
            return match.group(0)
        try:
            tree = ast.parse(expr, mode="eval")
            val = _eval_ast(tree, env)
            return format(val, fmt) if fmt else str(val)
        except Exception:
            if strict:
                raise
            return match.group(0)

    return _PLACEHOLDER_RE.sub(_replace, template)


__all__ = [
    "ConfigRegistry",
    "ConfigSchema",
    "ConfigValidationError",
    "FieldRule",
    "TableView",
    "config_registry",
    "eval_formula",
    "render_template",
]
