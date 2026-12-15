# -*- coding: utf-8 -*-
"""
war3py_studio/blueprint/simulator.py — UE5 风格蓝图内置沙盒试运行与执行路径追踪器

无需启动魔兽争霸3，0.1 秒内在隔离沙盒中运行编译后的 Python 触发器代码：
1. 自动模拟触发蓝图中的所有事件入口（开局 / 击杀 / 受伤 / 计时器 / 聊天命令 / 区域进出 / 自定义事件）。
2. 精确记录实际执行过的节点 ID 与连线 ID，供画布以 UE5 标志性炽橙色高亮展示执行路径。
3. 输出可读的局内动作日志（创建单位、伤害结算、Buff、击退、金币变化、飘字、屏幕提示、特效、运镜等）。
"""
from __future__ import annotations

import json
import math
import random
import sys
import traceback
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .compiler import compile_blueprint


@dataclass
class SimStep:
    step_index: int
    node_id: str
    visited_nodes: Set[str]
    visited_edges: Set[str]
    vars_snapshot: Dict[str, Any]
    log_count: int


@dataclass
class SimulationResult:
    ok: bool
    executed_nodes: Set[str] = field(default_factory=set)
    executed_edges: Set[str] = field(default_factory=set)
    steps: List[SimStep] = field(default_factory=list)
    first_breakpoint_step: Optional[int] = None
    logs: List[str] = field(default_factory=list)
    final_vars: Dict[str, Any] = field(default_factory=dict)
    error: str = ""


def simulate_blueprint(
    doc: Dict[str, Any],
    *,
    seed: int = 42,
    breakpoints: Optional[Set[str]] = None,
    project_root: Optional[Path] = None,
) -> SimulationResult:
    """在隔离模拟沙盒中试运行蓝图，返回时间旅行单步时间轴、执行路径高亮集合与可读日志。"""
    comp = compile_blueprint(doc, trace=True)
    if not comp.ok:
        return SimulationResult(ok=False, error="\n".join(comp.errors))

    rng = random.Random(seed)
    bp_set: Set[str] = set(breakpoints or ())
    executed_nodes: Set[str] = set()
    executed_edges: Set[str] = set()
    steps: List[SimStep] = []
    first_bp_step: List[Optional[int]] = [None]
    logs: List[str] = []
    sim_clock_ms = [10000]
    ns_ref: List[Dict[str, Any]] = [{}]

    def _trace_node(nid: str) -> None:
        s_nid = str(nid)
        executed_nodes.add(s_nid)
        idx = len(steps)
        if s_nid in bp_set and first_bp_step[0] is None:
            first_bp_step[0] = idx
        cur_vars = dict(ns_ref[0].get("_vars", {})) if isinstance(ns_ref[0].get("_vars"), dict) else {}
        steps.append(
            SimStep(
                step_index=idx,
                node_id=s_nid,
                visited_nodes=set(executed_nodes),
                visited_edges=set(executed_edges),
                vars_snapshot=cur_vars,
                log_count=len(logs),
            )
        )

    def _trace_edge(eid: str) -> None:
        executed_edges.add(str(eid))

    # ── 模拟核心运行时对象 ──
    class _SimEvents:
        GAME_START = "game:start"
        UNIT_CREATE = "unit:create"

    class _SimBus:
        def __init__(self) -> None:
            self.subs: Dict[str, List[Callable]] = {}

        def on(self, name: str, fn: Callable):
            self.subs.setdefault(str(name), []).append(fn)
            return types.SimpleNamespace(remove=lambda: None)

        def emit(self, name: str, *args: Any, **kwargs: Any) -> None:
            logs.append(f"📡 广播总线事件 `{name}` (args={len(args)})")
            for fn in list(self.subs.get(str(name), [])):
                fn(*args, **kwargs)

    class _SimPlayer:
        _pool: Dict[int, "_SimPlayer"] = {}

        def __init__(self, pid: int) -> None:
            self.id = pid
            self.game_ref = f"player_{pid}"
            self.gold = 500
            self.lumber = 50
            self._name = f"玩家{pid + 1}"

        @classmethod
        def get(cls, pid: int) -> "_SimPlayer":
            pid = max(0, min(15, int(pid)))
            if pid not in cls._pool:
                cls._pool[pid] = cls(pid)
            return cls._pool[pid]

        @classmethod
        def from_ref(cls, ref: Any) -> "_SimPlayer":
            if isinstance(ref, _SimPlayer):
                return ref
            return cls.get(0)

        @classmethod
        def local(cls) -> "_SimPlayer":
            return cls.get(0)

        @classmethod
        def all_players(cls, count: int = 4) -> List["_SimPlayer"]:
            return [cls.get(i) for i in range(max(0, min(16, int(count))))]

        def is_user(self) -> bool:
            return self.id < 4

        def is_playing(self) -> bool:
            return self.id < 2

        def is_enemy(self, other: Any) -> bool:
            oid = other.id if isinstance(other, _SimPlayer) else int(other)
            return (self.id < 6) != (oid < 6)

        def is_ally(self, other: Any) -> bool:
            return not self.is_enemy(other)

        def get_name(self) -> str:
            return self._name

        def add_gold(self, delta: int) -> int:
            self.gold = max(0, self.gold + int(delta))
            logs.append(f"💰 {self._name} 金币 {int(delta):+d} → 当前 {self.gold}")
            return self.gold

        def add_lumber(self, delta: int) -> int:
            self.lumber = max(0, self.lumber + int(delta))
            logs.append(f"🪵 {self._name} 木材 {int(delta):+d} → 当前 {self.lumber}")
            return self.lumber

        def send_message(self, text: str, duration: float = 8.0) -> None:
            logs.append(f"📢 屏幕消息 ({self._name}, {duration:.1f}s): {text}")

    class _SimUnit:
        def __init__(
            self,
            owner: _SimPlayer,
            unit_id: str = "hfoo",
            name: str = "单位",
            x: float = 0.0,
            y: float = 0.0,
            alive: bool = True,
        ) -> None:
            self.owner = owner
            self.type_code = unit_id
            self.name = name
            self.game_ref = f"unit_{id(self)}"
            self.x = float(x)
            self.y = float(y)
            self._alive = alive
            self.is_destroyed = False
            self.life = 1000.0
            self.max_life = 1000.0
            self.attrs: Dict[str, float] = {"生命": 1000.0, "生命上限": 1000.0, "攻击": 80.0, "护甲": 5.0, "移速": 300.0}
            self.buffs: Dict[str, Any] = {}

        def __repr__(self) -> str:
            return f"{self.name}[{self.type_code}]"

        @classmethod
        def create(cls, player: Any, unit_id: str, x: float, y: float, facing: float = 270.0) -> "_SimUnit":
            p = player if isinstance(player, _SimPlayer) else _SimPlayer.get(0)
            u = cls(p, str(unit_id), f"新单位({unit_id})", x, y)
            logs.append(f"🧱 创建单位 `{unit_id}` (归属 {p.get_name()}) @ ({x:.0f}, {y:.0f})")
            return u

        @classmethod
        def from_ref(cls, ref: Any) -> "_SimUnit":
            if isinstance(ref, _SimUnit):
                return ref
            return cls(_SimPlayer.get(0), "hfoo", f"原生单位({ref})")

        def is_alive(self) -> bool:
            return self._alive and not self.is_destroyed

        def get_position(self) -> Tuple[float, float]:
            return (self.x, self.y)

        def set_xy(self, x: float, y: float) -> None:
            self.x, self.y = float(x), float(y)
            logs.append(f"🧭 移动 {self} → ({x:.0f}, {y:.0f})")

        def kill(self, killer: Any = None) -> None:
            self._alive = False
            logs.append(f"💀 击杀 {self} (击杀者: {killer})")

        def remove(self) -> None:
            self.is_destroyed = True
            logs.append(f"🗑 移除 {self}")

        def add(self, attr: str, val: float) -> None:
            self.attrs[attr] = self.attrs.get(attr, 0.0) + float(val)
            logs.append(f"📈 属性 {self}.{attr} {float(val):+g} → {self.attrs[attr]:g}")

        def set(self, attr: str, val: float) -> None:
            self.attrs[attr] = float(val)
            logs.append(f"📊 属性 {self}.{attr} = {float(val):g}")

        def get(self, attr: str) -> float:
            return float(self.attrs.get(attr, 0.0))

        def add_ability(self, aid: str) -> bool:
            logs.append(f"✨ {self} 获得技能 `{aid}`")
            return True

        def set_ability_level(self, aid: str, lvl: int) -> int:
            logs.append(f"⬆ {self} 技能 `{aid}` 等级设为 {lvl}")
            return lvl

        def set_animation(self, anim: str) -> None:
            logs.append(f"🎬 {self} 播放动画 `{anim}`")

        def revive_logic(self, x: float, y: float, hp_ratio: float = 1.0) -> None:
            self._alive = True
            self.x, self.y = float(x), float(y)
            logs.append(f"🌟 复活 {self} @ ({x:.0f}, {y:.0f}), 血量 {hp_ratio * 100:.0f}%")

    class _SimEffect:
        @classmethod
        def play_once(cls, model: str, x: float, y: float, duration_ms: int = 0, scale: float = 1.0):
            short = str(model).rsplit("\\", 1)[-1]
            logs.append(f"🎇 特效 `{short}` @ ({x:.0f}, {y:.0f}), 缩放 {scale:g}, {duration_ms}ms")
            return types.SimpleNamespace(destroy=lambda: None)

        @classmethod
        def create_target(cls, model: str, unit: Any, attach: str = "origin"):
            short = str(model).rsplit("\\", 1)[-1]
            logs.append(f"🎇 绑定特效 `{short}` → {unit}.{attach}")
            return types.SimpleNamespace(destroy=lambda: None)

    class _SimFloatingText:
        def spawn_on_unit(self, unit: Any, text: str, style: str = "info") -> None:
            logs.append(f"💬 飘字 [{style}] ({unit}): {text}")

    class _SimAudio:
        def play_ui(self, path: str, volume: int = 100) -> None:
            short = str(path).rsplit("\\", 1)[-1]
            logs.append(f"🔊 音效 `{short}` (音量 {volume})")

    class _SimCamera:
        def shake(self, intensity: float, duration_ms: int) -> None:
            logs.append(f"📳 屏幕震动 强度 {intensity:g} ({duration_ms}ms)")

        def smooth_to(self, x: float, y: float, duration_ms: int) -> None:
            logs.append(f"🎥 平滑运镜 → ({x:.0f}, {y:.0f}) ({duration_ms}ms)")

    class _SimRect:
        def __init__(self, x1: float, y1: float, x2: float, y2: float) -> None:
            self.min_x, self.max_x = min(x1, x2), max(x1, x2)
            self.min_y, self.max_y = min(y1, y2), max(y1, y2)

        @property
        def center(self) -> Tuple[float, float]:
            return ((self.min_x + self.max_x) * 0.5, (self.min_y + self.max_y) * 0.5)

        def random_point(self) -> Tuple[float, float]:
            return (rng.uniform(self.min_x, self.max_x), rng.uniform(self.min_y, self.max_y))

    sim_regions: List[Any] = []

    class _SimRegion:
        def __init__(self, name: str = "") -> None:
            self.name = name
            self.enter_cbs: List[Callable] = []
            self.leave_cbs: List[Callable] = []
            sim_regions.append(self)

        def add_rect(self, rect: _SimRect):
            return self

        def on_enter(self, cb: Callable):
            self.enter_cbs.append(cb)
            return lambda: None

        def on_leave(self, cb: Callable):
            self.leave_cbs.append(cb)
            return lambda: None

        def start_watch(self, poll_ms: int = 100):
            return self

        def destroy(self) -> None:
            pass

    class _SimTerrain:
        def knockback_unit(self, unit: Any, angle_rad: float, dist: float, dur: int) -> None:
            logs.append(f"💨 击退 {unit} 方向 {math.degrees(angle_rad):.0f}° 距离 {dist:.0f} ({dur}ms)")

    sim_timers: List[Tuple[str, int, Callable]] = []
    pending_waits: List[Tuple[int, Callable]] = []

    def _sim_loop(interval_ms: int, cb: Callable):
        sim_timers.append(("loop", int(interval_ms), cb))
        return types.SimpleNamespace(remove=lambda: None)

    def _sim_wait(delay_ms: int, cb: Callable):
        pending_waits.append((int(delay_ms), cb))
        return types.SimpleNamespace(remove=lambda: None)

    sim_chat_triggers: List[Tuple[str, Callable]] = []
    current_chat_text = [""]

    class _SimTrigger:
        def __init__(self) -> None:
            self.game_ref = f"trig_{id(self)}"
            self.keyword = ""
            self.actions: List[Callable] = []

        def add_action(self, fn: Callable) -> None:
            self.actions.append(fn)
            sim_chat_triggers.append((self.keyword, fn))

        def destroy(self) -> None:
            pass

    sim_triggers_by_ref: Dict[str, _SimTrigger] = {}
    orig_trig_init = _SimTrigger.__init__

    def _tracked_trig_init(self) -> None:
        orig_trig_init(self)
        sim_triggers_by_ref[self.game_ref] = self

    _SimTrigger.__init__ = _tracked_trig_init  # type: ignore[method-assign]

    class _SimCJ:
        def TriggerRegisterPlayerChatEvent(self, trig_ref, _player_ref, keyword, _exact):
            t = sim_triggers_by_ref.get(trig_ref)
            if t is not None:
                t.keyword = str(keyword)

        def GetTriggerPlayer(self):
            return _SimPlayer.get(0)

        def GetEventPlayerChatString(self):
            return current_chat_text[0]

        def IssuePointOrder(self, _u_ref, order: str, x: float, y: float):
            logs.append(f"🚩 下达命令 `{order}` → ({x:.0f}, {y:.0f})")

        def __getattr__(self, fn_name: str):
            def _dyn_cj(*args: Any):
                arg_str = ", ".join(repr(a) for a in args[:5])
                if len(args) > 5:
                    arg_str += ", ..."
                logs.append(f"🛡 [JASS] cj.{fn_name}({arg_str})")
                low = fn_name.lower()
                if "createunit" in low or low.endswith("unit"):
                    return hero
                if low.endswith("player"):
                    return _SimPlayer.get(0)
                if low.startswith("is"):
                    return True
                return 0

            return _dyn_cj

    class _SimJAPI:
        def __getattr__(self, fn_name: str):
            def _dyn_japi(*args: Any):
                arg_str = ", ".join(repr(a) for a in args[:5])
                if len(args) > 5:
                    arg_str += ", ..."
                logs.append(f"⚡ [JAPI] japi.{fn_name}({arg_str})")
                low = fn_name.lower()
                if low.endswith("unit"):
                    return hero
                if low.endswith("player"):
                    return _SimPlayer.get(0)
                if "_is" in low or low.startswith("dzis"):
                    return True
                return 0

            return _dyn_japi

    def _sim_id2i(code: str) -> int:
        s = str(code or "hfoo")[:4].ljust(4, "\x00")
        val = 0
        for ch in s.encode("latin1", errors="ignore"):
            val = (val << 8) | ch
        return val

    class _SimBuffSpec:
        def __init__(self, **kw: Any) -> None:
            self.kw = kw

    class _SimBuffMgr:
        def __init__(self, unit: _SimUnit) -> None:
            self.unit = unit

        def add(self, spec: _SimBuffSpec) -> None:
            bid = str(spec.kw.get("buff_id", ""))
            dur = spec.kw.get("duration_ms", 0)
            self.unit.buffs[bid] = spec
            logs.append(f"🧊 施加 Buff `{bid}` ({spec.kw.get('name', '')}, {dur}ms) → {self.unit}")

        def remove(self, bid: str) -> bool:
            self.unit.buffs.pop(str(bid), None)
            logs.append(f"🧼 移除 Buff `{bid}` ← {self.unit}")
            return True

        def has(self, bid: str) -> bool:
            return str(bid) in self.unit.buffs

    class _SimDamageKind:
        PHYSICAL = "PHYSICAL"
        MAGICAL = "MAGICAL"
        PURE = "PURE"

    def _sim_deal_damage(src: Any, tgt: Any, amt: float, kind: str = "PHYSICAL", can_crit: bool = True):
        logs.append(f"⚔ 造成 {kind} 伤害 {float(amt):.1f}: {src} → {tgt}")
        return types.SimpleNamespace(source=src, target=tgt, final_damage=float(amt), is_critical=False, killed=False)

    hero = _SimUnit(_SimPlayer.get(0), "Hpal", "英雄(圣骑士)", x=0.0, y=0.0, alive=True)
    enemy1 = _SimUnit(_SimPlayer.get(11), "hfoo", "敌军步兵A", x=220.0, y=40.0, alive=True)
    enemy2 = _SimUnit(_SimPlayer.get(11), "hfoo", "敌军步兵B", x=-160.0, y=180.0, alive=True)

    def _sim_units_in_circle(x: float, y: float, radius: float, **kw: Any) -> List[_SimUnit]:
        logs.append(f"🎯 圆形选区 ({x:.0f}, {y:.0f}) R={radius:.0f} → 命中 2 个模拟敌军")
        return [enemy1, enemy2]

    class _SimMissile:
        @classmethod
        def launch_line(cls, source: Any, tx: float, ty: float, on_hit: Optional[Callable] = None, **kw: Any):
            logs.append(f"🚀 发射弹道 ({source}) → ({tx:.0f}, {ty:.0f}), 速度 {kw.get('speed', 900)}")
            if on_hit is not None:
                logs.append(f"💥 模拟弹道命中 {enemy1}")
                on_hit(types.SimpleNamespace(), enemy1)
            return types.SimpleNamespace()

    sim_bus = _SimBus()

    # 装配临时模拟模块
    fake_core = types.ModuleType("core")
    fake_core.Events = _SimEvents  # type: ignore[attr-defined]
    fake_core.bus = sim_bus  # type: ignore[attr-defined]
    fake_core.Player = _SimPlayer  # type: ignore[attr-defined]
    fake_core.Unit = _SimUnit  # type: ignore[attr-defined]
    fake_core.Effect = _SimEffect  # type: ignore[attr-defined]
    fake_core.floating_text = _SimFloatingText()  # type: ignore[attr-defined]
    fake_core.audio = _SimAudio()  # type: ignore[attr-defined]
    fake_core.camera = _SimCamera()  # type: ignore[attr-defined]
    fake_core.Rect = _SimRect  # type: ignore[attr-defined]
    fake_core.Region = _SimRegion  # type: ignore[attr-defined]
    fake_core.terrain = _SimTerrain()  # type: ignore[attr-defined]
    fake_core.Trigger = _SimTrigger  # type: ignore[attr-defined]
    fake_core.loop = _sim_loop  # type: ignore[attr-defined]
    fake_core.wait = _sim_wait  # type: ignore[attr-defined]
    fake_core.clock = lambda: sim_clock_ms[0]  # type: ignore[attr-defined]
    fake_core.in_war3 = lambda: True  # type: ignore[attr-defined]
    fake_core.log_info = lambda s: logs.append(f"📝 [Log] {s}")  # type: ignore[attr-defined]
    fake_core.log_warn = lambda s: logs.append(f"⚠ [Warn] {s}")  # type: ignore[attr-defined]
    fake_core.log_error = lambda s: logs.append(f"❌ [Error] {s}")  # type: ignore[attr-defined]
    fake_core.rand_int = lambda lo, hi: rng.randint(min(int(lo), int(hi)), max(int(lo), int(hi)))  # type: ignore[attr-defined]
    fake_core.rand_float = lambda lo, hi: rng.uniform(float(lo), float(hi))  # type: ignore[attr-defined]
    fake_core.rand_chance = lambda p: rng.random() < float(p)  # type: ignore[attr-defined]

    fake_m01 = types.ModuleType("core.m01_platform")
    fake_m01.cj = _SimCJ()  # type: ignore[attr-defined]

    fake_combat = types.ModuleType("combat")
    fake_c02 = types.ModuleType("combat.c02_buff")
    fake_c02.BuffSpec = _SimBuffSpec  # type: ignore[attr-defined]
    fake_c02.get_buffs = lambda u: _SimBuffMgr(u)  # type: ignore[attr-defined]
    fake_c03 = types.ModuleType("combat.c03_damage")
    fake_c03.DamageKind = _SimDamageKind  # type: ignore[attr-defined]
    fake_c03.deal_damage = _sim_deal_damage  # type: ignore[attr-defined]
    fake_c05 = types.ModuleType("combat.c05_group")
    fake_c05.units_in_circle = _sim_units_in_circle  # type: ignore[attr-defined]
    fake_c06 = types.ModuleType("combat.c06_missile")
    fake_c06.Missile = _SimMissile  # type: ignore[attr-defined]

    class _SimBJ:
        def __getattr__(self, name: str):
            def _stub(*args: Any, **kwargs: Any):
                arg_str = ", ".join(repr(a) for a in args[:4])
                logs.append(f"📘 [BJ] bj.{name}({arg_str})")
                if name.startswith("Is"):
                    return True
                if name.startswith(("GetRandom", "R", "Distance", "Angle")):
                    return 1.0
                if name.startswith(("I", "Count")):
                    return 1
                return 0
            return _stub

    class _SimAI:
        def __getattr__(self, name: str):
            def _stub(*args: Any, **kwargs: Any):
                arg_str = ", ".join(repr(a) for a in args[:4])
                logs.append(f"🤖 [AI] jass_ai.{name}({arg_str})")
                if name.startswith(("Is", "CaptainAt", "CaptainIn", "CaptainIs", "Creeps", "Town")):
                    return True
                return 0
            return _stub

    class _SimJVars:
        def __getattr__(self, name: str):
            if name == "bj_PI":
                return math.pi
            if name == "bj_DEGTORAD":
                return math.pi / 180.0
            if name == "bj_RADTODEG":
                return 180.0 / math.pi
            if name == "bj_MAX_PLAYERS":
                return 12
            return f"jvars.{name}"

    fake_jass = types.ModuleType("jass")
    fake_jass.common = fake_m01.cj  # type: ignore[attr-defined]
    fake_jass.japi = _SimJAPI()  # type: ignore[attr-defined]
    fake_jass.code = _SimBJ()  # type: ignore[attr-defined]
    fake_jass.ai = _SimAI()  # type: ignore[attr-defined]
    fake_jass.variables = _SimJVars()  # type: ignore[attr-defined]
    fake_utils = types.ModuleType("utils")
    fake_id_tools = types.ModuleType("utils.id_tools")
    fake_id_tools.ID2I = _sim_id2i  # type: ignore[attr-defined]

    # 模拟策划配表 data.get_row（若项目存在 src/data/<name>.json 则读真实配表！）
    def _sim_data_get_row(name: str, key: Any, id_field: str = "id") -> Any:
        if project_root is not None:
            jpath = project_root / "src" / "data" / f"{name}.json"
            if jpath.is_file():
                try:
                    rows = json.loads(jpath.read_text(encoding="utf-8"))
                    if isinstance(rows, list):
                        for r in rows:
                            if isinstance(r, dict) and str(r.get(id_field)) == str(key):
                                return r
                except Exception:
                    pass
        return {"id": key, "name": f"{name}[{key}]", "value": 100}

    fake_data = types.ModuleType("data")
    fake_data.get_row = _sim_data_get_row  # type: ignore[attr-defined]
    fake_data.load_table = lambda _name, force_reload=False: []  # type: ignore[attr-defined]

    # 模拟 UI 子系统（ImGui 布局加载器 / 本地交互 / 联机同步点击 / 全屏预警）
    sim_ui_actions: List[Tuple[str, Callable]] = []
    sim_ui_sync_handlers: Dict[str, List[Callable]] = {}
    sim_active_views: Dict[str, Any] = {}

    class _SimImGuiOverlay:
        def on_action(self, prefix: str, fn: Callable) -> None:
            sim_ui_actions.append((str(prefix or ""), fn))

        def off_action(self, fn: Callable) -> None:
            sim_ui_actions[:] = [(p, f) for p, f in sim_ui_actions if f is not fn]

        def flush(self) -> bool:
            return True

        def screen_flash(self, color: str = "#FF303088", duration: float = 0.45, mode: int = 1) -> bool:
            mode_lbl = "全屏闪光" if int(mode) == 0 else "预警暗角"
            logs.append(f"🎨 UI {mode_lbl}: color={color}, duration={duration:g}s")
            return True

    class _SimUISync:
        def on(self, sync_key: str, fn: Callable) -> Callable:
            sim_ui_sync_handlers.setdefault(str(sync_key), []).append(fn)
            return fn

        def off(self, sync_key: str, fn: Optional[Callable] = None) -> None:
            if fn is None:
                sim_ui_sync_handlers.pop(str(sync_key), None)
            elif str(sync_key) in sim_ui_sync_handlers and fn in sim_ui_sync_handlers[str(sync_key)]:
                sim_ui_sync_handlers[str(sync_key)].remove(fn)

        def emit_click(self, sync_key: str, data: Any = None) -> bool:
            logs.append(f"📡 广播 UI 联机点击 `{sync_key}` (data={data!r})")
            for fn in list(sim_ui_sync_handlers.get(str(sync_key), [])):
                fn(_SimPlayer.get(0), None, data)
            return True

    class _SimLayoutView:
        def __init__(self, layout_id: str, visible: bool = True, data: Optional[Dict[str, Any]] = None) -> None:
            self.layout_id = str(layout_id)
            self._visible = bool(visible)
            self._data: Dict[str, Any] = dict(data or {})
            self._destroyed = False
            sim_active_views[self.layout_id] = self
            logs.append(f"🖼 加载 UI 布局 `{self.layout_id}` (visible={self._visible})")

        def show(self) -> None:
            self._visible = True
            logs.append(f"👁 显示 UI 布局 `{self.layout_id}`")

        def hide(self) -> None:
            self._visible = False
            logs.append(f"🙈 隐藏 UI 布局 `{self.layout_id}`")

        def set_data(self, **kwargs: Any) -> "_SimLayoutView":
            self._data.update(kwargs)
            pairs = ", ".join(f"{k}={v!r}" for k, v in kwargs.items())
            logs.append(f"📝 更新 UI `{self.layout_id}` 数据: {pairs}")
            return self

        def update(self, data: Dict[str, Any]) -> "_SimLayoutView":
            if isinstance(data, dict):
                self._data.update(data)
                pairs = ", ".join(f"{k}={v!r}" for k, v in data.items())
                logs.append(f"📝 批量更新 UI `{self.layout_id}`: {pairs}")
            return self

        def destroy(self) -> None:
            self._destroyed = True
            sim_active_views.pop(self.layout_id, None)

    sim_imgui_overlay = _SimImGuiOverlay()
    sim_ui_sync = _SimUISync()

    def _sim_load_ui_layout(name_or_path: Any, *, data: Optional[Dict[str, Any]] = None, visible: bool = True) -> _SimLayoutView:
        lid = str(name_or_path).replace("\\", "/").rsplit("/", 1)[-1]
        if lid.endswith(".ui.json"):
            lid = lid[:-8]
        return _SimLayoutView(lid, visible=visible, data=data)

    def _sim_hide_native_ui(*, keep_minimap: bool = False) -> None:
        logs.append(f"🖥 隐藏魔兽原生 UI (保留小地图={bool(keep_minimap)})")

    fake_ui = types.ModuleType("ui")
    fake_ui_imgui = types.ModuleType("ui.u14_imgui_bridge")
    fake_ui_sync = types.ModuleType("ui.u11_sync_bridge")
    fake_ui_loader = types.ModuleType("ui.u16_layout_loader")
    fake_ui_imgui.imgui_overlay = sim_imgui_overlay  # type: ignore[attr-defined]
    fake_ui_sync.ui_sync = sim_ui_sync  # type: ignore[attr-defined]
    fake_ui_loader._ACTIVE_VIEWS = sim_active_views  # type: ignore[attr-defined]
    fake_ui_loader.load_ui_layout = _sim_load_ui_layout  # type: ignore[attr-defined]
    fake_ui.imgui_overlay = sim_imgui_overlay  # type: ignore[attr-defined]
    fake_ui.ui_sync = sim_ui_sync  # type: ignore[attr-defined]
    fake_ui.load_ui_layout = _sim_load_ui_layout  # type: ignore[attr-defined]
    fake_ui.hide_war3_native_ui = _sim_hide_native_ui  # type: ignore[attr-defined]
    fake_ui.u14_imgui_bridge = fake_ui_imgui  # type: ignore[attr-defined]
    fake_ui.u11_sync_bridge = fake_ui_sync  # type: ignore[attr-defined]
    fake_ui.u16_layout_loader = fake_ui_loader  # type: ignore[attr-defined]

    mod_names = (
        "core",
        "core.m01_platform",
        "combat",
        "combat.c02_buff",
        "combat.c03_damage",
        "combat.c05_group",
        "combat.c06_missile",
        "jass",
        "utils",
        "utils.id_tools",
        "data",
        "ui",
        "ui.u14_imgui_bridge",
        "ui.u11_sync_bridge",
        "ui.u16_layout_loader",
    )
    saved_mods = {k: sys.modules.get(k) for k in mod_names}
    # 若提供项目根目录，临时将 src/ 加入 sys.path，并暂存项目 gameplay 等模块以便自定义节点直接导入项目 Python 代码！
    added_sys_paths: List[str] = []
    saved_proj_mods: Dict[str, Any] = {}
    if project_root is not None:
        for cand in (project_root / "src", project_root):
            if cand.is_dir():
                sp = str(cand)
                if sp not in sys.path:
                    sys.path.insert(0, sp)
                    added_sys_paths.append(sp)
        for mk in list(sys.modules.keys()):
            if mk == "gameplay" or mk.startswith("gameplay."):
                saved_proj_mods[mk] = sys.modules.pop(mk)

    sys.modules["core"] = fake_core
    sys.modules["core.m01_platform"] = fake_m01
    sys.modules["combat"] = fake_combat
    sys.modules["combat.c02_buff"] = fake_c02
    sys.modules["combat.c03_damage"] = fake_c03
    sys.modules["combat.c05_group"] = fake_c05
    sys.modules["combat.c06_missile"] = fake_c06
    sys.modules["jass"] = fake_jass
    sys.modules["utils"] = fake_utils
    sys.modules["utils.id_tools"] = fake_id_tools
    sys.modules["data"] = fake_data
    sys.modules["ui"] = fake_ui
    sys.modules["ui.u14_imgui_bridge"] = fake_ui_imgui
    sys.modules["ui.u11_sync_bridge"] = fake_ui_sync
    sys.modules["ui.u16_layout_loader"] = fake_ui_loader

    try:
        ns: Dict[str, Any] = {
            "_bp_trace_node": _trace_node,
            "_bp_trace_edge": _trace_edge,
        }
        ns_ref[0] = ns
        exec(compile(comp.code, "<blueprint_simulator>", "exec"), ns)
        if not ns.get("_REGISTERED", False) and callable(ns.get("register")):
            ns["register"]()

        # 依次模拟触发各类已订阅事件
        if _SimEvents.GAME_START in sim_bus.subs:
            logs.append("▶ 模拟触发：地图开始 (GAME_START)")
            sim_bus.emit(_SimEvents.GAME_START)

        if _SimEvents.UNIT_CREATE in sim_bus.subs:
            logs.append("▶ 模拟触发：单位创建 (UNIT_CREATE)")
            sim_bus.emit(_SimEvents.UNIT_CREATE, hero)

        if "combat:unit_killed" in sim_bus.subs:
            logs.append("▶ 模拟触发：单位被击杀 (combat:unit_killed)")
            sim_bus.emit("combat:unit_killed", hero, enemy1, None)

        if "combat:damaged" in sim_bus.subs:
            logs.append("▶ 模拟触发：单位受伤 (combat:damaged)")
            sim_bus.emit(
                "combat:damaged",
                types.SimpleNamespace(source=hero, target=enemy1, final_damage=180.0, is_critical=True),
            )

        if "buff:apply" in sim_bus.subs:
            logs.append("▶ 模拟触发：获得 Buff (buff:apply)")
            sim_bus.emit("buff:apply", hero, types.SimpleNamespace(buff_id="bp_slow"))

        # 自定义总线事件
        known_bus = {_SimEvents.GAME_START, _SimEvents.UNIT_CREATE, "combat:unit_killed", "combat:damaged", "buff:apply"}
        for ev_name in list(sim_bus.subs.keys()):
            if ev_name not in known_bus:
                logs.append(f"▶ 模拟触发：自定义总线事件 `{ev_name}`")
                sim_bus.emit(ev_name, hero, "fire")

        # 周期计时器
        for kind, ms, cb in list(sim_timers):
            logs.append(f"▶ 模拟触发：周期计时器 ({ms}ms)")
            cb(types.SimpleNamespace(remove=lambda: None))

        # 区域进出事件
        for reg in list(sim_regions):
            for cb in reg.enter_cbs:
                logs.append(f"▶ 模拟触发：单位进入区域 `{reg.name}`")
                cb(hero)
            for cb in reg.leave_cbs:
                logs.append(f"▶ 模拟触发：单位离开区域 `{reg.name}`")
                cb(hero)

        # 聊天命令
        for kw, fn in list(sim_chat_triggers):
            current_chat_text[0] = kw or "-test"
            logs.append(f"▶ 模拟触发：玩家聊天输入 `{current_chat_text[0]}`")
            fn()

        # UI 联机同步点击事件
        for skey, fns in list(sim_ui_sync_handlers.items()):
            for fn in list(fns):
                logs.append(f"▶ 模拟触发：UI 联机点击 `{skey}`")
                fn(_SimPlayer.get(0), None, {"sim": True})

        # UI 本地交互事件
        for prefix, fn in list(sim_ui_actions):
            ev_name = prefix or "ui:confirm"
            logs.append(f"▶ 模拟触发：UI 本地交互 `{ev_name}`")
            fn(ev_name)

        # 推进延迟 wait 回调（最多 3 轮防止无限嵌套）
        for _ in range(3):
            if not pending_waits:
                break
            batch = list(pending_waits)
            pending_waits.clear()
            for delay_ms, cb in batch:
                sim_clock_ms[0] += max(1, delay_ms)
                logs.append(f"⏱ 快进延迟 {delay_ms}ms 后继续执行")
                cb(types.SimpleNamespace(remove=lambda: None))

        # 若存在尚未被其他事件调用的自定义蓝图事件，单独试跑一次
        custom_evts = ns.get("_custom_events", {})
        if isinstance(custom_evts, dict):
            for cname, cfn in custom_evts.items():
                if not executed_nodes:
                    logs.append(f"▶ 模拟触发：自定义蓝图事件 `{cname}`")
                    cfn(hero, 1)

        return SimulationResult(
            ok=True,
            executed_nodes=executed_nodes,
            executed_edges=executed_edges,
            steps=steps,
            first_breakpoint_step=first_bp_step[0],
            logs=logs,
            final_vars=dict(ns.get("_vars", {})),
        )
    except Exception:
        return SimulationResult(
            ok=False,
            executed_nodes=executed_nodes,
            executed_edges=executed_edges,
            steps=steps,
            first_breakpoint_step=first_bp_step[0],
            logs=logs,
            error=traceback.format_exc(),
        )
    finally:
        for mk in list(sys.modules.keys()):
            if (mk == "gameplay" or mk.startswith("gameplay.")) and mk not in saved_proj_mods:
                sys.modules.pop(mk, None)
        for mk, old in saved_proj_mods.items():
            sys.modules[mk] = old
        for sp in added_sys_paths:
            if sp in sys.path:
                sys.path.remove(sp)
        for k, old in saved_mods.items():
            if old is not None:
                sys.modules[k] = old
            else:
                sys.modules.pop(k, None)
